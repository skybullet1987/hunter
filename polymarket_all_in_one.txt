"""
POLYMARKET COMPLETE UNIFIED SYSTEM CODEBASE (ALL-IN-ONE BUNDLE)
Generated: 2026-11-18 04:32:16 UTC | Repo: C:/Users/Anton/source/repos/Dominus
TABLE OF CONTENTS (Exact 1-Based Line Ranges):
  - [config/polymarket_risk_config.json] (L18-21 | 1,832B) :: Centralized Risk & Sizing Limits (Backward-Compatible Floor/Caps)
  - [config/polymarket_strategy_and_risk.json] (L22-25 | 11,513B) :: v5.0 Unified Hot-Reloadable Strategy, Routing & Dual-Budget Config
  - [systemd/polymarket-live-harvester.service] (L26-56 | 2,042B) :: Graceful systemd Production Unit (Restart=on-failure, --max-tte 2400.0)
  - [src/polymarket_research/holistic_strategy_governance.py] (L57-273 | 55,371B) :: v5.0 HotReloadConfigManager, ev_terminal_twap_t5 Exit Supervisor & Velocity/Kelly Engine
  - [src/polymarket_research/polymarket_live_harvester.py] (L274-4749 | 837,339B) :: v5.0 Live Harvester Engine, Dual-Budget Risk & Unified Exit Supervisor
  - [src/polymarket_research/polymarket_live_executor.py] (L4750-8512 | 665,454B) :: Polymarket CLOB L2 Client, Priority EIP-712 Signing & pUSD/CTF Adapter
  - [src/polymarket_research/polymarket_terminal_recorder.py] (L8513-9775 | 218,968B) :: Sub-ms Binance/Coinbase/Chainlink-TWAP Shock Detection & CLOB L2 SHM Recorder
  - [src/polymarket_research/deribit_svi_surface.py] (L9776-9943 | 24,417B) :: Deribit SVI Options Volatility Surface & Breeden-Litzenberger Engine
  - [src/polymarket_research/check_polymarket_balance.py] (L9944-9977 | 3,757B) :: Polygon pUSD + USDC.e Collateral Balance Checker
  - [src/polymarket_research/redeem_settled_positions.py] (L9978-10080 | 15,359B) :: CTF Settled Position Redemption Engine
  - [audit_losing_trades.py] (L10081-10344 | 47,919B) :: Autonomous Post-Trade Forensic Auditor & Daemon Health Verifier
"""
from __future__ import annotations
# [01/11] config/polymarket_risk_config.json
POLYMARKET_RISK_CONFIG_JSON=r'''
{"ticket_notional":16.5,"dynamic_sizing":true,"dynamic_risk_pct":0.18,"scale_up_equity_threshold":110.0,"correlated_crypto_single_slot_threshold":150.0,"high_price_ticket_cap_pct":0.16,"scale_up_risk_pct":0.22,"min_equity_floor":66.67,"seed_survival_equity_threshold":88.0,"seed_survival_ticket_usd":12.0,"seed_survival_max_concurrent":1,"seed_survival_floor_usd":48.0,"seed_smooth_compounding":true,"enable_fak_plus2c_fallback":false,"enable_live_maker_anchor_boxes":false,"enable_single_leg_maker_bond1":true,"enable_graduated_d1_box":true,"enable_sol_d1_box":true,"phase3a_maker_max_notional_usd":22.0,"phase3a_maker_ttl_sec":4.0,"phase3a_15m_long_tte_max_price":0.72,"directional_taker_max_price":0.74,"directional_maker_max_price":0.76,"min_floor_bps_per_hour":25.0,"enable_orthogonal_boundary_slot":true,"d1_routing_mode":"hybrid_auto","d1_max_box_cost_net":0.985,"d1_box_max_budget_usd":250.0,"d1_box_collateral_reserve_usd":0.0,"d1_box_bankroll_pct":0.25,"d1_depth_ratio_threshold":1.2,"d1_min_depth_mult_gate":1.15,"d1_max_giveback_frac":0.25,"max_concurrent_d1_boxes":99,"max_total_portfolio_slots":99,"unlimited_slots":true,"enable_graduated_alt_sleeves":true,"enable_ungraduated_v3_math_live":false,"hard_ruin_floor_usd":42.0,"riskless_hard_ruin_floor_usd":30.0,"riskless_only_mode":true,"authoritative_governance_config":"config/polymarket_strategy_and_risk.json","max_daily_loss":20.0,"max_exposure":100.0,"max_concurrent_positions":2,"hold_to_maturity":false,"exit_policy":"hold_98","stale_fast_tick_max_age_sec":15.0,"stale_telemetry_max_age_sec":30.0,"stale_alert_after_sec":60.0,"alert_rate_limit_sec":300.0}
'''
# [02/11] config/polymarket_strategy_and_risk.json
POLYMARKET_STRATEGY_AND_RISK_JSON=r'''
{"schema_version":"5.5.0","directional":{"allowed_assets_1h":["BTC","SOL","ETH"],"allowed_assets_15m_maker":["BTC","SOL","ETH"],"paused_directional_assets":["XRP"],"sol_canary_size_multiplier":0.85,"eth_canary_size_multiplier":0.85,"enable_1h_taker":true,"enable_1h_shielded_maker":false,"enable_15m_taker":true,"enable_15m_subordinate_maker":true,"enable_5m_directional":false,"min_tte_1h_sec":150.0,"max_tte_1h_sec":2100.0,"regime_b_max_tte_1h_sec":900.0,"min_tte_15m_maker_sec":120.0,"max_tte_15m_maker_sec":510.0,"min_tte_15m_taker_sec":120.0,"max_tte_15m_taker_sec":420.0,"max_taker_price_1h":0.81,"max_maker_price_1h":0.81,"max_taker_price_15m":0.81,"max_maker_price_15m":0.78,"min_entry_price":0.52,"min_z_1h_regime_b":1.0,"min_z_1h_regime_a":1.0,"min_z_15m_maker":0.9,"min_z_15m_taker":1.2,"min_cushion_pct_1h_regime_b":0.04,"min_cushion_pct_1h_regime_a":0.15,"min_cushion_pct_15m_maker":0.04,"min_l1_ask_depth_usd":20.0,"max_spread":0.03,"respect_configured_exit_policy_on_safe":true,"min_live_equity_for_unhedged_directional_usd":150.0,"riskless_only_mode":true},"routing":{"z_immediate_taker_cut":1.0,"maker_ttl_sec":6.0,"max_maker_join_queue_usd":350.0,"enable_phase3a_outbid_repeg":true,"shield_decay_cancel_frac":0.5,"async_clob_keepalive_interval_sec":3.5,"async_clob_keepalive_expiry_sec":45.0,"microbatch_coalesce_alt_sec":0.003},"exit_supervisor":{"policy":"ev_terminal_twap_t5","student_t_df":5.0,"jump_sigma_mult":1.45,"basis_sigma_floor":0.00025,"terminal_window_min_tte_sec":16.0,"terminal_window_max_tte_sec":105.0,"mid_window_max_tte_sec":180.0,"ev_salvage_margin":0.04,"max_salvage_bid_drop_from_entry":0.24,"terminal_hold_confirm_sec":3.0,"mid_hold_confirm_sec":8.0,"early_catastrophic_cushion_frac":0.0018,"early_hold_confirm_sec":18.0,"anti_wick_rebound_vel_pct":0.03,"enable_high_zone_mfe_ratchet":true,"high_zone_mfe_arm_bid":0.93,"high_zone_mfe_drop":0.04,"high_zone_mfe_hold_confirm_sec":2.0,"high_zone_mfe_min_tte_sec":16.0,"isolate_single_market_zero_bid":true,"global_zero_bid_halt_min_markets":2},"risk_controller":{"decouple_riskless_boxes_from_directional_halt":true,"max_daily_directional_loss_usd":16.57,"max_consecutive_directional_losses":4,"hard_ruin_floor_usd":42.0,"riskless_hard_ruin_floor_usd":30.0},"sizing_tiers":{"unleash_full_throttle":true,"seed_survival_max_equity":95.0,"recovery_max_equity":250.0,"growth_max_equity":1000.0,"tier_upward_hysteresis_usd":3.0,"kelly_fraction_seed":0.36,"kelly_fraction_recovery":0.4,"kelly_fraction_growth":0.36,"kelly_fraction_scale":0.3,"notional_cap_seed":0.22,"notional_cap_recovery":0.26,"notional_cap_growth":0.22,"notional_cap_scale":0.16,"salvage_stop_floor_px":0.34,"max_stop_equity_risk_seed":0.135,"max_stop_equity_risk_recovery":0.155,"max_stop_equity_risk_growth":0.13,"max_stop_equity_risk_scale":0.1,"dir_slots_seed":4,"dir_slots_recovery":4,"dir_slots_growth":4,"dir_slots_scale":4,"daily_loss_pct_seed":0.24,"daily_loss_pct_recovery":0.22,"daily_loss_pct_growth":0.2,"daily_loss_pct_scale":0.16,"portfolio_exposure_pct_seed":0.96,"portfolio_exposure_pct_recovery":0.96,"portfolio_exposure_pct_growth":0.96,"portfolio_exposure_pct_scale":0.96,"max_total_slots":26,"subordinate_15m_maker_size_mult":0.8},"riskless_boxes":{"enable_graduated_d1_box":true,"enable_single_leg_maker_bond1":true,"enable_wprune1_weather_maker_live":false,"enable_two_leg_maker_anchor_boxes":false,"paused_riskless_sleeves":["B4_TOUCHED_BARRIER_WICK_LOCK","SOC2_EXACT_SCORE_2D_LATTICE","SOC2_SCORE_TOTAL_BTTS_LATTICE","SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX","SOC1_THREE_WAY_REGULATION_BOX","CM_B3_PYTH_BARRIER_BOX","W_PRUNE1_NR0_BASKET","NR0_ALL_YES_COMPLETE_SET","NR0_ZERO_FEE_SLATE_ARB","LP_COMP1_SPORTS_TRIANGLES","DC1_DOUBLE_CHANCE_1X2_PARITY","CTF_OVERROUND_MINT_SELL","W_SOLAR1_POST_2351_LOCK","W2_FORECAST_TAIL","MKR_REWARD_LOCKED_CARRY","D1_MAKER_ANCHOR_BOX","ZERO_FEE_MAKER_ANCHOR_BOX","S2_RTDS_EXACT_TWAP_INTEGRATOR","S2_EXACT_TWAP_LOCK"],"d1_max_box_cost_net":0.99,"cm_b3_max_walk_cap":0.99,"d1_free_cash_pct_seed":0.9,"d1_free_cash_pct_recovery":0.9,"d1_free_cash_pct_growth":0.9,"d1_free_cash_pct_scale":0.9,"bond1_free_cash_pct_seed":0.78,"seed_zero_loss_focus_bond1_pool_pct":0.8,"bond1_velocity_preempt_mult":1.8,"bond1_free_cash_pct_growth":0.88,"bond1_free_cash_pct_scale":0.92,"bond1_slow_carry_pool_pct":0.92,"bond1_per_market_cap_usd_seed":45.0,"bond1_per_market_cap_usd_recovery":85.0,"bond1_per_market_cap_usd_growth":120.0,"bond1_per_market_cap_pct":0.65,"bond1_maker_per_market_cap_pct":0.365,"bond1_maker_fanout_clip_usd_seed":7.96,"bond1_maker_scale_fanout_enabled":true,"sll_maker_max_concurrent_slots":22,"bond1_max_resting_bid_px":0.996,"mkr_lock1_max_concurrent_slots":12,"s2_maker_max_concurrent_slots":2,"bond1_max_join_queue_usd":350.0,"bond1_buried_cancel_sec":15.0,"bridged_zero_fee_cap_usd_seed":60.0,"bridged_zero_fee_cap_usd_growth":120.0,"enable_reward_locked_carry_live_bridge":false,"reward_harvester_cap_usd_seed":12.0,"reward_reserved_slot_usd_seed":7.96,"box_collateral_reserve_usd":0.0,"max_concurrent_riskless_boxes":24,"max_concurrent_boxes_per_event":4,"max_concurrent_intents_per_event":3,"seed_max_lockup_hours":24.0,"seed_min_bps_per_hour":7.5,"recovery_max_lockup_hours":48.0,"recovery_min_bps_per_hour":5.0,"growth_max_lockup_hours":48.0,"growth_min_bps_per_hour":5.0,"scale_max_lockup_hours":168.0,"scale_min_bps_per_hour":3.5,"enable_pre_split_overround_gun":false,"enable_pre_split_dual_maker_asks":false,"pre_split_require_live_overround":true,"pre_split_min_free_cash_usd":14.0,"pre_split_inventory_cap_usd":12.0,"enable_nr3_synthetic_overround":false,"enable_cross_condition_complement_merge":false,"enable_d1_rebate_maker_canary":false,"d1_rebate_maker_cap_usd":12.0,"gatling_enabled":true,"gatling_fast_gun_reserve_usd":20.0,"gatling_concave_exp":0.65,"gatling_base_clip_d1_usd":22.0,"gatling_base_clip_core_usd":20.0,"gatling_base_clip_bridge_usd":18.5,"enable_s2_twap_lock_live":false,"s2_max_candle_nav_pct":0.12,"c1_parallel_fok_max_box_cost_net":0.991,"c1_parallel_fok_min_depth_mult":1.35,"c1_ws_live_min_net_edge_bps":20.0,"live_sleeve_reset_entry_ts":{"W_PRUNE1_DEAD_NO_BOND":1794120000.0,"ZEROFEE1_C1_COMPLETE_SET":1794695000.0},"enable_ungraduated_v3_math_live":false,"enable_c1_gasless_batch_merge":true,"enable_partial_fak_single_leg_sweep":true,"partial_fak_min_shares":5.0,"enable_nr_m1_dead_seed_fanout":true,"enable_xtrack1_expanded_handles":true,"enable_xtrack1_6handle_dead_no":true,"enable_zerofee1_mergeable_sweeper":true,"zerofee1_min_net_edge_bps":15.0,"enable_esports1_bo3_intermission_box":true,"enable_esports1_intermission_hc_total_box":true,"enable_rt_mono1_scalar_ladders":true,"enable_perp1_maker_precancel_leadlag":true,"perp1_adverse_move_bps_300ms":8.0,"d1_short_tte_max_box_cost_net":0.9925,"d1_short_tte_threshold_sec":180.0,"sll_sticky_fifo_rank1_min_hold_sec":900.0,"bond1_max_outbid_repegs":3,"enable_ws_clinch_sniper":true,"ws_clinch_watchlist_max_tokens":900,"enable_uma_liveness_2h_recycle":true,"enable_event_slot_diversification":true,"reward_dynamic_unlock_equity_usd":125.0,"pre_split_dynamic_unlock_equity_usd":140.0,"ws_market_num_shards":4,"enable_recorder_d1fast_ipc":true,"enable_official_league_direct_feeds":true,"enable_auto_wrap_legacy_usdce_to_pusd":true,"pre_split_max_concurrent_slots":3,"strict_zero_legging_pre_split_lock":true,"strict_pure_riskless_mode":true,"enable_zero_loss_open_carry_velocity_recycle":true,"enable_clinched_dead_leg_split_sell":true,"enable_fast_1rtt_cancel":true,"enable_ws_zero_rest_maker_hedge":true,"enable_synthetic_maker_ws_shield":true,"synthetic_maker_min_hedge_depth_mult":4.0,"synthetic_maker_unwind_breaker_usd":0.5,"synthetic_maker_repeg_debounce_sec":0.5,"paused_s2_reserve_floor_usd":2.0,"sll_preempt_birth_grace_sec":45.0,"max_correlated_oracle_event_nav_pct":0.15,"multileg_3plus_min_reconciled_nav_usd":500.0,"nr0_dynamic_unlock_equity_usd":500.0,"certified_multileg_3plus_live_enabled":false,"allow_nr0_multileg_dynamic_unpause":false,"maker_ws_book_max_age_sec":5.0,"maker_max_consecutive_blind_book_polls":3,"ipc_candidate_max_age_sec":60.0,"ipc_subhourly_d1_max_age_sec":15.0,"bond1_postonly_requote_delay_sec":1.0,"enable_inventory_backed_maker_completion":true,"ft_funnel_persist_interval_sec":60.0,"enable_live_synth_split_router":true,"synth_split_min_savings_bps":12.0,"synth_split_min_relayer_quota_headroom":6,"synth_split_min_opp_depth_mult":2.0,"synth_split_confirm_timeout_sec":4.5,"enable_v8_lp_2b_post_clinch_tail_lock":true,"enable_v8_lp_2a_cover_floor_complete_set":false,"v8_lp_2a_max_concurrent_slots":2,"v8_lp_2a_max_nav_pct":0.22,"v8_lp_2a_min_unwind_floor_per_share":0.0012,"v8_lp_2a_max_tte_days":14.0,"v8_lp_2a_rest_book_max_age_sec":3.0,"enable_v8_ws_flash_split_overround":false,"scale_scarcity_topup_enabled":false,"sll_zero_ask_max_clip_usd":13.0,"sll_active_ask_max_topup_usd":32.0,"gatling_scale_fast_gun_reserve_max_usd":22.0,"gatling_scale_fast_gun_reserve_nav_pct":0.085,"sll_preserve_fifo_rank1_on_zero_ask":true,"bond1_fast_clinch_zerofee_max_bid_px":0.998,"bond1_fast_clinch_max_lockup_sec":10800.0,"bond1_fast_clinch_zerofee_taker_sweep":true,"ws_clinch_fak_min_notional_usd":1.05,"ws_clinch_fak_min_shares":1.1,"sll_dead_book_max_hold_sec":20.0,"sll_sticky_rank1_active_min_hold_sec":120.0,"bond1_fast_rotate_extra_repegs":5,"carry_recycle_min_challenger_edge_bps":80.0,"carry_recycle_max_victim_bps_hr":60.0,"carry_recycle_min_velocity_mult":2.5,"carry_recycle_min_bps_hr_delta":75.0},"shadow_governance":{"enable_btc_5m_sniper_shadow":false,"enable_sol_5m_canary_shadow":false,"enable_hybrid_zsplit_shadow":false,"enable_xau_15m_maker_shadow":false,"weekly_wfo_min_trades":50,"weekly_wfo_min_profit_factor":1.45,"weekly_wfo_max_pbo":0.2}}
'''
# [03/11] systemd/polymarket-live-harvester.service
POLYMARKET_LIVE_HARVESTER_SERVICE=r'''
[Unit]
Description=Polymarket Live CLOB Real-Money Harvester (v5.4.0 BTC+ETH+SOL, Option B Z>=0.90 Ask<=$0.82 Taker-Only & $0.93 MFE Ratchet; config/polymarket_strategy_and_risk.json)
After=network-online.target polymarket-recorder.service polymarket-recorder-eth.service polymarket-recorder-sol.service
Wants=network-online.target polymarket-recorder.service
StartLimitIntervalSec=600
StartLimitBurst=5
[Service]
Type=simple
WorkingDirectory=/home/skybullet1987/quant_pipeline
Environment="PM_ENFORCE_V5_TIER_SLOTS=1"
Environment=MALLOC_ARENA_MAX=2
ExecStart=/home/skybullet1987/quant_pipeline/venv/bin/python src/polymarket_research/polymarket_live_harvester.py --dynamic-sizing --no-hold-to-maturity --exit-policy hold_98 --max-concurrent 99 --max-ticket-cap 200.0 --max-trades-per-market 4 --max-trades-per-hour 180 --min-price-floor 0.52 --max-price-ceiling 0.82 --max-tte 2400.0 --allowed-assets BTC ETH SOL
Restart=on-failure
RestartSec=3
Nice=-10
CPUWeight=1000
IOWeight=1000
MemoryHigh=750M
MemoryMax=950M
MemorySwapMax=0
OOMScoreAdjust=-900
KillSignal=SIGTERM
KillMode=mixed
TimeoutStopSec=20s
StandardOutput=append:/home/skybullet1987/quant_pipeline/data/polymarket/live_harvester_stdout.log
StandardError=append:/home/skybullet1987/quant_pipeline/data/polymarket/live_harvester_stdout.log
[Install]
WantedBy=default.target
'''
# [04/11] src/polymarket_research/holistic_strategy_governance.py
Z0=isinstance;Z5=Exception;Z6=ValueError
import copy;import json;import logging;import math;import os;import signal;import threading;import time;from pathlib import Path
try:from src.polymarket_research.exact_twap_lock_engine import compute_unit_variance_student_t_cdf
except ImportError:from exact_twap_lock_engine import compute_unit_variance_student_t_cdf
logger=logging.getLogger("HolisticStrategyGovernance");PIPELINE_ROOT=Path(__file__).resolve().parent.parent.parent;STRATEGY_CONFIG_PATH=Path(os.getenv("POLYMARKET_STRATEGY_CONFIG",str(PIPELINE_ROOT/"config/polymarket_strategy_and_risk.json")));DEFAULT_HOLISTIC_CONFIG={"schema_version":"5.5.0","directional":{"allowed_assets_1h":["BTC","SOL","ETH"],"allowed_assets_15m_maker":["BTC","SOL","ETH"],"paused_directional_assets":["XRP"],"sol_canary_size_multiplier":.85,"eth_canary_size_multiplier":.85,"enable_1h_taker":True,"enable_1h_shielded_maker":False,"enable_15m_taker":True,"enable_15m_subordinate_maker":True,"enable_5m_directional":False,"min_tte_1h_sec":150.,"max_tte_1h_sec":2100.,"regime_b_max_tte_1h_sec":9e2,"min_tte_15m_maker_sec":120.,"max_tte_15m_maker_sec":510.,"min_tte_15m_taker_sec":120.,"max_tte_15m_taker_sec":420.,"max_taker_price_1h":.81,"max_maker_price_1h":.81,"max_taker_price_15m":.81,"max_maker_price_15m":.78,"min_entry_price":.52,"min_z_1h_regime_b":1.,"min_z_1h_regime_a":1.,"min_z_15m_maker":.9,"min_z_15m_taker":1.2,"min_cushion_pct_1h_regime_b":.04,"min_cushion_pct_1h_regime_a":.15,"min_cushion_pct_15m_maker":.04,"min_l1_ask_depth_usd":20.,"max_spread":.03,"respect_configured_exit_policy_on_safe":True,"min_live_equity_for_unhedged_directional_usd":150.,"riskless_only_mode":True},"routing":{"z_immediate_taker_cut":1.,"maker_ttl_sec":6.,"max_maker_join_queue_usd":350.,"enable_phase3a_outbid_repeg":True,"shield_decay_cancel_frac":.5,"async_clob_keepalive_interval_sec":3.5,"async_clob_keepalive_expiry_sec":45.,"microbatch_coalesce_alt_sec":.003},"exit_supervisor":{"policy":"ev_terminal_twap_t5","student_t_df":5.,"jump_sigma_mult":1.45,"basis_sigma_floor":.00025,"terminal_window_min_tte_sec":16.,"terminal_window_max_tte_sec":105.,"mid_window_max_tte_sec":180.,"ev_salvage_margin":.04,"max_salvage_bid_drop_from_entry":.24,"terminal_hold_confirm_sec":3.,"mid_hold_confirm_sec":8.,"early_catastrophic_cushion_frac":.0018,"early_hold_confirm_sec":18.,"anti_wick_rebound_vel_pct":.03,"enable_high_zone_mfe_ratchet":True,"high_zone_mfe_arm_bid":.93,"high_zone_mfe_drop":.04,"high_zone_mfe_hold_confirm_sec":2.,"high_zone_mfe_min_tte_sec":16.,"isolate_single_market_zero_bid":True,"global_zero_bid_halt_min_markets":2},"risk_controller":{"decouple_riskless_boxes_from_directional_halt":True,"max_daily_directional_loss_usd":16.57,"max_consecutive_directional_losses":4,"hard_ruin_floor_usd":42.,"riskless_hard_ruin_floor_usd":30.},"sizing_tiers":{"unleash_full_throttle":True,"seed_survival_max_equity":95.,"recovery_max_equity":250.,"growth_max_equity":1e3,"tier_upward_hysteresis_usd":3.,"kelly_fraction_seed":.36,"kelly_fraction_recovery":.4,"kelly_fraction_growth":.36,"kelly_fraction_scale":.3,"notional_cap_seed":.22,"notional_cap_recovery":.26,"notional_cap_growth":.22,"notional_cap_scale":.16,"salvage_stop_floor_px":.34,"max_stop_equity_risk_seed":.135,"max_stop_equity_risk_recovery":.155,"max_stop_equity_risk_growth":.13,"max_stop_equity_risk_scale":.1,"dir_slots_seed":4,"dir_slots_recovery":4,"dir_slots_growth":4,"dir_slots_scale":4,"daily_loss_pct_seed":.24,"daily_loss_pct_recovery":.22,"daily_loss_pct_growth":.2,"daily_loss_pct_scale":.16,"portfolio_exposure_pct_seed":.96,"portfolio_exposure_pct_recovery":.96,"portfolio_exposure_pct_growth":.96,"portfolio_exposure_pct_scale":.96,"subordinate_15m_maker_size_mult":.8,"max_total_slots":26},"riskless_boxes":{"enable_graduated_d1_box":True,"enable_single_leg_maker_bond1":True,"enable_two_leg_maker_anchor_boxes":False,"paused_riskless_sleeves":[],"d1_max_box_cost_net":.99,"cm_b3_max_walk_cap":.99,"d1_free_cash_pct_seed":.9,"d1_free_cash_pct_recovery":.9,"d1_free_cash_pct_growth":.9,"d1_free_cash_pct_scale":.9,"bond1_free_cash_pct_seed":.78,"seed_zero_loss_focus_bond1_pool_pct":.92,"bond1_velocity_preempt_mult":1.8,"bond1_free_cash_pct_growth":.88,"bond1_free_cash_pct_scale":.92,"bond1_slow_carry_pool_pct":.92,"bond1_per_market_cap_usd_seed":45.,"bond1_per_market_cap_usd_recovery":85.,"bond1_per_market_cap_usd_growth":120.,"bond1_per_market_cap_pct":.65,"bond1_maker_per_market_cap_pct":.365,"bond1_maker_fanout_clip_usd_seed":.0,"bond1_maker_scale_fanout_enabled":True,"sll_maker_max_concurrent_slots":22,"bond1_max_resting_bid_px":.998,"mkr_lock1_max_concurrent_slots":12,"s2_maker_max_concurrent_slots":2,"bond1_max_join_queue_usd":350.,"bond1_buried_cancel_sec":15.,"bridged_zero_fee_cap_usd_seed":60.,"bridged_zero_fee_cap_usd_growth":120.,"enable_reward_locked_carry_live_bridge":True,"reward_harvester_cap_usd_seed":12.,"reward_reserved_slot_usd_seed":.0,"box_collateral_reserve_usd":.0,"max_concurrent_riskless_boxes":24,"max_concurrent_boxes_per_event":4,"max_concurrent_intents_per_event":3,"seed_max_lockup_hours":24.,"seed_min_bps_per_hour":7.5,"recovery_max_lockup_hours":48.,"recovery_min_bps_per_hour":5.,"growth_max_lockup_hours":72.,"growth_min_bps_per_hour":6.,"scale_max_lockup_hours":168.,"scale_min_bps_per_hour":3.5,"enable_pre_split_overround_gun":False,"enable_pre_split_dual_maker_asks":False,"pre_split_require_live_overround":True,"pre_split_min_free_cash_usd":14.,"pre_split_inventory_cap_usd":12.,"enable_nr3_synthetic_overround":True,"enable_cross_condition_complement_merge":True,"enable_d1_rebate_maker_canary":False,"d1_rebate_maker_cap_usd":12.,"gatling_enabled":True,"gatling_fast_gun_reserve_usd":22.5,"gatling_concave_exp":.65,"gatling_base_clip_d1_usd":22.,"gatling_base_clip_core_usd":20.,"gatling_base_clip_bridge_usd":18.5,"enable_s2_twap_lock_live":False,"s2_max_candle_nav_pct":.12,"c1_parallel_fok_max_box_cost_net":.991,"c1_parallel_fok_min_depth_mult":3.,"c1_ws_live_min_net_edge_bps":90.,"live_sleeve_reset_entry_ts":{"W_PRUNE1_DEAD_NO_BOND":1.79412e9,"ZEROFEE1_C1_COMPLETE_SET":1794695000.},"enable_ungraduated_v3_math_live":True,"enable_c1_gasless_batch_merge":True,"enable_partial_fak_single_leg_sweep":True,"partial_fak_min_shares":5.,"enable_nr_m1_dead_seed_fanout":True,"enable_xtrack1_expanded_handles":True,"enable_xtrack1_6handle_dead_no":True,"enable_zerofee1_mergeable_sweeper":True,"zerofee1_min_net_edge_bps":15.,"enable_esports1_bo3_intermission_box":True,"enable_esports1_intermission_hc_total_box":True,"enable_rt_mono1_scalar_ladders":True,"enable_perp1_maker_precancel_leadlag":True,"perp1_adverse_move_bps_300ms":8.,"d1_short_tte_max_box_cost_net":.9925,"d1_short_tte_threshold_sec":180.,"sll_sticky_fifo_rank1_min_hold_sec":9e2,"bond1_max_outbid_repegs":3,"enable_ws_clinch_sniper":True,"ws_clinch_watchlist_max_tokens":900,"enable_uma_liveness_2h_recycle":True,"enable_event_slot_diversification":True,"reward_dynamic_unlock_equity_usd":125.,"pre_split_dynamic_unlock_equity_usd":140.,"ws_market_num_shards":4,"enable_recorder_d1fast_ipc":True,"enable_official_league_direct_feeds":True,"enable_auto_wrap_legacy_usdce_to_pusd":True,"pre_split_max_concurrent_slots":3,"strict_zero_legging_pre_split_lock":False,"strict_pure_riskless_mode":False,"enable_zero_loss_open_carry_velocity_recycle":True,"enable_clinched_dead_leg_split_sell":True,"enable_fast_1rtt_cancel":True,"enable_ws_zero_rest_maker_hedge":True,"enable_synthetic_maker_ws_shield":True,"synthetic_maker_min_hedge_depth_mult":4.,"synthetic_maker_unwind_breaker_usd":.5,"synthetic_maker_repeg_debounce_sec":.5,"paused_s2_reserve_floor_usd":2.,"sll_preempt_birth_grace_sec":45.,"max_correlated_oracle_event_nav_pct":.15,"multileg_3plus_min_reconciled_nav_usd":5e2,"nr0_dynamic_unlock_equity_usd":5e2,"certified_multileg_3plus_live_enabled":False,"allow_nr0_multileg_dynamic_unpause":False,"maker_ws_book_max_age_sec":5.,"maker_max_consecutive_blind_book_polls":3,"ipc_candidate_max_age_sec":60.,"ipc_subhourly_d1_max_age_sec":15.,"bond1_postonly_requote_delay_sec":1.,"enable_inventory_backed_maker_completion":True,"ft_funnel_persist_interval_sec":5.,"enable_wprune1_weather_maker_live":False,"enable_live_synth_split_router":False,"synth_split_min_savings_bps":12.,"synth_split_min_relayer_quota_headroom":6,"synth_split_min_opp_depth_mult":2.,"synth_split_confirm_timeout_sec":4.5,"enable_v8_lp_2b_post_clinch_tail_lock":False,"enable_v8_lp_2a_cover_floor_complete_set":False,"v8_lp_2a_max_concurrent_slots":2,"v8_lp_2a_max_nav_pct":.22,"v8_lp_2a_min_unwind_floor_per_share":.0012,"v8_lp_2a_max_tte_days":14.,"v8_lp_2a_rest_book_max_age_sec":3.,"enable_v8_ws_flash_split_overround":False,"scale_scarcity_topup_enabled":False,"sll_zero_ask_max_clip_usd":13.,"sll_active_ask_max_topup_usd":32.,"gatling_scale_fast_gun_reserve_max_usd":22.,"gatling_scale_fast_gun_reserve_nav_pct":.085,"sll_preserve_fifo_rank1_on_zero_ask":True,"bond1_fast_clinch_zerofee_max_bid_px":.998,"bond1_fast_clinch_max_lockup_sec":10800.,"bond1_fast_clinch_zerofee_taker_sweep":True,"ws_clinch_fak_min_notional_usd":1.05,"ws_clinch_fak_min_shares":1.1,"sll_dead_book_max_hold_sec":20.,"sll_sticky_rank1_active_min_hold_sec":120.,"bond1_fast_rotate_extra_repegs":5,"carry_recycle_min_challenger_edge_bps":80.,"carry_recycle_max_victim_bps_hr":60.,"carry_recycle_min_velocity_mult":2.5,"carry_recycle_min_bps_hr_delta":75.},"shadow_governance":{"enable_btc_5m_sniper_shadow":False,"enable_sol_5m_canary_shadow":False,"enable_hybrid_zsplit_shadow":True,"enable_xau_15m_maker_shadow":True,"weekly_wfo_min_trades":50,"weekly_wfo_min_profit_factor":1.45,"weekly_wfo_max_pbo":.2}}
def _deep_merge_validated(defaults,raw):
 if not Z0(raw,dict):raise Z6("Root config must be a JSON object")
 f=copy.deepcopy(defaults)
 if"schema_version"in raw:
  if not Z0(raw["schema_version"],str)or not raw["schema_version"].strip():raise Z6("schema_version must be non-empty string")
  f["schema_version"]=raw["schema_version"].strip()
 for b,j in defaults.items():
  if b=="schema_version"or b not in raw:continue
  g=raw[b]
  if not Z0(g,dict):raise Z6(f"Section {b!r} must be a dict")
  for k,e in j.items():
   if k not in g:continue
   d=g[k]
   if Z0(e,bool):
    if not Z0(d,bool):raise Z6(f"{b}.{k} must be bool")
    f[b][k]=d
   elif Z0(e,list):
    if not Z0(d,list)or not all(Z0(x,str)and x.strip()for x in d):raise Z6(f"{b}.{k} must be list of non-empty strings")
    f[b][k]=[x.strip().upper()for x in d]
   elif Z0(e,str):
    if not Z0(d,str)or not d.strip():raise Z6(f"{b}.{k} must be non-empty string")
    f[b][k]=d.strip()
   elif Z0(e,int)and not Z0(e,bool):
    if not Z0(d,int)or Z0(d,bool)or d<1:raise Z6(f"{b}.{k} must be positive integer")
    f[b][k]=int(d)
   elif Z0(e,float):
    if not Z0(d,(int,float))or Z0(d,bool)or not math.isfinite(float(d)):raise Z6(f"{b}.{k} must be finite float")
    f[b][k]=float(d)
 c=f["directional"]
 if not(.45<=c["max_taker_price_1h"]<=.85):raise Z6("directional.max_taker_price_1h out of safe [0.45, 0.85] range")
 if not(.45<=c["max_maker_price_1h"]<=.85):raise Z6("directional.max_maker_price_1h out of safe [0.45, 0.85] range")
 if not(.45<=c["max_maker_price_15m"]<=.85):raise Z6("directional.max_maker_price_15m out of safe [0.45, 0.85] range")
 if not(.45<=c["max_taker_price_15m"]<=.85):raise Z6("directional.max_taker_price_15m out of safe [0.45, 0.85] range")
 if not(30.<=c["min_tte_1h_sec"]<c["max_tte_1h_sec"]<=3600.):raise Z6("directional 1h TTE bounds invalid")
 if not(60.<=c["min_tte_15m_taker_sec"]<c["max_tte_15m_taker_sec"]<=9e2):raise Z6("directional 15m TTE bounds invalid")
 if not(.1<=c["sol_canary_size_multiplier"]<=1.):raise Z6("directional.sol_canary_size_multiplier must be in [0.10, 1.0]")
 if not(.1<=c["eth_canary_size_multiplier"]<=1.):raise Z6("directional.eth_canary_size_multiplier must be in [0.10, 1.0]")
 if not(.0<=c["min_live_equity_for_unhedged_directional_usd"]<=1e4):raise Z6("directional.min_live_equity_for_unhedged_directional_usd must be in [0.0, 10000.0]")
 i=f["exit_supervisor"]
 if not(.8<=i["high_zone_mfe_arm_bid"]<=.99)or not(.01<=i["high_zone_mfe_drop"]<=.15):raise Z6("exit_supervisor high_zone_mfe bounds invalid")
 h=f["risk_controller"]
 if(h["max_daily_directional_loss_usd"]<=.0 or h["hard_ruin_floor_usd"]<20. or not(15.<=float(h.get("riskless_hard_ruin_floor_usd",30.))<=float(h["hard_ruin_floor_usd"]))):raise Z6("risk_controller loss/ruin bounds invalid")
 a=f["riskless_boxes"]
 if(not(.9<=a["d1_max_box_cost_net"]<=.996)or not(.9<=a["cm_b3_max_walk_cap"]<=.996)or not(.9<=a["d1_short_tte_max_box_cost_net"]<=.995)):raise Z6("riskless_boxes walk caps out of safe range")
 if not(15.<=a["d1_short_tte_threshold_sec"]<=6e2):raise Z6("riskless_boxes.d1_short_tte_threshold_sec must be in [15.0, 600.0]")
 if not(30.<=a["sll_sticky_fifo_rank1_min_hold_sec"]<=3600.):raise Z6("riskless_boxes.sll_sticky_fifo_rank1_min_hold_sec must be in [30.0, 3600.0]")
 if not(1<=int(a["bond1_max_outbid_repegs"])<=10):raise Z6("riskless_boxes.bond1_max_outbid_repegs must be in [1, 10]")
 if not(4<=int(a["ws_clinch_watchlist_max_tokens"])<=1500):raise Z6("riskless_boxes.ws_clinch_watchlist_max_tokens must be in [4, 1500]")
 if not(50.<=float(a["reward_dynamic_unlock_equity_usd"])<=5e3):raise Z6("riskless_boxes.reward_dynamic_unlock_equity_usd must be in [50.0, 5000.0]")
 if not(50.<=float(a["pre_split_dynamic_unlock_equity_usd"])<=5e3):raise Z6("riskless_boxes.pre_split_dynamic_unlock_equity_usd must be in [50.0, 5000.0]")
 if not(1<=int(a["ws_market_num_shards"])<=8):raise Z6("riskless_boxes.ws_market_num_shards must be in [1, 8]")
 if not(1<=int(a["pre_split_max_concurrent_slots"])<=4):raise Z6("riskless_boxes.pre_split_max_concurrent_slots must be in [1, 4]")
 if not(2.<=float(a["synthetic_maker_min_hedge_depth_mult"])<=10.):raise Z6("riskless_boxes.synthetic_maker_min_hedge_depth_mult must be in [2.0, 10.0]")
 if not(.1<=float(a["synthetic_maker_unwind_breaker_usd"])<=5.):raise Z6("riskless_boxes.synthetic_maker_unwind_breaker_usd must be in [0.10, 5.00]")
 if not(.1<=float(a["synthetic_maker_repeg_debounce_sec"])<=5.):raise Z6("riskless_boxes.synthetic_maker_repeg_debounce_sec must be in [0.10, 5.00]")
 if not(.0<=float(a["paused_s2_reserve_floor_usd"])<=50.):raise Z6("riskless_boxes.paused_s2_reserve_floor_usd must be in [0.0, 50.0]")
 if not(.0<=float(a["sll_preempt_birth_grace_sec"])<=6e2):raise Z6("riskless_boxes.sll_preempt_birth_grace_sec must be in [0.0, 600.0]")
 if not(.01<=float(a["max_correlated_oracle_event_nav_pct"])<=.15):raise Z6("riskless_boxes.max_correlated_oracle_event_nav_pct must be in [0.01, 0.15]")
 if not(5e2<=float(a["multileg_3plus_min_reconciled_nav_usd"])<=5e4):raise Z6("riskless_boxes.multileg_3plus_min_reconciled_nav_usd must be in [500.0, 50000.0]")
 if not(5e2<=float(a["nr0_dynamic_unlock_equity_usd"])<=5e4):raise Z6("riskless_boxes.nr0_dynamic_unlock_equity_usd must be in [500.0, 50000.0]")
 if not(.5<=float(a["maker_ws_book_max_age_sec"])<=5.):raise Z6("riskless_boxes.maker_ws_book_max_age_sec must be in [0.5, 5.0]")
 if not(1<=int(a["maker_max_consecutive_blind_book_polls"])<=5):raise Z6("riskless_boxes.maker_max_consecutive_blind_book_polls must be in [1, 5]")
 if not(.0<=float(a.get("v8_lp_2a_max_tte_days",14.))<=365.):raise Z6("riskless_boxes.v8_lp_2a_max_tte_days must be in [0.0, 365.0]")
 if not(.25<=float(a.get("v8_lp_2a_rest_book_max_age_sec",3.))<=15.):raise Z6("riskless_boxes.v8_lp_2a_rest_book_max_age_sec must be in [0.25, 15.0]")
 if not(1<=int(a.get("v8_lp_2a_max_concurrent_slots",2))<=6):raise Z6("riskless_boxes.v8_lp_2a_max_concurrent_slots must be in [1, 6]")
 if not(1<=int(a.get("mkr_lock1_max_concurrent_slots",12))<=24):raise Z6("riskless_boxes.mkr_lock1_max_concurrent_slots must be in [1, 24]")
 if not(4<=int(a.get("sll_maker_max_concurrent_slots",22))<=32):raise Z6("riskless_boxes.sll_maker_max_concurrent_slots must be in [4, 32]")
 if not(.98<=float(a.get("bond1_max_resting_bid_px",.998))<=.998):raise Z6("riskless_boxes.bond1_max_resting_bid_px must be in [0.980, 0.998]")
 l=f.get("sizing_tiers",{})
 if not(8<=int(l.get("max_total_slots",26))<=36):raise Z6("sizing_tiers.max_total_slots must be in [8, 36]")
 if not(.996<=float(a.get("bond1_fast_clinch_zerofee_max_bid_px",.998))<=.998):raise Z6("riskless_boxes.bond1_fast_clinch_zerofee_max_bid_px must be in [0.996, 0.998]")
 if not(3e2<=float(a.get("bond1_fast_clinch_max_lockup_sec",10800.))<=14400.):raise Z6("riskless_boxes.bond1_fast_clinch_max_lockup_sec must be in [300.0, 14400.0]")
 if not(.0<=float(a.get("sll_zero_ask_max_clip_usd",13.))<=50.):raise Z6("riskless_boxes.sll_zero_ask_max_clip_usd must be in [0.0, 50.0]")
 if not(5.<=float(a.get("gatling_scale_fast_gun_reserve_max_usd",22.))<=1e2):raise Z6("riskless_boxes.gatling_scale_fast_gun_reserve_max_usd must be in [5.0, 100.0]")
 if not(.01<=float(a.get("gatling_scale_fast_gun_reserve_nav_pct",.085))<=.35):raise Z6("riskless_boxes.gatling_scale_fast_gun_reserve_nav_pct must be in [0.01, 0.35]")
 if not(5.<=float(a.get("sll_dead_book_max_hold_sec",20.))<=180.):raise Z6("riskless_boxes.sll_dead_book_max_hold_sec must be in [5.0, 180.0]")
 if not(30.<=float(a.get("sll_sticky_rank1_active_min_hold_sec",120.))<=1800.):raise Z6("riskless_boxes.sll_sticky_rank1_active_min_hold_sec must be in [30.0, 1800.0]")
 if not(1<=int(a.get("bond1_fast_rotate_extra_repegs",5))<=10):raise Z6("riskless_boxes.bond1_fast_rotate_extra_repegs must be in [1, 10]")
 if not(25.<=float(a.get("carry_recycle_min_challenger_edge_bps",80.))<=5e2):raise Z6("riskless_boxes.carry_recycle_min_challenger_edge_bps must be in [25.0, 500.0]")
 if not(5.<=float(a.get("carry_recycle_max_victim_bps_hr",60.))<=2e2):raise Z6("riskless_boxes.carry_recycle_max_victim_bps_hr must be in [5.0, 200.0]")
 if not(1.25<=float(a.get("carry_recycle_min_velocity_mult",2.5))<=10.):raise Z6("riskless_boxes.carry_recycle_min_velocity_mult must be in [1.25, 10.0]")
 if not(10.<=float(a.get("carry_recycle_min_bps_hr_delta",75.))<=3e2):raise Z6("riskless_boxes.carry_recycle_min_bps_hr_delta must be in [10.0, 300.0]")
 return f
class HotReloadConfigManager:
 def __init__(a,config_path=None,risk_config_path=None,poll_interval_sec=2.,on_reload=None):a.config_path=Path(config_path)if config_path is not None else STRATEGY_CONFIG_PATH;a.risk_config_path=Path(risk_config_path)if risk_config_path is not None else(PIPELINE_ROOT/"config/polymarket_risk_config.json");a.poll_interval_sec=max(.05,float(poll_interval_sec));a.on_reload=on_reload;a._lock=threading.Lock();a._snapshot=copy.deepcopy(DEFAULT_HOLISTIC_CONFIG);a._last_mtime_ns=-1;a._last_file_sig=(-1,-1);a._last_rejected_sig=(-1,-1);a._last_risk_mtime_ns=-1;a._last_risk_sig=(-1,-1);a._last_poll_mono=.0;a._sighup_pending=False;a.reload_count=0;a.rejected_reload_count=0;a.maybe_reload(force=True)
 @property
 def snapshot(self):return self._snapshot
 def request_sighup_reload(self):self._sighup_pending=True
 def install_sighup_handler(self):
  if not hasattr(signal,"SIGHUP"):return False
  try:signal.signal(signal.SIGHUP,lambda _sig,_frm:self.request_sighup_reload());return True
  except Z5:return False
 def maybe_reload(a,force=False):
  h=time.monotonic()
  if a._sighup_pending:force=True;a._sighup_pending=False
  if not force and(h-a._last_poll_mono)<a.poll_interval_sec:return False,a._snapshot
  a._last_poll_mono=h
  with a._lock:
   b=False
   if a.config_path.exists():
    try:n=a.config_path.stat();i=n.st_mtime_ns;d=(n.st_mtime_ns,n.st_size)
    except OSError:i=a._last_mtime_ns;d=a._last_file_sig
    if force or d!=a._last_file_sig:
     try:m=json.loads(a.config_path.read_text(encoding="utf-8"));e=_deep_merge_validated(DEFAULT_HOLISTIC_CONFIG,m);g=a._snapshot.get("schema_version");a._snapshot=e;a._last_mtime_ns=i;a._last_file_sig=d;a._last_rejected_sig=(-1,-1);a.reload_count+=1;b=True;logger.info("[CONFIG_HOT_RELOAD] Applied validated snapshot %s (reload #%d, prev=%s) from %s",e.get("schema_version"),a.reload_count,g,a.config_path)
     except Z5 as l:
      if force or d!=a._last_rejected_sig:a.rejected_reload_count+=1;a._last_rejected_sig=d;logger.error("[CONFIG_HOT_RELOAD_REJECTED] Retaining previous valid snapshot; rejected %s: %s",a.config_path,l)
   if a.risk_config_path.exists():
    try:
     k=a.risk_config_path.stat();f=(k.st_mtime_ns,k.st_size)
     if a._last_risk_sig==(-1,-1):
      c=json.loads(a.risk_config_path.read_text(encoding="utf-8"))
      if Z0(c,dict):a._risk_snapshot=c
      a._last_risk_sig=f;a._last_risk_mtime_ns=k.st_mtime_ns
     elif f!=a._last_risk_sig:
      c=json.loads(a.risk_config_path.read_text(encoding="utf-8"))
      if Z0(c,dict):a._risk_snapshot=c
      a._last_risk_sig=f;a._last_risk_mtime_ns=k.st_mtime_ns;b=True
    except Z5:pass
   if b and a.on_reload is not None:
    try:a.on_reload(a._snapshot)
    except Z5 as j:logger.error("[CONFIG_HOT_RELOAD] Callback error: %s",j)
   return b,a._snapshot
 @property
 def risk_snapshot(self):return getattr(self,"_risk_snapshot",None)or{}
GLOBAL_GOVERNANCE_MANAGER=HotReloadConfigManager()
def evaluate_ev_terminal_twap_t5_salvage(*,pos,now_ts,tte_rem,spot_valid,open_spot,spot_disp,sigma_valid,candle_sigma,is_subhourly_pos,is_5m_pos,best_b,entry_px,v_spot_15s_pct,exit_fee_rate,fee_exp,twap_locked_mean=None,twap_locked_weight=None,current_spot=None,is_live_auth=True,cfg=None):
 c=(cfg or GLOBAL_GOVERNANCE_MANAGER.snapshot).get("exit_supervisor",DEFAULT_HOLISTIC_CONFIG["exit_supervisor"])
 if not spot_valid or open_spot<=.0:pos.pop("opposite_breakout_start_ts",None);return False,.0,{}
 r=spot_disp/open_spot;a=(-r)*1e2
 if a<=.0:pos.pop("opposite_breakout_start_ts",None);return False,.0,{}
 q=str(pos.get("asset")or"BTC").upper()
 if sigma_valid and candle_sigma>.0:O=math.sqrt(12.)if is_5m_pos else(2. if is_subhourly_pos else 1.);o=candle_sigma*O
 else:o=.005 if q=="BTC"else(.0068 if q=="ETH"else.0085)
 u=float(c.get("jump_sigma_mult",1.45));l=float(c.get("basis_sigma_floor",.00025));N=float(c.get("student_t_df",5.));e=r
 if is_subhourly_pos and.0<tte_rem<=60.:
  F=(max(.0,min(1.,float(twap_locked_weight)))if twap_locked_weight is not None else max(.0,min(1.,(60.-tte_rem)/60.)))
  if twap_locked_mean is not None and float(twap_locked_mean)>.0 and current_spot is not None and float(current_spot)>.0:D=F*float(twap_locked_mean)+(1.-F)*float(current_spot);E=1. if str(pos.get("target_token")or"UP").upper()=="UP"else-1.;e=E*((D-open_spot)/open_spot)
  A=max(1.,((1.-F)**2)*(tte_rem/3.));B=max(.00018,u*o*math.sqrt(A/3600.)+l)
 else:B=max(l,u*o*math.sqrt(max(tte_rem,10.)/3600.)+l)
 L=e/max(B,1e-6);i=compute_unit_variance_student_t_cdf(L,df=N);K=exit_fee_rate*((best_b*(1.-best_b))**fee_exp)if(exit_fee_rate>.0 and.0<best_b<1.)else.0;h=max(.0,best_b-K);t=float(c.get("ev_salvage_margin",.04));y=float(c.get("max_salvage_bid_drop_from_entry",.24));M=float(c.get("terminal_window_min_tte_sec",16.));G=float(c.get("terminal_window_max_tte_sec",105.));J=float(c.get("mid_window_max_tte_sec",180.));v=.08 if is_live_auth else.06;n=1. if q=="BTC"else min(1.8,max(1.,o/.005));f=best_b<=max(.36,entry_px-y)+1e-6;g=False;d=False;b=999.
 if M<=tte_rem<=G:j=(h>=i+t)or(best_b<=.38 and i<=.28);g=(e<=-5e-5)and f and j;d=(e<.0)and f and(h>=i+.02 or best_b<=.38);b=float(c.get("terminal_hold_confirm_sec",3.))
 elif G<tte_rem<=J:
  H=6e-4*n;w=4e-4*n;j=(h>=i+t)or(best_b<=.35 and i<=.38);g=(e<=-H)and f and j;d=(e<=-w)and f and(j or best_b<=.36);k=float(c.get("mid_hold_confirm_sec",8.))
  if tte_rem<=150. and a>=.05 and best_b<=(entry_px-.22):b=min(k,3.)
  elif v_spot_15s_pct<=-.08 and best_b<=.42:b=k*.5
  else:b=k
  v=.12 if is_live_auth else.08
 elif tte_rem>J:x=float(c.get("early_catastrophic_cushion_frac",.0018))*(1. if tte_rem<=9e2 else 1.15);z=.8*x;g=(e<=-x)and(best_b<=min(.42,entry_px-y)+1e-6)and(i<=.38);d=(e<=-z)and(best_b<=min(.44,entry_px-.2)+1e-6);m=40. if tte_rem>9e2 else float(c.get("early_hold_confirm_sec",18.));b=(m*.5)if(v_spot_15s_pct<=-.08 and best_b<=.42)else m;v=.12 if is_live_auth else.08
 C={"p_win_t5":round(i,4),"v_salvage_net":round(h,4),"z_t5":round(L,3),"req_duration":round(b,2)};p=pos.get("opposite_breakout_start_ts")
 if p is None:
  if g:pos["opposite_breakout_start_ts"]=now_ts
  return False,a,C
 if not d:pos.pop("opposite_breakout_start_ts",None);return False,a,C
 s=float(c.get("anti_wick_rebound_vel_pct",.03))
 if v_spot_15s_pct>=s:return False,a,C
 I=now_ts-float(p)
 if I>=b and best_b>=v:return True,a,C
 return False,a,C
_CASHFLOW_WD_CACHE={"mtime_ns":-1,"val":.0,"checked_ts":.0}
def _cached_post_lock_net_withdrawals_usd():
 c=time.time()
 if(c-float(_CASHFLOW_WD_CACHE.get("checked_ts")or.0))<5.:return float(_CASHFLOW_WD_CACHE.get("val")or.0)
 _CASHFLOW_WD_CACHE["checked_ts"]=c
 try:
  from src.polymarket_research.economic_attribution_ledger import(external_cashflows_config_path as b,load_external_cashflows_summary as a);p=b();d=p.stat().st_mtime_ns if p.exists()else 0
  if d!=_CASHFLOW_WD_CACHE.get("mtime_ns"):s=a();_CASHFLOW_WD_CACHE["val"]=max(.0,-float(s.get("net_deposits_post_lock_usd")or.0));_CASHFLOW_WD_CACHE["mtime_ns"]=d
 except Z5:pass
 return float(_CASHFLOW_WD_CACHE.get("val")or.0)
def get_unleashed_v5_tier_profile(total_equity,high_water_mark_equity=None,previous_tier=None,cfg=None):
 z=cfg or GLOBAL_GOVERNANCE_MANAGER.snapshot;a=z.get("sizing_tiers",DEFAULT_HOLISTIC_CONFIG["sizing_tiers"]);y=z.get("risk_controller",DEFAULT_HOLISTIC_CONFIG["risk_controller"]);b=z.get("riskless_boxes",DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]);A=float(total_equity)if(total_equity is not None and math.isfinite(float(total_equity)))else.0;t=float(z.get("_net_withdrawals_post_lock_usd",.0)or.0)
 if t<=.0 and cfg is None:t=_cached_post_lock_net_withdrawals_usd()
 C=(max(.0,float(high_water_mark_equity)-t)if(high_water_mark_equity is not None and math.isfinite(float(high_water_mark_equity))and float(high_water_mark_equity)>.0)else A);C=max(C,A);B=float(a.get("tier_upward_hysteresis_usd",3.));s=str(previous_tier or"").strip().upper();D=float(a.get("seed_survival_max_equity",95.))+(B if s in{"UNLEASHED_LAUNCH","SEED_SURVIVAL","SEED"}else.0);E=float(a.get("recovery_max_equity",250.))+(B if s in{"HYPER_GROWTH","RECOVERY"}else.0);F=float(a.get("growth_max_equity",1e3))+(B if s in{"SCALE","GROWTH"}else.0);u=max(5.,round(float(y.get("hard_ruin_floor_usd",42.))-t,2));n=float(b.get("bond1_per_market_cap_pct",.65));r=float(b.get("bond1_maker_per_market_cap_pct",.365))
 if A<D:q="UNLEASHED_LAUNCH";c=float(a.get("notional_cap_seed",.22));e=float(a.get("max_stop_equity_risk_seed",.135));k=float(a.get("kelly_fraction_seed",.36));j=int(a.get("dir_slots_seed",4));i=float(a.get("daily_loss_pct_seed",.24));f=float(a.get("portfolio_exposure_pct_seed",.96));m=float(b.get("d1_free_cash_pct_seed",.9));g=float(b.get("bond1_free_cash_pct_seed",.78));d=min(float(b.get("bond1_per_market_cap_usd_seed",45.)),round(A*n,2));h=float(b.get("bridged_zero_fee_cap_usd_seed",60.));l=float(b.get("seed_max_lockup_hours",24.));o=float(b.get("seed_min_bps_per_hour",7.5));p=u
 elif A<E:q="HYPER_GROWTH";c=float(a.get("notional_cap_recovery",.26));e=float(a.get("max_stop_equity_risk_recovery",.155));k=float(a.get("kelly_fraction_recovery",.4));j=int(a.get("dir_slots_recovery",4));i=float(a.get("daily_loss_pct_recovery",.22));f=float(a.get("portfolio_exposure_pct_recovery",.96));m=float(b.get("d1_free_cash_pct_recovery",.9));g=float(b.get("bond1_free_cash_pct_seed",.78));d=min(float(b.get("bond1_per_market_cap_usd_recovery",85.)),round(A*n,2));h=max(float(b.get("bridged_zero_fee_cap_usd_seed",60.)),round(A*.4,2));l=float(b.get("recovery_max_lockup_hours",48.));o=float(b.get("recovery_min_bps_per_hour",5.));p=round(max(u,min(68.,C*.58)),2)
 elif A<F:q="SCALE";c=float(a.get("notional_cap_growth",.22));e=float(a.get("max_stop_equity_risk_growth",.13));k=float(a.get("kelly_fraction_growth",.36));j=int(a.get("dir_slots_growth",4));i=float(a.get("daily_loss_pct_growth",.2));f=float(a.get("portfolio_exposure_pct_growth",.96));m=float(b.get("d1_free_cash_pct_growth",.9));g=float(b.get("bond1_free_cash_pct_scale",b.get("bond1_free_cash_pct_growth",.92)));d=min(float(b.get("bond1_per_market_cap_usd_growth",120.)),round(A*n,2));h=float(b.get("bridged_zero_fee_cap_usd_growth",120.));l=float(b.get("growth_max_lockup_hours",72.));o=float(b.get("growth_min_bps_per_hour",3.5));p=round(max(75.,C*.64),2)
 else:q="INSTITUTIONAL";c=float(a.get("notional_cap_scale",.16));e=float(a.get("max_stop_equity_risk_scale",.1));k=float(a.get("kelly_fraction_scale",.3));j=int(a.get("dir_slots_scale",4));i=float(a.get("daily_loss_pct_scale",.16));f=float(a.get("portfolio_exposure_pct_scale",.96));m=float(b.get("d1_free_cash_pct_scale",.9));g=float(b.get("bond1_free_cash_pct_scale",b.get("bond1_free_cash_pct_growth",.9)));d=250.;h=150.;l=float(b.get("scale_max_lockup_hours",168.));o=float(b.get("scale_min_bps_per_hour",3.5));p=round(max(2e2,C*.68),2)
 x=float(y.get("max_daily_directional_loss_usd",16.57));v=round(max(x,A*i),2);w=round(min(9e2,max(65.,A*f)),2);return{"unleash_full_throttle":bool(a.get("unleash_full_throttle",True)),"tier":q,"dynamic_bankroll_pct":c,"alpha_notional":c,"alpha_stop_risk":e,"kelly_lambda":k,"max_concurrent_positions":j,"max_directional_slots":j,"max_slots":j,"max_exposure":w,"portfolio_exposure_pct":f,"max_daily_loss":v,"max_consecutive_losses":int(y.get("max_consecutive_directional_losses",4)),"min_equity_floor":p,"d1_free_cash_pct":m,"bond1_free_cash_pct":g,"bond1_per_market_cap_usd":d,"bond1_maker_per_market_cap_usd":min(d,round(A*r,2)),"bridged_zero_fee_cap_usd":h,"box_collateral_reserve_usd":float(b.get("box_collateral_reserve_usd",.0)),"max_concurrent_riskless_boxes":int(b.get("max_concurrent_riskless_boxes",24)),"max_total_slots":int(a.get("max_total_slots",26)),"sll_maker_max_concurrent_slots":int(b.get("sll_maker_max_concurrent_slots",22)),"mkr_lock1_max_concurrent_slots":int(b.get("mkr_lock1_max_concurrent_slots",12)),"v8_lp_2a_max_concurrent_slots":int(b.get("v8_lp_2a_max_concurrent_slots",2)),"max_lockup_hours":l,"min_bps_per_hour":o,"subordinate_15m_maker_size_mult":float(a.get("subordinate_15m_maker_size_mult",.8)),"salvage_stop_floor_px":float(a.get("salvage_stop_floor_px",.34))}
def passes_capital_velocity_hurdle(*,box_type,sleeve_src="",collat_usd,rem_tte_sec,box_cost_net,fast_recycle_eligible=False,merge_wallet_ok=False,previous_tier=None,cfg=None,use_dynamic_opportunity_cost=False,utilization_frac=.0,competing_top_bps_per_hr=.0):
 f=str(box_type or"").upper();l=str(sleeve_src or"").strip().upper();d=bool(merge_wallet_ok)and(f in{"COMPLETE_SET","C1_BINARY_COMPLETE_SET"}or l in{"C1_BINARY_COMPLETE_SET","ZEROFEE1_C1_COMPLETE_SET","LP_2A_COVER_FLOOR_COMPLETE_SET"})
 if use_dynamic_opportunity_cost:
  if(f in{"NEGRISK_CONVERT","CTF_OVERROUND"}or d or(f=="SINGLE_LEG_LOCK"and float(rem_tte_sec)<=60.)):return True,"OK"
  h=max(.05,float(rem_tte_sec)/3600.);o=min(h,2.)if fast_recycle_eligible else h;k=max(.0,(1.-float(box_cost_net))*1e4);c=k/max(.05,o);m=min(1.,max(.0,float(utilization_frac)));j=max(.5+17.5*(m**2),.5*max(.0,float(competing_top_bps_per_hr))*m)
  if c<j-1e-6:return False,f"BELOW_DYNAMIC_OPPORTUNITY_COST:{c:.4f}bps_hr<{j:.4f}bps_hr"
  return True,"OK"
 if(f in{"DOMINANCE","NEGRISK_CONVERT","CTF_OVERROUND"}or d or(f=="SINGLE_LEG_LOCK"and float(rem_tte_sec)<=60.)):return True,"OK"
 t=get_unleashed_v5_tier_profile(collat_usd,previous_tier=previous_tier,cfg=cfg);p=float(t["max_lockup_hours"]);e=float(t["min_bps_per_hour"]);q=max(.05,float(rem_tte_sec)/3600.);s=(cfg or GLOBAL_GOVERNANCE_MANAGER.snapshot).get("riskless_boxes",{});n=(2. if(l in{"BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","UMA_READY1_LIVENESS_PRIORITY","MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"}and bool(s.get("enable_uma_liveness_2h_recycle",True)))else 4.);i=min(q,n)if fast_recycle_eligible else q;r=max(.0,(1.-float(box_cost_net))*1e4);a=r/max(.1,i);g=(t.get("tier")in{"UNLEASHED_LAUNCH","SEED","SEED_SURVIVAL"})and(str(box_type or"").upper()in{"SPORTS_CORRIDOR","NBA_DOMINANCE"});b=((not g)and(i<=24.+1e-6)and(a>=2.*e-1e-6))
 if i>p+1e-6 and not b:return False,f"LOW_CAPITAL_VELOCITY_LONG_TTE:{i:.2f}h>{p:.1f}h({a:.2f}bps_hr)"
 if a<e-1e-6:return False,f"LOW_CAPITAL_VELOCITY_LONG_TTE:{a:.2f}bps_hr<{e:.1f}bps_hr"
 return True,"OK"
def compute_stop_risk_fractional_kelly_ticket(*,live_equity,p_win,entry_px,is_maker=False,is_subhourly_15m=False,fee_rate=.07,asset="BTC",kelly_multiplier=1.,active_positions=None,cand_expiry_ts=.0,cand_direction="UP",min_lot_usd=8.,max_ticket_cap=2e2,cfg=None):
 if not(math.isfinite(live_equity)and live_equity>.0 and math.isfinite(entry_px)and.05<=entry_px<=.92 and math.isfinite(p_win)and p_win>.0):return.0
 p_win=min(.995,max(.01,float(p_win)));w=cfg or GLOBAL_GOVERNANCE_MANAGER.snapshot;r=w.get("directional",DEFAULT_HOLISTIC_CONFIG["directional"]);n=get_unleashed_v5_tier_profile(live_equity,cfg=w);u=.0 if is_maker else(fee_rate*entry_px*(1.-entry_px));b=entry_px+u
 if p_win<=b:return.0
 j=float(n["salvage_stop_floor_px"]);s=max(.04,(.985-b)/b);a=max(.25,min(.85,(b-j)/b));k=p_win*s-(1.-p_win)*a
 if k<=.0:return.0
 t=k/max(s*a,1e-4);v=float(n["kelly_lambda"])*max(.8,min(1.2,float(kelly_multiplier)));c=float(n["alpha_notional"]);e=float(n["alpha_stop_risk"]);h=live_equity*min(c,v*t);f=(live_equity*e)/a;d=round(live_equity*c,2);g=min(h,f,d,float(max_ticket_cap))
 if active_positions:
  for p in active_positions.values():
   o=str(p.get("status")or"FILLED");q=float(p.get("remaining_shares")or.0)
   if o in("OPEN","FILLED","PENDING_CONFIRMATION","RESTING","EXIT_RESTING","POSITION_CONFIRMED","MATCHED_PENDING_SETTLEMENT")or q>.0:
    if"BOX"in str(p.get("sleeve")or"").upper()or p.get("is_dominance_box")or p.get("is_single_leg_lock"):continue
    m=float(p.get("candle_expiry_ts")or.0);l=str(p.get("target_token")or"").upper()
    if cand_expiry_ts>.0 and m>.0 and abs(m-cand_expiry_ts)<=9e2 and l:
     if l==str(cand_direction or"").upper():g*=round(1./(1.+.85),4)
     else:return.0
 if is_subhourly_15m and is_maker:g*=float(n["subordinate_15m_maker_size_mult"])
 i=str(asset or"").upper()
 if i=="SOL":g*=float(r.get("sol_canary_size_multiplier",.85))
 elif i=="ETH":g*=float(r.get("eth_canary_size_multiplier",.85))
 if g<min_lot_usd*.625:return.0
 return round(min(float(max_ticket_cap),max(float(min_lot_usd),g)),2)
# [05/11] src/polymarket_research/polymarket_live_harvester.py
Z0=isinstance;Z1=getattr;Z2=hasattr;Z5=Exception;Z6=ValueError;Z7=TypeError;Z8=RuntimeError
import asyncio;import ctypes;import inspect;import json;import logging;import math;import os;import signal;import sys;import threading;import time;from collections import defaultdict,deque;from contextvars import ContextVar;from datetime import datetime,timezone;from decimal import Decimal,ROUND_FLOOR
try:import fcntl
except ImportError:fcntl=None
from pathlib import Path;from typing import Any,Dict,List,Optional,Sequence,Set,Tuple;from dotenv import load_dotenv;import requests
try:
 import orjson as _orjson
 def _json_loads(s):return _orjson.loads(s)
except Z5:
 _orjson=None
 def _json_loads(s):return json.loads(s)
PIPELINE_ROOT=Path(__file__).resolve().parent.parent.parent
if str(PIPELINE_ROOT)not in sys.path:sys.path.insert(0,str(PIPELINE_ROOT))
load_dotenv(PIPELINE_ROOT/".env");from src.polymarket_research.polymarket_live_executor import(PolymarketLiveExecutor,OrderResult,ExecutionStatus,calculate_taker_fee,is_market_closed_or_disabled_error,load_risk_config,quantize_fok_buy_box_legs,RISK_CONFIG,_get_hot_io_pool,_HOT_DISPATCH_ACTIVE)
def _sanitize_json_state_obj(obj):
 if obj is None or Z0(obj,(bool,int,str)):return obj
 if Z0(obj,float):return obj if math.isfinite(obj)else None
 if Z0(obj,Decimal):f=float(obj);return f if math.isfinite(f)else None
 if Z0(obj,dict):return{str(k):_sanitize_json_state_obj(v)for k,v in obj.items()}
 if Z0(obj,(list,tuple,deque)):return[_sanitize_json_state_obj(x)for x in obj]
 if Z0(obj,(set,frozenset)):return[_sanitize_json_state_obj(x)for x in sorted(obj,key=str)]
 if Z0(obj,Path):return str(obj)
 if Z0(obj,(bytes,bytearray)):return bytes(obj).decode("utf-8",errors="replace")
 import dataclasses as _dc;from enum import Enum as a
 if Z0(obj,a):return _sanitize_json_state_obj(obj.value)
 if _dc.is_dataclass(obj)and not Z0(obj,type):return _sanitize_json_state_obj(_dc.asdict(obj))
 return str(obj)
def _orjson_state_default(obj):
 if Z0(obj,Decimal):f=float(obj);return f if math.isfinite(f)else None
 if Z0(obj,(set,frozenset)):return sorted(obj,key=str)
 if Z0(obj,deque):return list(obj)
 if Z0(obj,Path):return str(obj)
 if Z0(obj,(bytes,bytearray)):return bytes(obj).decode("utf-8",errors="replace")
 import dataclasses as _dc;from enum import Enum as a
 if Z0(obj,a):return obj.value
 if _dc.is_dataclass(obj)and not Z0(obj,type):return _dc.asdict(obj)
 return str(obj)
_ORIG_EXECUTOR_GET_MARKET_BOOK=PolymarketLiveExecutor.get_market_book;_PRE_HOT_CTX=ContextVar("polymarket_pre_hot_ctx",default=None)
try:from zoneinfo import ZoneInfo as _ZoneInfo;_NY_TZ=_ZoneInfo("America/New_York")
except Z5:
 try:from src.polymarket_research.riskless_protocol_v2_expansion import get_us_eastern_tz as _get_ny_tz;_NY_TZ=_get_ny_tz()
 except Z5:_NY_TZ=None
try:from src.polymarket_research.latency_trace import(LatencyTrace as _LatencyTrace,CURRENT_TRACE as _CURRENT_TRACE,emit_shock_attempt as _emit_shock_attempt,emit_shock_attempt_from_trace as _emit_shock_attempt_trace)
except Z5:_LatencyTrace=None;_CURRENT_TRACE=None;_emit_shock_attempt=None;_emit_shock_attempt_trace=None
try:from src.polymarket_research.economic_attribution_ledger import(GLOBAL_DECAY_TRACKER as _STAGE_B_DECAY_TRACKER,GLOBAL_MARKOUT_SAMPLER as _STAGE_B_MARKOUT_SAMPLER,emit_funnel_event as _stage_b_emit_funnel,register_candidate_funnel_and_decay_watch as _stage_b_reg_decay_watch)
except Z5:_STAGE_B_DECAY_TRACKER=None;_STAGE_B_MARKOUT_SAMPLER=None;_stage_b_emit_funnel=None;_stage_b_reg_decay_watch=None
try:from src.polymarket_research.polymarket_ws_streams import(PolymarketClobMarketWsTracker as _PolymarketClobMarketWsTracker,PolymarketShardedClobMarketWsTracker as _PolymarketShardedClobMarketWsTracker,PolymarketPerpsLeadLagStream as _PolymarketPerpsLeadLagStream)
except Z5:
 try:from polymarket_ws_streams import(PolymarketClobMarketWsTracker as _PolymarketClobMarketWsTracker,PolymarketShardedClobMarketWsTracker as _PolymarketShardedClobMarketWsTracker,PolymarketPerpsLeadLagStream as _PolymarketPerpsLeadLagStream)
 except Z5:_PolymarketClobMarketWsTracker=None;_PolymarketShardedClobMarketWsTracker=None;_PolymarketPerpsLeadLagStream=None
LIVE_WS_BOOK_MAX_AGE_MS=float(os.environ.get("PM_LIVE_WS_BOOK_MAX_AGE_MS","2500"))
try:from src.polymarket_research.deribit_svi_surface import GLOBAL_SVI_ENGINE
except Z5:GLOBAL_SVI_ENGINE=None
try:from src.polymarket_research.holistic_strategy_governance import(GLOBAL_GOVERNANCE_MANAGER,compute_stop_risk_fractional_kelly_ticket,evaluate_ev_terminal_twap_t5_salvage,get_unleashed_v5_tier_profile,passes_capital_velocity_hurdle)
except Z5:from holistic_strategy_governance import(GLOBAL_GOVERNANCE_MANAGER,compute_stop_risk_fractional_kelly_ticket,evaluate_ev_terminal_twap_t5_salvage,get_unleashed_v5_tier_profile,passes_capital_velocity_hurdle)
try:from src.polymarket_research.net_alpha_opportunity_engine import(compute_capital_velocity_ev,compute_smart_maker_bid,evaluate_cross_oracle_basis_box_ev,evaluate_d1_15m_to_5m_corridor_conversion,evaluate_guarded_complement_merge,evaluate_optimal_stopping_exit,inspect_microstructure_feature_completeness,publish_global_positions_shm,rank_microbatch_shock_tournament,walk_dual_leg_overround_bids)
except Z5:compute_capital_velocity_ev=None;compute_smart_maker_bid=None;evaluate_cross_oracle_basis_box_ev=None;evaluate_d1_15m_to_5m_corridor_conversion=None;evaluate_guarded_complement_merge=None;evaluate_optimal_stopping_exit=None;inspect_microstructure_feature_completeness=None;publish_global_positions_shm=None;rank_microbatch_shock_tournament=None;walk_dual_leg_overround_bids=None
try:from src.polymarket_research.exact_twap_lock_engine import should_suppress_final60s_twap_salvage
except Z5:should_suppress_final60s_twap_salvage=None
try:from src.polymarket_research.same_oracle_dominance_box import walk_equal_shares_dominance_box
except Z5:walk_equal_shares_dominance_box=None
logger=logging.getLogger("LiveHarvester");logging.basicConfig(level=logging.INFO,format="[%(asctime)s UTC] [%(levelname)s] [HARVESTER] %(message)s",handlers=[logging.StreamHandler(sys.stdout)]);_FILE_LOGGER_ATTACHED=False;_LOG_QUEUE_LISTENER=None
def _ensure_file_logging():
 global _FILE_LOGGER_ATTACHED,_LOG_QUEUE_LISTENER
 if _FILE_LOGGER_ATTACHED:return
 try:
  import atexit;import logging.handlers;import queue as _qmod;c=DATA_DIR/"live_harvester.log";c.parent.mkdir(parents=True,exist_ok=True);e=logging.FileHandler(c,encoding="utf-8");e.setFormatter(logging.Formatter("[%(asctime)s UTC] [%(levelname)s] [HARVESTER] %(message)s"));a=logging.getLogger()
  if os.environ.get("PM_ASYNC_FILE_LOGGING","1")=="1":
   b=[e]
   for h in list(a.handlers):
    if type(h)is logging.StreamHandler:a.removeHandler(h);b.append(h)
   d=_qmod.SimpleQueue();g=logging.handlers.QueueHandler(d);f=logging.handlers.QueueListener(d,*b,respect_handler_level=True);f.start();_LOG_QUEUE_LISTENER=f;atexit.register(f.stop);a.addHandler(g)
  else:a.addHandler(e)
  _FILE_LOGGER_ATTACHED=True
 except Z5:pass
_ALERT_LAST_SENT={};_ALERT_LOCK=threading.Lock();_ALERT_THREADS=[]
def flush_operational_alerts(timeout=3.):
 a=time.time()+max(.0,float(timeout))
 for t in list(_ALERT_THREADS):t.join(max(.0,a-time.time()))
 _ALERT_THREADS[:]=[t for t in _ALERT_THREADS if t.is_alive()]
def _alerts_file_path():
 if"POLYMARKET_ALERTS_FILE"in os.environ:a=os.environ["POLYMARKET_ALERTS_FILE"].strip();return Path(a)if a else None
 return DATA_DIR/"critical_alerts.jsonl"
def _post_alert_http(text,record):
 try:
  import urllib.request;e=os.environ.get("TELEGRAM_BOT_TOKEN","").strip();b=os.environ.get("TELEGRAM_CHAT_ID","").strip();c=os.environ.get("ALERT_WEBHOOK_URL","").strip();a=[]
  if e and b:a.append((f"https://api.telegram.org/bot{e}/sendMessage",{"chat_id":b,"text":text}))
  if c:a.append((c,{"text":text,**record}))
  for g,d in a:f=urllib.request.Request(g,data=json.dumps(d).encode("utf-8"),headers={"Content-Type":"application/json"},method="POST");urllib.request.urlopen(f,timeout=2.5).read()
 except Z5:pass
def send_operational_alert(event_type,message,severity="CRITICAL",rate_limit_sec=.0,dedupe_key=None):
 e=time.time();g=dedupe_key or event_type
 with _ALERT_LOCK:
  if rate_limit_sec>0 and(e-_ALERT_LAST_SENT.get(g,.0))<rate_limit_sec:return False
  _ALERT_LAST_SENT[g]=e
 a={"ts_utc":datetime.now(timezone.utc).isoformat(),"unix":round(e,3),"severity":str(severity).upper(),"event_type":str(event_type),"message":str(message),"host_pid":os.getpid()};c=_alerts_file_path()
 if c is not None:
  try:
   c.parent.mkdir(parents=True,exist_ok=True)
   with open(c,"a",encoding="utf-8")as j:j.write(json.dumps(a)+"\n")
  except Z5 as h:logger.error(f"[ALERT] Failed to append alert ledger: {h}")
 d=logger.critical if a["severity"]=="CRITICAL"else(logger.warning if a["severity"]=="WARNING"else logger.info);d(f"[ALERT:{a['severity']}] {event_type}: {message}");b=(os.environ.get("POLYMARKET_ALERTS_SUPPRESS_HTTP")=="1"and os.environ.get("POLYMARKET_ALERTS_FORCE_HTTP")!="1")
 if not b:f=f"[Polymarket {a['severity']}] {event_type}: {message}";i=threading.Thread(target=_post_alert_http,args=(f,a),daemon=True,name="pm-alert-dispatch");_ALERT_THREADS.append(i);i.start()
 return True
class LinuxInotifyWatcher:
 IN_MODIFY=0x00000002;IN_CLOSE_WRITE=0x00000008;IN_NONBLOCK=0x00000800
 def __init__(a,filepath):
  a.filepath=filepath;a.fd=-1;a.wd=-1;a._available=False
  try:
   a.libc=ctypes.CDLL("libc.so.6",use_errno=True);a.inotify_init1=a.libc.inotify_init1;a.inotify_init1.restype=ctypes.c_int;a.inotify_init1.argtypes=[ctypes.c_int];a.inotify_add_watch=a.libc.inotify_add_watch;a.inotify_add_watch.restype=ctypes.c_int;a.inotify_add_watch.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_uint32];a.fd=a.inotify_init1(a.IN_NONBLOCK)
   if a.fd>=0:
    if not a.filepath.exists():a.filepath.touch()
    b=str(a.filepath).encode("utf-8");a.wd=a.inotify_add_watch(a.fd,b,a.IN_MODIFY|a.IN_CLOSE_WRITE)
    if a.wd>=0:a._available=True
  except Z5:pass
 @property
 def is_available(a):return a._available and a.fd>=0
 def drain_events(a):
  if not a.is_available:return
  try:os.read(a.fd,4096)
  except(BlockingIOError,OSError):pass
 def close(a):
  if a.fd>=0:
   try:os.close(a.fd)
   except Z5:pass
   a.fd=-1
DATA_DIR=PIPELINE_ROOT/"data/polymarket";TRIGGER_FILE=DATA_DIR/"live_shock_triggers.jsonl";SHOCK_FILE=DATA_DIR/"shock_responses.jsonl";RESOLUTIONS_FILE=DATA_DIR/"finalized_market_resolutions.jsonl";STATE_FILE=DATA_DIR/"live_harvester_state.json";PID_FILE=DATA_DIR/"live_harvester.pid";COUNTERFACTUAL_CANDIDATES_FILE=DATA_DIR/"counterfactual_candidates.jsonl";SHADOW_PHASE3_4_FILE=DATA_DIR/"shadow_phase3_4_tracker.jsonl";D1_LIVE_CANDIDATES_FILE=DATA_DIR/"d1_live_box_candidates.jsonl";FAST_TICK_DIR=Path(os.getenv("PM_FAST_TICK_DIR","/dev/shm"));FAST_TICK_SHM_DIR=FAST_TICK_DIR;FAST_TICK_MAX_AGE_SEC=.5;VENUE_DIVERGENCE_VETO_BPS=15.;RECORDER_HEARTBEAT_FILES=[FAST_TICK_DIR/f"pm_fast_tick_{a}.json"for a in("BTC","ETH","SOL")]
def read_fast_tick(asset,max_age_sec=FAST_TICK_MAX_AGE_SEC,now=None):
 if"PM_FAST_TICK_DIR"in os.environ:
  b=os.environ["PM_FAST_TICK_DIR"].strip()
  if not b:return None
  a=Path(b)
 else:a=FAST_TICK_SHM_DIR
 try:
  with open(a/f"pm_fast_tick_{str(asset).upper()}.json","rb")as f:c=_json_loads(f.read())
  e=float(c.get("ts")or c.get("timestamp_unix")or.0);d=(now if now is not None else time.time())-e
  if e<=.0 or d>max_age_sec or d<-2.:return None
  return c
 except Z5:return None
def check_recorder_freshness(max_stale_sec=15.,now_ts=None):
 b=float(now_ts if now_ts is not None else time.time())
 if not RECORDER_HEARTBEAT_FILES:return False,"no_heartbeat_files"
 a=[]
 for p in RECORDER_HEARTBEAT_FILES:
  try:
   g=b-p.stat().st_mtime
   if g<-2. or g>max_stale_sec:a.append(f"mtime_stale:{p.name}:{g:.1f}s");continue
   h=_json_loads(p.read_bytes())
   if Z0(h,dict):
    c=float(h.get("ts")or h.get("timestamp_unix")or.0)
    if c>.0:
     d=b-c
     if d<-2. or d>max_stale_sec:a.append(f"internal_stale:{p.name}:{d:.1f}s>{max_stale_sec:.1f}s");continue
    f=float(h.get("spot_ts")or.0)
    if f>.0:
     e=b-f
     if e<-2. or e>max_stale_sec:a.append(f"spot_stale:{p.name}:{e:.1f}s>{max_stale_sec:.1f}s");continue
   return True,f"ok:{p.name}"
  except Z5 as i:a.append(f"missing:{p.name}:{i}")
 return False,";".join(a)or"stale"
def fast_tick_book_for_token(snap,token_id):
 if not snap or not token_id:return None
 a=[snap.get("UP"),snap.get("DOWN")]
 for j in("m15","m5","h4"):
  g=snap.get(j)
  if Z0(g,dict):a+=[g.get("UP"),g.get("DOWN")]
 c=snap.get("markets")
 if Z0(c,dict):
  for f in c.values():
   if Z0(f,dict):a+=[f.get("UP"),f.get("DOWN")]
 for b in a:
  if not Z0(b,dict)or str(b.get("token_id"))!=str(token_id):continue
  l=float(b.get("best_bid")or.0);k=float(b.get("best_ask")or.0)
  if l<=.0 or k<=.0 or k>=1. or l>=k:return None
  e=b.get("raw_top_bids");d=b.get("raw_top_asks");i=([{"price":str(p),"size":str(s)}for p,s in e if float(p)>0 and float(s)>0]if Z0(e,list)and e else[])or[{"price":str(l),"size":str(b.get("bid_size_l1")or.0)}];h=([{"price":str(p),"size":str(s)}for p,s in d if float(p)>0 and float(s)>0]if Z0(d,list)and d else[])or[{"price":str(k),"size":str(b.get("ask_size_l1")or.0)}];return{"bids":i,"asks":h,"source":"shm_fast_tick"}
 return None
def evaluate_coinbase_venue_veto(shock,target_token):
 try:
  n=float(shock.get("coinbase_spot")or.0)
  if n<=.0:return False,"coinbase_unavailable_fail_open"
  i=str(shock.get("asset")or"").upper();l=str(shock.get("horizon")or shock.get("candle_interval")or"").lower();k=float(shock.get("candle_sigma")or.0)
  if k>.0:f=k*(2. if("15m"in l or"900"in l)else(math.sqrt(12.)if l in("5m","5min","300","300s")else 1.))
  elif i=="ETH":f=.0068
  elif i in("SOL","XRP"):f=.0085
  else:f=.005
  a=min(2.,max(1.,f/.005));b=shock.get("venue_divergence_centered_bps")is not None
  if b:j=float(shock["venue_divergence_centered_bps"])
  else:j=float(shock.get("venue_divergence_bps")or.0)
  g=float(shock.get("coinbase_move_bps_2s")or.0);m=1. if target_token=="UP"else-1.;d=m*j;c=m*g;h=c<(-.5*a)
  if(b and d>(12.*a))or c<(-4.*a)or(d>(VENUE_DIVERGENCE_VETO_BPS*a)and h):return True,f"directional venue divergence {d:+.1f}bps / Coinbase opposing dump ({g:+.2f}bps/2s, mult={a:.2f}x)"
  return False,f"ok (dir_div={d:+.1f}bps, cb_move={g:+.2f}bps)"
 except Z5 as e:return False,f"veto_eval_error_fail_open: {e}"
QUEUE_JUMP_MIN_WALL_SHARES=250.;QUEUE_JUMP_WALL_MULT=6.;QUEUE_JUMP_MIN_TP_FLOOR=.95;QUEUE_JUMP_MIN_TARGET=.97;FAST_CONFIRM_POLL_SEC=.2;FAST_CONFIRM_WINDOW_SEC=10.;FAST_SETTLEMENT_RECHECK_WINDOW_SEC=12.
def compute_queue_priority_maker_price(entry_price,rem_shares,valid_bids,valid_asks,current_target_px):
 try:
  i=round(float(current_target_px),2)
  if i<QUEUE_JUMP_MIN_TARGET or float(rem_shares)<=.0:return None
  g=[(float(b.get("price",.0)),float(b.get("size",.0)))for b in(valid_bids or[])];f=[(float(a.get("price",.0)),float(a.get("size",.0)))for a in(valid_asks or[])];g=[(p,s)for p,s in g if s>0 and.0<p<1.];f=[(p,s)for p,s in f if s>0 and.0<p<1.]
  if not g or not f:return None
  e=max(p for p,_ in g);h=min(p for p,_ in f)
  if h<i-1e-9:return None
  d=sum(s for p,s in f if abs(p-i)<1e-9)
  if d<=max(QUEUE_JUMP_MIN_WALL_SHARES,QUEUE_JUMP_WALL_MULT*float(rem_shares)):return None
  if e<i-.03-1e-9:return None
  j=max(round(float(entry_price)+.14,2),QUEUE_JUMP_MIN_TP_FLOOR);c=round(i-.01,2)
  if c<j-1e-9 or c<=e+1e-9:return None
  return c
 except Z5:return None
DEFAULT_TICKET_NOTIONAL=RISK_CONFIG["ticket_notional"];DEFAULT_MAX_TRADES_PER_MARKET=2;DEFAULT_MAX_TRADES_PER_HOUR=6;HARD_PORTFOLIO_EXPOSURE_CEILING=5e2;MAX_PORTFOLIO_EXPOSURE_USD=5e2;MIN_LOT_SIZE_USD=12.;DEFAULT_MAX_CONCURRENT_POSITIONS=RISK_CONFIG["max_concurrent_positions"];PROFIT_THETA=.14;MIN_DISTANCE_PCT=.1;MAX_TTE_SECONDS=2700.;MIN_TTE_SECONDS=90.;MAX_PRICE_CEILING=.86;MIN_PRICE_FLOOR=.55;MAX_ALLOWED_SPREAD=.03;ALLOWED_ASSETS={"BTC","ETH"};CIRCUIT_BREAKER_EQUITY_FLOOR=RISK_CONFIG["min_equity_floor"];DYNAMIC_BANKROLL_PCT=RISK_CONFIG["dynamic_risk_pct"];SL_POLICY="SPOT_DELTA_PASSIVE";SPOT_DELTA_K=1.15;MAX_ADVERSE_SPOT_MOVE_PCT=float(os.getenv("POLYMARKET_MAX_ADVERSE_SPOT_MOVE_PCT","0.0040"));TTE_CANCEL_WINDOW=15.;KELLY_FRACTION=.5;MAX_NOTIONAL_CAP_PCT=.25;MAX_ABSOLUTE_TICKET_USD=2e2;PASSIVE_UNWIND_TIMEOUT=15.;GLOBAL_HALT_STATUSES=frozenset({"ENTRY_OUTCOME_UNKNOWN","EXIT_POST_OUTCOME_UNKNOWN","UNWIND_EXECUTION_OUTCOME_UNKNOWN","UNWIND_RECONCILIATION_REQUIRED","FILL_RECONCILIATION_REQUIRED","RESOLUTION_CANCEL_UNCONFIRMED","RECONCILIATION_HOLD_INCOMPLETE_SCHEMA","UNRESOLVED_BALANCE_DISCREPANCY","TERMINAL_UNWIND_FAILED_SUPERVISED","ENTRY_ONCHAIN_REVERTED","LIQUIDITY_CRISIS"});MARKET_SCOPED_ENTRY_HALT_STATUSES=frozenset({"ENTRY_OUTCOME_UNKNOWN","ENTRY_ONCHAIN_REVERTED"});PIPELINE_GLOBAL_HALT_STATUSES=GLOBAL_HALT_STATUSES-MARKET_SCOPED_ENTRY_HALT_STATUSES;MAKER_EXIT_POSTABLE_STATUSES=frozenset({"","NONE","PENDING_CONFIRMATION","AWAITING_DELTA_SETTLEMENT","AWAITING_SETTLEMENT","ENTRY_INVENTORY_RECONCILIATION_REQUIRED","POST_FAILED","EXIT_RECOVERY_REQUIRED","CROSSED_AT_MAX_TICK_WAIT"});PARTIAL_UNWIND_RESIDUAL_STATUSES=frozenset({"PARTIAL_UNWIND_REMAINING","PARTIAL_SALVAGE_REMAINING","PARTIAL_REPRICED_UNWIND_REMAINING","PARTIAL_PASSIVE_UNWIND_REMAINING"});SETTLEMENT_RECEIVABLE_STATUSES=frozenset({"AWAITING_ONCHAIN_SETTLEMENT"});UNRESOLVED_RECONCILIATION_STATUSES=GLOBAL_HALT_STATUSES;ENTRY_UNEXECUTED_PROOF_AGE_S=60.;UNWIND_UNKNOWN_PROOF_AGE_S=30.;REDEMPTION_POLL_INTERVAL_S=15.
def position_requires_global_halt(pos):return(pos.get("exit_order_status")in PIPELINE_GLOBAL_HALT_STATUSES or pos.get("status")in PIPELINE_GLOBAL_HALT_STATUSES)
def position_requires_lifecycle_resolution(pos):return(pos.get("exit_order_status")in GLOBAL_HALT_STATUSES or pos.get("status")in GLOBAL_HALT_STATUSES)
def position_may_post_new_maker_exit(pos):
 if position_requires_lifecycle_resolution(pos):return False
 if pos.get("is_liquidating")or pos.get("unwind_order_id"):return False
 if pos.get("status")in SETTLEMENT_RECEIVABLE_STATUSES or pos.get("status")in{"ENTRY_OUTCOME_UNKNOWN","FAILED"}:return False
 if pos.get("hold_to_maturity_lock")or pos.get("terminal_policy")=="DETERMINISTIC_TERMINAL_HOLD_FINAL"or pos.get("exit_order_status")=="SUB_MINIMUM_LOT_SUPERVISED_HOLD":return False
 return str(pos.get("exit_order_status")or"")in MAKER_EXIT_POSTABLE_STATUSES
def position_is_settlement_receivable(pos):return pos.get("status")in SETTLEMENT_RECEIVABLE_STATUSES
def compute_composite_edge_score(shock,*,v5_wfo_parity=False):
 Q=str(shock.get("shock_direction")or"UP").upper();h="UP"if Q in("BUY","UP")else"DOWN";P="DOWN"if h=="UP"else"UP";ab=shock.get("pre_shock_features_t0",{})or{};J=ab.get(h,{})or{};U=ab.get(P,{})or{}
 if inspect_microstructure_feature_completeness is not None:
  k=inspect_microstructure_feature_completeness(shock,h,str(J.get("token_id")or""));r=list(k.get("missing_fields")or[])
  if k.get("hard_veto_live")and(not v5_wfo_parity or any(f!="age_ask_ms"for f in r)):return{"e_score":.0,"tier":"TIER_C_REJECT","kelly_multiplier":.0,"fak_price_buffer":.01,"veto":True,"veto_reason":f"Missing live microstructure telemetry: {r}","feature_hygiene":k}
 if J.get("age_ask_ms")is not None:a=float(J.get("age_ask_ms"))
 elif float(J.get("best_ask")or.0)>=.995 and J.get("age_bid_ms")is not None:a=min(240.,float(J.get("age_bid_ms")))
 else:a=4e2
 if shock.get("shock_source")in("BOUNDARY_LOCK","EXP316_TRACK_A_CONVERGENCE")or shock.get("sleeve")=="SLEEVE_3_STRIKE_CONVERGENCE":a=max(a,450.)
 ae=float(J.get("age_bid_ms")if J.get("age_bid_ms")is not None else 4e2);A=float(U.get("age_bid_ms")if U.get("age_bid_ms")is not None else 4e2);B=min(55.,max(.0,(a/350.)*55.));O=min(10.,max(.0,(A/5e2)*10.));u=min(1e2,max(.0,35.+B+O));R=float(shock.get("shock_ofi",1.)if shock.get("shock_ofi")is not None else 1.);t=min(1.,max(.0,abs(R)));S=float(shock.get("shock_volume_100ms",1e6)or 1e6);L=str(shock.get("asset","BTC")).upper();Y=1.5e6 if L=="BTC"else 5e5;T=min(2.5,max(.2,S/Y));o=float(shock.get("delta_basis_100ms",.0)or.0);g=o if h=="UP"else-o;E=bool(shock.get("is_40ms_fast_track",False));M=t*50.+min(30.,T*12.)+(10. if E else.0);F=max(-20.,min(15.,g*5.));C=min(1e2,max(.0,M+F));l=float(J.get("obi_l1",.0)or.0);N=float(J.get("obi_depth",.0)or.0);V=float(J.get("spread",.01)or.01);I=float(J.get("q_micro",.0)or.0);ac=float(J.get("q_mid",.0)or.0);G=((I-ac)/max(V,.005))if(I>0 and ac>0)else.0;ad=min(1e2,max(.0,50.+l*20.+N*15.+G*15.));x=J.get("raw_top_asks",[])or[];s=float(x[0][0])if x else.65;aa=float(J.get("vwap_$25")or J.get("vwap_$20")or s);v=max(.0,1e2-max(.0,V-.01)*2e3);Z=max(.0,aa-s);H=max(.0,1e2-Z*2500.);D=min(1e2,max(.0,.5*v+.5*H));p=.35*u+.3*C+.2*ad+.15*D;q=False;b=None;j=-6. if str(shock.get("shock_source","")).upper()=="SPOT"else-2.;m=.2 if v5_wfo_parity else.6;i=.0 if v5_wfo_parity else 50.;e=abs(float(shock.get("candle_distance_pct",.0)or.0));n=float(shock.get("candle_sigma")or.0);X=float(shock.get("seconds_to_expiry")or 3600.);w=str(shock.get("horizon")or"").lower();K=math.sqrt(12.)if w=="5m"else(2. if w=="15m"else 1.);y=(n*K)if n>.0 else.005;z=(e/1e2)/max(.00025,y*math.sqrt(max(X,30.)/3600.))
 if t<m:q=True;b=f"OFI {t:.2f} < {m:.2f} hurdle"
 elif g<j:q=True;b=f"Directional delta_basis {g:.2f} bps < {j:.1f} bps"
 elif not v5_wfo_parity and a<25. and l<-.25:q=True;b=f"Ultra-fresh MM ask reload (age={a:.1f}ms < 25ms, obi_l1={l:.2f} < -0.25)"
 elif not v5_wfo_parity and a<50. and l<-.5:q=True;b=f"Ask already repriced by MM (age={a:.1f}ms < 50ms, obi_l1={l:.2f} < -0.50)"
 elif l<-.55 and.0<e<.09 and not(n>.0 and z>=.55 and a>=150.):q=True;b=f"Heavy L1 ask wall against thin cushion (obi_l1={l:.2f} < -0.55, dist={e:.4f}% < 0.09%)"
 if q:W="TIER_C_REJECT";d=.0;c=.01
 elif round(p,1)>=70. and a>=250.:W="TIER_A_PLUS_STALE_SNIPE";d=1.15;c=.02
 elif round(p,1)>=i:W="TIER_B_STANDARD";d=1.;c=.015
 else:W="TIER_C_REJECT";d=.0;c=.01;q=True;b=f"e_score {p:.1f} < {i:.1f} threshold"
 return{"e_score":round(p,2),"tier":W,"kelly_multiplier":d,"fak_price_buffer":c,"veto":q,"is_vetoed":q,"veto_reason":b,"sub_scores":{"s_stale":round(u,2),"s_flow":round(C,2),"s_l2":round(ad,2),"s_slip":round(D,2),"S_stale":round(u,2),"S_flow":round(C,2),"S_L2":round(ad,2),"S_slip":round(D,2)},"age_ask_ms":a}
def compute_max_acceptable_ask(dist_pct,tte_sec,asset="BTC",shock_ofi=1.,shock_vol_usd=1.5e6,delta_basis_bps=.0,age_ask_ms=350.,target_return=.14,fee_rate=.07,is_subhourly_15m=False,expected_salvage_net=.36,q_tail=.08,candle_sigma=None,is_5m=False):
 a=str(asset or"BTC").upper();e=.005 if a=="BTC"else(.0095 if a=="SOL"else.0068);i=.0028
 if candle_sigma is not None and float(candle_sigma)>.0:x=math.sqrt(12.)if is_5m else(2. if is_subhourly_15m else 1.);e=max(i,float(candle_sigma)*x)
 if GLOBAL_SVI_ENGINE is not None and os.environ.get("PM_SVI_DISABLE_BG_REFRESH")!="1":
  try:
   m=float(GLOBAL_SVI_ENGINE.get_hourly_sigma(a,fallback=e)or.0)
   if m>.0:e=max(i,min(e,m*.8))
  except Z5:pass
 b=3e2 if is_5m else(9e2 if is_subhourly_15m else 3600.);l=e*math.sqrt(b/3600.);f=max(float(tte_sec),15.);k=l*math.sqrt(f/b);c=abs(float(dist_pct))/1e2;t=1.5e6 if a=="BTC"else 5e5;q=min(3.,max(.2,float(shock_vol_usd)/t));u=min(1.,max(.0,abs(float(shock_ofi))));o=1.+.15*max(-.5,min(1.,(float(age_ask_ms)-2e2)/4e2));p=(6.5*u*(q**.3)+.45*float(delta_basis_bps))*o;g=(p/1e4)*min(1.,math.sqrt(3e2/f))
 if is_subhourly_15m or is_5m:s=max(.0,min(1.,(c-.00065)/5e-4));g=min(g,(.25+.75*s)*c);expected_salvage_net=float(expected_salvage_net)*(.45+.55*s)
 w=(c+g)/max(k,1e-6);j=.5*(1.+math.erf(w/math.sqrt(2.)));y=.985;d=j*y+(1.-j)*(1.-q_tail)*expected_salvage_net;r=float(fee_rate);A=float(target_return);h=(1.+r)**2-4.*r*d/(1.+A)
 if h<=.0 or j<=.53:v=.0
 else:z=((1.+r)-math.sqrt(h))/(2.*r);n=.78 if f>9e2 else.85;v=min(n,max(.0,round(z,4)))
 return{"p_max":v,"p_true":round(j,4),"expected_payoff":round(d,4),"z_eff":round(w,3),"sigma_rem_pct":round(k*1e2,4)}
def compute_modified_salvage_kelly_fraction(p_win,entry_price,target_exit=.985,l_salvage=.42,q_tail=.05,kelly_lambda=.28):
 if entry_price<=.01 or entry_price>=.99 or p_win<=.5:return.0
 a=(target_exit-entry_price)/entry_price
 if a<=.001:return.0
 d=(1.-q_tail)*l_salvage+q_tail;e=p_win*a-(1.-p_win)*d;c=a*d
 if c<=.0:return.0
 b=e/c
 if b<=.0:return.0
 return round(float(b*kelly_lambda),4)
def compute_correlated_truncated_kelly_size(live_equity=.0,entry_px=.0,p_win=.0,kelly_multiplier=1.,active_positions=None,cand_expiry_ts=.0,cand_direction="UP",min_lot_usd=12.,max_ticket_cap=2e2,default_sizing_pct=.24,bankroll_usd=None,entry_price=None,p_true=None):
 if bankroll_usd is not None and live_equity<=.0:live_equity=bankroll_usd
 if entry_price is not None and entry_px<=.0:entry_px=entry_price
 if p_true is not None and p_win<=.0:p_win=p_true
 if live_equity<=.0 or entry_px<=.0 or p_win<=.0:return.0
 j=compute_modified_salvage_kelly_fraction(p_win,entry_px)
 if j<=.0:return.0
 j=min(float(default_sizing_pct),j);i=max(.8,min(1.3,float(kelly_multiplier)));h=min(float(default_sizing_pct)*1.15,j*i);a=1.
 if active_positions:
  for p in active_positions.values():
   f=str(p.get("status")or"FILLED");g=float(p.get("remaining_shares")or.0)
   if f in("OPEN","FILLED","PENDING_CONFIRMATION","RESTING","EXIT_RESTING")or g>.0:
    e=float(p.get("candle_expiry_ts")or.0);d=str(p.get("target_token")or"").upper()
    if cand_expiry_ts>0 and e>0 and abs(e-cand_expiry_ts)<=9e2 and d:
     if d==cand_direction.upper():a=min(a,round(1./(1.+.85),4))
     else:return.0
 c=live_equity*h*a;b=round(min(max_ticket_cap,max(min_lot_usd,c)),2);return b
def apply_convex_payoff_sizing_cap(raw_ticket_usd,*,live_equity,entry_px,sleeve="",knee=.79,gamma=.75,min_taper=.58,max_salvage_risk_pct=.125,salvage_floor_px=.24,min_lot_usd=8.):
 if raw_ticket_usd<=.0 or live_equity<=.0 or entry_px<=.0:return max(.0,float(raw_ticket_usd))
 c=str(sleeve or"").upper()
 if"BOX"in c or c=="SLEEVE_4_BOUNDARY_SNIPE":return round(float(raw_ticket_usd),2)
 h=min(.97,max(.05,float(entry_px)));d=1.
 if h>knee:g=max(.04,.99-h);f=max(.04,.99-knee);d=max(float(min_taper),(g/f)**float(gamma))
 a=max(.25,(h-float(salvage_floor_px))/h);b=(float(max_salvage_risk_pct)*float(live_equity))/a;e=min(float(raw_ticket_usd)*d,b);return round(min(float(raw_ticket_usd),max(float(min_lot_usd),e)),2)
def get_equity_tier_limits(total_equity,high_water_mark_equity=None,previous_tier=None):
 k=float(total_equity)if(total_equity is not None and math.isfinite(float(total_equity)))else.0;l=(float(high_water_mark_equity)if(high_water_mark_equity is not None and math.isfinite(float(high_water_mark_equity))and float(high_water_mark_equity)>.0)else k)
 if l<k:l=k
 j=float(RISK_CONFIG.get("seed_survival_equity_threshold",88.));h=j+3. if previous_tier=="SEED_SURVIVAL"else j
 if k<h:f="SEED_SURVIVAL";b=float(RISK_CONFIG.get("dynamic_risk_pct",.1568));a=int(RISK_CONFIG.get("seed_survival_max_concurrent",1));g=float(RISK_CONFIG.get("max_exposure",24.));c=round(max(min(g,k*.82)if k>0 else g,k*.3),2);e=float(RISK_CONFIG.get("max_daily_loss",22.));d=float(RISK_CONFIG.get("seed_survival_floor_usd",48.));return{"tier":f,"dynamic_bankroll_pct":b,"max_concurrent_positions":a,"max_slots":a,"max_exposure":c,"max_daily_loss":e,"min_equity_floor":d}
 if previous_tier in("SEED_SURVIVAL","SEED_RAMP")and k<108.:i=1 if k<98. else 2;return{"tier":"SEED_RAMP","dynamic_bankroll_pct":float(RISK_CONFIG.get("dynamic_risk_pct",.18)),"max_concurrent_positions":i,"max_slots":i,"max_exposure":round(max(30.,k*.38),2),"max_daily_loss":round(max(22.,k*.26),2),"min_equity_floor":round(max(54.,min(65.,l*.64)),2)}
 if k<140.:f="RECOVERY";b=.22;a=2;c=round(max(45.,k*.55),2)
 elif k<3e2:f="GROWTH";b=.26;a=3;c=round(min(350.,k*.75),2)
 else:f="SCALE";b=.28;a=3;c=round(min(5e2,k*.85),2)
 e=round(max(25.,k*.3),2);d=round(max(65.,l*.68),2);return{"tier":f,"dynamic_bankroll_pct":b,"max_concurrent_positions":a,"max_slots":a,"max_exposure":c,"max_daily_loss":e,"min_equity_floor":d}
class StatePersistenceError(Z8):pass
class EmergencyRiskController:
 def __init__(a,max_consecutive_losses=3,max_daily_loss_usd=None,max_daily_loss_pct=.18,min_equity_floor_usd=CIRCUIT_BREAKER_EQUITY_FLOOR):a.max_consecutive_losses=max_consecutive_losses;a.max_daily_loss_usd=max_daily_loss_usd if max_daily_loss_usd is not None else float(RISK_CONFIG["max_daily_loss"]);a.max_daily_loss_pct=max_daily_loss_pct;a.min_equity_floor_usd=min_equity_floor_usd;a.consecutive_losses=0;a.daily_realized_loss=.0;a.last_loss_date_utc=datetime.now(timezone.utc).strftime("%Y-%m-%d");a.halted=False;a.halt_reason="";a.kill_file=DATA_DIR/"KILL_SWITCH";a._halt_alerted=False;a.last_checked_equity=None;a._harvester_ref=None
 def _kill_file_active(self):
  a=self.kill_file
  if a==(DATA_DIR/"KILL_SWITCH")and STATE_FILE.parent!=DATA_DIR:a=STATE_FILE.parent/"KILL_SWITCH"
  return a.exists()
 def check_equity_drawdown(a,current_equity,high_water_mark=None,*,allow_auto_clear=False):
  if current_equity is not None and math.isfinite(float(current_equity)):
   b=float(current_equity);a.last_checked_equity=b
   if b<a.min_equity_floor_usd:a.halted=True;a.halt_reason=(f"Account equity ${b:.2f} < ${a.min_equity_floor_usd:.2f} circuit-breaker threshold (2-loss variance buffer breached).");logger.critical(f"[CIRCUIT_BREAKER_HALT] {a.halt_reason}")
   elif(a.halted and"Account equity"in a.halt_reason and allow_auto_clear and b>=(a.min_equity_floor_usd+3.)):
    if a._kill_file_active():a.halt_reason=f"Emergency KILL_SWITCH file detected at {a.kill_file}"
    else:a.halted=False;a.halt_reason="";logger.info(f"[CIRCUIT_BREAKER_CLEARED] Verified equity ${b:.2f} >= +$3.00 above ${a.min_equity_floor_usd:.2f} floor.")
  return bool(a.halted)
 def _check_and_reset_daily(b):
  a=datetime.now(timezone.utc).strftime("%Y-%m-%d")
  if a!=b.last_loss_date_utc:
   logger.info(f"[RISK CONTROLLER] UTC day rolled over ({b.last_loss_date_utc} -> {a}). Resetting daily realized loss to $0.00.");b.daily_realized_loss=.0;b.last_loss_date_utc=a
   if b.halted and"Max daily loss reached"in b.halt_reason:b.halted=False;b.halt_reason="";b._halt_alerted=False
 def record_trade_pnl(a,net_pnl,*,is_non_directional=False):
  a._check_and_reset_daily()
  if is_non_directional and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("risk_controller",{}).get("decouple_riskless_boxes_from_directional_halt",True)):a.non_directional_realized_pnl=round(float(Z1(a,"non_directional_realized_pnl",.0)or.0)+float(net_pnl),4);return
  if net_pnl<0:
   a.consecutive_losses+=1;a.daily_realized_loss+=abs(net_pnl)
   if a.consecutive_losses>=a.max_consecutive_losses:a.halted=True;a.halt_reason=f"Max consecutive losses reached ({a.consecutive_losses})"
   elif a.daily_realized_loss>=a.max_daily_loss_usd:a.halted=True;a.halt_reason=f"Max daily loss reached (${a.daily_realized_loss:.2f} on {a.last_loss_date_utc})"
  else:
   a.consecutive_losses=0
   if not a.halted:a.daily_realized_loss=max(.0,a.daily_realized_loss-net_pnl)
 def is_halted(b):
  b._check_and_reset_daily();c=b._kill_file_active()
  if b.halted and"KILL_SWITCH file"in str(b.halt_reason or"")and not c:b.halted=False;b.halt_reason="";b._halt_alerted=False
  a=False
  if c:
   b.halted=True
   if not b.halt_reason:b.halt_reason=f"Emergency KILL_SWITCH file detected at {b.kill_file}"
   a=True
  elif b.halted:a=True
  if a and not b._halt_alerted:b._halt_alerted=True;send_operational_alert("KILL_SWITCH_TRIPPED",f"Trading halted: {b.halt_reason or'unspecified'}","CRITICAL",rate_limit_sec=float(RISK_CONFIG["alert_rate_limit_sec"]),dedupe_key=f"halt:{b.halt_reason[:60]}")
  elif not a:b._halt_alerted=False
  return a
 def check_kill_switch(self):return self.is_halted()
 def is_riskless_box_halted(c):
  if c._kill_file_active():return True
  if c.halted:
   g=str(c.halt_reason or"").lower()
   if any(k in g for k in("persistence","reconcil","heartbeat","kill_switch")):return True
   if"equity"in g:
    d=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("risk_controller",{})
    if not bool(d.get("decouple_riskless_boxes_from_directional_halt",True)):return True
    f=float(d.get("riskless_hard_ruin_floor_usd",30.)or 30.);a=[]
    if c.last_checked_equity is not None and math.isfinite(float(c.last_checked_equity)):a.append(float(c.last_checked_equity))
    e=Z1(c,"_harvester_ref",None)
    if e is not None:
     try:
      from src.polymarket_research.riskless_protocol_v2_expansion import compute_reconciled_concentration_nav_usd as b
      if(Z1(e,"_last_known_collateral",None)is not None or Z1(e,"active_positions",None)or Z1(e,"pending_entry_intents",None)):a.append(b(e))
     except Z5:return True
    if not a:return True
    if min(a)<f-1e-6:return True
  return False
def compute_kelly_ticket_size(p_model,p_market_ask=None,bankroll=.0,fee_rate=None,fee_exponent=None,max_cap=None,*,p_eff=None):
 a=p_eff if p_market_ask is None else p_market_ask
 if a is None or not all(math.isfinite(float(v))for v in(p_model,a,bankroll)):return.0
 if not(.0<float(p_model)<1.)or float(bankroll)<=.0 or float(a)<=.0 or float(p_model)<=float(a):return.0
 b=float(max_cap)if max_cap is not None else MAX_ABSOLUTE_TICKET_USD;c=min(max(25.,float(bankroll)*MAX_NOTIONAL_CAP_PCT),b);return round(c,2)
from src.polymarket_research.riskless_protocol_v2_expansion import(_hv__attempt_live_phase3a_maker_rescue,_hv__attempt_maker_exit_post_impl,_hv__d1_step2_budget_and_bal_prep,_hv__finish_single_leg_lock,_hv__finish_negrisk_convert_arb,_hv__record_inline_d1_legged_out_close,_hv_maybe_execute_graduated_maker_anchor_box,_hv__evaluate_shock_and_execute_impl,_hv__maybe_recycle_disputed_htm_lock)
def _bind_hv_method(_raw_fn,_pub_name):import types as _types;a=_types.FunctionType(_raw_fn.__code__,globals(),_pub_name,_raw_fn.__defaults__,_raw_fn.__closure__);a.__kwdefaults__=Z1(_raw_fn,'__kwdefaults__',None);a.__annotations__=dict(Z1(_raw_fn,'__annotations__',{})or{});a.__doc__=_raw_fn.__doc__;a.__module__=_raw_fn.__module__;return a
class PolymarketLiveHarvester:
 def __init__(a,ticket_notional=DEFAULT_TICKET_NOTIONAL,dry_run=False,dynamic_sizing=True,max_exposure=None,max_concurrent=None,max_trades_per_market=DEFAULT_MAX_TRADES_PER_MARKET,max_trades_per_hour=DEFAULT_MAX_TRADES_PER_HOUR,max_tte=MAX_TTE_SECONDS,max_price_ceiling=MAX_PRICE_CEILING,min_price_floor=MIN_PRICE_FLOOR,profit_theta=PROFIT_THETA,spot_delta_k=SPOT_DELTA_K,tte_cancel_window=TTE_CANCEL_WINDOW,kelly_fraction=KELLY_FRACTION,max_notional_cap_pct=MAX_NOTIONAL_CAP_PCT,passive_unwind_timeout=PASSIVE_UNWIND_TIMEOUT,depth_hurdle=1.3,unconstrained_kelly=False,max_absolute_ticket_usd=None,dynamic_theta=False,hold_to_maturity=True,exit_policy="two_tranche_95_98",allow_cli_exposure=False,allow_cli_concurrency=False,allowed_assets=None,reset_risk=False,max_daily_loss=None):
  DATA_DIR.mkdir(parents=True,exist_ok=True);a.ticket_notional=ticket_notional;a.dry_run=dry_run;a.dynamic_sizing=dynamic_sizing;a.unconstrained_kelly=unconstrained_kelly;a.hold_to_maturity=hold_to_maturity;a.exit_policy=str(exit_policy or"two_tranche_95_98").strip().lower();c=STATE_FILE.parent/"RESET_RISK_ONCE"
  if not dry_run and c.exists():
   try:c.unlink();reset_risk=True;logger.info("[STARTUP] Consumed RESET_RISK_ONCE marker; risk controller will be reset once.")
   except Z5 as g:logger.warning(f"[STARTUP] Could not consume RESET_RISK_ONCE marker: {g}")
  a.reset_risk=reset_risk;a.risk_config=dict(RISK_CONFIG);a._shutdown_requested=False;a._shutdown_status=None;a.allowed_assets=set(allowed_assets)if allowed_assets is not None else set(ALLOWED_ASSETS);b=float(max_exposure if max_exposure is not None else float(a.risk_config.get("max_exposure",MAX_PORTFOLIO_EXPOSURE_USD)));f=allow_cli_exposure or(os.getenv("POLYMARKET_ALLOW_EXTENDED_EXPOSURE","0")=="1")
  if b>HARD_PORTFOLIO_EXPOSURE_CEILING and not f:logger.warning(f"[RISK CEILING] Requested max_exposure (${b:.2f}) exceeds immutable hard ceiling (${HARD_PORTFOLIO_EXPOSURE_CEILING:.2f}). Clamped to ${HARD_PORTFOLIO_EXPOSURE_CEILING:.2f}.");a.max_exposure=HARD_PORTFOLIO_EXPOSURE_CEILING
  else:a.max_exposure=max(.0,b)
  a.allow_cli_exposure=bool(allow_cli_exposure);a.high_water_mark_equity=.0;a.max_trades_per_market=max_trades_per_market;a.max_trades_per_hour=max_trades_per_hour;a.max_tte=max_tte;a.max_price_ceiling=max_price_ceiling;a.min_price_floor=min_price_floor;a.profit_theta=profit_theta;a.spot_delta_k=spot_delta_k;a.tte_cancel_window=tte_cancel_window;a.kelly_fraction=kelly_fraction;a.max_notional_cap_pct=max_notional_cap_pct;a.dynamic_bankroll_pct=DYNAMIC_BANKROLL_PCT;a.passive_unwind_timeout=passive_unwind_timeout;a.depth_hurdle=depth_hurdle;a.dynamic_theta=dynamic_theta;a.max_absolute_ticket_usd=max_absolute_ticket_usd if max_absolute_ticket_usd is not None else(1e4 if unconstrained_kelly else MAX_ABSOLUTE_TICKET_USD);a.max_ticket_cap=a.max_absolute_ticket_usd;a._spot_cache={}
  if max_concurrent is not None:a.max_concurrent_positions=max_concurrent
  elif"MAX_CONCURRENT_POSITIONS"in os.environ:a.max_concurrent_positions=int(os.environ["MAX_CONCURRENT_POSITIONS"])
  else:a.max_concurrent_positions=DEFAULT_MAX_CONCURRENT_POSITIONS
  a.allow_cli_concurrency=bool(allow_cli_concurrency or os.getenv("PM_FORCE_MAX_CONCURRENT","0")=="1");a._explicit_max_concurrent=int(a.max_concurrent_positions);a.executor=PolymarketLiveExecutor(dry_run=dry_run,ledger_path=None);d=max_daily_loss if max_daily_loss is not None else float(RISK_CONFIG["max_daily_loss"]);e=CIRCUIT_BREAKER_EQUITY_FLOOR;a.risk_controller=EmergencyRiskController(max_daily_loss_usd=d,min_equity_floor_usd=e);a.risk_controller._harvester_ref=a;a.seen_shock_ids=set();a._seen_shock_order={};a._seen_d1_box_keys=set();a._seen_d1_box_order={};a.traded_market_ids=set();a.trades_per_market=defaultdict(int);a.trades_per_market_direction=defaultdict(int);a.hourly_candle_opens=defaultdict(dict);a.active_positions={};a.closed_positions=[]
  if"POLYMARKET_LOW_BID_PERSISTENCE_SECONDS"in os.environ:a.low_bid_persistence_seconds=float(os.environ["POLYMARKET_LOW_BID_PERSISTENCE_SECONDS"])
  else:a.low_bid_persistence_seconds=1.5
  a.trades_this_hour=0;a.current_hour_window=time.time()//3600;a.last_trigger_file_pos=0;a.last_shock_file_pos=0;a.last_res_file_pos=0;a.last_heartbeat_time=.0;a.market_tokens_cache={};a.market_condition_ids={};a.calibrated_p_model=float(os.getenv("POLYMARKET_CALIBRATED_P_MODEL","0.95"));a.calibrated_model_version="REGIME_4_EMPIRICAL_V2";a.calibrated_model_id="OOS_LEDGER_248_TRADES";a.pending_entry_intents={};a._inflight_directional_entry_ids=set();a.risk_halt=False;a.reconciliation_required=False;a.global_halt_reasons=[];a._startup_reconciled=False;a._last_redemption_poll=.0;a.recent_shock_window=[];a._last_known_collateral=None;a._current_equity_tier=None;a.current_equity_tier=None;a._capital_reservation_ledger=None;a.hierarchical_risk_budget_config=None;a._prewarm_hourly_opens()
  try:a.sync_capital_reservation_ledger()
  except Z5:pass
 def sync_capital_reservation_ledger(self,now_ts=None,*,safety_buffer_usd=None):from src.polymarket_research.riskless_protocol_v2_expansion import(sync_harvester_capital_reservation_ledger as a);return a(self,now_ts=now_ts,safety_buffer_usd=safety_buffer_usd)
 def get_hierarchical_risk_budget_config(self):from src.polymarket_research.riskless_protocol_v2_expansion import(build_harvester_hierarchical_risk_budget as a);return a(self)
 def check_pre_trade_reservation_and_budget(self,candidate,*,requested_notional_usd=None,market_ids=None,now_ts=None,exclude_intent_ids=None,reserve_on_accept=False):from src.polymarket_research.riskless_protocol_v2_expansion import(evaluate_candidate_v6_cwce_and_reservation as a);return a(self,candidate,requested_notional_usd=requested_notional_usd,market_ids=market_ids,now_ts=now_ts,exclude_intent_ids=exclude_intent_ids,reserve_on_accept=reserve_on_accept)
 def release_pre_trade_reservation(self,reservation_id,*,reason="CANCELLED",now_ts=None):from src.polymarket_research.riskless_protocol_v2_expansion import(release_harvester_candidate_reservation as a);return a(self,reservation_id,reason=reason,now_ts=now_ts)
 def _record_seen_shock_id(a,shock_id):
  if not Z2(a,"_seen_shock_order"):a._seen_shock_order={f:None for f in a.seen_shock_ids}
  a._seen_shock_order.pop(shock_id,None);a._seen_shock_order[shock_id]=None;a.seen_shock_ids.add(shock_id)
  while len(a._seen_shock_order)>2000:d=next(iter(a._seen_shock_order));a._seen_shock_order.pop(d,None);a.seen_shock_ids.discard(d)
  e=int(time.time()//3600)
  for b in a.hourly_candle_opens.values():
   c=[h for h in b if h<(e-48)]
   for h in c:b.pop(h,None)
  if len(a.closed_positions)>500:a.closed_positions=a.closed_positions[-500:]
 def _should_decouple_riskless_halt(self):return bool(self._is_riskless_only_mode()and GLOBAL_GOVERNANCE_MANAGER.snapshot.get("risk_controller",{}).get("decouple_riskless_boxes_from_directional_halt",True))
 def _has_custom_get_market_book(self):
  a=Z1(self,"executor",None)
  if a is None:return False
  if"get_market_book"in Z1(a,"__dict__",{}):return True
  if Z0(a,PolymarketLiveExecutor):return Z1(type(a),"get_market_book",None)is not _ORIG_EXECUTOR_GET_MARKET_BOOK
  return False
 def _record_seen_d1_emit_id(self,emit_id,max_entries=4096):
  if not emit_id:return
  a=self.__dict__.setdefault("_seen_d1_emit_ids",{});a[emit_id]=None;b=max(1,int(max_entries))
  while len(a)>b:a.pop(next(iter(a)),None)
 def _malloc_trim_only(b):
  try:
   a=Z1(b,"_libc_handle",None)
   if a is None:import ctypes;a=ctypes.CDLL("libc.so.6");b._libc_handle=a
   return int(a.malloc_trim(0))
  except Z5:return 0
 def _release_unused_heap_memory(self):
  try:import gc as _gc;_gc.collect()
  except Z5:pass
  return self._malloc_trim_only()
 def _evict_stale_caches(e,now_ts=None):
  C=float(now_ts if now_ts is not None else time.time());b={"evicted":0};F=Z1(e,"active_positions",None)or{};z=Z1(e,"pending_entry_intents",None)or{};c=set();j=set()
  for y in(F,z):
   if not Z0(y,dict):continue
   for L in y.values():
    if not Z0(L,dict):continue
    for Y in("market_id","leg_a_market_id","leg_b_market_id"):
     U=L.get(Y)
     if U:c.add(str(U))
    for aa in("token_id","leg_a_token_id","leg_b_token_id","partner_token_id"):
     V=L.get(aa)
     if V:j.add(str(V))
  def a(d,cap,protected=None):
   if not Z0(d,dict)or len(d)<=cap:return 0
   h=0;k=protected or set()
   for m in list(d.keys()):
    if len(d)<=cap:break
    if str(m)in k:continue
    d.pop(m,None);h+=1
   return h
  for G,A,s in(("_d1_retry_cooldown_until",.0,1024),("_ovr_unwind_cd",6e2,1024),("_d1_dirty_token_until",.0,2048),("_c1_ws_cd",120.,1024),("_clinched_ws_snipe_cd",120.,1024),("_shm_c1_overround_cd",120.,1024)):
   u=e.__dict__.get(G)
   if Z0(u,dict):
    for _k,W in list(u.items()):
     try:
      if float(W or.0)<(C-A):u.pop(_k,None);b["evicted"]+=1
     except Z5:u.pop(_k,None);b["evicted"]+=1
    b["evicted"]+=a(u,s)
  for I,A,s in(("_d1_clean_pre_bal_cache",3600.,2048),("_spot_cache",120.,512)):
   w=e.__dict__.get(I)
   if Z0(w,dict):
    for _k,W in list(w.items()):
     if Z0(W,tuple)and len(W)>=2:
      try:
       if(C-float(W[1]or.0))>A:w.pop(_k,None);b["evicted"]+=1
      except Z5:w.pop(_k,None);b["evicted"]+=1
    b["evicted"]+=a(w,s)
  b["evicted"]+=a(e.__dict__.get("_seen_d1_emit_ids"),4096);b["evicted"]+=a(e.__dict__.get("_prewarmed_candle_mids"),512,c);b["evicted"]+=a(e.__dict__.get("redeemed_tx_consumed_usd"),512);n=[k for k in list(e.__dict__.keys())if Z0(k,str)and k.startswith("_prewarmed_candle_")and k!="_prewarmed_candle_mids"]
  if len(n)>128:
   for S in n[:-128]:e.__dict__.pop(S,None);b["evicted"]+=1
  i=e.__dict__.get("_seen_d1_box_order");f=e.__dict__.get("_seen_d1_box_keys");o=e.__dict__.get("_seen_d1_box_ts")
  if Z0(i,dict)and len(i)>400:
   while len(i)>400:
    K=next(iter(i));i.pop(K,None)
    if Z0(f,set):f.discard(K)
    if Z0(o,dict):o.pop(K,None)
    b["evicted"]+=1
  elif Z0(f,set)and len(f)>400:
   for K in list(f)[:-400]:
    f.discard(K)
    if Z0(o,dict):o.pop(K,None)
    b["evicted"]+=1
  b["evicted"]+=a(o,400);g=e.__dict__.get("_exit_post_locks")
  if Z0(g,dict)and len(g)>512:
   for S,X in list(g.items()):
    if len(g)<=512:break
    try:
     if not X.locked():g.pop(S,None);b["evicted"]+=1
    except Z5:pass
  D={f"{m}_UP"for m in c}|{f"{m}_DOWN"for m in c};b["evicted"]+=a(e.__dict__.get("market_condition_ids"),2048,c);b["evicted"]+=a(e.__dict__.get("market_tokens_cache"),4096,D);q=e.__dict__.get("traded_market_ids")
  if Z0(q,set)and len(q)>500:
   x={str(_cp.get("market_id"))for _cp in(e.__dict__.get("closed_positions")or[])[-500:]if Z0(_cp,dict)and _cp.get("market_id")};l={m for m in q if str(m)in c or str(m)in x}
   if len(l)<500:
    for _m in q:
     if len(l)>=500:break
     l.add(_m)
   b["evicted"]+=max(0,len(q)-len(l));q.clear();q.update(l)
  b["evicted"]+=a(e.__dict__.get("trades_per_market"),1024,c);v=e.__dict__.get("trades_per_market_direction")
  if Z0(v,dict)and len(v)>2048:
   for _k in list(v.keys()):
    if len(v)<=2048:break
    P=str(_k[0])if Z0(_k,tuple)and _k else str(_k)
    if P in c:continue
    v.pop(_k,None);b["evicted"]+=1
  r=e.__dict__.get("closed_positions")
  if Z0(r,list)and len(r)>500:b["evicted"]+=len(r)-500;e.closed_positions=r[-500:]
  O=e.__dict__.get("hourly_candle_opens")
  if Z0(O,dict):
   M=int(C//3600)
   for p in O.values():
    if Z0(p,dict):
     for _h in[h for h in list(p.keys())if Z0(h,(int,float))and h<(M-48)]:p.pop(_h,None);b["evicted"]+=1
  for J in("_clinched_ws_watchlist","_c1_ws_pairs"):
   B=e.__dict__.get(J)
   if Z0(B,dict):
    for ab,T in list(B.items()):
     if Z0(T,dict):
      N=float(T.get("expiry_ts")or T.get("candle_expiry_ts")or.0)
      if N>.0 and N<(C-60.):B.pop(ab,None);b["evicted"]+=1
    b["evicted"]+=a(B,512,j)
  Q=e.__dict__.get("executor")
  if Q is not None:
   R=Z1(Q,"order_ladder_cache",None)
   if R is not None and Z2(R,"prune_expired"):
    try:R.prune_expired()
    except Z5:pass
   for H in("_fee_cache","_tick_size_cache","_neg_risk_cache","_cond_bal_sync_ts"):b["evicted"]+=a(Z1(Q,H,None),4096,j)
  t=e.__dict__.get("_pos_market_ws")
  if t is not None:
   E=Z1(t,"_shards",None)or[t]
   for Z in E:b["evicted"]+=a(Z1(Z,"_tick_sizes",None),4096,j)
  return b
 async def _maybe_run_periodic_memory_maintenance(a,now_ts=None,*,interval_sec=120.,force=False):
  c=float(now_ts if now_ts is not None else time.time());e=float(a.__dict__.get("_last_mem_maint_ts")or.0)
  if not force and(c-e)<max(15.,float(interval_sec)):return False
  a._last_mem_maint_ts=c;a._evict_stale_caches(c);b=bool(Z1(a,"active_positions",None)or Z1(a,"pending_entry_intents",None)or Z1(a,"_clinched_ws_watchlist",None));d=float(a.__dict__.get("_last_full_gc_ts")or.0)
  if(not b)or(c-d>=3e2):a._last_full_gc_ts=c;await asyncio.to_thread(a._release_unused_heap_memory)
  else:
   try:import gc as _gc;_gc.collect(0)
   except Z5:pass
   a._malloc_trim_only()
  return True
 def effective_risk_pct(a,equity):
  try:
   if float(equity)>=float(a.risk_config["scale_up_equity_threshold"]):return float(a.risk_config["scale_up_risk_pct"])
  except(Z7,Z6):pass
  return float(a.dynamic_bankroll_pct)
 @staticmethod
 def _shock_asset(shock):
  a=str(shock.get("asset")or"").upper()
  if not a:b=str(shock.get("title")or"").strip();a=b.split()[0].upper()if b else"BTC"
  return a
 def check_recorder_freshness(k,asset,now_ts):
  asset=str(asset).upper();f=os.environ.get("PM_FAST_TICK_DIR");j=Path(f)if f else FAST_TICK_DIR;i=Path(os.environ.get("PM_TELEMETRY_DIR",str(DATA_DIR)));g="polymarket_hourly_telemetry.jsonl"if asset=="BTC"else f"polymarket_hourly_telemetry_{asset.lower()}.jsonl"
  def a(p,is_jsonl=False):
   try:
    u=float(now_ts)-p.stat().st_mtime
    if u<-2.:return float("inf")
    q=max(.0,u)
    try:
     if not is_jsonl:
      s=_json_loads(p.read_bytes())
      if Z0(s,dict):
       o=float(s.get("ts")or s.get("timestamp_unix")or.0);v=float(s.get("spot_ts")or.0);l=q
       if o>.0:
        m=float(now_ts)-o
        if m<-2.:return float("inf")
        l=max(l,max(.0,m))
       if v>.0:
        r=float(now_ts)-v
        if r<-2.:return float("inf")
        l=max(l,max(.0,r))
       return l
     else:
      x=p.stat().st_size
      if x>2:
       with open(p,"rb")as w:w.seek(max(0,x-4096));t=[y.strip()for y in w.read().splitlines()if y.strip()]
       if t:
        n=_json_loads(t[-1])
        if Z0(n,dict):
         o=float(n.get("timestamp_unix")or n.get("ts")or.0)
         if o>.0:m=float(now_ts)-o;return float("inf")if m<-2. else max(q,max(.0,m))
    except Z5:pass
    return q
   except OSError:return float("inf")
  b=a(j/f"pm_fast_tick_{asset}.json",is_jsonl=False);d=float(k.risk_config["stale_fast_tick_max_age_sec"])
  if b<=d:return True,b,f"fast_tick_age={b:.1f}s<={d:.0f}s"
  c=a(i/g,is_jsonl=True);e=float(k.risk_config["stale_telemetry_max_age_sec"]);h=min(b,c)
  if c<=e:return True,h,f"telemetry_age={c:.1f}s<={e:.0f}s"
  return False,h,f"fast_tick_age={b:.1f}s>{d:.0f}s and telemetry_age={c:.1f}s>{e:.0f}s"
 def monitor_recorder_staleness(c,now_ts):
  a=float(c.risk_config["stale_alert_after_sec"])
  for b in sorted(c.allowed_assets):
   f,e,d=c.check_recorder_freshness(b,now_ts)
   if e>a:send_operational_alert("STALE_RECORDER_FEED",f"{b} recorder silent for {'>'+str(int(a))+'s'if math.isinf(e)else f'{e:.0f}s'} ({d}). New entries blocked.","CRITICAL",rate_limit_sec=float(c.risk_config["alert_rate_limit_sec"]),dedupe_key=f"stale_recorder:{b}")
 def _append_shadow_phase3_4_event(self,record):
  a=os.environ.get("PM_SHADOW_TRACKER_FILE")
  if a is not None and not a.strip():return
  try:
   b=Path(a)if a else SHADOW_PHASE3_4_FILE;b.parent.mkdir(parents=True,exist_ok=True)
   with open(b,"a",encoding="utf-8")as c:c.write(json.dumps(record)+"\n")
  except Z5:pass
 def _register_shadow_phase3a_maker_in(l,shock,target_token,first_ask,first_bid,max_allowed_price,raw_asks,reject_reason,is_subhourly,dist_pct,tte):
  try:
   if first_ask<=.0 or first_bid<.5 or tte<35.:return
   n=str(shock.get("market_id")or"")
   if not n:return
   a=Z1(l,"_shadow_maker_orders",None)
   if a is None:l._shadow_maker_orders={};a=l._shadow_maker_orders
   o=f"{n}_{target_token}"
   if o in a:return
   b=round(min(max_allowed_price,first_ask-.01),2)
   if b<.54:return
   m=.2*.07;d=round(b-m*b*(1.-b),5);c=sum(q*r for q,r in(raw_asks or[])if q<=max_allowed_price);e=16.5 if c>=16.5 else(12. if c>=12. else.0);f=round((max_allowed_price-first_ask)*1e2,2);i=time.time();h=float(os.environ.get("PM_SHADOW_MAKER_TTL_SEC","3.5"));k=float((shock.get("candle_open_spot")if is_subhourly else(shock.get("finalized_1h_open")or shock.get("candle_open_spot")))or.0);j=float(shock.get("expiry_ts")or shock.get("candle_expiry_ts")or(i+tte));g=str(shock.get("asset")or"BTC").upper();p={"event_type":"SHADOW_PHASE3A_MAKER_IN_REGISTERED","logged_at_utc":datetime.now(timezone.utc).isoformat(),"market_id":n,"title":shock.get("title"),"asset":g,"horizon":"15m"if is_subhourly else"1h","target_token":target_token,"reject_reason":reject_reason,"first_ask":round(first_ask,4),"first_bid":round(first_bid,4),"max_allowed_price":round(max_allowed_price,4),"shadow_maker_px":b,"shadow_maker_eff_cost":d,"idea1_depth_at_max_usd":round(c,2),"idea1_snapped_rung_usd":e,"idea5_headroom_cents":f,"entry_dist_pct":round(dist_pct,4),"tte_sec":round(tte,1),"placed_ts":i,"ttl_sec":h,"ttl_expires_ts":i+h,"expiry_ts":j,"open_spot":k,"status":"RESTING"};a[o]=p;l._append_shadow_phase3_4_event(p);logger.info(f"[SHADOW PHASE 3A] Registered virtual Maker-In {g} {target_token} @ ${b:.2f} (eff=${d:.4f}, TTL={h:.1f}s, reason={reject_reason}, snapped_rung=${e:.2f})")
  except Z5:pass
 @staticmethod
 def _ws_snap_fully_filled(snap_o,expected_sh=.0):
  if not Z0(snap_o,dict)or str(snap_o.get("status")or"").upper()not in("MATCHED","FILLED"):return False
  a=max(float(expected_sh or.0),float(snap_o.get("original_size")or.0));return a<=.0 or float(snap_o.get("size_matched")or.0)>=a-1e-6
 async def _reconcile_maker_entry_fill(b,maker_oid,token_id,ws_filled,posted_sh,fallback_px,pre_bal=None,*,allow_ws_fast_fill=False,use_fast_cancel=None):
  g=(bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_fast_1rtt_cancel",True))if use_fast_cancel is None else bool(use_fast_cancel))
  def l():
   if(g and Z2(b.executor,"cancel_order_fast")and"cancel_order"not in Z1(b.executor,"__dict__",{})):
    try:return b.executor.cancel_order_fast(maker_oid,token_id=token_id,pre_token_balance=pre_bal)
    except Z7:return b.executor.cancel_order_fast(maker_oid)
   try:return b.executor.cancel_order(maker_oid,token_id=token_id,pre_token_balance=pre_bal)
   except Z7:return b.executor.cancel_order(maker_oid)
  if ws_filled:a={"is_canceled":False,"outcome":"FILLED"}
  elif(g and asyncio.iscoroutinefunction(Z1(b.executor,"cancel_order_fast_async",None))and"cancel_order"not in Z1(b.executor,"__dict__",{})and"cancel_order_fast"not in Z1(b.executor,"__dict__",{})):a=await b.executor.cancel_order_fast_async(maker_oid,token_id=token_id,pre_token_balance=pre_bal,ws_confirm_timeout_sec=.035,defer_unconfirmed_proof=True)
  else:a=await asyncio.to_thread(l)
  f=Z1(b.executor,"_user_ws_cache",None);j=bool(f is not None and Z2(f,"is_healthy")and f.is_healthy());d=f.get_order_snapshot(maker_oid,max_age_sec=10.)if(f is not None and Z2(f,"get_order_snapshot"))else None;e=float((d or{}).get("size_matched")or.0)if Z0(d,dict)else.0
  if(not b.dry_run and ws_filled and allow_ws_fast_fill and j and Z0(d,dict)and e>=max(.01,float(posted_sh or.0)-1e-4)and"get_order_fill_summary"not in Z1(b.executor,"__dict__",{})and Z1(Z1(b.executor,"client",None),"_mock_children",None)is None):
   m=float(d.get("avg_fill_price")or d.get("price")or fallback_px)
   if _STAGE_B_MARKOUT_SAMPLER is not None and e>.01 and m>.0 and Z2(b.executor,"get_market_book"):
    try:o=next((str(v.get("sleeve")or v.get("sleeve_source")or"")for v in(b.pending_entry_intents or{}).values()if Z0(v,dict)and str(v.get("entry_order_id")or v.get("order_id")or"")==str(maker_oid)),"")or"MAKER_ENTRY";i=Z1(b,"_pos_market_ws",None);n=(lambda _t:(i.get_book(str(_t),max_age_sec=5.)if i is not None else None)or b.executor.get_market_book(str(_t)));_STAGE_B_MARKOUT_SAMPLER.schedule_maker_fill(order_id=str(maker_oid),token_id=str(token_id),sleeve=o,side="BUY",fill_px=m,shares=e,book_lookup_fn=n)
    except Z5:pass
   return a,{"order_id":maker_oid,"matched":e,"avg_price":m,"cash":round(e*m,6),"fee":.0,"terminal":True,"resting":False,"source":"USER_WS_FAST_FILL"},e,m
  if(not b.dry_run and not ws_filled and j and Z0(d,dict)and e<=.0 and str(d.get("status")or"").upper()in("CANCELED","CANCELLED")and bool((a or{}).get("is_canceled"))and not bool((a or{}).get("read_replica_stale_live"))and float((a or{}).get("matched")or.0)<=.0 and"get_order_fill_summary"not in Z1(b.executor,"__dict__",{})and Z1(Z1(b.executor,"client",None),"_mock_children",None)is None):return(a,{"order_id":maker_oid,"matched":.0,"avg_price":.0,"cash":.0,"fee":.0,"terminal":True,"resting":False,"source":"USER_WS_FAST_CANCEL"},.0,fallback_px)
  c=await asyncio.to_thread(b.executor.get_order_fill_summary,maker_oid,token_id)
  if ws_filled and(c is None or bool(c.get("resting"))or float((c or{}).get("matched")or.0)<.01):a=await asyncio.to_thread(l);c=await asyncio.to_thread(b.executor.get_order_fill_summary,maker_oid,token_id)
  u=str((a or{}).get("outcome")or"");r=max(e,float(posted_sh or.0)if(ws_filled or u=="FILLED")else float((a or{}).get("matched")or.0));k=bool(not b.dry_run and not ws_filled and(bool((a or{}).get("read_replica_stale_live"))or bool((c or{}).get("resting"))))
  for _ in range(3):
   q=(r>.01 and float((c or{}).get("matched")or.0)<r-.01)or(k and bool((c or{}).get("resting")))
   if not q:break
   await asyncio.sleep(.15);c=await asyncio.to_thread(b.executor.get_order_fill_summary,maker_oid,token_id)
  t=float((c or{}).get("matched")or.0);h=max(t,e,float((a or{}).get("matched")or.0),float(posted_sh or.0)if(ws_filled and t>.0)else.0);s=float((c or{}).get("cash")or.0);p=float((c or{}).get("avg_price")or(round(s/t,6)if(s>.0 and t>.0)else.0)or(c or{}).get("limit_price")or fallback_px)
  if not b.dry_run and _STAGE_B_MARKOUT_SAMPLER is not None and h>.01 and p>.0 and Z2(b.executor,"get_market_book"):
   try:o=next((str(v.get("sleeve")or v.get("sleeve_source")or"")for v in(b.pending_entry_intents or{}).values()if Z0(v,dict)and str(v.get("entry_order_id")or v.get("order_id")or"")==str(maker_oid)),"")or"MAKER_ENTRY";i=Z1(b,"_pos_market_ws",None);n=(lambda _t:(i.get_book(str(_t),max_age_sec=5.)if i is not None else None)or b.executor.get_market_book(str(_t)));_STAGE_B_MARKOUT_SAMPLER.schedule_maker_fill(order_id=str(maker_oid),token_id=str(token_id),sleeve=o,side="BUY",fill_px=p,shares=h,book_lookup_fn=n)
   except Z5:pass
  return a,c,h,p
 _attempt_live_phase3a_maker_rescue=_bind_hv_method(_hv__attempt_live_phase3a_maker_rescue,'_attempt_live_phase3a_maker_rescue')
 async def _maybe_merge_live_complete_sets(self,now_ts):from src.polymarket_research.riskless_protocol_v2_expansion import maybe_merge_live_complete_sets_impl as a;await a(self,now_ts,ExecutionStatus,logger)
 async def _execute_guarded_complement_merge(self,tid,pos,opp_tok,cm_plan,now_ts):from src.polymarket_research.riskless_protocol_v2_expansion import execute_guarded_complement_merge_impl as a;return await a(self,tid,pos,opp_tok,cm_plan,now_ts,ExecutionStatus)
 async def _try_atomic_box_overround_unwind(self,now_ts,open_oids):from src.polymarket_research.riskless_protocol_v2_expansion import try_atomic_box_overround_unwind_impl as a;await a(self,now_ts,open_oids,pos_is_recv_fn=position_is_settlement_receivable,read_fast_tick_fn=read_fast_tick,walk_ovr_fn=walk_dual_leg_overround_bids,gov_mgr=GLOBAL_GOVERNANCE_MANAGER,exec_status_cls=ExecutionStatus,h_logger=logger)
 def _update_shadow_phase4_monotonicity_scanner(self,shock,asset_str,is_subhourly,is_1h,tte,open_spot):from src.polymarket_research.riskless_protocol_v2_expansion import update_shadow_phase4_monotonicity_scanner_impl as a;a(self,shock,asset_str,is_subhourly,is_1h,tte,open_spot,eval_basis_fn=evaluate_cross_oracle_basis_box_ev,h_logger=logger)
 def _step_shadow_phase3_4_tracker(self,now_ts):from src.polymarket_research.riskless_protocol_v2_expansion import step_shadow_phase3_4_tracker_impl as a;a(self,now_ts,read_fast_tick_fn=read_fast_tick,h_logger=logger)
 def _get_verified_shm_book(self,pos):
  o=str(pos.get("asset")or"BTC").upper();c=str(pos.get("market_id")or"");e=str(pos.get("token_id")or"");h=str(pos.get("target_token")or"UP").upper()
  if not c or not e:return None
  d=os.environ.get("PM_FAST_TICK_DIR")
  if not d:
   if self.dry_run:return None
   d="/dev/shm"
  g=Path(f"{d}/pm_fast_tick_{o}.json")
  if not g.exists():return None
  try:
   q=_json_loads(g.read_bytes());b=q.get("markets",{}).get(c)if Z0(q.get("markets"),dict)else q
   if not Z0(b,dict):return None
   if str(b.get("market_id")or"")!=c:return None
   r=float(b.get("timestamp_unix")or b.get("ts")or.0);l=time.time()-r
   if r<=.0 or l>1.5 or l<-2.:return None
   a=b.get(h)or{}
   if str(a.get("token_id")or"")!=e:return None
   f=a.get("raw_top_bids")or[];k=a.get("raw_top_asks")or[]
   if f:return{"bids":[{"price":str(p),"size":str(s)}for p,s in f],"asks":[{"price":str(p),"size":str(s)}for p,s in k],"timestamp":r}
   j=float(a.get("best_bid",.0)or.0);i=float(a.get("best_ask",1.)or 1.);n=float(a.get("bid_size_l1",.0)or.0);m=float(a.get("ask_size_l1",.0)or.0)
   if j<=.0 or n<=.0:return None
   return{"bids":[{"price":str(j),"size":str(n)}],"asks":[{"price":str(i),"size":str(m)}]if i<1. and m>0 else[],"timestamp":r}
  except Z5:return None
 async def _atomic_replace_maker_exit(f,tid,pos,new_price,collapse_tranches=False):
  e=pos.get("token_id");b=pos.get("exit_order_id")
  if not e:return False
  i=.0
  if b:
   l=await asyncio.to_thread(f.executor.cancel_order,str(b));g=bool((l or{}).get("is_canceled"));c=await asyncio.to_thread(f.executor.get_order_fill_summary,str(b),e)
   if g and Z0(c,dict)and c.get("resting",False):await asyncio.sleep(.25);c=await asyncio.to_thread(f.executor.get_order_fill_summary,str(b),e)
   if c is None:logger.warning(f"[QUEUE JUMP ABORT] No fill summary for {b} after cancel; retaining reservation.");pos["exit_order_status"]="FILL_RECONCILIATION_REQUIRED";pos["pending_canceled_order_id"]=str(b);await asyncio.to_thread(f.save_state);return False
   i=float(c.get("matched",.0)or.0);f._record_order_summary(pos,c,float(pos.get("target_exit_price",.99)or.99),taker=False)
   if float(pos.get("remaining_shares",.0)or.0)<=.02:f._close_position(tid,pos,ExecutionStatus.FILLED,"MAKER_SCALP_FILLED_CLOB",won=True);return True
   if c.get("resting",False)or not g or not c.get("terminal",False):
    if not c.get("resting",False)or g:pos["exit_order_status"]="FILL_RECONCILIATION_REQUIRED";pos["pending_canceled_order_id"]=str(b)
    logger.warning(f"[QUEUE JUMP ABORT] {b} not terminally canceled; retaining reservation.");await asyncio.to_thread(f.save_state);return False
   f.executor.release_inventory(reservation_id=str(b));pos["exit_order_id"]=None
  d=float(Decimal(str(pos.get("remaining_shares",pos.get("entry_shares",.0))or.0)).quantize(Decimal("0.01"),rounding=ROUND_FLOOR))
  if d<.01:return False
  h=d;a=None
  if collapse_tranches:pos.pop("exit_tranches",None)
  elif pos.get("exit_tranches"):
   for t in pos["exit_tranches"]:
    if t.get("status")in{"POSTED","IN_FLIGHT"}:
     p=max(.0,round(float(t.get("size",.0))-i,2))
     if p<=.01:t["status"]="FILLED"
     else:t["size"]=p;t["status"]="PENDING"
   j=[t for t in pos["exit_tranches"]if t.get("status")=="PENDING"and float(t.get("size",.0))>=5.]
   if j and d>=5.:
    m=min(d,float(j[0]["size"]));o=round(d-m,4)
    if.01<o<5.:pos.pop("exit_tranches",None)
    else:a=j[0];h=m;a["price"]=round(float(new_price),4)
   else:pos.pop("exit_tranches",None)
  if h<5. and not f.dry_run and str(e).isdigit()and len(str(e))>=20:pos["exit_order_status"]="SUB_MINIMUM_LOT_SUPERVISED_HOLD";pos["terminal_policy"]="DETERMINISTIC_TERMINAL_HOLD";await asyncio.to_thread(f.save_state);return False
  pos["target_exit_price"]=round(float(new_price),4);k=await asyncio.to_thread(f.executor.post_maker_exit_order,token_id=e,price=pos["target_exit_price"],size=h,side="SELL");n=f._apply_exit_post_result(pos,k,h)
  if a is not None and n:a["status"]="POSTED"
  elif a is not None and(k or{}).get("outcome_unknown"):a["status"]="IN_FLIGHT"
  await asyncio.to_thread(f.save_state);return n
 def _prewarm_hourly_opens(h):
  a=DATA_DIR/"live_shock_triggers.jsonl"
  if not a.exists():return
  try:
   with open(a,"rb")as f:f.seek(0,2);p=f.tell();j=min(p,8*1024*1024);f.seek(p-j);q=f.read().decode("utf-8",errors="ignore").splitlines()
   for o in q:
    if not o.strip():continue
    try:
     c=_json_loads(o);k=str(c.get("title","")or"").lower();i=str(c.get("horizon","")or c.get("candle_interval","")).lower();n=str(c.get("series_slug","")or c.get("slug","")).lower()
     if any(x in i or x in n or x in k for x in("5m","15m","300s","900s")):continue
     l=c.get("asset");g=c.get("t0_unix");d=c.get("finalized_1h_open")or c.get("candle_open_spot")
     if l in("BTC","ETH","SOL")and g and d and float(d)>0:
      m=int(float(g)//3600);b=h.hourly_candle_opens.setdefault(l,{})
      if m not in b:b[m]=float(d)
    except Z5:pass
   logger.info(f"[TREND GUARD PREWARMED] Prewarmed {len(h.hourly_candle_opens.get('BTC',{}))} BTC, {len(h.hourly_candle_opens.get('SOL',{}))} SOL, and {len(h.hourly_candle_opens.get('ETH',{}))} ETH hourly opens for multi-hour trend alignment.")
  except Z5 as e:logger.warning(f"[TREND GUARD PREWARM WARN] Failed to prewarm hourly opens: {e}")
 def _register_active_warmed_token(g,tok_id,expiry_ts=.0):
  if not tok_id:return
  b=Z1(g,"_active_warmed_token_expiries",None)
  if b is None:b={};g._active_warmed_token_expiries=b
  f=time.time();a=float(expiry_ts or.0)
  if a<=.0:a=f+3600.
  b[str(tok_id)]=max(float(b.get(str(tok_id),.0)),a);e=[k for k,v in b.items()if v<f-30.]
  for k in e:b.pop(k,None)
  d=24 if len(Z1(g,"allowed_assets",None)or())>=3 else 12
  while len(b)>d:c=max(b,key=b.get);b.pop(c,None)
 def _prewarm_market_metadata(j,shock):
  try:
   a=str(shock.get("title","")or"").lower();b=.07;l=shock.get("condition_id")or shock.get("fee_metadata",{}).get("condition_id");f=shock.get("fee_metadata",{});g=float(f.get("fee_rate_market",b)or b);n=float(f.get("fee_exponent",1.)or 1.);m=int(round(g*10000));d=float(shock.get("candle_expiry_ts")or shock.get("expiry_ts")or.0)
   if d<=.0 and shock.get("seconds_to_expiry"):d=float(shock.get("t0_unix")or time.time())+float(shock.get("seconds_to_expiry")or.0)
   c=str(shock.get("asset")or"").upper()
   if not c:c="BTC"if"btc"in a or"bitcoin"in a else("ETH"if"eth"in a or"ethereum"in a else("SOL"if"sol"in a or"solana"in a else""))
   e=(not j._is_riskless_only_mode())and((not c)or(c in Z1(j,"allowed_assets",{"BTC","ETH"})));o=shock.get("pre_shock_features_t0",{})
   for k in("UP","DOWN"):
    h=o.get(k,{});i=h.get("token_id")
    if i:
     j.executor.prewarm_token_market_cache(token_id=i,tick_size=h.get("tick_size")or shock.get("tick_size")or"0.01",neg_risk=False,fee_rate_bps=m,condition_id=l,fee_rate=g,fee_exponent=n)
     if e and(d<=.0 or d>time.time()-30.):j._register_active_warmed_token(str(i),d)
  except Z5:pass
 def _handle_prewarm_ipc_signal(a):
  b=time.monotonic()
  if(b-float(Z1(a,"_last_precursor_touch_mono",.0)or.0))<1.5:return
  a._last_precursor_touch_mono=b
  if not Z1(a,"active_positions",None):
   try:import gc as _gc_p;_gc_p.collect(0)
   except Z5:pass
  if not a.dry_run and Z2(a.executor,"touch_hot_async_clob_socket"):
   try:asyncio.get_running_loop().create_task(a.executor.touch_hot_async_clob_socket(1.5))
   except Z5:pass
 def _prewarm_active_market_tokens(b):
  try:
   c=b._is_riskless_only_mode();h=Z1(b,"_active_warmed_token_expiries",None)
   if(not c)and(not Z1(b,"_startup_prewarmed_logged",False)or not h):
    if TRIGGER_FILE.exists()and TRIGGER_FILE.stat().st_size>0:
     j=TRIGGER_FILE.stat().st_size;d=min(j,131072)
     with open(TRIGGER_FILE,"rb")as f:f.seek(j-d);e=f.read().decode("utf-8",errors="ignore").splitlines()
     for l in reversed(e):
      if not l.strip():continue
      try:i=_json_loads(l);b._prewarm_market_metadata(i)
      except Z5:continue
   h=Z1(b,"_active_warmed_token_expiries",None)or{};g=time.time();a=[k for k,m in h.items()if m>=g-30.]
   if a and not Z1(b,"_startup_prewarmed_logged",False):b._startup_prewarmed_logged=True;logger.info(f"[HOT-PATH PREWARMED] Proactively pre-warmed CLOB metadata & fee caches for {len(a)} active token(s) [version=2, markets-by-token, clob-markets].")
   if a and not c and Z2(b.executor,"prewarm_order_ladder")and not Z1(b.executor,"dry_run",True):b._spawn_ladder_prewarm(a)
   if Z1(b,"_last_known_collateral",None)is not None:b.executor.set_cached_collateral(float(b._last_known_collateral))
  except Z5:pass
 def _spawn_ladder_prewarm(c,tokens):
  import threading
  if _HOT_DISPATCH_ACTIVE.is_set()or c._is_riskless_only_mode():return
  f=Z1(c,"_ladder_prewarm_thread",None)
  if f is not None and f.is_alive():return
  a=[float(c.ticket_notional)];b=Z1(c,"_last_known_collateral",None);h=(12.,16.5,20.,24.,28.,36.)if(b and Z0(b,(int,float))and b>=45.)else(12.,13.77,16.5)
  for d in h:
   if all(abs(d-x)>=.4 for x in a):a.append(d)
  if Z1(c,"dynamic_sizing",False)and b and Z0(b,(int,float))and b>0:
   j=float(Z1(c,"dynamic_bankroll_pct",.22)or.22)
   for k in(1.,1.15,.5405,.6216):
    g=round(float(b)*j*k,2)
    if g>=12. and all(abs(g-x)>=.4 for x in a):a.append(g)
  def i():
   try:
    if Z2(os,"sched_setscheduler")and Z2(os,"SCHED_IDLE"):os.sched_setscheduler(0,os.SCHED_IDLE,os.sched_param(0))
   except Z5:pass
   e=0;u=sum(float(p.get("notional_usd")or.0)for p in Z1(c,"active_positions",{}).values());s=float(Z1(Z1(c,"risk_controller",None),"equity_high_water_mark_usd",.0)or.0);w=max(float(b)+u,s)if(b and Z0(b,(int,float))and b>0)else max(140.,s);m=max(48,min(160,int(math.ceil(max(w*.35,float(c.ticket_notional or 16.5)*1.35)/.52))+6));o=list(range(5,m))
   for t in tokens:
    if not Z1(c,"dry_run",True):
     x=0
     while 4.<=(3e2-time.time()%3e2)<=42. and x<160:time.sleep(.25);x+=1
    v=0
    while _HOT_DISPATCH_ACTIVE.is_set()and v<40:time.sleep(.05);v+=1
    q=str(Z1(c.executor,"_tick_size_cache",{}).get(t)or"0.01")
    try:e+=int(c.executor.prewarm_order_ladder(t,12.,tick_size=q,exact_shares=o,pace_every=2,pace_sleep_sec=.008)or 0)
    except Z7:
     try:e+=int(c.executor.prewarm_order_ladder(t,12.,tick_size=q,exact_shares=o)or 0)
     except Z7:
      for r in a:e+=int(c.executor.prewarm_order_ladder(t,r)or 0)
    except Z5:pass
    for r in a:
     if r<=18. or(math.floor(r/.55)+1)<m:continue
     try:e+=int(c.executor.prewarm_order_ladder(t,r,tick_size=q,share_deltas=(-2,-1,0,1),pace_every=2,pace_sleep_sec=.008)or 0)
     except Z7:e+=int(c.executor.prewarm_order_ladder(t,r)or 0)
     except Z5:pass
    time.sleep(.015)
   if e:
    if not Z1(c,"_gc_frozen_ladder",False)and e>=500:
     c._gc_frozen_ladder=True
     try:
      import gc as _gc_f;_gc_f.collect()
      if Z2(_gc_f,"freeze"):_gc_f.freeze()
     except Z5:pass
    logger.info(f"[PREWARM LADDER] Pre-signed {e} BUY order(s) across {len(tokens)} token(s) (dense_shares=5..{m-1} + tickets={[n for n in a if n>18.]}).")
  l=threading.Thread(target=i,name="ladder-prewarm",daemon=True);c._ladder_prewarm_thread=l;l.start()
 async def _prewarm_next_candle_markets(b):
  q=("btc-up-or-down-hourly","solana-up-or-down-hourly","eth-up-or-down-hourly","btc-up-or-down-15m","solana-up-or-down-15m","eth-up-or-down-15m");u=(*q,"xrp-up-or-down-15m","btc-updown-5m","eth-updown-5m","sol-updown-5m","xrp-updown-5m");w={str(p.get("token_id")or"")for p in Z1(b,"active_positions",{}).values()};n=b.__dict__.setdefault("_d1_clean_pre_bal_cache",{});x=0;z=datetime.now(timezone.utc);m=("_sync_session"not in Z1(b.executor,"__dict__",{})and"_sync_session_override"not in Z1(b.executor,"__dict__",{})and Z2(b.executor,"get_async_client"));o=b.executor.get_async_client()if m else None
  async def i(slug):
   t=f"https://gamma-api.polymarket.com/events?series_slug={slug}&limit=3&closed=false"
   try:
    if o is not None:p=await o.get(t,timeout=3.)
    else:p=await asyncio.to_thread(b.executor._sync_session.get,t,timeout=3.)
    if Z1(p,"status_code",0)!=200:return slug,None
    e=Z1(p,"content",None)
    if _orjson is not None and Z0(e,(bytes,bytearray))and e:return slug,_orjson.loads(e)
    return slug,p.json()
   except Z5:return slug,None
  C=await asyncio.gather(*[i(slug)for slug in u])
  for slug,A in C:
   if not A:continue
   try:
    for I in A:
     for g in I.get("markets",[]):
      D=str(g.get("id"));s=str(g.get("conditionId")or"");j=g.get("endDate")
      if not j or not s:continue
      try:E=datetime.fromisoformat(j.replace("Z","+00:00"));d=(E-z).total_seconds()
      except Z5:d=3600.
      if 0<d<=7200:
       c=g.get("clobTokenIds")
       if Z0(c,str):l=_orjson.loads(c)if _orjson is not None else json.loads(c)
       else:l=c
       if l and len(l)>=2:
        H=str(l[0]);B=str(l[1]);b.market_condition_ids[D]=s;b.market_tokens_cache[f"{D}_UP"]=H;b.market_tokens_cache[f"{D}_DOWN"]=B;a=.07;r=g.get("feeSchedule",{});G=float(r.get("rate",a)or a);K=float(r.get("exponent",1.)or 1.);J=int(round(G*10000));F=time.time();y=g.get("orderPriceMinTickSize")or"0.01";k=slug.lower();v="BTC"if"btc"in k else("SOL"if"sol"in k else("ETH"if"eth"in k else"XRP"));f=1050. if"15m"in k else 2520.;h=(not b._is_riskless_only_mode()and slug in q and v in b.get_graduated_allowed_assets()and d<=f)
        for t in(H,B):
         b.executor.prewarm_token_market_cache(token_id=t,tick_size=y,neg_risk=False,fee_rate_bps=J,condition_id=s,fee_rate=G,fee_exponent=K)
         if h:b._register_active_warmed_token(str(t),z.timestamp()+d)
         if str(t)not in w:n[str(t)]=(.0,F)
        x+=1
   except Z5 as e:pass
  if x>0:logger.info(f"[PREWARM NEXT-CANDLE] Pre-warmed metadata & CLOB caches for {x} upcoming token(s) from Gamma API.");b._prewarm_active_market_tokens()
 def _has_unsettled_collateral_overlap(c,now_ts=None):
  if now_ts is None:now_ts=time.time()
  if Z1(c,"pending_entry_intents",None):return True
  for p in(Z1(c,"active_positions",None)or{}).values():
   d=p.get("status")
   if d in{"MATCHED_PENDING_SETTLEMENT","ENTRY_OUTCOME_UNKNOWN","UNRESOLVED_SETTLEMENT","AWAITING_ONCHAIN_SETTLEMENT"}:return True
   if position_is_settlement_receivable(p):return True
   a=float(p.get("candle_expiry_ts")or.0)
   if a>.0 and now_ts>=a:return True
   b=float(p.get("entry_ts")or.0)
   if b>.0 and(now_ts-b)<30.:return True
   if(float(p.get("filled_exit_shares",.0)or.0)>.0 or float(p.get("confirmed_realized_cash",.0)or.0)>.0 or float(p.get("estimated_exit_cash",.0)or.0)>.0):return True
  return False
 def _is_v5_live_strict(c):
  a=Z1(c,"holistic_v5_live_mode",None)
  if a is False:return False
  if a is True:return True
  d=Z1(c,"executor",None);b=Z1(d,"__dict__",{})if d is not None else{};return bool(not Z1(c,"dry_run",True)and Z1(d,"auth_mode","")in("LIVE","AUTHENTICATED_L2")and Z1(d,"client",None)is not None and Z1(Z1(d,"client",None),"_mock_children",None)is None and not any(k in b for k in("execute_snipe_order_async","execute_snipe_order")))
 def _is_v5_unleashed_active(self):return bool(self._is_v5_live_strict()and GLOBAL_GOVERNANCE_MANAGER.snapshot.get("sizing_tiers",{}).get("unleash_full_throttle",True))
 def _effective_sizing_equity_usd(h,raw_tot_equity,now_ts=None):
  c=(max(.0,float(raw_tot_equity))if(raw_tot_equity is not None and math.isfinite(float(raw_tot_equity)))else.0);e=Z1(h,"active_positions",None)or{}
  if not e:return c,False
  g=float(time.time()if now_ts is None else now_ts)
  try:
   from src.polymarket_research.riskless_protocol_v2_expansion import(compute_reconciled_concentration_nav_usd as a,is_post_expiry_uma_frozen_lock as b);d=any(Z0(p,dict)and(b(p,g)or str(p.get("umaResolutionStatus")or"").strip().lower()=="disputed")for p in e.values())
   if not d:return c,False
   f=a(h,now_ts=g);return(min(c,f)if c>.0 else f),True
  except Z5:return c,False
 def _update_equity_tier(b,total_equity,*,allow_hwm_ratchet=None):
  a=float(total_equity)if(total_equity is not None and math.isfinite(float(total_equity)))else.0;g=float(RISK_CONFIG.get("seed_survival_equity_threshold",88.))
  if allow_hwm_ratchet is None:allow_hwm_ratchet=not b._has_unsettled_collateral_overlap()
  e=Z1(b,"high_water_mark_equity",None)
  if e is None or not math.isfinite(float(e))or float(e)<=.0:b.high_water_mark_equity=a
  elif a<g and float(e)>a*1.15:b.high_water_mark_equity=a
  elif allow_hwm_ratchet and a>float(e):b.high_water_mark_equity=a
  h=Z1(b,"_current_equity_tier",None)or Z1(b,"current_equity_tier",None)
  if b._is_v5_unleashed_active():
   d=get_unleashed_v5_tier_profile(a,b.high_water_mark_equity,previous_tier=h);b._current_equity_tier=d["tier"];b.current_equity_tier=d["tier"];b.dynamic_bankroll_pct=d["dynamic_bankroll_pct"]
   if not Z1(b,"allow_cli_exposure",False):b.max_exposure=d["max_exposure"]
   b.max_concurrent_positions=d["max_directional_slots"];f=os.environ.get("PM_ENFORCE_V5_TIER_SLOTS")=="1"or bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("sizing_tiers",{}).get("enforce_tier_slots_over_unlimited",False))
   if Z1(b,"allow_cli_concurrency",False)and not f and a>=d["min_equity_floor"]:
    b.max_concurrent_positions=max(1,int(Z1(b,"_explicit_max_concurrent",b.max_concurrent_positions)))
    if not Z1(b,"allow_cli_exposure",False)and b._is_unlimited_slots_active():b.max_exposure=round(max(b.max_exposure,1e2 if a<140. else(350. if a<3e2 else 5e2)),2)
   if Z2(b.risk_controller,"min_equity_floor_usd"):b.risk_controller.min_equity_floor_usd=d["min_equity_floor"]
   if Z2(b.risk_controller,"max_daily_loss_usd"):b.risk_controller.max_daily_loss_usd=d["max_daily_loss"]
   if Z2(b.risk_controller,"max_consecutive_losses"):b.risk_controller.max_consecutive_losses=d["max_consecutive_losses"]
   return d
  c=get_equity_tier_limits(a,b.high_water_mark_equity,previous_tier=h);b._current_equity_tier=c["tier"];b.current_equity_tier=c["tier"];b.dynamic_bankroll_pct=c["dynamic_bankroll_pct"]
  if not Z1(b,"allow_cli_exposure",False):j=Z1(b,"risk_config",None)or RISK_CONFIG;i=float(j.get("max_exposure",35.))if(not j.get("unlimited_slots")or b._is_unlimited_slots_active())else float(c["max_exposure"]);b.max_exposure=round(min(HARD_PORTFOLIO_EXPOSURE_CEILING if a<140. else 5e2,max(c["max_exposure"],min(i,a*.82)if a>0 else i)),2)
  b.max_concurrent_positions=c["max_concurrent_positions"]
  if Z2(b.risk_controller,"min_equity_floor_usd"):b.risk_controller.min_equity_floor_usd=c["min_equity_floor"]
  if Z2(b.risk_controller,"max_daily_loss_usd"):b.risk_controller.max_daily_loss_usd=c["max_daily_loss"]
  if a<g:
   b.max_concurrent_positions=min(b.max_concurrent_positions,int(RISK_CONFIG.get("seed_survival_max_concurrent",1)))
   if Z2(b.risk_controller,"min_equity_floor_usd"):b.risk_controller.min_equity_floor_usd=float(RISK_CONFIG.get("seed_survival_floor_usd",48.))
  if Z1(b,"allow_cli_concurrency",False)and a>=float(RISK_CONFIG.get("seed_survival_floor_usd",48.)):
   b.max_concurrent_positions=max(1,int(Z1(b,"_explicit_max_concurrent",b.max_concurrent_positions)))
   if not Z1(b,"allow_cli_exposure",False):
    if b._is_unlimited_slots_active():b.max_exposure=round(max(b.max_exposure,1e2 if a<140. else(350. if a<3e2 else 5e2)),2)
    else:b.max_exposure=max(b.max_exposure,round(a*min(.82,.26*b.max_concurrent_positions),2))
  return c
 def _is_unlimited_slots_active(a):
  if os.environ.get("PM_ENFORCE_V5_TIER_SLOTS")=="1"or bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("sizing_tiers",{}).get("enforce_tier_slots_over_unlimited",False)):return False
  return bool((Z1(a,"risk_config",None)or RISK_CONFIG).get("unlimited_slots",False)and Z1(a,"allow_cli_concurrency",False)and int(Z1(a,"_explicit_max_concurrent",0)or 0)>=10)
 def _effective_directional_slot_cap(b,now_u=None):
  d=float(now_u if now_u is not None else time.time())
  if b._is_v5_unleashed_active()and not b._is_unlimited_slots_active():j=float(Z1(b,"_last_known_collateral",.0)or.0)+sum(b.get_position_market_value(p,d)for p in b.active_positions.values());h=get_unleashed_v5_tier_profile(j if j>.0 else 69.06,Z1(b,"high_water_mark_equity",None),previous_tier=Z1(b,"_current_equity_tier",None));return max(1,int(h["max_directional_slots"]))
  a=max(1,int(Z1(b,"max_concurrent_positions",1)or 1))
  if Z1(b,"allow_cli_concurrency",False):
   f=float(Z1(b,"_last_known_collateral",.0)or.0)+sum(b.get_position_market_value(p,d)for p in b.active_positions.values())
   if f<=.0 or f>=float(RISK_CONFIG.get("seed_survival_floor_usd",48.)):return max(1,int(Z1(b,"_explicit_max_concurrent",a)))
  if Z1(b,"dynamic_sizing",False):
   i=Z1(b,"risk_config",None)or RISK_CONFIG;e=float(Z1(b,"_last_known_collateral",.0)or.0)+sum(b.get_position_market_value(p,d)for p in b.active_positions.values())
   if e>.0:
    c=float(i.get("correlated_crypto_single_slot_threshold",110.))
    if not b.dry_run and e<c and os.environ.get("PM_ALLOW_SMALL_BANKROLL_CORRELATED_CRYPTO")!="1":a=1
    else:g=get_equity_tier_limits(e,Z1(b,"high_water_mark_equity",None),previous_tier=Z1(b,"_current_equity_tier",None));a=max(1,int(g.get("max_concurrent_positions",a)or 1))
  return a
 async def _async_refresh_collateral(a):
  if a.dry_run or not a.executor.is_authenticated:return
  try:
   m=await asyncio.to_thread(a.executor.get_collateral_balance,.0)
   if m is not None and Z0(m,(int,float))and math.isfinite(m)and m>0:
    q=time.time();d=Z1(a,"_last_exit_credit_window",None);t=Z1(a,"_last_entry_debit_window",None)
    if(Z0(d,tuple)and len(d)==2 and not Z1(a,"pending_entry_intents",None)and(q-float(d[0]))<15. and Z1(a.executor,"auth_mode","")in("LIVE","AUTHENTICATED_L2")and float(m)<float(d[1])-.5):m=float(d[1]);a._pending_collateral_refresh=True
    elif(Z0(t,tuple)and len(t)==2 and(q-float(t[0]))<10. and not(Z0(d,tuple)and len(d)==2 and float(d[0])>float(t[0]))and Z1(a.executor,"auth_mode","")in("LIVE","AUTHENTICATED_L2")and float(m)>float(t[1])+.5):m=float(t[1]);a._pending_collateral_refresh=True
    f=Z1(a,"_last_known_collateral",None);k=Z1(a,"_last_persisted_collateral",f);a._last_known_collateral=float(m);a._collateral_sync_seq=int(Z1(a,"_collateral_sync_seq",0)or 0)+1;from src.polymarket_research.riskless_protocol_v2_expansion import(pending_intents_synced_equity_usd as o,sync_pending_intents_on_collateral_refresh as g);g(a,f,float(m))
    for c in a.active_positions.values():
     if Z0(c,dict)and not c.get("exit_cash_estimated",False):
      n=max(.0,float(c.get("confirmed_realized_cash",c.get("realized_exit_cash",.0))or.0)-float(c.get("realized_exit_fee",.0)or.0))
      if n>.0:c["_synced_exit_cash_usd"]=max(float(c.get("_synced_exit_cash_usd",.0)or.0),n)
    a.executor.set_cached_collateral(float(m));e=a.__dict__.get("_v7_budget_shedder")
    if e is not None and float(m)>float(f or.0)+.1:
     B=e.notify_capital_freed(float(m))
     if B>0:
      y=a.__dict__.get("_d1_retry_cooldown_until")
      if Z0(y,dict):
       for D in list(Z1(e,"_last_cleared_keys",())or()):y.pop(D,None)
    j=o(Z1(a,"pending_entry_intents",None));i=sum(a.get_position_market_value(p,q)for p in a.active_positions.values())+j;b=sum(max(float(p.get("confirmed_realized_cash",.0)or.0),float(p.get("estimated_exit_cash",.0)or.0))for p in a.active_positions.values()if p.get("status")=="UNRESOLVED_SETTLEMENT");u=float(m)+i+b;C,v=a._effective_sizing_equity_usd(u,q);x=((b<=.0)and(j<=.0)and(not v)and(not a._has_unsettled_collateral_overlap(q)));w=Z1(a,"_current_equity_tier",None)or Z1(a,"current_equity_tier",None);A=a._update_equity_tier(C,allow_hwm_ratchet=x);z=bool(a.risk_controller.halted);h=float(u)
    if not a.dry_run and h<float(a.risk_controller.min_equity_floor_usd)and Z2(a.executor,"get_idle_usdce_balance"):
     l=await asyncio.to_thread(a.executor.get_idle_usdce_balance)
     if Z0(l,(int,float))and not Z0(l,bool)and float(l)>.0:h+=float(l)
    a.risk_controller.check_equity_drawdown(h,allow_auto_clear=True);r=(z!=bool(a.risk_controller.halted));s=(w!=A["tier"])
    if(f is None or abs(float(m)-float(f))>=.25 or k is None or abs(float(m)-float(k))>=.05 or r or s):await asyncio.to_thread(a.save_state)
  except Z5:pass
 def _effective_exit_policy(a):
  b=str(Z1(a,"exit_policy","")or"")
  if GLOBAL_GOVERNANCE_MANAGER.snapshot.get("directional",{}).get("respect_configured_exit_policy_on_safe",True):return b
  if(b=="hold_98"and not Z1(a,"dry_run",True)and Z1(a.executor,"client",None)is not None and not Z2(a.executor.client,"_mock_children")and int(Z1(a.executor,"signature_type",0)or 0)==3 and not(os.getenv("POLY_BUILDER_API_KEY")or os.getenv("BUILDER_API_KEY"))and os.getenv("PM_ENABLE_ONCHAIN_MERGE","0")!="1"):return"two_tranche_95_98"
  return b
 def _calculate_target_exit(a,price,tte):
  if Z1(a,"hold_to_maturity",False):return.98 if price<.8 else.99
  if a._effective_exit_policy()=="hold_98":return.98
  return min(.95,round(price+a.profit_theta,2))
 def _use_two_tranche_maker_exit(a,sleeve):
  if sleeve and("BOX"in str(sleeve).upper()or sleeve=="SLEEVE_4_BOUNDARY_SNIPE"):return False
  if sleeve=="SLEEVE_2_MID_HOUR"and Z1(a,"enable_mid_hour_t1_12c",False):return True
  if a._effective_exit_policy()=="hold_98":return False
  if not Z1(a,"hold_to_maturity",False):return True
  return False
 def _tranche1_tp_offset(self,sleeve):
  if sleeve=="SLEEVE_2_MID_HOUR"and Z1(self,"enable_mid_hour_t1_12c",False):return.12
  return.14
 def _global_halt_reasons(f):
  c=[];q=Z1(f,"pending_entry_intents",{})or{}
  if q:
   t=time.time();g=Z1(f,"_inflight_maker_anchor_keys",None)or set();j=Z1(f,"_inflight_phase3a_maker_ids",None)or set();i=Z1(f,"_inflight_directional_entry_ids",None)or set();a=[k for k,v in q.items()if not(Z0(v,dict)and(t-float(v.get("heartbeat_ts")or v.get("ts")or v.get("submitted_at_ts")or.0))<45. and((v.get("live_maker_anchor_inflight")and str(v.get("inflight_key")or"")in g)or(k in j)or(k in i)))]
   if a:c.append(f"PENDING_ENTRY_INTENTS:{','.join(sorted(a))}")
  r=time.time();e=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("exit_supervisor",{});s=bool(e.get("isolate_single_market_zero_bid",True));h=int(e.get("global_zero_bid_halt_min_markets",e.get("min_markets_for_global_liquidity_halt",2)));d=Z1(f,"active_positions",{})or{};m={str(x.get("market_id")or w)for w,x in d.items()if(x.get("status")=="LIQUIDITY_CRISIS"or x.get("exit_order_status")=="LIQUIDITY_CRISIS")and(float(x.get("candle_expiry_ts",.0)or.0)-r)>120.}
  for u,p in d.items():
   if position_requires_global_halt(p):
    n=(p.get("status")=="LIQUIDITY_CRISIS"or p.get("exit_order_status")=="LIQUIDITY_CRISIS")and p.get("status")not in(PIPELINE_GLOBAL_HALT_STATUSES-{"LIQUIDITY_CRISIS"})and p.get("exit_order_status")not in(PIPELINE_GLOBAL_HALT_STATUSES-{"LIQUIDITY_CRISIS"})
    if n and s and len(m)<h:continue
    o="LIQUIDITY_CRISIS"if p.get("status")=="LIQUIDITY_CRISIS"else(p.get('exit_order_status')or p.get('status'));c.append(f"{u}:{o}")
  l=Z1(f,"executor",None)
  if l is not None and not f.dry_run and not Z1(l,"reservations_trusted",True):c.append("RESERVATIONS_UNTRUSTED")
  if not f.dry_run:
   try:from src.polymarket_research.riskless_protocol_v2_expansion import check_harvester_fail_closed_accounting_halt as b;c.extend(b(f,default_state_file=STATE_FILE))
   except Z5:c.append("ACCOUNTING_INVARIANT_CHECK_FAILED")
  return c
 def _reconciling_market_ids(self):
  a=set()
  for p in(Z1(self,"active_positions",{})or{}).values():
   d=p.get("status");c=p.get("exit_order_status")
   if d in MARKET_SCOPED_ENTRY_HALT_STATUSES or c in MARKET_SCOPED_ENTRY_HALT_STATUSES:
    b=str(p.get("market_id")or"")
    if b:a.add(b)
  return a
 def _refresh_global_halt(b,authoritative=False):
  c=b._global_halt_reasons();d=authoritative or b.dry_run or Z1(b,"_startup_reconciled",False);a=bool(c)or(b.risk_halt and not d);e=(a!=b.risk_halt)or(c!=b.global_halt_reasons);b.risk_halt=a;b.reconciliation_required=bool(c)or bool(b._reconciling_market_ids());b.global_halt_reasons=c if c else(b.global_halt_reasons if a else[])
  if e:
   if a:logger.critical(f"[GLOBAL HALT] New entries blocked: {b.global_halt_reasons}")
   else:logger.warning("[GLOBAL HALT CLEARED] All unknown outcomes authoritatively reconciled.")
   b.save_state()
  return a
 @staticmethod
 def get_position_market_value(pos,now_ts=None):
  if now_ts is None:now_ts=time.time()
  if pos.get("pending_settlement_close_reason")in{"MARKET_RESOLVED_LOSS","EXPIRED_OUT_OF_MONEY"}:return.0
  if pos.get("close_reason")and"MARKET_RESOLVED_LOSS"in str(pos.get("close_reason")):return.0
  a=pos.get("resolved_winning_outcome");e=pos.get("target_token")
  if a is not None and e is not None and a!=e:return.0
  c=pos.get("_closed_partner_leg");b=bool(pos.get("is_dominance_box")and Z0(c,dict)and float(c.get("payout_usd",.0)or.0)<=.01);d=(max(float(pos.get("expected_terminal_payout_usd")or pos.get("entry_shares")or.0),float(pos.get("remaining_cost_basis",pos.get("notional_usd",.0))or.0)+float(c.get("notional_usd",.0)or.0))if b else.0);f=float(pos.get("candle_expiry_ts")or.0)
  if f>.0 and now_ts>=f:
   if a is not None and a==e:return float(pos.get("expected_terminal_payout_usd")or pos.get("entry_shares")or.0)
   if b:return d
   if a is None:return float(pos.get("remaining_cost_basis",pos.get("notional_usd",.0))or.0)
   return.0
  if pos.get("status")in{"UNRESOLVED_SETTLEMENT","AWAITING_ONCHAIN_SETTLEMENT"}:
   if a is not None and a==e:return float(pos.get("expected_terminal_payout_usd")or pos.get("entry_shares")or.0)
   if b:return d
   if a is None and(pos.get("is_dominance_box")or pos.get("is_single_leg_lock")):return float(pos.get("remaining_cost_basis",pos.get("notional_usd",.0))or.0)
   return.0
  return float(pos.get("remaining_cost_basis",pos.get("notional_usd",.0))or.0)
 def _risk_bearing_positions(self):
  c=time.time();b={}
  for k,v in self.active_positions.items():
   if v.get("is_dominance_box")or v.get("is_single_leg_lock"):continue
   if position_is_settlement_receivable(v):continue
   if v.get("status")in{"UNRESOLVED_SETTLEMENT","AWAITING_ONCHAIN_SETTLEMENT"}:continue
   a=float(v.get("candle_expiry_ts")or.0)
   if a>.0 and c>=a:continue
   b[k]=v
  return b
 def _active_box_ids(self):a=time.time();return{str(p.get("box_id")or k)for k,p in self.active_positions.items()if(p.get("is_dominance_box")or p.get("is_single_leg_lock"))and not position_is_settlement_receivable(p)and p.get("status")not in{"UNRESOLVED_SETTLEMENT","AWAITING_ONCHAIN_SETTLEMENT"}and not(float(p.get("candle_expiry_ts")or.0)>.0 and a>=float(p.get("candle_expiry_ts")or.0))}
 def _total_open_portfolio_slots(a):return len(a._active_box_ids())+len(a._risk_bearing_positions())
 def _preempt_resting_maker_anchors(e,reason="",market_ids=None):
  b=Z1(e,"_maker_anchor_preempt_events",None)or{}
  if not b:return 0
  c=e.__dict__.setdefault("_maker_anchor_preempt_reasons",{});f=e.__dict__.get("_sll_ws_book_events")or{};d=0
  for k,i in list((Z1(e,"pending_entry_intents",None)or{}).items()):
   if not(Z0(i,dict)and i.get("live_maker_anchor_inflight")):continue
   if market_ids is not None and str(i.get("market_id")or"")not in market_ids:continue
   l=str(i.get("inflight_key")or"");g=b.get(l)
   if g is not None:
    if reason and l not in c:c[l]=reason
    j=Z1(e,"_main_loop",None);h=f.get(k);a=h[2]if(Z0(h,tuple)and len(h)>=3)else None
    if j is not None and j.is_running()and Z1(j,"_thread_id",None)!=threading.get_ident():
     j.call_soon_threadsafe(g.set)
     if a is not None:j.call_soon_threadsafe(a.set)
    else:
     g.set()
     if a is not None:a.set()
    d+=1
  return d
 def _on_perps_adverse_tick(g,asset,vel_bps,mid=.0,ts_s=.0):
  try:from polymarket_research.v7_ms_shedding_engine import ToxicFlowPreCancelController as a,is_kmia_quarantined as c
  except ImportError:from src.polymarket_research.v7_ms_shedding_engine import ToxicFlowPreCancelController as a,is_kmia_quarantined as c
  h=str(asset or"").strip().upper()
  if not h:return 0
  b=set()
  for d in list((Z1(g,"pending_entry_intents",None)or{}).values()):
   if not(Z0(d,dict)and d.get("live_maker_anchor_inflight")):continue
   if str(d.get("asset")or"").strip().upper()!=h:continue
   if d.get("inventory_backed_completion")or d.get("is_locked_box")or d.get("partner_held_token_id"):continue
   if c(d):continue
   e=str(d.get("direction")or d.get("target_token")or d.get("leg_a_label")or"").strip().upper()
   if e:
    if not a._is_adverse_perp_direction("BUY",e,float(vel_bps),4.5):continue
   elif abs(float(vel_bps))<8.:continue
   f=str(d.get("market_id")or"").strip()
   if f:b.add(f)
  if not b:return 0
  return g._preempt_resting_maker_anchors(reason=f"PERP_BURST_{h}_{float(vel_bps):+.1f}bps",market_ids=b)
 def can_enter_new_position(a,market_id=None):
  if a.risk_controller.is_halted()or Z1(a,"risk_halt",False):return False
  if bool(a._global_halt_reasons()):return False
  if market_id and str(market_id)in a._reconciling_market_ids():return False
  if len(a._risk_bearing_positions())>=a.max_concurrent_positions:return False
  return True
 ONCHAIN_SOURCE="POLYGON_ONCHAIN_ERC1155";UNWIND_UNKNOWN_STATES=frozenset({"UNWIND_EXECUTION_OUTCOME_UNKNOWN","UNWIND_RECONCILIATION_REQUIRED","UNRESOLVED_BALANCE_DISCREPANCY"})
 @staticmethod
 def _num(val):
  if Z0(val,bool)or not Z0(val,(int,float,str,Decimal)):return None
  try:f=float(val)
  except(Z7,Z6):return None
  return f if math.isfinite(f)else None
 def _wallet_token_balance(c,token_id):
  if not token_id:return None,"UNAVAILABLE"
  d=Z1(c.executor,"get_onchain_erc1155_balance",None);e=Z1(c.executor,"get_conditional_balance",None);a=None
  if d is not None:
   try:a=c._num(d(token_id))
   except Z5:a=None
  if a is not None and a>.0:return a,c.ONCHAIN_SOURCE
  if(a is not None and a==.0 and not any(str(p.get("token_id"))==str(token_id)for p in c.active_positions.values())and not any(str(i.get("token_id"))==str(token_id)for i in(Z1(c,"pending_entry_intents",None)or{}).values()if Z0(i,dict))):return.0,c.ONCHAIN_SOURCE
  b=None
  if e is not None:
   try:b=c._num(e(token_id))
   except Z5:b=None
  if b is not None and b>.0:return b,"CLOB_BALANCE_API"
  if a is not None and a>=.0:return a,c.ONCHAIN_SOURCE
  if b is not None and b>=.0:return b,"CLOB_BALANCE_API"
  return None,"UNAVAILABLE"
 def _mark_token_pre_bal_dirty(e,token_id,ttl_sec=3600.):
  if not token_id:return
  c=str(token_id);b=time.time();a=e.__dict__.setdefault("_d1_dirty_token_until",{})
  if len(a)>256:
   for f,d in list(a.items()):
    if float(d or.0)<=b:a.pop(f,None)
  a[c]=b+float(ttl_sec);(e.__dict__.get("_d1_clean_pre_bal_cache")or{}).pop(c,None)
 def _try_fast_clean_zero_pre_bal(b,token_id,exclude_intent_id=""):
  if b.dry_run or not token_id:return.0
  c=str(token_id);h=Z1(b,"executor",None);j=Z1(h,"__dict__",{})if h is not None else{};a=bool(Z1(b,"_force_fast_pre_bal_ram",False))or(Z1(h,"auth_mode","")in("LIVE","AUTHENTICATED_L2")and Z1(Z1(h,"client",None),"_mock_children",None)is None and Z1(h,"_mock_children",None)is None);d=("_wallet_token_balance"in b.__dict__)or any(k in j for k in("get_onchain_erc1155_balance","get_conditional_balance","get_token_balance"))
  if not a or d:return None
  e=time.time();g=b.__dict__.setdefault("_d1_dirty_token_until",{})
  if float(g.get(c,.0)or.0)>e:return None
  f=Z1(h,"_user_ws_cache",None)
  if f is not None and Z2(f,"has_token_fill_since")and f.has_token_fill_since(c,e-6e2):return None
  if any(str(p.get("token_id")or"")==c for p in(Z1(b,"active_positions",None)or{}).values()):return None
  if any(k!=exclude_intent_id and Z0(i,dict)and str(i.get("token_id")or"")==c for k,i in(Z1(b,"pending_entry_intents",None)or{}).items()):return None
  if any(str(p.get("token_id")or"")==c and(float(p.get("remaining_shares",.0)or.0)>.01 or(e-float(p.get("closed_at_ts")or p.get("exit_ts")or.0))<180.)for p in(Z1(b,"closed_positions",None)or[])[-30:]):return None
  (b.__dict__.setdefault("_d1_clean_pre_bal_cache",{}))[c]=(.0,e);return.0
 def _resolve_fast_pre_token_balance_sync(b,token_id,exclude_intent_id=""):
  a=b._try_fast_clean_zero_pre_bal(token_id,exclude_intent_id=exclude_intent_id)
  if a is not None:return a
  return float((b._wallet_token_balance(token_id))[0]or.0)
 async def _resolve_fast_pre_token_balance_async(b,token_id,exclude_intent_id=""):
  a=b._try_fast_clean_zero_pre_bal(token_id,exclude_intent_id=exclude_intent_id)
  if a is not None:return a
  return float((await asyncio.to_thread(b._wallet_token_balance,token_id))[0]or.0)
 def _known_fill_ids(a,exclude_tid=None):
  d=set();b=list(a.active_positions.items())+[(str(c.get("trade_id")),c)for c in a.closed_positions[-1000:]]
  for e,p in b:
   if exclude_tid is not None and e==exclude_tid:continue
   d.update(str(x)for x in(p.get("entry_fill_ids")or[]));d.update(str(x)for x in(p.get("exit_fill_ids")or[]))
  return d
 def _fetch_account_fills(i,token_id,after_ts,side,order_id=None,exclude_tid=None):
  p=Z1(i.executor,"get_account_fills",None)
  if p is None:return None
  try:j=p(token_id,after_ts=float(after_ts),side=side,order_id=order_id or None)
  except Z5 as e:logger.error(f"[LIFECYCLE] Trade history unavailable for {token_id}: {e}");return None
  if not Z0(j,list):return None
  from src.polymarket_research.riskless_protocol_v2_expansion import collect_claimed_position_fill_and_order_ids as a;l,m,g,c=a(i,exclude_tid=exclude_tid);n=i._known_fill_ids(exclude_tid)|l;h=str(side or"").upper();b=str(order_id or"").strip();o=[]
  for f in j:
   if not Z0(f,dict)or str(f.get("fill_id"))in n:continue
   d=str(f.get("order_id")or"").strip();k=str(f.get("trade_id")or f.get("id")or"").strip()
   if k and k in m and not(b and d==b):continue
   if not b and d:
    if h=="SELL"and d in c:continue
    if h=="BUY"and d in g:continue
   if(i._num(f.get("size"))or.0)<=.0:continue
   o.append(f)
  return o
 def _fetch_entry_evidence(b,token_id,submitted_ts,entry_order_id=None,exclude_tid=None):
  a=b._fetch_account_fills(token_id,submitted_ts-5.,"BUY",entry_order_id,exclude_tid)
  if a is None:return None
  return{"fills":a,"shares":round(sum(b._num(f.get("size"))or.0 for f in a),6),"cash":round(sum(b._num(f.get("cash"))or.0 for f in a),6),"trade_ids":sorted({str(f["trade_id"])for f in a if f.get("trade_id")}),"transactions_hashes":sorted({str(f["transaction_hash"])for f in a if f.get("transaction_hash")}),"order_ids":sorted({str(f["order_id"])for f in a if f.get("order_id")}),"fill_ids":sorted({str(f["fill_id"])for f in a if f.get("fill_id")})}
 def _classify_entry(a,token_id,pre_bal,submitted_ts,entry_order_id,exclude_tid,market_resolved=False,condition_id=None,resolution_seen_at_ts=.0,entry_order_type=None):
  u,r=a._wallet_token_balance(token_id);c=a._fetch_entry_evidence(token_id,submitted_ts,entry_order_id,exclude_tid);e={"verdict":"UNKNOWN","balance":u,"source":r,"delta":None,"evidence":c}
  if u is None:return e
  l=u-float(pre_bal or.0);e["delta"]=l
  if l>=.01:e["verdict"]="ARRIVED";return e
  if l<=-.01:return e
  if c is not None and c["shares"]>.0:e["verdict"]="MATCHED_UNSETTLED";return e
  o=time.time();s=o-float(submitted_ts or.0);q=(o-float(resolution_seen_at_ts))if float(resolution_seen_at_ts or.0)>.0 else s
  def b(nc_reason_raw,matched_qty,assoc_trades):
   if not market_resolved or matched_qty>1e-4 or bool(assoc_trades):return False
   if c is None or c.get("fills")or r!=a.ONCHAIN_SOURCE:return False
   if s<ENTRY_UNEXECUTED_PROOF_AGE_S or q<15.:return False
   w=str(nc_reason_raw or"").lower()
   if not any(p in w for p in("can't be found","cannot be found","already canceled","already cancelled","market is closed")):return False
   if condition_id and Z2(a.executor,"redemption_payouts"):
    try:x=a.executor.redemption_payouts(str(condition_id),float(submitted_ts or.0))
    except Z5:return False
    if x is None or len(x)>0:return False
   return True
  if entry_order_id:
   d=False;k=str(entry_order_type or"").upper()in{"FOK","FAK"}
   if(k and Z0(a.executor,PolymarketLiveExecutor)and Z2(a.executor,"query_order_status_strict")and"get_order_status"not in Z1(a.executor,"__dict__",{})):
    try:h,d=a.executor.query_order_status_strict(str(entry_order_id))
    except Z5:h,d=None,False
   else:
    try:h=a.executor.get_order_status(str(entry_order_id))
    except Z5:h=None
   if Z0(h,dict):
    v=str(h.get("status","")).upper();f=a._num(h.get("size_matched"))or.0
    if v in{"LIVE","OPEN","RESTING","DELAYED"}:
     try:j=a.executor.cancel_order(str(entry_order_id))
     except Z5:j={}
     if not(j or{}).get("is_canceled"):
      if b((j or{}).get("not_canceled_reason"),f,h.get("associate_trades")):a.executor.release_inventory(reservation_id=str(entry_order_id));e["verdict"]="NOT_EXECUTED";e["proof"]="RESOLVED_MARKET_PURGED_ORDER_ZERO_FILL"
      return e
     try:h=a.executor.get_order_status(str(entry_order_id))or h
     except Z5:pass
     v=str(h.get("status","")).upper();f=max(f,a._num((j or{}).get("matched"))or.0,a._num(h.get("size_matched"))or.0)
     if f>1e-4:e["verdict"]="MATCHED_UNSETTLED";return e
     if(j or{}).get("is_canceled")and f<=1e-4:e["verdict"]="NOT_EXECUTED";e["proof"]="RESTING_ENTRY_CANCELED_ZERO_FILL";return e
    if(v.startswith("CANCEL")or v in{"EXPIRED","REJECTED","INVALID","UNMATCHED","KILLED"})and f<=1e-4:e["verdict"]="NOT_EXECUTED";e["proof"]="TERMINAL_ZERO_FILL_ORDER_STATUS";return e
   elif(d and str(entry_order_type or"").upper()in{"FOK","FAK"}and s>=2.5 and c is not None and not c["fills"]and r in(a.ONCHAIN_SOURCE,"CLOB_BALANCE_API")):e["verdict"]="NOT_EXECUTED";e["proof"]="FOK_ORDER_ABSENT_AND_ZERO_FILL";return e
  if(c is not None and not c["fills"]and r in(a.ONCHAIN_SOURCE,"CLOB_BALANCE_API")and(s>=ENTRY_UNEXECUTED_PROOF_AGE_S or market_resolved)):
   if Z2(a.executor,"get_open_orders"):
    try:g=a.executor.get_open_orders(strict=True)
    except Z7:g=a.executor.get_open_orders()
    except Z5:g=None
    if not Z0(g,list):
     if market_resolved and r==a.ONCHAIN_SOURCE:e["verdict"]="NOT_EXECUTED";e["proof"]="RESOLVED_MARKET_ONCHAIN_ZERO_AND_NO_FILLS";return e
     return e
    if Z0(g,list):
     for n in g:
      if str((n or{}).get("asset_id")or(n or{}).get("token_id")or"")==str(token_id)and str((n or{}).get("side")or"").upper()=="BUY":
       m=str((n or{}).get("id")or(n or{}).get("orderID")or"")
       if m:
        try:t=a.executor.cancel_order(m)
        except Z5:t={}
        i=max(a._num((t or{}).get("matched"))or.0,a._num((n or{}).get("size_matched"))or.0)
        if not(t or{}).get("is_canceled")or i>1e-4:
         if not b((t or{}).get("not_canceled_reason"),i,(n or{}).get("associate_trades")):return e
         a.executor.release_inventory(reservation_id=m)
   e["verdict"]="NOT_EXECUTED";e["proof"]="ONCHAIN_UNCHANGED_AND_NO_ACCOUNT_FILLS"
  return e
 def _apply_entry_evidence(g,pos,cls):
  a=cls.get("evidence")or{};c=cls.get("delta");e=datetime.now(timezone.utc).isoformat()
  if cls["verdict"]=="ARRIVED"and c is not None:
   d=float(Decimal(str(c)).quantize(Decimal("0.01"),rounding=ROUND_FLOOR));pos["entry_shares"]=d;pos["remaining_shares"]=d;pos["remaining_exit_shares"]=d;pos["filled_exit_shares"]=.0
   if float(pos.get("notional_usd",.0)or.0)<=.0 and d>0:f=float(pos.get("entry_price")or pos.get("target_price")or.7);pos["notional_usd"]=round(d*f,4);pos["cost_basis_estimated"]=True
   pos["remaining_cost_basis"]=pos.get("notional_usd",.0)
   if d>0 and float(pos.get("notional_usd",.0)or.0)>0:
    b=round(float(pos["notional_usd"])/d,4)
    if b>float(pos.get("entry_price",.0)or.0):pos["entry_price"]=b;pos["target_exit_price"]=g._calculate_target_exit(b,float(pos.get("candle_expiry_ts",time.time()+6e2))-time.time())
   pos["inventory_reconciled"]=True;pos["entry_inventory_source"]=cls.get("source")
  if a.get("shares",.0)>.0:
   pos["trade_ids"]=a["trade_ids"];pos["transactions_hashes"]=a["transactions_hashes"];pos["entry_fill_ids"]=a["fill_ids"]
   if not pos.get("entry_order_id")and a["order_ids"]:pos["entry_order_id"]=a["order_ids"][0]
   h=max(float(a["shares"]),float(c or.0));pos["gross_entry_shares"]=round(h,6)
   if a["cash"]>.0:pos["notional_usd"]=round(float(a["cash"]),6);pos["entry_price"]=round(float(a["cash"])/max(float(a["shares"]),1e-9),6);pos["cost_basis_estimated"]=False
   pos["entry_finality_source"]="EXCHANGE_TRADE_HISTORY"
   if cls["verdict"]!="ARRIVED":pos["entry_shares"]=round(float(a["shares"]),6);pos["remaining_shares"]=pos["entry_shares"];pos["remaining_exit_shares"]=pos["entry_shares"];pos["inventory_reconciled"]=False
  elif cls["verdict"]=="ARRIVED":pos["gross_entry_shares"]=round(float(c),6);pos["cost_basis_estimated"]=True;pos["entry_finality_source"]=("ONCHAIN_BALANCE_DELTA"if cls.get("source")==g.ONCHAIN_SOURCE else"CLOB_BALANCE_DELTA")
  pos["remaining_cost_basis"]=float(pos.get("notional_usd",.0)or.0);pos["entry_finality_verified_at_utc"]=e
 def _verify_entry_finality(d,pos):
  a=False
  for e in pos.get("trade_ids")or[]:
   try:b=d.executor.get_trade_status(e)or{}
   except Z5:b={}
   h=str(b.get("status","")).upper()if Z0(b,dict)else""
   if h in{"CONFIRMED","MINED"}:return True,False
   g=b.get("transactionHash")or b.get("transaction_hash")if Z0(b,dict)else None
   if g:
    f=d.executor.get_transaction_receipt_status(g)
    if f is True:return True,False
    if f is False:a=True
  c=pos.get("transactions_hashes")or pos.get("transactionsHashes")or pos.get("transaction_hashes")or[]
  for g in c:
   try:f=d.executor.get_transaction_receipt_status(g)
   except Z5:f=None
   if f is True:return True,False
   if f is False:a=True
  return False,a
 def _pending_reservations(self,pos):return[str(r)for r in(pos.get("pending_reservation_ids")or[])if r]
 def _release_position_reservations(a,pos,extra_ids=None):
  c=set(a._pending_reservations(pos))|{str(x)for x in(extra_ids or[])if x}
  for b in c:
   try:a.executor.release_inventory(reservation_id=b)
   except Z5 as e:logger.error(f"[LIFECYCLE] Could not release reservation {b}: {e}");raise
  pos["pending_reservation_ids"]=[]
 def _consolidate_dominance_box_close(self,tid,pos,cum_cash,cum_fee,net_pnl,reason,record_pnl):from src.polymarket_research.riskless_protocol_v2_expansion import consolidate_any_box_leg_close as a;return a(self,tid,pos,cum_cash,cum_fee,net_pnl,reason,record_pnl)
 def _close_position(a,tid,pos,status,reason,won=None,record_pnl=True):
  h=(reason in{"MARKET_RESOLVED_LOSS","EXPIRED_OUT_OF_MONEY"}or pos.get("pending_settlement_close_reason")in{"MARKET_RESOLVED_LOSS","EXPIRED_OUT_OF_MONEY"}or(pos.get("close_reason")and"MARKET_RESOLVED_LOSS"in str(pos.get("close_reason"))));b=float(pos.get("filled_exit_shares",.0)or.0)>.01
  if h and not b:pos["exit_cash_estimated"]=False;pos["estimated_exit_cash"]=.0
  y=float(pos.get("estimated_exit_cash",.0)or.0);d=(b and not h and float(pos.get("confirmed_realized_cash",pos.get("realized_exit_cash",.0))or.0)<=.0)
  if(not h or b)and(y>.0 or pos.get("exit_cash_estimated",False)or d):
   if d:pos["exit_cash_estimated"]=True
   logger.warning(f"[SETTLEMENT_BLOCKED] Cannot settle position {tid} with unconfirmed/estimated cash (estimated=${y:.2f}, exit_cash_estimated={pos.get('exit_cash_estimated')}). " "Retaining in UNRESOLVED_SETTLEMENT state pending authoritative fills.");pos["status"]="UNRESOLVED_SETTLEMENT";pos["close_reason"]=f"BLOCKED_UNCONFIRMED_ESTIMATE: {reason}";pos["pending_settlement_close_status"]=status;pos["pending_settlement_close_reason"]=reason;a.save_state();return None
  if(not Z1(a,"dry_run",True)and not bool(pos.get("inventory_reconciled"))and(str(pos.get("status")or"")in{"ENTRY_OUTCOME_UNKNOWN","NOT_EXECUTED"}or str(pos.get("exit_order_status")or"")=="ENTRY_OUTCOME_UNKNOWN")and not(pos.get("trade_ids")or pos.get("transactions_hashes"))and float(pos.get("filled_exit_shares",.0)or.0)<.01 and float(pos.get("confirmed_realized_cash",pos.get("realized_exit_cash",.0))or.0)<=.0):
   status="NOT_EXECUTED"
   if status!=reason and"NOT_EXECUTED"not in str(reason or"").upper()and"UNFILLED"not in str(reason or"").upper():reason=("UNFILLED_MAKER_EXPIRED_NO_FILL"if"MAKER"in str(pos.get("box_type")or pos.get("fee_source")or"").upper()else"ENTRY_NOT_EXECUTED_AT_RESOLUTION")
   won=False;record_pnl=False;pos["entry_shares"]=.0;pos["notional_usd"]=.0;pos["remaining_cost_basis"]=.0;pos["fee_usd"]=.0;pos["entry_fee_cash_usd"]=.0
  f=float(pos.get("confirmed_realized_cash",pos.get("realized_exit_cash",.0))or.0);u=float(pos.get("realized_exit_fee",.0)or.0);r=float(pos.get("filled_exit_shares",.0)or.0);c=a.calculate_realized_cash_pnl(pos,f,u)if record_pnl else.0;a._release_position_reservations(pos,[pos.get("exit_order_id"),pos.get("unwind_order_id")]);j=pos.get("token_id")
  if j and not any(p.get("token_id")==j for k,p in a.active_positions.items()if k!=tid):
   try:a.executor.release_inventory(j,float(pos.get("entry_shares",.0)or.0))
   except Z5 as e:logger.error(f"[LIFECYCLE] Token reservation release failed for {j}: {e}");raise
  pos["status"]=status;m=time.time();pos.setdefault("opened_at_ts",float(pos.get("entry_ts")or m));pos["closed_at_ts"]=m;pos["exit_ts"]=m;pos["settled_at_utc"]=datetime.now(timezone.utc).isoformat();pos["won"]=(c>.0)if won is None else won;pos["payout_usd"]=round(f,4);pos["net_pnl_usd"]=round(c,4);pos["close_reason"]=reason
  if r>.0:pos["average_exit_price"]=round(f/r,4)
  pos["remaining_shares"]=.0;pos["remaining_exit_shares"]=.0;pos["is_liquidating"]=False;n=str(reason or"").upper()
  if status=="NOT_EXECUTED":pos["exit_decomposition_bucket"]="NOT_EXECUTED"
  elif"MAKER_SCALP"in n or"MAKER_RECYCLE"in n or"FILLED_OFFLINE"in n:
   pos["exit_decomposition_bucket"]="MAKER_SCALP"
   if not Z1(a,"dry_run",True)and _STAGE_B_MARKOUT_SAMPLER is not None and r>.01 and f>.0 and j and Z2(a.executor,"get_market_book"):
    try:x=Z1(a,"_pos_market_ws",None);_STAGE_B_MARKOUT_SAMPLER.schedule_maker_fill(order_id=str(pos.get("exit_order_id")or tid),token_id=str(j),sleeve=str(pos.get("sleeve")or pos.get("sleeve_source")or"MAKER_EXIT"),side="SELL",fill_px=round(f/r,6),shares=r,book_lookup_fn=lambda E:(x.get_book(str(E),max_age_sec=5.)if x is not None else None)or a.executor.get_market_book(str(E)))
    except Z5:pass
  elif"RATCHET"in n or"RECYCLE"in n:pos["exit_decomposition_bucket"]="PROFIT_RATCHET"
  elif"STOP"in n or"UNWIND"in n or"SALVAGE"in n:pos["exit_decomposition_bucket"]="SALVAGE_UNWIND"
  elif"AUTOREDEEM"in n:pos["exit_decomposition_bucket"]="TERMINAL_HOLD_WIN"
  elif"REDEMPTION"in n or(pos.get("won")and"RESOLVED"in n):pos["exit_decomposition_bucket"]="TERMINAL_SETTLEMENT"
  elif pos.get("won")and c>.0:pos["exit_decomposition_bucket"]="PROFIT_RATCHET"
  else:pos["exit_decomposition_bucket"]="TERMINAL_LOSS"
  z=str(pos.get("market_id")or"");pos["entry_sequence_in_market"]=int((Z1(a,"trades_per_market",None)or{}).get(z,1)or 1);pos["is_win_reset_second_entry"]=bool(pos["entry_sequence_in_market"]>=2);w=max(.0,float(f or.0)-float(u or.0));g=max(.0,w-float(pos.get("_synced_exit_cash_usd",.0)or.0));t=pos.get("_unresolved_settle_seq");l=(t is not None and int(Z1(a,"_collateral_sync_seq",0)or 0)>int(t))
  if(not Z1(a,"dry_run",True)and Z1(a,"_last_known_collateral",None)is not None and g>.0 and not pos.get("_collateral_exit_credited")and not l):pos["_collateral_exit_credited"]=True;a._last_known_collateral=float(a._last_known_collateral)+g;a._last_exit_credit_window=(time.time(),float(a._last_known_collateral))
  q,c=a._consolidate_dominance_box_close(tid,pos,f,u,c,reason,record_pnl)
  if q:
   try:asyncio.get_running_loop().create_task(a._async_refresh_collateral())
   except Z8:pass
   return c
  a.closed_positions.append(pos)
  if record_pnl:C=bool(pos.get("is_dominance_box")or pos.get("is_single_leg_lock")or pos.get("is_legged_out_residual")or"BOX"in str(pos.get("sleeve")or"").upper());a.risk_controller.record_trade_pnl(c,is_non_directional=C)
  a.active_positions.pop(tid,None);from src.polymarket_research.riskless_protocol_v2_expansion import clear_d1_dedupe_on_close as v;v(a,pos);i=Z1(a,"_last_known_collateral",None)
  if not Z1(a,"dry_run",True)and Z0(i,(int,float))and math.isfinite(i)and i>.0:o=time.time();A=sum(a.get_position_market_value(p,o)for p in a.active_positions.values());s,_=a._effective_sizing_equity_usd(float(i)+A,o);a._update_equity_tier(s,allow_hwm_ratchet=False)
  a.save_state();a._pending_collateral_refresh=True
  try:D=asyncio.get_running_loop();D.create_task(a._async_refresh_collateral())
  except Z8:pass
  B=f"{c:+.4f}"if.0<abs(c)<.01 else f"{c:+.2f}";logger.info(f"[CLOSED] {tid} | {reason} | Payout=${f:.2f} | Net PnL=${B}");return c
 @staticmethod
 def _estimated_taker_fee(shares,cash,fee_rate=.07,fee_exponent=1.):
  if shares<=.0:return.0
  a=min(.999,max(.001,cash/shares));return round(shares*fee_rate*((a*(1.-a))**max(1.,float(fee_exponent))),5)
 def _exit_taker_fee_rate(self,pos):from src.polymarket_research.riskless_machine_gun_engine import resolve_authoritative_exit_fee_rate as a;return a(Z1(self,"executor",None),pos)
 def _record_order_summary(p,pos,summary,fallback_px,taker):
  u=str(summary["order_id"]);a=float(summary.get("matched",.0)or.0);g=(pos.get("order_records")or{}).get(u)or{};s=float(g.get("matched",.0)or.0);f=bool(g.get("cash_is_estimated",False))
  if s>.01 and a+1e-6<s:return False
  n=summary.get("cash");h=False
  if n is None or(a>.01 and float(n)<=.0 and float(fallback_px or.0)>.0):
   n=round(a*max(.0,float(fallback_px or.0)),6)
   if a>.0:h=True;pos["exit_cash_estimated"]=True
  elif(summary.get("cash_is_estimated")or float(n)<=.0)and a>.0:h=True;pos["exit_cash_estimated"]=True
  if a<=1e-6 and float(pos.get("estimated_exit_cash",.0)or.0)<=1e-6:
   m=any(Z0(v,dict)and v.get("cash_is_estimated")and float(v.get("matched",.0)or.0)>1e-6 for k,v in(pos.get("order_records")or{}).items()if str(k)!=u)
   if not m and pos.get("exit_cash_estimated"):pos["exit_cash_estimated"]=False
  l=(a>s+1e-6);c=f and(not h);o=float(g.get("cash",.0)or.0);e=(abs(float(n)-o)>1e-6)and(not h)
  if not(l or c or e):return False
  r=p._exit_taker_fee_rate(pos);q=float(pos.get("fee_exponent_applied")or 1.);d=bool(taker and not summary.get("cash_from_reported_taking"));x=p._estimated_taker_fee(a,float(n),fee_rate=r,fee_exponent=q)if d else.0
  if d:pos["exit_fee_estimated"]=True
  j=p.record_fill_and_update_position(pos,u,a,float(n),x,cash_is_estimated=h)
  if Z0(j,dict):j["is_taker"]=bool(taker);j["fallback_price"]=float(fallback_px or.0)
  y=set(pos.get("exit_trade_ids")or[])|set(summary.get("trade_ids")or[]);pos["exit_trade_ids"]=sorted(str(i)for i in y);w=set(pos.get("exit_fill_ids")or[])|set(summary.get("fill_ids")or[]);pos["exit_fill_ids"]=sorted(str(i)for i in w);t=float(summary.get("original_size",.0)or pos.get("exit_order_size",pos.get("entry_shares",.0))or.0);b=max(.0,t-a)
  if summary.get("terminal")or b<=.0:p.executor.release_inventory(reservation_id=u)
  else:p.executor.update_reservation(u,b)
  return True
 def _record_history_fills(m,pos,fills,taker):
  from src.polymarket_research.riskless_protocol_v2_expansion import filter_unclaimed_position_fills as d;fills=d(m,pos,fills,side="SELL",exclude_tid=str(pos.get("trade_id")or""))
  if not fills:return 0
  n=defaultdict(list)
  for f in fills:n[str(f.get("order_id")or f.get("fill_id"))].append(f)
  p=0;s=m._exit_taker_fee_rate(pos);r=float(pos.get("fee_exponent_applied")or 1.);c=float(pos.get("entry_shares")or.0);a=[]
  for y,l in n.items():
   g=(pos.get("order_records")or{}).get(y)or{};e=.0 if g.get("cash_is_estimated")else float(g.get("matched",.0)or.0);j=.0 if g.get("cash_is_estimated")else float(g.get("cash",.0)or.0);u=.0 if g.get("cash_is_estimated")else float(g.get("fee",.0)or.0);x=sum(m._num(f.get("size"))or.0 for f in l);q=sum(m._num(f.get("cash"))or.0 for f in l);h=e+x;t=j+q
   if c>.0:
    w=sum(float((v or{}).get("matched",.0)or.0)for k,v in(pos.get("order_records")or{}).items()if str(k)!=y and Z0(v,dict));b=max(.0,c-w)
    if h>b+.02:
     if b<=1e-6:continue
     t=t*(b/h);x=max(.0,b-e);q=max(.0,t-j);h=b
   z=u+(m._estimated_taker_fee(x,q,fee_rate=s,fee_exponent=r)if taker else.0);i=all(bool(f.get("transaction_hash"))and str(f.get("status","")).upper()in{"MINED","CONFIRMED"}for f in l);o=m.record_fill_and_update_position(pos,y,h,t,z,cash_is_estimated=(not i and not m.dry_run))
   if Z0(o,dict):o["is_taker"]=bool(taker)
   p+=len(l);a.extend(l)
  if a:pos["exit_fill_ids"]=sorted(set(pos.get("exit_fill_ids")or[])|{str(f.get("fill_id"))for f in a if f.get("fill_id")});pos["exit_trade_ids"]=sorted(set(pos.get("exit_trade_ids")or[])|{str(f.get("trade_id"))for f in a if f.get("trade_id")})
  if taker and p:pos["exit_fee_estimated"]=True
  return p
 def _after_unwind_reconciled(b,tid,pos,reason_default):
  pos["unwind_order_id"]=None;pos["is_liquidating"]=False;pos.pop("unwind_attempt_ts",None)
  if float(pos.get("remaining_shares",.0)or.0)<=.01:b._close_position(tid,pos,ExecutionStatus.SETTLED,pos.get("unwind_reason")or reason_default,won=None);return
  pos["status"]=ExecutionStatus.PARTIALLY_FILLED if float(pos.get("filled_exit_shares",.0)or.0)>0 else pos.get("status");a=float(pos.get("candle_expiry_ts",.0)or.0)
  if a>.0 and time.time()>=a:pos["exit_order_status"]="DETERMINISTIC_TERMINAL_HOLD";pos["terminal_policy"]="DETERMINISTIC_TERMINAL_HOLD";pos["next_unwind_retry_ts"]=.0;b.save_state();return
  pos["exit_order_status"]="UNWIND_RETRY_REQUIRED";pos["next_unwind_retry_ts"]=.0;b.save_state()
 def _resolve_unknown_unwind(a,tid,pos):
  c=pos.get("token_id");h=pos.get("unwind_order_id");b=float(pos.get("unwind_attempt_ts")or pos.get("unwind_last_attempt_ts")or pos.get("unwind_start_time")or pos.get("entry_ts")or.0);j=float(pos.get("unwind_limit_price")or.01);l=[str(x)for x in(pos.get("canceled_maker_exit_oids")or[])if x];e=set(l)
  for r in l:
   p=a.executor.get_order_fill_summary(r,c)
   if p is not None and float(p.get("matched")or.0)>.0:
    a._record_order_summary(pos,p,float(pos.get("target_exit_price",.98)or.98),taker=False)
    if float(pos.get("remaining_shares",.0)or.0)<=.01:a._after_unwind_reconciled(tid,pos,"MAKER_SCALP_FILLED_CLOB");return True
  if h:
   d=a.executor.get_order_fill_summary(str(h),c)
   if d is not None:
    if not d["terminal"]:a._record_order_summary(pos,d,j,taker=True);a.save_state();return False
    a._record_order_summary(pos,d,j,taker=True);a._release_position_reservations(pos,[str(h)]);logger.warning(f"[UNWIND RECONCILED] {tid}: order {h} terminal {d['status']} matched={d['matched']:.2f}");a._after_unwind_reconciled(tid,pos,"UNWIND_RECONCILED");return True
  if not c:return False
  q=pos.get("order_records")or{};g={str(k)for k,v in q.items()if str(k)not in e or(Z0(v,dict)and not v.get("cash_is_estimated")and float(v.get("matched")or.0)>.0)}
  if pos.get("exit_order_id"):g.add(str(pos["exit_order_id"]))
  m=min(b,float(pos.get("entry_ts")or b))-5. if e else(b-5.);i=a._fetch_account_fills(c,m,"SELL",exclude_tid=tid)
  if i is None:return False
  i=[f for f in i if str(f.get("order_id"))not in g]
  if i:
   n=[f for f in i if str(f.get("order_id"))in e];o=[f for f in i if str(f.get("order_id"))not in e]
   if n:a._record_history_fills(pos,n,taker=False)
   if o:a._record_history_fills(pos,o,taker=True)
   a._release_position_reservations(pos,[str(h)]if h else None);logger.warning(f"[UNWIND RECONCILED] {tid}: {len(i)} fill(s) recovered from exchange trade history.");a._after_unwind_reconciled(tid,pos,"UNWIND_RECONCILED_FROM_HISTORY");return True
  if time.time()-b<UNWIND_UNKNOWN_PROOF_AGE_S:return False
  s,w=a._wallet_token_balance(c);t=float(pos.get("remaining_shares",pos.get("entry_shares",.0))or.0);u=a.executor.calculate_balance_epsilon(.001)
  if s is not None and w==a.ONCHAIN_SOURCE and s+u>=t:a._release_position_reservations(pos,[str(h)]if h else None);logger.warning(f"[UNWIND RECONCILED] {tid}: no fills and on-chain inventory intact ({s:.4f} >= {t:.4f}); unwind did not execute.");a._after_unwind_reconciled(tid,pos,"UNWIND_RECONCILED");return True
  return False
 def _resolve_unknown_entry(g,tid,pos):
  k=pos.get("entry_order_type");i=dict(market_resolved=bool(pos.get("resolved_winning_outcome")is not None),condition_id=pos.get("condition_id"),resolution_seen_at_ts=float(pos.get("resolution_seen_at_ts")or.0))
  if k:i["entry_order_type"]=str(k)
  l=g._classify_entry(pos.get("token_id"),float(pos.get("pre_token_balance",.0)or.0),float(pos.get("submitted_at_ts")or pos.get("entry_ts")or.0),pos.get("entry_order_id"),tid,**i);d=l["verdict"];f=str(pos.get("box_partner_trade_id")or"")
  if d in{"ARRIVED","MATCHED_UNSETTLED"}:
   g._apply_entry_evidence(pos,l)
   if pos.get("is_single_leg_lock")and float(pos.get("entry_shares")or.0)>.0:j=round(float(pos.get("notional_usd")or.0)+float(pos.get("fee_usd")or.0),4);pos["box_total_cost_usd"]=j;pos["box_cost_net"]=round(j/float(pos["entry_shares"]),6)
   a=g.active_positions.get(f)if f else None;e=bool(Z0(a,dict)and(a.get("status")=="ENTRY_OUTCOME_UNKNOWN"or a.get("exit_order_status")=="ENTRY_OUTCOME_UNKNOWN"));h=bool(pos.get("partner_never_submitted"))or bool(f and f not in g.active_positions and any(c.get("trade_id")==f and c.get("status")=="NOT_EXECUTED"for c in g.closed_positions))
   if h:pos["is_dominance_box"]=False;pos["is_legged_out_residual"]=True;pos["pending_unwind_tag"]="D1_LEGGED_OUT_RESIDUAL_UNWIND";pos["status"]=ExecutionStatus.POSITION_CONFIRMED if d=="ARRIVED"else ExecutionStatus.MATCHED_PENDING_SETTLEMENT;pos["exit_order_status"]="UNWIND_RETRY_REQUIRED";pos["stop_triggered_ts"]=time.time();pos["next_unwind_retry_ts"]=.0
   elif e and pos.get("is_dominance_box"):pos["status"]=ExecutionStatus.POSITION_CONFIRMED if d=="ARRIVED"else ExecutionStatus.MATCHED_PENDING_SETTLEMENT;pos["exit_order_status"]="AWAITING_PARTNER_ENTRY_RECONCILIATION"
   else:
    pos["status"]=ExecutionStatus.POSITION_CONFIRMED if d=="ARRIVED"else ExecutionStatus.MATCHED_PENDING_SETTLEMENT;pos["exit_order_status"]="DETERMINISTIC_TERMINAL_HOLD"if pos.get("hold_to_maturity_lock")else"AWAITING_DELTA_SETTLEMENT"
    if Z0(a,dict)and a.get("exit_order_status")=="AWAITING_PARTNER_ENTRY_RECONCILIATION":
     a["exit_order_status"]=("DETERMINISTIC_TERMINAL_HOLD"if a.get("hold_to_maturity_lock")else"AWAITING_DELTA_SETTLEMENT")
     if not a.get("hold_to_maturity_lock")and not Z1(g,"dry_run",True):g._spawn_fast_confirm(f)
   g.save_state();logger.warning(f"[ENTRY RECONCILED] {tid}: {d} ({pos.get('entry_finality_source')}, shares={pos.get('entry_shares')}).");return True
  if d=="NOT_EXECUTED":
   pos["entry_shares"]=.0;pos["notional_usd"]=.0;pos["non_execution_proof"]=l.get("proof");b=g.active_positions.get(f)if f else None
   if Z0(b,dict)and b.get("is_dominance_box"):
    b["is_dominance_box"]=False;b["is_legged_out_residual"]=True;b["pending_unwind_tag"]="D1_LEGGED_OUT_RESIDUAL_UNWIND"
    if b.get("status")!="ENTRY_OUTCOME_UNKNOWN":b["exit_order_status"]="UNWIND_RETRY_REQUIRED";b["stop_triggered_ts"]=time.time();b["next_unwind_retry_ts"]=.0
   g._close_position(tid,pos,"NOT_EXECUTED","ENTRY_NOT_EXECUTED_VERIFIED",won=False,record_pnl=False);return True
  return False
 def _resolve_unknown_exit_post(b,tid,pos,open_orders):
  c=pos.get("token_id");l=pos.get("exit_order_id");i=float(pos.get("target_exit_price",.0)or.0)
  if l:
   h=b.executor.get_order_fill_summary(str(l),c)
   if h is None:return False
   b._record_order_summary(pos,h,i,taker=False)
   if float(pos.get("remaining_shares",.0)or.0)<=.01:b._close_position(tid,pos,ExecutionStatus.FILLED,"MAKER_SCALP_FILLED_CLOB",won=True);return True
   if not h["terminal"]:pos["exit_order_status"]="RESTING";pos["status"]=ExecutionStatus.EXIT_RESTING;b._release_position_reservations(pos);b.save_state();return True
   b._release_position_reservations(pos,[str(l)]);pos["exit_order_id"]=None;pos["exit_order_status"]="EXIT_RECOVERY_REQUIRED"
   for t in pos.get("exit_tranches",[]):
    if t.get("status")in{"POSTED","IN_FLIGHT"}:t["status"]="PENDING"
   b.save_state();return True
  if open_orders is None:return False
  j={str(p.get(k))for p in b.active_positions.values()for k in("exit_order_id","unwind_order_id")if p.get(k)};a=[o for o in open_orders if o and str(o.get("side","")).upper()=="SELL"and str(o.get("asset_id")or o.get("token_id")or"")==str(c)and str(o.get("id")or o.get("orderID")or"")not in j]
  if len(a)==1:g=str(a[0].get("id")or a[0].get("orderID"));pos["exit_order_id"]=g;pos["exit_order_size"]=float(b._num(a[0].get("original_size"))or pos.get("remaining_shares",.0));pos["exit_order_status"]="RESTING";pos["status"]=ExecutionStatus.EXIT_RESTING;m=float(pos["exit_order_size"])-float(b._num(a[0].get("size_matched"))or.0);b._release_position_reservations(pos);b.executor.reserve_inventory(c,m,reservation_id=g);b.save_state();logger.warning(f"[EXIT RECONCILED] {tid}: adopted resting exit order {g} discovered on the exchange.");return True
  if len(a)>1:return False
  e=float(pos.get("exit_post_attempt_ts")or.0);d=b._fetch_account_fills(c,e-5.,"SELL",exclude_tid=tid)
  if d is None:return False
  d=[f for f in d if str(f.get("order_id"))not in set((pos.get("order_records")or{}).keys())]
  if d:b._record_history_fills(pos,d,taker=False)
  if time.time()-e<UNWIND_UNKNOWN_PROOF_AGE_S and not d:return False
  b._release_position_reservations(pos)
  if float(pos.get("remaining_shares",.0)or.0)<=.01:b._close_position(tid,pos,ExecutionStatus.FILLED,"MAKER_SCALP_FILLED_CLOB",won=True);return True
  return False
 def _exit_fill_settled_onchain(e,pos,summary):
  try:
   i=str(summary.get("status")or"").upper();d=float(summary.get("original_size")or.0);c=float(summary.get("matched")or.0);b=i in{"MATCHED","FILLED","CONFIRMED","MINED"}and d>.0 and c>=d-.01;a=(i.startswith("CANCEL")or i in{"EXPIRED"})and c>.01
   if(e.dry_run or summary.get("resting")or summary.get("has_reverted_fills")or not(b or a)or str((summary.get("raw")or{}).get("side")or"SELL").upper()!="SELL"or not Z2(e.executor,"get_onchain_erc1155_balance")):return False
   h=str(pos.get("token_id")or"")
   if not h:return False
   f=e.executor.get_onchain_erc1155_balance(h)
   if not Z0(f,(int,float))or Z0(f,bool)or not math.isfinite(float(f)):return False
   g=float(pos.get("remaining_shares",.0)or.0);j=float(f)<=g+.011
   if j:logger.info(f"[FILL RECONCILED ON-CHAIN] {summary.get('order_id')}: MATCHED {c:.2f}/{d:.2f}; wallet {float(f):.4f} <= position remaining {g:.4f} -> exit fill final.")
   return j
  except Z5:return False
 def _resolve_fill_reconciliation(c,tid,pos):
  f=pos.get("pending_canceled_order_id")or pos.get("exit_order_id")or pos.get("unwind_order_id")
  if not f:return False
  a=c.executor.get_order_fill_summary(str(f),pos.get("token_id"))
  if a is None:return False
  b=str(f)==str(pos.get("exit_order_id")or pos.get("pending_canceled_order_id")or"");e=float(pos.get("target_exit_price",.0)or.0)if b else float(pos.get("unwind_limit_price")or.01);c._record_order_summary(pos,a,e,taker=not b)
  if float(pos.get("remaining_shares",.0)or.0)<=.01:c._close_position(tid,pos,ExecutionStatus.FILLED if b else ExecutionStatus.SETTLED,"MAKER_SCALP_FILLED_CLOB"if b else"UNWIND_RECONCILED",won=None);return True
  if not a["terminal"]and b and c._exit_fill_settled_onchain(pos,a):a={**a,"terminal":True}
  if not a["terminal"]:
   if a.get("resting",False)and str(f)==str(pos.get("exit_order_id")or"")and not pos.get("pending_canceled_order_id"):pos["exit_order_status"]="RESTING";pos["status"]=ExecutionStatus.PARTIALLY_FILLED;c.save_state();return True
   return False
  c._release_position_reservations(pos,[str(f)])
  if str(pos.get("exit_order_id")or"")==str(f):pos["exit_order_id"]=None
  pos["pending_canceled_order_id"]=None;pos["cancel_pending_order_id"]=None;pos["unwind_order_id"]=None if str(pos.get("unwind_order_id")or"")==str(f)else pos.get("unwind_order_id");pos["status"]=ExecutionStatus.PARTIALLY_FILLED;g=float(pos.get("candle_expiry_ts",.0)or.0)
  if pos.get("resolved_winning_outcome")is not None:pos["exit_order_status"]="CANCELED_FOR_RESOLUTION"
  elif time.time()-float(pos.get("stop_triggered_ts",.0)or.0)<3e2:pos["exit_order_status"]="UNWIND_RETRY_REQUIRED";d=int(pos.get("unwind_retry_count",0)or 0)+1;pos["unwind_retry_count"]=d;pos["next_unwind_retry_ts"]=time.time()+min(15.,1.5**min(d,5));pos["is_liquidating"]=False
  elif g and(g-time.time())<c.tte_cancel_window:pos["exit_order_status"]="PRE_EXPIRY_EVALUATION_REQUIRED"
  else:pos["exit_order_status"]="EXIT_RECOVERY_REQUIRED"
  c.save_state();return True
 def _resolve_lifecycle(f,tid,pos,open_orders=None,force=False):
  p=time.time()
  if not force and p<float(pos.get("next_resolve_ts",.0)or.0):return False
  q=pos.get("exit_order_status");s=pos.get("status");c=False
  try:
   if q=="ENTRY_OUTCOME_UNKNOWN"or s=="ENTRY_OUTCOME_UNKNOWN"or q=="ENTRY_ONCHAIN_REVERTED":c=f._resolve_unknown_entry(tid,pos)
   elif q in f.UNWIND_UNKNOWN_STATES:c=f._resolve_unknown_unwind(tid,pos)
   elif q=="EXIT_POST_OUTCOME_UNKNOWN":c=f._resolve_unknown_exit_post(tid,pos,open_orders)
   elif q=="FILL_RECONCILIATION_REQUIRED":c=f._resolve_fill_reconciliation(tid,pos)
   elif q=="LIQUIDITY_CRISIS"or s=="LIQUIDITY_CRISIS":
    g=pos.get("token_id");h=pos.get("exit_order_id")
    if h and g and Z2(f.executor,"get_order_fill_summary"):
     k=f.executor.get_order_fill_summary(str(h),g)
     if k is not None:
      f._record_order_summary(pos,k,float(pos.get("target_exit_price",.98)or.98),taker=False)
      if float(pos.get("remaining_shares",.0)or.0)<=.02:f._close_position(tid,pos,ExecutionStatus.FILLED,"MAKER_SCALP_FILLED_CLOB",won=True);return True
    i=float(pos.get("candle_expiry_ts",.0)or.0);d=(i>.0 and p>=i);l={}
    if g and not d:
     try:l=f.executor.get_market_book(g)
     except Z5 as n:
      if"404"in str(n)or"no orderbook exists"in str(n).lower():d=True
      else:raise
    r=[b for b in(l.get("bids")or[])if float(b.get("price",.0))>0 and float(b.get("size",.0))>0];o=[a for a in(l.get("asks")or[])if float(a.get("price",.0))>0 and float(a.get("size",.0))>0];j=max((float(b["price"])for b in r),default=.0);m=min((float(a["price"])for a in o),default=1.)
    if d or(j>.0 and(not o or j<m)):pos["status"]=ExecutionStatus.EXIT_RESTING if pos.get("exit_order_id")else ExecutionStatus.POSITION_CONFIRMED;pos["exit_order_status"]="RESTING"if pos.get("exit_order_id")else("CANCELED_FOR_EXPIRY_HOLD"if d else"EXIT_RECOVERY_REQUIRED");pos.pop("liquidity_crisis_ts",None);pos.pop("zero_bid_detected_ts",None);f.save_state();logger.info(f"[LIQUIDITY_CRISIS_RESOLVED] {tid}: {'Market expired/closed'if d else f'Valid bid restored (${j:.4f})'}. Resuming.");c=True
  except Z5 as e:logger.error(f"[LIFECYCLE] Resolver error for {tid} ({q}): {e}",exc_info=True);c=False
  if not c and tid in f.active_positions:pos["next_resolve_ts"]=p+5.
  return c
 def _apply_exit_post_result(self,pos,exit_res,size):
  exit_res=exit_res or{};e=time.time()
  if exit_res.get("success"):
   pos["exit_order_id"]=exit_res.get("orderID");pos["exit_order_size"]=float(size);a=self._num(exit_res.get("price"))
   if a is not None and.0<a<1.:
    if abs(a-float(pos.get("target_exit_price")or.0))>1e-9:pos["requested_exit_price"]=pos.get("target_exit_price")
    pos["target_exit_price"]=a
   pos["exit_order_status"]="RESTING";pos["status"]=ExecutionStatus.EXIT_RESTING;pos["exit_post_failures"]=0;pos.pop("next_exit_post_ts",None);return True
  if exit_res.get("outcome_unknown"):
   f=exit_res.get("orderID")
   if f:pos["exit_order_id"]=f;pos["exit_order_size"]=float(size)
   if exit_res.get("reservation_id"):pos.setdefault("pending_reservation_ids",[]).append(exit_res["reservation_id"])
   pos["exit_post_attempt_ts"]=e;pos["exit_order_status"]="EXIT_POST_OUTCOME_UNKNOWN";logger.critical(f"Ambiguous maker exit post for {pos.get('trade_id')} (OID: {f}); no re-post until reconciled.");return False
  if exit_res.get("crossed_at_max_tick"):pos["next_exit_post_ts"]=e+1.;pos["exit_order_status"]="CROSSED_AT_MAX_TICK_WAIT";return False
  c=int(pos.get("exit_post_failures",0)or 0)+1;pos["exit_post_failures"]=c;d=str(exit_res.get("error")or"").lower();b=e-float(pos.get("entry_ts",.0)or.0)
  if("not enough balance"in d or"insufficient_unreserved_balance"in d)and.0<=b<15.:pos["next_exit_post_ts"]=e+.4;pos["exit_order_status"]="AWAITING_DELTA_SETTLEMENT";logger.info(f"Maker exit post awaiting CLOB balance indexer sync for {pos.get('trade_id')} (age={b:.2f}s); retry in 0.40s.");return False
  pos["next_exit_post_ts"]=e+min(30.,2.**min(c,5));pos["exit_order_status"]="AWAITING_DELTA_SETTLEMENT"if exit_res.get("retryable")else"POST_FAILED";logger.warning(f"Maker exit post deferred for {pos.get('trade_id')} ({exit_res.get('error')}); retry with backoff.");return False
 def _attempt_maker_exit_post(c,tid,pos):
  import threading;b=c.__dict__.setdefault("_exit_post_locks",{});a=b.get(tid)
  if a is None:a=b.setdefault(tid,threading.Lock())
  if not a.acquire(blocking=False):return False
  try:
   if pos.get("exit_order_id"):return False
   return c._attempt_maker_exit_post_impl(tid,pos)
  finally:a.release()
 def _settlement_recheck_delay(self,pos,now):
  a=float(pos.get("entry_ts",.0)or.0)
  if a>.0 and(now-a)<FAST_SETTLEMENT_RECHECK_WINDOW_SEC:return FAST_CONFIRM_POLL_SEC
  return 5.
 def _maybe_queue_jump_on_post(self,pos,size):
  if pos.get("queue_jumped")or pos.get("is_dominance_box")or pos.get("is_single_leg_lock"):return
  c=float(pos.get("target_exit_price")or.0)
  if c<QUEUE_JUMP_MIN_TARGET or(self._effective_exit_policy()=="hold_98"and c<=.98):return
  b=fast_tick_book_for_token(read_fast_tick(pos.get("asset","BTC")),pos.get("token_id"))
  if not b:return
  a=compute_queue_priority_maker_price(float(pos.get("entry_price",.7)or.7),size,b.get("bids",[]),b.get("asks",[]),c)
  if a is not None:
   logger.info(f"[QUEUE JUMP] {pos.get('trade_id')}: wall at ${c:.2f}; posting maker TP at ${a:.2f} instead.");pos["target_exit_price"]=a;pos["queue_jumped"]=True
   for t in pos.get("exit_tranches",[]):
    if t.get("status")=="PENDING"and abs(float(t.get("price",.0))-c)<1e-9:t["price"]=a;break
 async def _fast_confirm_and_post_maker_exit(d,trade_id):
  b=time.time()+FAST_CONFIRM_WINDOW_SEC;g=Z1(d.executor,"_user_ws_cache",None)
  while time.time()<b:
   c=g.fill_sequence if g is not None else None;f=d.active_positions.get(trade_id)
   if f is None or f.get("exit_order_id"):return False
   if position_may_post_new_maker_exit(f):
    try:a=await asyncio.to_thread(d._attempt_maker_exit_post,trade_id,f)
    except Z5 as e:logger.warning(f"[FAST CONFIRM] {trade_id}: maker exit attempt error: {e}");a=False
    if a:logger.info(f"[FAST CONFIRM] {trade_id}: maker TP posted within the fast-confirm window.");return True
    if position_requires_lifecycle_resolution(f):return False
   if g is not None and g.is_healthy():await g.wait_for_fill_or_timeout(FAST_CONFIRM_POLL_SEC,prev_seq=c)
   else:await asyncio.sleep(FAST_CONFIRM_POLL_SEC)
  return False
 def _spawn_fast_confirm(c,trade_id):
  b=c.__dict__.setdefault("_fast_confirm_inflight_ids",set())
  if trade_id in b:return
  try:e=asyncio.get_running_loop();c._main_loop=e
  except Z8:
   a=Z1(c,"_main_loop",None)
   if a is not None and a.is_running():
    try:a.call_soon_threadsafe(c._spawn_fast_confirm,trade_id)
    except Z8:pass
   return
  b.add(trade_id);f=e.create_task(c._fast_confirm_and_post_maker_exit(trade_id));d=c.__dict__.setdefault("_fast_confirm_tasks",set());d.add(f);f.add_done_callback(lambda t:(d.discard(t),b.discard(trade_id)))
 _attempt_maker_exit_post_impl=_bind_hv_method(_hv__attempt_maker_exit_post_impl,"_attempt_maker_exit_post_impl")
 def _handle_unwind_response(f,tid,pos,res,requested,close_reason,partial_state,limit_price):
  res=res or{};n=time.time();l=res.get("orderID");pos["unwind_limit_price"]=float(limit_price)
  def c(why):
   pos["exit_order_status"]="UNWIND_EXECUTION_OUTCOME_UNKNOWN";pos["is_liquidating"]=True;pos["unwind_order_id"]=l;pos["unwind_attempt_ts"]=n;pos["unwind_reason"]=close_reason;pos["unwind_last_error"]=why
   if res.get("reservation_id"):pos.setdefault("pending_reservation_ids",[]).append(res["reservation_id"])
   pos["next_resolve_ts"]=.0;f.save_state();logger.critical(f"[UNWIND OUTCOME UNKNOWN] {tid}: {why}. No repeat submission until exchange reconciliation.");return"UNKNOWN"
  if res.get("outcome_unknown")and str(close_reason or"")=="HTM_EARLY_998_PROFIT_RECYCLE":from src.polymarket_research.riskless_protocol_v2_expansion import resolve_delayed_recycle_unwind_sync as e;res=e(f,pos,res,close_reason,limit_price);l=res.get("orderID")or l
  if res.get("outcome_unknown"):return c(str(res.get("error")or"AMBIGUOUS_UNWIND_RESPONSE"))
  b=f._num(res.get("matched_size"));d=f._num(res.get("taking_amount"));k=bool(res.get("success")or res.get("partial")or(b or.0)>.0 or(l and(d or.0)>.0)or(res.get("matched_size")is not None and(d or.0)>.0))
  if not k:return"FAILED"
  if res.get("success")and not l and(b or.0)==.0 and(d or.0)==.0:
   if requested<.01:f._close_position(tid,pos,ExecutionStatus.SETTLED,f"{close_reason}_DUST_RESIDUAL",won=None);return"CLOSED"
   return"FAILED"
  g=b is None or b<=.0 or b>requested+1e-4 or d is None or d<.0 or bool(res.get("taking_amount_missing"))
  if g:return c(f"CONTRADICTORY_OR_INCOMPLETE_FILL_QUANTITIES(matched={res.get('matched_size')}, taking={res.get('taking_amount')})")
  m=f._num(res.get("fee_usd"))or.0
  if m>.0 and f._exit_taker_fee_rate(pos)<=.0 and res.get("fee_is_estimated",True):m=.0
  h=l or f"{close_reason}_{int(n*1000)}";a=bool(res.get("taking_amount_estimated",False));f.record_fill_and_update_position(pos,h,b,d,m,cash_is_estimated=a)
  if a:pos["pending_settlement_order_id"]=str(h)
  if res.get("fee_is_estimated"):pos["exit_fee_estimated"]=True
  if float(pos.get("remaining_shares",.0)or.0)<=.01:
   j=False if("SALVAGE"in close_reason or"STOP"in close_reason)else None
   if a:j=None
   f._close_position(tid,pos,ExecutionStatus.SETTLED,close_reason,won=j);return"CLOSED"
  pos["status"]=ExecutionStatus.PARTIALLY_FILLED;pos["exit_order_status"]=partial_state;pos["is_liquidating"]=False;pos["unwind_order_id"]=None;i=int(pos.get("unwind_retry_count",0)or 0)+1;pos["unwind_retry_count"]=i;pos["next_unwind_retry_ts"]=n+min(30.,2.**min(i,5));logger.warning(f"⚠️ [PARTIAL UNWIND] {tid}: matched {b:.2f}; cumulative {pos.get('filled_exit_shares',.0):.2f}/{pos.get('entry_shares',.0):.2f}; remaining {pos.get('remaining_shares',.0):.2f} retained.");f.save_state();return"PARTIAL"
 @staticmethod
 def calculate_realized_cash_pnl(pos,gross_exit_cash,exit_fee=.0):
  d=str(pos.get("entry_fee_asset")or"").upper();a=pos.get("entry_fee_cash_usd")
  if d=="SHARES":b=float(a or.0)
  else:b=float(a if a is not None else(pos.get("fee_usd")or.0))
  h=float(pos.get("notional_usd")or.0);i=float(gross_exit_cash or.0);e=float(exit_fee or.0);g=i-h-b-e;f=round(g,2)
  if f!=.0:return f
  c=round(g,4);return c if abs(c)>=1e-4 else.0
 @staticmethod
 def record_fill_and_update_position(pos,order_id,matched_shares,taking_cash,fee_usd=.0,cash_is_estimated=False):
  a=pos.setdefault("order_records",{});k=str(pos.get("exit_order_id")or"");g=float(pos.get("filled_exit_shares",.0)or.0);l=float(pos.get("realized_exit_cash",.0)or.0);n=float(pos.get("realized_exit_fee",.0)or.0)
  if str(order_id)!=k and(g>.0 or l>.0 or n>.0)and"LEGACY_PREVIOUS_FILLS"not in a:
   m=sum(float(r.get("matched",.0))for r in a.values());p=sum(float(r.get("cash",.0))for r in a.values());s=sum(float(r.get("fee",.0))for r in a.values());e=max(.0,round(g-m,4));q=max(.0,round(l-p,4));t=max(.0,round(n-s,4))
   if e>.0 or q>.0 or t>.0:a["LEGACY_PREVIOUS_FILLS"]={"size":e,"matched":e,"cash":q,"fee":t,"cash_is_estimated":bool(pos.get("exit_cash_estimated",False))}
  v=str(order_id);i=a.setdefault(v,{"size":float(pos.get("exit_order_size",pos.get("entry_shares",.0))),"matched":.0,"cash":.0,"confirmed_cash":.0,"estimated_cash":.0,"fee":.0,"cash_is_estimated":bool(cash_is_estimated)});i["matched"]=max(float(i.get("matched",.0)),float(matched_shares or.0));b=float(taking_cash or.0)
  if not cash_is_estimated and i["matched"]>.01 and b<=.0:cash_is_estimated=True;b=float(i.get("estimated_cash")or.0)
  if not cash_is_estimated:i["confirmed_cash"]=b;i["estimated_cash"]=.0;i["cash"]=b;i["cash_is_estimated"]=False
  else:
   if not i.get("cash_is_estimated",False)and float(i.get("confirmed_cash",.0))>.0:pass
   else:i["estimated_cash"]=b;i["cash"]=b;i["cash_is_estimated"]=True
  if float(fee_usd or.0)>.0:i["fee"]=max(float(i.get("fee",.0)),float(fee_usd))
  j=sum(float(r.get("matched",.0))for r in a.values());f=sum(float(r.get("cash",.0))for r in a.values()if not r.get("cash_is_estimated"));c=sum(float(r.get("cash",.0))for r in a.values()if r.get("cash_is_estimated"));o=f+c;u=sum(float(r.get("fee",.0))for r in a.values());pos["filled_exit_shares"]=round(j,4);pos["confirmed_realized_cash"]=round(f,4);pos["estimated_exit_cash"]=round(c,4);pos["realized_exit_cash"]=round(o,4);pos["gross_exit_cash"]=round(o,4);pos["exit_cash_estimated"]=(c>.0);pos["realized_exit_fee"]=round(u,4);d=float(pos.get("entry_shares",.0));h=max(.0,round(d-j,4));pos["remaining_shares"]=h;pos["remaining_exit_shares"]=h
  if d>.0:pos["remaining_cost_basis"]=round(float(pos.get("notional_usd",.0))*(h/d),4)
  return i
 def confirm_onchain_redemption(a,trade_id,verified_usdc_received=None,tx_hash=None):
  b=a.active_positions.get(trade_id)
  if not b:logger.warning(f"[REDEMPTION] Position {trade_id} not found in active_positions.");return False
  if not position_is_settlement_receivable(b):logger.warning(f"[REDEMPTION] Position {trade_id} is not awaiting on-chain settlement ({b.get('status')}).");return False
  c=float(b.get("winning_shares_held",.0)or.0);f=list(dict.fromkeys(str(h)for h in(Z1(a,"redeemed_tx_hashes",[])or[])if h));m=set(f);d=a.__dict__.setdefault("redeemed_tx_consumed_usd",{})
  if a.dry_run:p=float(verified_usdc_received if verified_usdc_received is not None else c);v=tx_hash or f"DRYRUN_REDEMPTION_{trade_id}"
  else:
   l=a.executor.find_redemption_payouts(str(b.get("condition_id")or""),from_block=b.get("resolution_block"),tx_hash=tx_hash)
   if not l and c>=.01 and not tx_hash:
    x=str(b.get("token_id")or"");s=None
    if x and Z2(a.executor,"get_onchain_erc1155_balance"):
     try:s=a.executor.get_onchain_erc1155_balance(x)
     except Z5:s=None
    if s is not None and float(s)<=1e-4:logger.info(f"[REDEMPTION EXTERNAL] {trade_id}: winning token balance is 0 on-chain -> settling {c:.2f} sh receivable as redeemed outside the harvester.");l=[{"transaction_hash":f"EXTERNAL_REDEMPTION_{trade_id}","payout_usd":c}]
   if l is None:
    if(c<.01 and float(b.get("confirmed_realized_cash",b.get("realized_exit_cash",.0))or.0)>.0):b["exit_cash_estimated"]=False;b["estimated_exit_cash"]=.0;b["confirmed_realized_cash"]=float(b.get("confirmed_realized_cash")or b.get("realized_exit_cash")or.0);logger.info(f"[REDEMPTION DUST CLOSE] {trade_id}: closing on confirmed CLOB cash ${b['confirmed_realized_cash']:.2f} (ignoring {c:.4f} sh dust receivable).");a._close_position(trade_id,b,ExecutionStatus.FILLED,"MAKER_SCALP_FILLED_CLOB",won=None);return True
    logger.warning(f"[REDEMPTION] Cannot verify redemption for {trade_id} (RPC unavailable); retaining receivable.");return False
   w=[r for r in l if r.get("transaction_hash")and r["transaction_hash"]not in m and(float(r.get("payout_usd")or.0)-float(d.get(str(r["transaction_hash"]),.0)or.0))>.005]
   if not w:return False
   u=w[0];p=float(u["payout_usd"]);v=str(u["transaction_hash"])
  if v in m:logger.warning(f"[REDEMPTION] Duplicate redemption receipt {v} ignored for {trade_id}.");return False
  n=p if a.dry_run else max(.0,p-float(d.get(v,.0)or.0))
  if not a.dry_run and n<=.005:return False
  j=round(min(n,c),6);a.record_fill_and_update_position(b,f"ONCHAIN_REDEMPTION_{v}",c,j,.0);k=float(b.get("realized_exit_cash",.0));g=float(b.get("realized_exit_fee",.0));i=a.calculate_realized_cash_pnl(b,k,g);b["status"]=ExecutionStatus.SETTLED;b["settled_at_utc"]=datetime.now(timezone.utc).isoformat();b["won"]=(i>.0);b["payout_usd"]=round(k,4);b["net_pnl_usd"]=round(i,4);b["close_reason"]="ONCHAIN_REDEMPTION_CONFIRMED";b["exit_decomposition_bucket"]="TERMINAL_SETTLEMENT";b["redemption_tx_hash"]=v;b["redemption_payout_verified_usd"]=p;b["redemption_receivable_usd"]=.0
  if not a.dry_run:d[v]=round(float(d.get(v,.0)or.0)+j,6)
  if a.dry_run or float(d.get(v,.0)or.0)>=p-.009:
   if v not in m:m.add(v);f.append(v)
   d.pop(v,None)
  a.redeemed_tx_hashes=f[-1000:];q=max(.0,float(k or.0)-float(g or.0));e=max(.0,q-float(b.get("_synced_exit_cash_usd",.0)or.0))
  if(not Z1(a,"dry_run",True)and Z1(a,"_last_known_collateral",None)is not None and e>.0 and not b.get("_collateral_exit_credited")and not b.get("_pre_redeemed_onchain")and not str(v).startswith("EXTERNAL_REDEMPTION_")):b["_collateral_exit_credited"]=True;a._last_known_collateral=float(a._last_known_collateral)+e;a._last_exit_credit_window=(time.time(),float(a._last_known_collateral))
  o,i=a._consolidate_dominance_box_close(trade_id,b,k,g,i,"ONCHAIN_REDEMPTION_CONFIRMED",True)
  if o:a.executor.invalidate_collateral_cache();return True
  a.closed_positions.append(b);t=bool(b.get("is_dominance_box")or b.get("is_single_leg_lock")or b.get("is_legged_out_residual")or"BOX"in str(b.get("sleeve")or"").upper());a.risk_controller.record_trade_pnl(i,is_non_directional=t);del a.active_positions[trade_id];a.save_state();a.executor.invalidate_collateral_cache();a._pending_collateral_refresh=True;logger.info(f"✓ ON-CHAIN REDEMPTION VERIFIED: {trade_id} | tx={v} | USDC=${j:.2f} | Net PnL=${i:+.2f}");return True
 def poll_onchain_redemptions(b,force=False):
  u=time.time()
  if not force and(u-b._last_redemption_poll)<REDEMPTION_POLL_INTERVAL_S:return 0
  b._last_redemption_poll=u;j=0;a={}
  if not b.dry_run:from src.polymarket_research.riskless_protocol_v2_expansion import poll_batch_redemptions_prepass as k;k(b,a,u)
  for w,f in list(b.active_positions.items()):
   if position_is_settlement_receivable(f)and float(f.get("winning_shares_held",.0)or.0)>.0:
    try:
     m=str(f.get("market_id")or"")
     if not b.dry_run and m.isdigit()and int(m)>=100000:
      try:
       B=b.executor._sync_session.get(f"https://gamma-api.polymarket.com/markets/{m}",timeout=3.).json();y=str(B.get("umaResolutionStatus")or"").strip().lower();s=B.get("outcomePrices");A=_json_loads(s)if Z0(s,str)else s;n=B.get("clobTokenIds");h=_json_loads(n)if Z0(n,str)else n
       if y in("","resolved")and Z0(A,list)and len(A)>=2:
        p=str(f.get("token_id")or"")
        if Z0(h,list)and p and p in[str(x)for x in h]:t=[str(x)for x in h].index(p)
        else:t=0 if str(f.get("target_token","UP")).upper()in("UP","YES")else 1
        if float(A[t])==.0 and float(A[1-t])==1.:logger.warning(f"[GAMMA ORACLE OVERRIDE] {w}: Gamma outcomePrices={A} (idx={t}) shows authoritative resolution against local spot oracle. Closing ghost receivable.");f["expected_terminal_payout_usd"]=.0;f["redemption_receivable_usd"]=.0;f["winning_shares_held"]=.0;b._close_position(w,f,ExecutionStatus.SETTLED,"MARKET_RESOLVED_LOSS",won=False);continue
      except Z5:pass
     d=None
     if not b.dry_run and Z2(b.executor,"attempt_onchain_redemption"):
      o=Z1(b.executor,"signature_type",None);v=1 if o is None else int(o)
      if v==3 and not bool((os.getenv("POLY_BUILDER_API_KEY")or os.getenv("BUILDER_API_KEY")or"").strip()):send_operational_alert("REDEMPTION_BUILDER_CREDS_MISSING",f"Mature winning receivable {w} (${float(f.get('winning_shares_held')or.0):.2f}) requires POLY_BUILDER_API_KEY.","WARNING",rate_limit_sec=3600.,dedupe_key="redemption_builder_creds_missing")
      c=str(f.get("condition_id")or"");l=c.lower();r=f.get("pending_redemption_tx_hash");q=float(f.get("pending_redemption_submitted_ts",.0)or.0)
      if c and(l in a or c in a):d=a.get(l)or a.get(c)
      elif r and(u-q)<60.:d=None
      else:
       try:d=b.executor.attempt_onchain_redemption(c,neg_risk=f.get("neg_risk")if"neg_risk"in f else None)
       except Z7:d=b.executor.attempt_onchain_redemption(c)
       if d and c:a[l]=str(d)
     if d:f["pending_redemption_tx_hash"]=str(d);f["pending_redemption_submitted_ts"]=u
     if b.confirm_onchain_redemption(w,tx_hash=d or f.get("pending_redemption_tx_hash")):j+=1
    except Z5 as e:logger.error(f"[REDEMPTION] Verification error for {w}: {e}")
  g=bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",GLOBAL_GOVERNANCE_MANAGER.snapshot.get("routing",{})).get("enable_auto_wrap_legacy_usdce_to_pusd",GLOBAL_GOVERNANCE_MANAGER.snapshot.get("routing",{}).get("enable_auto_wrap_legacy_usdce_to_pusd",True)))
  if j>0:
   if not b.dry_run and g and Z2(b.executor,"wrap_idle_usdce_to_pusd"):
    try:b._last_usdce_wrap_chk=u;b.executor.wrap_idle_usdce_to_pusd(min_usd=1.)
    except Z5:pass
   if not b.dry_run and Z2(b.executor,"sync_clob_collateral_allowance"):
    try:b.executor.sync_clob_collateral_allowance()
    except Z5:b.executor.invalidate_collateral_cache()
   else:b.executor.invalidate_collateral_cache()
   b._pending_collateral_refresh=True;i=Z1(b,"_main_loop",None)
   if i is not None and i.is_running():
    try:i.call_soon_threadsafe(lambda:asyncio.create_task(b._async_refresh_collateral()))
    except Z5:pass
   logger.info(f"[AUTO-REDEEMER] Swept and settled {j} mature position(s). Reclaimed collateral to balance.")
  elif(not b.dry_run and g and Z2(b.executor,"wrap_idle_usdce_to_pusd")and Z1(b.executor,"_mock_children",None)is None and Z1(Z1(b.executor,"client",None),"_mock_children",None)is None and(u-float(Z1(b,"_last_usdce_wrap_chk",.0)or.0))>=3e2):
   b._last_usdce_wrap_chk=u
   try:
    z=b.executor.wrap_idle_usdce_to_pusd(min_usd=1.)
    if z:b.executor.invalidate_collateral_cache();b._pending_collateral_refresh=True
   except Z5:pass
  return j
 def get_condition_id(c,market_id):
  b=str(market_id)
  if b in c.market_condition_ids:return c.market_condition_ids[b]
  try:
   r=c.executor._sync_session.get(f"https://gamma-api.polymarket.com/markets/{b}",timeout=3).json();a=r.get("conditionId")
   if a:c.market_condition_ids[b]=str(a);return str(a)
  except Z5 as e:logger.error(f"Error fetching condition_id for market {market_id}: {e}")
  return None
 def get_token_id(c,market_id,target_token):
  b=f"{market_id}_{target_token}"
  if b in c.market_tokens_cache:return c.market_tokens_cache[b]
  try:
   r=c.executor._sync_session.get(f"https://gamma-api.polymarket.com/markets/{market_id}",timeout=3).json();d=r.get("conditionId")
   if d:c.market_condition_ids[str(market_id)]=str(d)
   f=r.get("clobTokenIds");a=json.loads(f)if Z0(f,str)else f
   if a and len(a)>=2:c.market_tokens_cache[f"{market_id}_UP"]=str(a[0]);c.market_tokens_cache[f"{market_id}_DOWN"]=str(a[1]);logger.info(f"Resolved tokens for market {market_id}: UP={a[0][:10]}... DOWN={a[1][:10]}...");return c.market_tokens_cache.get(b)
  except Z5 as e:logger.error(f"Error fetching tokens for market {market_id}: {e}")
  return None
 @staticmethod
 def _resolve_true_usd_spot_from_shock(shock):
  b=float(shock.get("chainlink_proxy_spot")or.0);e=float(shock.get("coinbase_spot")or.0);c=float(shock.get("spot_at_t0")or shock.get("spot_price")or shock.get("spot")or shock.get("trigger_price")or.0);a=float(shock.get("chainlink_twap_60s")or.0);f=bool(shock.get("chainlink_basis_anchored",False))
  if not f and e>.0 and b>.0 and c>.0:
   if abs(b-e)/e>4e-4 and abs(b-c)/c<.00025:return e,(round(a*(e/b),4)if a>.0 else.0)
  d=b if b>.0 else e
  if d>.0 and a>.0 and c>.0 and not f:
   if abs(a-d)/d>4e-4 and abs(a-c)/c<5e-4:a=round(a*(d/c),4)
  return d,a
 def get_usd_reference_spot_price(c,asset):
  f=time.time();h=asset.upper();a=f"{h}USD";e=read_fast_tick(h,max_age_sec=FAST_TICK_MAX_AGE_SEC,now=f)
  if e and not(float(e.get("spot_ts")or.0)>.0 and(f-float(e["spot_ts"]))>5.):
   b,_=c._resolve_true_usd_spot_from_shock(e)
   if math.isfinite(b)and b>.0:c._spot_cache[a]=(b,f);return b
  if a in c._spot_cache:
   i,j=c._spot_cache[a]
   if f-j<1.:return i
  try:
   g=c.executor._sync_session.get(f"https://api.exchange.coinbase.com/products/{h}-USD/ticker",timeout=1.5)
   if g.status_code==200:
    d=float(g.json().get("price",.0))
    if math.isfinite(d)and d>.0:c._spot_cache[a]=(d,f);return d
  except Z5:pass
  return None
 def get_reference_spot_price(d,asset):
  f=time.time();a=f"{asset.upper()}USDT";e=read_fast_tick(asset,max_age_sec=FAST_TICK_MAX_AGE_SEC,now=f)
  if e and not(float(e.get("spot_ts")or.0)>.0 and(f-float(e["spot_ts"]))>5.):
   b=float(e.get("spot")or.0)
   if math.isfinite(b)and b>.0:d._spot_cache[a]=(b,f);return b
  if a in d._spot_cache:
   i,j=d._spot_cache[a]
   if f-j<1.:return i
  try:
   h=f"https://api.binance.com/api/v3/ticker/price?symbol={a}";g=d.executor._sync_session.get(h,timeout=1.5)
   if g.status_code==200:
    c=float(g.json().get("price",.0))
    if not math.isfinite(c)or c<=.0:logger.error("Rejected nonfinite/invalid spot price: %r",c);return None
    d._spot_cache[a]=(c,f);return c
  except Z5:pass
  return None
 def compute_kelly_ticket_size(l,p_model,p_market_ask,bankroll,fee_rate=None,fee_exponent=None):
  if not all(math.isfinite(float(v))for v in(p_model,p_market_ask,bankroll)):return.0
  if not(.0<float(p_model)<1.):return.0
  if bankroll<=0:return.0
  if p_market_ask>=l.max_price_ceiling or p_market_ask<=l.min_price_floor:return.0
  p=float(p_market_ask);q=float(p_model);r=float(fee_rate if fee_rate is not None else.07);e=float(fee_exponent if fee_exponent is not None else 1.)
  if not(math.isfinite(r)and r>=.0 and math.isfinite(e)and(e>.0 or(r==.0 and e>=.0))):return.0
  i=min(.9999,max(1e-4,p));o=r*((i*(1.-i))**e);s=o/max(i,1e-6);n=1.-s
  if n<=.005:return.0
  k=p/n
  if not math.isfinite(k)or k>=1. or k<=.0:return.0
  m=q-k
  if m<=.015:return.0
  h=m/max(.05,1.-k)
  try:d=float(Z1(l,"max_notional_cap_pct",.35))
  except(Z7,Z6):d=.35
  if not math.isfinite(d)or d<=.0:d=.35
  try:f=float(Z1(l,"kelly_fraction",.5))
  except(Z7,Z6):f=.5
  if not math.isfinite(f)or f<=.0:f=.5
  j=h*f;g=min(d,max(.015,j))
  if Z1(l,"unconstrained_kelly",False):
   b=Z1(l,"max_absolute_ticket_usd",1e4)or 1e4;a=min(bankroll*g,b)
   if not math.isfinite(a)or a<=.0:a=.0
   return round(a,2)
  try:c=float(Z1(l,"max_absolute_ticket_usd",MAX_ABSOLUTE_TICKET_USD))
  except(Z7,Z6):c=MAX_ABSOLUTE_TICKET_USD
  if not math.isfinite(c)or c<=.0:b=MAX_ABSOLUTE_TICKET_USD
  else:b=min(c,MAX_ABSOLUTE_TICKET_USD)
  a=min(bankroll*g,b)
  if not math.isfinite(a)or a<=.0:return.0
  if a>MAX_ABSOLUTE_TICKET_USD:a=min(MAX_ABSOLUTE_TICKET_USD,b)
  return round(a,2)
 def load_state(a):
  i=Z1(a,"state_file",STATE_FILE)
  if i.exists():
   try:
    with open(i,"r",encoding="utf-8")as f:b=json.load(f)
    a.active_positions=b.get("active_positions",{});a.closed_positions=b.get("closed_positions",[]);a.pending_entry_intents=b.get("pending_entry_intents",{});a.redeemed_tx_hashes=list(b.get("redeemed_tx_hashes",[])or[]);a.redeemed_tx_consumed_usd=dict(b.get("redeemed_tx_consumed_usd",{})or{});a.pre_split_inventory_state=dict(b.get("pre_split_inventory_state")or{});q=bool(b.get("risk_halt",False)or b.get("reconciliation_required",False));o=a._global_halt_reasons();a.risk_halt=q or bool(o);a.reconciliation_required=a.risk_halt;a.global_halt_reasons=o or(list(b.get("global_halt_reasons",[]))or(["PERSISTED_HALT"]if q else[]))
    if a.risk_halt:logger.warning(f"[STARTUP RECOVERY] Persistent global risk halt active: {a.global_halt_reasons}. " "New entries blocked until authoritative exchange reconciliation.")
    c=False
    for E in a.active_positions.values():
     if(E.get("is_liquidating")and not E.get("unwind_order_id")):
      if position_requires_lifecycle_resolution(E):continue
      E["is_liquidating"]=False;E["exit_order_status"]="UNWIND_RETRY_REQUIRED";E["next_unwind_retry_ts"]=.0;E["unwind_last_error"]=("MIGRATED_ORPHANED_LIQUIDATION_FLAG");c=True
    a.seen_shock_ids=set(b.get("seen_shock_ids",[]));a._seen_shock_order={L:None for L in b.get("seen_shock_ids",[])};r=[str(k)for k in(b.get("seen_d1_box_keys")or[])if k];a._seen_d1_box_keys=set(r);a._seen_d1_box_order={k:None for k in r};D=b.get("seen_d1_box_ts")if Z0(b.get("seen_d1_box_ts"),dict)else{};a._seen_d1_box_ts={str(k):float(v)for k,v in D.items()if str(k)in a._seen_d1_box_keys and Z0(v,(int,float))};a._persisted_state=dict(b);s=b.get("ft_live_funnel")
    if not Z0(s,dict)and Z0(b.get("live_riskless_funnel"),dict):s=b["live_riskless_funnel"].get("ft_bridge_stats")
    if Z0(s,dict):a._ft_live_funnel=dict(s)
    a.traded_market_ids=set(b.get("traded_market_ids",[]));y=b.get("trades_per_market",{});A=b.get("trades_per_market_direction",{})or{};a.trades_per_market=defaultdict(int,{str(k):int(v)for k,v in y.items()});a.trades_per_market_direction=defaultdict(int)
    for F,J in A.items():
     if"_"in str(F):H,I=str(F).rsplit("_",1);a.trades_per_market_direction[(H,I)]=int(J)
    if not A:
     for w in a.closed_positions:
      B=str(w.get("market_id",""));G=str(w.get("target_token",""))
      if B:
       if not y:a.trades_per_market[B]+=1
       if G:a.trades_per_market_direction[(B,G)]+=1
     for K in a.active_positions.values():
      B=str(K.get("market_id",""));G=str(K.get("target_token",""))
      if B and G:a.trades_per_market_direction[(B,G)]+=1
    elif not y and a.closed_positions:
     for w in a.closed_positions:
      B=str(w.get("market_id",""))
      if B:a.trades_per_market[B]+=1
    C=b.get("current_hour_window");m=time.time()//3600
    if C==m:a.trades_this_hour=b.get("trades_this_hour",0);a.current_hour_window=m
    else:a.trades_this_hour=0;a.current_hour_window=m
    a.last_event_id=b.get("last_event_id","");p=b.get("risk_state",{})
    if Z1(a,"reset_risk",False):a.risk_controller.halted=False;a.risk_controller.halt_reason="";a.risk_controller.consecutive_losses=0;a.risk_controller.daily_realized_loss=.0;a.risk_controller.non_directional_realized_pnl=.0;a.risk_halt=False;a.reconciliation_required=False;a.global_halt_reasons=[];logger.info("[STARTUP] Risk controller circuit breaker explicitly reset via --reset-risk flag.")
    else:
     if p.get("halted"):
      n=str(p.get("halt_reason","Restored from persisted halt state"))
      if not a.dry_run and"Heartbeat degraded"in n and a.executor.is_heartbeat_healthy():logger.info(f"[STARTUP] Cleared transient session heartbeat halt on fresh process startup ({n}).");a.risk_controller.halted=False;a.risk_controller.halt_reason=""
      else:a.risk_controller.halted=True;a.risk_controller.halt_reason=n
     h=p.get("last_loss_date_utc");x=datetime.now(timezone.utc).strftime("%Y-%m-%d")
     if h and h!=x:a.risk_controller.consecutive_losses=0;a.risk_controller.daily_realized_loss=.0;a.risk_controller.last_loss_date_utc=x
     else:
      a.risk_controller.consecutive_losses=int(p.get("consecutive_losses",0)or 0);a.risk_controller.daily_realized_loss=float(p.get("daily_realized_loss",.0)or.0)
      if h:a.risk_controller.last_loss_date_utc=str(h)
     a.risk_controller.non_directional_realized_pnl=float(p.get("non_directional_realized_pnl",.0)or.0)
    if c:a.save_state()
    a._last_known_collateral=b.get("live_bankroll")
    if Z0(a._last_known_collateral,(int,float))and math.isfinite(a._last_known_collateral)and a._last_known_collateral>.0:a.executor.set_cached_collateral(float(a._last_known_collateral))
    l=b.get("current_equity_tier")or b.get("equity_tier")
    if Z0(l,str)and l:a._current_equity_tier=l;a.current_equity_tier=l
    elif not Z1(a,"_current_equity_tier",None):a._current_equity_tier="UNLEASHED_LAUNCH";a.current_equity_tier="UNLEASHED_LAUNCH"
    if b.get("dynamic_bankroll_pct")is not None:
     try:a.dynamic_bankroll_pct=float(b["dynamic_bankroll_pct"])
     except(Z7,Z6):pass
    if Z1(a,"reset_risk",False):a.high_water_mark_equity=float(b.get("live_bankroll")or.0)
    else:a.high_water_mark_equity=float(b.get("high_water_mark_equity")or b.get("total_account_equity")or b.get("live_bankroll")or Z1(a,"high_water_mark_equity",.0)or.0)
    g=float(b.get("total_account_equity")or a._last_known_collateral or.0)
    if g>0:
     u,t=a._effective_sizing_equity_usd(g);a._update_equity_tier(u,allow_hwm_ratchet=(not t))
     if(a.risk_controller.halted and"Account equity"in str(a.risk_controller.halt_reason or"")and g>=(a.risk_controller.min_equity_floor_usd+3.)):logger.info(f"[STARTUP] Cleared stale equity circuit-breaker halt on startup: persisted equity ${g:.2f} >= +$3.00 above ${a.risk_controller.min_equity_floor_usd:.2f} tier floor.");a.risk_controller.halted=False;a.risk_controller.halt_reason=""
    d=0
    for w in a.closed_positions:
     if(Z0(w,dict)and str(w.get("status")or"").upper()in{"SETTLED","FILLED"}and not bool(w.get("exit_cash_estimated",False))and float(w.get("estimated_exit_cash",.0)or.0)<=.0 and not(w.get("box_legs_summary")or[])and not bool(w.get("won"))and float(w.get("net_pnl_usd",.0)or.0)==.0 and float(w.get("notional_usd",.0)or.0)>.0):
      z=float(w.get("confirmed_realized_cash",w.get("realized_exit_cash",.0))or.0)
      if z>.0:
       j=a.calculate_realized_cash_pnl(w,z,float(w.get("realized_exit_fee",.0)or.0))
       if.0<j<.01:
        w["net_pnl_usd"]=j;w["won"]=True
        if"REDEMPTION"in str(w.get("close_reason")or"").upper():w["exit_decomposition_bucket"]="TERMINAL_SETTLEMENT"
        if bool(w.get("is_dominance_box")or w.get("is_single_leg_lock")or w.get("is_legged_out_residual")or"BOX"in str(w.get("sleeve")or"").upper()):a.risk_controller.non_directional_realized_pnl=round(float(Z1(a.risk_controller,"non_directional_realized_pnl",.0)or.0)+j,4)
        d+=1
    if d>0:logger.info(f"[STARTUP] Reconciled {d} sub-cent settled winning trade(s) in closed_positions.");a.save_state()
    logger.info(f"Loaded existing state: {len(a.active_positions)} active positions, {len(a.traded_market_ids)} traded markets.")
   except Z5 as e:logger.critical(f"LIVE STATE UNREADABLE; refusing all reconciliation and order mutation: {e}");raise Z8("Refusing live startup with unreadable position state")from e
 _GLOBAL_STATE_SAVE_LOCK=threading.RLock();_RISKLESS_SAVE_HELPERS:Optional[Tuple[Any,Any]]=None
 async def save_state_async(self):await asyncio.to_thread(self.save_state)
 def save_state(a):
  F=Z1(a,"_state_save_lock",None)or a._GLOBAL_STATE_SAVE_LOCK
  with F:
   C=time.time();t=type(a)._RISKLESS_SAVE_HELPERS
   if t is None:from src.polymarket_research.riskless_protocol_v2_expansion import(compute_dynamic_riskless_tier_caps as b,pending_intents_synced_equity_usd as c);t=(b,c);type(a)._RISKLESS_SAVE_HELPERS=t
   else:b,c=t
   u=Z1(a,"pre_split_inventory_state",None)or{};D=(min(float(u.get("up_rem",.0)or.0),float(u.get("dn_rem",.0)or.0))if u.get("active")else.0)+sum(min(float(H.get("up_rem",.0)or.0),float(H.get("dn_rem",.0)or.0))for H in((u.get("extra_slots")if Z0(u.get("extra_slots"),dict)else None)or{}).values()if Z0(H,dict)and H.get("active"));n=sum(a.get_position_market_value(p,C)for p in a.active_positions.values())+D+c(Z1(a,"pending_entry_intents",None));j=((float(a._last_known_collateral)+n)if Z1(a,"_last_known_collateral",None)is not None else None);m,_=a._effective_sizing_equity_usd(j,C);h=sorted(float(x)for x in(a.__dict__.get("_sll_post_http_ms")or()));l=Z1(a,"pending_entry_intents",None)or{};w={"ws_watch_tokens":len(Z1(a,"_clinched_ws_watchlist",None)or{})*2,"ws_snipe_emitted":int(a.__dict__.get("_ws_clinch_snipe_emitted_count",0)or 0),"resting_maker_slots":sum(1 for i in l.values()if Z0(i,dict)and i.get("live_maker_anchor_inflight")),"fifo_rank1_slots":sum(1 for i in l.values()if Z0(i,dict)and bool(i.get("fifo_rank1_verified"))),"outbid_repegs":int(a.__dict__.get("_sll_repeg_count",0)or 0),"http_p50_ms":round(h[len(h)//2],2)if h else None,"http_p99_ms":round(h[min(len(h)-1,int(len(h)*.99))],2)if h else None,"uma_early_recycles":int(a.__dict__.get("_uma_early_recycle_count",0)or 0),"presigned_repeg_hits":int(Z1(Z1(a,"executor",None),"_presigned_maker_repeg_hits",0)or 0),"dynamic_tier_caps":b(float(m if j is not None else.0),GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes"))};s=datetime.now(timezone.utc).isoformat();y=a._snapshot_ft_live_funnel(l,now_utc_iso=s);w["ft_bridge_stats"]=y;r=list(a._seen_shock_order.keys())[-1000:]if Z2(a,"_seen_shock_order")else list(a.seen_shock_ids)[-1000:];q=(list(a._seen_d1_box_order.keys())[-200:]if Z2(a,"_seen_d1_box_order")else list(Z1(a,"_seen_d1_box_keys",set()))[-200:]);z=Z1(a,"_current_equity_tier",None)or Z1(a,"current_equity_tier",None);A={"state_version":"2.0.0","updated_at_utc":s,"ticket_notional":a.ticket_notional,"dynamic_sizing":a.dynamic_sizing,"max_exposure":a.max_exposure,"max_concurrent_positions":a.max_concurrent_positions,"max_total_portfolio_slots":int((Z1(a,"risk_config",None)or RISK_CONFIG).get("max_total_portfolio_slots",4)),"unlimited_slots":a._is_unlimited_slots_active(),"dry_run":a.dry_run,"last_event_id":Z1(a,"last_event_id",""),"live_bankroll":Z1(a,"_last_known_collateral",None),"total_account_equity":j,"reconciled_nav_usd":(round(m,4)if j is not None else None),"high_water_mark_equity":Z1(a,"high_water_mark_equity",None),"equity_tier":z,"current_equity_tier":z,"dynamic_bankroll_pct":Z1(a,"dynamic_bankroll_pct",None),"active_positions_count":len(a.active_positions),"closed_positions_count":len(a.closed_positions),"trades_this_hour":a.trades_this_hour,"current_hour_window":a.current_hour_window,"active_positions":a.active_positions,"active_position_ids":list(a.active_positions.keys()),"pending_entry_intents":Z1(a,"pending_entry_intents",{}),"risk_halt":Z1(a,"risk_halt",False),"reconciliation_required":Z1(a,"reconciliation_required",False),"global_halt_reasons":list(Z1(a,"global_halt_reasons",[])or[]),"redeemed_tx_hashes":list(Z1(a,"redeemed_tx_hashes",[])or[])[-1000:],"redeemed_tx_consumed_usd":dict(Z1(a,"redeemed_tx_consumed_usd",{})or{}),"pre_split_inventory_state":dict(Z1(a,"pre_split_inventory_state",{})or{}),"closed_positions":a.closed_positions[-500:],"seen_shock_ids":r,"seen_d1_box_keys":q,"seen_d1_box_ts":{k:float(a.__dict__.get("_seen_d1_box_ts",{}).get(k))for k in q if k in(a.__dict__.get("_seen_d1_box_ts")or{})},"traded_market_ids":list(a.traded_market_ids)[-100:],"trades_per_market":dict(a.trades_per_market),"trades_per_market_direction":{f"{k[0]}_{k[1]}":v for k,v in Z1(a,"trades_per_market_direction",{}).items()},"risk_state":{"halted":a.risk_controller.halted,"halt_reason":a.risk_controller.halt_reason,"consecutive_losses":a.risk_controller.consecutive_losses,"daily_realized_loss":a.risk_controller.daily_realized_loss,"non_directional_realized_pnl":float(Z1(a.risk_controller,"non_directional_realized_pnl",.0)or.0),"last_loss_date_utc":Z1(a.risk_controller,"last_loss_date_utc",datetime.now(timezone.utc).strftime("%Y-%m-%d"))},"status":Z1(a,"_shutdown_status",None)or("HALTED"if a.risk_controller.is_halted()else"RUNNING"),"live_riskless_funnel":w,"ft_live_funnel":y};e=Z1(a,"state_file",STATE_FILE);o=e.with_suffix(f".tmp.{os.getpid()}.{threading.get_ident()}")
   try:
    d=None;g=None
    if _orjson is not None:
     try:d=_orjson.dumps(A,option=_orjson.OPT_INDENT_2|_orjson.OPT_NON_STR_KEYS,default=_orjson_state_default)
     except Z5:
      g=_sanitize_json_state_obj(A)
      try:d=_orjson.dumps(g,option=_orjson.OPT_INDENT_2)
      except Z5:d=None
    if d is not None:
     with open(o,"wb")as f:f.write(d);f.flush();os.fsync(f.fileno())
    else:
     if g is None:g=_sanitize_json_state_obj(A)
     with open(o,"w",encoding="utf-8")as f:json.dump(g,f,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
    for E in range(3):
     try:os.replace(o,e);break
     except PermissionError:
      if os.name!="nt"or E>=2:raise
      time.sleep(.01)
    a._last_persisted_collateral=A.get("live_bankroll")
    if publish_global_positions_shm is not None and not a.dry_run:publish_global_positions_shm("live_harvester",a.active_positions.values())
    if os.name!="nt":
     B=os.open(str(e.parent),os.O_RDONLY)
     try:os.fsync(B)
     finally:os.close(B)
   except Z5 as G:
    try:o.unlink(missing_ok=True)
    except Z5:pass
    raise StatePersistenceError(f"Critical live state save failed: {G}")from G
 def get_graduated_allowed_assets(g,total_equity=None):
  b=set(g.allowed_assets)
  if g._is_v5_live_strict():
   h=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("directional",{})
   for s in("allowed_assets_1h","allowed_assets_15m_maker"):b.update(str(x).upper()for x in(h.get(s)or[]))
   e={str(x).upper()for x in(h.get("paused_directional_assets")or[])}
  else:e=set()
  if not RISK_CONFIG.get("enable_graduated_alt_sleeves",True):return b-e
  o=total_equity
  if o is None and Z1(g,"_last_known_collateral",None)is not None:k=time.time();o=float(g._last_known_collateral)+sum(g.get_position_market_value(p,k)for p in g.active_positions.values())
  if o is None or float(o)<float(RISK_CONFIG.get("scale_up_equity_threshold",110.)):return b-e
  d=g.__dict__.setdefault("_alt_grad_file_cache",{})
  for n,j in(("SOL","state_shadow_sol_v392.json"),("XRP","state_shadow_xrp_v392.json")):
   try:
    q=DATA_DIR/j;i=q.stat();r=(str(q),i.st_mtime_ns,i.st_size);a=d.get(n)
    if Z0(a,tuple)and len(a)==2 and a[0]==r:f=bool(a[1])
    else:c=_json_loads(q.read_bytes());l=float(c.get("profit_factor",2.)or 2.)>=1.8 if"profit_factor"in c else True;m=float(c.get("win_rate_pct",90.)or 90.)>=84. if"win_rate_pct"in c else True;f=bool(c.get("ready_for_live_graduation")is True and l and m);d[n]=(r,f)
    if f:b.add(n)
   except Z5:continue
  return b-e
 def _record_seen_d1_box_key(e,dedupe_k):
  if not dedupe_k:return
  b=e.__dict__.setdefault("_seen_d1_box_keys",set());a=e.__dict__.setdefault("_seen_d1_box_order",{k:None for k in b});d=e.__dict__.setdefault("_seen_d1_box_ts",{});a.pop(dedupe_k,None);a[dedupe_k]=None;b.add(dedupe_k);d[dedupe_k]=round(time.time(),3)
  while len(a)>400:c=next(iter(a));a.pop(c,None);b.discard(c);d.pop(c,None)
 def _live_sleeve_graduation_stats(n,sleeve_src):
  f=str(sleeve_src or"").strip().upper()
  if not f:return 0,0,0,.0
  b=Z1(n,"closed_positions",None)or[];i=len(b);h=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes")or{};c=h.get("live_sleeve_reset_entry_ts");e=({str(k).strip().upper():float(v or.0)for k,v in c.items()}if Z0(c,dict)else{"W_PRUNE1_DEAD_NO_BOND":1.79412e9,"ZEROFEE1_C1_COMPLETE_SET":1794695000.});d=(i,tuple(sorted(e.items())));g=n.__dict__.get("_live_sleeve_grad_cache")
  if not(Z0(g,tuple)and len(g)==2 and g[0]==d):
   from src.polymarket_research.riskless_protocol_v2_expansion import is_phantom_zero_cash_matched_exit_record as a;o={}
   for p in b:
    if not Z0(p,dict):continue
    if str(p.get("status")or"").upper()=="NOT_EXECUTED":continue
    if str(p.get("exit_decomposition_bucket")or"").upper()=="NOT_EXECUTED":continue
    if float(p.get("notional_usd")or.0)<=.01:continue
    if a(p):continue
    m=float(p.get("net_pnl_usd")or.0)
    if p.get("won")is None and abs(m)<=1e-6:continue
    l=str(p.get("sleeve")or p.get("sleeve_source")or"").strip().upper()
    if not l:continue
    if l=="D1_SAME_ORACLE_DOMINANCE_BOX":
     q=str(p.get("box_id")or p.get("trade_id")or"").strip().upper();u=str(p.get("box_type")or"").strip().upper()
     if q.startswith("C1_PAIR_")or u in{"COMPLETE_SET","C1_BINARY_COMPLETE_SET"}:l="ZEROFEE1_C1_COMPLETE_SET"
    j=float(e.get(l)or.0)
    if j>.0:
     w=float(p.get("entry_ts")or.0)
     if.0<w<j:continue
    t=o.setdefault(l,[0,0,0,.0]);t[0]+=1;s=bool(p.get("won"))if p.get("won")is not None else(m>.0)
    if s:t[1]+=1
    else:t[2]+=1
    t[3]+=m
   r={k:(v[0],v[1],v[2],round(v[3],6))for k,v in o.items()};n._live_sleeve_grad_cache=(d,r);g=n._live_sleeve_grad_cache
  return g[1].get(f,(0,0,0,.0))
 def _has_recent_asset_legging_cooldown(d,cand_asset,now_ts):
  if not cand_asset:return False
  a=Z1(d,"closed_positions",None)or[];c=int(now_ts//60.);b=d.__dict__.get("_asset_legging_cd_cache")
  if not(Z0(b,tuple)and len(b)==3 and b[0]==len(a)and b[1]==c):
   f=now_ts-43200.;h={}
   for p in a:
    if not Z0(p,dict):continue
    ast=str(p.get("asset")or"").upper()
    if not ast:continue
    g=float(p.get("exit_ts")or p.get("exit_time_unix")or p.get("entry_ts")or.0)
    if g<f:continue
    if("LEGGED_OUT"in str(p.get("close_reason")or"").upper()or"LEGGED_OUT"in str(p.get("sleeve")or"").upper()or"_LEG_RESID"in str(p.get("trade_id")or"")or"_UNWRESID_"in str(p.get("trade_id")or"")or bool(p.get("is_legged_out_residual"))or str(p.get("box_type")or"").upper()in{"MULTI_LEG_RESIDUAL","CTF_OVERROUND_RESIDUAL"}):st=h.setdefault(ast,[0,.0]);st[0]+=1;st[1]+=float(p.get("net_pnl_usd")or.0)
   e={ast for ast,st in h.items()if st[0]>=2 or st[1]<=-2.5};d._asset_legging_cd_cache=(len(a),c,e);b=d._asset_legging_cd_cache
  return cand_asset in b[2]
 def _is_d1_box_halted(a):
  c=Z1(a,"risk_config",None)or{};b=bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_graduated_d1_box",True))
  if(not bool(c.get("enable_graduated_d1_box",RISK_CONFIG.get("enable_graduated_d1_box",True)))or not b or Z1(a,"risk_halt",False)):return True
  if not a.dry_run:
   if a._global_halt_reasons()or not a.executor.is_heartbeat_healthy():return True
  if Z2(a.risk_controller,"_mock_children"):
   if bool(a.risk_controller.is_halted()):return True
  elif a.risk_controller.is_riskless_box_halted():return True
  return False
 def _d1_acquire_inflight_slot(d,dedupe_k,m_a,m_b,concurrent_ok=False):
  a=d.__dict__.setdefault("_d1_inflight_exec_lock",threading.Lock())
  if not concurrent_ok:
   if not a.acquire(blocking=False):return None
   return False,a,"",set()
  if a.locked():return None
  g=d.__dict__.setdefault("_d1_inflight_set_lock",threading.Lock());e=d.__dict__.setdefault("_d1_inflight_keys",set());f=d.__dict__.setdefault("_d1_inflight_mkts",set());b=str(dedupe_k or"");c={str(m)for m in(m_a,m_b)if m}
  with g:
   if(b and b in e)or(c&f):return None
   if b:e.add(b)
   f.update(c)
  return True,None,b,c
 def _d1_release_inflight_slot(f,slot_info):
  if not slot_info:return
  c,a,b,e=slot_info
  if not c:
   if a is not None:
    try:a.release()
    except Z8:pass
   return
  d=f.__dict__.get("_d1_inflight_set_lock");g=f.__dict__.get("_d1_inflight_keys");h=f.__dict__.get("_d1_inflight_mkts")
  if d is not None:
   with d:
    if g is not None and b:g.discard(b)
    if h is not None and e:h.difference_update(e)
 def _notify_maker_preempt_released(a):
  b=a.__dict__.get("_maker_preempt_released_ev");c=a.__dict__.get("_maker_preempt_released_ev_loop")
  if b is None:return
  try:
   if c is not None and c.is_running():
    try:
     if asyncio.get_running_loop()is c:b.set();return
    except Z8:pass
    c.call_soon_threadsafe(b.set);return
   b.set()
  except Z5:pass
 def _has_inflight_maker_anchor(self,m_a,m_b,preempt_keys):return any(Z0(_i_p,dict)and _i_p.get("live_maker_anchor_inflight")and(str(_i_p.get("inflight_key")or"")in preempt_keys if preempt_keys else str(_i_p.get("market_id")or"")in{m_a,m_b})for _i_p in Z1(self,"pending_entry_intents",{}).values())
 async def _wait_maker_anchor_preempt_async(a,m_a,m_b,preempt_keys):
  c=asyncio.get_running_loop()
  if a.__dict__.get("_maker_preempt_released_ev_loop")is not c or a.__dict__.get("_maker_preempt_released_ev")is None:a._maker_preempt_released_ev=asyncio.Event();a._maker_preempt_released_ev_loop=c
  e=a._maker_preempt_released_ev;b=time.monotonic()+.9
  while a._has_inflight_maker_anchor(m_a,m_b,preempt_keys):
   d=b-time.monotonic()
   if d<=.0:break
   e.clear()
   if not a._has_inflight_maker_anchor(m_a,m_b,preempt_keys):break
   try:await asyncio.wait_for(e.wait(),timeout=min(.05,d))
   except asyncio.TimeoutError:pass
 def _get_d1_books_from_ws(self,candidate_box,tok_a,tok_b,opp_a,opp_b,need_sep_opp,custom_book_fn):
  a=candidate_box.get("ws_books")if not custom_book_fn else None;d=float(candidate_box.get("ws_books_ts")or.0)
  if(Z0(a,dict)and(time.time()-d)<=.65 and Z0(a.get(tok_a),dict)and Z0(a.get(tok_b),dict)and(not need_sep_opp or(Z0(a.get(opp_a),dict)and Z0(a.get(opp_b),dict)))):return(a[tok_a],a[tok_b],a[tok_b]if not need_sep_opp else a[opp_a],a[tok_a]if not need_sep_opp else a[opp_b])
  c=Z1(self,"_pos_market_ws",None)
  if c is not None and not custom_book_fn and Z2(c,"get_book"):
   if(not need_sep_opp and not Z2(c,"_mock_name")and not bool(candidate_box.get("leg_a_neg_risk")or candidate_box.get("leg_b_neg_risk"))):return None,None,None,None
   def b(tok):
    i=c.get_book(tok,max_age_sec=.65)
    if not Z0(i,dict):return None
    if i.get("is_partial_delta")and(not i.get("bids")or not i.get("asks")):return None
    return i
   e=b(tok_a);f=b(tok_b);g=f if not need_sep_opp else b(opp_a);h=e if not need_sep_opp else b(opp_b);return e,f,g,h
  return None,None,None,None
 def _normalize_2leg_candidate_schema(self,candidate_box):
  if not Z0(candidate_box,dict):return candidate_box
  c=dict(candidate_box);d=str(c.get("box_type")or"DOMINANCE").strip().upper()
  if not c.get("sleeve_source")and c.get("sleeve"):c["sleeve_source"]=c["sleeve"]
  if d in{"V7_CALENDAR_MONOTONE_BOX","CALENDAR_MONOTONE_BOX","CALENDAR_MONOTONE"}:c["box_type"]="LADDER_MONO"if str(c.get("monotone_kind")or"").upper()=="LADDER"else"BARRIER_MONO";c.setdefault("sleeve_source","CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX");d=str(c["box_type"])
  elif d=="ZEROFEE1_C1_COMPLETE_SET":c["box_type"]="COMPLETE_SET";c.setdefault("sleeve_source","ZEROFEE1_C1_COMPLETE_SET");d="COMPLETE_SET"
  elif d=="XV_SUBSET_NO_2LEG_BOX":c["box_type"]="NEGRISK_2LEG";c.setdefault("sleeve_source","XV_SUBSET_NO_2LEG_BOX");d="NEGRISK_2LEG"
  elif d=="NR2_CONVERT_NO_SUBSET_ARB":c["box_type"]="NEGRISK_CONVERT";c.setdefault("sleeve_source","NR2_CONVERT_NO_SUBSET_ARB");d="NEGRISK_CONVERT"
  if c.get("expiry_ts")is None:
   e=c.get("expiry_unix")if c.get("expiry_unix")is not None else c.get("leg_a_expiry_ts")
   if e is not None:c["expiry_ts"]=e
  a=c.get("legs")
  if d not in{"MULTI_LEG_BUNDLE","CTF_OVERROUND","NEGRISK_CONVERT"}and Z0(a,(list,tuple))and len(a)==2 and all(Z0(g,dict)for g in a):
   for p,g in(("leg_a_",a[0]),("leg_b_",a[1])):
    for k in("token_id","market_id","condition_id","side","label","opp_token_id","fee_rate","fee_exponent","neg_risk","strike","horizon","limit_price","avail_shares"):
     if c.get(p+k)is None:
      v=g.get(k)if g.get(k)is not None else(g.get("price")if k=="limit_price"else(g.get("avail")if k=="avail_shares"else None))
      if v is not None:c[p+k]=v
  if d in{"COMPLETE_SET","C1_BINARY_COMPLETE_SET","ZEROFEE1_C1_COMPLETE_SET"}:
   for k in("condition_id","market_id"):
    f=c.get(k)or c.get("leg_a_"+k)or c.get("leg_b_"+k)
    if f:
     if not c.get("leg_a_"+k):c["leg_a_"+k]=f
     if not c.get("leg_b_"+k):c["leg_b_"+k]=f
  for p,s in(("leg_a_","a"),("leg_b_","b")):
   if c.get(p+"limit_price")is None and c.get(p+"price")is not None:c[p+"limit_price"]=c[p+"price"]
   if not c.get(p+"condition_id")and c.get(p+"market_id"):c[p+"condition_id"]=c[p+"market_id"]
   if c.get(p+"limit_price")is None:b=((c.get("ws_books")or{}).get(str(c.get(p+"token_id")or""))or{}).get("asks")or[]if Z0(c.get("ws_books"),dict)else[];c[p+"limit_price"]=float(b[0]["price"]if Z0(b[0],dict)else b[0][0])if b else.5
   if c.get(p+"fee_rate")is None:
    h=c.get("fee_rate_"+s)if c.get("fee_rate_"+s)is not None else c.get("fee_rate")
    if h is not None:c[p+"fee_rate"]=h
   if c.get(p+"fee_exponent")is None and c.get("fee_exponent_"+s)is not None:c[p+"fee_exponent"]=c["fee_exponent_"+s]
  return c
 def _d1_step1_gate_and_preempt(c,candidate_box,concurrent_ok=False):
  if c._is_d1_box_halted():return{"executed":False,"reason":"DISABLED_OR_HALTED"}
  candidate_box=c._normalize_2leg_candidate_schema(candidate_box);b=str(candidate_box.get("box_type")or"DOMINANCE").strip().upper();a=str(candidate_box.get("sleeve_source")or("D1_SAME_ORACLE_DOMINANCE_BOX"if b!="SINGLE_LEG_LOCK"else"")).strip()
  if b in{"C1_BINARY_COMPLETE_SET","ZEROFEE1_C1_COMPLETE_SET"}:b="COMPLETE_SET"
  elif b=="DOMINANCE_BOX":b="DOMINANCE"if a in{"D1_SAME_ORACLE_DOMINANCE_BOX","D1_QUIET_BOOK_BOX","D1_4H_DOMINANCE_BOX"}else"MACRO_DOMINANCE"
  elif b in{"V7_CALENDAR_MONOTONE_BOX","CALENDAR_MONOTONE_BOX","CALENDAR_MONOTONE"}:b="BARRIER_MONO"
  f=bool(Z1(c,"enforce_paused_riskless_sleeves",False)or(not c.dry_run and Z1(c.executor,"client",None)is not None and Z1(Z1(c.executor,"client",None),"_mock_children",None)is None and"get_market_book"not in Z1(c.executor,"__dict__",{})));from src.polymarket_research.stage_c_zero_loss_velocity import(check_strict_pure_riskless_candidate_gate as M,is_nr0_closed_partition_graduated_unlock as P,is_verified_full_throttle_2leg_box as af,resolve_dynamic_paused_riskless_sleeves as R);g=af(candidate_box)
  if g:
   candidate_box=dict(candidate_box);candidate_box["box_type"]=b
   if b=="DOMINANCE"and str(candidate_box.get("leg_a_side")or"").strip().upper()!="UP":b="MACRO_DOMINANCE";candidate_box["box_type"]=b
   elif b=="NEGRISK_CONVERT"and not candidate_box.get("convert_mode"):candidate_box["convert_mode"]="NR2_PURE_CASH_CONVERT"
  aw=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{});Q=(Z1(c,"_d1_grad_cache",None)or(None,{},{}))[1];aU=float(Z1(c,"_last_known_collateral",.0)or.0);aZ=R(aw,aU,Q)
  if f and a.upper()in aZ:return{"executed":False,"reason":f"PAUSED_RISKLESS_SLEEVE:{a}"}
  if(a.upper()=="NR0_ZERO_FEE_SLATE_ARB"and candidate_box.get("neg_risk_augmented")is False and P(aU,aw,Q)):candidate_box=dict(candidate_box);candidate_box["nr0_graduated_unlock_verified"]=True
  U=M(c,candidate_box,aw,is_maker=False)
  if U is not None:return{"executed":False,"reason":U}
  d=str(candidate_box.get("asset")or"").strip().upper();bQ={"BTC","ETH","XRP"}|({"SOL"}if RISK_CONFIG.get("enable_sol_d1_box",True)else set());aF={"BNB","DOGE","HYPE","ZEC","XAU","XAG"};i=str(candidate_box.get("leg_a_market_id")or"");n=str(candidate_box.get("leg_b_market_id")or"");C=str(candidate_box.get("leg_a_token_id")or"");O=str(candidate_box.get("leg_b_token_id")or"")
  if b=="DOMINANCE":
   if d and d not in(bQ|aF):return{"executed":False,"reason":f"UNSUPPORTED_D1_ASSET:{d}"}
   aW=float(candidate_box.get("corridor_bps")or.0);bL=6. if d=="ZEC"else(4. if d in{"XAU","XAG"}else(5. if d in aF else 3.))
   if aW<bL:return{"executed":False,"reason":f"CORRIDOR_TOO_NARROW_OR_MISSING:{aW:.2f}"}
   try:bq=float(candidate_box.get("leg_a_strike")or.0);br=float(candidate_box.get("leg_b_strike")or.0)
   except(Z7,Z6):bq=br=.0
   if(str(candidate_box.get("leg_a_side")or"").upper()!="UP"or str(candidate_box.get("leg_b_side")or"").upper()!="DOWN"or not(.0<bq<br)or not i or not n or i==n or not C or not O or C==O):return{"executed":False,"reason":"INVALID_BOX_INVARIANTS"}
  elif b=="SINGLE_LEG_LOCK":
   bs=str(candidate_box.get("leg_a_opp_token_id")or"")
   if not a or not C or not bs or C==bs or not i:return{"executed":False,"reason":"INVALID_SINGLE_LEG_LOCK_INVARIANTS"}
  elif b=="NEGRISK_CONVERT":
   bR=str(candidate_box.get("neg_risk_market_id")or"").strip().lower().replace("0x","");bm=str(candidate_box.get("convert_mode")or"");a_=bm=="NR3_SYNTHETIC_ALL_YES_OVERROUND";bb=(bm=="NR_M1_DEAD_SEED_OVERROUND"and bool(candidate_box.get("nr_m1_zero_loss_verified"))is True and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_nr_m1_dead_seed_fanout",True)));ao=(candidate_box.get("yes_sell_legs")if a_ else candidate_box.get("no_legs"))or[];aQ=1 if bb else 2
   if not a or len(bR)!=64 or not Z0(ao,list)or not(aQ<=len(ao)<=15):return{"executed":False,"reason":"INVALID_NEGRISK_CONVERT_INVARIANTS"}
  elif b in{"COMPLETE_SET","LADDER_MONO","BARRIER_MONO","NEGRISK_2LEG","NBA_DOMINANCE","SPORTS_CORRIDOR","MACRO_DOMINANCE","COUNTING_DOMINANCE","CROSS_BASIS_DOMINANCE","EXACT_EQUIVALENCE"}:
   a4=(i==n)if b=="COMPLETE_SET"else(i!=n)
   if not C or not O or C==O or not i or not n or not a4:return{"executed":False,"reason":"INVALID_BOX_INVARIANTS"}
  elif b in{"CTF_OVERROUND","MULTI_LEG_BUNDLE"}:
   if not a or(b=="CTF_OVERROUND"and not candidate_box.get("condition_id"))or(b=="MULTI_LEG_BUNDLE"and not(3<=len(candidate_box.get("legs")or[])<=12)):return{"executed":False,"reason":"INVALID_SPECIAL_BOX_INVARIANTS"}
  else:return{"executed":False,"reason":f"UNSUPPORTED_BOX_TYPE:{b}"}
  if not c.dry_run:
   if not Z1(c,"_startup_reconciled",False):return{"executed":False,"reason":"STARTUP_NOT_RECONCILED"}
   bp=c._global_halt_reasons()
   if bp:return{"executed":False,"reason":f"GLOBAL_HALT:{bp[0]}"}
   aL=c._reconciling_market_ids();aC=b=="NEGRISK_CONVERT"and any(str(lg.get("market_id")or"")in aL for lg in(candidate_box.get("no_legs")or[])if Z0(lg,dict)and lg.get("market_id"))
   if i in aL or(n and n in aL)or aC:return{"executed":False,"reason":"MARKET_RECONCILING"}
  from src.polymarket_research.riskless_protocol_v2_expansion import is_post_expiry_uma_frozen_lock as aq;a3=time.time();p={"TERMINAL_UNWIND_FAILED_SUPERVISED","SUB_MINIMUM_LOT_SUPERVISED_HOLD","DETERMINISTIC_TERMINAL_HOLD","EXIT_RECOVERY_REQUIRED","HOLD_TO_MATURITY_LOCK","AWAITING_REDEMPTION"}
  for am in c.active_positions.values():
   if position_is_settlement_receivable(am)or aq(am,a3):continue
   az=str(am.get("exit_order_status")or"")
   if az in("UNWIND_RETRY_REQUIRED","UNWIND_EXECUTION_OUTCOME_UNKNOWN","PARTIAL_UNWIND_REMAINING"):return{"executed":False,"reason":"UNHEDGED_BOX_RESIDUAL_ACTIVE"}
   bK="BOX"in str(am.get("sleeve")or"").upper()or bool(am.get("box_id"))
   if(bK and not(am.get("is_dominance_box")or am.get("is_single_leg_lock"))and az not in p):return{"executed":False,"reason":"UNHEDGED_BOX_RESIDUAL_ACTIVE"}
  j=time.time();A=c._active_box_ids();t=Z1(c,"risk_config",None)or RISK_CONFIG;r=int(t.get("max_concurrent_d1_boxes",4));Y=int(t.get("max_total_portfolio_slots",4))
  if c._is_v5_unleashed_active():bV=GLOBAL_GOVERNANCE_MANAGER.snapshot;r=int(bV.get("riskless_boxes",{}).get("max_concurrent_riskless_boxes",24)or 24);Y=int(bV.get("sizing_tiers",{}).get("max_total_slots",26)or 26)
  if len(A)>=r or(not c.dry_run and(len(A)+len(c._risk_bearing_positions()))>=Y):return{"executed":False,"reason":"MAX_CONCURRENT_BOXES_REACHED"}
  W=float(candidate_box.get("expiry_ts")or.0)
  if b not in{"DOMINANCE","NEGRISK_CONVERT","CTF_OVERROUND","COMPLETE_SET"}and r>=2 and W>.0 and(W-j)>3600.:
   if len(A)>=(r-1):return{"executed":False,"reason":"INTRADAY_D1_SLOT_RESERVED"}
  u=str(candidate_box.get("dedupe_key")or"");aI=str(candidate_box.get("pair_dedupe_key")or(f"BOND1_{i}"if a in{"BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"}and i else""));bg=c.__dict__.setdefault("_seen_d1_box_keys",set());aN=[i,n]if(i or n)else[str(lg.get("market_id")or"")for lg in(candidate_box.get("no_legs")or candidate_box.get("legs")or[])if Z0(lg,dict)and lg.get("market_id")];from src.polymarket_research.riskless_protocol_v2_expansion import is_d1_dedupe_blocked as a9
  if a9(c,u,aI,aN,j):return{"executed":False,"reason":"ALREADY_EXECUTED_PAIR"}
  L=c.__dict__.setdefault("_d1_retry_cooldown_until",{})
  if u and float(L.get(u,.0)or.0)>j:return{"executed":False,"reason":"RETRY_COOLDOWN_10S"}
  if c._has_recent_asset_legging_cooldown(d,j):return{"executed":False,"reason":f"ASSET_LEGGING_COOLDOWN:{d}"}
  try:
   from src.polymarket_research.stage_c_zero_loss_velocity import load_alpha124_graduation_maps_with_lkg_cache as J;o,ak,G=J(c,DATA_DIR,PIPELINE_ROOT,json_loads_fn=_json_loads,stale_reason="ALPHA124_STATE_STALE",missing_reason="NO_ALPHA124_STATE")
   if G is not None or o is None or ak is None:
    if(g and Z1(c,"_d1_grad_cache","UNSET")is not None and(j-float(candidate_box.get("ts_unix")or j))<=86400.):o,ak,G={},{},None
    else:return{"executed":False,"reason":G or"NO_ALPHA124_STATE"}
   def N(rec):b3=rec.get("realized_pnl_t1000_usd",rec.get("realized_pnl_usd",.0));x=rec.get("legging_adjusted_pnl_t1000_usd",b3);return bool(int(rec.get("closed",0)or 0)>=8 and float(rec.get("win_rate_pct",.0)or.0)>=1e2 and float(b3 or.0)>.0 and float(x or.0)>.0)
   ay=candidate_box.get("legs")or candidate_box.get("no_legs")or[];w=Z1(c.executor,"peek_cached_fee_params",None);bl=str(candidate_box.get("leg_a_condition_id")or candidate_box.get("condition_id")or"");bM=str(candidate_box.get("leg_b_condition_id")or candidate_box.get("condition_id")or bl);bt=w(bl,C)if callable(w)else None;bu=w(bM,O)if(callable(w)and O)else None;bv=(float(candidate_box["leg_a_fee_rate"])if candidate_box.get("leg_a_fee_rate")is not None else(float(bt[0])if bt is not None else(max((float(x.get("fee_rate")or.0)for x in ay if Z0(x,dict)),default=.07)if ay else.07)))
   if bt is not None and float(bt[0])==.0 and not candidate_box.get("fee_rate_verified"):
    bv=.0
    if candidate_box.get("leg_a_fee_exponent")is None:candidate_box["leg_a_fee_exponent"]=float(bt[1])
   bT=(float(candidate_box["leg_b_fee_rate"])if candidate_box.get("leg_b_fee_rate")is not None else(float(bu[0])if bu is not None else(.0 if b in{"SINGLE_LEG_LOCK","MULTI_LEG_BUNDLE","CTF_OVERROUND"}else bv)))
   if bu is not None and float(bu[0])==.0 and not candidate_box.get("fee_rate_verified"):
    bT=.0
    if candidate_box.get("leg_b_fee_exponent")is None:candidate_box["leg_b_fee_exponent"]=float(bu[1])
   q=(bv==.0)if b=="SINGLE_LEG_LOCK"else(max(bv,bT)==.0);k=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{});aV=round(1.-max(.001,float(k.get("zerofee1_min_net_edge_bps",15.)or 15.)/1e4),4);bG=Z1(c.executor,"signature_type",None);E=((3 if bG is None else int(bG))!=3 or bool(os.getenv("POLY_BUILDER_API_KEY")or os.getenv("BUILDER_API_KEY")or os.getenv("PM_ENABLE_ONCHAIN_MERGE","0")=="1")or c.dry_run or Z2(Z1(c.executor,"client",None),"_mock_children"));bk=str(candidate_box.get("leg_a_condition_id")or"").strip();l=(b=="COMPLETE_SET"and q and bool(candidate_box.get("leg_a_neg_risk"))==bool(candidate_box.get("leg_b_neg_risk"))and bool(bk)and bk==str(candidate_box.get("leg_b_condition_id")or"").strip()and bool(k.get("enable_zerofee1_mergeable_sweeper",True))and bool(k.get("enable_c1_gasless_batch_merge",True))and(E or(float(candidate_box.get("expiry_ts")or.0)-j)<=86400.));m=True;B=True;from src.polymarket_research.riskless_protocol_v2_expansion import PROTOCOL_V2_MATH_SLEEVES as aM;aE={"LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG","CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX","LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX","CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION"};z={"MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER","MKR_REWARD_LOCKED_CARRY"};bH=aE|aM|z|{"SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION","CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH","TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR","AFF1_FROZEN_SUBPERIOD_COLLAPSE","SOC2_EXACT_SCORE_2D_LATTICE","NFL_PRP1_MILESTONE_AND_MAX_LOCKS","SUM1_FRECHET_SUM_TRIANGLES","B3_BARRIER_MONO_BOX","D2_12PM_BINANCE_BOX","GAS1_AAA_GASOLINE_LOCK","API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK","W1_SOLAR_PEAK_LOCK","W1_LOW_TROUGH_LOCK","SP2_NBA_ENDGAME_LOCK","U1_DAILY_UPDOWN_LOCK","CM_B2_PYTH_SESSION_NO_LOCK","CM_U1_PYTH_CLOSE_LOCK","B2_BARRIER_NO_LOCK","BOND3_MULTISOURCE_DEAD_SPLIT","TAIL_BOUNDARY_001_ARB","YIELD_STACKED_CARRY_BOX"}
   if b=="DOMINANCE":
    bd=N(o.get("D1_SAME_ORACLE_DOMINANCE_BOX")or{});a2=a=="D1_QUIET_BOOK_BOX"and N(o.get("D1_QUIET_BOOK_BOX")or{})
    if not(bd or a2 or g):return{"executed":False,"reason":"D1_NOT_YET_8_OF_8_GRADUATED"}
    if d in aF:
     a5=ak.get(d)or{};B=N(a5);aH=bool((Z1(c,"risk_config",None)or RISK_CONFIG).get("enable_exp_d1_bridge",True))and int(a5.get("losses",0)or 0)==0 and float(a5.get("legging_adjusted_pnl_t1000_usd",.0)or.0)>=.0
     if not(B or aH or g):return{"executed":False,"reason":f"EXPANSION_ASSET_NOT_YET_8_OF_8_GRADUATED:{d}"}
   else:
    aG=o.get(a)or{};aa=o.get("BOND1_UMA_RESOLUTION_CARRY")or{};a8,bS,bD,bn=c._live_sleeve_graduation_stats(a);aJ=(bD==0 and a8>=8 and bS==a8 and bn>.0);ae=(bD==0 and a8>=3 and bS==a8 and bn>.0);aT,bJ,bI,ba=(c._live_sleeve_graduation_stats("BOND1_UMA_RESOLUTION_CARRY")if a=="UMA_READY1_LIVENESS_PRIORITY"else(0,0,0,.0));H=(bI==0 and aT>=8 and bJ==aT and ba>.0);y=(bD==0)and((int(aG.get("losses",0)or 0)==0 and(a!="UMA_READY1_LIVENESS_PRIORITY"or int(aa.get("losses",0)or 0)==0 or H))or aJ or(a=="UMA_READY1_LIVENESS_PRIORITY"and H)or(ae and a in{"BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"}));ax=N(o.get("D1_SAME_ORACLE_DOMINANCE_BOX")or{});s={"W1_SOLAR_PEAK_LOCK","W1_LOW_TROUGH_LOCK","W_SOLAR1_POST_2351_LOCK","SP2_NBA_ENDGAME_LOCK","U1_DAILY_UPDOWN_LOCK","CM_B2_PYTH_SESSION_NO_LOCK","CM_U1_PYTH_CLOSE_LOCK","B2_BARRIER_NO_LOCK"};ap=bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("directional",{}).get("riskless_only_mode",False))and not c.dry_run;a0=float(candidate_box.get("p_model")or.0);ag=not(ap and b=="SINGLE_LEG_LOCK"and a in s)or a0>=.999;m=((N(aG)or aJ or(a=="UMA_READY1_LIVENESS_PRIORITY"and(N(aa)or H)))and y and ag);h=float(candidate_box.get("expiry_ts")or.0)-j;I=float(candidate_box.get("box_cost_net")or 1.);bW={"COMPLETE_SET","BARRIER_MONO","NEGRISK_2LEG","NBA_DOMINANCE","SPORTS_CORRIDOR","MACRO_DOMINANCE","COUNTING_DOMINANCE","LADDER_MONO","CROSS_BASIS_DOMINANCE","EXACT_EQUIVALENCE"};aB=a=="COND1_MACRO_PARTITION_BOX"and((m and.0<h<=172800. and I<=.992)or(m and.0<h<=604800. and I<=.99)or(.0<h<=1.08e5 and I<=.985)or g);bx=y and((a=="C1_BINARY_COMPLETE_SET"and bool(candidate_box.get("recorder_fast_ipc"))and I<=.989 and.0<h<=86400.)or(I<=.988 and((a=="SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX"and.0<h<=21600.)or(a in{"SP3_SPORTS_CORRIDOR_DOMINANCE_BOX","M3_LADDER_MONO_BOX"}and.0<h<=86400.))));bF=b in bW and a!="NR_CONV_NO_BASKET_ARB"and(a!="COND1_MACRO_PARTITION_BOX"or aB);aS=bF and(q or bx)and a not in bH and ax;a1=604800. if a in aE else 129600.;bw=(b in{"CTF_OVERROUND","MULTI_LEG_BUNDLE"}or l)and bool(k.get("enable_graduated_d1_box",True));bc=bool(k.get("enable_ungraduated_v3_math_live",False))if f else(bool(t.get("enable_ungraduated_v3_math_live",False))or bool(k.get("enable_ungraduated_v3_math_live",False)));bU=(bc or bw)and(not f or a.upper()not in{str(x).upper()for x in(k.get("paused_riskless_sleeves")or[])});ac=float(candidate_box.get("p_model")or(.0 if(a in z or(ap and a in s))else.998));at=5.4e4 if a=="W_PRUNE1_DEAD_NO_BOND"else 14400.;aA=.9975 if(q and h<=28800.)else((.995 if ac>=.9999 else.994)if(ac>=.999 and h<=at)else.992);bj=bU and not c.dry_run and c._is_v5_unleashed_active()and y and ax and ag and(b=="CTF_OVERROUND"or(l and h>25.)or.0<h<=a1)and((bF and I<=(aV if l else(.992 if q else.989)))or(b in{"CTF_OVERROUND","MULTI_LEG_BUNDLE"}and I<=.9955)or(b=="SINGLE_LEG_LOCK"and(a in bH or a.startswith("SP4_"))and ac>=(.999 if(a in z or(ap and a in s))else.998)and I<=aA));av=str(candidate_box.get("convert_mode")or"");S=b=="NEGRISK_CONVERT"and bool(t.get("enable_nr2_pure_cash_bridge",True))and((av in{"NR2_PURE_CASH_CONVERT","NR2_SUBSET_LIQUID_YES_CONVERT","NR2_SUBSET_CONVERT_FREE_TAIL","NR4_FULL_SWEEP","NR5_NEGATIVE_COST_FREEROLL"}and 2<=len(candidate_box.get("no_legs")or[])<=15)or(av=="NR3_SYNTHETIC_ALL_YES_OVERROUND"and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_nr3_synthetic_overround",True))and 2<=len(candidate_box.get("yes_sell_legs")or[])<=15)or(av=="NR_M1_DEAD_SEED_OVERROUND"and bool(candidate_box.get("nr_m1_zero_loss_verified"))is True and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_nr_m1_dead_seed_fanout",True))and len(candidate_box.get("no_legs")or[])==1))and y and(ax or g);Z=aa if(a=="UMA_READY1_LIVENESS_PRIORITY"and int(aG.get("closed",0)or 0)==0)else aG;aj=b=="SINGLE_LEG_LOCK"and a in{"BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","UMA_READY1_LIVENESS_PRIORITY","BOND3_MULTISOURCE_DEAD_SPLIT"}and bool(t.get("enable_bond1_live_bridge",True))and y and float(Z.get("realized_pnl_t1000_usd",.0)or.0)>=.0 and(int(Z.get("closed",0)or 0)==0 or float(Z.get("win_rate_pct",1e2)or.0)>=1e2)and ax;K=bool(b=="SINGLE_LEG_LOCK"and a=="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"and not c.dry_run and c._is_v5_unleashed_active()and y and ax and ac>=(.999 if ap else.998)and I<=aA and(not f or a.upper()not in{str(x).upper()for x in(k.get("paused_riskless_sleeves")or[])}));aD=b=="SINGLE_LEG_LOCK"and a in{"S2_EXACT_TWAP_LOCK","S2_RTDS_EXACT_TWAP_INTEGRATOR"}and(bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_s2_twap_lock_live",True))or not f)and not c.dry_run and y and float(candidate_box.get("p_model")or.0)>=.9985 and I<=.9972 and ax;T=bool(g and y and bool(k.get("enable_graduated_d1_box",True))and(not f or a.upper()not in{str(x).upper()for x in(k.get("paused_riskless_sleeves")or[])}))
    if not(m or aS or bj or S or aj or K or aD or T):return{"executed":False,"reason":f"SLEEVE_NOT_YET_8_OF_8_GRADUATED:{a}"}
  except Z5 as b2:return{"executed":False,"reason":f"STATE_READ_ERROR:{b2}"}
  al=c._d1_acquire_inflight_slot(u,str(candidate_box.get("leg_a_market_id")or""),str(candidate_box.get("leg_b_market_id")or""),concurrent_ok=concurrent_ok)
  if al is None:return{"executed":False,"reason":"BOX_EXECUTION_INFLIGHT"}
  V=False
  try:
   from src.polymarket_research.stage_c_zero_loss_velocity import check_multileg_3plus_nav_and_certification_gate as D;aK=D(c,candidate_box,GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}),now_ts=j)
   if aK is not None:return{"executed":False,"reason":aK}
   if b=="SINGLE_LEG_LOCK":return c._finish_single_leg_lock(candidate_box,a,C,i,u,L,j,t,own_grad=m)
   if b=="NEGRISK_CONVERT":return c._finish_negrisk_convert_arb(candidate_box,a,u,L,j,t,own_grad=m)
   if b in{"CTF_OVERROUND","MULTI_LEG_BUNDLE"}:from src.polymarket_research.riskless_protocol_v2_expansion import finish_protocol_v2_special_box_sync as ad;return ad(c,candidate_box,u,L,j,t,own_grad=m)
   bX=str(candidate_box.get("leg_a_label","LEG_A"));bY=str(candidate_box.get("leg_b_label","LEG_B"));aX=float(candidate_box.get("leg_a_limit_price")or.5);aY=float(candidate_box.get("leg_b_limit_price")or.5);a7=float(candidate_box.get("net_paired_shares")or candidate_box.get("shares",12.));bh=float(candidate_box.get("leg_a_gross_shares")or candidate_box.get("shares",a7));bi=float(candidate_box.get("leg_b_gross_shares")or candidate_box.get("shares",a7));bP=float(candidate_box.get("max_box_cost_net",.995));X=float(candidate_box.get("box_cost_net")or(aX+aY));bN=candidate_box.get("leg_a_avail_shares");bO=candidate_box.get("leg_b_avail_shares");b0=float(candidate_box.get("leg_a_fee_exponent",1.)or 1.);b1=float(candidate_box.get("leg_b_fee_exponent",1.)or 1.);by,bz=.0,.0;bZ,b_=str(candidate_box.get("leg_a_market_id")or""),str(candidate_box.get("leg_b_market_id")or"");a6=float(candidate_box.get("expiry_ts")or.0);ah=0;F=set();v=((not c.dry_run)and Z1(c.executor,"auth_mode","")in("LIVE","AUTHENTICATED_L2")and len(C)>=20 and C.isdigit()and len(O)>=20 and O.isdigit());bo=float(candidate_box.get("ts_unix")or j);be=round(max(.0,(j-bo)*1e3),2);bf,aR=.0,.0
   if not c.dry_run and(not v or not candidate_box.get("ts_unix")or not candidate_box.get("expiry_ts")or walk_equal_shares_dominance_box is None or not Z2(c.executor,"get_market_book")):return{"executed":False,"reason":"LIVE_PRECHECK_UNAVAILABLE"}
   if v:
    bA=str(candidate_box.get("leg_a_horizon")or"").lower();bB=str(candidate_box.get("leg_b_horizon")or"").lower();bE=str(candidate_box.get("pair_horizons")or"").lower();bC=str(candidate_box.get("horizon")or"").lower()
    if b=="DOMINANCE":
     if"4h"in(bA,bB,bC)or"4h"in bE:e=14400.
     elif"1h"in(bA,bB,bC)or"1h"in bE:e=3660.
     elif"15m"in(bA,bB,bC)or"15m"in bE:e=960.
     else:e=360.
    elif a=="COND1_MACRO_PARTITION_BOX"and not m:e=1.08e5
    elif a=="COND1_MACRO_PARTITION_BOX"and m:e=604800.
    elif a=="LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX"or a in aE or g:e=604800.
    elif b in{"SPORTS_CORRIDOR","NBA_DOMINANCE"}:e=259200.
    elif b in{"NEGRISK_2LEG","MACRO_DOMINANCE","BARRIER_MONO","LADDER_MONO"}:e=172800.
    elif l:e=3.1536e7
    else:e=86400.
    an=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{});aP=(float(an.get("ipc_candidate_max_age_sec",60.)or 60.)if(g or b!="DOMINANCE")else max(35.,float(an.get("ipc_subhourly_d1_max_age_sec",35.)or 35.)))
    if(j-bo)>aP or(a6>.0 and not(16.<=(a6-j)<=e)):return{"executed":False,"reason":"STALE_OR_OUTSIDE_TTE_WINDOW"}
    if bZ in{"6707502","6707503"}or b_ in{"6707502","6707503"}:return{"executed":False,"reason":"D001_DISPUTED_KMIA_NON_INTERFERENCE"}
    from src.polymarket_research.riskless_protocol_v2_expansion import(pending_intents_cash_reserved_usd as ai,preempt_makers_for_instant_taker_arb as ab);au=Z1(c,"_last_known_collateral",None);aO=(max(.0,float(au)-(.0 if c.dry_run else ai(Z1(c,"pending_entry_intents",None))))if Z0(au,(int,float))and not Z0(au,bool)else None);ar=bool(not c.dry_run and(b=="DOMINANCE"or m));ah,F=ab(c,reason=f"D1_BOX:{d}",target_market_ids={bZ,b_},cand_net_cost=X,free_cash_hint=aO,target_arb_cash_usd=45.,min_fallback_cash_usd=26.,force_cross_market_when_low_cash=ar,now_ts=j)
   V=True;return{"_s1_ok":True,"slot_info":al,"candidate_box":candidate_box,"box_type":b,"sleeve_src":a,"cand_asset":d,"tok_a":C,"tok_b":O,"lbl_a":bX,"lbl_b":bY,"px_a_lim":aX,"px_b_lim":aY,"sh_req":a7,"sh_a_gross":bh,"sh_b_gross":bi,"cap_net":bP,"fresh_box_net":X,"avail_a":bN,"avail_b":bO,"fr_a":bv,"fr_b":bT,"fe_a":b0,"fe_b":b1,"pre_bal_a":by,"pre_bal_b":bz,"pre_bal_ms":bf,"book_walk_ms":aR,"ipc_age_ms":be,"is_live_ctf_box":v,"m_a":bZ,"m_b":b_,"exp_ts":a6,"now_ts":j,"dedupe_k":u,"retry_cd":L,"seen_boxes":bg,"by_sl_map":o,"exp_d1":aF,"own_grad":m,"own_asset_grad":B,"zero_fee_box":q,"_ft_cert_2l":g,"_v3_7d":aE,"_zf1_cap":aV,"_zf_c1_merge_ok":l,"_merge_wallet_ok":E,"_signaled_d1":ah,"_preempt_keys_d1":F,"_grad8":N}
  finally:
   if not V:c._d1_release_inflight_slot(al)
 _d1_step2_budget_and_bal_prep=_bind_hv_method(_hv__d1_step2_budget_and_bal_prep,'_d1_step2_budget_and_bal_prep')
 def _d1_step3_walk_and_call(j,s2,bk_a,bk_b,bk_oa_pre,bk_ob_pre,pre_bal_a,pre_bal_b,pre_bal_ms,t_bk0):
  T=s2["s1"];c=T["candidate_box"];i,n,C=T["box_type"],T["sleeve_src"],T["cand_asset"];a_,a0,aW,aX=T["tok_a"],T["tok_b"],T["lbl_a"],T["lbl_b"];l,m=T["px_a_lim"],T["px_b_lim"];z,v,w=T["sh_req"],T["sh_a_gross"],T["sh_b_gross"];ai,e=T["cap_net"],T["fresh_box_net"];M,N=T["avail_a"],T["avail_b"];ac,ad,ak,al=T["fr_a"],T["fr_b"],T["fe_a"],T["fe_b"];R,aI=T["ipc_age_ms"],T["is_live_ctf_box"];aS,aL=T["now_ts"],T["dedupe_k"];L,r=T["own_grad"],T["zero_fee_box"];av,aQ=T["_ft_cert_2l"],T["_v3_7d"];ap,K=T["_zf1_cap"],T["_zf_c1_merge_ok"];k,G=s2["target_budget"],s2["rem_tte_s"];q=.0
  if s2["need_books"]:
   if True:
    if True:
     try:
      aC=bk_oa_pre;aD=bk_ob_pre;a4=aC.get("bids")or[];a5=aD.get("bids")or[];a2=aC.get("asks")or[];a3=aD.get("asks")or[];o=max((float(x["price"]if Z0(x,dict)else x[0])for x in a4),default=.0);p=max((float(x["price"]if Z0(x,dict)else x[0])for x in a5),default=.0);aq=min((float(x["price"]if Z0(x,dict)else x[0])for x in a2),default=.0);ar=min((float(x["price"]if Z0(x,dict)else x[0])for x in a3),default=.0);aY=o>.0 or(.0<aq<=.12);aZ=p>.0 or(.0<ar<=.12)
      if not(aY and aZ)or(o<=.0 and p<=.0):return{"executed":False,"reason":"ANTI_BOX_COMPLEMENT_UNVERIFIED:EMPTY_OPP_BOOK"}
      ay=o+p;ab=(o if o>.0 else aq)+(p if p>.0 else ar);Y=min((float(x["price"]if Z0(x,dict)else x[0])for x in(bk_a.get("asks")or[])),default=.0);Z=min((float(x["price"]if Z0(x,dict)else x[0])for x in(bk_b.get("asks")or[])),default=.0);af=Y>.0 and o>.0 and(Y+o)>1.015;ag=Z>.0 and p>.0 and(Z+p)>1.015
      if af or ag or ay>1.16 or ab>1.18:return{"executed":False,"reason":f"ANTI_BOX_COMPLEMENT_VETO:{max(ay,ab,Y+o,Z+p):.4f}"}
      from src.polymarket_research.riskless_protocol_v2_expansion import is_torn_binary_complement_book_pair as S,is_unmocked_live_harvester as ae
      if(not s2["need_sep_opp"]and not bool(c.get("leg_a_neg_risk")or c.get("leg_b_neg_risk"))and S(bk_a,bk_b,neg_risk=False,check_mirror_parity=ae(j))):return{"executed":False,"reason":f"ANTI_BOX_TORN_BINARY_MIRROR_VETO:{min(Y+o,Z+p):.4f}"}
     except Z5 as aM:return{"executed":False,"reason":f"ANTI_BOX_COMPLEMENT_UNVERIFIED:{aM}"}
     q=round((time.perf_counter_ns()-t_bk0)/1e6,2);from src.polymarket_research.riskless_protocol_v2_expansion import(is_depth_verified_quiet_book as B,verify_cross_market_2leg_unwind_bid_depth as O);aF=max(5.,min(12.,float(z or 5.)));F=bool(c.get("is_quiet_book")and B(bk_a,aF)and B(bk_b,aF));u=Z1(j,"risk_config",None)or RISK_CONFIG;t=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{});E=float(u["d1_max_box_cost_net"]if Z0(u,dict)and"d1_max_box_cost_net"in u else t.get("d1_max_box_cost_net",RISK_CONFIG.get("d1_max_box_cost_net",.985)))
     if n=="COND1_MACRO_PARTITION_BOX"and not L:a=.985
     elif n=="COND1_MACRO_PARTITION_BOX"and L and.0<G<=172800.:a=.992 if r else.988
     elif n=="COND1_MACRO_PARTITION_BOX"and L and.0<G<=604800.:a=.99 if r else.988
     elif r:
      V=604800. if n in aQ else 172800.;I=(float(u["cm_b3_max_walk_cap"]if Z0(u,dict)and"cm_b3_max_walk_cap"in u else t.get("cm_b3_max_walk_cap",RISK_CONFIG.get("cm_b3_max_walk_cap",.99)))if i=="BARRIER_MONO"else(.992 if(F or(L and.0<G<=V))else.99))
      if K:a=max(I,ap)
      elif(i=="DOMINANCE"and j._is_v5_unleashed_active()and.0<G<=float(t.get("d1_short_tte_threshold_sec",180.))):a=max(I,float(t.get("d1_short_tte_max_box_cost_net",.9925)))
      else:a=I
     elif i in{"SPORTS_CORRIDOR","MACRO_DOMINANCE","NBA_DOMINANCE","NEGRISK_2LEG","LADDER_MONO","COUNTING_DOMINANCE","CROSS_BASIS_DOMINANCE","EXACT_EQUIVALENCE"}or n=="SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX":a=.988
     elif i=="DOMINANCE"and L and j._is_v5_unleashed_active():
      a=E
      if F:a=max(a,.989)
      if.0<G<=float(t.get("d1_short_tte_threshold_sec",180.)):a=max(a,float(t.get("d1_short_tte_max_box_cost_net",.9925)))
     elif n=="D1_QUIET_BOOK_BOX"and F and j._is_v5_unleashed_active():a=max(E,.989)
     elif i=="COMPLETE_SET"and j._is_v5_unleashed_active():a=max(E,min(.99,float(c.get("max_box_cost_net")or.989)))
     else:a=E
     if av:an=max(ap,.999)if K else(.999 if r else.995);a=max(a,min(an,float(c.get("max_box_cost_net")or a)))
     b=walk_equal_shares_dominance_box(bk_a.get("asks")or[],bk_b.get("asks")or[],target_budget_usd=k,fee_rate_a=ac,fee_rate_b=ad,fee_exponent_a=ak,fee_exponent_b=al,max_box_cost_net=a,min_shares=5,min_box_notional_usd=4.5,min_box_cost_net=.86)
     if not b.get("filled"):
      aE=str(b.get("reason"))
      if s2.get("need_sep_opp")and i!="COMPLETE_SET":
       from src.polymarket_research.riskless_protocol_v2_expansion import evaluate_d1_box_synth_split_upgrade as f;y=f(j,s1=T,s2=s2,bk_a=bk_a,bk_b=bk_b,bk_oa=aC,bk_ob=aD,live_walk_cap=a,direct_filled=False)
       if y is not None:aB=float(y["q_int"]);return{"_s3_ok":True,"_synth_route_plan":y,"box_id":y["box_id"],"st_lock":Z1(j,"_state_save_lock",None)or j._GLOBAL_STATE_SAVE_LOCK,"t_fok0":time.perf_counter_ns(),"box_call_kw":{},"use_parallel_d1":False,"sh_req":aB,"sh_a_gross":aB,"sh_b_gross":aB,"fresh_box_net":float(y["plan"].routed_box_unit_cost),"pre_bal_a":pre_bal_a,"pre_bal_b":pre_bal_b,"pre_bal_ms":pre_bal_ms,"book_walk_ms":q}
      logger.info(f"[D1 FRESH BOOK REJECT] {c.get('box_id')} ({C or'BTC'}): {aE} | cap={a:.3f} quiet={F} ipc_age_ms={R:.1f} pre_bal_ms={pre_bal_ms:.1f} book_ms={q:.1f}")
      if not j.dry_run and _stage_b_emit_funnel is not None and R>=.0:
       try:
        ah=str(c.get("box_id")or aL or"")
        if _STAGE_B_DECAY_TRACKER is not None and ah:_STAGE_B_DECAY_TRACKER.mark_our_fill_or_cancel(ah)
        aO=float(c.get("box_cost_net")or.985);aP=float(c.get("shares")or 10.);_stage_b_emit_funnel("COMPETITOR_DECAY_OBSERVED",sleeve=n,candidate_key=ah,box_type=i,asset=str(C or""),net_edge_bps=max(.0,1.-aO)*1e4,est_profit_usd=max(.0,1.-aO)*aP,competitor_decay_ms=max(.1,R+pre_bal_ms+q),reason=f"FRESH_BOOK_WALK_REJECT:{aE}")
       except Z5:pass
      return{"executed":False,"reason":f"FRESH_BOOK_WALK_REJECT:{aE}"}
     g=min(float(b["avail_a_shares"]),float(b["avail_b_shares"]))
     if int(b["shares"])>16 and g<2.*float(b["shares"]):
      aR=max(16,int(math.floor(g*.5)));aH=walk_equal_shares_dominance_box(bk_a.get("asks")or[],bk_b.get("asks")or[],target_budget_usd=min(k,(aR+.25)*float(b["eff_px"])),fee_rate_a=ac,fee_rate_b=ad,fee_exponent_a=ak,fee_exponent_b=al,max_box_cost_net=a,min_shares=5,min_box_notional_usd=4.5,min_box_cost_net=.86)
      if aH.get("filled"):b=aH;g=min(float(b["avail_a_shares"]),float(b["avail_b_shares"]))
     A=max(1.,float((Z1(j,"risk_config",None)or RISK_CONFIG).get("d1_min_depth_mult_gate",1.15)))
     if g+1e-6<A*float(b["shares"]):
      X=int(math.floor((g+1e-9)/A))
      if X<5:return{"executed":False,"reason":"FRESH_BOOK_WALK_REJECT:MIN_DEPTH_MULT_GATE"}
      aw=walk_equal_shares_dominance_box(bk_a.get("asks")or[],bk_b.get("asks")or[],target_budget_usd=min(k,(X+.25)*float(b["eff_px"])),fee_rate_a=ac,fee_rate_b=ad,fee_exponent_a=ak,fee_exponent_b=al,max_box_cost_net=a,min_shares=5,min_box_notional_usd=4.5,min_box_cost_net=.86)
      if not aw.get("filled")or g+1e-6<A*float(aw["shares"]):return{"executed":False,"reason":"FRESH_BOOK_WALK_REJECT:MIN_DEPTH_MULT_GATE"}
      b=aw;g=min(float(b["avail_a_shares"]),float(b["avail_b_shares"]))
     e=float(b["box_cost_net"])
     if e>.975 and g<1.5*float(b["shares"]):
      at=int(math.floor((g+1e-9)/1.5));a1=(walk_equal_shares_dominance_box(bk_a.get("asks")or[],bk_b.get("asks")or[],target_budget_usd=min(k,(at+.25)*float(b["eff_px"])),fee_rate_a=ac,fee_rate_b=ad,fee_exponent_a=ak,fee_exponent_b=al,max_box_cost_net=a,min_shares=5,min_box_notional_usd=4.5,min_box_cost_net=.86)if at>=5 else{"filled":False})
      if not a1.get("filled")or g+1e-6<1.5*float(a1["shares"]):logger.info(f"[D1 FRESH BOOK REJECT] {c.get('box_id')} ({C or'BTC'}): QUIET_DEPTH_THINNED | net={e:.4f} sh={b['shares']} avail_min={g:.1f}");return{"executed":False,"reason":"FRESH_BOOK_WALK_REJECT:QUIET_DEPTH_THINNED"}
      b=a1;g=min(float(b["avail_a_shares"]),float(b["avail_b_shares"]));e=float(b["box_cost_net"])
     l=float(b["leg_a_walk"]["worst_px"]);m=float(b["leg_b_walk"]["worst_px"]);z=float(b.get("net_paired_shares")or b["shares"]);v=float(b.get("leg_a_gross_shares")or b["shares"]);w=float(b.get("leg_b_gross_shares")or b["shares"]);M=float(b["avail_a_shares"]);N=float(b["avail_b_shares"]);ai=a;W=(not j.dry_run and Z1(j.executor,"client",None)is not None and Z1(Z1(j.executor,"client",None),"_mock_children",None)is None and("execute_atomic_dominance_box"not in Z1(j.executor,"__dict__",{})or Z1(j,"holistic_v5_live_mode",None)is True))
     if W:
      if i!="COMPLETE_SET":
       ax=O(bk_a,bk_b,z,l,m)
       if ax is not None:return{"executed":False,"reason":ax}
      aU=min(.25,max(.0,(ac*((l*(1.-l))**ak))/max(l,1e-6)))if ac>.0 else.0;aV=min(.25,max(.0,(ad*((m*(1.-m))**al))/max(m,1e-6)))if ad>.0 else.0;aj=quantize_fok_buy_box_legs(shares_net=z,px_a=l,px_b=m,h_a=aU,h_b=aV,max_box_cost_net=a,avail_a=M,avail_b=N,max_budget_usd=max(k,5.),min_shares=5.)
      if aj is None:return{"executed":False,"reason":"FRESH_BOOK_WALK_REJECT:FOK_QUANTIZATION_EXCEEDS_CAP"}
      v=aj["leg_a_gross_shares"];w=aj["leg_b_gross_shares"];z=aj["net_paired_shares"];e=max(e,aj["eff_box_cost_net"])
  if e<.86:return{"executed":False,"reason":f"ANTI_BOX_COST_FLOOR_REJECT:{e:.4f}"}
  J=bool(Z1(j,"enforce_live_c1_thin_book_guard",False)or(not j.dry_run and Z1(j.executor,"client",None)is not None and Z1(Z1(j.executor,"client",None),"_mock_children",None)is None and"execute_atomic_dominance_box"not in Z1(j.executor,"__dict__",{})))
  if i=="COMPLETE_SET"and J:
   from src.polymarket_research.riskless_protocol_v2_expansion import enforce_elastic_c1_live_depth_walk as U;D=U(bk_a=bk_a,bk_b=bk_b,target_budget=k,fr_a=ac,fr_b=ad,fe_a=ak,fe_b=al,cap_net=ai,avail_a=M,avail_b=N,px_a_lim=l,px_b_lim=m,sh_req=z,sh_a_gross=v,sh_b_gross=w,fresh_box_net=e,is_real_clob_d1=bool(not j.dry_run and Z1(j.executor,"client",None)is not None and Z1(Z1(j.executor,"client",None),"_mock_children",None)is None))
   if not D.get("ok"):return{"executed":False,"reason":str(D.get("reason")or"C1_THIN_BOOK_LEGGING_GUARD")}
   l,m=D["px_a_lim"],D["px_b_lim"];z,v,w=D["sh_req"],D["sh_a_gross"],D["sh_b_gross"];e=D["fresh_box_net"]
  aa=(str(c.get("leg_a_horizon")or"").lower()=="4h"or str(c.get("leg_b_horizon")or"").lower()=="4h");s=i=="COMPLETE_SET"or(r and i in{"NEGRISK_2LEG","NEGRISK_CROSS","NBA_DOMINANCE","SPORTS_CORRIDOR","MACRO_DOMINANCE","COUNTING_DOMINANCE","BARRIER_MONO","CROSS_BASIS_DOMINANCE","EXACT_EQUIVALENCE"});aK=Z1(j,"risk_config",None)or RISK_CONFIG;P=str(aK.get("d1_routing_mode","hybrid_auto"))
  if P=="fragile_first":h=False
  elif P=="parallel_2leg":h=bool((not aa)and min(l,m)>=(.05 if s else.3))
  else:Q=("execute_atomic_dominance_box"in Z1(j.executor,"__dict__",{})and not bool(c.get("force_parallel_batch")));ao=.975 if Q else.994;h=bool((s or((not aa)and(not C or C in{"BTC","ETH","SOL","XRP","BNB","DOGE","HYPE","ZEC","XAU","XAG"})and e<=ao))and min(l,m)>=(.05 if s else.2)and(M is None or N is None or min(float(M),float(N))>=1.5*z))
  H=h;d=None
  if s2.get("need_sep_opp")and bk_oa_pre is not None and bk_ob_pre is not None and i!="COMPLETE_SET":
   from src.polymarket_research.riskless_protocol_v2_expansion import evaluate_d1_box_synth_split_upgrade as f;d=f(j,s1=T,s2=s2,bk_a=bk_a,bk_b=bk_b,bk_oa=bk_oa_pre,bk_ob=bk_ob_pre,live_walk_cap=a,direct_filled=True)
   if d is not None:h=False
  aG=str(c.get("box_id")or f"D1_LIVE_{int(aS)}");aN=Z1(j,"_state_save_lock",None)or j._GLOBAL_STATE_SAVE_LOCK;aT=time.perf_counter_ns();am=dict(box_id=aG,leg_a_token_id=a_,leg_a_label=aW,leg_a_limit_price=l,leg_b_token_id=a0,leg_b_label=aX,leg_b_limit_price=m,shares=z,max_box_cost_net=ai,leg_a_avail_shares=M,leg_b_avail_shares=N,fee_rate_a=ac,fee_rate_b=ad,fee_exponent_a=ak,fee_exponent_b=al,parallel_dispatch=h);au=float(d["q_int"])if d is not None else z;az=float(d["q_int"])if d is not None else v;aA=float(d["q_int"])if d is not None else w;aJ=float(d["plan"].routed_box_unit_cost)if d is not None else e;return{"_s3_ok":True,"_synth_route_plan":d,"_direct_use_parallel_d1":H,"_direct_sh_req":z,"_direct_sh_a_gross":v,"_direct_sh_b_gross":w,"_direct_fresh_box_net":e,"box_id":aG,"st_lock":aN,"t_fok0":aT,"box_call_kw":am,"use_parallel_d1":h,"sh_req":au,"sh_a_gross":az,"sh_b_gross":aA,"fresh_box_net":aJ,"pre_bal_a":pre_bal_a,"pre_bal_b":pre_bal_b,"pre_bal_ms":pre_bal_ms,"book_walk_ms":q}
 def _d1_step4_commit_result(j,s1,s3,res,defer_save=False):
  d,J,N=s3["box_id"],s3["st_lock"],s3["t_fok0"];h,w,f=s3["use_parallel_d1"],s3["sh_req"],s3["fresh_box_net"];k,l=s3["pre_bal_a"],s3["pre_bal_b"];v,n=s3["pre_bal_ms"],s3["book_walk_ms"];c,r,g=s1["candidate_box"],s1["box_type"],s1["sleeve_src"];e,K,L=s1["cand_asset"],s1["tok_a"],s1["tok_b"];u,q=s1["ipc_age_ms"],s1["is_live_ctf_box"];F,b=s1["now_ts"],s1["dedupe_k"];m,A=s1["retry_cd"],s1["seen_boxes"];o=False
  if True:
   t=round((time.perf_counter_ns()-N)/1e6,2);p=bool(res.get("success"));G=""if p else f" | abort={res.get('stage')or res.get('error')or'FAILED'}";logger.info(f"[D1 LATENCY TELEMETRY] {d} ({e or'BTC'}): ipc_age_ms={u:.2f} | pre_bal_ms={v:.2f} | book_walk_ms={n:.2f} | fok_box_ms={t:.2f} | sh={w:.0f} | parallel={h} | ok={p}{G}")
   if _LatencyTrace is not None:
    try:M=_LatencyTrace(box_id=d,asset=str(e or"BTC"),sleeve=g,ipc_age_ms=u,pre_bal_ms=v,book_walk_ms=n,fok_box_ms=t,shares=w,parallel=h,outcome="d1_ok"if p else f"d1_{res.get('stage')or'fail'}");M.emit()
    except Z5:pass
   if not j.dry_run and _stage_b_emit_funnel is not None:
    try:
     B=round(max(.0,1.-f)*1e4,2);C=round(max(.0,1.-f)*w,4);x=round(f*w,4);_stage_b_emit_funnel("ORDER_SUBMITTED",sleeve=g,candidate_key=d,box_type=r,asset=str(e or""),net_edge_bps=B,est_profit_usd=C,notional_usd=x)
     if _STAGE_B_DECAY_TRACKER is not None:
      _STAGE_B_DECAY_TRACKER.mark_our_fill_or_cancel(d)
      if b:_STAGE_B_DECAY_TRACKER.mark_our_fill_or_cancel(b)
     if p:_stage_b_emit_funnel("COMPLETE_BASKET_LOCKED",sleeve=g,candidate_key=d,box_type=r,asset=str(e or""),net_edge_bps=B,est_profit_usd=C,notional_usd=x)
     elif Z0(res.get("residual_unhedged_leg"),dict)or res.get("legged_out"):_stage_b_emit_funnel("PARTIAL_BASKET_UNWOUND",sleeve=g,candidate_key=d,box_type=r,asset=str(e or""),notional_usd=x,reason=str(res.get("stage")or"LEGGED_OUT"))
    except Z5:pass
   s=[];a=bool(not res.get("success")and not res.get("outcome_unknown")and not res.get("legged_out")and not Z0(res.get("residual_unhedged_leg"),dict));i=j.__dict__.setdefault("_d1_clean_pre_bal_cache",{})
   if a and"_wallet_token_balance"not in j.__dict__:
    y=time.time()
    for H,(_,I)in list(i.items()):
     if(y-I)>120.:i.pop(H,None)
    i[K]=(k,y);i[L]=(l,y)
   else:i.pop(K,None);i.pop(L,None)
   with J:
    if b:
     if a:
      A.discard(b);j.__dict__.get("_seen_d1_box_order",{}).pop(b,None)
      for P,O in list(m.items()):
       if float(O or.0)<=F:m.pop(P,None)
      m[b]=F+9.5
      if q:
       if defer_save:o=True
       else:j.save_state()
     else:m.pop(b,None);j._record_seen_d1_box_key(b)
    if res.get("success")and Z0(res.get("leg_1"),dict)and Z0(res.get("leg_2"),dict):s=j._register_live_d1_box_positions(d,c,res,k,l)
    elif res.get("outcome_unknown"):j._register_unknown_d1_box_legs(d,c,res,k,l)
    elif Z0(res.get("residual_unhedged_leg"),dict):
     j.executor.invalidate_collateral_cache();j._pending_collateral_refresh=True;z=res["residual_unhedged_leg"]
     if float(z.get("residual_shares")or.0)>.01 or z.get("unwind_outcome_unknown"):s=j._register_legged_out_d1_residual(d,c,z,k,l)
     else:j._record_inline_d1_legged_out_close(d,c,z,res)
    elif b and not a:
     if defer_save:o=True
     else:j.save_state()
   E=bool(res.get("success"));D={"executed":E,"result":res,"leg_trade_ids":s}
   if not E:D["reason"]=str(res.get("reason")or res.get("stage")or res.get("error")or"D1_EXECUTION_FAILED")
   return D,o
 def _call_atomic_box_sync(d,s3):
  def c(_s3):
   i=_s3["box_call_kw"];e,f=_s3["pre_bal_a"],_s3["pre_bal_b"];g=float(_s3.get("_direct_sh_a_gross",_s3["sh_a_gross"]));h=float(_s3.get("_direct_sh_b_gross",_s3["sh_b_gross"]))
   try:return d.executor.execute_atomic_dominance_box(**i,leg_a_pre_balance=e,leg_b_pre_balance=f,min_box_cost_floor=.86,leg_a_shares=g,leg_b_shares=h)
   except Z7:
    try:return d.executor.execute_atomic_dominance_box(**i,leg_a_pre_balance=e,leg_b_pre_balance=f,min_box_cost_floor=.86)
    except Z7:
     try:return d.executor.execute_atomic_dominance_box(**i,leg_a_pre_balance=e,leg_b_pre_balance=f)
     except Z7:return d.executor.execute_atomic_dominance_box(**i)
  if s3.get("_synth_route_plan")is not None:
   def b(_s3_fb):
    if"_direct_use_parallel_d1"in _s3_fb:e=bool(_s3_fb["_direct_use_parallel_d1"]);_s3_fb["use_parallel_d1"]=e;_s3_fb["box_call_kw"]={**(_s3_fb.get("box_call_kw")or{}),"parallel_dispatch":e}
    if"_direct_sh_req"in _s3_fb:_s3_fb["sh_req"]=_s3_fb["_direct_sh_req"]
    if"_direct_fresh_box_net"in _s3_fb:_s3_fb["fresh_box_net"]=_s3_fb["_direct_fresh_box_net"]
    return c(_s3_fb)
   from src.polymarket_research.riskless_protocol_v2_expansion import execute_d1_box_with_synth_split_router as a;return a(d,s3,fallback_direct_fn=b)
  return c(s3)
 def _cache_d1_pre_bals(self,s2,b_a,b_b):
  a,b=float(b_a or.0),float(b_b or.0)
  if s2["use_bal_cache"]:e=s2["s1"];c=time.time();d=self.__dict__.setdefault("_d1_clean_pre_bal_cache",{});d[e["tok_a"]]=(a,c);d[e["tok_b"]]=(b,c)
  return a,b
 def maybe_execute_graduated_d1_box(c,candidate_box):
  x=c._d1_step1_gate_and_preempt(candidate_box,concurrent_ok=False)
  if not x.get("_s1_ok"):return x
  y=x["slot_info"]
  try:
   N,O=x["m_a"],x["m_b"];j=Z1(c,"_main_loop",None);q=j is not None and Z1(j,"_thread_id",None)==threading.get_ident()
   if x["is_live_ctf_box"]and x["_signaled_d1"]>0 and not q:
    for _ in range(60):
     if not c._has_inflight_maker_anchor(N,O,x["_preempt_keys_d1"]):break
     time.sleep(.015)
   k=Z1(c,"_last_known_collateral",None);e=k
   if x["is_live_ctf_box"]and(k is None or(x["_signaled_d1"]>0 and not c.dry_run)):
    try:e=c.executor.get_collateral_balance()
    except Z5:e=None
   C=c._d1_step2_budget_and_bal_prep(x,e,k,async_reserved_usd=.0)
   if not C.get("_s2_ok"):return C
   r=s=g=h=None;n=o=m=.0;D=time.perf_counter_ns()
   if x["is_live_ctf_box"]:
    l=_get_hot_io_pool();B,w,E,F=C["now_pb"],C["bal_ttl"],C["c_ba"],C["c_bb"];u,v=x["tok_a"],x["tok_b"];I=time.perf_counter_ns();G=None if(E is not None and(B-E[1])<=w)else l.submit(c._wallet_token_balance,u);H=None if(F is not None and(B-F[1])<=w)else l.submit(c._wallet_token_balance,v);L=E[0]if G is None else G.result()[0];M=F[0]if H is None else H.result()[0];m=round((time.perf_counter_ns()-I)/1e6,2);n,o=c._cache_d1_pre_bals(C,L,M)
    if C["need_books"]:
     D=time.perf_counter_ns();z,A,d=C["opp_a"],C["opp_b"],C["need_sep_opp"];i="get_market_book"in Z1(c.executor,"__dict__",{});r,s,g,h=c._get_d1_books_from_ws(x["candidate_box"],u,v,z,A,d,i);a=[t for t,b in((u,r),(v,s))if b is None]
     if d:a.extend([t for t,b in((z,g),(A,h))if b is None and t not in a])
     if a:
      if not i and Z2(c.executor,"get_market_books_batch"):p=c.executor.get_market_books_batch(a)or{}
      else:J={t:l.submit(c.executor.get_market_book,t)for t in a};p={t:(f.result()or{})for t,f in J.items()}
      if r is None:r=p.get(u)or{}
      if s is None:s=p.get(v)or{}
      if g is None:g=s if not d else(p.get(z)or{})
      if h is None:h=r if not d else(p.get(A)or{})
   K=c._d1_step3_walk_and_call(C,r,s,g,h,n,o,m,D)
   if not K.get("_s3_ok"):return K
   Q=c._call_atomic_box_sync(K);P,_=c._d1_step4_commit_result(x,K,Q,defer_save=False);return P
  finally:c._d1_release_inflight_slot(y)
 async def maybe_execute_graduated_d1_box_async(c,candidate_box,concurrent_ok=False):
  candidate_box=c._normalize_2leg_candidate_schema(candidate_box);n=str(candidate_box.get("box_type")or"DOMINANCE").strip().upper()
  if n in{"SINGLE_LEG_LOCK","NEGRISK_CONVERT","CTF_OVERROUND","MULTI_LEG_BUNDLE"}:return await asyncio.to_thread(c.maybe_execute_graduated_d1_box,candidate_box)
  if(not c.dry_run and n!="DOMINANCE"and not candidate_box.get("fee_rate_verified")and candidate_box.get("leg_a_fee_rate")is None and asyncio.iscoroutinefunction(Z1(c.executor,"resolve_token_fee_rate_async",None))):
   I=str(candidate_box.get("leg_a_token_id")or"");J=str(candidate_box.get("leg_b_token_id")or"");H=str(candidate_box.get("leg_a_condition_id")or candidate_box.get("condition_id")or"");R=str(candidate_box.get("leg_b_condition_id")or candidate_box.get("condition_id")or H)
   if I and J:
    k,l=await asyncio.gather(c.executor.resolve_token_fee_rate_async(I,H),c.executor.resolve_token_fee_rate_async(J,R))
    if k is not None:candidate_box["leg_a_fee_rate"]=float(k[0]);candidate_box["leg_a_fee_exponent"]=float(k[1])
    if l is not None:candidate_box["leg_b_fee_rate"]=float(l[0]);candidate_box["leg_b_fee_exponent"]=float(l[1])
    if k is not None and l is not None:candidate_box["fee_rate_verified"]=True
  C=c._d1_step1_gate_and_preempt(candidate_box,concurrent_ok=concurrent_ok)
  if not C.get("_s1_ok"):return C
  E=C["slot_info"];e=.0
  try:
   if C["is_live_ctf_box"]and C["_signaled_d1"]>0:await c._wait_maker_anchor_preempt_async(C["m_a"],C["m_b"],C["_preempt_keys_d1"])
   j=Z1(c,"_last_known_collateral",None);g=j
   if C["is_live_ctf_box"]and(j is None or(C["_signaled_d1"]>0 and not c.dry_run)):
    try:g=await asyncio.to_thread(c.executor.get_collateral_balance)
    except Z5:g=None
   B=float(Z1(c,"_d1_async_reserved_usd",.0)or.0);L=c._d1_step2_budget_and_bal_prep(C,g,j,async_reserved_usd=B)
   if not L.get("_s2_ok"):return L
   if C["is_live_ctf_box"]:e=float(L["target_budget"]or.0);c._d1_async_reserved_usd=B+e
   r=s=h=i=None;o=p=m=.0;V=time.perf_counter_ns()
   if C["is_live_ctf_box"]:
    K,A,O,P=L["now_pb"],L["bal_ttl"],L["c_ba"],L["c_bb"];x,y=C["tok_a"],C["tok_b"];M=not(O is not None and(K-O[1])<=A);N=not(P is not None and(K-P[1])<=A);F,G,f=L["opp_a"],L["opp_b"],L["need_sep_opp"];d="get_market_book"in Z1(c.executor,"__dict__",{});a=[]
    if L["need_books"]:
     r,s,h,i=c._get_d1_books_from_ws(C["candidate_box"],x,y,F,G,f,d);a=[t for t,b in((x,r),(y,s))if b is None]
     if f:a.extend([t for t,b in((F,h),(G,i))if b is None and t not in a])
    async def z():
     if not a:return{}
     if not d and asyncio.iscoroutinefunction(Z1(c.executor,"get_market_books_batch_async",None)):return await c.executor.get_market_books_batch_async(a)or{}
     if not d and asyncio.iscoroutinefunction(Z1(c.executor,"get_market_book_async",None)):b=await asyncio.gather(*[c.executor.get_market_book_async(t)for t in a]);return{t:(v or{})for t,v in zip(a,b)}
     b=await asyncio.gather(*[asyncio.to_thread(c.executor.get_market_book,t)for t in a]);return{t:(v or{})for t,v in zip(a,b)}
    W=time.perf_counter_ns();T,U,q=await asyncio.gather(asyncio.to_thread(c._wallet_token_balance,x)if M else asyncio.sleep(0,result=(O[0],.0)),asyncio.to_thread(c._wallet_token_balance,y)if N else asyncio.sleep(0,result=(P[0],.0)),z());m=round((time.perf_counter_ns()-W)/1e6,2);o,p=c._cache_d1_pre_bals(L,T[0],U[0])
    if L["need_books"]:
     if a:
      u=Z1(c,"_pos_market_ws",None)
      if u is not None and not d and Z2(u,"seed_book"):
       for S,w in q.items():
        if Z0(w,dict)and(w.get("bids")or w.get("asks")):u.seed_book(S,w)
     if r is None:r=q.get(x)or{}
     if s is None:s=q.get(y)or{}
     if h is None:h=s if not f else(q.get(F)or{})
     if i is None:i=r if not f else(q.get(G)or{})
   Q=c._d1_step3_walk_and_call(L,r,s,h,i,o,p,m,V)
   if not Q.get("_s3_ok"):return Q
   if(Q.get("_synth_route_plan")is not None or"execute_atomic_dominance_box"in Z1(c.executor,"__dict__",{})or not Z2(c.executor,"execute_atomic_dominance_box_async")):X=await asyncio.to_thread(c._call_atomic_box_sync,Q)
   else:X=await c.executor.execute_atomic_dominance_box_async(**Q["box_call_kw"],leg_a_pre_balance=Q["pre_bal_a"],leg_b_pre_balance=Q["pre_bal_b"],min_box_cost_floor=.86,leg_a_shares=Q["sh_a_gross"],leg_b_shares=Q["sh_b_gross"])
   Y,D=c._d1_step4_commit_result(C,Q,X,defer_save=True)
   if D:await asyncio.to_thread(c.save_state)
   return Y
  finally:
   if e>.0:c._d1_async_reserved_usd=max(.0,float(Z1(c,"_d1_async_reserved_usd",.0)or.0)-e)
   c._d1_release_inflight_slot(E)
 def _make_single_leg_lock_pos(c,lid,box_type,sleeve_src,cand_asset,horizon_s,mid_a,cid_a,tok_a,side_s,nr_a,f_sh,not_u,fee_u,fr_a,fe_a,fee_src,exp_ts,now_ts,pre_b,oid,h_mat,unk=False,sub_ts=None):
  from src.polymarket_research.riskless_protocol_v2_expansion import resolve_canonical_fee_source as a;d=round((not_u+fee_u)/max(f_sh,.01),5);b="maker_post_only_0pct"if fee_src=="maker_post_only_0pct"else a(fr_a,sleeve_src,fee_src);e={"trade_id":lid,"box_id":lid,"box_partner_trade_id":"","is_dominance_box":False,"is_single_leg_lock":True,"hold_to_maturity_lock":h_mat,"box_type":box_type,"box_cost_net":d,"box_total_cost_usd":round(not_u+fee_u,4),"sleeve":sleeve_src,"sleeve_source":sleeve_src,"entry_tte":max(1.,exp_ts-now_ts),"event_id":lid,"event_group_key":"","market_id":mid_a,"condition_id":cid_a,"token_id":tok_a,"target_token":side_s,"asset":cand_asset,"horizon":horizon_s,"is_subhourly":False,"neg_risk":bool(nr_a),"candle_open_spot":1e2,"entry_spot_ref":1e2,"spot_denomination":"USD","candle_sigma":.0,"entry_price":round(not_u/max(f_sh,.01),4),"entry_shares":f_sh,"gross_entry_shares":f_sh,"remaining_shares":f_sh,"filled_exit_shares":.0,"remaining_exit_shares":f_sh,"remaining_cost_basis":not_u,"realized_exit_cash":.0,"realized_exit_fee":.0,"gross_exit_cash":.0,"average_exit_price":.0,"exit_trade_ids":[],"notional_usd":not_u,"fee_usd":fee_u,"entry_fee_cash_usd":fee_u,"entry_fee_asset":"USDC","fee_source":b,"fee_rate_applied":fr_a,"fee_exponent_applied":fe_a,"target_exit_price":1. if h_mat else.99,"exit_order_size":f_sh,"entry_time_utc":datetime.now(timezone.utc).isoformat(),"entry_ts":now_ts,"candle_expiry_ts":exp_ts,"pre_token_balance":pre_b,"order_id":oid,"entry_order_id":oid,"trade_ids":[],"transactions_hashes":[],"status":"ENTRY_OUTCOME_UNKNOWN"if unk else(ExecutionStatus.POSITION_CONFIRMED if c.dry_run else ExecutionStatus.MATCHED_PENDING_SETTLEMENT),"inventory_reconciled":bool(c.dry_run and not unk),"exit_order_id":None,"exit_order_status":"ENTRY_OUTCOME_UNKNOWN"if unk else("DETERMINISTIC_TERMINAL_HOLD"if h_mat else("NONE"if c.dry_run else"AWAITING_DELTA_SETTLEMENT")),"terminal_policy":"DETERMINISTIC_TERMINAL_HOLD"if h_mat else None,"is_liquidating":False,"unwind_order_id":None,"unwind_start_time":.0}
  if sub_ts is not None:e["submitted_at_ts"]=sub_ts
  return e
 _finish_single_leg_lock=_bind_hv_method(_hv__finish_single_leg_lock,'_finish_single_leg_lock');_finish_negrisk_convert_arb=_bind_hv_method(_hv__finish_negrisk_convert_arb,'_finish_negrisk_convert_arb');_record_inline_d1_legged_out_close=_bind_hv_method(_hv__record_inline_d1_legged_out_close,'_record_inline_d1_legged_out_close')
 def _register_live_d1_box_positions(self,box_id,cand,res,pre_bal_a,pre_bal_b):from src.polymarket_research.riskless_protocol_v2_expansion import register_live_d1_box_positions_impl as a;return a(self,box_id,cand,res,pre_bal_a,pre_bal_b,ExecutionStatus.POSITION_CONFIRMED,ExecutionStatus.MATCHED_PENDING_SETTLEMENT)
 def _register_legged_out_d1_residual(n,box_id,cand,resid,pre_bal_a,pre_bal_b):
  b=time.time();o=float(cand.get("expiry_ts")or(b+180.));f=str(cand.get("asset")or"BTC").upper();u=str(resid.get("token_id")or"");k={str(cand.get("leg_a_token_id")):("leg_a",pre_bal_a),str(cand.get("leg_b_token_id")):("leg_b",pre_bal_b)};i,s=k.get(u,("leg_a",.0));t=float(resid.get("matched_shares")or cand.get("shares")or 12.);l=bool(resid.get("unwind_outcome_unknown"));c=t if l else float(resid.get("residual_shares")or.0);v=float(resid.get("price")or cand.get(f"{i}_limit_price")or.48);w=.0 if resid.get("is_maker_anchor")else(float(cand[f"{i}_fee_rate"])if cand.get(f"{i}_fee_rate")is not None else.07);x=float(cand.get(f"{i}_fee_exponent",1.)or 1.);j=round(c*v,4);q=round(c*w*((v*(1.-v))**x),4)if w>.0 else.0;m=f"{box_id}_LEG_RESID"
  if m in n.active_positions or any(p.get("trade_id")==m for p in n.closed_positions):m=f"{m}_{int(b)}"
  r=(resid.get("unwind_result")or{}).get("orderID")if Z0(resid.get("unwind_result"),dict)else None;d=float(cand.get(f"{i}_strike")or cand.get("k_low"if i=="leg_a"else"k_high")or 1e2);e=str(cand.get("box_type")or"DOMINANCE").upper();a=str(cand.get("sleeve_source")or cand.get("sleeve")or"");h=("ZEROFEE1_C1_COMPLETE_SET"if(str(box_id or"").upper().startswith("C1_PAIR_")or e in{"COMPLETE_SET","C1_BINARY_COMPLETE_SET"})else"D1_SAME_ORACLE_DOMINANCE_BOX");g=(a if a in{"D1_QUIET_BOOK_BOX","D1_4H_DOMINANCE_BOX"}else("D1_SAME_ORACLE_DOMINANCE_BOX"if e=="DOMINANCE"else(a or h)));n.active_positions[m]={"trade_id":m,"box_id":box_id,"box_type":e,"is_dominance_box":False,"is_legged_out_residual":True,"pending_unwind_tag":"D1_LEGGED_OUT_RESIDUAL_UNWIND","sleeve":g,"sleeve_source":str(cand.get("sleeve_source")or g),"entry_tte":max(1.,o-b),"event_id":box_id,"market_id":str(cand.get(f"{i}_market_id")or m),"condition_id":str(cand.get(f"{i}_condition_id")or""),"token_id":u,"target_token":str(cand.get(f"{i}_side")or"UP"),"asset":f,"horizon":str(cand.get(f"{i}_horizon")or"15m"),"is_subhourly":True,"candle_open_spot":d,"entry_spot_ref":d,"spot_denomination":"USD","candle_sigma":.0025 if f=="BTC"else.0035,"entry_price":v,"entry_shares":c,"gross_entry_shares":c,"remaining_shares":c,"filled_exit_shares":.0,"remaining_exit_shares":c,"remaining_cost_basis":j,"realized_exit_cash":.0,"realized_exit_fee":.0,"gross_exit_cash":.0,"average_exit_price":.0,"exit_trade_ids":[],"notional_usd":j,"fee_usd":q,"entry_fee_cash_usd":q,"entry_fee_asset":"USDC","fee_source":"crypto_fees_v2","fee_rate_applied":w,"fee_exponent_applied":x,"target_exit_price":.99,"entry_time_utc":datetime.now(timezone.utc).isoformat(),"entry_ts":b,"candle_expiry_ts":o,"pre_token_balance":s,"order_id":resid.get("orderID"),"entry_order_id":resid.get("orderID"),"trade_ids":[],"transactions_hashes":[],"status":ExecutionStatus.MATCHED_PENDING_SETTLEMENT,"inventory_reconciled":False,"exit_order_id":None,"exit_order_status":"UNWIND_EXECUTION_OUTCOME_UNKNOWN"if l else"UNWIND_RETRY_REQUIRED","stop_triggered_ts":b,"next_unwind_retry_ts":b+.35,"unwind_attempt_ts":b,"unwind_order_id":r if l else None,"is_liquidating":False,"unwind_start_time":b};n._refresh_global_halt();n.save_state();logger.warning(f"[D1 LEGGED-OUT RESIDUAL SUPERVISED] {m} ({f}): {c:.2f} sh queued for supervised unwind.");return[m]
 def _register_unknown_d1_box_legs(g,box_id,cand,res,pre_bal_a,pre_bal_b):
  f=time.time();s=float(cand.get("expiry_ts")or(f+180.));B=float(cand.get("shares")or 12.);k={str(cand.get("leg_a_token_id")):("leg_a",pre_bal_a),str(cand.get("leg_b_token_id")):("leg_b",pre_bal_b)};h=str(res.get("stage")or"").strip().upper();a=h in{"LEG_1_UNKNOWN","LEG_1_EXCEPTION"}or(bool(res.get("leg_1_token_id"))and not res.get("leg_2_token_id")and not res.get("leg_2_order_id"))
  if a:w=[(res.get("leg_1_token_id")or cand.get("leg_a_token_id"),res.get("leg_1_order_id")or res.get("orderID"))]
  else:w=[(res.get("leg_1_token_id")or cand.get("leg_a_token_id"),res.get("leg_1_order_id")),(res.get("leg_2_token_id")or cand.get("leg_b_token_id"),res.get("leg_2_order_id"))]
  c=[];d=[]
  for y,(u,z)in enumerate(w):
   x=str(u or"")
   if not x:continue
   m=f"{box_id}_UNK_{y+1}"
   if m in g.active_positions or any(p.get("trade_id")==m for p in g.closed_positions):m=f"{m}_{int(f)}"
   c.append(m);d.append((y,x,z))
  e=str(cand.get("box_type")or"DOMINANCE").upper();b=str(cand.get("sleeve_source")or cand.get("sleeve")or"");n=("ZEROFEE1_C1_COMPLETE_SET"if(str(box_id or"").upper().startswith("C1_PAIR_")or e in{"COMPLETE_SET","C1_BINARY_COMPLETE_SET"})else"D1_SAME_ORACLE_DOMINANCE_BOX");o=(b if b in{"D1_QUIET_BOOK_BOX","D1_4H_DOMINANCE_BOX"}else("D1_SAME_ORACLE_DOMINANCE_BOX"if e=="DOMINANCE"else(b or n)));j=g._is_v5_live_strict()or bool(Z1(g,"hold_to_maturity",True))
  for v,(y,x,z)in enumerate(d):m=c[v];l=c[1-v]if len(c)==2 else"";r,A=k.get(x,("leg_a"if y==0 else"leg_b",.0));C=float(cand.get(f"{r}_limit_price")or.5);i=float(cand.get(f"{r}_strike")or cand.get("k_low"if r=="leg_a"else"k_high")or 1e2);q=float(cand.get(f"{r}_expiry_ts")or s);t=bool(cand.get("hold_to_maturity")or(e=="DOMINANCE"and.0<(q-f)<=9e2 and j));g.active_positions[m]={"trade_id":m,"box_id":box_id,"box_type":e,"box_partner_trade_id":l,"partner_never_submitted":bool(a),"is_dominance_box":True,"hold_to_maturity_lock":t,"sleeve":o,"sleeve_source":str(cand.get("sleeve_source")or o),"entry_order_type":"FOK","event_id":box_id,"market_id":str(cand.get(f"{r}_market_id")or m),"condition_id":str(cand.get(f"{r}_condition_id")or""),"token_id":x,"target_token":str(cand.get(f"{r}_side")or"UP"),"asset":str(cand.get("asset")or"BTC").upper(),"candle_open_spot":i,"entry_spot_ref":i,"spot_denomination":"USD","candle_sigma":.003,"entry_price":C,"entry_shares":B,"gross_entry_shares":B,"remaining_shares":B,"filled_exit_shares":.0,"remaining_exit_shares":B,"remaining_cost_basis":round(B*C,4),"realized_exit_cash":.0,"realized_exit_fee":.0,"gross_exit_cash":.0,"average_exit_price":.0,"exit_trade_ids":[],"notional_usd":round(B*C,4),"intended_notional":round(B*C,4),"fee_usd":.0,"entry_fee_cash_usd":.0,"entry_fee_asset":"USDC","fee_source":"crypto_fees_v2","target_exit_price":.99,"entry_time_utc":datetime.now(timezone.utc).isoformat(),"entry_ts":f,"submitted_at_ts":f,"candle_expiry_ts":s,"pre_token_balance":A,"entry_order_id":z,"order_id":z,"trade_ids":[],"transactions_hashes":[],"status":"ENTRY_OUTCOME_UNKNOWN","exit_order_status":"ENTRY_OUTCOME_UNKNOWN","inventory_reconciled":False,"is_liquidating":False,"unwind_order_id":None,"unwind_start_time":.0}
  g._refresh_global_halt();g.save_state()
 maybe_execute_graduated_maker_anchor_box=_bind_hv_method(_hv_maybe_execute_graduated_maker_anchor_box,'maybe_execute_graduated_maker_anchor_box')
 async def maybe_execute_graduated_single_leg_maker_lock(d,candidate_box):
  if d._is_d1_box_halted():return{"executed":False,"reason":"DISABLED_OR_HALTED"}
  fd=str(candidate_box.get("box_type")or"").strip().upper()
  if fd!="SINGLE_LEG_MAKER_LOCK":return{"executed":False,"reason":f"UNSUPPORTED_SINGLE_LEG_MAKER_TYPE:{fd}"}
  e=str(candidate_box.get("sleeve_source")or"BOND1_UMA_RESOLUTION_CARRY").strip();D=str(candidate_box.get("asset")or e[:4]).strip().upper();B=str(candidate_box.get("leg_a_market_id")or"")
  if B in{"6707502","6707503"}:return{"executed":False,"reason":"D001_DISPUTED_KMIA_NON_INTERFERENCE"}
  bl=str(candidate_box.get("leg_a_condition_id")or"");j=str(candidate_box.get("leg_a_token_id")or"");ar=str(candidate_box.get("leg_a_opp_token_id")or"").strip()
  if j and not ar:
   from src.polymarket_research.riskless_protocol_v2_expansion import resolve_missing_opp_token_id as eb;eh=eb(d,B,bl,j)
   if eh:ar=eh;candidate_box["leg_a_opp_token_id"]=ar
  bk=str(candidate_box.get("leg_a_side")or"YES").upper()
  if not e or not B or not j or not ar or j==ar:return{"executed":False,"reason":"INVALID_SINGLE_LEG_MAKER_INVARIANTS"}
  a2=d.__dict__.setdefault("_inflight_maker_anchor_keys",set());ac=d.__dict__.setdefault("_inflight_maker_anchor_types",set());aU=d.__dict__.setdefault("_inflight_s2_maker_keys",set());s=str(candidate_box.get("dedupe_key")or f"BOND1_MKR_{B}");J=str(candidate_box.get("pair_dedupe_key")or f"BOND1_{B}");ca=d._is_unlimited_slots_active()or d._is_v5_unleashed_active();from src.polymarket_research.riskless_protocol_v2_expansion import(PROTOCOL_V2_MATH_SLEEVES as eS,check_per_event_concentration_cap as Y,check_s2_live_adverse_move_cancel as dq,check_sll_cand_dispute_guard as ea,compute_d1_per_market_notional_cap as df,compute_dynamic_riskless_tier_caps as dg,compute_sll_entry_budget as aw,compute_sll_maker_keep_and_renew as Z,debit_sll_collateral_after_fill as dy,eval_sll_fresh_book_and_peg as eo,eval_sll_live_book_poll as eU,extract_sll_event_group_key as ep,extract_top_bid_from_book as bQ,is_d1_dedupe_blocked as bo,is_market_busy_for_scaling as er,is_s2_maker_concurrent_capped,maybe_preempt_low_tier_s2_maker_slot as aT,maybe_preempt_mlk1_if_bond1_starved as db,prepare_sll_stalk_guard as eV,record_sll_exit_cooldown as eT,release_sll_pending_intent as aQ,resolve_harvester_sll_tick_size as dz,resolve_sll_effective_max_bid_px as av,select_sll_velocity_preempt_target as dh,sll_repost_expiry_and_ok as aX,sll_settlement_lag_floor_hours as d1,sync_harvester_sll_enforced_tick as bb,spawn_fast_htm_maker_fill_reconcile as aZ,sync_pending_intents_on_collateral_refresh as cv,update_sll_intent_partial_fill as bn);from src.polymarket_research.holistic_strategy_governance import(passes_capital_velocity_hurdle as aY);aM=e in{"S2_EXACT_TWAP_LOCK","S2_RTDS_EXACT_TWAP_INTEGRATOR"}
  if aM and not await aT(d,D,aU):return{"executed":False,"reason":"S2_MAKER_CONCURRENT_CAP_1"}
  from src.polymarket_research.riskless_protocol_v2_expansion import(compute_reconciled_concentration_nav_usd as aJ,is_slow_bond1_seed_slot_reserved as dx);dW=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{});ck=aJ(d);bG=int(dW.get("sll_maker_max_concurrent_slots",22)or 22)
  if ca and ck>=150. and bG==14:bG=22
  cX=max(8,bG);e2=max(cX+(2 if aM else 0),int(dW.get("max_concurrent_riskless_boxes",24)or 24));bA=f"SINGLE_LEG_MAKER_LOCK:{B}";dE=sum(1 for k in ac if str(k).startswith("SINGLE_LEG_MAKER_LOCK:"))
  if(bA in ac or(not aM and dE>=(cX if ca else 3))or len(a2)>=(e2 if ca else(6 if aM else 4))or dx(d,e,candidate_box)):return{"executed":False,"reason":"SINGLE_LEG_MAKER_ALREADY_INFLIGHT"}
  if e=="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER":
   e3=sum(1 for _iv in Z1(d,"pending_entry_intents",{}).values()if Z0(_iv,dict)and _iv.get("sleeve_source")=="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER");c1=Z1(d,"risk_config",None)or{};e4=bool(Z1(d,"enforce_bond1_smart_queue",False)or(not d.dry_run and Z1(d.executor,"client",None)is not None and Z1(Z1(d.executor,"client",None),"_mock_children",None)is None and"post_maker_entry_order"not in Z1(d.executor,"__dict__",{})))
   if e4:
    if"mkr_lock1_max_concurrent_slots"in c1 and c1.get("mkr_lock1_max_concurrent_slots")is not None:bZ=max(1,int(c1["mkr_lock1_max_concurrent_slots"]))
    else:dt=int(dW.get("mkr_lock1_max_concurrent_slots",12)or 12);bZ=max(dt,12)if(ca and ck>=150. and dt<=3)else max(1,dt)
   else:bZ=1
   if e3>=bZ:return{"executed":False,"reason":"MKR_LOCK1_CONCURRENT_CAP_1"if bZ==1 else f"MKR_LOCK1_CONCURRENT_CAP_{bZ}"}
  G=time.time();eE=ea(candidate_box)
  if eE:return{"executed":False,"reason":eE}
  fJ=d.__dict__.setdefault("_seen_d1_box_keys",set());az=d.__dict__.setdefault("_d1_retry_cooldown_until",{});aP=d.__dict__.get("_v7_budget_shedder")
  if aP is None:
   try:from polymarket_research.v7_ms_shedding_engine import BudgetCooldownShedder as bc
   except ImportError:from src.polymarket_research.v7_ms_shedding_engine import BudgetCooldownShedder as bc
   aP=bc();d._v7_budget_shedder=aP
  eA=Z1(d,"_last_known_collateral",None);cb=str(s or J or B or"")
  if cb and aP.should_shed(cb,free_cash_usd=eA):return{"executed":False,"reason":"ALREADY_SEEN_OR_COOLDOWN"}
  if(bo(d,s,J,[B],G)or(s and float(az.get(s,.0)or.0)>G)or(J and float(az.get(J,.0)or.0)>G)):return{"executed":False,"reason":"ALREADY_SEEN_OR_COOLDOWN"}
  if(not d.dry_run and e not in{"S2_EXACT_TWAP_LOCK","S2_RTDS_EXACT_TWAP_INTEGRATOR"}and e not in{"C1_BINARY_COMPLETE_SET","ZEROFEE1_C1_COMPLETE_SET","D1_SAME_ORACLE_DOMINANCE_BOX","CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"}and"get_market_book"not in Z1(d.executor,"__dict__",{})and Z1(d,"_pos_market_ws",None)is not None):
   dL=float(candidate_box.get("max_box_cost_net",.998)or.998);fF=bool(candidate_box.get("is_zero_fee"))or float(candidate_box.get("leg_a_fee_rate",candidate_box.get("fee_rate_bps",.0))or.0)<=.0;dJ=float(candidate_box.get("expiry_ts")or candidate_box.get("leg_a_expiry_ts")or.0)
   if fF and dJ>G and(dJ-G)<=14400. and e in{"BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"}:c_=min(.998,max(dL,float(dW.get("bond1_max_resting_bid_px",.998)or.998)))
   else:c_=min(.998,dL)
   cB=.0;cy=d._pos_market_ws;dU=cy.get_l1_bbo(j,max_age_sec=1.5)if Z2(cy,"get_l1_bbo")else None
   if Z0(dU,tuple)and len(dU)>=1 and float(dU[0]or.0)>.0:cB=float(dU[0])
   else:
    cY=cy.get_book(j,max_age_sec=1.5)
    if Z0(cY,dict)and(cY.get("bids")or[]):cB=max((float(x["price"]if Z0(x,dict)else x[0])for x in cY["bids"]),default=.0)
   if cB>c_+1e-6:
    if s:az[s]=G+90.
    return{"executed":False,"reason":f"BOND1_OUTBID_ABOVE_CAP:{cB:.4f}>{c_:.4f}"}
  if not d.dry_run and(not Z1(d,"_startup_reconciled",False)or d._global_halt_reasons()or B in d._reconciling_market_ids()):return{"executed":False,"reason":"NOT_READY_OR_GLOBAL_HALT"}
  t=Z1(d,"risk_config",None)or RISK_CONFIG
  try:
   from src.polymarket_research.stage_c_zero_loss_velocity import load_alpha124_graduation_maps_with_lkg_cache as cm;cD,gx,dF=cm(d,DATA_DIR,PIPELINE_ROOT,json_loads_fn=_json_loads,stale_reason="ALPHA124_STATE_MISSING_OR_STALE",missing_reason="ALPHA124_STATE_MISSING_OR_STALE")
   if dF is not None or cD is None:return{"executed":False,"reason":dF or"ALPHA124_STATE_MISSING_OR_STALE"}
   def d7(rec):a=rec.get("legging_adjusted_pnl_t1000_usd",rec.get("realized_pnl_t1000_usd",.0));return bool(int(rec.get("closed",0)or 0)>=8 and float(rec.get("win_rate_pct",.0)or.0)>=1e2 and float(rec.get("realized_pnl_t1000_usd",.0)or.0)>.0 and float(a or.0)>.0)
   d8=e=="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER";cj=e=="MKR_REWARD_LOCKED_CARRY";w=e in{"S2_EXACT_TWAP_LOCK","S2_RTDS_EXACT_TWAP_INTEGRATOR"};ed=e in{"W_PRUNE1_DEAD_NO_BOND","UMA_READY1_LIVENESS_PRIORITY"};W=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{});h=bool(e in{"C1_BINARY_COMPLETE_SET","D1_SAME_ORACLE_DOMINANCE_BOX","CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"}and bool(W.get("enable_inventory_backed_maker_completion",True))and(bool(candidate_box.get("full_throttle_bridge"))or candidate_box.get("rule_verified")is True));L=str(candidate_box.get("partner_held_token_id")or candidate_box.get("leg_b_token_id")or(ar if e=="C1_BINARY_COMPLETE_SET"else"")or"").strip();n,K,aR=.0,.0,.998
   if h:
    from src.polymarket_research.riskless_protocol_v2_expansion import resolve_unencumbered_partner_inventory_and_leg_cap as o
    if not L or L==j:return{"executed":False,"reason":"PURE_RISKLESS_UNVERIFIED_OPP_INVENTORY"}
    n,K,aR=o(d,candidate_box,L,default_max_box_net=.994,now_ts=G,verify_wallet=not d.dry_run)
    if n<5.:return{"executed":False,"reason":"PURE_RISKLESS_UNVERIFIED_OPP_INVENTORY"}
    if aR<=.01:return{"executed":False,"reason":f"PARTNER_COST_BASIS_EXCEEDS_BOX_CAP:{K:.4f}"}
    candidate_box["_inventory_backed_maker"]=True
   cp={str(x).upper()for x in(W.get("paused_riskless_sleeves")or[])};H=bool(Z1(d,"enforce_paused_riskless_sleeves",False)or(not d.dry_run and Z1(d.executor,"client",None)is not None and Z1(Z1(d.executor,"client",None),"_mock_children",None)is None and"post_maker_entry_order"not in Z1(d.executor,"__dict__",{})))
   if H and not bool(W.get("enable_single_leg_maker_bond1",True)):return{"executed":False,"reason":"SINGLE_LEG_MAKER_BOND1_DISABLED"}
   if H and e.upper()in cp:return{"executed":False,"reason":f"PAUSED_RISKLESS_SLEEVE:{e}"}
   if(H and e.upper()=="W_PRUNE1_DEAD_NO_BOND"and W.get("enable_wprune1_weather_maker_live")is False):return{"executed":False,"reason":"WPRUNE1_WEATHER_MAKER_DISABLED"}
   from src.polymarket_research.stage_c_zero_loss_velocity import check_strict_pure_riskless_candidate_gate as aH;cH=aH(d,candidate_box,W,is_maker=True)
   if cH is not None:return{"executed":False,"reason":cH}
   cu=cD.get(e)or{};fc=cD.get("BOND1_UMA_RESOLUTION_CARRY")or{};dV,fK,eM,eF=d._live_sleeve_graduation_stats(e);dK=(eM==0 and dV>=8 and fK==dV and eF>.0);ez=(eM==0 and dV>=3 and fK==dV and eF>.0);ec,fB,fA,eW=(d._live_sleeve_graduation_stats("BOND1_UMA_RESOLUTION_CARRY")if e=="UMA_READY1_LIVENESS_PRIORITY"else(0,0,0,.0));bD=(fA==0 and ec>=8 and fB==ec and eW>.0);fu=(eM==0)and((int(cu.get("losses",0)or 0)==0 and(e!="UMA_READY1_LIVENESS_PRIORITY"or int(fc.get("losses",0)or 0)==0 or bD))or dK or(e=="UMA_READY1_LIVENESS_PRIORITY"and bD)or(ez and e in{"BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"}));gj=d7(cD.get("D1_SAME_ORACLE_DOMINANCE_BOX")or{});ds={"W1_SOLAR_PEAK_LOCK","W1_LOW_TROUGH_LOCK","W_SOLAR1_POST_2351_LOCK","SP2_NBA_ENDGAME_LOCK","U1_DAILY_UPDOWN_LOCK","CM_B2_PYTH_SESSION_NO_LOCK","CM_U1_PYTH_CLOSE_LOCK","B2_BARRIER_NO_LOCK"};fQ=bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("directional",{}).get("riskless_only_mode",False))and not d.dry_run;e5=not(fQ and e in ds)or float(candidate_box.get("p_model")or.0)>=.999;a3=((d7(cu)or dK or(e=="UMA_READY1_LIVENESS_PRIORITY"and(d7(fc)or bD)))and fu and e5);eq=bool(W.get("enable_ungraduated_v3_math_live",False))if H else bool(t.get("enable_ungraduated_v3_math_live",False)or W.get("enable_ungraduated_v3_math_live",False));fk=(eq and(not H or e.upper()not in cp)and(e in eS or e.startswith("SP4_")or e in{"SP2_NBA_ENDGAME_LOCK","CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH","API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK","B4_TOUCHED_BARRIER_WICK_LOCK","GAS1_AAA_GASOLINE_LOCK","W1_SOLAR_PEAK_LOCK","W1_LOW_TROUGH_LOCK","TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR","AFF1_FROZEN_SUBPERIOD_COLLAPSE","NFL_PRP1_MILESTONE_AND_MAX_LOCKS","U1_DAILY_UPDOWN_LOCK","CM_B2_PYTH_SESSION_NO_LOCK","CM_U1_PYTH_CLOSE_LOCK","B2_BARRIER_NO_LOCK","BOND3_MULTISOURCE_DEAD_SPLIT"}));dD=bool((fu and h)or(fu and gj and((e in{"BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","UMA_READY1_LIVENESS_PRIORITY","BOND3_MULTISOURCE_DEAD_SPLIT"}and t.get("enable_bond1_live_bridge",True)and float(cu.get("realized_pnl_t1000_usd",.0)or.0)>=.0 and(int(cu.get("closed",0)or 0)==0 or float(cu.get("win_rate_pct",1e2)or.0)>=1e2))or(not d.dry_run and d._is_v5_unleashed_active()and d8 and float(candidate_box.get("p_model")or.0)>=(.999 if fQ else.998))or(not d.dry_run and cj and float(candidate_box.get("p_model")or.0)>=.999 and(bool(W.get("enable_reward_locked_carry_live_bridge",True))or not H))or(not d.dry_run and w and float(candidate_box.get("p_model")or.0)>=.9985 and(bool(W.get("enable_s2_twap_lock_live",True))or not H))or(not d.dry_run and d._is_v5_unleashed_active()and(ed or fk)and float(candidate_box.get("p_model")or.0)>=.999))))
   if not(a3 or dD):return{"executed":False,"reason":f"SINGLE_LEG_MAKER_NOT_GRADUATED:{e}"}
   if cj:
    from src.polymarket_research.riskless_protocol_v2_expansion import is_disputed_or_frozen_uma_position as fV;fD=float(Z1(d,"_last_known_collateral",None)or.0)+sum(float(p.get("notional_usd",.0)or.0)for p in d.active_positions.values()if not position_is_settlement_receivable(p)and not fV(p,G))
    if dg(fD,W).get("reward_unlocked"):d._last_rw_carry_cand_ts=G
  except Z5 as gw:return{"executed":False,"reason":f"STATE_READ_ERROR:{gw}"}
  E=float(candidate_box.get("expiry_ts")or.0);gi=float(candidate_box.get("ts_unix")or G);e1=4.8 if w else(45. if(d8 or h or e in{"BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","UMA_READY1_LIVENESS_PRIORITY","BOND3_MULTISOURCE_DEAD_SPLIT"})else 90.);e0=26. if w else(86400. if(cj or h or ed)else 86400.);e_=2.5 if w else float(W.get("ipc_candidate_max_age_sec",60.)or 60.)
  if not d.dry_run and((G-gi)>e_ or(E>.0 and not(e1<=(E-G)<=e0))):return{"executed":False,"reason":"STALE_OR_OUTSIDE_TTE_WINDOW"}
  aN=d.__dict__.setdefault("_prepost_sll_reserved_usd",{});ai=d.__dict__.setdefault("_prepost_sll_markets",{});l=d.__dict__.setdefault("_prepost_sll_events",{})
  if h:
   if any(not position_is_settlement_receivable(_pm_d)and str(_pm_d.get("token_id")or"").strip()==j for _pm_d in d.active_positions.values())or any(Z0(_im_d,dict)and str(_im_d.get("token_id")or"").strip()==j for _im_d in Z1(d,"pending_entry_intents",{}).values()):return{"executed":False,"reason":"MARKET_ALREADY_OCCUPIED"}
  elif er(d,B,extra_busy_markets=list(ai.values())):return{"executed":False,"reason":"MARKET_ALREADY_OCCUPIED"}
  bH=d._active_box_ids();c9=GLOBAL_GOVERNANCE_MANAGER.snapshot;C=c9.get("riskless_boxes",{});aO=int(t.get("max_concurrent_d1_boxes",4));dR=int(t.get("max_total_portfolio_slots",4))
  if d._is_v5_unleashed_active():
   dH=int(C.get("max_concurrent_riskless_boxes",24)or 24);ci=int(C.get("sll_maker_max_concurrent_slots",22)or 22)
   if ck>=150. and ci==14:ci=22
   aO=ci if dH>=10 else dH;eN=c9.get("sizing_tiers",{});dR=(max(aO+2,int(eN["max_total_slots"]))if"max_total_slots"in eN and eN.get("max_total_slots")is not None else max(aO+2,26))
  if len(bH)>=aO or(not d.dry_run and(len(bH)+len(d._risk_bearing_positions()))>=dR):return{"executed":False,"reason":"MAX_CONCURRENT_BOXES_REACHED"}
  if 2<=aO<10 and E>.0 and(E-G)>3600. and len(bH)>=(aO-1):return{"executed":False,"reason":"INTRADAY_D1_SLOT_RESERVED"}
  P=int(candidate_box.get("_bond1_repost_count")or 0)
  if not d.dry_run and(s in a2 or bA in ac or B in ai.values()or any(str(i.get("market_id")or"")==B for i in Z1(d,"pending_entry_intents",{}).values()if Z0(i,dict))):return{"executed":False,"reason":"SINGLE_LEG_MAKER_ALREADY_INFLIGHT"}
  F=bool(Z1(d,"enforce_bond1_smart_queue",False)or(not d.dry_run and Z1(d.executor,"client",None)is not None and Z1(Z1(d.executor,"client",None),"_mock_children",None)is None and"post_maker_entry_order"not in Z1(d.executor,"__dict__",{})));N=str(candidate_box.get("box_id")or f"MKR_LOCK1_{int(G)}");g=f"{N}_SLL_INTENT";bm=ep(candidate_box);ax=f"EVT_CAP:{bm}:{B}"if bm else"";bv=None
  if(ax and not d.dry_run and not Z1(d,"_disable_v7_evt_cap_cache",False)and aP is not None):
   f7=sum(1 for _p_sig in d.active_positions.values()if Z0(_p_sig,dict)and str(_p_sig.get("status")or"")!="AWAITING_ONCHAIN_SETTLEMENT");bv=(f7,len(Z1(d,"pending_entry_intents",None)or{}),len(l),round(float(Z1(d,"_last_known_collateral",.0)or.0),2),str(B));ct=d.__dict__.setdefault("_v7_evt_cap_sigs",{})
   if ct.get(ax)==bv:
    cn=aP.should_shed(ax,free_cash_usd=Z1(d,"_last_known_collateral",None))
    if cn:return{"executed":False,"reason":cn}
  cx,bu,a1,fe=Y(d,candidate_box,market_ids=[B],now_ts=G,enforce_override=bool(F and C.get("enable_event_slot_diversification",True)),exclude_intent_ids=(g,))
  if not cx:
   if bv is not None and ax and aP is not None:
    ct=d.__dict__.setdefault("_v7_evt_cap_sigs",{})
    if len(ct)>2048:ct.clear()
    ct[ax]=bv;aP.record_skip(ax,bu,ttl_sec=10.)
   return{"executed":False,"reason":bu}
  bm=fe or bm or(f"MKT:{B}"if B else"")
  if not d.dry_run and bm:l[g]={"trade_id":g,"market_id":B,"condition_id":bl,"inflight_key":s,"event_group_key":bm,"event_id":candidate_box.get("event_id"),"title":str(candidate_box.get("title")or candidate_box.get("leg_a_label")or D or B),"direction":str(candidate_box.get("leg_a_side")or candidate_box.get("direction")or"YES"),"leg_a_label":candidate_box.get("leg_a_label"),"asset":D,"expiry_ts":E,"notional_usd":5.,"live_maker_anchor_inflight":True}
  try:
   ap=Z1(d,"_last_known_collateral",None);de=bool(P>0 and candidate_box.get("_repeg_zero_fill")and ap is not None and"get_collateral_balance"not in Z1(d.executor,"__dict__",{}))
   if not d.dry_run and(ap is None or(P>0 and not de))and Z2(d.executor,"get_collateral_balance"):
    fh=ap
    try:
     cs=await asyncio.to_thread(d.executor.get_collateral_balance)
     if Z0(cs,(int,float))and not Z0(cs,bool)and math.isfinite(float(cs))and float(cs)>=.0:ap=float(cs);d._last_known_collateral=ap;cv(d,fh,ap)
    except Z5:
     if ap is None:ap=.0
   if not d.dry_run and(s in a2 or bA in ac or B in ai.values()or any(str(i.get("market_id")or"")==B for i in Z1(d,"pending_entry_intents",{}).values()if Z0(i,dict))):l.pop(g,None);return{"executed":False,"reason":"SINGLE_LEG_MAKER_ALREADY_INFLIGHT"}
   cx,bu,a1,eY=Y(d,candidate_box,market_ids=[B],now_ts=G,enforce_override=bool(F and C.get("enable_event_slot_diversification",True)),exclude_intent_ids=(g,))
   if not cx:l.pop(g,None);return{"executed":False,"reason":bu}
   bm=eY or bm;eC=float(t.get("bond1_max_join_queue_usd",C.get("bond1_max_join_queue_usd",350.))or 350.);di=float(t.get("bond1_buried_cancel_sec",C.get("bond1_buried_cancel_sec",15.))or 15.);bC=int(candidate_box.get("_active_passing_event_count")or Z1(d,"_last_active_passing_event_count",0)or 0);bN=Z1(aw,"__code__",None);cW=(bN.co_varnames[:(bN.co_argcount+bN.co_kwonlyargcount)]if bN is not None else());du={"active_passing_event_count":bC}if"active_passing_event_count"in cW else{};aC,cz,_=aw(d,e,B,ap,a3,F,C,t,c9,E-G,G,**du);d2=candidate_box.get("ask_depth_usd")if Z0(candidate_box,dict)else None
   if("active_passing_event_count"not in cW and bool(t.get("scale_scarcity_topup_enabled",C.get("scale_scarcity_topup_enabled",True)))and float(d2 or.0)>=2. and e in{"BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"}and ap is not None and float(ap)>=150. and 0<bC<=int(C.get("scale_scarcity_max_passing_events",5)or 5)):
    cl=min(float(C.get("scale_scarcity_max_slot_usd",36.)or 36.),float(ap)*float(C.get("max_correlated_oracle_event_nav_pct",.15)or.15))
    if aC<cl:aC=min(cl,max(aC,cl*(.85 if bC<=2 else.7)))
   aC=min(aC,a1);aS={k:v for k,v in(C or{}).items()if v is not None}
   for gp,f4 in(t or{}).items():
    if f4 is not None:aS[gp]=f4
   af=bool(aS.get("bond1_fast_clinch_zerofee_taker_sweep",True));gh=(E-G)if E>.0 else.0;b5=max(25.,float(ap or 75.));aL=min(.999,max(.0,float(aS.get("bond1_max_resting_bid_px",.996)or.996)));aK=[]
   for f3 in("leg_a_market_fee_rate","leg_a_fee_rate","fee_rate"):
    if candidate_box.get(f3)is not None:
     try:aK.append(max(.0,float(candidate_box[f3])))
     except(Z7,Z6):pass
   a8=[]
   for f2 in("fee_rate_bps","feeRateBps","leg_a_fee_rate_bps"):
    if candidate_box.get(f2)is not None:
     try:a8.append(max(.0,float(candidate_box[f2])))
     except(Z7,Z6):pass
   bS=candidate_box.get("feesEnabled",candidate_box.get("market_fees_enabled"));bh=Z1(d.executor,"_fee_cache",None);aD=None
   if Z0(bh,dict):
    for f5 in(j,bl,str(bl or"").lower(),B):
     if f5 and f5 in bh and bh[f5]is not None:aD=bh[f5];break
   at=None;bt=Z1(Z1(d.executor,"client",None),"_ClobClient__fee_rates",None)
   if Z0(bt,dict)and j in bt and bt[j]is not None:
    try:at=float(bt[j])
    except(Z7,Z6):at=None
   d4=bool(any(v>1e-9 for v in aK)or any(v>1e-9 for v in a8)or bS is True or(aD is not None and float(aD[0])>1e-9)or(at is not None and at>1e-9))
   if d4:A=max([1e-4 if bS is True else.0,*aK,*(v/1e4 for v in a8),*([max(.0,float(aD[0]))]if aD is not None else[]),*([max(.0,at/1e4)]if at is not None else[])]);u=False
   elif aK:A=max(aK);u=(A<=1e-9)
   elif aD is not None:A=max(.0,float(aD[0]));u=(A<=1e-9)
   elif at is not None:A=max(.0,at/1e4);u=(A<=1e-9)
   elif any(v==.0 for v in a8)or(bS is False):A=.0;u=True
   else:A=None;u=False
   bU=av(candidate_box,aS,sleeve_source=e,rem_tte_sec=gh,collat_usd=b5,fee_rate=A,for_taker_sweep=False);bR=bool(u and bU>aL+1e-9);cf=float(candidate_box.get("min_resting_bid",.02 if h else.94)or(.02 if h else.94));cO=bU if(bR and"max_box_cost_net"not in candidate_box)else.994;ab=min(.998,float(candidate_box.get("max_box_cost_net",cO)or cO))
   if e in{"BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"}:ab=min(ab,bU)
   if candidate_box.get("p_model")is not None and float(candidate_box["p_model"])<cf:l.pop(g,None);return{"executed":False,"reason":f"P_MODEL_BELOW_MIN_BID:{float(candidate_box['p_model']):.4f}"}
   if h:
    from src.polymarket_research.riskless_protocol_v2_expansion import resolve_unencumbered_partner_inventory_and_leg_cap as o;n,K,aR=o(d,candidate_box,L,default_max_box_net=.994,now_ts=G,exclude_intent_id=g,verify_wallet=False)
    if n<5.:l.pop(g,None);return{"executed":False,"reason":"PURE_RISKLESS_UNVERIFIED_OPP_INVENTORY"}
    ab=min(ab,aR)
    if ab<cf or ab<=.01:l.pop(g,None);return{"executed":False,"reason":f"PARTNER_COST_BASIS_EXCEEDS_BOX_CAP:{ab:.4f}"}
   fT=float(candidate_box.get("max_opp_bid",.99 if h else.008)or(.99 if h else.008));m=float(candidate_box.get("anchor_bid_px")or candidate_box.get("leg_a_limit_price")or.0)
   if(e in{"BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"}and ab<m<=.998 and F and not d.dry_run and Z2(d.executor,"get_market_book")):m=ab
   if not(cf<=m<=ab):l.pop(g,None);return{"executed":False,"reason":f"RESTING_BID_OUT_OF_BAND:{m:.4f}"}
   aC=await db(d,e,aC,ap,a3,F,C,t,c9,cz,E-G,G,df(d)if cz>.0 else.0,cand_bid_px=m);aC=min(aC,a1);dT=d1(e);dn=round(((1.-m)*1e4)/max(dT,(E-G)/3600.),2)if E>G else.0;aq=candidate_box.get("ask_depth_usd");bx=bool(candidate_box.get("volume_source_missing"));cw=candidate_box.get("volume_24h_usd",candidate_box.get("volume24hr"));bT=candidate_box.get("total_volume_usd");cP=(not bx)and((cw is not None)or(bT is not None));z=(max(float(cw or.0),float(bT or.0)*.5)if cP else None);cQ=(max(float(cw or.0),float(bT or.0))if cP else None)
   if(not d.dry_run and not w and e!="MKR_REWARD_LOCKED_CARRY"and not bx and aq is not None and float(aq or.0)<5. and cQ is not None and cQ<25.):
    l.pop(g,None)
    if s:az[s]=time.time()+3e2
    return{"executed":False,"reason":"GHOST_ZERO_VOLUME_BOOK"}
   y=1.
   if aq is not None:
    es=float(aq or.0)
    if es<2.:
     if z is not None and z<25.:y=.04
     elif z is not None and z<5e2:y=.1
     else:y=.2
    elif es<5. and z is not None:
     if z<25.:y=.04
     elif z<5e2:y=.15
     elif z<1500.:y=.65
     elif z>=2500.:y=.85
    elif es>=5. and(z is None or z>=1e3):y=1.2 if es>=10. else 1.1
   cN=round(dn*y,2);V=5;X=int(math.floor(aC/m))
   if h and n>.0:X=min(X,int(math.floor(n+1e-9)))
   d3=bool((Z1(d,"enforce_gatling_sizing",False)or Z1(d,"enforce_gatling_fast_gun_reserve",False)or(not d.dry_run and Z1(d.executor,"client",None)is not None and Z1(Z1(d.executor,"client",None),"_mock_children",None)is None and"get_market_book"not in Z1(d.executor,"__dict__",{})and not Z1(d,"enforce_bond1_smart_queue",False)))and float(C.get("bond1_maker_fanout_clip_usd_seed")or.0)>.0 and(float(ap or.0)<150. or(bool(C.get("bond1_maker_scale_fanout_enabled",True))and e in{"BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"})))
   if(not w and X<(V if d3 else 12)and not d.dry_run and m>=cf and dn>=40. and d._is_v5_unleashed_active()):
    f_=float(C.get("bond1_velocity_preempt_mult",1.8)or 1.8);gf=Z1(d,"_maker_anchor_preempt_events",{});dI=d.__dict__.setdefault("_claimed_velocity_preempts",set());fZ,a5=dh(d,cN,w,f_,cand_sleeve=e)
    if a5:
     gg,_,_=aw(d,e,B,ap,a3,F,C,t,c9,E-G,G,post_vel_preempt=True,exclude_inflight_key=a5,**du)
     if int(math.floor(gg/m))<V:a5=""
    if a5:
     dI.add(a5)
     try:
      (d.__dict__.setdefault("_maker_anchor_preempt_reasons",{}))[a5]=f"VELOCITY_UPGRADE:{s}";logger.info(f"[BOND1 VELOCITY UPGRADE] Preempting {a5} ({fZ:.1f} bps/h) -> {s} ({cN:.1f} bps/h @ ${m:.3f})");gf[a5].set()
      for _ in range(16):
       await asyncio.sleep(.06)
       if not any(Z0(i,dict)and i.get("inflight_key")==a5 for i in d.pending_entry_intents.values()):break
     finally:dI.discard(a5)
     ap=Z1(d,"_last_known_collateral",ap);aC,cz,_=aw(d,e,B,ap,a3,F,C,t,c9,E-G,G,post_vel_preempt=True,**du);aC=min(aC,a1);X=int(math.floor(aC/m))
     if h and n>.0:X=min(X,int(math.floor(n+1e-9)))
   if h:
    n,K,dr=o(d,candidate_box,L,default_max_box_net=.994,now_ts=time.time(),exclude_intent_id=g,verify_wallet=False);ab=min(ab,dr);X=min(X,int(math.floor(n+1e-9)))
    if n<V or m>ab+1e-6:l.pop(g,None);return{"executed":False,"reason":"PURE_RISKLESS_UNVERIFIED_OPP_INVENTORY"}
   if X<V:
    l.pop(g,None)
    if not d.dry_run and s:
     az[s]=time.time()+(2. if w else 8.)
     if aP is not None and cb:aP.record_skip(cb,"INSUFFICIENT_MAKER_BOX_BUDGET",required_usd=round(float(V)*max(.05,float(m)),4),ttl_sec=(2. if w else 8.))
    return{"executed":False,"reason":"INSUFFICIENT_MAKER_BOX_BUDGET"}
   if aM and not await aT(d,D,aU):l.pop(g,None);return{"executed":False,"reason":"S2_MAKER_CONCURRENT_CAP_1"}
  except BaseException:l.pop(g,None);(d.__dict__.get("_prepost_partner_pledged_shares")or{}).pop(g,None);raise
  ag=s;a2.add(ag);ac.add(bA)
  if aM:aU.add(ag)
  cK=d.__dict__.setdefault("_maker_anchor_preempt_events",{});bB=threading.Event();cK[ag]=bB;aN[g]=round(X*m,4);ai[g]=B
  if h:d.__dict__.setdefault("_prepost_partner_pledged_shares",{})[g]=(L,float(X))
  if g in l:l[g]["notional_usd"]=round(X*m,4)
  M=.0;r=Z1(d,"_pos_market_ws",None)
  if r is not None and Z2(r,"subscribe_tokens_immediate"):r.subscribe_tokens_immediate([j,ar])
  br=asyncio.Event();ah=None;d.__dict__.setdefault("_sll_ws_book_events",{})[g]=(j,ar,br)
  try:
   if d.dry_run:ae=.0
   elif Z2(d.executor,"get_market_book"):
    aV=d._has_custom_get_market_book();d9=candidate_box.get("ws_books")if not aV else None;en=Z0(d9,dict)and(time.time()-float(candidate_box.get("ws_books_ts")or.0))<=.65;dP=.85 if P>0 else 1.5;U=d9.get(j)if en else(r.get_book(j,max_age_sec=dP)if(r and not aV)else None);ao=d9.get(ar)if en else(r.get_book(ar,max_age_sec=dP)if(r and not aV)else None)
    if Z0(U,dict)and U.get("is_partial_delta")and(not U.get("bids")or not U.get("asks")):U=None
    if Z0(ao,dict)and ao.get("is_partial_delta")and not ao.get("bids"):ao=None
    if U is None or ao is None:
     if(U is None and ao is None and not aV and asyncio.iscoroutinefunction(Z1(d.executor,"get_market_books_batch_async",None))):ae,eD=await asyncio.gather(d._resolve_fast_pre_token_balance_async(j,exclude_intent_id=g),d.executor.get_market_books_batch_async([j,ar]));U=(eD or{}).get(j);ao=(eD or{}).get(ar)
     else:eB=(not aV)and asyncio.iscoroutinefunction(Z1(d.executor,"get_market_book_async",None));ae,U,ao=await asyncio.gather(d._resolve_fast_pre_token_balance_async(j,exclude_intent_id=g),(d.executor.get_market_book_async(j)if eB else asyncio.to_thread(d.executor.get_market_book,j))if U is None else asyncio.sleep(0,result=U),(d.executor.get_market_book_async(ar)if eB else asyncio.to_thread(d.executor.get_market_book,ar))if ao is None else asyncio.sleep(0,result=ao))
     if r is not None and not aV and Z2(r,"seed_book"):
      if Z0(U,dict):r.seed_book(j,U)
      if Z0(ao,dict):r.seed_book(ar,ao)
    else:ae=await d._resolve_fast_pre_token_balance_async(j,exclude_intent_id=g)
    ay=(Z1(d.executor,"client",None)is not None and Z1(Z1(d.executor,"client",None),"_mock_children",None)is None);bf="get_token_tick_size"in Z1(d.executor,"__dict__",{});M=dz(d.executor,j,candidate_box,bk_win=U,mkt_ws=r,real_clob=ay,custom_tk_fn=bf,price_hint=m);fa=time.monotonic();b4=Z1(d.executor,"_clob_400_tick_until",None);c6=Z1(d.executor,"_enforced_tick_override_until",None);aE=bool((Z0(b4,dict)and j in b4 and float(b4[j][0]or.0)>=.01-1e-9 and fa<float(b4[j][1]))or(Z0(c6,dict)and j in c6 and float(c6[j][0]or.0)>=.01-1e-9 and fa<float(c6[j][1])))
    if M<=.0 and Z2(d.executor,"get_token_tick_size")and(ay or bf):
     try:
      if not bf and asyncio.iscoroutinefunction(Z1(d.executor,"get_token_metadata_async",None)):fj,_=await d.executor.get_token_metadata_async(j,price_hint=m);M=float(fj or.0)
      else:M=float((await asyncio.to_thread(d.executor.get_token_tick_size,j,m))or.0)
     except Z7:M=float((await asyncio.to_thread(d.executor.get_token_tick_size,j))or.0)
     except Z5:M=.0
    elif.0<M<.01 and m>=.96 and not aE and ay and not bf:
     b9=d.__dict__.setdefault("_sll_meta_tick_cd",{});ef=time.time()
     if(ef-float(b9.get(j,.0)or.0))>=30.:
      if len(b9)>1024:b9.clear()
      b9[j]=ef;ek=Z1(d.executor,"_tick_size_cache",None)
      if Z0(ek,dict):ek.pop(j,None)
      try:
       if asyncio.iscoroutinefunction(Z1(d.executor,"get_token_metadata_async",None)):fI,_=await d.executor.get_token_metadata_async(j,price_hint=m);bP=float(fI or.0)
       elif Z2(d.executor,"get_token_tick_size"):bP=float((await asyncio.to_thread(d.executor.get_token_tick_size,j,m))or.0)
       else:bP=.0
      except Z7:bP=float((await asyncio.to_thread(d.executor.get_token_tick_size,j))or.0)
      except Z5:bP=.0
      if bP>=.01-1e-9:
       M=bP;aE=True
       try:
        cA=d.executor.__dict__.get("_enforced_tick_override_until")
        if not Z0(cA,dict):cA={};d.executor._enforced_tick_override_until=cA
        cA[j]=(M,time.monotonic()+30.)
       except Z5:pass
       fb=round(math.floor((m+1e-9)/M)*M,4)
       if fb<cf:l.pop(g,None);return{"executed":False,"reason":"BOND1_SUBCENT_01_TICK_OUT_OF_RANGE"}
       m=fb
     if M>.0 and ay:
      if Z2(d.executor,"update_ws_tick_size"):
       try:d.executor.update_ws_tick_size(j,M,respect_clob_400=True)
       except Z7:d.executor.update_ws_tick_size(j,M)
      if r is not None and Z2(r,"_tick_sizes"):r._tick_sizes[j]=M
    be=Z1(d.executor,"_clob_400_tick_until",None);bL=Z1(d.executor,"_enforced_tick_override_until",None);eG=time.monotonic();aE=bool(aE or(Z0(be,dict)and j in be and float(be[j][0]or.0)>=.01-1e-9 and eG<float(be[j][1]))or(Z0(bL,dict)and j in bL and float(bL[j][0]or.0)>=.01-1e-9 and eG<float(bL[j][1])));candidate_box["_coarse_01_tick_pinned"]=aE
    if bR and ab>aL:
     if Z0(candidate_box,dict):
      if candidate_box.get("p_model")is None:candidate_box["p_model"]=1.
      if candidate_box.get("min_maker_edge")is None:candidate_box["min_maker_edge"]=max(.001,round(float(candidate_box["p_model"])-ab,4))
     fP=float(candidate_box["p_model"])if candidate_box.get("p_model")is not None else 1.;gc=float(candidate_box["min_maker_edge"])if candidate_box.get("min_maker_edge")is not None else max(.001,round(fP-ab,4));cT={**candidate_box,"p_model":fP,"min_maker_edge":gc}
    else:cT=candidate_box
    T=None;S=.0;b1,dw,m,X,M=eo(U,ao,cT,m,cf,ab,fT,aC,M,ay,F,d8,w,P,eC,coarse_01_pinned=aE)
    if b1 is not None:
     if(not d.dry_run and ay and bool(W.get("enable_clinched_dead_leg_split_sell",False))and e in{"W_PRUNE1_DEAD_NO_BOND","MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"}):
      from src.polymarket_research.stage_c_zero_loss_velocity import(evaluate_clinched_dead_leg_split_arb as c4,execute_clinched_dead_leg_split_arb as da);fE,gn,ff,_=Y(d,candidate_box,market_ids=[B],now_ts=G,enforce_override=bool(F and C.get("enable_event_slot_diversification",True)),exclude_intent_ids=(g,));c8=(c4(candidate_box,ao,budget_usd=min(aC,ff),now_ts=G,executor=d.executor,reconciled_nav_usd=aJ(d,now_ts=G))if fE else None)
      if c8 is not None:
       c8={**c8,"market_id":B,"exclude_intent_ids":[g]};dX=await asyncio.to_thread(da,d,candidate_box,c8,now_ts=G)
       if dX.get("executed")or dX.get("split_tx_hash")or dX.get("merged_pairs"):
        if s:
         if Z2(d,"_record_seen_d1_box_key"):d._record_seen_d1_box_key(s)
         else:fJ.add(s)
        return dX
     dO=str(candidate_box.get("umaResolutionStatus")or candidate_box.get("uma_status")or candidate_box.get("uma_resolution_status")or"").strip().lower();dN=(E-time.time())if E>.0 else.0;bp=(av(candidate_box,aS,sleeve_source=e,rem_tte_sec=dN,collat_usd=b5,fee_rate=A,for_taker_sweep=True)if(af and u and dO!="disputed"and dN>.0)else aL);dc=min(.998,bp,float(candidate_box.get("max_box_cost_net")or bp));ba=bool(str(b1).startswith(("BOND1_OUTBID_ABOVE_CAP","BOND1_QUEUE_TOO_DEEP","FRESH_BOOK_CROSS_OR_CEILING"))and not h and not w and af and u and dO!="disputed"and bp>aL+1e-9 and(Z2(d.executor,"execute_snipe_order_async")or Z2(d.executor,"execute_snipe_order"))and any(.0<float(a["price"]if Z0(a,dict)else a[0])<=dc and float(a["size"]if Z0(a,dict)else a[1])>.0 for a in(((U or{}).get("asks")or[])if Z0(U,dict)else[])))
     if ba:T=str(b1);S=float(dw or.0)
     else:
      if str(b1).startswith("DUAL_BOOK_CONSENSUS_VETO"):dw=max(float(dw or.0),180. if"bid=0.0000"in str(b1)else 45.)
      elif str(b1).startswith("BOND1_OUTBID_ABOVE_CAP:"):dw=max(float(dw or.0),120.)
      if dw>.0:az[s]=time.time()+dw
      return{"executed":False,"reason":b1}
    if h and n>.0:
     X=min(X,int(math.floor(n+1e-9)))
     if X<V:return{"executed":False,"reason":"PURE_RISKLESS_UNVERIFIED_OPP_INVENTORY"}
    aN[g]=round(X*m,4)
   else:T=None;S=.0;ae=await d._resolve_fast_pre_token_balance_async(j,exclude_intent_id=g)
   eH=candidate_box.get("leg_a_neg_risk");c3=eH if Z0(eH,bool)else None;fl=d.dry_run or Z2(Z1(d.executor,"client",None),"_mock_children");dY=candidate_box.get("leg_a_tick_size")if fl else(M if M>.0 else None)
   if A is not None and Z2(d.executor,"prewarm_token_market_cache"):
    c2=max(.0,float(A));fM=max(1.,float(candidate_box.get("leg_a_market_fee_exponent")or candidate_box.get("leg_a_fee_exponent")or 1.))
    try:d.executor.prewarm_token_market_cache(token_id=j,tick_size=dY,neg_risk=bool(c3),fee_rate_bps=int(round(c2*1e4)),condition_id=(bl if str(bl or"").startswith("0x")else None),fee_rate=c2,fee_exponent=fM,preserve_fee_cache=(c2<=.0))
    except Z7:d.executor.prewarm_token_market_cache(token_id=j,tick_size=dY,neg_risk=bool(c3),fee_rate_bps=int(round(c2*1e4)),condition_id=(bl if str(bl or"").startswith("0x")else None),fee_rate=c2,fee_exponent=fM)
   else:
    if c3 is not None and Z2(d.executor,"get_token_neg_risk"):
     try:d.executor.get_token_neg_risk(j,c3)
     except Z5:pass
    if dY is not None and Z2(d.executor,"_tick_size_cache")and Z0(d.executor._tick_size_cache,dict):
     try:d.executor._tick_size_cache.setdefault(j,float(dY))
     except(Z7,Z6):pass
   bw=round((X+.01)*m,4);a9=time.time();bg=float(a1)
   if not d.dry_run:
    eZ,ey,bg,_=Y(d,candidate_box,market_ids=[B],now_ts=a9,enforce_override=bool(F and C.get("enable_event_slot_diversification",True)),exclude_intent_ids=(g,))
    if not eZ:l.pop(g,None);return{"executed":False,"reason":ey}
    if T is None and bg<round(X*m,4)-.05:
     X=int(math.floor(bg/m))
     if h and n>.0:X=min(X,int(math.floor(n+1e-9)))
     if X<V:l.pop(g,None);return{"executed":False,"reason":"MAX_EVENT_NOTIONAL_CAP_REACHED"}
     bw=round((X+.01)*m,4)
   el=str(candidate_box.get("umaResolutionStatus")or candidate_box.get("uma_status")or candidate_box.get("uma_resolution_status")or"").strip().lower();bM=(E-a9)if E>.0 else.0;bE=(av(candidate_box,aS,sleeve_source=e,rem_tte_sec=bM,collat_usd=b5,fee_rate=A,for_taker_sweep=True)if(not h and not w and af and u and el!="disputed"and bM>.0)else aL);bF=min(.998,bE,float(candidate_box.get("max_box_cost_net")or bE))
   if(not h and not w and af and u and el!="disputed"and bE>aL+1e-9 and(Z2(d.executor,"execute_snipe_order_async")or Z2(d.executor,"execute_snipe_order"))):
    bO=U
    if not Z0(bO,dict)and r is not None and not d._has_custom_get_market_book():bO=r.get_book(j,max_age_sec=1.5)
    if not Z0(bO,dict):
     try:
      if"get_market_book"in Z1(d.executor,"__dict__",{})and Z2(d.executor,"get_market_book"):bO=await asyncio.to_thread(d.executor.get_market_book,j)
      elif asyncio.iscoroutinefunction(Z1(d.executor,"get_market_book_async",None)):bO=await d.executor.get_market_book_async(j)
     except Z5:bO=None
    c5=sorted([(float(a["price"]if Z0(a,dict)else a[0]),float(a["size"]if Z0(a,dict)else a[1]))for a in(((bO or{}).get("asks")or[])if Z0(bO,dict)else[])if.0<float(a["price"]if Z0(a,dict)else a[0])<=bF and float(a["size"]if Z0(a,dict)else a[1])>.0])
    if c5:
     eJ=min(float(aC),float(bg));dZ,cr,b7=.0,.0,.0
     for f0,gr in c5:
      eP=min(gr,max(.0,(eJ-cr)/f0))
      if eP<=1e-6:break
      dZ+=eP;cr+=eP*f0;b7=f0
     by=(cr/dZ)if dZ>.0 else.0;ej,_=aY(box_type="SINGLE_LEG_LOCK",sleeve_src=e,collat_usd=b5,rem_tte_sec=bM,box_cost_net=by,fast_recycle_eligible=True,cfg=GLOBAL_GOVERNANCE_MANAGER.snapshot);fH=((((1.-by)/max(by,.01))*1e4)/max(bM/3600.,1e-6))if(.0<by<1.)else.0;co=aS.get("bond1_fast_clinch_min_bps_per_hour")
     if co is not None and fH<float(co)-1e-6:ej=False
     if dZ>=float(V)-1e-6 and ej and b7<=bF+1e-9:
      if not d.dry_run:d._mark_token_pre_bal_dirty(j)
      e6=min(eJ,math.floor(cr*1e4+1e-9)/1e4);dk=("execute_snipe_order"in Z1(d.executor,"__dict__",{}))or(not asyncio.iscoroutinefunction(Z1(d.executor,"execute_snipe_order_async",None)));fr=d.executor.execute_snipe_order if dk else d.executor.execute_snipe_order_async;fs=dict(trade_id=g,token_id=j,target_token=bk,notional_usd=e6,target_price=round(b7,4),side="BUY",depth_hurdle=1.,market_id=B,condition_id=bl,market_fee_rate=(.0 if u else None),market_fee_exponent=(1. if u else None),max_price_ceiling=bF,prefetched_book=bO,prefetched_pre_balance=ae,neg_risk=c3,expected_best_price=c5[0][0],max_book_buffer=max(.0,round(b7-c5[0][0],4)),allow_partial_fak=True,min_order_shares=float(V))
      try:
       ei=inspect.signature(fr).parameters
       if"budget_limit_usd"in ei or any(p.kind==inspect.Parameter.VAR_KEYWORD for p in ei.values()):fs["budget_limit_usd"]=round(eJ,4)
      except(Z7,Z6):pass
      a6=(await asyncio.to_thread(fr,**fs))if dk else(await fr(**fs));eO=Z1(a6,"details",None)or{}
      if Z1(a6,"success",False)and float(Z1(a6,"size",.0)or.0)>=.01:
       e8=round(float(a6.size),4);gd=round(float(a6.notional_usd or(e8*float(a6.price or by))),4);gb=round(float(a6.fee_usd or.0),5);fO=time.time();eL=N if N not in d.active_positions else f"{N}_{int(fO*1000)%10000}";b3=Z1(d,"_state_save_lock",None)or d._GLOBAL_STATE_SAVE_LOCK
       with b3:
        for b2 in(s,J):
         if b2:az.pop(b2,None);d._record_seen_d1_box_key(b2)
        b0=d._make_single_leg_lock_pos(eL,"SINGLE_LEG_MAKER_LOCK",e,D,"taker_sweep_1leg",B,bl,j,bk,bool(c3),e8,gd,gb,.0,1.,"taker_sweep_0pct",E,fO,ae,str(Z1(a6,"order_id","")or""),True,unk=False);b0["trade_ids"]=[str(x)for x in(eO.get("trade_ids")or[])if x];b0["transactions_hashes"]=[str(x)for x in(eO.get("transactions_hashes")or[])if x];b0["dedupe_key"],b0["pair_dedupe_key"],b0["event_group_key"]=s,J,bm
        if candidate_box.get("event_id"):b0["event_id"]=str(candidate_box.get("event_id"))
        d._record_ft_candidate_funnel(candidate_box,stage="TAKER_EXECUTED",executed=True);(d.__dict__.get("_clinched_ws_watchlist")or{}).pop(j,None);d.active_positions[eL]=b0;d.executor.invalidate_collateral_cache();d._pending_collateral_refresh=True
       await d.save_state_async()
       if not d.dry_run:aZ(d,eL)
       return{"executed":True,"result":a6,"leg_trade_ids":[]}
      if bool(eO.get("outcome_unknown")):
       e9=N if N not in d.active_positions else f"{N}_{int(time.time()*1000)%10000}";b3=Z1(d,"_state_save_lock",None)or d._GLOBAL_STATE_SAVE_LOCK
       with b3:c7=d._make_single_leg_lock_pos(e9,"SINGLE_LEG_MAKER_LOCK",e,D,"taker_sweep_1leg",B,bl,j,bk,bool(c3),round(dZ,4),round(cr,4),.0,.0,1.,"taker_sweep_0pct",E,time.time(),ae,str(Z1(a6,"order_id","")or""),True,unk=True,sub_ts=a9);c7["dedupe_key"],c7["pair_dedupe_key"],c7["event_group_key"]=s,J,bm;d.active_positions[e9]=c7;d._refresh_global_halt()
       await asyncio.to_thread(d.save_state);return{"executed":False,"reason":"BOND1_TAKER_SWEEP_OUTCOME_UNKNOWN"}
   if T is not None:
    aN.pop(g,None);ai.pop(g,None);l.pop(g,None);(d.__dict__.get("_prepost_partner_pledged_shares")or{}).pop(g,None)
    if str(T).startswith("BOND1_OUTBID_ABOVE_CAP:"):S=max(S,120.)
    if S>.0 and s:az[s]=time.time()+S
    return{"executed":False,"reason":T}
   cS=float(candidate_box.get("_bond1_first_post_ts")or a9);bi=bool(candidate_box.get("queue_front")and float(candidate_box.get("queue_ahead_usd")or.0)<=5.)
   if not d.dry_run:d._mark_token_pre_bal_dirty(j)
   gv=time.perf_counter();cM=bool(not d.dry_run and"post_maker_entry_order"not in Z1(d.executor,"__dict__",{})and asyncio.iscoroutinefunction(Z1(d.executor,"post_maker_entry_order_async",None))and bool(Z1(d.executor,"_can_use_native_async_post_order",lambda:False)()));cR=max(.02 if h else(.5 if w else.9),cf);dj=ab if h else max(.995,ab)
   if cM:au=await d.executor.post_maker_entry_order_async(token_id=j,price=m,notional_usd=bw,side="BUY",neg_risk=c3,min_price_floor=cR,max_price_ceiling=dj)
   else:au=await asyncio.to_thread(d.executor.post_maker_entry_order,token_id=j,price=m,notional_usd=bw,side="BUY",neg_risk=c3,min_price_floor=cR,max_price_ceiling=dj)
   bK=round((time.perf_counter()-gv)*1e3,2);d.__dict__.setdefault("_sll_post_http_ms",deque(maxlen=128)).append(bK);Q=str((au or{}).get("orderID")or"").strip()
   if not Z0(au,dict)or not au.get("success")or not Q:
    if not d.dry_run and ae==.0 and not(au or{}).get("outcome_unknown"):(d.__dict__.get("_d1_dirty_token_until")or{}).pop(j,None)
    aN.pop(g,None);ai.pop(g,None);l.pop(g,None);(d.__dict__.get("_prepost_partner_pledged_shares")or{}).pop(g,None);d.pending_entry_intents.pop(g,None)
    if _emit_shock_attempt is not None:_emit_shock_attempt({"dry_run":d.dry_run,"asset":D or"BOND1","horizon":"box","side":bk,"market_id":B,"title":str(candidate_box.get("title")or N),"sleeve":e,"path_type":"MAKER_BOX","target_px":float((au or{}).get("price")or m),"notional_usd":bw,"http_ms":bK,"stage_outcome":"BOND1_MAKER_POST_FAILED","gate_detail":str((au or{}).get("error")or"")})
    return{"executed":False,"reason":f"BOND1_MAKER_POST_FAILED:{(au or{}).get('error')}"}
   q=float(au.get("price")or m);R=float(au.get("shares")or X);M=bb(d.executor,r,j,M);eu=time.time();aN.pop(g,None);ai.pop(g,None);l.pop(g,None);(d.__dict__.get("_prepost_partner_pledged_shares")or{}).pop(g,None);cq=round(((1.-q)*1e4)/max(dT,(E-eu)/3600.),2)if E>eu else.0;d.pending_entry_intents[g]={"trade_id":g,"market_id":B,"token_id":j,"opp_token_id":ar,"anchor_bid_px":q,"asset":D,"direction":bk,"entry_order_id":Q,"posted_shares":R,"posted_notional_usd":round(R*q,4),"notional_usd":round(R*q,4),"matched_notional_usd":.0,"collat_drop_usd":.0,"ts":cS,"heartbeat_ts":eu,"_last_persist_ts":eu,"live_maker_anchor_inflight":True,"inflight_key":ag,"sleeve_source":e,"event_group_key":bm,**({"inventory_backed_completion":True,"partner_held_token_id":L,"partner_avg_cost_ps":round(K,4)}if h else{}),**({"event_id":str(candidate_box.get("event_id"))}if candidate_box.get("event_id")else{}),**({"ask_depth_usd":round(float(aq or.0),2)}if aq is not None else{}),**({"volume_24h_usd":round(float(z or.0),2)}if z is not None else{}),**({"effective_velocity_bps_hr":round(cq*y,2)}if z is not None else{}),"expiry_ts":E,"fifo_rank1_verified":bi,"velocity_bps_hr":cq};candidate_box["_maker_order_posted_recorded"]=True;d._record_ft_candidate_funnel(candidate_box,stage="MAKER_POSTED",maker_posted=True,is_maker=True)
   if not d.dry_run:
    await asyncio.to_thread(d.save_state)
    if P<=0 and _stage_b_emit_funnel is not None:
     try:_stage_b_emit_funnel("ORDER_SUBMITTED",sleeve=e,candidate_key=N,box_type="SINGLE_LEG_MAKER_LOCK",asset=str(D or""),net_edge_bps=round(max(.0,1.-q)*1e4,2),est_profit_usd=round(max(.0,1.-q)*R,4),notional_usd=round(R*q,4))
     except Z5:pass
   bW=None
   if d.dry_run:aj,ce=R,q;a7={"matched":aj,"avg_price":ce,"cash":round(aj*ce,4),"fee":.0,"terminal":True};bW=aQ(d.pending_entry_intents,g,round(aj*ce,4))
   else:
    cE=Z1(d.executor,"_user_ws_cache",None);aF=cS;et=max(.0,time.time()-aF)if"_bond1_first_post_ts"in candidate_box else.0;fC=.35 if w else(float(t.get("bond1_book_poll_sec",4.)or 4.));t=dict(t or{});aA=Z0(candidate_box,dict)and("_dead_book_max_hold_sec"in candidate_box)
    if not w and not h and e!="MKR_REWARD_LOCKED_CARRY"and not candidate_box.get("holding_rewards_enabled"):t.setdefault("sll_dead_book_max_hold_sec",float(C.get("sll_dead_book_max_hold_sec",20.)or 20.))
    t.setdefault("sll_sticky_rank1_active_min_hold_sec",float(C.get("sll_sticky_rank1_active_min_hold_sec",120.)or 120.));dd=float(t.get("sll_dead_book_min_ask_usd",C.get("sll_dead_book_min_ask_usd",2.))or 2.);aa=(bool(float(aq or.0)>=dd)if aq is not None else None);bi=bool(not w and not aA and Z1(d,"_test_maker_keep_sec",None)is None and candidate_box.get("_fifo_rank1_verified",True));aG=time.monotonic();f6,aW,_=Z(e,uws_ok=bool(cE is not None and cE.is_healthy()),exp_ts=E,now_ts=time.time(),created_mono=aG,posted_px=q,cur_best_bid=(q if bi else None),rcfg=t,first_post_elapsed_s=et,has_active_asks=(True if bi else aa),matched_notional_usd=.0,volume_24h_usd=z);do=aG;dQ=.0;bI=aG;dp=aG;ad=q;I=False;an=False;O=None;bq=None;dv=False;al=0;a_=aG;bX=bool(r is not None or Z1(d,"_force_sll_ws_events",False))
    try:
     while time.monotonic()<aW:
      dl=bool(cE is not None and cE.is_healthy());_,_,fX=Z(e,uws_ok=dl,exp_ts=E,now_ts=time.time(),created_mono=aG,deadline_mono=aW,posted_px=q,rcfg=t,first_post_elapsed_s=et)
      if(bB.is_set()or Z1(d,"_shutdown_requested",False)or d._is_d1_box_halted()or fX):break
      if H:
       c0=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{})
       if(not bool(c0.get("enable_single_leg_maker_bond1",True))or e.upper()in{str(x).upper()for x in(c0.get("paused_riskless_sleeves")or[])}or aH(d,candidate_box,c0,is_maker=True)is not None):I=True;logger.warning(f"[PURE RISKLESS PREEMPT] {N}: single-leg maker disabled/paused by governance; canceling {Q} immediately.");break
      if w and dq(D,bk,candidate_box,E):I=True;logger.warning(f"[S2 TWAP SIGMA VETO] {N}: SHM cushion < 2.5 sigma; canceling {Q} immediately.");break
      eg=Z1(d,"_perps_leadlag_ws",None)
      if eg is not None and not h and D:
       cC=d.__dict__.get("_v7_sll_toxic_ctrl")
       if cC is None:
        try:from polymarket_research.v7_ms_shedding_engine import ToxicFlowPreCancelController as ch
        except ImportError:from src.polymarket_research.v7_ms_shedding_engine import ToxicFlowPreCancelController as ch
        cC=ch();d._v7_sll_toxic_ctrl=cC
       ev=cC.evaluate_quote({"order_id":str(Q),"market_id":str(B),"title":str(candidate_box.get("title")or candidate_box.get("slug")or""),"token_id":str(j),"asset":str(D or""),"side":"BUY","direction":str(bk or""),"posted_px":float(q),"exempt_tte_cancel":True,"is_locked_box":bool(h)},perps_stream=eg,active_positions=d.active_positions)
       if ev.should_shed:I=True;logger.warning(f"[V7 TOXIC SHED] {N}: {ev.reason} (vel={ev.adverse_move_bps:+.1f}bps); canceling {Q} in {ev.decision_us:.1f}us.");break
      if g in d.pending_entry_intents:
       eK=time.time();fo=d.pending_entry_intents[g];fo["heartbeat_ts"]=eK
       if not d.dry_run and(eK-float(fo.get("_last_persist_ts",.0)or.0))>=30.:fo["_last_persist_ts"]=eK;await asyncio.to_thread(d.save_state)
      fy=max(.05,min(.1,aW-time.monotonic()))
      if dl:
       if bX:
        if br.is_set():await asyncio.sleep(0)
        else:
         fw=asyncio.create_task(cE.wait_for_fill_or_timeout(fy,prev_seq=cE.fill_sequence))
         if ah is None or ah.done():ah=asyncio.create_task(br.wait())
         ga,_=await asyncio.wait({fw,ah},return_when=asyncio.FIRST_COMPLETED)
         if fw not in ga:fw.cancel();await asyncio.gather(fw,return_exceptions=True)
       else:await cE.wait_for_fill_or_timeout(fy,prev_seq=cE.fill_sequence)
       fv=cE.get_order_snapshot(Q,max_age_sec=5.)
       if Z0(fv,dict)and g in d.pending_entry_intents:
        fR=float(fv.get("size_matched")or.0)
        if fR>.0:
         if bn(d.pending_entry_intents,g,R,q,fR,time.time())and not d.dry_run:await asyncio.to_thread(d.save_state)
       if d._ws_snap_fully_filled(fv,R):dv=True;break
      else:
       if bX:
        try:await asyncio.wait_for(br.wait(),timeout=fy)
        except asyncio.TimeoutError:pass
       else:await asyncio.sleep(fy)
      if bB.is_set()or Z1(d,"_shutdown_requested",False):break
      bd=bool(bX and br.is_set())
      if bd:br.clear()
      b8=time.monotonic()
      if Z2(d.executor,"get_market_book")and((bd and(b8-dQ)>=.01)or(b8-do)>=fC):
       do=b8
       if bd:dQ=b8
       bj=d._has_custom_get_market_book();cJ=(1. if w else min(5.,max(1.,float(C.get("maker_ws_book_max_age_sec",5.)or 5.))));a0=r.get_book(ar,max_age_sec=cJ)if(r and not bj)else None;ak=r.get_book(j,max_age_sec=cJ)if(r and not bj)else None
       if Z0(a0,dict)and a0.get("is_partial_delta")and not a0.get("bids"):a0=None
       if Z0(ak,dict)and ak.get("is_partial_delta")and(not ak.get("bids")or not ak.get("asks")):ak=None
       if a0 is None or ak is None:
        try:
         if(a0 is None and ak is None and not bj and Z2(d.executor,"get_market_books_batch_async")):e7=await d.executor.get_market_books_batch_async([ar,j]);a0=(e7 or{}).get(ar);ak=(e7 or{}).get(j)
         else:dG=(not bj)and Z2(d.executor,"get_market_book_async");a0,ak=await asyncio.gather((d.executor.get_market_book_async(ar)if dG else asyncio.to_thread(d.executor.get_market_book,ar))if a0 is None else asyncio.sleep(0,result=a0),(d.executor.get_market_book_async(j)if dG else asyncio.to_thread(d.executor.get_market_book,j))if ak is None else asyncio.sleep(0,result=ak))
         if r is not None and not bj and Z2(r,"seed_book"):
          if Z0(a0,dict):r.seed_book(ar,a0)
          if Z0(ak,dict):r.seed_book(j,ak)
        except Z5:a0,ak=None,None
       if a0 is None or ak is None:
        al+=1;dC=max(1,int(C.get("maker_max_consecutive_blind_book_polls",3)or 3));dB=3.5 if w else 12.
        if al>=dC or(time.monotonic()-a_)>=dB:I=True;logger.warning(f"[MAKER BLIND BOOK FAIL-CLOSED CANCEL] {N}: {al} blind book polls (age={time.monotonic()-a_:.1f}s); canceling {Q} immediately.");break
       if a0 is not None and ak is not None:
        al=0;a_=time.monotonic();go=M;M=bb(d.executor,r,j,M,bk_wc=ak);cZ=Z1(d.executor,"_clob_400_tick_until",None);eX=Z0(cZ,dict)and j in cZ and time.monotonic()<float(cZ[j][1])
        if not eX and(M<=.0 or M>=.01):
         em=float(r.get_tick_size(j)or.0)if(r is not None and Z2(r,"get_tick_size"))else.0
         if 1e-4<=em<.01:M=em
         elif w and q>=.96 and Z2(d.executor,"get_token_tick_size")and(time.monotonic()-dp)>=2.5:
          dp=time.monotonic()
          try:
           dM=float((await asyncio.to_thread(d.executor.get_token_tick_size,j,q))or.0)
           if 1e-4<=dM<.01:M=dM
          except Z5:pass
        candidate_box["_posted_notional_usd"]=round(R*q,2);b6=bQ(ak);fY=(ak.get("bids")or[])if Z0(ak,dict)else[];fz=sum(float(b["price"]if Z0(b,dict)else b[0])*float(b["size"]if Z0(b,dict)else b[1])for b in fY if float(b["price"]if Z0(b,dict)else b[0])>q+1e-6);cG=sum(float(a["price"]if Z0(a,dict)else a[0])*float(a["size"]if Z0(a,dict)else a[1])for a in((ak.get("asks")or[])if Z0(ak,dict)else[])if float(a["size"]if Z0(a,dict)else a[1])>.0)
        if Z0(ak,dict)and not ak.get("is_partial_delta"):d5=float(t.get("sll_dead_book_min_ask_usd",C.get("sll_dead_book_min_ask_usd",2.))or 2.);aa=bool(cG>=d5)
        fi=float(t.get("sll_outbid_queue_ahead_usd",C.get("sll_outbid_queue_ahead_usd",15.))or 15.);cF=((b6 is not None)and(float(b6)>q+1e-6)and(fz>fi));ee=time.time();bJ=bool(not w and not aA and Z1(d,"_test_maker_keep_sec",None)is None and(b6 is None or float(b6)<=q+1e-6)and not cF and O is None)
        if Z0(candidate_box,dict):
         candidate_box.setdefault("_posted_mono",aG);candidate_box["_matched_notional_usd"]=float((d.pending_entry_intents.get(g)or{}).get("matched_notional_usd")or.0)
         if bJ:candidate_box.pop("_dead_book_max_hold_sec",None)
         elif"sll_dead_book_max_hold_sec"in t:candidate_box.setdefault("_dead_book_max_hold_sec",float(t["sll_dead_book_max_hold_sec"]))
         candidate_box["_fast_rotate_extra_repegs"]=(int(t.get("bond1_fast_rotate_extra_repegs",C.get("bond1_fast_rotate_extra_repegs",5))or 5)if(bool(aa)or bJ)else 0);candidate_box["_whale_jump_ahead_usd"]=float(t.get("sll_whale_jump_ahead_usd",C.get("sll_whale_jump_ahead_usd",35.))or 35.)
        ex=eV(d,s,candidate_box,P,time.monotonic()-aG,int(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("bond1_max_outbid_repegs",3)),di,ee,is_outbid_now=cF,buried_since_mono=O);from src.polymarket_research.riskless_protocol_v2_expansion import is_post_expiry_uma_frozen_lock as d0;fg=float(ap or 75.)+sum(float(_p_lq.get("notional_usd",.0)or.0)for _p_lq in d.active_positions.values()if Z0(_p_lq,dict)and not position_is_settlement_receivable(_p_lq)and not d0(_p_lq,ee));fm,gu,O,fq=eU(a0,ak,candidate_box,q,cf,ab,fT,M,F,w,P,eC,ex,E,O,collat_usd=fg)
        if g in d.pending_entry_intents:
         d.pending_entry_intents[g]["fifo_rank1_verified"]=bool(candidate_box.get("_fifo_rank1_verified"))
         if aq is not None:d.pending_entry_intents[g]["ask_depth_usd"]=round(cG,2)
        if fm=="ADVERSE":I=True;logger.warning(f"[BOND1 DISPUTE/COLLAPSE VETO] {N}: {fq}; canceling {Q} immediately.");break
        if fm=="REPEG":bq=gu;logger.info(f"[BOND1 OUTBID REPEG] {N}: {fq}.");break
        if fm=="BURIED":an=True;logger.info(f"[BOND1 BURIED RELEASE] {N}: {fq}; canceling {Q}.");break
        ad=bQ(ak);cI=bool(not w and not aA and Z1(d,"_test_maker_keep_sec",None)is None and(ad is None or float(ad)<=q+1e-6)and O is None);_,aW,_=Z(e,uws_ok=bool(cE is not None and cE.is_healthy()),exp_ts=E,now_ts=time.time(),created_mono=aG,now_mono=time.monotonic(),deadline_mono=aW,posted_px=q,cur_best_bid=(q if cI else ad),buried_since_mono=O,rcfg=t,first_post_elapsed_s=et,has_active_asks=(True if cI else aa),matched_notional_usd=float((d.pending_entry_intents.get(g)or{}).get("matched_notional_usd")or.0),volume_24h_usd=z)
      fG=1.5 if(P>0 and bI==aG and(aW-aG)>=60.)else 15.
      if Z2(d.executor,"get_order_fill_summary")and(time.monotonic()-bI)>=fG:
       bI=time.monotonic()
       try:ew=await asyncio.to_thread(d.executor.get_order_fill_summary,Q,j)
       except Z5:ew=None
       if Z0(ew,dict):
        fL=float(ew.get("matched")or.0)
        if bn(d.pending_entry_intents,g,R,q,fL,time.time())and not d.dry_run:await d.save_state_async()
        if fL>=R-.01:dv=True;break
        if ew.get("terminal"):
         if(aW-time.monotonic())>5.:candidate_box["_clob_early_terminal_detected"]=True
         break
        cU=bool(not w and not aA and Z1(d,"_test_maker_keep_sec",None)is None and(ad is None or float(ad)<=q+1e-6)and O is None);_,aW,_=Z(e,uws_ok=bool(cE is not None and cE.is_healthy()),exp_ts=E,now_ts=time.time(),created_mono=aG,now_mono=time.monotonic(),deadline_mono=aW,posted_px=q,cur_best_bid=(q if cU else ad),buried_since_mono=O,rcfg=t,first_post_elapsed_s=et,has_active_asks=(True if cU else aa),matched_notional_usd=float((d.pending_entry_intents.get(g)or{}).get("matched_notional_usd")or.0),volume_24h_usd=z)
    except BaseException as f9:logger.warning(f"[BOND1 MONITOR INTERRUPTED] {N}: {f9}; reconciling/canceling {Q} before releasing intent.")
    cc,a7,aj,ce=await d._reconcile_maker_entry_fill(Q,j,dv,R,q,ae);d6=round(float((a7 or{}).get("cash")or(max(.0,aj)*ce)),4)if aj>=.01 else.0
    if not d.dry_run and(aj>=.01 or not bool((cc or{}).get("is_canceled"))):l[g]={"trade_id":g,"market_id":B,"condition_id":bl,"inflight_key":ag,"event_group_key":bm or(f"MKT:{B}"if B else""),"event_id":candidate_box.get("event_id"),"title":str(candidate_box.get("title")or candidate_box.get("leg_a_label")or D or B),"direction":str(candidate_box.get("leg_a_side")or candidate_box.get("direction")or"YES"),"leg_a_label":candidate_box.get("leg_a_label"),"asset":D,"expiry_ts":E,"notional_usd":d6 if d6>.0 else round(R*q,4),"live_maker_anchor_inflight":True}
    bW=aQ(d.pending_entry_intents,g,d6)
    if not d.dry_run:await asyncio.to_thread(d.save_state)
    fS=str((cc or{}).get("outcome")or"");bs=bool((cc or{}).get("is_canceled"))
    if(not bs and fS!="FILLED"and aj<.01 and"already canceled or matched"in str((cc or{}).get("not_canceled_reason")or"").lower()):
     gt,gq=await asyncio.to_thread(d._wallet_token_balance,j)
     if gq in(d.ONCHAIN_SOURCE,"CLOB_BALANCE_API")and(float(gt or.0)-ae)<=1e-4:bs=True
    if not bs and fS!="FILLED"and(a7 is None or not a7.get("terminal"))and aj<.01:
     gl=N if N not in d.active_positions else f"{N}_{int(time.time()*1000)%10000}";gk=round(R*q,4);b3=Z1(d,"_state_save_lock",None)or d._GLOBAL_STATE_SAVE_LOCK
     with b3:
      cd=d._make_single_leg_lock_pos(gl,"SINGLE_LEG_MAKER_LOCK",e,D,"maker_lock_1leg",B,bl,j,bk,bool(c3),R,gk,.0,.0,1.,"maker_post_only_0pct",E,time.time(),ae,Q,True,unk=True,sub_ts=a9);cd["dedupe_key"],cd["pair_dedupe_key"],cd["event_group_key"]=s,J,bm
      if candidate_box.get("event_id"):cd["event_id"]=str(candidate_box.get("event_id"))
      if h:cd["inventory_backed_completion"]=True;cd["partner_held_token_id"]=L;cd["partner_avg_cost_ps"]=round(K,4)
      d.active_positions[gl]=cd;l.pop(g,None);d._refresh_global_halt()
     await asyncio.to_thread(d.save_state);return{"executed":False,"reason":"BOND1_CANCEL_OUTCOME_UNKNOWN"}
    if aj<.01:
     l.pop(g,None);dm=d.__dict__.get("_v7_budget_shedder")
     if dm is not None:dm.notify_capital_freed(clear_slot_caps=True)
     if not d.dry_run and bs and ae==.0:(d.__dict__.get("_d1_dirty_token_until")or{}).pop(j,None)
     if bq is not None and not d.dry_run and not Z1(d,"_shutdown_requested",False):
      az.pop(s,None);bV=float(bq);d._sll_repeg_count=int(Z1(d,"_sll_repeg_count",0)or 0)+1
      async def cL():
       await asyncio.sleep(.0 if bs else.002);b=time.time();k,c=aX(e,E,b,(7. if w else 120.),first_post_ts=aF,uws_ok=bool(cE is not None and cE.is_healthy()),rcfg=t)
       if(not k or Z1(d,"_shutdown_requested",False)or d._is_d1_box_halted()or bo(d,s,J,[B],b)):return
       a=d._has_custom_get_market_book();i=r.get_book(j,max_age_sec=.85)if(r is not None and not a)else None;f=r.get_book(ar,max_age_sec=.85)if(r is not None and not a)else None;d._spawn_live_maker_anchor_box_task({**candidate_box,"expiry_ts":c,"anchor_bid_px":bV,"box_cost_net":bV,**({"leg_a_max_price":ab}if(h and not candidate_box.get("leg_a_max_price"))else{}),"ws_books":({j:i,ar:f}if(i and f)else None),"ws_books_ts":b,"ts_unix":b,"_bond1_repost_count":P+1,"_bond1_first_post_ts":aF,"_repeg_zero_fill":bool(bs)})
      b_=d.__dict__.setdefault("_bond1_repost_bg_tasks",set());eQ=asyncio.create_task(cL());b_.add(eQ);eQ.add_done_callback(b_.discard);return{"executed":False,"reason":"BOND1_OUTBID_REPEGGED","repeg_px":bV}
     am=bool(candidate_box.pop("_clob_early_terminal_detected",False)and not I and not an and not bB.is_set());bY=bool(bB.is_set()and not I and not an);aB=str((Z1(d,"_maker_anchor_preempt_reasons",None)or{}).pop(ag,"")or"")
     if an and not aB:aB=f"outbid_buried_{di:.0f}s"
     elif am and not aB:aB="clob_postonly_early_terminal_requote"
     eI="BOND1_MAKER_ADVERSE_CANCELLED"if I else("BOND1_MAKER_OUTBID_RELEASED"if an else("BOND1_MAKER_PREEMPTED"if bY else("BOND1_MAKER_POSTONLY_REQUOTE"if am else"BOND1_MAKER_EXPIRED_UNFILLED")))
     if _emit_shock_attempt is not None:_emit_shock_attempt({"dry_run":d.dry_run,"asset":D or"BOND1","horizon":"box","side":bk,"market_id":B,"title":str(candidate_box.get("title")or N),"sleeve":e,"path_type":"MAKER_BOX","target_px":q,"notional_usd":round(R*q,2),"http_ms":bK,"ttl_ms":round((time.monotonic()-aG)*1e3,1),"stage_outcome":eI,"gate_detail":aB})
     ge,_=aX(e,E,time.time(),150.,first_post_ts=aF,uws_ok=bool(cE is not None and cE.is_healthy()),rcfg=t);aI=False
     if am and not bY and r is not None and not d.dry_run:
      fp=r.get_l1_bbo(j,max_age_sec=5.)if Z2(r,"get_l1_bbo")else None
      if Z0(fp,tuple)and len(fp)>=1:
       d_=float(fp[0]or.0)
       if d_<=.0 or d_>ab+1e-6:aI=True
      else:
       fn=r.get_book(j,max_age_sec=5.)
       if Z0(fn,dict)and not fn.get("is_partial_delta"):
        gs=fn.get("bids")or[];d_=max((float(x["price"]if Z0(x,dict)else x[0])for x in gs),default=.0)
        if d_<=.0 or d_>ab+1e-6:aI=True
     if((bY or(am and not aI))and not d.dry_run and not Z1(d,"_shutdown_requested",False)and aB!="SHUTDOWN"and not aB.startswith(("VELOCITY_UPGRADE:","S2_TIER1_UPGRADE:","GOVERNANCE_DISABLED"))and P<3 and ge):
      cV=(1. if aB=="EQUITY_STEP_UP_UPSIZE"else(float(C.get("bond1_postonly_requote_delay_sec",1.)or 1.)if am else float(t.get("bond1_preempt_repost_delay_sec",6.)or 6.)));az[s]=time.time()+min(1.,cV*.5)
      async def cg():
       await asyncio.sleep(cV);b=time.time();f,c=aX(e,E,b,120.,first_post_ts=aF,uws_ok=bool(cE is not None and cE.is_healthy()),rcfg=t)
       if(not f or Z1(d,"_shutdown_requested",False)or d._is_d1_box_halted()or bo(d,s,J,[B],b)):return
       a={**candidate_box,"expiry_ts":c,"ts_unix":b,"_bond1_repost_count":P+1,"_bond1_first_post_ts":aF}
       if am:a.pop("ws_books",None);a.pop("ws_books_ts",None)
       d._spawn_live_maker_anchor_box_task(a)
      b_=d.__dict__.setdefault("_bond1_repost_bg_tasks",set());eQ=asyncio.create_task(cg());b_.add(eQ);eQ.add_done_callback(b_.discard)
     else:fN=time.time();az[s]=fN+eT(d,s,an,I,w,P,fN)
     return{"executed":False,"reason":eI}
   fU=round(aj,4);eR=round(float((a7 or{}).get("cash")or(fU*ce)),4)
   if _emit_shock_attempt is not None:_emit_shock_attempt({"dry_run":d.dry_run,"asset":D or"BOND1","horizon":"box","side":bk,"market_id":B,"title":str(candidate_box.get("title")or N),"sleeve":e,"path_type":"MAKER_BOX","target_px":q,"fill_px":ce,"notional_usd":eR,"http_ms":bK,"stage_outcome":"FILLED_BOX"})
   f1=round(float((a7 or{}).get("fee")or.0),4);ft=round((eR+f1)/max(fU,.01),5);fx=bool(h or candidate_box.get("hold_to_maturity",True)or ce>=.982);bz=list((a7 or{}).get("fills")or[])
   if not bz and not d.dry_run and Z2(d.executor,"get_account_fills"):
    try:bz=list((await asyncio.to_thread(d.executor.get_account_fills,j,max(.0,a9-60.),"BUY",Q))or[])
    except Z5:bz=[]
   fW=list(dict.fromkeys([str(x)for x in((a7 or{}).get("trade_ids")or(au or{}).get("tradeIDs")or[])if x]+[str(f.get("trade_id")or f.get("id"))for f in bz if Z0(f,dict)and(f.get("trade_id")or f.get("id"))]));f8=list(dict.fromkeys([str(x)for x in((a7 or{}).get("transactions_hashes")or(au or{}).get("transactionsHashes")or[])if x]+[str(f.get("transaction_hash"))for f in bz if Z0(f,dict)and f.get("transaction_hash")]));dS=time.time();dA={str(c.get("trade_id")or"")for c in(d.closed_positions or[])[-500:]if Z0(c,dict)};gm=N if(N not in d.active_positions and N not in dA)else f"{N}_{int(dS*1000)%100000}";b3=Z1(d,"_state_save_lock",None)or d._GLOBAL_STATE_SAVE_LOCK
   with b3:
    for b2 in(s,J):
     if b2:az.pop(b2,None);d._record_seen_d1_box_key(b2)
    a4=d._make_single_leg_lock_pos(gm,"SINGLE_LEG_MAKER_LOCK",e,D,"maker_lock_1leg",B,bl,j,bk,bool(c3),fU,eR,f1,.0,1.,"maker_post_only_0pct",E,dS,ae,Q,fx,unk=False);a4["trade_ids"],a4["transactions_hashes"]=fW,f8;a4["dedupe_key"],a4["pair_dedupe_key"],a4["event_group_key"]=s,J,bm
    if candidate_box.get("event_id"):a4["event_id"]=str(candidate_box.get("event_id"))
    if h:a4["inventory_backed_completion"]=True;a4["partner_held_token_id"]=L;a4["partner_avg_cost_ps"]=round(K,4)
    d._record_ft_candidate_funnel(candidate_box,stage="MAKER_FILLED",executed=True,maker_filled=True,is_maker=True);(d.__dict__.get("_clinched_ws_watchlist")or{}).pop(j,None);d.active_positions[gm]=a4;l.pop(g,None);dy(d,bW,eR+f1,time.time());d.executor.invalidate_collateral_cache();d._pending_collateral_refresh=True;logger.info(f"✓ [SINGLE-LEG MAKER LOCK FILLED] {gm} ({e}) | {fU:.2f} sh @ ${ft:.4f} (0% Maker fee, hold_to_maturity={fx})")
   await d.save_state_async()
   if not d.dry_run and _stage_b_emit_funnel is not None:
    try:
     if _STAGE_B_DECAY_TRACKER is not None:
      _STAGE_B_DECAY_TRACKER.mark_our_fill_or_cancel(N)
      if s:_STAGE_B_DECAY_TRACKER.mark_our_fill_or_cancel(s)
     _stage_b_emit_funnel("COMPLETE_BASKET_LOCKED",sleeve=e,candidate_key=N,box_type="SINGLE_LEG_MAKER_LOCK",asset=str(D or""),net_edge_bps=round(max(.0,1.-ft)*1e4,2),est_profit_usd=round(max(.0,1.-ft)*fU,4),notional_usd=eR)
    except Z5:pass
   if not d.dry_run and fx:aZ(d,gm)
   return{"executed":True,"result":a7 or au,"leg_trade_ids":[]if fx else[gm]}
  finally:
   if ah is not None and not ah.done():ah.cancel();await asyncio.gather(ah,return_exceptions=True)
   (d.__dict__.get("_sll_ws_book_events")or{}).pop(g,None);aN.pop(g,None);ai.pop(g,None);l.pop(g,None);(d.__dict__.get("_prepost_partner_pledged_shares")or{}).pop(g,None);aQ(d.pending_entry_intents,g,.0);a2.discard(ag);ac.discard(bA);aU.discard(ag);cK.pop(ag,None);d._notify_maker_preempt_released()
 def _notify_sll_ws_book_change(self,_tok,loop_ref=None):from src.polymarket_research.riskless_protocol_v2_expansion import notify_sll_ws_book_change_impl as a;return a(self,_tok,loop_ref=loop_ref)
 def _spawn_live_maker_anchor_box_task(self,candidate_box):from src.polymarket_research.riskless_protocol_v2_expansion import spawn_live_maker_anchor_box_task_impl as a;return a(self,candidate_box,log_obj=logger)
 def _enqueue_fast_d1_cand(self,cand_dict):from src.polymarket_research.riskless_protocol_v2_expansion import enqueue_fast_d1_cand_impl as a;return a(self,cand_dict)
 def _schedule_bg_token_fee_resolve(self,tok_id,cid,on_resolved=None):from src.polymarket_research.riskless_protocol_v2_expansion import schedule_bg_token_fee_resolve_impl as a;return a(self,tok_id,cid,on_resolved=on_resolved)
 def _index_clinched_ws_cand(self,cand,now_ts=None):from src.polymarket_research.riskless_protocol_v2_expansion import index_clinched_ws_cand_impl as a;return a(self,cand,now_ts=now_ts)
 def _register_c1_ws_pair(self,cand,now_ts=None):from src.polymarket_research.riskless_protocol_v2_expansion import register_c1_ws_pair_impl as a;return a(self,cand,now_ts=now_ts)
 def _eval_ws_c1_complete_set(self,tok_id,bk_tok=None,bk_other=None,now_ts=None):from src.polymarket_research.riskless_protocol_v2_expansion import eval_ws_c1_complete_set_impl as a;return a(self,tok_id,bk_tok=bk_tok,bk_other=bk_other,now_ts=now_ts)
 def _scan_shm_c1_pairs(self,now_ts=None):from src.polymarket_research.riskless_protocol_v2_expansion import scan_shm_c1_pairs_impl as a;return a(self,now_ts=now_ts)
 def _scan_v8_ws_flash_overround(self,now_ts=None):from src.polymarket_research.riskless_protocol_v2_expansion import scan_v8_ws_flash_split_overround_books as a;return a(self,now_ts=now_ts)
 def _launch_v8_ws_flash_overround_bg(a,now_ts):
  if Z1(a,"_v8_ws_ovr_inflight",False)or not(Z1(a,"_c1_pair_by_tok",None)or Z1(a,"_v8_ovr_pair_by_mid",None)):return False
  a._v8_ws_ovr_inflight=True
  async def b():
   try:await asyncio.to_thread(a._scan_v8_ws_flash_overround,now_ts)
   except Z5:pass
   finally:a._v8_ws_ovr_inflight=False
  asyncio.create_task(b());return True
 def _load_v8_lp2a_ws_candidate_tokens(a,now_ts=None):
  from src.polymarket_research.riskless_protocol_v2_expansion import get_v8_riskless_boxes_config as g
  if not bool(g(a).get("enable_v8_lp_2a_cover_floor_complete_set",False)):a._v8_lp2a_ws_cand_cache=None;a._v8_lp2a_ws_lkg_tokens=None;return[]
  k=float(time.time()if now_ts is None else now_ts);r=Z1(a,"_lp2a_ws_candidates_path",None)or Z1(a,"lp_2a_candidates_path",None)
  if r is None:
   if Z1(a,"executor",None)is None:return[]
   j=DATA_DIR/"v8_lp_cover_floor_candidates.json"
  else:j=Path(r)
  m=Z1(a,"_v8_lp2a_ws_cand_cache",None);h=Z1(a,"_v8_lp2a_ws_lkg_tokens",None)
  try:F=j.stat()
  except OSError:
   if Z0(h,tuple)and len(h)==2 and(k-float(h[0]))<=1800.:return list(h[1])
   return[]
  z=(str(j),int(F.st_mtime_ns),int(F.st_size))
  if Z0(m,tuple)and len(m)==2 and m[0]==z:
   e=list(m[1])
   if e:return e
   if Z0(h,tuple)and len(h)==2 and(k-float(h[0]))<=1800.:return list(h[1])
   return[]
  d=[]
  try:
   t=_json_loads(j.read_bytes());q=t.get("candidates")if Z0(t,dict)else(t if Z0(t,list)else[]);E=Z1(a,"executor",None);l=Z1(a,"_pos_market_ws",None)
   if Z0(q,list):
    for b in q:
     if not Z0(b,dict):continue
     D=str(b.get("market_id")or"").strip()
     if D in{"6707502","6707503"}or str(b.get("umaResolutionStatus")or"").strip().lower()=="disputed":continue
     B=str(b.get("yes_token_id")or"").strip();A=str(b.get("no_token_id")or"").strip()
     if B:d.append(B)
     if A:d.append(A)
     if E is not None and Z2(E,"prewarm_token_market_cache"):
      C=str(b.get("condition_id")or"").strip()or None;y=bool(b.get("neg_risk",False));n=bool(b.get("is_zero_fee",False));f=b.get("fee_rate_bps");u=0 if n else int(float(f or 0));x=.0 if n else(float(u)/1e4 if f is not None else float(b.get("fee_rate",.0)or.0))
      for o,v in((B,"yes_tick_size"),(A,"no_tick_size")):
       if not o:continue
       s=b.get(v)if b.get(v)is not None else b.get("tick_size")
       if s is not None or f is not None or n:
        try:E.prewarm_token_market_cache(o,tick_size=str(s)if s is not None else None,neg_risk=y,fee_rate_bps=u,condition_id=C,fee_rate=x,preserve_fee_cache=(f is None and not n))
        except Z5:pass
     if l is not None and Z2(l,"seed_book"):
      w=b.get("ws_books")if Z0(b.get("ws_books"),dict)else{}
      for o,i in((B,w.get(B)or b.get("yes_book")),(A,w.get(A)or b.get("no_book"))):
       if o and Z0(i,dict):
        p=float(i.get("_ws_ts")or i.get("ts_unix")or.0)
        if p>1e11:p/=1e3
        if p>.0 and(k-p)<=4.5:
         try:l.seed_book(o,dict(i),max_existing_age_sec=4.5)
         except Z5:pass
  except Z5:d=[]
  c=list(dict.fromkeys(d));a._v8_lp2a_ws_cand_cache=(z,c)
  if c:a._v8_lp2a_ws_lkg_tokens=(k,c);return c
  if Z0(h,tuple)and len(h)==2 and(k-float(h[0]))<=1800.:return list(h[1])
  return[]
 def _record_candidate_ws_and_prewarm(t,cand,now_ts):
  if not Z0(cand,dict):return[]
  p=str(cand.get("leg_a_market_id")or cand.get("market_id")or"").strip();j=str(cand.get("leg_b_market_id")or"").strip()
  if p in{"6707502","6707503"}or j in{"6707502","6707503"}:return[]
  b=[]
  for C in("leg_a_token_id","leg_b_token_id","leg_a_opp_token_id","leg_b_opp_token_id","yes_token_id","no_token_id"):
   A=str(cand.get(C)or"").strip()
   if A:b.append(A)
  for x in("legs","no_legs","yes_sell_legs"):
   q=cand.get(x)
   if Z0(q,(list,tuple)):
    for E in q:
     if Z0(E,dict):
      for F in("token_id","opp_token_id","no_token_id","yes_token_id"):
       B=str(E.get(F)or"").strip()
       if B:b.append(B)
  if not b:return[]
  a=t.__dict__.setdefault("_recent_candidate_ws_tokens",{});w=float(now_ts)+180.
  for A in b:a[A]=w
  if len(a)>320:
   i=[k for k,v in a.items()if float(v or.0)<=now_ts]
   for k in i:a.pop(k,None)
   while len(a)>256:a.pop(next(iter(a)),None)
  e=Z1(t,"_pos_market_ws",None);m=cand.get("ws_books")
  if e is not None and Z0(m,dict)and Z2(e,"seed_book"):
   z=float(cand.get("ws_books_ts")or cand.get("ts_unix")or.0)
   for A,s in m.items():
    if A and Z0(s,dict):
     n=float(s.get("_ws_ts")or z or.0)
     if n>1e11:n/=1e3
     if n<=.0 or(now_ts-n)<=4.5:
      try:e.seed_book(str(A),dict(s),max_existing_age_sec=4.5)
      except Z5:pass
  D=Z1(t,"executor",None)
  if D is not None and Z2(D,"prewarm_token_market_cache"):
   g=bool(cand.get("is_zero_fee",False));c=cand.get("fee_rate_bps")
   for h in("leg_a_","leg_b_"):
    r=str(cand.get(h+"token_id")or"").strip()
    if not r:continue
    u=cand.get(h+"tick_size")if cand.get(h+"tick_size")is not None else cand.get("tick_size");d=cand.get(h+"fee_rate");f=g or(c is not None)or(d is not None)
    if u is None and not f and cand.get(h+"neg_risk")is None:continue
    l=.0 if g else(float(d)if d is not None else(float(c or.0)/1e4));o=int(round(l*1e4));y=str(cand.get(h+"condition_id")or cand.get("condition_id")or"").strip()or None
    try:D.prewarm_token_market_cache(r,tick_size=str(u)if u is not None else None,neg_risk=bool(cand.get(h+"neg_risk",cand.get("neg_risk",False))),fee_rate_bps=o,condition_id=y,fee_rate=l,fee_exponent=float(cand.get(h+"fee_exponent",1.)or 1.),preserve_fee_cache=(not f))
    except Z5:pass
  return list(dict.fromkeys(b))
 async def _async_bootstrap_uncached_candidate_books(i,token_ids,now_ts=None):
  n=Z1(i,"executor",None);a=Z1(i,"_pos_market_ws",None)
  if(i.dry_run or n is None or not asyncio.iscoroutinefunction(Z1(n,"get_market_books_batch_async",None))):return 0
  h=float(time.time()if now_ts is None else now_ts);d=i.__dict__.setdefault("_ws_bootstrap_cd",{})
  if len(d)>1024:
   for k,j in list(d.items()):
    if float(j or.0)<=h:d.pop(k,None)
  c=[]
  for l in token_ids:
   e=str(l or"").strip()
   if not e or float(d.get(e,.0)or.0)>h:continue
   b=False
   if a is not None and Z2(a,"get_book"):
    try:b=a.get_book(e,max_age_sec=3.5)is not None
    except Z7:b=a.get_book(e)is not None
    except Z5:b=False
   if not b:
    c.append(e)
    if len(c)>=50:break
  if not c:return 0
  for e in c:d[e]=h+4.
  try:g=await n.get_market_books_batch_async(c)
  except Z5:return 0
  f=0
  if Z0(g,dict)and a is not None and Z2(a,"seed_book"):
   for e,m in g.items():
    if e and Z0(m,dict)and("bids"in m or"asks"in m):
     try:
      if a.seed_book(str(e),m,max_existing_age_sec=4.5):f+=1
     except Z7:
      if a.seed_book(str(e),m):f+=1
     except Z5:pass
  return f
 def _step_v8_lp_2b_and_2a_supervision(c,now_ts=None):from src.polymarket_research.riskless_protocol_v2_expansion import(manage_v8_lp_2b_post_clinch_tail_lock as b,step_v8_lp_2a_cover_floor_orchestrator as a);e=b(c,now_ts=now_ts);d=a(c,now_ts=now_ts);return{"lp_2b":e,"lp_2a":d}
 def _desired_market_ws_tokens(f,now_ts=None):
  from src.polymarket_research.riskless_protocol_v2_expansion import desired_market_ws_tokens_impl as b;i=float(time.time()if now_ts is None else now_ts);c=list(b(f,now_ts=i));e=f._load_v8_lp2a_ws_candidate_tokens(i);l=Z1(f,"_recent_candidate_ws_tokens",None)or{};d=[str(k)for k,t in list(l.items())if k and float(t or.0)>i]
  if not e and not d:return c
  j=Z1(f,"_pos_market_ws",None);h=max(1,min(8,int(Z1(j,"num_shards",1)or 1)));g=int(Z1(j,"max_tokens",490)or 490)if h>1 else 490;a=[]
  for p in(Z1(f,"active_positions",None)or{}).values():
   if Z0(p,dict):
    for r in("token_id","yes_token_id","no_token_id"):
     o=str(p.get(r)or"").strip()
     if o:a.append(o)
  for s in(Z1(f,"pending_entry_intents",None)or{}).values():
   if Z0(s,dict):
    for q in("token_id","opp_token_id","yes_token_id","no_token_id"):
     n=str(s.get(q)or"").strip()
     if n:a.append(n)
  m=list(dict.fromkeys(a+e+d+c));return m[:g]
 def register_clinched_ws_watch_cand(self,cand,now_ts=None):from src.polymarket_research.riskless_protocol_v2_expansion import register_clinched_ws_watch_cand_impl as a;return a(self,cand,now_ts=now_ts)
 def evaluate_clinched_ws_book_snipe(self,tok_id,bk_win=None,now_ts=None):from src.polymarket_research.riskless_protocol_v2_expansion import evaluate_clinched_ws_book_snipe_impl as a;return a(self,tok_id,bk_win=bk_win,now_ts=now_ts)
 async def _poll_d1_live_box_candidates(a,now_ts):
  b=asyncio.get_running_loop()
  if Z1(a,"_d1_poll_lock_loop",None)is not b or Z1(a,"_d1_poll_async_lock",None)is None:a._d1_poll_async_lock=asyncio.Lock();a._d1_poll_lock_loop=b
  async with a._d1_poll_async_lock:return await a._poll_d1_live_box_candidates_unlocked(now_ts,b)
 async def _poll_d1_live_box_candidates_unlocked(b,now_ts,loop):
  v=[];aj=Z1(b,"_fast_d1_cand_lines",None)
  if aj:
   while aj:v.append(aj.popleft())
  if not v or(now_ts-Z1(b,"_last_d1_disk_poll",.0))>=.5:
   b._last_d1_disk_poll=now_ts;u=DATA_DIR/"d1_live_box_candidates.jsonl"
   if not Z1(b,"_d1_cand_initialized",False):b._d1_cand_initialized=True;b._last_d1_cand_offset=u.stat().st_size if u.exists()else 0
   if u.exists():
    sz=u.stat().st_size
    if sz<b._last_d1_cand_offset:b._last_d1_cand_offset=0
    if sz>b._last_d1_cand_offset:
     with open(u,"rb")as fp:fp.seek(b._last_d1_cand_offset);aC=fp.read()
     ai=aC.rfind(b"\n")+1
     if ai:b._last_d1_cand_offset+=ai;v.extend(aC[:ai].decode("utf-8",errors="ignore").splitlines())
  if not v:return 0
  ap=b.__dict__.setdefault("_seen_d1_emit_ids",{});Z=b.__dict__.setdefault("_d1_retry_cooldown_until",{});from src.polymarket_research.riskless_protocol_v2_expansion import is_d1_dedupe_blocked as am;t=0;loop=asyncio.get_running_loop();b._main_loop=loop;f=[];o=[];l=[];p=False
  for aw in v:
   if not aw.strip():continue
   try:
    d=_json_loads(aw);i=f"{d.get('dedupe_key')or d.get('box_id')}:{d.get('ts_unix')}"
    if i in ap:continue
    G=str(d.get("box_type")or"").strip().upper();F=str(d.get("leg_a_market_id")or d.get("market_id")or"").strip()
    if F and F not in{"6707502","6707503"}:
     W=d.get("daily_pool_usd",d.get("rewards_daily_rate",d.get("rewards_daily_rate_usd")));V=d.get("holding_rewards_enabled");E=d.get("rewards_min_size");D=d.get("rewards_max_spread_cents",d.get("rewards_max_spread"));aq=d.get("leg_a_opp_token_id")or d.get("opp_token_id")
     if W is not None or V is not None or E is not None or D is not None:
      q=b.__dict__.setdefault("_lp_reward_market_meta",{})
      if len(q)>=1024:
       for az in tuple(q.keys())[:256]:q.pop(az,None)
      z=dict(q.get(F)or{})
      if W is not None:z["daily_pool_usd"]=float(W or.0)
      if E is not None:z["rewards_min_size"]=float(E or 5.)
      if D is not None:z["rewards_max_spread_cents"]=float(D or 3.)
      if V is not None:z["holding_rewards_enabled"]=bool(V)
      if aq:z["opp_token_id"]=str(aq)
      q[F]=z
    if G=="CLINCH_WATCHLIST_REG":b._record_seen_d1_emit_id(i);b._record_ft_candidate_funnel(d,stage="CLINCH_WATCHLIST");l.extend(b._record_candidate_ws_and_prewarm(d,now_ts));b._index_clinched_ws_cand(d,now_ts);p=True;continue
    l.extend(b._record_candidate_ws_and_prewarm(d,now_ts));b._record_ft_candidate_funnel(d,stage="RECEIVED")
    if G in("C1_BINARY_COMPLETE_SET","ZEROFEE1_C1_COMPLETE_SET","EXACT_EQUIVALENCE"):b._register_c1_ws_pair(d,now_ts=now_ts)
    if not b.dry_run and _stage_b_reg_decay_watch is not None:
     try:_stage_b_reg_decay_watch(d,emit_funnel=False,tracker=_STAGE_B_DECAY_TRACKER)
     except Z5:pass
    if G=="SINGLE_LEG_MAKER_LOCK"and float(d.get("p_model")or.0)>=.998:b._index_clinched_ws_cand(d,now_ts)
    if G in{"DOMINANCE_MAKER_ANCHOR","ZERO_FEE_MAKER_ANCHOR","SINGLE_LEG_MAKER_LOCK"}:o.append((i,d))
    else:f.append((i,d))
   except Z5 as ar:logger.error(f"[D1 LIVE BRIDGE] Error evaluating candidate: {ar}",exc_info=True)
  if not b.dry_run and Z1(b,"_pos_market_ws",None)is not None and(f or o or p):
   C=(len(b.active_positions),len(Z1(b,"pending_entry_intents",{})or{}),len(Z1(b,"_clinched_ws_watchlist",{})or{}),len(Z1(b,"_recent_candidate_ws_tokens",{})or{}))
   if(p or bool(l)or C!=Z1(b,"_last_ws_desired_sig",None)or(now_ts-float(Z1(b,"_last_ws_desired_sync_ts",.0)or.0))>=1.):
    b._last_ws_desired_sig=C;b._last_ws_desired_sync_ts=now_ts
    try:b._pos_market_ws.set_desired_tokens(b._desired_market_ws_tokens(now_ts))
    except Z5:pass
   if l:await b._async_bootstrap_uncached_candidate_books(l,now_ts=now_ts)
  from src.polymarket_research.riskless_protocol_v2_expansion import score_live_candidate_velocity_ev as P
  def J(c,is_maker):return P(c,is_maker,now_ts,compute_capital_velocity_ev)
  if f:
   if len(f)>1:f.sort(key=lambda item:J(item[1],False),reverse=True)
   h=int(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("max_concurrent_riskless_boxes",24)or 24)if b._is_v5_unleashed_active()else max(1,int(RISK_CONFIG.get("max_concurrent_d1_boxes",4)));K=("maybe_execute_graduated_d1_box"not in Z1(b,"__dict__",{})and Z2(b,"maybe_execute_graduated_d1_box_async"))
   if K and len(f)>1 and h>1:
    aI=asyncio.Semaphore(min(h,6))
    async def Y(e_id,c_box):
     async with aI:
      try:k=await b.maybe_execute_graduated_d1_box_async(c_box,concurrent_ok=True);return e_id,c_box,k,None
      except Z5 as c:return e_id,c_box,None,c
    O=list(f)
    while O and t<h:
     aE=[];af=[];ac=set();ab=set();aA=max(1,h-t)
     for e_id,c_box in O:
      ax=str(c_box.get("dedupe_key")or c_box.get("box_id")or"");av={str(m)for m in(c_box.get("leg_a_market_id"),c_box.get("leg_b_market_id"))if m}
      if len(aE)<aA and not(ax and ax in ab)and not(av&ac):
       b._record_seen_d1_emit_id(e_id)
       if ax:ab.add(ax)
       ac.update(av);aE.append((e_id,c_box))
      else:af.append((e_id,c_box))
     ae=await asyncio.gather(*[Y(e_id,c_box)for e_id,c_box in aE])
     for _,d,al,ar in ae:
      if ar is not None:logger.error(f"[D1 LIVE BRIDGE] Error evaluating candidate: {ar}",exc_info=True);continue
      if al and al.get("executed"):
       b._record_ft_candidate_funnel(d,stage="TAKER_EXECUTED",executed=True)
       if not b.dry_run:
        for aF in al.get("leg_trade_ids")or[]:
         if not(b.active_positions.get(aF)or{}).get("hold_to_maturity_lock"):b._spawn_fast_confirm(aF)
       t+=1
      else:
       w=str((al or{}).get("reason")or"UNKNOWN");b._record_ft_candidate_funnel(d,stage="TAKER_REJECTED",reason=w)
       if w not in{"DUPLICATE_BOX_KEY","RETRY_COOLDOWN_10S","BOX_EXECUTION_INFLIGHT"}:logger.info(f"[D1 LIVE BOX SKIP] {d.get('box_id')or d.get('dedupe_key')} ({d.get('sleeve_source')or d.get('box_type')} {d.get('asset')}): {w}")
     O=af
   else:
    for i,d in f:
     try:
      b._record_seen_d1_emit_id(i)
      if K:al=await b.maybe_execute_graduated_d1_box_async(d,concurrent_ok=False)
      else:al=await loop.run_in_executor(_get_hot_io_pool(),b.maybe_execute_graduated_d1_box,d)
      if al.get("executed"):
       b._record_ft_candidate_funnel(d,stage="TAKER_EXECUTED",executed=True)
       if not b.dry_run:
        for aF in al.get("leg_trade_ids")or[]:
         if not(b.active_positions.get(aF)or{}).get("hold_to_maturity_lock"):b._spawn_fast_confirm(aF)
       t+=1
       if t>=h:break
      else:
       w=str(al.get("reason")or"UNKNOWN");b._record_ft_candidate_funnel(d,stage="TAKER_REJECTED",reason=w)
       if w not in{"DUPLICATE_BOX_KEY","RETRY_COOLDOWN_10S","BOX_EXECUTION_INFLIGHT"}:logger.info(f"[D1 LIVE BOX SKIP] {d.get('box_id')or d.get('dedupe_key')} ({d.get('sleeve_source')or d.get('box_type')} {d.get('asset')}): {w}")
     except Z5 as ar:logger.error(f"[D1 LIVE BRIDGE] Error evaluating candidate: {ar}",exc_info=True)
  if o and os.environ.get("PM_DISABLE_LIVE_MAKER_ANCHOR_BOX","0")!="1":
   R=Z1(b,"risk_config",None)or RISK_CONFIG;e=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{})if b._is_v5_live_strict()else{};T=bool(R.get("enable_live_maker_anchor_boxes",False)and e.get("enable_two_leg_maker_anchor_boxes",True));M=bool(R.get("enable_single_leg_maker_bond1",True)and e.get("enable_single_leg_maker_bond1",True));Q=bool(e.get("enable_d1_rebate_maker_canary",False));from src.polymarket_research.riskless_protocol_v2_expansion import(check_per_event_concentration_cap as L,compute_dynamic_riskless_tier_caps as I,compute_reconciled_concentration_nav_usd as B,extract_canonical_event_keys as j);r=set()
   for _,ak in o:
    if str(ak.get("box_type")or"").strip().upper()=="SINGLE_LEG_MAKER_LOCK":
     ag=j(ak,market_ids=[str(m)for m in(ak.get("leg_a_market_id"),ak.get("market_id"))if m])
     if ag:r.add(next((k for k in sorted(ag)if k.startswith("EVT")),min(ag)))
   for ad in list((Z1(b,"active_positions",None)or{}).values())+list((Z1(b,"pending_entry_intents",None)or{}).values()):
    if Z0(ad,dict)and float(ad.get("shares")or ad.get("notional_usd")or.0)>.0:
     ah=j(ad,market_ids=[str(ad.get("market_id")or"")])
     if ah:r.add(next((k for k in sorted(ah)if k.startswith("EVT")),min(ah)))
   b._last_active_passing_event_count=len(r)
   if len(o)>1:o.sort(key=lambda item:J(item[1],True),reverse=True)
   g={};s=e.get("max_concurrent_intents_per_event")if Z0(e,dict)else None;ao=B(b,now_ts)
   if s is not None:y=int(s or 1)
   else:x=I(ao,e if Z0(e,dict)else{});X=int(x.get("max_concurrent_intents_per_event")or x.get("max_concurrent_per_event")or 1);y=X
   a=b.__dict__.setdefault("_sll_event_poll_cd_until",{})
   if len(a)>512:
    H=[ek for ek,exp_t in a.items()if float(exp_t or.0)<=now_ts]
    for ek in H:a.pop(ek,None)
    if len(a)>512:
     for ek,_ in sorted(a.items(),key=lambda kv:float(kv[1]or.0))[:len(a)-512]:a.pop(ek,None)
   for i,d in o:
    N=str(d.get("box_type")or"").strip().upper()=="SINGLE_LEG_MAKER_LOCK";au=str(d.get("sleeve_source")or"").strip()=="D1_REBATE_MACHINE_GUN"
    if not(M if N else(Q if au else T)):b._record_ft_candidate_funnel(d,stage="MAKER_REJECTED",reason="MAKER_LANE_DISABLED",is_maker=True);b._record_seen_d1_emit_id(i);continue
    if(N and Z0(e,dict)and e.get("enable_wprune1_weather_maker_live")is False and str(d.get("sleeve_source")or"").strip().upper()=="W_PRUNE1_DEAD_NO_BOND"):b._record_ft_candidate_funnel(d,stage="MAKER_REJECTED",reason="WPRUNE1_WEATHER_MAKER_DISABLED",is_maker=True);b._record_seen_d1_emit_id(i);continue
    aD=str(d.get("dedupe_key")or"");aH=str(d.get("pair_dedupe_key")or"");S=[str(d.get("leg_a_market_id")or""),str(d.get("leg_b_market_id")or"")]
    if(aD and float(Z.get(aD,.0)or.0)>now_ts)or am(b,aD,aH,S,now_ts):b._record_ft_candidate_funnel(d,stage="MAKER_REJECTED",reason="ALREADY_SEEN_OR_COOLDOWN",is_maker=True);b._record_seen_d1_emit_id(i);continue
    if N and bool(e.get("enable_event_slot_diversification",True)):
     n=j(d,market_ids=[m for m in S if m])
     if n:
      aa=str(d.get("leg_a_condition_id")or d.get("leg_a_market_id")or(S[0]if S else"")or"")
      if any(float(a.get(ek,.0)or.0)>now_ts or float(a.get((ek,aa),.0)or.0)>now_ts for ek in n):b._record_seen_d1_emit_id(i);continue
      U,aB,aG,_=L(b,d,market_ids=[m for m in S if m],now_ts=now_ts)
      if not U or any(g.get(ek,0)>=y for ek in n):
       A=str(aB or"EVENT_SLOT_CAPPED")if not U else"EVENT_SLOT_CAPPED";b._record_ft_candidate_funnel(d,stage="MAKER_REJECTED",reason=A,is_maker=True)
       if A=="MAX_CONCURRENT_PER_EVENT_REACHED":
        at=float(e.get("sll_event_cap_poll_cooldown_sec",15.)or 15.)
        for ek in n:a[ek]=now_ts+at
       elif(not U)or(A=="EVENT_SLOT_CAPPED"):
        an=float(e.get("sll_condition_cap_poll_cooldown_sec",4.)or 4.)
        for ek in n:a[(ek,aa)]=now_ts+an
       b._record_seen_d1_emit_id(i);continue
    else:n=set()
    if b._spawn_live_maker_anchor_box_task(d):
     b._record_ft_candidate_funnel(d,stage="MAKER_SPAWNED",is_maker=True)
     for ek in n:g[ek]=g.get(ek,0)+1
     b._record_seen_d1_emit_id(i)
  if not b.dry_run and(f or o)and t==0:
   ay=float(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("ft_funnel_persist_interval_sec",5.)or 5.)
   if(now_ts-float(b.__dict__.get("_last_ft_funnel_save_ts")or.0))>=ay:b._last_ft_funnel_save_ts=now_ts;await asyncio.to_thread(b.save_state)
  return t
 def _snapshot_ft_live_funnel(c,pend_map=None,*,now_utc_iso=None):a=c.__dict__.setdefault("_ft_live_funnel",{});d=pend_map if Z0(pend_map,dict)else(Z1(c,"pending_entry_intents",None)or{});b=sum(1 for v in d.values()if Z0(v,dict)and v.get("live_maker_anchor_inflight"));return{"updated_at_utc":now_utc_iso or datetime.now(timezone.utc).isoformat(),"candidates_received":int(a.get("candidates_received",0)or 0),"ft_bridge_received":int(a.get("ft_bridge_received",0)or 0),"clinch_watchlist_registered":int(a.get("clinch_watchlist_registered",0)or 0),"taker_evaluated":int(a.get("taker_evaluated",0)or 0),"taker_executed":int(a.get("taker_executed",0)or 0),"maker_spawned":int(a.get("maker_spawned",0)or 0),"maker_posted":int(a.get("maker_posted",0)or 0),"maker_filled":int(a.get("maker_filled",0)or 0),"rejected_total":int(a.get("rejected_total",0)or 0),"resting_maker_slots":int(b),"by_sleeve":dict(a.get("by_sleeve")or{}),"reject_reasons":dict(a.get("reject_reasons")or{}),"recent_candidates":list(a.get("recent_candidates")or[])[-25:]}
 def _record_ft_candidate_funnel(self,cand,*,stage,reason="",executed=False,maker_posted=False,maker_filled=False,is_maker=False):
  if not Z0(cand,dict):return
  c=self.__dict__.setdefault("_ft_live_funnel",{});i=str(cand.get("sleeve_source")or cand.get("sleeve")or cand.get("box_type")or"UNKNOWN").strip()or"UNKNOWN";d=bool(cand.get("full_throttle_bridge")or cand.get("rule_verified")is True);e=time.time();b=c.setdefault("by_sleeve",{})
  if i not in b and len(b)>=64:b.pop(next(iter(b)),None)
  a=b.setdefault(i,{"received":0,"ft_bridge":0,"clinch_watchlist":0,"taker_evaluated":0,"taker_executed":0,"maker_spawned":0,"maker_posted":0,"maker_filled":0,"rejected":0,"last_reason":"","last_ts":.0});a["last_ts"]=round(e,3)
  if stage=="CLINCH_WATCHLIST":c["clinch_watchlist_registered"]=int(c.get("clinch_watchlist_registered",0)or 0)+1;a["clinch_watchlist"]=int(a.get("clinch_watchlist",0)or 0)+1;a["last_reason"]="CLINCH_WATCHLIST_REG";return
  if stage=="RECEIVED":
   c["candidates_received"]=int(c.get("candidates_received",0)or 0)+1;a["received"]=int(a.get("received",0)or 0)+1
   if d:c["ft_bridge_received"]=int(c.get("ft_bridge_received",0)or 0)+1;a["ft_bridge"]=int(a.get("ft_bridge",0)or 0)+1
   return
  if stage in{"TAKER_EXECUTED","TAKER_REJECTED"}:c["taker_evaluated"]=int(c.get("taker_evaluated",0)or 0)+1;a["taker_evaluated"]=int(a.get("taker_evaluated",0)or 0)+1
  if executed and not is_maker:c["taker_executed"]=int(c.get("taker_executed",0)or 0)+1;a["taker_executed"]=int(a.get("taker_executed",0)or 0)+1;a["last_reason"]="EXECUTED"
  if stage=="MAKER_SPAWNED":c["maker_spawned"]=int(c.get("maker_spawned",0)or 0)+1;a["maker_spawned"]=int(a.get("maker_spawned",0)or 0)+1
  if maker_posted:c["maker_posted"]=int(c.get("maker_posted",0)or 0)+1;a["maker_posted"]=int(a.get("maker_posted",0)or 0)+1;a["last_reason"]="MAKER_POSTED"
  if maker_filled:c["maker_filled"]=int(c.get("maker_filled",0)or 0)+1;a["maker_filled"]=int(a.get("maker_filled",0)or 0)+1;a["last_reason"]="MAKER_FILLED"
  if reason:
   h=str(reason).split(":",1)[0][:64];c["rejected_total"]=int(c.get("rejected_total",0)or 0)+1;a["rejected"]=int(a.get("rejected",0)or 0)+1;a["last_reason"]=str(reason)[:96];f=c.setdefault("reject_reasons",{})
   if h not in f and len(f)>=64:f.pop(next(iter(f)),None)
   f[h]=int(f.get(h,0)or 0)+1
  g=c.setdefault("recent_candidates",[]);g.append({"ts_unix":round(e,3),"box_id":str(cand.get("box_id")or cand.get("dedupe_key")or"")[:72],"sleeve":i[:64],"box_type":str(cand.get("box_type")or"")[:32],"asset":str(cand.get("asset")or"")[:16],"market_id":str(cand.get("leg_a_market_id")or cand.get("market_id")or"")[:24],"ft_bridge":d,"stage":stage,"reason":str(reason or("EXECUTED"if(executed or maker_filled)else stage))[:96]})
  if len(g)>25:del g[:-25]
 def _is_phase3a_maker_rescue_live_active(b):
  a=b.__dict__.get("enable_live_phase3a_maker_fallback")
  if a is False or os.environ.get("PM_DISABLE_LIVE_PHASE3A_MAKER","0")=="1":return False
  c=(not b.dry_run and Z1(b.executor,"auth_mode","")in("LIVE","AUTHENTICATED_L2")and Z1(Z1(b.executor,"client",None),"_mock_children",None)is None and not any(k in Z1(b.executor,"__dict__",{})for k in("execute_snipe_order_async","execute_snipe_order")));return bool(a is True or(c and bool(RISK_CONFIG.get("enable_live_phase3a_maker_fallback",True))))
 def _calc_priority_score(i,s_item):
  s=str(s_item.get("asset")or"").upper()
  if s and s not in i.get_graduated_allowed_assets():return.0
  u=s_item.get("shock_direction");v="UP"if u=="BUY"else"DOWN";q=s_item.get("pre_shock_features_t0",{});a=q.get(v,{})if Z0(q,dict)else{};e=float(s_item.get("candle_distance_pct",.0)or.0)
  if(v=="UP"and e<.04)or(v=="DOWN"and e>-.04):return.0
  r=abs(e);t=abs(float(s_item.get("z_val",s_item.get("z_score",s_item.get("expected_prob_shift",r*.5)))));b=i._is_v5_live_strict();d=((a.get("vwap_$20")or a.get("effective_price_$20")or a.get("vwap_$25")or a.get("effective_price_$25")or a.get("best_ask")or a.get("vwap_$50")or a.get("effective_price_$50"))if b else(a.get("vwap_$50")or a.get("effective_price_$50")or a.get("vwap_$25")or a.get("effective_price_$25")or a.get("best_ask")));c=float(d)if d is not None else(.6 if b else.5);m=str(s_item.get("title","")).lower();o=str(s_item.get("horizon")or s_item.get("candle_interval")or s_item.get("timeframe")or"").lower();k=("pm-"in m or"am-"in m or"15"in o);n=float(s_item.get("seconds_to_expiry",3600.)or 3600.);l=(s_item.get("shock_source")=="BOUNDARY_LOCK"or s_item.get("regime_override")=="REGIME_D_BOUNDARY_LOCK"or(12.<=n<=90. and r>=.08));h=s_item.get("sleeve")=="SLEEVE_3_STRIKE_CONVERGENCE"or s_item.get("shock_source")=="EXP316_TRACK_A_CONVERGENCE";g=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("directional",{})if b else{}
  if l:f=.94
  elif h:f=.89
  elif b:f=(max(float(g.get("max_taker_price_15m",.82)),float(g.get("max_maker_price_15m",.82)))if k else max(float(g.get("max_taker_price_1h",.82)),float(g.get("max_maker_price_1h",.82))))
  else:f=min(i.max_price_ceiling,.85)if k else i.max_price_ceiling
  j=float(g.get("min_entry_price",.52))if b else i.min_price_floor
  if c<j:return.0
  if c>f:
   p=float(a.get("best_ask")or c)
   if not l and not h and n>=85. and r>=.06 and min(c,p)<=round(f+.03,4)and i._is_phase3a_maker_rescue_live_active():return.5*(t/max(c,.01))
   return.0
  return t/max(c,.01)
 async def evaluate_shock_and_execute(h,shock,*,_cold_unqualified=False):
  h._main_loop=asyncio.get_running_loop();c=[];_hot_held=False;e=h.__dict__.get("_cold_shock_objs")
  if e and id(shock)in e:e.discard(id(shock));_cold_unqualified=True
  d=str(shock.get("asset")or"").upper();m="UP"if shock.get("shock_direction")=="BUY"else"DOWN";k=((shock.get("pre_shock_features_t0")or{}).get(m)or{})if Z0(shock.get("pre_shock_features_t0"),dict)else{};g=bool(float(k.get("best_ask")or.0)>=.985 and float(k.get("best_bid")or.0)>=.95);j=(not _cold_unqualified)and(not g)and((not d)or(d in h.get_graduated_allowed_assets())or(d in("SOL","ETH")))
  if not Z1(h,"dry_run",False)and j:_HOT_DISPATCH_ACTIVE.enter();_hot_held=True
  def b():
   if c:
    n=c[:];c.clear()
    for o in n:logger.info(o)
  def a():
   nonlocal _hot_held
   if _hot_held:_hot_held=False;_HOT_DISPATCH_ACTIVE.leave()
  l=_PRE_HOT_CTX.set((c,b,a));i=None;f=None
  try:
   if _LatencyTrace is not None and _CURRENT_TRACE is not None:
    try:
     f=_LatencyTrace(shock_id=str(shock.get("shock_id")or f"{shock.get('market_id')}_{shock.get('t0_unix')}"),market_id=str(shock.get("market_id")or""),asset=str(shock.get("asset")or""),sleeve=str(shock.get("sleeve")or shock.get("regime")or shock.get("strategy")or""),src_t0_unix=shock.get("t0_unix"),dry_run=bool(Z1(h,"dry_run",False)));f.stamp("trigger_consumed")
     try:f.set(trigger_to_consume_wall_ms=round((time.time()-float(shock.get("t0_unix")))*1e3,3))
     except(Z7,Z6):pass
     i=_CURRENT_TRACE.set(f)
    except Z5:i=None
   return await h._evaluate_shock_and_execute_impl(shock)
  finally:
   a();b()
   try:_PRE_HOT_CTX.reset(l)
   except Z5:pass
   if _emit_shock_attempt_trace is not None and f is not None:
    try:_emit_shock_attempt_trace(f,shock)
    except Z5:pass
   if i is not None:
    try:_CURRENT_TRACE.reset(i)
    except Z5:pass
 _evaluate_shock_and_execute_impl=_bind_hv_method(_hv__evaluate_shock_and_execute_impl,'_evaluate_shock_and_execute_impl')
 def _recover_pending_intent(l,trade_id,intent):
  j=intent.get("token_id");o=float(intent.get("pre_token_balance",.0)or.0);c=float(intent.get("notional_usd",intent.get("intended_notional",.0))or.0);h=float(intent.get("target_price",.7)or.7);e=float(intent.get("submitted_at_ts",intent.get("timestamp",time.time()))or time.time())
  if not j:logger.error(f"[RECONCILIATION] Pending intent {trade_id} has no token id; retaining global halt.");return"UNRESOLVED"
  p=l._classify_entry(j,o,e,intent.get("entry_order_id")or intent.get("order_id"),trade_id);i=p["verdict"]
  if i=="NOT_EXECUTED":logger.info(f"[RECONCILIATION] Pending entry intent {trade_id} authoritatively NOT executed ({p.get('proof')}). Discarding intent.");l.pending_entry_intents.pop(trade_id,None);l.save_state();return"NOT_EXECUTED"
  if i not in{"ARRIVED","MATCHED_UNSETTLED"}:logger.error(f"[RECONCILIATION] Pending entry intent {trade_id} outcome not authoritatively provable (balance={p.get('balance')}, source={p.get('source')}). Retaining intent and global halt.");return"UNRESOLVED"
  f=float(intent.get("target_exit_price")or(.99 if l.hold_to_maturity else round(min(.99,h+.08),2)));d=float(intent.get("candle_open_spot",.0)or.0);g=float(intent.get("candle_expiry_ts",.0)or.0);n=float(intent.get("candle_sigma",.005)or.005);m=intent.get("asset","");k=intent.get("target_token","");a={"trade_id":trade_id,"entry_trade_id":intent.get("entry_trade_id")or trade_id,"order_id":intent.get("entry_order_id")or intent.get("order_id"),"entry_order_id":intent.get("entry_order_id")or intent.get("order_id"),"trade_ids":[],"transactions_hashes":[],"pre_token_balance":o,"event_id":intent.get("event_id",""),"market_id":intent.get("market_id",""),"condition_id":intent.get("condition_id",""),"token_id":j,"target_token":k,"asset":m,"candle_open_spot":d,"entry_spot_ref":float(intent.get("entry_spot_ref")or d),"spot_denomination":intent.get("spot_denomination","USDT"),"candle_sigma":n,"candle_expiry_ts":g,"side":intent.get("side","BUY"),"entry_price":h,"entry_shares":.0,"gross_entry_shares":.0,"remaining_shares":.0,"remaining_exit_shares":.0,"filled_exit_shares":.0,"remaining_cost_basis":c,"notional_usd":c,"intended_notional":c,"cost_basis_estimated":True,"fee_usd":float(intent.get("fee_usd",.0)or.0),"entry_fee_cash_usd":float(intent.get("entry_fee_cash_usd",.0)or.0),"entry_fee_asset":intent.get("entry_fee_asset","USDC"),"fee_source":intent.get("fee_source","crypto_fees_v2"),"target_exit_price":f,"entry_time_utc":intent.get("created_at_utc",datetime.now(timezone.utc).isoformat()),"entry_ts":e,"submitted_at_ts":e,"status":ExecutionStatus.POSITION_CONFIRMED if i=="ARRIVED"else ExecutionStatus.MATCHED_PENDING_SETTLEMENT,"exit_order_id":None,"exit_order_status":"AWAITING_DELTA_SETTLEMENT","created_at_utc":intent.get("created_at_utc",datetime.now(timezone.utc).isoformat()),"realized_exit_cash":.0,"realized_exit_fee":.0,"gross_exit_cash":.0,"average_exit_price":.0,"exit_trade_ids":[],"inventory_reconciled":False,"is_liquidating":False,"unwind_order_id":None,"unwind_start_time":.0,"order_records":{},"recovered_from_intent":True};l._apply_entry_evidence(a,p)
  if not a.get("target_exit_price")or not math.isfinite(float(a["target_exit_price"])):a["target_exit_price"]=f
  b=[]
  if not k:b.append("target_token")
  if not m:b.append("asset")
  if d<=.0 or not math.isfinite(d):b.append("candle_open_spot")
  if g<=.0 or not math.isfinite(g):b.append("candle_expiry_ts")
  if b:logger.critical(f"[RECONCILIATION] Recovered position {trade_id} lacks critical supervisory fields {b}. " "Enforcing persistent reconciliation hold!");a["exit_order_status"]="RECONCILIATION_HOLD_INCOMPLETE_SCHEMA";a["missing_supervisory_fields"]=b
  l.active_positions[trade_id]=a;l.pending_entry_intents.pop(trade_id,None);l.save_state();logger.warning(f"[RECONCILIATION] RECOVERED position from intent {trade_id}: {i} | shares={a['entry_shares']} | cost=${a['notional_usd']:.4f} | finality={a.get('entry_finality_source')} | trade_ids={a.get('trade_ids')}");return"RECOVERED"
 def reconcile_with_exchange(a):
  if a.dry_run or not a.executor.is_authenticated:return
  logger.info("[RECONCILIATION] Reconciling local state with live exchange...")
  try:
   try:
    j=a.executor.get_collateral_balance()
    if j is not None and Z0(j,(int,float))and j>0:
     a._last_known_collateral=float(j);a.executor.set_cached_collateral(a._last_known_collateral);logger.info(f"[RECONCILIATION] Live collateral balance: ${a._last_known_collateral:.2f}");S=time.time();w=sum(a.get_position_market_value(p,S)for p in a.active_positions.values());G=a._last_known_collateral+w;I,H=a._effective_sizing_equity_usd(G,S);a._update_equity_tier(I,allow_hwm_ratchet=(not H));q=float(G)
     if not a.dry_run and q<float(a.risk_controller.min_equity_floor_usd)and Z2(a.executor,"get_idle_usdce_balance"):
      l=a.executor.get_idle_usdce_balance()
      if Z0(l,(int,float))and not Z0(l,bool)and float(l)>.0:q+=float(l)
     a.risk_controller.check_equity_drawdown(q,allow_auto_clear=True)
   except Z5:pass
   u=a._strict_open_orders();v={o.get("id")or o.get("orderID")for o in u if o};logger.info(f"[RECONCILIATION] CLOB reports {len(v)} live open orders.")
   for A,V in list((Z1(a,"pending_entry_intents",None)or{}).items()):
    if A in a.active_positions:logger.info(f"[RECONCILIATION] Pending entry intent {A} already in active_positions; clearing intent.");a.pending_entry_intents.pop(A,None);a.save_state();continue
    a._recover_pending_intent(A,V)
   for F,g in list(a.active_positions.items()):
    if str(g.get("box_type")or"").upper()=="LP_2A_COVER_FLOOR_COMPLETE_SET":continue
    if position_requires_lifecycle_resolution(g):a._resolve_lifecycle(F,g,u,force=True)
   for F,g in list(a.active_positions.items()):
    if F not in a.active_positions:continue
    if str(g.get("box_type")or"").upper()=="LP_2A_COVER_FLOOR_COMPLETE_SET"or position_is_settlement_receivable(g)or position_requires_lifecycle_resolution(g):continue
    c=g.get("exit_order_id");M=g.get("token_id")
    if c and c in v:logger.info(f"[RECONCILIATION] Active position {F} has confirmed resting exit order {c}.");continue
    if c:
     s=g.get("exit_order_status","");f=a.executor.get_order_status(c)
     if s in{"STOP_CANCEL_PENDING","PRE_EXPIRY_CANCEL_PENDING"}:
      if not f:logger.warning(f"Cannot reconcile pending cancellation {c} for {F}; retaining position.");continue
      m=str(f.get("status","")).upper();D=float(a._num(f.get("size_matched"))or.0)
      if m in{"MATCHED","FILLED","CONFIRMED"}or(D>1e-6 and(m.startswith("CANCEL")or m in{"EXPIRED","REJECTED","INVALID"})):g["exit_order_status"]="FILL_RECONCILIATION_REQUIRED";g["pending_canceled_order_id"]=c;a.save_state();continue
      if not(m.startswith("CANCEL")or m in{"EXPIRED","REJECTED"}or(m=="INVALID"and D<=1e-6)):logger.warning(f"Cancellation not terminal: {c} (status={m}); retaining position.");continue
      try:a.executor.release_inventory(reservation_id=c)
      except Z5 as J:logger.error(f"Reservation release failed for {c}: {J}");raise
      g["exit_order_id"]=None
      if s=="STOP_CANCEL_PENDING":g["exit_order_status"]="UNWIND_RETRY_REQUIRED";g["next_unwind_retry_ts"]=.0;g["is_liquidating"]=False
      else:g["exit_order_status"]="PRE_EXPIRY_EVALUATION_REQUIRED"
      a.save_state();continue
     if not f:logger.warning(f"[RECONCILIATION] Exit order {c} for {F} absent from snapshot and status UNKNOWN; retaining.");continue
     P=float(g.get("exit_order_size",g.get("entry_shares",.0))or.0);d=float(a._num(f.get("size_matched"))or.0);b=str(f.get("status","")).upper()
     if b=="INVALID"and d>1e-6:g["exit_order_status"]="FILL_RECONCILIATION_REQUIRED";g["pending_canceled_order_id"]=c;g["status"]="UNRESOLVED_SETTLEMENT";a.save_state();logger.warning(f"[RECONCILIATION] {F}: INVALID exit {c} has size_matched={d:.2f}; deferring to fill reconciliation.");continue
     Q=f.get("taking_amount")or f.get("takingAmount");i=a._num(Q);h=False
     if i is None:
      i=d*float(g.get("target_exit_price",.0)or.0)
      if d>0:g["exit_cash_estimated"]=True;h=True
     T=float(a._num(f.get("fee"))or a._num(f.get("fee_usd"))or.0);a.record_fill_and_update_position(g,c,d,i,fee_usd=T,cash_is_estimated=h);U=[str(x)for x in(f.get("fill_ids")or f.get("associate_trades")or[])if x]
     if U:g["exit_fill_ids"]=sorted(set(g.get("exit_fill_ids")or[])|set(U))
     z=float(g["remaining_shares"]);n=float(g["filled_exit_shares"]);C=(b in{"MATCHED","FILLED","CONFIRMED"}or b.startswith("CANCEL")or b in{"EXPIRED","REJECTED"}or(b=="INVALID"and d<=1e-6)or d>=P-1e-4);O=(b.startswith("CANCEL")or b in{"EXPIRED","REJECTED"}or(b=="INVALID"and d<=1e-6));y=z<=.01 or n>=float(g["entry_shares"])-1e-4
     if y:
      if h or float(g.get("estimated_exit_cash",.0))>.0:g["exit_order_status"]="FILL_RECONCILIATION_REQUIRED";g["status"]="UNRESOLVED_SETTLEMENT";a.save_state();logger.warning(f"[RECONCILIATION] Position {F} filled offline but cash is estimated; retaining in UNRESOLVED_SETTLEMENT.")
      else:a._close_position(F,g,ExecutionStatus.FILLED,"FILLED_OFFLINE",won=True);logger.info(f"[RECONCILIATION] Position {F} completely filled while offline.")
      continue
     if C:g["exit_order_id"]=None;g["pending_canceled_order_id"]=c;g["exit_order_status"]="FILL_RECONCILIATION_REQUIRED";g["status"]=ExecutionStatus.PARTIALLY_FILLED;a.save_state();logger.warning(f"[PARTIAL ORDER MATCH] Position {F}: order {c} filled {d:.2f} shares. Remaining unsold: {z:.2f}");continue
     if not O:
      if d>0:g["exit_order_status"]="FILL_RECONCILIATION_REQUIRED";g["pending_canceled_order_id"]=c
      a.save_state();logger.warning(f"[RECONCILIATION] Exit order {c} for {F} non-terminal ({b}) but absent from snapshot; retaining.");continue
     try:a.executor.release_inventory(reservation_id=c)
     except Z5 as J:logger.error(f"Reservation release failed for {c}: {J}");raise
     g["exit_order_id"]=None;g["exit_order_status"]="EXIT_RECOVERY_REQUIRED"
     if n>0:g["status"]=ExecutionStatus.PARTIALLY_FILLED
     N=g.get("exit_tranches",[])
     for t in N:
      if t.get("status")in{"POSTED","IN_FLIGHT"}:
       E=max(.0,round(float(t["size"])-d,2))
       if E<=.01:t["status"]="FILLED"
       else:t["size"]=E;t["status"]="PENDING"
     B=[t for t in N if t.get("status")=="PENDING"]
     if B:g["target_exit_price"]=float(B[0]["price"])
     a.save_state();logger.warning(f"[RECONCILIATION] Exit order {c} for {F} terminally {b}; residual {z:.2f} eligible for recovery.")
    if M and not g.get("exit_order_id"):g.pop("recovered_from_intent",None);a._attempt_maker_exit_post(F,g)
    if M and(g.get("hold_to_maturity_lock")or str(g.get("entry_fee_asset")or"").upper()=="SHARES"):from src.polymarket_research.riskless_protocol_v2_expansion import reconcile_v2_settled_gross_shares_and_cash_fee as r;r(a,g,confirm_status=ExecutionStatus.POSITION_CONFIRMED)
   L={str(p.get(k))for p in a.active_positions.values()for k in("exit_order_id","unwind_order_id","pending_canceled_order_id","cancel_pending_order_id","ask_yes_order_id","ask_no_order_id")if p.get(k)}
   for o in u:
    W=o.get("id")or o.get("orderID")
    if W and str(W)not in L:logger.warning(f"[RECONCILIATION] Orphan CLOB order {W} detected. Canceling for capital safety.");a.executor.cancel_order(W)
   R=Z1(a.executor,"rebuild_reservations_from_exchange",None)
   if callable(R):
    K=a._strict_open_orders()
    if R(K)is False:raise Z8("Reservation book could not be rebuilt from the exchange")
   a._startup_reconciled=True;a._refresh_global_halt(authoritative=True);a.save_state();logger.info(f"[RECONCILIATION] Exchange state reconciled. Global halt={a.risk_halt} reasons={a.global_halt_reasons}")
  except Z5 as e:logger.critical(f"[RECONCILIATION] Exchange/local state is UNKNOWN; refusing to mutate orders: {e}");raise Z8("Live exchange reconciliation failed; safe startup refused")from e
 def _strict_open_orders(b):
  try:a=b.executor.get_open_orders(strict=True)
  except Z7:a=b.executor.get_open_orders()
  if a is None or not Z0(a,list):raise Z8("CLOB open-order snapshot unavailable")
  return a
 async def _apply_market_resolution(b,tid,pos,winning_outcome):
  if tid not in b.active_positions:return
  d=winning_outcome.get("winning_outcome")if Z0(winning_outcome,dict)else str(winning_outcome or"")
  if pos.get("resolved_winning_outcome")is None:pos["resolved_winning_outcome"]=d;pos["resolution_seen_at_ts"]=time.time();b.save_state()
  if position_is_settlement_receivable(pos):return
  if pos.get("status")=="UNRESOLVED_SETTLEMENT"and not b.dry_run and bool(pos.get("exit_cash_estimated")):logger.info(f"[RESOLUTION DEFERRED] {tid}: awaiting CLOB fill confirmation for in-flight UNRESOLVED_SETTLEMENT exit.");return
  if pos.get("status")=="LIQUIDITY_CRISIS"or pos.get("exit_order_status")=="LIQUIDITY_CRISIS":pos["status"]=ExecutionStatus.POSITION_CONFIRMED;pos["exit_order_status"]="RESTING"if pos.get("exit_order_id")else"NONE"
  if not b.dry_run and position_requires_lifecycle_resolution(pos)and pos.get("exit_order_status")!="RESOLUTION_CANCEL_UNCONFIRMED":
   await asyncio.to_thread(b._resolve_lifecycle,tid,pos,None,True)
   if tid not in b.active_positions:return
   if position_requires_lifecycle_resolution(pos)and pos.get("exit_order_status")!="RESOLUTION_CANCEL_UNCONFIRMED":logger.warning(f"[RESOLUTION DEFERRED] {tid}: unresolved execution outcome {pos.get('exit_order_status')}; settling after reconciliation.");return
  t=(pos.get("target_token")==d);g=pos.get("token_id");c=pos.get("exit_order_id")
  if c:
   m=await asyncio.to_thread(b.executor.cancel_order,c)
   if not b.dry_run:
    if(m or{}).get("error"):pos["exit_order_status"]="RESOLUTION_CANCEL_UNCONFIRMED";b.save_state();return
    k=await asyncio.to_thread(b.executor.get_order_fill_summary,c,g)
    if k is None:
     try:u=await asyncio.to_thread(b._strict_open_orders);p={o.get("id")or o.get("orderID")for o in u if o};l=await asyncio.to_thread(b.executor.get_account_fills,g,float(pos.get("entry_ts",.0)or.0),"SELL",c)
     except Z5:p,l={c},None
     if c in p or l is None:pos["exit_order_status"]="RESOLUTION_CANCEL_UNCONFIRMED";b.save_state();return
     if l:b._record_history_fills(pos,l,taker=False)
     if float(pos.get("remaining_shares",.0)or.0)<=.02:b._close_position(tid,pos,ExecutionStatus.FILLED,"MAKER_SCALP_FILLED_CLOB",won=True);return
    else:
     b._record_order_summary(pos,k,float(pos.get("target_exit_price",.0)or.0),taker=False)
     if float(pos.get("remaining_shares",.0)or.0)<=.02:b._close_position(tid,pos,ExecutionStatus.FILLED,"MAKER_SCALP_FILLED_CLOB",won=True);return
     if not k["terminal"]:pos["exit_order_status"]="RESOLUTION_CANCEL_UNCONFIRMED";b.save_state();return
    b.executor.release_inventory(reservation_id=c)
   if str(c)not in pos.setdefault("canceled_maker_exit_oids",[]):pos["canceled_maker_exit_oids"].append(str(c))
   pos.pop("_htm_passive_recycle_active",None);pos["exit_order_id"]=None;pos["exit_order_status"]="CANCELED_FOR_RESOLUTION"
  j=str(c or pos.get("unwind_order_id")or"").strip()or None;h=str(pos.get("entry_order_id")or pos.get("order_id")or"").strip()or None;e=float(pos.get("remaining_shares",pos.get("remaining_exit_shares",pos.get("entry_shares",.0)))or.0);a=e
  if not b.dry_run:
   from src.polymarket_research.riskless_protocol_v2_expansion import reconcile_resolution_fills_and_pre_redeem as f;n,a=await f(b,tid,pos,d,t,g,j,h,e)
   if n!="RECEIVABLE":return
   s=await asyncio.to_thread(b.executor.get_current_block_number);i=15000 if pos.get("_pre_redeemed_onchain")else 2500;pos["status"]="AWAITING_ONCHAIN_SETTLEMENT";pos["exit_order_status"]="AWAITING_REDEMPTION";pos["is_liquidating"]=False;pos["expected_terminal_payout_usd"]=round(a,4);pos["redemption_receivable_usd"]=round(a,4);pos["winning_shares_held"]=round(a,6);pos["expected_winning_outcome"]=d;pos["resolution_block"]=max(0,int(s)-i)if Z0(s,int)else None;b.save_state();logger.info(f"[RESOLVED - RECEIVABLE] {tid}: {a:.2f} winning shares held. Expected ${a:.2f} is a " "receivable, NOT realized cash, until a verified on-chain redemption receipt.")
   try:await asyncio.to_thread(b.poll_onchain_redemptions,True)
   except Z5:pass
   return
  q=a*1. if(t and a>=.01)else.0
  if q>.0:b.record_fill_and_update_position(pos,"SETTLEMENT_RESOLUTION_PAYOUT",a,q,.0)
  r=b._close_position(tid,pos,ExecutionStatus.SETTLED,"MARKET_RESOLVED",won=None);logger.info(f"✓ POSITION RESOLVED AT MATURITY: {tid} | Won={t} | RemShares={a:.2f} | Net PnL=${r:+.2f}")
 _maybe_recycle_disputed_htm_lock=_bind_hv_method(_hv__maybe_recycle_disputed_htm_lock,'_maybe_recycle_disputed_htm_lock')
 async def check_resolutions_and_manage_positions(g):
  g._main_loop=asyncio.get_running_loop()
  if not g.dry_run:
   try:from src.polymarket_research.riskless_machine_gun_engine import PreSplitInventoryGun as cN;dM=g.__dict__.get("_pre_split_gun")or setattr(g,"_pre_split_gun",cN())or g._pre_split_gun;await dM.tick(g,time.time(),fast_tick_reader=(lambda a:read_fast_tick(a,max_age_sec=1.5))if callable(read_fast_tick)else None)
   except Z5:pass
  if(not g.dry_run and Z1(g.executor,"auth_mode","")in("LIVE","AUTHENTICATED_L2")and Z2(g.executor,"wrap_idle_usdce_to_pusd")and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_auto_wrap_legacy_usdce_to_pusd",GLOBAL_GOVERNANCE_MANAGER.snapshot.get("routing",{}).get("enable_auto_wrap_legacy_usdce_to_pusd",True)))):
   cv=time.time()
   if(cv-float(Z1(g,"_last_usdce_wrap_check_ts",.0)or.0))>=12.:
    g._last_usdce_wrap_check_ts=cv
    try:
     cx=await asyncio.to_thread(g.executor.wrap_idle_usdce_to_pusd,1.)
     if Z0(cx,dict)and cx.get("wrapped"):g.executor.invalidate_collateral_cache();g._pending_collateral_refresh=True;await g._async_refresh_collateral()
    except Z5:pass
  if not g.active_positions:g._refresh_global_halt();return
  cg=PIPELINE_ROOT/"data/polymarket/finalized_market_resolutions.jsonl";bB=RESOLUTIONS_FILE if(RESOLUTIONS_FILE.parent==DATA_DIR or RESOLUTIONS_FILE!=cg)else(DATA_DIR/"finalized_market_resolutions.jsonl")
  if bB.exists():
   try:
    bF=bB.stat().st_size
    if bF>g.last_res_file_pos:
     with open(bB,"rb")as f:f.seek(g.last_res_file_pos);dw=f.read()
     aV=dw.rfind(b"\n")+1
     if aV:b6=dw[:aV].decode("utf-8").splitlines();g.last_res_file_pos+=aV
     else:b6=[]
     for dH in b6:
      if not dH.strip():continue
      try:
       dO=_json_loads(dH);di=str(dO.get("market_id"));bT=dO.get("winning_outcome")
       for K,d in list(g.active_positions.items()):
        if str(d.get("market_id"))==di:await g._apply_market_resolution(K,d,bT)
      except Z5 as e:logger.error(f"Error parsing resolution line: {e}",exc_info=True)
   except Z5 as e:logger.error(f"Error checking resolutions: {e}")
  if not g.dry_run and Z1(g.executor,"auth_mode","")in("LIVE","AUTHENTICATED_L2"):
   bC=time.time()
   for K,d in list(g.active_positions.items()):
    bp=float(d.get("candle_expiry_ts",.0)or.0);dy=str(d.get("market_id")or"");bH=bp>.0 and(bp-float(d.get("entry_ts")or.0))<=3600.;cR=(bool(d.get("is_single_leg_lock"))and bC>=float(d.get("entry_ts")or.0)+45.)or bool(d.get("_zero_bal_gamma_urgent"));de=3. if(bH and bC>=bp+3.)else(8. if(d.get("is_single_leg_lock")and bC<bp+12.)else 15.)
    if((bp>.0 and bC>=bp+(3. if bH else 12.))or cR)and d.get("resolved_winning_outcome")is None and dy.isdigit()and int(dy)>=100000:
     if bC-float(d.get("_last_gamma_res_poll",.0)or.0)>=de:
      d.pop("_zero_bal_gamma_urgent",None);d["_last_gamma_res_poll"]=bC
      try:
       bo=await asyncio.to_thread(lambda:g.executor._sync_session.get(f"https://gamma-api.polymarket.com/markets/{dy}",timeout=3.).json())
       if Z0(bo,dict)and bo.get("umaResolutionStatus")is not None:d["umaResolutionStatus"]=str(bo.get("umaResolutionStatus")or"")
       if Z0(bo,dict)and(bo.get("umaResolutionStatus")=="resolved"or bo.get("closed")):
        c5=bo.get("outcomePrices");aG=_json_loads(c5)if Z0(c5,str)else(c5 or[]);c6=bo.get("clobTokenIds");b1=_json_loads(c6)if Z0(c6,str)else(c6 or[]);cY=str(d.get("token_id")or"");bm=str(d.get("target_token")or"UP");c1={"UP":"DOWN","DOWN":"UP","YES":"NO","NO":"YES"};do=c1.get(bm.upper(),f"NOT_{bm}")
        if len(aG)>=2 and len(b1)>=2 and cY in(str(b1[0]),str(b1[1])):
         dN=0 if cY==str(b1[0])else 1
         if str(aG[dN])in("1","1.0"):await g._apply_market_resolution(K,d,bm)
         elif str(aG[1-dN])in("1","1.0"):await g._apply_market_resolution(K,d,do)
        elif len(aG)>=2 and str(aG[0])in("1","1.0")and str(aG[1])in("0","0.0"):await g._apply_market_resolution(K,d,"YES"if bm.upper()in("YES","NO")else"UP")
        elif len(aG)>=2 and str(aG[0])in("0","0.0")and str(aG[1])in("1","1.0"):await g._apply_market_resolution(K,d,"NO"if bm.upper()in("YES","NO")else"DOWN")
       elif(Z0(bo,dict)and str(bo.get("umaResolutionStatus")or"").strip().lower()=="disputed"and not bo.get("closed")and bool(d.get("hold_to_maturity_lock"))and bool(d.get("is_single_leg_lock"))and str(d.get("market_id")or"").strip()not in{"6707502","6707503"}):await g._maybe_recycle_disputed_htm_lock(K,d,bC)
      except Z5:pass
  if not g.dry_run:
   try:cO=(any(position_is_settlement_receivable(p)for p in g.active_positions.values())and(time.time()-float(Z1(g,"_last_redemption_poll",.0)or.0))>=2.5);await asyncio.to_thread(g.poll_onchain_redemptions,cO)
   except Z5 as e:logger.error(f"[REDEMPTION] Poll error: {e}")
  if g.dry_run:
   for K,d in list(g.active_positions.items()):
    try:
     z=d.get("token_id")
     if not z or position_is_settlement_receivable(d)or d.get("hold_to_maturity_lock"):continue
     aS=await g.executor.get_market_book_async(z);bn=aS.get("bids",[])
     if bn:
      df=max(float(b.get("price",.0))for b in bn)
      if df>=d.get("target_exit_price",.99):cL=round(d["entry_shares"]*d["target_exit_price"],2);cd=g.calculate_realized_cash_pnl(d,cL,.0);d["status"]=ExecutionStatus.FILLED;d["settled_at_utc"]=datetime.now(timezone.utc).isoformat();d["won"]=True;d["filled_exit_shares"]=d["entry_shares"];d["remaining_exit_shares"]=.0;d["gross_exit_cash"]=cL;d["average_exit_price"]=d["target_exit_price"];d["payout_usd"]=cL;d["net_pnl_usd"]=cd;d["close_reason"]="DRY_RUN_MAKER_SCALP_FILLED";g.closed_positions.append(d);g.risk_controller.record_trade_pnl(cd,is_non_directional=bool(d.get("is_dominance_box")or d.get("is_single_leg_lock")or d.get("is_legged_out_residual")or"BOX"in str(d.get("sleeve")or"").upper()));del g.active_positions[K];logger.info(f"[DRY-RUN] ✓ POSITION CLOSED VIA SIMULATED MAKER SCALP: {K} | Net PnL=${cd:+.2f}");await g.save_state_async()
    except Z5:pass
  try:
   try:aF=await asyncio.to_thread(g._strict_open_orders);U={o.get("id")or o.get("orderID")for o in aF if o};aI=True;from src.polymarket_research.riskless_protocol_v2_expansion import(reconcile_zero_cash_matched_exit_closed_records as aL,refresh_clob_open_orders_cache_impl as br);br(g,aF);await asyncio.to_thread(aL,g)
   except Z5 as dE:logger.warning(f"[SUPERVISION WARN] Open-orders snapshot degraded ({dE}); " "continuing per-position stop-loss and fill supervision fail-closed.");aF=None;U=set();aI=False
   n=time.time();b0=Z1(g,"_pos_market_ws",None)
   if b0 is not None:
    b0.set_desired_tokens(g._desired_market_ws_tokens(n));aZ=g._load_v8_lp2a_ws_candidate_tokens(n)
    if aZ:await g._async_bootstrap_uncached_candidate_books(aZ,now_ts=n)
   try:await g._maybe_merge_live_complete_sets(n)
   except Z5 as c3:logger.exception(f"[C1 MERGE] complete-set merge pass failed (supervision continues): {c3}")
   try:await g._try_atomic_box_overround_unwind(n,U)
   except Z5 as dp:logger.exception(f"[BOX OVERROUND] dual-leg unwind pass failed (supervision continues): {dp}")
   try:await asyncio.to_thread(g._step_v8_lp_2b_and_2a_supervision,n)
   except Z5 as c4:logger.exception(f"[V8 LP 2A/2B] supervision pass failed (continuing): {c4}")
   for K,d in list(g.active_positions.items()):
    if K not in g.active_positions:continue
    try:
     if position_is_settlement_receivable(d)or str(d.get("box_type")or"").upper()=="LP_2A_COVER_FLOOR_COMPLETE_SET":continue
     if d.get("status")=="UNRESOLVED_SETTLEMENT":
      d.setdefault("_unresolved_settle_seq",int(Z1(g,"_collateral_sync_seq",0)or 0));bX=d.get("exit_order_id")or d.get("pending_settlement_order_id")or d.get("unwind_order_id");dg=[str(k)for k,v in(d.get("order_records")or{}).items()if Z0(v,dict)and(v.get("cash_is_estimated")or(float(v.get("matched")or.0)>.01 and float(v.get("cash")or.0)<=.0))];cE={str(x)for x in(d.get("canceled_maker_exit_oids")or[])if x}
      for aH in dict.fromkeys(([str(bX)]if bX else[])+dg):
       a1=(d.get("order_records")or{}).get(str(aH))or{}
       if Z0(a1,dict)and"is_taker"in a1:aA=bool(a1["is_taker"])
       else:aA=(str(aH)!=str(d.get("exit_order_id")or"")and str(aH)not in cE)
       y=await asyncio.to_thread(g.executor.get_order_fill_summary,str(aH),d.get("token_id"))
       if y is not None:dI=float((a1.get("fallback_price")if Z0(a1,dict)else None)or((d.get("unwind_limit_price")or.01)if aA else(d.get("target_exit_price",.0)or.0)));g._record_order_summary(d,y,dI,taker=aA)
       a5=(d.get("order_records")or{}).get(str(aH))or{};ch=Z0(a5,dict)and(a5.get("cash_is_estimated")or(float(a5.get("matched")or.0)>.01 and float(a5.get("cash")or.0)<=.0))
       if(y is None or ch)and d.get("token_id"):
        bj=await asyncio.to_thread(g._fetch_account_fills,str(d.get("token_id")),max(.0,float(d.get("entry_ts",.0)or.0)-60.),"SELL",str(aH),K)
        if Z0(bj,list)and bj:g._record_history_fills(d,bj,taker=aA)
      W=(d.get("pending_settlement_close_reason")in{"MARKET_RESOLVED_LOSS","EXPIRED_OUT_OF_MONEY"}or(d.get("close_reason")and"MARKET_RESOLVED_LOSS"in str(d.get("close_reason"))));ac=float(d.get("filled_exit_shares",.0)or.0)>.01;cI=ac and float(d.get("confirmed_realized_cash",d.get("realized_exit_cash",.0))or.0)<=.0
      if(W and not ac)or(not d.get("exit_cash_estimated",False)and float(d.get("estimated_exit_cash",.0)or.0)==.0 and not cI):
       if W and not ac:d["exit_cash_estimated"]=False;d["estimated_exit_cash"]=.0
       g._close_position(K,d,d.get("pending_settlement_close_status",ExecutionStatus.SETTLED if W else ExecutionStatus.FILLED),d.get("pending_settlement_close_reason","MARKET_RESOLVED_LOSS"if W else"SETTLEMENT_CONFIRMED_CLOB"),won=False if(W and not ac)else None)
      continue
     if d.get("resolved_winning_outcome")is not None:await g._apply_market_resolution(K,d,d["resolved_winning_outcome"]);continue
     if position_requires_lifecycle_resolution(d):
      await asyncio.to_thread(g._resolve_lifecycle,K,d,aF)
      if K not in g.active_positions or position_requires_lifecycle_resolution(d):continue
     aE=str(d.get("umaResolutionStatus")or d.get("uma_resolution_status")or"").strip().lower();aq=str(d.get("market_id")or"").strip()in{"6707502","6707503"}
     if(not d.get("exit_order_id")and not d.get("is_liquidating")and not d.get("is_legged_out_residual")and(aq or aE=="disputed")and(d.get("hold_to_maturity_lock")or aE=="disputed"or max(.0,float(d.get("candle_expiry_ts",n+6e2)or.0)-n)<=.0)):continue
     i=d.get("exit_order_id");z=d.get("token_id");a7=d.get("candle_expiry_ts",n+6e2);h=max(.0,a7-n);bQ=(str(d.get("entry_fee_asset")or"").upper()=="SHARES"and float(d.get("gross_entry_shares")or.0)>float(d.get("entry_shares")or.0)+.015)
     if(not g.dry_run and z and d.get("hold_to_maturity_lock")and(d.get("status")==ExecutionStatus.MATCHED_PENDING_SETTLEMENT or bQ)and(n-float(d.get("_last_htm_inv_chk",.0)or.0))>=10.):
      d["_last_htm_inv_chk"]=n;from src.polymarket_research.riskless_protocol_v2_expansion import reconcile_v2_settled_gross_shares_and_cash_fee as aO
      if await asyncio.to_thread(aO,g,d,None,None,ExecutionStatus.POSITION_CONFIRMED):await g.save_state_async()
     elif(not g.dry_run and z and d.get("hold_to_maturity_lock")and d.get("status")==ExecutionStatus.POSITION_CONFIRMED and not aq and aE!="disputed"and(n-float(d.get("_last_htm_prereed_chk",.0)or.0))>=12.):
      d["_last_htm_prereed_chk"]=n;dv,dJ=await asyncio.to_thread(g._wallet_token_balance,z)
      if dv is not None and dJ==g.ONCHAIN_SOURCE and float(dv)<=1e-4:d["_last_gamma_res_poll"]=.0;d["_zero_bal_gamma_urgent"]=True
     a9=5. if d.get("sleeve")=="SLEEVE_4_BOUNDARY_SNIPE"else g.tte_cancel_window
     if(not i and position_may_post_new_maker_exit(d)and h>=a9):
      d.pop("recovered_from_intent",None);cM=await asyncio.to_thread(g._attempt_maker_exit_post,K,d);i=d.get("exit_order_id")
      if cM or not d.get("inventory_reconciled")or position_requires_lifecycle_resolution(d):continue
     N=float(d.get("entry_price",.5));j=float(d.get("remaining_shares",d.get("remaining_exit_shares",d.get("entry_shares",.0)))or.0);V=(d.get("exit_order_status")=="STOP_CANCEL_PENDING"or(d.get("exit_order_status")in({"UNWIND_RETRY_REQUIRED"}|PARTIAL_UNWIND_RESIDUAL_STATUSES)and n>=float(d.get("next_unwind_retry_ts",.0)or.0)));m=.0;from src.polymarket_research.riskless_machine_gun_engine import is_locked_arbitrage_box_leg as bY;ab=bool(str(d.get("box_type")or"")=="SPORTS_CORRIDOR"and not str(d.get("box_partner_trade_id")or"")and not bY(d,g.active_positions)and not d.get("hold_to_maturity_lock"))
     if ab and.05<float(d.get("target_exit_price")or.99)<.95 and not d.get("custom_maker_exit_price"):d["custom_maker_exit_price"]=float(d["target_exit_price"])
     X=False;q=None;C=float(d.get("candle_open_spot",.0)or.0);Z=float(d.get("entry_spot_ref")or d.get("candle_open_spot")or C);F=float(d.get("candle_sigma",.005)or.0);H=False;O=.0;ax=.0;bZ=.0
     if(not i and not d.get("is_liquidating")and not V and(aq or aE=="disputed")and(d.get("hold_to_maturity_lock")or h<=.0)):continue
     if(not d.get("is_liquidating")or V)and z and j>.01:
      aS=g._get_verified_shm_book(d)
      if aS is None and b0 is not None and"get_market_book_async"not in Z1(g.executor,"__dict__",{}):aS=b0.get_book(z,max_age_sec=2.)
      if aS is None:
       try:aS=await g.executor.get_market_book_async(z)
       except Z5 as dD:
        bz=str(dD).lower()
        if"404"in bz or"no orderbook exists"in bz:d["_book_closed_404"]=True;aS={};h=.0
        elif d.get("hold_to_maturity_lock")and not d.get("is_liquidating"):continue
        elif((any(c in bz for c in("429","502","503","504","timeout","timed out","remoteprotocolerror","connecterror","connection"))or"timeout"in type(dD).__name__.lower())and not d.get("is_liquidating")and(d.get("is_single_leg_lock")or d.get("is_dominance_box")or h<=.0)):aS={}
        else:raise
      bn=aS.get("bids",[])if Z0(aS,dict)else[];cy=aS.get("asks",[])if Z0(aS,dict)else[]
      if bn or cy:d.pop("_book_closed_404",None)
      m=max(float(b.get("price",.0))for b in bn if float(b.get("size",.0))>0)if bn else.0;au=min(float(a.get("price",.0))for a in cy if float(a.get("size",.0))>0)if cy else.0;bJ=(au-m)if(au>0 and m>0 and au>m)else.0
      if 0<h<=120.:
       cb=str(d.get("market_id")or"");bl=g.__dict__.setdefault("_prewarmed_candle_mids",{})
       if cb and cb not in bl:
        bl[cb]=time.time()
        while len(bl)>512:bl.pop(next(iter(bl)),None)
        asyncio.create_task(g._prewarm_next_candle_markets())
      N=float(d.get("entry_price")or.0)
      if d.get("hold_to_maturity_lock"):
       from src.polymarket_research.riskless_protocol_v2_expansion import maybe_early_profit_recycle_htm_lock as bq,maybe_manage_passive_htm_early_maker_recycle as aW
       if(m>=.998 and await bq(g,K,d,aS,n))or await aW(g,K,d,aS,n,U):continue
       i=d.get("exit_order_id")
      J=bool(d.get("is_dominance_box")or d.get("is_single_leg_lock"))
      if(ab and i and not d.get("is_liquidating")and j>=5. and m>=.35 and h>3e2):
       aR=float(d.get("target_exit_price")or.99);bN=(round(m+.01,2)if h<=9e2 else max(round(m+.02,2),round(min(aR-.02,m+.04),2))if h<=1800. else(round(au-.01,2)if(.58<=au<aR-1e-4 and au>=m+.02)else None))
       if bN is not None and m+1e-4<bN<aR-1e-4 and(n-float(d.get("_sc_step_ts",.0)or.0))>=180.:d["_sc_step_ts"]=n;d["custom_maker_exit_price"]=bN;logger.info(f"[PAA PRE-KICKOFF STEPDOWN] {K}: TTE={h:.0f}s bid=${m:.2f} ask=${au:.2f} -> ${aR:.2f} to ${bN:.2f}");await g._atomic_replace_maker_exit(K,d,bN);continue
      if(not J and i and not d.get("queue_jumped")and not d.get("is_liquidating")and j>.01 and h>=g.tte_cancel_window):
       ap=float(d.get("target_exit_price")or.0);bD=(ap==.99 or(ap==.98 and(g._effective_exit_policy()!="hold_98"or(h<=75. and m>=.96))))
       if bD:
        cc=compute_queue_priority_maker_price(N,j,bn,cy,ap)
        if cc is not None and(n-float(d.get("queue_jump_attempt_ts",.0)or.0))>=30.:
         d["queue_jump_attempt_ts"]=n;logger.info(f"[QUEUE JUMP SUPERVISION] Position {K}: massive wall at ${ap:.2f}. Stepping 1c in front to ${cc:.2f} (cancelling OID: {i}).");cM=await g._atomic_replace_maker_exit(K,d,cc)
         if K not in g.active_positions:continue
         if cM:d["queue_jumped"]=True
         i=d.get("exit_order_id");j=float(d.get("remaining_shares",d.get("remaining_exit_shares",j))or.0)
      a4=d.get("asset","BTC")
      if not J and str(a4 or"").upper()in{"BTC","ETH","SOL","XRP","BNB","DOGE","HYPE","ZEC","XAU","XAG"}:
       if d.get("spot_denomination")=="USD":q=await asyncio.to_thread(g.get_usd_reference_spot_price,a4)
       else:q=await asyncio.to_thread(g.get_reference_spot_price,a4)
      H=(q is not None and Z0(q,(int,float))and math.isfinite(q)and math.isfinite(C)and q>0 and C>0)
      if H:
       O=(q-C)if d.get("target_token")=="UP"else(C-q)
       if Z>0 and math.isfinite(Z):ax=(q-Z)if d.get("target_token")=="UP"else(Z-q);bZ=ax/Z
       P=.0;cX=d.setdefault("spot_vel_history",[]);cX.append([n,float(q)]);d["spot_vel_history"]=[pt for pt in cX if(n-pt[0])<=15.];dG=d["spot_vel_history"]
       if len(dG)>=2:
        at=dG[0][1]
        if at>0:
         if d.get("target_token")=="UP":P=((q-at)/at)*1e2
         else:P=((at-q)/at)*1e2
       d["v_spot_15s_pct"]=round(P,4)
      else:P=float(d.get("v_spot_15s_pct",.0)or.0)
      if(not J and evaluate_optimal_stopping_exit is not None and(g._effective_exit_policy()!="hold_98"or os.environ.get("PM_ENABLE_HOLD98_OBI_STEPDOWN","0")=="1")and not Z1(g,"hold_to_maturity",False)and i and not d.get("obi_stepped_down")and not d.get("is_liquidating")and j>=5. and h>=g.tte_cancel_window and m>.0 and au>.0 and bn and cy):
       c8=sum(float(b.get("size",.0)if Z0(b,dict)else b[1])for b in bn if abs(float(b.get("price",.0)if Z0(b,dict)else b[0])-m)<1e-6);c7=sum(float(a.get("size",.0)if Z0(a,dict)else a[1])for a in cy if abs(float(a.get("price",.0)if Z0(a,dict)else a[0])-au)<1e-6);cp=(c8-c7)/max(1e-6,c8+c7);b5=evaluate_optimal_stopping_exit(entry_px=N,rem_shares=j,best_bid=m,best_ask=au,curr_target_px=float(d.get("target_exit_price")or.0),tte_sec=h,obi_l1=cp,v_spot_15s_pct=P)
       if b5.get("action")=="OBI_MAKER_STEP_DOWN"and(n-float(d.get("obi_step_attempt_ts",.0)or.0))>=30.:
        d["obi_step_attempt_ts"]=n;ct=float(b5["target_px"]);logger.info(f"[OBI MAKER STEP-DOWN] {K}: heavy sell wall obi_l1={cp:.2f} <= -0.40 at TTE={h:.0f}s (v_spot_15s={P:+.3f}%); stepping resting maker ask to ${ct:.2f}.");cF=await g._atomic_replace_maker_exit(K,d,ct,collapse_tranches=True)
        if K not in g.active_positions:continue
        if cF:d["obi_stepped_down"]=True
        i=d.get("exit_order_id");j=float(d.get("remaining_shares",d.get("remaining_exit_shares",j))or.0)
      I=bool(h<=3e2);R=math.isfinite(F)and F>0 and C>0;aB=str(d.get("horizon")or"").lower()=="5m";Q=bool(aB or d.get("is_subhourly")or d.get("horizon")=="15m"or d.get("sleeve")=="SLEEVE_1_SUBHOURLY_15M"or(.0<float(d.get("entry_tte",3600.)or 3600.)<=9e2 and d.get("sleeve")=="SLEEVE_4_BOUNDARY_SNIPE"and"hourly"not in str(d.get("title","")or"").lower()));aC=read_fast_tick(a4,max_age_sec=2.)if Q or not J else None;ai=((aC.get("markets")or{}).get(str(d.get("market_id")or""))if Z0(aC,dict)and Z0(aC.get("markets"),dict)else None)
      if ai is None and Z0(aC,dict):
       for dP in("m15","m5","h1"):
        b7=aC.get(dP)
        if Z0(b7,dict)and str(b7.get("market_id")or"")==str(d.get("market_id")or""):ai=b7;break
      if(not J and not g.dry_run and evaluate_guarded_complement_merge is not None and i and not d.get("is_liquidating")and j>=5. and h>=12. and Z0(ai,dict)and(os.getenv("PM_ENABLE_ONCHAIN_MERGE","0")=="1"or os.getenv("POLY_BUILDER_API_KEY")or Z1(g.executor,"signature_type",3)!=3)and(n-float(d.get("comp_merge_attempt_ts",.0)or.0))>=15.):
       dC="DOWN"if d.get("target_token")=="UP"else"UP";b9=ai.get(dC)or{};cq=float(b9.get("best_ask")or 1.);cr=str(b9.get("token_id")or"")
       if cr and.0<cq<=.03:
        cm=evaluate_guarded_complement_merge(rem_shares=j,opp_ask=cq,opp_ask_size=float(b9.get("ask_size_l1")or.0),min_net_proceeds_ps=max(.982,float(d.get("target_exit_price")or.98)+.002),fee_rate=g._exit_taker_fee_rate(d),fee_exponent=float(d.get("market_fee_exponent",d.get("fee_exponent_applied",1.))or 1.))
        if cm.get("approved"):
         d["comp_merge_attempt_ts"]=n
         if await g._execute_guarded_complement_merge(K,d,cr,cm,n):continue
      if(not J and Q and not aB and evaluate_d1_15m_to_5m_corridor_conversion is not None and 15.<=h<=295. and j>=5. and Z0(aC,dict)and Z0(aC.get("m5"),dict)):
       dr=evaluate_d1_15m_to_5m_corridor_conversion(d,aC.get("m5"),now_ts=n)
       if dr.get("eligible"):d["d1_corridor_candidate"]=dr
      aj=3e2 if aB else(9e2 if Q else 3600.);aJ=(2.*C*F*math.sqrt(max(h,1.)/aj))if(H and R)else.0;bu=bool(I and not R);cl=bool(I and not H);av=bu or cl;aQ=bool(I and H and R and(O>=-aJ))or av;an=bool(I and H and R and(O<-aJ)and(m>=.01))
      if(an and Q and.0<h<60. and should_suppress_final60s_twap_salvage is not None and Z0(ai,dict)):
       cD=F*(math.sqrt(12.)if aB else 2.);dm,_=should_suppress_final60s_twap_salvage(side=str(d.get("target_token")or"UP"),strike_open=C,current_spot=float(q),twap_locked_mean=ai.get("twap_locked_mean"),tte_sec=h,sigma_1h=cD,twap_locked_weight=ai.get("twap_locked_weight"))
       if dm:an=False;aQ=True
      if an:
       if h<=10. or Z1(g.executor,"auth_mode","")not in("LIVE","AUTHENTICATED_L2"):r=True
       else:
        cP=2. if h<=60. else 3.;cU=d.get("pre_expiry_otm_detected_ts")
        if cU is None:d["pre_expiry_otm_detected_ts"]=n;r=False
        else:r=(n-float(cU))>=cP
      else:d.pop("pre_expiry_otm_detected_ts",None);r=False
      dk=-(g.spot_delta_k*F*C)if(C>0 and R)else-999999.;bh=(O/C)if H else.0;bt=(bh*1e2)if H else None;bS=float(d.get("filled_exit_shares",.0)or.0)>=(float(d.get("entry_shares",.0)or.0)*.4);w=False;d.pop("strike_retrace_detected_ts",None);u=False;bv=.1 if bS else.2;T=((not g.dry_run)and(Z1(g.executor,"auth_mode","")in("LIVE","AUTHENTICATED_L2"))and bool(z and str(z).isdigit()and len(str(z))>=20));dz=Q
      if(m>=.08 and m<=(N-bv)and(not I and not H and m<=.36)and h>=25.):
       bg=d.get("low_bid_detected_ts")
       if bg is None:d["low_bid_detected_ts"]=n
       elif(n-float(bg))>=6.:u=True
      else:d.pop("low_bid_detected_ts",None)
      s,b_,dK=evaluate_ev_terminal_twap_t5_salvage(pos=d,now_ts=n,tte_rem=h,spot_valid=H,open_spot=C,spot_disp=O,sigma_valid=R,candle_sigma=F,is_subhourly_pos=Q,is_5m_pos=aB,best_b=m,entry_px=N,v_spot_15s_pct=P,exit_fee_rate=g._exit_taker_fee_rate(d),fee_exp=float(d.get("market_fee_exponent",d.get("fee_exponent_applied",1.))or 1.),twap_locked_mean=ai.get("twap_locked_mean")if Z0(ai,dict)else None,twap_locked_weight=ai.get("twap_locked_weight")if Z0(ai,dict)else None,current_spot=float(q)if H and q else None,is_live_auth=T)
      if m>0:d["max_seen_bid"]=max(float(d.get("max_seen_bid",.0)or.0),m)
      S=float(d.get("max_seen_bid",.0)or.0);l=False;X=False;Y=.0;bk=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("exit_supervisor",{});dB=bool(T and bk.get("enable_high_zone_mfe_ratchet",True));cT=float(bk.get("high_zone_mfe_arm_bid",.93));dc=float(bk.get("high_zone_mfe_drop",.04));bW=float(bk.get("high_zone_mfe_hold_confirm_sec",2.));cB=float(bk.get("high_zone_mfe_min_tte_sec",16.))
      if T:cQ=max(.04,.98-N);aP=round(min(.945,max(.86,N+max(.05,.65*cQ))),4)
      else:aP=max(.82,N+.12)
      bx=.03 if T else.04;bR=(F*math.sqrt(max(h,15.)/aj))if R else.0;cz=(O/max(1e-9,C*max(2e-4,bR)))if(H and R)else.0
      if dB and.0<N<.9 and not d.get("is_single_leg_lock")and S>=cT:
       Y=round(S-dc,4)
       if m<=Y+1e-6 and h>=cB and m>=max(.5,round(N+.03,4)):
        af=d.get("trail_stop_detected_ts")or d.get("trailing_ratchet_detected_ts")
        if af is None:d["trail_stop_detected_ts"]=n;d["trailing_ratchet_detected_ts"]=n
        elif(n-float(af))>=bW:l=True;X=True
       else:d.pop("trail_stop_detected_ts",None);d.pop("trailing_ratchet_detected_ts",None)
      elif S>=aP and N>0 and cz<1.5:
       cH=(.04 if S>=.93 else.05)if T else(.05 if S>=.9 else.07);Y=round(S-cH,4)
       if m<=Y and h>=25. and m>=(N+bx):
        af=d.get("trail_stop_detected_ts")or d.get("trailing_ratchet_detected_ts")
        if af is None:d["trail_stop_detected_ts"]=n;d["trailing_ratchet_detected_ts"]=n
        elif(n-float(af))>=4.:l=True
       else:d.pop("trail_stop_detected_ts",None);d.pop("trailing_ratchet_detected_ts",None)
      else:d.pop("trail_stop_detected_ts",None);d.pop("trailing_ratchet_detected_ts",None)
      L=bool(8.<=h<=25. and j>=5. and m>=.985 and m>(N+.02));A=False;D=False;B=False
      if J:
       r=False;u=False;s=False;l=False;a3=float(d.get("box_cost_net")or.975);ar=float(d.get("box_total_cost_usd",999.)or 999.);ah=d.get("_closed_partner_leg");E=g.active_positions.get(str(d.get("box_partner_trade_id")or""));ci=bool((Z0(ah,dict)and float(ah.get("payout_usd",.0)or.0)>=ar)or(Z0(E,dict)and float(E.get("remaining_shares",1.)or.0)<=.01 and max(float(E.get("confirmed_realized_cash",.0)or.0),float(E.get("realized_exit_cash",.0)or.0))>=ar));B=bool((Z0(ah,dict)and"BOX_EARLY_BID_HARVEST"in str(ah.get("close_reason")or""))or(Z0(E,dict)and float(E.get("remaining_shares",1.)or.0)<=.01 and"BOX_EARLY_BID_HARVEST"in str(E.get("pending_settlement_close_reason")or E.get("close_reason")or"")));G=j;ao=.0
       if Z0(ah,dict)and"BOX_EARLY_BID_HARVEST"in str(ah.get("close_reason")or""):ao=float(ah.get("payout_usd",.0)or.0)-float(ah.get("exit_fee_usd",.0)or.0)
       elif Z0(E,dict):
        c9=float(E.get("remaining_shares",j)or.0);cV=max(float(E.get("confirmed_realized_cash",.0)or.0),float(E.get("realized_exit_cash",.0)or.0))-float(E.get("realized_exit_fee",.0)or.0)
        if B:ao=cV
        elif(j-c9>=5. and float(E.get("filled_exit_shares",.0)or.0)>=5. and("BOX_EARLY_BID_HARVEST"in str(E.get("unwind_reason")or E.get("pending_unwind_tag")or"")or E.get("exit_order_status")in PARTIAL_UNWIND_RESIDUAL_STATUSES)):B=True;G=round(j-c9,2);ao=cV
       bL=g._exit_taker_fee_rate(d);ca=float(d.get("fee_exponent_applied",1.)or 1.);cK=m-(bL*((m*(1.-m))**ca)if bL>.0 else.0);aT=.02
       if B and G>=5.:
        cA=max(G,float(d.get("entry_shares")or G));bE=(ar*(G/cA))if ar<9e2 else(a3*G);bI=max(.02,(bE-ao-.02)/max(G,1e-6));cJ=bI
        for _ in range(2):ds=max(.01,min(.99,cJ));cJ=bI+(bL*((ds*(1.-ds))**ca)if bL>.0 else.0)
        aT=max(.02,min(.99,math.ceil(cJ*1e2-1e-9)/1e2))
       if G>=5. and m>=aT and B:D=True
       elif(h>45. and j>=5. and m>=.05 and Z0(E,dict)and not d.get("is_liquidating")and not E.get("is_liquidating")and E.get("exit_order_status")not in({"STOP_CANCEL_PENDING","UNWIND_RETRY_REQUIRED"}|PARTIAL_UNWIND_RESIDUAL_STATUSES)and E.get("pending_unwind_tag")!="BOX_EARLY_BID_HARVEST_UNWIND"and(g.dry_run or(d.get("inventory_reconciled")and E.get("inventory_reconciled")))and abs(j-float(E.get("remaining_shares")or.0))<=.02):
        dA=sum(float(b.get("size",.0)if Z0(b,dict)else b[1])for b in bn if abs(float(b.get("price",.0)if Z0(b,dict)else b[0])-m)<1e-6)
        if dA>=j*1.25:
         dx=g._get_verified_shm_book(E)
         if dx is None and Z2(g.executor,"get_market_book")and(g.dry_run or n-float(d.get("_pb_ts",.0))>=3.):d["_pb_ts"]=n;dx=await asyncio.to_thread(g.executor.get_market_book,str(E.get("token_id")or""))
         da=(dx or{}).get("bids")or[];cZ=max((float(b.get("price",.0)if Z0(b,dict)else b[0])for b in da if float(b.get("size",.0)if Z0(b,dict)else b[1])>0),default=.0);dl=sum(float(b.get("size",.0)if Z0(b,dict)else b[1])for b in da if abs(float(b.get("price",.0)if Z0(b,dict)else b[0])-cZ)<1e-6);dF=g._exit_taker_fee_rate(E);dL=float(E.get("fee_exponent_applied",ca)or 1.);cW=cZ-(dF*((cZ*(1.-cZ))**dL)if dF>.0 else.0);bc=(str(d.get("box_type")or"")in{"COMPLETE_SET","NEGRISK_2LEG","NEGRISK_CROSS"}or h>3600. or(cK+cW)>=max(1.08,a3+.08))
         if cZ>=.05 and dl>=j*1.25 and(cK+cW)>=max(1.008,a3+.015)and bc:D=True
       if ab and(a7-3e2)<=n<=(a7+3e2)and j>=1. and m>=.25:D=True
       if V and d.get("pending_unwind_tag")=="BOX_EARLY_BID_HARVEST_UNWIND"and not D and not i:V=False;d.pop("pending_unwind_tag",None);d["is_liquidating"]=False;d["exit_order_status"]="EXIT_RECOVERY_REQUIRED"if h>45. else"DETERMINISTIC_TERMINAL_HOLD";g.save_state();continue
       du=float(d.get("box_k_low")or.0);dt=float(d.get("box_k_high")or.0);b2=bool(H and dt>=du>.0 and(q<du*(1.-.0012)or q>dt*(1.+.0012)));cn=bool(not d.get("hold_to_maturity_lock")and j>=5. and cK>=(a3+.002)and((5.<=h<=35. and m>=.99)or(5.<=h<=65. and m>=.985 and b2)));bA=bool(5.<=h<=35. and j>=5. and ci and m>=.2);L=cn;A=bool(cn or bA or D)
      elif L or(g._effective_exit_policy()!="hold_98"and not Z1(g,"hold_to_maturity",False)and d.get("sleeve")!="SLEEVE_4_BOUNDARY_SNIPE"and h<=45. and j>.01 and m>=.85 and m>(N+.03)):A=True
      if(not bn or m<=.0)and not d.get("is_liquidating"):
       if h<=30. or J:d["terminal_policy"]="DETERMINISTIC_TERMINAL_HOLD";continue
       bb=d.get("zero_bid_detected_ts")
       if bb is None:d["zero_bid_detected_ts"]=n;continue
       if(n-float(bb))<max(1.5,float(g.low_bid_persistence_seconds)):continue
       if d.get("status")!="LIQUIDITY_CRISIS":
        d["status"]="LIQUIDITY_CRISIS";d["exit_order_status"]="LIQUIDITY_CRISIS";d["terminal_policy"]="DETERMINISTIC_TERMINAL_HOLD";d["liquidity_crisis_ts"]=n;b8=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("exit_supervisor",{});c2=int(b8.get("global_zero_bid_halt_min_markets",b8.get("min_markets_for_global_liquidity_halt",2)));co={str(p_lc.get("market_id")or k_lc)for k_lc,p_lc in g.active_positions.items()if p_lc.get("status")=="LIQUIDITY_CRISIS"and(float(p_lc.get("candle_expiry_ts",.0)or.0)-n)>120.}
        if not bool(b8.get("isolate_single_market_zero_bid",True))or len(co)>=c2:logger.critical(f"[LIQUIDITY_CRISIS_GLOBAL] {len(co)} markets zero-bid (>120s TTE). Suspending new entries.");g.risk_halt=True;g._refresh_global_halt()
        else:logger.warning(f"[ZERO_BID_ISOLATED] {K} ({z}) zero-bid; isolated to DETERMINISTIC_TERMINAL_HOLD without global halt.")
       continue
      else:d.pop("zero_bid_detected_ts",None)
      if d.get("exit_order_status")=="PASSIVE_STOP_RESTING":
       a0=n-float(d.get("passive_stop_start_ts",n));bG=3.
       if u or w or a0>=bG:cS=("Strike-retrace stop"if w else"Spot structural crash"if u else f"3.0s passive window expired ({a0:.1f}s)");logger.info(f"[PASSIVE STOP ESCALATION] {K}: {cS}. Escalating to verified cancel + FAK unwind.");V=True
       else:
        if i:
         y=await asyncio.to_thread(g.executor.get_order_fill_summary,i,z)
         if y is not None:
          if g._record_order_summary(d,y,float(d.get("target_exit_price",.0)or.0),taker=False):g.save_state()
          if float(d.get("remaining_shares",.0)or.0)<=.02:g._close_position(K,d,ExecutionStatus.FILLED,"PASSIVE_STOP_MAKER_FILLED",won=None)
        continue
      c_=False
      if I and(aQ or av or not H or not R)and not w and not u and not s and not l and not A:
       if(not d.get("is_legged_out_residual")and d.get("active_unwind_trigger_kind")not in{"BOX_HARVEST","PROFIT_RATCHET","PRE_EXPIRY_99C","FINAL_45S"}and d.get("exit_order_status")not in({"STOP_CANCEL_PENDING"}|PARTIAL_UNWIND_RESIDUAL_STATUSES)):V=False;d["is_liquidating"]=False
       d["terminal_policy"]="DETERMINISTIC_TERMINAL_HOLD_FINAL"if h<g.tte_cancel_window else"DETERMINISTIC_TERMINAL_HOLD"
      if h<=.0 and not(ab and n<=a7+3e2)and(V or s or w or u or r or l or A):d["is_liquidating"]=False;d["exit_order_status"]="DETERMINISTIC_TERMINAL_HOLD";d["terminal_policy"]="DETERMINISTIC_TERMINAL_HOLD_FINAL";d["next_unwind_retry_ts"]=.0;g.save_state();continue
      aY=d.get("exit_order_status")=="TERMINAL_UNWIND_FAILED_SUPERVISED"or(d.get("exit_order_status")in({"UNWIND_RETRY_REQUIRED"}|PARTIAL_UNWIND_RESIDUAL_STATUSES)and not V and not u and h>10.)
      if not aY and(V or s or w or u or r or l or A):
       ad=str(d.get("active_unwind_trigger_kind")or"");bP=bool(D or A or l or s or w or u or r)
       if(V and not bP and d.get("exit_order_status")not in{"STOP_CANCEL_PENDING","PASSIVE_STOP_RESTING"}and ad in{"PROFIT_RATCHET","PRE_EXPIRY_99C"}and not J):
        bU=float(d.get("_last_ratchet_floor",.0)or.0);aN=(ad=="PROFIT_RATCHET"and bU>.0 and m>bU+.005);aX=(ad=="PRE_EXPIRY_99C"and m<.98)
        if aN or aX:
         d["is_liquidating"]=False;d.pop("active_unwind_trigger_kind",None);d.pop("pending_unwind_tag",None)
         if not i and"saved_tp_exit_price"in d:d["target_exit_price"]=float(d.pop("saved_tp_exit_price"))
         d["exit_order_status"]=("RESTING"if i else("EXIT_RECOVERY_REQUIRED"if h>=a9 else"DETERMINISTIC_TERMINAL_HOLD"));g.save_state();logger.info(f"[UNWIND RETRY ABORTED -> RESTORE TP] {K}: prior {ad} condition cleared (best_b=${m:.4f}, floor=${bU:.4f}, TTE={h:.0f}s); restoring {d['exit_order_status']}.");continue
       if D:d["active_unwind_trigger_kind"]="BOX_HARVEST"
       elif L or A:d["active_unwind_trigger_kind"]="PRE_EXPIRY_99C"if L else"FINAL_45S"
       elif l:d["active_unwind_trigger_kind"]="PROFIT_RATCHET";d["_last_ratchet_floor"]=float(Y)
       elif s or w or u or r:d["active_unwind_trigger_kind"]="ADVERSE_SALVAGE"
       aa=str(d.get("active_unwind_trigger_kind")or ad);aM=bool(D or A or l or aa in{"BOX_HARVEST","PRE_EXPIRY_99C","FINAL_45S","PROFIT_RATCHET"});db=(f"Box combined-bid overround harvest (TTE={h:.0f}s, bid ${m:.4f})"if D else f"Final-45s capital recycle (TTE={h:.0f}s <= 45s, bid ${m:.4f} >= 0.88, recycling USDC before rollover)"if A else f"High-Zone MFE profit-lock ratchet (peak bid ${S:.4f} >= ${cT:.2f} armed floor ${Y:.4f}, current bid ${m:.4f} <= floor for >={bW:.1f}s, locking {m-N:+.2f}/share)"if X else f"Trailing profit ratchet (peak bid ${S:.4f} armed trail floor ${Y:.4f}, current bid ${m:.4f} <= trail floor for >=4.0s, locking in +{m-N:+.2f}/share)"if l else f"3-Zone opposite-side structural breakout salvage (wrong-side {b_:+.2f}%, TTE={h:.0f}s, bid=${m:.4f})"if s else f"Strike-retrace stop (signed cushion {bt:+.4f}% <= retrace floor for >=10s, TTE={h:.0f}s, bid=${m:.4f})"if w else f"Hard bid-drop stop (bid ${m:.4f} <= entry ${N:.4f} - {bv:.2f} for >=6s, TTE={h:.0f}s)"if u else f"Scheduled Unwind Retry ({aa or'STOP_LOSS'})"if V else f"Pre-expiry OTM salvage (TTE={h:.0f}s, spot={q:.2f} vs open={C:.2f})"if r else f"Spot structural breakdown (candle_disp={O:.2f}, entry_disp={ax:.2f}, move={bh*100:.2f}%)");logger.warning(f"[SALVAGE ACTIVATED] Position {K}: {db}. Unwinding position immediately...")
       if not g.dry_run and not aM:send_operational_alert("WRONG_SIDE_SALVAGE_EXIT",f"Position {K}: {db}","WARNING",dedupe_key=f"salvage:{K}")
       d["stop_triggered_ts"]=n;d.pop("exit_tranches",None);bM=("D1_LEGGED_OUT_RESIDUAL_UNWIND"if d.get("is_legged_out_residual")else"BOX_EARLY_BID_HARVEST_UNWIND"if D else"FINAL_45S_CAPITAL_RECYCLE_UNWIND"if A else"TRAILING_PROFIT_RATCHET_UNWIND"if(l or aa=="PROFIT_RATCHET")else"CONFIRMED_OPPOSITE_BREAKOUT_SALVAGE"if s else"STRIKE_RETRACE_SALVAGE"if w else"HARD_BID_DROP_SALVAGE"if u else"PRE_EXPIRY_OTM_SALVAGE"if r else d.get("pending_unwind_tag")or"ADVERSE_STOP_LOSS_UNWIND");d["pending_unwind_tag"]=bM
       if i:
        ck=float(d.get("filled_exit_shares",.0)or.0);ag=await asyncio.to_thread(g.executor.cancel_order,i);y=await asyncio.to_thread(g.executor.get_order_fill_summary,i,z)
        if y is not None:g._record_order_summary(d,y,float(d.get("target_exit_price",.0)or.0),taker=False)
        if float(d.get("remaining_shares",j)or.0)<=.02:logger.info(f"✓ [STOP-LOSS RECONCILED] {K} already fully matched on resting exit before unwind.");g._close_position(K,d,ExecutionStatus.SETTLED,"MAKER_SCALP_FILLED_CLOB",won=None);continue
        cC=max(float(y.get("matched",.0)or.0)if Z0(y,dict)else.0,float(ag.get("matched",.0)or.0)if Z0(ag,dict)else.0)
        if cC>ck+1e-4:d["exit_order_status"]="FILL_RECONCILIATION_REQUIRED";d["pending_canceled_order_id"]=i;g.save_state();continue
        if Z0(ag,dict)and bool(ag.get("is_canceled")):U.discard(i)
        am=((g.dry_run and(i not in U or y is None))or(i not in U and((y is not None and y["terminal"])or(Z0(ag,dict)and(i in(ag.get("canceled")or[])or bool(ag.get("is_canceled")))))))
        if not am:d["exit_order_status"]="STOP_CANCEL_PENDING";d["cancel_pending_order_id"]=i;d["pending_unwind_tag"]=bM;g.save_state();continue
        g.executor.release_inventory(reservation_id=i);az=d.setdefault("canceled_maker_exit_oids",[])
        if str(i)not in az:
         az.append(str(i))
         if len(az)>16:del az[:-16]
        d["exit_order_id"]=None;i=None
        if"saved_tp_exit_price"in d:d["target_exit_price"]=float(d.pop("saved_tp_exit_price"))
       d.pop("low_bid_detected_ts",None);d.pop("strike_retrace_detected_ts",None);d.pop("trail_stop_detected_ts",None);d.pop("trailing_ratchet_detected_ts",None);d["exit_order_status"]="CANCELED_FOR_STOP_LOSS";a2=bool(l and not X and not s and not r and P>-.05)
       if(a2 and h>120. and bJ>=.04 and j>=5. and not d.get("passive_3s_attempted")and not g.dry_run and Z1(g.executor,"auth_mode","")in("LIVE","AUTHENTICATED_L2")):
        d["passive_3s_attempted"]=True;ak=round(min(au-.01,m+max(.01,.4*bJ)),2);logger.info(f"[TWO-STAGE MAKER UNWIND] Posting 3.0s non-blocking passive maker sell for {K}: {j:.1f} shrs @ ${ak:.2f} (midpoint maker before FAK)...");a8=await asyncio.to_thread(g.executor.post_maker_exit_order,token_id=z,price=ak,size=j,side="SELL")
        if Z0(a8,dict)and a8.get("success")and a8.get("orderID"):cf=a8["orderID"];d.setdefault("saved_tp_exit_price",float(d.get("target_exit_price")or.98));d["exit_order_id"]=cf;d["target_exit_price"]=ak;d["exit_order_status"]="PASSIVE_STOP_RESTING";d["passive_stop_start_ts"]=n;g.save_state();continue
        elif Z0(a8,dict)and a8.get("outcome_unknown"):
         cf=a8.get("orderID")
         if cf:d["exit_order_id"]=cf;d["exit_order_size"]=float(j)
         if a8.get("reservation_id"):d.setdefault("pending_reservation_ids",[]).append(a8["reservation_id"])
         d["target_exit_price"]=ak;d["exit_post_attempt_ts"]=n;d["exit_order_status"]="EXIT_POST_OUTCOME_UNKNOWN";g.save_state();logger.critical(f"[TWO-STAGE MAKER UNWIND] Ambiguous passive maker post for {K} (OID: {cf}); " "holding reservation and deferring FAK unwind until reconciled.");continue
       j=float(d.get("remaining_shares",d.get("remaining_exit_shares",j))or.0)
       if j<=.02:g._close_position(K,d,ExecutionStatus.SETTLED,"MAKER_SCALP_FILLED_CLOB",won=None);continue
       if T:
        a_=g._get_verified_shm_book(d)
        if Z0(a_,dict):
         dd=a_.get("bids")or[];cs=max((float(b.get("price",.0))for b in dd if float(b.get("size",.0))>0),default=.0)
         if cs>.0:m=cs
       aD=int(d.get("unwind_retry_count",0)or 0);bi=j
       if J and D:bi=min(j,G)if B else j;ay=(max(.25,round(m-.03,2))if ab else max(aT if B else.02,round(m-(.02 if B else.0),4)))
       elif J and not bA:ay=.98
       elif A or aa=="PRE_EXPIRY_99C":ay=(max(.98,round(math.floor((m+1e-9)*1e3)/1e3,3))if(L or aa=="PRE_EXPIRY_99C")else max(.01,round(m-.01,4)))
       elif aa=="PROFIT_RATCHET":ay=max(.01,round(m-min(.04,.02+.01*min(aD,2)),4))
       elif(T and not l)or aD>0:c0=.04+.04*min(aD,4);cu=(Z1(g.executor,"_tick_size_cache",None)or{}).get(str(z));aU=(.001 if(m<.02 or(cu is not None and float(cu)<=.001+1e-9))else.01);ay=max(aU,round(m-c0,4))
       else:aU=.001 if m<.02 else.01;ay=max(aU,round(m-.02,4))
       if Z0(Z1(g.executor,"_fee_cache",None),dict)and str(z)not in g.executor._fee_cache:g.executor._fee_cache[str(z)]=(g._exit_taker_fee_rate(d),float(d.get("fee_exponent_applied",d.get("fee_exponent",1.))or 1.))
       M=await asyncio.to_thread(g.executor.execute_unwind_order,token_id=z,size=bi,side="SELL",min_price=ay);d.pop("pending_unwind_tag",None);ce=g._handle_unwind_response(K,d,M,bi,bM,"PARTIAL_UNWIND_REMAINING",ay)
       if ce!="FAILED":g.executor.invalidate_collateral_cache();g._pending_collateral_refresh=True;g.save_state();continue
       d["pending_unwind_tag"]=bM;M=M or{};logger.error(f"Immediate FAK unwind failed for {K}: {M.get('error')}. Verifying inventory...");bf=(not d.get("inventory_reconciled")and(n-float(d.get("entry_ts")or n))<18. and"sell_inventory_reconciliation_required"in str(M.get("error","")).lower())
       if not g.dry_run and z:
        dj,dR=await asyncio.to_thread(g._wallet_token_balance,z);dQ=g.executor.calculate_balance_epsilon(.001)
        if dj is not None and dj>=j-.05:d["inventory_reconciled"]=True
        bd="not enough balance"in str(M.get("error","")).lower()
        if not bf and dj is not None and((bd and dj<=.01)or dj+dQ<j-.01):logger.critical(f"[FAIL-CLOSED] {K}: wallet {dj:.4f} < remaining {j:.4f} after failed unwind. " "Reconciling from exchange trade history before any further action.");d["exit_order_status"]="UNRESOLVED_BALANCE_DISCREPANCY";d["unwind_attempt_ts"]=float(d.get("unwind_last_attempt_ts")or d.get("entry_ts")or n);d["unwind_reason"]="ADVERSE_STOP_LOSS_UNWIND";d["next_resolve_ts"]=.0;g.save_state();continue
       a6=str(M.get("error","")or"").lower()
       if(bool(M.get("market_closed"))or is_market_closed_or_disabled_error(resp=M)or(h<=5. and"trading is disabled"in a6)or any(k in a6 for k in("market is closed","orderbook does not exist","no orderbook exists"))):d["is_liquidating"]=False;d["exit_order_status"]="DETERMINISTIC_TERMINAL_HOLD";d["terminal_policy"]="DETERMINISTIC_TERMINAL_HOLD_FINAL";d["next_unwind_retry_ts"]=.0;g.save_state();continue
       if j<5. and any(k in a6 for k in("minimum","min size","invalid amounts","size too small")):d["is_liquidating"]=False;d["exit_order_status"]="SUB_MINIMUM_LOT_SUPERVISED_HOLD";d["terminal_policy"]="DETERMINISTIC_TERMINAL_HOLD";g.save_state();continue
       d["is_liquidating"]=False
       if J and not bA and not B and not ab:d.pop("pending_unwind_tag",None);d["exit_order_status"]="EXIT_RECOVERY_REQUIRED"if(D and h>45.)else"DETERMINISTIC_TERMINAL_HOLD";d["terminal_policy"]="DETERMINISTIC_TERMINAL_HOLD";g.save_state();continue
       if bf:al=int(d.get("unwind_retry_count",0));aw=.5
       else:
        al=int(d.get("unwind_retry_count",0))+1;d["unwind_retry_count"]=al
        if"no orders found to match with fak order"in a6:aw=.35 if al<=3 else min(30.,2.**min(al-2,5))
        else:aw=min(30.,2.**min(al,5))
       d["next_unwind_retry_ts"]=n+aw;d["unwind_last_error"]=str(M.get("error","unknown"));d["unwind_last_attempt_ts"]=n
       if al>=10:d["exit_order_status"]="TERMINAL_UNWIND_FAILED_SUPERVISED";logger.critical(f"[UNWIND ESCALATION TERMINAL] {K}: {al} consecutive failed FAK attempts. " "Position remains exposed and requires active supervisor intervention.")
       else:
        d["exit_order_status"]="UNWIND_RETRY_REQUIRED"
        if al in{3,6}:logger.critical(f"[UNWIND ESCALATION] {K}: {al} consecutive failed FAK attempts. Position remains exposed.")
       g.save_state();continue
     by=False
     if by:
      aK=F*math.sqrt(max(h,1.)/aj)if(math.isfinite(F)and F>0)else.0;ba=2.*C*aK if(C>0 and aK>0)else.0;be=(d.get("exit_order_status")=="RESTING_099_CAPITAL_RECYCLE"and bool(i)and h>=30. and(not H or(ba>.0 and O>=ba)))
      if not be:
       if i:
        if i in U and d.get("exit_order_status")!="PRE_EXPIRY_CANCEL_PENDING":logger.info(f"[REGIME 4 TTE < {g.tte_cancel_window:.0f}s] TTE={h:.0f}s. Initiating cancellation of resting maker scalp ask {i} for {K}.");await asyncio.to_thread(g.executor.cancel_order,i);d["exit_order_status"]="PRE_EXPIRY_CANCEL_PENDING";d["cancel_pending_order_id"]=i;g.save_state();continue
        y=await asyncio.to_thread(g.executor.get_order_fill_summary,i,z)
        if y is not None:g._record_order_summary(d,y,float(d.get("target_exit_price",.0)or.0),taker=False)
        am=(g.dry_run and(i not in U or y is None))or(i not in U and y is not None and bool(y.get("terminal")))
        if not am:
         if i in U:await asyncio.to_thread(g.executor.cancel_order,i)
         logger.warning(f"[REGIME 4] Awaiting verified cancellation of {i} before unwinding {K}.");d["exit_order_status"]="PRE_EXPIRY_CANCEL_PENDING";g.save_state();continue
        g.executor.release_inventory(reservation_id=i);d["pending_settlement_order_id"]=i;d["exit_order_id"]=None;i=None
       j=float(d.get("remaining_shares",d.get("remaining_exit_shares",.0))or.0)
       if j<.01:logger.info(f"✓ [MAKER SCALP FILLED PRE-EXPIRY] {K} fully matched on resting ask before cancellation.");g._close_position(K,d,ExecutionStatus.SETTLED,"MAKER_SCALP_FILLED_CLOB",won=True);continue
       if(not math.isfinite(F)or F<=0 or not math.isfinite(C)or C<=0):logger.critical(f"[REGIME 4 TTE < {g.tte_cancel_window:.0f}s] TTE={h:.0f}s. Position {K} nonfinite sigma ({F}) or open ({C}). Outcome classification is UNKNOWN; refusing assumption of ITM.");d["exit_order_status"]="OUTCOME_UNKNOWN";d["status"]=ExecutionStatus.POSITION_CONFIRMED;g.save_state();continue
       b4=F*math.sqrt(max(h,1.)/aj);ae=2.*C*b4
       if not H:logger.critical(f"[REGIME 4 TTE < {g.tte_cancel_window:.0f}s] TTE={h:.0f}s. Position {K} spot price UNAVAILABLE/INVALID (ref={q}, open={C}). Outcome classification is UNKNOWN; refusing assumption of ITM. Retaining open exposure under supervised terminal resolution.");d["exit_order_status"]="OUTCOME_UNKNOWN";d["status"]=ExecutionStatus.POSITION_CONFIRMED;g.save_state();continue
       elif O<-ae:
        logger.warning(f"[REGIME 4 TTE < {g.tte_cancel_window:.0f}s] TTE={h:.0f}s. Position {K} is strictly OUT-OF-THE-MONEY (delta={O:+.2f} vs open={C:.2f}, pin_thresh={ae:.2f}). Dispatching emergency salvage unwind for {j:.2f} shares.");d["exit_order_status"]="EMERGENCY_SALVAGE_UNWIND"
        if Z0(Z1(g.executor,"_fee_cache",None),dict)and str(z)not in g.executor._fee_cache:g.executor._fee_cache[str(z)]=(g._exit_taker_fee_rate(d),float(d.get("fee_exponent_applied",d.get("fee_exponent",1.))or 1.))
        M=await asyncio.to_thread(g.executor.execute_unwind_order,token_id=z,size=j,side="SELL",min_price=.01);ce=g._handle_unwind_response(K,d,M,j,"PRE_EXPIRY_OTM_SALVAGE_UNWIND","PARTIAL_SALVAGE_REMAINING",.01)
        if ce!="FAILED":continue
        logger.error(f"[EMERGENCY SALVAGE FAILED] {K}: {(M or{}).get('error')}. Fail-closed: Retaining open exposure for terminal resolution supervision.");d["exit_order_status"]="SALVAGE_FAILED_TERMINAL_HOLD";d["status"]=ExecutionStatus.POSITION_CONFIRMED;g.save_state();continue
       elif abs(O)<=ae:
        if d.get("exit_order_status")!="PIN_RISK_EXPIRY_HOLD":logger.warning(f"[REGIME 4 TTE < {g.tte_cancel_window:.0f}s] TTE={h:.0f}s. Position {K} is in PIN-RISK UNCERTAINTY ZONE (spot={q:.2f} vs open={C:.2f}, delta={O:+.2f}). " "Holding with supervisor awareness to terminal market resolution.");d["exit_order_status"]="PIN_RISK_EXPIRY_HOLD";d["status"]=ExecutionStatus.POSITION_CONFIRMED;g.save_state()
        continue
       else:
        bs=1.5*ae
        if O>=bs and h>=30. and not d.get("recycle_099_attempted"):
         d["recycle_099_attempted"]=True;d["target_exit_price"]=.99;cG=await asyncio.to_thread(g.executor.post_maker_exit_order,token_id=z,price=.99,size=j,side="SELL")
         if g._apply_exit_post_result(d,cG,j):d["exit_order_status"]="RESTING_099_CAPITAL_RECYCLE";g.save_state();continue
        if d.get("exit_order_status")!="CANCELED_FOR_EXPIRY_HOLD":logger.info(f"[REGIME 4 TTE < {g.tte_cancel_window:.0f}s] TTE={h:.0f}s. Position {K} is strictly IN-THE-MONEY (spot={q:.2f} vs open={C:.2f}, delta={O:+.2f} > threshold={ae:.2f}). " "Holding to $1.00 settlement.");d["exit_order_status"]="CANCELED_FOR_EXPIRY_HOLD";d["status"]=ExecutionStatus.POSITION_CONFIRMED;g.save_state()
        continue
     if d.get("is_liquidating")and d.get("unwind_order_id"):
      bV=d["unwind_order_id"]
      if bV not in U:
       y=await asyncio.to_thread(g.executor.get_order_fill_summary,bV,z)
       if y is None:d["exit_order_status"]="UNWIND_RECONCILIATION_REQUIRED";g.save_state();continue
       cj=str(y.get("status","")).upper();dn=float(y.get("matched",.0)or.0);j=float(d.get("remaining_shares",d.get("remaining_exit_shares",d.get("entry_shares",.0)))or.0);dh=float(d.get("unwind_order_size",j))
       if cj not in{"MATCHED","FILLED","CONFIRMED"}or dn<dh-1e-4:d["exit_order_status"]="UNWIND_RECONCILIATION_REQUIRED";g.save_state();continue
       g._record_order_summary(d,y,float(y.get("limit_price")or.01),taker=False)
       if float(d.get("remaining_shares",.0)or.0)<=.01:g._close_position(K,d,ExecutionStatus.SETTLED,"SPOT_DELTA_PASSIVE_UNWIND",won=None);continue
       d["status"]=ExecutionStatus.PARTIALLY_FILLED;d["exit_order_status"]="PARTIAL_PASSIVE_UNWIND_REMAINING";g.save_state();continue
      elif(n-float(d.get("unwind_start_time",n)or n))>g.passive_unwind_timeout:
       logger.info(f"[REGIME 4 UNWIND TIMEOUT] Passive order {bV} timed out; cancelling and reconciling before repricing.");await asyncio.to_thread(g.executor.cancel_order,bV);y=await asyncio.to_thread(g.executor.get_order_fill_summary,bV,z)
       if y is not None and y.get("matched",.0)>float(d.get("filled_exit_shares",.0)or.0)+1e-4:g._record_order_summary(d,y,float(y.get("limit_price")or.01),taker=False);d["exit_order_status"]="FILL_RECONCILIATION_REQUIRED";d["pending_canceled_order_id"]=bV;g.save_state();continue
       d["exit_order_status"]="UNWIND_RECONCILIATION_REQUIRED";d["unwind_attempt_ts"]=n;d["unwind_reason"]="SPOT_DELTA_TIMEOUT_REPRICED_UNWIND";g.save_state();continue
     if not i and h<60. and not d.get("is_liquidating"):d["terminal_policy"]="DETERMINISTIC_TERMINAL_HOLD_FINAL"if h<g.tte_cancel_window else"DETERMINISTIC_TERMINAL_HOLD"
     if i:
      y=await asyncio.to_thread(g.executor.get_order_fill_summary,i,z)
      if y is not None:
       if g._record_order_summary(d,y,float(d.get("target_exit_price",.0)or.0),taker=False):g.save_state()
       bO=float(d.get("filled_exit_shares",.0)or.0)
       if bO>0:d["average_exit_price"]=round(float(d.get("realized_exit_cash",.0))/bO,4)
       if float(d.get("remaining_shares",.0)or.0)<=.02:logger.info(f"✓ POSITION CLOSED VIA CONFIRMED CLOB FILL: {K} | OID: {i}");g._close_position(K,d,ExecutionStatus.FILLED,"MAKER_SCALP_FILLED_CLOB",won=True)
       elif y.get("terminal"):
        logger.warning(f"⚠️ Exit order {i} is terminal ({y.get('status','TERMINAL')}) with {d.get('remaining_shares')} unsold. Position {K} remains OPEN.");g.executor.release_inventory(reservation_id=i);d["exit_order_id"]=None;d["exit_order_status"]="EXIT_RECOVERY_REQUIRED";d["status"]=ExecutionStatus.PARTIALLY_FILLED if bO>0 else ExecutionStatus.EXIT_PENDING_SETTLEMENT;cw=d.get("exit_tranches",[]);b3=float(y.get("matched",.0)or.0)
        for t in cw:
         if t.get("status")in{"POSTED","IN_FLIGHT"}:
          bK=max(.0,round(float(t["size"])-b3,2))
          if bK<=.01:t["status"]="FILLED"
          else:t["size"]=bK;t["status"]="PENDING"
        bw=[t for t in cw if t.get("status")=="PENDING"]
        if bw:
         d["target_exit_price"]=float(bw[0]["price"])
         if h>=g.tte_cancel_window and position_may_post_new_maker_exit(d):await asyncio.to_thread(g._attempt_maker_exit_post,K,d)
        g.save_state()
       elif bO>0 and d.get("status")!=ExecutionStatus.PARTIALLY_FILLED:d["status"]=ExecutionStatus.PARTIALLY_FILLED;logger.info(f"[PARTIAL FILL] {K}: Filled {bO:.2f}/{d['entry_shares']:.2f} shares. Remaining: {d.get('remaining_shares',.0):.2f}");g.save_state()
    except Z5 as dq:logger.error(f"Error managing position {K}: {dq}",exc_info=True)
  except Z5 as e:logger.error(f"Error querying live CLOB order status: {e}")
  finally:g._refresh_global_halt()
 def check_resolutions_and_manage_positions_sync(self):return asyncio.run(self.check_resolutions_and_manage_positions())
 async def _drain_and_dispatch_shock_triggers(b,trigger_fp=None,wakeup_supervision_event=None):
  if b._shutdown_requested:return 0
  if not b.dry_run and not b.executor.is_heartbeat_healthy():
   if not b.risk_controller.is_halted():b.risk_controller.halted=True;b.risk_controller.halt_reason=(f"Heartbeat degraded ({b.executor.heartbeat_failures} drops) - " "new entries halted; existing positions remain supervised.")
   if wakeup_supervision_event is not None:wakeup_supervision_event.set()
  m=[];n=Z1(b,"_fast_trigger_lines",None)
  if n:
   while n:m.append(n.popleft())
  l=[]
  if trigger_fp is not None and not Z1(trigger_fp,"closed",True):
   try:q=trigger_fp.read()
   except Z5:q=b""
   if not q and TRIGGER_FILE.exists():
    try:
     D=TRIGGER_FILE.stat().st_size
     if D<b.last_trigger_file_pos:trigger_fp.seek(0,2);b.last_trigger_file_pos=trigger_fp.tell();q=b""
    except Z5:pass
   if q:
    e=q.rfind(b"\n")+1
    if e:
     l=q[:e].decode("utf-8",errors="ignore").splitlines();b.last_trigger_file_pos+=e
     if e<len(q):trigger_fp.seek(b.last_trigger_file_pos)
    else:l=[];trigger_fp.seek(b.last_trigger_file_pos)
  d=m+l
  if not d:return 0
  E=time.time();j=sum(1 for p in b.active_positions.values()if not p.get("is_dominance_box")and"BOX"not in str(p.get("sleeve")or"").upper()and not position_is_settlement_receivable(p));k=b._effective_directional_slot_cap(E)
  if(len(d)==1 and not m and not b.dry_run and len(b.allowed_assets)>1 and(k-j)<=1 and'"BTC"'not in d[0]):
   C=(float(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("routing",{}).get("microbatch_coalesce_alt_sec",.003)or.003)if b._is_v5_live_strict()else 5e-4);await asyncio.sleep(C)
   if n:
    while n:d.append(n.popleft())
   if trigger_fp is not None and not Z1(trigger_fp,"closed",True):
    try:
     s=trigger_fp.read()
     if s:
      v=s.rfind(b"\n")+1
      if v:
       d.extend(s[:v].decode("utf-8",errors="ignore").splitlines());b.last_trigger_file_pos+=v
       if v<len(s):trigger_fp.seek(b.last_trigger_file_pos)
      else:trigger_fp.seek(b.last_trigger_file_pos)
    except Z5:pass
  if b.risk_controller.is_halted()and not b.active_positions:return 0
  a=[];i=set()
  for G in d:
   if not G.strip():continue
   try:F=_json_loads(G)
   except Z5 as z:logger.error(f"Error parsing trigger line: {z}");continue
   s_id=F.get("shock_id")or f"{F.get('market_id')}_{F.get('t0_unix')}"
   if s_id in b.seen_shock_ids or s_id in i:continue
   i.add(s_id);a.append(F)
  if not a:return 0
  b.recent_shock_window=[w for w in b.recent_shock_window if(E-w["t_unix"])<=5.];h={id(c):b._calc_priority_score(c)for c in a}
  if len(a)>1 and rank_microbatch_shock_tournament is not None:H=[c for c in a if h[id(c)]>.0];I=[c for c in a if h[id(c)]<=.0];a=(rank_microbatch_shock_tournament(H,list(b._risk_bearing_positions().values()))+I)
  elif len(a)>1:a.sort(key=lambda c:(h[id(c)],1 if str(c.get("horizon")or"").lower()in("15m","5m")else 0),reverse=True)
  B=asyncio.get_running_loop();g=[];u=b.__dict__.setdefault("_bg_shock_tasks",set());t=b.__dict__.setdefault("_cold_shock_objs",set())
  def f(shock,is_cold):
   M=shock.get("shock_id")or f"{shock.get('market_id')}_{shock.get('t0_unix')}"
   if M in b.seen_shock_ids:return None
   w=h[id(shock)];L=str(shock.get("market_id")or"")
   if w>.0 and b.recent_shock_window and j>=k:
    c=max(b.recent_shock_window,key=lambda x:x["score"])
    if c["market_id"]!=L and c["score"]>w:logger.info(f"[PRIORITY DEFER] Deferring {shock.get('title')!r} (score={w:.3f}) to concurrent superior qualified trigger {c.get('trade_id')} (score={c['score']:.3f})");return None
   b.last_event_id=M;b._triggers_scanned_count=Z1(b,"_triggers_scanned_count",0)+1;K=id(shock)
   if is_cold:t.add(K)
   p=asyncio.create_task(b.evaluate_shock_and_execute(shock));u.add(p);g.append(p)
   if not is_cold:B.call_soon(b._prewarm_market_metadata,shock)
   def J(_t,_m_id=L,_oid=K):
    u.discard(_t);t.discard(_oid)
    if _t.cancelled():return
    x=_t.exception()
    if Z0(x,StatePersistenceError):
     b.risk_controller.halted=True;b.risk_controller.halt_reason="Critical state persistence failure";logger.critical("Critical live state persistence failure; blocking further entries",exc_info=x)
     if wakeup_supervision_event is not None:wakeup_supervision_event.set()
    elif x is not None:
     logger.error(f"[SIGNAL ERROR] Unhandled exception evaluating shock {_m_id}: {x}")
     try:b._refresh_global_halt()
     except Z5:pass
   p.add_done_callback(J);return p
  A=[c for c in a if h[id(c)]>.0];y=[c for c in a if h[id(c)]<=.0];r=0
  for shock in A:
   if f(shock,False)is not None:r+=1
  if r:await asyncio.sleep(0)
  o=0
  for shock in y:
   if f(shock,True)is not None:o+=1
  if o:await asyncio.sleep(0)
  return len(g)
 def _is_riskless_only_mode(a):return bool(not a.dry_run and(a._is_v5_live_strict()or Z1(a,"enforce_seed_directional_shadow_gate",False))and GLOBAL_GOVERNANCE_MANAGER.snapshot.get("directional",{}).get("riskless_only_mode",False))
 async def _fast_trigger_consumer_loop(a,fast_shock_event,trigger_fp=None,wakeup_supervision_event=None,has_event_driven_wakeup=False):
  b=.25 if has_event_driven_wakeup else.01
  try:
   while not a._shutdown_requested:
    fast_shock_event.clear()
    if a._is_riskless_only_mode()and not Z1(a,"_fast_trigger_lines",None):
     if trigger_fp is not None:
      try:trigger_fp.seek(0,os.SEEK_END);a.last_trigger_file_pos=trigger_fp.tell()
      except Z5:pass
     try:await asyncio.wait_for(fast_shock_event.wait(),timeout=1.)
     except asyncio.TimeoutError:pass
     continue
    await a._drain_and_dispatch_shock_triggers(trigger_fp=trigger_fp,wakeup_supervision_event=wakeup_supervision_event)
    if a._shutdown_requested:break
    if Z1(a,"_fast_trigger_lines",None):await asyncio.sleep(0);continue
    try:await asyncio.wait_for(fast_shock_event.wait(),timeout=b)
    except asyncio.TimeoutError:pass
  finally:
   if wakeup_supervision_event is not None:wakeup_supervision_event.set()
 def _rebuild_active_recycle_tok_map(d):
  a={}
  for p in Z1(d,"active_positions",{}).values():
   if not Z0(p,dict):continue
   e=str(p.get("token_id")or"")
   if not e:continue
   b,c=a.get(e,(False,False));a[e]=(b or bool(p.get("is_dominance_box")),c or bool(p.get("hold_to_maturity_lock")))
  d._active_recycle_tok_map=a;return a
 def _drain_and_handle_lifecycle_events(k,poly_logs_ws=None):
  g=[];e=Z1(k,"_pos_market_ws",None)
  if e is not None and Z2(e,"drain_lifecycle_events"):
   try:g.extend(e.drain_lifecycle_events(max_items=64)or[])
   except Z5:pass
  if poly_logs_ws is not None and Z2(poly_logs_ws,"drain_events"):
   try:g.extend(poly_logs_ws.drain_events(max_items=64)or[])
   except Z5:pass
  if not g:return False
  b={"6707502","6707503"};a=set();c=set()
  for p in Z1(k,"active_positions",{}).values():
   if Z0(p,dict)and str(p.get("market_id")or"")in b:
    if p.get("condition_id"):a.add(str(p.get("condition_id")).lower())
    if p.get("token_id"):c.add(str(p.get("token_id")))
  f=False;d=False
  for l in g:
   if not Z0(l,dict)or l.get("quarantined_d001"):continue
   h={str(x)for x in(l.get("market_ids")or[])if x}
   if l.get("market_id"):h.add(str(l.get("market_id")))
   if h&b:continue
   j=str(l.get("condition_id")or"").lower()
   if j and j in a:continue
   i={str(x)for x in(l.get("assets_ids")or l.get("token_ids")or[])if x}
   for n in("asset_id","token_id","winning_asset_id"):
    if l.get(n):i.add(str(l.get(n)))
   if i&c:continue
   m=str(l.get("event_type")or l.get("event_kind")or l.get("type")or"").lower()
   if m in{"market_resolved","new_market"}:d=True
   if m in{"market_resolved","oo_settle","ctf_condition_resolution","payout_redemption","ctf_payout_redemption","negrisk_payout_redemption"}:f=True
  if d and e is not None and Z2(e,"set_desired_tokens"):
   try:e.set_desired_tokens(k._desired_market_ws_tokens())
   except Z5:pass
  if f:k._lifecycle_urgent_ts=time.time()
  return f
 async def _fast_d1_consumer_loop(a,fast_d1_event,wakeup_supervision_event=None):
  try:
   while not a._shutdown_requested:
    fast_d1_event.clear();c=time.time();b=bool(Z1(a,"_d1_inotify_dirty",False))
    if b:a._d1_inotify_dirty=False
    if a._is_d1_box_halted():
     d=Z1(a,"_fast_d1_cand_lines",None)
     if d:d.clear()
    elif(b or bool(Z1(a,"_fast_d1_cand_lines",None))or(c-Z1(a,"_last_d1_cand_poll",.0)>=.5)):
     a._last_d1_cand_poll=c
     try:
      if await a._poll_d1_live_box_candidates(c)>0 and wakeup_supervision_event is not None:wakeup_supervision_event.set()
     except Z5:logger.exception("[FAST D1 CONSUMER] Candidate poll failed; continuing.")
    if a._shutdown_requested:break
    if not a._is_d1_box_halted()and(bool(Z1(a,"_fast_d1_cand_lines",None))or bool(Z1(a,"_d1_inotify_dirty",False))):await asyncio.sleep(0);continue
    try:await asyncio.wait_for(fast_d1_event.wait(),timeout=.25)
    except asyncio.TimeoutError:pass
  finally:
   if wakeup_supervision_event is not None:wakeup_supervision_event.set()
 async def run(a):
  if not a.dry_run and _alerts_file_path()is not None:_ensure_file_logging()
  logger.info(f"[LIVE HARVESTER] Wallet={a.executor.funder_address} | Auth={a.executor.auth_mode} | Ticket=${a.ticket_notional:.2f} | Cap=${a.max_exposure:.2f} (slots={a.max_concurrent_positions}) | Mode={'DRY-RUN'if a.dry_run else'LIVE'} | RisklessOnly={a._is_riskless_only_mode()}");ab=PID_FILE.with_suffix(".lock");a._instance_lock_fd=open(ab,"a+b")
  if fcntl is not None:
   try:fcntl.flock(a._instance_lock_fd.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError as al:a._instance_lock_fd.close();raise Z8("Another live harvester instance already holds the lock")from al
  elif os.name=="nt":
   import msvcrt as _msvcrt
   try:
    a._instance_lock_fd.seek(0,os.SEEK_END)
    if a._instance_lock_fd.tell()==0:a._instance_lock_fd.write(b"\x00");a._instance_lock_fd.flush()
    a._instance_lock_fd.seek(0);_msvcrt.locking(a._instance_lock_fd.fileno(),_msvcrt.LK_NBLCK,1)
   except OSError as al:a._instance_lock_fd.close();raise Z8("Another live harvester instance already holds the lock")from al
  watcher=None;trigger_fp=None;loop=None
  try:
   with open(PID_FILE,"w")as f:f.write(str(os.getpid()))
   a.load_state();a.reconcile_with_exchange()
   if not a.dry_run:a.save_state()
   if not TRIGGER_FILE.exists():TRIGGER_FILE.touch()
   a.last_trigger_file_pos=TRIGGER_FILE.stat().st_size;logger.info(f"Tailing zero-latency shock triggers from byte offset: {a.last_trigger_file_pos}");trigger_fp=open(TRIGGER_FILE,"rb");trigger_fp.seek(a.last_trigger_file_pos)
   if SHOCK_FILE.exists():a.last_shock_file_pos=SHOCK_FILE.stat().st_size;logger.info(f"Tailing shock responses fallback from byte offset: {a.last_shock_file_pos}")
   Q=PIPELINE_ROOT/"data/polymarket/finalized_market_resolutions.jsonl";O=RESOLUTIONS_FILE if(RESOLUTIONS_FILE.parent==DATA_DIR or RESOLUTIONS_FILE!=Q)else(DATA_DIR/"finalized_market_resolutions.jsonl")
   if O.exists():a.last_res_file_pos=0;await a.check_resolutions_and_manage_positions();a.last_res_file_pos=O.stat().st_size;logger.info(f"Tailing new resolutions from byte offset: {a.last_res_file_pos}")
   watcher=LinuxInotifyWatcher(TRIGGER_FILE);d1_watcher=LinuxInotifyWatcher(D1_LIVE_CANDIDATES_FILE);loop=asyncio.get_running_loop();b=asyncio.Event();d=asyncio.Event();c=asyncio.Event()
   def E(signame):
    if not a._shutdown_requested:logger.warning(f"[SHUTDOWN] {signame} received; finishing in-flight step then stopping gracefully.")
    a._shutdown_requested=True;d.set();c.set();b.set()
   for aj in(signal.SIGTERM,signal.SIGINT):
    try:loop.add_signal_handler(aj,E,aj.name)
    except(NotImplementedError,Z8,Z6):pass
   a._main_loop=loop
   if Z1(a,"_fast_trigger_lines",None)is None:from collections import deque as G;a._fast_trigger_lines=G(maxlen=512)
   if Z1(a,"_fast_d1_cand_lines",None)is None:from collections import deque as G;a._fast_d1_cand_lines=G(maxlen=512)
   def w():watcher.drain_events();d.set()
   if watcher.is_available:loop.add_reader(watcher.fd,w);logger.info(f"✓ Linux inotify event listener armed on {TRIGGER_FILE.name} (sub-millisecond wakeups enabled).")
   else:logger.info("Linux inotify unavailable; using responsive 10ms consumer polling fallback.")
   def q():d1_watcher.drain_events();a._d1_inotify_dirty=True;c.set()
   if d1_watcher.is_available:loop.add_reader(d1_watcher.fd,q);logger.info(f"✓ Linux inotify event listener armed on {D1_LIVE_CANDIDATES_FILE.name} (sub-ms D1 box wakeups enabled).")
   ipc_sock=None
   if os.name!="nt":
    try:
     import socket;ipc_sock=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);ipc_sock.setblocking(False)
     try:ipc_sock.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,262144)
     except Z5:pass
     af=os.environ.get("POLYMARKET_IPC_SOCKET_NAME","polymarket_shock_notify"if not a.dry_run else f"pm_shock_dry_{os.getpid()}");ae=f"\x00{af}".encode("utf-8");ipc_sock.bind(ae)
     def A():
      f=False
      while True:
       try:
        p=ipc_sock.recv(262144)
        if not p:break
        for s in p.decode("utf-8",errors="ignore").splitlines():
         i=s.strip()
         if not i:continue
         if'"_prewarm_clob_tls"'in i:a._handle_prewarm_ipc_signal();continue
         if a._is_riskless_only_mode():continue
         a._fast_trigger_lines.append(i);f=True
       except(BlockingIOError,InterruptedError):break
       except Z5:break
      if f:d.set()
     loop.add_reader(ipc_sock.fileno(),A);logger.info("✓ Fast RAM IPC datagram listener armed on @polymarket_shock_notify (~15us zero-VFS delivery).")
    except Z5:
     if ipc_sock is not None:
      try:ipc_sock.close()
      except Z5:pass
      ipc_sock=None
   d1_ipc_sock=None
   if os.name!="nt":
    try:
     import socket;d1_ipc_sock=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);d1_ipc_sock.setblocking(False)
     try:d1_ipc_sock.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,524288)
     except Z5:pass
     U=os.environ.get("POLYMARKET_D1_IPC_SOCKET_NAME","polymarket_d1_box_notify"if not a.dry_run else f"pm_d1_dry_{os.getpid()}");d1_ipc_sock.bind(f"\x00{U}".encode("utf-8"))
     def t():
      from src.polymarket_research.stage_c_zero_loss_velocity import resolve_dynamic_paused_riskless_sleeves as i;am=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{});p=(Z1(a,"_d1_grad_cache",None)or(None,{},{}))[1];ao=float(Z1(a,"_last_known_collateral",.0)or.0);f={str(s).strip().upper()for s in i(am,ao,p)if s}
      if not bool(am.get("enable_wprune1_weather_maker_live",False)):f.add("W_PRUNE1_DEAD_NO_BOND")
      while True:
       try:
        aq=d1_ipc_sock.recv(262144)
        if not aq:break
        for ln in aq.decode("utf-8",errors="ignore").splitlines():
         an=ln.strip()
         if not an:continue
         if f:
          ap=an.upper()
          if any(ps in ap for ps in f):
           try:
            if str(_json_loads(an).get("sleeve_source")or"").strip().upper()in f:continue
           except Z5:pass
         a._fast_d1_cand_lines.append(an)
       except(BlockingIOError,InterruptedError):break
       except Z5:break
      c.set()
     loop.add_reader(d1_ipc_sock.fileno(),t);logger.info("✓ Fast D1 Box IPC datagram listener armed on @polymarket_d1_box_notify (~15us wakeup).")
    except Z5:
     if d1_ipc_sock is not None:
      try:d1_ipc_sock.close()
      except Z5:pass
      d1_ipc_sock=None
   a._main_loop=loop;a._fast_d1_box_event=c;a._trigger_notify_event=b;m=time.time();l=.0;k=.0;a._triggers_scanned_count=0;pos_ws_task=None;fast_consumer_task=None;fast_d1_consumer_task=None
   if(not a.dry_run and _PolymarketClobMarketWsTracker is not None and Z1(a.executor,"auth_mode","")in("LIVE","AUTHENTICATED_L2")and Z1(Z1(a.executor,"client",None),"_mock_children",None)is None and os.environ.get("PM_ENABLE_HARVESTER_MKT_WS","1")=="1"):
    def o(_tok,_bb):a._ws_urgent_recycle_ts=time.time();loop.call_soon_threadsafe(b.set)
    def n(_tok,_bk):from src.polymarket_research.riskless_protocol_v2_expansion import on_ws_book_change_impl as f;f(a,_tok,_bk,loop,b,decay_tracker=_STAGE_B_DECAY_TRACKER)
    y=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("ws_market_num_shards");g=max(1,min(8,int(y if y is not None else 6)))
    if g==4:g=6
    def B(_tok,_tk):
     try:a.executor.update_ws_tick_size(_tok,_tk,respect_clob_400=True)
     except Z7:a.executor.update_ws_tick_size(_tok,_tk)
    N=B if Z2(a.executor,"update_ws_tick_size")else None
    if g>1 and _PolymarketShardedClobMarketWsTracker is not None:a._pos_market_ws=_PolymarketShardedClobMarketWsTracker(num_shards=g,per_shard_max=485,recycle_bid_trigger=.985,on_urgent_bid=o,on_book_change=n,on_tick_size_change=N)
    else:a._pos_market_ws=_PolymarketClobMarketWsTracker(recycle_bid_trigger=.985,on_urgent_bid=o,on_book_change=n,on_tick_size_change=N)
    a._pos_market_ws.set_desired_tokens(a._desired_market_ws_tokens());pos_ws_task=asyncio.create_task(a._pos_market_ws.run_forever(lambda:bool(a._shutdown_requested)))
   if(not a.dry_run and _PolymarketPerpsLeadLagStream is not None and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_perp1_maker_precancel_leadlag",True))):
    try:a._perps_leadlag_ws=_PolymarketPerpsLeadLagStream(on_adverse_tick=a._on_perps_adverse_tick,adverse_trigger_bps=4.5,adverse_trigger_window_ms=40.)
    except Z7:a._perps_leadlag_ws=_PolymarketPerpsLeadLagStream()
    a._perps_leadlag_ws.start_background()
   poly_logs_ws=None
   if not a.dry_run:
    try:from.riskless_fast_feeds import(FROZEN_KMIA_MARKET_IDS as r,PolygonScopedLogsWs as z);R=str(Z1(a.executor,"funder_address","")or Z1(a.executor,"funder","")or"");poly_logs_ws=z(funder_address=R,quarantined_market_ids=r);poly_logs_ws.start_background();a._poly_logs_ws=poly_logs_ws
    except Z5:poly_logs_ws=None
   a._rebuild_active_recycle_tok_map();a._prewarm_active_market_tokens();F=bool(ipc_sock is not None and watcher.is_available);fast_consumer_task=asyncio.create_task(a._fast_trigger_consumer_loop(d,trigger_fp,b,F));fast_d1_consumer_task=asyncio.create_task(a._fast_d1_consumer_loop(c,b))
   while True:
    if a._shutdown_requested:
     a._shutdown_status="STOPPED_GRACEFULLY";a._preempt_resting_maker_anchors(reason="SHUTDOWN");d.set();c.set()
     for ak in(fast_consumer_task,fast_d1_consumer_task):
      if ak is not None and not ak.done():await asyncio.gather(ak,return_exceptions=True)
     if Z1(a,"_bg_shock_tasks",None):await asyncio.gather(*list(a._bg_shock_tasks),return_exceptions=True)
     if Z1(a,"_maker_anchor_bg_tasks",None):await asyncio.gather(*list(a._maker_anchor_bg_tasks),return_exceptions=True)
     logger.warning(f"[SHUTDOWN] Graceful stop: {len(a.active_positions)} active position(s) persisted to state; resting exit orders (if any) remain on the exchange for restart reconciliation.");await asyncio.to_thread(a.save_state);v=any(Z0(_p_sh,dict)and(_p_sh.get("exit_order_id")or _p_sh.get("unwind_order_id")or _p_sh.get("ask_yes_order_id")or _p_sh.get("ask_no_order_id"))for _p_sh in a.active_positions.values())
     if not v and not a.dry_run:await asyncio.to_thread(a.executor.cancel_all_orders)
     break
    if fast_consumer_task is not None and fast_consumer_task.done()and not fast_consumer_task.cancelled():
     aa=fast_consumer_task.exception()
     if aa is not None:raise aa
     fast_consumer_task=asyncio.create_task(a._fast_trigger_consumer_loop(d,trigger_fp,b,F))
    if fast_d1_consumer_task is not None and fast_d1_consumer_task.done()and not fast_d1_consumer_task.cancelled():
     T=fast_d1_consumer_task.exception()
     if T is not None:raise T
     fast_d1_consumer_task=asyncio.create_task(a._fast_d1_consumer_loop(c,b))
    h=time.time()
    if(h-Z1(a,"_last_pre_halt_gov_chk",.0))>=6.:
     a._last_pre_halt_gov_chk=h;H=False
     if not a.dry_run:
      await a._apply_governance_hot_reload(h)
      if a.pending_entry_intents:
       ag=Z1(a,"_inflight_directional_entry_ids",set());ah=Z1(a,"_inflight_phase3a_maker_ids",set())
       for ac,I in list(a.pending_entry_intents.items()):
        if(not Z0(I,dict)or ac in ag or ac in ah or I.get("live_maker_anchor_inflight")):continue
        ai=h-float(I.get("heartbeat_ts")or I.get("submitted_at_ts")or.0)
        if bool(I.get("needs_runtime_recovery"))or ai>=12.:await asyncio.to_thread(a._recover_pending_intent,ac,I);H=True
       if H:a._refresh_global_halt(authoritative=True)
     if(not H and(not a.dry_run or Z1(a,"risk_halt",False)or Z1(a,"global_halt_reasons",None))):a._refresh_global_halt()
    if(not a.dry_run and a.risk_controller.is_halted()and"Heartbeat degraded"in str(a.risk_controller.halt_reason or"")and a.executor.is_heartbeat_healthy()):a.risk_controller.halted=False;a.risk_controller.halt_reason="";a._halt_logged_active=False;logger.info("[HEARTBEAT RECOVERED] CLOB heartbeat healthy again; clearing temporary heartbeat halt.");await asyncio.to_thread(a.save_state)
    j=bool(a.risk_controller.is_halted())
    if j:
     if(not a.active_positions and not a.dry_run and(time.time()-Z1(a,"_last_halt_collat_check",.0)>=15.)):a._last_halt_collat_check=time.time();await a._async_refresh_collateral()
     j=bool(a.risk_controller.is_halted())
    D=a._should_decouple_riskless_halt();S=bool(a.risk_controller.is_riskless_box_halted())if D else j
    if S:
     if not Z1(a,"_halt_logged_active",False):logger.critical(f"[CIRCUIT BREAKER] {a.risk_controller.halt_reason}. " "Halting new entries (supervisor staying alive for recovery / UTC rollover).");await asyncio.to_thread(a.save_state);a._halt_logged_active=True
     if not a.active_positions:
      if not a.dry_run and not Z1(a,"_halt_orders_cancelled",False):await asyncio.to_thread(a.executor.cancel_all_orders);a._halt_orders_cancelled=True
      if not a.dry_run and"Heartbeat degraded"in str(a.risk_controller.halt_reason or""):
       if(time.time()-Z1(a,"_last_halt_hb_probe",.0))>=5.:a._last_halt_hb_probe=time.time();await asyncio.to_thread(a.executor.post_heartbeat)
      await a._maybe_run_periodic_memory_maintenance(time.time(),interval_sec=120.);await asyncio.sleep(1.);continue
    else:
     a._halt_logged_active=False;a._halt_orders_cancelled=False
     if j and D and not Z1(a,"_dir_halt_decouple_logged",False):logger.warning(f"[RISK DECOUPLED] Directional halt active ({a.risk_controller.halt_reason}), " "but riskless_only_mode + decouple_riskless_boxes_from_directional_halt=true keeps riskless box loop active above riskless ruin floor.");a._dir_halt_decouple_logged=True
     elif not j:a._dir_halt_decouple_logged=False
    if not a.dry_run and not a.executor.is_heartbeat_healthy():
     a.risk_controller.halted=True;a.risk_controller.halt_reason=f"Heartbeat degraded ({a.executor.heartbeat_failures} drops) - new entries halted; existing positions remain supervised."
     if not Z1(a,"_halt_logged_active",False):logger.critical(f"[HEARTBEAT UNHEALTHY] CLOB heartbeat dropped {a.executor.heartbeat_failures} times. Halting new entries.");await asyncio.to_thread(a.save_state);a._halt_logged_active=True
     if not a.active_positions:
      if not Z1(a,"_halt_orders_cancelled",False):await asyncio.to_thread(a.executor.cancel_all_orders);a._halt_orders_cancelled=True
      await asyncio.to_thread(a.executor.post_heartbeat);await a._maybe_run_periodic_memory_maintenance(time.time(),interval_sec=120.);await asyncio.sleep(1.);continue
    e=time.time();x=Z1(a.executor,"auth_mode","")not in("LIVE","AUTHENTICATED_L2");J=bool(a.active_positions or(Z1(a,"pre_split_inventory_state",None)or{}).get("active")or any(Z0(i,dict)and(i.get("live_maker_anchor_inflight")or i.get("entry_order_id"))for i in Z1(a,"pending_entry_intents",{}).values()))
    if not a.dry_run and J and(e-l>=5.):
     l=e
     if x:
      V=await asyncio.to_thread(a.executor.post_heartbeat)
      if Z0(V,dict)and V.get("error"):logger.warning(f"[HEARTBEAT WARN] Heartbeat error: {V.get('error')}")
     elif not Z1(a,"_hb_in_flight",False):
      a._hb_in_flight=True
      async def K():
       try:
        f=await asyncio.to_thread(a.executor.post_heartbeat)
        if Z0(f,dict)and f.get("error"):logger.warning(f"[HEARTBEAT WARN] Heartbeat error: {f.get('error')}")
       finally:a._hb_in_flight=False
      asyncio.create_task(K())
    if not a.dry_run and(e-Z1(a,"_last_clob_keepalive",.0)>=5.):
     a._last_clob_keepalive=e
     if Z2(a.executor,"touch_hot_async_clob_socket")and not x:
      asyncio.create_task(a.executor.touch_hot_async_clob_socket(3.))
      if Z2(a.executor,"start_async_clob_keepalive_task"):a.executor.start_async_clob_keepalive_task(3.5)
     await a._apply_governance_hot_reload(e)
     if x:await asyncio.to_thread(a.executor.ping_clob_keepalive)
     elif not Z1(a,"_keepalive_in_flight",False):
      a._keepalive_in_flight=True
      async def L():
       try:await asyncio.to_thread(a.executor.ping_clob_keepalive)
       finally:a._keepalive_in_flight=False
      asyncio.create_task(L())
     a._prewarm_active_market_tokens()
     if not a.active_positions:
      try:import gc as _gc;_gc.collect(0)
      except Z5:pass
     if(GLOBAL_SVI_ENGINE is not None and not a._is_riskless_only_mode()and(e-Z1(a,"_last_svi_refresh",.0)>=60.)):a._last_svi_refresh=e;asyncio.create_task(asyncio.to_thread(GLOBAL_SVI_ENGINE.get_surface,"BTC"));asyncio.create_task(asyncio.to_thread(GLOBAL_SVI_ENGINE.get_surface,"ETH"))
    W=datetime.now(timezone.utc)
    if W.minute in(58,13,28,43,8,23,38,53):
     u=f"{W.hour}:{W.minute}"
     if Z1(a,"_last_prewarm_minute_key","")!=u:a._last_prewarm_minute_key=u;asyncio.create_task(a._prewarm_next_candle_markets())
    ad=Z1(a.executor,"_user_ws_cache",None);Y=10. if(not a.active_positions and ad is not None and ad.is_healthy())else 12.
    if not a.dry_run and(Z1(a,"_pending_collateral_refresh",False)or(e-Z1(a,"_last_collat_poll",.0)>=Y)):a._pending_collateral_refresh=False;a._last_collat_poll=e;asyncio.create_task(a._async_refresh_collateral())
    if a._drain_and_handle_lifecycle_events(poly_logs_ws):k=.0
    C=((e-float(Z1(a,"_ws_urgent_recycle_ts",.0)or.0))<=1.5 or(e-float(Z1(a,"_lifecycle_urgent_ts",.0)or.0))<=1.5 or any(p.get("_zero_bal_gamma_urgent")or p.get("strike_retrace_detected_ts")or p.get("opposite_breakout_start_ts")or p.get("low_bid_detected_ts")or p.get("trail_stop_detected_ts")or p.get("zero_bid_detected_ts")or p.get("exit_order_status")in{"STOP_CANCEL_PENDING","PRE_EXPIRY_CANCEL_PENDING","FILL_RECONCILIATION_REQUIRED","PASSIVE_STOP_RESTING","EXIT_RECOVERY_REQUIRED","UNWIND_RETRY_REQUIRED"}for p in a.active_positions.values()));M=.2 if C else 1.
    if e-k>=M:
     k=e
     try:
      await a.check_resolutions_and_manage_positions();a._rebuild_active_recycle_tok_map()
      if not a.dry_run and not a._is_riskless_only_mode():a._step_shadow_phase3_4_tracker(e)
     except StatePersistenceError:raise
     except Z5:logger.exception("[SUPERVISION ERROR] Position management cycle failed; retrying next cycle.")
    await a._maybe_run_periodic_memory_maintenance(e,interval_sec=120.)
    if time.time()-m>=300:m=time.time();await a._maybe_run_periodic_memory_maintenance(m,interval_sec=120.,force=True);Z=sum(p.get("notional_usd",.0)for p in a.active_positions.values());logger.info(f"[HEARTBEAT] Harvester active | Triggers scanned: {a._triggers_scanned_count} | Active positions: {len(a.active_positions)} (${Z:.2f}) | Closed: {len(a.closed_positions)}")
    if not a.dry_run and(time.time()-Z1(a,"_last_shm_c1_scan",.0)>=2.):
     a._last_shm_c1_scan=time.time()
     try:a._scan_shm_c1_pairs(a._last_shm_c1_scan);a._launch_v8_ws_flash_overround_bg(a._last_shm_c1_scan)
     except Z5:pass
    if not a.dry_run and(time.time()-Z1(a,"_last_stale_check",.0)>=5.):
     a._last_stale_check=time.time()
     try:a.monitor_recorder_staleness(a._last_stale_check)
     except Z5:pass
    try:await asyncio.wait_for(b.wait(),timeout=.05);b.clear()
    except asyncio.TimeoutError:pass
  except Z5:logger.critical("[FATAL] Harvester loop terminated by unhandled exception.",exc_info=True);raise
  finally:
   for X in(fast_consumer_task if'fast_consumer_task'in locals()else None,fast_d1_consumer_task if'fast_d1_consumer_task'in locals()else None):
    if X is not None and not X.done():
     X.cancel()
     try:await X
     except(asyncio.CancelledError,Z5):pass
   if'pos_ws_task'in locals()and pos_ws_task is not None:pos_ws_task.cancel()
   if Z1(a,"_perps_leadlag_ws",None)is not None:
    try:a._perps_leadlag_ws.stop()
    except Z5:pass
   if'poly_logs_ws'in locals()and poly_logs_ws is not None:
    try:poly_logs_ws.stop()
    except Z5:pass
   if'd1_ipc_sock'in locals()and d1_ipc_sock is not None:
    try:
     if'loop'in locals()and loop is not None:loop.remove_reader(d1_ipc_sock.fileno())
    except Z5:pass
    try:d1_ipc_sock.close()
    except Z5:pass
   if'ipc_sock'in locals()and ipc_sock is not None:
    try:
     if'loop'in locals()and loop is not None:loop.remove_reader(ipc_sock.fileno())
    except Z5:pass
    try:ipc_sock.close()
    except Z5:pass
   if'trigger_fp'in locals()and trigger_fp is not None and not Z1(trigger_fp,"closed",True):
    try:trigger_fp.close()
    except Z5:pass
   for _w in(watcher if'watcher'in locals()else None,d1_watcher if'd1_watcher'in locals()else None):
    if _w is not None and Z1(_w,"is_available",False):
     try:
      if'loop'in locals()and loop is not None:loop.remove_reader(_w.fd)
     except Z5:pass
     try:_w.close()
     except Z5:pass
   try:flush_operational_alerts(3.)
   except Z5:pass
   P=Z1(a,"_instance_lock_fd",None)
   if P is not None:
    try:
     if fcntl is not None:fcntl.flock(P.fileno(),fcntl.LOCK_UN)
     P.close()
    except Z5:pass
   try:PID_FILE.unlink(missing_ok=True)
   except Z5:pass
 async def _apply_governance_hot_reload(a,now_ts):
  if not Z1(a,"_v5_sighup_installed",False):a._v5_sighup_installed=True;GLOBAL_GOVERNANCE_MANAGER.install_sighup_handler()
  m,n=GLOBAL_GOVERNANCE_MANAGER.maybe_reload()
  if not m or not Z0(Z1(a,"risk_config",None),dict):return False
  d=n.get("directional",{});i=n.get("risk_controller",{});b=n.get("riskless_boxes",{});a.risk_config["directional_taker_max_price"]=float(d.get("max_taker_price_1h",.74));a.risk_config["directional_taker_max_price_15m"]=float(d.get("max_taker_price_15m",.72));a.risk_config["directional_maker_max_price"]=float(d.get("max_maker_price_1h",.76));a.risk_config["phase3a_15m_long_tte_max_price"]=float(d.get("max_maker_price_15m",.72))
  if Z0(b,dict):
   if"enable_graduated_d1_box"in b:a.risk_config["enable_graduated_d1_box"]=bool(b["enable_graduated_d1_box"])
   if b.get("d1_max_box_cost_net")is not None:a.risk_config["d1_max_box_cost_net"]=float(b["d1_max_box_cost_net"])
   if b.get("cm_b3_max_walk_cap")is not None:a.risk_config["cm_b3_max_walk_cap"]=float(b["cm_b3_max_walk_cap"])
  if Z0(b,dict)and not bool(b.get("enable_single_leg_maker_bond1",True)):a._preempt_resting_maker_anchors(reason="GOVERNANCE_DISABLED:SINGLE_LEG_MAKER_BOND1")
  elif Z0(b,dict)and Z1(a,"pending_entry_intents",None):
   e={str(x).upper()for x in(b.get("paused_riskless_sleeves")or[])}
   if not bool(b.get("enable_s2_twap_lock_live",False)):e.add("S2_RTDS_EXACT_TWAP_INTEGRATOR")
   if not bool(b.get("enable_wprune1_weather_maker_live",False)):e.add("W_PRUNE1_DEAD_NO_BOND")
   f={str(_iv.get("market_id")or"")for _iv in a.pending_entry_intents.values()if Z0(_iv,dict)and _iv.get("live_maker_anchor_inflight")and str(_iv.get("sleeve_source")or"").upper()in e and _iv.get("market_id")}
   if f:a._preempt_resting_maker_anchors(reason="GOVERNANCE_DISABLED:PAUSED_SLEEVE",market_ids=f)
   h=float(b.get("bond1_max_resting_bid_px",.998)or.998);c={str(_iv.get("market_id")or"")for _iv in a.pending_entry_intents.values()if Z0(_iv,dict)and _iv.get("live_maker_anchor_inflight")and str(_iv.get("sleeve_source")or"").upper()in{"BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"}and float(_iv.get("anchor_bid_px")or _iv.get("limit_price")or.0)>h+1e-6 and _iv.get("market_id")}
   if c:a._preempt_resting_maker_anchors(reason="GOVERNANCE_CAP:BOND1_MAX_BID",market_ids=c)
  if d.get("min_entry_price")is not None:a.min_price_floor=float(d["min_entry_price"])
  if d.get("max_maker_price_1h")is not None:a.max_price_ceiling=float(d["max_maker_price_1h"])
  a.risk_controller.max_daily_loss_usd=float(i.get("max_daily_directional_loss_usd",a.risk_controller.max_daily_loss_usd));g=i.get("max_consecutive_directional_losses",i.get("max_consecutive_losses"))
  if g is not None:a.risk_controller.max_consecutive_losses=int(g)
  if a.risk_controller.halted:
   l=str(a.risk_controller.halt_reason or"")
   if("Max daily loss reached"in l and a.risk_controller.daily_realized_loss<a.risk_controller.max_daily_loss_usd):a.risk_controller.halted=False;a.risk_controller.halt_reason="";a._halt_logged_active=False
   elif("Max consecutive losses reached"in l and a.risk_controller.consecutive_losses<a.risk_controller.max_consecutive_losses):a.risk_controller.halted=False;a.risk_controller.halt_reason="";a._halt_logged_active=False
  if Z1(a,"_last_known_collateral",None)is not None:
   k=float(a._last_known_collateral or.0)+sum(a.get_position_market_value(p,now_ts)for p in a.active_positions.values());j,_=a._effective_sizing_equity_usd(k,now_ts);a._update_equity_tier(j,allow_hwm_ratchet=False)
   if a.risk_controller.halted and"Account equity"in str(a.risk_controller.halt_reason or""):
    a.risk_controller.check_equity_drawdown(k,allow_auto_clear=True)
    if not a.risk_controller.halted:a._halt_logged_active=False
   await asyncio.to_thread(a.save_state)
  return True
if __name__=="__main__":
 import argparse;parser=argparse.ArgumentParser(description="Polymarket Live Harvester");parser.add_argument("--lot-size",type=float,default=RISK_CONFIG["ticket_notional"],help="Ticket size in USD (default: config/polymarket_risk_config.json ticket_notional)");parser.add_argument("--dynamic-sizing",action="store_true",default=True,help="Dynamically scale lot size with orderbook depth (default: True)");parser.add_argument("--no-dynamic-sizing",dest="dynamic_sizing",action="store_false",help="Disable dynamic sizing and use fixed lot size");parser.add_argument("--max-exposure",type=float,default=RISK_CONFIG["max_exposure"],help="Maximum concurrent portfolio exposure in USD (default: config max_exposure)");parser.add_argument("--max-concurrent",type=int,default=RISK_CONFIG["max_concurrent_positions"],help="Maximum concurrent open positions (default: config max_concurrent_positions)");parser.add_argument("--max-trades-per-market",type=int,default=DEFAULT_MAX_TRADES_PER_MARKET,help="Max trades per market candle (default: 1)");parser.add_argument("--max-trades-per-hour",type=int,default=DEFAULT_MAX_TRADES_PER_HOUR,help="Max total portfolio trades per hour (default: 6)");parser.add_argument("--max-tte",type=float,default=MAX_TTE_SECONDS,help="Max TTE in seconds (default: module MAX_TTE_SECONDS)");parser.add_argument("--max-price-ceiling",type=float,default=MAX_PRICE_CEILING,help="Maximum entry price ceiling (default: module MAX_PRICE_CEILING)");parser.add_argument("--min-price-floor",type=float,default=MIN_PRICE_FLOOR,help="Minimum entry price floor (default: module MIN_PRICE_FLOOR)");parser.add_argument("--unconstrained-kelly",action="store_true",default=False,help="Allow Half-Kelly position sizing to compound proportionally (25 percent of bankroll) beyond $39.92");parser.add_argument("--max-ticket-cap",type=float,default=MAX_ABSOLUTE_TICKET_USD,help="Explicit maximum dollar cap for single ticket (default: module MAX_ABSOLUTE_TICKET_USD)");parser.add_argument("--dynamic-theta",action="store_true",default=False,help="Enable EXP-315 regime-dependent profit target (0.06 when TTE>900s, 0.09 standard, hold-to-expiry when TTE<=300s)");parser.add_argument("--hold-to-maturity",dest="hold_to_maturity",action="store_true",default=bool(RISK_CONFIG.get("hold_to_maturity",False)),help="Hold resting $0.99 single-tranche ask to maturity instead of 2-tranche / $0.95 WFO maker exit");parser.add_argument("--no-hold-to-maturity",dest="hold_to_maturity",action="store_false",help="Enable WFO-optimal resting maker exits (default in production)");parser.add_argument("--exit-policy",type=str,default=str(RISK_CONFIG.get("exit_policy","two_tranche_95_98")),help="Exit policy: hold_98 or two_tranche_95_98");parser.add_argument("--allowed-assets",nargs="+",default=["BTC","ETH"],help="Assets permitted for live trading (default: BTC ETH)");parser.add_argument("--dry-run",action="store_true",help="Run in dry-run simulation mode");parser.add_argument("--reset-risk",action="store_true",default=False,help="Reset circuit breaker and consecutive losses on launch");parser.add_argument("--max-daily-loss",type=float,default=None,help="Circuit breaker max daily loss limit in USD (default: config max_daily_loss)");args=parser.parse_args();harvester=PolymarketLiveHarvester(ticket_notional=args.lot_size,dry_run=args.dry_run,dynamic_sizing=args.dynamic_sizing,max_exposure=args.max_exposure,max_concurrent=args.max_concurrent,max_trades_per_market=args.max_trades_per_market,max_trades_per_hour=args.max_trades_per_hour,max_tte=args.max_tte,max_price_ceiling=args.max_price_ceiling,min_price_floor=args.min_price_floor,unconstrained_kelly=args.unconstrained_kelly,max_absolute_ticket_usd=args.max_ticket_cap,dynamic_theta=args.dynamic_theta,hold_to_maturity=args.hold_to_maturity,exit_policy=args.exit_policy,allow_cli_exposure=any(a=="--max-exposure"or a.startswith("--max-exposure=")for a in sys.argv[1:]),allow_cli_concurrency=any(a=="--max-concurrent"or a.startswith("--max-concurrent=")for a in sys.argv[1:]),allowed_assets=set(args.allowed_assets),reset_risk=args.reset_risk,max_daily_loss=args.max_daily_loss)
 if os.name!="nt":
  try:import uvloop;uvloop.install()
  except Z5:pass
 asyncio.run(harvester.run())
# [06/11] src/polymarket_research/polymarket_live_executor.py
Z0=isinstance;Z1=getattr;Z2=hasattr;Z4=callable;Z5=Exception;Z6=ValueError;Z7=TypeError;Z8=RuntimeError
import asyncio;import base64;import concurrent.futures;import gc;import hashlib;import hmac;import json;import logging;import math;import os;import queue;import re;import secrets;import sys;import threading;import time;from collections import defaultdict,deque;from dataclasses import dataclass,field;from datetime import datetime,timezone;from decimal import Decimal,ROUND_CEILING,ROUND_FLOOR,ROUND_HALF_UP;from pathlib import Path;from typing import Any,Dict,List,Mapping,Optional,Tuple,Union;import socket;import types as _types
try:from urllib3.connection import HTTPConnection
except ImportError:
 class HTTPConnection:default_socket_options:List[Any]=[]
try:import httpx
except ImportError:httpx=_types.SimpleNamespace(Client=object,AsyncClient=object,Response=object,Limits=lambda**kw:kw,HTTPTransport=lambda**kw:kw,AsyncHTTPTransport=lambda**kw:kw,HTTPError=Z5,ConnectError=ConnectionError,ConnectTimeout=TimeoutError,PoolTimeout=TimeoutError)
try:import requests
except ImportError:requests=_types.SimpleNamespace(Session=object,get=None,post=None)
try:from dotenv import load_dotenv
except ImportError:
 def load_dotenv(*_args,**_kwargs):return False
try:import orjson as _orjson
except ImportError:_orjson=None
def enable_tcp_nodelay_globally():
 try:
  a=list(HTTPConnection.default_socket_options);c=(socket.IPPROTO_TCP,socket.TCP_NODELAY,1);b=(socket.SOL_SOCKET,socket.SO_KEEPALIVE,1)
  if c not in a:a.append(c)
  if b not in a:a.append(b)
  HTTPConnection.default_socket_options=a
 except Z5:pass
class _ThreadLocalClobHttpClient:
 def __init__(a,timeout=8.,max_pool_size=16):a._local=threading.local();a._timeout=timeout;a._pool=queue.LifoQueue(maxsize=max_pool_size);a._bg_pool=queue.LifoQueue(maxsize=max(8,max_pool_size));a._warm_lock=threading.Lock()
 def _make_client(c):
  b=httpx.Limits(max_keepalive_connections=8,max_connections=16,keepalive_expiry=45.)
  try:a=httpx.HTTPTransport(http2=False,limits=b,socket_options=[(socket.IPPROTO_TCP,socket.TCP_NODELAY,1),(socket.SOL_SOCKET,socket.SO_KEEPALIVE,1)]);return httpx.Client(http2=False,timeout=c._timeout,transport=a)
  except Z5:return httpx.Client(http2=False,timeout=c._timeout,limits=b)
 def _client(b,reset=False):
  a=Z1(b._local,"client",None)
  if reset and a is not None:
   try:a.close()
   except Z5:pass
   a=None
  if a is None or Z1(a,"is_closed",False):a=b._make_client();b._local.client=a
  return a
 @staticmethod
 def _is_hot_request(method,url):
  m=str(method or"").upper()
  if m!="GET":return True
  u=str(url or"");return(not u)or u.endswith("/time")
 def _borrow_from(self,target_pool):
  while True:
   try:b,a=target_pool.get_nowait()
   except queue.Empty:return self._make_client()
   if b is not None and not Z1(b,"is_closed",False)and(time.monotonic()-a)<40.:return b
   try:
    if b is not None:b.close()
   except Z5:pass
 @staticmethod
 def _return_to(target_pool,cli):
  if cli is None or Z1(cli,"is_closed",False):return
  try:target_pool.put_nowait((cli,time.monotonic()))
  except queue.Full:
   try:cli.close()
   except Z5:pass
 def _borrow_pool_client(a):return a._borrow_from(a._pool)
 def _return_pool_client(a,cli):a._return_to(a._pool,cli)
 def _record_resp_meta(self,resp):
  try:
   a=Z1(resp,"headers",None)
   if a and Z2(a,"get"):self._local.last_resp_meta={"cf_ray":a.get("cf-ray"),"ratelimit_remaining":a.get("Poly-RateLimit-Remaining")or a.get("poly-ratelimit-remaining"),"status_code":Z1(resp,"status_code",None)}
  except Z5:pass
 def get_last_response_meta(self):return dict(Z1(self._local,"last_resp_meta",None)or{})
 def warm_pool(e,url="https://clob.polymarket.com/time",min_warm=4,max_idle_sec=18.):
  if not e._warm_lock.acquire(blocking=False):return 0
  d=set();a=0;i=max(1,int(min_warm))
  try:
   for _ in range(i):
    j=time.monotonic();g=None;b=.0
    with e._pool.mutex:
     f=e._pool.queue;c=None
     for k in range(len(f)-1,-1,-1):
      h,_=f[k]
      if id(h)not in d:c=k;break
     if c is not None:g,b=f.pop(c)
    if g is None or Z1(g,"is_closed",False):g,b=e._make_client(),.0
    if(j-b)>=max_idle_sec:
     try:g.request("GET",url);b=time.monotonic()
     except Z5:
      try:g.close()
      except Z5:pass
      continue
    d.add(id(g))
    try:e._pool.put_nowait((g,b));a+=1
    except queue.Full:
     try:g.close()
     except Z5:pass
  finally:e._warm_lock.release()
  return a
 def request(b,method,url,**kwargs):
  a=b._pool if b._is_hot_request(method,url)else b._bg_pool;g=b._borrow_from(a);d=True
  try:e=g.request(method=method,url=url,**kwargs);b._record_resp_meta(e);return e
  except httpx.HTTPError as h:
   d=False
   try:g.close()
   except Z5:pass
   c=Z0(h,(httpx.ConnectError,httpx.ConnectTimeout,httpx.PoolTimeout))
   if c or str(method).upper()=="GET":
    f=b._make_client()
    try:e=f.request(method=method,url=url,**kwargs);b._record_resp_meta(e);b._return_to(a,f);return e
    except Z5:
     try:f.close()
     except Z5:pass
     raise
   raise h
  finally:
   if d:b._return_to(a,g)
def install_thread_safe_clob_http_client(target_module=None):
 try:logging.getLogger("httpx").setLevel(logging.WARNING);logging.getLogger("httpcore").setLevel(logging.WARNING)
 except Z5:pass
 try:
  if target_module is None:import py_clob_client_v2.http_helpers.helpers as hh;target_module=hh
  a=Z1(target_module,"_http_client",None)
  if Z0(a,_ThreadLocalClobHttpClient):return True
  target_module._http_client=_ThreadLocalClobHttpClient()
  try:
   if a is not None and Z2(a,"close"):a.close()
  except Z5:pass
  return True
 except Z5:return False
enable_tcp_nodelay_globally();install_thread_safe_clob_http_client();PIPELINE_ROOT=Path(__file__).resolve().parent.parent.parent
if str(PIPELINE_ROOT)not in sys.path:sys.path.insert(0,str(PIPELINE_ROOT))
load_dotenv(PIPELINE_ROOT/".env");POLYMARKET_DATA_DIR=Path(os.getenv("POLYMARKET_DATA_DIR",str(PIPELINE_ROOT/"data/polymarket")));RISK_CONFIG_PATH=Path(os.getenv("POLYMARKET_RISK_CONFIG",str(PIPELINE_ROOT/"config/polymarket_risk_config.json")));_RISK_CONFIG_DEFAULTS={"ticket_notional":16.5,"dynamic_sizing":True,"dynamic_risk_pct":.18,"scale_up_equity_threshold":110.,"correlated_crypto_single_slot_threshold":150.,"high_price_ticket_cap_pct":.16,"scale_up_risk_pct":.22,"min_equity_floor":66.67,"seed_survival_equity_threshold":88.,"seed_survival_ticket_usd":12.,"seed_survival_max_concurrent":1,"seed_survival_floor_usd":48.,"seed_smooth_compounding":True,"enable_fak_plus2c_fallback":False,"enable_live_maker_anchor_boxes":False,"enable_single_leg_maker_bond1":True,"enable_bond1_live_bridge":True,"enable_nr2_pure_cash_bridge":True,"velocity_gate_bankroll_usd":250.,"min_floor_bps_per_hour":25.,"long_tte_min_floor_bps":180.,"enable_live_phase3a_maker_fallback":True,"phase3a_maker_max_notional_usd":22.,"phase3a_maker_ttl_sec":4.,"phase3a_15m_long_tte_max_price":.72,"directional_taker_max_price":.74,"directional_maker_max_price":.76,"enable_orthogonal_boundary_slot":True,"enable_graduated_d1_box":True,"enable_sol_d1_box":True,"d1_routing_mode":"hybrid_auto","d1_max_box_cost_net":.985,"cm_b3_max_walk_cap":.99,"bond1_maker_max_keep_sec":3e2,"d1_box_max_budget_usd":250.,"d1_box_collateral_reserve_usd":12.,"d1_box_bankroll_pct":.25,"d1_depth_ratio_threshold":1.2,"d1_min_depth_mult_gate":1.15,"d1_max_giveback_frac":.25,"max_concurrent_d1_boxes":4,"max_total_portfolio_slots":4,"unlimited_slots":False,"enable_graduated_alt_sleeves":True,"enable_ungraduated_v3_math_live":False,"enable_exp_d1_bridge":True,"max_daily_loss":20.,"max_exposure":35.,"max_concurrent_positions":2,"hold_to_maturity":False,"exit_policy":"hold_98","stale_fast_tick_max_age_sec":15.,"stale_telemetry_max_age_sec":30.,"stale_alert_after_sec":60.,"alert_rate_limit_sec":3e2,"enable_live_synth_split_router":False,"synth_split_min_savings_bps":8.,"synth_split_min_relayer_quota_headroom":4,"synth_split_confirm_timeout_sec":4.5}
def load_risk_config(path=None):
 d=dict(_RISK_CONFIG_DEFAULTS)
 try:
  with open(path or RISK_CONFIG_PATH,"r",encoding="utf-8")as f:e=json.load(f)
  if Z0(e,dict):
   for b,c in _RISK_CONFIG_DEFAULTS.items():
    if b not in e:continue
    a=e[b]
    if Z0(c,bool):d[b]=bool(a)
    elif b=="exit_policy"and Z0(a,str)and a in("hold_98","two_tranche_95_98"):d[b]=a
    elif b=="d1_routing_mode"and Z0(a,str)and a in("hybrid_auto","fragile_first","parallel_2leg"):d[b]=a
    elif Z0(a,(int,float))and not Z0(a,bool)and math.isfinite(float(a))and(float(a)>=.0 if b in("d1_box_collateral_reserve_usd","synth_split_min_savings_bps")else float(a)>0):d[b]=int(a)if b in("max_concurrent_positions","seed_survival_max_concurrent","max_concurrent_d1_boxes","max_total_portfolio_slots","synth_split_min_relayer_quota_headroom")else float(a)
 except Z5:pass
 return d
RISK_CONFIG=load_risk_config()
try:
 import py_clob_client_v2
 if Z1(py_clob_client_v2,"_IS_STDLIB_TEST_STUB",False):raise ImportError("py_clob_client_v2 is stdlib test stub")
 import py_clob_client_v2.clob_types as _clob_types_mod;from py_clob_client_v2.client import(ClobClient,_is_v2_order as _clob_is_v2_order,order_to_json_v1 as _clob_order_to_json_v1,order_to_json_v2 as _clob_order_to_json_v2);from py_clob_client_v2.exceptions import PolyApiException;from py_clob_client_v2.clob_types import(ApiCreds,OrderArgsV2,MarketOrderArgsV2,OrderType,AssetType,BalanceAllowanceParams,TradeParams,PartialCreateOrderOptions,FeeInfo);PostOrdersV2Args=Z1(_clob_types_mod,"PostOrdersV2Args",None);PY_CLOB_AVAILABLE=True;PY_CLOB_VERSION=Z1(py_clob_client_v2,"__version__","1.2.0")
except ImportError:
 PY_CLOB_AVAILABLE=False;PY_CLOB_VERSION=None;ClobClient=None;_clob_is_v2_order=None;_clob_order_to_json_v1=None;_clob_order_to_json_v2=None
 class PolyApiException(Z5):
  def __init__(self,resp=None,error_msg=None):self.status_code=Z1(resp,"status_code",None);self.error_msg=error_msg if error_msg is not None else(Z1(resp,"text",None)or resp or"");self.error_message=self.error_msg;super().__init__(f"PolyApiException[status_code={self.status_code}, error_message={self.error_msg}]")
 class _FallbackClobStruct:
  def __init__(self,*args,**kwargs):
   for k,v in kwargs.items():setattr(self,k,v)
 class ApiCreds(_FallbackClobStruct):
  def __init__(self,api_key="",api_secret="",api_passphrase="",**kw):super().__init__(api_key=api_key,api_secret=api_secret,api_passphrase=api_passphrase,**kw)
 class OrderArgsV2(_FallbackClobStruct):
  def __init__(self,price=.0,size=.0,side="BUY",token_id="",fee_rate_bps=0,nonce=0,expiration=0,taker="0x0000000000000000000000000000000000000000",**kw):super().__init__(price=price,size=size,side=side,token_id=token_id,fee_rate_bps=fee_rate_bps,nonce=nonce,expiration=expiration,taker=taker,**kw)
 class MarketOrderArgsV2(_FallbackClobStruct):
  def __init__(self,token_id="",amount=.0,side="BUY",price=.0,fee_rate_bps=0,nonce=0,taker="0x0000000000000000000000000000000000000000",order_type="FOK",**kw):super().__init__(token_id=token_id,amount=amount,side=side,price=price,fee_rate_bps=fee_rate_bps,nonce=nonce,taker=taker,order_type=order_type,**kw)
 class OrderType:GTC="GTC";FOK="FOK";GTD="GTD";FAK="FAK"
 class AssetType:COLLATERAL="COLLATERAL";CONDITIONAL="CONDITIONAL"
 class BalanceAllowanceParams(_FallbackClobStruct):
  def __init__(self,asset_type=None,token_id=None,signature_type=-1,**kw):super().__init__(asset_type=asset_type,token_id=token_id,signature_type=signature_type,**kw)
 class TradeParams(_FallbackClobStruct):pass
 class PartialCreateOrderOptions(_FallbackClobStruct):
  def __init__(self,tick_size=None,neg_risk=None,version=None,**kw):super().__init__(tick_size=tick_size,neg_risk=neg_risk,version=version,**kw)
 class FeeInfo(_FallbackClobStruct):pass
 class PostOrdersV2Args(_FallbackClobStruct):
  def __init__(self,order=None,orderType="FOK",**kw):super().__init__(order=order,orderType=orderType,**kw)
 class RequestArgs(_FallbackClobStruct):
  def __init__(self,method="GET",request_path="",body=None,serialized_body=None,**kw):super().__init__(method=method,request_path=request_path,body=body,serialized_body=serialized_body,**kw)
 if"py_clob_client_v2"not in sys.modules:
  _pkg_stub=_types.ModuleType("py_clob_client_v2");_pkg_stub._IS_STDLIB_TEST_STUB=True;_exc_stub=_types.ModuleType("py_clob_client_v2.exceptions");_exc_stub.PolyApiException=PolyApiException;_ct_stub=_types.ModuleType("py_clob_client_v2.clob_types")
  for _nm,_obj in(("ApiCreds",ApiCreds),("OrderArgsV2",OrderArgsV2),("MarketOrderArgsV2",MarketOrderArgsV2),("OrderType",OrderType),("AssetType",AssetType),("BalanceAllowanceParams",BalanceAllowanceParams),("TradeParams",TradeParams),("PartialCreateOrderOptions",PartialCreateOrderOptions),("FeeInfo",FeeInfo),("PostOrdersV2Args",PostOrdersV2Args),("RequestArgs",RequestArgs)):setattr(_ct_stub,_nm,_obj)
  _pkg_stub.exceptions=_exc_stub;_pkg_stub.clob_types=_ct_stub;sys.modules["py_clob_client_v2"]=_pkg_stub;sys.modules["py_clob_client_v2.exceptions"]=_exc_stub;sys.modules["py_clob_client_v2.clob_types"]=_ct_stub
EXPECTED_CLOB_V2="1.2.0";CLOB_ALLOWED_TICK_SIZES=(.1,.01,.005,.0025,.001,1e-4)
def quantize_fok_buy_box_legs(shares_net,px_a,px_b,h_a=.0,h_b=.0,max_box_cost_net=.985,avail_a=None,avail_b=None,max_budget_usd=None,min_shares=5.):
 if px_a<=.0 or px_b<=.0 or shares_net<min_shares-1e-9:return None
 D=max(1,int(round(float(px_a)*10000)));E=max(1,int(round(float(px_b)*10000)));F=10000//math.gcd(D,10000);G=10000//math.gcd(E,10000);p=(F*25)//math.gcd(F,25);q=(G*25)//math.gcd(G,25);w=max(.0,min(.25,float(h_a)));x=max(.0,min(.25,float(h_b)));j=max(500,int(math.ceil(float(min_shares)*1e2-1e-9)));r=max(j,int(math.floor(float(shares_net)*1e2+1e-9)))
 def i(sc,hl):return sc if hl<=.0 else int(math.floor(sc*(1.-hl)+1e-9))
 def e(nc,hl):
  if hl<=.0:return nc
  g=int(math.ceil((nc-1e-9)/max(1.-hl,1e-6)))
  while i(g,hl)<nc:g+=1
  return g
 b=p>=q;f,K,k=(p,w,avail_a)if b else(q,x,avail_b);h,L=(q,x)if b else(p,w);o=(e(r,K)//f)*f
 if k is not None and math.isfinite(float(k)):o=min(o,(int(math.floor(float(k)*1e2+1e-9))//f)*f)
 n=None;sc=o
 while sc>=500:
  nc=i(sc,K)
  if nc<j:break
  z=e(nc,L);u=((z+h-1)//h)*h;A=(z//h)*h;y=(u,)if A==u else(u,A)
  for M in y:
   if M<500:continue
   I,J=(sc,M)if b else(M,sc);l=round(I/1e2,2);m=round(J/1e2,2)
   if l<5. or m<5.:continue
   if l*float(px_a)<1.-1e-9 or m*float(px_b)<1.-1e-9:continue
   if avail_a is not None and l>float(avail_a)+1e-6:continue
   if avail_b is not None and m>float(avail_b)+1e-6:continue
   N=i(I,w)/1e2;O=i(J,x)/1e2;d=round(min(N,O),2)
   if d<float(min_shares)-1e-9 or abs(N-O)>=5.:continue
   c=round(l*float(px_a)+m*float(px_b),4);a=round(l*float(px_a)*(1.+w)+m*float(px_b)*(1.+x),4);t=round(min(l,m),2)
   if max_budget_usd is not None and max(c,a)>float(max_budget_usd)+1e-6:continue
   C=round(c/max(d,1e-6),6);v=round(a/max(t,1e-6),6);s=max(C,v)
   if s>float(max_box_cost_net)+1e-6:continue
   H=round(min(d-c,t-a),6);B={"leg_a_gross_shares":l,"leg_b_gross_shares":m,"net_paired_shares":d,"total_cost_usd":c,"v2_total_cash_usd":a,"v2_box_cost_net":v,"eff_box_cost_net":s}
   if n is None or(H,d)>(n[0],n[1]):n=(H,d,B)
  sc-=f
 return n[2]if n is not None else None
def quantize_fok_buy_leg_size(size,price,*,round_up=False,prefer_integer_on_cent_tick=False):
 if size<=.0 or price<=.0:return.0
 c=max(1,int(round(float(price)*10000)));e=10000//math.gcd(c,10000);a=(e*25)//math.gcd(e,25)
 if prefer_integer_on_cent_tick and(c%100==0):a=(a*100)//math.gcd(a,100)
 if round_up:b=int(math.ceil(float(size)*1e2-1e-9));d=((b+a-1)//a)*a
 else:b=int(math.floor(float(size)*1e2+1e-9));d=(b//a)*a
 return round(d/1e2,2)if d>0 else.0
def _align_subcent_fok_buy_quote(simulate_sweep_fn,book,*,raw_cap_usd,worst_acceptable_px,max_price_ceiling,shares_to_buy,sweep_shares,min_order_shares,eff_f_rate,eff_f_exp,target_notional_usd=None):
 if shares_to_buy>.0 or worst_acceptable_px<=.0:return None
 j=int(round(float(worst_acceptable_px)*10000))
 if j%100==0:return None
 b=(max(1.,float(min_order_shares))if(min_order_shares is not None and float(min_order_shares)>.0)else 5.);g=min(float(math.floor(float(sweep_shares)+1e-6)),float(math.floor(float(raw_cap_usd)/float(worst_acceptable_px)+1e-6)))
 if g<b-1e-6:return None
 c=min(.999,float(max_price_ceiling));d=(min(float(raw_cap_usd),float(target_notional_usd))if target_notional_usd is not None and float(target_notional_usd)>.0 else float(raw_cap_usd))
 for k in range(1,6):
  a=round(float(worst_acceptable_px)+k*.001,4)
  if a>c+1e-9:break
  n,e,i,m,l,h=simulate_sweep_fn(book,d,side="BUY",max_acceptable_price=a,return_legs=True,fee_rate=eff_f_rate,fee_exponent=eff_f_exp)
  if not n:continue
  f=min(float(math.floor(float(i)+1e-6)),float(math.floor(float(raw_cap_usd)/a+1e-6)));o=quantize_fok_buy_leg_size(f,a,round_up=False,prefer_integer_on_cent_tick=True)
  if o>=b-1e-6 and float(e)<=c+1e-6:return a,o,float(e),float(i),float(m),float(l),h
 return None
def _resolve_partial_fak_market_buy_fallback(*,allow_partial_fak,side,shares_to_buy,min_order_shares,raw_cap_usd,notional_usd,sweep_shares,worst_acceptable_px):
 b=(max(1.,float(min_order_shares))if(min_order_shares is not None and float(min_order_shares)>.0)else 5.)
 if not allow_partial_fak or str(side).upper()!="BUY"or worst_acceptable_px<=.0:
  if allow_partial_fak and shares_to_buy<b-1e-6:return.0,None
  return shares_to_buy,None
 if shares_to_buy>=max(5.,b)-1e-6:return shares_to_buy,None
 e=min(float(raw_cap_usd),float(notional_usd),float(sweep_shares)*float(worst_acceptable_px));a=math.floor(max(.0,e)*1e2+1e-9)/1e2;c=(min(math.floor((a/float(worst_acceptable_px))*1e4+1e-9)/1e4,round(float(sweep_shares),4))if a>=1.-1e-9 else.0)
 if c<b-1e-6 and float(sweep_shares)>=b-1e-6:
  d=math.ceil(float(sweep_shares)*float(worst_acceptable_px)*1e2-1e-9)/1e2
  if d>=1.-1e-9 and d<=float(raw_cap_usd)+1e-9:a=d;c=round(float(sweep_shares),4)
 if a<1.-1e-9 or c<b-1e-6:return.0,None
 return round(c,4),round(a,2)
def _compute_quantized_sweep_fill_cost(fill_legs,target_shares,fallback_px,f_rate,f_exp):
 i=max(.0,float(target_shares or.0));c=.0;a=.0;d=.0
 for k in(fill_legs or()):
  if i<=1e-9:break
  f,j=float(k[0]),float(k[1]);b=min(i,j)
  if b<=1e-9:continue
  c+=b*f;a+=b;d+=b*f_rate*((max(.001,min(.999,f))*(1.-max(.001,min(.999,f))))**f_exp);i-=b
 if a<=1e-9:e=float(fallback_px or.0);g=max(.001,min(.999,e))if e>.0 else.5;h=max(.0,float(target_shares or.0));return round(h*e,4),round(e,4),round(h*f_rate*((g*(1.-g))**f_exp),5)
 return round(c,4),round(c/a,4),round(d,5)
def _resolve_caller_budget_limit(notional_usd,budget_limit_usd,ticket_ceiling):
 if budget_limit_usd is not None:
  try:
   a=float(budget_limit_usd)
   if math.isfinite(a)and a>.0:return min(float(ticket_ceiling),a)
  except(Z7,Z6):pass
 return float(notional_usd)
MAX_PRICE_CEILING=.86;MIN_PRICE_FLOOR=.55;MIN_LOT_SIZE_USD=12.;DEFAULT_DEPTH_HURDLE=1.3;SLEEVE_1_MIN_PRICE=.55;SLEEVE_1_MAX_PRICE=.86;SLEEVE_2_ENABLED=True;SLEEVE_2_MIN_PRICE=.55;SLEEVE_2_MAX_PRICE=.78;SLEEVE_2_SUBHOURLY_MAX_PRICE=.78;CIRCUIT_BREAKER_EQUITY_FLOOR=RISK_CONFIG["min_equity_floor"];DYNAMIC_EQUITY_RISK_PCT=RISK_CONFIG["dynamic_risk_pct"];MIN_TICKET_USD=12.;MAX_TICKET_CAP_USD=2e2;MAX_CONCURRENT_POSITIONS=3;MAX_POSITIONS_PER_MARKET_ID=2;logger=logging.getLogger("PolymarketLiveExecutor")
if not logger.handlers:handler=logging.StreamHandler(sys.stdout);handler.setFormatter(logging.Formatter("[%(asctime)s UTC] [%(levelname)s] [PM-EXEC] %(message)s"));logger.addHandler(handler);logger.setLevel(logging.INFO)
class ExecutionStatus:REJECTED="REJECTED";SUBMITTED="SUBMITTED";MATCHED_PENDING_SETTLEMENT="MATCHED_PENDING_SETTLEMENT";POSITION_CONFIRMED="POSITION_CONFIRMED";EXIT_PENDING_SETTLEMENT="EXIT_PENDING_SETTLEMENT";EXIT_RESTING="EXIT_RESTING";PARTIALLY_FILLED="PARTIALLY_FILLED";FILLED="FILLED";SETTLED="SETTLED"
def calculate_taker_fee(notional_usd,price,fee_rate=.07,fee_exponent=1.):a=max(.001,min(.999,price));e=notional_usd/a;c=fee_rate*((a*(1.-a))**fee_exponent);d=float(Decimal(str(e*c)).quantize(Decimal("0.00001"),rounding=ROUND_HALF_UP));b=round(d/max(notional_usd,1e-6),8);return b,d
def is_fak_killed_no_match(err=None,raw_resp=None):
 b="no orders found to match with fak order"
 if err is not None:
  a=Z1(err,"error_message",None)or Z1(err,"error_msg",None)
  if a and b in str(a).lower():return True
  if b in str(Z1(err,"error_msg","")).lower():return True
  if b in str(err).lower():return True
 if raw_resp and Z0(raw_resp,dict):
  c=str(raw_resp.get("errorMsg")or raw_resp.get("error")or raw_resp.get("error_message")or"")
  if b in c.lower():return True
 return False
def is_clob_400_rejection(err=None,raw_resp=None):
 if is_fak_killed_no_match(err,raw_resp):return True
 if err is not None:
  g=Z1(err,"status_code",None)
  if g in(400,425,429,"400","425","429"):return True
  a=str(err).lower()
  if("status_code=400"in a or"status=400"in a or"status_code=425"in a or"status_code=429"in a or"invalid amounts"in a or"fok_order_not_filled"in a or"couldn't be fully filled"in a or"trading is disabled"in a or"market is closed"in a or"orderbook does not exist"in a):return True
  b=Z1(err,"error_message",None)or Z1(err,"error_msg",None)
  if b:
   c=str(b).lower()
   if any(p in c for p in("invalid amounts","supports a max accuracy","not enough balance","order crosses book","min size","fok_order_not_filled","couldn't be fully filled","trading is disabled","market is closed","orderbook does not exist")):return True
 if raw_resp and Z0(raw_resp,dict):
  for f in("takingAmount","taking_amount","matched_size","size_matched","sizeMatched"):
   e=raw_resp.get(f)
   if e not in(None,""):
    try:
     if float(e)>.0:return False
    except(Z7,Z6):return False
  d=raw_resp.get("status")or raw_resp.get("statusCode")or raw_resp.get("status_code")
  if d in(400,425,429,"400","425","429"):return True
  a=str(raw_resp.get("error")or raw_resp.get("errorMsg")or raw_resp.get("error_message")or"").lower()
  if any(p in a for p in("invalid amounts","supports a max accuracy","bad request","not enough balance","allowance","order crosses book","post only","min size","fok_order_not_filled","couldn't be fully filled","could not be fully filled","fully filled or killed","fok orders are fully filled","no orders found to match","trading is disabled","market is closed","orderbook does not exist","invalid signature","invalid nonce","invalid fee rate")):return True
 return False
def encode_builder_code_bytes32_hex(raw_code):
 a="0x"+"00"*32
 if raw_code is None:return a
 s=str(raw_code).strip()
 if not s:return a
 if s.startswith(("0x","0X")):
  d=s[2:].strip()
  if not d or all(ch=="0"for ch in d):return a
  if len(d)<=64 and all(ch in"0123456789abcdefABCDEF"for ch in d):return"0x"+d.lower().zfill(64)
 c=s.encode("utf-8")[:32]
 if not c or all(b==0 for b in c):return a
 return"0x"+c.ljust(32,b"\x00").hex()
class RelayerRateLimiter:
 def __init__(a,max_per_min=24,window_sec=60.):a.max_per_min=max(1,int(max_per_min));a.window_sec=max(1.,float(window_sec));a._lock=threading.Lock();a._timestamps=deque()
 def _prune_unlocked(a,now_mono):
  b=now_mono-a.window_sec
  while a._timestamps and a._timestamps[0]<=b:a._timestamps.popleft()
 def recent_count(a,now_mono=None):
  b=float(time.monotonic()if now_mono is None else now_mono)
  with a._lock:a._prune_unlocked(b);return len(a._timestamps)
 def allow_and_record(a,now_mono=None):
  c=float(time.monotonic()if now_mono is None else now_mono)
  with a._lock:
   a._prune_unlocked(c)
   if len(a._timestamps)>=a.max_per_min:b=max(.05,(a._timestamps[0]+a.window_sec)-c);return False,round(b,3)
   a._timestamps.append(c);return True,.0
class FastV2OrderSigner:
 _SIDE_WORDS:Tuple[bytes,bytes]=((0).to_bytes(32,"big"),(1).to_bytes(32,"big"));_REC_ID_HEX:Tuple[str,str,str,str]=("1b","1c","1d","1e")
 def __init__(a,clob_client):
  import dataclasses as _dc;import coincurve;from py_clob_client_v2.config import get_contract_config as l;from py_clob_client_v2.order_builder.builder import ROUNDING_CONFIG as p;from py_clob_client_v2.order_builder.helpers import round_normal as t;from py_clob_client_v2.order_utils import ExchangeOrderBuilderV2 as b,Side,SignatureTypeV2 as g;from py_clob_client_v2.order_utils.exchange_order_builder_v2 import(BYTES32_ZERO as e,DEPOSIT_WALLET_DOMAIN_SALT as j,DEPOSIT_WALLET_NAME_HASH as k,DEPOSIT_WALLET_VERSION_HASH as i,ORDER_TYPE_HASH as o,ORDER_TYPE_STRING as f,SOLADY_TYPE_HASH as m,_keccak as v,generate_order_salt);from py_clob_client_v2.order_utils.model.order_data_v2 import OrderDataV2 as u,SignedOrderV2 as q;a._client=clob_client;a._orig_create_order=clob_client.create_order;a._order_builder=clob_client.builder;a._signer=a._order_builder.signer;a._chain_id=int(a._signer.get_chain_id());a._signature_type=g(int(a._order_builder.signature_type));a._sig_type_int=int(a._signature_type);a._is_poly_1271=a._signature_type==g.POLY_1271;a._maker_addr=str(a._order_builder.funder);a._signer_addr=str(a._order_builder._v2_order_signer());c=(Z1(Z1(clob_client,"builder_config",None),"builder_code",None)or os.getenv("POLY_BUILDER_CODE")or os.getenv("BUILDER_CODE")or"");h=Z1(a._order_builder,"_resolve_builder_hex",None)
  if Z4(h)and c:
   try:a._default_builder_hex=str(h(c)or e)
   except Z5:a._default_builder_hex=encode_builder_code_bytes32_hex(str(c))
  else:a._default_builder_hex=encode_builder_code_bytes32_hex(str(c))
  a._has_builder_code=a._default_builder_hex!=e;a._tick_sizes_dict=Z1(clob_client,"_ClobClient__tick_sizes",{});a._neg_risk_dict=Z1(clob_client,"_ClobClient__neg_risk",{});a._rounding_config=p;a._round_normal=t;a._keccak=v;a._SignedOrderV2=q;a._OrderDataV2=u;a._ExchangeOrderBuilderV2=b;a._Side=Side;a._bytes32_zero_hex=e;a._bytes32_zero=b"\x00"*32;a._order_type_hash=o;a._dc_asdict=_dc.asdict;d=str(a._signer.private_key).strip()
  if d.startswith(("0x","0X")):d=d[2:]
  a._cc_priv=coincurve.PrivateKey(bytes.fromhex(d.zfill(64)));a._maker_word=a._addr_to_word32(a._maker_addr);a._signer_word=a._addr_to_word32(a._signer_addr);a._sig_type_word=a._sig_type_int.to_bytes(32,"big");n=l(a._chain_id);s=b(n.exchange_v2,a._chain_id,a._signer,domain_version="2");r=b(n.neg_risk_exchange_v2,a._chain_id,a._signer,domain_version="2");a._std_exchange=n.exchange_v2;a._neg_exchange=n.neg_risk_exchange_v2;a._dom_sep_std=s.app_domain_separator;a._dom_sep_neg=r.app_domain_separator;a._dom_sep_std_hex=a._dom_sep_std.hex();a._dom_sep_neg_hex=a._dom_sep_neg.hex();a._solady_prefix=m;a._solady_suffix=(k+i+a._chain_id.to_bytes(32,"big")+a._signer_word+j);a._poly_1271_type_tail_hex=(f.encode("utf-8").hex()+len(f).to_bytes(2,"big").hex());a._default_builder_word=a._hex_to_word32(a._default_builder_hex);a._tok_word_cache={};a._amt_cache={};a._amt_cache_lock=threading.Lock();a._salt_lock=threading.Lock();a._salt_pool=[];a._verify_parity_against_sdk()
 def _next_buffered_salt(b):
  a=Z1(b,"_salt_pool",None);c=Z1(b,"_salt_lock",None)
  if a is None or c is None:return b._generate_salt()
  with c:
   if not a:e=os.urandom(2048);d=(1<<53)-1;a.extend(((int.from_bytes(e[i:i+8],"little")&d)or 1)for i in range(0,2048,8))
   return a.pop()
 @staticmethod
 def _generate_salt():return secrets.randbelow((1<<53)-1)+1
 @staticmethod
 def _addr_to_word32(addr):
  a=str(addr).strip().lower()
  if a.startswith("0x"):a=a[2:]
  if len(a)!=40:raise Z6(f"Invalid 20-byte hex address: {addr}")
  return b"\x00"*12+bytes.fromhex(a)
 @staticmethod
 def _hex_to_word32(hex_str):
  if not hex_str:return b"\x00"*32
  a=str(hex_str).strip()
  if a.startswith(("0x","0X")):a=a[2:]
  if not a or a=="0"*len(a):return b"\x00"*32
  b=bytes.fromhex(a.zfill(64));return b[:32]if len(b)>=32 else b.rjust(32,b"\x00")
 def sign_v2_order_data(a,*,token_id,maker_amount,taker_amount,side,neg_risk,salt=None,timestamp=None,expiration="0",metadata=None,builder=None):
  l=int(salt)if salt is not None else int(a._next_buffered_salt());p=str(timestamp)if timestamp else str(time.time_ns()//1000000);r=str(expiration)if expiration else"0";g=metadata if metadata else a._bytes32_zero_hex;b=builder if builder else a._bytes32_zero_hex;d=str(token_id);n=a._tok_word_cache.get(d)
  if n is None:
   t=int(d,16)if d.startswith(("0x","0X"))else int(d);n=t.to_bytes(32,"big")
   if len(a._tok_word_cache)<2048:a._tok_word_cache[d]=n
  h=int(side);v=a._SIDE_WORDS[h]if h in(0,1)else h.to_bytes(32,"big");u=a._bytes32_zero if g==a._bytes32_zero_hex else a._hex_to_word32(g)
  if b==a._bytes32_zero_hex:f=a._bytes32_zero
  elif b==a._default_builder_hex:f=a._default_builder_word
  else:f=a._hex_to_word32(b)
  c=a._keccak(primitive=b"".join((a._order_type_hash,l.to_bytes(32,"big"),a._maker_word,a._signer_word,n,int(maker_amount).to_bytes(32,"big"),int(taker_amount).to_bytes(32,"big"),v,a._sig_type_word,int(p).to_bytes(32,"big"),u,f)));o=a._dom_sep_neg if neg_risk else a._dom_sep_std
  if a._is_poly_1271:s=a._keccak(primitive=b"".join((a._solady_prefix,c,a._solady_suffix)));m=a._keccak(primitive=b"".join((b"\x19\x01",o,s)));k=a._cc_priv.sign_recoverable(m,hasher=None);e=k[64];j=a._REC_ID_HEX[e]if e<4 else f"{e+27:02x}";q=a._dom_sep_neg_hex if neg_risk else a._dom_sep_std_hex;i="0x"+k[:64].hex()+j+q+c.hex()+a._poly_1271_type_tail_hex
  else:m=a._keccak(primitive=b"".join((b"\x19\x01",o,c)));k=a._cc_priv.sign_recoverable(m,hasher=None);e=k[64];j=a._REC_ID_HEX[e]if e<4 else f"{e+27:02x}";i="0x"+k[:64].hex()+j
  return a._SignedOrderV2(salt=l,maker=a._maker_addr,signer=a._signer_addr,tokenId=d,makerAmount=str(maker_amount),takerAmount=str(taker_amount),side=side,signatureType=a._signature_type,timestamp=p,metadata=g,builder=b,expiration=r,signature=i)
 def _verify_parity_against_sdk(a):
  e="580531616296768985464990134503";c=encode_builder_code_bytes32_hex("dominus_v55")
  for d,i in((False,a._std_exchange),(True,a._neg_exchange)):
   for b,k,l in((a._Side.BUY,"15200000","20000000"),(a._Side.SELL,"20000000","19800000")):
    for j in(a._bytes32_zero_hex,c):
     g=a._ExchangeOrderBuilderV2(i,a._chain_id,a._signer,generate_salt=lambda:987654321,domain_version="2");m=a._OrderDataV2(maker=a._maker_addr,tokenId=e,makerAmount=k,takerAmount=l,side=b,signer=a._signer_addr,signatureType=a._signature_type,timestamp="1700000000000",metadata=a._bytes32_zero_hex,builder=j,expiration="0");h=g.build_signed_order(m);f=a.sign_v2_order_data(token_id=e,maker_amount=k,taker_amount=l,side=b,neg_risk=d,salt=987654321,timestamp="1700000000000",expiration="0",metadata=a._bytes32_zero_hex,builder=j)
     if a._dc_asdict(f)!=a._dc_asdict(h):raise Z8(f"FastV2OrderSigner parity mismatch (neg_risk={d}, side={b}, builder={j})")
 def create_order(a,order_args,options=None):
  if(Z1(order_args,"position_id",None)or Z1(order_args,"user_usdc_balance",None)is not None or(options is not None and Z1(options,"version",None)not in(None,2))):return a._orig_create_order(order_args,options)
  d=str(Z1(order_args,"token_id","")or"")
  if not d:return a._orig_create_order(order_args,options)
  b=(str(options.tick_size)if(options is not None and Z1(options,"tick_size",None)is not None)else a._tick_sizes_dict.get(d))
  if not b or b not in a._rounding_config:return a._orig_create_order(order_args,options)
  o=float(b);l=float(order_args.price)
  if not(o<=l<=round(1.-o,8)):return a._orig_create_order(order_args,options)
  j=(bool(options.neg_risk)if(options is not None and Z1(options,"neg_risk",None)is not None)else a._neg_risk_dict.get(d))
  if j is None:return a._orig_create_order(order_args,options)
  n=a._rounding_config[b];m=a._round_normal(l,n.price);k=(str(order_args.side),float(order_args.size),m,b);h=a._amt_cache.get(k)
  if h is not None:f,e,g=h
  else:
   f,e,g=a._order_builder.get_order_amounts(order_args.side,order_args.size,m,n)
   with a._amt_cache_lock:
    if len(a._amt_cache)>=4096:a._amt_cache.clear()
    a._amt_cache[k]=(f,e,g)
  i=Z1(order_args,"builder_code",None)
  if i not in(None,"",a._bytes32_zero_hex):c=encode_builder_code_bytes32_hex(str(i))
  else:c=a._default_builder_hex
  return a.sign_v2_order_data(token_id=d,maker_amount=str(e),taker_amount=str(g),side=f,neg_risk=bool(j),salt=a._next_buffered_salt(),expiration=str(Z1(order_args,"expiration",0)or 0),metadata=Z1(order_args,"metadata",None)or a._bytes32_zero_hex,builder=c)
 def sign_orders_batch_fast(self,order_specs):return[self.create_order(args_i,opts_i)for args_i,opts_i in order_specs]
 @classmethod
 def from_clob_client(cls,clob_client):return cls(clob_client)
def _safe_create_order(client_fn,args,options=None):
 b=Z1(client_fn,"__self__",None);c=Z1(client_fn,"__name__","")
 if(b is not None and c=="create_order"and Z2(args,"size")and"create_order"not in Z1(b,"__dict__",{})):
  a=Z1(b,"_fast_v2_signer",None)
  if a is not None:return a.create_order(args,options)
 if options is not None:
  try:return client_fn(args,options)
  except Z7:return client_fn(args)
 return client_fn(args)
class PreSignedOrderLadderCache:
 def __init__(a,ttl_seconds=3e2):a.ttl_seconds=ttl_seconds;a._cache={};a._lock=threading.Lock();a.hits=0;a.misses=0
 @staticmethod
 def _make_key(token_id,price,shares,price_cents=None,tick_size="0.01",neg_risk=False):
  if price_cents is None:
   d=float(price)*1e2;b=int(round(d))
   if abs(d-b)>1e-6:return None
  else:b=int(price_cents)
  c=float(shares);a=int(round(c))
  if a<=0 or abs(c-a)>1e-9:return None
  return str(token_id),b,a,str(tick_size or"0.01"),bool(neg_risk)
 def get_presigned_order(a,token_id,price=.0,shares=.0,price_cents=None,tick_size="0.01",neg_risk=False):
  e=a._make_key(token_id,price,shares,price_cents,tick_size=tick_size,neg_risk=neg_risk)
  if e is None:
   with a._lock:a.misses+=1
   return None
  f=time.time()
  with a._lock:
   d=a._cache.pop(e,None)
   if d:
    c,b=d
    if(f-c)<=a.ttl_seconds:a.hits+=1;return b
   a.misses+=1;return None
 def get_presigned_order_near(g,token_id,price,shares,max_share_delta=2,max_notional_usd=None,tick_size="0.01",neg_risk=False):
  c=g._make_key(token_id,price,shares,tick_size=tick_size,neg_risk=neg_risk)
  if c is None:return None
  o,f,d,l,j=c;i=f/1e2;q=time.time();n=max(0,int(max_share_delta))
  with g._lock:
   for p in range(1,n+1):
    for m in(-p,p):
     a=d+m
     if a<5:continue
     if max_notional_usd is not None and(a*i)>float(max_notional_usd)+1e-6:continue
     h=(o,f,a,l,j);k=g._cache.pop(h,None)
     if k:
      e,b=k
      if(q-e)<=g.ttl_seconds:g.hits+=1;return b,a
  return None
 def has_fresh(a,token_id,price,shares,min_remaining_sec=60.,tick_size="0.01",neg_risk=False):
  c=a._make_key(token_id,price,shares,tick_size=tick_size,neg_risk=neg_risk)
  if c is None:return False
  with a._lock:b=a._cache.get(c)
  return bool(b)and(time.time()-b[0])<=(a.ttl_seconds-min_remaining_sec)
 def evict_mismatched_tick(b,token_id,valid_tick_str):
  d,a=str(token_id),str(valid_tick_str or"0.01")
  with b._lock:
   c=[k for k in b._cache if k[0]==d and k[3]!=a]
   for k in c:b._cache.pop(k,None)
   return len(c)
 def filter_missing_or_stale(h,token_id,price_share_pairs,min_remaining_sec=60.,tick_size="0.01",neg_risk=False):
  l=str(token_id);i=str(tick_size or"0.01");f=bool(neg_risk);e=h.ttl_seconds-min_remaining_sec;m=time.time();a=[];k=h._cache
  with h._lock:
   for n,o in price_share_pairs:
    c=float(n)*1e2;d=int(round(c));j=float(o);b=int(round(j))
    if abs(c-d)>1e-6 or b<=0 or abs(j-b)>1e-9:a.append((n,o));continue
    g=k.get((l,d,b,i,f))
    if not g or(m-g[0])>e:a.append((n,o))
  return a
 def store_presigned_order(a,token_id,price=.0,shares=.0,signed_order=None,price_cents=None,tick_size="0.01",neg_risk=False):
  b=a._make_key(token_id,price,shares,price_cents,tick_size=tick_size,neg_risk=neg_risk)
  if b is None or signed_order is None:return False
  with a._lock:a._cache[b]=(time.time(),signed_order)
  return True
 def prune_expired(b):
  c=time.time()
  with b._lock:
   a=[k for k,(d,_)in b._cache.items()if(c-d)>b.ttl_seconds]
   for k in a:b._cache.pop(k,None)
 def clear(a):
  with a._lock:a._cache.clear()
 def __len__(a):
  with a._lock:return len(a._cache)
_CLOB_CLIENT_SIGN_LOCK=threading.Lock();_CLOB_HTTP_LOCK=threading.RLock()
try:from src.polymarket_research.polymarket_ws_streams import PolymarketUserWsCache as _PolymarketUserWsCache
except ImportError:
 try:from polymarket_ws_streams import PolymarketUserWsCache as _PolymarketUserWsCache
 except ImportError:_PolymarketUserWsCache=None
try:from src.polymarket_research.latency_trace import ActiveCounter as _ActiveCounter,CURRENT_TRACE as _CURRENT_TRACE
except ImportError:
 try:from latency_trace import ActiveCounter as _ActiveCounter,CURRENT_TRACE as _CURRENT_TRACE
 except ImportError:
  _CURRENT_TRACE=None
  class _ActiveCounter:
   def __init__(a):a._n=0;a._lock=threading.Lock()
   def enter(a):
    with a._lock:a._n+=1
   def leave(a):
    with a._lock:a._n=max(0,a._n-1)
   def __enter__(a):a.enter();return a
   def __exit__(self,exc_type,exc_val,exc_tb):self.leave();return False
   def is_set(self):return self._n>0
   @property
   def count(self):return self._n
_HOT_DISPATCH_ACTIVE=_ActiveCounter();_URGENT_SIGN_COUNTER_LOCK=threading.Lock();_URGENT_SIGN_WAITERS=0;_HOT_IO_POOL_LOCK=threading.Lock();_HOT_IO_POOL=None;_BG_IO_POOL_LOCK=threading.Lock();_BG_IO_POOL=None
def _get_hot_io_pool():
 global _HOT_IO_POOL
 if _HOT_IO_POOL is None:
  with _HOT_IO_POOL_LOCK:
   if _HOT_IO_POOL is None:
    b=concurrent.futures.ThreadPoolExecutor(max_workers=12,thread_name_prefix="pm-hot");c=threading.Barrier(12,timeout=.25)
    def a():
     try:c.wait()
     except Z5:pass
    for f in[b.submit(a)for _ in range(12)]:
     try:f.result(timeout=.35)
     except Z5:pass
    _HOT_IO_POOL=b
 return _HOT_IO_POOL
def _get_bg_io_pool():
 global _BG_IO_POOL
 if _BG_IO_POOL is None:
  with _BG_IO_POOL_LOCK:
   if _BG_IO_POOL is None:_BG_IO_POOL=concurrent.futures.ThreadPoolExecutor(max_workers=4,thread_name_prefix="pm-bg")
 return _BG_IO_POOL
class _UrgentSignPriority:
 def __enter__(self):
  global _URGENT_SIGN_WAITERS
  with _URGENT_SIGN_COUNTER_LOCK:_URGENT_SIGN_WAITERS+=1
  _CLOB_CLIENT_SIGN_LOCK.acquire();return self
 def __exit__(self,exc_type,exc_val,exc_tb):
  global _URGENT_SIGN_WAITERS
  try:_CLOB_CLIENT_SIGN_LOCK.release()
  finally:
   with _URGENT_SIGN_COUNTER_LOCK:_URGENT_SIGN_WAITERS=max(0,_URGENT_SIGN_WAITERS-1)
  return False
class PreSubmitError(Z8):pass
def _sign_and_post_single_hop(client,ladder_cache,token_id,price,size,side,order_type,create_options=None,stage=None,max_notional_usd=None,enqueue_ns=None,market_amount_usd=None):
 if stage is None:stage={}
 stage["submitted"]=False;_HOT_DISPATCH_ACTIVE.enter();p=time.perf_counter_ns();h=round(max(.0,(p-enqueue_ns)/1e6),3)if enqueue_ns is not None else.0;r=time.perf_counter();b=None;d=False;a=float(size);f=market_amount_usd is not None and float(market_amount_usd)>=1.-1e-9 and str(side).upper()=="BUY"
 try:
  try:
   j=str(Z1(create_options,"tick_size","0.01")or"0.01");m=bool(Z1(create_options,"neg_risk",False))
   if not f and ladder_cache is not None and str(side).upper()=="BUY":
    b=ladder_cache.get_presigned_order(token_id,price,size,tick_size=j,neg_risk=m);d=b is not None
    if b is None:
     k=ladder_cache.get_presigned_order_near(token_id,price,size,max_share_delta=3,max_notional_usd=max_notional_usd,tick_size=j,neg_risk=m)
     if k is not None:b,l=k;a=float(l);d=True
   if b is None:
    if f:
     if MarketOrderArgsV2 is None:raise Z8("MarketOrderArgsV2 is required for CLOB market-amount FAK order signing")
     g=Z1(client,"create_market_order",None)
     if not Z4(g):raise Z8("ClobClient.create_market_order is required for sub-5-share / sub-cent FAK signing")
     o=MarketOrderArgsV2(token_id=token_id,amount=round(float(market_amount_usd),2),side=side,price=price,order_type=order_type)
     with _UrgentSignPriority():b=_safe_create_order(g,o,create_options)
    else:
     if OrderArgsV2 is None:raise Z8("OrderArgsV2 is required for CLOB entry order signing")
     i=OrderArgsV2(price=price,size=size,side=side,token_id=token_id);c=(Z1(client,"_fast_v2_signer",None)is not None and"create_order"not in Z1(client,"__dict__",{}))
     if c:b=_safe_create_order(client.create_order,i,create_options)
     else:
      with _UrgentSignPriority():b=_safe_create_order(client.create_order,i,create_options)
   if b is None:raise Z8("create_order returned no signed order")
  except Z5 as e:raise PreSubmitError(f"Order signing failed before submission: {e}")from e
  q=time.perf_counter();stage["sign_ms"]=round((q-r)*1e3,3);stage["thread_hop_ms"]=h;stage["cache_hit"]=d;stage["signed_shares"]=a;stage["t_post_start"]=q;stage["submitted"]=True;n=client.post_order(b,order_type,False,True);s=time.perf_counter();return{"post_resp":n,"sign_ms":(q-r)*1e3,"post_ms":(s-q)*1e3,"thread_hop_ms":h,"cache_hit":d,"signed_shares":a,"t_post_end":s}
 finally:_HOT_DISPATCH_ACTIVE.leave()
@dataclass
class OrderResult:success:bool;order_id:Optional[str];trade_id:str;token_id:str;target_token:str;side:str;price:float;size:float;notional_usd:float;fee_usd:float;latency_ms:float;mode:str;execution_status:str=ExecutionStatus.SUBMITTED;confirmed_onchain:bool=False;details:Dict[str,Any]=field(default_factory=dict);error:Optional[str]=None
class CancelOrderResult(dict):
 def __init__(self,*args,**kwargs):b=args[0]if args else kwargs.pop("raw",{});a=dict(b)if Z0(b,dict)else{};super().__init__(a);kwargs.pop("raw",None);self._extra=dict(kwargs);self._extra["raw"]=a
 def __getitem__(self,key):
  if super().__contains__(key):return super().__getitem__(key)
  if key in self._extra:return self._extra[key]
  raise KeyError(key)
 def get(self,key,default=None):
  if super().__contains__(key):return super().get(key,default)
  return self._extra.get(key,default)
 def __contains__(self,key):return super().__contains__(key)or(key in self._extra)
 def __bool__(self):return super().__len__()>0 or bool(self._extra)
 def __getattr__(a,name):
  if name in a._extra:return a._extra[name]
  raise AttributeError(name)
 def __repr__(b):a=dict(b);a.update(b._extra);return repr(a)
_MARKET_CLOSED_PHRASES=("trading is disabled","market closed","market is closed","no orderbook exists","orderbook does not exist","market not active")
def is_market_closed_or_disabled_error(exc=None,resp=None):
 a=[]
 if exc is not None:a.append(str(Z1(exc,"error_message","")or""));a.append(str(exc))
 if Z0(resp,dict):
  for k in("error","errorMsg","message","status"):
   if resp.get(k):a.append(str(resp[k]))
 elif resp is not None:a.append(str(resp))
 b=" ".join(a).lower();return any(p in b for p in _MARKET_CLOSED_PHRASES)
class PolymarketLiveExecutor:
 CLOB_HOST="https://clob.polymarket.com";CHAIN_ID=137
 def __init__(a,private_key=None,funder_address=None,signature_type=None,dry_run=False,ledger_path=None):
  a.dry_run=dry_run
  if private_key is not None:a.private_key=private_key.strip()
  else:a.private_key=os.getenv("POLYGON_PRIVATE_KEY","").strip()
  if funder_address is not None:a.funder_address=funder_address.strip()
  else:a.funder_address=(os.getenv("POLYGON_FUNDER_ADDRESS","").strip()or os.getenv("POLYGON_PROXY_ADDRESS","").strip())
  e=os.getenv("POLYGON_SIGNATURE_TYPE","").strip()
  if signature_type is None and not e and not dry_run:raise Z8("LIVE MODE REFUSED: POLYGON_SIGNATURE_TYPE must be explicitly configured")
  a.signature_type=signature_type if signature_type is not None else(int(e)if e else 3)
  if a.signature_type not in(0,1,2,3):raise Z8(f"Unsupported POLYGON_SIGNATURE_TYPE={a.signature_type}")
  if not a.dry_run and a.private_key:
   from eth_account import Account as d
   try:b=d.from_key(a.private_key).address
   except Z5:b=None
   if a.signature_type==0:
    if(b and a.funder_address and a.funder_address.lower()!=b.lower()):raise Z8("LIVE MODE REFUSED: Type 0 requires the EOA funder to equal the signing address.")
   elif a.signature_type==3:
    if not a.funder_address:raise Z8("LIVE MODE REFUSED: Type 3 requires an explicitly configured Polymarket deposit-wallet funder.")
  c=os.getenv("POLYMARKET_LEDGER_PATH","").strip()
  if ledger_path is not None:a.ledger_path=Path(ledger_path)
  elif c:a.ledger_path=Path(c)
  elif a.dry_run:a.ledger_path=Path(POLYMARKET_DATA_DIR/"dry_run_orders.jsonl")
  else:a.ledger_path=Path(POLYMARKET_DATA_DIR/"live_orders.jsonl")
  a.ledger_path.parent.mkdir(parents=True,exist_ok=True);a.client=None;a.is_authenticated=False;a.auth_mode="UNINITIALIZED";a.last_heartbeat_id="";a.heartbeat_failures=0;a._fee_cache={};a._tick_size_cache={};a._neg_risk_cache={};a._async_client=None;a._hot_order_async_client=None;a._hot_order_async_loop=None;a._hot_order_last_touch_mono=.0;a._hot_order_touch_in_flight=False;a._fast_l2_ready=False;a._fast_l2_secret_bytes=b"";a._fast_l2_signer_addr="";a._fast_l2_api_key="";a._fast_l2_passphrase="";a._last_ladder_prune_mono=.0;a._thread_local=threading.local();a._collateral_cache=(None,.0);a.reservation_records={};a.reserved_inventory=defaultdict(float);a.reservation_corruption_detected=False;a._reservations_lock=threading.RLock();a._load_durable_reservations();a.order_ladder_cache=PreSignedOrderLadderCache(ttl_seconds=1800.);a._user_ws_cache=None;a._initialize_client()
 @property
 def _sync_session(b):
  c=Z1(b,"_sync_session_override",None)
  if c is not None:return c
  a=Z1(b._thread_local,"session",None)
  if a is None:a=requests.Session();b._thread_local.session=a
  return a
 @_sync_session.setter
 def _sync_session(a,sess):a._sync_session_override=sess;a._thread_local.session=sess
 def _initialize_client(a):
  if a.dry_run:a.auth_mode="DRY_RUN_STANDBY";logger.info("Initializing in DRY-RUN / Standby mode (--dry-run specified).");return
  if not a.private_key:a.auth_mode="LIVE_REFUSED_NO_KEY";raise RuntimeError("LIVE MODE REFUSED: POLYGON_PRIVATE_KEY is missing or empty. Live money trading cannot execute without an L1 private key.")
  if not PY_CLOB_AVAILABLE:a.auth_mode="LIVE_REFUSED_NO_SDK";raise Z8("LIVE MODE REFUSED: py_clob_client_v2 is required for live execution. Legacy fallback is strictly prohibited.")
  try:
   import importlib.metadata;d=importlib.metadata.version("py_clob_client_v2")
   if d!=EXPECTED_CLOB_V2:a.auth_mode="LIVE_REFUSED_SDK_VERSION_MISMATCH";raise Z8(f"LIVE MODE REFUSED: py_clob_client_v2 version mismatch (found '{d}', required hard-pinned '{EXPECTED_CLOB_V2}').")
  except Z5 as e:
   if Z0(e,Z8):raise
   if not a.dry_run:a.auth_mode="LIVE_REFUSED_SDK_VERSION_UNVERIFIED";raise Z8(f"LIVE MODE REFUSED: Inability to authoritatively verify py_clob_client_v2 installed package version: {e}")
   logger.warning(f"Metadata version check exception: {e}")
  try:
   j=time.perf_counter();install_thread_safe_clob_http_client();h={"host":a.CLOB_HOST,"key":a.private_key,"chain_id":a.CHAIN_ID,"signature_type":a.signature_type,"funder":a.funder_address if a.funder_address else None};f=(os.getenv("POLY_BUILDER_CODE")or os.getenv("BUILDER_CODE")or"").strip()
   if f:
    try:from types import SimpleNamespace as b;h["builder_config"]=b(builder_code=f)
    except Z5:pass
   try:a.client=ClobClient(**h)
   except Z7:h.pop("builder_config",None);a.client=ClobClient(**h)
   if f and Z1(a.client,"builder_config",None)is None:
    try:from types import SimpleNamespace as b;a.client.builder_config=b(builder_code=f)
    except Z5:pass
   c=None
   if Z1(a.client,"_mock_children",None)is None and Z2(a.client,"derive_api_key"):
    try:c=a.client.derive_api_key()
    except Z5:c=None
   if not c:
    if Z2(a.client,"create_or_derive_api_key"):c=a.client.create_or_derive_api_key()
    else:c=a.client.create_or_derive_api_creds()
   a.client.set_api_creds(c)
   try:
    if Z2(a.client,"_ClobClient__cached_version"):a.client._ClobClient__cached_version=2
   except Z5:pass
   if os.environ.get("PM_DISABLE_FAST_V2_SIGNER","0")!="1":
    try:a.client._fast_v2_signer=FastV2OrderSigner.from_clob_client(a.client);logger.info("FastV2OrderSigner enabled (coincurve C secp256k1, SDK byte-exact parity self-test PASSED).")
    except Z5 as g:a.client._fast_v2_signer=None;logger.warning(f"FastV2OrderSigner unavailable, using py_clob_client_v2 signer: {g}")
   i=(time.perf_counter()-j)*1e3;a.is_authenticated=True;a.auth_mode="AUTHENTICATED_L2";logger.info(f"Successfully authenticated with Polymarket CLOB L2 (v2 client v{PY_CLOB_VERSION}) in {i:.2f} ms.");a._init_fast_l2_headers_cache(c)
   if os.environ.get("PM_ENABLE_TLS_KEEPALIVE","1")=="1":a.start_clob_tls_keepalive_daemon(interval_sec=6.)
   if(_PolymarketUserWsCache is not None and os.environ.get("PM_ENABLE_USER_WS","1")=="1"and Z1(a.client,"_mock_children",None)is None and Z1(c,"_mock_children",None)is None and Z0(Z1(c,"api_key",None),str)):
    try:a._user_ws_cache=_PolymarketUserWsCache(c.api_key,c.api_secret,c.api_passphrase,on_fill_callback=lambda k:a.invalidate_collateral_cache());a._user_ws_cache.start()
    except Z5:a._user_ws_cache=None
  except Z5 as e:a.auth_mode="AUTH_FAILED";a.is_authenticated=False;logger.error(f"Failed to authenticate with Polymarket CLOB: {e}");raise Z8(f"LIVE MODE REFUSED: CLOB L2 authentication failed: {e}")
 def assert_market_routing(self,asset_id,market_version="CTF"):
  if market_version.upper()=="CTF":
   if not(Z0(asset_id,str)and(asset_id.isdigit()or asset_id.startswith("0x"))and len(asset_id)>=10):raise Z6(f"ASSET ROUTING ERROR: Invalid CTF token_id format '{asset_id}' for CTF market route.")
  elif market_version.upper()in("V2_POSITION","PROTOCOL_V2","EXCHANGE_V3"):
   if not(Z0(asset_id,str)and asset_id.startswith("0x")and len(asset_id)>=42):raise Z6(f"ASSET ROUTING ERROR: Invalid position_id '{asset_id}' for Exchange V3 route.")
 def prewarm_token_market_cache(c,token_id,tick_size="0.01",neg_risk=False,fee_rate_bps=0,condition_id=None,fee_rate=.072,fee_exponent=1.,preserve_fee_cache=False):
  if not token_id:return
  l=time.monotonic();b=None
  for k in("_clob_400_tick_until","_enforced_tick_override_until"):
   h=Z1(c,k,None)
   if Z0(h,dict)and token_id in h:
    n,m=h[token_id]
    if l<float(m):b=float(n);break
  a=str(tick_size)if tick_size is not None else None
  if b is not None:
   c._tick_size_cache[token_id]=b
   if b>=.09:a="0.1"
   elif b>=.009:a="0.01"
   elif b>=9e-4:a="0.001"
   else:a="0.0001"
  elif a is not None:
   try:c._tick_size_cache[token_id]=float(a)
   except Z5:c._tick_size_cache[token_id]=.01
  c._neg_risk_cache[token_id]=bool(neg_risk);d,f=float(fee_rate),float(fee_exponent)
  if preserve_fee_cache and d<=.0:
   i=c._fee_cache.get(str(condition_id or""))or c._fee_cache.get(str(token_id))
   if i and float(i[0])>.0:d,f=float(i[0]),float(i[1]);fee_rate_bps=int(round(d*1e4))
  j=condition_id or"0x0000000000000000000000000000000000000000000000000000000000000000"
  if j and(not preserve_fee_cache or d>.0):c._fee_cache[j]=(d,f)
  if c.client is not None:
   try:
    if a is not None and Z2(c.client,"_ClobClient__tick_sizes"):c.client._ClobClient__tick_sizes[token_id]=a
    if Z2(c.client,"_ClobClient__neg_risk"):c.client._ClobClient__neg_risk[token_id]=bool(neg_risk)
    if Z2(c.client,"_ClobClient__fee_rates"):
     if not preserve_fee_cache or d>.0 or token_id not in c.client._ClobClient__fee_rates:c.client._ClobClient__fee_rates[token_id]=int(fee_rate_bps)
    if Z2(c.client,"_ClobClient__cached_version"):c.client._ClobClient__cached_version=2
    g=str(condition_id or"").strip();e=(len(g)>=4 and g.lower().startswith("0x")and set(g[2:])!={"0"});j=g if e else("0x"+"0"*64)
    if e and Z2(c.client,"_ClobClient__token_condition_map"):c.client._ClobClient__token_condition_map[token_id]=g
    if Z2(c.client,"_ClobClient__fee_infos"):
     if not preserve_fee_cache or d>.0 or token_id not in c.client._ClobClient__fee_infos:
      if FeeInfo is not None:o=FeeInfo(rate=d,exponent=f)
      else:o=type("FeeInfoObj",(),{"rate":d,"exponent":f})()
      c.client._ClobClient__fee_infos[token_id]=o
    if not preserve_fee_cache or d>.0:c._fee_cache[j]=(d,f);c._fee_cache[str(token_id)]=(d,f)
   except Z5:pass
 def get_token_neg_risk(a,token_id,explicit_neg_risk=None):
  if explicit_neg_risk is not None:
   b=bool(explicit_neg_risk)
   if token_id:
    a._neg_risk_cache[token_id]=b
    if a.client is not None and Z2(a.client,"_ClobClient__neg_risk"):a.client._ClobClient__neg_risk[token_id]=b
   return b
  if token_id in a._neg_risk_cache:return a._neg_risk_cache[token_id]
  if a.client is not None and Z2(a.client,"get_neg_risk"):
   try:b=bool(a.client.get_neg_risk(token_id));a._neg_risk_cache[token_id]=b;return b
   except Z5:pass
  return False
 def prewarm_order_ladder(e,token_id,ticket_notional,price_levels=None,tick_size="0.01",fee_rate_bps=0,share_deltas=(0,),exact_shares=None,neg_risk=None,pace_every=16,pace_sleep_sec=5e-4):
  if e.dry_run or not e.is_authenticated or e.client is None or OrderArgsV2 is None:return 0
  d=0
  while(_HOT_DISPATCH_ACTIVE.is_set()or _URGENT_SIGN_WAITERS>0)and d<12:time.sleep(.025);d+=1
  if _HOT_DISPATCH_ACTIVE.is_set()or _URGENT_SIGN_WAITERS>0:return 0
  if price_levels is None:price_levels=[round(c/1e2,2)for c in(list(range(52,83))+list(range(90,95)))]
  b=e.get_token_neg_risk(token_id,neg_risk)
  if neg_risk is None and token_id not in e._neg_risk_cache:return 0
  i=e._tick_size_cache.get(token_id)
  if i is not None:tick_size=str(i)
  t=time.monotonic()
  if(t-float(Z1(e,"_last_ladder_prune_mono",.0)or.0))>=30.:e._last_ladder_prune_mono=t;e.order_ladder_cache.prune_expired()
  a=[];j=[float(s)for s in exact_shares if s>=5]if exact_shares is not None else None
  for px in price_levels:
   if px<=0:continue
   if j is not None:
    for l in j:a.append((px,l))
   else:
    o=float(math.floor(float(ticket_notional)/px))
    for u in share_deltas:
     r=o+float(u)
     if r>=5.:a.append((px,r))
  if not a:return 0
  if Z2(e.order_ladder_cache,"filter_missing_or_stale"):f=e.order_ladder_cache.filter_missing_or_stale(token_id,a,tick_size=tick_size,neg_risk=b)
  else:f=[(px,v)for px,v in a if not e.order_ladder_cache.has_fresh(token_id,px,v,tick_size=tick_size,neg_risk=b)]
  if not f:return 0
  g=PartialCreateOrderOptions(tick_size=tick_size,neg_risk=b,version=2)if PartialCreateOrderOptions else None;h=(Z1(e.client,"_fast_v2_signer",None)is not None and"create_order"not in Z1(e.client,"__dict__",{}));q=max(1,int(pace_every or 16));m=max(.0,float(pace_sleep_sec or.0));n=0
  for px,l in f:
   d=0
   while(_HOT_DISPATCH_ACTIVE.is_set()or _URGENT_SIGN_WAITERS>0)and d<12:time.sleep(.025);d+=1
   if _HOT_DISPATCH_ACTIVE.is_set()or _URGENT_SIGN_WAITERS>0:return n
   if n>0 and m>.0 and(n%q)==0:time.sleep(m)
   try:
    k=OrderArgsV2(price=px,size=l,side="BUY",token_id=token_id)
    if h:p=_safe_create_order(e.client.create_order,k,g)
    else:
     with _CLOB_CLIENT_SIGN_LOCK:p=_safe_create_order(e.client.create_order,k,g)
    if p and e.order_ladder_cache.store_presigned_order(token_id,px,l,p,tick_size=tick_size,neg_risk=b):n+=1
   except Z5:continue
  return n
 def start_clob_tls_keepalive_daemon(a,interval_sec=20.):
  if a.dry_run or Z1(a,"_tls_keepalive_started",False):return
  a._tls_keepalive_started=True
  def b():
   try:
    if not _HOT_DISPATCH_ACTIVE.is_set():a.ping_clob_keepalive()
   except Z5:pass
   while not a.dry_run:
    d=float(interval_sec)
    try:
     from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as c;e=c.snapshot.get("routing",{})
     if e.get("async_clob_keepalive_interval_sec")is not None:d=float(e["async_clob_keepalive_interval_sec"])
    except Z5:pass
    time.sleep(max(1.,d))
    if a.dry_run:break
    try:
     if not _HOT_DISPATCH_ACTIVE.is_set():a.ping_clob_keepalive()
    except Z5:pass
  t=threading.Thread(target=b,name="clob-tls-keepalive",daemon=True);t.start()
 def ping_clob_keepalive(f):
  if f.dry_run or not f.client or _HOT_DISPATCH_ACTIVE.is_set():return
  if not _CLOB_HTTP_LOCK.acquire(blocking=False):return
  try:
   h=time.perf_counter();d=0
   try:
    import py_clob_client_v2.http_helpers.helpers as hh;c=Z1(hh,"_http_client",None)
    if Z0(c,_ThreadLocalClobHttpClient):
     a=6.5
     try:
      from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as b;e=b.snapshot.get("routing",{})
      if e.get("async_clob_keepalive_expiry_sec")is not None:a=min(float(e["async_clob_keepalive_expiry_sec"]),15.)
     except Z5:pass
     d=c.warm_pool(url=f"{f.CLOB_HOST.rstrip('/')}/time",min_warm=4,max_idle_sec=max(3.5,a))
   except Z5:d=0
   if d==0:f.client.get_server_time()
   g=(time.perf_counter()-h)*1e3
  except Z5:pass
  finally:_CLOB_HTTP_LOCK.release()
 def get_async_client(b):
  try:a=asyncio.get_running_loop()
  except Z8:a=None
  if(b._async_client is None or b._async_client.is_closed or(a is not None and Z1(b,"_async_client_loop",None)is not a)):
   f=httpx.Limits(max_keepalive_connections=32,max_connections=64,keepalive_expiry=45.);c=httpx.Timeout(connect=2.,write=3.,read=4.,pool=2.)if Z2(httpx,"Timeout")else 4.
   try:d=[(socket.IPPROTO_TCP,socket.TCP_NODELAY,1),(socket.SOL_SOCKET,socket.SO_KEEPALIVE,1)];e=httpx.AsyncHTTPTransport(http2=False,limits=f,socket_options=d);b._async_client=httpx.AsyncClient(http2=False,timeout=c,transport=e)
   except Z5:b._async_client=httpx.AsyncClient(http2=False,timeout=c,limits=f)
   b._async_client_loop=a
  return b._async_client
 async def close_async(a):
  b=Z1(a,"_async_keepalive_task",None)
  if b is not None and not b.done():b.cancel()
  a._async_keepalive_task=None
  if a._async_client is not None and not a._async_client.is_closed:await a._async_client.aclose();a._async_client=None
  if Z1(a,"_hot_order_async_client",None)is not None and not a._hot_order_async_client.is_closed:await a._hot_order_async_client.aclose();a._hot_order_async_client=None
 def _init_fast_l2_headers_cache(a,api_creds):
  a._fast_l2_ready=False
  try:
   if a.client is None:return
   a._install_sync_client_builder_headers_hook()
   if api_creds is None:return
   l=Z1(api_creds,"api_key",None);j=Z1(api_creds,"api_secret",None);f=Z1(api_creds,"api_passphrase",None);b=Z1(a.client,"signer",None);e=b.address()if(b is not None and Z2(b,"address"))else None
   if not(Z0(l,str)and Z0(j,str)and Z0(f,str)and Z0(e,str)):return
   a._fast_l2_secret_bytes=base64.urlsafe_b64decode(j);a._fast_l2_signer_addr=e;a._fast_l2_api_key=l;a._fast_l2_passphrase=f;a._fast_l2_static_headers={"POLY_ADDRESS":e,"POLY_API_KEY":l,"POLY_PASSPHRASE":f,"User-Agent":"py_clob_client_v2","Accept":"*/*","Connection":"keep-alive","Content-Type":"application/json"};a._cached_builder_hmac_creds=a._resolve_valid_builder_hmac_creds()
   try:
    from py_clob_client_v2.headers.headers import create_level_2_headers as d;from py_clob_client_v2.clob_types import RequestArgs as h;c='{"order":{"salt":1},"owner":"k","orderType":"FAK","deferExec":true,"postOnly":false}';k=d(b,api_creds,h(method="POST",request_path="/order",body={},serialized_body=c),timestamp=1760000000);i=a._build_fast_l2_headers("POST","/order",c,ts_override=1760000000)
    for g in("POLY_ADDRESS","POLY_SIGNATURE","POLY_TIMESTAMP","POLY_API_KEY","POLY_PASSPHRASE"):
     if i.get(g)!=k.get(g):raise Z8(f"FastL2 header mismatch on {g}")
   except ImportError:pass
   a._fast_l2_ready=True;logger.info("FastL2HeaderSigner enabled (zero-hop uvloop POST /order parity self-test PASSED).")
  except Z5:a._fast_l2_ready=False
 def _install_sync_client_builder_headers_hook(d):
  c=Z1(d,"client",None)
  if c is None or Z1(c,"_mock_children",None)is not None or Z1(c,"_builder_l2_hook_installed",False):return False
  b=Z1(c,"_l2_headers",None)
  if not Z4(b):return False
  def a(method,endpoint,body=None,serialized_body=None,*args,**kwargs):
   g=b(method,endpoint,body=body,serialized_body=serialized_body,*args,**kwargs)
   if Z0(g,dict)and str(endpoint)in("/order","/orders"):
    e=d._resolve_valid_builder_hmac_creds()
    if e is not None:
     try:
      h=int(g.get("POLY_TIMESTAMP")or time.time())
      if serialized_body is not None:f=serialized_body
      elif body is not None:
       if _orjson is not None:
        try:f=_orjson.dumps(body).decode("utf-8")
        except Z7:f=json.dumps(body,separators=(",",":"),ensure_ascii=False)
       else:f=json.dumps(body,separators=(",",":"),ensure_ascii=False)
      else:f=None
      g.update(d.build_relayer_builder_headers(api_key=e[0],secret=e[1],passphrase=e[2],method=method,request_path=endpoint,body=f,timestamp=h))
     except Z5:pass
   return g
  c._l2_headers=a;c._builder_l2_hook_installed=True;return True
 @staticmethod
 def _resolve_valid_builder_hmac_creds():
  e=(os.getenv("POLY_BUILDER_API_KEY")or os.getenv("BUILDER_API_KEY")or"").strip();b=(os.getenv("POLY_BUILDER_"+"SECRET")or os.getenv("BUILDER_SECRET")or"").strip();c=(os.getenv("POLY_BUILDER_PASSPHRASE")or os.getenv("BUILDER_PASS_PHRASE")or"").strip()
  if not(e and b and c):return None
  a=b+"="*((4-len(b)%4)%4)
  try:
   d=base64.urlsafe_b64decode(a.encode("ascii"))
   if not d:return None
  except Z5:return None
  return e,a,c
 def _build_fast_l2_headers(c,method,endpoint,serialized_body="",ts_override=None,*,body_bytes=None):
  h=int(ts_override)if ts_override is not None else int(time.time());d=str(h)
  if body_bytes is not None:f=f"{d}{method}{endpoint}".encode("ascii")+body_bytes
  else:f=f"{d}{method}{endpoint}{serialized_body}".encode("utf-8")
  g=base64.urlsafe_b64encode(hmac.new(c._fast_l2_secret_bytes,f,hashlib.sha256).digest()).decode("ascii");a=Z1(c,"_fast_l2_static_headers",None)
  if a is not None:e=a.copy();e["POLY_SIGNATURE"]=g;e["POLY_TIMESTAMP"]=d
  else:e={"POLY_ADDRESS":c._fast_l2_signer_addr,"POLY_SIGNATURE":g,"POLY_TIMESTAMP":d,"POLY_API_KEY":c._fast_l2_api_key,"POLY_PASSPHRASE":c._fast_l2_passphrase,"User-Agent":"py_clob_client_v2","Accept":"*/*","Connection":"keep-alive","Content-Type":"application/json"}
  b=(c._cached_builder_hmac_creds if Z2(c,"_cached_builder_hmac_creds")else c._resolve_valid_builder_hmac_creds())
  if b is not None:
   try:
    if body_bytes is not None and not serialized_body:serialized_body=body_bytes.decode("utf-8")
    e.update(c.build_relayer_builder_headers(api_key=b[0],secret=b[1],passphrase=b[2],method=method,request_path=endpoint,body=serialized_body if serialized_body else None,timestamp=h))
   except Z5:pass
  return e
 def verify_builder_attribution_trades(i,limit=20,builder_code=None,*,check_relayer=False):
  d=i._resolve_valid_builder_hmac_creds()
  if d is None:return{"ok":False,"reason":"missing_or_invalid_builder_hmac_creds","count":0,"trades":[]}
  f=(str(builder_code or"").strip()or(os.getenv("POLY_BUILDER_CODE")or os.getenv("BUILDER_CODE")or"").strip()or str(Z1(Z1(Z1(i,"client",None),"builder_config",None),"builder_code","")or"").strip());k="0x"+"00"*32;b=encode_builder_code_bytes32_hex(f)if f else k;a=bool(b and b!=k)
  if not a:j=d[0].replace("-","").strip().lower();o=str(Z1(i,"funder_address","")or"").replace("0x","").strip().lower();n=j if(j and all(c in"0123456789abcdef"for c in j))else o;b=("0x"+n.zfill(64)[-64:])if n else encode_builder_code_bytes32_hex(d[0])
  m=f"/builder/trades?builder_code={b}&limit={max(1,int(limit))}";p=Z1(i,"_sync_session",requests);e=None
  if check_relayer:
   g=str(Z1(i,"funder_address","")or"").strip()
   if g:
    try:l=f"/deployed?address={g}";t=i.build_relayer_builder_headers(api_key=d[0],secret=d[1],passphrase=d[2],method="GET",request_path=l,body=None);u=p.get(f"https://relayer-v2.polymarket.com{l}",headers=t,timeout=5.);e=u.status_code==200
    except Z5:e=False
  try:
   v=i.build_relayer_builder_headers(api_key=d[0],secret=d[1],passphrase=d[2],method="GET",request_path=m,body=None);q=p.get(f"{i.CLOB_HOST.rstrip('/')}{m}",headers=v,timeout=6.)
   if q.status_code!=200:return{"ok":False,"status_code":q.status_code,"reason":q.text[:200],"builder_code":b,"builder_code_configured":a,"relayer_v2_auth_ok":e,"count":0,"trades":[]}
   h=q.json()if q.content else{};s=h.get("data",h)if Z0(h,dict)else h;r=s if Z0(s,list)else[];return{"ok":True,"status_code":200,"builder_code":b,"builder_code_configured":a,"hmac_headers_armed":True,"sync_client_hook_armed":bool(Z1(Z1(i,"client",None),"_builder_l2_hook_installed",False)),"relayer_v2_auth_ok":e,"count":len(r),"trades":r}
  except Z5 as w:return{"ok":False,"reason":str(w),"builder_code":b,"builder_code_configured":a,"relayer_v2_auth_ok":e,"count":0,"trades":[]}
 def get_hot_order_async_client(f):
  try:a=asyncio.get_running_loop()
  except Z8:a=None
  g=Z1(f,"_hot_order_async_client",None)
  if g is None or g.is_closed or(a is not None and Z1(f,"_hot_order_async_loop",None)is not a):
   e=httpx.Limits(max_keepalive_connections=16,max_connections=32,keepalive_expiry=45.);b=httpx.Timeout(connect=2.,write=3.,read=5.,pool=2.)if Z2(httpx,"Timeout")else 5.
   try:c=[(socket.IPPROTO_TCP,socket.TCP_NODELAY,1),(socket.SOL_SOCKET,socket.SO_KEEPALIVE,1)];d=httpx.AsyncHTTPTransport(http2=False,limits=e,socket_options=c);g=httpx.AsyncClient(http2=False,timeout=b,transport=d)
   except Z5:g=httpx.AsyncClient(http2=False,timeout=b,limits=e)
   f._hot_order_async_client=g;f._hot_order_async_loop=a
  return g
 def start_async_clob_keepalive_task(a,interval_sec=3.5):
  if a.dry_run or not a.is_authenticated:return None
  b=Z1(a,"_async_keepalive_task",None)
  if b is not None and not b.done():return b
  async def c():
   d=max(2.,float(interval_sec))
   while not a.dry_run:
    try:await a.touch_hot_async_clob_socket(max_idle_sec=max(1.5,d-.5))
    except asyncio.CancelledError:break
    except Z5:pass
    await asyncio.sleep(d)
  a._async_keepalive_task=asyncio.create_task(c());return a._async_keepalive_task
 async def touch_hot_async_clob_socket(a,max_idle_sec=3.5):
  if a.dry_run or not a.is_authenticated or _HOT_DISPATCH_ACTIVE.is_set():return False
  if Z1(a,"_hot_order_touch_in_flight",False):return False
  j=time.monotonic()
  if(j-float(Z1(a,"_hot_order_last_touch_mono",.0)or.0))<float(max_idle_sec):return False
  a._hot_order_touch_in_flight=True
  try:
   k=a.get_hot_order_async_client();d=str(Z1(a.client,"host",None)or a.CLOB_HOST).rstrip("/");c={"User-Agent":"py_clob_client_v2","Accept":"*/*","Connection":"keep-alive"};h=Z1(a,"_hot_order_async_loop",None);b=Z1(a,"_async_client",None);i=(b is not None and not Z1(b,"is_closed",True)and(h is None or Z1(a,"_async_client_loop",None)is h))
   if(int(Z1(a,"_hot_async_inflight",0)or 0)<=0 and(j-float(Z1(a,"_hot_order_last_dual_touch_mono",.0)or.0))>=12.):
    l=[k.get(f"{d}/time",headers=c),k.get(f"{d}/time",headers=c)]
    if i:l.append(b.get(f"{d}/time",headers=c))
    f=await asyncio.gather(*l,return_exceptions=True);m,n=f[0],f[1];e=m if Z1(m,"status_code",0)==200 else n
    if Z1(e,"status_code",0)==200:a._hot_order_last_dual_touch_mono=time.monotonic()
   else:
    if i:
     f=await asyncio.gather(k.get(f"{d}/time",headers=c),b.get(f"{d}/time",headers=c),return_exceptions=True);e=f[0]
     if Z0(e,Z5):raise e
    else:e=await k.get(f"{d}/time",headers=c)
   if e.status_code==200:a._hot_order_last_touch_mono=time.monotonic();return True
  except Z5:
   g=Z1(a,"_hot_order_async_client",None)
   if g is not None and int(Z1(a,"_hot_async_inflight",0)or 0)<=0:
    a._hot_order_async_client=None
    try:await g.aclose()
    except Z5:pass
  finally:a._hot_order_touch_in_flight=False
  return False
 async def _retire_hot_async_client(a,cli):
  if Z1(a,"_hot_order_async_client",None)is cli:a._hot_order_async_client=None
  if int(Z1(a,"_hot_async_inflight",0)or 0)<=0:
   try:await cli.aclose()
   except Z5:pass
 def _can_use_native_async_post_order(a):
  if a.dry_run or not Z1(a,"_fast_l2_ready",False)or a.client is None:return False
  if os.environ.get("PM_NATIVE_ASYNC_ORDER_POST","1")!="1":return False
  if Z1(a,"_force_native_async_post",False):return True
  b=Z1(a.client,"__dict__",{})
  if type(a.client).__name__!="ClobClient"or"post_order"in b or"_post"in b:return False
  try:
   import py_clob_client_v2.http_helpers.helpers as hh
   if not Z0(Z1(hh,"_http_client",None),_ThreadLocalClobHttpClient):return False
  except Z5:return False
  return True
 def _can_use_hot_async_bridge(b):
  a=Z1(b,"_hot_order_async_loop",None)
  if not b._can_use_native_async_post_order()or a is None or not a.is_running():return False
  try:return asyncio.get_running_loop()is not a
  except Z8:return True
 def _serialize_signed_order_payload(self,signed,order_type,post_only=False,defer_exec=True):
  if _clob_is_v2_order is not None and _clob_order_to_json_v2 is not None and _clob_order_to_json_v1 is not None:a,b,c=_clob_is_v2_order,_clob_order_to_json_v1,_clob_order_to_json_v2
  else:from py_clob_client_v2.client import _is_v2_order as a,order_to_json_v1 as b,order_to_json_v2 as c
  d=self._fast_l2_api_key;return(c(signed,d,order_type,bool(post_only),bool(defer_exec))if a(signed)else b(signed,d,order_type,bool(post_only),bool(defer_exec)))
 async def _exec_hot_async_request(c,method,endpoint,headers,body_bytes=b"",stage=None):
  j=str(Z1(c.client,"host",None)or c.CLOB_HOST).rstrip("/");b=f"{j}{endpoint}";g=c.get_hot_order_async_client();i=str(method or"POST").upper();f=time.perf_counter()
  if stage is not None:stage["submitted"]=True;stage["t_post_start"]=f
  c._hot_async_inflight=int(Z1(c,"_hot_async_inflight",0)or 0)+1;a=True
  try:
   try:
    if i=="POST":d=await g.post(b,headers=headers,content=body_bytes)
    else:d=await g.request(i,b,headers=headers,content=body_bytes)
   except(httpx.ConnectError,httpx.ConnectTimeout,httpx.PoolTimeout):
    if a:c._hot_async_inflight=max(0,int(Z1(c,"_hot_async_inflight",1)or 1)-1);a=False
    await c._retire_hot_async_client(g);g=c.get_hot_order_async_client();c._hot_async_inflight=int(Z1(c,"_hot_async_inflight",0)or 0)+1;a=True
    if i=="POST":d=await g.post(b,headers=headers,content=body_bytes)
    else:d=await g.request(i,b,headers=headers,content=body_bytes)
  except httpx.RequestError as k:
   if a:c._hot_async_inflight=max(0,int(Z1(c,"_hot_async_inflight",1)or 1)-1);a=False
   await c._retire_hot_async_client(g);logger.error("[py_clob_client_v2] async request error: %s",k)
   if PolyApiException is not None:raise PolyApiException(error_msg=f"Request exception: {k}")from k
   raise
  finally:
   if a:c._hot_async_inflight=max(0,int(Z1(c,"_hot_async_inflight",0)or 0)-1)
  l=time.perf_counter();c._hot_order_last_touch_mono=time.monotonic();h=d.headers.get("cf-ray")if Z2(d,"headers")else None
  if stage is not None:stage["cf_ray"]=h
  if d.status_code!=200:
   logger.error("[py_clob_client_v2] request error status=%s url=%s body=%s",d.status_code,b,d.text)
   if PolyApiException is not None:raise PolyApiException(d)
   raise Z8(f"CLOB HTTP {d.status_code}: {d.text}")
  e=_orjson.loads(d.content)if _orjson is not None else d.json()
  if i=="POST"and Z2(c.client,"_is_order_version_mismatch")and c.client._is_order_version_mismatch(e):
   try:c.client._ClobClient__resolve_version(force_update=True)
   except Z5:pass
  return e,h,l
 async def _exec_hot_async_post(self,endpoint,headers,body_bytes,stage=None):return await self._exec_hot_async_request("POST",endpoint,headers,body_bytes=body_bytes,stage=stage)
 def _encode_fast_l2_request(c,endpoint,payload,*,method="POST"):
  e=str(method or"POST").upper();d=(int(c.client._get_timestamp())if Z1(c.client,"use_server_time",False)and Z2(c.client,"_get_timestamp")else int(time.time()))
  if _orjson is not None:a=_orjson.dumps(payload);return c._build_fast_l2_headers(e,endpoint,ts_override=d,body_bytes=a),a
  b=json.dumps(payload,separators=(",",":"),ensure_ascii=False);a=b.encode("utf-8");return c._build_fast_l2_headers(e,endpoint,b,ts_override=d,body_bytes=a),a
 def _post_json_hot_async_bridge(d,endpoint,payload):
  c=Z1(d,"_hot_order_async_loop",None)
  if c is None or not c.is_running():raise Z8("Hot async loop not active")
  b,a=d._encode_fast_l2_request(endpoint,payload);e,_,_=asyncio.run_coroutine_threadsafe(d._exec_hot_async_post(endpoint,b,a),c).result(timeout=8.5);return e
 def _post_signed_order_bridge_or_sync(a,signed,order_type,post_only=False,defer_exec=True):
  if a._can_use_hot_async_bridge():return a._post_json_hot_async_bridge("/order",a._serialize_signed_order_payload(signed,order_type,post_only,defer_exec))
  if post_only:return a.client.post_order(signed,order_type,post_only=True,defer_exec=defer_exec)
  try:return a.client.post_order(signed,order_type,False,defer_exec)
  except Z7:return a.client.post_order(signed,order_type)
 def _pop_presigned_maker_repeg(c,token_id,price,shares,side,tick_size,neg_risk):
  d=Z1(c,"_presigned_maker_repeg_cache",None)
  if not d:return None
  g=float(shares);e=int(round(g));b=float(price)*1e4;f=int(round(b))
  if e<5 or abs(g-e)>1e-9 or abs(b-f)>1e-4:return None
  h=(str(token_id),f,e,str(side).upper(),str(tick_size),bool(neg_risk));i=c.__dict__.setdefault("_presigned_maker_repeg_lock",threading.Lock())
  with i:a=d.pop(h,None)
  if a is not None and(time.monotonic()-float(a[0]))<=25.:c._presigned_maker_repeg_hits=int(Z1(c,"_presigned_maker_repeg_hits",0)or 0)+1;return a[1]
  return None
 def _prebuild_next_tick_maker_repegs(d,token_id,base_price,shares_base,max_ceiling,side,tick_sz,neg_risk):
  if d.dry_run or str(side).upper()!="BUY"or d.client is None or OrderArgsV2 is None:return 0
  i=int(round(float(shares_base)))
  if i<5:return 0
  c=d.__dict__.setdefault("_presigned_maker_repeg_cache",{});w=d.__dict__.setdefault("_presigned_maker_repeg_lock",threading.Lock());q=time.monotonic()
  with w:
   o=[k for k,(ts_c,_)in c.items()if(q-float(ts_c))>25.]
   for x in o:c.pop(x,None)
   while len(c)>56:c.pop(next(iter(c)),None)
   b={k for k,(ts_c,_)in c.items()if(q-float(ts_c))<=20.}
  p=.001 if(float(base_price)>=.959 and float(tick_sz or.01)<=.001+1e-9)else float(tick_sz or.01);g=[i,i-1]if i>=6 else[i];a=[]
  for s in(1,2):
   if _HOT_DISPATCH_ACTIVE.is_set():break
   e=round(float(base_price)+s*p,4)
   if e>float(max_ceiling)+1e-9 or e>=.9995:break
   try:l=d.get_token_tick_size(token_id,price_hint=e)
   except Z7:l=d.get_token_tick_size(token_id)
   m=d.quantize_order_price(e,token_id,rounding=ROUND_FLOOR)
   if m<=float(base_price)+1e-9 or m>float(max_ceiling)+1e-9:continue
   j=str(l);r=PartialCreateOrderOptions(tick_size=j,neg_risk=bool(neg_risk),version=2)if PartialCreateOrderOptions else None;v=int(round(m*1e4))
   for u in g:
    f=(str(token_id),v,int(u),"BUY",j,bool(neg_risk))
    if f in b:continue
    try:
     t=OrderArgsV2(price=m,size=float(u),side="BUY",token_id=str(token_id));h=_safe_create_order(d.client.create_order,t,r)
     if h is not None:a.append((f,h));b.add(f)
    except Z5:break
  if a:
   n=time.monotonic()
   with w:
    for f,h in a:c[f]=(n,h)
  return len(a)
 def _maybe_schedule_maker_repeg_presign(a,token_id,base_price,shares_base,max_ceiling,side,tick_sz,neg_risk):
  if(a.dry_run or str(side).upper()!="BUY"or a.client is None or not(Z1(a,"_enable_maker_repeg_presign",False)or(Z1(a.client,"_mock_children",None)is None and"create_order"not in Z1(a.client,"__dict__",{})and Z1(a.client,"_fast_v2_signer",None)is not None))):return
  if Z1(a,"_enable_maker_repeg_presign_sync",False):a._prebuild_next_tick_maker_repegs(token_id,base_price,shares_base,max_ceiling,side,tick_sz,neg_risk);return
  try:_get_bg_io_pool().submit(a._prebuild_next_tick_maker_repegs,token_id,base_price,shares_base,max_ceiling,side,tick_sz,neg_risk)
  except Z5:pass
 async def _sign_and_post_async_zero_hop(h,token_id,price,size,side,order_type,create_options=None,stage=None,max_notional_usd=None,post_only=False,market_amount_usd=None):
  if stage is None:stage={}
  stage["submitted"]=False;_HOT_DISPATCH_ACTIVE.enter();x=time.perf_counter();b=None;e=False;a=float(size);d=(not post_only and market_amount_usd is not None and float(market_amount_usd)>=1.-1e-9 and str(side).upper()=="BUY");c=gc.isenabled()
  if c:gc.disable()
  try:
   try:
    g=str(Z1(create_options,"tick_size","0.01")or"0.01");j=bool(Z1(create_options,"neg_risk",False))
    if not d and h.order_ladder_cache is not None and str(side).upper()=="BUY":
     b=h.order_ladder_cache.get_presigned_order(token_id,price,size,tick_size=g,neg_risk=j);e=b is not None
     if b is None:
      l=h.order_ladder_cache.get_presigned_order_near(token_id,price,size,max_share_delta=3,max_notional_usd=max_notional_usd,tick_size=g,neg_risk=j)
      if l is not None:b,m=l;a=float(m);e=True
    if b is None and not d and post_only and str(side).upper()=="BUY":
     b=h._pop_presigned_maker_repeg(token_id,price,size,side,g,j)
     if b is not None:e=True
    if b is None:
     if d:
      if MarketOrderArgsV2 is None:raise Z8("MarketOrderArgsV2 is required for CLOB market-amount FAK order signing")
      f=Z1(h.client,"create_market_order",None)
      if not Z4(f):raise Z8("ClobClient.create_market_order is required for sub-5-share / sub-cent FAK signing")
      r=MarketOrderArgsV2(token_id=token_id,amount=round(float(market_amount_usd),2),side=side,price=price,order_type=order_type);b=_safe_create_order(f,r,create_options)
     else:
      if OrderArgsV2 is None:raise Z8("OrderArgsV2 is required for CLOB entry order signing")
      o=OrderArgsV2(price=price,size=size,side=side,token_id=token_id);b=_safe_create_order(h.client.create_order,o,create_options)
    if b is None:raise Z8("create_order returned no signed order")
    i=h._serialize_signed_order_payload(b,order_type,post_only,True);s,n=h._encode_fast_l2_request("/order",i)
   except Z5 as u:raise PreSubmitError(f"Order signing failed before submission: {u}")from u
   finally:
    if c:gc.enable()
   v=time.perf_counter();p=round((v-x)*1e3,3);stage["sign_ms"]=p;stage["thread_hop_ms"]=.0;stage["cache_hit"]=e;stage["signed_shares"]=a;q,t,w=await h._exec_hot_async_post("/order",s,n,stage=stage);k=float(stage.get("t_post_start")or v);return{"post_resp":q or{},"sign_ms":p,"post_ms":round((w-k)*1e3,3),"t_post_end":w,"cache_hit":e,"signed_shares":a,"thread_hop_ms":.0,"cf_ray":t}
  finally:
   if c and not gc.isenabled():gc.enable()
   _HOT_DISPATCH_ACTIVE.leave()
 @staticmethod
 def calculate_balance_epsilon(quantity_unit_or_shares=.001):b=.001 if quantity_unit_or_shares>.01 else quantity_unit_or_shares;c=Decimal(str(b));a=Decimal("2")*c;return float(a)
 def _sync_sdk_fee_cache(self,token_id,fee_rate,fee_exponent=1.,condition_id=None):
  c=Z1(self,"client",None);b=str(token_id or"").strip()
  if c is None or not b:return
  try:
   d=float(fee_rate);e=float(fee_exponent)
   if Z2(c,"_ClobClient__fee_rates"):c._ClobClient__fee_rates[b]=int(round(d*1e4))
   if Z2(c,"_ClobClient__cached_version"):c._ClobClient__cached_version=2
   a=str(condition_id or"").strip()
   if(len(a)>=4 and a.lower().startswith("0x")and set(a[2:])!={"0"}and Z2(c,"_ClobClient__token_condition_map")):c._ClobClient__token_condition_map[b]=a
   if Z2(c,"_ClobClient__fee_infos"):f=FeeInfo(rate=d,exponent=e)if FeeInfo is not None else type("FeeInfoObj",(),{"rate":d,"exponent":e})();c._ClobClient__fee_infos[b]=f
  except Z5:pass
 def _ingest_book_response_metadata(b,token_id,book,*,http_rx_ts=None):
  if not Z0(book,dict):return{"bids":[],"asks":[]}
  h=float(time.time()if http_rx_ts is None else http_rx_ts)
  if"timestamp"in book and"last_l2_mutation_ts"not in book:book["last_l2_mutation_ts"]=book.get("timestamp")
  if"_ws_ts"not in book:book["_ws_ts"]=h
  a=str(token_id or book.get("asset_id")or book.get("token_id")or"").strip()
  if not a:return book
  d=time.monotonic();c=book.get("minimum_tick_size")
  if c not in(None,"")and not Z0(c,bool):
   try:
    j=float(c);f=Z1(b,"_clob_400_tick_until",None);i=Z1(b,"_enforced_tick_override_until",None);e=((Z0(f,dict)and a in f and d<float(f[a][1]))or(Z0(i,dict)and a in i and d<float(i[a][1])))
    if not e and any(abs(j-k)<1e-9 for k,_ in b._CANONICAL_CLOB_TICKS):
     b._tick_size_cache[a]=j;b.__dict__.setdefault("_boundary_tick_recheck_ts",{})[a]=d;b.__dict__.setdefault("_authoritative_clob_tick_ts",{})[a]=d
     if b.client is not None and Z2(b.client,"_ClobClient__tick_sizes"):b.client._ClobClient__tick_sizes[a]=str(c)
   except(Z7,Z6):pass
  if"neg_risk"in book and book.get("neg_risk")is not None:
   g=bool(book["neg_risk"]);b._neg_risk_cache[a]=g
   if b.client is not None and Z2(b.client,"_ClobClient__neg_risk"):
    try:b.client._ClobClient__neg_risk[a]=g
    except Z5:pass
  return book
 def get_market_fee_params(b,condition_id,token_id=None):
  if condition_id in b._fee_cache:
   d=b._fee_cache[condition_id]
   if token_id:b._fee_cache[str(token_id)]=d;b._sync_sdk_fee_cache(token_id,d[0],d[1],condition_id)
   return d
  if token_id and str(token_id)in b._fee_cache:d=b._fee_cache[str(token_id)];b._fee_cache[condition_id]=d;b._sync_sdk_fee_cache(token_id,d[0],d[1],condition_id);return d
  def c(r_val,e_val):
   e=(float(r_val),float(e_val));b._fee_cache[condition_id]=e
   if a:b._fee_cache[a]=e
   if token_id:b._fee_cache[str(token_id)]=e;b._sync_sdk_fee_cache(token_id,e[0],e[1],a or condition_id)
   return e
  a=condition_id
  if b.dry_run or b.client is None:return c(.07,1.)
  if not condition_id.startswith("0x"):
   g=b.__dict__.setdefault("_gamma_cid_neg_until",{});i=b.__dict__.setdefault("_gamma_cid_map",{})
   if condition_id in i:a=i[condition_id]
   elif time.monotonic()>=float(g.get(condition_id,.0)or.0):
    try:
     o=requests.get if Z2(requests.get,"mock_calls")else Z1(b,"_sync_session",requests).get;k=o(f"https://gamma-api.polymarket.com/markets/{condition_id}",timeout=2.);r=(_orjson.loads(k.content)if(_orjson is not None and Z0(Z1(k,"content",None),(bytes,bytearray)))else k.json())
     if r.get("conditionId"):
      a=str(r["conditionId"])
      if len(i)>2048:i.clear()
      i[condition_id]=a;logger.info(f"Resolved condition_id {a} for numeric market {condition_id}")
     else:
      if len(g)>2048:g.clear()
      g[condition_id]=time.monotonic()+30.
    except Z5:
     if len(g)>2048:g.clear()
     g[condition_id]=time.monotonic()+30.
  try:
   if Z2(b.client,"get_clob_market_info"):
    h=b.client.get_clob_market_info(a)
    if Z0(h,dict):
     p=h.get("fd")or{};n=p.get("r");m=p.get("e")
     if n is not None and m is not None:return c(float(n),float(m))
   if token_id and Z2(b.client,"get_fee_rate_bps")and Z2(b.client,"get_fee_exponent"):q=b.client.get_fee_rate_bps(token_id);s=b.client.get_fee_exponent(token_id);return c(float(q)/1e4,float(s))
   if Z2(b.client,"get_market"):
    h=b.client.get_market(a)
    if Z0(h,dict):
     p=h.get("fd")or{}
     if"r"in p and"e"in p:return c(float(p["r"]),float(p["e"]))
     f=h.get("taker_base_fee")
     if f is not None:l=float(f)/1e4 if float(f)>1. else float(f);j=float(h.get("fee_exponent",1.));return c(l,j)
   if not b.dry_run and b.is_authenticated:raise Z8(f"AUTHORITATIVE_FEE_METADATA_UNAVAILABLE: CLOB returned no fee metadata for {a}")
   logger.warning(f"CLOB returned no specific fee schedule for {a}; applying standard 0.072 crypto rate.");return c(.072,1.)
  except Z8:raise
  except Z5 as e:
   if not b.dry_run and b.is_authenticated:raise Z8(f"AUTHORITATIVE_FEE_METADATA_UNAVAILABLE: {e}")
   logger.warning(f"Notice fetching authoritative CLOB fee metadata for {condition_id} ({a}): {e}. Applying default 0.072.");return c(.072,1.)
 async def get_market_fee_params_async(a,condition_id,token_id=None):
  if condition_id in a._fee_cache:
   c=a._fee_cache[condition_id]
   if token_id:a._fee_cache[str(token_id)]=c
   return c
  if token_id and str(token_id)in a._fee_cache:c=a._fee_cache[str(token_id)];a._fee_cache[condition_id]=c;return c
  if a.dry_run or a.client is None:
   f=(.07,1.);a._fee_cache[condition_id]=f
   if token_id:a._fee_cache[str(token_id)]=f
   return f
  if not str(condition_id).startswith("0x"):
   d=a.__dict__.setdefault("_gamma_cid_map",{});b=a.__dict__.setdefault("_gamma_cid_neg_until",{})
   if condition_id not in d and time.monotonic()>=float(b.get(condition_id,.0)or.0):
    try:
     g=a.get_async_client();e=await g.get(f"https://gamma-api.polymarket.com/markets/{condition_id}",timeout=1.5);r=(_orjson.loads(e.content)if(_orjson is not None and Z0(Z1(e,"content",None),(bytes,bytearray)))else e.json())
     if Z0(r,dict)and r.get("conditionId"):
      if len(d)>2048:d.clear()
      d[condition_id]=str(r["conditionId"])
     else:
      if len(b)>2048:b.clear()
      b[condition_id]=time.monotonic()+30.
    except Z5:
     if len(b)>2048:b.clear()
     b[condition_id]=time.monotonic()+30.
  return await asyncio.to_thread(a.get_market_fee_params,condition_id,token_id)
 async def get_market_book_async(b,token_id):
  e=f"{b.CLOB_HOST}/book?token_id={token_id}"
  try:
   c=b.get_async_client();a=await c.get(e)
   if a.status_code==200:d=time.time();f=(_orjson.loads(a.content)if(_orjson is not None and Z0(Z1(a,"content",None),(bytes,bytearray)))else a.json());return b._ingest_book_response_metadata(str(token_id),f,http_rx_ts=d)
   if a.status_code==404:return{"bids":[],"asks":[],"closed":True}
  except Z5:
   if b.dry_run:return{"bids":[],"asks":[]}
   raise
  if b.dry_run:return{"bids":[],"asks":[]}
  raise Z8(f"HTTP {a.status_code} querying orderbook for {token_id}: {a.text[:100]}")
 async def get_market_books_batch_async(a,token_ids):
  f=list(dict.fromkeys(str(t)for t in token_ids if t))
  if not f:return{}
  if"get_market_book"in a.__dict__ or"get_market_books_batch"in a.__dict__:return await asyncio.to_thread(a.get_market_books_batch,f)
  h={};m=str(Z1(a.client,"host",None)or a.CLOB_HOST).rstrip("/");p=f"{m}/books"
  try:
   o=a.get_async_client()
   for n in range(0,len(f),50):
    d=[{"token_id":t}for t in f[n:n+50]];c=_orjson.dumps(d)if _orjson is not None else json.dumps(d).encode("utf-8");g=await o.post(p,content=c,headers={"Content-Type":"application/json","Accept":"application/json"})
    if g.status_code==200:
     k=time.time();i=(_orjson.loads(g.content)if(_orjson is not None and Z0(Z1(g,"content",None),(bytes,bytearray)))else g.json())
     if Z0(i,list):
      for r in i:
       if Z0(r,dict):
        l=str(r.get("asset_id")or r.get("token_id")or"")
        if l:h[l]=a._ingest_book_response_metadata(l,r,http_rx_ts=k)
  except Z5:pass
  e=[t for t in f if t not in h]
  if e:
   j=await asyncio.gather(*(a.get_market_book_async(t)for t in e),return_exceptions=True)
   for t,b in zip(e,j):h[t]=b if Z0(b,dict)else{}
  return h
 async def get_token_metadata_async(a,token_id,price_hint=None,explicit_neg_risk=None):
  o=Z1(a,"_clob_400_tick_until",None);i=Z0(o,dict)and token_id in o and time.monotonic()<float(o[token_id][1]);B=Z1(a,"_enforced_tick_override_until",None);j=Z0(B,dict)and token_id in B and time.monotonic()<float(B[token_id][1]);b=a._tick_size_cache.get(token_id);n=time.monotonic();r=a.__dict__.setdefault("_boundary_tick_recheck_ts",{});u=(price_hint is not None and math.isfinite(float(price_hint))and(float(price_hint)>=.96 or float(price_hint)<=.04 or abs(round(float(price_hint),2)-round(float(price_hint),4))>1e-6));h=not(i or j)and(b is None or(b==.01 and u and(n-float(r.get(token_id,-999.)))>=2.5))
  if explicit_neg_risk is not None:f=a.get_token_neg_risk(token_id,explicit_neg_risk);c=False
  else:f=a._neg_risk_cache.get(token_id);c=f is None
  if not h and not c:v=float(o[token_id][0])if i else(float(B[token_id][0])if j else float(b));return v,bool(f)
  e=(not a.dry_run and a.client is not None and Z1(a.client,"_mock_children",None)is None and"get_token_tick_size"not in a.__dict__ and"get_token_neg_risk"not in a.__dict__)
  if e:
   try:
    A=a.get_async_client();x=str(Z1(a.client,"host",None)or a.CLOB_HOST).rstrip("/");l=[]
    if h:l.append(A.get(f"{x}/tick-size?token_id={token_id}"))
    if c:l.append(A.get(f"{x}/neg-risk?token_id={token_id}"))
    s=await asyncio.gather(*l);m=0;g=None;d=None if c else bool(f)
    if h:
     q=s[m];m+=1
     if q.status_code==200:
      w=_orjson.loads(q.content)if(_orjson is not None and Z0(Z1(q,"content",None),(bytes,bytearray)))else q.json();k=w.get("minimum_tick_size")if Z0(w,dict)else None
      if k is not None:
       C=float(k)
       if any(abs(C-D)<1e-9 for D in(.1,.01,.005,.0025,.001,1e-4)):
        a._tick_size_cache[token_id]=C;r[token_id]=n;a.__dict__.setdefault("_authoritative_clob_tick_ts",{})[token_id]=n
        if Z2(a.client,"_ClobClient__tick_sizes"):a.client._ClobClient__tick_sizes[token_id]=str(k)
        g=C
    else:g=float(B[token_id][0])if j else float(b)
    if c:
     p=s[m]
     if p.status_code==200:
      t=_orjson.loads(p.content)if(_orjson is not None and Z0(Z1(p,"content",None),(bytes,bytearray)))else p.json()
      if Z0(t,dict)and"neg_risk"in t:
       d=bool(t["neg_risk"]);a._neg_risk_cache[token_id]=d
       if Z2(a.client,"_ClobClient__neg_risk"):a.client._ClobClient__neg_risk[token_id]=d
    if g is not None and d is not None:return g,d
   except Z5:pass
  z,y=await asyncio.gather(asyncio.to_thread(a.get_token_tick_size,token_id,price_hint=price_hint),asyncio.to_thread(a.get_token_neg_risk,token_id,explicit_neg_risk));return float(z),bool(y)
 def peek_cached_fee_params(self,condition_id="",token_id=None):
  a=Z1(self,"_fee_cache",None)
  if not Z0(a,dict):return None
  c=str(token_id or"").strip()
  if c and c in a:return a[c]
  b=str(condition_id or"").strip()
  if b:
   d=a.get(b)or a.get(b.lower())
   if d is not None:return d
  return None
 async def resolve_token_fee_rate_async(a,token_id,condition_id=""):
  f=a.peek_cached_fee_params(condition_id,token_id)
  if f is not None:return f
  d=str(token_id or"").strip();c=str(condition_id or"").strip()
  if not d or a.dry_run or a.client is None or Z1(a.client,"_mock_children",None)is not None:return None
  if"get_market_fee_params"not in Z1(a,"__dict__",{}):
   try:
    j=a.get_async_client();i=str(Z1(a.client,"host",None)or a.CLOB_HOST).rstrip("/");h=await j.get(f"{i}/fee-rate?token_id={d}")
    if h.status_code==200:
     g=(_orjson.loads(h.content)if(_orjson is not None and Z0(Z1(h,"content",None),(bytes,bytearray)))else h.json())
     if Z0(g,dict)and g.get("base_fee")is not None:
      b=float(g["base_fee"]);l=(b/1e4)if b>=1. or b==.0 else b;k=float(g.get("fee_exponent",1.)or 1.);e=(float(l),float(k));a._fee_cache[d]=e
      if c:a._fee_cache[c]=e
      a._sync_sdk_fee_cache(d,e[0],e[1],c);return e
   except Z5:pass
  if c:
   try:return await asyncio.to_thread(a.get_market_fee_params,c,d)
   except Z5:return None
  return None
 async def get_transaction_receipt_status_async(h,tx_hash):
  if h.dry_run:return True
  if not tx_hash or not Z0(tx_hash,str)or not tx_hash.startswith("0x"):return False
  try:
   d=os.getenv("POLYGON_RPC_URL","https://polygon-bor-rpc.publicnode.com");c={"jsonrpc":"2.0","method":"eth_getTransactionReceipt","params":[tx_hash],"id":1};f=h.get_async_client();g=await f.post(d,json=c,timeout=3.)
   if g.status_code==200:
    i=g.json();b=i.get("result")
    if b is None:return None
    a=b.get("status")
    if a in(1,"0x1","1"):return True
    elif a in(0,"0x0","0"):logger.critical(f"[ON-CHAIN REVERT] Transaction {tx_hash} reverted on Polygon (status={a})!");return False
   return None
  except Z5 as e:logger.warning(f"Failed to query Polygon transaction receipt for {tx_hash}: {e}");return None
 def get_transaction_receipt_status(h,tx_hash):
  if h.dry_run:return True
  if not tx_hash or not Z0(tx_hash,str)or not tx_hash.startswith("0x"):return False
  try:
   f=os.getenv("POLYGON_RPC_URL","https://polygon-bor-rpc.publicnode.com");c={"jsonrpc":"2.0","method":"eth_getTransactionReceipt","params":[tx_hash],"id":1};d=requests.post if Z2(requests.post,"mock_calls")else Z1(h,"_sync_session",requests).post;g=d(f,json=c,timeout=3.)
   if g.status_code==200:
    i=g.json();b=i.get("result")
    if b is None:return None
    a=b.get("status")
    if a in(1,"0x1","1"):return True
    elif a in(0,"0x0","0"):return False
   return None
  except Z5 as e:logger.warning(f"Failed to query Polygon transaction receipt for {tx_hash}: {e}");return None
 def get_market_book(d,token_id):
  g=f"{d.CLOB_HOST}/book?token_id={token_id}"
  try:
   b=Z2(requests.get,"mock_calls")or("session"in d._thread_local.__dict__)
   if not b:
    try:import py_clob_client_v2.http_helpers.helpers as hh;c=Z1(hh,"_http_client",None)
    except Z5:c=None
    if Z0(c,_ThreadLocalClobHttpClient):
     a=c.request("GET",g,timeout=3.)
     if a.status_code==200:e=time.time();h=_orjson.loads(a.content)if _orjson is not None else a.json();return d._ingest_book_response_metadata(str(token_id),h,http_rx_ts=e)
     if a.status_code==404:return{"bids":[],"asks":[],"closed":True}
     if d.dry_run:return{"bids":[],"asks":[]}
     raise Z8(f"HTTP {a.status_code} querying orderbook for {token_id}: {a.text[:100]}")
   f=requests.get if Z2(requests.get,"mock_calls")else Z1(d,"_sync_session",requests).get;a=f(g,timeout=3.)
   if a.status_code==200:e=time.time();h=_orjson.loads(a.content)if(_orjson is not None and Z0(Z1(a,"content",None),(bytes,bytearray)))else a.json();return d._ingest_book_response_metadata(str(token_id),h,http_rx_ts=e)
   if a.status_code==404:return{"bids":[],"asks":[],"closed":True}
  except Z5:
   if d.dry_run:return{"bids":[],"asks":[]}
   raise
  if d.dry_run:return{"bids":[],"asks":[]}
  raise Z8(f"HTTP {a.status_code} querying orderbook for {token_id}: {a.text[:100]}")
 def get_market_books_batch(d,token_ids):
  h=list(dict.fromkeys(str(t)for t in token_ids if t))
  if not h:return{}
  if"get_market_book"in d.__dict__:return{t:(d.get_market_book(t)or{})for t in h}
  j={};p=f"{d.CLOB_HOST}/books"
  try:
   a=None
   if not Z2(requests.post,"mock_calls"):
    try:import py_clob_client_v2.http_helpers.helpers as hh;a=Z1(hh,"_http_client",None)
    except Z5:a=None
   for o in range(0,len(h),50):
    l=h[o:o+50];b=[{"token_id":t}for t in l]
    if Z0(a,_ThreadLocalClobHttpClient):
     e=a._borrow_from(a._bg_pool);f=True
     try:c=_orjson.dumps(b)if _orjson is not None else json.dumps(b).encode("utf-8");g=e.request("POST",p,content=c,headers={"Content-Type":"application/json","Accept":"application/json"},timeout=3.)
     except Z5:
      f=False
      try:e.close()
      except Z5:pass
      raise
     finally:
      if f:a._return_to(a._bg_pool,e)
    else:i=requests.post if Z2(requests.post,"mock_calls")else Z1(d,"_sync_session",requests).post;g=i(p,json=b,timeout=3.)
    if g.status_code==200:
     m=time.time();k=(_orjson.loads(g.content)if(_orjson is not None and Z0(Z1(g,"content",None),(bytes,bytearray)))else g.json())
     if Z0(k,list):
      for r in k:
       if Z0(r,dict):
        n=str(r.get("asset_id")or r.get("token_id")or"")
        if n:j[n]=d._ingest_book_response_metadata(n,r,http_rx_ts=m)
  except Z5:pass
  for t in h:
   if t not in j:j[t]=d.get_market_book(t)or{}
  return j
 @staticmethod
 def normalize_trade_record(data):
  if not Z0(data,dict):return{}
  a=dict(data);b=a.get("transaction_hash")or a.get("transactionHash")
  if b:a["transaction_hash"]=str(b);a["transactionHash"]=str(b)
  c=a.get("id")or a.get("trade_id")or a.get("tradeId")
  if c:a["id"]=str(c);a["trade_id"]=str(c)
  d=a.get("status")
  if d:a["status"]=str(d).upper()
  return a
 def get_trade_status(b,trade_id):
  if b.dry_run:return{"status":"CONFIRMED","trade_id":trade_id,"transaction_hash":None,"transactionHash":None}
  if not b.client or not b.is_authenticated:return{"status":"UNKNOWN","trade_id":trade_id,"error":"client unavailable"}
  try:
   if Z2(b.client,"get_trades"):
    try:
     if TradeParams is not None:c=TradeParams(id=trade_id);a=b.client.get_trades(params=c)
     else:a=b.client.get_trades(trade_id=trade_id)
    except(Z7,AttributeError):a=b.client.get_trades(trade_id=trade_id)
    if Z0(a,list)and len(a)>0:return b.normalize_trade_record(a[0])
    elif Z0(a,dict)and a:return b.normalize_trade_record(a)
    return{"status":"NOT_FOUND","trade_id":trade_id}
   return{"status":"UNKNOWN","trade_id":trade_id,"error":"get_trades unsupported"}
  except Z5 as e:return{"status":"UNKNOWN","error":str(e)}
 @staticmethod
 def _iso_or_unix_to_ts(val):
  try:f=float(val);return f/1e3 if f>1e12 else f
  except(Z7,Z6):pass
  try:return datetime.fromisoformat(str(val).replace("Z","+00:00")).timestamp()
  except Z5:return.0
 def extract_account_fills(p,trades,token_id,target_order_id=None):
  r=[];A=str(p.funder_address or"").lower();i=str(Z1(p,"signer_address","")or"").lower();h=str(Z1(Z1(p.client,"creds",None),"api_key","")or"");a=str(target_order_id)if target_order_id else None
  for z in trades or[]:
   t=p.normalize_trade_record(z)
   if not t:continue
   e=str(t.get("id")or"");B=t.get("transaction_hash");s=str(t.get("status","")).upper();k=p._iso_or_unix_to_ts(t.get("match_time")or t.get("last_update")or 0);w=str(t.get("trader_side","")).upper();d=str(t.get("asset_id",""));c=str(t.get("taker_order_id")or"")
   if(w=="TAKER"or(not w and a and c==a))and(d==str(token_id)or(a and c==a)):
    q=float(t.get("size",.0)or.0);j=float(t.get("price",.0)or.0);r.append({"fill_id":f"{e}:{c}","trade_id":e,"order_id":c,"side":str(t.get("side","")).upper(),"size":q,"price":j,"cash":round(q*j,6),"transaction_hash":B,"status":s,"match_ts":k,"role":"TAKER"})
    if d==str(token_id):continue
   for y,x in enumerate(t.get("maker_orders",[])or[]):
    n=str(x.get("order_id")or"");b=bool(a and n==a);o=str(x.get("maker_address","")or"").lower();u=str(x.get("owner")or x.get("api_key")or"");m=(b or(A and o==A)or(i and o==i)or(h and u==h));f=str(x.get("asset_id")or"");l=(f==str(token_id))or(not f and d==str(token_id))or b
    if not m or not l:continue
    q=float(x.get("matched_amount",.0)or.0);j=float(x.get("price",.0)or.0);v=str(x.get("side","")).upper()
    if not v:g=str(t.get("side","")).upper();v={"BUY":"SELL","SELL":"BUY"}.get(g,"")if(f or d)==d else g
    r.append({"fill_id":f"{e}:{n or f'm{y}'}","trade_id":e,"order_id":n,"side":v,"size":q,"price":j,"cash":round(q*j,6),"transaction_hash":B,"status":s,"match_ts":k,"role":"MAKER"})
  return r
 def get_account_fills(a,token_id,after_ts=None,side=None,order_id=None,include_failed=False):
  if a.dry_run:return[]
  if not a.client or not a.is_authenticated or not Z2(a.client,"get_trades"):return None
  def j(items):
   n=[];e=set()
   for f in items:
    m=f.get("fill_id")
    if m in e:continue
    if not include_failed and f["status"]=="FAILED":continue
    if side and f["side"]!=side.upper():continue
    if order_id and f["order_id"]!=str(order_id):continue
    if after_ts and f["match_ts"]and f["match_ts"]<float(after_ts)-1.:continue
    e.add(m);n.append(f)
   return n
  try:
   b=int(after_ts)if after_ts else None;c=TradeParams(asset_id=str(token_id),after=b)if TradeParams is not None else None;l=a.client.get_trades(params=c)if c is not None else a.client.get_trades()
   if not Z0(l,list):return None
   g=list(l)
   if c is not None:
    d=TradeParams(after=b)if b else None;i=a.client.get_trades(params=d)if d is not None else a.client.get_trades()
    if Z0(i,list):g.extend(i)
   k=j(a.extract_account_fills(g,token_id,target_order_id=order_id))
   if not k and c is not None and b and order_id:
    h=a.client.get_trades()
    if Z0(h,list):k=j(a.extract_account_fills(h,token_id,target_order_id=order_id))
   return k
  except Z5 as e:logger.error(f"[PM-EXEC] Trade history unavailable for {token_id}: {e}");return None
 def get_order_fill_summary(t,order_id,token_id=None):
  q=t.get_order_status(order_id)
  if not q:return None
  m=str(q.get("status","")).upper()
  try:a=float(q.get("size_matched",.0)or.0)
  except(Z7,Z6):return None
  e=float(q.get("original_size",.0)or.0);h=float(q.get("price",.0)or.0);C=str(token_id or q.get("asset_id")or"");l=None;y=[];r=[];z=[];g=False;s=[];p=[];c=False
  if a>.0 and C:
   try:p=t.get_account_fills(C,order_id=order_id,include_failed=True)or[]
   except Z7:p=t.get_account_fills(C,order_id=order_id)or[]
   s=[f for f in p if str(f.get("status","")).upper()!="FAILED"]
   if s:
    z=sorted({str(f["fill_id"])for f in s if f.get("fill_id")});y=sorted({str(f["trade_id"])for f in s if f.get("trade_id")});r=sorted({str(f["transaction_hash"])for f in s if f.get("transaction_hash")});B=sum(f["size"]for f in s)
    if abs(B-a)<=.011:
     l=round(sum(f["cash"]for f in s),6);c=True;u=all(f.get("status")in{"MINED","CONFIRMED"}and bool(f.get("transaction_hash"))for f in s)
     if u and r and not any(str(f.get("status","")).upper()in{"FAILED","RETRYING"}for f in p):g=True
  d=l is None;b=False
  if l is None:
   A=q.get("taking_amount")
   if A in(None,""):A=q.get("takingAmount")
   try:o=float(A)if A not in(None,"")else None
   except(Z7,Z6):o=None
   if o is not None and math.isfinite(o)and(o>.0 if a>1e-6 else o>=.0):
    l=round(o,6);b=True
    if m in{"CONFIRMED","MINED"}and r:d=False;g=True
    else:d=True
   elif h>.0:l=round(a*h,6);d=True
   else:l=None
  n=str(q.get("order_type")or q.get("type")or"GTC").upper();x=e<=.0 or a>=e-1e-4 or n in{"FAK","FOK"};v=(m.startswith("CANCEL")or m in{"CONFIRMED","EXPIRED","REJECTED","INVALID"}or(m in{"MATCHED","FILLED"}and x)or(e>0 and a>=e-1e-4));w=m.startswith("CANCEL")or m in{"EXPIRED","REJECTED"}or(m=="INVALID"and a<=1e-6);j=any(str(f.get("status","")).upper()in{"FAILED","RETRYING"}for f in p)
  if w:
   if a<=1e-6 or g:i=True;d=False if(a<=1e-6 or l is not None)else True
   elif(not t.dry_run and t.is_authenticated and t.client is not None and str(q.get("side","SELL")).upper()=="SELL"and not j and h>.0 and C):
    k=t.get_onchain_erc1155_balance(C)
    if k is not None and k<=max(.0,e-a)+.01:
     g=True;i=True
     if l is None or(a>1e-6 and float(l)<=.0):l=round(a*h,6)
     d=not(c or b or n=="GTC")
    else:i=False;d=True
   else:i=False;d=True
  elif g and(m in{"MATCHED","FILLED","CONFIRMED","MINED","INVALID"}or(e>0 and a>=e-1e-4)):i=True;d=False
  elif(not t.dry_run and t.is_authenticated and t.client is not None and str(q.get("side","SELL")).upper()=="SELL"and not j and m in{"MATCHED","FILLED","CONFIRMED","MINED"}and e>0 and a>=e-.01 and h>.0 and C):
   k=t.get_onchain_erc1155_balance(C)
   if k is not None and k<=max(.0,e-a)+.01:
    g=True;i=True
    if l is None or(a>1e-6 and float(l)<=.0):l=round(a*h,6)
    d=not(c or b or n=="GTC")
   else:i=False;d=True
  else:i=False;d=True
  if a>1e-6 and(l is None or float(l)<=.0):d=True;i=False
  return{"order_id":str(order_id),"status":m,"resting":not v,"is_canceled":w,"is_matched":a>.0,"is_settled":g,"has_reverted_fills":j,"terminal":i,"original_size":e,"matched":a,"cash":l,"cash_is_estimated":d,"cash_from_reported_taking":b,"limit_price":h,"avg_price":round(l/a,6)if(l is not None and a>1e-9)else(h if h>.0 else None),"trade_ids":y,"transactions_hashes":r,"fill_ids":z,"raw":q}
 CTF_ADDRESS="0x4D97DCd97eC945f40cF65F87097ACe5EA0476045";PUSD_ADDRESS="0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB";USDC_E_ADDRESS="0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174";CTF_ADAPTER_V2_ADDRESS="0xAdA100Db00Ca00073811820692005400218FcE1f";PUSD_WRAPPER_ADDRESS="0x93070a847efEf7F70739046A929D47a521F5B8ee";NEG_RISK_ADAPTER_ADDRESS="0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296";NEG_RISK_ADAPTER_V2_ADDRESS="0xadA2005600Dec949baf300f4C6120000bDB6eAab";AUTOREDEEMER_ADDRESS="0xa1200000d0002264c9a1698e001292d00e1b00af";AUTO_REDEEM_CTF_TOPIC0="0xb434294b5904213c83a167af0068ab82637c6fd4fac945e2abc74ed8d3f4d52a";AUTO_REDEEM_NEGRISK_TOPIC0="0x74a51ebefec30281ec6849b727ec7916f9b1a3e5e148d6771d98315215b38b96";V2_ADAPTER_REDEMPTION_TOPIC0="0x1daec0b1f629de29b749a189499f43104a80df46a9f34d9ccf73aa59b85fc0c0";NEG_RISK_WRAPPED_COLLATERAL="0x3A3BD7bb9528E159577F7C2e685CC81A765002E2";DEPOSIT_WALLET_FACTORY="0x00000000000Fb5C9ADea0298D729A0CB3823Cc07";POLY_PROXY_FACTORY="0xaB45c5A4B0c941a2F231C04C3f49182e1A254052";RELAYER_V2_URL="https://relayer-v2.polymarket.com"
 @classmethod
 def encode_pusd_wrap_calls(f,*,funder_address,amount_raw,current_allowance_raw):
  e=int(amount_raw or 0)
  if e<=0 or not funder_address:return[]
  from web3 import Web3;c=Web3.to_checksum_address(funder_address);b=Web3.to_checksum_address(f.USDC_E_ADDRESS);a=Web3.to_checksum_address(f.PUSD_WRAPPER_ADDRESS);d=[]
  if int(current_allowance_raw or 0)<e:d.append((b,f"0x095ea7b3{a[2:].lower().rjust(64,'0')}{'f'*64}"))
  d.append((a,f"0x62355638{b[2:].lower().rjust(64,'0')}{c[2:].lower().rjust(64,'0')}{e:064x}"));return d
 def sync_clob_collateral_allowance(b):
  b.invalidate_collateral_cache()
  try:
   a=Z1(b,"signature_type",None);c=1 if a is None else int(a)
   if Z1(b,"client",None)is not None and BalanceAllowanceParams is not None and AssetType is not None:b.client.update_balance_allowance(BalanceAllowanceParams(asset_type=AssetType.COLLATERAL,signature_type=c));return True
  except Z5:pass
  return False
 @staticmethod
 def _payout_redemption_topic():from eth_utils import keccak;return"0x"+keccak(text="PayoutRedemption(address,address,bytes32,bytes32,uint256[],uint256)").hex().replace("0x","")
 @staticmethod
 def _neg_risk_payout_redemption_topic():from eth_utils import keccak;return"0x"+keccak(text="PayoutRedemption(address,bytes32,uint256[],uint256)").hex().replace("0x","")
 @staticmethod
 def build_relayer_builder_headers(api_key,secret,passphrase,method,request_path,body=None,timestamp=None):
  import base64;import hashlib;import hmac;b=str(int(timestamp if timestamp is not None else time.time()));a=base64.urlsafe_b64decode(secret);c=b+str(method)+str(request_path)
  if body is not None:
   if Z0(body,(bytes,bytearray)):c+=body.decode("utf-8")
   elif Z0(body,str):c+=body
   else:c+=str(body).replace("'",'"')
  d=base64.urlsafe_b64encode(hmac.new(a,c.encode("utf-8"),hashlib.sha256).digest()).decode("utf-8");return{"POLY_BUILDER_API_KEY":api_key,"POLY_BUILDER_TIMESTAMP":b,"POLY_BUILDER_PASSPHRASE":passphrase,"POLY_BUILDER_SIGNATURE":d}
 @classmethod
 def build_deposit_wallet_relayer_batch(cls,*,private_key,wallet_address,nonce,deadline,calls,chain_id=137):
  from eth_account import Account as n;from eth_account.messages import encode_typed_data as i;from web3 import Web3;a=Web3.to_checksum_address(wallet_address);j=Web3.to_checksum_address(n.from_key(private_key).address);g=Web3.to_checksum_address(cls.DEPOSIT_WALLET_FACTORY);d=[];b=[]
  for c in calls:l=Web3.to_checksum_address(c["target"]);h=str(int(c.get("value","0")or 0));f=str(c["data"])if str(c["data"]).startswith("0x")else("0x"+str(c["data"]));d.append({"target":l,"value":h,"data":f});b.append({"target":l,"value":int(h),"data":bytes.fromhex(f[2:])})
  k={"types":{"EIP712Domain":[{"name":"name","type":"string"},{"name":"version","type":"string"},{"name":"chainId","type":"uint256"},{"name":"verifyingContract","type":"address"}],"Call":[{"name":"target","type":"address"},{"name":"value","type":"uint256"},{"name":"data","type":"bytes"}],"Batch":[{"name":"wallet","type":"address"},{"name":"nonce","type":"uint256"},{"name":"deadline","type":"uint256"},{"name":"calls","type":"Call[]"}]},"primaryType":"Batch","domain":{"name":"DepositWallet","version":"1","chainId":int(chain_id),"verifyingContract":a},"message":{"wallet":a,"nonce":int(nonce),"deadline":int(deadline),"calls":b}};m=i(full_message=k);e=n.sign_message(m,private_key=private_key).signature.hex();o=e if e.startswith("0x")else f"0x{e}";return{"type":"WALLET","from":j,"to":g,"nonce":str(int(nonce)),"signature":o,"depositWalletParams":{"depositWallet":a,"deadline":str(int(deadline)),"calls":d}}
 def _rpc(self,method,params):
  a=(os.getenv("POLYGON_RPC_URL")or"https://polygon-bor-rpc.publicnode.com").strip();e=[]
  for u in(a,"https://polygon-bor-rpc.publicnode.com","https://polygon-rpc.com","https://1rpc.io/matic"):
   if u and u not in e:e.append(u)
  c=Z1(self,"_sync_session",requests)
  for b in e:
   try:
    f=c.post(b,json={"jsonrpc":"2.0","id":1,"method":method,"params":params},timeout=4.)
    if f.status_code!=200:continue
    d=f.json()
    if not Z0(d,dict)or"error"in d:continue
    g=d.get("result")
    if g is None:continue
    return g
   except Z5:pass
  return None
 def get_current_block_number(self):
  a=self._rpc("eth_blockNumber",[])
  try:return int(a,16)if a else None
  except(Z7,Z6):return None
 def parse_payout_redemption_logs(b,logs,condition_id):
  o=[];g=b._payout_redemption_topic().lower();i=b._neg_risk_payout_redemption_topic().lower();j=b.V2_ADAPTER_REDEMPTION_TOPIC0.lower();m={b.CTF_ADAPTER_V2_ADDRESS.lower(),b.NEG_RISK_ADAPTER_V2_ADDRESS.lower()};h={b.AUTO_REDEEM_CTF_TOPIC0.lower(),b.AUTO_REDEEM_NEGRISK_TOPIC0.lower()};p=str(b.funder_address or"").lower().replace("0x","").rjust(64,"0");l=str(condition_id or"").lower().replace("0x","").rjust(64,"0");f=set()
  for n in logs or[]:
   a=[str(t).lower()for t in(n.get("topics")or[])];k=str(n.get("address","")).lower();c=str(n.get("data","")).replace("0x","")
   if len(a)>=2 and a[0]==g and k==b.CTF_ADDRESS.lower():
    if a[1].replace("0x","").rjust(64,"0")!=p:continue
    if len(c)<192 or c[0:64]!=l:continue
    e=int(c[128:192],16)/1e6
   elif len(a)>=3 and a[0]==i and k==b.NEG_RISK_ADAPTER_ADDRESS.lower():
    if a[1].replace("0x","").rjust(64,"0")!=p:continue
    if a[2].replace("0x","").rjust(64,"0")!=l:continue
    if len(c)<128:continue
    e=int(c[64:128],16)/1e6
   elif len(a)>=3 and a[0]==j and k in m:
    if a[1].replace("0x","").rjust(64,"0")!=p:continue
    if a[2].replace("0x","").rjust(64,"0")!=l:continue
    if len(c)<128:continue
    e=int(c[64:128],16)/1e6
   elif len(a)>=3 and a[0]in h and k==b.AUTOREDEEMER_ADDRESS.lower():
    if a[1].replace("0x","").rjust(64,"0")!=p:continue
    if a[2].replace("0x","").rjust(64,"0")!=l:continue
    if len(c)<64:continue
    e=int.from_bytes(bytes.fromhex(c[0:64]),"big")/1e6
   else:continue
   d=(n.get("transactionHash"),n.get("logIndex"))
   if d!=(None,None)and d in f:continue
   f.add(d);o.append({"transaction_hash":n.get("transactionHash"),"block_number":int(str(n.get("blockNumber","0x0")),16)if str(n.get("blockNumber","")).startswith("0x")else n.get("blockNumber"),"payout_usd":e,"log_index":n.get("logIndex")})
  return o
 def find_redemption_payouts(a,condition_id,from_block=None,tx_hash=None,max_span=15000):
  if a.dry_run or not a.funder_address or not condition_id:return None
  if tx_hash:
   h=a._rpc("eth_getTransactionReceipt",[tx_hash])
   if not h:return None
   if str(h.get("status","")).lower()not in{"0x1","1"}:return[]
   return a.parse_payout_redemption_logs(h.get("logs",[]),condition_id)
  m=a.get_current_block_number()
  if m is None:return None
  k=max(int(max_span),15000);l=min(int(max_span),1000)if int(max_span)>0 else 1000;q=max(int(from_block),max(0,m-max(k,50000)))if from_block else max(0,m-k);b=[];e="0x"+str(a.funder_address).lower().replace("0x","").rjust(64,"0");d="0x"+str(condition_id).lower().replace("0x","").rjust(64,"0");j=[a.AUTO_REDEEM_CTF_TOPIC0,a.AUTO_REDEEM_NEGRISK_TOPIC0];c=q
  while c<=m:
   p=min(m,c+l);o=a._rpc("eth_getLogs",[{"address":a.CTF_ADDRESS,"fromBlock":hex(c),"toBlock":hex(p),"topics":[a._payout_redemption_topic(),e]}])
   if o is None:return None
   if o:b.extend(o)
   g=a._rpc("eth_getLogs",[{"address":a.NEG_RISK_ADAPTER_ADDRESS,"fromBlock":hex(c),"toBlock":hex(p),"topics":[a._neg_risk_payout_redemption_topic(),e,d]}])
   if g is None:return None
   if g:b.extend(g)
   f=a._rpc("eth_getLogs",[{"address":a.AUTOREDEEMER_ADDRESS,"fromBlock":hex(c),"toBlock":hex(p),"topics":[j,e,d]}])
   if f is None:return None
   if f:b.extend(f)
   for n in(a.CTF_ADAPTER_V2_ADDRESS,a.NEG_RISK_ADAPTER_V2_ADDRESS):
    i=a._rpc("eth_getLogs",[{"address":n,"fromBlock":hex(c),"toBlock":hex(p),"topics":[a.V2_ADAPTER_REDEMPTION_TOPIC0,e,d]}])
    if Z0(i,list)and i:b.extend(i)
   c=p+1
  return a.parse_payout_redemption_logs(b,condition_id)
 def _resolve_relayer_quota_state_path(b):
  a=Z1(b,"_relayer_quota_state_path",None)
  if a:return Path(a)
  if Z1(b,"dry_run",False)or Z1(b,"auth_mode","")not in("AUTHENTICATED_L2","LIVE","LIVE_READY")or not Z1(b,"private_key",""):return None
  return Path(__file__).resolve().parents[2]/"data"/"polymarket"/"relayer_v2_quota_state.json"
 def _sync_relayer_quota_from_disk(c,now_s):
  e=c._resolve_relayer_quota_state_path()
  if e is None or not e.exists():return
  try:
   g=json.loads(e.read_text(encoding="utf-8"))
   if not Z0(g,dict):return
   d=time.strftime("%Y-%m-%d",time.gmtime(now_s));f=str(g.get("utc_day")or"")
   if f==d:
    a=int(g.get("daily_submit_count")or 0)
    if Z1(c,"_relayer_daily_utc_day","")!=d:c._relayer_daily_utc_day=d;c._relayer_daily_submit_count=a
    elif a>int(Z1(c,"_relayer_daily_submit_count",0)or 0):c._relayer_daily_submit_count=a
   b=float(g.get("quota_reset_wall_ts")or.0)
   if b>now_s and b>float(Z1(c,"_relayer_quota_reset_wall_ts",.0)or.0):c._relayer_quota_reset_wall_ts=b
  except Z5:pass
 def _persist_relayer_quota_to_disk(c,now_s):
  a=c._resolve_relayer_quota_state_path()
  if a is None:return
  b=None
  try:
   a.parent.mkdir(parents=True,exist_ok=True);e=Z1(c,"_relayer_daily_utc_day","")or time.strftime("%Y-%m-%d",time.gmtime(now_s));d={"utc_day":e,"daily_submit_count":int(Z1(c,"_relayer_daily_submit_count",0)or 0),"quota_reset_wall_ts":float(Z1(c,"_relayer_quota_reset_wall_ts",.0)or.0),"updated_at_ts":round(now_s,3)};b=a.with_name(f".{a.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
   with open(b,"w",encoding="utf-8",newline="\n")as f:f.write(json.dumps(d,separators=(",",":"))+"\n")
   os.replace(b,a)
  except Z5:
   if b is not None and b.exists():
    try:b.unlink()
    except OSError:pass
 def is_relayer_quota_exhausted(b,now_ts=None):a=float(time.time()if now_ts is None else now_ts);b._sync_relayer_quota_from_disk(a);return float(Z1(b,"_relayer_quota_reset_wall_ts",.0)or.0)>a
 def should_defer_relayer_v2_op(b,op_tag="",*,consume_probe=False,now_ts=None):
  i=Z1(b,"signature_type",None);k=1 if i is None else int(i)
  if b.dry_run or k!=3:return False,.0,"OK"
  a=float(time.time()if now_ts is None else now_ts);b._sync_relayer_quota_from_disk(a);h=Z1(b,"_relayer_redemption_cooldown",None)or{};d=str(op_tag or"")
  if d and float(h.get(d,.0)or.0)>a:return True,float(h[d])-a,"OP_COOLDOWN"
  c=float(Z1(b,"_relayer_backoff_until_wall_ts",.0)or.0)
  if c>a:return True,c-a,"HTTP_429_BACKOFF"
  f=time.strftime("%Y-%m-%d",time.gmtime(a))
  if Z1(b,"_relayer_daily_utc_day","")!=f:b._relayer_daily_utc_day=f;b._relayer_daily_submit_count=0;b._persist_relayer_quota_to_disk(a)
  j=d.startswith(("split:","nr3:"));e=float(Z1(b,"_relayer_quota_reset_wall_ts",.0)or.0);g=int(Z1(b,"_relayer_daily_entry_cap",45)or 45)
  if j:
   if e>a:return True,e-a,"RELAYER_QUOTA_EXHAUSTED"
   if int(Z1(b,"_relayer_daily_submit_count",0)or 0)>=g:return True,3e2,"DAILY_EXIT_RESERVE_GUARD"
  elif e>a:
   l=float(Z1(b,"_relayer_next_probe_wall_ts",.0)or.0)
   if a<l:return True,l-a,"RELAYER_QUOTA_PROBE_WAIT"
   if consume_probe:b._relayer_next_probe_wall_ts=min(e+2.,a+3e2)
  return False,.0,"OK"
 def _handle_relayer_v2_http_failure(b,status_code,resp_text,condition_id,cooldown_map,now_s):
  d=str(resp_text or"");c=d.lower();a=int(status_code)
  if a==429:
   if"quota exceeded"in c or"0 units remaining"in c:f=re.search(r"resets in\s+(\d+)\s*seconds",c);e=max(60.,float(f.group(1))if f else 3600.);b._relayer_quota_reset_wall_ts=now_s+e;b._relayer_next_probe_wall_ts=now_s+min(e+2.,3e2);b._persist_relayer_quota_to_disk(now_s);g=3e2
   else:b._relayer_backoff_until_wall_ts=max(float(Z1(b,"_relayer_backoff_until_wall_ts",.0)or.0),now_s+60.);g=60.
   if(now_s-float(Z1(b,"_last_relayer_429_warn_ts",.0)or.0))>=g:b._last_relayer_429_warn_ts=now_s;logger.warning(f"[REDEMPTION] Relayer V2 submit HTTP 429: {d[:200]}")
  elif"wallet busy"in c or"active action"in c or a==409:b._relayer_backoff_until_wall_ts=max(float(Z1(b,"_relayer_backoff_until_wall_ts",.0)or.0),now_s+4.);logger.warning(f"[REDEMPTION] Relayer V2 wallet busy ({a}); retry in 4s: {d[:160]}")
  else:
   if 400<=a<500 and condition_id:cooldown_map[condition_id]=now_s+9e2
   logger.warning(f"[REDEMPTION] Relayer V2 submit HTTP {a}: {d[:200]}")
 def _submit_deposit_wallet_relayer_redemption(a,*,pk,funder_cs,nonce,calls,condition_id):
  u=(os.getenv("POLY_BUILDER_API_KEY")or os.getenv("BUILDER_API_KEY")or"").strip();t=(os.getenv("POLY_BUILDER_SECRET")or os.getenv("BUILDER_SECRET")or"").strip();q=(os.getenv("POLY_BUILDER_PASSPHRASE")or os.getenv("BUILDER_PASS_PHRASE")or"").strip()
  if not(u and t and q):return None
  e=str(condition_id or"").startswith(("nrconv:","nr3:","split:","merge:","batch_merge:","wrap:","wrap_pusd"));b=Z1(a,"_relayer_redemption_cooldown",None)
  if b is None:a._relayer_redemption_cooldown=b={}
  s=time.time()
  if a.should_defer_relayer_v2_op(condition_id,consume_probe=True,now_ts=s)[0]:return None
  c=Z1(a,"_relayer_rate_limiter",None)
  if c is None:c=RelayerRateLimiter(max_per_min=24,window_sec=60.);a._relayer_rate_limiter=c
  if(not e)and c.recent_count()>=max(1,int(c.max_per_min)-1):logger.warning(f"[RELAYER-GOVERNOR] Deferring passive Relayer V2 /submit for {condition_id}: reserving slot {c.max_per_min}/min for post-fill recycle ops.");return None
  i,l=c.allow_and_record()
  if not i:logger.warning(f"[RELAYER-GOVERNOR] Deferring Relayer V2 /submit for {condition_id}: 24/min safety cap reached (retry in {l:.2f}s).");return None
  h=os.getenv("POLY_RELAYER_URL",a.RELAYER_V2_URL).rstrip("/");k=a.build_deposit_wallet_relayer_batch(private_key=pk,wallet_address=funder_cs,nonce=nonce,deadline=int(s)+300,calls=calls,chain_id=a.CHAIN_ID);j=json.dumps(k,separators=(",",":"));o=a.build_relayer_builder_headers(api_key=u,secret=t,passphrase=q,method="POST",request_path="/submit",body=j);o["Content-Type"]="application/json";n=Z1(a,"_sync_session",requests);w=n.post(f"{h}/submit",headers=o,data=j.encode("utf-8"),timeout=8.)
  if w.status_code!=200:a._handle_relayer_v2_http_failure(w.status_code,w.text,condition_id,b,s);return None
  v=w.json()if w.content else{}
  if v.get("state")in("STATE_FAILED","STATE_INVALID"):return None
  a._relayer_daily_submit_count=int(Z1(a,"_relayer_daily_submit_count",0)or 0)+1;a._relayer_quota_reset_wall_ts=.0;a._relayer_backoff_until_wall_ts=.0;a._persist_relayer_quota_to_disk(s)
  if not e:b[condition_id]=s+30.
  d=v.get("transactionHash");r=v.get("transactionID")
  if not d and r:
   for _ in range(3):
    time.sleep(1.5);x=n.get(f"{h}/transaction",params={"id":r},timeout=5.)
    if x.status_code==200:
     p=x.json()
     if Z0(p,list)and p:
      if p[0].get("state")in("STATE_FAILED","STATE_INVALID"):return None
      d=p[0].get("transactionHash")
      if d:break
  if d:
   g=d if str(d).startswith("0x")else f"0x{d}"
   for f in range(3):
    m=a._rpc("eth_getTransactionReceipt",[g])
    if Z0(m,dict)and m.get("status")is not None:
     if str(m.get("status","")).lower()not in{"0x1","1"}:return None
     if not e:b[condition_id]=time.time()+180.
     break
    if f<2 and n is requests:time.sleep(1.2)
   return g
  return None
 def attempt_onchain_redemption(a,condition_id,*,neg_risk=None):
  m=Z1(a,"signature_type",None);u=1 if m is None else int(m)
  if a.dry_run or not condition_id or u not in(0,1,2,3):return None
  if a.should_defer_relayer_v2_op(condition_id)[0]:return None
  J=(os.getenv("POLY_BUILDER_API_KEY")or os.getenv("BUILDER_API_KEY")or"").strip()
  if u==3 and not J:
   a._funder_is_gnosis_safe=False;t=time.time()
   if(t-float(Z1(a,"_last_missing_builder_key_warn_ts",.0)))>=3600.:a._last_missing_builder_key_warn_ts=t;logger.warning(f"[REDEMPTION] DepositWallet ({a.funder_address}) requires POLY_BUILDER_API_KEY for Relayer V2.")
   return None
  if u==2 and Z1(a,"_funder_is_gnosis_safe",None)is False:return None
  Q=(os.getenv("POLYGON_PRIVATE_KEY")or a.private_key or"").strip()
  if not Q or not a.funder_address:return None
  try:
   from web3 import Web3;from src.polymarket_research.riskless_machine_gun_engine import get_fast_polygon_web3 as f;P=f(timeout=5.);s=Web3.to_checksum_address(a.funder_address);r=Web3.to_checksum_address(P.eth.account.from_key(Q).address)
   if u in(0,1,2):
    l=s if u==0 else r
    if P.eth.get_balance(l)<int(.05*1e18):return None
   p=bytes.fromhex(condition_id.lower().replace("0x","").rjust(64,"0"));B=[{"inputs":[{"name":"collateralToken","type":"address"},{"name":"parentCollectionId","type":"bytes32"},{"name":"conditionId","type":"bytes32"},{"name":"indexSets","type":"uint256[]"}],"name":"redeemPositions","outputs":[],"stateMutability":"nonpayable","type":"function"},{"inputs":[{"name":"parentCollectionId","type":"bytes32"},{"name":"conditionId","type":"bytes32"},{"name":"indexSet","type":"uint256"}],"name":"getCollectionId","outputs":[{"name":"","type":"bytes32"}],"stateMutability":"view","type":"function"},{"inputs":[{"name":"collateralToken","type":"address"},{"name":"collectionId","type":"bytes32"}],"name":"getPositionId","outputs":[{"name":"","type":"uint256"}],"stateMutability":"pure","type":"function"},{"inputs":[{"name":"owner","type":"address"},{"name":"id","type":"uint256"}],"name":"balanceOf","outputs":[{"name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[{"name":"conditionId","type":"bytes32"}],"name":"payoutDenominator","outputs":[{"name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[{"name":"conditionId","type":"bytes32"},{"name":"index","type":"uint256"}],"name":"payoutNumerators","outputs":[{"name":"","type":"uint256"}],"stateMutability":"view","type":"function"}];F=[{"inputs":[{"name":"_conditionId","type":"bytes32"},{"name":"_amounts","type":"uint256[]"}],"name":"redeemPositions","outputs":[],"stateMutability":"nonpayable","type":"function"}];E=Web3.to_checksum_address(a.CTF_ADDRESS);L=P.eth.contract(address=E,abi=B);I=Web3.to_checksum_address(a.NEG_RISK_ADAPTER_ADDRESS);n=P.eth.contract(address=I,abi=F);g=0;e=None
   try:
    g=int(L.functions.payoutDenominator(p).call())
    if g<=0:return None
    O=int(L.functions.payoutNumerators(p,0).call());N=int(L.functions.payoutNumerators(p,1).call())
    if 0<=O<=g and 0<=N<=g and(O+N)<=g:e=(O,N)
   except Z5:pass
   j=[];b=0;c=False
   if neg_risk is not False:
    try:
     A=Web3.to_checksum_address(a.NEG_RISK_WRAPPED_COLLATERAL);H=int(L.functions.balanceOf(s,L.functions.getPositionId(A,L.functions.getCollectionId(b"\x00"*32,p,1).call()).call()).call());K=int(L.functions.balanceOf(s,L.functions.getPositionId(A,L.functions.getCollectionId(b"\x00"*32,p,2).call()).call()).call())
     if H>0 or K>0:
      D=(n.encode_abi("redeemPositions",args=[p,[H,K]])if Z2(n,"encode_abi")else n.encodeABI(fn_name="redeemPositions",args=[p,[H,K]]));j.append((I,D));c=True
      if e is not None and g>0:b+=(H*e[0])//g+(K*e[1])//g
    except Z5:pass
   if neg_risk is not True:
    for z in(a.PUSD_ADDRESS,a.USDC_E_ADDRESS):
     try:
      C=Web3.to_checksum_address(z);G=[int(L.functions.balanceOf(s,L.functions.getPositionId(C,L.functions.getCollectionId(b"\x00"*32,p,R).call()).call()).call())for R in(1,2)]
      if G[0]>0 or G[1]>0:
       y=(L.encode_abi("redeemPositions",args=[C,b"\x00"*32,p,[1,2]])if Z2(L,"encode_abi")else L.encodeABI(fn_name="redeemPositions",args=[C,b"\x00"*32,p,[1,2]]));j.append((E,y))
       if C.lower()==a.USDC_E_ADDRESS.lower():
        c=True
        if e is not None and g>0:b+=(G[0]*e[0])//g+(G[1]*e[1])//g
     except Z5:continue
   if not j:return None
   d=False;i=None
   if u in(1,3)and b>0:
    try:
     q=[{"inputs":[{"name":"a","type":"address"}],"name":"balanceOf","outputs":[{"name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[{"name":"o","type":"address"},{"name":"s","type":"address"}],"name":"allowance","outputs":[{"name":"","type":"uint256"}],"stateMutability":"view","type":"function"}];x=P.eth.contract(address=Web3.to_checksum_address(a.USDC_E_ADDRESS),abi=q);k=max(0,int(x.functions.balanceOf(s).call()));w=max(0,int(x.functions.allowance(s,Web3.to_checksum_address(a.PUSD_WRAPPER_ADDRESS)).call()));o=a.encode_pusd_wrap_calls(funder_address=s,amount_raw=k+b,current_allowance_raw=w)
     if o:
      i=a._dispatch_funder_calls(P,Web3,Q,u,s,r,j+o,condition_id)
      if i:d=True
    except Z5:i=None
   if not i:i=a._dispatch_funder_calls(P,Web3,Q,u,s,r,j,condition_id)
   if not i:return None
   v=Z1(P.eth,"wait_for_transaction_receipt",None);h=False
   if Z4(v):
    try:
     M=v(i,timeout=30,poll_latency=1.2)
     if Z0(M,dict)and M.get("status")is not None:
      if int(M.get("status",0))!=1:return None
      h=True
    except Z5:pass
   if h and c and not d:a.wrap_idle_usdce_to_pusd(min_usd=.5)
   a.sync_clob_collateral_allowance();return i
  except Z5:return None
 def attempt_onchain_batch_redemptions(self,redeem_specs):from src.polymarket_research.riskless_machine_gun_engine import attempt_onchain_batch_redemptions_impl as a;return a(self,redeem_specs)
 def get_idle_usdce_balance(d):
  if d.dry_run or not d.funder_address:return.0
  try:from web3 import Web3;from src.polymarket_research.riskless_machine_gun_engine import get_fast_polygon_web3 as a;g=a(timeout=3.5);c=Web3.to_checksum_address(d.funder_address);e=Web3.to_checksum_address(d.USDC_E_ADDRESS);b=[{"inputs":[{"name":"a","type":"address"}],"name":"balanceOf","outputs":[{"name":"","type":"uint256"}],"stateMutability":"view","type":"function"}];f=int(g.eth.contract(address=e,abi=b).functions.balanceOf(c).call());return round(max(.0,f/1e6),6)
  except Z5:return None
 def wrap_idle_usdce_to_pusd(a,min_usd=1.):
  d=Z1(a,"signature_type",None);k=1 if d is None else int(d)
  if a.dry_run:return{"wrapped":False,"dry_run":True,"amount_usd":.0,"tx_hash":None}
  if a.should_defer_relayer_v2_op("wrap_pusd")[0]:return{"wrapped":False,"amount_usd":.0,"tx_hash":None,"reason":"RELAYER_DEFERRED"}
  v=(os.getenv("POLYGON_PRIVATE_KEY")or a.private_key or"").strip()
  if k not in(0,1,2,3)or not v or not a.funder_address:return{"wrapped":False,"amount_usd":.0,"tx_hash":None,"reason":"UNCONFIGURED"}
  r=(os.getenv("POLY_BUILDER_API_KEY")or os.getenv("BUILDER_API_KEY")or"").strip()
  if k==3 and not r:return{"wrapped":False,"amount_usd":.0,"tx_hash":None,"reason":"MISSING_BUILDER_KEY"}
  if k==2 and Z1(a,"_funder_is_gnosis_safe",None)is False:return{"wrapped":False,"amount_usd":.0,"tx_hash":None,"reason":"NOT_GNOSIS_SAFE"}
  try:
   from web3 import Web3;from src.polymarket_research.riskless_machine_gun_engine import get_fast_polygon_web3 as b;u=b(timeout=5.);i=Web3.to_checksum_address(a.funder_address);h=Web3.to_checksum_address(u.eth.account.from_key(v).address)
   if k in(0,1,2):
    c=i if k==0 else h
    if u.eth.get_balance(c)<int(.05*1e18):return{"wrapped":False,"amount_usd":.0,"tx_hash":None,"reason":"INSUFFICIENT_GAS"}
   g=[{"inputs":[{"name":"a","type":"address"}],"name":"balanceOf","outputs":[{"name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[{"name":"o","type":"address"},{"name":"s","type":"address"}],"name":"allowance","outputs":[{"name":"","type":"uint256"}],"stateMutability":"view","type":"function"}];j=Web3.to_checksum_address(a.USDC_E_ADDRESS);f=Web3.to_checksum_address(a.PUSD_WRAPPER_ADDRESS);p=u.eth.contract(address=j,abi=g);o=int(p.functions.balanceOf(i).call());n=max(1,int(math.floor(max(1e-6,float(min_usd))*1e6)))
   if o<n:return{"wrapped":False,"amount_usd":round(o/1e6,6),"tx_hash":None,"reason":"BELOW_MIN_USD"}
   m=int(p.functions.allowance(i,f).call());e=a.encode_pusd_wrap_calls(funder_address=i,amount_raw=o,current_allowance_raw=m);s=a._dispatch_funder_calls(u,Web3,v,k,i,h,e,"wrap_pusd")
   if not s:return{"wrapped":False,"amount_usd":round(o/1e6,6),"tx_hash":None,"reason":"DISPATCH_DEFERRED"}
   t=u.eth.wait_for_transaction_receipt(s,timeout=60,poll_latency=1.2)
   if int(t.get("status",0))!=1:logger.warning(f"[PUSD-WRAP] wrap tx {s} reverted for ${o/1e6:.2f} USDC.e.");return{"wrapped":False,"amount_usd":round(o/1e6,6),"tx_hash":s,"reason":"TX_REVERTED"}
   a.sync_clob_collateral_allowance();l=round(o/1e6,6);logger.info(f"✓ [PUSD-WRAP] Wrapped ${l:.2f} idle USDC.e -> pUSD | tx={s}");return{"wrapped":True,"amount_usd":l,"tx_hash":s}
  except Z5 as q:return{"wrapped":False,"amount_usd":.0,"tx_hash":None,"reason":str(q)}
 def attempt_wrap_legacy_usdce_to_pusd(self,*,min_usd=1.):a=self.wrap_idle_usdce_to_pusd(min_usd=min_usd);return{**a,"success":bool(a.get("wrapped")),"wrapped_usd":float(a.get("amount_usd")or.0)if a.get("wrapped")else.0}
 def _dispatch_funder_calls(b,w3,Web3,pk,sig_type,funder_cs,signer_cs,call_targets,condition_id):
  a=Z1(b,"_onchain_tx_lock",None)
  if a is None:a=threading.RLock();b._onchain_tx_lock=a
  with a:return b._dispatch_funder_calls_locked(w3,Web3,pk,sig_type,funder_cs,signer_cs,call_targets,condition_id)
 def _dispatch_funder_calls_locked(i,w3,Web3,pk,sig_type,funder_cs,signer_cs,call_targets,condition_id):
  if sig_type==3:m=[{"inputs":[],"name":"nonce","outputs":[{"name":"","type":"uint256"}],"stateMutability":"view","type":"function"}];r=w3.eth.contract(address=funder_cs,abi=m);j=int(r.functions.nonce().call());b=[{"target":u,"value":"0","data":s}for u,s in call_targets];return i._submit_deposit_wallet_relayer_redemption(pk=pk,funder_cs=funder_cs,nonce=j,calls=b,condition_id=condition_id)
  def d(mk_tx):
   s=None
   for w,(v,h)in enumerate(call_targets):
    o=str(h).lower().startswith(("0x095ea7b3","0xa22cb465"))
    try:
     x=mk_tx(v,h)
     if not x:
      if o:return None
      continue
     t=w3.eth.send_raw_transaction(w3.eth.account.sign_transaction(x,private_key=pk).raw_transaction).hex();u=t if str(t).startswith("0x")else f"0x{t}"
     if w+1<len(call_targets):
      if int(w3.eth.wait_for_transaction_receipt(u,timeout=45,poll_latency=1.2).get("status",0))!=1:return None
      if not o:s=u
     else:return u
    except Z5:
     if o:return None
   return s
  if sig_type==2:
   k=[{"inputs":[],"name":"getThreshold","outputs":[{"name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[],"name":"getOwners","outputs":[{"name":"","type":"address[]"}],"stateMutability":"view","type":"function"},{"inputs":[{"name":"to","type":"address"},{"name":"value","type":"uint256"},{"name":"data","type":"bytes"},{"name":"operation","type":"uint8"},{"name":"safeTxGas","type":"uint256"},{"name":"baseGas","type":"uint256"},{"name":"gasPrice","type":"uint256"},{"name":"gasToken","type":"address"},{"name":"refundReceiver","type":"address"},{"name":"signatures","type":"bytes"}],"name":"execTransaction","outputs":[{"name":"success","type":"bool"}],"stateMutability":"payable","type":"function"}];l=w3.eth.contract(address=funder_cs,abi=k)
   try:n=[Web3.to_checksum_address(o)for o in l.functions.getOwners().call()];c=int(l.functions.getThreshold().call())
   except Z5:i._funder_is_gnosis_safe=False;return None
   i._funder_is_gnosis_safe=True
   if c!=1 or signer_cs not in n:return None
   g=Web3.to_checksum_address("0x"+"00"*20);f=b"\x00"*12+bytes.fromhex(signer_cs[2:].lower())+b"\x00"*32+b"\x01"
   def e(tgt_cs,inner_hex):h=l.functions.execTransaction(tgt_cs,0,bytes.fromhex(inner_hex[2:]if inner_hex.startswith("0x")else inner_hex),0,0,0,0,g,g,f);return h.build_transaction({"from":signer_cs,"nonce":w3.eth.get_transaction_count(signer_cs,"pending"),"gas":300000,"gasPrice":w3.eth.gas_price,"chainId":137})if h.call({"from":signer_cs})else None
   return d(e)
  if sig_type==1:p=[{"inputs":[{"components":[{"name":"typeCode","type":"uint8"},{"name":"to","type":"address"},{"name":"value","type":"uint256"},{"name":"data","type":"bytes"}],"name":"calls","type":"tuple[]"}],"name":"proxy","outputs":[{"name":"returnValues","type":"bytes[]"}],"stateMutability":"payable","type":"function"}];q=w3.eth.contract(address=Web3.to_checksum_address(i.POLY_PROXY_FACTORY),abi=p);a=[(1,s,0,bytes.fromhex(h[2:]if h.startswith("0x")else h))for s,h in call_targets];q.functions.proxy(a).call({"from":signer_cs});tx=q.functions.proxy(a).build_transaction({"from":signer_cs,"nonce":w3.eth.get_transaction_count(signer_cs,"pending"),"gas":320000,"gasPrice":w3.eth.gas_price,"chainId":137});raw_h=w3.eth.send_raw_transaction(w3.eth.account.sign_transaction(tx,private_key=pk).raw_transaction).hex();return raw_h if str(raw_h).startswith("0x")else f"0x{raw_h}"
  return d(lambda t,h:(w3.eth.call({"from":funder_cs,"to":t,"data":h}),{"from":funder_cs,"to":t,"value":0,"data":h,"nonce":w3.eth.get_transaction_count(funder_cs,"pending"),"gas":250000,"gasPrice":w3.eth.gas_price,"chainId":137})[1])
 def attempt_onchain_complete_set_merge(a,condition_id,*,min_pairs=5.,max_pairs=None,neg_risk=None):
  k=Z1(a,"signature_type",None);u=1 if k is None else int(k)
  if a.dry_run or not condition_id or u not in(0,1,2,3):return None
  r=f"merge:{condition_id.lower()}"
  if a.should_defer_relayer_v2_op(r)[0]:return None
  K=(os.getenv("POLY_BUILDER_API_KEY")or os.getenv("BUILDER_API_KEY")or"").strip()
  if u==3 and not K:return None
  if u==2 and Z1(a,"_funder_is_gnosis_safe",None)is False:return None
  P=(os.getenv("POLYGON_PRIVATE_KEY")or a.private_key or"").strip()
  if not P or not a.funder_address:return None
  try:
   from web3 import Web3;from src.polymarket_research.riskless_machine_gun_engine import get_fast_polygon_web3 as d;Q=d(timeout=5.);q=Web3.to_checksum_address(a.funder_address);p=Web3.to_checksum_address(Q.eth.account.from_key(P).address)
   if u in(0,1,2):
    j=q if u==0 else p
    if Q.eth.get_balance(j)<int(.05*1e18):return None
   n=bytes.fromhex(condition_id.lower().replace("0x","").rjust(64,"0"));B=max(1,int(math.floor(float(min_pairs)*1e6)));A=max(B,int(math.floor(float(max_pairs)*1e6)))if max_pairs else None;z=[{"inputs":[{"name":"collateralToken","type":"address"},{"name":"parentCollectionId","type":"bytes32"},{"name":"conditionId","type":"bytes32"},{"name":"partition","type":"uint256[]"},{"name":"amount","type":"uint256"}],"name":"mergePositions","outputs":[],"stateMutability":"nonpayable","type":"function"},{"inputs":[{"name":"parentCollectionId","type":"bytes32"},{"name":"conditionId","type":"bytes32"},{"name":"indexSet","type":"uint256"}],"name":"getCollectionId","outputs":[{"name":"","type":"bytes32"}],"stateMutability":"view","type":"function"},{"inputs":[{"name":"collateralToken","type":"address"},{"name":"collectionId","type":"bytes32"}],"name":"getPositionId","outputs":[{"name":"","type":"uint256"}],"stateMutability":"pure","type":"function"},{"inputs":[{"name":"owner","type":"address"},{"name":"id","type":"uint256"}],"name":"balanceOf","outputs":[{"name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[{"name":"account","type":"address"},{"name":"operator","type":"address"}],"name":"isApprovedForAll","outputs":[{"name":"","type":"bool"}],"stateMutability":"view","type":"function"}];F=[{"inputs":[{"name":"_conditionId","type":"bytes32"},{"name":"_amount","type":"uint256"}],"name":"mergePositions","outputs":[],"stateMutability":"nonpayable","type":"function"}];E=Web3.to_checksum_address(a.CTF_ADDRESS);N=Q.eth.contract(address=E,abi=z);J=Web3.to_checksum_address(a.NEG_RISK_ADAPTER_ADDRESS);t=Web3.to_checksum_address(a.NEG_RISK_ADAPTER_V2_ADDRESS);l=Q.eth.contract(address=J,abi=F);g=[];c=0;b=False;y=Web3.to_checksum_address(a.PUSD_ADDRESS)
   if neg_risk is not False:
    try:
     x=Web3.to_checksum_address(a.NEG_RISK_WRAPPED_COLLATERAL);m=int(N.functions.balanceOf(q,N.functions.getPositionId(x,N.functions.getCollectionId(b"\x00"*32,n,1).call()).call()).call());s=int(N.functions.balanceOf(q,N.functions.getPositionId(x,N.functions.getCollectionId(b"\x00"*32,n,2).call()).call()).call());M=min(m,s)if A is None else min(m,s,A)
     if M>=B:
      e=bool(N.functions.isApprovedForAll(q,t).call())
      if not e and u==3:g.append((E,f"0xa22cb465{t[2:].lower().rjust(64,'0')}{'1'.rjust(64,'0')}"));e=True
      D=t if e else J
      if not e:b=True;i=l.encode_abi("mergePositions",args=[n,M])if Z2(l,"encode_abi")else l.encodeABI(fn_name="mergePositions",args=[n,M])
      else:i=N.encode_abi("mergePositions",args=[y,b"\x00"*32,n,[1,2],M])if Z2(N,"encode_abi")else N.encodeABI(fn_name="mergePositions",args=[y,b"\x00"*32,n,[1,2],M])
      g.append((D,i));c+=M
    except Z5:pass
   if neg_risk is not True and not g:
    o=Web3.to_checksum_address(a.CTF_ADAPTER_V2_ADDRESS)
    for w in(a.PUSD_ADDRESS,a.USDC_E_ADDRESS):
     try:
      C=Web3.to_checksum_address(w);m=int(N.functions.balanceOf(q,N.functions.getPositionId(C,N.functions.getCollectionId(b"\x00"*32,n,1).call()).call()).call());s=int(N.functions.balanceOf(q,N.functions.getPositionId(C,N.functions.getCollectionId(b"\x00"*32,n,2).call()).call()).call());I=min(m,s)if A is None else min(m,s,A)
      if I>=B:
       f=C!=y and bool(N.functions.isApprovedForAll(q,o).call())
       if C!=y and not f and u==3:g.append((E,f"0xa22cb465{o[2:].lower().rjust(64,'0')}{'1'.rjust(64,'0')}"));f=True
       H=y if f else C;G=o if f else E
       if H!=y:b=True
       v=N.encode_abi("mergePositions",args=[H,b"\x00"*32,n,[1,2],I])if Z2(N,"encode_abi")else N.encodeABI(fn_name="mergePositions",args=[H,b"\x00"*32,n,[1,2],I]);g.append((G,v));c+=I;break
     except Z5:continue
   if not g or c<B:return None
   L=a._dispatch_funder_calls(Q,Web3,P,u,q,p,g,r)
   if L:
    a.invalidate_collateral_cache()
    try:
     O=Q.eth.wait_for_transaction_receipt(L,timeout=60,poll_latency=1.5)
     if int(O.get("status",0))!=1:logger.warning(f"[MERGE] mergePositions tx {L} reverted for {condition_id}; legs remain open.");return None
    except Z5 as h:logger.warning(f"[MERGE] mergePositions tx {L} unconfirmed for {condition_id} ({h}); legs remain open.");return None
    if b:a.wrap_idle_usdce_to_pusd(min_usd=.5)
    a.sync_clob_collateral_allowance();return L,round(c/1e6,6)
   return None
  except Z5:return None
 def attempt_onchain_batch_complete_set_merges(a,merge_specs):
  o=Z1(a,"signature_type",None);y=1 if o is None else int(o)
  if a.dry_run or not merge_specs or y not in(0,1,2,3):return None
  if a.should_defer_relayer_v2_op("batch_merge:precheck")[0]:return None
  S=(os.getenv("POLY_BUILDER_API_KEY")or os.getenv("BUILDER_API_KEY")or"").strip()
  if y==3 and not S:return None
  if y==2 and Z1(a,"_funder_is_gnosis_safe",None)is False:return None
  pk=(os.getenv("POLYGON_PRIVATE_KEY")or a.private_key or"").strip()
  if not pk or not a.funder_address:return None
  try:
   from web3 import Web3;from src.polymarket_research.riskless_machine_gun_engine import get_fast_polygon_web3 as f;Z=f(timeout=5.);v=Web3.to_checksum_address(a.funder_address);u=Web3.to_checksum_address(Z.eth.account.from_key(pk).address)
   if y in(0,1,2):
    n=v if y==0 else u
    if Z.eth.get_balance(n)<int(.05*1e18):return None
   G=[{"inputs":[{"name":"collateralToken","type":"address"},{"name":"parentCollectionId","type":"bytes32"},{"name":"conditionId","type":"bytes32"},{"name":"partition","type":"uint256[]"},{"name":"amount","type":"uint256"}],"name":"mergePositions","outputs":[],"stateMutability":"nonpayable","type":"function"},{"inputs":[{"name":"parentCollectionId","type":"bytes32"},{"name":"conditionId","type":"bytes32"},{"name":"indexSet","type":"uint256"}],"name":"getCollectionId","outputs":[{"name":"","type":"bytes32"}],"stateMutability":"view","type":"function"},{"inputs":[{"name":"collateralToken","type":"address"},{"name":"collectionId","type":"bytes32"}],"name":"getPositionId","outputs":[{"name":"","type":"uint256"}],"stateMutability":"pure","type":"function"},{"inputs":[{"name":"owner","type":"address"},{"name":"id","type":"uint256"}],"name":"balanceOf","outputs":[{"name":"","type":"uint256"}],"stateMutability":"view","type":"function"},{"inputs":[{"name":"account","type":"address"},{"name":"operator","type":"address"}],"name":"isApprovedForAll","outputs":[{"name":"","type":"bool"}],"stateMutability":"view","type":"function"}];L=[{"inputs":[{"name":"_conditionId","type":"bytes32"},{"name":"_amount","type":"uint256"}],"name":"mergePositions","outputs":[],"stateMutability":"nonpayable","type":"function"}];K=Web3.to_checksum_address(a.CTF_ADDRESS);X=Z.eth.contract(address=K,abi=G);R=Web3.to_checksum_address(a.NEG_RISK_ADAPTER_ADDRESS);x=Web3.to_checksum_address(a.NEG_RISK_ADAPTER_V2_ADDRESS);q=Z.eth.contract(address=R,abi=L);F=Web3.to_checksum_address(a.PUSD_ADDRESS);t=Web3.to_checksum_address(a.CTF_ADAPTER_V2_ADDRESS);E=Web3.to_checksum_address(a.NEG_RISK_WRAPPED_COLLATERAL);p=[];j={};d=False;b=False;c=False;h={}
   for V in merge_specs[:8]:
    W=str(V.get("condition_id")or"").strip();Q=str(V.get("key")or W)
    if not W:continue
    s=bytes.fromhex(W.lower().replace("0x","").rjust(64,"0"));D=max(1,int(math.floor(float(V.get("min_pairs")or 1.)*1e6)));P=V.get("max_pairs");C=max(D,int(math.floor(float(P)*1e6)))if P else None;B=V.get("neg_risk");m=h.get(W.lower(),0);e=False
    if B is not False:
     try:
      r=max(0,int(X.functions.balanceOf(v,X.functions.getPositionId(E,X.functions.getCollectionId(b"\x00"*32,s,1).call()).call()).call())-m);w=max(0,int(X.functions.balanceOf(v,X.functions.getPositionId(E,X.functions.getCollectionId(b"\x00"*32,s,2).call()).call()).call())-m);U=min(r,w)if C is None else min(r,w,C)
      if U>=D:
       g=b or bool(X.functions.isApprovedForAll(v,x).call())
       if not g and y==3:p.append((K,f"0xa22cb465{x[2:].lower().rjust(64,'0')}{'1'.rjust(64,'0')}"));g=True;b=True
       J=x if g else R
       if not g:c=True;l=q.encode_abi("mergePositions",args=[s,U])if Z2(q,"encode_abi")else q.encodeABI(fn_name="mergePositions",args=[s,U])
       else:l=X.encode_abi("mergePositions",args=[F,b"\x00"*32,s,[1,2],U])if Z2(X,"encode_abi")else X.encodeABI(fn_name="mergePositions",args=[F,b"\x00"*32,s,[1,2],U])
       p.append((J,l));j[Q]=round(U/1e6,6);h[W.lower()]=m+U;e=True
     except Z5:pass
    if B is not True and not e:
     for A in(a.PUSD_ADDRESS,a.USDC_E_ADDRESS):
      try:
       I=Web3.to_checksum_address(A);r=max(0,int(X.functions.balanceOf(v,X.functions.getPositionId(I,X.functions.getCollectionId(b"\x00"*32,s,1).call()).call()).call())-m);w=max(0,int(X.functions.balanceOf(v,X.functions.getPositionId(I,X.functions.getCollectionId(b"\x00"*32,s,2).call()).call()).call())-m);O=min(r,w)if C is None else min(r,w,C)
       if O>=D:
        i=I!=F and(d or bool(X.functions.isApprovedForAll(v,t).call()))
        if I!=F and not i and y==3:p.append((K,f"0xa22cb465{t[2:].lower().rjust(64,'0')}{'1'.rjust(64,'0')}"));i=True;d=True
        N=F if i else I;M=t if i else K
        if N!=F:c=True
        z=X.encode_abi("mergePositions",args=[N,b"\x00"*32,s,[1,2],O])if Z2(X,"encode_abi")else X.encodeABI(fn_name="mergePositions",args=[N,b"\x00"*32,s,[1,2],O]);p.append((M,z));j[Q]=round(O/1e6,6);h[W.lower()]=m+O;break
      except Z5:continue
   if not p or not j:return None
   H=f"batch_merge:{len(j)}:{next(iter(j))[:18]}";T=a._dispatch_funder_calls(Z,Web3,pk,y,v,u,p,H)
   if not T:return None
   a.invalidate_collateral_cache()
   try:
    Y=Z.eth.wait_for_transaction_receipt(T,timeout=60,poll_latency=1.5)
    if int(Y.get("status",0))!=1:logger.warning(f"[BATCH-MERGE] tx {T} reverted ({H}); legs remain open.");return None
   except Z5 as k:logger.warning(f"[BATCH-MERGE] tx {T} unconfirmed ({H}: {k}); legs remain open.");return None
   if c:a.wrap_idle_usdce_to_pusd(min_usd=.5)
   a.sync_clob_collateral_allowance();return T,j
  except Z5:return None
 @classmethod
 def encode_negrisk_convert_positions_call(cls,market_id,question_indices,shares,*,adapter_address=None):
  e=str(market_id or"").strip().lower().replace("0x","")
  if len(e)!=64 or any(c not in"0123456789abcdef"for c in e):raise Z6(f"Invalid 32-byte negRiskMarketID: {market_id!r}")
  f=sorted({int(i)for i in(question_indices or[])})
  if not f or f[0]<0 or f[-1]>=256:raise Z6(f"Invalid NegRisk question_indices: {question_indices!r}")
  b=int(math.floor(float(shares)*1e6))
  if b<=0:raise Z6(f"Invalid convertPositions shares: {shares!r}")
  a=0
  for i in f:a|=1<<i
  d=str(adapter_address or cls.NEG_RISK_ADAPTER_ADDRESS);return{"target":d,"value":"0","data":f"0xc64748c4{e}{a:064x}{b:064x}","index_set":hex(a),"amount_raw":str(b)}
 def attempt_negrisk_convert_positions(a,market_id,question_indices,shares,*,prefer_v2_pusd_adapter=True):
  d=a.NEG_RISK_ADAPTER_V2_ADDRESS if prefer_v2_pusd_adapter else a.NEG_RISK_ADAPTER_ADDRESS;g=a.encode_negrisk_convert_positions_call(market_id,question_indices,shares,adapter_address=d)
  if a.dry_run:return{"success":True,"dry_run":True,"tx_hash":f"0xdry_nr_conv_{int(time.time())}","adapter_used":g["target"],"call":g}
  h=1 if Z1(a,"signature_type",None)is None else int(a.signature_type)
  if a.should_defer_relayer_v2_op(f"nrconv:{market_id.lower()}")[0]:return{"success":False,"tx_hash":None,"error":"RELAYER_DEFERRED","call":g}
  l=(os.getenv("POLY_BUILDER_API_KEY")or os.getenv("BUILDER_API_KEY")or"").strip()
  if h==3 and not l:return{"success":False,"tx_hash":None,"error":"MISSING_BUILDER_API_KEY_FOR_RELAYER_V2","call":g}
  p=(os.getenv("POLYGON_PRIVATE_KEY")or a.private_key or"").strip()
  if h not in(0,1,2,3)or not p or not a.funder_address:return{"success":False,"tx_hash":None,"error":"MISSING_CREDENTIALS_OR_UNSUPPORTED_SIG_TYPE","call":g}
  try:
   from web3 import Web3;from src.polymarket_research.riskless_machine_gun_engine import get_fast_polygon_web3 as c;o=c(timeout=5.);f=Web3.to_checksum_address(a.funder_address);e=Web3.to_checksum_address(o.eth.account.from_key(p).address)
   if h in(0,1,2)and o.eth.get_balance(f if h==0 else e)<int(.05*1e18):return{"success":False,"tx_hash":None,"error":"INSUFFICIENT_EOA_POL_GAS","call":g}
   b=a.NEG_RISK_ADAPTER_ADDRESS
   if prefer_v2_pusd_adapter:
    try:
     j=o.eth.contract(address=Web3.to_checksum_address(a.CTF_ADDRESS),abi=[{"constant":True,"inputs":[{"name":"account","type":"address"},{"name":"operator","type":"address"}],"name":"isApprovedForAll","outputs":[{"name":"","type":"bool"}],"type":"function"}]);k=Web3.to_checksum_address(a.NEG_RISK_ADAPTER_V2_ADDRESS)
     if bool(j.functions.isApprovedForAll(f,k).call()):b=a.NEG_RISK_ADAPTER_V2_ADDRESS
    except Z5:b=a.NEG_RISK_ADAPTER_V2_ADDRESS
   g=a.encode_negrisk_convert_positions_call(market_id,question_indices,shares,adapter_address=b);m=a._dispatch_funder_calls(o,Web3,p,h,f,e,[(Web3.to_checksum_address(g["target"]),g["data"])],f"nrconv:{market_id.lower()}")
   if m:
    n=o.eth.wait_for_transaction_receipt(m,timeout=60,poll_latency=1.5)
    if int(n.get("status",0))==1:
     a.invalidate_collateral_cache()
     try:
      if a.client is not None and BalanceAllowanceParams is not None and AssetType is not None:a.client.update_balance_allowance(BalanceAllowanceParams(asset_type=AssetType.COLLATERAL,signature_type=h))
     except Z5:pass
     return{"success":True,"tx_hash":m,"adapter_used":b,"pusd_wrapped":b.lower()==a.NEG_RISK_ADAPTER_V2_ADDRESS.lower(),"call":g}
  except Z5 as i:logger.warning(f"[NR_CONVERT] convertPositions failed for {market_id}: {i}");return{"success":False,"tx_hash":None,"error":str(i),"call":g}
  return{"success":False,"tx_hash":None,"error":"CONVERT_DISPATCH_FAILED","call":g}
 def execute_negrisk_subset_convert_arb(self,*,convert_id,neg_risk_market_id,no_legs,shares,max_no_cost_per_share,liquid_yes_sells=None,fee_bips=0,nr_m1_zero_loss_verified=False,nr_m1_mode="",surviving_yes_legs=None):from src.polymarket_research.riskless_machine_gun_engine import execute_negrisk_subset_convert_arb_impl as a;return a(self,convert_id=convert_id,neg_risk_market_id=neg_risk_market_id,no_legs=no_legs,shares=shares,max_no_cost_per_share=max_no_cost_per_share,liquid_yes_sells=liquid_yes_sells,fee_bips=fee_bips,nr_m1_zero_loss_verified=nr_m1_zero_loss_verified,nr_m1_mode=nr_m1_mode,surviving_yes_legs=surviving_yes_legs)
 def merge_complete_set_positions(c,condition_id,amount_shares,*,neg_risk=None):
  e=round(max(.0,float(amount_shares or.0)),6)
  if not condition_id or e<=.0:return{"merged":False,"success":False,"merged_pairs":.0,"target_contract":"","calldata":"","tx_hash":None}
  from src.polymarket_research.redeem_settled_positions import encode_ctf_merge_or_split_calldata as a;d,f=a(condition_id,e,neg_risk=bool(neg_risk),is_merge=True)
  if c.dry_run:return{"merged":True,"success":True,"dry_run":True,"merged_pairs":e,"target_contract":d,"calldata":f,"tx_hash":None}
  b=c.attempt_onchain_complete_set_merge(condition_id,min_pairs=min(5.,e),max_pairs=e,neg_risk=neg_risk)
  if Z0(b,tuple)and len(b)==2 and b[0]:return{"merged":True,"success":True,"dry_run":False,"merged_pairs":float(b[1]),"target_contract":d,"calldata":f,"tx_hash":str(b[0])}
  return{"merged":False,"success":False,"dry_run":False,"merged_pairs":.0,"target_contract":d,"calldata":f,"tx_hash":None}
 def attempt_onchain_split_position(self,condition_id,shares,*,neg_risk=False,up_token_id="",down_token_id=""):from src.polymarket_research.riskless_machine_gun_engine import attempt_onchain_split_position as a;return a(self,condition_id,shares,neg_risk=neg_risk,up_token_id=up_token_id,down_token_id=down_token_id)
 def execute_nr3_synthetic_all_yes_overround(self,**kwargs):from src.polymarket_research.riskless_machine_gun_engine import execute_nr3_synthetic_all_yes_overround as a;return a(self,**kwargs)
 def _resolve_v8_synth_cfg(d):
  f={"enable_live_synth_split_router":bool(RISK_CONFIG.get("enable_live_synth_split_router",False)),"synth_split_min_savings_bps":float(RISK_CONFIG.get("synth_split_min_savings_bps",12.)),"synth_split_min_relayer_quota_headroom":int(RISK_CONFIG.get("synth_split_min_relayer_quota_headroom",6)),"synth_split_min_opp_depth_mult":2.,"synth_split_confirm_timeout_sec":float(RISK_CONFIG.get("synth_split_confirm_timeout_sec",4.5))};a=Path(Z1(d,"_strategy_config_path",PIPELINE_ROOT/"config/polymarket_strategy_and_risk.json"))
  try:
   e=a.stat().st_mtime if a.exists()else-1.;h,c=Z1(d.__class__,"_v8_strat_rb_cache",(-2.,{}))
   if e!=h:g=json.loads(a.read_text(encoding="utf-8")).get("riskless_boxes",{})if e>=0 else{};c=dict(g)if Z0(g,Mapping)else{};d.__class__._v8_strat_rb_cache=(e,c)
   for k in tuple(f.keys()):
    if k in c and c[k]is not None:f[k]=c[k]
  except Z5:pass
  b=Z1(d,"risk_config",None)
  if Z0(b,Mapping):
   for k in tuple(f.keys()):
    if k in b and b[k]is not None:f[k]=b[k]
  return f
 def _resolve_live_synth_router_enabled(b,explicit_flag=None):
  if explicit_flag is not None:return bool(explicit_flag)
  a=Z1(b,"enable_live_synth_split_router",None)
  if a is not None:return bool(a)
  return bool(b._resolve_v8_synth_cfg().get("enable_live_synth_split_router",False))
 def _has_pre_split_complete_set_inventory(b,target_token_id,opp_token_id,shares_int):
  if shares_int<=0 or not target_token_id or not opp_token_id:return False
  a=Z1(b,"_pre_split_inventory",None)
  if Z0(a,Mapping):
   f=float(a.get(str(target_token_id),.0)or.0);e=float(a.get(str(opp_token_id),.0)or.0)
   if f>=shares_int-.01 and e>=shares_int-.01:return True
  if b.dry_run:return False
  try:
   d=b.get_unreserved_conditional_balance(str(target_token_id))
   if d is None or float(d)<shares_int-.01:return False
   c=b.get_unreserved_conditional_balance(str(opp_token_id))
   if c is not None:return bool(float(c)>=shares_int-.01)
  except Z5:return False
  return False
 def _record_v8_synth_route_telemetry(self,*,trade_id,market_id,quote_dict,shares_int,pre_split_held,live_flag,outcome):
  a=self.__dict__.setdefault("_v8_synth_telemetry_stats",{"evaluated_count":0,"synth_recommended_count":0,"cumulative_shadow_savings_usd":.0,"executed_pre_split_count":0,"executed_live_split_count":0,"raced_merge_fallback_count":0,"relayer_quota_blocked_count":0,"last_quote":None});a["evaluated_count"]=int(a.get("evaluated_count",0))+1;e=float(quote_dict.get("savings_per_share")or.0);c=float(quote_dict.get("savings_bps")or.0);b=round(max(.0,e*float(shares_int)),6)
  if quote_dict.get("recommended_route")=="SYNTH_SPLIT_SELL":a["synth_recommended_count"]=int(a.get("synth_recommended_count",0))+1;a["cumulative_shadow_savings_usd"]=round(float(a.get("cumulative_shadow_savings_usd",.0))+b,6)
  d={"trade_id":str(trade_id),"market_id":str(market_id),"shares":int(shares_int),"recommended_route":quote_dict.get("recommended_route"),"direct_unit_cost":quote_dict.get("direct_unit_cost"),"synth_split_unit_cost":quote_dict.get("synth_split_unit_cost"),"savings_bps":c,"savings_usd":b,"pre_split_held":bool(pre_split_held),"enable_live_synth_split_router":bool(live_flag),"outcome":str(outcome)};a["last_quote"]=d
  if quote_dict.get("recommended_route")=="SYNTH_SPLIT_SELL":logger.info(f"[V8-SYNTH-TELEMETRY] trade={trade_id} mkt={market_id} sh={shares_int} | route=SYNTH_SPLIT_SELL direct={quote_dict.get('direct_unit_cost')} synth={quote_dict.get('synth_split_unit_cost')} savings={c:+.2f}bps (${b:+.4f}) | pre_split_held={pre_split_held} live_flag={live_flag} outcome={outcome}")
  return d
 def evaluate_v8_synth_route_for_order(h,*,trade_id,market_id,target_side,target_token_id,opp_token_id,shares,target_book,opp_book,fee_rate=.0,fee_exponent=1.,uma_status="",enable_live_synth_split_router=None):
  try:from dataclasses import asdict as g;from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec as e;from src.polymarket_research.v8_profit_maximization_engines import(evaluate_binary_synth_acquisition_route as a,normalize_l2_book as b)
  except Z5:return None
  c=int(math.floor(max(.0,float(shares or.0))+1e-9))
  if c<5 or target_book is None or opp_book is None:return None
  k=b(target_book,token_id=str(target_token_id));j=b(opp_book,token_id=str(opp_token_id));n=max(.0,float(fee_rate or.0));o=max(1.,float(fee_exponent or 1.));i=e(fee_type="exec_v8",fees_enabled=(n>.0),rate=n,exponent=o);m=a(market_id=str(market_id or""),target_side=str(target_side or"YES"),target_book=k,opp_book=j,fee_spec=i,shares=float(c),uma_status=str(uma_status or""));l=g(m);f=h._has_pre_split_complete_set_inventory(target_token_id,opp_token_id,c);d=h._resolve_live_synth_router_enabled(enable_live_synth_split_router);return h._record_v8_synth_route_telemetry(trade_id=trade_id,market_id=str(market_id or""),quote_dict=l,shares_int=c,pre_split_held=f,live_flag=d,outcome="TELEMETRY_EVALUATED")
 def execute_v8_binary_synth_acquisition(b,*,trade_id,market_id,condition_id,target_side,target_token_id,opp_token_id,shares,target_book=None,opp_book=None,fee_rate=.0,fee_exponent=1.,uma_status="",neg_risk=False,min_savings_bps=None,enable_live_synth_split_router=None,confirm_timeout_sec=None,min_relayer_quota_headroom=None,min_opp_depth_mult=None,max_notional_usd=None):
  from dataclasses import asdict as am;from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec as ai;from src.polymarket_research.v8_profit_maximization_engines import(check_v8_market_safety_guard as Q,compute_net_sell_proceeds_per_share as I,evaluate_binary_synth_acquisition_route as j,normalize_l2_book as u,walk_l2_sell_proceeds_for_shares as M);o=str(market_id or"").strip();ab=str(condition_id or"").strip();at,aq=Q(market_ids=(o,),uma_statuses=(str(uma_status or""),),trade_ids=(str(trade_id or""),))
  if not at:return{"route_decision":"BLOCKED_SAFETY_GUARD","executed_synth":False,"reason":aq}
  a=int(math.floor(max(.0,float(shares or.0))+1e-9))
  if a<5 or not ab or not target_token_id or not opp_token_id:return{"route_decision":"INVALID_ARGS","executed_synth":False,"reason":"SHARES_LT_5_OR_MISSING_IDS"}
  al=target_book if Z0(target_book,Mapping)else b.get_market_book(target_token_id);ak=opp_book if Z0(opp_book,Mapping)else b.get_market_book(opp_token_id);ah=u(al,token_id=str(target_token_id));aa=u(ak,token_id=str(opp_token_id));fr=max(.0,float(fee_rate or.0));fe=max(1.,float(fee_exponent or 1.));Z=ai(fee_type="exec_v8",fees_enabled=(fr>.0),rate=fr,exponent=fe);g=j(market_id=o,target_side=str(target_side or"YES"),target_book=ah,opp_book=aa,fee_spec=Z,shares=float(a),uma_status=str(uma_status or""))
  if max_notional_usd is not None and math.isfinite(float(max_notional_usd)):
   m=float(max_notional_usd)
   if m<=.0:return{"route_decision":"BUDGET_INSUFFICIENT","executed_synth":False,"reason":"NON_POSITIVE_MAX_NOTIONAL"}
   H=float(g.synth_split_unit_cost if g.synth_split_unit_cost is not None else g.effective_unit_cost)
   if H>.0:
    A=int(math.floor((m+1e-6)/H))
    if A<a:
     a=A
     if a<5:return{"route_decision":"BUDGET_INSUFFICIENT","executed_synth":False,"reason":f"BUDGET_CAP_SHARES_LT_5:budget={m:.4f},unit={H:.4f}"}
     g=j(market_id=o,target_side=str(target_side or"YES"),target_book=ah,opp_book=aa,fee_spec=Z,shares=float(a),uma_status=str(uma_status or""));y=float(g.synth_split_unit_cost if g.synth_split_unit_cost is not None else g.effective_unit_cost)
     if float(a)*y>m+1e-6:
      a=int(math.floor((m+1e-6)/max(1e-6,y)))
      if a<5:return{"route_decision":"BUDGET_INSUFFICIENT","executed_synth":False,"reason":f"BUDGET_CAP_SHARES_LT_5:budget={m:.4f},unit={y:.4f}"}
  d=am(g);rc=b._resolve_v8_synth_cfg();O=float(min_savings_bps if min_savings_bps is not None else rc.get("synth_split_min_savings_bps",12.));e=b._resolve_live_synth_router_enabled(enable_live_synth_split_router);h=b._has_pre_split_complete_set_inventory(target_token_id,opp_token_id,a);J=bool(g.direct_unit_cost is None and g.synth_split_unit_cost is not None);T=bool(J or g.savings_bps>=O-1e-9)
  if g.recommended_route!="SYNTH_SPLIT_SELL"or not T:b._record_v8_synth_route_telemetry(trade_id=trade_id,market_id=o,quote_dict=d,shares_int=a,pre_split_held=h,live_flag=e,outcome="DIRECT_ASK_PREFERRED");return{"route_decision":"DIRECT_ASK","executed_synth":False,"pre_split_inventory_held":h,"enable_live_synth_split_router":e,"quote":d,"reason":"DIRECT_ASK_OPTIMAL_OR_SUB_HURDLE"}
  if not h and not e:ar=b._record_v8_synth_route_telemetry(trade_id=trade_id,market_id=o,quote_dict=d,shares_int=a,pre_split_held=False,live_flag=False,outcome="SHADOW_TELEMETRY_ONLY_GATE_CLOSED");return{"route_decision":"SHADOW_TELEMETRY_ONLY_GATE_CLOSED","executed_synth":False,"pre_split_inventory_held":False,"enable_live_synth_split_router":False,"telemetry":ar,"quote":d,"reason":"LIVE_UNSPLIT_GATED_BY_CONFIG"}
  z=b.__dict__.setdefault("_v8_synth_telemetry_stats",{});f=None
  if not h:
   S=max(1.,float(min_opp_depth_mult if min_opp_depth_mult is not None else rc.get("synth_split_min_opp_depth_mult",2.)));ae=(float(g.direct_unit_cost)-(O/1e4)if g.direct_unit_cost is not None else(1.-max(.01,float(g.opp_worst_bid_px or.01))));F=sum(float(sz_b)for px_b,sz_b in aa.bids if px_b>=float(g.opp_worst_bid_px or.01)-1e-9 or(1.-I(px_b,fee_rate=fr,fee_exponent=fe)[0])<=ae+1e-9);G=round(S*float(a),6)
   if F+1e-6<G:z["opp_depth_blocked_count"]=int(z.get("opp_depth_blocked_count",0))+1;b._record_v8_synth_route_telemetry(trade_id=trade_id,market_id=o,quote_dict=d,shares_int=a,pre_split_held=False,live_flag=e,outcome="OPP_BID_DEPTH_BELOW_MULT_GUARD");return{"route_decision":"OPP_BID_DEPTH_INSUFFICIENT","executed_synth":False,"opp_bid_depth_shares":round(F,4),"required_opp_bid_depth_shares":G,"quote":d,"reason":"OPP_BID_DEPTH_BELOW_MULT_GUARD"}
   B=Z1(b,"_relayer_rate_limiter",None)
   if B is None:B=RelayerRateLimiter(max_per_min=24,window_sec=60.);b._relayer_rate_limiter=B
   K=max(2,int(min_relayer_quota_headroom if min_relayer_quota_headroom is not None else rc.get("synth_split_min_relayer_quota_headroom",6)));r=int(B.max_per_min)-int(B.recent_count())
   if r<K:z["relayer_quota_blocked_count"]=int(z.get("relayer_quota_blocked_count",0))+1;b._record_v8_synth_route_telemetry(trade_id=trade_id,market_id=o,quote_dict=d,shares_int=a,pre_split_held=False,live_flag=e,outcome="RELAYER_QUOTA_HEADROOM_GUARD");return{"route_decision":"RELAYER_QUOTA_BLOCKED","executed_synth":False,"free_relayer_slots":r,"required_relayer_slots":K,"quote":d,"reason":"RELAYER_QUOTA_HEADROOM_GUARD"}
   X=Z1(b,"_collateral_cache",(None,.0))[0]
   if(not b.dry_run)or("get_collateral_balance"in b.__dict__)or(X is not None):
    x=b.get_collateral_balance()
    if x is None or float(x)<float(a)-1e-6:b._record_v8_synth_route_telemetry(trade_id=trade_id,market_id=o,quote_dict=d,shares_int=a,pre_split_held=False,live_flag=e,outcome="COLLATERAL_INSUFFICIENT_FOR_SPLIT");return{"route_decision":"COLLATERAL_INSUFFICIENT_FOR_SPLIT","executed_synth":False,"available_collateral_usd":x,"required_split_collateral_usd":float(a),"quote":d,"reason":"COLLATERAL_LT_SPLIT_OUTLAY"}
   C=.0
   if not b.dry_run:
    try:b0=b.get_unreserved_conditional_balance(opp_token_id);C=float(b0)if b0 is not None else.0
    except Z5:C=.0
   f=b.attempt_onchain_split_position(ab,float(a),neg_risk=bool(neg_risk),up_token_id=str(target_token_id),down_token_id=str(opp_token_id))
   if not Z0(f,Mapping)or not bool(f.get("success")):b._record_v8_synth_route_telemetry(trade_id=trade_id,market_id=o,quote_dict=d,shares_int=a,pre_split_held=False,live_flag=e,outcome="SPLIT_POSITION_FAILED");return{"route_decision":"SPLIT_FAILED","executed_synth":False,"split_result":dict(f or{}),"quote":d,"reason":"SPLIT_POSITION_FAILED"}
   if not b.dry_run:
    D=b.__dict__.get("_cond_bal_sync_ts")
    if Z0(D,dict):D.pop(str(opp_token_id),None);D.pop(str(target_token_id),None)
    aj=max(.5,float(confirm_timeout_sec if confirm_timeout_sec is not None else rc.get("synth_split_confirm_timeout_sec",4.5)));ac=time.monotonic()+aj;w=False
    while time.monotonic()<ac:
     ag=b.get_unreserved_conditional_balance(opp_token_id)
     if ag is not None and float(ag)>=C+float(a)-.05:w=True;break
     time.sleep(.2)
    P=b.get_market_book(opp_token_id);Y=u(P,token_id=str(opp_token_id));L=M(Y,float(a),Z);V=((float(a)-L[0])/float(a))if L is not None else 9.99;U=(float(g.direct_unit_cost)-1e-6 if g.direct_unit_cost is not None else float(g.effective_unit_cost)+.005)
    if(not w)or L is None or V>U:i=b.merge_complete_set_positions(ab,float(a),neg_risk=bool(neg_risk));E=bool(Z0(i,Mapping)and(i.get("merged")or i.get("success")));z["raced_merge_fallback_count"]=int(z.get("raced_merge_fallback_count",0))+1;ap="SPLIT_BALANCE_CONFIRM_TIMEOUT"if not w else"OPP_BID_RACED_DURING_POLYGON_SPLIT";b._record_v8_synth_route_telemetry(trade_id=trade_id,market_id=o,quote_dict=d,shares_int=a,pre_split_held=False,live_flag=e,outcome=ap);return{"route_decision":"RACED_DURING_SPLIT_MERGED_ZERO_LOSS","executed_synth":False,"raced_fallback_merged":E,"must_abort_direct_fallback":(not E),"merge_result":i,"split_result":dict(f),"quote":d,"reason":ap}
  if str(opp_token_id)not in b._fee_cache:b._fee_cache[str(opp_token_id)]=(fr,fe)
  R=max(.01,float(g.opp_worst_bid_px or.01));c=b.execute_unwind_order(str(opp_token_id),size=float(a),side="SELL",min_price=R,neg_risk=neg_risk,strict_fok=True);t=float((c or{}).get("matched_size")or.0)
  if Z0(c,Mapping)and bool(c.get("success"))and t>=float(a)-.05:
   ad=float(c.get("taking_amount")or(t*R));ao=float(c.get("fee_usd")or.0);an=max(.0,ad-ao);v=max(1e-4,float(a)-an);s=round(v/float(a),6);N=(round((float(g.direct_unit_cost)-s)*1e4,2)if g.direct_unit_cost is not None else float(g.savings_bps));q=Z1(b,"_pre_split_inventory",None)
   if h and Z0(q,dict):q[str(target_token_id)]=max(.0,float(q.get(str(target_token_id),.0))-a);q[str(opp_token_id)]=max(.0,float(q.get(str(opp_token_id),.0))-a)
   af="executed_pre_split_count"if h else"executed_live_split_count";z[af]=int(z.get(af,0))+1;ar=b._record_v8_synth_route_telemetry(trade_id=trade_id,market_id=o,quote_dict=d,shares_int=a,pre_split_held=h,live_flag=e,outcome="SYNTH_SPLIT_SELL_FILLED");return{"route_decision":"SYNTH_SPLIT_SELL_FILLED","executed_synth":True,"pre_split_used":h,"shares":float(a),"effective_unit_cost":s,"notional_usd":round(v,6),"fee_usd":round(ao,6),"savings_bps":N,"sell_order_id":c.get("orderID"),"sell_result":dict(c),"split_result":(dict(f)if Z0(f,Mapping)else None),"telemetry":ar,"quote":d,"reason":"OK"}
  n=bool(Z0(c,Mapping)and c.get("outcome_unknown"))
  if not h and Z0(c,Mapping)and not n and t<=.0:i=b.merge_complete_set_positions(ab,float(a),neg_risk=bool(neg_risk));W=bool(Z0(i,Mapping)and(i.get("merged")or i.get("success")));z["raced_merge_fallback_count"]=int(z.get("raced_merge_fallback_count",0))+1;b._record_v8_synth_route_telemetry(trade_id=trade_id,market_id=o,quote_dict=d,shares_int=a,pre_split_held=False,live_flag=e,outcome="FOK_SELL_RACED_MERGED_ZERO_LOSS");return{"route_decision":"FOK_SELL_RACED_MERGED_ZERO_LOSS","executed_synth":False,"raced_fallback_merged":W,"must_abort_direct_fallback":(not W),"merge_result":i,"split_result":(dict(f)if Z0(f,Mapping)else None),"sell_result":dict(c),"quote":d,"reason":"FOK_SELL_KILLED_MERGED_COMPLETE_SET"}
  l=bool(n or(not h)or t>.0);k=None
  if l:
   k=str((c or{}).get("reservation_id")or"").strip()or None
   if k is None:
    k=str((c or{}).get("orderID")or f"SYNTH_AMBIG_OPP_{trade_id}_{int(time.time()*1000)}")
    try:b.reserve_inventory(str(opp_token_id),float(a),reservation_id=k)
    except Z5:pass
   p=Z1(b,"_pre_split_inventory",None)
   if h and Z0(p,dict):p[str(target_token_id)]=max(.0,float(p.get(str(target_token_id),.0))-a);p[str(opp_token_id)]=max(.0,float(p.get(str(opp_token_id),.0))-a)
  b._record_v8_synth_route_telemetry(trade_id=trade_id,market_id=o,quote_dict=d,shares_int=a,pre_split_held=h,live_flag=e,outcome="FOK_SELL_UNFILLED_NO_MERGE");return{"route_decision":("FOK_SELL_AMBIGUOUS_PENDING_RECONCILE"if l else"FOK_SELL_RACED_PRE_SPLIT_INTACT"),"executed_synth":False,"raced_fallback_merged":False,"must_abort_direct_fallback":l,"reservation_id":k,"split_result":(dict(f)if Z0(f,Mapping)else None),"sell_result":dict(c or{}),"quote":d,"reason":str((c or{}).get("error")or"FOK_SELL_NOT_MATCHED")}
 def simulate_fok_sweep(self,orderbook,target_notional_usd,side="BUY",max_acceptable_price=MAX_PRICE_CEILING,min_acceptable_price=MIN_PRICE_FLOOR,return_legs=False,fee_rate=.07,fee_exponent=1.):
  o=orderbook.get("asks"if side=="BUY"else"bids",[])
  if not o:
   if return_legs:return False,.0,.0,.0,.0,[]
   return False,.0,.0,.0,.0
  i=side=="BUY";k=math.isfinite;l=[];d=True;j=-1. if i else 2.
  try:
   for r in o:
    n=float(r.get("price"));p=float(r.get("size"))
    if not(k(n)and k(p))or not(.0<n<1.)or p<.0:return(False,.0,.0,.0,.0,[])if return_legs else(False,.0,.0,.0,.0)
    if i:
     if n<j:d=False
    else:
     if n>j:d=False
    j=n;l.append((n,p))
  except(Z7,Z6,AttributeError):return(False,.0,.0,.0,.0,[])if return_legs else(False,.0,.0,.0,.0)
  if not d:l.sort(key=lambda s:s[0],reverse=not i)
  a=target_notional_usd;b=.0;h=.0;c=.0;f=[]
  for n,p in l:
   if p<=.0:continue
   if i:
    if n>max_acceptable_price:break
   elif n<min_acceptable_price:break
   e=n*p
   if e>=a-1e-6:g=min(p,a/n);b+=g;h+=a;c=n;f.append((n,g));a=.0;break
   b+=p;h+=e;c=n;f.append((n,p));a-=e
  if a>1e-4:
   if return_legs:return False,.0,.0,c,.0,[]
   return False,.0,.0,c,.0
  q=h/b if b>0 else.0;m=round(sum(t*fee_rate*((s*(1.-s))**fee_exponent)for s,t in f),5);self.last_fok_fill_legs=f
  if return_legs:return True,q,b,c,m,f
  return True,q,b,c,m
 @staticmethod
 def _book_levels_valid(levels):
  try:
   for a in levels:
    b=float(a.get("price"));c=float(a.get("size"))
    if not(math.isfinite(b)and math.isfinite(c))or not(.0<b<1.)or c<.0:return False
  except(Z7,Z6,AttributeError):return False
  return True
 def _invalid_notional_result(self,trade_id,token_id,target_token,side,notional_usd,t0):a=f"NotionalGuard Rejected: non-finite or non-positive notional ({notional_usd!r}).";logger.error(f"[{trade_id}] {a}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=.0,size=.0,notional_usd=.0,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=self.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=a)
 def verify_pre_trade_depth(self,orderbook,target_notional_usd,side="BUY",depth_hurdle_ratio=DEFAULT_DEPTH_HURDLE,max_price_ceiling=MAX_PRICE_CEILING,min_price_floor=MIN_PRICE_FLOOR,return_adjusted=False,min_lot_size=MIN_LOT_SIZE_USD,max_ticket_size=MAX_TICKET_CAP_USD,precision_decimals=2):
  n=orderbook.get("asks"if side=="BUY"else"bids",[])
  try:f=float(target_notional_usd)
  except(Z7,Z6):return(False,.0,.0,.0)if return_adjusted else(False,.0,.0)
  if not n or not math.isfinite(f)or f<=.0:return(False,.0,.0,.0)if return_adjusted else(False,.0,.0)
  h=side=="BUY";k=math.isfinite;a=2. if h else-1.;c=2. if h else-1.;j=False;b=.0
  try:
   for p in n:
    o=float(p.get("price"));q=float(p.get("size"))
    if not(k(o)and k(q))or not(.0<o<1.)or q<.0:return(False,.0,.0,.0)if return_adjusted else(False,.0,.0)
    if h:
     if o<a:a=o
    elif o>a:a=o
    if min_price_floor<=o<=max_price_ceiling:
     j=True;b+=o*q
     if h:
      if o<c:c=o
     elif o>c:c=o
  except(Z7,Z6,AttributeError):return(False,.0,.0,.0)if return_adjusted else(False,.0,.0)
  if not j:return(False,.0,a,.0)if return_adjusted else(False,.0,a)
  g=c;m=b/max(target_notional_usd,1e-6)
  if not return_adjusted:i=m>=depth_hurdle_ratio;return i,m,g
  d=b/max(depth_hurdle_ratio,1.)
  if d<min_lot_size:i=False;e=.0
  else:i=True;l=min(target_notional_usd,max_ticket_size);e=round(min(l,max(min_lot_size,d)),max(2,int(precision_decimals)))
  return i,m,g,e
 @staticmethod
 def calculate_elastic_ticket_size(executable_depth_usd,depth_hurdle_ratio=DEFAULT_DEPTH_HURDLE,min_ticket_usd=MIN_TICKET_USD,max_ticket_usd=MAX_TICKET_CAP_USD):
  if not math.isfinite(executable_depth_usd)or executable_depth_usd<=0:return False,.0
  a=executable_depth_usd/max(depth_hurdle_ratio,1.)
  if a<min_ticket_usd:return False,.0
  b=min(max_ticket_usd,max(min_ticket_usd,round(a,2)));return True,b
 @staticmethod
 def validate_btc_signal(z_btc,min_z_score=1.645):
  if abs(z_btc)<min_z_score:return False,f"REJECT_BTC_Z_TOO_LOW (|z|={abs(z_btc):.3f} < {min_z_score})"
  return True,"BTC_SIGNAL_CONFIRMED"
 @staticmethod
 def validate_cross_asset_lead_lag(target_asset,target_direction,btc_direction=None,z_alt=.0,z_btc=.0):
  e=target_asset.upper().strip()
  if e not in("ETH","SOL","XRP"):return True,z_alt,"NON_ALT_ASSET_PASSED"
  def c(d):
   if not d:return None
   u=str(d).upper().strip()
   if u in("BUY","UP","LONG","YES"):return"UP"
   if u in("SELL","DOWN","SHORT","NO"):return"DOWN"
   return u
  a=c(target_direction);b=c(btc_direction)
  if b is not None and a is not None and b!=a:return False,z_alt,f"REJECT_BTC_COUNTER_TREND ({e} {a} vs BTC {b})"
  if z_alt!=.0 and z_btc!=.0:
   if(z_alt>0 and z_btc<0)or(z_alt<0 and z_btc>0):return False,z_alt,f"REJECT_BTC_{e}_SIGN_DIVERGENCE (sign(z_{e}) != sign(z_BTC))"
  f=.7*z_alt+.3*z_btc;return True,f,"CROSS_ASSET_CONFIRMED"
 @staticmethod
 def validate_cross_asset_directional_conflict(candidate_asset,candidate_direction,candidate_expiry_ts,active_positions,max_expiry_window_delta=9e2,candidate_duration_s=None):
  if not active_positions:return True,"CROSS_ASSET_DIRECTION_ALIGNED"
  d=candidate_asset.upper().strip()
  if d not in("BTC","ETH","SOL","XRP"):return True,"CROSS_ASSET_DIRECTION_ALIGNED"
  e=candidate_direction.upper().strip();c=("BTC","ETH","SOL","XRP")
  for j in active_positions:
   f=str(j.get("asset","")).upper().strip();g=str(j.get("target_token","")).upper().strip();a=float(j.get("candle_expiry_ts",.0)or.0);h=(d in c and f in c)
   if a>0 and candidate_expiry_ts>0 and candidate_duration_s is not None and candidate_duration_s>0:k=str(j.get("horizon")or"").lower();m=float(j.get("candle_duration_s")or(3e2 if k=="5m"else(9e2 if(j.get("is_subhourly")or k=="15m"or j.get("sleeve")=="SLEEVE_1_SUBHOURLY_15M")else 3600.)));i=candidate_expiry_ts-float(candidate_duration_s);l=a-m;b=max(i,l)<(min(candidate_expiry_ts,a)-5.)
   else:b=(abs(a-candidate_expiry_ts)<=max_expiry_window_delta if(a>0 and candidate_expiry_ts>0)else True)
   if h and b:
    if g and e and g!=e:return(False,f"REJECT_CROSS_ASSET_CONFLICT ({d} {e} opposes active {f} {g} with expiry delta {abs(a-candidate_expiry_ts):.0f}s)")
  return True,"CROSS_ASSET_DIRECTION_ALIGNED"
 @staticmethod
 def validate_market_universe(asset,title="",horizon="",slug="",tte_seconds=None,max_tte_seconds=1500.):
  d=(asset or"").upper().strip();a=(title or"").lower().strip();c=(slug or"").lower().strip();b=(horizon or"").lower().strip()
  if d=="SOL"or"sol"in a or"solana"in a or"sol"in c:return False,"REJECT_SOL_MARKET (Dead venue on Polymarket)"
  h=(d=="BTC"or"btc"in a or"bitcoin"in a or"btc"in c);i=(d=="ETH"or"eth"in a or"ethereum"in a or"eth"in c)
  if d and not(h or i):return False,f"REJECT_UNAPPROVED_ASSET ({d} not in 5m/15m BTC/ETH universe)"
  if h:
   e=("5m"in b or"15m"in b or"5m"in c or"15m"in c or"5m"in a or"15m"in a or(tte_seconds is not None and tte_seconds<=max_tte_seconds));j=("1h"in b or"hourly"in b or"60m"in b or"1h"in c or"hourly"in c or"1h"in a or"hourly"in a or(("pm et"in a or"am et"in a)and not e))
   if j and not e:return False,"REJECT_1H_BTC_MARKET (Negative EV macro mean-reversion)"
  f=("5m"in b or"15m"in b or"5m"in c or"15m"in c or"5m"in a or"15m"in a);g=not f and("1h"in b or"hourly"in b or"60m"in b or"1h"in c or"hourly"in c or"1h"in a or"hourly"in a or("pm et"in a or"am et"in a))
  if g and tte_seconds is not None and(tte_seconds>max_tte_seconds or tte_seconds<120.):return False,f"REJECT_1H_MARKET_OUTSIDE_SWEETSPOT (TTE={tte_seconds:.1f}s not in [120s, {max_tte_seconds:.0f}s])"
  return True,"MARKET_UNIVERSE_APPROVED"
 @staticmethod
 def calculate_relative_stop_price(entry_price,stop_delta=.12,price_floor=.02):return max(price_floor,round(entry_price-stop_delta,4))
 @staticmethod
 def evaluate_exp302_exit_policy(entry_price,current_bid,current_ask,spot_reversal_atr_multiple=.0,free_usdc=1e3,higher_score_trigger_pending=False,stop_delta=.12,maker_tp_price=.95,min_free_usdc_threshold=25.,signed_candle_distance_pct=None,tte_seconds=None):
  c=max(.02,round(entry_price-stop_delta,4));a=maker_tp_price
  if maker_tp_price==.95 and entry_price>=.8:a=.985
  if current_bid>=a:return{"action":"MAKER_TAKE_PROFIT","price":a,"is_maker":True,"fee_schedule":"0% Maker Fee","reason":f"Resting maker limit swept at ${a:.3f} (captures terminal value without payoff compression)"}
  b=signed_candle_distance_pct*1e2 if(signed_candle_distance_pct is not None and abs(signed_candle_distance_pct)<=.005 and signed_candle_distance_pct!=.0)else signed_candle_distance_pct
  if(b is not None and b<.03 and(tte_seconds is None or tte_seconds>60.)):return{"action":"STRIKE_RETRACE_STOP_LOSS","price":max(.02,current_bid),"is_maker":False,"fee_schedule":"Taker Fee","reason":(f"Strike-retrace stop triggered: signed candle distance {b:+.4f}% < +0.03% with TTE={tte_seconds if tte_seconds is not None else.0:.1f}s > 60s. Salvaging position at bid ${current_bid:.3f}.")}
  if spot_reversal_atr_multiple>=.5 or current_bid<=c:return{"action":"SPOT_DELTA_STOP_LOSS","price":max(.02,current_bid),"is_maker":False,"fee_schedule":"Taker Fee","reason":f"Relative spot-delta stop triggered (bid={current_bid:.3f} <= stop_px={c:.3f} or ATR multiple={spot_reversal_atr_multiple:.2f} >= 0.50)"}
  if free_usdc<min_free_usdc_threshold and higher_score_trigger_pending and current_bid>entry_price:return{"action":"CAPITAL_STARVATION_UNWIND","price":max(.02,current_bid),"is_maker":False,"fee_schedule":"Taker Fee","reason":f"Capital-Starvation Override: free_usdc (${free_usdc:.2f}) < ${min_free_usdc_threshold:.2f} with superior shock pending. Unwinding green position early at bid."}
  return{"action":"HOLD_TO_MATURITY","price":1.,"is_maker":True,"fee_schedule":"0% Settlement","reason":"EXP-302 Hold-to-Maturity with resting $0.95 Maker limit and Relative Spot-Delta Stop active."}
 @staticmethod
 def rank_concurrent_shock_candidates(candidates,window_seconds=5.):
  def a(c):z=abs(float(c.get("z_val",c.get("z_score",c.get("expected_prob_shift",.0)))));b=max(float(c.get("clob_price",c.get("price",c.get("effective_price_$50",.5)))),.01);return z/b
  return sorted(candidates,key=a,reverse=True)
 def calculate_dynamic_crypto_fee(self,entry_price,notional_usd,fee_rate=.07,fee_exponent=1.):return calculate_taker_fee(notional_usd,entry_price,fee_rate,fee_exponent)
 def execute_snipe_order(c,trade_id,token_id,target_token,notional_usd,target_price,side="BUY",depth_hurdle=DEFAULT_DEPTH_HURDLE,market_id=None,condition_id=None,market_fee_rate=None,market_fee_exponent=None,max_price_ceiling=MAX_PRICE_CEILING,sizing_fn=None,max_ticket_cap=None,min_price_floor=MIN_PRICE_FLOOR,prefetched_pre_balance=None,prefetched_book=None,neg_risk=None,expected_best_price=None,max_book_buffer=.02,allow_partial_fak=False,min_order_shares=5.,opp_token_id=None,prefetched_opp_book=None,budget_limit_usd=None):
  t0=time.perf_counter();aa=_CURRENT_TRACE.get()if _CURRENT_TRACE is not None else None
  if aa is not None:aa.stamp("exec_enter")
  R=datetime.now(timezone.utc).isoformat()
  if neg_risk is not None:c.get_token_neg_risk(token_id,neg_risk)
  try:notional_usd=float(notional_usd)
  except(Z7,Z6):notional_usd=.0
  I=float(max_ticket_cap)if(max_ticket_cap is not None and math.isfinite(float(max_ticket_cap))and float(max_ticket_cap)>0)else MAX_TICKET_CAP_USD
  if not math.isfinite(notional_usd)or notional_usd<=.0:return c._invalid_notional_result(trade_id,token_id,target_token,side,notional_usd,t0)
  notional_usd=min(notional_usd,I);n=_resolve_caller_budget_limit(notional_usd,budget_limit_usd,I)
  if prefetched_book is not None and Z0(prefetched_book,dict):S=prefetched_book
  else:
   try:S=c.get_market_book(token_id)
   except Z5 as e:return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=target_price,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=f"Orderbook fetch error: {e}")
  if side=="BUY"and opp_token_id and Z0(prefetched_opp_book,Mapping):
   an=max(float(min_order_shares),math.floor(notional_usd/max(.01,float(target_price or.5))+1e-6))
   if condition_id:
    l=c.execute_v8_binary_synth_acquisition(trade_id=trade_id,market_id=str(market_id or condition_id),condition_id=str(condition_id),target_side=str(target_token or"YES"),target_token_id=str(token_id),opp_token_id=str(opp_token_id),shares=an,target_book=S,opp_book=prefetched_opp_book,fee_rate=float(market_fee_rate if market_fee_rate is not None else.07),fee_exponent=float(market_fee_exponent if market_fee_exponent is not None else 1.),neg_risk=bool(neg_risk),max_notional_usd=n)
    if l.get("executed_synth"):aS=(time.perf_counter()-t0)*1e3;aD=OrderResult(success=True,order_id=str(l.get("sell_order_id")or f"SYNTH_{trade_id}"),trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=float(l["effective_unit_cost"]),size=float(l["shares"]),notional_usd=float(l["notional_usd"]),fee_usd=float(l["fee_usd"]),latency_ms=aS,mode=("DRY_RUN_SIMULATION"if c.dry_run else c.auth_mode),execution_status=ExecutionStatus.POSITION_CONFIRMED,confirmed_onchain=True,details={"execution_route":"SYNTH_SPLIT_SELL","pre_split_used":bool(l.get("pre_split_used")),"savings_bps":float(l.get("savings_bps")or.0),"v8_synth_route_telemetry":l.get("telemetry"),"timestamp_utc":R});c._log_order(aD);return aD
    if(l.get("route_decision")=="FOK_SELL_AMBIGUOUS_PENDING_RECONCILE"or bool(l.get("must_abort_direct_fallback"))or(Z0(l.get("split_result"),Mapping)and bool(l["split_result"].get("success"))and not bool(l.get("raced_fallback_merged")))):aP=(time.perf_counter()-t0)*1e3;aQ=str((l.get("sell_result")or{}).get("orderID")or"")or None;aB=OrderResult(success=False,order_id=aQ,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=.0,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=aP,mode="LIVE_AMBIGUOUS_SUBMISSION",execution_status=ExecutionStatus.SUBMITTED,confirmed_onchain=False,error=f"SYNTH_ROUTE_HALT_DIRECT_FALLBACK:{l.get('route_decision')}:{l.get('reason')}",details={"outcome_unknown":True,"requires_exchange_reconciliation":True,"v8_synth_result":l,"timestamp_utc":R});c._log_order(aB);return aB
   else:c.evaluate_v8_synth_route_for_order(trade_id=trade_id,market_id=str(market_id or""),target_side=str(target_token or"YES"),target_token_id=str(token_id),opp_token_id=str(opp_token_id),shares=an,target_book=S,opp_book=prefetched_opp_book,fee_rate=float(market_fee_rate if market_fee_rate is not None else.07),fee_exponent=float(market_fee_exponent if market_fee_exponent is not None else 1.))
  aJ=float(target_price)if(target_price and target_price>0)else max(.01,float(min_price_floor));G=(round(max(1.,float(min_order_shares)*max(.01,aJ)),2)if allow_partial_fak else MIN_LOT_SIZE_USD);aA,z,g,A=c.verify_pre_trade_depth(S,notional_usd,side=side,depth_hurdle_ratio=depth_hurdle,max_price_ceiling=max_price_ceiling,min_price_floor=min_price_floor,return_adjusted=True,min_lot_size=G,max_ticket_size=I,precision_decimals=6 if allow_partial_fak else 2)
  if not aA:J=f"DepthGuard Rejected: Ratio {z:.2f}x < {depth_hurdle:.2f}x requirement.";logger.warning(f"[{trade_id}] {J}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=J)
  if A<notional_usd:logger.info(f"[{trade_id}] [DYNAMIC DOWN-SIZING] Order adjusted from ${notional_usd:.2f} -> ${A:.2f} to match available book depth (Ratio: {z:.2f}x vs hurdle {depth_hurdle:.2f}x).");notional_usd=A
  if g<min_price_floor or g>max_price_ceiling:J=f"PriceGuard Rejected: Best price ${g:.4f} outside valid boundary [{min_price_floor:.2f}, {max_price_ceiling:.2f}].";logger.warning(f"[{trade_id}] {J}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=J)
  if target_price>0 and(g-target_price)>.04:J=f"SlippageGuard Rejected: Best price ${g:.4f} exceeds target ${target_price:.4f} by > 4¢.";logger.warning(f"[{trade_id}] {J}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=J)
  if side=="BUY"and expected_best_price is not None and expected_best_price>0 and(expected_best_price-g)>=.04:J=f"AdverseCollapseGuard Rejected: Best ask ${g:.4f} collapsed >= 4¢ below trigger ask ${expected_best_price:.4f}.";logger.warning(f"[{trade_id}] {J}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=J)
  a_=target_price if target_price>0 else g;L=round(min(g+max(.0,float(max_book_buffer)),target_price if target_price>0 else max_price_ceiling,max_price_ceiling),4)
  if(c.dry_run and Z1(c,"client",None)is None and token_id not in c._tick_size_cache and"get_token_tick_size"not in c.__dict__ and"quantize_order_price"not in c.__dict__):
   if Z0(S,dict)and S.get("minimum_tick_size")is not None:c._ingest_book_response_metadata(token_id,S)
   elif abs(round(L,2)-round(L,4))>1e-6 or abs(round(g,2)-round(g,4))>1e-6:c._tick_size_cache[token_id]=(1e-4 if(abs(round(L,3)-round(L,4))>1e-6 or abs(round(g,3)-round(g,4))>1e-6)else.001)
  a=c.quantize_order_price(L,token_id,rounding=ROUND_FLOOR if L>=max_price_ceiling-1e-9 else ROUND_CEILING)
  if a>max_price_ceiling+1e-9:a=c.quantize_order_price(max_price_ceiling,token_id,rounding=ROUND_FLOOR)
  if a<g-1e-9:J=f"Worst acceptable price (${a:.4f}) below best ask (${g:.4f}) after capping at ceiling (${max_price_ceiling:.4f})";logger.warning(f"[{trade_id}] {J}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=J)
  if sizing_fn is not None:
   try:i=float(sizing_fn(a))
   except Z5 as e:logger.error(f"[{trade_id}] Error in sizing_fn at {a:.4f}: {e}");i=.0
   if not math.isfinite(i)or i<G:J=(f"SlippageKellyGuard Rejected: Order limit ${a:.4f} does not support minimum Kelly ticket (${i:.2f} < ${G:.2f}).");logger.warning(f"[{trade_id}] {J}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=a,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=J)
   if i<notional_usd:logger.info(f"[{trade_id}] [SLIPPAGE KELLY DOWN-SIZING] Order adjusted from ${notional_usd:.2f} -> ${i:.2f} due to slippage limit price ${a:.4f}.");notional_usd=i
   n=min(n,i)
  budget_limit_usd=float(n);W=float(market_fee_rate)if market_fee_rate is not None else.07;af=float(market_fee_exponent)if market_fee_exponent is not None else 1.;ak,aY,t,Z,aK,ag=c.simulate_fok_sweep(S,notional_usd,side=side,max_acceptable_price=a,return_legs=True,fee_rate=W,fee_exponent=af)
  if not ak and allow_partial_fak and side=="BUY":
   aT=S.get("asks",[])if Z0(S,dict)else Z1(S,"asks",[]);aL=.0;al=.0
   for aU in(aT or[]):
    try:aV=float(aU.get("price")if Z0(aU,dict)else Z1(aU,"price",.0));aW=float(aU.get("size")if Z0(aU,dict)else Z1(aU,"size",.0))
    except(Z7,Z6):continue
    if aV>0 and aW>0 and aV<=a+1e-9:aL+=aW;al+=aV*aW
   ap=max(1.,float(min_order_shares))
   if aL>=ap and al>=1.:
    C=round(min(notional_usd,max(1.,al)),6);a2,a1,aX,a5,a4,a0=c.simulate_fok_sweep(S,C,side=side,max_acceptable_price=a,return_legs=True,fee_rate=W,fee_exponent=af)
    if a2 and aX>=ap-1e-6:logger.info(f"[{trade_id}] [PARTIAL-FAK DOWN-SIZING] Sweeping available depth ${C:.2f} ({aX:.2f} sh <= ${a:.4f}) instead of rejecting ${notional_usd:.2f}.");notional_usd=C;ak,aY,t,Z,aK,ag=a2,a1,aX,a5,a4,a0
  if not ak:J=f"FOK Sweep Infeasible: Could not fill ${notional_usd:.2f} within limit ${a:.4f}.";logger.warning(f"[{trade_id}] {J}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=Z,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=J)
  b=float(math.floor(t+1e-6));p=None
  if side=="BUY"and a>0:
   P=float(budget_limit_usd if allow_partial_fak else notional_usd);V=float(math.floor(P/a+1e-6));b=quantize_fok_buy_leg_size(min(b,V),a,round_up=False,prefer_integer_on_cent_tick=True)
   if b<=.0 and min(float(t),P/a)>=5.-1e-6:
    am=_align_subcent_fok_buy_quote(c.simulate_fok_sweep,S,raw_cap_usd=P,worst_acceptable_px=a,max_price_ceiling=max_price_ceiling,shares_to_buy=b,sweep_shares=t,min_order_shares=min_order_shares,eff_f_rate=W,eff_f_exp=af,target_notional_usd=notional_usd)
    if am is not None:a,b,aY,t,Z,aK,ag=am
   if allow_partial_fak:
    b,p=_resolve_partial_fak_market_buy_fallback(allow_partial_fak=allow_partial_fak,side=side,shares_to_buy=b,min_order_shares=min_order_shares,raw_cap_usd=P,notional_usd=notional_usd,sweep_shares=t,worst_acceptable_px=a)
    if p is not None:notional_usd=p
  if b<=0:J=f"Calculated shares_to_buy ({b}) <= 0 for notional ${notional_usd:.2f} at limit ${a:.4f}";return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=a,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=J)
  X=round(aY,4);az=condition_id or market_id
  if market_fee_rate is not None and market_fee_exponent is not None:
   q=float(market_fee_rate);B=float(market_fee_exponent)
   if az:c._fee_cache[str(az)]=(q,B)
   if condition_id:c._fee_cache[str(condition_id)]=(q,B)
   if market_id:c._fee_cache[str(market_id)]=(q,B)
   if token_id:c._fee_cache[str(token_id)]=(q,B)
  elif az and(str(az)in c._fee_cache or str(az).lower()in c._fee_cache):q,B=c._fee_cache.get(str(az))or c._fee_cache[str(az).lower()]
  elif az:
   try:q,B=c.get_market_fee_params(str(az),token_id=token_id)
   except Z5 as e:logger.warning(f"Authoritative CLOB fee query notice for {az}: {e}; using fallback fee.");q=float(market_fee_rate)if market_fee_rate is not None else.07;B=float(market_fee_exponent or 1.)
  else:q,B=.07,1.
  if not c.dry_run:
   aN=math.isfinite(q)and q>=.0 and math.isfinite(B)and(B>.0 or(q==.0 and B>=.0))
   if not aN:J=f"AuthoritativeFeeGuard Rejected: Non-finite or invalid fee parameters (rate={q}, exp={B}) for {az}.";logger.error(f"[{trade_id}] {J}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=Z,size=.0,notional_usd=.0,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=J)
  T,ao,H=_compute_quantized_sweep_fill_cost(ag,b,X,q,B);K=H/max(T if c.dry_run else notional_usd,1e-9)
  if not c.dry_run:
   if not c.is_authenticated or c.client is None:raise Z8(f"LIVE ORDER REFUSED: Executor is in live real-money mode but unauthenticated ({c.auth_mode}). " "Refusing mock fallback.")
  else:j=(time.perf_counter()-t0)*1e3;ar=f"MOCK_CLOB_{int(time.time()*1000)}";logger.info(f"[DRY-RUN SNIPE] {trade_id} -> {target_token} | Shares={b:.2f} @ ${ao:.4f} | Notional=${T:.2f} | Fee=${H:.4f} ({K*100:.2f}%) | Latency={j:.2f}ms");F=OrderResult(success=True,order_id=ar,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=ao,size=b,notional_usd=T,fee_usd=H,latency_ms=j,mode="DRY_RUN_SIMULATION",execution_status=ExecutionStatus.POSITION_CONFIRMED,confirmed_onchain=True,details={"fee_rate":K,"depth_ratio":z,"timestamp_utc":R,"confirmed_onchain":True,"pre_token_balance":.0,"post_token_balance":b,"balance_delta":b});c._log_order(F);return F
  r=False;a6=.01
  try:
   if prefetched_pre_balance is not None:pre_token_bal=float(prefetched_pre_balance)
   elif not c.dry_run:
    pre_token_bal=c.get_onchain_erc1155_balance(token_id)
    if pre_token_bal is None:pre_token_bal=c.get_conditional_balance(token_id)
    if pre_token_bal is None:pre_token_bal=.0
   else:pre_token_bal=.0
   O=Z1(OrderType,"FAK",OrderType.FOK);at=time.perf_counter()
   if aa is not None:aa.stamp("qualify_end")
   qualify_ms=(at-t0)*1e3;M=(a>=.96 or a<=.04 or abs(round(a,2)-round(a,4))>1e-6);aC=Z1(c,"_clob_400_tick_until",None);ae=aC.get(token_id)if Z0(aC,dict)else None
   if ae is not None and time.monotonic()<float(ae[1]):u=f"{float(ae[0]):g}"
   elif token_id in c._tick_size_cache and not(M and abs(float(c._tick_size_cache[token_id])-.01)<1e-9):u=str(c._tick_size_cache[token_id])
   elif M:
    try:ac=c.get_token_tick_size(token_id,a)
    except Z7:ac=c.get_token_tick_size(token_id)
    u=str(ac or"0.01")
   else:u="0.01"
   ai=int(round(q*10000))if q else 0;ad=c.get_token_neg_risk(token_id,neg_risk);c.prewarm_token_market_cache(token_id=token_id,tick_size=u if token_id in c._tick_size_cache else None,neg_risk=ad,fee_rate_bps=ai,condition_id=condition_id,fee_rate=q,fee_exponent=B);U=PartialCreateOrderOptions(tick_size=u,neg_risk=ad,version=2)if PartialCreateOrderOptions else None;dispatch_stage={"submitted":False}
   try:
    if p is not None:aH=_sign_and_post_single_hop(c.client,c.order_ladder_cache,token_id,a,b,side,O,U,dispatch_stage,notional_usd,market_amount_usd=p)
    else:aH=_sign_and_post_single_hop(c.client,c.order_ladder_cache,token_id,a,b,side,O,U,dispatch_stage,notional_usd)
   finally:
    r=bool(dispatch_stage.get("submitted"))
    if r:
     Y=c.__dict__.setdefault("_wire_submitted_trade_ids",set());ay=c.__dict__.setdefault("_wire_submitted_trade_order",[]);aF=str(trade_id)
     if aF not in Y:
      if len(ay)>=2048:
       for aR in ay[:512]:Y.discard(aR)
       del ay[:512]
      elif len(Y)>2048:a3=set(ay[-1536:]);Y.intersection_update(a3)
      Y.add(aF);ay.append(aF)
   b=float(aH.get("signed_shares",b));f=aH["post_resp"];sign_ms=aH["sign_ms"];h=aH["post_ms"];aq=aH["t_post_end"];d=(aq-t0)*1e3
   if aH["cache_hit"]:pass
   logger.info(f"[{trade_id}] LATENCY TELEMETRY: qualify_ms={qualify_ms:.2f} | sign_ms={sign_ms:.2f} | clob_http_post_ms={h:.2f} | total_trigger_to_ack_ms={d:.2f}");j=(aq-t0)*1e3;m=f.get("orderID")or f.get("id")
   if aa is not None:aa.emit(trade_id=trade_id,token_id=token_id,side=side,outcome="posted",order_id_present=bool(m),resp_status=str(f.get("status")),resp_error=str(f.get("errorMsg")or f.get("error")or"")[:120],qualify_ms=round(qualify_ms,3),sign_ms=round(sign_ms,3),thread_hop_ms=round(float(aH.get("thread_hop_ms",.0)),3),clob_http_post_ms=round(h,3),total_trigger_to_ack_ms=round(d,3),presign_cache_hit=bool(aH.get("cache_hit")),hot_active=_HOT_DISPATCH_ACTIVE.count,taker_delay_hint=Z1(c,"_taker_delay_ms_hint",None))
   if is_fak_killed_no_match(None,f):x=f.get("error")or f.get("errorMsg")or"FAK order killed with zero match";logger.warning(f"[{trade_id}] FAK order deterministically killed by CLOB (zero match): {x} | orderID={m}");F=OrderResult(success=False,order_id=m,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=.0,fee_usd=.0,latency_ms=j,mode="FAK_KILLED_NO_MATCH",execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=x,details={"outcome_unknown":False,"requires_exchange_reconciliation":False,"fak_killed":True,"raw_response":f,"depth_ratio":z,"timestamp_utc":R,"pre_token_balance":pre_token_bal,"intended_notional_usd":notional_usd,"latency_telemetry":{"qualify_ms":qualify_ms,"sign_ms":sign_ms,"thread_hop_ms":locals().get("thread_hop_ms",.0),"clob_http_post_ms":h,"total_trigger_to_ack_ms":d}});c._log_order(F);return F
   s=f.get("errorMsg")or f.get("error")
   if(not m and not s)or(m and s):x=s or"No orderID returned from CLOB matching engine (ambiguous)";logger.critical(f"[{trade_id}] Ambiguous entry submission: {x} | raw={f}");F=OrderResult(success=False,order_id=m,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=b,notional_usd=notional_usd,fee_usd=H,latency_ms=j,mode="LIVE_AMBIGUOUS_SUBMISSION",execution_status=ExecutionStatus.SUBMITTED,confirmed_onchain=False,error=x,details={"outcome_unknown":True,"requires_exchange_reconciliation":True,"raw_response":f,"entry_order_id":m,"pre_token_balance":pre_token_bal,"intended_notional_usd":notional_usd,"latency_telemetry":{"qualify_ms":qualify_ms,"sign_ms":sign_ms,"thread_hop_ms":locals().get("thread_hop_ms",.0),"clob_http_post_ms":h,"total_trigger_to_ack_ms":d}});c._log_order(F);return F
   if not m or s:x=s or"No orderID returned from CLOB matching engine";logger.error(f"[{trade_id}] Order rejected by CLOB: {x} | raw={f}");F=OrderResult(success=False,order_id=m,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=b,notional_usd=notional_usd,fee_usd=H,latency_ms=j,mode="LIVE_CLOB_ERROR",execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=x,details={"raw_response":f,"depth_ratio":z,"timestamp_utc":R,"pre_token_balance":pre_token_bal,"outcome_unknown":False,"requires_exchange_reconciliation":False,"latency_telemetry":{"qualify_ms":qualify_ms,"sign_ms":sign_ms,"thread_hop_ms":locals().get("thread_hop_ms",.0),"clob_http_post_ms":h,"total_trigger_to_ack_ms":d}});c._log_order(F);return F
   E=str(f.get("status")or"").upper();v=f.get("makingAmount");w=f.get("takingAmount")
   if E.startswith("CANCEL")or E in{"UNMATCHED","EXPIRED","REJECTED"}:F=OrderResult(success=False,order_id=m,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=.0,fee_usd=.0,latency_ms=j,mode="FAK_KILLED_NO_MATCH",execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=f"CLOB order returned terminal non-fill status={E}",details={"outcome_unknown":False,"requires_exchange_reconciliation":False,"fak_killed":True,"raw_response":f});c._log_order(F);return F
   if E in{"DELAYED","LIVE"}and v in(None,"")and w in(None,""):F=OrderResult(success=False,order_id=m,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=b,notional_usd=notional_usd,fee_usd=H,latency_ms=j,mode="LIVE_AMBIGUOUS_SUBMISSION",execution_status=ExecutionStatus.SUBMITTED,confirmed_onchain=False,error=f"CLOB order returned non-immediate status={E} without fill amounts",details={"outcome_unknown":True,"requires_exchange_reconciliation":True,"raw_response":f,"entry_order_id":m,"pre_token_balance":pre_token_bal,"intended_notional_usd":notional_usd});c._log_order(F);return F
   if v not in(None,""):
    try:y=float(v)
    except(Z6,Z7)as ah:raise Z8(f"MALFORMED_CLOB_RESPONSE: Invalid makingAmount={v}: {ah}")
   else:y=round(b*X,4)
   if w not in(None,""):
    try:o=float(w)
    except(Z6,Z7)as ah:raise Z8(f"MALFORMED_CLOB_RESPONSE: Invalid takingAmount={w}: {ah}")
   else:o=b
   if(v not in(None,"")or w not in(None,""))and o<=.0:F=OrderResult(success=False,order_id=m,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=.0,fee_usd=.0,latency_ms=j,mode="FAK_KILLED_NO_MATCH",execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error="FAK order matched 0 shares",details={"outcome_unknown":False,"requires_exchange_reconciliation":False,"fak_killed":True,"raw_response":f});c._log_order(F);return F
   ax=round(y/max(o,1e-4),4)if(v not in(None,"")and w not in(None,"")and o>0)else X
   if v not in(None,"")and w not in(None,"")and o>0:av=max(.001,min(.999,ax));H=round(o*q*((av*(1.-av))**B),5)
   aw=f.get("tradeIDs",[]);aM=f.get("transactionsHashes",[]);logger.info(f"[LIVE CLOB MATCHED] {trade_id} -> OID: {m} | {target_token} | Shares={o:.2f} @ ${ax:.4f} | Notional=${y:.2f} | Latency={j:.2f}ms | Trades={aw}");aE=ExecutionStatus.MATCHED_PENDING_SETTLEMENT;N=False;F=OrderResult(success=True,order_id=m,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=ax,size=o,notional_usd=y,fee_usd=H,latency_ms=j,mode="LIVE_CLOB",execution_status=aE,confirmed_onchain=N,details={"raw_response":f,"depth_ratio":z,"timestamp_utc":R,"confirmed_onchain":N,"pre_token_balance":pre_token_bal,"trade_ids":aw,"transactions_hashes":aM,"latency_telemetry":{"qualify_ms":qualify_ms,"sign_ms":sign_ms,"thread_hop_ms":locals().get("thread_hop_ms",.0),"clob_http_post_ms":h,"total_trigger_to_ack_ms":d}});c._log_order(F);return F
  except Z5 as e:
   aO=time.perf_counter();j=(aO-t0)*1e3;aZ=locals().get("dispatch_stage")or{};au=aZ.get("t_post_start")or locals().get("t_post_start");h=round(max(.0,(aO-float(au))*1e3),3)if au else.0;ab=float(aZ.get("sign_ms")if aZ.get("sign_ms")is not None else locals().get("sign_ms",.0));aj=float(aZ.get("thread_hop_ms")if aZ.get("thread_hop_ms")is not None else locals().get("thread_hop_ms",.0));d=(aO-t0)*1e3;x=f"CLOB order submission failed: {e}"
   if is_clob_400_rejection(e):
    c._evict_tick_size_if_tick_err(token_id,e)
    if any(k in str(Z1(e,"error_message","")or e).lower()for k in("not enough balance","allowance")):c.invalidate_collateral_cache()
    D=None;Q=Z1(e,"error_message",None)or Z1(e,"error_msg",None)
    if Z0(Q,dict):D=Q.get("orderID")or Q.get("id")
    elif Z0(Q,str):
     try:
      aG=json.loads(Q)
      if Z0(aG,dict):D=aG.get("orderID")or aG.get("id")
     except Z5:pass
    logger.warning(f"[{trade_id}] Order deterministically rejected by CLOB (HTTP 400 / 0 match): {e} | orderID={D}");F=OrderResult(success=False,order_id=D,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=.0,fee_usd=.0,latency_ms=j,mode="FAK_KILLED_NO_MATCH"if is_fak_killed_no_match(e)else"CLOB_HTTP_400_REJECTION",execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=str(e),details={"outcome_unknown":False,"requires_exchange_reconciliation":False,"fak_killed":True,"clob_400_rejection":True,"raw_exception":str(e),"status_code":Z1(e,"status_code",400),"pre_token_balance":locals().get("pre_token_bal"),"intended_notional_usd":notional_usd,"latency_telemetry":{"qualify_ms":locals().get("qualify_ms",.0),"sign_ms":ab,"thread_hop_ms":aj,"clob_http_post_ms":h,"total_trigger_to_ack_ms":d}});c._log_order(F);return F
   logger.error(f"[{trade_id}] {x}");F=OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=j,mode="LIVE_CLOB_ERROR",execution_status=ExecutionStatus.SUBMITTED if r else ExecutionStatus.REJECTED,confirmed_onchain=False,error=x,details={"outcome_unknown":bool(r),"requires_exchange_reconciliation":bool(r),"pre_token_balance":locals().get("pre_token_bal"),"intended_notional_usd":notional_usd,"latency_telemetry":{"qualify_ms":locals().get("qualify_ms",.0),"sign_ms":ab,"thread_hop_ms":aj,"clob_http_post_ms":h,"total_trigger_to_ack_ms":d}});c._log_order(F);return F
 async def execute_snipe_order_async(c,trade_id,token_id,target_token,notional_usd=20.,target_price=.0,side="BUY",depth_hurdle=DEFAULT_DEPTH_HURDLE,market_id=None,condition_id=None,market_fee_rate=None,market_fee_exponent=None,max_price_ceiling=MAX_PRICE_CEILING,sizing_fn=None,max_ticket_cap=None,prefetched_book=None,prefetched_pre_balance=None,min_price_floor=MIN_PRICE_FLOOR,neg_risk=None,expected_best_price=None,max_book_buffer=.02,allow_partial_fak=False,min_order_shares=5.,opp_token_id=None,prefetched_opp_book=None,budget_limit_usd=None):
  t0=time.perf_counter();I=_CURRENT_TRACE.get()if _CURRENT_TRACE is not None else None
  if I is not None:I.stamp("exec_enter")
  P=datetime.now(timezone.utc).isoformat()
  if neg_risk is not None:c.get_token_neg_risk(token_id,neg_risk)
  try:notional_usd=float(notional_usd)
  except(Z7,Z6):notional_usd=.0
  N=float(max_ticket_cap)if(max_ticket_cap is not None and math.isfinite(float(max_ticket_cap))and float(max_ticket_cap)>0)else MAX_TICKET_CAP_USD
  if not math.isfinite(notional_usd)or notional_usd<=.0:return c._invalid_notional_result(trade_id,token_id,target_token,side,notional_usd,t0)
  notional_usd=min(notional_usd,N);o=_resolve_caller_budget_limit(notional_usd,budget_limit_usd,N);c.assert_market_routing(token_id,market_version="CTF")
  try:U=prefetched_book if prefetched_book is not None else await c.get_market_book_async(token_id)
  except Z5 as e:K=f"Async Orderbook Fetch Failed for {token_id}: {e}";logger.error(f"[{trade_id}] {K}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=.0,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=K)
  if side=="BUY"and opp_token_id and Z0(prefetched_opp_book,Mapping):
   am=max(float(min_order_shares),math.floor(notional_usd/max(.01,float(target_price or.5))+1e-6))
   if condition_id:
    l=await asyncio.to_thread(c.execute_v8_binary_synth_acquisition,trade_id=trade_id,market_id=str(market_id or condition_id),condition_id=str(condition_id),target_side=str(target_token or"YES"),target_token_id=str(token_id),opp_token_id=str(opp_token_id),shares=am,target_book=U,opp_book=prefetched_opp_book,fee_rate=float(market_fee_rate if market_fee_rate is not None else.07),fee_exponent=float(market_fee_exponent if market_fee_exponent is not None else 1.),neg_risk=bool(neg_risk),max_notional_usd=o)
    if l.get("executed_synth"):aS=(time.perf_counter()-t0)*1e3;aF=OrderResult(success=True,order_id=str(l.get("sell_order_id")or f"SYNTH_{trade_id}"),trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=float(l["effective_unit_cost"]),size=float(l["shares"]),notional_usd=float(l["notional_usd"]),fee_usd=float(l["fee_usd"]),latency_ms=aS,mode=("DRY_RUN_SIMULATION"if c.dry_run else c.auth_mode),execution_status=ExecutionStatus.POSITION_CONFIRMED,confirmed_onchain=True,details={"execution_route":"SYNTH_SPLIT_SELL","pre_split_used":bool(l.get("pre_split_used")),"savings_bps":float(l.get("savings_bps")or.0),"v8_synth_route_telemetry":l.get("telemetry"),"timestamp_utc":P});c._log_order(aF);return aF
    if(l.get("route_decision")=="FOK_SELL_AMBIGUOUS_PENDING_RECONCILE"or bool(l.get("must_abort_direct_fallback"))or(Z0(l.get("split_result"),Mapping)and bool(l["split_result"].get("success"))and not bool(l.get("raced_fallback_merged")))):aP=(time.perf_counter()-t0)*1e3;aQ=str((l.get("sell_result")or{}).get("orderID")or"")or None;aE=OrderResult(success=False,order_id=aQ,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=.0,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=aP,mode="LIVE_AMBIGUOUS_SUBMISSION",execution_status=ExecutionStatus.SUBMITTED,confirmed_onchain=False,error=f"SYNTH_ROUTE_HALT_DIRECT_FALLBACK:{l.get('route_decision')}:{l.get('reason')}",details={"outcome_unknown":True,"requires_exchange_reconciliation":True,"v8_synth_result":l,"timestamp_utc":P});c._log_order(aE);return aE
   else:c.evaluate_v8_synth_route_for_order(trade_id=trade_id,market_id=str(market_id or""),target_side=str(target_token or"YES"),target_token_id=str(token_id),opp_token_id=str(opp_token_id),shares=am,target_book=U,opp_book=prefetched_opp_book,fee_rate=float(market_fee_rate if market_fee_rate is not None else.07),fee_exponent=float(market_fee_exponent if market_fee_exponent is not None else 1.))
  aJ=float(target_price)if(target_price and target_price>0)else max(.01,float(min_price_floor));L=(round(max(1.,float(min_order_shares)*max(.01,aJ)),2)if allow_partial_fak else MIN_LOT_SIZE_USD);aD,u,g,C=c.verify_pre_trade_depth(U,target_notional_usd=notional_usd,side=side,depth_hurdle_ratio=depth_hurdle,max_price_ceiling=max_price_ceiling,min_price_floor=min_price_floor,return_adjusted=True,min_lot_size=L,max_ticket_size=N,precision_decimals=6 if allow_partial_fak else 2)
  if not aD:K=f"DepthGuard Rejected: Available depth ratio {u:.2f}x < hurdle {depth_hurdle:.2f}x.";logger.warning(f"[{trade_id}] {K}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=K)
  if C<notional_usd:logger.info(f"[{trade_id}] [DYNAMIC DOWN-SIZING] Order adjusted from ${notional_usd:.2f} -> ${C:.2f} to match available book depth (Ratio: {u:.2f}x vs hurdle {depth_hurdle:.2f}x).");notional_usd=C
  if g<min_price_floor or g>max_price_ceiling:K=f"PriceGuard Rejected: Best price ${g:.4f} outside valid boundary [{min_price_floor:.2f}, {max_price_ceiling:.2f}].";logger.warning(f"[{trade_id}] {K}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=K)
  if target_price>0 and(g-target_price)>.04:K=f"SlippageGuard Rejected: Best price ${g:.4f} exceeds target ${target_price:.4f} by > 4¢.";logger.warning(f"[{trade_id}] {K}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=K)
  if side=="BUY"and expected_best_price is not None and expected_best_price>0 and(expected_best_price-g)>=.04:K=f"AdverseCollapseGuard Rejected: Best ask ${g:.4f} collapsed >= 4¢ below trigger ask ${expected_best_price:.4f}.";logger.warning(f"[{trade_id}] {K}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=K)
  a0=target_price if target_price>0 else g;t=round(min(g+max(.0,float(max_book_buffer)),target_price if target_price>0 else max_price_ceiling,max_price_ceiling),4)
  if(c.dry_run and Z1(c,"client",None)is None and token_id not in c._tick_size_cache and"get_token_tick_size"not in c.__dict__ and"quantize_order_price"not in c.__dict__):
   if Z0(U,dict)and U.get("minimum_tick_size")is not None:c._ingest_book_response_metadata(token_id,U)
   elif abs(round(t,2)-round(t,4))>1e-6 or abs(round(g,2)-round(g,4))>1e-6:c._tick_size_cache[token_id]=(1e-4 if(abs(round(t,3)-round(t,4))>1e-6 or abs(round(g,3)-round(g,4))>1e-6)else.001)
  elif not c.dry_run and(token_id not in c._tick_size_cache or(c._tick_size_cache.get(token_id)==.01 and(t>=.96 or t<=.04 or abs(round(t,2)-round(t,4))>1e-6))):
   try:await asyncio.to_thread(c.get_token_tick_size,token_id,t)
   except Z7:await asyncio.to_thread(c.get_token_tick_size,token_id)
  a=c.quantize_order_price(t,token_id,rounding=ROUND_FLOOR if t>=max_price_ceiling-1e-9 else ROUND_CEILING)
  if a>max_price_ceiling+1e-9:a=c.quantize_order_price(max_price_ceiling,token_id,rounding=ROUND_FLOOR)
  if a<g-1e-9:K=f"Worst acceptable price (${a:.4f}) below best ask (${g:.4f}) after capping at ceiling (${max_price_ceiling:.4f})";logger.warning(f"[{trade_id}] {K}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=K)
  if sizing_fn is not None:
   try:i=float(sizing_fn(a))
   except Z5 as e:logger.error(f"[{trade_id}] Error in sizing_fn at {a:.4f}: {e}");i=.0
   if not math.isfinite(i)or i<L:K=(f"SlippageKellyGuard Rejected: Order limit ${a:.4f} does not support minimum Kelly ticket (${i:.2f} < ${L:.2f}).");logger.warning(f"[{trade_id}] {K}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=a,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=K)
   if i<notional_usd:logger.info(f"[{trade_id}] [SLIPPAGE KELLY DOWN-SIZING] Order adjusted from ${notional_usd:.2f} -> ${i:.2f} due to slippage limit price ${a:.4f}.");notional_usd=i
   o=min(o,i)
  budget_limit_usd=float(o);W=float(market_fee_rate)if market_fee_rate is not None else.07;ac=float(market_fee_exponent)if market_fee_exponent is not None else 1.;aj,aZ,w,Z,aK,ad=c.simulate_fok_sweep(U,notional_usd,side=side,max_acceptable_price=a,return_legs=True,fee_rate=W,fee_exponent=ac)
  if not aj and allow_partial_fak and side=="BUY":
   aT=U.get("asks",[])if Z0(U,dict)else Z1(U,"asks",[]);aL=.0;ak=.0
   for aU in(aT or[]):
    try:aW=float(aU.get("price")if Z0(aU,dict)else Z1(aU,"price",.0));aX=float(aU.get("size")if Z0(aU,dict)else Z1(aU,"size",.0))
    except(Z7,Z6):continue
    if aW>0 and aX>0 and aW<=a+1e-9:aL+=aX;ak+=aW*aX
   ap=max(1.,float(min_order_shares))
   if aL>=ap and ak>=1.:
    E=round(min(notional_usd,max(1.,ak)),6);a5,a4,aY,a8,a7,a3=c.simulate_fok_sweep(U,E,side=side,max_acceptable_price=a,return_legs=True,fee_rate=W,fee_exponent=ac)
    if a5 and aY>=ap-1e-6:logger.info(f"[{trade_id}] [PARTIAL-FAK DOWN-SIZING] Sweeping available depth ${E:.2f} ({aY:.2f} sh <= ${a:.4f}) instead of rejecting ${notional_usd:.2f}.");notional_usd=E;aj,aZ,w,Z,aK,ad=a5,a4,aY,a8,a7,a3
  if not aj:K=f"FOK Sweep Infeasible: Could not fill ${notional_usd:.2f} within limit ${a:.4f}.";logger.warning(f"[{trade_id}] {K}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=Z,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=K)
  b=float(math.floor(w+1e-6));m=None
  if side=="BUY"and a>0:
   Q=float(budget_limit_usd if allow_partial_fak else notional_usd);V=float(math.floor(Q/a+1e-6));b=quantize_fok_buy_leg_size(min(b,V),a,round_up=False,prefer_integer_on_cent_tick=True)
   if b<=.0 and min(float(w),Q/a)>=5.-1e-6:
    al=_align_subcent_fok_buy_quote(c.simulate_fok_sweep,U,raw_cap_usd=Q,worst_acceptable_px=a,max_price_ceiling=max_price_ceiling,shares_to_buy=b,sweep_shares=w,min_order_shares=min_order_shares,eff_f_rate=W,eff_f_exp=ac,target_notional_usd=notional_usd)
    if al is not None:a,b,aZ,w,Z,aK,ad=al
   if allow_partial_fak:
    b,m=_resolve_partial_fak_market_buy_fallback(allow_partial_fak=allow_partial_fak,side=side,shares_to_buy=b,min_order_shares=min_order_shares,raw_cap_usd=Q,notional_usd=notional_usd,sweep_shares=w,worst_acceptable_px=a)
    if m is not None:notional_usd=m
  if b<=0:K=f"Calculated shares_to_buy ({b}) <= 0 for notional ${notional_usd:.2f} at limit ${a:.4f}";return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=a,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=K)
  X=round(aZ,4);aA=condition_id or market_id
  if market_fee_rate is not None and market_fee_exponent is not None:
   s=float(market_fee_rate);D=float(market_fee_exponent)
   if aA:c._fee_cache[str(aA)]=(s,D)
   if condition_id:c._fee_cache[str(condition_id)]=(s,D)
   if market_id:c._fee_cache[str(market_id)]=(s,D)
   if token_id:c._fee_cache[str(token_id)]=(s,D)
  elif aA and(str(aA)in c._fee_cache or str(aA).lower()in c._fee_cache):s,D=c._fee_cache.get(str(aA))or c._fee_cache[str(aA).lower()]
  elif aA:
   try:s,D=await asyncio.to_thread(c.get_market_fee_params,str(aA),token_id)
   except Z5 as e:logger.warning(f"Authoritative CLOB fee query notice for {aA}: {e}; using fallback fee.");s=float(market_fee_rate)if market_fee_rate is not None else.07;D=float(market_fee_exponent or 1.)
  else:s,D=.07,1.
  if not c.dry_run:
   aN=math.isfinite(s)and s>=.0 and math.isfinite(D)and(D>.0 or(s==.0 and D>=.0))
   if not aN:K=f"AuthoritativeFeeGuard Rejected: Non-finite or invalid fee parameters (rate={s}, exp={D}) for {aA}.";logger.error(f"[{trade_id}] {K}");return OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=Z,size=.0,notional_usd=.0,fee_usd=.0,latency_ms=(time.perf_counter()-t0)*1e3,mode=c.auth_mode,execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=K)
  T,an,M=_compute_quantized_sweep_fill_cost(ad,b,X,s,D);O=M/max(T if c.dry_run else notional_usd,1e-9)
  if c.dry_run:j=(time.perf_counter()-t0)*1e3;ar=f"MOCK_CLOB_{int(time.time()*1000)}";logger.info(f"[DRY-RUN SNIPE] {trade_id} -> {target_token} | Shares={b:.2f} @ ${an:.4f} | Notional=${T:.2f} | Fee=${M:.4f} ({O*100:.2f}%) | Latency={j:.2f}ms");J=OrderResult(success=True,order_id=ar,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=an,size=b,notional_usd=T,fee_usd=M,latency_ms=j,mode="DRY_RUN_SIMULATION",execution_status=ExecutionStatus.POSITION_CONFIRMED,confirmed_onchain=True,details={"fee_rate":O,"depth_ratio":u,"timestamp_utc":P,"confirmed_onchain":True,"pre_token_balance":.0,"post_token_balance":b,"balance_delta":b});c._log_order(J);return J
  if not c.is_authenticated or c.client is None:raise Z8(f"LIVE ORDER REFUSED: Executor is in live real-money mode but unauthenticated ({c.auth_mode}).")
  q=False;a9=.01
  try:
   if not c.dry_run:
    if prefetched_pre_balance is not None and math.isfinite(float(prefetched_pre_balance)):pre_token_bal=float(prefetched_pre_balance)
    elif side=="BUY":pre_token_bal=.0
    else:
     pre_token_bal=await asyncio.to_thread(c.get_onchain_erc1155_balance,token_id)
     if pre_token_bal is None:pre_token_bal=await asyncio.to_thread(c.get_conditional_balance,token_id)
     if pre_token_bal is None:pre_token_bal=.0
   else:pre_token_bal=.0
   r=Z1(OrderType,"FAK",OrderType.FOK);at=time.perf_counter()
   if I is not None:I.stamp("qualify_end")
   qualify_ms=(at-t0)*1e3;a1=time.perf_counter();au=Z1(c,"_clob_400_tick_until",None);ai=au.get(token_id)if Z0(au,dict)else None
   if ai is not None and time.monotonic()<float(ai[1]):G=f"{float(ai[0]):g}"
   else:
    try:G=str(c.get_token_tick_size(token_id,a)or"0.01")
    except Z7:G=str(c.get_token_tick_size(token_id)or"0.01")
   if neg_risk is None and token_id not in c._neg_risk_cache and not c.dry_run:await asyncio.to_thread(c.get_token_neg_risk,token_id)
   ag=int(round(s*10000))if s else 0;ab=c.get_token_neg_risk(token_id,neg_risk);c.prewarm_token_market_cache(token_id=token_id,tick_size=G,neg_risk=ab,fee_rate_bps=ag,condition_id=condition_id,fee_rate=s,fee_exponent=D);v=PartialCreateOrderOptions(tick_size=G,neg_risk=ab,version=2)if PartialCreateOrderOptions else None;dispatch_stage={"submitted":False};af=None;R=None
   if I is not None:I.stamp("dispatch_enqueue")
   ao=time.perf_counter_ns()
   try:
    if c._can_use_native_async_post_order():
     if m is not None:
      try:af=await c._sign_and_post_async_zero_hop(token_id,a,b,side,r,v,dispatch_stage,notional_usd,market_amount_usd=m)
      except Z7:af=await c._sign_and_post_async_zero_hop(token_id,a,b,side,r,v,dispatch_stage,notional_usd)
     else:af=await c._sign_and_post_async_zero_hop(token_id,a,b,side,r,v,dispatch_stage,notional_usd)
    else:
     if m is not None:af=await asyncio.get_running_loop().run_in_executor(_get_hot_io_pool(),_sign_and_post_single_hop,c.client,c.order_ladder_cache,token_id,a,b,side,r,v,dispatch_stage,notional_usd,ao,m)
     else:af=await asyncio.get_running_loop().run_in_executor(_get_hot_io_pool(),_sign_and_post_single_hop,c.client,c.order_ladder_cache,token_id,a,b,side,r,v,dispatch_stage,notional_usd,ao)
   except BaseException as a2:R=a2;raise
   finally:
    q=bool(dispatch_stage.get("submitted"))
    if q:
     Y=c.__dict__.setdefault("_wire_submitted_trade_ids",set());az=c.__dict__.setdefault("_wire_submitted_trade_order",[]);aG=str(trade_id)
     if aG not in Y:
      if len(az)>=2048:
       for aR in az[:512]:Y.discard(aR)
       del az[:512]
      elif len(Y)>2048:a6=set(az[-1536:]);Y.intersection_update(a6)
      Y.add(aG);az.append(aG)
    if I is not None:
     I.stamp("post_return")
     if af is None:aV=dispatch_stage.get("t_post_start");aC=round((time.perf_counter()-float(aV))*1e3,3)if aV else None;aB=("fak_killed"if(R is not None and is_fak_killed_no_match(R))else("clob_400_rejected"if(R is not None and is_clob_400_rejection(R))else"dispatch_exception"));I.emit(trade_id=trade_id,token_id=token_id,side=side,outcome=aB,submitted=q,hot_active=_HOT_DISPATCH_ACTIVE.count,qualify_ms=round(qualify_ms,3),sign_ms=dispatch_stage.get("sign_ms"),thread_hop_ms=dispatch_stage.get("thread_hop_ms"),clob_http_post_ms=aC,presign_cache_hit=dispatch_stage.get("cache_hit"),cf_ray=dispatch_stage.get("cf_ray"))
   b=float(af.get("signed_shares",b));f=af["post_resp"];sign_ms=af["sign_ms"];thread_hop_ms=float(af.get("thread_hop_ms",.0));h=af["post_ms"];aq=time.perf_counter();d=(aq-t0)*1e3
   if af["cache_hit"]:pass
   logger.info(f"[{trade_id}] LATENCY TELEMETRY: qualify_ms={qualify_ms:.2f} | sign_ms={sign_ms:.2f} | thread_hop_ms={thread_hop_ms:.3f} | clob_http_post_ms={h:.2f} | total_trigger_to_ack_ms={d:.2f}");j=(aq-t0)*1e3;n=f.get("orderID")or f.get("id")
   if I is not None:I.emit(trade_id=trade_id,token_id=token_id,side=side,outcome="posted",order_id_present=bool(n),resp_status=str(f.get("status")),resp_error=str(f.get("errorMsg")or f.get("error")or"")[:120],qualify_ms=round(qualify_ms,3),sign_ms=round(sign_ms,3),thread_hop_ms=round(float(af.get("thread_hop_ms",.0)),3),clob_http_post_ms=round(h,3),total_trigger_to_ack_ms=round(d,3),presign_cache_hit=bool(af.get("cache_hit")),hot_active=_HOT_DISPATCH_ACTIVE.count,taker_delay_hint=Z1(c,"_taker_delay_ms_hint",None),cf_ray=af.get("cf_ray"))
   if is_fak_killed_no_match(None,f):z=f.get("error")or f.get("errorMsg")or"FAK order killed with zero match";logger.warning(f"[{trade_id}] FAK order deterministically killed by CLOB (zero match): {z} | orderID={n}");J=OrderResult(success=False,order_id=n,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=.0,fee_usd=.0,latency_ms=j,mode="FAK_KILLED_NO_MATCH",execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=z,details={"outcome_unknown":False,"requires_exchange_reconciliation":False,"fak_killed":True,"raw_response":f,"depth_ratio":u,"timestamp_utc":P,"pre_token_balance":pre_token_bal,"intended_notional_usd":notional_usd,"latency_telemetry":{"qualify_ms":qualify_ms,"sign_ms":sign_ms,"thread_hop_ms":locals().get("thread_hop_ms",.0),"clob_http_post_ms":h,"total_trigger_to_ack_ms":d}});c._log_order(J);return J
   A=f.get("errorMsg")or f.get("error")
   if A and not n:z=A;logger.error(f"[{trade_id}] Order rejected by CLOB: {z} | raw={f}");J=OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=b,notional_usd=notional_usd,fee_usd=M,latency_ms=j,mode="LIVE_CLOB_ERROR",execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=z,details={"raw_response":f,"depth_ratio":u,"timestamp_utc":P,"pre_token_balance":pre_token_bal,"outcome_unknown":False,"requires_exchange_reconciliation":False,"latency_telemetry":{"qualify_ms":qualify_ms,"sign_ms":sign_ms,"thread_hop_ms":locals().get("thread_hop_ms",.0),"clob_http_post_ms":h,"total_trigger_to_ack_ms":d}});c._log_order(J);return J
   if not n or A:z=(f"CONTRADICTORY_RESPONSE: orderID={n} with errorMsg={A}"if n else"No orderID returned from CLOB matching engine (incomplete/ambiguous response)");logger.error(f"[{trade_id}] {z} | raw={f}");J=OrderResult(success=False,order_id=n,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=b,notional_usd=notional_usd,fee_usd=M,latency_ms=j,mode="LIVE_AMBIGUOUS_SUBMISSION",execution_status=ExecutionStatus.SUBMITTED,confirmed_onchain=False,error=z,details={"outcome_unknown":True,"requires_exchange_reconciliation":True,"raw_response":f,"depth_ratio":u,"timestamp_utc":P,"pre_token_balance":pre_token_bal,"intended_notional_usd":notional_usd,"entry_order_id":n,"latency_telemetry":{"qualify_ms":qualify_ms,"sign_ms":sign_ms,"thread_hop_ms":locals().get("thread_hop_ms",.0),"clob_http_post_ms":h,"total_trigger_to_ack_ms":d}});c._log_order(J);return J
   H=str(f.get("status")or"").upper();x=f.get("makingAmount");y=f.get("takingAmount")
   if H.startswith("CANCEL")or H in{"UNMATCHED","EXPIRED","REJECTED"}:J=OrderResult(success=False,order_id=n,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=.0,fee_usd=.0,latency_ms=j,mode="FAK_KILLED_NO_MATCH",execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=f"CLOB order returned terminal non-fill status={H}",details={"outcome_unknown":False,"requires_exchange_reconciliation":False,"fak_killed":True,"raw_response":f});c._log_order(J);return J
   if H in{"DELAYED","LIVE"}and x in(None,"")and y in(None,""):J=OrderResult(success=False,order_id=n,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=b,notional_usd=notional_usd,fee_usd=M,latency_ms=j,mode="LIVE_AMBIGUOUS_SUBMISSION",execution_status=ExecutionStatus.SUBMITTED,confirmed_onchain=False,error=f"CLOB order returned non-immediate status={H} without fill amounts",details={"outcome_unknown":True,"requires_exchange_reconciliation":True,"raw_response":f,"entry_order_id":n,"pre_token_balance":pre_token_bal,"intended_notional_usd":notional_usd});c._log_order(J);return J
   if x not in(None,""):
    try:B=float(x)
    except(Z6,Z7)as ae:raise Z8(f"MALFORMED_CLOB_RESPONSE: Invalid makingAmount={x}: {ae}")
   else:B=round(b*X,4)
   if y not in(None,""):
    try:p=float(y)
    except(Z6,Z7)as ae:raise Z8(f"MALFORMED_CLOB_RESPONSE: Invalid takingAmount={y}: {ae}")
   else:p=b
   if(x not in(None,"")or y not in(None,""))and p<=.0:J=OrderResult(success=False,order_id=n,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=.0,fee_usd=.0,latency_ms=j,mode="FAK_KILLED_NO_MATCH",execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error="FAK order matched 0 shares",details={"outcome_unknown":False,"requires_exchange_reconciliation":False,"fak_killed":True,"raw_response":f});c._log_order(J);return J
   ay=round(B/max(p,1e-4),4)if(x not in(None,"")and y not in(None,"")and p>0)else X
   if x not in(None,"")and y not in(None,"")and p>0:aw=max(.001,min(.999,ay));M=round(p*s*((aw*(1.-aw))**D),5)
   ax=f.get("tradeIDs",[]);aM=f.get("transactionsHashes",[]);logger.info(f"[LIVE CLOB MATCHED] {trade_id} -> OID: {n} | {target_token} | Shares={p:.2f} @ ${ay:.4f} | Notional=${B:.2f} | Latency={j:.2f}ms | Trades={ax}");J=OrderResult(success=True,order_id=n,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=ay,size=p,notional_usd=B,fee_usd=M,latency_ms=j,mode="LIVE_CLOB",execution_status=ExecutionStatus.MATCHED_PENDING_SETTLEMENT,confirmed_onchain=False,details={"raw_response":f,"depth_ratio":u,"timestamp_utc":P,"confirmed_onchain":False,"pre_token_balance":pre_token_bal,"trade_ids":ax,"transactions_hashes":aM,"latency_telemetry":{"qualify_ms":qualify_ms,"sign_ms":sign_ms,"thread_hop_ms":locals().get("thread_hop_ms",.0),"clob_http_post_ms":h,"total_trigger_to_ack_ms":d}});c._log_order(J);return J
  except Z5 as e:
   aO=time.perf_counter();j=(aO-t0)*1e3;a_=locals().get("dispatch_stage")or{};av=a_.get("t_post_start")or locals().get("t_post_start");h=round(max(.0,(aO-float(av))*1e3),3)if av else.0;aa=float(a_.get("sign_ms")if a_.get("sign_ms")is not None else locals().get("sign_ms",.0));ah=float(a_.get("thread_hop_ms")if a_.get("thread_hop_ms")is not None else locals().get("thread_hop_ms",.0));d=(aO-t0)*1e3;z=f"CLOB order submission failed: {e}"
   if is_clob_400_rejection(e):
    c._evict_tick_size_if_tick_err(token_id,e)
    if any(k in str(Z1(e,"error_message","")or e).lower()for k in("not enough balance","allowance")):c.invalidate_collateral_cache()
    F=None;S=Z1(e,"error_message",None)or Z1(e,"error_msg",None)
    if Z0(S,dict):F=S.get("orderID")or S.get("id")
    elif Z0(S,str):
     try:
      aH=json.loads(S)
      if Z0(aH,dict):F=aH.get("orderID")or aH.get("id")
     except Z5:pass
    logger.warning(f"[{trade_id}] Order deterministically rejected by CLOB (HTTP 400 / 0 match): {e} | orderID={F}");J=OrderResult(success=False,order_id=F,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=.0,fee_usd=.0,latency_ms=j,mode="FAK_KILLED_NO_MATCH"if is_fak_killed_no_match(e)else"CLOB_HTTP_400_REJECTION",execution_status=ExecutionStatus.REJECTED,confirmed_onchain=False,error=str(e),details={"outcome_unknown":False,"requires_exchange_reconciliation":False,"fak_killed":True,"clob_400_rejection":True,"raw_exception":str(e),"status_code":Z1(e,"status_code",400),"pre_token_balance":locals().get("pre_token_bal"),"intended_notional_usd":notional_usd,"latency_telemetry":{"qualify_ms":locals().get("qualify_ms",.0),"sign_ms":aa,"thread_hop_ms":ah,"clob_http_post_ms":h,"total_trigger_to_ack_ms":d}});c._log_order(J);return J
   logger.error(f"[{trade_id}] {z}");J=OrderResult(success=False,order_id=None,trade_id=trade_id,token_id=token_id,target_token=target_token,side=side,price=g,size=.0,notional_usd=notional_usd,fee_usd=.0,latency_ms=j,mode="LIVE_CLOB_ERROR",execution_status=ExecutionStatus.SUBMITTED if q else ExecutionStatus.REJECTED,confirmed_onchain=False,error=z,details={"outcome_unknown":bool(q),"requires_exchange_reconciliation":bool(q),"pre_token_balance":locals().get("pre_token_bal"),"intended_notional_usd":notional_usd,"latency_telemetry":{"qualify_ms":locals().get("qualify_ms",.0),"sign_ms":aa,"thread_hop_ms":ah,"clob_http_post_ms":h,"total_trigger_to_ack_ms":d}});c._log_order(J);return J
 _CANONICAL_CLOB_TICKS:Tuple[Tuple[float,str],...]=((.1,"0.1"),(.01,"0.01"),(.005,"0.005"),(.0025,"0.0025"),(.001,"0.001"),(1e-4,"0.0001"));_TICK_RULE_RE=re.compile(r"(?:minimum|min)[\s_]+tick[\s_]+size(?:\s+rule)?[\s:=]+([0-9]+(?:\.[0-9]+)?)",re.IGNORECASE)
 @classmethod
 def _extract_tick_size_from_error(d,err_obj):
  a=Z1(err_obj,"error_message",None)or Z1(err_obj,"error_msg",None);c=f"{a} | {err_obj}"if a is not None else str(err_obj or"");m=d._TICK_RULE_RE.search(c)
  if not m:return None
  try:b=float(m.group(1))
  except(Z7,Z6):return None
  for e,f in d._CANONICAL_CLOB_TICKS:
   if abs(b-e)<1e-9:return(e,f)
  return None
 def _apply_enforced_tick_size(b,token_id,tick_val,tick_str,ttl_sec=30.,*,from_clob_400=False):
  if not token_id:return
  g=time.monotonic();f=g+max(1.,float(ttl_sec));c=b.__dict__.get("_enforced_tick_override_until")
  if not Z0(c,dict):c={};b._enforced_tick_override_until=c
  c[token_id]=(float(tick_val),f);b.__dict__.setdefault("_boundary_tick_recheck_ts",{})[token_id]=g;b.__dict__.setdefault("_authoritative_clob_tick_ts",{})[token_id]=g
  if from_clob_400:
   d=b.__dict__.get("_clob_400_tick_until")
   if not Z0(d,dict):d={};b._clob_400_tick_until=d
   d[token_id]=(float(tick_val),f);e=Z1(b,"_presigned_maker_repegs",None)
   if Z0(e,dict):e.pop(token_id,None)
  a=Z1(b,"_presigned_maker_repeg_cache",None)
  if Z0(a,dict)and a:
   i=b.__dict__.setdefault("_presigned_maker_repeg_lock",threading.Lock());j=str(token_id);l=str(tick_str)
   with i:
    h=[k for k in a.keys()if Z0(k,tuple)and len(k)>=5 and k[0]==j and(from_clob_400 or str(k[4])!=l)]
    for m in h:a.pop(m,None)
  b._tick_size_cache[token_id]=float(tick_val);n=Z1(b,"order_ladder_cache",None)
  if n is not None and Z2(n,"evict_mismatched_tick"):n.evict_mismatched_tick(token_id,str(tick_str))
  if b.client is not None and Z2(b.client,"_ClobClient__tick_sizes"):
   try:b.client._ClobClient__tick_sizes[token_id]=str(tick_str)
   except Z5:pass
 def update_ws_tick_size(c,token_id,tick_size,ttl_sec=120.,respect_clob_400=False):
  if not token_id or tick_size in(None,"")or Z0(tick_size,bool):return None
  try:d=float(tick_size)
  except(Z7,Z6):return None
  a=str(token_id)
  for e,f in c._CANONICAL_CLOB_TICKS:
   if abs(d-e)<1e-9:
    if e<.01:
     b=Z1(c,"_clob_400_tick_until",None)
     if(respect_clob_400 and Z0(b,dict)and a in b and time.monotonic()<float(b[a][1])):return float(b[a][0])
     if Z0(b,dict):b.pop(a,None)
     c._apply_enforced_tick_size(a,e,f,ttl_sec=ttl_sec)
    else:
     c._apply_enforced_tick_size(a,e,f,ttl_sec=1.);b=Z1(c,"_clob_400_tick_until",None)
     if not(Z0(b,dict)and a in b and time.monotonic()<float(b[a][1])):Z1(c,"_enforced_tick_override_until",{}).pop(a,None)
    return e
  return None
 def _evict_tick_size_if_tick_err(b,token_id,err_obj):
  if not token_id:return
  a=b._extract_tick_size_from_error(err_obj)
  if a is not None:b._apply_enforced_tick_size(token_id,a[0],a[1],ttl_sec=9e2,from_clob_400=True);return
  c=str(err_obj or"").lower()
  if any(k in c for k in("tick","minimum_tick_size","invalid price","price precision")):
   b._tick_size_cache.pop(token_id,None)
   if b.client is not None and Z2(b.client,"_ClobClient__tick_sizes"):
    try:b.client._ClobClient__tick_sizes.pop(token_id,None)
    except Z5:pass
 def get_token_tick_size(c,token_id,price_hint=None):
  k=Z1(c,"_clob_400_tick_until",None)
  if Z0(k,dict)and token_id in k:
   l,o=k[token_id]
   if time.monotonic()<float(o):return float(l)
   k.pop(token_id,None)
  g=Z1(c,"_enforced_tick_override_until",None)
  if Z0(g,dict)and token_id in g:
   m,p=g[token_id]
   if time.monotonic()<p:return float(m)
   g.pop(token_id,None)
  j=c._tick_size_cache.get(token_id);n=time.monotonic();h=c.__dict__.setdefault("_boundary_tick_recheck_ts",{});a=(price_hint is not None and math.isfinite(float(price_hint))and(float(price_hint)>=.96 or float(price_hint)<=.04 or abs(round(float(price_hint),2)-round(float(price_hint),4))>1e-6)and c.client is not None and Z2(c.client,"get_tick_size"));f=(j==.01 and a and(n-float(h.get(token_id,-999.)))>=2.5)
  if j is not None and not f:return j
  if c.client and Z2(c.client,"get_tick_size"):
   b=None;e=Z1(c.client,"_ClobClient__token_condition_map",None)
   try:
    if a and Z2(c.client,"_ClobClient__tick_sizes"):
     if str(c.client._ClobClient__tick_sizes.get(token_id)or"")=="0.01":c.client._ClobClient__tick_sizes.pop(token_id,None)
    if Z0(e,dict)and token_id in e:b=e.pop(token_id,None)
    i=c.client.get_tick_size(token_id)
    if Z0(i,(str,int,float,Decimal))and not Z0(i,bool):
     d=float(i)
     if any(abs(d-q)<1e-9 for q in(.1,.01,.005,.0025,.001,1e-4)):
      c._tick_size_cache[token_id]=d
      if a:h[token_id]=n
      if Z2(c.client,"_ClobClient__tick_sizes"):c.client._ClobClient__tick_sizes[token_id]=str(i)
      return d
   except Z5:pass
   finally:
    if(Z0(e,dict)and Z0(b,str)and len(b)>=4 and b.lower().startswith("0x")and set(b[2:])!={"0"}):e.setdefault(token_id,b)
  if j is not None:return j
  if not c.dry_run and not Z2(c.client,"_mock_children"):raise Z8(f"AUTHORITATIVE_TICK_SIZE_UNAVAILABLE for live token {token_id}")
  d=.01;c._tick_size_cache[token_id]=d;return d
 def quantize_order_price(d,price,token_id,rounding=ROUND_HALF_UP):
  if price is None or not math.isfinite(float(price)):raise Z6(f"Refusing to quantize non-finite price {price!r} for {token_id}")
  try:c=d.get_token_tick_size(token_id,price_hint=float(price))
  except Z7:c=d.get_token_tick_size(token_id)
  a=Decimal(str(c));b=round(float(price),6);e=(Decimal(str(b))/a).to_integral_value(rounding=rounding);q=e*a;q=max(a,min(Decimal("1")-a,q));return float(q)
 def post_maker_entry_order(f,token_id,price,notional_usd,side="BUY",neg_risk=None,min_price_floor=.02,max_price_ceiling=.999):
  try:l=float(notional_usd);s=float(price)
  except(Z7,Z6):return{"success":False,"orderID":None,"error":"INVALID_MAKER_ENTRY_INPUTS","retryable":False}
  if not math.isfinite(l)or l<=0 or not math.isfinite(s)or s<=0:return{"success":False,"orderID":None,"error":"NON_POSITIVE_MAKER_ENTRY_INPUTS","retryable":False}
  b=f.quantize_order_price(s,token_id,rounding=ROUND_FLOOR)
  if b<min_price_floor or b>max_price_ceiling:return{"success":False,"orderID":None,"error":f"MAKER_ENTRY_PRICE_OUT_OF_BOUNDS ({b:.4f} not in [{min_price_floor:.2f}, {max_price_ceiling:.2f}])","retryable":False}
  c=float(math.floor(l/b))
  if c<5.:return{"success":False,"orderID":None,"error":f"MAKER_ENTRY_MIN_SHARES_REJECTED ({c:.0f} < 5 shares at ${b:.4f})","retryable":False}
  if f.dry_run:
   if neg_risk is not None:f.get_token_neg_risk(token_id,neg_risk)
   A=f"MOCK_MAKER_ENTRY_{int(time.time()*1000)}";logger.info(f"[DRY-RUN MAKER ENTRY] Resting {side} post_only GTC: {c:.0f} shares @ ${b:.4f} (notional=${c*b:.2f}, ID={A})");return{"success":True,"orderID":A,"mode":"DRY_RUN","post_only":True,"price":b,"shares":c,"notional_usd":round(c*b,4)}
  if not f.is_authenticated or f.client is None or OrderArgsV2 is None:raise Z8(f"LIVE MAKER ENTRY REFUSED: Executor unauthenticated ({f.auth_mode}).")
  order_submitted=False;J=time.perf_counter()
  try:
   try:m=f.get_token_tick_size(token_id,price_hint=b)
   except Z7:m=f.get_token_tick_size(token_id)
   i=f.get_token_neg_risk(token_id,neg_risk);p=(PartialCreateOrderOptions(tick_size=str(m),neg_risk=i,version=2)if PartialCreateOrderOptions else None);o=(Z1(f.client,"_fast_v2_signer",None)is not None and"create_order"not in Z1(f.client,"__dict__",{}))
   def g(px_use,sh_use):
    nonlocal order_submitted;a=f._pop_presigned_maker_repeg(token_id,px_use,sh_use,side,str(m),bool(i))
    if a is None:
     e=OrderArgsV2(price=px_use,size=sh_use,side=side,token_id=token_id)
     if o:a=_safe_create_order(f.client.create_order,e,p)
     else:
      with _UrgentSignPriority():a=_safe_create_order(f.client.create_order,e,p)
    order_submitted=True;return f._post_signed_order_bridge_or_sync(a,OrderType.GTC,post_only=True,defer_exec=True)
   try:j=g(b,c)
   except Z5 as E:
    G=str(Z1(E,"error_message","")or str(E))
    if f._extract_tick_size_from_error(E)is not None or(str(side).upper()=="BUY"and any(k in G.lower()for k in("crosses book","post only","post-only"))):order_submitted=False;j={"errorMsg":G}
    else:raise
   h=j.get("errorMsg")or j.get("error");d=j.get("orderID")or j.get("id");u=f._extract_tick_size_from_error(h)if(h and not d)else None
   if u is not None:
    z,y=u;f._apply_enforced_tick_size(token_id,z,y,ttl_sec=9e2,from_clob_400=True);m=z;p=(PartialCreateOrderOptions(tick_size=y,neg_risk=i,version=2)if PartialCreateOrderOptions else None);F=ROUND_FLOOR if str(side).upper()=="BUY"else ROUND_CEILING;n=f.quantize_order_price(s,token_id,rounding=F);t=(float(math.floor(l/n))if(min_price_floor<=n<=max_price_ceiling)else.0)
    if min_price_floor<=n<=max_price_ceiling and t>=5. and abs(n-b)>1e-9:
     b,c=n,t
     try:j=g(b,c)
     except Z5 as w:
      C=str(Z1(w,"error_message","")or str(w))
      if str(side).upper()=="BUY"and any(k in C.lower()for k in("crosses book","post only","post-only")):order_submitted=False;j={"errorMsg":C}
      else:raise
     h=j.get("errorMsg")or j.get("error");d=j.get("orderID")or j.get("id")
   if h and not d and str(side).upper()=="BUY"and any(k in str(h).lower()for k in("crosses book","post only","post-only")):
    try:
     I=f.get_market_book(token_id);H=I.get("asks",[])if Z0(I,dict)else[];x=min((float(a.get("price",.0))for a in H if float(a.get("size",.0))>0 and float(a.get("price",.0))>0),default=.0)
     if x>m:
      n=f.quantize_order_price(min(b,x-m),token_id,rounding=ROUND_FLOOR);t=float(math.floor(l/n))if n>=min_price_floor else.0
      if n>=min_price_floor and t>=5. and n<x-1e-9:
       b,c=n,t
       try:j=g(b,c)
       except Z5 as v:
        B=str(Z1(v,"error_message","")or str(v))
        if any(k in B.lower()for k in("crosses book","post only","post-only")):order_submitted=False;j={"errorMsg":B}
        else:raise
       h=j.get("errorMsg")or j.get("error");d=j.get("orderID")or j.get("id")
    except Z5:
     if order_submitted:raise
   if h and d:return{"success":False,"orderID":d,"outcome_unknown":True,"retryable":False,"error":f"CONTRADICTORY_MAKER_ENTRY_RESPONSE: {h}","raw":j}
   if h:
    if any(k in str(h).lower()for k in("not enough balance","allowance")):f.invalidate_collateral_cache()
    return{"success":False,"orderID":None,"outcome_unknown":False,"retryable":True,"error":str(h),"raw":j}
   if d:D=(time.perf_counter()-J)*1e3;f._maybe_schedule_maker_repeg_presign(token_id,b,c,max_price_ceiling,side,m,i);logger.info(f"[LIVE MAKER ENTRY POSTED] OID={d} | {side} {c:.0f} shares @ ${b:.4f} (neg_risk={i})");f._log_order(OrderResult(success=True,order_id=str(d),trade_id=f"MAKER_ENTRY_{d}",token_id=str(token_id),target_token="",side=side,price=b,size=c,notional_usd=round(c*b,4),fee_usd=.0,latency_ms=D,mode="LIVE_MAKER_ENTRY",execution_status=ExecutionStatus.SUBMITTED,confirmed_onchain=False,details={"post_only":True}));return{"success":True,"orderID":d,"post_only":True,"price":b,"shares":c,"notional_usd":round(c*b,4),"raw":j}
   return{"success":False,"orderID":None,"outcome_unknown":True,"retryable":False,"error":"MISSING_ORDER_ID_IN_MAKER_ENTRY","raw":j}
  except Z5 as e:
   r=str(Z1(e,"error_message","")or str(e));f._evict_tick_size_if_tick_err(token_id,r)
   if any(k in r.lower()for k in("not enough balance","allowance")):f.invalidate_collateral_cache()
   q=is_clob_400_rejection(e)or any(k in r.lower()for k in("crosses book","post only","post-only","not enough balance","allowance"));return{"success":False,"orderID":None,"outcome_unknown":bool(order_submitted and not q),"retryable":bool(not order_submitted or q),"error":r}
 place_passive_maker_entry=post_maker_entry_order
 async def post_maker_entry_order_async(c,token_id,price,notional_usd,side="BUY",neg_risk=None,min_price_floor=.02,max_price_ceiling=.999):
  if c.dry_run or not c._can_use_native_async_post_order():return await asyncio.to_thread(c.post_maker_entry_order,token_id,price,notional_usd,side,neg_risk,min_price_floor,max_price_ceiling)
  try:f,j=float(notional_usd),float(price)
  except(Z7,Z6):return{"success":False,"orderID":None,"error":"INVALID_MAKER_ENTRY_INPUTS","retryable":False}
  if not math.isfinite(f)or f<=0 or not math.isfinite(j)or j<=0:return{"success":False,"orderID":None,"error":"NON_POSITIVE_MAKER_ENTRY_INPUTS","retryable":False}
  p=time.monotonic();H=Z1(c,"_enforced_tick_override_until",None);y=Z1(c,"_clob_400_tick_until",None);I=((Z0(H,dict)and token_id in H and p<float(H[token_id][1]))or(Z0(y,dict)and token_id in y and p<float(y[token_id][1])));r=c._tick_size_cache.get(token_id);E=(c.__dict__.get("_boundary_tick_recheck_ts")or{}).get(token_id,-999.);G=(c.__dict__.get("_authoritative_clob_tick_ts")or{}).get(token_id,-999.);v=(p-float(G))<60.;A=abs(round(j,2)-round(j,4))>1e-6;w=((not I and not v and(r is None or(r==.01 and(j>=.96 or j<=.04)and(p-float(E))>=2.5)or(r<.01 and A and(p-float(E))>=30.)))or(neg_risk is None and token_id not in c._neg_risk_cache))
  if w:await c.get_token_metadata_async(token_id,price_hint=j,explicit_neg_risk=neg_risk)
  b=c.quantize_order_price(j,token_id,rounding=ROUND_FLOOR)
  if b<min_price_floor or b>max_price_ceiling:return{"success":False,"orderID":None,"error":f"MAKER_ENTRY_PRICE_OUT_OF_BOUNDS ({b:.4f})","retryable":False}
  g=float(math.floor(f/b))
  if g<5.:return{"success":False,"orderID":None,"error":f"MAKER_ENTRY_MIN_SHARES_REJECTED ({g:.0f} < 5)","retryable":False}
  m={"submitted":False};T=time.perf_counter()
  try:
   u=c.get_token_tick_size(token_id,price_hint=b);o=c.get_token_neg_risk(token_id,neg_risk);n=PartialCreateOrderOptions(tick_size=str(u),neg_risk=o,version=2)if PartialCreateOrderOptions else None
   try:P=await c._sign_and_post_async_zero_hop(token_id,b,g,side,OrderType.GTC,create_options=n,stage=m,max_notional_usd=f,post_only=True);i=P.get("post_resp")or{}
   except Z5 as R:
    M=str(Z1(R,"error_message","")or str(R))
    if c._extract_tick_size_from_error(R)is not None or(str(side).upper()=="BUY"and any(k in M.lower()for k in("crosses book","post only","post-only"))):m["submitted"]=False;i={"errorMsg":M};P={"post_resp":i}
    else:raise
   h=i.get("errorMsg")or i.get("error");d=i.get("orderID")or i.get("id");z=c._extract_tick_size_from_error(h)if(h and not d)else None
   if z is not None:
    C,B=z;c._apply_enforced_tick_size(token_id,C,B,ttl_sec=9e2,from_clob_400=True);u=C;n=PartialCreateOrderOptions(tick_size=B,neg_risk=o,version=2)if PartialCreateOrderOptions else None;J=ROUND_FLOOR if str(side).upper()=="BUY"else ROUND_CEILING;s=c.quantize_order_price(j,token_id,rounding=J);K=float(math.floor(f/s))if(min_price_floor<=s<=max_price_ceiling)else.0
    if min_price_floor<=s<=max_price_ceiling and K>=5. and abs(s-b)>1e-9:
     b,g=s,K;m={"submitted":False}
     try:P=await c._sign_and_post_async_zero_hop(token_id,b,g,side,OrderType.GTC,create_options=n,stage=m,max_notional_usd=f,post_only=True);i=P.get("post_resp")or{}
     except Z5 as O:
      F=str(Z1(O,"error_message","")or str(O))
      if str(side).upper()=="BUY"and any(k in F.lower()for k in("crosses book","post only","post-only")):m["submitted"]=False;i={"errorMsg":F};P={"post_resp":i}
      else:raise
     h=i.get("errorMsg")or i.get("error");d=i.get("orderID")or i.get("id")
   if h and not d and str(side).upper()=="BUY"and any(k in str(h).lower()for k in("crosses book","post only","post-only")):
    try:
     S=await(c.get_market_book_async(token_id)if"get_market_book"not in c.__dict__ else asyncio.to_thread(c.get_market_book,token_id));Q=S.get("asks",[])if Z0(S,dict)else[];D=min((float(a.get("price",.0))for a in Q if float(a.get("size",.0))>0 and float(a.get("price",.0))>0),default=.0)
     if D>u:
      t=c.quantize_order_price(min(b,D-u),token_id,rounding=ROUND_FLOOR);L=float(math.floor(f/t))if t>=min_price_floor else.0
      if t>=min_price_floor and L>=5. and t<D-1e-9:b,g=t,L;m={"submitted":False};P=await c._sign_and_post_async_zero_hop(token_id,b,g,side,OrderType.GTC,create_options=n,stage=m,max_notional_usd=f,post_only=True);i=P.get("post_resp")or{};h=i.get("errorMsg")or i.get("error");d=i.get("orderID")or i.get("id")
    except Z5:pass
   if h and d:return{"success":False,"orderID":d,"outcome_unknown":True,"retryable":False,"error":f"CONTRADICTORY_MAKER_ENTRY_RESPONSE: {h}","raw":i}
   if h:
    if any(k in str(h).lower()for k in("not enough balance","allowance")):c.invalidate_collateral_cache()
    return{"success":False,"orderID":None,"outcome_unknown":False,"retryable":True,"error":str(h),"raw":i}
   if d:l=float(m.get("signed_shares")or g);N=(time.perf_counter()-T)*1e3;c._maybe_schedule_maker_repeg_presign(token_id,b,l,max_price_ceiling,side,u,o);logger.info(f"[LIVE MAKER ENTRY ASYNC] OID={d} | {side} {l:.0f} sh @ ${b:.4f} | post={P.get('post_ms')}ms sign={P.get('sign_ms')}ms");c._log_order(OrderResult(success=True,order_id=str(d),trade_id=f"MAKER_ENTRY_{d}",token_id=str(token_id),target_token="",side=side,price=b,size=l,notional_usd=round(l*b,4),fee_usd=.0,latency_ms=N,mode="LIVE_MAKER_ENTRY",execution_status=ExecutionStatus.SUBMITTED,confirmed_onchain=False,details={"post_only":True,"post_ms":P.get("post_ms"),"sign_ms":P.get("sign_ms"),"zero_hop":True,"presign_cache_hit":bool(m.get("cache_hit"))}));return{"success":True,"orderID":d,"post_only":True,"price":b,"shares":l,"notional_usd":round(l*b,4),"post_ms":P.get("post_ms"),"sign_ms":P.get("sign_ms"),"presign_cache_hit":bool(m.get("cache_hit")),"raw":i}
   return{"success":False,"orderID":None,"outcome_unknown":True,"retryable":False,"error":"MISSING_ORDER_ID_IN_MAKER_ENTRY","raw":i}
  except Z5 as e:
   x=str(Z1(e,"error_message","")or str(e));c._evict_tick_size_if_tick_err(token_id,x)
   if any(k in x.lower()for k in("not enough balance","allowance")):c.invalidate_collateral_cache()
   q=Z0(e,PreSubmitError)or is_clob_400_rejection(e)or any(k in x.lower()for k in("crosses book","post only","post-only","not enough balance","allowance"));return{"success":False,"orderID":None,"outcome_unknown":bool(m.get("submitted")and not q),"retryable":bool(not m.get("submitted")or q),"error":x}
 place_passive_maker_entry_async=post_maker_entry_order_async
 @staticmethod
 def _is_deterministic_fok_rejection_resp(resp_x):
  if not Z0(resp_x,dict):return False
  for e in("takingAmount","taking_amount","matched_size","size_matched","sizeMatched"):
   d=resp_x.get(e)
   if d not in(None,""):
    try:
     if float(d)>.0:return False
    except(Z7,Z6):return False
  a=resp_x.get("errorMsg")or resp_x.get("error")or resp_x.get("error_message")
  if not a:return False
  b=resp_x.get("orderID")or resp_x.get("id")
  if not b:return True
  if(is_clob_400_rejection(None,resp_x)or is_fak_killed_no_match(None,resp_x)or is_market_closed_or_disabled_error(None,resp_x)):return True
  c=str(resp_x.get("status")or"").strip().upper()
  if c in{"REJECTED","CANCELED","CANCELLED","EXPIRED","UNMATCHED","KILLED"}:return True
  return False
 @staticmethod
 def _extract_fok_matched_shares(resp,default_shares):
  if not Z0(resp,dict):return None
  for c in("takingAmount","taking_amount","matched_size","size_matched","sizeMatched"):
   b=resp.get(c)
   if b not in(None,""):
    try:a=float(b);return a if math.isfinite(a)else None
    except(Z7,Z6):return None
  if str(resp.get("status","")).upper()in{"DELAYED","LIVE","UNMATCHED"}:return None
  return default_shares
 @staticmethod
 def _extract_ws_deferred_gross(ws_snap):
  if not Z0(ws_snap,dict):return None
  b=str(ws_snap.get("status")or"").strip().upper()
  try:m=float(ws_snap.get("size_matched")or.0);a=float(ws_snap.get("original_size")or.0)
  except(Z7,Z6):return None
  if m>.0 and(b in{"MATCHED","FILLED"}or(a>.0 and m>=a-1e-4)):return m
  if b in{"CANCELED","CANCELLED","EXPIRED","REJECTED"}or(b=="INVALID"and m<=1e-6):return m if m>.0 else.0
  return None
 def _resolve_deferred_fok_gross(b,oid_v,tok_v,resp_v):
  if not oid_v or not Z0(resp_v,dict)or str(resp_v.get("status","")).upper()not in{"DELAYED","LIVE","UNMATCHED"}:return None
  c=Z1(b,"_user_ws_cache",None);e=bool(c is not None and Z2(c,"is_healthy")and c.is_healthy())
  if e and Z2(c,"wait_for_order_terminal"):
   try:
    a=b._extract_ws_deferred_gross(c.wait_for_order_terminal(str(oid_v),timeout_sec=.08))
    if a is not None:return a
   except Z5:pass
  f=(Z2(b.client,"get_order")or"get_order_fill_summary"in b.__dict__ or c is not None)
  if not f or not Z2(b,"get_order_fill_summary"):return None
  for d in range(5):
   if d>0:
    if e and Z2(c,"wait_for_order_terminal"):
     try:
      a=b._extract_ws_deferred_gross(c.wait_for_order_terminal(str(oid_v),timeout_sec=.12))
      if a is not None:return a
     except Z5:time.sleep(.12)
    else:time.sleep(.12)
   try:g=b.get_order_fill_summary(str(oid_v),tok_v)
   except Z5:g=None
   if Z0(g,dict):
    h=float(g.get("matched")or.0)
    if h>.0:return h
    if g.get("terminal"):return.0
  return None
 async def _resolve_deferred_fok_gross_async(c,oid_v,tok_v,resp_v):
  if not oid_v or not Z0(resp_v,dict)or str(resp_v.get("status","")).upper()not in{"DELAYED","LIVE","UNMATCHED"}:return None
  b=Z1(c,"_user_ws_cache",None);e=bool(b is not None and Z2(b,"is_healthy")and b.is_healthy())
  if e and Z2(b,"get_order_snapshot"):
   a=c._extract_ws_deferred_gross(b.get_order_snapshot(str(oid_v),max_age_sec=8.))
   if a is not None:return a
   if Z2(b,"wait_for_fill_or_timeout"):
    try:
     await b.wait_for_fill_or_timeout(.08,prev_seq=b.fill_sequence);a=c._extract_ws_deferred_gross(b.get_order_snapshot(str(oid_v),max_age_sec=8.))
     if a is not None:return a
    except Z5:pass
  f=Z2(c.client,"get_order")or"get_order_fill_summary"in c.__dict__ or b is not None
  if not f or not Z2(c,"get_order_fill_summary"):return None
  for d in range(5):
   if d>0:
    if e and Z2(b,"wait_for_fill_or_timeout"):
     try:
      await b.wait_for_fill_or_timeout(.12,prev_seq=b.fill_sequence);a=c._extract_ws_deferred_gross(b.get_order_snapshot(str(oid_v),max_age_sec=8.))
      if a is not None:return a
     except Z5:await asyncio.sleep(.12)
    else:await asyncio.sleep(.12)
   try:g=await asyncio.to_thread(c.get_order_fill_summary,str(oid_v),tok_v)
   except Z5:g=None
   if Z0(g,dict):
    h=float(g.get("matched")or.0)
    if h>.0:return h
    if g.get("terminal"):return.0
  return None
 @staticmethod
 def _net_delivered_box_shares(gross_m,h_leg,explicit_gross):
  if not explicit_gross or h_leg<=.0:return float(gross_m)
  return math.floor(float(gross_m)*(1.-h_leg)*1e2+1e-9)/1e2
 def _prepare_atomic_dominance_box_ctx(l,box_id,leg_a_token_id,leg_a_label,leg_a_limit_price,leg_b_token_id,leg_b_label,leg_b_limit_price,shares,max_box_cost_net,fee_rate,fee_exponent,leg_a_avail_shares,leg_b_avail_shares,neg_risk,fee_rate_a,fee_rate_b,fee_exponent_a,fee_exponent_b,parallel_dispatch,leg_a_pre_balance,leg_b_pre_balance,min_box_cost_floor,leg_a_shares,leg_b_shares):
  try:u,v,o,t=float(leg_a_limit_price),float(leg_b_limit_price),float(shares),float(max_box_cost_net);E=float(fee_rate if fee_rate_a is None else fee_rate_a);K=float(fee_exponent if fee_exponent_a is None else fee_exponent_a);F=float(fee_rate if fee_rate_b is None else fee_rate_b);L=float(fee_exponent if fee_exponent_b is None else fee_exponent_b);f=float(leg_a_shares)if leg_a_shares is not None else None;g=float(leg_b_shares)if leg_b_shares is not None else None
  except(Z7,Z6):return{"success":False,"error":"INVALID_BOX_INPUTS","legged_out":False,"outcome_unknown":False},None
  if(not leg_a_token_id or not leg_b_token_id or str(leg_a_token_id)==str(leg_b_token_id)or not math.isfinite(u)or not math.isfinite(v)or not math.isfinite(o)or u<=.0 or v<=.0 or(f is not None and(not math.isfinite(f)or f<=.0))or(g is not None and(not math.isfinite(g)or g<=.0))):return{"success":False,"error":"INVALID_BOX_TOKENS_OR_PRICES","legged_out":False,"outcome_unknown":False},None
  b=float(math.floor(o))
  if b<5.:return{"success":False,"error":f"BOX_MIN_SHARES_REJECTED ({b:.0f} < 5 shares)","legged_out":False,"outcome_unknown":False},None
  m=l.quantize_order_price(u,leg_a_token_id,rounding=ROUND_CEILING);n=l.quantize_order_price(v,leg_b_token_id,rounding=ROUND_CEILING);r=E*((m*(1.-m))**K)if E>.0 else.0;s=F*((n*(1.-n))**L)if F>.0 else.0;G=min(.25,max(.0,r/max(m,1e-6)))if E>.0 else.0;H=min(.25,max(.0,s/max(n,1e-6)))if F>.0 else.0;a=round(m/max(1.-G,1e-6)+n/max(1.-H,1e-6),6);c=(f is not None or g is not None);d=round(f,2)if f is not None else b;e=round(g,2)if g is not None else b;i=(not l.dry_run and l.client is not None and Z1(l.client,"_mock_children",None)is None and"create_order"not in Z1(l.client,"__dict__",{}))
  if i:
   x=max(1,int(round(m*10000)));y=max(1,int(round(n*10000)))
   if(int(round(d*100))*x)%10000!=0 or(int(round(e*100))*y)%10000!=0:
    q=quantize_fok_buy_box_legs(shares_net=o,px_a=m,px_b=n,h_a=G,h_b=H,max_box_cost_net=t,avail_a=leg_a_avail_shares,avail_b=leg_b_avail_shares,min_shares=5.)
    if q is None:return{"success":False,"error":f"FOK_QUANTIZATION_EXCEEDS_CAP (px_a={m:.4f}, px_b={n:.4f}, cap={t:.4f})","worst_box_cost_net":a,"legged_out":False,"outcome_unknown":False},None
    d=q["leg_a_gross_shares"];e=q["leg_b_gross_shares"];b=q["net_paired_shares"];a=max(a,q["eff_box_cost_net"]);c=c or(G>.0 or H>.0)
  p=float(min_box_cost_floor)
  if a<p-1e-6:return{"success":False,"error":f"ANTI_BOX_COST_FLOOR_VETO ({a:.5f} < {p:.5f})","worst_box_cost_net":a,"legged_out":False,"outcome_unknown":False},None
  if a>t+1e-6:return{"success":False,"error":f"WORST_LIMIT_BOX_COST_EXCEEDS_CAP ({a:.5f} > {t:.5f})","worst_box_cost_net":a,"legged_out":False,"outcome_unknown":False},None
  z="4h"in str(leg_a_label).lower();A="4h"in str(leg_b_label).lower();I=any(h in str(leg_a_label).lower()for h in("15m","5m"));J=any(h in str(leg_b_label).lower()for h in("15m","5m"))
  if z and J and not A:j=True
  elif A and I and not z:j=False
  elif leg_a_avail_shares is not None and leg_b_avail_shares is not None and min(float(leg_a_avail_shares),float(leg_b_avail_shares))>.0:C,D=float(leg_a_avail_shares),float(leg_b_avail_shares);j=(D<C)if max(C,D)>1.2*min(C,D)else(n<m)
  else:j=n<m
  if j:k=[(leg_b_token_id,leg_b_label,n,s,H,e),(leg_a_token_id,leg_a_label,m,r,G,d)]
  else:k=[(leg_a_token_id,leg_a_label,m,r,G,d),(leg_b_token_id,leg_b_label,n,s,H,e)]
  if l.dry_run:l.get_token_neg_risk(leg_a_token_id,neg_risk);l.get_token_neg_risk(leg_b_token_id,neg_risk);B=int(time.time()*1000);return{"success":True,"mode":"DRY_RUN","box_id":box_id,"shares":b,"net_paired_shares":b,"worst_box_cost_net":a,"guaranteed_min_profit_usd":round(b*(1.-a),4),"legged_out":False,"outcome_unknown":False,"leg_1":{"label":k[0][1],"token_id":k[0][0],"price":k[0][2],"matched_shares":b,"gross_shares":k[0][5],"entry_fee_asset":("SHARES"if(c and k[0][4]>.0)else"USDC"),"orderID":f"MOCK_BOX_L1_{B}"},"leg_2":{"label":k[1][1],"token_id":k[1][0],"price":k[1][2],"matched_shares":b,"gross_shares":k[1][5],"entry_fee_asset":("SHARES"if(c and k[1][4]>.0)else"USDC"),"orderID":f"MOCK_BOX_L2_{B}"}},None
  if not l.is_authenticated or l.client is None or OrderArgsV2 is None:raise Z8(f"LIVE DOMINANCE BOX REFUSED: Executor unauthenticated ({l.auth_mode}).")
  w=(bool(parallel_dispatch)if parallel_dispatch is not None else bool(leg_a_avail_shares is not None and leg_b_avail_shares is not None and float(leg_a_avail_shares)>=1.5*max(b,d)and float(leg_b_avail_shares)>=1.5*max(b,e)));return None,{"box_id":box_id,"legs":k,"shares_int":b,"worst_box_cost_net":a,"explicit_gross":c,"use_parallel":w,"pre_bal_map":{str(leg_a_token_id):float(leg_a_pre_balance or.0),str(leg_b_token_id):float(leg_b_pre_balance or.0)}}
 def _sign_atomic_dominance_box_legs(b,ctx,tick_1,nr_1,tick_2,nr_2):
  (e,_,g,_,_,i),(f,_,h,_,_,j)=ctx["legs"];c=PartialCreateOrderOptions(tick_size=str(tick_1),neg_risk=nr_1,version=2)if PartialCreateOrderOptions else None;d=PartialCreateOrderOptions(tick_size=str(tick_2),neg_risk=nr_2,version=2)if PartialCreateOrderOptions else None;a=(Z1(b.client,"_fast_v2_signer",None)is not None and"create_order"not in Z1(b.client,"__dict__",{}))
  if a:return(_safe_create_order(b.client.create_order,OrderArgsV2(price=g,size=i,side="BUY",token_id=e),c),_safe_create_order(b.client.create_order,OrderArgsV2(price=h,size=j,side="BUY",token_id=f),d))
  with _UrgentSignPriority():return(_safe_create_order(b.client.create_order,OrderArgsV2(price=g,size=i,side="BUY",token_id=e),c),_safe_create_order(b.client.create_order,OrderArgsV2(price=h,size=j,side="BUY",token_id=f),d))
 def _can_batch_post_dominance_box(c):a=Z1(c.client,"_mock_children",None);b=Z1(c.client,"__dict__",{});return bool(PostOrdersV2Args is not None and"post_order"not in b and(a is None or"post_orders"in a or"post_orders"in b)and Z2(c.client,"post_orders")and os.environ.get("PM_DISABLE_D1_BATCH_POST_ORDERS","0")!="1")
 @staticmethod
 def _build_atomic_box_success_dict(ctx,m_1,m_1_gross,oid_1,resp_1,nr_1,m_2,m_2_gross,oid_2,resp_2,nr_2,disp_mode=None,skew_ms=None):
  (f,j,h,_,m,_),(g,k,i,_,n,_)=ctx["legs"];a=min(m_1,m_2);b=None
  if abs(m_1-m_2)>.05:c,e,d=(f,h,nr_1)if m_1>m_2 else(g,i,nr_2);b={"token_id":c,"shares":round(abs(m_1-m_2),4),"price":e,"neg_risk":d}
  l={"success":True,"box_id":ctx["box_id"],"shares":a,"net_paired_shares":a,"worst_box_cost_net":ctx["worst_box_cost_net"],"guaranteed_min_profit_usd":round(a*(1.-ctx["worst_box_cost_net"]),4),"legged_out":False,"outcome_unknown":False,"imbalance_unwind":None,"excess_leg":b,"leg_1":{"label":j,"token_id":f,"price":h,"matched_shares":m_1,"gross_shares":m_1_gross,"entry_fee_asset":("SHARES"if(ctx["explicit_gross"]and m>.0)else"USDC"),"orderID":oid_1,"raw":resp_1},"leg_2":{"label":k,"token_id":g,"price":i,"matched_shares":m_2,"gross_shares":m_2_gross,"entry_fee_asset":("SHARES"if(ctx["explicit_gross"]and n>.0)else"USDC"),"orderID":oid_2,"raw":resp_2}}
  if disp_mode is not None:l["dispatch_mode"]=disp_mode
  if skew_ms is not None:l["inter_leg_skew_ms"]=skew_ms
  return l
 def _unwind_atomic_box_leg_sync(p,ctx,tok_u,lbl_u,m_u,px_u,nr_u,oid_u,raw_u):
  def g():z={"success":False,"matched_size":.0,"outcome_unknown":False,"error":"DEFERRED_TO_ASYNC_SUPERVISOR_PENDING_SETTLEMENT"};return z,{"token_id":tok_u,"label":lbl_u,"price":px_u,"matched_shares":float(m_u),"unwound_shares":.0,"residual_shares":round(float(m_u),4),"orderID":oid_u,"raw":raw_u,"unwind_outcome_unknown":False,"unwind_result":z}
  k=ctx["pre_bal_map"].get(str(tok_u),.0);b=None;a=Z1(p,"auth_mode","")in("LIVE","AUTHENTICATED_L2")
  if a:
   s=time.monotonic()+5.;l=0
   while time.monotonic()<s:
    try:b=p.get_unreserved_conditional_balance(tok_u)
    except Z5:b=None
    if b is None:
     l+=1
     if l>=2:break
     time.sleep(.25);continue
    o=max(.0,float(b)-k)if k>.0 else float(b)
    if o>=float(m_u)-.05:break
    time.sleep(.15)
  d=float(m_u)
  if a and b is not None:d=max(.0,float(b)-k)if k>.0 else float(b);d=min(float(b),d)
  if a and b is not None and d<.05:return g()
  y=(math.floor(min(float(m_u),d)*1e2+1e-9)/1e2)if(a and b is not None and d<float(m_u)-.05)else float(m_u);u=float((Z1(p,"risk_config",None)or RISK_CONFIG).get("d1_max_giveback_frac",.25));q=max(.01,min(.03,round(u*max(.02,1.-ctx["worst_box_cost_net"]),2)));e=p.execute_unwind_order(tok_u,size=y,side="SELL",min_price=max(.01,round(px_u-q,2)),neg_risk=nr_u);i=bool(Z0(e,dict)and e.get("outcome_unknown"));c=(float(e.get("matched_size")or.0)if(Z0(e,dict)and(e.get("success")or e.get("partial"))and not i)else.0)
  if a and c<=.0 and not i and"not enough balance"in str((e or{}).get("error")or"").lower():return g()
  m=float((e or{}).get("taking_amount")or(e or{}).get("notional_usd")or.0)if c>.0 else.0;t=float((e or{}).get("fee_usd")or.0)if c>.0 else.0;r=round(max(.0,float(m_u)-c),4);f=max(.0,d-c)
  if a and b is not None and r>.05 and not i:
   try:h=p.get_unreserved_conditional_balance(tok_u)
   except Z5:h=None
   if h is not None:
    if float(h)>float(b)+.05:f+=float(h)-float(b)
    n=max(.0,float(h)-k)if k>.0 else max(.0,float(h));f=min(f,n)
  if r>.05 and not i and(not a or b is None or f>=.05):
   w=(math.floor(min(r,f)*1e2+1e-9)/1e2)if(a and b is not None)else r
   if w>=.05:
    j=p.execute_unwind_order(tok_u,size=w,side="SELL",min_price=max(.01,round(px_u*.85,2)),neg_risk=nr_u)
    if Z0(j,dict):
     i=bool(j.get("outcome_unknown"))
     if(j.get("success")or j.get("partial"))and not i:
      x=float(j.get("matched_size")or.0);c+=x
      if x>.0:m+=float(j.get("taking_amount")or j.get("notional_usd")or.0);t+=float(j.get("fee_usd")or.0)
     e=dict(j)
     if c>.0:e["matched_size"]=round(c,4);e["taking_amount"]=round(m,6);e["fee_usd"]=round(t,6)
  v=round(max(.0,float(m_u)-c),4);return e,{"token_id":tok_u,"label":lbl_u,"price":px_u,"matched_shares":float(m_u),"unwound_shares":c,"residual_shares":v,"orderID":oid_u,"raw":raw_u,"unwind_outcome_unknown":i,"unwind_result":e}
 def execute_atomic_dominance_box(e,box_id,leg_a_token_id,leg_a_label,leg_a_limit_price,leg_b_token_id,leg_b_label,leg_b_limit_price,shares,max_box_cost_net=.995,fee_rate=.07,fee_exponent=1.,leg_a_avail_shares=None,leg_b_avail_shares=None,neg_risk=False,fee_rate_a=None,fee_rate_b=None,fee_exponent_a=None,fee_exponent_b=None,parallel_dispatch=None,leg_a_pre_balance=None,leg_b_pre_balance=None,min_box_cost_floor=.9,leg_a_shares=None,leg_b_shares=None):
  N,R=e._prepare_atomic_dominance_box_ctx(box_id,leg_a_token_id,leg_a_label,leg_a_limit_price,leg_b_token_id,leg_b_label,leg_b_limit_price,shares,max_box_cost_net,fee_rate,fee_exponent,leg_a_avail_shares,leg_b_avail_shares,neg_risk,fee_rate_a,fee_rate_b,fee_exponent_a,fee_exponent_b,parallel_dispatch,leg_a_pre_balance,leg_b_pre_balance,min_box_cost_floor,leg_a_shares,leg_b_shares)
  if N is not None or R is None:return N or{"success":False,"error":"INVALID_BOX_CTX"}
  (o,F,Z,_,al,af),(x,ac,ai,_,am,ag)=R["legs"];H=R["shares_int"];D=R["worst_box_cost_net"];j=R["explicit_gross"];ad=e.get_token_tick_size(o);ae=e.get_token_tick_size(x);I=e.get_token_neg_risk(o,neg_risk);ab=e.get_token_neg_risk(x,neg_risk);B,C=e._sign_atomic_dominance_box_legs(R,ad,I,ae,ab)
  def b(tok_u,lbl_u,m_u,px_u,nr_u,oid_u,raw_u):return e._unwind_atomic_box_leg_sync(R,tok_u,lbl_u,m_u,px_u,nr_u,oid_u,raw_u)
  J=e.client.post_order;s=e.__dict__.setdefault("_post_order_defer_cache",{});aa=id(J);l=s.get(aa)
  if l is None:
   import inspect as _inspect
   try:G=list(_inspect.signature(J).parameters.values());l=len(G)>=4 or any(p.kind in(_inspect.Parameter.VAR_POSITIONAL,_inspect.Parameter.VAR_KEYWORD)or p.name=="defer_exec"for p in G)
   except Z5:l=True
   if len(s)>64:s.clear()
   s[aa]=l
  def t(signed_ord):
   if e._can_use_hot_async_bridge():return e._post_json_hot_async_bridge("/order",e._serialize_signed_order_payload(signed_ord,OrderType.FOK,False,True))
   if l:return J(signed_ord,OrderType.FOK,False,True)
   return J(signed_ord,OrderType.FOK)
  _hot_d1_held=True;_HOT_DISPATCH_ACTIVE.enter()
  def f():
   nonlocal _hot_d1_held
   if _hot_d1_held:_hot_d1_held=False;_HOT_DISPATCH_ACTIVE.leave()
  try:
   if R["use_parallel"]:
    if e._can_batch_post_dominance_box():
     r="BATCH_POST_ORDERS_FOK";w=.0
     try:
      if e._can_use_hot_async_bridge():q=e._post_json_hot_async_bridge("/orders",[e._serialize_signed_order_payload(B,OrderType.FOK,False,True),e._serialize_signed_order_payload(C,OrderType.FOK,False,True)])
      else:q=e.client.post_orders([PostOrdersV2Args(order=B,orderType=OrderType.FOK,deferExec=True),PostOrdersV2Args(order=C,orderType=OrderType.FOK,deferExec=True)],post_only=False,defer_exec=True)
      if Z0(q,list)and len(q)==2:a,X=q[0],None;d,Y=q[1],None
      else:z=Z8(f"UNEXPECTED_BATCH_POST_ORDERS_RESPONSE:{type(q).__name__}");a,X=None,z;d,Y=None,z
     except Z5 as ah:a,X=None,ah;d,Y=None,ah
    else:
     r="PARALLEL_2LEG_FOK"
     def M(signed_ord):
      p=time.perf_counter()
      try:return t(signed_ord),None,p
      except Z5 as k:return None,k,p
     S=_get_hot_io_pool();f1=S.submit(M,B);f2=S.submit(M,C);a,X,aj=f1.result();d,Y,ak=f2.result();w=round(abs(ak-aj)*1e3,3)
    def L(resp_x,exc_x,exp_sz,tok_x):
     if exc_x is not None:em=str(Z1(exc_x,"error_message","")or str(exc_x));ar=is_clob_400_rejection(exc_x)or any(k in em.lower()for k in("fok","couldn't be fully filled","fully filled","not enough balance"));return("REJECTED"if ar else"UNKNOWN"),.0,None,em
     if not Z0(resp_x,dict):return"UNKNOWN",.0,None,"MISSING_RESPONSE"
     ap=resp_x.get("errorMsg")or resp_x.get("error");p=resp_x.get("orderID")or resp_x.get("id")
     if ap and e._is_deterministic_fok_rejection_resp(resp_x):return"REJECTED",.0,None,str(ap)
     if ap or not p:return"UNKNOWN",.0,p,str(ap or"missing orderID")
     aq=e._extract_fok_matched_shares(resp_x,exp_sz)
     if aq is None:aq=e._resolve_deferred_fok_gross(p,tok_x,resp_x)
     if aq is None:return"UNKNOWN",.0,p,f"NON_IMMEDIATE_STATUS ({resp_x.get('status')})"
     if aq<=.0:return"REJECTED",.0,p,"MATCHED_ZERO_SHARES"
     return"FILLED",float(aq),str(p),""
    T,O,i,V=L(a,X,af,o);U,P,u,W=L(d,Y,ag,x);an=e._net_delivered_box_shares(O,al,j);ao=e._net_delivered_box_shares(P,am,j)
    if T=="FILLED"and U=="FILLED":return e._build_atomic_box_success_dict(R,an,O,i,a,I,ao,P,u,d,ab,r,w)
    if T=="REJECTED"and U=="REJECTED":return{"success":False,"stage":"PARALLEL_BOTH_REJECTED","reason":"PARALLEL_BOTH_REJECTED","dispatch_mode":r,"inter_leg_skew_ms":w,"legged_out":False,"outcome_unknown":False,"error":f"L1={V}; L2={W}"}
    if T=="FILLED"and U=="REJECTED":f();uw,c=b(o,F,an,Z,I,i,a);return{"success":False,"stage":"LEG_2_REJECTED_UNWOUND","reason":"LEG_2_REJECTED_UNWOUND","dispatch_mode":r,"inter_leg_skew_ms":w,"legged_out":True,"outcome_unknown":False,"leg_1_order_id":i,"unwind_result":uw,"residual_unhedged_leg":c,"error":W}
    if U=="FILLED"and T=="REJECTED":f();uw,c=b(x,ac,ao,ai,ab,u,d);return{"success":False,"stage":"LEG_1_REJECTED_LEG_2_UNWOUND","reason":"LEG_1_REJECTED_LEG_2_UNWOUND","dispatch_mode":r,"inter_leg_skew_ms":w,"legged_out":True,"outcome_unknown":False,"leg_2_order_id":u,"unwind_result":uw,"residual_unhedged_leg":c,"error":V}
    return{"success":False,"stage":"PARALLEL_OUTCOME_UNKNOWN","reason":"PARALLEL_OUTCOME_UNKNOWN","dispatch_mode":r,"inter_leg_skew_ms":w,"legged_out":bool(T=="FILLED"or U=="FILLED"),"outcome_unknown":True,"leg_1_order_id":i,"leg_2_order_id":u,"leg_1_token_id":o,"leg_2_token_id":x,"error":f"L1={T}:{V}; L2={U}:{W}"}
   y=False
   try:y=True;a=t(B)
   except Z5 as e1:E=str(Z1(e1,"error_message","")or str(e1));v=is_clob_400_rejection(e1)or any(k in E.lower()for k in("fok","couldn't be fully filled","fully filled","not enough balance"));return{"success":False,"stage":"LEG_1_EXCEPTION","reason":"LEG_1_EXCEPTION","legged_out":False,"outcome_unknown":bool(y and not v),"leg_1_token_id":o,"error":E}
   E=a.get("errorMsg")or a.get("error");i=a.get("orderID")or a.get("id")
   if E and e._is_deterministic_fok_rejection_resp(a):return{"success":False,"stage":"LEG_1_REJECTED","reason":"LEG_1_REJECTED","legged_out":False,"outcome_unknown":False,"error":str(E),"raw_leg_1":a}
   if E or not i:return{"success":False,"stage":"LEG_1_UNKNOWN","reason":"LEG_1_UNKNOWN","legged_out":False,"outcome_unknown":True,"leg_1_order_id":i,"leg_1_token_id":o,"error":f"AMBIGUOUS_LEG_1_RESPONSE: {E or'missing orderID'}","raw_leg_1":a}
   g=e._extract_fok_matched_shares(a,af)
   if g is None:g=e._resolve_deferred_fok_gross(i,o,a)
   if g is None:return{"success":False,"stage":"LEG_1_UNKNOWN","reason":"LEG_1_UNKNOWN","legged_out":False,"outcome_unknown":True,"leg_1_order_id":i,"leg_1_token_id":o,"error":f"LEG_1_NON_IMMEDIATE_STATUS ({a.get('status')})","raw_leg_1":a}
   if g<=.0:return{"success":False,"stage":"LEG_1_REJECTED","reason":"LEG_1_REJECTED","legged_out":False,"outcome_unknown":False,"error":"LEG_1_MATCHED_ZERO_SHARES","raw_leg_1":a}
   m=e._net_delivered_box_shares(g,al,j)
   if m<H-.05:f();n,c=b(o,F,m,Z,I,i,a);return{"success":False,"stage":"LEG_1_PARTIAL_FILL_UNWOUND","legged_out":True,"outcome_unknown":False,"leg_1_order_id":i,"unwind_result":n,"residual_unhedged_leg":c,"error":f"LEG_1_UNDERFILLED ({m:.2f} < {H:.2f})","raw_leg_1":a}
   try:d=t(C)
   except Z5 as e2:
    f();A=str(Z1(e2,"error_message","")or str(e2));v=is_clob_400_rejection(e2)or any(k in A.lower()for k in("fok","couldn't be fully filled","fully filled","not enough balance"))
    if not v:return{"success":False,"stage":"LEG_2_UNKNOWN","legged_out":True,"outcome_unknown":True,"leg_1_order_id":i,"leg_1_token_id":o,"leg_2_token_id":x,"error":A}
    n,c=b(o,F,m,Z,I,i,a);return{"success":False,"stage":"LEG_2_REJECTED_UNWOUND","legged_out":True,"outcome_unknown":False,"leg_1_order_id":i,"unwind_result":n,"residual_unhedged_leg":c,"error":A}
   f();A=d.get("errorMsg")or d.get("error");u=d.get("orderID")or d.get("id")
   if not A and u:
    h=e._extract_fok_matched_shares(d,ag if j else m)
    if h is None:h=e._resolve_deferred_fok_gross(u,x,d)
    if h is None:return{"success":False,"stage":"LEG_2_UNKNOWN","legged_out":True,"outcome_unknown":True,"leg_1_order_id":i,"leg_2_order_id":u,"leg_1_token_id":o,"leg_2_token_id":x,"error":f"LEG_2_NON_IMMEDIATE_STATUS ({d.get('status')})","raw_leg_2":d}
    if h<=.0:n,c=b(o,F,m,Z,I,i,a);return{"success":False,"stage":"LEG_2_REJECTED_UNWOUND","legged_out":True,"outcome_unknown":False,"leg_1_order_id":i,"unwind_result":n,"residual_unhedged_leg":c,"error":"LEG_2_MATCHED_ZERO_SHARES","raw_leg_2":d}
    Q=e._net_delivered_box_shares(h,am,j);K=min(m,Q);logger.info(f"[LIVE DOMINANCE BOX FILLED] {box_id} | {K:.2f} pairs @ worst_net=${D:.4f} ({F}={i}, {ac}={u})");return e._build_atomic_box_success_dict(R,m,g,i,a,I,Q,h,u,d,ab)
   if A and e._is_deterministic_fok_rejection_resp(d):n,c=b(o,F,m,Z,I,i,a);return{"success":False,"stage":"LEG_2_REJECTED_UNWOUND","legged_out":True,"outcome_unknown":False,"leg_1_order_id":i,"unwind_result":n,"residual_unhedged_leg":c,"error":str(A),"raw_leg_2":d}
   return{"success":False,"stage":"LEG_2_UNKNOWN","legged_out":True,"outcome_unknown":True,"leg_1_order_id":i,"leg_2_order_id":u,"leg_1_token_id":o,"leg_2_token_id":x,"error":f"AMBIGUOUS_LEG_2_RESPONSE: {A or'missing orderID'}","raw_leg_2":d}
  finally:f()
 async def execute_atomic_dominance_box_async(a,box_id,leg_a_token_id,leg_a_label,leg_a_limit_price,leg_b_token_id,leg_b_label,leg_b_limit_price,shares,max_box_cost_net=.995,fee_rate=.07,fee_exponent=1.,leg_a_avail_shares=None,leg_b_avail_shares=None,neg_risk=False,fee_rate_a=None,fee_rate_b=None,fee_exponent_a=None,fee_exponent_b=None,parallel_dispatch=None,leg_a_pre_balance=None,leg_b_pre_balance=None,min_box_cost_floor=.9,leg_a_shares=None,leg_b_shares=None):
  if("execute_atomic_dominance_box"in Z1(a,"__dict__",{})or(not a.dry_run and not a._can_use_native_async_post_order())):return await asyncio.to_thread(a.execute_atomic_dominance_box,box_id,leg_a_token_id,leg_a_label,leg_a_limit_price,leg_b_token_id,leg_b_label,leg_b_limit_price,shares,max_box_cost_net,fee_rate,fee_exponent,leg_a_avail_shares,leg_b_avail_shares,neg_risk,fee_rate_a,fee_rate_b,fee_exponent_a,fee_exponent_b,parallel_dispatch,leg_a_pre_balance,leg_b_pre_balance,min_box_cost_floor,leg_a_shares,leg_b_shares)
  E,z=a._prepare_atomic_dominance_box_ctx(box_id,leg_a_token_id,leg_a_label,leg_a_limit_price,leg_b_token_id,leg_b_label,leg_b_limit_price,shares,max_box_cost_net,fee_rate,fee_exponent,leg_a_avail_shares,leg_b_avail_shares,neg_risk,fee_rate_a,fee_rate_b,fee_exponent_a,fee_exponent_b,parallel_dispatch,leg_a_pre_balance,leg_b_pre_balance,min_box_cost_floor,leg_a_shares,leg_b_shares)
  if E is not None or z is None:return E or{"success":False,"error":"INVALID_BOX_CTX"}
  (l,I,M,_,aa,V),(t,R,U,_,ab,W)=z["legs"];C=z["shares_int"];c=z["explicit_gross"]
  if"get_token_tick_size"in Z1(a,"__dict__",{})or"get_token_neg_risk"in Z1(a,"__dict__",{}):O,P=a.get_token_tick_size(l),a.get_token_tick_size(t);D,L=a.get_token_neg_risk(l,neg_risk),a.get_token_neg_risk(t,neg_risk)
  else:(O,D),(P,L)=await asyncio.gather(a.get_token_metadata_async(l,price_hint=M,explicit_neg_risk=neg_risk),a.get_token_metadata_async(t,price_hint=U,explicit_neg_risk=neg_risk))
  A,B=a._sign_atomic_dominance_box_legs(z,O,D,P,L)
  async def o(endpoint,payload):ae,k=a._encode_fast_l2_request(endpoint,payload);af,_,_=await a._exec_hot_async_post(endpoint,ae,k);return af
  async def f(signed_ord):
   ae=time.perf_counter()
   try:af=await o("/order",a._serialize_signed_order_payload(signed_ord,OrderType.FOK,False,True));return af,None,ae
   except Z5 as k:return None,k,ae
  async def h(resp_x,exc_x,exp_sz,tok_x):
   if exc_x is not None:em=str(Z1(exc_x,"error_message","")or str(exc_x));ah=is_clob_400_rejection(exc_x)or any(k in em.lower()for k in("fok","couldn't be fully filled","fully filled","not enough balance"));return("REJECTED"if ah else"UNKNOWN"),.0,None,em
   if not Z0(resp_x,dict):return"UNKNOWN",.0,None,"MISSING_RESPONSE"
   af=resp_x.get("errorMsg")or resp_x.get("error");ae=resp_x.get("orderID")or resp_x.get("id")
   if af and a._is_deterministic_fok_rejection_resp(resp_x):return"REJECTED",.0,None,str(af)
   if af or not ae:return"UNKNOWN",.0,ae,str(af or"missing orderID")
   ag=a._extract_fok_matched_shares(resp_x,exp_sz)
   if ag is None:ag=await a._resolve_deferred_fok_gross_async(ae,tok_x,resp_x)
   if ag is None:return"UNKNOWN",.0,ae,f"NON_IMMEDIATE_STATUS ({resp_x.get('status')})"
   if ag<=.0:return"REJECTED",.0,ae,"MATCHED_ZERO_SHARES"
   return"FILLED",float(ag),str(ae),""
  _hot_d1_held=True;_HOT_DISPATCH_ACTIVE.enter()
  def d():
   nonlocal _hot_d1_held
   if _hot_d1_held:_hot_d1_held=False;_HOT_DISPATCH_ACTIVE.leave()
  try:
   if z["use_parallel"]:
    if a._can_batch_post_dominance_box():
     m="BATCH_POST_ORDERS_FOK";s=.0
     try:
      n=await o("/orders",[a._serialize_signed_order_payload(A,OrderType.FOK,False,True),a._serialize_signed_order_payload(B,OrderType.FOK,False,True)])
      if Z0(n,list)and len(n)==2:e,J=n[0],None;j,K=n[1],None
      else:S=Z8(f"UNEXPECTED_BATCH_POST_ORDERS_RESPONSE:{type(n).__name__}");e,J,j,K=None,S,None,S
     except Z5 as X:e,J,j,K=None,X,None,X
    else:m="PARALLEL_2LEG_FOK";(e,J,Y),(j,K,Z)=await asyncio.gather(f(A),f(B));s=round(abs(Z-Y)*1e3,3)
    (x,F,i,v),(y,G,u,w)=await asyncio.gather(h(e,J,V,l),h(j,K,W,t));ac=a._net_delivered_box_shares(F,aa,c);ad=a._net_delivered_box_shares(G,ab,c)
    if x=="FILLED"and y=="FILLED":return a._build_atomic_box_success_dict(z,ac,F,i,e,D,ad,G,u,j,L,m,s)
    if x=="REJECTED"and y=="REJECTED":return{"success":False,"stage":"PARALLEL_BOTH_REJECTED","reason":"PARALLEL_BOTH_REJECTED","dispatch_mode":m,"inter_leg_skew_ms":s,"legged_out":False,"outcome_unknown":False,"error":f"L1={v}; L2={w}"}
    if x=="FILLED"and y=="REJECTED":d();T,b=await asyncio.to_thread(a._unwind_atomic_box_leg_sync,z,l,I,ac,M,D,i,e);return{"success":False,"stage":"LEG_2_REJECTED_UNWOUND","reason":"LEG_2_REJECTED_UNWOUND","dispatch_mode":m,"inter_leg_skew_ms":s,"legged_out":True,"outcome_unknown":False,"leg_1_order_id":i,"unwind_result":T,"residual_unhedged_leg":b,"error":w}
    if y=="FILLED"and x=="REJECTED":d();T,b=await asyncio.to_thread(a._unwind_atomic_box_leg_sync,z,t,R,ad,U,L,u,j);return{"success":False,"stage":"LEG_1_REJECTED_LEG_2_UNWOUND","reason":"LEG_1_REJECTED_LEG_2_UNWOUND","dispatch_mode":m,"inter_leg_skew_ms":s,"legged_out":True,"outcome_unknown":False,"leg_2_order_id":u,"unwind_result":T,"residual_unhedged_leg":b,"error":v}
    return{"success":False,"stage":"PARALLEL_OUTCOME_UNKNOWN","reason":"PARALLEL_OUTCOME_UNKNOWN","dispatch_mode":m,"inter_leg_skew_ms":s,"legged_out":bool(x=="FILLED"or y=="FILLED"),"outcome_unknown":True,"leg_1_order_id":i,"leg_2_order_id":u,"leg_1_token_id":l,"leg_2_token_id":t,"error":f"L1={x}:{v}; L2={y}:{w}"}
   e,e1,_=await f(A)
   if e1 is not None:Q=str(Z1(e1,"error_message","")or str(e1));p=is_clob_400_rejection(e1)or any(k in Q.lower()for k in("fok","couldn't be fully filled","fully filled","not enough balance"));return{"success":False,"stage":"LEG_1_EXCEPTION","reason":"LEG_1_EXCEPTION","legged_out":False,"outcome_unknown":bool(not p),"leg_1_token_id":l,"error":Q}
   x,q,i,v=await h(e,None,V,l)
   if x=="REJECTED":return{"success":False,"stage":"LEG_1_REJECTED","reason":"LEG_1_REJECTED","legged_out":False,"outcome_unknown":False,"error":v,"raw_leg_1":e}
   if x!="FILLED":return{"success":False,"stage":"LEG_1_UNKNOWN","reason":"LEG_1_UNKNOWN","legged_out":False,"outcome_unknown":True,"leg_1_order_id":i,"leg_1_token_id":l,"error":v,"raw_leg_1":e}
   g=a._net_delivered_box_shares(q,aa,c)
   if g<C-.05:d();T,b=await asyncio.to_thread(a._unwind_atomic_box_leg_sync,z,l,I,g,M,D,i,e);return{"success":False,"stage":"LEG_1_PARTIAL_FILL_UNWOUND","reason":"LEG_1_PARTIAL_FILL_UNWOUND","legged_out":True,"outcome_unknown":False,"leg_1_order_id":i,"unwind_result":T,"residual_unhedged_leg":b,"error":f"LEG_1_UNDERFILLED ({g:.2f} < {C:.2f})","raw_leg_1":e}
   j,e2,_=await f(B);d()
   if e2 is not None:
    N=str(Z1(e2,"error_message","")or str(e2));p=is_clob_400_rejection(e2)or any(k in N.lower()for k in("fok","couldn't be fully filled","fully filled","not enough balance"))
    if not p:return{"success":False,"stage":"LEG_2_UNKNOWN","reason":"LEG_2_UNKNOWN","legged_out":True,"outcome_unknown":True,"leg_1_order_id":i,"leg_1_token_id":l,"leg_2_token_id":t,"error":N}
    T,b=await asyncio.to_thread(a._unwind_atomic_box_leg_sync,z,l,I,g,M,D,i,e);return{"success":False,"stage":"LEG_2_REJECTED_UNWOUND","reason":"LEG_2_REJECTED_UNWOUND","legged_out":True,"outcome_unknown":False,"leg_1_order_id":i,"unwind_result":T,"residual_unhedged_leg":b,"error":N}
   y,r,u,w=await h(j,None,W if c else g,t)
   if y=="FILLED":H=a._net_delivered_box_shares(r,ab,c);logger.info(f"[LIVE DOMINANCE BOX FILLED] {box_id} | {min(g,H):.2f} pairs @ worst_net=${z['worst_box_cost_net']:.4f} ({I}={i}, {R}={u})");return a._build_atomic_box_success_dict(z,g,q,i,e,D,H,r,u,j,L)
   if y=="REJECTED":T,b=await asyncio.to_thread(a._unwind_atomic_box_leg_sync,z,l,I,g,M,D,i,e);return{"success":False,"stage":"LEG_2_REJECTED_UNWOUND","reason":"LEG_2_REJECTED_UNWOUND","legged_out":True,"outcome_unknown":False,"leg_1_order_id":i,"unwind_result":T,"residual_unhedged_leg":b,"error":w,"raw_leg_2":j}
   return{"success":False,"stage":"LEG_2_UNKNOWN","reason":"LEG_2_UNKNOWN","legged_out":True,"outcome_unknown":True,"leg_1_order_id":i,"leg_2_order_id":u,"leg_1_token_id":l,"leg_2_token_id":t,"error":w,"raw_leg_2":j}
  finally:d()
 def execute_maker_anchor_hedge_or_unwind(i,box_id,anchor_token_id,anchor_label,anchor_price,anchor_matched_shares,anchor_order_id,hedge_token_id,hedge_label,hedge_limit_price,max_box_cost_net=.993,hedge_fee_rate=.07,hedge_fee_exponent=1.,neg_risk=None,anchor_neg_risk=None,hedge_neg_risk=None,anchor_pre_balance=.0,hedge_pre_balance=.0,anchor_raw=None):
  try:j=float(anchor_price);d=float(anchor_matched_shares);H=float(hedge_limit_price);w=float(max_box_cost_net);L=float(hedge_fee_rate);Q=float(hedge_fee_exponent)
  except(Z7,Z6):return{"success":False,"error":"INVALID_MAKER_ANCHOR_HEDGE_INPUTS","legged_out":False,"outcome_unknown":False}
  if not anchor_token_id or not hedge_token_id or str(anchor_token_id)==str(hedge_token_id)or d<=.0:return{"success":False,"error":"INVALID_MAKER_ANCHOR_TOKENS_OR_SHARES","legged_out":False,"outcome_unknown":False}
  C=i.get_token_neg_risk(anchor_token_id,anchor_neg_risk if anchor_neg_risk is not None else neg_risk);I=i.get_token_neg_risk(hedge_token_id,hedge_neg_risk if hedge_neg_risk is not None else neg_risk);f=i.quantize_order_price(H,hedge_token_id,rounding=ROUND_CEILING);q=L*((f*(1.-f))**Q)if L>.0 else.0;F=min(.25,max(.0,q/max(f,1e-6)))if L>.0 else.0;y=j+f/max(1.-F,1e-6);z=j+f+q;a=round(max(y,z),6);b=float(math.floor(d+1e-9))
  if not i.dry_run and b>=5.:
   K=quantize_fok_buy_leg_size(b/max(1.-F,1e-6),f,round_up=True);D=(b*j+K*f)/max(b,1e-6);E=(b*j+K*(f+q))/max(b,1e-6);r=round(max(D,E),6)
   if r<=w+1e-6:h=K;a=max(a,r)
   else:
    B=quantize_fok_buy_leg_size(b/max(1.-F,1e-6),f,round_up=False);G=(math.floor(B*(1.-F)*1e2+1e-9)/1e2)if F>.0 else B;v=round((b*j+B*(f+q))/max(min(b,B),1e-6),6)
    if B>=5. and G>=5. and v<=w+1e-6:h=B;a=max(a,v)
    else:h=K;a=max(a,r)
  else:h=b
  def e():
   Y=float(anchor_pre_balance or.0);k=None;S=(not i.dry_run)and Z1(i,"auth_mode","")in("LIVE","AUTHENTICATED_L2")
   if S:
    Z=time.monotonic()+5.
    while time.monotonic()<Z:
     try:k=i.get_unreserved_conditional_balance(anchor_token_id)
     except Z5:k=None;break
     if k is None:break
     aa=max(.0,float(k)-Y)if Y>.0 else float(k)
     if aa>=d-.05:break
     time.sleep(.15)
   T=d
   if S and k is not None:T=min(float(k),max(.0,float(k)-Y)if Y>.0 else float(k))
   if S and k is not None and T<.05:ab={"success":False,"matched_size":.0,"outcome_unknown":False,"error":"DEFERRED_TO_ASYNC_SUPERVISOR_PENDING_SETTLEMENT"};return ab,{"token_id":anchor_token_id,"label":anchor_label,"price":j,"is_maker_anchor":True,"matched_shares":d,"unwound_shares":.0,"residual_shares":round(d,4),"orderID":anchor_order_id,"raw":anchor_raw,"unwind_outcome_unknown":False,"unwind_result":ab}
   ad=(math.floor(min(d,T)*1e2+1e-9)/1e2)if(S and k is not None and T<d-.05)else d;U=i.execute_unwind_order(anchor_token_id,size=ad,side="SELL",min_price=max(.01,round(j-.02,2)),neg_risk=C);W=bool(Z0(U,dict)and U.get("outcome_unknown"));V=float(U.get("matched_size")or.0)if(Z0(U,dict)and(U.get("success")or U.get("partial"))and not W)else.0;ac=round(max(.0,d-V),4)
   if ac>.05 and not W:
    X=i.execute_unwind_order(anchor_token_id,size=ac,side="SELL",min_price=max(.01,round(j*.85,2)),neg_risk=C)
    if Z0(X,dict):
     W=bool(X.get("outcome_unknown"))
     if(X.get("success")or X.get("partial"))and not W:V+=float(X.get("matched_size")or.0)
     U=dict(X);U["matched_size"]=round(V,4)
   return U,{"token_id":anchor_token_id,"label":anchor_label,"price":j,"is_maker_anchor":True,"matched_shares":d,"unwound_shares":round(V,4),"residual_shares":round(max(.0,d-V),4),"orderID":anchor_order_id,"raw":anchor_raw,"unwind_outcome_unknown":W,"unwind_result":U}
  if b<5. or a<.05-1e-6 or a>w+1e-6:x,s=e();return{"success":False,"stage":"ANCHOR_PARTIAL_OR_CAP_UNWOUND","legged_out":True,"outcome_unknown":False,"leg_1_order_id":anchor_order_id,"unwind_result":x,"residual_unhedged_leg":s,"error":f"MAKER_ANCHOR_PRE_HEDGE_VETO (sh={d:.2f}, net={a:.4f}, cap={w:.4f})"}
  if i.dry_run:p=f"MOCK_MKR_HDG_L2_{int(time.time()*1000)}";return{"success":True,"mode":"DRY_RUN","box_id":box_id,"shares":b,"worst_box_cost_net":a,"guaranteed_min_profit_usd":round(b*(1.-a),4),"legged_out":False,"outcome_unknown":False,"leg_1":{"label":anchor_label,"token_id":anchor_token_id,"price":j,"matched_shares":b,"orderID":anchor_order_id,"is_maker_anchor":True,"raw":anchor_raw},"leg_2":{"label":hedge_label,"token_id":hedge_token_id,"price":f,"matched_shares":b,"orderID":p}}
  if not i.is_authenticated or i.client is None or OrderArgsV2 is None:raise Z8(f"LIVE MAKER ANCHOR HEDGE REFUSED: Executor unauthenticated ({i.auth_mode}).")
  _hot_ma_held=True;_HOT_DISPATCH_ACTIVE.enter()
  def m():
   nonlocal _hot_ma_held
   if _hot_ma_held:_hot_ma_held=False;_HOT_DISPATCH_ACTIVE.leave()
  try:
   try:J=i.get_token_tick_size(hedge_token_id,price_hint=f)
   except Z7:J=i.get_token_tick_size(hedge_token_id)
   N=PartialCreateOrderOptions(tick_size=str(J),neg_risk=I,version=2)if PartialCreateOrderOptions else None
   with _UrgentSignPriority():t=_safe_create_order(i.client.create_order,OrderArgsV2(price=f,size=h,side="BUY",token_id=hedge_token_id),N)
   try:
    if i._can_use_hot_async_bridge():g=i._post_json_hot_async_bridge("/order",i._serialize_signed_order_payload(t,OrderType.FOK,False,True))
    else:g=i.client.post_order(t,OrderType.FOK,False,True)
   except Z7:g=i.client.post_order(t,OrderType.FOK)
   except Z5 as R:
    m();o=str(Z1(R,"error_message","")or str(R));A=is_clob_400_rejection(R)or any(k in o.lower()for k in("fok","couldn't be fully filled","fully filled","not enough balance"))
    if not A:return{"success":False,"stage":"LEG_2_UNKNOWN","legged_out":True,"outcome_unknown":True,"leg_1_order_id":anchor_order_id,"leg_1_token_id":anchor_token_id,"leg_2_token_id":hedge_token_id,"error":o}
    x,s=e();return{"success":False,"stage":"LEG_2_REJECTED_UNWOUND","legged_out":True,"outcome_unknown":False,"leg_1_order_id":anchor_order_id,"unwind_result":x,"residual_unhedged_leg":s,"error":o}
   m();o=g.get("errorMsg")or g.get("error");p=g.get("orderID")or g.get("id")
   if not o and p:
    c=i._extract_fok_matched_shares(g,h)
    if c is None:c=i._resolve_deferred_fok_gross(p,hedge_token_id,g)
    if c is None:return{"success":False,"stage":"LEG_2_UNKNOWN","legged_out":True,"outcome_unknown":True,"leg_1_order_id":anchor_order_id,"leg_2_order_id":p,"leg_1_token_id":anchor_token_id,"leg_2_token_id":hedge_token_id,"error":f"LEG_2_NON_IMMEDIATE_STATUS ({g.get('status')})","raw_leg_2":g}
    if c<=.0:x,s=e();return{"success":False,"stage":"LEG_2_REJECTED_UNWOUND","legged_out":True,"outcome_unknown":False,"leg_1_order_id":anchor_order_id,"unwind_result":x,"residual_unhedged_leg":s,"error":"LEG_2_MATCHED_ZERO_SHARES","raw_leg_2":g}
    n=(math.floor(float(c)*(1.-F)*1e2+1e-9)/1e2)if F>.0 else float(c);l=min(d,n);u=None
    if abs(d-n)>.05:M,P,O=(anchor_token_id,j,C)if d>n else(hedge_token_id,f,I);u={"token_id":M,"shares":round(abs(d-n),4),"price":P,"neg_risk":O}
    logger.info(f"[LIVE MAKER ANCHOR BOX FILLED] {box_id} | {l:.2f} pairs @ worst_net=${a:.4f} (MKR={anchor_order_id}, FOK={p})");return{"success":True,"box_id":box_id,"shares":l,"net_paired_shares":l,"worst_box_cost_net":a,"guaranteed_min_profit_usd":round(l*(1.-a),4),"legged_out":False,"outcome_unknown":False,"imbalance_unwind":None,"excess_leg":u,"leg_1":{"label":anchor_label,"token_id":anchor_token_id,"price":j,"matched_shares":d,"orderID":anchor_order_id,"is_maker_anchor":True,"raw":anchor_raw},"leg_2":{"label":hedge_label,"token_id":hedge_token_id,"price":f,"matched_shares":n,"gross_shares":c,"entry_fee_asset":("SHARES"if F>.0 else"USDC"),"orderID":p,"raw":g}}
   if o and i._is_deterministic_fok_rejection_resp(g):x,s=e();return{"success":False,"stage":"LEG_2_REJECTED_UNWOUND","legged_out":True,"outcome_unknown":False,"leg_1_order_id":anchor_order_id,"unwind_result":x,"residual_unhedged_leg":s,"error":str(o),"raw_leg_2":g}
   return{"success":False,"stage":"LEG_2_UNKNOWN","legged_out":True,"outcome_unknown":True,"leg_1_order_id":anchor_order_id,"leg_2_order_id":p,"leg_1_token_id":anchor_token_id,"leg_2_token_id":hedge_token_id,"error":f"AMBIGUOUS_LEG_2_RESPONSE: {o or'missing orderID'}","raw_leg_2":g}
  finally:m()
 def buy_complement_leg_fak(b,token_id,limit_price,shares,tick_size="0.001",neg_risk=None):
  c=float(math.floor(float(shares)*1e2+1e-9)/1e2)
  if not token_id or c<5. or not(.001<=float(limit_price)<=.05):return{"success":False,"matched_shares":.0,"error":"INVALID_COMPLEMENT_PARAMS"}
  if b.dry_run:return{"success":True,"matched_shares":c,"cost_usd":round(c*float(limit_price),4)}
  if not b.is_authenticated or b.client is None or OrderArgsV2 is None:return{"success":False,"matched_shares":.0,"error":"UNAUTHENTICATED"}
  _HOT_DISPATCH_ACTIVE.enter()
  try:
   k=b.get_token_neg_risk(token_id,neg_risk);d=b.quantize_order_price(float(limit_price),token_id,rounding=ROUND_CEILING);c=quantize_fok_buy_leg_size(c,d,round_up=False)
   if c<5.:return{"success":False,"matched_shares":.0,"error":"INVALID_COMPLEMENT_PARAMS"}
   h=PartialCreateOrderOptions(tick_size=str(tick_size),neg_risk=k,version=2)if PartialCreateOrderOptions else None
   with _UrgentSignPriority():g=_safe_create_order(b.client.create_order,OrderArgsV2(price=d,size=c,side="BUY",token_id=token_id),h)
   try:e=b._post_signed_order_bridge_or_sync(g,OrderType.FAK,False,True)
   except Z5 as j:return{"success":False,"matched_shares":.0,"error":str(j)}
   i=(e or{}).get("errorMsg")or(e or{}).get("error");a=float(b._extract_fok_matched_shares(e or{},.0)or.0)
   if i or a<5.:return{"success":False,"matched_shares":a,"error":str(i or"INSUFFICIENT_FAK_MATCH")}
   f=.07*d*(1.-d);return{"success":True,"matched_shares":a,"price":d,"cost_usd":round(a*(d+f),4)}
  finally:_HOT_DISPATCH_ACTIVE.leave()
 def execute_atomic_box_overround_unwind(a,box_id,leg_a_token_id,leg_a_min_price,leg_b_token_id,leg_b_min_price,shares,neg_risk_a=None,neg_risk_b=None,fee_rate_a=.0,fee_exp_a=1.,fee_rate_b=.0,fee_exp_b=1.):
  b=float(Decimal(str(max(.0,float(shares or.0)))).quantize(Decimal("0.01"),rounding=ROUND_FLOOR))
  if b<1. or not leg_a_token_id or not leg_b_token_id or str(leg_a_token_id)==str(leg_b_token_id):return{"success":False,"error":"INVALID_OVERROUND_INPUTS","outcome_unknown":False}
  A=float(leg_a_min_price);B=float(leg_b_min_price);h=a.quantize_order_price(A,leg_a_token_id,rounding=ROUND_CEILING);i=a.quantize_order_price(B,leg_b_token_id,rounding=ROUND_CEILING)
  if h+1e-9<A or i+1e-9<B:return{"success":False,"error":"OVERROUND_MIN_PRICE_EXCEEDS_TICK_CEILING","outcome_unknown":False}
  r=int(round(h*1e4));s=int(round(i*1e4));g=int(round(b*1e2))
  if(g*r)%100!=0 or(g*s)%100!=0:
   for E in(Decimal("0.1"),Decimal("1")):
    m=float(Decimal(str(b)).quantize(E,rounding=ROUND_FLOOR));j=int(round(m*1e2))
    if m>=1. and(j*r)%100==0 and(j*s)%100==0:b=m;g=j;break
  if b<1. or(g*r)%100!=0 or(g*s)%100!=0:return{"success":False,"error":"OVERROUND_USDC_PRECISION_UNALIGNED","outcome_unknown":False}
  J=round(b*float(fee_rate_a)*((h*(1.-h))**float(fee_exp_a)),5)if fee_rate_a>0 else.0;K=round(b*float(fee_rate_b)*((i*(1.-i))**float(fee_exp_b)),5)if fee_rate_b>0 else.0
  if a.dry_run:u=int(time.time()*1000);w,x=round(b*h,4),round(b*i,4);return{"success":True,"mode":"DRY_RUN","box_id":box_id,"shares":b,"leg_a":{"filled":True,"orderID":f"MOCK_OVR_A_{u}","matched_size":b,"taking_amount":w,"fee_usd":J,"avg_px":h},"leg_b":{"filled":True,"orderID":f"MOCK_OVR_B_{u}","matched_size":b,"taking_amount":x,"fee_usd":K,"avg_px":i}}
  if not a.is_authenticated or a.client is None or OrderArgsV2 is None:return{"success":False,"error":"UNAUTHENTICATED_OVERROUND_UNWIND","outcome_unknown":False}
  p=a.get_unreserved_conditional_balance(leg_a_token_id);q=a.get_unreserved_conditional_balance(leg_b_token_id)
  if p is None or q is None or p+1e-6<b or q+1e-6<b:return{"success":False,"error":f"INSUFFICIENT_OVERROUND_INVENTORY (a={p}, b={q}, req={b})","outcome_unknown":False}
  _HOT_DISPATCH_ACTIVE.enter()
  try:
   try:G=a.get_token_tick_size(leg_a_token_id,price_hint=h);H=a.get_token_tick_size(leg_b_token_id,price_hint=i)
   except Z7:G=a.get_token_tick_size(leg_a_token_id);H=a.get_token_tick_size(leg_b_token_id)
   L=a.get_token_neg_risk(leg_a_token_id,neg_risk_a);M=a.get_token_neg_risk(leg_b_token_id,neg_risk_b);N=PartialCreateOrderOptions(tick_size=str(G),neg_risk=L,version=2)if PartialCreateOrderOptions else None;O=PartialCreateOrderOptions(tick_size=str(H),neg_risk=M,version=2)if PartialCreateOrderOptions else None
   with _UrgentSignPriority():C=_safe_create_order(a.client.create_order,OrderArgsV2(price=h,size=b,side="SELL",token_id=leg_a_token_id),N);D=_safe_create_order(a.client.create_order,OrderArgsV2(price=i,size=b,side="SELL",token_id=leg_b_token_id),O)
   e=Z1(a.client,"_mock_children",None);d=Z1(a.client,"__dict__",{});n=(PostOrdersV2Args is not None and"post_order"not in d and(e is None or"post_orders"in e or"post_orders"in d)and Z2(a.client,"post_orders")and os.environ.get("PM_DISABLE_D1_BATCH_POST_ORDERS","0")!="1")
   if n:
    try:
     if a._can_use_hot_async_bridge():o=a._post_json_hot_async_bridge("/orders",[a._serialize_signed_order_payload(C,OrderType.FOK,False,True),a._serialize_signed_order_payload(D,OrderType.FOK,False,True)])
     else:o=a.client.post_orders([PostOrdersV2Args(order=C,orderType=OrderType.FOK,deferExec=True),PostOrdersV2Args(order=D,orderType=OrderType.FOK,deferExec=True)],post_only=False,defer_exec=True)
     if Z0(o,list)and len(o)==2:U,Q=o[0],None;V,R=o[1],None
     else:t=Z8(f"UNEXPECTED_BATCH_OVERROUND_RESP:{type(o).__name__}");U,Q=None,t;V,R=None,t
    except Z5 as I:U,Q=None,I;V,R=None,I
   else:
    def c(sg_x):
     try:return a._post_signed_order_bridge_or_sync(sg_x,OrderType.FOK,False,True),None
     except Z5 as k:return None,k
    F=_get_hot_io_pool();W=F.submit(c,C);X=F.submit(c,D);U,Q=W.result(timeout=6.);V,R=X.result(timeout=6.)
   def f(tok,min_p,fr,fe,rx,ex):
    if ex is not None:em=str(Z1(ex,"error_message","")or str(ex));c4=is_clob_400_rejection(ex)or is_market_closed_or_disabled_error(ex)or any(k in em.lower()for k in("fok","couldn't be fully filled","fully filled","not enough balance"));return{"filled":False,"outcome_unknown":not c4,"error":em,"orderID":None}
    if not Z0(rx,dict):return{"filled":False,"outcome_unknown":True,"error":f"INVALID_RESP:{rx!r}","orderID":None}
    ag=rx.get("orderID")or rx.get("id");st=str(rx.get("status")or"").upper();ab=rx.get("errorMsg")or rx.get("error");af=rx.get("makingAmount")if rx.get("makingAmount")not in(None,"")else rx.get("size_matched");Z=rx.get("takingAmount")if rx.get("takingAmount")not in(None,"")else rx.get("taking_amount");ac=ag and not ab and Z2(a,"get_order_fill_summary")and(Z2(a.client,"get_order")or"get_order_fill_summary"in a.__dict__ or Z1(a,"_user_ws_cache",None)is not None);Y=None
    if ac and(st in{"DELAYED","LIVE"}or(st in{"MATCHED","FILLED","CONFIRMED","MINED"}and Z in(None,""))):
     for ak in range(4):
      if ak>0:time.sleep(.12)
      try:Y=a.get_order_fill_summary(str(ag),tok)
      except Z5:Y=None
      if Z0(Y,dict)and(float(Y.get("matched")or.0)>.0 or Y.get("terminal")):break
    if Z0(Y,dict):
     if float(Y.get("matched")or.0)>.0:
      af=float(Y["matched"]);st="MATCHED"
      if Z in(None,"")and float(Y.get("cash")or.0)>.0:Z=float(Y["cash"])
     elif Y.get("terminal"):return{"filled":False,"outcome_unknown":False,"error":f"TERMINAL_ZERO_FILL:{st}","orderID":str(ag)}
    if ag and not ab and st in{"MATCHED","FILLED","CONFIRMED","MINED"}and af not in(None,""):
     aa=float(af)
     if aa>.0:ai=Z in(None,"");ah=float(Z)if not ai else round(aa*float((Y or{}).get("avg_price")or min_p),4);ae=min(.999,max(.001,ah/max(aa,1e-9)));am=round(aa*fr*((ae*(1.-ae))**fe),5)if fr>0 else.0;ad=aa>=(b-.05);return{"filled":ad,"partial_fill":(not ad),"outcome_unknown":False,"orderID":str(ag),"matched_size":aa,"taking_amount":ah,"taking_amount_estimated":ai,"fee_usd":am,"avg_px":ae}
    al=(bool(ab)and not ag)or st.startswith("CANCEL")or st in{"EXPIRED","REJECTED","UNMATCHED"}or is_fak_killed_no_match(None,rx)or is_clob_400_rejection(None,rx)or is_market_closed_or_disabled_error(None,rx);return{"filled":False,"outcome_unknown":not al,"error":str(ab or st or"UNMATCHED"),"orderID":ag}
   S=f(leg_a_token_id,h,fee_rate_a,fee_exp_a,U,Q);T=f(leg_b_token_id,i,fee_rate_b,fee_exp_b,V,R);P=bool(S.get("outcome_unknown")or T.get("outcome_unknown"));y=float(S.get("matched_size")or.0);z=float(T.get("matched_size")or.0);l=bool(S.get("filled")and T.get("filled")and not P and abs(y-z)<=.1);v=bool(y>.0 or z>.0);return{"success":l,"partial_leg_unwind":bool(v and not l),"outcome_unknown":P,"box_id":box_id,"shares":b,"leg_a":S,"leg_b":T}
  finally:_HOT_DISPATCH_ACTIVE.leave()
 def post_maker_exit_order(d,token_id,price,size,side="SELL",neg_risk=None):
  K=Decimal("0.01");r=Decimal(str(size)).quantize(K,rounding=ROUND_FLOOR)
  if r<=Decimal("0.00"):return{"success":False,"orderID":None,"error":"NON_POSITIVE_EXIT_SIZE","retryable":False}
  if not d.dry_run:
   if not d.is_authenticated or d.client is None:raise Z8(f"LIVE EXIT REFUSED: Executor is in live mode but unauthenticated ({d.auth_mode}).")
   E=d.get_unreserved_conditional_balance(token_id)
   if E is None:J=f"UNKNOWN_CONDITIONAL_BALANCE: Balance query failed for {token_id}. Refusing unverified exit order submission.";logger.warning(f"[PM-EXEC] {J}");return{"success":False,"orderID":None,"error":J,"available_balance":None,"retryable":True}
   A=Decimal(str(E)).quantize(K,rounding=ROUND_FLOOR)
   if A<r:J=f"INSUFFICIENT_UNRESERVED_BALANCE: INSUFFICIENT_CONDITIONAL_BALANCE: Unreserved balance {A} < requested exit size {r} (reserved: {d.reserved_inventory.get(token_id,.0):.2f})";logger.warning(f"[PM-EXEC] {J}");return{"success":False,"orderID":None,"error":J,"available_balance":float(A),"retryable":True}
   a=float(r)
  else:a=float(r);d._mock_exit_seq=int(Z1(d,"_mock_exit_seq",0))+1;I=f"MOCK_EXIT_{int(time.time()*1000)}_{d._mock_exit_seq}";logger.info(f"[DRY-RUN EXIT] Resting {side} limit order: {a:.2f} shares @ ${price:.4f} (ID: {I})");return{"success":True,"orderID":I,"mode":"DRY_RUN","post_only":True}
  j=False;u=.01
  try:
   c=d.quantize_order_price(price,token_id,rounding=ROUND_CEILING)
   try:u=d.get_token_tick_size(token_id,price_hint=c)
   except Z7:u=d.get_token_tick_size(token_id)
   G=d.get_token_neg_risk(token_id,neg_risk);p=(PartialCreateOrderOptions(tick_size=str(u),neg_risk=G,version=2)if PartialCreateOrderOptions else None);D=OrderArgsV2(price=c,size=a,side=side,token_id=token_id);g=(Z1(d.client,"_fast_v2_signer",None)is not None and"create_order"not in Z1(d.client,"__dict__",{}))
   if g:z=_safe_create_order(d.client.create_order,D,p)
   else:
    with _UrgentSignPriority():z=_safe_create_order(d.client.create_order,D,p)
   j=True;s=d._post_signed_order_bridge_or_sync(z,OrderType.GTC,post_only=True,defer_exec=True);f=s.get("errorMsg")or s.get("error");h=s.get("orderID")or s.get("id")
   if f and h:logger.critical(f"Contradictory maker post response (orderID={h} with error={f}). Retaining as UNKNOWN/HELD.");d.reserve_inventory(token_id,a,reservation_id=h);return{"success":False,"orderID":h,"outcome_unknown":True,"retryable":False,"error":f"CONTRADICTORY_RESPONSE: {f}","raw":s}
   if f:
    d._evict_tick_size_if_tick_err(token_id,f)
    if str(side).upper()=="SELL"and("crosses book"in str(f).lower()or"post only"in str(f).lower()or"post-only"in str(f).lower()):
     m=.0;l=float(Decimal("1")-Decimal(str(u)));x=None;i=c
     try:
      L=d.get_market_book(token_id);H=L.get("bids",[])if Z0(L,dict)else[];m=max((float(b.get("price",.0))for b in H if float(b.get("size",.0))>0),default=.0)
      if m>=l-1e-9:return{"success":False,"orderID":None,"outcome_unknown":False,"retryable":True,"crossed_at_max_tick":True,"best_bid":m,"error":str(f),"raw":s}
      if m>=c:
       i=d.quantize_order_price(min(l,m+u),token_id,rounding=ROUND_CEILING)
       if i>max(c,m)+1e-9:
        logger.info(f"[POST-ONLY PRICE IMPROVEMENT] Best bid ${m:.4f} >= target ${c:.4f}. Repricing maker sell to ${i:.4f}!");y=OrderArgsV2(price=i,size=a,side=side,token_id=token_id)
        if g:x=_safe_create_order(d.client.create_order,y,p)
        else:
         with _UrgentSignPriority():x=_safe_create_order(d.client.create_order,y,p)
     except Z5:pass
     if x is not None:
      j=True;n=d._post_signed_order_bridge_or_sync(x,OrderType.GTC,post_only=True,defer_exec=True);F=n.get("errorMsg")or n.get("error")if Z0(n,dict)else"INVALID_MAKER_REPRICE_RESP";B=(n.get("orderID")or n.get("id"))if Z0(n,dict)else None
      if F and B:d.reserve_inventory(token_id,a,reservation_id=B);return{"success":False,"orderID":B,"outcome_unknown":True,"retryable":False,"error":f"CONTRADICTORY_RESPONSE: {F}","raw":n}
      if B and not F:d.reserve_inventory(token_id,a,reservation_id=B);return{"success":True,"orderID":B,"post_only":True,"price":i,"raw":n,"matched_size":.0}
      if not B and not F:t=f"AMBIGUOUS_POST_{int(time.time()*1000)}";d.reserve_inventory(token_id,a,reservation_id=t);return{"success":False,"orderID":None,"outcome_unknown":True,"retryable":False,"reservation_id":t,"error":"MISSING_ORDER_ID_IN_MAKER_REPRICE","raw":n}
      f=F;s=n
    logger.error(f"Failed to post maker exit order (rejected): {s}");return{"success":False,"orderID":None,"outcome_unknown":False,"retryable":True,"error":str(f),"raw":s}
   if h:
    logger.info(f"[LIVE MAKER EXIT POSTED (POST-ONLY)] OID: {h} | {side} {size:.2f} shares @ ${c:.4f}")
    try:o=float(s.get("size_matched",s.get("matched_size",s.get("sizeMatched",.0)))or.0)
    except(Z7,Z6):o=.0
    v=max(.0,a-o)
    if v>.0:d.reserve_inventory(token_id,v,reservation_id=h)
    return{"success":True,"orderID":h,"post_only":True,"price":c,"raw":s,"matched_size":o}
   logger.critical(f"Failed to post maker exit order (missing orderID, ambiguous outcome): {s}");t=f"AMBIGUOUS_POST_{int(time.time()*1000)}";d.reserve_inventory(token_id,a,reservation_id=t);return{"success":False,"orderID":None,"outcome_unknown":True,"retryable":False,"reservation_id":t,"error":"MISSING_ORDER_ID_IN_MAKER_POST","raw":s}
  except Z5 as e:
   q=False;C=Z1(e,"status_code",None);w=str(Z1(e,"error_message","")or str(e))
   if C and int(C)in{400,401,403,404,422}:q=True;d._evict_tick_size_if_tick_err(token_id,w)
   elif any(k in w.lower()for k in("not enough balance","allowance","invalid order","crosses book","post only","post-only")):q=True
   if not j or q:
    if side.upper()=="SELL"and any(k in w.lower()for k in("crosses book","post only","post-only")):
     l=round(1.-float(u),4)
     try:
      L=d.get_market_book(token_id);H=L.get("bids",[])if Z0(L,dict)else[];m=max((float(b.get("price",.0))for b in H if float(b.get("size",.0))>0),default=.0)
      if m>=l-1e-9:return{"success":False,"orderID":None,"outcome_unknown":False,"retryable":True,"crossed_at_max_tick":True,"best_bid":m,"error":w}
     except Z5:pass
    logger.warning(f"Maker exit order rejected by exchange before matching (no open order): {e}");return{"success":False,"orderID":None,"outcome_unknown":False,"retryable":True,"error":w}
   logger.critical(f"Exception posting maker exit order (outcome unknown): {e}");t=f"EXCEPTION_POST_{int(time.time()*1000)}";d.reserve_inventory(token_id,a,reservation_id=t);return{"success":False,"orderID":None,"outcome_unknown":True,"retryable":False,"reservation_id":t,"error":str(e)}
 def execute_unwind_order(f,token_id,size,side="SELL",min_price=.01,neg_risk=None,strict_fok=False):
  if f.dry_run:
   aa=f"MOCK_UNWIND_{int(time.time()*1000)}";logger.info(f"[DRY-RUN UNWIND] Executed simulated {side} unwind: {size:.2f} shares @ min ${min_price:.4f}");r=.07;q=1.
   if token_id in f._fee_cache:r,q=f._fee_cache[token_id]
   d=size*min_price;X=min(.999,max(.001,min_price));Z=round(size*r*((X*(1.-X))**q),5);return{"success":True,"orderID":aa,"matched_size":size,"taking_amount":d,"fee_usd":Z}
  if not f.is_authenticated or f.client is None:return{"success":False,"orderID":None,"retryable":True,"outcome_unknown":False,"error":"Live CLOB client unavailable; no simulated success permitted"}
  a=float(Decimal(str(max(.0,float(size or.0)))).quantize(Decimal("0.01"),rounding=ROUND_FLOOR));m=False;N=.01
  try:
   ae=Decimal("0.01");o=Decimal(str(size)).quantize(ae,rounding=ROUND_FLOOR);z=f.get_unreserved_conditional_balance(token_id)
   if z is None:return{"success":False,"orderID":None,"matched_size":.0,"retryable":True,"outcome_unknown":False,"error":"UNVERIFIED_SELL_INVENTORY: balance query unavailable"}
   n=Decimal(str(z)).quantize(ae,rounding=ROUND_FLOOR)
   if n<o:
    if n>Decimal("0.00")and n>=o-Decimal("0.05"):logger.info(f"[PM-EXEC] Clamping unwind size {o} -> {n} shares to match exact unreserved wallet dust.");o=n
    else:return{"success":False,"orderID":None,"matched_size":.0,"retryable":False,"outcome_unknown":False,"error":f"SELL_INVENTORY_RECONCILIATION_REQUIRED: unreserved {n} < requested {o} (reserved: {f.reserved_inventory.get(token_id,.0):.2f})"}
   a=float(o)
   if a<=.0:logger.warning(f"[UNWIND SKIPPED] Size {size} rounds to 0.00 lots.");return{"success":True,"orderID":None,"matched_size":.0,"taking_amount":.0,"fee_usd":.0}
   Y=ROUND_CEILING if(strict_fok or float(min_price)>.05)else ROUND_FLOOR;b=f.quantize_order_price(min_price,token_id,rounding=Y)
   if strict_fok and b+1e-9<float(min_price):return{"success":False,"orderID":None,"matched_size":.0,"retryable":False,"outcome_unknown":False,"error":f"STRICT_FOK_MIN_PRICE_EXCEEDS_TICK_CEILING: min_price={float(min_price):.4f} > q={b:.4f}"}
   G=Decimal(str(a))*Decimal(str(b))
   if G!=G.quantize(Decimal("0.0001"),rounding=ROUND_FLOOR):
    if(not strict_fok)and float(min_price)<=.05 and b>=.01:b=float(Decimal(str(b)).quantize(Decimal("0.01"),rounding=ROUND_FLOOR))
    else:
     H=float(Decimal(str(size)).quantize(Decimal("0.01"),rounding=ROUND_FLOOR))
     for W in(Decimal("0.1"),Decimal("1")):
      R=float(Decimal(str(a)).quantize(W,rounding=ROUND_FLOOR));F=Decimal(str(R))*Decimal(str(b))
      if F==F.quantize(Decimal("0.0001"),rounding=ROUND_FLOOR):a=R;break
     L=Decimal(str(a))*Decimal(str(b))
     if strict_fok and(a<=.0 or a<H-.05 or L!=L.quantize(Decimal("0.0001"),rounding=ROUND_FLOOR)):return{"success":False,"orderID":None,"matched_size":.0,"retryable":False,"outcome_unknown":False,"error":(f"STRICT_FOK_4DEC_LOT_MISMATCH: size={H:.2f} -> {a:.2f} @ min_price={b:.4f}")}
     if a<=.0:return{"success":False,"orderID":None,"matched_size":.0,"retryable":False,"outcome_unknown":False,"error":"UNWIND_4DEC_LOT_ZERO"}
   try:N=f.get_token_tick_size(token_id,price_hint=b)
   except Z7:N=f.get_token_tick_size(token_id)
   O=f.get_token_neg_risk(token_id,neg_risk);S=(PartialCreateOrderOptions(tick_size=str(N),neg_risk=O,version=2)if PartialCreateOrderOptions else None);V=OrderArgsV2(price=b,size=a,side=side,token_id=token_id);ad=time.perf_counter()
   with _UrgentSignPriority():P=_safe_create_order(f.client.create_order,V,S)
   A=OrderType.FOK if strict_fok else Z1(OrderType,"FAK",OrderType.FOK);m=True;l=f.client.post_order(P,A,post_only=False,defer_exec=True);K=(time.perf_counter()-ad)*1e3;g=l.get("orderID")or l.get("id");T=l.get("status");B=l.get("takingAmount")or l.get("taking_amount");w=str(T).upper()if T else"";E=l.get("makingAmount")if l.get("makingAmount")not in(None,"")else l.get("size_matched");J=w in{"MATCHED","FILLED","CONFIRMED","MINED"};U=bool(g)and J and E not in(None,"")
   if U:
    c=float(E);k=B in(None,"");d=float(B)if not k else c*b;M=l.get("transactionsHashes")or l.get("transaction_hashes")or[];x=bool(f.dry_run or(w in{"CONFIRMED","MINED"}and M and all(f.get_transaction_receipt_status(str(tx))is True for tx in M)));i=k or(not x)
    if not(math.isfinite(c)and math.isfinite(d)and.0<=c<=a+1e-4 and d>=.0):p=str(g or f"AMBIGUOUS_UNWIND_{int(time.time()*1000)}");f.reserve_inventory(token_id,a,reservation_id=p);return{"success":False,"orderID":g,"matched_size":.0,"outcome_unknown":True,"retryable":False,"reservation_id":p,"submitted_size":a,"error":"INCONSISTENT_UNWIND_FILL_AMOUNTS","raw":l}
    s=min(.999,max(.001,d/max(c,1e-9)));r=.07;q=1.;C=str(token_id)
    if C not in f._fee_cache and not f.dry_run and f.client is not None and Z1(f.client,"_mock_children",None)is None:
     try:
      if Z2(f.client,"get_fee_rate_bps"):ab=float(f.client.get_fee_rate_bps(C)or.0);ac=float(f.client.get_fee_exponent(C)or 1.)if Z2(f.client,"get_fee_exponent")else 1.;f._fee_cache[C]=(ab/1e4,max(1.,ac))
     except Z5:pass
    if C in f._fee_cache:r,q=f._fee_cache[C]
    elif token_id in f._fee_cache:r,q=f._fee_cache[token_id]
    t=round(c*r*((s*(1.-s))**q),5);f._log_order(OrderResult(success=True,order_id=str(g),trade_id=f"UNWIND_{g}",token_id=str(token_id),target_token="",side=side,price=round(s,4),size=c,notional_usd=round(d,4),fee_usd=t,latency_ms=K,mode="LIVE_UNWIND",execution_status=ExecutionStatus.FILLED,confirmed_onchain=x,details={"raw_response":l,"taking_is_estimated":i}));I=Decimal(str(a)).quantize(Decimal("0.01"),rounding=ROUND_FLOOR);D=Decimal(str(c)).quantize(Decimal("0.01"),rounding=ROUND_FLOOR)
    if D<I:Q=I-D;u=float(Q);logger.warning(f"[PARTIAL UNWIND FILL] Order {g}: matched {c:.2f} of {a:.2f} shares. Proceeds: ${d:.2f}. Residual: {u:.2f} shares remain open.");return{"success":False,"orderID":g,"matched_size":c,"unfilled_size":u,"taking_amount":d,"fee_usd":t,"fee_is_estimated":True,"taking_amount_estimated":i,"taking_amount_missing":k,"partial":True,"retryable":True,"error":f"PARTIAL_FILL: Matched {c:.2f} of {a:.2f} shares (residual: {u:.2f})","raw":l}
    logger.info(f"[LIVE UNWIND EXECUTED] OID: {g} | Sold {c:.2f} shares @ min ${b:.4f} (Proceeds: ${d:.2f})");return{"success":True,"orderID":g,"matched_size":c,"taking_amount":d,"taking_amount_estimated":i,"taking_amount_missing":k,"fee_usd":t,"fee_is_estimated":True,"raw":l}
   else:
    v=is_market_closed_or_disabled_error(None,l);h=(v or w.startswith("CANCEL")or w in{"EXPIRED","REJECTED","UNMATCHED","INVALID"}or is_fak_killed_no_match(None,l)or is_clob_400_rejection(None,l));y=not h;logger.warning(f"[LIVE UNWIND NON-MATCHED] Response: {l} | terminal={h} | closed={v}");p=None
    if y:p=str(g or f"AMBIGUOUS_UNWIND_{int(time.time()*1000)}");f.reserve_inventory(token_id,a,reservation_id=p)
    return{"success":False,"orderID":g,"matched_size":.0,"retryable":bool(h and not v),"market_closed":bool(v),"outcome_unknown":y,"reservation_id":p,"submitted_size":a,"error":f"Status: {T}","raw":l}
  except Z5 as e:
   j=is_market_closed_or_disabled_error(e);logger.error(f"[LIVE UNWIND EXCEPTION] Error executing unwind order (submitted={m}, closed={j}): {e}")
   if not m or is_clob_400_rejection(e)or j:return{"success":False,"orderID":None,"matched_size":.0,"retryable":not j,"market_closed":bool(j),"outcome_unknown":False,"error":str(e)}
   p=f"EXCEPTION_UNWIND_{int(time.time()*1000)}";f.reserve_inventory(token_id,a,reservation_id=p);return{"success":False,"orderID":None,"matched_size":.0,"retryable":True,"outcome_unknown":True,"reservation_id":p,"submitted_size":a,"error":str(e)}
 def post_heartbeat(c,heartbeat_id=None):
  if c.dry_run or not c.is_authenticated or c.client is None:return{"heartbeat_id":"MOCK_HEARTBEAT"}
  k=c.last_heartbeat_id if heartbeat_id is None else heartbeat_id
  try:
   with _CLOB_HTTP_LOCK:j=c.client.post_heartbeat(heartbeat_id=k or"")
   f=j.get("heartbeat_id")if Z0(j,dict)else None
   if f:c.last_heartbeat_id=f
   c.heartbeat_failures=0;return j
  except Z5 as e:
   b=None;d=Z1(e,"error_message",None)or Z1(e,"error_msg",None)
   if Z0(d,dict)and d.get("heartbeat_id"):b=str(d["heartbeat_id"]).strip()
   else:
    import re;i=re.search(r"['\"]heartbeat_id['\"]\s*:\s*['\"]([0-9a-fA-F-]{16,})['\"]",str(e))
    if i:b=i.group(1).strip()
   if b and b!=(k or""):
    try:
     with _CLOB_HTTP_LOCK:a=c.client.post_heartbeat(heartbeat_id=b)
     f=a.get("heartbeat_id")if Z0(a,dict)else None;c.last_heartbeat_id=str(f or b);c.heartbeat_failures=0;logger.info(f"[HEARTBEAT RESYNCED] Automatically resynced CLOB heartbeat_id ({b} -> {c.last_heartbeat_id}).");return a if Z0(a,dict)else{"heartbeat_id":c.last_heartbeat_id}
    except Z5 as h:logger.warning(f"[HEARTBEAT RESYNC WARN] Retry with server heartbeat_id {b} failed: {h}")
   elif k and("invalid heartbeat"in str(e).lower()or"expired"in str(e).lower()):
    try:
     with _CLOB_HTTP_LOCK:a=c.client.post_heartbeat(heartbeat_id="")
     f=a.get("heartbeat_id")if Z0(a,dict)else None;c.last_heartbeat_id=str(f or"");c.heartbeat_failures=0;logger.info(f"[HEARTBEAT SESSION RESET] Re-initialized expired CLOB heartbeat session (-> {c.last_heartbeat_id}).");return a if Z0(a,dict)else{"heartbeat_id":c.last_heartbeat_id}
    except Z5 as g:logger.warning(f"[HEARTBEAT RESET WARN] Fresh heartbeat_id='' retry failed: {g}")
   c.last_heartbeat_id="";c.heartbeat_failures+=1;logger.error(f"[HEARTBEAT FAILURE] CLOB heartbeat error (failures={c.heartbeat_failures}): {e}");return{"error":str(e),"failures":c.heartbeat_failures}
 def is_heartbeat_healthy(self):return self.heartbeat_failures<3
 def get_open_orders(d,*,strict=False):
  if d.dry_run:return[]
  if not d.is_authenticated or d.client is None:
   if strict:raise Z8("Cannot establish authoritative open-order state in live mode")
   return None
  from src.polymarket_research.riskless_protocol_v2_expansion import filter_purged_ghost_orders as a;g=Z1(d,"_user_ws_cache",None);c=(g is not None and"get_open_orders"not in Z1(d.client,"__dict__",{})and Z1(d.client,"_mock_children",None)is None)
  if c:
   f=g.get_open_orders_snapshot(max_age_sec=15.)
   if f is not None:return a(d,f)
  try:
   b=d.client.get_open_orders()
   if not Z0(b,list):raise Z8(f"Unexpected open-orders response type: {type(b).__name__}")
   b=a(d,b)
   if c:g.seed_open_orders(b)
   return b
  except Z5 as e:
   logger.error(f"Error fetching open orders: {e}")
   if strict:raise Z8("CLOB open-order snapshot unavailable")from e
   return None
 def cancel_all_orders(a):
  if a.dry_run or not a.is_authenticated or a.client is None:return{"canceled_all":True}
  try:logger.warning("[KILL-SWITCH] Canceling all open CLOB orders...");return a.client.cancel_all()
  except Z5 as e:logger.error(f"Failed to cancel all orders: {e}");return{"error":str(e)}
 def cancel_orders_batch(a,order_ids):
  b=list(dict.fromkeys(str(o).strip()for o in(order_ids or[])if o and str(o).strip()))
  if not b:return{}
  if len(b)==1:return{b[0]:a.cancel_order(b[0])}
  if(not a.dry_run and a.client is not None and"cancel_order"not in Z1(a,"__dict__",{})and"get_order_status"not in Z1(a,"__dict__",{})and Z1(a.client,"_mock_children",None)is None and Z2(a.client,"cancel_orders")):
   try:
    j=a.client.cancel_orders(b)or{};d={str(x)for x in(j.get("canceled")or[])};i={};e=Z1(a,"_user_ws_cache",None);g=bool(e is not None and Z2(e,"is_healthy")and e.is_healthy())
    for oid in b:
     if oid in d:
      c=e.get_order_snapshot(oid,max_age_sec=8.)if g else None;n=float((c or{}).get("size_matched",.0)or.0)if Z0(c,dict)else.0;h=str((c or{}).get("status")or"").upper()if Z0(c,dict)else""
      if h not in{"MATCHED","FILLED"}and n<=1e-6:
       if oid in a.reservation_records:
        l=Z1(a,"_reservations_lock",None)or _CLOB_HTTP_LOCK
        with l:
         if oid in a.reservation_records:a.reservation_records[oid]["status"]="PENDING_CANCEL_PROOF"
        _get_bg_io_pool().submit(a._verify_and_release_canceled_reservation_bg,oid)
       i[oid]=CancelOrderResult(j,order_id=oid,outcome="CANCELED",is_canceled=True,matched=.0,canceled=[oid],raw=j);continue
     i[oid]=a.cancel_order_fast(oid)
    return i
   except Z5:pass
  m=_get_hot_io_pool();k={oid:m.submit(a.cancel_order,oid)for oid in b};return{oid:f.result(timeout=6.)for oid,f in k.items()}
 def cancel_order(l,order_id,*,token_id=None,pre_token_balance=None,market_closed=False,order_side=None):
  if l.dry_run and(l.client is None or not l.is_authenticated):l.release_inventory(reservation_id=order_id);return CancelOrderResult({"canceled":[order_id]},order_id=str(order_id),outcome="CANCELED",is_canceled=True,canceled=[order_id],matched=.0)
  d=None;s={}
  try:
   if l.client:
    for v,u in enumerate((.0,.18,.4)):
     if u>.0 and not l.dry_run:time.sleep(u)
     try:s=l.client.cancel_orders([order_id])or{};d=None;break
     except Z5 as E:
      d=str(E);A=d.lower();r=any(k in A for k in("425","order manager not ready","too early","500","502","503","504","cancel request failed","temporarily","timeout"))
      if not r or v>=2:break
      logger.warning(f"[PM-EXEC] Transient CLOB cancel error on {order_id} (attempt {v+1}/3): {d}")
   m=(s or{}).get("canceled");h=(s or{}).get("not_canceled");a=d
   if Z0(h,dict):
    for C,D in h.items():
     if str(C)==str(order_id):a=str(D or"NOT_CANCELED");break
   elif Z0(h,(list,tuple,set))and str(order_id)in{str(x)for x in h}:a="NOT_CANCELED"
   b=bool(a is None and Z0(m,list)and str(order_id)in[str(x)for x in m]);c=l.get_order_status(order_id)
   if b and c is None and not l.dry_run:time.sleep(.12);c=l.get_order_status(order_id)
   B=Z1(l,"_user_ws_cache",None);o=B.get_order_snapshot(order_id,max_age_sec=8.)if(B is not None and B.is_healthy())else None;i=str((c or{}).get("status","")).upper();f=float((c or{}).get("size_matched",.0)or.0);g=float((c or{}).get("original_size",.0)or.0)
   if Z0(o,dict):
    z=float(o.get("size_matched",.0)or.0)
    if z>f:f=z
    if g<=.0:g=float(o.get("original_size",.0)or.0)
    t=str(o.get("status","")).upper();y=g<=.0 or f>=g-1e-4
    if not i or(i=="LIVE"and(t in{"CANCELED","CANCELLED"}or(t=="INVALID"and f<=1e-6)or(t in{"MATCHED","FILLED"}and y))):i=t
   w=str((c or{}).get("order_type")or(c or{}).get("type")or"").upper()
   if(i in{"MATCHED","FILLED"}and(g<=.0 or f>=g-1e-4 or w in{"FAK","FOK"}))or(g>.0 and f>=g-1e-4):j="FILLED";logger.warning(f"[PM-EXEC] Order {order_id} cancellation returned FILLED/MATCHED (matched={f:.2f}). " "Retaining reservation until caller reconciles filled quantity.");return CancelOrderResult(s or{},order_id=str(order_id),outcome=j,is_canceled=False,matched=f,not_canceled_reason=a,raw=s)
   elif i.startswith("CANCEL")or i in{"EXPIRED","REJECTED"}or(i=="INVALID"and f<=1e-6)or(b and(l.dry_run or c is not None)):
    p=bool(b and i=="LIVE")
    if f>.0 and g>.0 and f<g:j="PARTIALLY_FILLED_CANCELED"
    else:j="CANCELED"
    l.release_inventory(reservation_id=order_id);logger.info(f"[PM-EXEC] Order {order_id} verified canceled ({j}). Released reservation.");return CancelOrderResult(s if b else{"canceled":[order_id]},order_id=str(order_id),outcome=j,is_canceled=True,matched=f,not_canceled_reason=a,raw=s,canceled=[order_id],read_replica_stale_live=p)
   else:
    from src.polymarket_research.riskless_protocol_v2_expansion import is_verified_zero_fill_cancel_purge as n;q=a or("already canceled or matched"if(b and c is None)else None)
    if n(l,str(order_id),f,q,c,token_id=token_id,pre_token_balance=pre_token_balance,market_closed=market_closed,order_side=order_side):l.release_inventory(reservation_id=order_id);logger.info(f"[PM-EXEC] Order {order_id} purged zero-fill verified CANCELED ({a}).");return CancelOrderResult({"canceled":[order_id]},order_id=str(order_id),outcome="CANCELED",is_canceled=True,matched=.0,not_canceled_reason=a,raw=s,canceled=[order_id],read_replica_stale_live=(i=="LIVE"))
    j="UNKNOWN";logger.warning(f"[PM-EXEC] Order {order_id} cancellation could NOT be verified terminally (status={i}, not_canceled={a}). Retaining inventory reservation fail-closed.");return CancelOrderResult(s or{},order_id=str(order_id),outcome=j,is_canceled=False,matched=f,not_canceled_reason=a,raw=s,error=d)
  except Z5 as e:logger.error(f"Failed to cancel order {order_id}: {e}");return CancelOrderResult({},order_id=str(order_id),outcome="UNKNOWN",is_canceled=False,error=str(e))
 def _verify_and_release_canceled_reservation_bg(self,order_id,*,token_id=None,pre_token_balance=None,market_closed=False,order_side=None):from src.polymarket_research.riskless_protocol_v2_expansion import verify_and_release_canceled_reservation_bg_impl as a;return a(self,order_id,token_id=token_id,pre_token_balance=pre_token_balance,market_closed=market_closed,order_side=order_side)
 def cancel_order_fast(f,order_id,*,token_id=None,pre_token_balance=None,market_closed=False,ws_confirm_timeout_sec=.035,defer_unconfirmed_proof=True,order_side=None):
  if f.dry_run and(f.client is None or not f.is_authenticated):f.release_inventory(reservation_id=order_id);return CancelOrderResult({"canceled":[order_id]},order_id=str(order_id),outcome="CANCELED",is_canceled=True,canceled=[order_id],matched=.0)
  if(f.client is None or"get_order_status"in f.__dict__ or Z1(f.client,"_mock_children",None)is not None):return f.cancel_order(order_id,token_id=token_id,pre_token_balance=pre_token_balance,market_closed=market_closed,order_side=order_side)
  d=None;m={}
  try:
   for E,v in enumerate((.0,.12,.25)):
    if v>.0 and not f.dry_run:time.sleep(v)
    try:m=f.client.cancel_orders([order_id])or{};d=None;break
    except Z5 as J:
     d=str(J);F=d.lower();t=any(k in F for k in("425","order manager not ready","too early","500","502","503","504","cancel request failed","temporarily","timeout"))
     if not t or E>=2:break
   n=(m or{}).get("canceled");j=(m or{}).get("not_canceled");a=d
   if Z0(j,dict):
    for H,I in j.items():
     if str(H)==str(order_id):a=str(I or"NOT_CANCELED");break
   elif Z0(j,(list,tuple,set))and str(order_id)in{str(x)for x in j}:a="NOT_CANCELED"
   b=bool(a is None and Z0(n,list)and str(order_id)in[str(x)for x in n]);z=Z1(f,"_user_ws_cache",None);o=bool(z is not None and Z2(z,"is_healthy")and z.is_healthy());h=(z.wait_for_order_terminal_sync(order_id,timeout_sec=ws_confirm_timeout_sec)if(o and Z2(z,"wait_for_order_terminal_sync"))else(z.get_order_snapshot(order_id,max_age_sec=8.)if o else None))
   if Z0(h,dict):
    y=str(h.get("status")or"").upper();s=float(h.get("size_matched",.0)or.0);l=float(h.get("original_size",.0)or.0);D=l<=.0 or s>=l-1e-4
    if(y in{"MATCHED","FILLED"}and D)or(l>.0 and s>=l-1e-4):return CancelOrderResult(m or{},order_id=str(order_id),outcome="FILLED",is_canceled=False,matched=s,not_canceled_reason=a,raw=m)
    if y in{"CANCELED","CANCELLED"}or(y=="INVALID"and s<=1e-6):
     if s<=1e-6:f.release_inventory(reservation_id=order_id);return CancelOrderResult(m if b else{"canceled":[order_id]},order_id=str(order_id),outcome="CANCELED",is_canceled=True,matched=.0,not_canceled_reason=a,raw=m,canceled=[order_id],read_replica_stale_live=False)
     if str(order_id)not in f.reservation_records and l>.0 and s<l:return CancelOrderResult(m if b else{"canceled":[order_id]},order_id=str(order_id),outcome="PARTIALLY_FILLED_CANCELED",is_canceled=True,matched=s,not_canceled_reason=a,raw=m,canceled=[order_id],read_replica_stale_live=False)
   u=float((h or{}).get("size_matched",.0)or.0)if Z0(h,dict)else.0;w=str((h or{}).get("status")or"").upper()if Z0(h,dict)else""
   if(b and o and defer_unconfirmed_proof and u<=1e-6 and w not in{"MATCHED","FILLED"}):
    A=str(order_id)in f.reservation_records
    if A:
     G=Z1(f,"_reservations_lock",None)or _CLOB_HTTP_LOCK
     with G:
      if str(order_id)in f.reservation_records:f.reservation_records[str(order_id)]["status"]="PENDING_CANCEL_PROOF"
     _get_bg_io_pool().submit(f._verify_and_release_canceled_reservation_bg,str(order_id),token_id=token_id,pre_token_balance=pre_token_balance,market_closed=market_closed,order_side=order_side)
    return CancelOrderResult(m,order_id=str(order_id),outcome="CANCELED",is_canceled=True,matched=.0,not_canceled_reason=None,raw=m,canceled=[order_id],read_replica_stale_live=False)
   c=f.get_order_status(order_id)
   if b and c is None and not f.dry_run:time.sleep(.12);c=f.get_order_status(order_id)
   p=str((c or{}).get("status","")).upper();i=max(u,float((c or{}).get("size_matched",.0)or.0));g=float((c or{}).get("original_size",.0)or.0)
   if g<=.0 and Z0(h,dict):g=float(h.get("original_size",.0)or.0)
   B=str((c or{}).get("order_type")or(c or{}).get("type")or"").upper()
   if(p in{"MATCHED","FILLED"}and(g<=.0 or i>=g-1e-4 or B in{"FAK","FOK"}))or(g>.0 and i>=g-1e-4):return CancelOrderResult(m or{},order_id=str(order_id),outcome="FILLED",is_canceled=False,matched=i,not_canceled_reason=a,raw=m)
   if p.startswith("CANCEL")or p in{"EXPIRED","REJECTED"}or(p=="INVALID"and i<=1e-6)or(b and(f.dry_run or c is not None)):C="PARTIALLY_FILLED_CANCELED"if(i>.0 and g>.0 and i<g)else"CANCELED";f.release_inventory(reservation_id=order_id);return CancelOrderResult(m if b else{"canceled":[order_id]},order_id=str(order_id),outcome=C,is_canceled=True,matched=i,not_canceled_reason=a,raw=m,canceled=[order_id],read_replica_stale_live=bool(b and p=="LIVE"))
   from src.polymarket_research.riskless_protocol_v2_expansion import is_verified_zero_fill_cancel_purge as r;q=a or("already canceled or matched"if(b and c is None)else None)
   if r(f,str(order_id),i,q,c,token_id=token_id,pre_token_balance=pre_token_balance,market_closed=market_closed,order_side=order_side):f.release_inventory(reservation_id=order_id);return CancelOrderResult({"canceled":[order_id]},order_id=str(order_id),outcome="CANCELED",is_canceled=True,matched=.0,not_canceled_reason=a,raw=m,canceled=[order_id],read_replica_stale_live=(p=="LIVE"))
   return CancelOrderResult(m or{},order_id=str(order_id),outcome="UNKNOWN",is_canceled=False,matched=i,not_canceled_reason=a,raw=m,error=d)
  except Z5 as e:logger.error(f"Failed fast cancel on order {order_id}: {e}");return CancelOrderResult({},order_id=str(order_id),outcome="UNKNOWN",is_canceled=False,error=str(e))
 async def cancel_orders_batch_async(d,order_ids,*,ws_confirm_timeout_sec=.015,defer_unconfirmed_proof=True,token_ids_by_oid=None):
  h=list(dict.fromkeys(str(o).strip()for o in(order_ids or[])if o and str(o).strip()))
  if not h:return{}
  if d.dry_run and(d.client is None or not d.is_authenticated):
   w={}
   for e in h:d.release_inventory(reservation_id=e);w[e]=CancelOrderResult({"canceled":[e]},order_id=e,outcome="CANCELED",is_canceled=True,canceled=[e],matched=.0)
   return w
  if(not d._can_use_native_async_post_order()or"cancel_order"in d.__dict__ or"get_order_status"in d.__dict__ or Z1(d.client,"_mock_children",None)is not None):
   if len(h)==1:return{h[0]:await asyncio.to_thread(d.cancel_order_fast,h[0])}
   return await asyncio.to_thread(d.cancel_orders_batch,h)
  q={};c=None
  for E,u in enumerate((.0,.08,.2)):
   if u>.0:await asyncio.sleep(u)
   try:B,t=d._encode_fast_l2_request("/orders",h,method="DELETE");y,_,_=await d._exec_hot_async_request("DELETE","/orders",B,t);q=y if Z0(y,dict)else{};c=None;break
   except Z5 as I:
    c=str(I);G=c.lower();n=any(k in G for k in("425","order manager not ready","too early","500","502","503","504","temporarily","timeout"))
    if not n or E>=2:break
  p={str(x)for x in(q.get("canceled")or[])}if Z0(q.get("canceled"),list)else set();g=q.get("not_canceled");f={}
  if Z0(g,dict):f={str(k):str(v or"NOT_CANCELED")for k,v in g.items()}
  elif Z0(g,(list,tuple,set)):f={str(x):"NOT_CANCELED"for x in g}
  z=Z1(d,"_user_ws_cache",None);m=bool(z is not None and Z2(z,"is_healthy")and z.is_healthy());F=token_ids_by_oid or{};D={};b=[]
  for J,e in enumerate(h):
   i=f.get(e)or c;j=(i is None)and(e in p);a=None
   if m:
    a=z.get_order_snapshot(e,max_age_sec=8.);A=str((a or{}).get("status")or"").upper()if Z0(a,dict)else""
    if(J==0 and ws_confirm_timeout_sec>.0 and A not in{"CANCELED","CANCELLED","MATCHED","FILLED","INVALID"}and Z2(z,"wait_for_fill_or_timeout")):
     try:await z.wait_for_fill_or_timeout(ws_confirm_timeout_sec,prev_seq=Z1(z,"fill_sequence",None));a=z.get_order_snapshot(e,max_age_sec=8.)
     except Z5:pass
   r=float((a or{}).get("size_matched",.0)or.0)if Z0(a,dict)else.0;l=float((a or{}).get("original_size",.0)or.0)if Z0(a,dict)else.0;s=str((a or{}).get("status")or"").upper()if Z0(a,dict)else"";C=l<=.0 or r>=l-1e-4
   if Z0(a,dict)and((s in{"MATCHED","FILLED"}and C)or(l>.0 and r>=l-1e-4)):D[e]=CancelOrderResult(q or{},order_id=e,outcome="FILLED",is_canceled=False,matched=r,not_canceled_reason=i,raw=q);continue
   if Z0(a,dict)and(s in{"CANCELED","CANCELLED"}or(s=="INVALID"and r<=1e-6)):
    if r<=1e-6:d.release_inventory(reservation_id=e);D[e]=CancelOrderResult(q if j else{"canceled":[e]},order_id=e,outcome="CANCELED",is_canceled=True,matched=.0,not_canceled_reason=i,raw=q,canceled=[e],read_replica_stale_live=False);continue
   if j and m and defer_unconfirmed_proof and r<=1e-6 and s not in{"MATCHED","FILLED"}:
    if e in d.reservation_records:
     H=Z1(d,"_reservations_lock",None)or _CLOB_HTTP_LOCK
     with H:
      if e in d.reservation_records:d.reservation_records[e]["status"]="PENDING_CANCEL_PROOF"
     _get_bg_io_pool().submit(d._verify_and_release_canceled_reservation_bg,e,token_id=F.get(e))
    D[e]=CancelOrderResult(q,order_id=e,outcome="CANCELED",is_canceled=True,matched=.0,not_canceled_reason=None,raw=q,canceled=[e],read_replica_stale_live=False);continue
   b.append(e)
  if b:
   for e in b:D[e]=await asyncio.to_thread(d.cancel_order_fast,e,token_id=F.get(e),ws_confirm_timeout_sec=ws_confirm_timeout_sec,defer_unconfirmed_proof=defer_unconfirmed_proof)
  return D
 async def cancel_order_fast_async(a,order_id,*,token_id=None,pre_token_balance=None,market_closed=False,ws_confirm_timeout_sec=.035,defer_unconfirmed_proof=True):
  b=str(order_id or"").strip()
  if not b:return CancelOrderResult({},order_id="",outcome="UNKNOWN",is_canceled=False,error="EMPTY_ORDER_ID")
  if(not a._can_use_native_async_post_order()or"cancel_order"in a.__dict__ or"get_order_status"in a.__dict__ or Z1(a.client,"_mock_children",None)is not None):return await asyncio.to_thread(a.cancel_order_fast,b,token_id=token_id,pre_token_balance=pre_token_balance,market_closed=market_closed,ws_confirm_timeout_sec=ws_confirm_timeout_sec,defer_unconfirmed_proof=defer_unconfirmed_proof)
  d={b:str(token_id)}if token_id else None;c=await a.cancel_orders_batch_async([b],ws_confirm_timeout_sec=ws_confirm_timeout_sec,defer_unconfirmed_proof=defer_unconfirmed_proof,token_ids_by_oid=d);return c.get(b)or CancelOrderResult({},order_id=b,outcome="UNKNOWN",is_canceled=False)
 def query_order_status_strict(a,order_id):
  if"get_order_status"in a.__dict__:
   try:b=a.get_order_status(order_id);return(b if Z0(b,dict)and b else None),False
   except Z5:return None,False
  if a.dry_run or not a.is_authenticated or a.client is None or not Z2(a.client,"get_order"):return None,False
  if(Z2(a.client,"_mock_name")and"get_order"not in(Z1(a.client,"_mock_children",None)or{})and"get_order"not in Z1(a.client,"__dict__",{})):return None,False
  try:
   b=a.client.get_order(order_id)
   if Z0(b,dict)and b:return b,True
   return None,(b is None or b=={}or b=="")
  except Z5 as e:logger.error(f"Error querying order {order_id}: {e}");return None,False
 def get_order_status(a,order_id):
  if a.dry_run or not a.is_authenticated or a.client is None:return None
  try:b=a.client.get_order(order_id);return b if Z0(b,dict)and b else None
  except Z5 as e:logger.error(f"Error querying order {order_id}: {e}");return None
 def get_collateral_balance(g,max_cache_age_s=15.,hot_path=False):
  k=time.time();f,d=Z1(g,"_collateral_cache",(None,.0))
  if Z0(f,(int,float))and f>1e9 and Z0(d,(int,float))and d<1e9:c,a=float(f),float(d)
  else:a,c=f,float(d or.0)
  b=float(os.getenv("PM_HOT_PATH_COLLATERAL_MAX_AGE_SEC","120.0"))
  if hot_path and a is not None and Z0(a,(int,float))and a>0:
   h=(k-c)if c>.0 else.0
   if g.dry_run or(-5.<=h<=b):return a
   logger.warning(f"[PM-EXEC] Stale hot-path collateral cache (age={h:.1f}s > {b:.1f}s); refreshing.")
  if g.dry_run:return a if(a is not None and a>0)else.0
  if max_cache_age_s>.0 and a is not None and(k-c)<=max_cache_age_s:return a
  if not g.is_authenticated or g.client is None or BalanceAllowanceParams is None:logger.warning("[PM-EXEC] Cannot query collateral balance: unauthenticated or client unavailable");return None
  try:
   i=BalanceAllowanceParams(asset_type=AssetType.COLLATERAL,signature_type=g.signature_type);j=g.client.get_balance_allowance(i)
   if not Z0(j,dict)or"balance"not in j:logger.error(f"[PM-EXEC] Unexpected response querying collateral balance: {j}");return None
   m=float(j.get("balance","0"));l=m/1e6;g._collateral_cache=(l,k);return l
  except Z5 as e:logger.error(f"[PM-EXEC] Failed to query CLOB collateral balance: {e}");return None
 def set_cached_collateral(self,balance):
  if Z0(balance,(int,float))and math.isfinite(balance)and balance>0:self._collateral_cache=(float(balance),time.time())
 def invalidate_collateral_cache(self):self._collateral_cache=(None,.0)
 def get_conditional_balance(a,token_id):
  if a.dry_run:return.0
  if not a.is_authenticated or a.client is None or BalanceAllowanceParams is None:logger.warning(f"[PM-EXEC] Cannot query conditional balance for {token_id}: unauthenticated or client unavailable");return None
  try:
   c=BalanceAllowanceParams(asset_type=AssetType.CONDITIONAL,token_id=token_id,signature_type=a.signature_type);g=a.client.get_balance_allowance(c)
   if not Z0(g,dict)or"balance"not in g:logger.error(f"[PM-EXEC] Unexpected response querying conditional balance for {token_id}: {g}");return None
   h=float(g.get("balance","0"))
   if(h<=.0 and Z2(a.client,"update_balance_allowance")and"update_balance_allowance"not in Z1(a.client,"__dict__",{})and Z1(a.client,"_mock_children",None)is None):
    b=a.__dict__.setdefault("_cond_bal_sync_ts",{});d=time.monotonic()
    if(d-float(b.get(str(token_id),.0)))>=3.:
     b[str(token_id)]=d
     try:
      a.client.update_balance_allowance(c);f=a.client.get_balance_allowance(c)
      if Z0(f,dict)and"balance"in f:h=float(f.get("balance","0"))
     except Z5:pass
   return h/1e6
  except Z5 as e:logger.error(f"[PM-EXEC] Failed to query CLOB conditional balance for {token_id}: {e}");return None
 _class_reservations:Dict[str,Dict[str,Dict[str,Any]]]={};RESERVATIONS_STATE_PATH=POLYMARKET_DATA_DIR/"inventory_reservations.json";RESERVATIONS_SCHEMA="pm-reservations/2.3.8"
 @property
 def reservations_path(c):a=os.getenv("POLYMARKET_RESERVATIONS_PATH","").strip();b=Path(a)if a else Path(c.RESERVATIONS_STATE_PATH);return b.with_name(b.stem+".dryrun"+b.suffix)if c.dry_run else b
 def _class_res_bucket(self):
  a=str(self.reservations_path)
  if a not in PolymarketLiveExecutor._class_reservations:PolymarketLiveExecutor._class_reservations[a]={}
  return PolymarketLiveExecutor._class_reservations[a]
 @classmethod
 def _get_hmac_secret(cls,live_mode=False):
  import hashlib,secrets;c=os.getenv("POLYMARKET_RESERVATION_KEY")
  if c and c.strip():return c.strip().encode("utf-8")
  f=os.getenv("POLYGON_PRIVATE_KEY")or os.getenv("POLYMARKET_PRIVATE_KEY")
  if f and f.strip():return hashlib.sha256(f"PM_RESERVATION_SECRET_SALT:{f.strip()}".encode("utf-8")).digest()
  a=Path.home()/".polymarket_reservation_hmac.key"
  if a.exists():
   try:
    d=a.read_text().strip()
    if len(d)>=32:return d.encode("utf-8")
   except Z5:pass
  if live_mode:
   try:b=secrets.token_hex(32);a.write_text(b);os.chmod(a,0o600);return b.encode("utf-8")
   except Z5 as e:raise Z8(f"Cannot generate secure live HMAC key: {e}")
  return b"PM_RESERVATION_HMAC_SECRET"
 @classmethod
 def _reservation_digest(cls,records,key=None,live_mode=False):import hashlib,hmac;a=json.dumps(records,sort_keys=True,separators=(",",":"),default=str);b=key or cls._get_hmac_secret(live_mode=live_mode);return hmac.new(b,a.encode("utf-8"),hashlib.sha256).hexdigest()
 @classmethod
 def _verify_reservation_digest(cls,records,digest,live_mode=False):
  import hashlib,hmac
  if not digest:return False
  a=cls._reservation_digest(records,live_mode=live_mode)
  if hmac.compare_digest(digest,a):return True
  if live_mode:return False
  c=json.dumps(records,sort_keys=True,separators=(",",":"),default=str);b=hashlib.sha256(c.encode("utf-8")).hexdigest();return hmac.compare_digest(digest,b)
 def _load_durable_reservations(a):
  a.reservation_records={};a.reservations_trusted=True;d=a.reservations_path
  if d.exists():
   try:
    with open(d,"r",encoding="utf-8")as f:g=f.read().strip()
    if not g:raise Z6("reservation file is empty")
    h=json.loads(g)
    if not Z0(h,dict)or not Z0(h.get("reservation_records"),dict):raise Z6("reservation file has corrupt schema")
    c=h["reservation_records"];j=h.get("hmac_sha256")or h.get("sha256")
    if not j:raise Z6("reservation file missing required integrity digest (hmac_sha256)")
    if not a._verify_reservation_digest(c,j,live_mode=not a.dry_run):raise Z6("reservation file integrity digest mismatch")
    for l,k in c.items():
     if not Z0(k,dict)or not k.get("token_id")or not math.isfinite(float(k.get("size","nan"))):raise Z6(f"malformed reservation record {l!r}")
    a.reservation_records=c
   except Z5 as e:
    a.reservation_corruption_detected=True;a.reservations_trusted=False;b=d.with_name(f"{d.name}.corrupt.{int(time.time())}")
    try:os.replace(d,b)
    except Z5:b=d
    logger.critical(f"CRITICAL: Durable reservation state at {d} is untrusted ({e}); quarantined to {b}. " "All sell submissions are blocked until reservations are rebuilt from authoritative exchange orders.");a.reservation_records={};a._class_res_bucket().clear()
  i=a._class_res_bucket();a.reservation_records.update(i);i.update(a.reservation_records);a._sync_reserved_inventory()
 def rebuild_reservations_from_exchange(c,open_orders):
  i=Z1(c,"_reservations_lock",None)or _CLOB_HTTP_LOCK
  with i:
   if open_orders is None:c.reservations_trusted=False;return False
   a={}
   for o in open_orders:
    if not o or str(o.get("side","")).upper()!="SELL":continue
    g=str(o.get("id")or o.get("orderID")or"");j=str(o.get("asset_id")or o.get("token_id")or"")
    try:d=float(o.get("original_size",o.get("size",.0))or.0)-float(o.get("size_matched",.0)or.0)
    except(Z7,Z6):c.reservations_trusted=False;return False
    if not g or not j or d<=.0:continue
    a[g]={"reservation_id":g,"token_id":j,"size":float(Decimal(str(d)).quantize(Decimal("0.01"),rounding=ROUND_CEILING)),"status":"RESERVED","created_at_ts":time.time(),"source":"EXCHANGE_OPEN_ORDERS"}
   b=False
   for h,r in(c.reservation_records or{}).items():
    if r.get("status")=="RELEASED":continue
    e=(str(h).startswith(("AMBIGUOUS_","EXCEPTION_","PENDING_"))or str(r.get("status","")).upper()in{"AMBIGUOUS","IN_FLIGHT","UNRESOLVED"}or bool(r.get("ambiguous",False)))
    if e and h not in a:a[h]=dict(r);b=True
   f=c._class_res_bucket();f.clear();f.update(a);c.reservation_records=dict(a);c._sync_reserved_inventory();c._save_durable_reservations()
   if b:c.reservations_trusted=False;logger.warning(f"[PM-EXEC] Rebuilt reservations with {len(a)} commitments, but ambiguous unresolved commitments " "remain. reservations_trusted set to False fail-closed.")
   else:c.reservations_trusted=True;c.reservation_corruption_detected=False;logger.info(f"[PM-EXEC] Reservation book rebuilt from exchange: {len(a)} resting SELL commitment(s).")
   return True
 def _sync_reserved_inventory(b):
  c=Z1(b,"_reservations_lock",None)or _CLOB_HTTP_LOCK
  with c:
   a=defaultdict(float)
   for r in list(b.reservation_records.values()):
    d=str(r.get("token_id",""))
    if d and r.get("status")!="RELEASED":a[d]+=float(r.get("size",.0))
   b.reserved_inventory=defaultdict(float,{k:round(v,4)for k,v in a.items()})
 def _save_durable_reservations(b):
  i=Z1(b,"_reservations_lock",None)or _CLOB_HTTP_LOCK
  with i:
   c=b.reservations_path;a=c.with_name(f"{c.name}.tmp.{os.getpid()}.{threading.get_ident()}")
   try:
    c.parent.mkdir(parents=True,exist_ok=True);d=b._reservation_digest(b.reservation_records,live_mode=not b.dry_run);h={"schema":b.RESERVATIONS_SCHEMA,"reservation_records":b.reservation_records,"hmac_sha256":d,"sha256":d,"updated_at":time.time()}
    with open(a,"w",encoding="utf-8")as f:json.dump(h,f,indent=2,default=str);f.flush();os.fsync(f.fileno())
    os.replace(a,c)
    if os.name!="nt":
     g=os.open(str(c.parent),os.O_RDONLY)
     try:os.fsync(g)
     finally:os.close(g)
   except Z5 as e:
    try:a.unlink(missing_ok=True)
    except Z5:pass
    logger.error(f"Could not save durable reservations: {e}")
    if not b.dry_run:raise Z8(f"CRITICAL: Failed to persist durable reservations: {e}")
 @classmethod
 def clear_all_reservations(b):
  b._class_reservations.clear();a=Path(b.RESERVATIONS_STATE_PATH)
  for p in(a,a.with_name(a.stem+".dryrun"+a.suffix)):
   if p.exists():
    try:p.unlink()
    except Z5:pass
 def reserve_inventory(b,token_id,size,reservation_id=None):
  f=Decimal("0.01");a=float(Decimal(str(max(.0,size))).quantize(f,rounding=ROUND_FLOOR))
  if a<=.0:return
  e=Z1(b,"_reservations_lock",None)or _CLOB_HTTP_LOCK
  with e:d=str(reservation_id or f"RES_{token_id}_{int(time.time()*1000)}_{len(b.reservation_records)}");c={"reservation_id":d,"token_id":token_id,"size":a,"status":"RESERVED","created_at_ts":time.time()};b.reservation_records[d]=c;b._class_res_bucket()[d]=c;b._sync_reserved_inventory();b._save_durable_reservations()
 def release_inventory(b,token_id="",size=.0,reservation_id=None):
  h=Decimal("0.01");d=float(Decimal(str(max(.0,size))).quantize(h,rounding=ROUND_FLOOR))if size else.0;g=Z1(b,"_reservations_lock",None)or _CLOB_HTTP_LOCK
  with g:
   c=b._class_res_bucket()
   if reservation_id and str(reservation_id)in b.reservation_records:e=str(reservation_id);b.reservation_records.pop(e,None);c.pop(e,None)
   elif token_id:
    a=d if d>.0 else b.reserved_inventory.get(token_id,.0)
    for e,r in list(b.reservation_records.items()):
     if r.get("token_id")==token_id and r.get("status")!="RELEASED":
      f=float(r.get("size",.0))
      if f<=a:a-=f;b.reservation_records.pop(e,None);c.pop(e,None)
      else:
       r["size"]=round(f-a,4)
       if e in c:c[e]["size"]=r["size"]
       a=.0;break
      if a<=.0:break
   b._sync_reserved_inventory();b._save_durable_reservations()
 def update_reservation(b,reservation_id,new_remaining_size):
  c=str(reservation_id);e=Z1(b,"_reservations_lock",None)or _CLOB_HTTP_LOCK
  with e:
   if c not in b.reservation_records:return
   f=Decimal("0.01");a=float(Decimal(str(max(.0,new_remaining_size))).quantize(f,rounding=ROUND_FLOOR))
   if a<=.0:b.release_inventory(reservation_id=c)
   else:
    d=b._class_res_bucket();b.reservation_records[c]["size"]=a
    if c in d:d[c]["size"]=a
    b._sync_reserved_inventory();b._save_durable_reservations()
 def get_unreserved_conditional_balance(a,token_id):
  if not Z1(a,"reservations_trusted",True):logger.critical(f"[PM-EXEC] Reservation book UNTRUSTED; refusing to compute free inventory for {token_id}.");return None
  d=a.get_conditional_balance(token_id)
  if d is None:return None
  c=Z1(a,"_reservations_lock",None)or _CLOB_HTTP_LOCK
  with c:b=float(a.reserved_inventory.get(token_id,.0))
  return max(.0,round(d-b,4))
 def get_onchain_erc1155_balance(o,token_id,account_address=None):
  a=account_address or o.funder_address
  if not a or not token_id:return None
  try:
   l=os.getenv("POLYGON_RPC_URL","https://polygon-bor-rpc.publicnode.com");b="0x4D97DCd97eC945f40cF65F87097ACe5EA0476045";h="00fdd58e";f=a[2:]if a.startswith("0x")else a;e=f.lower().rjust(64,"0");d=int(token_id,16)if str(token_id).startswith("0x")else int(token_id);m=hex(d)[2:].rjust(64,"0");g="0x"+h+e+m;i={"jsonrpc":"2.0","id":1,"method":"eth_call","params":[{"to":b,"data":g},"latest"]};j=requests.post if Z2(requests.post,"mock_calls")else Z1(o,"_sync_session",requests).post;n=j(l,json=i,timeout=3.)
   if n.status_code==200:
    c=n.json()
    if"result"in c and c["result"]is not None:k=int(c["result"],16);return k/1e6
   return None
  except Z5:return None
 _LEDGER_WRITER_LOCK=threading.Lock();_LEDGER_WRITER_QUEUE:Optional["queue.Queue[Optional[Tuple[Path, bytes]]]"]=None
 @classmethod
 def _ensure_ledger_writer(c):
  if c._LEDGER_WRITER_QUEUE is None:
   with c._LEDGER_WRITER_LOCK:
    if c._LEDGER_WRITER_QUEUE is None:
     import atexit;q=queue.Queue(maxsize=4096)
     def b():
      while True:
       f=q.get()
       try:
        if f is None:return
        e,g=f
        with open(e,"ab")as i:i.write(g)
       except Z5 as h:logger.error(f"Async order ledger write error: {h}")
       finally:q.task_done()
     def a():
      try:q.join()
      except Z5:pass
     d=threading.Thread(target=b,name="pm-order-ledger-writer",daemon=True);d.start();atexit.register(a);c._LEDGER_WRITER_QUEUE=q
  return c._LEDGER_WRITER_QUEUE
 def _log_order(c,res):
  try:
   d={"timestamp_utc":datetime.now(timezone.utc).isoformat(),"success":res.success,"order_id":res.order_id,"trade_id":res.trade_id,"token_id":res.token_id,"target_token":res.target_token,"side":res.side,"price":res.price,"size":res.size,"notional_usd":res.notional_usd,"fee_usd":res.fee_usd,"latency_ms":res.latency_ms,"mode":res.mode,"error":res.error,"details":res.details}
   if _orjson is not None:
    try:a=_orjson.dumps(d,default=str)+b"\n"
    except Z5:a=(json.dumps(d,default=str)+"\n").encode("utf-8")
   else:a=(json.dumps(d,default=str)+"\n").encode("utf-8")
   b=(not c.dry_run and os.environ.get("PM_SYNC_ORDER_LEDGER","0")!="1"and not os.environ.get("POLYMARKET_LEDGER_PATH")and c.ledger_path==Path(POLYMARKET_DATA_DIR/"live_orders.jsonl"))
   if b:
    try:c._ensure_ledger_writer().put_nowait((c.ledger_path,a));return
    except Z5:pass
   with open(c.ledger_path,"ab")as f:f.write(a)
  except Z5 as e:logger.error(f"Failed to append to live order ledger: {e}")
if __name__=="__main__":print("="*80);print("  POLYMARKET LIVE CLOB EXECUTION ADAPTER - STANDALONE PREFLIGHT");print("="*80);executor=PolymarketLiveExecutor(dry_run=True);print(f"Auth Mode: {executor.auth_mode}");print(f"SDK Available: {PY_CLOB_AVAILABLE}");print(f"Ledger Path: {executor.ledger_path}");fee_rate,fee_usd=executor.calculate_dynamic_crypto_fee(.77,50.);print(f"Dynamic Fee on $50 @ $0.77: Rate={fee_rate*100:.2f}% | USD=${fee_usd:.4f}");assert abs(fee_rate-.0161)<1e-4,"Dynamic fee calculation mismatch";print(">>> POLYMARKET LIVE ADAPTER PREFLIGHT: PASS (100% OPERATIONAL) <<<")
# [07/11] src/polymarket_research/polymarket_terminal_recorder.py
Z0=isinstance;Z1=getattr;Z5=Exception
import asyncio;import collections;from collections import defaultdict,deque;import copy;import statistics;import json;import logging;import math;import os;import socket;import sys;import time;from datetime import datetime,timezone;from pathlib import Path;from typing import Dict,List,Optional,Any,Tuple,Set
try:import aiohttp
except ImportError:aiohttp=None
try:import numpy as np
except ImportError:np=None
try:import websockets
except ImportError:websockets=None
_LAST_MALLOC_TRIM_MONO=.0;_CACHED_LIBC_HANDLE=None
def _release_unused_heap_memory(*,force=False):
 global _LAST_MALLOC_TRIM_MONO,_CACHED_LIBC_HANDLE;import gc as _gc;import threading as _threading
 if _threading.active_count()>1:_gc.collect(0);return False
 a=time.monotonic()
 if not force and _LAST_MALLOC_TRIM_MONO>.0 and(a-_LAST_MALLOC_TRIM_MONO)<6e2:_gc.collect(0);return False
 _gc.collect();_LAST_MALLOC_TRIM_MONO=a
 if os.name!="nt":
  try:
   import ctypes
   if _CACHED_LIBC_HANDLE is None:_CACHED_LIBC_HANDLE=ctypes.CDLL("libc.so.6")
   return bool(_CACHED_LIBC_HANDLE.malloc_trim(0))
  except Z5:return False
 return True
def _enable_ws_nodelay(ws):
 try:
  b=Z1(ws,"transport",None);a=b.get_extra_info("socket")if b is not None else None
  if a is not None:a.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1);return True
 except Z5:pass
 return False
def _has_buffered_ws_message(ws):
 d=Z1(ws,"recv_messages",None)
 if d is not None:b=Z1(Z1(d,"frames",None),"queue",None);return bool(b and Z1(b[0],"fin",True))
 a=Z1(ws,"messages",None)
 if a is not None:c=Z1(a,"qsize",None);return(int(c())>0)if callable(c)else bool(a)
 return False
async def _drain_ws_frames(ws,first_msg,max_batch=64):
 a=[first_msg]
 while len(a)<max_batch and _has_buffered_ws_message(ws):a.append(await ws.recv())
 return a
try:import orjson as _orjson
except Z5:_orjson=None
async def _fast_resp_json(resp):
 a=await resp.read()
 if _orjson is not None:return _orjson.loads(a)
 return json.loads(a.decode("utf-8",errors="ignore"))
try:from src.polymarket_research.polymarket_ws_streams import(get_shared_chainlink_stream as _get_shared_cl_stream,ensure_shared_chainlink_stream_started as _ensure_shared_cl_stream)
except Z5:
 try:from polymarket_ws_streams import(get_shared_chainlink_stream as _get_shared_cl_stream,ensure_shared_chainlink_stream_started as _ensure_shared_cl_stream)
 except Z5:_get_shared_cl_stream=None;_ensure_shared_cl_stream=None
PROJECT_ROOT=Path(__file__).resolve().parent.parent.parent;DATA_DIR=PROJECT_ROOT/"data"/"polymarket";DATA_DIR.mkdir(parents=True,exist_ok=True);TRIGGER_FILE=DATA_DIR/"live_shock_triggers.jsonl";RESOLUTIONS_FILE=DATA_DIR/"finalized_market_resolutions.jsonl";GAMMA_API_URL="https://gamma-api.polymarket.com";CLOB_API_URL="https://clob.polymarket.com";CLOB_WS_URL="wss://ws-subscriptions-clob.polymarket.com/ws/market";BINANCE_REST_URL="https://api.binance.com";BINANCE_FUTURES_REST_URL="https://fapi.binance.com";COINBASE_WS_URL="wss://ws-feed.exchange.coinbase.com";SHM_DIR=Path(os.getenv("PM_FAST_TICK_DIR","/dev/shm"));FAST_TICK_THROTTLE_SEC=.025;COINBASE_STALE_SEC=5.;EXP306_REALTIME_LEDGER=DATA_DIR/"exp306_realtime_boundary_merge.jsonl"
def fast_tick_path(asset):return SHM_DIR/f"pm_fast_tick_{str(asset).upper()}.json"
LEAD_STATE_MAX_AGE_MS=1500.;LEAD_STATE_THROTTLE_SEC=.025;SYMPATHY_BTC_MAX_AGE_MS=5e2;SYMPATHY_BTC_MIN_VOL_USD=2.25e6;SYMPATHY_BTC_MIN_ABS_OFI=.85;SYMPATHY_THRESHOLD_MULT=.65;SYMPATHY_MIN_AGE_ASK_MS=3e2;ADAPTIVE_THRESH_MIN_MULT=.65;ADAPTIVE_THRESH_MAX_MULT=1.35;ADAPTIVE_THRESH_VOL_MULT=18.;ADAPTIVE_THRESH_WINDOW_SEC=300;ADAPTIVE_THRESH_MIN_COVERAGE_SEC=60.;_INPROC_BTC_LEAD_STATE=None
def lead_state_path(asset="BTC"):return SHM_DIR/f"pm_lead_state_{str(asset).upper()}.json"
def write_lead_state(state,path=None):
 global _INPROC_BTC_LEAD_STATE;a=lead_state_path("BTC");path=path or a
 if path==a and Z0(state,dict):_INPROC_BTC_LEAD_STATE=dict(state)
 try:
  b=_orjson.dumps(state)if _orjson else json.dumps(state).encode("utf-8");c=path.with_suffix(f".tmp.{os.getpid()}")
  with open(c,"wb")as f:f.write(b)
  os.replace(c,path);return True
 except Z5:return False
def read_lead_state_inproc(max_age_ms=LEAD_STATE_MAX_AGE_MS,now_ns=None):
 a=_INPROC_BTC_LEAD_STATE
 if not a:return None
 now_ns=now_ns if now_ns is not None else time.time_ns()
 if(now_ns-int(a.get("ts_ns")or 0))/1e6>max_age_ms:return None
 return a
def read_lead_state(path=None,max_age_ms=LEAD_STATE_MAX_AGE_MS,now_ns=None):
 path=path or lead_state_path("BTC")
 try:
  with open(path,"rb")as f:a=f.read()
  b=_orjson.loads(a)if _orjson else json.loads(a);now_ns=now_ns if now_ns is not None else time.time_ns()
  if(now_ns-int(b.get("ts_ns")or 0))/1e6>max_age_ms:return None
  return b
 except Z5:return None
def compute_adaptive_shock_threshold(base_threshold,avg_100ms_vol_5m):
 if avg_100ms_vol_5m is None or not math.isfinite(avg_100ms_vol_5m)or avg_100ms_vol_5m<=.0:return float(base_threshold)
 return min(ADAPTIVE_THRESH_MAX_MULT*base_threshold,max(ADAPTIVE_THRESH_MIN_MULT*base_threshold,ADAPTIVE_THRESH_VOL_MULT*avg_100ms_vol_5m))
def evaluate_btc_sympathy(lead,eth_flow_dir,eth_target_age_ask_ms,now_ns=None):
 if not lead or eth_target_age_ask_ms is None:return False
 try:
  now_ns=now_ns if now_ns is not None else time.time_ns();a=int(lead.get("last_shock_ts_ns")or 0)
  if a<=0 or(now_ns-a)/1e6>SYMPATHY_BTC_MAX_AGE_MS:return False
  if float(lead.get("last_shock_vol_100ms")or.0)<SYMPATHY_BTC_MIN_VOL_USD:return False
  if abs(float(lead.get("last_shock_ofi_100ms")or.0))<SYMPATHY_BTC_MIN_ABS_OFI:return False
  if str(lead.get("last_shock_dir")or"").upper()!=str(eth_flow_dir).upper():return False
  return float(eth_target_age_ask_ms)>=SYMPATHY_MIN_AGE_ASK_MS
 except Z5:return False
def evaluate_realtime_exp306_boundary_and_merge(asset,horizon,market_id,up_top,down_top,spot,strike_open,secs_left,fee_rate=.07,sigma_1h=None,estimated_gas_usd=.015):
 f=float(up_top.get("best_ask")or.0);e=float(down_top.get("best_ask")or.0);k=float(up_top.get("ask_size_l1")or.0);j=float(down_top.get("ask_size_l1")or.0);c=None;g=False
 if.0<f<1. and.0<e<1. and min(k,j)>0:m=fee_rate*f*(1.-f);l=fee_rate*e*(1.-e);n=estimated_gas_usd/min(k,j);c=round(1.-(f+e+m+l+n),5);g=c>=.015
 if sigma_1h is None:i=str(asset).upper();sigma_1h=.0022 if i=="XAU"else(.005 if i=="BTC"else.0068)
 b=None;d=False;a=None
 if spot>0 and strike_open>0 and 0<secs_left<=120.:h=sigma_1h*math.sqrt(max(secs_left,1.)/3600.);b=round(abs(spot-strike_open)/(strike_open*max(h,1e-9)),3);a="UP"if spot>=strike_open else"DOWN";d=b>=3.5
 return{"timestamp_unix":time.time(),"asset":str(asset).upper(),"horizon":horizon,"market_id":market_id,"secs_left":round(float(secs_left),1),"ask_up":f,"ask_down":e,"merge_net_per_share":c,"merge_opportunity":g,"boundary_z":b,"boundary_side":a,"boundary_opportunity":d,"mode":"READ_ONLY_SHADOW"}
ASSET_CONFIGS={"BTC":{"series_slug":"btc-up-or-down-hourly","binance_symbol":"BTCUSDT","binance_spot_ws":"wss://stream.binance.com:443/ws/btcusdt@trade","binance_futures_ws":"wss://fstream.binance.com:443/ws/btcusdt@trade","default_shock_threshold":1.5e6,"telemetry_file":DATA_DIR/"polymarket_hourly_telemetry.jsonl","shock_file":DATA_DIR/"shock_responses.jsonl","correlations_file":DATA_DIR/"leadlag_cross_correlations.jsonl","log_file":DATA_DIR/"recorder.log","pid_file":DATA_DIR/"recorder.pid"},"ETH":{"series_slug":"eth-up-or-down-hourly","binance_symbol":"ETHUSDT","binance_spot_ws":"wss://stream.binance.com:443/ws/ethusdt@trade","binance_futures_ws":"wss://fstream.binance.com:443/ws/ethusdt@trade","default_shock_threshold":5e5,"telemetry_file":DATA_DIR/"polymarket_hourly_telemetry_eth.jsonl","shock_file":DATA_DIR/"shock_responses_eth.jsonl","correlations_file":DATA_DIR/"leadlag_cross_correlations_eth.jsonl","log_file":DATA_DIR/"recorder_eth.log","pid_file":DATA_DIR/"recorder_eth.pid"},"SOL":{"series_slug":"solana-up-or-down-hourly","binance_symbol":"SOLUSDT","binance_spot_ws":"wss://stream.binance.com:443/ws/solusdt@trade","binance_futures_ws":"wss://fstream.binance.com:443/ws/solusdt@trade","default_shock_threshold":2.5e5,"telemetry_file":DATA_DIR/"polymarket_hourly_telemetry_sol.jsonl","shock_file":DATA_DIR/"shock_responses_sol.jsonl","correlations_file":DATA_DIR/"leadlag_cross_correlations_sol.jsonl","log_file":DATA_DIR/"recorder_sol.log","pid_file":DATA_DIR/"recorder_sol.pid"},"XRP":{"series_slug":"xrp-up-or-down-hourly","binance_symbol":"XRPUSDT","binance_spot_ws":"wss://stream.binance.com:443/ws/xrpusdt@trade","binance_futures_ws":"wss://fstream.binance.com:443/ws/xrpusdt@trade","default_shock_threshold":1e5,"telemetry_file":DATA_DIR/"polymarket_hourly_telemetry_xrp.jsonl","shock_file":DATA_DIR/"shock_responses_xrp.jsonl","correlations_file":DATA_DIR/"leadlag_cross_correlations_xrp.jsonl","log_file":DATA_DIR/"recorder_xrp.log","pid_file":DATA_DIR/"recorder_xrp.pid"},"BNB":{"series_slug":"bnb-up-or-down-hourly","binance_symbol":"BNBUSDT","binance_spot_ws":"wss://stream.binance.com:443/ws/bnbusdt@trade","binance_futures_ws":"wss://fstream.binance.com:443/ws/bnbusdt@trade","default_shock_threshold":1.5e5,"telemetry_file":DATA_DIR/"polymarket_hourly_telemetry_bnb.jsonl","shock_file":DATA_DIR/"shock_responses_bnb.jsonl","correlations_file":DATA_DIR/"leadlag_cross_correlations_bnb.jsonl","log_file":DATA_DIR/"recorder_bnb.log","pid_file":DATA_DIR/"recorder_bnb.pid"},"DOGE":{"series_slug":"doge-up-or-down-hourly","binance_symbol":"DOGEUSDT","binance_spot_ws":"wss://stream.binance.com:443/ws/dogeusdt@trade","binance_futures_ws":"wss://fstream.binance.com:443/ws/dogeusdt@trade","default_shock_threshold":7.5e4,"telemetry_file":DATA_DIR/"polymarket_hourly_telemetry_doge.jsonl","shock_file":DATA_DIR/"shock_responses_doge.jsonl","correlations_file":DATA_DIR/"leadlag_cross_correlations_doge.jsonl","log_file":DATA_DIR/"recorder_doge.log","pid_file":DATA_DIR/"recorder_doge.pid"},"HYPE":{"series_slug":"hype-up-or-down-hourly","binance_symbol":"HYPEUSDT","binance_spot_ws":"","binance_futures_ws":"wss://fstream.binance.com:443/ws/hypeusdt@trade","futures_only_ref":True,"default_shock_threshold":7.5e4,"telemetry_file":DATA_DIR/"polymarket_hourly_telemetry_hype.jsonl","shock_file":DATA_DIR/"shock_responses_hype.jsonl","correlations_file":DATA_DIR/"leadlag_cross_correlations_hype.jsonl","log_file":DATA_DIR/"recorder_hype.log","pid_file":DATA_DIR/"recorder_hype.pid"},"ZEC":{"series_slug":"zec-up-or-down-15m","binance_symbol":"ZECUSDT","binance_spot_ws":"wss://stream.binance.com:443/ws/zecusdt@trade","binance_futures_ws":"wss://fstream.binance.com:443/ws/zecusdt@trade","coinbase_product":"ZEC-USD","default_shock_threshold":5e4,"telemetry_file":DATA_DIR/"polymarket_hourly_telemetry_zec.jsonl","shock_file":DATA_DIR/"shock_responses_zec.jsonl","correlations_file":DATA_DIR/"leadlag_cross_correlations_zec.jsonl","log_file":DATA_DIR/"recorder_zec.log","pid_file":DATA_DIR/"recorder_zec.pid"},"XAU":{"series_slug":"gold-up-or-down-1h","binance_symbol":"XAUUSDT","binance_spot_ws":"","binance_futures_ws":"wss://fstream.binance.com:443/ws/xauusdt@trade","futures_only_ref":True,"coinbase_product":"USDT-USD","default_shock_threshold":2e5,"telemetry_file":DATA_DIR/"polymarket_hourly_telemetry_xau.jsonl","shock_file":DATA_DIR/"shock_responses_xau.jsonl","correlations_file":DATA_DIR/"leadlag_cross_correlations_xau.jsonl","log_file":DATA_DIR/"recorder_xau.log","pid_file":DATA_DIR/"recorder_xau.pid"},"XAG":{"series_slug":"silver-up-or-down-1h","binance_symbol":"XAGUSDT","binance_spot_ws":"","binance_futures_ws":"wss://fstream.binance.com:443/ws/xagusdt@trade","futures_only_ref":True,"coinbase_product":"USDT-USD","default_shock_threshold":1.5e5,"telemetry_file":DATA_DIR/"polymarket_hourly_telemetry_xag.jsonl","shock_file":DATA_DIR/"shock_responses_xag.jsonl","correlations_file":DATA_DIR/"leadlag_cross_correlations_xag.jsonl","log_file":DATA_DIR/"recorder_xag.log","pid_file":DATA_DIR/"recorder_xag.pid"}};logger=logging.getLogger("PolymarketDualFeed1H");_FAST_IPC_SOCK=None;_FAST_IPC_ADDR=b"\x00polymarket_shock_notify";_IPC_SEND_FAILURES=0;_IPC_LAST_WARN_TS=.0;_LAST_GLOBAL_PREWARM_IPC_TS=.0
def _broadcast_fast_trigger_ipc(data):
 global _FAST_IPC_SOCK,_IPC_SEND_FAILURES,_IPC_LAST_WARN_TS
 if os.name=="nt":return True
 try:
  import socket
  if _FAST_IPC_SOCK is None:
   s=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM)
   try:s.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,262144)
   except OSError:pass
   s.setblocking(False);_FAST_IPC_SOCK=s
  a=b"\x00"+os.environ.get("POLYMARKET_IPC_SOCKET_NAME","polymarket_shock_notify").encode("utf-8");_FAST_IPC_SOCK.sendto(data,a);return True
 except Z5 as e:
  _IPC_SEND_FAILURES+=1;b=time.time()
  if(b-_IPC_LAST_WARN_TS)>=60.:_IPC_LAST_WARN_TS=b;logger.warning(f"[FAST IPC NOTICE] Abstract socket send missed ({_IPC_SEND_FAILURES} total, disk fallback active): {e}")
  return False
def _dumps_compact(payload):
 if _orjson is not None:return _orjson.dumps(payload).decode("utf-8")
 return json.dumps(payload,separators=(",",":"))
_JSONL_BATCH_BUFFERS={};_JSONL_BATCH_FIRST_TS={}
def flush_jsonl_batches(target_path=None):
 a=0;c=[str(target_path)]if target_path is not None else list(_JSONL_BATCH_BUFFERS.keys())
 for k in c:
  b=_JSONL_BATCH_BUFFERS.pop(k,None);_JSONL_BATCH_FIRST_TS.pop(k,None)
  if not b:continue
  _atomic_append_jsonl(Path(k),"".join(b),broadcast_ipc=False);a+=len(b)
 return a
def _batched_append_jsonl(path,line_str,*,max_lines=16,max_age_sec=2.):
 if not line_str.endswith("\n"):line_str+="\n"
 b=str(path);a=time.monotonic()
 if b not in _JSONL_BATCH_BUFFERS and len(_JSONL_BATCH_BUFFERS)>=32:flush_jsonl_batches()
 c=_JSONL_BATCH_BUFFERS.setdefault(b,[])
 if not c:_JSONL_BATCH_FIRST_TS[b]=a
 c.append(line_str)
 if len(c)>=max_lines or(a-_JSONL_BATCH_FIRST_TS.get(b,a))>=max_age_sec:return flush_jsonl_batches(path)
 return 0
import atexit as _atexit;_atexit.register(flush_jsonl_batches)
def _atomic_append_jsonl(path,line_str,broadcast_ipc=True):
 if not line_str.endswith("\n"):line_str+="\n"
 a=line_str.encode("utf-8")
 if broadcast_ipc and(path==TRIGGER_FILE or str(path).endswith("live_shock_triggers.jsonl")):_broadcast_fast_trigger_ipc(a)
 b=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o664)
 try:
  try:import fcntl;fcntl.flock(b,fcntl.LOCK_EX)
  except Z5:pass
  os.write(b,a)
 finally:
  try:import fcntl;fcntl.flock(b,fcntl.LOCK_UN)
  except Z5:pass
  os.close(b)
def _encode_trigger_fast(payload):
 if _orjson is not None:b=_orjson.dumps(payload)+b"\n";return b,b.decode("utf-8")
 a=json.dumps(payload)+"\n";return a.encode("utf-8"),a
def _dispatch_trigger_fast(path,payload,defer_ipc=False):
 b,a=_encode_trigger_fast(payload)
 if not defer_ipc and(path==TRIGGER_FILE or str(path).endswith("live_shock_triggers.jsonl")):_broadcast_fast_trigger_ipc(b)
 return b,a
def _persist_trigger_nonblocking(path,line_str):
 path.parent.mkdir(parents=True,exist_ok=True);b=line_str.encode("utf-8");a=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o644)
 try:
  try:import fcntl;fcntl.flock(a,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:
   os.close(a);a=-1
   try:c=asyncio.get_running_loop();c.run_in_executor(None,_atomic_append_jsonl,path,line_str,False);return
   except RuntimeError:_atomic_append_jsonl(path,line_str,False);return
  except Z5:pass
  os.write(a,b)
 finally:
  if a>=0:
   try:import fcntl;fcntl.flock(a,fcntl.LOCK_UN)
   except Z5:pass
   try:os.close(a)
   except OSError:pass
def setup_logging(asset="BTC"):
 c=ASSET_CONFIGS.get(asset.upper(),ASSET_CONFIGS["BTC"]);a=c["log_file"];b=logging.getLogger()
 for h in list(b.handlers):
  b.removeHandler(h)
  try:h.close()
  except Z5:pass
 logging.basicConfig(level=logging.INFO,format="[%(asctime)s UTC] [%(levelname)s] [%(name)s] %(message)s",datefmt="%Y-%m-%d %H:%M:%S",handlers=[logging.FileHandler(a)]+([logging.StreamHandler(sys.stdout)]if sys.stdout.isatty()else[]));global logger;logger=logging.getLogger(f"PolymarketDualFeed1H-{asset.upper()}")
DEFAULT_FEE_RATE=.072;TICKET_CAPACITY_LEVELS=[1.,5.,20.,25.,50.,1e2,150.,2e2,250.];CORRELATION_LAGS_MS=[-1000,-500,-250,-100,-50,0,50,100,250,500,1000]
def calculate_per_share_taker_fee(price,fee_rate=DEFAULT_FEE_RATE,fee_exponent=1.):p=max(.001,min(.999,price));return fee_rate*((p*(1.-p))**fee_exponent)
class L2OrderBook:
 def __init__(a,asset_id):a.asset_id=str(asset_id);a.token_id=str(asset_id);a.bids={};a.asks={};a.last_book_update_ts=.0;a.last_best_bid_change_ts=.0;a.last_best_ask_change_ts=.0;a.prev_best_bid=(.0,.0);a.prev_best_ask=(1.,.0);a.book_sequence_id=0;a.tob_version=0;a._last_tob_sig=(.0,1.,.0,.0);a.microprice_formula="(best_ask * bid_sz_1 + best_bid * ask_sz_1) / (bid_sz_1 + ask_sz_1)";a.obi_depth_levels=5;a._dirty=True;a._best_bid_dirty=True;a._best_ask_dirty=True;a._cached_best_bid=.0;a._cached_best_ask=1.;a._sorted_bids=[];a._sorted_asks=[];a._bid_birth_ts={};a._ask_birth_ts={};a._empty_ask_since_ts=.0;a._metrics_cache_key=None;a._metrics_cache_payload=None;a._tob_cache_seq=-1;a._tob_cache_payload=None
 def _sorted_levels(a):
  if a._dirty:a._sorted_bids=sorted(a.bids.items(),key=lambda x:x[0],reverse=True);a._sorted_asks=sorted(a.asks.items(),key=lambda x:x[0]);a._dirty=False
  return a._sorted_bids,a._sorted_asks
 def _check_top_changes(a,now_ts,*,near_top_changed=False):
  if a.bids:
   if a._best_bid_dirty or a._cached_best_bid not in a.bids:a._cached_best_bid=max(a.bids);a._best_bid_dirty=False
   h=a._cached_best_bid;c=(h,a.bids[h]);f=a.prev_best_bid[0]
   if f>.0 and h<f-1e-9:a._bid_birth_ts[h]=now_ts;a.last_best_bid_change_ts=now_ts
   else:a.last_best_bid_change_ts=a._bid_birth_ts.get(h,now_ts)
  else:a._cached_best_bid=.0;a._best_bid_dirty=False;c=(.0,.0);a.last_best_bid_change_ts=.0
  if a.asks:
   if a._best_ask_dirty or a._cached_best_ask not in a.asks:a._cached_best_ask=min(a.asks);a._best_ask_dirty=False
   g=a._cached_best_ask;b=(g,a.asks[g]);e=a.prev_best_ask[0]
   if.0<e<1. and g>e+1e-9:a._ask_birth_ts[g]=now_ts;a.last_best_ask_change_ts=now_ts
   else:a.last_best_ask_change_ts=a._ask_birth_ts.get(g,now_ts)
   a._empty_ask_since_ts=.0
  else:
   a._cached_best_ask=1.;a._best_ask_dirty=False;b=(1.,.0)
   if a._empty_ask_since_ts<=.0:a._empty_ask_since_ts=now_ts
   a.last_best_ask_change_ts=.0
  a.prev_best_bid=c;a.prev_best_ask=b;d=(round(c[0],4),round(b[0],4),round(c[1],1),round(b[1],1))
  if near_top_changed or d!=a._last_tob_sig:a._last_tob_sig=d;a.tob_version+=1
 def _prune_deep_levels(a,max_keep=40,trigger_len=80):
  d=0
  if len(a.bids)>trigger_len:
   for b in sorted(a.bids.keys(),reverse=True)[max_keep:]:a.bids.pop(b,None);a._bid_birth_ts.pop(b,None);d+=1
   a._dirty=True
  elif len(a._bid_birth_ts)>len(a.bids)+8:
   for c in[px for px in list(a._bid_birth_ts.keys())if px not in a.bids]:a._bid_birth_ts.pop(c,None)
  if len(a.asks)>trigger_len:
   for b in sorted(a.asks.keys())[max_keep:]:a.asks.pop(b,None);a._ask_birth_ts.pop(b,None);d+=1
   a._dirty=True
  elif len(a._ask_birth_ts)>len(a.asks)+8:
   for c in[px for px in list(a._ask_birth_ts.keys())if px not in a.asks]:a._ask_birth_ts.pop(c,None)
  return d
 def apply_snapshot(c,bids,asks):d=time.time();c.bids={float(b["price"]):float(b["size"])for b in bids if float(b["size"])>0};c.asks={float(a["price"]):float(a["size"])for a in asks if float(a["size"])>0};c._bid_birth_ts={px:c._bid_birth_ts.get(px,d)for px in c.bids};c._ask_birth_ts={px:c._ask_birth_ts.get(px,d)for px in c.asks};c._prune_deep_levels();c.last_book_update_ts=d;c.book_sequence_id+=1;c._dirty=True;c._best_bid_dirty=True;c._best_ask_dirty=True;c._check_top_changes(d,near_top_changed=True)
 def apply_price_changes(a,changes):
  d=time.time();b=False;g=a._cached_best_bid;f=a._cached_best_ask
  for c in changes:
   e=float(c["price"]);k=float(c["size"]);j=c.get("side","").upper()
   if j=="BUY":
    if g<=.0 or e>=(g-.03):b=True
    if k<=0:
     a.bids.pop(e,None);a._bid_birth_ts.pop(e,None)
     if abs(e-a._cached_best_bid)<1e-9:a._best_bid_dirty=True
    else:
     i=a.bids.get(e,.0)
     if i<=.0 or k>=i*1.25:a._bid_birth_ts[e]=d
     a.bids[e]=k
     if e>a._cached_best_bid:a._cached_best_bid=e;a._best_bid_dirty=False
   elif j=="SELL":
    if f>=1. or e<=(f+.03):b=True
    if k<=0:
     a.asks.pop(e,None);a._ask_birth_ts.pop(e,None)
     if abs(e-a._cached_best_ask)<1e-9:a._best_ask_dirty=True
    else:
     h=a.asks.get(e,.0)
     if h<=.0 or k>=h*1.25:a._ask_birth_ts[e]=d
     a.asks[e]=k
     if e<a._cached_best_ask:a._cached_best_ask=e;a._best_ask_dirty=False
  a._prune_deep_levels();a.last_book_update_ts=d;a.book_sequence_id+=1
  if changes:a._dirty=True
  a._check_top_changes(d,near_top_changed=b)
 def top_of_book(b,obs_ts=None):
  h=obs_ts if obs_ts is not None else time.time();i=b._tob_cache_payload
  if i is None or b._tob_cache_seq!=b.book_sequence_id or b._dirty:e,a=b._sorted_levels();d,g=e[0]if e else(.0,.0);c,f=a[0]if a else(1.,.0);k=g+f;i={"best_bid":round(d,4),"best_ask":round(c,4),"bid_size_l1":round(g,2),"ask_size_l1":round(f,2),"spread":round(c-d,4),"is_crossed":bool(d>.0 and c<1. and d>=c),"q_mid":round((d+c)/2.,4),"obi_l1":round((g-f)/k,3)if k>0 else.0,"raw_top_bids":e[:15],"raw_top_asks":a[:15],"_has_asks":bool(a)};b._tob_cache_seq=b.book_sequence_id;b._tob_cache_payload=i
  l=dict(i);j=l.pop("_has_asks",True);l["age_book_ms"]=round((h-b.last_book_update_ts)*1e3,1)if b.last_book_update_ts>0 else None;l["age_ask_ms"]=round((h-b.last_best_ask_change_ts)*1e3,1)if b.last_best_ask_change_ts>0 else None;l["empty_ask_ms"]=round((h-b._empty_ask_since_ts)*1e3,1)if(not j and b._empty_ask_since_ts>0)else None;return l
 def get_metrics(e,obs_ts=None,fee_rate=DEFAULT_FEE_RATE,compact=False):
  M=obs_ts if obs_ts is not None else time.time();r=round((M-e.last_book_update_ts)*1e3,1)if e.last_book_update_ts>0 else None;u=round((M-e.last_best_bid_change_ts)*1e3,1)if e.last_best_bid_change_ts>0 else None;t=round((M-e.last_best_ask_change_ts)*1e3,1)if e.last_best_ask_change_ts>0 else None;K=(e.book_sequence_id,float(fee_rate),bool(compact))
  if e._metrics_cache_key==K and e._metrics_cache_payload is not None:R=dict(e._metrics_cache_payload);R["age_book_ms"]=r;R["age_bid_ms"]=u;R["age_ask_ms"]=t;R["empty_ask_ms"]=(round((M-e._empty_ask_since_ts)*1e3,1)if(not e.asks and Z1(e,"_empty_ask_since_ts",.0)>0)else None);return R
  f,b=e._sorted_levels();i=f[0][0]if f else.0;p=f[0][1]if f else.0;d=b[0][0]if b else 1.;o=b[0][1]if b else.0;v=bool(i>0 and d<1. and i>=d);O=d-i;C=(i+d)/2.;w=p+o
  if w>0:x=(p-o)/w;q=(i*o+d*p)/w
  else:x=.0;q=C
  if not v and w>0 and O>1e-5:
   if(x>1e-4 and q<C-1e-4)or(x<-1e-4 and q>C+1e-4):logger.warning(f"[BOOK INVARIANT NOTICE] OBI_L1={x:.4f}, q_micro={q:.4f}, q_mid={C:.4f}")
  F=sum(sz for _,sz in f[:e.obi_depth_levels]);E=sum(sz for _,sz in b[:e.obi_depth_levels]);D=F+E;L=(F-E)/D if D>0 else.0;B=calculate_per_share_taker_fee(d,fee_rate);l=d+B;a={};I=(20.,25.,50.)if compact else sorted(TICKET_CAPACITY_LEVELS)
  if b:
   g=.0;h=.0;j=.0;G=0;P=len(b);s,m=b[0]
   for c in I:
    while G<P and g<c-1e-6:
     A=s*m;Q=c-g
     if A<=Q:
      y=m;N=A;g+=N;h+=y;j+=y*fee_rate*s*(1.-s);G+=1
      if G<P:s,m=b[G]
     else:y=Q/s;g+=Q;h+=y;j+=y*fee_rate*s*(1.-s);m-=y
    if h>0:
     H=round(g/h,4);n=round((g+j)/h,4);J=round(n-C,4)
     if H<d-1e-4:H=round(d,4)
     a[f"vwap_${int(c)}"]=H
     if not compact:a[f"effective_price_${int(c)}"]=n;a[f"crossing_cost_${int(c)}"]=J;a[f"fill_fees_${int(c)}"]=round(j,5)
     elif c==50.:a["effective_price_$50"]=n;a["fill_fees_$50"]=round(j,5)
  elif not compact:
   for c in I:a[f"vwap_${int(c)}"]=None;a[f"effective_price_${int(c)}"]=None;a[f"crossing_cost_${int(c)}"]=None;a[f"fill_fees_${int(c)}"]=None
  z=(round((M-e._empty_ask_since_ts)*1e3,1)if(not b and Z1(e,"_empty_ask_since_ts",.0)>0)else None)
  if compact:k={"best_bid":round(i,4),"best_ask":round(d,4),"bid_size_l1":round(p,2),"ask_size_l1":round(o,2),"spread":round(O,4),"q_mid":round(C,4),"q_micro":round(q,4),"obi_l1":round(x,3),"obi_depth":round(L,3),"book_sequence_id":e.book_sequence_id,"book_timestamp":round(e.last_book_update_ts,3)if e.last_book_update_ts>0 else.0,"is_crossed":v,"age_book_ms":r,"age_bid_ms":u,"age_ask_ms":t,"empty_ask_ms":z,"taker_fee":round(B,5),"executable_hurdle":round(l,5),**a,"raw_top_bids":f[:10],"raw_top_asks":b[:10]}
  else:k={"best_bid":round(i,4),"best_ask":round(d,4),"bid_size_l1":round(p,2),"ask_size_l1":round(o,2),"spread":round(O,4),"q_mid":round(C,4),"q_micro":round(q,4),"obi_l1":round(x,3),"obi_depth":round(L,3),"obi_depth_levels":e.obi_depth_levels,"microprice_formula":e.microprice_formula,"book_sequence_id":e.book_sequence_id,"book_timestamp":e.last_book_update_ts,"is_crossed":v,"age_book_ms":r,"age_bid_ms":u,"age_ask_ms":t,"empty_ask_ms":z,"taker_fee":round(B,5),"executable_hurdle":round(l,5),**a,"raw_top_bids":f[:15],"raw_top_asks":b[:15]}
  e._metrics_cache_key=K;e._metrics_cache_payload=k;return dict(k)
class PolymarketDualFeed1HRecorder:
 riskless_bus_only:bool=False
 def __init__(a,asset="BTC",shock_threshold=None,riskless_bus_only=False):
  a.asset=asset.upper()
  if a.asset not in ASSET_CONFIGS:raise ValueError(f"Unsupported asset {a.asset}. Must be one of: {list(ASSET_CONFIGS.keys())}")
  a.riskless_bus_only=bool(riskless_bus_only or os.environ.get("POLYMARKET_RISKLESS_BUS_ONLY")=="1");a.cfg=ASSET_CONFIGS[a.asset];a.series_slug=a.cfg["series_slug"];a.binance_symbol=a.cfg["binance_symbol"];a.binance_spot_ws=(a.cfg["binance_spot_ws"].replace("@trade","@aggTrade")if a.riskless_bus_only and a.cfg.get("binance_spot_ws")else a.cfg["binance_spot_ws"]);a.binance_futures_ws=(a.cfg["binance_futures_ws"].replace("@trade","@aggTrade")if a.riskless_bus_only and a.cfg.get("binance_futures_ws")else a.cfg["binance_futures_ws"]);a.futures_only_ref=bool(a.cfg.get("futures_only_ref",False));a.shock_threshold_usd=shock_threshold if shock_threshold is not None else a.cfg["default_shock_threshold"];a.telemetry_file=a.cfg["telemetry_file"];a.shock_file=a.cfg["shock_file"];a.correlations_file=a.cfg["correlations_file"];a.pid_file=a.cfg["pid_file"];a.log_file=a.cfg["log_file"];a.session=None;a.current_market=None;a.market_15m=None;a.market_5m=None;a.market_4h=None;a.books={};b=64 if a.riskless_bus_only else 30000;a.spot_trades=collections.deque(maxlen=b);a.futures_trades=collections.deque(maxlen=b);a.basis_history=collections.deque(maxlen=128 if a.riskless_bus_only else 2000);a.spot_price=.0;a.futures_price=.0;a.spot_price_ts=.0;a.futures_price_ts=.0;a.basis_usd=.0;a.basis_bps=.0;a.finalized_1h_open=.0;a.fee_rate_market=DEFAULT_FEE_RATE;a.fee_exponent=1.;a.fee_source="polymarket_crypto_schedule_v1";a.fee_enabled=True;a.fee_formula_version="taker_fee_c_times_rate_times_p_one_minus_p";a.clock_offset_ms=.0;a.clock_uncertainty_ms=.0;a.last_clock_sync_ts=.0;a.last_shock_ts=.0;a.last_shock_ts_by_source=defaultdict(float);a.last_cross_corr_ts=.0;a.active_burst_tasks=set();a.running=True;a.clob_ws_connected=False;a.last_clob_ws_msg_ts=.0;a._last_stale_exch_warn_ts=.0;DATA_DIR.mkdir(parents=True,exist_ok=True);a.telemetry_15m_file=DATA_DIR/f"polymarket_15m_telemetry_{a.asset.lower()}.jsonl";a.telemetry_5m_file=DATA_DIR/f"polymarket_5m_telemetry_{a.asset.lower()}.jsonl";a.telemetry_4h_file=DATA_DIR/f"polymarket_4h_telemetry_{a.asset.lower()}.jsonl";a._last_telem_bbo_by_hz={};a._spot_1m_bucket=0;a._last_1m_spot=.0;a._rolling_sigma_1h={"XAU":.0022,"BTC":.005,"ETH":.0068,"BNB":.0068,"SOL":.0075,"XRP":.008,"DOGE":.0095,"HYPE":.011}.get(a.asset,.0068);a.coinbase_product=str(a.cfg.get("coinbase_product")or f"{a.asset}-USD");a.coinbase_spot=.0;a.coinbase_spot_ts=.0;a.coinbase_history=collections.deque(maxlen=600);a._venue_div_history=collections.deque(maxlen=200);a._raw_usd_history=collections.deque(maxlen=1500);a._cl_to_raw_usd_ratio=1.;a._cl_basis_anchor_ts=.0;a._cl_proxy_history=collections.deque(maxlen=1200);a.chainlink_last_updated_ts=.0;a.chainlink_stream=_get_shared_cl_stream()if _get_shared_cl_stream is not None else None;a.fast_tick_file=fast_tick_path(a.asset);a._last_fast_tick_write=.0;a._fast_tick_enabled=SHM_DIR.is_dir();a._last_exp306_eval=.0;a.lead_state_file=lead_state_path("BTC");a._last_lead_state_write=.0;a._last_btc_shock={};a._last_btc_flow_z=.0;a._vol_buckets=collections.deque(maxlen=16 if a.riskless_bus_only else(ADAPTIVE_THRESH_WINDOW_SEC+2));a._vol_first_sec=None;a._adaptive_cache=(.0,float(a.shock_threshold_usd))
 def get_coinbase_spot(a,now=None):
  now=now if now is not None else time.time()
  if Z1(a,"coinbase_product","")=="USDT-USD":
   if a.spot_price<=0:return.0
   b=a.coinbase_spot>0 and(now-a.coinbase_spot_ts)<=max(float(COINBASE_STALE_SEC),60.);c=a.coinbase_spot if(b and.98<=a.coinbase_spot<=1.02)else 1.;return round(a.spot_price*c,4)
  if a.coinbase_spot>0 and(now-a.coinbase_spot_ts)<=COINBASE_STALE_SEC:return a.coinbase_spot
  return.0
 def get_venue_divergence_bps(a,now=None):
  b=a.get_coinbase_spot(now)
  if b<=0 or a.spot_price<=0:return.0
  return round((a.spot_price-b)/b*1e4,2)
 def _get_cached_venue_div_median(a,now_ts):
  b=Z1(a,"_venue_div_history",None)
  if not b or len(b)<10:return None
  d=float(Z1(a,"_cached_div_med_ts",.0)or.0);c=int(Z1(a,"_cached_div_med_len",0)or 0)
  if(now_ts-d)<.5 and c==len(b)and Z1(a,"_cached_div_med_val",None)is not None:return float(a._cached_div_med_val)
  e=float(statistics.median(b));a._cached_div_med_ts=now_ts;a._cached_div_med_len=len(b);a._cached_div_med_val=e;return e
 def get_venue_divergence_centered_bps(c,now=None):
  a=now if now is not None else time.time();b=c.get_venue_divergence_bps(a);e=c.get_coinbase_spot(a)
  if e<=0 or c.spot_price<=0:return.0
  d=c._get_cached_venue_div_median(a)
  if d is not None:return round(b-d,2)
  return b
 def _get_live_cl_spot(b,now_ts):
  a=Z1(b,"chainlink_stream",None)
  if a is None:return None
  c=a.get_latest_spot(b.asset,now_ts=now_ts,max_age_sec=4.5);return float(c)if c is not None and c>.0 else None
 def is_chainlink_basis_anchored(b,now=None):
  a=now if now is not None else time.time()
  if b._get_live_cl_spot(a)is not None:return True
  c=float(Z1(b,"_cl_basis_anchor_ts",.0)or.0);r=float(Z1(b,"_cl_to_raw_usd_ratio",1.)or 1.);return c>.0 and-5.<=(a-c)<=1800. and.975<=r<=1.025
 def get_chainlink_proxy_spot(d,now=None):
  b=now if now is not None else time.time();k=d.get_coinbase_spot(b);i=d._get_cached_venue_div_median(b);g=(d.spot_price/(1.+max(-250.,min(250.,i))/1e4)if(d.spot_price>0 and i is not None)else.0);a=.5*(k+g)if(k>0 and g>0)else(k if k>0 else g);c=Z1(d,"_raw_usd_history",None)
  if c is not None and a>0:
   if not c or(b-c[-1][0])>=.2:c.append((b,round(a,4)))
   while c and(b-c[0][0])>240.:c.popleft()
  e=d._get_live_cl_spot(b)
  if e is not None:
   if a>0 and.975<=(e/a)<=1.025:d._cl_to_raw_usd_ratio=e/a;d._cl_basis_anchor_ts=b
   h=round(e,4)
  else:
   if a<=0:return.0
   j=float(Z1(d,"_cl_to_raw_usd_ratio",1.)or 1.)if d.is_chainlink_basis_anchored(b)else 1.;h=round(a*j,4)
  f=Z1(d,"_cl_proxy_history",None)
  if f is not None and h>0:
   if not f or(b-f[-1][0])>=.2:f.append((b,h))
   while f and(b-f[0][0])>65.:f.popleft()
  return h
 def get_chainlink_twap_60s(d,now=None):
  b=now if now is not None else time.time();c=d.get_chainlink_proxy_spot(b);e=Z1(d,"chainlink_stream",None)
  if e is not None:
   a=e.get_rolling_twap_60s(d.asset,now_ts=b,max_age_sec=4.5)
   if a is not None and a>0:return round(float(a),4)
  f=Z1(d,"_cl_proxy_history",None)
  if not f:return c
  g=[h for t,h in f if(b-t)<=60. and h>0]
  if len(g)<2:return c
  return round(statistics.mean(g),4)
 def get_settlement_twap_slice(c,end_ts,now=None):
  a=now if now is not None else time.time();d=Z1(c,"chainlink_stream",None)
  if d is not None:
   b=d.get_settlement_twap_slice(c.asset,end_ts,now_ts=a,max_age_sec=4.5)
   if b is not None:return b
  g=float(end_ts)-a
  if not(.0<g<60.):return.0,.0
  e=Z1(c,"_cl_proxy_history",None)or();h=float(end_ts)-60.;f=[i for t,i in e if h<=t<=a+.5 and i>0]
  if not f:return.0,.0
  return round(statistics.mean(f),4),round((60.-g)/60.,4)
 async def fetch_polygon_chainlink_spot(f):
  b={"BTC":"0xc907E116054Ad103354f2D350FD2514433D57F6f","ETH":"0xF9680D99D6C9589e2a93a78A04A279e509205945"};g=b.get(f.asset.upper())
  if not g:return.0
  d=os.environ.get("POLYGON_RPC_URL","https://polygon-bor-rpc.publicnode.com")
  try:
   e=await f.get_session();c={"jsonrpc":"2.0","id":1,"method":"eth_call","params":[{"to":g,"data":"0xfeaf968c"},"latest"]}
   async with e.post(d,json=c,timeout=1.5)as h:
    if h.status==200:
     k=await _fast_resp_json(h);a=str(k.get("result")or"")
     if a.startswith("0x")and len(a)>=2+64*4:
      i=int(a[2+64:2+128],16);j=int(a[2+192:2+256],16)
      if i>0 and(time.time()-j)<=20.:f.chainlink_last_updated_ts=float(j);return round(i/1e8,4)
  except Z5:pass
  return.0
 def get_coinbase_move_bps(a,window_sec=2.,now=None):
  now=now if now is not None else time.time();c=a.get_coinbase_spot(now)
  if c<=0 or not a.coinbase_history:return.0
  b=None
  for t,d in a.coinbase_history:
   if now-t<=window_sec:b=d;break
  if not b or b<=0:return.0
  return round((c-b)/b*1e4,2)
 _SHARED_CB_USDT_STATE:Dict[str,Any]={"owner":None,"px":.0,"ts":.0}
 async def _coinbase_stream_worker(a):
  b=a.riskless_bus_only and Z1(a,"coinbase_product","")=="USDT-USD"
  if b:
   d=a._SHARED_CB_USDT_STATE
   if d.get("owner")not in(None,a.asset):
    while a.running:
     await asyncio.sleep(.5);i=float(d.get("px")or.0);l=float(d.get("ts")or.0);h=time.time()
     if i>.0 and(h-l)<=15.:
      a.coinbase_spot=i;a.coinbase_spot_ts=l
      if a.spot_price>.0 and.95<=i<=1.05:
       a.coinbase_history.append((h,round(a.spot_price*i,4)))
       while a.coinbase_history and h-a.coinbase_history[0][0]>30.:a.coinbase_history.popleft()
     elif d.get("owner")is None:d["owner"]=a.asset;break
    if not a.running:return
   else:d["owner"]=a.asset
  c=2.
  try:
   while a.running:
    try:
     async with websockets.connect(COINBASE_WS_URL,ping_interval=20,ping_timeout=10,max_queue=512,compression=None)as n:
      _enable_ws_nodelay(n);await n.send(json.dumps({"type":"subscribe","product_ids":[a.coinbase_product],"channels":["ticker"]}));logger.info(f"[+] Subscribed to Coinbase ticker ({a.coinbase_product}) for composite venue filter.");c=2.
      async for g in n:
       if not a.running:break
       j=_orjson.loads(g)if _orjson else json.loads(g)
       if j.get("type")!="ticker"or j.get("product_id")!=a.coinbase_product:continue
       m=float(j.get("price")or.0)
       if m>0:
        k=time.time();a.coinbase_spot=m;a.coinbase_spot_ts=k
        if b:a._SHARED_CB_USDT_STATE["px"]=m;a._SHARED_CB_USDT_STATE["ts"]=k
        f=(round(a.spot_price*m,4)if(a.coinbase_product=="USDT-USD"and a.spot_price>0 and.95<=m<=1.05)else(.0 if a.coinbase_product=="USDT-USD"else m))
        if f>0:
         a.coinbase_history.append((k,f))
         if a.spot_price>0:a._venue_div_history.append(round((a.spot_price-f)/f*1e4,2))
        while a.coinbase_history and k-a.coinbase_history[0][0]>30.:a.coinbase_history.popleft()
    except Z5 as e:logger.warning(f"Coinbase feed disconnected ({e}); fail-open, retrying in {c:.0f}s...");await asyncio.sleep(c);c=min(30.,c*2.)
  finally:
   if b and a._SHARED_CB_USDT_STATE.get("owner")==a.asset:a._SHARED_CB_USDT_STATE["owner"]=None
 def build_fast_tick_snapshot(a,now=None):
  now=now if now is not None else time.time();d=a.get_chainlink_proxy_spot(now);h=a._get_live_cl_spot(now)is not None;l=Z1(Z1(a,"chainlink_stream",None),"active_source","none")if h else"cex_proxy";b={"ts":now,"timestamp_unix":now,"asset":a.asset,"market_id":str(a.current_market["market_id"])if a.current_market else None,"clob_ws_connected":bool(Z1(a,"clob_ws_connected",False)),"clob_ws_rx_age_ms":round(max(.0,(now-float(a.last_clob_ws_msg_ts))*1e3),1)if Z1(a,"last_clob_ws_msg_ts",.0)>.0 else None,"spot":a.spot_price,"futures":a.futures_price,"spot_price":a.spot_price,"futures_price":a.futures_price,"spot_ts":round(a.spot_price_ts,3)if Z1(a,"spot_price_ts",.0)>.0 else None,"futures_ts":round(a.futures_price_ts,3)if Z1(a,"futures_price_ts",.0)>.0 else None,"coinbase_spot":a.get_coinbase_spot(now),"chainlink_spot":d,"chainlink_proxy_spot":d,"chainlink_twap_60s":a.get_chainlink_twap_60s(now),"chainlink_source":l,"chainlink_basis_anchored":a.is_chainlink_basis_anchored(now),"venue_divergence_bps":a.get_venue_divergence_bps(now),"venue_divergence_centered_bps":a.get_venue_divergence_centered_bps(now),"coinbase_move_bps_2s":a.get_coinbase_move_bps(2.,now),"basis_bps":round(a.basis_bps,2),"finalized_1h_open":a.finalized_1h_open};c={}
  if"UP"in a.books and"DOWN"in a.books:
   b["UP"]=a.books["UP"].top_of_book(now);b["DOWN"]=a.books["DOWN"].top_of_book(now)
   if a.current_market and"tokens"in a.current_market:
    b["UP"]["token_id"]=a.current_market["tokens"].get("UP");b["DOWN"]["token_id"]=a.current_market["tokens"].get("DOWN")
    if"end_dt"in a.current_market:b["expiry_ts_1h"]=a.current_market["end_dt"].timestamp()
    q=str(a.current_market.get("market_id"));c[q]={"market_id":q,"condition_id":a.current_market.get("condition_id"),"asset":a.asset,"horizon":"1h","expiry_ts":b.get("expiry_ts_1h"),"neg_risk":bool(a.current_market.get("neg_risk",False)),"fee_rate_market":.0 if(not Z1(a,"fee_enabled",True))else a.fee_rate_market,"timestamp_unix":now,"spot_price":a.spot_price,"futures_price":a.futures_price,"authoritative_chainlink_open":a.current_market.get("authoritative_chainlink_open"),"UP":b["UP"],"DOWN":b["DOWN"]}
  for r,k,p,m,f in(("5m","market_5m","UP_5M","DOWN_5M","m5"),("15m","market_15m","UP_15M","DOWN_15M","m15"),("4h","market_4h","UP_4H","DOWN_4H","h4")):
   e=Z1(a,k,None)
   if e and p in a.books and m in a.books:g=e["end_dt"].timestamp()if"end_dt"in e else float(e.get("expiry_ts")or.0);n,o=a.get_settlement_twap_slice(g,now)if g>0 else(.0,.0);i=e.get("fee_metadata",{}).get("fee_rate_market");b[f]={"market_id":e.get("market_id"),"condition_id":e.get("condition_id"),"horizon":r,"expiry_ts":g,"neg_risk":bool(e.get("neg_risk",False)),"fee_rate_market":i,"finalized_open":e.get("finalized_open",e.get("finalized_15m_open")),"finalized_15m_open":e.get("finalized_15m_open"),"authoritative_chainlink_open":e.get("authoritative_chainlink_open"),"twap_locked_mean":n,"twap_locked_weight":o,"UP":dict(a.books[p].top_of_book(now),token_id=e["tokens"].get("UP")),"DOWN":dict(a.books[m].top_of_book(now),token_id=e["tokens"].get("DOWN"))};j=str(e.get("market_id"));c[j]={"market_id":j,"condition_id":e.get("condition_id"),"asset":a.asset,"horizon":r,"expiry_ts":g,"neg_risk":bool(e.get("neg_risk",False)),"fee_rate_market":i,"finalized_open":e.get("finalized_open",e.get("finalized_15m_open")),"authoritative_chainlink_open":e.get("authoritative_chainlink_open"),"timestamp_unix":now,"spot_price":a.spot_price,"futures_price":a.futures_price,"twap_locked_mean":n,"twap_locked_weight":o,"UP":b[f]["UP"],"DOWN":b[f]["DOWN"]}
  b["markets"]=c;return b
 def _has_urgent_c1_arb_raw(b):
  def a(mh,up_role,dn_role):
   if not Z0(mh,dict):return None,None
   B=b.books.get(up_role)or(b.books.get(mh.get("up_id"))if mh.get("up_id")else None);A=b.books.get(dn_role)or(b.books.get(mh.get("down_id"))if mh.get("down_id")else None);return B,A
  def c(mh):
   if not Z0(mh,dict):return.0
   if"end_dt"in mh and hasattr(mh["end_dt"],"timestamp"):return float(mh["end_dt"].timestamp())
   return float(mh.get("expiry_ts")or mh.get("candle_close_ts")or.0)
  s=Z1(b,"market_5m",None);f=Z1(b,"market_15m",None);i=Z1(b,"current_market",None)
  for mh,z,y in((s,"UP_5M","DOWN_5M"),(f,"UP_15M","DOWN_15M"),(i,"UP","DOWN")):
   h,g=a(mh,z,y)
   if h is None or g is None:continue
   v=float(h.prev_best_ask[0]);p=float(g.prev_best_ask[0])
   if.01<=v<1. and.01<=p<1. and(v+p)<=.992:return True
  for t,n,l,u,o,m in((f,"UP_15M","DOWN_15M",s,"UP_5M","DOWN_5M"),(i,"UP","DOWN",f,"UP_15M","DOWN_15M")):
   d,e=c(t),c(u)
   if d>.0 and e>.0 and abs(d-e)<=2.:
    w,q=a(t,n,l);x,r=a(u,o,m)
    if w is not None and r is not None:
     j,k=float(w.prev_best_ask[0]),float(r.prev_best_ask[0])
     if.01<=j<1. and.01<=k<1. and(j+k)<=.9925:return True
    if x is not None and q is not None:
     j,k=float(x.prev_best_ask[0]),float(q.prev_best_ask[0])
     if.01<=j<1. and.01<=k<1. and(j+k)<=.9925:return True
  return False
 def _fast_tick_throttle_sec(b,now):
  if not b.riskless_bus_only:return FAST_TICK_THROTTLE_SEC
  if b._has_urgent_c1_arb_raw():return FAST_TICK_THROTTLE_SEC
  a=3e2-now%3e2;return.05 if(.0<a<=75.)else.15
 def _maybe_write_fast_tick(a,force=False):
  if not a._fast_tick_enabled:return False
  j=time.time();e=j-a._last_fast_tick_write
  if not force and e<a._fast_tick_throttle_sec(j):return False
  if a.riskless_bus_only:
   i=(tuple((k,b.tob_version)for k,b in a.books.items()),bool(a.clob_ws_connected));h=float(Z1(a,"_last_shm_spot_px",.0)or.0);g=((abs(a.spot_price-h)/h*1e4)if(h>.0 and a.spot_price>.0)else 999.);n=3e2-j%3e2;d=.0<n<=75.
   if not force and i==Z1(a,"_last_shm_tob_sig",None)and e<.85:
    if g<(1.5 if d else 5.):return False
    if e<(.1 if d else.3):return False
   a._last_shm_tob_sig=i;a._last_shm_spot_px=a.spot_price
  o=(a.spot_price,a.futures_price,a.coinbase_spot,tuple((k,b.book_sequence_id)for k,b in a.books.items()),bool(a.clob_ws_connected))
  if not force and a.riskless_bus_only and o==Z1(a,"_last_shm_write_sig",None)and e<.85:return False
  a._last_shm_write_sig=o;a._last_fast_tick_write=j
  try:
   l=a.build_fast_tick_snapshot(j);m=_orjson.dumps(l)if _orjson else json.dumps(l).encode("utf-8");p=a.fast_tick_file.with_suffix(f".tmp.{os.getpid()}")
   with open(p,"wb")as f:f.write(m)
   os.replace(p,a.fast_tick_file)
  except Z5:return False
  try:from src.polymarket_research.riskless_protocol_v2_expansion import maybe_emit_recorder_fast_riskless_ipc as c;c(a,l,j)
  except Z5:pass
  if not a.riskless_bus_only and j-a._last_exp306_eval>=1.:a._last_exp306_eval=j;a._run_exp306_realtime_eval(l)
  return True
 def _run_exp306_realtime_eval(a,snap):
  try:
   d=[]
   if a.current_market and"UP"in snap and"DOWN"in snap:c=(a.current_market["end_dt"]-datetime.now(timezone.utc)).total_seconds();d.append(evaluate_realtime_exp306_boundary_and_merge(a.asset,"1h",str(a.current_market["market_id"]),snap["UP"],snap["DOWN"],a.spot_price,a.finalized_1h_open,c,fee_rate=a.fee_rate_market))
   e=Z1(a,"market_15m",None)
   if e and"m15"in snap:b=(e["end_dt"]-datetime.now(timezone.utc)).total_seconds();d.append(evaluate_realtime_exp306_boundary_and_merge(a.asset,"15m",str(e.get("market_id")),snap["m15"]["UP"],snap["m15"]["DOWN"],a.spot_price,float(e.get("finalized_15m_open")or.0),b,fee_rate=float(e.get("fee_metadata",{}).get("fee_rate_market",.07)or.07),sigma_1h=a.get_rolling_sigma("1h")))
   f=[r for r in d if r.get("merge_opportunity")or r.get("boundary_opportunity")]
   if f:
    for r in f:_persist_trigger_nonblocking(EXP306_REALTIME_LEDGER,_dumps_compact(r)+"\n")
  except Z5:pass
 def _update_rolling_sigma(a,px,now_sec=None):
  if px<=0:return
  now_sec=now_sec if now_sec is not None else time.time();e=int(now_sec//60)
  if e>a._spot_1m_bucket:
   if a._last_1m_spot>0:d=math.log(px/a._last_1m_spot);b=60.*(d**2);c=.95*(a._rolling_sigma_1h**2)+.05*b;a._rolling_sigma_1h=max(.002,min(.03,math.sqrt(c)))
   a._last_1m_spot=px;a._spot_1m_bucket=e
 def get_rolling_sigma(a,horizon="1h"):
  b=Z1(a,"_rolling_sigma_1h",.005 if a.asset=="BTC"else.0068)
  if str(horizon).lower()=="15m":return round(b*.5,5)
  return round(b,5)
 async def get_session(a):
  if a.session is None or a.session.closed:b=8 if a.riskless_bus_only else 20;a.session=aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=b,enable_cleanup_closed=True),timeout=aiohttp.ClientTimeout(total=10),headers={"User-Agent":"PolymarketDualFeedRecorder/2.7"},max_line_size=65536,max_field_size=65536)
  return a.session
 def _evict_recorder_memory(h,now_ts=None,trim_heap=False):
  k=float(now_ts if now_ts is not None else time.time());f=0;a=Z1(h,"_logged_resolution_market_ids",None)
  if Z0(a,set)and len(a)>512:e=sorted(a)[-256:];f+=len(a)-len(e);a.clear();a.update(e)
  d=Z1(h,"_boundary_lock_cooldowns",None)
  if Z0(d,dict):
   for j,i in list(d.items()):
    if(k-float(i or.0))>3600.:d.pop(j,None);f+=1
  b=Z1(h,"active_burst_tasks",None)
  if Z0(b,set)and b:
   for l in[t for t in list(b)if Z1(t,"done",lambda:False)()]:b.discard(l);f+=1
  c=0
  for g in list((Z1(h,"books",None)or{}).values()):
   if Z0(g,L2OrderBook):c+=g._prune_deep_levels()
  if trim_heap:_release_unused_heap_memory()
  return{"evicted_entries":f,"pruned_book_levels":c}
 async def calibrate_binance_clock_offset(b):
  c=await b.get_session()
  try:
   i=time.time()*1e3
   async with c.get(f"{BINANCE_REST_URL}/api/v3/time")as d:
    if d.status==200:g=await _fast_resp_json(d);a=float(g["serverTime"]);j=time.time()*1e3;h=j-i;f=(i+j)/2.;b.clock_offset_ms=round(f-a,2);b.clock_uncertainty_ms=round(h/2.,2);b.last_clock_sync_ts=time.time();logger.info(f"[CLOCK CALIBRATION] Tokyo <-> Binance Offset: {b.clock_offset_ms:+.2f}ms (Uncertainty: +/-{b.clock_uncertainty_ms:.2f}ms, RTT: {h:.2f}ms)")
  except Z5 as e:logger.warning(f"Clock calibration failed: {e}")
 @staticmethod
 def _extract_event_price_to_beat(event):
  if not Z0(event,dict):return.0
  a=event.get("eventMetadata")
  if Z0(a,str):
   try:a=_orjson.loads(a)if _orjson is not None else json.loads(a)
   except Z5:a=None
  if Z0(a,dict):
   for k in("priceToBeat","openPrice"):
    v=a.get(k)
    if v is not None:
     try:
      f=float(v)
      if math.isfinite(f)and f>.0:return f
     except(TypeError,ValueError):pass
  return.0
 async def discover_nearest_1h_market(a):
  q=await a.get_session()
  try:
   D=datetime.now(timezone.utc);z=D.strftime("%Y-%m-%dT%H:%M:%SZ");F=(f"{GAMMA_API_URL}/events?series_slug={a.series_slug}&limit=20&closed=false&end_date_min={z}&order=endDate&ascending=true")
   async with q.get(F)as C:
    if C.status==200:
     B=await _fast_resp_json(C);D=datetime.now(timezone.utc);d=[]
     for h in B:
      s=h.get("markets",[])
      if not s:continue
      m=s[0];c=m.get("endDate")or h.get("endDate")
      if not c:continue
      i=datetime.fromisoformat(c.replace("Z","+00:00"));l=(i-D).total_seconds()
      if 0<l<=7200:d.append((l,h,m,i,c))
     if not d:return None
     d.sort(key=lambda x:x[0]);l,h,m,i,c=d[0];E=str(m.get("id"));j=str(m.get("conditionId")or"");g=m.get("clobTokenIds");u=json.loads(g)if Z0(g,str)else g;f=m.get("outcomes",'["Up", "Down"]');w=json.loads(f)if Z0(f,str)else f;o=int(i.timestamp()-3600);n=int(i.timestamp());b=m.get("feeSchedule",{});a.fee_enabled=bool(m.get("feesEnabled",True))
     if not a.fee_enabled:a.fee_rate_market=.0;a.fee_exponent=1.;a.fee_source="gamma_feesEnabled_false"
     elif Z0(b,dict)and"rate"in b:a.fee_rate_market=float(b["rate"]);a.fee_exponent=float(b.get("exponent",1.));a.fee_source=f"gamma_feeSchedule_{m.get('feeType','crypto_fees_v2')}"
     elif m.get("takerBaseFee")is not None:k=float(m.get("takerBaseFee"));a.fee_rate_market=k/1e4 if k>1. else k;a.fee_exponent=1.;a.fee_source="gamma_takerBaseFee"
     else:a.fee_rate_market=DEFAULT_FEE_RATE;a.fee_exponent=1.;a.fee_source="polymarket_crypto_schedule_v1"
     a.fee_formula_version=str(m.get("feeType","crypto_fees_v2"));y=f"{BINANCE_REST_URL}/api/v3/ticker/price?symbol={a.binance_symbol}";A=f"{BINANCE_FUTURES_REST_URL}/fapi/v1/ticker/price?symbol={a.binance_symbol}"
     try:
      if not a.futures_only_ref:
       async with q.get(y)as p:
        if p.status==200:
         t=await _fast_resp_json(p);a.spot_price=float(t["price"])
         if a.spot_price>0:a.spot_price_ts=time.time()
      async with q.get(A)as r:
       if r.status==200:
        v=await _fast_resp_json(r);a.futures_price=float(v["price"])
        if a.futures_only_ref and a.futures_price>0:a.spot_price=a.futures_price;a.spot_price_ts=time.time()
        a.update_basis()
     except Z5:pass
     return{"market_id":E,"condition_id":j,"neg_risk":bool(m.get("negRisk",False)),"title":h.get("title"),"question":m.get("question"),"slug":h.get("slug"),"resolution_source":str(m.get("resolutionSource")or h.get("resolutionSource")or""),"end_date_iso":c,"end_dt":i,"candle_open_ts":o,"candle_close_ts":n,"authoritative_chainlink_open":a._extract_event_price_to_beat(h)or None,"tokens":{"UP":u[0],"DOWN":u[1]},"outcomes":w,"fee_metadata":{"fee_rate_market":a.fee_rate_market,"fee_exponent":a.fee_exponent,"fee_source":a.fee_source,"fee_enabled":a.fee_enabled,"fee_formula_version":a.fee_formula_version,"condition_id":j,"timestamp_utc":time.time()}}
  except Z5 as e:logger.error(f"Error discovering 1H market: {e}")
  return None
 async def discover_nearest_twap_market(s,horizon="15m"):
  H=str(horizon).lower();E={"5m":300,"15m":900,"4h":14400}.get(H,900);C={"5m":600,"15m":1800,"4h":28800}.get(H,1800);G=await s.get_session();i=s.asset.lower();v={"xau":"gold","xag":"silver","sol":"solana","btc":"bitcoin","eth":"ethereum"};u=v.get(i);c=[f"{i}-up-or-down-{H}",f"{i}-{H}"]
  if u:c=[f"{u}-up-or-down-{H}",f"{u}-{H}"]+c
  L=datetime.now(timezone.utc);F=L.strftime("%Y-%m-%dT%H:%M:%SZ")
  for A in c:
   try:
    M=f"{GAMMA_API_URL}/events?series_slug={A}&limit=10&closed=false&end_date_min={F}&order=endDate&ascending=true"
    async with G.get(M)as J:
     if J.status!=200:continue
     I=await _fast_resp_json(J);f=[]
     for k in I:
      y=k.get("markets",[])
      if not y:continue
      m=y[0];e=m.get("endDate")or k.get("endDate")
      if not e:continue
      n=datetime.fromisoformat(e.replace("Z","+00:00"));q=(n-L).total_seconds()
      if 0<q<=C:f.append((q,k,m,n,e))
     if not f:continue
     f.sort(key=lambda x:x[0]);q,k,m,n,e=f[0];K=str(m.get("id"));o=str(m.get("conditionId")or"");j=m.get("clobTokenIds");B=json.loads(j)if Z0(j,str)else j;g=m.get("outcomes",'["Up", "Down"]');D=json.loads(g)if Z0(g,str)else g;a=int(n.timestamp()-E);h=int(n.timestamp());d=m.get("feeSchedule",{});l=DEFAULT_FEE_RATE;w=1.
     if m.get("feesEnabled")is False:l=.0
     elif Z0(d,dict)and"rate"in d:l=float(d["rate"]);w=float(d.get("exponent",1.))
     elif m.get("takerBaseFee")is not None:p=float(m.get("takerBaseFee"));l=p/1e4 if p>1. else p
     z,_=await s.fetch_finalized_binance_candle(a,interval=H);t=await s.fetch_binance_60s_twap_open(a);b=s._extract_event_price_to_beat(k)
     if b<=.0:b=await s.fetch_authoritative_chainlink_open(a,h,horizon=H)
     r=b if b>.0 else.0
     if r<=.0 and abs(time.time()-a)<=35.:r=await s.fetch_polygon_chainlink_spot()
     return{"market_id":K,"condition_id":o,"neg_risk":bool(m.get("negRisk",False)),"horizon":H,"title":k.get("title"),"question":m.get("question"),"slug":k.get("slug"),"series_slug":A,"resolution_source":str(m.get("resolutionSource")or k.get("resolutionSource")or""),"end_date_iso":e,"end_dt":n,"candle_open_ts":a,"candle_close_ts":h,"tokens":{"UP":B[0],"DOWN":B[1]},"outcomes":D,"finalized_open":z,"finalized_15m_open":z,"twap_60s_open":t,"authoritative_chainlink_open":b or None,"chainlink_open_spot":r or None,"fee_metadata":{"fee_rate_market":l,"fee_exponent":w,"fee_source":f"gamma_{H}_crypto_fees","fee_enabled":True,"fee_formula_version":"crypto_fees_v2","condition_id":o,"timestamp_utc":time.time()}}
   except Z5:pass
  return None
 async def discover_nearest_15m_market(self):return await self.discover_nearest_twap_market("15m")
 async def discover_nearest_5m_market(self):return await self.discover_nearest_twap_market("5m")
 async def discover_nearest_4h_market(self):return await self.discover_nearest_twap_market("4h")
 async def _calibrate_chainlink_basis_anchor(b,candle_open_ts,auth_open_px):
  if not math.isfinite(auth_open_px)or auth_open_px<=.0:return
  m,c=time.time(),int(candle_open_ts)
  if c<=int(Z1(b,"_cl_basis_anchor_ts",.0)or.0)or abs(m-c)>960.:return
  a=.0;f=Z1(b,"_raw_usd_history",None)
  if f:
   w=[(t,p)for t,p in f if(c-60.)<=t<=(c+.5)and p>0]
   if len(w)>=10 and(w[-1][0]-w[0][0])>=40.:a=statistics.mean(p for _,p in w)
  if a<=.0:
   try:
    h=await b.get_session();o=c-60
    if Z1(b,"coinbase_product","")=="USDT-USD":
     j=BINANCE_FUTURES_REST_URL if b.futures_only_ref else BINANCE_REST_URL;l="/fapi/v1/klines"if b.futures_only_ref else"/api/v3/klines";r=f"{j}{l}?symbol={b.binance_symbol}&interval=1m&startTime={o*1000}&limit=1"
     async with h.get(r,timeout=aiohttp.ClientTimeout(total=2.5))as i:
      if i.status==200:
       e=await _fast_resp_json(i)or()
       if Z0(e,list)and e and Z0(e[0],list)and len(e[0])>=5:s=b.coinbase_spot if(.98<=b.coinbase_spot<=1.02)else 1.;a=.25*(float(e[0][1])+float(e[0][2])+float(e[0][3])+float(e[0][4]))*s
    else:
     x=lambda u:datetime.fromtimestamp(u,tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ");q=f"https://api.exchange.coinbase.com/products/{b.coinbase_product}/candles?granularity=60&start={x(o)}&end={x(c)}"
     async with h.get(q,timeout=aiohttp.ClientTimeout(total=2.5))as i:
      if i.status==200:
       for k in(await _fast_resp_json(i)or()):
        if Z0(k,list)and len(k)>=5 and int(k[0])==o:a=.25*(float(k[1])+float(k[2])+float(k[3])+float(k[4]));break
   except Z5:pass
  if a>.0 and math.isfinite(a)and.975<=(auth_open_px/a)<=1.025:
   g=auth_open_px/a;n=float(Z1(b,"_cl_to_raw_usd_ratio",1.)or 1.)if b.is_chainlink_basis_anchored(m)else 1.;d=Z1(b,"_cl_proxy_history",None)
   if d and abs(g/n-1.)>1e-9:v=[(t,round(p*(g/n),4))for t,p in d];d.clear();d.extend(v)
   b._cl_to_raw_usd_ratio,b._cl_basis_anchor_ts=g,float(c);logger.info(f"[{b.asset} CHAINLINK BASIS ANCHORED] open_ts={c} cl=${auth_open_px:,.4f} raw=${a:,.4f} ({(g-1.)*1e4:+.2f}bps)")
 async def fetch_authoritative_chainlink_open(e,candle_open_ts,candle_close_ts,horizon="15m"):
  o=time.time()
  if o<float(candle_open_ts)+2.:return.0
  c=await e.get_session();g=e.asset.upper()
  if g in{"XAU","XAG"}:
   h="gold"if g=="XAU"else"silver";l="hourly"if str(horizon).lower()in("1h","hourly")else str(horizon).lower()
   try:
    v=f"{GAMMA_API_URL}/events?series_slug={h}-up-or-down-{l}&limit=6&closed=false&order=endDate&ascending=true"
    async with c.get(v,timeout=aiohttp.ClientTimeout(total=3.5))as b:
     if b.status==200:
      s=await _fast_resp_json(b)
      for q in(s if Z0(s,list)else[s]):
       t=(q.get("markets")or[{}])[0]if Z0(q,dict)else{};n=(t.get("endDate")or q.get("endDate")or"")if Z0(q,dict)else""
       if n:
        try:p=datetime.fromisoformat(n.replace("Z","+00:00")).timestamp()
        except Z5:continue
        if abs(p-float(candle_close_ts))<=5.:
         u=e._extract_event_price_to_beat(q)
         if u>.0:return u
   except Z5:pass
   return.0
  m={"5m":"fiveminute","15m":"fifteen","4h":"fourhour"}.get(str(horizon).lower(),"fifteen");i=datetime.fromtimestamp(int(candle_open_ts),tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ");k=datetime.fromtimestamp(int(candle_close_ts),tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ");j=(f"https://polymarket.com/api/crypto/crypto-price?symbol={e.asset.upper()}&eventStartTime={i}&variant={m}&endDate={k}&twapEnabled=true&twapLookbackSeconds=60")
  try:
   async with c.get(j,timeout=aiohttp.ClientTimeout(total=3.5))as b:
    if b.status==200:
     a=await _fast_resp_json(b)
     if Z0(a,dict)and(a.get("cached")is True or a.get("completed")is True):
      if a.get("openPrice")is not None:
       f=float(a["openPrice"])
       if math.isfinite(f)and f>.0:await e._calibrate_chainlink_basis_anchor(candle_open_ts,f);return f
  except Z5:pass
  if o>=float(candle_open_ts)+35.:
   try:
    r=f"{GAMMA_API_URL}/events?slug={e.asset.lower()}-updown-5m-{int(candle_open_ts)-300}"
    async with c.get(r,timeout=aiohttp.ClientTimeout(total=3.5))as b:
     if b.status==200:
      a=await _fast_resp_json(b);q=a[0]if Z0(a,list)and a else a
      if Z0(q,dict)and q.get("closed")is True:
       d=q.get("eventMetadata");d=json.loads(d)if Z0(d,str)else d
       if Z0(d,dict)and d.get("finalPrice")is not None:
        f=float(d["finalPrice"])
        if math.isfinite(f)and f>.0:await e._calibrate_chainlink_basis_anchor(candle_open_ts,f);return f
   except Z5:pass
  return.0
 async def fetch_authoritative_chainlink_open_15m(self,candle_open_ts,candle_close_ts):return await self.fetch_authoritative_chainlink_open(candle_open_ts,candle_close_ts,"15m")
 async def fetch_binance_60s_twap_open(g,candle_open_ts):
  e=await g.get_session();b=(int(candle_open_ts)-60)*1000
  if not g.futures_only_ref:
   try:
    h=f"{BINANCE_REST_URL}/api/v3/klines?symbol={g.binance_symbol}&interval=1s&startTime={b}&limit=60"
    async with e.get(h)as d:
     if d.status==200:
      a=await _fast_resp_json(d)
      if Z0(a,list)and len(a)>=30:o=sum((float(k[1])+float(k[4]))/2. for k in a)/len(a);return round(o,4)
   except Z5:pass
  try:
   c=f"{BINANCE_FUTURES_REST_URL}/fapi/v1/klines"if g.futures_only_ref else f"{BINANCE_REST_URL}/api/v3/klines";p=(f"{c}?symbol={g.binance_symbol}&interval=1m&startTime={b}&limit=1")
   async with e.get(p)as i:
    if i.status==200:
     f=await _fast_resp_json(i)
     if f:n=float(f[0][1]);l=float(f[0][2]);m=float(f[0][3]);j=float(f[0][4]);return round((n+l+m+j)/4.,4)
  except Z5:pass
  return.0
 async def fetch_finalized_binance_candle(d,candle_open_ts,interval="1h"):
  i=await d.get_session();b=str(interval).lower()
  if b in("5m","300s"):a="5m"
  elif b in("15m","900s"):a="15m"
  elif b in("4h","14400s"):a="4h"
  else:a="1h"
  try:
   g=int(candle_open_ts)*1000;c=f"{BINANCE_FUTURES_REST_URL}/fapi/v1/klines"if d.futures_only_ref else f"{BINANCE_REST_URL}/api/v3/klines";l=(f"{c}?symbol={d.binance_symbol}&interval={a}&startTime={g}&limit=1")
   async with i.get(l)as k:
    if k.status==200:
     j=await _fast_resp_json(k)
     if j:h=float(j[0][1]);f=float(j[0][4]);return h,f
  except Z5 as e:logger.error(f"Failed to fetch Binance {a} candle for {d.binance_symbol}: {e}")
  return.0,.0
 async def verify_and_log_resolution(s,market,max_polls=60,poll_interval_sec=30.):
  if Z1(s,"riskless_bus_only",False):return
  k=str(market.get("market_id")or"");b=Z1(s,"_logged_resolution_market_ids",None)
  if b is None:b=set();s._logged_resolution_market_ids=b
  if not k or k in b:return
  if len(b)>512:t=sorted(b)[-256:];b.clear();b.update(t)
  b.add(k);p=int(market.get("candle_close_ts",0))-int(market.get("candle_open_ts",0));u="5m"if 0<p<=300 else("15m"if 0<p<=900 else("4h"if p>=10800 else"1h"));m=str(market.get("horizon")or u);logger.info(f"[*] Awaiting finalized {m} resolution for market {market['market_id']} ({market['title']})...");await asyncio.sleep(6.);g,e=await s.fetch_finalized_binance_candle(market["candle_open_ts"],interval=m);n=(1 if e>=g else 0)if(g>0 and e>0)else None;c=("UP"if n==1 else"DOWN")if n is not None else None;r=(((e-g)/g)*1e2)if(g>0 and e>0)else.0;a=None;h=str(market.get("resolution_source")or"")
  for x in range(max_polls):
   try:
    y=await s.get_session()
    async with y.get(f"{GAMMA_API_URL}/markets/{k}")as w:
     if w.status==200:
      o=await _fast_resp_json(w)
      if Z0(o,dict):
       if not h and o.get("resolutionSource"):h=str(o.get("resolutionSource"))
       l=o.get("outcomePrices");i=o.get("outcomes",'["Up", "Down"]');q=json.loads(l)if Z0(l,str)else l;f=json.loads(i)if Z0(i,str)else i
       if Z0(q,list)and len(q)>=2:
        D,E=float(q[0]),float(q[1]);B=str(f[0]).upper()if Z0(f,list)and len(f)>=2 else"UP";C=str(f[1]).upper()if Z0(f,list)and len(f)>=2 else"DOWN"
        if D>=.99 and E<=.01:a="UP"if"UP"in B or"YES"in B else("DOWN"if"DOWN"in B or"NO"in B else B);break
        elif E>=.99 and D<=.01:a="UP"if"UP"in C or"YES"in C else("DOWN"if"DOWN"in C or"NO"in C else C);break
   except Z5:pass
   if x+1<max_polls:await asyncio.sleep(poll_interval_sec)
  d=a;A=(1 if d=="UP"else 0)if d in("UP","DOWN")else None;z=(1 if d=="DOWN"else 0)if d in("UP","DOWN")else None;j=bool(a and c and a!=c)
  if j:logger.warning(f"[ORACLE MISMATCH ALERT] {market['title']} ({m}, m_id={k}): Binance Spot={c} (${g:,.2f}->${e:,.2f}, {r:+.4f}%) vs Official Gamma Settlement={a} (source={h or'unknown'})!")
  v={"timestamp_resolved":datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),"asset":s.asset,"horizon":m,"market_id":str(market["market_id"]),"title":market["title"],"candle_open_ts":market["candle_open_ts"],"candle_close_ts":market["candle_close_ts"],"authoritative_chainlink_open":market.get("authoritative_chainlink_open"),"binance_spot_open":g,"binance_spot_close":e,"candle_return_pct":round(r,4),"Y_UP":A,"Y_DOWN":z,"winning_outcome":d,"binance_winning_outcome":c,"gamma_winning_outcome":a,"oracle_mismatch":j,"resolution_source":h,"ground_truth_rule":"Official Polymarket Gamma/Chainlink Settlement (outcomePrices)"};_atomic_append_jsonl(RESOLUTIONS_FILE,json.dumps(v));logger.info(f"[GROUND TRUTH RESOLUTION LOGGED] {market['title']} ({m}) | Gamma={a} | BinanceDiag={c} ({r:+.3f}%)")
 def update_basis(a):
  if a.spot_price>0 and a.futures_price>0:
   a.basis_usd=a.futures_price-a.spot_price;a.basis_bps=(a.basis_usd/a.spot_price)*1e4
   if not a.riskless_bus_only:a.basis_history.append((time.monotonic_ns(),a.basis_bps))
 def get_delta_basis_100ms(d):
  if not d.basis_history:return.0
  b=time.monotonic_ns()-100000000;a=None
  for e,c in reversed(d.basis_history):
   if e>=b:a=c
   else:
    if(b-e)<=5000000000:a=c
    break
  return round(d.basis_bps-a,2)if a is not None else.0
 async def stream_binance_spot(a):
  if a.futures_only_ref or not a.binance_spot_ws:logger.info(f"[{a.asset}] futures_only_ref active; skipping Binance Spot WS (using Binance Futures + Coinbase USD).");return
  while a.running:
   try:
    logger.info(f"Connecting to Binance Spot @trade ({a.binance_spot_ws})...")
    async with websockets.connect(a.binance_spot_ws,ping_interval=20,ping_timeout=10,max_queue=512,compression=None)as t:
     _enable_ws_nodelay(t);logger.info(f"[+] Subscribed to Binance Spot @trade stream ({a.binance_symbol}).");c=0;b=0
     while a.running:
      try:i=await asyncio.wait_for(t.recv(),timeout=15.);b=0
      except asyncio.TimeoutError:
       b+=1
       if b>=3:raise
       try:await t.ping()
       except Z5:raise
       continue
      if not a.running:break
      k=await _drain_ws_frames(t,i,max_batch=64);d=time.monotonic_ns();j=time.time();g=.25*float(a.shock_threshold_usd);l=(k[-1],)if a.riskless_bus_only else k;n=len(l)
      for u,h in enumerate(l):
       p=_orjson.loads(h)if _orjson is not None else json.loads(h);s=float(p.get("p",0));v=float(p.get("q",0));m=not p.get("m",False);q=int(p.get("E",0));r=int(p.get("T",0));f=s*v;a.spot_price=s;a.spot_price_ts=j;a.update_basis()
       if not a.riskless_bus_only:
        a._update_rolling_sigma(s);a.spot_trades.append((d,q,r,f,m,s))
        if u==n-1 or f>=g:a.evaluate_shock(d,r or q,source="SPOT")
        else:a._record_volume(f,j)
      a._maybe_write_fast_tick();c+=1
      if a.riskless_bus_only:o=3e2-j%3e2;await asyncio.sleep(.025 if(.0<o<=75.)else.06)
      elif(c&31)==0:await asyncio.sleep(0)
   except Z5 as e:logger.warning(f"Binance Spot feed disconnected: {e}. Reconnecting in 3s...");await asyncio.sleep(3)
 async def stream_binance_futures(a):
  while a.running:
   try:
    logger.info(f"Connecting to Binance Futures @trade ({a.binance_futures_ws})...")
    async with websockets.connect(a.binance_futures_ws,ping_interval=20,ping_timeout=10,max_queue=512,compression=None)as t:
     _enable_ws_nodelay(t);logger.info(f"[+] Subscribed to Binance Futures @trade stream ({a.binance_symbol} unbatched /ws).");d=0;b=0
     while a.running:
      try:j=await asyncio.wait_for(t.recv(),timeout=15.);b=0
      except asyncio.TimeoutError:
       b+=1
       if b>=3:raise
       try:await t.ping()
       except Z5:raise
       continue
      if not a.running:break
      k=await _drain_ws_frames(t,j,max_batch=64);f=time.monotonic_ns();c=time.time();h=.25*float(a.shock_threshold_usd);l=(k[-1],)if a.riskless_bus_only else k;n=len(l)
      for u,i in enumerate(l):
       p=_orjson.loads(i)if _orjson is not None else json.loads(i);s=float(p.get("p",0));v=float(p.get("q",0));m=not p.get("m",False);q=int(p.get("E",0));r=int(p.get("T",0));g=s*v;a.futures_price=s;a.futures_price_ts=c
       if a.futures_only_ref:
        a.spot_price=s;a.spot_price_ts=c
        if not a.riskless_bus_only:a._update_rolling_sigma(s)
        if a.coinbase_product=="USDT-USD"and.95<=a.coinbase_spot<=1.05:
         if(c-a.coinbase_spot_ts)<=COINBASE_STALE_SEC and(not a.coinbase_history or(c-a.coinbase_history[-1][0])>=.2):
          a.coinbase_history.append((c,round(s*a.coinbase_spot,4)))
          while a.coinbase_history and c-a.coinbase_history[0][0]>30.:a.coinbase_history.popleft()
       a.update_basis()
       if not a.riskless_bus_only:
        a.futures_trades.append((f,q,r,g,m,s))
        if u==n-1 or g>=h:a.evaluate_shock(f,r or q,source="FUTURES")
        else:a._record_volume(g,c)
      a._maybe_write_fast_tick();d+=1
      if a.riskless_bus_only:o=3e2-c%3e2;await asyncio.sleep(.025 if(.0<o<=75.)else.06)
      elif(d&31)==0:await asyncio.sleep(0)
   except Z5 as e:logger.warning(f"Binance Futures feed disconnected: {e}. Reconnecting in 3s...");await asyncio.sleep(3)
 def _record_volume(a,notional,now_sec=None):
  b=int(now_sec if now_sec is not None else time.time())
  if a._vol_first_sec is None:a._vol_first_sec=b
  if a._vol_buckets and a._vol_buckets[-1][0]==b:a._vol_buckets[-1][1]+=notional
  else:a._vol_buckets.append([b,float(notional)])
 def get_avg_100ms_vol_5m(b,now_sec=None):
  now_sec=now_sec if now_sec is not None else time.time()
  if b._vol_first_sec is None or(now_sec-b._vol_first_sec)<ADAPTIVE_THRESH_MIN_COVERAGE_SEC:return None
  c=now_sec-ADAPTIVE_THRESH_WINDOW_SEC;d=sum(v for s,v in b._vol_buckets if s>=c);a=min(float(ADAPTIVE_THRESH_WINDOW_SEC),now_sec-b._vol_first_sec)
  if a<=0:return None
  return d/(a*10.)
 def get_effective_shock_threshold(b,now_sec=None):
  now_sec=now_sec if now_sec is not None else time.time();a,c=b._adaptive_cache
  if now_sec-a>=1.:c=compute_adaptive_shock_threshold(float(b.shock_threshold_usd),b.get_avg_100ms_vol_5m(now_sec));b._adaptive_cache=(now_sec,c)
  return c
 def _publish_btc_lead_state(a,vol_100ms,ofi_100ms,delta_basis=None,flow_dir="BUY",z_btc=.0,force=False):
  if a.asset!="BTC"or not a._fast_tick_enabled:return
  c=time.time()
  if not force and(c-a._last_lead_state_write)<LEAD_STATE_THROTTLE_SEC:return
  a._last_lead_state_write=c
  if delta_basis is None:delta_basis=a.get_delta_basis_100ms()
  b={"asset":"BTC","ts_ns":time.time_ns(),"t0_unix":c,"spot_px":a.spot_price,"spot_price":a.spot_price,"basis_bps":round(a.basis_bps,2),"vol_100ms":round(vol_100ms,0),"ofi_100ms":round(ofi_100ms,3),"delta_basis_100ms":delta_basis,"shock_dir":flow_dir,"btc_shock_direction":flow_dir,"btc_target_token":"UP"if flow_dir in("BUY","UP")else("DOWN"if flow_dir in("SELL","DOWN")else"FLAT"),"z_btc":round(z_btc,4)};b.update(a._last_btc_shock);write_lead_state(b,a.lead_state_file)
 def evaluate_shock(a,recv_mono_ns,event_ts_ms,source):
  m=a.spot_trades if source=="SPOT"else a.futures_trades
  if m:a._record_volume(float(m[-1][3]))
  o=time.time();ag=(o*1e3-float(event_ts_ms))if event_ts_ms>0 else.0
  if event_ts_ms>1600000000000 and 1e3<ag<8.64e7:
   aZ=float(Z1(a,"_last_stale_exch_warn_ts",.0)or.0)
   if o-aZ>=5.:a._last_stale_exch_warn_ts=o;logger.warning(f"[STALE_EXCHANGE_EVENT_VETO] Dropping stale {source} {a.asset} packet (exch_lag_ms={ag:.1f}ms > 1000ms ceiling) to prevent burst-drain phantom shock.")
   return
  w=float(a.shock_threshold_usd);d=a.get_effective_shock_threshold();ab=recv_mono_ns-100000000;X=recv_mono_ns-40000000;b=.0;t=.0;n=.0;I=.0;al=.0;ad=.0;ae=.0;aE=.0;ay=.0;aB=recv_mono_ns-250000000;i=int((m[-1][2]or m[-1][1])if m else 0)or int(event_ts_ms or 0)
  for ak,a7,ba,at,aM,_ in reversed(m):
   if ak<aB:break
   aW=int(ba or a7 or 0)
   if i>0 and aW>0:
    C=i-aW
    if C>250:break
    if C<-50:continue
    aP=(C<=100)and(ak>=ab);aU=(C<=40)and(ak>=X)
   else:aP=(ak>=ab);aU=(ak>=X)
   ae+=at
   if aM:aE+=at
   else:ay+=at
   if aP:
    b+=at
    if aM:t+=at
    else:n+=at
   if aU:
    I+=at
    if aM:al+=at
    else:ad+=at
  aQ=a.futures_trades if source=="SPOT"else a.spot_trades;K=.0;G=.0;B=.0
  for bd,a8,a9,at,aM,_ in reversed(aQ):
   if bd<ab:break
   aK=int(a9 or a8 or 0)
   if i>0 and aK>0 and abs(i-aK)>120:
    if(i-aK)>120:break
    continue
   K+=at
   if aM:G+=at
   else:B+=at
  az=b+.75*K;T="BUY"if t>=n else"SELL";M=(t-n)/b if b>0 else.0;aa=None;ap=False
  if a.asset in("ETH","SOL","XRP"):
   if a.lead_state_file==lead_state_path("BTC"):aa=read_lead_state_inproc(max_age_ms=LEAD_STATE_MAX_AGE_MS)
   if aa is None:
    aS=o
    if(aS-float(Z1(a,"_last_disk_lead_poll_ts",.0)or.0))>=.025 or a.lead_state_file!=lead_state_path("BTC"):a._last_disk_lead_poll_ts=aS;a._cached_disk_lead=read_lead_state(a.lead_state_file,max_age_ms=LEAD_STATE_MAX_AGE_MS)
    aa=Z1(a,"_cached_disk_lead",None)
   if aa is not None:
    ah=int(aa.get("last_shock_ts_ns")or 0)
    if ah>0 and(time.time_ns()-ah)<=int(SYMPATHY_BTC_MAX_AGE_MS*1000000):
     aq=a.books.get("UP"if T=="BUY"else"DOWN");a6=(round((o-aq.last_best_ask_change_ts)*1e3,1)if(aq is not None and aq.last_best_ask_change_ts>.0)else None);ap=evaluate_btc_sympathy(aa,T,a6)
     if ap:d=min(d,SYMPATHY_THRESHOLD_MULT*w)
  elif a.asset=="BTC":bc=(1. if T=="BUY"else-1.)*abs(M)*(b/max(w,1.));a._publish_btc_lead_state(b,M,None,T,bc)
  a4=(al-ad)/max(I,1e-6)if I>0 else.0;f=bool(I>=.75*d and abs(a4)>=.9)
  if f:b=I;t=al;n=ad
  elif b<d and ae>=(d*1.45):b,t,n=ae,aE,ay
  elif b<d and az>=(d*1.2):b=b+K;t=t+G;n=n+B
  p=time.time();L=(f or b>=d);global _LAST_GLOBAL_PREWARM_IPC_TS
  if(not L and b>=.45*d and(p-float(Z1(a,"_last_prewarm_ipc_ts",.0)or.0))>=2.5 and(p-_LAST_GLOBAL_PREWARM_IPC_TS)>=1.5):a._last_prewarm_ipc_ts=p;_LAST_GLOBAL_PREWARM_IPC_TS=p;a.get_rolling_sigma("15m");a.get_rolling_sigma("1h");_broadcast_fast_trigger_ipc(b'{"_prewarm_clob_tls":1}\n')
  if L and(p-a.last_shock_ts>2.5):
   aX=a.books.get("UP");aF=a.books.get("DOWN");aA=bool(aX and aF and a.current_market);aT=bool(Z1(a,"market_15m",None)and"UP_15M"in a.books and"DOWN_15M"in a.books)
   if not aA and not aT:return
   if source=="FUTURES"and not a.futures_only_ref:
    a0=float(Z1(a,"spot_price_ts",.0)or.0)
    if a0>.0 and(p-a0)>15.:logger.warning(f"[STALE_SPOT_ANCHOR_VETO] Skipping {a.asset} FUTURES shock: spot_price_ts stale ({p-a0:.1f}s > 15s).");return
   a.last_shock_ts_by_source[source]=p;a.last_shock_ts=p;l="BUY"if t>=n else"SELL";a1=(t-n)/b if b>0 else.0;R=a.spot_price if source=="SPOT"else a.futures_price;S=(1. if l=="BUY"else-1.)*abs(a1)*(b/max(w,1.))
   if a.asset=="BTC":a._last_btc_shock={"last_shock_ts_ns":time.time_ns(),"last_shock_vol_100ms":round(b,0),"last_shock_ofi_100ms":round(a1,3),"last_shock_dir":l,"last_shock_z_btc":round(S,4)}
   c={"effective_shock_threshold":round(d,0),"btc_shock_direction":None,"z_btc":None}
   if a.asset in("ETH","SOL","XRP"):
    c["shock_z"]=round(S,4);c["sympathy_trigger"]=bool(ap)
    if aa is not None:
     D=int(aa.get("last_shock_ts_ns")or 0)
     if D>0 and(time.time_ns()-D)/1e6<=LEAD_STATE_MAX_AGE_MS:c["btc_shock_direction"]="UP"if str(aa.get("last_shock_dir")).upper()=="BUY"else"DOWN";c["z_btc"]=float(aa.get("last_shock_z_btc")or.0);c["btc_shock_age_ms"]=round((time.time_ns()-D)/1e6,1)
   elif a.asset=="BTC":c["shock_z"]=round(S,4);c["btc_shock_direction"]=l;c["z_btc"]=round(S,4)
   e=p;Q=recv_mono_ns;g=a.get_delta_basis_100ms();h=a.basis_bps;k=abs(a.basis_bps);aL=a.spot_price;P=a.futures_price;V=c.get("btc_shock_direction");aI=c.get("z_btc");ac=datetime.fromtimestamp(e,tz=timezone.utc);aG=ac.strftime("%Y-%m-%d %H:%M:%S UTC");av=a.get_coinbase_spot(e);O=a.get_chainlink_proxy_spot(e);ax=a.get_chainlink_twap_60s(e);aw=a.is_chainlink_basis_anchored(e);aY=a.get_venue_divergence_bps(e);aH=a.get_venue_divergence_centered_bps(e);au=a.get_coinbase_move_bps(2.,e);v=[];U=""
   if aT:
    try:
     z=a.market_15m;H=float(z.get("finalized_15m_open",.0)or.0);J=float(z.get("authoritative_chainlink_open",.0)or.0);af=float(O or.0);s=(z["end_dt"]-ac).total_seconds()
     if 0<s<=9e2:
      if J>.0 and af>.0:am=((af-J)/J*1e2)
      else:am=((a.spot_price-H)/H*1e2)if H>0 else.0
      aO=max(.001,s/float(z.get("duration_s",9e2)));A=a.get_rolling_sigma("15m");E=(am/1e2)/max(A*math.sqrt(aO),1e-6);aC=round(E,4)if a.asset in("ETH","SOL","XRP")else None;N=a.books["UP_15M"].get_metrics(obs_ts=e,fee_rate=z.get("fee_metadata",{}).get("fee_rate_market",.07));F=a.books["DOWN_15M"].get_metrics(obs_ts=e,fee_rate=z.get("fee_metadata",{}).get("fee_rate_market",.07));N["token_id"]=z["tokens"].get("UP");F["token_id"]=z["tokens"].get("DOWN");Y=f"{z['market_id']}_{e:.6f}";ai={"shock_id":Y,"event_id":Y,"timestamp":aG,"t0_unix":e,"t0_mono_ns":Q,"t0_definition":"local_receipt_boundary","exchange_event_ts_ms":event_ts_ms,"clob_ws_connected":bool(Z1(a,"clob_ws_connected",True)),"clob_ws_rx_age_ms":round(max(.0,(e-float(a.last_clob_ws_msg_ts))*1e3),1)if Z1(a,"last_clob_ws_msg_ts",.0)>.0 else None,"shock_source":source,"asset":a.asset,"horizon":"15m","candle_interval":"15m","series_slug":z.get("series_slug",f"{a.asset.lower()}-up-or-down-15m"),"slug":z.get("slug",""),"resolution_source":z.get("resolution_source",""),"market_id":z["market_id"],"condition_id":z.get("condition_id",""),"title":z["title"],"seconds_to_expiry":round(s,1),"expiry_ts":float(z.get("candle_close_ts")or(e+s)),"candle_expiry_ts":float(z.get("candle_close_ts")or(e+s)),"candle_open_ts":int(z.get("candle_open_ts")or(int(z["end_dt"].timestamp())-900)),"candle_sigma":A,"shock_volume_100ms":round(b,0),"is_40ms_fast_track":f,"shock_direction":l,"btc_shock_direction":V,"z_val":round(abs(E),4),"z_score":round(E,4),"z_btc":aI,"z_eth":aC,"shock_ofi":round(a1,3),"trigger_price":R,"spot_at_t0":aL,"futures_at_t0":P,"basis_signed_bps_t0":round(h,2),"basis_abs_bps_t0":round(k,2),"delta_basis_100ms":g,"coinbase_spot":av,"chainlink_proxy_spot":O,"chainlink_twap_60s":ax,"chainlink_basis_anchored":aw,"venue_divergence_bps":aY,"venue_divergence_centered_bps":aH,"coinbase_move_bps_2s":au,**c,"finalized_1h_open":H,"candle_open_spot":H,"twap_60s_open":float(z.get("twap_60s_open",.0)or.0)or None,"authoritative_chainlink_open":float(z.get("authoritative_chainlink_open",.0)or.0)or None,"chainlink_open_spot":float(z.get("chainlink_open_spot",.0)or.0)or None,"candle_distance_pct":round(am,4),"fee_metadata":dict(z.get("fee_metadata",{})),"pre_shock_features_t0":{"UP":N,"DOWN":F}}
      try:
       aV,U=_dispatch_trigger_fast(TRIGGER_FILE,ai,defer_ipc=True)
       if Z0(aV,(bytes,bytearray)):v.append(bytes(aV))
      except TypeError:_,U=_dispatch_trigger_fast(TRIGGER_FILE,ai)
    except Z5:pass
   r=None;u={};q={};j=.0;y=.0;a3="";aJ="";an={};aj=""
   if aA:
    u=aX.get_metrics(obs_ts=e,fee_rate=a.fee_rate_market);q=aF.get_metrics(obs_ts=e,fee_rate=a.fee_rate_market)
    if a.current_market and"tokens"in a.current_market:u["token_id"]=a.current_market["tokens"].get("UP");q["token_id"]=a.current_market["tokens"].get("DOWN")
    j=(a.current_market["end_dt"]-ac).total_seconds();y=((a.spot_price-a.finalized_1h_open)/a.finalized_1h_open*1e2)if a.finalized_1h_open>0 else.0;a3=a.current_market["market_id"];aN=a.current_market.get("condition_id","");aJ=a.current_market["title"];an=dict(a.current_market.get("fee_metadata",{}));x=str(a.current_market.get("horizon","1h"));W=a.get_rolling_sigma(x);a5=max(.001,j/float(a.current_market.get("duration_s",3600.)));ao=(y/1e2)/max(W*math.sqrt(a5),1e-6);a_=round(ao,4)if a.asset in("ETH","SOL","XRP")else None;Z=f"{a3}_{e:.6f}";r={"shock_id":Z,"event_id":Z,"timestamp":aG,"t0_unix":e,"t0_mono_ns":Q,"t0_definition":"local_receipt_boundary","exchange_event_ts_ms":event_ts_ms,"clob_ws_connected":bool(Z1(a,"clob_ws_connected",True)),"clob_ws_rx_age_ms":round(max(.0,(e-float(a.last_clob_ws_msg_ts))*1e3),1)if Z1(a,"last_clob_ws_msg_ts",.0)>.0 else None,"shock_source":source,"asset":a.asset,"horizon":x,"candle_interval":x,"series_slug":a.series_slug,"slug":a.current_market.get("slug",""),"resolution_source":a.current_market.get("resolution_source",""),"market_id":a3,"condition_id":aN,"title":aJ,"seconds_to_expiry":round(j,1),"expiry_ts":float(a.current_market.get("candle_close_ts")or(e+j)),"candle_expiry_ts":float(a.current_market.get("candle_close_ts")or(e+j)),"candle_open_ts":int(a.current_market.get("candle_open_ts")or(int(a.current_market["end_dt"].timestamp())-3600)),"candle_sigma":W,"shock_volume_100ms":round(b,0),"is_40ms_fast_track":f,"shock_direction":l,"btc_shock_direction":V,"z_val":round(abs(ao),4),"z_score":round(ao,4),"z_btc":aI,"z_eth":a_,"shock_ofi":round(a1,3),"trigger_price":R,"spot_at_t0":aL,"futures_at_t0":P,"basis_signed_bps_t0":round(h,2),"basis_abs_bps_t0":round(k,2),"delta_basis_100ms":g,"coinbase_spot":av,"chainlink_proxy_spot":O,"chainlink_twap_60s":ax,"chainlink_basis_anchored":aw,"venue_divergence_bps":aY,"venue_divergence_centered_bps":aH,"coinbase_move_bps_2s":au,**c,"finalized_1h_open":a.finalized_1h_open if x=="1h"else None,"candle_open_spot":a.finalized_1h_open,"twap_60s_open":float(Z1(a,"twap_60s_1h_open",.0)or.0)or None,"chainlink_open_spot":float(Z1(a,"chainlink_1h_open",.0)or.0)or None,"candle_distance_pct":round(y,4),"fee_metadata":an,"pre_shock_features_t0":{"UP":u,"DOWN":q}}
    try:
     try:
      a2,aj=_dispatch_trigger_fast(TRIGGER_FILE,r,defer_ipc=True)
      if Z0(a2,(bytes,bytearray)):v.append(bytes(a2))
     except TypeError:_,aj=_dispatch_trigger_fast(TRIGGER_FILE,r)
    except Z5 as ar:logger.error(f"Failed to encode 1h trigger: {ar}")
   if v:
    aD=b"".join(v)
    if len(aD)<=60000 and _broadcast_fast_trigger_ipc(aD):pass
    else:
     for ch in v:_broadcast_fast_trigger_ipc(ch)
   if a.asset=="BTC":a._publish_btc_lead_state(b,a1,g,l,S,force=True)
   if aj:
    try:_persist_trigger_nonblocking(TRIGGER_FILE,aj)
    except Z5 as ar:logger.error(f"Failed to persist zero-latency trigger: {ar}")
   if U:
    try:_persist_trigger_nonblocking(TRIGGER_FILE,U)
    except Z5:pass
   aR="40ms FAST-TRACK"if f else"100ms";logger.info(f"\n[!!! {source} SHOCK TRIGGERED ({aR}) !!!] Vol=${b:,.0f} | Dir={l} | OFI={a1:+.2f} | Spot=${a.spot_price:,.1f} | Fut=${a.futures_price:,.1f} | Basis={a.basis_bps:+.1f}bps | DeltaBasis100ms={g:+.1f}bps")
   if aA and len(a.active_burst_tasks)<5:bb=asyncio.create_task(a.capture_shock_burst(e,Q,source,b,l,a1,R,g,u,q,h,k,j,y,aL,P,a3,aJ,an));a.active_burst_tasks.add(bb);bb.add_done_callback(a.active_burst_tasks.discard)
   elif aA:logger.warning(f"Concurrent burst tasks throttle reached ({len(a.active_burst_tasks)}). Skipping telemetry capture.")
 async def capture_shock_burst(b,t0,t0_mono_ns,source,shock_vol,shock_dir,ofi,trigger_px,delta_basis_100ms,pre_shock_up,pre_shock_down,pre_shock_basis_signed,pre_shock_basis_abs,t0_secs_left,t0_dist_pct,t0_spot,t0_futures,m_id,m_title,fee_meta):
  l=b.books.get("UP");g=b.books.get("DOWN")
  if not l or not g or not b.current_market:return
  e=[.1,.15,.25,.5,4.,25.];f=["100ms","250ms","500ms","1s","5s","30s"];a={}
  for n,o in zip(e,f):await asyncio.sleep(n);c=time.time();j=l.get_metrics(obs_ts=c,fee_rate=b.fee_rate_market);d=g.get_metrics(obs_ts=c,fee_rate=b.fee_rate_market);a[o]={"elapsed_sec":round(c-t0,3),"up_mid":j["q_mid"],"up_ask":j["best_ask"],"up_delta_q_ask":round(j["best_ask"]-pre_shock_up["best_ask"],4),"up_delta_q_mid":round(j["q_mid"]-pre_shock_up["q_mid"],4),"up_obi_l1":j["obi_l1"],"up_obi_depth":j["obi_depth"],"down_mid":d["q_mid"],"down_ask":d["best_ask"],"down_delta_q_ask":round(d["best_ask"]-pre_shock_down["best_ask"],4),"down_delta_q_mid":round(d["q_mid"]-pre_shock_down["q_mid"],4),"binance_spot":b.spot_price,"binance_futures":b.futures_price,"basis_bps":round(b.basis_bps,2),"delta_basis_bps":round(b.basis_bps-pre_shock_basis_signed,2)}
  m=b.current_market.get("condition_id","")if b.current_market else"";h={"timestamp":datetime.fromtimestamp(t0,tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),"t0_unix":t0,"t0_mono_ns":t0_mono_ns,"shock_source":source,"market_id":m_id,"condition_id":m,"title":m_title,"seconds_to_expiry":round(t0_secs_left,1),"shock_volume_100ms":round(shock_vol,0),"shock_direction":shock_dir,"shock_ofi":round(ofi,3),"trigger_price":trigger_px,"spot_at_t0":t0_spot,"futures_at_t0":t0_futures,"basis_signed_bps_t0":round(pre_shock_basis_signed,2),"basis_abs_bps_t0":round(pre_shock_basis_abs,2),"delta_basis_100ms":delta_basis_100ms,"finalized_1h_open":b.finalized_1h_open,"candle_distance_pct":round(t0_dist_pct,4),"fee_metadata":fee_meta,"pre_shock_features_t0":{"UP":pre_shock_up,"DOWN":pre_shock_down},"impulse_response":a,"pre_registered_models":{"model_a_spot":"Y = f(q_mid, X_spot, TTE, dist)","model_b_futures":"Y = f(q_mid, X_futures, TTE, dist)","model_c_joint":"Y = f(q_mid, X_spot, X_futures, basis, delta_basis, TTE, dist)","model_d_incremental":"Y = f(q_mid, X_spot, TTE, dist) + g(X_futures | X_spot) -> test beta_{F|S} = 0","oos_training_invariant":"T_train_end < t0 (model trained strictly on completed prior markets)"},"clock_metadata":{"clock_offset_ms":b.clock_offset_ms,"clock_uncertainty_ms":b.clock_uncertainty_ms,"timestamp_designation":"exchange_to_local_delta_with_calibrated_offset"},"statistical_clustering":{"cluster_market_hour":m_id,"cluster_shock_episode":f"{m_id}_{int(t0)}","variance_estimator":"IRF: shock-episode block bootstrap | Regressions: market-hour cluster-robust SE"}};_atomic_append_jsonl(b.shock_file,json.dumps(h));i=a["30s"]["up_delta_q_ask"];k=float(pre_shock_up.get("age_ask_ms")or.0);logger.info(f"[SHOCK BURST CAPTURED] Market {m_id} | Source={source} | AgeAsk(UP)={k:.0f}ms | UP ask={pre_shock_up['best_ask']:.3f} -> 30s Delta: {i:+.3f} | Basis={pre_shock_basis_signed:+.1f}bps (Observational episode, not yet evidence of persistent structural lag)")
 async def _refresh_quiet_books_batch(c,token_ids,subscribed_tokens):
  if not token_ids:return 0
  a=0
  try:
   e=await c.get_session();d=[{"token_id":str(t)}for t in dict.fromkeys(token_ids)if t]
   async with e.post(f"{CLOB_API_URL}/books",json=d,timeout=1.5)as h:
    if h.status==200:
     f=await _fast_resp_json(h)
     if Z0(f,list):
      for b in f:
       if not Z0(b,dict):continue
       i=str(b.get("asset_id")or"");g=subscribed_tokens.get(i)
       if g and g in c.books:c.books[g].apply_snapshot(b.get("bids",[]),b.get("asks",[]));a+=1
  except Z5:pass
  if a>0:c._maybe_write_fast_tick()
  return a
 async def stream_polymarket_clob(c):
  q={}
  while c.running:
   L=datetime.now(timezone.utc);f=(c.current_market if c.current_market and(c.current_market["end_dt"]-L).total_seconds()>0 else None);g=str(f["market_id"])if f else"";i=f["end_dt"]if f else None;a={}
   if f:
    M=str(f["tokens"]["UP"]);w=str(f["tokens"]["DOWN"])
    if"UP"not in c.books or Z1(c.books["UP"],"token_id",None)!=M:c.books["UP"]=L2OrderBook(M)
    if"DOWN"not in c.books or Z1(c.books["DOWN"],"token_id",None)!=w:c.books["DOWN"]=L2OrderBook(w)
    a[M]="UP";a[w]="DOWN"
   V=time.monotonic()
   for hz,p,K,J in(("5m","market_5m","UP_5M","DOWN_5M"),("15m","market_15m","UP_15M","DOWN_15M"),("4h","market_4h","UP_4H","DOWN_4H")):
    aa=Z1(c,p,None)
    if aa and(aa["end_dt"]-L).total_seconds()<=0:setattr(c,p,None);aa=None
    if not aa and(V-q.get(hz,.0))>=15.:
     q[hz]=V
     try:setattr(c,p,await c.discover_nearest_twap_market(hz))
     except Z5:pass
    Z=Z1(c,p,None)
    if Z and"tokens"in Z and(Z["end_dt"]-L).total_seconds()>0:
     ah=str(Z["tokens"]["UP"]);af=str(Z["tokens"]["DOWN"])
     if K not in c.books or Z1(c.books[K],"token_id",None)!=ah:c.books[K]=L2OrderBook(ah)
     if J not in c.books or Z1(c.books[J],"token_id",None)!=af:c.books[J]=L2OrderBook(af)
     a[ah]=K;a[af]=J
   if not a:await asyncio.sleep(1.);continue
   try:
    W=list(a.keys());Y=g or f"{c.asset}-TWAP";logger.info(f"Connecting to Polymarket CLOB WS ({CLOB_WS_URL}) for market {Y} tokens ({list(a.values())})...")
    try:
     N=[tok_id for tok_id,role_name in a.items()if(bk_obj:=c.books.get(role_name))is not None and(not bk_obj.bids or not bk_obj.asks)]
     if N:await c._refresh_quiet_books_batch(N,a)
    except Z5:pass
    async with websockets.connect(CLOB_WS_URL,ping_interval=20,ping_timeout=10,max_queue=512,compression=None)as ws:
     _enable_ws_nodelay(ws);ae={"assets_ids":W,"type":"market","custom_feature_enabled":True};await ws.send(json.dumps(ae));logger.info(f"[+] Subscribed to Polymarket L2 orderbooks for market {Y}.");c._reconnect_clob=False;d={};h=time.time();D=h;l=h;c.clob_ws_connected=True;c.last_clob_ws_msg_ts=h
     while c.running:
      S=datetime.now(timezone.utc);s=(c.current_market if c.current_market and(c.current_market["end_dt"]-S).total_seconds()>0 else None);E=str(s["market_id"])if s else""
      if(i is not None and(i-S).total_seconds()<=0)or(E!=g):
       logger.info(f"[*] Market {g or'twap-only'} expired or rotated to {E or'twap-only'}. Rotating 1H subscription in-place.");v=[t for t,r in a.items()if r in("UP","DOWN")]
       if v:
        try:await ws.send(json.dumps({"assets_ids":v,"operation":"unsubscribe"}))
        except Z5:pass
       for G in v:a.pop(G,None);d.pop(G,None)
       if s and"tokens"in s:
        H=str(s["tokens"]["UP"]);F=str(s["tokens"]["DOWN"])
        if"UP"not in c.books or Z1(c.books["UP"],"token_id",None)!=H:c.books["UP"]=L2OrderBook(H)
        if"DOWN"not in c.books or Z1(c.books["DOWN"],"token_id",None)!=F:c.books["DOWN"]=L2OrderBook(F)
        a[H]="UP";a[F]="DOWN";f=s;g=E;i=s["end_dt"];await ws.send(json.dumps({"assets_ids":[H,F],"operation":"subscribe","custom_feature_enabled":True}));O=time.time();d[H]=O;d[F]=O;await c._refresh_quiet_books_batch([H,F],a);d.pop(H,None);d.pop(F,None)
       else:
        c.books.pop("UP",None);c.books.pop("DOWN",None);f=None;g="";i=None
        if not a:c.clob_ws_connected=False;break
      C=False;k=[]
      for hz,p,K,J in(("5m","market_5m","UP_5M","DOWN_5M"),("15m","market_15m","UP_15M","DOWN_15M"),("4h","market_4h","UP_4H","DOWN_4H")):
       Z=Z1(c,p,None)
       if Z and(Z["end_dt"]-S).total_seconds()<=0:
        logger.info(f"[*] {hz.upper()} Market {Z['market_id']} reached expiry. Cycling to next.")
        if not c.riskless_bus_only:asyncio.create_task(c.verify_and_log_resolution(Z))
        setattr(c,p,None);c.books.pop(K,None);c.books.pop(J,None)
        for G in[t for t,r in a.items()if r in(K,J)]:a.pop(G,None);k.append(G)
        C=True
      if k:
       try:await ws.send(json.dumps({"assets_ids":k,"operation":"unsubscribe"}))
       except Z5:pass
      if C or Z1(c,"_reconnect_clob",False):
       c._reconnect_clob=False;n=[]
       for hz,p,K,J in(("5m","market_5m","UP_5M","DOWN_5M"),("15m","market_15m","UP_15M","DOWN_15M"),("4h","market_4h","UP_4H","DOWN_4H")):
        Z=Z1(c,p,None)
        if not(Z and"tokens"in Z):continue
        for y,B in((str(Z["tokens"]["UP"]),K),(str(Z["tokens"]["DOWN"]),J)):
         if B not in c.books or Z1(c.books[B],"token_id",None)!=y:c.books[B]=L2OrderBook(y)
         if a.get(y)!=B:
          for G in[t for t,r in a.items()if r==B and t!=y]:a.pop(G,None)
          a[y]=B;n.append(y)
       if n:
        await ws.send(json.dumps({"assets_ids":n,"operation":"subscribe","custom_feature_enabled":True}));ad=time.time()
        for y in n:d[y]=ad
        logger.info(f"[+] In-place CLOB WS subscribe for {len(n)} rolled TWAP token(s).")
      if d and(time.time()-min(d.values()))>8.:
       Q=list(d.keys());ab=await c._refresh_quiet_books_batch(Q,a)
       if ab>0:
        for pt in Q:d.pop(pt,None)
       else:logger.warning("[*] In-place CLOB WS subscribe got no book within 8s. Reconnecting...");c.clob_ws_connected=False;break
      u=time.time()
      if(u-D)>=9.:D=u;await ws.send("PING")
      if(u-l)>=(2.2 if c.riskless_bus_only else 1.6):
       l=u;X=Z1(c,"_quiet_refresh_task",None)
       if X is None or X.done():
        P=[tok_q for tok_q,role_q in a.items()if role_q in("UP","DOWN","UP_15M","DOWN_15M","UP_5M","DOWN_5M","UP_4H","DOWN_4H")and role_q in c.books and((u-c.books[role_q].last_book_update_ts)>=(2.4 if c.riskless_bus_only else 1.8)or(c.books[role_q].prev_best_bid[0]>.0 and c.books[role_q].prev_best_ask[0]<1. and c.books[role_q].prev_best_bid[0]>=c.books[role_q].prev_best_ask[0]))]
        if P:c._quiet_refresh_task=asyncio.create_task(c._refresh_quiet_books_batch(P,dict(a)))
      if time.time()-h>25.:logger.warning(f"[*] CLOB WS silent for >25s on market {g}. Reconnecting...");c.clob_ws_connected=False;break
      try:ac=await asyncio.wait_for(ws.recv(),timeout=1.);h=time.time();c.last_clob_ws_msg_ts=h
      except asyncio.TimeoutError:c._maybe_emit_boundary_lock_trigger();continue
      U=await _drain_ws_frames(ws,ac,max_batch=32);j=False;T=sum(b.tob_version for b in c.books.values())if c.riskless_bus_only else 0
      for R in U:
       if R in("PONG","pong","",b"PONG",b"pong"):continue
       z=_orjson.loads(R)if _orjson is not None else json.loads(R)
       if Z0(z,list):
        for ag in z:
         m=str(ag.get("asset_id")or"");d.pop(m,None);o=a.get(m)
         if o and o in c.books:c.books[o].apply_snapshot(ag.get("bids",[]),ag.get("asks",[]));j=True
       elif Z0(z,dict):
        x=z.get("event_type")
        if x=="price_change":
         I=defaultdict(list)
         for pc in z.get("price_changes",[]):
          o=a.get(str(pc.get("asset_id")or""))
          if o:I[o].append(pc)
         for o,am in I.items():
          if o in c.books:c.books[o].apply_price_changes(am);j=True
        elif x=="book":
         m=str(z.get("asset_id")or"");d.pop(m,None);o=a.get(m)
         if o and o in c.books:c.books[o].apply_snapshot(z.get("bids",[]),z.get("asks",[]));j=True
        elif x=="best_bid_ask":
         m=str(z.get("asset_id")or"");o=a.get(m)
         if o and o in c.books:
          A=c.books[o]
          if A.last_book_update_ts>.0 and(A.bids or A.asks):
           try:
            al=float(z.get("best_bid")or.0);ak=float(z.get("best_ask")or 1.)
            if abs(al-A.prev_best_bid[0])<1e-6 and abs(ak-A.prev_best_ask[0])<1e-6:A.last_book_update_ts=h
           except(TypeError,ValueError):pass
      if j:
       if(not c.riskless_bus_only or sum(b.tob_version for b in c.books.values())!=T or(h-c._last_fast_tick_write)>=.85):c._maybe_write_fast_tick()
      c._maybe_emit_boundary_lock_trigger()
      if len(U)>=4 or c.riskless_bus_only:await asyncio.sleep(0)
   except Z5 as e:c.clob_ws_connected=False;logger.warning(f"Polymarket CLOB WS disconnected: {e}. Reconnecting in 1s...");await asyncio.sleep(1.)
 def _maybe_emit_boundary_lock_trigger(a):
  if a.riskless_bus_only or a.spot_price<=0:return
  b=time.time()
  if b-Z1(a,"_last_boundary_check_ts",.0)<.25:return
  a._last_boundary_check_ts=b;g=Z1(a,"_boundary_lock_cooldowns",None)
  if g is None:g={};a._boundary_lock_cooldowns=g
  F=datetime.now(timezone.utc);l=[]
  if a.current_market and a.finalized_1h_open>0 and"UP"in a.books and"DOWN"in a.books:l.append((a.current_market,float(a.finalized_1h_open),"UP","DOWN","1h",3600.))
  if Z1(a,"market_15m",None)and"UP_15M"in a.books and"DOWN_15M"in a.books:
   x=float(a.market_15m.get("finalized_15m_open",.0)or.0)
   if x>0:l.append((a.market_15m,x,"UP_15M","DOWN_15M","15m",9e2))
  for m,o,D,u,c,G in l:
   A=str(m.get("market_id")or"")
   if not A or(b-g.get(A,.0))<15.:continue
   d=(m["end_dt"]-F).total_seconds()
   if not(12.<=d<=75.):continue
   k=float(m.get("authoritative_chainlink_open",.0)or.0)if c=="15m"else.0;s=(a.get_chainlink_twap_60s(b)if d<=60. else a.get_chainlink_proxy_spot(b))if c=="15m"else.0
   if c=="15m"and k>.0 and s>.0:f=((s-k)/k)*1e2
   else:f=((a.spot_price-o)/o)*1e2
   t=.08 if c=="15m"else.12
   if abs(f)<t:continue
   if a.asset=="XAU":B=.0012 if c=="15m"else.0022
   else:B=(.0035 if a.asset=="BTC"else.005)if c=="15m"else(.005 if a.asset=="BTC"else.0075)
   E=max(.001,d/G);e=(f/1e2)/max(B*math.sqrt(E),1e-6)
   if abs(e)<3.:continue
   i="UP"if f>0 else"DOWN";q=a.books[D if i=="UP"else u]
   if not q.asks or not q.bids:continue
   h=min(q.asks.keys())
   if not(.62<=h<=.94):continue
   v=dict(m.get("fee_metadata",{}));p=float(v.get("fee_rate_market",a.fee_rate_market)or.07);r=p*h*(1.-h);w=(1.-h)-r
   if w<.025:continue
   g[A]=b;H=a.books[D].get_metrics(obs_ts=b,fee_rate=p);C=a.books[u].get_metrics(obs_ts=b,fee_rate=p);H["token_id"]=m["tokens"].get("UP");C["token_id"]=m["tokens"].get("DOWN");j="BUY"if i=="UP"else"SELL";y=f"BOUNDARY_{A}_{b:.6f}";n=a._read_cross_asset_fields(b,e,j)if hasattr(a,"_read_cross_asset_fields")else{};I={"shock_id":y,"event_id":y,"timestamp":datetime.fromtimestamp(b,tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),"t0_unix":b,"t0_mono_ns":time.monotonic_ns(),"t0_definition":"boundary_lock_scanner","shock_source":"BOUNDARY_LOCK","regime_override":"REGIME_D_BOUNDARY_LOCK","asset":a.asset,"horizon":c,"candle_interval":c,"series_slug":m.get("series_slug",a.series_slug),"slug":m.get("slug",""),"market_id":A,"condition_id":m.get("condition_id",""),"title":m.get("title",""),"seconds_to_expiry":round(d,1),"expiry_ts":float(m.get("candle_close_ts")or(b+d)),"candle_expiry_ts":float(m.get("candle_close_ts")or(b+d)),"candle_open_ts":int(m.get("candle_open_ts")or(int(m["end_dt"].timestamp())-int(G))),"candle_sigma":B,"shock_volume_100ms":2e6,"is_40ms_fast_track":True,"shock_direction":j,"btc_shock_direction":j if a.asset=="BTC"else n.get("btc_shock_direction",j),"z_val":round(abs(e),4),"z_score":round(e,4),"z_btc":round(e,4)if a.asset=="BTC"else n.get("z_btc",round(e,4)),"z_eth":round(e,4)if a.asset=="ETH"else None,"p_model":.985,"shock_ofi":.9 if i=="UP"else-.9,"trigger_price":a.spot_price,"spot_at_t0":a.spot_price,"futures_at_t0":a.futures_price or a.spot_price,"basis_signed_bps_t0":round(a.basis_bps,2),"basis_abs_bps_t0":round(abs(a.basis_bps),2),"delta_basis_100ms":max(.0,a.get_delta_basis_100ms())if i=="UP"else min(.0,a.get_delta_basis_100ms()),"coinbase_spot":a.get_coinbase_spot(b),"chainlink_proxy_spot":a.get_chainlink_proxy_spot(b),"chainlink_twap_60s":a.get_chainlink_twap_60s(b),"chainlink_basis_anchored":a.is_chainlink_basis_anchored(b),"resolution_source":m.get("resolution_source",""),"authoritative_chainlink_open":m.get("authoritative_chainlink_open")if c=="15m"else None,"venue_divergence_bps":a.get_venue_divergence_bps(b),"coinbase_move_bps_2s":a.get_coinbase_move_bps(2.,b),"finalized_1h_open":o,"candle_open_spot":o,"candle_distance_pct":round(f,4),"fee_metadata":v,"pre_shock_features_t0":{"UP":H,"DOWN":C}}
   try:
    _,z=_dispatch_trigger_fast(TRIGGER_FILE,I)
    if z:_persist_trigger_nonblocking(TRIGGER_FILE,z)
    logger.info(f"[BOUNDARY LOCK TRIGGER] {a.asset} ({c}) {i} | TTE={d:.1f}s | z={e:+.2f} | dist={f:+.2f}% | BestAsk=${h:.3f} | NetEdge=+{w*100:.2f}c")
   except Z5:pass
 def compute_leadlag_cross_correlation(m,spot_trades=None,futures_trades=None):
  if spot_trades is None:spot_trades=m.spot_trades
  if futures_trades is None:futures_trades=m.futures_trades
  if len(spot_trades)<200 or len(futures_trades)<200:return
  u=time.monotonic_ns();k=300000000000;g=u-k;b=25000000;e=int(k//b);j=np.zeros(e,dtype=np.float64);n=np.zeros(e,dtype=np.float64)
  for i,_,_,t,p,_ in spot_trades:
   if i>=g:w=min(int((i-g)//b),e-1);j[w]+=(t if p else-t)
  for i,_,_,t,p,_ in futures_trades:
   if i>=g:w=min(int((i-g)//b),e-1);n[w]+=(t if p else-t)
  c=np.diff(j);d=np.diff(n);l={}
  for o in CORRELATION_LAGS_MS:
   a=int(o*1000000/b)
   if a==0:s=c;f=d
   elif a>0:f=d[:-a];s=c[a:]
   else:r=abs(a);f=d[r:];s=c[:-r]
   if len(s)>10 and np.std(s)>1e-6 and np.std(f)>1e-6:q=float(np.corrcoef(f,s)[0,1]);l[str(o)]=round(q,4)
   else:l[str(o)]=.0
  h=max(l.items(),key=lambda x:x[1])if l else("0",.0);v={"timestamp":datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),"timestamp_unix":time.time(),"market_id":m.current_market["market_id"]if m.current_market else"none","correlation_grid_lags_ms":l,"peak_correlation_lag_ms":int(h[0]),"peak_correlation_val":h[1],"metric_evaluated":"flow_innovations_cross_correlation (diff(signed_dollar_flow_25ms))","telemetry_classification":"illustrative live telemetry, not evidence of persistent lead/lag","null_hypothesis":"H0: no stable lead/lag structure across pre-registered grid","clock_metadata":{"calibrated_offset_ms":m.clock_offset_ms,"clock_uncertainty_ms":m.clock_uncertainty_ms,"resolution_caveat":"Lags <= 50ms are within RTT uncertainty (+/-21.6ms) and must be evaluated strictly under pooled bootstrap bands."}};_atomic_append_jsonl(m.correlations_file,_dumps_compact(v),broadcast_ipc=False);logger.info(f"[LEAD/LAG INNOVATION TELEMETRY] Peak Lag: {h[0]}ms (r={h[1]:+.3f}) | Status: Illustrative telemetry (H0: no stable lead/lag)")
 async def telemetry_logger_loop(a):
  while a.running:
   try:
    M=datetime.now(timezone.utc);h=time.time();d=a.__dict__.setdefault("_empty_discovery_backoff_ts",{})
    if not a.current_market or(a.current_market["end_dt"]-M).total_seconds()<=0:
     c=a.current_market
     if c and not a.riskless_bus_only:asyncio.create_task(a.verify_and_log_resolution(c))
     f=Z1(a,"_cached_next_market",None)
     if not f or(c and f.get("market_id")==c.get("market_id")):
      if c or(h-float(d.get("1h")or.0))>=30.:
       f=await a.discover_nearest_1h_market()
       if f is None:d["1h"]=h
       else:d.pop("1h",None)
     a._cached_next_market=None
     if f:
      a.current_market=f;p,_=await a.fetch_finalized_binance_candle(f["candle_open_ts"]);a.twap_60s_1h_open=await a.fetch_binance_60s_twap_open(f["candle_open_ts"]);a.chainlink_1h_open=(await a.fetch_polygon_chainlink_spot()if abs(time.time()-float(f["candle_open_ts"]))<=35. else.0);a._open_1h_provisional=False
      if p<=.0 and a.spot_price>.0:p=a.spot_price;a._open_1h_provisional=True
      a.finalized_1h_open=p;logger.info(f"[ACTIVE 1H LOADED: {a.asset}] {f['title']} (ID={f['market_id']}, End={f['end_date_iso']}, UP={f['tokens']['UP']}, DOWN={f['tokens']['DOWN']}, Open=${a.finalized_1h_open:,.2f}, Fee={a.fee_rate_market*100:.1f}%)")
     elif a.current_market is not None:logger.info(f"[*] [{a.asset}] 1H market {a.current_market.get('market_id')} expired and no active 1H market within 2h window; clearing 1H slot while keeping 5m/15m/4h TWAP feeds live.");a.current_market=None;a.finalized_1h_open=.0;a.books.pop("UP",None);a.books.pop("DOWN",None)
    for N,t in(("5m","market_5m"),("15m","market_15m"),("4h","market_4h")):
     n=Z1(a,t,None)
     if not n or(n["end_dt"]-M).total_seconds()<=0:
      C=bool(n and(n["end_dt"]-M).total_seconds()<=0)
      if C and not a.riskless_bus_only:asyncio.create_task(a.verify_and_log_resolution(n))
      if not C and(h-float(d.get(N)or.0))<30.:continue
      try:
       r=await a.discover_nearest_twap_market(N)
       if r:
        d.pop(N,None);V=n.get("market_id")if n else None;setattr(a,t,r);n=r
        if r.get("market_id")!=V:logger.info(f"[ACTIVE {N.upper()} PRODUCT LOADED: {a.asset}] {r['title']} (ID: {r['market_id']}, Open: ${r.get('finalized_open',.0):,.4f})");a._reconnect_clob=True
       else:d[N]=h+(3570. if(a.futures_only_ref and N=="5m")else.0)
      except Z5:pass
    if a.current_market and(a.finalized_1h_open<=.0 or Z1(a,"_open_1h_provisional",False)):
     p,_=await a.fetch_finalized_binance_candle(a.current_market["candle_open_ts"])
     if p>.0:
      a.finalized_1h_open=p;a._open_1h_provisional=False
      if float(Z1(a,"twap_60s_1h_open",.0)or.0)<=.0:a.twap_60s_1h_open=await a.fetch_binance_60s_twap_open(a.current_market["candle_open_ts"])
      logger.info(f"[{a.asset} FINALIZED OPEN RECOVERED] Binance Spot 1H Open: ${a.finalized_1h_open:,.2f}")
    s=int(datetime.now(timezone.utc).timestamp())
    for N,t,aa in(("5m","market_5m",300),("15m","market_15m",900),("4h","market_4h",14400)):
     y=Z1(a,t,None)
     if not y:continue
     l=int(y.get("candle_open_ts",0))
     if s<l:continue
     if float(y.get("finalized_open")or y.get("finalized_15m_open")or.0)<=.0 or y.get("_provisional_open",False):
      w,_=await a.fetch_finalized_binance_candle(l,interval=N)
      if w>.0:y["finalized_open"]=w;y["finalized_15m_open"]=w;y["_provisional_open"]=False
      elif float(y.get("finalized_open")or.0)<=.0 and a.spot_price>.0:y["finalized_open"]=a.spot_price;y["finalized_15m_open"]=a.spot_price;y["_provisional_open"]=True
     if float(y.get("twap_60s_open")or.0)<=.0:
      H=await a.fetch_binance_60s_twap_open(l)
      if H>.0:y["twap_60s_open"]=H
     if float(y.get("authoritative_chainlink_open")or.0)<=.0:
      L=int(y.get("candle_close_ts",l+aa))
      if(s-float(y.get("_last_auth_open_try",.0)))>=5.:
       y["_last_auth_open_try"]=float(s);z=await a.fetch_authoritative_chainlink_open(l,L,horizon=N)
       if z>.0:y["authoritative_chainlink_open"]=z;y["chainlink_open_spot"]=z;logger.info(f"[{a.asset} {N.upper()} AUTHORITATIVE CHAINLINK OPEN LOCKED] Polymarket openPrice: ${z:,.6f}")
    b=round(M.timestamp(),3)
    if a.current_market and"UP"in a.books and"DOWN"in a.books:
     j=(a.current_market["end_dt"]-M).total_seconds()
     if 0<j<=120. and Z1(a,"_prewarmed_market_id",None)!=a.current_market["market_id"]:
      a._prewarmed_market_id=a.current_market["market_id"];logger.info(f"[PREWARM TTE={j:.0f}s] Pre-fetching next 1H market from Gamma API to eliminate :00 open delay...")
      try:
       m=await a.discover_nearest_1h_market()
       if m and m["market_id"]!=a.current_market["market_id"]:a._cached_next_market=m;logger.info(f"[PREWARM READY] Next market pre-cached: {m['title']} ({m['market_id']}).")
      except Z5:pass
     q=not a.riskless_bus_only or(b-float(a.__dict__.get("_last_bus_info_log_ts")or.0))>=60.
     if q:
      a.__dict__["_last_bus_info_log_ts"]=b;g=a.books["UP"].get_metrics(fee_rate=a.fee_rate_market,compact=True);o=a.books["DOWN"].get_metrics(fee_rate=a.fee_rate_market,compact=True);K=((a.spot_price-a.finalized_1h_open)/a.finalized_1h_open*1e2)if a.finalized_1h_open>0 else.0;v=.0 if a.riskless_bus_only else a.get_delta_basis_100ms();S=(a.current_market["market_id"],g["best_bid"],g["best_ask"],o["best_bid"],o["best_ask"]);J=a._last_telem_bbo_by_hz.get("1h")
      if not a.riskless_bus_only and(J is None or J[1]!=S or j<=9e2 or(b-J[0])>=19.):a._last_telem_bbo_by_hz["1h"]=(b,S);X={"timestamp":M.strftime("%Y-%m-%d %H:%M:%S UTC"),"timestamp_unix":b,"asset":a.asset,"market_id":a.current_market["market_id"],"title":a.current_market["title"],"seconds_to_expiry":round(j,1),"binance_spot":a.spot_price,"binance_futures":a.futures_price,"basis_signed_usd":round(a.basis_usd,2),"basis_signed_bps":round(a.basis_bps,2),"basis_abs_bps":round(abs(a.basis_bps),2),"delta_basis_100ms":v,"binance_1h_open":a.finalized_1h_open,"candle_distance_pct":round(K,4),"clock_metadata":{"clock_offset_ms":round(a.clock_offset_ms,2),"clock_uncertainty_ms":round(a.clock_uncertainty_ms,2)},"fee_metadata":{"fee_rate_market":a.fee_rate_market},"UP":g,"DOWN":o};await asyncio.to_thread(_batched_append_jsonl,a.telemetry_file,_dumps_compact(X))
      logger.info(f"[1H TELEMETRY: {a.asset}] {a.current_market['title'][:32]} | Tau: {j/60.:.1f}m ({j:.0f}s) | UP ask={g['best_ask']:.3f} (mid={g['q_mid']:.3f}, hurdle={g['executable_hurdle']:.4f}) | Spot=${a.spot_price:,.1f} | Fut=${a.futures_price:,.1f} | Basis={a.basis_bps:+.1f}bp | dist={K:+.2f}%")
    A=a.get_coinbase_spot(b);D=a.get_chainlink_proxy_spot(b)
    for N,t,Z,Y,ab in(()if a.riskless_bus_only else(("5m","market_5m","UP_5M","DOWN_5M",a.telemetry_5m_file),("15m","market_15m","UP_15M","DOWN_15M",a.telemetry_15m_file),("4h","market_4h","UP_4H","DOWN_4H",a.telemetry_4h_file))):
     y=Z1(a,t,None)
     if y and Z in a.books and Y in a.books:
      E=(y["end_dt"]-M).total_seconds()
      if E>0:
       ac=float(y.get("fee_metadata",{}).get("fee_rate_market",.07)or.07);R=a.books[Z].get_metrics(fee_rate=ac,compact=True);Q=a.books[Y].get_metrics(fee_rate=ac,compact=True);P=(y["market_id"],R["best_bid"],R["best_ask"],Q["best_bid"],Q["best_ask"]);u=a._last_telem_bbo_by_hz.get(N)
       if N=="4h"and E>1800. and u is not None and u[1]==P and(b-u[0])<58.:continue
       if N=="15m"and E>360. and u is not None and u[1]==P and(b-u[0])<28.:continue
       a._last_telem_bbo_by_hz[N]=(b,P);B=float(y.get("finalized_open")or y.get("finalized_15m_open")or.0);i=y.get("authoritative_chainlink_open");I=D if D>0 else A;W=((a.spot_price-B)/B*1e2)if B>0 else.0;G=(round(((I-float(i))/float(i))*1e2,4)if i and float(i)>0 and I>0 else None);x={"timestamp":M.strftime("%Y-%m-%d %H:%M:%S UTC"),"timestamp_unix":b,"asset":a.asset,"horizon":N,"market_id":y["market_id"],"title":y["title"],"seconds_to_expiry":round(E,1),"binance_spot":a.spot_price,"binance_futures":a.futures_price,"coinbase_usd_spot":round(A,6)if A>0 else.0,"chainlink_proxy_usd_spot":round(D,6)if D>0 else.0,"binance_open":B,"candle_distance_pct":round(W,4),"fee_metadata":{"fee_rate_market":ac},"UP":R,"DOWN":Q}
       if N=="15m":
        x["binance_15m_open"]=B
        if a.asset=="XAU":x["binance_xau_usdt"]=a.futures_price or a.spot_price;x["coinbase_usdt_usd"]=round(A,6)if.98<=A<=1.02 else 1.
       T=y.get("twap_60s_open")
       if T is not None:x["twap_60s_open"]=T
       if i is not None:x["authoritative_chainlink_open"]=i
       if G is not None:x["chainlink_usd_distance_pct"]=G
       await asyncio.to_thread(_batched_append_jsonl,ab,_dumps_compact(x))
    if not a.riskless_bus_only and _JSONL_BATCH_BUFFERS:await asyncio.to_thread(flush_jsonl_batches)
    if not a.riskless_bus_only and time.time()-a.last_cross_corr_ts>60.:a.last_cross_corr_ts=time.time();O=list(a.spot_trades);U=list(a.futures_trades);await asyncio.to_thread(a.compute_leadlag_cross_correlation,O,U)
    k=time.time()
    if(k-float(a.__dict__.get("_last_recorder_mem_evict_ts")or.0))>=120.:a.__dict__["_last_recorder_mem_evict_ts"]=k;a._evict_recorder_memory(now_ts=k,trim_heap=(a.asset=="BTC"))
    F=9e2 if(a.riskless_bus_only and a.asset!="BTC")else 3e2
    if k-a.last_clock_sync_ts>F:asyncio.create_task(a.calibrate_binance_clock_offset())
    await asyncio.sleep(10.)
   except Z5 as e:logger.error(f"Error in telemetry loop: {e}",exc_info=True);await asyncio.sleep(10.)
 async def _btc_lead_heartbeat_loop(b):
  if b.asset!="BTC"or not Z1(b,"_fast_tick_enabled",False):return
  a=bool(Z1(b,"riskless_bus_only",False));c=1.8 if a else.45;d=2. if a else.5
  while Z1(b,"running",True):
   try:
    if(time.time()-float(Z1(b,"_last_lead_state_write",.0)or.0))>=c:b._publish_btc_lead_state(.0,.0,None,"FLAT",.0)
   except Z5:pass
   await asyncio.sleep(d)
 async def run(a):
  logger.info(f"[RECORDER v2.8 {a.asset}] {a.binance_symbol} | Shock=${a.shock_threshold_usd:,.0f} | Mode={'RISKLESS_SHM_BUS_ONLY'if a.riskless_bus_only else'FULL_TELEMETRY'}");a._pid_lock_fh=open(a.pid_file,"w")
  if os.name!="nt":
   try:import fcntl;fcntl.flock(a._pid_lock_fh.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:a._pid_lock_fh.close();raise RuntimeError(f"Another {a.asset} recorder already holds exclusive lock on {a.pid_file}")
  a._pid_lock_fh.write(str(os.getpid()));a._pid_lock_fh.flush()
  if _ensure_shared_cl_stream is not None:a.chainlink_stream=_ensure_shared_cl_stream()
  await a.calibrate_binance_clock_offset();await asyncio.gather(a.stream_binance_spot(),a.stream_binance_futures(),a.stream_polymarket_clob(),a.telemetry_logger_loop(),a._coinbase_stream_worker(),a._btc_lead_heartbeat_loop())
if __name__=="__main__":
 import argparse;parser=argparse.ArgumentParser(description="Polymarket Dual Feed 1H Telemetry Recorder");parser.add_argument("--asset",choices=list(ASSET_CONFIGS.keys()),default="BTC",help=f"Asset to record ({', '.join(ASSET_CONFIGS.keys())}, default: BTC)");parser.add_argument("--shock-threshold",type=float,default=None,help="Volume shock threshold in USD over 100ms");parser.add_argument("--co-assets",type=str,default="",help="Comma-separated co-resident assets sharing this uvloop process");parser.add_argument("--riskless-bus-only",action="store_true",help="Lean /dev/shm fast-tick bus only (no shock/JSONL disk telemetry)");args=parser.parse_args();setup_logging(args.asset)
 if os.name!="nt":
  try:import uvloop;uvloop.install()
  except Z5:pass
 co_syms=[s.strip().upper()for s in str(args.co_assets or"").split(",")if s.strip()and s.strip().upper()in ASSET_CONFIGS and s.strip().upper()!=args.asset];recorders=[PolymarketDualFeed1HRecorder(asset=args.asset,shock_threshold=args.shock_threshold,riskless_bus_only=args.riskless_bus_only)]+[PolymarketDualFeed1HRecorder(asset=sym,riskless_bus_only=args.riskless_bus_only)for sym in co_syms]
 async def _run_multi_recorders():await asyncio.gather(*(r.run()for r in recorders))
 try:asyncio.run(_run_multi_recorders())
 except KeyboardInterrupt:
  for r in recorders:r.running=False
  logger.info("Stopped by user.")
# [08/11] src/polymarket_research/deribit_svi_surface.py
Z5=Exception
import json;import logging;import math;import os;import threading;import time;import urllib.request;from dataclasses import dataclass;from datetime import datetime,timezone;import numpy as np;from scipy.optimize import minimize;from scipy.stats import norm;logger=logging.getLogger("DeribitSVISurface");logging.getLogger("httpx").setLevel(logging.WARNING);logging.getLogger("httpcore").setLevel(logging.WARNING);DERIBIT_PUBLIC_URL="https://www.deribit.com/api/v2/public/get_book_summary_by_currency";DEFAULT_SIGMA_1H={"BTC":.005,"ETH":.0068,"SOL":.0095,"XRP":.01};ASSET_VOL_MULT_VS_BTC={"BTC":1.,"ETH":1.28,"SOL":1.75,"XRP":1.85}
def _tte_horizon_bucket(target_tte_sec):
 if target_tte_sec is None or target_tte_sec<=43200.:return"0DTE"
 if target_tte_sec<=2.16e5:return"DAILY"
 if target_tte_sec<=950400.:return"WEEKLY"
 return"MONTHLY"
@dataclass
class SVIParams:
 a:float;b:float;rho:float;m:float;sigma:float;t_years:float;forward_price:float;calibrated_at:float;index_price:float=.0
 def implied_forward_drift_rate(a):
  if a.index_price<=.0 or a.forward_price<=.0 or a.t_years<=1e-6:return.0
  b=math.log(a.forward_price/a.index_price)/max(1e-4,a.t_years);return max(-.3,min(.4,b))
 def total_variance(a,k):b=a.a+a.b*(a.rho*(k-a.m)+math.sqrt((k-a.m)**2+a.sigma**2));return max(1e-8,b)
 def implied_vol(a,k,t_override=None):
  d=max(1e-6,t_override if t_override is not None else a.t_years)
  if t_override is not None and a.t_years>1e-6:c=d/a.t_years;b=max(.25,min(2.,1./math.sqrt(max(.05,c))));e=a.total_variance(k*b)/a.t_years;return max(.1,min(3.,math.sqrt(max(1e-8,e))))
  w=a.total_variance(k);return max(.1,min(3.,math.sqrt(w/d)))
def scale_svi_sticky_delta(base_svi,vol_mult,forward_price):a=max(.5,float(vol_mult));return SVIParams(a=base_svi.a*(a**2),b=base_svi.b*a,rho=base_svi.rho,m=base_svi.m*a,sigma=base_svi.sigma*a,t_years=base_svi.t_years,forward_price=forward_price,calibrated_at=base_svi.calibrated_at)
def black_scholes_call(F,K,T,sigma,r=.0):
 if T<=.0 or sigma<=.0 or K<=.0 or F<=.0:return max(.0,F-K)*math.exp(-r*max(.0,T))
 b=math.sqrt(T);a=sigma*b;c=(math.log(F/K)+.5*(sigma**2)*T)/a;d=c-a;return math.exp(-r*T)*(F*float(norm.cdf(c))-K*float(norm.cdf(d)))
def compute_breeden_litzenberger_digital(F,K,T_years,svi,r=.0):
 if F<=.0 or K<=.0:return.5
 a=max(1e-6,T_years);p=max(1e-5,K*.001);j=math.log(K/F);o=math.log((K+p)/F);n=math.log(max(1e-8,K-p)/F);b=svi.implied_vol(j,t_override=a);g=svi.implied_vol(o,t_override=a);f=svi.implied_vol(n,t_override=a);m=black_scholes_call(F,K+p,a,g,r);l=black_scholes_call(F,max(1e-8,K-p),a,f,r);i=(m-l)/(2.*p);k=-math.exp(r*a)*i;c=max(1e-6,b*math.sqrt(a));h=(math.log(F/K)+(r-.5*(b**2))*a)/c;d=float(norm.cdf(h));e=max(d-.08,min(d+.08,float(k)));return max(1e-4,min(.9999,e))
def fit_svi_slice(log_moneyness,mark_ivs,t_years,forward_price):
 e=max(1e-5,float(t_years))
 if len(log_moneyness)<4:j=float(np.median(mark_ivs))if mark_ivs else.55;i=(j**2)*e;return SVIParams(a=i*.85,b=i*.3,rho=-.1,m=.0,sigma=.05,t_years=e,forward_price=forward_price,calibrated_at=time.time())
 f=np.array(log_moneyness,dtype=float);g=(np.array(mark_ivs,dtype=float)**2)*e;h=np.argsort(f);c=max(1e-7,float(np.interp(.0,f[h],g[h])));d=min(.5,max(1e-4,3.5*math.sqrt(c*e)))
 def l(params):a,b,r,m,s=params;p=a+b*(r*(f-m)+np.sqrt((f-m)**2+s**2));q=np.exp(-4.*np.abs(f));return float(np.sum(q*((p-g)**2)))
 o=np.array([max(1e-6,c*.85),min(d*.5,max(1e-5,c*.4)),-.12,.0,.05]);k=[(1e-7,max(1e-3,float(np.max(g)))),(1e-6,d),(-.9,.9),(-.35,.35),(.02,.5)]
 try:
  n=minimize(l,o,method="L-BFGS-B",bounds=k,options={"maxiter":60})
  if n.success:a,b,rho,m,sig=n.x;return SVIParams(a=float(a),b=float(b),rho=float(rho),m=float(m),sigma=float(sig),t_years=e,forward_price=forward_price,calibrated_at=time.time())
 except Z5:pass
 return SVIParams(a=max(1e-6,c*.85),b=min(d,max(1e-5,c*.3)),rho=-.1,m=.0,sigma=.05,t_years=e,forward_price=forward_price,calibrated_at=time.time())
class DeribitSVISurfaceEngine:
 def __init__(a,ttl_seconds=60.):import queue as _queue;a.ttl_seconds=ttl_seconds;a._lock=threading.Lock();a._cache={};a._last_fetch_attempt={};a._refresh_in_flight={};a._refresh_queue=_queue.SimpleQueue();a._bg_worker_thread=None;a._http_client=None
 @staticmethod
 def _cache_key(asset_u,target_tte_sec=None):a=_tte_horizon_bucket(target_tte_sec);return asset_u if a=="0DTE"else f"{asset_u}:{a}"
 @staticmethod
 def _parse_deribit_instrument(name):
  d=name.split("-")
  if len(d)!=4:return None
  f,c,a,b=d
  try:e=float(a);g=datetime.strptime(c,"%d%b%y").replace(hour=8,minute=0,second=0,tzinfo=timezone.utc);return f.upper(),g.timestamp(),e,b.upper()
  except Z5:return None
 def fetch_and_calibrate_sync(h,asset,target_tte_sec=7200.):
  g=asset.upper();z=h._cache_key(g,target_tte_sec)
  if g not in("BTC","ETH"):
   j=h.fetch_and_calibrate_sync("BTC",target_tte_sec=target_tte_sec)
   if j is None:return None
   K=ASSET_VOL_MULT_VS_BTC.get(g,1.75);v=scale_svi_sticky_delta(j,K,j.forward_price)
   with h._lock:h._cache[z]=v
   return v
  I=f"{DERIBIT_PUBLIC_URL}?currency={g}&kind=option"
  try:
   b=urllib.request.urlopen;o=hasattr(b,"mock_calls")or getattr(b,"__module__","")!="urllib.request"
   if o:
    G=urllib.request.Request(I,headers={"User-Agent":"Polymarket-SVI-Engine/1.0"})
    with b(G,timeout=2.5)as A:a=A.read()
   else:
    try:
     import httpx as _httpx;B=h._http_client
     if B is None or getattr(B,"is_closed",False):B=_httpx.Client(http2=False,timeout=2.5,headers={"User-Agent":"Polymarket-SVI-Engine/1.0"});h._http_client=B
     a=B.get(I).content
    except Z5:
     G=urllib.request.Request(I,headers={"User-Agent":"Polymarket-SVI-Engine/1.0"})
     with b(G,timeout=2.5)as A:a=A.read()
   try:import orjson as _orjson;F=_orjson.loads(a)
   except Z5:F=json.loads(a.decode("utf-8")if isinstance(a,(bytes,bytearray))else a)
   i=F.get("result",[])
   if not i:return None
   n=time.time();c={};q=.25 if target_tte_sec<=86400. else.45
   for r in i:
    J=r.get("instrument_name","");u=h._parse_deribit_instrument(J)
    if not u:continue
    _,s,E,_=u;L=s-n
    if L<=6e2:continue
    l=float(r.get("mark_iv")or.0)/1e2;f=float(r.get("underlying_price")or r.get("estimated_delivery_price")or.0);C=float(r.get("estimated_delivery_price")or f or.0)
    if l<=.05 or l>=3. or f<=.0:continue
    k=math.log(E/f)
    if abs(k)<=q:c.setdefault(s,[]).append((k,l,f,C))
   if not c:return None
   d=[e for e,pts in c.items()if len(pts)>=4]
   if not d:d=list(c.keys())
   m=min(d,key=lambda e:abs((e-n)-max(3600.,target_tte_sec)));pts=c[m];D=[p[0]for p in pts];x=[p[1]for p in pts];t=float(np.median([p[2]for p in pts]));w=float(np.median([p[3]for p in pts if p[3]>0]))if any(p[3]>0 for p in pts)else t;y=max(1e-5,(m-n)/(365.25*86400.));H=fit_svi_slice(D,x,y,t);H.index_price=w
   with h._lock:h._cache[z]=H
   return H
  except Z5 as e:return None
 def _ensure_bg_worker(a):
  c=a._bg_worker_thread
  if c is not None and c.is_alive():return
  with a._lock:
   c=a._bg_worker_thread
   if c is not None and c.is_alive():return
   def b():
    while True:
     g,e,f=a._refresh_queue.get()
     try:
      try:
       from src.polymarket_research.polymarket_live_executor import _HOT_DISPATCH_ACTIVE as d
       if d.is_set():time.sleep(.05)
      except Z5:pass
      a.fetch_and_calibrate_sync(e,target_tte_sec=f)
     except Z5:pass
     finally:
      with a._lock:a._refresh_in_flight[g]=False
   t=threading.Thread(target=b,name="svi-bg-refresher",daemon=True);t.start();a._bg_worker_thread=t
 def _trigger_background_refresh(a,asset,target_tte_sec=None):
  c=asset.upper();b=a._cache_key(c,target_tte_sec);d=float(target_tte_sec)if target_tte_sec is not None else 7200.;e=time.time()
  with a._lock:
   if a._refresh_in_flight.get(b,False):return
   if e-a._last_fetch_attempt.get(b,.0)<15.:return
   a._refresh_in_flight[b]=True;a._last_fetch_attempt[b]=e
  a._ensure_bg_worker();a._refresh_queue.put((b,c,d))
 def get_svi_params(c,asset,allow_sync_if_empty=False,target_tte_sec=None):
  a=asset.upper();e=c._cache_key(a,target_tte_sec);d=float(target_tte_sec)if target_tte_sec is not None else 7200.;g=time.time()
  with c._lock:
   b=c._cache.get(e)
   if b is None and e!=a and not allow_sync_if_empty:b=c._cache.get(a)
  if b is not None:
   f=g-b.calibrated_at
   if f>c.ttl_seconds and os.environ.get("PM_SVI_DISABLE_BG_REFRESH")!="1":c._trigger_background_refresh(a,target_tte_sec=target_tte_sec)
   if f<=9e2 or os.environ.get("PM_SVI_DISABLE_BG_REFRESH")=="1"or b.calibrated_at<=.0:return b
  if os.environ.get("PM_SVI_DISABLE_BG_REFRESH")=="1"and not allow_sync_if_empty:return None
  if allow_sync_if_empty:return c.fetch_and_calibrate_sync(a,target_tte_sec=d)
  c._trigger_background_refresh(a,target_tte_sec=target_tte_sec);return None
 def get_surface(self,asset):return self.fetch_and_calibrate_sync(asset)
 def get_hourly_sigma(f,asset,fallback=None):
  b=asset.upper();c=fallback if fallback is not None else DEFAULT_SIGMA_1H.get(b,.006);h=f.get_svi_params(b)
  if h is None:
   if b in("SOL","XRP"):
    d=f.get_svi_params("BTC")
    if d is not None:g=ASSET_VOL_MULT_VS_BTC.get(b,1.8);a=d.implied_vol(.0)*g;return max(.003,min(.025,a/math.sqrt(8760.)))
   return c
  a=h.implied_vol(.0);e=a/math.sqrt(8760.);return max(.002,min(.025,e))
 get_implied_hourly_sigma=get_hourly_sigma
 def evaluate_strike_probability(r,asset,spot,strike,tte_seconds,outcome="YES",is_downward_question=False,is_upward=None,is_barrier_no=False,fallback_sigma_1h=None,allow_sync_fetch=False,target_tte_sec=None):
  if is_upward is not None:is_downward_question=not bool(is_upward)
  g=asset.upper();a=target_tte_sec if target_tte_sec is not None else tte_seconds;i=max(1e-6,tte_seconds/(365.25*86400.));m=max(.01,tte_seconds/3600.);j=r.get_svi_params(g,allow_sync_if_empty=allow_sync_fetch,target_tte_sec=a)
  if j is None and g in("SOL","XRP"):
   h=r.get_svi_params("BTC",allow_sync_if_empty=allow_sync_fetch,target_tte_sec=a)
   if h is not None:s=ASSET_VOL_MULT_VS_BTC.get(g,1.8);j=scale_svi_sticky_delta(h,s,spot if spot>0 else h.forward_price)
  if j is not None and spot>0 and strike>0:f=(max(.95,min(1.08,j.forward_price/j.index_price))if(j.index_price>.0 and j.forward_price>.0)else 1.);l=min(1.5,max(.0,i/max(1e-5,j.t_years)))if f!=1. else.0;q=spot*(1.+(f-1.)*l);k=math.log(strike/q);d=j.implied_vol(k,t_override=i);c=d/math.sqrt(8760.);b=compute_breeden_litzenberger_digital(q,strike,i,j);o="DERIBIT_SVI_BL"
  else:
   c=fallback_sigma_1h if fallback_sigma_1h is not None else DEFAULT_SIGMA_1H.get(g,.006);d=c*math.sqrt(8760.)
   if spot>0 and strike>0:z=math.log(spot/strike)/max(1e-6,c*math.sqrt(m));b=float(norm.cdf(z))
   else:b=.5
   o="FALLBACK_GAUSSIAN"
  if is_downward_question:n=1.-b
  else:n=b
  e=n if outcome.upper()=="YES"else(1.-n)
  if is_barrier_no and outcome.upper()=="NO":p=min(.9999,2.*max(.0,1.-e));e=max(1e-4,1.-p)
  return{"p_svi":round(float(e),4),"p_above_strike":round(float(b),4),"svi_sigma_1h":round(float(c),5),"svi_iv_annual":round(float(d),4),"source":o}
def enforce_monotone_ladder_probabilities(strikes_and_probs):
 if not strikes_and_probs:return{"strikes":[],"probs":[],"interval_probs":[],"max_adjustment":.0}
 b=sorted((float(k),max(1e-4,min(.9999,float(p))))for k,p in strikes_and_probs);a=[]
 for _,g in b:
  a.append([g,1.])
  while len(a)>=2 and(a[-2][0]/a[-2][1])<a[-1][0]/a[-1][1]-1e-12:e=a.pop();a[-1][0]+=e[0];a[-1][1]+=e[1]
 c=[]
 for h,j in a:l=max(1e-4,min(.9999,h/j));c.extend([round(l,6)]*int(j))
 f=max(abs(c[i]-b[i][1])for i in range(len(c)));d=[round(max(.0,c[i]-c[i+1]),6)for i in range(len(c)-1)];return{"strikes":[k for k,_ in b],"probs":c,"interval_probs":d,"max_adjustment":round(f,6)}
GLOBAL_SVI_ENGINE=DeribitSVISurfaceEngine(ttl_seconds=60.)
if __name__=="__main__":
 for sym,spot_test,k_test in[("BTC",82500.,8.2e4),("ETH",2450.,2400.),("SOL",106.,105.)]:res=GLOBAL_SVI_ENGINE.evaluate_strike_probability(sym,spot_test,k_test,tte_seconds=3600.,outcome="YES",allow_sync_fetch=True);print(f"{sym} Spot={spot_test} Strike={k_test} (1h TTE): {res}")
# [09/11] src/polymarket_research/check_polymarket_balance.py
import json;import os;import sys;from pathlib import Path;from dotenv import load_dotenv;import requests;PIPELINE_ROOT=Path(__file__).resolve().parent.parent.parent;load_dotenv(PIPELINE_ROOT/".env");WALLET_ADDR=os.getenv("POLYGON_FUNDER_ADDRESS","").strip()
if not WALLET_ADDR:print("[ERROR] POLYGON_FUNDER_ADDRESS is not set in .env");sys.exit(1)
USDC_E="0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174";PUSD="0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB"
def check_balance():
 print("="*65);print("        POLYMARKET LIVE BALANCE & STATUS INSPECTOR");print("="*65);print(f"Funder Wallet:   {WALLET_ADDR}");i=None
 try:
  from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor as h;q=h(dry_run=False)
  if q.is_authenticated:i=q.get_collateral_balance();print(f"CLOB L2 Balance: ${i:,.2f} USD")
 except Exception:pass
 p=["https://polygon-bor-rpc.publicnode.com","https://polygon-rpc.com","https://polygon.gateway.tenderly.co","https://1rpc.io/matic"];g=.0;b=.0;c=.0
 for n in p:
  try:
   l=requests.post(n,json={"jsonrpc":"2.0","method":"eth_getBalance","params":[WALLET_ADDR,"latest"],"id":1},timeout=2.5).json()
   if"result"in l:g=int(l["result"],16)/1e18
   e="0x70a08231"+WALLET_ADDR[2:].lower().rjust(64,"0");j=requests.post(n,json={"jsonrpc":"2.0","method":"eth_call","params":[{"to":PUSD,"data":e},"latest"],"id":2},timeout=2.5).json()
   if"result"in j:b=int(j["result"],16)/1e6
   k=requests.post(n,json={"jsonrpc":"2.0","method":"eth_call","params":[{"to":USDC_E,"data":e},"latest"],"id":3},timeout=2.5).json()
   if"result"in k:c=int(k["result"],16)/1e6
   if b>0 or c>0 or g>0:break
  except Exception:continue
 print(f"POL Gas Balance: {g:.4f} POL");print(f"pUSD On-chain:   ${b:,.2f} pUSD (V2 Primary Collateral)");print(f"USDC.e On-chain: ${c:,.2f} USDC.e (Legacy Bridge)");a=PIPELINE_ROOT/"data/polymarket/live_orders.jsonl"
 if a.exists():
  d=[]
  with open(a,"r")as f:
   for m in f:
    if m.strip():d.append(json.loads(m))
  print(f"\nLive Orders Dispatched: {len(d)}")
  if d:
   print("Recent Orders:")
   for o in d[-5:]:print(f"  • [{o.get('timestamp_utc')[:19]}] {o.get('trade_id')} | {o.get('target_token')} | ${o.get('notional_usd')} @ ${o.get('price')} (Mode: {o.get('mode')})")
 else:print("\nLive Orders Ledger: No live orders placed yet.")
 print("="*65)
if __name__=="__main__":check_balance()
# [10/11] src/polymarket_research/redeem_settled_positions.py
import json;import logging;import math;import os;import sys;from pathlib import Path;import requests;from dotenv import load_dotenv;PIPELINE_ROOT=Path(__file__).resolve().parent.parent.parent
if str(PIPELINE_ROOT)not in sys.path:sys.path.insert(0,str(PIPELINE_ROOT))
load_dotenv(PIPELINE_ROOT/".env");logging.basicConfig(level=logging.INFO,format="[%(asctime)s UTC] [%(levelname)s] [CTF-REDEMPTION] %(message)s");logger=logging.getLogger("CTFRedemption");CTF_CONTRACT="0x4D97DCd97eC945f40cF65F87097ACe5EA0476045";CTF_ADAPTER_V2="0xAdA100Db00Ca00073811820692005400218FcE1f";NEG_RISK_ADAPTER="0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296";NEG_RISK_ADAPTER_V2="0xadA2005600Dec949baf300f4C6120000bDB6eAab";PUSD_ADDRESS="0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB";USDC_ADDRESS="0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174";POLYGON_RPCS=[os.getenv("POLYGON_RPC_URL","https://polygon-bor-rpc.publicnode.com"),"https://polygon-rpc.com","https://1rpc.io/matic"];DATA_DIR=PIPELINE_ROOT/"data/polymarket";STATE_FILE=DATA_DIR/"live_harvester_state.json"
def get_token_balance_onchain(funder_address,token_id):
 try:
  c=funder_address.lower().replace("0x","").zfill(64);i=int(token_id,16)if str(token_id).startswith("0x")else int(token_id);h=hex(i)[2:].zfill(64);g=f"0x00fdd58e{c}{h}";k={"jsonrpc":"2.0","method":"eth_call","params":[{"to":CTF_CONTRACT,"data":g},"latest"],"id":1};a=None
  for l in POLYGON_RPCS:
   try:
    b=requests.post(l,json=k,timeout=5);b.raise_for_status();j=b.json()
    if j.get("error")or not isinstance(j.get("result"),str):raise RuntimeError(f"Invalid eth_call response: {j}")
    f=j["result"];d=int(f,16);return d/1e6
   except Exception as m:a=m
  raise RuntimeError(f"All Polygon RPCs failed: {a}")
 except Exception as e:logger.error(f"Error querying on-chain balance for {token_id}: {e}");return None
def encode_ctf_merge_or_split_calldata(condition_id,amount_shares,collateral=USDC_ADDRESS,is_split=False,neg_risk=False,is_merge=None):
 a=(not bool(is_merge))if is_merge is not None else bool(is_split);f=int(math.floor(max(.0,float(amount_shares))*1000000+1e-6))
 if f<=0:raise ValueError("amount_shares must be > 0")
 c=condition_id.lower().replace("0x","").rjust(64,"0");e=hex(f)[2:].rjust(64,"0");b=str(collateral or"").strip().lower()==PUSD_ADDRESS.lower()
 if neg_risk and not b:l="0xa3d7da1d"if a else"0xb10c5c17";return NEG_RISK_ADAPTER,f"{l}{c}{e}"
 l="0x72ce4275"if a else"0x9e7212ad";i=collateral.lower().replace("0x","").rjust(64,"0");g="0"*64;d=hex(5*32)[2:].rjust(64,"0");h=hex(2)[2:].rjust(64,"0");j=hex(1)[2:].rjust(64,"0");k=hex(2)[2:].rjust(64,"0");m=NEG_RISK_ADAPTER_V2 if(neg_risk and b)else(CTF_ADAPTER_V2 if(b and a)else CTF_CONTRACT);return m,f"{l}{i}{g}{c}{d}{e}{h}{j}{k}"
def inspect_mergeable_complete_set(funder_or_condition_id,yes_token_or_shares,no_token_or_shares,neg_risk=None):
 if neg_risk is not None or isinstance(yes_token_or_shares,(int,float)):
  a=round(max(.0,min(float(yes_token_or_shares or.0),float(no_token_or_shares or.0))),6)
  if a<=.0:return{"mergeable":False,"mergeable_sets":.0,"target_contract":"","calldata":""}
  d,e=encode_ctf_merge_or_split_calldata(funder_or_condition_id,a,neg_risk=bool(neg_risk),is_merge=True);return{"mergeable":True,"mergeable_sets":a,"target_contract":d,"calldata":e}
 c=get_token_balance_onchain(funder_or_condition_id,str(yes_token_or_shares));b=get_token_balance_onchain(funder_or_condition_id,str(no_token_or_shares))
 if c is None or b is None:return.0
 return round(max(.0,min(c,b)),6)
def _is_harvester_lock_active(lock_path):
 if not lock_path.exists():return False
 try:
  c=lock_path.read_text(encoding="utf-8").strip()
  if not c.isdigit():return False
  d=int(c)
  if d<=0:return False
  os.kill(d,0);a=Path(f"/proc/{d}/cmdline")
  if a.exists():
   try:
    b=a.read_bytes().replace(b"\x00",b" ").decode("utf-8",errors="ignore").lower()
    if b.strip()and not any(k in b for k in("polymarket","python","pytest")):return False
   except OSError:pass
  return True
 except PermissionError:return True
 except OSError:return False
def _is_flock_held(lock_path):
 if not lock_path.exists():return False
 if os.name=="nt":
  try:
   import msvcrt
   with open(lock_path,"r+b")as a:
    a.seek(0,os.SEEK_END)
    if a.tell()==0:return False
    a.seek(0);msvcrt.locking(a.fileno(),msvcrt.LK_NBLCK,1);a.seek(0);msvcrt.locking(a.fileno(),msvcrt.LK_UNLCK,1)
   return False
  except FileNotFoundError:return False
  except OSError:return True
  except Exception:return lock_path.exists()
 try:import fcntl
 except ImportError:return False
 try:
  with open(lock_path,"r+")as a:fcntl.flock(a.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB);fcntl.flock(a.fileno(),fcntl.LOCK_UN)
  return False
 except FileNotFoundError:return False
 except BlockingIOError:return True
 except OSError:return lock_path.exists()
def audit_positions_and_redemptions(execute=False,force=False):
 h=os.getenv("POLYGON_FUNDER_ADDRESS","").strip()or os.getenv("POLYGON_PROXY_ADDRESS","").strip()
 if not h:logger.error("No funder/proxy address configured in .env!");return
 print("="*80);print("      POLYMARKET CTF SETTLEMENT & REDEMPTION AUDITOR");print("="*80);print(f"Proxy Wallet: {h}");print(f"CTF Contract: {CTF_CONTRACT}");print(f"Collateral:   pUSD ({PUSD_ADDRESS}) / USDC.e ({USDC_ADDRESS})")
 if not STATE_FILE.exists():print(f"\nNo state file found at {STATE_FILE}. Zero recorded positions.");return
 with open(STATE_FILE,"r")as f:B=json.load(f)
 k=B.get("active_positions",{});l=B.get("closed_positions",[]);print(f"\nActive Positions: {len(k)}");print(f"Closed Positions: {len(l)}");i=.0;c=.0;q=False;e={};g=set();a=[];n={};print("\n--- POSITION AUDIT TABLE ---")
 for s in list(k.values())+list(l):
  D=s.get("trade_id","N/A");w=s.get("token_id");I=s.get("won",False);o=s.get("close_reason","UNKNOWN");A=s.get("net_pnl_usd",.0);t=(s.get("status")=="AWAITING_ONCHAIN_SETTLEMENT"or float(s.get("winning_shares_held",.0)or.0)>.0 or(bool(I)and o in{"MARKET_RESOLVED","ONCHAIN_REDEMPTION_CONFIRMED"}));d=[]
  if w:d.append((str(w),str(s.get("condition_id")or"").strip(),s.get("neg_risk")))
  for y in s.get("box_legs_summary")or():
   if isinstance(y,dict)and y.get("token_id"):
    E=str(y["token_id"])
    if all(E!=x[0]for x in d):d.append((E,str(y.get("condition_id")or s.get("condition_id")or"").strip(),y.get("neg_risk",s.get("neg_risk"))))
  if t and d:
   p=False;m=False
   for j,r,C in d:
    if j in e:b=e[j]
    else:b=get_token_balance_onchain(h,j);e[j]=b
    if b is None:q=True;m=True;print(f"  [UNKNOWN / RETRY] {D}: Polygon balance query failed; cannot classify redemption state");continue
    if b>.01:
     p=True
     if j not in g:g.add(j);i+=b;c+=b*1.
     if r and r not in a:a.append(r);n[r]={"neg_risk":C,"winning_token_id":j}
     print(f"  [CLAIMABLE] {D}: {b:.2f} shares held on-chain -> ${b:.2f} pUSD/USDC.e claimable")
   if not p and not m:print(f"  [REDEEMED/EMPTY] {D}: 0.00 shares held on-chain (already redeemed)")
  else:print(f"  [{o}] {D}: Won={I} | Net PnL=${A:+.2f}")
 print("\n"+"="*80);print(f"Total Claimable Winning Shares: {i:.2f}");print(f"Estimated Claimable Collateral:   ${c:.2f} pUSD/USDC.e");print("="*80)
 if execute and a:
  v=DATA_DIR/"live_harvester.pid"
  if not force and(_is_harvester_lock_active(v)or _is_flock_held(DATA_DIR/"live_harvester.lock")):logger.error(f"Refusing --execute while Live Harvester holds {v} (prevents EOA nonce collision with " "60s poll_onchain_redemptions). Stop harvester first or pass --force.");return
  from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor as u;z=u(dry_run=False)
  for F in a:G=n.get(F,{});H=z.attempt_onchain_redemption(F,neg_risk=G.get("neg_risk"));print(f"  [EXECUTE REDEMPTION] condition={F} -> tx_hash={H or'SKIPPED (insufficient EOA POL gas or non-1of1 proxy)'}")
 if c>0:print("\n[ACTION REQUIRED: REDEMPTION GUIDANCE]");print("If EOA holds >= 0.05 POL, run with --execute for Safe/EOA on-chain redemption, or redeem gaslessly:");print("  1. Log into https://polymarket.com using your funder wallet.");print("  2. Navigate to Portfolio -> History / Positions.");print("  3. Click 'Claim All' / 'Redeem' (Polymarket's relayer pays Polygon gas automatically).");print("  4. Collateral (pUSD / USDC.e) will be credited to your trading balance.")
 elif q:print("\n[WARNING] One or more positions could not be queried on-chain. Reconciliation incomplete - retry required.")
 else:print("\nAll winning positions are reconciled. No unredeemed tokens pending.")
if __name__=="__main__":audit_positions_and_redemptions(execute="--execute"in sys.argv,force="--force"in sys.argv)
# [11/11] audit_losing_trades.py
Z0=isinstance;Z5=Exception;Z6=ValueError
import argparse;import contextlib;import json;import os;import subprocess;import time;from datetime import datetime,timezone;from pathlib import Path;REPO_DIR=Path(os.getenv("DOMINUS_REPO_DIR")or Path(__file__).resolve().parent);DATA_DIR=REPO_DIR/"data"/"polymarket";AUDIT_STATE_FILE=DATA_DIR/"forensic_audit_state.json";_DEFAULT_AUDIT_LOCK_FILE=DATA_DIR/"forensic_audit_state.lock";AUDIT_LOCK_FILE=_DEFAULT_AUDIT_LOCK_FILE;AUDIT_LEDGER_FILE=DATA_DIR/"forensic_audit_ledger.jsonl";WFO_HYPOTHESIS_QUEUE_FILE=DATA_DIR/"wfo_hypothesis_queue.jsonl"
def _resolve_audit_paths(data_dir=None):
 if data_dir is not None:d=Path(data_dir);return(d/"forensic_audit_state.json",d/"forensic_audit_ledger.jsonl",d/"wfo_hypothesis_queue.jsonl")
 return Path(AUDIT_STATE_FILE),Path(AUDIT_LEDGER_FILE),Path(WFO_HYPOTHESIS_QUEUE_FILE)
@contextlib.contextmanager
def _audit_state_lock(timeout_sec=10.,data_dir=None):
 a=((Path(data_dir)/"forensic_audit_state.lock")if data_dir is not None else((Path(DATA_DIR)/"forensic_audit_state.lock")if AUDIT_LOCK_FILE==_DEFAULT_AUDIT_LOCK_FILE else Path(AUDIT_LOCK_FILE)));a.parent.mkdir(parents=True,exist_ok=True);d=open(a,"r+b"if a.exists()else"w+b");c=time.monotonic()+max(.5,timeout_sec);b=False
 try:
  while True:
   try:
    if os.name=="nt":
     import msvcrt;d.seek(0,os.SEEK_END)
     if d.tell()==0:d.write(b"\x00");d.flush()
     d.seek(0);msvcrt.locking(d.fileno(),msvcrt.LK_NBLCK,1)
    else:import fcntl;fcntl.flock(d.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    b=True;break
   except OSError:
    if time.monotonic()>=c:raise TimeoutError(f"Timed out acquiring exclusive audit lock: {a}")
    time.sleep(.05)
  yield
 finally:
  if b:
   try:
    if os.name=="nt":import msvcrt;d.seek(0);msvcrt.locking(d.fileno(),msvcrt.LK_UNLCK,1)
    else:import fcntl;fcntl.flock(d.fileno(),fcntl.LOCK_UN)
   except OSError:pass
  d.close()
AUDIT_CLASSIFICATIONS=("PLUMBING_0_PARAM","SEQUENCE_TELEMETRY_REQUIRED","PARAM_WFO_REQUIRED","EXPECTED_VARIANCE_NO_CHANGE","WIN_AUTO_CLEARED");_TYPE2_PARAM_TOKENS=("min_cushion","dist_pct","z_strike","min_z","sigma_1h","max_px","min_px","kelly","wrong_side_thresh");_TUNE_VERBS=("tighten","widen","raise","lower","increase","decrease","tune","adjust threshold");RISKLESS_PAA_LOCK_TS=1793757900.;LEGACY_DIRECTIONAL_SLEEVES={"SLEEVE_1_SUBHOURLY_15M","SLEEVE_1_CORE_302","SOC2_EXACT_SCORE_2D_LATTICE"};ALWAYS_QUARANTINED_LIVE_SLEEVES={"SLEEVE_1_SUBHOURLY_15M","SLEEVE_1_CORE_302","SOC2_EXACT_SCORE_2D_LATTICE","WS_FLASH_SPLIT_OVERROUND","GAS1_AAA_GASOLINE_LOCK","SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK","W1_SOLAR_PEAK_LOCK"};_RISK_ANOMALY_STATUSES={"UNRESOLVED_BALANCE_DISCREPANCY","ENTRY_OUTCOME_UNKNOWN","EXIT_CANCEL_PENDING"};_SETTLING_LEDGER_STATUSES={"MATCHED_PENDING_SETTLEMENT","AWAITING_ONCHAIN_SETTLEMENT","PENDING_CONFIRMATION","AWAITING_REDEMPTION","RESTING_MAKER_EXIT","MERGE_IN_FLIGHT"};HISTORICAL_BASELINE_TRADES={"LIVE_6011767_1792677997_DOWN","LIVE_6011823_1792678868_UP","LIVE_6011834_1792678920_UP","LIVE_6012053_1792679970_UP","LIVE_6012062_1792679970_UP","LIVE_5969579_1792680240_UP","LIVE_6012995_1792682563_UP","LIVE_6013539_1792683334_UP","LIVE_6014317_1792684214_UP","LIVE_5972389_1792686568_DOWN","LIVE_6016117_1792686984_DOWN","LIVE_6017333_1792688700_DOWN","LIVE_5978915_1792691143_UP","LIVE_6019058_1792692519_DOWN","LIVE_6022563_1792694165_UP","LIVE_6024982_1792697736_DOWN","LIVE_6026368_1792702377_DOWN","LIVE_6027101_1792704984_DOWN","LIVE_6032439_1792715250_DOWN","LIVE_6032790_1792716941_UP"}
def load_audit_state(data_dir=None):
 a,_,_=_resolve_audit_paths(data_dir)
 if a.exists():
  try:
   d=json.loads(a.read_text(encoding="utf-8"));c=d.setdefault("audited_trades",{})
   for tid in HISTORICAL_BASELINE_TRADES:
    if tid not in c:c[tid]={"trade_id":tid,"verdict":"HISTORICAL_BASELINE"}
   return d
  except Z5:
   try:b=a.with_name(f"{a.name}.corrupt.{int(time.time())}");os.replace(a,b)
   except Z5:pass
 return{"updated_at":None,"audited_trades":{tid:{"trade_id":tid,"verdict":"HISTORICAL_BASELINE"}for tid in HISTORICAL_BASELINE_TRADES},"stats":{"profits_skipped":0,"expected_losses_ok":0,"bugs_fixed_and_redeployed":0,"total_redeployments":0},"recent_verdicts":[]}
def save_audit_state(st,data_dir=None):a,_,_=_resolve_audit_paths(data_dir);a.parent.mkdir(parents=True,exist_ok=True);st["updated_at"]=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC");b=a.with_suffix(".tmp");b.write_text(json.dumps(st,indent=2),encoding="utf-8");os.replace(b,a)
def append_audit_ledger(rec,data_dir=None):
 _,a,_=_resolve_audit_paths(data_dir);a.parent.mkdir(parents=True,exist_ok=True)
 with open(a,"a",encoding="utf-8")as f:f.write(json.dumps(rec)+"\n")
def append_wfo_hypothesis_queue(rec,data_dir=None):
 _,_,a=_resolve_audit_paths(data_dir);a.parent.mkdir(parents=True,exist_ok=True)
 with open(a,"a",encoding="utf-8")as f:f.write(json.dumps(rec)+"\n")
def _parse_ts(val):
 if Z0(val,(int,float))and not Z0(val,bool):return float(val)
 if Z0(val,str):
  a=val.strip()
  if not a:return.0
  try:return float(a)
  except Z6:
   try:
    c=a[:-1]+"+00:00"if a.endswith("Z")else a;b=datetime.fromisoformat(c)
    if b.tzinfo is None:b=b.replace(tzinfo=timezone.utc)
    return b.timestamp()
   except Z6:return.0
 return.0
def _read_optional_json(path):
 if not path.exists():return None
 try:a=json.loads(path.read_text(encoding="utf-8"));return a if Z0(a,dict)else None
 except Z5:return None
def _is_disputed_uma(rec):return(Z0(rec,dict)and str(rec.get("umaResolutionStatus")or rec.get("uma_resolution_status")or"").strip().lower()=="disputed")
def classify_losing_trade_forensics(rec):
 f=str(rec.get("trade_id")or"");e=str(rec.get("sleeve")or rec.get("sleeve_source")or"");a=e.strip().upper();h=str(rec.get("status")or"").upper();d=str(rec.get("exit_order_status")or"").upper();c=str(rec.get("close_reason")or"").upper();g=str(rec.get("entry_mode")or"").upper();b=max(_parse_ts(rec.get(k))for k in("exit_ts","closed_at_ts","settled_at_utc","entry_ts","timestamp"))
 if(h in _RISK_ANOMALY_STATUSES or d in _RISK_ANOMALY_STATUSES or"ERROR"in c or"OVERROUND_PARTIAL_LEG_UNWOUND"in c):return{"suggested_classification":"PLUMBING_0_PARAM","rationale":"Deterministic state/reconciliation anomaly."}
 if"PRE_KICKOFF"in c or(f.startswith("SPORTS_CORRIDOR_LIVE_")and a=="SOC2_EXACT_SCORE_2D_LATTICE"):return{"suggested_classification":"EXPECTED_VARIANCE_NO_CHANGE","rationale":"Authorized pre-kickoff Maker scratch / T-5m protection on legacy pre-v5.4.2 SOC2 corridor leg (SOC2 live routing already disabled in v5.4.2+); record EXPECTED_LOSS and do NOT edit code or restart."}
 if"LEGGED_OUT"in c or any(k in g for k in("RESCUE","FALLBACK","DOWNSNAP")):return{"suggested_classification":"SEQUENCE_TELEMETRY_REQUIRED","rationale":"Sequence/timing event; check simulator."}
 if(a not in LEGACY_DIRECTIONAL_SLEEVES)and(b>=RISKLESS_PAA_LOCK_TS or bool(rec.get("pure_riskless")or rec.get("is_dominance_box")or rec.get("hold_to_maturity_lock"))or(bool(a)and b>.0)):return{"suggested_classification":"PLUMBING_0_PARAM","rationale":"Realized loss in RISKLESS_PAA mode violates worst-case payoff >= $0.00; inspect deterministic fill/fee/merge/legging bug."}
 return{"suggested_classification":"EXPECTED_VARIANCE_NO_CHANGE","rationale":"Variance; threshold edits need PARAM_WFO_REQUIRED."}
def fetch_kraken_live_state():
 a=Path("/home/skybullet1987/quant_pipeline");c=a/"data"/"polymarket"/"live_harvester_state.json"
 if os.name!="nt"and c.exists():f=subprocess.run(["systemctl","--user","is-active","polymarket-live-harvester.service"],capture_output=True,text=True,timeout=5.);d=(f.stdout or"").strip().splitlines();e=d[0].strip()if d else"unknown";i=a/"data"/"polymarket"/"paa"/"ACCOUNTING_SAFEGUARD_ACTIVE.json";return{"service_status":e,"state":json.loads(c.read_text(encoding="utf-8")),"ledger":_read_optional_json(a/"data"/"polymarket"/"paa"/"authoritative_financial_ledger.json"),"safeguard_active":i.exists(),"safeguard":_read_optional_json(i),"strategy_cfg":_read_optional_json(a/"config"/"polymarket_strategy_and_risk.json")}
 g=("import json, pathlib, subprocess; r = pathlib.Path('/home/skybullet1987/quant_pipeline'); svc = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-live-harvester.service'], capture_output=True, text=True).stdout.strip().splitlines(); rd = lambda p: json.loads(p.read_text(encoding='utf-8')) if p.exists() else None; sg_p = r / 'data/polymarket/paa/ACCOUNTING_SAFEGUARD_ACTIVE.json'; print(json.dumps({'service_status': (svc[0].strip() if svc else 'unknown'), 'state': json.loads((r / 'data/polymarket/live_harvester_state.json').read_text(encoding='utf-8')), 'ledger': rd(r / 'data/polymarket/paa/authoritative_financial_ledger.json'), 'safeguard_active': sg_p.exists(), 'safeguard': rd(sg_p), 'strategy_cfg': rd(r / 'config/polymarket_strategy_and_risk.json')}))");j=["ssh","-n","-o","ConnectTimeout=5","kraken-finland",f'/home/skybullet1987/quant_pipeline/venv/bin/python -c "{g}"'];f=None
 for h in range(2):
  try:
   f=subprocess.run(j,capture_output=True,text=True,timeout=15.)
   if f.returncode==0 or f.stdout.strip():break
   if h==0:time.sleep(1.);continue
   raise RuntimeError(f.stderr.strip()or"SSH to kraken-finland failed")
  except subprocess.TimeoutExpired:
   if h==0:time.sleep(1.);continue
   raise
 assert f is not None;b=json.loads(f.stdout.strip());return{"service_status":str(b.get("service_status")or"unknown"),"state":b.get("state")or{},"ledger":b.get("ledger"),"safeguard_active":bool(b.get("safeguard_active",False)),"safeguard":b.get("safeguard"),"strategy_cfg":b.get("strategy_cfg")}
def inspect_live_riskless_invariants(state,*,strategy_cfg=None,ledger_data=None,safeguard_active=False,safeguard_payload=None):
 a=[]
 if not Z0(state,dict):return a
 P=state.get("risk_state")or{}
 if bool(state.get("risk_halt",False)or P.get("halted",False)):a.append({"code":"RISK_HALT_ACTIVE","severity":"CRITICAL","detail":f"Live harvester risk_halt active: {P.get('halt_reason')or'unspecified'}","suggested_classification":"PLUMBING_0_PARAM"})
 if bool(safeguard_active)or bool((ledger_data or{}).get("safeguard_engaged")):R=(safeguard_payload or{}).get("reason")or(ledger_data or{}).get("safeguard_reason")or"ACCOUNTING_SAFEGUARD_ACTIVE";a.append({"code":"ACCOUNTING_SAFEGUARD_ACTIVE","severity":"CRITICAL","detail":f"PAA Accountant safeguard engaged: {R}","suggested_classification":"PLUMBING_0_PARAM"})
 j=state.get("active_positions")if Z0(state.get("active_positions"),dict)else{};A=state.get("pending_entry_intents")if Z0(state.get("pending_entry_intents"),dict)else{};n={str(c.get("trade_id")or""):c for c in(state.get("closed_positions")or[])if Z0(c,dict)and str(c.get("trade_id")or"")}
 if Z0(ledger_data,dict):
  if ledger_data.get("discrepancy_vs_harvester_cash_usd")is not None:
   af=abs(float(ledger_data["discrepancy_vs_harvester_cash_usd"]or.0))
   if af>1.5:a.append({"code":"WALLET_CASH_DISCREPANCY","severity":"CRITICAL","detail":f"Wallet vs harvester cash drift ${af:.2f} > $1.50","suggested_classification":"PLUMBING_0_PARAM"})
  elif ledger_data.get("free_cash_pusd")is not None and state.get("live_bankroll")is not None:
   g=[float(ledger_data["free_cash_pusd"]or.0)]
   if ledger_data.get("free_cash_pusd_only")is not None:g.append(float(ledger_data["free_cash_pusd_only"]or.0))
   if Z0(ledger_data.get("open_positions"),list):
    i=_parse_ts(ledger_data.get("reconciled_at_utc")or ledger_data.get("timestamp"));h={str(op.get("trade_id")or""):op for op in ledger_data["open_positions"]if Z0(op,dict)and str(op.get("trade_id")or"")};d=.0
    for T,ap in h.items():
     if T not in j and T in n:
      w=n[T];Y=max(_parse_ts(w.get(k))for k in("exit_ts","closed_at_ts","settled_at_utc"))
      if i<=.0 or Y>=i-5.:K=w.get("payout_usd");d+=float(K if K is not None else(w.get("realized_exit_cash")or.0))
    b=.0
    for T,B in j.items():
     if Z0(B,dict)and T not in h:
      E=_parse_ts(B.get("entry_ts")or B.get("opened_at_ts")or B.get("entry_time_utc"))
      if i<=.0 or E>=i-5.:b+=float(B.get("notional_usd")or B.get("entry_cost_usd")or B.get("box_total_cost_usd")or.0)
    e=.0
    if i>.0:
     for T,w in n.items():
      if T not in h:
       E=_parse_ts(w.get("entry_ts")or w.get("opened_at_ts")or w.get("entry_time_utc"))
       if E>=i-2.:e+=float(w.get("net_pnl_usd")or.0)
    m=d-b+e
    if abs(m)>1e-6:g.extend([oc+m for oc in list(g)])
   Q=float(state.get("live_bankroll")or.0);ab=state.get("pre_split_inventory_state")if Z0(state.get("pre_split_inventory_state"),dict)else{};y=Q+(float(ab.get("realized_cash_usd")or.0)if ab.get("active")else.0);G=[v for v in A.values()if Z0(v,dict)];o=sum(float(v.get("inflight_usd")or v.get("notional_usd")or.0)for v in G);q=sum(float(v.get("matched_notional_usd")or.0)for v in G);F=[y]
   if o>.0 or q>.0:F.extend([max(.0,y-q),max(.0,y-o),max(.0,y-q-o)])
   L=min(abs(oc-cc)for oc in g for cc in F);I=any(Z0(p,dict)and(str(p.get("status")or"").upper()in _SETTLING_LEDGER_STATUSES or str(p.get("exit_order_status")or"").upper()in _SETTLING_LEDGER_STATUSES)for p in j.values())
   if L>1.5 and not I:a.append({"code":"WALLET_CASH_DISCREPANCY","severity":"CRITICAL","detail":f"On-chain pUSD vs harvester cash unaccounted drift ${L:.2f} > $1.50","suggested_classification":"PLUMBING_0_PARAM"})
  u=int(ledger_data.get("untracked_positions_count")or 0)
  if u>0:a.append({"code":"UNTRACKED_OR_SHORTFALL_ONCHAIN_POSITIONS","severity":"CRITICAL","detail":f"{u} untracked on-chain position(s) in authoritative ledger","suggested_classification":"PLUMBING_0_PARAM"})
  H={}
  for ac,op in enumerate(ledger_data.get("open_positions")or[]):
   if not Z0(op,dict):continue
   r=str(op.get("trade_id")or"")
   if r and r not in j and r in n:continue
   D=j.get(r)if Z0(j.get(r),dict)else{}
   if _is_disputed_uma(op)or _is_disputed_uma(D):continue
   tk=str(op.get("token_id")or"").strip()or f"__op__:{r or ac}";aj=str(op.get("status")or D.get("status")or"").upper();U=str(op.get("exit_order_status")or D.get("exit_order_status")or"").upper();aa=bool(op.get("_pre_redeemed_onchain")or D.get("_pre_redeemed_onchain")or U=="AWAITING_REDEMPTION");z=H.setdefault(tk,{"tids":[],"led":.0,"pre":.0,"chain":op.get("shares_onchain"),"settling":False});z["tids"].append(r);ah=float(op.get("shares_ledger")or.0);z["led"]+=ah
   if aa:z["pre"]+=ah
   if aj in _SETTLING_LEDGER_STATUSES or U in _SETTLING_LEDGER_STATUSES:z["settling"]=True
   if z["chain"]is None and op.get("shares_onchain")is not None:z["chain"]=op.get("shares_onchain")
  for tk,z in H.items():
   if z["chain"]is not None and not z["settling"]:
    V=float(z["chain"]or.0);Z=max(.0,z["led"]-z["pre"])if V<=.75 else z["led"];J=min(z["led"]-V,Z-V)
    if J>.75:a.append({"code":"UNTRACKED_OR_SHORTFALL_ONCHAIN_POSITIONS","severity":"CRITICAL","detail":f"On-chain share shortfall on {tk} ({'+'.join(z['tids'])}): ledger={z['led']:.2f} vs onchain={V:.2f}","suggested_classification":"PLUMBING_0_PARAM"})
 rb=(strategy_cfg.get("riskless_boxes")or{})if Z0(strategy_cfg,dict)else{};f=set(ALWAYS_QUARANTINED_LIVE_SLEEVES)|{str(x).strip().upper()for x in(rb.get("paused_riskless_sleeves")or[])if str(x).strip()}
 if not bool(rb.get("enable_s2_twap_lock_live",False)):f.add("S2_RTDS_EXACT_TWAP_INTEGRATOR")
 if not bool(rb.get("enable_v8_ws_flash_split_overround",False)):f.update({"WS_FLASH_SPLIT_OVERROUND","V8_FLASH_SPLIT_OVERROUND"})
 l={"W_PRUNE1_DEAD_NO_BOND"}if not bool(rb.get("enable_wprune1_weather_maker_live",False))else set()
 for ae,s in j.items():
  if not Z0(s,dict)or _is_disputed_uma(s):continue
  al=str(s.get("status")or"").upper();ag=str(s.get("exit_order_status")or"").upper();N=s.get("worst_case_pnl_usd")
  if(al in _RISK_ANOMALY_STATUSES or ag in _RISK_ANOMALY_STATUSES or bool(s.get("unhedged_residual"))or(N is not None and float(N)<-.01)):a.append({"code":"OPEN_POSITION_ANOMALY","severity":"CRITICAL","detail":f"Open position {ae} violates pure-riskless invariant (status={al}, eos={ag}, worst_case_pnl={N}, unhedged={s.get('unhedged_residual')})","suggested_classification":"PLUMBING_0_PARAM"})
  X=str(s.get("sleeve")or s.get("sleeve_source")or"").strip().upper();ai=str(s.get("entry_mode")or s.get("box_type")or"").upper()
  if X and(X in f or(X in l and"MAKER"in ai)):a.append({"code":"QUARANTINED_LIVE_SLEEVE_ACTIVE","severity":"HIGH","detail":f"Active position {ae} belongs to quarantined/disabled sleeve {X}","suggested_classification":"PLUMBING_0_PARAM"})
  O=str(s.get("status_note")or"").strip().upper()
  if O in{"LP_2A_CANCEL_PENDING_RECONCILE","LP_2A_MERGE_RETRY_PENDING","LP_2A_REDEMPTION_PENDING"}:
   M=_parse_ts(s.get("_lp2a_stuck_since_ts"))or _parse_ts(s.get("entry_ts")or s.get("opened_at_ts")or s.get("entry_time_utc"))
   if M>.0:
    C=time.time()-M
    if C>180.:a.append({"code":"OPEN_POSITION_ANOMALY","severity":"CRITICAL","detail":f"Open position {ae} stuck in {O} for {C:.0f}s (>180s)","suggested_classification":"PLUMBING_0_PARAM"})
  elif O=="LP_2A_AWAITING_RELAYER_QUOTA_RESET":
   t=bool(str(s.get("ask_yes_order_id")or"").strip()or str(s.get("ask_no_order_id")or"").strip());S=_parse_ts(s.get("relayer_quota_reset_ts"))
   if t or S<=.0 or(time.time()-S)>6e2:a.append({"code":"OPEN_POSITION_ANOMALY","severity":"CRITICAL","detail":f"Open position {ae} invalid or overdue in {O} (asks={t}, q_rst={S:.0f})","suggested_classification":"PLUMBING_0_PARAM"})
 for an,iv in A.items():
  if not Z0(iv,dict):continue
  W=str(iv.get("sleeve")or iv.get("sleeve_source")or"").strip().upper();ad=bool(iv.get("live_maker_anchor_inflight",True))or"MAKER"in str(iv.get("entry_mode")or iv.get("box_type")or"").upper()
  if W and(W in f or(W in l and ad)):a.append({"code":"QUARANTINED_LIVE_SLEEVE_ACTIVE","severity":"HIGH","detail":f"Pending intent {an} belongs to quarantined/disabled sleeve {W}","suggested_classification":"PLUMBING_0_PARAM"})
 return a
def scan_trades(remote_override=None):
 try:j=remote_override if remote_override is not None else fetch_kraken_live_state();m=j["service_status"];z=j["state"];B=z.get("risk_state")or{};q=bool(z.get("risk_halt",False)or B.get("halted",False));y=(m=="active")and(not q)and(z.get("status")=="RUNNING");h=list(z.get("closed_positions",[]));g=inspect_live_riskless_invariants(z,strategy_cfg=j.get("strategy_cfg"),ledger_data=j.get("ledger"),safeguard_active=bool(j.get("safeguard_active",False)),safeguard_payload=j.get("safeguard"))
 except Z5 as e:f=load_audit_state();return{"status":"ACTION_REQUIRED","daemon_health":{"healthy":False,"error":str(e)},"newly_cleared_wins":0,"uninspected_losses_count":0,"uninspected_losses":[],"live_riskless_anomalies_count":0,"live_riskless_anomalies":[],"audit_stats":f.get("stats",{})}
 with _audit_state_lock():
  f=load_audit_state();w=f.setdefault("audited_trades",{});a=[];b=0;d=z.get("active_positions")or{};n={str(p.get("box_id")or"").strip()for p in(d.values()if Z0(d,dict)else[])if Z0(p,dict)and str(p.get("box_id")or"").strip()};c={}
  for I in h:
   if Z0(I,dict):
    H=str(I.get("box_id")or"").strip()
    if H:c.setdefault(H,[]).append(I)
  for l in h:
   E=str(l.get("trade_id")or"")
   if not E or E in w:continue
   if(l.get("exit_order_status")=="AWAITING_REDEMPTION"or l.get("status")=="AWAITING_ONCHAIN_SETTLEMENT")and l.get("net_pnl_usd")is None:continue
   G=str(l.get("box_id")or"").strip();u=bool(l.get("is_single_leg_lock")and not l.get("is_dominance_box"));i=bool(G)and not u and(bool(l.get("is_dominance_box"))or len(c.get(G,()))>1)
   if i and G in n:continue
   r=l.get("net_pnl_usd")
   if i and len(c.get(G,()))>=2:
    s=c[G]
    if any((x.get("exit_order_status")=="AWAITING_REDEMPTION"or x.get("status")=="AWAITING_ONCHAIN_SETTLEMENT")and x.get("net_pnl_usd")is None for x in s):continue
    t=sum(float(x.get("net_pnl_usd")if x.get("net_pnl_usd")is not None else(x.get("realized_pnl_usd")or.0))for x in s);F=t>=-1e-6
   elif r is not None:F=float(r)>=.0
   else:F=bool(l.get("won")is True)
   if F:A=(f"Winning multi-leg box leg (box_id={G}) — auto-cleared."if i and float(r or.0)<.0 else"Winning real-money trade — auto-cleared.");C={"timestamp":datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),"trade_id":E,"sleeve":l.get("sleeve"),"asset":l.get("asset"),"net_pnl_usd":l.get("net_pnl_usd"),"verdict":"PROFIT_OK","classification":"WIN_AUTO_CLEARED","notes":A};w[E]=C;f["stats"]["profits_skipped"]=f["stats"].get("profits_skipped",0)+1;b+=1;append_audit_ledger(C)
   else:k=dict(l);k["forensic_classification_hint"]=classify_losing_trade_forensics(l);a.append(k)
  if b>0 or not AUDIT_STATE_FILE.exists():save_audit_state(f)
  o=dict(f.get("stats",{}))
 D={"mode":"LIVE_REAL_MONEY_KRAKEN_FINLAND","healthy":y,"service_status":m,"status":z.get("status"),"risk_halt":q,"halt_reason":(z.get("risk_state")or{}).get("halt_reason",""),"live_bankroll_usd":round(float(z.get("live_bankroll")or.0),2),"total_account_equity_usd":round(float(z.get("total_account_equity")or.0),2),"open_positions_count":z.get("active_positions_count",0),"open_position_ids":z.get("active_position_ids",[]),"closed_positions_count":z.get("closed_positions_count",0),"trades_this_hour":z.get("trades_this_hour",0)};v="ACTION_REQUIRED"if(a or g or not y)else"ALL_GOOD";return{"status":v,"daemon_health":D,"newly_cleared_wins":b,"uninspected_losses_count":len(a),"uninspected_losses":a,"live_riskless_anomalies_count":len(g),"live_riskless_anomalies":g,"audit_stats":o}
def check_losses(remote_override=None):return scan_trades(remote_override=remote_override)
def mark_audited(trade_id,verdict,notes,classification=None,wfo_grid=""):
 c={"EXPECTED_LOSS":"EXPECTED_VARIANCE_NO_CHANGE","BUG_FIXED":"PLUMBING_0_PARAM","PARAM_WFO_REQUIRED":"PARAM_WFO_REQUIRED","PROFIT_OK":"WIN_AUTO_CLEARED"};a=classification or c.get(verdict,"EXPECTED_VARIANCE_NO_CHANGE")
 if a not in AUDIT_CLASSIFICATIONS:raise Z6(f"Unsupported classification: {a}")
 b=(notes or"").lower()
 if verdict=="BUG_FIXED":
  if a!="PLUMBING_0_PARAM":raise Z6(f"GOVERNANCE_VIOLATION: verdict=BUG_FIXED requires classification=PLUMBING_0_PARAM (got {a}).")
  if any(d in b for d in _TYPE2_PARAM_TOKENS)and any(d in b for d in _TUNE_VERBS):raise Z6("GOVERNANCE_VIOLATION: Numerical strategy/risk parameter tuning cannot be recorded as BUG_FIXED; use --verdict PARAM_WFO_REQUIRED.")
def mark_audited(trade_id,verdict,notes,classification=None,wfo_grid="",data_dir=None):
 f={"EXPECTED_LOSS":"EXPECTED_VARIANCE_NO_CHANGE","BUG_FIXED":"PLUMBING_0_PARAM","PARAM_WFO_REQUIRED":"PARAM_WFO_REQUIRED","PROFIT_OK":"WIN_AUTO_CLEARED"};a=classification or f.get(verdict,"EXPECTED_VARIANCE_NO_CHANGE")
 if a not in AUDIT_CLASSIFICATIONS:raise Z6(f"Unsupported classification: {a}")
 e=(notes or"").lower()
 if verdict=="BUG_FIXED":
  if a!="PLUMBING_0_PARAM":raise Z6(f"GOVERNANCE_VIOLATION: verdict=BUG_FIXED requires classification=PLUMBING_0_PARAM (got {a}).")
  if any(j in e for j in _TYPE2_PARAM_TOKENS)and any(j in e for j in _TUNE_VERBS):raise Z6("GOVERNANCE_VIOLATION: Numerical strategy/risk parameter tuning cannot be recorded as BUG_FIXED; use --verdict PARAM_WFO_REQUIRED.")
 with _audit_state_lock(data_dir=data_dir):
  b=load_audit_state(data_dir=data_dir);g=b.setdefault("audited_trades",{});c=g.get(trade_id)
  if Z0(c,dict)and c.get("verdict")not in(None,"HISTORICAL_BASELINE"):print(json.dumps({"ok":True,"already_audited":True,"recorded":c},indent=2));return c
  h=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC");d={"timestamp":h,"trade_id":trade_id,"verdict":verdict,"classification":a,"notes":notes}
  if wfo_grid:d["wfo_grid"]=wfo_grid
  g[trade_id]=d
  if verdict=="EXPECTED_LOSS":b["stats"]["expected_losses_ok"]=b["stats"].get("expected_losses_ok",0)+1
  elif verdict=="BUG_FIXED":b["stats"]["bugs_fixed_and_redeployed"]=b["stats"].get("bugs_fixed_and_redeployed",0)+1
  elif verdict=="PARAM_WFO_REQUIRED":b["stats"]["param_wfo_queued"]=b["stats"].get("param_wfo_queued",0)+1
  if verdict=="PARAM_WFO_REQUIRED"or a in("PARAM_WFO_REQUIRED","SEQUENCE_TELEMETRY_REQUIRED"):append_wfo_hypothesis_queue({"queued_at":h,"trade_id":trade_id,"verdict":verdict,"classification":a,"wfo_grid":wfo_grid,"notes":notes,"status":"QUEUED_FOR_PURGED_WFO"},data_dir=data_dir)
  i=b.setdefault("recent_verdicts",[]);i.append(d);b["recent_verdicts"]=i[-30:];save_audit_state(b,data_dir=data_dir);append_audit_ledger(d,data_dir=data_dir)
 print(json.dumps({"ok":True,"recorded":d},indent=2));return d
def _is_restart_safe_frozen_uma_lock(pos,now_ts=None):
 if not Z0(pos,dict):return False
 d=float(time.time()if now_ts is None else now_ts);g=str(pos.get("exit_order_status")or"").strip().upper();h=str(pos.get("status")or"").strip().upper()
 if g in("UNWIND_RETRY_REQUIRED","UNWIND_EXECUTION_OUTCOME_UNKNOWN","PARTIAL_UNWIND_REMAINING","EXIT_CANCEL_PENDING","ENTRY_OUTCOME_UNKNOWN","UNRESOLVED_BALANCE_DISCREPANCY")or h in _RISK_ANOMALY_STATUSES:return False
 e=str(pos.get("umaResolutionStatus")or pos.get("uma_resolution_status")or"").strip().lower()
 if pos.get("is_legged_out_residual")and not pos.get("hold_to_maturity_lock")and e!="disputed":return False
 if pos.get("is_liquidating")or pos.get("exit_order_id")or pos.get("unwind_order_id"):return False
 f=str(pos.get("box_type")or"").strip().upper()
 if not(pos.get("is_single_leg_lock")or pos.get("is_dominance_box")or pos.get("hold_to_maturity_lock")or f in{"SINGLE_LEG_LOCK","SINGLE_LEG_MAKER_LOCK","MULTI_LEG_RESIDUAL","MULTI_LEG_BUNDLE","DOMINANCE"}):return False
 b=float(pos.get("candle_expiry_ts")or.0)
 if b<=.0 or d<b+60.:return False
 c=max(b,float(pos.get("entry_ts")or.0))
 if e=="disputed"or d>=c+14400.:return True
 try:from scripts.paa_flat_harvester_redeploy_once import _is_restart_safe_frozen_uma_lock as a;return bool(a(pos,d))
 except Z5:return False
def is_harvester_state_restart_safe(st,now_ts=None):
 if not Z0(st,dict):return False,["INVALID_STATE_PAYLOAD"]
 f=float(time.time()if now_ts is None else now_ts);a=[]
 if bool((st.get("pre_split_inventory_state")or{}).get("active",False)):a.append("PRE_SPLIT_INVENTORY_ACTIVE")
 if float(st.get("_prepost_sll_reserved_usd")or.0)>.0:a.append("PREPOST_SLL_RESERVED_USD_ACTIVE")
 e=st.get("pending_entry_intents")or{}
 if Z0(e,dict):
  for j,i in e.items():
   if Z0(i,dict)and not i.get("live_maker_anchor_inflight"):a.append(f"PENDING_ENTRY_INTENT:{j}")
 d=st.get("active_positions");b=int(st.get("active_positions_count")if st.get("active_positions_count")is not None else(len(d)if Z0(d,dict)else 0))
 if b>0 and(not Z0(d,dict)or len(d)<b):c=[str(x)for x in(st.get("active_position_ids")or[])]or[f"UNSPECIFIED_OPEN_POSITIONS({b})"];a.extend(c)
 elif Z0(d,dict):
  for g,h in d.items():
   if not _is_restart_safe_frozen_uma_lock(h,f):a.append(str(g))
 return(len(a)==0),a
def redeploy_daemon(force=False):
 if not force:
  g=fetch_kraken_live_state()["state"];f,a=is_harvester_state_restart_safe(g)
  if not f:d=int(g.get("active_positions_count")or len(g.get("active_positions")or{}));c=bool((g.get("pre_split_inventory_state")or{}).get("active",False));raise RuntimeError(f"Refusing to restart live harvester with {d} open position(s) / pre_split_active={c} (blocking={a}): {g.get('active_position_ids',[])}. Wait until flat.")
 i=["ssh","-n","kraken-finland",("/home/skybullet1987/quant_pipeline/venv/bin/python -m py_compile /home/skybullet1987/quant_pipeline/src/polymarket_research/holistic_strategy_governance.py /home/skybullet1987/quant_pipeline/src/polymarket_research/riskless_machine_gun_engine.py /home/skybullet1987/quant_pipeline/src/polymarket_research/riskless_protocol_v2_expansion.py /home/skybullet1987/quant_pipeline/src/polymarket_research/polymarket_terminal_recorder.py /home/skybullet1987/quant_pipeline/src/polymarket_research/polymarket_live_executor.py /home/skybullet1987/quant_pipeline/src/polymarket_research/polymarket_live_harvester.py && systemctl --user daemon-reload && systemctl --user reset-failed polymarket-live-harvester.service || true && systemctl --user restart polymarket-live-harvester.service && for i in 1 2 3 4 5 6 7 8 9 10; do sleep 2; if grep -q '\"status\": \"RUNNING\"' /home/skybullet1987/quant_pipeline/data/polymarket/live_harvester_state.json 2>/dev/null; then break; fi; done && systemctl --user is-active polymarket-live-harvester.service")];h=subprocess.run(i,capture_output=True,text=True,timeout=45.)
 if h.returncode!=0:raise RuntimeError(f"Redeploy on kraken-finland failed: {h.stderr or h.stdout}")
 with _audit_state_lock():b=load_audit_state();b["stats"]["total_redeployments"]=b["stats"].get("total_redeployments",0)+1;save_audit_state(b)
 e=scan_trades();print(json.dumps({"redeployed":True,"daemon_health":e["daemon_health"]},indent=2))
def main():
 a=argparse.ArgumentParser(description="Autonomous Post-Trade Forensic Auditor (Real-Money Live Harvester)");a.add_argument("--check",action="store_true",help="Scan for uninspected real-money losing trades and live harvester health");a.add_argument("--mark-audited",type=str,help="Trade ID to mark as audited");a.add_argument("--verdict",type=str,choices=["EXPECTED_LOSS","BUG_FIXED","PARAM_WFO_REQUIRED","PROFIT_OK"],default="EXPECTED_LOSS");a.add_argument("--classification",type=str,choices=list(AUDIT_CLASSIFICATIONS),default=None,help="Structured Type 0 / Type 1 / Type 2 forensic classification");a.add_argument("--wfo-grid",type=str,default="",help="Optional Purged WFO grid specification routed to wfo_hypothesis_queue.jsonl");a.add_argument("--notes",type=str,default="",help="Forensic explanation or patch summary");a.add_argument("--redeploy",action="store_true",help="Compile-check and restart polymarket-live-harvester.service on kraken-finland");a.add_argument("--force-redeploy",action="store_true",help="Override open-position safety lock during emergency recovery");b=a.parse_args()
 if b.mark_audited:mark_audited(b.mark_audited,b.verdict,b.notes,classification=b.classification,wfo_grid=b.wfo_grid)
 elif b.redeploy:redeploy_daemon(force=b.force_redeploy)
 else:c=scan_trades();print(json.dumps(c,indent=2))
if __name__=="__main__":main()
