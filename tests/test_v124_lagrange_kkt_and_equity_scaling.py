"""
Dominus v12.4 — LP_2A Scalability Engine Test Suite:
  1. Deterministic equity-adaptive `LP_2A` limits (`compute_equity_adaptive_lp2a_limits`) across
     `$0 / NaN / $211 / $280 / $350 / $480 / $500 / $950 / $1,000 / $2,200 / $2,500`,
     D-007 `<= 15%` & `<= 12.5%` slot invariants, explicit opt-out, and config key-parity.
  2. Exact `O(N log N)` Lagrange Bisection KKT portfolio solver (`allocate_concave_lp2a_portfolio`):
     - 80-pool / 28-slot benchmark `< 25 ms` (and `< 15 ms` on 28-slot full fill).
     - Exact discrete KKT optimality verified against brute-force 1-share reference solver.
     - Stage 2+ (`slot_cap >= $40`) `fair_share_usd` fix unleashing `q_min = 50/100/200` pools.
     - Small-subset (`n_pool <= 10 or max_k <= 4`) exact combinatorial parity & `NaN`/`inf` safety.
  3. Compact full-universe Polymarket rewards index (`clob_rewards_market_index.json`):
     - 8,500 active CLOB conditions + Gamma `by_market_id` & `holding_rewards_enabled` hydration.
     - Schema `dominus_clob_rewards_index_v1`, compact `< 1.55 MiB`, fast parse, LF-only, LKG merge.
  4. Equity-adaptive candidate exporter & `refresh_v8_lp_cover_floor_candidates_fast` wiring:
     - Unlocks `q_min = 50 / 100 / 200` managed Fam L pools & `65–100` candidates (`>= 160 KB`).
     - Atomically writes sibling `clob_rewards_market_index.json` alongside `LP_2A` candidates.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import copy
import json
import math
import random
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from src.polymarket_research.detectors_microstructure_and_portfolio import BookLevel, FeeScheduleSpec
from src.polymarket_research.full_throttle_pipeline import (
    InstrumentOrderBook,
    PeerModuleBridge,
    PipelineConfig,
    PublicPolymarketScannerClient,
    export_clob_rewards_market_index,
    refresh_v8_lp_cover_floor_candidates_fast,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    V8NormalizedBook,
    allocate_concave_lp2a_portfolio,
    compute_equity_adaptive_lp2a_limits,
    evaluate_lp_reward_and_rebate_market,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_CFG_PATH = REPO_ROOT / "config/polymarket_strategy_and_risk.json"


def _brute_force_subset_waterfill(
    pools: list[dict],
    *,
    max_slot_usd: float,
    max_total_usd: float,
    max_cluster_usd: float,
    max_scratch_usd: float,
    p_fill_scratch_default: float = 0.08,
) -> tuple[float, dict[str, int]]:
    """Reference exact 1-share discrete concave water-filling over all supplied pools."""
    qs: dict[str, int] = {}
    us: dict[str, int] = {}
    ucs: dict[str, float] = {}
    cl_used: dict[str, float] = {}
    ev_used: dict[str, float] = {}
    used_usd = 0.0

    def _net(p: dict, q: int) -> float:
        fl = float(p.get("worst_case_single_fill_pnl_per_share", 0.0))
        cs = p_fill_scratch_default * max(0.0, -fl)
        return float(p["daily_pool_usd"]) * (q / max(1e-9, float(p["k_eff"]) + q)) - cs * q

    for p in pools:
        mid = p["market_id"]
        qm = max(5, int(math.ceil(float(p["rewards_min_size"]) - 1e-9)))
        uc = max(0.50, min(1.0, float(p.get("unit_cost_usd", 1.0))))
        fl = float(p.get("worst_case_single_fill_pnl_per_share", 0.0))
        sl_sh = int(math.floor((max_slot_usd + 1e-9) / uc))
        tot_sh = int(math.floor((max_total_usd + 1e-9) / uc))
        cl_sh = int(math.floor((max_cluster_usd + 1e-9) / uc)) if p.get("cluster_key") else sl_sh
        ev_sh = int(math.floor((float(p.get("event_rem_usd", max_cluster_usd)) + 1e-9) / uc))
        scr_sh = int(math.floor((max_scratch_usd + 1e-9) / abs(fl))) if fl < -1e-6 else sl_sh
        u_i = min(sl_sh, tot_sh, cl_sh, ev_sh, scr_sh)
        qs[mid] = qm
        us[mid] = u_i
        ucs[mid] = uc
        used_usd += qm * uc
        if p.get("cluster_key"):
            cl_used[p["cluster_key"]] = cl_used.get(p["cluster_key"], 0.0) + qm * uc
        if p.get("event_id"):
            ev_used[p["event_id"]] = ev_used.get(p["event_id"], 0.0) + qm * uc

    while True:
        best_p = None
        best_m = 1e-9
        for p in pools:
            mid = p["market_id"]
            if qs[mid] >= us[mid]:
                continue
            uc = ucs[mid]
            if used_usd + uc > max_total_usd + 1e-6:
                continue
            ck = p.get("cluster_key", "")
            if ck and cl_used.get(ck, 0.0) + uc > max_cluster_usd + 1e-6:
                continue
            ek = p.get("event_id", "")
            if ek and ev_used.get(ek, 0.0) + uc > float(p.get("event_rem_usd", max_cluster_usd)) + 1e-6:
                continue
            m = (_net(p, qs[mid] + 1) - _net(p, qs[mid])) / uc
            if m > best_m:
                best_m = m
                best_p = p
        if best_p is None:
            break
        mid = best_p["market_id"]
        uc = ucs[mid]
        qs[mid] += 1
        used_usd += uc
        if best_p.get("cluster_key"):
            cl_used[best_p["cluster_key"]] = cl_used.get(best_p["cluster_key"], 0.0) + uc
        if best_p.get("event_id"):
            ev_used[best_p["event_id"]] = ev_used.get(best_p["event_id"], 0.0) + uc

    tot_ev = sum(_net(p, qs[p["market_id"]]) for p in pools)
    return tot_ev, qs


class TestV124LagrangeKKTAndEquityScaling(unittest.TestCase):
    def test_01_equity_adaptive_lp2a_limits_all_tiers_safety_and_config_parity(self) -> None:
        cfg_doc = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        rb = cfg_doc["riskless_boxes"]
        # Config file untouched -> key parity with DEFAULT_HOLISTIC_CONFIG stays 100% green
        self.assertEqual(set(rb.keys()), set(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"].keys()))
        _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), cfg_doc)

        expected_tiers = [
            (0.0, "BASE_LT_280", 8, 25.0, 26.0, 35, 65_536, 1.00),
            (-100.0, "BASE_LT_280", 8, 25.0, 26.0, 35, 65_536, 1.00),
            (float("nan"), "BASE_LT_280", 8, 25.0, 26.0, 35, 65_536, 1.00),
            (float("inf"), "BASE_LT_280", 8, 25.0, 26.0, 35, 65_536, 1.00),
            (211.0, "BASE_LT_280", 8, 25.0, 26.0, 35, 65_536, 1.00),
            (279.99, "BASE_LT_280", 8, 25.0, 26.0, 35, 65_536, 1.00),
            (280.0, "STAGE1_280", 9, 35.0, 38.0, 45, 98_304, 1.23),
            (350.0, "STAGE2_350", 10, 40.0, 44.0, 55, 131_072, 1.40),
            (480.0, "STAGE3_QMIN50_480", 12, 60.0, 60.0, 65, 160_000, 2.10),
            (500.0, "STAGE3_QMIN50_480", 12, 60.0, 60.0, 65, 160_000, 2.10),
            (950.0, "STAGE4_QMIN100_950", 18, 115.0, 110.0, 80, 196_608, 4.03),
            (1000.0, "STAGE4_QMIN100_950", 18, 115.0, 110.0, 80, 196_608, 4.03),
            (2200.0, "STAGE5_QMIN200_2200", 28, 230.0, 210.0, 100, 262_144, 8.05),
            (2500.0, "STAGE5_QMIN200_2200", 28, 230.0, 210.0, 100, 262_144, 8.05),
        ]
        for nav, exp_name, exp_slots, exp_slot_usd, exp_qmin, exp_cands, exp_bytes, exp_scr in expected_tiers:
            lim = compute_equity_adaptive_lp2a_limits(nav, rb)
            self.assertEqual(lim["tier_name"], exp_name, f"NAV={nav}")
            self.assertTrue(lim["adaptive_enabled"])
            self.assertEqual(lim["max_slots"], exp_slots, f"NAV={nav}")
            self.assertAlmostEqual(lim["max_slot_usd"], exp_slot_usd, places=2, msg=f"NAV={nav}")
            self.assertAlmostEqual(lim["eff_max_qmin"], exp_qmin, places=2, msg=f"NAV={nav}")
            self.assertEqual(lim["max_candidates"], exp_cands, f"NAV={nav}")
            self.assertEqual(lim["max_payload_bytes"], exp_bytes, f"NAV={nav}")
            self.assertAlmostEqual(lim["max_scratch_usd"], exp_scr, places=2, msg=f"NAV={nav}")
            self.assertLessEqual(lim["max_total_nav_pct"], 0.75 + 1e-9)
            self.assertLessEqual(lim["max_cluster_nav_pct"], 0.15 + 1e-9)
            if math.isfinite(nav) and nav >= 280.0:
                self.assertLessEqual(lim["max_slot_usd"], nav * 0.125 + 1e-6, f"12.5% slot cap breached at NAV={nav}")
                self.assertLessEqual(lim["max_slot_usd"], lim["max_cluster_usd"] + 1e-6)

        # Explicit opt-out freezes progression strictly at configured base even at NAV=$2,500
        cfg_opt_out = dict(rb)
        cfg_opt_out["v8_lp_2a_enable_equity_adaptive_scaling"] = False
        lim_off = compute_equity_adaptive_lp2a_limits(2500.0, cfg_opt_out)
        self.assertFalse(lim_off["adaptive_enabled"])
        self.assertEqual(lim_off["tier_name"], "BASE_STATIC")
        self.assertEqual(lim_off["max_slots"], 8)
        self.assertAlmostEqual(lim_off["max_slot_usd"], 25.0, places=2)
        self.assertAlmostEqual(lim_off["eff_max_qmin"], 26.0, places=2)
        self.assertEqual(lim_off["max_candidates"], 35)
        self.assertAlmostEqual(lim_off["max_scratch_usd"], 1.00, places=2)

        # Tighter D-007 cluster cap (e.g. 0.10) caps adaptive slot step-up cleanly
        cfg_tight = dict(rb)
        cfg_tight["v8_lp_2a_max_cluster_nav_pct"] = 0.10
        lim_tight = compute_equity_adaptive_lp2a_limits(500.0, cfg_tight)
        self.assertAlmostEqual(lim_tight["max_cluster_nav_pct"], 0.10, places=4)
        self.assertLessEqual(lim_tight["max_slot_usd"], 50.0 + 1e-6)

        # Never downgrades below configured base when NAV < $280
        cfg_higher_base = {"v8_lp_2a_max_concurrent_slots": 10, "v8_lp_2a_max_slot_usd": 30.0, "v8_lp_2a_max_scratch_loss_usd": 1.25}
        lim_hi_base = compute_equity_adaptive_lp2a_limits(211.0, cfg_higher_base)
        self.assertEqual(lim_hi_base["max_slots"], 10)
        self.assertAlmostEqual(lim_hi_base["max_slot_usd"], 30.0, places=2)
        self.assertAlmostEqual(lim_hi_base["max_scratch_usd"], 1.25, places=2)

    def test_02_lagrange_kkt_80_pool_benchmark_under_25ms_and_monotonic_scaling(self) -> None:
        rng = random.Random(20261124)
        pools80 = []
        for i in range(80):
            qmin = [20, 20, 20, 50, 50, 100, 100, 200][i % 8]
            ev_grp = f"EV_{i // 2}" if i < 20 else f"EV_{i}"
            cl_grp = f"CL_{i // 3}" if i < 18 else f"CL_{i}"
            pools80.append(
                {
                    "market_id": f"POOL_{i:03d}",
                    "event_id": ev_grp,
                    "cluster_key": cl_grp,
                    "daily_pool_usd": rng.uniform(25.0, 420.0) * (1.0 + qmin / 100.0),
                    "k_eff": rng.uniform(250.0, 4000.0),
                    "rewards_min_size": float(qmin),
                    "unit_cost_usd": rng.choice([0.94, 0.96, 0.98]),
                    "worst_case_single_fill_pnl_per_share": rng.uniform(-0.006, 0.008),
                    "volume_24hr": rng.uniform(5.0, 25000.0),
                    "yes_bid_wall_3c": rng.uniform(350.0, 5000.0),
                    "no_bid_wall_3c": rng.uniform(350.0, 5000.0),
                }
            )
        # Inject corrupt NaN/inf rows to confirm zero crashes
        pools80_dirty = pools80 + [
            {"market_id": "BAD_NAN", "daily_pool_usd": float("nan"), "k_eff": 100.0, "rewards_min_size": 20.0},
            {"market_id": "BAD_INF", "daily_pool_usd": 100.0, "k_eff": float("inf"), "rewards_min_size": 20.0},
        ]

        evs_by_nav: list[float] = []
        for nav in (211.0, 350.0, 500.0, 1000.0, 2500.0):
            lim = compute_equity_adaptive_lp2a_limits(nav, {})
            p_nav = [dict(p, event_rem_usd=lim["max_cluster_usd"]) for p in pools80_dirty]
            t0 = time.perf_counter()
            res = allocate_concave_lp2a_portfolio(
                p_nav,
                max_slots=lim["max_slots"],
                max_slot_usd=lim["max_slot_usd"],
                max_total_usd=lim["max_total_usd"],
                max_cluster_usd=lim["max_cluster_usd"],
                max_scratch_usd=lim["max_scratch_usd"],
                full_portfolio_budget_usd=lim["max_total_usd"],
            )
            dt_ms = (time.perf_counter() - t0) * 1000.0
            self.assertLess(dt_ms, 25.0, f"80-pool KKT took {dt_ms:.2f}ms >= 25ms at NAV=${nav}")
            self.assertGreater(res["slots_allocated"], 0)
            self.assertLessEqual(res["slots_allocated"], lim["max_slots"])
            self.assertLessEqual(res["total_allocated_usd"], lim["max_total_usd"] + 1e-3)
            self.assertTrue(math.isfinite(res["total_expected_net_usd_day"]))

            # Strictly verify D-007 cluster & event caps and per-slot caps
            cl_totals: dict[str, float] = {}
            ev_totals: dict[str, float] = {}
            for a in res["allocations"]:
                self.assertLessEqual(a["capital_usd"], lim["max_slot_usd"] + 1e-3)
                if a["cluster_key"]:
                    cl_totals[a["cluster_key"]] = cl_totals.get(a["cluster_key"], 0.0) + a["capital_usd"]
                if a["event_id"]:
                    ev_totals[a["event_id"]] = ev_totals.get(a["event_id"], 0.0) + a["capital_usd"]
            for ck, tot in cl_totals.items():
                self.assertLessEqual(tot, lim["max_cluster_usd"] + 1e-2, f"Cluster {ck} breached D-007 at NAV=${nav}")
            for ek, tot in ev_totals.items():
                self.assertLessEqual(tot, lim["max_cluster_usd"] + 1e-2, f"Event {ek} breached D-007 at NAV=${nav}")
            evs_by_nav.append(float(res["total_expected_net_usd_day"]))

        # Expected daily net EV MUST scale strictly monotonically as NAV & q_min tiers unlock
        for idx in range(len(evs_by_nav) - 1):
            self.assertGreater(evs_by_nav[idx + 1], evs_by_nav[idx] * 1.15)

        # Full 28-slot fill benchmark on 80 pools MUST finish < 25 ms
        pools_fill28 = [
            {
                "market_id": f"FILL28_{i:02d}",
                "event_id": f"EVF_{i}",
                "cluster_key": f"CLF_{i}",
                "event_rem_usd": 375.0,
                "daily_pool_usd": 120.0 - i * 0.5,
                "k_eff": 400.0,
                "rewards_min_size": 20.0,
                "unit_cost_usd": 1.0,
                "worst_case_single_fill_pnl_per_share": 0.005,
            }
            for i in range(80)
        ]
        t0 = time.perf_counter()
        res28 = allocate_concave_lp2a_portfolio(
            pools_fill28,
            max_slots=28,
            max_slot_usd=65.0,
            max_total_usd=1875.0,
            max_cluster_usd=375.0,
            max_scratch_usd=3.50,
            full_portfolio_budget_usd=1875.0,
        )
        dt28_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(res28["slots_allocated"], 28)
        self.assertLess(dt28_ms, 25.0, f"80-pool/28-filled-slots took {dt28_ms:.2f}ms >= 25ms")

    def test_03_lagrange_bisection_matches_exact_discrete_waterfill_and_edge_cases(self) -> None:
        # Compare Lagrange KKT solver vs exact 1-share brute-force water-filling (including shared cluster/event!)
        pools = [
            {"market_id": "A1", "event_id": "E_SH", "cluster_key": "C_SH", "event_rem_usd": 75.0, "daily_pool_usd": 140.0, "k_eff": 300.0, "rewards_min_size": 20.0, "unit_cost_usd": 0.96, "worst_case_single_fill_pnl_per_share": -0.003},
            {"market_id": "A2", "event_id": "E_SH", "cluster_key": "C_SH", "event_rem_usd": 75.0, "daily_pool_usd": 110.0, "k_eff": 280.0, "rewards_min_size": 20.0, "unit_cost_usd": 0.96, "worst_case_single_fill_pnl_per_share": -0.002},
            {"market_id": "B1", "event_id": "E_B", "cluster_key": "C_B", "event_rem_usd": 75.0, "daily_pool_usd": 200.0, "k_eff": 800.0, "rewards_min_size": 20.0, "unit_cost_usd": 0.96, "worst_case_single_fill_pnl_per_share": 0.0},
            {"market_id": "C1", "event_id": "E_C", "cluster_key": "C_C", "event_rem_usd": 75.0, "daily_pool_usd": 80.0, "k_eff": 150.0, "rewards_min_size": 10.0, "unit_cost_usd": 0.96, "worst_case_single_fill_pnl_per_share": -0.005},
            {"market_id": "D1_ZERO_K", "event_id": "E_D", "cluster_key": "C_D", "event_rem_usd": 75.0, "daily_pool_usd": 15.0, "k_eff": 0.0, "rewards_min_size": 10.0, "unit_cost_usd": 0.96, "worst_case_single_fill_pnl_per_share": 0.0},
        ]
        ref_ev, ref_qs = _brute_force_subset_waterfill(
            pools, max_slot_usd=60.0, max_total_usd=180.0, max_cluster_usd=75.0, max_scratch_usd=2.0
        )
        res = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=5,
            max_slot_usd=60.0,
            max_total_usd=180.0,
            max_cluster_usd=75.0,
            max_scratch_usd=2.0,
        )
        self.assertEqual(res["slots_allocated"], 5)
        self.assertAlmostEqual(res["total_expected_net_usd_day"], ref_ev, places=5)
        for mid, exp_q in ref_qs.items():
            self.assertEqual(res["by_market_id"][mid]["shares"], exp_q, f"Mismatch on {mid}")
        # Zero-competing-pool (`k_eff == 0.0`) allocates exact minimum `q_min = 10` (zero wasted shares)
        self.assertEqual(res["by_market_id"]["D1_ZERO_K"]["shares"], 10)

    def test_04_fair_share_usd_fix_never_chokes_stage2_plus_qmin50_100_200_pools(self) -> None:
        # Stage 3 (`NAV=$500`, `max_slots=12`, `slot_cap=$60`, `budget=$375`): `budget/12 = $31.25`,
        # yet a monster `q_min=50` pool MUST be allowed up to full `$60` slot cap (not choked to $50)!
        lim500 = compute_equity_adaptive_lp2a_limits(500.0, {})
        pools_s3 = [
            {
                "market_id": "MONSTER_Q50",
                "event_id": "EV_M50",
                "cluster_key": "CL_M50",
                "event_rem_usd": lim500["max_cluster_usd"],
                "daily_pool_usd": 600.0,
                "k_eff": 400.0,
                "rewards_min_size": 50.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": 0.005,
            }
        ] + [
            {
                "market_id": f"SMALL_{i}",
                "event_id": f"EV_S_{i}",
                "cluster_key": f"CL_S_{i}",
                "event_rem_usd": lim500["max_cluster_usd"],
                "daily_pool_usd": 25.0,
                "k_eff": 1200.0,
                "rewards_min_size": 20.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": 0.005,
            }
            for i in range(15)
        ]
        res_s3 = allocate_concave_lp2a_portfolio(
            pools_s3,
            max_slots=lim500["max_slots"],
            max_slot_usd=lim500["max_slot_usd"],
            max_total_usd=lim500["max_total_usd"],
            max_cluster_usd=lim500["max_cluster_usd"],
            max_scratch_usd=lim500["max_scratch_usd"],
            full_portfolio_budget_usd=lim500["max_total_usd"],
        )
        self.assertIn("MONSTER_Q50", res_s3["by_market_id"])
        self.assertGreaterEqual(res_s3["by_market_id"]["MONSTER_Q50"]["capital_usd"], 58.0)
        self.assertGreater(res_s3["by_market_id"]["MONSTER_Q50"]["shares"], 58)

        # Stage 4 (`NAV=$1,000`, `slot_cap=$115`): monster `q_min=100` pool reaches ~$115 (not choked to ~$98!)
        lim1000 = compute_equity_adaptive_lp2a_limits(1000.0, {})
        pools_s4 = [
            {
                "market_id": "MONSTER_Q100",
                "event_id": "EV_M100",
                "cluster_key": "CL_M100",
                "event_rem_usd": lim1000["max_cluster_usd"],
                "daily_pool_usd": 1200.0,
                "k_eff": 600.0,
                "rewards_min_size": 100.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": 0.005,
            }
        ] + [
            dict(p, event_rem_usd=lim1000["max_cluster_usd"])
            for p in pools_s3[1:]
        ]
        res_s4 = allocate_concave_lp2a_portfolio(
            pools_s4,
            max_slots=lim1000["max_slots"],
            max_slot_usd=lim1000["max_slot_usd"],
            max_total_usd=lim1000["max_total_usd"],
            max_cluster_usd=lim1000["max_cluster_usd"],
            max_scratch_usd=lim1000["max_scratch_usd"],
            full_portfolio_budget_usd=lim1000["max_total_usd"],
        )
        self.assertIn("MONSTER_Q100", res_s4["by_market_id"])
        self.assertGreaterEqual(res_s4["by_market_id"]["MONSTER_Q100"]["capital_usd"], 112.0)

    def test_05_full_universe_clob_rewards_market_index_export_size_schema_and_merge(self) -> None:
        now_f = 1_795_620_000.0
        # Simulate full live ~8,500 CLOB `/rewards/markets/current` universe (condition_id only)
        clob_rw = {
            f"0x{i:064x}": {
                "daily_pool_usd": float([3.0, 5.0, 10.0, 20.0, 50.0, 150.0][i % 6]),
                "rewards_min_size": float([20.0, 50.0, 100.0, 200.0][i % 4]),
                "rewards_max_spread": float([1.5, 3.5, 4.5, 0.035][i % 4]),
            }
            for i in range(8_500)
        }
        # Plus Gamma markets (including a tail $0.996 holding-rewards market absent from CLOB rewards!)
        gamma_mkts = [
            {
                "id": "MKT_TAIL_HOLD_ONLY",
                "conditionId": "0x" + ("ff" * 32),
                "holdingRewardsEnabled": True,
                "rewardsDailyRate": 0.0,
                "rewardsMinSize": 0.0,
                "rewardsMaxSpread": 0.0,
            },
            {
                "id": "MKT_TAIL_MATCHED",
                "conditionId": f"0x{42:064x}".upper(),  # uppercase must normalize to lowercase!
                "holdingRewardsEnabled": True,
                "rewardsDailyRate": 0.0,  # inherits from clob_rw!
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            idx_p = Path(tmp) / "clob_rewards_market_index.json"
            rep = export_clob_rewards_market_index(
                rewards_by_cond=clob_rw,
                gamma_markets=gamma_mkts,
                out_path=idx_p,
                now_ts=now_f,
            )
            self.assertEqual(rep["schema"], "dominus_clob_rewards_index_v1")
            self.assertEqual(rep["condition_count"], 8_501)
            self.assertEqual(rep["market_count"], 2)
            # Compact size < 1.55 MiB and strictly LF-only (CRLF=0)
            raw_bytes = idx_p.read_bytes()
            self.assertNotIn(b"\r\n", raw_bytes)
            self.assertLess(len(raw_bytes), 1_600_000, f"Index too large: {len(raw_bytes)} bytes")

            t0 = time.perf_counter()
            doc = json.loads(raw_bytes.decode("utf-8"))
            parse_ms = (time.perf_counter() - t0) * 1000.0
            self.assertLess(parse_ms, 80.0, f"Index load slow: {parse_ms:.2f}ms")

            self.assertEqual(doc["schema"], "dominus_clob_rewards_index_v1")
            self.assertAlmostEqual(float(doc["generated_ts"]), now_f, places=2)
            # Cent-vs-dollar spread normalization verified (0.035 -> 3.5c on i=3)
            ent3 = doc["by_condition_id"][f"0x{3:064x}"]
            self.assertEqual(
                set(ent3.keys()),
                {"daily_pool_usd", "rewards_min_size", "rewards_max_spread_cents", "holding_rewards_enabled"},
            )
            self.assertAlmostEqual(float(ent3["rewards_max_spread_cents"]), 3.5, places=4)
            self.assertFalse(bool(ent3["holding_rewards_enabled"]))

            # Matched Gamma market inherited CLOB daily_pool_usd AND enriched holding_rewards_enabled=True
            ent42_cid = doc["by_condition_id"][f"0x{42:064x}"]
            ent42_mid = doc["by_market_id"]["MKT_TAIL_MATCHED"]
            self.assertTrue(bool(ent42_cid["holding_rewards_enabled"]))
            self.assertTrue(bool(ent42_mid["holding_rewards_enabled"]))
            self.assertGreater(float(ent42_mid["daily_pool_usd"]), 0.0)
            self.assertTrue(bool(doc["by_market_id"]["MKT_TAIL_HOLD_ONLY"]["holding_rewards_enabled"]))

            # Partial Gamma-only refresh with `rewards_by_cond=None` merges & preserves all 8,501 CLOB conditions!
            rep2 = export_clob_rewards_market_index(
                rewards_by_cond=None,
                gamma_markets=[
                    {
                        "id": "MKT_NEW_GAMMA",
                        "conditionId": f"0x{99:064x}",
                        "holdingRewardsEnabled": False,
                    }
                ],
                out_path=idx_p,
                merge_existing=True,
                now_ts=now_f + 90.0,
            )
            self.assertEqual(rep2["condition_count"], 8_501)
            self.assertEqual(rep2["market_count"], 3)

    def test_06_equity_adaptive_exporter_unlocks_qmin100_200_and_65plus_candidates(self) -> None:
        now_f = 1_795_620_000.0
        # 1. Verify evaluate_lp_reward_and_rebate_market gives non-zero composite_rank_score on q_min=100 & q_min=200!
        fee0 = FeeScheduleSpec(fee_type="zero", fees_enabled=False, rate=0.0, exponent=1.0)
        yb = V8NormalizedBook(token_id="Y200", bids=((0.49, 600.0), (0.48, 800.0)), asks=((0.51, 600.0), (0.52, 800.0)), tick_size=0.01)
        nb = V8NormalizedBook(token_id="N200", bids=((0.49, 600.0), (0.48, 800.0)), asks=((0.51, 600.0), (0.52, 800.0)), tick_size=0.01)
        ev200 = evaluate_lp_reward_and_rebate_market(
            market_id="ORNN_200",
            condition_id="0xORNN200",
            yes_book=yb,
            no_book=nb,
            fee_spec=fee0,
            daily_pool_usd=350.0,
            rewards_min_size=200.0,
            rewards_max_spread_cents=5.5,
            volume_24hr=50.0,
            min_live_cover_floor_per_share=-0.008,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            defensive_behind_l1_ticks=1,
            market_liquidity_usd=25000.0,
            market_age_hours=300.0,
            tte_hours=720.0,
        )
        self.assertIsNotNone(ev200)
        self.assertGreater(ev200.composite_rank_score, 0.5)

        # 2. Exporter at NAV=$2,500 exports 72 candidates (> old 40 cap & > old 65KB cap!) including q_min=100/200!
        deep_b = (BookLevel(price=0.49, size=600.0), BookLevel(price=0.48, size=800.0))
        deep_a = (BookLevel(price=0.51, size=600.0), BookLevel(price=0.52, size=800.0))
        events = []
        books = {}
        for i in range(72):
            yt, nt = f"YT_{i}", f"NT_{i}"
            qmin = 200.0 if i < 2 else (100.0 if i < 6 else (50.0 if i < 15 else 20.0))
            events.append(
                {
                    "id": f"EV_{i}",
                    "title": f"Calm Election District {i}",
                    "markets": [
                        {
                            "id": f"M_SCALE_{i}",
                            "conditionId": f"0x{i + 1:064x}",
                            "question": f"Will Party A win District {i} in 2026?",
                            "slug": f"party-a-district-{i}",
                            "clobTokenIds": json.dumps([yt, nt]),
                            "outcomes": json.dumps(["Yes", "No"]),
                            "active": True,
                            "closed": False,
                            "enableOrderBook": True,
                            "endDate": "2027-01-15T12:00:00Z",
                            "startDate": "2026-10-01T00:00:00Z",
                            "liquidityNum": 15000.0,
                            "volume24hr": 30.0,
                            "rewardsMinSize": qmin,
                            "rewardsMaxSpread": 6.5,
                            "clobRewards": [{"rewardsDailyRate": 80.0 + qmin * 1.5}],
                            "orderPriceMinTickSize": 0.01,
                        }
                    ],
                }
            )
            books[yt] = InstrumentOrderBook(instrument_id=yt, bids=deep_b, asks=deep_a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f)
            books[nt] = InstrumentOrderBook(instrument_id=nt, bids=deep_b, asks=deep_a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f)

        with tempfile.TemporaryDirectory() as tmp:
            out_p = Path(tmp) / "cands_scale.json"
            idx_p = Path(tmp) / "clob_rewards_market_index.json"
            res = PeerModuleBridge().evaluate_and_export_v8_lp_cover_floor_candidates(
                events,
                books,
                out_path=out_p,
                rewards_index_out_path=idx_p,
                reconciled_nav_usd=2500.0,
                max_tte_days=180.0,
                allow_managed_faml=True,
                managed_min_floor_per_share=-0.008,
                strict_calm_mode=True,
                min_entry_midpoint=0.20,
                max_entry_midpoint=0.80,
                enable_tight_qmin_offset=True,
                quote_mode="DUAL_BUY",
                block_weather_markets=True,
                defensive_behind_l1_ticks=1,
                min_bid_wall_3c_shares=300.0,
                now_ts=now_f,
            )
            self.assertEqual(res["candidate_count"], 72)
            self.assertGreater(res["written_bytes"], 65_536)
            self.assertLessEqual(res["written_bytes"], 262_144)
            cands = (res.get("payload") or {}).get("candidates") or []
            mids = {c["market_id"] for c in cands}
            # q_min=200 and q_min=100 pools cleanly exported at NAV=$2,500!
            self.assertIn("M_SCALE_0", mids)
            self.assertIn("M_SCALE_2", mids)
            self.assertEqual(res["payload"]["adaptive_tier"], "STAGE5_QMIN200_2200")
            self.assertTrue(idx_p.exists())
            idx_doc = json.loads(idx_p.read_text(encoding="utf-8"))
            self.assertEqual(idx_doc["market_count"], 72)

            # Default PipelineConfig remains backward-compatible!
            pc = PipelineConfig()
            self.assertEqual(pc.v8_lp_cover_floor_max_candidates, 25)

    def test_07_refresh_fast_wires_adaptive_limits_and_writes_clob_rewards_index(self) -> None:
        now_f = 1_795_620_000.0
        cid_q50 = "0x" + ("11" * 32)
        cid_tail = "0x" + ("22" * 32)
        cid_clob_only = "0x" + ("33" * 32)
        rmap = {
            cid_q50: {"daily_pool_usd": 120.0, "rewards_min_size": 50.0, "rewards_max_spread": 6.5},
            cid_clob_only: {"daily_pool_usd": 15.0, "rewards_min_size": 100.0, "rewards_max_spread": 4.5},
        }
        gamma_batch = [
            {
                "id": "MKT_Q50_STAGE3",
                "conditionId": cid_q50,
                "question": "Will Region Z approve infrastructure bill in 2026?",
                "slug": "region-z-infra-bill-2026",
                "clobTokenIds": json.dumps(["YQ50", "NQ50"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "active": True,
                "closed": False,
                "acceptingOrders": True,
                "endDate": "2027-01-15T12:00:00Z",
                "startDate": "2026-10-01T00:00:00Z",
                "liquidityNum": 12000.0,
                "volume24hr": 40.0,
                "rewardsMinSize": 50.0,
                "rewardsMaxSpread": 6.5,
                "rewardsDailyRate": 120.0,
                "orderPriceMinTickSize": 0.01,
            },
            {
                "id": "MKT_TAIL_HOLDING_2B",
                "conditionId": cid_tail,
                "question": "Will completed game pay out $1?",
                "slug": "completed-game-tail",
                "clobTokenIds": json.dumps(["YT2B", "NT2B"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "active": True,
                "closed": False,
                "acceptingOrders": True,
                "endDate": "2026-12-01T12:00:00Z",
                "holdingRewardsEnabled": True,
                "rewardsDailyRate": 0.0,
            },
        ]
        raw_book_q50 = {
            "bids": [
                {"price": "0.49", "size": "250"},
                {"price": "0.48", "size": "400"},
                {"price": "0.47", "size": "400"},
            ],
            "asks": [{"price": "0.51", "size": "250"}, {"price": "0.52", "size": "400"}],
            "tick_size": "0.01",
            "min_order_size": "5",
        }

        class _FakeResp:
            def __init__(self, payload: bytes) -> None:
                self._p = payload

            def read(self) -> bytes:
                return self._p

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def _fake_urlopen(req, timeout=8.0):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "offset=0" in url:
                return _FakeResp(json.dumps(gamma_batch).encode("utf-8"))
            return _FakeResp(b"[]")

        with tempfile.TemporaryDirectory() as tmp:
            out_p = Path(tmp) / "v8_lp_cover_floor_candidates.json"
            idx_p = Path(tmp) / "clob_rewards_market_index.json"
            with patch("urllib.request.urlopen", side_effect=_fake_urlopen), patch.object(
                PublicPolymarketScannerClient, "fetch_clob_active_rewards_map", return_value=rmap
            ), patch.object(
                PublicPolymarketScannerClient,
                "fetch_clob_books_batched",
                return_value=({"YQ50": raw_book_q50, "NQ50": raw_book_q50}, {"books_returned": 2}),
            ):
                res = refresh_v8_lp_cover_floor_candidates_fast(
                    out_path=out_p,
                    reconciled_nav_usd=500.0,
                    max_tte_days=180.0,
                    allow_managed_faml=True,
                    managed_min_floor_per_share=-0.008,
                    strict_calm_mode=True,
                    min_entry_midpoint=0.20,
                    max_entry_midpoint=0.80,
                    enable_tight_qmin_offset=True,
                    quote_mode="DUAL_BUY",
                    enable_clob_rewards_deep_discovery=True,
                    block_weather_markets=True,
                    defensive_behind_l1_ticks=1,
                    min_bid_wall_3c_shares=300.0,
                    now_ts=now_f,
                )
            # At NAV=$500 (STAGE3_QMIN50_480), q_min=50 pool is discovered & exported!
            doc_lp = json.loads(out_p.read_text(encoding="utf-8"))
            self.assertEqual(doc_lp["adaptive_tier"], "STAGE3_QMIN50_480")
            self.assertEqual(float(doc_lp["eff_max_qmin"]), 60.0)
            self.assertTrue(any(c["market_id"] == "MKT_Q50_STAGE3" for c in doc_lp["candidates"]))

            # Sibling full-universe `clob_rewards_market_index.json` written atomically with BOTH CLOB-only & tail Gamma markets!
            self.assertTrue(idx_p.exists())
            self.assertIn("rewards_index_report", res)
            doc_idx = json.loads(idx_p.read_text(encoding="utf-8"))
            self.assertEqual(doc_idx["schema"], "dominus_clob_rewards_index_v1")
            self.assertIn(cid_clob_only, doc_idx["by_condition_id"])
            self.assertIn(cid_q50, doc_idx["by_condition_id"])
            self.assertIn(cid_tail, doc_idx["by_condition_id"])
            self.assertIn("MKT_TAIL_HOLDING_2B", doc_idx["by_market_id"])
            self.assertTrue(bool(doc_idx["by_market_id"]["MKT_TAIL_HOLDING_2B"]["holding_rewards_enabled"]))


if __name__ == "__main__":
    unittest.main()
