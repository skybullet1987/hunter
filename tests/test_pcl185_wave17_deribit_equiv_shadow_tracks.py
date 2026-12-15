from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401,E402

import scripts.barbell_shadow_arena as bsa
import scripts.deploy_polymarket_live as dpl
import scripts.evaluate_barbell_graduation as ebg
import src.directional_alpha.barbell_shadow_strategies as bss
import src.polymarket_research.tournament_graduation_evaluator as tge
from src.directional_alpha.barbell_shadow_strategies import (
    L2BookSnapshot,
    TRACK_IDS,
    TRACK_ORACLE_FAMILY,
    _bs_call_r0,
    compute_crypto_diurnal_variance_tte_days,
    compute_opra_call_put_spread_bl_bounds,
    derive_kxfed_cut_count_bounds,
    evaluate_t17a_strike_chain_bl_equity_smile_maker,
    evaluate_t17c_kalshi_cdf_and_fed_rates_maker,
    evaluate_t17e_binance_eapi_metals_alt_smile_maker,
    evaluate_t17f_sub12h_4venue_and_fwd_alt_maker,
    fit_monotone_kalshi_survival_cdf,
    interpolate_kalshi_cdf_prob_bounds,
    invert_kalshi_local_vol_from_cdf,
    norm_cdf,
    parse_t17a_strike_chain_question,
)


def _mk_book(bid: float, ask: float, sz: float = 200.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id="tok",
        bids=((round(bid, 4), float(sz)), (round(max(0.01, bid - 0.01), 4), float(sz))),
        asks=((round(ask, 4), float(sz)), (round(min(0.99, ask + 0.01), 4), float(sz))),
        ts=1_797_300_000.0,
    )


def _bs_call_put(spot: float, strike: float, t_yr: float, iv: float, r: float = 0.043) -> tuple[float, float]:
    st = iv * math.sqrt(t_yr)
    d1 = (math.log(spot / strike) + (r + 0.5 * iv * iv) * t_yr) / st
    d2 = d1 - st
    disc = math.exp(-r * t_yr)
    call = spot * norm_cdf(d1) - strike * disc * norm_cdf(d2)
    put = strike * disc * norm_cdf(-d2) - spot * norm_cdf(-d1)
    return max(0.01, call), max(0.01, put)


class TestPCL185Wave17DeribitEquivShadowTracks(unittest.TestCase):
    def test_01_wave17_fleet_accounting_dsr_and_live_isolation(self) -> None:
        new_tracks = (
            "T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER",
            "T17C_KALSHI_CDF_AND_FED_RATES_MAKER",
            "T17E_BINANCE_EAPI_METALS_ALT_SMILE_MAKER",
            "T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER",
        )
        pruned_tracks = (
            "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
            "T4H_KALSHI_ORACLE_LAG",
            "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
        )
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(set(TRACK_IDS)), 111)
        self.assertEqual(bsa.PAUSED_PCL185_SHADOW_TRACKS, frozenset(pruned_tracks))
        self.assertEqual(bsa.PAUSED_PCL185_SHADOW_TRACKS, ebg.PAUSED_PCL185_SHADOW_TRACKS)
        self.assertEqual(bsa.PAUSED_LIVE_SHADOW_TRACKS, ebg.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 81)
        active = [t for t in TRACK_IDS if t not in bsa.PAUSED_LIVE_SHADOW_TRACKS]
        self.assertEqual(len(active), 30)

        sec1b_ids = {tid for tid, _ in bsa._T_MAKER_SECTION1B_TRACKS}
        for tid in new_tracks:
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, TRACK_ORACLE_FAMILY)
            self.assertIn(tid, ebg.TRACK_SPECS)
            self.assertIn(tid, ebg.TRACK_INTRODUCED_UTC)
            self.assertIn(tid, sec1b_ids)
            self.assertNotIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertNotIn(tid, tge.BARBELL_LIVE_ELIGIBLE_SPECS)

        for pt in pruned_tracks:
            self.assertIn(pt, bsa.PAUSED_LIVE_SHADOW_TRACKS)

        self.assertIn("eapi.binance.com", bsa.ALLOWED_PUBLIC_HOSTS)
        self.assertIn("api.nasdaq.com", bsa.ALLOWED_PUBLIC_HOSTS)

        # Zero live strategy config contamination
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_allowed = set((cfg.get("directional") or {}).get("barbell_live_allowed_tracks") or ())
        for tid in new_tracks:
            self.assertNotIn(tid, live_allowed)

        # Honest DSR multiple-testing count (`dsr_n_trials == 111`)
        now_ts = datetime(2026, 12, 15, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        state = {
            "schema": "dominus_barbell_shadow_v1",
            "started_ts": now_ts - 7200.0,
            "updated_ts": now_ts,
            "nav_usd": 1000.0,
            "cycle_count": 20,
            "feed_health": {
                "books_requested": 100,
                "books_fetched": 95,
                "deribit_ccys": ["BTC", "ETH", "SOL", "XRP"],
                "paused_tracks": sorted(bsa.PAUSED_LIVE_SHADOW_TRACKS),
            },
            "tracks": {t: bsa.BarbellShadowArena._empty_track_state() for t in TRACK_IDS},
        }
        report = ebg.evaluate_barbell_graduation(state, now_ts=now_ts)
        self.assertEqual(int(report["multiple_testing_summary"]["n_trials"]), 111)
        self.assertEqual(int((report.get("silence_ttl_summary") or {}).get("dsr_n_trials", 0)), 111)

        # Zero live harvester / alpha124 restart triggers on PCL-185 shadow-only file diff
        shadow_only_diffs = [
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "tests/test_pcl185_wave17_deribit_equiv_shadow_tracks.py",
        ]
        pre_h = {p: "old_hash" for p in shadow_only_diffs}
        new_h = {p: "new_hash" for p in shadow_only_diffs}
        self.assertFalse(dpl.compute_harvester_code_changed(shadow_only_diffs, pre_h, new_h))
        self.assertFalse(dpl.compute_alpha124_code_changed(shadow_only_diffs, pre_h, new_h))

    def test_02_t17a_opra_bl_call_put_spread_parser_and_guards(self) -> None:
        # Parser coverage: EWY, MU, NVDA Market Cap, SPY range, TSLA barrier, and reject vetoes
        p_ewy = parse_t17a_strike_chain_question("Will South Korea ETF (EWY) close above $62 on Friday?")
        self.assertIsNotNone(p_ewy)
        self.assertEqual(p_ewy["option_symbol"], "EWY")
        self.assertEqual(p_ewy["contract_kind"], "EXPIRY_DIGITAL")
        self.assertAlmostEqual(p_ewy["strike"], 62.0)

        p_mu = parse_t17a_strike_chain_question("Will Micron (MU) finish above $110 on Dec 18?")
        self.assertIsNotNone(p_mu)
        self.assertEqual(p_mu["option_symbol"], "MU")

        p_mcap = parse_t17a_strike_chain_question("Will Nvidia's Market Cap finish above $3.5T on Dec 18?")
        self.assertIsNotNone(p_mcap)
        self.assertEqual(p_mcap["contract_kind"], "MARKET_CAP_DIGITAL")
        self.assertAlmostEqual(p_mcap["strike"], round(3500.0 / 24.40, 4), places=3)

        p_rng = parse_t17a_strike_chain_question("Will SPY finish between $590 and $600 on Friday?")
        self.assertIsNotNone(p_rng)
        self.assertEqual(p_rng["contract_kind"], "EXPIRY_RANGE")
        self.assertAlmostEqual(p_rng["strike"], 590.0)
        self.assertAlmostEqual(p_rng["strike_hi"], 600.0)

        self.assertIsNone(parse_t17a_strike_chain_question("Will Nvidia beat quarterly earnings EPS?"))
        self.assertIsNone(parse_t17a_strike_chain_question("Will Nvidia be the largest company by market cap?"))
        self.assertIsNone(parse_t17a_strike_chain_question("Will Bitcoin close above $100,000?"))

        # Non-parametric call/put-spread BL accuracy against analytical Black-Scholes
        spot = 125.0
        iv = 0.45
        t_opt_d = 5.0
        t_yr = t_opt_d / 365.0
        r = 0.043
        chain: List[Dict[str, float]] = []
        for k in (110.0, 115.0, 120.0, 125.0, 130.0, 135.0, 140.0):
            c_mid, p_mid = _bs_call_put(spot, k, t_yr, iv, r=r)
            chain.append({
                "strike": k,
                "c_bid": round(c_mid * 0.98, 4),
                "c_ask": round(c_mid * 1.02, 4),
                "p_bid": round(p_mid * 0.98, 4),
                "p_ask": round(p_mid * 1.02, 4),
            })

        # Call wing (K = 127.5 >= S)
        bl_c = compute_opra_call_put_spread_bl_bounds(
            chain, spot=spot, target_strike=127.5, opt_tte_days=t_opt_d, target_tte_days=t_opt_d, r_annual=r
        )
        self.assertIsNotNone(bl_c)
        self.assertEqual(bl_c["wing"], "CALL_SPREAD")
        d2_true_c = (math.log(spot / 127.5) + (r - 0.5 * iv * iv) * t_yr) / (iv * math.sqrt(t_yr))
        self.assertAlmostEqual(bl_c["p_above_mid"], norm_cdf(d2_true_c), delta=0.015)

        # Put wing (K = 122.5 < S)
        bl_p = compute_opra_call_put_spread_bl_bounds(
            chain, spot=spot, target_strike=122.5, opt_tte_days=t_opt_d, target_tte_days=t_opt_d, r_annual=r
        )
        self.assertIsNotNone(bl_p)
        self.assertEqual(bl_p["wing"], "PUT_SPREAD")
        d2_true_p = (math.log(spot / 122.5) + (r - 0.5 * iv * iv) * t_yr) / (iv * math.sqrt(t_yr))
        self.assertAlmostEqual(bl_p["p_above_mid"], norm_cdf(d2_true_p), delta=0.015)
        self.assertIsNotNone(bl_p["iv_local"])
        self.assertAlmostEqual(bl_p["iv_local"], iv, delta=0.05)

        # Fail-closed on huge expiry mismatch
        self.assertIsNone(
            compute_opra_call_put_spread_bl_bounds(chain, spot=spot, target_strike=125.0, opt_tte_days=2.0, target_tte_days=14.0)
        )

        # Evaluator emits 0%-fee POST_ONLY_MAKER candidate on mispriced weekday book, vetoes Saturday weekend
        tue_ts = datetime(2026, 12, 15, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        sat_ts = datetime(2026, 12, 19, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        yb_cheap = _mk_book(0.28, 0.30, sz=200.0)
        nb_exp = _mk_book(0.70, 0.72, sz=200.0)
        cand = evaluate_t17a_strike_chain_bl_equity_smile_maker(
            market_id="m_t17a_1",
            event_id="e_t17a_1",
            question="Will Nvidia (NVDA) close above $127.50 on Dec 18?",
            spot_symbol="NVDA",
            option_symbol="NVDA",
            asset_class="EQUITY",
            contract_kind="EXPIRY_DIGITAL",
            direction="ABOVE",
            contract_strike=127.5,
            underlying_spot=spot,
            option_proxy_spot=spot,
            chain_strikes=chain,
            opt_tte_days=t_opt_d,
            tte_days=t_opt_d,
            tte_var_days=3.5,
            expiry_date_tag="2026-12-18",
            yes_book=yb_cheap,
            no_book=nb_exp,
            volume_usd=15000.0,
            fees_enabled=False,
            fee_type="zero_fee",
            now_ts=tue_ts,
        )
        self.assertIsNotNone(cand)
        self.assertEqual(cand["track"], "T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER")
        self.assertEqual(cand["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(cand["side"], "YES")

        # Weekend veto
        self.assertIsNone(
            evaluate_t17a_strike_chain_bl_equity_smile_maker(
                market_id="m_t17a_1", event_id="e_t17a_1", question="Will NVDA close above $127.50?",
                spot_symbol="NVDA", option_symbol="NVDA", asset_class="EQUITY", contract_kind="EXPIRY_DIGITAL",
                direction="ABOVE", contract_strike=127.5, underlying_spot=spot, option_proxy_spot=spot,
                chain_strikes=chain, opt_tte_days=t_opt_d, tte_days=t_opt_d, tte_var_days=3.5,
                expiry_date_tag="2026-12-18", yes_book=yb_cheap, no_book=nb_exp, volume_usd=15000.0,
                fees_enabled=False, fee_type="zero_fee", now_ts=sat_ts,
            )
        )
        # Anti-ghost-book veto (< $12 top-3 depth)
        ghost = _mk_book(0.28, 0.30, sz=5.0)
        self.assertIsNone(
            evaluate_t17a_strike_chain_bl_equity_smile_maker(
                market_id="m_t17a_1", event_id="e_t17a_1", question="Will NVDA close above $127.50?",
                spot_symbol="NVDA", option_symbol="NVDA", asset_class="EQUITY", contract_kind="EXPIRY_DIGITAL",
                direction="ABOVE", contract_strike=127.5, underlying_spot=spot, option_proxy_spot=spot,
                chain_strikes=chain, opt_tte_days=t_opt_d, tte_days=t_opt_d, tte_var_days=3.5,
                expiry_date_tag="2026-12-18", yes_book=ghost, no_book=ghost, volume_usd=15000.0,
                fees_enabled=False, fee_type="zero_fee", now_ts=tue_ts,
            )
        )

    def test_03_t17c_kalshi_monotone_cdf_spline_and_kxfed_cuts(self) -> None:
        # 1. Isotonic PAV repairs non-monotone strike inversion cleanly
        noisy = [
            (5900.0, 0.72, 0.75),
            (5925.0, 0.54, 0.57),
            (5950.0, 0.58, 0.61),  # inverted > 5925!
            (5975.0, 0.30, 0.33),
            (6000.0, 0.14, 0.17),
        ]
        cdf = fit_monotone_kalshi_survival_cdf(noisy)
        self.assertEqual(len(cdf), 5)
        for i in range(len(cdf) - 1):
            self.assertGreaterEqual(cdf[i][2], cdf[i + 1][2])
            self.assertGreaterEqual(cdf[i][1], cdf[i + 1][1])
            self.assertGreaterEqual(cdf[i][3], cdf[i + 1][3])

        # 2. Probit interior interpolation + range diffing + out-of-range refusal
        clean = fit_monotone_kalshi_survival_cdf([
            (5925.0, 0.64, 0.66),
            (5975.0, 0.34, 0.36),
            (6025.0, 0.11, 0.13),
        ])
        pb_mid = interpolate_kalshi_cdf_prob_bounds(clean, 5950.0, direction="ABOVE")
        self.assertIsNotNone(pb_mid)
        self.assertAlmostEqual(pb_mid[1], 0.50, delta=0.02)
        pb_rng = interpolate_kalshi_cdf_prob_bounds(clean, 5925.0, direction="RANGE", strike_hi=5975.0)
        self.assertIsNotNone(pb_rng)
        self.assertAlmostEqual(pb_rng[1], 0.30, delta=0.02)
        self.assertIsNone(interpolate_kalshi_cdf_prob_bounds(clean, 5800.0, direction="ABOVE"))

        # 3. Contiguous `between` partition accumulation helper
        part_rows = [
            {"strike_type": "less", "cap_strike": 5900.0, "yes_bid": 0.19, "yes_ask": 0.21},
            {"strike_type": "between", "floor_strike": 5900.0, "cap_strike": 5950.0, "yes_bid": 0.29, "yes_ask": 0.31},
            {"strike_type": "between", "floor_strike": 5950.0, "cap_strike": 6000.0, "yes_bid": 0.29, "yes_ask": 0.31},
            {"strike_type": "greater", "floor_strike": 6000.0, "yes_bid": 0.19, "yes_ask": 0.21},
        ]
        cdf_part = bsa._build_kalshi_event_survival_cdf(part_rows)
        self.assertGreaterEqual(len(cdf_part), 3)
        pb_5950 = interpolate_kalshi_cdf_prob_bounds(cdf_part, 5950.0, direction="ABOVE")
        self.assertIsNotNone(pb_5950)
        self.assertAlmostEqual(pb_5950[1], 0.50, delta=0.02)

        # 4. KXFED cumulative cut-count math (current upper = 4.50%)
        kxfed_cdf = fit_monotone_kalshi_survival_cdf([
            (3.50, 0.96, 0.98),
            (3.75, 0.84, 0.86),
            (4.00, 0.54, 0.56),
            (4.25, 0.19, 0.21),
            (4.50, 0.01, 0.02),
        ])
        # 0 cuts -> Rate in (4.25, 4.50] = S(4.25) - S(4.50) ~= 0.20 - 0.015 = 0.185
        c0 = derive_kxfed_cut_count_bounds(kxfed_cdf, current_upper_rate_pct=4.50, n_cuts=0, op="EXACT")
        # 1 cut  -> Rate in (4.00, 4.25] = S(4.00) - S(4.25) ~= 0.55 - 0.20 = 0.35
        c1 = derive_kxfed_cut_count_bounds(kxfed_cdf, current_upper_rate_pct=4.50, n_cuts=1, op="EXACT")
        # 2 cuts -> Rate in (3.75, 4.00] = S(3.75) - S(4.00) ~= 0.85 - 0.55 = 0.30
        c2 = derive_kxfed_cut_count_bounds(kxfed_cdf, current_upper_rate_pct=4.50, n_cuts=2, op="EXACT")
        # >= 2 cuts -> Rate <= 4.00 = 1 - S(4.00) ~= 0.45
        c_ge2 = derive_kxfed_cut_count_bounds(kxfed_cdf, current_upper_rate_pct=4.50, n_cuts=2, op="AT_LEAST")
        self.assertIsNotNone(c0)
        self.assertIsNotNone(c1)
        self.assertIsNotNone(c2)
        self.assertIsNotNone(c_ge2)
        self.assertAlmostEqual(c1[1], 0.35, delta=0.015)
        self.assertAlmostEqual(c2[1], 0.30, delta=0.015)
        self.assertAlmostEqual(c_ge2[1], 0.45, delta=0.015)

        # 5. Evaluator posts 0%-fee maker quote & HTTP 429 cache retention works
        cand = evaluate_t17c_kalshi_cdf_and_fed_rates_maker(
            sub_domain="SPX_CDF",
            event_code="26DEC18",
            event_id="ev_spx",
            market_id="m_spx_5950",
            question="Will S&P 500 close above $5,950 on Dec 18?",
            p_yes_lo=pb_mid[0],
            p_yes_hi=pb_mid[2],
            yes_book=_mk_book(0.41, 0.43),
            no_book=_mk_book(0.57, 0.59),
            tte_days=3.0,
            fees_enabled=False,
            fee_type="zero_fee",
            n_kalshi_strikes=len(clean),
        )
        self.assertIsNotNone(cand)
        self.assertEqual(cand["track"], "T17C_KALSHI_CDF_AND_FED_RATES_MAKER")
        self.assertEqual(cand["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(cand["side"], "YES")

        prev_k = {"KXFED": [{"ticker": "KXFED-27JAN-T4.25", "yes_bid": 0.20, "yes_ask": 0.22}]}
        err_429 = bsa.urllib.error.HTTPError("https://api.elections.kalshi.com/", 429, "Too Many Requests", {}, None)
        with mock.patch.object(bsa, "_http_json", side_effect=err_429):
            kept = bsa.fetch_kalshi_wave17_cdf_snapshot(1_797_300_000.0, prev_snap=prev_k, sleep_sec=0.0)
            self.assertEqual(len(kept["KXFED"]), 1)
            kept_ff = bsa.fetch_yahoo_fed_funds_futures(prev_snap={"ZQ=F": 4.33})
            self.assertEqual(kept_ff.get("ZQ=F"), 4.33)

    def test_04_t17e_binance_eapi_multiplier_safe_metals_and_kalshi_veto(self) -> None:
        now_ts = datetime(2026, 12, 15, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        # Mock Binance EAPI ticker & mark with DOGE 1000x multiplier (`bidPrice=4.10` vs `exercisePrice=0.0453`)
        mock_ticker = [
            {"symbol": f"XAU-261218-{k}-C", "exercisePrice": "4500.0", "bidPrice": "40.0", "askPrice": "44.0"}
            for k in (4400, 4450, 4500, 4550, 4600)
        ] + [
            {"symbol": f"DOGE-261218-{k}-C", "exercisePrice": "0.0453", "bidPrice": "4.10", "askPrice": "4.50"}
            for k in ("0.042", "0.044", "0.045", "0.046", "0.048")
        ]
        mock_mark = [
            {"symbol": f"XAU-261218-{k}-C", "markIV": "0.22", "bidIV": "0.20", "askIV": "0.24"}
            for k in (4400, 4450, 4500, 4550, 4600)
        ] + [
            {"symbol": f"DOGE-261218-{k}-C", "markIV": "0.95", "bidIV": "0.90", "askIV": "1.00"}
            for k in ("0.042", "0.044", "0.045", "0.046", "0.048")
        ]
        with mock.patch.object(bsa, "_http_json", side_effect=[mock_mark, mock_ticker]):
            snap = bsa.fetch_binance_eapi_options_snapshot(now_ts)
        self.assertIn("XAU", snap)
        self.assertIn("DOGE", snap)
        self.assertAlmostEqual(snap["XAU"]["spot"], 4500.0)
        self.assertAlmostEqual(snap["DOGE"]["spot"], 0.0453, places=4)
        self.assertGreaterEqual(len(snap["DOGE"]["options_fwd"]), 5)

        # Invert Kalshi WTI local vol from synthetic BS survival CDF
        spot_wti, iv_true, t_wti = 70.0, 0.34, 4.0
        t_yr = t_wti / 365.0
        wti_quotes = []
        for k in (66.0, 68.0, 70.0, 72.0, 74.0):
            d2 = (math.log(spot_wti / k) + (0.043 - 0.5 * iv_true * iv_true) * t_yr) / (iv_true * math.sqrt(t_yr))
            p = norm_cdf(d2)
            wti_quotes.append((k, max(0.01, p - 0.01), min(0.99, p + 0.01)))
        wti_cdf = fit_monotone_kalshi_survival_cdf(wti_quotes)
        iv_inv = invert_kalshi_local_vol_from_cdf(wti_cdf, spot=spot_wti, tte_days=t_wti, target_strike=70.0)
        self.assertIsNotNone(iv_inv)
        self.assertAlmostEqual(iv_inv, iv_true, delta=0.02)

        # XAU consensus passes when Binance EAPI & Kalshi agree, vetoes when disagreement > 8c!
        cand_ok = evaluate_t17e_binance_eapi_metals_alt_smile_maker(
            asset="XAU",
            market_id="m_xau_4500",
            event_id="ev_xau",
            question="Will Gold (GC) close above $4,500 on Dec 18?",
            contract_kind="EXPIRY_DIGITAL",
            direction="ABOVE",
            spot=4500.0,
            strike=4500.0,
            tte_days=2.66,
            expiry_date_tag="2026-12-18",
            yes_book=_mk_book(0.41, 0.43),
            no_book=_mk_book(0.57, 0.59),
            volume_usd=10000.0,
            fees_enabled=False,
            fee_type="zero_fee",
            iv_annual=0.22,
            kalshi_p_yes_bounds=(0.49, 0.505, 0.52),
            oracle_source="BINANCE_EAPI+KALSHI_CDF",
        )
        self.assertIsNotNone(cand_ok)
        self.assertEqual(cand_ok["side"], "YES")

        # Hard disagreement veto (> 8c between EAPI ~0.50 and Kalshi 0.65)
        self.assertIsNone(
            evaluate_t17e_binance_eapi_metals_alt_smile_maker(
                asset="XAU", market_id="m_xau_4500", event_id="ev_xau",
                question="Will Gold (GC) close above $4,500?", contract_kind="EXPIRY_DIGITAL",
                direction="ABOVE", spot=4500.0, strike=4500.0, tte_days=2.66,
                expiry_date_tag="2026-12-18", yes_book=_mk_book(0.41, 0.43), no_book=_mk_book(0.57, 0.59),
                volume_usd=10000.0, fees_enabled=False, fee_type="zero_fee",
                iv_annual=0.22, kalshi_p_yes_bounds=(0.64, 0.65, 0.66),
            )
        )

    def test_05_t17f_deribit_fwd_ft_usdc_linear_and_diurnal_clock(self) -> None:
        # 1. Exact 24h UTC diurnal variance clock normalization (`== 1.0000d`) and US RTH > Asia
        t0 = datetime(2026, 12, 15, 0, 0, 0, tzinfo=timezone.utc).timestamp()
        self.assertAlmostEqual(compute_crypto_diurnal_variance_tte_days(t0, t0 + 86400.0), 1.0, places=4)
        asia_6h = compute_crypto_diurnal_variance_tte_days(t0, t0 + 6.0 * 3600.0)
        us_6h = compute_crypto_diurnal_variance_tte_days(t0 + 14.0 * 3600.0, t0 + 20.0 * 3600.0)
        self.assertGreater(us_6h, asia_6h * 1.65)

        # 2. Deribit snapshot preserves legacy `deribit_ccys`, attaches `BTC_USDC` under `usdc_linear`, stores `options_fwd`
        now_ts = datetime(2026, 12, 15, 4, 0, 0, tzinfo=timezone.utc).timestamp()
        # 0DTE expiry (`15DEC26` 08:00 UTC -> 0.1667d) + 2DTE (`17DEC26` 08:00 UTC -> 2.1667d)
        btc_rows = [
            {"instrument_name": "BTC-15DEC26-90000-C", "mark_iv": 58.0, "bid_price": 0.010, "ask_price": 0.011, "underlying_price": 90100.0},
            {"instrument_name": "BTC-15DEC26-92000-C", "mark_iv": 60.0, "bid_price": 0.005, "ask_price": 0.006, "underlying_price": 90100.0},
            {"instrument_name": "BTC-17DEC26-90000-C", "mark_iv": 55.0, "bid_price": 0.025, "ask_price": 0.027, "underlying_price": 90400.0},
            {"instrument_name": "BTC-17DEC26-92000-C", "mark_iv": 56.0, "bid_price": 0.015, "ask_price": 0.017, "underlying_price": 90400.0},
        ]
        usdc_rows = [
            {"instrument_name": "BTC_USDC-15DEC26-90000-C", "mark_iv": 57.5, "bid_price": 900.0, "ask_price": 950.0, "underlying_price": 90120.0},
            {"instrument_name": "BTC_USDC-17DEC26-90000-C", "mark_iv": 54.5, "bid_price": 2200.0, "ask_price": 2300.0, "underlying_price": 90420.0},
            {"instrument_name": "SOL_USDC-16DEC26-150-C", "mark_iv": 85.0, "bid_price": 4.0, "ask_price": 4.4, "underlying_price": 151.0},
            {"instrument_name": "SOL_USDC-18DEC26-150-C", "mark_iv": 82.0, "bid_price": 7.0, "ask_price": 7.6, "underlying_price": 153.0},
        ]
        def _fake_http(url: str, *a: Any, **kw: Any) -> Dict[str, Any]:
            if "get_index_price?index_name=btc_usd" in url:
                return {"result": {"index_price": 90000.0}}
            if "get_index_price?index_name=eth_usd" in url:
                return {"result": {"index_price": 3000.0}}
            if "get_index_price?index_name=sol_usdc" in url:
                return {"result": {"index_price": 150.0}}
            if "get_index_price" in url:
                return {"result": {"index_price": 0.0}}
            if "currency=BTC" in url:
                return {"result": btc_rows}
            if "currency=ETH" in url:
                return {"result": []}
            if "currency=USDC" in url:
                return {"result": usdc_rows}
            return {"result": []}

        with mock.patch.object(bsa.time, "time", return_value=now_ts), mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            dsnap = bsa.fetch_deribit_iv_snapshot()
        self.assertIn("BTC", dsnap)
        self.assertIn("SOL", dsnap)
        self.assertNotIn("BTC_USDC", dsnap)  # Legacy top-level key invariance preserved!
        self.assertIn("usdc_linear", dsnap["BTC"])
        # Legacy options only retain >= 0.25d; `options_fwd` retains 0DTE `0.1667d`!
        self.assertTrue(all(o[0] >= 0.25 for o in dsnap["BTC"]["options"]))
        self.assertTrue(any(o[0] < 0.25 for o in dsnap["BTC"]["options_fwd"]))

        # Forward F_T interpolation between 1.167d (151.0) and 3.167d (153.0) at 2.167d -> 152.0
        fwd_px, iv_m, _, _, _, _ = bsa.lookup_deribit_forward_and_iv_skew(dsnap["SOL"], 150.0, 2.1667)
        self.assertIsNotNone(fwd_px)
        self.assertAlmostEqual(fwd_px, 152.0, delta=0.15)
        self.assertIsNotNone(iv_m)

        # Sub-12h 4-venue consensus + dispersion veto + forward-alt mode
        cand_0dte = evaluate_t17f_sub12h_4venue_and_fwd_alt_maker(
            mode="SUB12H_4V_DIURNAL",
            asset="BTC",
            event_id="ev_btc_0dte",
            market_id="m_btc_0dte",
            question="Will Bitcoin be above $90,000 on December 15?",
            expiry_date_tag="2026-12-15",
            tte_days=0.20,
            diurnal_tte_days=0.22,
            probs_by_venue={"DERIBIT": 0.55, "DERIBIT_USDC": 0.56, "BINANCE_EAPI": 0.54, "BYBIT": 0.555},
            yes_book=_mk_book(0.45, 0.47),
            no_book=_mk_book(0.53, 0.55),
            volume_usd=50000.0,
            fees_enabled=False,
            fee_type="zero_fee",
            forward_px=90100.0,
            spot_px=90000.0,
        )
        self.assertIsNotNone(cand_0dte)
        self.assertEqual(cand_0dte["quote_ttl_sec"], 180.0)
        self.assertEqual(cand_0dte["cancel_on_mid_drop"], 0.015)

        # Dispersion > 5.5c vetoed
        self.assertIsNone(
            evaluate_t17f_sub12h_4venue_and_fwd_alt_maker(
                mode="SUB12H_4V_DIURNAL", asset="BTC", event_id="ev_btc_0dte", market_id="m_btc_0dte",
                question="Will Bitcoin be above $90,000?", expiry_date_tag="2026-12-15",
                tte_days=0.20, diurnal_tte_days=0.22,
                probs_by_venue={"DERIBIT": 0.50, "BINANCE_EAPI": 0.62},
                yes_book=_mk_book(0.45, 0.47), no_book=_mk_book(0.53, 0.55),
                volume_usd=50000.0, fees_enabled=False, fee_type="zero_fee",
            )
        )

    def test_06_arena_e2e_shadow_only_steam_cancel_tape_fill_and_parity(self) -> None:
        now_ts = datetime(2026, 12, 15, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        end_3d_iso = datetime.fromtimestamp(now_ts + 3.0 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        end_5h_iso = datetime.fromtimestamp(now_ts + 5.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        end_1d_iso = datetime.fromtimestamp(now_ts + 1.2 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        def _mkt(mid: str, cid: str, q: str, yt: str, nt: str, end_iso: str, vol: float = 25000.0) -> Dict[str, Any]:
            return {
                "id": mid,
                "conditionId": cid,
                "question": q,
                "clobTokenIds": json.dumps([yt, nt]),
                "outcomes": json.dumps(["Yes", "No"]),
                "endDate": end_iso,
                "volumeNum": vol,
                "feesEnabled": False,
                "feeType": "zero_fee",
                "_event_id": f"ev_{mid}",
            }

        # Synthetic OPRA chain for NVDA (`spot=125`, `strike=125`, BS P(S>125) ~= 0.50)
        chain_nvda = []
        for k in (115.0, 120.0, 125.0, 130.0, 135.0):
            cm, pm = _bs_call_put(125.0, k, 3.0 / 365.0, 0.45)
            chain_nvda.append({"strike": k, "c_bid": round(cm * 0.98, 4), "c_ask": round(cm * 1.02, 4), "p_bid": round(pm * 0.98, 4), "p_ask": round(pm * 1.02, 4)})
        nasdaq_opra_snap = {
            "NVDA": {
                "spot": 125.0,
                "asset_class": "stocks",
                "expiries": [{"exp_ymd": "2026-12-18", "exp_ts": now_ts + 3.0 * 86400.0, "tte_d": 3.0, "strikes": chain_nvda}],
                "ts": now_ts,
            }
        }
        kalshi_w17_snap = {
            "KXINX": [
                {"event_ticker": "KXINX-26DEC18", "strike_type": "greater", "floor_strike": 5925.0, "yes_bid": 0.64, "yes_ask": 0.66, "close_ts": now_ts + 3.0 * 86400.0, "date_ymd": "2026-12-18"},
                {"event_ticker": "KXINX-26DEC18", "strike_type": "greater", "floor_strike": 5975.0, "yes_bid": 0.34, "yes_ask": 0.36, "close_ts": now_ts + 3.0 * 86400.0, "date_ymd": "2026-12-18"},
                {"event_ticker": "KXINX-26DEC18", "strike_type": "greater", "floor_strike": 6025.0, "yes_bid": 0.11, "yes_ask": 0.13, "close_ts": now_ts + 3.0 * 86400.0, "date_ymd": "2026-12-18"},
            ],
            "KXGOLDD": [
                {"event_ticker": "KXGOLDD-26DEC18", "strike_type": "greater", "floor_strike": 4450.0, "yes_bid": 0.69, "yes_ask": 0.71, "close_ts": now_ts + 3.0 * 86400.0, "date_ymd": "2026-12-18"},
                {"event_ticker": "KXGOLDD-26DEC18", "strike_type": "greater", "floor_strike": 4500.0, "yes_bid": 0.49, "yes_ask": 0.51, "close_ts": now_ts + 3.0 * 86400.0, "date_ymd": "2026-12-18"},
                {"event_ticker": "KXGOLDD-26DEC18", "strike_type": "greater", "floor_strike": 4550.0, "yes_bid": 0.29, "yes_ask": 0.31, "close_ts": now_ts + 3.0 * 86400.0, "date_ymd": "2026-12-18"},
            ],
        }
        eapi_snap = {
            "XAU": {
                "spot": 4500.0,
                "options": [(3.0, float(k), 0.22) for k in (4400, 4450, 4500, 4550, 4600)],
                "options_fwd": [(3.0, 4500.0, float(k), 0.22) for k in (4400, 4450, 4500, 4550, 4600)],
                "iv_spread_half": 0.015,
                "ts": now_ts,
            },
            "BTC": {
                "spot": 90000.0,
                "options": [(1.0, float(k), 0.55) for k in (88000, 90000, 92000)],
                "options_fwd": [(0.20, 90200.0, float(k), 0.55) for k in (88000, 90000, 92000)],
                "iv_spread_half": 0.015,
                "ts": now_ts,
            },
            "SOL": {
                "spot": 150.0,
                "options": [(1.2, float(k), 0.80) for k in (140, 150, 160)],
                "options_fwd": [(1.2, 153.0, float(k), 0.80) for k in (140, 150, 160)],
                "iv_spread_half": 0.02,
                "ts": now_ts,
            },
        }
        deribit_snap = {
            "BTC": {
                "spot": 90000.0,
                "atm_iv": 0.55,
                "options": [(1.0, float(k), 0.55) for k in (88000, 90000, 92000)],
                "options_fwd": [(0.20, 90200.0, float(k), 0.55) for k in (88000, 90000, 92000)],
                "usdc_linear": {
                    "spot": 90000.0,
                    "options": [(1.0, float(k), 0.55) for k in (88000, 90000, 92000)],
                    "options_fwd": [(0.20, 90200.0, float(k), 0.55) for k in (88000, 90000, 92000)],
                },
                "ts": now_ts,
            },
            "SOL": {
                "spot": 150.0,
                "atm_iv": 0.80,
                "options": [(1.2, float(k), 0.80) for k in (140, 150, 160)],
                "options_fwd": [(1.2, 153.0, float(k), 0.80) for k in (140, 150, 160)],
                "ts": now_ts,
            },
        }

        cid_17a = "0x" + ("a1" * 32)
        cid_17c = "0x" + ("c1" * 32)
        cid_17e = "0x" + ("e1" * 32)
        cid_17f0 = "0x" + ("f0" * 32)
        cid_17fs = "0x" + ("f1" * 32)
        m_17a = _mkt("m17a", cid_17a, "Will Nvidia (NVDA) close above $125 on Dec 18?", "y17a", "n17a", end_3d_iso)
        m_17c = _mkt("m17c", cid_17c, "Will S&P 500 close above $5,950 on Dec 18?", "y17c", "n17c", end_3d_iso)
        m_17e = _mkt("m17e", cid_17e, "Will Gold (GC) close above $4,500 on Dec 18?", "y17e", "n17e", end_3d_iso)
        m_17f_0 = _mkt("m17f0", cid_17f0, "Will Bitcoin be above $90,000 on December 15?", "y17f0", "n17f0", end_5h_iso)
        m_17f_s = _mkt("m17fs", cid_17fs, "Will Solana be above $150 on December 16?", "y17fs", "n17fs", end_1d_iso)

        books = {
            "y17a": _mk_book(0.38, 0.40), "n17a": _mk_book(0.60, 0.62),
            "y17c": _mk_book(0.40, 0.42), "n17c": _mk_book(0.58, 0.60),
            "y17e": _mk_book(0.39, 0.41), "n17e": _mk_book(0.59, 0.61),
            "y17f0": _mk_book(0.41, 0.43), "n17f0": _mk_book(0.57, 0.59),
            "y17fs": _mk_book(0.43, 0.45), "n17fs": _mk_book(0.55, 0.57),
        }

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            arena = bsa.BarbellShadowArena(out_dir=out_dir)
            arena.run_cycle_with_data(
                now_ts=now_ts,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=books,
                deribit_snap=deribit_snap,
                espn_games=[],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                equity_markets=[m_17c, m_17e],
                t17a_markets=[m_17a],
                crypto_sub12h_expiry_markets=[m_17f_0],
                crypto_ladder_markets=[m_17f_s],
                binance_eapi_snap=eapi_snap,
                nasdaq_opra_snap=nasdaq_opra_snap,
                kalshi_w17_cdf_snap=kalshi_w17_snap,
            )

            # All 4 Wave-17 tracks post strictly 0%-fee resting maker quotes
            for tid, q_pfx in (
                ("T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER", "17A_MK_m17a_YES"),
                ("T17C_KALSHI_CDF_AND_FED_RATES_MAKER", "17C_MK_m17c_YES"),
                ("T17E_BINANCE_EAPI_METALS_ALT_SMILE_MAKER", "17E_MK_m17e_YES"),
                ("T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER", "17F_MK_m17f0_YES"),
            ):
                rq = arena.state["tracks"][tid]["resting_quotes"]
                self.assertIn(q_pfx, rq, f"Missing resting quote {q_pfx} in {tid}: {rq}")

            # Zero live signals ever emitted by ungraduated Wave-17 shadow tracks!
            sig_path = out_dir / "barbell_live_signals.jsonl"
            if sig_path.exists():
                self.assertEqual(sig_path.read_text(encoding="utf-8").strip(), "")

            # Fair probs persisted cleanly in `markets` (single-track) & `markets_by_track` (multi-track isolation)
            fp_doc = json.loads((out_dir / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            mkts_fp = fp_doc.get("markets") or {}
            mbt = fp_doc.get("markets_by_track") or {}
            self.assertEqual((mkts_fp.get("m17a") or {}).get("track_id"), "T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER")
            self.assertEqual((mkts_fp.get("m17c") or {}).get("track_id"), "T17C_KALSHI_CDF_AND_FED_RATES_MAKER")
            self.assertEqual((mkts_fp.get("m17e") or {}).get("track_id"), "T17E_BINANCE_EAPI_METALS_ALT_SMILE_MAKER")
            self.assertEqual((mkts_fp.get("m17f0") or {}).get("track_id"), "T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER")
            # `m17fs` evaluated by both T4C (spot) and T17F (forward F_T) -> isolated in `markets_by_track`!
            self.assertIn("T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER", mbt.get("m17fs") or {})

            # Cycle 2 (+60s): Real OPRA spot crash ($125 -> $119) WITH toxic print through T17A bid ->
            # Zero-lag pre-refresh cancels T17A (`STEAM_CANCELED`) BEFORE fill check (zero manual map mutation!).
            # Meanwhile a trade prints through T17F's resting limit -> TAPE_TRADE_THROUGH shadow fill!
            chain_nvda_crash = []
            for k in (110.0, 115.0, 120.0, 125.0, 130.0, 135.0):
                cm, pm = _bs_call_put(119.0, k, 2.999 / 365.0, 0.45)
                chain_nvda_crash.append({"strike": k, "c_bid": round(cm * 0.98, 4), "c_ask": round(cm * 1.02, 4), "p_bid": round(pm * 0.98, 4), "p_ask": round(pm * 1.02, 4)})
            nasdaq_crash = {
                "NVDA": {
                    "spot": 119.0,
                    "asset_class": "stocks",
                    "expiries": [{"exp_ymd": "2026-12-18", "exp_ts": now_ts + 3.0 * 86400.0, "tte_d": 2.999, "strikes": chain_nvda_crash}],
                    "ts": now_ts + 60.0,
                }
            }
            lim_a = float(arena.state["tracks"]["T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER"]["resting_quotes"]["17A_MK_m17a_YES"]["limit_px"])
            lim_f0 = float(arena.state["tracks"]["T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER"]["resting_quotes"]["17F_MK_m17f0_YES"]["limit_px"])
            trades_c2 = {
                cid_17a: [
                    {
                        "token_id": "y17a",
                        "condition_id": cid_17a,
                        "side": "SELL",
                        "price": lim_a - 0.01,
                        "size": 500.0,
                        "timestamp": now_ts + 30.0,
                        "tx_hash": "0xtx17a_toxic",
                    },
                ],
                cid_17f0: [
                    {
                        "token_id": "y17f0",
                        "condition_id": cid_17f0,
                        "side": "SELL",
                        "price": lim_f0 - 0.01,
                        "size": 500.0,
                        "timestamp": now_ts + 30.0,
                        "tx_hash": "0xtx17f0",
                    },
                ],
            }
            arena.run_cycle_with_data(
                now_ts=now_ts + 60.0,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=books,
                deribit_snap=deribit_snap,
                espn_games=[],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                t17a_markets=[m_17a],
                crypto_sub12h_expiry_markets=[m_17f_0],
                binance_eapi_snap=eapi_snap,
                nasdaq_opra_snap=nasdaq_crash,
                r0_trades_by_condition=trades_c2,
            )
            ur_17a = arena.state["tracks"]["T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER"].get("unfilled_reasons") or {}
            self.assertGreaterEqual(int(ur_17a.get("STEAM_CANCELED", 0)), 1)
            self.assertEqual(arena.state["tracks"]["T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER"]["open_positions"], {})
            open_17f = arena.state["tracks"]["T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER"]["open_positions"]
            self.assertIn("17F_MK_m17f0_YES", open_17f)
            self.assertEqual(open_17f["17F_MK_m17f0_YES"].get("fill_source"), "TAPE_TRADE_THROUGH")

    def test_07_adversarial_audit_remediations_p0_p1_p2(self) -> None:
        # P0-1 + P1-1: Off-center OPRA strike probit-interpolated across midpoint BL points (zero 8c bias!)
        # + monotonic vanilla BS IV bisection accurate for both low-vol ETF (0.14) and high-vol equity (0.80)
        spot, iv_hi, t_d, r = 125.0, 0.45, 5.0, 0.043
        t_yr = t_d / 365.0
        chain = []
        for k in (110.0, 115.0, 120.0, 125.0, 130.0, 135.0, 140.0):
            cm, pm = _bs_call_put(spot, k, t_yr, iv_hi, r=r)
            chain.append({"strike": k, "c_bid": cm * 0.99, "c_ask": cm * 1.01, "p_bid": pm * 0.99, "p_ask": pm * 1.01})
        bl_off = compute_opra_call_put_spread_bl_bounds(
            chain, spot=spot, target_strike=129.0, opt_tte_days=t_d, target_tte_days=t_d, r_annual=r
        )
        self.assertIsNotNone(bl_off)
        d2_129 = (math.log(spot / 129.0) + (r - 0.5 * iv_hi * iv_hi) * t_yr) / (iv_hi * math.sqrt(t_yr))
        self.assertAlmostEqual(bl_off["p_above_mid"], norm_cdf(d2_129), delta=0.008)
        self.assertAlmostEqual(bl_off["iv_local"], iv_hi, delta=0.01)
        # Out-of-midpoint-range endpoint (`110.0 < 112.5`) fails closed (no 7c endpoint bias!)
        self.assertIsNone(compute_opra_call_put_spread_bl_bounds(chain, spot=spot, target_strike=110.0, opt_tte_days=t_d))

        # Low-vol SPY (0.14) and high-vol TSLA (0.80) OTM IV bisection accuracy
        for s_t, k_t, iv_t, td_t in ((600.0, 602.0, 0.14, 14.0), (250.0, 253.0, 0.80, 14.0)):
            ty = td_t / 365.0
            ch_t = []
            step = 2.0 if s_t > 400 else 5.0
            for kk in (s_t - 2 * step, s_t - step, s_t, s_t + step, s_t + 2 * step):
                c0, p0 = _bs_call_put(s_t, kk, ty, iv_t, r=r)
                ch_t.append({"strike": kk, "c_bid": c0 * 0.99, "c_ask": c0 * 1.01, "p_bid": p0 * 0.99, "p_ask": p0 * 1.01})
            bl_t = compute_opra_call_put_spread_bl_bounds(ch_t, spot=s_t, target_strike=k_t, opt_tte_days=td_t)
            self.assertIsNotNone(bl_t)
            self.assertAlmostEqual(bl_t["iv_local"], iv_t, delta=0.01)

        # P0-2: T17A BARRIER_ONETOUCH uses calendar /365.0 matching iv_local (no 365/252 double-count!)
        tue_ts = datetime(2026, 12, 15, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        chain_425 = []
        for k in (110.0, 115.0, 120.0, 125.0, 130.0, 135.0, 140.0):
            cm, pm = _bs_call_put(spot, k, 4.25 / 365.0, iv_hi, r=r)
            chain_425.append({"strike": k, "c_bid": cm * 0.99, "c_ask": cm * 1.01, "p_bid": pm * 0.99, "p_ask": pm * 1.01})
        cand_bar = evaluate_t17a_strike_chain_bl_equity_smile_maker(
            market_id="m_bar", event_id="ev_bar", question="Will Nvidia (NVDA) hit $132 by Friday?",
            spot_symbol="NVDA", option_symbol="NVDA", asset_class="EQUITY", contract_kind="BARRIER_ONETOUCH",
            direction="ABOVE", contract_strike=132.0, underlying_spot=125.0, option_proxy_spot=125.0,
            chain_strikes=chain_425, opt_tte_days=4.25, tte_days=4.25, tte_var_days=5.044,
            expiry_date_tag="2026-12-18", yes_book=_mk_book(0.14, 0.16), no_book=_mk_book(0.84, 0.86),
            volume_usd=20000.0, fees_enabled=False, fee_type="zero_fee", now_ts=tue_ts,
        )
        self.assertIsNotNone(cand_bar)
        self.assertAlmostEqual(cand_bar["p_yes_fair"], 0.255, delta=0.025)  # Calendar-aligned ~0.255, NOT inflated ~0.37!

        # P0-3 + P2-1: KXFED zero-bid hike tail, cur_upper_rate residual tail, strict below vs at most, real PM regex
        now_f = datetime(2026, 12, 15, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        end_jan = datetime(2027, 1, 28, 19, 0, 0, tzinfo=timezone.utc).timestamp()
        end_jan_iso = "2027-01-28T19:00:00Z"
        # Top strike `4.50` has `yes_bid=0.00, yes_ask=0.01`, `4.25` has `0.51/0.53` -> 52% Hold at 4.50%!
        kxfed_rows = [
            {"event_ticker": "KXFED-27JAN", "strike_type": "greater", "floor_strike": 3.75, "yes_bid": 0.97, "yes_ask": 0.99, "close_ts": end_jan, "fetched_ts": now_f},
            {"event_ticker": "KXFED-27JAN", "strike_type": "greater", "floor_strike": 4.00, "yes_bid": 0.94, "yes_ask": 0.96, "close_ts": end_jan, "fetched_ts": now_f},
            {"event_ticker": "KXFED-27JAN", "strike_type": "greater", "floor_strike": 4.25, "yes_bid": 0.51, "yes_ask": 0.53, "close_ts": end_jan, "fetched_ts": now_f},
            {"event_ticker": "KXFED-27JAN", "strike_type": "greater", "floor_strike": 4.50, "yes_bid": 0.00, "yes_ask": 0.01, "close_ts": end_jan, "fetched_ts": now_f},
        ]
        ev_fed_rate = {
            "id": "ev_fr", "title": "Fed Funds Target Rate in January 2027", "endDate": end_jan_iso,
            "markets": [
                # Strict "below 4.25%" => Rate <= 4.00% => 1 - S(4.00) ~= 0.05 (NOT 1 - S(4.25) = 0.48!)
                {"id": "m_fr_lt", "question": "Will the Fed funds upper bound be below 4.25%?", "clobTokenIds": json.dumps(["yfr1", "nfr1"]), "outcomes": json.dumps(["Yes", "No"]), "endDate": end_jan_iso, "volumeNum": 20000.0},
                # Inclusive "at most 4.25%" => Rate <= 4.25% => 1 - S(4.25) ~= 0.48!
                {"id": "m_fr_le", "question": "Will the Fed funds upper bound be at most 4.25%?", "clobTokenIds": json.dumps(["yfr2", "nfr2"]), "outcomes": json.dumps(["Yes", "No"]), "endDate": end_jan_iso, "volumeNum": 20000.0},
                # Date-range hijack guard ("May 5-6" must NOT parse as 5.0%-6.0%!)
                {"id": "m_fr_dt", "question": "At the Jan 27-28 FOMC meeting, will the Fed funds target rate be 4.00%-4.25%?", "clobTokenIds": json.dumps(["yfr3", "nfr3"]), "outcomes": json.dumps(["Yes", "No"]), "endDate": end_jan_iso, "volumeNum": 20000.0},
            ],
        }
        ev_fed_cuts = {
            "id": "ev_fc", "title": "How many Fed rate cuts in 2027?", "endDate": end_jan_iso,
            "markets": [
                {"id": "m_fc_1", "groupItemTitle": "1 (25 bps)", "question": "Will there be 1 Fed rate cut in 2027?", "clobTokenIds": json.dumps(["yfc1", "nfc1"]), "outcomes": json.dumps(["Yes", "No"]), "endDate": end_jan_iso, "volumeNum": 20000.0},
                {"id": "m_fc_gt0", "groupItemTitle": ">0 cuts", "question": "Will there be >0 Fed rate cuts in 2027?", "clobTokenIds": json.dumps(["yfc2", "nfc2"]), "outcomes": json.dumps(["Yes", "No"]), "endDate": end_jan_iso, "volumeNum": 20000.0},
            ],
        }
        bks_f = {
            "yfr1": _mk_book(0.20, 0.22), "nfr1": _mk_book(0.78, 0.80),
            "yfr2": _mk_book(0.35, 0.37), "nfr2": _mk_book(0.63, 0.65),
            "yfr3": _mk_book(0.30, 0.32), "nfr3": _mk_book(0.68, 0.70),
            "yfc1": _mk_book(0.30, 0.32), "nfc1": _mk_book(0.68, 0.70),
            "yfc2": _mk_book(0.35, 0.37), "nfc2": _mk_book(0.63, 0.65),
        }
        with tempfile.TemporaryDirectory() as tmpf:
            ar_f = bsa.BarbellShadowArena(out_dir=Path(tmpf))
            ar_f._eval_t17c_kalshi_cdf_and_fed_rates_shadow(
                kalshi_w17_cdf_snap={"KXFED": kxfed_rows},
                kalshi_macro_pol_snap={"FED": [{"event_ticker": "KXFEDDECISION-27JAN", "fed_bucket": "hold", "yes_bid": 0.51, "yes_ask": 0.53}]},
                fed_futures={},
                events=[ev_fed_rate, ev_fed_cuts],
                equity_pool=[],
                books=bks_f,
                now_ts=now_f,
            )
            self.assertAlmostEqual(ar_f._t17c_fair_prob_map["m_fr_lt"][0], 0.05, delta=0.02)
            self.assertAlmostEqual(ar_f._t17c_fair_prob_map["m_fr_le"][0], 0.48, delta=0.02)
            self.assertAlmostEqual(ar_f._t17c_fair_prob_map["m_fr_dt"][0], 0.43, delta=0.02)
            # 1 cut (4.25% upper bound) => S(4.00) - S(4.25) = 0.95 - 0.52 = 0.43! (NOT shifted by -25bps!)
            self.assertAlmostEqual(ar_f._t17c_fair_prob_map["m_fc_1"][0], 0.43, delta=0.02)
            # >0 cuts => AT_LEAST 1 cut => Rate <= 4.25% => 1 - S(4.25) = 0.48!
            self.assertAlmostEqual(ar_f._t17c_fair_prob_map["m_fc_gt0"][0], 0.48, delta=0.02)

        # P1-2: T17E EXPIRY_RANGE uses distinct iv_annual_hi for upper strike (zero -9c false-edge NO!)
        cand_rng_no_edge = evaluate_t17e_binance_eapi_metals_alt_smile_maker(
            asset="XAU", market_id="m_xau_rng", event_id="ev_xr", question="Will Gold finish between $4,400 and $4,600?",
            contract_kind="EXPIRY_RANGE", direction="RANGE", spot=4500.0, strike=4400.0, strike_hi=4600.0,
            tte_days=5.0, expiry_date_tag="2026-12-20",
            yes_book=_mk_book(0.55, 0.57), no_book=_mk_book(0.43, 0.45),
            volume_usd=20000.0, fees_enabled=False, fee_type="zero_fee",
            iv_annual=0.30, iv_smile_lo=0.33, iv_smile_hi=0.27, smile_dk_usd=50.0,
            iv_annual_hi=0.20, iv_smile_lo_hi=0.21, iv_smile_hi_hi=0.19, smile_dk_usd_hi=50.0,
        )
        # Fair is ~0.561 inside [0.55, 0.57] -> MUST NOT emit false-edge NO!
        self.assertIsNone(cand_rng_no_edge)

        # P1-4: `_build_kalshi_event_survival_cdf` fails closed on dropped material wide-spread tail or gap
        bad_part_drop = [
            {"strike_type": "less", "cap_strike": 5900.0, "yes_bid": 0.19, "yes_ask": 0.21},
            {"strike_type": "between", "floor_strike": 5900.0, "cap_strike": 5950.0, "yes_bid": 0.34, "yes_ask": 0.36},
            {"strike_type": "between", "floor_strike": 5950.0, "cap_strike": 6000.0, "yes_bid": 0.34, "yes_ask": 0.36},
            {"strike_type": "greater", "floor_strike": 6000.0, "yes_bid": 0.05, "yes_ask": 0.14, "wide_spread": True},
        ]
        self.assertEqual(bsa._build_kalshi_event_survival_cdf(bad_part_drop), [])
        bad_part_gap = [
            {"strike_type": "between", "floor_strike": 5900.0, "cap_strike": 5925.0, "yes_bid": 0.49, "yes_ask": 0.51},
            {"strike_type": "between", "floor_strike": 5975.0, "cap_strike": 6000.0, "yes_bid": 0.49, "yes_ask": 0.51},
        ]
        self.assertEqual(bsa._build_kalshi_event_survival_cdf(bad_part_gap), [])

        # P1-5 + P2-3.4: Forward interpolation when tte < t0 + distinct-exchange quorum (DERIBIT + DERIBIT_USDC != 2 exchanges)
        snap_f = {"spot": 90000.0, "spot_source": "deribit_index", "options_fwd": [(1.5, 90600.0, 90000.0, 0.55), (1.5, 90600.0, 92000.0, 0.56)]}
        fwd_interp, _, _, _, _, _ = bsa.lookup_deribit_forward_and_iv_skew(snap_f, 90000.0, 0.25)
        self.assertAlmostEqual(fwd_interp, 90100.0, delta=5.0)  # 90000 + (0.25/1.5)*600 = 90100, NOT clamped 90600!

        with tempfile.TemporaryDirectory() as tmpd:
            ar_d = bsa.BarbellShadowArena(out_dir=Path(tmpd))
            end_5h = datetime.fromtimestamp(now_f + 5.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            m_btc0 = {"id": "m_single_ex", "question": "Will Bitcoin be above $90,000 on December 15?", "clobTokenIds": json.dumps(["yb0", "nb0"]), "outcomes": json.dumps(["Yes", "No"]), "endDate": end_5h, "volumeNum": 50000.0}
            der_only = {
                "BTC": {
                    "spot": 90000.0, "spot_source": "deribit_index", "ts": now_f,
                    "options_fwd": [(0.20, 90050.0, float(k), 0.55) for k in (88000, 90000, 92000)],
                    "usdc_linear": {"spot": 90000.0, "options_fwd": [(0.20, 90060.0, float(k), 0.55) for k in (88000, 90000, 92000)]},
                }
            }
            ar_d._eval_t17f_sub12h_4venue_and_fwd_alt_shadow(
                crypto_sub12h_markets=[m_btc0], alt_fwd_pool=[], deribit_snap=der_only,
                binance_eapi_snap={}, multi_venue_opt_snap={},
                books={"yb0": _mk_book(0.38, 0.40), "nb0": _mk_book(0.60, 0.62)}, now_ts=now_f,
            )
            # Single-exchange Deribit (inverse + USDC) MUST NOT satisfy min_venues=2 without an external exchange!
            self.assertEqual(ar_d.state["tracks"]["T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER"]["resting_quotes"], {})

        # P1-6: Hard <= 900s staleness cutoff & HTTP 403/429 circuit-break on api.nasdaq.com
        stale_prev = {"XAU": {"spot": 4500.0, "options": [(1.0, 4500.0, 0.22)], "ts": now_f - 1200.0}}
        with mock.patch.object(bsa, "_http_json", side_effect=OSError("timeout")):
            self.assertEqual(bsa.fetch_binance_eapi_options_snapshot(now_f, prev_snap=stale_prev), {})
        err_403 = bsa.urllib.error.HTTPError("https://api.nasdaq.com/", 403, "Forbidden", {}, None)
        call_cnt = {"n": 0}
        def _fail_403(*a: Any, **kw: Any) -> Any:
            call_cnt["n"] += 1
            raise err_403
        with mock.patch.object(bsa, "_http_json", side_effect=_fail_403):
            res_op = bsa.fetch_nasdaq_opra_option_chains_snapshot(["NVDA", "SPY", "QQQ", "AAPL"], now_f, sleep_sec=0.0)
            self.assertEqual(call_cnt["n"], 1)  # Circuit-broke immediately on first 403!
            self.assertEqual(res_op, {})

        # P2-2: Parser date-hijack, "trillion" MCap, and "$200 billion" spend veto
        p_dt = parse_t17a_strike_chain_question("On December 14-18, will Nvidia (NVDA) finish between $120 and $130?")
        self.assertIsNotNone(p_dt)
        self.assertAlmostEqual(p_dt["strike"], 120.0)
        self.assertAlmostEqual(p_dt["strike_hi"], 130.0)
        p_tril = parse_t17a_strike_chain_question("Will Nvidia's market cap finish above $3.5 trillion?")
        self.assertIsNotNone(p_tril)
        self.assertEqual(p_tril["contract_kind"], "MARKET_CAP_DIGITAL")
        self.assertIsNone(parse_t17a_strike_chain_question("Will Amazon spend over $200 billion on AI by Dec 31?"))


if __name__ == "__main__":
    unittest.main()
