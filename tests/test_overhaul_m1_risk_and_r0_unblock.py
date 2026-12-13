"""
Milestone 1 Acceptance Tests (`@m1-risk-and-r0-unblock`):
  1. `PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg) == (True, [])`,
     exact key parity, all `lock_false_k` flags preserved, ruin floors preserved,
     `d1_max_box_cost_net == 0.985`, `growth_max_lockup_hours <= 96.0`, and `_deep_merge_validated`
     bounds/bool rejection across all new M1/M2/M3 shared contract keys.
  2. `D1_*` sleeves unblocked from `paused_riskless_sleeves`, `d1_reject_sequential_fok_live == True`,
     `d1_min_depth_mult_gate == 2.25`, `live_sleeve_reset_entry_ts["D1_SAME_ORACLE_DOMINANCE_BOX"] == 1796932800.0`,
     pre-reset Dec 1-2 losses ignored by `evaluate_d1_live_probation_status` while breaker remains armed
     for post-reset losses (`max_post_reset_losses=2`, `max_post_reset_net_loss_usd=3.0`).
  3. `passes_capital_velocity_hurdle()` unlocks `CAL1`/`COND1`/`SP3` deterministic zero-fee structures
     up to `cal_cond_max_lockup_hours = 120.0` at `>= 3.0 bps/hr` across SEED/HYPER_GROWTH/SCALE while
     rejecting `> 120.0h` and preserving `<= 48.0h` for non-deterministic carry sleeves.
  4. Leakage walls (`T2E`, `T9J`, `T4B`, `T4G`, `T5B`, `T5H`, `T2B` strictly deferred/excluded from live),
     active 7 Barbell + exact 12 canonical `R0_*` track IDs + overrides + `45%` NAV caps + tightened
     `$8/$14` daily & `$6/2` fast-fail breakers.
  5. Scenario Wall net-delta `CRYPTO_BETA` (`abs(up_usd - down_usd) <= $16.00`, `up_usd + down_usd <= $48.00`),
     paired `delta_neutral_pair=True`/`pair_group_id` exemption from single-direction beta caps while counting
     `abs(net_delta_ratio) * notional` on directional beta and `1.0x` against `mf_cap`/`tot_cap`, plus
     headroom parity.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
    passes_capital_velocity_hurdle,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    compute_pretrade_scenario_wall_headroom_usd,
    evaluate_d1_live_probation_status,
    evaluate_pretrade_correlated_scenario_wall,
    evaluate_r1_and_faml_daily_loss_breaker,
)


EXPECTED_16_R0_TRACKS = (
    "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
    "R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE",
    "R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX",
    "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX",
    "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX",
    "R0_06_UP_BARRIER_MONOTONICITY_BOX",
    "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX",
    "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
    "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX",
    "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX",
    "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
    "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
    "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
    "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX",
    "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX",
    "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX",
    "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
    "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
    "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
    "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
    "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
    "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
)

EXPECTED_8_BARBELL_TRACKS = (
    "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
    "T4C_MIDRANGE_DERIBIT_IV_SKEW",
    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
    "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
    "T3E_LIVE_METAR_WEATHER_LOCK",
    "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
    "T4B_STRIKE_LADDER_CONVEXITY_RV",
)

BLOCKED_LEAKAGE_TRACKS = (
    "T2E_EQUITY_COMMODITY_IV_NO",
    "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
    "T4G_ESPORTS_BO3_MATH_RV",
    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
    "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
    "T2B_SPORTS_SHARP_ANCHOR",
)


class TestOverhaulM1RiskAndR0Unblock(unittest.TestCase):
    def test_01_permission_gate_key_parity_and_deep_merge_validation(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        ok, viols = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok, f"PermissionGate rejected M1 config: {viols}")
        self.assertEqual(viols, [])

        # Exact key parity between DEFAULT_HOLISTIC_CONFIG and disk config
        for sec in ("directional", "riskless_boxes", "sizing_tiers", "shadow_governance", "risk_controller"):
            self.assertEqual(
                set(disk_cfg[sec].keys()),
                set(DEFAULT_HOLISTIC_CONFIG[sec].keys()),
                f"Key drift in section {sec}",
            )

        rb = disk_cfg["riskless_boxes"]
        # M2 & M3 shared contract exact values
        self.assertAlmostEqual(rb["d1_min_depth_mult_gate"], 2.25, places=4)
        self.assertIs(rb["d1_reject_sequential_fok_live"], True)
        self.assertAlmostEqual(rb["c1_parallel_fok_min_depth_mult"], 1.25, places=4)
        self.assertAlmostEqual(rb["c1_ws_live_min_net_edge_bps"], 15.0, places=4)
        self.assertAlmostEqual(rb["c1_parallel_fok_max_box_cost_net"], 0.9935, places=5)
        self.assertAlmostEqual(rb["barbell_net_delta_crypto_cap_usd"], 200.0, places=4)
        self.assertAlmostEqual(rb["barbell_net_delta_crypto_cap_nav_pct"], 0.16, places=4)
        self.assertAlmostEqual(rb["barbell_stop_loss_max_drawdown_pct"], 0.25, places=4)
        self.assertAlmostEqual(rb["barbell_stop_loss_min_bid_px"], 0.03, places=4)
        self.assertAlmostEqual(rb["barbell_stop_loss_min_bid_size"], 5.0, places=4)
        self.assertAlmostEqual(rb["cal_cond_max_lockup_hours"], 120.0, places=4)

        # Invariants & lock_false_k preserved
        self.assertIs(disk_cfg["directional"]["riskless_only_mode"], True)
        self.assertAlmostEqual(rb["d1_max_box_cost_net"], 0.985, places=5)
        self.assertLessEqual(float(rb["growth_max_lockup_hours"]), 96.0)
        self.assertLessEqual(float(rb["recovery_max_lockup_hours"]), 96.0)
        self.assertAlmostEqual(float(disk_cfg["risk_controller"]["riskless_hard_ruin_floor_usd"]), 30.0, places=2)
        self.assertAlmostEqual(float(disk_cfg["risk_controller"]["hard_ruin_floor_usd"]), 42.0, places=2)
        for lock_k in (
            "enable_v8_lp_2a_cover_floor_complete_set",
            "v8_lp_2a_allow_managed_loss_quoter",
            "enable_domain_b_rebate_maker_live",
            "enable_s2_twap_lock_live",
            "enable_s2_negrisk_presplit_yes_live",
        ):
            self.assertIs(rb[lock_k], False, f"lock_false_k broken for {lock_k}")

        # _deep_merge_validated raises ValueError on out-of-range / bool values cleanly
        for bad_k, bad_v in (
            ("d1_min_depth_mult_gate", True),
            ("barbell_net_delta_crypto_cap_usd", 9999.0),
            ("barbell_stop_loss_max_drawdown_pct", 0.99),
            ("barbell_stop_loss_min_bid_px", 0.001),
            ("barbell_stop_loss_min_bid_size", 0.1),
            ("cal_cond_max_lockup_hours", 1000.0),
        ):
            with self.assertRaises(ValueError, msg=f"{bad_k}={bad_v} should raise ValueError"):
                _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": {bad_k: bad_v}})

        merged_bool = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": {"d1_reject_sequential_fok_live": False}})
        self.assertIs(merged_bool["riskless_boxes"]["d1_reject_sequential_fok_live"], False)

    def test_02_d1_unblock_and_probation_watermark_reset_remains_armed(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = disk_cfg["riskless_boxes"]
        paused = set(rb["paused_riskless_sleeves"])
        for sl in ("D1_SAME_ORACLE_DOMINANCE_BOX", "D1_QUIET_BOOK_BOX", "D1_4H_DOMINANCE_BOX"):
            self.assertNotIn(sl, paused)
        self.assertAlmostEqual(float(rb["live_sleeve_reset_entry_ts"]["D1_SAME_ORACLE_DOMINANCE_BOX"]), 1797170000.0, places=1)
        self.assertEqual(int(rb["d1_probation_max_post_reset_losses"]), 1)
        self.assertAlmostEqual(float(rb["d1_probation_max_post_reset_net_loss_usd"]), 2.0, places=2)

        # Pre-reset losses (< 1797170000.0) MUST NOT trip the reset probation breaker
        now_post = 1797173600.0
        harv = SimpleNamespace(
            closed_positions=[
                {
                    "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "asset": "BTC",
                    "entry_ts": 1796100000.0,
                    "exit_ts": 1796103600.0,
                    "notional_usd": 10.0,
                    "net_pnl_usd": -1.40,
                    "won": False,
                },
                {
                    "sleeve": "D1_QUIET_BOOK_BOX",
                    "asset": "ETH",
                    "entry_ts": 1796150000.0,
                    "exit_ts": 1796153600.0,
                    "notional_usd": 10.0,
                    "net_pnl_usd": -1.80,
                    "won": False,
                },
            ]
        )
        st_pre = evaluate_d1_live_probation_status(harv, rb, now_ts=now_post)
        self.assertFalse(st_pre["tripped"])
        self.assertEqual(st_pre["post_reset_losses"], 0)

        # Post-reset losses (>= 1797170000.0) trip strictly at POL-29 limit (1 loss / -$2.00 net DD)
        harv_post = SimpleNamespace(
            closed_positions=[
                *harv.closed_positions,
                {
                    "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "asset": "BTC",
                    "entry_ts": 1797170200.0,
                    "exit_ts": 1797171000.0,
                    "notional_usd": 10.0,
                    "net_pnl_usd": -1.60,
                    "won": False,
                },
                {
                    "sleeve": "D1_4H_DOMINANCE_BOX",
                    "asset": "SOL",
                    "entry_ts": 1797171500.0,
                    "exit_ts": 1797172000.0,
                    "notional_usd": 10.0,
                    "net_pnl_usd": -1.55,
                    "won": False,
                },
            ]
        )
        st_post = evaluate_d1_live_probation_status(harv_post, rb, now_ts=now_post)
        self.assertTrue(st_post["tripped"])
        self.assertEqual(st_post["post_reset_losses"], 2)
        self.assertLessEqual(st_post["post_reset_net_pnl_usd"], -3.0)

    def test_03_cal_cond_sp3_velocity_hurdle_120h_unlock_and_seed_floor(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        for sl in (
            "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
            "COND1_MACRO_PARTITION_BOX",
            "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
            "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX",
            "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
        ):
            # 110h lockup with 350 bps (cost 0.9650) -> 3.18 bps/hr >= 3.0 bps/hr -> ALLOWED even at SEED ($90)
            ok_110, rsn_110 = passes_capital_velocity_hurdle(
                box_type="CALENDAR_MONO",
                sleeve_src=sl,
                collat_usd=90.0,
                rem_tte_sec=110.0 * 3600.0,
                box_cost_net=0.9650,
                cfg=disk_cfg,
            )
            self.assertTrue(ok_110, f"{sl} rejected at 110h/350bps: {rsn_110}")

            # 125h lockup (> 120.0h cal_cond_max_lockup_hours) -> REJECTED
            ok_125, rsn_125 = passes_capital_velocity_hurdle(
                box_type="CALENDAR_MONO",
                sleeve_src=sl,
                collat_usd=210.0,
                rem_tte_sec=125.0 * 3600.0,
                box_cost_net=0.9500,
                cfg=disk_cfg,
            )
            self.assertFalse(ok_125)
            self.assertIn("LOW_CAPITAL_VELOCITY_LONG_TTE", rsn_125)

        # Non-deterministic carry sleeve at SEED stays strictly capped at 24h (seed_max_lockup_hours)
        ok_carry, rsn_carry = passes_capital_velocity_hurdle(
            box_type="SINGLE_LEG_LOCK",
            sleeve_src="BOND1_UMA_RESOLUTION_CARRY",
            collat_usd=90.0,
            rem_tte_sec=36.0 * 3600.0,
            box_cost_net=0.9600,
            cfg=disk_cfg,
        )
        self.assertFalse(ok_carry)
        self.assertIn("LOW_CAPITAL_VELOCITY_LONG_TTE", rsn_carry)

    def test_04_leakage_walls_12_canonical_r0_tracks_and_tightened_caps(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = disk_cfg["riskless_boxes"]
        # PCL-153/PCL-156 (v11.0 Dual-Bucket Positive-CLV): 3 Deribit-IV Positive-CLV tracks active; T4I paused to shadow
        expected_v11_tracks = [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
        ]
        self.assertFalse(rb["single_leg_post_clinch_only_mode"])
        self.assertTrue(rb["enable_barbell_graduated_live"])
        self.assertEqual(rb["barbell_graduated_tracks"], expected_v11_tracks)
        self.assertEqual(rb["graduated_wave1_allowed_barbell_tracks"], expected_v11_tracks)
        self.assertTrue(set(BLOCKED_LEAKAGE_TRACKS).issubset(set(rb["wave2_deferred_barbell_tracks"])))
        self.assertIn("T4B_STRIKE_LADDER_CONVEXITY_RV", rb["wave2_deferred_barbell_tracks"])
        self.assertIn("T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV", rb["wave2_deferred_barbell_tracks"])

        for bad in (*BLOCKED_LEAKAGE_TRACKS, "T4B_STRIKE_LADDER_CONVEXITY_RV", "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV"):
            self.assertNotIn(bad, rb["barbell_graduated_tracks"])
            self.assertNotIn(bad, rb["graduated_wave1_allowed_barbell_tracks"])
            self.assertNotIn(bad, rb["barbell_track_nav_pct_overrides"])
            self.assertNotIn(bad, rb["graduated_kelly_min_nav_pct_overrides"])

        ov = rb["barbell_track_nav_pct_overrides"]
        min_ov = rb["graduated_kelly_min_nav_pct_overrides"]
        self.assertAlmostEqual(float(ov["DELTA_NEUTRAL_CRYPTO_SMILE_PAIR"]), 0.10, places=4)
        self.assertAlmostEqual(float(ov["T4C_MIDRANGE_DERIBIT_IV_SKEW"]), 0.09, places=4)
        self.assertAlmostEqual(float(ov["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]), 0.075, places=4)
        self.assertIs(rb["barbell_t4b_maker_only_live"], True)
        tier3_35 = {
            "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
            "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
        }
        tier1_15 = {
            "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX",
            "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX",
            "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX",
            "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
            "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
        }
        for r0_tid in EXPECTED_16_R0_TRACKS:
            exp_cap = 0.35 if r0_tid in tier3_35 else (0.15 if r0_tid in tier1_15 else 0.25)
            exp_min = 0.12 if r0_tid in tier3_35 else (0.08 if r0_tid in tier1_15 else 0.10)
            self.assertAlmostEqual(float(ov[r0_tid]), exp_cap, places=4)
            self.assertAlmostEqual(float(min_ov[r0_tid]), exp_min, places=4)

        self.assertAlmostEqual(rb["barbell_max_open_nav_pct"], 0.45, places=4)
        self.assertAlmostEqual(rb["non_r0_max_total_open_exposure_nav_pct"], 0.45, places=4)
        self.assertAlmostEqual(rb["non_r0_max_per_factor_direction_usd"], 200.0, places=2)
        self.assertAlmostEqual(rb["non_r0_max_per_macro_factor_usd"], 500.0, places=2)
        self.assertAlmostEqual(rb["non_r0_max_per_macro_factor_nav_pct"], 0.45, places=4)
        self.assertAlmostEqual(rb["barbell_net_delta_crypto_cap_usd"], 200.0, places=2)
        self.assertAlmostEqual(rb["barbell_net_delta_crypto_cap_nav_pct"], 0.16, places=4)
        self.assertAlmostEqual(rb["barbell_crypto_convex_max_tte_days"], 1.5, places=2)
        self.assertAlmostEqual(rb["barbell_t2c_max_tte_days"], 3.5, places=2)
        self.assertAlmostEqual(rb["graduated_tournament_daily_net_loss_usd"], 6.0, places=2)
        self.assertAlmostEqual(rb["graduated_tournament_daily_gross_loss_usd"], 9.6, places=2)
        self.assertAlmostEqual(rb["graduated_track_fast_fail_max_drawdown_usd"], 6.0, places=2)
        self.assertEqual(int(rb["graduated_track_fast_fail_max_consecutive_losses"]), 3)

    def test_05_scenario_wall_crypto_net_delta_and_delta_neutral_pair_exemption(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = dict(disk_cfg["riskless_boxes"])
        # Open $14 UP + $14 DOWN crypto positions -> net delta = $0, gross macro = $28
        harv_balanced = SimpleNamespace(
            total_account_equity=250.0,
            live_bankroll=250.0,
            closed_positions_history=[],
            active_positions={
                "p_up": {"sleeve": "BARBELL_T4C_MIDRANGE_SKEW", "side": "YES", "asset": "BTC", "title": "Will BTC hit $110k (HIGH)?", "notional_usd": 14.0},
                "p_dn": {"sleeve": "BARBELL_T4C_MIDRANGE_SKEW", "side": "YES", "asset": "ETH", "title": "Will ETH dip to $2800 (LOW)?", "notional_usd": 14.0},
            },
            pending_entry_intents={},
        )
        cand_sol_up = {"side": "YES", "asset": "SOL", "title": "Will SOL hit $200 (HIGH)?"}
        # At $250 NAV, 16% crypto net-delta cap = $40.00, 45% macro cap = $112.50:
        # Adding $36 UP -> net delta |50 - 14| = $36 <= $40 cap AND gross 64 <= $112.50 macro cap -> ALLOWED
        veto_bal = evaluate_pretrade_correlated_scenario_wall(
            harv_balanced,
            rb,
            sleeve="BARBELL_T4C_MIDRANGE_SKEW",
            candidate_box=cand_sol_up,
            candidate_notional_usd=36.0,
            barrier_asset="SOL",
            barrier_direction="UP",
        )
        self.assertIsNone(veto_bal)

        # Adding $42 UP -> net delta |56 - 14| = $42 > $40 cap -> BLOCKED by CRYPTO_BETA:UP
        veto_unbal = evaluate_pretrade_correlated_scenario_wall(
            harv_balanced,
            rb,
            sleeve="BARBELL_T4C_MIDRANGE_SKEW",
            candidate_box=cand_sol_up,
            candidate_notional_usd=42.0,
            barrier_asset="SOL",
            barrier_direction="UP",
        )
        self.assertIsNotNone(veto_unbal)
        self.assertIn("SCENARIO_WALL_CRYPTO_NET_DELTA_CAP:CRYPTO_BETA:UP", str(veto_unbal))

        # Paired delta_neutral_pair=True legs count abs(net_delta_ratio) on directional beta and 1.0x on macro factor
        harv_paired = SimpleNamespace(
            total_account_equity=250.0,
            live_bankroll=250.0,
            closed_positions_history=[],
            active_positions={
                "dn1": {
                    "sleeve": "BARBELL_DN_SMILE",
                    "asset": "BTC",
                    "title": "Will BTC hit $115k (HIGH)?",
                    "notional_usd": 18.0,
                    "delta_neutral_pair": True,
                    "pair_group_id": "SMILE_BTC_01",
                    "pair_partner_market_id": "m_eth_1",
                    "net_delta_ratio": 0.10,  # 1.80 effective beta weight
                },
                "dn2": {
                    "sleeve": "BARBELL_DN_SMILE",
                    "asset": "ETH",
                    "title": "Will ETH hit $4200 (HIGH)?",
                    "notional_usd": 18.0,
                    "delta_neutral_pair": True,
                    "pair_group_id": "SMILE_BTC_01",
                    "pair_partner_market_id": "m_btc_1",
                    "net_delta_ratio": 0.10,  # 1.80 effective beta weight -> 3.60 total directional beta
                },
            },
            pending_entry_intents={},
        )
        # Candidate paired leg $10 (ratio 0.10 -> $1.00 beta -> total $4.60 <= $16; gross 36+10=$46 <= $48) -> ALLOWED!
        cand_pair = {
            "sleeve": "BARBELL_DN_SMILE",
            "asset": "BTC",
            "direction": "UP",
            "delta_neutral_pair": True,
            "pair_group_id": "SMILE_BTC_02",
            "pair_partner_market_id": "m_btc_2b",
            "net_delta_ratio": 0.10,
        }
        veto_pair_ok = evaluate_pretrade_correlated_scenario_wall(
            harv_paired,
            rb,
            sleeve="BARBELL_DN_SMILE",
            candidate_box=cand_pair,
            candidate_notional_usd=10.0,
            barrier_asset="BTC",
            barrier_direction="UP",
        )
        self.assertIsNone(veto_pair_ok)

        # Headroom matches macro cap remaining ($112.50 - $36 = $76.50), NOT directional beta cap!
        hr = compute_pretrade_scenario_wall_headroom_usd(
            harv_paired,
            rb,
            sleeve="BARBELL_DN_SMILE",
            candidate_box=cand_pair,
            barrier_asset="BTC",
            barrier_direction="UP",
        )
        self.assertAlmostEqual(float(hr), 76.5, places=2)

        # $80 candidate breaches $112.50 macro factor cap ($36 + $80 = $116 > $112.50) -> BLOCKED even when delta-neutral
        veto_macro = evaluate_pretrade_correlated_scenario_wall(
            harv_paired,
            rb,
            sleeve="BARBELL_DN_SMILE",
            candidate_box=cand_pair,
            candidate_notional_usd=80.0,
            barrier_asset="BTC",
            barrier_direction="UP",
        )
        self.assertIsNotNone(veto_macro)
        self.assertIn("SCENARIO_WALL_MACRO_FACTOR_CAP:CRYPTO_BETA", str(veto_macro))

        # Verify evaluate_r1_and_faml_daily_loss_breaker enforces the same net-delta wall cleanly
        # Note: B2 bets NO on barrier_direction -> barrier_direction="DOWN" produces UP crypto beta exposure
        veto_r1 = evaluate_r1_and_faml_daily_loss_breaker(
            harv_balanced,
            {**rb, "r1_max_open_risk_usd": 120.0, "b2_max_per_asset_direction_usd": 50.0, "b2_max_same_direction_crypto_usd": 80.0},
            sleeve="B2_BARRIER_NO_LOCK",
            candidate_notional_usd=42.0,
            barrier_asset="SOL",
            barrier_direction="DOWN",
        )
        self.assertIsNotNone(veto_r1)
        self.assertIn("SCENARIO_WALL_CRYPTO_NET_DELTA_CAP:CRYPTO_BETA:UP", str(veto_r1))

    def test_06_zero_crlf_across_all_m1_files(self) -> None:
        m1_files = (
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "src/polymarket_research/holistic_strategy_governance.py",
            "tests/test_overhaul_m1_risk_and_r0_unblock.py",
            "tests/test_pcl049_d1_pause_ring_cache_and_legout_ban.py",
            "tests/test_pcl062_r0_leaks_phase2_sp2_tradfi_b2.py",
            "tests/test_pcl063_anti_wipeout_relayer_key_and_a8_lp.py",
            "tests/test_pcl102_profit_accelerator_kelly_breaker_runner_and_canaries.py",
            "tests/test_pcl106_high_sharpe_scaleback_and_salvage_delayed_reconcile.py",
            "tests/test_r1_r2_graduated_bridge_and_scenario_wall.py",
            "tests/test_turbo_early_tp_t2b_spreads_and_config.py",
            "tests/test_dominus_profit_orchestrator.py",
            "tests/test_v66_max_profit_riskless_unlock.py",
        )
        for rel in m1_files:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")


if __name__ == "__main__":
    unittest.main()
