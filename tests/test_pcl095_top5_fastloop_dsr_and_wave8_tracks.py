#!/usr/bin/env python3
"""
Unit & adversarial tests for `PCL-095` Wave-8 ("Top 5 Worth Actually Building"):
  1. Fast-Loop Live Decoupling (`run_live_fast_refresh`) + `POST /books` chunk=100 w/ 40-token fallback.
  2. Bailey-LdP Deflated Sharpe Ratio (`DSR`), `min_opened_ts`-ordered `regime_split_holdout_15x`,
     `< 48h` single-regime open-burst warning, and Benjamini-Hochberg FDR (`alpha = 0.05`).
  3. `T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK` (`0%`-fee maker, `>= 2` flat siblings, vol-surge veto).
  4. `T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS` (Deribit+OKX+Bybit BL median, dispersion veto) + `TRX_USDC` shadow isolation.
  5. `T9J` exact monotone inverse Cornish-Fisher skewness pricer + `T9E` selective Kalshi (`KXRT`/`KXNASDAQ100`/`KXTSLA`)
     + `R0_36` Box Office Mojo finalized actuals (`mojo-annotation-isEstimated` & opening-weekend guards) & Steam peak lock.
"""

from __future__ import annotations

from datetime import datetime, timezone
import io
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import urllib.error

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401,E402

from scripts import barbell_shadow_arena as bsa  # noqa: E402
from scripts import deploy_polymarket_live as deploy_mod  # noqa: E402
from scripts.evaluate_barbell_graduation import (  # noqa: E402
    TRACK_SPECS as SCORECARD_TRACK_SPECS,
    apply_multiple_testing_controls,
    compute_deflated_sharpe_ratio,
    compute_regime_split_holdout,
    evaluate_barbell_graduation,
)
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
    compute_multi_venue_bl_consensus,
    cornish_fisher_digital_above_prob,
    evaluate_t9e_kalshi_movies_tech_ndx_oracle,
    evaluate_t9j_equity_commodity_midrange_skew_rv,
    evaluate_t9k_multi_venue_crypto_smile_consensus,
    evaluate_t9l_sibling_validated_liquidity_snapback,
    norm_cdf,
    parse_altcoin_question,
    skew_index_to_gamma1,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    R0_TOURNAMENT_LIVE_SLEEVES,
    R0_TOURNAMENT_TRACK_IDS,
    R0_TRACK_TO_LIVE_SLEEVE,
    evaluate_r0_36_box_office_and_steam_locks,
    parse_box_office_mojo_weekend_html,
)
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    MANAGED_BOUNDED_RISK_SLEEVES,
    PURE_R0_CORE_SLEEVES,
)
from src.polymarket_research.stage_c_zero_loss_velocity import resolve_non_r0_macro_factor_direction  # noqa: E402
from src.polymarket_research.tournament_graduation_evaluator import BARBELL_LIVE_ELIGIBLE_SPECS  # noqa: E402

NEW_BARBELL_TRACKS = (
    "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE",
    "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
    "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
    "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK",
)
NEW_R0_TRACK = "R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK"


def _mk_book(tid: str, bid: float, ask: float, sz: float = 200.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tid, bids=[(bid, sz)], asks=[(ask, sz)], ts=ts)


def _mk_pair(y_tid: str, n_tid: str, y_bid: float, y_ask: float, sz: float = 200.0, ts: float = 1_800_000_000.0):
    return (
        _mk_book(y_tid, y_bid, y_ask, sz=sz, ts=ts),
        _mk_book(n_tid, round(1.0 - y_ask, 4), round(1.0 - y_bid, 4), sz=sz, ts=ts),
    )


class TestPCL095Top5FastLoopDsrAndWave8Tracks(unittest.TestCase):
    def test_01_registry_lockstep_shadow_only_and_deploy_manifest(self) -> None:
        self.assertEqual(len(TRACK_IDS), 88)
        self.assertEqual(len(set(TRACK_IDS)), 88)
        self.assertEqual(len(R0_TOURNAMENT_TRACK_IDS), 36)
        self.assertEqual(len(R0_TRACK_TO_LIVE_SLEEVE), 36)
        self.assertEqual(len(R0_TOURNAMENT_LIVE_SLEEVES), 36)
        self.assertEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 83)
        self.assertEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 83)
        self.assertEqual(len(SCORECARD_TRACK_SPECS), 88)

        # Contiguous R0_01_ .. R0_36_ numbering invariant
        for idx, tid in enumerate(R0_TOURNAMENT_TRACK_IDS, start=1):
            self.assertTrue(tid.startswith(f"R0_{idx:02d}_"), f"Non-contiguous R0 track at {idx}: {tid}")
        self.assertEqual(R0_TOURNAMENT_TRACK_IDS[-1], NEW_R0_TRACK)

        # Strict isolation from PURE_R0_CORE_SLEEVES & live prod config
        self.assertEqual(R0_TOURNAMENT_LIVE_SLEEVES & set(PURE_R0_CORE_SLEEVES), set())
        self.assertEqual(set(PURE_R0_CORE_SLEEVES) & set(MANAGED_BOUNDED_RISK_SLEEVES), set())
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_grad = set(((cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks") or []))
        _pcl102_owner_canaries = {
            "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
            "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        }
        for tid in NEW_BARBELL_TRACKS + (NEW_R0_TRACK,):
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, BARBELL_TRACK_TO_LIVE_SLEEVE)
            self.assertIn(tid, BARBELL_LIVE_ELIGIBLE_SPECS)
            self.assertIn(tid, SCORECARD_TRACK_SPECS)
            if tid not in _pcl102_owner_canaries:
                self.assertNotIn(tid, live_grad)

        # RT-10 isolation invariant preserved (src/directional_alpha/* stays out of DEPLOY_MANIFEST;
        # BARBELL_RUNTIME_PATHS tracks barbell_shadow_strategies.py) & QA gate registration
        dm = list(deploy_mod.DEPLOY_MANIFEST)
        self.assertEqual(len(dm), len(set(dm)))
        self.assertFalse(any(p.startswith("src/directional_alpha/") for p in dm))
        self.assertIn("src/directional_alpha/barbell_shadow_strategies.py", deploy_mod.BARBELL_RUNTIME_PATHS)
        self.assertIn("tests/test_pcl095_top5_fastloop_dsr_and_wave8_tracks.py", dm)
        self.assertIn("tests/test_pcl095_top5_fastloop_dsr_and_wave8_tracks.py", deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE)

        # Allowed public hosts include Wave-8 unauthenticated hosts
        for h in ("www.okx.com", "api.bybit.com", "www.boxofficemojo.com", "api.steampowered.com"):
            self.assertIn(h, bsa.ALLOWED_PUBLIC_HOSTS)

        # PermissionGate allows all PCL-095 touched non-protected files
        paa_cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        gate = PermissionGate(paa_cfg)
        touched = [
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "src/polymarket_research/sleeve_registry.py",
            "src/polymarket_research/tournament_graduation_evaluator.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl095_top5_fastloop_dsr_and_wave8_tracks.py",
        ]
        ok, violations = gate.inspect_candidate_diff(touched, "")
        self.assertTrue(ok, f"PermissionGate rejected: {violations}")

    def test_02_fast_clob_books_batch_chunk_100_fallback_and_live_fast_refresh(self) -> None:
        calls = []

        def _fake_http(url, method="GET", body=None, timeout=10.0):
            calls.append(len(body))
            return [
                {"asset_id": row["token_id"], "bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}]}
                for row in body
            ]

        toks = [f"TOK_{i}" for i in range(150)]
        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            got = bsa.fetch_clob_books_batch(toks, 1_800_000_000.0, chunk_size=100, max_workers=2)
        self.assertEqual(len(got), 150)
        self.assertEqual(sorted(calls, reverse=True), [100, 50])

        # Verify automatic 40-token sub-chunk fallback when 100-token chunk errors
        fb_calls = []

        def _fail_large(url, method="GET", body=None, timeout=10.0):
            fb_calls.append(len(body))
            if len(body) > 40:
                raise RuntimeError("HTTP 413 simulated")
            return [
                {"asset_id": row["token_id"], "bids": [{"price": "0.40", "size": "50"}], "asks": [{"price": "0.42", "size": "50"}]}
                for row in body
            ]

        with mock.patch.object(bsa, "_http_json", side_effect=_fail_large):
            got_fb = bsa.fetch_clob_books_batch(toks[:100], 1_800_000_000.0, chunk_size=100, max_workers=1)
        self.assertEqual(len(got_fb), 100)
        self.assertEqual(fb_calls, [100, 40, 40, 20])

        # Verify run_live_fast_refresh updates barbell_live_fair_probs.json without incrementing cycle_count
        with tempfile.TemporaryDirectory() as tmp:
            arena = bsa.BarbellShadowArena(out_dir=Path(tmp))
            self.assertTrue(arena.run_live_fast_refresh().get("skipped"))
            now_ts = datetime.now(tz=timezone.utc).timestamp()
            end_iso = datetime.fromtimestamp(now_ts + 3.0 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            arena._deribit_cache = (
                now_ts,
                {"BTC": {"spot": 100_000.0, "options": [(2.0, 95_000.0, 0.55), (3.0, 100_000.0, 0.52), (4.0, 105_000.0, 0.50)], "ts": now_ts}},
            )
            mkt = {
                "id": "M_FAST_BTC",
                "conditionId": "0x" + "a" * 64,
                "question": "Will the price of Bitcoin be above $100,000 on December 10?",
                "outcomes": ["Yes", "No"],
                "clobTokenIds": ["TY_FAST", "TN_FAST"],
                "endDate": end_iso,
                "volumeNum": 50_000.0,
                "feesEnabled": False,
            }
            yb, nb = _mk_pair("TY_FAST", "TN_FAST", 0.48, 0.50, ts=now_ts)
            arena._last_live_refresh_ctx = {
                "saved_ts": now_ts,
                "live_tokens": ["TY_FAST", "TN_FAST"],
                "crypto_pool": [mkt],
                "crypto_barrier_markets": [],
                "equity_pool": [],
                "metar_pool": [],
                "esports_events": [],
                "ufc_events": [],
                "tennis_events": [],
                "macro_events": [],
                "sport_evs": [],
                "prop_markets": [],
                "t5j_events": [],
            }
            before_cycle = arena.state["cycle_count"]
            with mock.patch.object(arena, "_eval_t9k_multi_venue_crypto_smile") as m_shadow:
                fres = arena.run_live_fast_refresh(books_override={"TY_FAST": yb, "TN_FAST": nb})
                m_shadow.assert_not_called()
            self.assertTrue(fres["fast_refresh"])
            self.assertEqual(arena.state["cycle_count"], before_cycle)
            fp_path = Path(tmp) / "barbell_live_fair_probs.json"
            self.assertTrue(fp_path.exists())
            fp_doc = json.loads(fp_path.read_text(encoding="utf-8"))
            self.assertIn("M_FAST_BTC", fp_doc["markets"])

    def test_03_dsr_bh_fdr_and_regime_split_holdout_guards(self) -> None:
        # DSR < 4 clusters unavailable
        self.assertFalse(compute_deflated_sharpe_ratio([1.0, 2.0, 3.0], n_trials=88)["available"])
        low_pnls = [1.0, -0.8, 1.2, -0.5, 0.9, -0.4, 1.1, -0.6, 0.8, -0.3]
        high_pnls = [5.0, 4.5, 5.2, 4.8, 5.1, 4.9, 5.3, 4.7, 5.0, 4.6]
        d_lo = compute_deflated_sharpe_ratio(low_pnls, n_trials=1)
        d_hi = compute_deflated_sharpe_ratio(high_pnls, n_trials=1)
        self.assertGreater(d_hi["dsr_prob"], d_lo["dsr_prob"])
        # Penalizes multiple testing M=88 vs M=1
        d_m1 = compute_deflated_sharpe_ratio(low_pnls, n_trials=1)
        d_m88 = compute_deflated_sharpe_ratio(low_pnls, n_trials=88)
        self.assertLess(d_m88["dsr_prob"], d_m1["dsr_prob"])
        self.assertGreater(d_m88["sr0_benchmark"], 0.0)

        # Regime-split orders strictly by `min_opened_ts`, NOT `max_closed_ts`!
        base = 1_800_000_000.0
        # 5 huge winners ALL opened Day 0 (staggered late expiries Day 10..14!)
        # 5 small losers ALL opened Day 6 (early expiries Day 7!)
        crash_cohort = [
            {"cluster_id": f"W{i}", "pnl_15x": 40.0, "min_opened_ts": base + i * 3600.0, "max_closed_ts": base + (10 + i) * 86400.0}
            for i in range(5)
        ] + [
            {"cluster_id": f"L{i}", "pnl_15x": -2.0, "min_opened_ts": base + 6 * 86400.0 + i * 3600.0, "max_closed_ts": base + 7 * 86400.0}
            for i in range(5)
        ]
        rs_fail = compute_regime_split_holdout(crash_cohort)
        self.assertTrue(rs_fail["available"])
        self.assertEqual(rs_fail["first_half_15x_usd"], 200.0)
        self.assertEqual(rs_fail["second_half_15x_usd"], -10.0)
        self.assertFalse(rs_fail["both_halves_positive"])
        self.assertFalse(rs_fail["single_regime_burst_warning"])

        # Burst warning if all clusters opened within < 48h
        burst = [
            {"cluster_id": f"B{i}", "pnl_15x": 5.0, "min_opened_ts": base + i * 1800.0, "max_closed_ts": base + (i + 1) * 86400.0}
            for i in range(6)
        ]
        rs_burst = compute_regime_split_holdout(burst)
        self.assertTrue(rs_burst["both_halves_positive"])
        self.assertTrue(rs_burst["single_regime_burst_warning"])

        # BH-FDR across 88 trials passes extreme edge, rejects borderline noise
        t_out = {
            "STRONG": {"multiple_testing": compute_deflated_sharpe_ratio([10.0, 9.8, 10.2, 9.9, 10.1, 10.0, 9.7, 10.3, 10.1, 9.9], n_trials=88)},
            "NOISE": {"multiple_testing": compute_deflated_sharpe_ratio([2.0, -1.5, 2.2, -1.8, 1.9, -1.2, 2.1, -1.6], n_trials=88)},
        }
        summ = apply_multiple_testing_controls(t_out, n_trials=88, alpha=0.05)
        self.assertIn("STRONG", summ["bh_fdr_pass_tracks"])
        self.assertNotIn("NOISE", summ["bh_fdr_pass_tracks"])
        self.assertTrue(t_out["STRONG"]["multiple_testing"]["bh_fdr_pass"])
        self.assertFalse(t_out["NOISE"]["multiple_testing"]["bh_fdr_pass"])

    def test_04_cornish_fisher_inverse_math_and_t9j_guards(self) -> None:
        # Exact BS identity at g1=0, g2=0
        s0, k0, sig, tte = 500.0, 510.0, 0.18, 7.0
        t_yr = tte / 365.0
        d2 = (math.log(s0 / k0) - 0.5 * sig * sig * t_yr) / (sig * math.sqrt(t_yr))
        p_cf0 = cornish_fisher_digital_above_prob(spot=s0, strike=k0, iv_annual=sig, tte_days=tte, skew_gamma1=0.0, excess_kurt_gamma2=0.0)
        self.assertAlmostEqual(p_cf0, norm_cdf(d2), places=9)

        # Left skew (^SKEW=147 -> g1=-0.47): higher ATM P(S_T > S_0), higher left-tail crash P(S_T < K_low)
        g1 = skew_index_to_gamma1(147.0)
        self.assertAlmostEqual(g1, -0.47, places=4)
        p_atm_0 = cornish_fisher_digital_above_prob(spot=100.0, strike=100.0, iv_annual=0.20, tte_days=7.0, skew_gamma1=0.0)
        p_atm_sk = cornish_fisher_digital_above_prob(spot=100.0, strike=100.0, iv_annual=0.20, tte_days=7.0, skew_gamma1=g1)
        self.assertGreater(p_atm_sk, p_atm_0)
        p_otm_0 = cornish_fisher_digital_above_prob(spot=100.0, strike=93.0, iv_annual=0.20, tte_days=7.0, skew_gamma1=0.0)
        p_otm_sk = cornish_fisher_digital_above_prob(spot=100.0, strike=93.0, iv_annual=0.20, tte_days=7.0, skew_gamma1=g1)
        self.assertLess(p_otm_sk, p_otm_0)

        # Strict monotonicity across strikes even with extreme skew/kurtosis
        strikes = [80.0 + 2.0 * i for i in range(21)]
        probs = [
            cornish_fisher_digital_above_prob(spot=100.0, strike=k, iv_annual=0.25, tte_days=10.0, skew_gamma1=-0.60, excess_kurt_gamma2=1.50)
            for k in strikes
        ]
        for a, b in zip(probs, probs[1:]):
            self.assertGreaterEqual(a, b)

        # Weekday Tuesday 15:00 UTC passes; Saturday UTC blocked; touch barrier & tail blocked
        tue_ts = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc).timestamp()
        sat_ts = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc).timestamp()
        yb, nb = _mk_pair("Y", "N", 0.36, 0.39, ts=tue_ts)
        c_ok = evaluate_t9j_equity_commodity_midrange_skew_rv(
            asset="SPY", factor_bucket="EQUITY_INDEX", event_id="E1", market_id="M1",
            question="Will SPY close above $600 on December 11?", expiry_date_tag="2026-12-11",
            spot=600.0, strike=600.0, iv_annual=0.16, tte_days=3.0, direction="UP",
            yes_book=yb, no_book=nb, volume_usd=10_000.0, fees_enabled=False, fee_type="zero_fees",
            skew_gamma1=-0.45, now_ts=tue_ts,
        )
        self.assertIsNotNone(c_ok)
        self.assertEqual(c_ok["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c_ok["side"], "YES")

        # Weekend veto
        self.assertIsNone(evaluate_t9j_equity_commodity_midrange_skew_rv(
            asset="SPY", factor_bucket="EQUITY_INDEX", event_id="E1", market_id="M1",
            question="Will SPY close above $600 on December 11?", expiry_date_tag="2026-12-11",
            spot=600.0, strike=600.0, iv_annual=0.16, tte_days=3.0, direction="UP",
            yes_book=yb, no_book=nb, volume_usd=10_000.0, fees_enabled=False, fee_type="zero_fees",
            skew_gamma1=-0.45, now_ts=sat_ts,
        ))
        # Touch barrier veto
        self.assertIsNone(evaluate_t9j_equity_commodity_midrange_skew_rv(
            asset="SPY", factor_bucket="EQUITY_INDEX", event_id="E1", market_id="M1",
            question="Will SPY hit $600 before December 11?", expiry_date_tag="2026-12-11",
            spot=600.0, strike=600.0, iv_annual=0.16, tte_days=3.0, direction="UP",
            yes_book=yb, no_book=nb, volume_usd=10_000.0, fees_enabled=False, fee_type="zero_fees",
            now_ts=tue_ts,
        ))
        # Tail >= 0.88 veto
        yt_b, nt_b = _mk_pair("Y", "N", 0.90, 0.92, ts=tue_ts)
        self.assertIsNone(evaluate_t9j_equity_commodity_midrange_skew_rv(
            asset="SPY", factor_bucket="EQUITY_INDEX", event_id="E1", market_id="M1",
            question="Will SPY close above $550 on December 11?", expiry_date_tag="2026-12-11",
            spot=600.0, strike=550.0, iv_annual=0.16, tte_days=3.0, direction="UP",
            yes_book=yt_b, no_book=nt_b, volume_usd=10_000.0, fees_enabled=False, fee_type="zero_fees",
            now_ts=tue_ts,
        ))

    def test_05_multi_venue_bl_consensus_t9k_and_trx_shadow_isolation(self) -> None:
        cons = compute_multi_venue_bl_consensus({"DERIBIT": 0.56, "OKX": 0.54, "BYBIT": 0.58})
        self.assertEqual(cons["p_median"], 0.56)
        self.assertAlmostEqual(cons["dispersion"], 0.04, places=5)
        self.assertAlmostEqual(cons["half_width"], 0.03, places=5)
        # Veto dispersion > 0.08
        self.assertIsNone(compute_multi_venue_bl_consensus({"DERIBIT": 0.45, "OKX": 0.60}))
        # Veto < 2 venues
        self.assertIsNone(compute_multi_venue_bl_consensus({"DERIBIT": 0.56}, min_venues=2))

        yb, nb = _mk_pair("Y", "N", 0.43, 0.46)
        c_btc = evaluate_t9k_multi_venue_crypto_smile_consensus(
            asset="BTC", event_id="E_BTC", market_id="M_BTC",
            question="Will Bitcoin be above $100,000 on December 12?", expiry_date_tag="2026-12-12",
            tte_days=4.0, probs_by_venue={"DERIBIT": 0.57, "OKX": 0.55, "BYBIT": 0.58},
            yes_book=yb, no_book=nb, volume_usd=25_000.0, fees_enabled=False, fee_type="zero_fees",
        )
        self.assertIsNotNone(c_btc)
        self.assertEqual(c_btc["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c_btc["side"], "YES")

        # TRX single-venue accepted when min_venues=1, parsed cleanly, AND excluded from live T4C
        self.assertIn("TRX", bsa.DERIBIT_USDC_LINEAR_ASSETS)
        pt = parse_altcoin_question("Will Tron (TRX) be above $0.30 on Dec 15?")
        self.assertIsNotNone(pt)
        self.assertEqual(pt[0], "TRX")
        c_trx = evaluate_t9k_multi_venue_crypto_smile_consensus(
            asset="TRX", event_id="E_TRX", market_id="M_TRX",
            question="Will Tron (TRX) be above $0.30 on Dec 15?", expiry_date_tag="2026-12-15",
            tte_days=4.0, probs_by_venue={"DERIBIT": 0.58}, min_venues=1,
            yes_book=yb, no_book=nb, volume_usd=12_000.0, fees_enabled=False, fee_type="zero_fees",
        )
        self.assertIsNotNone(c_trx)

        with tempfile.TemporaryDirectory() as tmp:
            arena = bsa.BarbellShadowArena(out_dir=Path(tmp))
            now_ts = 1_800_000_000.0
            end_iso = datetime.fromtimestamp(now_ts + 4 * 86400, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            m_trx = {
                "id": "M_TRX_ISO", "conditionId": "0x" + "b" * 64,
                "question": "Will Tron (TRX) be above $0.30 on Dec 15?",
                "outcomes": ["Yes", "No"], "clobTokenIds": ["Y", "N"],
                "endDate": end_iso, "volumeNum": 15_000.0, "feesEnabled": False,
            }
            ds_trx = {"TRX": {"spot": 0.31, "options": [(3.0, 0.28, 0.60), (4.0, 0.30, 0.58), (5.0, 0.32, 0.56)], "ts": now_ts}}
            arena._eval_t4c_midrange_deribit_market(m_trx, eid="E_TRX", books={"Y": yb, "N": nb}, deribit_snap=ds_trx, now_ts=now_ts)
            self.assertNotIn("M_TRX_ISO", arena._live_fair_probs_cache)

    def test_06_t9l_sibling_validated_liquidity_snapback(self) -> None:
        yb, nb = _mk_pair("Y", "N", 0.35, 0.41)  # mid_now = 0.38 after -12c drop from 0.50; spread=0.06
        c = evaluate_t9l_sibling_validated_liquidity_snapback(
            event_id="EV_POL", market_id="M_SNAP", question="Will Candidate A win nomination?",
            hour_tag="20261207T18", mid_prev=0.50, mid_now=0.38,
            sibling_abs_moves=[0.005, 0.010, 0.002],
            yes_book=yb, no_book=nb, volume_delta_usd=400.0, volume_24h_usd=24_000.0,
            tte_hours=48.0, fees_enabled=False, fee_type="politics_fees",
        )
        self.assertIsNotNone(c)
        self.assertEqual(c["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(c["sub_engine"], "SNAPBACK_DOWN_FADE_MAKER")
        self.assertEqual(c["side"], "YES")

        # Veto: sibling moved >= 1.5c (broad news, not fat-finger!)
        self.assertIsNone(evaluate_t9l_sibling_validated_liquidity_snapback(
            event_id="EV_POL", market_id="M_SNAP", question="Will Candidate A win nomination?",
            hour_tag="20261207T18", mid_prev=0.50, mid_now=0.38,
            sibling_abs_moves=[0.005, 0.025], yes_book=yb, no_book=nb,
            volume_delta_usd=400.0, volume_24h_usd=24_000.0, tte_hours=48.0,
            fees_enabled=False, fee_type="politics_fees",
        ))
        # Veto: volume surge > 5x hourly avg (hourly avg=1000, delta=6000)
        self.assertIsNone(evaluate_t9l_sibling_validated_liquidity_snapback(
            event_id="EV_POL", market_id="M_SNAP", question="Will Candidate A win nomination?",
            hour_tag="20261207T18", mid_prev=0.50, mid_now=0.38,
            sibling_abs_moves=[0.004, 0.008], yes_book=yb, no_book=nb,
            volume_delta_usd=6000.0, volume_24h_usd=24_000.0, tte_hours=48.0,
            fees_enabled=False, fee_type="politics_fees",
        ))
        # Veto: 500 bps fee tier (`sports_fees_v3`)
        self.assertIsNone(evaluate_t9l_sibling_validated_liquidity_snapback(
            event_id="EV_POL", market_id="M_SNAP", question="Will Candidate A win nomination?",
            hour_tag="20261207T18", mid_prev=0.50, mid_now=0.38,
            sibling_abs_moves=[0.004, 0.008], yes_book=yb, no_book=nb,
            volume_delta_usd=400.0, volume_24h_usd=24_000.0, tte_hours=48.0,
            fees_enabled=True, fee_type="sports_fees_v3",
        ))
        # Veto: tte_hours < 2.0
        self.assertIsNone(evaluate_t9l_sibling_validated_liquidity_snapback(
            event_id="EV_POL", market_id="M_SNAP", question="Will Candidate A win nomination?",
            hour_tag="20261207T18", mid_prev=0.50, mid_now=0.38,
            sibling_abs_moves=[0.004, 0.008], yes_book=yb, no_book=nb,
            volume_delta_usd=400.0, volume_24h_usd=24_000.0, tte_hours=1.5,
            fees_enabled=False, fee_type="zero_fees",
        ))

    def test_07_t9e_kalshi_oracle_429_retention_and_scenario_wall(self) -> None:
        yb, nb = _mk_pair("Y", "N", 0.58, 0.61)
        c_rt = evaluate_t9e_kalshi_movies_tech_ndx_oracle(
            sub_domain="RT_SCORE", date_tag="2026-12-21", event_id="E_RT", market_id="M_RT",
            question="Will Dune: Part Three Rotten Tomatoes score be above 72%?",
            kalshi_ticker="KXRT-DUNE-72", kalshi_yes_bid=0.72, kalshi_yes_ask=0.74,
            yes_book=yb, no_book=nb, volume_usd=8000.0, tte_days=14.0,
            fees_enabled=False, fee_type="culture_fees",
        )
        self.assertIsNotNone(c_rt)
        self.assertEqual(c_rt["execution_mode"], "POST_ONLY_MAKER")
        # Reject audience / popcornmeter & TTE > 45d
        self.assertIsNone(evaluate_t9e_kalshi_movies_tech_ndx_oracle(
            sub_domain="RT_SCORE", date_tag="2026-12-21", event_id="E_RT", market_id="M_RT",
            question="Will Dune Popcornmeter audience score be above 80%?",
            kalshi_ticker="KXRT-DUNE-80", kalshi_yes_bid=0.72, kalshi_yes_ask=0.74,
            yes_book=yb, no_book=nb, volume_usd=8000.0, tte_days=14.0,
            fees_enabled=False, fee_type="culture_fees",
        ))
        self.assertIsNone(evaluate_t9e_kalshi_movies_tech_ndx_oracle(
            sub_domain="TSLA_DELIV", date_tag="2027_Q1", event_id="E_TSLA", market_id="M_TSLA",
            question="Will Tesla deliver above 225,000 vehicles in Q1 2027?",
            kalshi_ticker="KXTSLA-27APR-225000", kalshi_yes_bid=0.72, kalshi_yes_ask=0.74,
            yes_book=yb, no_book=nb, volume_usd=8000.0, tte_days=90.0,
            fees_enabled=False, fee_type="finance_prices_fees",
        ))

        # HTTP 429 retains prior cache
        prev = {"rt_score": [{"ticker": "KXRT-CACHED"}], "ndx_close": [], "tsla_deliv": []}
        he_429 = urllib.error.HTTPError("https://api.elections.kalshi.com", 429, "Too Many Requests", {}, io.BytesIO(b""))
        with mock.patch.object(bsa, "_http_json", side_effect=he_429):
            out = bsa.fetch_kalshi_wave8_movies_tech_ndx_snapshot(1_800_000_000.0, prev_snap=prev, sleep_sec=0.0)
        self.assertEqual(out["rt_score"], [{"ticker": "KXRT-CACHED"}])

        # Scenario Wall never misroutes movie titles containing Kxxx words into WEATHER!
        fk_rt, _ = resolve_non_r0_macro_factor_direction({
            "track_id": "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE",
            "sleeve": "BARBELL_T9E_KALSHI_MOVIES_NDX",
            "factor_key": "KW8_RT_SCORE:EV99",
            "sub_domain": "RT_SCORE",
            "question": "Will KATE and Gold Rotten Tomatoes score be above 75%?",
            "side": "YES",
            "event_id": "EV99",
        })
        self.assertEqual(fk_rt, "CULTURE:MEDIA:EV99")

    def test_08_r0_36_box_office_mojo_actuals_and_steam_peak_lock(self) -> None:
        # 1. Estimate page (all rows marked `mojo-annotation-isEstimated`) -> strictly rejected
        est_html = (
            "<html><head><title>2026 Weekend 49</title></head><body><h1>2026 Weekend 49</h1><table>"
            '<tr class="mojo-annotation-isEstimated"><td class="mojo-field-type-release"><a href="/release/rl1">Alpha Strike</a></td>'
            '<td class="mojo-field-type-money">$50,000,000</td></tr>'
            "</table></body></html>"
        )
        p_est = parse_box_office_mojo_weekend_html(est_html, require_actuals=True)
        self.assertFalse(p_est["is_actual"])
        self.assertEqual(p_est["rows"], [])

        # 2. Finalized actuals page WITH BOM `<select><option>Weekend Estimates</option></select>` dropdown
        #    and 1 delayed indie estimated row (row 5) + `weeks_in_release` column
        act_html = (
            "<html><head><title>Domestic 2026 Weekend 48</title></head><body>"
            '<select><option value="/weekend/2026W48/estimates/">Weekend Estimates</option></select>'
            "<h1>2026 Weekend 48</h1><table>"
            '<tr><td class="mojo-field-type-positive_integer">1</td>'
            '<td class="mojo-field-type-release"><a href="/release/rl1">Dune Messiah</a></td>'
            '<td class="mojo-field-type-money">$56,222,186</td>'
            '<td class="mojo-field-type-positive_integer">4,000</td>'
            '<td class="mojo-field-type-money">$14,055</td>'
            '<td class="mojo-field-type-money">$56,222,186</td>'
            '<td class="mojo-field-type-positive_integer">1</td></tr>'
            '<tr><td class="mojo-field-type-positive_integer">2</td>'
            '<td class="mojo-field-type-release"><a href="/release/rl2">Hunger Games Reaping</a></td>'
            '<td class="mojo-field-type-money">$21,750,000</td>'
            '<td class="mojo-field-type-positive_integer">3,500</td>'
            '<td class="mojo-field-type-money">$6,214</td>'
            '<td class="mojo-field-type-money">$267,845,566</td>'
            '<td class="mojo-field-type-positive_integer">3</td></tr>'
            '<tr><td class="mojo-field-type-release"><a href="/release/rl3">Movie Three</a></td><td class="mojo-field-type-money">$8,100,000</td></tr>'
            '<tr><td class="mojo-field-type-release"><a href="/release/rl4">Movie Four</a></td><td class="mojo-field-type-money">$6,200,000</td></tr>'
            '<tr class="mojo-annotation-isEstimated"><td class="mojo-field-type-release"><a href="/release/rl5">Tiny Indie</a></td><td class="mojo-field-type-money">$100,000</td></tr>'
            "</table></body></html>"
        )
        p_act = parse_box_office_mojo_weekend_html(act_html, require_actuals=True)
        self.assertTrue(p_act["is_actual"])
        titles = [r["title"] for r in p_act["rows"]]
        self.assertIn("Dune Messiah", titles)
        self.assertNotIn("Tiny Indie", titles)
        self.assertEqual(p_act["rows"][0]["weeks_in_release"], 1)
        self.assertEqual(p_act["rows"][1]["weeks_in_release"], 3)

        now_ts = 1_800_000_000.0
        past_iso = datetime.fromtimestamp(now_ts - 7200.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        yb, nb = _mk_pair("Y_DUNE", "N_DUNE", 0.94, 0.96, ts=now_ts)
        yb2, nb2 = _mk_pair("Y_HG", "N_HG", 0.94, 0.96, ts=now_ts)
        yb3, nb3 = _mk_pair("Y_BUF", "N_BUF", 0.94, 0.96, ts=now_ts)
        yb4, nb4 = _mk_pair("Y_STM", "N_STM", 0.92, 0.95, ts=now_ts)
        yb5, nb5 = _mk_pair("Y_STM_NO", "N_STM_NO", 0.10, 0.12, ts=now_ts)
        mkts = [
            # Valid Week-1 opening weekend lock ($56.22M >= $50M * 1.02)
            {"id": "M_DUNE", "conditionId": "0x" + "1" * 64, "question": "Will Dune Messiah opening weekend box office gross over $50 million?", "_official_source_tag": "box_office_mojo", "outcomes": ["Yes", "No"], "clobTokenIds": ["Y_DUNE", "N_DUNE"], "endDate": past_iso, "feesEnabled": False},
            # Blocked: week-3 film matched against "opening weekend" question!
            {"id": "M_HG", "conditionId": "0x" + "2" * 64, "question": "Will Hunger Games Reaping opening weekend box office gross below $30 million?", "_official_source_tag": "box_office_mojo", "outcomes": ["Yes", "No"], "clobTokenIds": ["Y_HG", "N_HG"], "endDate": past_iso, "feesEnabled": False},
            # Blocked: inside 2% revision buffer ($56.22M vs $56.0M)
            {"id": "M_BUF", "conditionId": "0x" + "3" * 64, "question": "Will Dune Messiah opening weekend box office gross over $56 million?", "_official_source_tag": "box_office_mojo", "outcomes": ["Yes", "No"], "clobTokenIds": ["Y_BUF", "N_BUF"], "endDate": past_iso, "feesEnabled": False},
            # Valid Steam peak YES lock (1,200,000 >= 1,000,000 * 1.02)
            {"id": "M_STM", "conditionId": "0x" + "4" * 64, "question": "Will Counter Strike 2 reach over 1 million peak concurrent players on Steam?", "outcomes": ["Yes", "No"], "clobTokenIds": ["Y_STM", "N_STM"], "endDate": past_iso, "feesEnabled": False},
            # Blocked: NEVER locks NO when Steam current count < K!
            {"id": "M_STM_NO", "conditionId": "0x" + "5" * 64, "question": "Will Counter Strike 2 reach over 2 million peak concurrent players on Steam?", "outcomes": ["Yes", "No"], "clobTokenIds": ["Y_STM_NO", "N_STM_NO"], "endDate": past_iso, "feesEnabled": False},
        ]
        books = {
            "Y_DUNE": yb, "N_DUNE": nb, "Y_HG": yb2, "N_HG": nb2,
            "Y_BUF": yb3, "N_BUF": nb3, "Y_STM": yb4, "N_STM": nb4,
            "Y_STM_NO": yb5, "N_STM_NO": nb5,
        }
        cands = evaluate_r0_36_box_office_and_steam_locks(
            mkts, p_act, {"counter strike 2": 1_200_000}, books,
            now_ts=now_ts, extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        hit_mids = {c["market_id"]: c["side"] for c in cands}
        self.assertEqual(hit_mids, {"M_DUNE": "YES", "M_STM": "YES"})

    def test_09_end_to_end_arena_cycle_and_88_track_scorecard(self) -> None:
        t0 = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc).timestamp()
        end_4d = datetime.fromtimestamp(t0 + 4 * 86400, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with tempfile.TemporaryDirectory() as tmp:
            arena = bsa.BarbellShadowArena(out_dir=Path(tmp))
            ev_snap = {
                "id": "EV_SNAP_1", "title": "Nomination Race",
                "markets": [
                    {"id": "MS1", "conditionId": "0x" + "c" * 64, "question": "Will Alice win nomination?", "outcomes": ["Yes", "No"], "clobTokenIds": ["YS1", "NS1"], "endDate": end_4d, "volumeNum": 20_000.0, "volume24hr": 24_000.0, "feesEnabled": False, "feeType": "politics_fees"},
                    {"id": "MS2", "conditionId": "0x" + "d" * 64, "question": "Will Bob win nomination?", "outcomes": ["Yes", "No"], "clobTokenIds": ["YS2", "NS2"], "endDate": end_4d, "volumeNum": 20_000.0, "volume24hr": 24_000.0, "feesEnabled": False, "feeType": "politics_fees"},
                    {"id": "MS3", "conditionId": "0x" + "e" * 64, "question": "Will Carol win nomination?", "outcomes": ["Yes", "No"], "clobTokenIds": ["YS3", "NS3"], "endDate": end_4d, "volumeNum": 20_000.0, "volume24hr": 24_000.0, "feesEnabled": False, "feeType": "politics_fees"},
                ],
            }
            ys1, ns1 = _mk_pair("YS1", "NS1", 0.49, 0.51, ts=t0)
            ys2, ns2 = _mk_pair("YS2", "NS2", 0.29, 0.31, ts=t0)
            ys3, ns3 = _mk_pair("YS3", "NS3", 0.19, 0.21, ts=t0)
            arena.run_cycle_with_data(
                now_ts=t0, top_events=[ev_snap], newest_markets=[], disputed_markets=[],
                books={"YS1": ys1, "NS1": ns1, "YS2": ys2, "NS2": ns2, "YS3": ys3, "NS3": ns3},
                deribit_snap={}, espn_games=[], xtracker_windows=[], hrrr_max_c={}, reward_pools={}, clob_delays={},
            )
            # Cycle 2 (+180s): MS1 drops -12c (0.50 -> 0.38) while MS2 & MS3 stay flat!
            t1 = t0 + 180.0
            ys1_d, ns1_d = _mk_pair("YS1", "NS1", 0.35, 0.41, ts=t1)
            arena.run_cycle_with_data(
                now_ts=t1, top_events=[ev_snap], newest_markets=[], disputed_markets=[],
                books={"YS1": ys1_d, "NS1": ns1_d, "YS2": ys2, "NS2": ns2, "YS3": ys3, "NS3": ns3},
                deribit_snap={}, espn_games=[], xtracker_windows=[], hrrr_max_c={}, reward_pools={}, clob_delays={},
            )
            tr_9l = arena.state["tracks"]["T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK"]
            self.assertGreaterEqual(len(tr_9l["resting_quotes"]) + len(tr_9l["open_positions"]), 1)

            rep = evaluate_barbell_graduation(arena.state, now_ts=t1)
            self.assertEqual(len(rep["tracks"]), 88)
            self.assertIn("multiple_testing_summary", rep)
            self.assertEqual(rep["multiple_testing_summary"]["n_trials"], 88)
            self.assertIn("regime_split_holdout_15x", rep["tracks"]["T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK"]["gates"])


if __name__ == "__main__":
    unittest.main()
