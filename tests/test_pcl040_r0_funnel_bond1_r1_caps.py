from __future__ import annotations

import json
import sys
import types
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401


class TestPCL040R0FunnelBond1AndR1Caps(unittest.TestCase):
    def test_01_cal1_168h_passes_velocity_and_structural_slot_budget(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import (
            GLOBAL_GOVERNANCE_MANAGER,
            passes_capital_velocity_hurdle,
        )
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            compute_sll_and_carry_gatling_budget,
        )

        cfg = GLOBAL_GOVERNANCE_MANAGER.snapshot
        rb = cfg["riskless_boxes"]
        # 84.66h > 48.0h HYPER_GROWTH base, but <= 168.0h deterministic_zero_fee_box_max_lockup_hours
        ok, rsn = passes_capital_velocity_hurdle(
            box_type="CALENDAR_MONO",
            sleeve_src="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
            collat_usd=209.0,
            rem_tte_sec=84.66 * 3600.0,
            box_cost_net=0.985,
            fast_recycle_eligible=True,
            cfg=cfg,
        )
        self.assertTrue(ok, f"Expected CAL1 84.66h to pass 168h velocity hurdle, got {rsn}")

        # Structural box slot path must accept CAL1 up to 168h (not clamp at 36h = 129600s)
        fake_h = types.SimpleNamespace(active_positions={}, pending_entry_intents={})
        bud = compute_sll_and_carry_gatling_budget(
            fake_h,
            legacy_budget=40.0,
            collat_f=190.0,
            cur_exp=19.0,
            box_type="CALENDAR_MONO",
            sleeve_src="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
            own_grad=True,
            rb_cfg=rb,
            rem_tte_sec=84.66 * 3600.0,
            cap_usd=60.0,
        )
        self.assertGreaterEqual(bud, 18.0, f"Expected full structural budget for 84.66h CAL1, got {bud}")

    def test_02_zerofee1_c1_instant_merge_not_starved_by_ungrad_exp_and_preempts_makers(self) -> None:
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            compute_sll_and_carry_gatling_budget,
        )

        # Case A: Even with $110 open non-DOMINANCE exposure (>48% of $209 NAV) and own_grad=False,
        # verified instant-merge ZEROFEE1_C1_COMPLETE_SET gets its instant-merge asset_cap instead of $0.
        preempt_called = []

        class _FakeHarvester:
            dry_run = False
            max_exposure = 200.0
            _current_equity_tier = "HYPER_GROWTH"
            _last_known_collateral = 95.0
            active_positions = {
                "POS_LP1": {
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "notional_usd": 110.0,
                    "status": "OPEN",
                }
            }
            pending_entry_intents = {
                "INT_B1": {
                    "live_maker_anchor_inflight": True,
                    "notional_usd": 85.0,
                    "reserved_usd": 85.0,
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                }
            }
            closed_positions = []
            executor = types.SimpleNamespace(client=None)

            def _is_v5_unleashed_active(self) -> bool:
                return True

            def _preempt_resting_maker_anchors(self, reason: str = "", market_ids=None) -> bool:
                preempt_called.append(reason)
                self.pending_entry_intents.clear()
                return True

        fh = _FakeHarvester()
        cand = {
            "box_id": "C1_PAIR_3902370",
            "sleeve_source": "ZEROFEE1_C1_COMPLETE_SET",
            "box_type": "COMPLETE_SET",
            "leg_a_market_id": "3902370",
            "leg_b_market_id": "3902370",
            "leg_a_condition_id": "0xabc",
            "leg_b_condition_id": "0xabc",
            "leg_a_fee_rate": 0.0,
            "leg_b_fee_rate": 0.0,
            "fee_rate": 0.0,
        }
        s1 = {
            "_grad8": lambda _x: False,
            "candidate_box": cand,
            "box_type": "COMPLETE_SET",
            "sleeve_src": "ZEROFEE1_C1_COMPLETE_SET",
            "cand_asset": "C1",
            "tok_a": "tok_yes",
            "tok_b": "tok_no",
            "sh_req": 20.0,
            "fresh_box_net": 0.995,
            "fr_a": 0.0,
            "fr_b": 0.0,
            "fe_a": 1.0,
            "fe_b": 1.0,
            "is_live_ctf_box": True,
            "m_a": "3902370",
            "m_b": "3902370",
            "exp_ts": 1800000000.0,
            "now_ts": 1796000000.0,
            "by_sl_map": {},
            "exp_d1": set(),
            "own_grad": False,
            "own_asset_grad": False,
            "zero_fee_box": True,
            "_ft_cert_2l": True,
            "_zf_c1_merge_ok": True,
            "_merge_wallet_ok": True,
            "_signaled_d1": 0,
        }
        out = PolymarketLiveHarvester._d1_step2_budget_and_bal_prep(fh, s1, fetched_collat=95.0, prev_c_d1=95.0)
        self.assertNotEqual(out.get("reason"), "INSUFFICIENT_BOX_COLLATERAL_HEADROOM", out)
        self.assertTrue(preempt_called, "Expected instant-merge ZEROFEE1_C1 to preempt resting BOND1 makers")
        self.assertGreaterEqual(float(out.get("target_budget") or 0.0), 25.0, out)

        # Case B: Structural slot helper excludes LP_2A when checking instant-merge C1 headroom
        bud_c1 = compute_sll_and_carry_gatling_budget(
            fh,
            legacy_budget=70.0,
            collat_f=95.0,
            cur_exp=110.0,
            box_type="COMPLETE_SET",
            sleeve_src="ZEROFEE1_C1_COMPLETE_SET",
            own_grad=False,
            rb_cfg={"instant_merge_r0_max_nav_pct": 0.35, "gatling_enabled": True},
            rem_tte_sec=7200.0,
            cap_usd=100.0,
            candidate_box=cand,
        )
        self.assertGreaterEqual(bud_c1, 20.0, f"Expected non-zero instant-merge C1 budget, got {bud_c1}")

    def test_03_bond1_12h_liquid_zero_ask_window_and_mkr_lock1_parity(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            compute_sll_and_carry_gatling_budget,
            compute_sll_entry_budget,
        )

        rb = GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"]
        self.assertAlmostEqual(float(rb["sll_liquid_zero_ask_max_tte_sec"]), 43200.0, places=1)

        fake_h = types.SimpleNamespace(
            dry_run=False,
            enforce_gatling_sizing=True,
            max_exposure=200.0,
            active_positions={},
            pending_entry_intents={},
            _current_equity_tier="HYPER_GROWTH",
        )
        cand = {
            "volume_24h_usd": 1500.0,
            "deterministic_clinch_verified": True,
            "p_model": 0.9995,
            "umaResolutionStatus": "proposed",
            "velocity_bps_hr": 6.5,
            "has_active_asks": False,
            "ask_depth_usd": 0.0,
        }
        # 8h TTE (> 4h legacy, <= 12h new window) with $180 free cash / $209 NAV
        bud_b1 = compute_sll_and_carry_gatling_budget(
            fake_h,
            legacy_budget=40.0,
            collat_f=180.0,
            cur_exp=29.0,
            box_type="SINGLE_LEG_MAKER_LOCK",
            sleeve_src="BOND1_UMA_RESOLUTION_CARRY",
            own_grad=True,
            rb_cfg=rb,
            rem_tte_sec=8.0 * 3600.0,
            cap_usd=45.0,
            candidate_box=cand,
            has_active_asks=False,
            ask_depth_usd=0.0,
        )
        # Should lift well above the old $10.35 (0.33 * D-007) ceiling while staying <= 15% D-007 ($31.35)
        self.assertGreater(bud_b1, 18.0, f"Expected widened 12h BOND1 clip > $18, got {bud_b1}")
        self.assertLessEqual(bud_b1, round(209.0 * 0.15, 2) + 1e-6)

        # MKR_LOCK1 in compute_sll_entry_budget also honors liquid zero-ask lift when idle cash is abundant
        fake_h._is_v5_unleashed_active = lambda: True
        bud_mkr, _, _ = compute_sll_entry_budget(
            fake_h,
            sleeve_src="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            mid_a="999111",
            collat=209.0,
            own_mkr_grad=True,
            enforce_b1_v53=True,
            b1_gov=rb,
            rcfg_sll={"d1_box_max_budget_usd": 120.0},
            gsn_s=GLOBAL_GOVERNANCE_MANAGER.snapshot,
            rem_tte_sec=8.0 * 3600.0,
            now_ts=1796000000.0,
            candidate_box=cand,
            has_active_asks=False,
            ask_depth_usd=0.0,
        )
        self.assertGreater(bud_mkr, 18.0, f"Expected MKR_LOCK1 liquid zero-ask lift > $18, got {bud_mkr}")
        self.assertLessEqual(bud_mkr, round(209.0 * 0.15, 2) + 1e-6)

    def test_04_owner_approved_r1_caps_and_permission_gate_pass(self) -> None:
        from src.paa_os.permissions import PermissionGate
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            HotReloadConfigManager,
        )
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            compute_sll_and_carry_gatling_budget,
        )

        cfg_p = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
        cfg = json.loads(cfg_p.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertAlmostEqual(float(rb["r1_max_nav_pct"]), 0.058, places=6)
        self.assertAlmostEqual(float(rb["b2_canary_clip_cap_usd"]), 12.0, places=6)
        self.assertAlmostEqual(float(rb["sp2_canary_clip_cap_usd"]), 12.0, places=6)
        self.assertAlmostEqual(float(rb["r1_max_open_risk_usd"]), 60.0, places=6)
        self.assertAlmostEqual(float(rb["r1_max_daily_loss_usd"]), 10.0, places=6)
        self.assertAlmostEqual(float(rb["r1_max_daily_gross_loss_usd"]), 15.0, places=6)
        # Paused engines stay strictly paused
        self.assertFalse(bool(rb["enable_v8_lp_2a_cover_floor_complete_set"]))
        self.assertFalse(bool(rb["enable_s2_twap_lock_live"]))
        self.assertFalse(bool(rb["enable_domain_b_rebate_maker_live"]))

        # Safe fallback defaults remain untouched
        self.assertAlmostEqual(float(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["r1_max_nav_pct"]), 0.03, places=6)

        # HotReloadConfigManager validates the updated config cleanly
        mgr = HotReloadConfigManager(config_path=cfg_p, poll_interval_sec=0.0)
        self.assertAlmostEqual(float(mgr.snapshot["riskless_boxes"]["r1_max_nav_pct"]), 0.058, places=6)

        # Live config enforces Owner-authorized Turbo Pre-Trade Scenario Wall ($12.00 / 6.5% NAV -> $12.00 at $209 NAV)
        fake_h = types.SimpleNamespace(enforce_gatling_sizing=True, active_positions={}, pending_entry_intents={}, closed_positions=[])
        b2_bud = compute_sll_and_carry_gatling_budget(
            fake_h, 40.0, 203.21, 5.79, "SINGLE_LEG_MAKER_LOCK", "B2_BARRIER_NO_LOCK", True, rb, rem_tte_sec=1800.0, cap_usd=45.0
        )
        sp2_bud = compute_sll_and_carry_gatling_budget(
            fake_h, 40.0, 203.21, 5.79, "SINGLE_LEG_MAKER_LOCK", "SP2_NBA_ENDGAME_LOCK", True, rb, rem_tte_sec=180.0, cap_usd=45.0
        )
        self.assertAlmostEqual(b2_bud, 12.0, places=2)
        self.assertAlmostEqual(sp2_bud, 12.0, places=2)

        # With Scenario Wall overrides disabled (0.0), legacy PCL-059 Phase 2 / PCL-062 $12.00 cap applies at $209 NAV
        rb_no_wall = {
            **rb,
            "non_r0_max_per_factor_direction_usd": 0.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.0,
            "non_r0_max_total_open_exposure_usd": 0.0,
            "non_r0_max_total_open_exposure_nav_pct": 0.0,
        }
        b2_bud_legacy = compute_sll_and_carry_gatling_budget(
            fake_h, 40.0, 203.21, 5.79, "SINGLE_LEG_MAKER_LOCK", "B2_BARRIER_NO_LOCK", True, rb_no_wall, rem_tte_sec=1800.0, cap_usd=45.0
        )
        sp2_bud_legacy = compute_sll_and_carry_gatling_budget(
            fake_h, 40.0, 203.21, 5.79, "SINGLE_LEG_MAKER_LOCK", "SP2_NBA_ENDGAME_LOCK", True, rb_no_wall, rem_tte_sec=180.0, cap_usd=45.0
        )
        self.assertAlmostEqual(b2_bud_legacy, 12.0, places=2)
        self.assertAlmostEqual(sp2_bud_legacy, 12.0, places=2)

        # PermissionGate passes with zero violations
        baseline_cfg = json.loads(json.dumps(cfg))
        baseline_cfg["riskless_boxes"]["r1_max_nav_pct"] = 0.03
        baseline_cfg["riskless_boxes"]["b2_canary_clip_cap_usd"] = 7.5
        baseline_cfg["riskless_boxes"]["sp2_canary_clip_cap_usd"] = 7.5
        baseline_cfg["riskless_boxes"]["r1_max_open_risk_usd"] = 30.0
        baseline_cfg["riskless_boxes"]["r1_max_daily_loss_usd"] = 7.5
        baseline_cfg["riskless_boxes"]["r1_max_daily_gross_loss_usd"] = 12.0
        gate = PermissionGate()
        ok_diff, viols = gate.inspect_candidate_diff(
            changed_files=[
                "config/polymarket_strategy_and_risk.json",
                "src/polymarket_research/holistic_strategy_governance.py",
                "src/polymarket_research/riskless_protocol_v2_expansion.py",
                "src/polymarket_research/riskless_machine_gun_engine.py",
                "scripts/polymarket_daily_projections.py",
            ],
            diff_text="+r1_max_nav_pct: 0.048\n+sll_liquid_zero_ask_max_tte_sec: 43200.0\n",
            baseline_cfg=baseline_cfg,
            candidate_cfg=cfg,
        )
        self.assertTrue(ok_diff, f"PermissionGate rejected PCL-040: {viols}")

    def test_05_projections_reflect_r1_caps_and_active_fleet_baseline(self) -> None:
        from scripts.polymarket_daily_projections import simulate_single_day_net_pnl

        base_gates = {
            "enforce_without_empirical": True,
            "s2_twap_live_enabled": False,
            "reward_carry_live_enabled": False,
            "pre_split_gun_live_enabled": False,
            "cross_venue_live_enabled": False,
            "nr3_atomic_live_enabled": True,
            "guarded_r1_live_enabled": True,
            "r1_max_nav_pct": 0.03,
            "b2_canary_clip_cap_usd": 7.5,
            "sp2_canary_clip_cap_usd": 7.5,
            "r1_max_open_risk_usd": 30.0,
            "sll_liquid_zero_ask_max_tte_sec": 14400.0,
            "c1_passive_maker_first_enabled": False,
            "xm_passive_maker_canary_enabled": False,
        }
        new_gates = dict(
            base_gates,
            r1_max_nav_pct=0.048,
            b2_canary_clip_cap_usd=10.0,
            sp2_canary_clip_cap_usd=12.0,
            r1_max_open_risk_usd=45.0,
            sll_liquid_zero_ask_max_tte_sec=43200.0,
            c1_passive_maker_first_enabled=True,
            xm_passive_maker_canary_enabled=True,
        )
        fm = {
            "has_empirical_evidence": True,
            "observed_deployed_ratio": 0.17,
            "w72h_daily_turnover_ratio": 0.70,
            "maker_posted": 17000,
            "maker_filled": 205,
            "taker_evaluated": 1180,
            "taker_executed": 22,
            "ws_watch_tokens": 1300,
            "ws_snipe_emitted": 1,
        }
        tot_old, bd_old, _ = simulate_single_day_net_pnl(
            1, 209.0, "P50_BASE_FINLAND", riskless_only=True, live_config_gates=base_gates, live_funnel_metrics=fm
        )
        tot_new, bd_new, _ = simulate_single_day_net_pnl(
            1, 209.0, "P50_BASE_FINLAND", riskless_only=True, live_config_gates=new_gates, live_funnel_metrics=fm
        )
        self.assertGreater(bd_new["S2_rtds_twap_and_clinch_locks"], bd_old["S2_rtds_twap_and_clinch_locks"])
        self.assertGreater(bd_new["BOND1_and_BOND2_uma_resolution_carry"], bd_old["BOND1_and_BOND2_uma_resolution_carry"])
        self.assertGreater(bd_new["V3_zero_loss_math_and_c1_merge_boxes"], bd_old["V3_zero_loss_math_and_c1_merge_boxes"])
        self.assertGreater(tot_new, tot_old)


if __name__ == "__main__":
    unittest.main()
