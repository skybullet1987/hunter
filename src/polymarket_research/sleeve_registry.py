"""
DOMINUS — Canonical Strategy Sleeve Registry (`sleeve_registry.py`).

Single source of truth for sleeve regime classification (`R0_PURE`, `R1_GUARDED`,
`FAML_LP`, `DOMAIN_B_REBATE`, `R2_RETIRED`, `QUARANTINED`) imported uniformly across:
  - `stage_c_zero_loss_velocity.py` (`D-014` daily loss circuit breakers & live gates)
  - `execution_control_plane.py` (`UnifiedExecutionCoordinator` oversight & caps)
  - `domain_b_rebate_maker_live.py` (Domain B live rebate maker)
  - `audit_losing_trades.py` (3-Verdict Forensic Wall — prevents false `PLUMBING_0_PARAM`)
  - `src/paa_os/accountant.py` & `src/paa_os/monitor.py` & `scripts/dominus_command_center.py`

Eliminates cross-file drift where new sleeves (e.g. `DOMAIN_B_REBATE_MAKER`) were omitted
from `D-014` breakers or triggered false P0 AI worktree repair loops on bounded stop-losses.
"""

from __future__ import annotations

from typing import Any, FrozenSet

from src.polymarket_research.r0_shadow_tournament_models import R0_TRACK_TO_LIVE_SLEEVE

# 1. Guarded R1 Canaries (bounded <= 3% NAV clip, isolated R1 UTC daily loss breaker)
GUARDED_R1_CANARY_SLEEVES: FrozenSet[str] = frozenset(
    {
        "S2_EXACT_TWAP_LOCK",
        "S2_RTDS_EXACT_TWAP_INTEGRATOR",
        "SP2_NBA_ENDGAME_LOCK",
        "B2_BARRIER_NO_LOCK",
    }
)

# 2. Managed Family L Passive Liquidity Rewards Quoter (isolated Fam L UTC daily loss breaker)
FAML_LIQUIDITY_REWARDS_SLEEVES: FrozenSet[str] = frozenset(
    {
        "LP_2A_COVER_FLOOR_COMPLETE_SET",
    }
)

# 3. Managed Domain B Active Maker Fee Rebates Quoter (isolated Domain B UTC daily loss breaker)
DOMAIN_B_REBATE_MAKER_SLEEVES: FrozenSet[str] = frozenset(
    {
        "DOMAIN_B_REBATE_MAKER",
    }
)

# 3b. Graduated Shadow Tournament Live Sleeves (Barbell Wave B + Directional Alpha P3/P1;
#     strictly default-OFF until auto-graduated, bounded 3%->5% NAV canary clip, isolated UTC breaker)
BARBELL_TRACK_TO_LIVE_SLEEVE = {
    "T2B_SPORTS_SHARP_ANCHOR": "BARBELL_T2B_SPORTS_SHARP",
    "T2C_DERIBIT_IV_AND_MACRO_LADDERS": "BARBELL_T2C_DERIBIT_IV",
    "T2D_MENTIONS_AND_HAWKES_COUNTS": "BARBELL_T2D_MENTIONS_HAWKES",
    "S4A_DISPUTED_COMPLETE_SET_MERGE": "BARBELL_S4A_DISPUTED_MERGE",
    "T2E_EQUITY_COMMODITY_IV_NO": "BARBELL_T2E_EQUITY_IV",
    "T2G_ALTCOIN_CONSERVATIVE_VOL_NO": "BARBELL_T2G_ALTCOIN_IV",
    "T3A_GLOBAL_ENSEMBLE_WEATHER_NO": "BARBELL_T3A_GLOBAL_WEATHER_NO",
    "T3C_SIBLING_LIQUIDITY_VACUUM": "BARBELL_T3C_LIQ_VACUUM",
    "T3E_LIVE_METAR_WEATHER_LOCK": "BARBELL_T3E_METAR_LOCK",
    "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY": "BARBELL_T4A_RANGE_PARITY",
    "T4B_STRIKE_LADDER_CONVEXITY_RV": "BARBELL_T4B_CONVEXITY_RV",
    "T4C_MIDRANGE_DERIBIT_IV_SKEW": "BARBELL_T4C_DERIBIT_SKEW",
    "T4D_FAVORITE_LONGSHOT_BIAS_NO": "BARBELL_T4D_FLB_NO",
    "T4E_SPORTS_HEAVY_FAV_MAKER": "BARBELL_T4E_SPORTS_HFAV",
    "T4F_LIVE_SCOREBOARD_WINPROB": "BARBELL_T4F_LIVE_WINPROB",
    "T4G_ESPORTS_BO3_MATH_RV": "BARBELL_T4G_ESPORTS_BO3",
    "T4H_KALSHI_ORACLE_LAG": "BARBELL_T4H_KALSHI_LAG",
    "T4I_CLOSING_HOUR_DRIFT": "BARBELL_T4I_CLOSING_DRIFT",
    # PCL-056 Wave-3 Profit-Prioritized Net-New Tournament Expansion
    "T5A_SMART_MONEY_COHORT_FLOW": "BARBELL_T5A_SMART_MONEY",
    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE": "BARBELL_T5B_KALSHI_MACRO_MKR",
    "T5C_SPORTS_ALT_LINE_CURVE_RV": "BARBELL_T5C_SPORTS_ALT_RV",
    "T5D_ORNN_ASIAN_AVG_COMPUTE": "BARBELL_T5D_ORNN_ASIAN",
    "T5E_FED_SOFR_AND_SUM_CONVOLUTION": "BARBELL_T5E_FED_CONV",
    "T5F_MULTI_VERTICAL_ACCUMULATORS": "BARBELL_T5F_ACCUMULATORS",
    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV": "BARBELL_T5G_BARRIER_REFL",
    "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES": "BARBELL_T5H_COMBAT_TREES",
    "T5I_NEGRISK_ELIMINATION_SPILLOVER": "BARBELL_T5I_ELIM_SPILL",
    "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY": "BARBELL_T5J_BEHAV_MAKER",
    # PCL-073 Wave-4 Orthogonal Zero-Parameter Surface & Tree Tournament Expansion
    "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV": "BARBELL_T6A_SOCCER_POISSON_RV",
    "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV": "BARBELL_T6B_BARRIER_SURFACE_RV",
    "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV": "BARBELL_T6C_ORNN_SURFACE_RV",
    "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV": "BARBELL_T6D_ML_SPREAD_TRIANGLE",
    "T6E_PARTITION_CDF_PROBIT_SPLINE_RV": "BARBELL_T6E_PARTITION_SPLINE_RV",
    # PCL-074 Wave-5 Creative High-Velocity Profit-Maximizing Tournament Expansion
    "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV": "BARBELL_T7A_ESPORTS_LIVE_TRIANGLE",
    "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV": "BARBELL_T7B_SPORTS_HALFTIME_TREE",
    "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE": "BARBELL_T7C_KALSHI_EXT_ORACLE",
    "T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV": "BARBELL_T7D_SURVIVAL_HAZARD_FDV",
    "T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV": "BARBELL_T7E_CRYPTO_UPDOWN_PART",
    "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV": "BARBELL_T7F_CROSS_CRYPTO_BETA",
    # PCL-091 Wave-7 Uncorrelated Kalshi Extended & Tennis Tree Shadow Expansion (4 tracks)
    "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE": "BARBELL_T8A_KALSHI_ESP_EXT",
    "T8B_KALSHI_TENNIS_SHARP_ORACLE": "BARBELL_T8B_KALSHI_TENNIS",
    "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE": "BARBELL_T8C_KALSHI_SOC_3WAY",
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV": "BARBELL_T8D_TENNIS_TREE_RV",
    # PCL-095 Wave-8 High-ROI Uncorrelated Shadow Expansion (4 tracks)
    "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE": "BARBELL_T9E_KALSHI_MOVIES_NDX",
    "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV": "BARBELL_T9J_EQ_CMDTY_SKEW_RV",
    "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS": "BARBELL_T9K_MULTI_SMILE_RV",
    "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK": "BARBELL_T9L_SIBLING_SNAPBACK",
    # PCL-109 Wave-9 High-EV Orthogonal Shadow Expansion + PCL-116 Compact Pinnacle Soccer (5 tracks; shadow-only until graduated)
    "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER": "BARBELL_T10A_PINNACLE_SHARP",
    "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER": "BARBELL_T10B_PINNACLE_SOCCER",
    "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE": "BARBELL_T10C_KALSHI_LONGTAIL",
    "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE": "BARBELL_T11G_WX_CLI_METAR_NO",
    "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK": "BARBELL_T12C_META_ENSEMBLE",
    # PCL-134 Wave-10 Delta-Neutral Crypto Range-vs-Strike Gamma Pair (shadow-only until graduated)
    "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR": "BARBELL_T13A_DN_RANGE_GAMMA",
    # Overhaul M3: Delta-Neutral Crypto Smile Pair (paired separate leg positions in BARBELL_DN_SMILE)
    "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR": "BARBELL_DN_SMILE",
    # PCL-077 Wave-6 + PCL-091/095/134/137 Pure-R0 Riskless Arbitrage Shadow Expansion (40 tracks: R0_01..R0_40)
    **R0_TRACK_TO_LIVE_SLEEVE,
}
DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE = {
    "P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD": "DIR_P3_LIQUIDITY_SHOCK_HOLD",
    "P1_SHORT_OVERREACTION_REVERSION__HOLD": "DIR_P1_SHORT_OVERREACTION_HOLD",
}
GRADUATED_BARBELL_SLEEVES: FrozenSet[str] = frozenset(BARBELL_TRACK_TO_LIVE_SLEEVE.values())
GRADUATED_DIRECTIONAL_SLEEVES: FrozenSet[str] = frozenset(DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE.values())
GRADUATED_TOURNAMENT_SLEEVES: FrozenSet[str] = GRADUATED_BARBELL_SLEEVES | GRADUATED_DIRECTIONAL_SLEEVES

# 4. Managed R1 + Fam L + Domain B Bounded-Risk Sleeves (disjoint from GRADUATED_TOURNAMENT_SLEEVES)
R1_AND_FAML_MANAGED_SLEEVES: FrozenSet[str] = (
    GUARDED_R1_CANARY_SLEEVES
    | FAML_LIQUIDITY_REWARDS_SLEEVES
    | DOMAIN_B_REBATE_MAKER_SLEEVES
)

# Historical bounded-risk canary identifiers (forensic classification only; never enabled live by default)
LEGACY_BOUNDED_CANARY_SLEEVES: FrozenSet[str] = frozenset(
    {
        "MODE_4B_MAKER_FOK",
        "MODE_4B_MAKER_FOK_CANARY",
        "MODE_4B_COMPLETE_SET_MAKER_FOK",
        "B4_TOUCHED_BARRIER_WICK_LOCK",
    }
)

MANAGED_BOUNDED_RISK_SLEEVES: FrozenSet[str] = (
    R1_AND_FAML_MANAGED_SLEEVES | LEGACY_BOUNDED_CANARY_SLEEVES | GRADUATED_TOURNAMENT_SLEEVES
)

# 5. Retired / Hard-Blocked Directional R2 Sleeves (NEVER live under RISKLESS_PAA)
RETIRED_DIRECTIONAL_SLEEVES: FrozenSet[str] = frozenset(
    {
        "SLEEVE_1_CORE_302",
        "SLEEVE_1_SUBHOURLY_15M",
        "SOC2_EXACT_SCORE_2D_LATTICE",
        "SOC2_SCORE_TOTAL_BTTS_LATTICE",
        "DIRECTIONAL_1H_TAKER",
        "DIRECTIONAL_15M_MAKER",
    }
)

# 5b. Near-R0 Pre-Split Atomic NegRisk Sleeves (closed-partition atomic split + sell YES overround)
NEAR_R0_PRESPLIT_SLEEVES: FrozenSet[str] = frozenset(
    {
        "S2_NEGRISK_PRESPLIT_YES",
        "NEAR_R0_S2_NEGRISK_PRESPLIT_YES",
    }
)

# 6. Pure-R0 Zero-Loss Arbitrage & Verified Post-Clinch Sleeves
PURE_R0_CORE_SLEEVES: FrozenSet[str] = frozenset(
    {
        "S2_NEGRISK_PRESPLIT_YES",
        "NEAR_R0_S2_NEGRISK_PRESPLIT_YES",
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "D1_4H_DOMINANCE_BOX",
        "D1_QUIET_BOOK_BOX",
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "BOND1_UMA_RESOLUTION_CARRY",
        "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
        "BOND3_MULTISOURCE_DEAD_SPLIT",
        "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
        "UMA_READY1_LIVENESS_PRIORITY",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "COND1_MACRO_PARTITION_BOX",
        "NR_M1_DEAD_SEED_OVERROUND",
        "NR2_CONVERT_NO_SUBSET_ARB",
        "NR2_2LEG_CONVERT_NO_SUBSET_ARB",
        "NR2_PURE_CASH_CONVERT",
        "NR2_SUBSET_LIQUID_YES_CONVERT",
        "CLINCH_DEAD_SPLIT_LOCK",
        "B3_BARRIER_MONO_BOX",
        "CM_B3_PYTH_BARRIER_BOX",
        "FED1_CENTRAL_BANK_LP_BOX",
        "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX",
        "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
        "LP1_NBA_EXACT_MARGIN_AND_ML_SPREAD_BOX",
        "N1_NEGRISK_CROSS_BOX",
        "XV_SUBSET_NO_2LEG_BOX",
        "SP1_NBA_ZERO_FEE_BOX",
        "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
        "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
        "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",
        "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
        "TW1_COUNTING_TRUNCATION_AND_BOX",
        "MKR_REWARD_COMPLETE_SET_SHIELD",
        "LP_2B_POST_CLINCH_TAIL_LOCK",
        "M3_LADDER_MONO_BOX",
        "V7_MBKT_INTERVAL_PARTITION",
        "V7_FRECHET_POLYTOPE_ARB",
        "V7_POLYTOPE_LP_ARB",
        "GAS_CROSS_HORIZON_AND_LADDER_R0",
        "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0",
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
        "D2_12PM_BINANCE_BOX",
        "SUM1_FRECHET_SUM_TRIANGLES",
        "EQ1_TERMINAL_EQUITY_CLOSE_LOCK",
        "NR4_OPTIMAL_CHANNEL_CONVERT",
        "NR5_LOTTERY_FREEROLL_CONVERT",
        "NR2_SUBSET_CONVERT_FREE_TAIL",
        "HALFTIME_FREEZE_OFFSET_BOX",
        "NR6_CROSS_SLATE_SURJECTION_BOX",
        "B1_ITO_BARRIER_DIGITAL_DOMINANCE",
        "D1_TELESCOPING_CANDLE_BRIDGE",
    }
)

# 7. Permanently Live-Quarantined Sleeves (never admitted to live CLOB execution under RISKLESS_PAA)
ALWAYS_QUARANTINED_LIVE_SLEEVES: FrozenSet[str] = frozenset(
    {
        "SLEEVE_1_SUBHOURLY_15M",
        "SLEEVE_1_CORE_302",
        "SOC2_EXACT_SCORE_2D_LATTICE",
        "WS_FLASH_SPLIT_OVERROUND",
        "GAS1_AAA_GASOLINE_LOCK",
        "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",
        "W1_SOLAR_PEAK_LOCK",
        "W1_LOW_TROUGH_LOCK",
        "U1_DAILY_UPDOWN_LOCK",
        "CM_B2_PYTH_SESSION_NO_LOCK",
        "CM_U1_PYTH_CLOSE_LOCK",
        "SP1_NBA_SPREAD_POLISH_MIDDLE",
        "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE",
    }
)


def normalize_sleeve_id(val: Any) -> str:
    """Canonical uppercase sleeve string normalizer."""
    return str(val or "").strip().upper()


def is_domain_b_sleeve(sleeve: Any) -> bool:
    return normalize_sleeve_id(sleeve) in DOMAIN_B_REBATE_MAKER_SLEEVES


def is_faml_sleeve(sleeve: Any) -> bool:
    return normalize_sleeve_id(sleeve) in FAML_LIQUIDITY_REWARDS_SLEEVES


def is_guarded_r1_sleeve(sleeve: Any) -> bool:
    return normalize_sleeve_id(sleeve) in GUARDED_R1_CANARY_SLEEVES


def is_graduated_tournament_sleeve(sleeve: Any) -> bool:
    return normalize_sleeve_id(sleeve) in GRADUATED_TOURNAMENT_SLEEVES


def is_managed_bounded_risk_sleeve(sleeve: Any) -> bool:
    """Returns True for R1 / Fam L / Domain B / Graduated Tournament sleeves with bounded stop-loss variance."""
    sl = normalize_sleeve_id(sleeve)
    return sl in MANAGED_BOUNDED_RISK_SLEEVES or sl in GRADUATED_TOURNAMENT_SLEEVES


def is_pure_r0_sleeve(sleeve: Any) -> bool:
    sl = normalize_sleeve_id(sleeve)
    if sl in PURE_R0_CORE_SLEEVES:
        return True
    if sl in MANAGED_BOUNDED_RISK_SLEEVES or sl in GRADUATED_TOURNAMENT_SLEEVES or sl in RETIRED_DIRECTIONAL_SLEEVES:
        return False
    return False


def classify_sleeve_regime(sleeve: Any) -> str:
    """Classifies any sleeve ID into a canonical governance & telemetry bucket."""
    sl = normalize_sleeve_id(sleeve)
    if sl in DOMAIN_B_REBATE_MAKER_SLEEVES:
        return "DOMAIN_B_REBATE"
    if sl in GRADUATED_TOURNAMENT_SLEEVES:
        return "GRADUATED_TOURNAMENT"
    if sl in FAML_LIQUIDITY_REWARDS_SLEEVES:
        return "FAML_LP"
    if sl in GUARDED_R1_CANARY_SLEEVES:
        return "R1_GUARDED"
    if sl in PURE_R0_CORE_SLEEVES:
        return "R0_PURE"
    if sl in RETIRED_DIRECTIONAL_SLEEVES:
        return "R2_RETIRED"
    return "QUARANTINED_OR_OTHER"
