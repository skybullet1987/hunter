#!/usr/bin/env python3
"""
Unit & E2E verification suite for PCL-056 Wave-3 Profit-Prioritized Tournament Expansion:
  - 10 net-new orthogonal Barbell tracks (`T5A` .. `T5J`)
  - 33 total Barbell Wave B tracks, 28 live-wired auto-graduation contenders
  - Math primitives & parsers (Ornn Asian-average Kemna-Vorst collapse, Poisson-Binomial DP,
    CME FedWatch ZQ step pricing, USGS earthquakes, sports alt-lines, negation polarity)
  - Read-only public host isolation (`data-api.polymarket.com`, `data.ornn.com`, `earthquake.usgs.gov`)
  - Full `BarbellShadowArena.run_cycle_with_data` E2E cycle + `POST_ONLY_MAKER` FIFO/cancel lifecycle
  - Zero-Trust `PermissionGate.inspect_candidate_diff == (True, [])`
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

from scripts.barbell_shadow_arena import (  # noqa: E402
    ALLOWED_PUBLIC_HOSTS,
    BarbellShadowArena,
    BarbellShadowIsolationError,
    assert_public_readonly_url,
)
from scripts.evaluate_barbell_graduation import TRACK_SPECS as SCORECARD_TRACK_SPECS  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
    asian_monthly_avg_prob,
    cme_fedwatch_step_probs,
    evaluate_t5a_smart_money_cohort_flow,
    evaluate_t5b_kalshi_macro_and_maker_oracle,
    evaluate_t5c_sports_alt_line_curve_rv,
    evaluate_t5d_ornn_asian_avg_compute,
    evaluate_t5e_fed_sofr_and_sum_convolution,
    evaluate_t5f_multi_vertical_accumulators,
    evaluate_t5g_barrier_vs_expiry_reflection_rv,
    evaluate_t5h_esports_postmap1_and_combat_trees,
    evaluate_t5i_negrisk_elimination_spillover,
    evaluate_t5j_zero_fee_upspike_fade_and_polarity,
    has_negation_polarity,
    parse_earthquake_question,
    parse_fed_decision_bucket,
    parse_ornn_markdown_history,
    parse_ornn_market_question,
    parse_sports_alt_line,
    poisson_binomial_pmf,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    GRADUATED_BARBELL_SLEEVES,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
)


PCL056_NEW_TRACKS = (
    "T5A_SMART_MONEY_COHORT_FLOW",
    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
    "T5C_SPORTS_ALT_LINE_CURVE_RV",
    "T5D_ORNN_ASIAN_AVG_COMPUTE",
    "T5E_FED_SOFR_AND_SUM_CONVOLUTION",
    "T5F_MULTI_VERTICAL_ACCUMULATORS",
    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
    "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
    "T5I_NEGRISK_ELIMINATION_SPILLOVER",
    "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
)


def _mk_book(tid: str, bid: float, ask: float, sz: float = 250.0, bid_sz: float | None = None) -> L2BookSnapshot:
    bsz = sz if bid_sz is None else bid_sz
    return L2BookSnapshot(
        token_id=tid,
        bids=[(round(bid, 4), bsz), (round(max(0.01, bid - 0.01), 4), bsz)],
        asks=[(round(ask, 4), sz), (round(min(0.99, ask + 0.01), 4), sz)],
        ts=1796350000.0,
    )


class TestPCL056T5TournamentExpansion(unittest.TestCase):
    def test_registry_and_graduation_parity(self) -> None:
        self.assertGreaterEqual(len(TRACK_IDS), 33)
        self.assertGreaterEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 28)
        self.assertEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), len(BARBELL_TRACK_TO_LIVE_SLEEVE))
        for tid in PCL056_NEW_TRACKS:
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, BARBELL_TRACK_TO_LIVE_SLEEVE)
            self.assertIn(tid, BARBELL_LIVE_ELIGIBLE_SPECS)
            self.assertIn(BARBELL_TRACK_TO_LIVE_SLEEVE[tid], GRADUATED_BARBELL_SLEEVES)
            self.assertIn(tid, SCORECARD_TRACK_SPECS)

    def test_readonly_public_host_isolation(self) -> None:
        for h in ("data-api.polymarket.com", "data.ornn.com", "earthquake.usgs.gov"):
            self.assertIn(h, ALLOWED_PUBLIC_HOSTS)
        assert_public_readonly_url("GET", "https://data-api.polymarket.com/v2/leaderboard?category=POLITICS&limit=5")
        assert_public_readonly_url("GET", "https://data.ornn.com/markets/b200.md")
        assert_public_readonly_url("GET", "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&minmagnitude=5.5")
        with self.assertRaises(BarbellShadowIsolationError):
            assert_public_readonly_url("POST", "https://data-api.polymarket.com/v2/orders")
        with self.assertRaises(BarbellShadowIsolationError):
            assert_public_readonly_url("GET", "https://evil.example.com/v2/leaderboard")

    def test_math_primitives_and_parsers(self) -> None:
        # Ornn markdown table parser + Asian monthly average variance collapse
        md = """
# B200 Price
- Latest settle: $8.92 per GPU-hour, December 2, 2026
## OCPI-B200 recent settled values
| Date | USD per GPU-hour |
| --- | --- |
| December 2, 2026 | $8.92 |
| December 1, 2026 | $8.95 |
| November 30, 2026 | $9.25 |
| November 29, 2026 | $9.10 |
| November 28, 2026 | $9.05 |
"""
        parsed_ornn = parse_ornn_markdown_history(md)
        self.assertAlmostEqual(parsed_ornn["spot"], 8.92, places=3)
        self.assertEqual(len(parsed_ornn["history"]), 5)
        self.assertGreaterEqual(parsed_ornn["daily_vol"], 0.018)

        pq = parse_ornn_market_question("Will the average Ornn B200 rental price in December 2026 be above $10.60?")
        self.assertEqual(pq, ("B200", 2026, 12, 10.6, "UP"))

        # Late in month (25/31 days settled at $8.90), probability of averaging above $10.00 collapses to near 0!
        p_late = asian_monthly_avg_prob(
            spot=8.92, strike=10.00, realized_sum=25.0 * 8.90, days_observed=25, total_days=31, daily_vol=0.025, direction="UP"
        )
        p_early = asian_monthly_avg_prob(
            spot=8.92, strike=10.00, realized_sum=2.0 * 8.90, days_observed=2, total_days=31, daily_vol=0.025, direction="UP"
        )
        self.assertLess(p_late, 0.01)
        self.assertGreater(p_early, p_late)

        # Poisson-Binomial exact discrete convolution
        pmf = poisson_binomial_pmf([0.5, 0.5, 0.5])
        self.assertEqual(len(pmf), 4)
        self.assertAlmostEqual(sum(pmf), 1.0, places=9)
        self.assertAlmostEqual(pmf[0], 0.125, places=6)
        self.assertAlmostEqual(pmf[1], 0.375, places=6)

        # CME FedWatch step probabilities
        fw_hike = cme_fedwatch_step_probs(4.08, 4.33)
        self.assertGreater(fw_hike["hike_25"], 0.90)
        fw_hold = cme_fedwatch_step_probs(4.08, 4.08)
        self.assertGreater(fw_hold["hold"], 0.90)
        self.assertEqual(parse_fed_decision_bucket("KXFEDDECISION-26DEC-H25"), "hike_25")
        self.assertEqual(parse_fed_decision_bucket("Will there be no change in Fed interest rates?"), "hold")

        # Earthquake & sports alt-line & negation polarity parsers
        self.assertEqual(
            parse_earthquake_question("How many 5.5 or above earthquakes worldwide? 7 to 9"),
            (5.5, 7, 9),
        )
        self.assertEqual(parse_sports_alt_line("Spread: Chiefs (-4.5)", "spreads"), ("SPREAD", "chiefs", -4.5))
        self.assertEqual(parse_sports_alt_line("O/U 224.5", "totals"), ("TOTAL", "TOTAL", 224.5))
        self.assertIsNone(parse_sports_alt_line("1H Spread: Chiefs (-2.5)", "spreads"))
        self.assertTrue(has_negation_polarity("Will the Fed NOT cut rates in December?"))
        self.assertFalse(has_negation_polarity("Will the Fed cut rates in December?"))
        self.assertFalse(has_negation_polarity("Will it not only rain but snow?"))

    def test_t5a_through_t5e_evaluators(self) -> None:
        # T5A Smart-Money Cohort (1% fee taker + 5% fee maker + KMIA block)
        yb = _mk_book("y", 0.48, 0.50)
        nb = _mk_book("n", 0.50, 0.52)
        c5a = evaluate_t5a_smart_money_cohort_flow(
            event_id="e1", market_id="m1", condition_id="0xabc", question="Will policy pass?",
            category="politics", side="YES", n_specialists=3, cohort_notional_usd=1500.0,
            cohort_avg_entry_px=0.49, cohort_avg_roi=0.28, yes_book=yb, no_book=nb,
            volume_usd=25000.0, tte_days=5.0, fees_enabled=True, fee_type="politics_fees",
        )
        self.assertIsNotNone(c5a)
        self.assertEqual(c5a["execution_mode"], "TAKER")
        self.assertEqual(c5a["side"], "YES")

        c5a_mk = evaluate_t5a_smart_money_cohort_flow(
            event_id="e1", market_id="m1b", condition_id="0xabd", question="Will team win?",
            category="sports", side="YES", n_specialists=3, cohort_notional_usd=1500.0,
            cohort_avg_entry_px=0.49, cohort_avg_roi=0.28, yes_book=_mk_book("y", 0.47, 0.50), no_book=_mk_book("n", 0.50, 0.53),
            volume_usd=25000.0, tte_days=2.0, fees_enabled=True, fee_type="sports_fees_v3",
        )
        self.assertIsNotNone(c5a_mk)
        self.assertEqual(c5a_mk["execution_mode"], "POST_ONLY_MAKER")

        # KMIA hard block
        self.assertIsNone(evaluate_t5a_smart_money_cohort_flow(
            event_id="e_kmia", market_id="6707502", condition_id="0x1", question="KMIA temp",
            category="weather", side="YES", n_specialists=3, cohort_notional_usd=1000.0,
            cohort_avg_entry_px=0.49, cohort_avg_roi=0.25, yes_book=yb, no_book=nb,
            volume_usd=20000.0, tte_days=2.0, fees_enabled=False, fee_type="zero_fees",
        ))

        # T5B Kalshi Macro Taker & Kalshi 0%-Fee Sports Maker
        c5b_mac = evaluate_t5b_kalshi_macro_and_maker_oracle(
            domain="MACRO", series_tag="KXFEDDECISION", date_tag="26DEC", kalshi_ticker="KXFEDDECISION-26DEC-H25",
            kalshi_yes_bid=0.93, kalshi_yes_ask=0.95, market_id="3215008", event_id="770450",
            question="Will the Fed increase interest rates by 25 bps?",
            yes_book=_mk_book("y", 0.86, 0.88), no_book=_mk_book("n", 0.12, 0.14),
            volume_usd=500000.0, category="economics", fees_enabled=True, fee_type="economics_fees",
        )
        self.assertIsNotNone(c5b_mac)
        self.assertEqual(c5b_mac["sub_engine"], "KALSHI_MACRO_ORACLE_TAKER")
        self.assertEqual(c5b_mac["side"], "YES")

        c5b_sp = evaluate_t5b_kalshi_macro_and_maker_oracle(
            domain="SPORTS_MAKER", series_tag="KXNBAGAME", date_tag="g1", kalshi_ticker="KXNBAGAME-MIN",
            kalshi_yes_bid=0.71, kalshi_yes_ask=0.73, market_id="m_nba", event_id="ev_nba",
            question="Timberwolves vs Clippers",
            yes_book=_mk_book("y", 0.65, 0.68), no_book=_mk_book("n", 0.32, 0.35),
            volume_usd=80000.0, category="sports", fees_enabled=True, fee_type="sports_fees_v3",
            game_start_ts=1796360000.0,
        )
        self.assertIsNotNone(c5b_sp)
        self.assertEqual(c5b_sp["execution_mode"], "POST_ONLY_MAKER")

        # T5C Sports Alt-Line Curve Maker RV (interior kink at -5.5 between -3.5 and -7.5)
        rungs_5c = [
            {"market_id": "s1", "question": "Spread: Lakers (-3.5)", "line": -3.5, "yes_book": _mk_book("y1", 0.61, 0.63), "no_book": _mk_book("n1", 0.37, 0.39), "volume_usd": 15000.0},
            {"market_id": "s2", "question": "Spread: Lakers (-5.5)", "line": -5.5, "yes_book": _mk_book("y2", 0.44, 0.46), "no_book": _mk_book("n2", 0.54, 0.56), "volume_usd": 8000.0},
            {"market_id": "s3", "question": "Spread: Lakers (-7.5)", "line": -7.5, "yes_book": _mk_book("y3", 0.41, 0.43), "no_book": _mk_book("n3", 0.57, 0.59), "volume_usd": 12000.0},
        ]
        c5c = evaluate_t5c_sports_alt_line_curve_rv(
            event_id="ev_lal", league="NBA", curve_kind="SPREAD", anchor_label="lakers",
            rungs=rungs_5c, game_start_ts=1796360000.0,
        )
        self.assertIsNotNone(c5c)
        self.assertEqual(c5c["market_id"], "s2")
        self.assertEqual(c5c["side"], "YES")
        self.assertEqual(c5c["execution_mode"], "POST_ONLY_MAKER")

        # T5D 0%-Fee Ornn Asian-Average Mid-Month Lock
        c5d = evaluate_t5d_ornn_asian_avg_compute(
            gpu_code="B200", target_year=2026, target_month=12, market_id="7277627", event_id="1445719",
            question="Will the average Ornn B200 rental price in December 2026 be above $10.00?",
            strike_usd=10.00, direction="UP", spot_usd=8.92, daily_vol=0.025,
            month_realized_prices=[8.95] * 22,
            yes_book=_mk_book("y", 0.14, 0.16), no_book=_mk_book("n", 0.84, 0.86),
            volume_usd=35000.0, fees_enabled=True, fee_type="zero_fees",
        )
        self.assertIsNotNone(c5d)
        self.assertEqual(c5d["side"], "NO")
        self.assertEqual(c5d["sub_engine"], "ORNN_ASIAN_MIDMONTH_LOCK")

        # T5E CME FedWatch / Poisson-Binomial Convolution
        c5e = evaluate_t5e_fed_sofr_and_sum_convolution(
            sub_engine="POISSON_BINOMIAL_CONV", cluster_tag="PB_CAN", event_id="ev_can", market_id="m_can3",
            question="Will Liberals win exactly 3 of the 6 by-elections?",
            p_yes_model=0.42, yes_book=_mk_book("y", 0.31, 0.33), no_book=_mk_book("n", 0.67, 0.69),
            volume_usd=8000.0, fees_enabled=True, fee_type="politics_fees", category="politics",
        )
        self.assertIsNotNone(c5e)
        self.assertEqual(c5e["side"], "YES")

    def test_t5f_through_t5j_evaluators(self) -> None:
        # T5F USGS Earthquake Accumulator (already exceeded bucket 3-5 with 6 quakes -> deterministic NO lock!)
        c5f = evaluate_t5f_multi_vertical_accumulators(
            accum_kind="USGS_EARTHQUAKE", event_id="ev_eq", market_id="m_eq",
            question="Will there be 3 to 5 earthquakes of magnitude 5.5+?",
            current_count=6, elapsed_hours=84.0, remaining_hours=84.0, prior_rate_per_hour=0.0524,
            yes_book=_mk_book("y", 0.10, 0.12), no_book=_mk_book("n", 0.88, 0.90),
            volume_usd=8400.0, fees_enabled=True, fee_type="weather_fees",
            low_inclusive=3, high_inclusive=5,
        )
        self.assertIsNotNone(c5f)
        self.assertEqual(c5f["side"], "NO")
        self.assertGreater(c5f["p_model"], 0.98)

        # T5G Midrange Barrier vs Expiry Reflection RV
        c5g = evaluate_t5g_barrier_vs_expiry_reflection_rv(
            asset="BTC", date_tag="2026-12-06", event_id="ev_btc_hit", barrier_market_id="m_hit",
            barrier_question="Will Bitcoin hit $105,000 by December 6?",
            spot=98000.0, strike=105000.0, direction="UP", iv_annual=0.58, tte_days=3.0,
            expiry_above_yes_mid=0.22,
            barrier_yes_book=_mk_book("y", 0.53, 0.55), barrier_no_book=_mk_book("n", 0.45, 0.47),
            volume_usd=120000.0, fees_enabled=True, fee_type="crypto_fees_v2",
        )
        self.assertIsNotNone(c5g)
        self.assertEqual(c5g["side"], "NO")

        # T5H Esports Post-Map-1 / UFC Partition Maker
        c5h = evaluate_t5h_esports_postmap1_and_combat_trees(
            sport_kind="UFC_PARTITION", event_id="ev_ufc", market_id="m_dec",
            question="Will the fight be won by decision?",
            p_yes_model=0.62, yes_book=_mk_book("y", 0.52, 0.55), no_book=_mk_book("n", 0.45, 0.48),
            volume_usd=1500.0, game_start_ts=1796360000.0,
        )
        self.assertIsNotNone(c5h)
        self.assertEqual(c5h["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c5h["side"], "YES")

        # T5I NegRisk Contender Elimination Spillover
        legs_5i = [
            {"market_id": "mA", "question": "Team A", "mid_prev": 0.25, "yes_book": _mk_book("yA", 0.01, 0.02), "volume_usd": 50000.0, "fees_enabled": False, "fee_type": "zero_fees"},
            {"market_id": "mB", "question": "Team B", "mid_prev": 0.45, "yes_book": _mk_book("yB", 0.45, 0.47), "volume_usd": 50000.0, "fees_enabled": False, "fee_type": "zero_fees"},
            {"market_id": "mC", "question": "Team C", "mid_prev": 0.30, "yes_book": _mk_book("yC", 0.30, 0.32), "volume_usd": 50000.0, "fees_enabled": False, "fee_type": "zero_fees"},
        ]
        c5i = evaluate_t5i_negrisk_elimination_spillover(
            event_id="ev_nr", title="Tournament Winner", neg_risk=True, neg_risk_augmented=False, legs=legs_5i
        )
        self.assertIsNotNone(c5i)
        self.assertEqual(c5i["side"], "YES")
        self.assertIn(c5i["market_id"], ("mB", "mC"))

        # T5J Behavioral Maker (Up-Spike Fade + Augmented NO + Negation Polarity YES)
        c5j_spike = evaluate_t5j_zero_fee_upspike_fade_and_polarity(
            event_id="ev_sp", market_id="m_sp", question="Will Treaty X be signed by Dec 20?",
            yes_book=_mk_book("y", 0.54, 0.56), no_book=_mk_book("n", 0.44, 0.46),
            volume_usd=18000.0, tte_days=10.0, fees_enabled=False, fee_type="zero_fees",
            spike_delta_4h=0.16, dp5m_yes=-0.002,
        )
        self.assertIsNotNone(c5j_spike)
        self.assertEqual(c5j_spike["sub_engine"], "HYP012R_UPSPIKE_FADE_MAKER")
        self.assertEqual(c5j_spike["side"], "NO")

        c5j_pol = evaluate_t5j_zero_fee_upspike_fade_and_polarity(
            event_id="ev_pol", market_id="m_pol", question="Will Country X NOT close airspace before Jan 1?",
            yes_book=_mk_book("y", 0.87, 0.90), no_book=_mk_book("n", 0.10, 0.13),
            volume_usd=18000.0, tte_days=12.0, fees_enabled=False, fee_type="zero_fees",
        )
        self.assertIsNotNone(c5j_pol)
        self.assertEqual(c5j_pol["sub_engine"], "HYP018_POLARITY_YES_MAKER")
        self.assertEqual(c5j_pol["side"], "YES")

    def test_arena_e2e_cycle_and_maker_cancel_and_permission_gate(self) -> None:
        now_ts = 1796350000.0
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # Populate Ornn + USGS + Sports Alt-Lines + Smart Money in one deterministic cycle
            ornn_ev = [{
                "id": "1445719",
                "title": "B200 average rental price in December 2026?",
                "endDate": "2026-12-31T23:59:00Z",
                "negRisk": False,
                "markets": [{
                    "id": "7277627", "conditionId": "0xornn1",
                    "question": "Will the average Ornn B200 rental price in December 2026 be above $10.00?",
                    "clobTokenIds": '["tok_oy","tok_on"]', "outcomes": '["Yes","No"]',
                    "volumeNum": 50000.0, "feesEnabled": True, "feeType": "zero_fees",
                    "endDate": "2026-12-31T23:59:00Z",
                }],
            }]
            ornn_snap = {"B200": {"spot": 8.92, "daily_vol": 0.025, "history": [(f"2026-12-{d:02d}", 8.95) for d in range(1, 23)]}}
            # Also exercise T5G Barrier-vs-Expiry Reflection RV with live-shaped Deribit snapshot
            t5g_crypto_mkts = [
                {
                    "id": "m_btc_exp_105k", "_event_id": "ev_btc_exp",
                    "question": "Will Bitcoin be above $105,000 on December 7, 2026?",
                    "clobTokenIds": '["tok_ey","tok_en"]', "outcomes": '["Yes","No"]',
                    "volumeNum": 150000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
                    "endDate": "2026-12-07T12:00:00Z",
                },
                {
                    "id": "m_btc_hit_105k", "_event_id": "ev_btc_hit",
                    "question": "Will Bitcoin hit $105,000 by December 7, 2026?",
                    "clobTokenIds": '["tok_hy","tok_hn"]', "outcomes": '["Yes","No"]',
                    "volumeNum": 150000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
                    "endDate": "2026-12-07T12:00:00Z",
                },
            ]
            deribit_snap = {
                "BTC": {"spot": 98000.0, "spot_source": "deribit_index", "options": [(3.5, 105000.0, 0.58)], "ts": now_ts},
            }
            books = {
                "tok_oy": _mk_book("tok_oy", 0.14, 0.16),
                "tok_on": _mk_book("tok_on", 0.84, 0.86),
                "tok_ey": _mk_book("tok_ey", 0.21, 0.23),
                "tok_en": _mk_book("tok_en", 0.77, 0.79),
                "tok_hy": _mk_book("tok_hy", 0.55, 0.57),
                "tok_hn": _mk_book("tok_hn", 0.43, 0.45),
            }
            res = arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap=deribit_snap, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                crypto_markets=t5g_crypto_mkts,
                ornn_events=ornn_ev, ornn_snap=ornn_snap,
            )
            self.assertEqual(res["cycle"], 1)
            self.assertEqual(len(arena.state["tracks"]["T5D_ORNN_ASIAN_AVG_COMPUTE"]["open_positions"]), 1)
            self.assertEqual(len(arena.state["tracks"]["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"]["open_positions"]), 1)
            # Verify live graduated signal was emitted cleanly for T5D & T5G
            sig_path = Path(td) / "live_graduated_signals.jsonl"
            self.assertTrue(sig_path.exists())
            sigs = [json.loads(ln) for ln in sig_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertTrue(any(s.get("track_id") == "T5D_ORNN_ASIAN_AVG_COMPUTE" for s in sigs))
            self.assertTrue(any(s.get("track_id") == "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV" for s in sigs))

            # Verify Zero-Trust PermissionGate passes with zero violations on all PCL-056 files
            gate = PermissionGate()
            touched = [
                "src/directional_alpha/barbell_shadow_strategies.py",
                "scripts/barbell_shadow_arena.py",
                "scripts/evaluate_barbell_graduation.py",
                "src/polymarket_research/sleeve_registry.py",
                "src/polymarket_research/tournament_graduation_evaluator.py",
                "tests/test_pcl056_t5_tournament_expansion.py",
            ]
            ok, viol = gate.inspect_candidate_diff(touched, "+# PCL-056 Wave-3 T5A-T5J tournament expansion\n")
            self.assertTrue(ok, f"PermissionGate violations: {viol}")
            self.assertEqual(viol, [])

    def test_t5g_barrier_reflection_interpolation_and_ast_no_undefined_names(self) -> None:
        import ast
        import builtins

        # 1. Regression test for T5G log-probit interpolation branch (`k1 < strike < k2`),
        #    which calls `norm_cdf` and `norm_ppf` when no expiry strike matches within 1.5%.
        now_ts = 1796350000.0
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            t5g_interp_mkts = [
                {
                    "id": "m_btc_exp_100k", "_event_id": "ev_btc_exp",
                    "question": "Will Bitcoin be above $100,000 on December 7, 2026?",
                    "clobTokenIds": '["tok_e1y","tok_e1n"]', "outcomes": '["Yes","No"]',
                    "volumeNum": 150000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
                    "endDate": "2026-12-07T12:00:00Z",
                },
                {
                    "id": "m_btc_exp_110k", "_event_id": "ev_btc_exp",
                    "question": "Will Bitcoin be above $110,000 on December 7, 2026?",
                    "clobTokenIds": '["tok_e2y","tok_e2n"]', "outcomes": '["Yes","No"]',
                    "volumeNum": 150000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
                    "endDate": "2026-12-07T12:00:00Z",
                },
                {
                    "id": "m_btc_hit_105k", "_event_id": "ev_btc_hit",
                    "question": "Will Bitcoin hit $105,000 by December 7, 2026?",
                    "clobTokenIds": '["tok_hy","tok_hn"]', "outcomes": '["Yes","No"]',
                    "volumeNum": 150000.0, "feesEnabled": True, "feeType": "crypto_fees_v2",
                    "endDate": "2026-12-07T12:00:00Z",
                },
            ]
            deribit_snap = {
                "BTC": {"spot": 98000.0, "spot_source": "deribit_index", "options": [(3.5, 105000.0, 0.58)], "ts": now_ts},
            }
            books = {
                "tok_e1y": _mk_book("tok_e1y", 0.37, 0.39),
                "tok_e1n": _mk_book("tok_e1n", 0.61, 0.63),
                "tok_e2y": _mk_book("tok_e2y", 0.11, 0.13),
                "tok_e2n": _mk_book("tok_e2n", 0.87, 0.89),
                "tok_hy": _mk_book("tok_hy", 0.57, 0.59),
                "tok_hn": _mk_book("tok_hn", 0.41, 0.43),
            }
            res = arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[],
                books=books, deribit_snap=deribit_snap, espn_games=[], xtracker_windows=[],
                hrrr_max_c={}, reward_pools={}, clob_delays={},
                crypto_markets=t5g_interp_mkts,
            )
            self.assertEqual(res["cycle"], 1)
            self.assertEqual(len(arena.state["tracks"]["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"]["open_positions"]), 1)

        # 2. Whole-file AST undefined-name guard on `scripts/barbell_shadow_arena.py`
        src_path = REPO_ROOT / "scripts" / "barbell_shadow_arena.py"
        tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
        builtin_names = set(dir(builtins)) | {"__file__", "__name__", "__package__", "__doc__", "__spec__", "__builtins__"}

        class _UndefinedChecker(ast.NodeVisitor):
            def __init__(self) -> None:
                self.scopes: list[set[str]] = [set(builtin_names)]
                self.undefined: list[tuple[int, str]] = []

            def _add_target(self, node: ast.AST, scope: set[str]) -> None:
                if isinstance(node, ast.Name):
                    scope.add(node.id)
                elif isinstance(node, (ast.Tuple, ast.List)):
                    for elt in node.elts:
                        self._add_target(elt, scope)
                elif isinstance(node, ast.Starred):
                    self._add_target(node.value, scope)

            def _precollect_stmts(self, stmts: list[ast.stmt], scope: set[str]) -> None:
                for st in stmts:
                    if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        scope.add(st.name)
                    elif isinstance(st, ast.Import):
                        for a in st.names:
                            scope.add(a.asname or a.name.split(".")[0])
                    elif isinstance(st, ast.ImportFrom):
                        for a in st.names:
                            if a.name != "*":
                                scope.add(a.asname or a.name)
                    elif isinstance(st, ast.Assign):
                        for t in st.targets:
                            self._add_target(t, scope)
                    elif isinstance(st, (ast.AnnAssign, ast.AugAssign)):
                        self._add_target(st.target, scope)
                    elif isinstance(st, (ast.For, ast.AsyncFor)):
                        self._add_target(st.target, scope)
                        self._precollect_stmts(st.body, scope)
                        self._precollect_stmts(st.orelse, scope)
                    elif isinstance(st, (ast.With, ast.AsyncWith)):
                        for it in st.items:
                            if it.optional_vars:
                                self._add_target(it.optional_vars, scope)
                        self._precollect_stmts(st.body, scope)
                    elif isinstance(st, (ast.If, ast.While)):
                        self._precollect_stmts(st.body, scope)
                        self._precollect_stmts(st.orelse, scope)
                    elif isinstance(st, ast.Try):
                        self._precollect_stmts(st.body, scope)
                        for h in st.handlers:
                            if h.name:
                                scope.add(h.name)
                            self._precollect_stmts(h.body, scope)
                        self._precollect_stmts(st.orelse, scope)
                        self._precollect_stmts(st.finalbody, scope)

            def _collect_func_locals(self, fn: ast.FunctionDef | ast.AsyncFunctionDef, scope: set[str]) -> None:
                def _walk(n: ast.AST) -> None:
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        scope.add(n.name)
                        return
                    if isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.Lambda)):
                        for sub in ast.walk(n):
                            if isinstance(sub, ast.NamedExpr) and isinstance(sub.target, ast.Name):
                                scope.add(sub.target.id)
                        return
                    if isinstance(n, ast.Import):
                        for a in n.names:
                            scope.add(a.asname or a.name.split(".")[0])
                    elif isinstance(n, ast.ImportFrom):
                        for a in n.names:
                            if a.name != "*":
                                scope.add(a.asname or a.name)
                    elif isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
                        scope.add(n.id)
                    elif isinstance(n, ast.ExceptHandler) and n.name:
                        scope.add(n.name)
                    elif isinstance(n, ast.NamedExpr) and isinstance(n.target, ast.Name):
                        scope.add(n.target.id)
                    for ch in ast.iter_child_nodes(n):
                        _walk(ch)

                for st in fn.body:
                    _walk(st)

            def visit_Module(self, node: ast.Module) -> None:
                ms: set[str] = set()
                self._precollect_stmts(node.body, ms)
                self.scopes.append(ms)
                self.generic_visit(node)
                self.scopes.pop()

            def visit_ClassDef(self, node: ast.ClassDef) -> None:
                for b in node.bases:
                    self.visit(b)
                for k in node.keywords:
                    self.visit(k)
                for d in node.decorator_list:
                    self.visit(d)
                cs: set[str] = set()
                self._precollect_stmts(node.body, cs)
                self.scopes.append(cs)
                for st in node.body:
                    self.visit(st)
                self.scopes.pop()

            def _visit_fn(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
                for d in node.decorator_list:
                    self.visit(d)
                for d in node.args.defaults + [x for x in node.args.kw_defaults if x is not None]:
                    self.visit(d)
                for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                    if a.annotation:
                        self.visit(a.annotation)
                if node.args.vararg and node.args.vararg.annotation:
                    self.visit(node.args.vararg.annotation)
                if node.args.kwarg and node.args.kwarg.annotation:
                    self.visit(node.args.kwarg.annotation)
                if node.returns:
                    self.visit(node.returns)
                fs: set[str] = {a.arg for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs}
                if node.args.vararg:
                    fs.add(node.args.vararg.arg)
                if node.args.kwarg:
                    fs.add(node.args.kwarg.arg)
                self._collect_func_locals(node, fs)
                self.scopes.append(fs)
                for st in node.body:
                    self.visit(st)
                self.scopes.pop()

            visit_FunctionDef = _visit_fn
            visit_AsyncFunctionDef = _visit_fn

            def visit_Lambda(self, node: ast.Lambda) -> None:
                for d in node.args.defaults + [x for x in node.args.kw_defaults if x is not None]:
                    self.visit(d)
                ls: set[str] = {a.arg for a in node.args.posonlyargs + node.args.args + node.args.kwonlyargs}
                if node.args.vararg:
                    ls.add(node.args.vararg.arg)
                if node.args.kwarg:
                    ls.add(node.args.kwarg.arg)
                self.scopes.append(ls)
                self.visit(node.body)
                self.scopes.pop()

            def _visit_comp(self, node: ast.AST) -> None:
                cs: set[str] = set()
                self.scopes.append(cs)
                for idx, gen in enumerate(node.generators):  # type: ignore[attr-defined]
                    if idx == 0:
                        self.scopes.pop()
                        self.visit(gen.iter)
                        self.scopes.append(cs)
                    else:
                        self.visit(gen.iter)
                    self._add_target(gen.target, cs)
                    for ifc in gen.ifs:
                        self.visit(ifc)
                if isinstance(node, ast.DictComp):
                    self.visit(node.key)
                    self.visit(node.value)
                else:
                    self.visit(node.elt)  # type: ignore[attr-defined]
                self.scopes.pop()

            visit_ListComp = _visit_comp
            visit_SetComp = _visit_comp
            visit_DictComp = _visit_comp
            visit_GeneratorExp = _visit_comp

            def visit_Name(self, node: ast.Name) -> None:
                if isinstance(node.ctx, ast.Load) and not any(node.id in s for s in reversed(self.scopes)):
                    self.undefined.append((node.lineno, node.id))

        chk = _UndefinedChecker()
        chk.visit(tree)
        self.assertEqual(chk.undefined, [], f"Undefined names in barbell_shadow_arena.py: {chk.undefined}")


if __name__ == "__main__":
    unittest.main()
