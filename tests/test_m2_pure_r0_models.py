"""
Dedicated M2 Unit Tests: R3 Pure-R0 Weather, Gas & Market Model Expansion + M1 Follow-ups
(`tests/test_m2_pure_r0_models.py`).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401

import src.polymarket_research.alpha_124_shadow_daemon as a124
import src.polymarket_research.barrier_onetouch_svi_engine as bo
import src.polymarket_research.detectors_logical_and_specialized as dls
import src.polymarket_research.full_throttle_pipeline as ftp
import src.polymarket_research.macro_counting_ctf_engine as macro
import src.polymarket_research.r3_pure_r0_models as r3
import src.polymarket_research.riskless_protocol_v2_expansion as rp
import src.polymarket_research.stage_c_zero_loss_velocity as st_c
import src.polymarket_research.universal_arb_verifier as uav
import src.polymarket_research.v7_models_frechet_and_ladders as v7m
import src.polymarket_research.v7_polytope_marginal_arb as poly


def _mk_book(
    tid: str,
    market_id: str,
    asks: list[tuple[float, float]],
    bids: list[tuple[float, float]] | None = None,
    *,
    fee_rate_bps: float = 0.0,
    now_ts: float | None = None,
) -> uav.InstrumentOrderBook:
    return uav.InstrumentOrderBook.from_raw(
        tid,
        {
            "asks": [{"price": p, "size": s} for p, s in asks],
            "bids": [{"price": p, "size": s} for p, s in (bids or [(0.01, 50.0)])],
        },
        market_id=market_id,
        condition_id=f"0xc_{market_id}",
        fee_rate_bps=fee_rate_bps,
        fee_exponent=1.0,
        tick_size=0.01,
        min_order_size=5.0,
        book_timestamp_sec=now_ts if now_ts is not None else time.time(),
    )


def _dyn_date(now_s: float, days_ahead: int = 5, with_year: bool = False) -> str:
    dt = datetime.fromtimestamp(float(now_s) + float(days_ahead) * 86400.0, timezone.utc)
    if with_year:
        return f"{dt.strftime('%b')} {dt.day}, {dt.year}"
    return f"{dt.strftime('%b')} {dt.day}"


def _mk_canon(
    *,
    mid: str,
    q: str,
    yt: str,
    nt: str,
    desc: str = "",
    src: str = "https://www.binance.com",
    group_title: str = "",
    event_id: str = "ev_m2",
    neg_risk: bool = False,
    nr_gid: str = "",
    fee_bps: float = 0.0,
    start_ts: float | None = None,
    end_ts: float | None = None,
    end_date_iso: str | None = None,
    uma_status: str = "",
) -> dls.CanonicalBinaryMarket:
    now_s = time.time()
    eff_end = end_ts if end_ts is not None else now_s + 86400.0
    eff_iso = (
        end_date_iso
        if end_date_iso is not None
        else datetime.fromtimestamp(eff_end, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    return dls.CanonicalBinaryMarket(
        market_id=mid,
        condition_id=f"0xc_{mid}",
        event_id=event_id,
        event_slug=f"slug-{event_id}",
        event_title=q,
        market_slug=f"mkt-{mid}",
        question=q,
        group_item_title=group_title,
        description=desc,
        resolution_source=src,
        resolved_by="0xResolver",
        yes_token_id=yt,
        no_token_id=nt,
        outcome_0_label="Yes",
        outcome_1_label="No",
        is_standard_yes_no=True,
        neg_risk=neg_risk,
        neg_risk_augmented=False,
        neg_risk_market_id=nr_gid,
        is_other_outcome=False,
        is_placeholder_outcome=False,
        enable_order_book=True,
        accepting_orders=True,
        closed_or_archived=False,
        uma_resolution_status=uma_status,
        fee_rate_bps=fee_bps,
        fee_exponent=1.0,
        min_order_size=5.0,
        tick_size=0.01,
        start_ts=start_ts if start_ts is not None else now_s - 3600.0,
        end_ts=eff_end,
        end_date_iso=eff_iso,
        sports_market_type="",
        sports_line=None,
        tags=(),
    )


class TestM2PureR0Models(unittest.TestCase):
    def test_01_r3_hit_price_tag_discovery_and_d001_guard(self) -> None:
        evs = [
            {
                "id": "ev_nvda_hit",
                "slug": "nvidia-hit-price-monthly",
                "title": "What price will NVIDIA (NVDA) hit in November?",
                "tags": [{"slug": "hit-price"}],
                "startDate": "2026-11-01T00:00:00Z",
                "endDate": "2026-11-30T23:59:59Z",
                "markets": [
                    {
                        "id": "nv_140",
                        "conditionId": "0xnv1",
                        "question": "Will NVDA reach $140?",
                        "groupItemTitle": "↑ $140",
                        "clobTokenIds": ["ynv140", "nnv140"],
                        "feeType": "finance_prices_fees",
                        "feesEnabled": True,
                    },
                    {
                        "id": "6707503",
                        "conditionId": "0xkmia",
                        "question": "Will NVDA reach $150?",
                        "groupItemTitle": "↑ $150",
                        "clobTokenIds": ["yk", "nk"],
                    },
                ],
            }
        ]
        rungs = r3.discover_hit_price_events_by_tag(evs)
        self.assertEqual(len(rungs), 1)
        self.assertEqual(rungs[0].asset, "NVDA")
        self.assertAlmostEqual(rungs[0].fee_rate, 0.04, places=6)

    def test_02_b3_barrier_missing_both_start_ts_and_half_missing_end_ts_fail_closed(self) -> None:
        # Even when BOTH legs omit start_ts, detect_barrier_monotonicity_boxes must fail closed
        rows_no_start = [
            {"direction": "UP", "strike": 100.0, "market_id": "m1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "fee_rate": 0.04},
            {"direction": "UP", "strike": 110.0, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "fee_rate": 0.04},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_no_start, fee_rate=0.04, max_box_cost_net=0.995), [])

        # Half-missing end_ts must also fail closed
        rows_half_end = [
            {"direction": "UP", "strike": 100.0, "market_id": "m1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 5000.0, "fee_rate": 0.04},
            {"direction": "UP", "strike": 110.0, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1000.0, "fee_rate": 0.04},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_half_end, fee_rate=0.04, max_box_cost_net=0.995), [])

        # Disputed status must be rejected
        rows_disp = [
            {"direction": "UP", "strike": 100.0, "market_id": "m1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0, "umaResolutionStatus": "disputed"},
            {"direction": "UP", "strike": 110.0, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1000.0, "end_ts": 9000.0},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_disp, fee_rate=0.04, max_box_cost_net=0.995), [])

    def test_03_family_f_touch_anytime_window_subset_enforcement(self) -> None:
        now_s = time.time()
        desc_t = "Resolves Yes if PLTR reaches target price from creation of this market on Nasdaq by Nov 30, 2026 11:59 PM ET."
        m_hi_late_start = _mk_canon(
            mid="f_pltr_hi", q="Will Palantir (PLTR) reach $70?", yt="y_p70", nt="n_p70",
            group_title="↑ $70", desc=desc_t, src="https://www.nasdaq.com",
            start_ts=now_s - 7200.0, end_ts=now_s + 86400.0,
        )
        m_lo_late_start = _mk_canon(
            mid="f_pltr_lo", q="Will Palantir (PLTR) reach $60?", yt="y_p60", nt="n_p60",
            group_title="↑ $60", desc=desc_t, src="https://www.nasdaq.com",
            start_ts=now_s - 3600.0, end_ts=now_s + 86400.0,
        )
        books = {
            "y_p70": _mk_book("y_p70", "f_pltr_hi", [(0.55, 50.0)], now_ts=now_s),
            "n_p70": _mk_book("n_p70", "f_pltr_hi", [(0.44, 50.0)], now_ts=now_s),
            "y_p60": _mk_book("y_p60", "f_pltr_lo", [(0.45, 50.0)], now_ts=now_s),
            "n_p60": _mk_book("n_p60", "f_pltr_lo", [(0.55, 50.0)], now_ts=now_s),
        }
        opps, rej = dls.detect_family_f_price_strike_ladders([m_hi_late_start, m_lo_late_start], books, now_ts=now_s)
        self.assertIn("TOUCH_START_WINDOW_VIOLATION", rej)
        self.assertEqual([o for o in opps if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [])

    def test_04_crypto_range_above_all_4_strict_zero_gap_identities_and_higher_range_bracket_parser(self) -> None:
        now_s = time.time()
        d5 = _dyn_date(now_s, 5)
        desc_live = "Resolves based on Binance BTCUSDT 1m candle close closing price; if price falls exactly between two brackets it resolves to the higher range bracket."
        desc_close = "Resolves based on Binance BTCUSDT 1m candle close closing price."
        m_rng = _mk_canon(
            mid="r_84_86", q=f"Will BTC be between $84,000 and $86,000 on {d5}?", group_title="$84,000-$86,000",
            desc=desc_live, neg_risk=True, nr_gid="nr_1", yt="y_84_86", nt="n_84_86", fee_bps=700.0, end_ts=now_s + 86400.0,
        )
        p_rng = dls.parse_strike_contract(m_rng)
        self.assertIsNotNone(p_rng)
        self.assertFalse(p_rng.upper_inclusive)

        m_lt80 = _mk_canon(mid="lt80", q=f"Will BTC be below $80,000 on {d5}?", desc=desc_close, neg_risk=True, nr_gid="nr_1", yt="y_lt80", nt="n_lt80", fee_bps=700.0, end_ts=now_s + 86400.0)
        m_gt80 = _mk_canon(mid="gt80", q=f"Will BTC be above $80,000 on {d5}?", desc=desc_close, neg_risk=True, nr_gid="nr_1", yt="y_gt80", nt="n_gt80", fee_bps=700.0, end_ts=now_s + 86400.0)
        m_gt82 = _mk_canon(mid="gt82", q=f"Will BTC be above $82,000 on {d5}?", desc=desc_close, neg_risk=True, nr_gid="nr_1", yt="y_gt82", nt="n_gt82", fee_bps=700.0, end_ts=now_s + 86400.0)
        m_gt86 = _mk_canon(mid="gt86", q=f"Will BTC be above $86,000 on {d5}?", desc=desc_close, neg_risk=True, nr_gid="nr_1", yt="y_gt86", nt="n_gt86", fee_bps=700.0, end_ts=now_s + 86400.0)
        m_gte90 = _mk_canon(mid="gte90", q=f"Will BTC be at least $90,000 on {d5}?", desc=desc_close, neg_risk=True, nr_gid="nr_1", yt="y_gte90", nt="n_gte90", fee_bps=700.0, end_ts=now_s + 86400.0)
        m_gt90 = _mk_canon(mid="gt90", q=f"Will BTC be above $90,000 on {d5}?", desc=desc_close, neg_risk=True, nr_gid="nr_1", yt="y_gt90", nt="n_gt90", fee_bps=700.0, end_ts=now_s + 86400.0)
        # Non-strict K0 == 84 trap
        m_gt84 = _mk_canon(mid="gt84", q=f"Will BTC be above $84,000 on {d5}?", desc=desc_close, neg_risk=True, nr_gid="nr_1", yt="y_gt84", nt="n_gt84", fee_bps=700.0, end_ts=now_s + 86400.0)

        cohort = [dls.parse_strike_contract(m) for m in (m_lt80, m_gt80, m_gt82, m_gt84, m_rng, m_gt86, m_gte90, m_gt90)]
        books = {
            "n_lt80": _mk_book("n_lt80", "lt80", [(0.45, 60.0)], fee_rate_bps=700.0, now_ts=now_s),
            "n_gt80": _mk_book("n_gt80", "gt80", [(0.46, 60.0)], fee_rate_bps=700.0, now_ts=now_s),
            "y_gt82": _mk_book("y_gt82", "gt82", [(0.45, 60.0)], fee_rate_bps=700.0, now_ts=now_s),
            "y_gt84": _mk_book("y_gt84", "gt84", [(0.40, 60.0)], fee_rate_bps=700.0, now_ts=now_s),
            "n_84_86": _mk_book("n_84_86", "r_84_86", [(0.45, 60.0)], fee_rate_bps=700.0, now_ts=now_s),
            "n_gt86": _mk_book("n_gt86", "gt86", [(0.46, 60.0)], fee_rate_bps=700.0, now_ts=now_s),
            "y_gte90": _mk_book("y_gte90", "gte90", [(0.45, 60.0)], fee_rate_bps=700.0, now_ts=now_s),
            "n_gt90": _mk_book("n_gt90", "gt90", [(0.46, 60.0)], fee_rate_bps=700.0, now_ts=now_s),
        }
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        res = r3.extract_crypto_range_above_zero_gap_pairs(cohort, books, ver, rule_issues_fn=v7m._rule_compatibility_issues)
        cids = {r.candidate.candidate_id for r in res}
        self.assertTrue(any("NO_LT_NO_GT" in c for c in cids))
        self.assertTrue(any("YES_GTE_NO_GT" in c for c in cids))
        self.assertTrue(any("NO_RNG_NO_GT_K2" in c for c in cids))
        self.assertTrue(any("NO_RNG_YES_GT_K0_r_84_86_gt82" in c for c in cids))
        self.assertFalse(any("gt84" in c for c in cids), f"K0==K1 trap leaked: {cids}")
        for r in res:
            self.assertEqual(len(r.candidate.legs), 2)
            self.assertGreater(r.proof.min_state_net_payoff_usd, 0.0)

    def test_05_frechet_live_conjunction_extractor_and_asymmetric_void_block(self) -> None:
        now_s = time.time()
        desc = "Official Reuters confirmation."
        m_a = _mk_canon(mid="fr_a", q="Will CPI fall below 2.5%?", desc=desc, src="https://www.reuters.com", yt="y_fa", nt="n_fa", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_ab = _mk_canon(mid="fr_ab", q="Will CPI fall below 2.5% AND Fed cut 25bps?", desc=desc, src="https://www.reuters.com", yt="y_fab", nt="n_fab", fee_bps=400.0, end_ts=now_s + 86400.0)
        books = {
            "y_fa": _mk_book("y_fa", "fr_a", [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "n_fa": _mk_book("n_fa", "fr_a", [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "y_fab": _mk_book("y_fab", "fr_ab", [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "n_fab": _mk_book("n_fab", "fr_ab", [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        res = r3.extract_frechet_conjunction_candidates([m_a, m_ab], books, ver, now_ts=now_s)
        self.assertEqual(len(res), 1)
        self.assertEqual(len(res[0].candidate.legs), 2)
        self.assertGreater(res[0].proof.min_state_net_payoff_usd, 0.0)

        # Asymmetric neg_risk / cancel_rule_tag must be rejected
        m_ab_nr = _mk_canon(mid="fr_ab_nr", q="Will CPI fall below 2.5% AND Fed cut 25bps?", desc=desc, src="https://www.reuters.com", neg_risk=True, nr_gid="nr_fr", yt="y_fab", nt="n_fab", fee_bps=400.0, end_ts=now_s + 86400.0)
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_a, m_ab_nr], books, ver, now_ts=now_s), [])

    def test_06_gas_r0_zero_aaa_scrape_calls_and_eu_diesel_ng_isolation(self) -> None:
        now_s = time.time()
        d4 = _dyn_date(now_s, 4, with_year=True)
        d11 = _dyn_date(now_s, 11, with_year=True)
        m_ng_w = _mk_canon(mid="ng_w", q=f"Will Henry Hub natural gas hit $3.50 by {d4}?", desc="Resolves via CME Henry Hub settlement at 2:30 PM ET.", src="https://www.cmegroup.com", yt="y_ngw", nt="n_ngw", fee_bps=400.0, end_ts=now_s + 4 * 86400.0)
        m_ng_m = _mk_canon(mid="ng_m", q=f"Will Henry Hub natural gas hit $3.25 by {d11}?", desc="Resolves via CME Henry Hub settlement at 2:30 PM ET.", src="https://www.cmegroup.com", yt="y_ngm", nt="n_ngm", fee_bps=400.0, end_ts=now_s + 11 * 86400.0)
        m_eu = _mk_canon(mid="eu_d", q=f"Will European diesel hit $3.25 by {d11}?", desc="Resolves via Platts European diesel settlement at 2:30 PM ET.", src="https://www.spglobal.com", yt="y_eud", nt="n_eud", fee_bps=400.0, end_ts=now_s + 11 * 86400.0)
        books = {
            "y_ngw": _mk_book("y_ngw", "ng_w", [(0.58, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
            "n_ngw": _mk_book("n_ngw", "ng_w", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
            "y_ngm": _mk_book("y_ngm", "ng_m", [(0.46, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
            "n_ngm": _mk_book("n_ngm", "ng_m", [(0.58, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
            "y_eud": _mk_book("y_eud", "eu_d", [(0.30, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
            "n_eud": _mk_book("n_eud", "eu_d", [(0.75, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=AssertionError("Must never scrape AAA!")):
            opps = macro.detect_gas_cross_horizon_and_ladder_r0([m_ng_w, m_ng_m, m_eu], books, verifier=ver, now_ts=now_s)
        self.assertEqual(len(opps), 1)
        self.assertEqual(set(opps[0].market_ids), {"ng_w", "ng_m"})
        self.assertGreater(opps[0].proof.min_state_net_payoff_usd, 0.0)

    def test_07_wx_thresholds_vs_negrisk_and_asymmetric_void_rejection(self) -> None:
        now_s = time.time()
        d5 = _dyn_date(now_s, 5)
        m_high_nr = _mk_canon(
            mid="wxh_nr", q=f"Highest temperature in NYC on {d5}: 50-51°F?", group_title="50-51°F",
            desc="KLGA official temperature.", src="https://aviationweather.gov/data/metar/?id=KLGA",
            neg_risk=True, nr_gid="nr_h", yt="yh_50", nt="nh_50", fee_bps=500.0, end_ts=now_s + 86400.0,
        )
        m_low_lte_same_nr = _mk_canon(
            mid="wxl_lte_nr", q=f"Lowest temperature in NYC on {d5} be 52°F or lower?",
            desc="KLGA official temperature.", src="https://aviationweather.gov/data/metar/?id=KLGA",
            neg_risk=True, nr_gid="nr_h", yt="yl_lte52_nr", nt="nl_lte52_nr", fee_bps=500.0, end_ts=now_s + 86400.0,
        )
        m_low_lte_50 = _mk_canon(
            mid="wxl_lte_50", q=f"Lowest temperature in NYC on {d5} be 52°F or lower?",
            desc="KLGA official temperature.", src="https://aviationweather.gov/data/metar/?id=KLGA",
            neg_risk=False, yt="yl_lte52", nt="nl_lte52", fee_bps=500.0, end_ts=now_s + 86400.0,
        )
        # Inverted direction void trap: Low(50_50) NO + High(NEGRISK_NO) YES => 0.5 + 0.0 = 0.5 < 1.0!
        m_low_50 = _mk_canon(
            mid="wxl_50", q=f"Lowest temperature in NYC on {d5}: 55-56°F?", group_title="55-56°F",
            desc="KLGA official temperature.", src="https://aviationweather.gov/data/metar/?id=KLGA",
            neg_risk=False, yt="yl_55", nt="nl_55", fee_bps=500.0, end_ts=now_s + 86400.0,
        )
        m_high_gte_nr = _mk_canon(
            mid="wxh_gte_nr", q=f"Highest temperature in NYC on {d5} be 50°F or higher?",
            desc="KLGA official temperature.", src="https://aviationweather.gov/data/metar/?id=KLGA",
            neg_risk=True, nr_gid="nr_h", yt="yh_gte50", nt="nh_gte50", fee_bps=500.0, end_ts=now_s + 86400.0,
        )
        books = {
            "yh_50": _mk_book("yh_50", "wxh_nr", [(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "nh_50": _mk_book("nh_50", "wxh_nr", [(0.45, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "yl_lte52_nr": _mk_book("yl_lte52_nr", "wxl_lte_nr", [(0.45, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "nl_lte52_nr": _mk_book("nl_lte52_nr", "wxl_lte_nr", [(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "yl_lte52": _mk_book("yl_lte52", "wxl_lte_50", [(0.45, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "nl_lte52": _mk_book("nl_lte52", "wxl_lte_50", [(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "yl_55": _mk_book("yl_55", "wxl_50", [(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "nl_55": _mk_book("nl_55", "wxl_50", [(0.40, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "yh_gte50": _mk_book("yh_gte50", "wxh_gte_nr", [(0.40, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "nh_gte50": _mk_book("nh_gte50", "wxh_gte_nr", [(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
        }
        opps_ok, _ = dls.detect_family_h_weather_measurable([m_high_nr, m_low_lte_same_nr], books)
        self.assertTrue(any(o.sub_type == "WX_HIGH_LOW_NEGRISK_CORRIDOR" and o.proof.opportunity_class in ("CLASS_A", "CLASS_B") and o.proof.min_state_net_payoff_usd > 0 for o in opps_ok))

        # Cross-event 50_50 threshold leg carries single-market 0.5 cancel risk -> must be rejected!
        opps_bad_50, _ = dls.detect_family_h_weather_measurable([m_high_nr, m_low_lte_50], books)
        self.assertEqual([o for o in opps_bad_50 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B") or o.proof.min_state_net_payoff_usd > 0], [])

        opps_bad, _ = dls.detect_family_h_weather_measurable([m_low_50, m_high_gte_nr], books)
        self.assertEqual([o for o in opps_bad if o.proof.opportunity_class in ("CLASS_A", "CLASS_B") or o.proof.min_state_net_payoff_usd > 0], [])

    def test_08_synth_split_mixed_negrisk_routing_and_ftp_classification(self) -> None:
        class _DummyExec:
            dry_run = True
            def execute_v8_binary_synth_acquisition(self, *a, **kw):
                return {}
            def execute_snipe_order(self, *a, **kw):
                return {}
            def _resolve_v8_synth_cfg(self):
                return {"synth_split_min_savings_bps": 12.0, "synth_split_min_opp_depth_mult": 2.0, "synth_split_min_relayer_quota_headroom": 2}
            def _resolve_live_synth_router_enabled(self, _cfg):
                return True
            def _has_pre_split_complete_set_inventory(self, *a, **kw):
                return True

        class _DummyHarv:
            dry_run = True
            executor = _DummyExec()
            _last_known_collateral = 263.94
            live_bankroll = 263.94

        s1 = {
            "m_a": "m_nr", "m_b": "m_non_nr", "tok_a": "ta", "tok_b": "tb",
            "fr_a": 0.07, "fr_b": 0.07, "fe_a": 1.0, "fe_b": 1.0, "lbl_a": "NO", "lbl_b": "YES",
            "now_ts": time.time(),
            "candidate_box": {
                "enable_synth_split_router_dry_run": True,
                "leg_a_neg_risk": True,
                "leg_b_neg_risk": False,
                "leg_a_condition_id": "0xca",
                "leg_b_condition_id": "0xcb",
                "leg_a_side": "NO",
                "leg_b_side": "YES",
            },
        }
        s2 = {"need_books": True, "need_sep_opp": True, "opp_a": "oa", "opp_b": "ob", "target_budget": 20.0, "rem_tte_s": 3600.0}
        bk_a = {"asks": [{"price": "0.94", "size": "100"}], "bids": [{"price": "0.93", "size": "100"}], "tick_size": "0.01"}
        bk_oa = {"asks": [{"price": "0.07", "size": "100"}], "bids": [{"price": "0.05", "size": "100"}], "tick_size": "0.01"}
        bk_b = {"asks": [{"price": "0.020", "size": "100"}], "bids": [{"price": "0.015", "size": "100"}], "tick_size": "0.01"}
        bk_ob = {"asks": [{"price": "0.985", "size": "100"}], "bids": [{"price": "0.980", "size": "100"}], "tick_size": "0.01"}
        plan_info = rp.evaluate_d1_box_synth_split_upgrade(
            _DummyHarv(),
            s1=s1,
            s2=s2,
            bk_a=bk_a,
            bk_b=bk_b,
            bk_oa=bk_oa,
            bk_ob=bk_ob,
            direct_filled=False,
            live_walk_cap=0.990,
        )
        self.assertIsNotNone(plan_info)
        self.assertEqual(plan_info["legs"][0]["route"].recommended_route, "DIRECT_ASK")
        self.assertEqual(plan_info["legs"][1]["route"].recommended_route, "SYNTH_SPLIT_SELL")

        # Also test DormantOpportunityStore.export_fast_rescan_tokens emits two_leg_box_specs for near-miss M2 boxes
        with tempfile.TemporaryDirectory() as td:
            rescan_p = Path(td) / "dormant_fast_rescan_tokens.json"
            store = ftp.DormantOpportunityStore(Path(td) / "dormant_store.json")
            store.entries["m2_b3_near"] = ftp.DormantOpportunityEntry(
                candidate_id="m2_b3_near",
                family_code="F",
                sub_type="B3_BARRIER_MONO_BOX",
                title_summary="GOOGL B3 near miss",
                market_ids=("gm1", "gm2"),
                event_ids=("ev_g",),
                instrument_ids=("tok_g1", "tok_g2"),
                dormant_reason="DEFICIT_WITHIN_350BPS",
                gap_to_breakeven_bps=25.0,
                best_gap_to_breakeven_bps=25.0,
                book_top_signature={},
                structure_dict=None,
                first_stored_ts=1000.0,
                last_checked_ts=1000.0,
            )
            toks = store.export_fast_rescan_tokens(rescan_p)
            self.assertEqual(set(toks), {"tok_g1", "tok_g2"})
            payload = json.loads(rescan_p.read_text(encoding="utf-8"))
            self.assertEqual(payload.get("two_leg_box_spec_count"), 1)

        # Classification check in full_throttle_pipeline
        class _Leg:
            def __init__(self, tid: str, mid: str):
                self.action_type = "BUY_CLOB"
                self.instrument_id = tid
                self.market_id = mid
                self.weight = 1.0

        class _Rec:
            def __init__(self, sub_type: str, family_code: str = "F", candidate_id: str = "cid"):
                self.sub_type = sub_type
                self.family_code = family_code
                self.candidate_id = candidate_id
                self.market_ids = ("m1", "m2")

        legs_2 = [_Leg("t1", "m1"), _Leg("t2", "m2")]
        self.assertEqual(
            ftp.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                _Rec("GAS_CROSS_HORIZON_R0"), legs_2, legs_2, {}, {}
            ),
            ("LADDER_MONO", "GAS_CROSS_HORIZON_AND_LADDER_R0"),
        )
        self.assertEqual(
            ftp.HarvesterCandidateBridge._classify_harvester_box_and_sleeve(
                _Rec("WX_HIGH_LOW_NEGRISK_CORRIDOR", "H"), legs_2, legs_2, {}, {}
            ),
            ("MACRO_DOMINANCE", "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0"),
        )

    def test_09_m1_followups_cl1_deterministic_clinch_and_sl_u_normalization(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cand_p = tmp / "cands.jsonl"
            state_p = tmp / "state.json"
            with patch.object(a124, "D1_LIVE_CANDIDATES_FILE", cand_p), patch.object(a124, "STATE_FILE", state_p):
                d = a124.Alpha124ShadowDaemon(single_scan=True)
                now_s = time.time()
                bk_w = {"asks": [{"price": "0.97", "size": "50"}], "bids": [{"price": "0.95", "size": "50"}]}
                bk_o = {"asks": [{"price": "0.05", "size": "50"}], "bids": [{"price": "0.01", "size": "50"}]}
                ok = d.emit_live_single_leg_lock_candidate(
                    sleeve_source="CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
                    asset="SOCCER",
                    dedupe_key="CL1_TEST_999",
                    token_id="tok_w",
                    opp_token_id="tok_o",
                    market_id="m_cl1",
                    condition_id="0xcl1",
                    side_label="OVER",
                    display_label="Test CL1 Final",
                    bk_win=bk_w,
                    bk_opp=bk_o,
                    fee_rate=0.0,
                    fee_exponent=1.0,
                    neg_risk=False,
                    close_ts=now_s + 600.0,
                    now_ts=now_s,
                    max_lock_eff_px=0.982,
                    max_opp_bid=0.025,
                    hold_to_maturity=True,
                    p_model=0.999,
                    deterministic_clinch_verified=True,
                )
                self.assertTrue(ok)
                row = json.loads(cand_p.read_text(encoding="utf-8").strip())
                self.assertTrue(row.get("deterministic_clinch_verified"))

                # Follow-up #3: sl_u normalization in is_sleeve_grad8_ready
                d.closed_positions = [
                    {
                        "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                        "won": True,
                        "entry_eff_px_t1000": 0.96,
                        "tier_pnls_usd": {"T1000": 2.0},
                        "closed_ts": now_s - 60.0,
                    }
                    for _ in range(8)
                ]
                with patch.object(rp, "get_alpha124_sleeve_rollup", return_value=("", 0, 0, 0.0, 0.0, 0.0, 0.0, 0.0)):
                    self.assertTrue(d.is_sleeve_grad8_ready("  d1_same_oracle_dominance_box  "))

    def test_10_frechet_negation_numeric_cutoff_and_rule_compatibility_regressions(self) -> None:
        now_s = time.time()
        desc = "Official Federal Reserve confirmation."
        src = "https://www.federalreserve.gov"
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))

        # 1. Negated marginal ("not") vs positive conjunction
        m_ab = _mk_canon(mid="fr_pos_ab", q="Will the Federal Reserve cut interest rates by 25bps in June AND inflation stay below 3%?", desc=desc, src=src, yt="y_pab", nt="n_pab", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_not_a = _mk_canon(mid="fr_neg_a", q="Will the Federal Reserve not cut interest rates by 25bps in June?", desc=desc, src=src, yt="y_na", nt="n_na", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_fail_a = _mk_canon(mid="fr_fail_a", q="Will the Federal Reserve fail to cut interest rates by 25bps in June?", desc=desc, src=src, yt="y_fa", nt="n_fa", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_never_ab = _mk_canon(mid="fr_never_ab", q="Will the Federal Reserve never cut interest rates by 25bps in June AND inflation stay below 3%?", desc=desc, src=src, yt="y_nab", nt="n_nab", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_pos_a = _mk_canon(mid="fr_pos_a", q="Will the Federal Reserve cut interest rates by 25bps in June?", desc=desc, src=src, yt="y_pa", nt="n_pa", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_50bps_a = _mk_canon(mid="fr_50_a", q="Will the Federal Reserve cut interest rates by 50bps in June?", desc=desc, src=src, yt="y_50a", nt="n_50a", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_july_a = _mk_canon(mid="fr_jul_a", q="Will the Federal Reserve cut interest rates by 25bps in July?", desc=desc, src=src, yt="y_ja", nt="n_ja", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_late_ab = _mk_canon(mid="fr_late_ab", q="Will the Federal Reserve cut interest rates by 25bps in June AND inflation stay below 3%?", desc=desc, src=src, yt="y_lab", nt="n_lab", fee_bps=400.0, end_ts=now_s + 30 * 86400.0)
        bks = {
            t: _mk_book(t, "m", [(0.40, 50.0)], fee_rate_bps=400.0, now_ts=now_s)
            for t in ("y_pab", "n_pab", "y_na", "n_na", "y_fa", "n_fa", "y_nab", "n_nab", "y_pa", "n_pa", "y_50a", "n_50a", "y_ja", "n_ja", "y_lab", "n_lab")
        }
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_ab, m_not_a], bks, ver, now_ts=now_s), [])
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_ab, m_fail_a], bks, ver, now_ts=now_s), [])
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_never_ab, m_pos_a], bks, ver, now_ts=now_s), [])
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_ab, m_50bps_a], bks, ver, now_ts=now_s), [])
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_ab, m_july_a], bks, ver, now_ts=now_s), [])
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_late_ab, m_pos_a], bks, ver, now_ts=now_s), [])

        # _rule_compatibility_issues checks end_ts mismatch and "" vs "none" fallback_resolution_type
        self.assertTrue(v7m._rule_compatibility_issues([m_pos_a, m_late_ab]))
        m_fb_none = _mk_canon(mid="fb1", q="A?", desc=desc, src=src, yt="y1", nt="n1", end_ts=now_s + 86400.0)
        m_fb_empty = _mk_canon(mid="fb2", q="B?", desc=desc, src=src, yt="y2", nt="n2", end_ts=now_s + 86400.0)
        object.__setattr__(m_fb_none, "fallback_resolution_type", "none")
        self.assertTrue(v7m._rule_compatibility_issues([m_fb_none, m_fb_empty]))

    def test_11_v7_mbkt_negrisk_no_all_yes_void_trap_rejected(self) -> None:
        now_s = time.time()
        d5 = _dyn_date(now_s, 5)
        desc = "Resolves by Binance BTCUSDT 1m candle close."
        m_lt84 = _mk_canon(mid="nr_lt84", q=f"Will BTC be below $84,000 on {d5}?", desc=desc, neg_risk=True, nr_gid="nr_void_g", yt="y_nr_lt84", nt="n_nr_lt84", end_ts=now_s + 86400.0)
        m_rng = _mk_canon(mid="nr_rng", q=f"Will BTC be between $84,000 and $86,000 on {d5}?", group_title="$84,000-$86,000", desc=desc + " if price falls exactly between two brackets it resolves to the higher range bracket.", neg_risk=True, nr_gid="nr_void_g", yt="y_nr_rng", nt="n_nr_rng", end_ts=now_s + 86400.0)
        m_gte86 = _mk_canon(mid="nr_gte86", q=f"Will BTC be $86,000 or above on {d5}?", desc=desc, neg_risk=True, nr_gid="nr_void_g", yt="y_nr_gte86", nt="n_nr_gte86", end_ts=now_s + 86400.0)
        books = {
            "y_nr_lt84": _mk_book("y_nr_lt84", "nr_lt84", [(0.25, 50.0)], [(0.23, 50.0)], now_ts=now_s),
            "n_nr_lt84": _mk_book("n_nr_lt84", "nr_lt84", [(0.76, 50.0)], [(0.74, 50.0)], now_ts=now_s),
            "y_nr_rng": _mk_book("y_nr_rng", "nr_rng", [(0.25, 50.0)], [(0.23, 50.0)], now_ts=now_s),
            "n_nr_rng": _mk_book("n_nr_rng", "nr_rng", [(0.76, 50.0)], [(0.74, 50.0)], now_ts=now_s),
            "y_nr_gte86": _mk_book("y_nr_gte86", "nr_gte86", [(0.25, 50.0)], [(0.23, 50.0)], now_ts=now_s),
            "n_nr_gte86": _mk_book("n_nr_gte86", "nr_gte86", [(0.76, 50.0)], [(0.74, 50.0)], now_ts=now_s),
        }
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))
        res = v7m.detect_m_bucket_interval_partition_arbs([m_lt84, m_rng, m_gte86], books, verifier=ver, now_ts=now_s)
        all_yes = [
            r for r in res
            if r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
            and all(lg.instrument_id.startswith("y_") for lg in r.candidate.legs)
        ]
        self.assertEqual(all_yes, [])

    def test_12_b3_filters_augmented_other_closed_on_nasdaq_and_negrisk_id_parity(self) -> None:
        # 1. "on Nasdaq" in monthly title must infer MONTHLY (not DAILY)
        asset, horizon, _ = r3._infer_hit_asset_and_horizon({"slug": "nvda-hit-nov", "title": "What price will NVDA hit on Nasdaq in November 2026?"})
        self.assertEqual((asset, horizon), ("NVDA", "MONTHLY"))

        # 2. Augmented / other / closed / inactive events must be filtered out
        bad_evs = [
            {
                "id": "ev_aug", "slug": "nvda-hit-price-monthly", "title": "What price will NVDA hit?", "tags": [{"slug": "hit-price"}],
                "negRiskAugmented": True, "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z",
                "markets": [{"id": "m_a1", "question": "Will NVDA reach $140?", "clobTokenIds": ["y1", "n1"]}],
            },
            {
                "id": "ev_closed", "slug": "nvda-hit-price-closed", "title": "What price will NVDA hit?", "tags": [{"slug": "hit-price"}],
                "closed": False, "active": True, "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z",
                "markets": [
                    {"id": "m_c1", "question": "Will NVDA reach $140?", "clobTokenIds": ["y2", "n2"], "closed": True, "outcomePrices": ["0.5", "0.5"]},
                    {"id": "m_c2", "question": "Will NVDA reach $150?", "clobTokenIds": ["y3", "n3"], "active": False},
                    {"id": "m_c3", "question": "Will NVDA reach $160?", "clobTokenIds": ["y4", "n4"], "enableOrderBook": False},
                    {"id": "m_c4", "question": "Will NVDA reach $170?", "clobTokenIds": ["y5", "n5"], "negRiskOther": True},
                    {"id": "m_c5", "question": "Will NVDA reach $180?", "clobTokenIds": ["y6", "n6"], "isPlaceholder": True},
                ],
            },
        ]
        self.assertEqual(r3.discover_hit_price_events_by_tag(bad_evs), [])

        # 3. Cross-event neg_risk=True distinct neg_risk_market_id must return []
        rows_nr_diff = [
            {"direction": "UP", "strike": 100.0, "market_id": "m1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0, "neg_risk": True, "neg_risk_market_id": "nr_a"},
            {"direction": "UP", "strike": 110.0, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1000.0, "end_ts": 9000.0, "neg_risk": True, "neg_risk_market_id": "nr_b"},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_nr_diff, fee_rate=0.04, max_box_cost_net=0.995), [])

        # 4. evaluate_d1_box_synth_split_upgrade blocks nested both-neg_risk defensively
        class _DummyExec:
            dry_run = True
            def execute_v8_binary_synth_acquisition(self, *a, **kw):
                return {}
            def execute_snipe_order(self, *a, **kw):
                return {}
        class _DummyHarv:
            dry_run = True
            executor = _DummyExec()
        res_nested_nr = rp.evaluate_d1_box_synth_split_upgrade(
            _DummyHarv(),
            s1={"m_a": "ma", "m_b": "mb", "candidate_box": {"enable_synth_split_router_dry_run": True, "leg_a": {"neg_risk": True}, "leg_b": {"neg_risk": True}}},
            s2={"need_books": True, "need_sep_opp": True, "opp_a": "oa", "opp_b": "ob"},
            bk_a={}, bk_b={}, bk_oa={}, bk_ob={}, direct_filled=False, live_walk_cap=0.990,
        )
        self.assertIsNone(res_nested_nr)

    def test_13_gas_r0_obs_mode_missing_win_start_and_contraction_negations(self) -> None:
        now_s = time.time()
        d4 = _dyn_date(now_s, 4, with_year=True)
        d11 = _dyn_date(now_s, 11, with_year=True)
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))

        # 1. Touch "hit ... by <d4>" vs point-date "be above ... on <d11>" -> []
        m_touch = _mk_canon(mid="g_t", q=f"Will Henry Hub natural gas hit $3.50 by {d4}?", desc="CME Henry Hub settlement.", src="https://www.cmegroup.com", yt="yt", nt="nt", fee_bps=400.0, end_ts=now_s + 4 * 86400.0)
        object.__setattr__(m_touch, "start_ts", None)
        m_pt = _mk_canon(mid="g_p", q=f"Will Henry Hub natural gas be above $3.25 on {d11}?", desc="CME Henry Hub settlement.", src="https://www.cmegroup.com", yt="yp", nt="np", fee_bps=400.0, end_ts=now_s + 11 * 86400.0)

        # 2. "reach $3.80 by May 20, 2026" (start_ts=None) vs "reach $3.80 in May 2026" -> []
        m_by = _mk_canon(mid="g_by", q="Will US AAA regular gas reach $3.80 by May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yby", nt="nby", fee_bps=400.0, end_ts=now_s + 4 * 86400.0)
        object.__setattr__(m_by, "start_ts", None)
        m_in = _mk_canon(mid="g_in", q="Will US AAA regular gas reach $3.80 in May 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yin", nt="nin", fee_bps=400.0, end_ts=now_s + 11 * 86400.0)

        # 3. Contraction negation "doesn't reach" -> []
        m_neg = _mk_canon(mid="g_neg", q="Will US AAA regular gas stay if it doesn't reach $3.80 in May 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yng", nt="nng", fee_bps=400.0, end_ts=now_s + 11 * 86400.0)
        bks = {t: _mk_book(t, "m", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_s) for t in ("yt", "nt", "yp", "np", "yby", "nby", "yin", "nin", "yng", "nng")}
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_touch, m_pt], bks, verifier=ver, now_ts=now_s), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_by, m_in], bks, verifier=ver, now_ts=now_s), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_neg, m_in], bks, verifier=ver, now_ts=now_s), [])

    def test_14_wx_paren_icao_hijack_and_h3bc_independent_5050_void_rejected(self) -> None:
        now_s = time.time()
        m_nyc = _mk_canon(
            mid="wx_nyc_july", q="Will the highest temperature in NYC (July) on July 20, 2026 be 54-55°F?", group_title="54-55°F",
            desc="Official temperature.", src="", neg_risk=True, nr_gid="nr_ny", yt="y_ny", nt="n_ny", fee_bps=500.0, end_ts=now_s + 86400.0,
        )
        m_chi = _mk_canon(
            mid="wx_chi_july", q="Will the lowest temperature in Chicago (July) on July 20, 2026 be 56-57°F?", group_title="56-57°F",
            desc="Official temperature.", src="", neg_risk=True, nr_gid="nr_chi", yt="y_chi", nt="n_chi", fee_bps=500.0, end_ts=now_s + 86400.0,
        )
        pw_nyc = dls.parse_weather_measurable_contract(m_nyc)
        self.assertIsNotNone(pw_nyc)
        self.assertFalse(pw_nyc.station_explicit)
        self.assertEqual(pw_nyc.station_or_agency, "NYC_UNSPECIFIED_STATION")
        bks = {
            "y_ny": _mk_book("y_ny", "wx_nyc_july", [(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "n_ny": _mk_book("n_ny", "wx_nyc_july", [(0.45, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "y_chi": _mk_book("y_chi", "wx_chi_july", [(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "n_chi": _mk_book("n_chi", "wx_chi_july", [(0.45, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
        }
        opps_city, _ = dls.detect_family_h_weather_measurable([m_nyc, m_chi], bks)
        self.assertEqual([o for o in opps_city if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [])

    def test_15_stage_c_gas1_gate_v7_lp_alignment_and_alpha124_proven_math_sleeves(self) -> None:
        rb = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))["riskless_boxes"]
        self.assertIn("GAS1_AAA_GASOLINE_LOCK", {str(x).upper() for x in rb["paused_riskless_sleeves"]})
        for s_set in (
            st_c.PURE_RISKLESS_DOMINANCE_AND_MERGE_SLEEVES,
            st_c.FULL_THROTTLE_CERTIFIED_2LEG_SLEEVES,
            st_c.HEALTHY_R0_DECOUPLED_SLEEVES,
            st_c.INVENTORY_BACKED_MAKER_R0_SLEEVES,
            st_c.STANDING_MANDATE_R0_BOX_SLEEVES,
        ):
            self.assertIn("V7_POLYTOPE_LP_ARB", s_set)

        class _H:
            dry_run = False
            enforce_standing_r0_mandate = True
            def _live_sleeve_graduation_stats(self, _s):
                return (0, 0, 0, 0.0)
            def _is_v5_unleashed_active(self):
                return True

        now_s = time.time()
        for sl_var in ("GAS1_AAA_GASOLINE_LOCK", "gas1_aaa_gasoline_lock", " gas1_aaa_gasoline_lock "):
            for btype in ("SINGLE_LEG_LOCK", "DOMINANCE", "LADDER_MONO"):
                ok_g, _, rsn_g = st_c.evaluate_d1_and_r0_box_graduation_gate(
                    _H(),
                    {"expiry_ts": now_s + 3600.0, "box_cost_net": 0.96, "p_model": 1.0},
                    box_type=btype,
                    sleeve_src=sl_var,
                    cand_asset="GAS",
                    zero_fee_box=False,
                    zf_c1_merge_ok=False,
                    zf1_cap=0.99,
                    ft_cert_2l=False,
                    by_sl_map={},
                    by_da_map={},
                    exp_d1=set(),
                    rb_gov_m=rb,
                    rcfg_b1={},
                    enforce_paused_rb=True,
                    riskless_only_mode=True,
                    now_ts=now_s,
                )
                self.assertFalse(ok_g, f"{sl_var!r}/{btype} leaked: {rsn_g}")

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            with patch.object(a124, "D1_LIVE_CANDIDATES_FILE", tmp / "cands.jsonl"), patch.object(a124, "STATE_FILE", tmp / "state.json"):
                d = a124.Alpha124ShadowDaemon(single_scan=False)
                for sl_m2 in (
                    "B3_BARRIER_MONO_BOX",
                    "GAS_CROSS_HORIZON_AND_LADDER_R0",
                    "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0",
                    "V7_MBKT_INTERVAL_PARTITION",
                    "V7_FRECHET_POLYTOPE_ARB",
                    "V7_POLYTOPE_LP_ARB",
                ):
                    self.assertTrue(d._can_emit_zero_loss_math_live(sl_m2, now_s + 3600.0, now_s, p_model=1.0), sl_m2)
                    for tier in ("T100", "T1000", "T5000"):
                        self.assertIn(sl_m2, a124.BANKROLL_TICKETS[tier])

    def test_16_iter2_frechet_exact_token_negation_disjunction_and_positive_control(self) -> None:
        now_s = time.time()
        desc = "Official market settlement rules apply."
        src = "https://www.reuters.com"
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))

        neg_pairs = [
            (
                "above_vs_below",
                "Will the official Binance spot closing price of Bitcoin finish above 100000 USD on November 30 2026 AND ETH hit $4,000?",
                "Will the official Binance spot closing price of Bitcoin finish below 100000 USD on November 30 2026?",
            ),
            (
                "cut_vs_hike",
                "Will the Federal Reserve Open Market Committee vote to cut benchmark policy rates in December 2026 AND CPI stay under 3%?",
                "Will the Federal Reserve Open Market Committee vote to hike benchmark policy rates in December 2026?",
            ),
            (
                "before_vs_after",
                "Will the United States Congress pass the federal spending bill before the November 2026 midterm election AND GDP exceed 2%?",
                "Will the United States Congress pass the federal spending bill after the November 2026 midterm election?",
            ),
            (
                "btc_vs_eth",
                "Will the official Coinbase spot settlement price of BTC exceed 5000 USD on December 31 2026 AND SOL hit $300?",
                "Will the official Coinbase spot settlement price of ETH exceed 5000 USD on December 31 2026?",
            ),
            (
                "word_order_swap",
                "Will Trump defeat Harris in the hypothetical national popular vote poll before December 2026 AND turnout exceed 60%?",
                "Will Harris defeat Trump in the hypothetical national popular vote poll before December 2026?",
            ),
            (
                "comparator_flip",
                "Will headline annual United States CPI inflation print <= 2.5% in November 2026 AND Fed cut 25bps?",
                "Will headline annual United States CPI inflation print >= 2.5% in November 2026?",
            ),
            (
                "preposition_flip",
                "Will Bitcoin trade at 100000 USD on Nov 30 2026 at noon AND ETH hit $4,000?",
                "Will Bitcoin trade at 100000 USD by Nov 30 2026 at noon?",
            ),
            (
                "unable_to",
                "Will the Senate coalition agree to cut federal discretionary spending levels before December 31 2026 AND CPI drop?",
                "Will the Senate coalition be unable to agree to cut federal discretionary spending levels before December 31 2026?",
            ),
            (
                "failing_to",
                "Will the House committee vote to pass the annual defense authorization bill before December 31 2026 AND CPI drop?",
                "Will the House committee be failing to vote to pass the annual defense authorization bill before December 31 2026?",
            ),
            (
                "refuse_to",
                "Will the central bank board vote to ratify the emergency liquidity facility before December 31 2026 AND CPI drop?",
                "Will the central bank board refuse to vote to ratify the emergency liquidity facility before December 31 2026?",
            ),
            (
                "unlikely",
                "Will the national statistics office revise third quarter GDP growth higher before December 2026 AND CPI drop?",
                "Is it unlikely the national statistics office revise third quarter GDP growth higher before December 2026?",
            ),
            (
                "miss",
                "Will the treasury auction hit the primary dealer demand target before December 31 2026 AND yields drop?",
                "Will the treasury auction miss the primary dealer demand target before December 31 2026?",
            ),
            (
                "fails_standalone",
                "Will the bipartisan energy bill passes the final Senate floor vote before December 31 2026 AND gas drop?",
                "Will the bipartisan energy bill fails the final Senate floor vote before December 31 2026?",
            ),
            (
                "failed_standalone",
                "Will the EU parliament approves the digital asset framework before December 31 2026 AND BTC rise?",
                "Will the EU parliament failed the digital asset framework before December 31 2026?",
            ),
            (
                "non_hyphen",
                "Will the binding climate accord take effect across G7 nations before December 31 2026 AND oil fall?",
                "Will the non-binding climate accord take effect across G7 nations before December 31 2026?",
            ),
            (
                "reject",
                "Will the energy regulator approve the northern pipeline expansion permit before December 31 2026 AND gas drop?",
                "Will the energy regulator reject the northern pipeline expansion permit before December 31 2026?",
            ),
            (
                "marginal_or",
                "Will Bitcoin reach $100,000 in December 2026 AND Ethereum reach $4,000?",
                "Will Bitcoin reach $100,000 in December 2026 or Ethereum reach $4,000?",
            ),
        ]
        for label, q_ab, q_m in neg_pairs:
            m_ab = _mk_canon(mid=f"fr_{label}_ab", q=q_ab, desc=desc, src=src, yt=f"y_{label}_ab", nt=f"n_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m_m = _mk_canon(mid=f"fr_{label}_m", q=q_m, desc=desc, src=src, yt=f"y_{label}_m", nt=f"n_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bks = {
                f"y_{label}_ab": _mk_book(f"y_{label}_ab", m_ab.market_id, [(0.60, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"n_{label}_ab": _mk_book(f"n_{label}_ab", m_ab.market_id, [(0.40, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"y_{label}_m": _mk_book(f"y_{label}_m", m_m.market_id, [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"n_{label}_m": _mk_book(f"n_{label}_m", m_m.market_id, [(0.55, 50.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m_ab, m_m], bks, ver, now_ts=now_s), [], f"Probe {label} leaked!")

        # Positive control: leading Will + $100,000 vs 100000 + trailing punctuation
        m_pos_ab = _mk_canon(mid="fr_pos_c_ab", q="Will Bitcoin price close above $100,000 AND Fed cut 25bps?", desc=desc, src=src, yt="ypc_ab", nt="npc_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_pos_m = _mk_canon(mid="fr_pos_c_m", q="Bitcoin price close above $100000?", desc=desc, src=src, yt="ypc_m", nt="npc_m", fee_bps=400.0, end_ts=now_s + 86400.0)
        bks_pos = {
            "ypc_ab": _mk_book("ypc_ab", "fr_pos_c_ab", [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "npc_ab": _mk_book("npc_ab", "fr_pos_c_ab", [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "ypc_m": _mk_book("ypc_m", "fr_pos_c_m", [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "npc_m": _mk_book("npc_m", "fr_pos_c_m", [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        res_pos = r3.extract_frechet_conjunction_candidates([m_pos_ab, m_pos_m], bks_pos, ver, now_ts=now_s)
        self.assertEqual(len(res_pos), 1)
        self.assertGreater(res_pos[0].proof.min_state_net_payoff_usd, 0.0)

    def test_17_iter2_b3_cross_event_asset_and_accepting_orders_filters(self) -> None:
        # 1. neg_risk=False with differing event_id, half-missing event_id, or differing asset -> []
        rows_diff_ev = [
            {"direction": "UP", "strike": 100.0, "market_id": "m1", "event_id": "ev_NVDA", "asset": "NVDA", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0, "neg_risk": False},
            {"direction": "UP", "strike": 110.0, "market_id": "m2", "event_id": "ev_AAPL", "asset": "AAPL", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1000.0, "end_ts": 9000.0, "neg_risk": False},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_diff_ev, fee_rate=0.04, max_box_cost_net=0.995), [])

        rows_half_ev = [
            {"direction": "UP", "strike": 100.0, "market_id": "m1", "event_id": "ev_NVDA", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0, "neg_risk": False},
            {"direction": "UP", "strike": 110.0, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1000.0, "end_ts": 9000.0, "neg_risk": False},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_half_ev, fee_rate=0.04, max_box_cost_net=0.995), [])

        rows_diff_asset = [
            {"direction": "UP", "strike": 100.0, "market_id": "m1", "asset": "NVDA", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0, "neg_risk": False},
            {"direction": "UP", "strike": 110.0, "market_id": "m2", "asset": "AAPL", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1000.0, "end_ts": 9000.0, "neg_risk": False},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_diff_asset, fee_rate=0.04, max_box_cost_net=0.995), [])

        rows_no_accept = [
            {"direction": "UP", "strike": 100.0, "market_id": "m1", "acceptingOrders": False, "yes_token": "y1", "no_token": "n1", "ask_yes": 0.45, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0},
            {"direction": "UP", "strike": 110.0, "market_id": "m2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.45, "start_ts": 1000.0, "end_ts": 9000.0},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_no_accept, fee_rate=0.04, max_box_cost_net=0.995), [])

        # 2. acceptingOrders=False at event level and market level -> []
        ev_no_acc_ev = {
            "id": "ev_noacc", "slug": "nvda-hit-price-monthly", "title": "What price will NVDA hit?", "tags": [{"slug": "hit-price"}],
            "acceptingOrders": False, "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z",
            "markets": [{"id": "m_na1", "question": "Will NVDA reach $140?", "clobTokenIds": ["y1", "n1"]}],
        }
        ev_no_acc_mkt = {
            "id": "ev_noacc_m", "slug": "nvda-hit-price-monthly", "title": "What price will NVDA hit?", "tags": [{"slug": "hit-price"}],
            "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z",
            "markets": [{"id": "m_na2", "question": "Will NVDA reach $140?", "clobTokenIds": ["y2", "n2"], "acceptingOrders": False}],
        }
        self.assertEqual(bo.parse_hit_event(ev_no_acc_ev, "NVDA", "MONTHLY", "nvda-hit-price-monthly"), [])
        self.assertEqual(bo.parse_hit_event(ev_no_acc_mkt, "NVDA", "MONTHLY", "nvda-hit-price-monthly"), [])
        self.assertEqual(r3.discover_hit_price_events_by_tag([ev_no_acc_ev, ev_no_acc_mkt]), [])

    def test_18_iter2_gas_cross_event_voids_oct_in_month_and_obs_mode(self) -> None:
        from datetime import datetime as _dt
        ny = macro.NY_TZ
        now_nov = _dt(2026, 11, 2, 12, 0, tzinfo=ny).timestamp()
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_nov))

        # 1. Cross-event 50_50 + 50_50 in A_IMPLIES_B and GAS_CROSS_HORIZON_R0_ME -> []
        m_g1 = _mk_canon(mid="g_ev1", event_id="ev_g1", q="Will US regular gas reach $3.50 by Nov 23, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg1", nt="ng1", fee_bps=400.0, start_ts=now_nov - 86400.0, end_ts=now_nov + 20 * 86400.0)
        m_g2 = _mk_canon(mid="g_ev2", event_id="ev_g2", q="Will US regular gas reach $3.25 by Nov 30, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg2", nt="ng2", fee_bps=400.0, start_ts=now_nov - 2 * 86400.0, end_ts=now_nov + 27 * 86400.0)
        m_g1_nr = _mk_canon(mid="g_ev1_nr", event_id="ev_g1_nr", q="Will US regular gas reach $3.50 by Nov 23, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", neg_risk=True, nr_gid="nr_gas_1", yt="yg1_nr", nt="ng1_nr", fee_bps=400.0, start_ts=now_nov - 86400.0, end_ts=now_nov + 20 * 86400.0)
        m_me1 = _mk_canon(mid="g_me1", event_id="ev_me1", q="Will US regular gas be between $3.00 and $3.20 by Nov 23, 2026?", desc="AAA regular gas strictly below upper.", src="https://gasprices.aaa.com/", yt="yme1", nt="nme1", fee_bps=400.0, start_ts=now_nov - 86400.0, end_ts=now_nov + 20 * 86400.0)
        m_me2 = _mk_canon(mid="g_me2", event_id="ev_me2", q="Will US regular gas be between $3.40 and $3.60 by Nov 23, 2026?", desc="AAA regular gas strictly below upper.", src="https://gasprices.aaa.com/", yt="yme2", nt="nme2", fee_bps=400.0, start_ts=now_nov - 86400.0, end_ts=now_nov + 20 * 86400.0)

        # 2. Oct-created "in November 2026" vs "by Nov 10, 2026", and "by end of November 2026" (start_ts=None) vs "in November 2026" -> []
        oct_25 = _dt(2026, 10, 25, 12, 0, tzinfo=ny).timestamp()
        oct_28 = _dt(2026, 10, 28, 12, 0, tzinfo=ny).timestamp()
        m_nov10 = _mk_canon(mid="g_nov10", event_id="ev_oct", q="Will US regular gas hit $3.90 by Nov 10, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yn10", nt="nn10", fee_bps=400.0, start_ts=oct_28, end_ts=_dt(2026, 11, 10, 23, 59, tzinfo=ny).timestamp())
        m_in_nov = _mk_canon(mid="g_innov", event_id="ev_oct", q="Will US regular gas hit $3.80 in November 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yin_n", nt="nin_n", fee_bps=400.0, start_ts=oct_25, end_ts=_dt(2026, 11, 30, 23, 59, tzinfo=ny).timestamp())
        m_end_nov = _mk_canon(mid="g_endnov", event_id="ev_oct", q="Will US regular gas hit $3.80 by end of November 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yend_n", nt="nend_n", fee_bps=400.0, end_ts=_dt(2026, 11, 30, 23, 59, tzinfo=ny).timestamp())
        object.__setattr__(m_end_nov, "start_ts", None)

        # 3. obs_mode: close vs average / be above / settlement price vs average price -> []
        may_end = _dt(2027, 5, 31, 23, 59, tzinfo=ny).timestamp()
        may_start = _dt(2027, 5, 1, 0, 0, tzinfo=ny).timestamp()
        m_close = _mk_canon(mid="g_cls", event_id="ev_obs", q="Will US regular gas close above $3.80 in May 2027?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="ycls", nt="ncls", fee_bps=400.0, start_ts=may_start, end_ts=may_end)
        m_avg = _mk_canon(mid="g_avg", event_id="ev_obs", q="Will US regular gas average above $3.75 in May 2027?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yavg", nt="navg", fee_bps=400.0, start_ts=may_start, end_ts=may_end)
        m_be = _mk_canon(mid="g_be", event_id="ev_obs", q="Will US regular gas be above $3.75 in May 2027?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="ybe", nt="nbe", fee_bps=400.0, start_ts=may_start, end_ts=may_end)
        m_settle = _mk_canon(mid="g_set", event_id="ev_obs", q="Will US regular gas settlement price exceed $3.80 in May 2027?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yset", nt="nset", fee_bps=400.0, start_ts=may_start, end_ts=may_end)
        m_avgpx = _mk_canon(mid="g_avgpx", event_id="ev_obs", q="Will US regular gas average price exceed $3.75 in May 2027?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yavgp", nt="navgp", fee_bps=400.0, start_ts=may_start, end_ts=may_end)

        bks = {
            t: _mk_book(t, "m", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov)
            for t in ("yg1", "ng1", "yg2", "ng2", "yg1_nr", "ng1_nr", "yme1", "nme1", "yme2", "nme2", "yn10", "nn10", "yin_n", "nin_n", "yend_n", "nend_n", "ycls", "ncls", "yavg", "navg", "ybe", "nbe", "yset", "nset", "yavgp", "navgp")
        }
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g1, m_g2], bks, verifier=ver, now_ts=now_nov), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g1_nr, m_g2], bks, verifier=ver, now_ts=now_nov), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_me1, m_me2], bks, verifier=ver, now_ts=now_nov), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_nov10, m_in_nov], bks, verifier=ver, now_ts=now_nov), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_end_nov, m_in_nov], bks, verifier=ver, now_ts=now_nov), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_close, m_avg], bks, verifier=ver, now_ts=may_start + 3600.0), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_close, m_be], bks, verifier=ver, now_ts=may_start + 3600.0), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_settle, m_avgpx], bks, verifier=ver, now_ts=may_start + 3600.0), [])

    def test_19_iter2_wx_uppercase_english_paren_words_rejected_and_known_icaos_accepted(self) -> None:
        now_s = time.time()
        for word in ("ZONE", "ZERO", "KING", "REAL", "REST", "EDGE"):
            m_w = _mk_canon(
                mid=f"wx_{word}",
                q=f"Will the highest temperature in NYC ({word}) on July 20, 2026 be 54-55°F?",
                group_title="54-55°F",
                desc="Official temperature.",
                src="",
                neg_risk=True,
                nr_gid=f"nr_{word}",
                yt=f"y_{word}",
                nt=f"n_{word}",
                fee_bps=500.0,
                end_ts=now_s + 86400.0,
            )
            pw = dls.parse_weather_measurable_contract(m_w)
            self.assertIsNotNone(pw)
            self.assertFalse(pw.station_explicit, f"({word}) wrongly marked explicit!")

        m_nyc_z = _mk_canon(mid="wx_nz", q="Highest temperature in NYC (ZONE) on July 20, 2026: 54-55°F?", group_title="54-55°F", desc="Official temperature.", src="", neg_risk=True, nr_gid="nr_nz", yt="ynz", nt="nnz", fee_bps=500.0, end_ts=now_s + 86400.0)
        m_chi_z = _mk_canon(mid="wx_cz", q="Lowest temperature in Chicago (ZONE) on July 20, 2026: 56-57°F?", group_title="56-57°F", desc="Official temperature.", src="", neg_risk=True, nr_gid="nr_cz", yt="ycz", nt="ncz", fee_bps=500.0, end_ts=now_s + 86400.0)
        bks = {
            "ynz": _mk_book("ynz", "wx_nz", [(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "nnz": _mk_book("nnz", "wx_nz", [(0.45, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "ycz": _mk_book("ycz", "wx_cz", [(0.55, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
            "ncz": _mk_book("ncz", "wx_cz", [(0.45, 50.0)], fee_rate_bps=500.0, now_ts=now_s),
        }
        opps_z, _ = dls.detect_family_h_weather_measurable([m_nyc_z, m_chi_z], bks)
        self.assertEqual([o for o in opps_z if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [])

        for icao in ("KLGA", "EDDM", "ZSJN", "FACT"):
            m_ok = _mk_canon(
                mid=f"wx_{icao}",
                q=f"Highest temperature in City ({icao}) on July 20, 2026: 54-55°F?",
                group_title="54-55°F",
                desc="Official temperature.",
                src="",
                neg_risk=True,
                nr_gid=f"nr_{icao}",
                yt=f"y_{icao}",
                nt=f"n_{icao}",
                fee_bps=500.0,
                end_ts=now_s + 86400.0,
            )
            pw_ok = dls.parse_weather_measurable_contract(m_ok)
            self.assertIsNotNone(pw_ok)
            self.assertTrue(pw_ok.station_explicit, f"({icao}) should be explicit!")
            self.assertEqual(pw_ok.station_or_agency, icao)

    def test_20_iter2_mbkt_cross_group_negrisk_no_partial_void_trap_and_positive_control(self) -> None:
        now_s = time.time()
        d5 = _dyn_date(now_s, 5)
        desc = "Resolves based on Binance BTCUSDT 1m candle close closing price; if price falls exactly between two brackets it resolves to the higher range bracket."
        desc_c = "Resolves based on Binance BTCUSDT 1m candle close closing price."
        m_nr1_rng = _mk_canon(mid="nr1_rng", q=f"Will BTC be between $84,000 and $86,000 on {d5}?", group_title="$84,000-$86,000", desc=desc, neg_risk=True, nr_gid="nrm_1", yt="y_nr1_rng", nt="n_nr1_rng", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_nr2_gt80 = _mk_canon(mid="nr2_gt80", q=f"Will BTC be above $80,000 on {d5}?", desc=desc_c, neg_risk=True, nr_gid="nrm_2", yt="y_nr2_gt80", nt="n_nr2_gt80", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_nr2_lt80 = _mk_canon(mid="nr2_lt80", q=f"Will BTC be below $80,000 on {d5}?", desc=desc_c, neg_risk=True, nr_gid="nrm_2", yt="y_nr2_lt80", nt="n_nr2_lt80", fee_bps=0.0, end_ts=now_s + 86400.0)
        bks = {
            "y_nr1_rng": _mk_book("y_nr1_rng", "nr1_rng", [(0.86, 100.0)], [(0.84, 100.0)], now_ts=now_s),
            "n_nr1_rng": _mk_book("n_nr1_rng", "nr1_rng", [(0.15, 100.0)], [(0.13, 100.0)], now_ts=now_s),
            "y_nr2_gt80": _mk_book("y_nr2_gt80", "nr2_gt80", [(0.30, 100.0)], [(0.28, 100.0)], now_ts=now_s),
            "n_nr2_gt80": _mk_book("n_nr2_gt80", "nr2_gt80", [(0.71, 100.0)], [(0.69, 100.0)], now_ts=now_s),
            "y_nr2_lt80": _mk_book("y_nr2_lt80", "nr2_lt80", [(0.71, 100.0)], [(0.69, 100.0)], now_ts=now_s),
            "n_nr2_lt80": _mk_book("n_nr2_lt80", "nr2_lt80", [(0.30, 100.0)], [(0.28, 100.0)], now_ts=now_s),
        }
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))
        res_trap = v7m.detect_m_bucket_interval_partition_arbs([m_nr1_rng, m_nr2_gt80, m_nr2_lt80], bks, verifier=ver, now_ts=now_s)
        leaks = [
            r for r in res_trap
            if r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
            and any(lg.instrument_id == "y_nr2_gt80" for lg in r.candidate.legs)
        ]
        self.assertEqual(leaks, [])

        # Positive control: cross-group NEGRISK_NO NO(<80k) + NO([84k,86k)) pays >= 1.0 in every domain & independent NEGRISK_NO void state!
        bks_pos = dict(bks)
        bks_pos["y_nr1_rng"] = _mk_book("y_nr1_rng", "nr1_rng", [(0.86, 100.0)], [(0.80, 100.0)], now_ts=now_s)
        bks_pos["y_nr2_lt80"] = _mk_book("y_nr2_lt80", "nr2_lt80", [(0.71, 100.0)], [(0.50, 100.0)], now_ts=now_s)
        bks_pos["n_nr2_lt80"] = _mk_book("n_nr2_lt80", "nr2_lt80", [(0.40, 100.0)], [(0.38, 100.0)], now_ts=now_s)
        res_pos = v7m.detect_m_bucket_interval_partition_arbs([m_nr1_rng, m_nr2_gt80, m_nr2_lt80], bks_pos, verifier=ver, now_ts=now_s)
        pos_no_no = [
            r for r in res_pos
            if r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)
            and {lg.instrument_id for lg in r.candidate.legs} == {"n_nr1_rng", "n_nr2_lt80"}
        ]
        self.assertTrue(pos_no_no)
        self.assertGreater(pos_no_no[0].proof.min_state_net_payoff_usd, 0.0)

    def test_21_iter3_void_refund_divergent_and_synth_nested_nr(self) -> None:
        now_s = time.time()
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))

        # 1. VOID_REFUND ("void ... refund" text) and DIVERGENT rejected across all 6 functions
        class _DivergentCanon(dls.CanonicalBinaryMarket):
            @property
            def cancel_rule_tag(self) -> str:
                return "DIVERGENT"

        def _mk_divergent(m: dls.CanonicalBinaryMarket) -> dls.CanonicalBinaryMarket:
            from dataclasses import fields as _dc_fields
            return _DivergentCanon(**{f.name: getattr(m, f.name) for f in _dc_fields(dls.CanonicalBinaryMarket)})

        desc_vr = "Resolves per Binance BTCUSDT 1m candle close; if postponed, market will void and refund all shares."
        m_vr_ab = _mk_canon(mid="vr_ab", q="Will BTC close above $90,000 AND ETH close above $3,000?", desc=desc_vr, yt="yvr_ab", nt="nvr_ab", end_ts=now_s + 86400.0)
        m_vr_a = _mk_canon(mid="vr_a", q="Will BTC close above $90,000?", desc=desc_vr, yt="yvr_a", nt="nvr_a", end_ts=now_s + 86400.0)
        m_div_ab = _mk_divergent(_mk_canon(mid="div_ab", q="Will BTC close above $90,000 AND ETH close above $3,000?", desc="Binance BTCUSDT 1m candle close.", yt="ydiv_ab", nt="ndiv_ab", end_ts=now_s + 86400.0))
        m_div_a = _mk_divergent(_mk_canon(mid="div_a", q="Will BTC close above $90,000?", desc="Binance BTCUSDT 1m candle close.", yt="ydiv_a", nt="ndiv_a", end_ts=now_s + 86400.0))

        bks = {
            t: _mk_book(t, "m", [(0.40, 60.0)], now_ts=now_s)
            for t in ("yvr_ab", "nvr_ab", "yvr_a", "nvr_a", "ydiv_ab", "ndiv_ab", "ydiv_a", "ndiv_a", "yz1", "nz1", "yz2", "nz2", "yd1", "nd1", "yd2", "nd2")
        }
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_vr_ab, m_vr_a], bks, ver, now_ts=now_s), [])
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_div_ab, m_div_a], bks, ver, now_ts=now_s), [])

        desc_btc_vr = "Resolves based on Binance BTCUSDT 1m candle close closing price; if interrupted, void and refund."
        m_z_lt = _mk_canon(mid="z_vr1", q="Will BTC close below $90,000 on Dec 31, 2026 at 12:00 PM ET?", desc=desc_btc_vr, yt="yz1", nt="nz1", end_ts=now_s + 86400.0)
        m_z_gt = _mk_canon(mid="z_vr2", q="Will BTC close above $90,000 on Dec 31, 2026 at 12:00 PM ET?", desc=desc_btc_vr, yt="yz2", nt="nz2", end_ts=now_s + 86400.0)
        p_z_lt = v7m.parse_strike_contract(m_z_lt)
        p_z_gt = v7m.parse_strike_contract(m_z_gt)
        self.assertIsNotNone(p_z_lt)
        self.assertIsNotNone(p_z_gt)
        self.assertEqual(r3.extract_crypto_range_above_zero_gap_pairs([p_z_lt, p_z_gt], bks, ver), [])
        self.assertTrue(v7m._rule_compatibility_issues([m_z_lt, m_z_gt]))
        self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([m_z_lt, m_z_gt], bks, verifier=ver, now_ts=now_s), [])

        m_z_d1 = _mk_divergent(_mk_canon(mid="z_d1", q="Will BTC close below $90,000 on Dec 31, 2026 at 12:00 PM ET?", desc="Resolves based on Binance BTCUSDT 1m candle close closing price.", yt="yd1", nt="nd1", end_ts=now_s + 86400.0))
        m_z_d2 = _mk_divergent(_mk_canon(mid="z_d2", q="Will BTC close above $90,000 on Dec 31, 2026 at 12:00 PM ET?", desc="Resolves based on Binance BTCUSDT 1m candle close closing price.", yt="yd2", nt="nd2", end_ts=now_s + 86400.0))
        p_d1 = v7m.parse_strike_contract(m_z_d1)
        p_d2 = v7m.parse_strike_contract(m_z_d2)
        self.assertEqual(r3.extract_crypto_range_above_zero_gap_pairs([p_d1, p_d2], bks, ver), [])
        self.assertTrue(v7m._rule_compatibility_issues([m_z_d1, m_z_d2]))
        self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([m_z_d1, m_z_d2], bks, verifier=ver, now_ts=now_s), [])

        for bad_tag in ("VOID_REFUND", "DIVERGENT"):
            pm_bad = [poly.PolytopeMarketSpec("mp0", "yz1", "nz1", cancel_rule_tag=bad_tag)]
            st_bad = [uav.StateSpec("S0", {"yz1": 1.0, "nz1": 0.0}), uav.StateSpec("S1", {"yz1": 0.0, "nz1": 1.0})]
            self.assertEqual(poly.solve_marginal_polytope_arb(component_id=f"bad_{bad_tag}", markets=pm_bad, books=bks, states=st_bad, verifier=ver), [])
            rows_b3_bad = [
                {"direction": "UP", "strike": 100.0, "market_id": "b1", "event_id": "ev_b3", "asset": "NVDA", "yes_token": "yb1", "no_token": "nb1", "ask_yes": 0.40, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0, "cancel_rule_tag": bad_tag},
                {"direction": "UP", "strike": 110.0, "market_id": "b2", "event_id": "ev_b3", "asset": "NVDA", "yes_token": "yb2", "no_token": "nb2", "ask_yes": 0.30, "ask_no": 0.40, "start_ts": 1000.0, "end_ts": 9000.0, "cancel_rule_tag": bad_tag},
            ]
            self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_b3_bad, fee_rate=0.0, max_box_cost_net=0.995), [])

        # 2. SYNTH_SPLIT_ROUTER nested leg_a={"neg_risk": True}, leg_b={"neg_risk": False} populates nr=(True, False)
        class _DummyExec:
            dry_run = True
            def execute_v8_binary_synth_acquisition(self, *a, **kw):
                return {}
            def execute_snipe_order(self, *a, **kw):
                return {}
            def _resolve_v8_synth_cfg(self):
                return {"synth_split_min_savings_bps": 12.0, "synth_split_min_opp_depth_mult": 2.0, "synth_split_min_relayer_quota_headroom": 2}
            def _resolve_live_synth_router_enabled(self, _cfg):
                return True
            def _has_pre_split_complete_set_inventory(self, *a, **kw):
                return True

        class _DummyHarv:
            dry_run = True
            executor = _DummyExec()
            _last_known_collateral = 263.94
            live_bankroll = 263.94

        plan_nested = rp.evaluate_d1_box_synth_split_upgrade(
            _DummyHarv(),
            s1={
                "m_a": "m_nr", "m_b": "m_non_nr", "tok_a": "ta", "tok_b": "tb",
                "fr_a": 0.07, "fr_b": 0.07, "fe_a": 1.0, "fe_b": 1.0, "lbl_a": "NO", "lbl_b": "YES",
                "now_ts": now_s,
                "candidate_box": {
                    "enable_synth_split_router_dry_run": True,
                    "leg_a": {"neg_risk": True},
                    "leg_b": {"neg_risk": False},
                    "leg_a_condition_id": "0xca",
                    "leg_b_condition_id": "0xcb",
                    "leg_a_side": "NO",
                    "leg_b_side": "YES",
                },
            },
            s2={"need_books": True, "need_sep_opp": True, "opp_a": "oa", "opp_b": "ob", "target_budget": 20.0, "rem_tte_s": 3600.0},
            bk_a={"asks": [{"price": "0.94", "size": "100"}], "bids": [{"price": "0.93", "size": "100"}], "tick_size": "0.01"},
            bk_oa={"asks": [{"price": "0.07", "size": "100"}], "bids": [{"price": "0.05", "size": "100"}], "tick_size": "0.01"},
            bk_b={"asks": [{"price": "0.020", "size": "100"}], "bids": [{"price": "0.015", "size": "100"}], "tick_size": "0.01"},
            bk_ob={"asks": [{"price": "0.985", "size": "100"}], "bids": [{"price": "0.980", "size": "100"}], "tick_size": "0.01"},
            direct_filled=False,
            live_walk_cap=0.990,
        )
        self.assertIsNotNone(plan_nested)
        self.assertEqual((plan_nested["legs"][0]["nr"], plan_nested["legs"][1]["nr"]), (True, False))
        self.assertEqual(plan_nested["legs"][0]["route"].recommended_route, "DIRECT_ASK")
        self.assertEqual(plan_nested["legs"][1]["route"].recommended_route, "SYNTH_SPLIT_SELL")

    def test_22_iter3_frechet_blank_event_unicode_article_conditional_and_b3_identity(self) -> None:
        now_s = time.time()
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))
        desc = "Official settlement criteria."
        src = "https://official.source"

        # 1. Blank event_id="" with neg_risk=False (50_50) in 2-leg & triple paths -> non-atomic & rejects $0.86 trap
        m_b_ab = _mk_canon(mid="fb_ab", event_id="", q="Will BTC close above $100,000 AND Fed cut 25bps?", desc=desc, src=src, yt="yfb_ab", nt="nfb_ab", end_ts=now_s + 86400.0)
        m_b_a = _mk_canon(mid="fb_a", event_id="", q="Will BTC close above $100,000?", desc=desc, src=src, yt="yfb_a", nt="nfb_a", end_ts=now_s + 86400.0)
        m_b_b = _mk_canon(mid="fb_b", event_id="", q="Will Fed cut 25bps?", desc=desc, src=src, yt="yfb_b", nt="nfb_b", end_ts=now_s + 86400.0)
        bks_b = {
            "yfb_ab": _mk_book("yfb_ab", "fb_ab", [(0.65, 60.0)], now_ts=now_s),
            "nfb_ab": _mk_book("nfb_ab", "fb_ab", [(0.36, 60.0)], now_ts=now_s),
            "yfb_a": _mk_book("yfb_a", "fb_a", [(0.50, 60.0)], now_ts=now_s),
            "nfb_a": _mk_book("nfb_a", "fb_a", [(0.52, 60.0)], now_ts=now_s),
            "yfb_b": _mk_book("yfb_b", "fb_b", [(0.50, 60.0)], now_ts=now_s),
            "nfb_b": _mk_book("nfb_b", "fb_b", [(0.52, 60.0)], now_ts=now_s),
        }
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_b_ab, m_b_a], bks_b, ver, now_ts=now_s), [])
        res_b3_tr = r3.extract_frechet_conjunction_candidates([m_b_ab, m_b_a, m_b_b], bks_b, ver, now_ts=now_s)
        self.assertTrue(all(not r.is_atomic_ctf_or_negrisk for r in res_b3_tr))
        self.assertEqual([r for r in res_b3_tr if {lg.instrument_id for lg in r.candidate.legs} == {"nfb_ab", "yfb_a"}], [])

        # 2. Unicode comparator mismatch (<= vs >=), mid-clause "a", and conditional clauses -> []
        neg_probes = [
            ("unicode_leq_geq", "Will CPI print \u2264 2.5% AND Fed cut 25bps?", "Will CPI print \u2265 2.5%?"),
            ("mid_article_team_a", "Will Team A win game AND Fed cut 25bps?", "Will Team win game?"),
            ("lead_a_beat_b", "Will A beat B in finals AND Fed cut 25bps?", "Will beat B in finals?"),
            ("even_if", "Will BTC hit $100k even if rates rise AND Fed cut 25bps?", "Will BTC hit $100k?"),
            ("provided_that", "Will BTC hit $100k provided that ETF inflows rise AND Fed cut 25bps?", "Will BTC hit $100k?"),
            ("except_if", "Will BTC hit $100k except if vetoed AND Fed cut 25bps?", "Will BTC hit $100k?"),
            ("only_if", "Will BTC hit $100k only if approved AND Fed cut 25bps?", "Will BTC hit $100k?"),
            ("subject_to", "Will BTC hit $100k subject to review AND Fed cut 25bps?", "Will BTC hit $100k?"),
            ("standalone_if", "Will BTC hit $100k if ETF passes AND Fed cut 25bps?", "Will BTC hit $100k?"),
        ]
        for label, q_ab, q_m in neg_probes:
            m1 = _mk_canon(mid=f"fn_{label}_ab", q=q_ab, desc=desc, src=src, yt=f"yn_{label}_ab", nt=f"nn_{label}_ab", end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fn_{label}_m", q=q_m, desc=desc, src=src, yt=f"yn_{label}_m", nt=f"nn_{label}_m", end_ts=now_s + 86400.0)
            bk = {
                f"yn_{label}_ab": _mk_book(f"yn_{label}_ab", m1.market_id, [(0.65, 60.0)], now_ts=now_s),
                f"nn_{label}_ab": _mk_book(f"nn_{label}_ab", m1.market_id, [(0.36, 60.0)], now_ts=now_s),
                f"yn_{label}_m": _mk_book(f"yn_{label}_m", m2.market_id, [(0.50, 60.0)], now_ts=now_s),
                f"nn_{label}_m": _mk_book(f"nn_{label}_m", m2.market_id, [(0.52, 60.0)], now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver, now_ts=now_s), [], label)

        # Positive Unicode equivalence control: <= vs \u2264
        m_u_ab = _mk_canon(mid="fu_ok_ab", q="Will CPI print \u2264 2.5% AND Fed cut 25bps?", desc=desc, src=src, yt="yfu_ab", nt="nfu_ab", end_ts=now_s + 86400.0)
        m_u_m = _mk_canon(mid="fu_ok_m", q="Will CPI print <= 2.5%?", desc=desc, src=src, yt="yfu_m", nt="nfu_m", end_ts=now_s + 86400.0)
        bks_u = {
            "yfu_ab": _mk_book("yfu_ab", "fu_ok_ab", [(0.65, 60.0)], now_ts=now_s),
            "nfu_ab": _mk_book("nfu_ab", "fu_ok_ab", [(0.36, 60.0)], now_ts=now_s),
            "yfu_m": _mk_book("yfu_m", "fu_ok_m", [(0.50, 60.0)], now_ts=now_s),
            "nfu_m": _mk_book("nfu_m", "fu_ok_m", [(0.52, 60.0)], now_ts=now_s),
        }
        self.assertEqual(len(r3.extract_frechet_conjunction_candidates([m_u_ab, m_u_m], bks_u, ver, now_ts=now_s)), 1)

        # 3. B3 require_identity=True vs False + series_slug parity + question-inferred asset mismatch
        rows_blank = [
            {"direction": "UP", "strike": 100.0, "market_id": "b1", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.55, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0},
            {"direction": "UP", "strike": 110.0, "market_id": "b2", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.40, "start_ts": 1000.0, "end_ts": 9000.0},
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(rows_blank, fee_rate=0.0, max_box_cost_net=0.995)), 1)
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_blank, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True), [])

        rows_diff_slug = [
            {"direction": "UP", "strike": 100.0, "market_id": "b1", "series_slug": "nvda-hit", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.40, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0},
            {"direction": "UP", "strike": 110.0, "market_id": "b2", "series_slug": "aapl-hit", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.40, "start_ts": 1000.0, "end_ts": 9000.0},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_diff_slug, fee_rate=0.0, max_box_cost_net=0.995), [])

        rows_q_asset = [
            {"direction": "UP", "strike": 100000.0, "market_id": "b1", "question": "Will BTC reach $100k?", "yes_token": "y1", "no_token": "n1", "ask_yes": 0.40, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0},
            {"direction": "UP", "strike": 110000.0, "market_id": "b2", "question": "Will ETH reach $110k?", "yes_token": "y2", "no_token": "n2", "ask_yes": 0.30, "ask_no": 0.40, "start_ts": 1000.0, "end_ts": 9000.0},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_q_asset, fee_rate=0.0, max_box_cost_net=0.995), [])

    def test_23_iter3_gas_r0_month_prepositions_question_first_and_hybrid_obs_mode(self) -> None:
        from datetime import datetime as _dt
        ny = macro.NY_TZ
        now_nov = _dt(2026, 11, 2, 12, 0, tzinfo=ny).timestamp()
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_nov))
        oct_25 = _dt(2026, 10, 25, 12, 0, tzinfo=ny).timestamp()
        oct_28 = _dt(2026, 10, 28, 12, 0, tzinfo=ny).timestamp()
        nov_10_end = _dt(2026, 11, 10, 23, 59, tzinfo=ny).timestamp()
        nov_30_end = _dt(2026, 11, 30, 23, 59, tzinfo=ny).timestamp()

        # 1. during/throughout/for/over/across/within/month of November 2026 (Oct-created) vs by Nov 10 -> []
        m_nov10 = _mk_canon(mid="g3_n10", event_id="ev_g3", q="Will US regular gas hit $3.90 by Nov 10, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg3_10", nt="ng3_10", fee_bps=400.0, start_ts=oct_28, end_ts=nov_10_end)
        bks = {
            "yg3_10": _mk_book("yg3_10", "g3_n10", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov),
            "ng3_10": _mk_book("ng3_10", "g3_n10", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov),
        }
        for idx_p, prep in enumerate(("during", "throughout", "for", "over", "across", "within", "month of", "the month of")):
            m_p = _mk_canon(
                mid=f"g3_p{idx_p}",
                event_id="ev_g3",
                q=f"Will US regular gas hit $3.80 {prep} November 2026?",
                desc="AAA regular gas.",
                src="https://gasprices.aaa.com/",
                yt=f"yg3_p{idx_p}",
                nt=f"ng3_p{idx_p}",
                fee_bps=400.0,
                start_ts=oct_25,
                end_ts=nov_30_end,
            )
            bks[f"yg3_p{idx_p}"] = _mk_book(f"yg3_p{idx_p}", m_p.market_id, [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov)
            bks[f"ng3_p{idx_p}"] = _mk_book(f"ng3_p{idx_p}", m_p.market_id, [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov)
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_nov10, m_p], bks, verifier=ver, now_ts=now_nov), [], prep)

        # 2. "for May 20, 2026" must NOT match whole-month May; question takes priority over event_title; fallback works
        may_start = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_20_end = _dt(2026, 5, 20, 23, 59, 59, tzinfo=ny).timestamp()
        m_for_may20 = _mk_canon(mid="g3_may20", event_id="ev_may", q="Will AAA regular gas hit $3.90 for May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yfm", nt="nfm", start_ts=may_start, end_ts=may_20_end)
        object.__setattr__(m_for_may20, "event_title", "Gas prices")
        w_may20 = macro._parse_gas_window(m_for_may20)
        self.assertIsNotNone(w_may20)
        self.assertEqual(w_may20[1], may_20_end)

        m_q_pri = _mk_canon(mid="g3_qpri", event_id="ev_may", q="Will AAA regular gas hit $3.90 by May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yqp", nt="nqp", start_ts=may_start, end_ts=may_20_end)
        object.__setattr__(m_q_pri, "event_title", "Gas prices Week of May 16, 2026")
        w_pri = macro._parse_gas_window(m_q_pri)
        self.assertIsNone(w_pri)

        m_q_contained = _mk_canon(mid="g3_qcont", event_id="ev_may", q="Will AAA regular gas hit $3.90 by May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yqc", nt="nqc", start_ts=may_start, end_ts=may_20_end)
        object.__setattr__(m_q_contained, "event_title", "Gas prices May 2026")
        w_contained = macro._parse_gas_window(m_q_contained)
        self.assertIsNotNone(w_contained)
        self.assertEqual((w_contained[0], w_contained[1]), (may_start, may_20_end))

        m_ev_fb = _mk_canon(mid="g3_evfb", event_id="ev_may", q="Will AAA regular gas hit $3.90?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yfb", nt="nfb", start_ts=may_start, end_ts=may_20_end)
        object.__setattr__(m_ev_fb, "event_title", "Gas prices Week of May 16, 2026")
        w_fb = macro._parse_gas_window(m_ev_fb)
        self.assertIsNotNone(w_fb)
        self.assertEqual(w_fb[0], _dt(2026, 5, 16, 0, 0, 0, tzinfo=ny).timestamp())

        # 3. Hybrid average/mean + hit/reach/touch -> obs_mode == "AMBIGUOUS" and []
        may_end = _dt(2027, 5, 31, 23, 59, tzinfo=ny).timestamp()
        may27_st = _dt(2027, 5, 1, 0, 0, tzinfo=ny).timestamp()
        m_spot_hit = _mk_canon(mid="g3_sh", event_id="ev_hyb", q="Will US regular gas hit $3.80 in May 2027?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="ysh", nt="nsh", fee_bps=400.0, start_ts=may27_st, end_ts=may_end)
        m_avg_abv = _mk_canon(mid="g3_aa", event_id="ev_hyb", q="Will US regular gas average above $3.75 in May 2027?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yaa", nt="naa", fee_bps=400.0, start_ts=may27_st, end_ts=may_end)
        bks_hyb = {
            t: _mk_book(t, "m", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=may27_st + 3600.0)
            for t in ("ysh", "nsh", "yaa", "naa")
        }
        for idx_h, h_phrase in enumerate(("average hit", "mean reach", "average price touch", "monthly average hit", "weekly average hit")):
            m_hyb = _mk_canon(mid=f"g3_h{idx_h}", event_id="ev_hyb", q=f"Will US regular gas {h_phrase} $3.75 in May 2027?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt=f"yh_{idx_h}", nt=f"nh_{idx_h}", fee_bps=400.0, start_ts=may27_st, end_ts=may_end)
            parsed_h = macro._parse_gas_energy_contract(
                m_hyb,
                extract_auth_fn=dls.extract_resolution_authority_signature,
                extract_tz_fn=dls.extract_timezone_signature,
                extract_exc_fn=dls.extract_exception_clause_signature,
            )
            self.assertIsNotNone(parsed_h)
            self.assertEqual(parsed_h.obs_mode, "AMBIGUOUS", h_phrase)
            bks_hyb[f"yh_{idx_h}"] = _mk_book(f"yh_{idx_h}", m_hyb.market_id, [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=may27_st + 3600.0)
            bks_hyb[f"nh_{idx_h}"] = _mk_book(f"nh_{idx_h}", m_hyb.market_id, [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=may27_st + 3600.0)
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_spot_hit, m_avg_abv, m_hyb], bks_hyb, verifier=ver, now_ts=may27_st + 3600.0), [], h_phrase)

    def test_24_iter3_wx_station_fact_case_sensitive_and_family_h_void_hardening(self) -> None:
        now_s = time.time()
        # 1. "station fact" lowercase -> station_explicit=False & zero cross-city vs Cape Town (FACT); "station FACT" -> True
        m_chi_fact = _mk_canon(mid="wx_cf", q="Highest temperature in Chicago on July 20, 2026: 54-55°F?", group_title="54-55°F", desc="Official weather station fact sheet for Chicago.", src="", neg_risk=True, nr_gid="nr_cf", yt="ycf", nt="ncf", fee_bps=500.0, end_ts=now_s + 86400.0)
        pw_cf = dls.parse_weather_measurable_contract(m_chi_fact)
        self.assertIsNotNone(pw_cf)
        self.assertFalse(pw_cf.station_explicit)
        self.assertNotEqual(pw_cf.station_or_agency, "FACT")

        m_cpt = _mk_canon(mid="wx_cpt", q="Lowest temperature in Cape Town (FACT) on July 20, 2026: 56-57°F?", group_title="56-57°F", desc="Official temperature.", src="", neg_risk=True, nr_gid="nr_cpt", yt="ycpt", nt="ncpt", fee_bps=500.0, end_ts=now_s + 86400.0)
        m_st_FACT = _mk_canon(mid="wx_FACT_up", q="Highest temperature at station FACT on July 20, 2026: 54-55°F?", group_title="54-55°F", desc="Official temperature.", src="", neg_risk=True, nr_gid="nr_fu", yt="yfu", nt="nfu", fee_bps=500.0, end_ts=now_s + 86400.0)
        pw_fu = dls.parse_weather_measurable_contract(m_st_FACT)
        self.assertIsNotNone(pw_fu)
        self.assertTrue(pw_fu.station_explicit)
        self.assertEqual(pw_fu.station_or_agency, "FACT")

        bks_wx = {
            t: _mk_book(t, "wx", [(0.40, 60.0)], fee_rate_bps=500.0, now_ts=now_s)
            for t in ("ycf", "ncf", "ycpt", "ncpt", "y_a", "n_a", "y_b", "n_b", "y_c", "n_c")
        }
        opps_cf, _ = dls.detect_family_h_weather_measurable([m_chi_fact, m_cpt], bks_wx)
        self.assertEqual([o for o in opps_cf if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [])

        # 2. FAMILY_H H.2a..H.3 cross-event 50_50+50_50, CANCEL_RESOLVES_NO+50_50, VOID_REFUND, blank event_id -> 0 CLASS_A/B
        def _wx_m(mid: str, q: str, yt: str, nt: str, *, ev: str = "ev_wx_1", tag: str = "50_50", nr: bool = False, nr_gid: str = "", gl: str = "") -> dls.CanonicalBinaryMarket:
            extra_desc = ""
            if tag == "CANCEL_RESOLVES_NO":
                extra_desc = " If the event is canceled, this market resolves to No."
            elif tag == "VOID_REFUND":
                extra_desc = " If canceled, this market will void and refund shares."
            m = _mk_canon(mid=mid, event_id=ev, q=q, group_title=gl, desc=f"Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees.{extra_desc}", src="https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", neg_risk=nr, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=now_s + 86400.0)
            return m

        neg_wx_cases = [
            ("H2a_cross_ev", [_wx_m("h2a_1", "Will the highest temperature in NYC be 75°F or higher on July 20, 2026?", "y_a", "n_a", ev="ev_1"), _wx_m("h2a_2", "Will the highest temperature in NYC be 70°F or higher on July 20, 2026?", "y_b", "n_b", ev="ev_2")]),
            ("H2a_cancel_no", [_wx_m("h2a_c1", "Will the highest temperature in NYC be 75°F or higher on July 20, 2026?", "y_a", "n_a", ev="ev_1", tag="CANCEL_RESOLVES_NO"), _wx_m("h2a_c2", "Will the highest temperature in NYC be 70°F or higher on July 20, 2026?", "y_b", "n_b", ev="ev_1", tag="50_50")]),
            ("H2a_dn_cross_ev", [_wx_m("h2ad_1", "Will the highest temperature in NYC be 70°F or lower on July 20, 2026?", "y_a", "n_a", ev="ev_1"), _wx_m("h2ad_2", "Will the highest temperature in NYC be 75°F or lower on July 20, 2026?", "y_b", "n_b", ev="ev_2")]),
            ("H2b_cross_ev", [_wx_m("h2b_1", "Will the highest temperature in NYC be 68-69°F on July 20, 2026?", "y_a", "n_a", ev="ev_1", gl="68-69°F"), _wx_m("h2b_2", "Will the highest temperature in NYC be 72-73°F on July 20, 2026?", "y_b", "n_b", ev="ev_2", gl="72-73°F")]),
            ("H2c_cross_ev", [_wx_m("h2c_1", "Will the highest temperature in NYC be 70-71°F on July 20, 2026?", "y_a", "n_a", ev="ev_1", gl="70-71°F"), _wx_m("h2c_2", "Will the highest temperature in NYC be 72°F or higher on July 20, 2026?", "y_b", "n_b", ev="ev_2"), _wx_m("h2c_3", "Will the highest temperature in NYC be 70°F or higher on July 20, 2026?", "y_c", "n_c", ev="ev_1")]),
            ("H2d_cross_ev", [_wx_m("h2d_1", "Will the highest temperature in NYC be 70-71°F on July 20, 2026?", "y_a", "n_a", ev="ev_1", gl="70-71°F"), _wx_m("h2d_2", "Will the highest temperature in NYC be 69°F or lower on July 20, 2026?", "y_b", "n_b", ev="ev_2"), _wx_m("h2d_3", "Will the highest temperature in NYC be 71°F or lower on July 20, 2026?", "y_c", "n_c", ev="ev_1")]),
            ("H3_cross_ev", [_wx_m("h3_1", "Will the highest temperature in NYC be 70°F or higher on July 20, 2026?", "y_a", "n_a", ev="ev_1"), _wx_m("h3_2", "Will the lowest temperature in NYC be 75°F or lower on July 20, 2026?", "y_b", "n_b", ev="ev_2")]),
            ("H3_cancel_no", [_wx_m("h3_c1", "Will the highest temperature in NYC be 70°F or higher on July 20, 2026?", "y_a", "n_a", ev="ev_1", tag="CANCEL_RESOLVES_NO"), _wx_m("h3_c2", "Will the lowest temperature in NYC be 75°F or lower on July 20, 2026?", "y_b", "n_b", ev="ev_1", tag="50_50")]),
            ("H3_void_refund", [_wx_m("h3_vr1", "Will the highest temperature in NYC be 70°F or higher on July 20, 2026?", "y_a", "n_a", ev="ev_1", tag="VOID_REFUND"), _wx_m("h3_vr2", "Will the lowest temperature in NYC be 75°F or lower on July 20, 2026?", "y_b", "n_b", ev="ev_1", tag="VOID_REFUND")]),
            ("H3_blank_ev", [_wx_m("h3_be1", "Will the highest temperature in NYC be 70°F or higher on July 20, 2026?", "y_a", "n_a", ev=""), _wx_m("h3_be2", "Will the lowest temperature in NYC be 75°F or lower on July 20, 2026?", "y_b", "n_b", ev="")]),
        ]
        for label, mkts_case in neg_wx_cases:
            opps_case, _ = dls.detect_family_h_weather_measurable(mkts_case, bks_wx)
            self.assertEqual([o for o in opps_case if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], label)

        # Positive controls: same-event 50_50 (H.2a, H.3) and cross-group NEGRISK_NO (H.2b, H.3b)
        opps_pos_h2a, _ = dls.detect_family_h_weather_measurable(
            [_wx_m("pos_h2a_1", "Will the highest temperature in NYC be 75°F or higher on July 20, 2026?", "y_a", "n_a", ev="ev_pos"), _wx_m("pos_h2a_2", "Will the highest temperature in NYC be 70°F or higher on July 20, 2026?", "y_b", "n_b", ev="ev_pos")],
            bks_wx,
        )
        self.assertTrue(any(o.proof.opportunity_class == "CLASS_B" for o in opps_pos_h2a))
        opps_pos_h3, _ = dls.detect_family_h_weather_measurable(
            [_wx_m("pos_h3_1", "Will the highest temperature in NYC be 70°F or higher on July 20, 2026?", "y_a", "n_a", ev="ev_pos"), _wx_m("pos_h3_2", "Will the lowest temperature in NYC be 75°F or lower on July 20, 2026?", "y_b", "n_b", ev="ev_pos")],
            bks_wx,
        )
        self.assertTrue(any(o.proof.opportunity_class == "CLASS_B" for o in opps_pos_h3))
        opps_pos_nr, _ = dls.detect_family_h_weather_measurable(
            [_wx_m("pos_nr_1", "Will the highest temperature in NYC be 68-69°F on July 20, 2026?", "y_a", "n_a", ev="ev_nr1", tag="NEGRISK_NO", nr=True, nr_gid="nr_1", gl="68-69°F"), _wx_m("pos_nr_2", "Will the lowest temperature in NYC be 72-73°F on July 20, 2026?", "y_b", "n_b", ev="ev_nr2", tag="NEGRISK_NO", nr=True, nr_gid="nr_2", gl="72-73°F")],
            bks_wx,
        )
        self.assertTrue(any(o.proof.opportunity_class == "CLASS_B" for o in opps_pos_nr))

    def test_25_iter4_gas_void_through_until_frechet_sign_currency_the_and_hit_cancel_fallback(self) -> None:
        from datetime import datetime as _dt
        ny = macro.NY_TZ
        now_nov = _dt(2026, 11, 2, 12, 0, tzinfo=ny).timestamp()
        oct_25 = _dt(2026, 10, 25, 12, 0, tzinfo=ny).timestamp()
        oct_28 = _dt(2026, 10, 28, 12, 0, tzinfo=ny).timestamp()
        nov_10_end = _dt(2026, 11, 10, 23, 59, tzinfo=ny).timestamp()
        nov_30_end = _dt(2026, 11, 30, 23, 59, tzinfo=ny).timestamp()
        ver_gas = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_nov))

        class _DivergentGasCanon(dls.CanonicalBinaryMarket):
            @property
            def cancel_rule_tag(self) -> str:
                return "DIVERGENT"

        def _mk_div_gas(m: dls.CanonicalBinaryMarket) -> dls.CanonicalBinaryMarket:
            from dataclasses import fields as _dc_fields
            return _DivergentGasCanon(**{f.name: getattr(m, f.name) for f in _dc_fields(dls.CanonicalBinaryMarket)})

        # Fix 1a: GAS_CROSS_HORIZON_AND_LADDER_R0 rejects VOID_REFUND & DIVERGENT on both A_IMPLIES_B and MUTUAL_EXCLUSION
        may_st = _dt(2027, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_en = _dt(2027, 5, 31, 23, 59, tzinfo=ny).timestamp()
        m_g_vr1 = _mk_canon(mid="g4_vr1", event_id="ev_g4_vr", q="Will US regular gas hit $3.90 in May 2027?", desc="AAA regular gas. If canceled, void and refund.", src="https://gasprices.aaa.com/", yt="yg4_vr1", nt="ng4_vr1", fee_bps=400.0, start_ts=may_st, end_ts=may_en)
        m_g_vr2 = _mk_canon(mid="g4_vr2", event_id="ev_g4_vr", q="Will US regular gas hit $3.80 in May 2027?", desc="AAA regular gas. If canceled, void and refund.", src="https://gasprices.aaa.com/", yt="yg4_vr2", nt="ng4_vr2", fee_bps=400.0, start_ts=may_st, end_ts=may_en)
        m_g_cy2 = _mk_canon(mid="g4_cy2", event_id="ev_g4_vr", q="Will US regular gas hit $3.80 in May 2027?", desc="AAA regular gas. If canceled, resolves to Yes.", src="https://gasprices.aaa.com/", yt="yg4_cy2", nt="ng4_cy2", fee_bps=400.0, start_ts=may_st, end_ts=may_en)
        m_g_dv1 = _mk_div_gas(_mk_canon(mid="g4_dv1", event_id="ev_g4_dv", q="Will US regular gas hit $3.90 in May 2027?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg4_dv1", nt="ng4_dv1", fee_bps=400.0, start_ts=may_st, end_ts=may_en))
        m_g_dv2 = _mk_div_gas(_mk_canon(mid="g4_dv2", event_id="ev_g4_dv", q="Will US regular gas hit $3.80 in May 2027?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg4_dv2", nt="ng4_dv2", fee_bps=400.0, start_ts=may_st, end_ts=may_en))

        m_me_vr1 = _mk_canon(mid="g4_me_vr1", event_id="ev_g4_me", q="Will US regular gas average between $3.00 and $3.20 in May 2027?", desc="AAA regular gas strictly below upper. If canceled, void and refund.", src="https://gasprices.aaa.com/", yt="yg4_me_vr1", nt="ng4_me_vr1", fee_bps=400.0, start_ts=may_st, end_ts=may_en)
        m_me_vr2 = _mk_canon(mid="g4_me_vr2", event_id="ev_g4_me", q="Will US regular gas average between $3.40 and $3.60 in May 2027?", desc="AAA regular gas strictly below upper. If canceled, void and refund.", src="https://gasprices.aaa.com/", yt="yg4_me_vr2", nt="ng4_me_vr2", fee_bps=400.0, start_ts=may_st, end_ts=may_en)
        m_me_dv1 = _mk_div_gas(_mk_canon(mid="g4_me_dv1", event_id="ev_g4_medv", q="Will US regular gas average between $3.00 and $3.20 in May 2027?", desc="AAA regular gas strictly below upper.", src="https://gasprices.aaa.com/", yt="yg4_me_dv1", nt="ng4_me_dv1", fee_bps=400.0, start_ts=may_st, end_ts=may_en))
        m_me_dv2 = _mk_div_gas(_mk_canon(mid="g4_me_dv2", event_id="ev_g4_medv", q="Will US regular gas average between $3.40 and $3.60 in May 2027?", desc="AAA regular gas strictly below upper.", src="https://gasprices.aaa.com/", yt="yg4_me_dv2", nt="ng4_me_dv2", fee_bps=400.0, start_ts=may_st, end_ts=may_en))

        bks_gas = {
            t: _mk_book(t, "m", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=may_st + 3600.0)
            for t in (
                "yg4_vr1", "ng4_vr1", "yg4_vr2", "ng4_vr2", "yg4_cy2", "ng4_cy2",
                "yg4_dv1", "ng4_dv1", "yg4_dv2", "ng4_dv2",
                "yg4_me_vr1", "ng4_me_vr1", "yg4_me_vr2", "ng4_me_vr2",
                "yg4_me_dv1", "ng4_me_dv1", "yg4_me_dv2", "ng4_me_dv2",
            )
        }
        class _CustomTagCanon(dls.CanonicalBinaryMarket):
            @property
            def cancel_rule_tag(self) -> str:
                return "UNKNOWN_CUSTOM"

        def _mk_custom_gas(m: dls.CanonicalBinaryMarket) -> dls.CanonicalBinaryMarket:
            from dataclasses import fields as _dc_fields
            return _CustomTagCanon(**{f.name: getattr(m, f.name) for f in _dc_fields(dls.CanonicalBinaryMarket)})

        m_g_unk1 = _mk_custom_gas(_mk_canon(mid="g4_unk1", event_id="ev_g4_unk", q="Will US regular gas hit $3.90 in May 2027?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg4_dv1", nt="ng4_dv1", fee_bps=400.0, start_ts=may_st, end_ts=may_en))
        m_g_unk2 = _mk_custom_gas(_mk_canon(mid="g4_unk2", event_id="ev_g4_unk", q="Will US regular gas hit $3.80 in May 2027?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg4_dv2", nt="ng4_dv2", fee_bps=400.0, start_ts=may_st, end_ts=may_en))
        m_me_unk1 = _mk_custom_gas(_mk_canon(mid="g4_me_unk1", event_id="ev_g4_meunk", q="Will US regular gas average between $3.00 and $3.20 in May 2027?", desc="AAA regular gas strictly below upper.", src="https://gasprices.aaa.com/", yt="yg4_me_dv1", nt="ng4_me_dv1", fee_bps=400.0, start_ts=may_st, end_ts=may_en))
        m_me_unk2 = _mk_custom_gas(_mk_canon(mid="g4_me_unk2", event_id="ev_g4_meunk", q="Will US regular gas average between $3.40 and $3.60 in May 2027?", desc="AAA regular gas strictly below upper.", src="https://gasprices.aaa.com/", yt="yg4_me_dv2", nt="ng4_me_dv2", fee_bps=400.0, start_ts=may_st, end_ts=may_en))

        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=may_st + 3600.0))
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g_vr1, m_g_vr2], bks_gas, verifier=ver_may, now_ts=may_st + 3600.0), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g_vr1, m_g_cy2], bks_gas, verifier=ver_may, now_ts=may_st + 3600.0), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g_dv1, m_g_dv2], bks_gas, verifier=ver_may, now_ts=may_st + 3600.0), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g_unk1, m_g_unk2], bks_gas, verifier=ver_may, now_ts=may_st + 3600.0), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_me_vr1, m_me_vr2], bks_gas, verifier=ver_may, now_ts=may_st + 3600.0), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_me_dv1, m_me_dv2], bks_gas, verifier=ver_may, now_ts=may_st + 3600.0), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_me_unk1, m_me_unk2], bks_gas, verifier=ver_may, now_ts=may_st + 3600.0), [])

        # Fix 1b: "through/thru/until <Month>" returns None from _parse_gas_window and [] from detector; explicit day still works
        m_n10 = _mk_canon(mid="g4_n10", event_id="ev_g4_w", q="Will US regular gas hit $3.90 by Nov 10, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg4_n10", nt="ng4_n10", fee_bps=400.0, start_ts=oct_28, end_ts=nov_10_end)
        bks_w = {
            "yg4_n10": _mk_book("yg4_n10", "g4_n10", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov),
            "ng4_n10": _mk_book("ng4_n10", "g4_n10", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov),
        }
        for idx_p, phrase in enumerate(("through November 2026", "thru November 2026", "until November 2026", "through the month of November 2026")):
            m_amb = _mk_canon(mid=f"g4_amb_{idx_p}", event_id="ev_g4_w", q=f"Will US regular gas hit $3.80 {phrase}?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt=f"yg4_a{idx_p}", nt=f"ng4_a{idx_p}", fee_bps=400.0, start_ts=oct_25, end_ts=nov_30_end)
            self.assertIsNone(macro._parse_gas_window(m_amb), phrase)
            bks_w[f"yg4_a{idx_p}"] = _mk_book(f"yg4_a{idx_p}", m_amb.market_id, [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov)
            bks_w[f"ng4_a{idx_p}"] = _mk_book(f"ng4_a{idx_p}", m_amb.market_id, [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov)
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_n10, m_amb], bks_w, verifier=ver_gas, now_ts=now_nov), [], phrase)

        may20_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may20_end = _dt(2026, 5, 20, 23, 59, 59, tzinfo=ny).timestamp()
        for idx_d, q_dt in enumerate(("Will AAA regular gas hit $3.90 for May 20, 2026?", "Will AAA regular gas hit $3.90 through May 20, 2026?")):
            m_dt = _mk_canon(mid=f"g4_dt_{idx_d}", event_id="ev_g4_dt", q=q_dt, desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt=f"yg4_d{idx_d}", nt=f"ng4_d{idx_d}", start_ts=may20_st, end_ts=may20_end)
            w_dt = macro._parse_gas_window(m_dt)
            self.assertIsNotNone(w_dt, q_dt)
            self.assertEqual(w_dt[1], may20_end, q_dt)

        # Fix 2a/2b/2c: V7_FRECHET_POLYTOPE_ARB signed numbers, non-USD currencies, mid-clause "the", contrast clauses + positive controls
        now_s = time.time()
        desc_fr = "Official Reuters settlement criteria."
        src_fr = "https://www.reuters.com"
        ver_fr = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        neg_fr = [
            ("sign_pct", "Will US GDP grow +2.5% in Q4 AND Fed cut 25bps?", "Will US GDP grow -2.5% in Q4?"),
            ("sign_bps", "Will Fed move rates +25bps in Dec AND CPI < 3%?", "Will Fed move rates -25bps in Dec?"),
            ("sign_usd", "Will delta hit +$100 in Dec AND Fed cut 25bps?", "Will delta hit -$100 in Dec?"),
            ("usd_vs_eur", "Will crude oil hit $100 in Dec AND Fed cut 25bps?", "Will crude oil hit €100 in Dec?"),
            ("usd_vs_gbp", "Will FTSE close above $8000 in Dec AND Fed cut 25bps?", "Will FTSE close above £8000 in Dec?"),
            ("usd_vs_jpy", "Will Nikkei gain $500 in Dec AND Fed cut 25bps?", "Will Nikkei gain ¥500 in Dec?"),
            ("usd_vs_inr", "Will index gain $500 in Dec AND Fed cut 25bps?", "Will index gain ₹500 in Dec?"),
            ("usd_vs_krw", "Will index gain $500 in Dec AND Fed cut 25bps?", "Will index gain ₩500 in Dec?"),
            ("usd_vs_btc", "Will wallet hold $1 in Dec AND Fed cut 25bps?", "Will wallet hold ₿1 in Dec?"),
            ("mid_the", "Will Team The win finals AND Fed cut 25bps?", "Will Team win finals?"),
            ("cond_barring", "Will BTC hit $100k barring war AND Fed cut 25bps?", "Will BTC hit $100k?"),
            ("cond_despite", "Will BTC hit $100k despite outflows AND Fed cut 25bps?", "Will BTC hit $100k?"),
            ("cond_regardless_of", "Will BTC hit $100k regardless of yields AND Fed cut 25bps?", "Will BTC hit $100k?"),
            ("cond_rather_than", "Will Fed cut rates rather than hold AND BTC hit $100k?", "Will Fed cut rates?"),
            ("cond_instead_of", "Will Fed cut rates instead of hike AND BTC hit $100k?", "Will Fed cut rates?"),
        ]
        for label, q_ab, q_m in neg_fr:
            m1 = _mk_canon(mid=f"fr4_{label}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf4_{label}_ab", nt=f"nf4_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fr4_{label}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf4_{label}_m", nt=f"nf4_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bk = {
                f"yf4_{label}_ab": _mk_book(f"yf4_{label}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf4_{label}_ab": _mk_book(f"nf4_{label}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf4_{label}_m": _mk_book(f"yf4_{label}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf4_{label}_m": _mk_book(f"nf4_{label}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s), [], label)

        # Positive controls: +2.5% vs +2.5%, hyphenated non-farm / 10-year, and €100 vs €100
        self.assertEqual(r3._norm_clause_tokens("Will 10-year non-farm grow +2.5%?")[1], ("10", "year", "non", "farm", "grow", "pos", "2", "5", "pct"))
        pos_fr = [
            ("pos_plus_pct", "Will US GDP grow +2.5% in Q4 AND 10-year yields stay below 5%?", "Will US GDP grow +2.5% in Q4?"),
            ("pos_eur_eur", "Will crude oil hit €100 in Dec AND Fed cut 25bps?", "Will crude oil hit €100 in Dec?"),
        ]
        for label, q_ab, q_m in pos_fr:
            m1 = _mk_canon(mid=f"fr4_{label}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf4p_{label}_ab", nt=f"nf4p_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fr4_{label}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf4p_{label}_m", nt=f"nf4p_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bk = {
                f"yf4p_{label}_ab": _mk_book(f"yf4p_{label}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf4p_{label}_ab": _mk_book(f"nf4p_{label}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf4p_{label}_m": _mk_book(f"yf4p_{label}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf4p_{label}_m": _mk_book(f"nf4p_{label}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            res_p = r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s)
            self.assertEqual(len(res_p), 1, label)
            self.assertGreater(res_p[0].proof.min_state_net_payoff_usd, 0.0, label)

        # Fix 3: parse_hit_event raw Gamma cancel_rule_tag fallback for VOID_REFUND & DIVERGENT -> B3 rejects
        ev_vr = {
            "id": "ev_hit_vr",
            "slug": "nvda-hit-price-monthly",
            "title": "What price will NVDA hit in November 2026?",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "mh_vr1", "question": "Will NVDA reach $140?", "description": "If canceled, void and refund all shares.", "clobTokenIds": ["y_vr1", "n_vr1"]},
                {"id": "mh_vr2", "question": "Will NVDA reach $150?", "description": "If canceled, void and refund all shares.", "clobTokenIds": ["y_vr2", "n_vr2"]},
            ],
        }
        rungs_vr = bo.parse_hit_event(ev_vr, "NVDA", "MONTHLY", "nvda-hit-price-monthly")
        self.assertEqual([r.cancel_rule_tag for r in rungs_vr], ["VOID_REFUND", "VOID_REFUND"])
        rows_vr = [
            {"direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id, "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token, "ask_yes": 0.40, "ask_no": 0.40, "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag}
            for r in rungs_vr
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_vr, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True), [])

        ev_div = {
            "id": "ev_hit_div",
            "slug": "nvda-hit-price-monthly",
            "title": "What price will NVDA hit in November 2026?",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "mh_dv1", "question": "Will NVDA reach $140?", "description": "If canceled, resolves to Yes. If postponed, resolves to No.", "clobTokenIds": ["y_dv1", "n_dv1"]},
                {"id": "mh_dv2", "question": "Will NVDA reach $150?", "description": "If canceled, resolves to Yes. If postponed, resolves to No.", "clobTokenIds": ["y_dv2", "n_dv2"]},
            ],
        }
        rungs_div = bo.parse_hit_event(ev_div, "NVDA", "MONTHLY", "nvda-hit-price-monthly")
        self.assertEqual([r.cancel_rule_tag for r in rungs_div], ["DIVERGENT", "DIVERGENT"])
        rows_div = [
            {"direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id, "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token, "ask_yes": 0.40, "ask_no": 0.40, "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag}
            for r in rungs_div
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_div, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True), [])

        ev_ok_hit = {
            "id": "ev_hit_ok",
            "slug": "nvda-hit-price-monthly",
            "title": "What price will NVDA hit in November 2026?",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "mh_ok1", "question": "Will NVDA reach $140?", "description": "Resolves Yes if Nasdaq high reaches $140.", "clobTokenIds": ["y_ok1", "n_ok1"]},
                {"id": "mh_ok2", "question": "Will NVDA reach $150?", "description": "Resolves Yes if Nasdaq high reaches $150.", "clobTokenIds": ["y_ok2", "n_ok2"]},
            ],
        }
        rungs_ok_hit = bo.parse_hit_event(ev_ok_hit, "NVDA", "MONTHLY", "nvda-hit-price-monthly")
        self.assertEqual([r.cancel_rule_tag for r in rungs_ok_hit], ["50_50", "50_50"])
        rows_ok_hit = [
            {"direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id, "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token, "ask_yes": 0.55, "ask_no": 0.40, "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag}
            for r in rungs_ok_hit
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(rows_ok_hit, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)), 1)

    def test_26_iter6_classwide_frechet_gas_window_atomic_void_and_raw_gamma_parity(self) -> None:
        from datetime import datetime as _dt
        ny = macro.NY_TZ
        now_s = time.time()
        desc_fr = "Official Reuters settlement criteria."
        src_fr = "https://www.reuters.com"
        ver_fr = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))

        # 1. V7_FRECHET_POLYTOPE_ARB: Unicode currencies, signs/dashes/leading-dot, trailing scope modifiers,
        #    sibling punct qualifiers, "between ... and ..." tear-split, unknown cancel_rule_tag, start_ts guard
        neg_fr6 = [
            ("cents", "Will gas hit 50¢ in Dec AND Fed cut 25bps?", "Will gas hit $50 in Dec?"),
            ("ruble", "Will asset hit ₽100 in Dec AND Fed cut 25bps?", "Will asset hit $100 in Dec?"),
            ("lira", "Will asset hit ₺100 in Dec AND Fed cut 25bps?", "Will asset hit $100 in Dec?"),
            ("shekel", "Will asset hit ₪100 in Dec AND Fed cut 25bps?", "Will asset hit $100 in Dec?"),
            ("peso", "Will asset hit ₱100 in Dec AND Fed cut 25bps?", "Will asset hit $100 in Dec?"),
            ("hryvnia", "Will asset hit ₴100 in Dec AND Fed cut 25bps?", "Will asset hit $100 in Dec?"),
            ("dong", "Will asset hit ₫100 in Dec AND Fed cut 25bps?", "Will asset hit $100 in Dec?"),
            ("naira", "Will asset hit ₦100 in Dec AND Fed cut 25bps?", "Will asset hit $100 in Dec?"),
            ("baht", "Will asset hit ฿100 in Dec AND Fed cut 25bps?", "Will asset hit $100 in Dec?"),
            ("pm_sym", "Will CPI move ±2.5% in Q4 AND Fed cut 25bps?", "Will CPI move 2.5% in Q4?"),
            ("pm_ascii", "Will CPI move +/-2.5% in Q4 AND Fed cut 25bps?", "Will CPI move 2.5% in Q4?"),
            ("uminus", "Will US GDP grow \u22122.5% in Q4 AND Fed cut 25bps?", "Will US GDP grow 2.5% in Q4?"),
            ("endash", "Will US GDP grow \u20132.5% in Q4 AND Fed cut 25bps?", "Will US GDP grow 2.5% in Q4?"),
            ("sp_neg_usd", "Will fund return - $50k in Q4 AND Fed cut 25bps?", "Will fund return $50k in Q4?"),
            ("sp_pos_usd", "Will fund return + $50k in Q4 AND Fed cut 25bps?", "Will fund return $50k in Q4?"),
            ("neg_cad", "Will fund return -C$100 in Q4 AND Fed cut 25bps?", "Will fund return C$100 in Q4?"),
            ("neg_iso", "Will fund return -USD 100 in Q4 AND Fed cut 25bps?", "Will fund return USD 100 in Q4?"),
            ("lead_dot_neg", "Will CPI move -.5% in Q4 AND Fed cut 25bps?", "Will CPI move .5% in Q4?"),
            ("lead_dot_5", "Will CPI move -.5% in Q4 AND Fed cut 25bps?", "Will CPI move 5% in Q4?"),
            ("including", "Will Team A win AND Team B win, including exhibition games?", "Will Team A win?"),
            ("excluding", "Will Team A win AND Team B win, excluding playoffs?", "Will Team A win?"),
            ("save_for", "Will Team A win AND Team B win, save for overtime?", "Will Team A win?"),
            ("other_than", "Will Team A win AND Team B win, other than friendlies?", "Will Team A win?"),
            ("apart_from", "Will Team A win AND Team B win, apart from friendlies?", "Will Team A win?"),
            ("contingent_on", "Will BTC hit $100k AND Fed cut 25bps contingent on CPI?", "Will BTC hit $100k?"),
            ("as_soon_as", "Will BTC hit $100k AND Fed cut 25bps as soon as CPI drops?", "Will BTC hit $100k?"),
            ("sib_comma", "Will Team A win AND Team B win, in overtime?", "Will Team A win?"),
            ("sib_paren", "Will Team A win AND Team B win (exhibition)?", "Will Team A win?"),
            ("between_tear", "Will CPI be between 2% and 3% AND Fed cut 25bps?", "Will CPI be between 2%?"),
        ]
        for label, q_ab, q_m in neg_fr6:
            m1 = _mk_canon(mid=f"fr6_{label}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf6_{label}_ab", nt=f"nf6_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fr6_{label}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf6_{label}_m", nt=f"nf6_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bk = {
                f"yf6_{label}_ab": _mk_book(f"yf6_{label}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf6_{label}_ab": _mk_book(f"nf6_{label}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf6_{label}_m": _mk_book(f"yf6_{label}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf6_{label}_m": _mk_book(f"nf6_{label}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s), [], label)

        class _CustomFrCanon(dls.CanonicalBinaryMarket):
            @property
            def cancel_rule_tag(self) -> str:
                return "CUSTOM_VOID"

        def _mk_custom_fr(m: dls.CanonicalBinaryMarket) -> dls.CanonicalBinaryMarket:
            from dataclasses import fields as _dc_fields
            return _CustomFrCanon(**{f.name: getattr(m, f.name) for f in _dc_fields(dls.CanonicalBinaryMarket)})

        m_fr_unk_ab = _mk_custom_fr(_mk_canon(mid="fr6_unk_ab", q="Will CPI fall below 2.5% AND Fed cut 25bps?", desc=desc_fr, src=src_fr, yt="yf6_uab", nt="nf6_uab", fee_bps=400.0, end_ts=now_s + 86400.0))
        m_fr_unk_m = _mk_canon(mid="fr6_unk_m", q="Will CPI fall below 2.5%?", desc=desc_fr, src=src_fr, yt="yf6_um", nt="nf6_um", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_fr_st_ab = _mk_canon(mid="fr6_st_ab", q="Will CPI fall below 2.5% AND Fed cut 25bps?", desc=desc_fr, src=src_fr, yt="yf6_uab", nt="nf6_uab", fee_bps=400.0, start_ts=now_s - 7200.0, end_ts=now_s + 86400.0)
        m_fr_st_m = _mk_canon(mid="fr6_st_m", q="Will CPI fall below 2.5%?", desc=desc_fr, src=src_fr, yt="yf6_um", nt="nf6_um", fee_bps=400.0, start_ts=now_s - 3600.0, end_ts=now_s + 86400.0)
        bk_fr_extra = {
            "yf6_uab": _mk_book("yf6_uab", "fr6_unk_ab", [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nf6_uab": _mk_book("nf6_uab", "fr6_unk_ab", [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yf6_um": _mk_book("yf6_um", "fr6_unk_m", [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nf6_um": _mk_book("nf6_um", "fr6_unk_m", [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_fr_unk_ab, m_fr_unk_m], bk_fr_extra, ver_fr, now_ts=now_s), [])
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_fr_st_ab, m_fr_st_m], bk_fr_extra, ver_fr, now_ts=now_s), [])

        # Positive Fréchet controls
        pos_fr6 = [
            ("pos_between", "Will CPI be between 2% and 3% AND Fed cut 25bps?", "Will CPI be between 2% and 3%?"),
            ("pos_comma_100k", "Will BTC hit $100,000 in Dec AND Fed cut 25bps?", "Will BTC hit $100000 in Dec?"),
            ("pos_plus_25", "Will US GDP grow +2.5% in Q4 AND yields stay below 5%?", "Will US GDP grow +2.5% in Q4?"),
            ("pos_eur_100", "Will crude oil hit €100 in Dec AND Fed cut 25bps?", "Will crude oil hit €100 in Dec?"),
        ]
        for label, q_ab, q_m in pos_fr6:
            m1 = _mk_canon(mid=f"fr6p_{label}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf6p_{label}_ab", nt=f"nf6p_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fr6p_{label}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf6p_{label}_m", nt=f"nf6p_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bk = {
                f"yf6p_{label}_ab": _mk_book(f"yf6p_{label}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf6p_{label}_ab": _mk_book(f"nf6p_{label}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf6p_{label}_m": _mk_book(f"yf6p_{label}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf6p_{label}_m": _mk_book(f"nf6p_{label}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            res_p = r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s)
            self.assertEqual(len(res_p), 1, label)
            self.assertGreater(res_p[0].proof.min_state_net_payoff_usd, 0.0, label)

        # 2. GAS_CROSS_HORIZON_AND_LADDER_R0: structural window grammar, ca == cb, grade/region/TTF isolation, raw Gamma
        now_nov = _dt(2026, 11, 2, 12, 0, tzinfo=ny).timestamp()
        oct_25 = _dt(2026, 10, 25, 12, 0, tzinfo=ny).timestamp()
        oct_28 = _dt(2026, 10, 28, 12, 0, tzinfo=ny).timestamp()
        nov_10_end = _dt(2026, 11, 10, 23, 59, tzinfo=ny).timestamp()
        nov_30_end = _dt(2026, 11, 30, 23, 59, tzinfo=ny).timestamp()
        ver_nov = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_nov))
        m_n10 = _mk_canon(mid="g6_n10", event_id="ev_g6", q="Will US regular gas hit $3.90 by Nov 10, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_10", nt="ng6_10", fee_bps=400.0, start_ts=oct_28, end_ts=nov_10_end)
        bks_g6 = {
            "yg6_10": _mk_book("yg6_10", "g6_n10", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov),
            "ng6_10": _mk_book("ng6_10", "g6_n10", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov),
        }
        for idx_p, phrase in enumerate((
            "til November 2026",
            "'til November 2026",
            "till November 2026",
            "before November 2026",
            "prior to November 2026",
            "up to November 2026",
            "by November 2026",
            "before the end of November 2026",
            "at the end of November 2026",
        )):
            m_bad_m = _mk_canon(mid=f"g6_bm_{idx_p}", event_id="ev_g6", q=f"Will US regular gas hit $3.80 {phrase}?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt=f"yg6_bm{idx_p}", nt=f"ng6_bm{idx_p}", fee_bps=400.0, start_ts=oct_25, end_ts=nov_30_end)
            self.assertIsNone(macro._parse_gas_window(m_bad_m), phrase)
            bks_g6[f"yg6_bm{idx_p}"] = _mk_book(f"yg6_bm{idx_p}", m_bad_m.market_id, [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov)
            bks_g6[f"ng6_bm{idx_p}"] = _mk_book(f"ng6_bm{idx_p}", m_bad_m.market_id, [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_nov)
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_n10, m_bad_m], bks_g6, verifier=ver_nov, now_ts=now_nov), [], phrase)

        # Explicit-date prepositions with container end_ts = May 31 MUST use May 20 23:59:59 and reject vs May 25
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_20_end = _dt(2026, 5, 20, 23, 59, 59, tzinfo=ny).timestamp()
        may_25_end = _dt(2026, 5, 25, 23, 59, 59, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        m_by_may25 = _mk_canon(mid="g6_m25", event_id="ev_g6m", q="Will US regular gas hit $3.90 by May 25, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_m25", nt="ng6_m25", fee_bps=400.0, start_ts=may_1_st, end_ts=may_25_end)
        m_by_may20 = _mk_canon(mid="g6_m20", event_id="ev_g6m", q="Will US regular gas hit $3.80 by May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_m20", nt="ng6_m20", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        bks_m6 = {
            "yg6_m25": _mk_book("yg6_m25", "g6_m25", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may),
            "ng6_m25": _mk_book("ng6_m25", "g6_m25", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may),
            "yg6_m20": _mk_book("yg6_m20", "g6_m20", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may),
            "ng6_m20": _mk_book("ng6_m20", "g6_m20", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may),
        }
        for idx_d, d_phrase in enumerate((
            "through May 20, 2026",
            "thru May 20, 2026",
            "until May 20, 2026",
            "til May 20, 2026",
            "'til May 20, 2026",
            "till May 20, 2026",
            "up to May 20, 2026",
            "through 20 May 2026",
            "through 2026-05-20",
            "by May 20th, 2026",
        )):
            m_d20 = _mk_canon(mid=f"g6_d20_{idx_d}", event_id="ev_g6m", q=f"Will US regular gas hit $3.80 {d_phrase}?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt=f"yg6_d{idx_d}", nt=f"ng6_d{idx_d}", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
            w_d20 = macro._parse_gas_window(m_d20)
            self.assertIsNotNone(w_d20, d_phrase)
            self.assertEqual(w_d20[1], may_20_end, d_phrase)
            bks_m6[f"yg6_d{idx_d}"] = _mk_book(f"yg6_d{idx_d}", m_d20.market_id, [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
            bks_m6[f"ng6_d{idx_d}"] = _mk_book(f"ng6_d{idx_d}", m_d20.market_id, [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_by_may25, m_d20], bks_m6, verifier=ver_may, now_ts=now_may), [], d_phrase)

        # Positive control: "through May 20, 2026" (end_ts=May 31) vs "by May 20, 2026", and "for May 20, 2026" ($3.90, Leg A) vs "by May 20, 2026" ($3.80, Leg B)
        m_thru_pos = _mk_canon(mid="g6_thru_pos", event_id="ev_g6m", q="Will US regular gas hit $3.80 through May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_tp", nt="ng6_tp", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        m_for_pos_hi = _mk_canon(mid="g6_for_pos_hi", event_id="ev_g6m", q="Will US regular gas hit $3.90 for May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_fp", nt="ng6_fp", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        m_by_20_hi = _mk_canon(mid="g6_by20_hi", event_id="ev_g6m", q="Will US regular gas hit $3.90 by May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_bh", nt="ng6_bh", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        bks_m6["yg6_tp"] = _mk_book("yg6_tp", "g6_thru_pos", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
        bks_m6["ng6_tp"] = _mk_book("ng6_tp", "g6_thru_pos", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
        bks_m6["yg6_fp"] = _mk_book("yg6_fp", "g6_for_pos_hi", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
        bks_m6["ng6_fp"] = _mk_book("ng6_fp", "g6_for_pos_hi", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
        bks_m6["yg6_bh"] = _mk_book("yg6_bh", "g6_by20_hi", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
        bks_m6["ng6_bh"] = _mk_book("ng6_bh", "g6_by20_hi", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
        res_thru_pos = macro.detect_gas_cross_horizon_and_ladder_r0([m_by_20_hi, m_thru_pos], bks_m6, verifier=ver_may, now_ts=now_may)
        self.assertEqual(len(res_thru_pos), 1)
        self.assertGreater(res_thru_pos[0].proof.min_state_net_payoff_usd, 0.0)
        res_for_pos = macro.detect_gas_cross_horizon_and_ladder_r0([m_for_pos_hi, m_by_may20], bks_m6, verifier=ver_may, now_ts=now_may)
        self.assertEqual(len(res_for_pos), 1)
        self.assertGreater(res_for_pos[0].proof.min_state_net_payoff_usd, 0.0)

        # Positive controls: same-event 50_50+50_50 MUTUAL_EXCLUSION, "in May 2026" & "Week of May 16, 2026", "settle" isolation
        m_me_ok1 = _mk_canon(mid="g6_meok1", event_id="ev_g6_meok", q="Will US regular gas average between $3.00 and $3.20 in May 2026?", desc="AAA regular gas strictly below upper.", src="https://gasprices.aaa.com/", yt="yg6_bh", nt="ng6_bh", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        m_me_ok2 = _mk_canon(mid="g6_meok2", event_id="ev_g6_meok", q="Will US regular gas average between $3.40 and $3.60 in May 2026?", desc="AAA regular gas strictly below upper.", src="https://gasprices.aaa.com/", yt="yg6_tp", nt="ng6_tp", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        res_me_ok = macro.detect_gas_cross_horizon_and_ladder_r0([m_me_ok1, m_me_ok2], bks_m6, verifier=ver_may, now_ts=now_may)
        self.assertEqual(len(res_me_ok), 1)
        self.assertEqual(res_me_ok[0].relationship_type, "MUTUAL_EXCLUSION")

        m_wk_ok = _mk_canon(mid="g6_wkok", event_id="ev_g6m", q="Will US regular gas hit $3.90 Week of May 16, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_bh", nt="ng6_bh", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        m_mo_ok = _mk_canon(mid="g6_mook", event_id="ev_g6m", q="Will US regular gas hit $3.80 in May 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_tp", nt="ng6_tp", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_wk_ok, m_mo_ok], bks_m6, verifier=ver_may, now_ts=now_may)), 1)

        m_settle_only = _mk_canon(mid="g6_stlo", event_id="ev_g6m", q="Will US regular gas settle above $3.90 in May 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_bh", nt="ng6_bh", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        m_avg_only = _mk_canon(mid="g6_avgo", event_id="ev_g6m", q="Will US regular gas average above $3.80 in May 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_tp", nt="ng6_tp", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_settle_only, m_avg_only], bks_m6, verifier=ver_may, now_ts=now_may), [])

        # before / prior to <Date> and "in May 20th, 2026" -> None and []
        for bad_d in ("before May 20, 2026", "prior to May 20, 2026", "in May 20th, 2026"):
            m_bd = _mk_canon(mid=f"g6_bd_{abs(hash(bad_d)) % 9999}", event_id="ev_g6m", q=f"Will US regular gas hit $3.80 {bad_d}?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_m20", nt="ng6_m20", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
            self.assertIsNone(macro._parse_gas_window(m_bd), bad_d)

        # Two-date ranges
        for rng_q in ("Will US regular gas hit $3.80 from May 1 to May 20, 2026?", "Will US regular gas hit $3.80 between May 1 and May 20, 2026?"):
            m_rng = _mk_canon(mid="g6_rng", event_id="ev_g6m", q=rng_q, desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_m20", nt="ng6_m20", start_ts=may_1_st, end_ts=may_31_end)
            w_rng = macro._parse_gas_window(m_rng)
            self.assertEqual(w_rng, (may_1_st, may_20_end, False), rng_q)

        # Same-event neg_risk=False mismatched cancel_rule_tag (ca != cb) -> [] in A_IMPLIES_B and MUTUAL_EXCLUSION
        m_c_50 = _mk_canon(mid="g6_c50", event_id="ev_g6_ca", q="Will US regular gas hit $3.90 by May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg6_bh", nt="ng6_bh", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        m_c_cy = _mk_canon(mid="g6_ccy", event_id="ev_g6_ca", q="Will US regular gas hit $3.80 by May 20, 2026?", desc="AAA regular gas. If canceled, resolves to Yes.", src="https://gasprices.aaa.com/", yt="yg6_tp", nt="ng6_tp", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_c_50, m_c_cy], bks_m6, verifier=ver_may, now_ts=now_may), [])
        m_me_50 = _mk_canon(mid="g6_me50", event_id="ev_g6_mec", q="Will US regular gas average between $3.00 and $3.20 in May 2026?", desc="AAA regular gas strictly below upper.", src="https://gasprices.aaa.com/", yt="yg6_bh", nt="ng6_bh", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        m_me_cn = _mk_canon(mid="g6_mecn", event_id="ev_g6_mec", q="Will US regular gas average between $3.40 and $3.60 in May 2026?", desc="AAA regular gas strictly below upper. If canceled, resolves to No.", src="https://gasprices.aaa.com/", yt="yg6_tp", nt="ng6_tp", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_me_50, m_me_cn], bks_m6, verifier=ver_may, now_ts=now_may), [])

        # Grade / region / TTF commodity isolation
        m_prem = _mk_canon(mid="g6_prem", event_id="ev_g6m", q="Will US premium gas hit $3.90 by May 20, 2026?", desc="AAA premium gas.", src="https://gasprices.aaa.com/", yt="yg6_bh", nt="ng6_bh", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        m_ca_reg = _mk_canon(mid="g6_careg", event_id="ev_g6m", q="Will California regular gas hit $3.90 by May 20, 2026?", desc="AAA California gas.", src="https://gasprices.aaa.com/", yt="yg6_bh", nt="ng6_bh", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        m_ttf = _mk_canon(mid="g6_ttf", event_id="ev_g6_ng", q="Will TTF natural gas hit $3.90 by May 20, 2026?", desc="Reuters settlement.", src="https://www.reuters.com", yt="yg6_bh", nt="ng6_bh", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        m_hh = _mk_canon(mid="g6_hh", event_id="ev_g6_ng", q="Will Henry Hub natural gas hit $3.80 by May 20, 2026?", desc="Reuters settlement.", src="https://www.reuters.com", yt="yg6_tp", nt="ng6_tp", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_prem, m_by_may20], bks_m6, verifier=ver_may, now_ts=now_may), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_ca_reg, m_by_may20], bks_m6, verifier=ver_may, now_ts=now_may), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_ttf, m_hh], bks_m6, verifier=ver_may, now_ts=now_may), [])

        # Raw Gamma scan_gas_r0_from_gamma_events rejects ev["description"] void-and-refund even when m["description"] is non-empty
        ev_gas_vr = [{
            "id": "ev_gas_vr6",
            "title": "Gas prices May 2026",
            "description": "Event will void and refund shares if canceled.",
            "resolutionSource": "https://gasprices.aaa.com/",
            "startDate": "2026-05-01T00:00:00Z",
            "endDate": "2026-05-20T23:59:59Z",
            "markets": [
                {"id": "mgv1", "question": "Will US regular gas hit $3.90 by May 20, 2026?", "description": "AAA national average.", "clobTokenIds": ["yg6_bh", "ng6_bh"], "outcomes": ["Yes", "No"], "enableOrderBook": True, "acceptingOrders": True},
                {"id": "mgv2", "question": "Will US regular gas hit $3.80 by May 20, 2026?", "description": "AAA national average.", "clobTokenIds": ["yg6_tp", "ng6_tp"], "outcomes": ["Yes", "No"], "enableOrderBook": True, "acceptingOrders": True},
            ],
        }]
        raw_bks_g6 = {
            "yg6_bh": {"asks": [{"price": "0.45", "size": "50"}], "bids": [{"price": "0.43", "size": "50"}]},
            "ng6_bh": {"asks": [{"price": "0.45", "size": "50"}], "bids": [{"price": "0.43", "size": "50"}]},
            "yg6_tp": {"asks": [{"price": "0.45", "size": "50"}], "bids": [{"price": "0.43", "size": "50"}]},
            "ng6_tp": {"asks": [{"price": "0.45", "size": "50"}], "bids": [{"price": "0.43", "size": "50"}]},
        }
        self.assertEqual(macro.scan_gas_r0_from_gamma_events(ev_gas_vr, raw_bks_g6, now_ts=now_may), [])

        # 3. parse_hit_event, normalize_universe_to_canonical_markets (ev["description"] non-shadowing), & DIVERGENT parity
        ev_hit_ev_vr = {
            "id": "ev_hit_ev_vr6",
            "slug": "nvda-hit-price-monthly",
            "title": "What price will NVDA hit in November 2026?",
            "description": "If canceled, void and refund all shares.",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "mh_ev1", "question": "Will NVDA reach $140?", "description": "Resolves Yes if NVDA touches $140.", "clobTokenIds": ["y_ev1", "n_ev1"], "outcomes": ["Yes", "No"], "enableOrderBook": True, "acceptingOrders": True},
                {"id": "mh_ev2", "question": "Will NVDA reach $150?", "description": "Resolves Yes if NVDA touches $150.", "clobTokenIds": ["y_ev2", "n_ev2"], "outcomes": ["Yes", "No"], "enableOrderBook": True, "acceptingOrders": True},
            ],
        }
        rungs_ev_vr = bo.parse_hit_event(ev_hit_ev_vr, "NVDA", "MONTHLY", "nvda-hit-price-monthly")
        self.assertEqual([r.cancel_rule_tag for r in rungs_ev_vr], ["VOID_REFUND", "VOID_REFUND"])
        canon_ev_vr = dls.normalize_universe_to_canonical_markets([ev_hit_ev_vr])
        self.assertEqual([m.cancel_rule_tag for m in canon_ev_vr], ["VOID_REFUND", "VOID_REFUND"])

        m_div_yn = _mk_canon(mid="div_yn6", q="Will X happen?", desc="If canceled, resolves to Yes. If postponed, resolves to No.", yt="y_d1", nt="n_d1", end_ts=now_s + 86400.0)
        m_div_nn = _mk_canon(mid="div_nn6", q="Will X happen?", desc="If canceled, resolves to No. If postponed, resolves to Neither.", yt="y_d2", nt="n_d2", end_ts=now_s + 86400.0)
        self.assertEqual(m_div_yn.cancel_rule_tag, "DIVERGENT")
        self.assertEqual(m_div_nn.cancel_rule_tag, "DIVERGENT")

        # Positive hit-event control with non-empty ev["description"]
        ev_hit_ev_ok = {
            "id": "ev_hit_ev_ok6",
            "slug": "nvda-hit-price-monthly",
            "title": "What price will NVDA hit in November 2026?",
            "description": "Official Nasdaq intraday high prices.",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "mh_eok1", "question": "Will NVDA reach $140?", "description": "Resolves Yes if NVDA touches $140.", "clobTokenIds": ["y_eok1", "n_eok1"]},
                {"id": "mh_eok2", "question": "Will NVDA reach $150?", "description": "Resolves Yes if NVDA touches $150.", "clobTokenIds": ["y_eok2", "n_eok2"]},
            ],
        }
        rungs_ev_ok = bo.parse_hit_event(ev_hit_ev_ok, "NVDA", "MONTHLY", "nvda-hit-price-monthly")
        self.assertEqual([r.cancel_rule_tag for r in rungs_ev_ok], ["50_50", "50_50"])
        rows_ev_ok = [
            {"direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id, "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token, "ask_yes": 0.55, "ask_no": 0.40, "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag}
            for r in rungs_ev_ok
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(rows_ev_ok, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)), 1)

    def test_27_iter7_structural_frechet_gas_b3_strike_tz_wx_and_cancel_fixes(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt, timezone as _tz
        ny = macro.NY_TZ
        now_s = time.time()
        desc_fr = "Official Reuters settlement criteria."
        src_fr = "https://www.reuters.com"
        ver_fr = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))

        # 1. V7_FRECHET_POLYTOPE_ARB: ticker-agnostic sign prefix, zero-erasure ASCII tokenization,
        #    expanded conditionals/aggregators, and unpunctuated head-framing guard
        neg_fr7 = [
            ("neg_xrp", "Will portfolio return -XRP 100 in Q4 AND Fed cut 25bps?", "Will portfolio return XRP 100 in Q4?"),
            ("neg_aed", "Will fund return -AED 100 in Q4 AND Fed cut 25bps?", "Will fund return AED 100 in Q4?"),
            ("neg_twd", "Will fund return -TWD 100 in Q4 AND Fed cut 25bps?", "Will fund return TWD 100 in Q4?"),
            ("pos_xrp", "Will fund return +XRP 100 in Q4 AND Fed cut 25bps?", "Will fund return XRP 100 in Q4?"),
            ("neg_usd_nosp", "Will fund return -USD100 in Q4 AND Fed cut 25bps?", "Will fund return USD 100 in Q4?"),
            ("neg_cad_sym", "Will fund return -CAD $100 in Q4 AND Fed cut 25bps?", "Will fund return CAD $100 in Q4?"),
            ("tilde", "Will CPI print ~2.5% in Q4 AND Fed cut 25bps?", "Will CPI print 2.5% in Q4?"),
            ("trail_plus_num", "Will Fed cut 2+ rates in Q4 AND CPI fall below 3%?", "Will Fed cut 2 rates in Q4?"),
            ("trail_plus_str", "Will US keep AAA+ rating in Q4 AND Fed cut 25bps?", "Will US keep AAA rating in Q4?"),
            ("double_neg", "Will US GDP grow --2.5% in Q4 AND Fed cut 25bps?", "Will US GDP grow -2.5% in Q4?"),
            ("bang_word", "Will candidate be !eligible in Q4 AND Fed cut 25bps?", "Will candidate be eligible in Q4?"),
            ("bang_trail", "Will Team A win! AND Fed cut 25bps?", "Will Team A win?"),
            ("caret", "Will metric exceed 10^3 in Q4 AND Fed cut 25bps?", "Will metric exceed 10 3 in Q4?"),
            ("slash", "Will Team A win/tie in Q4 AND Fed cut 25bps?", "Will Team A win tie in Q4?"),
            ("otherwise", "Will Team A win AND Team B win otherwise Team A tie?", "Will Team A win?"),
            ("combined", "Will Team A score 2 goals AND Team B score 2 goals combined?", "Will Team A score 2 goals?"),
            ("in_total", "Will Team A win 2 games AND Team B win 2 games in total?", "Will Team A win 2 games?"),
            ("bare_if_head", "If approved will BTC hit $100k AND Fed cut 25bps?", "Will Fed cut 25bps?"),
            ("regardless", "Will Team A win regardless AND Fed cut 25bps?", "Will Team A win?"),
            ("instead", "Will Fed hike instead AND BTC hit $100k?", "Will Fed hike?"),
            ("head_preseason", "During preseason will Team A win AND Team B win?", "Will Team B win?"),
            ("head_overtime", "In overtime does Team A win AND Team B win?", "Will Team B win?"),
            ("head_strictly", "Strictly speaking will Team A win AND Team B win?", "Will Team B win?"),
        ]
        for label, q_ab, q_m in neg_fr7:
            m1 = _mk_canon(mid=f"fr7_{label}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf7_{label}_ab", nt=f"nf7_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fr7_{label}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf7_{label}_m", nt=f"nf7_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bk = {
                f"yf7_{label}_ab": _mk_book(f"yf7_{label}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf7_{label}_ab": _mk_book(f"nf7_{label}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf7_{label}_m": _mk_book(f"yf7_{label}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf7_{label}_m": _mk_book(f"nf7_{label}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s), [], label)

        # Unlisted head-framing triple check: allows NO(During Q1: A&B)+YES(During Q1: A), blocks unframed B
        m_tr_ab = _mk_canon(mid="fr7_tr_ab", q="During Q1 will Team A win AND Team B win?", desc=desc_fr, src=src_fr, yt="ytr_ab", nt="ntr_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_tr_a = _mk_canon(mid="fr7_tr_a", q="During Q1 will Team A win?", desc=desc_fr, src=src_fr, yt="ytr_a", nt="ntr_a", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_tr_b = _mk_canon(mid="fr7_tr_b", q="Will Team B win?", desc=desc_fr, src=src_fr, yt="ytr_b", nt="ntr_b", fee_bps=400.0, end_ts=now_s + 86400.0)
        bk_tr = {
            "ytr_ab": _mk_book("ytr_ab", "fr7_tr_ab", [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "ntr_ab": _mk_book("ntr_ab", "fr7_tr_ab", [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "ytr_a": _mk_book("ytr_a", "fr7_tr_a", [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "ntr_a": _mk_book("ntr_a", "fr7_tr_a", [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "ytr_b": _mk_book("ytr_b", "fr7_tr_b", [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "ntr_b": _mk_book("ntr_b", "fr7_tr_b", [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        res_tr = r3.extract_frechet_conjunction_candidates([m_tr_ab, m_tr_a, m_tr_b], bk_tr, ver_fr, now_ts=now_s)
        self.assertEqual([[lg.market_id for lg in r.candidate.legs] for r in res_tr], [["fr7_tr_ab", "fr7_tr_a"]])

        # Exhaustive printable ASCII fuzz (except intentional inert - and trailing ?)
        for code in range(0x21, 0x7F):
            ch = chr(code)
            if ch.isalnum() or ch in {"?", "-"}:
                continue
            self.assertFalse(r3._clauses_match(f"Team {ch}eligible wins", "Team eligible wins"), f"ascii_pfx_{code}")
            self.assertFalse(r3._clauses_match(f"Team win{ch}tie wins", "Team win tie wins"), f"ascii_inf_{code}")
            self.assertFalse(r3._clauses_match(f"Team AAA{ch} wins", "Team AAA wins"), f"ascii_sfx_{code}")

        # Positive Fréchet controls
        for label, q_ab, q_m in (
            ("neg_xrp_eq", "Will fund return -XRP 100 in Q4 AND Fed cut 25bps?", "Will fund return -XRP 100 in Q4?"),
            ("trump_pos", "Will Trump's approval exceed 50% AND Fed cut 25bps?", "Will Trump's approval exceed 50%?"),
            ("date_comma", "Will BTC hit $100k on Jan 15, 2026 AND Fed cut 25bps?", "Will BTC hit $100k on Jan 15 2026?"),
        ):
            m1 = _mk_canon(mid=f"fr7p_{label}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf7p_{label}_ab", nt=f"nf7p_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fr7p_{label}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf7p_{label}_m", nt=f"nf7p_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bk = {
                f"yf7p_{label}_ab": _mk_book(f"yf7p_{label}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf7p_{label}_ab": _mk_book(f"nf7p_{label}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf7p_{label}_m": _mk_book(f"yf7p_{label}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf7p_{label}_m": _mk_book(f"nf7p_{label}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            res_p = r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s)
            self.assertEqual(len(res_p), 1, label)

        # 2. GAS_CROSS_HORIZON_AND_LADDER_R0: strict-vs-weak cross-horizon, TOUCH_ANYTIME RANGE ME,
        #    dotted a.m./p.m. & 11:59 PM, relative horizons, strict TZ & multi-TZ, 50-state/region isolation
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_10_st = _dt(2026, 5, 10, 0, 0, tzinfo=ny).timestamp()
        may_20_end = _dt(2026, 5, 20, 23, 59, 59, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g7 = {
            t: _mk_book(t, "g7", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
            for t in ("yg7_a", "ng7_a", "yg7_b", "ng7_b")
        }

        # Strict-vs-weak cross-horizon GTE => GT and LTE => LT rejected
        m_g_up_a = _mk_canon(mid="g7_upa", event_id="ev_g7", q="Will US regular gas hit $3.90 during May 10-20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg7_a", nt="ng7_a", fee_bps=400.0, start_ts=may_10_st, end_ts=may_20_end)
        m_g_up_b = _mk_canon(mid="g7_upb", event_id="ev_g7", q="Will US regular gas exceed $3.90 at any point in May 2026?", desc="AAA regular gas touch.", src="https://gasprices.aaa.com/", yt="yg7_b", nt="ng7_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g_up_a, m_g_up_b], bks_g7, verifier=ver_may, now_ts=now_may), [])

        m_g_dn_a = _mk_canon(mid="g7_dna", event_id="ev_g7", q="Will US regular gas dip to $3.50 during May 10-20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg7_a", nt="ng7_a", fee_bps=400.0, start_ts=may_10_st, end_ts=may_20_end)
        m_g_dn_b = _mk_canon(mid="g7_dnb", event_id="ev_g7", q="Will US regular gas drop below $3.50 at any point in May 2026?", desc="AAA regular gas touch.", src="https://gasprices.aaa.com/", yt="yg7_b", nt="ng7_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g_dn_a, m_g_dn_b], bks_g7, verifier=ver_may, now_ts=now_may), [])

        # Positive cross-horizon controls: GT => GTE and GTE(3.90) => GTE(3.80)
        m_g_gt_a = _mk_canon(mid="g7_gta", event_id="ev_g7", q="Will US regular gas hit above $3.90 during May 10-20, 2026?", desc="AAA regular gas touch.", src="https://gasprices.aaa.com/", yt="yg7_a", nt="ng7_a", fee_bps=400.0, start_ts=may_10_st, end_ts=may_20_end)
        m_g_gte_b = _mk_canon(mid="g7_gteb", event_id="ev_g7", q="Will US regular gas hit $3.90 in May 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg7_b", nt="ng7_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g_gt_a, m_g_gte_b], bks_g7, verifier=ver_may, now_ts=now_may)), 1)

        # TOUCH_ANYTIME RANGE MUTUAL_EXCLUSION blocked
        m_tme1 = _mk_canon(mid="g7_tme1", event_id="ev_g7", q="Will US regular gas hit between $3.00 and $3.20 in May 2026?", desc="AAA regular gas strictly below upper.", src="https://gasprices.aaa.com/", yt="yg7_a", nt="ng7_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        m_tme2 = _mk_canon(mid="g7_tme2", event_id="ev_g7", q="Will US regular gas hit between $3.40 and $3.60 in May 2026?", desc="AAA regular gas strictly below upper.", src="https://gasprices.aaa.com/", yt="yg7_b", nt="ng7_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_tme1, m_tme2], bks_g7, verifier=ver_may, now_ts=now_may), [])

        # Dotted a.m./p.m. & relative horizons rejected
        for bad_q in (
            "Will US regular gas hit $3.80 before 5 p.m. on May 20, 2026?",
            "Will US regular gas hit $3.80 at 5 a.m. on May 20, 2026?",
            "Will US regular gas hit $3.80 by Friday?",
            "Will US regular gas hit $3.80 by the end of the month?",
            "Will US regular gas hit $3.80 within 7 days?",
            "Will US regular gas hit $3.80 in H2 2026?",
            "Will US regular gas hit $3.80 if OPEC cuts?",
        ):
            m_bg = _mk_canon(mid="g7_bg", event_id="ev_g7", q=bad_q, desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg7_b", nt="ng7_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g_up_a, m_bg], bks_g7, verifier=ver_may, now_ts=now_may), [], bad_q)

        # by 11:59 PM on May 20, 2026 -> non-POINT_DATE (cannot pair with POINT_DATE "on May 20", CAN pair with "by May 20")
        m_1159 = _mk_canon(mid="g7_1159", event_id="ev_g7", q="Will US regular gas hit $3.80 by 11:59 PM on May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg7_b", nt="ng7_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        m_on20 = _mk_canon(mid="g7_on20", event_id="ev_g7", q="Will US regular gas hit $3.90 on May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg7_a", nt="ng7_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        m_by20 = _mk_canon(mid="g7_by20", event_id="ev_g7", q="Will US regular gas hit $3.90 by May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg7_a", nt="ng7_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        self.assertEqual(macro._parse_gas_window(m_1159), (may_1_st, may_20_end, False))
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_on20, m_1159], bks_g7, verifier=ver_may, now_ts=now_may), [])
        self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_by20, m_1159], bks_g7, verifier=ver_may, now_ts=now_may)), 1)

        # TZ wildcard blocked (UTC vs UNSPECIFIED) & multi-TZ in description blocked; UTC==UTC allowed
        m_g_utc = _mk_canon(mid="g7_utc", event_id="ev_g7", q="Will US regular gas hit $3.90 by May 20, 2026?", desc="AAA regular gas 23:59 UTC.", src="https://gasprices.aaa.com/", yt="yg7_a", nt="ng7_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        m_g_unsp = _mk_canon(mid="g7_unsp", event_id="ev_g7", q="Will US regular gas hit $3.80 by May 20, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg7_b", nt="ng7_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        m_g_utc2 = _mk_canon(mid="g7_utc2", event_id="ev_g7", q="Will US regular gas hit $3.80 by May 20, 2026?", desc="AAA regular gas 23:59 UTC.", src="https://gasprices.aaa.com/", yt="yg7_b", nt="ng7_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        m_g_multitz = _mk_canon(mid="g7_mtz", event_id="ev_g7", q="Will US regular gas hit $3.80 by May 20, 2026?", desc="Closes 11:59 PM ET and settles 04:00 UTC.", src="https://gasprices.aaa.com/", yt="yg7_b", nt="ng7_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_20_end)
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g_utc, m_g_unsp], bks_g7, verifier=ver_may, now_ts=now_may), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g_utc, m_g_multitz], bks_g7, verifier=ver_may, now_ts=now_may), [])
        self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g_utc, m_g_utc2], bks_g7, verifier=ver_may, now_ts=now_may)), 1)

        # 50-state/region/grade/URL isolation + positive $3.87 & "fall to" & "New York time"
        for bad_geo, bad_src, bad_desc in (
            ("Will Michigan regular gas hit $3.90 in May 2026?", "https://gasprices.aaa.com/", "AAA gas."),
            ("Will US regular gas hit $3.90 in May 2026?", "https://gasprices.aaa.com/?state=MI", "AAA gas."),
            ("Will US regular gas hit $3.90 in May 2026?", "https://gasprices.aaa.com/", "AAA Michigan state gas price average."),
            ("Will Midwest regular gas hit $3.90 in May 2026?", "https://gasprices.aaa.com/", "AAA gas."),
            ("Will US 87-octane gas hit $3.90 in May 2026?", "https://gasprices.aaa.com/", "AAA gas."),
        ):
            m_bg_geo = _mk_canon(mid="g7_geo", event_id="ev_g7", q=bad_geo, desc=bad_desc, src=bad_src, yt="yg7_a", nt="ng7_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_bg_geo, m_g_gte_b], bks_g7, verifier=ver_may, now_ts=now_may), [], bad_geo)

        m_pos_387 = _mk_canon(mid="g7_387", event_id="ev_g7", q="Will US regular summer blend gas hit $3.87 in May 2026?", desc="AAA regular gas New York time.", src="https://gasprices.aaa.com/", yt="yg7_b", nt="ng7_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        m_pos_390 = _mk_canon(mid="g7_390", event_id="ev_g7", q="Will US regular gas hit $3.90 in May 2026?", desc="AAA regular gas New York time.", src="https://gasprices.aaa.com/", yt="yg7_a", nt="ng7_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_pos_390, m_pos_387], bks_g7, verifier=ver_may, now_ts=now_may)), 1)

        # 3. P0-1: barrier_onetouch_svi_engine (Fall 2026, (LOW), negation, close, per-market endDate, outcomes ["No","Yes"])
        self.assertEqual(bo.parse_barrier_direction("Will NVDA hit $140 in Fall 2026?"), "UP")
        self.assertEqual(bo.parse_barrier_direction("Will S&P 500 (SPX) hit $7,200 (LOW) in December?", "$7,200 (LOW)"), "DOWN")
        self.assertIsNone(bo.parse_barrier_direction("Will NVDA NOT hit $140?"))
        self.assertIsNone(bo.parse_barrier_direction("Will NVDA close above $130?"))
        self.assertIsNone(bo.parse_barrier_direction("Will BTC reach $100k or dip below $80k?"))

        ev_p01 = {
            "id": "ev_p01", "slug": "spx-hit", "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "p01_low", "question": "Will S&P 500 hit $7,200 (LOW)?", "groupItemTitle": "$7,200 (LOW)", "clobTokenIds": ["y1", "n1"], "outcomes": ["Yes", "No"]},
                {"id": "p01_hi", "question": "Will S&P 500 hit $7,300 (HIGH)?", "groupItemTitle": "$7,300 (HIGH)", "clobTokenIds": ["y2", "n2"], "outcomes": ["Yes", "No"]},
                {"id": "p01_not", "question": "Will S&P 500 NOT hit $7,400?", "clobTokenIds": ["y3", "n3"]},
                {"id": "p01_cls", "question": "Will S&P 500 close above $7,100?", "clobTokenIds": ["y4", "n4"]},
                {"id": "p01_swp", "question": "Will S&P 500 hit $7,500?", "groupItemTitle": "↑ $7,500", "clobTokenIds": ["n_swp", "y_swp"], "outcomes": ["No", "Yes"], "endDate": "2026-11-20T23:59:59Z"},
            ],
        }
        rungs_p01 = bo.parse_hit_event(ev_p01, "SPX", "MONTHLY", "spx-hit")
        self.assertEqual([(r.market_id, r.direction, r.yes_token, r.no_token) for r in rungs_p01], [
            ("p01_low", "DOWN", "y1", "n1"),
            ("p01_hi", "UP", "y2", "n2"),
            ("p01_swp", "UP", "y_swp", "n_swp"),
        ])
        self.assertLess(rungs_p01[2].end_ts, rungs_p01[1].end_ts)
        self.assertEqual(bo.parse_hit_event({**ev_p01, "neg_risk_augmented": True}, "SPX", "MONTHLY", "spx-hit"), [])

        # 4. P1-5 & P1-6: cancel+refund -> VOID_REFUND, custom/non-NegRisk barrier tags rejected
        ev_cr = {
            "id": "ev_cr7", "slug": "nvda-hit", "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z",
            "markets": [{"id": "cr1", "question": "Will NVDA hit $140?", "description": "If canceled and refunded, all shares return cost.", "clobTokenIds": ["y_cr", "n_cr"]}],
        }
        self.assertEqual([r.cancel_rule_tag for r in bo.parse_hit_event(ev_cr, "NVDA", "MONTHLY", "nvda-hit")], ["VOID_REFUND"])
        m_cr = _mk_canon(mid="cr_m7", q="Will NVDA hit $140?", desc="Event canceled and refunded if postponed.", yt="yc", nt="nc")
        self.assertEqual(m_cr.cancel_rule_tag, "VOID_REFUND")

        for bad_b3_tag, is_nr_b3 in (("CUSTOM_VOID", False), ("CANCEL_RESOLVES_NO", False), ("CANCEL_RESOLVES_YES", False)):
            rows_b3 = [
                {"direction": "UP", "strike": 100.0, "market_id": "b1", "event_id": "ev_b", "asset": "NVDA", "neg_risk": is_nr_b3, "yes_token": "yb1", "no_token": "nb1", "ask_yes": 0.40, "ask_no": 0.60, "start_ts": 1000.0, "end_ts": 9000.0, "cancel_rule_tag": bad_b3_tag},
                {"direction": "UP", "strike": 110.0, "market_id": "b2", "event_id": "ev_b", "asset": "NVDA", "neg_risk": is_nr_b3, "yes_token": "yb2", "no_token": "nb2", "ask_yes": 0.30, "ask_no": 0.40, "start_ts": 1000.0, "end_ts": 9000.0, "cancel_rule_tag": bad_b3_tag},
            ]
            self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_b3, fee_rate=0.0, max_box_cost_net=0.995), [], bad_b3_tag)

        # 5. P0-2 & P0-3: Strike GTE/LTE + strictly-above parenthetical guard + UNSPECIFIED TZ wildcard removal
        desc_bin = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        m_ge_desc = _mk_canon(mid="st_ge", q="Will BTC close above $80,000 on Dec 31?", desc=desc_bin + " Greater than or equal to $80,000.", yt="y_ge", nt="n_ge", end_ts=now_s + 86400.0)
        m_le_desc = _mk_canon(mid="st_le", q="Will BTC close below $80,000 on Dec 31?", desc=desc_bin + " Less than or equal to $80,000.", yt="y_le", nt="n_le", end_ts=now_s + 86400.0)
        m_gt_str = _mk_canon(mid="st_gt", q="Will BTC close strictly above $85,000 on Dec 31?", desc=desc_bin + " (the $85,000 or higher contract is separate).", yt="y_gt", nt="n_gt", end_ts=now_s + 86400.0)
        p_ge = dls.parse_strike_contract(m_ge_desc)
        p_le = dls.parse_strike_contract(m_le_desc)
        p_gt = dls.parse_strike_contract(m_gt_str)
        self.assertEqual(p_ge.comparator, "GTE")
        self.assertEqual(p_le.comparator, "LTE")
        self.assertEqual(p_gt.comparator, "GT")
        bks_st = {
            t: _mk_book(t, "st", [(0.45, 60.0)], now_ts=now_s)
            for t in ("y_ge", "n_ge", "y_le", "n_le")
        }
        self.assertEqual(r3.extract_crypto_range_above_zero_gap_pairs([p_le, p_ge], bks_st), [])

        # P0-3: ET vs UNSPECIFIED rejected in both ZGAP (with rule_issues_fn=None) and Frechet
        m_z_et = _mk_canon(mid="z_et", q="Will BTC close below $80,000 on Dec 31?", desc="Binance BTCUSDT 1m candle close 12:00 PM ET.", yt="y_zet", nt="n_zet", end_ts=now_s + 86400.0)
        m_z_un = _mk_canon(mid="z_un", q="Will BTC close above $80,000 on Dec 31?", desc="Binance BTCUSDT 1m candle close.", yt="y_zun", nt="n_zun", end_ts=now_s + 86400.0)
        p_zet, p_zun = dls.parse_strike_contract(m_z_et), dls.parse_strike_contract(m_z_un)
        bks_zt = {t: _mk_book(t, "zt", [(0.45, 60.0)], now_ts=now_s) for t in ("y_zet", "n_zet", "y_zun", "n_zun")}
        self.assertEqual(r3.extract_crypto_range_above_zero_gap_pairs([p_zet, p_zun], bks_zt), [])
        self.assertTrue(v7m._rule_compatibility_issues([m_z_et, m_z_un]))

        m_fr_et = _mk_canon(mid="fr_et", q="Will BTC hit $100k AND Fed cut 25bps?", desc="Resolves 23:59 ET.", src=src_fr, yt="y_fet", nt="n_fet", fee_bps=400.0, end_ts=now_s + 86400.0)
        m_fr_un = _mk_canon(mid="fr_un", q="Will BTC hit $100k?", desc="Resolves 23:59.", src=src_fr, yt="y_fun", nt="n_fun", fee_bps=400.0, end_ts=now_s + 86400.0)
        bks_ft = {t: _mk_book(t, "ft", [(0.45, 60.0)], fee_rate_bps=400.0, now_ts=now_s) for t in ("y_fet", "n_fet", "y_fun", "n_fun")}
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_fr_et, m_fr_un], bks_ft, ver_fr, now_ts=now_s), [])

        # 6. P0-4: Weather minimum temperature, question-before-event_title, and no generic °F -> TEMP_HIGH default
        m_wx_min = _mk_canon(mid="wx_min7", q="Minimum temperature in NYC (KLGA) on Nov 25 be 40°F or higher?", desc="KLGA official.", src="https://aviationweather.gov/data/metar/?id=KLGA", yt="y_wm", nt="n_wm", end_ts=now_s + 86400.0)
        m_wx_min_evhi = _dc_replace(m_wx_min, event_title="Highest temperature in NYC on Nov 25?", question="Lowest temperature in NYC (KLGA) on Nov 25 be 40°F or lower?")
        m_wx_avg = _mk_canon(mid="wx_avg7", q="Average temperature in NYC (KLGA) on Nov 25 be 55°F or higher?", desc="KLGA official.", src="https://aviationweather.gov/data/metar/?id=KLGA", yt="y_wa", nt="n_wa", end_ts=now_s + 86400.0)
        self.assertEqual(dls.parse_weather_measurable_contract(m_wx_min).metric_kind, "TEMP_LOW")
        self.assertIsNone(dls.parse_weather_measurable_contract(m_wx_min_evhi))
        self.assertIsNone(dls.parse_weather_measurable_contract(m_wx_avg))

    def test_28_iter8_structural_disjunction_precedence_framing_and_synth_fixes(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt
        from types import SimpleNamespace as _SN

        ny = macro.NY_TZ
        now_s = time.time()
        desc_fr = "Official Reuters settlement criteria."
        src_fr = "https://www.reuters.com"
        ver_fr = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))

        # 1. V7_FRECHET_POLYTOPE_ARB: modal-free head framing, "Should <A> will <B>",
        #    trailing/tail scope mismatch on cl_b, and selective $ / . normalization
        neg_fr8 = [
            ("next_season_no_modal", "Next season Team A wins AND Team B wins?", "Will Team B win?"),
            ("this_week_no_modal", "This week Team A wins AND Team B wins?", "Will Team B win?"),
            ("should_lead_aux", "Should Team A win will Team B win AND Team C win?", "Will Team C win?"),
            ("should_bare", "Should Team A win AND Team B win?", "Will Team B win?"),
            ("unofficially", "Unofficially Team A wins AND Team B wins?", "Team B wins?"),
            ("reportedly", "Reportedly Team A wins AND Team B wins?", "Team B wins?"),
            ("tentatively", "Tentatively Team A wins AND Team B wins?", "Team B wins?"),
            ("only_in_q4", "Only in Q4 Team A wins AND Team B wins?", "Team B wins?"),
            ("game_1_decl", "Game 1 Team A wins AND Team B wins?", "Team B wins?"),
            ("tail_1h_on_b", "Will Team A win AND Team B win in the first half?", "Will Team A win?"),
            ("tail_2h_on_b", "Will Team A win AND Team B win in the 2nd half?", "Will Team A win?"),
            ("tail_q1_on_b", "Will Team A win AND Team B win in Q1?", "Will Team A win?"),
            ("tail_q4_on_b", "Will Team A win AND Team B win in Q4?", "Will Team A win?"),
            ("tail_halftime_b", "Will Team A win AND Team B lead at halftime?", "Will Team A win?"),
            ("tail_half_hyphen", "Will Team A win AND Team B lead at half-time?", "Will Team A win?"),
            ("tail_cumulatively", "Will Team A score 2 goals AND Team B score 2 goals cumulatively?", "Will Team A score 2 goals?"),
            ("tail_given_b", "Will Team A win AND Team B win given rain?", "Will Team A win?"),
            ("tail_conditionally", "Will Team A win AND Team B win conditionally?", "Will Team A win?"),
            ("tail_in_2026_b", "Will Team A win AND Team B win in 2026?", "Will Team A win?"),
            ("tail_in_reg_b", "Will Team A win AND Team B win in regulation?", "Will Team A win?"),
            ("dollar_ticker", "Will $AAPL rise AND Fed cut 25bps?", "Will AAPL rise?"),
            ("cad_dollar", "Will fund return C$100 AND Fed cut 25bps?", "Will fund return $100?"),
            ("dot_infix", "Will Team A win.tie AND Fed cut 25bps?", "Will Team A win tie?"),
            ("dot_trail_word", "Will Team AAA. win AND Fed cut 25bps?", "Will Team AAA win?"),
        ]
        for label, q_ab, q_m in neg_fr8:
            m1 = _mk_canon(mid=f"fr8_{label}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf8_{label}_ab", nt=f"nf8_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fr8_{label}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf8_{label}_m", nt=f"nf8_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bk = {
                f"yf8_{label}_ab": _mk_book(f"yf8_{label}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf8_{label}_ab": _mk_book(f"nf8_{label}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf8_{label}_m": _mk_book(f"yf8_{label}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf8_{label}_m": _mk_book(f"nf8_{label}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s), [], label)

        pos_fr8 = [
            ("amp_2", "Will Team A win & Team B win?", "Will Team A win?"),
            ("amp_3", "Will Team A win & Team B win & Team C win?", "Will Team B win & Team C win?"),
            ("ten_yr", "Will 10-year yields grow +2.5% AND Fed cut 25bps?", "Will 10-year yields grow +2.5%?"),
            ("during_q1_a", "During Q1 will Team A win & Team B win?", "During Q1 will Team A win?"),
            ("comma_100k", "Will BTC hit $100,000 AND Fed cut 25bps?", "Will BTC hit $100000?"),
            ("jan_comma", "Will BTC hit $100k on Jan. 15, 2026 AND Fed cut 25bps?", "Will BTC hit $100k on Jan 15 2026?"),
            ("same_q4", "Will US GDP grow +2.5% in Q4 AND yields fall in Q4?", "Will US GDP grow +2.5% in Q4?"),
            ("this_wk_a", "Will Team A win this week AND Fed cut 25bps?", "Will Team A win this week?"),
        ]
        for label, q_ab, q_m in pos_fr8:
            m1 = _mk_canon(mid=f"fr8p_{label}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf8p_{label}_ab", nt=f"nf8p_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fr8p_{label}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf8p_{label}_m", nt=f"nf8p_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bk = {
                f"yf8p_{label}_ab": _mk_book(f"yf8p_{label}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf8p_{label}_ab": _mk_book(f"nf8p_{label}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf8p_{label}_m": _mk_book(f"yf8p_{label}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf8p_{label}_m": _mk_book(f"nf8p_{label}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(len(r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s)), 1, label)

        # 2. SYNTH_SPLIT_ROUTER: nested/snake-case umaResolutionStatus + rem_lim over-cap unwind & 0.93-0.92 boundary
        class _DummySynthExec:
            dry_run = True
            def execute_v8_binary_synth_acquisition(self, *a, **kw):
                return {}
            def execute_snipe_order(self, *a, **kw):
                return {}
            def _resolve_v8_synth_cfg(self):
                return {"synth_split_min_savings_bps": 12.0, "synth_split_min_opp_depth_mult": 2.0, "synth_split_min_relayer_quota_headroom": 2}
            def _resolve_live_synth_router_enabled(self, _cfg):
                return True
            def _has_pre_split_complete_set_inventory(self, *a, **kw):
                return True

        harv_s8 = _SN(dry_run=True, executor=_DummySynthExec(), _last_known_collateral=263.94, live_bankroll=263.94)
        base_cand = {
            "enable_synth_split_router_dry_run": True,
            "leg_a_neg_risk": False,
            "leg_b_neg_risk": False,
            "leg_a_condition_id": "0xca",
            "leg_b_condition_id": "0xcb",
            "leg_a_side": "NO",
            "leg_b_side": "YES",
        }
        s2_s8 = {"need_books": True, "need_sep_opp": True, "opp_a": "oa", "opp_b": "ob", "target_budget": 20.0, "rem_tte_s": 3600.0}
        bk_a8 = {"asks": [{"price": "0.94", "size": "100"}], "bids": [{"price": "0.93", "size": "100"}], "tick_size": "0.01"}
        bk_oa8 = {"asks": [{"price": "0.07", "size": "100"}], "bids": [{"price": "0.05", "size": "100"}], "tick_size": "0.01"}
        bk_b8 = {"asks": [{"price": "0.030", "size": "100"}], "bids": [{"price": "0.015", "size": "100"}], "tick_size": "0.01"}
        bk_ob8 = {"asks": [{"price": "0.985", "size": "100"}], "bids": [{"price": "0.980", "size": "100"}], "tick_size": "0.01"}

        for disp_lbl, extra_cand in (
            ("leg_a_uma", {"leg_a": {"neg_risk": False, "umaResolutionStatus": "disputed"}}),
            ("leg_b_uma", {"leg_b": {"neg_risk": False, "umaResolutionStatus": "Disputed"}}),
            ("leg_a_mkt", {"leg_a": {"neg_risk": False, "market": {"umaResolutionStatus": "disputed"}}}),
            ("leg_a_snake", {"leg_a_uma_status": "disputed"}),
            ("leg_b_snake", {"leg_b_uma_status": "disputed"}),
            ("top_snake", {"uma_resolution_status": "disputed"}),
        ):
            s1_bad = {
                "m_a": "m1", "m_b": "m2", "tok_a": "ta", "tok_b": "tb",
                "fr_a": 0.0, "fr_b": 0.0, "fe_a": 1.0, "fe_b": 1.0, "lbl_a": "NO", "lbl_b": "YES",
                "now_ts": now_s,
                "candidate_box": {**base_cand, **extra_cand},
            }
            self.assertIsNone(
                rp.evaluate_d1_box_synth_split_upgrade(harv_s8, s1=s1_bad, s2=s2_s8, bk_a=bk_a8, bk_b=bk_b8, bk_oa=bk_oa8, bk_ob=bk_ob8, direct_filled=False, live_walk_cap=0.990),
                disp_lbl,
            )

        s1_ok8 = {
            "m_a": "m1", "m_b": "m2", "tok_a": "ta", "tok_b": "tb",
            "fr_a": 0.0, "fr_b": 0.0, "fe_a": 1.0, "fe_b": 1.0, "lbl_a": "NO", "lbl_b": "YES",
            "now_ts": now_s,
            "candidate_box": {**base_cand, "leg_a": {"neg_risk": False, "umaResolutionStatus": "active"}},
        }
        plan_ok8 = rp.evaluate_d1_box_synth_split_upgrade(harv_s8, s1=s1_ok8, s2=s2_s8, bk_a=bk_a8, bk_b=bk_b8, bk_oa=bk_oa8, bk_ob=bk_ob8, direct_filled=False, live_walk_cap=0.990)
        self.assertIsNotNone(plan_ok8)

        # Direct execution-entry D-001 guard
        res_entry_disp = rp.execute_d1_box_with_synth_split_router(
            _SN(executor=_SN()),
            {"_synth_route_plan": {**plan_ok8, "uma_status": "disputed", "uma_statuses": ("disputed",)}},
        )
        self.assertFalse(res_entry_disp["success"])
        self.assertEqual(res_entry_disp["stage"], "D001_UMA_DISPUTED_STATUS_BLOCKED")

        # Over-cap unwind vs exact 0.93 - 0.92 == 0.01 boundary
        for eff_s, cap_s, expect_ok in ((0.99, 0.99, False), (0.985, 0.99, False), (0.992, 0.99, False), (0.92, 0.93, True)):
            calls_s8 = []
            ex_cap = _SN(
                execute_v8_binary_synth_acquisition=lambda **_kw: (
                    calls_s8.append("synth") or {"executed_synth": True, "shares": 10.0, "effective_unit_cost": eff_s, "notional_usd": round(10.0 * eff_s, 4), "sell_order_id": "OID_S"}
                ),
                execute_snipe_order=lambda **kw: (
                    calls_s8.append(("snipe", kw["max_price_ceiling"])) or _SN(success=True, size=10.0, price=kw["max_price_ceiling"], notional_usd=round(10.0 * kw["max_price_ceiling"], 4), order_id="OID_D")
                ),
                execute_unwind_order=lambda *_a, **_kw: (
                    calls_s8.append("unwind") or {"success": True, "matched_size": 10.0, "orderID": "OID_U"}
                ),
            )
            s3_cap = {
                "_synth_route_plan": {
                    "box_id": "BOX_CAP8",
                    "plan": _SN(routed_box_unit_cost=eff_s + 0.01),
                    "q_int": 10,
                    "live_walk_cap": cap_s,
                    "direct_fallback_ok": False,
                    "uma_status": "active",
                    "uma_statuses": ("active",),
                    "legs": (
                        {"idx": 1, "side": "NO", "tok": "ta", "opp": "oa", "mkt": "m1", "cid": "c1", "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "NO", "route": _SN(recommended_route="DIRECT_ASK", effective_unit_cost=0.01)},
                        {"idx": 2, "side": "YES", "tok": "tb", "opp": "ob", "mkt": "m2", "cid": "c2", "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "YES", "route": _SN(recommended_route="SYNTH_SPLIT_SELL", effective_unit_cost=eff_s)},
                    ),
                }
            }
            out_cap = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_cap), s3_cap)
            if expect_ok:
                self.assertTrue(out_cap["success"])
                self.assertEqual(calls_s8, ["synth", ("snipe", 0.01)])
            else:
                self.assertFalse(out_cap["success"])
                self.assertEqual(out_cap["stage"], "SYNTH_DIRECT_LEG_OVERCAP")
                self.assertTrue(out_cap["legged_out"])
                self.assertEqual(calls_s8, ["synth", "unwind"])

        # 3. GAS_CROSS_HORIZON_AND_LADDER_R0: 7 Challenger 2 exploits + 10 adjacent loopholes + positive controls
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_15_end = _dt(2026, 5, 15, 23, 59, 59, tzinfo=ny).timestamp()
        may_25_end = _dt(2026, 5, 25, 23, 59, 59, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g8 = {t: _mk_book(t, "g8", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg8_a", "ng8_a", "yg8_b", "ng8_b")}

        m_g8_ref = _mk_canon(mid="g8_ref", event_id="ev_g8", q="Will US regular gas hit $3.90 by May 25, 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg8_a", nt="ng8_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_25_end)
        m_g8_may31 = _mk_canon(mid="g8_m31", event_id="ev_g8", q="Will US regular gas hit $3.80 in May 2026?", desc="AAA regular gas.", src="https://gasprices.aaa.com/", yt="yg8_b", nt="ng8_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)

        # gl_txt deadline shadowing & conflict
        m_gl_by15 = _dc_replace(m_g8_may31, market_id="g8_gl15", event_title="US regular gas prices in May 2026", question="Will US regular gas hit $3.80?", group_item_title="By May 15, 2026", end_ts=may_15_end)
        m_gl_bef15 = _dc_replace(m_g8_may31, market_id="g8_glb15", event_title="US regular gas prices in May 2026", question="Will US regular gas hit $3.80?", group_item_title="Before May 15, 2026", end_ts=may_15_end)
        m_gl_win_conf = _dc_replace(m_g8_may31, market_id="g8_glwc", question="Will US regular gas hit $3.80 by May 20, 2026?", group_item_title="By May 15, 2026")
        self.assertIsNone(macro._parse_gas_window(m_gl_bef15))
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g8_ref, m_gl_by15], bks_g8, verifier=ver_may, now_ts=now_may), [])
        self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g8_ref, m_gl_win_conf], bks_g8, verifier=ver_may, now_ts=now_may), [])

        # Compound or/and, ev_t if, (LOW) in q, (LOW) vs (HIGH), gl strike conflict, two thresholds, strict+paren, neg_risk_augmented
        for bad_lbl, m_bad_leg_a, m_bad_leg_b in (
            ("or_disj", _dc_replace(m_g8_ref, question="Will US regular gas hit $4.50 or the Fed cut rates in May 2026?", end_ts=may_31_end), m_g8_may31),
            ("or_above_num", _dc_replace(m_g8_ref, question="Will US regular gas hit $3.95 or above $4.00 in May 2026?", end_ts=may_31_end), m_g8_may31),
            ("and_conj", m_g8_ref, _dc_replace(m_g8_may31, question="Will US regular gas hit $3.80 and the Fed cut rates in May 2026?")),
            ("ev_title_if", _dc_replace(m_g8_ref, event_title="If OPEC cuts production, US gas prices", end_ts=may_31_end), m_g8_may31),
            ("q_low_no_gl", m_g8_may31, _dc_replace(m_g8_ref, question="Will US regular gas hit $3.20 (LOW) in May 2026?", group_item_title="", end_ts=may_31_end)),
            ("low_vs_high", _dc_replace(m_g8_ref, question="Will US regular gas hit $3.90 (LOW) in May 2026?", group_item_title="↑ $3.90", end_ts=may_31_end), m_g8_may31),
            ("gl_strike_conf", _dc_replace(m_g8_ref, question="Will US regular gas hit $3.90 in May 2026?", group_item_title=">$3.70", end_ts=may_31_end), m_g8_may31),
            ("two_thresh", _dc_replace(m_g8_ref, question="Will US regular gas hit $4.50 then drop below $3.50 in May 2026?", end_ts=may_31_end), m_g8_may31),
            ("strict_paren_desc", _dc_replace(m_g8_ref, question="Will US regular gas settle strictly above $3.90 in May 2026?", description="AAA regular gas (or higher).", end_ts=may_31_end), _dc_replace(m_g8_may31, question="Will US regular gas settle above $3.90 in May 2026?", description="AAA regular gas or higher.")),
            ("nr_augmented", _dc_replace(m_g8_ref, neg_risk_augmented=True, end_ts=may_31_end), m_g8_may31),
            ("ca_abbr", _dc_replace(m_g8_ref, question="Will regular gas in CA hit $4.50 in May 2026?", end_ts=may_31_end), m_g8_may31),
            ("ca_no_prep", _dc_replace(m_g8_ref, question="Will CA regular gas hit $4.50 in May 2026?", end_ts=may_31_end), m_g8_may31),
            ("dc_only", _dc_replace(m_g8_ref, question="Will regular gas in D.C. hit $4.50 in May 2026?", end_ts=may_31_end), m_g8_may31),
            ("desc_ca_no_aaa", _dc_replace(m_g8_ref, description="Resolves using California regular gasoline average via https://gasprices.aaa.com/ in ET.", end_ts=may_31_end), m_g8_may31),
            ("ng_ca_vs_us", _dc_replace(m_g8_ref, event_title="Natural gas May 2026", question="Will California natural gas hit $4.50 in May 2026?", resolution_source="https://www.eia.gov", description="EIA natural gas.", end_ts=may_31_end), _dc_replace(m_g8_may31, event_title="Natural gas May 2026", question="Will US natural gas hit $3.50 in May 2026?", resolution_source="https://www.eia.gov", description="EIA natural gas.")),
            ("ng_waha_vs_hh", _dc_replace(m_g8_ref, event_title="Natural gas May 2026", question="Will Waha natural gas hit $4.50 in May 2026?", resolution_source="https://www.eia.gov", description="Waha hub.", end_ts=may_31_end), _dc_replace(m_g8_may31, event_title="Natural gas May 2026", question="Will Henry Hub natural gas hit $3.50 in May 2026?", resolution_source="https://www.eia.gov", description="Henry Hub.")),
            ("tx_diesel_stocks", _dc_replace(m_g8_ref, event_title="Diesel stocks May 2026", question="Will Texas diesel stocks hit 500 in May 2026?", resolution_source="https://www.eia.gov", description="EIA diesel.", end_ts=may_31_end), _dc_replace(m_g8_may31, event_title="Diesel stocks May 2026", question="Will US diesel stocks hit 450 in May 2026?", resolution_source="https://www.eia.gov", description="EIA diesel.")),
            ("us_diesel_stocks_vs_retail", _dc_replace(m_g8_ref, event_title="Diesel May 2026", question="Will US diesel stocks hit 500 in May 2026?", resolution_source="https://www.eia.gov", description="EIA diesel.", end_ts=may_31_end), _dc_replace(m_g8_may31, event_title="Diesel May 2026", question="Will US diesel retail price hit $3.50 in May 2026?", resolution_source="https://www.eia.gov", description="EIA diesel.")),
        ):
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_bad_leg_a, m_bad_leg_b], bks_g8, verifier=ver_may, now_ts=now_may), [], bad_lbl)

        # Positive Gas controls (0 scrape calls)
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=AssertionError("scrape must not run")):
            m_pos_by15_hi = _dc_replace(m_g8_ref, market_id="g8_p15", event_title="US regular gas prices in May 2026", question="Will US regular gas hit $3.90?", group_item_title="By May 15, 2026", end_ts=may_15_end)
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_pos_by15_hi, m_g8_may31], bks_g8, verifier=ver_may, now_ts=now_may)), 1)
            m_pos_ng_a = _dc_replace(m_g8_ref, market_id="g8_nga", event_title="Henry Hub natural gas May 2026", question="Will Henry Hub natural gas hit $4.00 in May 2026?", resolution_source="https://www.eia.gov", description="New York Mercantile Exchange Henry Hub futures.", end_ts=may_31_end)
            m_pos_ng_b = _dc_replace(m_g8_may31, market_id="g8_ngb", event_title="Henry Hub natural gas May 2026", question="Will Henry Hub natural gas hit $3.50 in May 2026?", resolution_source="https://www.eia.gov", description="New York Mercantile Exchange Henry Hub futures.")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_pos_ng_a, m_pos_ng_b], bks_g8, verifier=ver_may, now_ts=now_may)), 1)
            m_pos_eu_a = _dc_replace(m_g8_ref, market_id="g8_eua", event_title="EU diesel stocks May 2026", question="Will EU diesel stocks hit 500 in May 2026?", resolution_source="https://ec.europa.eu/eurostat", description="ARA Insights Global.", end_ts=may_31_end)
            m_pos_eu_b = _dc_replace(m_g8_may31, market_id="g8_eub", event_title="EU diesel stocks May 2026", question="Will European diesel stocks hit 450 in May 2026?", resolution_source="https://ec.europa.eu/eurostat", description="ARA Insights Global.")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_pos_eu_a, m_pos_eu_b], bks_g8, verifier=ver_may, now_ts=now_may)), 1)
            m_pos_low_a = _dc_replace(m_g8_ref, market_id="g8_lowa", event_title="US regular gas May 2026", question="Will US regular gas hit $3.50 (LOW) in May 2026?", group_item_title="$3.50 (LOW)", end_ts=may_31_end)
            m_pos_low_b = _dc_replace(m_g8_may31, market_id="g8_lowb", event_title="US regular gas May 2026", question="Will US regular gas hit $3.60 (LOW) in May 2026?", group_item_title="$3.60 (LOW)")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_pos_low_a, m_pos_low_b], bks_g8, verifier=ver_may, now_ts=now_may)), 1)

        # 4. B3_BARRIER_MONO_BOX & parse_strike_contract
        for bad_b_q in (
            "Will NVDA be unable to hit $140?",
            "Is NVDA unlikely to hit $140?",
            "Is it impossible for NVDA to hit $140?",
            "Will there be no NVDA hit of $140?",
            "Will neither NVDA nor AAPL hit $140?",
            "Will NVDA hit $140 unless halted?",
            "Will NVDA hit $140 except on holiday?",
            "Will NVDA hit $140 instead of $130?",
            "Will NVDA fail on hitting $140?",
            "Will NVDA hit $140 or AAPL hit $250?",
            "Will NVDA hit $140 and AAPL hit $250?",
            "Will NVDA TWAP exceed $140?",
            "Will NVDA average exceed $140?",
        ):
            self.assertIsNone(bo.parse_barrier_direction(bad_b_q), bad_b_q)
        self.assertEqual(bo.parse_barrier_direction("Will NVDA hit $140 on or before Nov 30, 2026?"), "UP")
        self.assertEqual(bo.parse_barrier_direction("Will NVDA hit $120?", "↓ $120"), "DOWN")

        ev_b8 = {
            "id": "ev_b8", "slug": "nvda-hit", "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "b8_cls", "question": "Will NVDA be above $130 by Dec 31?", "description": "Resolves Yes if NVDA closes above $130.", "clobTokenIds": ["yb1", "nb1"]},
                {"id": "b8_twap", "question": "Will NVDA hit $135?", "description": "Resolves based on 1h TWAP average price.", "clobTokenIds": ["yb2", "nb2"]},
                {"id": "b8_early", "question": "Will NVDA hit $150?", "startDate": "2026-10-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z", "clobTokenIds": ["yb3", "nb3"]},
                {"id": "b8_dec", "question": "Will NVDA hit $140?", "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-12-31T23:59:59Z", "clobTokenIds": ["yb4", "nb4"]},
            ],
        }
        rungs_b8 = bo.parse_hit_event(ev_b8, "NVDA", "MONTHLY", "nvda-hit")
        self.assertEqual([r.market_id for r in rungs_b8], ["b8_early", "b8_dec"])
        self.assertLess(rungs_b8[0].start_ts, rungs_b8[1].start_ts)
        rows_b8_early = [{"direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id, "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token, "ask_yes": 0.50, "ask_no": 0.40, "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag} for r in rungs_b8]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_b8_early, fee_rate=0.0, max_box_cost_net=0.995), [])

        rows_nr_blank = [
            {"direction": "UP", "strike": 140.0, "market_id": "nb1", "event_id": "ev_nb", "asset": "NVDA", "neg_risk": True, "neg_risk_market_id": "", "yes_token": "yn1", "no_token": "nn1", "ask_yes": 0.50, "ask_no": 0.40, "start_ts": 1000.0, "end_ts": 9000.0, "cancel_rule_tag": "NEGRISK_NO"},
            {"direction": "UP", "strike": 150.0, "market_id": "nb2", "event_id": "ev_nb", "asset": "NVDA", "neg_risk": True, "neg_risk_market_id": "", "yes_token": "yn2", "no_token": "nn2", "ask_yes": 0.40, "ask_no": 0.40, "start_ts": 1000.0, "end_ts": 9000.0, "cancel_rule_tag": "NEGRISK_NO"},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_nr_blank, fee_rate=0.0, max_box_cost_net=0.995), [])

        desc_bin = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        for bad_s_q, bad_s_gl in (
            ("Will BTC close below $80,000 or ETH close below $3,000?", ""),
            ("Will BTC close below $80,000 or above $90,000?", ""),
            ("Will BTC close above $80,000 and ETH close above $3,000?", ""),
            ("Will BTC close outside $80,000 - $90,000?", "$80,000 - $90,000"),
            ("Will BTC close not between $80,000 and $90,000?", "$80,000 - $90,000"),
            ("Will BTC close except $80,000 - $90,000?", "$80,000 - $90,000"),
        ):
            self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid="s8_bad", q=bad_s_q, group_title=bad_s_gl, desc=desc_bin, yt="ys", nt="ns", end_ts=now_s + 86400.0)), bad_s_q)

        p_inc_lt = dls.parse_strike_contract(_mk_canon(mid="s8_ilt", q="Will BTC be between $80,000 and $85,000?", group_title="$80,000 - $85,000", desc=desc_bin + " Inclusive of $80,000 and less than $85,000.", yt="ys", nt="ns", end_ts=now_s + 86400.0))
        self.assertTrue(p_inc_lt.lower_inclusive)
        self.assertFalse(p_inc_lt.upper_inclusive)
        p_paren_str = dls.parse_strike_contract(_mk_canon(mid="s8_pstr", q="Will BTC close above $85,000?", desc=desc_bin + " (strictly above $85,000). See $85,000 or higher.", yt="ys", nt="ns", end_ts=now_s + 86400.0))
        self.assertEqual(p_paren_str.comparator, "GT")
        p_ws_gte = dls.parse_strike_contract(_mk_canon(mid="s8_wsg", q="Will BTC close greater   than   or   equal   to $80,000?", desc=desc_bin, yt="ys", nt="ns", end_ts=now_s + 86400.0))
        self.assertEqual(p_ws_gte.comparator, "GTE")

        # 5. WX_HIGH_LOW_NEGRISK_CORRIDOR_R0 / FAMILY_H / parse_weather_measurable_contract
        def _mk_wx8(mid: str, q: str, *, gl: str = "", ev_t: str = "", nr: bool = True, nr_gid: str = "nr_wx8", nr_aug: bool = False, eob: bool = True, acc: bool = True, yt: str = "y_w1", nt: str = "n_w1") -> dls.CanonicalBinaryMarket:
            m = _mk_canon(mid=mid, event_id="ev_wx8", q=q, group_title=gl, desc="Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees.", src="https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", neg_risk=nr, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=now_s + 86400.0)
            return _dc_replace(m, event_title=ev_t or q, neg_risk_augmented=nr_aug, enable_order_book=eob, accepting_orders=acc)

        for wx_q, wx_gl, exp_comp in (
            ("Will the highest temperature at KLGA be higher than 72°F on May 20, 2026?", "", "GT"),
            ("Will the highest temperature at KLGA be greater than 72°F on May 20, 2026?", "", "GT"),
            ("Will the highest temperature at KLGA be more than 72°F on May 20, 2026?", "", "GT"),
            ("Will the highest temperature at KLGA exceed 72°F on May 20, 2026?", "", "GT"),
            ("Will the highest temperature at KLGA be strictly greater than 72°F on May 20, 2026?", "", "GT"),
            ("Will the lowest temperature at KLGA be less than 74°F on May 20, 2026?", "", "LT"),
            ("Will the lowest temperature at KLGA be lower than 74°F on May 20, 2026?", "", "LT"),
            ("Will the lowest temperature at KLGA be strictly less than 74°F on May 20, 2026?", "", "LT"),
            ("Will the highest temperature at KLGA be ≥75°F on May 20, 2026?", "", "GTE"),
            ("Will the highest temperature at KLGA be ≥75F on May 20, 2026?", "", "GTE"),
            ("Will the lowest temperature at KLGA be ≤75°F on May 20, 2026?", "", "LTE"),
            ("Will the highest temperature at KLGA be 72°F or higher on May 20, 2026?", "72°F", "GTE"),
            ("Will the highest temperature at KLGA be 72°F on May 20, 2026?", "72°F", "RANGE"),
            ("Will the highest temperature at KLGA be 72°F on May 20, 2026?", "", "RANGE"),
        ):
            pw8 = dls.parse_weather_measurable_contract(_mk_wx8("wx8_c", wx_q, gl=wx_gl))
            self.assertIsNotNone(pw8, wx_q)
            self.assertEqual(pw8.comparator, exp_comp, wx_q)

        for bad_wx_m, lbl_w in (
            (_mk_wx8("wx_if", "Will the highest temperature at KLGA be 72°F on May 20, 2026 if sunny?"), "cond_if"),
            (_mk_wx8("wx_unl", "Will the highest temperature at KLGA be 72°F on May 20, 2026 unless rainy?"), "cond_unless"),
            (_mk_wx8("wx_exc", "Will the highest temperature at KLGA be 72°F on May 20, 2026 excluding holidays?"), "cond_excl"),
            (_mk_wx8("wx_or", "Will the highest temperature at KLGA be 60-61°F or rain on May 20, 2026?", gl="60-61°F"), "disj_or"),
            (_mk_wx8("wx_isnt", "Isn't the highest temperature at KLGA 60-61°F on May 20, 2026?", gl="60-61°F"), "contr_isnt"),
            (_mk_wx8("wx_aug", "Will the highest temperature at KLGA be 72°F on May 20, 2026?", nr_aug=True), "nr_aug"),
            (_mk_wx8("wx_eob", "Will the highest temperature at KLGA be 72°F on May 20, 2026?", eob=False), "eob_false"),
            (_mk_wx8("wx_acc", "Will the highest temperature at KLGA be 72°F on May 20, 2026?", acc=False), "acc_false"),
            (_mk_wx8("wx_by", "Will the highest temperature at KLGA hit 72°F by May 20, 2026?", ev_t="KLGA Weather on May 25, 2026"), "by_date"),
            (_mk_wx8("wx_bef", "Will the highest temperature at KLGA hit 72°F before May 20, 2026?", ev_t="KLGA Weather on May 25, 2026"), "before_date"),
            (_mk_wx8("wx_wk", "Will the highest temperature at KLGA hit 72°F Week of May 20, 2026?", ev_t="KLGA Weather on May 25, 2026"), "week_of"),
        ):
            self.assertIsNone(dls.parse_weather_measurable_contract(bad_wx_m), lbl_w)

        # H.3b Challenger 2 trap pairs -> 0 CLASS_A/CLASS_B leaks
        bks_wx8 = {t: _mk_book(t, "wx8", [(0.40, 60.0)], now_ts=now_s) for t in ("y_w1", "n_w1", "y_w2", "n_w2")}
        for pair_lbl, m_wx_a, m_wx_b in (
            ("higher_than", _mk_wx8("w8_1a", "Will the highest temperature at KLGA be higher than 72°F on May 20, 2026?", nr_gid="nr_a", yt="y_w1", nt="n_w1"), _mk_wx8("w8_1b", "Will the lowest temperature at KLGA be 74-75°F on May 20, 2026?", gl="74-75°F", nr_gid="nr_b", yt="y_w2", nt="n_w2")),
            ("gl_bare_override", _mk_wx8("w8_2a", "Will the highest temperature at KLGA be 72°F or higher on May 20, 2026?", gl="72°F", nr_gid="nr_a", yt="y_w1", nt="n_w1"), _mk_wx8("w8_2b", "Will the lowest temperature at KLGA be 74-75°F on May 20, 2026?", gl="74-75°F", nr_gid="nr_b", yt="y_w2", nt="n_w2")),
            ("less_than_low", _mk_wx8("w8_3a", "Will the lowest temperature at KLGA be less than 74°F on May 20, 2026?", nr_gid="nr_a", yt="y_w1", nt="n_w1"), _mk_wx8("w8_3b", "Will the highest temperature at KLGA be 70-72°F on May 20, 2026?", gl="70-72°F", nr_gid="nr_b", yt="y_w2", nt="n_w2")),
            ("unicode_gte", _mk_wx8("w8_4a", "Will the highest temperature at KLGA be ≥75°F on May 20, 2026?", nr_gid="nr_a", yt="y_w1", nt="n_w1"), _mk_wx8("w8_4b", "Will the lowest temperature at KLGA be 77-78°F on May 20, 2026?", gl="77-78°F", nr_gid="nr_b", yt="y_w2", nt="n_w2")),
        ):
            opps_w8, _ = dls.detect_family_h_weather_measurable([m_wx_a, m_wx_b], bks_wx8)
            self.assertEqual([o for o in opps_w8 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], pair_lbl)

    def test_29_iter9_strict_whitelist_and_synth_safety(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt
        from types import SimpleNamespace as _SN

        ny = macro.NY_TZ
        now_s = time.time()
        desc_fr = "Official Reuters settlement criteria."
        src_fr = "https://www.reuters.com"
        ver_fr = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))

        # 1. V7_FRECHET_POLYTOPE_ARB: inverted modals, total <noun>, exclusivity/OT, cand_b symmetry,
        #    arbitrary event/temporal PPs ("on election day"), authority & groupItemTitle parity
        neg_fr9 = [
            ("were_did_modal", "Were Team A to win did Team B win AND Team C win?", "Will Team C win?", src_fr, ""),
            ("would_were_modal", "Would Team A win were Team B to forfeit AND Team C win?", "Will Team C win?", src_fr, ""),
            ("had_would_modal", "Had Team A scored would Team B win AND Team C win?", "Will Team C win?", src_fr, ""),
            ("total_points", "Will Team A score 20 AND Team B score 20 total points?", "Will Team A score 20?", src_fr, ""),
            ("total_goals", "Will Team A score 2 AND Team B score 2 total goals?", "Will Team A score 2?", src_fr, ""),
            ("solely", "Will Team A win AND Team B win solely?", "Will Team A win?", src_fr, ""),
            ("exclusively", "Will Team A win AND Team B win exclusively?", "Will Team A win?", src_fr, ""),
            ("in_ot", "Will Team A win AND Team B win in OT?", "Will Team A win?", src_fr, ""),
            ("in_q1_mid_a", "Will Team A win in Q1 AND Team B win?", "Will Team B win?", src_fr, ""),
            ("game1_mid_a", "Will Team A win Game 1 AND Team B win?", "Will Team B win?", src_fr, ""),
            ("rev3_on_election_day", "Will Candidate A win AND Candidate B win on election day?", "Will Candidate A win?", src_fr, ""),
            ("auth_unspec_vs_reuters", "Will Team A win AND Team B win?", "Will Team A win?", "", ""),
            ("git_hidden_qual", "Will Team A win AND Team B win?", "Will Team A win?", src_fr, "Playoffs"),
        ]
        for label, q_ab, q_m, src_m, git_m in neg_fr9:
            m1 = _mk_canon(mid=f"fr9_{label}_ab", q=q_ab, desc=desc_fr if src_m else "", src=src_m, group_title=git_m, yt=f"yf9_{label}_ab", nt=f"nf9_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fr9_{label}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf9_{label}_m", nt=f"nf9_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bk = {
                f"yf9_{label}_ab": _mk_book(f"yf9_{label}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf9_{label}_ab": _mk_book(f"nf9_{label}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf9_{label}_m": _mk_book(f"yf9_{label}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf9_{label}_m": _mk_book(f"nf9_{label}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s), [], label)

        pos_fr9 = [
            ("both_election_day", "Will Candidate A win on election day AND Candidate B win on election day?", "Will Candidate A win on election day?"),
            ("by_25bps", "Will Fed cut by 25bps AND CPI fall?", "Will Fed cut by 25bps?"),
            ("at_least_20", "Will Team A score at least 20 AND Team B win?", "Will Team A score at least 20?"),
        ]
        for label, q_ab, q_m in pos_fr9:
            m1 = _mk_canon(mid=f"fr9p_{label}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf9p_{label}_ab", nt=f"nf9p_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fr9p_{label}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf9p_{label}_m", nt=f"nf9p_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bk = {
                f"yf9p_{label}_ab": _mk_book(f"yf9p_{label}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf9p_{label}_ab": _mk_book(f"nf9p_{label}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf9p_{label}_m": _mk_book(f"yf9p_{label}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf9p_{label}_m": _mk_book(f"nf9p_{label}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(len(r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s)), 1, label)

        # 2. SYNTH_SPLIT_ROUTER: execution-entry 6707502 block + positive-fee rem_lim over-cap abort & net pass
        calls_kmia = []
        ex_kmia = _SN(
            execute_v8_binary_synth_acquisition=lambda **kw: calls_kmia.append("synth") or {},
            execute_snipe_order=lambda **kw: calls_kmia.append("snipe") or {},
        )
        plan_kmia = {
            "_synth_route_plan": {
                "box_id": "BOX_KMIA_9",
                "plan": _SN(routed_box_unit_cost=0.95),
                "q_int": 10,
                "live_walk_cap": 0.99,
                "direct_fallback_ok": False,
                "uma_status": "active",
                "uma_statuses": ("active",),
                "legs": (
                    {"idx": 1, "side": "NO", "tok": "ta", "opp": "oa", "mkt": "6707502", "cid": "c1", "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "NO", "route": _SN(recommended_route="DIRECT_ASK", effective_unit_cost=0.03)},
                    {"idx": 2, "side": "YES", "tok": "tb", "opp": "ob", "mkt": "m2", "cid": "c2", "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "YES", "route": _SN(recommended_route="SYNTH_SPLIT_SELL", effective_unit_cost=0.92)},
                ),
            }
        }
        res_kmia = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_kmia), plan_kmia)
        self.assertFalse(res_kmia["success"])
        self.assertEqual(res_kmia["stage"], "D001_FROZEN_KMIA_MARKET_BLOCKED:6707502")
        self.assertEqual(calls_kmia, [])

        calls_overcap = []
        def _snipe_overcap(**kw):
            calls_overcap.append(("snipe", kw["max_price_ceiling"]))
            if kw["max_price_ceiling"] < 0.05:
                return _SN(success=False, size=0.0, error=f"CEILING_EXCEEDED:{kw['max_price_ceiling']}")
            return _SN(success=True, size=10.0, price=0.05)

        ex_overcap = _SN(
            execute_v8_binary_synth_acquisition=lambda **kw: calls_overcap.append(("synth", kw["market_id"])) or {"executed_synth": True, "shares": 10.0, "effective_unit_cost": 0.945, "notional_usd": 9.45, "sell_order_id": "S_OC"},
            execute_snipe_order=_snipe_overcap,
            execute_unwind_order=lambda *a, **kw: calls_overcap.append("unwind") or {"success": True, "matched_size": 10.0},
        )
        plan_overcap = {
            "_synth_route_plan": {
                "box_id": "BOX_FEE_OC",
                "plan": _SN(routed_box_unit_cost=0.995),
                "q_int": 10,
                "live_walk_cap": 1.00,
                "direct_fallback_ok": False,
                "uma_status": "active",
                "uma_statuses": ("active",),
                "legs": (
                    {"idx": 1, "side": "NO", "tok": "ta", "opp": "oa", "mkt": "m1", "cid": "c1", "fr": 0.25, "fe": 1.0, "bk": {"minimum_tick_size": "0.01"}, "opp_bk": {}, "nr": False, "lbl": "NO", "route": _SN(recommended_route="DIRECT_ASK", effective_unit_cost=0.05, target_worst_ask_px=0.05)},
                    {"idx": 2, "side": "YES", "tok": "tb", "opp": "ob", "mkt": "m2", "cid": "c2", "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "YES", "route": _SN(recommended_route="SYNTH_SPLIT_SELL", effective_unit_cost=0.945)},
                ),
            }
        }
        res_oc = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_overcap), plan_overcap)
        self.assertFalse(res_oc["success"])
        self.assertTrue(res_oc["legged_out"])
        self.assertIn("CEILING_EXCEEDED", res_oc["stage"])
        self.assertLessEqual(calls_overcap[1][1], 0.0419)
        self.assertEqual(calls_overcap[2], "unwind")

        calls_pos_fee = []
        ex_pos_fee = _SN(
            execute_v8_binary_synth_acquisition=lambda **kw: calls_pos_fee.append("synth") or {"executed_synth": True, "shares": 10.0, "effective_unit_cost": 0.92, "notional_usd": 9.20, "sell_order_id": "S_OK"},
            execute_snipe_order=lambda **kw: calls_pos_fee.append(("snipe", kw["max_price_ceiling"])) or _SN(success=True, size=10.0, price=0.05, order_id="D_OK"),
            execute_unwind_order=lambda *a, **kw: calls_pos_fee.append("unwind") or {"success": True, "matched_size": 10.0},
        )
        plan_pos_fee = {
            "_synth_route_plan": {
                **plan_overcap["_synth_route_plan"],
                "box_id": "BOX_FEE_OK",
                "legs": (
                    plan_overcap["_synth_route_plan"]["legs"][0],
                    {"idx": 2, "side": "YES", "tok": "tb", "opp": "ob", "mkt": "m2", "cid": "c2", "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "YES", "route": _SN(recommended_route="SYNTH_SPLIT_SELL", effective_unit_cost=0.92)},
                ),
            }
        }
        res_fee_ok = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_pos_fee), plan_pos_fee)
        self.assertTrue(res_fee_ok["success"])
        self.assertGreater(res_fee_ok["leg_1"]["price"], 0.065)
        self.assertLess(res_fee_ok["leg_1"]["price"] + res_fee_ok["leg_2"]["price"], 1.00)

        # 3. GAS_CROSS_HORIZON_AND_LADDER_R0: Challenger 4 11 traps + positive controls (0 scrape calls)
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_20_end = _dt(2026, 5, 20, 23, 59, 59, tzinfo=ny).timestamp()
        may_25_end = _dt(2026, 5, 25, 23, 59, 59, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g9 = {t: _mk_book(t, "g9", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg9_a", "ng9_a", "yg9_b", "ng9_b")}
        m_g9_hi = _mk_canon(mid="g9_hi", event_id="ev_g9", q="Will US regular gas hit $3.90 in May 2026?", desc="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg9_a", nt="ng9_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)
        m_g9_lo = _mk_canon(mid="g9_lo", event_id="ev_g9", q="Will US regular gas hit $3.80 in May 2026?", desc="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg9_b", nt="ng9_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end)

        for lbl_g9, ma_g9, mb_g9 in (
            ("GATK1C_ev_wk_q_may", m_g9_hi, _dc_replace(m_g9_lo, event_title="US regular gas prices week of May 4, 2026")),
            ("GATK1_ev_before", _dc_replace(m_g9_hi, event_title="US regular gas prices before May 15, 2026", question="Will US regular gas hit $3.90 by May 25, 2026?", end_ts=may_25_end), m_g9_lo),
            ("GATK2_desc_prem", _dc_replace(m_g9_hi, question="Will US gas hit $4.50 in May 2026?", description="Resolves using AAA national premium gasoline average via https://gasprices.aaa.com/ in ET."), m_g9_lo),
            ("GATK2B_desc_diesel", _dc_replace(m_g9_hi, question="Will US gas hit $4.50 in May 2026?", description="Resolves using AAA national diesel average via https://gasprices.aaa.com/ in ET."), m_g9_lo),
            ("GATK8_wholesale", _dc_replace(m_g9_hi, question="Will US wholesale regular gas hit $4.50 in May 2026?"), m_g9_lo),
            ("GATK3_ID", _dc_replace(m_g9_hi, question="Will ID regular gas hit $4.50 in May 2026?"), m_g9_lo),
            ("GATK3_IN", _dc_replace(m_g9_hi, question="Will IN regular gas hit $4.50 in May 2026?"), m_g9_lo),
            ("GATK4_CAs", _dc_replace(m_g9_hi, question="Will CA's regular gas hit $4.50 in May 2026?"), m_g9_lo),
            ("GATK4_Calif", _dc_replace(m_g9_hi, question="Will Calif. regular gas hit $4.50 in May 2026?"), m_g9_lo),
            ("GATK7B_prior_opec", m_g9_hi, _dc_replace(m_g9_lo, question="Will US regular gas hit $3.80 prior to OPEC meeting in May 2026?")),
            ("GATK7D_semicolon", _dc_replace(m_g9_hi, question="Will US regular gas hit $4.50 or higher; Fed cuts rates in May 2026?"), m_g9_lo),
        ):
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([ma_g9, mb_g9], bks_g9, verifier=ver_may, now_ts=now_may), [], lbl_g9)

        scrape_calls = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls.append(1)):
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g9_hi, m_g9_lo], bks_g9, verifier=ver_may, now_ts=now_may)), 1, "POS_IN_MAY")
            m_g9_wk = _dc_replace(m_g9_hi, market_id="g9_wk", event_title="US regular gas prices May 2026", question="Will US regular gas hit $3.90 week of May 4, 2026?", start_ts=_dt(2026, 5, 4, 0, 0, tzinfo=ny).timestamp(), end_ts=_dt(2026, 5, 10, 23, 59, 59, tzinfo=ny).timestamp())
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g9_wk, m_g9_lo], bks_g9, verifier=ver_may, now_ts=now_may)), 1, "POS_WEEK_SUB_MONTH")
            m_g9_oobe = _dc_replace(m_g9_hi, market_id="g9_oobe", event_title="US regular gas prices May 2026", question="Will US regular gas hit $3.90 on or before May 20, 2026?", end_ts=may_20_end)
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g9_oobe, m_g9_lo], bks_g9, verifier=ver_may, now_ts=now_may)), 1, "POS_ON_OR_BEFORE_DATE")
            m_g9_neg_desc = _dc_replace(m_g9_hi, market_id="g9_nd", description="Resolves using AAA national regular gasoline average (not premium or diesel) via https://gasprices.aaa.com/ in ET.")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g9_neg_desc, m_g9_lo], bks_g9, verifier=ver_may, now_ts=now_may)), 1, "POS_DESC_NOT_PREM_OR_DIESEL")
        self.assertEqual(scrape_calls, [])

        # 4. B3_BARRIER_MONO_BOX: survival barriers, gl negation, / & , multi-asset, conditionals, has_q_touch_marker bypass
        for b3_q, b3_gl in (
            ("Will NVDA stay above $130 until Dec 31?", ""),
            ("Will NVDA remain above $130?", ""),
            ("Will NVDA hold below $160?", ""),
            ("Will NVDA hit $140?", "not ↑ $140"),
            ("Will NVDA/AMD hit $140?", ""),
            ("Will NVDA hit $140, AMD hit $150?", ""),
            ("Will NVDA hit $140 if SPY rises?", ""),
            ("Will NVDA hit $140 unless halted?", ""),
            ("Will NVDA hit $140 provided QQQ rises?", ""),
        ):
            self.assertIsNone(bo.parse_barrier_direction(b3_q, b3_gl), (b3_q, b3_gl))
        self.assertEqual(bo.parse_barrier_direction("Will NVDA hit $140 on or before Dec 31, 2026?"), "UP")
        self.assertEqual(bo.parse_barrier_direction("Will BTC/USD hit $100,000?"), "UP")

        ev_b9 = {
            "id": "ev_b9", "slug": "nvda-hit", "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "b9_cls_ge", "question": "Will NVDA hit $132?", "description": "Resolves Yes if NVDA closes >= $132.", "clobTokenIds": ["y9_1", "n9_1"]},
                {"id": "b9_settle", "question": "Will NVDA hit $134?", "description": "Resolves Yes if settled at or above $134.", "clobTokenIds": ["y9_2", "n9_2"]},
                {"id": "b9_dclose", "question": "Will NVDA hit $136?", "description": "Resolves Yes on daily close above $136.", "clobTokenIds": ["y9_3", "n9_3"]},
                {"id": "b9_ok_150", "question": "Will NVDA hit $150?", "description": "Resolves Yes if any 1m candle high reaches $150.", "clobTokenIds": ["y9_4", "n9_4"]},
                {"id": "b9_ok_160", "question": "Will NVDA hit $160?", "description": "Resolves Yes if any 1m candle high reaches $160.", "clobTokenIds": ["y9_5", "n9_5"]},
            ],
        }
        rungs_b9 = bo.parse_hit_event(ev_b9, "NVDA", "MONTHLY", "nvda-hit")
        self.assertEqual([r.market_id for r in rungs_b9], ["b9_ok_150", "b9_ok_160"])
        rows_b9 = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.50 if r.strike == 150.0 else 0.30, "ask_no": 0.60 if r.strike == 150.0 else 0.40,
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
            }
            for r in rungs_b9
        ]
        boxes_b9 = bo.detect_barrier_monotonicity_boxes(rows_b9, fee_rate=0.0, max_box_cost_net=0.995)
        self.assertEqual(len(boxes_b9), 1)
        self.assertEqual((boxes_b9[0]["leg_yes_market_id"], boxes_b9[0]["leg_no_market_id"]), ("b9_ok_150", "b9_ok_160"))

        # 5. parse_strike_contract / ZGAP / V7_MBKT: conditionals & (exclusive) upper bound
        desc_bin = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        for bad_s9 in (
            "Will BTC close above $80,000 if ETH > $3,000?",
            "Will BTC close above $80,000 unless ETH falls?",
            "Will BTC close above $80,000 provided ETH rises?",
            "Will BTC close other than between $80,000 and $90,000?",
            "Will neither BTC close above $80,000 nor ETH above $3,000?",
        ):
            self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid="s9_bad", q=bad_s9, desc=desc_bin, yt="ys9", nt="ns9", end_ts=now_s + 86400.0)), bad_s9)

        m_excl = _mk_canon(
            mid="s9_excl",
            event_id="ev_mb9",
            q="Will BTC be between $80,000 and $85,000?",
            group_title="$80,000 - $85,000",
            desc=desc_bin + " Between $80,000 (inclusive) and $85,000 (exclusive).",
            neg_risk=True,
            nr_gid="nr_mb9",
            yt="ys9e",
            nt="ns9e",
            end_ts=now_s + 86400.0,
        )
        c_excl = dls.parse_strike_contract(m_excl)
        self.assertIsNotNone(c_excl)
        self.assertTrue(c_excl.lower_inclusive)
        self.assertFalse(c_excl.upper_inclusive)
        m_lt80 = _mk_canon(mid="s9_lt", event_id="ev_mb9", q="Will BTC close below $80,000?", desc=desc_bin, neg_risk=True, nr_gid="nr_mb9", yt="ys9l", nt="ns9l", end_ts=now_s + 86400.0)
        m_gt85 = _mk_canon(mid="s9_gt", event_id="ev_mb9", q="Will BTC close above $85,000?", desc=desc_bin, neg_risk=True, nr_gid="nr_mb9", yt="ys9g", nt="ns9g", end_ts=now_s + 86400.0)
        c_lt80 = dls.parse_strike_contract(m_lt80)
        c_gt85 = dls.parse_strike_contract(m_gt85)
        bks_mb9 = {
            "ys9l": _mk_book("ys9l", "s9_lt", [(0.25, 100.0)], now_ts=now_s),
            "ns9l": _mk_book("ns9l", "s9_lt", [(0.80, 100.0)], now_ts=now_s),
            "ys9e": _mk_book("ys9e", "s9_excl", [(0.25, 100.0)], now_ts=now_s),
            "ns9e": _mk_book("ns9e", "s9_excl", [(0.80, 100.0)], now_ts=now_s),
            "ys9g": _mk_book("ys9g", "s9_gt", [(0.25, 100.0)], now_ts=now_s),
            "ns9g": _mk_book("ns9g", "s9_gt", [(0.80, 100.0)], now_ts=now_s),
        }
        self.assertEqual(r3.extract_crypto_range_above_zero_gap_pairs([c_lt80, c_excl, c_gt85], bks_mb9, ver_fr), [])
        self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([m_lt80, m_excl, m_gt85], bks_mb9, verifier=ver_fr, now_ts=now_s), [])

        # 6. WX_HIGH_LOW_NEGRISK_CORRIDOR_R0 / FAMILY_H: no higher/lower, outside, between...or higher, multi-day cues, and/without/while, WXATK8
        def _mk_wx9(mid: str, q: str, *, gl: str = "", ev_t: str = "", src: str = "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees.", nr_gid: str = "nr_wx9", yt: str = "yw9_1", nt: str = "nw9_1") -> dls.CanonicalBinaryMarket:
            m = _mk_canon(mid=mid, event_id="ev_wx9", q=q, group_title=gl, desc=desc, src=src, neg_risk=True, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=now_s + 86400.0)
            return _dc_replace(m, event_title=ev_t or q)

        for wx9_q, wx9_gl, wx9_ev, wx9_lbl in (
            ("Will the highest temperature at KLGA be no higher than 72°F on May 20, 2026?", "", "", "no_higher"),
            ("Will the highest temperature at KLGA be no more than 72°F on May 20, 2026?", "", "", "no_more"),
            ("Will the lowest temperature at KLGA be no less than 74°F on May 20, 2026?", "", "", "no_less"),
            ("Will the lowest temperature at KLGA be no lower than 74°F on May 20, 2026?", "", "", "no_lower"),
            ("Will the highest temperature at KLGA be outside 70-72°F on May 20, 2026?", "70-72°F", "", "outside"),
            ("Will the highest temperature at KLGA be between 70°F and 72°F or higher on May 20, 2026?", "", "", "between_or_higher"),
            ("Will the highest temperature at KLGA be 72°F during May 20-25, 2026?", "", "KLGA Weather on May 20, 2026", "during_range"),
            ("Will the highest temperature at KLGA be 72°F between May 20 and May 25, 2026?", "", "KLGA Weather on May 20, 2026", "between_dates"),
            ("Will the highest temperature at KLGA be 72°F from May 20 to May 25, 2026?", "", "KLGA Weather on May 20, 2026", "from_to"),
            ("Will the highest temperature at KLGA be 72°F as of May 20, 2026?", "", "KLGA Weather on May 20, 2026", "as_of"),
            ("Will the highest temperature at KLGA be 72°F this week?", "", "KLGA Weather on May 20, 2026", "this_week"),
            ("Will the lowest temperature at KLGA be below 74°F and rain on May 20, 2026?", "", "", "and_rain"),
            ("Will the lowest temperature at KLGA be below 74°F without rain on May 20, 2026?", "", "", "without_rain"),
            ("Will the highest temperature at KLGA be 60-61°F while wind exceeds 20 mph on May 20, 2026?", "60-61°F", "", "while_wind"),
        ):
            self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx9(f"wx9_{wx9_lbl}", wx9_q, gl=wx9_gl, ev_t=wx9_ev)), wx9_lbl)

        bks_wx9 = {t: _mk_book(t, "wx9", [(0.40, 60.0)], now_ts=now_s) for t in ("yw9_1", "nw9_1", "yw9_2", "nw9_2")}
        m_wx9_unspec = _mk_wx9("wx9_unspec", "Will the lowest temperature at KLGA be 62-63°F on May 20, 2026?", gl="62-63°F", src="", desc="Daily temperature observation at LaGuardia Airport (KLGA) in whole degrees.", nr_gid="nr_wx9a", yt="yw9_1", nt="nw9_1")
        m_wx9_wu_hi = _mk_wx9("wx9_wu_hi", "Will the highest temperature at KLGA be 60-61°F on May 20, 2026?", gl="60-61°F", nr_gid="nr_wx9b", yt="yw9_2", nt="nw9_2")
        opps_unspec, rej_unspec = dls.detect_family_h_weather_measurable([m_wx9_unspec, m_wx9_wu_hi], bks_wx9)
        self.assertEqual([o for o in opps_unspec if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [])
        self.assertGreaterEqual(rej_unspec.get("WEATHER_AUTHORITY_UNSPECIFIED", 0), 1)

        m_wx9_wu_lo = _mk_wx9("wx9_wu_lo", "Will the lowest temperature at KLGA be 62-63°F on May 20, 2026?", gl="62-63°F", nr_gid="nr_wx9a", yt="yw9_1", nt="nw9_1")
        opps_wu_ok, _ = dls.detect_family_h_weather_measurable([m_wx9_wu_lo, m_wx9_wu_hi], bks_wx9)
        self.assertTrue(any(o.proof.opportunity_class == "CLASS_B" for o in opps_wu_ok))

    def test_30_iter10_strict_canon_and_atomic_synth_safety(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt
        from types import SimpleNamespace as _SN

        ny = macro.NY_TZ
        now_s = time.time()
        desc_fr = "Official Reuters settlement criteria."
        src_fr = "https://www.reuters.com"
        ver_fr = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))

        # 1. V7_FRECHET_POLYTOPE_ARB: Challenger 1 Ch 4, Reviewer 1 §1.4, Reviewer 2 §1.5 #1 + positive controls
        neg_fr10 = [
            ("usd_vs_raw", "Will Bitcoin close above $100,000 AND Fed cut 25bps?", "Will Bitcoin close above 100000?"),
            ("via_recount", "Will Candidate A win AND Candidate B win via recount?", "Will Candidate A win?"),
            ("by_5pct_nov5", "Will CPI fall AND yields drop by 5% on Nov 5?", "Will CPI fall?"),
            ("by_5pct", "Will CPI fall AND yields drop by 5%?", "Will CPI fall?"),
            ("anaphora_they", "Will Team A win AND they cover the spread?", "Will Team A win?"),
            ("anaphora_she", "Will Candidate A win AND she sweep the debate?", "Will Candidate A win?"),
            ("anaphora_his", "Will Candidate A win AND his party take the House?", "Will Candidate A win?"),
            ("anaphora_them", "Will Team A advance AND Team B beat them?", "Will Team A advance?"),
            ("before_5pm", "Will NVDA rise AND SPY rally before 5pm?", "Will NVDA rise?"),
            ("after_5pm", "Will NVDA rise AND SPY rally after 5pm?", "Will NVDA rise?"),
            ("before_530pm", "Will NVDA rise AND SPY rally before 5:30 p.m.?", "Will NVDA rise?"),
            ("by_10plus_pts", "Will Team A win AND Team B win by 10+ points?", "Will Team A win?"),
            ("over_2_legs", "Will Team A win AND Team B win over 2 legs?", "Will Team A win?"),
            ("within_2_hrs", "Will BTC bounce AND ETH pump within 2 hours?", "Will BTC bounce?"),
            ("against", "Will Team A win AND Team B win against Team C?", "Will Team A win?"),
            ("versus", "Will Team A win AND Team B win versus Team C?", "Will Team A win?"),
            ("vs", "Will Team A win AND Team B win vs Team C?", "Will Team A win?"),
            ("vs_dot", "Will Team A win AND Team B win vs. Team C?", "Will Team A win?"),
            ("over", "Will Team A win AND Team B win over Team C?", "Will Team A win?"),
            ("between_dates", "Will CPI fall AND GDP grow between Jan 1, 2026 and Mar 31, 2026?", "Will CPI fall?"),
            ("across", "Will CPI fall AND yields drop across G7?", "Will CPI fall?"),
            ("among", "Will Candidate A win AND Candidate B lead among independents?", "Will Candidate A win?"),
            ("around", "Will BTC rally AND ETH break out around midnight?", "Will BTC rally?"),
            ("beyond", "Will BTC rally AND ETH hold beyond Q2?", "Will BTC rally?"),
            ("past", "Will BTC rally AND ETH hold past Friday?", "Will BTC rally?"),
        ]
        for label, q_ab, q_m in neg_fr10:
            m1 = _mk_canon(mid=f"fr10_{label}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf10_{label}_ab", nt=f"nf10_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fr10_{label}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf10_{label}_m", nt=f"nf10_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bk = {
                f"yf10_{label}_ab": _mk_book(f"yf10_{label}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf10_{label}_ab": _mk_book(f"nf10_{label}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf10_{label}_m": _mk_book(f"yf10_{label}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf10_{label}_m": _mk_book(f"nf10_{label}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s), [], label)

        pos_fr10 = [
            ("pos_usd_comma", "Will Bitcoin close above $100,000 AND Fed cut 25bps?", "Will Bitcoin close above $100000?"),
            ("pos_below_5pct", "Will US GDP grow +2.5% in Q4 AND 10-year yields stay below 5%?", "Will US GDP grow +2.5% in Q4?"),
            ("pos_same_by_5pct", "Will yields drop by 5% AND CPI fall?", "Will yields drop by 5%?"),
            ("pos_same_against", "Will Team A win against Team C AND Team B advance?", "Will Team A win against Team C?"),
        ]
        for label, q_ab, q_m in pos_fr10:
            m1 = _mk_canon(mid=f"fr10p_{label}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf10p_{label}_ab", nt=f"nf10p_{label}_ab", fee_bps=400.0, end_ts=now_s + 86400.0)
            m2 = _mk_canon(mid=f"fr10p_{label}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf10p_{label}_m", nt=f"nf10p_{label}_m", fee_bps=400.0, end_ts=now_s + 86400.0)
            bk = {
                f"yf10p_{label}_ab": _mk_book(f"yf10p_{label}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf10p_{label}_ab": _mk_book(f"nf10p_{label}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf10p_{label}_m": _mk_book(f"yf10p_{label}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf10p_{label}_m": _mk_book(f"nf10p_{label}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(len(r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s)), 1, label)

        # 2. SYNTH_SPLIT_ROUTER: Challenger 1 Ch 3 (H4.1 partial synth, H4.2 post-fill overcap unwind, H4.3 partial direct unwind)
        calls_h41 = []
        ex_h41 = _SN(
            execute_v8_binary_synth_acquisition=lambda **kw: calls_h41.append(("synth", kw["shares"])) or {"executed_synth": True, "shares": 5.0, "effective_unit_cost": 0.90, "notional_usd": 4.50, "sell_order_id": "S_41"},
            execute_snipe_order=lambda **kw: calls_h41.append(("snipe", kw["token_id"])) or _SN(success=True, size=10.0, price=0.05),
            execute_unwind_order=lambda tok, **kw: calls_h41.append(("unwind", tok, kw["size"])) or {"success": True, "matched_size": kw["size"]},
        )
        plan_h41 = {
            "_synth_route_plan": {
                "box_id": "BOX_H41",
                "plan": _SN(routed_box_unit_cost=0.95),
                "q_int": 10,
                "live_walk_cap": 0.99,
                "direct_fallback_ok": False,
                "uma_status": "active",
                "uma_statuses": ("active",),
                "legs": (
                    {"idx": 1, "side": "NO", "tok": "ta", "opp": "oa", "mkt": "m1", "cid": "c1", "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "NO", "route": _SN(recommended_route="DIRECT_ASK", effective_unit_cost=0.05, target_worst_ask_px=0.05)},
                    {"idx": 2, "side": "YES", "tok": "tb", "opp": "ob", "mkt": "m2", "cid": "c2", "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "YES", "route": _SN(recommended_route="SYNTH_SPLIT_SELL", effective_unit_cost=0.90)},
                ),
            }
        }
        res_h41 = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_h41), plan_h41)
        self.assertFalse(res_h41["success"])
        self.assertEqual(res_h41["stage"], "SYNTH_PARTIAL_FILL_ABORT")
        self.assertTrue(res_h41["legged_out"])
        self.assertEqual(res_h41["residual_unhedged_leg"]["residual_shares"], 0.0)
        self.assertEqual(calls_h41, [("synth", 10.0), ("unwind", "tb", 5.0)])

        calls_h42 = []
        ex_h42 = _SN(
            execute_v8_binary_synth_acquisition=lambda **kw: calls_h42.append(("synth", kw["market_id"])) or {"executed_synth": True, "shares": 10.0, "effective_unit_cost": 0.92, "notional_usd": 9.20, "sell_order_id": "S_42"},
            execute_snipe_order=lambda **kw: calls_h42.append(("snipe", kw["token_id"])) or _SN(success=True, size=10.0, price=0.09, order_id="D_42"),
            execute_unwind_order=lambda tok, **kw: calls_h42.append(("unwind", tok, kw["size"])) or {"success": True, "matched_size": kw["size"]},
        )
        res_h42 = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_h42), plan_h41)
        self.assertFalse(res_h42["success"])
        self.assertEqual(res_h42["stage"], "SYNTH_DIRECT_LEG_OVERCAP")
        self.assertTrue(res_h42["legged_out"])
        self.assertEqual(res_h42["residual_unhedged_leg"]["residual_shares"], 0.0)
        self.assertEqual(len(res_h42["residual_unhedged_legs"]), 2)
        self.assertEqual(calls_h42, [("synth", "m2"), ("snipe", "ta"), ("unwind", "tb", 10.0), ("unwind", "ta", 10.0)])

        calls_h43 = []
        def _uw_h43(tok, **kw):
            calls_h43.append(("unwind", tok, kw["size"]))
            if tok == "ta" and abs(kw["size"] - 6.0) < 1e-6:
                return {"success": False, "partial": True, "matched_size": 4.0}
            return {"success": True, "matched_size": kw["size"]}

        ex_h43 = _SN(
            execute_v8_binary_synth_acquisition=lambda **kw: calls_h43.append(("synth", kw["market_id"])) or {"executed_synth": True, "shares": 10.0, "effective_unit_cost": 0.92, "notional_usd": 9.20, "sell_order_id": "S_43"},
            execute_snipe_order=lambda **kw: calls_h43.append(("snipe", kw["token_id"])) or _SN(success=False, size=6.0, price=0.05, error="PARTIAL_KILL", order_id="D_43"),
            execute_unwind_order=_uw_h43,
        )
        res_h43 = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_h43), plan_h41)
        self.assertFalse(res_h43["success"])
        self.assertEqual(res_h43["stage"], "SYNTH_DIRECT_LEG_ABORT:PARTIAL_KILL")
        self.assertEqual(res_h43["residual_unhedged_leg"]["residual_shares"], 0.0)
        self.assertEqual(calls_h43, [("synth", "m2"), ("snipe", "ta"), ("unwind", "tb", 10.0), ("unwind", "ta", 6.0), ("unwind", "ta", 2.0)])

        # 3. B3_BARRIER_MONO_BOX: Challenger 1 Ch 1 & Reviewer 2 §1.5 #2 traps + positive control
        for b3_q, b3_gl in (
            ("Will NVDA be above $140 on Nov 30?", ""),
            ("Will NVDA finish above $140 on Nov 30?", ""),
            ("Will NVDA end above $140 on Nov 30?", ""),
            ("Will NVDA settles above $140?", ""),
            ("Will NVDA final price be above $140?", ""),
            ("Will NVDA be $140 at 4:00 pm ET?", ""),
        ):
            self.assertIsNone(bo.parse_barrier_direction(b3_q, b3_gl), b3_q)

        ev_b10 = {
            "id": "ev_b10", "slug": "nvda-hit-nov", "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "b10_be_above", "question": "Will NVDA be above $140 on Nov 30?", "description": "Resolves Yes if NVDA trades above $140 on Nov 30.", "clobTokenIds": ["y10_1", "n10_1"]},
                {"id": "b10_finish", "question": "Will NVDA finish above $140 on Nov 30?", "description": "Resolves Yes if NVDA finishes above $140.", "clobTokenIds": ["y10_2", "n10_2"]},
                {"id": "b10_closes_dollar", "question": "Will NVDA hit $134?", "description": "Resolves Yes if NVDA closes $134 or higher.", "clobTokenIds": ["y10_3", "n10_3"]},
                {"id": "b10_4pm_close", "question": "Will NVDA hit $132?", "description": "Resolves Yes if NVDA's 4pm close is $132 or higher.", "clobTokenIds": ["y10_4", "n10_4"]},
                {"id": "b10_final_px", "question": "Will NVDA hit $145?", "description": "Resolves Yes if final price is >= $145.", "clobTokenIds": ["y10_5", "n10_5"]},
                {"id": "b10_by_nov15", "question": "Will NVDA hit $130 by Nov 15?", "description": "Resolves Yes if any 1m candle high reaches $130 by Nov 15.", "clobTokenIds": ["y10_6", "n10_6"]},
                {"id": "b10_after_nov15", "question": "Will NVDA hit $135 after Nov 15?", "description": "Resolves Yes if any 1m candle high reaches $135 after Nov 15.", "clobTokenIds": ["y10_7", "n10_7"]},
                {"id": "b10_ok_150", "question": "Will NVDA hit $150?", "description": "Resolves Yes if any 1m candle high reaches $150.", "clobTokenIds": ["y10_8", "n10_8"]},
                {"id": "b10_ok_160", "question": "Will NVDA hit $160?", "description": "Resolves Yes if any 1m candle high reaches $160.", "clobTokenIds": ["y10_9", "n10_9"]},
            ],
        }
        rungs_b10 = bo.parse_hit_event(ev_b10, "NVDA", "MONTHLY", "nvda-hit-nov")
        self.assertEqual([r.market_id for r in rungs_b10], ["b10_ok_150", "b10_ok_160"])

        # 4. parse_strike_contract / V7_MBKT / Family F: Challenger 1 Ch 2 traps + positive controls
        desc_bin = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        for q_s10, gl_s10, desc_s10, exp_ui in (
            ("Will BTC be between $80k and $85k?", "$80k - $85k", desc_bin + " Between $80k (inclusive) and $85k (exclusive).", False),
            ("Will BTC be between $80,000 and $85,000?", "", desc_bin + " Range [80,000, 85,000).", False),
            ("Will BTC be between $80,000 and $85,000?", "", desc_bin + " $80,000 <= price < $85,000.", False),
            ("Will BTC be between $80k and $85k?", "", desc_bin + " Inclusive of 80k, less than 85k (inclusive).", False),
            ("Will BTC be between $80k and $85k?", "", desc_bin + " Lower bound is inclusive; upper bound is not inclusive.", False),
        ):
            cs10 = dls.parse_strike_contract(_mk_canon(mid="s10_r", q=q_s10, group_title=gl_s10, desc=desc_s10, yt="ys10", nt="ns10", end_ts=now_s + 86400.0))
            self.assertIsNotNone(cs10, desc_s10)
            self.assertEqual(cs10.upper_inclusive, exp_ui, desc_s10)

        for bad_q10, bad_gl10 in (
            ("Will BTC close above $80,000 without hitting $90,000?", ""),
            ("Will BTC close without dropping below $80,000?", ""),
            ("Will BTC close above $80,000?", "not above $80k"),
            ("Will BTC fail to hit $80,000?", ""),
            ("Will BTC close above $80,000 or $90,000?", ""),
            ("Will BTC close above $80,000 if not $90,000?", ""),
        ):
            self.assertIsNone(
                dls.parse_strike_contract(_mk_canon(mid="s10_bad", q=bad_q10, group_title=bad_gl10, desc=desc_bin, yt="ys10b", nt="ns10b", end_ts=now_s + 86400.0)),
                (bad_q10, bad_gl10),
            )

        # 5. GAS_CROSS_HORIZON_AND_LADDER_R0: Challenger 2 §1.2 traps + positive controls (0 scrape calls)
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g10 = {t: _mk_book(t, "g10", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg10_a", "ng10_a", "yg10_b", "ng10_b")}
        m_g10_hi = _dc_replace(_mk_canon(mid="g10_hi", event_id="ev_g10", q="Will US regular gas hit $3.90 in May 2026?", desc="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg10_a", nt="ng10_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")
        m_g10_lo = _dc_replace(_mk_canon(mid="g10_lo", event_id="ev_g10", q="Will US regular gas hit $3.80 in May 2026?", desc="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg10_b", nt="ng10_b", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")
        m_ng_hh = _dc_replace(_mk_canon(mid="g10_hh", event_id="ev_ng10", q="Will natural gas hit $3.50 in May 2026?", desc="CME Henry Hub natural gas futures settlement in ET.", src="https://www.cmegroup.com/", yt="yg10_b", nt="ng10_b", fee_bps=0.0, start_ts=may_1_st, end_ts=may_31_end), event_title="Natural gas May 2026")
        m_dsl_lo = _dc_replace(_mk_canon(mid="g10_dsl_lo", event_id="ev_d10", q="Will US diesel hit $3.80 in May 2026?", desc="EIA US retail diesel average in ET.", src="https://www.eia.gov/", yt="yg10_b", nt="ng10_b", fee_bps=0.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US diesel May 2026")

        scrape_calls_g10 = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls_g10.append(1)):
            for lbl_g10, ma_g10, mb_g10 in (
                ("ADV_NG_TTF_IN_DESC_VS_HH", _dc_replace(m_ng_hh, market_id="g10_ttf", question="Will natural gas hit $4.00 in May 2026?", description="Resolves via CME TTF settlement in ET."), m_ng_hh),
                ("ADV_NG_NBP_IN_DESC_VS_HH", _dc_replace(m_ng_hh, market_id="g10_nbp", question="Will natural gas hit $4.00 in May 2026?", description="Resolves via ICE NBP settlement in ET."), m_ng_hh),
                ("ADV_DIESEL_REG_GAS_IN_DESC", _dc_replace(m_dsl_lo, market_id="g10_drg", question="Will US diesel hit $4.50 in May 2026?", description="Resolves via EIA regular gasoline average in ET."), m_dsl_lo),
                ("ADV_DIESEL_NOT_DIESEL_DESC", _dc_replace(m_dsl_lo, market_id="g10_dnd", question="Will US diesel hit $4.50 in May 2026?", description="Resolves via EIA heating oil (not diesel) in ET."), m_dsl_lo),
                ("ADV_GL_BARE_STRIKE_MISMATCH", m_g10_hi, _dc_replace(m_g10_lo, group_item_title="$4.50")),
                ("ADV_DROP_OR_HIGHER_VS_HIT340", _dc_replace(m_g10_hi, question="Will US regular gas drop to $3.50 or higher in May 2026?"), _dc_replace(m_g10_lo, question="Will US regular gas hit $3.40 in May 2026?")),
                ("ADV_BETWEEN_OR_HIGHER", _dc_replace(m_g10_hi, question="Will US regular gas be between $3.80 and $4.00 or higher in May 2026?"), m_g10_lo),
                ("ADV_EV_UNSPACED_AMP", _dc_replace(m_g10_hi, event_title="US Gas&Oil May 2026"), m_g10_lo),
                ("ADV_EV_TRAP_COND", _dc_replace(m_g10_hi, event_title="US gas prices conditional on OPEC May 2026"), m_g10_lo),
                ("ADV_EV_TRAP_MINUS", _dc_replace(m_g10_hi, event_title="US gas prices minus taxes May 2026"), m_g10_lo),
                ("ADV_EV_TRAP_POST_TAX", _dc_replace(m_g10_hi, event_title="US gas prices post-tax May 2026"), m_g10_lo),
                ("ADV_EV_TRAP_EX_REF", _dc_replace(m_g10_hi, event_title="US gas prices ex-refinery May 2026"), m_g10_lo),
                ("ADV_EV_TRAP_BARE", _dc_replace(m_g10_hi, event_title="US gas prices surprise in May 2026"), m_g10_lo),
                ("ADV_REACH_VS_GT_GL", _dc_replace(m_g10_hi, question="Will US regular gas reach $4.00 in May 2026?", group_item_title=">$4.00"), m_g10_lo),
                ("ADV_EU_DIESEL_VS_STOCKS", _dc_replace(m_dsl_lo, market_id="g10_eud1", question="Will EU diesel hit $4.50 in May 2026?", event_title="EU diesel May 2026", description="Eurostat ARA diesel price in CET.", resolution_source="https://ec.europa.eu/eurostat"), _dc_replace(m_dsl_lo, market_id="g10_eud2", question="Will EU diesel stocks hit $3.80 in May 2026?", event_title="EU diesel stocks May 2026", description="Insights Global ARA diesel stocks in CET.", resolution_source="https://insights-global.com")),
            ):
                self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([ma_g10, mb_g10], bks_g10, verifier=ver_may, now_ts=now_may), [], lbl_g10)

            # Value-matched description GT->GTE check: adjacent bracket "$4.00 or higher" must NOT promote GT 3.80 -> GTE
            m_adj_gt = _dc_replace(m_g10_lo, question="Will US regular gas be above $3.80 in May 2026?", description="AAA national regular gasoline average; brackets: $3.70, $4.00 or higher in ET.")
            p_adj = macro._parse_gas_energy_contract(m_adj_gt, extract_auth_fn=dls.extract_resolution_authority_signature, extract_tz_fn=dls.extract_timezone_signature, extract_exc_fn=dls.extract_exception_clause_signature)
            self.assertIsNotNone(p_adj)
            self.assertEqual(p_adj.comp, "GT")
            m_adj_gte = _dc_replace(m_g10_hi, question="Will US regular gas be $3.80 or higher in May 2026?")
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_adj_gte, m_adj_gt], bks_g10, verifier=ver_may, now_ts=now_may), [], "ADV_DESC_GT_TO_GTE_ADJ")

            # Positive Gas controls (including EU Diesel CET Windows resolve_tz fallback)
            m_dsl_exempt = _dc_replace(m_dsl_lo, market_id="g10_dsl_hi", question="Will US diesel hit $4.50 in May 2026?", description="EIA US retail diesel (not regular gasoline or biodiesel) in ET.")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_dsl_exempt, m_dsl_lo], bks_g10, verifier=ver_may, now_ts=now_may)), 1, "POS_DIESEL_NOT_REG_GAS_EXEMPT")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([_dc_replace(m_g10_hi, group_item_title="$3.90"), m_g10_lo], bks_g10, verifier=ver_may, now_ts=now_may)), 1, "POS_GL_BARE_MATCH")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([_dc_replace(m_g10_hi, event_title="What will US gas hit in May 2026?"), m_g10_lo], bks_g10, verifier=ver_may, now_ts=now_may)), 1, "POS_BE_OR_HIGHER_WHAT_EV")
            m_eu_hi = _dc_replace(m_dsl_lo, market_id="g10_euh", question="Will EU diesel hit $4.50 in May 2026?", event_title="EU diesel May 2026", description="Eurostat ARA diesel price in CET.", resolution_source="https://ec.europa.eu/eurostat")
            m_eu_lo = _dc_replace(m_dsl_lo, market_id="g10_eul", question="Will EU diesel hit $3.80 in May 2026?", event_title="EU diesel May 2026", description="Eurostat ARA diesel price in CET.", resolution_source="https://ec.europa.eu/eurostat")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_eu_hi, m_eu_lo], bks_g10, verifier=ver_may, now_ts=now_may)), 1, "POS_EU_DIESEL_TOUCH")
        self.assertEqual(scrape_calls_g10, [])

        # 6. WX_HIGH_LOW_NEGRISK_CORRIDOR_R0 / FAMILY_H: Challenger 2 §1.3 traps + KLGA positive control
        def _mk_wx10(mid: str, q: str, *, gl: str = "", ev_t: str = "", desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees.", nr_gid: str = "nr_wx10", yt: str = "yw10_1", nt: str = "nw10_1") -> dls.CanonicalBinaryMarket:
            m = _mk_canon(mid=mid, event_id="ev_wx10", q=q, group_title=gl, desc=desc, src="https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", neg_risk=True, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp())
            return _dc_replace(m, event_title=ev_t or q)

        bks_wx10 = {t: _mk_book(t, "wx10", [(0.35, 60.0)], now_ts=now_s) for t in ("yw10_1", "nw10_1", "yw10_2", "nw10_2", "yw10_3", "nw10_3")}
        # (exclusive) range in H.2c (with realistic prices so only 3-leg tail cover would price < 1.00)
        bks_wx10_excl = {
            "yw10_1": _mk_book("yw10_1", "wx10_excl", [(0.15, 60.0)], now_ts=now_s),
            "nw10_1": _mk_book("nw10_1", "wx10_excl", [(0.86, 60.0)], now_ts=now_s),
            "yw10_2": _mk_book("yw10_2", "wx10_ge73", [(0.20, 60.0)], now_ts=now_s),
            "nw10_2": _mk_book("nw10_2", "wx10_ge73", [(0.82, 60.0)], now_ts=now_s),
            "yw10_3": _mk_book("yw10_3", "wx10_ge70", [(0.48, 60.0)], now_ts=now_s),
            "nw10_3": _mk_book("nw10_3", "wx10_ge70", [(0.55, 60.0)], now_ts=now_s),
        }
        m_wx_excl = _mk_wx10("wx10_excl", "Will the highest temperature at KLGA be 70-72°F on May 20, 2026?", gl="70-72°F", desc="Resolves per Weather Underground daily summary for KLGA; range 70-72°F (exclusive).", yt="yw10_1", nt="nw10_1")
        m_wx_ge73 = _mk_wx10("wx10_ge73", "Will the highest temperature at KLGA be 73°F or higher on May 20, 2026?", gl="73°F or higher", yt="yw10_2", nt="nw10_2")
        m_wx_ge70 = _mk_wx10("wx10_ge70", "Will the highest temperature at KLGA be 70°F or higher on May 20, 2026?", gl="70°F or higher", yt="yw10_3", nt="nw10_3")
        self.assertIsNone(dls.parse_weather_measurable_contract(m_wx_excl))
        opps_excl, _ = dls.detect_family_h_weather_measurable([m_wx_excl, m_wx_ge73, m_wx_ge70], bks_wx10_excl)
        self.assertEqual([o for o in opps_excl if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "ADV_WX_EXCLUSIVE_H2C_PROFIT")

        # desc "75°F or higher" must NOT promote GT 72°F -> GTE in H.3c
        m_wx_hi_gt72 = _mk_wx10("wx10_gt72", "Will the highest temperature at KLGA be higher than 72°F on May 20, 2026?", desc="Resolves per Weather Underground daily summary for KLGA. Event brackets: 70-71°F, 72-73°F, 75°F or higher.", yt="yw10_1", nt="nw10_1")
        m_wx_lo_72 = _mk_wx10("wx10_lo72", "Will the lowest temperature at KLGA be 72-73°F on May 20, 2026?", gl="72-73°F", yt="yw10_2", nt="nw10_2")
        opps_gt, _ = dls.detect_family_h_weather_measurable([m_wx_hi_gt72, m_wx_lo_72], bks_wx10)
        self.assertEqual([o for o in opps_gt if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "ADV_WX_DESC_GT_TO_GTE_H3C_SAME_ATOMIC")

        # gl vs q conflict, qualifiers, ev by date, May 20 to May 25, conflicting dates
        for wx10_q, wx10_gl, wx10_ev, wx10_lbl in (
            ("Will the highest temperature at KLGA be 74-75°F on May 20, 2026?", "60-61°F", "", "gl_vs_q"),
            ("Will the lowest temperature at KLGA be 74°F or lower apart from rain on May 20, 2026?", "", "", "apart_from"),
            ("Will the lowest temperature at KLGA be 74°F or lower aside from rain on May 20, 2026?", "", "", "aside_from"),
            ("Will the lowest temperature at KLGA be 74°F or lower conditional on clear skies on May 20, 2026?", "", "", "conditional_on"),
            ("Will the lowest temperature at KLGA be 74°F or lower regardless of wind on May 20, 2026?", "", "", "regardless"),
            ("Will the lowest temperature at KLGA be 74°F or lower in case of storm on May 20, 2026?", "", "", "in_case"),
            ("Will the highest temperature at KLGA be 60-61°F?", "60-61°F", "KLGA highest temperature by May 20, 2026", "ev_by_date"),
            ("Will the highest temperature at KLGA be 60-61°F from May 20 to May 25, 2026?", "60-61°F", "", "may20_to_may25"),
            ("Will the highest temperature at KLGA be 60-61°F on May 20, 2026?", "60-61°F", "KLGA Weather on May 21, 2026", "conflict_dates"),
        ):
            self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx10(f"wx10_{wx10_lbl}", wx10_q, gl=wx10_gl, ev_t=wx10_ev)), wx10_lbl)

        # Positive KLGA H.3b NegRisk corridor with bare gl="72°F" + q="...72°F or lower" (and GTE probe check)
        m_wx10_gte = _mk_wx10("wx10_gte", "Will the highest temperature at KLGA be 72°F or higher on May 20, 2026?", gl="72°F", ev_t="KLGA Weather on May 20, 2026", nr_gid="nr_wx10_hi", yt="yw10_1", nt="nw10_1")
        p_wx10_gte = dls.parse_weather_measurable_contract(m_wx10_gte)
        self.assertIsNotNone(p_wx10_gte)
        self.assertEqual((p_wx10_gte.comparator, p_wx10_gte.low_val, p_wx10_gte.high_val), ("GTE", 72.0, None))
        m_wx10_pos_hi = _mk_wx10("wx10_p_hi", "Will the highest temperature at KLGA be 72°F or lower on May 20, 2026?", gl="72°F", ev_t="KLGA Weather on May 20, 2026", nr_gid="nr_wx10_hi", yt="yw10_1", nt="nw10_1")
        m_wx10_pos_lo = _mk_wx10("wx10_p_lo", "Will the lowest temperature at KLGA be 74-75°F on May 20, 2026?", gl="74-75°F", ev_t="KLGA Weather on May 20, 2026", nr_gid="nr_wx10_lo", yt="yw10_2", nt="nw10_2")
        opps_wx10_pos, _ = dls.detect_family_h_weather_measurable([m_wx10_pos_hi, m_wx10_pos_lo], bks_wx10)
        self.assertTrue(any(o.proof.opportunity_class == "CLASS_B" for o in opps_wx10_pos), "POS_KLGA_H3B_BARE_GL")

    def test_31_iter11_strict_canon_b3_strike_frechet_gas_wx(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt

        ny = macro.NY_TZ
        now_s = time.time()

        # 1. B3_BARRIER_MONO_BOX (Challenger 1 Ch 1 + Reviewer 2 §1.5 #1)
        for bad_q31 in (
            "Will NVDA hit $140 at 16:00 ET?",
            "Will NVDA hit $140 by 16:00 ET?",
            "Will NVDA hit $140 at 4:00 p.m.?",
        ):
            self.assertIsNone(bo.parse_barrier_direction(bad_q31), bad_q31)

        ev_b11 = {
            "id": "ev_b11", "slug": "nvda-hit-nov11", "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "b11_by_nov15_wd", "question": "Will NVDA hit $130 by Nov 15?", "description": "Resolves Yes if any 1m candle high reaches $130.", "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z", "clobTokenIds": ["yb11_1", "nb11_1"]},
                {"id": "b11_after_nov15_wd", "question": "Will NVDA hit $131 after Nov 15?", "description": "Resolves Yes if any 1m candle high reaches $131.", "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z", "clobTokenIds": ["yb11_2", "nb11_2"]},
                {"id": "b11_by_nov1", "question": "Will NVDA hit $132 by Nov 1?", "description": "Resolves Yes if any 1m candle high reaches $132.", "clobTokenIds": ["yb11_3", "nb11_3"]},
                {"id": "b11_after_nov1", "question": "Will NVDA hit $133 after Nov 1?", "description": "Resolves Yes if any 1m candle high reaches $133.", "clobTokenIds": ["yb11_4", "nb11_4"]},
                {"id": "b11_after_nov30", "question": "Will NVDA hit $134 after Nov 30?", "description": "Resolves Yes if any 1m candle high reaches $134.", "clobTokenIds": ["yb11_5", "nb11_5"]},
                {"id": "b11_before_nov30", "question": "Will NVDA hit $135 before Nov 30?", "description": "Resolves Yes if any 1m candle high reaches $135.", "clobTokenIds": ["yb11_6", "nb11_6"]},
                {"id": "b11_on_nov30", "question": "Will NVDA hit $136 on Nov 30?", "description": "Resolves Yes if any 1m candle high reaches $136.", "clobTokenIds": ["yb11_7", "nb11_7"]},
                {"id": "b11_from_nov15", "question": "Will NVDA hit $137 from Nov 15?", "description": "Resolves Yes if any 1m candle high reaches $137.", "clobTokenIds": ["yb11_8", "nb11_8"]},
                {"id": "b11_by_friday", "question": "Will NVDA hit $138 by Friday?", "description": "Resolves Yes if any 1m candle high reaches $138.", "clobTokenIds": ["yb11_9", "nb11_9"]},
                {"id": "b11_this_week", "question": "Will NVDA hit $139 this week?", "description": "Resolves Yes if any 1m candle high reaches $139.", "clobTokenIds": ["yb11_10", "nb11_10"]},
                {"id": "b11_cls_on", "question": "Will NVDA hit $140?", "description": "Resolves Yes if NVDA closes on Nov 30 >= $140.", "clobTokenIds": ["yb11_11", "nb11_11"]},
                {"id": "b11_fin_mo", "question": "Will NVDA hit $142?", "description": "Resolves Yes if NVDA finishes the month > $142.", "clobTokenIds": ["yb11_12", "nb11_12"]},
                {"id": "b11_set_on", "question": "Will NVDA hit $143?", "description": "Resolves Yes if NVDA settles on Nov 30 above $143.", "clobTokenIds": ["yb11_13", "nb11_13"]},
                {"id": "b11_1600", "question": "Will NVDA hit $144 at 16:00 ET?", "description": "Resolves Yes if any 1m candle high reaches $144.", "clobTokenIds": ["yb11_14", "nb11_14"]},
                {"id": "b11_pos_oobe", "question": "Will NVDA hit $150 on or before Nov 30, 2026?", "description": "Resolves Yes if any 1m candle high reaches $150.", "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z", "clobTokenIds": ["yb11_15", "nb11_15"]},
                {"id": "b11_pos_160", "question": "Will NVDA hit $160 by Nov 30?", "description": "Resolves Yes if any 1m candle high reaches $160.", "clobTokenIds": ["yb11_16", "nb11_16"]},
            ],
        }
        rungs_b11 = bo.parse_hit_event(ev_b11, "NVDA", "MONTHLY", "nvda-hit-nov11")
        self.assertEqual([r.market_id for r in rungs_b11], ["b11_pos_oobe", "b11_pos_160"])
        rows_b11 = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.50 if r.strike == 150.0 else 0.25, "ask_no": 0.55 if r.strike == 150.0 else 0.40,
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
            }
            for r in rungs_b11
        ]
        boxes_b11 = bo.detect_barrier_monotonicity_boxes(rows_b11, fee_rate=0.0, max_box_cost_net=0.995)
        self.assertEqual(len(boxes_b11), 1)
        self.assertEqual((boxes_b11[0]["leg_yes_market_id"], boxes_b11[0]["leg_no_market_id"]), ("b11_pos_oobe", "b11_pos_160"))

        ev_b11_daily = {
            "id": "ev_b11d", "slug": "nvda-daily", "startDate": "2026-10-25T00:00:00Z", "endDate": "2026-10-25T23:59:59Z",
            "markets": [{"id": "d_on_oct25", "question": "Will NVDA hit $150 on October 25?", "description": "Resolves Yes if 1m candle high reaches $150.", "clobTokenIds": ["yd11", "nd11"]}],
        }
        self.assertEqual([r.market_id for r in bo.parse_hit_event(ev_b11_daily, "NVDA", "DAILY", "nvda-daily")], ["d_on_oct25"])

        # 2. parse_strike_contract / FAMILY_F (Challenger 1 Ch 2)
        desc_bin = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        for bad_q11, bad_desc11 in (
            ("Will BTC close no higher than $80,000?", desc_bin),
            ("Will BTC close no more than $80,000?", desc_bin),
            ("Will BTC close no lower than $80,000?", desc_bin),
            ("Will BTC close no less than $80,000?", desc_bin),
            ("Will BTC close above $80,000?", desc_bin + " Resolves Yes if BTC closes above $80,000 without hitting $90,000."),
            ("Will BTC be between $80,000 and $85,000?", desc_bin + " Excluding $80,000."),
            ("Will BTC be between $80,000 and $85,000?", desc_bin + " Excluding holidays."),
        ):
            self.assertIsNone(
                dls.parse_strike_contract(_mk_canon(mid="s11_bad", q=bad_q11, desc=bad_desc11, yt="ys11b", nt="ns11b", end_ts=now_s + 86400.0)),
                (bad_q11, bad_desc11),
            )

        m_f_no_hi = _mk_canon(mid="f11_nohi", event_id="ev_f11", q="Will BTC close no higher than $80,000?", desc=desc_bin, yt="yf11_1", nt="nf11_1", end_ts=now_s + 86400.0)
        m_f_gt75 = _mk_canon(mid="f11_gt75", event_id="ev_f11", q="Will BTC close above $75,000?", desc=desc_bin, yt="yf11_2", nt="nf11_2", end_ts=now_s + 86400.0)
        bks_f11 = {
            "yf11_1": _mk_book("yf11_1", "f11_nohi", [(0.40, 60.0)], now_ts=now_s),
            "nf11_1": _mk_book("nf11_1", "f11_nohi", [(0.40, 60.0)], now_ts=now_s),
            "yf11_2": _mk_book("yf11_2", "f11_gt75", [(0.40, 60.0)], now_ts=now_s),
            "nf11_2": _mk_book("nf11_2", "f11_gt75", [(0.40, 60.0)], now_ts=now_s),
        }
        opps_f11_nohi, _ = dls.detect_family_f_price_strike_ladders([m_f_no_hi, m_f_gt75], bks_f11, now_ts=now_s)
        self.assertEqual([o for o in opps_f11_nohi if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "FAM_F_NO_HIGHER_THAN")

        for excl_phrase in ("excluding $85,000.", "not including $85,000.", "$85,000 excluded."):
            m_r_excl = _mk_canon(mid="s11_re", event_id="ev_r11", q="Will BTC be between $80,000 and $85,000?", desc=f"{desc_bin} {excl_phrase}", neg_risk=True, nr_gid="nr_r11", yt="yf11_1", nt="nf11_1", end_ts=now_s + 86400.0)
            c_r_excl = dls.parse_strike_contract(m_r_excl)
            self.assertIsNotNone(c_r_excl, excl_phrase)
            self.assertEqual((c_r_excl.comparator, c_r_excl.lower_inclusive, c_r_excl.upper_inclusive), ("RANGE", True, False), excl_phrase)
            m_gt85 = _mk_canon(mid="s11_g85", event_id="ev_r11", q="Will BTC close above $85,000?", desc=desc_bin, neg_risk=True, nr_gid="nr_r11", yt="yf11_2", nt="nf11_2", end_ts=now_s + 86400.0)
            m_ge80 = _mk_canon(mid="s11_ge80", event_id="ev_r11", q="Will BTC close at or above $80,000?", desc=desc_bin, neg_risk=True, nr_gid="nr_r11", yt="yf11_3", nt="nf11_3", end_ts=now_s + 86400.0)
            bks_r11 = {
                "yf11_1": _mk_book("yf11_1", "s11_re", [(0.25, 60.0)], now_ts=now_s), "nf11_1": _mk_book("nf11_1", "s11_re", [(0.80, 60.0)], now_ts=now_s),
                "yf11_2": _mk_book("yf11_2", "s11_g85", [(0.25, 60.0)], now_ts=now_s), "nf11_2": _mk_book("nf11_2", "s11_g85", [(0.80, 60.0)], now_ts=now_s),
                "yf11_3": _mk_book("yf11_3", "s11_ge80", [(0.75, 60.0)], now_ts=now_s), "nf11_3": _mk_book("nf11_3", "s11_ge80", [(0.30, 60.0)], now_ts=now_s),
            }
            opps_r11, _ = dls.detect_family_f_price_strike_ladders([m_r_excl, m_gt85, m_ge80], bks_r11, now_ts=now_s)
            self.assertEqual([o for o in opps_r11 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], excl_phrase)

        # 3. V7_FRECHET_POLYTOPE_ARB (Challenger 1 Ch 3 + Reviewer 2 §1.5 #2)
        ver_fr = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr = "Official Reuters settlement criteria."
        src_fr = "https://www.reuters.com"
        for lbl_fr, q_ab, q_m, st_ab, st_m in (
            ("start_ts_none_ab", "Will Team A win AND Fed cut 25bps?", "Will Team A win?", None, now_s - 3600.0),
            ("start_ts_none_m", "Will Team A win AND Fed cut 25bps?", "Will Team A win?", now_s - 3600.0, None),
            ("as_of_b", "Will Team A win AND Fed cut 25bps as of announcement?", "Will Team A win?", now_s - 3600.0, now_s - 3600.0),
            ("as_of_a", "Will Team A win as of announcement AND Fed cut 25bps?", "Will Fed cut 25bps?", now_s - 3600.0, now_s - 3600.0),
            ("intraday_b", "Will NVDA close > $140 AND SPY dip intraday?", "Will NVDA close > $140?", now_s - 3600.0, now_s - 3600.0),
            ("intraday_a", "Will NVDA dip intraday AND SPY close > $500?", "Will NVDA dip intraday?", now_s - 3600.0, now_s - 3600.0),
            ("it_anaphora", "Will Bill pass AND it take effect?", "Will Bill pass?", now_s - 3600.0, now_s - 3600.0),
            ("this_anaphora", "Will Bill pass AND this take effect?", "Will Bill pass?", now_s - 3600.0, now_s - 3600.0),
            ("that_anaphora", "Will Bill pass AND that take effect?", "Will Bill pass?", now_s - 3600.0, now_s - 3600.0),
            ("these_anaphora", "Will Bills pass AND these take effect?", "Will Bills pass?", now_s - 3600.0, now_s - 3600.0),
            ("those_anaphora", "Will Bills pass AND those take effect?", "Will Bills pass?", now_s - 3600.0, now_s - 3600.0),
            ("such_anaphora", "Will Bill pass AND such law pass?", "Will Bill pass?", now_s - 3600.0, now_s - 3600.0),
        ):
            m1 = _dc_replace(_mk_canon(mid=f"fr11_{lbl_fr}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf11_{lbl_fr}_ab", nt=f"nf11_{lbl_fr}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=st_ab)
            m2 = _dc_replace(_mk_canon(mid=f"fr11_{lbl_fr}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf11_{lbl_fr}_m", nt=f"nf11_{lbl_fr}_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=st_m)
            bk = {
                f"yf11_{lbl_fr}_ab": _mk_book(f"yf11_{lbl_fr}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf11_{lbl_fr}_ab": _mk_book(f"nf11_{lbl_fr}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf11_{lbl_fr}_m": _mk_book(f"yf11_{lbl_fr}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf11_{lbl_fr}_m": _mk_book(f"nf11_{lbl_fr}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s), [], lbl_fr)

        # Triple-path start_ts=None trap + "this week" / both-None positive controls
        m3_ab = _dc_replace(_mk_canon(mid="fr11_tr_ab", q="Will Team A win AND Fed cut 25bps?", desc=desc_fr, src=src_fr, yt="ytr_ab", nt="ntr_ab", end_ts=now_s + 86400.0), start_ts=None)
        m3_a = _mk_canon(mid="fr11_tr_a", q="Will Team A win?", desc=desc_fr, src=src_fr, yt="ytr_a", nt="ntr_a", end_ts=now_s + 86400.0)
        m3_b = _mk_canon(mid="fr11_tr_b", q="Will Fed cut 25bps?", desc=desc_fr, src=src_fr, yt="ytr_b", nt="ntr_b", end_ts=now_s + 86400.0)
        bks_tr = {
            "ytr_ab": _mk_book("ytr_ab", "fr11_tr_ab", [(0.65, 60.0)], now_ts=now_s), "ntr_ab": _mk_book("ntr_ab", "fr11_tr_ab", [(0.36, 60.0)], now_ts=now_s),
            "ytr_a": _mk_book("ytr_a", "fr11_tr_a", [(0.50, 60.0)], now_ts=now_s), "ntr_a": _mk_book("ntr_a", "fr11_tr_a", [(0.52, 60.0)], now_ts=now_s),
            "ytr_b": _mk_book("ytr_b", "fr11_tr_b", [(0.50, 60.0)], now_ts=now_s), "ntr_b": _mk_book("ntr_b", "fr11_tr_b", [(0.52, 60.0)], now_ts=now_s),
        }
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m3_ab, m3_a, m3_b], bks_tr, ver_fr, now_ts=now_s), [], "triple_start_ts_none")
        for pos_lbl, pq_ab, pq_m, pst in (
            ("pos_this_wk", "Will Team A win this week AND Fed cut 25bps?", "Will Team A win this week?", now_s - 3600.0),
            ("pos_none_both", "Will Team A win AND Fed cut 25bps?", "Will Team A win?", None),
        ):
            mp1 = _dc_replace(_mk_canon(mid=f"fr11p_{pos_lbl}_ab", q=pq_ab, desc=desc_fr, src=src_fr, yt=f"yfp11_{pos_lbl}_ab", nt=f"nfp11_{pos_lbl}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=pst)
            mp2 = _dc_replace(_mk_canon(mid=f"fr11p_{pos_lbl}_m", q=pq_m, desc=desc_fr, src=src_fr, yt=f"yfp11_{pos_lbl}_m", nt=f"nfp11_{pos_lbl}_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=pst)
            bkp = {
                f"yfp11_{pos_lbl}_ab": _mk_book(f"yfp11_{pos_lbl}_ab", mp1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nfp11_{pos_lbl}_ab": _mk_book(f"nfp11_{pos_lbl}_ab", mp1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yfp11_{pos_lbl}_m": _mk_book(f"yfp11_{pos_lbl}_m", mp2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nfp11_{pos_lbl}_m": _mk_book(f"nfp11_{pos_lbl}_m", mp2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(len(r3.extract_frechet_conjunction_candidates([mp1, mp2], bkp, ver_fr, now_ts=now_s)), 1, pos_lbl)

        # 4. GAS_CROSS_HORIZON_AND_LADDER_R0 (Challenger 2 §1.2 GF1..GF2F + positive controls, 0 scrape calls)
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g11 = {t: _mk_book(t, "g11", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg11_a", "ng11_a", "yg11_b", "ng11_b")}
        m_g11_aaa_hi = _dc_replace(_mk_canon(mid="g11_aaa_hi", event_id="ev_g11", q="Will US regular gas hit $3.60 in May 2026?", desc="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg11_a", nt="ng11_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")
        m_g11_aaa_lo = _dc_replace(m_g11_aaa_hi, market_id="g11_aaa_lo", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg11_b", no_token_id="ng11_b")
        m_g11_ng_hh = _dc_replace(_mk_canon(mid="g11_ng_hh", event_id="ev_ng11", q="Will Henry Hub natural gas hit $3.60 in May 2026?", desc="CME Henry Hub natural gas futures settlement in ET.", src="https://www.cmegroup.com/", yt="yg11_b", nt="ng11_b", fee_bps=0.0, start_ts=may_1_st, end_ts=may_31_end), event_title="Natural gas May 2026")
        m_g11_dsl = _dc_replace(_mk_canon(mid="g11_dsl", event_id="ev_d11", q="Will US diesel hit $3.60 in May 2026?", desc="EIA US retail diesel average in ET.", src="https://www.eia.gov/", yt="yg11_b", nt="ng11_b", fee_bps=0.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US diesel May 2026")

        scrape_calls_g11 = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls_g11.append(1)):
            for lbl_g11, ma11, mb11 in (
                ("GF1_NG_INVENTORY_VS_HH", _dc_replace(m_g11_ng_hh, market_id="g11_ng_inv", question="Will US natural gas inventories hit 3.5 in May 2026?", description="EIA weekly natural gas storage report in ET.", resolution_source="https://www.eia.gov/"), m_g11_ng_hh),
                ("GF1_NG_STORAGE_DESC", _dc_replace(m_g11_ng_hh, market_id="g11_ng_sto", question="Will natural gas hit 3.5 in May 2026?", description="EIA weekly natural gas storage working gas in ET.", resolution_source="https://www.eia.gov/"), m_g11_ng_hh),
                ("GF1B_GAS_STOCKS_VS_PRICE", _dc_replace(m_g11_aaa_hi, market_id="g11_gas_stk", question="Will US regular gas stocks hit 3.5 in May 2026?", description="EIA US gasoline stocks in ET.", resolution_source="https://gasprices.aaa.com/"), m_g11_aaa_lo),
                ("GF1B_GAS_STORAGE_SRC", _dc_replace(m_g11_aaa_hi, market_id="g11_gas_sto", question="Will US regular gas hit 3.5 in May 2026?", description="AAA regular gasoline in ET.", resolution_source="https://www.eia.gov/gasoline-stocks/"), m_g11_aaa_lo),
                ("GF1C_DIESEL_STORAGE", _dc_replace(m_g11_dsl, market_id="g11_dsl_sto", question="Will US diesel storage hit $3.80 in May 2026?", description="EIA diesel storage in ET."), m_g11_dsl),
                ("GF2B_LOW_HIT", _dc_replace(m_g11_aaa_hi, market_id="g11_low", question="Will US regular gas low hit $3.50 in May 2026?"), m_g11_aaa_lo),
                ("GF2B_HIGH_DIP", _dc_replace(m_g11_aaa_hi, market_id="g11_hdip", question="Will US regular gas high dip below $3.50 in May 2026?"), m_g11_aaa_lo),
                ("GF2C_LOWER_HIT", _dc_replace(m_g11_aaa_hi, market_id="g11_lwr", question="Will US regular gas lower hit $3.50 in May 2026?"), m_g11_aaa_lo),
                ("GF2D_DROP_HIT", _dc_replace(m_g11_aaa_hi, market_id="g11_drop", question="Will US regular gas drop reach $3.50 in May 2026?"), m_g11_aaa_lo),
                ("GF2E_AT_MOST_HIT", _dc_replace(m_g11_aaa_hi, market_id="g11_atm", question="Will US regular gas at most hit $3.50 in May 2026?"), m_g11_aaa_lo),
                ("GF2F_NG_GALLON", _dc_replace(m_g11_ng_hh, market_id="g11_ng_gal", question="Will Henry Hub natural gas hit $3.50 per gallon in May 2026?"), m_g11_ng_hh),
            ):
                self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([ma11, mb11], bks_g11, verifier=ver_may, now_ts=now_may), [], lbl_g11)

            # Gas positive controls: (low) parenthesized, POS_EU_DIESEL_STOCKS, POS_AAA_HIT
            m_pos_low_p = _dc_replace(m_g11_aaa_hi, market_id="g11_p_low1", question="Will US regular gas (low) hit $3.30 in May 2026?")
            m_pos_low_p2 = _dc_replace(m_g11_aaa_lo, market_id="g11_p_low2", question="Will US regular gas (low) hit $3.40 in May 2026?")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_pos_low_p, m_pos_low_p2], bks_g11, verifier=ver_may, now_ts=now_may)), 1, "POS_LOW_PAREN")
            m_eu_stk_hi = _dc_replace(m_g11_dsl, market_id="g11_eus1", question="Will EU diesel stocks hit 4.5 in May 2026?", event_title="EU diesel stocks May 2026", description="Insights Global ARA diesel stocks in CET.", resolution_source="https://insights-global.com")
            m_eu_stk_lo = _dc_replace(m_g11_dsl, market_id="g11_eus2", question="Will EU diesel stocks hit 3.8 in May 2026?", event_title="EU diesel stocks May 2026", description="Insights Global ARA diesel stocks in CET.", resolution_source="https://insights-global.com", yes_token_id="yg11_a", no_token_id="ng11_a")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_eu_stk_hi, m_eu_stk_lo], bks_g11, verifier=ver_may, now_ts=now_may)), 1, "POS_EU_DIESEL_STOCKS")
        self.assertEqual(scrape_calls_g11, [])

        # 5. WX_HIGH_LOW_NEGRISK_CORRIDOR_R0 / FAMILY_H (Challenger 2 §1.3 WF2..WF8 + Reviewer 2 §1.5 #3 + KLGA 11-bucket positive control)
        def _mk_wx11(mid: str, q: str, *, gl: str = "", ev_t: str = "", src: str = "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees.", nr_gid: str = "nr_wx11", yt: str = "yw11_1", nt: str = "nw11_1") -> dls.CanonicalBinaryMarket:
            m = _mk_canon(mid=mid, event_id="ev_wx11", q=q, group_title=gl, desc=desc, src=src, neg_risk=True, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp())
            return _dc_replace(m, event_title=ev_t or q)

        for wf_lbl, wf_q, wf_gl, wf_src, wf_desc in (
            ("WF2_RANGE_PLUS", "Will KLGA highest temperature on May 20, 2026 be 70-72°F+?", "70-72°F+", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", "Resolves per Weather Underground KLGA."),
            ("WF3_BARE_GL_VS_RANGE", "Will KLGA highest temperature on May 20, 2026 be 70-72°F?", "70°F", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", "Resolves per Weather Underground KLGA."),
            ("WF5_KLGA_VS_KJFK", "Will KLGA highest temperature on May 20, 2026 be 70-71°F?", "70-71°F", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", "Resolves via Wunderground KJFK daily climate summary."),
            ("WF6_BARE_MONTH_DAY_YEAR", "Will KLGA highest temperature May 20, 2026 be 60-61°F?", "60-61°F", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", "Resolves per Weather Underground KLGA."),
            ("WF6_BARE_DAY_MONTH_YEAR", "Will KLGA highest temperature 20 May 2026 be 60-61°F?", "60-61°F", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", "Resolves per Weather Underground KLGA."),
            ("WF6_BARE_ISO_DATE", "Will KLGA highest temperature 2026-05-20 be 60-61°F?", "60-61°F", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", "Resolves per Weather Underground KLGA."),
            ("WF6_BARE_SLASH_DATE", "Will KLGA highest temperature 5/20 be 60-61°F?", "60-61°F", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", "Resolves per Weather Underground KLGA."),
            ("WF8_EXTRA_TEMP", "Will KLGA highest temperature on May 20, 2026 be 70-72°F, 74°F?", "", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", "Resolves per Weather Underground KLGA."),
            ("WF8_EXTRA_NUM", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher, 75?", "", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", "Resolves per Weather Underground KLGA."),
        ):
            self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx11(f"wx11_{wf_lbl}", wf_q, gl=wf_gl, src=wf_src, desc=wf_desc)), wf_lbl)

        # WF4: Timezone mismatch (ET vs UTC) and exception-clause mismatch (50_50 vs NEGRISK_NO)
        bks_wx11 = {t: _mk_book(t, "wx11", [(0.35, 60.0)], now_ts=now_s) for t in ("yw11_1", "nw11_1", "yw11_2", "nw11_2")}
        m_wf4_hi_et = _mk_wx11("wx11_et", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F", desc="Resolves per Weather Underground KLGA in ET.", nr_gid="nr_wf4a", yt="yw11_1", nt="nw11_1")
        m_wf4_lo_utc = _mk_wx11("wx11_utc", "Will KLGA lowest temperature on May 20, 2026 be 62-63°F?", gl="62-63°F", desc="Resolves per Weather Underground KLGA in UTC.", nr_gid="nr_wf4b", yt="yw11_2", nt="nw11_2")
        opps_wf4_tz, _ = dls.detect_family_h_weather_measurable([m_wf4_hi_et, m_wf4_lo_utc], bks_wx11)
        self.assertEqual([o for o in opps_wf4_tz if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "WF4_TZ_ET_VS_UTC")

        m_wf4_exc = _dc_replace(m_wf4_lo_utc, market_id="wx11_exc", description="Resolves per Weather Underground KLGA in ET. If postponed or cancelled, resolves 50-50.")
        opps_wf4_exc, _ = dls.detect_family_h_weather_measurable([m_wf4_hi_et, m_wf4_exc], bks_wx11)
        self.assertEqual([o for o in opps_wf4_exc if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "WF4_EXC_MISMATCH")

        # Reviewer 2 §1.5 #3: negated desc promo must NOT promote GT -> GTE, while positive Resolves Yes/No promo DOES promote
        p_rev2_neg = dls.parse_weather_measurable_contract(_mk_wx11("wx11_r2n", "Will KLGA highest temperature on May 20, 2026 be higher than 72°F?", desc="Resolves per Weather Underground KLGA. Note: 72°F or higher resolves NO if excluded."))
        self.assertIsNotNone(p_rev2_neg)
        self.assertEqual(p_rev2_neg.comparator, "GT")
        p_rev2_pos = dls.parse_weather_measurable_contract(_mk_wx11("wx11_r2p", "Will KLGA highest temperature on May 20, 2026 be higher than 72°F?", desc="Resolves per Weather Underground KLGA. Resolves Yes if 72°F or higher. Resolves No otherwise."))
        self.assertIsNotNone(p_rev2_pos)
        self.assertEqual(p_rev2_pos.comparator, "GTE")

        # Positive Weather controls: LaGuardia + KLGA alias collapse & 11-bucket KLGA NegRisk corridor
        p_lga_alias = dls.parse_weather_measurable_contract(_mk_wx11("wx11_lga", "Will LaGuardia Airport highest temperature on May 20, 2026 be 72°F?", gl="72°F", desc="Resolves per Weather Underground KLGA in whole degrees."))
        self.assertIsNotNone(p_lga_alias)
        self.assertTrue(p_lga_alias.station_explicit)
        self.assertEqual(p_lga_alias.station_or_agency, "KLGA")
        self.assertEqual((p_lga_alias.comparator, p_lga_alias.low_val, p_lga_alias.high_val), ("RANGE", 72.0, 72.0))

        klga_11_mkts = []
        klga_11_bks = {}
        for idx_k, (lo_k, hi_k) in enumerate(((58, 59), (60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_h, nt_h = f"y11h_{idx_k}", f"n11h_{idx_k}"
            klga_11_mkts.append(_mk_wx11(f"k11_h_{idx_k}", f"Will KLGA highest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA High on May 20, 2026", nr_gid="nr_k11_hi", yt=yt_h, nt=nt_h))
            klga_11_bks[yt_h] = _mk_book(yt_h, f"k11_h_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga_11_bks[nt_h] = _mk_book(nt_h, f"k11_h_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        for idx_k, (lo_k, hi_k) in enumerate(((60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_l, nt_l = f"y11l_{idx_k}", f"n11l_{idx_k}"
            klga_11_mkts.append(_mk_wx11(f"k11_l_{idx_k}", f"Will KLGA lowest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA Low on May 20, 2026", nr_gid="nr_k11_lo", yt=yt_l, nt=nt_l))
            klga_11_bks[yt_l] = _mk_book(yt_l, f"k11_l_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga_11_bks[nt_l] = _mk_book(nt_l, f"k11_l_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        opps_k11, _ = dls.detect_family_h_weather_measurable(klga_11_mkts, klga_11_bks)
        k11_ab = [o for o in opps_k11 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B") and o.proof.min_state_net_payoff_usd > 0]
        self.assertGreaterEqual(len(k11_ab), 10, "KLGA_11BKT_NEGRISK_CORRIDOR")

    def test_32_iter12_strict_canon_final_hardening(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt

        ny = macro.NY_TZ
        now_s = time.time()

        # 1. B3_BARRIER_MONO_BOX / parse_hit_event (Explorer 1)
        for bad_q32 in (
            "Will NVDA hit $140 at 4:00pm?",
            "Will NVDA hit $140 by 4:00a.m.?",
            "Will NVDA hit $140 at 16:00 ET?",
            "Will NVDA hit $140 between Nov 1 and Nov 15?",
            "Will NVDA hit $140 between Nov 15 and Nov 30?",
            "Will NVDA ends the month above $149?",
        ):
            self.assertIsNone(bo.parse_barrier_direction(bad_q32), bad_q32)

        self.assertEqual(bo.parse_barrier_direction("Will NVDA hit $140 on or before Nov 30, 2026?"), "UP")
        self.assertEqual(bo.parse_barrier_direction("Will NVDA hit $140 before the end of November?"), "UP")

        ev_b12 = {
            "id": "ev_b12",
            "slug": "nvda-hit-nov12",
            "title": "What price will NVDA hit in November?",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "b12_400pm", "question": "Will NVDA hit $130 at 4:00pm?", "description": "Resolves Yes if 1m candle high reaches $130.", "clobTokenIds": ["yb12_1", "nb12_1"]},
                {"id": "b12_400am", "question": "Will NVDA hit $131 by 4:00a.m.?", "description": "Resolves Yes if 1m candle high reaches $131.", "clobTokenIds": ["yb12_2", "nb12_2"]},
                {"id": "b12_1600et", "question": "Will NVDA hit $132 at 16:00 ET?", "description": "Resolves Yes if 1m candle high reaches $132.", "clobTokenIds": ["yb12_3", "nb12_3"]},
                {"id": "b12_bet1", "question": "Will NVDA hit $133 between Nov 1 and Nov 15?", "description": "Resolves Yes if 1m candle high reaches $133.", "clobTokenIds": ["yb12_4", "nb12_4"]},
                {"id": "b12_bet2", "question": "Will NVDA hit $134 between Nov 15 and Nov 30?", "description": "Resolves Yes if 1m candle high reaches $134.", "clobTokenIds": ["yb12_5", "nb12_5"]},
                {"id": "b12_in_oct", "question": "Will NVDA hit $135 in October?", "description": "Resolves Yes if 1m candle high reaches $135.", "clobTokenIds": ["yb12_6", "nb12_6"]},
                {"id": "b12_15_nov", "question": "Will NVDA hit $136 by 15 Nov?", "description": "Resolves Yes if 1m candle high reaches $136.", "clobTokenIds": ["yb12_7", "nb12_7"]},
                {"id": "b12_15th_nov", "question": "Will NVDA hit $137 by 15th of Nov?", "description": "Resolves Yes if 1m candle high reaches $137.", "clobTokenIds": ["yb12_8", "nb12_8"]},
                {"id": "b12_bare_nov15", "question": "Will NVDA hit $138 Nov 15?", "description": "Resolves Yes if 1m candle high reaches $138.", "clobTokenIds": ["yb12_9", "nb12_9"]},
                {"id": "b12_in_q4", "question": "Will NVDA hit $139 in Q4?", "description": "Resolves Yes if 1m candle high reaches $139.", "clobTokenIds": ["yb12_10", "nb12_10"]},
                {"id": "b12_next_mo", "question": "Will NVDA hit $140 next month?", "description": "Resolves Yes if 1m candle high reaches $140.", "clobTokenIds": ["yb12_11", "nb12_11"]},
                {"id": "b12_start_nov15", "question": "Will NVDA hit $141 starting Nov 15?", "description": "Resolves Yes if 1m candle high reaches $141.", "clobTokenIds": ["yb12_12", "nb12_12"]},
                {"id": "b12_thanksgiving", "question": "Will NVDA hit $142 before Thanksgiving?", "description": "Resolves Yes if 1m candle high reaches $142.", "clobTokenIds": ["yb12_13", "nb12_13"]},
                {"id": "b12_ends_mo", "question": "Will NVDA hit $143?", "description": "Resolves Yes if NVDA ends the month above $143.", "clobTokenIds": ["yb12_14", "nb12_14"]},
                {"id": "b12_pos_oobe", "question": "Will NVDA hit $150 on or before Nov 30, 2026?", "description": "Resolves Yes if any 1m candle high reaches $150.", "clobTokenIds": ["yb12_15", "nb12_15"]},
                {"id": "b12_pos_in_nov", "question": "Will NVDA hit $160 in November?", "description": "Resolves Yes if any 1m candle high reaches $160.", "clobTokenIds": ["yb12_16", "nb12_16"]},
                {"id": "b12_pos_170", "question": "Will NVDA hit $170 by Nov 30, 2026?", "description": "Resolves Yes if any 1m candle high reaches $170 before the end of November.", "clobTokenIds": ["yb12_17", "nb12_17"]},
            ],
        }
        rungs_b12 = bo.parse_hit_event(ev_b12, "NVDA", "MONTHLY", "nvda-hit-nov12")
        self.assertEqual([r.market_id for r in rungs_b12], ["b12_pos_oobe", "b12_pos_in_nov", "b12_pos_170"])
        rows_b12 = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.50 if r.strike == 150.0 else (0.35 if r.strike == 160.0 else 0.25),
                "ask_no": 0.55 if r.strike == 150.0 else 0.40,
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
            }
            for r in rungs_b12
        ]
        boxes_b12 = bo.detect_barrier_monotonicity_boxes(rows_b12, fee_rate=0.0, max_box_cost_net=0.995)
        self.assertGreaterEqual(len(boxes_b12), 2)

        ev_btc_oct25 = {
            "id": "ev_btc_oct25",
            "slug": "btc-hit-oct25",
            "title": "What price will Bitcoin hit on October 25?",
            "startDate": "2026-10-25T00:00:00Z",
            "endDate": "2026-10-25T23:59:59Z",
            "markets": [
                {"id": "btc_oct25_1", "question": "Will BTC hit $105,000 on October 25?", "description": "Resolves Yes if 1m candle high reaches $105,000.", "clobTokenIds": ["yb_o25", "nb_o25"]},
            ],
        }
        self.assertEqual([r.market_id for r in bo.parse_hit_event(ev_btc_oct25, "BTC", "DAILY", "btc-hit-oct25")], ["btc_oct25_1"])

        tag_evs = [
            {
                "id": "ev_googl_hit",
                "slug": "googl-hit-price-monthly",
                "title": "What price will Alphabet (GOOGL) hit in November?",
                "tags": [{"slug": "hit-price"}],
                "startDate": "2026-11-01T00:00:00Z",
                "endDate": "2026-11-30T23:59:59Z",
                "markets": [
                    {"id": "googl_180", "question": "Will GOOGL reach $180?", "groupItemTitle": "↑ $180", "clobTokenIds": ["yg1", "ng1"]},
                ],
            },
            {
                "id": "ev_wti_hit",
                "slug": "wti-hit-price-monthly",
                "title": "What price will WTI Crude Oil hit in November?",
                "tags": [{"slug": "hit-price"}],
                "startDate": "2026-11-01T00:00:00Z",
                "endDate": "2026-11-30T23:59:59Z",
                "markets": [
                    {"id": "wti_80", "question": "Will WTI reach $80?", "groupItemTitle": "↑ $80", "clobTokenIds": ["yw1", "nw1"]},
                ],
            },
        ]
        tag_rungs = r3.discover_hit_price_events_by_tag(tag_evs)
        self.assertEqual([(r.asset, r.market_id) for r in tag_rungs], [("GOOGL", "googl_180"), ("WTI", "wti_80")])

        # 2. V7_FRECHET_POLYTOPE_ARB (Explorer 1)
        ver_fr = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr = "Official Reuters settlement criteria."
        src_fr = "https://www.reuters.com"
        for lbl_fr, q_ab, q_m, st_ab, st_m in (
            ("nan_ab", "Will Team A win AND Fed cut 25bps?", "Will Team A win?", float("nan"), now_s - 3600.0),
            ("nan_m", "Will Team A win AND Fed cut 25bps?", "Will Team A win?", now_s - 3600.0, float("nan")),
            ("thereafter", "Will Team A win AND Fed cut 25bps thereafter?", "Will Team A win?", now_s - 3600.0, now_s - 3600.0),
            ("subsequently", "Will Team A win AND Fed cut 25bps subsequently?", "Will Team A win?", now_s - 3600.0, now_s - 3600.0),
            ("beforehand", "Will Team A win beforehand AND Fed cut 25bps?", "Will Fed cut 25bps?", now_s - 3600.0, now_s - 3600.0),
            ("meanwhile", "Will Team A win AND Fed cut 25bps meanwhile?", "Will Team A win?", now_s - 3600.0, now_s - 3600.0),
        ):
            m1 = _dc_replace(_mk_canon(mid=f"fr12_{lbl_fr}_ab", q=q_ab, desc=desc_fr, src=src_fr, yt=f"yf12_{lbl_fr}_ab", nt=f"nf12_{lbl_fr}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=st_ab)
            m2 = _dc_replace(_mk_canon(mid=f"fr12_{lbl_fr}_m", q=q_m, desc=desc_fr, src=src_fr, yt=f"yf12_{lbl_fr}_m", nt=f"nf12_{lbl_fr}_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=st_m)
            bk = {
                f"yf12_{lbl_fr}_ab": _mk_book(f"yf12_{lbl_fr}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf12_{lbl_fr}_ab": _mk_book(f"nf12_{lbl_fr}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf12_{lbl_fr}_m": _mk_book(f"yf12_{lbl_fr}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf12_{lbl_fr}_m": _mk_book(f"nf12_{lbl_fr}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1, m2], bk, ver_fr, now_ts=now_s), [], lbl_fr)

        mp_fr1 = _dc_replace(_mk_canon(mid="fr12p_ab", q="Will Team A win this week AND Fed cut 25bps?", desc=desc_fr, src=src_fr, yt="yfp12_ab", nt="nfp12_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
        mp_fr2 = _dc_replace(_mk_canon(mid="fr12p_m", q="Will Team A win this week?", desc=desc_fr, src=src_fr, yt="yfp12_m", nt="nfp12_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
        bk_frp = {
            "yfp12_ab": _mk_book("yfp12_ab", mp_fr1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nfp12_ab": _mk_book("nfp12_ab", mp_fr1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yfp12_m": _mk_book("yfp12_m", mp_fr2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nfp12_m": _mk_book("nfp12_m", mp_fr2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        res_frp = r3.extract_frechet_conjunction_candidates([mp_fr1, mp_fr2], bk_frp, ver_fr, now_ts=now_s)
        self.assertEqual(len(res_frp), 1)
        self.assertGreater(res_frp[0].proof.min_state_net_payoff_usd, 0.0)

        # 3. GAS_CROSS_HORIZON_AND_LADDER_R0 (Explorer 2)
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_10_end = _dt(2026, 5, 10, 23, 59, 59, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g12 = {t: _mk_book(t, "g12", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg12_a", "ng12_a", "yg12_b", "ng12_b")}
        m_g12_base = _dc_replace(_mk_canon(mid="g12_base", event_id="ev_g12", q="Will US regular gas hit $3.50 in May 2026?", desc="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg12_a", nt="ng12_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")

        scrape_calls_g12 = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls_g12.append(1)):
            # Negated desc_np boundary promos
            m_g12_ge = _dc_replace(m_g12_base, market_id="g12_ge", question="Will US regular gas be $3.50 or higher in May 2026?")
            m_g12_le = _dc_replace(m_g12_base, market_id="g12_le", question="Will US regular gas be $3.50 or lower in May 2026?")
            m_g12_neg_u = _dc_replace(m_g12_base, market_id="g12_nu", question="Will US regular gas be above $3.50 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Note: $3.50 or higher resolves NO if exact.", yes_token_id="yg12_b", no_token_id="ng12_b")
            m_g12_neg_d = _dc_replace(m_g12_base, market_id="g12_nd", question="Will US regular gas be below $3.50 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Note: $3.50 or lower resolves NO if exact.", yes_token_id="yg12_b", no_token_id="ng12_b")
            m_g12_semi = _dc_replace(m_g12_base, market_id="g12_sm", question="Will US regular gas be above $3.50 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Resolves Yes if $3.50 or higher; unless exact.", yes_token_id="yg12_b", no_token_id="ng12_b")
            m_g12_rng_neg = _dc_replace(m_g12_base, market_id="g12_rn", question="Will US regular gas average between $3.20 and $3.50 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Note: strictly below $3.50 resolves NO if $3.50.")
            m_g12_rng_up = _dc_replace(m_g12_base, market_id="g12_ru", question="Will US regular gas average between $3.50 and $3.80 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET.", yes_token_id="yg12_b", no_token_id="ng12_b")
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g12_ge, m_g12_neg_u], bks_g12, verifier=ver_may, now_ts=now_may), [], "neg_desc_gt")
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g12_le, m_g12_neg_d], bks_g12, verifier=ver_may, now_ts=now_may), [], "neg_desc_lt")
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g12_ge, m_g12_semi], bks_g12, verifier=ver_may, now_ts=now_may), [], "neg_semi_unless")
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([m_g12_rng_neg, m_g12_rng_up], bks_g12, verifier=ver_may, now_ts=now_may), [], "neg_strictly_below")

            # Pricing/currency unit mismatches
            m_eu_mt = _dc_replace(m_g12_base, market_id="g12_eumt", event_id="ev_e12", event_title="EU diesel May 2026", question="Will EU diesel hit $750 in May 2026?", description="Eurostat ARA diesel price in $/metric ton in CET.", resolution_source="https://ec.europa.eu/eurostat", fee_rate_bps=0.0)
            m_eu_gal = _dc_replace(m_eu_mt, market_id="g12_eugal", question="Will EU diesel hit $700 in May 2026?", description="Eurostat ARA diesel price in $/gallon in CET.", yes_token_id="yg12_b", no_token_id="ng12_b")
            m_cts = _dc_replace(m_g12_base, market_id="g12_cts", question="Will US regular gas hit 350 in May 2026?", description="AAA regular gas in cents per gallon in ET.")
            m_dol = _dc_replace(m_g12_base, market_id="g12_dol", question="Will US regular gas hit $3.40 in May 2026?", description="AAA regular gas in dollars per gallon in ET.", yes_token_id="yg12_b", no_token_id="ng12_b")
            m_eur = _dc_replace(m_eu_mt, market_id="g12_eur", question="Will EU diesel hit 700 in May 2026?", description="Eurostat ARA diesel price in EUR per metric ton in CET.", yes_token_id="yg12_b", no_token_id="ng12_b")
            m_ng_mwh = _dc_replace(m_g12_base, market_id="g12_mwh", event_id="ev_ng12", event_title="Natural gas May 2026", question="Will natural gas hit $30 in May 2026?", description="CME Henry Hub natural gas price per MWh in ET.", resolution_source="https://www.cmegroup.com/", fee_rate_bps=0.0)
            m_ng_mmbtu = _dc_replace(m_ng_mwh, market_id="g12_mmbtu", question="Will natural gas hit $3.50 in May 2026?", description="CME Henry Hub natural gas price per MMBtu in ET.", yes_token_id="yg12_b", no_token_id="ng12_b")
            for u_lbl, ua, ub in (
                ("mt_vs_gal", m_eu_mt, m_eu_gal),
                ("cts_vs_dol", m_cts, m_dol),
                ("eur_vs_usd", m_eur, m_eu_mt),
                ("mwh_vs_mmbtu", m_ng_mwh, m_ng_mmbtu),
            ):
                self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([ua, ub], bks_g12, verifier=ver_may, now_ts=now_may), [], u_lbl)

            # Positive Gas controls: Resolves Yes if $3.50 or higher, tenths of a cent, POS_EU_DIESEL_BOTH_MT, REAL_PM_AAA_1..7
            m_pos_promo = _dc_replace(m_g12_base, market_id="g12_pp", question="Will US regular gas be above $3.50 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Resolves Yes if $3.50 or higher.", yes_token_id="yg12_b", no_token_id="ng12_b")
            p_promo = macro._parse_gas_energy_contract(m_pos_promo, extract_auth_fn=dls.extract_resolution_authority_signature, extract_tz_fn=dls.extract_timezone_signature, extract_exc_fn=dls.extract_exception_clause_signature)
            self.assertIsNotNone(p_promo)
            self.assertEqual(p_promo.comp, "GTE")
            m_pos_tenths = _dc_replace(m_g12_base, market_id="g12_t1", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average rounded to tenths of a cent per gallon via https://gasprices.aaa.com/ in ET.")
            m_pos_tenths2 = _dc_replace(m_g12_base, market_id="g12_t2", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average rounded to tenths of a cent per gallon via https://gasprices.aaa.com/ in ET.", yes_token_id="yg12_b", no_token_id="ng12_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_pos_tenths, m_pos_tenths2], bks_g12, verifier=ver_may, now_ts=now_may)), 1, "POS_TENTHS_OF_CENT")

            m_eu_mt2 = _dc_replace(m_eu_mt, market_id="g12_eumt2", question="Will EU diesel hit $700 in May 2026?", description="Eurostat ARA diesel price in USD per tonne in CET.", yes_token_id="yg12_b", no_token_id="ng12_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_eu_mt, m_eu_mt2], bks_g12, verifier=ver_may, now_ts=now_may)), 1, "POS_EU_DIESEL_BOTH_MT")

            real_aaa_mkts = []
            real_aaa_bks = {}
            for idx_r, (r_q, r_st, r_en) in enumerate((
                ("Will US regular gas hit $3.90 in May 2026?", may_1_st, may_31_end),
                ("Will US regular gas hit $3.80 in May 2026?", may_1_st, may_31_end),
                ("Will US regular gas hit $3.70 in May 2026?", may_1_st, may_31_end),
                ("Will US regular gas hit $3.90 week of May 4, 2026?", _dt(2026, 5, 4, 0, 0, tzinfo=ny).timestamp(), may_10_end),
                ("Will US regular gas hit $3.80 week of May 4, 2026?", _dt(2026, 5, 4, 0, 0, tzinfo=ny).timestamp(), may_10_end),
                ("Will US regular gas hit $3.60 in May 2026?", may_1_st, may_31_end),
                ("Will US regular gas hit $3.50 in May 2026?", may_1_st, may_31_end),
            ), start=1):
                yt_r, nt_r = f"yra_{idx_r}", f"nra_{idx_r}"
                real_aaa_mkts.append(_dc_replace(m_g12_base, market_id=f"REAL_PM_AAA_{idx_r}", question=r_q, start_ts=r_st, end_ts=r_en, yes_token_id=yt_r, no_token_id=nt_r))
                real_aaa_bks[yt_r] = _mk_book(yt_r, f"REAL_PM_AAA_{idx_r}", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
                real_aaa_bks[nt_r] = _mk_book(nt_r, f"REAL_PM_AAA_{idx_r}", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
            self.assertGreaterEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0(real_aaa_mkts, real_aaa_bks, verifier=ver_may, now_ts=now_may)), 5, "REAL_PM_AAA_1..7")
        self.assertEqual(scrape_calls_g12, [])

        # 4. parse_strike_contract / FAMILY_F / V7_MBKT (Explorer 3)
        desc_bin = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        m_neg_promo = _mk_canon(mid="s12_np", event_id="ev_s12", q="Will BTC close above $85,000?", desc=desc_bin + " Note: $85,000 or higher resolves NO if excluded.", yt="ys12_1", nt="ns12_1", end_ts=now_s + 86400.0)
        c_neg_promo = dls.parse_strike_contract(m_neg_promo)
        self.assertIsNotNone(c_neg_promo)
        self.assertEqual(c_neg_promo.comparator, "GT")
        m_ge85_f = _mk_canon(mid="s12_ge85", event_id="ev_s12", q="Will BTC close $85,000 or higher?", desc=desc_bin, yt="ys12_2", nt="ns12_2", end_ts=now_s + 86400.0)
        bks_f12 = {
            "ys12_1": _mk_book("ys12_1", "s12_np", [(0.40, 60.0)], now_ts=now_s), "ns12_1": _mk_book("ns12_1", "s12_np", [(0.70, 60.0)], now_ts=now_s),
            "ys12_2": _mk_book("ys12_2", "s12_ge85", [(0.70, 60.0)], now_ts=now_s), "ns12_2": _mk_book("ns12_2", "s12_ge85", [(0.40, 60.0)], now_ts=now_s),
        }
        opps_f12, _ = dls.detect_family_f_price_strike_ladders([m_neg_promo, m_ge85_f], bks_f12, now_ts=now_s)
        self.assertEqual([o for o in opps_f12 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "FAM_F_NEG_DESC_PROMO")

        for bad_q12, bad_d12 in (
            ("Will BTC be strictly between $80,000 and $85,000?", desc_bin),
            ("Will BTC be between $80,000 and $85,000?", desc_bin + " Excluding $85,000 and $80,000."),
            ("Will BTC be between $80,000 and $85,000?", desc_bin + " Except $85,000."),
            ("Will BTC close above $80,000?", desc_bin + " Excludes $80,000."),
            ("Will BTC close none higher than $80,000?", desc_bin),
        ):
            self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid="s12_bad", q=bad_q12, desc=bad_d12, yt="ys12b", nt="ns12b", end_ts=now_s + 86400.0)), (bad_q12, bad_d12))

        for pos_excl in ("excluding $85,000.", "not including $85,000.", "$85,000 excluded."):
            c_pe = dls.parse_strike_contract(_mk_canon(mid="s12_pe", q="Will BTC be between $80,000 and $85,000?", desc=f"{desc_bin} {pos_excl}", yt="ys12p", nt="ns12p", end_ts=now_s + 86400.0))
            self.assertIsNotNone(c_pe, pos_excl)
            self.assertEqual((c_pe.comparator, c_pe.strike_low, c_pe.strike_high, c_pe.lower_inclusive, c_pe.upper_inclusive), ("RANGE", 80000.0, 85000.0, True, False), pos_excl)
        c_nh = dls.parse_strike_contract(_mk_canon(mid="s12_nh", q="Will BTC close not higher than $80,000?", desc=desc_bin, yt="ys12nh", nt="ns12nh", end_ts=now_s + 86400.0))
        self.assertIsNotNone(c_nh)
        self.assertEqual((c_nh.comparator, c_nh.strike_low), ("LTE", 80000.0))

        # ZGAP_4_IDENTS positive controls
        z_mkts = [
            _mk_canon(mid="zlt80", event_id="ev_z12", q="Will BTC close below $80,000?", desc=desc_bin, neg_risk=True, nr_gid="nr_z12", yt="yz_1", nt="nz_1", end_ts=now_s + 86400.0),
            _mk_canon(mid="zgt80", event_id="ev_z12", q="Will BTC close above $80,000?", desc=desc_bin, neg_risk=True, nr_gid="nr_z12", yt="yz_2", nt="nz_2", end_ts=now_s + 86400.0),
            _mk_canon(mid="zge80", event_id="ev_z12", q="Will BTC close $80,000 or higher?", desc=desc_bin, neg_risk=True, nr_gid="nr_z12", yt="yz_3", nt="nz_3", end_ts=now_s + 86400.0),
            _mk_canon(mid="zrng", event_id="ev_z12", q="Will BTC be between $80,000 and $85,000?", desc=desc_bin + " excluding $85,000.", neg_risk=True, nr_gid="nr_z12", yt="yz_4", nt="nz_4", end_ts=now_s + 86400.0),
            _mk_canon(mid="zgt85", event_id="ev_z12", q="Will BTC close above $85,000?", desc=desc_bin, neg_risk=True, nr_gid="nr_z12", yt="yz_5", nt="nz_5", end_ts=now_s + 86400.0),
            _mk_canon(mid="zgt75", event_id="ev_z12", q="Will BTC close above $75,000?", desc=desc_bin, neg_risk=True, nr_gid="nr_z12", yt="yz_6", nt="nz_6", end_ts=now_s + 86400.0),
        ]
        z_bks = {}
        for zm in z_mkts:
            z_bks[zm.yes_token_id] = _mk_book(zm.yes_token_id, zm.market_id, [(0.40, 100.0)], now_ts=now_s)
            z_bks[zm.no_token_id] = _mk_book(zm.no_token_id, zm.market_id, [(0.40, 100.0)], now_ts=now_s)
        z_parsed = [dls.parse_strike_contract(zm) for zm in z_mkts]
        self.assertTrue(all(zp is not None for zp in z_parsed))
        z_cands = r3.extract_crypto_range_above_zero_gap_pairs([zp for zp in z_parsed if zp is not None], z_bks, ver_fr)
        z_prefixes = {c.candidate.candidate_id.rsplit("_", 2)[0] for c in z_cands}
        self.assertEqual(
            z_prefixes,
            {"V7_MBKT_2L_NO_LT_NO_GT", "V7_MBKT_2L_YES_GTE_NO_GT", "V7_MBKT_2L_NO_RNG_NO_GT_K2", "V7_MBKT_2L_NO_RNG_YES_GT_K0"},
        )

        # 5. WX_HIGH_LOW_NEGRISK_CORRIDOR_R0 / extract_timezone_signature (Explorer 3)
        def _mk_wx12(mid: str, q: str, *, gl: str = "", ev_t: str = "", src: str = "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees.", nr_gid: str = "nr_wx12", yt: str = "yw12_1", nt: str = "nw12_1") -> dls.CanonicalBinaryMarket:
            m = _mk_canon(mid=mid, event_id="ev_wx12", q=q, group_title=gl, desc=desc, src=src, neg_risk=True, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp())
            return _dc_replace(m, event_title=ev_t or q)

        m_tz_desc = _mk_wx12("wx12_tzd", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F", desc="Resolves per Weather Underground KLGA in ET or UTC.")
        m_tz_ev = _mk_wx12("wx12_tze", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F", ev_t="KLGA Weather May 20, 2026 UTC", desc="Resolves per Weather Underground KLGA in ET.")
        self.assertTrue(dls.extract_timezone_signature(m_tz_desc)[0].startswith("CONFLICTING_TZ"))
        self.assertTrue(dls.extract_timezone_signature(m_tz_ev)[0].startswith("CONFLICTING_TZ"))

        bks_wx12 = {t: _mk_book(t, "wx12", [(0.35, 60.0)], now_ts=now_s) for t in ("yw12_1", "nw12_1", "yw12_2", "nw12_2")}
        m_wx12_lo_ok = _mk_wx12("wx12_lok", "Will KLGA lowest temperature on May 20, 2026 be 62-63°F?", gl="62-63°F", desc="Resolves per Weather Underground KLGA in ET.", nr_gid="nr_wx12_lo", yt="yw12_2", nt="nw12_2")
        self.assertEqual([o for o in dls.detect_family_h_weather_measurable([m_tz_desc, m_wx12_lo_ok], bks_wx12)[0] if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [])
        self.assertEqual([o for o in dls.detect_family_h_weather_measurable([m_tz_ev, m_wx12_lo_ok], bks_wx12)[0] if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [])

        for bad_wx12_q, wx12_lbl in (
            ("Will JFK highest temperature on May 20, 2026 be 60-61°F?", "JFK_vs_KLGA"),
            ("Will John F. Kennedy highest temperature on May 20, 2026 be 60-61°F?", "Kennedy_vs_KLGA"),
            ("Will London highest temperature on May 20, 2026 be 60-61°F?", "London_vs_KLGA"),
        ):
            self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx12(f"wx12_{wx12_lbl}", bad_wx12_q, gl="60-61°F")), wx12_lbl)

        for pos_wx_q, pos_lbl in (
            ("Will LaGuardia Airport highest temperature on May 20, 2026 be 60-61°F?", "LaGuardia_KLGA"),
            ("Will LGA highest temperature on May 20, 2026 be 60-61°F?", "LGA_KLGA"),
        ):
            pw12 = dls.parse_weather_measurable_contract(_mk_wx12(f"wx12_{pos_lbl}", pos_wx_q, gl="60-61°F"))
            self.assertIsNotNone(pw12, pos_lbl)
            self.assertTrue(pw12.station_explicit, pos_lbl)
            self.assertEqual(pw12.station_or_agency, "KLGA", pos_lbl)

        klga12_mkts = []
        klga12_bks = {}
        for idx_k, (lo_k, hi_k) in enumerate(((58, 59), (60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_h, nt_h = f"y12h_{idx_k}", f"n12h_{idx_k}"
            klga12_mkts.append(_mk_wx12(f"k12_h_{idx_k}", f"Will KLGA highest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA High on May 20, 2026", nr_gid="nr_k12_hi", yt=yt_h, nt=nt_h))
            klga12_bks[yt_h] = _mk_book(yt_h, f"k12_h_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga12_bks[nt_h] = _mk_book(nt_h, f"k12_h_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        for idx_k, (lo_k, hi_k) in enumerate(((60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_l, nt_l = f"y12l_{idx_k}", f"n12l_{idx_k}"
            klga12_mkts.append(_mk_wx12(f"k12_l_{idx_k}", f"Will KLGA lowest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA Low on May 20, 2026", nr_gid="nr_k12_lo", yt=yt_l, nt=nt_l))
            klga12_bks[yt_l] = _mk_book(yt_l, f"k12_l_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga12_bks[nt_l] = _mk_book(nt_l, f"k12_l_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        opps_k12, _ = dls.detect_family_h_weather_measurable(klga12_mkts, klga12_bks)
        self.assertGreaterEqual(len([o for o in opps_k12 if o.proof.opportunity_class == "CLASS_B" and o.proof.min_state_net_payoff_usd > 0]), 10, "KLGA_11BKT_NEGRISK_12")

    def test_33_iter13_structural_class_wide_hardening(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt
        from types import SimpleNamespace as _SN

        ny = macro.NY_TZ
        now_s = time.time()

        # 1. B3_BARRIER_MONO_BOX (Explorer 4)
        for bad_dir_q in (
            "Will NVDA ends November above $144?",
            "Will NVDA ends on Nov 30 above $130?",
            "Will NVDA hit $144 at the end of November?",
            "Will NVDA hit $144 4:00pm?",
            "Will NVDA hit $144 (4:00pm ET)?",
            "Will NVDA hit $144, 16:00 ET?",
        ):
            self.assertIsNone(bo.parse_barrier_direction(bad_dir_q), bad_dir_q)

        ev_b13 = {
            "id": "ev_b13",
            "slug": "nvda-hit-nov13",
            "title": "What price will NVDA hit in November?",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "b13_end_nov", "question": "Will NVDA hit $130?", "description": "Resolves Yes if NVDA ends November above $130.", "clobTokenIds": ["yb13_1", "nb13_1"]},
                {"id": "b13_end_nov30", "question": "Will NVDA hit $131?", "description": "Resolves Yes if NVDA ends on Nov 30 above $131.", "clobTokenIds": ["yb13_2", "nb13_2"]},
                {"id": "b13_at_end", "question": "Will NVDA hit $132?", "description": "Resolves Yes if NVDA is above $132 at the end of November.", "clobTokenIds": ["yb13_3", "nb13_3"]},
                {"id": "b13_d_bet1", "question": "Will NVDA hit $133?", "description": "Resolves Yes if 1m candle high reaches $133 between Nov 1 and Nov 15.", "clobTokenIds": ["yb13_4", "nb13_4"]},
                {"id": "b13_d_bet2", "question": "Will NVDA hit $134?", "description": "Resolves Yes if 1m candle high reaches $134 between Nov 15 and Nov 30.", "clobTokenIds": ["yb13_5", "nb13_5"]},
                {"id": "b13_d_oct", "question": "Will NVDA hit $135?", "description": "Resolves Yes if 1m candle high reaches $135 in October.", "clobTokenIds": ["yb13_6", "nb13_6"]},
                {"id": "b13_d_15nov", "question": "Will NVDA hit $136?", "description": "Resolves Yes if 1m candle high reaches $136 by 15 Nov.", "clobTokenIds": ["yb13_7", "nb13_7"]},
                {"id": "b13_d_nov15", "question": "Will NVDA hit $137?", "description": "Resolves Yes if 1m candle high reaches $137 by Nov 15.", "clobTokenIds": ["yb13_8", "nb13_8"]},
                {"id": "b13_d_aft15", "question": "Will NVDA hit $138?", "description": "Resolves Yes if 1m candle high reaches $138 after Nov 15.", "clobTokenIds": ["yb13_9", "nb13_9"]},
                {"id": "b13_4pm", "question": "Will NVDA hit $139 4:00pm?", "description": "Resolves Yes if 1m candle high reaches $139.", "clobTokenIds": ["yb13_10", "nb13_10"]},
                {"id": "b13_4pmet", "question": "Will NVDA hit $140 (4:00pm ET)?", "description": "Resolves Yes if 1m candle high reaches $140.", "clobTokenIds": ["yb13_11", "nb13_11"]},
                {"id": "b13_1600", "question": "Will NVDA hit $141, 16:00 ET?", "description": "Resolves Yes if 1m candle high reaches $141.", "clobTokenIds": ["yb13_12", "nb13_12"]},
                {"id": "b13_15th", "question": "Will NVDA hit $142 by the 15th?", "description": "Resolves Yes if 1m candle high reaches $142.", "clobTokenIds": ["yb13_13", "nb13_13"]},
                {"id": "b13_1h", "question": "Will NVDA hit $143 in the first half?", "description": "Resolves Yes if 1m candle high reaches $143.", "clobTokenIds": ["yb13_14", "nb13_14"]},
                {"id": "b13_noon", "question": "Will NVDA hit $144 by noon?", "description": "Resolves Yes if 1m candle high reaches $144.", "clobTokenIds": ["yb13_15", "nb13_15"]},
                {"id": "b13_open", "question": "Will NVDA hit $145 at market open?", "description": "Resolves Yes if 1m candle high reaches $145.", "clobTokenIds": ["yb13_16", "nb13_16"]},
                {"id": "b13_clow", "question": "Will NVDA hit $146 in November?", "description": "Resolves Yes if 1m candle low <= $146.", "clobTokenIds": ["yb13_17", "nb13_17"]},
                {"id": "b13_without", "question": "Will NVDA hit $147 in November?", "description": "Resolves Yes if 1m candle high reaches $147 without dipping below $120.", "clobTokenIds": ["yb13_18", "nb13_18"]},
                {"id": "b13_d_4pm", "question": "Will NVDA hit $148 in November?", "description": "Resolves Yes if 1m candle high reaches $148 (4:00pm ET).", "clobTokenIds": ["yb13_22", "nb13_22"]},
                {"id": "b13_d_noon", "question": "Will NVDA hit $149 in November?", "description": "Resolves Yes if 1m candle high reaches $149 by noon.", "clobTokenIds": ["yb13_23", "nb13_23"]},
                {"id": "b13_pos_oobe", "question": "Will NVDA hit $150 on or before Nov 30, 2026?", "description": "Resolves Yes if any 1m candle high reaches $150 before the end of November.", "clobTokenIds": ["yb13_19", "nb13_19"]},
                {"id": "b13_pos_bet_full", "question": "Will NVDA hit $160 in November?", "description": "Resolves Yes if any 1m candle high reaches $160 between November 1, 2026, 00:00 and November 30, 2026, 23:59 ET.", "clobTokenIds": ["yb13_20", "nb13_20"]},
                {"id": "b13_pos_170", "question": "Will NVDA hit $170 by Nov 30, 2026?", "description": "Resolves Yes if any 1m candle high reaches $170 through 11:59 PM ET.", "clobTokenIds": ["yb13_21", "nb13_21"]},
            ],
        }
        rungs_b13 = bo.parse_hit_event(ev_b13, "NVDA", "MONTHLY", "nvda-hit-nov13")
        self.assertEqual([r.market_id for r in rungs_b13], ["b13_pos_oobe", "b13_pos_bet_full", "b13_pos_170"])
        rows_b13 = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.50 if r.strike == 150.0 else (0.35 if r.strike == 160.0 else 0.25),
                "ask_no": 0.55 if r.strike == 150.0 else 0.40,
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
            }
            for r in rungs_b13
        ]
        self.assertGreaterEqual(len(bo.detect_barrier_monotonicity_boxes(rows_b13, fee_rate=0.0, max_box_cost_net=0.995)), 2)

        ev_btc13 = {
            "id": "ev_btc13", "slug": "btc-hit-oct25", "title": "What price will Bitcoin hit on October 25?",
            "startDate": "2026-10-25T00:00:00Z", "endDate": "2026-10-25T23:59:59Z",
            "markets": [{"id": "btc_oct25", "question": "Will BTC hit $105,000 on October 25?", "description": "Resolves Yes if 1m candle high reaches $105,000 through 11:59 PM ET.", "clobTokenIds": ["yb13_o", "nb13_o"]}],
        }
        self.assertEqual([r.market_id for r in bo.parse_hit_event(ev_btc13, "BTC", "DAILY", "btc-hit-oct25")], ["btc_oct25"])
        tag13_evs = [
            {"id": "ev_g13", "slug": "googl-hit-price-monthly", "title": "What price will Alphabet (GOOGL) hit in November?", "tags": [{"slug": "hit-price"}], "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z", "markets": [{"id": "googl_180", "question": "Will GOOGL reach $180?", "groupItemTitle": "↑ $180", "clobTokenIds": ["yg13", "ng13"]}]},
            {"id": "ev_w13", "slug": "wti-hit-price-monthly", "title": "What price will WTI Crude Oil hit in November?", "tags": [{"slug": "hit-price"}], "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z", "markets": [{"id": "wti_80", "question": "Will WTI reach $80?", "groupItemTitle": "↑ $80", "clobTokenIds": ["yw13", "nw13"]}]},
        ]
        self.assertEqual([(r.asset, r.market_id) for r in r3.discover_hit_price_events_by_tag(tag13_evs)], [("GOOGL", "googl_180"), ("WTI", "wti_80")])

        # 2. V7_FRECHET_POLYTOPE_ARB (Explorer 4)
        ver_fr = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr = "Official Reuters settlement criteria."
        src_fr = "https://www.reuters.com"
        for lbl_fr, q_ab, d_ab, q_m, d_m in (
            ("SAME_EVENT_TOUCH_VS_CLOSE", "Will BTC hit $110,000 AND Fed cut 25bps?", "Official Reuters settlement criteria. 1m candle high.", "Will BTC hit $110,000?", "Official Reuters settlement criteria. 1m candle close."),
            ("SAME_EVENT_SPOT_VS_FDV", "Will TokenX reach $10B AND Fed cut 25bps?", "Official Reuters settlement criteria. FDV valuation.", "Will TokenX reach $10B?", "Official Reuters settlement criteria. Spot market cap."),
            ("ahead_of", "Will Team A win ahead of playoffs AND Fed cut 25bps?", desc_fr, "Will Fed cut 25bps?", desc_fr),
            ("due_to", "Will CPI fall due to oil drop AND Fed cut 25bps?", desc_fr, "Will Fed cut 25bps?", desc_fr),
            ("because_of", "Will CPI fall because of tariffs AND Fed cut 25bps?", desc_fr, "Will Fed cut 25bps?", desc_fr),
            ("first", "Will Team A score first AND Fed cut 25bps?", desc_fr, "Will Fed cut 25bps?", desc_fr),
            ("twice", "Will Fed cut 25bps twice AND CPI fall?", desc_fr, "Will CPI fall?", desc_fr),
            ("desc_scope_div", "Will Team A win AND Fed cut 25bps?", desc_fr + " Only if no overtime.", "Will Team A win?", desc_fr),
        ):
            m1 = _dc_replace(_mk_canon(mid=f"fr13_{lbl_fr}_ab", event_id="ev_fr13", q=q_ab, desc=d_ab, src=src_fr, yt=f"yf13_{lbl_fr}_ab", nt=f"nf13_{lbl_fr}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
            m2 = _dc_replace(_mk_canon(mid=f"fr13_{lbl_fr}_m", event_id="ev_fr13", q=q_m, desc=d_m, src=src_fr, yt=f"yf13_{lbl_fr}_m", nt=f"nf13_{lbl_fr}_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
            bk13 = {
                f"yf13_{lbl_fr}_ab": _mk_book(f"yf13_{lbl_fr}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf13_{lbl_fr}_ab": _mk_book(f"nf13_{lbl_fr}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf13_{lbl_fr}_m": _mk_book(f"yf13_{lbl_fr}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf13_{lbl_fr}_m": _mk_book(f"nf13_{lbl_fr}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1, m2], bk13, ver_fr, now_ts=now_s), [], lbl_fr)

        for pos_lbl, pq_ab, pd_ab, pq_m, pd_m in (
            ("pos_fdv", "Will TokenX reach $10B FDV AND Fed cut 25bps?", desc_fr + " Fully diluted valuation.", "Will TokenX reach $10B FDV?", desc_fr + " Fully diluted valuation."),
            ("pos_touch", "Will BTC hit $110,000 AND Fed cut 25bps?", desc_fr + " 1m candle high.", "Will BTC hit $110,000?", desc_fr + " 1m candle high."),
            ("pos_clause_b", "Will BTC hit $100k AND Fed cut 25bps?", desc_fr, "Will Fed cut 25bps?", desc_fr),
        ):
            mp1 = _dc_replace(_mk_canon(mid=f"fr13p_{pos_lbl}_ab", event_id="ev_fr13p", q=pq_ab, desc=pd_ab, src=src_fr, yt=f"yfp13_{pos_lbl}_ab", nt=f"nfp13_{pos_lbl}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
            mp2 = _dc_replace(_mk_canon(mid=f"fr13p_{pos_lbl}_m", event_id="ev_fr13p", q=pq_m, desc=pd_m, src=src_fr, yt=f"yfp13_{pos_lbl}_m", nt=f"nfp13_{pos_lbl}_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
            bkp13 = {
                f"yfp13_{pos_lbl}_ab": _mk_book(f"yfp13_{pos_lbl}_ab", mp1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nfp13_{pos_lbl}_ab": _mk_book(f"nfp13_{pos_lbl}_ab", mp1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yfp13_{pos_lbl}_m": _mk_book(f"yfp13_{pos_lbl}_m", mp2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nfp13_{pos_lbl}_m": _mk_book(f"nfp13_{pos_lbl}_m", mp2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(len(r3.extract_frechet_conjunction_candidates([mp1, mp2], bkp13, ver_fr, now_ts=now_s)), 1, pos_lbl)

        # 3. SYNTH_SPLIT_ROUTER (Explorer 4)
        def _mk_synth_plan(box_id: str, live_cap: float = 1.00, fr_d: float = 0.0):
            return {
                "_synth_route_plan": {
                    "box_id": box_id,
                    "plan": _SN(routed_box_unit_cost=0.95),
                    "q_int": 10,
                    "live_walk_cap": live_cap,
                    "direct_fallback_ok": False,
                    "uma_status": "active",
                    "uma_statuses": ("active",),
                    "legs": (
                        {"idx": 1, "side": "NO", "tok": "ta", "opp": "oa", "mkt": "m1", "cid": "c1", "fr": fr_d, "fe": 1.0, "bk": {"minimum_tick_size": "0.01"}, "opp_bk": {}, "nr": False, "lbl": "NO", "route": _SN(recommended_route="DIRECT_ASK", effective_unit_cost=0.05, target_worst_ask_px=0.05)},
                        {"idx": 2, "side": "YES", "tok": "tb", "opp": "ob", "mkt": "m2", "cid": "c2", "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "YES", "route": _SN(recommended_route="SYNTH_SPLIT_SELL", effective_unit_cost=0.90)},
                    ),
                }
            }

        unw_nan_uc = []
        ex_nan_uc = _SN(
            execute_v8_binary_synth_acquisition=lambda **kw: {"executed_synth": True, "shares": 10.0, "effective_unit_cost": float("nan"), "notional_usd": 9.0, "sell_order_id": "S_NAN_UC"},
            execute_snipe_order=lambda **kw: _SN(success=True, size=10.0, price=0.05, order_id="D_OK"),
            execute_unwind_order=lambda *a, **kw: unw_nan_uc.append(a[0] if a else kw.get("token_id")) or {"success": True, "matched_size": 10.0},
        )
        res_nan_uc = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_nan_uc), _mk_synth_plan("BOX_NAN_UC", live_cap=1.0, fr_d=0.0))
        self.assertFalse(res_nan_uc["success"])
        self.assertEqual(res_nan_uc["stage"], "SYNTH_INVALID_UNIT_COST")
        self.assertEqual(unw_nan_uc, ["tb"])

        unw_nan_px = []
        ex_nan_px = _SN(
            execute_v8_binary_synth_acquisition=lambda **kw: {"executed_synth": True, "shares": 10.0, "effective_unit_cost": 0.90, "notional_usd": 9.0, "sell_order_id": "S_OK"},
            execute_snipe_order=lambda **kw: _SN(success=True, size=10.0, price=float("nan"), order_id="D_NAN_PX"),
            execute_unwind_order=lambda *a, **kw: unw_nan_px.append(a[0] if a else kw.get("token_id")) or {"success": True, "matched_size": 10.0},
        )
        res_nan_px = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_nan_px), _mk_synth_plan("BOX_NAN_PX", live_cap=1.0, fr_d=0.0))
        self.assertFalse(res_nan_px["success"])
        self.assertEqual(res_nan_px["stage"], "SYNTH_DIRECT_LEG_ABORT:INVALID_PRICE")
        self.assertEqual(sorted(unw_nan_px), ["ta", "tb"])

        unw_nan_sz = []
        ex_nan_sz = _SN(
            execute_v8_binary_synth_acquisition=lambda **kw: {"executed_synth": True, "shares": 10.0, "effective_unit_cost": 0.90, "notional_usd": 9.0, "sell_order_id": "S_OK"},
            execute_snipe_order=lambda **kw: _SN(success=True, size=float("nan"), price=0.05, order_id="D_NAN_SZ"),
            execute_unwind_order=lambda *a, **kw: unw_nan_sz.append(a[0] if a else kw.get("token_id")) or {"success": True, "matched_size": 10.0},
        )
        res_nan_sz = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_nan_sz), _mk_synth_plan("BOX_NAN_SZ", live_cap=1.0, fr_d=0.0))
        self.assertFalse(res_nan_sz["success"])
        self.assertIn("SYNTH_DIRECT_LEG_ABORT", res_nan_sz["stage"])
        self.assertEqual(unw_nan_sz, ["tb"])

        ex_synth_ok = _SN(
            execute_v8_binary_synth_acquisition=lambda **kw: {"executed_synth": True, "shares": 10.0, "effective_unit_cost": 0.90, "notional_usd": 9.0, "sell_order_id": "S_POS"},
            execute_snipe_order=lambda **kw: _SN(success=True, size=10.0, price=0.05, order_id="D_POS"),
            execute_unwind_order=lambda *a, **kw: {"success": True, "matched_size": 10.0},
        )
        res_synth_pos = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_synth_ok), _mk_synth_plan("BOX_POS_1", live_cap=1.0, fr_d=0.0))
        self.assertTrue(res_synth_pos["success"])
        self.assertEqual(res_synth_pos["shares"], 10.0)

        # 4. GAS_CROSS_HORIZON_AND_LADDER_R0 (Explorer 5)
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_10_end = _dt(2026, 5, 10, 23, 59, 59, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g13 = {t: _mk_book(t, "g13", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg13_a", "ng13_a", "yg13_b", "ng13_b")}
        m_g13_base = _dc_replace(_mk_canon(mid="g13_base", event_id="ev_g13", q="Will US regular gas hit $3.50 in May 2026?", desc="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg13_a", nt="ng13_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")
        m_eu13 = _dc_replace(m_g13_base, market_id="g13_eu", event_id="ev_eu13", event_title="EU diesel May 2026", question="Will EU diesel hit 750 in May 2026?", description="Eurostat ARA diesel price in EUR per cubic meter in CET.", resolution_source="https://ec.europa.eu/eurostat", fee_rate_bps=0.0)

        scrape_calls_g13 = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls_g13.append(1)):
            for lbl_g13, ma13, mb13 in (
                (
                    "desc_daily_vs_monthly_avg",
                    _dc_replace(m_g13_base, market_id="g13_da", question="Will US regular gas be above $3.60 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Based on daily average."),
                    _dc_replace(m_g13_base, market_id="g13_ma", question="Will US regular gas be above $3.40 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Based on monthly average.", yes_token_id="yg13_b", no_token_id="ng13_b"),
                ),
                (
                    "desc_intraday_vs_settle_close",
                    _dc_replace(m_g13_base, market_id="g13_ih", question="Will US regular gas be above $3.60 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Intraday hits count."),
                    _dc_replace(m_g13_base, market_id="g13_sc", question="Will US regular gas be above $3.40 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Settlement close price.", yes_token_id="yg13_b", no_token_id="ng13_b"),
                ),
                (
                    "resolves_as_NO",
                    _dc_replace(m_g13_base, market_id="g13_rn1", question="Will US regular gas be $3.50 or higher in May 2026?"),
                    _dc_replace(m_g13_base, market_id="g13_rn2", question="Will US regular gas be above $3.50 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Note: $3.50 or higher resolves as NO.", yes_token_id="yg13_b", no_token_id="ng13_b"),
                ),
                (
                    "settles_NO",
                    _dc_replace(m_g13_base, market_id="g13_sn1", question="Will US regular gas be $3.50 or higher in May 2026?"),
                    _dc_replace(m_g13_base, market_id="g13_sn2", question="Will US regular gas be above $3.50 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Note: $3.50 or higher settles NO.", yes_token_id="yg13_b", no_token_id="ng13_b"),
                ),
                (
                    "is_a_NO_resolution",
                    _dc_replace(m_g13_base, market_id="g13_in1", question="Will US regular gas be $3.50 or higher in May 2026?"),
                    _dc_replace(m_g13_base, market_id="g13_in2", question="Will US regular gas be above $3.50 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Note: $3.50 or higher is a NO resolution.", yes_token_id="yg13_b", no_token_id="ng13_b"),
                ),
                (
                    "counts_as_No",
                    _dc_replace(m_g13_base, market_id="g13_cn1", question="Will US regular gas be $3.50 or higher in May 2026?"),
                    _dc_replace(m_g13_base, market_id="g13_cn2", question="Will US regular gas be above $3.50 in May 2026?", description="AAA national regular gasoline average via https://gasprices.aaa.com/ in ET. Note: $3.50 or higher counts as No.", yes_token_id="yg13_b", no_token_id="ng13_b"),
                ),
                (
                    "PLN_vs_SEK",
                    _dc_replace(m_eu13, market_id="g13_pln", question="Will EU diesel hit 750 in May 2026?", description="Eurostat ARA diesel price in PLN per liter in CET."),
                    _dc_replace(m_eu13, market_id="g13_sek", question="Will EU diesel hit 700 in May 2026?", description="Eurostat ARA diesel price in SEK per liter in CET.", yes_token_id="yg13_b", no_token_id="ng13_b"),
                ),
                (
                    "kg_vs_cubic_meter",
                    _dc_replace(m_eu13, market_id="g13_kg", question="Will EU diesel hit 750 in May 2026?", description="Eurostat ARA diesel price in EUR per kg in CET."),
                    _dc_replace(m_eu13, market_id="g13_m3", question="Will EU diesel hit 700 in May 2026?", description="Eurostat ARA diesel price in EUR per cubic meter in CET.", yes_token_id="yg13_b", no_token_id="ng13_b"),
                ),
            ):
                self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([ma13, mb13], bks_g13, verifier=ver_may, now_ts=now_may), [], lbl_g13)

            # Gas positive controls: POS_EU_DIESEL_BOTH_M3, POS_MT_TZ, POS_PROMO_*, REAL_PM_AAA_1..7
            m_m3_a = _dc_replace(m_eu13, market_id="g13_m3a", question="Will EU diesel hit 750 in May 2026?", description="Eurostat ARA diesel price in EUR per cubic meter in CET.")
            m_m3_b = _dc_replace(m_eu13, market_id="g13_m3b", question="Will EU diesel hit 700 in May 2026?", description="Eurostat ARA diesel price in EUR per m3 in CET.", yes_token_id="yg13_b", no_token_id="ng13_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_m3_a, m_m3_b], bks_g13, verifier=ver_may, now_ts=now_may)), 1, "POS_EU_DIESEL_BOTH_M3")

            m_mt_a = _dc_replace(m_g13_base, market_id="g13_mta", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in Mountain Time.")
            m_mt_b = _dc_replace(m_g13_base, market_id="g13_mtb", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in Mountain Time.", yes_token_id="yg13_b", no_token_id="ng13_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_mt_a, m_mt_b], bks_g13, verifier=ver_may, now_ts=now_may)), 1, "POS_MT_TZ")

            p_gte = macro._parse_gas_energy_contract(
                _dc_replace(m_g13_base, market_id="g13_pgte", question="Will US regular gas be above $3.50 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Resolves Yes if $3.50 or higher."),
                extract_auth_fn=dls.extract_resolution_authority_signature, extract_tz_fn=dls.extract_timezone_signature, extract_exc_fn=dls.extract_exception_clause_signature,
            )
            p_lte = macro._parse_gas_energy_contract(
                _dc_replace(m_g13_base, market_id="g13_plte", question="Will US regular gas be below $3.50 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Resolves Yes if $3.50 or lower."),
                extract_auth_fn=dls.extract_resolution_authority_signature, extract_tz_fn=dls.extract_timezone_signature, extract_exc_fn=dls.extract_exception_clause_signature,
            )
            p_sb = macro._parse_gas_energy_contract(
                _dc_replace(m_g13_base, market_id="g13_psb", question="Will US regular gas be below $3.50 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Strictly below $3.50."),
                extract_auth_fn=dls.extract_resolution_authority_signature, extract_tz_fn=dls.extract_timezone_signature, extract_exc_fn=dls.extract_exception_clause_signature,
            )
            self.assertEqual((p_gte.comp, p_lte.comp, p_sb.comp), ("GTE", "LTE", "LT"), "POS_PROMO_*")

            real_aaa13_mkts = []
            real_aaa13_bks = {}
            for idx_r, (r_q, r_st, r_en) in enumerate((
                ("Will US regular gas hit $3.90 in May 2026?", may_1_st, may_31_end),
                ("Will US regular gas hit $3.80 in May 2026?", may_1_st, may_31_end),
                ("Will US regular gas hit $3.70 in May 2026?", may_1_st, may_31_end),
                ("Will US regular gas hit $3.90 week of May 4, 2026?", _dt(2026, 5, 4, 0, 0, tzinfo=ny).timestamp(), may_10_end),
                ("Will US regular gas hit $3.80 week of May 4, 2026?", _dt(2026, 5, 4, 0, 0, tzinfo=ny).timestamp(), may_10_end),
                ("Will US regular gas hit $3.60 in May 2026?", may_1_st, may_31_end),
                ("Will US regular gas hit $3.50 in May 2026?", may_1_st, may_31_end),
            ), start=1):
                yt_r, nt_r = f"yra13_{idx_r}", f"nra13_{idx_r}"
                real_aaa13_mkts.append(_dc_replace(m_g13_base, market_id=f"REAL_PM_AAA_{idx_r}", question=r_q, start_ts=r_st, end_ts=r_en, yes_token_id=yt_r, no_token_id=nt_r))
                real_aaa13_bks[yt_r] = _mk_book(yt_r, f"REAL_PM_AAA_{idx_r}", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
                real_aaa13_bks[nt_r] = _mk_book(nt_r, f"REAL_PM_AAA_{idx_r}", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
            self.assertGreaterEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0(real_aaa13_mkts, real_aaa13_bks, verifier=ver_may, now_ts=now_may)), 5, "REAL_PM_AAA_1..7")
        self.assertEqual(scrape_calls_g13, [])

        # 5. parse_strike_contract / FAMILY_F / V7_MBKT (Explorer 6)
        desc_bin = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        for s_lbl, sq, sgl, sdesc in (
            ("not_included_lv", "Will BTC be between $80,000 and $85,000?", "", desc_bin + " $80,000 is not included."),
            ("excluded_lv", "Will BTC be between $80,000 and $85,000?", "", desc_bin + " $80,000 is excluded."),
            ("gl_range_vs_above", "Will BTC close above $85,000?", "$80,000-$85,000", desc_bin),
        ):
            self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid=f"s13_{s_lbl}", q=sq, group_title=sgl, desc=sdesc, yt="ys13b", nt="ns13b", end_ts=now_s + 86400.0)), s_lbl)

        for gt_lbl, gt_q, gt_desc in (
            ("dec_dot_split", "Will BTC close above $85,000?", desc_bin + " Note: $85,000 exact at 12.00 PM resolves NO."),
            ("is_a_no_res", "Will BTC close above $85,000?", desc_bin + " Note: $85,000 exact is a NO resolution."),
            ("counts_as_no", "Will BTC close above $85,000?", desc_bin + " Note: $85,000 exact counts as No."),
            ("strictly_sym_gt", "Will BTC close above $85,000?", desc_bin + " Strictly > $85,000; $85,000 or higher?"),
        ):
            c_gt = dls.parse_strike_contract(_mk_canon(mid=f"s13_{gt_lbl}", event_id="ev_s13", q=gt_q, desc=gt_desc, yt="ys13_1", nt="ns13_1", end_ts=now_s + 86400.0))
            self.assertIsNotNone(c_gt, gt_lbl)
            self.assertEqual(c_gt.comparator, "GT", gt_lbl)
            m_ge85 = _mk_canon(mid="s13_ge85", event_id="ev_s13", q="Will BTC close $85,000 or higher?", desc=desc_bin, yt="ys13_2", nt="ns13_2", end_ts=now_s + 86400.0)
            bks_f13 = {
                "ys13_1": _mk_book("ys13_1", f"s13_{gt_lbl}", [(0.40, 60.0)], now_ts=now_s), "ns13_1": _mk_book("ns13_1", f"s13_{gt_lbl}", [(0.70, 60.0)], now_ts=now_s),
                "ys13_2": _mk_book("ys13_2", "s13_ge85", [(0.70, 60.0)], now_ts=now_s), "ns13_2": _mk_book("ns13_2", "s13_ge85", [(0.40, 60.0)], now_ts=now_s),
            }
            opps_f13, _ = dls.detect_family_f_price_strike_ladders([_mk_canon(mid=f"s13_{gt_lbl}", event_id="ev_s13", q=gt_q, desc=gt_desc, yt="ys13_1", nt="ns13_1", end_ts=now_s + 86400.0), m_ge85], bks_f13, now_ts=now_s)
            self.assertEqual([o for o in opps_f13 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], gt_lbl)

        for pos_ex13 in ("excluding $85,000.", "$85,000 is excluded."):
            c_pe13 = dls.parse_strike_contract(_mk_canon(mid="s13_pe", q="Will BTC be between $80,000 and $85,000?", desc=f"{desc_bin} {pos_ex13}", yt="ys13p", nt="ns13p", end_ts=now_s + 86400.0))
            self.assertIsNotNone(c_pe13, pos_ex13)
            self.assertEqual((c_pe13.comparator, c_pe13.strike_low, c_pe13.strike_high, c_pe13.lower_inclusive, c_pe13.upper_inclusive), ("RANGE", 80000.0, 85000.0, True, False), pos_ex13)
        c_050 = dls.parse_strike_contract(_mk_canon(mid="s13_050", q="Will DOGE close above $0.50?", desc="Resolves per Binance DOGEUSDT 1m candle close at 12:00 PM ET. Resolves Yes if $0.50 or higher.", yt="ys13_050", nt="ns13_050", end_ts=now_s + 86400.0))
        self.assertIsNotNone(c_050)
        self.assertEqual((c_050.comparator, c_050.strike_low), ("GTE", 0.50))

        # 6. WX_HIGH_LOW_NEGRISK_CORRIDOR_R0 / extract_timezone_signature / _parse_local_weather_date (Explorer 6)
        def _mk_wx13(mid: str, q: str, *, gl: str = "", ev_t: str = "", src: str = "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees.", nr_gid: str = "nr_wx13", yt: str = "yw13_1", nt: str = "nw13_1") -> dls.CanonicalBinaryMarket:
            m = _mk_canon(mid=mid, event_id="ev_wx13", q=q, group_title=gl, desc=desc, src=src, neg_risk=True, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp())
            return _dc_replace(m, event_title=ev_t or q)

        for w_gt_lbl, w_gt_desc in (
            ("wx_1200_dot", "Resolves per Weather Underground KLGA. Note: 72°F exact at 12.00 PM resolves NO."),
            ("wx_res_as_no", "Resolves per Weather Underground KLGA. Note: 72°F exact resolves as NO."),
            ("W_ADV_H2C_FAR_60CHAR", "Resolves per Weather Underground KLGA. 72°F exact recorded at the official station sensor at any point before midnight resolves as NO."),
        ):
            pw_gt = dls.parse_weather_measurable_contract(_mk_wx13(f"wx13_{w_gt_lbl}", "Will KLGA highest temperature on May 20, 2026 be higher than 72°F?", desc=w_gt_desc))
            self.assertIsNotNone(pw_gt, w_gt_lbl)
            self.assertEqual(pw_gt.comparator, "GT", w_gt_lbl)

        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx13("wx13_excl_rng", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F", desc="Resolves per Weather Underground KLGA. Strictly below 61°F (61°F is excluded).")))

        m_tz_bst_utc = _mk_wx13("wx13_bst_utc", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F", desc="Resolves per Weather Underground KLGA in BST or UTC.")
        self.assertEqual(dls.extract_timezone_signature(m_tz_bst_utc)[0], "CONFLICTING_TZ_BST_UTC")

        bks_wx13 = {t: _mk_book(t, "wx13", [(0.35, 60.0)], now_ts=now_s) for t in ("yw13_1", "nw13_1", "yw13_2", "nw13_2")}
        m_wx_bst = _mk_wx13("wx13_bst", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F", desc="Resolves per Weather Underground KLGA in BST.", nr_gid="nr_wx13_a", yt="yw13_1", nt="nw13_1")
        m_wx_local = _mk_wx13("wx13_local", "Will KLGA lowest temperature on May 20, 2026 be 62-63°F?", gl="62-63°F", desc="Resolves per Weather Underground KLGA in local time.", nr_gid="nr_wx13_b", yt="yw13_2", nt="nw13_2")
        self.assertEqual([o for o in dls.detect_family_h_weather_measurable([m_wx_bst, m_wx_local], bks_wx13)[0] if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "BST_VS_LOCAL")

        m_wx_cn = _mk_wx13("wx13_cn", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F", desc="Resolves per Weather Underground KLGA in CST (China Standard Time).", nr_gid="nr_wx13_a", yt="yw13_1", nt="nw13_1")
        m_wx_ct = _mk_wx13("wx13_ct", "Will KLGA lowest temperature on May 20, 2026 be 62-63°F?", gl="62-63°F", desc="Resolves per Weather Underground KLGA in CT.", nr_gid="nr_wx13_b", yt="yw13_2", nt="nw13_2")
        self.assertEqual(dls.extract_timezone_signature(m_wx_cn)[0], "CST_CN")
        self.assertEqual(dls.extract_timezone_signature(m_wx_ct)[0], "CT")
        self.assertEqual([o for o in dls.detect_family_h_weather_measurable([m_wx_cn, m_wx_ct], bks_wx13)[0] if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "CST_CN_VS_CT")

        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx13("wx13_mo_vs_day", "Will KLGA highest temperature in May 2026 be 60-61°F?", gl="60-61°F", ev_t="KLGA Weather on May 20, 2026")))
        for bad_city in ("Fort Worth", "Gatwick", "Rome"):
            self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx13(f"wx13_{bad_city}", f"Will {bad_city} highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F")), bad_city)

        # Positive weather controls: W_POS_promo, W_POS_rng, 11-bucket KLGA NegRisk
        pw_pos_promo = dls.parse_weather_measurable_contract(_mk_wx13("wx13_pos_p", "Will KLGA highest temperature on May 20, 2026 be higher than 72°F?", desc="Resolves per Weather Underground KLGA. Resolves Yes if 72°F or higher. Resolves No otherwise."))
        self.assertIsNotNone(pw_pos_promo)
        self.assertEqual(pw_pos_promo.comparator, "GTE", "W_POS_promo")
        pw_pos_rng = dls.parse_weather_measurable_contract(_mk_wx13("wx13_pos_r", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F"))
        self.assertIsNotNone(pw_pos_rng)
        self.assertEqual((pw_pos_rng.comparator, pw_pos_rng.low_val, pw_pos_rng.high_val), ("RANGE", 60.0, 61.0), "W_POS_rng")

        klga13_mkts = []
        klga13_bks = {}
        for idx_k, (lo_k, hi_k) in enumerate(((58, 59), (60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_h, nt_h = f"y13h_{idx_k}", f"n13h_{idx_k}"
            klga13_mkts.append(_mk_wx13(f"k13_h_{idx_k}", f"Will KLGA highest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA High on May 20, 2026", nr_gid="nr_k13_hi", yt=yt_h, nt=nt_h))
            klga13_bks[yt_h] = _mk_book(yt_h, f"k13_h_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga13_bks[nt_h] = _mk_book(nt_h, f"k13_h_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        for idx_k, (lo_k, hi_k) in enumerate(((60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_l, nt_l = f"y13l_{idx_k}", f"n13l_{idx_k}"
            klga13_mkts.append(_mk_wx13(f"k13_l_{idx_k}", f"Will KLGA lowest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA Low on May 20, 2026", nr_gid="nr_k13_lo", yt=yt_l, nt=nt_l))
            klga13_bks[yt_l] = _mk_book(yt_l, f"k13_l_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga13_bks[nt_l] = _mk_book(nt_l, f"k13_l_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        opps_k13, _ = dls.detect_family_h_weather_measurable(klga13_mkts, klga13_bks)
        self.assertGreaterEqual(len([o for o in opps_k13 if o.proof.opportunity_class == "CLASS_B" and o.proof.min_state_net_payoff_usd > 0]), 10, "KLGA_11BKT_NEGRISK_13")

    def test_34_iter14_canonical_grammar_hardening(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt
        from types import SimpleNamespace as _SN

        ny = macro.NY_TZ
        now_s = time.time()

        # 1. B3_BARRIER_MONO_BOX (Iter 14)
        ev_b14_nov15 = {
            "id": "ev_b14_nov15",
            "slug": "nvda-hit-nov15",
            "title": "What price will NVDA hit in November?",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-15T23:59:59Z",
            "markets": [
                {
                    "id": "m_no_nov15_eom_desc",
                    "question": "Will NVDA hit $130?",
                    "description": "Resolves Yes if any 1m candle high reaches $130 before the end of November.",
                    "clobTokenIds": ["yb14_n15", "nb14_n15"],
                }
            ],
        }
        self.assertEqual(bo.parse_hit_event(ev_b14_nov15, "NVDA", "MONTHLY", "nvda-hit-nov15"), [], "m_no_nov15_eom_desc")

        ev_b14 = {
            "id": "ev_b14",
            "slug": "nvda-hit-nov14",
            "title": "What price will NVDA hit in November?",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "b14_never", "question": "Will NVDA hit $131 in November?", "description": "Resolves Yes if 1m candle high reaches $131 and never drops below $100.", "clobTokenIds": ["yb14_1", "nb14_1"]},
                {"id": "b14_doesnot", "question": "Will NVDA hit $132 in November?", "description": "Resolves Yes if 1m candle high reaches $132 and does not touch $100.", "clobTokenIds": ["yb14_2", "nb14_2"]},
                {"id": "b14_stays", "question": "Will NVDA hit $133 in November?", "description": "Resolves Yes if 1m candle stays above $133.", "clobTokenIds": ["yb14_3", "nb14_3"]},
                {"id": "b14_remains", "question": "Will NVDA hit $134 in November?", "description": "Resolves Yes if 1m candle remains above $134.", "clobTokenIds": ["yb14_4", "nb14_4"]},
                {"id": "b14_onlyif", "question": "Will NVDA hit $135 in November?", "description": "Resolves Yes if 1m candle high reaches $135 only if volume > 1M.", "clobTokenIds": ["yb14_5", "nb14_5"]},
                {"id": "b14_provided", "question": "Will NVDA hit $136 in November?", "description": "Resolves Yes if 1m candle high reaches $136, provided that earnings beat.", "clobTokenIds": ["yb14_6", "nb14_6"]},
                {"id": "b14_contingent", "question": "Will NVDA hit $137 in November?", "description": "Resolves Yes if 1m candle high reaches $137, contingent on Fed pause.", "clobTokenIds": ["yb14_7", "nb14_7"]},
                {"id": "b14_subject", "question": "Will NVDA hit $138 in November?", "description": "Resolves Yes if 1m candle high reaches $138, subject to official close.", "clobTokenIds": ["yb14_8", "nb14_8"]},
                {"id": "b14_paren", "question": "Will NVDA hit $139 in November?", "description": "Resolves Yes if 1m candle high reaches $139 (does not apply to after-hours).", "clobTokenIds": ["yb14_9", "nb14_9"]},
                {"id": "b14_pit_2359", "question": "Will NVDA hit $140 in November?", "description": "Resolves Yes if NVDA is above $140 at 23:59 on Nov 30.", "clobTokenIds": ["yb14_10", "nb14_10"]},
                {"id": "b3_partial_mo", "question": "Will NVDA hit $141 in November?", "startDate": "2026-11-10T00:00:00Z", "description": "Resolves Yes if 1m candle high reaches $141 in November.", "clobTokenIds": ["yb14_11", "nb14_11"]},
                {"id": "b14_dot_1600", "question": "Will NVDA hit $142 by 16.00 ET in November?", "description": "Resolves Yes if 1m candle high reaches $142.", "clobTokenIds": ["yb14_12", "nb14_12"]},
                {"id": "b14_desc_1600", "question": "Will NVDA hit $143 in November?", "description": "Resolves Yes if 1m candle high reaches $143 by 16.00 ET.", "clobTokenIds": ["yb14_13", "nb14_13"]},
                {"id": "pos_oobe", "question": "Will NVDA hit $150 on or before Nov 30, 2026?", "description": "Resolves Yes if any 1m candle high reaches $150 before the end of November in ET.", "clobTokenIds": ["yb14_p1", "nb14_p1"]},
                {"id": "pos_bet_full", "question": "Will NVDA hit $160 in November?", "description": "Resolves Yes if any 1m candle high reaches $160 between November 1, 2026, 00:00 and November 30, 2026, 23:59 ET.", "clobTokenIds": ["yb14_p2", "nb14_p2"]},
                {"id": "pos_170", "question": "Will NVDA hit $170 by Nov 30, 2026?", "description": "Resolves Yes if any 1m candle high reaches $170 through 23.59 ET.", "clobTokenIds": ["yb14_p3", "nb14_p3"]},
            ],
        }
        rungs_b14 = bo.parse_hit_event(ev_b14, "NVDA", "MONTHLY", "nvda-hit-nov14")
        self.assertEqual([r.market_id for r in rungs_b14], ["pos_oobe", "pos_bet_full", "pos_170"])
        rows_b14 = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.55 if r.strike == 150.0 else (0.52 if r.strike == 160.0 else 0.25),
                "ask_no": 0.55 if r.strike == 150.0 else (0.40 if r.strike == 160.0 else 0.42),
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
                "tz_tag": getattr(r, "tz_tag", "UNSPECIFIED"),
            }
            for r in rungs_b14
        ]
        self.assertGreaterEqual(len(bo.detect_barrier_monotonicity_boxes(rows_b14, fee_rate=0.0, max_box_cost_net=0.995)), 2)

        ev_b14_tz = {
            "id": "ev_b14_tz",
            "slug": "btc-hit-tz",
            "title": "What price will BTC hit in November?",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "markets": [
                {"id": "tz_utc", "question": "Will BTC hit $100,000 in November?", "description": "Resolves Yes if any 1m candle high reaches $100,000 through 23.59 UTC.", "clobTokenIds": ["ytz1", "ntz1"]},
                {"id": "tz_utc1", "question": "Will BTC hit $120,000 in November?", "description": "Resolves Yes if any 1m candle high reaches $120,000 through 23.59 UTC+01:00.", "clobTokenIds": ["ytz2", "ntz2"]},
            ],
        }
        rungs_tz14 = bo.parse_hit_event(ev_b14_tz, "BTC", "MONTHLY", "btc-hit-tz")
        self.assertEqual(len(rungs_tz14), 2)
        self.assertNotEqual(rungs_tz14[0].tz_tag, rungs_tz14[1].tz_tag)
        rows_tz14 = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.40, "ask_no": 0.40, "start_ts": r.start_ts, "end_ts": r.end_ts,
                "cancel_rule_tag": r.cancel_rule_tag, "tz_tag": getattr(r, "tz_tag", "UNSPECIFIED"),
            }
            for r in rungs_tz14
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_tz14, fee_rate=0.0, max_box_cost_net=0.995), [], "B3_UTC_vs_UTC+01:00")
        a124_src = (REPO_ROOT / "src" / "polymarket_research" / "alpha_124_shadow_daemon.py").read_text(encoding="utf-8")
        self.assertIn('"tz_tag": getattr(r, "tz_tag", "UNSPECIFIED")', a124_src)

        # 2. V7_FRECHET_POLYTOPE_ARB (Iter 14)
        ver_fr = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr = "Official Reuters settlement criteria."
        src_fr = "https://www.reuters.com"
        for lbl_fr, q_ab, d_ab, q_m, d_m in (
            ("desc_deadlines", "Will BTC hit $110,000 AND Fed cut 25bps?", desc_fr + " Resolves Yes if settled by Nov 15.", "Will BTC hit $110,000?", desc_fr + " Resolves Yes if settled by Nov 30."),
            ("desc_between", "Will BTC hit $110,000 AND Fed cut 25bps?", desc_fr + " Between Nov 1 and Nov 15.", "Will BTC hit $110,000?", desc_fr + " Between Nov 1 and Nov 30."),
            ("desc_if_trigger", "Will BTC hit $110,000 AND Fed cut 25bps?", desc_fr + " Applies if CPI prints above 3%.", "Will BTC hit $110,000?", desc_fr),
            ("desc_or_if_trigger", "Will BTC hit $110,000 AND Fed cut 25bps?", desc_fr + " Resolves Yes if hit or if ETH hits $5,000.", "Will BTC hit $110,000?", desc_fr),
            ("desc_neg_count", "Will Fed cut 25bps AND CPI fall?", desc_fr + " Emergency intermeeting cuts do not count.", "Will Fed cut 25bps?", desc_fr),
            ("desc_ineligible", "Will Fed cut 25bps AND CPI fall?", desc_fr + " A 25bps cut is ineligible.", "Will Fed cut 25bps?", desc_fr),
            ("desc_paren_excl", "Will Fed cut 25bps AND CPI fall?", desc_fr + " (excluding emergency cuts).", "Will Fed cut 25bps?", desc_fr),
            ("tvl_vs_spot", "Will ProtocolX reach $10B AND Fed cut 25bps?", desc_fr + " Measured by TVL.", "Will ProtocolX reach $10B?", desc_fr + " Measured by Spot price."),
            ("post_yoy", "Will CPI rise YoY AND Fed hike?", desc_fr, "Will CPI rise?", desc_fr),
            ("post_sa", "Will CPI rise seasonally adjusted AND Fed hike?", desc_fr, "Will CPI rise?", desc_fr),
            ("post_unadj", "Will CPI rise unadjusted AND Fed hike?", desc_fr, "Will CPI rise?", desc_fr),
            ("post_nominal", "Will GDP rise nominal AND Fed hike?", desc_fr, "Will GDP rise?", desc_fr),
            ("post_real", "Will GDP rise real AND Fed hike?", desc_fr, "Will GDP rise?", desc_fr),
            ("post_again", "Will BTC hit $100k again AND Fed hike?", desc_fr, "Will BTC hit $100k?", desc_fr),
            ("post_anymore", "Will rates stay high anymore AND Fed hike?", desc_fr, "Will rates stay high?", desc_fr),
            ("post_already", "Will Fed cut 25bps already AND CPI fall?", desc_fr, "Will Fed cut 25bps?", desc_fr),
        ):
            m1 = _dc_replace(_mk_canon(mid=f"fr14_{lbl_fr}_ab", event_id="ev_fr14", q=q_ab, desc=d_ab, src=src_fr, yt=f"yf14_{lbl_fr}_ab", nt=f"nf14_{lbl_fr}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
            m2 = _dc_replace(_mk_canon(mid=f"fr14_{lbl_fr}_m", event_id="ev_fr14", q=q_m, desc=d_m, src=src_fr, yt=f"yf14_{lbl_fr}_m", nt=f"nf14_{lbl_fr}_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
            bk14 = {
                f"yf14_{lbl_fr}_ab": _mk_book(f"yf14_{lbl_fr}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf14_{lbl_fr}_ab": _mk_book(f"nf14_{lbl_fr}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf14_{lbl_fr}_m": _mk_book(f"yf14_{lbl_fr}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf14_{lbl_fr}_m": _mk_book(f"nf14_{lbl_fr}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1, m2], bk14, ver_fr, now_ts=now_s), [], lbl_fr)

        for pos_lbl, pq_ab, pd_ab, pq_m, pd_m in (
            ("pos_fdv", "Will TokenX reach $10B FDV AND Fed cut 25bps?", desc_fr + " Fully diluted valuation.", "Will TokenX reach $10B FDV?", desc_fr + " Fully diluted valuation."),
            ("pos_touch", "Will BTC hit $110,000 AND Fed cut 25bps?", desc_fr + " 1m candle high.", "Will BTC hit $110,000?", desc_fr + " 1m candle high."),
            ("pos_clause_b", "Will BTC hit $100k AND Fed cut 25bps?", desc_fr, "Will Fed cut 25bps?", desc_fr),
        ):
            mp1 = _dc_replace(_mk_canon(mid=f"fr14p_{pos_lbl}_ab", event_id="ev_fr14p", q=pq_ab, desc=pd_ab, src=src_fr, yt=f"yfp14_{pos_lbl}_ab", nt=f"nfp14_{pos_lbl}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
            mp2 = _dc_replace(_mk_canon(mid=f"fr14p_{pos_lbl}_m", event_id="ev_fr14p", q=pq_m, desc=pd_m, src=src_fr, yt=f"yfp14_{pos_lbl}_m", nt=f"nfp14_{pos_lbl}_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
            bkp14 = {
                f"yfp14_{pos_lbl}_ab": _mk_book(f"yfp14_{pos_lbl}_ab", mp1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nfp14_{pos_lbl}_ab": _mk_book(f"nfp14_{pos_lbl}_ab", mp1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yfp14_{pos_lbl}_m": _mk_book(f"yfp14_{pos_lbl}_m", mp2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nfp14_{pos_lbl}_m": _mk_book(f"nfp14_{pos_lbl}_m", mp2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(len(r3.extract_frechet_conjunction_candidates([mp1, mp2], bkp14, ver_fr, now_ts=now_s)), 1, pos_lbl)

        # 3. SYNTH_SPLIT_ROUTER both-legs SYNTH_SPLIT_SELL overcap (Iter 14)
        def _mk_both_synth_plan(box_id: str, live_cap: float):
            return {
                "_synth_route_plan": {
                    "box_id": box_id,
                    "plan": _SN(routed_box_unit_cost=0.95),
                    "q_int": 10,
                    "live_walk_cap": live_cap,
                    "direct_fallback_ok": False,
                    "uma_status": "active",
                    "uma_statuses": ("active",),
                    "legs": (
                        {"idx": 1, "side": "NO", "tok": "ta", "opp": "oa", "mkt": "m1", "cid": "c1", "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "NO", "route": _SN(recommended_route="SYNTH_SPLIT_SELL", effective_unit_cost=0.45)},
                        {"idx": 2, "side": "YES", "tok": "tb", "opp": "ob", "mkt": "m2", "cid": "c2", "fr": 0.0, "fe": 1.0, "bk": {}, "opp_bk": {}, "nr": False, "lbl": "YES", "route": _SN(recommended_route="SYNTH_SPLIT_SELL", effective_unit_cost=0.50)},
                    ),
                }
            }

        unw_both = []
        costs_over = iter([0.52, 0.51])
        ex_both_over = _SN(
            execute_v8_binary_synth_acquisition=lambda **kw: {"executed_synth": True, "shares": 10.0, "effective_unit_cost": next(costs_over), "notional_usd": 5.1, "sell_order_id": "S_OVER"},
            execute_snipe_order=lambda **kw: _SN(success=False, size=0.0, price=0.0, order_id=""),
            execute_unwind_order=lambda *a, **kw: unw_both.append(a[0] if a else kw.get("token_id")) or {"success": True, "matched_size": 10.0},
        )
        res_both_over = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_both_over), _mk_both_synth_plan("BOX_BOTH_OVER", live_cap=0.99))
        self.assertFalse(res_both_over["success"])
        self.assertEqual(res_both_over["stage"], "SYNTH_BOX_OVERCAP")
        self.assertEqual(sorted(unw_both), ["ta", "tb"])

        costs_ok = iter([0.45, 0.50])
        ex_both_ok = _SN(
            execute_v8_binary_synth_acquisition=lambda **kw: {"executed_synth": True, "shares": 10.0, "effective_unit_cost": next(costs_ok), "notional_usd": 4.7, "sell_order_id": "S_OK"},
            execute_snipe_order=lambda **kw: _SN(success=False, size=0.0, price=0.0, order_id=""),
            execute_unwind_order=lambda *a, **kw: {"success": True, "matched_size": 10.0},
        )
        res_both_ok = rp.execute_d1_box_with_synth_split_router(_SN(executor=ex_both_ok), _mk_both_synth_plan("BOX_BOTH_OK", live_cap=0.99))
        self.assertTrue(res_both_ok["success"])
        self.assertEqual(res_both_ok["shares"], 10.0)

        # 4. GAS_CROSS_HORIZON_AND_LADDER_R0 (Iter 14)
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g14 = {t: _mk_book(t, "g14", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg14_a", "ng14_a", "yg14_b", "ng14_b")}
        m_g14_base = _dc_replace(_mk_canon(mid="g14_base", event_id="ev_g14", q="Will US regular gas hit $3.50 in May 2026?", desc="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg14_a", nt="ng14_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")
        m_eu14 = _dc_replace(m_g14_base, market_id="g14_eu", event_id="ev_eu14", event_title="EU diesel May 2026", question="Will EU diesel hit 750 in May 2026?", description="Eurostat ARA diesel price in EUR per liter in CET.", resolution_source="https://ec.europa.eu/eurostat", fee_rate_bps=0.0)

        scrape_calls_g14 = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls_g14.append(1)):
            for lbl_g14, ma14, mb14 in (
                (
                    "paren_resolves_no_if_exact",
                    _dc_replace(m_g14_base, market_id="g14_pn1", question="Will US regular gas be $3.50 or higher in May 2026?"),
                    _dc_replace(m_g14_base, market_id="g14_pn2", question="Will US regular gas be above $3.50 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Note: $3.50 or higher (resolves NO if exact $3.50).", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "utc8_vs_utc_minus4",
                    _dc_replace(m_g14_base, market_id="g14_u8", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in UTC+8."),
                    _dc_replace(m_g14_base, market_id="g14_um4", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in UTC-4.", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "gmt2_vs_gmt_minus5",
                    _dc_replace(m_g14_base, market_id="g14_g2", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in GMT+2."),
                    _dc_replace(m_g14_base, market_id="g14_gm5", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in GMT-5.", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "slash_100_liters",
                    _dc_replace(m_eu14, market_id="g14_100l", question="Will EU diesel hit 750 in May 2026?", description="Eurostat ARA diesel price in EUR / 100 liters in CET."),
                    _dc_replace(m_eu14, market_id="g14_1l", question="Will EU diesel hit 700 in May 2026?", description="Eurostat ARA diesel price in EUR / liter in CET.", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "per_1000_liters",
                    _dc_replace(m_eu14, market_id="g14_1000l", question="Will EU diesel hit 750 in May 2026?", description="Eurostat ARA diesel price in EUR per 1000 liters in CET."),
                    _dc_replace(m_eu14, market_id="g14_1l2", question="Will EU diesel hit 700 in May 2026?", description="Eurostat ARA diesel price in EUR per liter in CET.", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "desc_subwindow",
                    _dc_replace(m_g14_base, market_id="g14_sw1", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Evaluated from May 1 to May 15."),
                    _dc_replace(m_g14_base, market_id="g14_sw2", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "desc_cond_unless",
                    _dc_replace(m_g14_base, market_id="g14_cu", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Unless OPEC cuts."),
                    _dc_replace(m_g14_base, market_id="g14_cu2", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "desc_cond_only_if",
                    _dc_replace(m_g14_base, market_id="g14_coi", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Only if refinery halts."),
                    _dc_replace(m_g14_base, market_id="g14_coi2", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "desc_cond_or_if",
                    _dc_replace(m_g14_base, market_id="g14_cor", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Or if Brent tops $90."),
                    _dc_replace(m_g14_base, market_id="g14_cor2", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "rolling_7day_vs_30day",
                    _dc_replace(m_g14_base, market_id="g14_7d", question="Will US regular gas be above $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. 7-day rolling average."),
                    _dc_replace(m_g14_base, market_id="g14_30d", question="Will US regular gas be above $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. 30-day rolling average.", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "gte_strictly_gt",
                    _dc_replace(m_g14_base, market_id="g14_gs1", question="Will US regular gas be $3.50 or higher in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Strictly > $3.50."),
                    _dc_replace(m_g14_base, market_id="g14_gs2", question="Will US regular gas be $3.50 or higher in May 2026?", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "gte_excluded",
                    _dc_replace(m_g14_base, market_id="g14_ge1", question="Will US regular gas be $3.50 or higher in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. $3.50 is excluded."),
                    _dc_replace(m_g14_base, market_id="g14_ge2", question="Will US regular gas be $3.50 or higher in May 2026?", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "gte_settled_as_no",
                    _dc_replace(m_g14_base, market_id="g14_gn1", question="Will US regular gas be $3.50 or higher in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Exact $3.50 will be settled as NO."),
                    _dc_replace(m_g14_base, market_id="g14_gn2", question="Will US regular gas be $3.50 or higher in May 2026?", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "gte_colon_no",
                    _dc_replace(m_g14_base, market_id="g14_gc1", question="Will US regular gas be $3.50 or higher in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Exact $3.50: NO."),
                    _dc_replace(m_g14_base, market_id="g14_gc2", question="Will US regular gas be $3.50 or higher in May 2026?", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
                (
                    "gte_arrow_no",
                    _dc_replace(m_g14_base, market_id="g14_ga1", question="Will US regular gas be $3.50 or higher in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Exact $3.50 -> NO."),
                    _dc_replace(m_g14_base, market_id="g14_ga2", question="Will US regular gas be $3.50 or higher in May 2026?", yes_token_id="yg14_b", no_token_id="ng14_b"),
                ),
            ):
                self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([ma14, mb14], bks_g14, verifier=ver_may, now_ts=now_may), [], lbl_g14)

            for lbl_gt_ok, d_gt_ok in (
                ("settled_as_NO", "AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Exact $3.50 settled as NO."),
                ("colon_NO", "AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Exact $3.50: NO."),
                ("arrow_NO", "AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Exact $3.50 -> NO."),
            ):
                pg_gt = macro._parse_gas_energy_contract(
                    _dc_replace(m_g14_base, market_id=f"g14_ok_{lbl_gt_ok}", question="Will US regular gas be above $3.50 in May 2026?", description=d_gt_ok),
                    extract_auth_fn=dls.extract_resolution_authority_signature, extract_tz_fn=dls.extract_timezone_signature, extract_exc_fn=dls.extract_exception_clause_signature,
                )
                self.assertIsNotNone(pg_gt, lbl_gt_ok)
                self.assertEqual(pg_gt.comp, "GT", lbl_gt_ok)

            # Gas positive controls: UTC+8 vs UTC+08:00 and "in EUR per mt"
            m_u8_a = _dc_replace(m_g14_base, market_id="g14_u8a", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in UTC+8.")
            m_u8_b = _dc_replace(m_g14_base, market_id="g14_u8b", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in UTC+08:00.", yes_token_id="yg14_b", no_token_id="ng14_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_u8_a, m_u8_b], bks_g14, verifier=ver_may, now_ts=now_may)), 1, "POS_UTC+8_VS_UTC+08:00")

            m_eur_a = _dc_replace(m_eu14, market_id="g14_eura", question="Will EU diesel hit 750 in May 2026?", description="Eurostat ARA diesel price in EUR per mt in CET.")
            m_eur_b = _dc_replace(m_eu14, market_id="g14_eurb", question="Will EU diesel hit 700 in May 2026?", description="Eurostat ARA diesel price in EUR/mt in CET.", yes_token_id="yg14_b", no_token_id="ng14_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_eur_a, m_eur_b], bks_g14, verifier=ver_may, now_ts=now_may)), 1, "POS_EUR_PER_MT")
        self.assertEqual(scrape_calls_g14, [])

        # 5. parse_strike_contract / FAMILY_F (Iter 14)
        desc_bin14 = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        for gt_lbl14, gt_desc14 in (
            ("multi_sent_however", desc_bin14 + " Resolves Yes if $85,000 or higher. However, $85,000 exact resolves NO."),
            ("paren_exact_no", desc_bin14 + " ($85,000 exact resolves NO). Resolves Yes if $85,000 or higher."),
            ("settled_as_no", desc_bin14 + " Note: $85,000 exact settled as NO."),
            ("colon_no", desc_bin14 + " Note: $85,000 exact: NO."),
            ("arrow_no", desc_bin14 + " Note: $85,000 exact -> NO."),
        ):
            c_gt14 = dls.parse_strike_contract(_mk_canon(mid=f"s14_{gt_lbl14}", event_id="ev_s14", q="Will BTC close above $85,000?", desc=gt_desc14, yt="ys14_1", nt="ns14_1", end_ts=now_s + 86400.0))
            self.assertIsNotNone(c_gt14, gt_lbl14)
            self.assertEqual(c_gt14.comparator, "GT", gt_lbl14)
            m_ge85_14 = _mk_canon(mid="s14_ge85", event_id="ev_s14", q="Will BTC close $85,000 or higher?", desc=desc_bin14, yt="ys14_2", nt="ns14_2", end_ts=now_s + 86400.0)
            bks_f14 = {
                "ys14_1": _mk_book("ys14_1", f"s14_{gt_lbl14}", [(0.40, 60.0)], now_ts=now_s), "ns14_1": _mk_book("ns14_1", f"s14_{gt_lbl14}", [(0.70, 60.0)], now_ts=now_s),
                "ys14_2": _mk_book("ys14_2", "s14_ge85", [(0.70, 60.0)], now_ts=now_s), "ns14_2": _mk_book("ns14_2", "s14_ge85", [(0.40, 60.0)], now_ts=now_s),
            }
            opps_f14, _ = dls.detect_family_f_price_strike_ladders([_mk_canon(mid=f"s14_{gt_lbl14}", event_id="ev_s14", q="Will BTC close above $85,000?", desc=gt_desc14, yt="ys14_1", nt="ns14_1", end_ts=now_s + 86400.0), m_ge85_14], bks_f14, now_ts=now_s)
            self.assertEqual([o for o in opps_f14 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], gt_lbl14)

        self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid="s14_gte_strict", q="Will BTC close $85,000 or higher?", desc=desc_bin14 + " Strictly > $85,000.", yt="ys14a", nt="ns14a", end_ts=now_s + 86400.0)), "GTE_strict")
        self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid="s14_not_fail", q="Will BTC not fail to close above $85,000?", desc=desc_bin14, yt="ys14b", nt="ns14b", end_ts=now_s + 86400.0)), "not_fail_to")
        self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid="s14_doge_excl", q="Will DOGE close between $0.50 and $0.60?", desc="Resolves per Binance DOGEUSDT 1m candle close at 12:00 PM ET. $0.5 is excluded.", yt="ys14c", nt="ns14c", end_ts=now_s + 86400.0)), "DOGE_0.5_excl")

        # F.1 UNSPECIFIED vs ET -> 0 CLASS_A/B
        m_f1_unspec = _mk_canon(mid="f14_unspec", event_id="ev_f14_tz", q="Will BTC close above $85,000?", desc="Resolves per Binance BTCUSDT 1m candle close.", yt="yf1_u", nt="nf1_u", end_ts=now_s + 86400.0)
        m_f1_et = _mk_canon(mid="f14_et", event_id="ev_f14_tz", q="Will BTC close above $80,000?", desc=desc_bin14, yt="yf1_e", nt="nf1_e", end_ts=now_s + 86400.0)
        bks_f1_tz = {
            "yf1_u": _mk_book("yf1_u", "f14_unspec", [(0.45, 60.0)], now_ts=now_s), "nf1_u": _mk_book("nf1_u", "f14_unspec", [(0.55, 60.0)], now_ts=now_s),
            "yf1_e": _mk_book("yf1_e", "f14_et", [(0.40, 60.0)], now_ts=now_s), "nf1_e": _mk_book("nf1_e", "f14_et", [(0.62, 60.0)], now_ts=now_s),
        }
        opps_f1_tz, _ = dls.detect_family_f_price_strike_ladders([m_f1_unspec, m_f1_et], bks_f1_tz, now_ts=now_s)
        self.assertEqual([o for o in opps_f1_tz if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "F1_UNSPECIFIED_VS_ET")

        # F.4 cross-event 50_50, cross-group NEGRISK_NO, and CANCEL_RESOLVES_YES -> 0 CLASS_A/B
        def _f4_triad(prefix: str, ev_rg: str, ev_tail: str, ev_base: str, nr: bool, gid_rg: str, gid_tail: str, gid_base: str, desc_rg: str = "", desc_tl: str = "", desc_bs: str = ""):
            m_rg = _mk_canon(mid=f"{prefix}_rg", event_id=ev_rg, q="Will BTC close between $80,000 and $85,000?", desc=desc_bin14 + " $85,000 is excluded. " + desc_rg, neg_risk=nr, nr_gid=gid_rg, yt=f"y_{prefix}_rg", nt=f"n_{prefix}_rg", end_ts=now_s + 86400.0)
            m_tl = _mk_canon(mid=f"{prefix}_tl", event_id=ev_tail, q="Will BTC close $85,000 or higher?", desc=desc_bin14 + " " + desc_tl, neg_risk=nr, nr_gid=gid_tail, yt=f"y_{prefix}_tl", nt=f"n_{prefix}_tl", end_ts=now_s + 86400.0)
            m_bs = _mk_canon(mid=f"{prefix}_bs", event_id=ev_base, q="Will BTC close $80,000 or higher?", desc=desc_bin14 + " " + desc_bs, neg_risk=nr, nr_gid=gid_base, yt=f"y_{prefix}_bs", nt=f"n_{prefix}_bs", end_ts=now_s + 86400.0)
            bks = {
                f"y_{prefix}_rg": _mk_book(f"y_{prefix}_rg", m_rg.market_id, [(0.25, 60.0)], now_ts=now_s), f"n_{prefix}_rg": _mk_book(f"n_{prefix}_rg", m_rg.market_id, [(0.75, 60.0)], now_ts=now_s),
                f"y_{prefix}_tl": _mk_book(f"y_{prefix}_tl", m_tl.market_id, [(0.30, 60.0)], now_ts=now_s), f"n_{prefix}_tl": _mk_book(f"n_{prefix}_tl", m_tl.market_id, [(0.70, 60.0)], now_ts=now_s),
                f"y_{prefix}_bs": _mk_book(f"y_{prefix}_bs", m_bs.market_id, [(0.65, 60.0)], now_ts=now_s), f"n_{prefix}_bs": _mk_book(f"n_{prefix}_bs", m_bs.market_id, [(0.35, 60.0)], now_ts=now_s),
            }
            return [m_rg, m_tl, m_bs], bks

        for f4_lbl, f4_args in (
            ("f4_cross_ev_5050", ("ev_f4a", "ev_f4b", "ev_f4c", False, "", "", "", "", "", "")),
            ("f4_cross_grp_nr", ("ev_f4nr", "ev_f4nr", "ev_f4nr", True, "gid_1", "gid_2", "gid_3", "", "", "")),
            ("f4_cancel_yes_bs", ("ev_f4cy", "ev_f4cy", "ev_f4cy", False, "", "", "", "", "", "If canceled, resolves Yes.")),
            ("f4_cancel_yes_cross_ev", ("ev_f4cy1", "ev_f4cy2", "ev_f4cy3", False, "", "", "", "If canceled, resolves Yes.", "If canceled, resolves Yes.", "If canceled, resolves Yes.")),
        ):
            mkts_f4, bks_f4 = _f4_triad(f4_lbl, *f4_args)
            opps_f4, _ = dls.detect_family_f_price_strike_ladders(mkts_f4, bks_f4, now_ts=now_s)
            self.assertEqual([o for o in opps_f4 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f4_lbl)

        # Positive Strike controls
        c_st_below = dls.parse_strike_contract(_mk_canon(mid="s14_pos_below", q="Will BTC close above $85,000?", desc=desc_bin14 + " Resolves Yes if $85,000 or higher. Below $85,000 resolves NO.", yt="ys14_pb", nt="ns14_pb", end_ts=now_s + 86400.0))
        self.assertEqual(c_st_below.comparator, "GTE", "ST_valid_below_no")
        c_st_ge = dls.parse_strike_contract(_mk_canon(mid="s14_pos_ge", q="Will BTC close $85,000 or higher?", desc=desc_bin14, yt="ys14_pg", nt="ns14_pg", end_ts=now_s + 86400.0))
        self.assertEqual(c_st_ge.comparator, "GTE", "st_ge")
        mkts_f4_ok, bks_f4_ok = _f4_triad("f4_ok", "ev_f4_ok", "ev_f4_ok", "ev_f4_ok", True, "gid_same", "gid_same", "gid_same")
        opps_f4_ok, _ = dls.detect_family_f_price_strike_ladders(mkts_f4_ok, bks_f4_ok, now_ts=now_s)
        self.assertTrue(any(o.proof.opportunity_class in ("CLASS_A", "CLASS_B") and o.sub_type.startswith("INTERVAL_COVER") for o in opps_f4_ok), "F4_POS_SAME_NEGRISK")

        # 6. WX_HIGH_LOW_NEGRISK_CORRIDOR_R0 / FAMILY_H / extract_timezone_signature (Iter 14)
        def _mk_wx14(mid: str, q: str, *, gl: str = "", ev_t: str = "", src: str = "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees.", nr_gid: str = "nr_wx14", yt: str = "yw14_1", nt: str = "nw14_1") -> dls.CanonicalBinaryMarket:
            m = _mk_canon(mid=mid, event_id="ev_wx14", q=q, group_title=gl, desc=desc, src=src, neg_risk=True, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp())
            return _dc_replace(m, event_title=ev_t or q)

        self.assertEqual(dls.extract_timezone_signature(_mk_wx14("tz_u1", "Will KLGA high be 60-61°F?", desc="In UTC+1."))[0], "UTC+1")
        self.assertEqual(dls.extract_timezone_signature(_mk_wx14("tz_u0", "Will KLGA high be 60-61°F?", desc="In UTC."))[0], "UTC")
        for noncanon_phrase in ("standard time", "Beijing time", "daylight saving time"):
            self.assertEqual(dls.extract_timezone_signature(_mk_wx14(f"tz_nc_{noncanon_phrase}", "Will KLGA high be 60-61°F?", desc=f"Official station {noncanon_phrase}."))[0], "CONFLICTING_TZ_NONCANONICAL_TZ", noncanon_phrase)

        bks_wx14 = {t: _mk_book(t, "wx14", [(0.35, 60.0)], now_ts=now_s) for t in ("yw14_1", "nw14_1", "yw14_2", "nw14_2")}
        m_wx_u1 = _mk_wx14("wx14_u1", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F", desc="Resolves per Weather Underground KLGA in UTC+1.", nr_gid="nr_wx14_a", yt="yw14_1", nt="nw14_1")
        m_wx_u0 = _mk_wx14("wx14_u0", "Will KLGA lowest temperature on May 20, 2026 be 62-63°F?", gl="62-63°F", desc="Resolves per Weather Underground KLGA in UTC.", nr_gid="nr_wx14_b", yt="yw14_2", nt="nw14_2")
        self.assertEqual([o for o in dls.detect_family_h_weather_measurable([m_wx_u1, m_wx_u0], bks_wx14)[0] if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "WX_UTC+1_VS_UTC")

        for noncanon_phrase in ("standard time", "Beijing time", "daylight saving time"):
            m_wx_unspec = _mk_wx14("wx14_unspec", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F", desc="Resolves per Weather Underground KLGA.", nr_gid="nr_wx14_a", yt="yw14_1", nt="nw14_1")
            m_wx_nc = _mk_wx14("wx14_nc", "Will KLGA lowest temperature on May 20, 2026 be 62-63°F?", gl="62-63°F", desc=f"Resolves per Weather Underground KLGA in {noncanon_phrase}.", nr_gid="nr_wx14_b", yt="yw14_2", nt="nw14_2")
            self.assertEqual([o for o in dls.detect_family_h_weather_measurable([m_wx_unspec, m_wx_nc], bks_wx14)[0] if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"UNSPEC_VS_{noncanon_phrase}")

        pw_paren_neg = dls.parse_weather_measurable_contract(_mk_wx14("wx14_paren_neg", "Will KLGA highest temperature on May 20, 2026 be higher than 72°F?", desc="Resolves per Weather Underground KLGA. 72°F or higher (72°F is excluded)."))
        self.assertIsNotNone(pw_paren_neg)
        self.assertEqual(pw_paren_neg.comparator, "GT", "WX_PAREN_PROMO_NEG")
        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx14("wx14_gte_strict", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground KLGA. Strictly > 72°F.")), "WX_GTE_STRICT")
        self.assertFalse(dls.parse_weather_measurable_contract(_mk_wx14("wx14_half_deg", "Will KLGA highest temperature on May 20, 2026 be 72.5°F or higher?", desc="Resolves per Weather Underground KLGA to 0.5°F precision.")).is_integer_unit_oracle)
        self.assertFalse(dls.parse_weather_measurable_contract(_mk_wx14("wx14_one_dec", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground KLGA rounded to one decimal place.")).is_integer_unit_oracle)
        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx14("wx14_below_61", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F", desc="Resolves per Weather Underground KLGA. At least 60°F and below 61°F.")), "WX_BELOW_61")

        # Weather positive controls
        pw14_promo = dls.parse_weather_measurable_contract(_mk_wx14("wx14_pos_p", "Will KLGA highest temperature on May 20, 2026 be higher than 72°F?", desc="Resolves per Weather Underground KLGA. Resolves Yes if 72°F or higher. Resolves No otherwise."))
        self.assertIsNotNone(pw14_promo)
        self.assertEqual(pw14_promo.comparator, "GTE", "W_POS_promo_14")
        pw14_rng = dls.parse_weather_measurable_contract(_mk_wx14("wx14_pos_r", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F"))
        self.assertIsNotNone(pw14_rng)
        self.assertEqual((pw14_rng.comparator, pw14_rng.low_val, pw14_rng.high_val, pw14_rng.is_integer_unit_oracle), ("RANGE", 60.0, 61.0, True), "W_POS_rng_14")

        klga14_mkts, klga14_bks = [], {}
        for idx_k, (lo_k, hi_k) in enumerate(((58, 59), (60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_h, nt_h = f"y14h_{idx_k}", f"n14h_{idx_k}"
            klga14_mkts.append(_mk_wx14(f"k14_h_{idx_k}", f"Will KLGA highest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA High on May 20, 2026", nr_gid="nr_k14_hi", yt=yt_h, nt=nt_h))
            klga14_bks[yt_h] = _mk_book(yt_h, f"k14_h_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga14_bks[nt_h] = _mk_book(nt_h, f"k14_h_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        for idx_k, (lo_k, hi_k) in enumerate(((60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_l, nt_l = f"y14l_{idx_k}", f"n14l_{idx_k}"
            klga14_mkts.append(_mk_wx14(f"k14_l_{idx_k}", f"Will KLGA lowest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA Low on May 20, 2026", nr_gid="nr_k14_lo", yt=yt_l, nt=nt_l))
            klga14_bks[yt_l] = _mk_book(yt_l, f"k14_l_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga14_bks[nt_l] = _mk_book(nt_l, f"k14_l_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        opps_k14, _ = dls.detect_family_h_weather_measurable(klga14_mkts, klga14_bks)
        self.assertGreaterEqual(len([o for o in opps_k14 if o.proof.opportunity_class == "CLASS_B" and o.proof.min_state_net_payoff_usd > 0]), 10, "KLGA_11BKT_NEGRISK_14")

    def test_35_iter15_full_desc_parity_and_pyth_hardening(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt
        import src.polymarket_research.tradfi_sports_zero_fee_engine as ts

        ny = macro.NY_TZ
        now_s = time.time()

        # 1. B3_BARRIER_MONO_BOX & CM_B3_PYTH_BARRIER_BOX (Iter 15)
        self.assertEqual(bo.parse_strike_from_text("Will TokenX hit $1.5B in November?"), 1.5e9)
        self.assertEqual(bo.parse_strike_from_text("Will TokenX hit $1.5M in November?"), 1.5e6)
        self.assertEqual(bo.parse_strike_from_text("Will TokenX hit $2.5T in November?"), 2.5e12)
        self.assertEqual(bo.parse_strike_from_text("Will TokenX hit $1.5 billion in November?"), 1.5e9)
        self.assertIsNone(bo.parse_strike_from_text("Will TokenX hit $1.5X in November?"))

        ev_b15_m = {
            "id": "ev_b15_m",
            "slug": "nvda-hit-mults",
            "title": "What price will NVDA hit in November?",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "resolutionSource": "https://www.nasdaq.com",
            "markets": [
                {"id": "b15_500", "question": "Will NVDA hit $500 in November?", "description": "Resolves Yes if any 1m candle high reaches $500 in November in ET.", "clobTokenIds": ["yb15_500", "nb15_500"]},
                {"id": "b15_15b", "question": "Will NVDA hit $1.5B in November?", "description": "Resolves Yes if any 1m candle high reaches $1.5B in November in ET.", "clobTokenIds": ["yb15_15b", "nb15_15b"]},
            ],
        }
        rungs_b15_m = bo.parse_hit_event(ev_b15_m, "NVDA", "MONTHLY", "nvda-hit-mults")
        self.assertEqual([r.strike for r in rungs_b15_m], [500.0, 1.5e9])
        rows_b15_m = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.55 if r.strike == 500.0 else 0.15, "ask_no": 0.55 if r.strike == 500.0 else 0.38,
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
                "tz_tag": r.tz_tag, "oracle_feed": r.oracle_feed, "desc_rule_sig": r.desc_rule_sig,
            }
            for r in rungs_b15_m
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(rows_b15_m, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)), 1)

        bad_b3_clauses = (
            ("excluding", "Resolves Yes if 1m candle high reaches $150, excluding pre-market."),
            ("other_than", "Resolves Yes if 1m candle high reaches $151 on exchanges other than Nasdaq."),
            ("resolves_no", "Resolves Yes if 1m candle high reaches $152. Halted sessions resolves no."),
            ("knock_out", "Resolves Yes if 1m candle high reaches $153 without knock-out."),
            ("semi_is_not", "Resolves Yes if 1m candle high reaches $154; after-hours is not included."),
            ("semi_are_not", "Resolves Yes if 1m candle high reaches $155; spikes are not counted."),
            ("as_long_as", "Resolves Yes if 1m candle high reaches $156 as long as volume holds."),
            ("depending_on", "Resolves Yes if 1m candle high reaches $157 depending on exchange feed."),
            ("on_condition", "Resolves Yes if 1m candle high reaches $158 on condition that market stays open."),
            ("cancel_not_count", "Resolves Yes if 1m candle high reaches $159. If market is canceled, after-hours does not count."),
            ("15m", "Resolves Yes if any 15m candle high reaches $160."),
            ("twice", "Resolves Yes if 1m candle high reaches $161 twice."),
            ("strictly", "Resolves Yes if 1m candle high is strictly above $162."),
            ("bid", "Resolves Yes if best bid reaches $163."),
        )
        for lbl_b3, desc_b3 in bad_b3_clauses:
            self.assertTrue(r3._b3_has_bad_desc_or_title_clause(desc_b3.lower(), "", ""), lbl_b3)

        ev_b15_bad = {
            "id": "ev_b15_bad",
            "slug": "nvda-hit-b15",
            "title": "What price will NVDA hit in November?",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "resolutionSource": "https://www.nasdaq.com",
            "markets": [
                {"id": f"b15_{lbl}", "question": f"Will NVDA hit ${150 + idx} in November?", "description": dsc, "clobTokenIds": [f"yb15_{idx}", f"nb15_{idx}"]}
                for idx, (lbl, dsc) in enumerate(bad_b3_clauses)
            ] + [
                {"id": "b_ok_190", "question": "Will NVDA hit $190 in November?", "description": "Resolves Yes if any 1m candle high reaches $190 in November in ET.", "clobTokenIds": ["yb15_ok1", "nb15_ok1"]},
                {"id": "b_ok_200", "question": "Will NVDA hit $200 in November?", "description": "Resolves Yes if any 1m candle high reaches $200 in November in ET.", "clobTokenIds": ["yb15_ok2", "nb15_ok2"]},
            ],
        }
        rungs_b15 = bo.parse_hit_event(ev_b15_bad, "NVDA", "MONTHLY", "nvda-hit-b15")
        self.assertEqual([r.market_id for r in rungs_b15], ["b_ok_190", "b_ok_200"])
        rows_b15_ok = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.55 if r.strike == 190.0 else 0.25, "ask_no": 0.55 if r.strike == 190.0 else 0.40,
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
                "tz_tag": r.tz_tag, "oracle_feed": r.oracle_feed, "desc_rule_sig": r.desc_rule_sig,
            }
            for r in rungs_b15
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(rows_b15_ok, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)), 1)

        # Coinbase vs Binance oracle parity + desc_rule_sig parity
        rows_ora_mis = [
            {**rows_b15_ok[0], "oracle_feed": "COINBASE"},
            {**rows_b15_ok[1], "oracle_feed": "BINANCE"},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_ora_mis, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True), [])
        rows_sig_mis = [
            {**rows_b15_ok[0], "desc_rule_sig": "rule_alpha"},
            {**rows_b15_ok[1], "desc_rule_sig": "rule_beta"},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_sig_mis, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True), [])

        # Empty cancel_rule_tag removed from _KNOWN_BARRIER_CANCEL_TAGS & failing closed on rich row_h
        self.assertNotIn("", bo._KNOWN_BARRIER_CANCEL_TAGS)
        rows_empty_tag = [
            {**rows_b15_ok[0], "question": "Will NVDA hit $190 in November?", "cancel_rule_tag": ""},
            {**rows_b15_ok[1], "question": "Will NVDA hit $200 in November?", "cancel_rule_tag": ""},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_empty_tag, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True), [])
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_empty_tag, fee_rate=0.0, max_box_cost_net=0.995, require_identity=False), [])

        # Enriched PythBarrierRungSpec (CM_B3_PYTH_BARRIER_BOX)
        ev_pyth15 = {
            "id": "ev_pyth15",
            "slug": "nvda-pyth-hit",
            "title": "NVDA Pyth Hit November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "resolutionSource": "https://pyth.network",
            "markets": [
                {"id": "py15_190", "conditionId": "0xpy1", "question": "Will NVDA hit above $190?", "groupItemTitle": "↑ $190", "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $190 in November in ET.", "clobTokenIds": ["ypy1", "npy1"]},
                {"id": "py15_200", "conditionId": "0xpy2", "question": "Will NVDA hit above $200?", "groupItemTitle": "↑ $200", "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $200 in November in ET.", "clobTokenIds": ["ypy2", "npy2"]},
            ],
        }
        pyth_rungs = r3.b3_enrich_pyth_rungs(ev_pyth15, ts.parse_pyth_hit_event(ev_pyth15, "NVDA", "MONTHLY", "nvda-pyth-hit"))
        self.assertEqual(len(pyth_rungs), 2)
        for pr in pyth_rungs:
            self.assertEqual(pr.cancel_rule_tag, "50_50")
            self.assertEqual(pr.tz_tag, "ET")
            self.assertTrue(bool(pr.oracle_feed))
            self.assertTrue(bool(pr.desc_rule_sig))
        pyth_rows = [
            {
                "asset": pr.asset, "event_id": pr.event_id, "series_slug": pr.series_slug,
                "question": pr.question, "description": pr.description, "event_title": pr.event_title,
                "strike": pr.strike, "direction": pr.direction, "market_id": pr.market_id,
                "condition_id": pr.condition_id, "yes_token": pr.yes_token, "no_token": pr.no_token,
                "fee_rate": pr.fee_rate, "fee_exponent": pr.fee_exponent,
                "neg_risk": pr.neg_risk, "neg_risk_market_id": pr.neg_risk_market_id,
                "uma_resolution_status": pr.uma_resolution_status, "neg_risk_augmented": pr.neg_risk_augmented,
                "is_other_outcome": pr.is_other_outcome, "is_placeholder_outcome": pr.is_placeholder_outcome,
                "cancel_rule_tag": pr.cancel_rule_tag, "tz_tag": pr.tz_tag,
                "oracle_feed": pr.oracle_feed, "desc_rule_sig": pr.desc_rule_sig,
                "ask_yes": 0.55 if pr.strike == 190.0 else 0.25, "ask_no": 0.55 if pr.strike == 190.0 else 0.40,
                "start_ts": pr.start_ts, "end_ts": pr.end_ts,
            }
            for pr in pyth_rungs
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(pyth_rows, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)), 1)
        a124_txt = (REPO_ROOT / "src" / "polymarket_research" / "alpha_124_shadow_daemon.py").read_text(encoding="utf-8")
        self.assertIn("b3_enrich_pyth_rungs", a124_txt)
        self.assertIn('"oracle_feed": str(getattr(r, "oracle_feed", "") or "")', a124_txt)
        self.assertIn('"desc_rule_sig": str(getattr(r, "desc_rule_sig", "") or "")', a124_txt)

        # 2. V7_FRECHET_POLYTOPE_ARB (Iter 15)
        ver_fr = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr15 = "Official Reuters settlement criteria in ET."
        src_fr15 = "https://www.reuters.com"
        for lbl_fr, q_ab, ev_ab, d_ab, src_ab, q_m, ev_m, d_m, src_m in (
            ("ev_title_hit_vs_eom", "Will BTC exceed $110,000 AND Fed cut 25bps?", "BTC Hit $110,000", desc_fr15, src_fr15, "Will BTC exceed $110,000?", "BTC EOM close", desc_fr15, src_fr15),
            ("spot_vs_perp_vol", "Will TokenX reach $1B Spot Volume AND Fed cut 25bps?", "", desc_fr15, src_fr15, "Will TokenX reach $1B Perp Volume?", "", desc_fr15, src_fr15),
            ("binance_vs_coinbase", "Will BTC reach $110,000 AND Fed cut 25bps?", "Binance BTC", desc_fr15, "https://www.binance.com", "Will BTC reach $110,000?", "Coinbase BTC", desc_fr15, "https://www.coinbase.com"),
            ("nov15_vs_nov30", "Will BTC reach $110,000 AND Fed cut 25bps?", "BTC by Nov 15, 2026", desc_fr15, src_fr15, "Will BTC reach $110,000?", "BTC by Nov 30, 2026", desc_fr15, src_fr15),
        ):
            m1 = _dc_replace(_mk_canon(mid=f"fr15_{lbl_fr}_ab", event_id="ev_fr15", q=q_ab, desc=d_ab, src=src_ab, yt=f"yf15_{lbl_fr}_ab", nt=f"nf15_{lbl_fr}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0, event_title=ev_ab or q_ab)
            m2 = _dc_replace(_mk_canon(mid=f"fr15_{lbl_fr}_m", event_id="ev_fr15", q=q_m, desc=d_m, src=src_m, yt=f"yf15_{lbl_fr}_m", nt=f"nf15_{lbl_fr}_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0, event_title=ev_m or q_m)
            bk15 = {
                f"yf15_{lbl_fr}_ab": _mk_book(f"yf15_{lbl_fr}_ab", m1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf15_{lbl_fr}_ab": _mk_book(f"nf15_{lbl_fr}_ab", m1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf15_{lbl_fr}_m": _mk_book(f"yf15_{lbl_fr}_m", m2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf15_{lbl_fr}_m": _mk_book(f"nf15_{lbl_fr}_m", m2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1, m2], bk15, ver_fr, now_ts=now_s), [], lbl_fr)

        # Triple UNSPECIFIED_AUTHORITY vs BINANCE (with matching all-BINANCE positive control)
        m_tr_ab = _dc_replace(_mk_canon(mid="fr15_tr_ab", event_id="ev_tr15", q="Will BTC reach $110,000 AND Fed cut 25bps?", desc="Resolves per Binance.", src="https://www.binance.com", yt="ytr_ab", nt="ntr_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
        m_tr_a = _dc_replace(_mk_canon(mid="fr15_tr_a", event_id="ev_tr15", q="Will BTC reach $110,000?", desc="Standard resolution.", src="", yt="ytr_a", nt="ntr_a", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
        m_tr_b = _dc_replace(_mk_canon(mid="fr15_tr_b", event_id="ev_tr15", q="Will Fed cut 25bps?", desc="Resolves per Binance.", src="https://www.binance.com", yt="ytr_b", nt="ntr_b", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
        bk_tr15 = {
            "ytr_ab": _mk_book("ytr_ab", "fr15_tr_ab", [(0.80, 60.0)], fee_rate_bps=400.0, now_ts=now_s), "ntr_ab": _mk_book("ntr_ab", "fr15_tr_ab", [(0.25, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "ytr_a": _mk_book("ytr_a", "fr15_tr_a", [(0.30, 60.0)], fee_rate_bps=400.0, now_ts=now_s), "ntr_a": _mk_book("ntr_a", "fr15_tr_a", [(0.75, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "ytr_b": _mk_book("ytr_b", "fr15_tr_b", [(0.80, 60.0)], fee_rate_bps=400.0, now_ts=now_s), "ntr_b": _mk_book("ntr_b", "fr15_tr_b", [(0.25, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_tr_ab, m_tr_a, m_tr_b], bk_tr15, ver_fr, now_ts=now_s), [], "triple_unspec_vs_binance")
        m_tr_a_ok = _dc_replace(m_tr_a, description="Resolves per Binance.", resolution_source="https://www.binance.com")
        self.assertEqual(len(r3.extract_frechet_conjunction_candidates([m_tr_ab, m_tr_a_ok, m_tr_b], bk_tr15, ver_fr, now_ts=now_s)), 1, "triple_all_binance_pos")

        # Fréchet positive controls (Spot Volume parity + benign distinct event_title)
        m_fr15_p1 = _dc_replace(_mk_canon(mid="fr15_p1_ab", event_id="ev_fr15p", q="Will TokenX reach $1B Spot Volume AND Fed cut 25bps?", desc=desc_fr15, src=src_fr15, yt="yfr15p1", nt="nfr15p1", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0, event_title="TokenX November")
        m_fr15_p2 = _dc_replace(_mk_canon(mid="fr15_p2_m", event_id="ev_fr15p", q="Will TokenX reach $1B Spot Volume?", desc=desc_fr15, src=src_fr15, yt="yfr15p2", nt="nfr15p2", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0, event_title="TokenX November")
        bk_fr15_p = {
            "yfr15p1": _mk_book("yfr15p1", "fr15_p1_ab", [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s), "nfr15p1": _mk_book("nfr15p1", "fr15_p1_ab", [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yfr15p2": _mk_book("yfr15p2", "fr15_p2_m", [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s), "nfr15p2": _mk_book("nfr15p2", "fr15_p2_m", [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        self.assertEqual(len(r3.extract_frechet_conjunction_candidates([m_fr15_p1, m_fr15_p2], bk_fr15_p, ver_fr, now_ts=now_s)), 1, "FR15_POS_SPOT_VOL")

        # 3. GAS_CROSS_HORIZON_AND_LADDER_R0 (Iter 15)
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g15 = {t: _mk_book(t, "g15", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg15_a", "ng15_a", "yg15_b", "ng15_b")}
        m_g15_base = _dc_replace(_mk_canon(mid="g15_base", event_id="ev_g15", q="Will US regular gas hit $3.50 in May 2026?", desc="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg15_a", nt="ng15_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")
        m_eu15 = _dc_replace(m_g15_base, market_id="g15_eu", event_id="ev_eu15", event_title="EU diesel May 2026", question="Will EU diesel hit 1,000 in May 2026?", description="Eurostat ARA diesel price in EUR per mt in CET.", resolution_source="https://ec.europa.eu/eurostat", fee_rate_bps=0.0)

        scrape_calls_g15 = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls_g15.append(1)):
            for lbl_g15, ma15, mb15 in (
                (
                    "fat_arrow_no",
                    _dc_replace(m_g15_base, market_id="g15_fa1", question="Will US regular gas be $3.50 or higher in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Exact $3.50 => NO."),
                    _dc_replace(m_g15_base, market_id="g15_fa2", question="Will US regular gas be $3.50 or higher in May 2026?", yes_token_id="yg15_b", no_token_id="ng15_b"),
                ),
                (
                    "pays_zero",
                    _dc_replace(m_g15_base, market_id="g15_pz1", question="Will US regular gas be $3.50 or higher in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Exact $3.50 pays $0."),
                    _dc_replace(m_g15_base, market_id="g15_pz2", question="Will US regular gas be $3.50 or higher in May 2026?", yes_token_id="yg15_b", no_token_id="ng15_b"),
                ),
                (
                    "comma_1000_excl",
                    _dc_replace(m_eu15, market_id="g15_c1", question="Will EU diesel be 1,000 or higher in May 2026?", description="Eurostat ARA diesel price in EUR per mt in CET. 1,000 is excluded."),
                    _dc_replace(m_eu15, market_id="g15_c2", question="Will EU diesel be 1,000 or higher in May 2026?", yes_token_id="yg15_b", no_token_id="ng15_b"),
                ),
                (
                    "excludes_holidays",
                    _dc_replace(m_g15_base, market_id="g15_hol1", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Excludes federal holidays."),
                    _dc_replace(m_g15_base, market_id="g15_hol2", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg15_b", no_token_id="ng15_b"),
                ),
                (
                    "dot_clock_1600",
                    _dc_replace(m_g15_base, market_id="g15_clk1", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ at 16.00 ET."),
                    _dc_replace(m_g15_base, market_id="g15_clk2", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg15_b", no_token_id="ng15_b"),
                ),
                (
                    "7biz_vs_30biz",
                    _dc_replace(m_g15_base, market_id="g15_7b", question="Will US regular gas be above $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. 7 business day average."),
                    _dc_replace(m_g15_base, market_id="g15_30b", question="Will US regular gas be above $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. 30 business day average.", yes_token_id="yg15_b", no_token_id="ng15_b"),
                ),
                (
                    "7trading_vs_30trading",
                    _dc_replace(m_g15_base, market_id="g15_7t", question="Will US regular gas be above $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. 7 trading days average."),
                    _dc_replace(m_g15_base, market_id="g15_30t", question="Will US regular gas be above $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. 30 trading days average.", yes_token_id="yg15_b", no_token_id="ng15_b"),
                ),
                (
                    "simple_vs_ema",
                    _dc_replace(m_g15_base, market_id="g15_sma", question="Will US regular gas be above $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Simple average."),
                    _dc_replace(m_g15_base, market_id="g15_ema", question="Will US regular gas be above $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. EMA.", yes_token_id="yg15_b", no_token_id="ng15_b"),
                ),
                (
                    "twap_vs_vwap",
                    _dc_replace(m_g15_base, market_id="g15_tw", question="Will US regular gas be above $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. TWAP."),
                    _dc_replace(m_g15_base, market_id="g15_vw", question="Will US regular gas be above $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. VWAP.", yes_token_id="yg15_b", no_token_id="ng15_b"),
                ),
                (
                    "unspec_diff_end_ts",
                    _dc_replace(m_g15_base, market_id="g15_ud1", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/.", end_ts=may_31_end - 14459.0),
                    _dc_replace(m_g15_base, market_id="g15_ud2", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/.", end_ts=may_31_end, yes_token_id="yg15_b", no_token_id="ng15_b"),
                ),
                (
                    "paren_no_matter_if",
                    _dc_replace(m_g15_base, market_id="g15_pi1", question="Will US regular gas be $3.60 or higher in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Resolves Yes if $3.60 or higher (no matter what, if OPEC cuts)."),
                    _dc_replace(m_g15_base, market_id="g15_pi2", question="Will US regular gas be $3.40 or higher in May 2026?", yes_token_id="yg15_b", no_token_id="ng15_b"),
                ),
            ):
                self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([ma15, mb15], bks_g15, verifier=ver_may, now_ts=now_may), [], lbl_g15)

            # Gas positive controls
            m_g15_wk = _dc_replace(m_g15_base, market_id="g15_wk", question="Will US regular gas hit $3.60 week of May 4, 2026?", start_ts=_dt(2026, 5, 4, 0, 0, tzinfo=ny).timestamp(), end_ts=_dt(2026, 5, 10, 23, 59, 59, tzinfo=ny).timestamp())
            m_g15_mo = _dc_replace(m_g15_base, market_id="g15_mo", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg15_b", no_token_id="ng15_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g15_wk, m_g15_mo], bks_g15, verifier=ver_may, now_ts=now_may)), 1, "POS_AAA_WEEK_SUB_MONTH")
            m_g15_eu_a = _dc_replace(m_eu15, market_id="g15_ea", question="Will EU diesel hit 1,100 in May 2026?")
            m_g15_eu_b = _dc_replace(m_eu15, market_id="g15_eb", question="Will EU diesel hit 1,000 in May 2026?", yes_token_id="yg15_b", no_token_id="ng15_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g15_eu_a, m_g15_eu_b], bks_g15, verifier=ver_may, now_ts=now_may)), 1, "POS_EU_1000_COMMA")
        self.assertEqual(scrape_calls_g15, [])

        # 4. parse_strike_contract / FAMILY_F (Iter 15)
        desc_bin15 = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        m_ge85_15 = _mk_canon(mid="s15_ge85", event_id="ev_s15", q="Will BTC close $85,000 or higher?", desc=desc_bin15, yt="ys15_ge", nt="ns15_ge", end_ts=now_s + 86400.0)
        for lbl_s15, desc_s15 in (
            ("below_incl_85k", desc_bin15 + " Resolves Yes if $85,000 or higher. Below $85,000 (including $85,000) resolves NO."),
            ("below_or_85k", desc_bin15 + " Resolves Yes if $85,000 or higher. Below $85,000 or $85,000 resolves NO."),
            ("at_85000_00_no", desc_bin15 + " Resolves Yes if $85,000 or higher. At $85,000.00: NO."),
            ("exact_50_50", desc_bin15 + " Resolves Yes if $85,000 or higher. Exact $85,000 resolves 50-50."),
        ):
            self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid=f"s15_gte_{lbl_s15}", q="Will BTC close $85,000 or higher?", desc=desc_s15, yt="ys15_x", nt="ns15_x", end_ts=now_s + 86400.0)), f"gte_{lbl_s15}")
            m_ab15 = _mk_canon(mid=f"s15_ab_{lbl_s15}", event_id="ev_s15", q="Will BTC close above $85,000?", desc=desc_s15, yt="ys15_ab", nt="ns15_ab", end_ts=now_s + 86400.0)
            c_ab15 = dls.parse_strike_contract(m_ab15)
            self.assertIsNotNone(c_ab15, lbl_s15)
            self.assertEqual(c_ab15.comparator, "GT", lbl_s15)
            bks_f15 = {
                "ys15_ab": _mk_book("ys15_ab", m_ab15.market_id, [(0.40, 60.0)], now_ts=now_s), "ns15_ab": _mk_book("ns15_ab", m_ab15.market_id, [(0.70, 60.0)], now_ts=now_s),
                "ys15_ge": _mk_book("ys15_ge", "s15_ge85", [(0.70, 60.0)], now_ts=now_s), "ns15_ge": _mk_book("ns15_ge", "s15_ge85", [(0.40, 60.0)], now_ts=now_s),
            }
            opps_f15, _ = dls.detect_family_f_price_strike_ladders([m_ab15, m_ge85_15], bks_f15, now_ts=now_s)
            self.assertEqual([o for o in opps_f15 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], lbl_s15)

        for bad_s15_lbl, bad_s15_q, bad_s15_gl, bad_s15_d in (
            ("gte_desc_gt", "Will BTC close $85,000 or higher?", "", desc_bin15 + " > $85,000."),
            ("desc_only_if", "Will BTC close above $85,000?", "", desc_bin15 + " Only if ETH > $3,000."),
            ("desc_unless", "Will BTC close above $85,000?", "", desc_bin15 + " Unless halted."),
            ("desc_excluding", "Will BTC close above $85,000?", "", desc_bin15 + " Excluding after-hours."),
            ("git_conflict", "Will BTC close > $85,000?", "> $90,000", desc_bin15),
            ("desc_date_mis", "Will BTC close above $85,000 on Nov 30, 2026?", "", desc_bin15 + " Measured on Nov 15, 2026."),
        ):
            self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid=f"s15_{bad_s15_lbl}", q=bad_s15_q, group_title=bad_s15_gl, desc=bad_s15_d, yt="ys15b", nt="ns15b", end_ts=now_s + 86400.0)), bad_s15_lbl)

        c_s15_pos = dls.parse_strike_contract(_mk_canon(mid="s15_pos", q="Will BTC close above $85,000?", desc=desc_bin15 + " Resolves Yes if $85,000 or higher (including $85,000). Below $85,000 resolves NO.", yt="ys15p", nt="ns15p", end_ts=now_s + 86400.0))
        self.assertIsNotNone(c_s15_pos)
        self.assertEqual((c_s15_pos.comparator, c_s15_pos.strike_low), ("GTE", 85000.0), "ST15_POS_INCL")

        # 5. WX_HIGH_LOW_NEGRISK_CORRIDOR_R0 / FAMILY_H (Iter 15)
        def _mk_wx15(mid: str, q: str, *, gl: str = "", ev_t: str = "", src: str = "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees in ET.", nr_gid: str = "nr_wx15", yt: str = "yw15_1", nt: str = "nw15_1") -> dls.CanonicalBinaryMarket:
            m = _mk_canon(mid=mid, event_id="ev_wx15", q=q, group_title=gl, desc=desc, src=src, neg_risk=True, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp())
            return _dc_replace(m, event_title=ev_t or q)

        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx15("wx15_gte_bor", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground KLGA in ET. Below 72°F or 72°F resolves NO.")))
        pw_wx15_gt = dls.parse_weather_measurable_contract(_mk_wx15("wx15_gt_bor", "Will KLGA highest temperature on May 20, 2026 be higher than 72°F?", desc="Resolves per Weather Underground KLGA in ET. Resolves Yes if 72°F or higher. Below 72°F or 72°F resolves NO."))
        self.assertIsNotNone(pw_wx15_gt)
        self.assertEqual(pw_wx15_gt.comparator, "GT")

        m_wx15_a = _mk_wx15("wx15_a", "Will KLGA highest temperature on May 20, 2026 be higher than 72°F?", desc="Resolves per Weather Underground KLGA in ET. Resolves Yes if 72°F or higher. Below 72°F or 72°F resolves NO.", nr_gid="nr_wx15a", yt="yw15_1", nt="nw15_1")
        m_wx15_b = _mk_wx15("wx15_b", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground KLGA in ET.", nr_gid="nr_wx15b", yt="yw15_2", nt="nw15_2")
        bks_wx15 = {t: _mk_book(t, "wx15", [(0.35, 60.0)], now_ts=now_s) for t in ("yw15_1", "nw15_1", "yw15_2", "nw15_2")}
        self.assertEqual([o for o in dls.detect_family_h_weather_measurable([m_wx15_a, m_wx15_b], bks_wx15)[0] if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [])

        for bad_w15_lbl, bad_w15_q, bad_w15_gl, bad_w15_d in (
            ("desc_date_rng", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", "60-61°F", "Resolves per Weather Underground KLGA May 20 to May 25 in ET."),
            ("desc_other_day", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", "60-61°F", "Resolves per Weather Underground KLGA on May 21, 2026 in ET."),
            ("et_only_if", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", "60-61°F", "Resolves per Weather Underground KLGA in ET only if station online."),
            ("et_unless", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", "60-61°F", "Resolves per Weather Underground KLGA in ET unless rainy."),
            ("et_res_no_if", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", "60-61°F", "Resolves per Weather Underground KLGA in ET. Resolves no if delayed."),
            ("unit_c_vs_f", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", "60-61°F", "Resolves per Weather Underground KLGA in degrees Celsius in ET."),
            ("metric_low_vs_high", "Will KLGA highest temperature on May 20, 2026 be 60-61°F?", "60-61°F", "Measures daily lowest temperature at KLGA in ET."),
        ):
            self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx15(f"wx15_{bad_w15_lbl}", bad_w15_q, gl=bad_w15_gl, desc=bad_w15_d)), bad_w15_lbl)

        pw15_pos = dls.parse_weather_measurable_contract(_mk_wx15("wx15_pos_p", "Will KLGA highest temperature on May 20, 2026 be higher than 72°F?", desc="Resolves per Weather Underground KLGA in ET. Resolves Yes if 72°F or higher. Resolves No otherwise."))
        self.assertIsNotNone(pw15_pos)
        self.assertEqual(pw15_pos.comparator, "GTE", "W_POS_promo_15")

        klga15_mkts, klga15_bks = [], {}
        for idx_k, (lo_k, hi_k) in enumerate(((58, 59), (60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_h, nt_h = f"y15h_{idx_k}", f"n15h_{idx_k}"
            klga15_mkts.append(_mk_wx15(f"k15_h_{idx_k}", f"Will KLGA highest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA High on May 20, 2026", nr_gid="nr_k15_hi", yt=yt_h, nt=nt_h))
            klga15_bks[yt_h] = _mk_book(yt_h, f"k15_h_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga15_bks[nt_h] = _mk_book(nt_h, f"k15_h_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        for idx_k, (lo_k, hi_k) in enumerate(((60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_l, nt_l = f"y15l_{idx_k}", f"n15l_{idx_k}"
            klga15_mkts.append(_mk_wx15(f"k15_l_{idx_k}", f"Will KLGA lowest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA Low on May 20, 2026", nr_gid="nr_k15_lo", yt=yt_l, nt=nt_l))
            klga15_bks[yt_l] = _mk_book(yt_l, f"k15_l_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga15_bks[nt_l] = _mk_book(nt_l, f"k15_l_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        opps_k15, _ = dls.detect_family_h_weather_measurable(klga15_mkts, klga15_bks)
        self.assertGreaterEqual(len([o for o in opps_k15 if o.proof.opportunity_class == "CLASS_B" and o.proof.min_state_net_payoff_usd > 0]), 10, "KLGA_11BKT_NEGRISK_15")

    def test_36_iter16_pyth_b3_frechet_mbkt_gas_dls_hardening(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt, timezone as _tz
        import src.polymarket_research.tradfi_sports_zero_fee_engine as ts

        ny = macro.NY_TZ
        now_s = time.time()

        # 1. CM_B3_PYTH_BARRIER_BOX (Iter 16)
        ev_pyth16_hit = {
            "id": "ev_pyth16_hit",
            "slug": "nvda-pyth-hit-16",
            "title": "NVDA Pyth Hit November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "resolutionSource": "https://pyth.network",
            "markets": [
                {"id": "py16_15b", "conditionId": "0xpy16_1", "question": "Will NVDA hit above $1.5B?", "groupItemTitle": "↑ $1.5B", "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $1.5B in November in ET.", "clobTokenIds": ["ypy16_1", "npy16_1"]},
                {"id": "py16_not", "conditionId": "0xpy16_2", "question": "Will NVDA NOT hit above $190?", "groupItemTitle": "↑ $190", "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $190 in November in ET.", "clobTokenIds": ["ypy16_2", "npy16_2"]},
                {"id": "py16_190", "conditionId": "0xpy16_3", "question": "Will NVDA hit above $190?", "groupItemTitle": "↑ $190", "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $190 in November in ET.", "clobTokenIds": ["ypy16_3", "npy16_3"]},
            ],
        }
        r_pyth_hit16 = ts.parse_pyth_hit_event(ev_pyth16_hit, "NVDA", "MONTHLY", "nvda-pyth-hit-16")
        self.assertEqual([(r.market_id, r.strike) for r in r_pyth_hit16], [("py16_15b", 1.5e9), ("py16_190", 190.0)], "PYTH_HIT_1.5B_AND_NOT_REJ")

        ev_pyth16_close = {
            "id": "ev_pyth16_close",
            "slug": "nvda-pyth-close-16",
            "title": "NVDA Pyth Close November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "resolutionSource": "https://pyth.network",
            "markets": [
                {"id": "pyc16_15b", "conditionId": "0xpyc16_1", "question": "Will NVDA close above $1.5B on Nov 30, 2026?", "description": "Resolves Yes if Pyth closing price on Nov 30, 2026 is above $1.5B in ET.", "clobTokenIds": ["ypyc16_1", "npyc16_1"]},
                {"id": "pyc16_not", "conditionId": "0xpyc16_2", "question": "Will NVDA NOT close above $190 on Nov 30, 2026?", "description": "Resolves Yes if Pyth closing price on Nov 30, 2026 is above $190 in ET.", "clobTokenIds": ["ypyc16_2", "npyc16_2"]},
                {"id": "pyc16_200", "conditionId": "0xpyc16_3", "question": "Will NVDA close above $200 on Nov 30, 2026?", "description": "Resolves Yes if Pyth closing price on Nov 30, 2026 is above $200 in ET.", "clobTokenIds": ["ypyc16_3", "npyc16_3"]},
            ],
        }
        r_pyth_close16 = ts.parse_pyth_close_event(ev_pyth16_close, "NVDA", "nvda-pyth-close-16")
        self.assertEqual([(r.market_id, r.strike) for r in r_pyth_close16], [("pyc16_200", 200.0), ("pyc16_15b", 1.5e9)], "PYTH_CLOSE_1.5B_AND_NOT_REJ")

        def _mk_py_row(
            mid: str,
            *,
            strike: float = 190.0,
            start_ts: float = now_s - 7200.0,
            end_ts: float = now_s + 86400.0,
            ask_yes: float = 0.50,
            ask_no: float = 0.40,
            cancel_tag: str = "50_50",
            uma_s: str = "",
            oracle_feed: str = "PYTH",
            neg_risk: bool = False,
            nr_gid: str = "",
            is_downward: bool = False,
            dsig: str = "resolves yes if <obs> reaches <strike> in et",
        ) -> dict:
            return {
                "asset": "NVDA", "event_id": "ev_py_box16", "series_slug": "nvda-pyth",
                "market_id": mid, "condition_id": f"0x{mid}", "direction": "UP",
                "is_downward": is_downward, "strike": strike,
                "yes_token": f"y_{mid}", "no_token": f"n_{mid}",
                "ask_yes": ask_yes, "ask_no": ask_no,
                "start_ts": start_ts, "end_ts": end_ts,
                "fee_rate": 0.0, "fee_exponent": 1.0,
                "neg_risk": neg_risk, "neg_risk_market_id": nr_gid,
                "uma_resolution_status": uma_s, "cancel_rule_tag": cancel_tag,
                "tz_tag": "ET", "oracle_feed": oracle_feed,
                "desc_rule_sig": dsig, "question": f"Will NVDA hit ${strike}?",
                "description": f"Resolves Yes if 1m candle high reaches ${strike:g} in ET.",
            }

        # Calendar inclusion & close-vs-hit positive controls
        cal_pos_rows = [
            _mk_py_row("cal_long", start_ts=now_s - 7200.0, end_ts=now_s + 172800.0, ask_yes=0.52, ask_no=0.52),
            _mk_py_row("cal_short", start_ts=now_s - 3600.0, end_ts=now_s + 86400.0, ask_yes=0.60, ask_no=0.40),
        ]
        self.assertEqual(len(ts.detect_pyth_calendar_inclusion_boxes(cal_pos_rows, max_box_cost_net=0.994, now_ts=now_s, require_identity=True)), 1, "PYTH_CAL_POS")
        cvh_pos_close = [_mk_py_row("cvh_c", strike=200.0, start_ts=now_s - 3600.0, end_ts=now_s + 86400.0, ask_no=0.40, dsig="resolves yes if <obs> reaches <strike> in et")]
        cvh_pos_hit = [_mk_py_row("cvh_h", strike=190.0, start_ts=now_s - 7200.0, end_ts=now_s + 172800.0, ask_yes=0.50, dsig="resolves yes if <obs> reaches <strike> in et")]
        self.assertEqual(len(ts.detect_pyth_close_vs_hit_boxes(cvh_pos_close, cvh_pos_hit, now_ts=now_s, max_box_cost_net=0.994, require_identity=True)), 1, "PYTH_CVH_POS")

        # Calendar inclusion & close-vs-hit rejections: INVALID_DESC / disputed / oracle_feed mismatch / 50_50 vs NEGRISK_NO
        for bad_py_lbl, bad_mod in (
            ("invalid_desc", {"cancel_tag": "INVALID_DESC"}),
            ("disputed", {"uma_s": "disputed"}),
            ("oracle_mismatch", {"oracle_feed": "BINANCE"}),
            ("50_50_vs_negrisk_no", {"neg_risk": True, "nr_gid": "nr_py", "cancel_tag": "NEGRISK_NO"}),
        ):
            self.assertEqual(ts.detect_pyth_calendar_inclusion_boxes([cal_pos_rows[0], _mk_py_row("cal_bad", start_ts=now_s - 3600.0, end_ts=now_s + 86400.0, ask_no=0.40, **bad_mod)], max_box_cost_net=0.994, now_ts=now_s, require_identity=True), [], f"PYTH_CAL_{bad_py_lbl}")
            self.assertEqual(ts.detect_pyth_close_vs_hit_boxes([_mk_py_row("cvh_bad", strike=200.0, start_ts=now_s - 3600.0, end_ts=now_s + 86400.0, ask_no=0.40, **bad_mod)], cvh_pos_hit, now_ts=now_s, max_box_cost_net=0.994, require_identity=True), [], f"PYTH_CVH_{bad_py_lbl}")

        # ImportError fail-closed check for Pyth helpers
        with patch.dict(sys.modules, {"src.polymarket_research.r3_pure_r0_models": None}):
            self.assertEqual(ts.parse_pyth_hit_event(ev_pyth16_hit, "NVDA", "MONTHLY", "nvda-pyth-hit-16"), [], "PYTH_HIT_IMPORTERR")
            self.assertEqual(ts.parse_pyth_close_event(ev_pyth16_close, "NVDA", "nvda-pyth-close-16"), [], "PYTH_CLOSE_IMPORTERR")
            self.assertEqual(ts.detect_pyth_calendar_inclusion_boxes(cal_pos_rows, max_box_cost_net=0.994, now_ts=now_s, require_identity=True), [], "PYTH_CAL_IMPORTERR")
            self.assertEqual(ts.detect_pyth_close_vs_hit_boxes(cvh_pos_close, cvh_pos_hit, now_ts=now_s, max_box_cost_net=0.994, require_identity=True), [], "PYTH_CVH_IMPORTERR")

        # 2. B3_BARRIER_MONO_BOX (Iter 16)
        ev_b16 = {
            "id": "ev_b16",
            "slug": "nvda-hit-nov16",
            "title": "What price will NVDA hit in November?",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "resolutionSource": "https://www.nasdaq.com",
            "markets": [
                {"id": "b16_ah_no", "question": "Will NVDA hit $150 in November?", "description": "Resolves Yes if any 1m candle high reaches $150 in ET. If canceled, after-hours does not count and resolves no.", "clobTokenIds": ["yb16_1", "nb16_1"]},
                {"id": "b16_pm_5050", "question": "Will NVDA hit $155 in November?", "description": "Resolves Yes if any 1m candle high reaches $155 in ET. If cancelled, pre-market does not resolve to YES; resolves 50-50.", "clobTokenIds": ["yb16_2", "nb16_2"]},
                {"id": "b16_exact_5050", "question": "Will NVDA hit $160 in November?", "description": "Resolves Yes if any 1m candle high reaches $160 in ET. Exact touch resolves 50-50.", "clobTokenIds": ["yb16_3", "nb16_3"]},
                {"id": "b16_ok_180", "question": "Will NVDA hit $180 in November?", "description": "Resolves Yes if any 1m candle high reaches $180 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yb16_4", "nb16_4"]},
                {"id": "b16_ok_200", "question": "Will NVDA hit $200 in November?", "description": "Resolves Yes if any 1m candle high reaches $200 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yb16_5", "nb16_5"]},
            ],
        }
        rungs_b16 = bo.parse_hit_event(ev_b16, "NVDA", "MONTHLY", "nvda-hit-nov16")
        self.assertEqual([r.market_id for r in rungs_b16], ["b16_ok_180", "b16_ok_200"], "B3_BAD_CANCEL_AND_EXACT_5050")
        rows_b16_pos = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.55 if r.strike == 180.0 else 0.25, "ask_no": 0.55 if r.strike == 180.0 else 0.40,
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
                "tz_tag": r.tz_tag, "oracle_feed": r.oracle_feed, "desc_rule_sig": r.desc_rule_sig,
            }
            for r in rungs_b16
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(rows_b16_pos, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)), 1, "B3_POS_CANON_CANCEL")

        # neg_risk=True + CANCEL_RESOLVES_NEITHER must classify as CANCEL_RESOLVES_NEITHER and be rejected
        self.assertEqual(r3._b3_classify_cancel_tag("if canceled, resolves neither.", True), "CANCEL_RESOLVES_NEITHER")
        rows_b16_nr_cnr = [
            {**rows_b16_pos[0], "neg_risk": True, "neg_risk_market_id": "nr_b16", "cancel_rule_tag": "CANCEL_RESOLVES_NEITHER"},
            {**rows_b16_pos[1], "neg_risk": True, "neg_risk_market_id": "nr_b16", "cancel_rule_tag": "CANCEL_RESOLVES_NEITHER"},
        ]
        self.assertEqual(bo.detect_barrier_monotonicity_boxes(rows_b16_nr_cnr, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True), [], "B3_NR_CANCEL_NEITHER_REJ")

        # 3. V7_FRECHET_POLYTOPE_ARB & V7_MBKT_INTERVAL_PARTITION (Iter 16)
        desc_mb16 = "Resolves by Binance BTCUSDT 1m candle close at 12:00 PM ET."
        d5_16 = _dyn_date(now_s, 5)
        m_mb16_rng = _mk_canon(mid="mb16_rng", q=f"Will BTC be between $84,000 and $86,000 on {d5_16}?", group_title="$84,000-$86,000", desc=desc_mb16, neg_risk=True, nr_gid="nr_mb16_1", yt="ymb16_r", nt="nmb16_r", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_mb16_gt80 = _mk_canon(mid="mb16_gt80", q=f"Will BTC be above $80,000 on {d5_16}?", desc=desc_mb16, neg_risk=True, nr_gid="nr_mb16_2", yt="ymb16_gt", nt="nmb16_gt", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_mb16_lt80 = _mk_canon(mid="mb16_lt80", q=f"Will BTC be below $80,000 on {d5_16}?", desc=desc_mb16, neg_risk=True, nr_gid="nr_mb16_2", yt="ymb16_lt", nt="nmb16_lt", fee_bps=0.0, end_ts=now_s + 86400.0)
        bks_mb16 = {
            "ymb16_r": _mk_book("ymb16_r", "mb16_rng", [(0.86, 100.0)], [(0.80, 100.0)], now_ts=now_s),
            "nmb16_r": _mk_book("nmb16_r", "mb16_rng", [(0.15, 100.0)], [(0.13, 100.0)], now_ts=now_s),
            "ymb16_gt": _mk_book("ymb16_gt", "mb16_gt80", [(0.30, 100.0)], [(0.28, 100.0)], now_ts=now_s),
            "nmb16_gt": _mk_book("nmb16_gt", "mb16_gt80", [(0.71, 100.0)], [(0.69, 100.0)], now_ts=now_s),
            "ymb16_lt": _mk_book("ymb16_lt", "mb16_lt80", [(0.71, 100.0)], [(0.50, 100.0)], now_ts=now_s),
            "nmb16_lt": _mk_book("nmb16_lt", "mb16_lt80", [(0.40, 100.0)], [(0.38, 100.0)], now_ts=now_s),
        }
        ver_mb16 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))
        for bad_mb_lbl, bad_clause in (("fat0", " Exact $85,000 => $0."), ("atp0", " At $85,000, pays $0.")):
            self.assertEqual(
                v7m.detect_m_bucket_interval_partition_arbs([_dc_replace(m_mb16_rng, description=desc_mb16 + bad_clause), m_mb16_gt80, m_mb16_lt80], bks_mb16, verifier=ver_mb16, now_ts=now_s),
                [],
                f"MBKT_1SIDE_{bad_mb_lbl}",
            )
            self.assertEqual(
                v7m.detect_m_bucket_interval_partition_arbs(
                    [
                        _dc_replace(m_mb16_rng, description=desc_mb16 + bad_clause),
                        _dc_replace(m_mb16_gt80, description=desc_mb16 + bad_clause),
                        _dc_replace(m_mb16_lt80, description=desc_mb16 + bad_clause),
                    ],
                    bks_mb16,
                    verifier=ver_mb16,
                    now_ts=now_s,
                ),
                [],
                f"MBKT_2SIDE_{bad_mb_lbl}",
            )
        res_mb16_pos = v7m.detect_m_bucket_interval_partition_arbs(
            [_dc_replace(m_mb16_rng, description=desc_mb16 + " Upper bound strictly less than $86,000 [L, U)."), m_mb16_gt80, m_mb16_lt80],
            bks_mb16,
            verifier=ver_mb16,
            now_ts=now_s,
        )
        self.assertTrue(any(r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B) for r in res_mb16_pos), "MBKT_POS_BENIGN_BOUND")

        ver_fr16 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr16 = "Official Reuters settlement criteria in ET."
        src_fr16 = "https://www.reuters.com"
        for lbl_fr16, q_ab, ev_ab, q_m, ev_m in (
            ("sol_vs_eth", "Will BTC reach $110,000 AND Fed cut 25bps?", "Solana Ecosystem", "Will BTC reach $110,000?", "Ethereum Ecosystem"),
            ("perp_vs_spot", "Will BTC reach $110,000 AND Fed cut 25bps?", "BTC Perpetual Futures", "Will BTC reach $110,000?", "BTC Spot"),
            ("adj_vs_gaap_eps", "Will NVDA beat $1.00 AND Fed cut 25bps?", "NVDA Adjusted EPS", "Will NVDA beat $1.00?", "NVDA GAAP EPS"),
            ("weekly_vs_monthly", "Will BTC reach $110,000 AND Fed cut 25bps?", "BTC Weekly", "Will BTC reach $110,000?", "BTC Monthly"),
        ):
            m1_f16 = _dc_replace(_mk_canon(mid=f"fr16_{lbl_fr16}_ab", event_id="ev_fr16", q=q_ab, desc=desc_fr16, src=src_fr16, yt=f"yf16_{lbl_fr16}_ab", nt=f"nf16_{lbl_fr16}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0, event_title=ev_ab)
            m2_f16 = _dc_replace(_mk_canon(mid=f"fr16_{lbl_fr16}_m", event_id="ev_fr16", q=q_m, desc=desc_fr16, src=src_fr16, yt=f"yf16_{lbl_fr16}_m", nt=f"nf16_{lbl_fr16}_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0, event_title=ev_m)
            bk_f16 = {
                f"yf16_{lbl_fr16}_ab": _mk_book(f"yf16_{lbl_fr16}_ab", m1_f16.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf16_{lbl_fr16}_ab": _mk_book(f"nf16_{lbl_fr16}_ab", m1_f16.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf16_{lbl_fr16}_m": _mk_book(f"yf16_{lbl_fr16}_m", m2_f16.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf16_{lbl_fr16}_m": _mk_book(f"nf16_{lbl_fr16}_m", m2_f16.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1_f16, m2_f16], bk_f16, ver_fr16, now_ts=now_s), [], lbl_fr16)

        # Same-event empty-desc UNSPECIFIED rejection + positive distinct formatting control
        m_emp_ab = _dc_replace(_mk_canon(mid="fr16_emp_ab", event_id="ev_fr16e", q="Will BTC reach $110,000 AND Fed cut 25bps?", desc="", src="", yt="yf16e_ab", nt="nf16e_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0, resolved_by="", event_title="Crypto Nov 25, 2026")
        m_emp_m = _dc_replace(_mk_canon(mid="fr16_emp_m", event_id="ev_fr16e", q="Will BTC reach $110,000?", desc="", src="", yt="yf16e_m", nt="nf16e_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0, resolved_by="", event_title="Will Crypto November 25, 2026")
        bk_emp16 = {
            "yf16e_ab": _mk_book("yf16e_ab", "fr16_emp_ab", [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nf16e_ab": _mk_book("nf16e_ab", "fr16_emp_ab", [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yf16e_m": _mk_book("yf16e_m", "fr16_emp_m", [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nf16e_m": _mk_book("nf16e_m", "fr16_emp_m", [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m_emp_ab, m_emp_m], bk_emp16, ver_fr16, now_ts=now_s), [], "FRECHET_SAME_EVENT_EMPTY_DESC_UNSPEC")
        m_pos_ab = _dc_replace(m_emp_ab, description=desc_fr16, resolution_source=src_fr16, resolved_by="0xResolver")
        m_pos_m = _dc_replace(m_emp_m, description=desc_fr16, resolution_source=src_fr16, resolved_by="0xResolver")
        self.assertEqual(len(r3.extract_frechet_conjunction_candidates([m_pos_ab, m_pos_m], bk_emp16, ver_fr16, now_ts=now_s)), 1, "FRECHET_POS_BENIGN_DATE_FMT")

        # 4. GAS_CROSS_HORIZON_AND_LADDER_R0 (Iter 16)
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g16 = {t: _mk_book(t, "g16", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg16_a", "ng16_a", "yg16_b", "ng16_b")}
        m_g16_base = _dc_replace(_mk_canon(mid="g16_base", event_id="ev_g16", q="Will US regular gas hit $3.50 in May 2026?", desc="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg16_a", nt="ng16_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")

        scrape_calls_g16 = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls_g16.append(1)):
            for lbl_g16, clause_g16 in (
                ("pays_zero", "Exact $3.50 pays zero."),
                ("pays_out_0", "Exact $3.50 pays out $0."),
                ("fat_arrow_0", "Exact $3.50 => $0."),
                ("res_no_at", "Resolves No at $3.50."),
                ("res_no_for", "Resolves No for $3.50."),
                ("at_comma_no", "At $3.50, resolves NO."),
                ("cancel_unless", "If canceled, resolves 50-50 unless OPEC cuts."),
            ):
                ma_gte = _dc_replace(m_g16_base, market_id=f"g16_{lbl_g16}_a", question="Will US regular gas be $3.50 or higher in May 2026?", description=m_g16_base.description + " " + clause_g16)
                mb_gte = _dc_replace(m_g16_base, market_id=f"g16_{lbl_g16}_b", question="Will US regular gas be $3.50 or higher in May 2026?", yes_token_id="yg16_b", no_token_id="ng16_b")
                self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([ma_gte, mb_gte], bks_g16, verifier=ver_may, now_ts=now_may), [], f"GAS_GTE_{lbl_g16}")
                ma_rng = _dc_replace(m_g16_base, market_id=f"g16_{lbl_g16}_r", question="Will US regular gas be between $3.50 and $3.60 in May 2026?", description=m_g16_base.description + " " + clause_g16)
                self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([ma_rng, mb_gte], bks_g16, verifier=ver_may, now_ts=now_may), [], f"GAS_RNG_{lbl_g16}")

            pg16_gt = macro._parse_gas_energy_contract(
                _dc_replace(m_g16_base, market_id="g16_gt_at", question="Will US regular gas be above $3.50 in May 2026?", description=m_g16_base.description + " At $3.50, resolves NO."),
                extract_auth_fn=dls.extract_resolution_authority_signature, extract_tz_fn=dls.extract_timezone_signature, extract_exc_fn=dls.extract_exception_clause_signature,
            )
            self.assertIsNotNone(pg16_gt, "GAS_GT_AT_RESOLVES_NO")
            self.assertEqual(pg16_gt.comp, "GT", "GAS_GT_AT_RESOLVES_NO")

            # Gas positive controls: wk_mo & canonical cancel boilerplate
            m_g16_wk = _dc_replace(m_g16_base, market_id="g16_wk", question="Will US regular gas hit $3.60 week of May 4, 2026?", start_ts=_dt(2026, 5, 4, 0, 0, tzinfo=ny).timestamp(), end_ts=_dt(2026, 5, 10, 23, 59, 59, tzinfo=ny).timestamp())
            m_g16_mo = _dc_replace(m_g16_base, market_id="g16_mo", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg16_b", no_token_id="ng16_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g16_wk, m_g16_mo], bks_g16, verifier=ver_may, now_ts=now_may)), 1, "GAS16_POS_WK_MO")
            m_g16_ca = _dc_replace(m_g16_base, market_id="g16_ca", question="Will US regular gas hit $3.60 in May 2026?", description=m_g16_base.description + " If canceled, resolves 50-50.")
            m_g16_cb = _dc_replace(m_g16_base, market_id="g16_cb", question="Will US regular gas hit $3.40 in May 2026?", description=m_g16_base.description + " If the market is canceled, this market resolves 50-50.", yes_token_id="yg16_b", no_token_id="ng16_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g16_ca, m_g16_cb], bks_g16, verifier=ver_may, now_ts=now_may)), 1, "GAS16_POS_CANON_CANCEL")
            m_g16_cc = _dc_replace(m_g16_base, market_id="g16_cc", question="Will US regular gas hit $3.60 in May 2026?", description=m_g16_base.description + " In the event of cancellation, resolves 50-50.")
            m_g16_cd = _dc_replace(m_g16_base, market_id="g16_cd", question="Will US regular gas hit $3.40 in May 2026?", description=m_g16_base.description + " In the event of cancellation, resolves 50-50.", yes_token_id="yg16_b", no_token_id="ng16_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g16_cc, m_g16_cd], bks_g16, verifier=ver_may, now_ts=now_may)), 1, "GAS16_POS_EVENT_CANCEL")
        self.assertEqual(scrape_calls_g16, [])

        # 5. DLS Strike & WX (Iter 16)
        desc_bin16 = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        m_ge85_16 = _mk_canon(mid="s16_ge85", event_id="ev_s16", q="Will BTC close $85,000 or higher?", desc=desc_bin16, yt="ys16_ge", nt="ns16_ge", end_ts=now_s + 86400.0)
        for lbl_s16, desc_s16 in (
            ("settles_at_0", desc_bin16 + " Exact $85,000 settles at $0."),
            ("pays_out_0", desc_bin16 + " Exact $85,000 pays out $0."),
            ("pays_zero", desc_bin16 + " Exact $85,000 pays zero."),
            ("yields_0", desc_bin16 + " Exact $85,000 yields $0."),
            ("fat_arrow_0", desc_bin16 + " Exact $85,000 => $0."),
            ("colon_0", desc_bin16 + " Exact $85,000: 0."),
            ("eq_0", desc_bin16 + " Exact $85,000 = $0."),
            ("arrow_0", desc_bin16 + " Exact $85,000 -> $0."),
            ("disqualified", desc_bin16 + " Exact $85,000 is disqualified."),
            ("at_pays_0", desc_bin16 + " At $85,000, pays $0."),
        ):
            self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid=f"s16_gte_{lbl_s16}", q="Will BTC close $85,000 or higher?", desc=desc_s16, yt="ys16_x", nt="ns16_x", end_ts=now_s + 86400.0)), f"STRIKE_GTE_{lbl_s16}")
            m_ab16 = _mk_canon(mid=f"s16_ab_{lbl_s16}", event_id="ev_s16", q="Will BTC close above $85,000?", desc=desc_s16, yt="ys16_ab", nt="ns16_ab", end_ts=now_s + 86400.0)
            c_ab16 = dls.parse_strike_contract(m_ab16)
            if lbl_s16 == "disqualified":
                self.assertIsNone(c_ab16, f"STRIKE_GT_{lbl_s16}")
            else:
                self.assertIsNotNone(c_ab16, f"STRIKE_GT_{lbl_s16}")
                self.assertEqual(c_ab16.comparator, "GT", f"STRIKE_GT_{lbl_s16}")
            bks_f16 = {
                "ys16_ab": _mk_book("ys16_ab", m_ab16.market_id, [(0.40, 60.0)], now_ts=now_s), "ns16_ab": _mk_book("ns16_ab", m_ab16.market_id, [(0.70, 60.0)], now_ts=now_s),
                "ys16_ge": _mk_book("ys16_ge", "s16_ge85", [(0.70, 60.0)], now_ts=now_s), "ns16_ge": _mk_book("ns16_ge", "s16_ge85", [(0.40, 60.0)], now_ts=now_s),
            }
            opps_f16, _ = dls.detect_family_f_price_strike_ladders([m_ab16, m_ge85_16], bks_f16, now_ts=now_s)
            self.assertEqual([o for o in opps_f16 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F_{lbl_s16}")

        # Strike group_item_title date conflict + Dec 31 ET rollover & DOGE $0.50 positive controls
        self.assertIsNone(
            dls.parse_strike_contract(_mk_canon(mid="s16_gl_dt", q="Will BTC close > $85,000 on Nov 30, 2026?", group_title="Nov 15: > $85,000", desc=desc_bin16, yt="ys16g", nt="ns16g", end_ts=_dt(2026, 11, 30, 23, 59, tzinfo=ny).timestamp())),
            "STRIKE_GL_DATE_CONFLICT",
        )
        c_doge16 = dls.parse_strike_contract(_mk_canon(mid="s16_doge_pos", q="Will DOGE close above $0.50?", desc="Resolves per Binance DOGEUSDT 1m candle close at 12:00 PM ET.", yt="yd16", nt="nd16", end_ts=now_s + 86400.0))
        self.assertIsNotNone(c_doge16, "STRIKE_POS_DOGE_050")
        self.assertEqual((c_doge16.comparator, c_doge16.strike_low), ("GT", 0.50))
        c_dec31 = dls.parse_strike_contract(_mk_canon(mid="s16_dec31_et", q="Will BTC close above $85,000 on Dec 31?", group_title="Dec 31: > $85,000", desc=desc_bin16, yt="y31", nt="n31", end_ts=_dt(2027, 1, 1, 4, 59, 59, tzinfo=_tz.utc).timestamp()))
        self.assertIsNotNone(c_dec31, "STRIKE_POS_DEC31_ET_ROLLOVER")

        def _mk_wx16(mid: str, q: str, *, gl: str = "", desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees in ET.", nr_gid: str = "nr_wx16", yt: str = "yw16_1", nt: str = "nw16_1") -> dls.CanonicalBinaryMarket:
            m = _mk_canon(mid=mid, event_id="ev_wx16", q=q, group_title=gl, desc=desc, src="https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", neg_risk=True, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp())
            return _dc_replace(m, event_title=q)

        m_wx16_ge = _mk_wx16("wx16_ge72", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", nr_gid="nr_wx16_ge", yt="yw16_ge", nt="nw16_ge")
        for lbl_w16, clause_w16 in (
            ("settles_at_0", "72°F settles at $0."),
            ("pays_out_0", "72°F pays out $0."),
            ("pays_zero", "72°F pays zero."),
            ("yields_0", "72°F yields $0."),
            ("fat_arrow_0", "72°F => $0."),
            ("colon_0", "72°F: 0."),
            ("eq_0", "72°F = $0."),
            ("arrow_0", "72°F -> $0."),
            ("disqualified", "72°F is disqualified."),
            ("at_pays_0", "At 72°F, pays $0."),
        ):
            self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx16(f"wx16_gte_{lbl_w16}", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground KLGA in ET. " + clause_w16)), f"WX_GTE_{lbl_w16}")
            m_wx16_gt = _mk_wx16(f"wx16_gt_{lbl_w16}", "Will KLGA highest temperature on May 20, 2026 be higher than 72°F?", desc="Resolves per Weather Underground KLGA in ET. " + clause_w16, nr_gid="nr_wx16_gt", yt="yw16_gt", nt="nw16_gt")
            pw_gt16 = dls.parse_weather_measurable_contract(m_wx16_gt)
            if lbl_w16 == "disqualified":
                self.assertIsNone(pw_gt16, f"WX_GT_{lbl_w16}")
            else:
                self.assertIsNotNone(pw_gt16, f"WX_GT_{lbl_w16}")
                self.assertEqual(pw_gt16.comparator, "GT", f"WX_GT_{lbl_w16}")
            bks_w16 = {
                "yw16_gt": _mk_book("yw16_gt", m_wx16_gt.market_id, [(0.35, 60.0)], now_ts=now_s), "nw16_gt": _mk_book("nw16_gt", m_wx16_gt.market_id, [(0.65, 60.0)], now_ts=now_s),
                "yw16_ge": _mk_book("yw16_ge", m_wx16_ge.market_id, [(0.65, 60.0)], now_ts=now_s), "nw16_ge": _mk_book("nw16_ge", m_wx16_ge.market_id, [(0.35, 60.0)], now_ts=now_s),
            }
            opps_w16, _ = dls.detect_family_h_weather_measurable([m_wx16_gt, m_wx16_ge], bks_w16)
            self.assertEqual([o for o in opps_w16 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_H_{lbl_w16}")

        # WX BARE_EXACT desc inequality rejection
        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx16("wx16_bare_ineq", "Will KLGA highest temperature on May 20, 2026 be 72°F?", desc="Resolves per Weather Underground KLGA in ET. 72°F or higher resolves YES.")), "WX_BARE_EXACT_DESC_INEQ")

        # WX 0°C and 12:00 PM ET positive controls
        pw_0c = dls.parse_weather_measurable_contract(_mk_wx16("wx16_0c", "Will KLGA highest temperature on May 20, 2026 be 0°C or higher?", desc="Resolves per Weather Underground KLGA in ET at 12:00 PM ET. Below 0°C settles at $0."))
        self.assertIsNotNone(pw_0c, "WX_POS_0C_12PM")
        self.assertEqual((pw_0c.comparator, pw_0c.unit, pw_0c.low_val), ("GTE", "C", 0.0))

    def test_37_iter17_structural_grammar_and_cross_leg_parity(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt, timezone as _tz
        import src.polymarket_research.tradfi_sports_zero_fee_engine as ts

        ny = macro.NY_TZ
        now_s = time.time()

        # 1. CM_B3_PYTH (Iter 17): date/clock/cross-event/after-hours/month-start/realistic CVH/ImportError
        # 1a. _NAMED_WEEK_RE "November 2026" must parse to Nov 1, 2026 00:00 ET (not Nov 20!)
        nov_start_expected = _dt(2026, 11, 1, 0, 0, tzinfo=ny).timestamp()
        nov_end_expected = _dt(2026, 11, 30, 23, 59, 59, tzinfo=ny).timestamp()
        self.assertEqual(
            ts.infer_named_period_start_ts(
                "Will NVDA hit $200 in trading session of November 2026?",
                "Resolves Yes if any Pyth 1m candle high reaches $200 in November 2026.",
                nov_end_expected,
            ),
            nov_start_expected,
            "NAMED_WEEK_RE_NOVEMBER_2026",
        )

        # 1b. by Nov 15 vs in November rejection under monthly endDate + 5:00 PM ET / after-hours / on Nov 15 in close
        ev_py_trap_hit = {
            "id": "ev_py17_hit_trap",
            "slug": "nvda-pyth-hit-17",
            "title": "NVDA Pyth Hit November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "resolutionSource": "https://pyth.network",
            "markets": [
                {"id": "p17_by15", "conditionId": "0xp17_1", "question": "Will NVDA hit above $190 by Nov 15?", "groupItemTitle": "↑ $190", "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $190 in November in ET.", "clobTokenIds": ["yp17_1", "np17_1"]},
                {"id": "p17_ok", "conditionId": "0xp17_2", "question": "Will NVDA hit above $190 in November?", "groupItemTitle": "↑ $190", "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $190 in November in ET.", "clobTokenIds": ["yp17_2", "np17_2"]},
            ],
        }
        self.assertEqual([r.market_id for r in ts.parse_pyth_hit_event(ev_py_trap_hit, "NVDA", "MONTHLY", "nvda-pyth-hit-17")], ["p17_ok"], "CH1_PYTH_HIT_TRAP")

        ev_py_trap_close = {
            "id": "ev_py17_close_trap",
            "slug": "nvda-pyth-close-17",
            "title": "NVDA Pyth Close November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "resolutionSource": "https://pyth.network",
            "markets": [
                {"id": "pc17_5pm", "conditionId": "0xpc17_1", "question": "Will NVDA close above $200 on Nov 30, 2026 at 5:00 PM ET?", "description": "Resolves Yes if Pyth closing price on Nov 30, 2026 is above $200 in ET.", "clobTokenIds": ["ypc17_1", "npc17_1"]},
                {"id": "pc17_ah", "conditionId": "0xpc17_2", "question": "Will NVDA close above $200 on Nov 30, 2026?", "description": "Resolves Yes if Pyth closing price in after-hours on Nov 30, 2026 is above $200 in ET.", "clobTokenIds": ["ypc17_2", "npc17_2"]},
                {"id": "pc17_nov15", "conditionId": "0xpc17_3", "question": "Will NVDA close above $200 on Nov 15, 2026?", "description": "Resolves Yes if Pyth closing price on Nov 15, 2026 is above $200 in ET.", "clobTokenIds": ["ypc17_3", "npc17_3"]},
                {"id": "pc17_ok", "conditionId": "0xpc17_4", "question": "Will NVDA close above $200 on Nov 30, 2026?", "description": "Resolves Yes if Pyth closing price on Nov 30, 2026 is above $200 in ET.", "clobTokenIds": ["ypc17_4", "npc17_4"]},
            ],
        }
        self.assertEqual([r.market_id for r in ts.parse_pyth_close_event(ev_py_trap_close, "NVDA", "nvda-pyth-close-17")], ["pc17_ok"], "CH1_PYTH_CLOSE_TRAP")

        # 1c. Cross-event 50_50 and empty neg_risk_market_id rejection in cal & cvh
        def _mk_py17(mid: str, *, ev_id: str = "ev_p17", strike: float = 190.0, st: float = now_s - 7200.0, en: float = now_s + 86400.0, nr: bool = False, nrm: str = "", ctag: str = "50_50", ask_y: float = 0.45, ask_n: float = 0.45) -> dict:
            return {
                "asset": "NVDA", "event_id": ev_id, "series_slug": "nvda-pyth",
                "market_id": mid, "condition_id": f"0x{mid}", "direction": "UP",
                "is_downward": False, "strike": strike, "yes_token": f"y_{mid}", "no_token": f"n_{mid}",
                "ask_yes": ask_y, "ask_no": ask_n, "start_ts": st, "end_ts": en,
                "fee_rate": 0.0, "fee_exponent": 1.0, "neg_risk": nr, "neg_risk_market_id": nrm,
                "uma_resolution_status": "", "cancel_rule_tag": ctag, "tz_tag": "ET", "oracle_feed": "PYTH",
                "desc_rule_sig": "resolves yes if <obs> <up_pred> <k> in et",
                "question": f"Will NVDA hit ${strike}?", "description": "Resolves Yes if Pyth 1m candle high reaches $190 in ET.",
            }
        self.assertEqual(
            ts.detect_pyth_calendar_inclusion_boxes(
                [_mk_py17("cal_x1", ev_id="ev_a", st=now_s - 7200.0, en=now_s + 172800.0), _mk_py17("cal_x2", ev_id="ev_b", st=now_s - 3600.0, en=now_s + 86400.0)],
                max_box_cost_net=0.994, now_ts=now_s, require_identity=False,
            ),
            [],
            "PYTH_CAL_CROSS_EV_50_50",
        )
        self.assertEqual(
            ts.detect_pyth_close_vs_hit_boxes(
                [_mk_py17("cvh_x1", ev_id="ev_a", strike=200.0)],
                [_mk_py17("cvh_x2", ev_id="ev_b", strike=190.0, st=now_s - 7200.0, en=now_s + 172800.0)],
                now_ts=now_s, max_box_cost_net=0.994, require_identity=False,
            ),
            [],
            "PYTH_CVH_CROSS_EV_50_50",
        )
        self.assertEqual(
            ts.detect_pyth_calendar_inclusion_boxes(
                [_mk_py17("cal_nr1", nr=True, nrm="", ctag="NEGRISK_NO", st=now_s - 7200.0, en=now_s + 172800.0), _mk_py17("cal_nr2", nr=True, nrm="", ctag="NEGRISK_NO", st=now_s - 3600.0, en=now_s + 86400.0)],
                max_box_cost_net=0.994, now_ts=now_s, require_identity=False,
            ),
            [],
            "PYTH_CAL_NR_EMPTY_GID",
        )

        # 1d. Realistic end-to-end CVH_REALISTIC_POS == 1 (parse_pyth_hit_event + parse_pyth_close_event -> detect_pyth_close_vs_hit_boxes without hardcoded desc_rule_sig)
        now_nov = _dt(2026, 11, 20, 12, 0, tzinfo=ny).timestamp()
        ev_real_cvh = {
            "id": "ev_real_cvh17",
            "slug": "nvda-nov-17",
            "title": "NVDA November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T21:00:00Z",
            "resolutionSource": "https://pyth.network",
            "markets": [
                {
                    "id": "rcvh_hit_190", "conditionId": "0xrh17",
                    "question": "Will NVDA hit $190 in November?", "groupItemTitle": "↑ $190",
                    "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $190 in November in ET. If canceled, resolves 50-50.",
                    "clobTokenIds": ["yrh17", "nrh17"],
                    "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T21:00:00Z",
                    "feeType": "zero_fees",
                },
                {
                    "id": "rcvh_close_200", "conditionId": "0xrc17",
                    "question": "Will NVDA close above $200 on Nov 30, 2026?",
                    "description": "Resolves Yes if Pyth closing price is above $200 on Nov 30, 2026 in ET. If canceled, resolves 50-50.",
                    "clobTokenIds": ["yrc17", "nrc17"],
                    "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T21:00:00Z",
                    "feeType": "zero_fees",
                },
            ],
        }
        r_real_h = ts.parse_pyth_hit_event(ev_real_cvh, "NVDA", "MONTHLY", "nvda-nov-17")
        r_real_c = ts.parse_pyth_close_event(ev_real_cvh, "NVDA", "nvda-nov-17")
        self.assertEqual([r.market_id for r in r_real_h], ["rcvh_hit_190"], "CVH_REALISTIC_HIT_PARSE")
        self.assertEqual([r.market_id for r in r_real_c], ["rcvh_close_200"], "CVH_REALISTIC_CLOSE_PARSE")
        def _rung_to_row(r_obj, *, is_close: bool) -> dict:
            return {
                "asset": r_obj.asset, "event_id": r_obj.event_id, "series_slug": r_obj.series_slug,
                "market_id": r_obj.market_id, "condition_id": r_obj.condition_id,
                "direction": "UP" if not is_close else ("DOWN" if r_obj.is_downward else "UP"),
                "is_downward": bool(getattr(r_obj, "is_downward", False)),
                "strike": r_obj.strike, "yes_token": r_obj.yes_token, "no_token": r_obj.no_token,
                "ask_yes": 0.45, "ask_no": 0.45,
                "start_ts": float(getattr(r_obj, "start_ts", now_nov - 3600.0)),
                "end_ts": float(r_obj.end_ts),
                "fee_rate": float(r_obj.fee_rate), "fee_exponent": float(r_obj.fee_exponent),
                "neg_risk": bool(r_obj.neg_risk), "neg_risk_market_id": str(r_obj.neg_risk_market_id),
                "uma_resolution_status": str(r_obj.uma_resolution_status),
                "cancel_rule_tag": str(r_obj.cancel_rule_tag),
                "tz_tag": str(r_obj.tz_tag), "oracle_feed": str(r_obj.oracle_feed),
                "desc_rule_sig": str(r_obj.desc_rule_sig),
                "question": r_obj.question,
                "description": str(getattr(r_obj, "description", "") or ""),
            }
        cvh_real_res = ts.detect_pyth_close_vs_hit_boxes(
            [_rung_to_row(r_real_c[0], is_close=True)],
            [_rung_to_row(r_real_h[0], is_close=False)],
            now_ts=now_nov, max_box_cost_net=0.994, require_identity=True,
        )
        self.assertEqual(len(cvh_real_res), 1, "CVH_REALISTIC_POS")

        with patch.dict(sys.modules, {"src.polymarket_research.r3_pure_r0_models": None}):
            self.assertEqual(ts.parse_pyth_hit_event(ev_real_cvh, "NVDA", "MONTHLY", "nvda-nov-17"), [], "CVH_HIT_IMPORTERR")
            self.assertEqual(ts.parse_pyth_close_event(ev_real_cvh, "NVDA", "nvda-nov-17"), [], "CVH_CLOSE_IMPORTERR")
            self.assertEqual(ts.detect_pyth_close_vs_hit_boxes([_rung_to_row(r_real_c[0], is_close=True)], [_rung_to_row(r_real_h[0], is_close=False)], now_ts=now_nov, max_box_cost_net=0.994, require_identity=True), [], "CVH_BOX_IMPORTERR")

        # 2. B3 & V7_MBKT / ZGAP / V7_FRECHET (Iter 17)
        self.assertEqual(r3._b3_classify_cancel_tag("If canceled, resolves as no.", False), "CANCEL_RESOLVES_NO", "B3_CANCEL_RESOLVES_AS_NO")
        self.assertEqual(r3._b3_classify_cancel_tag("If canceled, resolves as neither.", False), "CANCEL_RESOLVES_NEITHER", "B3_CANCEL_NEITHER_NR_FALSE")
        self.assertEqual(r3._b3_classify_cancel_tag("If canceled, resolves as neither.", True), "CANCEL_RESOLVES_NEITHER", "B3_CANCEL_NEITHER_NR_TRUE")

        ev_b17 = {
            "id": "ev_b17",
            "slug": "doge-hit-nov17",
            "title": "DOGE Hit November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "resolutionSource": "https://www.binance.com",
            "markets": [
                {"id": "b17_neither_f", "question": "Will DOGE hit $0.40 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.40 in ET. If canceled, resolves as neither.", "negRisk": False, "clobTokenIds": ["yb17_1", "nb17_1"]},
                {"id": "b17_neither_t", "question": "Will DOGE hit $0.42 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.42 in ET. If canceled, resolves as neither.", "negRisk": True, "negRiskMarketID": "nr_b17", "clobTokenIds": ["yb17_2", "nb17_2"]},
                {"id": "b17_half_pay", "question": "Will DOGE hit $0.44 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.44 in ET. Hitting the barrier pays $0.5.", "clobTokenIds": ["yb17_3", "nb17_3"]},
                {"id": "b17_ah_ign", "question": "Will DOGE hit $0.46 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.46 in ET. After-hours prices are ignored.", "clobTokenIds": ["yb17_4", "nb17_4"]},
                {"id": "b17_and_conj", "question": "Will DOGE hit $0.48 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.48 and BTC hits $100,000 in ET.", "clobTokenIds": ["yb17_5", "nb17_5"]},
                {"id": "b17_ok1", "question": "Will DOGE hit $0.50 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.50 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yb17_6", "nb17_6"]},
                {"id": "b17_ok2", "question": "Will DOGE hit $0.60 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.60 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yb17_7", "nb17_7"]},
            ],
        }
        rungs_b17 = bo.parse_hit_event(ev_b17, "DOGE", "MONTHLY", "doge-hit-nov17")
        self.assertEqual([r.market_id for r in rungs_b17], ["b17_ok1", "b17_ok2"], "B3_ADV_AND_DOGE_050_POS")
        rows_b17_pos = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.55 if r.strike == 0.50 else 0.25, "ask_no": 0.55 if r.strike == 0.50 else 0.40,
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
                "tz_tag": r.tz_tag, "oracle_feed": r.oracle_feed, "desc_rule_sig": r.desc_rule_sig,
            }
            for r in rungs_b17
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(rows_b17_pos, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)), 1, "B3_DOGE_050_BOX_POS")

        # V7_MBKT / ZGAP / V7_FRECHET (Iter 17): ADV_MBKT_EV_TITLE, CANCEL_RESOLVES_NEITHER, fractional/half/push/tie/cents/unit parity
        desc_mb17 = "Resolves by Binance BTCUSDT 1m candle close at 12:00 PM ET."
        d5_17 = _dyn_date(now_s, 5)
        m_mb17_rng = _mk_canon(mid="mb17_rng", q=f"Will BTC be between $84,000 and $86,000 on {d5_17}?", group_title="$84,000-$86,000", desc=desc_mb17, neg_risk=True, nr_gid="nr_mb17_1", yt="ymb17_r", nt="nmb17_r", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_mb17_gt80 = _mk_canon(mid="mb17_gt80", q=f"Will BTC be above $80,000 on {d5_17}?", desc=desc_mb17, neg_risk=True, nr_gid="nr_mb17_2", yt="ymb17_gt", nt="nmb17_gt", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_mb17_lt80 = _mk_canon(mid="mb17_lt80", q=f"Will BTC be below $80,000 on {d5_17}?", desc=desc_mb17, neg_risk=True, nr_gid="nr_mb17_2", yt="ymb17_lt", nt="nmb17_lt", fee_bps=0.0, end_ts=now_s + 86400.0)
        bks_mb17 = {
            "ymb17_r": _mk_book("ymb17_r", "mb17_rng", [(0.86, 100.0)], [(0.80, 100.0)], now_ts=now_s),
            "nmb17_r": _mk_book("nmb17_r", "mb17_rng", [(0.15, 100.0)], [(0.13, 100.0)], now_ts=now_s),
            "ymb17_gt": _mk_book("ymb17_gt", "mb17_gt80", [(0.30, 100.0)], [(0.28, 100.0)], now_ts=now_s),
            "nmb17_gt": _mk_book("nmb17_gt", "mb17_gt80", [(0.71, 100.0)], [(0.69, 100.0)], now_ts=now_s),
            "ymb17_lt": _mk_book("ymb17_lt", "mb17_lt80", [(0.71, 100.0)], [(0.50, 100.0)], now_ts=now_s),
            "nmb17_lt": _mk_book("nmb17_lt", "mb17_lt80", [(0.40, 100.0)], [(0.38, 100.0)], now_ts=now_s),
        }
        ver_mb17 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))
        self.assertEqual(
            v7m.detect_m_bucket_interval_partition_arbs(
                [_dc_replace(m_mb17_rng, event_title="Solana Ecosystem"), _dc_replace(m_mb17_gt80, event_title="Ethereum Ecosystem"), _dc_replace(m_mb17_lt80, event_title="Ethereum Ecosystem")],
                bks_mb17, verifier=ver_mb17, now_ts=now_s,
            ),
            [],
            "ADV_MBKT_EV_TITLE",
        )
        self.assertEqual(
            v7m.detect_m_bucket_interval_partition_arbs(
                [
                    _dc_replace(m_mb17_rng, neg_risk=False, neg_risk_market_id="", description=desc_mb17 + " If canceled, resolves neither."),
                    _dc_replace(m_mb17_gt80, neg_risk=False, neg_risk_market_id="", description=desc_mb17 + " If canceled, resolves neither."),
                    _dc_replace(m_mb17_lt80, neg_risk=False, neg_risk_market_id="", description=desc_mb17 + " If canceled, resolves neither."),
                ],
                bks_mb17, verifier=ver_mb17, now_ts=now_s,
            ),
            [],
            "MBKT_CANCEL_RESOLVES_NEITHER",
        )
        for bad_v7_lbl, bad_v7_cl in (
            ("half_pay", " Exact $85,000 pays $0.5."),
            ("50_cents", " Exact $85,000 pays 50 cents."),
            ("push", " Exact $85,000 is a push."),
            ("tie", " Exact $85,000 is a tie."),
            ("nothing", " Exact $85,000 pays nothing."),
            ("forfeits", " Exact $85,000 forfeits."),
        ):
            self.assertEqual(
                v7m.detect_m_bucket_interval_partition_arbs(
                    [_dc_replace(m_mb17_rng, description=desc_mb17 + bad_v7_cl), m_mb17_gt80, m_mb17_lt80],
                    bks_mb17, verifier=ver_mb17, now_ts=now_s,
                ),
                [],
                f"MBKT_{bad_v7_lbl}",
            )
        # Unit parity mismatch in V7_MBKT (EUR vs USD)
        self.assertEqual(
            v7m.detect_m_bucket_interval_partition_arbs(
                [_dc_replace(m_mb17_rng, question=f"Will BTC be between €84,000 and €86,000 on {d5_17}?", group_item_title="€84,000-€86,000"), m_mb17_gt80, m_mb17_lt80],
                bks_mb17, verifier=ver_mb17, now_ts=now_s,
            ),
            [],
            "MBKT_UNIT_EUR_VS_USD",
        )

        # Direct ZGAP checks (without rule_issues_fn): CANCEL_RESOLVES_NEITHER, unit parity, event_title parity, payout/half/tie
        p_z_gt = dls.parse_strike_contract(m_mb17_gt80)
        p_z_lt = dls.parse_strike_contract(m_mb17_lt80)
        self.assertIsNotNone(p_z_gt)
        self.assertIsNotNone(p_z_lt)
        m_z_cn_gt = _dc_replace(p_z_gt.market, neg_risk=False, neg_risk_market_id="", description=desc_mb17 + " If canceled, resolves neither.")
        m_z_cn_lt = _dc_replace(p_z_lt.market, neg_risk=False, neg_risk_market_id="", description=desc_mb17 + " If canceled, resolves neither.")
        self.assertEqual(m_z_cn_gt.cancel_rule_tag, "CANCEL_RESOLVES_NEITHER")
        self.assertEqual(
            r3.extract_crypto_range_above_zero_gap_pairs(
                [
                    _dc_replace(p_z_gt, market=m_z_cn_gt),
                    _dc_replace(p_z_lt, market=m_z_cn_lt),
                ],
                bks_mb17, ver_mb17,
            ),
            [],
            "ZGAP_CANCEL_RESOLVES_NEITHER",
        )
        self.assertEqual(
            r3.extract_crypto_range_above_zero_gap_pairs(
                [
                    _dc_replace(p_z_gt, market=_dc_replace(p_z_gt.market, event_title="Solana Ecosystem")),
                    _dc_replace(p_z_lt, market=_dc_replace(p_z_lt.market, event_title="Ethereum Ecosystem")),
                ],
                bks_mb17, ver_mb17,
            ),
            [],
            "ZGAP_EVENT_TITLE_PARITY",
        )
        self.assertEqual(
            r3.extract_crypto_range_above_zero_gap_pairs(
                [
                    _dc_replace(p_z_gt, market=_dc_replace(p_z_gt.market, description=desc_mb17 + " Exact $80,000 pays $0.5.")),
                    p_z_lt,
                ],
                bks_mb17, ver_mb17,
            ),
            [],
            "ZGAP_HALF_PAYOUT",
        )
        self.assertEqual(
            r3.extract_crypto_range_above_zero_gap_pairs(
                [
                    _dc_replace(p_z_gt, market=_dc_replace(p_z_gt.market, question=f"Will BTC be above €80,000 on {d5_17}?")),
                    p_z_lt,
                ],
                bks_mb17, ver_mb17,
            ),
            [],
            "ZGAP_UNIT_PARITY",
        )

        # V7_FRECHET: CANCEL_RESOLVES_NEITHER & 50 cents / push / tie / half / nothing / forfeits
        ver_fr17 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr17 = "Official Reuters settlement criteria in ET."
        src_fr17 = "https://www.reuters.com"
        for lbl_fr17, mod_fr_ab, mod_fr_m in (
            ("cancel_neither", {"description": desc_fr17 + " If canceled, resolves neither."}, {"description": desc_fr17 + " If canceled, resolves neither."}),
            ("50_cents", {"description": desc_fr17 + " Tie pays 50 cents."}, {}),
            ("half", {"description": desc_fr17 + " Tie pays half."}, {}),
            ("push", {"description": desc_fr17 + " Exact match is a push."}, {}),
            ("forfeits", {"description": desc_fr17 + " Otherwise shares forfeit."}, {}),
        ):
            m1_f17 = _dc_replace(_mk_canon(mid=f"fr17_{lbl_fr17}_ab", event_id="ev_fr17", q="Will BTC reach $110,000 AND Fed cut 25bps?", desc=desc_fr17, src=src_fr17, yt=f"yf17_{lbl_fr17}_ab", nt=f"nf17_{lbl_fr17}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0, **mod_fr_ab)
            m2_f17 = _dc_replace(_mk_canon(mid=f"fr17_{lbl_fr17}_m", event_id="ev_fr17", q="Will BTC reach $110,000?", desc=desc_fr17, src=src_fr17, yt=f"yf17_{lbl_fr17}_m", nt=f"nf17_{lbl_fr17}_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0, **mod_fr_m)
            bk_f17 = {
                f"yf17_{lbl_fr17}_ab": _mk_book(f"yf17_{lbl_fr17}_ab", m1_f17.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf17_{lbl_fr17}_ab": _mk_book(f"nf17_{lbl_fr17}_ab", m1_f17.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf17_{lbl_fr17}_m": _mk_book(f"yf17_{lbl_fr17}_m", m2_f17.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf17_{lbl_fr17}_m": _mk_book(f"nf17_{lbl_fr17}_m", m2_f17.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1_f17, m2_f17], bk_f17, ver_fr17, now_ts=now_s), [], f"FRECHET_{lbl_fr17}")

        # 3. GAS_R0 (Iter 17)
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_10_end = _dt(2026, 5, 10, 23, 59, 59, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g17 = {t: _mk_book(t, "g17", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg17_a", "ng17_a", "yg17_b", "ng17_b")}
        m_g17_base = _dc_replace(_mk_canon(mid="g17_base", event_id="ev_g17", q="Will US regular gas hit $3.50 in May 2026?", desc="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg17_a", nt="ng17_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")
        m_eu17 = _dc_replace(m_g17_base, market_id="g17_eu", event_id="ev_eu17", event_title="EU diesel May 2026", question="Will EU diesel hit 1,000 in May 2026?", description="Eurostat ARA diesel price in EUR per mt in CET.", resolution_source="https://ec.europa.eu/eurostat", fee_rate_bps=0.0)

        scrape_calls_g17 = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls_g17.append(1)):
            # Intervening subject: "At $3.50, this market resolves NO." preserved on GT, None on GTE/RANGE
            pg17_gt_ok = macro._parse_gas_energy_contract(
                _dc_replace(m_g17_base, market_id="g17_gt_this_mkt", question="Will US regular gas be above $3.50 in May 2026?", description=m_g17_base.description + " At $3.50, this market resolves NO."),
                extract_auth_fn=dls.extract_resolution_authority_signature, extract_tz_fn=dls.extract_timezone_signature, extract_exc_fn=dls.extract_exception_clause_signature,
            )
            self.assertIsNotNone(pg17_gt_ok, "GAS_GT_THIS_MKT_NO")
            self.assertEqual(pg17_gt_ok.comp, "GT", "GAS_GT_THIS_MKT_NO")

            for bad_gt_lbl, bad_gt_cl in (
                ("at_it_pays_0", "At $3.50, it pays $0."),
                ("for_mkt_settles_0", "For $3.50, the market settles at $0."),
                ("gt_exact_yes", "Exact $3.50 resolves YES."),
                ("gt_exact_360_no", "Exact $3.60: NO."),
                ("after_hours_ign", "After-hours prices are ignored."),
                ("remain_2d", "Price must remain above $3.60 for 2 days."),
            ):
                self.assertIsNone(
                    macro._parse_gas_energy_contract(
                        _dc_replace(m_g17_base, market_id=f"g17_gt_{bad_gt_lbl}", question="Will US regular gas be above $3.50 in May 2026?", description=m_g17_base.description + " " + bad_gt_cl),
                        extract_auth_fn=dls.extract_resolution_authority_signature, extract_tz_fn=dls.extract_timezone_signature, extract_exc_fn=dls.extract_exception_clause_signature,
                    ),
                    f"GAS_GT_REJ_{bad_gt_lbl}",
                )

            for g17_lbl, g17_q, g17_gl, g17_cl in (
                ("gte_this_mkt_no", "Will US regular gas be $3.50 or higher in May 2026?", "", "At $3.50, this market resolves NO."),
                ("rng_this_mkt_no", "Will US regular gas be between $3.50 and $3.60 in May 2026?", "", "At $3.50, this market resolves NO."),
                ("gte_at_it_pays_0", "Will US regular gas be $3.50 or higher in May 2026?", "", "At $3.50, it pays $0."),
                ("gte_for_settles_0", "Will US regular gas be $3.50 or higher in May 2026?", "", "For $3.50, the market settles at $0."),
                ("gte_nothing", "Will US regular gas be $3.50 or higher in May 2026?", "", "Exact $3.50 pays nothing."),
                ("gte_worth_nothing", "Will US regular gas be $3.50 or higher in May 2026?", "", "Exact $3.50 is worth nothing."),
                ("gte_forfeits", "Will US regular gas be $3.50 or higher in May 2026?", "", "Exact $3.50 forfeits."),
                ("gte_50_cents", "Will US regular gas be $3.50 or higher in May 2026?", "", "Exact $3.50 pays 50 cents."),
                ("gte_0_5", "Will US regular gas be $3.50 or higher in May 2026?", "", "Exact $3.50 pays $0.5."),
                ("gte_push", "Will US regular gas be $3.50 or higher in May 2026?", "", "Exact $3.50 is a push."),
                ("gte_tie", "Will US regular gas be $3.50 or higher in May 2026?", "", "Exact $3.50 ties."),
                ("me_hi_excl_yes", "Will US regular gas be between $3.50 and $3.60 in May 2026?", "", "Strictly below upper. Exact $3.60 resolves YES."),
                ("strictly_between", "Will US regular gas be strictly between $3.50 and $3.60 in May 2026?", "", ""),
                ("daily_bkt_plus_no", "Will US regular gas be $3.50+ on May 15, 2026?", "$3.50+", "At $3.50, this market resolves NO."),
                ("daily_bkt_rng_hi_excl", "Will US regular gas be $3.50-$3.60 on May 15, 2026?", "$3.50-$3.60", "Strictly below upper. Exact $3.60 resolves YES."),
            ):
                ma_17 = _dc_replace(m_g17_base, market_id=f"g17_{g17_lbl}_a", question=g17_q, group_item_title=g17_gl, description=m_g17_base.description + (" " + g17_cl if g17_cl else ""))
                mb_17 = _dc_replace(m_g17_base, market_id=f"g17_{g17_lbl}_b", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg17_b", no_token_id="ng17_b")
                self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([ma_17, mb_17], bks_g17, verifier=ver_may, now_ts=now_may), [], f"GAS17_{g17_lbl}")

            # Gas positive controls: wk_mo, utc8, eu_1000, real_pm_7, canonical cancel
            m_g17_wk = _dc_replace(m_g17_base, market_id="g17_wk", question="Will US regular gas hit $3.60 week of May 4, 2026?", start_ts=_dt(2026, 5, 4, 0, 0, tzinfo=ny).timestamp(), end_ts=may_10_end)
            m_g17_mo = _dc_replace(m_g17_base, market_id="g17_mo", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg17_b", no_token_id="ng17_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g17_wk, m_g17_mo], bks_g17, verifier=ver_may, now_ts=now_may)), 1, "GAS17_POS_WK_MO")
            m_g17_u8a = _dc_replace(m_g17_base, market_id="g17_u8a", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in UTC+8.")
            m_g17_u8b = _dc_replace(m_g17_base, market_id="g17_u8b", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in UTC+08:00.", yes_token_id="yg17_b", no_token_id="ng17_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g17_u8a, m_g17_u8b], bks_g17, verifier=ver_may, now_ts=now_may)), 1, "GAS17_POS_UTC8")
            m_g17_eua = _dc_replace(m_eu17, market_id="g17_eua", question="Will EU diesel hit 1,100 in May 2026?")
            m_g17_eub = _dc_replace(m_eu17, market_id="g17_eub", question="Will EU diesel hit 1,000 in May 2026?", yes_token_id="yg17_b", no_token_id="ng17_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g17_eua, m_g17_eub], bks_g17, verifier=ver_may, now_ts=now_may)), 1, "GAS17_POS_EU_1000")
            real_aaa17_mkts, real_aaa17_bks = [], {}
            for idx_r17, (rq17, rst17, ren17) in enumerate((
                ("Will US regular gas hit $3.90 in May 2026?", may_1_st, may_31_end),
                ("Will US regular gas hit $3.80 in May 2026?", may_1_st, may_31_end),
                ("Will US regular gas hit $3.70 in May 2026?", may_1_st, may_31_end),
                ("Will US regular gas hit $3.90 week of May 4, 2026?", _dt(2026, 5, 4, 0, 0, tzinfo=ny).timestamp(), may_10_end),
                ("Will US regular gas hit $3.80 week of May 4, 2026?", _dt(2026, 5, 4, 0, 0, tzinfo=ny).timestamp(), may_10_end),
                ("Will US regular gas hit $3.60 in May 2026?", may_1_st, may_31_end),
                ("Will US regular gas hit $3.50 in May 2026?", may_1_st, may_31_end),
            ), start=1):
                yt17, nt17 = f"y17r_{idx_r17}", f"n17r_{idx_r17}"
                real_aaa17_mkts.append(_dc_replace(m_g17_base, market_id=f"REAL17_PM_AAA_{idx_r17}", question=rq17, start_ts=rst17, end_ts=ren17, yes_token_id=yt17, no_token_id=nt17))
                real_aaa17_bks[yt17] = _mk_book(yt17, f"REAL17_PM_AAA_{idx_r17}", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
                real_aaa17_bks[nt17] = _mk_book(nt17, f"REAL17_PM_AAA_{idx_r17}", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may)
            self.assertGreaterEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0(real_aaa17_mkts, real_aaa17_bks, verifier=ver_may, now_ts=now_may)), 5, "GAS17_POS_REAL_PM_7")
            m_g17_ca = _dc_replace(m_g17_base, market_id="g17_ca", question="Will US regular gas hit $3.60 in May 2026?", description=m_g17_base.description + " If canceled, resolves 50-50.")
            m_g17_cb = _dc_replace(m_g17_base, market_id="g17_cb", question="Will US regular gas hit $3.40 in May 2026?", description=m_g17_base.description + " If canceled, resolves 50-50.", yes_token_id="yg17_b", no_token_id="ng17_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g17_ca, m_g17_cb], bks_g17, verifier=ver_may, now_ts=now_may)), 1, "GAS17_POS_CANON_CANCEL")
        self.assertEqual(scrape_calls_g17, [], "GAS_SCRAPE_CALLS_ZERO")

        # 4. DLS Strike & WX (Iter 17)
        desc_bin17 = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        # 4a. Strike has_q_negation boundary polarity
        self.assertIsNone(
            dls.parse_strike_contract(_mk_canon(mid="s17_not_ab_ex", q="Will BTC NOT close above $85,000?", desc=desc_bin17 + " Exact $85,000 resolves NO.", yt="ys17_na", nt="ns17_na", end_ts=now_s + 86400.0)),
            "STRIKE_NOT_ABOVE_EXACT_NO",
        )
        m_qneg_1 = _mk_canon(mid="s17_qn1", event_id="ev_s17_qn", q="Will BTC NOT close above $85,000?", desc=desc_bin17 + " Exact $85,000 resolves NO.", yt="yqn1", nt="nqn1", end_ts=now_s + 86400.0)
        m_qneg_2 = _mk_canon(mid="s17_qn2", event_id="ev_s17_qn", q="Will BTC close $85,000 or lower?", desc=desc_bin17, yt="yqn2", nt="nqn2", end_ts=now_s + 86400.0)
        bks_qn = {
            "yqn1": _mk_book("yqn1", "s17_qn1", [(0.45, 60.0)], now_ts=now_s), "nqn1": _mk_book("nqn1", "s17_qn1", [(0.45, 60.0)], now_ts=now_s),
            "yqn2": _mk_book("yqn2", "s17_qn2", [(0.45, 60.0)], now_ts=now_s), "nqn2": _mk_book("nqn2", "s17_qn2", [(0.45, 60.0)], now_ts=now_s),
        }
        opps_qn, _ = dls.detect_family_f_price_strike_ladders([m_qneg_1, m_qneg_2], bks_qn, now_ts=now_s)
        self.assertEqual([o for o in opps_qn if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "STRIKE_Q_NEG_DESC_FLIP_F3")

        # 4b. Strike RANGE intervening-subject ("At $85,000, this market resolves NO.", "At $85,000, it pays $0.") -> MBKT_AT_THIS_MKT_NO == []
        m_r_hi = _mk_canon(mid="s17_r_hi", event_id="ev_s17_r", q="Will BTC close $85,000 or higher?", desc=desc_bin17, neg_risk=True, nr_gid="nr_s17_r", yt="yr17_hi", nt="nr17_hi", end_ts=now_s + 86400.0)
        m_r_lo = _mk_canon(mid="s17_r_lo", event_id="ev_s17_r", q="Will BTC close $80,000 or higher?", desc=desc_bin17, neg_risk=True, nr_gid="nr_s17_r", yt="yr17_lo", nt="nr17_lo", end_ts=now_s + 86400.0)
        for lbl_rng_subj, cl_rng_subj in (
            ("at_this_mkt_no", "At $85,000, this market resolves NO."),
            ("at_it_pays_0", "At $85,000, it pays $0."),
            ("for_settles_0", "For $85,000, the market settles at $0."),
        ):
            m_rng_bad = _mk_canon(mid=f"s17_rng_{lbl_rng_subj}", event_id="ev_s17_r", q="Will BTC close between $80,000 and $85,000?", group_title="$80,000-$85,000", desc=desc_bin17 + " " + cl_rng_subj, neg_risk=True, nr_gid="nr_s17_r", yt="yr17_rg", nt="nr17_rg", end_ts=now_s + 86400.0)
            p_rng_bad = dls.parse_strike_contract(m_rng_bad)
            self.assertTrue(p_rng_bad is None or p_rng_bad.upper_inclusive is False, f"RNG_HI_EXCL_{lbl_rng_subj}")
            bks_rng_subj = {
                "yr17_rg": _mk_book("yr17_rg", m_rng_bad.market_id, [(0.86, 100.0)], [(0.80, 100.0)], now_ts=now_s),
                "nr17_rg": _mk_book("nr17_rg", m_rng_bad.market_id, [(0.15, 100.0)], [(0.13, 100.0)], now_ts=now_s),
                "yr17_hi": _mk_book("yr17_hi", "s17_r_hi", [(0.30, 100.0)], [(0.28, 100.0)], now_ts=now_s),
                "nr17_hi": _mk_book("nr17_hi", "s17_r_hi", [(0.71, 100.0)], [(0.69, 100.0)], now_ts=now_s),
                "yr17_lo": _mk_book("yr17_lo", "s17_r_lo", [(0.71, 100.0)], [(0.69, 100.0)], now_ts=now_s),
                "nr17_lo": _mk_book("nr17_lo", "s17_r_lo", [(0.30, 100.0)], [(0.28, 100.0)], now_ts=now_s),
            }
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([m_rng_bad, m_r_hi, m_r_lo], bks_rng_subj, verifier=ver_mb17, now_ts=now_s), [], f"MBKT_AT_THIS_MKT_NO_{lbl_rng_subj}")

        # 4c. Strike q/gl clocks (12:00 PM vs 4:00 PM / EOD) & gl TZ (Nov 30 PT vs ET)
        m_clk_12 = _mk_canon(mid="s17_clk12", event_id="ev_s17_clk", q="Will BTC close above $85,000 on Nov 30, 2026 at 12:00 PM?", desc="Resolves per Binance BTCUSDT 1m candle close in ET.", yt="yc17_12", nt="nc17_12", end_ts=_dt(2026, 11, 30, 23, 59, tzinfo=ny).timestamp())
        m_clk_4 = _mk_canon(mid="s17_clk4", event_id="ev_s17_clk", q="Will BTC close above $80,000 on Nov 30, 2026 at 4:00 PM?", desc="Resolves per Binance BTCUSDT 1m candle close in ET.", yt="yc17_4", nt="nc17_4", end_ts=_dt(2026, 11, 30, 23, 59, tzinfo=ny).timestamp())
        c_clk12, c_clk4 = dls.parse_strike_contract(m_clk_12), dls.parse_strike_contract(m_clk_4)
        self.assertIsNotNone(c_clk12)
        self.assertIsNotNone(c_clk4)
        self.assertNotEqual(c_clk12.cutoff_ts_utc, c_clk4.cutoff_ts_utc, "STRIKE_Q_CLOCKS_12_VS_4")
        bks_clk17 = {
            "yc17_12": _mk_book("yc17_12", "s17_clk12", [(0.40, 60.0)], now_ts=now_s), "nc17_12": _mk_book("nc17_12", "s17_clk12", [(0.50, 60.0)], now_ts=now_s),
            "yc17_4": _mk_book("yc17_4", "s17_clk4", [(0.50, 60.0)], now_ts=now_s), "nc17_4": _mk_book("nc17_4", "s17_clk4", [(0.40, 60.0)], now_ts=now_s),
        }
        self.assertEqual([o for o in dls.detect_family_f_price_strike_ladders([m_clk_12, m_clk_4], bks_clk17, now_ts=now_s)[0] if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "STRIKE_Q_12_VS_4_F")
        m_gl_eod = _mk_canon(mid="s17_gleod", event_id="ev_s17_clk", q="Will BTC close above $80,000 on Nov 30, 2026?", group_title="Nov 30 EOD: >$80,000", desc="Resolves per Binance BTCUSDT 1m candle close in ET.", yt="yc17_4", nt="nc17_4", end_ts=_dt(2026, 11, 30, 23, 59, tzinfo=ny).timestamp())
        self.assertEqual([o for o in dls.detect_family_f_price_strike_ladders([m_clk_12, m_gl_eod], bks_clk17, now_ts=now_s)[0] if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "STRIKE_GL_12_VS_EOD_F")
        m_gl_pt = _mk_canon(mid="s17_glpt", event_id="ev_s17_tz", q="Will BTC close above $80,000 on Nov 30, 2026?", group_title="Nov 30 PT: >$80,000", desc="Resolves per Binance BTCUSDT 1m candle close.", yt="yc17_4", nt="nc17_4", end_ts=_dt(2026, 11, 30, 23, 59, tzinfo=ny).timestamp())
        self.assertEqual([o for o in dls.detect_family_f_price_strike_ladders([m_clk_12, m_gl_pt], bks_clk17, now_ts=now_s)[0] if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "STRIKE_GL_PT_VS_ET")

        # 4d. Strike non-full-payouts (50 cents, $0.5, push, tie, nothing, worth nothing) + DOGE $0.50 & Dec 31 ET rollover positive controls
        for lbl_s17, cl_s17 in (
            ("50_cents", "Exact $85,000 pays 50 cents."),
            ("0_5", "Exact $85,000 pays $0.5."),
            ("push", "Exact $85,000 is a push."),
            ("tie", "Exact $85,000 is a tie."),
            ("nothing", "Exact $85,000 pays nothing."),
            ("worth_nothing", "Exact $85,000 is worth nothing."),
        ):
            self.assertIsNone(
                dls.parse_strike_contract(_mk_canon(mid=f"s17_np_{lbl_s17}", q="Will BTC close $85,000 or higher?", desc=desc_bin17 + " " + cl_s17, yt="ys17n", nt="ns17n", end_ts=now_s + 86400.0)),
                f"STRIKE_NP_{lbl_s17}",
            )
        c_doge17 = dls.parse_strike_contract(_mk_canon(mid="s17_doge_pos", q="Will DOGE close above $0.50?", desc="Resolves per Binance DOGEUSDT 1m candle close at 12:00 PM ET.", yt="yd17", nt="nd17", end_ts=now_s + 86400.0))
        self.assertIsNotNone(c_doge17)
        self.assertEqual((c_doge17.comparator, c_doge17.strike_low), ("GT", 0.50), "STRIKE_POS_DOGE_050")
        c_dec31_17 = dls.parse_strike_contract(_mk_canon(mid="s17_dec31_17", q="Will BTC close above $85,000 on Dec 31?", group_title="Dec 31: > $85,000", desc=desc_bin17, yt="y31_17", nt="n31_17", end_ts=_dt(2027, 1, 1, 4, 59, 59, tzinfo=_tz.utc).timestamp()))
        self.assertIsNotNone(c_dec31_17)
        self.assertEqual(c_dec31_17.cutoff_ts_utc, _dt(2026, 12, 31, 12, 0, 0, tzinfo=ny).timestamp(), "STRIKE_POS_DEC31_ET")

        # 4e. WX RANGE open-threshold desc, BARE_EXACT, and non-full-payouts + 0°C 12:00 PM ET positive control
        def _mk_wx17(mid: str, q: str, *, gl: str = "", desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees in ET.", nr_gid: str = "nr_wx17", yt: str = "yw17_1", nt: str = "nw17_1") -> dls.CanonicalBinaryMarket:
            m = _mk_canon(mid=mid, event_id="ev_wx17", q=q, group_title=gl, desc=desc, src="https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", neg_risk=True, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp())
            return _dc_replace(m, event_title=q)

        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx17("wx17_gl_rng_q_bare", "Will KLGA highest temperature on May 20, 2026 be 72°F?", gl="72-73°F", desc="Resolves per Weather Underground KLGA in ET. 72°F or higher resolves YES.")), "WX_gl_range_q_bare")
        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx17("wx17_q_rng_open_desc", "Will KLGA highest temperature on May 20, 2026 be 72-73°F?", gl="72-73°F", desc="Resolves per Weather Underground KLGA in ET. 72°F or higher resolves YES.")), "WX_q_range_open_desc")
        for bare_lbl, bare_q in (
            ("and_up", "Will KLGA highest temperature on May 20, 2026 be 72°F and up?"),
            ("upwards_of", "Will KLGA highest temperature on May 20, 2026 be upwards of 72°F?"),
            ("minimum", "Will KLGA highest temperature on May 20, 2026 be minimum 72°F?"),
        ):
            self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx17(f"wx17_bare_{bare_lbl}", bare_q)), f"WX_BARE_{bare_lbl}")
        for lbl_w17, cl_w17 in (
            ("50_cents", "72°F pays 50 cents."),
            ("0_5", "72°F pays $0.5."),
            ("push", "72°F is a push."),
            ("tie", "72°F is a tie."),
            ("nothing", "72°F pays nothing."),
            ("worth_nothing", "72°F is worth nothing."),
        ):
            self.assertIsNone(
                dls.parse_weather_measurable_contract(_mk_wx17(f"wx17_np_{lbl_w17}", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground KLGA in ET. " + cl_w17)),
                f"WX_NP_{lbl_w17}",
            )
        pw17_0c = dls.parse_weather_measurable_contract(_mk_wx17("wx17_0c", "Will KLGA highest temperature on May 20, 2026 be 0°C or higher?", desc="Resolves per Weather Underground KLGA in ET at 12:00 PM ET. Below 0°C settles at $0."))
        self.assertIsNotNone(pw17_0c)
        self.assertEqual((pw17_0c.comparator, pw17_0c.unit, pw17_0c.low_val), ("GTE", "C", 0.0), "WX17_POS_0C_12PM")

    def test_38_iter18_true_positive_whitelist_and_4field_symmetry(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt, timezone as _tz
        import src.polymarket_research.tradfi_sports_zero_fee_engine as ts

        ny = macro.NY_TZ
        now_s = time.time()
        now_nov = _dt(2026, 11, 20, 12, 0, tzinfo=ny).timestamp()

        # 1. CM_B3_PYTH (Iter 18): 4:00 PM PT, by/on or before Nov 30 close, empty event_id 50_50,
        #    unconditional cancel (N/A / False / expire worthless), unknown non-boilerplate, CVH_REALISTIC_POS == 1
        ev_py18_close = {
            "id": "ev_py18_close",
            "slug": "nvda-pyth-close-18",
            "title": "NVDA Pyth Close November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T21:00:00Z",
            "resolutionSource": "https://pyth.network",
            "markets": [
                {"id": "pc18_pt", "conditionId": "0xpc18_1", "question": "Will NVDA close above $200 on Nov 30, 2026 at 4:00 PM PT?", "description": "Resolves Yes if Pyth closing price on Nov 30, 2026 is above $200.", "clobTokenIds": ["ypc18_1", "npc18_1"]},
                {"id": "pc18_by", "conditionId": "0xpc18_2", "question": "Will NVDA close above $200 by Nov 30, 2026?", "description": "Resolves Yes if Pyth closing price on Nov 30, 2026 is above $200 in ET.", "clobTokenIds": ["ypc18_2", "npc18_2"]},
                {"id": "pc18_oob", "conditionId": "0xpc18_3", "question": "Will NVDA close above $200 on or before Nov 30, 2026?", "description": "Resolves Yes if Pyth closing price on Nov 30, 2026 is above $200 in ET.", "clobTokenIds": ["ypc18_3", "npc18_3"]},
                {"id": "pc18_na", "conditionId": "0xpc18_4", "question": "Will NVDA close above $200 on Nov 30, 2026?", "description": "Resolves Yes if Pyth closing price on Nov 30, 2026 is above $200 in ET. Canceled markets resolve as N/A.", "clobTokenIds": ["ypc18_4", "npc18_4"]},
                {"id": "pc18_false", "conditionId": "0xpc18_5", "question": "Will NVDA close above $200 on Nov 30, 2026?", "description": "Resolves Yes if Pyth closing price on Nov 30, 2026 is above $200 in ET. Canceled markets resolve as False.", "clobTokenIds": ["ypc18_5", "npc18_5"]},
                {"id": "pc18_worthless", "conditionId": "0xpc18_6", "question": "Will NVDA close above $200 on Nov 30, 2026?", "description": "Resolves Yes if Pyth closing price on Nov 30, 2026 is above $200 in ET. Canceled markets expire worthless.", "clobTokenIds": ["ypc18_6", "npc18_6"]},
                {"id": "pc18_unk", "conditionId": "0xpc18_7", "question": "Will NVDA close above $200 on Nov 30, 2026?", "description": "Resolves Yes if Pyth closing price on Nov 30, 2026 is above $200 in ET. Dividend adjustments apply.", "clobTokenIds": ["ypc18_7", "npc18_7"]},
                {"id": "pc18_ok", "conditionId": "0xpc18_8", "question": "Will NVDA close above $200 on Nov 30, 2026?", "description": "Resolves Yes if Pyth closing price is above $200 on Nov 30, 2026 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["ypc18_8", "npc18_8"], "feeType": "zero_fees"},
            ],
        }
        self.assertEqual([r.market_id for r in ts.parse_pyth_close_event(ev_py18_close, "NVDA", "nvda-pyth-close-18")], ["pc18_ok"], "PYTH18_CLOSE_FILTER")

        ev_py18_hit = {
            "id": "ev_py18_hit",
            "slug": "nvda-pyth-hit-18",
            "title": "NVDA Pyth Hit November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T21:00:00Z",
            "resolutionSource": "https://pyth.network",
            "markets": [
                {"id": "ph18_na", "conditionId": "0xph18_1", "question": "Will NVDA hit $190 in November?", "groupItemTitle": "↑ $190", "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $190 in November in ET. Canceled markets resolve as N/A.", "clobTokenIds": ["yph18_1", "nph18_1"]},
                {"id": "ph18_unk", "conditionId": "0xph18_2", "question": "Will NVDA hit $190 in November?", "groupItemTitle": "↑ $190", "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $190 in November in ET. Special circuit breaker applies.", "clobTokenIds": ["yph18_2", "nph18_2"]},
                {"id": "ph18_ok", "conditionId": "0xph18_3", "question": "Will NVDA hit $190 in November?", "groupItemTitle": "↑ $190", "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $190 in November in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yph18_3", "nph18_3"], "feeType": "zero_fees"},
            ],
        }
        r_py18_h = ts.parse_pyth_hit_event(ev_py18_hit, "NVDA", "MONTHLY", "nvda-pyth-hit-18")
        r_py18_c = ts.parse_pyth_close_event(ev_py18_close, "NVDA", "nvda-pyth-close-18")
        self.assertEqual([r.market_id for r in r_py18_h], ["ph18_ok"], "PYTH18_HIT_FILTER")

        def _py_row_18(r_obj, *, is_close: bool, ev_id: str | None = None) -> dict:
            return {
                "asset": r_obj.asset, "event_id": (r_obj.event_id if ev_id is None else ev_id), "series_slug": r_obj.series_slug,
                "market_id": r_obj.market_id, "condition_id": r_obj.condition_id,
                "direction": "UP" if not is_close else ("DOWN" if r_obj.is_downward else "UP"),
                "is_downward": bool(getattr(r_obj, "is_downward", False)),
                "strike": r_obj.strike, "yes_token": r_obj.yes_token, "no_token": r_obj.no_token,
                "ask_yes": 0.45, "ask_no": 0.45,
                "start_ts": float(getattr(r_obj, "start_ts", now_nov - 3600.0)),
                "end_ts": float(r_obj.end_ts),
                "fee_rate": float(r_obj.fee_rate), "fee_exponent": float(r_obj.fee_exponent),
                "neg_risk": bool(r_obj.neg_risk), "neg_risk_market_id": str(r_obj.neg_risk_market_id),
                "uma_resolution_status": str(r_obj.uma_resolution_status),
                "cancel_rule_tag": str(r_obj.cancel_rule_tag),
                "tz_tag": str(r_obj.tz_tag), "oracle_feed": str(r_obj.oracle_feed),
                "desc_rule_sig": str(r_obj.desc_rule_sig),
                "question": r_obj.question, "description": str(getattr(r_obj, "description", "") or ""),
            }

        # Empty event_id == "" 50_50 rejection (even with require_identity=False) + CVH_REALISTIC_POS == 1
        self.assertEqual(
            ts.detect_pyth_close_vs_hit_boxes(
                [_py_row_18(r_py18_c[0], is_close=True, ev_id="")],
                [_py_row_18(r_py18_h[0], is_close=False, ev_id="")],
                now_ts=now_nov, max_box_cost_net=0.994, require_identity=False,
            ),
            [],
            "PYTH18_EMPTY_EV_5050_CVH",
        )
        self.assertEqual(
            ts.detect_pyth_calendar_inclusion_boxes(
                [
                    {**_py_row_18(r_py18_h[0], is_close=False, ev_id=""), "market_id": "cal18_l", "start_ts": now_nov - 7200.0, "end_ts": now_nov + 172800.0},
                    {**_py_row_18(r_py18_h[0], is_close=False, ev_id=""), "market_id": "cal18_s", "start_ts": now_nov - 3600.0, "end_ts": now_nov + 86400.0},
                ],
                max_box_cost_net=0.994, now_ts=now_nov, require_identity=False,
            ),
            [],
            "PYTH18_EMPTY_EV_5050_CAL",
        )
        self.assertEqual(
            len(ts.detect_pyth_close_vs_hit_boxes([_py_row_18(r_py18_c[0], is_close=True)], [_py_row_18(r_py18_h[0], is_close=False, ev_id=r_py18_c[0].event_id)], now_ts=now_nov, max_box_cost_net=0.994, require_identity=True)),
            1,
            "CVH_REALISTIC_POS",
        )

        # 2. B3 (Iter 18): unconditional cancel (N/A / False / worthless), multi-touch/duration, 50¢. / ¢50, unknown non-boilerplate, DOGE $0.50 positive control
        ev_b18 = {
            "id": "ev_b18",
            "slug": "doge-hit-nov18",
            "title": "DOGE Hit November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "resolutionSource": "https://www.binance.com",
            "markets": [
                {"id": "b18_na", "question": "Will DOGE hit $0.40 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.40 in ET. Canceled markets resolve as N/A.", "clobTokenIds": ["yb18_1", "nb18_1"]},
                {"id": "b18_false", "question": "Will DOGE hit $0.41 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.41 in ET. Canceled markets resolve as False.", "clobTokenIds": ["yb18_2", "nb18_2"]},
                {"id": "b18_worthless", "question": "Will DOGE hit $0.42 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.42 in ET. Canceled markets expire worthless.", "clobTokenIds": ["yb18_3", "nb18_3"]},
                {"id": "b18_3x", "question": "Will DOGE hit $0.43 in November?", "description": "Resolves Yes if 1m candle high reaches $0.43 three times in ET.", "clobTokenIds": ["yb18_4", "nb18_4"]},
                {"id": "b18_dur", "question": "Will DOGE hit $0.44 in November?", "description": "Resolves Yes if price reaches $0.44 for 5 minutes in ET.", "clobTokenIds": ["yb18_5", "nb18_5"]},
                {"id": "b18_50c", "question": "Will DOGE hit $0.45 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.45 in ET. Exact hit pays 50¢.", "clobTokenIds": ["yb18_6", "nb18_6"]},
                {"id": "b18_c50", "question": "Will DOGE hit $0.46 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.46 in ET. Exact hit pays ¢50.", "clobTokenIds": ["yb18_7", "nb18_7"]},
                {"id": "b18_unk", "question": "Will DOGE hit $0.47 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.47 in ET. Special liquidity holiday adjustment applies.", "clobTokenIds": ["yb18_8", "nb18_8"]},
                {"id": "b18_ok1", "question": "Will DOGE hit $0.50 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.50 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yb18_9", "nb18_9"]},
                {"id": "b18_ok2", "question": "Will DOGE hit $0.60 in November?", "description": "Resolves Yes if any 1m candle high reaches $0.60 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yb18_10", "nb18_10"]},
            ],
        }
        rungs_b18 = bo.parse_hit_event(ev_b18, "DOGE", "MONTHLY", "doge-hit-nov18")
        self.assertEqual([r.market_id for r in rungs_b18], ["b18_ok1", "b18_ok2"], "B3_18_FILTER_AND_DOGE_050")
        rows_b18_pos = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.55 if r.strike == 0.50 else 0.25, "ask_no": 0.55 if r.strike == 0.50 else 0.40,
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
                "tz_tag": r.tz_tag, "oracle_feed": r.oracle_feed, "desc_rule_sig": r.desc_rule_sig,
            }
            for r in rungs_b18
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(rows_b18_pos, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)), 1, "B3_18_DOGE_050_POS")

        # 3. V7_MBKT / ZGAP / V7_FRECHET (Iter 18): 50¢., 1/2, 50%, 25c, pro forma, post-split, globally, on-chain, vice versa,
        #    empty event_id 50_50, unknown non-boilerplate sentences, FRECHET_POS == 1 + MBKT_POS == 2
        desc_mb18 = "Resolves by Binance BTCUSDT 1m candle close at 12:00 PM ET."
        d5_18 = _dyn_date(now_s, 5)
        m_mb18_rng = _mk_canon(mid="mb18_rng", q=f"Will BTC be between $84,000 and $86,000 on {d5_18}?", group_title="$84,000-$86,000", desc=desc_mb18, neg_risk=True, nr_gid="nr_mb18_1", yt="ymb18_r", nt="nmb18_r", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_mb18_gt80 = _mk_canon(mid="mb18_gt80", q=f"Will BTC be above $80,000 on {d5_18}?", desc=desc_mb18, neg_risk=True, nr_gid="nr_mb18_2", yt="ymb18_gt", nt="nmb18_gt", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_mb18_lt80 = _mk_canon(mid="mb18_lt80", q=f"Will BTC be below $80,000 on {d5_18}?", desc=desc_mb18, neg_risk=True, nr_gid="nr_mb18_2", yt="ymb18_lt", nt="nmb18_lt", fee_bps=0.0, end_ts=now_s + 86400.0)
        bks_mb18 = {
            "ymb18_r": _mk_book("ymb18_r", "mb18_rng", [(0.86, 100.0)], [(0.80, 100.0)], now_ts=now_s),
            "nmb18_r": _mk_book("nmb18_r", "mb18_rng", [(0.15, 100.0)], [(0.13, 100.0)], now_ts=now_s),
            "ymb18_gt": _mk_book("ymb18_gt", "mb18_gt80", [(0.30, 100.0)], [(0.28, 100.0)], now_ts=now_s),
            "nmb18_gt": _mk_book("nmb18_gt", "mb18_gt80", [(0.71, 100.0)], [(0.69, 100.0)], now_ts=now_s),
            "ymb18_lt": _mk_book("ymb18_lt", "mb18_lt80", [(0.50, 100.0)], [(0.48, 100.0)], now_ts=now_s),
            "nmb18_lt": _mk_book("nmb18_lt", "mb18_lt80", [(0.52, 100.0)], [(0.50, 100.0)], now_ts=now_s),
        }
        ver_mb18 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))
        for bad_v7_18_lbl, bad_v7_18_cl in (
            ("50_cent_dot", " Exact $85,000 pays 50¢."),
            ("half_frac", " Exact $85,000 pays 1/2."),
            ("50_pct", " Exact $85,000 pays 50%."),
            ("25c", " Exact $85,000 pays 25c."),
            ("unk_non_bp", " Special holiday variance applies."),
        ):
            self.assertEqual(
                v7m.detect_m_bucket_interval_partition_arbs(
                    [_dc_replace(m_mb18_rng, description=desc_mb18 + bad_v7_18_cl), m_mb18_gt80, m_mb18_lt80],
                    bks_mb18, verifier=ver_mb18, now_ts=now_s,
                ),
                [],
                f"MBKT18_{bad_v7_18_lbl}",
            )
            self.assertEqual(
                v7m.detect_m_bucket_interval_partition_arbs(
                    [
                        _dc_replace(m_mb18_rng, description=desc_mb18 + bad_v7_18_cl),
                        _dc_replace(m_mb18_gt80, description=desc_mb18 + bad_v7_18_cl),
                        _dc_replace(m_mb18_lt80, description=desc_mb18 + bad_v7_18_cl),
                    ],
                    bks_mb18, verifier=ver_mb18, now_ts=now_s,
                ),
                [],
                f"MBKT18_2SIDE_{bad_v7_18_lbl}",
            )

        # Empty event_id 50_50 rejection in MBKT & ZGAP (realistic arb cost 0.55 > 0.50 partial void floor)
        bks_mb18_empty = {
            **bks_mb18,
            "ymb18_gt": _mk_book("ymb18_gt", "mb18_gt80", [(0.40, 100.0)], [(0.38, 100.0)], now_ts=now_s),
            "nmb18_gt": _mk_book("nmb18_gt", "mb18_gt80", [(0.71, 100.0)], [(0.55, 100.0)], now_ts=now_s),
        }
        self.assertEqual(
            v7m.detect_m_bucket_interval_partition_arbs(
                [
                    _dc_replace(m_mb18_rng, event_id="", neg_risk=False, neg_risk_market_id=""),
                    _dc_replace(m_mb18_gt80, event_id="", neg_risk=False, neg_risk_market_id=""),
                    _dc_replace(m_mb18_lt80, event_id="", neg_risk=False, neg_risk_market_id=""),
                ],
                bks_mb18_empty, verifier=ver_mb18, now_ts=now_s,
            ),
            [],
            "MBKT18_EMPTY_EV_5050",
        )
        p18_gt = dls.parse_strike_contract(_dc_replace(m_mb18_gt80, event_id="", neg_risk=False, neg_risk_market_id=""))
        p18_lt = dls.parse_strike_contract(_dc_replace(m_mb18_lt80, event_id="", neg_risk=False, neg_risk_market_id=""))
        self.assertIsNotNone(p18_gt)
        self.assertIsNotNone(p18_lt)
        self.assertEqual(r3.extract_crypto_range_above_zero_gap_pairs([p18_gt, p18_lt], bks_mb18_empty, ver_mb18), [], "ZGAP18_EMPTY_EV_5050")

        # ZGAP payout rejections (50¢., 1/2, 50%, 25c)
        for bad_z_lbl, bad_z_cl in (("50_cent_dot", " Exact $80,000 pays 50¢."), ("half_frac", " Exact $80,000 pays 1/2."), ("50_pct", " Exact $80,000 pays 50%."), ("25c", " Exact $80,000 pays 25c.")):
            pz_bad = dls.parse_strike_contract(_dc_replace(m_mb18_gt80, description=desc_mb18 + bad_z_cl))
            if pz_bad is not None:
                self.assertEqual(r3.extract_crypto_range_above_zero_gap_pairs([pz_bad, dls.parse_strike_contract(m_mb18_lt80)], bks_mb18, ver_mb18), [], f"ZGAP18_{bad_z_lbl}")

        # MBKT_POS == 2 (NO([84k,86k))+YES(>80k) AND YES(<80k)+YES(>80k))
        mbkt18_pos = v7m.detect_m_bucket_interval_partition_arbs([m_mb18_rng, m_mb18_gt80, m_mb18_lt80], bks_mb18, verifier=ver_mb18, now_ts=now_s)
        self.assertEqual(len([r for r in mbkt18_pos if r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)]), 2, "MBKT_POS")

        # V7_FRECHET: pro forma, post-split, globally, on-chain, vice versa, 50¢., 1/2, 50%, 25c, empty event_id 50_50, unknown non-boilerplate, FRECHET_POS == 1
        ver_fr18 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr18 = "Official Reuters settlement criteria in ET."
        src_fr18 = "https://www.reuters.com"
        for lbl_fr18, q_ab18, q_m18, d_ab18, ev_ab18 in (
            ("50_cent", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", desc_fr18 + " Tie pays 50¢.", "ev_fr18"),
            ("half_frac", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", desc_fr18 + " Tie pays 1/2.", "ev_fr18"),
            ("50_pct", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", desc_fr18 + " Tie pays 50%.", "ev_fr18"),
            ("25c", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", desc_fr18 + " Tie pays 25c.", "ev_fr18"),
            ("pro_forma", "Will BTC reach $110,000 pro forma AND Fed cut 25bps?", "Will BTC reach $110,000?", desc_fr18, "ev_fr18"),
            ("post_split", "Will NVDA reach $200 post-split AND Fed cut 25bps?", "Will NVDA reach $200?", desc_fr18, "ev_fr18"),
            ("globally", "Will BTC reach $110,000 globally AND Fed cut 25bps?", "Will BTC reach $110,000?", desc_fr18, "ev_fr18"),
            ("on_chain", "Will BTC reach $110,000 on-chain AND Fed cut 25bps?", "Will BTC reach $110,000?", desc_fr18, "ev_fr18"),
            ("vice_versa", "Will BTC reach $110,000 AND Fed cut 25bps vice versa?", "Will BTC reach $110,000?", desc_fr18, "ev_fr18"),
            ("empty_ev", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", desc_fr18, ""),
            ("unk_desc", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", desc_fr18 + " Special committee waiver applies.", "ev_fr18"),
        ):
            m1_f18 = _dc_replace(_mk_canon(mid=f"fr18_{lbl_fr18}_ab", event_id=ev_ab18, q=q_ab18, desc=d_ab18, src=src_fr18, yt=f"yf18_{lbl_fr18}_ab", nt=f"nf18_{lbl_fr18}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
            m2_f18 = _dc_replace(_mk_canon(mid=f"fr18_{lbl_fr18}_m", event_id=ev_ab18, q=q_m18, desc=d_ab18 if lbl_fr18 == "unk_desc" else desc_fr18, src=src_fr18, yt=f"yf18_{lbl_fr18}_m", nt=f"nf18_{lbl_fr18}_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
            bk_f18 = {
                f"yf18_{lbl_fr18}_ab": _mk_book(f"yf18_{lbl_fr18}_ab", m1_f18.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf18_{lbl_fr18}_ab": _mk_book(f"nf18_{lbl_fr18}_ab", m1_f18.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf18_{lbl_fr18}_m": _mk_book(f"yf18_{lbl_fr18}_m", m2_f18.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf18_{lbl_fr18}_m": _mk_book(f"nf18_{lbl_fr18}_m", m2_f18.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1_f18, m2_f18], bk_f18, ver_fr18, now_ts=now_s), [], f"FRECHET18_{lbl_fr18}")

        m_fr18_pos_ab = _dc_replace(_mk_canon(mid="fr18_pos_ab", event_id="ev_fr18p", q="Will BTC reach $110,000 AND Fed cut 25bps?", desc=desc_fr18, src=src_fr18, yt="yf18p_ab", nt="nf18p_ab", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
        m_fr18_pos_m = _dc_replace(_mk_canon(mid="fr18_pos_m", event_id="ev_fr18p", q="Will BTC reach $110,000?", desc=desc_fr18, src=src_fr18, yt="yf18p_m", nt="nf18p_m", fee_bps=400.0, end_ts=now_s + 86400.0), start_ts=now_s - 3600.0)
        bk_fr18_pos = {
            "yf18p_ab": _mk_book("yf18p_ab", "fr18_pos_ab", [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nf18p_ab": _mk_book("nf18p_ab", "fr18_pos_ab", [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yf18p_m": _mk_book("yf18p_m", "fr18_pos_m", [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nf18p_m": _mk_book("nf18p_m", "fr18_pos_m", [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        self.assertEqual(len(r3.extract_frechet_conjunction_candidates([m_fr18_pos_ab, m_fr18_pos_m], bk_fr18_pos, ver_fr18, now_ts=now_s)), 1, "FRECHET_POS")

        # 4. GAS_R0 + Gamma "neither" (Iter 18)
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_10_end = _dt(2026, 5, 10, 23, 59, 59, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g18 = {t: _mk_book(t, "g18", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg18_a", "ng18_a", "yg18_b", "ng18_b")}

        raw_gas_neither = [
            {
                "id": "gn18_a", "conditionId": "0xgn18a", "question": "Will US regular gas hit $3.60 in May 2026?",
                "description": "AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Market resolves as neither if canceled.",
                "resolutionSource": "https://gasprices.aaa.com/", "clobTokenIds": ["yg18_a", "ng18_a"],
                "startDate": "2026-05-01T00:00:00Z", "endDate": "2026-05-31T23:59:59Z",
                "events": [{"id": "ev_gn18", "slug": "gas-gn18", "title": "US regular gas May 2026"}],
            },
            {
                "id": "gn18_b", "conditionId": "0xgn18b", "question": "Will US regular gas hit $3.40 in May 2026?",
                "description": "AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Market resolves as neither if canceled.",
                "resolutionSource": "https://gasprices.aaa.com/", "clobTokenIds": ["yg18_b", "ng18_b"],
                "startDate": "2026-05-01T00:00:00Z", "endDate": "2026-05-31T23:59:59Z",
                "events": [{"id": "ev_gn18", "slug": "gas-gn18", "title": "US regular gas May 2026"}],
            },
        ]
        canon_gn18 = dls.normalize_universe_to_canonical_markets(raw_gas_neither)
        self.assertEqual([m.cancel_rule_tag for m in canon_gn18], ["CANCEL_RESOLVES_NEITHER", "CANCEL_RESOLVES_NEITHER"], "GAMMA_NEITHER_TAG")

        m_g18_base = _dc_replace(_mk_canon(mid="g18_base", event_id="ev_g18", q="Will US regular gas hit $3.50 in May 2026?", desc="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg18_a", nt="ng18_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")
        m_eu18 = _dc_replace(m_g18_base, market_id="g18_eu", event_id="ev_eu18", event_title="EU diesel May 2026", question="Will EU diesel hit 1,000 in May 2026?", description="Eurostat ARA diesel price in EUR per mt in CET.", resolution_source="https://ec.europa.eu/eurostat", fee_rate_bps=0.0)

        scrape_calls_g18 = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls_g18.append(1)):
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0(canon_gn18, bks_g18, verifier=ver_may, now_ts=now_may), [], "GAS_NEITHER_FROM_GAMMA_OPPS")

            for g18_lbl, g18_q, g18_cl in (
                ("G1_eq_or_below_no", "Will US regular gas be $3.50 or higher in May 2026?", "Resolves no if equal to or below $3.50."),
                ("G2_eq_or_above_no", "Will US regular gas be $3.60 or lower in May 2026?", "Resolves no if equal to or above $3.60."),
                ("gte_above_350", "Will US regular gas be $3.50 or higher in May 2026?", "Resolves YES if above $3.50."),
                ("lte_below_360", "Will US regular gas be $3.60 or lower in May 2026?", "Resolves YES if below $3.60."),
                ("50_cent_dot", "Will US regular gas be $3.50 or higher in May 2026?", "At $3.50, payout is 50¢."),
                ("50_pct_dot", "Will US regular gas be $3.50 or higher in May 2026?", "At $3.50, payout is 50%."),
                ("half_frac_dot", "Will US regular gas be $3.50 or higher in May 2026?", "At $3.50, payout is 1/2."),
                ("unk_weekday", "Will US regular gas be $3.50 or higher in May 2026?", "Only weekday readings count."),
                ("unk_foo", "Will US regular gas be $3.50 or higher in May 2026?", "Foo bar baz."),
            ):
                ma_18 = _dc_replace(m_g18_base, market_id=f"g18_{g18_lbl}_a", question=g18_q, description=m_g18_base.description + " " + g18_cl)
                mb_18 = _dc_replace(m_g18_base, market_id=f"g18_{g18_lbl}_b", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg18_b", no_token_id="ng18_b")
                self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([ma_18, mb_18], bks_g18, verifier=ver_may, now_ts=now_may), [], f"GAS18_{g18_lbl}")

            # 4-field symmetric traps on GAS_R0
            for f_fld, f_val in (
                ("question", "Will US regular gas hit $3.60 in May 2026 (50% payout)?"),
                ("group_item_title", "$3.60 50¢"),
                ("event_title", "Texas state gas price averages May 2026"),
                ("description", m_g18_base.description + " Exact $3.60 pays 1/2."),
            ):
                kw_sym = {"question": "Will US regular gas hit $3.60 in May 2026?"}
                kw_sym[f_fld] = f_val
                ma_sym = _dc_replace(m_g18_base, market_id=f"g18_sym_{f_fld}", **kw_sym)
                mb_sym = _dc_replace(m_g18_base, market_id=f"g18_sym_{f_fld}_b", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg18_b", no_token_id="ng18_b")
                self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0([ma_sym, mb_sym], bks_g18, verifier=ver_may, now_ts=now_may), [], f"GAS18_4FLD_{f_fld}")

            # Gas positive controls: wk_mo, utc8, eu_1000, cancel, GT "At $3.50, this market resolves NO."
            pg18_gt = macro._parse_gas_energy_contract(
                _dc_replace(m_g18_base, market_id="g18_gt_ok", question="Will US regular gas be above $3.50 in May 2026?", description=m_g18_base.description + " At $3.50, this market resolves NO."),
                extract_auth_fn=dls.extract_resolution_authority_signature, extract_tz_fn=dls.extract_timezone_signature, extract_exc_fn=dls.extract_exception_clause_signature,
            )
            self.assertIsNotNone(pg18_gt, "GAS18_POS_GT_AT_NO")
            self.assertEqual(pg18_gt.comp, "GT", "GAS18_POS_GT_AT_NO")
            m_g18_wk = _dc_replace(m_g18_base, market_id="g18_wk", question="Will US regular gas hit $3.60 week of May 4, 2026?", start_ts=_dt(2026, 5, 4, 0, 0, tzinfo=ny).timestamp(), end_ts=may_10_end)
            m_g18_mo = _dc_replace(m_g18_base, market_id="g18_mo", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg18_b", no_token_id="ng18_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g18_wk, m_g18_mo], bks_g18, verifier=ver_may, now_ts=now_may)), 1, "GAS18_POS_WK_MO")
            m_g18_u8a = _dc_replace(m_g18_base, market_id="g18_u8a", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in UTC+8.")
            m_g18_u8b = _dc_replace(m_g18_base, market_id="g18_u8b", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in UTC+08:00.", yes_token_id="yg18_b", no_token_id="ng18_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g18_u8a, m_g18_u8b], bks_g18, verifier=ver_may, now_ts=now_may)), 1, "GAS18_POS_UTC8")
            m_g18_eua = _dc_replace(m_eu18, market_id="g18_eua", question="Will EU diesel hit 1,100 in May 2026?")
            m_g18_eub = _dc_replace(m_eu18, market_id="g18_eub", question="Will EU diesel hit 1,000 in May 2026?", yes_token_id="yg18_b", no_token_id="ng18_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g18_eua, m_g18_eub], bks_g18, verifier=ver_may, now_ts=now_may)), 1, "GAS18_POS_EU_1000")
            m_g18_ca = _dc_replace(m_g18_base, market_id="g18_ca", question="Will US regular gas hit $3.60 in May 2026?", description=m_g18_base.description + " If canceled, resolves 50-50.")
            m_g18_cb = _dc_replace(m_g18_base, market_id="g18_cb", question="Will US regular gas hit $3.40 in May 2026?", description=m_g18_base.description + " If canceled, resolves 50-50.", yes_token_id="yg18_b", no_token_id="ng18_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g18_ca, m_g18_cb], bks_g18, verifier=ver_may, now_ts=now_may)), 1, "GAS18_POS_CANCEL")
        self.assertEqual(scrape_calls_g18, [], "GAS18_SCRAPE_CALLS_ZERO")

        # 5. DLS Strike & WX (Iter 18)
        desc_bin18 = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        for s18_lbl, s18_q, s18_gl, s18_ev, s18_desc in (
            ("gl_eth_rng", "Will BTC close between $84,000 and $86,000?", "ETH $84,000-$86,000", "BTC Close", desc_bin18),
            ("gl_eth_gt", "Will BTC close above $80,000?", "ETH >$80,000", "BTC Close", desc_bin18),
            ("ev_clock_12pm", "Will BTC close above $85,000 on Nov 30, 2026 at 4:00 PM?", "", "BTC at 12:00 PM ET", "Resolves per Binance BTCUSDT 1m candle close in ET."),
            ("before_nov30_4pm", "Will BTC close above $85,000 before Nov 30, 2026?", "", "BTC", "Resolves per Binance BTCUSDT 1m candle close at 4:00 PM ET."),
            ("at_market_close", "Will BTC close above $85,000 on Nov 30, 2026 at market close?", "", "BTC", "Resolves per Binance BTCUSDT 1m candle close in ET."),
            ("at_payout_is_0", "Will BTC close $85,000 or higher?", "", "BTC", desc_bin18 + " At $85,000, payout is $0."),
            ("at_payout_eq_0", "Will BTC close $85,000 or higher?", "", "BTC", desc_bin18 + " At $85,000, payout = $0."),
            ("at_yes_shares_worth_0", "Will BTC close $85,000 or higher?", "", "BTC", desc_bin18 + " At $85,000, YES shares are worth $0."),
            ("long_80ch_clause", "Will BTC close $85,000 or higher?", "", "BTC", desc_bin18 + " At the exact strike of $85,000 under standard Binance spot close computation rules, payout is $0."),
            ("pays_0_pct", "Will BTC close $85,000 or higher?", "", "BTC", desc_bin18 + " Exact $85,000 pays 0%."),
            ("pays_50_pct", "Will BTC close $85,000 or higher?", "", "BTC", desc_bin18 + " Exact $85,000 pays 50%."),
            ("pays_50_percent", "Will BTC close $85,000 or higher?", "", "BTC", desc_bin18 + " Exact $85,000 pays 50 percent."),
            ("pays_1_2", "Will BTC close $85,000 or higher?", "", "BTC", desc_bin18 + " Exact $85,000 pays 1/2."),
            ("unk_non_bp", "Will BTC close $85,000 or higher?", "", "BTC", desc_bin18 + " Special circuit breaker fee applies."),
        ):
            m_s18_bad = _dc_replace(
                _mk_canon(mid=f"s18_{s18_lbl}", q=s18_q, group_title=s18_gl, desc=s18_desc, yt="ys18", nt="ns18", end_ts=_dt(2026, 11, 30, 23, 59, tzinfo=ny).timestamp()),
                event_title=s18_ev,
            )
            self.assertIsNone(dls.parse_strike_contract(m_s18_bad), f"STRIKE18_REJ_{s18_lbl}")

        # RANGE > $84k and < $86k -> lower_inclusive=False (and "between" contradiction fails closed)
        self.assertIsNone(
            dls.parse_strike_contract(
                _mk_canon(
                    mid="s18_rng_between_contrad", q="Will BTC close between $84,000 and $86,000?", group_title="$84,000-$86,000",
                    desc=desc_bin18 + " Resolves YES if > $84,000 and < $86,000.", yt="yrbc", nt="nrbc", end_ts=now_s + 86400.0,
                )
            ),
            "STRIKE18_RANGE_BETWEEN_CONTRADICT",
        )
        m_rng_lo_excl = _dc_replace(
            _mk_canon(
                mid="s18_rng_lo_excl", q="Will BTC close $84,000-$86,000?", group_title="$84,000-$86,000",
                desc=desc_bin18 + " Resolves YES if > $84,000 and < $86,000.", yt="yrle", nt="nrle", end_ts=now_s + 86400.0,
            ),
            event_title="BTC Price Brackets",
        )
        p_rng_le = dls.parse_strike_contract(m_rng_lo_excl)
        self.assertIsNotNone(p_rng_le)
        self.assertFalse(p_rng_le.lower_inclusive, "STRIKE18_RANGE_LOWER_EXCL")

        # Strike positive controls: DOGE $0.50 & Dec 31 ET rollover
        c_doge18 = dls.parse_strike_contract(_mk_canon(mid="s18_doge", q="Will DOGE close above $0.50?", desc="Resolves per Binance DOGEUSDT 1m candle close at 12:00 PM ET.", yt="yd18", nt="nd18", end_ts=now_s + 86400.0))
        self.assertIsNotNone(c_doge18)
        self.assertEqual((c_doge18.comparator, c_doge18.strike_low), ("GT", 0.50), "STRIKE18_DOGE_050")
        c_dec31_18 = dls.parse_strike_contract(_mk_canon(mid="s18_dec31", q="Will BTC close above $85,000 on Dec 31?", group_title="Dec 31: > $85,000", desc=desc_bin18, yt="y31_18", nt="n31_18", end_ts=_dt(2027, 1, 1, 4, 59, 59, tzinfo=_tz.utc).timestamp()))
        self.assertIsNotNone(c_dec31_18)
        self.assertEqual(c_dec31_18.cutoff_ts_utc, _dt(2026, 12, 31, 12, 0, 0, tzinfo=ny).timestamp(), "STRIKE18_DEC31_ET")

        # WX (Iter 18): 72°F pays 50%/0%, thermal synonyms, unknown non-boilerplate, WX RANGE self-bracket recall, KLGA11=15, METAR=CLASS_C, 0°C 12:00 PM ET, D-001 KMIA
        def _mk_wx18(mid: str, q: str, *, gl: str = "", ev_t: str = "", desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees in ET.", nr_gid: str = "nr_wx18", yt: str = "yw18_1", nt: str = "nw18_1", uma_status: str = "") -> dls.CanonicalBinaryMarket:
            m = _mk_canon(mid=mid, event_id="ev_wx18", q=q, group_title=gl, desc=desc, src="https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", neg_risk=True, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp(), uma_status=uma_status)
            return _dc_replace(m, event_title=(ev_t or q))

        for w18_lbl, w18_q, w18_d in (
            ("pays_50pct", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", "Resolves per Weather Underground KLGA in ET. 72°F pays 50%."),
            ("pays_0pct", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", "Resolves per Weather Underground KLGA in ET. 72°F pays 0%."),
            ("or_warmer", "Will KLGA highest temperature on May 20, 2026 be 72°F or warmer?", "Resolves per Weather Underground KLGA in ET."),
            ("warmer_than", "Will KLGA highest temperature on May 20, 2026 be warmer than 72°F?", "Resolves per Weather Underground KLGA in ET."),
            ("or_colder", "Will KLGA highest temperature on May 20, 2026 be 73°F or colder?", "Resolves per Weather Underground KLGA in ET."),
            ("unk_non_bp", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", "Resolves per Weather Underground KLGA in ET. Measured using backup thermometer."),
        ):
            self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx18(f"wx18_{w18_lbl}", w18_q, desc=w18_d)), f"WX18_REJ_{w18_lbl}")

        # WX RANGE self-bracket recall
        pw_sb1 = dls.parse_weather_measurable_contract(_mk_wx18("wx18_sb1", "Will KLGA highest temperature on May 20, 2026 be 72-73°F?", gl="72-73°F", desc="Resolves per Weather Underground KLGA in ET. 72-73°F resolves YES."))
        pw_sb2 = dls.parse_weather_measurable_contract(_mk_wx18("wx18_sb2", "Will KLGA highest temperature on May 20, 2026 be 72-73°F?", gl="72-73°F", desc="Resolves per Weather Underground KLGA in ET. Resolves YES if temperature is between 72°F and 73°F."))
        self.assertIsNotNone(pw_sb1, "WX18_SELF_BRACKET_1")
        self.assertEqual((pw_sb1.comparator, pw_sb1.low_val, pw_sb1.high_val), ("RANGE", 72.0, 73.0), "WX18_SELF_BRACKET_1")
        self.assertIsNotNone(pw_sb2, "WX18_SELF_BRACKET_2")
        self.assertEqual((pw_sb2.comparator, pw_sb2.low_val, pw_sb2.high_val), ("RANGE", 72.0, 73.0), "WX18_SELF_BRACKET_2")

        # 0°C 12:00 PM ET positive control
        pw18_0c = dls.parse_weather_measurable_contract(_mk_wx18("wx18_0c", "Will KLGA highest temperature on May 20, 2026 be 0°C or higher?", desc="Resolves per Weather Underground KLGA in ET at 12:00 PM ET. Below 0°C settles at $0."))
        self.assertIsNotNone(pw18_0c)
        self.assertEqual((pw18_0c.comparator, pw18_0c.unit, pw18_0c.low_val), ("GTE", "C", 0.0), "WX18_POS_0C_12PM")

        # KLGA11=15
        klga18_mkts, klga18_bks = [], {}
        for idx_k, (lo_k, hi_k) in enumerate(((58, 59), (60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_h, nt_h = f"y18h_{idx_k}", f"n18h_{idx_k}"
            klga18_mkts.append(_mk_wx18(f"k18_h_{idx_k}", f"Will KLGA highest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA High on May 20, 2026", nr_gid="nr_k18_hi", yt=yt_h, nt=nt_h))
            klga18_bks[yt_h] = _mk_book(yt_h, f"k18_h_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga18_bks[nt_h] = _mk_book(nt_h, f"k18_h_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        for idx_k, (lo_k, hi_k) in enumerate(((60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_l, nt_l = f"y18l_{idx_k}", f"n18l_{idx_k}"
            klga18_mkts.append(_mk_wx18(f"k18_l_{idx_k}", f"Will KLGA lowest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA Low on May 20, 2026", nr_gid="nr_k18_lo", yt=yt_l, nt=nt_l))
            klga18_bks[yt_l] = _mk_book(yt_l, f"k18_l_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga18_bks[nt_l] = _mk_book(nt_l, f"k18_l_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        opps_k18, _ = dls.detect_family_h_weather_measurable(klga18_mkts, klga18_bks)
        self.assertEqual(len([o for o in opps_k18 if o.proof.opportunity_class == "CLASS_B" and o.proof.min_state_net_payoff_usd > 0]), 15, "KLGA11=15")

        # METAR=CLASS_C & D-001 KMIA quarantine
        m_ksea18 = _dc_replace(
            _mk_canon(mid="h18_ksea", event_id="ev_ksea18", q="Will the highest temperature in Seattle be 50°F or lower on November 15, 2026?", desc="Resolves per Weather Underground Seattle (KSEA) in whole degrees in PT.", src="https://www.wunderground.com/history/daily/us/wa/seattle/KSEA", yt="yksea18_y", nt="yksea18_n", fee_bps=0.0, end_ts=_dt(2026, 11, 16, 7, 59, 59, tzinfo=_tz.utc).timestamp()),
            event_title="Seattle High on November 15, 2026",
        )
        m_kmia_1 = _mk_canon(mid="6707503", event_id="ev_kmia18", q="Will the highest temperature in Miami be 82°F or higher on November 7, 2026?", desc="Wunderground KMIA station.", src="https://www.wunderground.com/history/daily/us/fl/miami/KMIA", yt="ykm1", nt="nkm1", fee_bps=0.0, end_ts=_dt(2026, 11, 8, 4, 59, 59, tzinfo=_tz.utc).timestamp(), uma_status="disputed")
        m_kmia_2 = _mk_canon(mid="6707502", event_id="ev_kmia18", q="Will the highest temperature in Miami be between 80°F and 81°F on November 7, 2026?", group_title="80-81°F", desc="Wunderground KMIA station.", src="https://www.wunderground.com/history/daily/us/fl/miami/KMIA", yt="ykm2", nt="nkm2", fee_bps=0.0, end_ts=_dt(2026, 11, 8, 4, 59, 59, tzinfo=_tz.utc).timestamp(), uma_status="disputed")
        bks_meta18 = {
            "yksea18_y": _mk_book("yksea18_y", "h18_ksea", [(0.50, 60.0)], now_ts=now_s),
            "yksea18_n": _mk_book("yksea18_n", "h18_ksea", [(0.05, 60.0)], now_ts=now_s),
            "ykm1": _mk_book("ykm1", "6707503", [(0.01, 60.0)], now_ts=now_s),
            "nkm1": _mk_book("nkm1", "6707503", [(0.01, 60.0)], now_ts=now_s),
            "ykm2": _mk_book("ykm2", "6707502", [(0.01, 60.0)], now_ts=now_s),
            "nkm2": _mk_book("nkm2", "6707502", [(0.01, 60.0)], now_ts=now_s),
        }
        obs18 = [
            dls.MetarObservationSnapshot(
                station_icao="KSEA", local_date_iso="2026-11-15", observed_high=58.0, unit="F",
                raw_metar="METAR KSEA 152053Z 18008KT 10SM FEW045 14/07 A3004 RMK AO2 T01440072",
                has_exact_tenths_t_group=True, has_dollar_maintenance_flag=False,
            )
        ]
        opps_m18, rej_m18 = dls.detect_family_h_weather_measurable([m_ksea18, m_kmia_1, m_kmia_2], bks_meta18, observations=obs18)
        self.assertEqual(rej_m18.get("D001_DISPUTED_KMIA_QUARANTINED"), 2, "D001_KMIA_QUARANTINE")
        self.assertEqual({mid for o in opps_m18 for mid in o.market_ids} & {"6707502", "6707503"}, set(), "D001_KMIA_ZERO_TOUCH")
        ksea18_op = [o for o in opps_m18 if "h18_ksea" in o.market_ids]
        self.assertEqual(len(ksea18_op), 1, "METAR=CLASS_C")
        self.assertEqual(ksea18_op[0].proof.opportunity_class, uav.OpportunityClass.CLASS_C.value, "METAR=CLASS_C")

    def test_39_iter19_unified_4field_and_unicode_fractions(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt, timezone as _tz
        import src.polymarket_research.tradfi_sports_zero_fee_engine as ts

        ny = macro.NY_TZ
        now_s = time.time()
        now_nov = _dt(2026, 11, 20, 12, 0, tzinfo=ny).timestamp()
        nov30_end_ts = _dt(2026, 11, 30, 23, 59, 59, tzinfo=ny).timestamp()

        # 1. DLS Strike & WX (Iter 19)
        desc_bin19 = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        m_s19_ok_80 = _mk_canon(mid="s19_ok_80", event_id="ev_s19", q="Will BTC close above $80,000?", desc=desc_bin19, yt="ys19_80", nt="ns19_80", end_ts=nov30_end_ts)
        bks_s19 = {
            "ys19_80": _mk_book("ys19_80", "s19_ok_80", [(0.45, 60.0)], now_ts=now_s),
            "ns19_80": _mk_book("ns19_80", "s19_ok_80", [(0.56, 60.0)], now_ts=now_s),
            "ys19_bad": _mk_book("ys19_bad", "s19_bad", [(0.40, 60.0)], now_ts=now_s),
            "ns19_bad": _mk_book("ns19_bad", "s19_bad", [(0.40, 60.0)], now_ts=now_s),
        }

        # 1a. GT/LT boundary-YES affirmations -> None & 0 CLASS_B
        for lbl_by, q_by, cl_by in (
            ("gt_exact_yes", "Will BTC close above $85,000?", "Exact $85,000 resolves YES."),
            ("gt_exact_true", "Will BTC close above $85,000?", "Exact $85,000 is true."),
            ("gt_at_yes", "Will BTC close above $85,000?", "At $85,000, this market resolves YES."),
            ("gt_yes_at", "Will BTC close above $85,000?", "Resolves YES at $85,000."),
            ("lt_exact_yes", "Will BTC close below $85,000?", "Exact $85,000 resolves YES."),
            ("lt_at_yes", "Will BTC close below $85,000?", "At $85,000, this market resolves YES."),
        ):
            m_by = _dc_replace(
                _mk_canon(mid="s19_bad", event_id="ev_s19", q=q_by, desc=desc_bin19 + " " + cl_by, yt="ys19_bad", nt="ns19_bad", end_ts=nov30_end_ts),
                event_title="BTC Close",
            )
            self.assertIsNone(dls.parse_strike_contract(m_by), f"STRIKE19_BOUNDARY_YES_{lbl_by}")
            opps_by, _ = dls.detect_family_f_price_strike_ladders([m_s19_ok_80, m_by], bks_s19, now_ts=now_s)
            self.assertEqual([o for o in opps_by if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F_BY_{lbl_by}")

        def _mk_wx19(
            mid: str,
            q: str,
            *,
            gl: str = "",
            ev_t: str = "",
            desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees in ET.",
            nr_gid: str = "nr_wx19",
            yt: str = "yw19_bad",
            nt: str = "nw19_bad",
            uma_status: str = "",
        ) -> dls.CanonicalBinaryMarket:
            m = _mk_canon(
                mid=mid,
                event_id="ev_wx19",
                q=q,
                group_title=gl,
                desc=desc,
                src="https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA",
                neg_risk=True,
                nr_gid=nr_gid,
                yt=yt,
                nt=nt,
                fee_bps=0.0,
                end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp(),
                uma_status=uma_status,
            )
            return _dc_replace(m, event_title=(ev_t or q))

        m_wx19_ok = _mk_wx19("wx19_ok", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", nr_gid="nr_wx19_ok", yt="yw19_ok", nt="nw19_ok")
        bks_wx19 = {
            "yw19_ok": _mk_book("yw19_ok", "wx19_ok", [(0.60, 60.0)], now_ts=now_s),
            "nw19_ok": _mk_book("nw19_ok", "wx19_ok", [(0.45, 60.0)], now_ts=now_s),
            "yw19_bad": _mk_book("yw19_bad", "wx19_bad", [(0.40, 60.0)], now_ts=now_s),
            "nw19_bad": _mk_book("nw19_bad", "wx19_bad", [(0.40, 60.0)], now_ts=now_s),
        }
        for lbl_wby, q_wby in (
            ("wx_gt_exact_yes", "Will KLGA highest temperature on May 20, 2026 be above 50°F?"),
            ("wx_lt_exact_yes", "Will KLGA highest temperature on May 20, 2026 be below 50°F?"),
        ):
            m_wby = _mk_wx19("wx19_bad", q_wby, desc="Resolves per Weather Underground KLGA in ET. Exact 50°F resolves YES.")
            self.assertIsNone(dls.parse_weather_measurable_contract(m_wby), f"WX19_BY_{lbl_wby}")
            opps_wby, _ = dls.detect_family_h_weather_measurable([m_wx19_ok, m_wby], bks_wx19)
            self.assertEqual([o for o in opps_wby if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_H_BY_{lbl_wby}")

        # 1b. "resolves 50%", "resolves 0%", "resolves 50 percent", "resolves 50 %" across (q, gl, ev_t)
        for ph_lbl, ph_txt in (
            ("res_50pct", "resolves 50%"),
            ("res_0pct", "resolves 0%"),
            ("res_50percent", "resolves 50 percent"),
            ("res_50_sp_pct", "resolves 50 %"),
        ):
            for fld_name in ("question", "group_item_title", "event_title"):
                kw_s = {"question": "Will BTC close $85,000 or higher?", "group_item_title": "", "event_title": "BTC Close"}
                if fld_name == "question":
                    kw_s["question"] = f"Will BTC close $85,000 or higher ({ph_txt})?"
                elif fld_name == "group_item_title":
                    kw_s["group_item_title"] = f"$85,000 ({ph_txt})"
                else:
                    kw_s["event_title"] = f"BTC Close ({ph_txt})"
                m_sp = _dc_replace(_mk_canon(mid="s19_bad", event_id="ev_s19", q=kw_s["question"], group_title=kw_s["group_item_title"], desc=desc_bin19, yt="ys19_bad", nt="ns19_bad", end_ts=nov30_end_ts), event_title=kw_s["event_title"])
                self.assertIsNone(dls.parse_strike_contract(m_sp), f"STRIKE19_{ph_lbl}_{fld_name}")
                opps_sp, _ = dls.detect_family_f_price_strike_ladders([m_s19_ok_80, m_sp], bks_s19, now_ts=now_s)
                self.assertEqual([o for o in opps_sp if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F_{ph_lbl}_{fld_name}")

                kw_w = {"question": "Will KLGA highest temperature on May 20, 2026 be 60°F or higher?", "gl": "", "ev_t": "KLGA High on May 20, 2026"}
                if fld_name == "question":
                    kw_w["question"] = f"Will KLGA highest temperature on May 20, 2026 be 60°F or higher ({ph_txt})?"
                elif fld_name == "group_item_title":
                    kw_w["gl"] = f"60°F or higher ({ph_txt})"
                else:
                    kw_w["ev_t"] = f"KLGA High on May 20, 2026 ({ph_txt})"
                m_wp = _mk_wx19("wx19_bad", kw_w["question"], gl=kw_w["gl"], ev_t=kw_w["ev_t"])
                self.assertIsNone(dls.parse_weather_measurable_contract(m_wp), f"WX19_{ph_lbl}_{fld_name}")
                opps_wp, _ = dls.detect_family_h_weather_measurable([m_wx19_ok, m_wp], bks_wx19)
                self.assertEqual([o for o in opps_wp if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_H_{ph_lbl}_{fld_name}")

        # 1c. "endpoint not included" (GTE no LT flip!) & "excluded" / "not included" across (q, gl, ev_t)
        m_ep_ni = _dc_replace(_mk_canon(mid="s19_ep_ni", event_id="ev_s19", q="Will BTC close $85,000 or higher?", desc=desc_bin19 + " Endpoint not included.", yt="ys19_bad", nt="ns19_bad", end_ts=nov30_end_ts), event_title="BTC Close")
        self.assertIsNone(dls.parse_strike_contract(m_ep_ni), "STRIKE19_ENDPOINT_NOT_INCLUDED_NO_LT_FLIP")
        for ex_lbl, ex_kw in (("excluded", "excluded"), ("not_included", "not included")):
            for fld_name in ("question", "group_item_title", "event_title"):
                kw_se = {"question": "Will BTC close $85,000 or higher?", "group_item_title": "", "event_title": "BTC Close"}
                if fld_name == "question":
                    kw_se["question"] = f"Will BTC close $85,000 or higher (endpoint {ex_kw})?"
                elif fld_name == "group_item_title":
                    kw_se["group_item_title"] = f"$85,000 ({ex_kw})"
                else:
                    kw_se["event_title"] = f"BTC Close ({ex_kw})"
                m_se = _dc_replace(_mk_canon(mid="s19_bad", event_id="ev_s19", q=kw_se["question"], group_title=kw_se["group_item_title"], desc=desc_bin19, yt="ys19_bad", nt="ns19_bad", end_ts=nov30_end_ts), event_title=kw_se["event_title"])
                self.assertIsNone(dls.parse_strike_contract(m_se), f"STRIKE19_{ex_lbl}_{fld_name}")
                opps_se, _ = dls.detect_family_f_price_strike_ladders([m_s19_ok_80, m_se], bks_s19, now_ts=now_s)
                self.assertEqual([o for o in opps_se if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F_{ex_lbl}_{fld_name}")

                kw_we = {"question": "Will KLGA highest temperature on May 20, 2026 be 60°F or higher?", "gl": "", "ev_t": "KLGA High on May 20, 2026"}
                if fld_name == "question":
                    kw_we["question"] = f"Will KLGA highest temperature on May 20, 2026 be 60°F or higher ({ex_kw})?"
                elif fld_name == "group_item_title":
                    kw_we["gl"] = f"60°F or higher ({ex_kw})"
                else:
                    kw_we["ev_t"] = f"KLGA High on May 20, 2026 ({ex_kw})"
                m_we = _mk_wx19("wx19_bad", kw_we["question"], gl=kw_we["gl"], ev_t=kw_we["ev_t"])
                self.assertIsNone(dls.parse_weather_measurable_contract(m_we), f"WX19_{ex_lbl}_{fld_name}")
                opps_we, _ = dls.detect_family_h_weather_measurable([m_wx19_ok, m_we], bks_wx19)
                self.assertEqual([o for o in opps_we if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_H_{ex_lbl}_{fld_name}")

        # 1d. 4-field unwhitelisted qualifiers (`pro forma`, `post-split`, `on-chain`, `backup sensor`) across (q, gl, ev_t)
        for qual_txt in ("pro forma", "post-split", "on-chain", "backup sensor"):
            for fld_name in ("question", "group_item_title", "event_title"):
                kw_sq = {"question": "Will BTC close $85,000 or higher?", "group_item_title": "", "event_title": "BTC Close"}
                if fld_name == "question":
                    kw_sq["question"] = f"Will BTC close $85,000 or higher {qual_txt}?"
                elif fld_name == "group_item_title":
                    kw_sq["group_item_title"] = f"$85,000 {qual_txt}"
                else:
                    kw_sq["event_title"] = f"BTC Close {qual_txt}"
                m_sq = _dc_replace(_mk_canon(mid="s19_bad", event_id="ev_s19", q=kw_sq["question"], group_title=kw_sq["group_item_title"], desc=desc_bin19, yt="ys19_bad", nt="ns19_bad", end_ts=nov30_end_ts), event_title=kw_sq["event_title"])
                self.assertIsNone(dls.parse_strike_contract(m_sq), f"STRIKE19_QUAL_{qual_txt}_{fld_name}")
                opps_sq, _ = dls.detect_family_f_price_strike_ladders([m_s19_ok_80, m_sq], bks_s19, now_ts=now_s)
                self.assertEqual([o for o in opps_sq if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F_QUAL_{qual_txt}_{fld_name}")

                kw_wq = {"question": "Will KLGA highest temperature on May 20, 2026 be 60°F or higher?", "gl": "", "ev_t": "KLGA High on May 20, 2026"}
                if fld_name == "question":
                    kw_wq["question"] = f"Will KLGA highest temperature on May 20, 2026 be 60°F or higher {qual_txt}?"
                elif fld_name == "group_item_title":
                    kw_wq["gl"] = f"60°F or higher {qual_txt}"
                else:
                    kw_wq["ev_t"] = f"KLGA High on May 20, 2026 {qual_txt}"
                m_wq = _mk_wx19("wx19_bad", kw_wq["question"], gl=kw_wq["gl"], ev_t=kw_wq["ev_t"])
                self.assertIsNone(dls.parse_weather_measurable_contract(m_wq), f"WX19_QUAL_{qual_txt}_{fld_name}")
                opps_wq, _ = dls.detect_family_h_weather_measurable([m_wx19_ok, m_wq], bks_wx19)
                self.assertEqual([o for o in opps_wq if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_H_QUAL_{qual_txt}_{fld_name}")

        # 1e. 16.00 ET 24h dot clock (distinct from 23:59:59 ET), "before Nov 30" + 11:59 PM ET / 4:00 PM question clock,
        #     WX "1.00" dot clock & "before noon only", Strike RANGE conflicting event_title
        m_dot16 = _dc_replace(_mk_canon(mid="s19_dot16", event_id="ev_s19", q="Will BTC close above $85,000 on Nov 30, 2026 at 16.00 ET?", desc="Resolves per Binance BTCUSDT 1m candle close in ET.", yt="ys19_bad", nt="ns19_bad", end_ts=nov30_end_ts), event_title="BTC Close")
        m_eod23 = _dc_replace(_mk_canon(mid="s19_eod23", event_id="ev_s19", q="Will BTC close above $80,000 on Nov 30, 2026 at 23:59:59 ET?", desc="Resolves per Binance BTCUSDT 1m candle close in ET.", yt="ys19_80", nt="ns19_80", end_ts=nov30_end_ts), event_title="BTC Close")
        p_dot16 = dls.parse_strike_contract(m_dot16)
        p_eod23 = dls.parse_strike_contract(m_eod23)
        self.assertIsNotNone(p_dot16, "STRIKE19_16_00_ET")
        self.assertIsNotNone(p_eod23, "STRIKE19_23_59_59_ET")
        self.assertEqual(p_dot16.cutoff_ts_utc, _dt(2026, 11, 30, 16, 0, 0, tzinfo=ny).timestamp(), "STRIKE19_16_00_TS")
        self.assertNotEqual(p_dot16.cutoff_ts_utc, p_eod23.cutoff_ts_utc, "STRIKE19_16_00_VS_23_59_59")
        opps_clk19, _ = dls.detect_family_f_price_strike_ladders([m_dot16, m_eod23], bks_s19, now_ts=now_s)
        self.assertEqual([o for o in opps_clk19 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "FAM_F_16_00_VS_23_59_59")

        for clk_bad in ("11:59 PM ET", "4:00 PM"):
            m_bef_clk = _dc_replace(_mk_canon(mid="s19_bclk", event_id="ev_s19", q=f"Will BTC close above $85,000 before Nov 30, 2026 at {clk_bad}?", desc="Resolves per Binance BTCUSDT 1m candle close in ET.", yt="ys19_bad", nt="ns19_bad", end_ts=nov30_end_ts), event_title="BTC Close")
            self.assertIsNone(dls.parse_strike_contract(m_bef_clk), f"STRIKE19_BEFORE_NOV30_CLK_{clk_bad}")

        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx19("wx19_100", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground KLGA in ET. Recorded at 1.00.")), "WX19_1_00_DOT_CLOCK")
        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx19("wx19_bno", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground KLGA in ET. Recorded before noon only.")), "WX19_BEFORE_NOON_ONLY")
        m_rng_ev_bad = _dc_replace(
            _mk_canon(mid="s19_rng_ev", event_id="ev_s19", q="Will BTC close between $84,000 and $86,000?", group_title="$84,000-$86,000", desc=desc_bin19, yt="ys19_bad", nt="ns19_bad", end_ts=nov30_end_ts),
            event_title="BTC above $90,000",
        )
        self.assertIsNone(dls.parse_strike_contract(m_rng_ev_bad), "STRIKE19_RANGE_CONFLICT_EV_TITLE")

        # 1f. ¢50 / 25c / ⅛ / ⅜ across (q, gl, ev_t)
        for tok_u in ("¢50", "25c", "\u215b", "\u215c"):
            for fld_name in ("question", "group_item_title", "event_title"):
                kw_su = {"question": "Will BTC close $85,000 or higher?", "group_item_title": "", "event_title": "BTC Close"}
                if fld_name == "question":
                    kw_su["question"] = f"Will BTC close $85,000 or higher ({tok_u})?"
                elif fld_name == "group_item_title":
                    kw_su["group_item_title"] = f"$85,000 ({tok_u})"
                else:
                    kw_su["event_title"] = f"BTC Close ({tok_u})"
                m_su = _dc_replace(_mk_canon(mid="s19_bad", event_id="ev_s19", q=kw_su["question"], group_title=kw_su["group_item_title"], desc=desc_bin19, yt="ys19_bad", nt="ns19_bad", end_ts=nov30_end_ts), event_title=kw_su["event_title"])
                self.assertIsNone(dls.parse_strike_contract(m_su), f"STRIKE19_TOK_{tok_u}_{fld_name}")

                kw_wu = {"question": "Will KLGA highest temperature on May 20, 2026 be 60°F or higher?", "gl": "", "ev_t": "KLGA High on May 20, 2026"}
                if fld_name == "question":
                    kw_wu["question"] = f"Will KLGA highest temperature on May 20, 2026 be 60°F or higher ({tok_u})?"
                elif fld_name == "group_item_title":
                    kw_wu["gl"] = f"60°F or higher ({tok_u})"
                else:
                    kw_wu["ev_t"] = f"KLGA High on May 20, 2026 ({tok_u})"
                m_wu = _mk_wx19("wx19_bad", kw_wu["question"], gl=kw_wu["gl"], ev_t=kw_wu["ev_t"])
                self.assertIsNone(dls.parse_weather_measurable_contract(m_wu), f"WX19_TOK_{tok_u}_{fld_name}")

        # 1g. Positive controls: CPI >= 3.0%, DOGE $0.50, Dec 31 ET, KLGA11=15, METAR=CLASS_C, 0°C 12:00 PM ET, WX RANGE self-bracket "72-73°F", D-001 KMIA
        p_cpi19 = dls.parse_strike_contract(
            _dc_replace(
                _mk_canon(
                    mid="s19_cpi", event_id="ev_cpi19", q="Will US CPI inflation be 3.0% or higher on Nov 30, 2026?",
                    desc="Resolves per BLS official CPI inflation report at 8:30 AM ET.", src="https://www.bls.gov", yt="ycpi19", nt="ncpi19", end_ts=nov30_end_ts,
                ),
                event_title="US CPI November 2026",
            )
        )
        self.assertIsNotNone(p_cpi19, "POS19_CPI_GTE_30")
        self.assertEqual((p_cpi19.metric_kind, p_cpi19.comparator, p_cpi19.strike_low), ("MACRO_RATE", "GTE", 3.0), "POS19_CPI_GTE_30")

        p_doge19 = dls.parse_strike_contract(_mk_canon(mid="s19_doge", q="Will DOGE close above $0.50?", desc="Resolves per Binance DOGEUSDT 1m candle close at 12:00 PM ET.", yt="yd19", nt="nd19", end_ts=now_s + 86400.0))
        self.assertIsNotNone(p_doge19)
        self.assertEqual((p_doge19.comparator, p_doge19.strike_low), ("GT", 0.50), "POS19_DOGE_050")

        p_dec31_19 = dls.parse_strike_contract(_mk_canon(mid="s19_dec31", q="Will BTC close above $85,000 on Dec 31?", group_title="Dec 31: > $85,000", desc=desc_bin19, yt="y31_19", nt="n31_19", end_ts=_dt(2027, 1, 1, 4, 59, 59, tzinfo=_tz.utc).timestamp()))
        self.assertIsNotNone(p_dec31_19)
        self.assertEqual(p_dec31_19.cutoff_ts_utc, _dt(2026, 12, 31, 12, 0, 0, tzinfo=ny).timestamp(), "POS19_DEC31_ET")

        pw19_0c = dls.parse_weather_measurable_contract(_mk_wx19("wx19_0c", "Will KLGA highest temperature on May 20, 2026 be 0°C or higher?", desc="Resolves per Weather Underground KLGA in ET at 12:00 PM ET. Below 0°C settles at $0."))
        self.assertIsNotNone(pw19_0c)
        self.assertEqual((pw19_0c.comparator, pw19_0c.unit, pw19_0c.low_val), ("GTE", "C", 0.0), "POS19_0C_12PM_ET")

        pw19_sb = dls.parse_weather_measurable_contract(_mk_wx19("wx19_sb", "Will KLGA highest temperature on May 20, 2026 be 72-73°F?", gl="72-73°F", desc="Resolves per Weather Underground KLGA in ET. 72-73°F resolves YES."))
        self.assertIsNotNone(pw19_sb)
        self.assertEqual((pw19_sb.comparator, pw19_sb.low_val, pw19_sb.high_val), ("RANGE", 72.0, 73.0), "POS19_WX_RANGE_SELF")

        klga19_mkts, klga19_bks = [], {}
        for idx_k, (lo_k, hi_k) in enumerate(((58, 59), (60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_h, nt_h = f"y19h_{idx_k}", f"n19h_{idx_k}"
            klga19_mkts.append(_mk_wx19(f"k19_h_{idx_k}", f"Will KLGA highest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA High on May 20, 2026", nr_gid="nr_k19_hi", yt=yt_h, nt=nt_h))
            klga19_bks[yt_h] = _mk_book(yt_h, f"k19_h_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga19_bks[nt_h] = _mk_book(nt_h, f"k19_h_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        for idx_k, (lo_k, hi_k) in enumerate(((60, 61), (62, 63), (64, 65), (66, 67), (68, 69))):
            yt_l, nt_l = f"y19l_{idx_k}", f"n19l_{idx_k}"
            klga19_mkts.append(_mk_wx19(f"k19_l_{idx_k}", f"Will KLGA lowest temperature on May 20, 2026 be {lo_k}-{hi_k}°F?", gl=f"{lo_k}-{hi_k}°F", ev_t="KLGA Low on May 20, 2026", nr_gid="nr_k19_lo", yt=yt_l, nt=nt_l))
            klga19_bks[yt_l] = _mk_book(yt_l, f"k19_l_{idx_k}", [(0.25, 60.0)], now_ts=now_s)
            klga19_bks[nt_l] = _mk_book(nt_l, f"k19_l_{idx_k}", [(0.35, 60.0)], now_ts=now_s)
        opps_k19, _ = dls.detect_family_h_weather_measurable(klga19_mkts, klga19_bks)
        self.assertEqual(len([o for o in opps_k19 if o.proof.opportunity_class == "CLASS_B" and o.proof.min_state_net_payoff_usd > 0]), 15, "POS19_KLGA11=15")

        m_ksea19 = _dc_replace(
            _mk_canon(mid="h19_ksea", event_id="ev_ksea19", q="Will the highest temperature in Seattle be 50°F or lower on November 15, 2026?", desc="Resolves per Weather Underground Seattle (KSEA) in whole degrees in PT.", src="https://www.wunderground.com/history/daily/us/wa/seattle/KSEA", yt="yksea19_y", nt="yksea19_n", fee_bps=0.0, end_ts=_dt(2026, 11, 16, 7, 59, 59, tzinfo=_tz.utc).timestamp()),
            event_title="Seattle High on November 15, 2026",
        )
        m_kmia19_1 = _mk_canon(mid="6707503", event_id="ev_kmia19", q="Will the highest temperature in Miami be 82°F or higher on November 7, 2026?", desc="Wunderground KMIA station.", src="https://www.wunderground.com/history/daily/us/fl/miami/KMIA", yt="ykm19_1", nt="nkm19_1", fee_bps=0.0, end_ts=_dt(2026, 11, 8, 4, 59, 59, tzinfo=_tz.utc).timestamp(), uma_status="disputed")
        m_kmia19_2 = _mk_canon(mid="6707502", event_id="ev_kmia19", q="Will the highest temperature in Miami be between 80°F and 81°F on November 7, 2026?", group_title="80-81°F", desc="Wunderground KMIA station.", src="https://www.wunderground.com/history/daily/us/fl/miami/KMIA", yt="ykm19_2", nt="nkm19_2", fee_bps=0.0, end_ts=_dt(2026, 11, 8, 4, 59, 59, tzinfo=_tz.utc).timestamp(), uma_status="disputed")
        bks_meta19 = {
            "yksea19_y": _mk_book("yksea19_y", "h19_ksea", [(0.50, 60.0)], now_ts=now_s),
            "yksea19_n": _mk_book("yksea19_n", "h19_ksea", [(0.05, 60.0)], now_ts=now_s),
            "ykm19_1": _mk_book("ykm19_1", "6707503", [(0.01, 60.0)], now_ts=now_s),
            "nkm19_1": _mk_book("nkm19_1", "6707503", [(0.01, 60.0)], now_ts=now_s),
            "ykm19_2": _mk_book("ykm19_2", "6707502", [(0.01, 60.0)], now_ts=now_s),
            "nkm19_2": _mk_book("nkm19_2", "6707502", [(0.01, 60.0)], now_ts=now_s),
        }
        obs19 = [
            dls.MetarObservationSnapshot(
                station_icao="KSEA", local_date_iso="2026-11-15", observed_high=58.0, unit="F",
                raw_metar="METAR KSEA 152053Z 18008KT 10SM FEW045 14/07 A3004 RMK AO2 T01440072",
                has_exact_tenths_t_group=True, has_dollar_maintenance_flag=False,
            )
        ]
        opps_m19, rej_m19 = dls.detect_family_h_weather_measurable([m_ksea19, m_kmia19_1, m_kmia19_2], bks_meta19, observations=obs19)
        self.assertEqual(rej_m19.get("D001_DISPUTED_KMIA_QUARANTINED"), 2, "POS19_D001_KMIA_QUARANTINE")
        self.assertEqual({mid for o in opps_m19 for mid in o.market_ids} & {"6707502", "6707503"}, set(), "POS19_D001_KMIA_ZERO_TOUCH")
        ksea19_op = [o for o in opps_m19 if "h19_ksea" in o.market_ids]
        self.assertEqual(len(ksea19_op), 1, "POS19_METAR=CLASS_C")
        self.assertEqual(ksea19_op[0].proof.opportunity_class, uav.OpportunityClass.CLASS_C.value, "POS19_METAR=CLASS_C")

        # 2. CM_B3_PYTH & B3 (Iter 19): conflicting event_title asset, conflicting groupItemTitle strike,
        #    event_title qualifiers/payouts, Unicode fractions (⅛), CVH_REALISTIC_POS == 1 & DOGE $0.50 positive control
        ev_py19_base_c = {
            "id": "ev_py19",
            "slug": "nvda-pyth-close-19",
            "title": "NVDA Pyth Close November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T21:00:00Z",
            "resolutionSource": "https://pyth.network",
            "markets": [
                {"id": "pc19_ok", "conditionId": "0xpc19_ok", "question": "Will NVDA close above $200 on Nov 30, 2026?", "groupItemTitle": ">$200", "description": "Resolves Yes if Pyth closing price is above $200 on Nov 30, 2026 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["ypc19_ok", "npc19_ok"], "feeType": "zero_fees"},
            ],
        }
        ev_py19_base_h = {
            "id": "ev_py19",
            "slug": "nvda-pyth-hit-19",
            "title": "NVDA Pyth Hit November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T21:00:00Z",
            "resolutionSource": "https://pyth.network",
            "markets": [
                {"id": "ph19_ok", "conditionId": "0xph19_ok", "question": "Will NVDA hit $190 in November?", "groupItemTitle": "↑ $190", "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $190 in November in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yph19_ok", "nph19_ok"], "feeType": "zero_fees"},
            ],
        }
        for py_lbl, ev_t_ov, gl_ov, desc_ov in (
            ("aapl_ev", "AAPL Pyth Close November", ">$200", "Resolves Yes if Pyth closing price is above $200 on Nov 30, 2026 in ET."),
            ("gl_250", "NVDA Pyth Close November", ">$250", "Resolves Yes if Pyth closing price is above $200 on Nov 30, 2026 in ET."),
            ("gl_190", "NVDA Pyth Close November", ">$190", "Resolves Yes if Pyth closing price is above $200 on Nov 30, 2026 in ET."),
            ("ev_post_split", "NVDA post-split November", ">$200", "Resolves Yes if Pyth closing price is above $200 on Nov 30, 2026 in ET."),
            ("ev_median", "NVDA median Close November", ">$200", "Resolves Yes if Pyth closing price is above $200 on Nov 30, 2026 in ET."),
            ("ev_05_payout", "NVDA 0.5 payout November", ">$200", "Resolves Yes if Pyth closing price is above $200 on Nov 30, 2026 in ET."),
            ("desc_eighth", "NVDA Pyth Close November", ">$200", "Resolves Yes if Pyth closing price is above $200 on Nov 30, 2026 in ET. Tie pays \u215b."),
        ):
            ev_bad_py = {
                **ev_py19_base_c,
                "title": ev_t_ov,
                "markets": [{**ev_py19_base_c["markets"][0], "id": f"pc19_{py_lbl}", "groupItemTitle": gl_ov, "description": desc_ov}],
            }
            self.assertEqual(ts.parse_pyth_close_event(ev_bad_py, "NVDA", "nvda-pyth-close-19"), [], f"PYTH19_REJ_{py_lbl}")

        r_py19_c = ts.parse_pyth_close_event(ev_py19_base_c, "NVDA", "nvda-pyth-close-19")
        r_py19_h = ts.parse_pyth_hit_event(ev_py19_base_h, "NVDA", "MONTHLY", "nvda-pyth-hit-19")
        self.assertEqual(len(r_py19_c), 1, "PYTH19_POS_C")
        self.assertEqual(len(r_py19_h), 1, "PYTH19_POS_H")
        row_py19_c = {
            "asset": r_py19_c[0].asset, "event_id": r_py19_c[0].event_id, "series_slug": r_py19_c[0].series_slug,
            "market_id": r_py19_c[0].market_id, "condition_id": r_py19_c[0].condition_id,
            "direction": "DOWN" if r_py19_c[0].is_downward else "UP", "is_downward": bool(r_py19_c[0].is_downward),
            "strike": r_py19_c[0].strike, "yes_token": r_py19_c[0].yes_token, "no_token": r_py19_c[0].no_token,
            "ask_yes": 0.45, "ask_no": 0.45, "start_ts": float(getattr(r_py19_c[0], "start_ts", now_nov - 3600.0)), "end_ts": float(r_py19_c[0].end_ts),
            "fee_rate": float(r_py19_c[0].fee_rate), "fee_exponent": float(r_py19_c[0].fee_exponent),
            "neg_risk": bool(r_py19_c[0].neg_risk), "neg_risk_market_id": str(r_py19_c[0].neg_risk_market_id),
            "uma_resolution_status": str(r_py19_c[0].uma_resolution_status), "cancel_rule_tag": str(r_py19_c[0].cancel_rule_tag),
            "tz_tag": str(r_py19_c[0].tz_tag), "oracle_feed": str(r_py19_c[0].oracle_feed), "desc_rule_sig": str(r_py19_c[0].desc_rule_sig),
            "question": r_py19_c[0].question, "groupItemTitle": ">$200", "event_title": ev_py19_base_c["title"], "description": r_py19_c[0].description,
        }
        row_py19_h = {
            "asset": r_py19_h[0].asset, "event_id": r_py19_h[0].event_id, "series_slug": r_py19_h[0].series_slug,
            "market_id": r_py19_h[0].market_id, "condition_id": r_py19_h[0].condition_id,
            "direction": r_py19_h[0].direction, "is_downward": False,
            "strike": r_py19_h[0].strike, "yes_token": r_py19_h[0].yes_token, "no_token": r_py19_h[0].no_token,
            "ask_yes": 0.45, "ask_no": 0.45, "start_ts": float(getattr(r_py19_h[0], "start_ts", now_nov - 3600.0)), "end_ts": float(r_py19_h[0].end_ts),
            "fee_rate": float(r_py19_h[0].fee_rate), "fee_exponent": float(r_py19_h[0].fee_exponent),
            "neg_risk": bool(r_py19_h[0].neg_risk), "neg_risk_market_id": str(r_py19_h[0].neg_risk_market_id),
            "uma_resolution_status": str(r_py19_h[0].uma_resolution_status), "cancel_rule_tag": str(r_py19_h[0].cancel_rule_tag),
            "tz_tag": str(r_py19_h[0].tz_tag), "oracle_feed": str(r_py19_h[0].oracle_feed), "desc_rule_sig": str(r_py19_h[0].desc_rule_sig),
            "question": r_py19_h[0].question, "groupItemTitle": "↑ $190", "event_title": ev_py19_base_h["title"], "description": r_py19_h[0].description,
        }
        self.assertEqual(len(ts.detect_pyth_close_vs_hit_boxes([row_py19_c], [row_py19_h], now_ts=now_nov, max_box_cost_net=0.994, require_identity=True)), 1, "CVH_REALISTIC_POS")

        ev_b19 = {
            "id": "ev_b19",
            "slug": "doge-hit-nov19",
            "title": "DOGE Hit November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "resolutionSource": "https://www.binance.com",
            "markets": [
                {"id": "b19_gl_080", "question": "Will DOGE hit $0.50 in November?", "groupItemTitle": "↑ $0.80", "description": "Resolves Yes if any 1m candle high reaches $0.50 in ET.", "clobTokenIds": ["yb19_2", "nb19_2"]},
                {"id": "b19_eighth", "question": "Will DOGE hit $0.50 in November?", "groupItemTitle": "↑ $0.50", "description": "Resolves Yes if any 1m candle high reaches $0.50 in ET. Tie pays \u215b.", "clobTokenIds": ["yb19_3", "nb19_3"]},
                {"id": "b19_ok1", "question": "Will DOGE hit $0.50 in November?", "groupItemTitle": "↑ $0.50", "description": "Resolves Yes if any 1m candle high reaches $0.50 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yb19_ok1", "nb19_ok1"]},
                {"id": "b19_ok2", "question": "Will DOGE hit $0.60 in November?", "groupItemTitle": "↑ $0.60", "description": "Resolves Yes if any 1m candle high reaches $0.60 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yb19_ok2", "nb19_ok2"]},
            ],
        }
        rungs_b19 = bo.parse_hit_event(ev_b19, "DOGE", "MONTHLY", "doge-hit-nov19")
        self.assertEqual([r.market_id for r in rungs_b19], ["b19_ok1", "b19_ok2"], "B3_19_FILTER_AND_DOGE_050")
        ev_b19_eth_title = {**ev_b19, "title": "ETH Hit November", "markets": [ev_b19["markets"][2], ev_b19["markets"][3]]}
        self.assertEqual(bo.parse_hit_event(ev_b19_eth_title, "DOGE", "MONTHLY", "doge-hit-nov19"), [], "B3_19_ETH_ON_DOGE_EV_TITLE")
        for b19_bad_lbl, b19_ev_t in (("post-split", "DOGE post-split November"), ("median", "DOGE median November"), ("0.5 payout", "DOGE 0.5 payout November")):
            ev_b19_qual = {**ev_b19, "title": b19_ev_t, "markets": [ev_b19["markets"][2], ev_b19["markets"][3]]}
            self.assertEqual(bo.parse_hit_event(ev_b19_qual, "DOGE", "MONTHLY", "doge-hit-nov19"), [], f"B3_19_EV_{b19_bad_lbl}")

        rows_b19_pos = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.55 if r.strike == 0.50 else 0.25, "ask_no": 0.55 if r.strike == 0.50 else 0.40,
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
                "tz_tag": r.tz_tag, "oracle_feed": r.oracle_feed, "desc_rule_sig": r.desc_rule_sig,
                "question": r.question, "groupItemTitle": f"↑ ${r.strike:g}", "event_title": "DOGE Hit November", "description": str(getattr(r, "description", "") or f"Resolves Yes if any 1m candle high reaches ${r.strike:g} in ET. If canceled, resolves 50-50."),
            }
            for r in rungs_b19
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(rows_b19_pos, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)), 1, "B3_19_DOGE_050_POS")
        self.assertEqual(bo.detect_barrier_monotonicity_boxes([{**rows_b19_pos[0], "event_title": "ETH Hit November"}, rows_b19_pos[1]], fee_rate=0.0, max_box_cost_net=0.995, require_identity=True), [], "B3_19_ROW_ETH_ON_DOGE")
        self.assertEqual(bo.detect_barrier_monotonicity_boxes([{**rows_b19_pos[0], "groupItemTitle": "↑ $0.80"}, rows_b19_pos[1]], fee_rate=0.0, max_box_cost_net=0.995, require_identity=True), [], "B3_19_ROW_GL_080")

        # 3. V7_FRECHET & V7_MBKT (Iter 19): event_title="BTC 50%", cl_b qualifiers, Unicode fractions (⅛, ⅜),
        #    FRECHET_POS == 1 + MBKT_POS == 2
        desc_mb19 = "Resolves by Binance BTCUSDT 1m candle close at 12:00 PM ET."
        d5_19 = _dyn_date(now_s, 5)
        m_mb19_rng = _mk_canon(mid="mb19_rng", q=f"Will BTC be between $84,000 and $86,000 on {d5_19}?", group_title="$84,000-$86,000", desc=desc_mb19, neg_risk=True, nr_gid="nr_mb19_1", yt="ymb19_r", nt="nmb19_r", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_mb19_gt80 = _mk_canon(mid="mb19_gt80", q=f"Will BTC be above $80,000 on {d5_19}?", desc=desc_mb19, neg_risk=True, nr_gid="nr_mb19_2", yt="ymb19_gt", nt="nmb19_gt", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_mb19_lt80 = _mk_canon(mid="mb19_lt80", q=f"Will BTC be below $80,000 on {d5_19}?", desc=desc_mb19, neg_risk=True, nr_gid="nr_mb19_2", yt="ymb19_lt", nt="nmb19_lt", fee_bps=0.0, end_ts=now_s + 86400.0)
        bks_mb19 = {
            "ymb19_r": _mk_book("ymb19_r", "mb19_rng", [(0.86, 100.0)], [(0.80, 100.0)], now_ts=now_s),
            "nmb19_r": _mk_book("nmb19_r", "mb19_rng", [(0.15, 100.0)], [(0.13, 100.0)], now_ts=now_s),
            "ymb19_gt": _mk_book("ymb19_gt", "mb19_gt80", [(0.30, 100.0)], [(0.28, 100.0)], now_ts=now_s),
            "nmb19_gt": _mk_book("nmb19_gt", "mb19_gt80", [(0.71, 100.0)], [(0.69, 100.0)], now_ts=now_s),
            "ymb19_lt": _mk_book("ymb19_lt", "mb19_lt80", [(0.50, 100.0)], [(0.48, 100.0)], now_ts=now_s),
            "nmb19_lt": _mk_book("nmb19_lt", "mb19_lt80", [(0.52, 100.0)], [(0.50, 100.0)], now_ts=now_s),
        }
        ver_mb19 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))
        self.assertEqual(
            v7m.detect_m_bucket_interval_partition_arbs(
                [_dc_replace(m_mb19_rng, event_title="BTC 50%"), m_mb19_gt80, m_mb19_lt80],
                bks_mb19, verifier=ver_mb19, now_ts=now_s,
            ),
            [],
            "MBKT19_EV_BTC_50PCT",
        )
        for uf_lbl, uf_ch in (("eighth", "\u215b"), ("three_eighths", "\u215c")):
            self.assertEqual(
                v7m.detect_m_bucket_interval_partition_arbs(
                    [_dc_replace(m_mb19_rng, description=desc_mb19 + f" Tie pays {uf_ch}."), m_mb19_gt80, m_mb19_lt80],
                    bks_mb19, verifier=ver_mb19, now_ts=now_s,
                ),
                [],
                f"MBKT19_UFRAC_{uf_lbl}",
            )
        mbkt19_pos = v7m.detect_m_bucket_interval_partition_arbs([m_mb19_rng, m_mb19_gt80, m_mb19_lt80], bks_mb19, verifier=ver_mb19, now_ts=now_s)
        self.assertEqual(len([r for r in mbkt19_pos if r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)]), 2, "MBKT_POS")

        ver_fr19 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr19 = "Official Reuters settlement criteria in ET."
        src_fr19 = "https://www.reuters.com"
        for fr_lbl, q_ab19, q_m19, ev_ab19, d_ab19 in (
            ("ev_btc_50pct", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC 50%", desc_fr19),
            ("clb_offshore", "Will BTC reach $110,000 AND offshore ETH hit $4,000?", "Will BTC reach $110,000?", "BTC Close", desc_fr19),
            ("clb_prelim", "Will BTC reach $110,000 AND preliminary GDP exceed 2%?", "Will BTC reach $110,000?", "BTC Close", desc_fr19),
            ("clb_median", "Will BTC reach $110,000 AND median CPI exceed 3%?", "Will BTC reach $110,000?", "BTC Close", desc_fr19),
            ("clb_pretax", "Will BTC reach $110,000 AND pretax profit exceed $1B?", "Will BTC reach $110,000?", "BTC Close", desc_fr19),
            ("clb_avg_4k", "Will BTC reach $110,000 AND ETH average $4,000?", "Will BTC reach $110,000?", "BTC Close", desc_fr19),
            ("clb_spot_4k", "Will BTC reach $110,000 AND ETH reach $4,000 spot?", "Will BTC reach $110,000?", "BTC Close", desc_fr19),
            ("clb_rounded_4k", "Will BTC reach $110,000 AND ETH reach rounded $4,000?", "Will BTC reach $110,000?", "BTC Close", desc_fr19),
            ("clb_25bps_gaap", "Will BTC reach $110,000 AND margin rise 25bps GAAP?", "Will BTC reach $110,000?", "BTC Close", desc_fr19),
            ("clb_close_4k", "Will BTC reach $110,000 AND ETH close $4,000?", "Will BTC reach $110,000?", "BTC Close", desc_fr19),
            ("ufrac_eighth", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC Close", desc_fr19 + " Tie pays \u215b."),
            ("ufrac_3_eighths", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC Close", desc_fr19 + " Tie pays \u215c."),
        ):
            m1_f19 = _dc_replace(_mk_canon(mid=f"fr19_{fr_lbl}_ab", event_id="ev_fr19", q=q_ab19, desc=d_ab19, src=src_fr19, yt=f"yf19_{fr_lbl}_ab", nt=f"nf19_{fr_lbl}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), event_title=ev_ab19, start_ts=now_s - 3600.0)
            m2_f19 = _dc_replace(_mk_canon(mid=f"fr19_{fr_lbl}_m", event_id="ev_fr19", q=q_m19, desc=desc_fr19, src=src_fr19, yt=f"yf19_{fr_lbl}_m", nt=f"nf19_{fr_lbl}_m", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
            bk_f19 = {
                f"yf19_{fr_lbl}_ab": _mk_book(f"yf19_{fr_lbl}_ab", m1_f19.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf19_{fr_lbl}_ab": _mk_book(f"nf19_{fr_lbl}_ab", m1_f19.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf19_{fr_lbl}_m": _mk_book(f"yf19_{fr_lbl}_m", m2_f19.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf19_{fr_lbl}_m": _mk_book(f"nf19_{fr_lbl}_m", m2_f19.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1_f19, m2_f19], bk_f19, ver_fr19, now_ts=now_s), [], f"FRECHET19_{fr_lbl}")

        m_fr19_pos_ab = _dc_replace(_mk_canon(mid="fr19_pos_ab", event_id="ev_fr19p", q="Will BTC reach $110,000 AND Fed cut 25bps?", desc=desc_fr19, src=src_fr19, yt="yf19p_ab", nt="nf19p_ab", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
        m_fr19_pos_m = _dc_replace(_mk_canon(mid="fr19_pos_m", event_id="ev_fr19p", q="Will BTC reach $110,000?", desc=desc_fr19, src=src_fr19, yt="yf19p_m", nt="nf19p_m", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
        bk_fr19_pos = {
            "yf19p_ab": _mk_book("yf19p_ab", "fr19_pos_ab", [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nf19p_ab": _mk_book("nf19p_ab", "fr19_pos_ab", [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yf19p_m": _mk_book("yf19p_m", "fr19_pos_m", [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nf19p_m": _mk_book("nf19p_m", "fr19_pos_m", [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        self.assertEqual(len(r3.extract_frechet_conjunction_candidates([m_fr19_pos_ab, m_fr19_pos_m], bk_fr19_pos, ver_fr19, now_ts=now_s)), 1, "FRECHET_POS")

        # 4. GAS_R0 sanity check (GAS_NEITHER_FROM_GAMMA_OPPS == 0, positive controls, GAS_SCRAPE_CALLS == 0)
        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_10_end = _dt(2026, 5, 10, 23, 59, 59, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        bks_g19 = {t: _mk_book(t, "g19", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg19_a", "ng19_a", "yg19_b", "ng19_b")}
        raw_gas_neither19 = [
            {
                "id": "gn19_a", "conditionId": "0xgn19a", "question": "Will US regular gas hit $3.60 in May 2026?",
                "description": "AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Market resolves as neither if canceled.",
                "resolutionSource": "https://gasprices.aaa.com/", "clobTokenIds": ["yg19_a", "ng19_a"],
                "startDate": "2026-05-01T00:00:00Z", "endDate": "2026-05-31T23:59:59Z",
                "events": [{"id": "ev_gn19", "slug": "gas-gn19", "title": "US regular gas May 2026"}],
            },
            {
                "id": "gn19_b", "conditionId": "0xgn19b", "question": "Will US regular gas hit $3.40 in May 2026?",
                "description": "AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET. Market resolves as neither if canceled.",
                "resolutionSource": "https://gasprices.aaa.com/", "clobTokenIds": ["yg19_b", "ng19_b"],
                "startDate": "2026-05-01T00:00:00Z", "endDate": "2026-05-31T23:59:59Z",
                "events": [{"id": "ev_gn19", "slug": "gas-gn19", "title": "US regular gas May 2026"}],
            },
        ]
        canon_gn19 = dls.normalize_universe_to_canonical_markets(raw_gas_neither19)
        m_g19_base = _dc_replace(_mk_canon(mid="g19_base", event_id="ev_g19", q="Will US regular gas hit $3.50 in May 2026?", desc="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg19_a", nt="ng19_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")
        m_eu19 = _dc_replace(m_g19_base, market_id="g19_eu", event_id="ev_eu19", event_title="EU diesel May 2026", question="Will EU diesel hit 1,000 in May 2026?", description="Eurostat ARA diesel price in EUR per mt in CET.", resolution_source="https://ec.europa.eu/eurostat", fee_rate_bps=0.0)
        scrape_calls_g19 = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls_g19.append(1)):
            self.assertEqual(macro.detect_gas_cross_horizon_and_ladder_r0(canon_gn19, bks_g19, verifier=ver_may, now_ts=now_may), [], "GAS_NEITHER_FROM_GAMMA_OPPS")
            m_g19_wk = _dc_replace(m_g19_base, market_id="g19_wk", question="Will US regular gas hit $3.60 week of May 4, 2026?", start_ts=_dt(2026, 5, 4, 0, 0, tzinfo=ny).timestamp(), end_ts=may_10_end)
            m_g19_mo = _dc_replace(m_g19_base, market_id="g19_mo", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg19_b", no_token_id="ng19_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g19_wk, m_g19_mo], bks_g19, verifier=ver_may, now_ts=now_may)), 1, "GAS19_POS_WK_MO")
            m_g19_u8a = _dc_replace(m_g19_base, market_id="g19_u8a", question="Will US regular gas hit $3.60 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in UTC+8.")
            m_g19_u8b = _dc_replace(m_g19_base, market_id="g19_u8b", question="Will US regular gas hit $3.40 in May 2026?", description="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in UTC+08:00.", yes_token_id="yg19_b", no_token_id="ng19_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g19_u8a, m_g19_u8b], bks_g19, verifier=ver_may, now_ts=now_may)), 1, "GAS19_POS_UTC8")
            m_g19_eua = _dc_replace(m_eu19, market_id="g19_eua", question="Will EU diesel hit 1,100 in May 2026?")
            m_g19_eub = _dc_replace(m_eu19, market_id="g19_eub", question="Will EU diesel hit 1,000 in May 2026?", yes_token_id="yg19_b", no_token_id="ng19_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g19_eua, m_g19_eub], bks_g19, verifier=ver_may, now_ts=now_may)), 1, "GAS19_POS_EU_1000")
            m_g19_ca = _dc_replace(m_g19_base, market_id="g19_ca", question="Will US regular gas hit $3.60 in May 2026?", description=m_g19_base.description + " If canceled, resolves 50-50.")
            m_g19_cb = _dc_replace(m_g19_base, market_id="g19_cb", question="Will US regular gas hit $3.40 in May 2026?", description=m_g19_base.description + " If canceled, resolves 50-50.", yes_token_id="yg19_b", no_token_id="ng19_b")
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g19_ca, m_g19_cb], bks_g19, verifier=ver_may, now_ts=now_may)), 1, "GAS19_POS_CANCEL")
        self.assertEqual(scrape_calls_g19, [], "GAS_SCRAPE_CALLS")

    def test_40_iter20_unified_tpw_4field_and_boundary_hardening(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt, timezone as _tz
        import src.polymarket_research.tradfi_sports_zero_fee_engine as ts

        ny = macro.NY_TZ
        now_s = time.time()
        now_nov = _dt(2026, 11, 20, 12, 0, tzinfo=ny).timestamp()
        nov30_end_ts = _dt(2026, 11, 30, 23, 59, 59, tzinfo=ny).timestamp()

        # ------------------------------------------------------------------
        # 1. CM_B3_PYTH & B3 (Iter 20): (0.50) in question, unlisted qualifiers,
        #    "dips to" in UP desc, Unicode <=/>= in groupItemTitle, Title-Case
        #    "Meta" on non-META ev_title, Hit/Low/Dip in ev_title, below in is_close desc
        # ------------------------------------------------------------------
        ev_py20_c = {
            "id": "ev_py20",
            "slug": "nvda-pyth-close-20",
            "title": "NVDA Pyth Close November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T21:00:00Z",
            "resolutionSource": "https://pyth.network",
            "markets": [
                {
                    "id": "pc20_ok",
                    "conditionId": "0xpc20_ok",
                    "question": "Will NVDA close above $200 on Nov 30, 2026?",
                    "groupItemTitle": ">$200",
                    "description": "Resolves Yes if Pyth closing price is above $200 on Nov 30, 2026 in ET. If canceled, resolves 50-50.",
                    "clobTokenIds": ["ypc20_ok", "npc20_ok"],
                    "feeType": "zero_fees",
                },
            ],
        }
        ev_py20_h = {
            "id": "ev_py20",
            "slug": "nvda-pyth-hit-20",
            "title": "NVDA Pyth Hit November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T21:00:00Z",
            "resolutionSource": "https://pyth.network",
            "markets": [
                {
                    "id": "ph20_ok",
                    "conditionId": "0xph20_ok",
                    "question": "Will NVDA hit $190 in November?",
                    "groupItemTitle": "↑ $190",
                    "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $190 in November in ET. If canceled, resolves 50-50.",
                    "clobTokenIds": ["yph20_ok", "nph20_ok"],
                    "feeType": "zero_fees",
                },
            ],
        }
        r_py20_c_ok = ts.parse_pyth_close_event(ev_py20_c, "NVDA", "nvda-pyth-close-20")
        r_py20_h_ok = ts.parse_pyth_hit_event(ev_py20_h, "NVDA", "MONTHLY", "nvda-pyth-hit-20")
        self.assertEqual(len(r_py20_c_ok), 1, "CVH20_BASE_C")
        self.assertEqual(len(r_py20_h_ok), 1, "CVH20_BASE_H")

        def _row_from_py20(r_obj, *, is_close: bool, gl: str, ev_t: str) -> dict:
            return {
                "asset": r_obj.asset, "event_id": r_obj.event_id, "series_slug": r_obj.series_slug,
                "market_id": r_obj.market_id, "condition_id": r_obj.condition_id,
                "direction": ("DOWN" if getattr(r_obj, "is_downward", False) else "UP") if is_close else r_obj.direction,
                "is_downward": bool(getattr(r_obj, "is_downward", False)),
                "strike": r_obj.strike, "yes_token": r_obj.yes_token, "no_token": r_obj.no_token,
                "ask_yes": 0.45, "ask_no": 0.45,
                "start_ts": float(getattr(r_obj, "start_ts", now_nov - 3600.0)), "end_ts": float(r_obj.end_ts),
                "fee_rate": float(r_obj.fee_rate), "fee_exponent": float(r_obj.fee_exponent),
                "neg_risk": bool(r_obj.neg_risk), "neg_risk_market_id": str(r_obj.neg_risk_market_id),
                "uma_resolution_status": str(r_obj.uma_resolution_status), "cancel_rule_tag": str(r_obj.cancel_rule_tag),
                "tz_tag": str(r_obj.tz_tag), "oracle_feed": str(r_obj.oracle_feed), "desc_rule_sig": str(r_obj.desc_rule_sig),
                "question": r_obj.question, "groupItemTitle": gl, "event_title": ev_t, "description": r_obj.description,
            }

        row_py20_c_ok = _row_from_py20(r_py20_c_ok[0], is_close=True, gl=">$200", ev_t=ev_py20_c["title"])
        row_py20_h_ok = _row_from_py20(r_py20_h_ok[0], is_close=False, gl="↑ $190", ev_t=ev_py20_h["title"])
        self.assertEqual(len(ts.detect_pyth_close_vs_hit_boxes([row_py20_c_ok], [row_py20_h_ok], now_ts=now_nov, max_box_cost_net=0.994, require_identity=True)), 1, "CVH_REALISTIC_POS")

        # (0.50) in question + unlisted qualifiers across B3 & CM_B3_PYTH
        self.assertIsNone(bo.parse_barrier_direction("Will NVDA hit $190 (0.50) in November?"), "B3_20_050_PAREN")
        self.assertIsNone(r3.b3_parse_pyth_close_direction("Will NVDA close above $200 (0.50) on Nov 30, 2026?"), "PYTH20_050_PAREN")
        for q_lbl, qual in (
            ("perpetual", "perpetual"),
            ("futures", "futures"),
            ("fdv", "FDV"),
            ("gaap", "GAAP"),
            ("vwap", "VWAP"),
            ("unofficial", "unofficial"),
            ("core", "core"),
        ):
            ev_c_q = {
                **ev_py20_c,
                "markets": [{**ev_py20_c["markets"][0], "id": f"pc20_q_{q_lbl}", "question": f"Will NVDA {qual} close above $200 on Nov 30, 2026?"}],
            }
            ev_h_q = {
                **ev_py20_h,
                "markets": [{**ev_py20_h["markets"][0], "id": f"ph20_q_{q_lbl}", "question": f"Will NVDA {qual} hit $190 in November?"}],
            }
            self.assertEqual(ts.parse_pyth_close_event(ev_c_q, "NVDA", "nvda-pyth-close-20"), [], f"PYTH20_C_QUAL_{q_lbl}")
            self.assertEqual(ts.parse_pyth_hit_event(ev_h_q, "NVDA", "MONTHLY", "nvda-pyth-hit-20"), [], f"PYTH20_H_QUAL_{q_lbl}")
            self.assertEqual(
                ts.detect_pyth_close_vs_hit_boxes(
                    [{**row_py20_c_ok, "question": f"Will NVDA {qual} close above $200 on Nov 30, 2026?"}],
                    [row_py20_h_ok],
                    now_ts=now_nov, max_box_cost_net=0.994, require_identity=True,
                ),
                [],
                f"CVH20_QUAL_{q_lbl}",
            )

        # "dips to" in UP description
        ev_h_dip = {
            **ev_py20_h,
            "markets": [{**ev_py20_h["markets"][0], "id": "ph20_dips", "description": "Resolves Yes if 1m candle high dips to $190 in November in ET."}],
        }
        self.assertEqual(ts.parse_pyth_hit_event(ev_h_dip, "NVDA", "MONTHLY", "nvda-pyth-hit-20"), [], "B3_20_DIPS_IN_UP_DESC")
        self.assertEqual(
            ts.detect_pyth_close_vs_hit_boxes(
                [row_py20_c_ok],
                [{**row_py20_h_ok, "description": "Resolves Yes if 1m candle high dips to $190 in November in ET."}],
                now_ts=now_nov, max_box_cost_net=0.994, require_identity=True,
            ),
            [],
            "CVH20_DIPS_IN_UP_DESC",
        )

        # Unicode <= / >= in groupItemTitle
        self.assertEqual(
            ts.parse_pyth_hit_event({**ev_py20_h, "markets": [{**ev_py20_h["markets"][0], "groupItemTitle": "≥ $190"}]}, "NVDA", "MONTHLY", "nvda-pyth-hit-20"),
            [],
            "B3_20_UNICODE_GE_GL",
        )
        self.assertEqual(
            ts.parse_pyth_close_event({**ev_py20_c, "markets": [{**ev_py20_c["markets"][0], "groupItemTitle": "≤ $200"}]}, "NVDA", "nvda-pyth-close-20"),
            [],
            "PYTH20_UNICODE_LE_GL",
        )
        self.assertEqual(
            ts.detect_pyth_close_vs_hit_boxes(
                [{**row_py20_c_ok, "groupItemTitle": "≤ $200"}],
                [row_py20_h_ok],
                now_ts=now_nov, max_box_cost_net=0.994, require_identity=True,
            ),
            [],
            "CVH20_UNICODE_LE_GL",
        )

        # Title-Case "Meta" in ev_title on non-META
        self.assertEqual(
            ts.parse_pyth_close_event({**ev_py20_c, "title": "Meta Close November"}, "NVDA", "nvda-pyth-close-20"),
            [],
            "PYTH20_EV_META_TITLECASE_C",
        )
        self.assertEqual(
            ts.parse_pyth_hit_event({**ev_py20_h, "title": "Meta Hit November"}, "NVDA", "MONTHLY", "nvda-pyth-hit-20"),
            [],
            "PYTH20_EV_META_TITLECASE_H",
        )
        self.assertEqual(
            ts.detect_pyth_close_vs_hit_boxes(
                [{**row_py20_c_ok, "event_title": "Meta Close November"}],
                [row_py20_h_ok],
                now_ts=now_nov, max_box_cost_net=0.994, require_identity=True,
            ),
            [],
            "CVH20_EV_META_TITLECASE",
        )

        # Hit/Low/Dip mode/direction conflicts in ev_title
        self.assertEqual(ts.parse_pyth_close_event({**ev_py20_c, "title": "NVDA Hit November"}, "NVDA", "nvda-pyth-close-20"), [], "PYTH20_EV_HIT_ON_CLOSE")
        self.assertEqual(ts.parse_pyth_close_event({**ev_py20_c, "title": "NVDA Low November"}, "NVDA", "nvda-pyth-close-20"), [], "PYTH20_EV_LOW_ON_CLOSE")
        self.assertEqual(ts.parse_pyth_hit_event({**ev_py20_h, "title": "NVDA Low November"}, "NVDA", "MONTHLY", "nvda-pyth-hit-20"), [], "B3_20_EV_LOW_ON_UP")
        self.assertEqual(ts.parse_pyth_hit_event({**ev_py20_h, "title": "NVDA Dip November"}, "NVDA", "MONTHLY", "nvda-pyth-hit-20"), [], "B3_20_EV_DIP_ON_UP")

        # "below" in is_close desc on "above" q
        ev_c_below_desc = {
            **ev_py20_c,
            "markets": [{**ev_py20_c["markets"][0], "id": "pc20_bdesc", "description": "Resolves Yes if Pyth closing price is below $200 on Nov 30, 2026 in ET."}],
        }
        self.assertEqual(ts.parse_pyth_close_event(ev_c_below_desc, "NVDA", "nvda-pyth-close-20"), [], "PYTH20_BELOW_DESC_ON_ABOVE_Q")
        self.assertEqual(
            ts.detect_pyth_close_vs_hit_boxes(
                [{**row_py20_c_ok, "description": "Resolves Yes if Pyth closing price is below $200 on Nov 30, 2026 in ET."}],
                [row_py20_h_ok],
                now_ts=now_nov, max_box_cost_net=0.994, require_identity=True,
            ),
            [],
            "CVH20_BELOW_DESC_ON_ABOVE_Q",
        )

        # Positive control: B3_19_DOGE_050_POS == 1
        ev_b20_doge = {
            "id": "ev_b20_doge",
            "slug": "doge-hit-nov20",
            "title": "DOGE Hit November",
            "startDate": "2026-11-01T00:00:00Z",
            "endDate": "2026-11-30T23:59:59Z",
            "resolutionSource": "https://www.binance.com",
            "markets": [
                {"id": "b20_ok1", "question": "Will DOGE hit $0.50 in November?", "groupItemTitle": "↑ $0.50", "description": "Resolves Yes if any 1m candle high reaches $0.50 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yb20_1", "nb20_1"]},
                {"id": "b20_ok2", "question": "Will DOGE hit $0.60 in November?", "groupItemTitle": "↑ $0.60", "description": "Resolves Yes if any 1m candle high reaches $0.60 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yb20_2", "nb20_2"]},
            ],
        }
        rungs_b20 = bo.parse_hit_event(ev_b20_doge, "DOGE", "MONTHLY", "doge-hit-nov20")
        self.assertEqual([r.market_id for r in rungs_b20], ["b20_ok1", "b20_ok2"], "B3_20_DOGE_050_RUNGS")
        rows_b20_pos = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.55 if r.strike == 0.50 else 0.25, "ask_no": 0.55 if r.strike == 0.50 else 0.40,
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
                "tz_tag": r.tz_tag, "oracle_feed": r.oracle_feed, "desc_rule_sig": r.desc_rule_sig,
                "question": r.question, "groupItemTitle": f"↑ ${r.strike:g}", "event_title": "DOGE Hit November",
                "description": str(getattr(r, "description", "") or f"Resolves Yes if any 1m candle high reaches ${r.strike:g} in ET. If canceled, resolves 50-50."),
            }
            for r in rungs_b20
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(rows_b20_pos, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)), 1, "B3_19_DOGE_050_POS")

        # ------------------------------------------------------------------
        # 2. V7_FRECHET & V7_MBKT (Iter 20): " and " / " & " with conflicting
        #    ETH event_title/description, non-macro % in cl_matched/m_marg.q,
        #    all 8 cl_b modifiers, and 0.5/$0.50/3/10/7/10/2x in ev_title/question
        # ------------------------------------------------------------------
        ver_fr20 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr20 = "Official Reuters settlement criteria in ET."
        src_fr20 = "https://www.reuters.com"
        fr20_cases = [
            ("and_eth_ev", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "ETH Close", desc_fr20),
            ("amp_eth_ev", "Will BTC reach $110,000 & Fed cut 25bps?", "Will BTC reach $110,000?", "ETH Close", desc_fr20),
            ("and_eth_desc", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC Close", desc_fr20 + " Settles using ETH spot."),
            ("nonmacro_pct_both", "Will BTC exceed $110,000 50% AND Fed cut 25bps?", "Will BTC exceed $110,000 50%?", "BTC Close", desc_fr20),
            ("nonmacro_pct_unanch", "Will BTC reach $110,000 50% AND Fed cut 25bps?", "Will BTC reach $110,000 50%?", "BTC Close", desc_fr20),
            ("clb_flash", "Will BTC reach $110,000 AND flash GDP exceed 2%?", "Will BTC reach $110,000?", "BTC Close", desc_fr20),
            ("clb_initial", "Will BTC reach $110,000 AND initial CPI exceed 3%?", "Will BTC reach $110,000?", "BTC Close", desc_fr20),
            ("clb_advance", "Will BTC reach $110,000 AND advance GDP exceed 2%?", "Will BTC reach $110,000?", "BTC Close", desc_fr20),
            ("clb_unrevised", "Will BTC reach $110,000 AND unrevised CPI exceed 3%?", "Will BTC reach $110,000?", "BTC Close", desc_fr20),
            ("clb_unofficial", "Will BTC reach $110,000 AND unofficial GDP exceed 2%?", "Will BTC reach $110,000?", "BTC Close", desc_fr20),
            ("clb_peak", "Will BTC reach $110,000 AND ETH peak $4,000?", "Will BTC reach $110,000?", "BTC Close", desc_fr20),
            ("clb_high", "Will BTC reach $110,000 AND ETH high $4,000?", "Will BTC reach $110,000?", "BTC Close", desc_fr20),
            ("clb_low", "Will BTC reach $110,000 AND ETH low $2,000?", "Will BTC reach $110,000?", "BTC Close", desc_fr20),
            ("ev_0_5", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC 0.5", desc_fr20),
            ("ev_d0_50", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC $0.50", desc_fr20),
            ("ev_3_10", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC 3/10", desc_fr20),
            ("ev_7_10", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC 7/10", desc_fr20),
            ("ev_2x", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC 2x", desc_fr20),
            ("q_0_5", "Will BTC reach $110,000 AND Fed cut 0.5?", "Will BTC reach $110,000?", "BTC Close", desc_fr20),
            ("q_d0_50", "Will BTC reach $110,000 AND ETH hit $0.50?", "Will BTC reach $110,000?", "BTC Close", desc_fr20),
            ("q_3_10", "Will BTC reach $110,000 3/10 AND Fed cut 25bps?", "Will BTC reach $110,000 3/10?", "BTC Close", desc_fr20),
            ("q_7_10", "Will BTC reach $110,000 7/10 AND Fed cut 25bps?", "Will BTC reach $110,000 7/10?", "BTC Close", desc_fr20),
            ("q_2x", "Will BTC reach $110,000 2x AND Fed cut 25bps?", "Will BTC reach $110,000 2x?", "BTC Close", desc_fr20),
        ]
        for f_lbl, q_ab20, q_m20, ev_ab20, d_ab20 in fr20_cases:
            m1_f20 = _dc_replace(_mk_canon(mid=f"fr20_{f_lbl}_ab", event_id="ev_fr20", q=q_ab20, desc=d_ab20, src=src_fr20, yt=f"yf20_{f_lbl}_ab", nt=f"nf20_{f_lbl}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), event_title=ev_ab20, start_ts=now_s - 3600.0)
            m2_f20 = _dc_replace(_mk_canon(mid=f"fr20_{f_lbl}_m", event_id="ev_fr20", q=q_m20, desc=desc_fr20, src=src_fr20, yt=f"yf20_{f_lbl}_m", nt=f"nf20_{f_lbl}_m", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
            bk_f20 = {
                f"yf20_{f_lbl}_ab": _mk_book(f"yf20_{f_lbl}_ab", m1_f20.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf20_{f_lbl}_ab": _mk_book(f"nf20_{f_lbl}_ab", m1_f20.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf20_{f_lbl}_m": _mk_book(f"yf20_{f_lbl}_m", m2_f20.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf20_{f_lbl}_m": _mk_book(f"nf20_{f_lbl}_m", m2_f20.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1_f20, m2_f20], bk_f20, ver_fr20, now_ts=now_s), [], f"FRECHET20_{f_lbl}")

        # Positive controls: FRECHET_POS == 1 + Team B advance + MBKT_POS == 2
        for fp_lbl, fp_q_ab, fp_q_m in (
            ("FRECHET_POS", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?"),
            ("FRECHET_TEAM_ADVANCE", "Will BTC reach $110,000 AND Team B advance?", "Will BTC reach $110,000?"),
        ):
            mp1 = _dc_replace(_mk_canon(mid=f"fr20p_{fp_lbl}_ab", event_id="ev_fr20p", q=fp_q_ab, desc=desc_fr20, src=src_fr20, yt=f"yf20p_{fp_lbl}_ab", nt=f"nf20p_{fp_lbl}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
            mp2 = _dc_replace(_mk_canon(mid=f"fr20p_{fp_lbl}_m", event_id="ev_fr20p", q=fp_q_m, desc=desc_fr20, src=src_fr20, yt=f"yf20p_{fp_lbl}_m", nt=f"nf20p_{fp_lbl}_m", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
            bkp = {
                f"yf20p_{fp_lbl}_ab": _mk_book(f"yf20p_{fp_lbl}_ab", mp1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf20p_{fp_lbl}_ab": _mk_book(f"nf20p_{fp_lbl}_ab", mp1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf20p_{fp_lbl}_m": _mk_book(f"yf20p_{fp_lbl}_m", mp2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf20p_{fp_lbl}_m": _mk_book(f"nf20p_{fp_lbl}_m", mp2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(len(r3.extract_frechet_conjunction_candidates([mp1, mp2], bkp, ver_fr20, now_ts=now_s)), 1, fp_lbl)

        desc_mb20 = "Resolves by Binance BTCUSDT 1m candle close at 12:00 PM ET."
        d5_20 = _dyn_date(now_s, 5)
        m_mb20_rng = _mk_canon(mid="mb20_rng", q=f"Will BTC be between $84,000 and $86,000 on {d5_20}?", group_title="$84,000-$86,000", desc=desc_mb20, neg_risk=True, nr_gid="nr_mb20_1", yt="ymb20_r", nt="nmb20_r", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_mb20_gt80 = _mk_canon(mid="mb20_gt80", q=f"Will BTC be above $80,000 on {d5_20}?", desc=desc_mb20, neg_risk=True, nr_gid="nr_mb20_2", yt="ymb20_gt", nt="nmb20_gt", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_mb20_lt80 = _mk_canon(mid="mb20_lt80", q=f"Will BTC be below $80,000 on {d5_20}?", desc=desc_mb20, neg_risk=True, nr_gid="nr_mb20_2", yt="ymb20_lt", nt="nmb20_lt", fee_bps=0.0, end_ts=now_s + 86400.0)
        bks_mb20 = {
            "ymb20_r": _mk_book("ymb20_r", "mb20_rng", [(0.86, 100.0)], [(0.80, 100.0)], now_ts=now_s),
            "nmb20_r": _mk_book("nmb20_r", "mb20_rng", [(0.15, 100.0)], [(0.13, 100.0)], now_ts=now_s),
            "ymb20_gt": _mk_book("ymb20_gt", "mb20_gt80", [(0.30, 100.0)], [(0.28, 100.0)], now_ts=now_s),
            "nmb20_gt": _mk_book("nmb20_gt", "mb20_gt80", [(0.71, 100.0)], [(0.69, 100.0)], now_ts=now_s),
            "ymb20_lt": _mk_book("ymb20_lt", "mb20_lt80", [(0.50, 100.0)], [(0.48, 100.0)], now_ts=now_s),
            "nmb20_lt": _mk_book("nmb20_lt", "mb20_lt80", [(0.52, 100.0)], [(0.50, 100.0)], now_ts=now_s),
        }
        ver_mb20 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))
        mbkt20_pos = v7m.detect_m_bucket_interval_partition_arbs([m_mb20_rng, m_mb20_gt80, m_mb20_lt80], bks_mb20, verifier=ver_mb20, now_ts=now_s)
        self.assertEqual(len([r for r in mbkt20_pos if r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)]), 2, "MBKT_POS")

        # ------------------------------------------------------------------
        # 3. DLS Strike / FAMILY_F & WX / FAMILY_H (Iter 20)
        # ------------------------------------------------------------------
        desc_bin20 = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        m_s20_ok_80 = _mk_canon(mid="s20_ok_80", event_id="ev_s20", q="Will BTC close above $80,000?", desc=desc_bin20, yt="ys20_80", nt="ns20_80", end_ts=nov30_end_ts)
        m_s20_ok_90 = _mk_canon(mid="s20_ok_90", event_id="ev_s20", q="Will BTC close below $90,000?", desc=desc_bin20, yt="ys20_90", nt="ns20_90", end_ts=nov30_end_ts)
        bks_s20 = {
            "ys20_80": _mk_book("ys20_80", "s20_ok_80", [(0.45, 60.0)], now_ts=now_s),
            "ns20_80": _mk_book("ns20_80", "s20_ok_80", [(0.56, 60.0)], now_ts=now_s),
            "ys20_90": _mk_book("ys20_90", "s20_ok_90", [(0.45, 60.0)], now_ts=now_s),
            "ns20_90": _mk_book("ns20_90", "s20_ok_90", [(0.56, 60.0)], now_ts=now_s),
            "ys20_bad": _mk_book("ys20_bad", "s20_bad", [(0.40, 60.0)], now_ts=now_s),
            "ns20_bad": _mk_book("ns20_bad", "s20_bad", [(0.40, 60.0)], now_ts=now_s),
        }

        # 3a. Prefix-YES & bare-verb boundary affirmations on GT & LT (Strike + WX)
        for s_lbl, cl_s in (
            ("yes_at", "YES at $85,000."),
            ("yes_colon", "YES: $85,000."),
            ("yes_eq", "YES = $85,000."),
            ("yes_arrow", "YES -> $85,000."),
            ("exact_counts", "Exact $85,000 counts."),
            ("at_counts", "At $85,000, this market counts."),
            ("exact_satisfies", "Exact $85,000 satisfies the target."),
            ("comma_counts", "Below $85,000 resolves NO, at $85,000 counts."),
        ):
            for dir_lbl, q_dir, ok_m in (("GT", "Will BTC close above $85,000?", m_s20_ok_80), ("LT", "Will BTC close below $85,000?", m_s20_ok_90)):
                m_sb = _dc_replace(_mk_canon(mid="s20_bad", event_id="ev_s20", q=q_dir, desc=f"{desc_bin20} {cl_s}", yt="ys20_bad", nt="ns20_bad", end_ts=nov30_end_ts), event_title="BTC Close")
                self.assertIsNone(dls.parse_strike_contract(m_sb), f"STRIKE20_BY_{dir_lbl}_{s_lbl}")
                opps_sb, _ = dls.detect_family_f_price_strike_ladders([ok_m, m_sb], bks_s20, now_ts=now_s)
                self.assertEqual([o for o in opps_sb if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F20_BY_{dir_lbl}_{s_lbl}")

        def _mk_wx20(
            mid: str,
            q: str,
            *,
            gl: str = "",
            ev_t: str = "",
            desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees in ET.",
            nr_gid: str = "nr_wx20",
            yt: str = "yw20_bad",
            nt: str = "nw20_bad",
            uma_status: str = "",
        ) -> dls.CanonicalBinaryMarket:
            m = _mk_canon(
                mid=mid,
                event_id="ev_wx20",
                q=q,
                group_title=gl,
                desc=desc,
                src="https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA",
                neg_risk=True,
                nr_gid=nr_gid,
                yt=yt,
                nt=nt,
                fee_bps=0.0,
                end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp(),
                uma_status=uma_status,
            )
            return _dc_replace(m, event_title=(ev_t or q))

        m_wx20_ok_lo = _mk_wx20("wx20_ok_lo", "Will KLGA highest temperature on May 20, 2026 be 45°F or lower?", nr_gid="nr_wx20_ok1", yt="yw20_ok1", nt="nw20_ok1")
        m_wx20_ok_hi = _mk_wx20("wx20_ok_hi", "Will KLGA highest temperature on May 20, 2026 be 55°F or higher?", nr_gid="nr_wx20_ok2", yt="yw20_ok2", nt="nw20_ok2")
        bks_wx20 = {
            "yw20_ok1": _mk_book("yw20_ok1", "wx20_ok_lo", [(0.60, 60.0)], now_ts=now_s),
            "nw20_ok1": _mk_book("nw20_ok1", "wx20_ok_lo", [(0.45, 60.0)], now_ts=now_s),
            "yw20_ok2": _mk_book("yw20_ok2", "wx20_ok_hi", [(0.60, 60.0)], now_ts=now_s),
            "nw20_ok2": _mk_book("nw20_ok2", "wx20_ok_hi", [(0.45, 60.0)], now_ts=now_s),
            "yw20_bad": _mk_book("yw20_bad", "wx20_bad", [(0.40, 60.0)], now_ts=now_s),
            "nw20_bad": _mk_book("nw20_bad", "wx20_bad", [(0.40, 60.0)], now_ts=now_s),
        }
        for w_lbl, cl_w in (("yes_at_50", "YES at 50°F."), ("exact_50_counts", "Exact 50°F counts.")):
            for dir_lbl, q_w, ok_wm in (
                ("GT", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", m_wx20_ok_lo),
                ("LT", "Will KLGA highest temperature on May 20, 2026 be below 50°F?", m_wx20_ok_hi),
            ):
                m_wb = _mk_wx20("wx20_bad", q_w, desc=f"Resolves per Weather Underground KLGA in ET. {cl_w}")
                self.assertIsNone(dls.parse_weather_measurable_contract(m_wb), f"WX20_BY_{dir_lbl}_{w_lbl}")
                opps_wb, _ = dls.detect_family_h_weather_measurable([ok_wm, m_wb], bks_wx20)
                self.assertEqual([o for o in opps_wb if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_H20_BY_{dir_lbl}_{w_lbl}")

        # 3b. Unspaced "16.00ET" / "16:00ET" / "4pmET", "Otherwise resolves YES.", desc "before 4:00 PM ET", ev_title 15m vs 1m
        m_s20_eod = _dc_replace(_mk_canon(mid="s20_eod", event_id="ev_s20", q="Will BTC close above $80,000 on Nov 30, 2026 at 23:59:59 ET?", desc="Resolves per Binance BTCUSDT 1m candle close in ET.", yt="ys20_80", nt="ns20_80", end_ts=nov30_end_ts), event_title="BTC Close")
        for clk_tok in ("16.00ET", "16:00ET", "4pmET"):
            m_uc = _dc_replace(_mk_canon(mid="s20_bad", event_id="ev_s20", q=f"Will BTC close above $85,000 on Nov 30, 2026 at {clk_tok}?", desc="Resolves per Binance BTCUSDT 1m candle close in ET.", yt="ys20_bad", nt="ns20_bad", end_ts=nov30_end_ts), event_title="BTC Close")
            p_uc = dls.parse_strike_contract(m_uc)
            self.assertIsNotNone(p_uc, f"STRIKE20_UNSPACED_CLK_{clk_tok}")
            self.assertEqual(p_uc.cutoff_ts_utc, _dt(2026, 11, 30, 16, 0, 0, tzinfo=ny).timestamp(), f"STRIKE20_TS_{clk_tok}")
            opps_uc, _ = dls.detect_family_f_price_strike_ladders([m_s20_eod, m_uc], bks_s20, now_ts=now_s)
            self.assertEqual([o for o in opps_uc if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F20_CLK_{clk_tok}_VS_EOD")

        self.assertIsNone(dls.parse_strike_contract(_dc_replace(_mk_canon(mid="s20_oth", event_id="ev_s20", q="Will BTC close above $85,000?", desc=desc_bin20 + " Otherwise resolves YES.", yt="ys20_bad", nt="ns20_bad", end_ts=nov30_end_ts), event_title="BTC Close")), "STRIKE20_OTHERWISE_YES")
        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx20("wx20_oth", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground KLGA in ET. Otherwise resolves YES.")), "WX20_OTHERWISE_YES")
        self.assertIsNone(dls.parse_strike_contract(_dc_replace(_mk_canon(mid="s20_bef", event_id="ev_s20", q="Will BTC close above $85,000 on Nov 30, 2026?", desc="Resolves per Binance BTCUSDT 1m candle close before 4:00 PM ET.", yt="ys20_bad", nt="ns20_bad", end_ts=nov30_end_ts), event_title="BTC Close")), "STRIKE20_DESC_BEFORE_4PM")

        m_s20_15m_conflict = _dc_replace(_mk_canon(mid="s20_15mc", event_id="ev_s20", q="Will BTC close above $85,000?", desc=desc_bin20, yt="ys20_bad", nt="ns20_bad", end_ts=nov30_end_ts), event_title="BTC 15m Close")
        self.assertIsNone(dls.parse_strike_contract(m_s20_15m_conflict), "STRIKE20_EV_15M_DESC_1M_CONFLICT")
        m_s20_15m = _dc_replace(_mk_canon(mid="s20_15m", event_id="ev_s20", q="Will BTC close above $85,000?", desc="Resolves per Binance BTCUSDT 15m candle close at 12:00 PM ET.", yt="ys20_bad", nt="ns20_bad", end_ts=nov30_end_ts), event_title="BTC 15m Close")
        opps_tf, rej_tf = dls.detect_family_f_price_strike_ladders([m_s20_ok_80, m_s20_15m], bks_s20, now_ts=now_s)
        self.assertEqual([o for o in opps_tf if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "FAM_F20_EV_15M_VS_1M")
        self.assertIn("STRIKE_TIMEFRAME_OR_SCOPE_MISMATCH", rej_tf)

        # 3c. Standalone "false" / "zero" / "50-50" across ALL 4 fields in Strike & WX
        for tok_s in ("false", "zero", "50-50"):
            for fld_n in ("question", "group_item_title", "event_title", "description"):
                for cmp_lbl, base_q, base_gl in (("GTE", "Will BTC close $85,000 or higher?", ""), ("RANGE", "Will BTC close between $84,000 and $86,000?", "$84,000-$86,000")):
                    kw_s = {"q": base_q, "gl": base_gl, "ev": "BTC Close", "desc": desc_bin20}
                    if fld_n == "question":
                        kw_s["q"] = f"{base_q[:-1]} (at $85,000, {tok_s})?"
                    elif fld_n == "group_item_title":
                        kw_s["gl"] = f"{base_gl or '$85,000'} (at $85,000, {tok_s})"
                    elif fld_n == "event_title":
                        kw_s["ev"] = f"BTC Close (at $85,000, {tok_s})"
                    else:
                        kw_s["desc"] = f"{desc_bin20} At $85,000, {tok_s}."
                    m_st = _dc_replace(_mk_canon(mid="s20_bad", event_id="ev_s20", q=kw_s["q"], group_title=kw_s["gl"], desc=kw_s["desc"], yt="ys20_bad", nt="ns20_bad", end_ts=nov30_end_ts), event_title=kw_s["ev"])
                    self.assertIsNone(dls.parse_strike_contract(m_st), f"STRIKE20_{cmp_lbl}_{tok_s}_{fld_n}")

                for cmp_lbl, base_q, base_gl in (("GTE", "Will KLGA highest temperature on May 20, 2026 be 75°F or higher?", ""), ("RANGE", "Will KLGA highest temperature on May 20, 2026 be 74-75°F?", "74-75°F")):
                    kw_w = {"q": base_q, "gl": base_gl, "ev": "KLGA High on May 20, 2026", "desc": "Resolves per Weather Underground KLGA in ET."}
                    if fld_n == "question":
                        kw_w["q"] = f"{base_q[:-1]} (at 75°F, {tok_s})?"
                    elif fld_n == "group_item_title":
                        kw_w["gl"] = f"{base_gl or '75°F'} (at 75°F, {tok_s})"
                    elif fld_n == "event_title":
                        kw_w["ev"] = f"KLGA High on May 20, 2026 (at 75°F, {tok_s})"
                    else:
                        kw_w["desc"] = f"Resolves per Weather Underground KLGA in ET. At 75°F, {tok_s}."
                    m_wt = _mk_wx20("wx20_bad", kw_w["q"], gl=kw_w["gl"], ev_t=kw_w["ev"], desc=kw_w["desc"])
                    self.assertIsNone(dls.parse_weather_measurable_contract(m_wt), f"WX20_{cmp_lbl}_{tok_s}_{fld_n}")

        # 3d. WX clock_sig parity ("at noon" vs "at midnight") in H.2a & H.3
        m_wx_noon_h = _mk_wx20("wx20_nh", "Will KLGA highest temperature on May 20, 2026 be 70°F or higher at noon?", desc="Resolves per Weather Underground KLGA in ET at noon.", nr_gid="nr_wx20_h2a", yt="yw20_ok1", nt="nw20_ok1")
        m_wx_mid_h = _mk_wx20("wx20_mh", "Will KLGA highest temperature on May 20, 2026 be 65°F or higher at midnight?", desc="Resolves per Weather Underground KLGA in ET at midnight.", nr_gid="nr_wx20_h2a", yt="yw20_ok2", nt="nw20_ok2")
        opps_h2a, rej_h2a = dls.detect_family_h_weather_measurable([m_wx_noon_h, m_wx_mid_h], bks_wx20)
        self.assertEqual([o for o in opps_h2a if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "WX20_H2A_CLOCK_SIG")
        self.assertIn("WEATHER_CLOCK_MISMATCH", rej_h2a, f"WX20_H2A_REJ={rej_h2a}")

        m_wx_noon_hi = _mk_wx20("wx20_n3h", "Will KLGA highest temperature on May 20, 2026 be 60-61°F at noon?", gl="60-61°F", desc="Resolves per Weather Underground KLGA in ET at noon.", nr_gid="nr_wx20_3h", yt="yw20_ok1", nt="nw20_ok1")
        m_wx_mid_lo = _mk_wx20("wx20_m3l", "Will KLGA lowest temperature on May 20, 2026 be 65-66°F at midnight?", gl="65-66°F", desc="Resolves per Weather Underground KLGA in ET at midnight.", nr_gid="nr_wx20_3l", yt="yw20_ok2", nt="nw20_ok2")
        opps_h3, rej_h3 = dls.detect_family_h_weather_measurable([m_wx_noon_hi, m_wx_mid_lo], bks_wx20)
        self.assertEqual([o for o in opps_h3 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "WX20_H3_CLOCK_SIG")
        self.assertIn("WEATHER_CLOCK_MISMATCH", rej_h3, f"WX20_H3_REJ={rej_h3}")

        # 3e. Strike q "close" masking desc "hits" + ev_title/gl intraday/spot/average/500/FDV one day after launch
        self.assertIsNone(
            dls.parse_strike_contract(_dc_replace(_mk_canon(mid="s20_ch", event_id="ev_s20", q="Will BTC close above $85,000?", desc="Resolves Yes if Binance BTCUSDT 1m candle hits $85,000 in ET.", yt="ys20_bad", nt="ns20_bad", end_ts=nov30_end_ts), event_title="BTC Close")),
            "STRIKE20_CLOSE_MASKS_HITS",
        )
        for q_sc_lbl, ev_sc, gl_sc, desc_sc in (
            ("ev_intraday", "BTC intraday Close", "", desc_bin20),
            ("gl_intraday", "BTC Close", "intraday >$85,000", desc_bin20),
            ("ev_average", "BTC average Close", "", desc_bin20),
            ("gl_average", "BTC Close", "average >$85,000", desc_bin20),
            ("ev_500", "BTC 500 Close", "", desc_bin20),
            ("gl_500", "BTC Close", "500 >$85,000", desc_bin20),
        ):
            self.assertIsNone(
                dls.parse_strike_contract(_dc_replace(_mk_canon(mid="s20_bad", event_id="ev_s20", q="Will BTC close above $85,000?", group_title=gl_sc, desc=desc_sc, yt="ys20_bad", nt="ns20_bad", end_ts=nov30_end_ts), event_title=ev_sc)),
                f"STRIKE20_QUAL_{q_sc_lbl}",
            )
        m_s20_spot = _dc_replace(_mk_canon(mid="s20_spot", event_id="ev_s20", q="Will BTC close above $85,000?", desc=desc_bin20, yt="ys20_bad", nt="ns20_bad", end_ts=nov30_end_ts), event_title="BTC spot Close")
        opps_spot, rej_spot = dls.detect_family_f_price_strike_ladders([m_s20_ok_80, m_s20_spot], bks_s20, now_ts=now_s)
        self.assertEqual([o for o in opps_spot if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "FAM_F20_EV_SPOT_VS_BASE")
        self.assertIn("STRIKE_TIMEFRAME_OR_SCOPE_MISMATCH", rej_spot)

        m_fdv_a = _dc_replace(_mk_canon(mid="s20_fdva", event_id="ev_fdv20", q="Will TokenX FDV be above $1B?", desc="Resolves per CoinGecko FDV at 12:00 PM ET.", src="https://www.coingecko.com", yt="ys20_80", nt="ns20_80", end_ts=nov30_end_ts), event_title="TokenX FDV")
        m_fdv_b = _dc_replace(_mk_canon(mid="s20_fdvb", event_id="ev_fdv20", q="Will TokenX FDV be above $2B?", desc="Resolves per CoinGecko FDV one day after launch at 12:00 PM ET.", src="https://www.coingecko.com", yt="ys20_bad", nt="ns20_bad", end_ts=nov30_end_ts), event_title="TokenX FDV one day after launch")
        self.assertIsNone(dls.parse_strike_contract(m_fdv_b), "STRIKE20_FDV_1D_AFTER_LAUNCH_TPW")
        opps_fdv, _ = dls.detect_family_f_price_strike_ladders([m_fdv_a, m_fdv_b], bks_s20, now_ts=now_s)
        self.assertEqual([o for o in opps_fdv if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "FAM_F20_FDV_1D_AFTER_LAUNCH")

        # 3f. WX bare city conflict ("in Chicago" in KLGA desc)
        self.assertIsNone(
            dls.parse_weather_measurable_contract(_mk_wx20("wx20_chi", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in Chicago in whole degrees in ET.")),
            "WX20_CHICAGO_IN_KLGA_DESC",
        )

        # ------------------------------------------------------------------
        # 4. Positive Controls: ($85,000 exact resolves NO), Below $85,000 (including $85,000) resolves NO,
        #    WX RANGE 72-73°F, KLGA + New York, D-001 KMIA, GAS_SCRAPE_CALLS == 0
        # ------------------------------------------------------------------
        p_ex_no = dls.parse_strike_contract(_mk_canon(mid="s20_exno", event_id="ev_s20p", q="Will BTC close above $85,000?", desc=desc_bin20 + " ($85,000 exact resolves NO.)", yt="ys20_p1", nt="ns20_p1", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_ex_no, "POS20_EXACT_RESOLVES_NO")
        self.assertEqual(p_ex_no.comparator, "GT", "POS20_EXACT_RESOLVES_NO")

        p_bel_no = dls.parse_strike_contract(_mk_canon(mid="s20_belno", event_id="ev_s20p", q="Will BTC close above $85,000?", desc=desc_bin20 + " Below $85,000 (including $85,000) resolves NO.", yt="ys20_p2", nt="ns20_p2", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_bel_no, "POS20_BELOW_INCL_RESOLVES_NO")
        self.assertEqual(p_bel_no.comparator, "GT", "POS20_BELOW_INCL_RESOLVES_NO")

        pw20_rng = dls.parse_weather_measurable_contract(_mk_wx20("wx20_rng", "Will KLGA highest temperature on May 20, 2026 be 72-73°F?", gl="72-73°F", desc="Resolves per Weather Underground KLGA in ET. 72-73°F resolves YES."))
        self.assertIsNotNone(pw20_rng, "POS20_WX_RANGE_72_73")
        self.assertEqual((pw20_rng.comparator, pw20_rng.low_val, pw20_rng.high_val), ("RANGE", 72.0, 73.0), "POS20_WX_RANGE_72_73")

        pw20_ny = dls.parse_weather_measurable_contract(_mk_wx20("wx20_ny", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in New York in whole degrees in ET."))
        self.assertIsNotNone(pw20_ny, "POS20_KLGA_NEW_YORK")
        self.assertEqual(pw20_ny.station_or_agency, "KLGA", "POS20_KLGA_NEW_YORK")

        m_kmia20_1 = _mk_canon(mid="6707503", event_id="ev_kmia20", q="Will the highest temperature in Miami be 82°F or higher on November 7, 2026?", desc="Wunderground KMIA station.", src="https://www.wunderground.com/history/daily/us/fl/miami/KMIA", yt="ykm20_1", nt="nkm20_1", fee_bps=0.0, end_ts=_dt(2026, 11, 8, 4, 59, 59, tzinfo=_tz.utc).timestamp(), uma_status="disputed")
        m_kmia20_2 = _mk_canon(mid="6707502", event_id="ev_kmia20", q="Will the highest temperature in Miami be between 80°F and 81°F on November 7, 2026?", group_title="80-81°F", desc="Wunderground KMIA station.", src="https://www.wunderground.com/history/daily/us/fl/miami/KMIA", yt="ykm20_2", nt="nkm20_2", fee_bps=0.0, end_ts=_dt(2026, 11, 8, 4, 59, 59, tzinfo=_tz.utc).timestamp(), uma_status="disputed")
        bks_kmia20 = {t: _mk_book(t, m.market_id, [(0.01, 60.0)], now_ts=now_s) for m, ts_pair in ((m_kmia20_1, ("ykm20_1", "nkm20_1")), (m_kmia20_2, ("ykm20_2", "nkm20_2"))) for t in ts_pair}
        opps_km20, rej_km20 = dls.detect_family_h_weather_measurable([m_kmia20_1, m_kmia20_2], bks_kmia20)
        self.assertEqual(rej_km20.get("D001_DISPUTED_KMIA_QUARANTINED"), 2, "POS20_D001_KMIA")
        self.assertEqual(opps_km20, [], "POS20_D001_KMIA_ZERO_OPPS")

        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        m_g20_a = _dc_replace(_mk_canon(mid="g20_a", event_id="ev_g20", q="Will US regular gas hit $3.60 in May 2026?", desc="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg20_a", nt="ng20_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")
        m_g20_b = _dc_replace(m_g20_a, market_id="g20_b", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg20_b", no_token_id="ng20_b")
        bks_g20 = {t: _mk_book(t, "g20", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg20_a", "ng20_a", "yg20_b", "ng20_b")}
        scrape_calls_g20 = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls_g20.append(1)):
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g20_a, m_g20_b], bks_g20, verifier=ver_may, now_ts=now_may)), 1, "GAS20_POS")
        self.assertEqual(scrape_calls_g20, [], "GAS_SCRAPE_CALLS")

    def test_41_iter21_structural_boundary_invert_precip_frechet_synth(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt, timezone as _tz
        from types import SimpleNamespace as _SimpleNS
        import math
        import src.polymarket_research.tradfi_sports_zero_fee_engine as ts

        ny = macro.NY_TZ
        now_s = time.time()
        nov30_end_ts = _dt(2026, 11, 30, 23, 59, 59, tzinfo=ny).timestamp()

        # ------------------------------------------------------------------
        # 1. DLS Strike & WX Boundary-YES (Iter 21)
        # ------------------------------------------------------------------
        desc_bin21 = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."
        m_s21_ok_80 = _mk_canon(mid="s21_ok_80", event_id="ev_s21", q="Will BTC close above $80,000?", desc=desc_bin21, yt="ys21_80", nt="ns21_80", end_ts=nov30_end_ts)
        m_s21_ok_90 = _mk_canon(mid="s21_ok_90", event_id="ev_s21", q="Will BTC close below $90,000?", desc=desc_bin21, yt="ys21_90", nt="ns21_90", end_ts=nov30_end_ts)
        bks_s21 = {
            "ys21_80": _mk_book("ys21_80", "s21_ok_80", [(0.45, 60.0)], now_ts=now_s),
            "ns21_80": _mk_book("ns21_80", "s21_ok_80", [(0.56, 60.0)], now_ts=now_s),
            "ys21_90": _mk_book("ys21_90", "s21_ok_90", [(0.45, 60.0)], now_ts=now_s),
            "ns21_90": _mk_book("ns21_90", "s21_ok_90", [(0.56, 60.0)], now_ts=now_s),
            "ys21_bad": _mk_book("ys21_bad", "s21_bad", [(0.40, 60.0)], now_ts=now_s),
            "ns21_bad": _mk_book("ns21_bad", "s21_bad", [(0.40, 60.0)], now_ts=now_s),
        }

        strike_by_clauses = (
            ("at_comma_yes", "At $85,000, YES.", ""),
            ("at_nocomma_yes", "At $85,000 YES.", ""),
            ("for_comma_yes", "For $85,000, YES.", ""),
            ("on_comma_yes", "On $85,000, YES.", ""),
            ("at_comma_true", "At $85,000, TRUE.", ""),
            ("at_lower_yes", "At $85,000 yes.", ""),
            ("paren_true", "($85,000 true)", ""),
            ("below_no_comma_yes", "Below $85,000 resolves NO, $85,000 resolves YES.", ""),
            ("comma_counts", "Below $85,000 resolves NO, $85,000 counts.", ""),
            ("and_resolves_yes", "Below $85,000 resolves NO and $85,000 resolves YES.", ""),
            ("semi_at_yes", "Below $85,000 is NO; at $85,000, YES.", ""),
            ("or_at_yes", "Above $85,000, or at $85,000, YES.", ""),
        )
        for lbl_b21, cl_b21, q_suffix in strike_by_clauses:
            for dir_lbl, q_dir, ok_m in (
                ("GT", f"Will BTC close above $85,000{q_suffix}?", m_s21_ok_80),
                ("LT", f"Will BTC close below $85,000{q_suffix}?", m_s21_ok_90),
            ):
                m_sb21 = _dc_replace(
                    _mk_canon(mid="s21_bad", event_id="ev_s21", q=q_dir, desc=f"{desc_bin21} {cl_b21}", yt="ys21_bad", nt="ns21_bad", end_ts=nov30_end_ts),
                    event_title="BTC Close",
                )
                self.assertIsNone(dls.parse_strike_contract(m_sb21), f"STRIKE21_BY_{dir_lbl}_{lbl_b21}")
                opps_sb21, _ = dls.detect_family_f_price_strike_ladders([ok_m, m_sb21], bks_s21, now_ts=now_s)
                self.assertEqual([o for o in opps_sb21 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F21_BY_{dir_lbl}_{lbl_b21}")

        def _mk_wx21(
            mid: str,
            q: str,
            *,
            gl: str = "",
            ev_t: str = "",
            desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees in ET.",
            nr_gid: str = "nr_wx21",
            yt: str = "yw21_bad",
            nt: str = "nw21_bad",
            uma_status: str = "",
        ) -> dls.CanonicalBinaryMarket:
            m = _mk_canon(
                mid=mid,
                event_id="ev_wx21",
                q=q,
                group_title=gl,
                desc=desc,
                src="https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA",
                neg_risk=True,
                nr_gid=nr_gid,
                yt=yt,
                nt=nt,
                fee_bps=0.0,
                end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp(),
                uma_status=uma_status,
            )
            return _dc_replace(m, event_title=(ev_t or q))

        m_wx21_ok_lo = _mk_wx21("wx21_ok_lo", "Will KLGA highest temperature on May 20, 2026 be 45°F or lower?", nr_gid="nr_wx21_ok1", yt="yw21_ok1", nt="nw21_ok1")
        m_wx21_ok_hi = _mk_wx21("wx21_ok_hi", "Will KLGA highest temperature on May 20, 2026 be 85°F or higher?", nr_gid="nr_wx21_ok2", yt="yw21_ok2", nt="nw21_ok2")
        bks_wx21 = {
            "yw21_ok1": _mk_book("yw21_ok1", "wx21_ok_lo", [(0.60, 60.0)], now_ts=now_s),
            "nw21_ok1": _mk_book("nw21_ok1", "wx21_ok_lo", [(0.45, 60.0)], now_ts=now_s),
            "yw21_ok2": _mk_book("yw21_ok2", "wx21_ok_hi", [(0.60, 60.0)], now_ts=now_s),
            "nw21_ok2": _mk_book("nw21_ok2", "wx21_ok_hi", [(0.45, 60.0)], now_ts=now_s),
            "yw21_bad": _mk_book("yw21_bad", "wx21_bad", [(0.40, 60.0)], now_ts=now_s),
            "nw21_bad": _mk_book("nw21_bad", "wx21_bad", [(0.40, 60.0)], now_ts=now_s),
        }
        for w_lbl, w_deg, cl_w, ev_w in (
            ("at_50_comma_yes", "50", "At 50°F, YES.", ""),
            ("at_50_yes", "50", "At 50°F YES.", ""),
            ("at_75_lower_yes", "75", "At 75°F yes.", ""),
            ("ev_paren_75_true", "75", "", "KLGA Temp on May 20, 2026 (75°F true)"),
        ):
            for dir_lbl, q_w, ok_wm in (
                ("GT", f"Will KLGA highest temperature on May 20, 2026 be above {w_deg}°F?", m_wx21_ok_lo),
                ("LT", f"Will KLGA highest temperature on May 20, 2026 be below {w_deg}°F?", m_wx21_ok_hi),
            ):
                desc_w = f"Resolves per Weather Underground KLGA in ET. {cl_w}".strip()
                m_wb21 = _mk_wx21("wx21_bad", q_w, ev_t=(ev_w or q_w), desc=desc_w)
                self.assertIsNone(dls.parse_weather_measurable_contract(m_wb21), f"WX21_BY_{dir_lbl}_{w_lbl}")
                opps_wb21, _ = dls.detect_family_h_weather_measurable([ok_wm, m_wb21], bks_wx21)
                self.assertEqual([o for o in opps_wb21 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_H21_BY_{dir_lbl}_{w_lbl}")

        # ------------------------------------------------------------------
        # 2. DLS Strike Inverted Description Clauses (Iter 21)
        # ------------------------------------------------------------------
        inverted_cases = (
            ("gte_yes_at_or_below", "Will BTC close $85,000 or higher?", "Resolves YES if at or below $85,000.", m_s21_ok_80),
            ("gt_yes_at_or_below", "Will BTC close above $85,000?", "Resolves YES if at or below $85,000.", m_s21_ok_80),
            ("gte_yes_eq_below", "Will BTC close $85,000 or higher?", "Resolves YES if equal to or below $85,000.", m_s21_ok_80),
            ("gt_yes_eq_below", "Will BTC close above $85,000?", "Resolves YES if equal to or below $85,000.", m_s21_ok_80),
            ("lte_yes_eq_above", "Will BTC close $85,000 or lower?", "Resolves YES if equal to or above $85,000.", m_s21_ok_90),
            ("lt_yes_eq_above", "Will BTC close below $85,000?", "Resolves YES if equal to or above $85,000.", m_s21_ok_90),
            ("gt_no_above", "Will BTC close above $85,000?", "Resolves NO if above $85,000.", m_s21_ok_80),
            ("gte_no_above", "Will BTC close $85,000 or higher?", "Resolves NO if above $85,000.", m_s21_ok_80),
        )
        for inv_lbl, q_inv, cl_inv, ok_m in inverted_cases:
            m_inv = _dc_replace(
                _mk_canon(mid="s21_bad", event_id="ev_s21", q=q_inv, desc=f"{desc_bin21} {cl_inv}", yt="ys21_bad", nt="ns21_bad", end_ts=nov30_end_ts),
                event_title="BTC Close",
            )
            self.assertIsNone(dls.parse_strike_contract(m_inv), f"STRIKE21_INV_{inv_lbl}")
            opps_inv, _ = dls.detect_family_f_price_strike_ladders([ok_m, m_inv], bks_s21, now_ts=now_s)
            self.assertEqual([o for o in opps_inv if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F21_INV_{inv_lbl}")

        # ------------------------------------------------------------------
        # 3. DLS WX PRECIPITATION Hardening & Positive Control (Iter 21)
        # ------------------------------------------------------------------
        def _mk_precip21(mid: str, q: str, desc: str, *, nr_gid: str = "nr_p21", yt: str = "yp21_bad", nt: str = "np21_bad") -> dls.CanonicalBinaryMarket:
            return _dc_replace(
                _mk_canon(
                    mid=mid, event_id="ev_p21", q=q, desc=desc,
                    src="https://www.weather.gov/klga", neg_risk=True, nr_gid=nr_gid,
                    yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp(),
                ),
                event_title=q,
            )

        precip_bad_cases = (
            ("ge_strict_above_no", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?", "Resolves per NWS KLGA precipitation in ET. Resolves YES if strictly above 1.0 inches. At 1.0 inches resolves NO."),
            ("le_strict_below_no", "Will KLGA precipitation on May 20, 2026 be at most 1.0 inches?", "Resolves per NWS KLGA precipitation in ET. Resolves YES if strictly below 1.0 inches. At 1.0 inches resolves NO."),
            ("gt_at_yes", "Will KLGA precipitation on May 20, 2026 be above 1.0 inches?", "Resolves per NWS KLGA precipitation in ET. At 1.0 inches resolves YES."),
            ("unit_in_vs_mm", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?", "Resolves per NWS KLGA precipitation in mm in ET."),
        )
        m_p21_pos_a = _mk_precip21(
            "p21_pos_a", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?",
            "Resolves per NWS KLGA precipitation in ET.", nr_gid="nr_p21_a", yt="yp21_a", nt="np21_a",
        )
        m_p21_pos_b = _mk_precip21(
            "p21_pos_b", "Will KLGA precipitation on May 20, 2026 be at least 0.5 inches?",
            "Resolves per NWS KLGA precipitation in ET.", nr_gid="nr_p21_a", yt="yp21_b", nt="np21_b",
        )
        bks_p21 = {
            "yp21_a": _mk_book("yp21_a", "p21_pos_a", [(0.60, 60.0)], now_ts=now_s),
            "np21_a": _mk_book("np21_a", "p21_pos_a", [(0.45, 60.0)], now_ts=now_s),
            "yp21_b": _mk_book("yp21_b", "p21_pos_b", [(0.45, 60.0)], now_ts=now_s),
            "np21_b": _mk_book("np21_b", "p21_pos_b", [(0.60, 60.0)], now_ts=now_s),
            "yp21_bad": _mk_book("yp21_bad", "p21_bad", [(0.40, 60.0)], now_ts=now_s),
            "np21_bad": _mk_book("np21_bad", "p21_bad", [(0.40, 60.0)], now_ts=now_s),
        }
        for p_lbl, p_q, p_d in precip_bad_cases:
            m_pbad = _mk_precip21("p21_bad", p_q, p_d)
            self.assertIsNone(dls.parse_weather_measurable_contract(m_pbad), f"PRECIP21_REJ_{p_lbl}")
            opps_pb, _ = dls.detect_family_h_weather_measurable([m_p21_pos_b, m_pbad], bks_p21)
            self.assertEqual([o for o in opps_pb if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_H21_PRECIP_{p_lbl}")

        opps_p_pos, _ = dls.detect_family_h_weather_measurable([m_p21_pos_a, m_p21_pos_b], bks_p21)
        self.assertEqual(len([o for o in opps_p_pos if o.proof.opportunity_class == "CLASS_B" and o.proof.min_state_net_payoff_usd > 0]), 1, "PRECIP21_POS_CLASS_B")

        m_p21_may1 = _mk_precip21(
            "p21_may1", "Will KLGA precipitation on May 1, 2026 be above 1.0 inches?",
            "Resolves per NWS KLGA precipitation in ET.", nr_gid="nr_p21_m1", yt="yp21_a", nt="np21_a",
        )
        p_may1 = dls.parse_weather_measurable_contract(m_p21_may1)
        self.assertIsNotNone(p_may1, "POS21_MAY1_1_0_INCHES")
        self.assertEqual((p_may1.comparator, p_may1.unit, p_may1.low_val), ("GT", "IN", 1.0), "POS21_MAY1_1_0_INCHES")

        # ------------------------------------------------------------------
        # 4. V7_FRECHET (Iter 21): Dominus assets, non-macro %, cl_b mods, 2×/1/1/0/2/$1.50
        # ------------------------------------------------------------------
        ver_fr21 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr21 = "Official Reuters settlement criteria in ET."
        src_fr21 = "https://www.reuters.com"

        for bad_ev_asset in ("AVAX", "LINK", "Gold", "Silver", "Crude Oil", "QQQ", "NDX", "MSTR", "HOOD", "NG", "GAS"):
            m1_fa = _dc_replace(_mk_canon(mid=f"fr21_a_{bad_ev_asset}_ab", event_id="ev_fr21_a", q="Will BTC reach $110,000 AND Fed cut 25bps?", desc=desc_fr21, src=src_fr21, yt="yf21_ab", nt="nf21_ab", fee_bps=400.0, end_ts=now_s + 86400.0), event_title=f"{bad_ev_asset} Close", start_ts=now_s - 3600.0)
            m2_fa = _dc_replace(_mk_canon(mid=f"fr21_a_{bad_ev_asset}_m", event_id="ev_fr21_a", q="Will BTC reach $110,000?", desc=desc_fr21, src=src_fr21, yt="yf21_m", nt="nf21_m", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
            bk_fa = {
                "yf21_ab": _mk_book("yf21_ab", m1_fa.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "nf21_ab": _mk_book("nf21_ab", m1_fa.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "yf21_m": _mk_book("yf21_m", m2_fa.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "nf21_m": _mk_book("nf21_m", m2_fa.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1_fa, m2_fa], bk_fa, ver_fr21, now_ts=now_s), [], f"FRECHET21_ASSET_{bad_ev_asset}")

        fr21_exploits = (
            ("nonmacro_pct_2leg", "Will BTC exceed 50% AND Fed cut 25bps?", "Will BTC exceed 50%?", "BTC Close", desc_fr21),
            ("clb_high", "Will BTC reach $110,000 AND ETH high exceed $4,000?", "Will BTC reach $110,000?", "BTC Close", desc_fr21),
            ("clb_low", "Will BTC reach $110,000 AND ETH low below $3,500?", "Will BTC reach $110,000?", "BTC Close", desc_fr21),
            ("clb_advance", "Will BTC reach $110,000 AND Fed advance cut 25bps?", "Will BTC reach $110,000?", "BTC Close", desc_fr21),
            ("clb_partial", "Will BTC reach $110,000 AND Fed partial cut 25bps?", "Will BTC reach $110,000?", "BTC Close", desc_fr21),
            ("clb_capped", "Will BTC reach $110,000 AND Fed capped cut 25bps?", "Will BTC reach $110,000?", "BTC Close", desc_fr21),
            ("ev_2times", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC 2\u00d7", desc_fr21),
            ("q_2times", "Will BTC reach $110,000 2\u00d7 AND Fed cut 25bps?", "Will BTC reach $110,000 2\u00d7?", "BTC Close", desc_fr21),
            ("ev_1_1", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC 1/1", desc_fr21),
            ("q_1_1", "Will BTC reach $110,000 1/1 AND Fed cut 25bps?", "Will BTC reach $110,000 1/1?", "BTC Close", desc_fr21),
            ("ev_0_2", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC 0/2", desc_fr21),
            ("q_0_2", "Will BTC reach $110,000 0/2 AND Fed cut 25bps?", "Will BTC reach $110,000 0/2?", "BTC Close", desc_fr21),
            ("ev_1_50", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC $1.50", desc_fr21),
            ("q_1_50", "Will BTC reach $110,000 AND Fed cut $1.50?", "Will BTC reach $110,000?", "BTC Close", desc_fr21),
        )
        for fe_lbl, q_ab21, q_m21, ev_ab21, d_ab21 in fr21_exploits:
            m1_f21 = _dc_replace(_mk_canon(mid=f"fr21_{fe_lbl}_ab", event_id="ev_fr21", q=q_ab21, desc=d_ab21, src=src_fr21, yt=f"yf21_{fe_lbl}_ab", nt=f"nf21_{fe_lbl}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), event_title=ev_ab21, start_ts=now_s - 3600.0)
            m2_f21 = _dc_replace(_mk_canon(mid=f"fr21_{fe_lbl}_m", event_id="ev_fr21", q=q_m21, desc=desc_fr21, src=src_fr21, yt=f"yf21_{fe_lbl}_m", nt=f"nf21_{fe_lbl}_m", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
            bk_f21 = {
                f"yf21_{fe_lbl}_ab": _mk_book(f"yf21_{fe_lbl}_ab", m1_f21.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf21_{fe_lbl}_ab": _mk_book(f"nf21_{fe_lbl}_ab", m1_f21.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf21_{fe_lbl}_m": _mk_book(f"yf21_{fe_lbl}_m", m2_f21.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf21_{fe_lbl}_m": _mk_book(f"nf21_{fe_lbl}_m", m2_f21.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1_f21, m2_f21], bk_f21, ver_fr21, now_ts=now_s), [], f"FRECHET21_{fe_lbl}")

        # 3-leg triple non-macro % must also reject
        m3_ab = _dc_replace(_mk_canon(mid="fr21_t_ab", event_id="ev_fr21_t", q="Will BTC exceed 50% AND Fed cut 25bps?", desc=desc_fr21, src=src_fr21, yt="yft_ab", nt="nft_ab", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
        m3_a = _dc_replace(_mk_canon(mid="fr21_t_a", event_id="ev_fr21_t", q="Will BTC exceed 50%?", desc=desc_fr21, src=src_fr21, yt="yft_a", nt="nft_a", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
        m3_b = _dc_replace(_mk_canon(mid="fr21_t_b", event_id="ev_fr21_t", q="Will Fed cut 25bps?", desc=desc_fr21, src=src_fr21, yt="yft_b", nt="nft_b", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
        bk_t21 = {
            "yft_ab": _mk_book("yft_ab", "fr21_t_ab", [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nft_ab": _mk_book("nft_ab", "fr21_t_ab", [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yft_a": _mk_book("yft_a", "fr21_t_a", [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nft_a": _mk_book("nft_a", "fr21_t_a", [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yft_b": _mk_book("yft_b", "fr21_t_b", [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nft_b": _mk_book("nft_b", "fr21_t_b", [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        self.assertEqual(r3.extract_frechet_conjunction_candidates([m3_ab, m3_a, m3_b], bk_t21, ver_fr21, now_ts=now_s), [], "FRECHET21_TRIPLE_NONMACRO_PCT")

        # ------------------------------------------------------------------
        # 5. CM_B3_PYTH & B3 (Iter 21): 60s premature Hit expiry, wrong-strike desc, modal "may"
        # ------------------------------------------------------------------
        now_nov21 = _dt(2026, 11, 20, 12, 0, tzinfo=ny).timestamp()
        end_c_1600 = _dt(2026, 11, 30, 16, 0, 0, tzinfo=ny).timestamp()
        end_h_1559 = _dt(2026, 11, 30, 15, 59, 0, tzinfo=ny).timestamp()
        ev_py21_c = {
            "id": "ev_py21", "slug": "nvda-pyth-close-21", "title": "NVDA Pyth Close November",
            "startDate": "2026-11-01T00:00:00Z", "endDate": _dt(2026, 11, 30, 16, 0, 0, tzinfo=ny).astimezone(_tz.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "resolutionSource": "https://pyth.network",
            "markets": [{"id": "pc21_ok", "conditionId": "0xpc21_ok", "question": "Will NVDA close above $200 on Nov 30, 2026?", "groupItemTitle": ">$200", "description": "Resolves Yes if Pyth closing price is above $200 on Nov 30, 2026 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["ypc21_ok", "npc21_ok"], "feeType": "zero_fees"}],
        }
        ev_py21_h_early = {
            "id": "ev_py21", "slug": "nvda-pyth-hit-21", "title": "NVDA Pyth Hit November",
            "startDate": "2026-11-01T00:00:00Z", "endDate": _dt(2026, 11, 30, 15, 59, 0, tzinfo=ny).astimezone(_tz.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "resolutionSource": "https://pyth.network",
            "markets": [{"id": "ph21_e", "conditionId": "0xph21_e", "question": "Will NVDA hit $190 in November?", "groupItemTitle": "↑ $190", "description": "Resolves Yes if any Pyth regular trading hours 1m candle high reaches $190 in November in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yph21_e", "nph21_e"], "feeType": "zero_fees"}],
        }
        r_py21_c = ts.parse_pyth_close_event(ev_py21_c, "NVDA", "nvda-pyth-close-21")
        r_py21_h = ts.parse_pyth_hit_event(ev_py21_h_early, "NVDA", "MONTHLY", "nvda-pyth-hit-21")
        self.assertEqual(len(r_py21_c), 1, "PYTH21_PARSE_C")
        self.assertEqual(len(r_py21_h), 1, "PYTH21_PARSE_H")
        row_c21 = {
            "asset": r_py21_c[0].asset, "event_id": r_py21_c[0].event_id, "series_slug": r_py21_c[0].series_slug,
            "market_id": r_py21_c[0].market_id, "condition_id": r_py21_c[0].condition_id, "direction": "UP", "is_downward": False,
            "strike": r_py21_c[0].strike, "yes_token": r_py21_c[0].yes_token, "no_token": r_py21_c[0].no_token,
            "ask_yes": 0.45, "ask_no": 0.45, "start_ts": float(getattr(r_py21_c[0], "start_ts", now_nov21 - 3600.0)), "end_ts": end_c_1600,
            "fee_rate": 0.0, "fee_exponent": 1.0, "neg_risk": False, "neg_risk_market_id": "",
            "uma_resolution_status": "", "cancel_rule_tag": r_py21_c[0].cancel_rule_tag,
            "tz_tag": r_py21_c[0].tz_tag, "oracle_feed": r_py21_c[0].oracle_feed, "desc_rule_sig": r_py21_c[0].desc_rule_sig,
            "question": r_py21_c[0].question, "groupItemTitle": ">$200", "event_title": ev_py21_c["title"], "description": r_py21_c[0].description,
        }
        row_h21_early = {
            "asset": r_py21_h[0].asset, "event_id": r_py21_h[0].event_id, "series_slug": r_py21_h[0].series_slug,
            "market_id": r_py21_h[0].market_id, "condition_id": r_py21_h[0].condition_id, "direction": "UP", "is_downward": False,
            "strike": r_py21_h[0].strike, "yes_token": r_py21_h[0].yes_token, "no_token": r_py21_h[0].no_token,
            "ask_yes": 0.45, "ask_no": 0.45, "start_ts": float(getattr(r_py21_h[0], "start_ts", now_nov21 - 3600.0)), "end_ts": end_h_1559,
            "fee_rate": 0.0, "fee_exponent": 1.0, "neg_risk": False, "neg_risk_market_id": "",
            "uma_resolution_status": "", "cancel_rule_tag": r_py21_h[0].cancel_rule_tag,
            "tz_tag": r_py21_h[0].tz_tag, "oracle_feed": r_py21_h[0].oracle_feed, "desc_rule_sig": r_py21_h[0].desc_rule_sig,
            "question": r_py21_h[0].question, "groupItemTitle": "↑ $190", "event_title": ev_py21_h_early["title"], "description": r_py21_h[0].description,
        }
        self.assertEqual(ts.detect_pyth_close_vs_hit_boxes([row_c21], [row_h21_early], now_ts=now_nov21, max_box_cost_net=0.994, require_identity=True), [], "PYTH21_PREMATURE_60S_REJ")
        self.assertEqual(len(ts.detect_pyth_close_vs_hit_boxes([row_c21], [{**row_h21_early, "end_ts": end_c_1600}], now_ts=now_nov21, max_box_cost_net=0.994, require_identity=True)), 1, "CVH_REALISTIC_POS")

        # b3_rows_rule_compatible wrong-strike description ($0.40 on $0.50, $150 on $200)
        row_b3_doge_ok = {
            "asset": "DOGE", "event_id": "ev_d21", "series_slug": "doge-hit", "market_id": "d21_50", "condition_id": "0xd21_50",
            "direction": "UP", "strike": 0.50, "yes_token": "yd21_50", "no_token": "nd21_50", "ask_yes": 0.55, "ask_no": 0.55,
            "start_ts": now_nov21 - 3600.0, "end_ts": now_nov21 + 86400.0, "cancel_rule_tag": "50_50", "tz_tag": "ET", "oracle_feed": "BINANCE",
            "desc_rule_sig": "resolves yes if <obs> reaches <strike> in et", "question": "Will DOGE hit $0.50?", "groupItemTitle": "↑ $0.50",
            "event_title": "DOGE Hit", "description": "Resolves Yes if any 1m candle high reaches $0.40 in ET. If canceled, resolves 50-50.",
        }
        row_b3_doge_hi = {
            **row_b3_doge_ok, "market_id": "d21_60", "condition_id": "0xd21_60", "strike": 0.60, "yes_token": "yd21_60", "no_token": "nd21_60",
            "ask_yes": 0.25, "ask_no": 0.40, "question": "Will DOGE hit $0.60?", "groupItemTitle": "↑ $0.60",
            "description": "Resolves Yes if any 1m candle high reaches $0.60 in ET. If canceled, resolves 50-50.",
        }
        self.assertFalse(r3.b3_rows_rule_compatible(row_b3_doge_ok, row_b3_doge_hi, require_identity=True), "B3_21_DOGE_040_ON_050_REJ")
        self.assertEqual(bo.detect_barrier_monotonicity_boxes([row_b3_doge_ok, row_b3_doge_hi], fee_rate=0.0, max_box_cost_net=0.995, require_identity=True), [], "B3_21_MONO_DOGE_040_REJ")
        self.assertFalse(r3.b3_rows_rule_compatible({**row_c21, "description": "Resolves Yes if Pyth closing price is above $150 on Nov 30, 2026 in ET. If canceled, resolves 50-50."}, {**row_c21, "market_id": "pc21_hi", "strike": 210.0, "question": "Will NVDA close above $210 on Nov 30, 2026?", "groupItemTitle": ">$210", "description": "Resolves Yes if Pyth closing price is above $210 on Nov 30, 2026 in ET. If canceled, resolves 50-50."}, require_identity=True), "B3_21_NVDA_150_ON_200_REJ")

        # Modal "May NVDA hit..." / "NVDA may hit..."
        self.assertIsNone(bo.parse_barrier_direction("May NVDA hit $190 in November?"), "B3_21_MODAL_MAY_HEAD")
        self.assertIsNone(bo.parse_barrier_direction("NVDA may hit $190 in November?"), "B3_21_MODAL_MAY_MID")
        self.assertEqual(bo.parse_barrier_direction("Will NVDA hit $190 in May?"), "UP", "B3_21_MONTH_MAY_POS")

        # ------------------------------------------------------------------
        # 6. SYNTH_SPLIT_ROUTER (Iter 21): NaN / inf / -inf / <=0 / >1 live_walk_cap
        # ------------------------------------------------------------------
        fake_hv = _SimpleNS(
            dry_run=True,
            executor=_SimpleNS(execute_v8_binary_synth_acquisition=lambda *a, **kw: None, execute_snipe_order=lambda *a, **kw: None),
        )
        s1_dummy = {"m_a": "ma", "m_b": "mb", "candidate_box": {"enable_synth_split_router_dry_run": True, "leg_a_condition_id": "0xca", "leg_b_condition_id": "0xcb"}}
        s2_dummy = {"need_books": True, "need_sep_opp": True, "opp_a": "oa", "opp_b": "ob"}
        for bad_cap in (float("nan"), float("inf"), float("-inf"), 0.0, -0.5, 1.01):
            self.assertIsNone(
                rp.evaluate_d1_box_synth_split_upgrade(
                    fake_hv,
                    s1=s1_dummy,
                    s2=s2_dummy,
                    bk_a={},
                    bk_b={},
                    bk_oa={},
                    bk_ob={},
                    live_walk_cap=bad_cap,
                    direct_filled=False,
                ),
                f"SYNTH21_BAD_CAP_{bad_cap}",
            )

        # ------------------------------------------------------------------
        # 7. Positive Controls (Iter 21)
        # ------------------------------------------------------------------
        for fp_lbl, fp_q_ab, fp_q_m in (
            ("FRECHET_POS", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?"),
            ("FRECHET_TEAM_ADVANCE", "Will BTC reach $110,000 AND Team B advance?", "Will BTC reach $110,000?"),
            ("trump_pos", "Will Trump's approval exceed 50% AND Fed cut 25bps?", "Will Trump's approval exceed 50%?"),
            ("chainlink_pos", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?"),
        ):
            d_pos = "Official Chainlink BTC feed in ET." if fp_lbl == "chainlink_pos" else desc_fr21
            ev_pos = "Trump Approval" if fp_lbl == "trump_pos" else "BTC Close"
            mp1 = _dc_replace(_mk_canon(mid=f"fr21p_{fp_lbl}_ab", event_id="ev_fr21p", q=fp_q_ab, desc=d_pos, src=src_fr21, yt=f"yf21p_{fp_lbl}_ab", nt=f"nf21p_{fp_lbl}_ab", fee_bps=400.0, end_ts=now_s + 86400.0), event_title=ev_pos, start_ts=now_s - 3600.0)
            mp2 = _dc_replace(_mk_canon(mid=f"fr21p_{fp_lbl}_m", event_id="ev_fr21p", q=fp_q_m, desc=d_pos, src=src_fr21, yt=f"yf21p_{fp_lbl}_m", nt=f"nf21p_{fp_lbl}_m", fee_bps=400.0, end_ts=now_s + 86400.0), event_title=ev_pos, start_ts=now_s - 3600.0)
            bkp = {
                f"yf21p_{fp_lbl}_ab": _mk_book(f"yf21p_{fp_lbl}_ab", mp1.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf21p_{fp_lbl}_ab": _mk_book(f"nf21p_{fp_lbl}_ab", mp1.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"yf21p_{fp_lbl}_m": _mk_book(f"yf21p_{fp_lbl}_m", mp2.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                f"nf21p_{fp_lbl}_m": _mk_book(f"nf21p_{fp_lbl}_m", mp2.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(len(r3.extract_frechet_conjunction_candidates([mp1, mp2], bkp, ver_fr21, now_ts=now_s)), 1, fp_lbl)

        self.assertTrue(
            v7m._v7_4field_assets_consistent(
                _dc_replace(
                    _mk_canon(mid="fr21_cl_feed", event_id="ev_fr21p", q="Will BTC reach $110,000 AND Fed cut 25bps?", desc="Official Chainlink BTC/USD feed in ET. https://data.chain.link", src=src_fr21, yt="y_cl", nt="n_cl", fee_bps=400.0, end_ts=now_s + 86400.0),
                    event_title="BTC near close",
                )
            ),
            "POS21_CHAINLINK_BTC_USD_FEED_NO_LINK_COLLISION",
        )

        p_cpi21 = dls.parse_strike_contract(
            _dc_replace(
                _mk_canon(mid="s21_cpi", event_id="ev_cpi21", q="Will US CPI inflation be 3.0% or higher on Nov 30, 2026?", desc="Resolves per BLS official CPI inflation report at 8:30 AM ET.", src="https://www.bls.gov", yt="ycpi21", nt="ncpi21", end_ts=nov30_end_ts),
                event_title="US CPI November 2026",
            )
        )
        self.assertIsNotNone(p_cpi21, "POS21_CPI_GTE_30")
        self.assertEqual((p_cpi21.metric_kind, p_cpi21.comparator, p_cpi21.strike_low), ("MACRO_RATE", "GTE", 3.0), "POS21_CPI_GTE_30")

        ev_b21_doge = {
            "id": "ev_b21_doge", "slug": "doge-hit-nov21", "title": "DOGE Hit November",
            "startDate": "2026-11-01T00:00:00Z", "endDate": "2026-11-30T23:59:59Z", "resolutionSource": "https://www.binance.com",
            "markets": [
                {"id": "b21_ok1", "question": "Will DOGE hit $0.50 in November?", "groupItemTitle": "↑ $0.50", "description": "Resolves Yes if any 1m candle high reaches $0.50 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yb21_1", "nb21_1"]},
                {"id": "b21_ok2", "question": "Will DOGE hit $0.60 in November?", "groupItemTitle": "↑ $0.60", "description": "Resolves Yes if any 1m candle high reaches $0.60 in ET. If canceled, resolves 50-50.", "clobTokenIds": ["yb21_2", "nb21_2"]},
            ],
        }
        rows_b21_pos = [
            {
                "direction": r.direction, "strike": r.strike, "market_id": r.market_id, "event_id": r.event_id,
                "asset": r.asset, "series_slug": r.series_slug, "yes_token": r.yes_token, "no_token": r.no_token,
                "ask_yes": 0.55 if r.strike == 0.50 else 0.25, "ask_no": 0.55 if r.strike == 0.50 else 0.40,
                "start_ts": r.start_ts, "end_ts": r.end_ts, "cancel_rule_tag": r.cancel_rule_tag,
                "tz_tag": r.tz_tag, "oracle_feed": r.oracle_feed, "desc_rule_sig": r.desc_rule_sig,
                "question": r.question, "groupItemTitle": f"↑ ${r.strike:g}", "event_title": "DOGE Hit November",
                "description": str(getattr(r, "description", "") or f"Resolves Yes if any 1m candle high reaches ${r.strike:g} in ET. If canceled, resolves 50-50."),
            }
            for r in bo.parse_hit_event(ev_b21_doge, "DOGE", "MONTHLY", "doge-hit-nov21")
        ]
        self.assertEqual(len(bo.detect_barrier_monotonicity_boxes(rows_b21_pos, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)), 1, "B3_19_DOGE_050_POS")

        desc_mb21 = "Resolves by Binance BTCUSDT 1m candle close at 12:00 PM ET."
        d5_21 = _dyn_date(now_s, 5)
        m_mb21_rng = _mk_canon(mid="mb21_rng", q=f"Will BTC be between $84,000 and $86,000 on {d5_21}?", group_title="$84,000-$86,000", desc=desc_mb21, neg_risk=True, nr_gid="nr_mb21_1", yt="ymb21_r", nt="nmb21_r", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_mb21_gt80 = _mk_canon(mid="mb21_gt80", q=f"Will BTC be above $80,000 on {d5_21}?", desc=desc_mb21, neg_risk=True, nr_gid="nr_mb21_2", yt="ymb21_gt", nt="nmb21_gt", fee_bps=0.0, end_ts=now_s + 86400.0)
        m_mb21_lt80 = _mk_canon(mid="mb21_lt80", q=f"Will BTC be below $80,000 on {d5_21}?", desc=desc_mb21, neg_risk=True, nr_gid="nr_mb21_2", yt="ymb21_lt", nt="nmb21_lt", fee_bps=0.0, end_ts=now_s + 86400.0)
        bks_mb21 = {
            "ymb21_r": _mk_book("ymb21_r", "mb21_rng", [(0.86, 100.0)], [(0.80, 100.0)], now_ts=now_s),
            "nmb21_r": _mk_book("nmb21_r", "mb21_rng", [(0.15, 100.0)], [(0.13, 100.0)], now_ts=now_s),
            "ymb21_gt": _mk_book("ymb21_gt", "mb21_gt80", [(0.30, 100.0)], [(0.28, 100.0)], now_ts=now_s),
            "nmb21_gt": _mk_book("nmb21_gt", "mb21_gt80", [(0.71, 100.0)], [(0.69, 100.0)], now_ts=now_s),
            "ymb21_lt": _mk_book("ymb21_lt", "mb21_lt80", [(0.50, 100.0)], [(0.48, 100.0)], now_ts=now_s),
            "nmb21_lt": _mk_book("nmb21_lt", "mb21_lt80", [(0.52, 100.0)], [(0.50, 100.0)], now_ts=now_s),
        }
        ver_mb21 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))
        mbkt21_pos = v7m.detect_m_bucket_interval_partition_arbs([m_mb21_rng, m_mb21_gt80, m_mb21_lt80], bks_mb21, verifier=ver_mb21, now_ts=now_s)
        self.assertEqual(len([r for r in mbkt21_pos if r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)]), 2, "MBKT_POS")

        p_ex_no21 = dls.parse_strike_contract(_mk_canon(mid="s21_exno", event_id="ev_s21p", q="Will BTC close above $85,000?", desc=desc_bin21 + " ($85,000 exact resolves NO.)", yt="ys21_p1", nt="ns21_p1", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_ex_no21, "POS21_EXACT_RESOLVES_NO")
        self.assertEqual(p_ex_no21.comparator, "GT")

        p_bel_no21 = dls.parse_strike_contract(_mk_canon(mid="s21_belno", event_id="ev_s21p", q="Will BTC close above $85,000?", desc=desc_bin21 + " Below $85,000 (including $85,000) resolves NO.", yt="ys21_p2", nt="ns21_p2", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_bel_no21, "POS21_BELOW_INCL_RESOLVES_NO")
        self.assertEqual(p_bel_no21.comparator, "GT")

        pw21_rng = dls.parse_weather_measurable_contract(_mk_wx21("wx21_rng", "Will KLGA highest temperature on May 20, 2026 be 72-73°F?", gl="72-73°F", desc="Resolves per Weather Underground KLGA in ET. 72-73°F resolves YES."))
        self.assertIsNotNone(pw21_rng, "POS21_WX_RANGE_72_73")
        self.assertEqual((pw21_rng.comparator, pw21_rng.low_val, pw21_rng.high_val), ("RANGE", 72.0, 73.0))

        pw21_ny = dls.parse_weather_measurable_contract(_mk_wx21("wx21_ny", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in New York in whole degrees in ET."))
        self.assertIsNotNone(pw21_ny, "POS21_KLGA_NEW_YORK")
        self.assertEqual(pw21_ny.station_or_agency, "KLGA")

        may_1_st = _dt(2026, 5, 1, 0, 0, tzinfo=ny).timestamp()
        may_31_end = _dt(2026, 5, 31, 23, 59, 59, tzinfo=ny).timestamp()
        now_may = _dt(2026, 5, 2, 12, 0, tzinfo=ny).timestamp()
        ver_may = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_may))
        m_g21_a = _dc_replace(_mk_canon(mid="g21_a", event_id="ev_g21", q="Will US regular gas hit $3.60 in May 2026?", desc="AAA national regular gasoline average per gallon via https://gasprices.aaa.com/ in ET.", src="https://gasprices.aaa.com/", yt="yg21_a", nt="ng21_a", fee_bps=400.0, start_ts=may_1_st, end_ts=may_31_end), event_title="US regular gas May 2026")
        m_g21_b = _dc_replace(m_g21_a, market_id="g21_b", question="Will US regular gas hit $3.40 in May 2026?", yes_token_id="yg21_b", no_token_id="ng21_b")
        bks_g21 = {t: _mk_book(t, "g21", [(0.45, 50.0)], fee_rate_bps=400.0, now_ts=now_may) for t in ("yg21_a", "ng21_a", "yg21_b", "ng21_b")}
        scrape_calls_g21 = []
        with patch.object(macro, "fetch_aaa_national_gas_sync", side_effect=lambda *a, **kw: scrape_calls_g21.append(1)):
            self.assertEqual(len(macro.detect_gas_cross_horizon_and_ladder_r0([m_g21_a, m_g21_b], bks_g21, verifier=ver_may, now_ts=now_may)), 1, "GAS21_POS")
        self.assertEqual(scrape_calls_g21, [], "GAS_SCRAPE_CALLS")

    def test_42_iter22_dls_inverted_comma_incl_precip_frechet_synth(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt
        from types import SimpleNamespace as _SimpleNS

        ny = macro.NY_TZ
        now_s = time.time()
        nov30_end_ts = _dt(2026, 11, 30, 23, 59, 59, tzinfo=ny).timestamp()
        desc_bin22 = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."

        m_s22_ok_80 = _mk_canon(mid="s22_ok_80", event_id="ev_s22", q="Will BTC close above $80,000?", desc=desc_bin22, yt="ys22_80", nt="ns22_80", end_ts=nov30_end_ts)
        m_s22_ok_90 = _mk_canon(mid="s22_ok_90", event_id="ev_s22", q="Will BTC close below $90,000?", desc=desc_bin22, yt="ys22_90", nt="ns22_90", end_ts=nov30_end_ts)
        m_mb22_rng_lo = _mk_canon(mid="mb22_rlo", event_id="ev_mb22", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=desc_bin22, neg_risk=True, nr_gid="nr_mb22_a", yt="ymb22_rlo", nt="nmb22_rlo", fee_bps=0.0, end_ts=nov30_end_ts)
        m_mb22_rng_hi = _mk_canon(mid="mb22_rhi", event_id="ev_mb22", q="Will BTC be between $85,000 and $90,000 on Nov 30?", group_title="$85,000-$90,000", desc=desc_bin22, neg_risk=True, nr_gid="nr_mb22_a", yt="ymb22_rhi", nt="nmb22_rhi", fee_bps=0.0, end_ts=nov30_end_ts)

        bks_s22 = {
            "ys22_80": _mk_book("ys22_80", "s22_ok_80", [(0.45, 60.0)], now_ts=now_s),
            "ns22_80": _mk_book("ns22_80", "s22_ok_80", [(0.56, 60.0)], now_ts=now_s),
            "ys22_90": _mk_book("ys22_90", "s22_ok_90", [(0.45, 60.0)], now_ts=now_s),
            "ns22_90": _mk_book("ns22_90", "s22_ok_90", [(0.56, 60.0)], now_ts=now_s),
            "ys22_bad": _mk_book("ys22_bad", "s22_bad", [(0.15, 60.0)], now_ts=now_s),
            "ns22_bad": _mk_book("ns22_bad", "s22_bad", [(0.15, 60.0)], now_ts=now_s),
            "ymb22_rlo": _mk_book("ymb22_rlo", "mb22_rlo", [(0.80, 100.0)], [(0.75, 100.0)], now_ts=now_s),
            "nmb22_rlo": _mk_book("nmb22_rlo", "mb22_rlo", [(0.70, 100.0)], [(0.65, 100.0)], now_ts=now_s),
            "ymb22_rhi": _mk_book("ymb22_rhi", "mb22_rhi", [(0.80, 100.0)], [(0.75, 100.0)], now_ts=now_s),
            "nmb22_rhi": _mk_book("nmb22_rhi", "mb22_rhi", [(0.70, 100.0)], [(0.65, 100.0)], now_ts=now_s),
        }
        ver_mb22 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))

        # Positive sanity check: clean GT market triggers MBKT opp in this fixture
        m_mb22_gt85_pos = _mk_canon(mid="s22_bad", event_id="ev_mb22", q="Will BTC close above $85,000 on Nov 30?", desc=desc_bin22, neg_risk=True, nr_gid="nr_mb22_b", yt="ys22_bad", nt="ns22_bad", fee_bps=0.0, end_ts=nov30_end_ts)
        pos_mb22 = v7m.detect_m_bucket_interval_partition_arbs([m_mb22_gt85_pos, m_mb22_rng_lo], bks_s22, verifier=ver_mb22, now_ts=now_s)
        self.assertGreaterEqual(len([r for r in pos_mb22 if r.proof.opportunity_class in (uav.OpportunityClass.CLASS_A, uav.OpportunityClass.CLASS_B)]), 1, "MBKT22_POS_CONTROL")

        # (a) DLS Strike comma / while / whereas / YES-NO subclause boundary-YES
        subclause_yes_cases = (
            ("gt_comma_ge_yes", "Will BTC close above $85,000 on Nov 30?", "Below $85,000 resolves NO, $85,000 or higher resolves YES.", m_s22_ok_80, [m_mb22_rng_lo]),
            ("lt_comma_le_yes", "Will BTC close below $85,000 on Nov 30?", "Above $85,000 resolves NO, $85,000 or lower resolves YES.", m_s22_ok_90, [m_mb22_rng_hi]),
            ("gt_while_ge_yes", "Will BTC close above $85,000 on Nov 30?", "Below $85,000 resolves NO while $85,000 or higher resolves YES.", m_s22_ok_80, [m_mb22_rng_lo]),
            ("gt_whereas_ge_yes", "Will BTC close above $85,000 on Nov 30?", "Below $85,000 resolves NO, whereas $85,000 or higher resolves YES.", m_s22_ok_80, [m_mb22_rng_lo]),
            ("gt_yes_for_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO below $85,000, YES for $85,000 or higher.", m_s22_ok_80, [m_mb22_rng_lo]),
        )
        for lbl22, q22, cl22, ok_f22, mb_peers in subclause_yes_cases:
            m_bad22 = _dc_replace(
                _mk_canon(mid="s22_bad", event_id="ev_s22", q=q22, desc=f"{desc_bin22} {cl22}", neg_risk=True, nr_gid="nr_mb22_b", yt="ys22_bad", nt="ns22_bad", fee_bps=0.0, end_ts=nov30_end_ts),
                event_title="BTC Close",
            )
            self.assertIsNone(dls.parse_strike_contract(m_bad22), f"STRIKE22_SUBCL_{lbl22}")
            opps_f22, _ = dls.detect_family_f_price_strike_ladders([ok_f22, m_bad22], bks_s22, now_ts=now_s)
            self.assertEqual([o for o in opps_f22 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F22_SUBCL_{lbl22}")
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([m_bad22, *mb_peers], bks_s22, verifier=ver_mb22, now_ts=now_s), [], f"MBKT22_SUBCL_{lbl22}")

        # (b) DLS Strike inverted NO on GT / LT
        inv_no_cases = (
            ("ge_res_no", "Will BTC close above $85,000 on Nov 30?", "$85,000 or higher resolves NO.", m_s22_ok_80, [m_mb22_rng_lo]),
            ("plus_res_no", "Will BTC close above $85,000 on Nov 30?", "$85,000+ resolves NO.", m_s22_ok_80, [m_mb22_rng_lo]),
            ("ge_arrow_no", "Will BTC close above $85,000 on Nov 30?", "$85,000 or higher -> NO.", m_s22_ok_80, [m_mb22_rng_lo]),
            ("ge_colon_no", "Will BTC close above $85,000 on Nov 30?", "$85,000 or higher: NO.", m_s22_ok_80, [m_mb22_rng_lo]),
            ("ge_eq_0", "Will BTC close above $85,000 on Nov 30?", "$85,000 or higher = $0.", m_s22_ok_80, [m_mb22_rng_lo]),
            ("res_no_for_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO for $85,000 or higher.", m_s22_ok_80, [m_mb22_rng_lo]),
            ("res_no_at_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO at $85,000 or higher.", m_s22_ok_80, [m_mb22_rng_lo]),
            ("res_no_for_plus", "Will BTC close above $85,000 on Nov 30?", "Resolves NO for $85,000+.", m_s22_ok_80, [m_mb22_rng_lo]),
            ("le_res_no", "Will BTC close below $85,000 on Nov 30?", "$85,000 or lower resolves NO.", m_s22_ok_90, [m_mb22_rng_hi]),
            ("res_no_for_le", "Will BTC close below $85,000 on Nov 30?", "Resolves NO for $85,000 or lower.", m_s22_ok_90, [m_mb22_rng_hi]),
        )
        for lbl_inv, q_inv, cl_inv, ok_inv, mb_inv in inv_no_cases:
            m_inv22 = _dc_replace(
                _mk_canon(mid="s22_bad", event_id="ev_s22", q=q_inv, desc=f"{desc_bin22} {cl_inv}", neg_risk=True, nr_gid="nr_mb22_b", yt="ys22_bad", nt="ns22_bad", fee_bps=0.0, end_ts=nov30_end_ts),
                event_title="BTC Close",
            )
            self.assertIsNone(dls.parse_strike_contract(m_inv22), f"STRIKE22_INV_{lbl_inv}")
            opps_inv22, _ = dls.detect_family_f_price_strike_ladders([ok_inv, m_inv22], bks_s22, now_ts=now_s)
            self.assertEqual([o for o in opps_inv22 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F22_INV_{lbl_inv}")
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([m_inv22, *mb_inv], bks_s22, verifier=ver_mb22, now_ts=now_s), [], f"MBKT22_INV_{lbl_inv}")

        # (c) DLS Strike (inclusive) / , inclusive / , or equal / ev_t inclusive
        incl_strike_cases = (
            ("q_paren_incl_gt", "Will BTC close above $85,000 (inclusive)?", "BTC Close", desc_bin22, m_s22_ok_80),
            ("q_comma_incl_gt", "Will BTC close above $85,000, inclusive?", "BTC Close", desc_bin22, m_s22_ok_80),
            ("q_comma_or_eq_gt", "Will BTC close above $85,000, or equal?", "BTC Close", desc_bin22, m_s22_ok_80),
            ("q_paren_incl_lt", "Will BTC close below $85,000 (inclusive)?", "BTC Close", desc_bin22, m_s22_ok_90),
            ("desc_paren_incl_gt", "Will BTC close above $85,000?", "BTC Close", desc_bin22 + " Above $85,000 (inclusive).", m_s22_ok_80),
            ("ev_paren_incl_gt", "Will BTC close above $85,000?", "BTC Close above $85,000 (inclusive)", desc_bin22, m_s22_ok_80),
        )
        for lbl_inc, q_inc, ev_inc, d_inc, ok_inc in incl_strike_cases:
            m_inc22 = _dc_replace(
                _mk_canon(mid="s22_bad", event_id="ev_s22", q=q_inc, desc=d_inc, yt="ys22_bad", nt="ns22_bad", end_ts=nov30_end_ts),
                event_title=ev_inc,
            )
            self.assertIsNone(dls.parse_strike_contract(m_inc22), f"STRIKE22_INCL_{lbl_inc}")
            opps_inc22, _ = dls.detect_family_f_price_strike_ladders([ok_inc, m_inc22], bks_s22, now_ts=now_s)
            self.assertEqual([o for o in opps_inc22 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F22_INCL_{lbl_inc}")

        # (d) DLS WX inverted NO / comma-YES / inclusive
        def _mk_wx22(mid: str, q: str, *, desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees in ET.", src: str = "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", neg_risk: bool = True, nr_gid: str = "nr_wx22", yt: str = "yw22_bad", nt: str = "nw22_bad") -> dls.CanonicalBinaryMarket:
            return _dc_replace(
                _mk_canon(mid=mid, event_id="ev_wx22", q=q, desc=desc, src=src, neg_risk=neg_risk, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp()),
                event_title=q,
            )

        m_wx22_lo = _mk_wx22("wx22_lo", "Will KLGA highest temperature on May 20, 2026 be 45°F or lower?", nr_gid="nr_wx22_ok1", yt="yw22_ok1", nt="nw22_ok1")
        m_wx22_hi = _mk_wx22("wx22_hi", "Will KLGA highest temperature on May 20, 2026 be 85°F or higher?", nr_gid="nr_wx22_ok2", yt="yw22_ok2", nt="nw22_ok2")
        m_p22_lo = _mk_wx22("p22_lo", "Will KLGA precipitation on May 20, 2026 be at least 0.5 inches?", desc="Resolves per NWS KLGA precipitation in ET.", src="https://www.weather.gov/klga", nr_gid="nr_p22_ok", yt="yp22_ok", nt="np22_ok")
        bks_wx22 = {
            "yw22_ok1": _mk_book("yw22_ok1", "wx22_lo", [(0.60, 60.0)], now_ts=now_s), "nw22_ok1": _mk_book("nw22_ok1", "wx22_lo", [(0.45, 60.0)], now_ts=now_s),
            "yw22_ok2": _mk_book("yw22_ok2", "wx22_hi", [(0.60, 60.0)], now_ts=now_s), "nw22_ok2": _mk_book("nw22_ok2", "wx22_hi", [(0.45, 60.0)], now_ts=now_s),
            "yp22_ok": _mk_book("yp22_ok", "p22_lo", [(0.45, 60.0)], now_ts=now_s), "np22_ok": _mk_book("np22_ok", "p22_lo", [(0.60, 60.0)], now_ts=now_s),
            "yw22_bad": _mk_book("yw22_bad", "wx22_bad", [(0.35, 60.0)], now_ts=now_s), "nw22_bad": _mk_book("nw22_bad", "wx22_bad", [(0.35, 60.0)], now_ts=now_s),
        }
        wx22_bad_cases = (
            ("comma_ge_yes", "Will KLGA highest temperature on May 20, 2026 be above 75°F?", "Resolves per Weather Underground KLGA in ET. Below 75°F resolves NO, 75°F or higher resolves YES.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx22_lo),
            ("50f_plus_no", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "Resolves per Weather Underground KLGA in ET. 50°F+ resolves NO.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx22_lo),
            ("75f_ge_no", "Will KLGA highest temperature on May 20, 2026 be above 75°F?", "Resolves per Weather Underground KLGA in ET. 75°F or higher resolves NO.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx22_lo),
            ("50f_le_no", "Will KLGA highest temperature on May 20, 2026 be below 50°F?", "Resolves per Weather Underground KLGA in ET. 50°F or lower resolves NO.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx22_hi),
            ("res_no_for_50f_ge", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "Resolves per Weather Underground KLGA in ET. Resolves NO for 50°F or higher.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx22_lo),
            ("above_75f_incl", "Will KLGA highest temperature on May 20, 2026 be above 75°F (inclusive)?", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx22_lo),
            ("precip_above_incl", "Will KLGA precipitation on May 20, 2026 be above 1.0 inches (inclusive)?", "Resolves per NWS KLGA precipitation in ET.", "https://www.weather.gov/klga", m_p22_lo),
        )
        for lbl_wx, q_wx, d_wx, s_wx, ok_wx in wx22_bad_cases:
            m_wx_bad = _mk_wx22("wx22_bad", q_wx, desc=d_wx, src=s_wx)
            self.assertIsNone(dls.parse_weather_measurable_contract(m_wx_bad), f"WX22_REJ_{lbl_wx}")
            opps_wx22, _ = dls.detect_family_h_weather_measurable([ok_wx, m_wx_bad], bks_wx22)
            self.assertEqual([o for o in opps_wx22 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_H22_{lbl_wx}")

        # (e) DLS WX PRECIP subtype isolation + positive controls
        def _mk_sub22(mid: str, metric_word: str, thresh: str, *, nr: bool, gid: str, yt: str, nt: str) -> dls.CanonicalBinaryMarket:
            return _mk_wx22(
                mid,
                f"Will KLGA {metric_word} on May 20, 2026 be at least {thresh} inches?",
                desc=f"Resolves per NWS KLGA {metric_word} in ET.",
                src="https://www.weather.gov/klga",
                neg_risk=nr,
                nr_gid=gid,
                yt=yt,
                nt=nt,
            )

        bks_sub22 = {
            "ys1": _mk_book("ys1", "sub_a", [(0.60, 60.0)], now_ts=now_s), "ns1": _mk_book("ns1", "sub_a", [(0.45, 60.0)], now_ts=now_s),
            "ys2": _mk_book("ys2", "sub_b", [(0.45, 60.0)], now_ts=now_s), "ns2": _mk_book("ns2", "sub_b", [(0.60, 60.0)], now_ts=now_s),
        }
        for mode_lbl, nr_flag, gid_val in (("NR_SHARED", True, "nr_sub22"), ("50_50", False, "")):
            for mk_a, mk_b in (("rainfall", "snowfall"), ("snowfall", "precipitation"), ("rainfall", "precipitation")):
                ma_sub = _mk_sub22("sub_a", mk_a, "1.0", nr=nr_flag, gid=gid_val, yt="ys1", nt="ns1")
                mb_sub = _mk_sub22("sub_b", mk_b, "0.5", nr=nr_flag, gid=gid_val, yt="ys2", nt="ns2")
                opps_sub, _ = dls.detect_family_h_weather_measurable([ma_sub, mb_sub], bks_sub22)
                self.assertEqual([o for o in opps_sub if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"PRECIP22_MIX_{mode_lbl}_{mk_a}_{mk_b}")

        # Positive controls
        p_pos_ex = dls.parse_strike_contract(_mk_canon(mid="s22_pos_ex", event_id="ev_s22p", q="Will BTC close above $85,000?", desc=desc_bin22 + " ($85,000 exact resolves NO)", yt="ys22p1", nt="ns22p1", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_pos_ex, "POS22_EXACT_NO")
        self.assertEqual(p_pos_ex.comparator, "GT", "POS22_EXACT_NO")
        p_pos_bel = dls.parse_strike_contract(_mk_canon(mid="s22_pos_bel", event_id="ev_s22p", q="Will BTC close above $85,000?", desc=desc_bin22 + " Below $85,000 (including $85,000) resolves NO.", yt="ys22p2", nt="ns22p2", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_pos_bel, "POS22_BELOW_INCL_NO")
        self.assertEqual(p_pos_bel.comparator, "GT", "POS22_BELOW_INCL_NO")
        p_t30_rng = dls.parse_strike_contract(_mk_canon(mid="s22_t30", event_id="ev_s22p", q="Will BTC be between $80k and $85k?", desc=desc_bin22 + " Inclusive of 80k, less than 85k (inclusive).", yt="ys22p3", nt="ns22p3", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_t30_rng, "POS22_T30_2839_RANGE")
        self.assertEqual((p_t30_rng.comparator, p_t30_rng.strike_low, p_t30_rng.strike_high, p_t30_rng.lower_inclusive, p_t30_rng.upper_inclusive), ("RANGE", 80000.0, 85000.0, True, False), "POS22_T30_2839_RANGE")

        ma_prec = _mk_sub22("sub_a", "precipitation", "1.0", nr=True, gid="nr_p22_pos", yt="ys1", nt="ns1")
        mb_prec = _mk_sub22("sub_b", "precipitation", "0.5", nr=True, gid="nr_p22_pos", yt="ys2", nt="ns2")
        opps_prec, _ = dls.detect_family_h_weather_measurable([ma_prec, mb_prec], bks_sub22)
        self.assertEqual(len([o for o in opps_prec if o.proof.opportunity_class == "CLASS_B" and o.proof.min_state_net_payoff_usd > 0]), 1, "PRECIP21_POS_CLASS_B")

        ma_rain = _mk_sub22("sub_a", "rainfall", "1.0", nr=True, gid="nr_r22_pos", yt="ys1", nt="ns1")
        mb_rain = _mk_sub22("sub_b", "rainfall", "0.5", nr=True, gid="nr_r22_pos", yt="ys2", nt="ns2")
        opps_rain, _ = dls.detect_family_h_weather_measurable([ma_rain, mb_rain], bks_sub22)
        self.assertEqual(len([o for o in opps_rain if o.proof.opportunity_class == "CLASS_B" and o.proof.min_state_net_payoff_usd > 0]), 1, "RAINFALL22_POS_CLASS_B")

        # (f) V7_FRECHET: prefix/postfix x2/×2, 7 fractional $ cl_b, modifiers/NVDA advance/bps + Chainlink BTC/USD URL positive
        ver_fr22 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr22 = "Official Reuters settlement criteria in ET."
        src_fr22 = "https://www.reuters.com"
        fr22_neg_cases = (
            ("q_x2", "Will BTC reach $110,000 x2 AND Fed cut 25bps?", "Will BTC reach $110,000 x2?", "BTC Close"),
            ("clb_x2", "Will BTC reach $110,000 AND Fed cut x2 25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("clb_times2_unicode", "Will BTC reach $110,000 AND Fed cut \u00d72 25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("frac_fed_2_50", "Will BTC reach $110,000 AND Fed cut $2.50?", "Will BTC reach $110,000?", "BTC Close"),
            ("frac_sol_1_50", "Will BTC reach $110,000 AND SOL reach $1.50?", "Will BTC reach $110,000?", "BTC Close"),
            ("frac_xrp_1_50", "Will BTC reach $110,000 AND XRP reach $1.50?", "Will BTC reach $110,000?", "BTC Close"),
            ("frac_aapl_1_50", "Will BTC reach $110,000 AND AAPL reach $1.50?", "Will BTC reach $110,000?", "BTC Close"),
            ("frac_nvda_2_50", "Will BTC reach $110,000 AND NVDA reach $2.50?", "Will BTC reach $110,000?", "BTC Close"),
            ("frac_btc_100_50", "Will BTC reach $110,000 AND BTC reach $100.50?", "Will BTC reach $110,000?", "BTC Close"),
            ("frac_eth_150_50", "Will BTC reach $110,000 AND ETH reach $150.50?", "Will BTC reach $110,000?", "BTC Close"),
            ("mod_advanced", "Will BTC reach $110,000 AND Fed advanced cut 25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("mod_jumbo", "Will BTC reach $110,000 AND Fed jumbo cut 25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("mod_double", "Will BTC reach $110,000 AND Fed double cut 25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("mod_triple", "Will BTC reach $110,000 AND Fed triple cut 25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("nvda_advance", "Will BTC reach $110,000 AND NVDA advance?", "Will BTC reach $110,000?", "BTC Close"),
            ("bps_plus", "Will BTC reach $110,000 AND Fed cut 25bps+?", "Will BTC reach $110,000?", "BTC Close"),
            ("bps_range", "Will BTC reach $110,000 AND Fed cut 25-50bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("bps_gte", "Will BTC reach $110,000 AND Fed cut >= 25bps?", "Will BTC reach $110,000?", "BTC Close"),
        )
        for lbl_fr22, q_ab22, q_m22, ev_22 in fr22_neg_cases:
            m1_f22 = _dc_replace(_mk_canon(mid=f"fr22_{lbl_fr22}_ab", event_id="ev_fr22", q=q_ab22, desc=desc_fr22, src=src_fr22, yt="yf22_ab", nt="nf22_ab", fee_bps=400.0, end_ts=now_s + 86400.0), event_title=ev_22, start_ts=now_s - 3600.0)
            m2_f22 = _dc_replace(_mk_canon(mid=f"fr22_{lbl_fr22}_m", event_id="ev_fr22", q=q_m22, desc=desc_fr22, src=src_fr22, yt="yf22_m", nt="nf22_m", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
            bk_f22 = {
                "yf22_ab": _mk_book("yf22_ab", m1_f22.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "nf22_ab": _mk_book("nf22_ab", m1_f22.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "yf22_m": _mk_book("yf22_m", m2_f22.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "nf22_m": _mk_book("nf22_m", m2_f22.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1_f22, m2_f22], bk_f22, ver_fr22, now_ts=now_s), [], f"FRECHET22_{lbl_fr22}")

        # Positive control: Official Chainlink BTC/USD feed in ET. https://data.chain.link -> 1 opp
        m_cl_ab = _dc_replace(
            _mk_canon(mid="fr22_cl_ab", event_id="ev_fr22_cl", q="Will BTC reach $110,000 AND Fed cut 25bps?", desc="Official Chainlink BTC/USD feed in ET. https://data.chain.link", src="https://data.chain.link", yt="yf22_cl_ab", nt="nf22_cl_ab", fee_bps=400.0, end_ts=now_s + 86400.0),
            event_title="BTC Close", start_ts=now_s - 3600.0,
        )
        m_cl_m = _dc_replace(
            _mk_canon(mid="fr22_cl_m", event_id="ev_fr22_cl", q="Will BTC reach $110,000?", desc="Official Chainlink BTC/USD feed in ET. https://data.chain.link", src="https://data.chain.link", yt="yf22_cl_m", nt="nf22_cl_m", fee_bps=400.0, end_ts=now_s + 86400.0),
            event_title="BTC Close", start_ts=now_s - 3600.0,
        )
        bk_cl = {
            "yf22_cl_ab": _mk_book("yf22_cl_ab", "fr22_cl_ab", [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nf22_cl_ab": _mk_book("nf22_cl_ab", "fr22_cl_ab", [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "yf22_cl_m": _mk_book("yf22_cl_m", "fr22_cl_m", [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            "nf22_cl_m": _mk_book("nf22_cl_m", "fr22_cl_m", [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
        }
        self.assertEqual(len(r3.extract_frechet_conjunction_candidates([m_cl_ab, m_cl_m], bk_cl, ver_fr22, now_ts=now_s)), 1, "FRECHET22_POS_CHAINLINK_BTC_USD_URL")

        # (g) SYNTH_SPLIT_ROUTER: live_walk_cap=None and live_walk_cap=True -> None without TypeError
        fake_hv22 = _SimpleNS(
            dry_run=True,
            executor=_SimpleNS(execute_v8_binary_synth_acquisition=lambda *a, **kw: None, execute_snipe_order=lambda *a, **kw: None),
        )
        s1_d22 = {"m_a": "ma", "m_b": "mb", "candidate_box": {"enable_synth_split_router_dry_run": True, "leg_a_condition_id": "0xca", "leg_b_condition_id": "0xcb"}}
        s2_d22 = {"need_books": True, "need_sep_opp": True, "opp_a": "oa", "opp_b": "ob"}
        for bad_cap22 in (None, True, False, "bad"):
            self.assertIsNone(
                rp.evaluate_d1_box_synth_split_upgrade(
                    fake_hv22,
                    s1=s1_d22,
                    s2=s2_d22,
                    bk_a={},
                    bk_b={},
                    bk_oa={},
                    bk_ob={},
                    live_walk_cap=bad_cap22,
                    direct_filled=False,
                ),
                f"SYNTH22_BAD_CAP_{bad_cap22!r}",
            )

    def test_43_iter23_structural_dls_excl_equal_wx_and_frechet_positive_grammar(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt

        ny = macro.NY_TZ
        now_s = time.time()
        nov30_end_ts = _dt(2026, 11, 30, 23, 59, 59, tzinfo=ny).timestamp()
        desc_bin23 = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."

        m_s23_ok_80 = _mk_canon(mid="s23_ok_80", event_id="ev_s23", q="Will BTC close above $80,000?", desc=desc_bin23, yt="ys23_80", nt="ns23_80", end_ts=nov30_end_ts)
        m_s23_ok_90 = _mk_canon(mid="s23_ok_90", event_id="ev_s23", q="Will BTC close below $90,000?", desc=desc_bin23, yt="ys23_90", nt="ns23_90", end_ts=nov30_end_ts)
        m_s23_le85 = _mk_canon(mid="s23_le85", event_id="ev_s23", q="Will BTC close at $85,000 or lower?", desc=desc_bin23, yt="ys23_le85", nt="ns23_le85", end_ts=nov30_end_ts)
        m_mb23_rng_lo = _mk_canon(mid="mb23_rlo", event_id="ev_mb23", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=desc_bin23, neg_risk=True, nr_gid="nr_mb23_a", yt="ymb23_rlo", nt="nmb23_rlo", fee_bps=0.0, end_ts=nov30_end_ts)
        m_mb23_rng_hi = _mk_canon(mid="mb23_rhi", event_id="ev_mb23", q="Will BTC be between $85,000 and $90,000 on Nov 30?", group_title="$85,000-$90,000", desc=desc_bin23, neg_risk=True, nr_gid="nr_mb23_a", yt="ymb23_rhi", nt="nmb23_rhi", fee_bps=0.0, end_ts=nov30_end_ts)

        bks_s23 = {
            "ys23_80": _mk_book("ys23_80", "s23_ok_80", [(0.45, 60.0)], now_ts=now_s),
            "ns23_80": _mk_book("ns23_80", "s23_ok_80", [(0.56, 60.0)], now_ts=now_s),
            "ys23_90": _mk_book("ys23_90", "s23_ok_90", [(0.45, 60.0)], now_ts=now_s),
            "ns23_90": _mk_book("ns23_90", "s23_ok_90", [(0.56, 60.0)], now_ts=now_s),
            "ys23_le85": _mk_book("ys23_le85", "s23_le85", [(0.40, 60.0)], now_ts=now_s),
            "ns23_le85": _mk_book("ns23_le85", "s23_le85", [(0.61, 60.0)], now_ts=now_s),
            "ys23_bad": _mk_book("ys23_bad", "s23_bad", [(0.15, 60.0)], now_ts=now_s),
            "ns23_bad": _mk_book("ns23_bad", "s23_bad", [(0.15, 60.0)], now_ts=now_s),
            "ymb23_rlo": _mk_book("ymb23_rlo", "mb23_rlo", [(0.80, 100.0)], [(0.75, 100.0)], now_ts=now_s),
            "nmb23_rlo": _mk_book("nmb23_rlo", "mb23_rlo", [(0.70, 100.0)], [(0.65, 100.0)], now_ts=now_s),
            "ymb23_rhi": _mk_book("ymb23_rhi", "mb23_rhi", [(0.80, 100.0)], [(0.75, 100.0)], now_ts=now_s),
            "nmb23_rhi": _mk_book("nmb23_rhi", "mb23_rhi", [(0.70, 100.0)], [(0.65, 100.0)], now_ts=now_s),
        }
        ver_mb23 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))

        # (a) & (b) DLS Strike prefix-outcome punctuation/parens/comparators & "and higher/more/lower"
        strike_inv_cases23 = (
            ("colon_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO: $85,000 or higher.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("emdash_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO \u2014 $85,000 or higher.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("settled_colon_ge", "Will BTC close above $85,000 on Nov 30?", "Settled NO: $85,000 or higher.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("comma_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO, $85,000 or higher.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("comma_at_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO, at $85,000 or higher.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("comma_for_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO, for $85,000 or higher.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("comma_on_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO, on $85,000 or higher.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("paren_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO ($85,000 or higher).", m_s23_ok_80, [m_mb23_rng_lo]),
            ("arrow_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO -> $85,000 or higher.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("fat_arrow_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO => $85,000 or higher.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("dash_ge", "Will BTC close above $85,000 on Nov 30?", "Resolves NO - $85,000 or higher.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("colon_gte_sym", "Will BTC close above $85,000 on Nov 30?", "Resolves NO: >= $85,000.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("colon_at_least", "Will BTC close above $85,000 on Nov 30?", "Resolves NO: at least $85,000.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("above_80k_no", "Will BTC close above $85,000 on Nov 30?", "Resolves NO above $80,000.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("pays0_above_80k", "Will BTC close above $85,000 on Nov 30?", "Pays $0 above $80,000.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("gt_sym_80k_no", "Will BTC close above $85,000 on Nov 30?", "Resolves NO > $80,000.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("below_85k_no", "Will BTC close below $85,000 on Nov 30?", "Resolves NO below $85,000.", m_s23_ok_90, [m_mb23_rng_hi]),
            ("pays0_below_85k", "Will BTC close below $85,000 on Nov 30?", "Pays $0 below $85,000.", m_s23_ok_90, [m_mb23_rng_hi]),
            ("and_higher_no", "Will BTC close above $85,000 on Nov 30?", "$85,000 and higher resolves NO.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("and_more_no", "Will BTC close above $85,000 on Nov 30?", "$85,000 and more resolves NO.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("res_no_for_and_higher", "Will BTC close above $85,000 on Nov 30?", "Resolves NO for $85,000 and higher.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("and_higher_arrow_no", "Will BTC close above $85,000 on Nov 30?", "$85,000 and higher -> NO.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("and_higher_colon_no", "Will BTC close above $85,000 on Nov 30?", "$85,000 and higher: NO.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("and_higher_eq_0", "Will BTC close above $85,000 on Nov 30?", "$85,000 and higher = $0.", m_s23_ok_80, [m_mb23_rng_lo]),
            ("and_lower_no", "Will BTC close below $85,000 on Nov 30?", "$85,000 and lower resolves NO.", m_s23_ok_90, [m_mb23_rng_hi]),
        )
        for lbl23, q23, cl23, ok_f23, mb_peers23 in strike_inv_cases23:
            m_bad23 = _dc_replace(
                _mk_canon(mid="s23_bad", event_id="ev_s23", q=q23, desc=f"{desc_bin23} {cl23}", neg_risk=True, nr_gid="nr_mb23_b", yt="ys23_bad", nt="ns23_bad", fee_bps=0.0, end_ts=nov30_end_ts),
                event_title="BTC Close",
            )
            self.assertIsNone(dls.parse_strike_contract(m_bad23), f"STRIKE23_INV_{lbl23}")
            opps_f23, _ = dls.detect_family_f_price_strike_ladders([ok_f23, m_bad23], bks_s23, now_ts=now_s)
            self.assertEqual([o for o in opps_f23 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F23_INV_{lbl23}")
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([m_bad23, *mb_peers23], bks_s23, verifier=ver_mb23, now_ts=now_s), [], f"MBKT23_INV_{lbl23}")

        # (c) DLS Strike (excluding ...) in opposite-direction NO -> never GT, 0 CLASS_A/B when paired with <= $85k
        m_excl_s23 = _dc_replace(
            _mk_canon(
                mid="s23_bad",
                event_id="ev_s23",
                q="Will BTC close above $85,000 on Nov 30?",
                desc=f"{desc_bin23} Below $85,000 (excluding $85,000) resolves NO, $85,000 or higher resolves YES.",
                neg_risk=True,
                nr_gid="nr_mb23_b",
                yt="ys23_bad",
                nt="ns23_bad",
                fee_bps=0.0,
                end_ts=nov30_end_ts,
            ),
            event_title="BTC Close",
        )
        p_excl_s23 = dls.parse_strike_contract(m_excl_s23)
        self.assertTrue(p_excl_s23 is None or p_excl_s23.comparator == "GTE", f"STRIKE23_OPP_EXCL_NOT_GT: {p_excl_s23}")
        opps_excl_f23, _ = dls.detect_family_f_price_strike_ladders([m_s23_le85, m_excl_s23], bks_s23, now_ts=now_s)
        self.assertEqual([o for o in opps_excl_f23 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "FAM_F23_OPP_EXCL_LE85")

        # (d) DLS Strike standalone "equal" & negated (inclusive)
        strike_eq_incl23 = (
            ("comma_equal", "Will BTC close above $85,000, equal?", desc_bin23, m_s23_ok_80, [m_mb23_rng_lo]),
            ("paren_equal", "Will BTC close above $85,000 (equal)?", desc_bin23, m_s23_ok_80, [m_mb23_rng_lo]),
            ("bracket_equal", "Will BTC close above $85,000 [equal]?", desc_bin23, m_s23_ok_80, [m_mb23_rng_lo]),
            ("bare_equal", "Will BTC close above $85,000 equal?", desc_bin23, m_s23_ok_80, [m_mb23_rng_lo]),
            ("neg_paren_incl", "Will BTC not close above $85,000 (inclusive)?", desc_bin23, m_s23_ok_90, [m_mb23_rng_hi]),
        )
        for lbl_eq, q_eq, d_eq, ok_eq, mb_eq in strike_eq_incl23:
            m_eq23 = _dc_replace(
                _mk_canon(mid="s23_bad", event_id="ev_s23", q=q_eq, desc=d_eq, neg_risk=True, nr_gid="nr_mb23_b", yt="ys23_bad", nt="ns23_bad", fee_bps=0.0, end_ts=nov30_end_ts),
                event_title="BTC Close",
            )
            self.assertIsNone(dls.parse_strike_contract(m_eq23), f"STRIKE23_EQ_{lbl_eq}")
            opps_eq23, _ = dls.detect_family_f_price_strike_ladders([ok_eq, m_eq23], bks_s23, now_ts=now_s)
            self.assertEqual([o for o in opps_eq23 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F23_EQ_{lbl_eq}")
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([m_eq23, *mb_eq], bks_s23, verifier=ver_mb23, now_ts=now_s), [], f"MBKT23_EQ_{lbl_eq}")

        # (a)-(e) DLS WX cases
        def _mk_wx23(mid: str, q: str, *, ev_title: str = "", desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees in ET.", src: str = "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", neg_risk: bool = True, nr_gid: str = "nr_wx23", yt: str = "yw23_bad", nt: str = "nw23_bad") -> dls.CanonicalBinaryMarket:
            return _dc_replace(
                _mk_canon(mid=mid, event_id="ev_wx23", q=q, desc=desc, src=src, neg_risk=neg_risk, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp()),
                event_title=ev_title or q,
            )

        m_wx23_lo = _mk_wx23("wx23_lo", "Will KLGA highest temperature on May 20, 2026 be 45°F or lower?", nr_gid="nr_wx23_ok1", yt="yw23_ok1", nt="nw23_ok1")
        m_wx23_hi = _mk_wx23("wx23_hi", "Will KLGA highest temperature on May 20, 2026 be 85°F or higher?", nr_gid="nr_wx23_ok2", yt="yw23_ok2", nt="nw23_ok2")
        m_wx23_le75 = _mk_wx23("wx23_le75", "Will KLGA highest temperature on May 20, 2026 be 75°F or lower?", nr_gid="nr_wx23_ok3", yt="yw23_ok3", nt="nw23_ok3")
        m_p23_lo = _mk_wx23("p23_lo", "Will KLGA precipitation on May 20, 2026 be at least 0.5 inches?", desc="Resolves per NWS KLGA precipitation in ET.", src="https://www.weather.gov/klga", nr_gid="nr_p23_ok", yt="yp23_ok", nt="np23_ok")
        bks_wx23 = {
            "yw23_ok1": _mk_book("yw23_ok1", "wx23_lo", [(0.60, 60.0)], now_ts=now_s), "nw23_ok1": _mk_book("nw23_ok1", "wx23_lo", [(0.45, 60.0)], now_ts=now_s),
            "yw23_ok2": _mk_book("yw23_ok2", "wx23_hi", [(0.60, 60.0)], now_ts=now_s), "nw23_ok2": _mk_book("nw23_ok2", "wx23_hi", [(0.45, 60.0)], now_ts=now_s),
            "yw23_ok3": _mk_book("yw23_ok3", "wx23_le75", [(0.40, 60.0)], now_ts=now_s), "nw23_ok3": _mk_book("nw23_ok3", "wx23_le75", [(0.61, 60.0)], now_ts=now_s),
            "yp23_ok": _mk_book("yp23_ok", "p23_lo", [(0.45, 60.0)], now_ts=now_s), "np23_ok": _mk_book("np23_ok", "p23_lo", [(0.60, 60.0)], now_ts=now_s),
            "yw23_bad": _mk_book("yw23_bad", "wx23_bad", [(0.35, 60.0)], now_ts=now_s), "nw23_bad": _mk_book("nw23_bad", "wx23_bad", [(0.35, 60.0)], now_ts=now_s),
        }
        wx23_bad_cases = (
            ("colon_75f_ge_no", "Will KLGA highest temperature on May 20, 2026 be above 75°F?", "", "Resolves per Weather Underground KLGA in ET. Resolves NO: 75°F or higher.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx23_lo),
            ("above_50f_no", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "", "Resolves per Weather Underground KLGA in ET. Resolves NO above 50°F.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx23_lo),
            ("below_50f_no", "Will KLGA highest temperature on May 20, 2026 be below 50°F?", "", "Resolves per Weather Underground KLGA in ET. Resolves NO below 50°F.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx23_hi),
            ("precip_above_no", "Will KLGA precipitation on May 20, 2026 be above 1.0 inches?", "", "Resolves per NWS KLGA precipitation in ET. Resolves NO above 1.0 inches.", "https://www.weather.gov/klga", m_p23_lo),
            ("50f_and_higher_no", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "", "Resolves per Weather Underground KLGA in ET. 50°F and higher resolves NO.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx23_lo),
            ("50f_and_lower_no", "Will KLGA highest temperature on May 20, 2026 be below 50°F?", "", "Resolves per Weather Underground KLGA in ET. 50°F and lower resolves NO.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx23_hi),
            ("comma_equal", "Will KLGA highest temperature on May 20, 2026 be above 75°F, equal?", "", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx23_lo),
            ("paren_equal", "Will KLGA highest temperature on May 20, 2026 be above 75°F (equal)?", "", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx23_lo),
            ("ev_hi_q_lo_conflict", "Will KLGA lowest temperature on May 20, 2026 be 40°F or lower?", "Highest temperature in NYC on May 20, 2026?", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", m_wx23_hi),
            ("src_type_rain_vs_precip", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?", "", "Resolves per NWS KLGA precipitation in ET.", "https://www.weather.gov/klga?type=rain", m_p23_lo),
            ("src_type_snow_vs_precip", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?", "", "Resolves per NWS KLGA precipitation in ET.", "https://www.weather.gov/klga?type=snow_total", m_p23_lo),
        )
        for lbl_wx23, q_wx23, ev_wx23, d_wx23, s_wx23, ok_wx23 in wx23_bad_cases:
            m_wx_bad23 = _mk_wx23("wx23_bad", q_wx23, ev_title=ev_wx23, desc=d_wx23, src=s_wx23)
            self.assertIsNone(dls.parse_weather_measurable_contract(m_wx_bad23), f"WX23_REJ_{lbl_wx23}")
            opps_wx23, _ = dls.detect_family_h_weather_measurable([ok_wx23, m_wx_bad23], bks_wx23)
            self.assertEqual([o for o in opps_wx23 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_H23_{lbl_wx23}")

        # (c) WX (excluding 75°F) in opposite-direction NO -> never GT, 0 CLASS_A/B when paired with <= 75°F
        m_wx_excl23 = _mk_wx23(
            "wx23_bad",
            "Will KLGA highest temperature on May 20, 2026 be above 75°F?",
            desc="Resolves per Weather Underground KLGA in ET. Below 75°F (excluding 75°F) resolves NO, 75°F or higher resolves YES.",
        )
        p_wx_excl23 = dls.parse_weather_measurable_contract(m_wx_excl23)
        self.assertTrue(p_wx_excl23 is None or p_wx_excl23.comparator == "GTE", f"WX23_OPP_EXCL_NOT_GT: {p_wx_excl23}")
        opps_wx_excl23, _ = dls.detect_family_h_weather_measurable([m_wx23_le75, m_wx_excl23], bks_wx23)
        self.assertEqual([o for o in opps_wx_excl23 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], "FAM_H23_OPP_EXCL_LE75")

        # (f) V7_FRECHET: 2-for-1, 3 for 2, 25bps/50bps, inflections, +25bps, approx 25bps, 25bps and 50bps -> 0 opps
        ver_fr23 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr23 = "Official Reuters settlement criteria in ET."
        src_fr23 = "https://www.reuters.com"
        fr23_neg_cases = (
            ("2_for_1", "Will BTC reach $110,000 AND 2-for-1 stock split occur?", "Will BTC reach $110,000?", "BTC Close"),
            ("3_for_2", "Will BTC reach $110,000 AND 3 for 2 stock split occur?", "Will BTC reach $110,000?", "BTC Close"),
            ("25_slash_50_bps", "Will BTC reach $110,000 AND Fed cut 25bps/50bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("advances", "Will BTC reach $110,000 AND Team B advances?", "Will BTC reach $110,000?", "BTC Close"),
            ("advancing", "Will BTC reach $110,000 AND Team B advancing?", "Will BTC reach $110,000?", "BTC Close"),
            ("expanded", "Will BTC reach $110,000 AND Fed expanded cut 25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("supersize", "Will BTC reach $110,000 AND Fed supersize cut 25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("quadrupled", "Will BTC reach $110,000 AND Fed quadrupled cut 25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("doubled", "Will BTC reach $110,000 AND Fed doubled cut 25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("halved", "Will BTC reach $110,000 AND Fed halved cut 25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("plus_25bps", "Will BTC reach $110,000 AND Fed cut +25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("approx_25bps", "Will BTC reach $110,000 AND Fed cut approx 25bps?", "Will BTC reach $110,000?", "BTC Close"),
            ("25bps_and_50bps", "Will BTC reach $110,000 AND Fed cut 25bps and 50bps?", "Will BTC reach $110,000?", "BTC Close"),
        )
        for lbl_fr23, q_ab23, q_m23, ev_23 in fr23_neg_cases:
            m1_f23 = _dc_replace(_mk_canon(mid=f"fr23_{lbl_fr23}_ab", event_id="ev_fr23", q=q_ab23, desc=desc_fr23, src=src_fr23, yt="yf23_ab", nt="nf23_ab", fee_bps=400.0, end_ts=now_s + 86400.0), event_title=ev_23, start_ts=now_s - 3600.0)
            m2_f23 = _dc_replace(_mk_canon(mid=f"fr23_{lbl_fr23}_m", event_id="ev_fr23", q=q_m23, desc=desc_fr23, src=src_fr23, yt="yf23_m", nt="nf23_m", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
            bk_f23 = {
                "yf23_ab": _mk_book("yf23_ab", m1_f23.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "nf23_ab": _mk_book("nf23_ab", m1_f23.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "yf23_m": _mk_book("yf23_m", m2_f23.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "nf23_m": _mk_book("nf23_m", m2_f23.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1_f23, m2_f23], bk_f23, ver_fr23, now_ts=now_s), [], f"FRECHET23_{lbl_fr23}")

        # (g) Positive controls
        self.assertFalse(dls._has_inverted_outcome_clause_dls("Above $85,000 and above $80,000 resolves YES.", r"\$85,?000", "UP"), "POS23_AND_ABOVE_YES")
        self.assertFalse(dls._has_unsafe_gt_lt_incl_equal_or_opp_excl(["Will BTC close above $85,000?", "", "", "Resolves NO if equal."], r"\$?85,?000", "GT"), "POS23_IF_EQUAL_NO_HELPER")

        for lbl_p23, d_p23 in (
            ("exact_no", desc_bin23 + " ($85,000 exact resolves NO)"),
            ("if_equal_no", desc_bin23 + " Resolves NO if equal to $85,000."),
            ("le_no", desc_bin23 + " Less than or equal to $85,000 resolves NO."),
        ):
            p_pos23 = dls.parse_strike_contract(_mk_canon(mid=f"s23_pos_{lbl_p23}", event_id="ev_s23p", q="Will BTC close above $85,000?", desc=d_p23, yt="ys23p", nt="ns23p", end_ts=nov30_end_ts))
            self.assertIsNotNone(p_pos23, f"POS23_{lbl_p23}")
            self.assertEqual(p_pos23.comparator, "GT", f"POS23_{lbl_p23}")

        p_t30_23 = dls.parse_strike_contract(_mk_canon(mid="s23_t30", event_id="ev_s23p", q="Will BTC be between $80k and $85k?", desc=desc_bin23 + " Inclusive of 80k, less than 85k (inclusive).", yt="ys23p3", nt="ns23p3", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_t30_23, "POS23_T30_2839_RANGE")
        self.assertEqual((p_t30_23.comparator, p_t30_23.strike_low, p_t30_23.strike_high, p_t30_23.lower_inclusive, p_t30_23.upper_inclusive), ("RANGE", 80000.0, 85000.0, True, False), "POS23_T30_2839_RANGE")

        m_wx_min23 = _mk_canon(mid="wx_min23", q=f"Minimum temperature in NYC (KLGA) on {_dyn_date(now_s, 5)} be 40°F or higher?", desc="KLGA official.", src="https://aviationweather.gov/data/metar/?id=KLGA", yt="y_wm23", nt="n_wm23", end_ts=now_s + 86400.0)
        self.assertEqual(dls.parse_weather_measurable_contract(m_wx_min23).metric_kind, "TEMP_LOW", "POS23_WX_MIN")

        fr23_pos_cases = (
            ("fed_cut_rates", "Will BTC reach $110,000 AND Fed cut rates?", "Will BTC reach $110,000?", desc_fr23, src_fr23),
            ("fed_cut", "Will BTC reach $110,000 AND Fed cut?", "Will BTC reach $110,000?", desc_fr23, src_fr23),
            ("fed_cut_25_bps", "Will BTC reach $110,000 AND Fed cut 25 bps?", "Will BTC reach $110,000?", desc_fr23, src_fr23),
            ("fed_cut_25_basis_points", "Will BTC reach $110,000 AND Fed cut 25 basis points?", "Will BTC reach $110,000?", desc_fr23, src_fr23),
            ("team_b_advance", "Will BTC reach $110,000 AND Team B advance?", "Will BTC reach $110,000?", desc_fr23, src_fr23),
            ("chainlink_btc_usd", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "Official Chainlink BTC/USD feed in ET. https://data.chain.link", "https://data.chain.link"),
        )
        for lbl_fp23, q_fp_ab, q_fp_m, d_fp, s_fp in fr23_pos_cases:
            m1_fp23 = _dc_replace(_mk_canon(mid=f"fr23p_{lbl_fp23}_ab", event_id=f"ev_fr23p_{lbl_fp23}", q=q_fp_ab, desc=d_fp, src=s_fp, yt="yf23p_ab", nt="nf23p_ab", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
            m2_fp23 = _dc_replace(_mk_canon(mid=f"fr23p_{lbl_fp23}_m", event_id=f"ev_fr23p_{lbl_fp23}", q=q_fp_m, desc=d_fp, src=s_fp, yt="yf23p_m", nt="nf23p_m", fee_bps=400.0, end_ts=now_s + 86400.0), event_title="BTC Close", start_ts=now_s - 3600.0)
            bk_fp23 = {
                "yf23p_ab": _mk_book("yf23p_ab", m1_fp23.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "nf23p_ab": _mk_book("nf23p_ab", m1_fp23.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "yf23p_m": _mk_book("yf23p_m", m2_fp23.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "nf23p_m": _mk_book("nf23p_m", m2_fp23.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(len(r3.extract_frechet_conjunction_candidates([m1_fp23, m2_fp23], bk_fp23, ver_fr23, now_ts=now_s)), 1, f"FRECHET23_POS_{lbl_fp23}")

    def test_44_iter24_structural_dls_cross_sep_wx_and_frechet_ev_title_canon(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt

        ny = macro.NY_TZ
        now_s = time.time()
        nov30_end_ts = _dt(2026, 11, 30, 23, 59, 59, tzinfo=ny).timestamp()
        desc_bin24 = "Resolves per Binance BTCUSDT 1m candle close at 12:00 PM ET."

        m_s24_ok_80 = _mk_canon(mid="s24_ok_80", event_id="ev_s24", q="Will BTC close above $80,000?", desc=desc_bin24, yt="ys24_80", nt="ns24_80", end_ts=nov30_end_ts)
        m_s24_ok_90 = _mk_canon(mid="s24_ok_90", event_id="ev_s24", q="Will BTC close below $90,000?", desc=desc_bin24, yt="ys24_90", nt="ns24_90", end_ts=nov30_end_ts)
        m_mb24_rng_lo = _mk_canon(mid="mb24_rlo", event_id="ev_mb24", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=desc_bin24, neg_risk=True, nr_gid="nr_mb24_a", yt="ymb24_rlo", nt="nmb24_rlo", fee_bps=0.0, end_ts=nov30_end_ts)
        m_mb24_rng_hi = _mk_canon(mid="mb24_rhi", event_id="ev_mb24", q="Will BTC be between $85,000 and $90,000 on Nov 30?", group_title="$85,000-$90,000", desc=desc_bin24, neg_risk=True, nr_gid="nr_mb24_a", yt="ymb24_rhi", nt="nmb24_rhi", fee_bps=0.0, end_ts=nov30_end_ts)

        bks_s24 = {
            "ys24_80": _mk_book("ys24_80", "s24_ok_80", [(0.45, 60.0)], now_ts=now_s),
            "ns24_80": _mk_book("ns24_80", "s24_ok_80", [(0.56, 60.0)], now_ts=now_s),
            "ys24_90": _mk_book("ys24_90", "s24_ok_90", [(0.45, 60.0)], now_ts=now_s),
            "ns24_90": _mk_book("ns24_90", "s24_ok_90", [(0.56, 60.0)], now_ts=now_s),
            "ys24_bad": _mk_book("ys24_bad", "s24_bad", [(0.15, 60.0)], now_ts=now_s),
            "ns24_bad": _mk_book("ns24_bad", "s24_bad", [(0.15, 60.0)], now_ts=now_s),
            "ymb24_rlo": _mk_book("ymb24_rlo", "mb24_rlo", [(0.80, 100.0)], [(0.75, 100.0)], now_ts=now_s),
            "nmb24_rlo": _mk_book("nmb24_rlo", "mb24_rlo", [(0.70, 100.0)], [(0.65, 100.0)], now_ts=now_s),
            "ymb24_rhi": _mk_book("ymb24_rhi", "mb24_rhi", [(0.80, 100.0)], [(0.75, 100.0)], now_ts=now_s),
            "nmb24_rhi": _mk_book("nmb24_rhi", "mb24_rhi", [(0.70, 100.0)], [(0.65, 100.0)], now_ts=now_s),
        }
        ver_mb24 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=300.0, reconciled_nav_usd=300.0, now_ts=now_s))

        # 1. Strike: reviewer_3 F1-F3, reviewer_4 C1, challenger_3 C1 -> parse None + FAMILY_F 0 CLASS_A/B + MBKT 0
        strike_neg24 = (
            ("r3_mkt_res_no", "Will BTC close above $85,000 on Nov 30?", "Market resolves NO: $85,000 or higher.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("r3_ctr_set_no", "Will BTC close above $85,000 on Nov 30?", "Contract settles NO: $85,000 or higher.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("r3_pay_0", "Will BTC close above $85,000 on Nov 30?", "Payout is $0: $85,000 or higher.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("r3_pipe", "Will BTC close above $85,000 on Nov 30?", "Resolves NO | $85,000 or higher.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("r3_tilde", "Will BTC close above $85,000 on Nov 30?", "Resolves NO ~ $85,000 or higher.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("r3_comma_or_hi", "Will BTC close above $85,000 on Nov 30?", "Resolves NO: $85,000, or higher.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("r3_or_equal", "Will BTC close above $85,000 on Nov 30?", "Resolves NO: $85,000 or equal.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("r4_at_dot_yes", "Will BTC close above $85,000 on Nov 30?", "At $85,000. Resolves YES.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("r4_at_semi_yes", "Will BTC close above $85,000 on Nov 30?", "At $85,000; Resolves YES.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("r4_bare_dot_yes", "Will BTC close above $85,000 on Nov 30?", "$85,000. Resolves YES.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("r4_yes_dot_at", "Will BTC close above $85,000 on Nov 30?", "Resolves YES. At $85,000.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("c3_strictly_above", "Will BTC close above $85,000 on Nov 30?", "Resolves NO strictly above $80,000.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("c3_close_above", "Will BTC close above $85,000 on Nov 30?", "Resolves NO close above $80,000.", m_s24_ok_80, [m_mb24_rng_lo]),
            ("c3_price_below", "Will BTC close below $85,000 on Nov 30?", "Resolves NO price below $85,000.", m_s24_ok_90, [m_mb24_rng_hi]),
            ("c3_btc_below", "Will BTC close below $85,000 on Nov 30?", "Resolves NO BTC below $85,000.", m_s24_ok_90, [m_mb24_rng_hi]),
        )
        for lbl24, q24, cl24, ok_f24, mb_peers24 in strike_neg24:
            m_bad24 = _dc_replace(
                _mk_canon(mid="s24_bad", event_id="ev_s24", q=q24, desc=f"{desc_bin24} {cl24}", neg_risk=True, nr_gid="nr_mb24_b", yt="ys24_bad", nt="ns24_bad", fee_bps=0.0, end_ts=nov30_end_ts),
                event_title="BTC Close",
            )
            self.assertIsNone(dls.parse_strike_contract(m_bad24), f"STRIKE24_{lbl24}")
            opps_f24, _ = dls.detect_family_f_price_strike_ladders([ok_f24, m_bad24], bks_s24, now_ts=now_s)
            self.assertEqual([o for o in opps_f24 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_F24_{lbl24}")
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([m_bad24, *mb_peers24], bks_s24, verifier=ver_mb24, now_ts=now_s), [], f"MBKT24_{lbl24}")

        # 2. WX: reviewer_3 F1-F3, reviewer_4 C1, challenger_3 C1, challenger_4 C1-C2 + H.2 & H.3b 0 CLASS_A/B
        def _mk_wx24(
            mid: str,
            q: str,
            *,
            gl: str = "",
            ev_title: str = "",
            desc: str = "Resolves per Weather Underground daily summary for LaGuardia Airport (KLGA) in whole degrees in ET.",
            src: str = "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA",
            neg_risk: bool = True,
            nr_gid: str = "nr_wx24",
            yt: str = "yw24_bad",
            nt: str = "nw24_bad",
        ) -> dls.CanonicalBinaryMarket:
            return _dc_replace(
                _mk_canon(mid=mid, event_id="ev_wx24", q=q, group_title=gl, desc=desc, src=src, neg_risk=neg_risk, nr_gid=nr_gid, yt=yt, nt=nt, fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp()),
                event_title=ev_title or q,
            )

        m_wx24_lo = _mk_wx24("wx24_lo", "Will KLGA highest temperature on May 20, 2026 be 45°F or lower?", nr_gid="nr_wx24_ok1", yt="yw24_ok1", nt="nw24_ok1")
        m_wx24_hi = _mk_wx24("wx24_hi", "Will KLGA highest temperature on May 20, 2026 be 85°F or higher?", nr_gid="nr_wx24_ok2", yt="yw24_ok2", nt="nw24_ok2")
        m_wx24_low_rng = _mk_wx24("wx24_low_rng", "Will KLGA lowest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F", ev_title="KLGA Weather on May 20, 2026", nr_gid="nr_wx24_h3b_lo", yt="yw24_h3b_lo", nt="nw24_h3b_lo")
        m_wx24_hi_le = _mk_wx24("wx24_hi_le", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", gl="55°F", ev_title="KLGA Weather on May 20, 2026", nr_gid="nr_wx24_h3b_hi", yt="yw24_h3b_hi", nt="nw24_h3b_hi")
        m_p24_lo = _mk_wx24("p24_lo", "Will KLGA precipitation on May 20, 2026 be at least 0.5 inches?", desc="Resolves per NWS KLGA precipitation in ET.", src="https://www.weather.gov/klga", nr_gid="nr_p24_ok", yt="yp24_ok", nt="np24_ok")
        bks_wx24 = {
            "yw24_ok1": _mk_book("yw24_ok1", "wx24_lo", [(0.60, 60.0)], now_ts=now_s), "nw24_ok1": _mk_book("nw24_ok1", "wx24_lo", [(0.45, 60.0)], now_ts=now_s),
            "yw24_ok2": _mk_book("yw24_ok2", "wx24_hi", [(0.60, 60.0)], now_ts=now_s), "nw24_ok2": _mk_book("nw24_ok2", "wx24_hi", [(0.45, 60.0)], now_ts=now_s),
            "yw24_h3b_lo": _mk_book("yw24_h3b_lo", "wx24_low_rng", [(0.60, 60.0)], now_ts=now_s), "nw24_h3b_lo": _mk_book("nw24_h3b_lo", "wx24_low_rng", [(0.45, 60.0)], now_ts=now_s),
            "yw24_h3b_hi": _mk_book("yw24_h3b_hi", "wx24_hi_le", [(0.60, 60.0)], now_ts=now_s), "nw24_h3b_hi": _mk_book("nw24_h3b_hi", "wx24_hi_le", [(0.45, 60.0)], now_ts=now_s),
            "yp24_ok": _mk_book("yp24_ok", "p24_lo", [(0.45, 60.0)], now_ts=now_s), "np24_ok": _mk_book("np24_ok", "p24_lo", [(0.60, 60.0)], now_ts=now_s),
            "yw24_bad": _mk_book("yw24_bad", "wx24_bad", [(0.35, 60.0)], now_ts=now_s), "nw24_bad": _mk_book("nw24_bad", "wx24_bad", [(0.35, 60.0)], now_ts=now_s),
        }
        # Positive H.3b sanity check: clean highest <= 55°F vs lowest 60-61°F -> CLASS_B
        opps_wx24_pos_h3b, _ = dls.detect_family_h_weather_measurable([m_wx24_hi_le, m_wx24_low_rng], bks_wx24)
        self.assertTrue(any(o.proof.opportunity_class == "CLASS_B" for o in opps_wx24_pos_h3b), "WX24_POS_H3B")

        wx_neg24 = (
            ("r3_mkt_res_no", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "", "", "Resolves per Weather Underground KLGA in ET. Market resolves NO: 50°F or higher.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            ("r3_ctr_set_no", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "", "", "Resolves per Weather Underground KLGA in ET. Contract settles NO: 50°F or higher.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            ("r3_pay_0", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "", "", "Resolves per Weather Underground KLGA in ET. Payout is $0: 50°F or higher.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            ("r3_pipe", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "", "", "Resolves per Weather Underground KLGA in ET. Resolves NO | 50°F or higher.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            ("r3_tilde", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "", "", "Resolves per Weather Underground KLGA in ET. Resolves NO ~ 50°F or higher.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            ("r3_comma_or_hi", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "", "", "Resolves per Weather Underground KLGA in ET. Resolves NO: 50°F, or higher.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            ("r3_or_equal", "Will KLGA highest temperature on May 20, 2026 be above 75°F?", "", "", "Resolves per Weather Underground KLGA in ET. Resolves NO: 75°F or equal.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            ("r4_at_dot_yes", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "", "", "Resolves per Weather Underground KLGA in ET. At 50°F. Resolves YES.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            ("r4_at_semi_yes", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "", "", "Resolves per Weather Underground KLGA in ET. At 50°F; Resolves YES.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            ("r4_bare_dot_yes", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "", "", "Resolves per Weather Underground KLGA in ET. 50°F. Resolves YES.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            ("r4_yes_dot_at", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "", "", "Resolves per Weather Underground KLGA in ET. Resolves YES. At 50°F.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            ("c3_temp_above", "Will KLGA highest temperature on May 20, 2026 be above 55°F?", "", "", "Resolves per Weather Underground KLGA in ET. Resolves NO temperature above 50°F.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            ("c3_hightemp_above", "Will KLGA highest temperature on May 20, 2026 be above 55°F?", "", "", "Resolves per Weather Underground KLGA in ET. Resolves NO highest temperature above 50°F.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_lo, m_wx24_low_rng]),
            # challenger_4 C1-C2 across event_title, group_item_title, description, resolution_source
            ("c4_ev_low_temp", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "KLGA low temp on May 20, 2026", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_hi, m_wx24_low_rng]),
            ("c4_gl_high_temp", "Will KLGA lowest temperature on May 20, 2026 be 40°F or lower?", "high temp 40°F or lower", "KLGA Weather on May 20, 2026", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_hi, m_wx24_low_rng]),
            ("c4_desc_daily_min", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "KLGA Weather on May 20, 2026", "Resolves per Weather Underground KLGA daily min in ET.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_hi, m_wx24_low_rng]),
            ("c4_ev_bare_low", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "KLGA low on May 20, 2026", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx24_hi, m_wx24_low_rng]),
            ("c4_src_rain24h", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?", "", "", "Resolves per NWS KLGA precipitation in ET.", "https://www.weather.gov/klga?metric=rain24h", [m_p24_lo]),
            ("c4_src_snow24h", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?", "", "", "Resolves per NWS KLGA precipitation in ET.", "https://www.weather.gov/klga?metric=snow24h", [m_p24_lo]),
            ("c4_src_snowfall24h", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?", "", "", "Resolves per NWS KLGA precipitation in ET.", "https://www.weather.gov/klga?metric=snowfall24h", [m_p24_lo]),
            ("c4_desc_url_rain24h", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?", "", "", "Resolves per NWS KLGA precipitation in ET. https://www.weather.gov/klga/rain24h", "https://www.weather.gov/klga", [m_p24_lo]),
            ("c4_src_view_low_temp", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "KLGA Weather on May 20, 2026", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/klga?view=low_temp", [m_wx24_hi, m_wx24_low_rng]),
            ("c4_src_type_tmin", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "KLGA Weather on May 20, 2026", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/klga?type=tmin", [m_wx24_hi, m_wx24_low_rng]),
        )
        for lbl_wx24, q_wx24, gl_wx24, ev_wx24, d_wx24, s_wx24, peers_wx24 in wx_neg24:
            m_wx_bad24 = _mk_wx24("wx24_bad", q_wx24, gl=gl_wx24, ev_title=ev_wx24, desc=d_wx24, src=s_wx24)
            self.assertIsNone(dls.parse_weather_measurable_contract(m_wx_bad24), f"WX24_REJ_{lbl_wx24}")
            for peer_w24 in peers_wx24:
                opps_wx24, _ = dls.detect_family_h_weather_measurable([peer_w24, m_wx_bad24], bks_wx24)
                self.assertEqual([o for o in opps_wx24 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"FAM_H24_{lbl_wx24}_{peer_w24.market_id}")

        # 3. V7_FRECHET: challenger_3 C2 event_title TPW + ratios + multipliers + desc 1:1 + Rule 4 -> 0 opps
        ver_fr24 = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))
        desc_fr24 = "Official Reuters settlement criteria in ET."
        src_fr24 = "https://www.reuters.com"
        fr24_neg_cases = (
            ("ev_plus_25bps", "Will BTC reach $110,000 AND Fed cut rates?", "Will BTC reach $110,000?", "Fed +25bps", "Fed +25bps", desc_fr24, True, "50_50", "ev_fr24"),
            ("ev_approx_25bps", "Will BTC reach $110,000 AND Fed cut rates?", "Will BTC reach $110,000?", "Fed approx 25bps", "Fed approx 25bps", desc_fr24, True, "50_50", "ev_fr24"),
            ("ev_team_b_advances", "Will BTC reach $110,000 AND Team B win?", "Will BTC reach $110,000?", "Team B advances", "Team B advances", desc_fr24, True, "50_50", "ev_fr24"),
            ("ev_team_b_advancing", "Will BTC reach $110,000 AND Team B win?", "Will BTC reach $110,000?", "Team B advancing", "Team B advancing", desc_fr24, True, "50_50", "ev_fr24"),
            ("ev_expanded_cut", "Will BTC reach $110,000 AND Fed cut rates?", "Will BTC reach $110,000?", "Fed expanded cut", "Fed expanded cut", desc_fr24, True, "50_50", "ev_fr24"),
            ("ev_supersize_cut", "Will BTC reach $110,000 AND Fed cut rates?", "Will BTC reach $110,000?", "Fed supersize cut", "Fed supersize cut", desc_fr24, True, "50_50", "ev_fr24"),
            ("ev_quadrupled", "Will BTC reach $110,000 AND Fed cut rates?", "Will BTC reach $110,000?", "Fed quadrupled", "Fed quadrupled", desc_fr24, True, "50_50", "ev_fr24"),
            ("ev_doubled", "Will BTC reach $110,000 AND Fed cut rates?", "Will BTC reach $110,000?", "Fed doubled", "Fed doubled", desc_fr24, True, "50_50", "ev_fr24"),
            ("ev_halved", "Will BTC reach $110,000 AND Fed cut rates?", "Will BTC reach $110,000?", "Fed halved", "Fed halved", desc_fr24, True, "50_50", "ev_fr24"),
            ("ev_25bps_and_50bps", "Will BTC reach $110,000 AND Fed cut rates?", "Will BTC reach $110,000?", "Fed 25bps and 50bps", "Fed 25bps and 50bps", desc_fr24, True, "50_50", "ev_fr24"),
            ("ev_btc_1_to_2", "Will BTC reach $110,000 AND Fed cut rates?", "Will BTC reach $110,000?", "BTC 1-to-2", "BTC 1-to-2", desc_fr24, True, "50_50", "ev_fr24"),
            ("q_1_to_2", "Will BTC reach $110,000 AND 1-to-2 split occur?", "Will BTC reach $110,000?", "BTC Close", "BTC Close", desc_fr24, True, "50_50", "ev_fr24"),
            ("q_3_colon_2", "Will BTC reach $110,000 AND 3:2 split occur?", "Will BTC reach $110,000?", "BTC Close", "BTC Close", desc_fr24, True, "50_50", "ev_fr24"),
            ("desc_1_colon_1", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC Close", "BTC Close", desc_fr24 + " 1:1 ratio.", True, "50_50", "ev_fr24"),
            ("q_2xBTC", "Will BTC reach $110,000 AND 2xBTC move?", "Will BTC reach $110,000?", "BTC Close", "BTC Close", desc_fr24, True, "50_50", "ev_fr24"),
            ("rule4_empty_ev_id", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC Close", "BTC Close", desc_fr24, False, "50_50", ""),
        )
        for lbl_fr24, q_ab24, q_m24, ev_ab24, ev_m24, d_fr24, nr_24, _crt_24, eid_24 in fr24_neg_cases:
            m1_f24 = _dc_replace(
                _mk_canon(mid=f"fr24_{lbl_fr24}_ab", event_id=eid_24, q=q_ab24, desc=d_fr24, src=src_fr24, neg_risk=nr_24, yt="yf24_ab", nt="nf24_ab", fee_bps=400.0, end_ts=now_s + 86400.0),
                event_title=ev_ab24, start_ts=now_s - 3600.0,
            )
            m2_f24 = _dc_replace(
                _mk_canon(mid=f"fr24_{lbl_fr24}_m", event_id=eid_24, q=q_m24, desc=d_fr24, src=src_fr24, neg_risk=nr_24, yt="yf24_m", nt="nf24_m", fee_bps=400.0, end_ts=now_s + 86400.0),
                event_title=ev_m24, start_ts=now_s - 3600.0,
            )
            bk_f24 = {
                "yf24_ab": _mk_book("yf24_ab", m1_f24.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "nf24_ab": _mk_book("nf24_ab", m1_f24.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "yf24_m": _mk_book("yf24_m", m2_f24.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "nf24_m": _mk_book("nf24_m", m2_f24.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(r3.extract_frechet_conjunction_candidates([m1_f24, m2_f24], bk_f24, ver_fr24, now_ts=now_s), [], f"FRECHET24_{lbl_fr24}")

        # 4. Positive controls (Strike, WX KLGA, V7_FRECHET)
        for lbl_p24, d_p24 in (
            ("exact_no", desc_bin24 + " ($85,000 exact resolves NO)"),
            ("bel_incl", desc_bin24 + " Below $85,000 (including $85,000) resolves NO."),
            ("if_eq_no", desc_bin24 + " Resolves NO if equal to $85,000."),
            ("le_no", desc_bin24 + " Less than or equal to $85,000 resolves NO."),
        ):
            p_pos24 = dls.parse_strike_contract(_mk_canon(mid=f"s24_pos_{lbl_p24}", event_id="ev_s24p", q="Will BTC close above $85,000?", desc=d_p24, yt="ys24p", nt="ns24p", end_ts=nov30_end_ts))
            self.assertIsNotNone(p_pos24, f"POS24_{lbl_p24}")
            self.assertEqual(p_pos24.comparator, "GT", f"POS24_{lbl_p24}")

        p_wx_klga24 = dls.parse_weather_measurable_contract(
            _mk_wx24("wx24_pos_klga", "Will KLGA highest temperature on May 20, 2026 be 72°F or higher?", ev_title="KLGA Weather on May 20, 2026")
        )
        self.assertIsNotNone(p_wx_klga24, "POS24_WX_KLGA")
        self.assertEqual((p_wx_klga24.comparator, p_wx_klga24.metric_kind, p_wx_klga24.station_or_agency), ("GTE", "TEMP_HIGH", "KLGA"), "POS24_WX_KLGA")

        fr24_pos_cases = (
            ("chainlink_btc_usd", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC Close", "Official Chainlink BTC/USD feed in ET. https://data.chain.link", "https://data.chain.link"),
            ("team_b_advance", "Will BTC reach $110,000 AND Team B advance?", "Will BTC reach $110,000?", "BTC Close", desc_fr24, src_fr24),
            ("btc_near_close", "Will BTC reach $110,000 AND Fed cut 25bps?", "Will BTC reach $110,000?", "BTC near close", desc_fr24, src_fr24),
        )
        for lbl_fp24, q_fp24_ab, q_fp24_m, ev_fp24, d_fp24, s_fp24 in fr24_pos_cases:
            m1_fp24 = _dc_replace(_mk_canon(mid=f"fr24p_{lbl_fp24}_ab", event_id=f"ev_fr24p_{lbl_fp24}", q=q_fp24_ab, desc=d_fp24, src=s_fp24, yt="yf24p_ab", nt="nf24p_ab", fee_bps=400.0, end_ts=now_s + 86400.0), event_title=ev_fp24, start_ts=now_s - 3600.0)
            m2_fp24 = _dc_replace(_mk_canon(mid=f"fr24p_{lbl_fp24}_m", event_id=f"ev_fr24p_{lbl_fp24}", q=q_fp24_m, desc=d_fp24, src=s_fp24, yt="yf24p_m", nt="nf24p_m", fee_bps=400.0, end_ts=now_s + 86400.0), event_title=ev_fp24, start_ts=now_s - 3600.0)
            bk_fp24 = {
                "yf24p_ab": _mk_book("yf24p_ab", m1_fp24.market_id, [(0.65, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "nf24p_ab": _mk_book("nf24p_ab", m1_fp24.market_id, [(0.36, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "yf24p_m": _mk_book("yf24p_m", m2_fp24.market_id, [(0.50, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
                "nf24p_m": _mk_book("nf24p_m", m2_fp24.market_id, [(0.52, 60.0)], fee_rate_bps=400.0, now_ts=now_s),
            }
            self.assertEqual(len(r3.extract_frechet_conjunction_candidates([m1_fp24, m2_fp24], bk_fp24, ver_fr24, now_ts=now_s)), 1, f"FRECHET24_POS_{lbl_fp24}")

    def test_45_m3_dls_defects_1_to_4_and_positive_controls(self) -> None:
        from dataclasses import replace as _dc_replace
        from datetime import datetime as _dt
        ny = macro.NY_TZ
        now_s = time.time()
        nov30_end_ts = _dt(2026, 11, 30, 12, 0, tzinfo=ny).timestamp()
        desc_bin = "Resolves per Binance BTCUSDT 1m candle close closing price."
        ver = uav.UniversalArbVerifier(uav.VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=263.94, now_ts=now_s))

        # Positive anchors for Family F, Family H, and V7_MBKT
        m_s_ok_80 = _mk_canon(mid="dls45_ok80", event_id="ev_dls45_s", q="Will BTC close above $80,000 on Nov 30?", desc=desc_bin, neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_80", nt="ns45_80", fee_bps=0.0, end_ts=nov30_end_ts)
        m_s_ok_90 = _mk_canon(mid="dls45_ok90", event_id="ev_dls45_s", q="Will BTC close below $90,000 on Nov 30?", desc=desc_bin, neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_90", nt="ns45_90", fee_bps=0.0, end_ts=nov30_end_ts)
        m_mb_rng = _mk_canon(mid="dls45_rng", event_id="ev_dls45_s", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=desc_bin + " Lower bound inclusive; upper bound exclusive.", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_rng", nt="ns45_rng", fee_bps=0.0, end_ts=nov30_end_ts)
        bks_s = {
            "ys45_80": _mk_book("ys45_80", "dls45_ok80", [(0.45, 60.0)], now_ts=now_s), "ns45_80": _mk_book("ns45_80", "dls45_ok80", [(0.45, 60.0)], now_ts=now_s),
            "ys45_90": _mk_book("ys45_90", "dls45_ok90", [(0.45, 60.0)], now_ts=now_s), "ns45_90": _mk_book("ns45_90", "dls45_ok90", [(0.45, 60.0)], now_ts=now_s),
            "ys45_rng": _mk_book("ys45_rng", "dls45_rng", [(0.45, 60.0)], now_ts=now_s), "ns45_rng": _mk_book("ns45_rng", "dls45_rng", [(0.45, 60.0)], now_ts=now_s),
            "ys45_bad": _mk_book("ys45_bad", "dls45_bad", [(0.35, 60.0)], now_ts=now_s), "ns45_bad": _mk_book("ns45_bad", "dls45_bad", [(0.35, 60.0)], now_ts=now_s),
        }

        def _mk_wx45(mid: str, q: str, *, gl: str = "", ev: str = "", desc: str = "Resolves per Weather Underground KLGA in ET.", src: str = "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA") -> dls.CanonicalBinaryMarket:
            return _dc_replace(
                _mk_canon(mid=mid, event_id="ev_dls45_w", q=q, group_title=gl, desc=desc, src=src, neg_risk=True, nr_gid="nr_dls45_w", yt="yw45_bad", nt="nw45_bad", fee_bps=0.0, end_ts=_dt(2026, 5, 20, 23, 59, tzinfo=ny).timestamp()),
                event_title=ev or q,
            )

        m_wx_hi_ok = _dc_replace(_mk_wx45("wx45_hi_ok", "Will KLGA highest temperature on May 20, 2026 be 85°F or higher?"), yes_token_id="yw45_hi", no_token_id="nw45_hi")
        m_wx_lo_rng = _dc_replace(_mk_wx45("wx45_lo_rng", "Will KLGA lowest temperature on May 20, 2026 be 60-61°F?", gl="60-61°F", ev="KLGA Weather on May 20, 2026"), yes_token_id="yw45_lr", no_token_id="nw45_lr")
        m_p_ok = _dc_replace(_mk_wx45("p45_ok", "Will KLGA precipitation on May 20, 2026 be at least 0.5 inches?", desc="Resolves per NWS KLGA precipitation in ET.", src="https://www.weather.gov/klga"), yes_token_id="yp45_ok", no_token_id="np45_ok")
        bks_w = {
            "yw45_hi": _mk_book("yw45_hi", "wx45_hi_ok", [(0.45, 60.0)], now_ts=now_s), "nw45_hi": _mk_book("nw45_hi", "wx45_hi_ok", [(0.45, 60.0)], now_ts=now_s),
            "yw45_lr": _mk_book("yw45_lr", "wx45_lo_rng", [(0.45, 60.0)], now_ts=now_s), "nw45_lr": _mk_book("nw45_lr", "wx45_lo_rng", [(0.45, 60.0)], now_ts=now_s),
            "yp45_ok": _mk_book("yp45_ok", "p45_ok", [(0.45, 60.0)], now_ts=now_s), "np45_ok": _mk_book("np45_ok", "p45_ok", [(0.45, 60.0)], now_ts=now_s),
            "yw45_bad": _mk_book("yw45_bad", "dls45_wbad", [(0.35, 60.0)], now_ts=now_s), "nw45_bad": _mk_book("nw45_bad", "dls45_wbad", [(0.35, 60.0)], now_ts=now_s),
        }

        # Defect 1: _infer_wx_metric concatenated URL tokens, camelCase, higher/lower temperature, highs/lows
        d1_cases = (
            ("ev_lower_temp", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "KLGA lower temperature on May 20, 2026", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx_hi_ok, m_wx_lo_rng]),
            ("ev_higher_temp", "Will KLGA lowest temperature on May 20, 2026 be 40°F or lower?", "KLGA higher temperature on May 20, 2026", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx_hi_ok, m_wx_lo_rng]),
            ("ev_lows", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "KLGA lows on May 20, 2026", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx_hi_ok, m_wx_lo_rng]),
            ("ev_highs", "Will KLGA lowest temperature on May 20, 2026 be 40°F or lower?", "KLGA highs on May 20, 2026", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx_hi_ok, m_wx_lo_rng]),
            ("url_lowtemp", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/klga?type=lowtemp", [m_wx_hi_ok, m_wx_lo_rng]),
            ("url_hightemp", "Will KLGA lowest temperature on May 20, 2026 be 40°F or lower?", "", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/klga?type=hightemp", [m_wx_hi_ok, m_wx_lo_rng]),
            ("url_mintemp", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/klga?type=mintemp", [m_wx_hi_ok, m_wx_lo_rng]),
            ("url_maxtemp", "Will KLGA lowest temperature on May 20, 2026 be 40°F or lower?", "", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/klga?type=maxtemp", [m_wx_hi_ok, m_wx_lo_rng]),
            ("url_dailylow", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/klga?view=dailylow", [m_wx_hi_ok, m_wx_lo_rng]),
            ("url_dailymin", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/klga?metric=dailymin", [m_wx_hi_ok, m_wx_lo_rng]),
            ("url_tempmin", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/klga?type=tempmin", [m_wx_hi_ok, m_wx_lo_rng]),
            ("url_tempmax", "Will KLGA lowest temperature on May 20, 2026 be 40°F or lower?", "", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/klga?type=tempmax", [m_wx_hi_ok, m_wx_lo_rng]),
            ("url_camel_lowTemp", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "Resolves per Weather Underground KLGA in ET.", "https://www.wunderground.com/klga?metric=lowTemp", [m_wx_hi_ok, m_wx_lo_rng]),
            ("url_rainamount", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?", "", "Resolves per NWS KLGA precipitation in ET.", "https://www.weather.gov/klga?metric=rainamount", [m_p_ok]),
            ("url_snowamount", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?", "", "Resolves per NWS KLGA precipitation in ET.", "https://www.weather.gov/klga?metric=snowamount", [m_p_ok]),
            ("desc_url_lowtemp", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "Resolves per Weather Underground KLGA in ET. https://wu.com/klga/lowtemp", "https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA", [m_wx_hi_ok, m_wx_lo_rng]),
        )
        for lbl, q, ev_t, d_txt, s_txt, peers in d1_cases:
            mb = _mk_wx45("dls45_wbad", q, ev=ev_t, desc=d_txt, src=s_txt)
            self.assertIsNone(dls.parse_weather_measurable_contract(mb), f"D1_{lbl}")
            for pr in peers:
                opps, _ = dls.detect_family_h_weather_measurable([pr, mb], bks_w)
                self.assertEqual([o for o in opps if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"D1_H_{lbl}")

        # Defect 2: cross-separator unconditioned outcome + attribution/TZ & dangling strike/temp fragments
        for lbl, frag in (
            ("at_dot_yes_bin", "At $85,000. Resolves YES per Binance."),
            ("at_semi_yes_et", "At $85,000; Resolves YES in ET."),
            ("at_dot_yes_settle", "At $85,000. Resolves YES at settlement."),
            ("yes_bin_dot_at", "Resolves YES per Binance. At $85,000."),
            ("dangling_at", "At $85,000."),
            ("dangling_exact", "Exact $85,000."),
            ("dangling_equal", "Equal to $85,000."),
            ("dangling_price_is", "Price is $85,000."),
        ):
            mb = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC close above $85,000 on Nov 30?", desc=f"{desc_bin} {frag}", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
            self.assertIsNone(dls.parse_strike_contract(mb), f"D2_S_{lbl}")
            opps, _ = dls.detect_family_f_price_strike_ladders([m_s_ok_80, mb], bks_s, now_ts=now_s)
            self.assertEqual([o for o in opps if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"D2_F_{lbl}")
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb, m_mb_rng], bks_s, verifier=ver, now_ts=now_s), [], f"D2_MB_{lbl}")

        for lbl, frag in (
            ("at_dot_yes_wu", "At 50°F. Resolves YES per Weather Underground."),
            ("at_semi_yes_et", "At 50°F; Resolves YES in ET."),
            ("at_dot_yes_rec", "At 50°F. Resolves YES as recorded."),
            ("yes_et_dot_at", "Resolves YES in ET. At 50°F."),
            ("dangling_at_50", "At 50°F."),
        ):
            mb = _mk_wx45("dls45_wbad", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", desc=f"Resolves per Weather Underground KLGA in ET. {frag}")
            self.assertIsNone(dls.parse_weather_measurable_contract(mb), f"D2_W_{lbl}")
            for pr in (m_wx_hi_ok, m_wx_lo_rng):
                opps, _ = dls.detect_family_h_weather_measurable([pr, mb], bks_w)
                self.assertEqual([o for o in opps if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"D2_H_{lbl}")

        # Defect 3: Unicode ≤ / ≥ mismatches rejected across Strike & V7_MBKT, consistent ≤ / ≥ accepted
        for lbl, q, gl, ev in (
            ("gte_le_gl", "Will BTC close at least $80,000 on Nov 30?", "≤ $80,000", ""),
            ("lte_ge_gl", "Will BTC close at most $80,000 on Nov 30?", "≥ $80,000", ""),
            ("gte_le_ev", "Will BTC close at least $80,000 on Nov 30?", "", "≤ $80,000"),
        ):
            mb = _dc_replace(
                _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q=q, group_title=gl, desc=desc_bin, neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts),
                event_title=ev or q,
            )
            self.assertIsNone(dls.parse_strike_contract(mb), f"D3_{lbl}")
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb, m_mb_rng], bks_s, verifier=ver, now_ts=now_s), [], f"D3_MB_{lbl}")

        p_le_ok = dls.parse_strike_contract(_mk_canon(mid="dls45_le_ok", q="Will BTC close ≤ $80,000 on Nov 30?", group_title="≤ $80,000", desc=desc_bin, yt="y_le", nt="n_le", end_ts=nov30_end_ts))
        p_ge_ok = dls.parse_strike_contract(_mk_canon(mid="dls45_ge_ok", q="Will BTC close ≥ $80,000 on Nov 30?", group_title="≥ $80,000", desc=desc_bin, yt="y_ge", nt="n_ge", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_le_ok)
        self.assertEqual(p_le_ok.comparator, "LTE")
        self.assertIsNotNone(p_ge_ok)
        self.assertEqual(p_ge_ok.comparator, "GTE")

        # Defect 4: Non-alphanumeric math/approximation operators across all 4 fields in Strike & WX
        for sym in ("!=", "≠", "≈", "~", "<>", "±", "∓", "¬"):
            mb_sq = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q=f"Will BTC close above $80,000 (Price {sym} $80,000) on Nov 30?", desc=desc_bin, yt="ys45_bad", nt="ns45_bad", end_ts=nov30_end_ts)
            mb_sgl = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC close above $80,000 on Nov 30?", group_title=f"Price {sym} $80,000", desc=desc_bin, yt="ys45_bad", nt="ns45_bad", end_ts=nov30_end_ts)
            mb_sd = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC close above $80,000 on Nov 30?", desc=f"{desc_bin} Price {sym} $80,000.", yt="ys45_bad", nt="ns45_bad", end_ts=nov30_end_ts)
            self.assertIsNone(dls.parse_strike_contract(mb_sq), f"D4_SQ_{sym}")
            self.assertIsNone(dls.parse_strike_contract(mb_sgl), f"D4_SGL_{sym}")
            self.assertIsNone(dls.parse_strike_contract(mb_sd), f"D4_SD_{sym}")
            mb_wd = _mk_wx45("dls45_wbad", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", desc=f"Resolves per Weather Underground KLGA in ET. Temp {sym} 50°F.")
            mb_wq = _mk_wx45("dls45_wbad", f"Will KLGA highest temperature on May 20, 2026 be above 50°F (Temp {sym} 50°F)?")
            self.assertIsNone(dls.parse_weather_measurable_contract(mb_wd), f"D4_WD_{sym}")
            self.assertIsNone(dls.parse_weather_measurable_contract(mb_wq), f"D4_WQ_{sym}")

        # Positive controls preserved: desc_bin_close, desc_fdv, <$80k, >$86k, >=$86k, $85,000+, 75°F+, minneapolis, bahrain, KLGA
        desc_bin_close = "Resolves to Yes based on Binance BTC/USDT 1m candle close price at 11:59 PM ET on December 31, 2026."
        desc_fdv = "Resolves Yes based on CoinGecko FDV closing snapshot at 11:59 PM ET on December 31, 2026."
        self.assertIsNotNone(dls.parse_strike_contract(_mk_canon(mid="pos_bc", q="Will Bitcoin price be at least $100,000 on December 31, 2026?", desc=desc_bin_close, src="https://www.binance.com/en/trade/BTC_USDT", yt="ybc", nt="nbc", end_ts=_dt(2026, 12, 31, 23, 59, tzinfo=ny).timestamp())))
        self.assertIsNotNone(dls.parse_strike_contract(_mk_canon(mid="pos_fdv", q="Will MegaChain FDV be at least $900B on December 31, 2026?", desc=desc_fdv, src="https://coingecko.com", yt="yfdv", nt="nfdv", end_ts=_dt(2026, 12, 31, 23, 59, tzinfo=ny).timestamp())))
        self.assertEqual(dls.parse_strike_contract(_mk_canon(mid="pos_lt80", q="Will BTC close below $80,000 on Nov 30?", group_title="<$80,000", desc=desc_bin, yt="ylt80", nt="nlt80", end_ts=nov30_end_ts)).comparator, "LT")
        self.assertEqual(dls.parse_strike_contract(_mk_canon(mid="pos_gt86", q="Will BTC close above $86,000 on Nov 30?", group_title=">$86,000", desc=desc_bin, yt="ygt86", nt="ngt86", end_ts=nov30_end_ts)).comparator, "GT")
        self.assertEqual(dls.parse_strike_contract(_mk_canon(mid="pos_gte86", q="Will BTC close at least $86,000 on Nov 30?", group_title=">=$86,000", desc=desc_bin, yt="ygte86", nt="ngte86", end_ts=nov30_end_ts)).comparator, "GTE")
        self.assertEqual(dls.parse_strike_contract(_mk_canon(mid="pos_plus_s", q="Will BTC close $85,000+ on Nov 30?", group_title="$85,000+", desc=desc_bin, yt="yps", nt="nps", end_ts=nov30_end_ts)).comparator, "GTE")
        self.assertEqual(dls.parse_weather_measurable_contract(_mk_wx45("pos_plus_w", "Will KLGA highest temperature on May 20, 2026 be 75°F+?", gl="75°F+")).comparator, "GTE")
        self.assertEqual(dls.parse_weather_measurable_contract(_mk_wx45("pos_minn", "Will Minneapolis highest temperature on May 20, 2026 be 72°F or higher?", desc="Resolves per Weather Underground Minneapolis in ET.", src="https://www.wunderground.com/history/daily/us/mn/minneapolis/KMSP")).station_or_agency, "KMSP")
        self.assertEqual(dls.parse_weather_measurable_contract(_mk_wx45("pos_bahr", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?", desc="Resolves per NWS KLGA precipitation in ET.", src="https://www.weather.gov/bahrain/klga?metric=precip")).metric_kind, "PRECIPITATION")
        self.assertEqual(dls.parse_weather_measurable_contract(_mk_wx45("pos_hnl", "Will Honolulu highest temperature on May 20, 2026 be 82°F or higher?", desc="Resolves per Weather Underground Honolulu in ET.", src="https://www.wunderground.com/history/daily/us/hi/honolulu/PHNL")).station_or_agency, "PHNL")

        # Iteration 2 Adversarial Challenges 1-6 regressions
        # Challenge 1: underscore metric tokens in non-URL fields
        for lbl, q, gl, ev_t, d_txt, peers in (
            ("ch1_ev_max_temp", "Will KLGA lowest temperature on May 20, 2026 be 70°F or higher?", "", "KLGA max_temp on May 20, 2026", "Resolves per Weather Underground KLGA in ET.", [m_wx_hi_ok]),
            ("ch1_desc_low_temp", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "", "Resolves per Weather Underground KLGA low_temp in ET.", [m_wx_hi_ok]),
            ("ch1_gl_temp_high", "Will KLGA lowest temperature on May 20, 2026 be 70°F or higher?", "temp_high", "", "Resolves per Weather Underground KLGA in ET.", [m_wx_hi_ok]),
            ("ch1_ev_rain_amount", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "", "KLGA rain_amount on May 20, 2026", "Resolves per Weather Underground KLGA in ET.", [m_wx_hi_ok]),
            ("ch1_desc_snow_total", "Will KLGA precipitation on May 20, 2026 be at least 1.0 inches?", "", "", "Resolves per NWS KLGA snow_total in ET.", [m_p_ok]),
        ):
            mb = _mk_wx45("dls45_wbad", q, gl=gl, ev=ev_t, desc=d_txt)
            self.assertIsNone(dls.parse_weather_measurable_contract(mb), lbl)
            for pr in peers:
                opps, _ = dls.detect_family_h_weather_measurable([pr, mb], bks_w)
                self.assertEqual([o for o in opps if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"{lbl}_H")

        # Challenge 2: URLs placed in question / group_item_title / event_title
        for lbl, q, gl, ev_t in (
            ("ch2_url_ev", "Will KLGA highest temperature on May 20, 2026 be 65°F or lower?", "", "KLGA https://wu.com/klga?type=lowtemp on May 20, 2026"),
            ("ch2_url_gl", "Will KLGA highest temperature on May 20, 2026 be 65°F or lower?", "https://wu.com/klga?type=lowtemp", ""),
            ("ch2_url_q", "Will KLGA highest temperature on May 20, 2026 be 65°F or lower (https://wu.com/klga?type=lowtemp)?", "", ""),
        ):
            mb = _mk_wx45("dls45_wbad", q, gl=gl, ev=ev_t)
            self.assertIsNone(dls.parse_weather_measurable_contract(mb), lbl)
            opps, _ = dls.detect_family_h_weather_measurable([m_wx_hi_ok, mb], bks_w)
            self.assertEqual([o for o in opps if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"{lbl}_H")

        # Challenge 3: hiTemp/loTemp/hitemp/lotemp & dual-metric tokens
        for lbl, q, src_u in (
            ("ch3_hiTemp", "Will KLGA lowest temperature on May 20, 2026 be 40°F or lower?", "https://wu.com/klga?metric=hiTemp"),
            ("ch3_loTemp", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "https://wu.com/klga?metric=loTemp"),
            ("ch3_hitemp", "Will KLGA lowest temperature on May 20, 2026 be 40°F or lower?", "https://wu.com/klga?metric=hitemp"),
            ("ch3_lotemp", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "https://wu.com/klga?metric=lotemp"),
            ("ch3_highlow", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "https://wu.com/klga?metric=highlow"),
            ("ch3_lowhigh", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "https://wu.com/klga?metric=lowhigh"),
            ("ch3_minmax", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "https://wu.com/klga?metric=minmax"),
            ("ch3_maxmin", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "https://wu.com/klga?metric=maxmin"),
            ("ch3_highsandlows", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "https://wu.com/klga?metric=highsandlows"),
        ):
            self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx45("dls45_wbad", q, src=src_u)), lbl)

        # Challenge 4: stray '+' & unlisted Unicode math/approx/ineq/superscript operators
        mb_plus_gl = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC close above $85,000 on Nov 30?", group_title="Price + $85,000", desc=desc_bin, neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
        self.assertIsNone(dls.parse_strike_contract(mb_plus_gl), "ch4_gl_plus")
        self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_plus_gl, m_mb_rng], bks_s, verifier=ver, now_ts=now_s), [], "ch4_gl_plus_mb")
        for sym in ("\u223c", "\u2244", "\u2249", "\u2266", "\u226e", "\u2030", "\u221a", "\u221e"):
            mb_us = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC close above $85,000 on Nov 30?", group_title=f"Price {sym} $85,000", desc=desc_bin, yt="ys45_bad", nt="ns45_bad", end_ts=nov30_end_ts)
            self.assertIsNone(dls.parse_strike_contract(mb_us), f"ch4_s_{ord(sym):x}")
            mb_uw = _mk_wx45("dls45_wbad", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", gl=f"Temp {sym} 50°F")
            self.assertIsNone(dls.parse_weather_measurable_contract(mb_uw), f"ch4_w_{ord(sym):x}")
        self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid="dls45_bad", q="Will BTC close above $85,000 on Nov 30?", desc=f"{desc_bin} Price\u00b2.", yt="ys45_bad", nt="ns45_bad", end_ts=nov30_end_ts)), "ch4_sup2")

        # Challenge 5: extended _DLS_ATTR_TZ_PREP_RE (`with`, `through`, `thru`, `using`, `only in`, etc.) while keeping `only if`
        for lbl, tail_frag in (
            ("ch5_with", "Resolves YES with Binance."),
            ("ch5_only_in", "Resolves YES only in ET."),
            ("ch5_through", "Resolves YES through Binance."),
            ("ch5_thru", "Resolves YES thru Binance."),
            ("ch5_using", "Resolves YES using Binance."),
        ):
            mb_c5 = _mk_canon(mid="dls45_bad", q="Will BTC close strictly above $85,000 on Nov 30?", desc=f"{desc_bin} $85,000 or higher. {tail_frag}", yt="ys45_bad", nt="ns45_bad", end_ts=nov30_end_ts)
            self.assertIsNone(dls.parse_strike_contract(mb_c5), lbl)
        self.assertFalse(dls._is_unconditioned_outcome_fragment_dls("Resolves YES only if BTC closes above $85,000."))
        self.assertFalse(dls._is_unconditioned_outcome_fragment_dls("Resolves YES only when BTC closes above $85,000."))
        pos_if = dls.parse_strike_contract(_mk_canon(mid="pos_if", q="Will BTC close strictly above $85,000 on Nov 30?", desc=f"{desc_bin} Resolves YES if BTC closes strictly above $85,000.", yt="yoi", nt="noi", end_ts=nov30_end_ts))
        self.assertIsNotNone(pos_if)
        self.assertEqual(pos_if.comparator, "GT")

        # Challenge 6: contradictory RANGE boundary inclusivity
        self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid="ch6_hi", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=f"{desc_bin} $80,000 \u2264 price < $85,000. Upper bound inclusive.", yt="ych6h", nt="nch6h", end_ts=nov30_end_ts)), "ch6_hi")
        self.assertIsNone(dls.parse_strike_contract(_mk_canon(mid="ch6_lo", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=f"{desc_bin} $80,000 < price \u2264 $85,000. Lower bound inclusive.", yt="ych6l", nt="nch6l", end_ts=nov30_end_ts)), "ch6_lo")
        for lbl_c6, c6_tail in (
            ("ch6_at_most", "$80,000 <= price < $85,000. At most $85,000."),
            ("ch6_le_words", "$80,000 <= price < $85,000. Less than or equal to $85,000."),
            ("ch6_or_less", "$80,000 <= price < $85,000. $85,000 or less."),
            ("ch6_upper_excl_at_most", "Upper bound is exclusive. At most $85,000."),
            ("ch6_both_incl", "$80,000 \u2264 price < $85,000. Both endpoints inclusive."),
            ("ch6_at_least", "$80,000 < price <= $85,000. At least $80,000."),
            ("ch6_ge_words", "$80,000 < price <= $85,000. Greater than or equal to $80,000."),
            ("ch6_lo_excl_at_least", "Lower bound is exclusive. At least $80,000."),
            ("ch6_lo_both_incl", "$80,000 < price \u2264 $85,000. Both inclusive."),
        ):
            self.assertIsNone(
                dls.parse_strike_contract(_mk_canon(mid=f"{lbl_c6}", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=f"{desc_bin} {c6_tail}", yt=f"y_{lbl_c6}", nt=f"n_{lbl_c6}", end_ts=nov30_end_ts)),
                lbl_c6,
            )
        pos_rng_lo = dls.parse_strike_contract(_mk_canon(mid="pos_rng_lo", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=f"{desc_bin} $80,000 \u2264 price < $85,000. Lower bound inclusive.", yt="yprl", nt="nprl", end_ts=nov30_end_ts))
        self.assertIsNotNone(pos_rng_lo)
        self.assertTrue(pos_rng_lo.lower_inclusive)
        self.assertFalse(pos_rng_lo.upper_inclusive)

        # Iteration 4 regressions (Challenger 1 + Reviewer 2): all 4 reproduced DLS bypasses + V7_MBKT [] + positive controls
        m_gt85_mb = _mk_canon(mid="dls45_gt85_mb", event_id="ev_dls45_s", q="Will BTC close strictly above $85,000 on Nov 30?", desc=desc_bin, neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_80", nt="ns45_80", fee_bps=0.0, end_ts=nov30_end_ts)
        for lbl_c6_i4, c6_i4_tail in (
            ("c6_comma_or_less", "$80,000 <= price < $85,000. $85,000, or less."),
            ("c6_or_lower", "$80,000 <= price < $85,000. $85,000 or lower."),
            ("c6_or_below", "$80,000 <= price < $85,000. $85,000 or below."),
            ("c6_at_or_below", "$80,000 <= price < $85,000. At or below $85,000."),
            ("c6_eq_or_below", "$80,000 <= price < $85,000. Equal to or below $85,000."),
            ("c6_lower_eq_to", "$80,000 <= price < $85,000. Lower than or equal to $85,000."),
            ("c6_incl_of_both", "$80,000 <= price < $85,000. Inclusive of both."),
            ("c6_incl_of_both_ep", "$80,000 <= price < $85,000. Inclusive of both endpoints."),
            ("c6_zwsp_at_most", "$80,000 <= price < $85,000. At most \u200b$85,000."),
            ("c6_lo_comma_or_more", "$80,000 < price <= $85,000. $80,000, or more."),
            ("c6_lo_or_higher", "$80,000 < price <= $85,000. $80,000 or higher."),
            ("c6_lo_or_above", "$80,000 < price <= $85,000. $80,000 or above."),
            ("c6_lo_or_greater", "$80,000 < price <= $85,000. $80,000 or greater."),
            ("c6_lo_at_or_above", "$80,000 < price <= $85,000. At or above $80,000."),
            ("c6_lo_eq_or_above", "$80,000 < price <= $85,000. Equal to or above $80,000."),
            ("c6_lo_higher_eq_to", "$80,000 < price <= $85,000. Higher than or equal to $80,000."),
            ("c6_lo_incl_of_both", "$80,000 < price <= $85,000. Inclusive of both."),
        ):
            mb_c6_i4 = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=f"{desc_bin} {c6_i4_tail}", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
            self.assertIsNone(dls.parse_strike_contract(mb_c6_i4), lbl_c6_i4)
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_c6_i4, m_gt85_mb], bks_s, verifier=ver, now_ts=now_s), [], f"{lbl_c6_i4}_mb")

        pos_t30_i4 = dls.parse_strike_contract(_mk_canon(mid="pos_t30_i4", q="Will BTC be between $80k and $85k on Nov 30?", desc=f"{desc_bin} Inclusive of 80k, less than 85k (inclusive).", yt="yp30i4", nt="np30i4", end_ts=nov30_end_ts))
        self.assertIsNotNone(pos_t30_i4, "pos_t30_i4")
        self.assertEqual((pos_t30_i4.comparator, pos_t30_i4.lower_inclusive, pos_t30_i4.upper_inclusive), ("RANGE", True, False), "pos_t30_i4_bounds")

        # Defect 1 unit-suffix URL metric tokens (`lowtempf`, `tminf`, `hightempf`, `tmaxc`)
        for lbl_u1, q_u1, src_u1 in (
            ("d1_url_lowtempf", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "https://www.wunderground.com/klga?metric=lowtempf"),
            ("d1_url_tminf", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "https://www.wunderground.com/klga?metric=tminf"),
            ("d1_url_hightempf", "Will KLGA lowest temperature on May 20, 2026 be 40°F or lower?", "https://www.wunderground.com/klga?metric=hightempf"),
            ("d1_url_tmaxc", "Will KLGA lowest temperature on May 20, 2026 be 5°C or lower?", "https://www.wunderground.com/klga?metric=tmaxc"),
        ):
            mb_u1 = _mk_wx45("dls45_wbad", q_u1, src=src_u1)
            self.assertIsNone(dls.parse_weather_measurable_contract(mb_u1), lbl_u1)

        # Defect 2 parenthesized/bracketed attribution in unconditioned outcome fragments (`Resolves YES (per Binance).`)
        self.assertTrue(dls._is_unconditioned_outcome_fragment_dls("Resolves YES (per Binance)"))
        mb_d2_paren = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC close strictly above $85,000 on Nov 30?", desc=f"{desc_bin} $85,000 or higher. Resolves YES (per Binance).", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
        self.assertIsNone(dls.parse_strike_contract(mb_d2_paren), "d2_paren_per_bin")
        self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_d2_paren, m_mb_rng], bks_s, verifier=ver, now_ts=now_s), [], "d2_paren_per_bin_mb")

        # Defect 3 Unicode `≥` / `≤` inside `_has_boundary_excl_or_neg` (`Strictly ≥ $80,000.` on `at least $80,000`)
        mb_d3_ge = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC close at least $80,000 on Nov 30?", desc=f"{desc_bin} Strictly \u2265 $80,000.", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
        mb_d3_le = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC close at most $80,000 on Nov 30?", desc=f"{desc_bin} Strictly \u2264 $80,000.", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
        self.assertIsNone(dls.parse_strike_contract(mb_d3_ge), "d3_desc_strict_unicode_ge")
        self.assertIsNone(dls.parse_strike_contract(mb_d3_le), "d3_desc_strict_unicode_le")
        self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_d3_ge, m_mb_rng], bks_s, verifier=ver, now_ts=now_s), [], "d3_desc_strict_unicode_ge_mb")
        self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_d3_le, m_mb_rng], bks_s, verifier=ver, now_ts=now_s), [], "d3_desc_strict_unicode_le_mb")

        # Iteration 5 regressions (Challenger 3): all 8 residual edge cases + negative/positive controls
        for lbl_c6_i5, c6_i5_tail in (
            ("adv_c6_upper_colon_incl", "$80,000 <= price < $85,000. Upper bound: inclusive."),
            ("adv_c6_85k_or_under", "$80,000 <= price < $85,000. $85,000 or under."),
            ("adv_c6_lower_colon_incl", "$80,000 < price <= $85,000. Lower bound: inclusive."),
            ("adv_c6_80k_or_over", "$80,000 < price <= $85,000. $80,000 or over."),
        ):
            mb_c6_i5 = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=f"{desc_bin} {c6_i5_tail}", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
            self.assertIsNone(dls.parse_strike_contract(mb_c6_i5), lbl_c6_i5)
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_c6_i5, m_gt85_mb], bks_s, verifier=ver, now_ts=now_s), [], f"{lbl_c6_i5}_mb")

        for lbl_u5, q_u5, src_u5 in (
            ("adv_d1_lowesttempf", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", "https://www.wunderground.com/klga?metric=lowesttempf"),
            ("adv_d1_highesttempf", "Will KLGA lowest temperature on May 20, 2026 be 40°F or higher?", "https://www.wunderground.com/klga?metric=highesttempf"),
            ("adv_d1_lowesttempc", "Will KLGA highest temperature on May 20, 2026 be 15°C or lower?", "https://www.wunderground.com/klga?metric=lowesttempc"),
            ("adv_d1_highesttempc", "Will KLGA lowest temperature on May 20, 2026 be 5°C or higher?", "https://www.wunderground.com/klga?metric=highesttempc"),
        ):
            self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx45("dls45_wbad", q_u5, src=src_u5)), lbl_u5)

        self.assertTrue(dls._is_unconditioned_outcome_fragment_dls("Resolves YES (per Binance) in ET."))
        self.assertTrue(dls._is_unconditioned_outcome_fragment_dls("Resolves YES (per Binance) (in ET)."))
        self.assertFalse(dls._is_unconditioned_outcome_fragment_dls("Resolves YES (if > $85,000) in ET."))
        for lbl_d2_i5, frag_d2_i5 in (
            ("adv_d2_paren_then_tz", "Resolves YES (per Binance) in ET."),
            ("adv_d2_multi_paren", "Resolves YES (per Binance) (in ET)."),
        ):
            mb_d2_i5 = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC close strictly above $85,000 on Nov 30?", desc=f"{desc_bin} $85,000 or higher. {frag_d2_i5}", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
            self.assertIsNone(dls.parse_strike_contract(mb_d2_i5), lbl_d2_i5)
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_d2_i5, m_mb_rng], bks_s, verifier=ver, now_ts=now_s), [], f"{lbl_d2_i5}_mb")

        mb_d3_ge_slant = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC close at least $80,000 on Nov 30?", desc=f"{desc_bin} Strictly \u2a7e $80,000.", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
        mb_d3_le_slant = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC close at most $80,000 on Nov 30?", desc=f"{desc_bin} Strictly \u2a7d $80,000.", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
        self.assertIsNone(dls.parse_strike_contract(mb_d3_ge_slant), "adv_d3_ge_slant")
        self.assertIsNone(dls.parse_strike_contract(mb_d3_le_slant), "adv_d3_le_slant")
        self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_d3_ge_slant, m_mb_rng], bks_s, verifier=ver, now_ts=now_s), [], "adv_d3_ge_slant_mb")
        self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_d3_le_slant, m_mb_rng], bks_s, verifier=ver, now_ts=now_s), [], "adv_d3_le_slant_mb")

        # Iteration 6 regressions (Challenger 1): Unicode normalization, Challenge 6 RANGE bypasses, unconditioned at-thresholds, WX dailyhighest/dailylowest & slugs
        # 1. Slanted/double-bar Unicode & \u2a00-\u2aff TPW across group_item_title, event_title, description in Strike & WX + Family F/H downstream
        for lbl_u6, q_u6, gl_u6, ev_u6 in (
            ("i6_s_gl_slant_le_above", "Will BTC close above $85,000 on Nov 30?", "\u2a7d $85,000", ""),
            ("i6_s_gl_slant_ge_strict", "Will BTC close strictly above $85,000 on Nov 30?", "\u2a7e $85,000", ""),
            ("i6_s_gl_slant_ge_below", "Will BTC close below $85,000 on Nov 30?", "\u2a7e $85,000", ""),
            ("i6_s_ev_slant_le_above", "Will BTC close above $85,000 on Nov 30?", "", "\u2a7d $85,000"),
            ("i6_s_gl_2a85_above", "Will BTC close above $85,000 on Nov 30?", "\u2a85 $85,000", ""),
        ):
            mb_u6 = _dc_replace(
                _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q=q_u6, group_title=gl_u6, desc=desc_bin, neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts),
                event_title=ev_u6 or q_u6,
            )
            self.assertIsNone(dls.parse_strike_contract(mb_u6), lbl_u6)
            opps_f6, _ = dls.detect_family_f_price_strike_ladders([m_s_ok_80, mb_u6], bks_s, now_ts=now_s)
            self.assertEqual([o for o in opps_f6 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"{lbl_u6}_F")
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_u6, m_mb_rng], bks_s, verifier=ver, now_ts=now_s), [], f"{lbl_u6}_MB")

        for lbl_wu6, q_wu6, gl_wu6 in (
            ("i6_w_gl_slant_le_above", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "\u2a7d 50°F"),
            ("i6_w_gl_slant_ge_strict", "Will KLGA highest temperature on May 20, 2026 be strictly above 50°F?", "\u2a7e 50°F"),
            ("i6_w_gl_2a85_above", "Will KLGA highest temperature on May 20, 2026 be above 50°F?", "\u2a85 50°F"),
        ):
            mb_wu6 = _mk_wx45("dls45_wbad", q_wu6, gl=gl_wu6)
            self.assertIsNone(dls.parse_weather_measurable_contract(mb_wu6), lbl_wu6)
            opps_h6, _ = dls.detect_family_h_weather_measurable([m_wx_hi_ok, mb_wu6], bks_w)
            self.assertEqual([o for o in opps_h6 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"{lbl_wu6}_H")

        p_s_slant_ok = dls.parse_strike_contract(_mk_canon(mid="i6_s_ok", q="Will BTC close \u2a7e $85,000 on Nov 30?", group_title="\u2a7e $85,000", desc=desc_bin, yt="yi6s", nt="ni6s", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_s_slant_ok)
        self.assertEqual(p_s_slant_ok.comparator, "GTE")
        p_w_slant_ok = dls.parse_weather_measurable_contract(_mk_wx45("i6_w_ok", "Will KLGA highest temperature on May 20, 2026 be \u2a7e 50°F?", gl="\u2a7e 50°F"))
        self.assertIsNotNone(p_w_slant_ok)
        self.assertEqual(p_w_slant_ok.comparator, "GTE")

        # 2. Challenge 6 RANGE contradiction bypasses (`(...)`, `-`, `and under/below/above/over`)
        for lbl_c6_i6, c6_i6_tail in (
            ("i6_c6_upper_paren_incl", "$80,000 <= price < $85,000. Upper bound (inclusive)."),
            ("i6_c6_upper_hyphen_incl", "$80,000 <= price < $85,000. Upper bound - inclusive."),
            ("i6_c6_85k_and_under", "$80,000 <= price < $85,000. $85,000 and under."),
            ("i6_c6_85k_and_below", "$80,000 <= price < $85,000. $85,000 and below."),
            ("i6_c6_lower_paren_incl", "$80,000 < price <= $85,000. Lower bound (inclusive)."),
            ("i6_c6_lower_hyphen_incl", "$80,000 < price <= $85,000. Lower bound - inclusive."),
            ("i6_c6_80k_and_above", "$80,000 < price <= $85,000. $80,000 and above."),
            ("i6_c6_80k_and_over", "$80,000 < price <= $85,000. $80,000 and over."),
        ):
            mb_c6_i6 = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=f"{desc_bin} {c6_i6_tail}", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
            self.assertIsNone(dls.parse_strike_contract(mb_c6_i6), lbl_c6_i6)
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_c6_i6, m_gt85_mb], bks_s, verifier=ver, now_ts=now_s), [], f"{lbl_c6_i6}_mb")
        p_rng_paren_excl = dls.parse_strike_contract(_mk_canon(mid="i6_rng_ok", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=f"{desc_bin} $80,000 <= price < $85,000. Upper bound (exclusive).", yt="yi6r", nt="ni6r", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_rng_paren_excl)
        self.assertEqual((p_rng_paren_excl.comparator, p_rng_paren_excl.lower_inclusive, p_rng_paren_excl.upper_inclusive), ("RANGE", True, False))

        # 3. _is_unconditioned_outcome_fragment_dls threshold/numeric rejection vs clock-time preservation
        for bad_frag_i6 in (
            "Resolves YES (at \u2a7e 85000) in ET.",
            "Resolves YES (at \u2a7d 85000) in ET.",
            "Resolves YES (at 85,000) in ET.",
            "Resolves YES (at 85000) in ET.",
            "Resolves YES (at $85000) in ET.",
        ):
            self.assertFalse(dls._is_unconditioned_outcome_fragment_dls(bad_frag_i6), bad_frag_i6)
        for ok_frag_i6 in (
            "Resolves YES (per Binance) (in ET) (at 12:00 PM ET).",
            "Resolves YES (per Binance) in ET.",
            "Resolves YES (at 12:00 PM ET).",
        ):
            self.assertTrue(dls._is_unconditioned_outcome_fragment_dls(ok_frag_i6), ok_frag_i6)

        # 4. WX URL & slug compound metric tokens (`dailylowest` / `dailyhighest` / `market_slug` / `event_slug`)
        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx45("dls45_wbad", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?", src="https://www.wunderground.com/klga?metric=dailylowest")), "i6_url_dailylowest")
        self.assertIsNone(dls.parse_weather_measurable_contract(_mk_wx45("dls45_wbad", "Will KLGA lowest temperature on May 20, 2026 be 40°F or higher?", src="https://www.wunderground.com/klga?metric=dailyhighest")), "i6_url_dailyhighest")
        self.assertIsNone(dls.parse_weather_measurable_contract(_dc_replace(_mk_wx45("dls45_wbad", "Will KLGA highest temperature on May 20, 2026 be 55°F or lower?"), market_slug="klga-lowesttempf-may-20")), "i6_mslug_lowesttempf")
        self.assertIsNone(dls.parse_weather_measurable_contract(_dc_replace(_mk_wx45("dls45_wbad", "Will KLGA lowest temperature on May 20, 2026 be 40°F or higher?"), event_slug="klga-dailyhighesttempf-may-20")), "i6_eslug_dailyhighesttempf")

        # Iteration 7 regressions (Challenger 3 + Challenger 4): RANGE separators/`included`/prefix-adj, unit-suffixed WX tokens + 5min/15min URLs, non-at threshold numerics
        m_f7_ge80 = _mk_canon(mid="dls45_f7_ge80", event_id="ev_dls45_s", q="Will BTC close $80,000 or higher on Nov 30?", desc=desc_bin, neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_80", nt="ns45_80", fee_bps=0.0, end_ts=nov30_end_ts)
        m_f7_ge85 = _mk_canon(mid="dls45_f7_ge85", event_id="ev_dls45_s", q="Will BTC close $85,000 or higher on Nov 30?", desc=desc_bin, neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_90", nt="ns45_90", fee_bps=0.0, end_ts=nov30_end_ts)
        bks_f7 = {
            "ys45_80": _mk_book("ys45_80", "dls45_f7_ge80", [(0.65, 60.0)], now_ts=now_s), "ns45_80": _mk_book("ns45_80", "dls45_f7_ge80", [(0.40, 60.0)], now_ts=now_s),
            "ys45_90": _mk_book("ys45_90", "dls45_f7_ge85", [(0.60, 60.0)], now_ts=now_s), "ns45_90": _mk_book("ns45_90", "dls45_f7_ge85", [(0.45, 60.0)], now_ts=now_s),
            "ys45_bad": _mk_book("ys45_bad", "dls45_bad", [(0.65, 60.0)], now_ts=now_s), "ns45_bad": _mk_book("ns45_bad", "dls45_bad", [(0.40, 60.0)], now_ts=now_s),
        }
        for lbl_i7_u, c6_i7_u in (
            ("i7_upper_brack_incl", "$80,000 <= price < $85,000. Upper bound [inclusive]."),
            ("i7_upper_comma_incl", "$80,000 <= price < $85,000. Upper bound, inclusive."),
            ("i7_upper_semi_incl", "$80,000 <= price < $85,000. Upper bound; inclusive."),
            ("i7_upper_included", "$80,000 <= price < $85,000. Upper bound included."),
            ("i7_incl_upper_bound", "$80,000 <= price < $85,000. Inclusive upper bound."),
            ("i7_paren_upper_comma_incl", "$80,000 <= price < $85,000 (upper bound, inclusive)."),
        ):
            mb_i7 = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=f"{desc_bin} {c6_i7_u}", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
            self.assertIsNone(dls.parse_strike_contract(mb_i7), lbl_i7_u)
            opps_f7, _ = dls.detect_family_f_price_strike_ladders([m_f7_ge80, mb_i7, m_f7_ge85], bks_f7, now_ts=now_s)
            self.assertEqual([o for o in opps_f7 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"{lbl_i7_u}_F")
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_i7, m_gt85_mb], bks_f7, verifier=ver, now_ts=now_s), [], f"{lbl_i7_u}_MB")

        for lbl_i7_l, c6_i7_l in (
            ("i7_lower_brack_incl", "$80,000 < price <= $85,000. Lower bound [inclusive]."),
            ("i7_lower_comma_incl", "$80,000 < price <= $85,000. Lower bound, inclusive."),
            ("i7_lower_semi_incl", "$80,000 < price <= $85,000. Lower bound; inclusive."),
            ("i7_lower_included", "$80,000 < price <= $85,000. Lower bound included."),
            ("i7_incl_lower_bound", "$80,000 < price <= $85,000. Inclusive lower bound."),
            ("i7_paren_lower_comma_incl", "$80,000 < price <= $85,000 (lower bound, inclusive)."),
        ):
            mb_i7_l = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=f"{desc_bin} {c6_i7_l}", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
            self.assertIsNone(dls.parse_strike_contract(mb_i7_l), lbl_i7_l)

        for lbl_i7_pe, pe_tail in (
            ("i7_pos_comma_excl", "Upper bound, exclusive."),
            ("i7_pos_brack_excl", "Upper bound [exclusive]."),
            ("i7_pos_pref_excl", "Exclusive upper bound."),
            ("i7_pos_paren_excl", "Upper bound (exclusive)."),
            ("i7_pos_not_incl_pref", "Not included upper bound."),
        ):
            p_i7_e = dls.parse_strike_contract(_mk_canon(mid=lbl_i7_pe, q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=f"{desc_bin} $80,000 <= price < $85,000. {pe_tail}", yt="yi7", nt="ni7", end_ts=nov30_end_ts))
            self.assertIsNotNone(p_i7_e, lbl_i7_pe)
            self.assertEqual((p_i7_e.comparator, p_i7_e.lower_inclusive, p_i7_e.upper_inclusive), ("RANGE", True, False), lbl_i7_pe)

        # Compact unit-suffixed weather polarity tokens (`lowf`/`lowestf`/`minf`/`highf`/`highestf`/`maxf` + `c` variants) + `5min`/`15min` URL safety
        m_wx7_hi65 = _dc_replace(_mk_wx45("wx45_hi65", "Will KLGA highest temperature on May 20, 2026 be 65°F or higher?"), market_slug="klga-highesttempf-65f-may-20", yes_token_id="yw45_hi", no_token_id="nw45_hi")
        for wx_tok in ("lowf", "lowestf", "minf", "lowc", "lowestc", "minc"):
            mb_w7 = _dc_replace(_mk_wx45("dls45_wbad", "Will KLGA highest temperature on May 20, 2026 be 75°F or higher?"), market_slug=f"klga-{wx_tok}-75f-may-20")
            self.assertIsNone(dls.parse_weather_measurable_contract(mb_w7), f"i7_wx_hi_{wx_tok}")
            opps_h7, _ = dls.detect_family_h_weather_measurable([m_wx7_hi65, mb_w7], bks_w)
            self.assertEqual([o for o in opps_h7 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"i7_wx_hi_{wx_tok}_H")
        for wx_tok in ("highf", "highestf", "maxf", "highc", "highestc", "maxc"):
            mb_w7l = _dc_replace(_mk_wx45("dls45_wbad", "Will KLGA lowest temperature on May 20, 2026 be 45°F or lower?"), market_slug=f"klga-{wx_tok}-45f-may-20")
            self.assertIsNone(dls.parse_weather_measurable_contract(mb_w7l), f"i7_wx_lo_{wx_tok}")
        self.assertIsNotNone(dls.parse_weather_measurable_contract(_mk_wx45("wx7_5m", "Will KLGA highest temperature on May 20, 2026 be 75°F or higher?", src="https://www.wunderground.com/klga/observations/5min")))
        self.assertIsNotNone(dls.parse_weather_measurable_contract(_mk_wx45("wx7_15m", "Will KLGA highest temperature on May 20, 2026 be 75°F or higher?", desc="Resolves per Weather Underground KLGA in ET. https://wu.com/klga?step=15min")))

        # _DLS_OUTCOME_COND_OR_THRESH_RE non-at threshold numerics vs date/time/timeframe positive controls
        for bad_frag_i7 in (
            "Resolves YES (for 85000) in ET.",
            "Resolves YES (on 85000) in ET.",
            "Resolves YES (per Binance, 85000) in ET.",
            "Resolves YES (at 85k) in ET.",
            "Resolves YES (with 85000).",
        ):
            self.assertFalse(dls._is_unconditioned_outcome_fragment_dls(bad_frag_i7), bad_frag_i7)
        for ok_frag_i7 in (
            "Resolves YES (on Nov 30, 2026) in ET.",
            "Resolves YES (on 2026-11-30) in ET.",
            "Resolves YES (for 12:00 PM ET).",
            "Resolves YES (at 12:00 PM ET).",
            "Resolves YES (at 4.00 PM ET).",
            "Resolves YES (per Binance 1m candle).",
            "Resolves YES (per Binance) in ET.",
        ):
            self.assertTrue(dls._is_unconditioned_outcome_fragment_dls(ok_frag_i7), ok_frag_i7)

        # Iteration 8 regressions: Fail-Closed Residual Stem Rejection (12 challenger_5 + 2 reviewer_6 RANGE bypasses + unseen stems + single-strike leaks + all positive controls + L1105 2026.5)
        for lbl_i8, c6_i8_tail in (
            # 12 challenger_5 bypasses
            ("i8_c5_colon_paren_incl", "$80,000 <= price < $85,000. Upper bound: (inclusive)."),
            ("i8_c5_comma_paren_incl", "$80,000 <= price < $85,000. Upper bound, (inclusive)."),
            ("i8_c5_semi_paren_incl", "$80,000 <= price < $85,000. Upper bound; (inclusive)."),
            ("i8_c5_colon_brack_incl", "$80,000 <= price < $85,000. Upper bound: [inclusive]."),
            ("i8_c5_comma_brack_incl", "$80,000 <= price < $85,000. Upper bound, [inclusive]."),
            ("i8_c5_semi_brack_incl", "$80,000 <= price < $85,000. Upper bound; [inclusive]."),
            ("i8_c5_both_ul_are_incl", "$80,000 <= price < $85,000. Both upper and lower bounds are inclusive."),
            ("i8_c5_ul_bounds_incl", "$80,000 <= price < $85,000. Upper and lower bounds inclusive."),
            ("i8_c5_incl_of_ul_bounds", "$80,000 <= price < $85,000. Inclusive of upper and lower bounds."),
            ("i8_c5_will_be_incl", "$80,000 <= price < $85,000. Upper bound will be inclusive."),
            ("i8_c5_remains_incl", "$80,000 <= price < $85,000. Upper bound remains inclusive."),
            ("i8_c5_colon_prefix_incl", "$80,000 <= price < $85,000. Inclusive: upper bound."),
            # 2 reviewer_6 bypasses (+ hyphen-bracket)
            ("i8_r6_ul_are_incl", "$80,000 <= price < $85,000. Upper and lower bounds are inclusive."),
            ("i8_r6_u_amp_l_are_incl", "$80,000 <= price < $85,000. Upper & lower bounds are inclusive."),
            ("i8_r6_hyphen_brack_incl", "$80,000 <= price < $85,000. Upper bound - [inclusive]."),
            # Unseen Challenge 6 stems
            ("i8_unseen_not_excl", "$80,000 <= price < $85,000. Upper bound is not exclusive."),
            ("i8_unseen_ep_eq_incl", "$80,000 <= price < $85,000. Upper endpoint = included."),
            ("i8_unseen_range_bounds_incl", "$80,000 <= price < $85,000. Range bounds inclusive."),
            ("i8_unseen_counts_as_incl", "$80,000 <= price < $85,000. Upper bound counts as inclusive."),
            ("i8_unseen_lo_not_excl", "$80,000 < price <= $85,000. Lower bound is not exclusive."),
        ):
            mb_i8 = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q="Will BTC be between $80,000 and $85,000 on Nov 30?", group_title="$80,000-$85,000", desc=f"{desc_bin} {c6_i8_tail}", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
            self.assertIsNone(dls.parse_strike_contract(mb_i8), lbl_i8)
            opps_f8, _ = dls.detect_family_f_price_strike_ladders([m_f7_ge80, mb_i8, m_f7_ge85], bks_f7, now_ts=now_s)
            self.assertEqual([o for o in opps_f8 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"{lbl_i8}_F")
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_i8, m_gt85_mb], bks_f7, verifier=ver, now_ts=now_s), [], f"{lbl_i8}_MB")

        # Single-strike residual stem leaks (GT / LT / GTE)
        for lbl_ss8, q_ss8, tail_ss8 in (
            ("i8_ss_gt_lo_incl", "Will BTC close above $85,000 on Nov 30?", "Lower bound is included."),
            ("i8_ss_gt_ub_incl", "Will BTC close above $85,000 on Nov 30?", "Upper bound is included."),
            ("i8_ss_lt_lo_incl", "Will BTC close below $85,000 on Nov 30?", "Lower bound is included."),
            ("i8_ss_gte_ub_incl", "Will BTC close $85,000 or higher on Nov 30?", "Upper bound is inclusive."),
            ("i8_ss_gte_ep_incl", "Will BTC close $85,000 or higher on Nov 30?", "Endpoint is inclusive."),
        ):
            mb_ss8 = _mk_canon(mid="dls45_bad", event_id="ev_dls45_s", q=q_ss8, desc=f"{desc_bin} {tail_ss8}", neg_risk=True, nr_gid="nr_dls45_s", yt="ys45_bad", nt="ns45_bad", fee_bps=0.0, end_ts=nov30_end_ts)
            self.assertIsNone(dls.parse_strike_contract(mb_ss8), lbl_ss8)
            opps_fss8, _ = dls.detect_family_f_price_strike_ladders([m_f7_ge80, mb_ss8], bks_f7, now_ts=now_s)
            self.assertEqual([o for o in opps_fss8 if o.proof.opportunity_class in ("CLASS_A", "CLASS_B")], [], f"{lbl_ss8}_F")
            self.assertEqual(v7m.detect_m_bucket_interval_partition_arbs([mb_ss8, m_mb_rng], {**bks_s, **bks_f7}, verifier=ver, now_ts=now_s), [], f"{lbl_ss8}_MB")

        # Positive controls: all canonical RANGE forms + FED_RATE alias + 3 single-strike forms + L1105 2026.5/2026-11-30
        for lbl_p8, q_p8, gl_p8, desc_p8, exp_bounds in (
            ("pos8_colon_paren_excl", "Will BTC be between $80,000 and $85,000 on Nov 30?", "$80,000-$85,000", f"{desc_bin} $80,000 <= price < $85,000. Upper bound: (exclusive).", (True, False)),
            ("pos8_colon_brack_excl", "Will BTC be between $80,000 and $85,000 on Nov 30?", "$80,000-$85,000", f"{desc_bin} $80,000 <= price < $85,000. Upper bound: [exclusive].", (True, False)),
            ("pos8_comma_paren_excl", "Will BTC be between $80,000 and $85,000 on Nov 30?", "$80,000-$85,000", f"{desc_bin} $80,000 <= price < $85,000. Upper bound, (exclusive).", (True, False)),
            ("pos8_upper_not_incl", "Will BTC be between $80,000 and $85,000 on Nov 30?", "$80,000-$85,000", f"{desc_bin} $80,000 <= price < $85,000. Upper bound is not inclusive.", (True, False)),
            ("pos8_not_included_upper", "Will BTC be between $80,000 and $85,000 on Nov 30?", "$80,000-$85,000", f"{desc_bin} $80,000 <= price < $85,000. Not included upper bound.", (True, False)),
            ("pos8_t30_i4", "Will BTC be between $80k and $85k on Nov 30?", "", f"{desc_bin} Inclusive of 80k, less than 85k (inclusive).", (True, False)),
            ("pos8_e2e_1369", "Will BTC be between $84,000 and $86,000 on Nov 30?", "$84,000-$86,000", "Resolves based on Binance BTCUSDT 1m candle close closing price; upper bound strictly less than $86,000 [L, U).", (True, False)),
            ("pos8_e2e_1400", "Will BTC be between $84,000 and $86,000 on Nov 30?", "$84,000-$86,000", "Resolves based on Binance BTCUSDT 1m candle close closing price. Inclusive of both endpoints.", (True, True)),
            ("pos8_det_423", "Will BTC close between $90,000 and $99,000 on Dec 31, 2026?", "", "Resolves Yes if Binance BTC/USDT close at 12:00 PM ET on Dec 31, 2026 is between $90,000 and $99,000 inclusive.", (True, True)),
            ("pos8_det_872", "Will BTC close between $90,000 and $100,000 on Dec 31, 2026?", "", "Resolves Yes if Coinbase BTC/USD official close at 12:00 PM ET on Dec 31, 2026 is inclusive.", (True, True)),
            ("pos8_lo_incl_hi_excl", "Will BTC be between $80,000 and $85,000 on Nov 30?", "$80,000-$85,000", f"{desc_bin} Lower bound inclusive; upper bound exclusive.", (True, False)),
            ("pos8_excl_85k", "Will BTC be between $80,000 and $85,000 on Nov 30?", "", f"{desc_bin} excluding $85,000.", (True, False)),
            ("pos8_not_inc_85k", "Will BTC be between $80,000 and $85,000 on Nov 30?", "", f"{desc_bin} not including $85,000.", (True, False)),
            ("pos8_85k_excl", "Will BTC be between $80,000 and $85,000 on Nov 30?", "", f"{desc_bin} $85,000 excluded.", (True, False)),
            ("pos8_85k_is_excl", "Will BTC be between $80,000 and $85,000 on Nov 30?", "", f"{desc_bin} $85,000 is excluded.", (True, False)),
            ("pos8_between_parens", "Will BTC be between $80k and $85k on Nov 30?", "$80k - $85k", f"{desc_bin} Between $80k (inclusive) and $85k (exclusive).", (True, False)),
            ("pos8_incl_80k_lt_85k", "Will BTC be between $80,000 and $85,000 on Nov 30?", "$80,000 - $85,000", f"{desc_bin} Inclusive of $80,000 and less than $85,000.", (True, False)),
            ("pos8_lo_is_incl_hi_not", "Will BTC be between $80k and $85k on Nov 30?", "", f"{desc_bin} Lower bound is inclusive; upper bound is not inclusive.", (True, False)),
            ("pos8_lo_inc_sym", "Will BTC be between $80,000 and $85,000 on Nov 30?", "$80,000-$85,000", f"{desc_bin} $80,000 <= price < $85,000. Lower bound inclusive.", (True, False)),
            ("pos8_hi_comma_excl", "Will BTC be between $80,000 and $85,000 on Nov 30?", "$80,000-$85,000", f"{desc_bin} $80,000 <= price < $85,000. Upper bound, exclusive.", (True, False)),
            ("pos8_hi_brack_excl", "Will BTC be between $80,000 and $85,000 on Nov 30?", "$80,000-$85,000", f"{desc_bin} $80,000 <= price < $85,000. Upper bound [exclusive].", (True, False)),
            ("pos8_hi_pref_excl", "Will BTC be between $80,000 and $85,000 on Nov 30?", "$80,000-$85,000", f"{desc_bin} $80,000 <= price < $85,000. Exclusive upper bound.", (True, False)),
            ("pos8_hi_paren_excl", "Will BTC be between $80,000 and $85,000 on Nov 30?", "$80,000-$85,000", f"{desc_bin} $80,000 <= price < $85,000. Upper bound (exclusive).", (True, False)),
        ):
            p_pos8 = dls.parse_strike_contract(_mk_canon(mid=lbl_p8, q=q_p8, group_title=gl_p8, desc=desc_p8, src="https://coinbase.com" if "Coinbase" in desc_p8 else "https://www.binance.com", yt="yp8", nt="np8", end_ts=_dt(2026, 12, 31, 12, 0, tzinfo=ny).timestamp() if "Dec 31" in q_p8 else nov30_end_ts))
            self.assertIsNotNone(p_pos8, lbl_p8)
            self.assertEqual((p_pos8.comparator, p_pos8.lower_inclusive, p_pos8.upper_inclusive), ("RANGE", exp_bounds[0], exp_bounds[1]), lbl_p8)

        # Single-strike positive controls + FED_RATE alias preservation
        p_ss_gte8 = dls.parse_strike_contract(_mk_canon(mid="pos8_ss_gte", q="Will BTC close above $85,000 on Nov 30?", desc=f"{desc_bin} Resolves Yes if $85,000 or higher (including $85,000). Below $85,000 resolves NO.", yt="yp8s1", nt="np8s1", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_ss_gte8, "pos8_ss_gte")
        self.assertEqual(p_ss_gte8.comparator, "GTE", "pos8_ss_gte")
        p_ss_gt8 = dls.parse_strike_contract(_mk_canon(mid="pos8_ss_gt", q="Will BTC close above $85,000 on Nov 30?", desc=f"{desc_bin} Below $85,000 (including $85,000) resolves NO.", yt="yp8s2", nt="np8s2", end_ts=nov30_end_ts))
        self.assertIsNotNone(p_ss_gt8, "pos8_ss_gt")
        self.assertEqual(p_ss_gt8.comparator, "GT", "pos8_ss_gt")
        p_fed8 = dls.parse_strike_contract(_mk_canon(mid="pos8_fed", q="Will the upper bound of the federal funds rate be 4.25% or higher on Dec 31, 2026?", desc="Resolves per FOMC official announcement. Upper bound of the federal funds rate.", src="https://www.federalreserve.gov", yt="yp8fed", nt="np8fed", end_ts=_dt(2026, 12, 31, 17, 0, tzinfo=ny).timestamp()))
        self.assertIsNotNone(p_fed8, "pos8_fed")
        self.assertEqual((p_fed8.asset_key, p_fed8.comparator, p_fed8.strike_low), ("FED_RATE", "GTE", 4.25), "pos8_fed")

        # L1105 decimal threshold in 2000.x-2099.x vs ISO date
        self.assertFalse(dls._is_unconditioned_outcome_fragment_dls("Resolves YES (at 2026.5) in ET."), "i8_2026_5_false")
        self.assertTrue(dls._is_unconditioned_outcome_fragment_dls("Resolves YES (on 2026-11-30) in ET."), "i8_2026_11_30_true")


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
