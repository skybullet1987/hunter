#!/usr/bin/env python3
"""
Unit & E2E verification suite for PCL-050 Mega Shadow Tournament Expansion:
  - 11 brand-new orthogonal Barbell tracks (`T3E`, `T4A`..`T4I`, `T3C`) + live-wired `T2D`
  - 23 total Barbell Wave B tracks, 18 live-wired auto-graduation contenders
  - Math primitives (`norm_ppf`, `invert_bo3_match_prob`, `stern_live_win_prob`, date/tail parsers)
  - Read-only URL isolation (`aviationweather.gov`, `api.elections.kalshi.com`)
  - Fail-closed live executor guards (`game_start_ts`, `KMIA`, TTE caps)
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
    evaluate_t3c_sibling_liquidity_vacuum,
    evaluate_t3e_live_metar_weather_lock,
    evaluate_t4a_crypto_range_vs_above_parity,
    evaluate_t4b_strike_ladder_convexity_rv,
    evaluate_t4c_midrange_deribit_iv_skew,
    evaluate_t4d_favorite_longshot_bias_no,
    evaluate_t4e_sports_heavy_fav_maker,
    evaluate_t4f_live_scoreboard_winprob,
    evaluate_t4g_esports_bo3_math_rv,
    evaluate_t4h_kalshi_oracle_lag,
    evaluate_t4i_closing_hour_drift,
    extract_question_date_ymd,
    invert_bo3_match_prob,
    kalshi_weather_bracket_implied_bid_ask,
    norm_cdf,
    norm_ppf,
    parse_temp_bucket_f,
    parse_temp_bucket_with_tails_c,
    stern_live_win_prob,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    GRADUATED_BARBELL_SLEEVES,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
    evaluate_barbell_tournament_graduation,
)


PCL050_NEW_TRACKS = (
    "T3C_SIBLING_LIQUIDITY_VACUUM",
    "T3E_LIVE_METAR_WEATHER_LOCK",
    "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
    "T4B_STRIKE_LADDER_CONVEXITY_RV",
    "T4C_MIDRANGE_DERIBIT_IV_SKEW",
    "T4D_FAVORITE_LONGSHOT_BIAS_NO",
    "T4E_SPORTS_HEAVY_FAV_MAKER",
    "T4F_LIVE_SCOREBOARD_WINPROB",
    "T4G_ESPORTS_BO3_MATH_RV",
    "T4H_KALSHI_ORACLE_LAG",
    "T4I_CLOSING_HOUR_DRIFT",
)


def _mk_book(tid: str, bid: float, ask: float, sz: float = 250.0, bid_sz: float | None = None) -> L2BookSnapshot:
    bsz = sz if bid_sz is None else bid_sz
    return L2BookSnapshot(
        token_id=tid,
        bids=[(round(bid, 4), bsz), (round(max(0.01, bid - 0.01), 4), bsz)],
        asks=[(round(ask, 4), sz), (round(min(0.99, ask + 0.01), 4), sz)],
        ts=1796200000.0,
    )


class TestPCL050MegaTournamentExpansion(unittest.TestCase):
    def test_registry_and_scorecard_parity(self) -> None:
        self.assertGreaterEqual(len(TRACK_IDS), 23)
        self.assertGreaterEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 18)
        self.assertGreaterEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 18)
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), len(BARBELL_LIVE_ELIGIBLE_SPECS))
        for tid in (*PCL050_NEW_TRACKS, "T2D_MENTIONS_AND_HAWKES_COUNTS"):
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, BARBELL_TRACK_TO_LIVE_SLEEVE)
            self.assertIn(tid, BARBELL_LIVE_ELIGIBLE_SPECS)
            self.assertIn(BARBELL_TRACK_TO_LIVE_SLEEVE[tid], GRADUATED_BARBELL_SLEEVES)
            self.assertIn(tid, SCORECARD_TRACK_SPECS)

    def test_public_host_readonly_isolation(self) -> None:
        self.assertIn("aviationweather.gov", ALLOWED_PUBLIC_HOSTS)
        self.assertIn("api.elections.kalshi.com", ALLOWED_PUBLIC_HOSTS)
        assert_public_readonly_url("GET", "https://aviationweather.gov/api/data/metar?ids=KLAX&format=json&hours=24")
        assert_public_readonly_url("GET", "https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=KXHIGHLAX&status=open")
        with self.assertRaises(BarbellShadowIsolationError):
            assert_public_readonly_url("POST", "https://api.elections.kalshi.com/trade-api/v2/portfolio/orders")
        with self.assertRaises(BarbellShadowIsolationError):
            assert_public_readonly_url("GET", "https://api.elections.kalshi.com/trade-api/v2/orders")

    def test_math_primitives_and_parsers(self) -> None:
        for p in (0.0005, 0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99, 0.9995):
            z = norm_ppf(p)
            self.assertAlmostEqual(norm_cdf(z), p, places=7)

        for q in (0.15, 0.32, 0.5, 0.68, 0.85):
            p_m = (q * q) * (3.0 - 2.0 * q)
            q_hat = invert_bo3_match_prob(p_m)
            self.assertIsNotNone(q_hat)
            self.assertAlmostEqual(q_hat, q, places=5)

        p_lead = stern_live_win_prob(score_diff=14.0, frac_remaining=0.20, sigma_game=12.0, sigma_safety_mult=1.15)
        self.assertGreater(p_lead, 0.98)
        self.assertAlmostEqual(
            stern_live_win_prob(score_diff=0.0, frac_remaining=0.5, sigma_game=12.0), 0.5, places=5
        )

        self.assertEqual(extract_question_date_ymd("Will the highest temperature in Tokyo be 14°C on December 3?", "2026-12-03T12:00:00Z"), "2026-12-03")
        self.assertEqual(extract_question_date_ymd("Will BTC be above $90k on January 2?", "2026-12-31T23:59:00Z"), "2027-01-02")

        lt = parse_temp_bucket_with_tails_c("Will the highest temperature in Chicago be 50°F or below on Dec 3?")
        self.assertIsNotNone(lt)
        self.assertTrue(lt[2])
        self.assertAlmostEqual(lt[1], 10.0, places=3)

        ut = parse_temp_bucket_with_tails_c("Will the highest temperature in Tokyo be 18°C or higher on Dec 3?")
        self.assertIsNotNone(ut)
        self.assertTrue(ut[3])
        self.assertAlmostEqual(ut[0], 18.0, places=3)

        self.assertEqual(parse_temp_bucket_f("Will the highest temperature in Los Angeles be between 69°F and 70°F on Dec 3?"), (69.0, 70.0, "between"))
        self.assertEqual(parse_temp_bucket_f("Will the highest temperature in Denver be 40°F or below on Dec 3?"), (None, 40.0, "less_eq"))
        self.assertEqual(parse_temp_bucket_f("Will the highest temperature in Austin be 84°F or higher on Dec 3?"), (84.0, None, "greater_eq"))

        # Shifted 1°F Kalshi weather half-step blend: Poly [70, 71] = 0.5 * Kalshi[69,70] + 0.5 * Kalshi[71,72]
        k_rows = [
            {"ticker": "K1", "strike_type": "between", "floor_strike": 69.0, "cap_strike": 70.0, "yes_bid": 0.20, "yes_ask": 0.22},
            {"ticker": "K2", "strike_type": "between", "floor_strike": 71.0, "cap_strike": 72.0, "yes_bid": 0.40, "yes_ask": 0.42},
        ]
        blended = kalshi_weather_bracket_implied_bid_ask(k_rows, p_lo=70.0, p_hi=71.0, p_kind="between")
        self.assertIsNotNone(blended)
        self.assertAlmostEqual(blended[0], 0.30, places=4)
        self.assertAlmostEqual(blended[1], 0.32, places=4)

    def test_t3e_metar_lock_subedges_and_kmia_block(self) -> None:
        nb = _mk_book("no_tok", 0.85, 0.86)
        # Sub-edge A: Exceeded floor on lower tail
        res_a = evaluate_t3e_live_metar_weather_lock(
            station="RJTT", date_tag="2026-12-03", market_id="9001",
            question="Will the highest temperature in Tokyo be 12°C or below on December 3?",
            local_obs_max_c=13.5, latest_temp_c=13.0, local_hour=13.0, obs_count=5,
            no_book=nb, volume_usd=2000.0, fees_enabled=False, fee_type="zero_fee",
        )
        self.assertIsNotNone(res_a)
        self.assertEqual(res_a["sub_engine"], "METAR_EXCEEDED_FLOOR_NO")

        # Sub-edge B: Post-peak cooling upper bracket
        res_b = evaluate_t3e_live_metar_weather_lock(
            station="EDDM", date_tag="2026-12-03", market_id="9002",
            question="Will the highest temperature in Munich be 16°C on December 3?",
            local_obs_max_c=12.0, latest_temp_c=9.8, local_hour=17.5, obs_count=8,
            no_book=nb, volume_usd=2000.0, fees_enabled=False, fee_type="zero_fee",
        )
        self.assertIsNotNone(res_b)
        self.assertEqual(res_b["sub_engine"], "METAR_POST_PEAK_COOLING_NO")

        # D-001 KMIA hard block
        res_kmia = evaluate_t3e_live_metar_weather_lock(
            station="KMIA", date_tag="2026-12-03", market_id="6707502",
            question="Will the highest temperature in Miami be 74-75°F on December 3?",
            local_obs_max_c=29.0, latest_temp_c=28.5, local_hour=14.0, obs_count=5,
            no_book=nb, volume_usd=10000.0, fees_enabled=False, fee_type="zero_fee",
        )
        self.assertIsNone(res_kmia)

    def test_t4a_parity_and_t4b_convexity(self) -> None:
        # P(>86k)=0.68, P(>88k)=0.42 => P(86k..88k)=0.26, range YES ask=0.17 => ~7.5c net edge!
        res_4a = evaluate_t4a_crypto_range_vs_above_parity(
            asset="BTC", date_tag="2026-12-05", market_id="9101",
            question="Will the price of Bitcoin be between $86,000 and $88,000 on December 5?",
            strike_lo=86000.0, strike_hi=88000.0,
            above_lo_book=_mk_book("a1", 0.67, 0.69),
            above_hi_book=_mk_book("a2", 0.41, 0.43),
            range_yes_book=_mk_book("ry", 0.16, 0.17),
            range_no_book=_mk_book("rn", 0.83, 0.84),
            volume_usd=8000.0, above_min_vol_usd=12000.0, tte_days=3.0,
            fees_enabled=True, fee_type="crypto_fees",
        )
        self.assertIsNotNone(res_4a)
        self.assertEqual(res_4a["side"], "YES")

        # T4B convexity butterfly: strikes 80k (0.80), 85k (mispriced cheap at 0.42), 90k (0.25)
        rungs = [
            {"market_id": "9111", "question": "BTC above $80,000?", "strike": 80000.0, "tte_days": 3.0, "volume_usd": 8000.0, "fees_enabled": True, "fee_type": "crypto_fees", "category": "crypto", "yes_book": _mk_book("y1", 0.79, 0.81), "no_book": _mk_book("n1", 0.19, 0.21)},
            {"market_id": "9112", "question": "BTC above $85,000?", "strike": 85000.0, "tte_days": 3.0, "volume_usd": 8000.0, "fees_enabled": True, "fee_type": "crypto_fees", "category": "crypto", "yes_book": _mk_book("y2", 0.41, 0.42), "no_book": _mk_book("n2", 0.58, 0.59)},
            {"market_id": "9113", "question": "BTC above $90,000?", "strike": 90000.0, "tte_days": 3.0, "volume_usd": 8000.0, "fees_enabled": True, "fee_type": "crypto_fees", "category": "crypto", "yes_book": _mk_book("y3", 0.24, 0.26), "no_book": _mk_book("n3", 0.74, 0.76)},
        ]
        res_4b = evaluate_t4b_strike_ladder_convexity_rv(asset="BTC", date_tag="2026-12-05", rungs=rungs)
        self.assertIsNotNone(res_4b)
        self.assertEqual(res_4b["market_id"], "9112")
        self.assertEqual(res_4b["side"], "YES")

    def test_t4c_t4d_t3c_t4e_t4f_t4g_t4h_t4i_evaluators(self) -> None:
        # T4C Midrange Deribit IV Belly (spot=90k, strike=90k, 3d, iv=0.50 -> p_yes ~ 0.49; YES ask=0.38 -> >8c edge)
        res_4c = evaluate_t4c_midrange_deribit_iv_skew(
            market_id="9201", asset="BTC", question="Will Bitcoin be above $90,000 on December 5?",
            spot=90000.0, strike=90000.0, iv_annual=0.50, tte_days=3.0, direction="UP",
            yes_book=_mk_book("y4c", 0.37, 0.38), no_book=_mk_book("n4c", 0.62, 0.63),
            volume_usd=10000.0, fees_enabled=True, fee_type="crypto_fees", expiry_date_tag="2026-12-05",
        )
        self.assertIsNotNone(res_4c)
        self.assertEqual(res_4c["side"], "YES")

        # T4D Closed NegRisk FLB Power-Law De-Vig NO (5 outcomes, sum_mid=1.12, tail NO ask=0.86)
        outs_4d = [
            {"market_id": "9301", "question": "Fav", "yes_book": _mk_book("y1", 0.54, 0.56), "no_book": _mk_book("n1", 0.44, 0.46), "volume_usd": 5000.0, "tte_days": 5.0, "fees_enabled": False, "fee_type": "zero_fee"},
            {"market_id": "9302", "question": "Mid", "yes_book": _mk_book("y2", 0.24, 0.26), "no_book": _mk_book("n2", 0.74, 0.76), "volume_usd": 5000.0, "tte_days": 5.0, "fees_enabled": False, "fee_type": "zero_fee"},
            {"market_id": "9303", "question": "Tail1", "yes_book": _mk_book("y3", 0.13, 0.14), "no_book": _mk_book("n3", 0.85, 0.86), "volume_usd": 5000.0, "tte_days": 5.0, "fees_enabled": False, "fee_type": "zero_fee"},
            {"market_id": "9304", "question": "Tail2", "yes_book": _mk_book("y4", 0.09, 0.10), "no_book": _mk_book("n4", 0.90, 0.91), "volume_usd": 5000.0, "tte_days": 5.0, "fees_enabled": False, "fee_type": "zero_fee"},
            {"market_id": "9305", "question": "Tail3", "yes_book": _mk_book("y5", 0.08, 0.09), "no_book": _mk_book("n5", 0.91, 0.92), "volume_usd": 5000.0, "tte_days": 5.0, "fees_enabled": False, "fee_type": "zero_fee"},
        ]
        res_4d = evaluate_t4d_favorite_longshot_bias_no(
            event_id="ev_flb", title="Award Winner", neg_risk=True, neg_risk_augmented=False, outcomes_data=outs_4d
        )
        self.assertIsNotNone(res_4d)
        self.assertEqual(res_4d["side"], "NO")

        # T3C Sibling Liquidity Vacuum (12c crash with calm siblings vs event-wide crash rejection)
        res_3c = evaluate_t3c_sibling_liquidity_vacuum(
            event_id="ev_vac", date_tag="2026-12-03", market_id="9401", question="Outcome A",
            mid_prev=0.60, yes_book=_mk_book("y3c", 0.47, 0.49), sibling_abs_deltas=[0.004, 0.008, 0.005],
            volume_usd=5000.0, tte_days=4.0, fees_enabled=False, fee_type="zero_fee",
        )
        self.assertIsNotNone(res_3c)
        res_3c_news = evaluate_t3c_sibling_liquidity_vacuum(
            event_id="ev_vac", date_tag="2026-12-03", market_id="9401", question="Outcome A",
            mid_prev=0.60, yes_book=_mk_book("y3c", 0.47, 0.49), sibling_abs_deltas=[0.07, 0.09, 0.05],
            volume_usd=5000.0, tte_days=4.0, fees_enabled=False, fee_type="zero_fee",
        )
        self.assertIsNone(res_3c_news)

        # T4E Heavy Favorite Maker (2-way passes; 3-way rejected)
        res_4e = evaluate_t4e_sports_heavy_fav_maker(
            market_id="9501", event_id="NBA_1", question="Celtics vs Wizards", team_name="Celtics",
            p_sharp=0.84, game_state="PREGAME", three_way=False,
            yes_book=_mk_book("y4e", 0.78, 0.81), no_book=_mk_book("n4e", 0.19, 0.22),
            volume_usd=20000.0, fees_enabled=True, fee_type="sports_fees_v3",
        )
        self.assertIsNotNone(res_4e)
        self.assertEqual(res_4e["execution_mode"], "PREGAME_PASSIVE_MAKER")
        self.assertIsNone(
            evaluate_t4e_sports_heavy_fav_maker(
                market_id="9501", event_id="EPL_1", question="City vs Wolves", team_name="City",
                p_sharp=0.84, game_state="PREGAME", three_way=True,
                yes_book=_mk_book("y4e", 0.78, 0.81), no_book=_mk_book("n4e", 0.19, 0.22),
                volume_usd=20000.0, fees_enabled=True, fee_type="sports_fees_v3",
            )
        )

        # T4F Live Scoreboard WinProb (NBA Q4, 6m left, home up +14 => p~0.985 vs ask 0.86)
        res_4f = evaluate_t4f_live_scoreboard_winprob(
            league="NBA", market_id="9601", event_id="NBA_99", question="Celtics vs Heat",
            outcome0_is_home=True, home_score=98, away_score=84, period=4, clock_sec=360.0,
            yes_book=_mk_book("y4f", 0.84, 0.86), no_book=_mk_book("n4f", 0.14, 0.16),
            volume_usd=50000.0, fees_enabled=True, fee_type="sports_fees_v3",
        )
        self.assertIsNotNone(res_4f)
        self.assertEqual(res_4f["side"], "YES")

        # T4G Esports BO3 Math RV (P_match=0.65 -> q=0.602, P(Team0 -1.5)=q^2=0.362 vs ask 0.26 -> ~9c edge)
        res_4g = evaluate_t4g_esports_bo3_math_rv(
            event_id="ESP_1", match_p_team0=0.65, sub_market_type="HANDICAP_TEAM0_MINUS_1_5",
            market_id="9701", question="Game Handicap: TeamA (-1.5) vs TeamB (+1.5)",
            yes_book=_mk_book("y4g", 0.25, 0.26), no_book=_mk_book("n4g", 0.74, 0.75),
            volume_usd=8000.0, fees_enabled=True, fee_type="sports_fees_v3",
        )
        self.assertIsNotNone(res_4g)
        self.assertEqual(res_4g["side"], "YES")

        # T4H Kalshi Oracle Lag (Kalshi tight 0.62/0.64 -> mid 0.63 vs Poly ask 0.54)
        res_4h = evaluate_t4h_kalshi_oracle_lag(
            series_tag="KXHIGHLAX", date_tag="2026-12-03", kalshi_ticker="KXHIGHLAX-26DEC03-B69.5",
            kalshi_yes_bid=0.62, kalshi_yes_ask=0.64, market_id="9801",
            question="Will the highest temperature in Los Angeles be between 69°F and 70°F on December 3?",
            yes_book=_mk_book("y4h", 0.52, 0.54), no_book=_mk_book("n4h", 0.46, 0.48),
            volume_usd=4000.0, category="weather", fees_enabled=False, fee_type="zero_fee",
        )
        self.assertIsNotNone(res_4h)
        self.assertEqual(res_4h["side"], "YES")

        # T4I Closing-Hour Drift (12h TTE, ask=0.89, strong OBI=+0.65, flat dp5m)
        res_4i = evaluate_t4i_closing_hour_drift(
            event_id="EV_POL", market_id="9901", question="Will bill pass by Dec 3?",
            tte_hours=12.0, uma_status="",
            yes_book=_mk_book("y4i", 0.88, 0.89, sz=100.0, bid_sz=500.0),
            no_book=_mk_book("n4i", 0.11, 0.12, sz=500.0, bid_sz=100.0),
            dp5m_yes=0.005, dp5m_no=-0.005, volume_usd=25000.0,
            fees_enabled=False, fee_type="zero_fee",
        )
        self.assertIsNotNone(res_4i)
        self.assertEqual(res_4i["side"], "YES")

    def test_arena_e2e_cycle_opens_and_emits_signals_for_pcl050(self) -> None:
        now_ts = 1796300000.0  # 2026-12-03 12:13 UTC
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            books = {
                # T3E METAR (Tokyo exceeded 12C)
                "met_y": _mk_book("met_y", 0.14, 0.15), "met_n": _mk_book("met_n", 0.85, 0.86),
                # T4A + T4B + T4C Crypto ladder (80k, 85k, 90k + between 80k and 85k)
                "c80_y": _mk_book("c80_y", 0.79, 0.81), "c80_n": _mk_book("c80_n", 0.19, 0.21),
                "c85_y": _mk_book("c85_y", 0.41, 0.42), "c85_n": _mk_book("c85_n", 0.58, 0.59),
                "c90_y": _mk_book("c90_y", 0.24, 0.26), "c90_n": _mk_book("c90_n", 0.74, 0.76),
                "cr_y": _mk_book("cr_y", 0.26, 0.27), "cr_n": _mk_book("cr_n", 0.73, 0.74),
                # T4D FLB NegRisk 4 outcomes (sum_mid = 1.11, f3_n ask=0.855 -> ~3.5c power-law de-vig edge)
                "f1_y": _mk_book("f1_y", 0.56, 0.58), "f1_n": _mk_book("f1_n", 0.42, 0.44),
                "f2_y": _mk_book("f2_y", 0.27, 0.29), "f2_n": _mk_book("f2_n", 0.71, 0.73),
                "f3_y": _mk_book("f3_y", 0.135, 0.145), "f3_n": _mk_book("f3_n", 0.845, 0.855),
                "f4_y": _mk_book("f4_y", 0.11, 0.12), "f4_n": _mk_book("f4_n", 0.88, 0.89),
                # T4E Heavy Fav + T4F Live NBA
                "sp_pre_y": _mk_book("sp_pre_y", 0.78, 0.81), "sp_pre_n": _mk_book("sp_pre_n", 0.19, 0.22),
                "sp_live_y": _mk_book("sp_live_y", 0.84, 0.86), "sp_live_n": _mk_book("sp_live_n", 0.14, 0.16),
                # T4G Esports BO3
                "es_ml_y": _mk_book("es_ml_y", 0.64, 0.66), "es_ml_n": _mk_book("es_ml_n", 0.34, 0.36),
                "es_hc_y": _mk_book("es_hc_y", 0.25, 0.26), "es_hc_n": _mk_book("es_hc_n", 0.74, 0.75),
                # T4H Kalshi LAX Weather (<62 -> 61 or below)
                "klx_y": _mk_book("klx_y", 0.34, 0.36), "klx_n": _mk_book("klx_n", 0.64, 0.66),
                # T4I Closing drift
                "dr_y": _mk_book("dr_y", 0.88, 0.89, sz=100.0, bid_sz=500.0),
                "dr_n": _mk_book("dr_n", 0.11, 0.12, sz=500.0, bid_sz=100.0),
            }
            metar_wx = [{
                "id": "8001", "conditionId": "c8001", "_event_id": "ev_tk",
                "question": "Will the highest temperature in Tokyo be 12°C or below on December 3?",
                "outcomes": ["Yes", "No"], "clobTokenIds": ["met_y", "met_n"],
                "volumeNum": 5000.0, "feesEnabled": False, "feeType": "zero_fee",
                "endDate": "2026-12-03T15:00:00Z",
            }, {
                "id": "8002", "conditionId": "c8002", "_event_id": "ev_lax",
                "question": "Will the highest temperature in Los Angeles be 61°F or below on December 3?",
                "outcomes": ["Yes", "No"], "clobTokenIds": ["klx_y", "klx_n"],
                "volumeNum": 5000.0, "feesEnabled": False, "feeType": "zero_fee",
                "endDate": "2026-12-04T06:00:00Z",
            }]
            crypto_ladders = [
                {"id": "8101", "conditionId": "c8101", "_event_id": "ev_btc", "question": "Will Bitcoin be above $80,000 on December 6?", "outcomes": ["Yes", "No"], "clobTokenIds": ["c80_y", "c80_n"], "volumeNum": 15000.0, "feesEnabled": True, "feeType": "crypto_fees", "endDate": "2026-12-06T17:00:00Z"},
                {"id": "8102", "conditionId": "c8102", "_event_id": "ev_btc", "question": "Will Bitcoin be above $85,000 on December 6?", "outcomes": ["Yes", "No"], "clobTokenIds": ["c85_y", "c85_n"], "volumeNum": 15000.0, "feesEnabled": True, "feeType": "crypto_fees", "endDate": "2026-12-06T17:00:00Z"},
                {"id": "8103", "conditionId": "c8103", "_event_id": "ev_btc", "question": "Will Bitcoin be above $90,000 on December 6?", "outcomes": ["Yes", "No"], "clobTokenIds": ["c90_y", "c90_n"], "volumeNum": 15000.0, "feesEnabled": True, "feeType": "crypto_fees", "endDate": "2026-12-06T17:00:00Z"},
                {"id": "8104", "conditionId": "c8104", "_event_id": "ev_btc_r", "question": "Will the price of Bitcoin be between $80,000 and $85,000 on December 6?", "outcomes": ["Yes", "No"], "clobTokenIds": ["cr_y", "cr_n"], "volumeNum": 15000.0, "feesEnabled": True, "feeType": "crypto_fees", "endDate": "2026-12-06T17:00:00Z"},
            ]
            flb_evs = [{
                "id": "ev_flb1", "title": "Who wins Award X?", "negRisk": True, "negRiskAugmented": False,
                "endDate": "2026-12-08T12:00:00Z",
                "markets": [
                    {"id": "8201", "conditionId": "c8201", "question": "Cand 1", "outcomes": ["Yes", "No"], "clobTokenIds": ["f1_y", "f1_n"], "volumeNum": 5000.0, "feesEnabled": False, "feeType": "zero_fee", "endDate": "2026-12-08T12:00:00Z"},
                    {"id": "8202", "conditionId": "c8202", "question": "Cand 2", "outcomes": ["Yes", "No"], "clobTokenIds": ["f2_y", "f2_n"], "volumeNum": 5000.0, "feesEnabled": False, "feeType": "zero_fee", "endDate": "2026-12-08T12:00:00Z"},
                    {"id": "8203", "conditionId": "c8203", "question": "Cand 3", "outcomes": ["Yes", "No"], "clobTokenIds": ["f3_y", "f3_n"], "volumeNum": 5000.0, "feesEnabled": False, "feeType": "zero_fee", "endDate": "2026-12-08T12:00:00Z"},
                    {"id": "8204", "conditionId": "c8204", "question": "Cand 4", "outcomes": ["Yes", "No"], "clobTokenIds": ["f4_y", "f4_n"], "volumeNum": 5000.0, "feesEnabled": False, "feeType": "zero_fee", "endDate": "2026-12-08T12:00:00Z"},
                ],
            }]
            sports_evs = [
                {
                    "id": "ev_nba_pre", "title": "Celtics vs. Wizards", "markets": [{
                        "id": "8301", "conditionId": "c8301", "question": "Celtics vs. Wizards", "sportsMarketType": "moneyline",
                        "outcomes": ["Celtics", "Wizards"], "clobTokenIds": ["sp_pre_y", "sp_pre_n"],
                        "volumeNum": 30000.0, "feesEnabled": True, "feeType": "sports_fees_v3", "endDate": "2026-12-04T04:00:00Z",
                    }],
                },
                {
                    "id": "ev_nba_live", "title": "Lakers vs. Nuggets", "markets": [{
                        "id": "8302", "conditionId": "c8302", "question": "Lakers vs. Nuggets", "sportsMarketType": "moneyline",
                        "outcomes": ["Lakers", "Nuggets"], "clobTokenIds": ["sp_live_y", "sp_live_n"],
                        "volumeNum": 50000.0, "feesEnabled": True, "feeType": "sports_fees_v3", "endDate": "2026-12-03T18:00:00Z",
                    }],
                },
            ]
            espn_games = [
                {
                    "league": "NBA", "event_id": "NBA_PRE1", "game_state": "PREGAME", "start_ts": now_ts + 3600.0,
                    "home_name": "Boston Celtics", "home_short": "Celtics", "away_name": "Washington Wizards", "away_short": "Wizards",
                    "home_aliases": ["Celtics", "Boston Celtics"], "away_aliases": ["Wizards", "Washington Wizards"],
                    "three_way": False, "p_home": 0.84, "p_away": 0.16, "p_draw": None,
                    "home_score": 0, "away_score": 0, "period": 0, "clock_sec": 0.0,
                },
                {
                    "league": "NBA", "event_id": "NBA_LIVE1", "game_state": "LIVE", "start_ts": now_ts - 5400.0,
                    "home_name": "Los Angeles Lakers", "home_short": "Lakers", "away_name": "Denver Nuggets", "away_short": "Nuggets",
                    "home_aliases": ["Lakers", "Los Angeles Lakers"], "away_aliases": ["Nuggets", "Denver Nuggets"],
                    "three_way": False, "p_home": None, "p_away": None, "p_draw": None,
                    "home_score": 102, "away_score": 88, "period": 4, "clock_sec": 300.0,
                },
            ]
            esports_evs = [{
                "id": "ev_esp1", "title": "Dota 2: 1win vs Froglings (BO3)", "markets": [
                    {
                        "id": "8401", "conditionId": "c8401", "question": "Dota 2: 1win vs Froglings (BO3)",
                        "sportsMarketType": "moneyline", "gameStartTime": "2026-12-03 18:00:00+00",
                        "outcomes": ["1win", "Froglings"], "clobTokenIds": ["es_ml_y", "es_ml_n"],
                        "volumeNum": 200000.0, "feesEnabled": True, "feeType": "sports_fees_v3", "endDate": "2026-12-03T22:00:00Z",
                    },
                    {
                        "id": "8402", "conditionId": "c8402", "question": "Game Handicap: 1W (-1.5) vs Froglings (+1.5)",
                        "sportsMarketType": "map_handicap", "gameStartTime": "2026-12-03 18:00:00+00",
                        "outcomes": ["1win", "Froglings"], "clobTokenIds": ["es_hc_y", "es_hc_n"],
                        "volumeNum": 15000.0, "feesEnabled": True, "feeType": "sports_fees_v3", "endDate": "2026-12-03T22:00:00Z",
                    },
                ],
            }]
            closing_mkts = [{
                "id": "8501", "conditionId": "c8501", "_event_id": "ev_pol",
                "question": "Will policy X take effect by December 4?", "outcomes": ["Yes", "No"],
                "clobTokenIds": ["dr_y", "dr_n"], "volumeNum": 30000.0,
                "feesEnabled": False, "feeType": "zero_fee", "endDate": "2026-12-04T00:00:00Z",
            }]
            deribit = {"BTC": {"spot": 85000.0, "options": [(3.0, 85000.0, 0.50)]}}
            metar_obs = {"RJTT": {"2026-12-03": {"max_c": 13.5, "latest_c": 13.0, "latest_ts": now_ts - 600.0, "obs_count": 5, "local_hour": 14.0}}}
            kalshi_snap = {
                "weather": [{
                    "series": "KXHIGHLAX", "station": "KLAX", "ticker": "KXHIGHLAX-26DEC03-T62",
                    "date_ymd": "2026-12-03", "strike_type": "less", "floor_strike": None, "cap_strike": 62.0,
                    "yes_bid": 0.45, "yes_ask": 0.47,
                }],
                "price": [],
            }

            # PCL-051: T4I requires a real observed >=180s prior midpoint (never fires on cold 0.0)
            arena._price_hist["dr_y"] = (now_ts - 240.0, 0.88)
            arena._price_hist["dr_n"] = (now_ts - 240.0, 0.12)

            arena.run_cycle_with_data(
                now_ts=now_ts, top_events=[], newest_markets=[], disputed_markets=[], books=books,
                deribit_snap=deribit, espn_games=espn_games, xtracker_windows=[], hrrr_max_c={},
                reward_pools={}, clob_delays={}, sports_events=sports_evs,
                metar_obs=metar_obs, kalshi_snap=kalshi_snap, esports_events=esports_evs,
                crypto_ladder_markets=crypto_ladders, metar_weather_markets=metar_wx,
                flb_events=flb_evs, closing_markets=closing_mkts,
            )

            tracks = arena.state["tracks"]
            self.assertEqual(len(tracks["T3E_LIVE_METAR_WEATHER_LOCK"]["open_positions"]), 1)
            self.assertEqual(len(tracks["T4A_CRYPTO_RANGE_VS_ABOVE_PARITY"]["open_positions"]), 1)
            self.assertEqual(len(tracks["T4B_STRIKE_LADDER_CONVEXITY_RV"]["open_positions"]), 1)
            self.assertGreaterEqual(len(tracks["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["open_positions"]), 1)
            self.assertEqual(len(tracks["T4D_FAVORITE_LONGSHOT_BIAS_NO"]["open_positions"]), 1)
            self.assertEqual(len(tracks["T4E_SPORTS_HEAVY_FAV_MAKER"]["resting_quotes"]), 1)
            self.assertEqual(len(tracks["T4F_LIVE_SCOREBOARD_WINPROB"]["open_positions"]), 1)
            self.assertEqual(len(tracks["T4G_ESPORTS_BO3_MATH_RV"]["open_positions"]), 1)
            self.assertEqual(len(tracks["T4H_KALSHI_ORACLE_LAG"]["open_positions"]), 1)
            self.assertEqual(len(tracks["T4I_CLOSING_HOUR_DRIFT"]["open_positions"]), 1)

            # Verify live signals emitted into isolated arena sandbox
            sig_path = Path(td) / "live_graduated_signals.jsonl"
            self.assertTrue(sig_path.exists())
            sigs = [json.loads(ln) for ln in sig_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            emitted_tracks = {s["track_id"] for s in sigs}
            for must_t in (
                "T3E_LIVE_METAR_WEATHER_LOCK", "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
                "T4B_STRIKE_LADDER_CONVEXITY_RV", "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "T4D_FAVORITE_LONGSHOT_BIAS_NO", "T4E_SPORTS_HEAVY_FAV_MAKER",
                "T4F_LIVE_SCOREBOARD_WINPROB", "T4G_ESPORTS_BO3_MATH_RV",
                "T4H_KALSHI_ORACLE_LAG", "T4I_CLOSING_HOUR_DRIFT",
            ):
                self.assertIn(must_t, emitted_tracks)

            # Verify T3C sibling vacuum triggers on Cycle 2 when 1 sibling crashes 12c while 2 stay calm
            arena.run_cycle_with_data(
                now_ts=now_ts + 240.0, top_events=[], newest_markets=[], disputed_markets=[],
                books={**books, "f1_y": _mk_book("f1_y", 0.43, 0.45)},
                deribit_snap={}, espn_games=[], xtracker_windows=[], hrrr_max_c={},
                reward_pools={}, clob_delays={}, flb_events=flb_evs,
            )
            self.assertEqual(len(arena.state["tracks"]["T3C_SIBLING_LIQUIDITY_VACUUM"]["open_positions"]), 1)

            # Verify graduation evaluator marks all 18 live-wired tracks as live_wired=True
            ev_res = evaluate_barbell_tournament_graduation(arena.state, now_ts=now_ts + 300.0)
            for tid in BARBELL_TRACK_TO_LIVE_SLEEVE:
                self.assertTrue(ev_res["tracks"][tid]["live_wired"], f"{tid} should be live_wired")

    def test_t4e_resting_quote_fills_and_cancels_pre_kickoff(self) -> None:
        now_ts = 1796300000.0
        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.state["tracks"]["T4E_SPORTS_HEAVY_FAV_MAKER"]["resting_quotes"]["4E_Q_1"] = {
                "track": "T4E_SPORTS_HEAVY_FAV_MAKER", "market_id": "1", "cluster_id": "HFAV:NBA_1",
                "factor_key": "HFAV:NBA_1", "side": "YES", "token_id": "tok_fill",
                "limit_px": 0.79, "shares": 20.0, "notional_usd": 15.8, "p_model": 0.84,
                "opened_ts": now_ts - 60.0, "game_start_ts": now_ts + 1800.0,
            }
            arena.state["tracks"]["T4E_SPORTS_HEAVY_FAV_MAKER"]["resting_quotes"]["4E_Q_2"] = {
                "track": "T4E_SPORTS_HEAVY_FAV_MAKER", "market_id": "2", "cluster_id": "HFAV:NBA_2",
                "factor_key": "HFAV:NBA_2", "side": "YES", "token_id": "tok_cancel",
                "limit_px": 0.79, "shares": 20.0, "notional_usd": 15.8, "p_model": 0.84,
                "opened_ts": now_ts - 60.0, "game_start_ts": now_ts + 60.0,  # within T-120s kickoff cutoff!
            }
            arena._process_resting_quotes(
                {"tok_fill": _mk_book("tok_fill", 0.78, 0.79), "tok_cancel": _mk_book("tok_cancel", 0.78, 0.79)},
                now_ts,
            )
            tr4e = arena.state["tracks"]["T4E_SPORTS_HEAVY_FAV_MAKER"]
            self.assertEqual(len(tr4e["resting_quotes"]), 0)
            self.assertEqual(len(tr4e["open_positions"]), 1)
            self.assertIn("4E_MK_1_YES", tr4e["open_positions"])

    def test_zero_trust_permission_gate_clean(self) -> None:
        cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        gate = PermissionGate(cfg)
        changed = [
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "src/polymarket_research/sleeve_registry.py",
            "src/polymarket_research/tournament_graduation_evaluator.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "tests/test_pcl050_mega_tournament_expansion.py",
        ]
        ok, violations = gate.inspect_candidate_diff(changed, diff_text="PCL-050 read-only shadow expansion")
        self.assertTrue(ok, f"Unexpected PermissionGate violations: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
