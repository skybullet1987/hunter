"""
Tier 5 Adversarial Hardening Regression Suite (`tests/test_tier5_adversarial_hardening.py`).

Covers all 7 empirically reproduced gaps from Milestone M4 Phase 2 Iteration 1:
  - Gap 1: Token-bounded `is_5m_candidate_box` (`polymarket_live_harvester.py` & `riskless_protocol_v2_expansion.py`)
           restores 0.989/0.9925 walk caps & SCALE clip sizing on `15m_15m`/`1h_vs_15m`/`4h_vs_15m` while
           preserving PCL-037 `5m` protection on `5m`, `5m_5m`, `15m_vs_5m`.
  - Gap 2: `SnapshotCache._probe_once()` `sys.path[:]` restoration + standalone direct-execution bootstrap
           across root `tests/test_*.py` suites under `PYTHONPATH=""` and `PYTHONPATH="."`.
  - Gap 3: Canonical `sleeve_registry.py` coverage for `M3_LADDER_MONO_BOX`, `V7_*`, `GAS_*`, `WX_*`, and
           `MODE_4B_MAKER_FOK_CANARY`, preventing `UnifiedExecutionCoordinator` collateral misrouting & self-locks.
  - Gap 4: `audit_losing_trades.py` 3-Verdict Wall on `RISKLESS_PAA` legged-out R0 losses + disabled-sleeve
           flag enforcement (`LP_2A`, `S2_EXACT_TWAP_LOCK`, `DOMAIN_B`, `MODE_4B_MAKER_FOK_CANARY`).
  - Gap 5: `DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]` alignment with active safe production defaults.
  - Gap 6: Removal of `<990 KB` bundle cap instructions from `.agents/skills/trade-forensics/SKILL.md` (LF-clean).
  - Gap 7: `MakerMarkoutSampler.schedule_maker_fill` deduplication of `horizons_sec` preventing infinite heap loops.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys as _sys
import tempfile
import time
import types
import unittest
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

REPO_ROOT = _Path(__file__).resolve().parents[1]
_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    _PM_DATA_ISO = tests.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    tests._purge_and_flush_async_telemetry()
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


class TestTier5AdversarialHardening(unittest.TestCase):
    def test_gap1_token_bounded_5m_check_restores_15m_walk_caps_and_scale_sizing(self) -> None:
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
        from src.polymarket_research.riskless_protocol_v2_expansion import is_5m_candidate_box

        # Unit token-boundary checks
        for pos_box in (
            {"leg_a_horizon": "5m", "leg_b_horizon": "15m", "pair_horizons": "15m_vs_5m"},
            {"pair_horizons": "5m"},
            {"pair_horizons": "5m_5m"},
            {"pair_horizons": "15m_vs_5m"},
            {"pair_horizons": "5m_vs_1h"},
        ):
            self.assertTrue(is_5m_candidate_box(pos_box), f"Expected True for {pos_box}")

        for neg_box in (
            {"leg_a_horizon": "15m", "leg_b_horizon": "15m", "pair_horizons": "15m_15m"},
            {"leg_a_horizon": "1h", "leg_b_horizon": "15m", "pair_horizons": "1h_vs_15m"},
            {"leg_a_horizon": "4h", "leg_b_horizon": "15m", "pair_horizons": "4h_vs_15m"},
            {"leg_a_horizon": "1h", "leg_b_horizon": "1h", "pair_horizons": "1h_1h"},
            {"pair_horizons": "25m_15m"},
        ):
            self.assertFalse(is_5m_candidate_box(neg_box), f"Expected False for {neg_box}")

        # Integration check via live-CLOB-shaped PolymarketLiveHarvester at SCALE NAV=$263.94
        import src.polymarket_research.polymarket_live_harvester as hv_mod
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as td:
            td_p = _Path(td)
            (td_p / "alpha124_shadow_state.json").write_text(
                json.dumps({
                    "by_sleeve": {
                        "D1_SAME_ORACLE_DOMINANCE_BOX": {
                            "closed": 30, "losses": 0, "win_rate_pct": 100.0,
                            "realized_pnl_t1000_usd": 122.0, "legging_adjusted_pnl_t1000_usd": 121.0,
                        }
                    }
                }),
                encoding="utf-8",
            )
            harv = PolymarketLiveHarvester(dry_run=True)
            harv.dry_run = False
            harv._startup_reconciled = True
            harv.state_file = td_p / "harv_state.json"
            harv.holistic_v5_live_mode = True
            harv._last_known_collateral = 263.94
            harv.max_exposure = 240.0
            harv._is_v5_unleashed_active = lambda: True  # type: ignore[method-assign]
            harv.executor.auth_mode = "LIVE"
            harv.executor.client = types.SimpleNamespace()  # non-mocked client shape
            harv.executor.get_collateral_balance = lambda *a, **k: 263.94  # type: ignore[method-assign]
            harv._wallet_token_balance = lambda *a, **k: (0.0, "ONCHAIN")  # type: ignore[method-assign]
            harv.get_open_orders = lambda *a, **k: []  # type: ignore[method-assign]

            bk_quiet = {
                "bids": [{"price": "0.479", "size": "200.0"}],
                "asks": [{"price": "0.489", "size": "200.0"}],
            }
            bk_opp = {
                "bids": [{"price": "0.500", "size": "200.0"}],
                "asks": [{"price": "0.511", "size": "200.0"}],
            }
            harv.executor.get_market_book = lambda tok: bk_opp if str(tok).startswith("9") else bk_quiet  # type: ignore[method-assign]

            now_ts = time.time()
            budgets: dict[str, float] = {}
            walk_results: dict[str, dict] = {}
            with patch.object(hv_mod, "DATA_DIR", td_p):
                for idx, (pair_h, h_a, h_b) in enumerate((
                    ("1h_1h", "1h", "1h"),
                    ("15m_15m", "15m", "15m"),
                    ("1h_vs_15m", "1h", "15m"),
                    ("4h_vs_15m", "4h", "15m"),
                    ("15m_vs_5m", "15m", "5m"),
                ), 1):
                    cand = {
                        "box_id": f"BOX_{pair_h}",
                        "dedupe_key": f"DK_{pair_h}",
                        "box_type": "DOMINANCE",
                        "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                        "asset": "BTC",
                        "corridor_bps": 10.0,
                        "leg_a_side": "UP",
                        "leg_b_side": "DOWN",
                        "leg_a_strike": 70000.0,
                        "leg_b_strike": 70070.0,
                        "leg_a_limit_price": 0.489,
                        "leg_b_limit_price": 0.489,
                        "leg_a_horizon": h_a,
                        "leg_b_horizon": h_b,
                        "pair_horizons": pair_h,
                        "is_quiet_book": True,
                        "ts_unix": now_ts,
                        "expiry_ts": now_ts + 600.0,
                        "shares": 60,
                        "box_cost_net": 0.9881,
                        "max_box_cost_net": 0.989,
                        "leg_a_market_id": f"MA_{pair_h}",
                        "leg_b_market_id": f"MB_{pair_h}",
                        "leg_a_token_id": f"100000000000000000000{idx}1",
                        "leg_b_token_id": f"200000000000000000000{idx}2",
                        "leg_a_opp_token_id": f"900000000000000000000{idx}1",
                        "leg_b_opp_token_id": f"900000000000000000000{idx}2",
                        "leg_a_fee_rate": 0.02,
                        "leg_b_fee_rate": 0.02,
                        "leg_a_fee_exponent": 1.0,
                        "leg_b_fee_exponent": 1.0,
                    }
                    s1 = harv._d1_step1_gate_and_preempt(cand, concurrent_ok=False)
                    self.assertTrue(s1.get("_s1_ok"), f"Step1 failed for {pair_h}: {s1}")
                    try:
                        s2 = harv._d1_step2_budget_and_bal_prep(s1, 263.94, 263.94, async_reserved_usd=0.0)
                        self.assertTrue(s2.get("_s2_ok"), f"Step2 failed for {pair_h}: {s2}")
                        budgets[pair_h] = float(s2["target_budget"])

                        s3 = harv._d1_step3_walk_and_call(s2, bk_quiet, bk_quiet, bk_opp, bk_opp, 0.0, 0.0, 0.1, time.perf_counter_ns())
                        walk_results[pair_h] = s3
                    finally:
                        harv._d1_release_inflight_slot(s1["slot_info"])

            # 15m pairs MUST match 1h_1h SCALE sizing and pass 0.989 quiet walk cap!
            self.assertAlmostEqual(budgets["15m_15m"], budgets["1h_1h"], places=2)
            self.assertAlmostEqual(budgets["1h_vs_15m"], budgets["1h_1h"], places=2)
            self.assertAlmostEqual(budgets["4h_vs_15m"], budgets["1h_1h"], places=2)
            self.assertGreater(budgets["15m_15m"], 25.0)
            self.assertTrue(walk_results["15m_15m"].get("_s3_ok"), walk_results["15m_15m"])
            self.assertTrue(walk_results["1h_vs_15m"].get("_s3_ok"), walk_results["1h_vs_15m"])
            self.assertTrue(walk_results["4h_vs_15m"].get("_s3_ok"), walk_results["4h_vs_15m"])

            # True 5m pair MUST still be capped by PCL-037 (<= 5% NAV & 0.985 walk cap)!
            self.assertLessEqual(budgets["15m_vs_5m"], 13.20 + 1e-6)
            self.assertFalse(walk_results["15m_vs_5m"].get("_s3_ok"))
            self.assertIn("WORST_LIMIT_COST_ABOVE_CAP", str(walk_results["15m_vs_5m"].get("reason")))

    def test_gap2_snapshot_cache_probe_once_restores_sys_path_and_tests_bootstrap(self) -> None:
        from scripts.dominus_command_center import SnapshotCache

        with tempfile.TemporaryDirectory() as td:
            tmp_root = _Path(td)
            before_path = list(_sys.path)
            cache = SnapshotCache("kraken-finland", local_root=str(tmp_root), start_bg=False)
            _ = cache._probe_once()
            self.assertEqual(_sys.path, before_path)
            self.assertNotIn(str(tmp_root), _sys.path)

        # Verify representative previously-failing direct-execution suites run cleanly with PYTHONPATH=""
        env_clean = os.environ.copy()
        env_clean["PYTHONPATH"] = ""
        env_clean["PYTHONDONTWRITEBYTECODE"] = "1"
        r_qa = subprocess.run(
            [_sys.executable, str(REPO_ROOT / "tests" / "test_polymarket_live_qa.py")],
            cwd=str(REPO_ROOT),
            env=env_clean,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(r_qa.returncode, 0, r_qa.stderr or r_qa.stdout)

        # Verify every root tests/test_*.py has REPO_ROOT bootstrap + import tests before external imports
        stdlib = _sys.stdlib_module_names | {"__future__"}
        for p in sorted((REPO_ROOT / "tests").glob("test_*.py")):
            raw = p.read_text(encoding="utf-8", errors="replace")
            self.assertEqual(raw.count("\r\n"), 0, f"CRLF in {p.name}")
            tree = ast.parse(raw, filename=str(p))
            lines = raw.splitlines()
            first_ext_line = None
            for node in tree.body:
                if isinstance(node, ast.Import) and any(a.name.split(".")[0] not in stdlib for a in node.names):
                    first_ext_line = node.lineno
                    break
                if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] not in stdlib:
                    first_ext_line = node.lineno
                    break
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    first_ext_line = node.lineno
                    break
            prefix = "\n".join(lines[: (first_ext_line - 1) if first_ext_line else len(lines)])
            first_is_tests = bool(first_ext_line and lines[first_ext_line - 1].strip().startswith(("import tests", "from tests")))
            has_repo = (("parents[1]" in prefix or "parent.parent" in prefix) and "sys.path" in prefix) or ("_REPO_ROOT_ISO" in prefix)
            has_tests = ("import tests" in prefix or "from tests" in prefix or first_is_tests)
            self.assertTrue(has_repo and has_tests, f"Missing direct-execution bootstrap in {p.name}")

    def test_gap3_sleeve_registry_and_control_plane_r0_and_mode4b_classification(self) -> None:
        from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
        from src.polymarket_research.sleeve_registry import (
            LEGACY_BOUNDED_CANARY_SLEEVES,
            PURE_R0_CORE_SLEEVES,
            classify_sleeve_regime,
            is_managed_bounded_risk_sleeve,
            is_pure_r0_sleeve,
        )

        new_r0 = (
            "M3_LADDER_MONO_BOX",
            "V7_MBKT_INTERVAL_PARTITION",
            "V7_FRECHET_POLYTOPE_ARB",
            "V7_POLYTOPE_LP_ARB",
            "GAS_CROSS_HORIZON_AND_LADDER_R0",
            "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0",
        )
        for sl in new_r0:
            self.assertIn(sl, PURE_R0_CORE_SLEEVES)
            self.assertEqual(classify_sleeve_regime(sl), "R0_PURE")
            self.assertTrue(is_pure_r0_sleeve(sl))
            self.assertFalse(is_managed_bounded_risk_sleeve(sl))

        self.assertIn("MODE_4B_MAKER_FOK_CANARY", LEGACY_BOUNDED_CANARY_SLEEVES)
        self.assertTrue(is_managed_bounded_risk_sleeve("MODE_4B_MAKER_FOK_CANARY"))
        self.assertFalse(is_pure_r0_sleeve("MODE_4B_MAKER_FOK_CANARY"))

        fake_h = types.SimpleNamespace(
            active_positions={"P_M3": {"market_id": "M_M3", "sleeve": "M3_LADDER_MONO_BOX"}},
            pending_entry_intents={
                "I_M3": {"market_id": "M_M3", "sleeve": "M3_LADDER_MONO_BOX", "reserved_usd": 25.0}
            },
            _domain_b_state=None,
            _prepost_sll_reserved_usd=0.0,
            _d1_async_reserved_usd=0.0,
        )
        coord = UnifiedExecutionCoordinator(fake_h)
        res_by_eng = coord.total_reserved_buy_cash_usd()
        self.assertEqual(res_by_eng["R0_PURE"], 25.0)
        self.assertEqual(res_by_eng["OTHER"], 0.0)
        self.assertFalse(coord.is_market_locked_by_other_engine("M_M3", "R0_PURE"))
        self.assertTrue(coord.is_market_locked_by_other_engine("M_M3", "R1_GUARDED"))

    def test_gap4_audit_losing_trades_3verdict_wall_and_disabled_sleeve_checks(self) -> None:
        import audit_losing_trades as alt

        r_r0_leg = alt.classify_losing_trade_forensics(
            {
                "trade_id": "D1_LEGGED_LIVE_1",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "close_reason": "D1_LEGGED_OUT_UNWOUND",
                "exit_ts": 1796000000.0,
                "net_pnl_usd": -1.25,
            }
        )
        self.assertEqual(r_r0_leg["suggested_classification"], "PLUMBING_0_PARAM")

        # Legacy un-timestamped / pre-RISKLESS_PAA test contract preserved
        r_legacy = alt.classify_losing_trade_forensics({"close_reason": "D1_INLINE_LEGGED_OUT_UNWIND"})
        self.assertEqual(r_legacy["suggested_classification"], "SEQUENCE_TELEMETRY_REQUIRED")

        # Disabled sleeves flagged even when paused_riskless_sleeves is empty
        cfg_disabled = {
            "riskless_boxes": {
                "paused_riskless_sleeves": [],
                "enable_v8_lp_2a_cover_floor_complete_set": False,
                "enable_s2_twap_lock_live": False,
                "enable_domain_b_rebate_maker_live": False,
                "enable_mode_4b_maker_fok_canary": False,
            }
        }
        state_bad = {
            "active_positions": {
                "P_LP2A": {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "status": "POSITION_CONFIRMED"},
                "P_S2": {"sleeve": "S2_EXACT_TWAP_LOCK", "status": "POSITION_CONFIRMED"},
                "P_DOMB": {"sleeve": "DOMAIN_B_REBATE_MAKER", "status": "POSITION_CONFIRMED"},
                "P_M4B": {"sleeve": "MODE_4B_MAKER_FOK_CANARY", "status": "POSITION_CONFIRMED"},
            }
        }
        anoms = alt.inspect_live_riskless_invariants(state_bad, strategy_cfg=cfg_disabled)
        q_anoms = [a for a in anoms if a.get("code") == "QUARANTINED_LIVE_SLEEVE_ACTIVE"]
        self.assertEqual(len(q_anoms), 4, q_anoms)

    def test_gap5_default_holistic_config_preserves_safe_production_defaults(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            HotReloadConfigManager,
        )

        rb = DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]
        self.assertTrue(rb["enable_r1_daily_loss_breaker"])
        self.assertTrue(rb["isolate_faml_and_r1_daily_loss_breakers"])
        self.assertTrue(rb["s2_disable_tier3_live_taker"])
        self.assertFalse(rb["enable_reward_locked_carry_live_bridge"])
        self.assertAlmostEqual(float(rb["r1_max_nav_pct"]), 0.03, places=6)
        self.assertAlmostEqual(float(rb["s2_max_candle_nav_pct"]), 0.03, places=6)
        self.assertAlmostEqual(float(rb["sp2_canary_clip_cap_usd"]), 7.5, places=6)
        self.assertAlmostEqual(float(rb["b2_canary_clip_cap_usd"]), 7.5, places=6)
        self.assertTrue(rb["v8_lp_2a_enable_domain_a_jump_filter"])
        self.assertTrue(rb["enable_v8_lp_2b_post_clinch_tail_lock"])
        self.assertFalse(rb["enable_nr3_synthetic_overround"])
        self.assertFalse(rb["enable_cross_condition_complement_merge"])
        paused = set(rb["paused_riskless_sleeves"])
        for req_paused in (
            "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "S2_EXACT_TWAP_LOCK",
            "S2_RTDS_EXACT_TWAP_INTEGRATOR",
            "B4_TOUCHED_BARRIER_WICK_LOCK",
            "SOC2_EXACT_SCORE_2D_LATTICE",
        ):
            self.assertIn(req_paused, paused)

        # Fallback when config file is partial / missing preserves all safe defaults
        with tempfile.TemporaryDirectory() as td:
            p_cfg = _Path(td) / "partial.json"
            p_cfg.write_text(json.dumps({"schema_version": "5.5.0"}), encoding="utf-8")
            mgr = HotReloadConfigManager(config_path=p_cfg, poll_interval_sec=0.0)
            snap_rb = mgr.snapshot["riskless_boxes"]
            self.assertTrue(snap_rb["enable_r1_daily_loss_breaker"])
            self.assertIn("LP_2A_COVER_FLOOR_COMPLETE_SET", snap_rb["paused_riskless_sleeves"])

    def test_gap6_trade_forensics_skill_has_no_990kb_cap_and_zero_crlf(self) -> None:
        skill_p = REPO_ROOT / ".agents" / "skills" / "trade-forensics" / "SKILL.md"
        raw = skill_p.read_bytes()
        self.assertEqual(raw.count(b"\r\n"), 0)
        txt = raw.decode("utf-8")
        self.assertNotIn("<990 KB", txt)
        self.assertNotIn("<1 MB", txt)

    def test_gap7_maker_markout_sampler_deduplicates_duplicate_horizons(self) -> None:
        from src.polymarket_research.economic_attribution_ledger import MakerMarkoutSampler

        sampler = MakerMarkoutSampler()
        with tempfile.TemporaryDirectory() as td:
            dest = _Path(td) / "markouts.jsonl"
            ok = sampler.schedule_maker_fill(
                order_id="0xMKR_DUP_1",
                token_id="TOK_DUP_1",
                sleeve="BOND1_UMA_RESOLUTION_CARRY",
                side="BUY",
                fill_px=0.99,
                shares=10.0,
                book_lookup_fn=lambda _tok: {"bids": [{"price": "0.989", "size": "50"}], "asks": [{"price": "0.991", "size": "50"}]},
                trade_id="T_DUP_1",
                mid_at_fill=0.99,
                horizons_sec=(0.01, 0.01, 0.03),
                dest_path=dest,
            )
            self.assertTrue(ok)
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                if dest.exists() and dest.read_text(encoding="utf-8").strip():
                    break
                time.sleep(0.02)
            self.assertTrue(dest.exists(), "MakerMarkoutSampler failed to emit record on duplicate horizons")
            lines = [ln for ln in dest.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines), 1)
            with sampler._lock:
                self.assertEqual(len(sampler._heap), 0)

    def test_iter2_gap1_executor_firewall_and_forensics_block_retired_and_disabled_sleeves(self) -> None:
        from unittest.mock import patch
        import audit_losing_trades as alt
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.riskless_protocol_v2_expansion import check_executor_strict_r0_sleeve_impl

        ex_live = types.SimpleNamespace(dry_run=False)
        # 1. Under production defaults, retired directional & disabled sleeves MUST be blocked
        for blocked_slv in (
            "SLEEVE_1_CORE_302",
            "SLEEVE_1_SUBHOURLY_15M",
            "SOC2_EXACT_SCORE_2D_LATTICE",
            "SOC2_CUSTOM_PROBE",
            "DIRECTIONAL_1H_TAKER",
            "DIRECTIONAL_15M_MAKER",
            "DOMAIN_B_REBATE_MAKER",
            "MODE_4B_MAKER_FOK_CANARY",
            "MODE_4B_MAKER_FOK",
            "MODE_4B_COMPLETE_SET_MAKER_FOK",
            "WS_FLASH_SPLIT_OVERROUND",
            "V8_FLASH_SPLIT_OVERROUND",
            "LP_2A_COVER_FLOOR_COMPLETE_SET",
        ):
            veto = check_executor_strict_r0_sleeve_impl(ex_live, blocked_slv)
            self.assertIsNotNone(veto, f"Expected live firewall veto for {blocked_slv}")

        # 2. Retired directional sleeves MUST stay blocked even if strict_pure_riskless_mode=False
        with patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
            {"strict_pure_riskless_mode": False, "paused_riskless_sleeves": []},
        ):
            for ret_slv in (
                "SLEEVE_1_CORE_302",
                "SLEEVE_1_SUBHOURLY_15M",
                "SOC2_EXACT_SCORE_2D_LATTICE",
                "DIRECTIONAL_1H_TAKER",
            ):
                self.assertIsNotNone(
                    check_executor_strict_r0_sleeve_impl(ex_live, ret_slv),
                    f"Expected unconditional veto for {ret_slv}",
                )

        # 3. Flag-gated sleeves blocked when paused_riskless_sleeves is empty & flag is False; admitted only when flag=True & unpaused
        with patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
            {
                "strict_pure_riskless_mode": True,
                "paused_riskless_sleeves": [],
                "enable_v8_lp_2a_cover_floor_complete_set": False,
                "enable_domain_b_rebate_maker_live": False,
                "enable_mode_4b_maker_fok_canary": False,
                "enable_v8_ws_flash_split_overround": False,
            },
        ):
            for gated_slv in (
                "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "DOMAIN_B_REBATE_MAKER",
                "MODE_4B_MAKER_FOK_CANARY",
                "MODE_4B_MAKER_FOK",
                "MODE_4B_COMPLETE_SET_MAKER_FOK",
                "WS_FLASH_SPLIT_OVERROUND",
                "V8_FLASH_SPLIT_OVERROUND",
            ):
                self.assertIsNotNone(check_executor_strict_r0_sleeve_impl(ex_live, gated_slv), gated_slv)
            self.assertIsNone(check_executor_strict_r0_sleeve_impl(ex_live, "BOND1_UMA_RESOLUTION_CARRY"))
            self.assertIsNone(check_executor_strict_r0_sleeve_impl(ex_live, "API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK"))

        with patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
            {
                "strict_pure_riskless_mode": True,
                "paused_riskless_sleeves": ["DOMAIN_B_REBATE_MAKER"],
                "enable_v8_lp_2a_cover_floor_complete_set": True,
                "enable_domain_b_rebate_maker_live": True,
                "enable_mode_4b_maker_fok_canary": True,
                "enable_v8_ws_flash_split_overround": True,
            },
        ):
            self.assertIsNone(check_executor_strict_r0_sleeve_impl(ex_live, "LP_2A_COVER_FLOOR_COMPLETE_SET"))
            self.assertIsNone(check_executor_strict_r0_sleeve_impl(ex_live, "MODE_4B_MAKER_FOK_CANARY"))
            self.assertIsNone(check_executor_strict_r0_sleeve_impl(ex_live, "V8_FLASH_SPLIT_OVERROUND"))
            self.assertIsNotNone(check_executor_strict_r0_sleeve_impl(ex_live, "DOMAIN_B_REBATE_MAKER"))

        # 4. Forensics parity: disabled & post-RISKLESS_PAA retired sleeves -> PLUMBING_0_PARAM
        post_lock_ts = alt.RISKLESS_PAA_LOCK_TS + 10_000.0
        for slv_bad in (
            "DOMAIN_B_REBATE_MAKER",
            "MODE_4B_MAKER_FOK_CANARY",
            "MODE_4B_MAKER_FOK",
            "MODE_4B_COMPLETE_SET_MAKER_FOK",
            "WS_FLASH_SPLIT_OVERROUND",
            "V8_FLASH_SPLIT_OVERROUND",
            "SLEEVE_1_CORE_302",
            "SLEEVE_1_SUBHOURLY_15M",
            "SOC2_EXACT_SCORE_2D_LATTICE",
            "DIRECTIONAL_1H_TAKER",
            "GAS1_AAA_GASOLINE_LOCK",
            "W1_SOLAR_PEAK_LOCK",
        ):
            res_f = alt.classify_losing_trade_forensics(
                {"trade_id": f"LIVE_{slv_bad}", "sleeve": slv_bad, "exit_ts": post_lock_ts, "net_pnl_usd": -1.00}
            )
            self.assertEqual(res_f["suggested_classification"], "PLUMBING_0_PARAM", f"{slv_bad}: {res_f}")

        # Legacy un-timestamped pre-lock SOC2 corridor record remains EXPECTED_VARIANCE_NO_CHANGE
        res_leg_soc2 = alt.classify_losing_trade_forensics(
            {"trade_id": "SPORTS_CORRIDOR_LIVE_1", "sleeve": "SOC2_EXACT_SCORE_2D_LATTICE", "close_reason": "MARKET_RESOLVED"}
        )
        self.assertEqual(res_leg_soc2["suggested_classification"], "EXPECTED_VARIANCE_NO_CHANGE")

    def test_iter2_gap2_22_r0_sleeves_registered_and_maker_anchor_intent_carries_sleeve(self) -> None:
        import asyncio
        from unittest.mock import patch
        import src.polymarket_research.polymarket_live_harvester as hv_mod
        from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
        from src.polymarket_research.sleeve_registry import (
            DOMAIN_B_REBATE_MAKER_SLEEVES,
            FAML_LIQUIDITY_REWARDS_SLEEVES,
            GUARDED_R1_CANARY_SLEEVES,
            LEGACY_BOUNDED_CANARY_SLEEVES,
            PURE_R0_CORE_SLEEVES,
            RETIRED_DIRECTIONAL_SLEEVES,
            classify_sleeve_regime,
            is_managed_bounded_risk_sleeve,
            is_pure_r0_sleeve,
        )

        added_22 = (
            "API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK",
            "W_PRUNE1_DEAD_NO_BOND",
            "C1_SPLIT_AND_SELL_OVERROUND",
            "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
            "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR",
            "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG",
            "CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION",
            "TAIL_BOUNDARY_001_ARB",
            "YIELD_STACKED_CARRY_BOX",
            "FT_DUP1_EXACT_CROSS_EVENT_BOX",
            "FT_STRIKE1_VERIFIED_DOMINANCE_BOX",
            "V7_CALENDAR_MONOTONE_BOX",
            "XTRACK1_6HANDLE_DEAD_NO",
            "XTRACK1_HORSE_RACING_CLINCH",
            "B1_INTRADAY_ONETOUCH_NOON_BOX",
            "EQ1_PYTH_EQUITY_DOMINANCE_BOX",
            "MENTION1_CUMULATIVE_LADDER_BOX",
            "NFL_PRP1_MILESTONE_AND_MAX_LOCKS",
            "NR_CONV_NO_BASKET_ARB",
            "ZF_INTRADAY_MAKER_BOX",
            "CAL1_RB_N5_CUMULATIVE_BOX",
            "PRE_SPLIT_OVERROUND_MACHINE_GUN",
        )
        all_6_sets = (
            PURE_R0_CORE_SLEEVES,
            GUARDED_R1_CANARY_SLEEVES,
            FAML_LIQUIDITY_REWARDS_SLEEVES,
            DOMAIN_B_REBATE_MAKER_SLEEVES,
            LEGACY_BOUNDED_CANARY_SLEEVES,
            RETIRED_DIRECTIONAL_SLEEVES,
        )
        for i in range(len(all_6_sets)):
            for j in range(i + 1, len(all_6_sets)):
                self.assertEqual(all_6_sets[i] & all_6_sets[j], set())

        for sl in added_22:
            self.assertIn(sl, PURE_R0_CORE_SLEEVES)
            self.assertEqual(classify_sleeve_regime(sl), "R0_PURE")
            self.assertTrue(is_pure_r0_sleeve(sl))
            self.assertFalse(is_managed_bounded_risk_sleeve(sl))

        # Verify UnifiedExecutionCoordinator routes API1 and all 22 sleeves under R0_PURE (no OTHER leak / self-lock)
        fake_h = types.SimpleNamespace(
            active_positions={},
            pending_entry_intents={
                "I_API1": {"market_id": "M_API1", "sleeve": "API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK", "reserved_usd": 25.0}
            },
            _domain_b_state=None,
            _prepost_sll_reserved_usd=0.0,
            _d1_async_reserved_usd=0.0,
        )
        coord = UnifiedExecutionCoordinator(fake_h)
        res_api1 = coord.total_reserved_buy_cash_usd()
        self.assertEqual(res_api1["R0_PURE"], 25.0)
        self.assertEqual(res_api1["OTHER"], 0.0)
        self.assertFalse(coord.is_market_locked_by_other_engine("M_API1", "R0_PURE"))

        # Verify _hv_maybe_execute_graduated_maker_anchor_box populates sleeve/sleeve_source/box_type on pending_entry_intents
        with tempfile.TemporaryDirectory() as td:
            td_p = _Path(td)
            (td_p / "alpha124_shadow_state.json").write_text(
                json.dumps({
                    "by_sleeve": {
                        "ZEROFEE1_C1_COMPLETE_SET": {
                            "closed": 12, "losses": 0, "win_rate_pct": 100.0,
                            "realized_pnl_t1000_usd": 15.0, "legging_adjusted_pnl_t1000_usd": 15.0,
                        }
                    }
                }),
                encoding="utf-8",
            )
            harv = PolymarketLiveHarvester(dry_run=True)
            harv.state_file = td_p / "harv_state.json"
            captured_intents: list[dict] = []

            def _capture_post(**kwargs):
                for v in harv.pending_entry_intents.values():
                    captured_intents.append(dict(v))
                return {"success": False, "error": "CAPTURED_TEST"}

            harv.executor.post_maker_entry_order = _capture_post  # type: ignore[method-assign]
            now_ts = time.time()
            cand_c1 = {
                "box_id": "C1_MKRFB_TEST",
                "dedupe_key": "DK_C1_MKR_TEST",
                "box_type": "ZERO_FEE_MAKER_ANCHOR",
                "sleeve_source": "ZEROFEE1_C1_COMPLETE_SET",
                "c1_passive_maker_first": True,
                "anchor_is_a": True,
                "anchor_bid_px": 0.48,
                "hedge_limit_px": 0.50,
                "leg_a_market_id": "M_C1_SAME",
                "leg_b_market_id": "M_C1_SAME",
                "leg_a_token_id": "1111111111111111111111",
                "leg_b_token_id": "2222222222222222222222",
                "leg_a_fee_rate": 0.0,
                "leg_b_fee_rate": 0.0,
                "ts_unix": now_ts,
                "expiry_ts": now_ts + 3600.0,
            }
            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _GGM_T5
            with (
                patch.object(hv_mod, "DATA_DIR", td_p),
                patch.dict(
                    _GGM_T5.snapshot["riskless_boxes"],
                    {"single_leg_post_clinch_only_mode": False, "enable_c1_passive_maker_first": True},
                ),
            ):
                asyncio.run(harv.maybe_execute_graduated_maker_anchor_box(cand_c1))

            self.assertEqual(len(captured_intents), 1)
            snap_intent = captured_intents[0]
            self.assertEqual(snap_intent.get("sleeve"), "ZEROFEE1_C1_COMPLETE_SET")
            self.assertEqual(snap_intent.get("sleeve_source"), "ZEROFEE1_C1_COMPLETE_SET")
            self.assertEqual(snap_intent.get("box_type"), "ZERO_FEE_MAKER_ANCHOR")
            harv.pending_entry_intents = {snap_intent["trade_id"]: snap_intent}
            coord_c1 = UnifiedExecutionCoordinator(harv)
            res_c1 = coord_c1.total_reserved_buy_cash_usd()
            self.assertGreater(res_c1["R0_PURE"], 0.0)
            self.assertEqual(res_c1["OTHER"], 0.0)
            self.assertFalse(coord_c1.is_market_locked_by_other_engine("M_C1_SAME", "R0_PURE"))

    def test_iter2_gap3_dominance_tte_horizon_token_bounded_24h_vs_1h(self) -> None:
        from unittest.mock import patch
        import src.polymarket_research.polymarket_live_harvester as hv_mod
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        with tempfile.TemporaryDirectory() as td:
            td_p = _Path(td)
            (td_p / "alpha124_shadow_state.json").write_text(
                json.dumps({
                    "by_sleeve": {
                        "D1_SAME_ORACLE_DOMINANCE_BOX": {
                            "closed": 30, "losses": 0, "win_rate_pct": 100.0,
                            "realized_pnl_t1000_usd": 122.0, "legging_adjusted_pnl_t1000_usd": 121.0,
                        }
                    }
                }),
                encoding="utf-8",
            )
            harv = PolymarketLiveHarvester(dry_run=True)
            harv.dry_run = False
            harv._startup_reconciled = True
            harv.state_file = td_p / "harv_state.json"
            harv.holistic_v5_live_mode = True
            harv._last_known_collateral = 263.94
            harv.max_exposure = 240.0
            harv._is_v5_unleashed_active = lambda: True  # type: ignore[method-assign]
            harv.executor.auth_mode = "LIVE"
            harv.executor.client = types.SimpleNamespace()
            harv.executor.get_market_book = lambda _tok: {"bids": [], "asks": []}  # type: ignore[method-assign]

            now_ts = time.time()

            def _mk_dom(pair_h: str, h_a: str, h_b: str, tte_s: float, idx: int) -> dict:
                return {
                    "box_id": f"BOX_{pair_h}_{idx}",
                    "dedupe_key": f"DK_{pair_h}_{idx}",
                    "box_type": "DOMINANCE",
                    "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "asset": "BTC",
                    "corridor_bps": 10.0,
                    "leg_a_side": "UP",
                    "leg_b_side": "DOWN",
                    "leg_a_strike": 70000.0,
                    "leg_b_strike": 70070.0,
                    "leg_a_limit_price": 0.48,
                    "leg_b_limit_price": 0.48,
                    "leg_a_horizon": h_a,
                    "leg_b_horizon": h_b,
                    "pair_horizons": pair_h,
                    "ts_unix": now_ts,
                    "expiry_ts": now_ts + tte_s,
                    "shares": 20,
                    "box_cost_net": 0.96,
                    "leg_a_market_id": f"MA_{idx}",
                    "leg_b_market_id": f"MB_{idx}",
                    "leg_a_token_id": f"100000000000000000000{idx}1",
                    "leg_b_token_id": f"200000000000000000000{idx}2",
                }

            with patch.object(hv_mod, "DATA_DIR", td_p):
                # 24h_vs_1h MUST NOT match "4h" -> max_tte_box=3660s -> TTE=7200s MUST reject
                r_24_1h = harv._d1_step1_gate_and_preempt(_mk_dom("24h_vs_1h", "24h", "1h", 7200.0, 1), concurrent_ok=False)
                self.assertFalse(r_24_1h.get("_s1_ok"), r_24_1h)
                self.assertEqual(r_24_1h.get("reason"), "STALE_OR_OUTSIDE_TTE_WINDOW")

                # 24h_vs_15m MUST NOT match "4h" or "1h" -> max_tte_box=960s -> TTE=1800s MUST reject
                r_24_15m = harv._d1_step1_gate_and_preempt(_mk_dom("24h_vs_15m", "24h", "15m", 1800.0, 2), concurrent_ok=False)
                self.assertFalse(r_24_15m.get("_s1_ok"), r_24_15m)
                self.assertEqual(r_24_15m.get("reason"), "STALE_OR_OUTSIDE_TTE_WINDOW")

                # True 4h_vs_1h HAS "4h" -> max_tte_box=14400s -> TTE=7200s MUST pass
                r_4h_1h = harv._d1_step1_gate_and_preempt(_mk_dom("4h_vs_1h", "4h", "1h", 7200.0, 3), concurrent_ok=False)
                self.assertTrue(r_4h_1h.get("_s1_ok"), r_4h_1h)
                harv._d1_release_inflight_slot(r_4h_1h["slot_info"])

    def test_iter2_reviewer_major1_recursive_bound_globals_and_finish_sll_mapping(self) -> None:
        import builtins
        import dis
        from unittest.mock import patch
        import src.polymarket_research.alpha_124_shadow_daemon as a124_mod
        import src.polymarket_research.polymarket_live_harvester as hv_mod
        import src.polymarket_research.riskless_protocol_v2_expansion as rp_mod
        import src.polymarket_research.v8_profit_maximization_engines as v8_mod

        def _walk_code(code_obj: types.CodeType, prefix: str = ""):
            cur = prefix or code_obj.co_name
            yield cur, code_obj
            for const in code_obj.co_consts:
                if isinstance(const, types.CodeType):
                    yield from _walk_code(const, f"{cur}->{const.co_name}")

        def _find_missing_globals(fn: object, mod_globals: dict) -> dict:
            missing: dict[str, list[tuple[str, str, int | None]]] = {}
            code_obj = getattr(fn, "__code__", None)
            if code_obj is None:
                return missing
            for cname, co in _walk_code(code_obj):
                for ins in dis.get_instructions(co):
                    if ins.opname in ("LOAD_GLOBAL", "STORE_GLOBAL", "DELETE_GLOBAL"):
                        arg = str(ins.argval)
                        if arg not in mod_globals and not hasattr(builtins, arg):
                            missing.setdefault(cname, []).append((ins.opname, arg, ins.starts_line))
            return missing

        # 1. All _hv_* functions in riskless_protocol_v2_expansion + bound methods on PolymarketLiveHarvester
        hv_bound_methods = (
            "_attempt_live_phase3a_maker_rescue",
            "_attempt_maker_exit_post_impl",
            "_d1_step2_budget_and_bal_prep",
            "_finish_single_leg_lock",
            "_finish_negrisk_convert_arb",
            "_record_inline_d1_legged_out_close",
            "maybe_execute_graduated_maker_anchor_box",
            "_evaluate_shock_and_execute_impl",
            "_maybe_recycle_disputed_htm_lock",
        )
        hv_missing: dict[str, dict] = {}
        for pub_name in hv_bound_methods:
            m = _find_missing_globals(getattr(hv_mod.PolymarketLiveHarvester, pub_name), hv_mod.__dict__)
            if m:
                hv_missing[pub_name] = m
        for rp_name in dir(rp_mod):
            if rp_name.startswith("_hv_"):
                m = _find_missing_globals(getattr(rp_mod, rp_name), hv_mod.__dict__)
                if m:
                    hv_missing[rp_name] = m
        for attr_name, val in hv_mod.PolymarketLiveHarvester.__dict__.items():
            fn = val.__func__ if isinstance(val, (staticmethod, classmethod)) else val
            if isinstance(fn, types.FunctionType):
                m = _find_missing_globals(fn, hv_mod.__dict__)
                if m:
                    hv_missing[f"PolymarketLiveHarvester.{attr_name}"] = m
        self.assertEqual(hv_missing, {}, f"Missing globals in _hv_*/PolymarketLiveHarvester bytecode: {hv_missing}")

        # 2. All _a124_* functions + bound methods on Alpha124ShadowDaemon
        a124_bound_methods = (
            "scan_daily_updown_locks",
            "_scan_frontier_v2_sleeves",
            "_scan_frontier_v3_sleeves",
        )
        a124_missing: dict[str, dict] = {}
        for pub_name in a124_bound_methods:
            m = _find_missing_globals(getattr(a124_mod.Alpha124ShadowDaemon, pub_name), a124_mod.__dict__)
            if m:
                a124_missing[pub_name] = m
        for mod_src in (rp_mod, v8_mod):
            for fn_name in dir(mod_src):
                if fn_name.startswith("_a124_"):
                    m = _find_missing_globals(getattr(mod_src, fn_name), a124_mod.__dict__)
                    if m:
                        a124_missing[fn_name] = m
        for attr_name, val in a124_mod.Alpha124ShadowDaemon.__dict__.items():
            fn = val.__func__ if isinstance(val, (staticmethod, classmethod)) else val
            if isinstance(fn, types.FunctionType):
                m = _find_missing_globals(fn, a124_mod.__dict__)
                if m:
                    a124_missing[f"Alpha124ShadowDaemon.{attr_name}"] = m
        self.assertEqual(a124_missing, {}, f"Missing globals in _a124_*/Alpha124ShadowDaemon bytecode: {a124_missing}")

        # 3. Runtime regression: _finish_single_leg_lock with _is_inv_comp_1l=True (rule_verified=True) + non-empty pending_entry_intents
        with tempfile.TemporaryDirectory() as td:
            td_p = _Path(td)
            harv = hv_mod.PolymarketLiveHarvester(dry_run=True)
            harv.state_file = td_p / "harv_state.json"
            harv._last_known_collateral = 263.94
            harv.max_exposure = 240.0
            harv.executor.get_collateral_balance = lambda *a, **k: 263.94  # type: ignore[method-assign]
            harv.executor.get_market_book = lambda _tok: {  # type: ignore[method-assign]
                "bids": [{"price": "0.49", "size": "50.0"}],
                "asks": [{"price": "0.50", "size": "50.0"}],
            }
            now_ts = time.time()
            tok_a = "1111111111111111111111"
            tok_partner = "2222222222222222222222"
            harv.active_positions = {
                "POS_PARTNER": {
                    "trade_id": "POS_PARTNER",
                    "market_id": "M_C1_INV",
                    "token_id": tok_partner,
                    "sleeve": "C1_BINARY_COMPLETE_SET",
                    "status": "POSITION_CONFIRMED",
                    "shares": 25.0,
                    "remaining_shares": 25.0,
                    "entry_price": 0.48,
                    "notional_usd": 12.0,
                    "remaining_cost_basis": 12.0,
                }
            }
            harv.pending_entry_intents = {
                "INTENT_OTHER": {
                    "trade_id": "INTENT_OTHER",
                    "market_id": "M_OTHER",
                    "token_id": "9999999999999999999999",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "reserved_usd": 10.0,
                }
            }
            cand = {
                "box_id": "C1_INV_COMP_1L",
                "dedupe_key": "DK_C1_INV_COMP",
                "box_type": "SINGLE_LEG_LOCK",
                "sleeve_source": "C1_BINARY_COMPLETE_SET",
                "rule_verified": True,
                "leg_a_market_id": "M_C1_INV",
                "leg_a_token_id": tok_a,
                "leg_a_opp_token_id": tok_partner,
                "partner_held_token_id": tok_partner,
                "leg_a_fee_rate": 0.0,
                "leg_a_fee_exponent": 1.0,
                "max_box_cost_net": 0.992,
                "box_cost_net": 0.980,
                "max_opp_bid": 0.55,
                "ts_unix": now_ts,
                "expiry_ts": now_ts + 3600.0,
            }
            with patch.object(hv_mod, "DATA_DIR", td_p):
                res_unrelated = harv._finish_single_leg_lock(
                    cand,
                    "C1_BINARY_COMPLETE_SET",
                    tok_a,
                    "M_C1_INV",
                    "DK_C1_INV_COMP",
                    {},
                    now_ts,
                    {},
                )
            self.assertTrue(res_unrelated.get("executed"), res_unrelated)

            # Duplicate token_id in pending_entry_intents MUST trigger Mapping check -> MARKET_ALREADY_OCCUPIED (no NameError)
            harv.active_positions = {
                "POS_PARTNER": {
                    "trade_id": "POS_PARTNER",
                    "market_id": "M_C1_INV",
                    "token_id": tok_partner,
                    "sleeve": "C1_BINARY_COMPLETE_SET",
                    "status": "POSITION_CONFIRMED",
                    "shares": 25.0,
                    "remaining_shares": 25.0,
                    "entry_price": 0.48,
                    "notional_usd": 12.0,
                    "remaining_cost_basis": 12.0,
                }
            }
            if hasattr(harv, "_prepost_partner_pledged_shares"):
                harv._prepost_partner_pledged_shares = {}
            harv.pending_entry_intents["INTENT_DUP"] = {
                "trade_id": "INTENT_DUP",
                "market_id": "M_C1_INV",
                "token_id": tok_a,
                "sleeve": "C1_BINARY_COMPLETE_SET",
                "reserved_usd": 10.0,
            }
            with patch.object(hv_mod, "DATA_DIR", td_p):
                res_dup = harv._finish_single_leg_lock(
                    cand,
                    "C1_BINARY_COMPLETE_SET",
                    tok_a,
                    "M_C1_INV",
                    "DK_C1_INV_COMP_2",
                    {},
                    now_ts,
                    {},
                )
            self.assertEqual(res_dup.get("executed"), False)
            self.assertEqual(res_dup.get("reason"), "MARKET_ALREADY_OCCUPIED", res_dup)

    def test_iter3_gap1_executor_firewall_batch_sleeve_async_fallback_and_forensics_parity(self) -> None:
        import asyncio
        from unittest.mock import patch
        import audit_losing_trades as alt
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.riskless_protocol_v2_expansion import check_executor_strict_r0_sleeve_impl

        ex_live = types.SimpleNamespace(dry_run=False)
        quarantined_live = (
            "SP1_NBA_SPREAD_POLISH_MIDDLE",
            "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE",
            "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",
            "W1_SOLAR_PEAK_LOCK",
            "GAS1_AAA_GASOLINE_LOCK",
            "WS_FLASH_SPLIT_OVERROUND",
        )
        # 1. Quarantined/middle sleeves blocked even if paused_riskless_sleeves is empty or strict mode toggled
        for mode_flag in (True, False):
            with patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {"strict_pure_riskless_mode": mode_flag, "paused_riskless_sleeves": []},
            ):
                for sl_bad in quarantined_live:
                    veto = check_executor_strict_r0_sleeve_impl(ex_live, sl_bad)
                    self.assertIsNotNone(veto, f"Expected firewall veto for {sl_bad} (strict={mode_flag})")

        # Valid R0 sports/carry sleeves remain admitted
        for sl_ok in (
            "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
            "SP1_NBA_ZERO_FEE_BOX",
            "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
            "BOND1_UMA_RESOLUTION_CARRY",
        ):
            self.assertIsNone(check_executor_strict_r0_sleeve_impl(ex_live, sl_ok), sl_ok)

        # 2. post_maker_entry_orders_batch checks "sleeve" as well as "sleeve_source" (1-spec & multi-spec)
        ex_real = PolymarketLiveExecutor(dry_run=True)
        ex_real.dry_run = False
        ex_real.is_authenticated = False
        ex_real.client = None
        for batch_specs in (
            [{"token_id": "111", "price": 0.45, "size": 10.0, "sleeve": "SLEEVE_1_CORE_302"}],
            [
                {"token_id": "111", "price": 0.45, "size": 10.0, "sleeve": "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE"},
                {"token_id": "222", "price": 0.45, "size": 10.0, "sleeve": "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE"},
            ],
            [{"token_id": "111", "price": 0.45, "size": 10.0, "sleeve": "SP1_NBA_SPREAD_POLISH_MIDDLE"}],
        ):
            res_batch = ex_real.post_maker_entry_orders_batch(batch_specs)
            self.assertEqual(len(res_batch), len(batch_specs))
            for item in res_batch:
                self.assertFalse(item.get("success"))
                self.assertIn("STRICT_R0_PAUSED_OR_R1_SLEEVE_BLOCKED", str(item.get("error")), item)

        # 3. execute_atomic_dominance_box_async & post_maker_entry_order_async forward sleeve_source on sync fallback
        captured_dom: list[dict] = []
        captured_mkr: list[dict] = []
        ex_real._can_use_native_async_post_order = lambda: False  # type: ignore[method-assign]
        ex_real.execute_atomic_dominance_box = (  # type: ignore[method-assign]
            lambda *a, **kw: captured_dom.append(dict(kw)) or {"success": False, "error": "CAPTURED_DOM"}
        )
        ex_real.post_maker_entry_order = (  # type: ignore[method-assign]
            lambda *a, **kw: captured_mkr.append(dict(kw)) or {"success": False, "error": "CAPTURED_MKR"}
        )
        asyncio.run(
            ex_real.execute_atomic_dominance_box_async(
                "bx_t5", "t1", "YES", 0.45, "t2", "NO", 0.50, 10.0,
                sleeve_source="SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
            )
        )
        asyncio.run(
            ex_real.post_maker_entry_order_async(
                "t1", 0.45, 10.0, sleeve_source="BOND1_UMA_RESOLUTION_CARRY"
            )
        )
        self.assertEqual(len(captured_dom), 1)
        self.assertEqual(captured_dom[0].get("sleeve_source"), "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX")
        self.assertEqual(len(captured_mkr), 1)
        self.assertEqual(captured_mkr[0].get("sleeve_source"), "BOND1_UMA_RESOLUTION_CARRY")

        # 4. audit_losing_trades respects enable_guarded_r1_canaries_live=False & flags SP1/SP3 middles
        cfg_r1_off = {
            "riskless_boxes": {
                "paused_riskless_sleeves": [],
                "enable_guarded_r1_canaries_live": False,
                "enable_s2_twap_lock_live": True,
            }
        }
        post_lock_ts = alt.RISKLESS_PAA_LOCK_TS + 10_000.0
        for r1_slv in (
            "SP2_NBA_ENDGAME_LOCK",
            "B2_BARRIER_NO_LOCK",
            "S2_EXACT_TWAP_LOCK",
            "S2_RTDS_EXACT_TWAP_INTEGRATOR",
        ):
            res_f = alt.classify_losing_trade_forensics(
                {"trade_id": f"T_{r1_slv}", "sleeve": r1_slv, "exit_ts": post_lock_ts, "net_pnl_usd": -1.50},
                strategy_cfg=cfg_r1_off,
            )
            self.assertEqual(res_f["suggested_classification"], "PLUMBING_0_PARAM", f"{r1_slv}: {res_f}")
            anoms_r1 = alt.inspect_live_riskless_invariants(
                {"active_positions": {f"P_{r1_slv}": {"sleeve": r1_slv, "status": "POSITION_CONFIRMED"}}},
                strategy_cfg=cfg_r1_off,
            )
            self.assertTrue(any(a.get("code") == "QUARANTINED_LIVE_SLEEVE_ACTIVE" for a in anoms_r1), r1_slv)

        live_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        for bad_mid in (
            "SP1_NBA_SPREAD_POLISH_MIDDLE",
            "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE",
            "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",
            "W1_SOLAR_PEAK_LOCK",
        ):
            res_mid = alt.classify_losing_trade_forensics(
                {"trade_id": f"T_{bad_mid}", "sleeve": bad_mid, "exit_ts": post_lock_ts, "net_pnl_usd": -1.50},
                strategy_cfg=live_cfg,
            )
            self.assertEqual(res_mid["suggested_classification"], "PLUMBING_0_PARAM", f"{bad_mid}: {res_mid}")
            anoms_mid = alt.inspect_live_riskless_invariants(
                {"active_positions": {f"P_{bad_mid}": {"sleeve": bad_mid, "status": "POSITION_CONFIRMED"}}},
                strategy_cfg=live_cfg,
            )
            self.assertTrue(any(a.get("code") == "QUARANTINED_LIVE_SLEEVE_ACTIVE" for a in anoms_mid), bad_mid)

        for ok_sp in ("SP3_SPORTS_CORRIDOR_DOMINANCE_BOX", "SP1_NBA_ZERO_FEE_BOX"):
            anoms_ok = alt.inspect_live_riskless_invariants(
                {"active_positions": {f"P_{ok_sp}": {"sleeve": ok_sp, "status": "POSITION_CONFIRMED"}}},
                strategy_cfg=live_cfg,
            )
            self.assertEqual(anoms_ok, [], f"Unexpected anomaly for {ok_sp}: {anoms_ok}")

    def test_iter3_gap2_pillar8_and_eq1_sleeves_in_pure_r0_registry_and_control_plane(self) -> None:
        import audit_losing_trades as alt
        from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
        from src.polymarket_research.sleeve_registry import (
            ALWAYS_QUARANTINED_LIVE_SLEEVES,
            DOMAIN_B_REBATE_MAKER_SLEEVES,
            FAML_LIQUIDITY_REWARDS_SLEEVES,
            GUARDED_R1_CANARY_SLEEVES,
            LEGACY_BOUNDED_CANARY_SLEEVES,
            PURE_R0_CORE_SLEEVES,
            RETIRED_DIRECTIONAL_SLEEVES,
            classify_sleeve_regime,
            is_managed_bounded_risk_sleeve,
            is_pure_r0_sleeve,
        )

        added_3 = (
            "D2_12PM_BINANCE_BOX",
            "SUM1_FRECHET_SUM_TRIANGLES",
            "EQ1_TERMINAL_EQUITY_CLOSE_LOCK",
        )
        all_6_sets = (
            PURE_R0_CORE_SLEEVES,
            GUARDED_R1_CANARY_SLEEVES,
            FAML_LIQUIDITY_REWARDS_SLEEVES,
            DOMAIN_B_REBATE_MAKER_SLEEVES,
            LEGACY_BOUNDED_CANARY_SLEEVES,
            RETIRED_DIRECTIONAL_SLEEVES,
        )
        for i in range(len(all_6_sets)):
            for j in range(i + 1, len(all_6_sets)):
                self.assertEqual(all_6_sets[i] & all_6_sets[j], set())

        for sl in added_3:
            self.assertIn(sl, PURE_R0_CORE_SLEEVES)
            self.assertEqual(classify_sleeve_regime(sl), "R0_PURE")
            self.assertTrue(is_pure_r0_sleeve(sl))
            self.assertFalse(is_managed_bounded_risk_sleeve(sl))

        # SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK stays in PURE_R0_CORE_SLEEVES AND remains live-quarantined
        self.assertIn("SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK", PURE_R0_CORE_SLEEVES)
        self.assertIn("SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK", ALWAYS_QUARANTINED_LIVE_SLEEVES)
        self.assertIn("SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK", alt.ALWAYS_QUARANTINED_LIVE_SLEEVES)

        fake_h = types.SimpleNamespace(
            active_positions={
                "P_D2": {"market_id": "M_D2", "sleeve": "D2_12PM_BINANCE_BOX"},
                "P_SUM1": {"market_id": "M_SUM1", "sleeve": "SUM1_FRECHET_SUM_TRIANGLES"},
                "P_EQ1": {"market_id": "M_EQ1", "sleeve": "EQ1_TERMINAL_EQUITY_CLOSE_LOCK"},
            },
            pending_entry_intents={
                "I_D2": {"market_id": "M_D2", "sleeve": "D2_12PM_BINANCE_BOX", "reserved_usd": 10.0},
                "I_SUM1": {"market_id": "M_SUM1", "sleeve": "SUM1_FRECHET_SUM_TRIANGLES", "reserved_usd": 15.0},
                "I_EQ1": {"market_id": "M_EQ1", "sleeve": "EQ1_TERMINAL_EQUITY_CLOSE_LOCK", "reserved_usd": 20.0},
            },
            _domain_b_state=None,
            _prepost_sll_reserved_usd=0.0,
            _d1_async_reserved_usd=0.0,
        )
        coord = UnifiedExecutionCoordinator(fake_h)
        res_by_eng = coord.total_reserved_buy_cash_usd()
        self.assertEqual(res_by_eng["R0_PURE"], 45.0)
        self.assertEqual(res_by_eng["OTHER"], 0.0)
        for m_id in ("M_D2", "M_SUM1", "M_EQ1"):
            self.assertFalse(coord.is_market_locked_by_other_engine(m_id, "R0_PURE"))
            self.assertTrue(coord.is_market_locked_by_other_engine(m_id, "R1_GUARDED"))

    def test_iter4_gap1_probabilistic_sll_quarantine_and_b4_r1_off_forensics_parity(self) -> None:
        import asyncio
        from unittest.mock import patch
        import audit_losing_trades as alt
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            check_executor_strict_r0_sleeve_impl,
            maybe_manage_passive_htm_early_maker_recycle,
        )
        from src.polymarket_research.sleeve_registry import ALWAYS_QUARANTINED_LIVE_SLEEVES

        prob_sll_4 = (
            "U1_DAILY_UPDOWN_LOCK",
            "CM_B2_PYTH_SESSION_NO_LOCK",
            "CM_U1_PYTH_CLOSE_LOCK",
            "W1_LOW_TROUGH_LOCK",
        )
        ex_live = types.SimpleNamespace(dry_run=False)
        ex_real = PolymarketLiveExecutor(dry_run=True)
        ex_real.dry_run = False
        ex_real.is_authenticated = False
        ex_real.client = None

        for slv in prob_sll_4:
            self.assertIn(slv, ALWAYS_QUARANTINED_LIVE_SLEEVES)
            self.assertIn(slv, alt.ALWAYS_QUARANTINED_LIVE_SLEEVES)

        # 1. All 4 probabilistic shadow-only SLL sleeves blocked under strict True/False & empty paused_riskless_sleeves
        for mode_flag in (True, False):
            with patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {"strict_pure_riskless_mode": mode_flag, "paused_riskless_sleeves": []},
            ):
                for slv in prob_sll_4:
                    veto = check_executor_strict_r0_sleeve_impl(ex_live, slv)
                    self.assertIsNotNone(veto, f"Expected live firewall veto for {slv} (strict={mode_flag})")
                    self.assertIn(slv, str(veto))

        # 2. Executor entry surfaces (post_maker_entry_orders_batch & execute_snipe_order) reject all 4
        with patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
            {"strict_pure_riskless_mode": True, "paused_riskless_sleeves": []},
        ):
            for slv in prob_sll_4:
                res_batch = ex_real.post_maker_entry_orders_batch(
                    [{"token_id": "111", "price": 0.85, "size": 10.0, "sleeve": slv}]
                )
                self.assertEqual(len(res_batch), 1)
                self.assertFalse(res_batch[0].get("success"))
                self.assertIn(f"STRICT_R0_PAUSED_OR_R1_SLEEVE_BLOCKED:{slv}", str(res_batch[0].get("error")))

                res_snipe = ex_real.execute_snipe_order(
                    trade_id=f"T_SNIPE_{slv}",
                    token_id="111",
                    target_token="YES",
                    notional_usd=10.0,
                    target_price=0.85,
                    sleeve_source=slv,
                )
                self.assertFalse(res_snipe.success)
                self.assertIn(f"STRICT_R0_PAUSED_OR_R1_SLEEVE_BLOCKED:{slv}", str(res_snipe.error))

        # 3. Forensics & live invariant parity even with empty paused_riskless_sleeves
        cfg_empty_paused = {"riskless_boxes": {"paused_riskless_sleeves": []}}
        post_lock_ts = alt.RISKLESS_PAA_LOCK_TS + 10_000.0
        for slv in prob_sll_4:
            res_f = alt.classify_losing_trade_forensics(
                {"trade_id": f"T_{slv}", "sleeve": slv, "exit_ts": post_lock_ts, "net_pnl_usd": -2.0},
                strategy_cfg=cfg_empty_paused,
            )
            self.assertEqual(res_f["suggested_classification"], "PLUMBING_0_PARAM", f"{slv}: {res_f}")

            anoms_pos = alt.inspect_live_riskless_invariants(
                {"active_positions": {f"P_{slv}": {"sleeve": slv, "status": "POSITION_CONFIRMED"}}},
                strategy_cfg=cfg_empty_paused,
            )
            self.assertTrue(
                any(a.get("code") == "QUARANTINED_LIVE_SLEEVE_ACTIVE" and slv in str(a.get("detail")) for a in anoms_pos),
                anoms_pos,
            )
            anoms_int = alt.inspect_live_riskless_invariants(
                {"pending_entry_intents": {f"I_{slv}": {"sleeve_source": slv, "reserved_usd": 5.0}}},
                strategy_cfg=cfg_empty_paused,
            )
            self.assertTrue(
                any(a.get("code") == "QUARANTINED_LIVE_SLEEVE_ACTIVE" and slv in str(a.get("detail")) for a in anoms_int),
                anoms_int,
            )

        # 4. B4_TOUCHED_BARRIER_WICK_LOCK R1-off parity with check_executor_strict_r0_sleeve_impl
        cfg_r1_off = {
            "riskless_boxes": {
                "paused_riskless_sleeves": [],
                "enable_guarded_r1_canaries_live": False,
            }
        }
        with patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
            cfg_r1_off["riskless_boxes"],
        ):
            self.assertIsNotNone(check_executor_strict_r0_sleeve_impl(ex_live, "B4_TOUCHED_BARRIER_WICK_LOCK"))
        res_b4 = alt.classify_losing_trade_forensics(
            {
                "trade_id": "T_B4_OFF",
                "sleeve": "B4_TOUCHED_BARRIER_WICK_LOCK",
                "exit_ts": post_lock_ts,
                "net_pnl_usd": -1.5,
            },
            strategy_cfg=cfg_r1_off,
        )
        self.assertEqual(res_b4["suggested_classification"], "PLUMBING_0_PARAM", res_b4)
        anoms_b4 = alt.inspect_live_riskless_invariants(
            {"active_positions": {"P_B4": {"sleeve": "B4_TOUCHED_BARRIER_WICK_LOCK", "status": "POSITION_CONFIRMED"}}},
            strategy_cfg=cfg_r1_off,
        )
        self.assertTrue(
            any(a.get("code") == "QUARANTINED_LIVE_SLEEVE_ACTIVE" and "B4_TOUCHED_BARRIER_WICK_LOCK" in str(a.get("detail")) for a in anoms_b4),
            anoms_b4,
        )

        # 5. Open U1 HTM exit recycling path remains unaffected (test_v570 contract)
        posted_htm = []
        now_ts = time.time()
        harv_htm = types.SimpleNamespace(
            dry_run=False,
            executor=types.SimpleNamespace(
                get_token_tick_size=lambda tid, **kw: 0.001,
                post_maker_exit_order=lambda **kw: (
                    posted_htm.append(kw)
                    or {"success": True, "orderID": "OID_U1_HTM", "order_id": "OID_U1_HTM", "price": kw["price"]}
                ),
            ),
            calculate_realized_cash_pnl=lambda p, cash, fee: round(cash - fee - float(p["notional_usd"]), 4),
            _apply_exit_post_result=lambda p, res, sz: p.update({"exit_order_id": res["order_id"], "target_exit_price": res["price"]}) or True,
            save_state=lambda: None,
        )
        pos_u1 = {
            "trade_id": "U1_OPEN_HTM_TEST",
            "token_id": "TOK_U1_HTM",
            "sleeve": "U1_DAILY_UPDOWN_LOCK",
            "status": "POSITION_CONFIRMED",
            "hold_to_maturity_lock": True,
            "is_single_leg_lock": True,
            "inventory_reconciled": True,
            "entry_price": 0.994,
            "entry_shares": 10.0,
            "remaining_shares": 10.0,
            "notional_usd": 9.94,
            "fee_rate_applied": 0.072,
            "candle_expiry_ts": now_ts + 3600.0,
        }
        self.assertTrue(
            asyncio.run(
                maybe_manage_passive_htm_early_maker_recycle(
                    harv_htm, "U1_OPEN_HTM_TEST", pos_u1, {"bids": [{"price": 0.994, "size": 20.0}]}, now_ts
                )
            )
        )
        self.assertAlmostEqual(posted_htm[-1]["price"], 0.998, places=4)

    def test_iter4_gap2_negrisk_convert_and_math_r0_sleeves_in_registry_and_control_plane(self) -> None:
        from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
        from src.polymarket_research.sleeve_registry import (
            ALWAYS_QUARANTINED_LIVE_SLEEVES,
            DOMAIN_B_REBATE_MAKER_SLEEVES,
            FAML_LIQUIDITY_REWARDS_SLEEVES,
            GUARDED_R1_CANARY_SLEEVES,
            LEGACY_BOUNDED_CANARY_SLEEVES,
            PURE_R0_CORE_SLEEVES,
            RETIRED_DIRECTIONAL_SLEEVES,
            classify_sleeve_regime,
            is_managed_bounded_risk_sleeve,
            is_pure_r0_sleeve,
        )

        added_7 = (
            "NR4_OPTIMAL_CHANNEL_CONVERT",
            "NR5_LOTTERY_FREEROLL_CONVERT",
            "NR2_SUBSET_CONVERT_FREE_TAIL",
            "HALFTIME_FREEZE_OFFSET_BOX",
            "NR6_CROSS_SLATE_SURJECTION_BOX",
            "B1_ITO_BARRIER_DIGITAL_DOMINANCE",
            "D1_TELESCOPING_CANDLE_BRIDGE",
        )
        all_6_sets = (
            PURE_R0_CORE_SLEEVES,
            GUARDED_R1_CANARY_SLEEVES,
            FAML_LIQUIDITY_REWARDS_SLEEVES,
            DOMAIN_B_REBATE_MAKER_SLEEVES,
            LEGACY_BOUNDED_CANARY_SLEEVES,
            RETIRED_DIRECTIONAL_SLEEVES,
        )
        for i in range(len(all_6_sets)):
            for j in range(i + 1, len(all_6_sets)):
                self.assertEqual(all_6_sets[i] & all_6_sets[j], set())

        active_pos = {}
        pending_int = {}
        for idx, sl in enumerate(added_7, 1):
            self.assertIn(sl, PURE_R0_CORE_SLEEVES)
            self.assertNotIn(sl, ALWAYS_QUARANTINED_LIVE_SLEEVES)
            self.assertEqual(classify_sleeve_regime(sl), "R0_PURE")
            self.assertTrue(is_pure_r0_sleeve(sl))
            self.assertFalse(is_managed_bounded_risk_sleeve(sl))
            active_pos[f"P_{idx}"] = {"market_id": f"M_R0_{idx}", "sleeve": sl}
            pending_int[f"I_{idx}"] = {"market_id": f"M_R0_{idx}", "sleeve": sl, "reserved_usd": 15.0}

        fake_h = types.SimpleNamespace(
            active_positions=active_pos,
            pending_entry_intents=pending_int,
            _domain_b_state=None,
            _prepost_sll_reserved_usd=0.0,
            _d1_async_reserved_usd=0.0,
        )
        coord = UnifiedExecutionCoordinator(fake_h)
        res_by_eng = coord.total_reserved_buy_cash_usd()
        self.assertEqual(res_by_eng["R0_PURE"], 15.0 * len(added_7))
        self.assertEqual(res_by_eng["OTHER"], 0.0)
        for idx in range(1, len(added_7) + 1):
            m_id = f"M_R0_{idx}"
            self.assertFalse(coord.is_market_locked_by_other_engine(m_id, "R0_PURE"))
            self.assertTrue(coord.is_market_locked_by_other_engine(m_id, "R1_GUARDED"))

    def test_iter5_gap1_live_firewall_caller_forwarding_and_synth_negrisk(self) -> None:
        import asyncio
        from unittest.mock import patch
        import src.polymarket_research.polymarket_live_harvester as hv_mod
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.polymarket_live_executor import OrderResult, PolymarketLiveExecutor
        from src.polymarket_research.riskless_machine_gun_engine import (
            finish_nr2_subset_convert_arb,
            finish_nr3_convert_arb,
        )
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            _execute_multi_leg_bundle_sync,
            execute_d1_box_with_synth_split_router,
            manage_v8_lp_2b_post_clinch_tail_lock,
        )
        from src.polymarket_research.v8_profit_maximization_engines import SynthBinaryRouteQuote

        # 1. _finish_single_leg_lock (dry_run=False) rejects U1 & S2 at executor firewall before live auth refusal
        with tempfile.TemporaryDirectory() as td:
            td_p = _Path(td)
            harv = hv_mod.PolymarketLiveHarvester(dry_run=True)
            harv.state_file = td_p / "harv_state.json"
            harv.dry_run = False
            harv._startup_reconciled = True
            harv._last_known_collateral = 263.94
            harv.max_exposure = 240.0
            harv.executor.dry_run = False
            harv.executor.is_authenticated = False
            harv.executor.client = None
            harv.executor.auth_mode = "DRY_RUN_STANDBY"
            harv.executor.get_collateral_balance = lambda *a, **k: 263.94  # type: ignore[method-assign]
            harv._wallet_token_balance = lambda *a, **k: (0.0, "ONCHAIN")  # type: ignore[method-assign]
            harv.executor.get_market_book = lambda tok: (  # type: ignore[method-assign]
                {"bids": [{"price": "0.005", "size": "50"}], "asks": [{"price": "0.01", "size": "50"}]}
                if str(tok) == "2" * 24
                else {"bids": [{"price": "0.97", "size": "50"}], "asks": [{"price": "0.98", "size": "50"}]}
            )
            now_ts = time.time()
            with (
                patch.object(hv_mod, "DATA_DIR", td_p),
                patch.dict(
                    GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                    {
                        "strict_pure_riskless_mode": True,
                        "enable_s2_twap_lock_live": False,
                        "paused_riskless_sleeves": ["S2_EXACT_TWAP_LOCK"],
                    },
                ),
            ):
                for blocked_slv in ("U1_DAILY_UPDOWN_LOCK", "S2_EXACT_TWAP_LOCK"):
                    cand_blk = {
                        "box_id": f"BOX_{blocked_slv}",
                        "dedupe_key": f"DK_{blocked_slv}",
                        "box_type": "SINGLE_LEG_LOCK",
                        "sleeve_source": blocked_slv,
                        "leg_a_market_id": f"M_{blocked_slv}",
                        "leg_a_token_id": "1" * 24,
                        "leg_a_opp_token_id": "2" * 24,
                        "leg_a_fee_rate": 0.0,
                        "leg_a_fee_exponent": 1.0,
                        "max_box_cost_net": 0.992,
                        "box_cost_net": 0.98,
                        "max_opp_bid": 0.05,
                        "ts_unix": now_ts,
                        "expiry_ts": now_ts + (25.0 if blocked_slv == "S2_EXACT_TWAP_LOCK" else 3600.0),
                    }
                    r_blk = harv._finish_single_leg_lock(
                        cand_blk, blocked_slv, "1" * 24, f"M_{blocked_slv}", f"DK_{blocked_slv}", {}, now_ts, {}
                    )
                    self.assertFalse(r_blk.get("executed"), r_blk)
                    self.assertEqual(
                        r_blk.get("reason"),
                        f"ORDER_REJECTED:STRICT_R0_PAUSED_OR_R1_SLEEVE_BLOCKED:{blocked_slv}",
                        r_blk,
                    )

            # 1b. Mock-executor TypeError fallback: keep sleeve_source when allow_partial_fak fails, drop only if sleeve_source fails
            harv.dry_run = True
            harv.executor.dry_run = True
            captured_mock_a: list[dict] = []

            def _mock_no_partial(
                trade_id, token_id, target_token, notional_usd, target_price, side="BUY",
                depth_hurdle=1.0, market_id="", condition_id="", market_fee_rate=0.0,
                market_fee_exponent=1.0, max_price_ceiling=0.99, max_ticket_cap=50.0,
                min_price_floor=0.01, prefetched_pre_balance=0.0, prefetched_book=None,
                neg_risk=False, max_book_buffer=0.0, sleeve_source=None,
            ):
                captured_mock_a.append({"sleeve_source": sleeve_source})
                return OrderResult(
                    success=True, order_id="OID_MOCK_A", trade_id=trade_id, token_id=token_id,
                    target_token=target_token, side=side, price=target_price, size=10.0,
                    notional_usd=notional_usd, fee_usd=0.0, latency_ms=1.0, mode="MOCK",
                )

            harv.executor.execute_snipe_order = _mock_no_partial  # type: ignore[method-assign]
            cand_ok = {
                "box_id": "BOX_BOND1_MOCKA",
                "dedupe_key": "DK_BOND1_MOCKA",
                "box_type": "SINGLE_LEG_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "leg_a_market_id": "M_BOND1_MOCKA",
                "leg_a_token_id": "1" * 24,
                "leg_a_opp_token_id": "2" * 24,
                "leg_a_fee_rate": 0.0,
                "leg_a_fee_exponent": 1.0,
                "max_box_cost_net": 0.992,
                "box_cost_net": 0.98,
                "max_opp_bid": 0.05,
                "ts_unix": now_ts,
                "expiry_ts": now_ts + 3600.0,
            }
            with patch.object(hv_mod, "DATA_DIR", td_p):
                r_ma = harv._finish_single_leg_lock(
                    cand_ok, "BOND1_UMA_RESOLUTION_CARRY", "1" * 24, "M_BOND1_MOCKA", "DK_BOND1_MOCKA", {}, now_ts, {}
                )
            self.assertTrue(r_ma.get("executed"), r_ma)
            self.assertEqual(captured_mock_a[-1]["sleeve_source"], "BOND1_UMA_RESOLUTION_CARRY")

            def _mock_no_sleeve(
                trade_id, token_id, target_token, notional_usd, target_price, side="BUY",
                depth_hurdle=1.0, market_id="", condition_id="", market_fee_rate=0.0,
                market_fee_exponent=1.0, max_price_ceiling=0.99, max_ticket_cap=50.0,
                min_price_floor=0.01, prefetched_pre_balance=0.0, prefetched_book=None,
                neg_risk=False, max_book_buffer=0.0, allow_partial_fak=False, min_order_shares=5.0,
            ):
                return OrderResult(
                    success=True, order_id="OID_MOCK_B", trade_id=trade_id, token_id=token_id,
                    target_token=target_token, side=side, price=target_price, size=10.0,
                    notional_usd=notional_usd, fee_usd=0.0, latency_ms=1.0, mode="MOCK",
                )

            harv.executor.execute_snipe_order = _mock_no_sleeve  # type: ignore[method-assign]
            cand_ok["box_id"] = "BOX_BOND1_MOCKB"
            with patch.object(hv_mod, "DATA_DIR", td_p):
                r_mb = harv._finish_single_leg_lock(
                    cand_ok, "BOND1_UMA_RESOLUTION_CARRY", "1" * 24, "M_BOND1_MOCKB", "DK_BOND1_MOCKB", {}, now_ts, {}
                )
            self.assertTrue(r_mb.get("executed"), r_mb)

        # 2. Synth/NegRisk executor methods enforce _check_executor_strict_r0_sleeve & snipe forwards sleeve_source
        ex_real = PolymarketLiveExecutor(dry_run=True)
        ex_real.dry_run = False
        ex_real.is_authenticated = False
        ex_real.client = None
        with patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
            {"strict_pure_riskless_mode": True, "enable_s2_twap_lock_live": False, "paused_riskless_sleeves": []},
        ):
            for bad_slv in ("U1_DAILY_UPDOWN_LOCK", "S2_EXACT_TWAP_LOCK", "SLEEVE_1_CORE_302"):
                r_syn = ex_real.execute_v8_binary_synth_acquisition(
                    trade_id="T_SYN", market_id="M1", condition_id="0x" + "11" * 32,
                    target_side="YES", target_token_id="t1", opp_token_id="t2", shares=10.0,
                    sleeve_source=bad_slv,
                )
                self.assertFalse(r_syn.get("executed_synth"), r_syn)
                self.assertFalse(r_syn.get("success", True), r_syn)
                self.assertIn(f"STRICT_R0_PAUSED_OR_R1_SLEEVE_BLOCKED:{bad_slv}", str(r_syn.get("error")), r_syn)

                r_nrc = ex_real.execute_negrisk_subset_convert_arb(
                    convert_id="C1", neg_risk_market_id="0x" + "22" * 32,
                    no_legs=[], shares=10.0, max_no_cost_per_share=0.9, sleeve_source=bad_slv,
                )
                self.assertFalse(r_nrc.get("success"), r_nrc)
                self.assertFalse(r_nrc.get("convert_executed", True), r_nrc)
                self.assertIn(f"STRICT_R0_PAUSED_OR_R1_SLEEVE_BLOCKED:{bad_slv}", str(r_nrc.get("error")), r_nrc)

                r_nr3 = ex_real.execute_nr3_synthetic_all_yes_overround(
                    convert_id="NR3_1", neg_risk_market_id="0x" + "33" * 32,
                    split_cond_0="0x" + "01" * 32, split_cond_1="0x" + "02" * 32,
                    split_q_idx_0=0, split_q_idx_1=1, yes_sell_legs=[], shares=10.0,
                    sleeve_source=bad_slv,
                )
                self.assertFalse(r_nr3.get("success"), r_nr3)
                self.assertFalse(r_nr3.get("convert_executed", True), r_nr3)
                self.assertIn(f"STRICT_R0_PAUSED_OR_R1_SLEEVE_BLOCKED:{bad_slv}", str(r_nr3.get("error")), r_nr3)

        # execute_snipe_order & execute_snipe_order_async forward sleeve_source to execute_v8_binary_synth_acquisition
        ex_fwd = PolymarketLiveExecutor(dry_run=True)
        syn_fwd_calls: list[str | None] = []
        ex_fwd.execute_v8_binary_synth_acquisition = (  # type: ignore[method-assign]
            lambda **kw: syn_fwd_calls.append(kw.get("sleeve_source"))
            or {
                "executed_synth": True,
                "sell_order_id": "SYN_FWD_1",
                "effective_unit_cost": 0.45,
                "shares": 10.0,
                "notional_usd": 4.5,
                "fee_usd": 0.0,
                "route_decision": "SYNTH_SPLIT_SELL",
            }
        )
        bk_sn = {"bids": [{"price": "0.40", "size": "50"}], "asks": [{"price": "0.48", "size": "50"}]}
        bk_op = {"bids": [{"price": "0.55", "size": "50"}], "asks": [{"price": "0.60", "size": "50"}]}
        ex_fwd.execute_snipe_order(
            trade_id="SN_SYN_1", token_id="1" * 24, target_token="YES", notional_usd=5.0, target_price=0.48,
            condition_id="0x" + "44" * 32, prefetched_book=bk_sn, opp_token_id="2" * 24, prefetched_opp_book=bk_op,
            sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX",
        )
        asyncio.run(
            ex_fwd.execute_snipe_order_async(
                trade_id="SN_SYN_2", token_id="1" * 24, target_token="YES", notional_usd=5.0, target_price=0.48,
                condition_id="0x" + "44" * 32, prefetched_book=bk_sn, opp_token_id="2" * 24, prefetched_opp_book=bk_op,
                sleeve_source="SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
            )
        )
        self.assertEqual(syn_fwd_calls, ["D1_SAME_ORACLE_DOMINANCE_BOX", "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX"])

        # 3. execute_d1_box_with_synth_split_router forwards sleeve_source (both s3["box_call_kw"] and s3["sleeve_src"])
        r_syn_q = SynthBinaryRouteQuote(
            market_id="M_SYN", target_side="YES", shares=10.0, recommended_route="SYNTH_SPLIT_SELL",
            effective_unit_cost=0.48, direct_unit_cost=0.52, synth_split_unit_cost=0.48,
            savings_per_share=0.04, savings_bps=400.0, integer_shares_preserved=True,
            raced_bid_fallback="CTF_MERGE_ZERO_LOSS", opp_worst_bid_px=0.52, target_worst_ask_px=0.52,
        )
        r_dir_q = SynthBinaryRouteQuote(
            market_id="M_DIR", target_side="NO", shares=10.0, recommended_route="DIRECT_ASK",
            effective_unit_cost=0.48, direct_unit_cost=0.48, synth_split_unit_cost=0.52,
            savings_per_share=0.0, savings_bps=0.0, integer_shares_preserved=True,
            raced_bid_fallback="CTF_MERGE_ZERO_LOSS", opp_worst_bid_px=0.48, target_worst_ask_px=0.48,
        )
        plan_obj = types.SimpleNamespace(
            shares=10.0, leg_a_route=r_syn_q, leg_b_route=r_dir_q, direct_box_unit_cost=1.00,
            routed_box_unit_cost=0.96, savings_per_pair=0.04, savings_bps=400.0,
            use_synth_legs=1, meets_edge_floor=True, reason="SYNTH_PLAN",
        )
        s3_stub = {
            "box_call_kw": {"sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX"},
            "_synth_route_plan": {
                "box_id": "SYNTH_FWD_BOX",
                "plan": plan_obj,
                "q_int": 10,
                "live_walk_cap": 0.985,
                "direct_fallback_ok": False,
                "uma_status": "",
                "legs": (
                    {"idx": 1, "side": "YES", "tok": "t_a", "opp": "o_a", "mkt": "M_SYN", "cid": "0x" + "55" * 32, "fr": 0.0, "fe": 1.0, "bk": bk_sn, "opp_bk": bk_op, "nr": False, "lbl": "YES", "route": r_syn_q},
                    {"idx": 2, "side": "NO", "tok": "t_b", "opp": "o_b", "mkt": "M_DIR", "cid": "0x" + "66" * 32, "fr": 0.0, "fe": 1.0, "bk": bk_sn, "opp_bk": bk_op, "nr": False, "lbl": "NO", "route": r_dir_q},
                ),
            },
        }
        router_syn_slv: list[str | None] = []
        router_dir_slv: list[str | None] = []
        ex_router = types.SimpleNamespace(
            execute_v8_binary_synth_acquisition=lambda **kw: (
                router_syn_slv.append(kw.get("sleeve_source"))
                or {"executed_synth": True, "shares": 10.0, "effective_unit_cost": 0.48, "notional_usd": 4.8, "sell_order_id": "S1"}
            ),
            execute_snipe_order=lambda **kw: (
                router_dir_slv.append(kw.get("sleeve_source"))
                or OrderResult(
                    success=True, order_id="D1", trade_id=kw["trade_id"], token_id=kw["token_id"],
                    target_token=kw["target_token"], side="BUY", price=0.48, size=10.0,
                    notional_usd=4.8, fee_usd=0.0, latency_ms=1.0, mode="MOCK",
                )
            ),
        )
        res_rtr = execute_d1_box_with_synth_split_router(types.SimpleNamespace(executor=ex_router), s3_stub)
        self.assertTrue(res_rtr.get("success"), res_rtr)
        self.assertEqual(router_syn_slv, ["D1_SAME_ORACLE_DOMINANCE_BOX"])
        self.assertEqual(router_dir_slv, ["D1_SAME_ORACLE_DOMINANCE_BOX"])

        # Blocked sleeve via real executor inside execute_d1_box_with_synth_split_router does NOT fallback to direct
        fb_called = []
        s3_blocked = dict(s3_stub)
        s3_blocked["sleeve_src"] = "U1_DAILY_UPDOWN_LOCK"
        s3_blocked["box_call_kw"] = {"sleeve_source": "U1_DAILY_UPDOWN_LOCK"}
        s3_blocked["_synth_route_plan"] = dict(s3_stub["_synth_route_plan"], direct_fallback_ok=True)
        res_rtr_blk = execute_d1_box_with_synth_split_router(
            types.SimpleNamespace(executor=ex_real),
            s3_blocked,
            fallback_direct_fn=lambda _s3: fb_called.append(True) or {"success": True},
        )
        self.assertFalse(res_rtr_blk.get("success"), res_rtr_blk)
        self.assertEqual(res_rtr_blk.get("stage"), "STRICT_R0_SLEEVE_BLOCKED")
        self.assertEqual(fb_called, [])

        # 4. _execute_multi_leg_bundle_sync forwards sleeve_source (even when allow_partial_fak raises TypeError)
        mlb_slv: list[str | None] = []

        def _mlb_snipe(
            trade_id, token_id, target_token, notional_usd, target_price, side="BUY",
            depth_hurdle=1.02, market_id="", condition_id="", market_fee_rate=0.0,
            market_fee_exponent=1.0, max_price_ceiling=0.99, max_ticket_cap=40.0,
            min_price_floor=0.001, neg_risk=True, max_book_buffer=0.0, sleeve_source=None,
        ):
            mlb_slv.append(sleeve_source)
            return OrderResult(
                success=True, order_id=f"OID_{trade_id}", trade_id=trade_id, token_id=token_id,
                target_token=target_token, side="BUY", price=target_price, size=10.0,
                notional_usd=notional_usd, fee_usd=0.0, latency_ms=1.0, mode="MOCK",
            )

        ex_mlb = types.SimpleNamespace(execute_snipe_order=_mlb_snipe)
        legs_3 = [
            {"token_id": f"tk_{i}", "market_id": f"m_{i}", "ask_px": 0.30, "ask_size": 50.0, "side": "YES"}
            for i in range(3)
        ]
        res_mlb = _execute_multi_leg_bundle_sync(
            ex_mlb, legs_3, shares=10.0, bundle_id="MLB_T5", sleeve_src="NR0_ALL_YES_COMPLETE_SET"
        )
        self.assertTrue(res_mlb.get("success"), res_mlb)
        self.assertEqual(mlb_slv, ["NR0_ALL_YES_COMPLETE_SET"] * 3)

        # 5. _evaluate_shock_and_execute_impl forwards sleeve_source=assigned_sleeve to execute_snipe_order_async
        with tempfile.TemporaryDirectory() as td:
            td_p = _Path(td)
            harv_shk = hv_mod.PolymarketLiveHarvester(dry_run=True)
            harv_shk.state_file = td_p / "harv_shk.json"
            harv_shk.dynamic_sizing = False
            harv_shk.live_bankroll = 263.94
            harv_shk.require_explicit_live_market_fees = False
            harv_shk.enforce_same_window_15m_anti_hedge = False
            shk_slv: list[str | None] = []

            async def _fake_snipe_async(**kw):
                shk_slv.append(kw.get("sleeve_source"))
                return OrderResult(
                    success=False, order_id=None, trade_id=kw["trade_id"], token_id=kw["token_id"],
                    target_token=kw["target_token"], side="BUY", price=kw["target_price"], size=0.0,
                    notional_usd=kw["notional_usd"], fee_usd=0.0, latency_ms=1.0, mode="MOCK", error="CAPTURED_T5",
                )

            harv_shk.executor.execute_snipe_order_async = _fake_snipe_async  # type: ignore[method-assign]
            harv_shk.executor.validate_cross_asset_directional_conflict = lambda **kw: (True, "OK")  # type: ignore[method-assign]
            harv_shk.executor.calculate_true_executable_vwap = lambda *a, **k: (0.70, 50.0)  # type: ignore[method-assign]
            harv_shk.executor.get_market_book_async = (  # type: ignore[method-assign]
                lambda _t: asyncio.sleep(
                    0,
                    result={
                        "bids": [{"price": "0.68", "size": "50"}],
                        "asks": [{"price": "0.70", "size": "50"}],
                    },
                )
            )
            harv_shk.executor.get_market_fee_metadata = lambda *a, **k: {"fee_rate_market": 0.0, "fee_exponent": 1.0}  # type: ignore[method-assign]
            harv_shk.extract_book_features = lambda *a, **k: {"obi_l1": 0.2, "ask_depth_5c": 50.0, "spread": 0.02}  # type: ignore[method-assign]
            now_shk = time.time()
            shock_cand = {
                "market_id": "M_SHK_T5",
                "condition_id": "0x" + "77" * 32,
                "asset": "BTC",
                "horizon": "1h",
                "title": "BTC 1h above 50000",
                "shock_direction": "BUY",
                "target_token": "UP",
                "token_id": "1" * 24,
                "seconds_to_expiry": 600.0,
                "expiry_ts": now_shk + 600.0,
                "t0_unix": now_shk,
                "candle_open_spot": 50000.0,
                "spot_at_t0": 50250.0,
                "candle_distance_pct": 0.50,
                "z_val": 2.5,
                "shock_volume_100ms": 100000.0,
                "shock_ofi": 0.9,
                "is_subhourly": False,
                "is_synthetic_test": True,
                "p_model": 0.90,
                "fee_rate_market": 0.0,
                "fee_exponent": 1.0,
                "pre_shock_features_t0": {
                    "UP": {
                        "token_id": "1" * 24,
                        "best_ask": 0.70,
                        "best_bid": 0.68,
                        "ask_size_l1": 100.0,
                        "vwap_$50": 0.70,
                        "effective_price_$25": 0.70,
                        "age_ask_ms": 50.0,
                        "raw_top_asks": [(0.70, 100.0)],
                        "raw_top_bids": [(0.68, 100.0)],
                        "book_timestamp": now_shk,
                        "age_book_ms": 50.0,
                    }
                },
            }
            with (
                patch.object(hv_mod, "DATA_DIR", td_p),
                patch.dict(os.environ, {"PM_DISABLE_NYSE_BLACKOUT": "1"}),
            ):
                asyncio.run(harv_shk._evaluate_shock_and_execute_impl(shock_cand))
            self.assertEqual(shk_slv, ["SLEEVE_1_CORE_302"])

        # 6. LP_2B paired bid forwards sleeve_source="LP_2B_POST_CLINCH_TAIL_LOCK"
        lp2b_slv: list[str | None] = []
        ex_2b = types.SimpleNamespace(
            get_market_book=lambda _tok: {
                "minimum_tick_size": "0.001",
                "bids": [{"price": "0.979", "size": "50"}],
                "asks": [{"price": "0.996", "size": "50"}],
            },
            post_maker_entry_order=lambda *a, **kw: (
                lp2b_slv.append(kw.get("sleeve_source")) or {"success": True, "orderID": "OID_PB_2B"}
            ),
            post_maker_exit_order=lambda *a, **kw: {"success": True, "orderID": "OID_EX_2B"},
        )
        harv_2b = types.SimpleNamespace(
            dry_run=True,
            executor=ex_2b,
            _last_known_collateral=263.94,
            active_positions={
                "POS_2B_T5": {
                    "trade_id": "POS_2B_T5",
                    "market_id": "M_2B_T5",
                    "condition_id": "0x" + "88" * 32,
                    "token_id": "tok_2b_t5",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "status": "POSITION_CONFIRMED",
                    "is_single_leg_lock": True,
                    "entry_price": 0.985,
                    "remaining_shares": 10.0,
                    "daily_pool_usd": 20.0,
                    "rewards_min_size": 5.0,
                    "rewards_max_spread_cents": 3.0,
                    "exit_order_id": "OID_EX_EXISTING",
                    "target_exit_price": 0.999,
                    "_latest_book": {
                        "minimum_tick_size": "0.001",
                        "bids": [{"price": "0.979", "size": "50"}],
                        "asks": [{"price": "0.996", "size": "50"}],
                    },
                }
            },
            pending_entry_intents={},
            save_state=lambda: None,
        )
        with patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
            {
                "enable_v8_lp_2b_post_clinch_tail_lock": True,
                "v8_lp_2b_enable_paired_bid_for_qmin": True,
                "v8_lp_2b_min_ask_px": 0.995,
            },
        ):
            res_2b = manage_v8_lp_2b_post_clinch_tail_lock(harv_2b, now_ts=time.time())
        self.assertGreaterEqual(int(res_2b.get("posted_count") or 0), 1, res_2b)
        self.assertEqual(lp2b_slv, ["LP_2B_POST_CLINCH_TAIL_LOCK"])

        # 7. riskless_machine_gun_engine wrappers forward sleeve_source
        nr3_wrap_slv: list[str | None] = []
        nrc_wrap_slv: list[str | None] = []
        harv_mgun = types.SimpleNamespace(
            dry_run=True,
            active_positions={},
            closed_positions=[],
            _GLOBAL_STATE_SAVE_LOCK=hv_mod.PolymarketLiveHarvester._GLOBAL_STATE_SAVE_LOCK,
            _record_seen_d1_box_key=lambda _k: None,
            save_state=lambda: None,
            executor=types.SimpleNamespace(
                dry_run=True,
                invalidate_collateral_cache=lambda: None,
                get_market_book=lambda tok: (
                    {"bids": [{"price": "0.55", "size": "50"}], "asks": [{"price": "0.60", "size": "50"}]}
                    if str(tok).startswith("y_")
                    else {"bids": [{"price": "0.40", "size": "50"}], "asks": [{"price": "0.45", "size": "50"}]}
                ),
                execute_nr3_synthetic_all_yes_overround=lambda **kw: (
                    nr3_wrap_slv.append(kw.get("sleeve_source")) or {"success": False, "error": "CAPTURED"}
                ),
                execute_negrisk_subset_convert_arb=lambda **kw: (
                    nrc_wrap_slv.append(kw.get("sleeve_source")) or {"success": False, "error": "CAPTURED"}
                ),
            ),
        )
        finish_nr3_convert_arb(
            harv_mgun,
            {
                "box_id": "NR3_BOX_1",
                "shares": 10,
                "yes_sell_legs": [{"yes_token": "y_1", "market_id": "m1"}],
            },
            sleeve_src="NR3_SYNTHETIC_ALL_YES_OVERROUND",
            nrm_id="0x" + "99" * 32,
            dedupe_k="DK_NR3",
            budget=20.0,
            collat_f=263.94,
            fee_bips=0,
            now_ts=time.time(),
        )
        finish_nr2_subset_convert_arb(
            harv_mgun,
            {
                "box_id": "NRC_BOX_1",
                "no_legs": [
                    {"token_id": "n_1", "market_id": "m1", "condition_id": "c1", "question_index": 0},
                    {"token_id": "n_2", "market_id": "m2", "condition_id": "c2", "question_index": 1},
                ],
                "liquid_yes_sells": [{"yes_token": "y_3"}],
            },
            sleeve_src="NR2_SUBSET_CONVERT_FREE_TAIL",
            nrm_id="0x" + "aa" * 32,
            dedupe_k="DK_NRC",
            retry_cd={},
            budget=20.0,
            fee_bips=0,
            exp_ts=time.time() + 3600.0,
            now_ts=time.time(),
        )
        self.assertEqual(nr3_wrap_slv, ["NR3_SYNTHETIC_ALL_YES_OVERROUND"])
        self.assertEqual(nrc_wrap_slv, ["NR2_SUBSET_CONVERT_FREE_TAIL"])

    def test_iter5_gap2_audit_losing_trades_retired_directional_invariants(self) -> None:
        import audit_losing_trades as alt

        cfg_empty_paused = {"riskless_boxes": {"paused_riskless_sleeves": []}}
        retired_sleeves = (
            "DIRECTIONAL_1H_TAKER",
            "DIRECTIONAL_15M_MAKER",
            "SOC2_SCORE_TOTAL_BTTS_LATTICE",
            "SLEEVE_1_CORE_302",
            "SLEEVE_1_SUBHOURLY_15M",
            "SOC2_EXACT_SCORE_2D_LATTICE",
        )
        for slv in retired_sleeves:
            anoms_pos = alt.inspect_live_riskless_invariants(
                {"active_positions": {f"P_{slv}": {"sleeve": slv, "status": "POSITION_CONFIRMED"}}},
                strategy_cfg=cfg_empty_paused,
            )
            self.assertTrue(
                any(a.get("code") == "QUARANTINED_LIVE_SLEEVE_ACTIVE" and slv in str(a.get("detail")) for a in anoms_pos),
                f"Active position {slv} missed with empty paused_riskless_sleeves: {anoms_pos}",
            )
            anoms_int = alt.inspect_live_riskless_invariants(
                {"pending_entry_intents": {f"I_{slv}": {"sleeve_source": slv, "reserved_usd": 5.0}}},
                strategy_cfg=cfg_empty_paused,
            )
            self.assertTrue(
                any(a.get("code") == "QUARANTINED_LIVE_SLEEVE_ACTIVE" and slv in str(a.get("detail")) for a in anoms_int),
                f"Pending intent {slv} missed with empty paused_riskless_sleeves: {anoms_int}",
            )


if __name__ == "__main__":
    unittest.main()
