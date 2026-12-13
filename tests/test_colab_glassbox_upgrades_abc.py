#!/usr/bin/env python3
"""
Unit tests for Dominus v11.0 Glass-Box Colab Upgrades A, B, C, D & Empirical Fixes (PCL-155):
  - Upgrade A: NB02 UMA dispute guardrail (niche domains, geopolitics/politics, prose NegRisk)
               + BOND1 empty-book air-gap bid optimizer + parent-event_id aggregation.
  - Upgrade B: NB01 cross-event Box-Office subject canonicalization & disjoint range MUTUALLY_EXCLUSIVE
               edges + R0_09 calendar-window prose parser.
  - Upgrade C: NB04 exact closed-form Shin devigging (`devig_shin_probabilities`) wired into T10A.
  - Empirical Fix 1 (NB05): Direction-aware (`UP` vs `DOWN`) 1m Binance wick-touch calibration
               in `barrier_onetouch_svi_engine.py` & `T5G`.
  - Empirical Fix 2 (NB05): `+3.0°F` routine-METAR upper-ceiling guard when 6h `1xxxx` T-max
               remark is absent (preserving exceeded-floor locks untouched) in `weather_metar_engine.py`.
  - Upgrade D: `colab/05_empirical_validation.ipynb` valid JSON/AST/LF + PermissionGate clean.
"""

from __future__ import annotations

import ast
from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests.unittest_fixture_bridge  # noqa: E402, F401
from src.directional_alpha.barbell_shadow_strategies import (
    L2BookSnapshot,
    devig_power_probabilities,
    devig_shin_probabilities,
    evaluate_t10a_pinnacle_multi_sport_sharp_maker,
    evaluate_t5g_barrier_vs_expiry_reflection_rv,
)
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.barrier_onetouch_svi_engine import (
    empirical_binance_1m_wick_multiplier,
    empirical_binance_1m_wick_touch_prob,
    first_passage_touch_prob,
)
from src.polymarket_research.market_proposition_graph import (
    EdgeType,
    MarketPropositionGraph,
    RelationKind,
)
from src.polymarket_research.r0_shadow_tournament_models import (
    infer_barrier_calendar_window_ts,
    scan_r0_price_family_models,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    check_sll_cand_dispute_guard,
    classify_market_rule_dispute_risk,
    compute_bond1_empty_book_bid_px,
    detect_w_prune1_metar_slate_arb,
    eval_sll_fresh_book_and_peg,
    extract_sll_event_group_key,
)
from src.polymarket_research.weather_metar_engine import (
    WeatherBucket,
    WeatherEventSpec,
    ZoneInfo,
    compute_weather_probabilities,
    evaluate_routine_metar_upper_ceiling_guard,
    parse_metar_line,
)


class TestColabGlassBoxUpgradesABCD(unittest.TestCase):
    # ------------------------------------------------------------------
    # Upgrade A: UMA Dispute Guardrail & BOND1 Empty-Book Bid Optimizer
    # ------------------------------------------------------------------
    def test_upgrade_a1_uma_dispute_guardrail_niche_domains_and_categories(self) -> None:
        # 1. Niche high-dispute feed (spfl.co.uk / setkacup.com / superettan.se / dotabuff.com)
        spfl_cand = {
            "question": "Rangers FC vs Aberdeen FC — Both Teams to Score?",
            "resolutionSource": "https://spfl.co.uk/results",
            "category": "sports",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "proposal_age_sec": 1200.0,
            "dual_book_consensus_confirmed": True,
        }
        r_spfl = classify_market_rule_dispute_risk(spfl_cand)
        self.assertTrue(r_spfl["dispute_risk"])
        self.assertEqual(r_spfl["min_proposal_age_sec"], 3600.0)
        self.assertIn("HIGH_DISPUTE_NICHE_ORACLE_DOMAIN", r_spfl["reasons"])
        # Blocks 1200s fast-seasoning (must season >= 3600s)
        guard_msg = check_sll_cand_dispute_guard(spfl_cand)
        self.assertIsNotNone(guard_msg)
        self.assertIn("3600s", str(guard_msg))

        # 2. Geopolitics / Politics category -> 3600s seasoning
        geo_cand = {
            "question": "Will Country X sign a ceasefire before Friday?",
            "category": "geopolitics",
            "resolutionSource": "",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "proposal_age_sec": 2000.0,
        }
        r_geo = classify_market_rule_dispute_risk(geo_cand)
        self.assertTrue(r_geo["dispute_risk"])
        self.assertEqual(r_geo["min_proposal_age_sec"], 3600.0)
        self.assertIn("HIGH_DISPUTE_CATEGORY_OR_PROSE_NEGRISK", r_geo["reasons"])
        self.assertIsNotNone(check_sll_cand_dispute_guard(geo_cand))

        # 3. Prose-only (no official URL) NegRisk market -> 3600s seasoning
        prose_nr = {
            "question": "Who will win Award Y?",
            "category": "culture",
            "resolutionSource": "Consensus of credible reporting",
            "negRisk": True,
        }
        r_nr = classify_market_rule_dispute_risk(prose_nr)
        self.assertTrue(r_nr["dispute_risk"])
        self.assertEqual(r_nr["min_proposal_age_sec"], 3600.0)

        # 4. Clean Tier-1 official feed (`uefa.com`, non-NegRisk) & legacy minimal dict stay clean
        clean_uefa = {
            "question": "Real Madrid vs Bayern Munich — Over 2.5 Goals",
            "category": "sports",
            "resolutionSource": "https://www.uefa.com/match/123",
            "negRisk": False,
        }
        self.assertFalse(classify_market_rule_dispute_risk(clean_uefa)["dispute_risk"])
        self.assertFalse(classify_market_rule_dispute_risk({"question": "Will BTC close above $100k?"})["dispute_risk"])

        # 5. Parent event_id rollup across multiple sub-markets of one postponed game
        keys = {
            extract_sll_event_group_key({"event_id": "998877", "leg_a_market_id": f"m_{i}"})
            for i in range(10)
        }
        self.assertEqual(keys, {"EVT:998877"})

    def test_upgrade_a2_bond1_empty_book_air_gap_optimizer(self) -> None:
        # Empty book: $1.98 dust at 0.992 above a 4.2c air gap to real 0.95 bid
        bids_gap = [(0.992, 2.0), (0.950, 120.0), (0.800, 500.0)]
        adj_px, applied = compute_bond1_empty_book_bid_px(
            bids_gap, best_bid_f=0.992, step_f=0.993, min_rb=0.950, tb_f=0.001
        )
        self.assertTrue(applied)
        self.assertAlmostEqual(adj_px, 0.960, places=4)

        # Full eval_sll_fresh_book_and_peg must accept the air-gap price (no OUTBID_ABOVE_CAP false veto!)
        cand = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 0.999,
            "min_maker_edge": 0.002,
            "umaResolutionStatus": "proposed",
        }
        bk_win = {
            "bids": [{"price": 0.992, "size": 2.0}, {"price": 0.950, "size": 120.0}],
            "asks": [{"price": 0.999, "size": 200.0}],
            "minimum_tick_size": 0.001,
        }
        bk_opp = {"bids": [{"price": 0.001, "size": 500.0}], "asks": [{"price": 0.050, "size": 500.0}]}
        veto, _cd, posted_px, sh_int, _tk = eval_sll_fresh_book_and_peg(
            bk_win, bk_opp, cand,
            anc_bid_px=0.993, min_rb=0.950, max_rb=0.997, max_opp=0.02,
            budget=15.0, tk_wf=0.001, real_clob_sll=True, enforce_b1_v53=True,
            is_mlk1=False, is_s2_mkr=False, repost_n_in=0, b1_q_cap=500.0,
        )
        self.assertIsNone(veto, msg=f"Unexpected veto: {veto}")
        self.assertTrue(cand.get("_bond1_empty_book_air_gap_saved"))
        self.assertAlmostEqual(posted_px, 0.960, places=4)
        self.assertGreaterEqual(sh_int, 10)

        # Normal liquid top bid ($50 at 0.992) must NOT trigger air-gap reduction
        bids_liq = [(0.992, 50.0), (0.950, 120.0)]
        px_liq, app_liq = compute_bond1_empty_book_bid_px(
            bids_liq, best_bid_f=0.992, step_f=0.993, min_rb=0.950, tb_f=0.001
        )
        self.assertFalse(app_liq)
        self.assertAlmostEqual(px_liq, 0.993, places=4)

        # Single-level mock test book must NOT trigger air-gap reduction
        px_1, app_1 = compute_bond1_empty_book_bid_px(
            [(0.992, 2.0)], best_bid_f=0.992, step_f=0.993, min_rb=0.950, tb_f=0.001
        )
        self.assertFalse(app_1)
        self.assertAlmostEqual(px_1, 0.993, places=4)

    # ------------------------------------------------------------------
    # Upgrade B: Cross-Event Box Office Graph & R0_09 Calendar Window
    # ------------------------------------------------------------------
    def test_upgrade_b1_cross_event_box_office_dominance_and_mutex(self) -> None:
        g = MarketPropositionGraph()
        common = {
            "resolutionSource": "https://www.boxofficemojo.com",
            "description": "Resolves according to Box Office Mojo domestic opening weekend actuals.",
            "endDate": "2026-12-21T00:00:00Z",
            "outcomes": ["Yes", "No"],
            "enableOrderBook": True,
            "active": True,
        }
        g.ingest_events_and_markets(standalone_markets=[
            {
                **common,
                "id": "6439064",
                "eventId": "ev_bo_coarse",
                "conditionId": "c_ge400",
                "question": 'Will "Avengers: Doomsday" Opening Weekend Box Office be at least 400m?',
                "clobTokenIds": ["ty_ge400", "tn_ge400"],
            },
            {
                **common,
                "id": "6439062",
                "eventId": "ev_bo_coarse",
                "conditionId": "c_340_360",
                "question": 'Will "Avengers: Doomsday" Opening Weekend Box Office be between 340m and 360m?',
                "clobTokenIds": ["ty_340", "tn_340"],
            },
            {
                **common,
                "id": "7491741",
                "eventId": "ev_bo_fine",
                "conditionId": "c_460_475",
                "question": 'Will "Avengers: Doomsday" Opening Weekend Box Office be between 460m and 475m?',
                "clobTokenIds": ["ty_460", "tn_460"],
            },
            {
                **common,
                "id": "9999999",
                "eventId": "ev_other_movie",
                "conditionId": "c_other",
                "question": 'Will "Dune: Messiah" Opening Weekend Box Office be between 460m and 475m?',
                "clobTokenIds": ["ty_dune", "tn_dune"],
            },
        ])

        self.assertEqual(g.markets["6439064"].proposition.subject_key, "BOXOFFICE:avengers_doomsday:OPENING_WEEKEND")
        self.assertEqual(g.markets["7491741"].proposition.subject_key, "BOXOFFICE:avengers_doomsday:OPENING_WEEKEND")
        self.assertEqual(g.markets["9999999"].proposition.subject_key, "BOXOFFICE:dune_messiah:OPENING_WEEKEND")

        edges = list(g.edges.values())
        # Cross-event interval containment: [460m, 475m] (Event B) => >= 400m (Event A)
        imp = [
            e for e in edges
            if e.source_market_id == "7491741"
            and e.target_market_id == "6439064"
            and e.relation_kind == RelationKind.INTERVAL_COVER
            and e.edge_type == EdgeType.VERIFIED_MATHEMATICAL
        ]
        self.assertEqual(len(imp), 1, msg=f"Missing cross-event INTERVAL_COVER edge; edges={edges}")

        # Cross-event disjoint range mutual exclusion: [340m, 360m] (Event A) perp [460m, 475m] (Event B)
        mutex = [
            e for e in edges
            if {e.source_market_id, e.target_market_id} == {"6439062", "7491741"}
            and e.relation_kind == RelationKind.MUTUALLY_EXCLUSIVE
            and e.edge_type == EdgeType.VERIFIED_MATHEMATICAL
        ]
        self.assertEqual(len(mutex), 1, msg=f"Missing cross-event MUTUALLY_EXCLUSIVE edge; edges={edges}")

        # Unrelated movie must NEVER share an edge with Avengers (ignore its own CTF self-loop)
        cross_movie = [
            e for e in edges
            if "9999999" in (e.source_market_id, e.target_market_id)
            and e.source_market_id != e.target_market_id
        ]
        self.assertEqual(cross_movie, [])

    def test_upgrade_b2_r0_09_prose_calendar_window_enables_daily_in_weekly_box(self) -> None:
        end_d12 = datetime(2026, 12, 12, 23, 59, 59, tzinfo=timezone.utc).timestamp()
        end_wk = datetime(2026, 12, 13, 23, 59, 59, tzinfo=timezone.utc).timestamp()
        end_mo = datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc).timestamp()

        w_day = infer_barrier_calendar_window_ts("Will Bitcoin reach $50,000 on December 12?", end_d12)
        w_wk = infer_barrier_calendar_window_ts("Will Bitcoin reach $50,000 December 7-13?", end_wk)
        w_mo = infer_barrier_calendar_window_ts("Will Bitcoin reach $50,000 in December?", end_mo)
        self.assertIsNotNone(w_day)
        self.assertIsNotNone(w_wk)
        self.assertIsNotNone(w_mo)
        assert w_day and w_wk and w_mo
        # Strict nesting: month_start <= week_start <= day_start AND day_end <= week_end <= month_end
        self.assertLessEqual(w_mo[0], w_wk[0])
        self.assertLessEqual(w_wk[0], w_day[0])
        self.assertLessEqual(w_day[1], w_wk[1])
        self.assertLessEqual(w_wk[1], w_mo[1])

        # Verify scan_r0_price_family_models detects R0_09 even when Gamma omits `startDate`!
        now_ts = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc).timestamp()
        m_day = {
            "id": "7760834",
            "conditionId": "c_day",
            "eventId": "ev_day",
            "question": "Will Bitcoin reach $50,000 on December 12?",
            "description": "Resolves Yes if Binance BTCUSDT 1-minute High reaches $50,000.",
            "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
            "endDate": "2026-12-12T23:59:59Z",
            "outcomes": ["Yes", "No"],
            "clobTokenIds": ["y_day", "n_day"],
            "active": True,
            "closed": False,
            "acceptingOrders": True,
            "feesEnabled": False,
            "feeType": "zero_fee",
            "volume24hr": 25000.0,
        }
        m_mo = {
            **m_day,
            "id": "7729422",
            "conditionId": "c_mo",
            "eventId": "ev_mo",
            "question": "Will Bitcoin reach $50,000 in December?",
            "endDate": "2026-12-31T23:59:59Z",
            "clobTokenIds": ["y_mo", "n_mo"],
        }
        # Mispriced: NO(day) ask = 0.45 + YES(month) ask = 0.50 -> box cost = 0.95 <= 0.985!
        books = {
            "y_day": L2BookSnapshot("y_day", [(0.54, 500.0)], [(0.56, 500.0)]),
            "n_day": L2BookSnapshot("n_day", [(0.43, 500.0)], [(0.45, 500.0)]),
            "y_mo": L2BookSnapshot("y_mo", [(0.48, 500.0)], [(0.50, 500.0)]),
            "n_mo": L2BookSnapshot("n_mo", [(0.49, 500.0)], [(0.51, 500.0)]),
        }
        res = scan_r0_price_family_models(
            [m_day, m_mo],
            books,
            now_ts=now_ts,
            extract_tokens_fn=lambda m: (m["clobTokenIds"][0], m["clobTokenIds"][1]),
        )
        self.assertGreaterEqual(len(res["R0_09_CROSS_HORIZON_BARRIER_INCLUSION_BOX"]), 1)

    # ------------------------------------------------------------------
    # Upgrade C: Closed-Form Shin Devigging & T10A Integration
    # ------------------------------------------------------------------
    def test_upgrade_c_shin_devigging_exact_values_and_t10a(self) -> None:
        # Exact NB04 benchmark verification
        for raw_pair, exp_fav in [
            ((0.52, 0.52), 0.5000),
            ((0.78, 0.26), 0.7600),
            ((0.88, 0.16), 0.8600),
            ((0.94, 0.10), 0.9200),
        ]:
            sh = devig_shin_probabilities(raw_pair)
            self.assertIsNotNone(sh)
            assert sh is not None
            self.assertAlmostEqual(sum(sh), 1.0, places=9)
            self.assertAlmostEqual(sh[0], exp_fav, places=3)
            # Shin lies strictly between Multiplicative and Power on heavy favorites
            if raw_pair[0] >= 0.75:
                mult = raw_pair[0] / sum(raw_pair)
                pw = devig_power_probabilities(raw_pair)
                assert pw is not None
                self.assertGreater(sh[0], mult)
                self.assertLess(sh[0], pw[0])

        # 3-way soccer probabilities sum cleanly to 1.0
        sh3 = devig_shin_probabilities((0.55, 0.27, 0.23))
        self.assertIsNotNone(sh3)
        assert sh3 is not None
        self.assertAlmostEqual(sum(sh3), 1.0, places=9)

        # T10A records devig_method == "shin"
        yb = L2BookSnapshot("y", [(0.44, 200.0)], [(0.46, 200.0)])
        nb = L2BookSnapshot("n", [(0.54, 200.0)], [(0.56, 200.0)])
        c = evaluate_t10a_pinnacle_multi_sport_sharp_maker(
            sport="ESPORTS",
            market_kind="MONEYLINE",
            league_name="CS2",
            date_tag="2026-12-13",
            event_id="ev_cs2",
            market_id="m_cs2",
            question="Counter-Strike: Team A vs Team B (BO3)",
            pinnacle_matchup_id="12345",
            pinnacle_odds_yes=-125,
            pinnacle_odds_no=105,
            pinnacle_limit_usd=1000.0,
            yes_book=yb,
            no_book=nb,
            tte_days=0.5,
            fees_enabled=True,
            fee_type="sports_fees_v3",
        )
        self.assertIsNotNone(c)
        assert c is not None
        self.assertEqual(c.get("devig_method"), "shin")

    # ------------------------------------------------------------------
    # Empirical Fix 1 (NB05): Direction-Aware 1m Binance Wick Calibration
    # ------------------------------------------------------------------
    def test_empirical_fix_1_binance_1m_direction_aware_wick_and_t5g(self) -> None:
        # 1. Exact calibrated 521k-candle Binance 1m knots & strict DOWN > UP asymmetry
        self.assertAlmostEqual(empirical_binance_1m_wick_multiplier(0.0, "UP"), 1.0, places=6)
        self.assertAlmostEqual(empirical_binance_1m_wick_multiplier(1.0, "UP"), 0.7359, places=4)
        self.assertAlmostEqual(empirical_binance_1m_wick_multiplier(1.0, "DOWN"), 0.9683, places=4)
        self.assertAlmostEqual(empirical_binance_1m_wick_multiplier(2.0, "UP"), 1.3502, places=4)
        self.assertAlmostEqual(empirical_binance_1m_wick_multiplier(2.0, "DOWN"), 2.0949, places=4)
        self.assertAlmostEqual(empirical_binance_1m_wick_multiplier(2.5, "DOWN"), 4.5535, places=4)
        for z_v in (0.3, 0.6, 1.0, 1.5, 2.0, 2.5, 3.2):
            self.assertGreater(
                empirical_binance_1m_wick_multiplier(z_v, "DOWN"),
                empirical_binance_1m_wick_multiplier(z_v, "UP"),
            )

        # 2. Strict strike monotonicity (no-arbitrage: farther strike <= closer strike)
        spot = 95000.0
        for direc in ("UP", "DOWN"):
            prev_p = 1.0
            for pct in (0.01, 0.02, 0.04, 0.06, 0.08, 0.11, 0.14):
                k = spot * (1.0 + pct) if direc == "UP" else spot * (1.0 - pct)
                p = empirical_binance_1m_wick_touch_prob(spot, k, 86400.0, 0.60, direc)
                self.assertLessEqual(p, prev_p + 1e-12)
                prev_p = p

        # 3. first_passage_touch_prob(..., use_empirical_1m_wick_curve=True) prices DOWN > UP
        k_up = spot * math.exp(0.065)
        k_dn = spot * math.exp(-0.065)
        p_fp_up = first_passage_touch_prob(spot, k_up, 86400.0, 0.60, "UP", use_empirical_1m_wick_curve=True)
        p_fp_dn = first_passage_touch_prob(spot, k_dn, 86400.0, 0.60, "DOWN", use_empirical_1m_wick_curve=True)
        self.assertGreater(p_fp_dn, p_fp_up * 1.45)

        # 4. T5G direction-aware crash-wick armor: at identical |z|=1.75 (p_exp_pm=0.06, no_ask=0.82),
        #    UP NO passes with wick_1m_mult logged, whereas DOWN NO is VETOED due to crash-wick risk!
        yb = L2BookSnapshot("y", [(0.17, 250.0)], [(0.20, 250.0)])
        nb = L2BookSnapshot("n", [(0.80, 250.0)], [(0.82, 250.0)])
        c_up = evaluate_t5g_barrier_vs_expiry_reflection_rv(
            asset="BTC", date_tag="2026-12-14", event_id="ev_up", barrier_market_id="m_up",
            barrier_question="Will Bitcoin reach $101,633 by December 14?",
            spot=95000.0, strike=101633.0, direction="UP", iv_annual=0.60, tte_days=1.5,
            expiry_above_yes_mid=0.06, barrier_yes_book=yb, barrier_no_book=nb,
            volume_usd=50000.0, fees_enabled=False, fee_type="zero_fee",
        )
        c_dn = evaluate_t5g_barrier_vs_expiry_reflection_rv(
            asset="BTC", date_tag="2026-12-14", event_id="ev_dn", barrier_market_id="m_dn",
            barrier_question="Will Bitcoin dip to $88,800 by December 14?",
            spot=95000.0, strike=88800.0, direction="DOWN", iv_annual=0.60, tte_days=1.5,
            expiry_above_yes_mid=0.94, barrier_yes_book=yb, barrier_no_book=nb,
            volume_usd=50000.0, fees_enabled=False, fee_type="zero_fee",
        )
        self.assertIsNotNone(c_up)
        assert c_up is not None
        self.assertEqual(c_up["side"], "NO")
        self.assertGreater(float(c_up.get("wick_1m_mult") or 0.0), 1.0)
        self.assertIsNone(c_dn, "DOWN crash-wick barrier at z=1.75 must veto cheap NO sale")

    # ------------------------------------------------------------------
    # Empirical Fix 2 (NB05): +3.0F Routine-METAR Upper-Ceiling Guard
    # ------------------------------------------------------------------
    def test_empirical_fix_2_routine_metar_3f_upper_ceiling_guard(self) -> None:
        tz_ny = ZoneInfo("America/New_York")
        obs_d = date(2026, 12, 13)
        buckets = [
            WeatherBucket("m1", "c1", "75°F or below", "75F-", "y1", "n1", "F", float("-inf"), 75.0),
            WeatherBucket("m2", "c2", "76-77°F", "76-77F", "y2", "n2", "F", 76.0, 77.0),
            WeatherBucket("m3", "c3", "78-79°F", "78-79F", "y3", "n3", "F", 78.0, 79.0),
            WeatherBucket("m4", "c4", "80°F or higher", "80F+", "y4", "n4", "F", 80.0, float("inf")),
        ]
        spec = WeatherEventSpec(
            event_id="ev_knyc_hi", slug="nyc-high-dec-13", series_slug="nyc-daily-weather",
            title="Highest temperature in NYC on December 13?", icao="KNYC", city="NYC",
            lat=40.7789, lon=-73.9692, tz_name="America/New_York", obs_date=obs_d,
            metric="HIGH", unit="F", fee_type="zero_fees", end_date_iso="2026-12-14T05:00:00Z",
            buckets=buckets,
        )
        # Peak at 14:51 EST (19:51Z) = 24.4C (76.0F, valid FMH-1 ASOS lattice), cooled by 18:51 EST (23:51Z) to 21.7C (71.0F)
        eval_utc = datetime(2026, 12, 14, 0, 5, tzinfo=timezone.utc)  # 19:05 EST
        obs_early_syn = parse_metar_line(
            "METAR KNYC 131151Z 31006KT 10SM CLR 15/10 A3010 RMK AO2 SLP190 T01500100 10183",
            "KNYC", eval_utc, "America/New_York",
        )
        obs_peak = parse_metar_line(
            "METAR KNYC 131951Z 27008KT 10SM CLR 24/12 A3008 RMK AO2 SLP185 T02440122",
            "KNYC", eval_utc, "America/New_York",
        )
        obs_cool_no_1x = parse_metar_line(
            "METAR KNYC 132351Z 30006KT 10SM CLR 22/11 A3010 RMK AO2 SLP192 T02170111",
            "KNYC", eval_utc, "America/New_York",
        )
        obs_cool_with_1x_ok = parse_metar_line(
            "METAR KNYC 132351Z 30006KT 10SM CLR 22/11 A3010 RMK AO2 SLP192 T02170111 10250",
            "KNYC", eval_utc, "America/New_York",
        )
        obs_cool_with_1x_spike = parse_metar_line(
            "METAR KNYC 132351Z 30006KT 10SM CLR 22/11 A3010 RMK AO2 SLP192 T02170111 10256",
            "KNYC", eval_utc, "America/New_York",
        )
        assert obs_early_syn and obs_peak and obs_cool_no_1x and obs_cool_with_1x_ok and obs_cool_with_1x_spike
        ens_cool = {
            int(datetime(2026, 12, 13, hr, 0, tzinfo=tz_ny).astimezone(timezone.utc).timestamp()): [20.5] * 25
            for hr in (20, 21, 22, 23)
        }

        # 1. No post-peak 1xxxx remark (even with an early-morning 11:51Z 1xxxx!) -> VETOES 76-77F lock
        res_no_1x = compute_weather_probabilities(spec, eval_utc, [obs_early_syn, obs_peak, obs_cool_no_1x], ens_cool)
        self.assertFalse(res_no_1x["has_synoptic_tmax_remark"])
        self.assertAlmostEqual(res_no_1x["upper_ceiling_cushion_f"], 3.0, places=2)
        self.assertTrue(res_no_1x["upper_ceiling_guard_veto"])
        self.assertFalse(res_no_1x["is_solar_lock"])

        # 2. Post-peak 23:51Z 10250 (25.0C = 77.0F <= 77F) confirms continuous T-max inside 76-77F -> UNLOCKS!
        res_ok_1x = compute_weather_probabilities(spec, eval_utc, [obs_peak, obs_cool_with_1x_ok], ens_cool)
        self.assertTrue(res_ok_1x["has_synoptic_tmax_remark"])
        self.assertEqual(res_ok_1x["upper_ceiling_cushion_f"], 0.0)
        self.assertFalse(res_ok_1x["upper_ceiling_guard_veto"])
        self.assertTrue(res_ok_1x["is_solar_lock"])
        self.assertEqual(res_ok_1x["locked_bucket_idx"], 1)

        # 3. Post-peak 23:51Z 10256 (25.6C = 78.1F > 77F) proves intra-hour spike broke out -> VETOED!
        res_spike_1x = compute_weather_probabilities(spec, eval_utc, [obs_peak, obs_cool_with_1x_spike], ens_cool)
        self.assertTrue(res_spike_1x["has_synoptic_tmax_remark"])
        self.assertTrue(res_spike_1x["upper_ceiling_guard_veto"])
        self.assertEqual(res_spike_1x["upper_ceiling_guard_reason"], "SYNOPTIC_TMAX_EXCEEDED_LOCKED_BUCKET")
        self.assertFalse(res_spike_1x["is_solar_lock"])

        # 4. Exceeded-floor open upper-tail ("80°F or higher") stays 100% UNTOUCHED even without 1xxxx!
        obs_hot = parse_metar_line(
            "METAR KNYC 131951Z 27008KT 10SM CLR 27/12 A3008 RMK AO2 SLP185 T02720122",
            "KNYC", eval_utc, "America/New_York",
        )
        assert obs_hot is not None
        res_tail = compute_weather_probabilities(spec, eval_utc, [obs_hot, obs_cool_no_1x], ens_cool)
        self.assertFalse(res_tail["upper_ceiling_guard_veto"])
        self.assertEqual(res_tail["upper_ceiling_guard_reason"], "EXCEEDED_FLOOR_OPEN_UPPER_TAIL_SAFE")
        self.assertTrue(res_tail["is_solar_lock"])
        self.assertEqual(res_tail["locked_bucket_idx"], 3)

        # 5. W_PRUNE1 dead lower-bracket exceeded-floor NO lock stays 100% untouched without 1xxxx!
        w_brackets = [
            {"condition_id": "c75", "low": -99, "high": 75, "yes_token_id": "y75", "no_token_id": "n75", "yes_ask": 0.02, "yes_ask_size": 30.0, "no_ask": 0.985, "no_ask_size": 30.0},
            {"condition_id": "c76", "low": 76, "high": 77, "yes_token_id": "y76", "no_token_id": "n76", "yes_ask": 0.95, "yes_ask_size": 30.0, "no_ask": 0.06, "no_ask_size": 30.0},
        ]
        hits_w = detect_w_prune1_metar_slate_arb(
            w_brackets,
            ["METAR KNYC 131951Z 27008KT 10SM CLR 24/12 A3008 RMK AO2 SLP185 T02440122"],
            station_icao="KNYC", unit="F", metric="HIGH", local_hour_minute=(16, 0),
        )
        self.assertTrue(any(h["sleeve"] == "W_PRUNE1_DEAD_NO_BOND" for h in hits_w))
        self.assertFalse(
            evaluate_routine_metar_upper_ceiling_guard(spec, [obs_hot], 27.2, 3)["veto"]
        )

    # ------------------------------------------------------------------
    # Upgrade D: Notebook 05 AST/LF + PermissionGate Zero-Violation Audit
    # ------------------------------------------------------------------
    def test_upgrade_d_notebook_05_and_permission_gate(self) -> None:
        nb_path = REPO_ROOT / "colab" / "05_empirical_validation.ipynb"
        if nb_path.exists():
            raw = nb_path.read_bytes()
            self.assertNotIn(b"\r\n", raw)
            nb = json.loads(raw.decode("utf-8"))
            self.assertEqual(nb.get("nbformat"), 4)
            code_cells = [c for c in nb.get("cells", []) if c.get("cell_type") == "code"]
            self.assertGreaterEqual(len(code_cells), 4)
            for idx, cell in enumerate(code_cells):
                src = "".join(cell.get("source") or [])
                py_lines = [
                    ("pass  # magic" if ln.lstrip().startswith(("%", "!")) else ln)
                    for ln in src.splitlines()
                ]
                ast.parse("\n".join(py_lines), filename=f"nb05:cell_{idx}")

        changed = [
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/market_proposition_graph.py",
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "src/polymarket_research/barrier_onetouch_svi_engine.py",
            "src/polymarket_research/weather_metar_engine.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_colab_glassbox_upgrades_abc.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        if nb_path.exists():
            changed.append("colab/05_empirical_validation.ipynb")
        diff_lines = []
        for rel in changed:
            p = REPO_ROOT / rel
            if not p.exists():
                continue
            b = p.read_bytes()
            self.assertNotIn(b"\r\n", b, f"CRLF detected in {rel}")
            for ln in b.decode("utf-8").splitlines()[:200]:
                diff_lines.append("+" + ln)
        gate = PermissionGate()
        ok, violations = gate.inspect_candidate_diff(changed, "\n".join(diff_lines))
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
