"""
Regression suite for v8.3 RISKLESS MACHINE GUN Phase 2 governance, Stage C velocity,
D-005 zero-loss sleeve invariants, PermissionGate envelope parity, and CRLF hygiene.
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
from pathlib import Path
import time
import types
import unittest

from audit_losing_trades import ALWAYS_QUARANTINED_LIVE_SLEEVES
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
    get_unleashed_v5_tier_profile,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    POST_CLINCH_SINGLE_LEG_SLEEVES,
    PURE_RISKLESS_BLOCKED_SLEEVES,
    check_strict_pure_riskless_candidate_gate,
    find_recyclable_zero_loss_open_carries,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CFG_PATH = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"


class _MockLiveHarvester:
    def __init__(self, equity: float = 263.94, rb_cfg: dict | None = None) -> None:
        self.dry_run = False
        self.enforce_pure_riskless_mode = True
        self._last_known_equity = equity
        self.active_positions: dict = {}
        self.resting_maker_intents: dict = {}
        self.rb_cfg = dict(rb_cfg or {})
        self.executor = None


class TestV83RisklessMachineGunGovernance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.live_cfg = json.loads(CFG_PATH.read_text(encoding="utf-8"))

    def test_01_all_machine_gun_config_keys_present_and_survive_deep_merge(self) -> None:
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, self.live_cfg)
        self.assertTrue(8 <= int(merged["sizing_tiers"]["max_total_slots"]) <= 40)

        rb = merged["riskless_boxes"]
        numeric_bounds = {
            "bond1_buried_cancel_sec": (3.0, 120.0),
            "max_concurrent_riskless_boxes": (4.0, 36.0),
            "growth_min_bps_per_hour": (1.0, 25.0),
            "bond1_free_cash_pct_scale": (0.50, 0.96),
            "bond1_per_market_cap_usd_growth": (20.0, 250.0),
            "c1_ws_live_min_net_edge_bps": (10.0, 80.0),
            "c1_parallel_fok_min_depth_mult": (1.10, 5.0),
            "bond1_fast_clinch_zerofee_max_bid_px": (0.990, 0.999),
            "sll_dead_book_max_hold_sec": (5.0, 300.0),
            "sll_sticky_rank1_active_min_hold_sec": (15.0, 900.0),
            "bond1_fast_rotate_extra_repegs": (0.0, 20.0),
            "carry_recycle_min_challenger_edge_bps": (20.0, 500.0),
            "carry_recycle_max_victim_bps_hr": (5.0, 250.0),
            "carry_recycle_min_velocity_mult": (1.2, 10.0),
            "carry_recycle_min_bps_hr_delta": (10.0, 500.0),
        }
        for key, (lo, hi) in numeric_bounds.items():
            self.assertIn(key, DEFAULT_HOLISTIC_CONFIG["riskless_boxes"], f"Missing default key: {key}")
            val = float(rb[key])
            self.assertTrue(lo <= val <= hi, f"{key}={val} outside [{lo}, {hi}]")
        for bool_key in ("scale_scarcity_topup_enabled", "bond1_fast_clinch_zerofee_taker_sweep"):
            self.assertIn(bool_key, DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
            self.assertIsInstance(rb[bool_key], bool, bool_key)

    def test_02_pinned_safety_and_v8_lp_keys_preserved(self) -> None:
        rb = self.live_cfg["riskless_boxes"]
        self.assertTrue(bool(self.live_cfg["directional"]["riskless_only_mode"]))
        for false_flag in (
            "enable_pre_split_overround_gun",
            "enable_two_leg_maker_anchor_boxes",
            "allow_nr0_multileg_dynamic_unpause",
            "enable_d1_rebate_maker_canary",
            "enable_nr3_synthetic_overround",
            "enable_cross_condition_complement_merge",
            "enable_wprune1_weather_maker_live",
        ):
            self.assertIs(rb[false_flag], False, false_flag)
        self.assertIsInstance(rb["enable_v8_ws_flash_split_overround"], bool)
        self.assertTrue(1.0 <= float(rb.get("v8_ws_flash_split_max_clip_usd", 15.0)) <= 25.0)
        self.assertIsInstance(rb["enable_s2_twap_lock_live"], bool)
        if rb["enable_s2_twap_lock_live"]:
            self.assertIs(rb.get("enable_guarded_r1_canaries_live"), True)
        self.assertTrue(0.01 <= float(rb["s2_max_candle_nav_pct"]) <= 0.05)

        self.assertTrue(5.0 <= float(rb["bond1_maker_fanout_clip_usd_seed"]) <= 25.0)
        self.assertIsInstance(rb["bond1_maker_scale_fanout_enabled"], bool)
        self.assertTrue(6 <= int(rb["sll_maker_max_concurrent_slots"]) <= 32)
        self.assertTrue(0.985 <= float(rb["bond1_max_resting_bid_px"]) <= 0.998)
        self.assertTrue(1 <= int(rb["v8_lp_2a_max_concurrent_slots"]) <= 8)
        self.assertTrue(0.05 <= float(rb["v8_lp_2a_max_nav_pct"]) <= 0.35)
        self.assertTrue(0.0005 <= float(rb["v8_lp_2a_min_unwind_floor_per_share"]) <= 0.01)
        self.assertTrue(1.0 <= float(rb["v8_lp_2a_max_tte_days"]) <= 365.0)
        self.assertTrue(5.0 <= float(rb["synth_split_min_savings_bps"]) <= 50.0)
        self.assertTrue(2 <= int(rb["synth_split_min_relayer_quota_headroom"]) <= 25)
        self.assertTrue(1.2 <= float(rb["synth_split_min_opp_depth_mult"]) <= 5.0)
        self.assertTrue(1.0 <= float(rb["synth_split_confirm_timeout_sec"]) <= 15.0)
        self.assertTrue(10.0 <= float(rb["ft_funnel_persist_interval_sec"]) <= 300.0)
        self.assertTrue(2.0 <= float(rb["seed_max_lockup_hours"]) <= 72.0)
        self.assertTrue(1.0 <= float(rb["seed_min_bps_per_hour"]) <= 30.0)

    def test_03_deep_merge_validation_bounds_reject_out_of_range(self) -> None:
        bad_cases = [
            ("sizing_tiers", "max_total_slots", 99),
            ("riskless_boxes", "bond1_fast_clinch_zerofee_max_bid_px", 0.9995),
            ("riskless_boxes", "sll_dead_book_max_hold_sec", 2.0),
            ("riskless_boxes", "sll_sticky_rank1_active_min_hold_sec", 5.0),
            ("riskless_boxes", "bond1_fast_rotate_extra_repegs", 99),
            ("riskless_boxes", "carry_recycle_min_challenger_edge_bps", 5.0),
            ("riskless_boxes", "carry_recycle_max_victim_bps_hr", 500.0),
            ("riskless_boxes", "carry_recycle_min_velocity_mult", 1.0),
            ("riskless_boxes", "carry_recycle_min_bps_hr_delta", 2.0),
        ]
        for sec, key, val in bad_cases:
            cand = copy.deepcopy(self.live_cfg)
            cand[sec][key] = val
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {sec}.{key}={val}"):
                _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, cand)

    def test_04_scale_and_institutional_tier_profiles_unlock_120_cap_and_90pct_cash(self) -> None:
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, self.live_cfg)
        rb = merged["riskless_boxes"]
        scale_prof = get_unleashed_v5_tier_profile(263.94, high_water_mark_equity=263.94, cfg=merged)
        self.assertEqual(scale_prof["tier"], "SCALE")
        self.assertAlmostEqual(float(scale_prof["bond1_per_market_cap_usd"]), float(rb["bond1_per_market_cap_usd_growth"]), places=2)
        self.assertAlmostEqual(float(scale_prof["min_bps_per_hour"]), float(rb["growth_min_bps_per_hour"]), places=2)

        inst_prof = get_unleashed_v5_tier_profile(1200.0, high_water_mark_equity=1200.0, cfg=merged)
        self.assertEqual(inst_prof["tier"], "INSTITUTIONAL")
        self.assertAlmostEqual(float(inst_prof["bond1_free_cash_pct"]), float(rb["bond1_free_cash_pct_scale"]), places=4)

    def test_05_d005_quarantines_and_metar_scoping(self) -> None:
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, self.live_cfg)
        rb = merged["riskless_boxes"]
        harv = _MockLiveHarvester(equity=263.94, rb_cfg=rb)

        for sl in (
            "W1_SOLAR_PEAK_LOCK",
            "GAS1_AAA_GASOLINE_LOCK",
            "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",
        ):
            self.assertIn(sl, PURE_RISKLESS_BLOCKED_SLEEVES)
            self.assertNotIn(sl, POST_CLINCH_SINGLE_LEG_SLEEVES)
            self.assertIn(sl, ALWAYS_QUARANTINED_LIVE_SLEEVES)
            veto = check_strict_pure_riskless_candidate_gate(
                harv,
                {"box_type": "SINGLE_LEG_LOCK", "sleeve_source": sl, "p_model": 1.0, "rem_hours_count": 0},
                rb,
            )
            self.assertIsNotNone(veto, sl)

        # W_PRUNE1 requires dual_source_wu_metar_verified=True
        self.assertIn(
            "PURE_RISKLESS_WEATHER_SINGLE_SOURCE_PROXY_BLOCKED",
            str(
                check_strict_pure_riskless_candidate_gate(
                    harv,
                    {"box_type": "SINGLE_LEG_LOCK", "sleeve_source": "W_PRUNE1_DEAD_NO_BOND", "p_model": 1.0},
                    rb,
                )
            ),
        )
        self.assertIsNone(
            check_strict_pure_riskless_candidate_gate(
                harv,
                {
                    "box_type": "SINGLE_LEG_LOCK",
                    "sleeve_source": "W_PRUNE1_DEAD_NO_BOND",
                    "p_model": 1.0,
                    "dual_source_wu_metar_verified": True,
                },
                rb,
            )
        )

        # Non-weather R0 sleeve passes without dual_source_wu_metar_verified; SP2 guarded R1 is blocked under strict R0 (unless Owner-opted-in)
        self.assertIsNone(
            check_strict_pure_riskless_candidate_gate(
                harv,
                {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", "p_model": 1.0},
                rb,
            ),
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
        )
        rb_no_r1 = {**rb, "enable_guarded_r1_canaries_live": False}
        self.assertIsNotNone(
            check_strict_pure_riskless_candidate_gate(
                harv,
                {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 1.0},
                rb_no_r1,
            ),
            "SP2_NBA_ENDGAME_LOCK",
        )
        rb_strict_p = {**rb, "enable_guarded_r1_fillable_bands": False}
        self.assertIsNotNone(
            check_strict_pure_riskless_candidate_gate(
                harv,
                {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.995},
                rb_strict_p,
            ),
            "SP2_NBA_ENDGAME_LOCK below p>=0.9992 must be rejected when fillable R1 bands are disabled",
        )
        self.assertIsNotNone(
            check_strict_pure_riskless_candidate_gate(
                harv,
                {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.940},
                rb,
            ),
            "SP2_NBA_ENDGAME_LOCK below fillable R1 floor (0.965) must always be rejected",
        )

        # Synth-split / rollback-verified C1_SPLIT_AND_SELL_OVERROUND passes; unsplit CTF_OVERROUND still quarantined when flash split disabled
        rb_ovr_off = {**rb, "enable_v8_ws_flash_split_overround": False}
        self.assertEqual(
            check_strict_pure_riskless_candidate_gate(
                harv,
                {
                    "box_type": "CTF_OVERROUND",
                    "sleeve_source": "C1_SPLIT_AND_SELL_OVERROUND",
                    "opportunity_class": "CLASS_A",
                    "rule_verified": True,
                    "min_state_net_payoff_usd": 0.05,
                    "condition_id": "0x" + "71" * 32,
                    "yes_token_id": "70359121",
                    "no_token_id": "70359122",
                    "max_fillable_shares": 30.0,
                    "yes_bid": 0.53,
                    "no_bid": 0.50,
                    "disqualifiers": [],
                },
                rb_ovr_off,
            ),
            "PURE_RISKLESS_UNSPLIT_CTF_OVERROUND_QUARANTINED",
        )
        self.assertEqual(
            check_strict_pure_riskless_candidate_gate(
                harv,
                {
                    "box_type": "CTF_OVERROUND",
                    "sleeve_source": "C1_SPLIT_AND_SELL_OVERROUND",
                    "opportunity_class": "CLASS_A",
                    "is_mathematically_proven_arb": True,
                    "rule_verified": True,
                    "min_state_net_payoff_usd": 0.05,
                    "disqualifiers": [],
                    "leg_a_condition_id": "0xcid_c1",
                    "leg_b_condition_id": "0xcid_c1",
                    "leg_a_market_id": "mkt_c1",
                    "leg_b_market_id": "mkt_c1",
                    "leg_a_token_id": "tok_y_c1",
                    "leg_b_token_id": "tok_n_c1",
                },
                {"strict_pure_riskless_mode": True},
            ),
            "PURE_RISKLESS_UNSPLIT_CTF_OVERROUND_QUARANTINED",
        )
        base_c1_split = {
            "box_type": "CTF_OVERROUND",
            "sleeve_source": "C1_SPLIT_AND_SELL_OVERROUND",
            "opportunity_class": "CLASS_A",
            "is_mathematically_proven_arb": True,
            "rule_verified": True,
            "min_state_net_payoff_usd": 0.05,
            "disqualifiers": [],
            "leg_a_condition_id": "0xcid_c1",
            "leg_b_condition_id": "0xcid_c1",
            "leg_a_market_id": "mkt_c1",
            "leg_b_market_id": "mkt_c1",
            "leg_a_token_id": "tok_y_c1",
            "leg_b_token_id": "tok_n_c1",
        }
        self.assertIsNone(
            check_strict_pure_riskless_candidate_gate(
                harv,
                {**base_c1_split, "synth_split_routed": True},
                rb,
            )
        )
        self.assertIsNone(
            check_strict_pure_riskless_candidate_gate(
                harv,
                {**base_c1_split, "atomic_split_sell_rollback_verified": True},
                rb,
            )
        )

    def test_06_carry_recycle_reads_governance_hurdles_and_honors_overrides(self) -> None:
        now_u = time.time()
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, self.live_cfg)
        harv = _MockLiveHarvester(equity=263.94, rb_cfg=merged["riskless_boxes"])
        harv.active_positions = {
            "pos_slow_1": {
                "trade_id": "pos_slow_1",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "mkt_slow_1",
                "token_id": "tok_slow_1",
                "status": "POSITION_CONFIRMED",
                "is_single_leg_lock": True,
                "inventory_reconciled": True,
                "fee_rate_applied": 0.0,
                "remaining_shares": 10.0,
                "remaining_cost_basis": 9.95,
                "candle_expiry_ts": now_u + 18000.0,  # ~5h -> ~10 bps/hr
            }
        }
        book_fn = lambda _tok: {"bids": [{"price": "0.997", "size": "20"}], "asks": [{"price": "0.998", "size": "20"}]}

        # Challenger with 95 bps (0.9905 net cost), 0.25h -> ~380 bps/hr passes new 80 bps / 2.5x / +75 hurdle
        cands = find_recyclable_zero_loss_open_carries(
            harv,
            challenger_net_cost=0.9905,
            challenger_rem_tte_sec=900.0,
            book_lookup_fn=book_fn,
            now_ts=now_u,
        )
        self.assertEqual(len(cands), 1)

        # Explicit legacy tighter override still enforced
        cands_strict = find_recyclable_zero_loss_open_carries(
            harv,
            challenger_net_cost=0.9905,
            challenger_rem_tte_sec=900.0,
            min_challenger_edge_bps=200.0,
            book_lookup_fn=book_fn,
            now_ts=now_u,
        )
        self.assertEqual(cands_strict, [])

        # Harvester WITHOUT .rb_cfg must read live GLOBAL_GOVERNANCE_MANAGER.snapshot cleanly
        from unittest import mock
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        harv_no_rb = types.SimpleNamespace(
            dry_run=False,
            active_positions=dict(harv.active_positions),
            resting_maker_intents={},
            executor=None,
        )
        with mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER._snapshot["riskless_boxes"],
            {"carry_recycle_min_challenger_edge_bps": 123.0},
        ):
            self.assertEqual(
                find_recyclable_zero_loss_open_carries(
                    harv_no_rb,
                    challenger_net_cost=0.9905,  # 95 bps < 123 bps
                    challenger_rem_tte_sec=900.0,
                    book_lookup_fn=book_fn,
                    now_ts=now_u,
                ),
                [],
            )
            self.assertEqual(
                len(
                    find_recyclable_zero_loss_open_carries(
                        harv_no_rb,
                        challenger_net_cost=0.9860,  # 140 bps >= 123 bps
                        challenger_rem_tte_sec=900.0,
                        book_lookup_fn=book_fn,
                        now_ts=now_u,
                    )
                ),
                1,
            )

    def test_07_permission_gate_no_approvals_passes_and_zero_crlf_on_owned_files(self) -> None:
        gate = PermissionGate(approvals_dir=REPO_ROOT / "data" / "polymarket" / "paa" / "_nonexistent_empty_dir")
        baseline = copy.deepcopy(self.live_cfg)
        # Reconstruct baseline values before Phase 2 edits so PermissionGate proves zero escalation
        baseline["sizing_tiers"].pop("max_total_slots", None)
        rb_base = baseline["riskless_boxes"]
        rb_base["bond1_buried_cancel_sec"] = 90.0
        rb_base["max_concurrent_riskless_boxes"] = 10
        rb_base["growth_min_bps_per_hour"] = 6.0
        rb_base["c1_ws_live_min_net_edge_bps"] = 90.0
        rb_base["c1_parallel_fok_min_depth_mult"] = 3.0
        for new_k in (
            "bond1_free_cash_pct_scale",
            "bond1_per_market_cap_usd_growth",
            "scale_scarcity_topup_enabled",
            "bond1_fast_clinch_zerofee_max_bid_px",
            "bond1_fast_clinch_zerofee_taker_sweep",
            "sll_dead_book_max_hold_sec",
            "sll_sticky_rank1_active_min_hold_sec",
            "bond1_fast_rotate_extra_repegs",
            "carry_recycle_min_challenger_edge_bps",
            "carry_recycle_max_victim_bps_hr",
            "carry_recycle_min_velocity_mult",
            "carry_recycle_min_bps_hr_delta",
        ):
            rb_base.pop(new_k, None)

        ok, violations = gate.inspect_config_envelope(baseline, self.live_cfg)
        self.assertTrue(ok, f"PermissionGate rejected Phase 2 config: {violations}")
        self.assertEqual(violations, [])

        for rel in (
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/holistic_strategy_governance.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "audit_losing_trades.py",
            "tests/test_v83_riskless_machine_gun_governance.py",
            "tests/test_stage_c_zero_loss_velocity.py",
            "tests/test_priority0_live_leak_fixes.py",
        ):
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertEqual(raw.count(b"\r\n"), 0, f"CRLF detected in {rel}")


if __name__ == "__main__":
    unittest.main()
