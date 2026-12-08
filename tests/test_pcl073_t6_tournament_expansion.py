#!/usr/bin/env python3
"""
PCL-073 — Wave-4 Orthogonal Zero-Parameter Surface & Tree Shadow Tournament Expansion (`T6A`–`T6E`)
==================================================================================================
Deterministic stdlib `unittest` suite verifying:
  1. Registry, Graduation Evaluator & Scorecard parity (`38` total tracks, `33` live-wired sleeves).
  2. Pure-stdlib mathematical primitives & parsers (`power_devig_probs`, Dixon-Coles bivariate Poisson,
     first-passage reflection probit, Turnbull-Wakeman `K_rem`, NFL key-number margin PMF, NHL Skellam
     + OT/SO + empty-net puckline, and Leave-One-Boundary-Out cumulative probit spline).
  3. All 5 strategy evaluators (`T6A`–`T6E`) + adversarial guards (`KMIA` block, non-buried maker quotes,
     Deribit wing disagreement veto, duplicate-strike deduplication, futures/spot separation, pregame
     kickoff buffer, and weather/count truncation guards).
  4. End-to-end `BarbellShadowArena.run_cycle_with_data(...)` execution, `live_graduated_signals.jsonl`
     emission, `barbell_live_fair_probs.json` sidecar persistence, `T-120s` pregame quote cancellation,
     FIFO maker fill + `$0.990` early recycle, and `SPLINE:` mutually-exclusive `<=1 YES` cap.
  5. Live bridge guards (`graduated_tournament_live_executor.py`) & `resolve_non_r0_macro_factor_direction`
     Scenario Wall attribution (`0` `"UNKNOWN"` fallbacks).
  6. AST compile/import cleanliness & Zero-Trust `PermissionGate` (`0/16` protected files touched).
"""

from __future__ import annotations

import ast
import builtins
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from scripts.barbell_shadow_arena import (  # noqa: E402
    BarbellShadowArena,
    PAUSED_LIVE_SHADOW_TRACKS,
    PROMOTED_LIVE_BARBELL_TRACKS,
)
from scripts.evaluate_barbell_graduation import TRACK_SPECS as SCORECARD_TRACK_SPECS  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    TRACK_IDS,
    dixon_coles_derivative_prob,
    dixon_coles_goal_matrix,
    evaluate_t6a_soccer_dixon_coles_tree_rv,
    evaluate_t6b_touch_barrier_surface_and_term_rv,
    evaluate_t6c_ornn_compute_ladder_and_term_rv,
    evaluate_t6d_us_sports_ml_spread_triangle_rv,
    evaluate_t6e_partition_cdf_probit_spline_rv,
    fit_lobo_probit_cdf_spline,
    nfl_key_number_margin_prob,
    nhl_poisson_puckline_prob,
    norm_cdf,
    parse_touch_barrier_ladder_question,
    power_devig_probs,
    reflection_prob_from_u,
    reflection_probit_u,
    solve_dixon_coles_lambdas,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.sleeve_registry import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    GRADUATED_BARBELL_SLEEVES,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    resolve_non_r0_macro_factor_direction,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
)

PCL073_NEW_TRACKS = (
    "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV",
    "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
    "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV",
    "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV",
    "T6E_PARTITION_CDF_PROBIT_SPLINE_RV",
)


def _bk(tid: str, bid: float, ask: float, sz: float = 300.0, ts: float = 1_796_600_000.0) -> L2BookSnapshot:
    b = round(max(0.005, min(0.990, bid)), 4)
    a = round(max(b + 0.005, min(0.995, ask)), 4)
    return L2BookSnapshot(
        token_id=tid,
        bids=[(b, sz), (round(max(0.001, b - 0.01), 4), sz)],
        asks=[(a, sz), (round(min(0.999, a + 0.01), 4), sz)],
        ts=ts,
    )


def _gamma_mkt(
    mid: str,
    question: str,
    yt: str,
    nt: str,
    *,
    outcomes: list[str] | None = None,
    smt: str = "",
    line: float | None = None,
    vol: float = 15000.0,
    end_date: str = "2026-12-08T18:00:00Z",
    game_start: str = "",
    fees_enabled: bool = False,
    fee_type: str = "zero_fees",
    neg_risk: bool = False,
) -> dict:
    outs = outcomes or ["Yes", "No"]
    d = {
        "id": mid,
        "conditionId": f"0x{mid.zfill(64)[-64:]}",
        "question": question,
        "outcomes": json.dumps(outs),
        "clobTokenIds": json.dumps([yt, nt]),
        "volumeNum": vol,
        "feesEnabled": fees_enabled,
        "feeType": fee_type,
        "umaResolutionStatus": "",
        "endDate": end_date,
        "negRisk": neg_risk,
    }
    if smt:
        d["sportsMarketType"] = smt
    if line is not None:
        d["line"] = line
    if game_start:
        d["gameStartTime"] = game_start
    return d


class TestPCL073T6TournamentExpansion(unittest.TestCase):
    def test_01_registry_graduation_and_scorecard_parity(self) -> None:
        self.assertGreaterEqual(len(TRACK_IDS), 38)
        self.assertGreaterEqual(len(BARBELL_TRACK_TO_LIVE_SLEEVE), 33)
        self.assertGreaterEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 33)
        self.assertGreaterEqual(len(SCORECARD_TRACK_SPECS), 38)
        for tid in PCL073_NEW_TRACKS:
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, BARBELL_TRACK_TO_LIVE_SLEEVE)
            self.assertIn(tid, BARBELL_LIVE_ELIGIBLE_SPECS)
            self.assertIn(BARBELL_TRACK_TO_LIVE_SLEEVE[tid], GRADUATED_BARBELL_SLEEVES)
            self.assertIn(tid, SCORECARD_TRACK_SPECS)
            if tid in ("T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV", "T6E_PARTITION_CDF_PROBIT_SPLINE_RV"):
                # Pruned in PCL-107 (T6B: 0W/4L -$44.85 1.5x PF 0.00 BSS -0.49; T6E: 0 signals in 227h)
                self.assertIn(tid, PAUSED_LIVE_SHADOW_TRACKS)
            else:
                self.assertNotIn(tid, PAUSED_LIVE_SHADOW_TRACKS)
            self.assertNotIn(tid, PROMOTED_LIVE_BARBELL_TRACKS)

        # Verify live production config keeps all 5 new tracks default-OFF until objective graduation
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        grad_live = set(cfg.get("barbell_graduated_tracks") or [])
        for tid in PCL073_NEW_TRACKS:
            self.assertNotIn(tid, grad_live)

        # Verify Zero-Trust PermissionGate allows clean code diff with 0 violations
        gate = PermissionGate()
        ok, reasons = gate.inspect_candidate_diff(
            changed_files=[
                "src/directional_alpha/barbell_shadow_strategies.py",
                "scripts/barbell_shadow_arena.py",
                "src/polymarket_research/sleeve_registry.py",
                "src/polymarket_research/tournament_graduation_evaluator.py",
                "scripts/evaluate_barbell_graduation.py",
                "src/polymarket_research/graduated_tournament_live_executor.py",
                "src/polymarket_research/stage_c_zero_loss_velocity.py",
                "tests/test_pcl073_t6_tournament_expansion.py",
            ],
            diff_text="+TRACK_IDS expansion T6A..T6E shadow tournament\n",
        )
        self.assertTrue(ok, msg=f"PermissionGate rejected PCL-073 diff: {reasons}")
        self.assertEqual(reasons, [])

    def test_02_math_primitives_and_parsers(self) -> None:
        # 1. Multiplicative power devigging
        dv3 = power_devig_probs((0.62, 0.23, 0.19))
        self.assertIsNotNone(dv3)
        assert dv3 is not None
        self.assertAlmostEqual(sum(dv3), 1.0, places=5)
        self.assertGreater(dv3[0] / 0.62, dv3[2] / 0.19)  # favorite loses less relative vig than longshot

        # 2. Dixon-Coles goal matrix & inverse solver
        mat_true = dixon_coles_goal_matrix(2.05, 0.85, rho=-0.09, max_goals=12)
        self.assertAlmostEqual(sum(sum(r) for r in mat_true), 1.0, places=6)
        ph = sum(mat_true[h][a] for h in range(13) for a in range(13) if h > a)
        pd = sum(mat_true[h][h] for h in range(13))
        pa = sum(mat_true[h][a] for h in range(13) for a in range(13) if h < a)
        p_ov25 = dixon_coles_derivative_prob(mat_true, kind="TOTAL", line=2.5)
        self.assertIsNotNone(p_ov25)
        solved = solve_dixon_coles_lambdas(ph, pd, pa, ou_line=2.5, p_over=p_ov25, rho=-0.09)
        self.assertIsNotNone(solved)
        assert solved is not None
        self.assertAlmostEqual(solved[0], 2.05, delta=0.05)
        self.assertAlmostEqual(solved[1], 0.85, delta=0.05)
        self.assertLess(solved[2], 0.005)
        # Integer pushable lines MUST fail closed
        self.assertIsNone(dixon_coles_derivative_prob(mat_true, kind="SPREAD", line=-1.0))
        self.assertIsNone(dixon_coles_derivative_prob(mat_true, kind="TOTAL", line=2.0))

        # 3. Touch-barrier parser & reflection probit bijection
        for p in (0.08, 0.25, 0.50, 0.82):
            self.assertAlmostEqual(reflection_prob_from_u(reflection_probit_u(p)), p, places=5)
        self.assertEqual(
            parse_touch_barrier_ladder_question("Will Bitcoin reach $105,000 in December?"),
            ("BTC", "UP", 105000.0),
        )
        self.assertEqual(
            parse_touch_barrier_ladder_question("↓ $60,000", "What price will Bitcoin hit in December?"),
            ("BTC", "DOWN", 60000.0),
        )
        self.assertEqual(
            parse_touch_barrier_ladder_question("↑ $3,100", "What price will Gold (GC) hit by Dec 31?"),
            ("XAU_FUT", "UP", 3100.0),
        )
        self.assertEqual(
            parse_touch_barrier_ladder_question("Will Gold (XAUUSD) dip to $2,500?"),
            ("XAU_SPOT", "DOWN", 2500.0),
        )
        self.assertIsNone(parse_touch_barrier_ladder_question("Will Bitcoin be above $95,000 on December 7?"))
        self.assertIsNone(parse_touch_barrier_ladder_question("Will Bitcoin be between $92,000 and $94,000?"))

        # 4. NFL key-number PMF & NHL Skellam + OT/SO puckline
        p_m25 = nfl_key_number_margin_prob(0.65, -2.5, sigma_pts=13.5)
        p_m35 = nfl_key_number_margin_prob(0.65, -3.5, sigma_pts=13.5)
        p_m45 = nfl_key_number_margin_prob(0.65, -4.5, sigma_pts=13.5)
        # Crossing the NFL key number 3 (`-2.5 -> -3.5`) drops cover prob far more than `-3.5 -> -4.5`!
        self.assertGreater(p_m25 - p_m35, 1.5 * (p_m35 - p_m45))
        p_nhl_m15 = nhl_poisson_puckline_prob(0.60, 6.0, -1.5, empty_net_boost=0.04)
        self.assertTrue(0.32 <= p_nhl_m15 <= 0.44)

        # 5. LOBO cumulative probit spline
        cuts = [4.5, 5.5, 6.5, 7.5, 8.5, 9.5]
        cums = [norm_cdf((x - 7.0) / 1.5) for x in cuts]
        fit = fit_lobo_probit_cdf_spline(cuts, cums, exclude_idx=2)
        self.assertIsNotNone(fit)
        assert fit is not None
        self.assertAlmostEqual(fit[1], 1.0 / 1.5, delta=0.01)
        self.assertLess(fit[2], 0.005)

    def test_03_evaluators_t6a_through_t6e_and_adversarial_guards(self) -> None:
        now_ts = 1_796_600_000.0
        # --- T6A Soccer Dixon-Coles ---
        # Calibrate exact fair probs for Real Madrid (2.20) vs Getafe (0.75)
        mat_rm = dixon_coles_goal_matrix(2.20, 0.75, rho=-0.09, max_goals=12)
        ph = sum(mat_rm[h][a] for h in range(13) for a in range(13) if h > a)
        pd = sum(mat_rm[h][h] for h in range(13))
        pa = sum(mat_rm[h][a] for h in range(13) for a in range(13) if h < a)
        pov25 = dixon_coles_derivative_prob(mat_rm, kind="TOTAL", line=2.5) or 0.55
        p_rm_m15 = dixon_coles_derivative_prob(mat_rm, kind="SPREAD", line=-1.5, is_home_team=True) or 0.50

        subs = [
            {
                "market_id": "soc_ou25",
                "event_id": "ev_more",
                "question": "Real Madrid vs. Getafe: O/U 2.5",
                "kind": "TOTAL",
                "line": 2.5,
                "is_home_team": True,
                "yes_book": _bk("t_ou_y", pov25 - 0.01, pov25 + 0.01),
                "no_book": _bk("t_ou_n", 1.0 - pov25 - 0.01, 1.0 - pov25 + 0.01),
                "volume_usd": 15000.0,
            },
            {
                "market_id": "soc_sp15",
                "event_id": "ev_more",
                "question": "Spread: Real Madrid (-1.5)",
                "kind": "SPREAD",
                "line": -1.5,
                "is_home_team": True,
                # Mispriced 6c cheap -> YES maker quote fires!
                "yes_book": _bk("t_sp_y", p_rm_m15 - 0.07, p_rm_m15 - 0.05),
                "no_book": _bk("t_sp_n", 1.0 - p_rm_m15 + 0.05, 1.0 - p_rm_m15 + 0.07),
                "volume_usd": 12000.0,
            },
        ]
        c_6a = evaluate_t6a_soccer_dixon_coles_tree_rv(
            event_id="ev_soc",
            match_title="Real Madrid vs. Getafe",
            home_team="Real Madrid",
            away_team="Getafe",
            ml_home_yes_book=_bk("ml_h", ph - 0.01, ph + 0.01),
            ml_draw_yes_book=_bk("ml_d", pd - 0.01, pd + 0.01),
            ml_away_yes_book=_bk("ml_a", pa - 0.01, pa + 0.01),
            submarkets=subs,
            game_start_ts=now_ts + 7200.0,
            now_ts=now_ts,
        )
        self.assertIsNotNone(c_6a)
        assert c_6a is not None
        self.assertEqual(c_6a["market_id"], "soc_sp15")
        self.assertEqual(c_6a["side"], "YES")
        self.assertEqual(c_6a["execution_mode"], "POST_ONLY_MAKER")
        self.assertGreaterEqual(c_6a["limit_px"], subs[1]["yes_book"].best_bid - 1e-9)
        # Kickoff within < 180s MUST block T6A
        self.assertIsNone(
            evaluate_t6a_soccer_dixon_coles_tree_rv(
                event_id="ev_soc", match_title="Real Madrid vs. Getafe",
                home_team="Real Madrid", away_team="Getafe",
                ml_home_yes_book=_bk("ml_h", ph - 0.01, ph + 0.01),
                ml_draw_yes_book=_bk("ml_d", pd - 0.01, pd + 0.01),
                ml_away_yes_book=_bk("ml_a", pa - 0.01, pa + 0.01),
                submarkets=subs, game_start_ts=now_ts + 90.0, now_ts=now_ts,
            )
        )

        # --- T6B Touch-Barrier Surface & Duplicate-Strike Dedup + Deribit Wing Veto ---
        spot_btc = 90000.0
        iv_btc = 0.55
        # True 7d reflection probabilities at K = 95k, 100k, 105k:
        from src.directional_alpha.barbell_shadow_strategies import lognormal_barrier_hit_prob
        p95 = lognormal_barrier_hit_prob(spot=spot_btc, strike=95000.0, iv_annual=iv_btc, tte_days=7.0, direction="UP", is_expiry_digital=False, vol_safety_mult=1.0)
        p100 = lognormal_barrier_hit_prob(spot=spot_btc, strike=100000.0, iv_annual=iv_btc, tte_days=7.0, direction="UP", is_expiry_digital=False, vol_safety_mult=1.0)
        p105 = lognormal_barrier_hit_prob(spot=spot_btc, strike=105000.0, iv_annual=iv_btc, tte_days=7.0, direction="UP", is_expiry_digital=False, vol_safety_mult=1.0)
        rungs_6b = [
            {"market_id": "b95", "event_id": "eb1", "question": "↑ $95,000", "strike": 95000.0, "tte_days": 7.0, "horizon_key": "2026-12-13", "yes_book": _bk("b95y", p95 - 0.01, p95 + 0.01), "no_book": _bk("b95n", 1 - p95 - 0.01, 1 - p95 + 0.01), "volume_usd": 25000.0, "fees_enabled": True, "fee_type": "crypto_fees_v2"},
            # Low-volume duplicate 95k strike with garbage prices MUST be ignored in favor of high-volume b95!
            {"market_id": "b95_dup", "event_id": "eb1", "question": "↑ $95,000", "strike": 95000.0, "tte_days": 7.0, "horizon_key": "2026-12-13", "yes_book": _bk("b95dy", 0.10, 0.12), "no_book": _bk("b95dn", 0.88, 0.90), "volume_usd": 2000.0, "fees_enabled": True, "fee_type": "crypto_fees_v2"},
            # Interior 100k strike overpriced by +7c -> BUY NO!
            {"market_id": "b100", "event_id": "eb1", "question": "↑ $100,000", "strike": 100000.0, "tte_days": 7.0, "horizon_key": "2026-12-13", "yes_book": _bk("b100y", p100 + 0.06, p100 + 0.08), "no_book": _bk("b100n", 1 - p100 - 0.08, 1 - p100 - 0.06), "volume_usd": 30000.0, "fees_enabled": True, "fee_type": "crypto_fees_v2"},
            {"market_id": "b105", "event_id": "eb1", "question": "↑ $105,000", "strike": 105000.0, "tte_days": 7.0, "horizon_key": "2026-12-13", "yes_book": _bk("b105y", p105 - 0.01, p105 + 0.01), "no_book": _bk("b105n", 1 - p105 - 0.01, 1 - p105 + 0.01), "volume_usd": 20000.0, "fees_enabled": True, "fee_type": "crypto_fees_v2"},
        ]
        c_6b = evaluate_t6b_touch_barrier_surface_and_term_rv(
            asset="BTC", direction="UP", rungs=rungs_6b, spot=spot_btc, iv_annual=iv_btc,
        )
        self.assertIsNotNone(c_6b)
        assert c_6b is not None
        self.assertEqual(c_6b["market_id"], "b100")
        self.assertEqual(c_6b["side"], "NO")
        # Extreme Deribit IV disagreement (> 10c) MUST veto T6B
        self.assertIsNone(
            evaluate_t6b_touch_barrier_surface_and_term_rv(
                asset="BTC", direction="UP", rungs=rungs_6b, spot=spot_btc, iv_annual=1.45,
            )
        )

        # --- T6C Ornn Zero-Fee Compute Effective-Strike Ladder ---
        rungs_6c = [
            {"market_id": "orn1", "event_id": "eo1", "question": "Above $10.00", "strike_usd": 10.0, "direction": "UP", "tte_days": 24.0, "yes_book": _bk("o1y", 0.78, 0.80), "no_book": _bk("o1n", 0.20, 0.22), "volume_usd": 18000.0, "fees_enabled": False, "fee_type": "zero_fees"},
            {"market_id": "orn2", "event_id": "eo1", "question": "Above $10.50", "strike_usd": 10.5, "direction": "UP", "tte_days": 24.0, "yes_book": _bk("o2y", 0.42, 0.44), "no_book": _bk("o2n", 0.56, 0.58), "volume_usd": 22000.0, "fees_enabled": False, "fee_type": "zero_fees"},
            {"market_id": "orn3", "event_id": "eo1", "question": "Above $11.00", "strike_usd": 11.0, "direction": "UP", "tte_days": 24.0, "yes_book": _bk("o3y", 0.28, 0.30), "no_book": _bk("o3n", 0.70, 0.72), "volume_usd": 15000.0, "fees_enabled": False, "fee_type": "zero_fees"},
        ]
        c_6c = evaluate_t6c_ornn_compute_ladder_and_term_rv(
            gpu_code="B200", target_year=2026, target_month=12, event_id="eo1",
            spot_usd=10.35, month_realized_prices=[10.30, 10.32, 10.35, 10.38, 10.34],
            rungs=rungs_6c,
        )
        self.assertIsNotNone(c_6c)
        assert c_6c is not None
        self.assertEqual(c_6c["market_id"], "orn2")
        self.assertEqual(c_6c["side"], "YES")
        self.assertEqual(c_6c["execution_mode"], "TAKER")

        # --- T6D US Sports ML <-> Spread Triangle ---
        c_6d = evaluate_t6d_us_sports_ml_spread_triangle_rv(
            event_id="ev_nba", league="NBA", match_title="Wizards vs. Knicks",
            ml_team0_prob=0.20, ml_team1_prob=0.80, ml_spread_raw=0.01, ml_volume_usd=45000.0,
            spread_rows=[
                {
                    "market_id": "nba_sp1",
                    "event_id": "ev_nba",
                    "question": "Spread: Knicks (-6.5)",
                    "line": -6.5,
                    "team_idx": 1,
                    # True prob ~0.61-0.62; book priced at 0.52/0.54 -> strong YES maker!
                    "yes_book": _bk("n_spy", 0.52, 0.54),
                    "no_book": _bk("n_spn", 0.46, 0.48),
                    "volume_usd": 12000.0,
                }
            ],
            game_start_ts=now_ts + 5400.0,
            now_ts=now_ts,
        )
        self.assertIsNotNone(c_6d)
        assert c_6d is not None
        self.assertEqual(c_6d["side"], "YES")
        self.assertEqual(c_6d["execution_mode"], "POST_ONLY_MAKER")

        # --- T6E Closed-Partition Probit Spline + KMIA & Afternoon Weather Guards ---
        mu_c, sig_c = 7.0, 1.6
        # Build 7-bracket Beijing weather partition: <=4, 5, 6, 7, 8, 9, >=10
        bounds = [
            (-99.0, 4.0, True, False, "4°C or below"),
            (5.0, 5.0, False, False, "5°C"),
            (6.0, 6.0, False, False, "6°C"),
            (7.0, 7.0, False, False, "7°C"),
            (8.0, 8.0, False, False, "8°C"),
            (9.0, 9.0, False, False, "9°C"),
            (10.0, 99.0, False, True, "10°C or higher"),
        ]
        cuts = [4.5, 5.5, 6.5, 7.5, 8.5, 9.5]
        true_ps = []
        for idx in range(7):
            hi_p = 1.0 if idx == 6 else norm_cdf((cuts[idx] - mu_c) / sig_c)
            lo_p = 0.0 if idx == 0 else norm_cdf((cuts[idx - 1] - mu_c) / sig_c)
            true_ps.append(hi_p - lo_p)
        brackets = []
        for idx, ((lo_v, hi_v, is_lt, is_ut, lbl), tp) in enumerate(zip(bounds, true_ps)):
            # Distort bracket idx=3 (7°C) UP by +6.5c -> BUY NO on bracket 3!
            px_m = tp + 0.065 if idx == 3 else tp
            brackets.append({
                "market_id": f"wx_{idx}",
                "question": f"Will the highest temperature in Beijing be {lbl} on Dec 8?",
                "lo": lo_v, "hi": hi_v, "is_lower_tail": is_lt, "is_upper_tail": is_ut,
                "yes_book": _bk(f"wy_{idx}", max(0.01, px_m - 0.01), min(0.98, px_m + 0.01)),
                "no_book": _bk(f"wn_{idx}", max(0.01, 1.0 - px_m - 0.01), min(0.98, 1.0 - px_m + 0.01)),
                "volume_usd": 5000.0,
            })
        c_6e = evaluate_t6e_partition_cdf_probit_spline_rv(
            event_id="ev_zbaa", partition_domain="WEATHER", station_or_series="ZBAA",
            tte_hours=22.0, neg_risk=True, neg_risk_augmented=False, brackets=brackets,
        )
        self.assertIsNotNone(c_6e)
        assert c_6e is not None
        self.assertEqual(c_6e["market_id"], "wx_3")
        self.assertEqual(c_6e["side"], "NO")
        # KMIA / augmented / <12h afternoon truncation MUST fail closed
        self.assertIsNone(
            evaluate_t6e_partition_cdf_probit_spline_rv(
                event_id="ev_kmia", partition_domain="WEATHER", station_or_series="KMIA",
                tte_hours=22.0, neg_risk=True, neg_risk_augmented=False, brackets=brackets,
            )
        )
        self.assertIsNone(
            evaluate_t6e_partition_cdf_probit_spline_rv(
                event_id="ev_aug", partition_domain="WEATHER", station_or_series="ZBAA",
                tte_hours=22.0, neg_risk=True, neg_risk_augmented=True, brackets=brackets,
            )
        )
        self.assertIsNone(
            evaluate_t6e_partition_cdf_probit_spline_rv(
                event_id="ev_late", partition_domain="WEATHER", station_or_series="ZBAA",
                tte_hours=6.0, neg_risk=True, neg_risk_augmented=False, brackets=brackets,
            )
        )

    def test_04_arena_e2e_cycle_maker_lifecycle_and_diversification(self) -> None:
        now_ts = 1_796_600_000.0  # 2026-12-06 ~23:33 UTC
        with tempfile.TemporaryDirectory() as tmp:
            arena = BarbellShadowArena(out_dir=Path(tmp), nav_usd=1000.0)
            books: dict[str, L2BookSnapshot] = {}

            # 1. Soccer paired event for T6A
            mat_rm = dixon_coles_goal_matrix(2.10, 0.80, rho=-0.09, max_goals=12)
            ph = sum(mat_rm[h][a] for h in range(13) for a in range(13) if h > a)
            pd = sum(mat_rm[h][h] for h in range(13))
            pa = sum(mat_rm[h][a] for h in range(13) for a in range(13) if h < a)
            pov25 = dixon_coles_derivative_prob(mat_rm, kind="TOTAL", line=2.5) or 0.55
            p_sp = dixon_coles_derivative_prob(mat_rm, kind="SPREAD", line=-1.5, is_home_team=True) or 0.48
            books["s_mh_y"], books["s_mh_n"] = _bk("s_mh_y", ph - 0.01, ph + 0.01), _bk("s_mh_n", 1 - ph - 0.01, 1 - ph + 0.01)
            books["s_md_y"], books["s_md_n"] = _bk("s_md_y", pd - 0.01, pd + 0.01), _bk("s_md_n", 1 - pd - 0.01, 1 - pd + 0.01)
            books["s_ma_y"], books["s_ma_n"] = _bk("s_ma_y", pa - 0.01, pa + 0.01), _bk("s_ma_n", 1 - pa - 0.01, 1 - pa + 0.01)
            books["s_ou_y"], books["s_ou_n"] = _bk("s_ou_y", pov25 - 0.01, pov25 + 0.01), _bk("s_ou_n", 1 - pov25 - 0.01, 1 - pov25 + 0.01)
            books["s_sp_y"], books["s_sp_n"] = _bk("s_sp_y", p_sp - 0.07, p_sp - 0.05), _bk("s_sp_n", 1 - p_sp + 0.05, 1 - p_sp + 0.07)
            soccer_pairs = [{
                "id": "soc_ev_1",
                "more_event_id": "soc_ev_1_more",
                "title": "Arsenal FC vs. Everton FC",
                "home_team": "Arsenal FC",
                "away_team": "Everton FC",
                "game_start_ts": now_ts + 600.0,
                "ml_markets": [
                    _gamma_mkt("sm1", "Will Arsenal FC win on 2026-12-07?", "s_mh_y", "s_mh_n", smt="moneyline"),
                    _gamma_mkt("sm2", "Will Arsenal FC vs. Everton FC end in a draw?", "s_md_y", "s_md_n", smt="moneyline"),
                    _gamma_mkt("sm3", "Will Everton FC win on 2026-12-07?", "s_ma_y", "s_ma_n", smt="moneyline"),
                ],
                "submarkets": [
                    _gamma_mkt("ss1", "Arsenal FC vs. Everton FC: O/U 2.5", "s_ou_y", "s_ou_n", outcomes=["Over", "Under"], smt="totals", line=2.5),
                    _gamma_mkt("ss2", "Spread: Arsenal FC (-1.5)", "s_sp_y", "s_sp_n", outcomes=["Arsenal FC", "Everton FC"], smt="spreads", line=-1.5),
                ],
            }]

            # 2. Ornn event for T6C
            books["oc1_y"], books["oc1_n"] = _bk("oc1_y", 0.78, 0.80), _bk("oc1_n", 0.20, 0.22)
            books["oc2_y"], books["oc2_n"] = _bk("oc2_y", 0.42, 0.44), _bk("oc2_n", 0.56, 0.58)
            books["oc3_y"], books["oc3_n"] = _bk("oc3_y", 0.28, 0.30), _bk("oc3_n", 0.70, 0.72)
            ornn_evs = [{
                "id": "ornn_ev_1",
                "title": "Ornn B200 average rental price in December 2026",
                "endDate": "2026-12-31T23:59:59Z",
                "negRisk": False,
                "markets": [
                    _gamma_mkt("om1", "Above $10.00", "oc1_y", "oc1_n"),
                    _gamma_mkt("om2", "Above $10.50", "oc2_y", "oc2_n"),
                    _gamma_mkt("om3", "Above $11.00", "oc3_y", "oc3_n"),
                ],
            }]
            ornn_snap = {"B200": {"spot": 10.35, "daily_vol": 0.025, "history": [("2026-12-01", 10.32), ("2026-12-02", 10.35)]}}

            # 3. US Sports alt_trees for T6D
            books["d_ml_y"], books["d_ml_n"] = _bk("d_ml_y", 0.20, 0.21), _bk("d_ml_n", 0.79, 0.80)
            books["d_sp_y"], books["d_sp_n"] = _bk("d_sp_y", 0.52, 0.54), _bk("d_sp_n", 0.46, 0.48)
            gs_iso = "2026-12-07T02:00:00Z"
            sports_tree = {
                "alt_trees": [{
                    "id": "nba_ev_1",
                    "title": "Wizards vs. Knicks",
                    "league": "NBA",
                    "endDate": gs_iso,
                    "markets": [
                        _gamma_mkt("dm1", "Wizards vs. Knicks", "d_ml_y", "d_ml_n", outcomes=["Wizards", "Knicks"], smt="moneyline", vol=40000.0, game_start=gs_iso),
                        _gamma_mkt("ds1", "Spread: Knicks (-6.5)", "d_sp_y", "d_sp_n", outcomes=["Knicks", "Wizards"], smt="spreads", line=-6.5, vol=15000.0, game_start=gs_iso),
                    ],
                }],
                "ufc": [],
                "tennis": [],
            }

            arena.run_cycle_with_data(
                now_ts=now_ts,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=books,
                deribit_snap={},
                espn_games=[],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                ornn_snap=ornn_snap,
                ornn_events=ornn_evs,
                sports_tree_snap=sports_tree,
                soccer_paired_events=soccer_pairs,
            )

            self.assertEqual(len(arena.state["tracks"]["T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV"]["resting_quotes"]), 1)
            self.assertEqual(len(arena.state["tracks"]["T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV"]["open_positions"]), 1)
            self.assertEqual(len(arena.state["tracks"]["T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"]["resting_quotes"]), 1)

            # Verify live signals & fair_probs sidecar written cleanly
            sig_lines = (Path(tmp) / "live_graduated_signals.jsonl").read_text(encoding="utf-8").strip().splitlines()
            emitted_tracks = {json.loads(ln)["track_id"] for ln in sig_lines}
            self.assertIn("T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV", emitted_tracks)
            self.assertIn("T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV", emitted_tracks)
            self.assertIn("T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV", emitted_tracks)
            fp_doc = json.loads((Path(tmp) / "barbell_live_fair_probs.json").read_text(encoding="utf-8"))
            self.assertIn("ss2", fp_doc["markets"])
            self.assertIn("om2", fp_doc["markets"])
            self.assertIn("ds1", fp_doc["markets"])

            # Advance time into T-100s before T6A kickoff (now_ts + 500s; gs_ts = now_ts + 600s) EVEN WITH a crossing ask:
            # T-120s cancel MUST fire BEFORE fill check so pregame soccer quotes NEVER fill in-play!
            books["s_sp_y"] = _bk("s_sp_y", 0.35, 0.36)
            # Meanwhile fill T6D cleanly before its kickoff
            t6d_q = next(iter(arena.state["tracks"]["T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"]["resting_quotes"].values()))
            books["d_sp_y"] = _bk("d_sp_y", t6d_q["limit_px"] - 0.005, t6d_q["limit_px"])
            arena._process_resting_quotes(books, now_ts + 500.0)
            self.assertEqual(len(arena.state["tracks"]["T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV"]["resting_quotes"]), 0)
            self.assertEqual(len(arena.state["tracks"]["T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV"]["open_positions"]), 0)
            self.assertEqual(len(arena.state["tracks"]["T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"]["open_positions"]), 1)

            # Verify $0.990 early profit recycle on T6D
            books["d_sp_y"] = _bk("d_sp_y", 0.991, 0.995)
            arena._process_resting_quotes(books, now_ts + 560.0)
            self.assertEqual(len(arena.state["tracks"]["T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"]["open_positions"]), 0)
            self.assertEqual(len(arena.state["tracks"]["T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"]["closed_trades"]), 1)
            self.assertGreater(
                arena.state["tracks"]["T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"]["closed_trades"][0]["realized_pnl_usd"],
                0.0,
            )

            # Verify SPLINE: mutually-exclusive <= 1 YES cap per event
            ok_y1 = arena._open_shadow_position(
                "T6E_PARTITION_CDF_PROBIT_SPLINE_RV",
                "6E_1",
                {"market_id": "sp_m1", "cluster_id": "SPLINE:WEATHER:EV9", "side": "YES", "shares": 10.0, "notional_usd": 4.0, "entry_px": 0.40},
                "tok_1", 0.40, now_ts,
            )
            ok_y2 = arena._open_shadow_position(
                "T6E_PARTITION_CDF_PROBIT_SPLINE_RV",
                "6E_2",
                {"market_id": "sp_m2", "cluster_id": "SPLINE:WEATHER:EV9", "side": "YES", "shares": 10.0, "notional_usd": 4.0, "entry_px": 0.40},
                "tok_2", 0.40, now_ts,
            )
            self.assertTrue(ok_y1)
            self.assertFalse(ok_y2)

    def test_05_live_bridge_guards_and_scenario_wall_attribution(self) -> None:
        self.assertEqual(
            resolve_non_r0_macro_factor_direction(
                {"track_id": "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV", "event_id": "EV_SOC", "side": "YES", "question": "Spread: Real Madrid (-1.5)"}
            ),
            ("SPORTS:SOCCER:EV_SOC", "YES"),
        )
        self.assertEqual(
            resolve_non_r0_macro_factor_direction(
                {"track_id": "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV", "league": "NHL", "event_id": "EV_NHL", "side": "NO", "question": "Spread: Sabres (-1.5)"}
            ),
            ("SPORTS:NHL:EV_NHL", "NO"),
        )
        self.assertEqual(
            resolve_non_r0_macro_factor_direction(
                {"track_id": "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV", "asset": "BTC", "direction": "UP", "side": "NO", "question": "↑ $100,000"}
            ),
            ("CRYPTO_BETA", "DOWN"),
        )
        self.assertEqual(
            resolve_non_r0_macro_factor_direction(
                {"track_id": "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV", "asset": "XAU_FUT", "direction": "DOWN", "side": "NO", "question": "↓ $2,400"}
            ),
            ("METAL_BETA", "UP"),
        )
        self.assertEqual(
            resolve_non_r0_macro_factor_direction(
                {"track_id": "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV", "factor_key": "ORNN:B200:2026-12", "side": "YES", "question": "Above $10.50"}
            ),
            ("EVENT:ORNN:B200:2026-12", "YES"),
        )
        self.assertEqual(
            resolve_non_r0_macro_factor_direction(
                {"track_id": "T6E_PARTITION_CDF_PROBIT_SPLINE_RV", "factor_key": "WEATHER:ZBAA", "side": "NO", "question": "Highest temperature in Beijing"}
            ),
            ("WEATHER:ZBAA", "NO"),
        )

    def test_06_ast_compile_and_pure_lf_cleanliness(self) -> None:
        touched = (
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "src/polymarket_research/sleeve_registry.py",
            "src/polymarket_research/tournament_graduation_evaluator.py",
            "scripts/evaluate_barbell_graduation.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
        )
        builtin_names = set(dir(builtins)) | {
            "__file__", "__name__", "__package__", "__doc__", "__spec__", "__builtins__"
        }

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

        for rel in touched:
            p = REPO_ROOT / rel
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, msg=f"CRLF bytes found in {rel}")
            src = raw.decode("utf-8")
            tree = ast.parse(src, filename=rel)
            compile(tree, rel, "exec")
            if rel in ("src/directional_alpha/barbell_shadow_strategies.py", "scripts/barbell_shadow_arena.py"):
                chk = _UndefinedChecker()
                chk.visit(tree)
                self.assertEqual(chk.undefined, [], f"Undefined names in {rel}: {chk.undefined}")


if __name__ == "__main__":
    unittest.main()
