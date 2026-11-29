"""
Dominus v12.4 Adversarial Profit & Safety QA Audit Suite (`tests/test_v124_adversarial_profit_audit.py`).

Stress-tests all v12.4 upgrades and cross-module integration seams:
  1. Lagrange KKT 80-pool scalability across $211 / $350 / $500 / $1,000 / $2,500 NAV
     (<25ms, D-007 <=15% event & cluster caps, NaN/inf immunity, exact $25/8-slot at $211,
     tight-cluster + loose-budget optimality).
  2. Multi-sport SP2 adversarial cases (college team collisions, NHL 3-way regulation/OT/1-goal
     vetoes, NFL/CFB 1-possession/subperiod/tie vetoes, NCAAB 2-half semantics, women's veto,
     Utah NHL alias, stale/NaN scoreboard timestamps, 28d-old startDate regression).
  3. V8_LP_2B full rewards index hydration matching by condition_id AND market_id (including
     stale 0.0/False defaults on position dicts, B2/SP2 eligibility, TTL/mtime invalidation).
  4. Evidence-gated B2/SP2 clip auto-scaling (locked at $7.50 today, dual win+NAV gates,
     zero-fill exclusion, trailing-10 >=2 loss auto-revert, daily-breaker revert, D-007 cap).
  5. Per-sport kill switch isolating a losing sport (daily & probation) without halting
     other sports or pure-R0, plus harvester sport_tag persistence.
  6. CM_B2_PYTH_SESSION_NO_LOCK shadow-only operation under --riskless-bridge-only (records
     shadow trades with zero live bridge emissions).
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
import math
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
from src.polymarket_research.full_throttle_pipeline import export_clob_rewards_market_index
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    compute_sll_and_carry_gatling_budget,
    compute_sll_entry_budget,
    manage_v8_lp_2b_post_clinch_tail_lock,
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    compute_evidence_gated_r1_clip_cap_usd,
    evaluate_r1_and_faml_daily_loss_breaker,
    evaluate_sp2_per_sport_kill_switch,
)
from src.polymarket_research.tradfi_sports_zero_fee_engine import PythBarrierRungSpec
from src.polymarket_research.uma_nba_endgame_engine import (
    LiveSportGameState,
    evaluate_multisport_endgame_locks,
    parse_espn_sport_scoreboard,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    allocate_concave_lp2a_portfolio,
    compute_equity_adaptive_lp2a_limits,
)


def _mk_live_sport_game(
    sport: str,
    event_id: str,
    home_team: str,
    away_team: str,
    home_score: int,
    away_score: int,
    period: int,
    clock_sec: float,
    *,
    state: str = "in",
    completed: bool = False,
    is_overtime: bool = False,
    home_abbr: str = "",
    away_abbr: str = "",
    home_aliases: tuple[str, ...] = (),
    away_aliases: tuple[str, ...] = (),
    fetched_at_ts: float = 1_800_000_000.0,
    start_ts: float = 1_799_990_000.0,
    status_name: str = "STATUS_IN_PROGRESS",
    short_detail: str = "",
) -> LiveSportGameState:
    return LiveSportGameState(
        sport=sport,
        event_id=event_id,
        home_team=home_team,
        away_team=away_team,
        home_abbr=home_abbr or home_team[:3].upper(),
        away_abbr=away_abbr or away_team[:3].upper(),
        home_aliases=home_aliases or (home_team,),
        away_aliases=away_aliases or (away_team,),
        home_score=home_score,
        away_score=away_score,
        period=period,
        clock_sec=clock_sec,
        state=state,
        completed=completed,
        is_overtime=is_overtime,
        fetched_at_ts=fetched_at_ts,
        start_ts=start_ts,
        status_name=status_name,
        short_detail=short_detail,
    )


def _mk_gamma_ml_market(
    sport_prefix: str,
    market_id: str,
    slug: str,
    question: str,
    outcomes: list[str],
    *,
    smt: str = "moneyline",
    series_slug: str = "",
    tags: list[dict] | None = None,
    description: str = "",
    neg_risk: bool = False,
    start_iso: str = "2026-11-24T22:00:00Z",
    created_start_date_iso: str = "2026-10-28T15:00:00Z",
) -> dict:
    return {
        "id": f"ev_{market_id}",
        "slug": slug,
        "seriesSlug": series_slug,
        "title": question,
        "startDate": created_start_date_iso,
        "startTime": start_iso,
        "endDate": "2026-11-25T06:00:00Z",
        "tags": tags or [{"slug": sport_prefix}],
        "negRisk": neg_risk,
        "markets": [
            {
                "id": market_id,
                "conditionId": f"0x{market_id.ljust(64, 'a')[:64]}",
                "slug": slug,
                "question": question,
                "sportsMarketType": smt,
                "outcomes": json.dumps(outcomes),
                "clobTokenIds": json.dumps([f"tok_a_{market_id}", f"tok_b_{market_id}"]),
                "description": description,
                "negRisk": neg_risk,
                "gameStartTime": start_iso.replace("T", " ").replace("Z", "+00") if start_iso else "",
                "startDate": created_start_date_iso,
                "endDate": "2026-11-25T06:00:00Z",
                "feesEnabled": True,
                "feeType": "sports_fees_v3",
            }
        ],
    }


def _mk_80_realistic_pools(nav: float) -> list[dict]:
    """Builds 80 realistic/adversarial LP_2A pools spanning q_min=10..200, shared events, and shared clusters."""
    pools: list[dict] = []
    cluster_cap = nav * 0.15
    for i in range(80):
        if i < 12:
            # Mega Ornn-style q_min=200 pools (4 clusters of 3 sibling markets!)
            q_min = 200
            daily_pool = 960.0 - i * 18.0
            k_eff = 2400.0 + i * 150.0
            vol24 = 450.0 + i * 25.0
            wall = 60000.0
            cl_key = f"ornn_gpu_{i // 3}"
            ev_id = f"ev_ornn_{i // 3}"
        elif i < 28:
            # Stage-3 q_min=100 pools (pairs sharing event_id with empty cluster_key=""!)
            q_min = 100
            daily_pool = 240.0 - (i - 12) * 6.0
            k_eff = 1200.0 + (i - 12) * 80.0
            vol24 = 900.0 + (i - 12) * 40.0
            wall = 2500.0
            cl_key = ""
            ev_id = f"ev_q100_{(i - 12) // 2}"
        elif i < 50:
            # Stage-2 q_min=50 pools (shared clusters & distinct events)
            q_min = 50
            daily_pool = 125.0 - (i - 28) * 3.0
            k_eff = 750.0 + (i - 28) * 45.0
            vol24 = 600.0 + (i - 28) * 50.0
            wall = 1200.0
            cl_key = f"macro_cl_{(i - 28) // 4}" if (i % 2 == 0) else ""
            ev_id = f"ev_q50_{i}"
        else:
            # Stage-1 q_min=10..25 calm Fortress + noisy headline pools
            q_min = 20 if (i % 3 != 0) else 10
            is_noisy = (i % 7 == 0)
            daily_pool = 70.0 if is_noisy else (45.0 - (i - 50) * 0.9)
            k_eff = 400.0 + (i - 50) * 35.0
            vol24 = 85000.0 if is_noisy else (180.0 + (i - 50) * 30.0)
            wall = 350.0 if is_noisy else 950.0
            cl_key = "" if (i % 3 != 0) else f"calm_cl_{(i - 50) // 6}"
            # Deliberate sibling event_id sharing with cluster_key="" on i in (52, 53, 55, 56)
            ev_id = "ev_sibling_blank_cl" if i in (52, 53, 55, 56) else f"ev_q20_{i}"
        pools.append(
            {
                "market_id": f"mkt_{i:03d}",
                "event_id": ev_id,
                "cluster_key": cl_key,
                "daily_pool_usd": max(5.0, daily_pool),
                "competing_pool_q_upper_bound": k_eff,
                "rewards_min_size": float(q_min),
                "unit_cost_usd": 0.96,
                "unwind_floor_per_share": -0.004 if (i % 5 == 0) else 0.005,
                "p_fill_scratch": 0.08,
                "volume_24hr": vol24,
                "yes_bid_wall_3c": wall,
                "no_bid_wall_3c": wall,
                "tte_hours": 360.0,
                "market_liquidity_usd": 12000.0,
                "market_age_hours": 180.0,
                "cluster_remaining_usd": cluster_cap,
                "event_rem_usd": cluster_cap,
                "max_depth_shares": 5000.0,
            }
        )
    return pools


class TestV124AdversarialProfitAudit(unittest.TestCase):
    # =====================================================================
    # 1. Lagrange KKT 80-Pool Stress, D-007 Caps, NaN Immunity & $211 Parity
    # =====================================================================
    def test_01_lagrange_kkt_80_pools_five_nav_tiers_speed_and_d007_invariants(self) -> None:
        base_cfg = {
            "v8_lp_2a_max_concurrent_slots": 8,
            "v8_lp_2a_max_slot_usd": 25.0,
            "v8_lp_2a_max_total_nav_pct": 0.75,
            "v8_lp_2a_max_cluster_nav_pct": 0.15,
            "v8_lp_2a_max_scratch_loss_usd": 1.00,
        }

        # Exact $211 live bankroll preservation
        lim_211 = compute_equity_adaptive_lp2a_limits(211.0, base_cfg)
        self.assertEqual(lim_211["tier_name"], "BASE_LT_280")
        self.assertEqual(lim_211["max_slots"], 8)
        self.assertEqual(lim_211["max_slot_usd"], 25.0)
        self.assertEqual(lim_211["max_scratch_usd"], 1.00)
        self.assertAlmostEqual(lim_211["max_total_nav_pct"], 0.75, places=6)
        self.assertAlmostEqual(lim_211["max_cluster_nav_pct"], 0.15, places=6)

        # Fail-closed on degenerate NAV inputs
        for bad_nav in (float("nan"), float("inf"), float("-inf"), -50.0, 0.0, True):
            lim_bad = compute_equity_adaptive_lp2a_limits(bad_nav, base_cfg)  # type: ignore[arg-type]
            self.assertEqual(lim_bad["tier_name"], "BASE_LT_280")
            self.assertEqual(lim_bad["max_slots"], 8)
            self.assertEqual(lim_bad["max_slot_usd"], 25.0)
            self.assertEqual(lim_bad["max_scratch_usd"], 1.00)

        # Stress 80 pools across all 5 NAV tiers: $211, $350, $500, $1,000, $2,500
        expected_tiers = [
            (211.0, 8, 25.0),
            (350.0, 10, 40.0),
            (500.0, 12, 60.0),
            (1000.0, 18, 115.0),
            (2500.0, 28, 230.0),
        ]
        prev_yield = 0.0
        for nav, exp_slots, exp_slot_usd in expected_tiers:
            lim = compute_equity_adaptive_lp2a_limits(nav, base_cfg)
            self.assertEqual(lim["max_slots"], exp_slots, f"NAV={nav}")
            self.assertEqual(lim["max_slot_usd"], exp_slot_usd, f"NAV={nav}")
            self.assertLessEqual(lim["max_cluster_nav_pct"], 0.15 + 1e-9)
            if nav >= 280.0:
                self.assertLessEqual(lim["max_slot_usd"], nav * 0.125 + 1e-6)

            pools = _mk_80_realistic_pools(nav)
            tot_budget = round(nav * lim["max_total_nav_pct"], 2)
            t0 = time.perf_counter()
            res = allocate_concave_lp2a_portfolio(
                pools,
                max_total_usd=tot_budget,
                max_cluster_usd=round(nav * 0.15, 2),
                max_slots=lim["max_slots"],
                max_slot_usd=lim["max_slot_usd"],
                max_scratch_usd=lim["max_scratch_usd"],
                full_portfolio_budget_usd=tot_budget,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.assertLess(elapsed_ms, 25.0, f"Lagrange KKT exceeded 25ms at NAV=${nav}: {elapsed_ms:.2f}ms")

            allocs = res["allocations"]
            self.assertGreater(len(allocs), 0)
            self.assertLessEqual(len(allocs), lim["max_slots"])
            self.assertLessEqual(res["total_allocated_usd"], tot_budget + 1e-4)
            self.assertGreater(res["total_expected_net_usd_day"], prev_yield)
            prev_yield = res["total_expected_net_usd_day"]

            # Strict D-007 <= 15% NAV check on BOTH cluster_key AND event_id (even when cluster_key=="")
            by_cluster: dict[str, float] = {}
            by_event: dict[str, float] = {}
            d007_limit = nav * 0.15 + 1e-4
            for a in allocs:
                cost_u = float(a["capital_usd"])
                self.assertTrue(math.isfinite(cost_u) and cost_u > 0.0)
                self.assertLessEqual(cost_u, lim["max_slot_usd"] + 1e-4)
                ck = str(a.get("cluster_key") or "")
                ek = str(a.get("event_id") or "")
                if ck:
                    by_cluster[ck] = by_cluster.get(ck, 0.0) + cost_u
                if ek:
                    by_event[ek] = by_event.get(ek, 0.0) + cost_u
            for ck, tot_c in by_cluster.items():
                self.assertLessEqual(tot_c, d007_limit, f"D-007 cluster breach {ck}={tot_c} > {d007_limit} at NAV={nav}")
            for ek, tot_e in by_event.items():
                self.assertLessEqual(tot_e, d007_limit, f"D-007 event breach {ek}={tot_e} > {d007_limit} at NAV={nav}")

        # Verify $2,500 unlocks q_min=200 mega-pools without fair_share_usd choking
        pools_2500 = _mk_80_realistic_pools(2500.0)
        res_2500 = allocate_concave_lp2a_portfolio(
            pools_2500,
            max_total_usd=1875.0,
            max_cluster_usd=375.0,
            max_slots=28,
            max_slot_usd=230.0,
            max_scratch_usd=3.50,
            full_portfolio_budget_usd=1875.0,
        )
        ornn_allocs = [a for a in res_2500["allocations"] if a["market_id"].startswith("mkt_00")]
        self.assertGreaterEqual(len(ornn_allocs), 2, "Stage 5 ($2,500) must unlock q_min=200 Ornn pools")

    def test_02_lagrange_kkt_nan_inf_poison_and_tight_cluster_optimality(self) -> None:
        poisoned_pools = [
            {"market_id": "nan_pool", "daily_pool_usd": float("nan"), "competing_pool_q_upper_bound": 500.0, "rewards_min_size": 20, "unit_cost_usd": 0.95},
            {"market_id": "inf_k", "daily_pool_usd": 50.0, "competing_pool_q_upper_bound": float("inf"), "rewards_min_size": 20, "unit_cost_usd": 0.95},
            {"market_id": "nan_qmin", "daily_pool_usd": 50.0, "competing_pool_q_upper_bound": 500.0, "rewards_min_size": float("nan"), "unit_cost_usd": 0.95},
            {"market_id": "zero_uc", "daily_pool_usd": 50.0, "competing_pool_q_upper_bound": 500.0, "rewards_min_size": 20, "unit_cost_usd": 0.0},
            {"market_id": "neg_k", "daily_pool_usd": 50.0, "competing_pool_q_upper_bound": -100.0, "rewards_min_size": 20, "unit_cost_usd": 0.95},
            {"market_id": "nan_evrem", "daily_pool_usd": 50.0, "competing_pool_q_upper_bound": 500.0, "rewards_min_size": 20, "unit_cost_usd": 0.95, "event_rem_usd": float("nan")},
            {"market_id": "bad_str", "daily_pool_usd": "not_a_number", "competing_pool_q_upper_bound": 500.0, "rewards_min_size": 20, "unit_cost_usd": 0.95},
            # 2 valid massive pools sharing a tight cluster cap + 6 normal pools
            {"market_id": "mega_a", "event_id": "ev_mega_a", "cluster_key": "tight_cl", "daily_pool_usd": 1200.0, "competing_pool_q_upper_bound": 50.0, "rewards_min_size": 20, "unit_cost_usd": 1.0, "cluster_remaining_usd": 60.0, "event_remaining_usd": 150.0},
            {"market_id": "mega_b", "event_id": "ev_mega_b", "cluster_key": "tight_cl", "daily_pool_usd": 1200.0, "competing_pool_q_upper_bound": 50.0, "rewards_min_size": 20, "unit_cost_usd": 1.0, "cluster_remaining_usd": 60.0, "event_remaining_usd": 150.0},
        ] + [
            {"market_id": f"good_{j}", "event_id": f"ev_g_{j}", "cluster_key": "", "daily_pool_usd": 30.0, "competing_pool_q_upper_bound": 300.0, "rewards_min_size": 20, "unit_cost_usd": 1.0, "cluster_remaining_usd": 150.0, "event_remaining_usd": 150.0}
            for j in range(10)
        ]

        res = allocate_concave_lp2a_portfolio(
            poisoned_pools,
            max_total_usd=300.0,
            max_cluster_usd=150.0,
            existing_cluster_usd={"tight_cl": 90.0},
            max_slots=8,
            max_slot_usd=60.0,
            max_scratch_usd=2.0,
            full_portfolio_budget_usd=300.0,
        )
        self.assertGreater(res["slots_allocated"], 0)
        self.assertTrue(math.isfinite(res["total_expected_net_usd_day"]))
        self.assertLessEqual(res["total_allocated_usd"], 300.0 + 1e-6)
        tight_sum = sum(a["capital_usd"] for a in res["allocations"] if a["cluster_key"] == "tight_cl")
        self.assertLessEqual(tight_sum, 60.0 + 1e-6)
        # Ensure tight cluster cap didn't starve total budget utilization!
        self.assertGreaterEqual(res["total_allocated_usd"], 290.0, "Tight cluster must not under-allocate remaining budget")

    # =====================================================================
    # 2. Multi-Sport SP2 Adversarial Disambiguation, Vetoes & Semantics
    # =====================================================================
    def test_03_multisport_college_collisions_utah_and_womens_veto(self) -> None:
        now = 1_800_000_000.0
        # Live ESPN-style college & NBA games that could collide on careless substring matching
        espn_cfb = {
            "events": [
                {
                    "id": "cfb_miami_oh",
                    "date": "2026-11-24T22:00Z",
                    "competitions": [{
                        "date": "2026-11-24T22:00Z",
                        "status": {"period": 4, "clock": 80.0, "displayClock": "1:20", "type": {"state": "in", "completed": False, "name": "STATUS_IN_PROGRESS"}},
                        "competitors": [
                            {"homeAway": "home", "score": "35", "team": {"abbreviation": "M-OH", "displayName": "Miami (OH) RedHawks", "shortDisplayName": "Miami OH", "location": "Miami (OH)", "name": "RedHawks"}},
                            {"homeAway": "away", "score": "14", "team": {"abbreviation": "WMU", "displayName": "Western Michigan Broncos", "shortDisplayName": "W Michigan", "location": "Western Michigan", "name": "Broncos"}},
                        ],
                    }],
                },
                {
                    "id": "cfb_texas_tech",
                    "date": "2026-11-24T22:00Z",
                    "competitions": [{
                        "date": "2026-11-24T22:00Z",
                        "status": {"period": 4, "clock": 60.0, "displayClock": "1:00", "type": {"state": "in", "completed": False, "name": "STATUS_IN_PROGRESS"}},
                        "competitors": [
                            {"homeAway": "home", "score": "42", "team": {"abbreviation": "TTU", "displayName": "Texas Tech Red Raiders", "shortDisplayName": "Texas Tech", "location": "Texas Tech", "name": "Red Raiders"}},
                            {"homeAway": "away", "score": "10", "team": {"abbreviation": "TCU", "displayName": "TCU Horned Frogs", "shortDisplayName": "TCU", "location": "TCU", "name": "Horned Frogs"}},
                        ],
                    }],
                },
                {
                    "id": "cfb_mich_st",
                    "date": "2026-11-24T22:00Z",
                    "competitions": [{
                        "date": "2026-11-24T22:00Z",
                        "status": {"period": 4, "clock": 50.0, "displayClock": "0:50", "type": {"state": "in", "completed": False, "name": "STATUS_IN_PROGRESS"}},
                        "competitors": [
                            {"homeAway": "home", "score": "38", "team": {"abbreviation": "MSU", "displayName": "Michigan State Spartans", "shortDisplayName": "Michigan St", "location": "Michigan State", "name": "Spartans"}},
                            {"homeAway": "away", "score": "10", "team": {"abbreviation": "RUTG", "displayName": "Rutgers Scarlet Knights", "shortDisplayName": "Rutgers", "location": "Rutgers", "name": "Scarlet Knights"}},
                        ],
                    }],
                },
            ]
        }
        espn_nhl = {
            "events": [{
                "id": "nhl_utah",
                "date": "2026-11-24T22:00Z",
                "competitions": [{
                    "date": "2026-11-24T22:00Z",
                    "status": {"period": 3, "clock": 40.0, "displayClock": "0:40", "type": {"state": "in", "completed": False, "name": "STATUS_IN_PROGRESS"}},
                    "competitors": [
                        {"homeAway": "home", "score": "4", "team": {"abbreviation": "UTA", "displayName": "Utah Mammoth", "shortDisplayName": "Mammoth", "location": "Utah", "name": "Mammoth"}},
                        {"homeAway": "away", "score": "1", "team": {"abbreviation": "MIN", "displayName": "Minnesota Wild", "shortDisplayName": "Wild", "location": "Minnesota", "name": "Wild"}},
                    ],
                }],
            }]
        }
        boards = {
            "CFB": parse_espn_sport_scoreboard(espn_cfb, "CFB", fetched_at_ts=now - 5.0),
            "NHL": parse_espn_sport_scoreboard(espn_nhl, "NHL", fetched_at_ts=now - 5.0),
            "NBA": [],
            "NFL": [],
            "NCAAB": [],
        }

        # WRONG-SCHOOL collision traps MUST emit 0 locks!
        trap_markets = [
            _mk_gamma_ml_market("cfb", "trap_mia_fl", "cfb-mia-wmich-2026-11-24", "Miami (FL) vs. Western Michigan", ["Miami (FL)", "Western Michigan"], series_slug="cfb-2026"),
            _mk_gamma_ml_market("cfb", "trap_mia_bare", "cfb-mia-wmich-2026-11-24", "Miami vs. Western Michigan", ["Miami", "Western Michigan"], series_slug="cfb-2026"),
            _mk_gamma_ml_market("nba", "trap_mia_heat", "nba-mia-wmu-2026-11-24", "Miami Heat vs. Western Michigan", ["Miami Heat", "Western Michigan"], series_slug="nba-2026"),
            _mk_gamma_ml_market("cfb", "trap_tex_bare", "cfb-tex-tcu-2026-11-24", "Texas vs. TCU", ["Texas", "TCU"], series_slug="cfb-2026"),
            _mk_gamma_ml_market("cfb", "trap_mich_bare", "cfb-mich-rutg-2026-11-24", "Michigan vs. Rutgers", ["Michigan", "Rutgers"], series_slug="cfb-2026"),
            # Women's CBB hard veto
            _mk_gamma_ml_market("cwbb", "trap_cwbb", "cwbb-miaoh-wmich-2026-11-24", "Miami (OH) (W) vs. Western Michigan (W)", ["Miami (OH)", "Western Michigan"], series_slug="ncaa-cwbb"),
        ]
        self.assertEqual(evaluate_multisport_endgame_locks(trap_markets, boards, now_ts=now), [])

        # TRUE exact matches (including 28-day-old ev.startDate + Utah NHL!) MUST emit cleanly
        true_markets = [
            _mk_gamma_ml_market("cfb", "ok_mia_oh", "cfb-miaoh-wmich-2026-11-24", "Miami (OH) vs. Western Michigan", ["Miami (OH)", "Western Michigan"], series_slug="cfb-2026", start_iso="2026-11-24T22:00:00Z", created_start_date_iso="2026-10-20T12:00:00Z"),
            _mk_gamma_ml_market("cfb", "ok_ttu", "cfb-ttu-tcu-2026-11-24", "Texas Tech vs. TCU", ["Texas Tech", "TCU"], series_slug="cfb-2026"),
            _mk_gamma_ml_market("cfb", "ok_msu", "cfb-msu-rutg-2026-11-24", "Michigan State vs. Rutgers", ["Michigan State", "Rutgers"], series_slug="cfb-2026"),
            _mk_gamma_ml_market("nhl", "ok_utah", "nhl-utah-min-2026-11-24", "Utah vs. Wild", ["Utah", "Wild"], series_slug="nhl-2026"),
        ]
        # Strip gameStartTime on ok_mia_oh to also verify startTime fallback doesn't fall back to 28d-old startDate
        true_markets[0]["markets"][0]["gameStartTime"] = ""
        hits = evaluate_multisport_endgame_locks(true_markets, boards, now_ts=now)
        self.assertEqual({h["market_id"] for h in hits}, {"ok_mia_oh", "ok_ttu", "ok_msu", "ok_utah"})
        by_mid = {h["market_id"]: h for h in hits}
        self.assertEqual(by_mid["ok_mia_oh"]["outcome_name"], "Miami (OH)")
        self.assertEqual(by_mid["ok_utah"]["sport"], "NHL")
        self.assertEqual(by_mid["ok_utah"]["outcome_name"], "Utah")
        self.assertAlmostEqual(by_mid["ok_utah"]["p_model"], 0.985, places=4)

    def test_04_multisport_nhl_nfl_ncaab_vetoes_and_stale_feeds(self) -> None:
        now = 1_800_000_000.0
        # NHL: 3-way regulation draw veto, 1-goal veto, live OT veto, shootout Final/SO pass
        nhl_reg_mkt = _mk_gamma_ml_market("nhl", "nhl_3way", "nhl-vgk-edm-3way", "Golden Knights vs. Oilers (3-Way Regulation)", ["Golden Knights", "Oilers"], smt="", series_slug="nhl-2026")
        nhl_desc_veto = _mk_gamma_ml_market("nhl", "nhl_desc", "nhl-vgk-edm-2026-11-24", "Golden Knights vs. Oilers", ["Golden Knights", "Oilers"], series_slug="nhl-2026", description="Resolves on 60 minutes in regulation; does not include overtime.")
        nhl_ml_ok = _mk_gamma_ml_market("nhl", "nhl_ok", "nhl-vgk-edm-2026-11-24", "Golden Knights vs. Oilers", ["Golden Knights", "Oilers"], series_slug="nhl-2026")

        g_nhl_1goal = _mk_live_sport_game("NHL", "n1", "Edmonton Oilers", "Vegas Golden Knights", 3, 2, period=3, clock_sec=20.0, fetched_at_ts=now - 2.0, start_ts=0.0, home_aliases=("Edmonton Oilers", "Oilers"), away_aliases=("Vegas Golden Knights", "Golden Knights"))
        g_nhl_live_ot = _mk_live_sport_game("NHL", "n2", "Edmonton Oilers", "Vegas Golden Knights", 4, 2, period=4, clock_sec=30.0, is_overtime=True, fetched_at_ts=now - 2.0, start_ts=0.0, home_aliases=("Edmonton Oilers", "Oilers"), away_aliases=("Vegas Golden Knights", "Golden Knights"))
        g_nhl_p3_2g = _mk_live_sport_game("NHL", "n3", "Edmonton Oilers", "Vegas Golden Knights", 4, 2, period=3, clock_sec=40.0, fetched_at_ts=now - 2.0, start_ts=0.0, home_aliases=("Edmonton Oilers", "Oilers"), away_aliases=("Vegas Golden Knights", "Golden Knights"))
        g_nhl_final_so = _mk_live_sport_game("NHL", "n4", "Edmonton Oilers", "Vegas Golden Knights", 5, 4, period=5, clock_sec=0.0, state="post", completed=True, is_overtime=True, status_name="STATUS_FINAL", short_detail="Final/SO", fetched_at_ts=now - 2.0, start_ts=0.0, home_aliases=("Edmonton Oilers", "Oilers"), away_aliases=("Vegas Golden Knights", "Golden Knights"))

        self.assertEqual(evaluate_multisport_endgame_locks([nhl_ml_ok], {"NHL": [g_nhl_1goal]}, now_ts=now), [])
        self.assertEqual(evaluate_multisport_endgame_locks([nhl_ml_ok], {"NHL": [g_nhl_live_ot]}, now_ts=now), [])
        self.assertEqual(evaluate_multisport_endgame_locks([nhl_reg_mkt, nhl_desc_veto], {"NHL": [g_nhl_p3_2g]}, now_ts=now), [])
        hit_nhl_2g = evaluate_multisport_endgame_locks([nhl_ml_ok], {"NHL": [g_nhl_p3_2g]}, now_ts=now)
        self.assertEqual(len(hit_nhl_2g), 1)
        self.assertAlmostEqual(hit_nhl_2g[0]["p_model"], 0.978, places=4)
        hit_nhl_so = evaluate_multisport_endgame_locks([nhl_ml_ok], {"NHL": [g_nhl_final_so]}, now_ts=now)
        self.assertEqual(len(hit_nhl_so), 1)
        self.assertAlmostEqual(hit_nhl_so[0]["p_model"], 0.999, places=4)
        self.assertTrue(hit_nhl_so[0]["is_final"])

        # NFL: 8-pt (1-possession) veto, 1H moneyline subperiod veto, tie final veto, 10-pt <=90s pass
        nfl_ml = _mk_gamma_ml_market("nfl", "nfl_ok", "nfl-gb-la-2026-11-26", "Packers vs. Rams", ["Packers", "Rams"], series_slug="nfl-2026")
        nfl_1h = _mk_gamma_ml_market("nfl", "nfl_1h", "nfl-gb-la-2026-11-26-1h-moneyline", "Packers vs. Rams: 1H Moneyline", ["Packers", "Rams"], smt="first_half_moneyline", series_slug="nfl-2026")
        g_nfl_8pt = _mk_live_sport_game("NFL", "f1", "Los Angeles Rams", "Green Bay Packers", 24, 16, period=4, clock_sec=15.0, fetched_at_ts=now - 3.0, start_ts=0.0, home_aliases=("Los Angeles Rams", "Rams"), away_aliases=("Green Bay Packers", "Packers"))
        g_nfl_tie = _mk_live_sport_game("NFL", "f2", "Los Angeles Rams", "Green Bay Packers", 20, 20, period=5, clock_sec=0.0, state="post", completed=True, is_overtime=True, status_name="STATUS_FINAL", fetched_at_ts=now - 3.0, start_ts=0.0, home_aliases=("Los Angeles Rams", "Rams"), away_aliases=("Green Bay Packers", "Packers"))
        g_nfl_10pt = _mk_live_sport_game("NFL", "f3", "Los Angeles Rams", "Green Bay Packers", 27, 17, period=4, clock_sec=85.0, fetched_at_ts=now - 3.0, start_ts=0.0, home_aliases=("Los Angeles Rams", "Rams"), away_aliases=("Green Bay Packers", "Packers"))

        self.assertEqual(evaluate_multisport_endgame_locks([nfl_ml], {"NFL": [g_nfl_8pt]}, now_ts=now), [])
        self.assertEqual(evaluate_multisport_endgame_locks([nfl_ml], {"NFL": [g_nfl_tie]}, now_ts=now), [])
        self.assertEqual(evaluate_multisport_endgame_locks([nfl_1h], {"NFL": [g_nfl_10pt]}, now_ts=now), [])
        hit_nfl = evaluate_multisport_endgame_locks([nfl_ml], {"NFL": [g_nfl_10pt]}, now_ts=now)
        self.assertEqual(len(hit_nfl), 1)
        self.assertAlmostEqual(hit_nfl[0]["p_model"], 0.982, places=4)

        # NCAAB: 2-half period semantics (H1 giant lead vetoed! H2 7pt vetoed! H2 11pt <=60s pass!)
        cbb_ml = _mk_gamma_ml_market("cbb", "cbb_ok", "cbb-tcu-mia-2026-11-24", "TCU Horned Frogs vs. Miami Hurricanes", ["TCU Horned Frogs", "Miami Hurricanes"], series_slug="ncaa-cbb")
        g_cbb_h1 = _mk_live_sport_game("NCAAB", "c1", "Miami Hurricanes", "TCU Horned Frogs", 45, 20, period=1, clock_sec=15.0, fetched_at_ts=now - 2.0, start_ts=0.0, home_aliases=("Miami Hurricanes", "Miami"), away_aliases=("TCU Horned Frogs", "TCU"))
        g_cbb_h2_7pt = _mk_live_sport_game("NCAAB", "c2", "Miami Hurricanes", "TCU Horned Frogs", 77, 70, period=2, clock_sec=15.0, fetched_at_ts=now - 2.0, start_ts=0.0, home_aliases=("Miami Hurricanes", "Miami"), away_aliases=("TCU Horned Frogs", "TCU"))
        g_cbb_h2_11pt = _mk_live_sport_game("NCAAB", "c3", "Miami Hurricanes", "TCU Horned Frogs", 81, 70, period=2, clock_sec=55.0, fetched_at_ts=now - 2.0, start_ts=0.0, home_aliases=("Miami Hurricanes", "Miami"), away_aliases=("TCU Horned Frogs", "TCU"))
        g_cbb_stale = _mk_live_sport_game("NCAAB", "c4", "Miami Hurricanes", "TCU Horned Frogs", 90, 60, period=2, clock_sec=20.0, fetched_at_ts=now - 120.0, start_ts=0.0, home_aliases=("Miami Hurricanes", "Miami"), away_aliases=("TCU Horned Frogs", "TCU"))
        g_cbb_nan_ts = _mk_live_sport_game("NCAAB", "c5", "Miami Hurricanes", "TCU Horned Frogs", 90, 60, period=2, clock_sec=20.0, fetched_at_ts=float("nan"), start_ts=0.0, home_aliases=("Miami Hurricanes", "Miami"), away_aliases=("TCU Horned Frogs", "TCU"))

        self.assertEqual(evaluate_multisport_endgame_locks([cbb_ml], {"NCAAB": [g_cbb_h1]}, now_ts=now), [])
        self.assertEqual(evaluate_multisport_endgame_locks([cbb_ml], {"NCAAB": [g_cbb_h2_7pt]}, now_ts=now), [])
        self.assertEqual(evaluate_multisport_endgame_locks([cbb_ml], {"NCAAB": [g_cbb_stale]}, now_ts=now), [])
        self.assertEqual(evaluate_multisport_endgame_locks([cbb_ml], {"NCAAB": [g_cbb_nan_ts]}, now_ts=now), [])
        hit_cbb = evaluate_multisport_endgame_locks([cbb_ml], {"NCAAB": [g_cbb_h2_11pt]}, now_ts=now)
        self.assertEqual(len(hit_cbb), 1)
        self.assertEqual(hit_cbb[0]["sport"], "NCAAB")
        self.assertAlmostEqual(hit_cbb[0]["p_model"], 0.980, places=4)

    # =====================================================================
    # 3. V8_LP_2B Full Rewards Index Hydration (condition_id + market_id)
    # =====================================================================
    def test_05_lp2b_full_rewards_index_hydration_cid_mid_and_zero_pos_defaults(self) -> None:
        now = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            idx_path = Path(td) / "clob_rewards_market_index.json"
            empty_cands_path = Path(td) / "v8_lp_cover_floor_candidates.json"
            empty_cands_path.write_text(json.dumps({"candidates": []}), encoding="utf-8")

            cid_a = "0xABCDEF0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF0123456789"
            cid_b = "0x111122223333444455556666777788889999AAAABBBBCCCCDDDDEEEEFFFF0000"
            cid_c = "0x9999888877776666555544443333222211110000AAAABBBBCCCCDDDDEEEE1111"

            # Export using real full_throttle_pipeline.export_clob_rewards_market_index!
            # Notice cid_a has NO market_id in Gamma sweep (CLOB-only condition_id), mirroring live API!
            summary = export_clob_rewards_market_index(
                rewards_by_cond={
                    cid_a: {"total_daily_rate": 42.0, "rewards_min_size": 10.0, "rewards_max_spread": 3.5},
                    cid_c: {"total_daily_rate": 55.0, "rewards_min_size": 10.0, "rewards_max_spread": 4.0},
                },
                gamma_markets=[
                    {"id": "mid_only_b", "conditionId": cid_b, "rewardsMinSize": 10.0, "rewardsMaxSpread": 3.5, "clobRewards": [{"rewardsDailyRate": 30.0}], "holdingRewardsEnabled": True},
                ],
                out_path=idx_path,
                merge_existing=False,
                now_ts=now,
            )
            self.assertEqual(summary["schema"], "dominus_clob_rewards_index_v1")
            self.assertGreaterEqual(summary["condition_count"], 2)
            # Remove cid_b from by_condition_id to force strict by_market_id lookup test for Position B
            doc = json.loads(idx_path.read_text(encoding="utf-8"))
            doc["by_condition_id"].pop(cid_b.lower(), None)
            idx_path.write_text(json.dumps(doc), encoding="utf-8")

            posted_orders: list[dict] = []

            class _FakeExec:
                _tick_size_cache = {"tok_a": 0.001, "tok_b": 0.001, "tok_c": 0.001}

                def post_maker_exit_order(self, token_id: str, limit_price: float, shares: float, **kwargs):
                    posted_orders.append({"token_id": token_id, "price": limit_price, "shares": shares})
                    return {"success": True, "orderID": f"oid_{token_id}", "status": "LIVE"}

            tail_win_book = {"bids": [{"price": "0.996", "size": "150"}], "asks": [{"price": "0.999", "size": "250"}], "tick_size": "0.001"}
            tail_opp_book = {"bids": [{"price": "0.001", "size": "250"}], "asks": [{"price": "0.004", "size": "150"}], "tick_size": "0.001"}

            hv = SimpleNamespace(
                executor=_FakeExec(),
                _riskless_boxes_cfg={"enable_v8_lp_2b_post_clinch_tail_lock": True},
                _v8_clob_rewards_index_path=idx_path,
                _v8_lp_2a_candidates_path=empty_cands_path,
                _lp_reward_market_meta={},
                active_positions={
                    # Pos A: B2 tail winner matched ONLY by mixed-case condition_id
                    "tid_a": {
                        "sleeve": "B2_BARRIER_NO_LOCK",
                        "status": "POSITION_CONFIRMED",
                        "market_id": "mid_not_in_index_a",
                        "condition_id": cid_a,
                        "token_id": "tok_a",
                        "opp_token_id": "opp_a",
                        "target_token": "YES",
                        "remaining_shares": 15.0,
                        "cost_per_share": 0.960,
                        "_latest_book": tail_win_book,
                        "_latest_opp_book": tail_opp_book,
                    },
                    # Pos B: SP2 tail winner matched ONLY by market_id
                    "tid_b": {
                        "sleeve": "SP2_NBA_ENDGAME_LOCK",
                        "status": "POSITION_CONFIRMED",
                        "market_id": "mid_only_b",
                        "condition_id": "0x0000000000000000000000000000000000000000000000000000000000000000",
                        "token_id": "tok_b",
                        "opp_token_id": "opp_b",
                        "target_token": "YES",
                        "remaining_shares": 15.0,
                        "cost_per_share": 0.970,
                        "_latest_book": tail_win_book,
                        "_latest_opp_book": tail_opp_book,
                    },
                    # Pos C: BOND1 winner whose pos dict explicitly stores stale daily_pool_usd=0.0 / holding_rewards_enabled=False
                    "tid_c": {
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "status": "POSITION_CONFIRMED",
                        "market_id": "mid_not_in_index_c",
                        "condition_id": cid_c,
                        "token_id": "tok_c",
                        "opp_token_id": "opp_c",
                        "target_token": "YES",
                        "remaining_shares": 15.0,
                        "cost_per_share": 0.992,
                        "daily_pool_usd": 0.0,
                        "holding_rewards_enabled": False,
                        "_latest_book": tail_win_book,
                        "_latest_opp_book": tail_opp_book,
                    },
                },
            )
            out = manage_v8_lp_2b_post_clinch_tail_lock(hv, now_ts=now)
            self.assertTrue(out["enabled"])
            self.assertEqual(out["posted_count"], 3, f"Expected all 3 hydrated tail locks to post; got {out}, posted={posted_orders}")
            self.assertEqual({o["token_id"] for o in posted_orders}, {"tok_a", "tok_b", "tok_c"})
            for o in posted_orders:
                self.assertAlmostEqual(o["price"], 0.999, places=4)

    # =====================================================================
    # 4. Evidence-Gated B2/SP2 Clip Auto-Scaling + Sizing Wiring
    # =====================================================================
    def test_06_evidence_gated_b2_sp2_clip_autoscaling_and_reversion(self) -> None:
        now = 1_800_000_000.0

        def _mk_closed(sleeve: str, n_wins: int, n_losses: int, *, losses_at_end: bool = False, zero_fills: int = 0) -> list[dict]:
            recs: list[dict] = []
            for i in range(zero_fills):
                recs.append({
                    "sleeve": sleeve,
                    "status": "NOT_EXECUTED",
                    "filled_shares": 0.0,
                    "notional_usd": 0.0,
                    "won": True,
                    "net_pnl_usd": 0.0,
                    "exit_ts": now - 90000.0 - i,
                })
            win_recs = [
                {
                    "sleeve": sleeve,
                    "status": "RESOLVED_WIN",
                    "filled_shares": 8.0,
                    "notional_usd": 7.5,
                    "won": True,
                    "net_pnl_usd": 0.25,
                    "exit_ts": now - 172800.0 + i * 60.0,
                }
                for i in range(n_wins)
            ]
            loss_recs = [
                {
                    "sleeve": sleeve,
                    "status": "RESOLVED_LOSS",
                    "filled_shares": 8.0,
                    "notional_usd": 7.5,
                    "won": False,
                    "net_pnl_usd": -2.0,
                    "exit_ts": now - 172800.0 + (n_wins + i) * 60.0 if losses_at_end else now - 259200.0 + i * 60.0,
                }
                for i in range(n_losses)
            ]
            return recs + (win_recs + loss_recs if losses_at_end else loss_recs + win_recs)

        for sl in ("B2_BARRIER_NO_LOCK", "SP2_NBA_ENDGAME_LOCK"):
            # Today's live baseline: 11W/0L @ $211 -> strictly locked at $7.50
            hv_now = SimpleNamespace(closed_positions=_mk_closed(sl, 11, 0, zero_fills=25))
            self.assertEqual(compute_evidence_gated_r1_clip_cap_usd(hv_now, sl, 211.0, 7.50, now_ts=now), 7.50)

            # High wins (25W/0L) but NAV < $350 -> STILL locked at $7.50
            hv_25w = SimpleNamespace(closed_positions=_mk_closed(sl, 25, 0))
            self.assertEqual(compute_evidence_gated_r1_clip_cap_usd(hv_25w, sl, 300.0, 7.50, now_ts=now), 7.50)

            # High NAV ($1,200) but only 19W + 20 fake zero-fills -> STILL locked at $7.50
            hv_19w = SimpleNamespace(closed_positions=_mk_closed(sl, 19, 0, zero_fills=20))
            self.assertEqual(compute_evidence_gated_r1_clip_cap_usd(hv_19w, sl, 1200.0, 7.50, now_ts=now), 7.50)

            # Tier 1: 20W/1L @ $350 -> min(15.0, 350*0.035=12.25) = $12.25; @ $450 -> $15.00
            hv_20w1l = SimpleNamespace(closed_positions=_mk_closed(sl, 20, 1))
            self.assertEqual(compute_evidence_gated_r1_clip_cap_usd(hv_20w1l, sl, 350.0, 7.50, now_ts=now), 12.25)
            self.assertEqual(compute_evidence_gated_r1_clip_cap_usd(hv_20w1l, sl, 450.0, 7.50, now_ts=now), 15.00)

            # Tier 2: 30W/1L @ $500 -> min(25.0, 500*0.035=17.50) = $17.50; @ $800 -> $25.00
            hv_30w1l = SimpleNamespace(closed_positions=_mk_closed(sl, 30, 1))
            self.assertEqual(compute_evidence_gated_r1_clip_cap_usd(hv_30w1l, sl, 500.0, 7.50, now_ts=now), 17.50)
            self.assertEqual(compute_evidence_gated_r1_clip_cap_usd(hv_30w1l, sl, 800.0, 7.50, now_ts=now), 25.00)

            # Tier 3: 50W/2L (losses early, NOT in trailing 10) @ $1000 -> $35.00; @ $1600 -> $50.00
            hv_50w2l_ok = SimpleNamespace(closed_positions=_mk_closed(sl, 50, 2, losses_at_end=False))
            self.assertEqual(compute_evidence_gated_r1_clip_cap_usd(hv_50w2l_ok, sl, 1000.0, 7.50, now_ts=now), 35.00)
            self.assertEqual(compute_evidence_gated_r1_clip_cap_usd(hv_50w2l_ok, sl, 1600.0, 7.50, now_ts=now), 50.00)

            # Fail-closed auto-revert: 50W/2L with BOTH losses in trailing 10 (80% < 85%) -> $7.50!
            hv_50w2l_bad = SimpleNamespace(closed_positions=_mk_closed(sl, 50, 2, losses_at_end=True))
            self.assertEqual(compute_evidence_gated_r1_clip_cap_usd(hv_50w2l_bad, sl, 1600.0, 7.50, now_ts=now), 7.50)

            # Fail-closed daily R1 breaker tripped -> $7.50!
            today_loss_recs = _mk_closed(sl, 30, 0) + [
                {"sleeve": sl, "status": "RESOLVED_LOSS", "filled_shares": 10.0, "notional_usd": 8.0, "won": False, "net_pnl_usd": -8.0, "exit_ts": now - 60.0}
            ]
            hv_brk = SimpleNamespace(closed_positions=today_loss_recs)
            self.assertEqual(
                compute_evidence_gated_r1_clip_cap_usd(hv_brk, sl, 800.0, 7.50, rb_cfg={"r1_max_daily_loss_usd": 7.50}, now_ts=now),
                7.50,
            )

        # Verify end-to-end sizing wiring in compute_sll_and_carry_gatling_budget & compute_sll_entry_budget
        rb_cfg = {
            "gatling_enabled": True,
            "b2_canary_clip_cap_usd": 7.50,
            "sp2_canary_clip_cap_usd": 7.50,
            "r1_max_nav_pct": 0.03,
        }
        hv_wired = SimpleNamespace(
            closed_positions=_mk_closed("B2_BARRIER_NO_LOCK", 30, 1),
            pending_entry_intents={},
            active_positions={},
            dry_run=False,
            max_exposure=800.0,
            enforce_gatling_sizing=True,
            _is_v5_unleashed_active=lambda: True,
            _riskless_boxes_cfg=rb_cfg,
        )
        bud_gat = compute_sll_and_carry_gatling_budget(
            hv_wired, 100.0, 800.0, 0.0, "SINGLE_LEG_MAKER_LOCK", "B2_BARRIER_NO_LOCK", True, rb_cfg, now_ts=now
        )
        self.assertAlmostEqual(bud_gat, 25.0, places=2)
        bud_sll, _, _ = compute_sll_entry_budget(
            hv_wired,
            "B2_BARRIER_NO_LOCK",
            "mid_b2",
            800.0,
            True,
            True,
            rb_cfg,
            {"d1_box_max_budget_usd": 250.0},
            {"riskless_boxes": rb_cfg},
            3600.0,
            now,
        )
        self.assertGreaterEqual(bud_sll, 24.99)
        self.assertLessEqual(bud_sll, 25.01)

    # =====================================================================
    # 5. Per-Sport Kill Switch Isolation + Harvester sport_tag Persistence
    # =====================================================================
    def test_07_per_sport_kill_switch_isolation_and_harvester_sport_tag(self) -> None:
        now = 1_800_000_000.0
        rb_cfg = {
            "isolate_faml_and_r1_daily_loss_breakers": True,
            "r1_max_daily_loss_usd": 7.50,
            "r1_max_daily_gross_loss_usd": 12.00,
            "r1_max_daily_losses_per_sleeve": 3,
        }
        # NHL suffers 2 small losses today (-$1.50 each = -$3.00 < $7.50 sleeve cap)
        # CFB suffers 2 losses on PRIOR days within its first 5 trades (probation kill switch)
        # Plus 3 zero-fill NOT_EXECUTED records on NBA that MUST NOT trip NBA!
        closed = [
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "NHL", "status": "RESOLVED_LOSS", "filled_shares": 6.0, "notional_usd": 5.5, "won": False, "net_pnl_usd": -1.50, "exit_ts": now - 600.0},
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "NHL", "status": "RESOLVED_LOSS", "filled_shares": 6.0, "notional_usd": 5.5, "won": False, "net_pnl_usd": -1.50, "exit_ts": now - 300.0},
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "CFB", "status": "RESOLVED_LOSS", "filled_shares": 6.0, "notional_usd": 5.5, "won": False, "net_pnl_usd": -1.00, "exit_ts": now - 172800.0},
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "CFB", "status": "RESOLVED_LOSS", "filled_shares": 6.0, "notional_usd": 5.5, "won": False, "net_pnl_usd": -1.00, "exit_ts": now - 86400.0},
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "NBA", "status": "RESOLVED_WIN", "filled_shares": 8.0, "notional_usd": 7.5, "won": True, "net_pnl_usd": 0.30, "exit_ts": now - 120.0},
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "NBA", "status": "NOT_EXECUTED", "filled_shares": 0.0, "notional_usd": 0.0, "won": False, "net_pnl_usd": -5.00, "exit_ts": now - 90.0},
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "NBA", "status": "NOT_EXECUTED", "filled_shares": 0.0, "notional_usd": 0.0, "won": False, "net_pnl_usd": -5.00, "exit_ts": now - 80.0},
        ]
        hv = SimpleNamespace(closed_positions=closed)

        # NHL daily kill switch trips; CFB probation kill switch trips
        nhl_veto = evaluate_r1_and_faml_daily_loss_breaker(hv, rb_cfg, sleeve="SP2_NBA_ENDGAME_LOCK", sport="NHL", now_ts=now)
        self.assertIsNotNone(nhl_veto)
        self.assertIn("SP2_SPORT_DAILY_LOSS_KILL_SWITCH:NHL", nhl_veto or "")

        cfb_veto = evaluate_sp2_per_sport_kill_switch(hv, rb_cfg, sport="CFB", now_ts=now)
        self.assertIsNotNone(cfb_veto)
        self.assertIn("SP2_SPORT_PROBATION_KILL_SWITCH:CFB", cfb_veto or "")

        # NBA, NFL, NCAAB, B2, and pure-R0 (BOND1 / D1) stay 100% GREEN!
        for ok_sp in ("NBA", "NFL", "NCAAB"):
            self.assertIsNone(
                evaluate_r1_and_faml_daily_loss_breaker(hv, rb_cfg, sleeve="SP2_NBA_ENDGAME_LOCK", sport=ok_sp, now_ts=now),
                f"Sport {ok_sp} must NOT be halted by NHL/CFB losses",
            )
        self.assertIsNone(evaluate_r1_and_faml_daily_loss_breaker(hv, rb_cfg, sleeve="B2_BARRIER_NO_LOCK", now_ts=now))
        self.assertIsNone(evaluate_r1_and_faml_daily_loss_breaker(hv, rb_cfg, sleeve="BOND1_UMA_RESOLUTION_CARRY", now_ts=now))

        # Verify harvester._make_single_leg_lock_pos persists sport & sport_tag for all 5 sports
        hv_inst = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        hv_inst.dry_run = True
        for sp in ("NBA", "NHL", "NFL", "CFB", "NCAAB"):
            pos = hv_inst._make_single_leg_lock_pos(
                f"lid_{sp}", "SINGLE_LEG_MAKER_LOCK", "SP2_NBA_ENDGAME_LOCK", sp, "1h",
                "mid1", "0xcid1", "tok1", "YES", False, 10.0, 9.6, 0.0, 0.0, 1.0,
                "maker_post_only_0pct", now + 3600.0, now, 0.0, "oid1", True,
            )
            self.assertEqual(pos.get("sport"), sp)
            self.assertEqual(pos.get("sport_tag"), sp)

    # =====================================================================
    # 6. CM_B2_PYTH_SESSION_NO_LOCK Strictly Shadow-Only Under Bridge Mode
    # =====================================================================
    def test_08_cm_b2_records_shadow_in_bridge_mode_with_zero_live_emits(self) -> None:
        # 2026-11-24 19:30 UTC == 14:30 ET (Tuesday, 1.5h before 16:00 ET equity close -> same continuous session!)
        now = 1795548600.0
        end_ts = now + 5400.0  # 16:00 ET (1.5h effective trading hours)

        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.riskless_bridge_only = True
        d.single_scan = False
        d.pyth_barrier_rungs = {
            "m_nvda_hit": PythBarrierRungSpec(
                asset="NVDA",
                event_id="ev_nvda",
                market_id="m_nvda_hit",
                condition_id="0xnvda1234",
                horizon_group="daily",
                series_slug="nvda-hit-daily",
                question="Will NVDA hit $250 today?",
                strike=250.0,
                direction="UP",
                yes_token="tok_nvda_y",
                no_token="tok_nvda_n",
                fee_rate=0.0,
                start_ts=now - 14400.0,
                end_ts=end_ts,
                fee_exponent=1.0,
            )
        }
        d.pyth_close_ladders = {}
        d.prev_pyth_spots = {}
        d.entered_keys = set()
        d.inflight_keys = set()
        d.nba_games = {}
        d.multi_sport_games = {}
        d.negrisk_zero_fee_slates = {}
        d.zerofee_general_binaries = {}
        d.negrisk_convert_slates = {}
        d.cal1_ladders = {}
        d.pyth_daily_markets = {}
        d.daily_updown_markets = {}
        d.emit_live_single_leg_lock_candidate = MagicMock()
        d.emit_live_single_leg_maker_lock_candidate = MagicMock()
        d.open_shadow_position = AsyncMock(return_value=True)
        d.post_shadow_maker_entry = AsyncMock(return_value=True)
        d._get_pyth_intraday = AsyncMock(return_value={"spot": 210.0, "sigma_session": 0.25, "bars": []})
        d.fetch_books_batch = AsyncMock(return_value={
            "tok_nvda_y": {"bids": [{"price": "0.04", "size": "200"}], "asks": [{"price": "0.06", "size": "200"}]},
            "tok_nvda_n": {"bids": [{"price": "0.93", "size": "200"}], "asks": [{"price": "0.95", "size": "200"}]},
        })
        # Stub downstream non-Pyth sections cleanly via minimal attributes
        d.live_nba_board = []
        d.nba_prop_slates = {}
        d.nba_subperiod_slates = {}
        d.lp1_nba_em_bundles = {}
        d.lp1_nfl_em_bundles = {}
        d.nfl_prop_slates = {}
        d.aff1_bundles = {}
        d.soccer_trees = {}
        d.tennis_specs = {}
        d.esports_bo3_specs = {}
        d.cl1_specs = {}
        d.multisport_raw_events = {}
        d.uma_proposed_markets = {}
        d._scan_tradfi_sports_nr_core_called = True

        opps: list[dict] = []
        with patch("src.polymarket_research.alpha_124_shadow_daemon.detect_pyth_close_vs_hit_boxes", return_value=[]):
            try:
                asyncio.run(d._scan_tradfi_sports_nr_core(opps, now))
            except AttributeError:
                # Downstream unrelated scanners after Pyth section may read uninitialized attributes on bare stub
                pass

        # CM_B2 MUST have recorded a shadow position even with riskless_bridge_only=True, and ZERO live emits!
        self.assertGreaterEqual(d.open_shadow_position.await_count, 1, "CM_B2 must open shadow position in --riskless-bridge-only mode")
        call_kw = d.open_shadow_position.await_args.kwargs
        self.assertEqual(call_kw.get("sleeve"), "CM_B2_PYTH_SESSION_NO_LOCK")
        self.assertEqual(d.emit_live_single_leg_lock_candidate.call_count, 0, "CM_B2 must NEVER emit live taker orders before 20W proof")
        self.assertEqual(d.emit_live_single_leg_maker_lock_candidate.call_count, 0, "CM_B2 must NEVER emit live maker orders before 20W proof")

    # =====================================================================
    # 7. Equity-Adaptive LP_2A Orchestrator Wiring ($211 vs $500 + Opt-Out)
    # =====================================================================
    def test_09_lp2a_orchestrator_equity_adaptive_211_vs_500_and_opt_out(self) -> None:
        now = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            cands_p = Path(td) / "v8_lp_cover_floor_candidates.json"
            cands_p.write_text(json.dumps({"candidates": []}), encoding="utf-8")

            def _run_orch(nav_usd: float, cfg_override: dict) -> dict:
                ex = SimpleNamespace(
                    get_collateral_balance=lambda: nav_usd,
                    post_maker_entry_order=lambda *a, **kw: {"success": False},
                )
                hv = SimpleNamespace(
                    executor=ex,
                    dry_run=True,
                    _last_known_collateral=nav_usd,
                    live_bankroll=nav_usd,
                    active_positions={},
                    pending_entry_intents={},
                    closed_positions=[],
                    _v8_lp_2a_candidates_path=cands_p,
                    _riskless_boxes_cfg={
                        "enable_v8_lp_2a_cover_floor_complete_set": True,
                        "v8_lp_2a_max_concurrent_slots": 8,
                        "v8_lp_2a_max_slot_usd": 25.0,
                        "v8_lp_2a_max_total_nav_pct": 0.75,
                        "v8_lp_2a_max_cluster_nav_pct": 0.15,
                        "v8_lp_2a_max_scratch_loss_usd": 1.00,
                        **cfg_override,
                    },
                )
                step_v8_lp_2a_cover_floor_orchestrator(hv, now_ts=now)
                return dict(getattr(hv, "lp2a_runtime_summary", {}) or {})

            # $211 live bankroll: exact $25 / 8-slot / $1.00 scratch preservation
            s_211 = _run_orch(211.0, {"v8_lp_2a_enable_equity_adaptive_scaling": True})
            self.assertEqual(s_211.get("adaptive_tier"), "BASE_LT_280")
            self.assertEqual(s_211.get("effective_max_slots"), 8)
            self.assertAlmostEqual(float(s_211.get("effective_max_slot_usd", 0.0)), 25.0, places=2)
            self.assertAlmostEqual(float(s_211.get("effective_max_scratch_usd", 0.0)), 1.00, places=2)

            # $500 NAV: automatically unlocks Stage 3 (12 slots, $60 slot cap, $2.10 scratch cap)
            s_500 = _run_orch(500.0, {"v8_lp_2a_enable_equity_adaptive_scaling": True})
            self.assertEqual(s_500.get("adaptive_tier"), "STAGE3_QMIN50_480")
            self.assertEqual(s_500.get("effective_max_slots"), 12)
            self.assertAlmostEqual(float(s_500.get("effective_max_slot_usd", 0.0)), 60.0, places=2)
            self.assertAlmostEqual(float(s_500.get("effective_max_scratch_usd", 0.0)), 2.10, places=2)

            # Explicit opt-out stays locked at base config even at $1,200 NAV!
            s_optout = _run_orch(1200.0, {"v8_lp_2a_enable_equity_adaptive_scaling": False})
            self.assertEqual(s_optout.get("adaptive_tier"), "BASE_STATIC")
            self.assertEqual(s_optout.get("effective_max_slots"), 8)
            self.assertAlmostEqual(float(s_optout.get("effective_max_slot_usd", 0.0)), 25.0, places=2)
            self.assertAlmostEqual(float(s_optout.get("effective_max_scratch_usd", 0.0)), 1.00, places=2)


if __name__ == "__main__":
    unittest.main()
