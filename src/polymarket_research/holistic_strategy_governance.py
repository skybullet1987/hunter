"""
Holistic v5.0 Strategy Governance, Zero-Downtime Hot-Reload Configuration,
EV-Optimal Terminal TWAP Student-t(df=5) Exit Supervisor, Stop-Risk Kelly Sizing,
and Bankroll-Tiered Capital-Velocity Hurdles.
"""
from __future__ import annotations

import copy
import json
import logging
import math
import os
import signal
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

try:
    from src.polymarket_research.exact_twap_lock_engine import compute_unit_variance_student_t_cdf
except ImportError:  # pragma: no cover
    from exact_twap_lock_engine import compute_unit_variance_student_t_cdf  # type: ignore

logger = logging.getLogger("HolisticStrategyGovernance")

PIPELINE_ROOT = Path(__file__).resolve().parent.parent.parent
STRATEGY_CONFIG_PATH = Path(
    os.getenv("POLYMARKET_STRATEGY_CONFIG", str(PIPELINE_ROOT / "config/polymarket_strategy_and_risk.json"))
)

DEFAULT_HOLISTIC_CONFIG: Dict[str, Any] = {
    "schema_version": "5.5.0",
    "directional": {
        "allowed_assets_1h": ["BTC", "SOL", "ETH"],
        "allowed_assets_15m_maker": ["BTC", "SOL", "ETH"],
        "paused_directional_assets": ["XRP"],
        "sol_canary_size_multiplier": 0.85,
        "eth_canary_size_multiplier": 0.85,
        "enable_1h_taker": True,
        "enable_1h_shielded_maker": False,
        "enable_15m_taker": True,
        "enable_15m_subordinate_maker": True,
        "enable_5m_directional": False,
        "min_tte_1h_sec": 150.0,
        "max_tte_1h_sec": 2100.0,
        "regime_b_max_tte_1h_sec": 900.0,
        "min_tte_15m_maker_sec": 120.0,
        "max_tte_15m_maker_sec": 510.0,
        "min_tte_15m_taker_sec": 120.0,
        "max_tte_15m_taker_sec": 420.0,
        "max_taker_price_1h": 0.81,
        "max_maker_price_1h": 0.81,
        "max_taker_price_15m": 0.81,
        "max_maker_price_15m": 0.78,
        "min_entry_price": 0.52,
        "min_z_1h_regime_b": 1.00,
        "min_z_1h_regime_a": 1.00,
        "min_z_15m_maker": 0.90,
        "min_z_15m_taker": 1.20,
        "min_cushion_pct_1h_regime_b": 0.04,
        "min_cushion_pct_1h_regime_a": 0.15,
        "min_cushion_pct_15m_maker": 0.04,
        "min_l1_ask_depth_usd": 20.0,
        "max_spread": 0.03,
        "respect_configured_exit_policy_on_safe": True,
        "min_live_equity_for_unhedged_directional_usd": 150.0,
        "riskless_only_mode": True,
    },
    "routing": {
        "z_immediate_taker_cut": 1.00,
        "maker_ttl_sec": 6.0,
        "max_maker_join_queue_usd": 350.0,
        "enable_phase3a_outbid_repeg": True,
        "shield_decay_cancel_frac": 0.50,
        "async_clob_keepalive_interval_sec": 3.5,
        "async_clob_keepalive_expiry_sec": 45.0,
        "microbatch_coalesce_alt_sec": 0.003,
    },
    "exit_supervisor": {
        "policy": "ev_terminal_twap_t5",
        "student_t_df": 5.0,
        "jump_sigma_mult": 1.45,
        "basis_sigma_floor": 0.00025,
        "terminal_window_min_tte_sec": 16.0,
        "terminal_window_max_tte_sec": 105.0,
        "mid_window_max_tte_sec": 180.0,
        "ev_salvage_margin": 0.04,
        "max_salvage_bid_drop_from_entry": 0.24,
        "terminal_hold_confirm_sec": 3.0,
        "mid_hold_confirm_sec": 8.0,
        "early_catastrophic_cushion_frac": 0.0018,
        "early_hold_confirm_sec": 18.0,
        "anti_wick_rebound_vel_pct": 0.03,
        "enable_high_zone_mfe_ratchet": True,
        "high_zone_mfe_arm_bid": 0.93,
        "high_zone_mfe_drop": 0.04,
        "high_zone_mfe_hold_confirm_sec": 2.0,
        "high_zone_mfe_min_tte_sec": 16.0,
        "isolate_single_market_zero_bid": True,
        "global_zero_bid_halt_min_markets": 2,
    },
    "risk_controller": {
        "decouple_riskless_boxes_from_directional_halt": True,
        "max_daily_directional_loss_usd": 16.57,
        "max_consecutive_directional_losses": 4,
        "hard_ruin_floor_usd": 42.0,
        "riskless_hard_ruin_floor_usd": 30.0,
    },
    "sizing_tiers": {
        "unleash_full_throttle": True,
        "seed_survival_max_equity": 95.0,
        "recovery_max_equity": 250.0,
        "growth_max_equity": 1000.0,
        "tier_upward_hysteresis_usd": 3.0,
        "kelly_fraction_seed": 0.36,
        "kelly_fraction_recovery": 0.40,
        "kelly_fraction_growth": 0.36,
        "kelly_fraction_scale": 0.30,
        "notional_cap_seed": 0.22,
        "notional_cap_recovery": 0.26,
        "notional_cap_growth": 0.22,
        "notional_cap_scale": 0.16,
        "salvage_stop_floor_px": 0.34,
        "max_stop_equity_risk_seed": 0.135,
        "max_stop_equity_risk_recovery": 0.155,
        "max_stop_equity_risk_growth": 0.13,
        "max_stop_equity_risk_scale": 0.10,
        "dir_slots_seed": 4,
        "dir_slots_recovery": 4,
        "dir_slots_growth": 4,
        "dir_slots_scale": 4,
        "daily_loss_pct_seed": 0.24,
        "daily_loss_pct_recovery": 0.22,
        "daily_loss_pct_growth": 0.20,
        "daily_loss_pct_scale": 0.16,
        "portfolio_exposure_pct_seed": 0.96,
        "portfolio_exposure_pct_recovery": 0.96,
        "portfolio_exposure_pct_growth": 0.96,
        "portfolio_exposure_pct_scale": 0.96,
        "subordinate_15m_maker_size_mult": 0.80,
        "max_total_slots": 26,
    },
    "riskless_boxes": {
        "enable_graduated_d1_box": True,
        "enable_single_leg_maker_bond1": True,
        "enable_two_leg_maker_anchor_boxes": False,
        "paused_riskless_sleeves": [
            "B4_TOUCHED_BARRIER_WICK_LOCK",
            "SOC2_EXACT_SCORE_2D_LATTICE",
            "SOC2_SCORE_TOTAL_BTTS_LATTICE",
            "SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX",
            "SOC1_THREE_WAY_REGULATION_BOX",
            "W_PRUNE1_NR0_BASKET",
            "NR0_ALL_YES_COMPLETE_SET",
            "NR0_ZERO_FEE_SLATE_ARB",
            "LP_COMP1_SPORTS_TRIANGLES",
            "DC1_DOUBLE_CHANCE_1X2_PARITY",
            "CTF_OVERROUND_MINT_SELL",
            "W_SOLAR1_POST_2351_LOCK",
            "W2_FORECAST_TAIL",
            "MKR_REWARD_LOCKED_CARRY",
            "D1_MAKER_ANCHOR_BOX",
            "ZERO_FEE_MAKER_ANCHOR_BOX",
            "GAS1_AAA_GASOLINE_LOCK",
            "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "S2_RTDS_EXACT_TWAP_INTEGRATOR",
            "S2_EXACT_TWAP_LOCK",
        ],
        "d1_max_box_cost_net": 0.985,
        "d1_min_depth_mult_gate": 2.25,
        "d1_reject_sequential_fok_live": True,
        "d1_probation_breaker_enabled": True,
        "d1_probation_max_post_reset_losses": 2,
        "d1_probation_max_post_reset_net_loss_usd": 4.0,
        "d1_probation_max_daily_net_loss_usd": 3.5,
        "cm_b3_max_walk_cap": 0.990,
        "d1_free_cash_pct_seed": 0.90,
        "d1_free_cash_pct_recovery": 0.90,
        "d1_free_cash_pct_growth": 0.90,
        "d1_free_cash_pct_scale": 0.90,
        "bond1_free_cash_pct_seed": 0.78,
        "bond1_free_cash_pct_recovery": 0.90,
        "seed_zero_loss_focus_bond1_pool_pct": 0.92,
        "bond1_velocity_preempt_mult": 1.80,
        "bond1_free_cash_pct_growth": 0.88,
        "bond1_free_cash_pct_scale": 0.92,
        "bond1_slow_carry_pool_pct": 0.92,
        "bond1_per_market_cap_usd_seed": 45.0,
        "bond1_per_market_cap_usd_recovery": 85.0,
        "bond1_per_market_cap_usd_growth": 120.0,
        "bond1_per_market_cap_pct": 0.65,
        "bond1_maker_per_market_cap_pct": 0.365,
        "bond1_maker_fanout_clip_usd_seed": 0.0,
        "bond1_maker_scale_fanout_enabled": True,
        "sll_maker_max_concurrent_slots": 22,
        "bond1_max_resting_bid_px": 0.998,
        "mkr_lock1_max_concurrent_slots": 12,
        "s2_maker_max_concurrent_slots": 2,
        "bond1_max_join_queue_usd": 350.0,
        "bond1_buried_cancel_sec": 15.0,
        "bridged_zero_fee_cap_usd_seed": 60.0,
        "bridged_zero_fee_cap_usd_recovery": 120.0,
        "bridged_zero_fee_cap_usd_growth": 120.0,
        "enable_reward_locked_carry_live_bridge": False,
        "reward_harvester_cap_usd_seed": 12.0,
        "reward_reserved_slot_usd_seed": 0.0,
        "box_collateral_reserve_usd": 0.0,
        "max_concurrent_riskless_boxes": 24,
        "max_concurrent_boxes_per_event": 4,
        "max_concurrent_intents_per_event": 3,
        "sp2_max_concurrent_intents_per_event": 3,
        "graduated_crypto_max_concurrent_intents_per_event": 0,
        "exempt_sp2_live_total_over_locked_margin_pts": 0.0,
        "seed_max_lockup_hours": 24.0,
        "seed_min_bps_per_hour": 7.5,
        "recovery_max_lockup_hours": 48.0,
        "recovery_min_bps_per_hour": 5.0,
        "growth_max_lockup_hours": 72.0,
        "growth_min_bps_per_hour": 6.0,
        "scale_max_lockup_hours": 168.0,
        "scale_min_bps_per_hour": 3.5,
        "deterministic_zero_fee_box_max_lockup_hours": 168.0,
        "deterministic_zero_fee_box_min_bps_per_hour": 1.0,
        "deterministic_zero_fee_box_sleeves": [
            "C1_BINARY_COMPLETE_SET",
            "ZEROFEE1_C1_COMPLETE_SET",
            "D1_CRYPTO_ARB_BOX",
            "CAL1_CALENDAR_MONO_BOX",
            "COND1_CONDITIONAL_BOX",
            "B3_BARRIER_MONO_BOX",
            "CM_B3_PYTH_BARRIER_BOX",
            "M3_LADDER_MONO_BOX",
            "SP3_SPORTS_CROSS_MARKET_BOX",
        ],
        "enable_pre_split_overround_gun": False,
        "enable_pre_split_dual_maker_asks": False,
        "pre_split_require_live_overround": True,
        "pre_split_min_free_cash_usd": 14.0,
        "pre_split_inventory_cap_usd": 12.0,
        "enable_nr3_synthetic_overround": False,
        "enable_cross_condition_complement_merge": False,
        "enable_d1_rebate_maker_canary": False,
        "d1_rebate_maker_cap_usd": 12.0,
        "gatling_enabled": True,
        "gatling_fast_gun_reserve_usd": 22.5,
        "r0_cash_floor_reserve_usd": 10.0,
        "gatling_concave_exp": 0.65,
        "gatling_base_clip_d1_usd": 22.0,
        "gatling_base_clip_core_usd": 20.0,
        "gatling_base_clip_bridge_usd": 18.5,
        "enable_s2_twap_lock_live": False,
        "s2_disable_tier3_live_taker": True,
        "enable_guarded_r1_canaries_live": False,
        "enable_guarded_r1_fillable_bands": False,
        "enable_r1_daily_loss_breaker": True,
        "r1_min_p_model_fillable": 0.965,
        "s2_max_candle_nav_pct": 0.03,
        "r1_max_nav_pct": 0.03,
        "sp2_canary_clip_cap_usd": 7.5,
        "b2_canary_clip_cap_usd": 7.5,
        "r1_max_daily_loss_usd": 7.5,
        "r1_max_daily_gross_loss_usd": 12.0,
        "r1_max_open_risk_usd": 30.0,
        "b2_max_per_asset_direction_usd": 0.0,
        "b2_max_same_direction_crypto_usd": 0.0,
        "r1_max_daily_losses_per_sleeve": 3,
        "enable_mkr_reward_complete_set_shield": True,
        "c1_parallel_fok_max_box_cost_net": 0.9935,
        "c1_parallel_fok_min_depth_mult": 1.25,
        "c1_ws_live_min_net_edge_bps": 15.0,
        "cal_cond_max_lockup_hours": 120.0,
        "live_sleeve_reset_entry_ts": {
            "W_PRUNE1_DEAD_NO_BOND": 1794120000.0,
            "ZEROFEE1_C1_COMPLETE_SET": 1797042000.0,
            "D1_SAME_ORACLE_DOMINANCE_BOX": 1797170000.0,
            "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY": 1795215600.0,
            "T4C_MIDRANGE_DERIBIT_IV_SKEW": 1797358800.0,
            "BARBELL_T4C_DERIBIT_SKEW": 1797120000.0,
            "T4B_STRIKE_LADDER_CONVEXITY_RV": 1796958000.0,
            "BARBELL_T4B_CONVEXITY_RV": 1796958000.0,
        },
        "enable_ungraduated_v3_math_live": False,
        "enable_c1_gasless_batch_merge": True,
        "enable_partial_fak_single_leg_sweep": True,
        "partial_fak_min_shares": 5.0,
        "enable_nr_m1_dead_seed_fanout": True,
        "enable_xtrack1_expanded_handles": True,
        "enable_xtrack1_6handle_dead_no": True,
        "enable_zerofee1_mergeable_sweeper": True,
        "zerofee1_min_net_edge_bps": 15.0,
        "enable_esports1_bo3_intermission_box": True,
        "enable_esports1_intermission_hc_total_box": True,
        "enable_rt_mono1_scalar_ladders": True,
        "enable_perp1_maker_precancel_leadlag": True,
        "perp1_adverse_move_bps_300ms": 8.0,
        "d1_short_tte_max_box_cost_net": 0.9925,
        "d1_short_tte_threshold_sec": 180.0,
        "sll_sticky_fifo_rank1_min_hold_sec": 900.0,
        "bond1_max_outbid_repegs": 3,
        "enable_ws_clinch_sniper": True,
        "ws_clinch_watchlist_max_tokens": 900,
        "enable_uma_liveness_2h_recycle": True,
        "enable_event_slot_diversification": True,
        "reward_dynamic_unlock_equity_usd": 125.0,
        "pre_split_dynamic_unlock_equity_usd": 140.0,
        "ws_market_num_shards": 4,
        "enable_recorder_d1fast_ipc": True,
        "enable_official_league_direct_feeds": True,
        "enable_auto_wrap_legacy_usdce_to_pusd": True,
        "pre_split_max_concurrent_slots": 3,
        "strict_zero_legging_pre_split_lock": True,
        "strict_pure_riskless_mode": True,
        "enable_zero_loss_open_carry_velocity_recycle": True,
        "enable_clinched_dead_leg_split_sell": True,
        "enable_fast_1rtt_cancel": True,
        "enable_ws_zero_rest_maker_hedge": True,
        "enable_synthetic_maker_ws_shield": True,
        "synthetic_maker_min_hedge_depth_mult": 4.0,
        "synthetic_maker_unwind_breaker_usd": 0.50,
        "synthetic_maker_repeg_debounce_sec": 0.50,
        "paused_s2_reserve_floor_usd": 2.00,
        "sll_preempt_birth_grace_sec": 45.0,
        "max_correlated_oracle_event_nav_pct": 0.15,
        "multileg_3plus_min_reconciled_nav_usd": 500.0,
        "nr0_dynamic_unlock_equity_usd": 500.0,
        "certified_multileg_3plus_live_enabled": False,
        "allow_nr0_multileg_dynamic_unpause": False,
        "maker_ws_book_max_age_sec": 5.0,
        "maker_max_consecutive_blind_book_polls": 3,
        "ipc_candidate_max_age_sec": 60.0,
        "ipc_subhourly_d1_max_age_sec": 15.0,
        "ipc_ft_bridge_max_age_sec": 600.0,
        "bond1_postonly_requote_delay_sec": 1.0,
        "enable_inventory_backed_maker_completion": True,
        "ft_funnel_persist_interval_sec": 5.0,
        "enable_wprune1_weather_maker_live": False,
        "enable_live_synth_split_router": False,
        "synth_split_min_savings_bps": 12.0,
        "synth_split_min_relayer_quota_headroom": 6,
        "synth_split_min_opp_depth_mult": 2.0,
        "synth_split_confirm_timeout_sec": 4.5,
        "enable_v8_lp_2b_post_clinch_tail_lock": True,
        "v8_lp_2b_enable_paired_bid_for_qmin": False,
        "enable_v8_lp_2a_cover_floor_complete_set": False,
        "freeze_domain_a_auto_graduation": True,
        "single_leg_post_clinch_only_mode": False,
        "allow_graduated_v14_bleed_shield_domain_a_promotion": True,
        "enable_barbell_graduated_live": False,
        "barbell_graduated_tracks": [],
        "barbell_canary_max_nav_pct": 0.030,
        "barbell_max_open_nav_pct": 0.150,
        "barbell_max_open_slots": 4,
        "barbell_max_resting_quotes": 8,
        "r0_graduated_max_open_nav_pct": 0.880,
        "r0_graduated_max_open_slots": 24,
        "r0_graduated_max_resting_quotes": 16,
        "barbell_t5b_max_resting_quotes": 6,
        "enable_barbell_t5b_weather_live": True,
        "enable_barbell_t5b_sports_live": True,
        "enable_barbell_t4g_map_winner_live": True,
        "barbell_t4b_maker_only_live": False,
        "barbell_t4i_maker_only_live": True,
        "barbell_t4i_max_tte_hours": 4.0,
        "barbell_t9l_max_tte_days": 7.0,
        "barbell_t5b_weather_max_nav_pct": 0.035,
        "barbell_t5b_sports_max_nav_pct": 0.030,
        "barbell_t5b_macro_max_nav_pct": 0.030,
        "barbell_t5b_props_max_nav_pct": 0.030,
        "graduated_max_weather_positions_per_city_day": 1,
        "graduated_max_slots_per_sports_event": 0,
        "barbell_track_nav_pct_overrides": {
            "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR": 0.10,
            "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV": 0.05,
            "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE": 0.08,
            "R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX": 0.08,
            "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX": 0.08,
            "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX": 0.08,
            "R0_06_UP_BARRIER_MONOTONICITY_BOX": 0.08,
            "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR": 0.08,
            "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX": 0.08,
            "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX": 0.08,
            "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE": 0.08,
            "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND": 0.08,
            "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE": 0.08,
            "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX": 0.08,
            "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX": 0.08,
            "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX": 0.08,
            "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT": 0.08,
            "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX": 0.08,
            "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX": 0.25,
            "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT": 0.35,
            "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX": 0.15,
            "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD": 0.35,
        },
        "graduated_kelly_mult": 0.32,
        "graduated_kelly_edge_shrinkage": 0.80,
        "graduated_kelly_corr_rho": 0.60,
        "graduated_kelly_min_nav_pct_default": 0.025,
        "graduated_kelly_min_nav_pct_overrides": {
            "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR": 0.04,
            "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV": 0.03,
            "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE": 0.04,
            "R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX": 0.04,
            "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX": 0.04,
            "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX": 0.04,
            "R0_06_UP_BARRIER_MONOTONICITY_BOX": 0.04,
            "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR": 0.04,
            "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX": 0.04,
            "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX": 0.04,
            "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE": 0.04,
            "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND": 0.04,
            "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE": 0.04,
            "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX": 0.04,
            "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX": 0.04,
            "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX": 0.04,
            "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT": 0.04,
            "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX": 0.04,
            "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX": 0.10,
            "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT": 0.12,
            "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX": 0.08,
            "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD": 0.12,
        },
        "graduated_ignore_shadow_suggested_notional_cap": False,
        "enable_directional_graduated_live": False,
        "directional_graduated_sleeves": [],
        "directional_canary_max_nav_pct": 0.030,
        "directional_max_open_nav_pct": 0.150,
        "directional_max_open_slots": 4,
        "directional_sleeve_nav_pct_overrides": {},
        "graduated_tournament_daily_net_loss_usd": 7.50,
        "graduated_tournament_daily_gross_loss_usd": 12.00,
        "graduated_tournament_daily_net_loss_nav_pct": 0.0,
        "graduated_tournament_daily_gross_loss_nav_pct": 0.0,
        "graduated_tournament_max_daily_losses_per_sleeve": 3,
        "barbell_enforce_maker_only_bucket2": False,
        "barbell_min_clv_bps_for_graduation": 0.0,
        "barbell_disable_mtm_stop_loss_short_tte_hours": 0.0,
        "barbell_hwm_throttle_dd_pct": 0.0,
        "barbell_hwm_pause_dd_pct": 0.0,
        "barbell_hwm_reset_ts": 0.0,
        "barbell_hwm_ratchet_confirm_sec": 90.0,
        "graduated_minor_salvage_strike_exempt_usd": 0.0,
        "graduated_minor_salvage_strike_exempt_nav_pct": 0.0,
        "graduated_isolate_t5b_subdomain_breakers": False,
        "graduated_tournament_signal_max_age_sec": 90.0,
        "enable_c1_passive_maker_first": True,
        "c1_passive_maker_ttl_sec": 15.0,
        "c1_passive_maker_min_net_edge": 0.008,
        "enable_xm_passive_maker_canary": True,
        "xm_passive_maker_max_hedge_fee_rate": 0.075,
        "xm_passive_maker_max_clip_usd": 12.0,
        "xm_passive_maker_min_hedge_depth_mult": 3.0,
        "xm_passive_maker_max_pair_cost": 0.990,
        "xm_passive_maker_min_pair_cost": 0.900,
        "xm_passive_maker_max_hedge_spread": 0.05,
        "xm_passive_maker_max_concurrent_slots": 1,
        "xm_passive_maker_ttl_sec": 30.0,
        "v8_lp_2a_max_concurrent_slots": 2,
        "v8_lp_2a_max_nav_pct": 0.22,
        "v8_lp_2a_max_slot_usd": 0.0,
        "v8_lp_2a_max_total_nav_pct": 0.50,
        "v8_lp_2a_max_cluster_nav_pct": 0.15,
        "v8_lp_2a_max_rotations_per_hour": 3,
        "v8_lp_2a_min_daily_pool_usd": 0.0,
        "v8_lp_2a_min_est_daily_yield_usd": 0.0,
        "v8_lp_2a_strict_calm_mode": False,
        "v8_lp_2a_min_entry_midpoint": 0.10,
        "v8_lp_2a_max_entry_midpoint": 0.90,
        "v8_lp_2a_exit_min_midpoint": 0.10,
        "v8_lp_2a_exit_max_midpoint": 0.90,
        "v8_lp_2a_rotation_min_hold_sec": 600.0,
        "v8_lp_2a_rotation_cooldown_sec": 180.0,
        "v8_lp_2a_dual_buy_rotation_min_hold_sec": 900.0,
        "v8_lp_2a_dual_buy_rotation_cooldown_sec": 300.0,
        "v8_lp_2a_dual_buy_rotation_min_mult": 1.5,
        "v8_lp_2a_dual_buy_rotation_min_delta_usd": 0.75,
        "v8_lp_2a_dual_buy_rotation_max_victim_usd": 2.5,
        "v8_lp_2a_weather_min_tte_hours": 0.0,
        "v8_lp_2a_weather_short_tte_max_neg_floor": -0.0035,
        "v8_lp_2a_rotation_min_daily_relayer_headroom": 1,
        "relayer_daily_entry_cap": 75,
        "v8_lp_2a_fast_refresh_interval_sec": 90.0,
        "bond1_short_tte_max_join_l1_usd": 750.0,
        "bond1_liquid_max_join_queue_usd": 1200.0,
        "v8_lp_2a_allow_managed_loss_quoter": False,
        "v8_lp_2a_min_unwind_floor_per_share": 0.0012,
        "v8_lp_2a_managed_min_floor_per_share": -0.015,
        "v8_lp_2a_max_scratch_loss_per_share": 0.025,
        "v8_lp_2a_max_scratch_loss_usd": 1.50,
        "v8_lp_2a_min_tte_sec": 7200.0,
        "v8_lp_2a_exit_min_tte_sec": 3600.0,
        "v8_lp_2a_max_tte_days": 14.0,
        "v8_lp_2a_enable_dynamic_upsize": False,
        "v8_lp_2a_enable_in_place_repeg": False,
        "v8_lp_2a_enable_yield_rotation": False,
        "v8_lp_2a_quote_mode": "SPLIT_SELL",
        "v8_lp_2a_enable_tight_qmin_offset": False,
        "v8_lp_2a_enable_calm_in_spread_step_in": False,
        "v8_lp_2a_in_spread_max_step_ticks": 0,
        "v8_lp_2a_enable_quad_recenter": False,
        "v8_lp_2a_quad_recenter_min_eff": 0.45,
        "v8_lp_2a_quad_recenter_cooldown_sec": 120.0,
        "v8_lp_2a_block_weather_markets": False,
        "v8_lp_2a_enable_domain_a_jump_filter": True,
        "v8_lp_2a_enable_adjusted_midpoint_and_tight_ub": False,
        "v8_lp_2a_enable_ultra_dead_l1_join": False,
        "v8_lp_2a_ultra_dead_min_armor": 5.0,
        "v8_lp_2a_ultra_dead_max_vol24_usd": 300.0,
        "v8_lp_2a_ultra_dead_max_spread": 0.0205,
        "v8_lp_2a_ultra_dead_min_wall_3c_shares": 500.0,
        "v8_lp_2a_ultra_dead_min_l1_ahead_shares": 100.0,
        "v8_lp_2a_enable_offpeak_weekend_l1": False,
        "v8_lp_2a_enable_calm_fill_passive_merge_recovery": False,
        "v8_lp_2a_enable_clean_s4b_asymmetric_q": False,
        "v8_lp_2a_enable_inventory_bleed_shield": False,
        "v8_lp_2a_enable_vacuum_safe_exit": False,
        "v8_lp_2a_block_negrisk_markets": False,
        "v8_lp_2a_block_fee5_negrisk": True,
        "v8_lp_2a_max_fee5_vol_eff_usd": 600.0,
        "v8_lp_2a_min_ahead_shares": 100.0,
        "v8_lp_2a_min_shield_days": 0.15,
        "v8_lp_2a_max_4x_sweep_drop": 0.035,
        "v8_lp_2a_max_1h_price_change": 0.015,
        "v8_lp_2a_max_1d_price_change": 0.030,
        "v8_lp_2a_max_1w_price_change": 0.080,
        "v8_lp_2a_max_rolling_1h_range": 0.025,
        "v8_lp_2a_negrisk_min_liquidity_usd": 5000.0,
        "v8_lp_2a_negrisk_max_1w_price_change": 0.050,
        "v8_lp_2a_post_fill_market_cooldown_sec": 21600.0,
        "v8_lp_2a_post_fill_severe_cooldown_sec": 86400.0,
        "v8_lp_2a_post_fill_cluster_cooldown_sec": 7200.0,
        "v8_lp_2a_vacuum_spread_threshold": 0.040,
        "v8_lp_2a_vacuum_hold_be_sec": 180.0,
        "v8_lp_2a_vacuum_max_workout_sec": 900.0,
        "v8_lp_2a_calm_tight_bounce_sec": 45.0,
        "enable_domain_b_rebate_maker_live": False,
        "enable_nav_proportional_scaling": True,
        "domain_b_rebate_maker_cap_usd": 20.0,
        "domain_b_rebate_maker_max_slots": 2,
        "domain_b_rebate_maker_mode": "SHIELDED_TWO_SIDED_L1",
        "domain_b_rebate_maker_allowed_fee_types": ["politics_elections_fees", "sports_fees_v3"],
        "domain_b_rebate_maker_sports_min_pregame_sec": 7200.0,
        "domain_b_rebate_maker_rt_timeout_sec": 7200.0,
        "domain_b_rebate_maker_rt_stop_usd": 0.030,
        "domain_b_rebate_maker_enable_opposing_leg_merge_exit": True,
        "domain_b_rebate_maker_max_daily_loss_usd": 4.0,
        "domain_b_rebate_maker_max_daily_gross_loss_usd": 6.0,
        "domain_b_rebate_maker_max_daily_losses": 3,
        "v8_lp_2a_defensive_behind_l1_ticks": 0,
        "v8_lp_2a_front_exposed_wait_sec": 15.0,
        "v8_lp_2a_min_bid_wall_3c_shares": 100.0,
        "v8_lp_2a_min_below_bid_3c_shares": 0.0,
        "v8_lp_2a_min_liquidity_hard_usd": 1000.0,
        "v8_lp_2a_enable_concave_kkt_allocation": False,
        "v8_lp_2a_enable_clob_rewards_deep_discovery": False,
        "v8_lp_2a_rest_book_max_age_sec": 3.0,
        "enable_v8_ws_flash_split_overround": False,
        "v8_ws_flash_split_max_clip_usd": 15.0,
        "enable_mode_4b_maker_fok_canary": False,
        "mode_4b_canary_clip_cap_usd": 15.0,
        "mode_4b_max_concurrent_slots": 1,
        "isolate_faml_and_r1_daily_loss_breakers": True,
        "faml_max_daily_loss_usd": 7.5,
        "faml_max_daily_gross_loss_usd": 12.0,
        "faml_max_daily_losses_per_sleeve": 3,
        "scale_scarcity_topup_enabled": True,
        "sll_zero_ask_max_clip_usd": 13.0,
        "sll_liquid_zero_ask_max_clip_usd": 32.0,
        "sll_liquid_zero_ask_min_vol24_usd": 1000.0,
        "sll_liquid_zero_ask_min_idle_cash_pct": 0.35,
        "sll_liquid_zero_ask_max_active_slots": 12,
        "sll_liquid_zero_ask_max_tte_sec": 43200.0,
        "sll_active_ask_max_topup_usd": 32.0,
        "gatling_scale_fast_gun_reserve_max_usd": 22.0,
        "gatling_scale_fast_gun_reserve_nav_pct": 0.085,
        "sll_preserve_fifo_rank1_on_zero_ask": True,
        "bond1_fast_clinch_zerofee_max_bid_px": 0.998,
        "bond1_postonly_maker_fast_clinch_max_bid_px": 0.998,
        "bond1_ultra_fast_60m_maker_max_bid_px": 0.998,
        "bond1_fast_clinch_max_lockup_sec": 10800.0,
        "bond1_fast_clinch_zerofee_taker_sweep": True,
        "ws_clinch_fak_min_notional_usd": 1.05,
        "ws_clinch_fak_min_shares": 1.1,
        "sll_dead_book_max_hold_sec": 20.0,
        "sll_sticky_rank1_active_min_hold_sec": 120.0,
        "bond1_fast_rotate_extra_repegs": 5,
        "carry_recycle_min_challenger_edge_bps": 80.0,
        "carry_recycle_max_victim_bps_hr": 60.0,
        "carry_recycle_min_velocity_mult": 2.5,
        "carry_recycle_min_bps_hr_delta": 75.0,
        "standing_r0_mandate_graduation_enabled": True,
        "instant_merge_r0_max_nav_pct": 0.35,
        "short_horizon_r0_max_nav_pct": 0.25,
        "enable_v10_bounded_floor_maker_completion": False,
        "v10_bounded_floor_maker_min_edge_bps": 12.0,
        "dormant_ws_rescan_max_tokens": 1200,
        "dormant_fast_rescan_max_age_sec": 5400.0,
        "alpha124_ws_watch_max_tokens": 1000,
        "r1_anti_wipeout_max_nav_pct": 0.0,
        "r1_anti_wipeout_hard_clip_usd": 0.0,
        "bond1_subjective_max_per_market_usd": 0.0,
        "non_r0_max_per_factor_direction_usd": 0.0,
        "non_r0_max_per_factor_direction_nav_pct": 0.0,
        "non_r0_max_total_open_exposure_usd": 0.0,
        "non_r0_max_total_open_exposure_nav_pct": 0.0,
        "non_r0_max_per_macro_factor_usd": 0.0,
        "non_r0_max_per_macro_factor_nav_pct": 0.0,
        "barbell_net_delta_crypto_cap_usd": 16.0,
        "barbell_net_delta_crypto_cap_nav_pct": 0.0,
        "barbell_stop_loss_max_drawdown_pct": 0.25,
        "barbell_stop_loss_min_bid_px": 0.03,
        "barbell_stop_loss_min_bid_size": 5.0,
        "enable_s2_negrisk_presplit_yes_live": False,
        "s2_negrisk_presplit_yes_min_ask_sum": 1.045,
        "s2_negrisk_presplit_yes_min_bid_sum": 1.015,
        "s2_negrisk_presplit_yes_max_clip_usd": 15.0,
        "graduated_unpromoted_directional_sleeves": [],
        "graduated_wave1_allowed_barbell_tracks": [],
        "wave2_deferred_barbell_tracks": [],
        "barbell_t2c_max_tte_days": 14.0,
        "barbell_t5_max_tte_days": 30.5,
        "barbell_crypto_convex_max_tte_days": 14.5,
        "barbell_t4b_maker_max_tte_days": 5.0,
        "barbell_dn_smile_max_tte_days": 5.0,
        "t4c_bl_skew_weight": 1.0,
        "t4c_bl_skew_max_abs": 1.0,
        "graduated_track_fast_fail_max_drawdown_usd": 10.0,
        "graduated_track_fast_fail_max_consecutive_losses": 3,
        "enable_graduated_early_tp_recycling": False,
        "graduated_early_tp_min_roi": 0.40,
        "graduated_early_tp_min_gain_px": 0.08,
        "graduated_early_tp_fair_edge_margin": 0.02,
        "graduated_early_tp_near_par_bid": 0.92,
        "graduated_early_tp_quote_ttl_sec": 600.0,
        "graduated_enable_partial_tp_runner": False,
        "graduated_partial_tp_runner_tp1_frac": 0.50,
        "graduated_partial_tp_runner_salvage_edge": 0.025,
        "graduated_partial_tp_runner_max_entry_px": 1.0,
        "graduated_partial_tp_runner_tracks": [],
        "graduated_post_early_tp_lockout_sec": 86400.0,
        "graduated_early_tp_reentry_min_wait_sec": 900.0,
        "graduated_early_tp_reentry_min_pullback_px": 0.0,
    },
    "shadow_governance": {
        "enable_btc_5m_sniper_shadow": False,
        "enable_sol_5m_canary_shadow": False,
        "enable_hybrid_zsplit_shadow": True,
        "enable_xau_15m_maker_shadow": True,
        "weekly_wfo_min_trades": 50,
        "weekly_wfo_min_profit_factor": 1.45,
        "weekly_wfo_max_pbo": 0.20,
    },
}


_PURE_R0_OVERRIDE_CORE_SLEEVES: frozenset[str] = frozenset(
    {
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "D1_QUIET_BOOK_BOX",
        "D1_4H_DOMINANCE_BOX",
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "BOND1_UMA_RESOLUTION_CARRY",
        "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
        "BOND3_MULTISOURCE_DEAD_SPLIT",
        "UMA_READY1_LIVENESS_PRIORITY",
        "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
        "NR_M1_DEAD_SEED_OVERROUND",
        "NR2_PURE_CASH_CONVERT",
        "NR2_2LEG_CONVERT_NO_SUBSET_ARB",
        "NR2_CONVERT_NO_SUBSET_ARB",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "COND1_MACRO_PARTITION_BOX",
        "SP1_NBA_ZERO_FEE_BOX",
        "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
        "B3_BARRIER_MONO_BOX",
        "CM_B3_PYTH_BARRIER_BOX",
        "MKR_REWARD_COMPLETE_SET_SHIELD",
    }
)


def _is_pure_r0_barbell_override_key(raw_key: str) -> bool:
    """Returns True for R0_* tournament tracks, BARBELL_R0_* live sleeves, and Pure-R0 core sleeves."""
    ku = str(raw_key or "").strip().upper()
    if not ku or ku == "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE":
        return False
    if ku.startswith(("R0_", "BARBELL_R0_")):
        return True
    if ku in _PURE_R0_OVERRIDE_CORE_SLEEVES:
        return True
    try:
        from src.polymarket_research.sleeve_registry import (
            PURE_R0_CORE_SLEEVES,
            R0_TOURNAMENT_LIVE_SLEEVES,
        )

        if ku in PURE_R0_CORE_SLEEVES or ku in R0_TOURNAMENT_LIVE_SLEEVES:
            return True
    except Exception:
        pass
    return False


_OPTIONAL_PCL140_RISKLESS_FLOAT_BOUNDS: Dict[str, Tuple[float, float]] = {
    "barbell_t4b_maker_max_tte_days": (0.5, 30.5),
    "barbell_dn_smile_max_tte_days": (0.5, 30.5),
    "graduated_max_join_l1_queue_usd": (50.0, 10000.0),
    "congested_0999_wall_buried_release_sec": (5.0, 20.0),
    "congested_0999_wall_min_shares": (500.0, 100000.0),
    "d1_inline_scratch_strike_exempt_usd": (0.0, 1.0),
}


def _deep_merge_validated(defaults: Dict[str, Any], raw: Dict[str, Any]) -> Dict[str, Any]:
    """Validates types and safety bounds; raises ValueError on corrupt or out-of-range fields."""
    if not isinstance(raw, dict):
        raise ValueError("Root config must be a JSON object")
    out = copy.deepcopy(defaults)
    if "schema_version" in raw:
        if not isinstance(raw["schema_version"], str) or not raw["schema_version"].strip():
            raise ValueError("schema_version must be non-empty string")
        out["schema_version"] = raw["schema_version"].strip()

    for section, sec_def in defaults.items():
        if section == "schema_version" or section not in raw:
            continue
        sec_in = raw[section]
        if not isinstance(sec_in, dict):
            raise ValueError(f"Section {section!r} must be a dict")
        for k, def_v in sec_def.items():
            if k not in sec_in:
                continue
            val = sec_in[k]
            if isinstance(def_v, bool):
                if not isinstance(val, bool):
                    raise ValueError(f"{section}.{k} must be bool")
                out[section][k] = val
            elif isinstance(def_v, list):
                if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
                    raise ValueError(f"{section}.{k} must be list of non-empty strings")
                if k.endswith("_fee_types"):
                    out[section][k] = [x.strip().lower() for x in val]
                else:
                    out[section][k] = [x.strip().upper() for x in val]
            elif isinstance(def_v, str):
                if not isinstance(val, str) or not val.strip():
                    raise ValueError(f"{section}.{k} must be non-empty string")
                out[section][k] = val.strip()
            elif isinstance(def_v, int) and not isinstance(def_v, bool):
                min_int_v = 0 if def_v == 0 else 1
                if not isinstance(val, int) or isinstance(val, bool) or val < min_int_v:
                    raise ValueError(f"{section}.{k} must be {'non-negative' if min_int_v == 0 else 'positive'} integer")
                out[section][k] = int(val)
            elif isinstance(def_v, dict):
                if not isinstance(val, dict):
                    raise ValueError(f"{section}.{k} must be dict")
                merged_d: Dict[str, float] = {}
                for dk, dv in val.items():
                    if not isinstance(dk, str) or not dk.strip():
                        raise ValueError(f"{section}.{k} keys must be non-empty strings")
                    if not isinstance(dv, (int, float)) or isinstance(dv, bool) or not math.isfinite(float(dv)):
                        raise ValueError(f"{section}.{k}[{dk!r}] must be finite float")
                    dv_f = float(dv)
                    if k in ("barbell_track_nav_pct_overrides", "graduated_kelly_min_nav_pct_overrides"):
                        _is_r0_dk = _is_pure_r0_barbell_override_key(dk)
                        _hi_ov = (0.35 if k == "barbell_track_nav_pct_overrides" else 0.35) if _is_r0_dk else 0.15
                        if not (0.005 <= dv_f <= _hi_ov):
                            raise ValueError(f"{section}.{k}[{dk!r}]={dv_f} out of safe [0.005, {_hi_ov}] range")
                    if k == "directional_sleeve_nav_pct_overrides" and not (0.005 <= dv_f <= 0.06):
                        raise ValueError(f"{section}.{k}[{dk!r}]={dv_f} out of safe [0.005, 0.06] range")
                    merged_d[dk.strip().upper()] = dv_f
                out[section][k] = merged_d
            elif isinstance(def_v, float):
                if not isinstance(val, (int, float)) or isinstance(val, bool) or not math.isfinite(float(val)):
                    raise ValueError(f"{section}.{k} must be finite float")
                out[section][k] = float(val)
        if section == "riskless_boxes":
            for opt_k, (opt_lo, opt_hi) in _OPTIONAL_PCL140_RISKLESS_FLOAT_BOUNDS.items():
                if opt_k in sec_in and sec_in[opt_k] is not None:
                    opt_v = sec_in[opt_k]
                    if isinstance(opt_v, bool) or not isinstance(opt_v, (int, float)) or not math.isfinite(float(opt_v)):
                        raise ValueError(f"riskless_boxes.{opt_k} must be finite float")
                    opt_f = float(opt_v)
                    if not (opt_lo <= opt_f <= opt_hi):
                        raise ValueError(f"riskless_boxes.{opt_k} must be in [{opt_lo}, {opt_hi}]")
                    out[section][opt_k] = opt_f

    d_cfg = out["directional"]
    if not (0.45 <= d_cfg["max_taker_price_1h"] <= 0.85):
        raise ValueError("directional.max_taker_price_1h out of safe [0.45, 0.85] range")
    if not (0.45 <= d_cfg["max_maker_price_1h"] <= 0.85):
        raise ValueError("directional.max_maker_price_1h out of safe [0.45, 0.85] range")
    if not (0.45 <= d_cfg["max_maker_price_15m"] <= 0.85):
        raise ValueError("directional.max_maker_price_15m out of safe [0.45, 0.85] range")
    if not (0.45 <= d_cfg["max_taker_price_15m"] <= 0.85):
        raise ValueError("directional.max_taker_price_15m out of safe [0.45, 0.85] range")
    if not (30.0 <= d_cfg["min_tte_1h_sec"] < d_cfg["max_tte_1h_sec"] <= 3600.0):
        raise ValueError("directional 1h TTE bounds invalid")
    if not (60.0 <= d_cfg["min_tte_15m_taker_sec"] < d_cfg["max_tte_15m_taker_sec"] <= 900.0):
        raise ValueError("directional 15m TTE bounds invalid")
    if not (0.10 <= d_cfg["sol_canary_size_multiplier"] <= 1.0):
        raise ValueError("directional.sol_canary_size_multiplier must be in [0.10, 1.0]")
    if not (0.10 <= d_cfg["eth_canary_size_multiplier"] <= 1.0):
        raise ValueError("directional.eth_canary_size_multiplier must be in [0.10, 1.0]")
    if not (0.0 <= d_cfg["min_live_equity_for_unhedged_directional_usd"] <= 10000.0):
        raise ValueError("directional.min_live_equity_for_unhedged_directional_usd must be in [0.0, 10000.0]")

    ex_cfg = out["exit_supervisor"]
    if not (0.80 <= ex_cfg["high_zone_mfe_arm_bid"] <= 0.99) or not (0.01 <= ex_cfg["high_zone_mfe_drop"] <= 0.15):
        raise ValueError("exit_supervisor high_zone_mfe bounds invalid")

    r_cfg = out["risk_controller"]
    if (
        r_cfg["max_daily_directional_loss_usd"] <= 0.0
        or r_cfg["hard_ruin_floor_usd"] < 20.0
        or not (15.0 <= float(r_cfg.get("riskless_hard_ruin_floor_usd", 30.0)) <= float(r_cfg["hard_ruin_floor_usd"]))
    ):
        raise ValueError("risk_controller loss/ruin bounds invalid")

    b_cfg = out["riskless_boxes"]
    if (
        not (0.90 <= b_cfg["d1_max_box_cost_net"] <= 0.996)
        or not (0.90 <= b_cfg["cm_b3_max_walk_cap"] <= 0.996)
        or not (0.90 <= b_cfg["d1_short_tte_max_box_cost_net"] <= 0.995)
    ):
        raise ValueError("riskless_boxes walk caps out of safe range")
    if not (15.0 <= b_cfg["d1_short_tte_threshold_sec"] <= 600.0):
        raise ValueError("riskless_boxes.d1_short_tte_threshold_sec must be in [15.0, 600.0]")
    b_cfg["d1_probation_breaker_enabled"] = bool(b_cfg.get("d1_probation_breaker_enabled", True))
    if not (1 <= int(b_cfg.get("d1_probation_max_post_reset_losses", 2)) <= 10):
        raise ValueError("riskless_boxes.d1_probation_max_post_reset_losses must be in [1, 10]")
    if not (0.50 <= float(b_cfg.get("d1_probation_max_post_reset_net_loss_usd", 4.0)) <= 25.0):
        raise ValueError("riskless_boxes.d1_probation_max_post_reset_net_loss_usd must be in [0.50, 25.0]")
    if not (0.50 <= float(b_cfg.get("d1_probation_max_daily_net_loss_usd", 3.5)) <= 25.0):
        raise ValueError("riskless_boxes.d1_probation_max_daily_net_loss_usd must be in [0.50, 25.0]")
    if not (30.0 <= b_cfg["sll_sticky_fifo_rank1_min_hold_sec"] <= 3600.0):
        raise ValueError("riskless_boxes.sll_sticky_fifo_rank1_min_hold_sec must be in [30.0, 3600.0]")
    if not (1 <= int(b_cfg["bond1_max_outbid_repegs"]) <= 10):
        raise ValueError("riskless_boxes.bond1_max_outbid_repegs must be in [1, 10]")
    if not (4 <= int(b_cfg["ws_clinch_watchlist_max_tokens"]) <= 1500):
        raise ValueError("riskless_boxes.ws_clinch_watchlist_max_tokens must be in [4, 1500]")
    if not (50.0 <= float(b_cfg["reward_dynamic_unlock_equity_usd"]) <= 5000.0):
        raise ValueError("riskless_boxes.reward_dynamic_unlock_equity_usd must be in [50.0, 5000.0]")
    if not (50.0 <= float(b_cfg["pre_split_dynamic_unlock_equity_usd"]) <= 5000.0):
        raise ValueError("riskless_boxes.pre_split_dynamic_unlock_equity_usd must be in [50.0, 5000.0]")
    if not (1 <= int(b_cfg["ws_market_num_shards"]) <= 8):
        raise ValueError("riskless_boxes.ws_market_num_shards must be in [1, 8]")
    if not (1 <= int(b_cfg["pre_split_max_concurrent_slots"]) <= 4):
        raise ValueError("riskless_boxes.pre_split_max_concurrent_slots must be in [1, 4]")
    if not (2.0 <= float(b_cfg["synthetic_maker_min_hedge_depth_mult"]) <= 10.0):
        raise ValueError("riskless_boxes.synthetic_maker_min_hedge_depth_mult must be in [2.0, 10.0]")
    if not (0.10 <= float(b_cfg["synthetic_maker_unwind_breaker_usd"]) <= 5.00):
        raise ValueError("riskless_boxes.synthetic_maker_unwind_breaker_usd must be in [0.10, 5.00]")
    if not (0.10 <= float(b_cfg["synthetic_maker_repeg_debounce_sec"]) <= 5.00):
        raise ValueError("riskless_boxes.synthetic_maker_repeg_debounce_sec must be in [0.10, 5.00]")
    if not (0.0 <= float(b_cfg["paused_s2_reserve_floor_usd"]) <= 50.0):
        raise ValueError("riskless_boxes.paused_s2_reserve_floor_usd must be in [0.0, 50.0]")
    if not (0.0 <= float(b_cfg["sll_preempt_birth_grace_sec"]) <= 600.0):
        raise ValueError("riskless_boxes.sll_preempt_birth_grace_sec must be in [0.0, 600.0]")
    if not (0.01 <= float(b_cfg["max_correlated_oracle_event_nav_pct"]) <= 0.15):
        raise ValueError("riskless_boxes.max_correlated_oracle_event_nav_pct must be in [0.01, 0.15]")
    if not (500.0 <= float(b_cfg["multileg_3plus_min_reconciled_nav_usd"]) <= 50000.0):
        raise ValueError("riskless_boxes.multileg_3plus_min_reconciled_nav_usd must be in [500.0, 50000.0]")
    if not (500.0 <= float(b_cfg["nr0_dynamic_unlock_equity_usd"]) <= 50000.0):
        raise ValueError("riskless_boxes.nr0_dynamic_unlock_equity_usd must be in [500.0, 50000.0]")
    if not (0.5 <= float(b_cfg["maker_ws_book_max_age_sec"]) <= 5.0):
        raise ValueError("riskless_boxes.maker_ws_book_max_age_sec must be in [0.5, 5.0]")
    if not (1 <= int(b_cfg["maker_max_consecutive_blind_book_polls"]) <= 5):
        raise ValueError("riskless_boxes.maker_max_consecutive_blind_book_polls must be in [1, 5]")
    if not (0.0 <= float(b_cfg.get("v8_lp_2a_max_tte_days", 14.0)) <= 365.0):
        raise ValueError("riskless_boxes.v8_lp_2a_max_tte_days must be in [0.0, 365.0]")
    if not (0.25 <= float(b_cfg.get("v8_lp_2a_rest_book_max_age_sec", 3.0)) <= 15.0):
        raise ValueError("riskless_boxes.v8_lp_2a_rest_book_max_age_sec must be in [0.25, 15.0]")
    if not (1 <= int(b_cfg.get("v8_lp_2a_max_concurrent_slots", 2)) <= 12):
        raise ValueError("riskless_boxes.v8_lp_2a_max_concurrent_slots must be in [1, 12]")
    if not (0.05 <= float(b_cfg.get("v8_lp_2a_max_total_nav_pct", 0.50)) <= 0.80):
        raise ValueError("riskless_boxes.v8_lp_2a_max_total_nav_pct must be in [0.05, 0.80]")
    if not (0.0 <= float(b_cfg.get("v8_lp_2a_weather_min_tte_hours", 0.0)) <= 168.0):
        raise ValueError("riskless_boxes.v8_lp_2a_weather_min_tte_hours must be in [0.0, 168.0]")
    if not (-0.05 <= float(b_cfg.get("v8_lp_2a_weather_short_tte_max_neg_floor", -0.0035)) <= 0.05):
        raise ValueError("riskless_boxes.v8_lp_2a_weather_short_tte_max_neg_floor must be in [-0.05, 0.05]")
    if not (60.0 <= float(b_cfg.get("v8_lp_2a_dual_buy_rotation_min_hold_sec", 900.0)) <= 7200.0):
        raise ValueError("riskless_boxes.v8_lp_2a_dual_buy_rotation_min_hold_sec must be in [60.0, 7200.0]")
    if not (30.0 <= float(b_cfg.get("v8_lp_2a_dual_buy_rotation_cooldown_sec", 300.0)) <= 3600.0):
        raise ValueError("riskless_boxes.v8_lp_2a_dual_buy_rotation_cooldown_sec must be in [30.0, 3600.0]")
    if not (1.1 <= float(b_cfg.get("v8_lp_2a_dual_buy_rotation_min_mult", 1.5)) <= 10.0):
        raise ValueError("riskless_boxes.v8_lp_2a_dual_buy_rotation_min_mult must be in [1.1, 10.0]")
    if not (0.10 <= float(b_cfg.get("v8_lp_2a_dual_buy_rotation_min_delta_usd", 0.75)) <= 20.0):
        raise ValueError("riskless_boxes.v8_lp_2a_dual_buy_rotation_min_delta_usd must be in [0.10, 20.0]")
    if not (0.25 <= float(b_cfg.get("v8_lp_2a_dual_buy_rotation_max_victim_usd", 2.5)) <= 25.0):
        raise ValueError("riskless_boxes.v8_lp_2a_dual_buy_rotation_max_victim_usd must be in [0.25, 25.0]")
    if not (0.10 <= float(b_cfg.get("v8_lp_2a_max_scratch_loss_usd", 1.50)) <= 25.0):
        raise ValueError("riskless_boxes.v8_lp_2a_max_scratch_loss_usd must be in [0.10, 25.0]")
    if not (0.950 <= float(b_cfg.get("r1_min_p_model_fillable", 0.965)) <= 0.999):
        raise ValueError("riskless_boxes.r1_min_p_model_fillable must be in [0.950, 0.999]")
    if not (1.0 <= float(b_cfg.get("r1_max_daily_loss_usd", 7.50)) <= 250.0):
        raise ValueError("riskless_boxes.r1_max_daily_loss_usd must be in [1.0, 250.0]")
    if b_cfg.get("b2_max_per_asset_direction_usd") is not None and not (
        0.0 <= float(b_cfg.get("b2_max_per_asset_direction_usd", 0.0)) <= 100.0
    ):
        raise ValueError("riskless_boxes.b2_max_per_asset_direction_usd must be in [0.0, 100.0]")
    if b_cfg.get("b2_max_same_direction_crypto_usd") is not None and not (
        0.0 <= float(b_cfg.get("b2_max_same_direction_crypto_usd", 0.0)) <= 200.0
    ):
        raise ValueError("riskless_boxes.b2_max_same_direction_crypto_usd must be in [0.0, 200.0]")
    if b_cfg.get("r1_anti_wipeout_max_nav_pct") is not None and not (
        0.0 <= float(b_cfg.get("r1_anti_wipeout_max_nav_pct", 0.0)) <= 0.05
    ):
        raise ValueError("riskless_boxes.r1_anti_wipeout_max_nav_pct must be in [0.0, 0.05]")
    if b_cfg.get("r1_anti_wipeout_hard_clip_usd") is not None and not (
        0.0 <= float(b_cfg.get("r1_anti_wipeout_hard_clip_usd", 0.0)) <= 500.0
    ):
        raise ValueError("riskless_boxes.r1_anti_wipeout_hard_clip_usd must be in [0.0, 500.0]")
    if b_cfg.get("bond1_subjective_max_per_market_usd") is not None and not (
        0.0 <= float(b_cfg.get("bond1_subjective_max_per_market_usd", 0.0)) <= 1000.0
    ):
        raise ValueError("riskless_boxes.bond1_subjective_max_per_market_usd must be in [0.0, 1000.0]")
    if not (1 <= int(b_cfg.get("mkr_lock1_max_concurrent_slots", 12)) <= 40):
        raise ValueError("riskless_boxes.mkr_lock1_max_concurrent_slots must be in [1, 40]")
    if not (4 <= int(b_cfg.get("sll_maker_max_concurrent_slots", 22)) <= 48):
        raise ValueError("riskless_boxes.sll_maker_max_concurrent_slots must be in [4, 48]")
    if not (0.980 <= float(b_cfg.get("bond1_max_resting_bid_px", 0.998)) <= 0.998):
        raise ValueError("riskless_boxes.bond1_max_resting_bid_px must be in [0.980, 0.998]")
    s_cfg = out.get("sizing_tiers", {})
    if not (8 <= int(s_cfg.get("max_total_slots", 26)) <= 80):
        raise ValueError("sizing_tiers.max_total_slots must be in [8, 80]")
    if not (0.996 <= float(b_cfg.get("bond1_fast_clinch_zerofee_max_bid_px", 0.998)) <= 0.998):
        raise ValueError("riskless_boxes.bond1_fast_clinch_zerofee_max_bid_px must be in [0.996, 0.998]")
    if not (0.990 <= float(b_cfg.get("bond1_postonly_maker_fast_clinch_max_bid_px", 0.998)) <= 0.999):
        raise ValueError("riskless_boxes.bond1_postonly_maker_fast_clinch_max_bid_px must be in [0.990, 0.999]")
    _uf60_raw = b_cfg.get("bond1_ultra_fast_60m_maker_max_bid_px", 0.998)
    if _uf60_raw is not None:
        if (
            isinstance(_uf60_raw, bool)
            or not isinstance(_uf60_raw, (int, float))
            or not math.isfinite(float(_uf60_raw))
            or not (0.950 <= float(_uf60_raw) <= 0.999)
        ):
            raise ValueError("riskless_boxes.bond1_ultra_fast_60m_maker_max_bid_px must be a finite float in [0.950, 0.999]")
    if not (300.0 <= float(b_cfg.get("bond1_fast_clinch_max_lockup_sec", 10800.0)) <= 14400.0):
        raise ValueError("riskless_boxes.bond1_fast_clinch_max_lockup_sec must be in [300.0, 14400.0]")
    if not (100.0 <= float(b_cfg.get("bond1_max_join_queue_usd", 350.0)) <= 1000.0):
        raise ValueError("riskless_boxes.bond1_max_join_queue_usd must be in [100.0, 1000.0]")
    if not (350.0 <= float(b_cfg.get("bond1_short_tte_max_join_l1_usd", 750.0)) <= 2000.0):
        raise ValueError("riskless_boxes.bond1_short_tte_max_join_l1_usd must be in [350.0, 2000.0]")
    if not (350.0 <= float(b_cfg.get("bond1_liquid_max_join_queue_usd", 1200.0)) <= 2500.0):
        raise ValueError("riskless_boxes.bond1_liquid_max_join_queue_usd must be in [350.0, 2500.0]")
    if not (0.0 <= float(b_cfg.get("sll_zero_ask_max_clip_usd", 13.0)) <= 250.0):
        raise ValueError("riskless_boxes.sll_zero_ask_max_clip_usd must be in [0.0, 250.0]")
    if not (0.0 <= float(b_cfg.get("sll_liquid_zero_ask_max_clip_usd", 32.0)) <= 500.0):
        raise ValueError("riskless_boxes.sll_liquid_zero_ask_max_clip_usd must be in [0.0, 500.0]")
    if not (200.0 <= float(b_cfg.get("sll_liquid_zero_ask_min_vol24_usd", 1000.0)) <= 100000.0):
        raise ValueError("riskless_boxes.sll_liquid_zero_ask_min_vol24_usd must be in [200.0, 100000.0]")
    if not (0.20 <= float(b_cfg.get("sll_liquid_zero_ask_min_idle_cash_pct", 0.35)) <= 0.80):
        raise ValueError("riskless_boxes.sll_liquid_zero_ask_min_idle_cash_pct must be in [0.20, 0.80]")
    if not (1 <= int(b_cfg.get("sll_liquid_zero_ask_max_active_slots", 12)) <= 24):
        raise ValueError("riskless_boxes.sll_liquid_zero_ask_max_active_slots must be in [1, 24]")
    if not (3600.0 <= float(b_cfg.get("sll_liquid_zero_ask_max_tte_sec", 43200.0)) <= 172800.0):
        raise ValueError("riskless_boxes.sll_liquid_zero_ask_max_tte_sec must be in [3600.0, 172800.0]")
    if not (5.0 <= float(b_cfg.get("gatling_scale_fast_gun_reserve_max_usd", 22.0)) <= 100.0):
        raise ValueError("riskless_boxes.gatling_scale_fast_gun_reserve_max_usd must be in [5.0, 100.0]")
    if not (0.01 <= float(b_cfg.get("gatling_scale_fast_gun_reserve_nav_pct", 0.085)) <= 0.35):
        raise ValueError("riskless_boxes.gatling_scale_fast_gun_reserve_nav_pct must be in [0.01, 0.35]")
    if not (5.0 <= float(b_cfg.get("sll_dead_book_max_hold_sec", 20.0)) <= 180.0):
        raise ValueError("riskless_boxes.sll_dead_book_max_hold_sec must be in [5.0, 180.0]")
    if not (30.0 <= float(b_cfg.get("sll_sticky_rank1_active_min_hold_sec", 120.0)) <= 1800.0):
        raise ValueError("riskless_boxes.sll_sticky_rank1_active_min_hold_sec must be in [30.0, 1800.0]")
    if not (1 <= int(b_cfg.get("bond1_fast_rotate_extra_repegs", 5)) <= 10):
        raise ValueError("riskless_boxes.bond1_fast_rotate_extra_repegs must be in [1, 10]")
    if not (25.0 <= float(b_cfg.get("carry_recycle_min_challenger_edge_bps", 80.0)) <= 500.0):
        raise ValueError("riskless_boxes.carry_recycle_min_challenger_edge_bps must be in [25.0, 500.0]")
    if not (5.0 <= float(b_cfg.get("carry_recycle_max_victim_bps_hr", 60.0)) <= 200.0):
        raise ValueError("riskless_boxes.carry_recycle_max_victim_bps_hr must be in [5.0, 200.0]")
    if not (1.25 <= float(b_cfg.get("carry_recycle_min_velocity_mult", 2.5)) <= 10.0):
        raise ValueError("riskless_boxes.carry_recycle_min_velocity_mult must be in [1.25, 10.0]")
    if not (10.0 <= float(b_cfg.get("carry_recycle_min_bps_hr_delta", 75.0)) <= 300.0):
        raise ValueError("riskless_boxes.carry_recycle_min_bps_hr_delta must be in [10.0, 300.0]")
    if not (0.15 <= float(b_cfg.get("instant_merge_r0_max_nav_pct", 0.35)) <= 0.45):
        raise ValueError("riskless_boxes.instant_merge_r0_max_nav_pct must be in [0.15, 0.45]")
    if not (0.15 <= float(b_cfg.get("short_horizon_r0_max_nav_pct", 0.25)) <= 0.30):
        raise ValueError("riskless_boxes.short_horizon_r0_max_nav_pct must be in [0.15, 0.30]")
    if not (5.0 <= float(b_cfg.get("v10_bounded_floor_maker_min_edge_bps", 12.0)) <= 100.0):
        raise ValueError("riskless_boxes.v10_bounded_floor_maker_min_edge_bps must be in [5.0, 100.0]")
    if not (64 <= int(b_cfg.get("dormant_ws_rescan_max_tokens", 1200)) <= 2400):
        raise ValueError("riskless_boxes.dormant_ws_rescan_max_tokens must be in [64, 2400]")
    if b_cfg.get("bond1_free_cash_pct_recovery") is not None and not (
        0.50 <= float(b_cfg.get("bond1_free_cash_pct_recovery", 0.90)) <= 0.95
    ):
        raise ValueError("riskless_boxes.bond1_free_cash_pct_recovery must be in [0.50, 0.95]")
    if b_cfg.get("bridged_zero_fee_cap_usd_recovery") is not None and not (
        20.0 <= float(b_cfg.get("bridged_zero_fee_cap_usd_recovery", 120.0)) <= 500.0
    ):
        raise ValueError("riskless_boxes.bridged_zero_fee_cap_usd_recovery must be in [20.0, 500.0]")
    if not (300.0 <= float(b_cfg.get("dormant_fast_rescan_max_age_sec", 5400.0)) <= 14400.0):
        raise ValueError("riskless_boxes.dormant_fast_rescan_max_age_sec must be in [300.0, 14400.0]")
    if not (64 <= int(b_cfg.get("alpha124_ws_watch_max_tokens", 1000)) <= 1500):
        raise ValueError("riskless_boxes.alpha124_ws_watch_max_tokens must be in [64, 1500]")
    if not (10 <= int(b_cfg.get("relayer_daily_entry_cap", 75)) <= 92):
        raise ValueError("riskless_boxes.relayer_daily_entry_cap must be in [10, 92]")
    if not (0.0 <= float(b_cfg.get("v8_lp_2a_min_daily_pool_usd", 0.0)) <= 500.0):
        raise ValueError("riskless_boxes.v8_lp_2a_min_daily_pool_usd must be in [0.0, 500.0]")
    if not (0.0 <= float(b_cfg.get("v8_lp_2a_min_est_daily_yield_usd", 0.0)) <= 100.0):
        raise ValueError("riskless_boxes.v8_lp_2a_min_est_daily_yield_usd must be in [0.0, 100.0]")
    if not (0.0 <= float(b_cfg.get("v8_lp_2a_max_slot_usd", 0.0)) <= 600.0):
        raise ValueError("riskless_boxes.v8_lp_2a_max_slot_usd must be in [0.0, 600.0]")
    if not (1.0 <= float(b_cfg.get("v8_ws_flash_split_max_clip_usd", 15.0)) <= 100.0):
        raise ValueError("riskless_boxes.v8_ws_flash_split_max_clip_usd must be in [1.0, 100.0]")
    if not (1.0 <= float(b_cfg.get("mode_4b_canary_clip_cap_usd", 15.0)) <= 100.0):
        raise ValueError("riskless_boxes.mode_4b_canary_clip_cap_usd must be in [1.0, 100.0]")
    _qm = str(b_cfg.get("v8_lp_2a_quote_mode", "SPLIT_SELL") or "SPLIT_SELL").strip().upper()
    if _qm not in {"SPLIT_SELL", "DUAL_BUY"}:
        raise ValueError("riskless_boxes.v8_lp_2a_quote_mode must be 'SPLIT_SELL' or 'DUAL_BUY'")
    b_cfg["v8_lp_2a_quote_mode"] = _qm
    if not (0 <= int(b_cfg.get("v8_lp_2a_in_spread_max_step_ticks", 0)) <= 3):
        raise ValueError("riskless_boxes.v8_lp_2a_in_spread_max_step_ticks must be in [0, 3]")
    if not (0 <= int(b_cfg.get("v8_lp_2a_defensive_behind_l1_ticks", 0)) <= 3):
        raise ValueError("riskless_boxes.v8_lp_2a_defensive_behind_l1_ticks must be in [0, 3]")
    if not (50.0 <= float(b_cfg.get("v8_lp_2a_min_bid_wall_3c_shares", 100.0)) <= 5000.0):
        raise ValueError("riskless_boxes.v8_lp_2a_min_bid_wall_3c_shares must be in [50.0, 5000.0]")
    if not (0.0 <= float(b_cfg.get("v8_lp_2a_min_below_bid_3c_shares", 0.0)) <= 5000.0):
        raise ValueError("riskless_boxes.v8_lp_2a_min_below_bid_3c_shares must be in [0.0, 5000.0]")
    if not (1 <= int(b_cfg.get("sp2_max_concurrent_intents_per_event", 3)) <= 12):
        raise ValueError("riskless_boxes.sp2_max_concurrent_intents_per_event must be in [1, 12]")
    _grad_crypto_evt = b_cfg.get("graduated_crypto_max_concurrent_intents_per_event", 0)
    if isinstance(_grad_crypto_evt, bool) or not (0 <= int(_grad_crypto_evt) <= 6):
        raise ValueError("riskless_boxes.graduated_crypto_max_concurrent_intents_per_event must be in [0, 6]")
    _sp2_over_margin = b_cfg.get("exempt_sp2_live_total_over_locked_margin_pts", 0.0)
    if isinstance(_sp2_over_margin, bool) or not (math.isfinite(float(_sp2_over_margin)) and 0.0 <= float(_sp2_over_margin) <= 20.0):
        raise ValueError("riskless_boxes.exempt_sp2_live_total_over_locked_margin_pts must be in [0.0, 20.0]")
    if not (500.0 <= float(b_cfg.get("v8_lp_2a_min_liquidity_hard_usd", 1000.0)) <= 50000.0):
        raise ValueError("riskless_boxes.v8_lp_2a_min_liquidity_hard_usd must be in [500.0, 50000.0]")
    if not (0.10 <= float(b_cfg.get("v8_lp_2a_quad_recenter_min_eff", 0.45)) <= 0.85):
        raise ValueError("riskless_boxes.v8_lp_2a_quad_recenter_min_eff must be in [0.10, 0.85]")
    if not (30.0 <= float(b_cfg.get("v8_lp_2a_quad_recenter_cooldown_sec", 120.0)) <= 1800.0):
        raise ValueError("riskless_boxes.v8_lp_2a_quad_recenter_cooldown_sec must be in [30.0, 1800.0]")
    if not (20.0 <= float(b_cfg.get("v8_lp_2a_min_ahead_shares", 100.0)) <= 5000.0):
        raise ValueError("riskless_boxes.v8_lp_2a_min_ahead_shares must be in [20.0, 5000.0]")
    if not (0.0 <= float(b_cfg.get("v8_lp_2a_min_shield_days", 0.15)) <= 10.0):
        raise ValueError("riskless_boxes.v8_lp_2a_min_shield_days must be in [0.0, 10.0]")
    if not (0.010 <= float(b_cfg.get("v8_lp_2a_max_4x_sweep_drop", 0.035)) <= 0.150):
        raise ValueError("riskless_boxes.v8_lp_2a_max_4x_sweep_drop must be in [0.010, 0.150]")
    if not (0.005 <= float(b_cfg.get("v8_lp_2a_max_1h_price_change", 0.015)) <= 0.100):
        raise ValueError("riskless_boxes.v8_lp_2a_max_1h_price_change must be in [0.005, 0.100]")
    if not (0.005 <= float(b_cfg.get("v8_lp_2a_max_1d_price_change", 0.030)) <= 0.200):
        raise ValueError("riskless_boxes.v8_lp_2a_max_1d_price_change must be in [0.005, 0.200]")
    if not (0.010 <= float(b_cfg.get("v8_lp_2a_max_1w_price_change", 0.080)) <= 0.300):
        raise ValueError("riskless_boxes.v8_lp_2a_max_1w_price_change must be in [0.010, 0.300]")
    if not (0.010 <= float(b_cfg.get("v8_lp_2a_max_rolling_1h_range", 0.025)) <= 0.150):
        raise ValueError("riskless_boxes.v8_lp_2a_max_rolling_1h_range must be in [0.010, 0.150]")
    if not (0.0 <= float(b_cfg.get("v8_lp_2a_max_fee5_vol_eff_usd", 600.0)) <= 25000.0):
        raise ValueError("riskless_boxes.v8_lp_2a_max_fee5_vol_eff_usd must be in [0.0, 25000.0]")
    if not (1000.0 <= float(b_cfg.get("v8_lp_2a_negrisk_min_liquidity_usd", 5000.0)) <= 100000.0):
        raise ValueError("riskless_boxes.v8_lp_2a_negrisk_min_liquidity_usd must be in [1000.0, 100000.0]")
    if not (0.010 <= float(b_cfg.get("v8_lp_2a_negrisk_max_1w_price_change", 0.050)) <= 0.250):
        raise ValueError("riskless_boxes.v8_lp_2a_negrisk_max_1w_price_change must be in [0.010, 0.250]")
    if not (300.0 <= float(b_cfg.get("v8_lp_2a_post_fill_market_cooldown_sec", 21600.0)) <= 172800.0):
        raise ValueError("riskless_boxes.v8_lp_2a_post_fill_market_cooldown_sec must be in [300.0, 172800.0]")
    if not (300.0 <= float(b_cfg.get("v8_lp_2a_post_fill_severe_cooldown_sec", 86400.0)) <= 259200.0):
        raise ValueError("riskless_boxes.v8_lp_2a_post_fill_severe_cooldown_sec must be in [300.0, 259200.0]")
    if not (300.0 <= float(b_cfg.get("v8_lp_2a_post_fill_cluster_cooldown_sec", 7200.0)) <= 86400.0):
        raise ValueError("riskless_boxes.v8_lp_2a_post_fill_cluster_cooldown_sec must be in [300.0, 86400.0]")
    if not (0.020 <= float(b_cfg.get("v8_lp_2a_vacuum_spread_threshold", 0.040)) <= 0.150):
        raise ValueError("riskless_boxes.v8_lp_2a_vacuum_spread_threshold must be in [0.020, 0.150]")
    if not (30.0 <= float(b_cfg.get("v8_lp_2a_vacuum_hold_be_sec", 180.0)) <= 1800.0):
        raise ValueError("riskless_boxes.v8_lp_2a_vacuum_hold_be_sec must be in [30.0, 1800.0]")
    if not (120.0 <= float(b_cfg.get("v8_lp_2a_vacuum_max_workout_sec", 900.0)) <= 7200.0):
        raise ValueError("riskless_boxes.v8_lp_2a_vacuum_max_workout_sec must be in [120.0, 7200.0]")
    if not (5.0 <= float(b_cfg.get("v8_lp_2a_calm_tight_bounce_sec", 45.0)) <= 600.0):
        raise ValueError("riskless_boxes.v8_lp_2a_calm_tight_bounce_sec must be in [5.0, 600.0]")
    if not (5.0 <= float(b_cfg.get("domain_b_rebate_maker_cap_usd", 20.0)) <= 400.0):
        raise ValueError("riskless_boxes.domain_b_rebate_maker_cap_usd must be in [5.0, 400.0]")
    if not (1 <= int(b_cfg.get("domain_b_rebate_maker_max_slots", 2)) <= 8):
        raise ValueError("riskless_boxes.domain_b_rebate_maker_max_slots must be in [1, 8]")
    _db_mode = str(b_cfg.get("domain_b_rebate_maker_mode", "SHIELDED_TWO_SIDED_L1") or "SHIELDED_TWO_SIDED_L1").strip().upper()
    if _db_mode not in {"SHIELDED_TWO_SIDED_L1", "ONE_SIDED_OBI"}:
        raise ValueError("riskless_boxes.domain_b_rebate_maker_mode must be SHIELDED_TWO_SIDED_L1 or ONE_SIDED_OBI")
    b_cfg["domain_b_rebate_maker_mode"] = _db_mode
    if not (300.0 <= float(b_cfg.get("domain_b_rebate_maker_rt_timeout_sec", 7200.0)) <= 14400.0):
        raise ValueError("riskless_boxes.domain_b_rebate_maker_rt_timeout_sec must be in [300.0, 14400.0]")
    if not (0.015 <= float(b_cfg.get("domain_b_rebate_maker_rt_stop_usd", 0.030)) <= 0.060):
        raise ValueError("riskless_boxes.domain_b_rebate_maker_rt_stop_usd must be in [0.015, 0.060]")
    if not (1800.0 <= float(b_cfg.get("domain_b_rebate_maker_sports_min_pregame_sec", 7200.0)) <= 43200.0):
        raise ValueError("riskless_boxes.domain_b_rebate_maker_sports_min_pregame_sec must be in [1800.0, 43200.0]")
    if not (1.0 <= float(b_cfg.get("domain_b_rebate_maker_max_daily_loss_usd", 4.0)) <= 15.0):
        raise ValueError("riskless_boxes.domain_b_rebate_maker_max_daily_loss_usd must be in [1.0, 15.0]")
    if not (1.0 <= float(b_cfg.get("domain_b_rebate_maker_max_daily_gross_loss_usd", 6.0)) <= 20.0):
        raise ValueError("riskless_boxes.domain_b_rebate_maker_max_daily_gross_loss_usd must be in [1.0, 20.0]")
    if not (1 <= int(b_cfg.get("domain_b_rebate_maker_max_daily_losses", 3)) <= 10):
        raise ValueError("riskless_boxes.domain_b_rebate_maker_max_daily_losses must be in [1, 10]")
    if not (0.005 <= float(b_cfg.get("barbell_canary_max_nav_pct", 0.030)) <= 0.15):
        raise ValueError("riskless_boxes.barbell_canary_max_nav_pct must be in [0.005, 0.15]")
    if not (0.02 <= float(b_cfg.get("barbell_max_open_nav_pct", 0.150)) <= 0.95):
        raise ValueError("riskless_boxes.barbell_max_open_nav_pct must be in [0.02, 0.95]")
    if not (1 <= int(b_cfg.get("barbell_max_open_slots", 4)) <= 36):
        raise ValueError("riskless_boxes.barbell_max_open_slots must be in [1, 36]")
    if not (1 <= int(b_cfg.get("barbell_max_resting_quotes", 8)) <= 30):
        raise ValueError("riskless_boxes.barbell_max_resting_quotes must be in [1, 30]")
    if not (0.35 <= float(b_cfg.get("r0_graduated_max_open_nav_pct", 0.880)) <= 0.92):
        raise ValueError("riskless_boxes.r0_graduated_max_open_nav_pct must be in [0.35, 0.92]")
    if not (4 <= int(b_cfg.get("r0_graduated_max_open_slots", 24)) <= 48):
        raise ValueError("riskless_boxes.r0_graduated_max_open_slots must be in [4, 48]")
    if not (4 <= int(b_cfg.get("r0_graduated_max_resting_quotes", 16)) <= 36):
        raise ValueError("riskless_boxes.r0_graduated_max_resting_quotes must be in [4, 36]")
    if not (0.005 <= float(b_cfg.get("directional_canary_max_nav_pct", 0.030)) <= 0.10):
        raise ValueError("riskless_boxes.directional_canary_max_nav_pct must be in [0.005, 0.10]")
    if not (0.02 <= float(b_cfg.get("directional_max_open_nav_pct", 0.150)) <= 0.45):
        raise ValueError("riskless_boxes.directional_max_open_nav_pct must be in [0.02, 0.45]")
    if not (1 <= int(b_cfg.get("directional_max_open_slots", 4)) <= 12):
        raise ValueError("riskless_boxes.directional_max_open_slots must be in [1, 12]")
    if not (1.0 <= float(b_cfg.get("graduated_tournament_daily_net_loss_usd", 7.50)) <= 100.0):
        raise ValueError("riskless_boxes.graduated_tournament_daily_net_loss_usd must be in [1.0, 100.0]")
    if not (1.0 <= float(b_cfg.get("graduated_tournament_daily_gross_loss_usd", 12.00)) <= 150.0):
        raise ValueError("riskless_boxes.graduated_tournament_daily_gross_loss_usd must be in [1.0, 150.0]")
    _gt_net_pct_raw = b_cfg.get("graduated_tournament_daily_net_loss_nav_pct", 0.0)
    if isinstance(_gt_net_pct_raw, bool) or not (math.isfinite(float(_gt_net_pct_raw)) and 0.0 <= float(_gt_net_pct_raw) <= 0.25):
        raise ValueError("riskless_boxes.graduated_tournament_daily_net_loss_nav_pct must be in [0.0, 0.25]")
    _gt_gross_pct_raw = b_cfg.get("graduated_tournament_daily_gross_loss_nav_pct", 0.0)
    if isinstance(_gt_gross_pct_raw, bool) or not (math.isfinite(float(_gt_gross_pct_raw)) and 0.0 <= float(_gt_gross_pct_raw) <= 0.40):
        raise ValueError("riskless_boxes.graduated_tournament_daily_gross_loss_nav_pct must be in [0.0, 0.40]")
    _bb_clv_raw = b_cfg.get("barbell_min_clv_bps_for_graduation", 0.0)
    if isinstance(_bb_clv_raw, bool) or not (math.isfinite(float(_bb_clv_raw)) and 0.0 <= float(_bb_clv_raw) <= 2000.0):
        raise ValueError("riskless_boxes.barbell_min_clv_bps_for_graduation must be in [0.0, 2000.0]")
    _bb_mtm_h_raw = b_cfg.get("barbell_disable_mtm_stop_loss_short_tte_hours", 0.0)
    if isinstance(_bb_mtm_h_raw, bool) or not (math.isfinite(float(_bb_mtm_h_raw)) and 0.0 <= float(_bb_mtm_h_raw) <= 168.0):
        raise ValueError("riskless_boxes.barbell_disable_mtm_stop_loss_short_tte_hours must be in [0.0, 168.0]")
    _bb_hwm_th_raw = b_cfg.get("barbell_hwm_throttle_dd_pct", 0.0)
    if isinstance(_bb_hwm_th_raw, bool) or not (math.isfinite(float(_bb_hwm_th_raw)) and 0.0 <= float(_bb_hwm_th_raw) <= 0.50):
        raise ValueError("riskless_boxes.barbell_hwm_throttle_dd_pct must be in [0.0, 0.50]")
    _bb_hwm_ps_raw = b_cfg.get("barbell_hwm_pause_dd_pct", 0.0)
    if isinstance(_bb_hwm_ps_raw, bool) or not (math.isfinite(float(_bb_hwm_ps_raw)) and 0.0 <= float(_bb_hwm_ps_raw) <= 0.60):
        raise ValueError("riskless_boxes.barbell_hwm_pause_dd_pct must be in [0.0, 0.60]")
    _bb_hwm_rst_raw = b_cfg.get("barbell_hwm_reset_ts", 0.0)
    if isinstance(_bb_hwm_rst_raw, bool) or not (math.isfinite(float(_bb_hwm_rst_raw)) and float(_bb_hwm_rst_raw) >= 0.0):
        raise ValueError("riskless_boxes.barbell_hwm_reset_ts must be >= 0.0")
    _bb_hwm_cfm_raw = b_cfg.get("barbell_hwm_ratchet_confirm_sec", 90.0)
    if isinstance(_bb_hwm_cfm_raw, bool) or not (math.isfinite(float(_bb_hwm_cfm_raw)) and 0.0 <= float(_bb_hwm_cfm_raw) <= 600.0):
        raise ValueError("riskless_boxes.barbell_hwm_ratchet_confirm_sec must be in [0.0, 600.0]")
    if not (1 <= int(b_cfg.get("graduated_tournament_max_daily_losses_per_sleeve", 3)) <= 10):
        raise ValueError("riskless_boxes.graduated_tournament_max_daily_losses_per_sleeve must be in [1, 10]")
    if not (10.0 <= float(b_cfg.get("graduated_tournament_signal_max_age_sec", 90.0)) <= 600.0):
        raise ValueError("riskless_boxes.graduated_tournament_signal_max_age_sec must be in [10.0, 600.0]")
    if not (0.0 <= float(b_cfg.get("non_r0_max_per_factor_direction_usd", 0.0)) <= 1000.0):
        raise ValueError("riskless_boxes.non_r0_max_per_factor_direction_usd must be in [0.0, 1000.0]")
    if not (0.0 <= float(b_cfg.get("non_r0_max_per_factor_direction_nav_pct", 0.0)) <= 0.50):
        raise ValueError("riskless_boxes.non_r0_max_per_factor_direction_nav_pct must be in [0.0, 0.50]")
    if not (0.0 <= float(b_cfg.get("non_r0_max_total_open_exposure_usd", 0.0)) <= 5000.0):
        raise ValueError("riskless_boxes.non_r0_max_total_open_exposure_usd must be in [0.0, 5000.0]")
    if not (0.0 <= float(b_cfg.get("non_r0_max_total_open_exposure_nav_pct", 0.0)) <= 0.95):
        raise ValueError("riskless_boxes.non_r0_max_total_open_exposure_nav_pct must be in [0.0, 0.95]")
    if not (0.0 <= float(b_cfg.get("non_r0_max_per_macro_factor_usd", 0.0)) <= 2000.0):
        raise ValueError("riskless_boxes.non_r0_max_per_macro_factor_usd must be in [0.0, 2000.0]")
    _mf_pct_raw = b_cfg.get("non_r0_max_per_macro_factor_nav_pct", 0.0)
    if isinstance(_mf_pct_raw, bool) or not (math.isfinite(float(_mf_pct_raw)) and 0.0 <= float(_mf_pct_raw) <= 0.95):
        raise ValueError("riskless_boxes.non_r0_max_per_macro_factor_nav_pct must be in [0.0, 0.95]")
    if not (1.00 <= float(b_cfg.get("s2_negrisk_presplit_yes_min_ask_sum", 1.045)) <= 1.50):
        raise ValueError("riskless_boxes.s2_negrisk_presplit_yes_min_ask_sum must be in [1.00, 1.50]")
    if not (0.95 <= float(b_cfg.get("s2_negrisk_presplit_yes_min_bid_sum", 1.015)) <= 1.50):
        raise ValueError("riskless_boxes.s2_negrisk_presplit_yes_min_bid_sum must be in [0.95, 1.50]")
    if not (1.0 <= float(b_cfg.get("s2_negrisk_presplit_yes_max_clip_usd", 15.0)) <= 500.0):
        raise ValueError("riskless_boxes.s2_negrisk_presplit_yes_max_clip_usd must be in [1.0, 500.0]")
    if not (1.0 <= float(b_cfg.get("barbell_t2c_max_tte_days", 14.0)) <= 90.0):
        raise ValueError("riskless_boxes.barbell_t2c_max_tte_days must be in [1.0, 90.0]")
    if not (1.0 <= float(b_cfg.get("barbell_t5_max_tte_days", 30.5)) <= 90.0):
        raise ValueError("riskless_boxes.barbell_t5_max_tte_days must be in [1.0, 90.0]")
    if not (1.0 <= float(b_cfg.get("barbell_crypto_convex_max_tte_days", 14.5)) <= 30.5):
        raise ValueError("riskless_boxes.barbell_crypto_convex_max_tte_days must be in [1.0, 30.5]")
    if not (0.5 <= float(b_cfg.get("barbell_t4b_maker_max_tte_days", 5.0)) <= 30.5):
        raise ValueError("riskless_boxes.barbell_t4b_maker_max_tte_days must be in [0.5, 30.5]")
    if not (0.5 <= float(b_cfg.get("barbell_dn_smile_max_tte_days", 5.0)) <= 30.5):
        raise ValueError("riskless_boxes.barbell_dn_smile_max_tte_days must be in [0.5, 30.5]")
    _r0_cf_raw = b_cfg.get("r0_cash_floor_reserve_usd", 10.0)
    if isinstance(_r0_cf_raw, bool) or not (math.isfinite(float(_r0_cf_raw)) and 0.0 <= float(_r0_cf_raw) <= 50.0):
        raise ValueError("riskless_boxes.r0_cash_floor_reserve_usd must be in [0.0, 50.0]")
    _t4c_sw_raw = b_cfg.get("t4c_bl_skew_weight", 1.0)
    if isinstance(_t4c_sw_raw, bool) or not (math.isfinite(float(_t4c_sw_raw)) and 0.0 <= float(_t4c_sw_raw) <= 1.0):
        raise ValueError("riskless_boxes.t4c_bl_skew_weight must be in [0.0, 1.0]")
    _t4c_sm_raw = b_cfg.get("t4c_bl_skew_max_abs", 1.0)
    if isinstance(_t4c_sm_raw, bool) or not (math.isfinite(float(_t4c_sm_raw)) and 0.0 <= float(_t4c_sm_raw) <= 1.0):
        raise ValueError("riskless_boxes.t4c_bl_skew_max_abs must be in [0.0, 1.0]")
    if not (1.0 <= float(b_cfg.get("graduated_track_fast_fail_max_drawdown_usd", 10.0)) <= 250.0):
        raise ValueError("riskless_boxes.graduated_track_fast_fail_max_drawdown_usd must be in [1.0, 250.0]")
    if not (1 <= int(b_cfg.get("graduated_track_fast_fail_max_consecutive_losses", 3)) <= 10):
        raise ValueError("riskless_boxes.graduated_track_fast_fail_max_consecutive_losses must be in [1, 10]")
    if not (0.10 <= float(b_cfg.get("graduated_early_tp_min_roi", 0.40)) <= 3.00):
        raise ValueError("riskless_boxes.graduated_early_tp_min_roi must be in [0.10, 3.00]")
    if not (0.02 <= float(b_cfg.get("graduated_early_tp_min_gain_px", 0.08)) <= 0.50):
        raise ValueError("riskless_boxes.graduated_early_tp_min_gain_px must be in [0.02, 0.50]")
    if not (0.005 <= float(b_cfg.get("graduated_early_tp_fair_edge_margin", 0.02)) <= 0.20):
        raise ValueError("riskless_boxes.graduated_early_tp_fair_edge_margin must be in [0.005, 0.20]")
    if not (0.80 <= float(b_cfg.get("graduated_early_tp_near_par_bid", 0.92)) <= 0.99):
        raise ValueError("riskless_boxes.graduated_early_tp_near_par_bid must be in [0.80, 0.99]")
    if not (60.0 <= float(b_cfg.get("graduated_early_tp_quote_ttl_sec", 600.0)) <= 3600.0):
        raise ValueError("riskless_boxes.graduated_early_tp_quote_ttl_sec must be in [60.0, 3600.0]")
    if not (1 <= int(b_cfg.get("barbell_t5b_max_resting_quotes", 6)) <= 20):
        raise ValueError("riskless_boxes.barbell_t5b_max_resting_quotes must be in [1, 20]")
    if not (0.05 <= float(b_cfg.get("graduated_kelly_mult", 0.32)) <= 1.00):
        raise ValueError("riskless_boxes.graduated_kelly_mult must be in [0.05, 1.00]")
    if not (0.25 <= float(b_cfg.get("graduated_kelly_edge_shrinkage", 0.80)) <= 1.00):
        raise ValueError("riskless_boxes.graduated_kelly_edge_shrinkage must be in [0.25, 1.00]")
    if not (0.0 <= float(b_cfg.get("graduated_kelly_corr_rho", 0.60)) <= 2.00):
        raise ValueError("riskless_boxes.graduated_kelly_corr_rho must be in [0.0, 2.00]")
    if not (0.005 <= float(b_cfg.get("graduated_kelly_min_nav_pct_default", 0.025)) <= 0.15):
        raise ValueError("riskless_boxes.graduated_kelly_min_nav_pct_default must be in [0.005, 0.15]")
    _k_min_ov = b_cfg.get("graduated_kelly_min_nav_pct_overrides")
    if isinstance(_k_min_ov, dict):
        for _km_k, _km_v in _k_min_ov.items():
            _km_hi = 0.35 if _is_pure_r0_barbell_override_key(str(_km_k)) else 0.15
            if not (0.005 <= float(_km_v) <= _km_hi):
                raise ValueError(f"riskless_boxes.graduated_kelly_min_nav_pct_overrides[{_km_k}] must be in [0.005, {_km_hi}]")
    if not (0.0 <= float(b_cfg.get("graduated_minor_salvage_strike_exempt_usd", 0.0)) <= 25.0):
        raise ValueError("riskless_boxes.graduated_minor_salvage_strike_exempt_usd must be in [0.0, 25.0]")
    if not (0.0 <= float(b_cfg.get("graduated_minor_salvage_strike_exempt_nav_pct", 0.0)) <= 0.05):
        raise ValueError("riskless_boxes.graduated_minor_salvage_strike_exempt_nav_pct must be in [0.0, 0.05]")
    if not (0.25 <= float(b_cfg.get("graduated_partial_tp_runner_tp1_frac", 0.50)) <= 0.80):
        raise ValueError("riskless_boxes.graduated_partial_tp_runner_tp1_frac must be in [0.25, 0.80]")
    if not (0.01 <= float(b_cfg.get("graduated_partial_tp_runner_salvage_edge", 0.025)) <= 0.08):
        raise ValueError("riskless_boxes.graduated_partial_tp_runner_salvage_edge must be in [0.01, 0.08]")
    if not (0.10 <= float(b_cfg.get("graduated_partial_tp_runner_max_entry_px", 1.0)) <= 1.00):
        raise ValueError("riskless_boxes.graduated_partial_tp_runner_max_entry_px must be in [0.10, 1.00]")
    if not (300.0 <= float(b_cfg.get("graduated_post_early_tp_lockout_sec", 86400.0)) <= 172800.0):
        raise ValueError("riskless_boxes.graduated_post_early_tp_lockout_sec must be in [300.0, 172800.0]")
    if not (300.0 <= float(b_cfg.get("graduated_early_tp_reentry_min_wait_sec", 900.0)) <= 86400.0):
        raise ValueError("riskless_boxes.graduated_early_tp_reentry_min_wait_sec must be in [300.0, 86400.0]")
    if not (0.0 <= float(b_cfg.get("graduated_early_tp_reentry_min_pullback_px", 0.0)) <= 0.25):
        raise ValueError("riskless_boxes.graduated_early_tp_reentry_min_pullback_px must be in [0.0, 0.25]")
    if not (0.01 <= float(b_cfg.get("barbell_t5b_weather_max_nav_pct", 0.035)) <= 0.10):
        raise ValueError("riskless_boxes.barbell_t5b_weather_max_nav_pct must be in [0.01, 0.10]")
    for _t5b_se_k in (
        "barbell_t5b_sports_max_nav_pct",
        "barbell_t5b_macro_max_nav_pct",
        "barbell_t5b_props_max_nav_pct",
    ):
        if not (0.005 <= float(b_cfg.get(_t5b_se_k, 0.030)) <= 0.08):
            raise ValueError(f"riskless_boxes.{_t5b_se_k} must be in [0.005, 0.08]")
    if not (1 <= int(b_cfg.get("graduated_max_weather_positions_per_city_day", 1)) <= 6):
        raise ValueError("riskless_boxes.graduated_max_weather_positions_per_city_day must be in [1, 6]")
    _d1_dm_raw = b_cfg.get("d1_min_depth_mult_gate", 2.25)
    if isinstance(_d1_dm_raw, bool) or not (math.isfinite(float(_d1_dm_raw)) and 1.0 <= float(_d1_dm_raw) <= 10.0):
        raise ValueError("riskless_boxes.d1_min_depth_mult_gate must be in [1.0, 10.0]")
    _bnd_raw = b_cfg.get("barbell_net_delta_crypto_cap_usd", 16.0)
    if isinstance(_bnd_raw, bool) or not (math.isfinite(float(_bnd_raw)) and 4.0 <= float(_bnd_raw) <= 200.0):
        raise ValueError("riskless_boxes.barbell_net_delta_crypto_cap_usd must be in [4.0, 200.0]")
    _bnd_pct_raw = b_cfg.get("barbell_net_delta_crypto_cap_nav_pct", 0.0)
    if isinstance(_bnd_pct_raw, bool) or not (math.isfinite(float(_bnd_pct_raw)) and 0.0 <= float(_bnd_pct_raw) <= 0.50):
        raise ValueError("riskless_boxes.barbell_net_delta_crypto_cap_nav_pct must be in [0.0, 0.50]")
    _bsl_dd_raw = b_cfg.get("barbell_stop_loss_max_drawdown_pct", 0.25)
    if isinstance(_bsl_dd_raw, bool) or not (math.isfinite(float(_bsl_dd_raw)) and 0.05 <= float(_bsl_dd_raw) <= 0.90):
        raise ValueError("riskless_boxes.barbell_stop_loss_max_drawdown_pct must be in [0.05, 0.90]")
    _bsl_px_raw = b_cfg.get("barbell_stop_loss_min_bid_px", 0.03)
    if isinstance(_bsl_px_raw, bool) or not (math.isfinite(float(_bsl_px_raw)) and 0.01 <= float(_bsl_px_raw) <= 0.20):
        raise ValueError("riskless_boxes.barbell_stop_loss_min_bid_px must be in [0.01, 0.20]")
    _bsl_sz_raw = b_cfg.get("barbell_stop_loss_min_bid_size", 5.0)
    if isinstance(_bsl_sz_raw, bool) or not (math.isfinite(float(_bsl_sz_raw)) and 1.0 <= float(_bsl_sz_raw) <= 100.0):
        raise ValueError("riskless_boxes.barbell_stop_loss_min_bid_size must be in [1.0, 100.0]")
    _ccl_raw = b_cfg.get("cal_cond_max_lockup_hours", 120.0)
    if isinstance(_ccl_raw, bool) or not (math.isfinite(float(_ccl_raw)) and 24.0 <= float(_ccl_raw) <= 240.0):
        raise ValueError("riskless_boxes.cal_cond_max_lockup_hours must be in [24.0, 240.0]")
    b_cfg["d1_reject_sequential_fok_live"] = bool(b_cfg.get("d1_reject_sequential_fok_live", True))
    for _bk_bool in (
        "single_leg_post_clinch_only_mode",
        "barbell_enforce_maker_only_bucket2",
        "allow_graduated_v14_bleed_shield_domain_a_promotion",
        "enable_barbell_graduated_live",
        "enable_directional_graduated_live",
        "enable_s2_negrisk_presplit_yes_live",
        "enable_graduated_early_tp_recycling",
        "graduated_ignore_shadow_suggested_notional_cap",
        "graduated_isolate_t5b_subdomain_breakers",
        "graduated_enable_partial_tp_runner",
        "v8_lp_2a_enable_tight_qmin_offset",
        "v8_lp_2a_enable_calm_in_spread_step_in",
        "v8_lp_2a_enable_quad_recenter",
        "v8_lp_2a_block_weather_markets",
        "v8_lp_2a_enable_domain_a_jump_filter",
        "v8_lp_2a_enable_adjusted_midpoint_and_tight_ub",
        "v8_lp_2a_enable_ultra_dead_l1_join",
        "v8_lp_2a_enable_offpeak_weekend_l1",
        "v8_lp_2a_enable_calm_fill_passive_merge_recovery",
        "v8_lp_2a_enable_clean_s4b_asymmetric_q",
        "v8_lp_2a_enable_inventory_bleed_shield",
        "v8_lp_2a_enable_vacuum_safe_exit",
        "v8_lp_2a_block_negrisk_markets",
        "v8_lp_2a_block_fee5_negrisk",
        "enable_domain_b_rebate_maker_live",
        "domain_b_rebate_maker_enable_opposing_leg_merge_exit",
        "s2_disable_tier3_live_taker",
        "v8_lp_2a_enable_concave_kkt_allocation",
        "v8_lp_2a_enable_clob_rewards_deep_discovery",
    ):
        b_cfg[_bk_bool] = bool(b_cfg.get(_bk_bool, False))
    return out


AUTO_GRAD_OVERLAY_PATH = PIPELINE_ROOT / "data/polymarket/auto_grad_config_overlay.json"


def _apply_auto_grad_overlay_dict(
    base_raw: Dict[str, Any],
    overlay_raw: Dict[str, Any],
    *,
    approvals_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Merges runtime auto-grad overlay (section dicts, dotted deltas, paused sleeve edits) onto base config."""
    merged = copy.deepcopy(base_raw)
    if not isinstance(overlay_raw, dict):
        return merged
    _base_rb = base_raw.get("riskless_boxes") if isinstance(base_raw.get("riskless_boxes"), dict) else {}
    # PCL-041: Legacy Domain A tracks remain frozen by F1; ONLY `27_A7_ZERO_BLEED_SHIELD` may unfreeze
    # when base config permits AND overlay explicitly names it AND PermissionGate finds valid human approval!
    _v14_shield_unfreeze_ok = False
    if (
        bool(_base_rb.get("allow_graduated_v14_bleed_shield_domain_a_promotion", False))
        and overlay_raw.get("domain_a_frozen") is False
        and str(overlay_raw.get("domain_a_approved_winner_track") or "").strip() == "27_A7_ZERO_BLEED_SHIELD"
    ):
        try:
            from src.paa_os.permissions import has_explicit_operator_approval

            _ok_ap, _ = has_explicit_operator_approval(
                "NEW_LIVE_TRADING_ACTIVATION",
                approvals_dir=approvals_dir,
            )
            _v14_shield_unfreeze_ok = bool(_ok_ap)
        except Exception:
            _v14_shield_unfreeze_ok = False

    _freeze_dom_a = (
        False
        if _v14_shield_unfreeze_ok
        else (
            bool(_base_rb.get("freeze_domain_a_auto_graduation", False))
            or bool(overlay_raw.get("domain_a_frozen", False))
        )
    )
    _base_paused = list(_base_rb.get("paused_riskless_sleeves") or [])
    _base_paused_upper = {str(x).strip().upper() for x in _base_paused if str(x).strip()}
    _lp2a_locked_disabled = (
        False
        if _v14_shield_unfreeze_ok
        else (
            _freeze_dom_a
            or (_base_rb.get("enable_v8_lp_2a_cover_floor_complete_set") is False)
            or ("LP_2A_COVER_FLOOR_COMPLETE_SET" in _base_paused_upper)
        )
    )
    _s2_locked_disabled = (
        bool(_base_rb.get("freeze_domain_a_auto_graduation", False))
        or (_base_rb.get("enable_s2_twap_lock_live") is False)
        or bool({"S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"} & _base_paused_upper)
    )
    _post_clinch_only_locked = bool(_base_rb.get("single_leg_post_clinch_only_mode", False))

    def _merge_paused_preserve_base(dst_rb: Dict[str, Any], incoming: Any) -> None:
        cur_p = list(dst_rb.get("paused_riskless_sleeves") or [])
        cur_up = {str(x).strip().upper() for x in cur_p if str(x).strip()}
        for _bp in _base_paused:
            _bp_s = str(_bp).strip()
            if _bp_s and _bp_s.upper() not in cur_up:
                cur_p.append(_bp_s)
                cur_up.add(_bp_s.upper())
        if _freeze_dom_a and "LP_2A_COVER_FLOOR_COMPLETE_SET" not in cur_up:
            cur_p.append("LP_2A_COVER_FLOOR_COMPLETE_SET")
            cur_up.add("LP_2A_COVER_FLOOR_COMPLETE_SET")
        if isinstance(incoming, list):
            for _inc in incoming:
                _inc_s = str(_inc).strip()
                if _inc_s and _inc_s.upper() not in cur_up:
                    cur_p.append(_inc_s)
                    cur_up.add(_inc_s.upper())
        dst_rb["paused_riskless_sleeves"] = cur_p

    def _is_dom_a_blocked_key(sub_k: str, val: Any) -> bool:
        sk = str(sub_k or "").strip().lower()
        if _post_clinch_only_locked:
            if sk == "single_leg_post_clinch_only_mode":
                return val is not True
            if sk in {
                "enable_barbell_graduated_live",
                "enable_directional_graduated_live",
                "enable_s2_negrisk_presplit_yes_live",
                "enable_two_leg_maker_anchor_boxes",
                "enable_c1_passive_maker_first",
                "enable_xm_passive_maker_canary",
                "enable_live_synth_split_router",
                "enable_zerofee1_mergeable_sweeper",
                "enable_nr_m1_dead_seed_fanout",
                "enable_esports1_bo3_intermission_box",
                "enable_esports1_intermission_hc_total_box",
                "enable_rt_mono1_scalar_ladders",
                "enable_clinched_dead_leg_split_sell",
            }:
                return val is not False
            if sk in {
                "barbell_graduated_tracks",
                "graduated_wave1_allowed_barbell_tracks",
                "directional_graduated_sleeves",
            }:
                return bool(val)
        if sk == "enable_s2_twap_lock_live" and _s2_locked_disabled:
            return val is not False
        if not _freeze_dom_a:
            return False
        if sk == "freeze_domain_a_auto_graduation":
            return not bool(val)
        if sk.startswith(("lp_2a_", "shadow_promoted_lp_track")):
            return True
        if sk.startswith(("v8_lp_2a_", "enable_v8_lp_2a_")) and val is not False:
            return True
        return False

    # Support nested section overrides (e.g. {"riskless_boxes": {...}})
    for sec_k, sec_v in overlay_raw.items():
        if sec_k in DEFAULT_HOLISTIC_CONFIG and isinstance(sec_v, dict):
            dst_sec = merged.setdefault(sec_k, {})
            if isinstance(dst_sec, dict):
                for fk, fv in sec_v.items():
                    if sec_k == "riskless_boxes":
                        if _is_dom_a_blocked_key(str(fk), fv):
                            continue
                        if str(fk).strip().lower() == "paused_riskless_sleeves" and (_freeze_dom_a or _s2_locked_disabled):
                            _merge_paused_preserve_base(dst_sec, fv)
                            continue
                    dst_sec[fk] = copy.deepcopy(fv)
    # Support explicit dotted set_deltas
    set_deltas = overlay_raw.get("set_deltas")
    if isinstance(set_deltas, dict):
        for dk, dv in set_deltas.items():
            dk_s = str(dk)
            if dk_s.lower().startswith("riskless_boxes."):
                _sub_k = dk_s[len("riskless_boxes."):]
                if _is_dom_a_blocked_key(_sub_k, dv):
                    continue
                if _sub_k.strip().lower() == "paused_riskless_sleeves" and (_freeze_dom_a or _s2_locked_disabled):
                    _merge_paused_preserve_base(merged.setdefault("riskless_boxes", {}), dv)
                    continue
            parts = dk_s.split(".")
            if len(parts) >= 2:
                cur = merged
                for p in parts[:-1]:
                    nxt = cur.get(p)
                    if not isinstance(nxt, dict):
                        nxt = {}
                        cur[p] = nxt
                    cur = nxt
                cur[parts[-1]] = copy.deepcopy(dv)
    # Support explicit paused_riskless_sleeves removals/additions
    rm_sl = overlay_raw.get("remove_paused_riskless_sleeves") or []
    if rm_sl:
        _protected_paused = set(_base_paused_upper)
        if _v14_shield_unfreeze_ok:
            _protected_paused.discard("LP_2A_COVER_FLOOR_COMPLETE_SET")
        if _lp2a_locked_disabled:
            _protected_paused.add("LP_2A_COVER_FLOOR_COMPLETE_SET")
        if _s2_locked_disabled:
            _protected_paused.update({"S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"})
        rm_sl = [s for s in rm_sl if str(s).strip().upper() not in _protected_paused]
    add_sl = overlay_raw.get("add_paused_riskless_sleeves") or []
    if rm_sl or add_sl:
        rb = merged.setdefault("riskless_boxes", {})
        cur_p = list(rb.get("paused_riskless_sleeves") or [])
        rm_set = {str(s).strip().upper() for s in rm_sl if str(s).strip()}
        cur_p = [x for x in cur_p if str(x).strip().upper() not in rm_set]
        for s_add in add_sl:
            s_u = str(s_add).strip()
            if s_u and s_u.upper() not in {str(x).strip().upper() for x in cur_p}:
                cur_p.append(s_u)
        rb["paused_riskless_sleeves"] = cur_p
    return merged


class HotReloadConfigManager:
    """
    Zero-downtime configuration hot-reload manager (`st_mtime_ns` polling + `SIGHUP`).
    Watches BOTH base `config/polymarket_strategy_and_risk.json` AND runtime overlay
    `data/polymarket/auto_grad_config_overlay.json` (so code deploys never wipe graduated winners
    or resurrect rolled-back domains!). Fails closed on corrupt JSON or out-of-range edits.
    """

    def __init__(
        self,
        config_path: Optional[Path] = None,
        risk_config_path: Optional[Path] = None,
        poll_interval_sec: float = 2.0,
        on_reload: Optional[Callable[[Dict[str, Any]], None]] = None,
        overlay_path: Optional[Path] = None,
    ) -> None:
        self.config_path = Path(config_path) if config_path is not None else STRATEGY_CONFIG_PATH
        self.risk_config_path = Path(risk_config_path) if risk_config_path is not None else (
            PIPELINE_ROOT / "config/polymarket_risk_config.json"
        )
        # Only attach default production overlay when loading default production config (isolates unit tests!)
        if overlay_path is not None:
            self.overlay_path: Optional[Path] = Path(overlay_path)
        elif config_path is None:
            self.overlay_path = AUTO_GRAD_OVERLAY_PATH
        else:
            self.overlay_path = None
        self.poll_interval_sec = max(0.05, float(poll_interval_sec))
        self.on_reload = on_reload
        self._lock = threading.Lock()
        self._snapshot: Dict[str, Any] = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG)
        self._last_mtime_ns: int = -1
        self._last_file_sig: Tuple[int, int, int, int] = (-1, -1, -1, -1)
        self._last_rejected_sig: Tuple[int, int, int, int] = (-1, -1, -1, -1)
        self._last_risk_mtime_ns: int = -1
        self._last_risk_sig: Tuple[int, int] = (-1, -1)
        self._last_poll_mono: float = 0.0
        self._sighup_pending: bool = False
        self.reload_count: int = 0
        self.rejected_reload_count: int = 0
        self.maybe_reload(force=True)

    @property
    def snapshot(self) -> Dict[str, Any]:
        return self._snapshot

    def request_sighup_reload(self) -> None:
        self._sighup_pending = True

    def install_sighup_handler(self) -> bool:
        if not hasattr(signal, "SIGHUP"):
            return False
        try:
            signal.signal(signal.SIGHUP, lambda _sig, _frm: self.request_sighup_reload())
            return True
        except Exception:
            return False

    def maybe_reload(self, force: bool = False) -> Tuple[bool, Dict[str, Any]]:
        now_m = time.monotonic()
        if self._sighup_pending:
            force = True
            self._sighup_pending = False
        if not force and (now_m - self._last_poll_mono) < self.poll_interval_sec:
            return False, self._snapshot
        self._last_poll_mono = now_m

        with self._lock:
            changed = False
            if self.config_path.exists():
                try:
                    st = self.config_path.stat()
                    st_ns = st.st_mtime_ns
                    ov_ns, ov_sz = -1, -1
                    if self.overlay_path is not None and self.overlay_path.exists():
                        ov_st = self.overlay_path.stat()
                        ov_ns, ov_sz = ov_st.st_mtime_ns, ov_st.st_size
                    st_sig = (st.st_mtime_ns, st.st_size, ov_ns, ov_sz)
                except OSError:
                    st_ns = self._last_mtime_ns
                    st_sig = self._last_file_sig
                if force or st_sig != self._last_file_sig:
                    try:
                        raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                        if self.overlay_path is not None and self.overlay_path.exists():
                            ov_raw = json.loads(self.overlay_path.read_text(encoding="utf-8"))
                            if isinstance(ov_raw, dict) and ov_raw:
                                raw = _apply_auto_grad_overlay_dict(raw, ov_raw)
                        validated = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, raw)
                        prev_ver = self._snapshot.get("schema_version")
                        self._snapshot = validated
                        self._last_mtime_ns = st_ns
                        self._last_file_sig = st_sig
                        self._last_rejected_sig = (-1, -1, -1, -1)
                        self.reload_count += 1
                        changed = True
                        logger.info(
                            "[CONFIG_HOT_RELOAD] Applied validated snapshot %s (reload #%d, prev=%s) from %s%s",
                            validated.get("schema_version"),
                            self.reload_count,
                            prev_ver,
                            self.config_path,
                            f" + overlay {self.overlay_path}" if (self.overlay_path is not None and self.overlay_path.exists()) else "",
                        )
                    except Exception as exc:
                        if force or st_sig != self._last_rejected_sig:
                            self.rejected_reload_count += 1
                            self._last_rejected_sig = st_sig
                            logger.error(
                                "[CONFIG_HOT_RELOAD_REJECTED] Retaining previous valid snapshot; rejected %s: %s",
                                self.config_path,
                                exc,
                            )
            if self.risk_config_path.exists():
                try:
                    rst = self.risk_config_path.stat()
                    rst_sig = (rst.st_mtime_ns, rst.st_size)
                    if self._last_risk_sig == (-1, -1):
                        raw_rk = json.loads(self.risk_config_path.read_text(encoding="utf-8"))
                        if isinstance(raw_rk, dict):
                            self._risk_snapshot = raw_rk
                        self._last_risk_sig = rst_sig
                        self._last_risk_mtime_ns = rst.st_mtime_ns
                    elif rst_sig != self._last_risk_sig:
                        raw_rk = json.loads(self.risk_config_path.read_text(encoding="utf-8"))
                        if isinstance(raw_rk, dict):
                            self._risk_snapshot = raw_rk
                        self._last_risk_sig = rst_sig
                        self._last_risk_mtime_ns = rst.st_mtime_ns
                        changed = True
                except Exception as r_exc:
                    logger.debug("[CONFIG_HOT_RELOAD] Risk config stat/parse skipped: %s", r_exc)
            if changed and self.on_reload is not None:
                try:
                    self.on_reload(self._snapshot)
                except Exception as cb_exc:
                    logger.error("[CONFIG_HOT_RELOAD] Callback error: %s", cb_exc)
            return changed, self._snapshot

    @property
    def risk_snapshot(self) -> Dict[str, Any]:
        return getattr(self, "_risk_snapshot", None) or {}


GLOBAL_GOVERNANCE_MANAGER = HotReloadConfigManager()


def evaluate_ev_terminal_twap_t5_salvage(
    *,
    pos: Dict[str, Any],
    now_ts: float,
    tte_rem: float,
    spot_valid: bool,
    open_spot: float,
    spot_disp: float,
    sigma_valid: bool,
    candle_sigma: float,
    is_subhourly_pos: bool,
    is_5m_pos: bool,
    best_b: float,
    entry_px: float,
    v_spot_15s_pct: float,
    exit_fee_rate: float,
    fee_exp: float,
    twap_locked_mean: Optional[float] = None,
    twap_locked_weight: Optional[float] = None,
    current_spot: Optional[float] = None,
    is_live_auth: bool = True,
    cfg: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, float, Dict[str, float]]:
    """
    EV-Optimal Terminal TWAP Student-t(df=5) Exit Supervisor (`ev_terminal_twap_t5`).
    Replaces legacy Zone 1/2/3 heuristic spot stops (which had a 42.1% false winner-cutting rate AND missed
    1-5 bps 15m 60s-TWAP reversals) with calibrated fat-tailed survival probability + live CLOB bid confirmation:
      - Zero winner cuts across Purged Train / Validation / Sealed Holdout (0/19 vs 8/19 legacy).
      - Captures $0.30-$0.48 salvage on genuine 15m 60s-TWAP reversals inside [16s, 105s] BEFORE T-40s $0.00 bid pull.
    Returns `(salvage_triggered, wrong_side_pct, diagnostics)`.
    """
    sup_cfg = (cfg or GLOBAL_GOVERNANCE_MANAGER.snapshot).get("exit_supervisor", DEFAULT_HOLISTIC_CONFIG["exit_supervisor"])
    if not spot_valid or open_spot <= 0.0:
        pos.pop("opposite_breakout_start_ts", None)
        return False, 0.0, {}

    cush_signed = spot_disp / open_spot
    wrong_side_pct = (-cush_signed) * 100.0
    if wrong_side_pct <= 0.0:
        pos.pop("opposite_breakout_start_ts", None)
        return False, 0.0, {}

    pos_asset = str(pos.get("asset") or "BTC").upper()
    if sigma_valid and candle_sigma > 0.0:
        mult = math.sqrt(12.0) if is_5m_pos else (2.0 if is_subhourly_pos else 1.0)
        sigma_1h = candle_sigma * mult
    else:
        sigma_1h = 0.0050 if pos_asset == "BTC" else (0.0068 if pos_asset == "ETH" else 0.0085)

    jump_mult = float(sup_cfg.get("jump_sigma_mult", 1.45))
    basis_floor = float(sup_cfg.get("basis_sigma_floor", 0.00025))
    df_t = float(sup_cfg.get("student_t_df", 5.0))

    # Exact banked [T-60, t] Chainlink 60s-TWAP integral + Kemna-Vorst remaining variance inside final 60s
    eff_cush = cush_signed
    if is_subhourly_pos and 0.0 < tte_rem <= 60.0:
        alpha = (
            max(0.0, min(1.0, float(twap_locked_weight)))
            if twap_locked_weight is not None
            else max(0.0, min(1.0, (60.0 - tte_rem) / 60.0))
        )
        if twap_locked_mean is not None and float(twap_locked_mean) > 0.0 and current_spot is not None and float(current_spot) > 0.0:
            proj_twap = alpha * float(twap_locked_mean) + (1.0 - alpha) * float(current_spot)
            side_sign = 1.0 if str(pos.get("target_token") or "UP").upper() == "UP" else -1.0
            eff_cush = side_sign * ((proj_twap - open_spot) / open_spot)
        kv_rem_sec = max(1.0, ((1.0 - alpha) ** 2) * (tte_rem / 3.0))
        sig_eff = max(0.00018, jump_mult * sigma_1h * math.sqrt(kv_rem_sec / 3600.0) + basis_floor)
    else:
        sig_eff = max(basis_floor, jump_mult * sigma_1h * math.sqrt(max(tte_rem, 10.0) / 3600.0) + basis_floor)

    z_t5 = eff_cush / max(sig_eff, 1e-6)
    p_win_t5 = compute_unit_variance_student_t_cdf(z_t5, df=df_t)
    fee_ps = exit_fee_rate * ((best_b * (1.0 - best_b)) ** fee_exp) if (exit_fee_rate > 0.0 and 0.0 < best_b < 1.0) else 0.0
    v_salvage_net = max(0.0, best_b - fee_ps)

    ev_margin = float(sup_cfg.get("ev_salvage_margin", 0.04))
    max_drop = float(sup_cfg.get("max_salvage_bid_drop_from_entry", 0.24))
    t_min = float(sup_cfg.get("terminal_window_min_tte_sec", 16.0))
    t_term = float(sup_cfg.get("terminal_window_max_tte_sec", 105.0))
    t_mid = float(sup_cfg.get("mid_window_max_tte_sec", 180.0))
    min_bid = 0.08 if is_live_auth else 0.06

    salv_vol_mult = 1.0 if pos_asset == "BTC" else min(1.8, max(1.0, sigma_1h / 0.0050))
    bid_collapsed = best_b <= max(0.36, entry_px - max_drop) + 1e-6

    qualifies_arm = False
    qualifies_sustain = False
    req_duration = 999.0

    if t_min <= tte_rem <= t_term:
        # Terminal window (includes 15m 60s-TWAP lock): catches -0.5 to -5.0 bps reversals BEFORE T-40s $0.00 liquidity crisis!
        ev_positive = (v_salvage_net >= p_win_t5 + ev_margin) or (best_b <= 0.38 and p_win_t5 <= 0.28)
        qualifies_arm = (eff_cush <= -0.00005) and bid_collapsed and ev_positive
        qualifies_sustain = (eff_cush < 0.0) and bid_collapsed and (v_salvage_net >= p_win_t5 + 0.02 or best_b <= 0.38)
        req_duration = float(sup_cfg.get("terminal_hold_confirm_sec", 3.0))
    elif t_term < tte_rem <= t_mid:
        req_cush = 0.0006 * salv_vol_mult
        sustain_cush = 0.0004 * salv_vol_mult
        ev_positive = (v_salvage_net >= p_win_t5 + ev_margin) or (best_b <= 0.35 and p_win_t5 <= 0.38)
        qualifies_arm = (eff_cush <= -req_cush) and bid_collapsed and ev_positive
        qualifies_sustain = (eff_cush <= -sustain_cush) and bid_collapsed and (ev_positive or best_b <= 0.36)
        base_mid_dur = float(sup_cfg.get("mid_hold_confirm_sec", 8.0))
        if tte_rem <= 150.0 and wrong_side_pct >= 0.05 and best_b <= (entry_px - 0.22):
            req_duration = min(base_mid_dur, 3.0)
        elif v_spot_15s_pct <= -0.08 and best_b <= 0.42:
            req_duration = base_mid_dur * 0.50
        else:
            req_duration = base_mid_dur
        min_bid = 0.12 if is_live_auth else 0.08
    elif tte_rem > t_mid:
        # Early/mid candle: strictly protect rebounding mid-candle dips; only salvage confirmed structural crashes
        cat_cush = float(sup_cfg.get("early_catastrophic_cushion_frac", 0.0018)) * (1.0 if tte_rem <= 900.0 else 1.15)
        sustain_cat = 0.80 * cat_cush
        qualifies_arm = (eff_cush <= -cat_cush) and (best_b <= min(0.42, entry_px - max_drop) + 1e-6) and (p_win_t5 <= 0.38)
        qualifies_sustain = (eff_cush <= -sustain_cat) and (best_b <= min(0.44, entry_px - 0.20) + 1e-6)
        base_early_dur = 40.0 if tte_rem > 900.0 else float(sup_cfg.get("early_hold_confirm_sec", 18.0))
        req_duration = (base_early_dur * 0.50) if (v_spot_15s_pct <= -0.08 and best_b <= 0.42) else base_early_dur
        min_bid = 0.12 if is_live_auth else 0.08

    diag = {
        "p_win_t5": round(p_win_t5, 4),
        "v_salvage_net": round(v_salvage_net, 4),
        "z_t5": round(z_t5, 3),
        "req_duration": round(req_duration, 2),
    }

    consec_start = pos.get("opposite_breakout_start_ts")
    if consec_start is None:
        if qualifies_arm:
            pos["opposite_breakout_start_ts"] = now_ts
        return False, wrong_side_pct, diag

    if not qualifies_sustain:
        pos.pop("opposite_breakout_start_ts", None)
        return False, wrong_side_pct, diag

    rebound_guard = float(sup_cfg.get("anti_wick_rebound_vel_pct", 0.03))
    if v_spot_15s_pct >= rebound_guard:
        return False, wrong_side_pct, diag

    elapsed = now_ts - float(consec_start)
    if elapsed >= req_duration and best_b >= min_bid:
        return True, wrong_side_pct, diag
    return False, wrong_side_pct, diag


_CASHFLOW_WD_CACHE: Dict[str, Any] = {"mtime_ns": -1, "val": 0.0, "checked_ts": 0.0}


def _cached_post_lock_net_withdrawals_usd() -> float:
    now_t = time.time()
    if (now_t - float(_CASHFLOW_WD_CACHE.get("checked_ts") or 0.0)) < 5.0:
        return float(_CASHFLOW_WD_CACHE.get("val") or 0.0)
    _CASHFLOW_WD_CACHE["checked_ts"] = now_t
    try:
        from src.polymarket_research.economic_attribution_ledger import (
            external_cashflows_config_path,
            load_external_cashflows_summary,
        )
        p = external_cashflows_config_path()
        mt = p.stat().st_mtime_ns if p.exists() else 0
        if mt != _CASHFLOW_WD_CACHE.get("mtime_ns"):
            s = load_external_cashflows_summary()
            _CASHFLOW_WD_CACHE["val"] = max(0.0, -float(s.get("net_deposits_post_lock_usd") or 0.0))
            _CASHFLOW_WD_CACHE["mtime_ns"] = mt
    except Exception:
        pass
    return float(_CASHFLOW_WD_CACHE.get("val") or 0.0)


def get_unleashed_v5_tier_profile(
    total_equity: float,
    high_water_mark_equity: Optional[float] = None,
    previous_tier: Optional[str] = None,
    cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    v5.1 Unleashed Full-Throttle Bankroll & Capital-Velocity Schedule (`E[Delta log W / day]` Half-Kelly optimal):
      - `UNLEASHED_LAUNCH` (`$45 <= W < $100`, `+$3` hysteresis): `20.0%` stop-risk / `35.0%` notional (`$24.17` BTC 1h,
        `$20.54` SOL 1h @ `0.85x` on `$69.06`), `2` directional slots (`15m<=0.72` Maker open at `0` pos so Slot #2 stays
        reserved for `1h`), `30%` daily directional loss (`~$20.72`), `85%` D1 / `75%` BOND1 free-cash velocity (`<=12h & >=15 bps/hr`).
      - `HYPER_GROWTH` (`$100 <= W < $250`): `18.5%` stop-risk / `32.0%` notional, `3` directional slots, `26%` daily loss,
        `85%` free-cash arb (`<=24h & >=10 bps/hr`).
      - `SCALE` (`$250 <= W < $1,000`): `15.0%` stop-risk / `26.0%` notional, `4` directional slots, `22%` daily loss,
        `88%` free-cash arb (`<=72h & >=3.5 bps/hr`, `$120` BOND1 per-market cap).
      - `INSTITUTIONAL` (`W >= $1,000`): `12.0%` stop-risk / `20.0%` notional (`$250` L2 cap), `4` directional slots,
        `18%` daily loss, `90%` free-cash arb (`<=168h & >=3.5 bps/hr`).
    """
    snap = cfg or GLOBAL_GOVERNANCE_MANAGER.snapshot
    s_cfg = snap.get("sizing_tiers", DEFAULT_HOLISTIC_CONFIG["sizing_tiers"])
    r_cfg = snap.get("risk_controller", DEFAULT_HOLISTIC_CONFIG["risk_controller"])
    b_cfg = snap.get("riskless_boxes", DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])

    eq = float(total_equity) if (total_equity is not None and math.isfinite(float(total_equity))) else 0.0
    _net_wd = float(snap.get("_net_withdrawals_post_lock_usd", 0.0) or 0.0)
    if _net_wd <= 0.0 and cfg is None:
        _net_wd = _cached_post_lock_net_withdrawals_usd()
    hwm = (
        max(0.0, float(high_water_mark_equity) - _net_wd)
        if (high_water_mark_equity is not None and math.isfinite(float(high_water_mark_equity)) and float(high_water_mark_equity) > 0.0)
        else eq
    )
    hwm = max(hwm, eq)
    hyst = float(s_cfg.get("tier_upward_hysteresis_usd", 3.0))

    prev_norm = str(previous_tier or "").strip().upper()
    b1 = float(s_cfg.get("seed_survival_max_equity", 95.0)) + (
        hyst if prev_norm in {"UNLEASHED_LAUNCH", "SEED_SURVIVAL", "SEED"} else 0.0
    )
    b2 = float(s_cfg.get("recovery_max_equity", 250.0)) + (
        hyst if prev_norm in {"HYPER_GROWTH", "RECOVERY"} else 0.0
    )
    b3 = float(s_cfg.get("growth_max_equity", 1000.0)) + (
        hyst if prev_norm in {"SCALE", "GROWTH"} else 0.0
    )
    hard_floor = max(5.0, round(float(r_cfg.get("hard_ruin_floor_usd", 42.0)) - _net_wd, 2))

    bond1_mkt_pct = float(b_cfg.get("bond1_per_market_cap_pct", 0.65))
    bond1_mkr_mkt_pct = float(b_cfg.get("bond1_maker_per_market_cap_pct", 0.365))
    if eq < b1:
        tier_name = "UNLEASHED_LAUNCH"
        alpha_notional = float(s_cfg.get("notional_cap_seed", 0.22))
        alpha_stop_risk = float(s_cfg.get("max_stop_equity_risk_seed", 0.135))
        kelly_lambda = float(s_cfg.get("kelly_fraction_seed", 0.36))
        dir_slots = int(s_cfg.get("dir_slots_seed", 4))
        daily_loss_pct = float(s_cfg.get("daily_loss_pct_seed", 0.24))
        port_exp_pct = float(s_cfg.get("portfolio_exposure_pct_seed", 0.96))
        d1_cash_pct = float(b_cfg.get("d1_free_cash_pct_seed", 0.90))
        bond1_cash_pct = float(b_cfg.get("bond1_free_cash_pct_seed", 0.78))
        bond1_mkt_cap = min(float(b_cfg.get("bond1_per_market_cap_usd_seed", 45.0)), round(eq * bond1_mkt_pct, 2))
        bridged_zf_cap = float(b_cfg.get("bridged_zero_fee_cap_usd_seed", 60.0))
        max_lockup_h = float(b_cfg.get("seed_max_lockup_hours", 24.0))
        min_bps_hr = float(b_cfg.get("seed_min_bps_per_hour", 7.5))
        min_floor = hard_floor
    elif eq < b2:
        tier_name = "HYPER_GROWTH"
        alpha_notional = float(s_cfg.get("notional_cap_recovery", 0.26))
        alpha_stop_risk = float(s_cfg.get("max_stop_equity_risk_recovery", 0.155))
        kelly_lambda = float(s_cfg.get("kelly_fraction_recovery", 0.40))
        dir_slots = int(s_cfg.get("dir_slots_recovery", 4))
        daily_loss_pct = float(s_cfg.get("daily_loss_pct_recovery", 0.22))
        port_exp_pct = float(s_cfg.get("portfolio_exposure_pct_recovery", 0.96))
        d1_cash_pct = float(b_cfg.get("d1_free_cash_pct_recovery", 0.90))
        bond1_cash_pct = float(b_cfg.get("bond1_free_cash_pct_recovery", b_cfg.get("bond1_free_cash_pct_seed", 0.82)))
        bond1_mkt_cap = min(float(b_cfg.get("bond1_per_market_cap_usd_recovery", 85.0)), round(eq * bond1_mkt_pct, 2))
        bridged_zf_cap = max(float(b_cfg.get("bridged_zero_fee_cap_usd_recovery", b_cfg.get("bridged_zero_fee_cap_usd_seed", 80.0))), round(eq * 0.40, 2))
        max_lockup_h = float(b_cfg.get("recovery_max_lockup_hours", 48.0))
        min_bps_hr = float(b_cfg.get("recovery_min_bps_per_hour", 5.0))
        min_floor = round(max(hard_floor, min(68.0, hwm * 0.58)), 2)
    elif eq < b3:
        tier_name = "SCALE"
        alpha_notional = float(s_cfg.get("notional_cap_growth", 0.22))
        alpha_stop_risk = float(s_cfg.get("max_stop_equity_risk_growth", 0.13))
        kelly_lambda = float(s_cfg.get("kelly_fraction_growth", 0.36))
        dir_slots = int(s_cfg.get("dir_slots_growth", 4))
        daily_loss_pct = float(s_cfg.get("daily_loss_pct_growth", 0.20))
        port_exp_pct = float(s_cfg.get("portfolio_exposure_pct_growth", 0.96))
        d1_cash_pct = float(b_cfg.get("d1_free_cash_pct_growth", 0.90))
        bond1_cash_pct = float(
            b_cfg.get("bond1_free_cash_pct_scale", b_cfg.get("bond1_free_cash_pct_growth", 0.92))
        )
        bond1_mkt_cap = min(
            float(b_cfg.get("bond1_per_market_cap_usd_growth", 120.0)),
            round(eq * bond1_mkt_pct, 2),
        )
        bridged_zf_cap = float(b_cfg.get("bridged_zero_fee_cap_usd_growth", 120.0))
        max_lockup_h = float(b_cfg.get("growth_max_lockup_hours", 72.0))
        min_bps_hr = float(b_cfg.get("growth_min_bps_per_hour", 3.5))
        min_floor = round(max(75.0, hwm * 0.64), 2)
    else:
        tier_name = "INSTITUTIONAL"
        alpha_notional = float(s_cfg.get("notional_cap_scale", 0.16))
        alpha_stop_risk = float(s_cfg.get("max_stop_equity_risk_scale", 0.10))
        kelly_lambda = float(s_cfg.get("kelly_fraction_scale", 0.30))
        dir_slots = int(s_cfg.get("dir_slots_scale", 4))
        daily_loss_pct = float(s_cfg.get("daily_loss_pct_scale", 0.16))
        port_exp_pct = float(s_cfg.get("portfolio_exposure_pct_scale", 0.96))
        d1_cash_pct = float(b_cfg.get("d1_free_cash_pct_scale", 0.90))
        bond1_cash_pct = float(b_cfg.get("bond1_free_cash_pct_scale", b_cfg.get("bond1_free_cash_pct_growth", 0.90)))
        bond1_mkt_cap = 250.0
        bridged_zf_cap = 150.0
        max_lockup_h = float(b_cfg.get("scale_max_lockup_hours", 168.0))
        min_bps_hr = float(b_cfg.get("scale_min_bps_per_hour", 3.5))
        min_floor = round(max(200.0, hwm * 0.68), 2)

    base_daily = float(r_cfg.get("max_daily_directional_loss_usd", 16.57))
    max_daily_loss = round(max(base_daily, eq * daily_loss_pct), 2)
    max_exposure = round(min(900.0, max(65.0, eq * port_exp_pct)), 2)

    return {
        "unleash_full_throttle": bool(s_cfg.get("unleash_full_throttle", True)),
        "tier": tier_name,
        "dynamic_bankroll_pct": alpha_notional,
        "alpha_notional": alpha_notional,
        "alpha_stop_risk": alpha_stop_risk,
        "kelly_lambda": kelly_lambda,
        "max_concurrent_positions": dir_slots,
        "max_directional_slots": dir_slots,
        "max_slots": dir_slots,
        "max_exposure": max_exposure,
        "portfolio_exposure_pct": port_exp_pct,
        "max_daily_loss": max_daily_loss,
        "max_consecutive_losses": int(r_cfg.get("max_consecutive_directional_losses", 4)),
        "min_equity_floor": min_floor,
        "d1_free_cash_pct": d1_cash_pct,
        "bond1_free_cash_pct": bond1_cash_pct,
        "bond1_per_market_cap_usd": bond1_mkt_cap,
        "bond1_maker_per_market_cap_usd": min(bond1_mkt_cap, round(eq * bond1_mkr_mkt_pct, 2)),
        "bridged_zero_fee_cap_usd": bridged_zf_cap,
        "box_collateral_reserve_usd": float(b_cfg.get("box_collateral_reserve_usd", 0.0)),
        "max_concurrent_riskless_boxes": int(b_cfg.get("max_concurrent_riskless_boxes", 24)),
        "max_total_slots": int(s_cfg.get("max_total_slots", 26)),
        "sll_maker_max_concurrent_slots": int(b_cfg.get("sll_maker_max_concurrent_slots", 22)),
        "mkr_lock1_max_concurrent_slots": int(b_cfg.get("mkr_lock1_max_concurrent_slots", 12)),
        "v8_lp_2a_max_concurrent_slots": int(b_cfg.get("v8_lp_2a_max_concurrent_slots", 2)),
        "max_lockup_hours": max_lockup_h,
        "min_bps_per_hour": min_bps_hr,
        "subordinate_15m_maker_size_mult": float(s_cfg.get("subordinate_15m_maker_size_mult", 0.80)),
        "salvage_stop_floor_px": float(s_cfg.get("salvage_stop_floor_px", 0.34)),
    }


DETERMINISTIC_ZERO_FEE_168H_SLEEVES = frozenset({
    "CAL1_CALENDAR_MONO_BOX",
    "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
    "COND1_CONDITIONAL_BOX",
    "COND1_MACRO_PARTITION_BOX",
    "B3_BARRIER_MONO_BOX",
    "CM_B3_PYTH_BARRIER_BOX",
    "C1_BINARY_COMPLETE_SET",
    "ZEROFEE1_C1_COMPLETE_SET",
    "M3_LADDER_MONO_BOX",
    "SP3_SPORTS_CROSS_MARKET_BOX",
    "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
})


def passes_capital_velocity_hurdle(
    *,
    box_type: str,
    sleeve_src: str = "",
    collat_usd: float,
    rem_tte_sec: float,
    box_cost_net: float,
    fast_recycle_eligible: bool = False,
    merge_wallet_ok: bool = False,
    previous_tier: Optional[str] = None,
    cfg: Optional[Dict[str, Any]] = None,
    use_dynamic_opportunity_cost: bool = False,
    utilization_frac: float = 0.0,
    competing_top_bps_per_hr: float = 0.0,
) -> Tuple[bool, str]:
    """
    Bankroll-tiered Capital-Velocity Hurdle for riskless structural sleeves.
    Fixes the legacy `and` bug (where 185 bps over 72h bypassed `min_floor_bps_per_hour`) by enforcing
    BOTH maximum lockup hours AND minimum annualized/hourly net edge (`OR` rejection).
    Exempts `COMPLETE_SET` / `C1_BINARY_COMPLETE_SET` ONLY when `merge_wallet_ok=True` is verified so
    unmergeable long-dated complete sets never lock seed cash past `max_lockup_hours`.
    When `use_dynamic_opportunity_cost=True` (v6.0 `R-09`/`R-43`), replaces both the unconditional
    `DOMINANCE` infinite-maturity exemption AND rigid `24h` maturity cliffs with smooth endogenous
    capital opportunity-cost pricing `lambda_cap(utilization, competing_top_bps_per_hr)`.
    """
    btype_u = str(box_type or "").upper()
    _sl_vel_u = str(sleeve_src or "").strip().upper()
    _c1_merge_ready = bool(merge_wallet_ok) and (
        btype_u in {"COMPLETE_SET", "C1_BINARY_COMPLETE_SET"}
        or _sl_vel_u in {"C1_BINARY_COMPLETE_SET", "ZEROFEE1_C1_COMPLETE_SET", "LP_2A_COVER_FLOOR_COMPLETE_SET"}
    )
    if use_dynamic_opportunity_cost:
        if (
            btype_u in {"NEGRISK_CONVERT", "CTF_OVERROUND"}
            or _c1_merge_ready
            or (btype_u == "SINGLE_LEG_LOCK" and float(rem_tte_sec) <= 60.0)
        ):
            return True, "OK"
        raw_hrs_dyn = max(0.05, float(rem_tte_sec) / 3600.0)
        eff_hrs_dyn = min(raw_hrs_dyn, 2.0) if fast_recycle_eligible else raw_hrs_dyn
        floor_bps_dyn = max(0.0, (1.0 - float(box_cost_net)) * 10000.0)
        floor_bps_hr_dyn = floor_bps_dyn / max(0.05, eff_hrs_dyn)
        u_clamped = min(1.0, max(0.0, float(utilization_frac)))
        lam_bps_hr = max(0.50 + 17.50 * (u_clamped ** 2), 0.50 * max(0.0, float(competing_top_bps_per_hr)) * u_clamped)
        if floor_bps_hr_dyn < lam_bps_hr - 1e-6:
            return False, f"BELOW_DYNAMIC_OPPORTUNITY_COST:{floor_bps_hr_dyn:.4f}bps_hr<{lam_bps_hr:.4f}bps_hr"
        return True, "OK"

    if (
        btype_u in {"DOMINANCE", "NEGRISK_CONVERT", "CTF_OVERROUND"}
        or _c1_merge_ready
        or (btype_u == "SINGLE_LEG_LOCK" and float(rem_tte_sec) <= 60.0)
    ):
        return True, "OK"

    prof = get_unleashed_v5_tier_profile(collat_usd, previous_tier=previous_tier, cfg=cfg)
    max_hrs = float(prof["max_lockup_hours"])
    min_bps_hr = float(prof["min_bps_per_hour"])

    raw_hrs = max(0.05, float(rem_tte_sec) / 3600.0)
    _rb_vel = (cfg or GLOBAL_GOVERNANCE_MANAGER.snapshot).get("riskless_boxes", {})
    _det_168_sleeves = set(DETERMINISTIC_ZERO_FEE_168H_SLEEVES)
    for _cfg_sl in (_rb_vel.get("deterministic_zero_fee_box_sleeves") or ()):
        _s_up = str(_cfg_sl or "").strip().upper()
        if _s_up:
            _det_168_sleeves.add(_s_up)
    _is_cal_cond_sp3 = (
        btype_u != "MULTI_LEG_BUNDLE"
        and (
            _sl_vel_u
            in {
                "CAL1_CALENDAR_MONO_BOX",
                "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                "COND1_CONDITIONAL_BOX",
                "COND1_MACRO_PARTITION_BOX",
                "SP3_SPORTS_CROSS_MARKET_BOX",
                "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
                "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX",
                "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX",
                "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
                "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX",
                "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX",
            }
            or btype_u in {"CALENDAR_MONO", "CONDITIONAL_MONO"}
        )
    )
    _is_det_168_box = (
        btype_u != "MULTI_LEG_BUNDLE"
        and (
            _sl_vel_u in _det_168_sleeves
            or btype_u in {"CALENDAR_MONO", "CONDITIONAL_MONO", "BARRIER_MONO", "LADDER_MONO"}
        )
    )
    if _is_cal_cond_sp3:
        _cal_cond_h = float(_rb_vel.get("cal_cond_max_lockup_hours", 120.0) or 120.0)
        max_hrs = _cal_cond_h
        if prof.get("tier") in {"UNLEASHED_LAUNCH", "SEED", "SEED_SURVIVAL"}:
            min_bps_hr = min(min_bps_hr, 3.0)
        else:
            _det_min_bps_hr = float(_rb_vel.get("deterministic_zero_fee_box_min_bps_per_hour", 1.0) or 1.0)
            if _det_min_bps_hr > 0.0:
                min_bps_hr = min(min_bps_hr, _det_min_bps_hr)
    elif _is_det_168_box:
        max_hrs = max(max_hrs, float(_rb_vel.get("deterministic_zero_fee_box_max_lockup_hours", 168.0) or 168.0))
        if prof.get("tier") not in {"UNLEASHED_LAUNCH", "SEED", "SEED_SURVIVAL"}:
            _det_min_bps_hr = float(_rb_vel.get("deterministic_zero_fee_box_min_bps_per_hour", 1.0) or 1.0)
            if _det_min_bps_hr > 0.0:
                min_bps_hr = min(min_bps_hr, _det_min_bps_hr)
    _uma_2h_cap = (
        2.0
        if (
            _sl_vel_u
            in {
                "BOND1_UMA_RESOLUTION_CARRY",
                "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
                "UMA_READY1_LIVENESS_PRIORITY",
                "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            }
            and bool(_rb_vel.get("enable_uma_liveness_2h_recycle", True))
        )
        else 4.0
    )
    eff_hrs = min(raw_hrs, _uma_2h_cap) if fast_recycle_eligible else raw_hrs
    floor_bps = max(0.0, (1.0 - float(box_cost_net)) * 10000.0)
    floor_bps_hr = floor_bps / max(0.10, eff_hrs)
    _seed_sports_box = (prof.get("tier") in {"UNLEASHED_LAUNCH", "SEED", "SEED_SURVIVAL"}) and (
        str(box_type or "").upper() in {"SPORTS_CORRIDOR", "NBA_DOMINANCE"}
    )
    ultra_high_yield_intraday = (
        (not _seed_sports_box)
        and (eff_hrs <= 24.0 + 1e-6)
        and (floor_bps_hr >= (2.0 * min_bps_hr) - 1e-6)
    )
    if eff_hrs > max_hrs + 1e-6 and not ultra_high_yield_intraday:
        return False, f"LOW_CAPITAL_VELOCITY_LONG_TTE:{eff_hrs:.2f}h>{max_hrs:.1f}h({floor_bps_hr:.2f}bps_hr)"
    if floor_bps_hr < min_bps_hr - 1e-6:
        return False, f"LOW_CAPITAL_VELOCITY_LONG_TTE:{floor_bps_hr:.2f}bps_hr<{min_bps_hr:.1f}bps_hr"
    return True, "OK"


def compute_stop_risk_fractional_kelly_ticket(
    *,
    live_equity: float,
    p_win: float,
    entry_px: float,
    is_maker: bool = False,
    is_subhourly_15m: bool = False,
    fee_rate: float = 0.072,
    asset: str = "BTC",
    kelly_multiplier: float = 1.0,
    active_positions: Optional[Dict[str, Any]] = None,
    cand_expiry_ts: float = 0.0,
    cand_direction: str = "UP",
    min_lot_usd: float = 8.0,
    max_ticket_cap: float = 200.0,
    cfg: Optional[Dict[str, Any]] = None,
) -> float:
    """
    Computes stop-loss-normalized Fractional Kelly ticket size (`E[Delta log(Wealth)]` Half-Kelly optimal):
      - Accounts for asymmetric binary net win `g_win` vs expected salvage loss `L_stop` (`$0.34` floor).
      - Applies `0.85x` canary size multiplier on `SOL` (`103W/19L = 84.4%` WR in shadow) and `0.80x` on subordinate `15m` Maker.
      - Enforces `0.5405x` (`1 / (1 + 0.85)`) correlation haircut for a 2nd concurrent same-direction position in the same `<= 900s`
        expiry window, and `$0.00` veto on opposite-direction exposure in the same window.
    """
    if not (
        math.isfinite(live_equity)
        and live_equity > 0.0
        and math.isfinite(entry_px)
        and 0.05 <= entry_px <= 0.92
        and math.isfinite(p_win)
        and p_win > 0.0
    ):
        return 0.0
    p_win = min(0.995, max(0.01, float(p_win)))
    snap = cfg or GLOBAL_GOVERNANCE_MANAGER.snapshot
    d_cfg = snap.get("directional", DEFAULT_HOLISTIC_CONFIG["directional"])
    prof = get_unleashed_v5_tier_profile(live_equity, cfg=snap)

    fee_in = 0.0 if is_maker else (fee_rate * entry_px * (1.0 - entry_px))
    eff_cost = entry_px + fee_in
    if p_win <= eff_cost:
        return 0.0

    salv_floor = float(prof["salvage_stop_floor_px"])
    g_win = max(0.04, (0.985 - eff_cost) / eff_cost)
    loss_frac_stop = max(0.25, min(0.85, (eff_cost - salv_floor) / eff_cost))

    edge_ev = p_win * g_win - (1.0 - p_win) * loss_frac_stop
    if edge_ev <= 0.0:
        return 0.0
    f_full = edge_ev / max(g_win * loss_frac_stop, 1e-4)

    k_mult = float(prof["kelly_lambda"]) * max(0.80, min(1.20, float(kelly_multiplier)))
    alpha_notional = float(prof["alpha_notional"])
    max_stop_eq_risk = float(prof["alpha_stop_risk"])

    raw_kelly_usd = live_equity * min(alpha_notional, k_mult * f_full)
    stop_capped_usd = (live_equity * max_stop_eq_risk) / loss_frac_stop
    notional_capped_usd = round(live_equity * alpha_notional, 2)
    sized = min(raw_kelly_usd, stop_capped_usd, notional_capped_usd, float(max_ticket_cap))

    if active_positions:
        for p in list(active_positions.values()):
            p_status = str(p.get("status") or "FILLED")
            rem_shrs = float(p.get("remaining_shares") or 0.0)
            if p_status in ("OPEN", "FILLED", "PENDING_CONFIRMATION", "RESTING", "EXIT_RESTING", "POSITION_CONFIRMED", "MATCHED_PENDING_SETTLEMENT") or rem_shrs > 0.0:
                if "BOX" in str(p.get("sleeve") or "").upper() or p.get("is_dominance_box") or p.get("is_single_leg_lock"):
                    continue
                pos_exp = float(p.get("candle_expiry_ts") or 0.0)
                pos_dir = str(p.get("target_token") or "").upper()
                if cand_expiry_ts > 0.0 and pos_exp > 0.0 and abs(pos_exp - cand_expiry_ts) <= 900.0 and pos_dir:
                    if pos_dir == str(cand_direction or "").upper():
                        sized *= round(1.0 / (1.0 + 0.85), 4)
                    else:
                        return 0.0

    if is_subhourly_15m and is_maker:
        sized *= float(prof["subordinate_15m_maker_size_mult"])

    asset_up = str(asset or "").upper()
    if asset_up == "SOL":
        sized *= float(d_cfg.get("sol_canary_size_multiplier", 0.85))
    elif asset_up == "ETH":
        sized *= float(d_cfg.get("eth_canary_size_multiplier", 0.85))

    if sized < min_lot_usd * 0.625:
        return 0.0
    return round(min(float(max_ticket_cap), max(float(min_lot_usd), sized)), 2)
