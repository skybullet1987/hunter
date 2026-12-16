#!/usr/bin/env python3
"""
DOMINUS — Wave B Barbell Multi-Strategy Read-Only Shadow Engine (`barbell_shadow_strategies.py`)
===============================================================================================
Pure-Python (stdlib-only, zero heavy deps, `< 50 MiB` RSS), deterministic, zero-credential
strategy evaluation, honest L2 microstructure fill simulation, UPK fractional-Kelly sizing,
and strict shadow-to-live graduation grading for the surviving net-new Barbell strategies:

  Tier 1 — Base Structural Ballast:
    1. `S4A_DISPUTED_COMPLETE_SET_MERGE` : Pure-R0 disputed-book (`umaResolutionStatus=="disputed"`)
       complete-set merge (`YES + NO < $0.985` taker / `<= $0.96` passive catch-bid -> `$1.00 pUSD`, `$0` DVM risk).
    2. `S3_IPO_ANCHORED_FIRST_PRICER`    : Standardized non-barrier `0–6h` externally-anchored launches
       (`Q_others` thin, `spread >= 4c`, `$1.00/mkt/day` payout cliff tracked, `mergePositions` exit).
    3. `S2_NEGRISK_PRESPLIT_YES`         : Shadow-gated calm closed `NegRisk` (`negRiskAugmented==False`)
       pre-split `YES`-overround passive seller (tracks completion rate vs 1-leg adverse fill skew).
    4. `S1_INPLAY_DELAY_MM`              : Shadow-gated live sports ML/Spread/Total maker ONLY when
       CLOB `seconds_delay >= 2.0s` (logs actual delay distribution + `+30s/+120s` markout, `N>=100` gate).

  Tier 2 — High-Turnover Asymmetric R2 Core (`0.25x` UPK Kelly, `<=5%` clip, `<=15%` factor cap):
    5. `T2B_SPORTS_SHARP_ANCHOR`         : De-vigged ESPN/sportsbook consensus vs Polymarket ML books
       (side-by-side `PREGAME_PASSIVE_MAKER` `0%` fee & `PAUSE_HOLD_TAKER` `HOLD_TO_SETTLEMENT`).
    6. `T2C_DERIBIT_IV_AND_MACRO_LADDERS`: Live Deribit BTC/ETH IV surface -> `>= 88c` crypto `BUY NO`
       (respecting canonical linear `exp=1.0, 720bps` `crypto_fees_v2`!) + `0%`-fee deadline/macro ladder smoothness RV.
    7. `T2D_MENTIONS_AND_HAWKES_COUNTS`  : Live `xtracker` Elon Musk counts with diurnal overdispersed
       Negative-Binomial / Hawkes remaining-count distribution (`<= 10%` cluster cap per weekly event).

  Tier 3 — Episodic Event & Tail Convexity:
    8. `T3A_HRRR_WEATHER_NO`             : 3km `ncep_hrrr_conus` peak-temp + `D-006` `±1.1C` envelope ->
       narrow `1C/2F` bucket `BUY NO` (`78c–95c`, `KMIA` `6707502`/`6707503` hard-blocked).
    9. `T3B_P4_PREMATURE_UMA_PANIC`      : Strictly timestamp-provable `P4` ("Too Early") disputed CLOB
       panic buys (`now < endDate - 1h`, `$0.55–$0.85`, `<= 5%` clip, zero MEV bond assumptions).

  Cross-Engine Diagnostic:
    - `FLOW_TOXICITY_VETO_DIAG`          : Tracks L2 OBI + sweep-persistence toxicity flags alongside every
      entry so post-settlement evaluation quantifies exact drawdown reduction from a flow-veto layer.

Hard Safety Invariants:
  - ZERO live orders, ZERO `.env` access, ZERO touches to protected files (`PermissionGate == (True, [])`).
  - Canonical Nov 27 Protocol V2/V3 fee curves from `market_math_and_ticks.py` (`exp=1.0` linear crypto fees!).
  - Honest L2 depth sweep (never midpoint fills!), `5.0`-share min lot, `allow_min_lot_round_up = False`,
    `1.5x` cost-stress counterfactual on every trade, and bootstrap `CI95_lo` + Brier Skill Score (`BSS`) grading.
"""

from __future__ import annotations

import calendar
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import math
import random
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

try:
    from src.polymarket_research.market_math_and_ticks import (
        CANONICAL_FEE_SCHEDULES_BPS,
        CANONICAL_REBATE_RATES,
        canonical_tick_size,
        snap_price_to_tick,
    )
except ImportError:  # pragma: no cover - fallback when PYTHONPATH=src
    from polymarket_research.market_math_and_ticks import (  # type: ignore[no-redef]
        CANONICAL_FEE_SCHEDULES_BPS,
        CANONICAL_REBATE_RATES,
        canonical_tick_size,
        snap_price_to_tick,
    )

try:
    from src.polymarket_research.barrier_onetouch_svi_engine import (
        empirical_binance_1m_wick_multiplier,
    )
except ImportError:  # pragma: no cover - fallback when PYTHONPATH=src
    from polymarket_research.barrier_onetouch_svi_engine import (  # type: ignore[no-redef]
        empirical_binance_1m_wick_multiplier,
    )

# ---------------------------------------------------------------------------
# Hard Invariants & Track Constants
# ---------------------------------------------------------------------------

FROZEN_KMIA_MARKET_IDS = frozenset({"6707502", "6707503"})
MIN_ORDER_SHARES: float = 5.0
MIN_MARKETABLE_NOTIONAL_USD: float = 1.00
DEFAULT_VIRTUAL_NAV_USD: float = 1000.0  # Barbell sweet spot (`$1k`) + `$205` scale tracking

TRACK_IDS: Tuple[str, ...] = (
    "S4A_DISPUTED_COMPLETE_SET_MERGE",
    "S3_IPO_ANCHORED_FIRST_PRICER",
    "S2_NEGRISK_PRESPLIT_YES",
    "S1_INPLAY_DELAY_MM",
    "T2B_SPORTS_SHARP_ANCHOR",
    "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
    "T2D_MENTIONS_AND_HAWKES_COUNTS",
    "T2E_EQUITY_COMMODITY_IV_NO",
    "T2G_ALTCOIN_CONSERVATIVE_VOL_NO",
    "T3A_HRRR_WEATHER_NO",
    "T3A_GLOBAL_ENSEMBLE_WEATHER_NO",
    "T3B_P4_PREMATURE_UMA_PANIC",
    "T3C_SIBLING_LIQUIDITY_VACUUM",
    "T3E_LIVE_METAR_WEATHER_LOCK",
    "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
    "T4B_STRIKE_LADDER_CONVEXITY_RV",
    "T4C_MIDRANGE_DERIBIT_IV_SKEW",
    "T4D_FAVORITE_LONGSHOT_BIAS_NO",
    "T4E_SPORTS_HEAVY_FAV_MAKER",
    "T4F_LIVE_SCOREBOARD_WINPROB",
    "T4G_ESPORTS_BO3_MATH_RV",
    "T4H_KALSHI_ORACLE_LAG",
    "T4I_CLOSING_HOUR_DRIFT",
    # PCL-056 Wave-3 Profit-Prioritized Net-New Tournament Expansion (10 orthogonal tracks)
    "T5A_SMART_MONEY_COHORT_FLOW",
    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
    "T5C_SPORTS_ALT_LINE_CURVE_RV",
    "T5D_ORNN_ASIAN_AVG_COMPUTE",
    "T5E_FED_SOFR_AND_SUM_CONVOLUTION",
    "T5F_MULTI_VERTICAL_ACCUMULATORS",
    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
    "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
    "T5I_NEGRISK_ELIMINATION_SPILLOVER",
    "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
    # PCL-073 Wave-4 Orthogonal Zero-Parameter Surface & Tree Tournament Expansion (5 tracks)
    "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV",
    "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
    "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV",
    "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV",
    "T6E_PARTITION_CDF_PROBIT_SPLINE_RV",
    # PCL-074 Wave-5 Creative High-Velocity Profit-Maximizing Tournament Expansion (6 tracks)
    "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
    "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV",
    "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
    "T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV",
    "T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV",
    "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV",
    # PCL-091 Wave-7 Uncorrelated Kalshi Extended & Tennis Tree Shadow Expansion (4 tracks)
    "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
    "T8B_KALSHI_TENNIS_SHARP_ORACLE",
    "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
    # PCL-095 Wave-8 High-ROI Uncorrelated Shadow Expansion (4 Barbell tracks)
    "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE",
    "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
    "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
    "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK",
    # PCL-109 Wave-9 High-EV Orthogonal Shadow Expansion + PCL-116 Compact Pinnacle Soccer (5 Barbell tracks)
    "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
    "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
    "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
    "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE",
    "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    # PCL-134 Wave-10 Delta-Neutral Crypto Range-vs-Strike Gamma Pair (1 Barbell track)
    "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR",
    # PCL-161 Wave-13 Colab-Discovered Isolated NHL 0%-Fee Sharp Maker (1 Barbell shadow-only track)
    "T15C_ISOLATED_NHL_SHARP_MAKER",
    # PCL-171 Wave-14 Uncorrelated Kalshi /events Macro & Politics 0%-Fee Sharp Maker (1 shadow-only track)
    "T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER",
    # PCL-178 Wave-15 Colab-Verified Unit-Safe Single-Stock & Futures-Basis Option/Barrier 0%-Fee Maker (1 shadow-only track)
    "T15A_V21_UNIT_SAFE_OPTIONS_BARRIER_MAKER",
    # PCL-183 Wave-16 Colab NB06 v2.3 / NB09 Isolated 3-Way Soccer ML & Pure Single-Stock Equity Threshold 0%-Fee Makers (2 shadow-only tracks)
    "T15E_ISOLATED_SOCCER_ML_SHARP_MAKER",
    "T15F_ISOLATED_EQUITY_THRESHOLD_IV_MAKER",
    # PCL-185 Wave-17 Deribit-Equivalent Institutional Options/CDF Smile Makers (4 shadow-only tracks)
    "T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER",
    "T17C_KALSHI_CDF_AND_FED_RATES_MAKER",
    "T17E_BINANCE_EAPI_METALS_ALT_SMILE_MAKER",
    "T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER",
    # PCL-077 Wave-6 Pure-R0 Riskless Arbitrage Shadow Tournament Expansion (32 tracks)
    "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
    "R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE",
    "R0_03_RANGE_SUBSET_ABOVE_LOWER_BOUND_BOX",
    "R0_04_RANGE_DISJOINT_ABOVE_UPPER_BOUND_BOX",
    "R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX",
    "R0_06_UP_BARRIER_MONOTONICITY_BOX",
    "R0_07_DOWN_BARRIER_MONOTONICITY_BOX",
    "R0_08_CUMULATIVE_DEADLINE_SURVIVAL_BOX",
    "R0_09_CROSS_HORIZON_BARRIER_INCLUSION_BOX",
    "R0_10_EARTHQUAKE_COUNT_THRESHOLD_LADDER_BOX",
    "R0_11_ORNN_COMPUTE_STRIKE_MONOTONICITY_BOX",
    "R0_12_MACRO_RATE_THRESHOLD_DOMINANCE_BOX",
    "R0_13_NEGRISK_EXHAUSTIVE_ALL_YES_COMPLETE_SET",
    "R0_14_NEGRISK_TWO_LEG_NO_MUTUAL_EXCLUSION_BOX",
    "R0_15_FED_DECISION_PARTITION_COMPLETE_BOX",
    "R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX",
    "R0_17_COUNT_PARTITION_DISJOINT_NO_PAIR_BOX",
    "R0_18_THREE_WAY_SOCCER_1X2_COMPLETE_PARITY",
    "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
    "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX",
    "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX",
    "R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY",
    "R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX",
    "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE",
    "R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX",
    "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
    "R0_27_ORNN_SETTLED_SUM_ARITHMETIC_FLOOR_LOCK",
    "R0_28_USGS_REVIEWED_QUAKE_EXCEEDED_COUNT_LOCK",
    "R0_29_XTRACKER_EXCEEDED_POST_COUNT_FLOOR_LOCK",
    "R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK",
    "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
    "R0_32_EXACT_CROSS_EVENT_DUPLICATE_PARITY_BOX",
    # PCL-091 Wave-7 Pure-R0 Tennis, Soccer Equivalence & Player-Prop Ladder Dominance (3 tracks)
    "R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE",
    "R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX",
    "R0_35_PLAYER_PROP_MILESTONE_MONOTONICITY_BOX",
    # PCL-095 Wave-8 Pure-R0 Post-Event Official Actuals Deterministic Lock (1 track)
    "R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK",
    # PCL-134 Wave-10 Pure-R0 Zero-Fee Deadline Calendar & Disjoint Crypto Range 2-NO Maker Boxes (2 tracks)
    "R0_37_ZERO_FEE_DEADLINE_CALENDAR_MAKER_BOX",
    "R0_38_CRYPTO_RANGE_BRACKET_DISJOINT_NO_MAKER_BOX",
    # PCL-137 Wave-11 Pure-R0 NegRisk Favorite-Pair Maker Convert & Cross-Market Implication Maker Boxes (2 tracks)
    "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
    "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
    # PCL-139 Wave-12 Pure-R0 Sub-Period/Team-Total Corridors, NegRisk Tail Convert, Cross-Structure Parity & Hedged LP Reward Shield (4 tracks)
    "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
    "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
    "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
    "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD",
)

# Graduation gate requirements (`AGENTS.md` / Swarm Barbell Synthesis)
DEFAULT_GRAD_MIN_CLUSTERS: int = 50
S1_GRAD_MIN_FILLS: int = 100
S4A_GRAD_MIN_EVENTS: int = 15
GRAD_MIN_BSS: float = 0.05

# Barrier keywords excluded from S3 Anchored IPO (avoids `m.startDate` touch-barrier traps)
_BARRIER_KEYWORDS = (
    "hit ",
    "reach ",
    "dip to",
    "touch ",
    "above $",
    "below $",
    "all-time high",
    "all time high",
)

# Subjective / ambiguous dispute keywords blacklisted from T3B_P4
_SUBJECTIVE_DISPUTE_KEYWORDS = (
    "say ",
    "mention",
    "tweet",
    "speech",
    "bill",
    "motion",
    "congress",
    "senate",
    "house pass",
    "court",
    "ruling",
    "ceasefire",
    "invade",
    "strike",
    "resign",
    "temperature",
    "highest temp",
    "weather",
    # PCL-051: Block subjective AI/science/geopolitical claim markets that can resolve early on news
    "solve",
    "prove",
    "ai ",
    "agi",
    "discover",
    "breakthrough",
    "claim",
    "official",
    "war",
    "treaty",
    "bankrupt",
    "announce",
    "launch",
    "release",
    "arrest",
    "indict",
)

# PCL-051: Anytime-trigger phrasing excluded from T3B_P4 (a YES event CAN legitimately resolve
# before endDate on "in 2026" / "by Dec 31" / touch-barrier markets -> NOT timestamp-provable P4!)
_P4_ANYTIME_TRIGGER_PATTERNS = (
    " in 202",
    " by ",
    " before ",
    "hit ",
    "reach ",
    "touch ",
    "dip ",
    "ever ",
)

# US weather ICAO stations for 3km HRRR (`KMIA` explicitly excluded per D-001)
#
# Coverage audit (2026-11-30): Polymarket resolves Dallas on Dallas Love Field (`KDAL`, not `KDFW`),
# Houston on William P. Hobby (`KHOU`) and Austin on Austin-Bergstrom (`KAUS`) per the live market
# rules text, so the station grid now points at the actual resolution sources.
HRRR_US_STATIONS: Dict[str, Tuple[float, float, Tuple[str, ...]]] = {
    "KLGA": (40.7769, -73.8740, ("new york", "nyc", "laguardia", "klga")),
    "KORD": (41.9742, -87.9073, ("chicago", "o'hare", "ohare", "kord")),
    "KLAX": (33.9416, -118.4085, ("los angeles", "lax", "klax")),
    "KDAL": (32.8471, -96.8518, ("dallas", "love field", "kdal")),
    "KATL": (33.6407, -84.4277, ("atlanta", "katl")),
    "KSEA": (47.4502, -122.3088, ("seattle", "ksea")),
    "KDEN": (39.8561, -104.6737, ("denver", "kden")),
    "KBOS": (42.3656, -71.0096, ("boston", "kbos")),
    "KHOU": (29.6454, -95.2789, ("houston", "hobby", "khou")),
    "KAUS": (30.1945, -97.6699, ("austin", "kaus")),
}

# Global Polymarket weather resolution stations verified against live Gamma descriptions
# (2026-12-02 audit: London=EGLC London City, Paris=LFPB Le Bourget, Moscow=UUWW Vnukovo,
# Panama City=MPMG Gelabert, Istanbul=LTFM, Hong Kong=HKO; KMIA permanently excluded per D-001).
GLOBAL_WEATHER_STATIONS: Dict[str, Tuple[float, float, Tuple[str, ...]]] = {
    **HRRR_US_STATIONS,
    "EGLC": (51.5048, 0.0495, ("london", "eglc")),
    "LFPB": (48.9694, 2.4414, ("paris", "le bourget", "lfpb")),
    "LEMD": (40.4719, -3.5626, ("madrid", "barajas", "lemd")),
    "RKSI": (37.4602, 126.4407, ("seoul", "incheon", "rksi")),
    "CYYZ": (43.6777, -79.6248, ("toronto", "pearson", "cyyz")),
    "EDDM": (48.3538, 11.7861, ("munich", "eddm")),
    "LIMC": (45.6306, 8.7281, ("milan", "malpensa", "limc")),
    "ZBAA": (40.0799, 116.6031, ("beijing", "zbaa")),
    "RJTT": (35.5494, 139.7798, ("tokyo", "haneda", "rjtt")),
    "NZWN": (-41.3272, 174.8052, ("wellington", "nzwn")),
    "SAEZ": (-34.8222, -58.5358, ("buenos aires", "ezeiza", "saez")),
    "SBGR": (-23.4356, -46.4731, ("sao paulo", "são paulo", "guarulhos", "sbgr")),
    "LLBG": (32.0055, 34.8854, ("tel aviv", "ben gurion", "llbg")),
    "ZSPD": (31.1443, 121.8083, ("shanghai", "pudong", "zspd")),
    "EPWA": (52.1657, 20.9671, ("warsaw", "chopin", "epwa")),
    "EHAM": (52.3105, 4.7683, ("amsterdam", "schiphol", "eham")),
    "WSSS": (1.3644, 103.9915, ("singapore", "changi", "wsss")),
    "LTFM": (41.2753, 28.7519, ("istanbul", "ltfm")),
    "LTAC": (40.1281, 32.9951, ("ankara", "ltac")),
    "EFHK": (60.3172, 24.9633, ("helsinki", "vantaa", "efhk")),
    "FACT": (-33.9715, 18.6021, ("cape town", "fact")),
    "MMMX": (19.4363, -99.0721, ("mexico city", "mmmx")),
    "HKO": (22.3019, 114.1742, ("hong kong",)),
    "RKPK": (35.1795, 128.9382, ("busan", "gimhae", "rkpk")),
    "MPMG": (8.9733, -79.5556, ("panama city", "mpmg")),
    "UUWW": (55.5915, 37.2615, ("moscow", "vnukovo", "uuww")),
    "VILK": (26.7606, 80.8893, ("lucknow", "vilk")),
    "OEJN": (21.6796, 39.1565, ("jeddah", "oejn")),
    "ZHHH": (30.7838, 114.2081, ("wuhan", "zhhh")),
    "ZGGG": (23.3924, 113.2988, ("guangzhou", "zggg")),
    # PCL-070: 7 live Polymarket weather cities verified against official Gamma `resolutionSource`
    # (`aviationweather.gov/api/data/metar?ids=XXXX`); Hong Kong (`HKO`) stays non-METAR!
    "ZUUU": (30.5785, 103.9471, ("chengdu", "zuuu")),
    "RCSS": (25.0697, 121.5525, ("taipei", "songshan", "rcss")),
    "KSFO": (37.6188, -122.3750, ("san francisco", "ksfo")),
    "ZGSZ": (22.6393, 113.8107, ("shenzhen", "zgsz")),
    "ZUCK": (29.7192, 106.6417, ("chongqing", "zuck")),
    "ZSQD": (36.2661, 120.3744, ("qingdao", "zsqd")),
    "WMKK": (2.7456, 101.7099, ("kuala lumpur", "wmkk")),
}

# Equities / ETFs / Commodities specs: canonical -> (yahoo_sym, min_vol_floor, ann_days, aliases)
EQUITY_COMMODITY_TICKERS: Dict[str, Tuple[str, float, float, Tuple[str, ...]]] = {
    "SPY": ("SPY", 0.14, 252.0, ("s&p 500", "(spy)", " spy ")),
    "QQQ": ("QQQ", 0.18, 252.0, ("nasdaq 100", "nasdaq-100", "(qqq)", " qqq ")),
    "NVDA": ("NVDA", 0.35, 252.0, ("nvidia", "(nvda)", " nvda ")),
    "TSLA": ("TSLA", 0.45, 252.0, ("tesla", "(tsla)", " tsla ")),
    "AAPL": ("AAPL", 0.20, 252.0, ("apple", "(aapl)", " aapl ")),
    "MSFT": ("MSFT", 0.20, 252.0, ("microsoft", "(msft)", " msft ")),
    "AMZN": ("AMZN", 0.25, 252.0, ("amazon", "(amzn)", " amzn ")),
    "META": ("META", 0.28, 252.0, ("meta platforms", "(meta)", " meta ")),
    "GOOGL": ("GOOGL", 0.24, 252.0, ("alphabet", "google", "(googl)", "(goog)")),
    "AMD": ("AMD", 0.38, 252.0, ("(amd)", " amd ")),
    "PLTR": ("PLTR", 0.48, 252.0, ("palantir", "(pltr)", " pltr ")),
    "NFLX": ("NFLX", 0.28, 252.0, ("netflix", "(nflx)", " nflx ")),
    "XAU": ("GC=F", 0.14, 252.0, ("gold (xauusd)", "gold (gc)", "xauusd", "will gold ")),
    "XAG": ("SI=F", 0.24, 252.0, ("silver (xagusd)", "silver (si)", "xagusd", "will silver ")),
    "CL": ("CL=F", 0.28, 252.0, ("crude oil", "wti crude", "(cl)")),
}

# Altcoin conservative volatility specs: asset -> (binance_sym, eth_iv_beta_mult, min_vol_floor, aliases)
ALTCOIN_VOL_SPECS: Dict[str, Tuple[str, float, float, Tuple[str, ...]]] = {
    "SOL": ("SOLUSDT", 1.20, 0.55, ("solana", "sol")),
    "XRP": ("XRPUSDT", 1.30, 0.55, ("xrp", "ripple")),
    "BNB": ("BNBUSDT", 1.10, 0.45, ("bnb", "binance coin")),
    "DOGE": ("DOGEUSDT", 1.35, 0.65, ("dogecoin", "doge")),
    "SUI": ("SUIUSDT", 1.35, 0.65, ("sui",)),
    "AVAX": ("AVAXUSDT", 1.30, 0.60, ("avalanche", "avax")),
    "HYPE": ("HYPEUSDT", 1.40, 0.70, ("hyperliquid", "hype")),
    "LINK": ("LINKUSDT", 1.25, 0.55, ("chainlink", "link")),
    "ADA": ("ADAUSDT", 1.30, 0.55, ("cardano", "ada")),
    "TRX": ("TRXUSDT", 1.15, 0.50, ("tron", "trx")),
}

# PCL-050 / PCL-069: Exact-airport Kalshi weather series -> Polymarket resolution ICAO station
# (Strictly single-airport matches: DAL KDFW!=KDAL, NYC KNYC!=KLGA, CHI KMDW!=KORD, MIA D-001 excluded!)
KALSHI_EXACT_WEATHER_SERIES: Dict[str, str] = {
    "KXHIGHLAX": "KLAX",
    "KXHIGHAUS": "KAUS",
    "KXHIGHDEN": "KDEN",
    "KXHIGHTSEA": "KSEA",
    "KXHIGHTATL": "KATL",
    "KXHIGHTBOS": "KBOS",
    "KXHIGHTHOU": "KHOU",
}

# PCL-050: Stern (1994) Brownian-motion in-play win-prob specs:
# league -> (n_reg_periods, period_sec, full_game_sigma_pts)
STERN_LEAGUE_PARAMS: Dict[str, Tuple[int, float, float]] = {
    "NBA": (4, 720.0, 12.0),
    "NCAAB": (2, 1200.0, 10.5),
    "NFL": (4, 900.0, 13.5),
    "CFB": (4, 900.0, 14.5),
    "NHL": (3, 1200.0, 2.45),
}


# ---------------------------------------------------------------------------
# Basic Math, Fee & L2 Microstructure Helpers
# ---------------------------------------------------------------------------

def sf(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        v = float(val)
        return v if math.isfinite(v) else float(default)
    except (TypeError, ValueError):
        return float(default)


def parse_iso_ts(val: Any) -> float:
    if val is None or isinstance(val, bool):
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(float(x) / math.sqrt(2.0)))


def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * float(x) * float(x)) / math.sqrt(2.0 * math.pi)


def _bs_call_r0(spot: float, strike: float, t_yr: float, sigma: float) -> float:
    """Black-Scholes vanilla call price (`r = 0`, `q = 0` crypto forward)."""
    if spot <= 0.0:
        return 0.0
    if strike <= 0.0:
        return float(spot)
    sig = max(1e-4, float(sigma))
    sig_rt = sig * math.sqrt(max(1e-9, float(t_yr)))
    d1 = (math.log(float(spot) / float(strike)) + 0.5 * sig * sig * float(t_yr)) / sig_rt
    d2 = d1 - sig_rt
    return max(0.0, float(spot) * norm_cdf(d1) - float(strike) * norm_cdf(d2))


def norm_ppf(p: float) -> float:
    """
    Pure-stdlib Acklam rational approximation to the standard normal inverse CDF `Phi^-1(p)`.
    Max relative error `< 1.15e-9` on `(1e-12, 1 - 1e-12)`.
    """
    pf = max(1e-12, min(1.0 - 1e-12, float(p)))
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    plow = 0.02425
    phigh = 1.0 - plow
    if pf < plow:
        q = math.sqrt(-2.0 * math.log(pf))
        num = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q) + c[5]
        den = ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q) + 1.0
        return num / den
    if pf <= phigh:
        q = pf - 0.5
        r = q * q
        num = ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r) + a[5]) * q
        den = (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r) + 1.0
        return num / den
    q = math.sqrt(-2.0 * math.log(1.0 - pf))
    num = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q) + c[5]
    den = ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q) + 1.0
    return -(num / den)


def invert_bo3_match_prob(p_match: float) -> Optional[float]:
    """
    Inverts stationary Best-of-3 match probability `P_match(q) = q^2 * (3 - 2q)` for per-map win prob `q`.
    Strictly monotonic on `[0, 1]`. Returns `None` if `p_match` is outside `(0.001, 0.999)`.
    """
    pm = sf(p_match, -1.0)
    if not (0.001 < pm < 0.999):
        return None
    lo, hi = 0.0, 1.0
    for _ in range(44):
        mid = 0.5 * (lo + hi)
        val = (mid * mid) * (3.0 - 2.0 * mid)
        if val < pm:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi), 6)


def invert_bo5_match_prob(p_match: float) -> Optional[float]:
    """
    PCL-070: Inverts stationary Best-of-5 match probability
    `P_match(q) = q^3 * (10 - 15*q + 6*q^2)` for per-map win prob `q`.
    Strictly monotonic on `[0, 1]` (`dP/dq = 30*q^2*(1-q)^2 > 0`).
    Returns `None` if `p_match` is outside `(0.001, 0.999)`.
    """
    pm = sf(p_match, -1.0)
    if not (0.001 < pm < 0.999):
        return None
    lo, hi = 0.0, 1.0
    for _ in range(48):
        mid = 0.5 * (lo + hi)
        val = (mid * mid * mid) * (10.0 - 15.0 * mid + 6.0 * mid * mid)
        if val < pm:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi), 6)


def stern_live_win_prob(
    *,
    score_diff: float,
    frac_remaining: float,
    sigma_game: float,
    sigma_safety_mult: float = 1.15,
    pregame_p_home: Optional[float] = None,
) -> float:
    """
    Stern (1994) Brownian-motion in-play win probability:
      `Phi((score_diff + mu_pregame * f_rem) / (sigma_eff * sqrt(f_rem)))`
    where `mu_pregame = sigma_game * Phi^-1(pregame_p_home)` adjusts for pre-game team strength
    mismatch (zero drift when `pregame_p_home` is omitted or 0.50), and `sigma_safety_mult > 1.0`
    inflates variance to conservatively price late-game comebacks.
    """
    f_rem = max(1e-5, min(1.0, float(frac_remaining)))
    sig_base = max(0.25, float(sigma_game))
    sig = sig_base * max(1.0, float(sigma_safety_mult))
    mu_pre = 0.0
    if pregame_p_home is not None:
        p0 = sf(pregame_p_home, 0.5)
        if 0.02 <= p0 <= 0.98:
            mu_pre = sig_base * norm_ppf(p0)
    z = (float(score_diff) + mu_pre * f_rem) / (sig * math.sqrt(f_rem))
    return max(0.001, min(0.999, norm_cdf(z)))


_MONTH_NAME_TO_NUM: Dict[str, int] = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def extract_question_date_ymd(
    question: str,
    fallback_end_date: str = "",
    ref_ts: Optional[float] = None,
) -> str:
    """
    Extracts target calendar date `YYYY-MM-DD` from question prose (e.g. `"on December 3"`),
    solving UTC-midnight rollover mismatches for Asia/Pacific weather markets (Tokyo/Seoul/Wellington).
    Falls back to `fallback_end_date[:10]`.
    """
    q = str(question or "")
    m = re.search(
        r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(20\d{2}))?\b",
        q,
        flags=re.IGNORECASE,
    )
    if m:
        mon = _MONTH_NAME_TO_NUM.get(m.group(1).lower()[:3], 0)
        day = int(m.group(2))
        if 1 <= mon <= 12 and 1 <= day <= 31:
            if m.group(3):
                yr = int(m.group(3))
            else:
                fb = str(fallback_end_date or "").strip()
                if len(fb) >= 4 and fb[:4].isdigit():
                    yr = int(fb[:4])
                    fb_mon = int(fb[5:7]) if len(fb) >= 7 and fb[5:7].isdigit() else mon
                    if mon == 12 and fb_mon == 1:
                        yr -= 1
                    elif mon == 1 and fb_mon == 12:
                        yr += 1
                else:
                    ref_dt = datetime.fromtimestamp(ref_ts if ref_ts else 1796083200.0, tz=timezone.utc)
                    yr = ref_dt.year
                    if mon == 1 and ref_dt.month == 12:
                        yr += 1
                    elif mon == 12 and ref_dt.month == 1:
                        yr -= 1
            try:
                return datetime(yr, mon, day, tzinfo=timezone.utc).strftime("%Y-%m-%d")
            except ValueError:
                pass
    fb = str(fallback_end_date or "").strip()
    return fb[:10] if len(fb) >= 10 else ""


def extract_question_deadline_ymd(
    question: str,
    fallback_end_date: str = "",
    ref_ts: Optional[float] = None,
) -> str:
    """
    PCL-074 / PCL-159: Extracts the terminal/deadline calendar date `YYYY-MM-DD` from question prose,
    taking the LAST date token when a range appears (e.g. `"December 7-13"` -> `"2026-12-13"`,
    `"November 30-December 6"` -> `"2026-12-06"`, `"December 29 - January 4"` -> `"2027-01-04"`,
    `"by December 31, 2026"` -> `"2026-12-31"`).
    Prevents range-start collisions on weekly touch barriers and `m["endDate"]` metadata mismatches
    while guarding against clock/decimal/unit suffixes (`"December 5 - 9 PM"`, `"December 13 - 4:00 PM"`).
    """
    q = str(question or "")
    matches = list(
        re.finditer(
            r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?"
            r"(?:\s*(?:-|–|—|to)\s*(\d{1,2})(?:st|nd|rd|th)?\b"
            r"(?![:.]\d|\s*(?:%|°|(?:a\.m\.|p\.m\.)(?=\W|$)|(?:am|pm|et|est|edt|utc|gmt|cet|pt|pst|pdt|ct|cst|cdt|hrs?|hours?|mins?|minutes?|bps|pts?|points?|maps?|sets?|games?|goals?)\b)))?"
            r"(?:,?\s*(20\d{2}))?\b",
            q,
            flags=re.IGNORECASE,
        )
    )
    if matches:
        last_m = matches[-1]
        mon = _MONTH_NAME_TO_NUM.get(last_m.group(1).lower()[:3], 0)
        d1 = int(last_m.group(2))
        d2 = int(last_m.group(3)) if last_m.group(3) else 0
        day = d2 if (1 <= d2 <= 31 and d2 >= d1) else d1
        if 1 <= mon <= 12 and 1 <= day <= 31:
            if last_m.group(4):
                yr = int(last_m.group(4))
            else:
                first_mon = _MONTH_NAME_TO_NUM.get(matches[0].group(1).lower()[:3], mon)
                fb = str(fallback_end_date or "").strip()
                if len(fb) >= 4 and fb[:4].isdigit():
                    yr = int(fb[:4])
                    fb_mon = int(fb[5:7]) if len(fb) >= 7 and fb[5:7].isdigit() else mon
                    if mon == 12 and fb_mon == 1:
                        yr -= 1
                    elif mon == 1 and fb_mon == 12:
                        yr += 1
                else:
                    ref_dt = datetime.fromtimestamp(ref_ts if ref_ts else 1796083200.0, tz=timezone.utc)
                    yr = ref_dt.year
                    if (mon == 1 and ref_dt.month == 12) or (len(matches) >= 2 and first_mon == 12 and mon == 1 and ref_dt.month >= 11):
                        yr += 1
                    elif mon == 12 and ref_dt.month == 1:
                        yr -= 1
            try:
                return datetime(yr, mon, day, tzinfo=timezone.utc).strftime("%Y-%m-%d")
            except ValueError:
                last_cal_day = calendar.monthrange(yr, mon)[1]
                if d2 >= d1 and 1 <= d1 <= last_cal_day < d2 <= 31:
                    return datetime(yr, mon, last_cal_day, tzinfo=timezone.utc).strftime("%Y-%m-%d")
                fb_s = str(fallback_end_date or "").strip()
                return fb_s[:10] if len(fb_s) >= 10 else ""
    if re.search(r"\bend\s+of\s+(20\d{2})\b", q, flags=re.IGNORECASE):
        m_eoy = re.search(r"\bend\s+of\s+(20\d{2})\b", q, flags=re.IGNORECASE)
        if m_eoy:
            return f"{int(m_eoy.group(1)):04d}-12-31"
    return extract_question_date_ymd(q, fallback_end_date=fallback_end_date, ref_ts=ref_ts)


def parse_kalshi_event_ticker_date_ymd(event_ticker: str) -> str:
    """
    PCL-051: Extracts exact game calendar date `YYYY-MM-DD` from a Kalshi sports event ticker
    (e.g. `KXNBAGAME-26DEC02BOSDET` -> `"2026-12-02"`). Prevents matching against Kalshi's
    `close_time` (which sits +14d after game date) or cross-matching back-to-back team rematches!
    """
    tk = str(event_ticker or "").strip().upper()
    m = re.search(r"-(\d{2})(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)(\d{2})", tk)
    if not m:
        return ""
    yr = 2000 + int(m.group(1))
    mon = _MONTH_NAME_TO_NUM.get(m.group(2).lower(), 0)
    day = int(m.group(3))
    if not (1 <= mon <= 12 and 1 <= day <= 31):
        return ""
    try:
        return datetime(yr, mon, day, tzinfo=timezone.utc).strftime("%Y-%m-%d")
    except ValueError:
        return ""


def parse_temp_bucket_with_tails_c(question: str) -> Optional[Tuple[float, float, bool, bool]]:
    """
    Parses weather temperature buckets including open-ended lower/upper tails for live METAR lock checks:
      - Narrow `[lo, hi]` -> `(lo_c, hi_c, False, False)`
      - Lower tail (`"50°F or below"` / `"10°C or below"`) -> `(-99.0, hi_c, True, False)`
      - Upper tail (`"60°F or higher"` / `"15°C or higher"`) -> `(lo_c, 99.0, False, True)`
    """
    narrow = parse_temp_bucket_c(question)
    if narrow is not None:
        return narrow[0], narrow[1], False, False
    q = str(question or "").lower()
    m_lf = re.search(r"(-?\d{1,3})\s*°?f\s*(?:or below|or lower|or less|and below|or under)", q)
    if m_lf:
        return -99.0, (float(m_lf.group(1)) - 32.0) * 5.0 / 9.0, True, False
    m_lc = re.search(r"(-?\d{1,2})\s*°?c\s*(?:or below|or lower|or less|and below|or under)", q)
    if m_lc:
        return -99.0, float(m_lc.group(1)), True, False
    m_hf = re.search(r"(-?\d{1,3})\s*°?f\s*(?:or higher|or above|or more|and above|\+)", q)
    if m_hf:
        return (float(m_hf.group(1)) - 32.0) * 5.0 / 9.0, 99.0, False, True
    m_hf2 = re.search(r"(?:>=|≥|at least)\s*(-?\d{1,3})\s*°?f\b", q)
    if m_hf2:
        return (float(m_hf2.group(1)) - 32.0) * 5.0 / 9.0, 99.0, False, True
    m_hc = re.search(r"(-?\d{1,2})\s*°?c\s*(?:or higher|or above|or more|and above|\+)", q)
    if m_hc:
        return float(m_hc.group(1)), 99.0, False, True
    m_hc2 = re.search(r"(?:>=|≥|at least)\s*(-?\d{1,2})\s*°?c\b", q)
    if m_hc2:
        return float(m_hc2.group(1)), 99.0, False, True
    return None


def parse_temp_bucket_f(question: str) -> Optional[Tuple[Optional[float], Optional[float], str]]:
    """
    Parses US Fahrenheit weather brackets for exact Kalshi `between`/`less`/`greater` matching:
      - `"between 69°F and 70°F"` / `"69-70°F"` -> `(69.0, 70.0, "between")`
      - `"57°F or below"` -> `(None, 57.0, "less_eq")`
      - `"84°F or higher"` -> `(84.0, None, "greater_eq")`
    """
    q = str(question or "").lower()
    m_rng = re.search(r"(-?\d{1,3})\s*(?:°?f)?\s*(?:-|–|to|and)\s*(-?\d{1,3})\s*°?f", q)
    if m_rng:
        lo_f, hi_f = float(m_rng.group(1)), float(m_rng.group(2))
        if 0.0 <= hi_f - lo_f <= 4.0:
            return lo_f, hi_f, "between"
    m_lo = re.search(r"(-?\d{1,3})\s*°?f\s*(?:or below|or lower|or less|and below)", q)
    if m_lo:
        return None, float(m_lo.group(1)), "less_eq"
    m_hi = re.search(r"(-?\d{1,3})\s*°?f\s*(?:or higher|or above|or more|and above)", q)
    if m_hi:
        return float(m_hi.group(1)), None, "greater_eq"
    return None


def resolve_canonical_fee_params(
    *,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    category: Optional[str] = None,
) -> Tuple[float, float, float, str]:
    """
    Returns `(rate, exponent, rebate_rate, normalized_fee_type)` from canonical Nov 27
    `market_math_and_ticks.py` schedules. Strictly honors `fees_enabled is False -> (0.0, 1.0, 0.0, 'zero_fee')`.
    """
    if fees_enabled is False:
        return 0.0, 1.0, 0.0, "zero_fee"
    ft = str(fee_type or "").strip().lower()
    if ft in ("zero_fee", "zero_fees", "none"):
        return 0.0, 1.0, 0.0, "zero_fee"
    if ft in CANONICAL_FEE_SCHEDULES_BPS:
        bps, exp = CANONICAL_FEE_SCHEDULES_BPS[ft]
        reb = float(CANONICAL_REBATE_RATES.get(ft, 0.20))
        return bps / 10000.0, float(exp), reb, ft
    cat = str(category or "").strip().lower()
    fallback_map = {
        "crypto": "crypto_fees",
        "sports": "sports_fees_v3",
        "politics": "politics_fees",
        "economics": "economics_fees",
        "macro": "economics_fees",
        "finance": "finance_prices_fees",
        "tech": "tech_fees",
        "mentions": "mentions_fees",
        "culture": "culture_fees",
        "weather": "weather_fees",
    }
    fb = fallback_map.get(cat, "general_fees")
    bps, exp = CANONICAL_FEE_SCHEDULES_BPS.get(fb, (500.0, 1.0))
    reb = float(CANONICAL_REBATE_RATES.get(fb, 0.25))
    return bps / 10000.0, float(exp), reb, fb


def compute_buy_effective_price(
    price: float,
    *,
    fee_rate: float,
    fee_exponent: float = 1.0,
    is_maker: bool = False,
    cost_stress_mult: float = 1.0,
) -> Tuple[float, float]:
    """
    Exact Protocol V2 BUY share-haircut effective price:
      `fee_ps = rate * (p * (1 - p))^exp`
      `h = fee_ps / p` (share haircut on BUY)
      `eff_px = p / max(1e-6, 1 - h)`
    When `is_maker=True`, taker fee is `0.0`.
    Returns `(effective_price_per_net_share, fee_per_share_usd)`.
    """
    p = max(0.001, min(0.999, float(price)))
    if is_maker or fee_rate <= 0.0:
        return p, 0.0
    fee_ps = float(fee_rate) * ((p * (1.0 - p)) ** float(fee_exponent)) * float(cost_stress_mult)
    haircut = min(0.50, fee_ps / max(1e-6, p))
    eff_px = min(0.9999, p / max(1e-6, 1.0 - haircut))
    return eff_px, fee_ps


def compute_sell_net_price(
    price: float,
    *,
    fee_rate: float,
    fee_exponent: float = 1.0,
    is_maker: bool = False,
    cost_stress_mult: float = 1.0,
) -> Tuple[float, float]:
    p = max(0.001, min(0.999, float(price)))
    if is_maker or fee_rate <= 0.0:
        return p, 0.0
    fee_ps = float(fee_rate) * ((p * (1.0 - p)) ** float(fee_exponent)) * float(cost_stress_mult)
    return max(0.0001, p - fee_ps), fee_ps


@dataclass
class L2BookSnapshot:
    token_id: str
    bids: List[Tuple[float, float]]  # sorted desc by price: [(px, size_shares), ...]
    asks: List[Tuple[float, float]]  # sorted asc by price: [(px, size_shares), ...]
    ts: float = 0.0

    @property
    def best_bid(self) -> float:
        return self.bids[0][0] if self.bids else 0.0

    @property
    def best_ask(self) -> float:
        return self.asks[0][0] if self.asks else 1.0

    @property
    def best_bid_size(self) -> float:
        return self.bids[0][1] if self.bids else 0.0

    @property
    def best_ask_size(self) -> float:
        return self.asks[0][1] if self.asks else 0.0

    @property
    def spread(self) -> float:
        if not self.bids or not self.asks:
            return 1.0
        return max(0.0, self.best_ask - self.best_bid)

    @property
    def midpoint(self) -> float:
        if not self.bids or not self.asks:
            return 0.5
        return 0.5 * (self.best_bid + self.best_ask)

    def l1_ask_usd(self) -> float:
        return self.best_ask * self.best_ask_size if self.asks else 0.0

    def l1_bid_usd(self) -> float:
        return self.best_bid * self.best_bid_size if self.bids else 0.0

    def top_k_obi(self, k: int = 5) -> float:
        """Top-k orderbook imbalance in `[-1, +1]`: positive = buy pressure, negative = sell pressure."""
        b_vol = sum(sz for _, sz in self.bids[:k])
        a_vol = sum(sz for _, sz in self.asks[:k])
        tot = b_vol + a_vol
        return (b_vol - a_vol) / tot if tot > 1e-9 else 0.0


def parse_clob_book_payload(token_id: str, payload: Mapping[str, Any], ts: float = 0.0) -> L2BookSnapshot:
    raw_bids = payload.get("bids") or []
    raw_asks = payload.get("asks") or []
    bids: List[Tuple[float, float]] = []
    asks: List[Tuple[float, float]] = []
    for row in raw_bids:
        if isinstance(row, Mapping):
            px, sz = sf(row.get("price")), sf(row.get("size"))
        elif isinstance(row, (list, tuple)) and len(row) >= 2:
            px, sz = sf(row[0]), sf(row[1])
        else:
            continue
        if 0.0 < px < 1.0 and sz > 0.0:
            bids.append((px, sz))
    for row in raw_asks:
        if isinstance(row, Mapping):
            px, sz = sf(row.get("price")), sf(row.get("size"))
        elif isinstance(row, (list, tuple)) and len(row) >= 2:
            px, sz = sf(row[0]), sf(row[1])
        else:
            continue
        if 0.0 < px < 1.0 and sz > 0.0:
            asks.append((px, sz))
    bids.sort(key=lambda x: -x[0])
    asks.sort(key=lambda x: x[0])
    return L2BookSnapshot(token_id=str(token_id), bids=bids[:15], asks=asks[:15], ts=ts)


@dataclass
class SweepFillResult:
    filled: bool
    reason: str
    gross_shares: float = 0.0
    net_shares: float = 0.0
    spent_usd: float = 0.0
    vwap_px: float = 0.0
    eff_px: float = 0.0
    eff_px_15x_stress: float = 0.0
    fee_usd: float = 0.0
    levels_consumed: int = 0
    slip_cents: float = 0.0


def simulate_l2_buy_sweep(
    book: L2BookSnapshot,
    target_notional_usd: float,
    *,
    fee_rate: float,
    fee_exponent: float = 1.0,
    max_price: float = 0.99,
    latency_drift_cents: float = 0.15,
    allow_min_lot_round_up: bool = False,
) -> SweepFillResult:
    """
    Honest live L2 ask sweep (never midpoint!):
      - Sweeps actual ask levels up to `max_price`.
      - Enforces `MIN_ORDER_SHARES = 5.0` and `MIN_MARKETABLE_NOTIONAL_USD = 1.00`.
      - Respects `allow_min_lot_round_up = False` (never forces Kelly upsizing on small accounts!).
      - Computes exact Protocol V2 BUY share-haircut effective price AND `1.5x` cost-stress price
        (1.5x fee + 1.5x spread/latency drift) for strict graduation stress testing.
    """
    if not book.asks or not book.bids or book.best_bid >= book.best_ask:
        return SweepFillResult(False, "INVALID_OR_ONE_SIDED_BOOK")
    budget = float(target_notional_usd)
    if budget < MIN_MARKETABLE_NOTIONAL_USD:
        return SweepFillResult(False, "BUDGET_BELOW_MIN_NOTIONAL")

    # Enforce 5-share minimum without round-up distortion
    min_lot_cost = MIN_ORDER_SHARES * book.best_ask
    if budget + 1e-9 < min_lot_cost:
        if not allow_min_lot_round_up:
            return SweepFillResult(False, f"MIN_LOT_EXCEEDS_KELLY_CLIP_{min_lot_cost:.2f}")
        budget = min_lot_cost

    rem_usd = budget
    gross_sh = 0.0
    spent = 0.0
    levels = 0
    for px, sz in book.asks:
        if px > max_price + 1e-9:
            break
        lvl_usd = px * sz
        if lvl_usd <= 1e-9:
            continue
        take_usd = min(rem_usd, lvl_usd)
        gross_sh += take_usd / px
        spent += take_usd
        rem_usd -= take_usd
        levels += 1
        if rem_usd <= 1e-6:
            break

    if gross_sh < MIN_ORDER_SHARES - 1e-9 or spent < MIN_MARKETABLE_NOTIONAL_USD - 1e-9:
        return SweepFillResult(False, "INSUFFICIENT_L2_DEPTH")

    vwap = spent / gross_sh
    slip_c = max(0.0, (vwap - book.best_ask) * 100.0)
    # Apply conservative Finland RTT stale-quote drift
    drift_px = min(0.999, vwap + max(0.0, latency_drift_cents) / 100.0)
    eff_px, fee_ps = compute_buy_effective_price(
        drift_px, fee_rate=fee_rate, fee_exponent=fee_exponent, is_maker=False, cost_stress_mult=1.0
    )
    # 1.5x cost stress: 1.5x fee + 1.5x latency drift + 0.5x extra half-spread
    extra_stress_px = min(
        0.999,
        vwap + 1.5 * (max(0.0, latency_drift_cents) / 100.0) + 0.25 * book.spread,
    )
    eff_px_15x, _ = compute_buy_effective_price(
        extra_stress_px, fee_rate=fee_rate, fee_exponent=fee_exponent, is_maker=False, cost_stress_mult=1.5
    )
    net_sh = spent / max(1e-6, eff_px)
    return SweepFillResult(
        filled=True,
        reason="OK",
        gross_shares=round(gross_sh, 4),
        net_shares=round(net_sh, 4),
        spent_usd=round(spent, 4),
        vwap_px=round(vwap, 5),
        eff_px=round(eff_px, 5),
        eff_px_15x_stress=round(eff_px_15x, 5),
        fee_usd=round(fee_ps * gross_sh, 5),
        levels_consumed=levels,
        slip_cents=round(slip_c, 3),
    )


def upk_fractional_kelly_notional(
    *,
    p_model: float,
    eff_price: float,
    nav_usd: float,
    kelly_fraction: float = 0.25,
    prob_uncertainty_se: float = 0.025,
    max_single_clip_pct: float = 0.05,
    factor_headroom_usd: Optional[float] = None,
) -> float:
    """
    Uncertainty-Penalized Fractional Kelly (UPK) for a binary contract paying `$1.00`:
      - Conservative LCB probability `p_eff = p_model - 0.5 * se`
      - Full Kelly `f* = (p_eff - c) / (1 - c)`
      - Clamped to `[0, max_single_clip_pct] * nav_usd` and `factor_headroom_usd`.
    """
    c = max(0.01, min(0.985, float(eff_price)))
    p_eff = max(0.0, min(0.995, float(p_model) - 0.5 * max(0.0, float(prob_uncertainty_se))))
    edge = p_eff - c
    if edge <= 0.0:
        return 0.0
    f_full = edge / max(1e-6, 1.0 - c)
    f_sized = min(float(max_single_clip_pct), float(kelly_fraction) * f_full)
    notional = max(0.0, float(nav_usd) * f_sized)
    if factor_headroom_usd is not None:
        notional = min(notional, max(0.0, float(factor_headroom_usd)))
    return round(notional, 2)


# ---------------------------------------------------------------------------
# Strategy 1 (Tier 1): S4A Disputed-Book Complete-Set Merge (Pure R0)
# ---------------------------------------------------------------------------

def _s4a_available_l2_net_shares(
    book: L2BookSnapshot,
    *,
    fee_rate: float,
    fee_exponent: float = 1.0,
    max_price: float = 0.985,
    latency_drift_cents: float = 0.15,
) -> float:
    """Computes total net shares available on `book.asks` up to `max_price` net of V2 share-haircut fees."""
    if book is None or not book.asks or not book.bids or float(book.best_bid) >= float(book.best_ask):
        return 0.0
    tot_net = 0.0
    for px_raw, sz_raw in book.asks:
        px = float(px_raw)
        sz = float(sz_raw)
        if px > max_price + 1e-9 or sz <= 0.0:
            continue
        px_d = min(0.999, px + max(0.0, latency_drift_cents) / 100.0)
        eff_raw, _ = compute_buy_effective_price(px, fee_rate=fee_rate, fee_exponent=fee_exponent)
        eff_px, _ = compute_buy_effective_price(px_d, fee_rate=fee_rate, fee_exponent=fee_exponent)
        net_per_gross = min(px / max(1e-6, eff_raw), px_d / max(1e-6, eff_px))
        tot_net += sz * net_per_gross
    return round(tot_net, 4)


def _s4a_sweep_exact_net_shares(
    book: L2BookSnapshot,
    target_net_shares: float,
    *,
    fee_rate: float,
    fee_exponent: float = 1.0,
    max_price: float = 0.985,
    min_leg_notional_usd: float = 1.02,
    latency_drift_cents: float = 0.15,
) -> Optional[Dict[str, float]]:
    """Sweeps live L2 asks for exact `target_net_shares` (`>= 5.0` sh, `>= $1.02` notional) with 1.0x & 1.5x stress."""
    if book is None or not book.asks or not book.bids or float(book.best_bid) >= float(book.best_ask):
        return None
    q_want = round(float(target_net_shares), 4)
    if q_want < MIN_ORDER_SHARES - 1e-9:
        return None
    rem_net = q_want
    gross_sh = 0.0
    raw_vwap_num = 0.0
    spent = 0.0
    spent_15x = 0.0
    spread = max(0.0, float(book.best_ask) - float(book.best_bid))
    for px_raw, sz_raw in book.asks:
        px = float(px_raw)
        sz = float(sz_raw)
        if px > max_price + 1e-9:
            break
        if sz <= 1e-9:
            continue
        px_d = min(0.999, px + max(0.0, latency_drift_cents) / 100.0)
        eff_raw_lvl, _ = compute_buy_effective_price(px, fee_rate=fee_rate, fee_exponent=fee_exponent)
        eff_lvl, _ = compute_buy_effective_price(px_d, fee_rate=fee_rate, fee_exponent=fee_exponent)
        px_15x = min(0.9995, px + 1.5 * (max(0.0, latency_drift_cents) / 100.0) + 0.25 * spread)
        eff_15x_lvl, _ = compute_buy_effective_price(
            px_15x, fee_rate=fee_rate, fee_exponent=fee_exponent, cost_stress_mult=1.5
        )
        net_per_gross = min(px / max(1e-6, eff_raw_lvl), px_d / max(1e-6, eff_lvl))
        avail_net = sz * net_per_gross
        take_net = min(rem_net, avail_net)
        take_gross = take_net / max(1e-6, net_per_gross)
        gross_sh += take_gross
        raw_vwap_num += take_gross * px
        spent += take_gross * px_d
        spent_15x += take_net * eff_15x_lvl
        rem_net -= take_net
        if rem_net <= 1e-6:
            break
    gross_sh_lot = math.ceil((gross_sh - 1e-9) * 100.0) / 100.0
    if rem_net > 1e-4 or gross_sh_lot < MIN_ORDER_SHARES - 1e-9:
        return None
    lot_scale = gross_sh_lot / max(1e-6, gross_sh)
    spent_adj = spent * lot_scale
    spent_15x_adj = spent_15x * lot_scale
    raw_notional_adj = raw_vwap_num * lot_scale
    req_notional = max(1.02, float(min_leg_notional_usd))
    if raw_notional_adj < req_notional - 1e-9 or spent_adj < req_notional - 1e-9:
        return None
    return {
        "net_shares": q_want,
        "gross_shares": round(gross_sh_lot, 4),
        "spent_usd": round(spent_adj, 5),
        "eff_px": round(spent_adj / q_want, 5),
        "eff_px_15x": round(spent_15x_adj / q_want, 5),
    }


def evaluate_s4a_disputed_complete_set_merge(
    *,
    market_id: str,
    question: str,
    uma_status: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    condition_id: str = "",
    neg_risk: Any = False,
    category: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    max_taker_combined_cost: float = 0.985,
    min_depth_mult: float = 2.0,
    min_leg_notional_usd: float = 1.02,
    execution_mode: str = "TAKER_INSTANT_MERGE",
    max_passive_combined_bid: float = 0.960,
    yes_condition_id: Optional[str] = None,
    no_condition_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    PCL-174 Hardened Pure-R0 Disputed-Book Same-Condition Binary CTF Instant-Merge (`$0.00` DVM outcome risk):
      - Strictly `neg_risk is False` (standard binary CTF `mergePositions` ONLY; NegRisk rejected).
      - Strictly non-empty `condition_id` with same-condition `YES` & `NO` token pair.
      - Permanent `D-001` `FROZEN_KMIA_MARKET_IDS` (`6707502`, `6707503` & `KMIA`/Miami weather) exclusion.
      - `uma_status == "disputed"` and **`TAKER_INSTANT_MERGE` mode ONLY** (`0.0` single-leg maker risk).
      - Enforces `c_net <= 0.985`, `1.5x` stressed cost `< 0.9985`, `>= 2.0x` L2 ask depth on BOTH
        `YES` and `NO`, `>= 5.0` equal net shares, and per-leg notional `>= $1.02`.
    """
    del max_passive_combined_bid  # Resting maker / passive catch modes permanently disabled on disputed books (D-001)
    if neg_risk is not False:
        return None
    if str(execution_mode or "TAKER_INSTANT_MERGE").strip().upper() != "TAKER_INSTANT_MERGE":
        return None
    mid_s = str(market_id or "").strip()
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS:
        return None
    cid = str(condition_id or "").strip()
    if not cid:
        return None
    if yes_condition_id is not None and str(yes_condition_id).strip() != cid:
        return None
    if no_condition_id is not None and str(no_condition_id).strip() != cid:
        return None
    if str(uma_status or "").strip().lower() != "disputed":
        return None
    ql = str(question or "").lower()
    if "kmia" in ql or ("miami" in ql and ("temperature" in ql or "temp" in ql or "weather" in ql)):
        return None
    if (
        yes_book is None
        or no_book is None
        or not yes_book.asks
        or not no_book.asks
        or not yes_book.bids
        or not no_book.bids
    ):
        return None
    y_tok = str(yes_book.token_id or "").strip()
    n_tok = str(no_book.token_id or "").strip()
    if not y_tok or not n_tok or y_tok == n_tok:
        return None
    if float(yes_book.best_bid) >= float(yes_book.best_ask) or float(no_book.best_bid) >= float(no_book.best_ask):
        return None

    ft_raw = str(fee_type or "").strip().lower()
    eff_fee_type = fee_type if (fees_enabled is False or ft_raw != "none") else ""
    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=eff_fee_type, category=category
    )
    c_cap = min(0.985, float(max_taker_combined_cost))
    req_depth_mult = max(2.0, float(min_depth_mult))
    req_leg_notional = max(1.02, float(min_leg_notional_usd))

    ba_y = float(yes_book.best_ask)
    ba_n = float(no_book.best_ask)
    if ba_y <= 0.0 or ba_n <= 0.0 or (ba_y + ba_n) > c_cap + 0.002:
        return None

    y_max_px = min(0.985, ba_y + 0.02)
    n_max_px = min(0.985, ba_n + 0.02)
    avail_y = _s4a_available_l2_net_shares(yes_book, fee_rate=rate, fee_exponent=exp, max_price=y_max_px)
    avail_n = _s4a_available_l2_net_shares(no_book, fee_rate=rate, fee_exponent=exp, max_price=n_max_px)

    q_min = max(
        MIN_ORDER_SHARES,
        math.ceil((req_leg_notional / max(0.001, min(ba_y, ba_n))) * 100.0) / 100.0,
    )
    q_cap_depth = math.floor((min(avail_y, avail_n) / req_depth_mult) * 100.0) / 100.0
    budget = max(0.0, float(nav_usd) * 0.15)
    if budget < 2.0 * req_leg_notional:
        return None
    q_cap_budget = math.floor((budget / max(0.10, ba_y + ba_n)) * 100.0) / 100.0
    q_try = round(min(q_cap_depth, q_cap_budget), 2)
    if q_try < q_min - 1e-9:
        return None

    sw_y = _s4a_sweep_exact_net_shares(
        yes_book, q_try, fee_rate=rate, fee_exponent=exp, max_price=y_max_px, min_leg_notional_usd=req_leg_notional
    )
    sw_n = _s4a_sweep_exact_net_shares(
        no_book, q_try, fee_rate=rate, fee_exponent=exp, max_price=n_max_px, min_leg_notional_usd=req_leg_notional
    )
    if sw_y is not None and sw_n is not None and (sw_y["spent_usd"] + sw_n["spent_usd"]) > budget + 1e-6:
        tot_raw = sw_y["spent_usd"] + sw_n["spent_usd"]
        q_try = math.floor((q_try * (budget / tot_raw) * 0.998) * 100.0) / 100.0
        if q_try < q_min - 1e-9:
            return None
        sw_y = _s4a_sweep_exact_net_shares(
            yes_book, q_try, fee_rate=rate, fee_exponent=exp, max_price=y_max_px, min_leg_notional_usd=req_leg_notional
        )
        sw_n = _s4a_sweep_exact_net_shares(
            no_book, q_try, fee_rate=rate, fee_exponent=exp, max_price=n_max_px, min_leg_notional_usd=req_leg_notional
        )
    if sw_y is None or sw_n is None:
        return None

    if avail_y < req_depth_mult * q_try - 1e-6 or avail_n < req_depth_mult * q_try - 1e-6:
        return None
    if sw_y["spent_usd"] < req_leg_notional - 1e-9 or sw_n["spent_usd"] < req_leg_notional - 1e-9:
        return None

    comb_taker = sw_y["eff_px"] + sw_n["eff_px"]
    comb_taker_15x = sw_y["eff_px_15x"] + sw_n["eff_px_15x"]
    tot_spent = round(sw_y["spent_usd"] + sw_n["spent_usd"], 4)
    if comb_taker > c_cap + 1e-9 or comb_taker_15x >= 0.9985 or tot_spent > budget + 1e-6:
        return None

    edge_ps = 1.0 - comb_taker
    edge_ps_15x = 1.0 - comb_taker_15x
    return {
        "track": "S4A_DISPUTED_COMPLETE_SET_MERGE",
        "mode": "TAKER_INSTANT_MERGE",
        "execution_mode": "TAKER_INSTANT_MERGE",
        "market_id": mid_s,
        "condition_id": cid,
        "neg_risk": False,
        "uma_status": "disputed",
        "yes_token_id": y_tok,
        "no_token_id": n_tok,
        "cluster_id": f"S4A:{mid_s}",
        "question": str(question or "")[:100],
        "fee_type": ft,
        "shares": round(q_try, 4),
        "yes_gross_shares": sw_y["gross_shares"],
        "no_gross_shares": sw_n["gross_shares"],
        "yes_spent_usd": round(sw_y["spent_usd"], 4),
        "no_spent_usd": round(sw_n["spent_usd"], 4),
        "yes_depth_mult": round(avail_y / q_try, 3),
        "no_depth_mult": round(avail_n / q_try, 3),
        "combined_cost": round(comb_taker, 5),
        "combined_cost_15x": round(comb_taker_15x, 5),
        "notional_usd": tot_spent,
        "realized_pnl_usd": round(q_try * edge_ps, 4),
        "realized_pnl_15x_usd": round(q_try * edge_ps_15x, 4),
        "edge_bps": round(edge_ps * 10000.0, 1),
        "edge_15x_bps": round(edge_ps_15x * 10000.0, 1),
    }


evaluate_s4a_disputed_merge = evaluate_s4a_disputed_complete_set_merge


# ---------------------------------------------------------------------------
# Strategy 2 (Tier 1): S3 Externally-Anchored IPO Bootstrap (`0–6h`)
# ---------------------------------------------------------------------------

def evaluate_s3_anchored_ipo(
    *,
    market_id: str,
    question: str,
    created_ts: float,
    now_ts: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    daily_reward_pool_usd: float,
    anchor_fair_prob: Optional[float],
    anchor_source: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
) -> Optional[Dict[str, Any]]:
    """
    Strictly externally-anchored, non-barrier fresh market (`0–6h`) Q-score + wide-spread bootstrapper.
    Rejects touch-barrier templates (avoiding `m.startDate` traps) and requires accrued daily payout
    estimate `>= $1.25` to clear Polymarket's `$1.00/mkt/day` payout cliff.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if created_ts <= 0.0:
        return None
    age_h = (now_ts - created_ts) / 3600.0
    if age_h < 0.0 or age_h > 6.0:
        return None
    ql = question.lower()
    if any(kw in ql for kw in _BARRIER_KEYWORDS):
        return None
    if anchor_fair_prob is None or not (0.15 <= anchor_fair_prob <= 0.85):
        return None
    if daily_reward_pool_usd < 15.0:
        return None
    if not yes_book.bids or not yes_book.asks:
        return None
    if yes_book.spread < 0.03:
        return None

    # Estimate competing depth within 4c of midpoint (`Q_others` proxy)
    mid = anchor_fair_prob
    comp_y = sum(sz for px, sz in yes_book.bids if abs(px - mid) <= 0.04)
    comp_n = sum(sz for px, sz in no_book.bids if abs(px - (1.0 - mid)) <= 0.04)
    q_others = max(10.0, 0.5 * (comp_y + comp_n))
    if q_others > 400.0:  # Already crowded
        return None

    slot_usd = min(nav_usd * 0.08, 80.0)
    our_sh = slot_usd / max(0.15, min(0.85, mid))
    if our_sh < MIN_ORDER_SHARES:
        return None
    share_of_pool = our_sh / (our_sh + q_others)
    est_daily_gross = daily_reward_pool_usd * share_of_pool * 0.54  # Empirical live calibration
    if est_daily_gross < 1.25:  # Must clear $1.00/mkt/day cliff with margin
        return None

    bid_y, _ = snap_price_to_tick(max(0.02, mid - 0.03), "BUY")
    bid_n, _ = snap_price_to_tick(max(0.02, (1.0 - mid) - 0.03), "BUY")
    if bid_y + bid_n > 0.97:
        return None

    return {
        "track": "S3_IPO_ANCHORED_FIRST_PRICER",
        "market_id": str(market_id),
        "cluster_id": f"S3:{market_id}",
        "question": question[:100],
        "age_hours": round(age_h, 2),
        "anchor_fair_prob": round(anchor_fair_prob, 4),
        "anchor_source": anchor_source,
        "daily_pool_usd": round(daily_reward_pool_usd, 2),
        "q_others_shares": round(q_others, 1),
        "est_calib_daily_usd": round(est_daily_gross, 3),
        "quote_yes_bid": bid_y,
        "quote_no_bid": bid_n,
        "slot_usd": round(slot_usd, 2),
        "book_spread": round(yes_book.spread, 4),
    }


# ---------------------------------------------------------------------------
# Strategy 3 (Tier 2B): Sharp Sportsbook Anchor (`PREGAME_MAKER` + `PAUSE_HOLD`)
# ---------------------------------------------------------------------------

def american_odds_to_implied_prob(american: float) -> Optional[float]:
    o = sf(american, 0.0)
    if o == 0.0:
        return None
    if o > 0.0:
        return 100.0 / (o + 100.0)
    return abs(o) / (abs(o) + 100.0)


def devig_two_way_power(p_home_raw: float, p_away_raw: float) -> Optional[Tuple[float, float]]:
    """
    Power / multiplicative de-vigging of two-way sportsbook implied probabilities.
    Rejects excessive vig (`overround > 1.12` or `< 0.98`).
    """
    if not (0.01 < p_home_raw < 0.99 and 0.01 < p_away_raw < 0.99):
        return None
    ov = p_home_raw + p_away_raw
    if ov < 0.98 or ov > 1.12:
        return None
    # Solve p_h^k + p_a^k = 1 via binary search (Power method handles favorite-longshot vig properly)
    lo, hi = 0.5, 4.0
    for _ in range(32):
        mid = 0.5 * (lo + hi)
        s = (p_home_raw ** mid) + (p_away_raw ** mid)
        if s > 1.0:
            lo = mid
        else:
            hi = mid
    k = 0.5 * (lo + hi)
    ph = p_home_raw ** k
    pa = p_away_raw ** k
    tot = ph + pa
    return round(ph / tot, 5), round(pa / tot, 5)


def devig_multi_way_power(raw_probs: Sequence[float]) -> Optional[Tuple[float, ...]]:
    """
    Power de-vigging for N-way books (e.g. soccer `home / draw / away` 1X2 moneylines).
    Same overround acceptance band as the two-way method (`0.98 <= sum <= 1.12`) so the
    vig gate is never loosened when 3-way leagues are added to coverage.
    """
    ps = [sf(p, -1.0) for p in raw_probs]
    if len(ps) < 2 or any(not (0.01 < p < 0.99) for p in ps):
        return None
    ov = sum(ps)
    if ov < 0.98 or ov > 1.12:
        return None
    lo, hi = 0.5, 4.0
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        s = sum(p ** mid for p in ps)
        if s > 1.0:
            lo = mid
        else:
            hi = mid
    k = 0.5 * (lo + hi)
    adj = [p ** k for p in ps]
    tot = sum(adj)
    if tot <= 0.0:
        return None
    return tuple(round(a / tot, 5) for a in adj)


def evaluate_t2b_sports_sharp_anchor(
    *,
    market_id: str,
    event_id: str,
    question: str,
    team_name: str,
    p_sharp: float,
    game_state: str,  # "PREGAME" ONLY (PAUSE & LIVE permanently blocked per PCL-051!)
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_taker_edge: float = 0.025,
    min_maker_edge: float = 0.018,
    max_edge_sanity: float = 0.10,
    allow_taker: bool = True,
) -> Optional[Dict[str, Any]]:
    """
    Evaluates Sharp Sportsbook Anchor on Moneyline markets:
      - PCL-051 HARDENING: Strictly `game_state == "PREGAME"` ONLY! Both `"LIVE"` AND `"PAUSE"`
        (halftime/intermission) are permanently blocked because ESPN `comp["odds"][0]` displays
        the STALE PRE-GAME CLOSING LINE during halftime (caused -$50.00 Coventry loss!).
      - Enforces `max_edge_sanity = 0.10` (`<= 10c` max model edge) so sudden pre-tipoff star
        injury/scratch news on Polymarket cannot bait a stale ESPN line.
      - Checks both YES (team win) and NO (opponent win) for `HOLD_TO_SETTLEMENT` taker edge `>= +2.5c`
        net of V3 fees (when `allow_taker=True`) OR pre-game `0%`-fee passive maker limit quote
        (`allow_taker=False` enforced in live shadow tournament per PCL-157).
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if game_state != "PREGAME":
        return None
    if volume_usd < 5000.0:
        return None
    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="sports"
    )

    best_cand: Optional[Dict[str, Any]] = None
    for side, p_true, bk in (("YES", p_sharp, yes_book), ("NO", 1.0 - p_sharp, no_book)):
        if not bk.asks or not bk.bids or bk.l1_ask_usd() < 30.0:
            continue
        if abs(p_true - bk.midpoint) > (max_edge_sanity + 0.02):
            continue
        taker_matched = False
        if allow_taker:
            eff_ask, _ = compute_buy_effective_price(
                bk.best_ask + 0.0015, fee_rate=rate, fee_exponent=exp, is_maker=False
            )
            taker_edge = p_true - eff_ask
            if min_taker_edge <= taker_edge <= max_edge_sanity and 0.12 <= bk.best_ask <= 0.88:
                notional = upk_fractional_kelly_notional(
                    p_model=p_true,
                    eff_price=eff_ask,
                    nav_usd=nav_usd,
                    kelly_fraction=0.25,
                    prob_uncertainty_se=0.015,
                    max_single_clip_pct=0.05,
                    factor_headroom_usd=factor_headroom_usd,
                )
                fill = simulate_l2_buy_sweep(
                    bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.92, p_true - 0.015)
                )
                if fill.filled and min_taker_edge <= (p_true - fill.eff_px) <= max_edge_sanity:
                    taker_matched = True
                    cand = {
                        "track": "T2B_SPORTS_SHARP_ANCHOR",
                        "execution_mode": f"{game_state}_HOLD_TAKER",
                        "market_id": str(market_id),
                        "cluster_id": f"SPORT:{event_id}",
                        "factor_key": f"SPORT:{event_id}",
                        "question": question[:100],
                        "team": team_name,
                        "side": side,
                        "p_model": round(p_true, 5),
                        "p_yes_fair": round(p_sharp, 5),
                        "fee_type": ft,
                        "entry_px": fill.eff_px,
                        "entry_px_15x": fill.eff_px_15x_stress,
                        "shares": fill.net_shares,
                        "notional_usd": fill.spent_usd,
                        "edge_bps": round((p_true - fill.eff_px) * 10000.0, 1),
                        "edge_15x_bps": round((p_true - fill.eff_px_15x_stress) * 10000.0, 1),
                        "obi": round(bk.top_k_obi(), 3),
                    }
                    if best_cand is None or cand["edge_bps"] > best_cand["edge_bps"]:
                        best_cand = cand
        if not taker_matched and game_state == "PREGAME":
            # Pre-game 0%-fee passive maker limit shadow quote (`p_true - min_maker_edge`, non-crossing, <= 0.88 cap!)
            lim_raw = min(bk.best_ask - canonical_tick_size(bk.best_ask), p_true - min_maker_edge)
            if max(0.12, bk.best_bid) <= lim_raw <= 0.88:
                lim_px, _ = snap_price_to_tick(lim_raw, "BUY")
                if 0.12 <= lim_px <= 0.88 and lim_px < bk.best_ask and min_maker_edge <= (p_true - lim_px) <= max_edge_sanity:
                    notional = upk_fractional_kelly_notional(
                        p_model=p_true,
                        eff_price=lim_px,
                        nav_usd=nav_usd,
                        kelly_fraction=0.25,
                        prob_uncertainty_se=0.015,
                        max_single_clip_pct=0.05,
                        factor_headroom_usd=factor_headroom_usd,
                    )
                    if notional >= MIN_ORDER_SHARES * lim_px:
                        queue_ahead = sum(sz for px, sz in bk.bids if px >= lim_px - 1e-9)
                        eff_15x = round(min(0.99, lim_px + 0.005), 5)
                        cand = {
                            "track": "T2B_SPORTS_SHARP_ANCHOR",
                            "execution_mode": "PREGAME_PASSIVE_MAKER",
                            "market_id": str(market_id),
                            "cluster_id": f"SPORT:{event_id}",
                            "factor_key": f"SPORT:{event_id}",
                            "question": question[:100],
                            "team": team_name,
                            "side": side,
                            "p_model": round(p_true, 5),
                            "p_yes_fair": round(p_sharp, 5),
                            "fee_type": "zero_fee_maker" if not allow_taker else ft,
                            "limit_px": lim_px,
                            "entry_px": lim_px,
                            "entry_px_15x": eff_15x,
                            "shares": round(notional / lim_px, 4),
                            "notional_usd": round(notional, 2),
                            "queue_ahead_shares": round(queue_ahead, 2),
                            "edge_bps": round((p_true - lim_px) * 10000.0, 1),
                            "edge_15x_bps": round((p_true - eff_15x) * 10000.0, 1),
                            "quote_ttl_sec": 600.0,
                            "cancel_on_mid_drop": 0.020,
                            "early_recycle_bid_px": 0.990,
                            "obi": round(bk.top_k_obi(), 3),
                        }
                        if best_cand is None or (not allow_taker and cand["edge_bps"] > best_cand["edge_bps"]):
                            best_cand = cand
    return best_cand


def evaluate_t15c_isolated_nhl_sharp_maker(
    *,
    league: str,
    market_id: str,
    event_id: str,
    question: str,
    team_name: str,
    p_sharp: float,
    game_state: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    tte_hours: Optional[float] = None,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.018,
    max_edge_sanity: float = 0.10,
) -> Optional[Dict[str, Any]]:
    """
    PCL-161 (`COLAB_SHADOW_DISCOVERY_V2`): Isolated NHL-Only `0%`-Fee Pre-Game Passive Maker.

    Discovered by Notebook 06 v2 Real-L2 Telemetry Sub-Niche Miner inside `T2B_SPORTS_SHARP_ANCHOR`
    (`5` NHL maker clusters: `4W/1L`, `80%` WR, `+$20.82` `1.5x`, `PF=3.38`, `LBO=+$12.24`,
    `+1,529 bps` CLV, `0%` crypto correlation) buried inside losing non-NHL parent trades.

    Hard Glass-Box & `POL-27`/`POL-28` Invariants:
      - Strictly `league == "NHL"` and `game_state == "PREGAME"` (zero live/halftime staleness).
      - Strictly `0%`-fee `PREGAME_PASSIVE_MAKER` (`allow_taker=False` hard-enforced).
      - Strictly short-TTE (`0.0 < tte_hours <= 48.0` when `tte_hours` is provided).
      - Strictly isolated factor key (`NHL:{event_id}`) & shadow-only until `>= 20` live OOS clusters.
    """
    if str(league or "").strip().upper() != "NHL":
        return None
    if tte_hours is not None and not (0.0 < float(tte_hours) <= 48.0):
        return None
    cand = evaluate_t2b_sports_sharp_anchor(
        market_id=market_id,
        event_id=event_id,
        question=question,
        team_name=team_name,
        p_sharp=p_sharp,
        game_state=game_state,
        yes_book=yes_book,
        no_book=no_book,
        volume_usd=volume_usd,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        max_edge_sanity=max_edge_sanity,
        allow_taker=False,
    )
    if cand is None or str(cand.get("execution_mode") or "") != "PREGAME_PASSIVE_MAKER":
        return None
    out = dict(cand)
    out["track"] = "T15C_ISOLATED_NHL_SHARP_MAKER"
    out["cluster_id"] = f"NHL:{event_id}"
    out["factor_key"] = f"NHL:{event_id}"
    out["fee_type"] = "zero_fee_maker"
    out["league"] = "NHL"
    return out


# ---------------------------------------------------------------------------
# Strategy 4 (Tier 2C): Deribit IV `>= 88c` Crypto NO + `0%`-Fee Deadline Ladders
# ---------------------------------------------------------------------------

def lognormal_barrier_hit_prob(
    *,
    spot: float,
    strike: float,
    iv_annual: float,
    tte_days: float,
    direction: str = "UP",  # "UP" (hit high) or "DOWN" (hit low)
    is_expiry_digital: bool = False,
    vol_safety_mult: float = 1.08,
) -> float:
    """
    Black-Scholes digital expiry or driftless reflection-principle one-touch probability
    using Deribit live implied volatility (scaled by `vol_safety_mult` to buffer jump tails).
    """
    if spot <= 0.0 or strike <= 0.0 or iv_annual <= 0.01 or tte_days <= 0.0:
        return 0.5
    t_yr = max(1e-5, tte_days / 365.0)
    sigma = max(0.05, iv_annual * vol_safety_mult)
    sig_rt = sigma * math.sqrt(t_yr)
    if direction.upper() == "UP":
        if spot >= strike:
            return 1.0 if not is_expiry_digital else norm_cdf((math.log(spot / strike) - 0.5 * sigma * sigma * t_yr) / sig_rt)
        d2 = (math.log(spot / strike) - 0.5 * sigma * sigma * t_yr) / sig_rt
        if is_expiry_digital:
            return max(0.0, min(1.0, norm_cdf(d2)))
        # Reflection principle upper-barrier first-passage probability (zero drift conservative)
        z = math.log(strike / spot) / sig_rt
        return max(0.0, min(1.0, 2.0 * (1.0 - norm_cdf(z))))
    else:
        if spot <= strike:
            return 1.0 if not is_expiry_digital else norm_cdf((math.log(strike / spot) + 0.5 * sigma * sigma * t_yr) / sig_rt)
        d2 = (math.log(strike / spot) + 0.5 * sigma * sigma * t_yr) / sig_rt
        if is_expiry_digital:
            return max(0.0, min(1.0, norm_cdf(d2)))
        z = math.log(spot / strike) / sig_rt
        return max(0.0, min(1.0, 2.0 * (1.0 - norm_cdf(z))))


def lognormal_range_expiry_prob(
    *,
    spot: float,
    strike_lo: float,
    strike_hi: float,
    iv_annual: float,
    tte_days: float,
    vol_safety_mult: float = 1.08,
) -> float:
    """
    Conservative (for `BUY NO`) expiry probability that `strike_lo < S_T < strike_hi`.
    Evaluated at BOTH `sigma * mult` and `sigma / mult` and the LARGER YES-probability is returned,
    so the implied NO probability is never overstated whether the bucket brackets spot or sits in a tail.
    """
    if spot <= 0.0 or strike_lo <= 0.0 or strike_hi <= strike_lo or iv_annual <= 0.01 or tte_days <= 0.0:
        return 1.0
    t_yr = max(1e-5, tte_days / 365.0)
    best = 0.0
    for mult in (vol_safety_mult, 1.0 / max(1e-6, vol_safety_mult)):
        sigma = max(0.05, iv_annual * mult)
        sig_rt = sigma * math.sqrt(t_yr)
        d2_lo = (math.log(spot / strike_lo) - 0.5 * sigma * sigma * t_yr) / sig_rt
        d2_hi = (math.log(spot / strike_hi) - 0.5 * sigma * sigma * t_yr) / sig_rt
        best = max(best, norm_cdf(d2_lo) - norm_cdf(d2_hi))
    return max(0.0, min(1.0, best))


def evaluate_t2c_deribit_iv_crypto_no(
    *,
    market_id: str,
    asset: str,
    question: str,
    spot: float,
    strike: float,
    iv_annual: float,
    tte_days: float,
    direction: str,
    is_expiry_digital: bool,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_no_ask: float = 0.88,
    min_edge: float = 0.020,
    strike_hi: Optional[float] = None,
    expiry_date_tag: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Strictly `>= $0.88` `BUY NO` on `1d–14d` crypto strikes/barriers so canonical linear
    `crypto_fees_v2` (`720bps, exp=1.0`) stays `< 95 bps` of stake!
    `strike_hi` (optional) switches to a bucket (`between $lo and $hi`) expiry model priced
    conservatively via `lognormal_range_expiry_prob`.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if not (0.5 <= tte_days <= 14.0):
        return None
    if not no_book.asks or not no_book.bids:
        return None

    if strike_hi is not None and strike_hi > strike:
        p_yes = lognormal_range_expiry_prob(
            spot=spot, strike_lo=strike, strike_hi=float(strike_hi), iv_annual=iv_annual, tte_days=tte_days,
        )
    else:
        p_yes = lognormal_barrier_hit_prob(
            spot=spot,
            strike=strike,
            iv_annual=iv_annual,
            tte_days=tte_days,
            direction=direction,
            is_expiry_digital=is_expiry_digital,
        )
    p_no = 1.0 - p_yes
    _exp_tag = str(expiry_date_tag or "").strip()[:10] or f"T{max(1, int(round(tte_days)))}D"
    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="crypto"
    )
    if volume_usd >= 5000.0 and min_no_ask <= no_book.best_ask <= 0.965:
        eff_ask, _ = compute_buy_effective_price(no_book.best_ask + 0.0015, fee_rate=rate, fee_exponent=exp)
        if (p_no - eff_ask) >= min_edge:
            notional = upk_fractional_kelly_notional(
                p_model=p_no,
                eff_price=eff_ask,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.012,
                max_single_clip_pct=0.05,
                factor_headroom_usd=factor_headroom_usd,
            )
            fill = simulate_l2_buy_sweep(
                no_book, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.97, p_no - 0.01)
            )
            if fill.filled and (p_no - fill.eff_px) >= min_edge:
                return {
                    "track": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                    "sub_engine": "DERIBIT_IV_CRYPTO_NO_GE88C",
                    "execution_mode": "TAKER",
                    "market_id": str(market_id),
                    "cluster_id": f"CRYPTO_IV:{asset.upper()}:{_exp_tag}",
                    "factor_key": f"CRYPTO:{asset.upper()}",
                    "question": question[:100],
                    "side": "NO",
                    "p_model": round(p_no, 5),
                    "iv_annual": round(iv_annual, 4),
                    "spot": round(spot, 4 if spot < 10.0 else 2),
                    "strike": round(strike, 4 if strike < 10.0 else 2),
                    "strike_hi": (
                        round(float(strike_hi), 4 if float(strike_hi) < 10.0 else 2)
                        if strike_hi is not None
                        else None
                    ),
                    "tte_days": round(tte_days, 2),
                    "fee_type": ft,
                    "entry_px": fill.eff_px,
                    "entry_px_15x": fill.eff_px_15x_stress,
                    "shares": fill.net_shares,
                    "notional_usd": fill.spent_usd,
                    "edge_bps": round((p_no - fill.eff_px) * 10000.0, 1),
                    "edge_15x_bps": round((p_no - fill.eff_px_15x_stress) * 10000.0, 1),
                    "obi": round(no_book.top_k_obi(), 3),
                }

    # PCL-160 (`POL-27` / `POL-28`): `0%`-fee `POST_ONLY_MAKER` fallback matching `T4C` (`PCL-070`)
    # so `crypto_fees_v2` taker drag, thin asks `> 0.965`, or `$2k-$5k` early-listed daily depth
    # no longer block high-conviction (`>= +200 bps`) `>= $0.88` NO entries.
    if volume_usd < 2000.0 or no_book.spread > 0.05 or no_book.best_bid > 0.965:
        return None
    tk = canonical_tick_size(no_book.best_bid)
    cand_px = no_book.best_bid + tk if (no_book.best_ask - no_book.best_bid) >= (2.0 * tk - 1e-9) else no_book.best_bid
    maker_min_edge = float(min_edge)
    lim_px, _ = snap_price_to_tick(
        min(0.965, no_book.best_ask - tk, p_no - maker_min_edge, cand_px),
        "BUY",
        tk,
    )
    if lim_px < min_no_ask - 1e-9 or lim_px < no_book.best_bid - 1e-9 or lim_px >= no_book.best_ask - 1e-9:
        return None
    edge_m = p_no - lim_px
    if edge_m < maker_min_edge:
        return None
    notional_m = upk_fractional_kelly_notional(
        p_model=p_no,
        eff_price=lim_px,
        nav_usd=nav_usd,
        kelly_fraction=0.25,
        prob_uncertainty_se=0.012,
        max_single_clip_pct=0.05,
        factor_headroom_usd=factor_headroom_usd,
    )
    sh_m = round(notional_m / lim_px, 4)
    if sh_m < MIN_ORDER_SHARES:
        return None
    eff_15x_m = round(min(0.985, lim_px + 0.005), 5)
    return {
        "track": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
        "sub_engine": "DERIBIT_IV_CRYPTO_NO_GE88C_MAKER",
        "execution_mode": "POST_ONLY_MAKER",
        "market_id": str(market_id),
        "cluster_id": f"CRYPTO_IV:{asset.upper()}:{_exp_tag}",
        "factor_key": f"CRYPTO:{asset.upper()}",
        "question": question[:100],
        "side": "NO",
        "p_model": round(p_no, 5),
        "iv_annual": round(iv_annual, 4),
        "spot": round(spot, 4 if spot < 10.0 else 2),
        "strike": round(strike, 4 if strike < 10.0 else 2),
        "strike_hi": (
            round(float(strike_hi), 4 if float(strike_hi) < 10.0 else 2)
            if strike_hi is not None
            else None
        ),
        "tte_days": round(tte_days, 2),
        "fee_type": "zero_fee_maker",
        "limit_px": lim_px,
        "entry_px": lim_px,
        "entry_px_15x": eff_15x_m,
        "shares": sh_m,
        "notional_usd": round(sh_m * lim_px, 4),
        "edge_bps": round(edge_m * 10000.0, 1),
        "edge_15x_bps": round((p_no - eff_15x_m) * 10000.0, 1),
        "quote_ttl_sec": 300.0,
        "cancel_on_mid_drop": 0.020,
        "obi": round(no_book.top_k_obi(), 3),
    }


def evaluate_t2c_zero_fee_deadline_ladder_rv(
    *,
    ladder_key: str,
    rungs: Sequence[Dict[str, Any]],  # [{"market_id", "question", "tte_days", "yes_book", "no_book", "volume_usd"}]
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.035,
    max_tte_days: float = 30.0,
    max_edge_sanity: float = 0.18,
) -> Optional[Dict[str, Any]]:
    """
    Constant-hazard term-structure smoothness RV on `0%`-fee deadline ladders ($T_1 < T_2 < T_3$).
    Given endpoints $P(T_1)$ and $P(T_3)$, smooth hazard-interpolated survival predicts:
      `1 - P_hat(T_2) = (1 - P(T_1))^(1 - w) * (1 - P(T_3))^w`, `w = (T_2 - T_1)/(T_3 - T_1)`.
    Triggers single-leg `0%`-fee `HOLD_TO_SETTLEMENT` whenever an interior rung (`t2 <= max_tte_days`)
    deviates `[min_edge, max_edge_sanity]` (rejecting >18c step-jump cliffs like statutory elections).
    """
    valid = [
        r for r in rungs
        if str(r.get("market_id")) not in FROZEN_KMIA_MARKET_IDS
        and sf(r.get("tte_days")) > 0.5
        and sf(r.get("volume_usd")) >= 5000.0
        and isinstance(r.get("yes_book"), L2BookSnapshot)
        and isinstance(r.get("no_book"), L2BookSnapshot)
        and r["yes_book"].bids and r["yes_book"].asks
        and r["yes_book"].spread <= 0.04
    ]
    if len(valid) < 3:
        return None
    valid.sort(key=lambda x: sf(x["tte_days"]))
    best_cand: Optional[Dict[str, Any]] = None

    for i in range(1, len(valid) - 1):
        r1, r2, r3 = valid[i - 1], valid[i], valid[i + 1]
        t1, t2, t3 = sf(r1["tte_days"]), sf(r2["tte_days"]), sf(r3["tte_days"])
        if t3 - t1 < 3.0 or t2 <= t1 + 0.5 or t3 <= t2 + 0.5:
            continue
        if max_tte_days > 0.0 and t2 > max_tte_days:
            continue
        p1 = max(0.01, min(0.99, r1["yes_book"].midpoint))
        p3 = max(0.01, min(0.99, r3["yes_book"].midpoint))
        if p3 < p1 - 0.01:
            continue
        w = (t2 - t1) / (t3 - t1)
        surv2 = ((1.0 - p1) ** (1.0 - w)) * ((1.0 - p3) ** w)
        p2_hat = max(0.01, min(0.99, 1.0 - surv2))

        for side, p_true, bk in (("YES", p2_hat, r2["yes_book"]), ("NO", 1.0 - p2_hat, r2["no_book"])):
            edge = p_true - (bk.best_ask + 0.0015)
            if edge < min_edge or edge > max_edge_sanity or not (0.10 <= bk.best_ask <= 0.90):
                continue
            notional = upk_fractional_kelly_notional(
                p_model=p_true,
                eff_price=bk.best_ask,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.025,
                max_single_clip_pct=0.04,
                factor_headroom_usd=factor_headroom_usd,
            )
            fill = simulate_l2_buy_sweep(bk, notional, fee_rate=0.0, fee_exponent=1.0, max_price=p_true - 0.02)
            if fill.filled and (p_true - fill.eff_px) >= min_edge:
                cand = {
                    "track": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                    "sub_engine": "ZERO_FEE_DEADLINE_LADDER_RV",
                    "market_id": str(r2["market_id"]),
                    "cluster_id": f"LADDER:{ladder_key}",
                    "factor_key": f"LADDER:{ladder_key}",
                    "question": str(r2.get("question", ""))[:100],
                    "side": side,
                    "p_model": round(p_true, 5),
                    "tte_days": round(t2, 2),
                    "fee_type": "zero_fee",
                    "entry_px": fill.eff_px,
                    "entry_px_15x": fill.eff_px_15x_stress,
                    "shares": fill.net_shares,
                    "notional_usd": fill.spent_usd,
                    "edge_bps": round((p_true - fill.eff_px) * 10000.0, 1),
                    "edge_15x_bps": round((p_true - fill.eff_px_15x_stress) * 10000.0, 1),
                    "obi": round(bk.top_k_obi(), 3),
                }
                if best_cand is None or cand["edge_bps"] > best_cand["edge_bps"]:
                    best_cand = cand
    return best_cand


# ---------------------------------------------------------------------------
# Strategy 5 (Tier 2D): Mentions / XTracker Overdispersed Hawkes Count Pacing
# ---------------------------------------------------------------------------

def negbin_bucket_prob(
    *,
    current_count: int,
    expected_remaining: float,
    low_inclusive: int,
    high_inclusive: Optional[int],
    overdispersion_k: float = 2.5,
) -> float:
    """
    Overdispersed Negative-Binomial remaining-count probability for bursty Hawkes/tweet counts.
    `Var(R) = mu * overdispersion_k` (default `2.5x` Poisson variance to capture burst clustering).
    Uses exact NegBin PMF for small `mu` and Gamma/Normal continuity approximation for large `mu`.
    """
    if high_inclusive is not None and current_count > high_inclusive:
        return 0.0
    if expected_remaining <= 1e-6:
        in_rng = current_count >= low_inclusive and (high_inclusive is None or current_count <= high_inclusive)
        return 1.0 if in_rng else 0.0

    rem_lo = max(0, low_inclusive - current_count)
    rem_hi = None if high_inclusive is None else max(-1, high_inclusive - current_count)
    if rem_hi is not None and rem_hi < 0:
        return 0.0

    mu = max(1e-6, float(expected_remaining))
    var = mu * max(1.05, float(overdispersion_k))
    sigma = math.sqrt(var)
    # Normal-continuity approx is accurate within <0.4pp for mu >= 25 (typical Elon weekly remaining counts)
    if mu >= 25.0:
        p_lo = 0.0 if rem_lo <= 0 else norm_cdf((rem_lo - 0.5 - mu) / sigma)
        p_hi = 1.0 if rem_hi is None else norm_cdf((rem_hi + 0.5 - mu) / sigma)
        return max(0.0, min(1.0, p_hi - p_lo))

    # Exact Negative Binomial PMF for small remaining counts (`r = mu^2 / (var - mu)`, `p = r / (r + mu)`)
    r = (mu * mu) / max(1e-6, var - mu)
    p = r / (r + mu)
    q = 1.0 - p
    cap_n = int(rem_hi) if rem_hi is not None else int(mu + 10.0 * sigma + 30)
    log_pmf = r * math.log(max(1e-12, p))
    total = 0.0
    for k in range(0, cap_n + 1):
        if k > 0:
            log_pmf += math.log(r + k - 1.0) - math.log(float(k)) + math.log(max(1e-12, q))
        if k >= rem_lo and (rem_hi is None or k <= rem_hi):
            total += math.exp(log_pmf)
    if rem_hi is None:
        # Complement of < rem_lo
        log_pmf2 = r * math.log(max(1e-12, p))
        below = 0.0
        for k in range(0, rem_lo):
            if k > 0:
                log_pmf2 += math.log(r + k - 1.0) - math.log(float(k)) + math.log(max(1e-12, q))
            below += math.exp(log_pmf2)
        return max(0.0, min(1.0, 1.0 - below))
    return max(0.0, min(1.0, total))


def parse_count_bucket_bounds(question: str) -> Optional[Tuple[int, Optional[int]]]:
    """Parses Elon/social post-count brackets like '200-219', 'between 200 and 219', 'less than 100', '99 or fewer', '400+', '>= 400'."""
    q = str(question or "").lower().replace(",", "")
    m_bt = re.search(r"\bbetween\s+(\d{1,4})\s+and\s+(\d{1,4})\b", q)
    if m_bt:
        a, b = int(m_bt.group(1)), int(m_bt.group(2))
        if a <= b:
            return a, b
    m_rng = re.search(r"(\d{1,4})\s*(?:[-–—]|to)\s*(\d{1,4})", q)
    if m_rng:
        a, b = int(m_rng.group(1)), int(m_rng.group(2))
        if a <= b:
            return a, b
    m_le = re.search(r"(?:(?:<=|≤|at\s+most)\s*(\d{1,4})\b|\b(\d{1,4})\s+or\s+(?:fewer|less|below|under)\b)", q)
    if m_le:
        return 0, max(0, int(m_le.group(1) or m_le.group(2)))
    m_lt = re.search(r"(?:less\s+than|under|fewer\s+than|<(?!\s*=))\s*(\d{1,4})\b", q)
    if m_lt:
        return 0, max(0, int(m_lt.group(1)) - 1)
    m_gt = re.search(r"(?:more\s+than|over|>(?!\s*=))\s*(\d{1,4})\b", q)
    if m_gt:
        return int(m_gt.group(1)) + 1, None
    m_ge = re.search(r"(?:(?:>=|≥|at\s+least)\s*(\d{1,4})\b|(\d{1,4})\s*(?:\+|or\s+more|or\s+higher|or\s+above|and\s+above))", q)
    if m_ge:
        return int(m_ge.group(1) or m_ge.group(2)), None
    return None


# PCL-051: Normalized 24-hour UTC circadian activity profile for Elon Musk posting
# (06:00-13:00 UTC = 01:00-08:00 EST / 00:00-07:00 CST US overnight sleep trough at 0.25x;
# remaining 17 awake hours at 22.25/17 = 1.3088235x -> exact 24h mean = 1.000000).
_ELON_SLEEP_UTC_HOURS = frozenset({6, 7, 8, 9, 10, 11, 12})
_ELON_SLEEP_WEIGHT: float = 0.25
_ELON_AWAKE_WEIGHT: float = (24.0 - 7.0 * _ELON_SLEEP_WEIGHT) / 17.0


def elon_effective_active_hours(start_ts: float, end_ts: float) -> float:
    """
    Integrates Elon's normalized UTC circadian posting weight across `[start_ts, end_ts]`.
    Any exact 24h multiple evaluates to exactly `24.0 * k` effective hours, while overnight US
    sleep windows (`06:00-13:00 UTC`) contribute `0.25` effective hours per clock hour.
    """
    t0 = float(start_ts)
    t1 = float(end_ts)
    if t1 <= t0:
        return 0.0
    total_h = (t1 - t0) / 3600.0
    full_days = int(total_h // 24.0)
    eff = full_days * 24.0
    cur = t0 + full_days * 86400.0
    while cur < t1 - 1e-6:
        hr_idx = int(cur // 3600.0)
        nxt = min(t1, (hr_idx + 1) * 3600.0)
        dt_h = (nxt - cur) / 3600.0
        utc_h = hr_idx % 24
        w = _ELON_SLEEP_WEIGHT if utc_h in _ELON_SLEEP_UTC_HOURS else _ELON_AWAKE_WEIGHT
        eff += dt_h * w
        cur = nxt
    return eff


def evaluate_t2d_hawkes_count_bucket(
    *,
    event_id: str,
    market_id: str,
    question: str,
    current_count: int,
    elapsed_hours: float,
    remaining_hours: float,
    prior_rate_per_hour: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.035,
    window_start_ts: Optional[float] = None,
    now_ts: Optional[float] = None,
    window_end_ts: Optional[float] = None,
    max_edge_sanity: float = 0.30,
) -> Optional[Dict[str, Any]]:
    """
    Shrinks empirical observed tweet pace toward a historical prior rate (`prior_weight = 24h`),
    applies UTC circadian sleep weighting (`elon_effective_active_hours`, PCL-051) when window
    timestamps are supplied, applies Negative-Binomial Hawkes overdispersion (`2.5x`), and
    shadows `BUY NO` / `BUY YES` edges in `[min_edge, max_edge_sanity]` net with `<= 10%` NAV
    per weekly event cluster.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if elapsed_hours < 6.0 or remaining_hours < 2.0 or volume_usd < 5000.0:
        return None
    bounds = parse_count_bucket_bounds(question)
    if bounds is None:
        return None
    lo, hi = bounds

    # PCL-051: Use circadian-weighted active hours when window timestamps are available so evening
    # bursts are never extrapolated linearly through 06:00-13:00 UTC US overnight sleep hours!
    eff_elapsed = float(elapsed_hours)
    eff_remaining = float(remaining_hours)
    if (
        window_start_ts is not None
        and now_ts is not None
        and window_end_ts is not None
        and float(window_start_ts) < float(now_ts) < float(window_end_ts)
    ):
        eff_elapsed = max(1.0, elon_effective_active_hours(float(window_start_ts), float(now_ts)))
        eff_remaining = max(0.25, elon_effective_active_hours(float(now_ts), float(window_end_ts)))

    # Empirical Bayes shrinkage of observed active-hour pace toward baseline rate
    prior_h = 24.0
    blended_rate = (current_count + prior_rate_per_hour * prior_h) / (eff_elapsed + prior_h)
    exp_rem = blended_rate * eff_remaining
    p_yes = negbin_bucket_prob(
        current_count=current_count,
        expected_remaining=exp_rem,
        low_inclusive=lo,
        high_inclusive=hi,
        overdispersion_k=2.5,
    )
    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="culture"
    )
    best: Optional[Dict[str, Any]] = None
    for side, p_true, bk in (("NO", 1.0 - p_yes, no_book), ("YES", p_yes, yes_book)):
        if not bk.asks or not bk.bids or not (0.12 <= bk.best_ask <= 0.92):
            continue
        eff_ask, _ = compute_buy_effective_price(bk.best_ask + 0.002, fee_rate=rate, fee_exponent=exp)
        edge = p_true - eff_ask
        if edge < min_edge or edge > max_edge_sanity:
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_true,
            eff_price=eff_ask,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.030,
            max_single_clip_pct=0.04,
            factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=p_true - 0.02)
        if fill.filled and min_edge <= (p_true - fill.eff_px) <= max_edge_sanity:
            cand = {
                "track": "T2D_MENTIONS_AND_HAWKES_COUNTS",
                "market_id": str(market_id),
                "cluster_id": f"COUNT:{event_id}",
                "factor_key": f"COUNT:{event_id}",
                "question": question[:100],
                "side": side,
                "p_model": round(p_true, 5),
                "current_count": int(current_count),
                "exp_remaining": round(exp_rem, 1),
                "bounds": [lo, hi],
                "fee_type": ft,
                "entry_px": fill.eff_px,
                "entry_px_15x": fill.eff_px_15x_stress,
                "shares": fill.net_shares,
                "notional_usd": fill.spent_usd,
                "edge_bps": round((p_true - fill.eff_px) * 10000.0, 1),
                "edge_15x_bps": round((p_true - fill.eff_px_15x_stress) * 10000.0, 1),
                "obi": round(bk.top_k_obi(), 3),
            }
            if best is None or cand["edge_bps"] > best["edge_bps"]:
                best = cand
    return best




# ---------------------------------------------------------------------------
# Strategy 6 (Tier 3A): 3km HRRR Weather Narrow-Bracket `BUY NO` (`HYP-023` Ext.)
# ---------------------------------------------------------------------------

def parse_temp_bucket_c(question: str) -> Optional[Tuple[float, float]]:
    """Extracts narrow temperature bracket in Celsius (`(lo_c, hi_c)`), rejecting open-ended tails."""
    q = question.lower()
    if any(tok in q for tok in ("or below", "or lower", "or less", "or higher", "or above", "or more", "at least", "at most")):
        return None
    # Fahrenheit range e.g. "between 54°F and 55°F" or "54-55°F"
    m_f = re.search(r"(\d{1,3})\s*(?:°?f)?\s*(?:-|to|and)\s*(\d{1,3})\s*°?f", q)
    if m_f:
        lo_f, hi_f = float(m_f.group(1)), float(m_f.group(2))
        if 0.0 <= hi_f - lo_f <= 4.0:
            return (lo_f - 32.0) * 5.0 / 9.0, (hi_f - 32.0) * 5.0 / 9.0
    # Exact single degree C e.g. "be 14°C on"
    m_c1 = re.search(r"\bbe\s+(-?\d{1,2})\s*°?c\b", q)
    if m_c1:
        c = float(m_c1.group(1))
        return c - 0.5, c + 0.5
    # Celsius range e.g. "12-13°C"
    m_cr = re.search(r"(-?\d{1,2})\s*(?:°?c)?\s*(?:-|to|and)\s*(-?\d{1,2})\s*°?c", q)
    if m_cr:
        lo_c, hi_c = float(m_cr.group(1)), float(m_cr.group(2))
        if 0.0 <= hi_c - lo_c <= 2.5:
            return lo_c, hi_c
    return None


def evaluate_t3a_hrrr_weather_no(
    *,
    station: str,
    date_tag: str,
    market_id: str,
    question: str,
    hrrr_max_c: float,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    sigma_c: float = 1.15,
    min_edge: float = 0.035,
    observed_max_c: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """
    3km `ncep_hrrr_conus` peak-temp + `D-006` `±1.15C` uncertainty -> strictly `BUY NO`
    on narrow `1C/2F` weather brackets (`78c–95c`, `KMIA` permanently excluded).
    PCL-051: Vetoes `BUY NO` if live airport `observed_max_c` is already approaching or
    sitting inside `[lo_c - 1.5C, hi_c + 1.0C]` (contradicting a cold NWP forecast).
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or station.upper() == "KMIA":
        return None
    if volume_usd < 2000.0 or not no_book.asks or not no_book.bids:
        return None
    if not (0.78 <= no_book.best_ask <= 0.95):
        return None
    bounds = parse_temp_bucket_c(question)
    if bounds is None:
        return None
    lo_c, hi_c = bounds
    # PCL-051: Live METAR physical reality veto (never bet NO against an airport already at/near bucket!)
    if observed_max_c is not None and (lo_c - 1.5) <= float(observed_max_c) <= (hi_c + 1.0):
        return None
    # Must be at least 1.6*sigma away from the bracket to avoid boundary rounding flips (`D-006`)
    dist_c = min(abs(hrrr_max_c - lo_c), abs(hrrr_max_c - hi_c))
    if lo_c <= hrrr_max_c <= hi_c or dist_c < 1.6 * sigma_c:
        return None

    p_in = max(0.0, norm_cdf((hi_c + 0.5 - hrrr_max_c) / sigma_c) - norm_cdf((lo_c - 0.5 - hrrr_max_c) / sigma_c))
    p_no = max(0.0, min(0.995, 1.0 - p_in))
    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="weather"
    )
    eff_ask, _ = compute_buy_effective_price(no_book.best_ask + 0.002, fee_rate=rate, fee_exponent=exp)
    if (p_no - eff_ask) < min_edge:
        return None

    notional = upk_fractional_kelly_notional(
        p_model=p_no,
        eff_price=eff_ask,
        nav_usd=nav_usd,
        kelly_fraction=0.25,
        prob_uncertainty_se=0.020,
        max_single_clip_pct=0.04,
        factor_headroom_usd=factor_headroom_usd,
    )
    fill = simulate_l2_buy_sweep(no_book, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.96, p_no - 0.02))
    if not fill.filled or (p_no - fill.eff_px) < min_edge:
        return None

    return {
        "track": "T3A_HRRR_WEATHER_NO",
        "market_id": str(market_id),
        "cluster_id": f"WX:{station.upper()}:{date_tag}",
        "factor_key": f"WX:{station.upper()}:{date_tag}",
        "question": question[:100],
        "side": "NO",
        "station": station.upper(),
        "hrrr_max_c": round(hrrr_max_c, 2),
        "bucket_c": [round(lo_c, 2), round(hi_c, 2)],
        "p_model": round(p_no, 5),
        "fee_type": ft,
        "entry_px": fill.eff_px,
        "entry_px_15x": fill.eff_px_15x_stress,
        "shares": fill.net_shares,
        "notional_usd": fill.spent_usd,
        "edge_bps": round((p_no - fill.eff_px) * 10000.0, 1),
        "edge_15x_bps": round((p_no - fill.eff_px_15x_stress) * 10000.0, 1),
        "obi": round(no_book.top_k_obi(), 3),
    }


# ---------------------------------------------------------------------------
# Strategy 7 (Tier 3B): Narrow `P4` ("Too Early") UMA Dispute Panic Reversion
# ---------------------------------------------------------------------------

def evaluate_t3b_p4_premature_uma_panic(
    *,
    market_id: str,
    question: str,
    uma_status: str,
    end_ts: float,
    now_ts: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """
    Strictly timestamp-provable `P4` premature-proposal disputes (`now < endDate - 1h`)
    on objective non-subjective markets where a dominant side panicked into `$0.55–$0.85`.
    Bakes in a conservative `15%` DVM risk haircut (`p_model <= 0.85`) and `<= 5%` clip cap.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if str(uma_status or "").strip().lower() != "disputed":
        return None
    if end_ts <= 0.0 or (end_ts - now_ts) < 3600.0:
        return None
    ql = question.lower()
    if any(kw in ql for kw in _SUBJECTIVE_DISPUTE_KEYWORDS):
        return None
    # PCL-051: Reject anytime-trigger ("in 2026", "by Dec 31", touch-barrier) markets where
    # YES can legitimately resolve BEFORE endDate (only fixed-date terminal contracts prove P4!).
    if any(pat in f" {ql} " for pat in _P4_ANYTIME_TRIGGER_PATTERNS):
        return None
    if volume_usd < 10000.0:
        return None

    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="general"
    )
    # Identify dominant panicked side in `$0.55–$0.80` (conservative `p_model = 0.85` -> 15% DVM failure priced in!)
    for side, bk in (("YES", yes_book), ("NO", no_book)):
        if not bk.asks or not bk.bids or not (0.55 <= bk.best_ask <= 0.78):
            continue
        p_model = 0.85
        eff_ask, _ = compute_buy_effective_price(bk.best_ask + 0.005, fee_rate=rate, fee_exponent=exp)
        if (p_model - eff_ask) < 0.07:
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_model,
            eff_price=eff_ask,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.05,
            max_single_clip_pct=0.05,
            factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=0.80)
        if fill.filled:
            return {
                "track": "T3B_P4_PREMATURE_UMA_PANIC",
                "market_id": str(market_id),
                "cluster_id": f"P4_UMA:{market_id}",
                "factor_key": f"P4_UMA:{market_id}",
                "question": question[:100],
                "side": side,
                "hours_before_end": round((end_ts - now_ts) / 3600.0, 2),
                "p_model": p_model,
                "fee_type": ft,
                "entry_px": fill.eff_px,
                "entry_px_15x": fill.eff_px_15x_stress,
                "shares": fill.net_shares,
                "notional_usd": fill.spent_usd,
                "edge_bps": round((p_model - fill.eff_px) * 10000.0, 1),
                "edge_15x_bps": round((p_model - fill.eff_px_15x_stress) * 10000.0, 1),
                "obi": round(bk.top_k_obi(), 3),
            }
    return None


# ---------------------------------------------------------------------------
# Strategy 8 (Tier 3A-Global): 51-Member ECMWF Global Ensemble Weather `BUY NO`
# ---------------------------------------------------------------------------

def evaluate_t3a_global_ensemble_weather_no(
    *,
    station: str,
    date_tag: str,
    market_id: str,
    question: str,
    ensemble_max_c_members: Sequence[float],
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_sigma_c: float = 1.25,
    min_edge: float = 0.035,
    observed_max_c: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """
    Global 51-member ECMWF IFS ensemble daily-max temperature `BUY NO` on narrow `1C/2F`
    brackets (`78c–96c`) across verified Polymarket resolution stations (`KMIA` blocked per D-001).
    Uses the conservative maximum of (a) Laplace-smoothed empirical ensemble hit frequency and
    (b) parametric Gaussian tail probability with `sigma_eff = max(1.15 * ens_std, min_sigma_c)`.
    PCL-051: Vetoes `BUY NO` if live airport `observed_max_c` is already approaching or sitting
    inside `[lo_c - 1.5C, hi_c + 1.0C]` (contradicting a cold NWP forecast).
    """
    st_u = str(station or "").strip().upper()
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or st_u == "KMIA" or "miami" in str(question or "").lower():
        return None
    if volume_usd < 2000.0 or not no_book.asks or not no_book.bids:
        return None
    if not (0.78 <= no_book.best_ask <= 0.96):
        return None
    bounds = parse_temp_bucket_c(question)
    if bounds is None:
        return None
    members = [sf(v, -999.0) for v in ensemble_max_c_members]
    members = [v for v in members if -85.0 <= v <= 65.0]
    if len(members) < 3:
        return None

    lo_c, hi_c = bounds
    # PCL-051: Live METAR physical reality veto
    if observed_max_c is not None and (lo_c - 1.5) <= float(observed_max_c) <= (hi_c + 1.0):
        return None
    n_m = len(members)
    ens_mean = sum(members) / n_m
    ens_var = sum((x - ens_mean) ** 2 for x in members) / max(1, n_m - 1)
    ens_std = math.sqrt(max(0.0, ens_var))
    is_full_ens = n_m >= 15
    if not is_full_ens:
        # Multi-agency consensus mode (ECMWF + GFS + ICON + GEM): veto high-disagreement storm fronts
        if (max(members) - min(members)) > 4.5:
            return None
        sigma_eff = max(ens_std * 1.35, max(float(min_sigma_c), 1.35))
        min_sigma_mult = 1.75
    else:
        sigma_eff = max(ens_std * 1.15, float(min_sigma_c))
        min_sigma_mult = 1.6

    # Reject buckets inside or within min_sigma_mult*sigma_eff of the ensemble mean (D-006 rounding protection)
    dist_c = min(abs(ens_mean - lo_c), abs(ens_mean - hi_c))
    if lo_c <= ens_mean <= hi_c or dist_c < min_sigma_mult * sigma_eff:
        return None

    # Conservative upper bound on YES-hit probability
    hits_emp = sum(1 for x in members if (lo_c - 0.5) <= x <= (hi_c + 0.5))
    p_in_gauss = max(
        0.0,
        norm_cdf((hi_c + 0.5 - ens_mean) / sigma_eff) - norm_cdf((lo_c - 0.5 - ens_mean) / sigma_eff),
    )
    if is_full_ens:
        p_in_emp = (hits_emp + 0.5) / (n_m + 1.0)
        p_in = max(p_in_emp, p_in_gauss)
    else:
        # In 3-4 agency mode, also reject if ANY single agency lands inside the padded bracket
        if hits_emp > 0:
            return None
        p_in = p_in_gauss
    p_no = max(0.0, min(0.992, 1.0 - p_in))

    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="weather"
    )
    eff_ask, _ = compute_buy_effective_price(no_book.best_ask + 0.002, fee_rate=rate, fee_exponent=exp)
    if (p_no - eff_ask) < min_edge:
        return None

    notional = upk_fractional_kelly_notional(
        p_model=p_no,
        eff_price=eff_ask,
        nav_usd=nav_usd,
        kelly_fraction=0.25,
        prob_uncertainty_se=0.020,
        max_single_clip_pct=0.04,
        factor_headroom_usd=factor_headroom_usd,
    )
    fill = simulate_l2_buy_sweep(no_book, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.965, p_no - 0.02))
    if not fill.filled or (p_no - fill.eff_px) < min_edge:
        return None

    return {
        "track": "T3A_GLOBAL_ENSEMBLE_WEATHER_NO",
        "sub_engine": "ECMWF_51M_GLOBAL_WEATHER_NO",
        "market_id": str(market_id),
        "cluster_id": f"WX_ENS:{st_u}:{date_tag}",
        "factor_key": f"WX_ENS:{st_u}:{date_tag}",
        "question": question[:100],
        "side": "NO",
        "station": st_u,
        "ens_mean_c": round(ens_mean, 2),
        "ens_std_c": round(ens_std, 2),
        "ens_members": n_m,
        "ens_hits": hits_emp,
        "bucket_c": [round(lo_c, 2), round(hi_c, 2)],
        "p_model": round(p_no, 5),
        "fee_type": ft,
        "entry_px": fill.eff_px,
        "entry_px_15x": fill.eff_px_15x_stress,
        "shares": fill.net_shares,
        "notional_usd": fill.spent_usd,
        "edge_bps": round((p_no - fill.eff_px) * 10000.0, 1),
        "edge_15x_bps": round((p_no - fill.eff_px_15x_stress) * 10000.0, 1),
        "obi": round(no_book.top_k_obi(), 3),
    }


# ---------------------------------------------------------------------------
# Strategy 9 (Tier 2E) & Strategy 10 (Tier 2G): Realized/Conservative Vol `>= 88c` NO
#   - `T2E_EQUITY_COMMODITY_IV_NO`: Equities/ETFs/Gold/Silver/Oil (Yahoo Finance OHLC + VIX floor)
#   - `T2G_ALTCOIN_CONSERVATIVE_VOL_NO`: SOL/XRP/BNB/DOGE/SUI/AVAX/LINK/ADA (Binance + Deribit ETH-beta)
# ---------------------------------------------------------------------------

def compute_parkinson_and_cc_vol(
    ohlc_bars: Sequence[Tuple[float, float, float]],  # [(high, low, close), ...]
    *,
    annualization_days: float = 252.0,
) -> Optional[float]:
    """
    Returns conservative annualized volatility `max(Parkinson_HL_vol, Close_to_Close_vol)`
    from daily `(high, low, close)` bars, clamped to `[0.08, 3.50]`.
    """
    valid = [(sf(h), sf(l), sf(c)) for h, l, c in ohlc_bars if sf(h) > 0.0 and sf(l) > 0.0 and sf(c) > 0.0 and sf(h) >= sf(l)]
    if len(valid) < 5:
        return None
    hl_sq = [math.log(h / l) ** 2 for h, l, _ in valid if h > l]
    pk_vol = 0.0
    if hl_sq:
        pk_var = sum(hl_sq) / (4.0 * math.log(2.0) * len(valid))
        pk_vol = math.sqrt(max(0.0, pk_var) * float(annualization_days))
    rets = [math.log(valid[i][2] / valid[i - 1][2]) for i in range(1, len(valid)) if valid[i - 1][2] > 0.0]
    cc_vol = 0.0
    if len(rets) >= 4:
        mu = sum(rets) / len(rets)
        cc_var = sum((r - mu) ** 2 for r in rets) / max(1, len(rets) - 1)
        cc_vol = math.sqrt(max(0.0, cc_var) * float(annualization_days))
    best = max(pk_vol, cc_vol)
    if best <= 0.01:
        return None
    return round(max(0.08, min(3.50, best)), 4)


_EQUITY_REJECT_KEYWORDS = (
    "market cap", "valuation", "trillion", "billion", "up or down",
    "best performance", "all-time high", "all time high", "ceo",
    "resign", "rental", "dividend", "stock split", "earnings", "revenue",
    "credit downgrade", "bankrupt", "acquire", "merger",
)


def parse_equity_commodity_question(
    question: str,
) -> Optional[Tuple[str, float, Optional[float], str, bool]]:
    """
    Parses Polymarket stock/ETF/commodity price strike, barrier, and close-range questions:
      - "Will Apple (AAPL) close at $355-$360 on ..." -> ("AAPL", 355.0, 360.0, "UP", True)
      - "Will Tesla (TSLA) close above $450 on Dec 2?" -> ("TSLA", 450.0, None, "UP", True)
      - "Will S&P 500 (SPY) hit (LOW) $725 Week of Nov 30?" -> ("SPY", 725.0, None, "DOWN", False)
      - "Will Gold (XAUUSD) hit (LOW) $3,550 Week of Nov 30?" -> ("XAU", 3550.0, None, "DOWN", False)
    Returns `(canonical_ticker, strike_or_lo, strike_hi_or_None, direction, is_expiry_digital)`.
    """
    ql = str(question or "").lower()
    if any(bad in ql for bad in _EQUITY_REJECT_KEYWORDS):
        return None
    padded = f" {ql} "
    ticker: Optional[str] = None
    for can, (_, _, _, aliases) in EQUITY_COMMODITY_TICKERS.items():
        if any(al in padded for al in aliases):
            ticker = can
            break
    if ticker is None:
        return None

    # 1. Range close bucket e.g. "$355-$360" or "between $400 and $420"
    m_rng = re.search(
        r"\$([\d,]+(?:\.\d+)?)\s*(?:-|–|—|to|and)\s*\$([\d,]+(?:\.\d+)?)\b",
        ql,
    )
    if m_rng:
        lo = sf(m_rng.group(1).replace(",", ""))
        hi = sf(m_rng.group(2).replace(",", ""))
        if 1.0 <= lo < hi <= 25000.0 and (hi / lo) <= 1.35:
            return ticker, lo, hi, "UP", True

    # 2. Single strike or one-touch barrier
    m_px = re.search(r"\$([\d,]+(?:\.\d+)?)([tbm])?\b", ql)
    if not m_px or m_px.group(2):
        return None
    val = sf(m_px.group(1).replace(",", ""))
    if not (1.0 <= val <= 25000.0):
        return None

    if (
        "(low)" in ql
        or re.search(r"<\s*\$", ql)
        or re.search(r"\b(dip|dips|drop|drops|fall|falls|below|under|less than|low|lower)\b", ql)
    ):
        direction = "DOWN"
    else:
        direction = "UP"

    if re.search(r"\b(hit|reach|touch|dip|dips)\b", ql):
        is_expiry = False
    elif re.search(r"\b(close|closes|finish|finishes|above|below|end of)\b", ql) or re.search(r"[<>]\s*\$", ql):
        is_expiry = True
    else:
        return None
    return ticker, val, None, direction, is_expiry


def evaluate_t2e_equity_commodity_iv_no(
    *,
    market_id: str,
    ticker: str,
    question: str,
    spot: float,
    strike: float,
    vol_annual: float,
    tte_days: float,
    direction: str,
    is_expiry_digital: bool,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_no_ask: float = 0.88,
    min_edge: float = 0.020,
    strike_hi: Optional[float] = None,
    expiry_date_tag: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Strictly `>= $0.88` `BUY NO` on `0.5d–14d` Polymarket equity/ETF/commodity barriers & closes.
    Applies a single clean `1.10x` jump/earnings tail safety buffer over annualized realized/VIX vol.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if not (0.5 <= tte_days <= 14.0) or volume_usd < 300.0:
        return None
    if not no_book.asks or not no_book.bids:
        return None
    if no_book.best_ask < min_no_ask or no_book.best_ask > 0.965:
        return None
    if spot <= 0.0 or strike <= 0.0 or vol_annual <= 0.05:
        return None

    vol_eff = min(3.50, float(vol_annual))
    if strike_hi is not None and strike_hi > strike:
        p_yes = lognormal_range_expiry_prob(
            spot=spot, strike_lo=strike, strike_hi=float(strike_hi),
            iv_annual=vol_eff, tte_days=tte_days, vol_safety_mult=1.10,
        )
    else:
        p_yes = lognormal_barrier_hit_prob(
            spot=spot, strike=strike, iv_annual=vol_eff, tte_days=tte_days,
            direction=direction, is_expiry_digital=is_expiry_digital, vol_safety_mult=1.10,
        )
    p_no = 1.0 - p_yes
    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="finance"
    )
    eff_ask, _ = compute_buy_effective_price(no_book.best_ask + 0.0015, fee_rate=rate, fee_exponent=exp)
    if (p_no - eff_ask) < min_edge:
        return None

    notional = upk_fractional_kelly_notional(
        p_model=p_no,
        eff_price=eff_ask,
        nav_usd=nav_usd,
        kelly_fraction=0.25,
        prob_uncertainty_se=0.015,
        max_single_clip_pct=0.05,
        factor_headroom_usd=factor_headroom_usd,
    )
    fill = simulate_l2_buy_sweep(
        no_book, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.97, p_no - 0.012)
    )
    if not fill.filled or (p_no - fill.eff_px) < min_edge:
        return None

    _exp_tag = str(expiry_date_tag or "").strip()[:10] or f"T{max(1, int(round(tte_days)))}D"
    return {
        "track": "T2E_EQUITY_COMMODITY_IV_NO",
        "sub_engine": "EQUITY_COMMODITY_RV_NO_GE88C",
        "market_id": str(market_id),
        "cluster_id": f"EQ_IV:{ticker.upper()}:{_exp_tag}",
        "factor_key": f"EQ:{ticker.upper()}",
        "question": question[:100],
        "side": "NO",
        "ticker": ticker.upper(),
        "p_model": round(p_no, 5),
        "vol_annual": round(vol_annual, 4),
        "spot": round(spot, 3),
        "strike": round(strike, 3),
        "strike_hi": round(float(strike_hi), 3) if strike_hi is not None else None,
        "tte_days": round(tte_days, 2),
        "fee_type": ft,
        "entry_px": fill.eff_px,
        "entry_px_15x": fill.eff_px_15x_stress,
        "shares": fill.net_shares,
        "notional_usd": fill.spent_usd,
        "edge_bps": round((p_no - fill.eff_px) * 10000.0, 1),
        "edge_15x_bps": round((p_no - fill.eff_px_15x_stress) * 10000.0, 1),
        "obi": round(no_book.top_k_obi(), 3),
    }


_ALTCOIN_REJECT_KEYWORDS = (
    "up or down", "airdrop", "etf", "market cap", "fdv",
    "all time high", "all-time high", "launch", "valuation", "staking",
)

_ALT_TOUCH_BARRIER_RE = re.compile(
    r"\b(hit|hits|reach|reaches|touch|touches|dip|dips|drop|drops|fall|falls)\b"
)


def parse_altcoin_question(
    question: str,
) -> Optional[Tuple[str, float, Optional[float], str, bool]]:
    """
    Parses short-dated Polymarket altcoin strike, range, and touch-barrier questions
    (SOL, XRP, BNB, DOGE, SUI, AVAX, LINK, ADA — including sub-$1 strikes like XRP `$0.90`).
    Returns `(asset, strike_or_lo, strike_hi_or_None, direction, is_expiry_digital)`.
    """
    ql = str(question or "").lower()
    if any(bad in ql for bad in _ALTCOIN_REJECT_KEYWORDS):
        return None
    asset: Optional[str] = None
    for can, (_, _, _, aliases) in ALTCOIN_VOL_SPECS.items():
        if any(re.search(rf"\b{re.escape(al)}\b", ql) for al in aliases):
            asset = can
            break
    if asset is None:
        return None

    has_touch_verb = bool(_ALT_TOUCH_BARRIER_RE.search(ql))

    # 1. Range expiry e.g. "between $70 and $80" or "between $0.90 and $1.00" (never touch-barrier verbs)
    m_rng = re.search(
        r"\$([\d,]+(?:\.\d+)?)\s*(?:-|–|—|to|and)\s*\$([\d,]+(?:\.\d+)?)\b",
        ql,
    )
    if m_rng and not has_touch_verb:
        lo = sf(m_rng.group(1).replace(",", ""))
        hi = sf(m_rng.group(2).replace(",", ""))
        if 0.0001 <= lo < hi <= 50000.0 and (hi / lo) <= 2.5:
            return asset, lo, hi, "UP", True

    # 2. Single strike / one-touch barrier
    m_px = re.search(r"\$([\d,]+(?:\.\d+)?)([tbm])?\b", ql)
    if not m_px or m_px.group(2):
        return None
    val = sf(m_px.group(1).replace(",", ""))
    if not (0.0001 <= val <= 50000.0):
        return None

    if re.search(r"\b(dip|dips|drop|drops|fall|falls|below|under|less than|low|lower)\b", ql):
        direction = "DOWN"
    else:
        direction = "UP"

    if has_touch_verb:
        is_expiry = False
    elif re.search(r"\b(above|below|between|close|end of|greater than|less than)\b", ql):
        is_expiry = True
    else:
        return None
    return asset, val, None, direction, is_expiry


def evaluate_t2g_altcoin_conservative_vol_no(
    *,
    market_id: str,
    asset: str,
    question: str,
    spot: float,
    strike: float,
    rv_annual: float,
    eth_iv_atm: Optional[float],
    tte_days: float,
    direction: str,
    is_expiry_digital: bool,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_no_ask: float = 0.88,
    min_edge: float = 0.020,
    strike_hi: Optional[float] = None,
    expiry_date_tag: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Strictly `>= $0.88` `BUY NO` on `0.5d–14d` altcoin barriers/ranges using a conservative
    upper-bound volatility floor: `sigma_eff = max(eth_iv_atm * beta, rv_annual * 1.12, floor)`
    with a single `1.08x` jump safety buffer (matching T2C).
    Honors canonical linear `crypto_fees` (`720bps, exp=1.0`).
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    au = str(asset or "").strip().upper()
    spec = ALTCOIN_VOL_SPECS.get(au)
    if spec is None:
        return None
    if not (0.5 <= tte_days <= 14.0) or volume_usd < 300.0:
        return None
    if not no_book.asks or not no_book.bids:
        return None
    if no_book.best_ask < min_no_ask or no_book.best_ask > 0.965:
        return None
    if spot <= 0.0 or strike <= 0.0:
        return None

    _, beta_mult, vol_floor, _ = spec
    eth_scaled = (sf(eth_iv_atm) * beta_mult) if (eth_iv_atm is not None and sf(eth_iv_atm) > 0.05) else 0.0
    rv_scaled = (sf(rv_annual) * 1.12) if sf(rv_annual) > 0.05 else 0.0
    sigma_eff = max(eth_scaled, rv_scaled, vol_floor)
    sigma_eff = min(3.50, sigma_eff)

    if strike_hi is not None and strike_hi > strike:
        p_yes = lognormal_range_expiry_prob(
            spot=spot, strike_lo=strike, strike_hi=float(strike_hi),
            iv_annual=sigma_eff, tte_days=tte_days, vol_safety_mult=1.08,
        )
    else:
        p_yes = lognormal_barrier_hit_prob(
            spot=spot, strike=strike, iv_annual=sigma_eff, tte_days=tte_days,
            direction=direction, is_expiry_digital=is_expiry_digital, vol_safety_mult=1.08,
        )
    p_no = 1.0 - p_yes
    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="crypto"
    )
    eff_ask, _ = compute_buy_effective_price(no_book.best_ask + 0.0015, fee_rate=rate, fee_exponent=exp)
    if (p_no - eff_ask) < min_edge:
        return None

    notional = upk_fractional_kelly_notional(
        p_model=p_no,
        eff_price=eff_ask,
        nav_usd=nav_usd,
        kelly_fraction=0.25,
        prob_uncertainty_se=0.015,
        max_single_clip_pct=0.05,
        factor_headroom_usd=factor_headroom_usd,
    )
    fill = simulate_l2_buy_sweep(
        no_book, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.97, p_no - 0.012)
    )
    if not fill.filled or (p_no - fill.eff_px) < min_edge:
        return None

    _exp_tag = str(expiry_date_tag or "").strip()[:10] or f"T{max(1, int(round(tte_days)))}D"
    return {
        "track": "T2G_ALTCOIN_CONSERVATIVE_VOL_NO",
        "sub_engine": "ALTCOIN_CONSERVATIVE_VOL_NO_GE88C",
        "market_id": str(market_id),
        "cluster_id": f"ALT_IV:{au}:{_exp_tag}",
        "factor_key": f"ALT:{au}",
        "question": question[:100],
        "side": "NO",
        "asset": au,
        "p_model": round(p_no, 5),
        "sigma_eff": round(sigma_eff, 4),
        "spot": round(spot, 4),
        "strike": round(strike, 4),
        "strike_hi": round(float(strike_hi), 4) if strike_hi is not None else None,
        "tte_days": round(tte_days, 2),
        "fee_type": ft,
        "entry_px": fill.eff_px,
        "entry_px_15x": fill.eff_px_15x_stress,
        "shares": fill.net_shares,
        "notional_usd": fill.spent_usd,
        "edge_bps": round((p_no - fill.eff_px) * 10000.0, 1),
        "edge_15x_bps": round((p_no - fill.eff_px_15x_stress) * 10000.0, 1),
        "obi": round(no_book.top_k_obi(), 3),
    }


# ---------------------------------------------------------------------------
# PCL-050 Mega-Expansion: 11 Orthogonal High-Signal Shadow Tournament Tracks
# ---------------------------------------------------------------------------

def evaluate_t3e_live_metar_weather_lock(
    *,
    station: str,
    date_tag: str,
    market_id: str,
    question: str,
    local_obs_max_c: float,
    latest_temp_c: float,
    local_hour: float,
    obs_count: int,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_local_hour: Optional[float] = None,
    is_today: bool = True,
    has_maintenance_flag: bool = False,
    yes_book: Optional[L2BookSnapshot] = None,
) -> Optional[Dict[str, Any]]:
    """
    `T3E_LIVE_METAR_WEATHER_LOCK` — Intraday Physical Airport METAR Daily-High Lock (Same-Day Resolution!).
    Uses live ASOS/METAR observations (`aviationweather.gov`) converted to station local calendar day:
      - Sub-edge A (`METAR_EXCEEDED_FLOOR_NO`): Observed local-day max has ALREADY exceeded `hi_c + 1.0C`
        (strict `D-006` rounding immunity for both °C and °F narrow & `"X or below"` lower tails) -> `p_no=0.994`.
      - Sub-edge A2 (`METAR_EXCEEDED_UPPER_TAIL_YES`, PCL-069): Observed local-day max has ALREADY reached
        `lo_c + 1.0C` on an open-ended upper-tail `"X or higher"` / `">= X"` market (strict `D-006` cushion
        and zero `$` maintenance indicator) -> `p_yes=0.994` (`YES` physical lock!).
      - Sub-edge B (`METAR_POST_PEAK_COOLING_NO`): Strictly TODAY (`is_today=True`), observed through
        afternoon solar peak (`min_local_hour <= 13.0`, `obs_count >= 4`, preventing partial-evening
        yesterday traps!), past peak (`local_hour >= 16.0`), cooling `latest <= max - 1.5C`, and
        `lo_c >= max + 2.0C` -> upper bucket unreachable (`p_no=0.970`).
    Permanently blocks `KMIA` / Miami (`D-001`) and ASOS `$` maintenance sensors (`D-006`).
    """
    st_u = str(station or "").strip().upper()
    ql = str(question or "").lower()
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or st_u == "KMIA" or "miami" in ql or "kmia" in ql:
        return None
    if has_maintenance_flag:
        return None
    if "lowest" in ql or "low temperature" in ql:
        return None
    if obs_count < 1 or volume_usd < 500.0:
        return None
    parsed = parse_temp_bucket_with_tails_c(question)
    if parsed is None:
        return None
    lo_c, hi_c, is_lower_tail, is_upper_tail = parsed

    sub_engine = ""
    side_u = "NO"
    p_side = 0.0
    bk: Optional[L2BookSnapshot] = no_book
    min_ask, max_ask, min_edge = 0.78, 0.96, 0.025
    is_physical_exceeded = False
    if is_upper_tail and (local_obs_max_c >= lo_c + 1.0):
        sub_engine = "METAR_EXCEEDED_UPPER_TAIL_YES"
        side_u = "YES"
        p_side = 0.994
        bk = yes_book
        min_ask, max_ask, min_edge = 0.72, 0.988, 0.005
        is_physical_exceeded = True
    elif (not is_upper_tail) and (local_obs_max_c >= hi_c + 1.0):
        sub_engine = "METAR_EXCEEDED_FLOOR_NO"
        side_u = "NO"
        p_side = 0.994
        bk = no_book
        min_ask, max_ask, min_edge = 0.72, 0.988, 0.005
        is_physical_exceeded = True
    elif (
        is_today
        and (not is_lower_tail)
        and local_hour >= 16.0
        and obs_count >= 4
        and (min_local_hour is None or float(min_local_hour) <= 13.0)
        and latest_temp_c <= (local_obs_max_c - 1.5)
        and lo_c >= (local_obs_max_c + 2.0)
    ):
        sub_engine = "METAR_POST_PEAK_COOLING_NO"
        side_u = "NO"
        p_side = 0.970
        bk = no_book
        min_ask, max_ask, min_edge = 0.78, 0.955, 0.025
    else:
        return None

    if bk is None or not bk.asks or not bk.bids:
        return None

    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="weather"
    )
    if min_ask <= bk.best_ask <= max_ask:
        eff_ask, _ = compute_buy_effective_price(bk.best_ask + 0.0015, fee_rate=rate, fee_exponent=exp)
        if (p_side - eff_ask) >= min_edge:
            notional = upk_fractional_kelly_notional(
                p_model=p_side,
                eff_price=eff_ask,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.012 if is_physical_exceeded else 0.020,
                max_single_clip_pct=0.05,
                factor_headroom_usd=factor_headroom_usd,
            )
            fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(max_ask + 0.005, p_side - 0.004))
            if fill.filled and (p_side - fill.eff_px) >= min_edge:
                return {
                    "track": "T3E_LIVE_METAR_WEATHER_LOCK",
                    "sub_engine": sub_engine,
                    "execution_mode": "TAKER",
                    "market_id": str(market_id),
                    "cluster_id": f"METAR:{st_u}:{date_tag}",
                    "factor_key": f"METAR:{st_u}:{date_tag}",
                    "question": question[:100],
                    "side": side_u,
                    "station": st_u,
                    "local_obs_max_c": round(local_obs_max_c, 2),
                    "latest_temp_c": round(latest_temp_c, 2),
                    "local_hour": round(local_hour, 2),
                    "obs_count": int(obs_count),
                    "bucket_c": [round(lo_c, 2), round(hi_c, 2)],
                    "p_model": round(p_side, 5),
                    "fee_type": ft,
                    "entry_px": fill.eff_px,
                    "entry_px_15x": fill.eff_px_15x_stress,
                    "shares": fill.net_shares,
                    "notional_usd": fill.spent_usd,
                    "edge_bps": round((p_side - fill.eff_px) * 10000.0, 1),
                    "edge_15x_bps": round((p_side - fill.eff_px_15x_stress) * 10000.0, 1),
                    "early_recycle_bid_px": 0.994,
                    "obi": round(bk.top_k_obi(), 3),
                }

    # Passive `0%`-fee `postOnly` maker fallback for physically locked METAR floor/ceiling when ask already snapped > max_ask
    if is_physical_exceeded and 0.950 <= bk.best_bid <= 0.989 and bk.best_ask > bk.best_bid:
        tk_m = canonical_tick_size(bk.best_bid)
        lim_px, _ = snap_price_to_tick(min(0.989, bk.best_bid, bk.best_ask - tk_m), "BUY", tk_m)
        if lim_px >= 0.950 and (p_side - lim_px) >= 0.005:
            notional_m = upk_fractional_kelly_notional(
                p_model=p_side,
                eff_price=lim_px,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.010,
                max_single_clip_pct=0.05,
                factor_headroom_usd=factor_headroom_usd,
            )
            sh_m = round(notional_m / lim_px, 4)
            if sh_m >= MIN_ORDER_SHARES:
                mk_sub = "METAR_EXCEEDED_UPPER_TAIL_MAKER_YES" if side_u == "YES" else "METAR_EXCEEDED_FLOOR_MAKER_NO"
                return {
                    "track": "T3E_LIVE_METAR_WEATHER_LOCK",
                    "sub_engine": mk_sub,
                    "execution_mode": "POST_ONLY_MAKER",
                    "market_id": str(market_id),
                    "cluster_id": f"METAR:{st_u}:{date_tag}",
                    "factor_key": f"METAR:{st_u}:{date_tag}",
                    "question": question[:100],
                    "side": side_u,
                    "station": st_u,
                    "local_obs_max_c": round(local_obs_max_c, 2),
                    "latest_temp_c": round(latest_temp_c, 2),
                    "local_hour": round(local_hour, 2),
                    "obs_count": int(obs_count),
                    "bucket_c": [round(lo_c, 2), round(hi_c, 2)],
                    "p_model": round(p_side, 5),
                    "fee_type": "zero_fee_maker",
                    "limit_px": lim_px,
                    "entry_px": lim_px,
                    "entry_px_15x": round(min(0.993, lim_px + 0.002), 5),
                    "shares": sh_m,
                    "notional_usd": round(sh_m * lim_px, 4),
                    "edge_bps": round((p_side - lim_px) * 10000.0, 1),
                    "edge_15x_bps": round((p_side - min(0.993, lim_px + 0.002)) * 10000.0, 1),
                    "quote_ttl_sec": 1800.0,
                    "cancel_on_mid_drop": 0.020,
                    "early_recycle_bid_px": 0.994,
                    "obi": round(bk.top_k_obi(), 3),
                }

    # PCL-070: Passive `0%`-fee `postOnly` maker fallback for post-peak cooling NO (`0.860..0.955`)
    # when ask sits above `max_ask` or tight spread blocks taker sweep.
    if (
        sub_engine == "METAR_POST_PEAK_COOLING_NO"
        and 0.860 <= bk.best_bid <= 0.955
        and bk.best_ask > bk.best_bid
    ):
        tk_c = canonical_tick_size(bk.best_bid)
        cand_c = bk.best_bid + tk_c if (bk.best_ask - bk.best_bid) >= (2.0 * tk_c - 1e-9) else bk.best_bid
        lim_c, _ = snap_price_to_tick(min(0.955, bk.best_ask - tk_c, p_side - 0.015, cand_c), "BUY", tk_c)
        if lim_c >= 0.860 and lim_c >= bk.best_bid - 1e-9 and lim_c < bk.best_ask - 1e-9 and (p_side - lim_c) >= 0.015:
            notional_c = upk_fractional_kelly_notional(
                p_model=p_side,
                eff_price=lim_c,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.020,
                max_single_clip_pct=0.04,
                factor_headroom_usd=factor_headroom_usd,
            )
            sh_c = round(notional_c / lim_c, 4)
            if sh_c >= MIN_ORDER_SHARES:
                return {
                    "track": "T3E_LIVE_METAR_WEATHER_LOCK",
                    "sub_engine": "METAR_POST_PEAK_COOLING_MAKER_NO",
                    "execution_mode": "POST_ONLY_MAKER",
                    "market_id": str(market_id),
                    "cluster_id": f"METAR:{st_u}:{date_tag}",
                    "factor_key": f"METAR:{st_u}:{date_tag}",
                    "question": question[:100],
                    "side": "NO",
                    "station": st_u,
                    "local_obs_max_c": round(local_obs_max_c, 2),
                    "latest_temp_c": round(latest_temp_c, 2),
                    "local_hour": round(local_hour, 2),
                    "obs_count": int(obs_count),
                    "bucket_c": [round(lo_c, 2), round(hi_c, 2)],
                    "p_model": round(p_side, 5),
                    "fee_type": "zero_fee_maker",
                    "limit_px": lim_c,
                    "entry_px": lim_c,
                    "entry_px_15x": round(min(0.960, lim_c + 0.003), 5),
                    "shares": sh_c,
                    "notional_usd": round(sh_c * lim_c, 4),
                    "edge_bps": round((p_side - lim_c) * 10000.0, 1),
                    "edge_15x_bps": round((p_side - min(0.960, lim_c + 0.003)) * 10000.0, 1),
                    "quote_ttl_sec": 1200.0,
                    "cancel_on_mid_drop": 0.020,
                    "early_recycle_bid_px": 0.990,
                    "obi": round(bk.top_k_obi(), 3),
                }
    return None


def evaluate_t4a_crypto_range_vs_above_parity(
    *,
    asset: str,
    date_tag: str,
    market_id: str,
    question: str,
    strike_lo: float,
    strike_hi: float,
    above_lo_book: L2BookSnapshot,
    above_hi_book: L2BookSnapshot,
    range_yes_book: L2BookSnapshot,
    range_no_book: L2BookSnapshot,
    volume_usd: float,
    above_min_vol_usd: float,
    tte_days: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.030,
    max_edge_sanity: float = 0.25,
    maker_only: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    `T4A_CRYPTO_RANGE_VS_ABOVE_PARITY` — Intra-Polymarket Conservation Identity RV (Zero External Oracle):
      `P(K1 < S_T < K2) = P(S_T > K1) - P(S_T > K2)` on identical `(asset, expiry_ts)`.
    Trades `YES` or `NO` on the range bucket when executable ask deviates `[min_edge, max_edge_sanity]`
    after canonical linear `crypto_fees` (or strictly `0%`-fee `POST_ONLY_MAKER` when `maker_only=True`).
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if not (0.5 <= tte_days <= 14.0) or volume_usd < 500.0 or above_min_vol_usd < 1000.0:
        return None
    if not (above_lo_book.bids and above_lo_book.asks and above_hi_book.bids and above_hi_book.asks):
        return None
    if above_lo_book.spread > 0.04 or above_hi_book.spread > 0.04:
        return None
    p_lo = above_lo_book.midpoint
    p_hi = above_hi_book.midpoint
    p_implied = p_lo - p_hi
    if not (0.02 <= p_implied <= 0.95):
        return None

    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="crypto"
    )
    best: Optional[Dict[str, Any]] = None
    if not maker_only:
        for side, p_true, bk in (("YES", p_implied, range_yes_book), ("NO", 1.0 - p_implied, range_no_book)):
            if not bk.bids or not bk.asks or not (0.12 <= bk.best_ask <= 0.96):
                continue
            eff_ask, _ = compute_buy_effective_price(bk.best_ask + 0.0015, fee_rate=rate, fee_exponent=exp)
            edge = p_true - eff_ask
            if edge < min_edge or edge > max_edge_sanity:
                continue
            notional = upk_fractional_kelly_notional(
                p_model=p_true,
                eff_price=eff_ask,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.025,
                max_single_clip_pct=0.04,
                factor_headroom_usd=factor_headroom_usd,
            )
            fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.965, p_true - 0.02))
            if fill.filled and min_edge <= (p_true - fill.eff_px) <= max_edge_sanity:
                cand = {
                    "track": "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
                    "sub_engine": "INTRA_POLY_RANGE_ABOVE_PARITY",
                    "market_id": str(market_id),
                    "cluster_id": f"PARITY:{asset.upper()}:{date_tag}",
                    "factor_key": f"PARITY:{asset.upper()}:{date_tag}",
                    "question": question[:100],
                    "asset": asset.upper(),
                    "side": side,
                    "strike_lo": round(strike_lo, 4),
                    "strike_hi": round(strike_hi, 4),
                    "p_above_lo": round(p_lo, 4),
                    "p_above_hi": round(p_hi, 4),
                    "p_model": round(p_true, 5),
                    "p_yes_fair": round(p_implied, 5),
                    "tte_days": round(tte_days, 2),
                    "fee_type": ft,
                    "entry_px": fill.eff_px,
                    "entry_px_15x": fill.eff_px_15x_stress,
                    "shares": fill.net_shares,
                    "notional_usd": fill.spent_usd,
                    "edge_bps": round((p_true - fill.eff_px) * 10000.0, 1),
                    "edge_15x_bps": round((p_true - fill.eff_px_15x_stress) * 10000.0, 1),
                    "obi": round(bk.top_k_obi(), 3),
                }
                if best is None or cand["edge_bps"] > best["edge_bps"]:
                    best = cand

    if maker_only:
        maker_min_edge = min(0.025, float(min_edge))
        for side, p_true, bk in (("YES", p_implied, range_yes_book), ("NO", 1.0 - p_implied, range_no_book)):
            if not bk.bids or not bk.asks or bk.spread > 0.055 or not (0.10 <= bk.best_bid <= 0.94):
                continue
            tk = canonical_tick_size(bk.best_bid)
            cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
            lim_px, _ = snap_price_to_tick(min(0.95, bk.best_ask - tk, p_true - maker_min_edge, cand_px), "BUY", tk)
            if lim_px < 0.10 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
                continue
            edge_m = p_true - lim_px
            if edge_m < maker_min_edge or edge_m > max_edge_sanity:
                continue
            notional_m = upk_fractional_kelly_notional(
                p_model=p_true,
                eff_price=lim_px,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.025,
                max_single_clip_pct=0.035,
                factor_headroom_usd=factor_headroom_usd,
            )
            sh_m = round(notional_m / lim_px, 4)
            if sh_m < MIN_ORDER_SHARES:
                continue
            eff_15x_m = round(min(0.96, lim_px + 0.005), 5)
            if (p_true - eff_15x_m) <= 0.005:
                continue
            cand_m = {
                "track": "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
                "sub_engine": "INTRA_POLY_RANGE_ABOVE_PARITY_MAKER",
                "execution_mode": "POST_ONLY_MAKER",
                "market_id": str(market_id),
                "cluster_id": f"PARITY:{asset.upper()}:{date_tag}",
                "factor_key": f"PARITY:{asset.upper()}:{date_tag}",
                "question": question[:100],
                "asset": asset.upper(),
                "side": side,
                "strike_lo": round(strike_lo, 4),
                "strike_hi": round(strike_hi, 4),
                "p_above_lo": round(p_lo, 4),
                "p_above_hi": round(p_hi, 4),
                "p_model": round(p_true, 5),
                "p_yes_fair": round(p_implied, 5),
                "tte_days": round(tte_days, 2),
                "fee_type": "zero_fee_maker",
                "limit_px": lim_px,
                "entry_px": lim_px,
                "entry_px_15x": eff_15x_m,
                "shares": sh_m,
                "notional_usd": round(sh_m * lim_px, 4),
                "edge_bps": round(edge_m * 10000.0, 1),
                "edge_15x_bps": round((p_true - eff_15x_m) * 10000.0, 1),
                "quote_ttl_sec": 900.0,
                "cancel_on_mid_drop": 0.020,
                "early_recycle_bid_px": 0.990,
                "obi": round(bk.top_k_obi(), 3),
            }
            if best is None or cand_m["edge_bps"] > best["edge_bps"]:
                best = cand_m
    return best




def evaluate_t4b_strike_ladder_convexity_rv(
    *,
    asset: str,
    date_tag: str,
    rungs: Sequence[Dict[str, Any]],  # [{"market_id","question","strike","tte_days","yes_book","no_book","volume_usd","fees_enabled","fee_type","category"}]
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.040,
    max_edge_sanity: float = 0.20,
    maker_only: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    `T4B_STRIKE_LADDER_CONVEXITY_RV` — Vol-Free & Spot-Free Log-Strike Probit Convexity Butterfly RV.
    On any cumulative `"above $K"` strike ladder (`K1 < K2 < K3` on same asset & expiry):
      `w = ln(K2 / K1) / ln(K3 / K1)`
      `z_hat(K2) = (1 - w) * Phi^-1(P1) + w * Phi^-1(P3)`
      `P_hat(K2) = Phi(z_hat(K2))`
    Works cleanly across crypto (`BTC/ETH/SOL/XRP`) and equities/commodities (`SPY/QQQ/NVDA/TSLA/Gold`).
    """
    valid = [
        r for r in rungs
        if str(r.get("market_id")) not in FROZEN_KMIA_MARKET_IDS
        and sf(r.get("strike")) > 0.0
        and 0.5 <= sf(r.get("tte_days")) <= 14.0
        and sf(r.get("volume_usd")) >= 1000.0
        and isinstance(r.get("yes_book"), L2BookSnapshot)
        and isinstance(r.get("no_book"), L2BookSnapshot)
        and r["yes_book"].bids and r["yes_book"].asks
        and r["yes_book"].spread <= 0.045
    ]
    if len(valid) < 3:
        return None
    valid.sort(key=lambda x: sf(x["strike"]))
    best: Optional[Dict[str, Any]] = None

    for i in range(1, len(valid) - 1):
        r1, r2, r3 = valid[i - 1], valid[i], valid[i + 1]
        # PCL-051: Require liquid, tight wing anchors (`vol >= $1,500`, `spread <= 3.5c`)
        # so thin far-OTM wings never distort probit interpolation of the interior strike!
        if (
            sf(r1.get("volume_usd")) < 1500.0
            or sf(r3.get("volume_usd")) < 1500.0
            or r1["yes_book"].spread > 0.035
            or r3["yes_book"].spread > 0.035
        ):
            continue
        k1, k2, k3 = sf(r1["strike"]), sf(r2["strike"]), sf(r3["strike"])
        if not (k1 < k2 < k3) or (k3 / k1) < 1.01 or (k3 / k1) > 2.5:
            continue
        p1 = r1["yes_book"].midpoint
        p3 = r3["yes_book"].midpoint
        # Cumulative "above K" must be strictly decreasing with strike K
        if not (0.03 <= p3 < p1 <= 0.97) or (p1 - p3) < 0.04:
            continue
        w = math.log(k2 / k1) / math.log(k3 / k1)
        if not (0.10 <= w <= 0.90):
            continue
        z_hat = (1.0 - w) * norm_ppf(p1) + w * norm_ppf(p3)
        p2_hat = max(0.01, min(0.99, norm_cdf(z_hat)))

        rate, exp, _, ft = resolve_canonical_fee_params(
            fees_enabled=r2.get("fees_enabled"),
            fee_type=r2.get("fee_type"),
            category=str(r2.get("category") or "crypto"),
        )
        if not maker_only:
            for side, p_true, bk in (("YES", p2_hat, r2["yes_book"]), ("NO", 1.0 - p2_hat, r2["no_book"])):
                if not bk.bids or not bk.asks or not (0.12 <= bk.best_ask <= 0.94):
                    continue
                eff_ask, _ = compute_buy_effective_price(bk.best_ask + 0.0015, fee_rate=rate, fee_exponent=exp)
                edge = p_true - eff_ask
                if edge < min_edge or edge > max_edge_sanity:
                    continue
                notional = upk_fractional_kelly_notional(
                    p_model=p_true,
                    eff_price=eff_ask,
                    nav_usd=nav_usd,
                    kelly_fraction=0.25,
                    prob_uncertainty_se=0.025,
                    max_single_clip_pct=0.04,
                    factor_headroom_usd=factor_headroom_usd,
                )
                fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.95, p_true - 0.02))
                if fill.filled and min_edge <= (p_true - fill.eff_px) <= max_edge_sanity:
                    cand = {
                        "track": "T4B_STRIKE_LADDER_CONVEXITY_RV",
                        "sub_engine": "LOG_STRIKE_PROBIT_CONVEXITY_RV",
                        "market_id": str(r2["market_id"]),
                        "cluster_id": f"CONVEX:{asset.upper()}:{date_tag}",
                        "factor_key": f"CONVEX:{asset.upper()}:{date_tag}",
                        "question": str(r2.get("question") or "")[:100],
                        "asset": asset.upper(),
                        "side": side,
                        "strike": round(k2, 4),
                        "wing_strikes": [round(k1, 4), round(k3, 4)],
                        "p_model": round(p_true, 5),
                        "tte_days": round(sf(r2.get("tte_days")), 2),
                        "fee_type": ft,
                        "entry_px": fill.eff_px,
                        "entry_px_15x": fill.eff_px_15x_stress,
                        "shares": fill.net_shares,
                        "notional_usd": fill.spent_usd,
                        "edge_bps": round((p_true - fill.eff_px) * 10000.0, 1),
                        "edge_15x_bps": round((p_true - fill.eff_px_15x_stress) * 10000.0, 1),
                        "obi": round(bk.top_k_obi(), 3),
                    }
                    if best is None or cand["edge_bps"] > best["edge_bps"]:
                        best = cand

        # PCL-135: 0%-fee `POST_ONLY_MAKER` convexity butterfly leg (`LOG_STRIKE_PROBIT_CONVEXITY_MAKER_RV`)
        # Captures 300+ bps interior-strike convexity dislocations blocked by `crypto_fees_v2` taker drag
        # and powers strict `maker_only=True` live canary graduation (immune to taker FOK spread bleed).
        if best is None or best.get("execution_mode") == "POST_ONLY_MAKER" or maker_only:
            maker_min_edge = max(0.030, float(min_edge) * 0.75)
            for side, p_true, bk in (("YES", p2_hat, r2["yes_book"]), ("NO", 1.0 - p2_hat, r2["no_book"])):
                if not bk.bids or not bk.asks or bk.spread > 0.045 or not (0.12 <= bk.best_bid <= 0.88):
                    continue
                tk = canonical_tick_size(bk.best_bid)
                cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
                lim_px, _ = snap_price_to_tick(min(0.88, bk.best_ask - tk, p_true - maker_min_edge, cand_px), "BUY", tk)
                if lim_px < 0.12 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
                    continue
                edge_m = p_true - lim_px
                if edge_m < maker_min_edge or edge_m > max_edge_sanity:
                    continue
                notional_m = upk_fractional_kelly_notional(
                    p_model=p_true,
                    eff_price=lim_px,
                    nav_usd=nav_usd,
                    kelly_fraction=0.25,
                    prob_uncertainty_se=0.025,
                    max_single_clip_pct=0.035,
                    factor_headroom_usd=factor_headroom_usd,
                )
                sh_m = round(notional_m / lim_px, 4)
                if sh_m < MIN_ORDER_SHARES:
                    continue
                eff_15x_m = round(min(0.92, lim_px + 0.005), 5)
                if (p_true - eff_15x_m) <= 0.005:
                    continue
                cand_m = {
                    "track": "T4B_STRIKE_LADDER_CONVEXITY_RV",
                    "sub_engine": "LOG_STRIKE_PROBIT_CONVEXITY_MAKER_RV",
                    "execution_mode": "POST_ONLY_MAKER",
                    "market_id": str(r2["market_id"]),
                    "cluster_id": f"CONVEX:{asset.upper()}:{date_tag}",
                    "factor_key": f"CONVEX:{asset.upper()}:{date_tag}",
                    "question": str(r2.get("question") or "")[:100],
                    "asset": asset.upper(),
                    "side": side,
                    "strike": round(k2, 4),
                    "wing_strikes": [round(k1, 4), round(k3, 4)],
                    "p_model": round(p_true, 5),
                    "tte_days": round(sf(r2.get("tte_days")), 2),
                    "fee_type": "zero_fee_maker",
                    "limit_px": lim_px,
                    "entry_px": lim_px,
                    "entry_px_15x": eff_15x_m,
                    "shares": sh_m,
                    "notional_usd": round(sh_m * lim_px, 4),
                    "edge_bps": round(edge_m * 10000.0, 1),
                    "edge_15x_bps": round((p_true - eff_15x_m) * 10000.0, 1),
                    "quote_ttl_sec": 1800.0,
                    "cancel_on_mid_drop": 0.020,
                    "obi": round(bk.top_k_obi(), 3),
                }
                if best is None or cand_m["edge_bps"] > best["edge_bps"]:
                    best = cand_m
    return best


def evaluate_t4c_midrange_deribit_iv_skew(
    *,
    market_id: str,
    asset: str,
    question: str,
    spot: float,
    strike: float,
    iv_annual: float,
    tte_days: float,
    direction: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.040,
    max_edge_sanity: float = 0.25,
    strike_hi: Optional[float] = None,
    expiry_date_tag: str = "",
    iv_slope_d_sigma_dK: Optional[float] = None,
    iv_smile_lo: Optional[float] = None,
    iv_smile_hi: Optional[float] = None,
    smile_dk_usd: Optional[float] = None,
    iv_hi_annual: Optional[float] = None,
    iv_hi_slope_d_sigma_dK: Optional[float] = None,
    iv_hi_smile_lo: Optional[float] = None,
    iv_hi_smile_hi: Optional[float] = None,
    hi_smile_dk_usd: Optional[float] = None,
    bl_skew_weight: float = 1.0,
    bl_skew_max_abs: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """
    `T4C_MIDRANGE_DERIBIT_IV_SKEW` — Belly (`0.18–0.85`) Deribit Smile-IV Pricing (YES & NO!).
    Strictly expiry digitals and range buckets (no touch-barrier jump traps). Applies exact
    Breeden-Litzenberger digital skew adjustment:
      `P(S_T > K) = N(d2) - (S * norm_pdf(d1) * sqrt(T)) * (dsigma/dK)`
    or centered vanilla call-spread finite difference:
      `P_fd(S_T > K) = (C(K - dK, iv_lo) - C(K + dK, iv_hi)) / (2 * dK)`
    Evaluates BOTH `iv * 1.05` and `iv / 1.05` and uses the WORST-CASE (conservative lower bound)
    probability for the chosen side so volatility error is penalized symmetrically on BOTH YES and NO!
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if not (0.5 <= tte_days <= 14.0) or volume_usd < 2000.0:
        return None
    if spot <= 0.0 or strike <= 0.0 or iv_annual <= 0.05:
        return None

    t_yr = max(1e-5, tte_days / 365.0)
    rt_t = math.sqrt(t_yr)
    w_eff = max(0.0, min(1.0, float(bl_skew_weight)))
    cap_eff = max(0.0, float(bl_skew_max_abs)) if bl_skew_max_abs is not None else None

    def _digital_above_prob(
        k_val: float,
        sig_base: float,
        mult: float,
        slope: Optional[float],
        sm_lo: Optional[float],
        sm_hi: Optional[float],
        dk_val: Optional[float],
    ) -> float:
        sig = max(0.05, float(sig_base) * mult)
        sig_rt = max(1e-9, sig * rt_t)
        d2 = (math.log(spot / k_val) - 0.5 * sig * sig * t_yr) / sig_rt
        p_flat_m = norm_cdf(d2)
        if (
            sm_lo is not None
            and sm_hi is not None
            and dk_val is not None
            and float(dk_val) > 0.0
            and (k_val - float(dk_val)) > 0.0
            and float(sm_lo) > 0.01
            and float(sm_hi) > 0.01
        ):
            dk_f = float(dk_val)
            sig_lo = max(0.05, float(sm_lo) * mult)
            sig_hi = max(0.05, float(sm_hi) * mult)
            p_fd = (
                _bs_call_r0(spot, k_val - dk_f, t_yr, sig_lo)
                - _bs_call_r0(spot, k_val + dk_f, t_yr, sig_hi)
            ) / (2.0 * dk_f)
            p_raw = max(0.0, min(1.0, p_fd))
        else:
            d1 = d2 + sig_rt
            slope_eff = float(slope) if slope is not None else 0.0
            bs_vega = spot * norm_pdf(d1) * rt_t
            p_raw = max(0.0, min(1.0, p_flat_m - bs_vega * slope_eff))
        if w_eff >= 1.0 and cap_eff is None:
            return p_raw
        adj = (p_raw - p_flat_m) * w_eff
        if cap_eff is not None:
            adj = max(-cap_eff, min(cap_eff, adj))
        return max(0.0, min(1.0, p_flat_m + adj))

    is_range = strike_hi is not None and strike_hi > strike
    hi_sig_base = float(iv_hi_annual) if (iv_hi_annual is not None and float(iv_hi_annual) > 0.05) else iv_annual
    hi_slope_eff = (
        iv_hi_slope_d_sigma_dK
        if iv_hi_slope_d_sigma_dK is not None
        else (iv_slope_d_sigma_dK if (iv_hi_smile_lo is None and iv_hi_smile_hi is None) else None)
    )

    p_yes_vals: List[float] = []
    for mult in (1.0, 1.05, 1.0 / 1.05):
        if is_range:
            p_abv_lo = _digital_above_prob(
                strike, iv_annual, mult, iv_slope_d_sigma_dK, iv_smile_lo, iv_smile_hi, smile_dk_usd
            )
            p_abv_hi = _digital_above_prob(
                float(strike_hi), hi_sig_base, mult, hi_slope_eff, iv_hi_smile_lo, iv_hi_smile_hi, hi_smile_dk_usd
            )
            pv = max(0.0, min(1.0, p_abv_lo - p_abv_hi))
        elif direction.upper() == "UP":
            pv = _digital_above_prob(
                strike, iv_annual, mult, iv_slope_d_sigma_dK, iv_smile_lo, iv_smile_hi, smile_dk_usd
            )
        else:
            p_abv = _digital_above_prob(
                strike, iv_annual, mult, iv_slope_d_sigma_dK, iv_smile_lo, iv_smile_hi, smile_dk_usd
            )
            pv = max(0.0, min(1.0, 1.0 - p_abv))
        p_yes_vals.append(pv)

    # Flat unadjusted N(d2) reference at mult=1.0 for exact `skew_adj_bps` accounting
    if is_range:
        p_yes_flat = max(
            0.0,
            min(
                1.0,
                _digital_above_prob(strike, iv_annual, 1.0, 0.0, None, None, None)
                - _digital_above_prob(float(strike_hi), hi_sig_base, 1.0, 0.0, None, None, None),
            ),
        )
    elif direction.upper() == "UP":
        p_yes_flat = _digital_above_prob(strike, iv_annual, 1.0, 0.0, None, None, None)
    else:
        p_yes_flat = max(0.0, min(1.0, 1.0 - _digital_above_prob(strike, iv_annual, 1.0, 0.0, None, None, None)))

    if iv_slope_d_sigma_dK is not None:
        slope_rec = float(iv_slope_d_sigma_dK)
    elif (
        iv_smile_lo is not None
        and iv_smile_hi is not None
        and smile_dk_usd is not None
        and float(smile_dk_usd) > 0.0
    ):
        slope_rec = (float(iv_smile_hi) - float(iv_smile_lo)) / (2.0 * float(smile_dk_usd))
    else:
        slope_rec = 0.0

    p_yes_cons = min(p_yes_vals)
    p_no_cons = 1.0 - max(p_yes_vals)
    p_yes_mid = p_yes_vals[0]

    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="crypto"
    )
    best: Optional[Dict[str, Any]] = None
    for side, p_cons, p_mid, p_flat in (
        ("YES", p_yes_cons, p_yes_mid, p_yes_flat),
        ("NO", p_no_cons, 1.0 - p_yes_mid, 1.0 - p_yes_flat),
    ):
        bk = yes_book if side == "YES" else no_book
        if not bk.bids or not bk.asks or not (0.18 <= bk.best_ask <= 0.85):
            continue
        eff_ask, _ = compute_buy_effective_price(bk.best_ask + 0.0015, fee_rate=rate, fee_exponent=exp)
        edge_cons = p_cons - eff_ask
        if edge_cons < min_edge or (p_mid - eff_ask) > max_edge_sanity:
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_cons,
            eff_price=eff_ask,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.020,
            max_single_clip_pct=0.04,
            factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.86, p_cons - 0.03))
        if fill.filled and (p_cons - fill.eff_px) >= min_edge:
            _exp_tag = str(expiry_date_tag or "").strip()[:10] or f"T{max(1, int(round(tte_days)))}D"
            cand = {
                "track": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "sub_engine": "DERIBIT_SMILE_MIDRANGE_BELLY",
                "market_id": str(market_id),
                "cluster_id": f"DER_SKEW:{asset.upper()}:{_exp_tag}",
                "factor_key": f"DER_SKEW:{asset.upper()}",
                "question": question[:100],
                "asset": asset.upper(),
                "side": side,
                "p_model": round(p_cons, 5),
                "p_mid_iv": round(p_mid, 5),
                "iv_annual": round(iv_annual, 4),
                "iv_slope_d_sigma_dK": round(slope_rec, 10),
                "skew_adj_bps": round((p_mid - p_flat) * 10000.0, 1),
                "spot": round(spot, 4),
                "strike": round(strike, 4),
                "strike_hi": round(float(strike_hi), 4) if strike_hi is not None else None,
                "tte_days": round(tte_days, 2),
                "fee_type": ft,
                "entry_px": fill.eff_px,
                "entry_px_15x": fill.eff_px_15x_stress,
                "shares": fill.net_shares,
                "notional_usd": fill.spent_usd,
                "edge_bps": round((p_cons - fill.eff_px) * 10000.0, 1),
                "edge_15x_bps": round((p_cons - fill.eff_px_15x_stress) * 10000.0, 1),
                "obi": round(bk.top_k_obi(), 3),
            }
            if best is None or cand["edge_bps"] > best["edge_bps"]:
                best = cand
    if best is not None:
        return best

    # PCL-070: `0%`-fee `POST_ONLY_MAKER` fallback when `crypto_fees_v2` taker drag blocks T4C sweep
    # while resting at top-of-book bid captures `>= 320 bps` clean Deribit IV-smile edge.
    maker_min_edge = max(0.032, float(min_edge) * 0.72)
    for side, p_cons, p_mid, p_flat in (
        ("YES", p_yes_cons, p_yes_mid, p_yes_flat),
        ("NO", p_no_cons, 1.0 - p_yes_mid, 1.0 - p_yes_flat),
    ):
        bk = yes_book if side == "YES" else no_book
        if not bk.bids or not bk.asks or bk.spread > 0.05 or not (0.18 <= bk.best_bid <= 0.85):
            continue
        tk = canonical_tick_size(bk.best_bid)
        cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
        lim_px, _ = snap_price_to_tick(min(0.85, bk.best_ask - tk, p_cons - maker_min_edge, cand_px), "BUY", tk)
        if lim_px < 0.18 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
            continue
        edge_m = p_cons - lim_px
        if edge_m < maker_min_edge or (p_mid - lim_px) > max_edge_sanity:
            continue
        notional_m = upk_fractional_kelly_notional(
            p_model=p_cons,
            eff_price=lim_px,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.020,
            max_single_clip_pct=0.04,
            factor_headroom_usd=factor_headroom_usd,
        )
        sh_m = round(notional_m / lim_px, 4)
        if sh_m < MIN_ORDER_SHARES:
            continue
        _exp_tag = str(expiry_date_tag or "").strip()[:10] or f"T{max(1, int(round(tte_days)))}D"
        eff_15x_m = round(min(0.88, lim_px + 0.005), 5)
        cand_m = {
            "track": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "sub_engine": "DERIBIT_SMILE_MIDRANGE_MAKER",
            "execution_mode": "POST_ONLY_MAKER",
            "market_id": str(market_id),
            "cluster_id": f"DER_SKEW:{asset.upper()}:{_exp_tag}",
            "factor_key": f"DER_SKEW:{asset.upper()}",
            "question": question[:100],
            "asset": asset.upper(),
            "side": side,
            "p_model": round(p_cons, 5),
            "p_mid_iv": round(p_mid, 5),
            "iv_annual": round(iv_annual, 4),
            "iv_slope_d_sigma_dK": round(slope_rec, 10),
            "skew_adj_bps": round((p_mid - p_flat) * 10000.0, 1),
            "spot": round(spot, 4),
            "strike": round(strike, 4),
            "strike_hi": round(float(strike_hi), 4) if strike_hi is not None else None,
            "tte_days": round(tte_days, 2),
            "fee_type": "zero_fee_maker",
            "limit_px": lim_px,
            "entry_px": lim_px,
            "entry_px_15x": eff_15x_m,
            "shares": sh_m,
            "notional_usd": round(sh_m * lim_px, 4),
            "edge_bps": round(edge_m * 10000.0, 1),
            "edge_15x_bps": round((p_cons - eff_15x_m) * 10000.0, 1),
            "quote_ttl_sec": 300.0,
            "cancel_on_mid_drop": 0.020,
            "obi": round(bk.top_k_obi(), 3),
        }
        if best is None or cand_m["edge_bps"] > best["edge_bps"]:
            best = cand_m
    return best



def evaluate_t4d_favorite_longshot_bias_no(
    *,
    event_id: str,
    title: str,
    neg_risk: bool,
    neg_risk_augmented: bool,
    outcomes_data: Sequence[Dict[str, Any]],  # [{"market_id","question","yes_book","no_book","volume_usd","tte_days","fees_enabled","fee_type"}]
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    gamma_flb: float = 1.12,
    min_overround: float = 1.025,
    min_edge: float = 0.018,
) -> Optional[Dict[str, Any]]:
    """
    `T4D_FAVORITE_LONGSHOT_BIAS_NO` — Closed Multi-Outcome NegRisk Power-Law De-Vig Tail `BUY NO`.
    On closed NegRisk slates (`4 <= N <= 25`, `0.5d <= TTE <= 21d`, `sum(YES_mid) >= 1.025`),
    power-law de-vigging `p_fair_i = p_norm_i^gamma / sum(p_norm_j^gamma)` isolates retail-overpriced
    `4c–16c` lottery tails (`0.84 <= NO_ask <= 0.96`) and buys `NO` on the best tail (`<= 1` per event).
    """
    if not neg_risk or neg_risk_augmented:
        return None
    n = len(outcomes_data)
    if n < 4 or n > 25:
        return None
    if any(str(o.get("market_id")) in FROZEN_KMIA_MARKET_IDS for o in outcomes_data):
        return None
    mids: List[float] = []
    for o in outcomes_data:
        yb = o.get("yes_book")
        nb = o.get("no_book")
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            return None
        if not yb.bids or not yb.asks or yb.spread > 0.06:
            return None
        mids.append(max(0.005, min(0.995, yb.midpoint)))
    mid_sum = sum(mids)
    if mid_sum < min_overround or mid_sum > 1.35:
        return None

    p_norms = [m / mid_sum for m in mids]
    p_pow = [p ** float(gamma_flb) for p in p_norms]
    pow_sum = sum(p_pow)
    if pow_sum <= 1e-9:
        return None
    p_fairs = [p / pow_sum for p in p_pow]

    best: Optional[Dict[str, Any]] = None
    for o, p_fair_yes in zip(outcomes_data, p_fairs):
        tte_d = sf(o.get("tte_days"))
        vol = sf(o.get("volume_usd"))
        nb: L2BookSnapshot = o["no_book"]
        if not (0.5 <= tte_d <= 30.0) or vol < 1000.0:
            continue
        if not nb.bids or not nb.asks or not (0.84 <= nb.best_ask <= 0.96):
            continue
        p_no = max(0.0, min(0.992, 1.0 - p_fair_yes))
        rate, exp, _, ft = resolve_canonical_fee_params(
            fees_enabled=o.get("fees_enabled"), fee_type=o.get("fee_type"), category="general"
        )
        eff_ask, _ = compute_buy_effective_price(nb.best_ask + 0.0015, fee_rate=rate, fee_exponent=exp)
        edge = p_no - eff_ask
        if edge < min_edge or edge > 0.14:
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_no,
            eff_price=eff_ask,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.015,
            max_single_clip_pct=0.04,
            factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(nb, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.965, p_no - 0.012))
        if fill.filled and (p_no - fill.eff_px) >= min_edge:
            cand = {
                "track": "T4D_FAVORITE_LONGSHOT_BIAS_NO",
                "sub_engine": "NEGRISK_FLB_POWER_DEVIG_NO",
                "market_id": str(o["market_id"]),
                "event_id": str(event_id),
                "cluster_id": f"FLB_NR:{event_id}",
                "factor_key": f"FLB_NR:{event_id}",
                "question": str(o.get("question") or title)[:100],
                "side": "NO",
                "n_outcomes": n,
                "slate_mid_sum": round(mid_sum, 4),
                "p_model": round(p_no, 5),
                "tte_days": round(tte_d, 2),
                "fee_type": ft,
                "entry_px": fill.eff_px,
                "entry_px_15x": fill.eff_px_15x_stress,
                "shares": fill.net_shares,
                "notional_usd": fill.spent_usd,
                "edge_bps": round((p_no - fill.eff_px) * 10000.0, 1),
                "edge_15x_bps": round((p_no - fill.eff_px_15x_stress) * 10000.0, 1),
                "obi": round(nb.top_k_obi(), 3),
            }
            if best is None or cand["edge_bps"] > best["edge_bps"]:
                best = cand
    return best




_T4D_SUBJECTIVE_BLOCK_WORDS: Tuple[str, ...] = (
    "disputed", "subjective", "announced by", "rumor", "any time", "sports",
    "nfl", "nba", "nhl", "mlb", "ufc", "soccer", "football", "basketball", "tennis",
)
_T4D_ALLOWED_LOW_FEE_TYPES: frozenset[str] = frozenset({
    "", "none", "zero_fee", "zero_fees",
    "crypto_fees", "crypto_fees_v2",
    "politics_fees", "culture_fees", "mentions_fees", "economics_fees",
    "weather_fees", "weather_fees_v2",
})


def evaluate_t4d_maker_tail_no(
    *,
    event_id: str,
    market_id: str,
    question: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    tte_days: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    uma_status: str = "",
    recent_price_delta_5m: Optional[float] = None,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    longshot_haircut: float = 0.80,
    min_edge: float = 0.010,
    max_tte_days: float = 30.0,
) -> Optional[Dict[str, Any]]:
    """
    `T4D_FAVORITE_LONGSHOT_BIAS_NO` (`POST_ONLY_MAKER` Upgrade) — 0%-Fee Retail Tail-NO Harvester.
    Exploits Polymarket's documented sub-$0.10 retail longshot bias (`~19c/$1` overpayment) by
    resting `0%`-fee `postOnly` NO bids (`$0.910–$0.970`) across calm, clear-rule `0%`/`1%`-fee
    Geopolitics, Politics, Economics, Culture, Mentions, and Crypto markets (`<= 30d` TTE):
      - Strictly excludes `KMIA` (`D-001`), `disputed`, `5%`-fee sports/elections, and subjective wording.
      - Enforces calm-book & flow-toxicity veto (`spread <= 5c`, `obi >= -0.25`, `5m delta >= -1.5c`).
      - Sizes conservatively (`<= 2.0%` NAV per clip, `<= 1` per event, `>= 5` shares) with cancel-on-rally
        (`2c` YES jump) and early profit recycle at `$0.990`.
    """
    mid_s = str(market_id or "")
    ql = str(question or "").lower()
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or "kmia" in ql or "miami" in ql:
        return None
    if str(uma_status or "").strip().lower() == "disputed":
        return None
    if any(w in ql for w in _T4D_SUBJECTIVE_BLOCK_WORDS):
        return None
    if not (0.5 <= float(tte_days) <= float(max_tte_days)) or float(volume_usd) < 2500.0:
        return None
    ft_low = str(fee_type or "").strip().lower()
    if fees_enabled is True and ft_low not in _T4D_ALLOWED_LOW_FEE_TYPES:
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    if yes_book.spread > 0.05 or no_book.spread > 0.05:
        return None
    y_mid = yes_book.midpoint
    if not (0.025 <= y_mid <= 0.095):
        return None
    if not (0.905 <= no_book.best_bid <= 0.970):
        return None
    if no_book.best_ask <= no_book.best_bid + 1e-9:
        return None
    obi = no_book.top_k_obi()
    if obi < -0.25:
        return None
    if recent_price_delta_5m is not None and float(recent_price_delta_5m) < -0.015:
        return None

    tk = canonical_tick_size(no_book.best_bid)
    # Post strictly passive (at best NO bid, or 1 tick inside spread if spread >= 2 ticks and <= 0.970)
    raw_bid = no_book.best_bid + tk if (no_book.best_ask - no_book.best_bid) >= (2.0 * tk - 1e-9) else no_book.best_bid
    limit_px, _ = snap_price_to_tick(min(0.970, raw_bid, no_book.best_ask - tk), "BUY", tk)
    if not (0.910 <= limit_px <= 0.970):
        return None

    # Conservative retail longshot-bias fair NO prob (`18%–20%` discount on retail sub-10c YES flow)
    p_no_fair = max(0.0, min(0.992, 1.0 - (y_mid * float(longshot_haircut))))
    edge = p_no_fair - limit_px
    if edge < float(min_edge) or edge > 0.08:
        return None

    # Strict tail-risk sizing: `<= 2.0%` NAV per market (respecting 5-share Polymarket min lot)
    max_clip_u = max(0.0, float(nav_usd) * 0.020)
    if factor_headroom_usd is not None:
        max_clip_u = min(max_clip_u, max(0.0, float(factor_headroom_usd)))
    notional = upk_fractional_kelly_notional(
        p_model=p_no_fair,
        eff_price=limit_px,
        nav_usd=nav_usd,
        kelly_fraction=0.20,
        prob_uncertainty_se=0.012,
        max_single_clip_pct=0.020,
        factor_headroom_usd=max_clip_u,
    )
    sh = round(notional / limit_px, 4)
    if sh < MIN_ORDER_SHARES:
        return None
    eff_15x = round(min(0.985, limit_px + 0.004), 5)
    return {
        "track": "T4D_FAVORITE_LONGSHOT_BIAS_NO",
        "sub_engine": "FLB_POST_ONLY_MAKER_TAIL_NO",
        "execution_mode": "POST_ONLY_MAKER",
        "market_id": mid_s,
        "event_id": str(event_id),
        "cluster_id": f"FLB_NR:{event_id}",
        "factor_key": f"FLB_NR:{event_id}",
        "question": str(question)[:100],
        "side": "NO",
        "yes_mid": round(y_mid, 4),
        "p_model": round(p_no_fair, 5),
        "tte_days": round(float(tte_days), 2),
        "fee_type": "zero_fee_maker",
        "limit_px": limit_px,
        "entry_px": limit_px,
        "entry_px_15x": eff_15x,
        "shares": sh,
        "notional_usd": round(sh * limit_px, 4),
        "edge_bps": round(edge * 10000.0, 1),
        "edge_15x_bps": round((p_no_fair - eff_15x) * 10000.0, 1),
        "quote_ttl_sec": 3600.0,
        "cancel_on_mid_drop": 0.020,
        "early_recycle_bid_px": 0.990,
        "obi": round(obi, 3),
    }


def evaluate_t4b_calendar_monotone_maker_rv(
    *,
    event_id: str,
    rungs: Sequence[Dict[str, Any]],  # [{"market_id","question","tte_days","yes_book","no_book","volume_usd","fees_enabled","fee_type"}]
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.015,
    max_tte_days: float = 30.0,
) -> Optional[Dict[str, Any]]:
    """
    `T4B_STRIKE_LADDER_CONVEXITY_RV` (`CALENDAR_MONOTONE_MAKER_RV` Sub-Engine) —
    Pure Polymarket-Only `0%`-Fee `postOnly` Maker Calendar/Deadline Monotonicity RV.
    On cumulative `"by <date>?"` deadline ladders (`0%`-fee Geopolitics or `1%`-fee Macro/Crypto,
    `t1 < t2`, `t1 <= 30d` TTE): `P(YES by t1) <= P(YES by t2)` mathematically, so
    `P(NO by t1) >= 1 - P(YES by t2)`. Whenever an earlier rung trades above or crowds a later
    rung (`yes_mid_1 >= yes_mid_2 + 0.012` OR `no_bid_1 + yes_ask_2 <= 0.980`), posts a `0%`-fee
    `postOnly` NO bid on the overpriced earlier deadline with early `$0.990` recycle.
    """
    valid = []
    for r in rungs:
        mid_r = str(r.get("market_id") or "")
        if not mid_r or mid_r in FROZEN_KMIA_MARKET_IDS:
            continue
        tte_d = sf(r.get("tte_days"))
        vol = sf(r.get("volume_usd"))
        yb, nb = r.get("yes_book"), r.get("no_book")
        if tte_d < 0.5 or vol < 2000.0:
            continue
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            continue
        if not yb.bids or not yb.asks or not nb.bids or not nb.asks:
            continue
        if yb.spread > 0.05 or nb.spread > 0.05:
            continue
        ft_low = str(r.get("fee_type") or "").strip().lower()
        if r.get("fees_enabled") is True and ft_low not in _T4D_ALLOWED_LOW_FEE_TYPES:
            continue
        valid.append((tte_d, r))
    if len(valid) < 2:
        return None
    valid.sort(key=lambda x: x[0])

    best: Optional[Dict[str, Any]] = None
    for i in range(len(valid) - 1):
        tte_1, r1 = valid[i]
        if tte_1 > float(max_tte_days):
            continue
        yb1: L2BookSnapshot = r1["yes_book"]
        nb1: L2BookSnapshot = r1["no_book"]
        if not (0.15 <= nb1.best_bid <= 0.975) or nb1.best_ask <= nb1.best_bid + 1e-9:
            continue
        # Compare against the tightest valid later deadline (`t2 >= t1 + 1.0d`)
        for j in range(i + 1, len(valid)):
            tte_2, r2 = valid[j]
            if (tte_2 - tte_1) < 1.0:
                continue
            yb2: L2BookSnapshot = r2["yes_book"]
            # Cumulative monotonicity bound: P(YES by t1) <= P(YES by t2) -> P(NO by t1) >= 1 - P(YES by t2)
            violation = yb1.midpoint - yb2.midpoint
            box_sum = nb1.best_bid + yb2.best_ask
            if violation < 0.012 and box_sum > 0.980:
                continue
            tk = canonical_tick_size(nb1.best_bid)
            lim_px, _ = snap_price_to_tick(min(0.975, nb1.best_bid, nb1.best_ask - tk), "BUY", tk)
            p_no_bound = max(0.05, min(0.990, 1.0 - yb2.midpoint))
            edge = p_no_bound - lim_px
            if edge < float(min_edge) or edge > 0.18:
                continue
            notional = upk_fractional_kelly_notional(
                p_model=p_no_bound,
                eff_price=lim_px,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.018,
                max_single_clip_pct=0.030,
                factor_headroom_usd=factor_headroom_usd,
            )
            sh = round(notional / lim_px, 4)
            if sh < MIN_ORDER_SHARES:
                continue
            eff_15x = round(min(0.985, lim_px + 0.004), 5)
            cand = {
                "track": "T4B_STRIKE_LADDER_CONVEXITY_RV",
                "sub_engine": "CALENDAR_MONOTONE_MAKER_RV",
                "execution_mode": "POST_ONLY_MAKER",
                "market_id": str(r1["market_id"]),
                "event_id": str(event_id),
                "later_market_id": str(r2["market_id"]),
                "cluster_id": f"CONVEX:CAL:{event_id}",
                "factor_key": f"CONVEX:CAL:{event_id}",
                "question": str(r1.get("question") or "")[:100],
                "side": "NO",
                "p_model": round(p_no_bound, 5),
                "tte_days": round(tte_1, 2),
                "later_tte_days": round(tte_2, 2),
                "calendar_box_sum": round(box_sum, 4),
                "fee_type": "zero_fee_maker",
                "limit_px": lim_px,
                "entry_px": lim_px,
                "entry_px_15x": eff_15x,
                "shares": sh,
                "notional_usd": round(sh * lim_px, 4),
                "edge_bps": round(edge * 10000.0, 1),
                "edge_15x_bps": round((p_no_bound - eff_15x) * 10000.0, 1),
                "quote_ttl_sec": 3600.0,
                "cancel_on_mid_drop": 0.020,
                "early_recycle_bid_px": 0.990,
                "obi": round(nb1.top_k_obi(), 3),
            }
            if best is None or cand["edge_bps"] > best["edge_bps"]:
                best = cand
    return best


def evaluate_t3c_sibling_liquidity_vacuum(
    *,
    event_id: str,
    date_tag: str,
    market_id: str,
    question: str,
    mid_prev: float,
    yes_book: L2BookSnapshot,
    sibling_abs_deltas: Sequence[float],
    volume_usd: float,
    tte_days: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_drop: float = 0.08,
    max_sibling_median_delta: float = 0.015,
    min_edge: float = 0.045,
) -> Optional[Dict[str, Any]]:
    """
    `T3C_SIBLING_LIQUIDITY_VACUUM` — Event-Sibling Dislocation Snapback (`HOLD_TO_SETTLEMENT`).
    Upgrades single-market liquidity-shock snapback (`P3`) by requiring `>= 2` sibling markets in the
    SAME multi-market event to remain calm (`median |delta| < 1.5c`), filtering out true news shocks.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if not (0.5 <= tte_days <= 14.0) or volume_usd < 2000.0:
        return None
    if not yes_book.bids or not yes_book.asks or yes_book.spread > 0.06:
        return None
    if mid_prev < 0.25 or mid_prev > 0.94:
        return None
    if not (0.15 <= yes_book.best_ask <= 0.82):
        return None
    drop = mid_prev - yes_book.midpoint
    if drop < min_drop or drop > 0.35:
        return None
    sibs = sorted(abs(sf(d)) for d in sibling_abs_deltas)
    if len(sibs) < 2:
        return None
    med_sib = sibs[len(sibs) // 2]
    if med_sib > max_sibling_median_delta:
        return None

    p_model = max(0.10, min(0.92, mid_prev - 0.025))
    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="general"
    )
    eff_ask, _ = compute_buy_effective_price(yes_book.best_ask + 0.002, fee_rate=rate, fee_exponent=exp)
    if (p_model - eff_ask) < min_edge:
        return None

    notional = upk_fractional_kelly_notional(
        p_model=p_model,
        eff_price=eff_ask,
        nav_usd=nav_usd,
        kelly_fraction=0.25,
        prob_uncertainty_se=0.030,
        max_single_clip_pct=0.04,
        factor_headroom_usd=factor_headroom_usd,
    )
    fill = simulate_l2_buy_sweep(yes_book, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.84, p_model - 0.025))
    if not fill.filled or (p_model - fill.eff_px) < min_edge:
        return None

    return {
        "track": "T3C_SIBLING_LIQUIDITY_VACUUM",
        "sub_engine": "EVENT_SIBLING_VACUUM_SNAPBACK",
        "market_id": str(market_id),
        "event_id": str(event_id),
        "cluster_id": f"VACUUM:{event_id}:{date_tag}",
        "factor_key": f"VACUUM:{event_id}",
        "question": question[:100],
        "side": "YES",
        "mid_prev": round(mid_prev, 4),
        "drop_cents": round(drop * 100.0, 2),
        "sibling_med_delta_cents": round(med_sib * 100.0, 2),
        "n_calm_siblings": len(sibs),
        "p_model": round(p_model, 5),
        "tte_days": round(tte_days, 2),
        "fee_type": ft,
        "entry_px": fill.eff_px,
        "entry_px_15x": fill.eff_px_15x_stress,
        "shares": fill.net_shares,
        "notional_usd": fill.spent_usd,
        "edge_bps": round((p_model - fill.eff_px) * 10000.0, 1),
        "edge_15x_bps": round((p_model - fill.eff_px_15x_stress) * 10000.0, 1),
        "obi": round(yes_book.top_k_obi(), 3),
    }


def evaluate_t4e_sports_heavy_fav_maker(
    *,
    market_id: str,
    event_id: str,
    question: str,
    team_name: str,
    p_sharp: float,
    game_state: str,
    three_way: bool,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_fav_prob: float = 0.76,
    min_maker_edge: float = 0.020,
) -> Optional[Dict[str, Any]]:
    """
    `T4E_SPORTS_HEAVY_FAV_MAKER` — Strictly 2-Way Heavy-Favorite (`p_sharp >= 0.76`) `0%`-Fee Pre-Game
    Passive Maker. Exploits retail underdog overbetting in NBA/NHL/NFL/NCAAB/CFB while paying `0%`
    maker fees and cancelling resting bids cleanly at `T-120s` before tipoff.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or three_way or game_state != "PREGAME":
        return None
    if volume_usd < 3000.0:
        return None
    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="sports"
    )
    for side, p_true, bk in (("YES", p_sharp, yes_book), ("NO", 1.0 - p_sharp, no_book)):
        if p_true < min_fav_prob or p_true > 0.96:
            continue
        if not bk.bids or not bk.asks or bk.l1_ask_usd() < 20.0:
            continue
        lim_raw = min(bk.best_ask - canonical_tick_size(bk.best_ask), p_true - min_maker_edge)
        if lim_raw < max(0.68, bk.best_bid - 0.01):
            continue
        lim_px, _ = snap_price_to_tick(lim_raw, "BUY")
        if lim_px >= bk.best_ask or (p_true - lim_px) < min_maker_edge:
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_true,
            eff_price=lim_px,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.015,
            max_single_clip_pct=0.05,
            factor_headroom_usd=factor_headroom_usd,
        )
        if notional < MIN_ORDER_SHARES * lim_px:
            continue
        queue_ahead = sum(sz for px, sz in bk.bids if px >= lim_px - 1e-9)
        return {
            "track": "T4E_SPORTS_HEAVY_FAV_MAKER",
            "execution_mode": "PREGAME_PASSIVE_MAKER",
            "market_id": str(market_id),
            "cluster_id": f"HFAV:{event_id}",
            "factor_key": f"HFAV:{event_id}",
            "question": question[:100],
            "team": team_name,
            "side": side,
            "p_model": round(p_true, 5),
            "fee_type": ft,
            "limit_px": lim_px,
            "entry_px": lim_px,
            "entry_px_15x": round(min(0.99, lim_px + 0.005), 5),
            "shares": round(notional / lim_px, 4),
            "notional_usd": round(notional, 2),
            "queue_ahead_shares": round(queue_ahead, 2),
            "edge_bps": round((p_true - lim_px) * 10000.0, 1),
            "obi": round(bk.top_k_obi(), 3),
        }
    return None


def evaluate_t4f_live_scoreboard_winprob(
    *,
    league: str,
    market_id: str,
    event_id: str,
    question: str,
    outcome0_is_home: bool,
    home_score: int,
    away_score: int,
    period: int,
    clock_sec: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_model_prob: float = 0.82,
    min_edge: float = 0.045,
    pregame_p_home: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """
    `T4F_LIVE_SCOREBOARD_WINPROB` — In-Play Stern (1994) Brownian Scoreboard Win Probability.
    Strictly regulation periods (`1 <= period <= n_reg_periods`, no OT), `0.02 <= f_rem <= 0.45`,
    `clock_rem_total >= 45s`, `1.15x` variance safety buffer, pre-game strength drift adjustment
    (`pregame_p_home`, PCL-051), `p_stern >= 0.82`, and `|p - mid| <= 0.18` stalled-feed guard!
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    lg = str(league or "").strip().upper()
    params = STERN_LEAGUE_PARAMS.get(lg)
    if params is None or volume_usd < 5000.0:
        return None
    n_periods, period_sec, sigma_game = params
    if period < 1 or period > n_periods:
        return None
    clk = max(0.0, min(period_sec, float(clock_sec)))
    rem_sec = (n_periods - period) * period_sec + clk
    total_sec = n_periods * period_sec
    f_rem = rem_sec / max(1.0, total_sec)
    if rem_sec < 45.0 or not (0.02 <= f_rem <= 0.45):
        return None

    diff_home = float(home_score - away_score)
    if abs(diff_home) < 1e-6:
        return None
    p_home_win = stern_live_win_prob(
        score_diff=diff_home,
        frac_remaining=f_rem,
        sigma_game=sigma_game,
        sigma_safety_mult=1.15,
        pregame_p_home=pregame_p_home,
    )
    p_yes = p_home_win if outcome0_is_home else (1.0 - p_home_win)
    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="sports"
    )
    for side, p_true, bk in (("YES", p_yes, yes_book), ("NO", 1.0 - p_yes, no_book)):
        if p_true < min_model_prob:
            continue
        if not bk.bids or not bk.asks or bk.spread > 0.05:
            continue
        if not (0.72 <= bk.best_ask <= 0.93):
            continue
        if abs(p_true - bk.midpoint) > 0.18:
            continue
        eff_ask, _ = compute_buy_effective_price(bk.best_ask + 0.002, fee_rate=rate, fee_exponent=exp)
        edge = p_true - eff_ask
        if edge < min_edge:
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_true,
            eff_price=eff_ask,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.020,
            max_single_clip_pct=0.04,
            factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.94, p_true - 0.025))
        if fill.filled and (p_true - fill.eff_px) >= min_edge:
            return {
                "track": "T4F_LIVE_SCOREBOARD_WINPROB",
                "sub_engine": f"STERN_LIVE_{lg}",
                "market_id": str(market_id),
                "cluster_id": f"LIVE_WP:{lg}:{event_id}",
                "factor_key": f"LIVE_WP:{lg}:{event_id}",
                "question": question[:100],
                "league": lg,
                "side": side,
                "score": f"{home_score}-{away_score}",
                "period": int(period),
                "rem_sec": round(rem_sec, 1),
                "p_model": round(p_true, 5),
                "fee_type": ft,
                "entry_px": fill.eff_px,
                "entry_px_15x": fill.eff_px_15x_stress,
                "shares": fill.net_shares,
                "notional_usd": fill.spent_usd,
                "edge_bps": round((p_true - fill.eff_px) * 10000.0, 1),
                "edge_15x_bps": round((p_true - fill.eff_px_15x_stress) * 10000.0, 1),
                "obi": round(bk.top_k_obi(), 3),
            }
    return None


def evaluate_t4g_esports_bo3_math_rv(
    *,
    event_id: str,
    match_p_team0: float,
    sub_market_type: str,  # "HANDICAP_TEAM0_MINUS_1_5", "HANDICAP_TEAM1_MINUS_1_5", "TOTAL_OVER_2_5", "MAP1_WINNER", "MAP2_WINNER"
    market_id: str,
    question: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.035,
    max_edge_sanity: float = 0.18,
    map1_p_team0: Optional[float] = None,
    map2_p_team0: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """
    `T4G_ESPORTS_BO3_MATH_RV` — Pre-Match Esports Best-of-3 Internal Mathematical Relative Value.
    PCL-070 upgrades:
      1. Exact asymmetric Map 1 + Map 2 pricing when BOTH tight pre-match Map 1 & Map 2 books
         (`map1_p_team0`, `map2_p_team0`) are passed and satisfy the BO3 no-arbitrage bound
         (`p1*p2 - 0.04 <= match_p_team0 <= 1 - (1-p1)*(1-p2) + 0.04`), unlocking `P(Over 2.5) > 0.50`
         on asymmetric map-pick drafts (`p1*(1-p2) + (1-p1)*p2`)!
      2. Falls back to stationary cubic `P_match = q^2(3 - 2q)` for `MAP1_WINNER`, `MAP2_WINNER`, or
         when Map 1/Map 2 books are unavailable.
      3. Adds `0%`-fee `POST_ONLY_MAKER` fallback (`min_edge >= 0.025`, `spread <= 0.06`) when `5%`
         `sports_fees_v3` taker drag blocks direct sweeps.
    Caller MUST enforce pre-match (`game_start_ts > now_ts + 120s`) so in-play `1-0` series are excluded!
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if not (0.20 <= match_p_team0 <= 0.80) or volume_usd < 500.0:
        return None
    q = invert_bo3_match_prob(match_p_team0)
    if q is None:
        return None

    use_asym = False
    p1_v = sf(map1_p_team0, -1.0) if map1_p_team0 is not None else -1.0
    p2_v = sf(map2_p_team0, -1.0) if map2_p_team0 is not None else -1.0
    if 0.10 <= p1_v <= 0.90 and 0.10 <= p2_v <= 0.90:
        lo_bound = (p1_v * p2_v) - 0.04
        hi_bound = (1.0 - (1.0 - p1_v) * (1.0 - p2_v)) + 0.04
        if lo_bound <= match_p_team0 <= hi_bound:
            use_asym = True

    smt = str(sub_market_type or "").strip().upper()
    if smt == "HANDICAP_TEAM0_MINUS_1_5":
        p_out0 = (p1_v * p2_v) if use_asym else (q * q)
    elif smt == "HANDICAP_TEAM1_MINUS_1_5":
        p_out0 = (1.0 - ((1.0 - p1_v) * (1.0 - p2_v))) if use_asym else (1.0 - ((1.0 - q) * (1.0 - q)))
    elif smt == "TOTAL_OVER_2_5":
        p_out0 = (p1_v * (1.0 - p2_v) + (1.0 - p1_v) * p2_v) if use_asym else (2.0 * q * (1.0 - q))
    elif smt in ("MAP1_WINNER", "MAP2_WINNER"):
        p_out0 = q
        use_asym = False
    else:
        return None

    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="sports"
    )
    best: Optional[Dict[str, Any]] = None
    for side, p_true, bk in (("YES", p_out0, yes_book), ("NO", 1.0 - p_out0, no_book)):
        if not bk.bids or not bk.asks or not (0.15 <= bk.best_ask <= 0.92):
            continue
        eff_ask, _ = compute_buy_effective_price(bk.best_ask + 0.002, fee_rate=rate, fee_exponent=exp)
        edge = p_true - eff_ask
        if edge < min_edge or edge > max_edge_sanity:
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_true,
            eff_price=eff_ask,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.025,
            max_single_clip_pct=0.04,
            factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.93, p_true - 0.02))
        if fill.filled and min_edge <= (p_true - fill.eff_px) <= max_edge_sanity:
            cand = {
                "track": "T4G_ESPORTS_BO3_MATH_RV",
                "sub_engine": f"BO3_ASYM_{smt}" if use_asym else f"BO3_{smt}",
                "execution_mode": "TAKER",
                "market_id": str(market_id),
                "event_id": str(event_id),
                "cluster_id": f"ESPORTS_BO3:{event_id}",
                "factor_key": f"ESPORTS_BO3:{event_id}",
                "question": question[:100],
                "side": side,
                "bo3_match_p0": round(match_p_team0, 4),
                "bo3_map_q": round(q, 4),
                "bo3_asym_used": bool(use_asym),
                "p_model": round(p_true, 5),
                "fee_type": ft,
                "entry_px": fill.eff_px,
                "entry_px_15x": fill.eff_px_15x_stress,
                "shares": fill.net_shares,
                "notional_usd": fill.spent_usd,
                "edge_bps": round((p_true - fill.eff_px) * 10000.0, 1),
                "edge_15x_bps": round((p_true - fill.eff_px_15x_stress) * 10000.0, 1),
                "obi": round(bk.top_k_obi(), 3),
            }
            if best is None or cand["edge_bps"] > best["edge_bps"]:
                best = cand
    if best is not None:
        return best

    # PCL-070: `0%`-fee `POST_ONLY_MAKER` fallback neutralizing `5%` `sports_fees_v3` taker drag.
    maker_min_edge = max(0.025, float(min_edge) * 0.72)
    for side, p_true, bk in (("YES", p_out0, yes_book), ("NO", 1.0 - p_out0, no_book)):
        if not bk.bids or not bk.asks or bk.spread > 0.06 or not (0.12 <= bk.best_bid <= 0.90):
            continue
        tk = canonical_tick_size(bk.best_bid)
        cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
        lim_px, _ = snap_price_to_tick(min(0.91, bk.best_ask - tk, p_true - maker_min_edge, cand_px), "BUY", tk)
        if lim_px < 0.12 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
            continue
        edge_m = p_true - lim_px
        if edge_m < maker_min_edge or edge_m > max_edge_sanity:
            continue
        notional_m = upk_fractional_kelly_notional(
            p_model=p_true,
            eff_price=lim_px,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.025,
            max_single_clip_pct=0.04,
            factor_headroom_usd=factor_headroom_usd,
        )
        sh_m = round(notional_m / lim_px, 4)
        if sh_m < MIN_ORDER_SHARES:
            continue
        eff_15x_m = round(min(0.95, lim_px + 0.005), 5)
        cand_m = {
            "track": "T4G_ESPORTS_BO3_MATH_RV",
            "sub_engine": f"BO3_ASYM_{smt}_MAKER" if use_asym else f"BO3_{smt}_MAKER",
            "execution_mode": "POST_ONLY_MAKER",
            "market_id": str(market_id),
            "event_id": str(event_id),
            "cluster_id": f"ESPORTS_BO3:{event_id}",
            "factor_key": f"ESPORTS_BO3:{event_id}",
            "question": question[:100],
            "side": side,
            "bo3_match_p0": round(match_p_team0, 4),
            "bo3_map_q": round(q, 4),
            "bo3_asym_used": bool(use_asym),
            "p_model": round(p_true, 5),
            "fee_type": "zero_fee_maker",
            "limit_px": lim_px,
            "entry_px": lim_px,
            "entry_px_15x": eff_15x_m,
            "shares": sh_m,
            "notional_usd": round(sh_m * lim_px, 4),
            "edge_bps": round(edge_m * 10000.0, 1),
            "edge_15x_bps": round((p_true - eff_15x_m) * 10000.0, 1),
            "quote_ttl_sec": 600.0,
            "cancel_on_mid_drop": 0.020,
            "obi": round(bk.top_k_obi(), 3),
        }
        if best is None or cand_m["edge_bps"] > best["edge_bps"]:
            best = cand_m
    return best


def evaluate_t4g_esports_bo5_math_rv(
    *,
    event_id: str,
    match_p_team0: float,
    sub_market_type: str,  # "TOTAL_OVER_3_5", "TOTAL_OVER_4_5", "HANDICAP_TEAM0_MINUS_1_5", "HANDICAP_TEAM1_MINUS_1_5", "HANDICAP_TEAM0_MINUS_2_5", "HANDICAP_TEAM1_MINUS_2_5", "MAP1_WINNER", "MAP2_WINNER", "MAP3_WINNER"
    market_id: str,
    question: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.035,
    max_edge_sanity: float = 0.18,
) -> Optional[Dict[str, Any]]:
    """
    PCL-070: Pre-Match Esports Best-of-5 Internal Mathematical Relative Value (`Valorant`/`LoL`/`Dota2`/`CS2` finals).
    Inverts liquid Match Winner `P_match = q^3 * (10 - 15*q + 6*q^2)` to per-map win probability `q` and prices:
      - `TOTAL_OVER_3_5`: `1 - q^3 - (1 - q)^3 = 3*q*(1 - q)`
      - `TOTAL_OVER_4_5`: `6 * q^2 * (1 - q)^2`
      - `HANDICAP_TEAM0_MINUS_1_5`: `q^3 * (4 - 3*q)` (3-0 or 3-1)
      - `HANDICAP_TEAM1_MINUS_1_5`: `1 - (1 - q)^3 * (1 + 3*q)` (Team 0 +1.5: wins or loses 2-3)
      - `HANDICAP_TEAM0_MINUS_2_5`: `q^3` (3-0 sweep)
      - `HANDICAP_TEAM1_MINUS_2_5`: `1 - (1 - q)^3` (Team 0 +2.5: wins >= 1 map)
      - `MAP1_WINNER` / `MAP2_WINNER` / `MAP3_WINNER`: `q`
    Supports Taker sweep AND `0%`-fee `POST_ONLY_MAKER` fallback.
    Caller MUST enforce pre-match (`game_start_ts > now_ts + 120s`) and fail-closed team-name polarity verification!
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if not (0.15 <= match_p_team0 <= 0.85) or volume_usd < 500.0:
        return None
    q = invert_bo5_match_prob(match_p_team0)
    if q is None:
        return None

    smt = str(sub_market_type or "").strip().upper()
    q1 = 1.0 - q
    if smt == "TOTAL_OVER_3_5":
        p_out0 = 3.0 * q * q1
    elif smt == "TOTAL_OVER_4_5":
        p_out0 = 6.0 * (q * q) * (q1 * q1)
    elif smt == "HANDICAP_TEAM0_MINUS_1_5":
        p_out0 = (q * q * q) * (4.0 - 3.0 * q)
    elif smt == "HANDICAP_TEAM1_MINUS_1_5":
        p_out0 = 1.0 - ((q1 * q1 * q1) * (1.0 + 3.0 * q))
    elif smt == "HANDICAP_TEAM0_MINUS_2_5":
        p_out0 = q * q * q
    elif smt == "HANDICAP_TEAM1_MINUS_2_5":
        p_out0 = 1.0 - (q1 * q1 * q1)
    elif smt in ("MAP1_WINNER", "MAP2_WINNER", "MAP3_WINNER"):
        p_out0 = q
    else:
        return None

    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="sports"
    )
    best: Optional[Dict[str, Any]] = None
    for side, p_true, bk in (("YES", p_out0, yes_book), ("NO", 1.0 - p_out0, no_book)):
        if not bk.bids or not bk.asks or not (0.12 <= bk.best_ask <= 0.92):
            continue
        eff_ask, _ = compute_buy_effective_price(bk.best_ask + 0.002, fee_rate=rate, fee_exponent=exp)
        edge = p_true - eff_ask
        if edge < min_edge or edge > max_edge_sanity:
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_true,
            eff_price=eff_ask,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.025,
            max_single_clip_pct=0.04,
            factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.93, p_true - 0.02))
        if fill.filled and min_edge <= (p_true - fill.eff_px) <= max_edge_sanity:
            cand = {
                "track": "T4G_ESPORTS_BO3_MATH_RV",
                "sub_engine": f"BO5_{smt}",
                "execution_mode": "TAKER",
                "market_id": str(market_id),
                "event_id": str(event_id),
                "cluster_id": f"ESPORTS_BO5:{event_id}",
                "factor_key": f"ESPORTS_BO5:{event_id}",
                "question": question[:100],
                "side": side,
                "bo5_match_p0": round(match_p_team0, 4),
                "bo5_map_q": round(q, 4),
                "p_model": round(p_true, 5),
                "fee_type": ft,
                "entry_px": fill.eff_px,
                "entry_px_15x": fill.eff_px_15x_stress,
                "shares": fill.net_shares,
                "notional_usd": fill.spent_usd,
                "edge_bps": round((p_true - fill.eff_px) * 10000.0, 1),
                "edge_15x_bps": round((p_true - fill.eff_px_15x_stress) * 10000.0, 1),
                "obi": round(bk.top_k_obi(), 3),
            }
            if best is None or cand["edge_bps"] > best["edge_bps"]:
                best = cand
    if best is not None:
        return best

    maker_min_edge = max(0.025, float(min_edge) * 0.72)
    for side, p_true, bk in (("YES", p_out0, yes_book), ("NO", 1.0 - p_out0, no_book)):
        if not bk.bids or not bk.asks or bk.spread > 0.06 or not (0.12 <= bk.best_bid <= 0.90):
            continue
        tk = canonical_tick_size(bk.best_bid)
        cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
        lim_px, _ = snap_price_to_tick(min(0.91, bk.best_ask - tk, p_true - maker_min_edge, cand_px), "BUY", tk)
        if lim_px < 0.12 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
            continue
        edge_m = p_true - lim_px
        if edge_m < maker_min_edge or edge_m > max_edge_sanity:
            continue
        notional_m = upk_fractional_kelly_notional(
            p_model=p_true,
            eff_price=lim_px,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.025,
            max_single_clip_pct=0.04,
            factor_headroom_usd=factor_headroom_usd,
        )
        sh_m = round(notional_m / lim_px, 4)
        if sh_m < MIN_ORDER_SHARES:
            continue
        eff_15x_m = round(min(0.95, lim_px + 0.005), 5)
        cand_m = {
            "track": "T4G_ESPORTS_BO3_MATH_RV",
            "sub_engine": f"BO5_{smt}_MAKER",
            "execution_mode": "POST_ONLY_MAKER",
            "market_id": str(market_id),
            "event_id": str(event_id),
            "cluster_id": f"ESPORTS_BO5:{event_id}",
            "factor_key": f"ESPORTS_BO5:{event_id}",
            "question": question[:100],
            "side": side,
            "bo5_match_p0": round(match_p_team0, 4),
            "bo5_map_q": round(q, 4),
            "p_model": round(p_true, 5),
            "fee_type": "zero_fee_maker",
            "limit_px": lim_px,
            "entry_px": lim_px,
            "entry_px_15x": eff_15x_m,
            "shares": sh_m,
            "notional_usd": round(sh_m * lim_px, 4),
            "edge_bps": round(edge_m * 10000.0, 1),
            "edge_15x_bps": round((p_true - eff_15x_m) * 10000.0, 1),
            "quote_ttl_sec": 600.0,
            "cancel_on_mid_drop": 0.020,
            "obi": round(bk.top_k_obi(), 3),
        }
        if best is None or cand_m["edge_bps"] > best["edge_bps"]:
            best = cand_m
    return best



def kalshi_weather_bracket_implied_bid_ask(
    kalshi_day_rows: Sequence[Mapping[str, Any]],
    *,
    p_lo: Optional[float],
    p_hi: Optional[float],
    p_kind: str,
    allow_shifted: bool = True,
    max_shifted_mid_skew: Optional[float] = None,
) -> Optional[Tuple[float, float, str]]:
    """
    Computes Kalshi implied `(yes_bid, yes_ask, ticker_label)` for a Polymarket Fahrenheit bracket:
      1. Exact bracket match (`between`, `less_eq` == `cap-1`, `greater_eq` == `floor+1`).
      2. Shifted-by-1°F `between` interpolation (`Polymarket [70, 71]` = `0.5 * Kalshi[69, 70] + 0.5 * Kalshi[71, 72]`),
         when `allow_shifted=True`, requiring BOTH adjacent Kalshi brackets to have tight spreads (`<= 0.05`)
         and (when `max_shifted_mid_skew` is set) `|left_mid - right_mid| <= max_shifted_mid_skew` to prevent
         uniform 50/50 split distortion on concentrated intraday distributions (PCL-074: KDEN `31-32F` 0.83 vs `33-34F` 0.16).
    """
    # 1. Exact match first
    for kr in kalshi_day_rows:
        ks = str(kr.get("strike_type") or "")
        kfl = kr.get("floor_strike")
        kcp = kr.get("cap_strike")
        if (
            (p_kind == "between" and ks == "between" and kfl is not None and kcp is not None and abs(sf(kfl) - sf(p_lo)) <= 0.1 and abs(sf(kcp) - sf(p_hi)) <= 0.1)
            or (p_kind == "less_eq" and ks == "less" and kcp is not None and abs((sf(kcp) - 1.0) - sf(p_hi)) <= 0.1)
            or (p_kind == "greater_eq" and ks == "greater" and kfl is not None and abs((sf(kfl) + 1.0) - sf(p_lo)) <= 0.1)
        ):
            kb_ex, ka_ex = sf(kr.get("yes_bid"), -1.0), sf(kr.get("yes_ask"), -1.0)
            if 0.0 <= kb_ex < ka_ex <= 1.0:
                return kb_ex, ka_ex, str(kr.get("ticker") or "")
            return None

    # 2. Exact half-step blend for 1°F-shifted 2-degree `between` brackets `[lo, lo+1]`
    if not allow_shifted:
        return None
    if p_kind == "between" and p_lo is not None and p_hi is not None and abs((p_hi - p_lo) - 1.0) <= 0.1:
        left_r = next(
            (
                kr for kr in kalshi_day_rows
                if str(kr.get("strike_type") or "") == "between"
                and kr.get("floor_strike") is not None and kr.get("cap_strike") is not None
                and abs(sf(kr["floor_strike"]) - (p_lo - 1.0)) <= 0.1
                and abs(sf(kr["cap_strike"]) - p_lo) <= 0.1
            ),
            None,
        )
        right_r = next(
            (
                kr for kr in kalshi_day_rows
                if str(kr.get("strike_type") or "") == "between"
                and kr.get("floor_strike") is not None and kr.get("cap_strike") is not None
                and abs(sf(kr["floor_strike"]) - p_hi) <= 0.1
                and abs(sf(kr["cap_strike"]) - (p_hi + 1.0)) <= 0.1
            ),
            None,
        )
        if left_r is not None and right_r is not None:
            lb, la = sf(left_r.get("yes_bid"), -1.0), sf(left_r.get("yes_ask"), -1.0)
            rb, ra = sf(right_r.get("yes_bid"), -1.0), sf(right_r.get("yes_ask"), -1.0)
            if 0.0 <= lb < la <= 1.0 and 0.0 <= rb < ra <= 1.0 and (la - lb) <= 0.05 and (ra - rb) <= 0.05:
                if max_shifted_mid_skew is not None:
                    l_mid = 0.5 * (lb + la)
                    r_mid = 0.5 * (rb + ra)
                    if abs(l_mid - r_mid) > float(max_shifted_mid_skew) + 1e-9:
                        return None
                bid_b = round(0.5 * (lb + rb), 4)
                ask_b = round(0.5 * (la + ra), 4)
                if 0.01 <= bid_b < ask_b <= 0.99 and (ask_b - bid_b) <= 0.045:
                    return bid_b, ask_b, f"{left_r.get('ticker')}+/{right_r.get('ticker')}"
    return None


def evaluate_t4h_kalshi_oracle_lag(
    *,
    series_tag: str,
    date_tag: str,
    kalshi_ticker: str,
    kalshi_yes_bid: float,
    kalshi_yes_ask: float,
    market_id: str,
    question: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    category: str,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.045,
    max_edge_sanity: float = 0.22,
    maker_only: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    `T4H_KALSHI_ORACLE_LAG` — CFTC-Regulated Kalshi Institutional Public Book as Read-Only Oracle
    for 100% Polymarket Execution (`D-013`). Requires tight Kalshi spread (`<= 4.5c`) and trades the
    lagging Polymarket book (`YES` or `NO`) when net edge is `[4.5c, 22c]` after Polymarket fees
    (or strictly `0%`-fee `POST_ONLY_MAKER` when `maker_only=True`).
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or "miami" in str(question or "").lower():
        return None
    if volume_usd < 500.0:
        return None
    kb, ka = sf(kalshi_yes_bid, -1.0), sf(kalshi_yes_ask, -1.0)
    if not (0.01 <= kb < ka <= 0.99) or (ka - kb) > 0.045:
        return None
    p_kalshi_yes = 0.5 * (kb + ka)

    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category=category
    )
    best: Optional[Dict[str, Any]] = None
    if not maker_only:
        for side, p_true, bk in (("YES", p_kalshi_yes, yes_book), ("NO", 1.0 - p_kalshi_yes, no_book)):
            if not bk.bids or not bk.asks or not (0.10 <= bk.best_ask <= 0.94):
                continue
            eff_ask, _ = compute_buy_effective_price(bk.best_ask + 0.0015, fee_rate=rate, fee_exponent=exp)
            edge = p_true - eff_ask
            if edge < min_edge or edge > max_edge_sanity:
                continue
            notional = upk_fractional_kelly_notional(
                p_model=p_true,
                eff_price=eff_ask,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.020,
                max_single_clip_pct=0.04,
                factor_headroom_usd=factor_headroom_usd,
            )
            fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.95, p_true - 0.02))
            if fill.filled and min_edge <= (p_true - fill.eff_px) <= max_edge_sanity:
                cand = {
                    "track": "T4H_KALSHI_ORACLE_LAG",
                    "sub_engine": f"KALSHI_{series_tag.upper()}",
                    "market_id": str(market_id),
                    "cluster_id": f"KALSHI:{series_tag.upper()}:{date_tag}",
                    "factor_key": f"KALSHI:{series_tag.upper()}:{date_tag}",
                    "kalshi_ticker": str(kalshi_ticker),
                    "kalshi_mid": round(p_kalshi_yes, 4),
                    "kalshi_spread": round(ka - kb, 4),
                    "question": question[:100],
                    "side": side,
                    "p_model": round(p_true, 5),
                    "p_yes_fair": round(p_kalshi_yes, 5),
                    "fee_type": ft,
                    "entry_px": fill.eff_px,
                    "entry_px_15x": fill.eff_px_15x_stress,
                    "shares": fill.net_shares,
                    "notional_usd": fill.spent_usd,
                    "edge_bps": round((p_true - fill.eff_px) * 10000.0, 1),
                    "edge_15x_bps": round((p_true - fill.eff_px_15x_stress) * 10000.0, 1),
                    "obi": round(bk.top_k_obi(), 3),
                }
                if best is None or cand["edge_bps"] > best["edge_bps"]:
                    best = cand

    if maker_only:
        maker_min_edge = min(0.028, float(min_edge))
        for side, p_true, bk in (("YES", p_kalshi_yes, yes_book), ("NO", 1.0 - p_kalshi_yes, no_book)):
            if not bk.bids or not bk.asks or bk.spread > 0.065 or not (0.10 <= bk.best_bid <= 0.92):
                continue
            tk = canonical_tick_size(bk.best_bid)
            cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
            lim_px, _ = snap_price_to_tick(min(0.93, bk.best_ask - tk, p_true - maker_min_edge, cand_px), "BUY", tk)
            if lim_px < 0.10 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
                continue
            edge_m = p_true - lim_px
            if edge_m < maker_min_edge or edge_m > max_edge_sanity:
                continue
            notional_m = upk_fractional_kelly_notional(
                p_model=p_true,
                eff_price=lim_px,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.020,
                max_single_clip_pct=0.035,
                factor_headroom_usd=factor_headroom_usd,
            )
            sh_m = round(notional_m / lim_px, 4)
            if sh_m < MIN_ORDER_SHARES:
                continue
            eff_15x_m = round(min(0.95, lim_px + 0.005), 5)
            if (p_true - eff_15x_m) <= 0.005:
                continue
            cand_m = {
                "track": "T4H_KALSHI_ORACLE_LAG",
                "sub_engine": f"KALSHI_{series_tag.upper()}_MAKER",
                "execution_mode": "POST_ONLY_MAKER",
                "market_id": str(market_id),
                "cluster_id": f"KALSHI:{series_tag.upper()}:{date_tag}",
                "factor_key": f"KALSHI:{series_tag.upper()}:{date_tag}",
                "kalshi_ticker": str(kalshi_ticker),
                "kalshi_mid": round(p_kalshi_yes, 4),
                "kalshi_spread": round(ka - kb, 4),
                "question": question[:100],
                "side": side,
                "p_model": round(p_true, 5),
                "p_yes_fair": round(p_kalshi_yes, 5),
                "fee_type": "zero_fee_maker",
                "limit_px": lim_px,
                "entry_px": lim_px,
                "entry_px_15x": eff_15x_m,
                "shares": sh_m,
                "notional_usd": round(sh_m * lim_px, 4),
                "edge_bps": round(edge_m * 10000.0, 1),
                "edge_15x_bps": round((p_true - eff_15x_m) * 10000.0, 1),
                "quote_ttl_sec": 600.0,
                "cancel_on_mid_drop": 0.020,
                "early_recycle_bid_px": 0.990,
                "obi": round(bk.top_k_obi(), 3),
            }
            if best is None or cand_m["edge_bps"] > best["edge_bps"]:
                best = cand_m
    return best




def evaluate_t4i_closing_hour_drift(
    *,
    event_id: str,
    market_id: str,
    question: str,
    tte_hours: float,
    uma_status: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    dp5m_yes: float,
    dp5m_no: float,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_obi: float = 0.25,
    min_edge: float = 0.020,
    neg_risk: bool = False,
    allow_negrisk_yes_only: bool = False,
    min_tte_hours: float = 0.25,
    max_tte_hours: float = 72.0,
    min_dp5m: float = -0.005,
    maker_only: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    `T4I_CLOSING_HOUR_DRIFT` — Final `15m–12h` (`<=4h` live) Standalone Binary High-Certainty Informed Drift.
    PCL-051 HARDENING: Strictly standalone binary markets (`neg_risk == False`) by default so
    multi-outcome NegRisk buckets (like Elon tweet count slates where even the #1 modal bucket
    has `NO = $0.90`) are permanently rejected.
    PCL-115 SHADOW OPT-IN: When `allow_negrisk_yes_only=True` on a `neg_risk=True` market,
    evaluates strictly the dominant `YES` side (`0.84–0.95`, never multi-bucket `NO`) and stamps
    `shadow_experiment_only=True` so canonical `T4I` graduation & live emission stay 1:1.
    PCL-144 FAST-TURNOVER `<4h` HARDENING: Unblocks `15m–60m` closing-hour window (`min_tte_hours=0.25`),
    permanently vetoes creator/streamer marathon stunts (`Kai Cenat` 65h `dp5m=0` trap), supports
    `0%`-fee `POST_ONLY_MAKER` execution (`maker_only=True`), and stamps `early_recycle_bid_px` + `p_yes_fair`.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    is_nr_yes_exp = bool(neg_risk) and bool(allow_negrisk_yes_only)
    if bool(neg_risk) and not is_nr_yes_exp:
        return None
    ql = str(question or "").lower()
    if any(
        w in ql
        for w in (
            "elon musk",
            "tweet",
            "tweets",
            "between ",
            "marathon",
            "subathon",
            "livestream",
            "kai cenat",
            "ishowspeed",
            "mrbeast",
        )
    ):
        return None
    if str(uma_status or "").strip().lower() == "disputed":
        return None
    if not (float(min_tte_hours) <= float(tte_hours) <= float(max_tte_hours)) or volume_usd < 3000.0:
        return None

    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="general"
    )
    sides_to_scan = (("YES", yes_book, dp5m_yes),) if is_nr_yes_exp else (("YES", yes_book, dp5m_yes), ("NO", no_book, dp5m_no))
    for side, bk, dp5m in sides_to_scan:
        if not bk.bids or not bk.asks or bk.spread > 0.03:
            continue
        if not (0.84 <= bk.best_ask <= 0.95):
            continue
        obi = bk.top_k_obi(k=5)
        if obi < min_obi or dp5m < float(min_dp5m):
            continue
        p_model = min(0.978, bk.best_ask + 0.035)
        p_yes_fair = round(p_model if side == "YES" else (1.0 - p_model), 5)
        if bool(maker_only):
            tk = canonical_tick_size(bk.best_bid)
            cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
            lim_px, _ = snap_price_to_tick(
                min(0.950, bk.best_ask - tk, p_model - float(min_edge), cand_px),
                "BUY",
                tk,
            )
            if lim_px < 0.82 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
                continue
            edge_m = p_model - lim_px
            if edge_m < float(min_edge):
                continue
            notional_m = upk_fractional_kelly_notional(
                p_model=p_model,
                eff_price=lim_px,
                nav_usd=nav_usd,
                kelly_fraction=0.20,
                prob_uncertainty_se=0.018,
                max_single_clip_pct=0.035,
                factor_headroom_usd=factor_headroom_usd,
            )
            sh_m = round(notional_m / lim_px, 4)
            if sh_m < MIN_ORDER_SHARES:
                continue
            eff_15x = round(min(0.993, lim_px + 0.004), 5)
            rec_px_m = round(min(0.988, max(lim_px + 0.025, p_model - 0.005)), 4)
            out_4i_m: Dict[str, Any] = {
                "track": "T4I_CLOSING_HOUR_DRIFT",
                "sub_engine": "CLOSING_36H_NEGRISK_YES_SHADOW" if is_nr_yes_exp else "CLOSING_4H_ZERO_FEE_MAKER",
                "execution_mode": "POST_ONLY_MAKER",
                "market_id": str(market_id),
                "event_id": str(event_id),
                "cluster_id": f"DRIFT_NR:{event_id}" if is_nr_yes_exp else f"DRIFT:{event_id}",
                "factor_key": f"DRIFT:{event_id}",
                "question": question[:100],
                "side": side,
                "tte_hours": round(tte_hours, 2),
                "tte_days": round(float(tte_hours) / 24.0, 4),
                "dp5m": round(dp5m, 4),
                "p_model": round(p_model, 5),
                "p_yes_fair": p_yes_fair,
                "fee_type": "zero_fee_maker",
                "limit_px": lim_px,
                "entry_px": lim_px,
                "entry_px_15x": eff_15x,
                "shares": sh_m,
                "notional_usd": round(sh_m * lim_px, 4),
                "edge_bps": round(edge_m * 10000.0, 1),
                "edge_15x_bps": round((p_model - eff_15x) * 10000.0, 1),
                "quote_ttl_sec": 300.0,
                "cancel_on_mid_drop": 0.020,
                "early_recycle_bid_px": rec_px_m,
                "obi": round(obi, 3),
            }
            if is_nr_yes_exp:
                out_4i_m["shadow_experiment_only"] = True
                out_4i_m["neg_risk"] = True
            return out_4i_m

        eff_ask, _ = compute_buy_effective_price(bk.best_ask + 0.0015, fee_rate=rate, fee_exponent=exp)
        if (p_model - eff_ask) < min_edge:
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_model,
            eff_price=eff_ask,
            nav_usd=nav_usd,
            kelly_fraction=0.20,
            prob_uncertainty_se=0.018,
            max_single_clip_pct=0.03,
            factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.955, p_model - 0.015))
        if fill.filled and (p_model - fill.eff_px) >= min_edge:
            rec_px = round(min(0.988, max(fill.eff_px + 0.025, p_model - 0.005)), 4)
            out_4i: Dict[str, Any] = {
                "track": "T4I_CLOSING_HOUR_DRIFT",
                "sub_engine": "CLOSING_36H_NEGRISK_YES_SHADOW" if is_nr_yes_exp else "CLOSING_36H_OBI_DRIFT",
                "market_id": str(market_id),
                "event_id": str(event_id),
                "cluster_id": f"DRIFT_NR:{event_id}" if is_nr_yes_exp else f"DRIFT:{event_id}",
                "factor_key": f"DRIFT:{event_id}",
                "question": question[:100],
                "side": side,
                "tte_hours": round(tte_hours, 2),
                "tte_days": round(float(tte_hours) / 24.0, 4),
                "dp5m": round(dp5m, 4),
                "p_model": round(p_model, 5),
                "p_yes_fair": p_yes_fair,
                "fee_type": ft,
                "entry_px": fill.eff_px,
                "entry_px_15x": fill.eff_px_15x_stress,
                "shares": fill.net_shares,
                "notional_usd": fill.spent_usd,
                "edge_bps": round((p_model - fill.eff_px) * 10000.0, 1),
                "edge_15x_bps": round((p_model - fill.eff_px_15x_stress) * 10000.0, 1),
                "early_recycle_bid_px": rec_px,
                "obi": round(obi, 3),
            }
            if is_nr_yes_exp:
                out_4i["shadow_experiment_only"] = True
                out_4i["neg_risk"] = True
            return out_4i
    return None


# ---------------------------------------------------------------------------
# Experimental Shadow-Only Gates: S2 Pre-Split NegRisk YES & S1 In-Play Delay MM
# ---------------------------------------------------------------------------

def evaluate_s2_negrisk_presplit_yes(
    *,
    event_id: str,
    title: str,
    neg_risk: bool,
    neg_risk_augmented: bool,
    outcome_books: Sequence[Tuple[str, L2BookSnapshot]],  # [(market_id, yes_book), ...]
    min_overround_ask_sum: float = 1.045,
) -> Optional[Dict[str, Any]]:
    """
    Shadow-only evaluator for calm closed `NegRisk` pre-split `YES`-overround passive selling.
    Strictly requires `neg_risk == True`, `neg_risk_augmented == False`, `3 <= N <= 8`,
    and `sum(YES_ask) >= 1.045` (avoids knife-catching passive `BUY NO`).
    """
    if not neg_risk or neg_risk_augmented:
        return None
    n = len(outcome_books)
    if n < 3 or n > 8:
        return None
    if any(str(mid) in FROZEN_KMIA_MARKET_IDS for mid, _ in outcome_books):
        return None
    if any(not bk.asks or not bk.bids or bk.spread > 0.08 for _, bk in outcome_books):
        return None

    ask_sum = sum(bk.best_ask for _, bk in outcome_books)
    bid_sum = sum(bk.best_bid for _, bk in outcome_books)
    if ask_sum < min_overround_ask_sum:
        return None

    legs = [
        {
            "market_id": str(mid),
            "target_sell_px": bk.best_ask,
            "initial_bid": bk.best_bid,
            "queue_ahead_shares": round(bk.best_ask_size, 2),
            "filled": False,
        }
        for mid, bk in outcome_books
    ]
    return {
        "track": "S2_NEGRISK_PRESPLIT_YES",
        "event_id": str(event_id),
        "cluster_id": f"S2_NR:{event_id}",
        "title": title[:100],
        "n_outcomes": n,
        "ask_sum": round(ask_sum, 4),
        "bid_sum": round(bid_sum, 4),
        "gross_overround_bps": round((ask_sum - 1.0) * 10000.0, 1),
        "legs": legs,
    }


def evaluate_s1_inplay_delay_quote(
    *,
    market_id: str,
    event_id: str,
    question: str,
    seconds_delay: float,
    yes_book: L2BookSnapshot,
    min_delay_sec: float = 2.0,
    min_spread: float = 0.02,
) -> Optional[Dict[str, Any]]:
    """
    Shadow-only gate for `S1_INPLAY_DELAY_MM`: strictly requires CLOB `seconds_delay >= 2.0s`
    and `spread >= 2c` on ML/Spread/Total live games. Records resting virtual quotes for
    `+30s / +120s` real markout auditing (`N >= 100` fills required before live consideration).
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if seconds_delay < min_delay_sec:
        return None
    if not yes_book.bids or not yes_book.asks:
        return None
    if yes_book.spread < min_spread or not (0.15 <= yes_book.midpoint <= 0.85):
        return None
    return {
        "track": "S1_INPLAY_DELAY_MM",
        "market_id": str(market_id),
        "cluster_id": f"S1:{event_id}:{market_id}",
        "question": question[:100],
        "seconds_delay": float(seconds_delay),
        "quote_bid": yes_book.best_bid,
        "quote_ask": yes_book.best_ask,
        "spread": round(yes_book.spread, 4),
        "bid_queue_ahead": round(yes_book.best_bid_size, 2),
        "ask_queue_ahead": round(yes_book.best_ask_size, 2),
    }


# ---------------------------------------------------------------------------
# PCL-056 Wave-3 Tournament Expansion — Math Primitives, Parsers & T5A..T5J
# ---------------------------------------------------------------------------

ORNN_GPU_INDEX_SLUGS: Dict[str, str] = {
    "H100": "h100-sxm",
    "H200": "h200",
    "B200": "b200",
    "B300": "b300",
}

_MONTH_NAME_TO_NUM: Dict[str, int] = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}

_MONTH_DAYS_NONLEAP: Dict[int, int] = {
    1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30,
    7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31,
}

_NEGATION_POLARITY_RE = re.compile(
    r"(?:\bwill\b[^?]{0,80}\bnot\b|\bwon['’]?t\b|\bwill\s+no\b|\bwill\s+there\s+be\s+no\b|"
    r"\bfail(?:s|ed)?\s+to\b|\bwithout\b|\bnever\b|\bnobody\b|\bno\s+one\b)",
    re.IGNORECASE,
)
_FALSE_NEGATION_POLARITY_RE = re.compile(r"\bnot\s+only\b", re.IGNORECASE)
_ORNN_ROW_RE = re.compile(
    r"^\|\s*([A-Za-z]+)\s+(\d{1,2}),\s*(20\d{2})\s*\|\s*\$([0-9]+(?:\.[0-9]+)?)\s*\|",
    re.MULTILINE,
)
_ORNN_Q_RE = re.compile(
    r"\bornn\s+(h100|h200|b200|b300)\b.*?\bin\s+([a-z]+)\s+(20\d{2})\b.*?\b(above|below|over|under|at\s+least|at\s+most)\s+\$([0-9]+(?:\.[0-9]+)?)",
    re.IGNORECASE,
)
_ORNN_TITLE_Q_RE = re.compile(
    r"\b(h100|h200|b200|b300)\b.*?\baverage\s+rental\s+price\s+in\s+([a-z]+)\s+(20\d{2})\b",
    re.IGNORECASE,
)
_EARTHQUAKE_MAG_RE = re.compile(
    r"(?:\b(?:magnitude\s+(?:of\s+)?|m\s*)?([4-8](?:\.\d)?)\s*(?:\+|or\s+(?:above|higher|greater))\s*(?:magnitude\s+)?earthquake"
    r"|\bearthquakes?\s+of\s+(?:magnitude\s+)?([4-8](?:\.\d)?)\s*(?:\+|or\s+(?:above|higher|greater)))",
    re.IGNORECASE,
)
_NFL_KEY_NUMBERS = frozenset({3.0, 4.0, 6.0, 7.0, 10.0, 14.0, -3.0, -4.0, -6.0, -7.0, -10.0, -14.0})


def days_in_calendar_month(year: int, month: int) -> int:
    m = max(1, min(12, int(month)))
    if m == 2 and ((year % 4 == 0 and year % 100 != 0) or (year % 400 == 0)):
        return 29
    return _MONTH_DAYS_NONLEAP[m]


def has_negation_polarity(question: str) -> bool:
    q = str(question or "")
    if not q or _FALSE_NEGATION_POLARITY_RE.search(q):
        return False
    return bool(_NEGATION_POLARITY_RE.search(q))


def parse_ornn_markdown_history(md_text: str) -> Dict[str, Any]:
    """
    Parses `https://data.ornn.com/markets/{slug}.md` settled daily table (`| December 2, 2026 | $8.92 |`)
    into chronologically sorted `(date_ymd, price)` observations, latest spot, and realized daily log-vol.
    """
    rows: List[Tuple[str, float]] = []
    seen_d: set[str] = set()
    for m in _ORNN_ROW_RE.finditer(str(md_text or "")):
        mon_num = _MONTH_NAME_TO_NUM.get(m.group(1).strip().lower())
        if not mon_num:
            continue
        day = int(m.group(2))
        yr = int(m.group(3))
        px = sf(m.group(4), 0.0)
        if not (1 <= day <= 31 and px > 0.0):
            continue
        d_ymd = f"{yr:04d}-{mon_num:02d}-{day:02d}"
        if d_ymd not in seen_d:
            seen_d.add(d_ymd)
            rows.append((d_ymd, round(px, 4)))
    rows.sort(key=lambda x: x[0])

    spot = rows[-1][1] if rows else 0.0
    if spot <= 0.0:
        m_spot = re.search(r"Latest\s+settle:\s*\$([0-9]+(?:\.[0-9]+)?)", str(md_text or ""), re.IGNORECASE)
        if m_spot:
            spot = sf(m_spot.group(1), 0.0)

    # Realized daily log-volatility across available daily settles (conservatively floored at 1.8%/day)
    log_rets: List[float] = []
    for i in range(1, len(rows)):
        p0, p1 = rows[i - 1][1], rows[i][1]
        if p0 > 0.0 and p1 > 0.0:
            log_rets.append(math.log(p1 / p0))
    if len(log_rets) >= 3:
        mean_r = sum(log_rets) / len(log_rets)
        var_r = sum((r - mean_r) ** 2 for r in log_rets) / max(1, len(log_rets) - 1)
        daily_vol = max(0.018, min(0.12, math.sqrt(max(0.0, var_r))))
    else:
        daily_vol = 0.028

    return {
        "spot": round(spot, 4),
        "latest_date": rows[-1][0] if rows else "",
        "history": rows,
        "daily_vol": round(daily_vol, 5),
    }


def parse_ornn_market_question(question: str, event_title: str = "") -> Optional[Tuple[str, int, int, float, str]]:
    """
    Extracts `(gpu_code, year, month, strike_usd, direction)` where `direction` in `{"UP", "DOWN"}`
    from Polymarket Ornn GPU rental markets (e.g. `"Will the average Ornn B200 rental price in December 2026 be above $10.60?"`).
    """
    q = str(question or "")
    m = _ORNN_Q_RE.search(q)
    if m:
        gpu = m.group(1).upper()
        mon = _MONTH_NAME_TO_NUM.get(m.group(2).strip().lower())
        yr = int(m.group(3))
        dir_w = m.group(4).strip().lower()
        strike = sf(m.group(5), 0.0)
        if mon and strike > 0.0:
            direction = "DOWN" if dir_w in ("below", "under", "at most") else "UP"
            return gpu, yr, mon, strike, direction
    # Fallback using event_title + short market question (`Above $10.60`)
    mt = _ORNN_TITLE_Q_RE.search(str(event_title or ""))
    if mt:
        gpu = mt.group(1).upper()
        mon = _MONTH_NAME_TO_NUM.get(mt.group(2).strip().lower())
        yr = int(mt.group(3))
        ms = re.search(r"\b(above|below|over|under)\s+\$([0-9]+(?:\.[0-9]+)?)", q, re.IGNORECASE)
        if mon and ms:
            direction = "DOWN" if ms.group(1).lower() in ("below", "under") else "UP"
            strike = sf(ms.group(2), 0.0)
            if strike > 0.0:
                return gpu, yr, mon, strike, direction
    return None


def asian_monthly_avg_prob(
    *,
    spot: float,
    strike: float,
    realized_sum: float,
    days_observed: int,
    total_days: int,
    daily_vol: float,
    direction: str = "UP",
    vol_safety_mult: float = 1.15,
) -> float:
    """
    Exact Kemna-Vorst / Turnbull-Wakeman arithmetic-average distribution for a monthly average index:
      - `k` days already settled with cumulative sum `realized_sum`.
      - Remaining `m = total_days - k` days evolve as zero-drift GBM starting at `spot` with
        effective daily volatility `sigma_d = daily_vol * vol_safety_mult`.
      - Remaining sum variance of an arithmetic path average over `m` daily steps:
        `Var(avg_rem) = spot^2 * sigma_d^2 * (m + 1) * (2m + 1) / (6 * m)`.
      - Exact moment-matched lognormal CDF on the remaining average threshold `K_rem = (N*K - S_k) / m`.
    """
    if spot <= 0.0 or strike <= 0.0 or total_days <= 0:
        return 0.5
    k = max(0, min(int(total_days), int(days_observed)))
    m = int(total_days) - k
    if m <= 0:
        avg_final = realized_sum / max(1, total_days)
        p_up = 0.999 if avg_final > strike else 0.001
        return p_up if direction == "UP" else (1.0 - p_up)

    # Required remaining average to exceed strike K
    k_rem = (float(total_days) * float(strike) - float(realized_sum)) / float(m)
    if k_rem <= 0.0:
        # Even if remaining days printed $0.00, locked-in sum already guarantees average > strike!
        return 0.999 if direction == "UP" else 0.001

    sig_d = max(0.012, float(daily_vol) * max(1.0, float(vol_safety_mult)))
    # Variance of the arithmetic average of m correlated random-walk daily steps
    # Cov(W_i, W_j) = min(i, j); sum_{i,j=1..m} min(i,j) = m*(m+1)*(2m+1)/6
    var_factor = ((m + 1.0) * (2.0 * m + 1.0)) / (6.0 * float(m))
    sig_eff = sig_d * math.sqrt(max(1e-6, var_factor))
    # Lognormal moment-matched CDF P(Avg_rem > k_rem)
    mu_ln = math.log(spot) - 0.5 * sig_eff * sig_eff
    z = (math.log(k_rem) - mu_ln) / max(1e-6, sig_eff)
    p_up = max(0.0005, min(0.9995, 1.0 - norm_cdf(z)))
    return p_up if direction == "UP" else (1.0 - p_up)


def poisson_binomial_pmf(probs: Sequence[float]) -> List[float]:
    """
    Exact `O(N^2)` pure-Python discrete convolution for the sum `S = sum(X_i)` of `N` independent
    Bernoulli random variables `X_i ~ Bernoulli(p_i)`. Returns list `pmf[0..N]` summing to `1.0`.
    """
    dp = [1.0]
    for raw_p in probs:
        p = max(0.0, min(1.0, float(raw_p)))
        nxt = [0.0] * (len(dp) + 1)
        q = 1.0 - p
        for k, v in enumerate(dp):
            nxt[k] += v * q
            nxt[k + 1] += v * p
        dp = nxt
    tot = sum(dp)
    if tot > 0.0:
        dp = [v / tot for v in dp]
    return dp


def cme_fedwatch_step_probs(
    rate_before_pct: float,
    rate_after_pct: float,
    *,
    step_bps: float = 25.0,
) -> Dict[str, float]:
    """
    Institutional CME FedWatch probability distribution from consecutive 30-day Fed Funds Futures
    (`ZQ` implied effective rates in `%`, e.g. `4.08` -> `4.33` implies `+25 bps` hike).
    Maps continuous implied move `delta_bps = (rate_after - rate_before) * 100` onto the 5 standard
    FOMC buckets `{"cut_50_plus", "cut_25", "hold", "hike_25", "hike_50_plus"}` with conservative
    Gaussian tail smoothing (`sigma = 4.5 bps`) to account for EFFR basis drift within the target band.
    """
    delta_bps = (float(rate_after_pct) - float(rate_before_pct)) * 100.0
    step = max(5.0, float(step_bps))
    # Exact piecewise linear CME FedWatch allocation + small basis-uncertainty kernel
    out = {"cut_50_plus": 0.0, "cut_25": 0.0, "hold": 0.0, "hike_25": 0.0, "hike_50_plus": 0.0}
    if delta_bps <= -2.0 * step:
        out["cut_50_plus"] = 0.97
        out["cut_25"] = 0.03
    elif delta_bps < -step:
        w = (-delta_bps - step) / step
        out["cut_50_plus"] = w
        out["cut_25"] = 1.0 - w
    elif delta_bps < 0.0:
        w = (-delta_bps) / step
        out["cut_25"] = w
        out["hold"] = 1.0 - w
    elif delta_bps < step:
        w = delta_bps / step
        out["hike_25"] = w
        out["hold"] = 1.0 - w
    elif delta_bps < 2.0 * step:
        w = (delta_bps - step) / step
        out["hike_50_plus"] = w
        out["hike_25"] = 1.0 - w
    else:
        out["hike_50_plus"] = 0.97
        out["hike_25"] = 0.03

    # Shrink 4% toward a soft neighboring kernel to avoid 0.000/1.000 overconfidence on EFFR basis noise
    soft = {k: 0.96 * v + 0.04 * 0.20 for k, v in out.items()}
    s = sum(soft.values())
    return {k: round(v / s, 5) for k, v in soft.items()}


def parse_fed_decision_bucket(text: str) -> Optional[str]:
    """Maps Polymarket or Kalshi FOMC decision wording/ticker to canonical 5-bucket key."""
    tl = str(text or "").strip().lower()
    if not tl:
        return None
    # Kalshi ticker suffixes (`-C26`, `-C25`, `-H0`, `-H25`, `-H26`)
    if tl.endswith("-c26") or "cut >25" in tl or "50+ bps decrease" in tl or "50 bps decrease" in tl or "decrease by 50" in tl:
        return "cut_50_plus"
    if tl.endswith("-c25") or "cut 25" in tl or "25 bps decrease" in tl or "decrease interest rates by 25" in tl:
        return "cut_25"
    if tl.endswith("-h0") or "no change" in tl or "maintains rate" in tl or "hold" in tl:
        return "hold"
    if tl.endswith("-h26") or "hike >25" in tl or "50+ bps increase" in tl or "50 bps increase" in tl or "increase by 50" in tl:
        return "hike_50_plus"
    if tl.endswith("-h25") or "hike 25" in tl or "25 bps increase" in tl or "increase interest rates by 25" in tl:
        return "hike_25"
    return None


def parse_earthquake_question(question: str) -> Optional[Tuple[float, Optional[int], Optional[int]]]:
    """
    Extracts `(min_magnitude, low_inclusive, high_inclusive)` from Polymarket earthquake count questions.
    Handles all live Polymarket weekly bucket formats (`≤6`, `7 earthquakes`, `0 earthquakes`,
    `more than 13`, `fewer than 5`, `between 5 and 7`, `7-9`, `10+`) while stripping magnitude
    and calendar-date substrings so `6.5+ earthquake` never false-matches count bucket `5+`.
    """
    q = str(question or "")
    mm = _EARTHQUAKE_MAG_RE.search(q)
    if not mm:
        return None
    min_mag = sf(mm.group(1) or mm.group(2), 0.0)
    if not (4.0 <= min_mag <= 8.5):
        return None
    # Strip magnitude phrases and calendar dates/years before parsing integer count buckets
    q_clean = re.sub(
        r"(?:of\s+)?(?:magnitude\s+(?:of\s+)?|m\s*)?[4-8](?:\.\d)?\s*(?:\+|or\s+(?:above|higher|greater))(?:\s+magnitude)?",
        " ",
        q,
        flags=re.IGNORECASE,
    )
    q_clean = re.sub(
        r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:\s*[-–—]\s*(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+)?\d{1,2})?",
        " ",
        q_clean,
        flags=re.IGNORECASE,
    )
    q_clean = re.sub(r"\b20\d{2}\b", " ", q_clean)
    ql = q_clean.lower().replace(",", "")

    # 1. Closed range: `between A and B` / `A-B` / `A to B`
    m_bt = re.search(r"\bbetween\s+(\d{1,3})\s+and\s+(\d{1,3})\b", ql)
    if m_bt:
        a, b = int(m_bt.group(1)), int(m_bt.group(2))
        if a <= b:
            return min_mag, a, b
    m_rng = re.search(r"\b(\d{1,3})\s*(?:[-–—]|to)\s*(\d{1,3})\b", ql)
    if m_rng:
        a, b = int(m_rng.group(1)), int(m_rng.group(2))
        if a <= b:
            return min_mag, a, b
    # 2. Strict upper tail: `more than N` / `over N` / `> N`
    m_gt = re.search(r"(?:more\s+than|over|>)\s*(\d{1,3})\b", ql)
    if m_gt:
        return min_mag, int(m_gt.group(1)) + 1, None
    # 3. Inclusive upper tail: `≥N` / `>= N` / `at least N` / `N or more` / `N+`
    m_ge = re.search(r"(?:(?:≥|>=|at\s+least)\s*(\d{1,3})\b|\b(\d{1,3})\s*(?:\+|or\s+more|and\s+above))", ql)
    if m_ge:
        n_v = int(m_ge.group(1) or m_ge.group(2))
        return min_mag, n_v, None
    # 4. Inclusive lower tail: `≤N` / `<= N` / `at most N` / `N or fewer` / `N or less`
    m_le = re.search(r"(?:(?:≤|<=|at\s+most)\s*(\d{1,3})\b|\b(\d{1,3})\s+or\s+(?:fewer|less)\b)", ql)
    if m_le:
        n_v = int(m_le.group(1) or m_le.group(2))
        return min_mag, 0, n_v
    # 5. Strict lower tail: `fewer than N` / `less than N` / `under N` / `< N`
    m_lt = re.search(r"(?:fewer\s+than|less\s+than|under|<)\s*(\d{1,3})\b", ql)
    if m_lt:
        return min_mag, 0, max(0, int(m_lt.group(1)) - 1)
    # 6. Exact single-integer bucket: `Will there be 7 earthquakes` / `be 0 earthquakes`
    m_eq = re.search(r"\bbe\s+(\d{1,3})\s+earthquakes?\b", ql)
    if m_eq:
        n_v = int(m_eq.group(1))
        return min_mag, n_v, n_v
    return None


def parse_sports_alt_line(
    question: str,
    sports_market_type: str = "",
    group_title: str = "",
) -> Optional[Tuple[str, str, float]]:
    """
    Parses full-game sports alternate spreads and alternate totals into `(kind, anchor_label, line)`:
      - `("TOTAL", "TOTAL", 224.5)` for `"O/U 224.5"` / `"Total Over/Under 224.5"`
      - `("SPREAD", team_key, -4.5)` for `"Spread: Chiefs (-4.5)"` / `"Chiefs -4.5"`
    Rejects 1H/2H/quarter/period/prop sub-markets so curves compare strictly identical game horizons.
    """
    smt = str(sports_market_type or "").strip().lower()
    ql = str(question or "").strip().lower()
    gl = str(group_title or "").strip().lower()
    combo = f"{ql} {gl}"
    if any(w in combo for w in ("1h", "2h", "1st half", "2nd half", "first half", "second half", "1q", "2q", "3q", "4q", "quarter", "period", "inning", "team total", "yards", "points", "rebounds", "assists", "touchdown")):
        return None
    if smt == "totals" or ("o/u" in combo) or ("over/under" in combo):
        mt = re.search(r"(?:o/u|over/under|total)\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)", combo)
        if mt:
            ln = sf(mt.group(1), 0.0)
            if 1.0 <= ln <= 350.0:
                return ("TOTAL", "TOTAL", ln)
    if smt == "spreads" or "spread" in combo:
        ms = re.search(r"(?:spread\s*[:\-]\s*)?([a-z0-9 .'\-]{2,35}?)\s*\(?\s*([+-][0-9]+(?:\.5)?)\s*\)?", ql)
        if ms:
            team_k = re.sub(r"[^a-z0-9]+", " ", ms.group(1)).strip()
            team_k = re.sub(r"^(?:will|the|spread)\s+", "", team_k).strip()
            ln = sf(ms.group(2), 0.0)
            if team_k and -40.0 <= ln <= 40.0 and abs(ln) >= 0.5:
                return ("SPREAD", team_k, ln)
    return None


# ---------------------------------------------------------------------------
# Strategy 24 (T5A): Category-Specialist Smart-Money Cohort Consensus
# ---------------------------------------------------------------------------

def evaluate_t5a_smart_money_cohort_flow(
    *,
    event_id: str,
    market_id: str,
    condition_id: str,
    question: str,
    category: str,
    side: str,
    n_specialists: int,
    cohort_notional_usd: float,
    cohort_avg_entry_px: float,
    cohort_avg_roi: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    tte_days: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_specialists: int = 2,
    min_cohort_notional_usd: float = 400.0,
    max_chase_cents: float = 0.025,
    min_edge: float = 0.020,
) -> Optional[Dict[str, Any]]:
    """
    `T5A_SMART_MONEY_COHORT_FLOW` — Category-Specialist Whale Consensus (Polymarket Data API v2).
    Requires `>= 2` independent high-ROI category specialists (excluding MMs & 1-hit lottery wallets)
    accumulating the SAME `(condition_id, side)` before the live CLOB book has moved `> 2.5c` past
    their VWAP entry price. Uses taker execution on `0%`/`1%`-fee markets and `0%`-fee `POST_ONLY_MAKER`
    on `5%`-fee markets to preserve net expectancy.
    """
    mid_s = str(market_id or "")
    ql = str(question or "").lower()
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or "kmia" in ql or "miami" in ql:
        return None
    if str(uma_status or "").strip().lower() == "disputed":
        return None
    if int(n_specialists) < int(min_specialists) or float(cohort_notional_usd) < float(min_cohort_notional_usd):
        return None
    if float(cohort_avg_roi) < 0.10 or float(volume_usd) < 5000.0:
        return None
    if not (0.15 <= float(tte_days) <= 30.0):
        return None
    side_u = str(side or "").strip().upper()
    if side_u not in ("YES", "NO"):
        return None
    bk = yes_book if side_u == "YES" else no_book
    if not bk.bids or not bk.asks or bk.spread > 0.05:
        return None
    if not (0.08 <= bk.midpoint <= 0.92):
        return None
    if float(cohort_avg_entry_px) <= 0.02 or (bk.best_ask - float(cohort_avg_entry_px)) > float(max_chase_cents):
        return None

    # Conservative shrunk specialist-consensus lift over current market midpoint
    lift = min(
        0.10,
        0.032 + 0.018 * max(0, int(n_specialists) - 2) + 0.040 * min(0.50, max(0.0, float(cohort_avg_roi) - 0.10)),
    )
    p_model = max(0.05, min(0.96, bk.midpoint + lift))
    rate, exp, ftype, _ = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category=category
    )
    # Use 0%-fee postOnly maker on high-fee (5%) markets; honest L2 taker sweep on 0%/1% markets
    if rate >= 0.03:
        tk = canonical_tick_size(bk.best_bid)
        raw_lim = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
        lim_px, _ = snap_price_to_tick(min(bk.best_ask - tk, p_model - float(min_edge), raw_lim), "BUY", tk)
        if lim_px < 0.05 or lim_px >= bk.best_ask - 1e-9 or (p_model - lim_px) < float(min_edge):
            return None
        notional = upk_fractional_kelly_notional(
            p_model=p_model, eff_price=lim_px, nav_usd=nav_usd, kelly_fraction=0.25,
            prob_uncertainty_se=0.025, max_single_clip_pct=0.040, factor_headroom_usd=factor_headroom_usd,
        )
        sh = round(notional / lim_px, 4)
        if sh < MIN_ORDER_SHARES:
            return None
        eff_15x = round(min(0.985, lim_px + 0.004), 5)
        return {
            "track": "T5A_SMART_MONEY_COHORT_FLOW",
            "sub_engine": "SMART_MONEY_COHORT_MAKER",
            "execution_mode": "POST_ONLY_MAKER",
            "market_id": mid_s,
            "condition_id": str(condition_id),
            "event_id": str(event_id),
            "cluster_id": f"SMFLOW:{event_id}",
            "factor_key": f"SMFLOW:{event_id}",
            "question": str(question)[:100],
            "category": str(category),
            "side": side_u,
            "n_specialists": int(n_specialists),
            "cohort_notional_usd": round(float(cohort_notional_usd), 2),
            "cohort_avg_entry_px": round(float(cohort_avg_entry_px), 4),
            "cohort_avg_roi": round(float(cohort_avg_roi), 4),
            "p_model": round(p_model, 5),
            "tte_days": round(float(tte_days), 2),
            "fee_type": "zero_fee_maker",
            "limit_px": lim_px,
            "entry_px": lim_px,
            "entry_px_15x": eff_15x,
            "shares": sh,
            "notional_usd": round(sh * lim_px, 4),
            "edge_bps": round((p_model - lim_px) * 10000.0, 1),
            "edge_15x_bps": round((p_model - eff_15x) * 10000.0, 1),
            "quote_ttl_sec": 1800.0,
            "cancel_on_mid_drop": 0.020,
            "early_recycle_bid_px": 0.990,
            "obi": round(bk.top_k_obi(), 3),
        }

    eff_est, _ = compute_buy_effective_price(bk.best_ask, fee_rate=rate, fee_exponent=exp, is_maker=False)
    if (p_model - eff_est) < float(min_edge):
        return None
    notional = upk_fractional_kelly_notional(
        p_model=p_model, eff_price=eff_est, nav_usd=nav_usd, kelly_fraction=0.25,
        prob_uncertainty_se=0.025, max_single_clip_pct=0.040, factor_headroom_usd=factor_headroom_usd,
    )
    fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.95, p_model - 0.010))
    if not fill.filled or (p_model - fill.eff_px) < float(min_edge):
        return None
    return {
        "track": "T5A_SMART_MONEY_COHORT_FLOW",
        "sub_engine": "SMART_MONEY_COHORT_TAKER",
        "execution_mode": "TAKER",
        "market_id": mid_s,
        "condition_id": str(condition_id),
        "event_id": str(event_id),
        "cluster_id": f"SMFLOW:{event_id}",
        "factor_key": f"SMFLOW:{event_id}",
        "question": str(question)[:100],
        "category": str(category),
        "side": side_u,
        "n_specialists": int(n_specialists),
        "cohort_notional_usd": round(float(cohort_notional_usd), 2),
        "cohort_avg_entry_px": round(float(cohort_avg_entry_px), 4),
        "cohort_avg_roi": round(float(cohort_avg_roi), 4),
        "p_model": round(p_model, 5),
        "tte_days": round(float(tte_days), 2),
        "fee_type": ftype,
        "entry_px": fill.eff_px,
        "entry_px_15x": fill.eff_px_15x_stress,
        "shares": fill.net_shares,
        "notional_usd": fill.spent_usd,
        "edge_bps": round((p_model - fill.eff_px) * 10000.0, 1),
        "edge_15x_bps": round((p_model - fill.eff_px_15x_stress) * 10000.0, 1),
        "obi": round(bk.top_k_obi(), 3),
    }


# ---------------------------------------------------------------------------
# Strategy 25 (T5B): Kalshi Macro Oracle + 0%-Fee Maker Pro Sports Oracle
# ---------------------------------------------------------------------------

def evaluate_t5b_kalshi_macro_and_maker_oracle(
    *,
    domain: str,  # "MACRO" | "SPORTS_MAKER"
    series_tag: str,
    date_tag: str,
    kalshi_ticker: str,
    kalshi_yes_bid: float,
    kalshi_yes_ask: float,
    market_id: str,
    event_id: str,
    question: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    category: str,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    max_kalshi_spread: float = 0.045,
    min_edge: float = 0.025,
    max_edge_sanity: float = 0.18,
    game_start_ts: float = 0.0,
    max_pm_spread: float = 0.06,
    max_l1_queue_usd: float = 1000.0,
    min_volume_usd: float = 1500.0,
) -> Optional[Dict[str, Any]]:
    """
    `T5B_KALSHI_MACRO_AND_MAKER_ORACLE` — Zero-overlap institutional Kalshi expansion:
      - `MACRO`: Matches CFTC Kalshi `KXFEDDECISION`/`KXCPI`/`KXCPICORE`/`KXU3`/`KXGDP`/`KXJOBLESSCLAIMS`/`KXWTI`
        tight books against Polymarket `1%`-fee Economics/Commodity books (taker or `0%`-fee maker fallback).
      - `WEATHER`: Exact-airport US Kalshi weather (`LAX/AUS/DEN/SEA/ATL/BOS/HOU`, strictly excluding
        `DAL/NYC/CHI/MIA`) -> `1%` taker or `0%`-fee maker.
      - `SPORTS_MAKER` / `ESPORTS_MAKER` / `PROPS_MAKER`: Strictly `0%`-fee `POST_ONLY_MAKER` bids
        anchored to live CFTC Kalshi mids, preferring wide-spread (`>= 2c`) step-in FIFO #1 (`best_bid + tick`)
        and skipping 1c-spread books with giant L1 bid walls (`> max_l1_queue_usd` ahead)!
    """
    mid_s = str(market_id or "")
    ql_5b = str(question or "").lower()
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or float(volume_usd) < float(min_volume_usd):
        return None
    dom_u = str(domain or "MACRO").strip().upper()
    if dom_u == "WEATHER" and any(bad in ql_5b for bad in ("miami", "kmia", "dallas", "love field", "new york", "nyc", "laguardia", "chicago", "o'hare", "ohare")):
        return None
    kb, ka = float(kalshi_yes_bid), float(kalshi_yes_ask)
    if not (0.01 <= kb < ka <= 0.99) or (ka - kb) > float(max_kalshi_spread):
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    if yes_book.spread > float(max_pm_spread) + 1e-9 or no_book.spread > float(max_pm_spread) + 1e-9:
        return None

    k_mid_yes = 0.5 * (kb + ka)
    k_mid_no = 1.0 - k_mid_yes

    def _eval_maker_side(
        sub_eng_lbl: str,
        side_min_p: float,
        side_max_p: float,
        maker_min_edge: float,
    ) -> Optional[Dict[str, Any]]:
        best_mk: Optional[Dict[str, Any]] = None
        for side_u, p_fair, bk in (("YES", k_mid_yes, yes_book), ("NO", k_mid_no, no_book)):
            if not (side_min_p <= p_fair <= side_max_p):
                continue
            tk = canonical_tick_size(bk.best_bid)
            wide_sp = (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9)
            step_in_ok = wide_sp and ((bk.best_bid + tk) <= (p_fair - float(maker_min_edge) + 1e-9))
            if step_in_ok:
                raw_lim = bk.best_bid + tk
                # On very wide empty-queue props/esports books (`0.10/0.57` vs Kalshi `0.57`), quote 5c below fair FIFO #1
                if dom_u in ("PROPS_MAKER", "ESPORTS_MAKER") and (p_fair - raw_lim) > float(max_edge_sanity):
                    raw_lim = max(bk.best_bid + tk, min(bk.best_ask - tk, p_fair - max(float(maker_min_edge), 0.05)))
                lim_px, _ = snap_price_to_tick(min(bk.best_ask - tk, p_fair - float(maker_min_edge), raw_lim), "BUY", tk)
                queue_ahead_usd = 0.0 if lim_px > bk.best_bid + 1e-9 else sum(px * sz for px, sz in bk.bids if px >= lim_px - 1e-9)
                fifo_step = bool(lim_px > bk.best_bid + 1e-9)
            else:
                # 1c-spread book (or step-in exceeds fair - min_edge): only join L1 if NOT buried and NO giant L1 wall!
                lim_px, _ = snap_price_to_tick(min(bk.best_ask - tk, p_fair - float(maker_min_edge), bk.best_bid), "BUY", tk)
                if lim_px < bk.best_bid - 1e-9:
                    continue
                queue_ahead_usd = sum(px * sz for px, sz in bk.bids if px >= lim_px - 1e-9)
                if queue_ahead_usd > float(max_l1_queue_usd):
                    continue
                fifo_step = False
            if lim_px < 0.05 or lim_px >= bk.best_ask - 1e-9 or lim_px < bk.best_bid - 1e-9:
                continue
            edge = p_fair - lim_px
            if edge < float(maker_min_edge) or edge > float(max_edge_sanity):
                continue
            notional = upk_fractional_kelly_notional(
                p_model=p_fair, eff_price=lim_px, nav_usd=nav_usd, kelly_fraction=0.25,
                prob_uncertainty_se=0.020, max_single_clip_pct=0.040, factor_headroom_usd=factor_headroom_usd,
            )
            sh = round(notional / lim_px, 4)
            if sh < MIN_ORDER_SHARES:
                continue
            eff_15x = round(min(0.985, lim_px + 0.004), 5)
            cand = {
                "track": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "sub_engine": sub_eng_lbl,
                "execution_mode": "POST_ONLY_MAKER",
                "market_id": mid_s,
                "event_id": str(event_id),
                "cluster_id": f"KMKR:{series_tag}:{date_tag}",
                "factor_key": f"KMKR:{series_tag}:{date_tag}",
                "kalshi_ticker": str(kalshi_ticker),
                "kalshi_mid": round(p_fair, 4),
                "kalshi_spread": round(ka - kb, 4),
                "question": str(question)[:100],
                "side": side_u,
                "p_model": round(p_fair, 5),
                "fee_type": "zero_fee_maker",
                "limit_px": lim_px,
                "entry_px": lim_px,
                "entry_px_15x": eff_15x,
                "shares": sh,
                "notional_usd": round(sh * lim_px, 4),
                "queue_ahead_usd": round(queue_ahead_usd, 2),
                "fifo_step_in": fifo_step,
                "edge_bps": round(edge * 10000.0, 1),
                "edge_15x_bps": round((p_fair - eff_15x) * 10000.0, 1),
                "quote_ttl_sec": 900.0,
                "cancel_on_mid_drop": 0.015,
                "game_start_ts": round(float(game_start_ts), 3),
                "obi": round(bk.top_k_obi(), 3),
            }
            if best_mk is None or (bool(cand["fifo_step_in"]), cand["edge_bps"]) > (bool(best_mk["fifo_step_in"]), best_mk["edge_bps"]):
                best_mk = cand
        return best_mk

    if dom_u in ("SPORTS_MAKER", "ESPORTS_MAKER", "PROPS_MAKER"):
        sub_lbl = {
            "SPORTS_MAKER": "KALSHI_SPORTS_0FEE_MAKER",
            "ESPORTS_MAKER": "KALSHI_ESPORTS_0FEE_MAKER",
            "PROPS_MAKER": "KALSHI_PROPS_0FEE_MAKER",
        }[dom_u]
        return _eval_maker_side(sub_lbl, 0.12, 0.88, float(min_edge))

    # MACRO / WEATHER (`1%` `economics_fees`/`weather_fees` taker sweep, with `0%`-fee FIFO maker fallback!)
    rate, exp, ftype, _ = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category=category
    )
    sub_tk_lbl = "KALSHI_WEATHER_ORACLE_TAKER" if dom_u == "WEATHER" else "KALSHI_MACRO_ORACLE_TAKER"
    best_mac: Optional[Dict[str, Any]] = None
    for side_u, p_fair, bk in (("YES", k_mid_yes, yes_book), ("NO", k_mid_no, no_book)):
        if not (0.04 <= p_fair <= 0.96):
            continue
        eff_est, _ = compute_buy_effective_price(bk.best_ask, fee_rate=rate, fee_exponent=exp, is_maker=False)
        edge = p_fair - eff_est
        if edge < float(min_edge) or edge > float(max_edge_sanity):
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_fair, eff_price=eff_est, nav_usd=nav_usd, kelly_fraction=0.25,
            prob_uncertainty_se=0.018, max_single_clip_pct=0.040, factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.97, p_fair - 0.010))
        if not fill.filled:
            continue
        net_e = p_fair - fill.eff_px
        if net_e < float(min_edge) or net_e > float(max_edge_sanity):
            continue
        cand = {
            "track": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "sub_engine": sub_tk_lbl,
            "execution_mode": "TAKER",
            "market_id": mid_s,
            "event_id": str(event_id),
            "cluster_id": f"KMKR:{series_tag}:{date_tag}",
            "factor_key": f"KMKR:{series_tag}:{date_tag}",
            "kalshi_ticker": str(kalshi_ticker),
            "kalshi_mid": round(p_fair, 4),
            "kalshi_spread": round(ka - kb, 4),
            "question": str(question)[:100],
            "side": side_u,
            "p_model": round(p_fair, 5),
            "fee_type": ftype,
            "entry_px": fill.eff_px,
            "entry_px_15x": fill.eff_px_15x_stress,
            "shares": fill.net_shares,
            "notional_usd": fill.spent_usd,
            "edge_bps": round(net_e * 10000.0, 1),
            "edge_15x_bps": round((p_fair - fill.eff_px_15x_stress) * 10000.0, 1),
            "obi": round(bk.top_k_obi(), 3),
        }
        if best_mac is None or cand["edge_bps"] > best_mac["edge_bps"]:
            best_mac = cand
    if best_mac is not None:
        return best_mac
    maker_fb_edge = min(float(min_edge), 0.018) if float(min_edge) <= 0.025 else float(min_edge)
    if dom_u == "WEATHER":
        return _eval_maker_side("KALSHI_WEATHER_0FEE_MAKER", 0.06, 0.94, maker_fb_edge)
    return _eval_maker_side("KALSHI_MACRO_0FEE_MAKER", 0.06, 0.94, maker_fb_edge)


# ---------------------------------------------------------------------------
# Strategy 26 (T5C): Sports Alt-Line Distributional Curve RV (`0%` Maker)
# ---------------------------------------------------------------------------

def evaluate_t5c_sports_alt_line_curve_rv(
    *,
    event_id: str,
    league: str,
    curve_kind: str,  # "SPREAD" | "TOTAL"
    anchor_label: str,
    rungs: Sequence[Dict[str, Any]],  # [{"market_id","question","line","yes_book","no_book","volume_usd"}]
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_kink: float = 0.035,
    min_edge: float = 0.025,
    max_edge_sanity: float = 0.16,
    game_start_ts: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """
    `T5C_SPORTS_ALT_LINE_CURVE_RV` — Pure Polymarket-Native Sports Alt-Spread / Alt-Total Probit
    Curve RV (`0%`-Fee `POST_ONLY_MAKER`).
    On any game with `>= 3` tight-book alternate lines `k1 < k2 < k3`, linear probit interpolation
    `z_hat(k2) = (1 - w)*Phi^-1(P1) + w*Phi^-1(P3)` isolates single-line retail orderbook kinks
    without any external oracle lag, dodging the `5%` `sports_fees_v3` taker tax via `postOnly` maker!
    """
    valid: List[Tuple[float, Dict[str, Any]]] = []
    for r in rungs:
        mid_r = str(r.get("market_id") or "")
        if not mid_r or mid_r in FROZEN_KMIA_MARKET_IDS:
            continue
        ln = sf(r.get("line"), -999.0)
        vol = sf(r.get("volume_usd"), 0.0)
        yb, nb = r.get("yes_book"), r.get("no_book")
        if ln <= -900.0 or vol < 500.0:
            continue
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            continue
        if not yb.bids or not yb.asks or not nb.bids or not nb.asks:
            continue
        if yb.spread > 0.06 or nb.spread > 0.06:
            continue
        if not (0.04 <= yb.midpoint <= 0.96):
            continue
        valid.append((ln, r))
    if len(valid) < 3:
        return None
    valid.sort(key=lambda x: x[0])

    # Verify global curve monotonicity (higher total line or harder spread => non-increasing prob, or vice versa)
    # Infer direction from endpoints so both `(-10.5, -7.5, -4.5)` and `(+4.5, +7.5, +10.5)` work identically.
    p_first = valid[0][1]["yes_book"].midpoint
    p_last = valid[-1][1]["yes_book"].midpoint
    if abs(p_first - p_last) < 0.08:
        return None

    is_nfl = str(league or "").upper() in ("NFL", "CFB")
    best: Optional[Dict[str, Any]] = None
    for i in range(1, len(valid) - 1):
        k1, r1 = valid[i - 1]
        k2, r2 = valid[i]
        k3, r3 = valid[i + 1]
        if k3 <= k1 + 1e-6 or (k3 - k1) > 16.0:
            continue
        p1 = r1["yes_book"].midpoint
        p2 = r2["yes_book"].midpoint
        p3 = r3["yes_book"].midpoint
        # Require neighbors to have meaningfully tighter/more-liquid anchors
        if r1["yes_book"].spread > 0.05 or r3["yes_book"].spread > 0.05:
            continue
        w = (k2 - k1) / (k3 - k1)
        z_hat = (1.0 - w) * norm_ppf(p1) + w * norm_ppf(p3)
        p_hat = max(0.02, min(0.98, norm_cdf(z_hat)))
        kink = abs(p_hat - p2)
        # Apply stricter NFL key-number cushion when k2 sits on/adjacent to 3/7/10
        req_kink = float(min_kink) + (0.015 if (is_nfl and curve_kind == "SPREAD" and any(abs(k2 - kn) <= 1.0 for kn in _NFL_KEY_NUMBERS)) else 0.0)
        if kink < req_kink or kink > float(max_edge_sanity):
            continue

        yb2: L2BookSnapshot = r2["yes_book"]
        nb2: L2BookSnapshot = r2["no_book"]
        side_u = "YES" if p_hat > p2 else "NO"
        p_side = p_hat if side_u == "YES" else (1.0 - p_hat)
        bk = yb2 if side_u == "YES" else nb2
        tk = canonical_tick_size(bk.best_bid)
        cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
        lim_px, _ = snap_price_to_tick(min(bk.best_ask - tk, p_side - float(min_edge), cand_px), "BUY", tk)
        if lim_px < 0.05 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
            continue
        edge = p_side - lim_px
        if edge < float(min_edge) or edge > float(max_edge_sanity):
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_side, eff_price=lim_px, nav_usd=nav_usd, kelly_fraction=0.25,
            prob_uncertainty_se=0.022, max_single_clip_pct=0.035, factor_headroom_usd=factor_headroom_usd,
        )
        sh = round(notional / lim_px, 4)
        if sh < MIN_ORDER_SHARES:
            continue
        eff_15x = round(min(0.985, lim_px + 0.004), 5)
        cand = {
            "track": "T5C_SPORTS_ALT_LINE_CURVE_RV",
            "sub_engine": f"SPORTS_ALT_{curve_kind}_PROBIT_MAKER",
            "execution_mode": "POST_ONLY_MAKER",
            "market_id": str(r2["market_id"]),
            "event_id": str(event_id),
            "cluster_id": f"SPCURVE:{event_id}",
            "factor_key": f"SPCURVE:{event_id}",
            "question": str(r2.get("question") or "")[:100],
            "league": str(league),
            "curve_kind": str(curve_kind),
            "anchor_label": str(anchor_label),
            "line_k1": k1,
            "line_k2": k2,
            "line_k3": k3,
            "side": side_u,
            "p_model": round(p_side, 5),
            "fee_type": "zero_fee_maker",
            "limit_px": lim_px,
            "entry_px": lim_px,
            "entry_px_15x": eff_15x,
            "shares": sh,
            "notional_usd": round(sh * lim_px, 4),
            "edge_bps": round(edge * 10000.0, 1),
            "edge_15x_bps": round((p_side - eff_15x) * 10000.0, 1),
            "quote_ttl_sec": 900.0,
            "cancel_on_mid_drop": 0.015,
            "game_start_ts": round(float(game_start_ts), 3),
            "obi": round(bk.top_k_obi(), 3),
        }
        if best is None or cand["edge_bps"] > best["edge_bps"]:
            best = cand
    return best


# ---------------------------------------------------------------------------
# Strategy 27 (T5D): 0%-Fee Ornn GPU Compute Asian-Average Variance Collapse
# ---------------------------------------------------------------------------

def evaluate_t5d_ornn_asian_avg_compute(
    *,
    gpu_code: str,
    target_year: int,
    target_month: int,
    market_id: str,
    event_id: str,
    question: str,
    strike_usd: float,
    direction: str,
    spot_usd: float,
    daily_vol: float,
    month_realized_prices: Sequence[float],
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool] = False,
    fee_type: Optional[str] = "zero_fees",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.030,
    max_edge_sanity: float = 0.28,
) -> Optional[Dict[str, Any]]:
    """
    `T5D_ORNN_ASIAN_AVG_COMPUTE` — `0%`-Fee (`zero_fees`) Ornn OCPI GPU Rental Asian-Average Pricer.
    Exploits mid-month Kemna-Vorst / Turnbull-Wakeman variance collapse on Polymarket's `$1.52M/24h`
    zero-fee `OCPI-{H100,H200,B200,B300}` monthly average contracts.
    Computes conservative worst-case probability across `[daily_vol * 1.00, daily_vol * 1.30]` so
    signals only fire when genuine Asian variance collapse clears volatility uncertainty!
    """
    mid_s = str(market_id or "")
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or float(volume_usd) < 1000.0:
        return None
    if spot_usd <= 0.0 or strike_usd <= 0.0:
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    if yes_book.spread > 0.06 or no_book.spread > 0.06:
        return None

    total_days = days_in_calendar_month(int(target_year), int(target_month))
    k_obs = len(month_realized_prices)
    realized_sum = sum(float(x) for x in month_realized_prices)
    # Require either >= 1 settled day in the current month (Asian path locking active!)
    # or deep-OTM/ITM vol-checked current/next-month contract with tight spreads.
    p_lo_v = asian_monthly_avg_prob(
        spot=spot_usd, strike=strike_usd, realized_sum=realized_sum,
        days_observed=k_obs, total_days=total_days, daily_vol=daily_vol,
        direction=direction, vol_safety_mult=1.00,
    )
    p_hi_v = asian_monthly_avg_prob(
        spot=spot_usd, strike=strike_usd, realized_sum=realized_sum,
        days_observed=k_obs, total_days=total_days, daily_vol=daily_vol,
        direction=direction, vol_safety_mult=1.30,
    )
    # Conservative worst-case probability for EACH side across volatility uncertainty band
    p_yes_cons = min(p_lo_v, p_hi_v)
    p_no_cons = min(1.0 - p_lo_v, 1.0 - p_hi_v)

    rate, exp, ftype, _ = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="zero_fees"
    )
    best: Optional[Dict[str, Any]] = None
    ym_tag = f"{int(target_year):04d}-{int(target_month):02d}"
    for side_u, p_side, bk in (("YES", p_yes_cons, yes_book), ("NO", p_no_cons, no_book)):
        if not (0.05 <= p_side <= 0.9999):
            continue
        eff_est, _ = compute_buy_effective_price(bk.best_ask, fee_rate=rate, fee_exponent=exp, is_maker=False)
        edge = p_side - eff_est
        if edge < float(min_edge) or edge > float(max_edge_sanity):
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_side, eff_price=eff_est, nav_usd=nav_usd, kelly_fraction=0.25,
            prob_uncertainty_se=0.025, max_single_clip_pct=0.040, factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.98, p_side - 0.012))
        if not fill.filled:
            continue
        net_e = p_side - fill.eff_px
        if net_e < float(min_edge) or net_e > float(max_edge_sanity):
            continue
        cand = {
            "track": "T5D_ORNN_ASIAN_AVG_COMPUTE",
            "sub_engine": "ORNN_ASIAN_MIDMONTH_LOCK" if k_obs >= 5 else "ORNN_ASIAN_ZERO_FEE_PRICER",
            "execution_mode": "TAKER",
            "market_id": mid_s,
            "event_id": str(event_id),
            "cluster_id": f"ORNN:{gpu_code.upper()}:{ym_tag}",
            "factor_key": f"ORNN:{gpu_code.upper()}:{ym_tag}",
            "gpu_code": gpu_code.upper(),
            "spot_usd": round(float(spot_usd), 4),
            "strike_usd": round(float(strike_usd), 4),
            "days_observed": k_obs,
            "total_days": total_days,
            "daily_vol": round(float(daily_vol), 5),
            "question": str(question)[:100],
            "side": side_u,
            "p_model": round(p_side, 5),
            "fee_type": ftype,
            "entry_px": fill.eff_px,
            "entry_px_15x": fill.eff_px_15x_stress,
            "shares": fill.net_shares,
            "notional_usd": fill.spent_usd,
            "edge_bps": round(net_e * 10000.0, 1),
            "edge_15x_bps": round((p_side - fill.eff_px_15x_stress) * 10000.0, 1),
            "obi": round(bk.top_k_obi(), 3),
        }
        if best is None or cand["edge_bps"] > best["edge_bps"]:
            best = cand
    return best


# ---------------------------------------------------------------------------
# Strategy 28 (T5E): CME FedWatch (`ZQ`) & Cross-Event Sum Convolution RV
# ---------------------------------------------------------------------------

def evaluate_t5e_fed_sofr_and_sum_convolution(
    *,
    sub_engine: str,  # "CME_FEDWATCH_ZQ" | "POISSON_BINOMIAL_CONV"
    cluster_tag: str,
    event_id: str,
    market_id: str,
    question: str,
    p_yes_model: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    category: str = "economics",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.032,
    max_edge_sanity: float = 0.22,
    diag_meta: Optional[Mapping[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    `T5E_FED_SOFR_AND_SUM_CONVOLUTION` — Macro Rates Institutional Anchor (`ZQ=F`/`SR3=F` FedWatch)
    + Cross-Event Exact Poisson-Binomial Sum-of-Bernoullis Convolution RV (`1%` `economics_fees`).
    """
    mid_s = str(market_id or "")
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or float(volume_usd) < 1500.0:
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    if yes_book.spread > 0.06 or no_book.spread > 0.06:
        return None
    p_y = max(0.01, min(0.99, float(p_yes_model)))
    rate, exp, ftype, _ = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category=category
    )
    best: Optional[Dict[str, Any]] = None
    for side_u, p_side, bk in (("YES", p_y, yes_book), ("NO", 1.0 - p_y, no_book)):
        eff_est, _ = compute_buy_effective_price(bk.best_ask, fee_rate=rate, fee_exponent=exp, is_maker=False)
        edge = p_side - eff_est
        if edge < float(min_edge) or edge > float(max_edge_sanity):
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_side, eff_price=eff_est, nav_usd=nav_usd, kelly_fraction=0.25,
            prob_uncertainty_se=0.022, max_single_clip_pct=0.040, factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.97, p_side - 0.012))
        if not fill.filled:
            continue
        net_e = p_side - fill.eff_px
        if net_e < float(min_edge) or net_e > float(max_edge_sanity):
            continue
        cand: Dict[str, Any] = {
            "track": "T5E_FED_SOFR_AND_SUM_CONVOLUTION",
            "sub_engine": str(sub_engine),
            "execution_mode": "TAKER",
            "market_id": mid_s,
            "event_id": str(event_id),
            "cluster_id": f"FEDCONV:{cluster_tag}",
            "factor_key": f"FEDCONV:{cluster_tag}",
            "question": str(question)[:100],
            "side": side_u,
            "p_model": round(p_side, 5),
            "fee_type": ftype,
            "entry_px": fill.eff_px,
            "entry_px_15x": fill.eff_px_15x_stress,
            "shares": fill.net_shares,
            "notional_usd": fill.spent_usd,
            "edge_bps": round(net_e * 10000.0, 1),
            "edge_15x_bps": round((p_side - fill.eff_px_15x_stress) * 10000.0, 1),
            "obi": round(bk.top_k_obi(), 3),
        }
        if isinstance(diag_meta, Mapping):
            for dk, dv in diag_meta.items():
                if dk not in cand:
                    cand[dk] = dv
        if best is None or cand["edge_bps"] > best["edge_bps"]:
            best = cand
    return best


# ---------------------------------------------------------------------------
# Strategy 29 (T5F): Multi-Vertical Running Accumulators (USGS Quakes & Counts)
# ---------------------------------------------------------------------------

def evaluate_t5f_multi_vertical_accumulators(
    *,
    accum_kind: str,  # "USGS_EARTHQUAKE" | "MEDIA_COUNT"
    event_id: str,
    market_id: str,
    question: str,
    current_count: int,
    elapsed_hours: float,
    remaining_hours: float,
    prior_rate_per_hour: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    category: str = "weather",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    overdispersion_k: float = 2.2,
    min_edge: float = 0.035,
    max_edge_sanity: float = 0.25,
    low_inclusive: Optional[int] = None,
    high_inclusive: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """
    `T5F_MULTI_VERTICAL_ACCUMULATORS` — Clones `#1` tournament winner `T2D` into orthogonal
    official-counter cumulative count markets (`1%` `weather_fees`/`culture_fees`):
      - `USGS_EARTHQUAKE`: Global M5.5+/M6.0+ weekly counts anchored to live USGS FDSNWS GeoJSON
        with Omori-Utsu aftershock Negative-Binomial overdispersion (`k = 2.2`) AND deterministic
        already-exceeded lower-bucket NO locks (`current_count > high_inclusive` -> `p_no = 0.995`)!
      - `MEDIA_COUNT`: Cumulative weekly count/view accumulators using exact Empirical-Bayes shrunk rate.
    """
    mid_s = str(market_id or "")
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or float(volume_usd) < 1000.0:
        return None
    if remaining_hours < 1.0 or elapsed_hours < 0.0:
        return None
    if low_inclusive is None and high_inclusive is None:
        parsed = parse_count_bucket_bounds(question)
        if parsed is None:
            return None
        low_inclusive, high_inclusive = parsed
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    if yes_book.spread > 0.06 or no_book.spread > 0.06:
        return None

    # Empirical-Bayes shrinkage toward historical stationary USGS/media prior (weight = 72h for quakes)
    prior_w = 72.0 if str(accum_kind).upper() == "USGS_EARTHQUAKE" else 24.0
    rate_shrunk = (float(current_count) + float(prior_rate_per_hour) * prior_w) / max(1.0, float(elapsed_hours) + prior_w)
    exp_rem = max(0.05, rate_shrunk * float(remaining_hours))
    # Deterministic lock if current_count already strictly exceeded upper bound of bucket
    if high_inclusive is not None and int(current_count) > int(high_inclusive):
        p_yes_model = 0.005
        se = 0.006
    else:
        p_yes_model = negbin_bucket_prob(
            current_count=int(current_count),
            expected_remaining=exp_rem,
            low_inclusive=low_inclusive,
            high_inclusive=high_inclusive,
            overdispersion_k=float(overdispersion_k),
        )
        se = 0.030

    rate, exp, ftype, _ = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category=category
    )
    best: Optional[Dict[str, Any]] = None
    for side_u, p_side, bk in (("YES", p_yes_model, yes_book), ("NO", 1.0 - p_yes_model, no_book)):
        if side_u == "YES" and not (0.08 <= p_side <= 0.85):
            continue
        eff_est, _ = compute_buy_effective_price(bk.best_ask, fee_rate=rate, fee_exponent=exp, is_maker=False)
        edge = p_side - eff_est
        if edge < float(min_edge) or edge > float(max_edge_sanity):
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_side, eff_price=eff_est, nav_usd=nav_usd, kelly_fraction=0.25,
            prob_uncertainty_se=se, max_single_clip_pct=0.040, factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.985, p_side - 0.010))
        if not fill.filled:
            continue
        net_e = p_side - fill.eff_px
        if net_e < float(min_edge) or net_e > float(max_edge_sanity):
            continue
        cand = {
            "track": "T5F_MULTI_VERTICAL_ACCUMULATORS",
            "sub_engine": f"ACCUM_{str(accum_kind).upper()}",
            "execution_mode": "TAKER",
            "market_id": mid_s,
            "event_id": str(event_id),
            "cluster_id": f"ACCUM:{str(accum_kind).upper()}:{event_id}",
            "factor_key": f"ACCUM:{str(accum_kind).upper()}:{event_id}",
            "question": str(question)[:100],
            "current_count": int(current_count),
            "expected_remaining": round(exp_rem, 3),
            "side": side_u,
            "p_model": round(p_side, 5),
            "fee_type": ftype,
            "entry_px": fill.eff_px,
            "entry_px_15x": fill.eff_px_15x_stress,
            "shares": fill.net_shares,
            "notional_usd": fill.spent_usd,
            "edge_bps": round(net_e * 10000.0, 1),
            "edge_15x_bps": round((p_side - fill.eff_px_15x_stress) * 10000.0, 1),
            "obi": round(bk.top_k_obi(), 3),
        }
        if best is None or cand["edge_bps"] > best["edge_bps"]:
            best = cand
    return best


# ---------------------------------------------------------------------------
# Strategy 30 (T5G): Midrange Touch-Barrier vs. Expiry-Digital Reflection RV
# ---------------------------------------------------------------------------

def evaluate_t5g_barrier_vs_expiry_reflection_rv(
    *,
    asset: str,
    date_tag: str,
    event_id: str,
    barrier_market_id: str,
    barrier_question: str,
    spot: float,
    strike: float,
    direction: str,
    iv_annual: float,
    tte_days: float,
    expiry_above_yes_mid: float,
    barrier_yes_book: L2BookSnapshot,
    barrier_no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    is_weekend_utc: bool = False,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.035,
    max_edge_sanity: float = 0.22,
    tte_barrier_sec: Optional[float] = None,
    tte_expiry_sec: Optional[float] = None,
    max_horizon_diff_days: float = 1.25,
) -> Optional[Dict[str, Any]]:
    """
    `T5G_BARRIER_VS_EXPIRY_REFLECTION_RV` — Midrange (`0.18–0.82`) Crypto Touch-Barrier vs.
    Same-Strike Expiry-Digital Reflection Ratio RV (`$7.05M/24h` `hit-price`, `1%` `crypto_fees_v2`).
    Zero overlap with `T2C` (`>=88c` NO only) and `T4C` (explicitly excludes touch barriers).
    Anchors fair barrier hit probability simultaneously to:
      1. Polymarket's OWN observed same-asset/same-expiry digital probability `p_exp_pm` via the
         exact continuous reflection ratio `R = P_touch(spot, K, iv, T_barrier) / P_exp(spot, K, iv, T_expiry)`.
      2. Conservative Deribit one-touch band across `[iv * 0.94, iv * 1.08]` (with weekend vol decay
         `0.88x` during quiet Sat/Sun sessions).
    Only fires when BOTH the Polymarket-anchored reflection estimate AND the conservative Deribit
    one-touch bound agree on side & `>= 3.5c` net edge!
    """
    mid_s = str(barrier_market_id or "")
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or float(volume_usd) < 2500.0:
        return None
    tte_bar_d = (float(tte_barrier_sec) / 86400.0) if (tte_barrier_sec is not None and float(tte_barrier_sec) > 0.0) else float(tte_days)
    tte_exp_d = (float(tte_expiry_sec) / 86400.0) if (tte_expiry_sec is not None and float(tte_expiry_sec) > 0.0) else tte_bar_d
    if spot <= 0.0 or strike <= 0.0 or iv_annual <= 0.05:
        return None
    if not (0.20 <= tte_bar_d <= 14.0) or not (0.08 <= tte_exp_d <= 14.5):
        return None
    if abs(tte_bar_d - tte_exp_d) > float(max_horizon_diff_days):
        return None
    # Strictly OTM barriers (already-breached barriers are handled by R0/B4 engines)
    if direction == "UP" and spot >= strike * 0.992:
        return None
    if direction == "DOWN" and spot <= strike * 1.008:
        return None
    if not barrier_yes_book.bids or not barrier_yes_book.asks or not barrier_no_book.bids or not barrier_no_book.asks:
        return None
    if barrier_yes_book.spread > 0.05 or barrier_no_book.spread > 0.05:
        return None
    if not (0.18 <= barrier_yes_book.midpoint <= 0.82):
        return None

    # Polymarket observed directional expiry probability for the matching strike
    p_exp_pm = float(expiry_above_yes_mid) if direction == "UP" else (1.0 - float(expiry_above_yes_mid))
    if not (0.04 <= p_exp_pm <= 0.48):
        return None

    iv_eff = float(iv_annual) * (0.88 if is_weekend_utc else 1.0)
    p_exp_bs = lognormal_barrier_hit_prob(
        spot=spot, strike=strike, iv_annual=iv_eff, tte_days=tte_exp_d,
        direction=direction, is_expiry_digital=True, vol_safety_mult=1.0,
    )
    p_hit_lo = lognormal_barrier_hit_prob(
        spot=spot, strike=strike, iv_annual=iv_eff * 0.94, tte_days=tte_bar_d,
        direction=direction, is_expiry_digital=False, vol_safety_mult=1.0,
    )
    p_hit_mid = lognormal_barrier_hit_prob(
        spot=spot, strike=strike, iv_annual=iv_eff, tte_days=tte_bar_d,
        direction=direction, is_expiry_digital=False, vol_safety_mult=1.0,
    )
    p_hit_hi = lognormal_barrier_hit_prob(
        spot=spot, strike=strike, iv_annual=iv_eff * 1.08, tte_days=tte_bar_d,
        direction=direction, is_expiry_digital=False, vol_safety_mult=1.0,
    )
    if p_exp_bs <= 0.01:
        return None

    # PCL-155 (Colab NB05): Direction-aware (UP vs DOWN) empirical 1-minute Binance wick-touch
    # calibration (521,280 real 1m candles, -48.4% Sealed Holdout RMSE). Full tail-wick armor when
    # m_eff >= 1.0 (protects NO trades against DOWN crash wicks & far-OTM UP squeeze wicks) and
    # drift-neutral 30% shrinkage when m_eff < 1.0 (captures moderate-z UP sub-Gaussianity without
    # baking 6-month bear drift into bull regimes).
    _sig_rt_mid = max(1e-6, iv_eff * math.sqrt(max(1e-5, tte_bar_d / 365.0)))
    _z_mid = abs(math.log(float(strike) / float(spot))) / _sig_rt_mid
    _m_emp_1m = empirical_binance_1m_wick_multiplier(_z_mid, direction)
    _w_tte_1m = 1.0 if tte_bar_d <= 2.0 else math.sqrt(2.0 / tte_bar_d)
    _m_eff_1m = 1.0 + _w_tte_1m * (_m_emp_1m - 1.0)
    if _m_eff_1m >= 1.0:
        _p_emp_mid = min(0.999, p_hit_mid * _m_eff_1m)
        p_hit_hi = max(p_hit_hi, _p_emp_mid)
        p_hit_mid_adj = _p_emp_mid
    else:
        _damp_scale = 1.0 - 0.30 * (1.0 - _m_eff_1m)
        p_hit_lo = p_hit_lo * _damp_scale
        p_hit_mid_adj = p_hit_mid * _damp_scale

    # Exact reflection ratio bounded cleanly for same-horizon ([1.45, 2.02*tail]) or exact T_barrier != T_expiry offset
    raw_ratio = p_hit_mid_adj / p_exp_bs
    if abs(tte_bar_d - tte_exp_d) <= 1e-6:
        hi_cap_same = min(3.0, 2.02 * max(1.0, _m_eff_1m))
        refl_ratio = max(1.45, min(hi_cap_same, raw_ratio))
        p_refl_pm = max(p_exp_pm + 0.015, min(0.96, p_exp_pm * refl_ratio))
    else:
        lo_cap = (0.25 if float(max_horizon_diff_days) > 1.25 else 1.10) if tte_bar_d < tte_exp_d else 1.45
        base_hi_cap = 2.02 if tte_bar_d <= tte_exp_d else min(4.0, 2.02 * ((tte_bar_d / max(0.08, tte_exp_d)) ** 0.75))
        hi_cap = min(4.0, base_hi_cap * max(1.0, _m_eff_1m))
        refl_ratio = max(lo_cap, min(hi_cap, raw_ratio))
        if tte_bar_d < tte_exp_d and float(max_horizon_diff_days) > 1.25:
            p_refl_pm = max(0.02, min(0.96, p_exp_pm * refl_ratio))
        else:
            p_refl_pm = max(p_exp_pm + 0.015, min(0.96, p_exp_pm * refl_ratio))

    # Conservative consensus across BOTH Polymarket reflection anchor AND Deribit IV + 1m wick band!
    p_yes_cons = min(p_refl_pm, p_hit_lo)
    p_no_cons = min(1.0 - p_refl_pm, 1.0 - p_hit_hi)

    rate, exp, ftype, _ = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category="crypto"
    )
    best: Optional[Dict[str, Any]] = None
    for side_u, p_side, bk in (("YES", p_yes_cons, barrier_yes_book), ("NO", p_no_cons, barrier_no_book)):
        eff_est, _ = compute_buy_effective_price(bk.best_ask, fee_rate=rate, fee_exponent=exp, is_maker=False)
        edge = p_side - eff_est
        if edge < float(min_edge) or edge > float(max_edge_sanity):
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_side, eff_price=eff_est, nav_usd=nav_usd, kelly_fraction=0.25,
            prob_uncertainty_se=0.025, max_single_clip_pct=0.035, factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(bk, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.88, p_side - 0.015))
        if not fill.filled:
            continue
        net_e = p_side - fill.eff_px
        if net_e < float(min_edge) or net_e > float(max_edge_sanity):
            continue
        cand = {
            "track": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            "sub_engine": "BARRIER_EXPIRY_REFLECTION_BELLY",
            "execution_mode": "TAKER",
            "market_id": mid_s,
            "event_id": str(event_id),
            "cluster_id": f"REFL:{asset.upper()}:{date_tag}",
            "factor_key": f"REFL:{asset.upper()}:{date_tag}",
            "asset": asset.upper(),
            "strike": round(float(strike), 4),
            "direction": str(direction),
            "wick_1m_mult": round(_m_emp_1m, 4),
            "refl_ratio": round(refl_ratio, 4),
            "tte_barrier_d": round(tte_bar_d, 4),
            "tte_expiry_d": round(tte_exp_d, 4),
            "p_exp_pm": round(p_exp_pm, 4),
            "p_refl_pm": round(p_refl_pm, 4),
            "question": str(barrier_question)[:100],
            "side": side_u,
            "p_model": round(p_side, 5),
            "fee_type": ftype,
            "entry_px": fill.eff_px,
            "entry_px_15x": fill.eff_px_15x_stress,
            "shares": fill.net_shares,
            "notional_usd": fill.spent_usd,
            "edge_bps": round(net_e * 10000.0, 1),
            "edge_15x_bps": round((p_side - fill.eff_px_15x_stress) * 10000.0, 1),
            "obi": round(bk.top_k_obi(), 3),
        }
        if best is None or cand["edge_bps"] > best["edge_bps"]:
            best = cand
    if best is not None:
        return best

    # PCL-160 (`POL-27` / `POL-28`): `0%`-fee `POST_ONLY_MAKER` fallback matching `T4C` (`PCL-070`)
    # so `crypto_fees_v2` (`~160-360 bps` midrange taker drag) does not starve `>= +300 bps` barriers.
    maker_min_edge = max(0.030, float(min_edge) * 0.75)
    for side_u, p_side, bk in (("YES", p_yes_cons, barrier_yes_book), ("NO", p_no_cons, barrier_no_book)):
        if not bk.bids or not bk.asks or bk.spread > 0.05 or not (0.12 <= bk.best_bid <= 0.88):
            continue
        tk = canonical_tick_size(bk.best_bid)
        cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
        lim_px, _ = snap_price_to_tick(
            min(0.88, bk.best_ask - tk, p_side - maker_min_edge, cand_px),
            "BUY",
            tk,
        )
        if lim_px < 0.12 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
            continue
        net_e = p_side - lim_px
        if net_e < maker_min_edge or net_e > float(max_edge_sanity):
            continue
        notional_m = upk_fractional_kelly_notional(
            p_model=p_side,
            eff_price=lim_px,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.025,
            max_single_clip_pct=0.035,
            factor_headroom_usd=factor_headroom_usd,
        )
        sh_m = round(notional_m / lim_px, 4)
        if sh_m < MIN_ORDER_SHARES:
            continue
        eff_15x_m = round(min(0.92, lim_px + 0.005), 5)
        cand_m = {
            "track": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            "sub_engine": "BARRIER_EXPIRY_REFLECTION_BELLY_MAKER",
            "execution_mode": "POST_ONLY_MAKER",
            "market_id": mid_s,
            "event_id": str(event_id),
            "cluster_id": f"REFL:{asset.upper()}:{date_tag}",
            "factor_key": f"REFL:{asset.upper()}:{date_tag}",
            "asset": asset.upper(),
            "strike": round(float(strike), 4),
            "direction": str(direction),
            "wick_1m_mult": round(_m_emp_1m, 4),
            "refl_ratio": round(refl_ratio, 4),
            "tte_barrier_d": round(tte_bar_d, 4),
            "tte_expiry_d": round(tte_exp_d, 4),
            "p_exp_pm": round(p_exp_pm, 4),
            "p_refl_pm": round(p_refl_pm, 4),
            "question": str(barrier_question)[:100],
            "side": side_u,
            "p_model": round(p_side, 5),
            "fee_type": "zero_fee_maker",
            "limit_px": lim_px,
            "entry_px": lim_px,
            "entry_px_15x": eff_15x_m,
            "shares": sh_m,
            "notional_usd": round(sh_m * lim_px, 4),
            "edge_bps": round(net_e * 10000.0, 1),
            "edge_15x_bps": round((p_side - eff_15x_m) * 10000.0, 1),
            "quote_ttl_sec": 300.0,
            "cancel_on_mid_drop": 0.025,
            "obi": round(bk.top_k_obi(), 3),
        }
        if best is None or cand_m["edge_bps"] > best["edge_bps"]:
            best = cand_m
    return best


def evaluate_t5g_deribit_1m_wick_post_rollover_maker(
    *,
    asset: str,
    date_tag: str,
    event_id: str,
    barrier_market_id: str,
    barrier_question: str,
    spot: float,
    strike: float,
    direction: str,
    iv_annual: float,
    tte_days: float,
    barrier_yes_book: L2BookSnapshot,
    barrier_no_book: L2BookSnapshot,
    volume_usd: float,
    is_weekend_utc: bool = False,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.040,
    max_edge_sanity: float = 0.22,
    tte_barrier_sec: Optional[float] = None,
    min_tte_days: float = 0.20,
    max_tte_days: float = 0.75,
) -> Optional[Dict[str, Any]]:
    """
    PCL-164 Post-Rollover (`15:05-05:00 UTC`) `T5G` Fallback:
    When same-day `17:00 UTC` expiry digitals have dropped `< 0.08d` or expired (`exp_rows` empty),
    evaluates remaining same-day weekly/daily touch barriers (`0.20 <= tte_bar_d <= 0.75`, e.g.
    `"December 7-13"` ending `05:00 UTC` next day) strictly via `0%`-fee `POST_ONLY_MAKER` using
    `PCL-155`'s empirically calibrated `1m` Binance wick-touch model + widened conservative Deribit
    IV uncertainty band (`[iv_eff * 0.90, iv_eff * 1.12]`) and stricter `>= +400 bps` net maker edge.
    """
    mid_s = str(barrier_market_id or "")
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or float(volume_usd) < 2500.0:
        return None
    tte_bar_d = (
        float(tte_barrier_sec) / 86400.0
        if (tte_barrier_sec is not None and float(tte_barrier_sec) > 0.0)
        else float(tte_days)
    )
    if spot <= 0.0 or strike <= 0.0 or iv_annual <= 0.05:
        return None
    if not (float(min_tte_days) <= tte_bar_d <= float(max_tte_days)):
        return None
    if direction == "UP" and spot >= strike * 0.992:
        return None
    if direction == "DOWN" and spot <= strike * 1.008:
        return None
    if not barrier_yes_book.bids or not barrier_yes_book.asks or not barrier_no_book.bids or not barrier_no_book.asks:
        return None
    if barrier_yes_book.spread > 0.05 or barrier_no_book.spread > 0.05:
        return None
    if not (0.18 <= barrier_yes_book.midpoint <= 0.82):
        return None

    iv_eff = float(iv_annual) * (0.88 if is_weekend_utc else 1.0)
    p_hit_lo = lognormal_barrier_hit_prob(
        spot=spot, strike=strike, iv_annual=iv_eff * 0.90, tte_days=tte_bar_d,
        direction=direction, is_expiry_digital=False, vol_safety_mult=1.0,
    )
    p_hit_mid = lognormal_barrier_hit_prob(
        spot=spot, strike=strike, iv_annual=iv_eff, tte_days=tte_bar_d,
        direction=direction, is_expiry_digital=False, vol_safety_mult=1.0,
    )
    p_hit_hi = lognormal_barrier_hit_prob(
        spot=spot, strike=strike, iv_annual=iv_eff * 1.12, tte_days=tte_bar_d,
        direction=direction, is_expiry_digital=False, vol_safety_mult=1.0,
    )

    _sig_rt_mid = max(1e-6, iv_eff * math.sqrt(max(1e-5, tte_bar_d / 365.0)))
    _z_mid = abs(math.log(float(strike) / float(spot))) / _sig_rt_mid
    _m_emp_1m = empirical_binance_1m_wick_multiplier(_z_mid, direction)
    _w_tte_1m = 1.0 if tte_bar_d <= 2.0 else math.sqrt(2.0 / tte_bar_d)
    _m_eff_1m = 1.0 + _w_tte_1m * (_m_emp_1m - 1.0)
    if _m_eff_1m >= 1.0:
        _p_emp_mid = min(0.999, p_hit_mid * _m_eff_1m)
        p_hit_hi = max(p_hit_hi, _p_emp_mid)
        p_hit_mid_adj = _p_emp_mid
    else:
        _damp_scale = 1.0 - 0.30 * (1.0 - _m_eff_1m)
        p_hit_lo = p_hit_lo * _damp_scale
        p_hit_mid_adj = p_hit_mid * _damp_scale

    p_yes_cons = max(0.001, min(0.999, p_hit_lo))
    p_no_cons = max(0.001, min(0.999, 1.0 - p_hit_hi))
    maker_min_edge = max(0.040, float(min_edge))
    best: Optional[Dict[str, Any]] = None
    for side_u, p_side, bk in (("YES", p_yes_cons, barrier_yes_book), ("NO", p_no_cons, barrier_no_book)):
        if not bk.bids or not bk.asks or bk.spread > 0.05 or not (0.12 <= bk.best_bid <= 0.88):
            continue
        tk = canonical_tick_size(bk.best_bid)
        cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
        lim_px, _ = snap_price_to_tick(
            min(0.88, bk.best_ask - tk, p_side - maker_min_edge, cand_px),
            "BUY",
            tk,
        )
        if lim_px < 0.12 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
            continue
        net_e = p_side - lim_px
        if net_e < maker_min_edge or net_e > float(max_edge_sanity):
            continue
        notional_m = upk_fractional_kelly_notional(
            p_model=p_side,
            eff_price=lim_px,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=0.030,
            max_single_clip_pct=0.035,
            factor_headroom_usd=factor_headroom_usd,
        )
        sh_m = round(notional_m / lim_px, 4)
        if sh_m < MIN_ORDER_SHARES:
            continue
        eff_15x_m = round(min(0.92, lim_px + 0.005), 5)
        cand_m = {
            "track": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
            "sub_engine": "BARRIER_DERIBIT_1M_WICK_POST_ROLLOVER_MAKER",
            "execution_mode": "POST_ONLY_MAKER",
            "market_id": mid_s,
            "event_id": str(event_id),
            "cluster_id": f"REFL:{asset.upper()}:{date_tag}",
            "factor_key": f"REFL:{asset.upper()}:{date_tag}",
            "asset": asset.upper(),
            "strike": round(float(strike), 4),
            "direction": str(direction),
            "wick_1m_mult": round(_m_emp_1m, 4),
            "refl_ratio": 0.0,
            "tte_barrier_d": round(tte_bar_d, 4),
            "tte_expiry_d": 0.0,
            "p_exp_pm": 0.0,
            "p_refl_pm": round(p_hit_mid_adj, 5),
            "question": str(barrier_question)[:100],
            "side": side_u,
            "p_model": round(p_side, 5),
            "fee_type": "zero_fee_maker",
            "limit_px": lim_px,
            "entry_px": lim_px,
            "entry_px_15x": eff_15x_m,
            "shares": sh_m,
            "notional_usd": round(sh_m * lim_px, 4),
            "edge_bps": round(net_e * 10000.0, 1),
            "edge_15x_bps": round((p_side - eff_15x_m) * 10000.0, 1),
            "quote_ttl_sec": 300.0,
            "cancel_on_mid_drop": 0.025,
            "obi": round(bk.top_k_obi(), 3),
        }
        if best is None or cand_m["edge_bps"] > best["edge_bps"]:
            best = cand_m
    return best


# ---------------------------------------------------------------------------
# Strategy 31 (T5H): Esports Post-Map-1 Intermission & UFC/Tennis Trees
# ---------------------------------------------------------------------------

def evaluate_t5h_esports_postmap1_and_combat_trees(
    *,
    sport_kind: str,  # "ESPORTS_POST_MAP1" | "UFC_PARTITION" | "TENNIS_BO3"
    event_id: str,
    market_id: str,
    question: str,
    p_yes_model: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.030,
    max_edge_sanity: float = 0.20,
    game_start_ts: float = 0.0,
    diag_meta: Optional[Mapping[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    `T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES` — Zero-Oracle Internal Probability Tree RV (`0%` Maker):
      - `ESPORTS_POST_MAP1`: Once Map 1 settles (`1-0`), during the calm 10–15m intermission enforces
        `P(Match | 1-0) = 2q - q^2` and `P(Dog +1.5) == P(Over 2.5) == P(Dog Map 2) == 1 - q`.
      - `UFC_PARTITION`: Enforces `P(Goes Distance) == P(Decision) == 1 - P(KO) - P(Sub)` and
        `P(FighterA KO) + P(FighterB KO) == P(Fight KO)` across UFC's 19–27 sub-markets.
      - `TENNIS_BO3`: Extends BO3 cubic `q^2(3-2q)` set-tree math to void-safe tennis matches.
    Strictly executes via `0%`-fee `POST_ONLY_MAKER` to neutralize `5%` `sports_fees_v3` taker drag!
    """
    mid_s = str(market_id or "")
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or float(volume_usd) < 300.0:
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    if yes_book.spread > 0.08 or no_book.spread > 0.08:
        return None
    p_y = max(0.02, min(0.98, float(p_yes_model)))
    sk_u = str(sport_kind or "UFC_PARTITION").strip().upper()
    best: Optional[Dict[str, Any]] = None
    for side_u, p_side, bk in (("YES", p_y, yes_book), ("NO", 1.0 - p_y, no_book)):
        tk = canonical_tick_size(bk.best_bid)
        cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
        lim_px, _ = snap_price_to_tick(min(bk.best_ask - tk, p_side - float(min_edge), cand_px), "BUY", tk)
        if lim_px < 0.05 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
            continue
        edge = p_side - lim_px
        if edge < float(min_edge) or edge > float(max_edge_sanity):
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_side, eff_price=lim_px, nav_usd=nav_usd, kelly_fraction=0.25,
            prob_uncertainty_se=0.025, max_single_clip_pct=0.035, factor_headroom_usd=factor_headroom_usd,
        )
        sh = round(notional / lim_px, 4)
        if sh < MIN_ORDER_SHARES:
            continue
        eff_15x = round(min(0.985, lim_px + 0.005), 5)
        cand: Dict[str, Any] = {
            "track": "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
            "sub_engine": sk_u,
            "execution_mode": "POST_ONLY_MAKER",
            "market_id": mid_s,
            "event_id": str(event_id),
            "cluster_id": f"CTREE:{sk_u}:{event_id}",
            "factor_key": f"CTREE:{sk_u}:{event_id}",
            "question": str(question)[:100],
            "side": side_u,
            "p_model": round(p_side, 5),
            "fee_type": "zero_fee_maker",
            "limit_px": lim_px,
            "entry_px": lim_px,
            "entry_px_15x": eff_15x,
            "shares": sh,
            "notional_usd": round(sh * lim_px, 4),
            "edge_bps": round(edge * 10000.0, 1),
            "edge_15x_bps": round((p_side - eff_15x) * 10000.0, 1),
            "quote_ttl_sec": 900.0 if sk_u != "ESPORTS_POST_MAP1" else 480.0,
            "cancel_on_mid_drop": 0.020,
            "game_start_ts": round(float(game_start_ts), 3),
            "obi": round(bk.top_k_obi(), 3),
        }
        if isinstance(diag_meta, Mapping):
            for dk, dv in diag_meta.items():
                if dk not in cand:
                    cand[dk] = dv
        if best is None or cand["edge_bps"] > best["edge_bps"]:
            best = cand
    return best


# ---------------------------------------------------------------------------
# Strategy 32 (T5I): NegRisk Contender-Elimination Mass Renormalization
# ---------------------------------------------------------------------------

def evaluate_t5i_negrisk_elimination_spillover(
    *,
    event_id: str,
    title: str,
    neg_risk: bool,
    neg_risk_augmented: bool,
    legs: Sequence[Dict[str, Any]],  # [{"market_id","question","mid_prev","yes_book","volume_usd","fees_enabled","fee_type","category"}]
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_shed_mass: float = 0.075,
    min_edge: float = 0.030,
    max_edge_sanity: float = 0.16,
) -> Optional[Dict[str, Any]]:
    """
    `T5I_NEGRISK_ELIMINATION_SPILLOVER` — Conservation-of-Probability Renormalization Lag.
    On closed multi-outcome NegRisk slates (`neg_risk == True`, `neg_risk_augmented == False`,
    `3 <= N <= 35`), when one or more contenders crash sharply (`delta <= -0.075` over rolling window,
    dropping total slate sum below `0.985`), conservation of probability forces the shed mass onto
    surviving contenders proportionally: `p_fair_j = p_prev_j * (1 + shed_mass / surv_sum)`.
    Buys the most lagging liquid top contender (`0.10 <= mid <= 0.80`) before market makers re-quote!
    """
    if not neg_risk or neg_risk_augmented or not (3 <= len(legs) <= 35):
        return None
    valid = []
    for lg in legs:
        mid_id = str(lg.get("market_id") or "")
        yb = lg.get("yes_book")
        mp = sf(lg.get("mid_prev"), -1.0)
        if not mid_id or mid_id in FROZEN_KMIA_MARKET_IDS or not isinstance(yb, L2BookSnapshot):
            continue
        if not yb.bids or not yb.asks or mp <= 0.0:
            continue
        valid.append((lg, yb, mp, yb.midpoint - mp))
    if len(valid) < 3:
        return None

    shed_mass = sum(-d for _, _, _, d in valid if d <= -0.04)
    cur_sum = sum(yb.midpoint for _, yb, _, _ in valid)
    prev_sum = sum(mp for _, _, mp, _ in valid)
    # Require a genuine contender crash (`shed_mass >= 7.5c`) AND slate currently under-adjusted (`cur_sum < prev_sum - 0.03`)
    if shed_mass < float(min_shed_mass) or cur_sum >= min(1.01, prev_sum - 0.030):
        return None

    surv_prev_sum = sum(mp for _, _, mp, d in valid if d > -0.04)
    if surv_prev_sum < 0.25:
        return None

    # Conservative 75% proportional capture of shed mass (allows for residual slate overround)
    rebal_scale = 1.0 + (0.75 * shed_mass / surv_prev_sum)
    best: Optional[Dict[str, Any]] = None
    for lg, yb, mp, delta in valid:
        if delta <= -0.02 or sf(lg.get("volume_usd"), 0.0) < 2000.0:
            continue
        if yb.spread > 0.05 or not (0.10 <= yb.midpoint <= 0.80):
            continue
        p_fair = max(0.05, min(0.95, mp * rebal_scale))
        expected_lift = p_fair - mp
        # Only buy if this survivor has captured < 40% of its implied renormalization lift!
        if expected_lift < 0.025 or delta > 0.40 * expected_lift:
            continue
        rate, exp, ftype, _ = resolve_canonical_fee_params(
            fees_enabled=lg.get("fees_enabled"), fee_type=lg.get("fee_type"),
            category=str(lg.get("category") or "other"),
        )
        eff_est, _ = compute_buy_effective_price(yb.best_ask, fee_rate=rate, fee_exponent=exp, is_maker=False)
        edge = p_fair - eff_est
        if edge < float(min_edge) or edge > float(max_edge_sanity):
            continue
        notional = upk_fractional_kelly_notional(
            p_model=p_fair, eff_price=eff_est, nav_usd=nav_usd, kelly_fraction=0.25,
            prob_uncertainty_se=0.022, max_single_clip_pct=0.035, factor_headroom_usd=factor_headroom_usd,
        )
        fill = simulate_l2_buy_sweep(yb, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.88, p_fair - 0.010))
        if not fill.filled:
            continue
        net_e = p_fair - fill.eff_px
        if net_e < float(min_edge) or net_e > float(max_edge_sanity):
            continue
        cand = {
            "track": "T5I_NEGRISK_ELIMINATION_SPILLOVER",
            "sub_engine": "NEGRISK_ELIMINATION_RENORM_YES",
            "execution_mode": "TAKER",
            "market_id": str(lg["market_id"]),
            "event_id": str(event_id),
            "cluster_id": f"SPILL:{event_id}",
            "factor_key": f"SPILL:{event_id}",
            "title": str(title)[:80],
            "question": str(lg.get("question") or "")[:100],
            "shed_mass": round(shed_mass, 4),
            "slate_cur_sum": round(cur_sum, 4),
            "side": "YES",
            "p_model": round(p_fair, 5),
            "fee_type": ftype,
            "entry_px": fill.eff_px,
            "entry_px_15x": fill.eff_px_15x_stress,
            "shares": fill.net_shares,
            "notional_usd": fill.spent_usd,
            "edge_bps": round(net_e * 10000.0, 1),
            "edge_15x_bps": round((p_fair - fill.eff_px_15x_stress) * 10000.0, 1),
            "obi": round(yb.top_k_obi(), 3),
        }
        if best is None or cand["edge_bps"] > best["edge_bps"]:
            best = cand
    return best


# ---------------------------------------------------------------------------
# Strategy 33 (T5J): Exhausted Up-Spike Fade, Augmented-NO & Negation Polarity
# ---------------------------------------------------------------------------

_T5J_HYP012R_FUNDAMENTAL_BLOCK_RE = re.compile(
    r"(?:°\s*[fc]\b|\b(?:temperature|highest temp|lowest temp|fahrenheit|celsius|weather|rainfall|snowfall|hurricane|"
    r"bitcoin|btc|ethereum|eth|solana|sol|xrp|ripple|dogecoin|doge|hyperliquid|hype|avalanche|avax|crypto|"
    r"tweet|tweets|elon musk|truth social|earthquake|earthquakes)\b|"
    r"\b(?:dip|dips|reach|hit|above|below)\s+(?:to\s+)?\$\d)",
    re.IGNORECASE,
)


def is_t5j_hyp012r_fundamental_excluded(question: str) -> bool:
    """PCL-069: Blocks fundamental weather/temperature, crypto-price, and tweet/count repricings from HYP-012R fade."""
    return bool(_T5J_HYP012R_FUNDAMENTAL_BLOCK_RE.search(str(question or "")))


def evaluate_t5j_zero_fee_upspike_fade_and_polarity(
    *,
    event_id: str,
    market_id: str,
    question: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    tte_days: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    uma_status: str = "",
    neg_risk_augmented: bool = False,
    event_market_count: int = 1,
    event_yes_mid_sum: float = 1.0,
    spike_delta_4h: Optional[float] = None,
    dp5m_yes: Optional[float] = None,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.015,
    max_tte_days: float = 30.0,
) -> Optional[Dict[str, Any]]:
    """
    `T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY` — Ports Deliverable B's 3 highest-BSS behavioral edges
    (`HYP-012R` Up-Spike Fade, `HYP-007R` Augmented Contender NO, `HYP-018` Negation Polarity YES)
    into Barbell on calm `0%`/`1%`-fee `<= 30d` markets via `0%`-fee `POST_ONLY_MAKER` with `2c`
    adverse-move cancel and early `$0.990` recycle!
    """
    mid_s = str(market_id or "")
    ql = str(question or "").lower()
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or "kmia" in ql or "miami" in ql:
        return None
    if str(uma_status or "").strip().lower() == "disputed":
        return None
    if any(w in ql for w in _T4D_SUBJECTIVE_BLOCK_WORDS):
        return None
    if not (0.5 <= float(tte_days) <= float(max_tte_days)) or float(volume_usd) < 3500.0:
        return None
    ft_low = str(fee_type or "").strip().lower()
    if fees_enabled is True and ft_low not in _T4D_ALLOWED_LOW_FEE_TYPES:
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    if yes_book.spread > 0.05 or no_book.spread > 0.05:
        return None

    y_mid = yes_book.midpoint
    chosen: Optional[Tuple[str, str, float, L2BookSnapshot, float]] = None  # (sub_engine, side, p_side, bk, max_clip_pct)

    # Sub-engine A: Exhausted Narrative Up-Spike Fade (`HYP-012R`, `0` free parameters)
    # Requires YES surged >= +10c over rolling window AND 5m momentum has stalled (not chasing breaking news!)
    # PCL-069: Strictly exclude fundamental weather/temperature, crypto-price, and tweet-count repricings!
    if (
        (not is_t5j_hyp012r_fundamental_excluded(question))
        and spike_delta_4h is not None
        and float(spike_delta_4h) >= 0.10
        and (dp5m_yes is None or float(dp5m_yes) <= 0.005)
        and yes_book.top_k_obi() <= 0.15
        and 0.18 <= y_mid <= 0.78
    ):
        p_yes_hat = max(0.05, y_mid - 0.35 * max(0.0, float(spike_delta_4h) - 0.06))
        chosen = ("HYP012R_UPSPIKE_FADE_MAKER", "NO", 1.0 - p_yes_hat, no_book, 0.030)

    # Sub-engine B: `negRiskAugmented` Mid-Tier Contender Salience NO (`HYP-007R`)
    elif (
        neg_risk_augmented
        and int(event_market_count) >= 5
        and float(event_yes_mid_sum) >= 1.06
        and 0.08 <= y_mid <= 0.28
        and "other" not in ql
    ):
        p_yes_hat = y_mid / max(1.06, float(event_yes_mid_sum))
        chosen = ("HYP007R_AUGMENTED_NO_MAKER", "NO", max(0.70, min(0.96, 1.0 - p_yes_hat)), no_book, 0.025)

    # Sub-engine C: Semantic Negation Polarity Status-Quo YES (`HYP-018`)
    elif has_negation_polarity(question) and 0.84 <= y_mid <= 0.96:
        # Retail overpays for dramatic NO on negated questions -> apply 0.80 longshot haircut to NO leg!
        p_no_mkt = 1.0 - y_mid
        p_yes_hat = max(0.85, min(0.990, 1.0 - 0.80 * p_no_mkt))
        chosen = ("HYP018_POLARITY_YES_MAKER", "YES", p_yes_hat, yes_book, 0.025)

    if chosen is None:
        return None

    sub_eng, side_u, p_side, bk, max_clip_pct = chosen
    if bk.top_k_obi() < -0.25:
        return None
    tk = canonical_tick_size(bk.best_bid)
    raw_lim = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
    lim_px, _ = snap_price_to_tick(min(0.970, bk.best_ask - tk, raw_lim, p_side - float(min_edge)), "BUY", tk)
    if lim_px < 0.08 or lim_px >= bk.best_ask - 1e-9:
        return None
    edge = p_side - lim_px
    if edge < float(min_edge) or edge > 0.15:
        return None
    notional = upk_fractional_kelly_notional(
        p_model=p_side, eff_price=lim_px, nav_usd=nav_usd, kelly_fraction=0.20,
        prob_uncertainty_se=0.018, max_single_clip_pct=max_clip_pct, factor_headroom_usd=factor_headroom_usd,
    )
    sh = round(notional / lim_px, 4)
    if sh < MIN_ORDER_SHARES:
        return None
    eff_15x = round(min(0.985, lim_px + 0.004), 5)
    return {
        "track": "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
        "sub_engine": sub_eng,
        "execution_mode": "POST_ONLY_MAKER",
        "market_id": mid_s,
        "event_id": str(event_id),
        "cluster_id": f"BEHAV:{sub_eng[:7]}:{event_id}",
        "factor_key": f"BEHAV:{sub_eng[:7]}:{event_id}",
        "question": str(question)[:100],
        "side": side_u,
        "yes_mid": round(y_mid, 4),
        "p_model": round(p_side, 5),
        "tte_days": round(float(tte_days), 2),
        "fee_type": "zero_fee_maker",
        "limit_px": lim_px,
        "entry_px": lim_px,
        "entry_px_15x": eff_15x,
        "shares": sh,
        "notional_usd": round(sh * lim_px, 4),
        "edge_bps": round(edge * 10000.0, 1),
        "edge_15x_bps": round((p_side - eff_15x) * 10000.0, 1),
        "quote_ttl_sec": 3600.0,
        "cancel_on_mid_drop": 0.020,
        "early_recycle_bid_px": 0.990,
        "obi": round(bk.top_k_obi(), 3),
    }


# ---------------------------------------------------------------------------
# PCL-073 Wave-4 Orthogonal Zero-Parameter Surface & Tree Tournament Tracks (`T6A`–`T6E`)
# ---------------------------------------------------------------------------

def power_devig_probs(raw_probs: Sequence[float]) -> Optional[List[float]]:
    """
    Exact multiplicative power-method de-vigging (`sum_i q_i^k = 1.0`, Shin/Clarke power method)
    for 2-way or N-way market midpoints `q_i in (0.001, 0.999)`.
    Strictly accounts for favorite-longshot vig distribution across outcomes.
    """
    qs = [sf(x, -1.0) for x in raw_probs]
    if len(qs) < 2 or any(not (0.001 < q < 0.999) for q in qs):
        return None
    raw_sum = sum(qs)
    if raw_sum <= 0.0:
        return None
    if abs(raw_sum - 1.0) <= 1e-7:
        return [round(q / raw_sum, 6) for q in qs]
    lo_k, hi_k = 0.02, 20.0
    while sum(q ** hi_k for q in qs) > 1.0 and hi_k < 200.0:
        hi_k *= 2.0
    if sum(q ** lo_k for q in qs) < 1.0 or sum(q ** hi_k for q in qs) > 1.0:
        return [round(q / raw_sum, 6) for q in qs]
    for _ in range(48):
        mid_k = 0.5 * (lo_k + hi_k)
        if sum(q ** mid_k for q in qs) > 1.0:
            lo_k = mid_k
        else:
            hi_k = mid_k
    k_star = 0.5 * (lo_k + hi_k)
    adj = [q ** k_star for q in qs]
    s_adj = sum(adj)
    if s_adj <= 1e-9:
        return None
    return [round(v / s_adj, 6) for v in adj]


def dixon_coles_goal_matrix(
    lam_home: float,
    lam_away: float,
    *,
    rho: float = -0.09,
    max_goals: int = 12,
) -> List[List[float]]:
    """
    Exact Dixon-Coles (1997) bivariate Poisson goal score matrix `P(H = x, A = y)` on `0 <= x, y <= max_goals`
    with low-score correlation parameter `rho` adjusting `(0,0), (0,1), (1,0), (1,1)` cells.
    Normalized to sum strictly to `1.0`.
    """
    lh = max(0.05, min(6.5, float(lam_home)))
    la = max(0.05, min(6.5, float(lam_away)))
    mg = max(6, min(16, int(max_goals)))
    # Enforce Dixon-Coles positivity constraints on tau_{lh, la}(x, y)
    rho_lo = max(-0.25, -0.98 / max(1e-6, lh * la), -0.98 / max(1e-6, lh), -0.98 / max(1e-6, la))
    rho_hi = min(0.25, 0.98, 0.98 / max(1e-6, lh * la))
    r = max(rho_lo, min(rho_hi, float(rho)))

    ph = [0.0] * (mg + 1)
    pa = [0.0] * (mg + 1)
    ph[0] = math.exp(-lh)
    pa[0] = math.exp(-la)
    for k in range(1, mg + 1):
        ph[k] = ph[k - 1] * lh / float(k)
        pa[k] = pa[k - 1] * la / float(k)

    mat: List[List[float]] = []
    tot = 0.0
    for h in range(mg + 1):
        row: List[float] = []
        for a in range(mg + 1):
            tau = 1.0
            if h == 0 and a == 0:
                tau = 1.0 - lh * la * r
            elif h == 0 and a == 1:
                tau = 1.0 + lh * r
            elif h == 1 and a == 0:
                tau = 1.0 + la * r
            elif h == 1 and a == 1:
                tau = 1.0 - r
            val = max(0.0, ph[h] * pa[a] * tau)
            row.append(val)
            tot += val
        mat.append(row)

    if tot > 1e-12:
        inv = 1.0 / tot
        for h in range(mg + 1):
            for a in range(mg + 1):
                mat[h][a] *= inv
    return mat


def dixon_coles_derivative_prob(
    mat: Sequence[Sequence[float]],
    *,
    kind: str,
    line: float = 0.0,
    is_home_team: bool = True,
) -> Optional[float]:
    """
    Integrates a normalized Dixon-Coles goal matrix to price full-game `.5`-hook soccer derivatives:
      - `kind == "SPREAD"`    : `P((H - A) + line > 0)` if `is_home_team` else `P((A - H) + line > 0)`
      - `kind == "TOTAL"`     : `P(H + A > line)` (`Over`)
      - `kind == "TEAM_TOTAL"`: `P(H > line)` if `is_home_team` else `P(A > line)` (`Over`)
      - `kind == "BTTS"`      : `P(H >= 1 and A >= 1)` (`Both Teams to Score == Yes`)
    Rejects integer pushable lines on `SPREAD`/`TOTAL`/`TEAM_TOTAL`.
    """
    ku = str(kind or "").strip().upper()
    if ku in ("SPREAD", "TOTAL", "TEAM_TOTAL"):
        av = abs(float(line))
        if abs((av * 2.0) - round(av * 2.0)) > 0.02 or abs(av - round(av)) < 0.25:
            return None
    n = len(mat)
    if n < 5:
        return None
    acc = 0.0
    if ku == "BTTS":
        for h in range(1, n):
            row = mat[h]
            for a in range(1, len(row)):
                acc += row[a]
        return max(0.001, min(0.999, acc))
    if ku == "TOTAL":
        ln = float(line)
        for h in range(n):
            row = mat[h]
            for a in range(len(row)):
                if (h + a) > ln:
                    acc += row[a]
        return max(0.001, min(0.999, acc))
    if ku == "TEAM_TOTAL":
        ln = float(line)
        for h in range(n):
            row = mat[h]
            for a in range(len(row)):
                g = h if is_home_team else a
                if g > ln:
                    acc += row[a]
        return max(0.001, min(0.999, acc))
    if ku == "SPREAD":
        ln = float(line)
        for h in range(n):
            row = mat[h]
            for a in range(len(row)):
                diff = (h - a) if is_home_team else (a - h)
                if (diff + ln) > 0.0:
                    acc += row[a]
        return max(0.001, min(0.999, acc))
    return None


def solve_dixon_coles_lambdas(
    p_home: float,
    p_draw: float,
    p_away: float,
    *,
    ou_line: Optional[float] = None,
    p_over: Optional[float] = None,
    rho: float = -0.09,
) -> Optional[Tuple[float, float, float]]:
    """
    Deterministic log-space pattern-search solver recovering `(lam_home, lam_away, rmse)` from
    de-vigged 3-way moneyline `(p_home, p_draw, p_away)` plus optional full-game `O/U` total anchor.
    Executes in `< 0.5ms` pure Python with zero external libraries.
    """
    ph_t, pd_t, pa_t = float(p_home), float(p_draw), float(p_away)
    if not (0.03 <= ph_t <= 0.93 and 0.06 <= pd_t <= 0.50 and 0.03 <= pa_t <= 0.93):
        return None
    s3 = ph_t + pd_t + pa_t
    if abs(s3 - 1.0) > 0.03:
        return None
    ph_t, pd_t, pa_t = ph_t / s3, pd_t / s3, pa_t / s3

    use_ou = (
        ou_line is not None
        and p_over is not None
        and 0.5 <= float(ou_line) <= 5.5
        and 0.08 <= float(p_over) <= 0.92
    )

    def _loss(u_h: float, u_a: float) -> Tuple[float, int]:
        lh = math.exp(u_h)
        la = math.exp(u_a)
        mat = dixon_coles_goal_matrix(lh, la, rho=rho, max_goals=11)
        m_h, m_d, m_a, m_ov = 0.0, 0.0, 0.0, 0.0
        ln_ou = float(ou_line) if use_ou and ou_line is not None else 2.5
        for h_i, row in enumerate(mat):
            for a_i, pv in enumerate(row):
                if h_i > a_i:
                    m_h += pv
                elif h_i == a_i:
                    m_d += pv
                else:
                    m_a += pv
                if use_ou and (h_i + a_i) > ln_ou:
                    m_ov += pv
        sq = (m_h - ph_t) ** 2 + 1.35 * ((m_d - pd_t) ** 2) + (m_a - pa_t) ** 2
        n_terms = 3
        if use_ou and p_over is not None:
            sq += 1.15 * ((m_ov - float(p_over)) ** 2)
            n_terms = 4
        return sq, n_terms

    # Analytic warm-start from expected total goals & win-share ratio
    tot0 = max(1.4, min(4.2, -math.log(max(0.08, min(0.45, pd_t))) * 1.90))
    share_h = max(0.12, min(0.88, (ph_t + 0.5 * pd_t)))
    u_h = math.log(max(0.18, min(4.5, tot0 * share_h)))
    u_a = math.log(max(0.18, min(4.5, tot0 * (1.0 - share_h))))
    best_sq, n_t = _loss(u_h, u_a)

    step = 0.28
    dirs = ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0), (1.0, 1.0), (-1.0, -1.0), (1.0, -1.0), (-1.0, 1.0))
    for _ in range(32):
        improved = False
        for dh, da in dirs:
            nh = max(math.log(0.12), min(math.log(5.2), u_h + step * dh))
            na = max(math.log(0.12), min(math.log(5.2), u_a + step * da))
            cand_sq, _ = _loss(nh, na)
            if cand_sq + 1e-12 < best_sq:
                u_h, u_a, best_sq = nh, na, cand_sq
                improved = True
        if not improved:
            step *= 0.5
            if step < 1e-4:
                break

    lh_f = math.exp(u_h)
    la_f = math.exp(u_a)
    # Compute unweighted RMSE across the fitted observable probabilities
    mat_f = dixon_coles_goal_matrix(lh_f, la_f, rho=rho, max_goals=12)
    mh, md, ma = 0.0, 0.0, 0.0
    for hi, rw in enumerate(mat_f):
        for ai, pv in enumerate(rw):
            if hi > ai:
                mh += pv
            elif hi == ai:
                md += pv
            else:
                ma += pv
    err_terms = [(mh - ph_t) ** 2, (md - pd_t) ** 2, (ma - pa_t) ** 2]
    if use_ou and ou_line is not None and p_over is not None:
        p_ov_m = dixon_coles_derivative_prob(mat_f, kind="TOTAL", line=float(ou_line))
        if p_ov_m is not None:
            err_terms.append((p_ov_m - float(p_over)) ** 2)
    rmse = math.sqrt(sum(err_terms) / len(err_terms))
    if not (0.14 <= lh_f <= 4.9 and 0.14 <= la_f <= 4.9):
        return None
    return round(lh_f, 5), round(la_f, 5), round(rmse, 5)


def evaluate_t6a_soccer_dixon_coles_tree_rv(
    *,
    event_id: str,
    match_title: str,
    home_team: str,
    away_team: str,
    ml_home_yes_book: L2BookSnapshot,
    ml_draw_yes_book: L2BookSnapshot,
    ml_away_yes_book: L2BookSnapshot,
    submarkets: Sequence[Mapping[str, Any]],
    game_start_ts: float = 0.0,
    now_ts: float = 0.0,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.025,
    max_edge_sanity: float = 0.16,
    max_anchor_rmse: float = 0.025,
) -> Optional[Dict[str, Any]]:
    """
    `T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV` — Pre-Game Soccer 3-Way Moneyline + Total -> `- More Markets`
    Dixon-Coles (1997) Bivariate Poisson Tree RV (`0%`-Fee `POST_ONLY_MAKER`).
    Calibrates exact `0`-free-parameter `(lambda_H, lambda_A)` across conservative low-score dependence
    band `rho in [-0.15, -0.04]` (taking worst-case `min(p_side)`!) to price full-game `.5`-hook spreads,
    alternate `.5`-hook totals, Both Teams to Score (`BTTS`), and `.5`-hook team totals.
    """
    if game_start_ts > 0.0 and now_ts > 0.0 and (float(game_start_ts) - float(now_ts)) < 180.0:
        return None
    for abk in (ml_home_yes_book, ml_draw_yes_book, ml_away_yes_book):
        if not abk.bids or not abk.asks or abk.spread > 0.05:
            return None
    raw_3w = (ml_home_yes_book.midpoint, ml_draw_yes_book.midpoint, ml_away_yes_book.midpoint)
    if not (0.93 <= sum(raw_3w) <= 1.10):
        return None
    devig_3w = power_devig_probs(raw_3w)
    if devig_3w is None:
        return None
    p_h, p_d, p_a = devig_3w[0], devig_3w[1], devig_3w[2]
    if not (0.08 <= p_d <= 0.45 and 0.04 <= p_h <= 0.90 and 0.04 <= p_a <= 0.90):
        return None

    # Select liquid tight full-game O/U total (preferring O/U 2.5) to pin total goal intensity lambda_H + lambda_A
    ou_anchor_mid_id = ""
    ou_anchor_line: Optional[float] = None
    ou_anchor_prob: Optional[float] = None
    best_ou_score = 999.0
    for sm in submarkets:
        if str(sm.get("kind") or "").upper() != "TOTAL":
            continue
        ln_c = sf(sm.get("line"), -1.0)
        vol_c = sf(sm.get("volume_usd"), 0.0)
        yb_c, nb_c = sm.get("yes_book"), sm.get("no_book")
        if not (1.5 <= ln_c <= 3.5) or vol_c < 1200.0:
            continue
        if not isinstance(yb_c, L2BookSnapshot) or not isinstance(nb_c, L2BookSnapshot):
            continue
        if not yb_c.bids or not yb_c.asks or yb_c.spread > 0.04:
            continue
        if not (0.15 <= yb_c.midpoint <= 0.85):
            continue
        dv_tot = power_devig_probs((yb_c.midpoint, nb_c.midpoint)) if (nb_c.bids and nb_c.asks) else None
        p_ov_c = dv_tot[0] if dv_tot is not None else yb_c.midpoint
        sc = abs(ln_c - 2.5) + yb_c.spread * 5.0
        if sc < best_ou_score:
            best_ou_score = sc
            ou_anchor_mid_id = str(sm.get("market_id") or "")
            ou_anchor_line = ln_c
            ou_anchor_prob = p_ov_c

    fit_lo = solve_dixon_coles_lambdas(p_h, p_d, p_a, ou_line=ou_anchor_line, p_over=ou_anchor_prob, rho=-0.15)
    fit_hi = solve_dixon_coles_lambdas(p_h, p_d, p_a, ou_line=ou_anchor_line, p_over=ou_anchor_prob, rho=-0.04)
    if fit_lo is None or fit_hi is None:
        return None
    if max(fit_lo[2], fit_hi[2]) > float(max_anchor_rmse):
        return None
    mat_lo = dixon_coles_goal_matrix(fit_lo[0], fit_lo[1], rho=-0.15, max_goals=12)
    mat_hi = dixon_coles_goal_matrix(fit_hi[0], fit_hi[1], rho=-0.04, max_goals=12)

    best: Optional[Dict[str, Any]] = None
    for sm in submarkets:
        mid_s = str(sm.get("market_id") or "")
        if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or mid_s == ou_anchor_mid_id:
            continue
        if str(sm.get("uma_status") or "").strip().lower() == "disputed":
            continue
        vol_s = sf(sm.get("volume_usd"), 0.0)
        if vol_s < 500.0:
            continue
        yb, nb = sm.get("yes_book"), sm.get("no_book")
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            continue
        if not yb.bids or not yb.asks or not nb.bids or not nb.asks:
            continue
        if yb.spread > 0.06 or nb.spread > 0.06:
            continue
        kind_u = str(sm.get("kind") or "").upper()
        ln_v = sf(sm.get("line"), 0.0)
        is_home_t = bool(sm.get("is_home_team", True))
        py_lo = dixon_coles_derivative_prob(mat_lo, kind=kind_u, line=ln_v, is_home_team=is_home_t)
        py_hi = dixon_coles_derivative_prob(mat_hi, kind=kind_u, line=ln_v, is_home_team=is_home_t)
        if py_lo is None or py_hi is None:
            continue
        p_yes_cons = min(py_lo, py_hi)
        p_no_cons = min(1.0 - py_lo, 1.0 - py_hi)
        p_yes_mid_model = 0.5 * (py_lo + py_hi)

        for side_u, p_side, bk in (("YES", p_yes_cons, yb), ("NO", p_no_cons, nb)):
            if not (0.07 <= p_side <= 0.94) or bk.top_k_obi() < -0.30:
                continue
            tk = canonical_tick_size(bk.best_bid)
            cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
            lim_px, _ = snap_price_to_tick(
                min(0.94, bk.best_ask - tk, p_side - float(min_edge), cand_px),
                "BUY",
                tk,
            )
            if lim_px < 0.06 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
                continue
            edge = p_side - lim_px
            if edge < float(min_edge) or edge > float(max_edge_sanity):
                continue
            notional = upk_fractional_kelly_notional(
                p_model=p_side,
                eff_price=lim_px,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.020,
                max_single_clip_pct=0.035,
                factor_headroom_usd=factor_headroom_usd,
            )
            sh = round(notional / lim_px, 4)
            if sh < MIN_ORDER_SHARES:
                continue
            eff_15x = round(min(0.985, lim_px + 0.004), 5)
            cand = {
                "track": "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV",
                "sub_engine": f"SOCCER_DC_{kind_u}_MAKER",
                "execution_mode": "POST_ONLY_MAKER",
                "market_id": mid_s,
                "event_id": str(sm.get("event_id") or event_id),
                "anchor_event_id": str(event_id),
                "cluster_id": f"SOCCER_DC:{event_id}",
                "factor_key": f"SOCCER_DC:{event_id}",
                "question": str(sm.get("question") or match_title)[:100],
                "match_title": str(match_title)[:90],
                "home_team": str(home_team)[:40],
                "away_team": str(away_team)[:40],
                "derivative_kind": kind_u,
                "line": round(ln_v, 2),
                "lambda_home": round(0.5 * (fit_lo[0] + fit_hi[0]), 4),
                "lambda_away": round(0.5 * (fit_lo[1] + fit_hi[1]), 4),
                "anchor_rmse": round(max(fit_lo[2], fit_hi[2]), 5),
                "ou_anchor_line": ou_anchor_line,
                "side": side_u,
                "p_model": round(p_side, 5),
                "p_yes_fair": round(p_yes_mid_model, 5),
                "fee_type": "zero_fee_maker",
                "limit_px": lim_px,
                "entry_px": lim_px,
                "entry_px_15x": eff_15x,
                "shares": sh,
                "notional_usd": round(sh * lim_px, 4),
                "edge_bps": round(edge * 10000.0, 1),
                "edge_15x_bps": round((p_side - eff_15x) * 10000.0, 1),
                "quote_ttl_sec": 900.0,
                "cancel_on_mid_drop": 0.018,
                "early_recycle_bid_px": 0.990,
                "game_start_ts": round(float(game_start_ts), 3),
                "obi": round(bk.top_k_obi(), 3),
            }
            if best is None or cand["edge_bps"] > best["edge_bps"]:
                best = cand
    return best



_TOUCH_BARRIER_ASSET_PATTERNS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("BTC", ("bitcoin", "(btc)", " btc ")),
    ("ETH", ("ethereum", "(eth)", " eth ")),
    ("SOL", ("solana", "(sol)", " sol ")),
    ("XRP", ("xrp", "ripple")),
    ("DOGE", ("dogecoin", "(doge)", " doge ")),
    ("BNB", ("bnb", "binance coin")),
    ("HYPE", ("hyperliquid", "(hype)", " hype ")),
    ("SUI", ("(sui)", " sui ")),
    ("AVAX", ("avalanche", "(avax)", " avax ")),
    ("XAU_FUT", ("gold (gc)", "gc futures")),
    ("XAU_SPOT", ("gold (xauusd)", "xauusd", "xau/usd")),
    ("XAG_FUT", ("silver (si)", "si futures")),
    ("XAG_SPOT", ("silver (xagusd)", "xagusd", "xag/usd")),
    ("CL", ("crude oil", "wti crude", "oil (cl)")),
    ("SPY", ("s&p 500", "(spy)", "spx")),
    ("QQQ", ("nasdaq 100", "nasdaq-100", "(qqq)", "ndx")),
    ("NVDA", ("nvidia", "(nvda)")),
    ("TSLA", ("tesla", "(tsla)")),
    ("AAPL", ("apple", "(aapl)")),
    ("PLTR", ("palantir", "(pltr)")),
    ("MSFT", ("microsoft", "(msft)")),
    ("META", ("meta platforms", "(meta)")),
    ("GOOGL", ("alphabet", "(googl)", "(goog)")),
    ("AMZN", ("amazon", "(amzn)")),
)

_TOUCH_STRIKE_RE = re.compile(
    r"(?:\b(hit|reach|touch|dip(?:\s+to)?|drop(?:\s+to)?|fall(?:\s+to)?)\b|[↑↓])\s*"
    r"(?:to\s+)?\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kmb])?\b",
    re.IGNORECASE,
)


def parse_touch_barrier_ladder_question(
    question: str,
    event_title: str = "",
    spot: float = 0.0,
) -> Optional[Tuple[str, str, float]]:
    """
    Strictly parses path-dependent one-touch barrier questions (`hit`, `reach`, `dip to`, `↑ $K`, `↓ $K`)
    into `(asset_key, direction, strike_usd)` while isolating COMEX futures (`Gold (GC)` -> `XAU_FUT`)
    from spot (`Gold (XAUUSD)` -> `XAU_SPOT`) and rejecting terminal expiry/range/cap questions.
    When `spot > 0` is supplied, unmarked `hit`/`reach` strikes below `0.97 * spot` disambiguate to `DOWN`.
    """
    q = str(question or "").strip()
    et = str(event_title or "").strip()
    combo = f" {et} {q} ".lower()
    if any(b in combo for b in ("market cap", "fdv", "between ", "close above", "close below", "finish above", "be above", "be below")):
        return None
    m = _TOUCH_STRIKE_RE.search(q) or _TOUCH_STRIKE_RE.search(f"{et} {q}")
    if not m:
        return None
    raw_num = sf(m.group(2).replace(",", ""), 0.0)
    sfx = (m.group(3) or "").lower()
    mult = 1000.0 if sfx == "k" else (1_000_000.0 if sfx == "m" else (1_000_000_000.0 if sfx == "b" else 1.0))
    strike = raw_num * mult
    if strike <= 0.0:
        return None

    ql = q.lower()
    verb = (m.group(1) or "").lower()
    if "↓" in q or any(w in verb for w in ("dip", "drop", "fall")) or "dip to" in ql or "drop to" in ql:
        direction = "DOWN"
    elif "↑" in q:
        direction = "UP"
    elif any(w in verb for w in ("hit", "reach", "touch")):
        direction = "DOWN" if (float(spot) > 0.0 and strike < float(spot) * 0.97) else "UP"
    else:
        return None

    asset_key = ""
    for code, aliases in _TOUCH_BARRIER_ASSET_PATTERNS:
        if any(al in combo for al in aliases):
            asset_key = code
            break
    if not asset_key:
        if "will gold " in combo:
            asset_key = "XAU_SPOT"
        elif "will silver " in combo:
            asset_key = "XAG_SPOT"
        else:
            return None

    return asset_key, direction, round(strike, 6)


def reflection_probit_u(p_touch: float) -> float:
    """
    Exact inverse of driftless Brownian first-passage probability `P_touch = 2 * (1 - Phi(u))`:
      `u(p) = -Phi^-1(p / 2) = Phi^-1(1 - p / 2) > 0`.
    Under GBM first-passage (`u = |ln(K / S_0)| / (sigma * sqrt(T))`), `u(K)` is linear in `ln(K)`!
    """
    half_p = max(1e-6, min(0.499999, 0.5 * float(p_touch)))
    return max(1e-5, -norm_ppf(half_p))


def reflection_prob_from_u(u: float) -> float:
    """Maps reflection distance `u >= 0` back to first-passage probability `2 * (1 - Phi(u))`."""
    return max(0.0005, min(0.9995, 2.0 * (1.0 - norm_cdf(max(0.0, float(u))))))


def evaluate_t6b_touch_barrier_surface_and_term_rv(
    *,
    asset: str,
    direction: str,  # "UP" | "DOWN"
    rungs: Sequence[Mapping[str, Any]],
    spot: float = 0.0,
    iv_annual: float = 0.0,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.026,
    min_taker_edge: float = 0.038,
    max_edge_sanity: float = 0.20,
    max_tte_days: float = 32.0,
    allow_taker: bool = True,
) -> Optional[Dict[str, Any]]:
    """
    `T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV` — First-Passage Reflection-Probit Strike Surface &
    Cross-Horizon Calendar Dominance RV on `$3.6M+/24h` `hit-price` Ladders.
      - Sub-engine A (`BARRIER_REFLECTION_PROBIT_SPLINE`): Interpolates `u(p) = -Phi^-1(p / 2)` linearly
        in `ln(K)` across `>= 3` OTM strikes on the same `(asset, direction, horizon_key)` ladder (deduplicating
        duplicate strikes by highest volume), enforcing strict barrier monotonicity and optional Deribit smile
        wing-agreement (`|p_hat - p_deribit_hit| <= 0.10`).
      - Sub-engine B (`BARRIER_TERM_DOMINANCE_RV`): Enforces exact cross-horizon dominance
        `P_hit(K, T_short) <= P_hit(K, T_long)` + variance-time `sqrt(T_long / T_short)` scaling across
        co-trading weekly/monthly ladders at identical `(asset, direction, strike)`.
    """
    dir_u = str(direction or "").strip().upper()
    asset_u = str(asset or "").strip().upper()
    if dir_u not in ("UP", "DOWN") or not asset_u:
        return None

    # Deduplicate duplicate strikes within each horizon_key by highest volume_usd
    by_horizon_strike: Dict[Tuple[str, float], Mapping[str, Any]] = {}
    for r in rungs:
        mid_r = str(r.get("market_id") or "")
        if not mid_r or mid_r in FROZEN_KMIA_MARKET_IDS:
            continue
        if str(r.get("uma_status") or "").strip().lower() == "disputed":
            continue
        k_v = sf(r.get("strike"), 0.0)
        tte_d = sf(r.get("tte_days"), 0.0)
        vol_v = sf(r.get("volume_usd"), 0.0)
        h_key = str(r.get("horizon_key") or f"T{round(tte_d, 2)}")
        yb, nb = r.get("yes_book"), r.get("no_book")
        if k_v <= 0.0 or not (0.20 <= tte_d <= float(max_tte_days)) or vol_v < 1500.0:
            continue
        if spot > 0.0:
            if dir_u == "UP" and k_v < float(spot) * 1.010:
                continue
            if dir_u == "DOWN" and k_v > float(spot) * 0.990:
                continue
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            continue
        if not yb.bids or not yb.asks or not nb.bids or not nb.asks:
            continue
        if yb.spread > 0.05 or nb.spread > 0.05 or not (0.04 <= yb.midpoint <= 0.96):
            continue
        sk = (h_key, round(k_v, 4))
        prev = by_horizon_strike.get(sk)
        if prev is None or vol_v > sf(prev.get("volume_usd"), 0.0):
            by_horizon_strike[sk] = r

    if not by_horizon_strike:
        return None

    cat_guess = "crypto" if asset_u in ("BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "HYPE", "SUI", "AVAX") else "finance"
    best: Optional[Dict[str, Any]] = None

    def _score_candidate(
        row: Mapping[str, Any],
        p_yes_lo: float,
        p_yes_hi: float,
        sub_eng: str,
        h_tag: str,
        diag_extra: Mapping[str, Any],
    ) -> None:
        nonlocal best
        mid_s = str(row["market_id"])
        eid_s = str(row.get("event_id") or mid_s)
        yb: L2BookSnapshot = row["yes_book"]
        nb: L2BookSnapshot = row["no_book"]
        tte_d = sf(row.get("tte_days"), 1.0)
        k_s = sf(row.get("strike"), 0.0)
        iv_row = sf(row.get("iv_annual"), float(iv_annual))
        # Optional Deribit + discrete 1-minute empirical wick one-touch wing check when live spot + IV are known
        p_yes_mid_hat = 0.5 * (p_yes_lo + p_yes_hi)
        p_db_hit: Optional[float] = None
        if spot > 0.0 and iv_row > 0.05:
            p_db_raw = lognormal_barrier_hit_prob(
                spot=float(spot),
                strike=k_s,
                iv_annual=iv_row,
                tte_days=tte_d,
                direction=dir_u,
                is_expiry_digital=False,
                vol_safety_mult=1.0,
            )
            if cat_guess == "crypto":
                _sig_rt = max(1e-6, iv_row * math.sqrt(max(1e-5, tte_d / 365.0)))
                _z_b = abs(math.log(float(k_s) / float(spot))) / _sig_rt
                _m_emp = empirical_binance_1m_wick_multiplier(_z_b, dir_u)
                _w_tte = 1.0 if tte_d <= 2.0 else math.sqrt(2.0 / max(1e-5, tte_d))
                _m_eff = 1.0 + _w_tte * (_m_emp - 1.0)
                if _m_eff >= 1.0:
                    p_db_hit = min(0.999, p_db_raw * _m_eff)
                else:
                    p_db_hit = max(0.001, p_db_raw * (1.0 - 0.30 * (1.0 - _m_eff)))
            else:
                p_db_hit = p_db_raw
            if abs(p_yes_mid_hat - p_db_hit) > 0.10:
                return

        rate, exp, ftype, _ = resolve_canonical_fee_params(
            fees_enabled=row.get("fees_enabled"),
            fee_type=row.get("fee_type"),
            category=str(row.get("category") or cat_guess),
        )
        p_yes_cons = min(p_yes_lo, p_yes_hi)
        p_no_cons = min(1.0 - p_yes_lo, 1.0 - p_yes_hi)
        if p_db_hit is not None and cat_guess == "crypto":
            # PCL-157: Clamp YES/NO conservative bounds against empirical discrete-1m barrier probability
            # (+3.0c wing buffer) so continuous reflection never overestimates midrange YES or underprices crash wicks.
            p_yes_cons = min(p_yes_cons, p_db_hit + 0.030)
            p_no_cons = min(p_no_cons, (1.0 - p_db_hit) + 0.030)

        for side_u, p_side, bk in (("YES", p_yes_cons, yb), ("NO", p_no_cons, nb)):
            if not (0.06 <= p_side <= 0.95) or bk.top_k_obi() < -0.30:
                continue
            # 1. Try fee-verified TAKER sweep when allow_taker=True and net edge >= min_taker_edge
            if allow_taker:
                eff_est, _ = compute_buy_effective_price(bk.best_ask, fee_rate=rate, fee_exponent=exp, is_maker=False)
                if float(min_taker_edge) <= (p_side - eff_est) <= float(max_edge_sanity):
                    notional_t = upk_fractional_kelly_notional(
                        p_model=p_side,
                        eff_price=eff_est,
                        nav_usd=nav_usd,
                        kelly_fraction=0.25,
                        prob_uncertainty_se=0.022,
                        max_single_clip_pct=0.035,
                        factor_headroom_usd=factor_headroom_usd,
                    )
                    fill = simulate_l2_buy_sweep(
                        bk, notional_t, fee_rate=rate, fee_exponent=exp, max_price=min(0.96, p_side - 0.015)
                    )
                    if fill.filled and float(min_taker_edge) <= (p_side - fill.eff_px) <= float(max_edge_sanity):
                        net_e = p_side - fill.eff_px
                        cand_t: Dict[str, Any] = {
                            "track": "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
                            "sub_engine": f"{sub_eng}_TAKER",
                            "execution_mode": "TAKER",
                            "market_id": mid_s,
                            "event_id": eid_s,
                            "cluster_id": f"BAR_SURF:{asset_u}:{h_tag}",
                            "factor_key": f"BAR_SURF:{asset_u}",
                            "asset": asset_u,
                            "direction": dir_u,
                            "strike": round(k_s, 4),
                            "tte_days": round(tte_d, 3),
                            "question": str(row.get("question") or "")[:100],
                            "side": side_u,
                            "p_model": round(p_side, 5),
                            "p_yes_fair": round(p_yes_mid_hat, 5),
                            "fee_type": ftype,
                            "entry_px": fill.eff_px,
                            "entry_px_15x": fill.eff_px_15x_stress,
                            "shares": fill.net_shares,
                            "notional_usd": fill.spent_usd,
                            "edge_bps": round(net_e * 10000.0, 1),
                            "edge_15x_bps": round((p_side - fill.eff_px_15x_stress) * 10000.0, 1),
                            "obi": round(bk.top_k_obi(), 3),
                            **diag_extra,
                        }
                        if best is None or cand_t["edge_bps"] > best["edge_bps"]:
                            best = cand_t
                        continue

            # 2. 0%-fee POST_ONLY_MAKER non-buried quote
            tk = canonical_tick_size(bk.best_bid)
            cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
            lim_px, _ = snap_price_to_tick(
                min(0.95, bk.best_ask - tk, p_side - float(min_maker_edge), cand_px),
                "BUY",
                tk,
            )
            if lim_px < 0.06 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
                continue
            edge_m = p_side - lim_px
            if edge_m < float(min_maker_edge) or edge_m > float(max_edge_sanity):
                continue
            notional_m = upk_fractional_kelly_notional(
                p_model=p_side,
                eff_price=lim_px,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.022,
                max_single_clip_pct=0.035,
                factor_headroom_usd=factor_headroom_usd,
            )
            sh_m = round(notional_m / lim_px, 4)
            if sh_m < MIN_ORDER_SHARES:
                continue
            eff_15x = round(min(0.985, lim_px + 0.004), 5)
            cand_m: Dict[str, Any] = {
                "track": "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
                "sub_engine": f"{sub_eng}_MAKER",
                "execution_mode": "POST_ONLY_MAKER",
                "market_id": mid_s,
                "event_id": eid_s,
                "cluster_id": f"BAR_SURF:{asset_u}:{h_tag}",
                "factor_key": f"BAR_SURF:{asset_u}",
                "asset": asset_u,
                "direction": dir_u,
                "strike": round(k_s, 4),
                "tte_days": round(tte_d, 3),
                "question": str(row.get("question") or "")[:100],
                "side": side_u,
                "p_model": round(p_side, 5),
                "p_yes_fair": round(p_yes_mid_hat, 5),
                "fee_type": "zero_fee_maker",
                "limit_px": lim_px,
                "entry_px": lim_px,
                "entry_px_15x": eff_15x,
                "shares": sh_m,
                "notional_usd": round(sh_m * lim_px, 4),
                "edge_bps": round(edge_m * 10000.0, 1),
                "edge_15x_bps": round((p_side - eff_15x) * 10000.0, 1),
                "quote_ttl_sec": 1200.0,
                "cancel_on_mid_drop": 0.020,
                "early_recycle_bid_px": 0.990,
                "obi": round(bk.top_k_obi(), 3),
                **diag_extra,
            }
            if best is None or cand_m["edge_bps"] > best["edge_bps"]:
                best = cand_m

    # Sub-engine A: Same-horizon Reflection-Probit Strike Surface Interpolation
    by_h: Dict[str, List[Tuple[float, Mapping[str, Any]]]] = {}
    for (h_key, k_round), row in by_horizon_strike.items():
        by_h.setdefault(h_key, []).append((sf(row.get("strike"), k_round), row))

    for h_key, rows_h in by_h.items():
        if len(rows_h) < 3:
            continue
        rows_h.sort(key=lambda x: x[0])
        p_first = rows_h[0][1]["yes_book"].midpoint
        p_last = rows_h[-1][1]["yes_book"].midpoint
        if dir_u == "UP" and (p_first - p_last) < 0.06:
            continue
        if dir_u == "DOWN" and (p_last - p_first) < 0.06:
            continue
        for i in range(1, len(rows_h) - 1):
            k1, r1 = rows_h[i - 1]
            k2, r2 = rows_h[i]
            k3, r3 = rows_h[i + 1]
            if k1 <= 0.0 or k3 <= k1 * 1.005 or math.log(k3 / k1) > 0.65:
                continue
            if r1["yes_book"].spread > 0.045 or r3["yes_book"].spread > 0.045:
                continue
            w = math.log(k2 / k1) / math.log(k3 / k1)
            if not (0.12 <= w <= 0.88):
                continue
            p1, p3 = r1["yes_book"].midpoint, r3["yes_book"].midpoint
            if dir_u == "UP" and p1 < p3 - 0.01:
                continue
            if dir_u == "DOWN" and p3 < p1 - 0.01:
                continue
            u_hat = (1.0 - w) * reflection_probit_u(p1) + w * reflection_probit_u(p3)
            p_refl = reflection_prob_from_u(u_hat)
            # Also compute log-probit digital interpolation to bracket smile convexity conservatively
            z_hat = (1.0 - w) * norm_ppf(p1) + w * norm_ppf(p3)
            p_z = max(0.01, min(0.99, norm_cdf(z_hat)))
            lo_mono, hi_mono = (min(p1, p3), max(p1, p3))
            p_lo_b = max(lo_mono, min(hi_mono, min(p_refl, p_z)))
            p_hi_b = max(lo_mono, min(hi_mono, max(p_refl, p_z)))
            _score_candidate(
                r2,
                p_lo_b,
                p_hi_b,
                "BARRIER_REFL_SURFACE",
                h_key,
                {"strike_k1": round(k1, 4), "strike_k3": round(k3, 4)},
            )

    # Sub-engine B: Cross-Horizon Same-Strike Calendar Dominance & Variance Scaling
    by_k: Dict[float, List[Tuple[float, str, Mapping[str, Any]]]] = {}
    for (h_key, k_round), row in by_horizon_strike.items():
        by_k.setdefault(k_round, []).append((sf(row.get("tte_days"), 0.0), h_key, row))

    for k_round, rows_k in by_k.items():
        if len(rows_k) < 2:
            continue
        rows_k.sort(key=lambda x: x[0])
        for i in range(len(rows_k) - 1):
            t_s, hk_s, r_s = rows_k[i]
            t_l, hk_l, r_l = rows_k[i + 1]
            if (t_l - t_s) < 2.0 or t_s <= 0.20:
                continue
            p_s = r_s["yes_book"].midpoint
            p_l = r_l["yes_book"].midpoint
            # Exact calendar dominance inversion: short horizon trading ABOVE longer horizon!
            if p_s > p_l + 0.025 and r_l["yes_book"].spread <= 0.04:
                _score_candidate(
                    r_s, p_l * 0.85, p_l, "BARRIER_CALENDAR_DOM", hk_s,
                    {"ref_tte_days": round(t_l, 2), "ref_yes_mid": round(p_l, 4)},
                )
                _score_candidate(
                    r_l, p_s, min(0.98, p_s * 1.12), "BARRIER_CALENDAR_DOM", hk_l,
                    {"ref_tte_days": round(t_s, 2), "ref_yes_mid": round(p_s, 4)},
                )
            elif r_l["yes_book"].spread <= 0.04 and sf(r_l.get("volume_usd"), 0.0) >= 3000.0 and 0.12 <= p_l <= 0.88:
                u_l = reflection_probit_u(p_l)
                ratio_rt = math.sqrt(t_l / max(0.20, t_s))
                if 1.20 <= ratio_rt <= 3.20:
                    p_s_lo = reflection_prob_from_u(u_l * ratio_rt * 1.10)
                    p_s_hi = min(p_l, reflection_prob_from_u(u_l * ratio_rt * 0.90))
                    if p_s_lo <= p_s_hi:
                        _score_candidate(
                            r_s, p_s_lo, p_s_hi, "BARRIER_TERM_SCALING", hk_s,
                            {"ref_tte_days": round(t_l, 2), "ref_yes_mid": round(p_l, 4)},
                        )
    return best


def evaluate_t6c_ornn_compute_ladder_and_term_rv(
    *,
    gpu_code: str,
    target_year: int,
    target_month: int,
    event_id: str,
    spot_usd: float,
    month_realized_prices: Sequence[float],
    rungs: Sequence[Mapping[str, Any]],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_taker_edge: float = 0.030,
    min_maker_edge: float = 0.024,
    max_edge_sanity: float = 0.20,
) -> Optional[Dict[str, Any]]:
    """
    `T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV` — `0%`-Fee (`zero_fees`) Ornn OCPI GPU Rental Strike-Ladder
    Effective-Remaining-Strike Log-Probit & Monotonicity RV.
    Transforms each monthly average strike `K` into its exact Turnbull-Wakeman remaining-month
    threshold `K_rem(K) = (N * K - R_sum) / (N - k_obs)` using settled `data.ornn.com` fixings,
    then interpolates `Phi^-1(P_up)` linearly in `ln(K_rem)` across `>= 3` liquid strikes per
    `(gpu_code, target_year, target_month)` slate (`0%` taker or `0%` postOnly maker).
    """
    gpu_u = str(gpu_code or "").strip().upper()
    if gpu_u not in ("H100", "H200", "B200", "B300") or float(spot_usd) <= 0.0:
        return None
    total_days = days_in_calendar_month(int(target_year), int(target_month))
    k_obs = min(total_days - 1, max(0, len(month_realized_prices)))
    rem_days = max(1, total_days - k_obs)
    r_sum = sum(float(x) for x in month_realized_prices[:k_obs])
    ym_tag = f"{int(target_year):04d}-{int(target_month):02d}"

    dedup: Dict[float, Dict[str, Any]] = {}
    for r in rungs:
        mid_r = str(r.get("market_id") or "")
        if not mid_r or mid_r in FROZEN_KMIA_MARKET_IDS:
            continue
        if str(r.get("uma_status") or "").strip().lower() == "disputed":
            continue
        k_raw = sf(r.get("strike_usd"), 0.0)
        dir_r = str(r.get("direction") or "UP").strip().upper()
        vol_r = sf(r.get("volume_usd"), 0.0)
        tte_d = sf(r.get("tte_days"), 10.0)
        yb, nb = r.get("yes_book"), r.get("no_book")
        if k_raw <= 0.0 or vol_r < 1000.0 or not (0.25 <= tte_d <= 65.0):
            continue
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            continue
        if not yb.bids or not yb.asks or not nb.bids or not nb.asks:
            continue
        if yb.spread > 0.06 or nb.spread > 0.06:
            continue
        k_rem = (float(total_days) * k_raw - r_sum) / float(rem_days)
        if k_rem <= 0.05:
            continue
        p_up_mid = yb.midpoint if dir_r == "UP" else (1.0 - yb.midpoint)
        if not (0.03 <= p_up_mid <= 0.97):
            continue
        sk = round(k_raw, 4)
        if sk not in dedup or vol_r > dedup[sk]["volume_usd"]:
            dedup[sk] = {
                "row": r,
                "strike_usd": k_raw,
                "k_rem": k_rem,
                "direction": dir_r,
                "p_up_mid": p_up_mid,
                "volume_usd": vol_r,
                "tte_days": tte_d,
            }

    if len(dedup) < 3:
        return None
    ordered = sorted(dedup.values(), key=lambda x: x["k_rem"])
    if (ordered[0]["p_up_mid"] - ordered[-1]["p_up_mid"]) < 0.06:
        return None

    best: Optional[Dict[str, Any]] = None
    for i in range(1, len(ordered) - 1):
        e1, e2, e3 = ordered[i - 1], ordered[i], ordered[i + 1]
        kr1, kr2, kr3 = e1["k_rem"], e2["k_rem"], e3["k_rem"]
        if kr3 <= kr1 * 1.004 or math.log(kr3 / kr1) > 0.55:
            continue
        r1, r2, r3 = e1["row"], e2["row"], e3["row"]
        if r1["yes_book"].spread > 0.05 or r3["yes_book"].spread > 0.05:
            continue
        p1, p3 = e1["p_up_mid"], e3["p_up_mid"]
        if p1 < p3 - 0.01:
            continue
        w = math.log(kr2 / kr1) / math.log(kr3 / kr1)
        if not (0.10 <= w <= 0.90):
            continue
        z_hat = (1.0 - w) * norm_ppf(p1) + w * norm_ppf(p3)
        p_up_hat = max(min(p1, p3), min(max(p1, p3), norm_cdf(z_hat)))
        dir_2 = e2["direction"]
        p_yes_hat = p_up_hat if dir_2 == "UP" else (1.0 - p_up_hat)

        yb2: L2BookSnapshot = r2["yes_book"]
        nb2: L2BookSnapshot = r2["no_book"]
        mid_s = str(r2["market_id"])
        eid_s = str(r2.get("event_id") or event_id)
        rate, exp, ftype, _ = resolve_canonical_fee_params(
            fees_enabled=r2.get("fees_enabled", False),
            fee_type=r2.get("fee_type", "zero_fees"),
            category="zero_fees",
        )

        for side_u, p_side, bk in (("YES", p_yes_hat, yb2), ("NO", 1.0 - p_yes_hat, nb2)):
            if not (0.05 <= p_side <= 0.96) or bk.top_k_obi() < -0.30:
                continue
            eff_est, _ = compute_buy_effective_price(bk.best_ask, fee_rate=rate, fee_exponent=exp, is_maker=False)
            if float(min_taker_edge) <= (p_side - eff_est) <= float(max_edge_sanity):
                notional_t = upk_fractional_kelly_notional(
                    p_model=p_side,
                    eff_price=eff_est,
                    nav_usd=nav_usd,
                    kelly_fraction=0.25,
                    prob_uncertainty_se=0.020,
                    max_single_clip_pct=0.040,
                    factor_headroom_usd=factor_headroom_usd,
                )
                fill = simulate_l2_buy_sweep(
                    bk, notional_t, fee_rate=rate, fee_exponent=exp, max_price=min(0.97, p_side - 0.012)
                )
                if fill.filled and float(min_taker_edge) <= (p_side - fill.eff_px) <= float(max_edge_sanity):
                    net_e = p_side - fill.eff_px
                    cand_t = {
                        "track": "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV",
                        "sub_engine": "ORNN_KREM_PROBIT_TAKER",
                        "execution_mode": "TAKER",
                        "market_id": mid_s,
                        "event_id": eid_s,
                        "cluster_id": f"ORNN_SURF:{gpu_u}:{ym_tag}",
                        "factor_key": f"ORNN:{gpu_u}:{ym_tag}",
                        "gpu_code": gpu_u,
                        "target_ym": ym_tag,
                        "spot_usd": round(float(spot_usd), 4),
                        "strike_usd": round(e2["strike_usd"], 4),
                        "k_rem": round(kr2, 4),
                        "direction": dir_2,
                        "days_observed": k_obs,
                        "tte_days": round(e2["tte_days"], 2),
                        "question": str(r2.get("question") or "")[:100],
                        "side": side_u,
                        "p_model": round(p_side, 5),
                        "p_yes_fair": round(p_yes_hat, 5),
                        "fee_type": ftype,
                        "entry_px": fill.eff_px,
                        "entry_px_15x": fill.eff_px_15x_stress,
                        "shares": fill.net_shares,
                        "notional_usd": fill.spent_usd,
                        "edge_bps": round(net_e * 10000.0, 1),
                        "edge_15x_bps": round((p_side - fill.eff_px_15x_stress) * 10000.0, 1),
                        "obi": round(bk.top_k_obi(), 3),
                    }
                    if best is None or cand_t["edge_bps"] > best["edge_bps"]:
                        best = cand_t
                    continue

            tk = canonical_tick_size(bk.best_bid)
            cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
            lim_px, _ = snap_price_to_tick(
                min(0.96, bk.best_ask - tk, p_side - float(min_maker_edge), cand_px),
                "BUY",
                tk,
            )
            if lim_px < 0.05 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
                continue
            edge_m = p_side - lim_px
            if edge_m < float(min_maker_edge) or edge_m > float(max_edge_sanity):
                continue
            notional_m = upk_fractional_kelly_notional(
                p_model=p_side,
                eff_price=lim_px,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.020,
                max_single_clip_pct=0.035,
                factor_headroom_usd=factor_headroom_usd,
            )
            sh_m = round(notional_m / lim_px, 4)
            if sh_m < MIN_ORDER_SHARES:
                continue
            eff_15x = round(min(0.985, lim_px + 0.004), 5)
            cand_m = {
                "track": "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV",
                "sub_engine": "ORNN_KREM_PROBIT_MAKER",
                "execution_mode": "POST_ONLY_MAKER",
                "market_id": mid_s,
                "event_id": eid_s,
                "cluster_id": f"ORNN_SURF:{gpu_u}:{ym_tag}",
                "factor_key": f"ORNN:{gpu_u}:{ym_tag}",
                "gpu_code": gpu_u,
                "target_ym": ym_tag,
                "spot_usd": round(float(spot_usd), 4),
                "strike_usd": round(e2["strike_usd"], 4),
                "k_rem": round(kr2, 4),
                "direction": dir_2,
                "days_observed": k_obs,
                "tte_days": round(e2["tte_days"], 2),
                "question": str(r2.get("question") or "")[:100],
                "side": side_u,
                "p_model": round(p_side, 5),
                "p_yes_fair": round(p_yes_hat, 5),
                "fee_type": "zero_fee_maker",
                "limit_px": lim_px,
                "entry_px": lim_px,
                "entry_px_15x": eff_15x,
                "shares": sh_m,
                "notional_usd": round(sh_m * lim_px, 4),
                "edge_bps": round(edge_m * 10000.0, 1),
                "edge_15x_bps": round((p_side - eff_15x) * 10000.0, 1),
                "quote_ttl_sec": 1200.0,
                "cancel_on_mid_drop": 0.020,
                "early_recycle_bid_px": 0.990,
                "obi": round(bk.top_k_obi(), 3),
            }
            if best is None or cand_m["edge_bps"] > best["edge_bps"]:
                best = cand_m
    return best


_NFL_KEY_MARGIN_WEIGHTS: Dict[int, float] = {
    3: 2.35,
    7: 1.95,
    6: 1.35,
    10: 1.45,
    14: 1.40,
    17: 1.25,
    4: 1.20,
}


def nfl_key_number_margin_prob(
    p_ml_team: float,
    spread_line: float,
    *,
    sigma_pts: float = 13.5,
) -> float:
    """
    Exact discrete integer-margin PMF on `m in [-70, +70] \\ {0}` incorporating empirical NFL/CFB
    key-number mass concentration at `|m| in {3, 7, 6, 10, 14, 17, 4}`, calibrated via bisection on
    `mu` so `P(M > 0) == p_ml_team` exactly before returning `P(M + spread_line > 0)`.
    """
    pm = max(0.02, min(0.98, float(p_ml_team)))
    sig = max(6.0, float(sigma_pts))
    margins = [m for m in range(-70, 71) if m != 0]
    weights_key = [_NFL_KEY_MARGIN_WEIGHTS.get(abs(m), 1.0) for m in margins]

    def _pmf_win_and_cover(mu_v: float) -> Tuple[float, float]:
        pos_s = 0.0
        cov_s = 0.0
        tot_s = 0.0
        inv_2v = 0.5 / (sig * sig)
        for m, wk in zip(margins, weights_key):
            z2 = ((float(m) - mu_v) ** 2) * inv_2v
            if z2 > 40.0:
                continue
            w = wk * math.exp(-z2)
            tot_s += w
            if m > 0:
                pos_s += w
            if (float(m) + float(spread_line)) > 0.0:
                cov_s += w
        if tot_s <= 1e-15:
            return (1.0 if mu_v > 0 else 0.0), (1.0 if (mu_v + spread_line) > 0 else 0.0)
        return pos_s / tot_s, cov_s / tot_s

    lo_mu, hi_mu = -45.0, 45.0
    for _ in range(36):
        mid_mu = 0.5 * (lo_mu + hi_mu)
        pw, _ = _pmf_win_and_cover(mid_mu)
        if pw < pm:
            lo_mu = mid_mu
        else:
            hi_mu = mid_mu
    _, p_cov = _pmf_win_and_cover(0.5 * (lo_mu + hi_mu))
    return max(0.002, min(0.998, p_cov))


def nhl_poisson_puckline_prob(
    p_ml_team: float,
    total_goals_est: float,
    spread_line: float,
    *,
    empty_net_boost: float = 0.040,
) -> float:
    """
    NHL Regulation Skellam-Poisson + 50/50 OT/SO + Empty-Net Margin Model:
      - ~23% of NHL games tie in 60m regulation and ALWAYS finish at margin `+1` or `-1` in OT/SO
        (zero probability of covering `-1.5` in OT/SO!).
      - Solves `(lam_team, lam_opp)` with `lam_team + lam_opp = max(3.6, total_goals_est - 0.35)`
        via bisection so `P_reg(G1 > G2) + 0.50 * P_reg(G1 == G2) == p_ml_team`.
      - Shifts `empty_net_boost` mass from regulation `+1` -> `+2` (and `-1` -> `-2`) to capture
        pulled-goalie empty-net scoring before integrating `P(M + spread_line > 0)`.
    """
    pm = max(0.05, min(0.95, float(p_ml_team)))
    g_reg = max(3.6, min(7.4, float(total_goals_est) - 0.35))
    mg = 14

    def _eval_lam1(l1: float) -> Tuple[float, Dict[int, float]]:
        l2 = max(0.15, g_reg - l1)
        p1 = [0.0] * (mg + 1)
        p2 = [0.0] * (mg + 1)
        p1[0] = math.exp(-l1)
        p2[0] = math.exp(-l2)
        for k in range(1, mg + 1):
            p1[k] = p1[k - 1] * l1 / float(k)
            p2[k] = p2[k - 1] * l2 / float(k)
        reg_win, reg_tie = 0.0, 0.0
        margin_pmf: Dict[int, float] = {}
        tot = 0.0
        for g1 in range(mg + 1):
            for g2 in range(mg + 1):
                pr = p1[g1] * p2[g2]
                tot += pr
                d = g1 - g2
                if d > 0:
                    reg_win += pr
                elif d == 0:
                    reg_tie += pr
                margin_pmf[d] = margin_pmf.get(d, 0.0) + pr
        if tot > 1e-12:
            for k in list(margin_pmf.keys()):
                margin_pmf[k] /= tot
            reg_win /= tot
            reg_tie /= tot
        return reg_win + 0.5 * reg_tie, margin_pmf

    lo_l, hi_l = 0.15, g_reg - 0.15
    for _ in range(36):
        mid_l = 0.5 * (lo_l + hi_l)
        pw, _ = _eval_lam1(mid_l)
        if pw < pm:
            lo_l = mid_l
        else:
            hi_l = mid_l
    _, m_pmf = _eval_lam1(0.5 * (lo_l + hi_l))

    # Allocate regulation tie (`d == 0`) 50/50 to OT/SO `+1` and `-1`, and apply empty-net `+1 -> +2` shift
    tie_p = m_pmf.pop(0, 0.0)
    en = max(0.0, min(0.12, float(empty_net_boost)))
    reg_p1 = m_pmf.get(1, 0.0)
    reg_m1 = m_pmf.get(-1, 0.0)
    shift_pos = min(reg_p1 * 0.45, en)
    shift_neg = min(reg_m1 * 0.45, en)
    m_pmf[1] = (reg_p1 - shift_pos) + 0.5 * tie_p
    m_pmf[2] = m_pmf.get(2, 0.0) + shift_pos
    m_pmf[-1] = (reg_m1 - shift_neg) + 0.5 * tie_p
    m_pmf[-2] = m_pmf.get(-2, 0.0) + shift_neg

    cov = sum(pr for d, pr in m_pmf.items() if (float(d) + float(spread_line)) > 0.0)
    return max(0.002, min(0.998, cov))


_US_SPORTS_SIGMA_DEFAULTS: Dict[str, float] = {
    "NBA": 11.8,
    "NCAAB": 10.8,
    "NFL": 13.5,
    "CFB": 15.5,
}


def evaluate_t6d_us_sports_ml_spread_triangle_rv(
    *,
    event_id: str,
    league: str,
    match_title: str,
    ml_team0_prob: float,
    ml_team1_prob: float,
    ml_spread_raw: float,
    ml_volume_usd: float,
    spread_rows: Sequence[Mapping[str, Any]],
    total_goals_est: Optional[float] = None,
    game_start_ts: float = 0.0,
    now_ts: float = 0.0,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.025,
    max_edge_sanity: float = 0.15,
) -> Optional[Dict[str, Any]]:
    """
    `T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV` — Pre-Game 2-Way US Sports (`NBA`, `NCAAB`, `NFL`, `CFB`, `NHL`)
    Cross-Market Moneyline <-> `.5`-Hook Full-Game Spread Consistency RV (`0%`-Fee `POST_ONLY_MAKER`).
    Evaluates worst-case conservative probability across `sigma in [0.88*sigma_0, 1.12*sigma_0]`
    (Gaussian margin for NBA/NCAAB, exact key-number discrete margin PMF for NFL/CFB, and regulation
    Skellam + OT/SO + empty-net boost band for NHL) so only genuine cross-book dislocations fire.
    """
    lg = str(league or "").strip().upper()
    if lg not in ("NBA", "NCAAB", "NFL", "CFB", "NHL"):
        return None
    if game_start_ts > 0.0 and now_ts > 0.0 and (float(game_start_ts) - float(now_ts)) < 180.0:
        return None
    if float(ml_spread_raw) > 0.04 or float(ml_volume_usd) < 2000.0:
        return None
    dv = power_devig_probs((ml_team0_prob, ml_team1_prob))
    if dv is None:
        return None
    p0_ml, p1_ml = dv[0], dv[1]
    if not (0.06 <= p0_ml <= 0.94):
        return None

    best: Optional[Dict[str, Any]] = None
    for sr in spread_rows:
        mid_s = str(sr.get("market_id") or "")
        if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS:
            continue
        if str(sr.get("uma_status") or "").strip().lower() == "disputed":
            continue
        vol_s = sf(sr.get("volume_usd"), 0.0)
        ln = sf(sr.get("line"), 0.0)
        team_idx = int(sr.get("team_idx", -1))
        yb, nb = sr.get("yes_book"), sr.get("no_book")
        if vol_s < 600.0 or team_idx not in (0, 1):
            continue
        av = abs(ln)
        if av < 0.5 or abs((av * 2.0) - round(av * 2.0)) > 0.02 or abs(av - round(av)) < 0.25:
            continue
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            continue
        if not yb.bids or not yb.asks or not nb.bids or not nb.asks:
            continue
        if yb.spread > 0.06 or nb.spread > 0.06:
            continue

        p_ml_t = p0_ml if team_idx == 0 else p1_ml
        preds: List[float] = []
        if lg in ("NBA", "NCAAB"):
            if av > 24.5:
                continue
            sig0 = _US_SPORTS_SIGMA_DEFAULTS[lg]
            z_ml = norm_ppf(p_ml_t)
            for mult in (0.88, 1.00, 1.12):
                preds.append(norm_cdf(z_ml + (ln / (sig0 * mult))))
        elif lg in ("NFL", "CFB"):
            if av > 24.5:
                continue
            sig0 = _US_SPORTS_SIGMA_DEFAULTS[lg]
            for mult in (0.88, 1.00, 1.12):
                preds.append(nfl_key_number_margin_prob(p_ml_t, ln, sigma_pts=sig0 * mult))
        elif lg == "NHL":
            if av > 3.5:
                continue
            g_base = float(total_goals_est) if (total_goals_est is not None and 4.0 <= float(total_goals_est) <= 8.0) else 6.0
            g_grid = (g_base - 0.30, g_base + 0.30) if total_goals_est is not None else (5.5, 6.5)
            for g_est in g_grid:
                for en_b in (0.015, 0.065):
                    preds.append(nhl_poisson_puckline_prob(p_ml_t, g_est, ln, empty_net_boost=en_b))

        if not preds:
            continue
        p_yes_cons = min(preds)
        p_no_cons = min(1.0 - x for x in preds)
        p_yes_mid_hat = sum(preds) / len(preds)

        for side_u, p_side, bk in (("YES", p_yes_cons, yb), ("NO", p_no_cons, nb)):
            if not (0.07 <= p_side <= 0.94) or bk.top_k_obi() < -0.30:
                continue
            tk = canonical_tick_size(bk.best_bid)
            cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
            lim_px, _ = snap_price_to_tick(
                min(0.94, bk.best_ask - tk, p_side - float(min_edge), cand_px),
                "BUY",
                tk,
            )
            if lim_px < 0.06 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
                continue
            edge = p_side - lim_px
            if edge < float(min_edge) or edge > float(max_edge_sanity):
                continue
            notional = upk_fractional_kelly_notional(
                p_model=p_side,
                eff_price=lim_px,
                nav_usd=nav_usd,
                kelly_fraction=0.25,
                prob_uncertainty_se=0.020,
                max_single_clip_pct=0.035,
                factor_headroom_usd=factor_headroom_usd,
            )
            sh = round(notional / lim_px, 4)
            if sh < MIN_ORDER_SHARES:
                continue
            eff_15x = round(min(0.985, lim_px + 0.004), 5)
            cand = {
                "track": "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV",
                "sub_engine": f"ML_SPREAD_{lg}_MAKER",
                "execution_mode": "POST_ONLY_MAKER",
                "market_id": mid_s,
                "event_id": str(sr.get("event_id") or event_id),
                "cluster_id": f"ML_SPR:{event_id}",
                "factor_key": f"ML_SPR:{event_id}",
                "league": lg,
                "match_title": str(match_title)[:90],
                "question": str(sr.get("question") or "")[:100],
                "line": round(ln, 2),
                "p_ml_anchor": round(p_ml_t, 5),
                "side": side_u,
                "p_model": round(p_side, 5),
                "p_yes_fair": round(p_yes_mid_hat, 5),
                "fee_type": "zero_fee_maker",
                "limit_px": lim_px,
                "entry_px": lim_px,
                "entry_px_15x": eff_15x,
                "shares": sh,
                "notional_usd": round(sh * lim_px, 4),
                "edge_bps": round(edge * 10000.0, 1),
                "edge_15x_bps": round((p_side - eff_15x) * 10000.0, 1),
                "quote_ttl_sec": 900.0,
                "cancel_on_mid_drop": 0.018,
                "early_recycle_bid_px": 0.990,
                "game_start_ts": round(float(game_start_ts), 3),
                "obi": round(bk.top_k_obi(), 3),
            }
            if best is None or cand["edge_bps"] > best["edge_bps"]:
                best = cand
    return best



def fit_lobo_probit_cdf_spline(
    cutoffs_x: Sequence[float],
    cum_probs: Sequence[float],
    *,
    exclude_idx: Optional[int] = None,
) -> Optional[Tuple[float, float, float]]:
    """
    Fits linear probit CDF `z(x) = a + b * x` (`Phi^-1(F(x))`) via unweighted OLS across interior
    partition cutoffs `(x_k, C_k)` with `0.03 <= C_k <= 0.97`, optionally holding out `exclude_idx`
    when `>= 5` valid cutoffs exist (Leave-One-Boundary-Out cross-validation).
    Returns `(a, b, rmse_z)` only if `b > 0` (strictly monotone CDF).
    """
    pts: List[Tuple[float, float]] = []
    valid_indices = [
        idx for idx, cp in enumerate(cum_probs)
        if 0.03 <= float(cp) <= 0.97
    ]
    drop_i = exclude_idx if (exclude_idx is not None and len(valid_indices) >= 5) else None
    for idx in valid_indices:
        if drop_i is not None and idx == drop_i:
            continue
        pts.append((float(cutoffs_x[idx]), norm_ppf(float(cum_probs[idx]))))
    if len(pts) < 4:
        return None
    n = float(len(pts))
    mx = sum(x for x, _ in pts) / n
    mz = sum(z for _, z in pts) / n
    sxx = sum((x - mx) ** 2 for x, _ in pts)
    if sxx <= 1e-9:
        return None
    sxz = sum((x - mx) * (z - mz) for x, z in pts)
    b = sxz / sxx
    if b <= 1e-6:
        return None
    a = mz - b * mx
    rmse = math.sqrt(sum(((a + b * x) - z) ** 2 for x, z in pts) / n)
    return a, b, rmse


def evaluate_t6e_partition_cdf_probit_spline_rv(
    *,
    event_id: str,
    partition_domain: str,  # "WEATHER" | "COUNT" | "MACRO"
    station_or_series: str,
    tte_hours: float,
    neg_risk: bool,
    neg_risk_augmented: bool,
    brackets: Sequence[Mapping[str, Any]],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.028,
    min_prob_diff: float = 0.030,
    max_edge_sanity: float = 0.16,
    max_rmse_z: float = 0.12,
) -> Optional[Dict[str, Any]]:
    """
    `T6E_PARTITION_CDF_PROBIT_SPLINE_RV` — Closed-Partition (`negRisk == True`, `negRiskAugmented == False`,
    `5 <= N <= 35`) Leave-One-Bracket-Out (LOBO) Cumulative Probit CDF Spline RV (`0%`-Fee `POST_ONLY_MAKER`).
    Requires zero external weather/count forecasts: normalizes Polymarket's own complete-set partition
    (`0.92 <= sum_mid <= 1.12`), verifies smooth unimodal cumulative probit linearity (`rmse_z <= 0.12`),
    and quotes passive `0%`-fee liquidity ONLY on isolated single-bracket kinks before intraday truncation.
    """
    dom_u = str(partition_domain or "").strip().upper()
    st_u = str(station_or_series or "").strip().upper()
    if not neg_risk or neg_risk_augmented:
        return None
    if st_u == "KMIA" or "MIAMI" in st_u:
        return None
    if dom_u == "WEATHER":
        if not (12.0 <= float(tte_hours) <= 72.0):
            return None
    else:
        if not (6.0 <= float(tte_hours) <= 360.0):
            return None

    n_b = len(brackets)
    if not (5 <= n_b <= 35):
        return None

    rows: List[Dict[str, Any]] = []
    for br in brackets:
        mid_b = str(br.get("market_id") or "")
        ql_b = str(br.get("question") or "").lower()
        if not mid_b or mid_b in FROZEN_KMIA_MARKET_IDS or "kmia" in ql_b or "miami" in ql_b:
            return None
        if str(br.get("uma_status") or "").strip().lower() == "disputed":
            return None
        yb, nb = br.get("yes_book"), br.get("no_book")
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            return None
        if not yb.bids or not yb.asks or not nb.bids or not nb.asks:
            return None
        if yb.spread > 0.06 or nb.spread > 0.06:
            return None
        is_lt = bool(br.get("is_lower_tail"))
        is_ut = bool(br.get("is_upper_tail"))
        lo_v = sf(br.get("lo"), -1e9)
        hi_v = sf(br.get("hi"), 1e9)
        if not is_lt and not is_ut and hi_v < lo_v - 1e-6:
            return None
        sort_k = (-1e9, hi_v) if is_lt else ((lo_v, 1e9) if is_ut else (lo_v, hi_v))
        rows.append({
            "raw": br,
            "market_id": mid_b,
            "lo": lo_v,
            "hi": hi_v,
            "is_lt": is_lt,
            "is_ut": is_ut,
            "sort_k": sort_k,
            "yes_mid": yb.midpoint,
            "volume_usd": sf(br.get("volume_usd"), 0.0),
        })

    rows.sort(key=lambda x: x["sort_k"])
    if not rows[0]["is_lt"] or not rows[-1]["is_ut"]:
        return None
    if any(r["is_lt"] or r["is_ut"] for r in rows[1:-1]):
        return None
    # Guard cumulative count partitions against already-truncated lower tails (`lower_tail_mid < 1.5c`)
    if dom_u == "COUNT" and rows[0]["yes_mid"] < 0.015:
        return None

    # Verify contiguous non-overlapping interior boundaries and compute continuity-corrected cutoffs
    cutoffs: List[float] = []
    for k in range(n_b - 1):
        hi_k = rows[k]["hi"]
        lo_next = rows[k + 1]["lo"]
        gap = lo_next - hi_k
        if gap < -1e-6 or gap > 5.0:
            return None
        cutoffs.append(0.5 * (hi_k + lo_next))

    sum_mid = sum(r["yes_mid"] for r in rows)
    if not (0.92 <= sum_mid <= 1.12):
        return None
    q_norm = [r["yes_mid"] / sum_mid for r in rows]
    cum_p: List[float] = []
    acc_q = 0.0
    for k in range(n_b - 1):
        acc_q += q_norm[k]
        cum_p.append(acc_q)

    base_fit = fit_lobo_probit_cdf_spline(cutoffs, cum_p, exclude_idx=None)
    if base_fit is None or base_fit[2] > float(max_rmse_z):
        return None

    best: Optional[Dict[str, Any]] = None
    for i, r_i in enumerate(rows):
        if r_i["volume_usd"] < 300.0:
            continue
        # Hold out boundary `i` (or `i - 1` for upper tail) so a mispriced bracket cannot pull its own spline!
        hold_idx = min(i, n_b - 2)
        lobo = fit_lobo_probit_cdf_spline(cutoffs, cum_p, exclude_idx=hold_idx)
        if lobo is None or lobo[2] > float(max_rmse_z):
            continue
        a_fit, b_fit, rmse_fit = lobo
        cdf_hi = 1.0 if i == (n_b - 1) else norm_cdf(a_fit + b_fit * cutoffs[i])
        cdf_lo = 0.0 if i == 0 else norm_cdf(a_fit + b_fit * cutoffs[i - 1])
        p_hat = max(0.005, min(0.990, cdf_hi - cdf_lo))
        if abs(p_hat - r_i["yes_mid"]) < float(min_prob_diff):
            continue

        br_raw = r_i["raw"]
        yb_i: L2BookSnapshot = br_raw["yes_book"]
        nb_i: L2BookSnapshot = br_raw["no_book"]
        for side_u, p_side, bk in (("YES", p_hat, yb_i), ("NO", 1.0 - p_hat, nb_i)):
            if not (0.06 <= p_side <= 0.95) or bk.top_k_obi() < -0.30:
                continue
            tk = canonical_tick_size(bk.best_bid)
            cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
            lim_px, _ = snap_price_to_tick(
                min(0.95, bk.best_ask - tk, p_side - float(min_edge), cand_px),
                "BUY",
                tk,
            )
            if lim_px < 0.06 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
                continue
            edge = p_side - lim_px
            if edge < float(min_edge) or edge > float(max_edge_sanity):
                continue
            notional = upk_fractional_kelly_notional(
                p_model=p_side,
                eff_price=lim_px,
                nav_usd=nav_usd,
                kelly_fraction=0.22,
                prob_uncertainty_se=0.020,
                max_single_clip_pct=0.030,
                factor_headroom_usd=factor_headroom_usd,
            )
            sh = round(notional / lim_px, 4)
            if sh < MIN_ORDER_SHARES:
                continue
            eff_15x = round(min(0.985, lim_px + 0.004), 5)
            fkey_e = f"WEATHER:{st_u}" if dom_u == "WEATHER" else f"SPLINE:{dom_u}:{event_id}"
            cand = {
                "track": "T6E_PARTITION_CDF_PROBIT_SPLINE_RV",
                "sub_engine": f"PARTITION_{dom_u}_LOBO_PROBIT_MAKER",
                "execution_mode": "POST_ONLY_MAKER",
                "market_id": r_i["market_id"],
                "event_id": str(event_id),
                "cluster_id": f"SPLINE:{dom_u}:{event_id}",
                "factor_key": fkey_e,
                "partition_domain": dom_u,
                "station": st_u if dom_u == "WEATHER" else "",
                "station_or_series": st_u,
                "tte_hours": round(float(tte_hours), 2),
                "n_brackets": n_b,
                "sum_mid": round(sum_mid, 4),
                "spline_rmse_z": round(rmse_fit, 5),
                "question": str(br_raw.get("question") or "")[:100],
                "side": side_u,
                "p_model": round(p_side, 5),
                "p_yes_fair": round(p_hat, 5),
                "fee_type": "zero_fee_maker",
                "limit_px": lim_px,
                "entry_px": lim_px,
                "entry_px_15x": eff_15x,
                "shares": sh,
                "notional_usd": round(sh * lim_px, 4),
                "edge_bps": round(edge * 10000.0, 1),
                "edge_15x_bps": round((p_side - eff_15x) * 10000.0, 1),
                "quote_ttl_sec": 1200.0,
                "cancel_on_mid_drop": 0.018,
                "early_recycle_bid_px": 0.990,
                "obi": round(bk.top_k_obi(), 3),
            }
            if best is None or cand["edge_bps"] > best["edge_bps"]:
                best = cand
    return best


# ---------------------------------------------------------------------------
# PCL-074 Wave-5 Creative High-Velocity Profit-Maximizing Tracks (`T7A`–`T7F`)
# ---------------------------------------------------------------------------

def _score_taker_or_maker_candidate(
    *,
    track: str,
    sub_engine: str,
    market_id: str,
    event_id: str,
    cluster_id: str,
    factor_key: str,
    question: str,
    p_yes_lo: float,
    p_yes_hi: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    category: str,
    nav_usd: float,
    factor_headroom_usd: Optional[float],
    min_maker_edge: float,
    min_taker_edge: Optional[float],
    max_edge_sanity: float,
    quote_ttl_sec: float = 900.0,
    max_single_clip_pct: float = 0.035,
    prob_uncertainty_se: float = 0.020,
    allow_taker: bool = True,
    max_spread: float = 0.06,
    early_recycle_bid_px: float = 0.990,
    extra_fields: Optional[Mapping[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Shared deterministic execution scorer for `T7A`–`T7F`:
      1. Enforces `FROZEN_KMIA_MARKET_IDS`, non-crossed L2 books, `spread <= max_spread`, `obi >= -0.30`.
      2. Evaluates worst-case conservative side probability (`min(p_lo, p_hi)` for `YES`, `min(1-p_lo, 1-p_hi)` for `NO`).
      3. Optionally tries fee-verified L2 `TAKER` sweep (`min_taker_edge`), then falls back to `0%`-fee
         non-buried (`lim_px >= best_bid - 1e-9` and `lim_px <= best_ask - tick`) `POST_ONLY_MAKER`.
    """
    mid_s = str(market_id or "")
    ql = str(question or "").lower()
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or "kmia" in ql or "miami" in ql:
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    if yes_book.spread > float(max_spread) or no_book.spread > float(max_spread):
        return None

    p_lo = max(0.001, min(0.999, min(float(p_yes_lo), float(p_yes_hi))))
    p_hi = max(0.001, min(0.999, max(float(p_yes_lo), float(p_yes_hi))))
    p_yes_cons = p_lo
    p_no_cons = 1.0 - p_hi
    p_yes_mid_hat = 0.5 * (p_lo + p_hi)

    rate, exp, _, ftype = resolve_canonical_fee_params(
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category=category,
    )
    extra = dict(extra_fields) if isinstance(extra_fields, Mapping) else {}
    best: Optional[Dict[str, Any]] = None

    for side_u, p_side, bk in (("YES", p_yes_cons, yes_book), ("NO", p_no_cons, no_book)):
        if not (0.055 <= p_side <= 0.960) or bk.top_k_obi() < -0.30:
            continue
        if allow_taker and min_taker_edge is not None and 0.06 <= bk.best_ask <= 0.95:
            eff_est, _ = compute_buy_effective_price(bk.best_ask, fee_rate=rate, fee_exponent=exp, is_maker=False)
            if float(min_taker_edge) <= (p_side - eff_est) <= float(max_edge_sanity):
                notional_t = upk_fractional_kelly_notional(
                    p_model=p_side,
                    eff_price=eff_est,
                    nav_usd=nav_usd,
                    kelly_fraction=0.25,
                    prob_uncertainty_se=prob_uncertainty_se,
                    max_single_clip_pct=max_single_clip_pct,
                    factor_headroom_usd=factor_headroom_usd,
                )
                fill = simulate_l2_buy_sweep(
                    bk,
                    notional_t,
                    fee_rate=rate,
                    fee_exponent=exp,
                    max_price=min(0.965, p_side - 0.014),
                )
                if fill.filled and float(min_taker_edge) <= (p_side - fill.eff_px) <= float(max_edge_sanity):
                    net_e = p_side - fill.eff_px
                    cand_t: Dict[str, Any] = {
                        "track": track,
                        "sub_engine": f"{sub_engine}_TAKER",
                        "execution_mode": "TAKER",
                        "market_id": mid_s,
                        "event_id": str(event_id),
                        "cluster_id": cluster_id,
                        "factor_key": factor_key,
                        "question": str(question)[:100],
                        "side": side_u,
                        "p_model": round(p_side, 5),
                        "p_yes_fair": round(p_yes_mid_hat, 5),
                        "fee_type": ftype,
                        "entry_px": fill.eff_px,
                        "entry_px_15x": fill.eff_px_15x_stress,
                        "shares": fill.net_shares,
                        "notional_usd": fill.spent_usd,
                        "edge_bps": round(net_e * 10000.0, 1),
                        "edge_15x_bps": round((p_side - fill.eff_px_15x_stress) * 10000.0, 1),
                        "obi": round(bk.top_k_obi(), 3),
                        **extra,
                    }
                    if best is None or cand_t["edge_bps"] > best["edge_bps"]:
                        best = cand_t
                    continue

        tk = canonical_tick_size(bk.best_bid)
        cand_px = bk.best_bid + tk if (bk.best_ask - bk.best_bid) >= (2.0 * tk - 1e-9) else bk.best_bid
        lim_px, _ = snap_price_to_tick(
            min(0.955, bk.best_ask - tk, p_side - float(min_maker_edge), cand_px),
            "BUY",
            tk,
        )
        if lim_px < 0.05 or lim_px < bk.best_bid - 1e-9 or lim_px >= bk.best_ask - 1e-9:
            continue
        edge_m = p_side - lim_px
        if edge_m < float(min_maker_edge) or edge_m > float(max_edge_sanity):
            continue
        notional_m = upk_fractional_kelly_notional(
            p_model=p_side,
            eff_price=lim_px,
            nav_usd=nav_usd,
            kelly_fraction=0.25,
            prob_uncertainty_se=prob_uncertainty_se,
            max_single_clip_pct=max_single_clip_pct,
            factor_headroom_usd=factor_headroom_usd,
        )
        sh_m = round(notional_m / lim_px, 4)
        if sh_m < MIN_ORDER_SHARES:
            continue
        eff_15x = round(min(0.985, lim_px + 0.004), 5)
        cand_m: Dict[str, Any] = {
            "track": track,
            "sub_engine": f"{sub_engine}_MAKER",
            "execution_mode": "POST_ONLY_MAKER",
            "market_id": mid_s,
            "event_id": str(event_id),
            "cluster_id": cluster_id,
            "factor_key": factor_key,
            "question": str(question)[:100],
            "side": side_u,
            "p_model": round(p_side, 5),
            "p_yes_fair": round(p_yes_mid_hat, 5),
            "fee_type": "zero_fee_maker",
            "limit_px": lim_px,
            "entry_px": lim_px,
            "entry_px_15x": eff_15x,
            "shares": sh_m,
            "notional_usd": round(sh_m * lim_px, 4),
            "edge_bps": round(edge_m * 10000.0, 1),
            "edge_15x_bps": round((p_side - eff_15x) * 10000.0, 1),
            "quote_ttl_sec": float(quote_ttl_sec),
            "cancel_on_mid_drop": 0.020,
            "early_recycle_bid_px": float(early_recycle_bid_px),
            "obi": round(bk.top_k_obi(), 3),
            **extra,
        }
        if best is None or cand_m["edge_bps"] > best["edge_bps"]:
            best = cand_m
    return best


def evaluate_t7a_esports_live_map1_and_series_triangle_rv(
    *,
    event_id: str,
    series_format: str,  # "bo3" | "bo5"
    match_title: str,
    map_probs_team0: Mapping[int, Tuple[float, float, float]],  # {map_idx: (p_team0_mid, spread, vol_usd)}
    targets: Sequence[Mapping[str, Any]],  # [{"market_id","question","target_kind","flipped","yes_book","no_book","volume_usd","fees_enabled","fee_type","uma_status"}]
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.028,
    min_taker_edge: float = 0.040,
    max_edge_sanity: float = 0.20,
) -> Optional[Dict[str, Any]]:
    """
    `T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV` — Score-Independent In-Play Esports Map-Triangle
    & Conditional Series Identity RV (`$10.89M/24h` Dota 2 / CS2 / Valorant / LoL, `0` external feed lag):
      1. `BO3` Live Map 1 (`0.06 <= p1(t) <= 0.94`, unstarted `0.15 <= p2 <= 0.85`):
         - Exact Map-3-free identities: `P(Team0 -1.5) = p1 * p2`, `P(Team0 +1.5) = 1 - (1 - p1)*(1 - p2)`,
           `P(Over 2.5) = p1*(1 - p2) + (1 - p1)*p2`.
         - Conservative `MATCH_WINNER` band across decider Map 3 skill `q3 in [max(0.15, p2 - 0.10), min(0.85, p2 + 0.10)]`
           (or tight `Map 3 Winner` book when open).
      2. `BO3` Post-Map-1 (`p1 >= 0.96` or `<= 0.04`, live `0.06 <= p2(t) <= 0.94`):
         - Prices `MATCH_WINNER` ONLY (`0%` overlap with `T5H`'s `O/U 2.5` & `-1.5` quotes) via
           `P(Leader wins BO3) = p_L(2) + (1 - p_L(2)) * q3` across `q3 in [0.18, 0.82]` (or tight `Map 3`).
      3. `BO5` Live Series (`1-1` exact BO3 over Maps 3–5; `2-0`/`0-2` exact `Over 3.5` & `-2.5` identities).
    """
    fmt = str(series_format or "bo3").strip().lower()
    if fmt not in ("bo3", "bo5") or not targets:
        return None

    m1 = map_probs_team0.get(1)
    m2 = map_probs_team0.get(2)
    m3 = map_probs_team0.get(3)
    m4 = map_probs_team0.get(4)
    if m1 is None or m2 is None:
        return None

    p1, s1, v1 = sf(m1[0], -1.0), sf(m1[1], 1.0), sf(m1[2], 0.0)
    p2, s2, v2 = sf(m2[0], -1.0), sf(m2[1], 1.0), sf(m2[2], 0.0)

    # Map team0-perspective `[lo, hi]` bands per `target_kind`
    bands_t0: Dict[str, Tuple[float, float, str]] = {}

    if fmt == "bo3":
        # Regime 1: Live Map 1 in-play + unstarted Map 2
        if 0.06 <= p1 <= 0.94 and s1 <= 0.05 and v1 >= 1000.0 and 0.14 <= p2 <= 0.86 and s2 <= 0.05 and (v2 >= 150.0 or s2 <= 0.03):
            p1_g = (max(0.03, p1 - 0.5 * s1), min(0.97, p1 + 0.5 * s1))
            p2_g = (max(0.10, p2 - 0.5 * s2), min(0.90, p2 + 0.5 * s2))
            if m3 is not None and 0.12 <= sf(m3[0]) <= 0.88 and sf(m3[1], 1.0) <= 0.05:
                q3_g = (max(0.10, sf(m3[0]) - 0.5 * sf(m3[1]) - 0.02), min(0.90, sf(m3[0]) + 0.5 * sf(m3[1]) + 0.02))
            else:
                q3_g = (max(0.15, p2_g[0] - 0.10), min(0.85, p2_g[1] + 0.10))

            hc_m15 = [a * b for a in p1_g for b in p2_g]
            hc_p15 = [1.0 - (1.0 - a) * (1.0 - b) for a in p1_g for b in p2_g]
            ov_25 = [a * (1.0 - b) + (1.0 - a) * b for a in p1_g for b in p2_g]
            mw_vals = [
                a * b + (a * (1.0 - b) + (1.0 - a) * b) * q3
                for a in p1_g for b in p2_g for q3 in q3_g
            ]
            bands_t0["HANDICAP_TEAM0_MINUS_1_5"] = (min(hc_m15), max(hc_m15), "BO3_LIVE_M1_HC_M15")
            bands_t0["HANDICAP_TEAM1_MINUS_1_5"] = (min(hc_p15), max(hc_p15), "BO3_LIVE_M1_HC_P15")
            bands_t0["TOTAL_OVER_2_5"] = (min(ov_25), max(ov_25), "BO3_LIVE_M1_OVER25")
            bands_t0["MATCH_WINNER"] = (min(mw_vals), max(mw_vals), "BO3_LIVE_M1_MATCH")

        # Regime 2: Map 1 settled (`1-0` or `0-1`), Map 2 active/intermission -> price MATCH_WINNER only (zero overlap with T5H)
        elif (p1 >= 0.96 or p1 <= 0.04) and 0.06 <= p2 <= 0.94 and s2 <= 0.05 and v2 >= 500.0:
            t0_won_m1 = p1 >= 0.96
            p2_g = (max(0.03, p2 - 0.5 * s2), min(0.97, p2 + 0.5 * s2))
            if m3 is not None and 0.10 <= sf(m3[0]) <= 0.90 and sf(m3[1], 1.0) <= 0.05:
                q3_g = (max(0.08, sf(m3[0]) - 0.5 * sf(m3[1]) - 0.02), min(0.92, sf(m3[0]) + 0.5 * sf(m3[1]) + 0.02))
            else:
                q3_g = (0.18, 0.82)
            mw_vals = []
            for b in p2_g:
                for q3 in q3_g:
                    if t0_won_m1:
                        mw_vals.append(b + (1.0 - b) * q3)
                    else:
                        mw_vals.append(b * q3)
            bands_t0["MATCH_WINNER"] = (min(mw_vals), max(mw_vals), "BO3_POST_M1_MATCH")

    elif fmt == "bo5":
        m1_done = p1 >= 0.96 or p1 <= 0.04
        m2_done = p2 >= 0.96 or p2 <= 0.04
        if m1_done and m2_done and m3 is not None:
            p3, s3, v3 = sf(m3[0], -1.0), sf(m3[1], 1.0), sf(m3[2], 0.0)
            if 0.06 <= p3 <= 0.94 and s3 <= 0.05 and v3 >= 400.0:
                p3_g = (max(0.03, p3 - 0.5 * s3), min(0.97, p3 + 0.5 * s3))
                w1 = 1 if p1 >= 0.96 else 0
                w2 = 1 if p2 >= 0.96 else 0
                wins_t0 = w1 + w2
                if wins_t0 == 2:
                    # Team 0 leads 2-0: sweeps 3-0 iff wins Map 3!
                    bands_t0["HANDICAP_TEAM0_MINUS_2_5"] = (p3_g[0], p3_g[1], "BO5_2_0_HC_M25")
                    bands_t0["TOTAL_OVER_3_5"] = (1.0 - p3_g[1], 1.0 - p3_g[0], "BO5_2_0_OVER35")
                elif wins_t0 == 0:
                    # Team 1 leads 0-2: Team 0 +2.5 (`HANDICAP_TEAM1_MINUS_2_5`) == Over 3.5 == Team 0 wins Map 3!
                    bands_t0["HANDICAP_TEAM1_MINUS_2_5"] = (p3_g[0], p3_g[1], "BO5_0_2_HC_P25")
                    bands_t0["TOTAL_OVER_3_5"] = (p3_g[0], p3_g[1], "BO5_0_2_OVER35")
                elif wins_t0 == 1 and m4 is not None:
                    # Tied 1-1: Maps 3-5 form an exact BO3!
                    p4, s4, v4 = sf(m4[0], -1.0), sf(m4[1], 1.0), sf(m4[2], 0.0)
                    if 0.14 <= p4 <= 0.86 and s4 <= 0.05 and (v4 >= 100.0 or s4 <= 0.03):
                        p4_g = (max(0.10, p4 - 0.5 * s4), min(0.90, p4 + 0.5 * s4))
                        q5_g = (max(0.15, p4_g[0] - 0.10), min(0.85, p4_g[1] + 0.10))
                        hc_m15 = [a * b for a in p3_g for b in p4_g]
                        hc_p15 = [1.0 - (1.0 - a) * (1.0 - b) for a in p3_g for b in p4_g]
                        ov_45 = [a * (1.0 - b) + (1.0 - a) * b for a in p3_g for b in p4_g]
                        mw_5 = [a * b + (a * (1.0 - b) + (1.0 - a) * b) * q5 for a in p3_g for b in p4_g for q5 in q5_g]
                        bands_t0["HANDICAP_TEAM0_MINUS_1_5"] = (min(hc_m15), max(hc_m15), "BO5_1_1_HC_M15")
                        bands_t0["HANDICAP_TEAM1_MINUS_1_5"] = (min(hc_p15), max(hc_p15), "BO5_1_1_HC_P15")
                        bands_t0["TOTAL_OVER_4_5"] = (min(ov_45), max(ov_45), "BO5_1_1_OVER45")
                        bands_t0["MATCH_WINNER"] = (min(mw_5), max(mw_5), "BO5_1_1_MATCH")

    if not bands_t0:
        return None

    best: Optional[Dict[str, Any]] = None
    for tgt in targets:
        if str(tgt.get("uma_status") or "").strip().lower() == "disputed":
            continue
        tkind = str(tgt.get("target_kind") or "").strip().upper()
        vol_t = sf(tgt.get("volume_usd"), 0.0)
        if tkind not in bands_t0 or vol_t < (500.0 if tkind == "MATCH_WINNER" else 200.0):
            continue
        yb, nb = tgt.get("yes_book"), tgt.get("no_book")
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            continue
        lo_0, hi_0, rule_tag = bands_t0[tkind]
        flipped = bool(tgt.get("flipped", False))
        if flipped and tkind == "MATCH_WINNER":
            p_lo_t, p_hi_t = 1.0 - hi_0, 1.0 - lo_0
        else:
            p_lo_t, p_hi_t = lo_0, hi_0

        cand = _score_taker_or_maker_candidate(
            track="T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
            sub_engine=rule_tag,
            market_id=str(tgt.get("market_id") or ""),
            event_id=str(event_id),
            cluster_id=f"ESP_LIVE:{event_id}",
            factor_key=f"ESPORT:LIVE:{event_id}",
            question=str(tgt.get("question") or match_title),
            p_yes_lo=p_lo_t,
            p_yes_hi=p_hi_t,
            yes_book=yb,
            no_book=nb,
            fees_enabled=tgt.get("fees_enabled", True),
            fee_type=tgt.get("fee_type", "sports_fees_v3"),
            category="sports",
            nav_usd=nav_usd,
            factor_headroom_usd=factor_headroom_usd,
            min_maker_edge=min_maker_edge,
            min_taker_edge=min_taker_edge,
            max_edge_sanity=max_edge_sanity,
            quote_ttl_sec=240.0,
            max_single_clip_pct=0.030,
            prob_uncertainty_se=0.024,
            allow_taker=True,
            max_spread=0.06,
            extra_fields={
                "league": "ESPORTS",
                "series_format": fmt,
                "target_kind": tkind,
                "map1_p0": round(p1, 4),
                "map2_p0": round(p2, 4),
                "allow_inplay": True,
            },
        )
        if cand is not None and (best is None or cand["edge_bps"] > best["edge_bps"]):
            best = cand
    return best


_US_TOTAL_SIGMA_DEFAULTS: Dict[str, float] = {
    "NBA": 16.5,
    "NCAAB": 14.5,
    "NFL": 13.5,
    "CFB": 15.5,
}


def evaluate_t7b_sports_halftime_and_team_total_tree_rv(
    *,
    event_id: str,
    league: str,  # "NBA" | "NCAAB" | "NFL" | "CFB" | "SOCCER"
    match_title: str,
    submarkets: Sequence[Mapping[str, Any]],
    # US 2-way anchors (`NBA`/`NCAAB`/`NFL`/`CFB`)
    ml_team0_prob: float = 0.0,
    ml_team1_prob: float = 0.0,
    ml_spread_raw: float = 1.0,
    ml_volume_usd: float = 0.0,
    fg_total_line: Optional[float] = None,
    fg_p_over: Optional[float] = None,
    # Soccer 3-way Dixon-Coles anchors (`SOCCER`)
    soccer_p_home: float = 0.0,
    soccer_p_draw: float = 0.0,
    soccer_p_away: float = 0.0,
    soccer_ou_line: Optional[float] = None,
    soccer_p_over: Optional[float] = None,
    game_start_ts: float = 0.0,
    now_ts: float = 0.0,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.026,
    max_edge_sanity: float = 0.16,
) -> Optional[Dict[str, Any]]:
    """
    `T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV` — Pre-Game Sub-Period (`1st Half`) & `Team Total` /
    `Exact Score` Distributional Tree RV (`0%`-Fee `POST_ONLY_MAKER`, `T - 180s` pre-kickoff cutoff):
      - US Sports (`NBA`/`NCAAB`/`NFL`/`CFB`): Recovers Full-Game `(mu_total, mu_diff)` from de-vigged
        Full-Game Moneyline + Full-Game `O/U Total`, pricing exact algebraic `TEAM_TOTAL`
        (`Score_0 = (Total + Margin)/2`) and `FIRST_HALF_TOTAL`, `FIRST_HALF_SPREAD`, `FIRST_HALF_MONEYLINE`,
        `FIRST_HALF_TEAM_TOTAL` across conservative `f_1h in [0.476, 0.505]` and `sigma * [0.88, 1.12]`.
      - Soccer (`SOCCER`): Uses calibrated 3-Way + FG Total Dixon-Coles `(lam_H, lam_A)` (`rmse <= 0.025`)
        to price Full-Game `EXACT_SCORE` (`0..4`) across `rho in [-0.15, -0.04]` and `FIRST_HALF_TOTAL`,
        `FIRST_HALF_BTTS`, `FIRST_HALF_TEAM_TOTAL`, `HALFTIME_RESULT` across `f_1h in [0.415, 0.465]`.
    """
    lg = str(league or "").strip().upper()
    if game_start_ts > 0.0 and now_ts > 0.0 and (float(game_start_ts) - float(now_ts)) < 180.0:
        return None
    if not submarkets:
        return None

    best: Optional[Dict[str, Any]] = None

    if lg in ("NBA", "NCAAB", "NFL", "CFB"):
        if float(ml_spread_raw) > 0.045 or float(ml_volume_usd) < 1200.0:
            return None
        dv_ml = power_devig_probs((ml_team0_prob, ml_team1_prob))
        if dv_ml is None or not (0.06 <= dv_ml[0] <= 0.94):
            return None
        p0_ml = dv_ml[0]
        sig_diff0 = _US_SPORTS_SIGMA_DEFAULTS[lg]
        sig_tot0 = _US_TOTAL_SIGMA_DEFAULTS[lg]
        mu_diff = sig_diff0 * norm_ppf(p0_ml)

        has_tot = (
            fg_total_line is not None
            and fg_p_over is not None
            and 25.0 <= float(fg_total_line) <= 290.0
            and 0.12 <= float(fg_p_over) <= 0.88
        )
        mu_tot = (float(fg_total_line) + sig_tot0 * norm_ppf(float(fg_p_over))) if has_tot and fg_total_line is not None and fg_p_over is not None else 0.0
        sig_team0 = 0.5 * math.sqrt(sig_tot0 * sig_tot0 + sig_diff0 * sig_diff0)
        f1h_band = (0.478, 0.504) if lg in ("NBA", "NCAAB") else (0.475, 0.505)

        for sm in submarkets:
            if str(sm.get("uma_status") or "").strip().lower() == "disputed":
                continue
            kind = str(sm.get("kind") or "").strip().upper()
            ln = sf(sm.get("line"), 0.0)
            t_idx = int(sm.get("team_idx", 0))
            yb, nb = sm.get("yes_book"), sm.get("no_book")
            if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
                continue
            if kind in ("TEAM_TOTAL", "FIRST_HALF_TOTAL", "FIRST_HALF_SPREAD", "FIRST_HALF_TEAM_TOTAL"):
                av = abs(ln)
                if av < 0.5 or abs((av * 2.0) - round(av * 2.0)) > 0.02 or abs(av - round(av)) < 0.25:
                    continue

            preds: List[float] = []
            if kind == "TEAM_TOTAL":
                if not has_tot or t_idx not in (0, 1):
                    continue
                mu_tm = 0.5 * (mu_tot + (mu_diff if t_idx == 0 else -mu_diff))
                for sm_m in (0.88, 1.00, 1.12):
                    preds.append(1.0 - norm_cdf((ln - mu_tm) / (sig_team0 * sm_m)))
            elif kind == "FIRST_HALF_TOTAL":
                if not has_tot:
                    continue
                for f_h in f1h_band:
                    for sm_m in (0.90, 1.10):
                        sig_1h = sig_tot0 * math.sqrt(f_h) * sm_m
                        preds.append(1.0 - norm_cdf((ln - f_h * mu_tot) / sig_1h))
            elif kind == "FIRST_HALF_SPREAD":
                if t_idx not in (0, 1):
                    continue
                mu_d_t = mu_diff if t_idx == 0 else -mu_diff
                for f_h in f1h_band:
                    for sm_m in (0.88, 1.12):
                        sig_1h_d = sig_diff0 * math.sqrt(f_h) * sm_m
                        preds.append(norm_cdf((f_h * mu_d_t + ln) / sig_1h_d))
            elif kind == "FIRST_HALF_MONEYLINE":
                if t_idx not in (0, 1):
                    continue
                mu_d_t = mu_diff if t_idx == 0 else -mu_diff
                for f_h in f1h_band:
                    for sm_m in (0.88, 1.12):
                        sig_1h_d = sig_diff0 * math.sqrt(f_h) * sm_m
                        # Discount slight 1H tie mass (~2% NBA, ~6% NFL) conservatively toward 0.50
                        p_win_cont = norm_cdf((f_h * mu_d_t) / sig_1h_d)
                        tie_w = 0.025 if lg in ("NBA", "NCAAB") else 0.065
                        preds.append((1.0 - tie_w) * p_win_cont + 0.5 * tie_w)
            elif kind == "FIRST_HALF_TEAM_TOTAL":
                if not has_tot or t_idx not in (0, 1):
                    continue
                mu_tm = 0.5 * (mu_tot + (mu_diff if t_idx == 0 else -mu_diff))
                for f_h in f1h_band:
                    for sm_m in (0.88, 1.12):
                        sig_1h_tm = sig_team0 * math.sqrt(f_h) * sm_m
                        preds.append(1.0 - norm_cdf((ln - f_h * mu_tm) / sig_1h_tm))
            else:
                continue

            if not preds:
                continue
            cand = _score_taker_or_maker_candidate(
                track="T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV",
                sub_engine=f"US_{lg}_{kind}",
                market_id=str(sm.get("market_id") or ""),
                event_id=str(sm.get("event_id") or event_id),
                cluster_id=f"SUB_TREE:{lg}:{event_id}",
                factor_key=f"SPORT:{lg}:{event_id}",
                question=str(sm.get("question") or match_title),
                p_yes_lo=min(preds),
                p_yes_hi=max(preds),
                yes_book=yb,
                no_book=nb,
                fees_enabled=True,
                fee_type="sports_fees_v3",
                category="sports",
                nav_usd=nav_usd,
                factor_headroom_usd=factor_headroom_usd,
                min_maker_edge=min_edge,
                min_taker_edge=None,
                max_edge_sanity=max_edge_sanity,
                quote_ttl_sec=900.0,
                allow_taker=False,
                max_spread=0.06,
                extra_fields={
                    "league": lg,
                    "derivative_kind": kind,
                    "line": round(ln, 2),
                    "game_start_ts": round(float(game_start_ts), 3),
                },
            )
            if cand is not None and (best is None or cand["edge_bps"] > best["edge_bps"]):
                best = cand
        return best

    if lg == "SOCCER":
        dv_3w = power_devig_probs((soccer_p_home, soccer_p_draw, soccer_p_away))
        if dv_3w is None:
            return None
        fit_lo = solve_dixon_coles_lambdas(dv_3w[0], dv_3w[1], dv_3w[2], ou_line=soccer_ou_line, p_over=soccer_p_over, rho=-0.15)
        fit_hi = solve_dixon_coles_lambdas(dv_3w[0], dv_3w[1], dv_3w[2], ou_line=soccer_ou_line, p_over=soccer_p_over, rho=-0.04)
        if fit_lo is None or fit_hi is None or max(fit_lo[2], fit_hi[2]) > 0.025:
            return None
        fg_mats = (
            dixon_coles_goal_matrix(fit_lo[0], fit_lo[1], rho=-0.15, max_goals=11),
            dixon_coles_goal_matrix(fit_hi[0], fit_hi[1], rho=-0.04, max_goals=11),
        )
        fh_mats = [
            dixon_coles_goal_matrix(f_h * fit_pair[0], f_h * fit_pair[1], rho=-0.06, max_goals=8)
            for fit_pair in (fit_lo, fit_hi)
            for f_h in (0.415, 0.465)
        ]

        for sm in submarkets:
            if str(sm.get("uma_status") or "").strip().lower() == "disputed":
                continue
            kind = str(sm.get("kind") or "").strip().upper()
            ln = sf(sm.get("line"), 0.0)
            yb, nb = sm.get("yes_book"), sm.get("no_book")
            if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
                continue
            preds_s: List[float] = []
            if kind == "EXACT_SCORE":
                sh_g = int(sm.get("score_home", -1))
                sa_g = int(sm.get("score_away", -1))
                if not (0 <= sh_g <= 4 and 0 <= sa_g <= 4) or yb.spread > 0.045 or nb.spread > 0.045:
                    continue
                preds_s = [m_fg[sh_g][sa_g] for m_fg in fg_mats]
            elif kind == "FIRST_HALF_TOTAL":
                for m_1h in fh_mats:
                    pv = dixon_coles_derivative_prob(m_1h, kind="TOTAL", line=ln)
                    if pv is not None:
                        preds_s.append(pv)
            elif kind == "FIRST_HALF_BTTS":
                for m_1h in fh_mats:
                    pv = dixon_coles_derivative_prob(m_1h, kind="BTTS")
                    if pv is not None:
                        preds_s.append(pv)
            elif kind == "FIRST_HALF_TEAM_TOTAL":
                is_h = bool(sm.get("is_home_team", True))
                for m_1h in fh_mats:
                    pv = dixon_coles_derivative_prob(m_1h, kind="TEAM_TOTAL", line=ln, is_home_team=is_h)
                    if pv is not None:
                        preds_s.append(pv)
            elif kind == "HALFTIME_RESULT":
                ht_res = str(sm.get("ht_result") or "").strip().upper()
                if ht_res not in ("HOME", "DRAW", "AWAY"):
                    continue
                for m_1h in fh_mats:
                    acc_ht = 0.0
                    for hi_i, rw in enumerate(m_1h):
                        for ai_i, pv_c in enumerate(rw):
                            if (ht_res == "HOME" and hi_i > ai_i) or (ht_res == "DRAW" and hi_i == ai_i) or (ht_res == "AWAY" and ai_i > hi_i):
                                acc_ht += pv_c
                    preds_s.append(acc_ht)
            else:
                continue

            if not preds_s:
                continue
            cand = _score_taker_or_maker_candidate(
                track="T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV",
                sub_engine=f"SOCCER_{kind}",
                market_id=str(sm.get("market_id") or ""),
                event_id=str(sm.get("event_id") or event_id),
                cluster_id=f"SUB_TREE:SOCCER:{event_id}",
                factor_key=f"SOCCER_DC:{event_id}",
                question=str(sm.get("question") or match_title),
                p_yes_lo=min(preds_s),
                p_yes_hi=max(preds_s),
                yes_book=yb,
                no_book=nb,
                fees_enabled=True,
                fee_type="sports_fees_v3",
                category="sports",
                nav_usd=nav_usd,
                factor_headroom_usd=factor_headroom_usd,
                min_maker_edge=min_edge,
                min_taker_edge=None,
                max_edge_sanity=max_edge_sanity,
                quote_ttl_sec=900.0,
                allow_taker=False,
                max_spread=0.055 if kind != "EXACT_SCORE" else 0.045,
                extra_fields={
                    "league": "SOCCER",
                    "derivative_kind": kind,
                    "line": round(ln, 2),
                    "game_start_ts": round(float(game_start_ts), 3),
                },
            )
            if cand is not None and (best is None or cand["edge_bps"] > best["edge_bps"]):
                best = cand
        return best

    return None


def evaluate_t7c_kalshi_extended_oracle_rv(
    *,
    sub_domain: str,  # "NBA_EXT_PROP" | "US_1H_SPREAD_TOTAL" | "EU_SOCCER_2WAY"
    league: str,
    date_tag: str,
    event_id: str,
    market_id: str,
    question: str,
    kalshi_ticker: str,
    kalshi_yes_bid: float,
    kalshi_yes_ask: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    game_start_ts: float = 0.0,
    now_ts: float = 0.0,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.025,
    min_taker_edge: float = 0.042,
    max_edge_sanity: float = 0.20,
) -> Optional[Dict[str, Any]]:
    """
    `T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE` — CFTC-Regulated Kalshi Institutional Oracle
    across 1,100+ Tight Extended Sports Books Untouched by `T4H`/`T5B` (`100%` Polymarket execution per `D-013`):
      1. `NBA_EXT_PROP`: `KXNBAREB`, `KXNBAAST`, `KXNBA3PT` exact `.5`-hook rebounds, assists & threes.
      2. `US_1H_SPREAD_TOTAL`: `KXNBA1HSPREAD`/`TOTAL`, `KXNFL1HSPREAD`/`TOTAL` exact `.5`-hook 1st-half lines.
      3. `EU_SOCCER_2WAY`: `KXLALIGA*`, `KXSERIEA*`, `KXBUNDESLIGA*`, `KXUCL*` exact `.5`-hook 2-way lines.
    """
    dom_u = str(sub_domain or "").strip().upper()
    lg_u = str(league or "SPORTS").strip().upper()
    if dom_u not in ("NBA_EXT_PROP", "US_1H_SPREAD_TOTAL", "EU_SOCCER_2WAY"):
        return None
    if str(uma_status or "").strip().lower() == "disputed":
        return None
    if game_start_ts > 0.0 and now_ts > 0.0 and (float(game_start_ts) - float(now_ts)) < 180.0:
        return None
    kb, ka = sf(kalshi_yes_bid, -1.0), sf(kalshi_yes_ask, -1.0)
    if not (0.04 <= kb < ka <= 0.96) or (ka - kb) > 0.045:
        return None
    k_mid = 0.5 * (kb + ka)
    k_sp = ka - kb
    # Conservative quarter-spread institutional uncertainty band `[k_mid - 0.25*sp, k_mid + 0.25*sp]`
    p_lo = max(0.01, k_mid - 0.25 * k_sp)
    p_hi = min(0.99, k_mid + 0.25 * k_sp)

    return _score_taker_or_maker_candidate(
        track="T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
        sub_engine=f"KEXT_{dom_u}",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"KEXT:{lg_u}:{date_tag}:{event_id}",
        factor_key=f"SPORT:{lg_u}:{event_id}",
        question=question,
        p_yes_lo=p_lo,
        p_yes_hi=p_hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="sports",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=min_taker_edge,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=720.0,
        max_single_clip_pct=0.035,
        prob_uncertainty_se=0.020,
        allow_taker=(float(volume_usd) >= 250.0),
        max_spread=0.06,
        extra_fields={
            "league": lg_u,
            "sub_domain": dom_u,
            "kalshi_ticker": str(kalshi_ticker),
            "kalshi_mid": round(k_mid, 4),
            "kalshi_spread": round(k_sp, 4),
            "game_start_ts": round(float(game_start_ts), 3),
        },
    )


_SURVIVAL_DEC_RE = re.compile(
    r"\b(?:continues?\s+through|remains?\s+(?:in\s+\w+\s+)?through|holds?\s+through|stays?\s+\w+\s+through|in\s+effect\s+through)\b",
    re.IGNORECASE,
)
_FDV_MCAP_STRIKE_RE = re.compile(
    r"\b(?:fdv|fully\s+diluted\s+valuation|market\s+cap)\b.*?\b(?:above|over|exceed|>\s*)\s*\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kmb]|tn|t)?\b",
    re.IGNORECASE,
)


def is_decreasing_survival_question(question: str, event_title: str = "") -> bool:
    """Detects monotone-decreasing survival ladders (`continues through <date>?`, `remains through <date>?`)."""
    return bool(_SURVIVAL_DEC_RE.search(f"{event_title} {question}"))


def parse_fdv_mcap_strike_question(question: str, event_title: str = "") -> Optional[float]:
    """Parses `$K`/`$M`/`$B`/`$T` strike from `FDV above $K` or `market cap above $K` rungs."""
    m = _FDV_MCAP_STRIKE_RE.search(f"{event_title} {question}")
    if not m:
        return None
    val = sf(m.group(1).replace(",", ""), 0.0)
    sfx = (m.group(2) or "").lower()
    mult = (
        1e3 if sfx == "k"
        else (1e6 if sfx == "m"
        else (1e9 if sfx == "b"
        else (1e12 if sfx in ("t", "tn") else 1.0)))
    )
    strike = val * mult
    return round(strike, 2) if strike >= 1e5 else None


def evaluate_t7d_survival_hazard_and_fdv_surface_rv(
    *,
    event_id: str,
    surface_mode: str,  # "SURVIVAL_DECREASING" | "CUMULATIVE_QDATE" | "FDV_STRIKE_PROBIT"
    rungs: Sequence[Mapping[str, Any]],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.022,
    min_taker_edge: float = 0.032,
    max_edge_sanity: float = 0.18,
    max_tte_days: float = 65.0,
) -> Optional[Dict[str, Any]]:
    """
    `T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV` — Multi-Horizon Survival, Question-Date Hazard &
    Spot-Free `FDV`/`Market-Cap` Log-Probit Surface RV:
      1. `SURVIVAL_DECREASING`: Decreasing survival ladders (`"continues through <date>?"`), enforcing
         calendar survival dominance (`S(t_long) <= S(t_short)`) + exponential hazard `S(t2) = S(t1)^(1-w) * S(t3)^w`.
      2. `CUMULATIVE_QDATE`: Cumulative `"by <date>?"` ladders sorted by **parsed question-text deadline**
         (immune to `m["endDate"]` metadata inversions!) across `zero_fees`, `tech_fees`, `politics_fees`, `economics_fees`.
      3. `FDV_STRIKE_PROBIT`: Spot-free multi-strike `"FDV above $K"` / `"market cap above $K"` ladders (`>= 4` strikes),
         enforcing strike monotonicity (`P(> K_hi) <= P(> K_lo)`) + Leave-One-Strike-Out OLS log-probit fit.
    """
    mode = str(surface_mode or "").strip().upper()
    if mode not in ("SURVIVAL_DECREASING", "CUMULATIVE_QDATE", "FDV_STRIKE_PROBIT"):
        return None

    valid: List[Dict[str, Any]] = []
    for r in rungs:
        mid_r = str(r.get("market_id") or "")
        ql_r = str(r.get("question") or "").lower()
        if not mid_r or mid_r in FROZEN_KMIA_MARKET_IDS or "kmia" in ql_r or "miami" in ql_r:
            continue
        if str(r.get("uma_status") or "").strip().lower() == "disputed":
            continue
        tte_d = sf(r.get("tte_days"), 0.0)
        vol_v = sf(r.get("volume_usd"), 0.0)
        yb, nb = r.get("yes_book"), r.get("no_book")
        if not (0.25 <= tte_d <= float(max_tte_days)) or vol_v < 1000.0:
            continue
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            continue
        if not yb.bids or not yb.asks or not nb.bids or not nb.asks:
            continue
        if yb.spread > 0.055 or nb.spread > 0.055:
            continue
        valid.append(dict(r))

    best: Optional[Dict[str, Any]] = None

    if mode in ("SURVIVAL_DECREASING", "CUMULATIVE_QDATE"):
        # Deduplicate identical `tte_days` (within 0.2d) by highest volume
        by_t: Dict[int, Dict[str, Any]] = {}
        for r in valid:
            tk_d = int(round(sf(r["tte_days"]) * 4.0))
            if tk_d not in by_t or sf(r.get("volume_usd")) > sf(by_t[tk_d].get("volume_usd")):
                by_t[tk_d] = r
        ordered = sorted(by_t.values(), key=lambda x: sf(x["tte_days"]))
        if len(ordered) < 3:
            return None

        is_surv = mode == "SURVIVAL_DECREASING"
        p_first = ordered[0]["yes_book"].midpoint
        p_last = ordered[-1]["yes_book"].midpoint
        if is_surv and (p_first - p_last) < 0.05:
            return None
        if (not is_surv) and (p_last - p_first) < 0.05:
            return None

        # A. Pairwise adjacent calendar dominance violations
        for i in range(len(ordered) - 1):
            r_s, r_l = ordered[i], ordered[i + 1]
            t_s, t_l = sf(r_s["tte_days"]), sf(r_l["tte_days"])
            if (t_l - t_s) < 1.0:
                continue
            ps, pl = r_s["yes_book"].midpoint, r_l["yes_book"].midpoint
            # Survival: S(t_long) <= S(t_short). Cumulative: P(t_short) <= P(t_long).
            viol = (pl - ps) if is_surv else (ps - pl)
            if viol >= 0.020:
                tgt_r = r_l if is_surv else r_s
                ref_p = ps if is_surv else pl
                cand_dom = _score_taker_or_maker_candidate(
                    track="T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV",
                    sub_engine=f"{mode}_CAL_DOM",
                    market_id=str(tgt_r["market_id"]),
                    event_id=str(event_id),
                    cluster_id=f"HAZ_SURF:{mode[:4]}:{event_id}",
                    factor_key=f"HAZ_SURF:{event_id}",
                    question=str(tgt_r.get("question") or ""),
                    p_yes_lo=max(0.01, ref_p * 0.85),
                    p_yes_hi=ref_p,
                    yes_book=tgt_r["yes_book"],
                    no_book=tgt_r["no_book"],
                    fees_enabled=tgt_r.get("fees_enabled"),
                    fee_type=tgt_r.get("fee_type"),
                    category=str(tgt_r.get("category") or "general"),
                    nav_usd=nav_usd,
                    factor_headroom_usd=factor_headroom_usd,
                    min_maker_edge=min_maker_edge,
                    min_taker_edge=min_taker_edge,
                    max_edge_sanity=max_edge_sanity,
                    quote_ttl_sec=1800.0,
                    extra_fields={"tte_days": round(sf(tgt_r["tte_days"]), 2), "surface_mode": mode},
                )
                if cand_dom is not None and (best is None or cand_dom["edge_bps"] > best["edge_bps"]):
                    best = cand_dom

        # B. Interior 3-point piecewise constant-hazard interpolation
        for i in range(1, len(ordered) - 1):
            r1, r2, r3 = ordered[i - 1], ordered[i], ordered[i + 1]
            t1, t2, t3 = sf(r1["tte_days"]), sf(r2["tte_days"]), sf(r3["tte_days"])
            if (t3 - t1) < 3.0 or t2 <= t1 + 0.5 or t3 <= t2 + 0.5:
                continue
            if r1["yes_book"].spread > 0.045 or r3["yes_book"].spread > 0.045:
                continue
            p1 = max(0.01, min(0.99, r1["yes_book"].midpoint))
            p3 = max(0.01, min(0.99, r3["yes_book"].midpoint))
            if is_surv and p1 < p3 - 0.01:
                continue
            if (not is_surv) and p3 < p1 - 0.01:
                continue
            w = (t2 - t1) / (t3 - t1)
            if not (0.12 <= w <= 0.88):
                continue
            if is_surv:
                p_exp_h = (p1 ** (1.0 - w)) * (p3 ** w)
            else:
                surv_h = ((1.0 - p1) ** (1.0 - w)) * ((1.0 - p3) ** w)
                p_exp_h = 1.0 - surv_h
            p_lin_h = (1.0 - w) * p1 + w * p3
            cand_int = _score_taker_or_maker_candidate(
                track="T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV",
                sub_engine=f"{mode}_HAZ_INTERP",
                market_id=str(r2["market_id"]),
                event_id=str(event_id),
                cluster_id=f"HAZ_SURF:{mode[:4]}:{event_id}",
                factor_key=f"HAZ_SURF:{event_id}",
                question=str(r2.get("question") or ""),
                p_yes_lo=min(p_exp_h, p_lin_h),
                p_yes_hi=max(p_exp_h, p_lin_h),
                yes_book=r2["yes_book"],
                no_book=r2["no_book"],
                fees_enabled=r2.get("fees_enabled"),
                fee_type=r2.get("fee_type"),
                category=str(r2.get("category") or "general"),
                nav_usd=nav_usd,
                factor_headroom_usd=factor_headroom_usd,
                min_maker_edge=min_maker_edge,
                min_taker_edge=min_taker_edge,
                max_edge_sanity=max_edge_sanity,
                quote_ttl_sec=1800.0,
                extra_fields={"tte_days": round(t2, 2), "surface_mode": mode},
            )
            if cand_int is not None and (best is None or cand_int["edge_bps"] > best["edge_bps"]):
                best = cand_int
        return best

    # Mode 3: Spot-Free `FDV_STRIKE_PROBIT` (`P(FDV > K)` decreasing in `ln K`)
    by_k: Dict[float, Dict[str, Any]] = {}
    for r in valid:
        k_v = sf(r.get("strike_usd"), 0.0)
        y_m = r["yes_book"].midpoint
        if k_v <= 0.0 or not (0.03 <= y_m <= 0.97):
            continue
        rk = round(k_v, 2)
        if rk not in by_k or sf(r.get("volume_usd")) > sf(by_k[rk].get("volume_usd")):
            by_k[rk] = r
    ord_k = sorted(by_k.values(), key=lambda x: sf(x["strike_usd"]))
    if len(ord_k) < 3:
        return None
    if (ord_k[0]["yes_book"].midpoint - ord_k[-1]["yes_book"].midpoint) < 0.08:
        return None

    # A. Adjacent-strike monotonicity dominance (`P(FDV > K_hi) <= P(FDV > K_lo)`)
    for i in range(len(ord_k) - 1):
        r_lo, r_hi = ord_k[i], ord_k[i + 1]
        p_lo_m, p_hi_m = r_lo["yes_book"].midpoint, r_hi["yes_book"].midpoint
        if (p_hi_m - p_lo_m) >= 0.020:
            cand_m_dom = _score_taker_or_maker_candidate(
                track="T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV",
                sub_engine="FDV_STRIKE_DOM",
                market_id=str(r_hi["market_id"]),
                event_id=str(event_id),
                cluster_id=f"FDV_SURF:{event_id}",
                factor_key=f"FDV_SURF:{event_id}",
                question=str(r_hi.get("question") or ""),
                p_yes_lo=max(0.01, p_lo_m * 0.85),
                p_yes_hi=p_lo_m,
                yes_book=r_hi["yes_book"],
                no_book=r_hi["no_book"],
                fees_enabled=r_hi.get("fees_enabled"),
                fee_type=r_hi.get("fee_type"),
                category="crypto",
                nav_usd=nav_usd,
                factor_headroom_usd=factor_headroom_usd,
                min_maker_edge=max(0.025, min_maker_edge),
                min_taker_edge=max(0.036, min_taker_edge),
                max_edge_sanity=max_edge_sanity,
                quote_ttl_sec=1200.0,
                extra_fields={
                    "tte_days": round(sf(r_hi["tte_days"]), 2),
                    "strike_usd": round(sf(r_hi["strike_usd"]), 2),
                    "surface_mode": mode,
                },
            )
            if cand_m_dom is not None and (best is None or cand_m_dom["edge_bps"] > best["edge_bps"]):
                best = cand_m_dom

    # B. Interior-only Leave-One-Strike-Out log-probit interpolation (never extrapolates tail endpoints!)
    for idx_hold in range(1, len(ord_k) - 1):
        r_tgt = ord_k[idx_hold]
        pts_k = [
            (math.log(sf(r_o["strike_usd"])), norm_ppf(r_o["yes_book"].midpoint))
            for j, r_o in enumerate(ord_k)
            if j != idx_hold
        ]
        if len(pts_k) < 2:
            continue
        nf = float(len(pts_k))
        mx = sum(x for x, _ in pts_k) / nf
        mz = sum(z for _, z in pts_k) / nf
        sxx = sum((x - mx) ** 2 for x, _ in pts_k)
        if sxx <= 1e-8:
            continue
        b_sl = sum((x - mx) * (z - mz) for x, z in pts_k) / sxx
        if b_sl >= -0.05:
            continue
        a_sl = mz - b_sl * mx
        rmse_z = math.sqrt(sum(((a_sl + b_sl * x) - z) ** 2 for x, z in pts_k) / nf) if len(pts_k) >= 3 else 0.04
        if rmse_z > 0.14:
            continue
        lnk_t = math.log(sf(r_tgt["strike_usd"]))
        z_pred = a_sl + b_sl * lnk_t
        p_lo_f = norm_cdf(z_pred - max(0.04, 0.5 * rmse_z))
        p_hi_f = norm_cdf(z_pred + max(0.04, 0.5 * rmse_z))
        # Clamp strictly within adjacent neighbors' monotone interval on interior strikes
        if 0 < idx_hold < len(ord_k) - 1:
            p_prev = ord_k[idx_hold - 1]["yes_book"].midpoint
            p_next = ord_k[idx_hold + 1]["yes_book"].midpoint
            if p_prev >= p_next:
                p_lo_f = max(p_next, min(p_prev, p_lo_f))
                p_hi_f = max(p_next, min(p_prev, p_hi_f))
        cand_fdv = _score_taker_or_maker_candidate(
            track="T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV",
            sub_engine="FDV_LOG_PROBIT_LOBO",
            market_id=str(r_tgt["market_id"]),
            event_id=str(event_id),
            cluster_id=f"FDV_SURF:{event_id}",
            factor_key=f"FDV_SURF:{event_id}",
            question=str(r_tgt.get("question") or ""),
            p_yes_lo=p_lo_f,
            p_yes_hi=p_hi_f,
            yes_book=r_tgt["yes_book"],
            no_book=r_tgt["no_book"],
            fees_enabled=r_tgt.get("fees_enabled"),
            fee_type=r_tgt.get("fee_type"),
            category="crypto",
            nav_usd=nav_usd,
            factor_headroom_usd=factor_headroom_usd,
            min_maker_edge=max(0.025, min_maker_edge),
            min_taker_edge=max(0.036, min_taker_edge),
            max_edge_sanity=max_edge_sanity,
            quote_ttl_sec=1200.0,
            extra_fields={
                "tte_days": round(sf(r_tgt["tte_days"]), 2),
                "strike_usd": round(sf(r_tgt["strike_usd"]), 2),
                "spline_rmse_z": round(rmse_z, 5),
                "surface_mode": mode,
            },
        )
        if cand_fdv is not None and (best is None or cand_fdv["edge_bps"] > best["edge_bps"]):
            best = cand_fdv
    return best


_UPDOWN_ASSET_MAP: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("BTC", ("bitcoin", "btc")),
    ("ETH", ("ethereum", "eth")),
    ("SOL", ("solana", "sol")),
    ("XRP", ("xrp", "ripple")),
)


def parse_crypto_updown_asset(title_or_question: str) -> Optional[str]:
    """Extracts canonical crypto ticker (`BTC`, `ETH`, `SOL`, `XRP`) from an `'Up or Down'` contract."""
    tl = str(title_or_question or "").lower()
    if "up or down" not in tl:
        return None
    for code, toks in _UPDOWN_ASSET_MAP:
        if any(re.search(rf"\b{re.escape(tk)}\b", tl) for tk in toks):
            return code
    return None


def evaluate_t7e_crypto_updown_intraday_drift(
    *,
    asset: str,
    event_id: str,
    market_id: str,
    question: str,
    outcomes: Sequence[str],
    window_start_ts: float,
    window_end_ts: float,
    now_ts: float,
    open_bar_low: float,
    open_bar_high: float,
    spot: float,
    iv_annual: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    is_weekend_utc: bool = False,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.028,
    min_taker_edge: float = 0.040,
    max_edge_sanity: float = 0.20,
) -> Optional[Dict[str, Any]]:
    """
    `T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV` (Sub-engine A: `UPDOWN_INTRADAY_DRIFT`):
    Prices `1h` / `4h` / `24h` (`duration >= 3500s`, strictly blocking `< 50m` `5m`/`15m` sub-hourly!)
    in-progress Crypto `"Up or Down"` contracts (`outcomes == ["Up", "Down"]`) once `elapsed >= 120s`
    and `remaining >= 900s`:
      - Brackets Chainlink's 60s opening TWAP inside `[open_bar_low * 0.9995, open_bar_high * 1.0005]`
        from the exact historical `1m` OHLC bar at `window_start_ts`.
      - Requires `|ln(spot / open_mid)| >= 0.0035` (`>= 35 bps` realized drift, swamping `< 5 bps` basis).
      - Evaluates exact BS digital `P(S_T >= S_open)` across all 4 corners of `(S_open_band x [0.85*iv, 1.18*iv])`.
    """
    asset_u = str(asset or "").strip().upper()
    ft_low = str(fee_type or "").strip().lower()
    if asset_u not in ("BTC", "ETH", "SOL", "XRP"):
        return None
    if ft_low in ("crypto_btc_5m_15m_fees", "crypto_15_min"):
        return None
    if str(uma_status or "").strip().lower() == "disputed":
        return None
    if len(outcomes) != 2 or str(outcomes[0]).strip().lower() != "up" or str(outcomes[1]).strip().lower() != "down":
        return None
    dur_s = float(window_end_ts) - float(window_start_ts)
    elap_s = float(now_ts) - float(window_start_ts)
    rem_s = float(window_end_ts) - float(now_ts)
    if dur_s < 3500.0 or dur_s > 90000.0 or elap_s < 120.0 or rem_s < 900.0:
        return None
    if float(volume_usd) < 400.0:
        return None
    if open_bar_low <= 0.0 or open_bar_high < open_bar_low or spot <= 0.0 or iv_annual <= 0.05:
        return None
    if (open_bar_high - open_bar_low) / open_bar_low > 0.015:
        return None
    open_mid = 0.5 * (float(open_bar_low) + float(open_bar_high))
    if abs(math.log(float(spot) / open_mid)) < 0.0035:
        return None

    tau_yr = rem_s / (365.0 * 86400.0)
    iv_base = float(iv_annual) * (0.88 if is_weekend_utc else 1.0)
    s_refs = (float(open_bar_low) * 0.9995, float(open_bar_high) * 1.0005)
    ivs = (max(0.12, iv_base * 0.85), min(3.0, iv_base * 1.18))
    preds: List[float] = []
    for s_r in s_refs:
        for sig in ivs:
            sig_rt = sig * math.sqrt(tau_yr)
            d2 = (math.log(float(spot) / s_r) - 0.5 * sig * sig * tau_yr) / max(1e-9, sig_rt)
            preds.append(norm_cdf(d2))

    w_tag = datetime.fromtimestamp(float(window_end_ts), tz=timezone.utc).strftime("%Y-%m-%dT%H")
    return _score_taker_or_maker_candidate(
        track="T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV",
        sub_engine="UPDOWN_INTRADAY_BS_DRIFT",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"UPDN:{asset_u}:{w_tag}",
        factor_key=f"CRYPTO_UPDN:{asset_u}",
        question=question,
        p_yes_lo=min(preds),
        p_yes_hi=max(preds),
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type or "crypto_fees_v2",
        category="crypto",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=min_taker_edge,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=300.0,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=0.022,
        allow_taker=True,
        max_spread=0.05,
        extra_fields={
            "asset": asset_u,
            "direction": "UP",
            "spot": round(float(spot), 4),
            "open_ref_mid": round(open_mid, 4),
            "tte_days": round(rem_s / 86400.0, 4),
        },
    )


def evaluate_t7e_crypto_price_partition_rv(
    *,
    asset: str,
    event_id: str,
    date_tag: str,
    tte_hours: float,
    neg_risk: bool,
    neg_risk_augmented: bool,
    spot: float,
    iv_annual: float,
    brackets: Sequence[Mapping[str, Any]],  # [{"market_id","question","lo","hi","is_lower_tail","is_upper_tail","yes_book","no_book","volume_usd","fees_enabled","fee_type","uma_status"}]
    is_weekend_utc: bool = False,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.026,
    min_taker_edge: float = 0.038,
    max_edge_sanity: float = 0.18,
    max_rmse_z: float = 0.13,
) -> Optional[Dict[str, Any]]:
    """
    `T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV` (Sub-engine B: `CRYPTO_PRICE_PARTITION_LOBO`):
    Prices daily/weekly closed `negRisk` Crypto Price Range Slates (`"Bitcoin price on December 7?"`, `5 <= N <= 18`)
    via **Double-Confirmed Consensus** between:
      1. Internal Leave-One-Bracket-Out (LOBO) Log-Strike Probit CDF (`Phi^-1(F(K)) = a + b * ln(K)`).
      2. External Deribit Implied Vol range band across `[0.90 * iv_eff, 1.10 * iv_eff]`.
    """
    asset_u = str(asset or "").strip().upper()
    if not neg_risk or neg_risk_augmented or not asset_u:
        return None
    if not (2.0 <= float(tte_hours) <= 168.0) or spot <= 0.0 or iv_annual <= 0.05:
        return None
    n_b = len(brackets)
    if not (5 <= n_b <= 18):
        return None

    rows: List[Dict[str, Any]] = []
    for br in brackets:
        mid_b = str(br.get("market_id") or "")
        if not mid_b or mid_b in FROZEN_KMIA_MARKET_IDS:
            return None
        if str(br.get("uma_status") or "").strip().lower() == "disputed":
            return None
        yb, nb = br.get("yes_book"), br.get("no_book")
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            return None
        if not yb.bids or not yb.asks or not nb.bids or not nb.asks:
            return None
        if yb.spread > 0.06 or nb.spread > 0.06:
            return None
        is_lt = bool(br.get("is_lower_tail"))
        is_ut = bool(br.get("is_upper_tail"))
        lo_v = sf(br.get("lo"), 0.0)
        hi_v = sf(br.get("hi"), 0.0)
        if not is_lt and lo_v <= 0.0:
            return None
        if not is_ut and hi_v <= 0.0:
            return None
        sort_k = (0.0, hi_v) if is_lt else ((lo_v, 1e12) if is_ut else (lo_v, hi_v))
        rows.append({
            "raw": br,
            "market_id": mid_b,
            "lo": lo_v,
            "hi": hi_v,
            "is_lt": is_lt,
            "is_ut": is_ut,
            "sort_k": sort_k,
            "yes_mid": yb.midpoint,
            "volume_usd": sf(br.get("volume_usd"), 0.0),
        })

    rows.sort(key=lambda x: x["sort_k"])
    if not rows[0]["is_lt"] or not rows[-1]["is_ut"]:
        return None
    if any(r["is_lt"] or r["is_ut"] for r in rows[1:-1]):
        return None

    ln_cutoffs: List[float] = []
    raw_cutoffs: List[float] = []
    for k in range(n_b - 1):
        hi_k = rows[k]["hi"]
        lo_next = rows[k + 1]["lo"]
        if hi_k <= 0.0 or lo_next <= 0.0 or abs(lo_next - hi_k) / hi_k > 0.02:
            return None
        c_k = 0.5 * (hi_k + lo_next)
        raw_cutoffs.append(c_k)
        ln_cutoffs.append(math.log(c_k))

    sum_mid = sum(r["yes_mid"] for r in rows)
    if not (0.93 <= sum_mid <= 1.09):
        return None
    q_norm = [r["yes_mid"] / sum_mid for r in rows]
    cum_p: List[float] = []
    acc_q = 0.0
    for k in range(n_b - 1):
        acc_q += q_norm[k]
        cum_p.append(acc_q)

    base_fit = fit_lobo_probit_cdf_spline(ln_cutoffs, cum_p, exclude_idx=None)
    if base_fit is None or base_fit[2] > float(max_rmse_z):
        return None

    tte_d = float(tte_hours) / 24.0
    iv_eff = float(iv_annual) * (0.88 if is_weekend_utc else 1.0)
    best: Optional[Dict[str, Any]] = None

    for i, r_i in enumerate(rows):
        if r_i["volume_usd"] < 300.0:
            continue
        hold_idx = min(i, n_b - 2)
        lobo = fit_lobo_probit_cdf_spline(ln_cutoffs, cum_p, exclude_idx=hold_idx)
        if lobo is None or lobo[2] > float(max_rmse_z):
            continue
        a_fit, b_fit, rmse_fit = lobo
        cdf_hi_sp = 1.0 if i == (n_b - 1) else norm_cdf(a_fit + b_fit * ln_cutoffs[i])
        cdf_lo_sp = 0.0 if i == 0 else norm_cdf(a_fit + b_fit * ln_cutoffs[i - 1])
        p_sp = max(0.003, min(0.995, cdf_hi_sp - cdf_lo_sp))

        db_vals: List[float] = []
        for mult in (0.90, 1.10):
            iv_m = max(0.12, iv_eff * mult)
            p_ab_lo = 1.0 if i == 0 else lognormal_barrier_hit_prob(
                spot=spot, strike=raw_cutoffs[i - 1], iv_annual=iv_m, tte_days=tte_d,
                direction="UP", is_expiry_digital=True, vol_safety_mult=1.0,
            )
            p_ab_hi = 0.0 if i == (n_b - 1) else lognormal_barrier_hit_prob(
                spot=spot, strike=raw_cutoffs[i], iv_annual=iv_m, tte_days=tte_d,
                direction="UP", is_expiry_digital=True, vol_safety_mult=1.0,
            )
            db_vals.append(max(0.002, min(0.995, p_ab_lo - p_ab_hi)))

        p_lo_cons = min(p_sp, min(db_vals))
        p_hi_cons = max(p_sp, max(db_vals))
        dir_lbl = "DOWN" if r_i["is_lt"] else ("UP" if r_i["is_ut"] else "RANGE")
        br_raw = r_i["raw"]
        cand = _score_taker_or_maker_candidate(
            track="T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV",
            sub_engine="CRYPTO_PARTITION_LOBO_DERIBIT",
            market_id=r_i["market_id"],
            event_id=str(event_id),
            cluster_id=f"CPART:{asset_u}:{date_tag}",
            factor_key=f"CRYPTO_IV:{asset_u}",
            question=str(br_raw.get("question") or ""),
            p_yes_lo=p_lo_cons,
            p_yes_hi=p_hi_cons,
            yes_book=br_raw["yes_book"],
            no_book=br_raw["no_book"],
            fees_enabled=br_raw.get("fees_enabled"),
            fee_type=br_raw.get("fee_type") or "crypto_fees_v2",
            category="crypto",
            nav_usd=nav_usd,
            factor_headroom_usd=factor_headroom_usd,
            min_maker_edge=min_maker_edge,
            min_taker_edge=min_taker_edge,
            max_edge_sanity=max_edge_sanity,
            quote_ttl_sec=900.0,
            max_single_clip_pct=0.030,
            extra_fields={
                "asset": asset_u,
                "direction": dir_lbl,
                "tte_days": round(tte_d, 3),
                "spline_rmse_z": round(rmse_fit, 5),
                "p_spline": round(p_sp, 5),
            },
        )
        if cand is not None and (best is None or cand["edge_bps"] > best["edge_bps"]):
            best = cand
    return best


def invert_polymarket_implied_vol(
    *,
    spot: float,
    strike: float,
    tte_days: float,
    p_yes_mid: float,
    direction: str,
    is_expiry_digital: bool,
) -> Optional[float]:
    """Inverts `lognormal_barrier_hit_prob` via bisection on `iv in [0.10, 3.00]` for OTM/belly rungs."""
    if spot <= 0.0 or strike <= 0.0 or tte_days <= 0.05 or not (0.05 <= float(p_yes_mid) <= 0.92):
        return None
    dir_u = str(direction or "UP").strip().upper()
    if is_expiry_digital:
        # Must be OTM so P_yes increases strictly with sigma!
        if dir_u == "UP" and strike <= spot * 1.005:
            return None
        if dir_u == "DOWN" and strike >= spot * 0.995:
            return None
        if p_yes_mid >= 0.47:
            return None
    else:
        if dir_u == "UP" and strike <= spot * 1.010:
            return None
        if dir_u == "DOWN" and strike >= spot * 0.990:
            return None

    p_lo = lognormal_barrier_hit_prob(
        spot=spot, strike=strike, iv_annual=0.10, tte_days=tte_days,
        direction=dir_u, is_expiry_digital=is_expiry_digital, vol_safety_mult=1.0,
    )
    p_hi = lognormal_barrier_hit_prob(
        spot=spot, strike=strike, iv_annual=3.00, tte_days=tte_days,
        direction=dir_u, is_expiry_digital=is_expiry_digital, vol_safety_mult=1.0,
    )
    if not (p_lo <= float(p_yes_mid) <= p_hi):
        return None
    lo, hi = 0.10, 3.00
    for _ in range(32):
        mid = 0.5 * (lo + hi)
        pv = lognormal_barrier_hit_prob(
            spot=spot, strike=strike, iv_annual=mid, tte_days=tte_days,
            direction=dir_u, is_expiry_digital=is_expiry_digital, vol_safety_mult=1.0,
        )
        if pv < float(p_yes_mid):
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi), 5)


def compute_btc_polymarket_vol_ratio(
    btc_rungs: Sequence[Mapping[str, Any]],
    *,
    btc_spot: float,
    btc_iv_deribit: float,
) -> Optional[Tuple[float, int, float]]:
    """
    Calibrates live `m_BTC(T) = median(iv_PM_BTC / iv_Deribit_BTC)` across `>= 2` tight OTM `BTC`
    rungs at a synchronized expiry horizon, returning `(median_ratio, n_rungs, spread_iqr)`.
    """
    if btc_spot <= 0.0 or btc_iv_deribit <= 0.08:
        return None
    ratios: List[float] = []
    for r in btc_rungs:
        yb = r.get("yes_book")
        if not isinstance(yb, L2BookSnapshot) or not yb.bids or not yb.asks or yb.spread > 0.035:
            continue
        if sf(r.get("volume_usd"), 0.0) < 2500.0:
            continue
        iv_pm = invert_polymarket_implied_vol(
            spot=btc_spot,
            strike=sf(r.get("strike"), 0.0),
            tte_days=sf(r.get("tte_days"), 0.0),
            p_yes_mid=yb.midpoint,
            direction=str(r.get("direction") or "UP"),
            is_expiry_digital=bool(r.get("is_expiry_digital", True)),
        )
        if iv_pm is None:
            continue
        iv_ref = sf(r.get("iv_deribit"), btc_iv_deribit)
        if iv_ref <= 0.08:
            continue
        rat = iv_pm / iv_ref
        if 0.55 <= rat <= 1.65:
            ratios.append(rat)
    if len(ratios) < 2:
        return None
    ratios.sort()
    n = len(ratios)
    med = ratios[n // 2] if (n % 2 == 1) else (0.5 * (ratios[n // 2 - 1] + ratios[n // 2]))
    iqr = ratios[-1] - ratios[0] if n <= 3 else (ratios[(3 * n) // 4] - ratios[n // 4])
    if iqr > 0.22:
        return None
    return round(max(0.65, min(1.45, med)), 4), n, round(iqr, 4)


def evaluate_t7f_cross_asset_btc_calibrated_surface_rv(
    *,
    asset: str,
    date_tag: str,
    event_id: str,
    market_id: str,
    question: str,
    spot: float,
    strike: float,
    direction: str,
    is_expiry_digital: bool,
    iv_asset_deribit: float,
    btc_vol_ratio: float,
    n_btc_anchors: int,
    tte_days: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.025,
    min_taker_edge: float = 0.036,
    max_edge_sanity: float = 0.20,
) -> Optional[Dict[str, Any]]:
    """
    `T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV` — Synchronized-Expiry `BTC`-Regime-Calibrated
    Cross-Asset Crypto Implied-Vol Lead-Lag RV (`ETH`, `SOL`, `XRP`, `HYPE`, `AVAX`, `DOGE`, `BNB`):
      - Anchors non-BTC strikes (`0.20d <= TTE <= 14.0d`) to live institutional Deribit/Binance IV
        scaled by Polymarket's LIVE synchronized `BTC` vol-regime ratio `m_BTC(date_tag)` (`n >= 2` tight BTC rungs).
      - Requires BOTH raw Deribit IV AND `BTC`-calibrated IV band `[0.92 * m_BTC, 1.08 * m_BTC]` to agree
        on trade direction so cross-asset alt/ETH repricing lag is captured without fighting raw Deribit IV!
    """
    asset_u = str(asset or "").strip().upper()
    dir_u = str(direction or "UP").strip().upper()
    if asset_u in ("", "BTC") or dir_u not in ("UP", "DOWN"):
        return None
    if str(uma_status or "").strip().lower() == "disputed":
        return None
    if int(n_btc_anchors) < 2 or not (0.65 <= float(btc_vol_ratio) <= 1.45):
        return None
    if spot <= 0.0 or strike <= 0.0 or iv_asset_deribit <= 0.08:
        return None
    if not (0.20 <= float(tte_days) <= 14.0) or float(volume_usd) < 1000.0:
        return None
    if not is_expiry_digital:
        if dir_u == "UP" and spot >= strike * 0.990:
            return None
        if dir_u == "DOWN" and spot <= strike * 1.010:
            return None

    iv_cal = float(iv_asset_deribit) * float(btc_vol_ratio)
    p_raw = lognormal_barrier_hit_prob(
        spot=spot, strike=strike, iv_annual=float(iv_asset_deribit), tte_days=tte_days,
        direction=dir_u, is_expiry_digital=is_expiry_digital, vol_safety_mult=1.0,
    )
    p_cal_lo = lognormal_barrier_hit_prob(
        spot=spot, strike=strike, iv_annual=iv_cal * 0.92, tte_days=tte_days,
        direction=dir_u, is_expiry_digital=is_expiry_digital, vol_safety_mult=1.0,
    )
    p_cal_hi = lognormal_barrier_hit_prob(
        spot=spot, strike=strike, iv_annual=iv_cal * 1.08, tte_days=tte_days,
        direction=dir_u, is_expiry_digital=is_expiry_digital, vol_safety_mult=1.0,
    )
    # Also require raw Deribit IV (with 1c buffer) not to oppose the calibrated signal!
    p_lo_cons = min(p_cal_lo, p_cal_hi, p_raw + 0.012)
    p_hi_cons = max(p_cal_lo, p_cal_hi, p_raw - 0.012)

    return _score_taker_or_maker_candidate(
        track="T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV",
        sub_engine="BTC_REGIME_CROSS_CRYPTO",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"XCRYPTO:{asset_u}:{date_tag}",
        factor_key=f"CRYPTO_IV:{asset_u}",
        question=question,
        p_yes_lo=p_lo_cons,
        p_yes_hi=p_hi_cons,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type or "crypto_fees_v2",
        category="crypto",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=min_taker_edge,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=900.0,
        max_single_clip_pct=0.035,
        extra_fields={
            "asset": asset_u,
            "direction": dir_u,
            "strike": round(float(strike), 4),
            "spot": round(float(spot), 4),
            "btc_vol_ratio": round(float(btc_vol_ratio), 4),
            "n_btc_anchors": int(n_btc_anchors),
            "is_expiry_digital": bool(is_expiry_digital),
            "tte_days": round(float(tte_days), 3),
        },
    )


# ---------------------------------------------------------------------------
# Cross-Engine Flow-Toxicity Veto Diagnostic
# ---------------------------------------------------------------------------

def evaluate_flow_toxicity_veto_flag(
    *,
    side: str,
    obi: float,
    recent_price_delta_5m: float,
) -> Tuple[bool, str]:
    """
    Flags when an entry opposes strong aggressive order-book pressure / recent informed sweep:
      - Buying YES into heavy sell OBI (`<= -0.55`) AND crashing price (`<= -0.04` in 5m)
      - Buying NO into heavy buy OBI (`<= -0.55` on NO book, i.e., YES sweeping up)
    Logged strictly as a diagnostic counterfactual (`veto_flagged: bool`) so shadow grading
    measures exact drawdown reduction with vs without flow veto!
    """
    if obi <= -0.55 and recent_price_delta_5m <= -0.04:
        return True, f"TOXIC_ADVERSE_SWEEP(obi={obi:.2f},dp5m={recent_price_delta_5m:+.3f})"
    return False, "CLEAN"


# ---------------------------------------------------------------------------
# Deterministic Bootstrap CI95, Brier Skill Score (BSS) & Graduation Grader
# ---------------------------------------------------------------------------

def bootstrap_cluster_ci95_lo(
    cluster_pnls: Sequence[float],
    *,
    n_boot: int = 1000,
    seed: int = 20261129,
) -> float:
    vals = [float(x) for x in cluster_pnls if math.isfinite(float(x))]
    n = len(vals)
    if n < 2:
        return -999999.0 if n == 0 else min(0.0, vals[0])
    rng = random.Random(seed)
    means: List[float] = []
    for _ in range(n_boot):
        s = 0.0
        for _ in range(n):
            s += vals[rng.randrange(n)]
        means.append(s / n)
    means.sort()
    idx = max(0, int(0.025 * len(means)))
    return round(means[idx], 5)


def compute_brier_skill_score(preds: Sequence[Tuple[float, float, float]]) -> float:
    """
    `preds`: sequence of `(p_model, p_market_entry, outcome_0_or_1)`.
    `BSS = 1 - BS_model / BS_market`. Positive means strictly better calibrated than market.
    """
    if not preds:
        return 0.0
    bs_m = sum((p - y) ** 2 for p, _, y in preds) / len(preds)
    bs_ref = sum((pm - y) ** 2 for _, pm, y in preds) / len(preds)
    if bs_ref <= 1e-9:
        return 0.0
    return round(1.0 - (bs_m / bs_ref), 4)


def grade_barbell_track(
    track_id: str,
    closed_records: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """
    Grades a single Wave B shadow track strictly on settled/closed trades aggregated by
    independent `cluster_id`:
      - Requires `N >= 50` independent clusters (`15` for pure-R0 `S4A`, `100` fills for `S1`).
      - Requires `realized_pnl_usd > 0`, `pnl_15x_stress_usd > 0`, `bootstrap CI95_lo > 0`,
        and `BSS >= 0.05` (for probabilistic R2 tracks).
    """
    is_r0 = track_id == "S4A_DISPUTED_COMPLETE_SET_MERGE" or str(track_id).startswith("R0_")
    is_mm = track_id in ("S1_INPLAY_DELAY_MM", "S2_NEGRISK_PRESPLIT_YES", "S3_IPO_ANCHORED_FIRST_PRICER")
    req_n = S4A_GRAD_MIN_EVENTS if is_r0 else (S1_GRAD_MIN_FILLS if track_id == "S1_INPLAY_DELAY_MM" else DEFAULT_GRAD_MIN_CLUSTERS)

    by_cluster: Dict[str, float] = {}
    by_cluster_15x: Dict[str, float] = {}
    veto_clean_pnl = 0.0
    veto_flagged_pnl = 0.0
    veto_flagged_n = 0
    wins, losses = 0, 0
    brier_rows: List[Tuple[float, float, float]] = []

    for rec in closed_records:
        cid = str(rec.get("cluster_id") or rec.get("market_id") or "")
        pnl = sf(rec.get("realized_pnl_usd"))
        pnl_15x = sf(rec.get("realized_pnl_15x_usd"), pnl)
        by_cluster[cid] = by_cluster.get(cid, 0.0) + pnl
        by_cluster_15x[cid] = by_cluster_15x.get(cid, 0.0) + pnl_15x
        if pnl > 1e-9:
            wins += 1
        elif pnl < -1e-9:
            losses += 1
        if rec.get("veto_flagged"):
            veto_flagged_n += 1
            veto_flagged_pnl += pnl
        else:
            veto_clean_pnl += pnl
        if rec.get("outcome") in (0, 1, 0.0, 1.0) and rec.get("p_model") is not None and rec.get("entry_px") is not None:
            brier_rows.append((sf(rec["p_model"]), sf(rec["entry_px"]), sf(rec["outcome"])))

    n_trades = len(closed_records)
    n_clusters = len(by_cluster)
    tot_pnl = round(sum(by_cluster.values()), 4)
    tot_pnl_15x = round(sum(by_cluster_15x.values()), 4)
    ci95_lo = bootstrap_cluster_ci95_lo(list(by_cluster.values())) if n_clusters >= 2 else -999.0
    bss = compute_brier_skill_score(brier_rows) if brier_rows else 0.0
    wr = round(100.0 * wins / max(1, wins + losses), 1)

    checks = {
        "min_sample_met": (n_trades >= req_n) if track_id == "S1_INPLAY_DELAY_MM" else (n_clusters >= req_n),
        "pnl_positive": tot_pnl > 0.0,
        "stress_15x_positive": tot_pnl_15x > 0.0,
        "ci95_lo_positive": (True if is_r0 else (ci95_lo > 0.0)),
        "bss_ok": True if (is_r0 or is_mm) else (bss >= GRAD_MIN_BSS),
    }
    if is_r0:
        checks["zero_losses_ok"] = losses == 0
    if not checks["min_sample_met"]:
        verdict = "COLLECTING"
    elif all(checks.values()):
        verdict = "READY_FOR_OWNER_REVIEW"
    else:
        verdict = "FAIL_KEEP_SHADOW"

    return {
        "track": track_id,
        "n_trades": n_trades,
        "n_clusters": n_clusters,
        "required_sample": req_n,
        "wins": wins,
        "losses": losses,
        "win_rate_pct": wr,
        "realized_pnl_usd": tot_pnl,
        "stress_15x_pnl_usd": tot_pnl_15x,
        "ci95_lo_cluster_usd": ci95_lo,
        "bss": bss,
        "veto_clean_pnl_usd": round(veto_clean_pnl, 4),
        "veto_flagged_n": veto_flagged_n,
        "veto_flagged_pnl_usd": round(veto_flagged_pnl, 4),
        "checks": checks,
        "verdict": verdict,
    }


# ---------------------------------------------------------------------------
# PCL-091 Wave-7 Uncorrelated Shadow Strategies (`T8A`, `T8B`, `T8C`, `T8D`)
# ---------------------------------------------------------------------------

def deaccent_ascii_text(text: str) -> str:
    """Normalizes accented Latin characters (`Atlético` -> `Atletico`, `Plzeň` -> `Plzen`, `Bodø` -> `Bodo`)."""
    s = str(text or "")
    if not s:
        return ""
    s = s.replace("ø", "o").replace("Ø", "O").replace("ł", "l").replace("Ł", "L").replace("ß", "ss").replace("æ", "ae").replace("Æ", "AE")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")


def tennis_player_name_matches(name_a: str, name_b: str) -> bool:
    """
    Fail-closed singles tennis player name matcher requiring exact normalized surname
    AND compatible first name/initial (prevents Challenger surname homonym mismatches).
    Applies NFKD ASCII de-accenting so `Menšík`/`Mensik` and `Báez`/`Baez` match cleanly.
    Rejects doubles (`/`).
    """
    sa, sb = deaccent_ascii_text(str(name_a or "").strip()), deaccent_ascii_text(str(name_b or "").strip())
    if not sa or not sb or "/" in sa or "/" in sb:
        return False
    ta = [t for t in re.sub(r"[^a-z0-9\s]+", " ", sa.lower()).split() if t and t not in ("jr", "sr", "ii", "iii")]
    tb = [t for t in re.sub(r"[^a-z0-9\s]+", " ", sb.lower()).split() if t and t not in ("jr", "sr", "ii", "iii")]
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    if len(ta[-1]) < 2 or ta[-1] != tb[-1]:
        return False
    if len(ta) == 1 or len(tb) == 1:
        # Require first name/initial on BOTH sides for cross-venue Kalshi matching!
        return False
    fa, fb = ta[0], tb[0]
    if fa[0] != fb[0]:
        return False
    if len(fa) == 1 or len(fb) == 1:
        return True
    return fa == fb or fa.startswith(fb) or fb.startswith(fa)


def devig_kalshi_three_way_soccer(
    *,
    home_bid: float,
    home_ask: float,
    draw_bid: float,
    draw_ask: float,
    away_bid: float,
    away_ask: float,
    max_leg_spread: float = 0.055,
) -> Optional[Dict[str, float]]:
    """
    Multiplicatively de-vigs a 3-way Kalshi soccer ML book (`Home`, `Draw`, `Away`).
    Requires all 3 legs valid (`0.02 <= bid < ask <= 0.96`), each spread `<= max_leg_spread`,
    and total midpoint sum in `[0.94, 1.08]`. Returns de-vigged probs and per-leg uncertainty half-widths.
    """
    legs = (
        (sf(home_bid, -1.0), sf(home_ask, -1.0)),
        (sf(draw_bid, -1.0), sf(draw_ask, -1.0)),
        (sf(away_bid, -1.0), sf(away_ask, -1.0)),
    )
    mids: List[float] = []
    sps: List[float] = []
    for b, a in legs:
        if not (0.02 <= b < a <= 0.96) or (a - b) > float(max_leg_spread) + 1e-9:
            return None
        mids.append(0.5 * (b + a))
        sps.append(a - b)
    s_mid = sum(mids)
    if not (0.94 <= s_mid <= 1.08):
        return None
    p_h, p_d, p_a = mids[0] / s_mid, mids[1] / s_mid, mids[2] / s_mid
    vig_abs = abs(s_mid - 1.0)
    hw_h = max(0.005, 0.25 * sps[0] + 0.15 * vig_abs)
    hw_d = max(0.005, 0.25 * sps[1] + 0.15 * vig_abs)
    hw_a = max(0.005, 0.25 * sps[2] + 0.15 * vig_abs)
    return {
        "p_home": round(p_h, 5),
        "p_draw": round(p_d, 5),
        "p_away": round(p_a, 5),
        "hw_home": round(hw_h, 5),
        "hw_draw": round(hw_d, 5),
        "hw_away": round(hw_a, 5),
        "raw_mid_sum": round(s_mid, 5),
    }


def evaluate_t8a_kalshi_extended_esports_oracle(
    *,
    sub_domain: str,  # "COD_ML" | "ESPORTS_MAP" | "ESPORTS_SPREAD"
    game_code: str,
    date_tag: str,
    event_id: str,
    market_id: str,
    question: str,
    kalshi_ticker: str,
    kalshi_yes_bid: float,
    kalshi_yes_ask: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    game_start_ts: float = 0.0,
    now_ts: float = 0.0,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.025,
    max_kalshi_spread: float = 0.060,
    max_edge_sanity: float = 0.22,
) -> Optional[Dict[str, Any]]:
    """
    `T8A_KALSHI_EXTENDED_ESPORTS_ORACLE` (PCL-091) — Strict `0%`-Fee `POST_ONLY_MAKER`
    Kalshi Esports expansion beyond `T5B`'s 3 match-winner series (`KXCS2GAME`/`KXDOTA2GAME`/`KXLOLGAME`):
      1. `COD_ML`: `KXCODGAME` Call of Duty match winners.
      2. `ESPORTS_MAP`: `KXCS2MAP`, `KXDOTA2MAP` exact map-level winners (`Map 1`/`Map 2`/`Map 3`).
      3. `ESPORTS_SPREAD`: `KXCS2SPREAD` exact `-1.5`/`-2.5` map handicaps.
    """
    dom_u = str(sub_domain or "").strip().upper()
    gc_u = str(game_code or "ESPORTS").strip().upper()
    if dom_u not in ("COD_ML", "ESPORTS_MAP", "ESPORTS_SPREAD"):
        return None
    if str(uma_status or "").strip().lower() == "disputed":
        return None
    if game_start_ts > 0.0 and now_ts > 0.0 and (float(game_start_ts) - float(now_ts)) < 180.0:
        return None
    kb, ka = sf(kalshi_yes_bid, -1.0), sf(kalshi_yes_ask, -1.0)
    if not (0.04 <= kb < ka <= 0.96) or (ka - kb) > float(max_kalshi_spread) + 1e-9:
        return None
    k_mid = 0.5 * (kb + ka)
    k_sp = ka - kb
    p_lo = max(0.01, k_mid - 0.25 * k_sp)
    p_hi = min(0.99, k_mid + 0.25 * k_sp)
    return _score_taker_or_maker_candidate(
        track="T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
        sub_engine=f"KESP_{dom_u}_{gc_u}",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"KESP:{gc_u}:{date_tag}:{event_id}",
        factor_key=f"ESPORT:{gc_u}:{event_id}",
        question=question,
        p_yes_lo=p_lo,
        p_yes_hi=p_hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="sports",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=600.0,
        max_single_clip_pct=0.035,
        prob_uncertainty_se=0.020,
        allow_taker=False,
        max_spread=0.08,
        extra_fields={
            "league": gc_u,
            "sub_domain": dom_u,
            "kalshi_ticker": str(kalshi_ticker),
            "kalshi_mid": round(k_mid, 5),
            "kalshi_spread": round(k_sp, 4),
            "p_yes_fair": round(k_mid, 5),
            "volume_usd": round(float(volume_usd), 2),
            "game_start_ts": round(float(game_start_ts), 3),
        },
    )


def evaluate_t8b_kalshi_tennis_sharp_oracle(
    *,
    sub_domain: str,  # "TENNIS_ML" | "TENNIS_SET_WINNER"
    tour: str,
    date_tag: str,
    event_id: str,
    market_id: str,
    question: str,
    kalshi_ticker: str,
    kalshi_yes_bid: float,
    kalshi_yes_ask: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    game_start_ts: float = 0.0,
    now_ts: float = 0.0,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.025,
    max_kalshi_spread: float = 0.055,
    max_edge_sanity: float = 0.20,
) -> Optional[Dict[str, Any]]:
    """
    `T8B_KALSHI_TENNIS_SHARP_ORACLE` (PCL-091) — Strict `0%`-Fee `POST_ONLY_MAKER`
    Kalshi ATP / Challenger / WTA Singles Tennis read-only oracle (`100%` Polymarket execution):
      1. `TENNIS_ML`: `KXATPCHALLENGERMATCH`, `KXATPMATCH`, `KXWTAMATCH`.
      2. `TENNIS_SET_WINNER`: `KXATPCHALLENGERSETWINNER` (`Set 1` / `Set 2`).
    """
    dom_u = str(sub_domain or "").strip().upper()
    tour_u = str(tour or "ATP").strip().upper()
    if dom_u not in ("TENNIS_ML", "TENNIS_SET_WINNER"):
        return None
    if str(uma_status or "").strip().lower() == "disputed":
        return None
    if game_start_ts > 0.0 and now_ts > 0.0 and (float(game_start_ts) - float(now_ts)) < 180.0:
        return None
    kb, ka = sf(kalshi_yes_bid, -1.0), sf(kalshi_yes_ask, -1.0)
    if not (0.04 <= kb < ka <= 0.96) or (ka - kb) > float(max_kalshi_spread) + 1e-9:
        return None
    k_mid = 0.5 * (kb + ka)
    k_sp = ka - kb
    p_lo = max(0.01, k_mid - 0.25 * k_sp)
    p_hi = min(0.99, k_mid + 0.25 * k_sp)
    return _score_taker_or_maker_candidate(
        track="T8B_KALSHI_TENNIS_SHARP_ORACLE",
        sub_engine=f"KTEN_{dom_u}_{tour_u}",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"KTEN:{tour_u}:{date_tag}:{event_id}",
        factor_key=f"TENNIS:{tour_u}:{event_id}",
        question=question,
        p_yes_lo=p_lo,
        p_yes_hi=p_hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="sports",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=600.0,
        max_single_clip_pct=0.035,
        prob_uncertainty_se=0.020,
        allow_taker=False,
        max_spread=0.07,
        extra_fields={
            "league": f"TENNIS_{tour_u}",
            "sub_domain": dom_u,
            "kalshi_ticker": str(kalshi_ticker),
            "kalshi_mid": round(k_mid, 5),
            "kalshi_spread": round(k_sp, 4),
            "p_yes_fair": round(k_mid, 5),
            "volume_usd": round(float(volume_usd), 2),
            "game_start_ts": round(float(game_start_ts), 3),
        },
    )


def evaluate_t8c_kalshi_eu_soccer_oracle(
    *,
    sub_domain: str,  # "EU_SOCCER_EXT_2WAY" | "EU_SOCCER_3WAY_ML"
    league: str,
    date_tag: str,
    event_id: str,
    market_id: str,
    question: str,
    kalshi_ticker: str,
    p_yes_fair: float,
    uncertainty_half_width: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    game_start_ts: float = 0.0,
    now_ts: float = 0.0,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.025,
    max_edge_sanity: float = 0.20,
) -> Optional[Dict[str, Any]]:
    """
    `T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE` (PCL-091) — Strict 90m Regulation,
    `0%`-Fee `POST_ONLY_MAKER` Kalshi EU Soccer Oracle extending beyond `T5B`/`T7C`:
      1. `EU_SOCCER_EXT_2WAY`: `KXLIGUE1SPREAD`/`TOTAL`, `KXUELSPREAD`/`TOTAL` exact `.5`-hook lines.
      2. `EU_SOCCER_3WAY_ML`: Multiplicatively de-vigged `Home`/`Draw`/`Away` (`KXEPLGAME`,
         `KXLALIGAGAME`, `KXSERIEAGAME`, `KXBUNDESLIGAGAME`, `KXLIGUE1GAME`, `KXUCLGAME`, `KXUELGAME`).
    """
    dom_u = str(sub_domain or "").strip().upper()
    lg_u = str(league or "SOCCER").strip().upper()
    if dom_u not in ("EU_SOCCER_EXT_2WAY", "EU_SOCCER_3WAY_ML"):
        return None
    if str(uma_status or "").strip().lower() == "disputed":
        return None
    ql = str(question or "").lower()
    if any(w in ql for w in ("advance", "qualify", "next round", "lift the trophy", "extra time", "penalties", "penalty", "1st half", "2nd half", "first half", "second half")):
        return None
    if game_start_ts > 0.0 and now_ts > 0.0 and (float(game_start_ts) - float(now_ts)) < 180.0:
        return None
    pf = sf(p_yes_fair, -1.0)
    hw = sf(uncertainty_half_width, -1.0)
    if not (0.03 <= pf <= 0.97) or not (0.0 <= hw <= 0.045):
        return None
    p_lo = max(0.01, pf - hw)
    p_hi = min(0.99, pf + hw)
    return _score_taker_or_maker_candidate(
        track="T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
        sub_engine=f"KSOC_{dom_u}_{lg_u}",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"KSOC:{lg_u}:{date_tag}:{event_id}",
        factor_key=f"SOCCER:{lg_u}:{event_id}",
        question=question,
        p_yes_lo=p_lo,
        p_yes_hi=p_hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="sports",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=720.0,
        max_single_clip_pct=0.035,
        prob_uncertainty_se=0.020,
        allow_taker=False,
        max_spread=0.06,
        extra_fields={
            "league": lg_u,
            "sub_domain": dom_u,
            "kalshi_ticker": str(kalshi_ticker),
            "p_yes_fair": round(pf, 5),
            "uncertainty_hw": round(hw, 5),
            "volume_usd": round(float(volume_usd), 2),
            "game_start_ts": round(float(game_start_ts), 3),
        },
    )


def compute_tennis_tree_fair_prob(
    *,
    mode: str,  # "PRE_BO3" | "PRE_BO5" | "POST_SET1_BO3"
    market_kind: str,  # "SET1_A" | "SET2_W" | "HC_A_M15" | "HC_A_P15" | "HC_A_M25" | "HC_A_P25" | "OVER_25" | "OVER_35" | "OVER_45"
    p_ml_anchor: float,
) -> Optional[float]:
    """
    Exact stationary i.i.d. set-Markov identity for singles tennis (`T8D`):
      - `PRE_BO3`: inverts `p_ml = q^2*(3 - 2q)` -> `-1.5` (`q^2`), `+1.5` (`2q - q^2`).
      - `PRE_BO5`: inverts `p_ml = q^3*(10 - 15q + 6q^2)` -> `Set 1` (`q`), `-2.5` (`q^3`),
        `+2.5` (`1 - (1-q)^3`), `-1.5` (`q^3*(4 - 3q)`), `+1.5` (`1 - (1-q)^3*(1 + 3q)`),
        `O3.5` (`1 - q^3 - (1-q)^3`), `O4.5` (`6*q^2*(1-q)^2`).
      - `POST_SET1_BO3` (given Set-1 winner `W` is authoritatively UMA-resolved, `p_ml_anchor = P(W wins match)`):
        `p_ml_live = 1 - (1 - q)^2` => `q = 1 - sqrt(1 - p_ml_live)`:
          * `SET2_W`: `q`, `HC_A_M15` (`W -1.5` / 2-0): `q`, `OVER_25`: `1 - q`.
    """
    pm = sf(p_ml_anchor, -1.0)
    if not (0.04 <= pm <= 0.96):
        return None
    mu = str(mode or "").strip().upper()
    ku = str(market_kind or "").strip().upper()
    if mu == "PRE_BO3":
        q = invert_bo3_match_prob(pm)
        if q is None:
            return None
        if ku == "HC_A_M15":
            return q * q
        if ku == "HC_A_P15":
            return 1.0 - (1.0 - q) ** 2
        return None
    if mu == "PRE_BO5":
        q = invert_bo5_match_prob(pm)
        if q is None:
            return None
        r = 1.0 - q
        if ku == "SET1_A":
            return q
        if ku == "HC_A_M25":
            return q ** 3
        if ku == "HC_A_P25":
            return 1.0 - r ** 3
        if ku == "HC_A_M15":
            return (q ** 3) * (4.0 - 3.0 * q)
        if ku == "HC_A_P15":
            return 1.0 - (r ** 3) * (1.0 + 3.0 * q)
        if ku == "OVER_35":
            return 1.0 - (q ** 3) - (r ** 3)
        if ku == "OVER_45":
            return 6.0 * (q ** 2) * (r ** 2)
        return None
    if mu == "POST_SET1_BO3":
        # W won Set 1 => W loses match iff W loses both Set 2 & Set 3: (1-q)^2 = 1 - pm
        q = 1.0 - math.sqrt(max(0.0, 1.0 - pm))
        if not (0.04 <= q <= 0.96):
            return None
        if ku in ("SET2_W", "HC_A_M15"):
            return q
        if ku == "HC_A_P15":
            return 1.0
        if ku == "OVER_25":
            return 1.0 - q
        return None
    return None


def evaluate_t8d_tennis_tree_rv(
    *,
    mode: str,  # "PRE_BO3" | "PRE_BO5" | "POST_SET1_BO3"
    market_kind: str,
    event_id: str,
    market_id: str,
    question: str,
    p_ml_anchor: float,
    ml_spread: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    game_start_ts: float = 0.0,
    now_ts: float = 0.0,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.035,
    max_edge_sanity: float = 0.22,
) -> Optional[Dict[str, Any]]:
    """
    `T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV` (PCL-091) — Strict `0%`-Fee `POST_ONLY_MAKER`
    Zero-overlap complement to `T5H` (which covers pre-match Bo3 `Set 1` and `Total Sets 2.5`):
      - Pre-match Bo3 `-1.5/+1.5` set handicaps (`q^2` / `2q - q^2`).
      - Pre-match Bo5 Grand Slam set trees (`Set 1`, `±1.5`, `±2.5`, `O/U 3.5`, `O/U 4.5`).
      - Score-independent live Bo3 Post-Set-1 parity (only after `Set 1` is UMA-resolved!).
    """
    if str(uma_status or "").strip().lower() == "disputed":
        return None
    mu = str(mode or "").strip().upper()
    if mu in ("PRE_BO3", "PRE_BO5"):
        if game_start_ts > 0.0 and now_ts > 0.0 and (float(game_start_ts) - float(now_ts)) < 180.0:
            return None
    elif mu != "POST_SET1_BO3":
        return None
    if sf(ml_spread, 1.0) > 0.055:
        return None
    p_fair = compute_tennis_tree_fair_prob(mode=mu, market_kind=market_kind, p_ml_anchor=p_ml_anchor)
    if p_fair is None or not (0.04 <= p_fair <= 0.96):
        return None
    # Conservative uncertainty band for serve/fatigue correlation across sets + anchor half-spread
    hw = (0.025 if mu == "POST_SET1_BO3" else 0.020) + 0.35 * max(0.0, sf(ml_spread, 0.0))
    p_lo = max(0.01, p_fair - hw)
    p_hi = min(0.99, p_fair + hw)
    ttl_s = 180.0 if mu == "POST_SET1_BO3" else 600.0
    return _score_taker_or_maker_candidate(
        track="T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
        sub_engine=f"TTREE_{mu}_{str(market_kind).upper()}",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"TTREE:{event_id}",
        factor_key=f"TENNIS:TREE:{event_id}",
        question=question,
        p_yes_lo=p_lo,
        p_yes_hi=p_hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="sports",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=ttl_s,
        max_single_clip_pct=0.032,
        prob_uncertainty_se=0.025,
        allow_taker=False,
        max_spread=0.08,
        extra_fields={
            "league": "TENNIS",
            "mode": mu,
            "market_kind": str(market_kind).upper(),
            "p_ml_anchor": round(sf(p_ml_anchor), 5),
            "p_yes_fair": round(p_fair, 5),
            "uncertainty_hw": round(hw, 5),
            "volume_usd": round(float(volume_usd), 2),
            "game_start_ts": round(float(game_start_ts), 3),
        },
    )


# ---------------------------------------------------------------------------
# PCL-095 Wave-8 High-ROI Uncorrelated Shadow Strategies (`T9E`, `T9J`, `T9K`, `T9L`)
# ---------------------------------------------------------------------------

def skew_index_to_gamma1(cboe_skew_idx: float, *, max_abs_gamma1: float = 0.55) -> float:
    """
    Maps CBOE `^SKEW` index (~100 = symmetric normal, ~140-150 = strong left crash tail)
    conservatively to standardized log-return skewness `gamma1 <= 0` bounded inside the
    monotone Cornish-Fisher domain `[-max_abs_gamma1, +max_abs_gamma1]`.
    """
    sk = sf(cboe_skew_idx, 100.0)
    if not (70.0 <= sk <= 220.0):
        return 0.0
    raw = -(sk - 100.0) / 100.0
    cap = max(0.05, min(0.65, float(max_abs_gamma1)))
    return max(-cap, min(cap, raw))


def _cf_quantile_poly(z: float, g1: float, g2: float) -> float:
    z2 = z * z
    z3 = z2 * z
    return (
        z
        + (g1 / 6.0) * (z2 - 1.0)
        + (g2 / 24.0) * (z3 - 3.0 * z)
        - (g1 * g1 / 36.0) * (2.0 * z3 - 5.0 * z)
    )


def _cf_poly_is_monotone(g1: float, g2: float, *, z_bound: float = 4.5) -> bool:
    """Verifies derivative `g'(z) > 0.05` across `[-z_bound, +z_bound]` so inversion is exact & unique."""
    steps = 36
    for i in range(steps + 1):
        z = -z_bound + (2.0 * z_bound) * (i / steps)
        z2 = z * z
        deriv = (
            1.0
            + (g1 / 3.0) * z
            + (g2 / 24.0) * (3.0 * z2 - 3.0)
            - (g1 * g1 / 36.0) * (6.0 * z2 - 5.0)
        )
        if deriv <= 0.05:
            return False
    return True


def cornish_fisher_digital_above_prob(
    *,
    spot: float,
    strike: float,
    iv_annual: float,
    tte_days: float,
    skew_gamma1: float = 0.0,
    excess_kurt_gamma2: float = 0.0,
    drift_annual: float = 0.0,
) -> Optional[float]:
    """
    Exact monotone **inverse Cornish-Fisher** digital survival probability `P(S_T > K)`:
      Under Black-Scholes, `S_T > K  <=>  Z > -d2`, where `d2 = (ln(S/K) + (mu - 0.5*sig^2)*T) / (sig*sqrt(T))`.
      For standardized skewness `g1` and excess kurtosis `g2`, the Cornish-Fisher expansion maps a
      standard-normal quantile `z` to skewed quantile `x = g(z)`. We damp `(g1, g2)` if needed to
      guarantee strict monotonicity `g'(z) > 0.05`, invert `g(z*) = -d2` via deterministic 48-step
      bisection, and return `P(Z_cf > -d2) = 1 - Phi(z*) = Phi(-z*)`.
      Exact limit: when `g1 == g2 == 0`, `z* = -d2` => returns `Phi(+d2)` identically!
    """
    s0, k0 = sf(spot, -1.0), sf(strike, -1.0)
    sig, tte = sf(iv_annual, -1.0), sf(tte_days, -1.0)
    if s0 <= 0.0 or k0 <= 0.0 or not (0.03 <= sig <= 3.50) or tte <= 0.0:
        return None
    t_yr = max(1e-6, tte / 365.0)
    sd = sig * math.sqrt(t_yr)
    if sd <= 1e-8:
        return 1.0 if s0 > k0 else 0.0
    d2 = (math.log(s0 / k0) + (float(drift_annual) - 0.5 * sig * sig) * t_yr) / sd
    target = -d2
    g1 = max(-0.60, min(0.60, sf(skew_gamma1, 0.0)))
    g2 = max(0.0, min(1.50, sf(excess_kurt_gamma2, 0.0)))
    if abs(g1) < 1e-6 and abs(g2) < 1e-6:
        return max(0.0005, min(0.9995, norm_cdf(d2)))
    # Auto-damp (g1, g2) if polynomial loses strict monotonicity on [-4.5, 4.5]
    scale = 1.0
    while scale > 0.05 and not _cf_poly_is_monotone(g1 * scale, g2 * scale):
        scale *= 0.75
    if scale <= 0.05:
        return max(0.0005, min(0.9995, norm_cdf(d2)))
    g1_e, g2_e = g1 * scale, g2 * scale
    lo, hi = -4.5, 4.5
    if target <= _cf_quantile_poly(lo, g1_e, g2_e):
        return 0.9995
    if target >= _cf_quantile_poly(hi, g1_e, g2_e):
        return 0.0005
    for _ in range(48):
        mid = 0.5 * (lo + hi)
        if _cf_quantile_poly(mid, g1_e, g2_e) < target:
            lo = mid
        else:
            hi = mid
    z_star = 0.5 * (lo + hi)
    return max(0.0005, min(0.9995, norm_cdf(-z_star)))


def _is_equity_commodity_weekend_closed(now_ts: float) -> bool:
    """Blocks stale Yahoo vol quoting between Fri 21:00 UTC (4pm EST) and Sun 23:00 UTC (6pm EST)."""
    if now_ts <= 0.0:
        return False
    dt = datetime.fromtimestamp(float(now_ts), tz=timezone.utc)
    wd = dt.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
    if wd == 5:
        return True
    if wd == 4 and dt.hour >= 21:
        return True
    if wd == 6 and dt.hour < 23:
        return True
    return False


def evaluate_t9j_equity_commodity_midrange_skew_rv(
    *,
    asset: str,
    factor_bucket: str,  # "EQUITY_INDEX" | "GOLD_COMMODITY" | "SILVER_COMMODITY" | "OIL_COMMODITY" | "SINGLE_STOCK"
    event_id: str,
    market_id: str,
    question: str,
    expiry_date_tag: str,
    spot: float,
    strike: float,
    iv_annual: float,
    tte_days: float,
    direction: str,  # "UP" | "DOWN" | "RANGE"
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    strike_hi: Optional[float] = None,
    skew_gamma1: float = 0.0,
    excess_kurt_gamma2: float = 0.25,
    is_expiry_digital: bool = True,
    now_ts: float = 0.0,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.035,
    max_edge_sanity: float = 0.22,
    check_weekend_hours: bool = True,
) -> Optional[Dict[str, Any]]:
    """
    `T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV` (PCL-095) — Two-sided (`YES` & `NO`) `$0.18–$0.85`
    belly expiry-digital & range pricer using asset-matched Yahoo `v8` implied vol indices
    (`^VIX`, `^VXN`, `^GVZ`, `^OVX`, `^SKEW`) + exact monotone inverse Cornish-Fisher skewness.
    Strictly bans touch barriers (`hit`/`reach`/`dip`) and `>= $0.88` blind short-gamma tails.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or str(uma_status or "").strip().lower() == "disputed":
        return None
    if not is_expiry_digital:
        return None
    ql = str(question or "").lower()
    if any(w in ql for w in ("hit ", "reach ", "dip to", "touch ", "all-time high", "all time high", "earnings")):
        return None
    if check_weekend_hours and _is_equity_commodity_weekend_closed(now_ts):
        return None
    if not (0.5 <= sf(tte_days, -1.0) <= 14.0) or float(volume_usd) < 500.0:
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    # Strictly belly `$0.18-$0.85` (avoid steamroller tails!)
    if not (0.18 <= yes_book.midpoint <= 0.85):
        return None

    def _p_yes(sig_mult: float) -> Optional[float]:
        sig_e = sf(iv_annual, 0.0) * sig_mult
        if strike_hi is not None and strike_hi > strike:
            p_lo_k = cornish_fisher_digital_above_prob(
                spot=spot, strike=strike, iv_annual=sig_e, tte_days=tte_days,
                skew_gamma1=skew_gamma1, excess_kurt_gamma2=excess_kurt_gamma2,
            )
            p_hi_k = cornish_fisher_digital_above_prob(
                spot=spot, strike=strike_hi, iv_annual=sig_e, tte_days=tte_days,
                skew_gamma1=skew_gamma1, excess_kurt_gamma2=excess_kurt_gamma2,
            )
            if p_lo_k is None or p_hi_k is None:
                return None
            return max(0.005, min(0.995, p_lo_k - p_hi_k))
        p_abv = cornish_fisher_digital_above_prob(
            spot=spot, strike=strike, iv_annual=sig_e, tte_days=tte_days,
            skew_gamma1=skew_gamma1, excess_kurt_gamma2=excess_kurt_gamma2,
        )
        if p_abv is None:
            return None
        return (1.0 - p_abv) if str(direction or "").upper() == "DOWN" else p_abv

    p_mid = _p_yes(1.0)
    p_vlo = _p_yes(0.92)
    p_vhi = _p_yes(1.08)
    if p_mid is None or p_vlo is None or p_vhi is None:
        return None
    p_yes_lo = max(0.01, min(p_mid, p_vlo, p_vhi) - 0.010)
    p_yes_hi = min(0.99, max(p_mid, p_vlo, p_vhi) + 0.010)
    au = str(asset or "EQ").strip().upper()
    fb = str(factor_bucket or "EQUITY_INDEX").strip().upper()
    return _score_taker_or_maker_candidate(
        track="T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
        sub_engine=f"EQCF_{fb}_{au}",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"EQCF:{fb}:{expiry_date_tag or event_id}",
        factor_key=f"MACRO_{fb}:{au}",
        question=question,
        p_yes_lo=p_yes_lo,
        p_yes_hi=p_yes_hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="finance",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=600.0,
        max_single_clip_pct=0.032,
        prob_uncertainty_se=0.025,
        allow_taker=False,
        max_spread=0.07,
        extra_fields={
            "asset": au,
            "factor_bucket": fb,
            "spot": round(sf(spot), 4),
            "strike": round(sf(strike), 4),
            "iv_annual": round(sf(iv_annual), 4),
            "skew_gamma1": round(sf(skew_gamma1), 4),
            "p_yes_fair": round(p_mid, 5),
            "tte_days": round(sf(tte_days), 3),
            "volume_usd": round(float(volume_usd), 2),
        },
    )


def compute_multi_venue_bl_consensus(
    probs_by_venue: Mapping[str, float],
    *,
    min_venues: int = 2,
    max_dispersion: float = 0.08,
) -> Optional[Dict[str, Any]]:
    """
    Aggregates Breeden-Litzenberger digital fair probabilities across options venues
    (`DERIBIT`, `OKX`, `BYBIT`). Returns exact median, cross-venue dispersion `max - min`,
    and conservative uncertainty half-width `max(0.025, 0.75 * dispersion)`.
    Hard-vetoes if `len(valid) < min_venues` or `dispersion > max_dispersion`.
    """
    clean: Dict[str, float] = {}
    for vn, pv in (probs_by_venue or {}).items():
        pf = sf(pv, -1.0)
        if 0.005 <= pf <= 0.995:
            clean[str(vn).upper()] = pf
    if len(clean) < max(1, int(min_venues)):
        return None
    vals = sorted(clean.values())
    n = len(vals)
    med = vals[n // 2] if (n % 2 == 1) else 0.5 * (vals[n // 2 - 1] + vals[n // 2])
    disp = vals[-1] - vals[0]
    if disp > float(max_dispersion) + 1e-9:
        return None
    hw = max(0.025, 0.75 * disp)
    return {
        "p_median": round(med, 5),
        "dispersion": round(disp, 5),
        "half_width": round(hw, 5),
        "venues": sorted(clean.keys()),
        "n_venues": n,
    }


def evaluate_t9k_multi_venue_crypto_smile_consensus(
    *,
    asset: str,
    event_id: str,
    market_id: str,
    question: str,
    expiry_date_tag: str,
    tte_days: float,
    probs_by_venue: Mapping[str, float],
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    min_venues: int = 2,
    max_dispersion: float = 0.08,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.030,
    max_edge_sanity: float = 0.22,
) -> Optional[Dict[str, Any]]:
    """
    `T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS` (PCL-095) — Multi-exchange (`Deribit` + `OKX` + `Bybit`)
    Breeden-Litzenberger smile median + dispersion filter (`TRX_USDC` supported when `min_venues=1`
    with `>= 3` straddling two-sided Deribit quotes). Strictly `$0.18–$0.85` belly, `0%` maker.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or str(uma_status or "").strip().lower() == "disputed":
        return None
    if not (0.5 <= sf(tte_days, -1.0) <= 14.0) or float(volume_usd) < 1000.0:
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    if not (0.18 <= yes_book.midpoint <= 0.85):
        return None
    cons = compute_multi_venue_bl_consensus(
        probs_by_venue, min_venues=min_venues, max_dispersion=max_dispersion,
    )
    if cons is None:
        return None
    p_med = cons["p_median"]
    hw = cons["half_width"]
    au = str(asset or "BTC").strip().upper()
    return _score_taker_or_maker_candidate(
        track="T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        sub_engine=f"MVSMILE_{au}_{cons['n_venues']}V",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"MVSMILE:{au}:{expiry_date_tag or event_id}",
        factor_key=f"MVSMILE:{au}",
        question=question,
        p_yes_lo=max(0.01, p_med - hw),
        p_yes_hi=min(0.99, p_med + hw),
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="crypto",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=480.0,
        max_single_clip_pct=0.032,
        prob_uncertainty_se=0.025,
        allow_taker=False,
        max_spread=0.07,
        extra_fields={
            "asset": au,
            "venues": cons["venues"],
            "n_venues": cons["n_venues"],
            "dispersion": cons["dispersion"],
            "p_yes_fair": p_med,
            "tte_days": round(sf(tte_days), 3),
            "volume_usd": round(float(volume_usd), 2),
        },
    )


_T9L_ALLOWED_FEE_TYPES = frozenset({
    "", "none", "zero_fee", "zero_fees",
    "politics_fees", "mentions_fees", "culture_fees", "economics_fees",
    "crypto_fees", "crypto_fees_v2",
})


def evaluate_t9l_sibling_validated_liquidity_snapback(
    *,
    event_id: str,
    market_id: str,
    question: str,
    hour_tag: str,
    mid_prev: float,
    mid_now: float,
    sibling_abs_moves: Sequence[float],
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_delta_usd: float,
    volume_24h_usd: float,
    tte_hours: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    category: str = "politics",
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_shock_abs: float = 0.08,
    max_sibling_move: float = 0.015,
    min_siblings: int = 2,
    max_vol_surge_mult: float = 5.0,
    reversion_frac: float = 0.65,
    min_maker_edge: float = 0.030,
) -> Optional[Dict[str, Any]]:
    """
    `T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK` (PCL-095) — Revives dormant `P3` (`+$83.31`, `PF 3.50`)
    as a zero-extra-HTTP `0%`-fee `POST_ONLY_MAKER` mean-reversion engine:
      - Requires single-market shock `|mid_now - mid_prev| >= 8c`.
      - Requires `>= 2` event siblings ALL moving `< 1.5c` (distinguishes fat-finger sweep from news!).
      - Volume-spike news veto: rejects if `volume_delta > 5x` hourly average `vol_24h / 24`.
      - Strictly excludes touch barriers, disputed markets, markets `< 2h` to end, and high-fee `500 bps` tiers.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or str(uma_status or "").strip().lower() == "disputed":
        return None
    ft_l = str(fee_type or "").strip().lower()
    if ft_l not in _T9L_ALLOWED_FEE_TYPES:
        return None
    if sf(tte_hours, 0.0) < 2.0:
        return None
    ql = str(question or "").lower()
    if any(k in ql for k in _BARRIER_KEYWORDS):
        return None
    mp, mn = sf(mid_prev, -1.0), sf(mid_now, -1.0)
    if not (0.08 <= mp <= 0.92 and 0.06 <= mn <= 0.94):
        return None
    dp = mn - mp
    if abs(dp) < float(min_shock_abs) - 1e-9 or abs(dp) > 0.45:
        return None
    sibs = [abs(sf(x, 1.0)) for x in (sibling_abs_moves or ())]
    if len(sibs) < int(min_siblings) or max(sibs) >= float(max_sibling_move):
        return None
    hourly_avg = max(100.0, sf(volume_24h_usd, 0.0) / 24.0)
    if sf(volume_delta_usd, 0.0) > float(max_vol_surge_mult) * hourly_avg:
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    if max(yes_book.spread, no_book.spread) < 0.03:
        return None
    p_fair = max(0.03, min(0.97, mn - float(reversion_frac) * dp))
    hw = 0.030
    cand_9l = _score_taker_or_maker_candidate(
        track="T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK",
        sub_engine="SNAPBACK_DOWN_FADE" if dp < 0 else "SNAPBACK_UP_FADE",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"SNAP:{event_id}:{hour_tag}",
        factor_key=f"MICRO_SNAP:{event_id}",
        question=question,
        p_yes_lo=max(0.01, p_fair - hw),
        p_yes_hi=min(0.99, p_fair + hw),
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category=str(category or "politics"),
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=0.30,
        quote_ttl_sec=600.0,
        max_single_clip_pct=0.035,
        prob_uncertainty_se=0.030,
        allow_taker=False,
        max_spread=0.20,
        extra_fields={
            "mid_prev": round(mp, 4),
            "mid_now": round(mn, 4),
            "shock_dp": round(dp, 4),
            "n_siblings": len(sibs),
            "max_sibling_move": round(max(sibs), 4),
            "p_yes_fair": round(p_fair, 5),
            "tte_days": round(sf(tte_hours) / 24.0, 3),
        },
    )
    if cand_9l is not None:
        _sd_9l = str(cand_9l.get("side") or "YES").upper()
        _ps_fair_9l = p_fair if _sd_9l == "YES" else (1.0 - p_fair)
        _lim_9l = sf(cand_9l.get("limit_px"), sf(cand_9l.get("entry_px"), 0.50))
        # PCL-144: Recycle immediately on snapback reversion (`p_side_fair - 1.0c`, >= +3.0c gain) or `<4h` time-stop
        # instead of defaulting to `0.990` (`35d` hold-to-settlement)!
        cand_9l["early_recycle_bid_px"] = round(min(0.985, max(_lim_9l + 0.030, _ps_fair_9l - 0.010)), 4)
        cand_9l["max_hold_recycle_sec"] = 14400.0
    return cand_9l


def evaluate_t9e_kalshi_movies_tech_ndx_oracle(
    *,
    sub_domain: str,  # "RT_SCORE" | "NDX_CLOSE" | "TSLA_DELIV"
    date_tag: str,
    event_id: str,
    market_id: str,
    question: str,
    kalshi_ticker: str,
    kalshi_yes_bid: float,
    kalshi_yes_ask: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    tte_days: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.028,
    max_kalshi_spread: float = 0.055,
    max_edge_sanity: float = 0.22,
    max_tte_days: float = 45.0,
) -> Optional[Dict[str, Any]]:
    """
    `T9E_KALSHI_MOVIES_TECH_NDX_ORACLE` (PCL-095) — Selective unwired Kalshi oracle
    (`KXRT` Rotten Tomatoes Tomatometer, `KXNASDAQ100` 4pm ET close, `KXTSLA` deliveries).
    Skips dead FX (`$1k`/24h). Strict `0%`-fee `POST_ONLY_MAKER`, TTE-capped `<= 45d`.
    """
    dom_u = str(sub_domain or "").strip().upper()
    if dom_u not in ("RT_SCORE", "NDX_CLOSE", "TSLA_DELIV"):
        return None
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or str(uma_status or "").strip().lower() == "disputed":
        return None
    if not (0.05 <= sf(tte_days, -1.0) <= float(max_tte_days)):
        return None
    ql = str(question or "").lower()
    if dom_u == "RT_SCORE" and any(w in ql for w in ("audience", "popcornmeter", "top critics", "metacritic", "imdb")):
        return None
    kb, ka = sf(kalshi_yes_bid, -1.0), sf(kalshi_yes_ask, -1.0)
    if not (0.04 <= kb < ka <= 0.96) or (ka - kb) > float(max_kalshi_spread) + 1e-9:
        return None
    k_mid = 0.5 * (kb + ka)
    k_sp = ka - kb
    hw = max(0.008, 0.25 * k_sp)
    cat = "culture" if dom_u == "RT_SCORE" else "finance"
    return _score_taker_or_maker_candidate(
        track="T9E_KALSHI_MOVIES_TECH_NDX_ORACLE",
        sub_engine=f"KW8_{dom_u}",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"KW8:{dom_u}:{date_tag}:{event_id}",
        factor_key=f"KW8_{dom_u}:{event_id}",
        question=question,
        p_yes_lo=max(0.01, k_mid - hw),
        p_yes_hi=min(0.99, k_mid + hw),
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category=cat,
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=900.0,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=0.022,
        allow_taker=False,
        max_spread=0.07,
        extra_fields={
            "sub_domain": dom_u,
            "kalshi_ticker": str(kalshi_ticker),
            "kalshi_mid": round(k_mid, 5),
            "kalshi_spread": round(k_sp, 4),
            "p_yes_fair": round(k_mid, 5),
            "tte_days": round(sf(tte_days), 3),
            "volume_usd": round(float(volume_usd), 2),
        },
    )


# ---------------------------------------------------------------------------
# PCL-109 Wave-9 High-EV Orthogonal Shadow Strategies + Power De-Vig + CLV
# ---------------------------------------------------------------------------

TRACK_ORACLE_FAMILY: Mapping[str, str] = {
    # External sharp sportsbook
    "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER": "PINNACLE_BOOK",
    "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER": "PINNACLE_BOOK",
    # CFTC Kalshi prediction exchange (grouped as ONE family so correlated tracks never double-count)
    "T4H_KALSHI_ORACLE_LAG": "KALSHI_BOOK",
    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE": "KALSHI_BOOK",
    "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE": "KALSHI_BOOK",
    "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE": "KALSHI_BOOK",
    "T8B_KALSHI_TENNIS_SHARP_ORACLE": "KALSHI_BOOK",
    "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE": "KALSHI_BOOK",
    "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE": "KALSHI_BOOK",
    "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE": "KALSHI_BOOK",
    "T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER": "KALSHI_BOOK",
    "T17C_KALSHI_CDF_AND_FED_RATES_MAKER": "KALSHI_BOOK",
    # Institutional crypto options smiles
    "T2C_DERIBIT_IV_AND_MACRO_LADDERS": "DERIBIT_SMILE",
    "T4C_MIDRANGE_DERIBIT_IV_SKEW": "DERIBIT_SMILE",
    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV": "DERIBIT_SMILE",
    "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV": "DERIBIT_SMILE",
    "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS": "DERIBIT_SMILE",
    "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR": "DERIBIT_SMILE",
    "T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER": "DERIBIT_SMILE",
    # Native Binance EAPI USD/oz metals & altcoin options smile + Kalshi commodity CDF
    "T17E_BINANCE_EAPI_METALS_ALT_SMILE_MAKER": "BINANCE_EAPI_SMILE",
    # OPRA strike-chain Breeden-Litzenberger US equity/ETF smile
    "T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER": "NASDAQ_OPRA_CHAIN",
    # Equity / commodity vol indices & spot OHLC
    "T2E_EQUITY_COMMODITY_IV_NO": "YAHOO_VOL",
    "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV": "YAHOO_VOL",
    "T15A_V21_UNIT_SAFE_OPTIONS_BARRIER_MAKER": "YAHOO_VOL",
    "T15F_ISOLATED_EQUITY_THRESHOLD_IV_MAKER": "YAHOO_VOL",
    "T5E_FED_SOFR_AND_SUM_CONVOLUTION": "CME_FED_FUTURES",
    # ESPN / US sportsbooks
    "T2B_SPORTS_SHARP_ANCHOR": "ESPN_BOOK",
    "T15C_ISOLATED_NHL_SHARP_MAKER": "ESPN_BOOK",
    "T15E_ISOLATED_SOCCER_ML_SHARP_MAKER": "ESPN_BOOK",
    "T4E_SPORTS_HEAVY_FAV_MAKER": "ESPN_BOOK",
    "T4F_LIVE_SCOREBOARD_WINPROB": "ESPN_BOOK",
    # Deterministic / physical observation feeds
    "T3E_LIVE_METAR_WEATHER_LOCK": "METAR_OBS",
    "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE": "IOWA_CLI_BASIS",
    "T5D_ORNN_ASIAN_AVG_COMPUTE": "ORNN_INDEX",
    "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV": "ORNN_INDEX",
    "T5F_MULTI_VERTICAL_ACCUMULATORS": "USGS_OBS",
    # On-chain / behavioral / internal trees
    "T5A_SMART_MONEY_COHORT_FLOW": "ONCHAIN_FLOW",
    "T4I_CLOSING_HOUR_DRIFT": "BEHAVIORAL",
    "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY": "BEHAVIORAL",
    "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK": "BEHAVIORAL",
    "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY": "INTERNAL_TREE",
    "T4B_STRIKE_LADDER_CONVEXITY_RV": "INTERNAL_TREE",
    "T4G_ESPORTS_BO3_MATH_RV": "INTERNAL_TREE",
    "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES": "INTERNAL_TREE",
    "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV": "INTERNAL_TREE",
    "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV": "INTERNAL_TREE",
    "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV": "INTERNAL_TREE",
    "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV": "INTERNAL_TREE",
    "T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV": "INTERNAL_TREE",
    "T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV": "INTERNAL_TREE",
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV": "INTERNAL_TREE",
}

_PINNACLE_PROP_TRAP_PHRASES: Tuple[str, ...] = (
    "team to score first",
    "score first",
    "first blood",
    "first to ",
    "first kill",
    "first tower",
    "first dragon",
    "first baron",
    "most kills",
    "both teams to score",
    "clean sheet",
    "exact score",
    "method of victory",
    "go the distance",
    "overtime",
    "player ",
    "anytime touchdown",
    "triple double",
    "double double",
)

_PINNACLE_MAJOR_SPORTS = frozenset({"HOCKEY", "BASKETBALL", "FOOTBALL"})
_PINNACLE_ALLOWED_SPORTS = frozenset({
    "ESPORTS", "TENNIS", "HOCKEY", "BASKETBALL", "FOOTBALL",
    "CRICKET", "MMA", "BOXING", "DARTS", "VOLLEYBALL", "HANDBALL", "SOCCER",
})
_T10C_ALLOWED_DOMAINS = frozenset({
    "CENTRAL_BANK", "AWARDS", "MACRO_EXT", "AI_MODEL", "ESPORTS_VAL", "MENTIONS",
})


def american_odds_to_implied_prob(odds: float) -> Optional[float]:
    """Converts American moneyline odds (e.g. `-119`, `+102`) to raw implied probability in `(0, 1)`."""
    try:
        o = float(odds)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(o) or abs(o) < 100.0 - 1e-9:
        return None
    if o > 0.0:
        p = 100.0 / (o + 100.0)
    else:
        p = (-o) / (-o + 100.0)
    return p if (0.0005 < p < 0.9995) else None


def devig_power_probabilities(
    raw_probs: Sequence[float],
    *,
    max_overround: float = 0.15,
    min_overround: float = -0.02,
) -> Optional[Tuple[float, ...]]:
    """
    Exact Power-Method de-vig (bisection for unique `k > 0` such that `sum(p_i ** k) == 1.0`).
    Superior to proportional normalization on favorites/underdogs because it removes bookmaker
    favorite-longshot bias cleanly for both 2-way and 3-way straight lines.
    """
    if not raw_probs or len(raw_probs) < 2:
        return None
    ps: List[float] = []
    for x in raw_probs:
        try:
            v = float(x)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(v) or not (0.0005 < v < 0.9995):
            return None
        ps.append(v)
    overround = sum(ps) - 1.0
    if overround > float(max_overround) + 1e-9 or overround < float(min_overround) - 1e-9:
        return None
    if abs(overround) <= 1e-9:
        s = sum(ps)
        return tuple(v / s for v in ps)
    lo, hi = 0.05, 10.0
    # f(k) = sum(p_i ** k) is strictly decreasing in k since 0 < p_i < 1
    if sum(v ** lo for v in ps) < 1.0 or sum(v ** hi for v in ps) > 1.0:
        s = sum(ps)
        return tuple(v / s for v in ps)
    for _ in range(48):
        mid = 0.5 * (lo + hi)
        val = sum(v ** mid for v in ps)
        if val > 1.0:
            lo = mid
        else:
            hi = mid
    k_star = 0.5 * (lo + hi)
    out = [v ** k_star for v in ps]
    s_out = sum(out)
    if s_out <= 0.0:
        return None
    return tuple(v / s_out for v in out)


def devig_shin_probabilities(
    raw_probs: Sequence[float],
    *,
    max_overround: float = 0.15,
    min_overround: float = -0.02,
) -> Optional[Tuple[float, ...]]:
    """
    Glass-Box Colab NB04 Exact Shin (1991/1993) Insider-Equilibrium De-Vig (pure stdlib `math.sqrt`):
    Solves the unique insider fraction `z in [0, 1)` such that:
        sum_i [ (sqrt(z^2 + 4 * (1 - z) * p_i^2 / S) - z) / (2 * (1 - z)) ] == 1.0
    Eliminates both multiplicative favorite-longshot bias (`-100..-162 bps` on heavy favorites)
    and Power-method tail overshoot (`+80..+110 bps`), calibrated for `POL-27` (`+100 bps` CLV gate).
    """
    if not raw_probs or len(raw_probs) < 2:
        return None
    ps: List[float] = []
    for x in raw_probs:
        try:
            v = float(x)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(v) or not (0.0005 < v < 0.9995):
            return None
        ps.append(v)
    s = sum(ps)
    overround = s - 1.0
    if overround > float(max_overround) + 1e-9 or overround < float(min_overround) - 1e-9:
        return None
    if overround <= 1e-9:
        return tuple(v / s for v in ps)

    def _shin_probs(z_val: float) -> List[float]:
        omz = max(1e-12, 1.0 - z_val)
        return [
            (math.sqrt(z_val * z_val + 4.0 * omz * (v * v) / s) - z_val) / (2.0 * omz)
            for v in ps
        ]

    # f(z) = sum(_shin_probs(z)) - 1 is strictly decreasing from sqrt(S) - 1 > 0 at z=0
    # to (sum(p_i^2) / S) - 1 < 0 as z -> 1-.
    lo, hi = 0.0, 0.9999
    if sum(_shin_probs(lo)) < 1.0 or sum(_shin_probs(hi)) > 1.0:
        return tuple(v / s for v in ps)
    for _ in range(52):
        mid = 0.5 * (lo + hi)
        if sum(_shin_probs(mid)) > 1.0:
            lo = mid
        else:
            hi = mid
    out = _shin_probs(0.5 * (lo + hi))
    s_out = sum(out)
    if s_out <= 0.0:
        return None
    return tuple(v / s_out for v in out)


def compute_clv_bps(entry_px: float, closing_prob_side: float) -> Optional[float]:
    """
    Computes Closing Line Value (`CLV`) in basis points: `(p_close_side - entry_px) * 10_000`.
    Detects genuine `+EV` edge in ~30 trades with far lower variance than binary `0/1` outcomes.
    """
    ep = sf(entry_px, -1.0)
    pc = sf(closing_prob_side, -1.0)
    if not (0.001 <= ep <= 0.999 and 0.0 <= pc <= 1.0):
        return None
    return round((pc - ep) * 10000.0, 2)


def evaluate_shadow_live_parity_tp_trigger(
    *,
    entry_px: float,
    live_bid: float,
    live_ask: float,
    tick_size: float = 0.01,
    p_side_model: float = 0.0,
    p_curr: Optional[float] = None,
    p_curr_fresh: bool = False,
    fee_per_share: float = 0.0,
    min_roi: float = 0.20,
    min_gain_px: float = 0.04,
    fair_edge_margin: float = 0.015,
    near_par_bid: float = 0.92,
    track_id: str = "",
) -> Optional[Tuple[float, str]]:
    """
    PCL-116: Pure stdlib mirror of `graduated_tournament_live_executor.evaluate_early_tp_trigger`
    configured with live production thresholds (`min_roi=0.20`, `min_gain_px=0.04`,
    `fair_edge_margin=0.015`, `near_par_bid=0.92`) for additive shadow-vs-live parity telemetry.
    Never mutates canonical hold-to-settlement `closed_trades`.
    """
    ep = sf(entry_px, -1.0)
    lb = sf(live_bid, -1.0)
    la = sf(live_ask, -1.0)
    tk = max(0.0001, sf(tick_size, 0.01))
    tid_u = str(track_id or "").strip().upper()
    is_det_near_par_lock = bool((ep >= 0.88 - 1e-9) or ("T3E" in tid_u) or ("METAR" in tid_u))
    eff_tk = min(tk, 0.001) if (is_det_near_par_lock and lb >= 0.99 - 1e-9) else tk
    hi_cap = 0.99 if eff_tk >= 0.01 - 1e-9 else round(1.0 - eff_tk, 4)
    if ep <= 0.001 or ep >= 0.99 or lb <= 0.0 or lb >= 0.999 or la <= lb:
        return None
    has_live_p_curr = bool(p_curr is not None and 0.0 < sf(p_curr, -1.0) < 1.0)
    p_eff = float(p_curr) if has_live_p_curr else sf(p_side_model, 0.0)
    raw_maker = min(la - eff_tk, lb + eff_tk) if (la - lb) > (eff_tk + 1e-9) else la
    raw_maker = max(raw_maker, lb + eff_tk)
    maker_sell_px = round(math.ceil((raw_maker - 1e-9) / eff_tk) * eff_tk, 4)
    if maker_sell_px > hi_cap:
        maker_sell_px = hi_cap

    if p_curr_fresh and has_live_p_curr and lb >= 0.05 - 1e-9:
        net_bid = lb - max(0.0, sf(fee_per_share, 0.0))
        model_dropped_6c = bool(sf(p_side_model, 0.0) <= 0.0 or p_eff <= (sf(p_side_model, 0.0) - 0.06 + 1e-9))
        if is_det_near_par_lock:
            if p_eff < 0.85 - 1e-9 and net_bid >= p_eff + 0.08 - 1e-9:
                if lb <= ep + 1e-9 and model_dropped_6c:
                    return round(lb, 4), "NEG_EV_SALVAGE_TAKER"
                if maker_sell_px > lb + 1e-9:
                    return maker_sell_px, "NEG_EV_SALVAGE_MAKER"
        else:
            if lb <= ep + 1e-9 and model_dropped_6c and net_bid >= p_eff + 0.06 - 1e-9:
                return round(lb, 4), "NEG_EV_SALVAGE_TAKER"
            if net_bid >= p_eff + 0.04 - 1e-9 and maker_sell_px > lb + 1e-9:
                return maker_sell_px, "NEG_EV_SALVAGE_MAKER"

    if is_det_near_par_lock:
        if ep <= 0.01 or ep >= 0.989 or lb >= 0.999:
            return None
        gain = lb - ep
        if lb >= 0.992 - 1e-9 and gain >= 0.01 - 1e-9:
            raw_sell = max(raw_maker, lb + eff_tk, ep + 0.01)
            sell_px = round(math.ceil((raw_sell - 1e-9) / eff_tk) * eff_tk, 4)
            if sell_px > hi_cap:
                sell_px = hi_cap
            if sell_px > lb + 1e-9 and sell_px >= ep + 0.01 - 1e-9:
                return sell_px, "NEAR_PAR_LOCK"
        return None

    if ep <= 0.01 or ep >= 0.97 or lb >= 0.995:
        return None
    gain = lb - ep
    roi = gain / max(0.01, ep)
    reason = ""
    min_sell_gain = 0.03
    if ep < 0.88 - 1e-9 and lb >= float(near_par_bid) - 1e-9 and gain >= 0.03 - 1e-9:
        reason = "NEAR_PAR_LOCK"
    elif roi >= float(min_roi) - 1e-9 and gain >= float(min_gain_px) - 1e-9:
        if has_live_p_curr and p_eff > (lb + 0.05 + 1e-9) and roi < (0.60 - 1e-9):
            reason = ""
        else:
            reason = "CONVEX_ROI_LOCK"
    if not reason and p_eff > 0.0 and lb >= (p_eff + float(fair_edge_margin) - 1e-9) and gain >= 0.05 - 1e-9:
        reason = "FAIR_OVERSHOOT_LOCK"
    if (
        not reason
        and has_live_p_curr
        and maker_sell_px >= (p_eff - 0.005 - 1e-9)
        and lb >= (ep + 0.02 - 1e-9)
        and maker_sell_px > lb + 1e-9
    ):
        reason = "CONVERGED_PROFIT_TAKE"
        min_sell_gain = 0.02

    if not reason:
        return None
    if min_sell_gain >= 0.03 - 1e-9 and lb <= ep + 0.025:
        return None
    raw_sell = max(raw_maker, lb + eff_tk, ep + min_sell_gain)
    sell_px = round(math.ceil((raw_sell - 1e-9) / eff_tk) * eff_tk, 4)
    if sell_px > hi_cap:
        sell_px = hi_cap
    if sell_px <= lb + 1e-9 or sell_px <= ep + (min_sell_gain - 0.005):
        return None
    return sell_px, reason


def evaluate_t10a_pinnacle_multi_sport_sharp_maker(
    *,
    sport: str,
    market_kind: str,  # "MONEYLINE" | "SPREAD" | "TOTAL"
    league_name: str,
    date_tag: str,
    event_id: str,
    market_id: str,
    question: str,
    pinnacle_matchup_id: str,
    pinnacle_odds_yes: float,
    pinnacle_odds_no: float,
    pinnacle_limit_usd: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    tte_days: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    is_live: bool = False,
    game_start_ts: float = 0.0,
    line_points: Optional[float] = None,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.025,
    max_edge_sanity: float = 0.18,
    max_tte_days: float = 10.0,
    allow_cricket: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    `T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER` (PCL-109 Wave-9 / PCL-157 Void-Hardened) — Replicates the proven
    `T5B | ESPORTS` formula (`sharp external oracle + 0%-fee POST_ONLY_MAKER`) using Pinnacle's
    public zero-key guest API (`maxRiskStake`-weighted Shin de-vig) across Esports
    (incl. Valorant/R6/RL/LoL/CS2), ITF/Challenger/ATP/WTA Tennis, NHL/KHL/SHL Hockey,
    NBA/NCAAB/Euroleague/CBA Basketball, Football, MMA, Boxing, and Darts.
    Strictly pregame (`is_live=False`), `0%` maker only (`allow_taker=False`), prop-trap gated,
    Cricket excluded by default (`allow_cricket=False`: Pinnacle refunds rain/no-result at `1.00x`
    whereas Polymarket settles `50-50` at `$0.50`), and Tennis moneyline adjusted for walkover/retirement `50-50` void probability.
    """
    sp_u = str(sport or "").strip().upper()
    mk_u = str(market_kind or "MONEYLINE").strip().upper()
    if sp_u not in _PINNACLE_ALLOWED_SPORTS or mk_u not in ("MONEYLINE", "SPREAD", "TOTAL"):
        return None
    if sp_u == "CRICKET" and not allow_cricket:
        return None
    if is_live:
        return None
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or str(uma_status or "").strip().lower() == "disputed":
        return None
    if not (0.002 <= sf(tte_days, -1.0) <= float(max_tte_days)):
        return None
    ql = str(question or "").lower()
    if any(p in ql for p in _PINNACLE_PROP_TRAP_PHRASES):
        return None
    if mk_u in ("SPREAD", "TOTAL") and line_points is not None:
        lp = sf(line_points, 0.0)
        # Strict `.5`-hook only to eliminate integer push / void settlement mismatch
        if abs((abs(lp) * 2.0) - round(abs(lp) * 2.0)) > 1e-6 or int(round(abs(lp) * 2.0)) % 2 == 0:
            return None
    lim_u = sf(pinnacle_limit_usd, 0.0)
    is_major = sp_u in _PINNACLE_MAJOR_SPORTS
    min_lim = 500.0 if is_major else 150.0
    max_vig = 0.055 if is_major else 0.080
    if lim_u < min_lim - 1e-9:
        return None
    py_raw = american_odds_to_implied_prob(pinnacle_odds_yes)
    pn_raw = american_odds_to_implied_prob(pinnacle_odds_no)
    if py_raw is None or pn_raw is None:
        return None
    vig = (py_raw + pn_raw) - 1.0
    if vig < -0.01 or vig > max_vig + 1e-9:
        return None
    dv = devig_shin_probabilities((py_raw, pn_raw), max_overround=max_vig)
    if dv is None:
        return None
    p_yes_sharp = float(dv[0])
    if not (0.08 <= p_yes_sharp <= 0.92):
        return None
    # PCL-157: Shrink Tennis moneyline fair probability toward 0.50 for walkover/first-set retirement
    # rules mismatch (Pinnacle voids/refunds 1.00x whereas Polymarket settles 50-50 at $0.50).
    p_void_shrink = 0.0
    if sp_u == "TENNIS" and mk_u == "MONEYLINE":
        p_void_shrink = 0.015 if lim_u >= 500.0 else 0.025
        p_yes_sharp = (1.0 - p_void_shrink) * p_yes_sharp + p_void_shrink * 0.50
    # PCL-116 + Colab NB04: `p_yes_sharp` is exact Shin-devigged (`devig_shin_probabilities`),
    # preventing both multiplicative favorite underpricing and Power-method tail overshoot.
    hw = 0.002 if lim_u >= 500.0 else 0.004
    extra: Dict[str, Any] = {
        "sport": sp_u,
        "league": str(league_name or sp_u)[:48],
        "market_kind": mk_u,
        "devig_method": "shin",
        "pinnacle_matchup_id": str(pinnacle_matchup_id),
        "pinnacle_odds_yes": float(pinnacle_odds_yes),
        "pinnacle_odds_no": float(pinnacle_odds_no),
        "pinnacle_vig": round(vig, 5),
        "pinnacle_limit_usd": round(lim_u, 2),
        "p_yes_fair": round(p_yes_sharp, 5),
        "tte_days": round(sf(tte_days), 4),
    }
    if p_void_shrink > 0.0:
        extra["void_shrinkage_rate"] = round(p_void_shrink, 4)
    if game_start_ts > 0.0:
        extra["game_start_ts"] = round(float(game_start_ts), 1)
    if line_points is not None:
        extra["line_points"] = round(float(line_points), 2)
    return _score_taker_or_maker_candidate(
        track="T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        sub_engine=f"PIN_{sp_u}_{mk_u}",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"PIN:{sp_u}:{date_tag}:{event_id}",
        factor_key=f"PIN_{sp_u}:{event_id}",
        question=question,
        p_yes_lo=max(0.01, p_yes_sharp - hw),
        p_yes_hi=min(0.99, p_yes_sharp + hw),
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="sports",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=900.0,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=max(0.014, hw * 1.15),
        allow_taker=False,
        max_spread=0.08,
        extra_fields=extra,
    )


_PINNACLE_SOCCER_KNOCKOUT_TRAP_PHRASES: Tuple[str, ...] = (
    "advance",
    "qualify",
    "to progress",
    "next round",
    "lift the trophy",
    "win the cup",
    "win the final",
    "win the tournament",
    "extra time",
    "penalties",
    "penalty shootout",
    "1st half",
    "first half",
    "2nd half",
    "second half",
)


def evaluate_t10b_pinnacle_soccer_3way_and_total_maker(
    *,
    market_kind: str,  # "SOCCER_3WAY_ML" | "TOTAL" | "SPREAD"
    league_name: str,
    date_tag: str,
    event_id: str,
    market_id: str,
    question: str,
    pinnacle_matchup_id: str,
    pinnacle_limit_usd: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    tte_days: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    target_outcome: str = "",  # "HOME" | "DRAW" | "AWAY" for SOCCER_3WAY_ML
    pinnacle_odds_home: Optional[float] = None,
    pinnacle_odds_draw: Optional[float] = None,
    pinnacle_odds_away: Optional[float] = None,
    pinnacle_odds_yes: Optional[float] = None,
    pinnacle_odds_no: Optional[float] = None,
    line_points: Optional[float] = None,
    event_title: str = "",
    is_live: bool = False,
    game_start_ts: float = 0.0,
    now_ts: float = 0.0,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_limit_usd: float = 250.0,
    max_vig: float = 0.075,
    min_maker_edge: float = 0.025,
    max_edge_sanity: float = 0.18,
    max_tte_days: float = 10.0,
) -> Optional[Dict[str, Any]]:
    """
    `T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER` (PCL-116) — Compact Pinnacle Global Soccer
    (`sports/29/matchups?withSpecials=false` + `markets/straight?primaryOnly=true`) 90-minute
    regulation 3-Way Moneyline (`HOME` / `DRAW` / `AWAY`) and strict `.5`-hook Total / Handicap
    `0%`-fee `POST_ONLY_MAKER` shadow strategy.
    Enforces exact 90m regulation settlement parity (rejects advance/qualify/extra-time/cup-tie
    ambiguities and integer/quarter push lines).
    """
    mk_u = str(market_kind or "").strip().upper()
    if mk_u not in ("SOCCER_3WAY_ML", "TOTAL", "SPREAD"):
        return None
    if is_live:
        return None
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or str(uma_status or "").strip().lower() == "disputed":
        return None
    if not (0.002 <= sf(tte_days, -1.0) <= float(max_tte_days)):
        return None
    if game_start_ts > 0.0 and now_ts > 0.0 and (float(game_start_ts) - float(now_ts)) < 180.0:
        return None
    ql = str(question or "").lower()
    etl = str(event_title or "").lower()
    comb_l = f"{ql} {etl}"
    if any(p in comb_l for p in _PINNACLE_PROP_TRAP_PHRASES):
        return None
    if any(p in comb_l for p in _PINNACLE_SOCCER_KNOCKOUT_TRAP_PHRASES):
        return None
    lim_u = sf(pinnacle_limit_usd, 0.0)
    if lim_u < float(min_limit_usd) - 1e-9:
        return None

    extra: Dict[str, Any] = {
        "sport": "SOCCER",
        "league": str(league_name or "SOCCER")[:48],
        "market_kind": mk_u,
        "pinnacle_matchup_id": str(pinnacle_matchup_id),
        "pinnacle_limit_usd": round(lim_u, 2),
        "tte_days": round(sf(tte_days), 4),
    }
    if mk_u == "SOCCER_3WAY_ML":
        tout_u = str(target_outcome or "").strip().upper()
        if tout_u not in ("HOME", "DRAW", "AWAY"):
            return None
        ph = american_odds_to_implied_prob(sf(pinnacle_odds_home, 0.0))
        pd = american_odds_to_implied_prob(sf(pinnacle_odds_draw, 0.0))
        pa = american_odds_to_implied_prob(sf(pinnacle_odds_away, 0.0))
        if ph is None or pd is None or pa is None:
            return None
        vig = (ph + pd + pa) - 1.0
        if vig < -0.01 or vig > float(max_vig) + 1e-9:
            return None
        dv3 = devig_power_probabilities((ph, pd, pa), max_overround=float(max_vig))
        if dv3 is None or len(dv3) != 3:
            return None
        idx_map = {"HOME": 0, "DRAW": 1, "AWAY": 2}
        p_yes_sharp = float(dv3[idx_map[tout_u]])
        extra["target_outcome"] = tout_u
        extra["pinnacle_odds_home"] = float(sf(pinnacle_odds_home))
        extra["pinnacle_odds_draw"] = float(sf(pinnacle_odds_draw))
        extra["pinnacle_odds_away"] = float(sf(pinnacle_odds_away))
    else:
        if line_points is None:
            return None
        lp = sf(line_points, 0.0)
        # Strict `.5`-hook only (rejects integer `2.0`/`3.0` and quarter Asian `2.25`/`2.75` lines)
        if abs((abs(lp) * 2.0) - round(abs(lp) * 2.0)) > 1e-6 or int(round(abs(lp) * 2.0)) % 2 == 0:
            return None
        py = american_odds_to_implied_prob(sf(pinnacle_odds_yes, 0.0))
        pn = american_odds_to_implied_prob(sf(pinnacle_odds_no, 0.0))
        if py is None or pn is None:
            return None
        vig = (py + pn) - 1.0
        if vig < -0.01 or vig > float(max_vig) + 1e-9:
            return None
        dv2 = devig_power_probabilities((py, pn), max_overround=float(max_vig))
        if dv2 is None or len(dv2) != 2:
            return None
        p_yes_sharp = float(dv2[0])
        extra["line_points"] = round(float(lp), 2)
        extra["pinnacle_odds_yes"] = float(sf(pinnacle_odds_yes))
        extra["pinnacle_odds_no"] = float(sf(pinnacle_odds_no))

    if not (0.06 <= p_yes_sharp <= 0.94):
        return None
    hw = 0.002 if lim_u >= 1000.0 else 0.0035
    extra["pinnacle_vig"] = round(vig, 5)
    extra["p_yes_fair"] = round(p_yes_sharp, 5)
    if game_start_ts > 0.0:
        extra["game_start_ts"] = round(float(game_start_ts), 1)
    return _score_taker_or_maker_candidate(
        track="T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        sub_engine=f"PINSOC_{mk_u}",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"PIN_SOC:{date_tag}:{event_id}",
        factor_key=f"PIN_SOCCER:{event_id}",
        question=question,
        p_yes_lo=max(0.01, p_yes_sharp - hw),
        p_yes_hi=min(0.99, p_yes_sharp + hw),
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="sports",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=900.0,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=max(0.014, hw * 1.15),
        allow_taker=False,
        max_spread=0.08,
        extra_fields=extra,
    )


def evaluate_t10c_kalshi_longtail_lowfee_oracle(
    *,
    sub_domain: str,  # "CENTRAL_BANK" | "AWARDS" | "MACRO_EXT" | "AI_MODEL" | "ESPORTS_VAL" | "MENTIONS"
    series_ticker: str,
    date_tag: str,
    event_id: str,
    market_id: str,
    question: str,
    kalshi_ticker: str,
    kalshi_yes_bid: float,
    kalshi_yes_ask: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    tte_days: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    game_start_ts: float = 0.0,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.028,
    max_kalshi_spread: float = 0.065,
    max_edge_sanity: float = 0.22,
    max_tte_days: float = 65.0,
) -> Optional[Dict[str, Any]]:
    """
    `T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE` (PCL-109 Wave-9) — Unlocks verified open tight-spread
    Kalshi v2 series outside the original 74 across low-fee (`0%–1%`) Polymarket verticals:
    non-Fed Central Banks (BoC/BoE/ECB/BoJ/RBA/Banxico/BCB/RBNZ), Awards (TIME/Game Awards/
    Oscars/Heisman), extended Macro (`KXPAYROLLS`/`KXPCECORE`/`KXRECSSNBER`/`KXRATECUT`),
    AI models (`KXTOPAI`), and Valorant esports (`KXVALORANTGAME`). Strict `0%` maker only.
    """
    dom_u = str(sub_domain or "").strip().upper()
    if dom_u not in _T10C_ALLOWED_DOMAINS:
        return None
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or str(uma_status or "").strip().lower() == "disputed":
        return None
    if not (0.01 <= sf(tte_days, -1.0) <= float(max_tte_days)):
        return None
    kb, ka = sf(kalshi_yes_bid, -1.0), sf(kalshi_yes_ask, -1.0)
    if not (0.03 <= kb < ka <= 0.97) or (ka - kb) > float(max_kalshi_spread) + 1e-9:
        return None
    k_mid = 0.5 * (kb + ka)
    k_sp = ka - kb
    hw = max(0.008, 0.30 * k_sp)
    cat_map = {
        "CENTRAL_BANK": "economics",
        "MACRO_EXT": "economics",
        "AWARDS": "culture",
        "MENTIONS": "mentions",
        "AI_MODEL": "tech",
        "ESPORTS_VAL": "sports",
    }
    extra: Dict[str, Any] = {
        "sub_domain": dom_u,
        "series_ticker": str(series_ticker or "").upper(),
        "kalshi_ticker": str(kalshi_ticker),
        "kalshi_mid": round(k_mid, 5),
        "kalshi_spread": round(k_sp, 4),
        "p_yes_fair": round(k_mid, 5),
        "tte_days": round(sf(tte_days), 3),
        "volume_usd": round(float(volume_usd), 2),
    }
    if game_start_ts > 0.0:
        extra["game_start_ts"] = round(float(game_start_ts), 1)
    return _score_taker_or_maker_candidate(
        track="T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        sub_engine=f"KW9_{dom_u}",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"KW9:{dom_u}:{date_tag}:{event_id}",
        factor_key=f"KW9_{dom_u}:{event_id}",
        question=question,
        p_yes_lo=max(0.01, k_mid - hw),
        p_yes_hi=min(0.99, k_mid + hw),
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category=cat_map.get(dom_u, "economics"),
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=900.0,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=0.022,
        allow_taker=False,
        max_spread=0.08,
        extra_fields=extra,
    )


def evaluate_t11g_weather_cli_vs_metar_basis_arb(
    *,
    station_code: str,
    date_tag: str,
    event_id: str,
    market_id: str,
    question: str,
    strike_f: float,
    kalshi_ticker: str,
    kalshi_cli_yes_bid: float,
    kalshi_cli_yes_ask: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    tte_hours: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    metar_obs_max_f: Optional[float] = None,
    metar_has_maintenance: bool = False,
    is_upper_tail_cumulative: bool = True,
    cli_basis_prob_discount: float = 0.015,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.030,
    max_kalshi_spread: float = 0.07,
    max_no_entry_px: float = 0.91,
    min_no_entry_px: float = 0.18,
) -> Optional[Dict[str, Any]]:
    """
    `T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE` (PCL-109 Wave-9) — Exploits strict first-order
    stochastic dominance between Kalshi's NWS `CLI` (1-min instantaneous peak) and Polymarket's
    routine `:53` hourly METAR resolution source: because `:53` obs are a subset of the continuous
    daily peak, `CLI_max >= METAR_:53_max`, hence `P(METAR_:53 >= K) <= P(CLI >= K)` for upper-tail
    cumulative thresholds (`"K°F or higher"`). Flips the historical `T5B | WEATHER` basis loss
    into a `NO`-only `0%`-fee `POST_ONLY_MAKER` edge whenever Polymarket prices its upper tail
    *above* Kalshi's tight `CLI` ask (vetoing `KMIA`/`HKO`, ASOS `$` maintenance, `>91c` tails,
    and any station whose observed METAR max is within `1.5°F` of `strike_f`).
    """
    st_u = str(station_code or "").strip().upper()
    if not st_u or st_u in ("KMIA", "HKO") or metar_has_maintenance:
        return None
    if not is_upper_tail_cumulative:
        return None
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or str(uma_status or "").strip().lower() == "disputed":
        return None
    if not (0.5 <= sf(tte_hours, -1.0) <= 60.0):
        return None
    if metar_obs_max_f is not None and sf(metar_obs_max_f, -999.0) >= float(strike_f) - 1.5:
        return None
    kb, ka = sf(kalshi_cli_yes_bid, -1.0), sf(kalshi_cli_yes_ask, -1.0)
    if not (0.02 <= kb < ka <= 0.90) or (ka - kb) > float(max_kalshi_spread) + 1e-9:
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    # Conservative basis discount capped `[0.0, 0.035]`, and require raw PM mid strictly > Kalshi CLI mid
    disc = max(0.0, min(0.035, sf(cli_basis_prob_discount, 0.0)))
    k_mid = 0.5 * (kb + ka)
    if yes_book.midpoint <= k_mid + 0.010:
        return None
    # Upper-bound on true `P(METAR_:53 >= K)` uses conservative Kalshi `ask` minus shrunk discount
    p_yes_upper = max(0.01, min(0.95, ka - disc))
    p_yes_lo = max(0.01, p_yes_upper - 0.02)
    cand = _score_taker_or_maker_candidate(
        track="T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE",
        sub_engine="CLI_METAR_DOMINANCE_NO",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"CLIMETAR:{st_u}:{date_tag}",
        factor_key=f"WX_CLIMETAR:{st_u}",
        question=question,
        p_yes_lo=p_yes_lo,
        p_yes_hi=p_yes_upper,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="weather",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=0.25,
        quote_ttl_sec=600.0,
        max_single_clip_pct=0.025,
        prob_uncertainty_se=0.025,
        allow_taker=False,
        max_spread=0.09,
        extra_fields={
            "station_code": st_u,
            "strike_f": round(float(strike_f), 1),
            "kalshi_ticker": str(kalshi_ticker),
            "kalshi_cli_yes_bid": round(kb, 4),
            "kalshi_cli_yes_ask": round(ka, 4),
            "cli_basis_prob_discount": round(disc, 4),
            "metar_obs_max_f": (round(float(metar_obs_max_f), 2) if metar_obs_max_f is not None else None),
            "p_yes_fair": round(p_yes_upper, 5),
            "tte_days": round(sf(tte_hours) / 24.0, 3),
        },
    )
    if cand is None:
        return None
    # Strictly NO-only (stochastic dominance only bounds upper tail from ABOVE!) & block steamroller tails
    if str(cand.get("side") or "").upper() != "NO":
        return None
    lim_px = sf(cand.get("limit_px", cand.get("entry_px")), 0.0)
    if not (float(min_no_entry_px) <= lim_px <= float(max_no_entry_px)):
        return None
    return cand


def _logit_clipped(p: float, eps: float = 0.01) -> float:
    pc = max(eps, min(1.0 - eps, float(p)))
    return math.log(pc / (1.0 - pc))


def _sigmoid(x: float) -> float:
    if x >= 35.0:
        return 1.0
    if x <= -35.0:
        return 0.0
    return 1.0 / (1.0 + math.exp(-x))


def evaluate_t12c_meta_ensemble_consensus(
    *,
    event_id: str,
    market_id: str,
    question: str,
    date_tag: str,
    family_views: Mapping[str, Tuple[float, float]],  # oracle_family -> (p_yes, weight)
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    category: str = "other",
    tte_days: float = 1.0,
    game_start_ts: float = 0.0,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_families: int = 2,
    min_family_edge: float = 0.015,
    max_family_dispersion: float = 0.20,
    min_maker_edge: float = 0.030,
    max_edge_sanity: float = 0.22,
    allow_steamroller_tails: bool = False,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """
    `T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK` (PCL-109 Wave-9, `0` HTTP calls!) —
    Combines fair probabilities grouped by *independent* `oracle_family` via weighted Bayesian
    log-odds pooling (`logit(p_meta) = sum(w_f * logit(p_f)) / sum(w_f)`).
    Emits a `0%`-fee `POST_ONLY_MAKER` candidate ONLY when `>= 2` orthogonal families agree
    unanimously on the same side relative to market mid with **zero contradicting family**
    (directly preventing intra-fleet contradictions like `T4G YES` vs `T8A NO` on `GTRN_7666253`).
    Returns `(candidate_or_None, reason_code)`.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or str(uma_status or "").strip().lower() == "disputed":
        return None, "blocked_market"
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None, "empty_book"
    clean: List[Tuple[str, float, float]] = []
    for fam, pair in (family_views or {}).items():
        if not fam or not isinstance(pair, (tuple, list)) or len(pair) < 2:
            continue
        pf = sf(pair[0], -1.0)
        wf = sf(pair[1], 0.0)
        if 0.005 <= pf <= 0.995 and wf > 0.0:
            clean.append((str(fam), pf, wf))
    if len(clean) < int(min_families):
        return None, "lt_min_families"
    mid_y = yes_book.midpoint
    yes_votes = [x for x in clean if (x[1] - mid_y) >= float(min_family_edge)]
    no_votes = [x for x in clean if (mid_y - x[1]) >= float(min_family_edge)]
    if yes_votes and no_votes:
        return None, "contradiction_veto"
    if len(yes_votes) < int(min_families) and len(no_votes) < int(min_families):
        return None, "insufficient_unanimous_votes"
    active = yes_votes if len(yes_votes) >= int(min_families) else no_votes
    ps = sorted(x[1] for x in active)
    disp = ps[-1] - ps[0]
    if disp > float(max_family_dispersion) + 1e-9:
        return None, "high_dispersion"
    w_sum = sum(x[2] for x in active)
    if w_sum <= 0.0:
        return None, "zero_weight"
    p_meta = _sigmoid(sum(x[2] * _logit_clipped(x[1]) for x in active) / w_sum)
    p_med = ps[len(ps) // 2] if (len(ps) % 2 == 1) else 0.5 * (ps[len(ps) // 2 - 1] + ps[len(ps) // 2])
    if not allow_steamroller_tails and not (0.12 <= p_meta <= 0.88):
        return None, "tail_steamroller_veto"
    hw = max(0.008, 0.35 * disp)
    p_lo = max(0.01, min(p_meta, p_med) - hw)
    p_hi = min(0.99, max(p_meta, p_med) + hw)
    fams_sorted = sorted(x[0] for x in active)
    extra: Dict[str, Any] = {
        "oracle_families": fams_sorted,
        "n_families": len(active),
        "family_dispersion": round(disp, 5),
        "p_yes_meta": round(p_meta, 5),
        "p_yes_median": round(p_med, 5),
        "p_yes_fair": round(p_meta, 5),
        "tte_days": round(sf(tte_days, 1.0), 3),
    }
    if game_start_ts > 0.0:
        extra["game_start_ts"] = round(float(game_start_ts), 1)
    cand = _score_taker_or_maker_candidate(
        track="T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
        sub_engine=f"META_{len(active)}FAM_" + ("YES" if active is yes_votes else "NO"),
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"META:{date_tag}:{event_id}",
        factor_key=f"META_ENS:{event_id}",
        question=question,
        p_yes_lo=p_lo,
        p_yes_hi=p_hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category=str(category or "other"),
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=600.0,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=max(0.015, hw),
        allow_taker=False,
        max_spread=0.08,
        extra_fields=extra,
    )
    if cand is None:
        return None, "no_maker_edge"
    return cand, "ok"


# ---------------------------------------------------------------------------
# PCL-115 Shadow-Only Expansion Evaluators (Zero Live Emission / Isolated Graduation)
# ---------------------------------------------------------------------------

def evaluate_t9j_equity_commodity_barrier_shadow(
    *,
    asset: str,
    factor_bucket: str,
    event_id: str,
    market_id: str,
    question: str,
    expiry_date_tag: str,
    spot: float,
    strike: float,
    iv_annual: float,
    tte_days: float,
    direction: str,  # "UP" | "DOWN"
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    now_ts: float = 0.0,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.045,
    max_edge_sanity: float = 0.22,
    check_weekend_hours: bool = True,
) -> Optional[Dict[str, Any]]:
    """
    PCL-115 Shadow-Only (`T9J` weekly touch-barrier companion):
    Prices single-strike equity/commodity one-touch barrier contracts (`hit`/`reach`/`dip`) using
    exact continuous reflection math (`lognormal_barrier_hit_prob(..., is_expiry_digital=False)`)
    across `[0.92 * iv, 1.00 * iv, 1.08 * iv]` + `±1.5c` band pad, strictly `0%`-fee `POST_ONLY_MAKER`
    in belly `$0.18–$0.85`. Reuses the 15 already-polled Yahoo/CBOE vol tickers (`0` new HTTP calls).
    Always stamps `shadow_experiment_only=True`; callers MUST never emit live signals or overwrite
    `barbell_live_fair_probs.json`.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or str(uma_status or "").strip().lower() == "disputed":
        return None
    dir_u = str(direction or "").strip().upper()
    if dir_u not in ("UP", "DOWN"):
        return None
    ql = str(question or "").lower()
    if any(w in ql for w in ("all-time high", "all time high", "earnings")):
        return None
    if check_weekend_hours and _is_equity_commodity_weekend_closed(now_ts):
        return None
    spot_f = sf(spot, 0.0)
    strike_f = sf(strike, 0.0)
    iv_f = sf(iv_annual, 0.0)
    tte_f = sf(tte_days, -1.0)
    if spot_f <= 0.0 or strike_f <= 0.0 or not (0.05 <= iv_f <= 3.0):
        return None
    if not (0.5 <= tte_f <= 14.0) or float(volume_usd) < 500.0:
        return None
    # Strictly OTM touch barriers (already-touched barriers belong to R0 clinch locks)
    if dir_u == "UP" and spot_f >= strike_f * 0.992:
        return None
    if dir_u == "DOWN" and spot_f <= strike_f * 1.008:
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    if not (0.18 <= yes_book.midpoint <= 0.85):
        return None

    p_lo_iv = lognormal_barrier_hit_prob(
        spot=spot_f, strike=strike_f, iv_annual=iv_f * 0.92, tte_days=tte_f,
        direction=dir_u, is_expiry_digital=False, vol_safety_mult=1.0,
    )
    p_mid = lognormal_barrier_hit_prob(
        spot=spot_f, strike=strike_f, iv_annual=iv_f, tte_days=tte_f,
        direction=dir_u, is_expiry_digital=False, vol_safety_mult=1.0,
    )
    p_hi_iv = lognormal_barrier_hit_prob(
        spot=spot_f, strike=strike_f, iv_annual=iv_f * 1.08, tte_days=tte_f,
        direction=dir_u, is_expiry_digital=False, vol_safety_mult=1.0,
    )
    p_yes_lo = max(0.01, min(p_mid, p_lo_iv, p_hi_iv) - 0.015)
    p_yes_hi = min(0.99, max(p_mid, p_lo_iv, p_hi_iv) + 0.015)
    au = str(asset or "EQ").strip().upper()
    fb = str(factor_bucket or "EQUITY_INDEX").strip().upper()
    return _score_taker_or_maker_candidate(
        track="T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
        sub_engine="EQ_ONETOUCH_BARRIER_SHADOW",
        market_id=market_id,
        event_id=event_id,
        cluster_id=f"EQBAR:{fb}:{expiry_date_tag or event_id}",
        factor_key=f"MACRO_{fb}:{au}",
        question=question,
        p_yes_lo=p_yes_lo,
        p_yes_hi=p_yes_hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="finance",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        min_taker_edge=0.99,
        max_edge_sanity=max_edge_sanity,
        quote_ttl_sec=600.0,
        max_single_clip_pct=0.028,
        prob_uncertainty_se=0.030,
        allow_taker=False,
        max_spread=0.07,
        extra_fields={
            "shadow_experiment_only": True,
            "barrier_detail": f"{fb}_{au}_{dir_u}",
            "asset": au,
            "factor_bucket": fb,
            "spot": round(spot_f, 4),
            "strike": round(strike_f, 4),
            "iv_annual": round(iv_f, 4),
            "p_yes_fair": round(p_mid, 5),
            "tte_days": round(tte_f, 3),
            "volume_usd": round(float(volume_usd), 2),
        },
    )


_PCL115_SUBPERIOD_BAD_RE = re.compile(
    r"\b(?:1st|2nd|3rd|4th|first|second|third|fourth)\s*(?:half|quarter|period|inning|set|map|qtr)|"
    r"\b(?:1h|2h|1q|2q|3q|4q|q1|q2|q3|q4|f5|halftime|overtime|ot\s+yes|in\s+regulation|both\s+teams\s+to\s+score)\b",
    re.I,
)
_PCL115_PROP_BAD_RE = re.compile(
    r"\b(?:points\s+by|rebounds|assists|touchdown|passing\s+yards|rushing\s+yards|receiving\s+yards|"
    r"strikeouts|home\s+run|3-?pointers|steals|blocks|saves|shots\s+on\s+goal|goals\s+by|mvp|player)\b",
    re.I,
)
_PCL115_TOTAL_RE = re.compile(r"(?:o/u|over/under|totals?|total\s+points|total\s+goals)\s*:?\s*(\d+(?:\.\d+)?)", re.I)
_PCL115_SPREAD_RE = re.compile(r"spread\s*:\s*([A-Za-z0-9 .'\-&]+?)\s*\(([+-]?\d+(?:\.\d+)?)\)", re.I)


def _pcl115_norm_name(txt: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9\s]+", " ", str(txt or "").lower()).split())


def _pcl115_is_half_hook(line_val: float) -> bool:
    return abs(abs(float(line_val) * 2.0) - round(abs(float(line_val) * 2.0))) < 1e-6 and (
        abs(float(line_val) - round(float(line_val))) > 0.40
    )


def evaluate_post_clinch_espn_bond_998_shadow(
    espn_games: Sequence[Mapping[str, Any]],
    sport_events: Sequence[Mapping[str, Any]],
    books: Mapping[str, L2BookSnapshot],
    *,
    now_ts: float,
    final_seen_ts: Mapping[str, float],
    match_game_fn: Any,
    resolve_pol_fn: Any,
    parse_json_list_fn: Any,
    extract_tokens_fn: Any,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    headroom_fn: Any = None,
    max_maker_px: float = 0.998,
    min_edge_bps: float = 20.0,
    min_final_confirm_sec: float = 150.0,
    max_lockup_sec: float = 14400.0,
    max_opp_bid: float = 0.005,
) -> List[Dict[str, Any]]:
    """
    PCL-115 Tier-2 Shadow-Only (`<4h` Post-Clinch `BOND1` Locks via `espn_games`, `$0.998` ceiling):
    Uses already-polled official ESPN `STATUS_FINAL` games (`0` new HTTP calls; `pinnacle_lines` is
    strictly pre-game and never used for post-clinch confirmation) with `>= 150s` sustained FINAL
    confirmation against stat corrections, `abs(margin) >= 2`, `|pm_gs - gs_ts| <= 2700s`,
    `rem_tte <= 14400s` (`<4h`), complement-book veto (`opp_bid <= 0.005`), and covers moneyline,
    `.5` totals, and `.5` point spreads. Emits `0%`-fee `POST_ONLY_MAKER` shadow candidates tagged
    `shadow_experiment_only=True` under `R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND`.
    """
    if not espn_games or not sport_events:
        return []
    out: List[Dict[str, Any]] = []
    seen_mids: set[str] = set()
    allowed_leagues = ("NBA", "NFL", "NHL", "MLB", "NCAAB", "NCAAW", "CFB")

    for g in espn_games:
        if str(g.get("game_state") or "").upper() != "FINAL" or bool(g.get("three_way")):
            continue
        lg = str(g.get("league") or "").upper()
        if lg not in allowed_leagues:
            continue
        gid = str(g.get("event_id") or g.get("id") or "")
        first_fin = sf(final_seen_ts.get(f"{lg}:{gid}") if gid else 0.0, 0.0)
        if first_fin <= 0.0 or (float(now_ts) - first_fin) < float(min_final_confirm_sec):
            continue
        gs_ts = sf(g.get("start_ts"), 0.0)
        if gs_ts <= 0.0 or (float(now_ts) - gs_ts) < 2.0 * 3600.0 or (float(now_ts) - gs_ts) > 36.0 * 3600.0:
            continue
        if g.get("home_score") is None or g.get("away_score") is None:
            continue
        hs, as_ = int(g["home_score"]), int(g["away_score"])
        if abs(hs - as_) < 2:
            continue

        h_names = {
            _pcl115_norm_name(x)
            for x in [g.get("home_short"), g.get("home_name"), *(g.get("home_aliases") or ())]
            if _pcl115_norm_name(x)
        }
        a_names = {
            _pcl115_norm_name(x)
            for x in [g.get("away_short"), g.get("away_name"), *(g.get("away_aliases") or ())]
            if _pcl115_norm_name(x)
        }
        for ev in sport_events:
            if not isinstance(ev, Mapping) or not match_game_fn(str(ev.get("title") or ""), g):
                continue
            eid = str(ev.get("id") or "")
            for m in (ev.get("markets") or ()):
                if not isinstance(m, Mapping) or m.get("closed"):
                    continue
                if str(m.get("umaResolutionStatus") or "").strip().lower() == "disputed":
                    continue
                mid = str(m.get("id") or "")
                if not mid or mid in seen_mids or mid in FROZEN_KMIA_MARKET_IDS:
                    continue
                q = str(m.get("question") or "").strip()
                if not q or _PCL115_SUBPERIOD_BAD_RE.search(q) or _PCL115_PROP_BAD_RE.search(q):
                    continue
                pm_gs = parse_iso_ts(m.get("gameStartTime"))
                if pm_gs <= 0.0 or abs(pm_gs - gs_ts) > 2700.0:
                    continue
                end_ts = parse_iso_ts(m.get("endDate"))
                if end_ts > 0.0:
                    rem_tte = end_ts - float(now_ts)
                    if rem_tte > float(max_lockup_sec):
                        continue
                smt = str(m.get("sportsMarketType") or "").strip().lower()
                outs = [str(x).strip() for x in parse_json_list_fn(m.get("outcomes"))]
                yt, nt = extract_tokens_fn(m)
                if len(outs) != 2 or not yt or not nt:
                    continue

                win_side = ""
                mkt_kind = ""
                ql = q.lower()
                if (
                    smt == "moneyline"
                    and " vs" in ql
                    and "o/u" not in ql
                    and "spread" not in ql
                    and outs[0].lower() not in ("yes", "no", "over", "under")
                ):
                    pol = resolve_pol_fn(
                        outcomes=outs, question=q,
                        home_short=str(g.get("home_short") or ""), home_name=str(g.get("home_name") or ""),
                        away_short=str(g.get("away_short") or ""), away_name=str(g.get("away_name") or ""),
                        p_home=0.80, p_away=0.20,
                        home_aliases=g.get("home_aliases"), away_aliases=g.get("away_aliases"),
                        three_way=False,
                    )
                    if pol is not None:
                        out0_is_home = pol[0] > 0.5
                        win_side = "YES" if (out0_is_home == (hs > as_)) else "NO"
                        mkt_kind = "ML"
                elif smt == "totals" and lg != "MLB" and outs[0].lower() == "over" and outs[1].lower() == "under":
                    if ":" in q and not ql.startswith(("totals:", "total:", "over/under:")):
                        continue
                    qn_tot = f" {_pcl115_norm_name(q)} "
                    if any(len(tn) >= 3 and f" {tn} " in qn_tot for tn in (h_names | a_names)):
                        continue
                    mt = _PCL115_TOTAL_RE.search(q)
                    if mt:
                        ln = sf(mt.group(1), 0.0)
                        tot_pts = hs + as_
                        if _pcl115_is_half_hook(ln) and abs(tot_pts - ln) >= 2.0:
                            win_side = "YES" if tot_pts > ln else "NO"
                            mkt_kind = "TOTAL"
                elif smt == "spreads" and lg != "MLB":
                    ms = _PCL115_SPREAD_RE.search(q)
                    if ms:
                        t_raw = _pcl115_norm_name(ms.group(1))
                        sp_ln = sf(ms.group(2), 0.0)
                        if t_raw and _pcl115_is_half_hook(sp_ln):
                            is_h = any(t_raw == hn or (len(t_raw) >= 4 and (t_raw in hn or hn in t_raw)) for hn in h_names)
                            is_a = any(t_raw == an or (len(t_raw) >= 4 and (t_raw in an or an in t_raw)) for an in a_names)
                            if is_h != is_a:
                                team_adj = ((hs - as_) if is_h else (as_ - hs)) + sp_ln
                                if abs(team_adj) >= 2.0:
                                    # Match outcomes[0] to named team (or "Yes")
                                    o0_n = _pcl115_norm_name(outs[0])
                                    o0_matches = (
                                        o0_n == "yes"
                                        or any(o0_n == x or (len(o0_n) >= 4 and (o0_n in x or x in o0_n)) for x in (h_names if is_h else a_names))
                                    )
                                    o1_n = _pcl115_norm_name(outs[1])
                                    o1_matches = (
                                        o1_n == "no"
                                        or any(o1_n == x or (len(o1_n) >= 4 and (o1_n in x or x in o1_n)) for x in (a_names if is_h else h_names))
                                    )
                                    if o0_matches and o1_matches:
                                        win_side = "YES" if team_adj > 0.0 else "NO"
                                        mkt_kind = "SPREAD"

                if not win_side:
                    continue
                win_tok = yt if win_side == "YES" else nt
                opp_tok = nt if win_side == "YES" else yt
                wb = books.get(win_tok)
                ob = books.get(opp_tok)
                if wb is None or not wb.bids or not wb.asks:
                    continue
                # Double-verification safeguard: complement bid must already reflect near-zero probability
                if ob is not None and ob.bids and float(ob.best_bid) > float(max_opp_bid) + 1e-9:
                    continue
                if float(wb.best_bid) < 0.90:
                    continue
                tick_u = 0.001 if (wb.best_bid >= 0.96 or wb.best_ask >= 0.96) else 0.01
                if float(wb.best_ask) <= float(max_maker_px) + 1e-9:
                    lim_px = round(min(float(max_maker_px), max(float(wb.best_bid), float(wb.best_ask) - tick_u)), 4)
                else:
                    lim_px = round(min(float(max_maker_px), float(wb.best_bid)), 4)
                if lim_px <= 0.90 or lim_px >= float(wb.best_ask) - 1e-9 or lim_px > float(max_maker_px) + 1e-9:
                    continue
                edge_bps = (1.0 - lim_px) * 10000.0
                if edge_bps < float(min_edge_bps) - 1e-6:
                    continue
                fkey = f"R0_FINAL_998:{lg}:{gid or eid}"
                hr = headroom_fn(fkey) if callable(headroom_fn) else None
                cap_u = float(nav_usd) * 0.15
                if hr is not None:
                    cap_u = min(cap_u, max(0.0, float(hr)))
                notional = round(min(cap_u, max(0.0, float(nav_usd) * 0.04)), 2)
                if notional < 5.0 * lim_px:
                    continue
                shares = round(notional / lim_px, 4)
                seen_mids.add(mid)
                out.append({
                    "track": "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
                    "track_id": "R0_31_OFFICIAL_FINAL_SCOREBOARD_SETTLEMENT_BOND",
                    "sub_engine": "ESPN_POST_FINAL_BOND_998_SHADOW",
                    "shadow_experiment_only": True,
                    "r0_structure": "SINGLE_LEG_LOCK",
                    "execution_mode": "POST_ONLY_MAKER",
                    "market_id": mid,
                    "condition_id": str(m.get("conditionId") or ""),
                    "event_id": eid,
                    "cluster_id": fkey,
                    "factor_key": fkey,
                    "question": q[:110],
                    "side": win_side,
                    "token_id": win_tok,
                    "neg_risk": bool(m.get("negRisk", False)),
                    "limit_px": lim_px,
                    "entry_px": lim_px,
                    "entry_px_15x": round(min(0.9995, lim_px + 0.002), 5),
                    "shares": shares,
                    "notional_usd": round(shares * lim_px, 4),
                    "p_model": 0.9995,
                    "edge_bps": round(edge_bps, 1),
                    "edge_15x_bps": round(max(0.0, (1.0 - min(0.9995, lim_px + 0.002)) * 10000.0), 1),
                    "fee_type": "zero_fee_maker",
                    "quote_ttl_sec": 900.0,
                    "cancel_on_mid_drop": 0.008,
                    "league": lg,
                    "market_kind": mkt_kind,
                    "final_score": f"{hs}-{as_}",
                    "final_confirm_sec": round(float(now_ts) - first_fin, 1),
                    "end_ts": round(end_ts, 3) if end_ts > 0.0 else 0.0,
                })
    return out


def evaluate_delta_neutral_crypto_smile_pairs(
    candidates: Sequence[Mapping[str, Any]],
    *,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    min_pair_edge_bps: float = 250.0,
    max_net_delta_ratio: float = 0.10,
    max_pair_notional_pct: float = 0.04,
    min_tte_days: float = 0.5,
    max_tte_days: float = 14.0,
    live_mode: bool = False,
    min_pair_budget_usd: Optional[float] = None,
    max_pair_budget_usd: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """
    PCL-115 / Overhaul M3 Delta-Neutral Crypto Smile Pairs (Vertical RV Spreads):
    Pairs an underpriced belly digital leg (`0%`-fee maker anchor at `best_bid`) with an
    opposing-delta hedge leg (realistic conservative L2 ask sweep + canonical fee) on a
    distinct strike of the same `(asset, d_ymd)` expiry, delta-matched via exact BS digital
    spot delta `q2 / q1 = |Delta_1 / Delta_2|` (`ratio in [0.33, 3.0]`, residual normalized
    `|net_delta| <= max_net_delta_ratio`). Reuses already-fetched `deribit_snap` & `crypto_pool`.
    When `live_mode=False` (default PCL-115 shadow-experiment path), emits under
    `T4C_MIDRANGE_DERIBIT_IV_SKEW` with `shadow_experiment_only=True`.
    When `live_mode=True` (Overhaul M3 promoted path), emits under
    `DELTA_NEUTRAL_CRYPTO_SMILE_PAIR` (`BARBELL_DN_SMILE`) with `shadow_experiment_only=False`
    and full per-leg execution metadata (`pair_group_id`, `pair_partner_market_id`, `legs`).
    """
    by_group: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for row in candidates or ():
        if not isinstance(row, Mapping):
            continue
        asset = str(row.get("asset") or "").strip().upper()
        d_ymd = str(row.get("d_ymd") or "").strip()
        dir_u = str(row.get("direction") or "").strip().upper()
        if not asset or not d_ymd or dir_u not in ("UP", "DOWN"):
            continue
        spot = sf(row.get("spot"), 0.0)
        strike = sf(row.get("strike"), 0.0)
        iv_ann = sf(row.get("iv_annual"), 0.0)
        tte_d = sf(row.get("tte_days"), 0.0)
        if spot <= 0.0 or strike <= 0.0 or not (0.10 <= iv_ann <= 4.0) or not (float(min_tte_days) <= tte_d <= float(max_tte_days)):
            continue
        if sf(row.get("volume_usd"), 0.0) < 1500.0:
            continue
        if str(row.get("uma_status") or "").strip().lower() == "disputed":
            continue
        yb = row.get("yes_book")
        nb = row.get("no_book")
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            continue
        if not (yb.bids and yb.asks and nb.bids and nb.asks):
            continue
        if yb.spread > 0.06 or nb.spread > 0.06 or not (0.06 <= yb.midpoint <= 0.94):
            continue
        iv_eff = iv_ann * (0.88 if bool(row.get("is_weekend_utc")) else 1.0)
        t_yr = max(1e-5, tte_d / 365.0)
        denom = iv_eff * math.sqrt(t_yr)
        if denom <= 1e-6:
            continue
        d2 = (math.log(spot / strike) - 0.5 * iv_eff * iv_eff * t_yr) / denom
        pdf_d2 = norm_pdf(d2)
        if pdf_d2 <= 1e-5:
            continue
        delta_yes = (1.0 if dir_u == "UP" else -1.0) * pdf_d2 / (spot * denom)
        p_vals_raw = [
            lognormal_barrier_hit_prob(
                spot=spot, strike=strike, iv_annual=iv_eff * mult, tte_days=tte_d,
                direction=dir_u, is_expiry_digital=True, vol_safety_mult=1.0,
            )
            for mult in (0.93, 1.00, 1.07)
        ]
        # PCL-135: Incorporate damped Deribit Breeden-Litzenberger smile probability (`0.5x / +-2.5c`)
        # when available (`p_bl_yes` already polarity-adjusted for `direction`) and evaluate coherent
        # joint same-expiry volatility scenarios `(0.93, 1.00, 1.07)` instead of contradictory per-leg min.
        raw_p_bl = row.get("p_bl_yes")
        bl_shift = 0.0
        if raw_p_bl is not None and not isinstance(raw_p_bl, bool):
            p_bl_f = sf(raw_p_bl, -1.0)
            if 0.005 <= p_bl_f <= 0.995:
                bl_shift = max(-0.025, min(0.025, 0.5 * (p_bl_f - p_vals_raw[1])))
        p_vals = [max(0.005, min(0.995, pv + bl_shift)) for pv in p_vals_raw]
        p_yes_lo = max(0.01, min(p_vals) - 0.004)
        p_yes_mid = p_vals[1]
        p_yes_hi = min(0.99, max(p_vals) + 0.004)
        rate, exp, _, ft = resolve_canonical_fee_params(
            fees_enabled=row.get("fees_enabled"), fee_type=row.get("fee_type"), category="crypto"
        )
        by_group.setdefault((asset, d_ymd), []).append({
            **dict(row),
            "asset": asset,
            "d_ymd": d_ymd,
            "direction": dir_u,
            "strike": strike,
            "delta_yes": delta_yes,
            "p_yes_scens": tuple(p_vals),
            "p_no_scens": tuple(1.0 - pv for pv in p_vals),
            "p_yes_lo": p_yes_lo,
            "p_yes_mid": p_yes_mid,
            "p_yes_hi": p_yes_hi,
            "fee_rate": rate,
            "fee_exponent": exp,
            "fee_type": ft,
        })

    out: List[Dict[str, Any]] = []
    pair_budget = max(0.0, float(nav_usd) * float(max_pair_notional_pct))
    if max_pair_budget_usd is not None:
        pair_budget = min(pair_budget, max(0.0, float(max_pair_budget_usd)))
    min_budget_floor = float(min_pair_budget_usd) if min_pair_budget_usd is not None else (2.50 if live_mode else 10.0)
    if pair_budget < min_budget_floor:
        return out

    min_leg1_edge = 0.018 if live_mode else 0.022
    for (asset, d_ymd), items in sorted(by_group.items()):
        if len(items) < 2:
            continue
        best_pair: Optional[Tuple[float, Dict[str, Any]]] = None
        # Generate directional leg options `(item, side, signed_delta, p_cons, p_mid_side, p_scens, book, token_id)`
        leg_opts: List[Tuple[Dict[str, Any], str, float, float, float, Tuple[float, ...], L2BookSnapshot, str]] = []
        for it in items:
            leg_opts.append((it, "YES", it["delta_yes"], it["p_yes_lo"], it["p_yes_mid"], it["p_yes_scens"], it["yes_book"], str(it.get("yes_token") or "")))
            leg_opts.append((it, "NO", -it["delta_yes"], max(0.01, 1.0 - it["p_yes_hi"]), 1.0 - it["p_yes_mid"], it["p_no_scens"], it["no_book"], str(it.get("no_token") or "")))

        for i in range(len(leg_opts)):
            it1, s1, d1, pc1, pm1, sc1, bk1, tok1 = leg_opts[i]
            if not tok1:
                continue
            lim1 = float(bk1.best_bid)
            if not (0.10 <= lim1 <= 0.88) or (pc1 - lim1) < min_leg1_edge:
                continue
            for j in range(len(leg_opts)):
                if i == j:
                    continue
                it2, s2, d2_s, pc2, pm2, sc2, bk2, tok2 = leg_opts[j]
                if not tok2 or str(it1.get("market_id")) == str(it2.get("market_id")):
                    continue
                if abs(float(it1["strike"]) - float(it2["strike"])) / max(1e-6, float(it1["strike"])) < 0.005:
                    continue
                if d1 * d2_s >= 0.0:
                    continue  # Must be strictly opposing spot deltas!
                ratio = abs(d1) / max(1e-12, abs(d2_s))
                if not (0.25 <= ratio <= 4.0):
                    continue
                ask2_est, _ = compute_buy_effective_price(
                    float(bk2.best_ask), fee_rate=float(it2["fee_rate"]), fee_exponent=float(it2["fee_exponent"]), is_maker=False
                )
                unit_cost = lim1 + ratio * ask2_est
                if unit_cost <= 0.0:
                    continue
                q1 = round(pair_budget / unit_cost, 3)
                q2 = round(q1 * ratio, 3)
                if q1 < 5.0 or q2 < 5.0:
                    continue
                # Conservative taker L2 sweep on Leg 2 (realistic maker-anchor + taker-hedge cost)
                fill2 = simulate_l2_buy_sweep(
                    bk2, q2 * float(bk2.best_ask) * 1.05,
                    fee_rate=float(it2["fee_rate"]), fee_exponent=float(it2["fee_exponent"]),
                    max_price=min(0.95, float(bk2.best_ask) + 0.02),
                )
                if not fill2.filled or fill2.net_shares < 5.0:
                    continue
                if fill2.net_shares < q2:
                    q2_eff = round(fill2.net_shares, 3)
                    q1_eff = round(q2_eff / ratio, 3)
                    if q1_eff < 5.0:
                        continue
                else:
                    q1_eff, q2_eff = q1, q2
                net_delta_norm = abs(q1_eff * d1 + q2_eff * d2_s) / max(1e-12, q1_eff * abs(d1) + q2_eff * abs(d2_s))
                if net_delta_norm > float(max_net_delta_ratio):
                    continue
                px1_15x = min(0.99, lim1 + 0.004)
                spent_1x = q1_eff * lim1 + q2_eff * float(fill2.eff_px)
                spent_15x = q1_eff * px1_15x + q2_eff * float(fill2.eff_px_15x_stress)
                joint_ev_min = min(q1_eff * sc1[k] + q2_eff * sc2[k] for k in range(len(sc1)))
                ev_joint_cons = max(0.0, joint_ev_min - 0.004 * (q1_eff + q2_eff))
                ev_cons_1x = ev_joint_cons - spent_1x
                ev_cons_15x = ev_joint_cons - spent_15x
                edge_bps_1x = (ev_cons_1x / max(1e-6, spent_1x)) * 10000.0
                edge_bps_15x = (ev_cons_15x / max(1e-6, spent_15x)) * 10000.0
                if edge_bps_1x < float(min_pair_edge_bps) or edge_bps_15x <= 50.0:
                    continue
                k_lo, k_hi = sorted([float(it1["strike"]), float(it2["strike"])])
                m1_id = str(it1.get("market_id") or "")
                m2_id = str(it2.get("market_id") or "")
                pair_key = f"DN_SMILE:{asset}:{d_ymd}:{int(round(k_lo))}_{int(round(k_hi))}"
                pair_group_id = f"{pair_key}:{m1_id}:{m2_id}"
                track_out = "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR" if live_mode else "T4C_MIDRANGE_DERIBIT_IV_SKEW"
                sub_engine_out = "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR_LIVE" if live_mode else "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR_SHADOW"
                rec = {
                    "track": track_out,
                    "track_id": track_out,
                    "sub_engine": sub_engine_out,
                    "shadow_experiment_only": not bool(live_mode),
                    "r0_structure": "MULTI_LEG_BOX",
                    "delta_neutral_pair": True,
                    "pair_group_id": pair_group_id,
                    "pair_partner_market_id": m2_id,
                    "execution_mode": "PAIR_MAKER_ANCHOR_TAKER_HEDGE",
                    "asset": asset,
                    "date_tag": d_ymd,
                    "market_id": m1_id if live_mode else f"{m1_id}+{m2_id}",
                    "condition_id": str(it1.get("condition_id") or ""),
                    "event_id": str(it1.get("event_id") or m1_id),
                    "cluster_id": f"DN_SMILE:{asset}:{d_ymd}",
                    "factor_key": f"DN_SMILE:{asset}:{d_ymd}",
                    "pair_key": pair_key,
                    "question": f"DN-Smile {asset} {d_ymd}: {s1}@{int(round(float(it1['strike'])))} vs {s2}@{int(round(float(it2['strike'])))}",
                    "side": s1,
                    "token_id": tok1,
                    "limit_px": round(lim1, 5),
                    "quote_ttl_sec": 120.0 if live_mode else 900.0,
                    "cancel_on_mid_drop": 0.025,
                    "shares": round(q1_eff + q2_eff, 4),
                    "entry_px": round(spent_1x / max(1e-6, q1_eff + q2_eff), 5),
                    "entry_px_15x": round(spent_15x / max(1e-6, q1_eff + q2_eff), 5),
                    "notional_usd": round(spent_1x, 4),
                    "notional_15x_usd": round(spent_15x, 4),
                    "p_model": round((q1_eff * pm1 + q2_eff * pm2) / max(1e-6, q1_eff + q2_eff), 5),
                    "p_side_model": round(pc1, 5),
                    "edge_bps": round(edge_bps_1x, 1),
                    "edge_15x_bps": round(edge_bps_15x, 1),
                    "net_delta_ratio": round(net_delta_norm, 5),
                    "hedge_ratio": round(ratio, 4),
                    "tte_days": round(float(it1["tte_days"]), 3),
                    "end_ts": round(sf(it1.get("end_ts"), sf(it2.get("end_ts"), 0.0)), 3),
                    "fee_rate": float(it2["fee_rate"]),
                    "fee_exponent": float(it2["fee_exponent"]),
                    "fee_type": str(it2["fee_type"]),
                    "legs": [
                        {
                            "market_id": m1_id,
                            "condition_id": str(it1.get("condition_id") or ""),
                            "event_id": str(it1.get("event_id") or m1_id),
                            "question": str(it1.get("question") or "")[:120],
                            "token_id": tok1,
                            "side": s1,
                            "strike": float(it1["strike"]),
                            "shares": round(q1_eff, 4),
                            "entry_px": round(lim1, 5),
                            "limit_px": round(lim1, 5),
                            "entry_px_15x": round(px1_15x, 5),
                            "delta": round(d1, 8),
                            "p_cons": round(pc1, 5),
                            "p_model": round(pm1, 5),
                            "neg_risk": bool(it1.get("neg_risk", False)),
                            "order_version": int(sf(it1.get("order_version"), 2)),
                            "fee_rate": 0.0,
                            "fee_exponent": 1.0,
                            "fee_type": "zero_fee_maker",
                            "end_ts": round(sf(it1.get("end_ts"), 0.0), 3),
                            "tte_days": round(float(it1["tte_days"]), 3),
                            "role": "MAKER_ANCHOR",
                        },
                        {
                            "market_id": m2_id,
                            "condition_id": str(it2.get("condition_id") or ""),
                            "event_id": str(it2.get("event_id") or m2_id),
                            "question": str(it2.get("question") or "")[:120],
                            "token_id": tok2,
                            "side": s2,
                            "strike": float(it2["strike"]),
                            "shares": round(q2_eff, 4),
                            "entry_px": round(float(fill2.eff_px), 5),
                            "limit_px": round(min(0.95, float(bk2.best_ask) + 0.02), 5),
                            "entry_px_15x": round(float(fill2.eff_px_15x_stress), 5),
                            "delta": round(d2_s, 8),
                            "p_cons": round(pc2, 5),
                            "p_model": round(pm2, 5),
                            "neg_risk": bool(it2.get("neg_risk", False)),
                            "order_version": int(sf(it2.get("order_version"), 2)),
                            "fee_rate": float(it2["fee_rate"]),
                            "fee_exponent": float(it2["fee_exponent"]),
                            "fee_type": str(it2["fee_type"]),
                            "end_ts": round(sf(it2.get("end_ts"), 0.0), 3),
                            "tte_days": round(float(it2["tte_days"]), 3),
                            "role": "TAKER_HEDGE",
                        },
                    ],
                }
                if best_pair is None or edge_bps_15x > best_pair[0]:
                    best_pair = (edge_bps_15x, rec)
        if best_pair is not None:
            out.append(best_pair[1])
    return out


def evaluate_t13a_delta_neutral_range_vs_strike_gamma_pairs(
    range_candidates: Sequence[Mapping[str, Any]],
    strike_candidates: Sequence[Mapping[str, Any]],
    *,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    min_pair_edge_bps: float = 220.0,
    max_net_delta_ratio: float = 0.10,
    max_pair_notional_pct: float = 0.04,
    min_tte_days: float = 0.25,
    max_tte_days: float = 7.0,
    min_pair_budget_usd: float = 8.0,
) -> List[Dict[str, Any]]:
    """
    `T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR` (PCL-134 Wave-10 Delta-Neutral Gamma RV):
      - Pairs a mispriced finite crypto range bracket (`[K_lo, K_hi]`, `0%`-fee `MAKER_ANCHOR` at `best_bid`)
        carrying nonzero off-center spot delta `Delta_range = (phi(d2(K_lo)) - phi(d2(K_hi))) / (S * sigma * sqrt(T))`
        with an opposing-delta same-`(asset, d_ymd)` digital strike (`above/below $K`, conservative `TAKER_HEDGE`
        L2 sweep + canonical crypto fee).
      - Reuses already-fetched `deribit_snap` and `crypto_ladder_markets` (`0` extra HTTP polling).
    """
    ranges_by_grp: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    strikes_by_grp: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}

    for row in range_candidates or ():
        if not isinstance(row, Mapping):
            continue
        asset = str(row.get("asset") or "").strip().upper()
        d_ymd = str(row.get("d_ymd") or "").strip()
        lo = sf(row.get("strike_lo", row.get("lo")), 0.0)
        hi = sf(row.get("strike_hi", row.get("hi")), 0.0)
        spot = sf(row.get("spot"), 0.0)
        iv_ann = sf(row.get("iv_annual"), 0.0)
        tte_d = sf(row.get("tte_days"), 0.0)
        if not asset or not d_ymd or spot <= 0.0 or lo <= 0.0 or hi <= lo:
            continue
        if not (0.10 <= iv_ann <= 4.0) or not (float(min_tte_days) <= tte_d <= float(max_tte_days)):
            continue
        if sf(row.get("volume_usd"), 0.0) < 1000.0 or str(row.get("uma_status") or "").strip().lower() == "disputed":
            continue
        yb = row.get("yes_book")
        nb = row.get("no_book")
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            continue
        if not (yb.bids and yb.asks and nb.bids and nb.asks) or yb.spread > 0.07 or nb.spread > 0.07:
            continue
        iv_eff = iv_ann * (0.88 if bool(row.get("is_weekend_utc")) else 1.0)
        t_yr = max(1e-5, tte_d / 365.0)
        denom = iv_eff * math.sqrt(t_yr)
        if denom <= 1e-6:
            continue
        d2_lo = (math.log(spot / lo) - 0.5 * iv_eff * iv_eff * t_yr) / denom
        d2_hi = (math.log(spot / hi) - 0.5 * iv_eff * iv_eff * t_yr) / denom
        # Exact BS lognormal range spot delta d/dS [Phi(d2_lo) - Phi(d2_hi)]
        delta_range_yes = (norm_pdf(d2_lo) - norm_pdf(d2_hi)) / (spot * denom)
        if abs(delta_range_yes) * spot < 0.015:
            continue  # Skip dead-center zero-delta brackets; require meaningful hedgeable delta
        p_vals = [
            lognormal_range_expiry_prob(
                spot=spot, strike_lo=lo, strike_hi=hi, iv_annual=iv_eff * mult, tte_days=tte_d, vol_safety_mult=1.0
            )
            for mult in (0.93, 1.00, 1.07)
        ]
        p_yes_lo = max(0.01, min(p_vals) - 0.008)
        p_yes_mid = p_vals[1]
        p_yes_hi = min(0.99, max(p_vals) + 0.008)
        ranges_by_grp.setdefault((asset, d_ymd), []).append({
            **dict(row),
            "asset": asset,
            "d_ymd": d_ymd,
            "lo": lo,
            "hi": hi,
            "delta_yes": delta_range_yes,
            "p_yes_lo": p_yes_lo,
            "p_yes_mid": p_yes_mid,
            "p_yes_hi": p_yes_hi,
        })

    for srow in strike_candidates or ():
        if not isinstance(srow, Mapping):
            continue
        asset = str(srow.get("asset") or "").strip().upper()
        d_ymd = str(srow.get("d_ymd") or "").strip()
        dir_u = str(srow.get("direction") or "").strip().upper()
        strike = sf(srow.get("strike"), 0.0)
        spot = sf(srow.get("spot"), 0.0)
        iv_ann = sf(srow.get("iv_annual"), 0.0)
        tte_d = sf(srow.get("tte_days"), 0.0)
        if (asset, d_ymd) not in ranges_by_grp or dir_u not in ("UP", "DOWN") or spot <= 0.0 or strike <= 0.0:
            continue
        if not (0.10 <= iv_ann <= 4.0) or not (float(min_tte_days) <= tte_d <= float(max_tte_days)):
            continue
        if sf(srow.get("volume_usd"), 0.0) < 1500.0 or str(srow.get("uma_status") or "").strip().lower() == "disputed":
            continue
        yb = srow.get("yes_book")
        nb = srow.get("no_book")
        if not isinstance(yb, L2BookSnapshot) or not isinstance(nb, L2BookSnapshot):
            continue
        if not (yb.bids and yb.asks and nb.bids and nb.asks) or yb.spread > 0.06 or nb.spread > 0.06:
            continue
        iv_eff = iv_ann * (0.88 if bool(srow.get("is_weekend_utc")) else 1.0)
        t_yr = max(1e-5, tte_d / 365.0)
        denom = iv_eff * math.sqrt(t_yr)
        if denom <= 1e-6:
            continue
        d2 = (math.log(spot / strike) - 0.5 * iv_eff * iv_eff * t_yr) / denom
        pdf_d2 = norm_pdf(d2)
        if pdf_d2 <= 1e-5:
            continue
        delta_yes = (1.0 if dir_u == "UP" else -1.0) * pdf_d2 / (spot * denom)
        p_vals = [
            lognormal_barrier_hit_prob(
                spot=spot, strike=strike, iv_annual=iv_eff * mult, tte_days=tte_d,
                direction=dir_u, is_expiry_digital=True, vol_safety_mult=1.0,
            )
            for mult in (0.93, 1.00, 1.07)
        ]
        rate, exp, _, ft = resolve_canonical_fee_params(
            fees_enabled=srow.get("fees_enabled"), fee_type=srow.get("fee_type"), category="crypto"
        )
        strikes_by_grp.setdefault((asset, d_ymd), []).append({
            **dict(srow),
            "asset": asset,
            "d_ymd": d_ymd,
            "direction": dir_u,
            "strike": strike,
            "delta_yes": delta_yes,
            "p_yes_lo": max(0.01, min(p_vals) - 0.008),
            "p_yes_mid": p_vals[1],
            "p_yes_hi": min(0.99, max(p_vals) + 0.008),
            "fee_rate": rate,
            "fee_exponent": exp,
            "fee_type": ft,
        })

    out: List[Dict[str, Any]] = []
    pair_budget = max(0.0, float(nav_usd) * float(max_pair_notional_pct))
    if pair_budget < float(min_pair_budget_usd):
        return out

    track_out = "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR"
    for key in sorted(ranges_by_grp.keys()):
        s_list = strikes_by_grp.get(key)
        if not s_list:
            continue
        asset, d_ymd = key
        best_pair: Optional[Tuple[float, Dict[str, Any]]] = None
        r_opts: List[Tuple[Dict[str, Any], str, float, float, float, L2BookSnapshot, str]] = []
        for rit in ranges_by_grp[key]:
            r_opts.append((rit, "YES", rit["delta_yes"], rit["p_yes_lo"], rit["p_yes_mid"], rit["yes_book"], str(rit.get("yes_token") or "")))
            r_opts.append((rit, "NO", -rit["delta_yes"], 1.0 - rit["p_yes_hi"], 1.0 - rit["p_yes_mid"], rit["no_book"], str(rit.get("no_token") or "")))
        s_opts: List[Tuple[Dict[str, Any], str, float, float, float, L2BookSnapshot, str]] = []
        for sit in s_list:
            s_opts.append((sit, "YES", sit["delta_yes"], sit["p_yes_lo"], sit["p_yes_mid"], sit["yes_book"], str(sit.get("yes_token") or "")))
            s_opts.append((sit, "NO", -sit["delta_yes"], 1.0 - sit["p_yes_hi"], 1.0 - sit["p_yes_mid"], sit["no_book"], str(sit.get("no_token") or "")))

        for rit, s1, d1, pc1, pm1, bk1, tok1 in r_opts:
            if not tok1:
                continue
            lim1 = float(bk1.best_bid)
            if not (0.10 <= lim1 <= 0.88) or (pc1 - lim1) < 0.025:
                continue
            for sit, s2, d2_s, pc2, pm2, bk2, tok2 in s_opts:
                if not tok2 or str(rit.get("market_id")) == str(sit.get("market_id")):
                    continue
                if d1 * d2_s >= 0.0:
                    continue
                ratio = abs(d1) / max(1e-12, abs(d2_s))
                if not (0.33 <= ratio <= 3.0):
                    continue
                ask2_est, _ = compute_buy_effective_price(
                    float(bk2.best_ask), fee_rate=float(sit["fee_rate"]), fee_exponent=float(sit["fee_exponent"]), is_maker=False
                )
                unit_cost = lim1 + ratio * ask2_est
                if unit_cost <= 0.0:
                    continue
                q1 = round(pair_budget / unit_cost, 3)
                q2 = round(q1 * ratio, 3)
                if q1 < 5.0 or q2 < 5.0:
                    continue
                fill2 = simulate_l2_buy_sweep(
                    bk2, q2 * float(bk2.best_ask) * 1.05,
                    fee_rate=float(sit["fee_rate"]), fee_exponent=float(sit["fee_exponent"]),
                    max_price=min(0.95, float(bk2.best_ask) + 0.02),
                )
                if not fill2.filled or fill2.net_shares < 5.0:
                    continue
                if fill2.net_shares < q2:
                    q2_eff = round(fill2.net_shares, 3)
                    q1_eff = round(q2_eff / ratio, 3)
                    if q1_eff < 5.0:
                        continue
                else:
                    q1_eff, q2_eff = q1, q2
                net_delta_norm = abs(q1_eff * d1 + q2_eff * d2_s) / max(1e-12, q1_eff * abs(d1) + q2_eff * abs(d2_s))
                if net_delta_norm > float(max_net_delta_ratio):
                    continue
                px1_15x = min(0.99, lim1 + 0.004)
                spent_1x = q1_eff * lim1 + q2_eff * float(fill2.eff_px)
                spent_15x = q1_eff * px1_15x + q2_eff * float(fill2.eff_px_15x_stress)
                # PCL-157: Dominant-leg base-state cost floor — prevents unequal share ratios (`q_dom < spent_1x`)
                # on deep-ITM (`p_dom >= 0.65`) legs from locking in a guaranteed expiry loss in the modal state!
                if pm2 >= 0.65 and q2_eff < 0.985 * spent_1x:
                    continue
                if pm1 >= 0.65 and q1_eff < 0.985 * spent_1x:
                    continue
                ev_cons_1x = (q1_eff * pc1 + q2_eff * pc2) - spent_1x
                ev_cons_15x = (q1_eff * pc1 + q2_eff * pc2) - spent_15x
                edge_bps_1x = (ev_cons_1x / max(1e-6, spent_1x)) * 10000.0
                edge_bps_15x = (ev_cons_15x / max(1e-6, spent_15x)) * 10000.0
                if edge_bps_1x < float(min_pair_edge_bps) or edge_bps_15x < 60.0:
                    continue
                m1_id = str(rit.get("market_id") or "")
                m2_id = str(sit.get("market_id") or "")
                pair_key = f"DN_RNG_GAMMA:{asset}:{d_ymd}:{int(round(float(rit['lo'])))}_{int(round(float(rit['hi'])))}_K{int(round(float(sit['strike'])))}"
                pair_group_id = f"{pair_key}:{m1_id}:{m2_id}"
                rec = {
                    "track": track_out,
                    "track_id": track_out,
                    "sub_engine": "DN_RANGE_VS_STRIKE_GAMMA_PAIR",
                    "r0_structure": "MULTI_LEG_BOX",
                    "delta_neutral_pair": True,
                    "pair_take_profit_roi": 0.06,
                    "is_range_contract": True,
                    "pair_group_id": pair_group_id,
                    "pair_partner_market_id": m2_id,
                    "execution_mode": "PAIR_MAKER_ANCHOR_TAKER_HEDGE",
                    "asset": asset,
                    "date_tag": d_ymd,
                    "market_id": f"{m1_id}+{m2_id}",
                    "condition_id": str(rit.get("condition_id") or ""),
                    "event_id": str(rit.get("event_id") or m1_id),
                    "cluster_id": f"DN_RNG_GAMMA:{asset}:{d_ymd}",
                    "factor_key": f"DN_RNG_GAMMA:{asset}:{d_ymd}",
                    "pair_key": pair_key,
                    "question": f"DN-Gamma {asset} {d_ymd}: {s1}[{int(round(float(rit['lo'])))}-{int(round(float(rit['hi'])))}] vs {s2}@{int(round(float(sit['strike'])))}",
                    "side": s1,
                    "token_id": tok1,
                    "limit_px": round(lim1, 5),
                    "quote_ttl_sec": 900.0,
                    "cancel_on_mid_drop": 0.025,
                    "shares": round(q1_eff + q2_eff, 4),
                    "entry_px": round(spent_1x / max(1e-6, q1_eff + q2_eff), 5),
                    "entry_px_15x": round(spent_15x / max(1e-6, q1_eff + q2_eff), 5),
                    "notional_usd": round(spent_1x, 4),
                    "notional_15x_usd": round(spent_15x, 4),
                    "p_model": round((q1_eff * pm1 + q2_eff * pm2) / max(1e-6, q1_eff + q2_eff), 5),
                    "p_side_model": round(pc1, 5),
                    "edge_bps": round(edge_bps_1x, 1),
                    "edge_15x_bps": round(edge_bps_15x, 1),
                    "net_delta_ratio": round(net_delta_norm, 5),
                    "hedge_ratio": round(ratio, 4),
                    "tte_days": round(float(rit["tte_days"]), 3),
                    "end_ts": round(sf(rit.get("end_ts"), sf(sit.get("end_ts"), 0.0)), 3),
                    "fee_rate": float(sit["fee_rate"]),
                    "fee_exponent": float(sit["fee_exponent"]),
                    "fee_type": str(sit["fee_type"]),
                    "legs": [
                        {
                            "market_id": m1_id,
                            "condition_id": str(rit.get("condition_id") or ""),
                            "event_id": str(rit.get("event_id") or m1_id),
                            "question": str(rit.get("question") or "")[:120],
                            "token_id": tok1,
                            "side": s1,
                            "strike_lo": float(rit["lo"]),
                            "strike_hi": float(rit["hi"]),
                            "shares": round(q1_eff, 4),
                            "entry_px": round(lim1, 5),
                            "limit_px": round(lim1, 5),
                            "entry_px_15x": round(px1_15x, 5),
                            "delta": round(d1, 8),
                            "p_cons": round(pc1, 5),
                            "p_model": round(pm1, 5),
                            "neg_risk": bool(rit.get("neg_risk", False)),
                            "order_version": int(sf(rit.get("order_version"), 2)),
                            "fee_rate": 0.0,
                            "fee_exponent": 1.0,
                            "fee_type": "zero_fee_maker",
                            "end_ts": round(sf(rit.get("end_ts"), 0.0), 3),
                            "tte_days": round(float(rit["tte_days"]), 3),
                            "role": "MAKER_ANCHOR",
                        },
                        {
                            "market_id": m2_id,
                            "condition_id": str(sit.get("condition_id") or ""),
                            "event_id": str(sit.get("event_id") or m2_id),
                            "question": str(sit.get("question") or "")[:120],
                            "token_id": tok2,
                            "side": s2,
                            "strike": float(sit["strike"]),
                            "shares": round(q2_eff, 4),
                            "entry_px": round(float(fill2.eff_px), 5),
                            "limit_px": round(min(0.95, float(bk2.best_ask) + 0.02), 5),
                            "entry_px_15x": round(float(fill2.eff_px_15x_stress), 5),
                            "delta": round(d2_s, 8),
                            "p_cons": round(pc2, 5),
                            "p_model": round(pm2, 5),
                            "neg_risk": bool(sit.get("neg_risk", False)),
                            "order_version": int(sf(sit.get("order_version"), 2)),
                            "fee_rate": float(sit["fee_rate"]),
                            "fee_exponent": float(sit["fee_exponent"]),
                            "fee_type": str(sit["fee_type"]),
                            "end_ts": round(sf(sit.get("end_ts"), 0.0), 3),
                            "tte_days": round(float(sit["tte_days"]), 3),
                            "role": "TAKER_HEDGE",
                        },
                    ],
                }
                if best_pair is None or edge_bps_15x > best_pair[0]:
                    best_pair = (edge_bps_15x, rec)
        if best_pair is not None:
            out.append(best_pair[1])
    return out


# ---------------------------------------------------------------------------
# PCL-171 Wave-14: Uncorrelated Kalshi `/events` Macro & Politics 0%-Fee Maker
# ---------------------------------------------------------------------------

def derive_kalshi_cpi_pmf_bounds(
    *,
    bucket_kind: str,  # "LOWER_TAIL" (<= k) | "EXACT" (== k) | "UPPER_TAIL" (>= k)
    strike_pct: float,
    ladder_quotes: Mapping[float, Tuple[float, float]],
    grid_step_pct: float = 0.1,
    max_quote_spread: float = 0.055,
) -> Optional[Tuple[float, float, str]]:
    """
    PCL-171 (`T16A`): Exact probability-theory conversion from Kalshi's `0.1%`-step
    cumulative survival ladder `S(k) = P(X > k)` (`[yes_bid, yes_ask]`) to Polymarket's
    discrete `0.1%`-rounded BLS CPI bucket (`<= k`, `== k`, or `>= k`).

    Interval arithmetic propagates Kalshi bid-ask uncertainty conservatively so wide
    quotes never fabricate edge:
      - `LOWER_TAIL` (`X <= k`): `[1 - S_hi(k), 1 - S_lo(k)]`
      - `EXACT` (`X == k`): `[S_lo(k - step) - S_hi(k), S_hi(k - step) - S_lo(k)]`
      - `UPPER_TAIL` (`X >= k`): `[S_lo(k - step), S_hi(k - step)]`
      - `UPPER_DOM_BOUND`: When `X == k` or `X >= k` lies strictly above Kalshi's
        highest listed strike `k_max` (`k >= k_max + 0.9 * step`), mathematically
        `P(bucket) <= P(X > k_max) <= S_hi(k_max)` -> returns `[0.001, S_hi(k_max)]`
        so overpriced upper tails can still be faded safely on the `NO` side.
    """
    bk_u = str(bucket_kind or "").strip().upper()
    if bk_u not in ("LOWER_TAIL", "EXACT", "UPPER_TAIL") or not ladder_quotes:
        return None
    step = max(0.01, float(grid_step_pct))
    k = round(float(strike_pct), 4)
    k_prev = round(k - step, 4)

    def _find_q(target: float) -> Optional[Tuple[float, float]]:
        best: Optional[Tuple[float, float, float]] = None
        for ks, (yb, ya) in ladder_quotes.items():
            diff = abs(float(ks) - float(target))
            if diff <= 0.006:
                b, a = sf(yb, -1.0), sf(ya, -1.0)
                if 0.005 <= b < a <= 0.995 and (a - b) <= float(max_quote_spread) + 1e-9:
                    if best is None or diff < best[0]:
                        best = (diff, b, a)
        return (best[1], best[2]) if best is not None else None

    if bk_u == "LOWER_TAIL":
        q_k = _find_q(k)
        if q_k is None:
            return None
        lo = max(0.002, min(0.995, 1.0 - q_k[1]))
        hi = max(lo, min(0.998, 1.0 - q_k[0]))
        return (round(lo, 5), round(hi, 5), "CPI_CDF_LOWER_TAIL")

    if bk_u == "UPPER_TAIL":
        q_prev = _find_q(k_prev)
        if q_prev is not None:
            lo = max(0.002, min(0.995, q_prev[0]))
            hi = max(lo, min(0.998, q_prev[1]))
            return (round(lo, 5), round(hi, 5), "CPI_CDF_UPPER_TAIL")

    if bk_u == "EXACT":
        q_prev = _find_q(k_prev)
        q_k = _find_q(k)
        if q_prev is not None and q_k is not None:
            # Strict monotonicity sanity check on survival curve (`S(k - step) >= S(k) - 1c`)
            if q_prev[1] + 0.010 < q_k[0]:
                return None
            lo = max(0.002, q_prev[0] - q_k[1])
            hi = min(0.998, q_prev[1] - q_k[0])
            if hi <= 0.002 or hi < lo - 1e-9:
                return None
            lo = min(lo, hi)
            return (round(lo, 5), round(hi, 5), "CPI_PMF_DIFF")

    # Conservative upper dominance bound for buckets strictly above Kalshi's highest listed strike
    valid_strikes = [
        (float(ks), sf(yb, -1.0), sf(ya, -1.0))
        for ks, (yb, ya) in ladder_quotes.items()
        if 0.005 <= sf(yb, -1.0) < sf(ya, -1.0) <= 0.995 and (sf(ya, -1.0) - sf(yb, -1.0)) <= float(max_quote_spread) + 1e-9
    ]
    if valid_strikes:
        k_max, _b_max, a_max = max(valid_strikes, key=lambda x: x[0])
        if k >= (k_max + 0.9 * step) and a_max <= 0.25:
            return (0.001, round(min(0.998, max(0.002, a_max)), 5), "CPI_UPPER_DOM_BOUND")
    return None


_T16A_ALLOWED_SUBDOMAINS: frozenset[str] = frozenset({
    "FED",
    "CPI_MOM",
    "CPI_YOY",
    "CPI_CORE",
    "CPI_CORE_YOY",
    "GDP",
    "U3",
    "PAYROLLS",
    "JOBLESS",
    "RECESSION",
    "FRENCH_PRES",
})


def evaluate_t16a_kalshi_macro_politics_sharp_maker(
    *,
    sub_domain: str,
    series_tag: str,
    event_code: str,
    event_id: str,
    market_id: str,
    question: str,
    kalshi_ticker: str,
    p_yes_lo: float,
    p_yes_hi: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    tte_days: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    category: str = "economics",
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.025,
    max_edge_sanity: float = 0.22,
    min_tte_days: float = 0.08,
    max_tte_days: float = 150.0,
    pricing_method: str = "DIRECT_QUOTE",
) -> Optional[Dict[str, Any]]:
    """
    `T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER` (PCL-171 Wave-14, Strictly Shadow-Only):
    0%-crypto-correlated sharp-oracle `0%`-fee `POST_ONLY_MAKER` strategy anchored to
    Kalshi `/events?with_nested_markets=true` tight institutional quotes across:
      - FOMC Rate Decisions (`KXFEDDECISION`)
      - US BLS CPI MoM / YoY / Core MoM (`KXCPI`, `KXCPIYOY`, `KXCPICORE` via exact CDF->PMF diffing)
      - US Macro Prints (`KXGDP`, `KXU3`, `KXPAYROLLS`, `KXJOBLESSCLAIMS`, `KXRECSSNBER`)
      - Rule-Matched Politics (`KXFRENCHPRES` <= 150d TTE; excludes 2028 inauguration-vs-AP basis traps)

    Hard `POL-27` / `POL-28` / `D-001` Invariants:
      - Strictly `allow_taker=False` (`0%`-fee `POST_ONLY_MAKER` ONLY, zero taker fees).
      - Strictly `min_tte_days <= tte_days <= max_tte_days` (`2h .. 150d`, zero multi-year lockups).
      - Strictly `uma_status != "disputed"` and excludes frozen `KMIA` markets.
      - Conservative Kalshi interval bounds `[p_yes_lo, p_yes_hi]` (max interval width `<= 0.08`
        unless `UPPER_DOM_BOUND` fading overpriced upper tail on `NO` side only).
    """
    sd_u = str(sub_domain or "").strip().upper()
    if sd_u not in _T16A_ALLOWED_SUBDOMAINS:
        return None
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or str(uma_status or "").strip().lower() == "disputed":
        return None
    tte_f = sf(tte_days, -1.0)
    if not (float(min_tte_days) <= tte_f <= float(max_tte_days)):
        return None
    lo = sf(p_yes_lo, -1.0)
    hi = sf(p_yes_hi, -1.0)
    if not (0.001 <= lo <= hi <= 0.999):
        return None
    pm_u = str(pricing_method or "DIRECT_QUOTE").strip().upper()
    is_dom_bound = pm_u == "CPI_UPPER_DOM_BOUND"
    if (not is_dom_bound) and (hi - lo) > 0.085:
        return None
    if is_dom_bound and hi > 0.25:
        return None
    p_mid = 0.5 * (lo + hi)
    if (not is_dom_bound) and not (0.03 <= p_mid <= 0.97):
        return None

    ev_c = re.sub(r"[^A-Za-z0-9_-]", "", str(event_code or event_id or "UNK")).upper()[:32] or "UNK"
    ser_u = str(series_tag or sd_u).strip().upper()[:24]
    cand = _score_taker_or_maker_candidate(
        track="T16A_KALSHI_MACRO_POLITICS_SHARP_MAKER",
        sub_engine=f"KMAC_{sd_u}",
        market_id=str(market_id),
        event_id=str(event_id),
        cluster_id=f"KMAC:{sd_u}:{ev_c}",
        factor_key=f"KMAC:{sd_u}:{ev_c}",
        question=str(question or ""),
        p_yes_lo=lo,
        p_yes_hi=hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category=str(category or "economics"),
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=float(min_maker_edge),
        min_taker_edge=0.99,
        max_edge_sanity=float(max_edge_sanity),
        quote_ttl_sec=900.0,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=max(0.014, 0.5 * (hi - lo) + 0.008),
        allow_taker=False,
        max_spread=0.08,
        extra_fields={
            "sub_domain": sd_u,
            "series_tag": ser_u,
            "event_code": ev_c,
            "kalshi_ticker": str(kalshi_ticker or ""),
            "kalshi_p_yes_lo": round(lo, 5),
            "kalshi_p_yes_hi": round(hi, 5),
            "p_yes_fair": round(p_mid, 5),
            "pricing_method": pm_u,
            "tte_days": round(tte_f, 3),
        },
    )
    if cand is None:
        return None
    if is_dom_bound and str(cand.get("side") or "").upper() != "NO":
        return None
    # Convergence recycle target so 30d-125d macro/politics maker quotes can recycle cleanly upon Kalshi convergence
    _sd_c = str(cand.get("side") or "YES").upper()
    _ps_mid = p_mid if _sd_c == "YES" else (1.0 - p_mid)
    _lim_c = sf(cand.get("limit_px"), sf(cand.get("entry_px"), 0.50))
    if _ps_mid - 0.010 >= _lim_c + 0.025:
        cand["early_recycle_bid_px"] = round(min(0.990, _ps_mid - 0.010), 4)
    return cand


# ---------------------------------------------------------------------------
# PCL-178 Wave-15: `T15A_V21_UNIT_SAFE_OPTIONS_BARRIER_MAKER` (Strictly Shadow-Only)
# Unit-safe single-stock & futures/index log-moneyness digital + first-passage barrier maker
# ---------------------------------------------------------------------------

T15A_UNIT_SAFE_UNDERLYING_SPECS: Tuple[Tuple[Tuple[str, ...], Dict[str, str]], ...] = (
    # 1. Explicit ETF share-price mentions FIRST (`1:1` USD/share basis; prevents `S&P 500 (SPY)` mapping to `^GSPC`)
    (("(spy)", " spy "), {"spot_symbol": "SPY", "option_symbol": "SPY", "asset_class": "ETF", "iv_index": "VIX"}),
    (("(qqq)", " qqq "), {"spot_symbol": "QQQ", "option_symbol": "QQQ", "asset_class": "ETF", "iv_index": "VXN"}),
    (("(uso)", " uso "), {"spot_symbol": "USO", "option_symbol": "USO", "asset_class": "ETF", "iv_index": "OVX"}),
    (("(gld)", " gld "), {"spot_symbol": "GLD", "option_symbol": "GLD", "asset_class": "ETF", "iv_index": "GVZ"}),
    (("(slv)", " slv "), {"spot_symbol": "SLV", "option_symbol": "SLV", "asset_class": "ETF", "iv_index": "GVZ_SILVER"}),
    # 2. Single-stock equities (`1:1` USD/share basis)
    (("nvidia", "(nvda)", " nvda "), {"spot_symbol": "NVDA", "option_symbol": "NVDA", "asset_class": "EQUITY", "iv_index": "VXN"}),
    (("tesla", "(tsla)", " tsla "), {"spot_symbol": "TSLA", "option_symbol": "TSLA", "asset_class": "EQUITY", "iv_index": "VXN"}),
    (("apple", "(aapl)", " aapl "), {"spot_symbol": "AAPL", "option_symbol": "AAPL", "asset_class": "EQUITY", "iv_index": "VXN"}),
    (("microsoft", "(msft)", " msft "), {"spot_symbol": "MSFT", "option_symbol": "MSFT", "asset_class": "EQUITY", "iv_index": "VXN"}),
    (("amazon", "(amzn)", " amzn "), {"spot_symbol": "AMZN", "option_symbol": "AMZN", "asset_class": "EQUITY", "iv_index": "VXN"}),
    (("alphabet", "google", "(googl)", "(goog)", " googl "), {"spot_symbol": "GOOGL", "option_symbol": "GOOGL", "asset_class": "EQUITY", "iv_index": "VXN"}),
    (("meta platforms", "(meta)", " meta "), {"spot_symbol": "META", "option_symbol": "META", "asset_class": "EQUITY", "iv_index": "VXN"}),
    (("palantir", "(pltr)", " pltr "), {"spot_symbol": "PLTR", "option_symbol": "PLTR", "asset_class": "EQUITY", "iv_index": "VXN"}),
    (("coinbase", "(coin)", " coin "), {"spot_symbol": "COIN", "option_symbol": "COIN", "asset_class": "EQUITY", "iv_index": "BTC_BETA_COIN"}),
    (("microstrategy", "(mstr)", " mstr "), {"spot_symbol": "MSTR", "option_symbol": "MSTR", "asset_class": "EQUITY", "iv_index": "BTC_BETA_MSTR"}),
    (("netflix", "(nflx)", " nflx "), {"spot_symbol": "NFLX", "option_symbol": "NFLX", "asset_class": "EQUITY", "iv_index": "VXN"}),
    (("advanced micro devices", "(amd)", " amd "), {"spot_symbol": "AMD", "option_symbol": "AMD", "asset_class": "EQUITY", "iv_index": "VXN"}),
    # 3. Commodity futures & broad equity indices (log-moneyness projected onto liquid ETF option proxy)
    (("wti", "crude oil", "(cl)"), {"spot_symbol": "CL=F", "option_symbol": "USO", "asset_class": "COMMODITY_FUTURES", "iv_index": "OVX"}),
    (("gold", "xauusd", "xau", "(gc)"), {"spot_symbol": "GC=F", "option_symbol": "GLD", "asset_class": "COMMODITY_FUTURES", "iv_index": "GVZ"}),
    (("silver", "xagusd", "xag", "(si)"), {"spot_symbol": "SI=F", "option_symbol": "SLV", "asset_class": "COMMODITY_FUTURES", "iv_index": "GVZ_SILVER"}),
    (("s&p 500", "(spx)", " spx "), {"spot_symbol": "^GSPC", "option_symbol": "SPY", "asset_class": "INDEX", "iv_index": "VIX"}),
    (("nasdaq 100", "nasdaq-100", "(ndx)", " ndx "), {"spot_symbol": "^NDX", "option_symbol": "QQQ", "asset_class": "INDEX", "iv_index": "VXN"}),
)

_T15A_CRYPTO_EXCLUDE_TOKENS = (
    "bitcoin", " btc ", "(btc)", "ethereum", " eth ", "(eth)",
    "solana", " sol ", "(sol)", "xrp", "dogecoin", "doge", "hyperliquid",
)

_T15A_STRIKE_RE = re.compile(
    r"(?:above|below|over|under|reach|hit|touch|dip(?:\s+to)?|finish(?:es)?(?:\s+above|\s+below)?|close(?:s)?(?:\s+above|\s+below)?)\s*"
    r"(?:\((?:high|low)\)\s*)?\$?([0-9][0-9,]*(?:\.[0-9]+)?)([tbm])?\b",
    re.IGNORECASE,
)

_T15A_RANGE_VETO_RE = re.compile(
    r"\$?[0-9][0-9,]*(?:\.[0-9]+)?\s*(?:-|–|—|to|and)\s*\$?[0-9][0-9,]*(?:\.[0-9]+)?\b",
    re.IGNORECASE,
)


def parse_t15a_unit_safe_options_question(
    question: str,
    *,
    event_title: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Parses a single-strike or single-barrier Polymarket TradFi equity/commodity/index threshold
    question into a unit-safe `(spot_symbol, option_symbol, asset_class, strike, direction, contract_kind)`
    descriptor. Rejects crypto, market-cap/fundamental questions, and range brackets.
    """
    q_raw = str(question or "").strip()
    if not q_raw:
        return None
    ql = q_raw.lower()
    blob = f" {ql} {str(event_title or '').lower()} "
    if any(bad in blob for bad in _EQUITY_REJECT_KEYWORDS):
        return None
    if any(ct in blob for ct in _T15A_CRYPTO_EXCLUDE_TOKENS):
        return None
    if "between " in ql or _T15A_RANGE_VETO_RE.search(q_raw):
        return None

    spec: Optional[Dict[str, str]] = None
    for aliases, cand_spec in T15A_UNIT_SAFE_UNDERLYING_SPECS:
        if any(al in blob for al in aliases):
            spec = dict(cand_spec)
            break
    if spec is None:
        return None

    m_st = _T15A_STRIKE_RE.search(q_raw)
    if not m_st or m_st.group(2):
        return None
    if _T17A_TRAILING_SCALE_WORD_RE.match(q_raw[m_st.end():]):
        return None
    strike_val = sf(m_st.group(1).replace(",", ""), 0.0)
    if not (1.0 <= strike_val <= 100000.0):
        return None

    is_below = bool(
        "(low)" in ql
        or re.search(r"<\s*\$?", ql)
        or re.search(r"\b(dip|dips|drop|drops|fall|falls|below|under|less than|lower)\b", ql)
    )
    direction = "BELOW" if is_below else "ABOVE"

    if (
        re.search(
            r"\b(hit|hits|reach|reaches|touch|touches|dip|dips|drop|drops|fall|falls|plunge|plunges|spike|spikes|climb|climbs)\b"
            r"|at\s+any\s+(?:point|time)",
            ql,
        )
        or "(high)" in ql
        or "(low)" in ql
    ):
        contract_kind = "BARRIER_ONETOUCH"
    elif re.search(r"\b(close|closes|finish|finishes|above|below|over|under)\b", ql):
        contract_kind = "EXPIRY_DIGITAL"
    else:
        return None

    return {
        **spec,
        "strike": strike_val,
        "direction": direction,
        "contract_kind": contract_kind,
    }


def project_t15a_unit_safe_strike_basis(
    contract_strike: float,
    *,
    underlying_spot: float,
    option_proxy_spot: Optional[float] = None,
    asset_class: str = "EQUITY",
    min_equity_moneyness: float = 0.45,
    max_equity_moneyness: float = 2.20,
) -> Dict[str, Any]:
    """
    Fail-closed unit-basis validator & exact log-moneyness projector (`K_opt = S_opt * (K_contract / S_underlying)`).
    Blocks ETF-vs-futures unit basis bugs (`WTI $83/bbl` vs `USO $130.39/sh`, `SPX 7030` vs `SPY $702`).
    """
    k_c = sf(contract_strike, 0.0)
    s_u = sf(underlying_spot, 0.0)
    ac_u = str(asset_class or "EQUITY").strip().upper()
    if k_c <= 0.0 or s_u <= 0.0:
        return {"valid": False, "reason": "NONPOSITIVE_STRIKE_OR_SPOT"}

    moneyness = k_c / s_u
    lo_r = 0.60 if ac_u in ("COMMODITY_FUTURES", "INDEX") else float(min_equity_moneyness)
    hi_r = 1.65 if ac_u in ("COMMODITY_FUTURES", "INDEX") else float(max_equity_moneyness)
    if not (lo_r <= moneyness <= hi_r):
        return {
            "valid": False,
            "reason": f"UNIT_BASIS_MONEYNESS_OUT_OF_RANGE:{moneyness:.4f}not_in[{lo_r:.2f},{hi_r:.2f}]",
            "moneyness": round(moneyness, 6),
        }

    if ac_u in ("COMMODITY_FUTURES", "INDEX"):
        s_opt = sf(option_proxy_spot, 0.0)
        if s_opt <= 0.0:
            return {"valid": False, "reason": "MISSING_PROXY_OPTION_CHAIN_SPOT"}
        k_opt = round(s_opt * moneyness, 4)
    else:
        s_opt = sf(option_proxy_spot, 0.0) if (option_proxy_spot is not None and sf(option_proxy_spot, 0.0) > 0.0) else s_u
        if abs(s_opt - s_u) / max(1e-9, s_u) > 0.08:
            return {"valid": False, "reason": f"EQUITY_SPOT_DIVERGENCE:{s_opt:.2f}vs{s_u:.2f}"}
        k_opt = round(k_c, 4)

    return {
        "valid": True,
        "reason": "OK",
        "asset_class": ac_u,
        "moneyness": round(moneyness, 6),
        "effective_option_spot": round(s_opt, 4),
        "effective_option_strike": k_opt,
    }


def t15a_variance_clock_days(
    t0_sec: float,
    t1_sec: float,
    *,
    asset_class: str = "EQUITY",
) -> float:
    """
    TradFi variance-clock time in 252-day trading days:
      - Mon-Fri regular trading hours (`13:30-21:00 UTC`, `6.5h`) carry `72%` of daily variance.
      - Mon-Fri non-RTH hours (`17.5h`) carry `28%` of daily variance.
      - Weekends carry `0.0` for `EQUITY`/`ETF`/`INDEX` and `0.12` day/24h for `COMMODITY_FUTURES`
        (Sunday Globex reopen + weekend geopolitical gap risk).
    """
    t0 = sf(t0_sec, 0.0)
    t1 = sf(t1_sec, 0.0)
    if t1 <= t0:
        return 0.0
    is_fut = str(asset_class or "").strip().upper() == "COMMODITY_FUTURES"
    var_days = 0.0
    cur = t0
    while cur < t1:
        step = min(1800.0, t1 - cur)
        dt = datetime.fromtimestamp(cur + 0.5 * step, tz=timezone.utc)
        if dt.weekday() < 5:
            h_utc = dt.hour + dt.minute / 60.0
            if 13.5 <= h_utc <= 21.0:
                var_days += (step / 3600.0) * (0.72 / 6.5)
            else:
                var_days += (step / 3600.0) * (0.28 / 17.5)
        elif is_fut:
            var_days += (step / 3600.0) * (0.12 / 24.0)
        cur += step
    return var_days


def compute_t15a_unit_safe_fair_prob(
    *,
    contract_strike: float,
    underlying_spot: float,
    option_proxy_spot: Optional[float],
    asset_class: str,
    contract_kind: str,
    direction: str,
    tte_var_days: float,
    base_iv_annual: float,
    skew_slope: float = -0.18,
    r_annual: float = 0.043,
) -> Optional[Dict[str, Any]]:
    """
    Unit-safe TradFi digital & discrete-monitored first-passage one-touch barrier pricer:
      1. Validates unit basis & log-moneyness projection fail-closed.
      2. Evaluates strike-skewed implied vol `iv_k` at exact log-moneyness `ln(K_opt / S_opt) == ln(K / S)`.
      3. Separates `EXPIRY_DIGITAL` (Breeden-Litzenberger skew-adjusted `N(d2)`) from `BARRIER_ONETOUCH`
         (first-passage reflection with Broadie-Glasserman-Kou discrete-monitoring continuity correction,
         rejecting already-breached barriers fail-closed).
    """
    basis = project_t15a_unit_safe_strike_basis(
        contract_strike,
        underlying_spot=underlying_spot,
        option_proxy_spot=option_proxy_spot,
        asset_class=asset_class,
    )
    if not basis.get("valid"):
        return None

    iv_base = sf(base_iv_annual, 0.0)
    if not (0.06 <= iv_base <= 2.50):
        return None
    vdays = max(1.0 / (6.5 * 4.0), sf(tte_var_days, 0.0))
    t_yr = max(1e-5, vdays / 252.0)

    s_u = float(underlying_spot)
    k_c = float(contract_strike)
    log_m = math.log(max(1e-9, k_c / s_u))
    clamped_lm = max(-0.40, min(0.40, log_m))
    # Empirical downside put-skew (`skew_slope < 0` lifts IV for `K < S` and trims IV for `K > S`)
    iv_k = max(0.08, min(2.20, iv_base * (1.0 + float(skew_slope) * clamped_lm)))

    dir_u = str(direction or "ABOVE").strip().upper()
    kind_u = str(contract_kind or "EXPIRY_DIGITAL").strip().upper()

    if kind_u == "BARRIER_ONETOUCH":
        # Post-clinch barriers belong to Bucket 1, never Bucket 2 directional
        if (dir_u != "BELOW" and s_u >= k_c) or (dir_u == "BELOW" and s_u <= k_c):
            return None
        # Broadie-Glasserman-Kou discrete monitoring shift (15m sampling `dt = 1/(252*26)`)
        bgk_shift = 0.5826 * iv_k * math.sqrt(1.0 / (252.0 * 26.0))
        st = iv_k * math.sqrt(t_yr)
        if dir_u != "BELOW":
            k_eff = k_c * math.exp(bgk_shift)
            x = math.log(max(1.0001, k_eff / s_u))
            mu = float(r_annual) - 0.5 * iv_k * iv_k
        else:
            k_eff = k_c * math.exp(-bgk_shift)
            x = math.log(max(1.0001, s_u / k_eff))
            mu = -(float(r_annual) - 0.5 * iv_k * iv_k)
        p1 = norm_cdf((-x + mu * t_yr) / max(1e-6, st))
        expo = max(-25.0, min(25.0, (2.0 * mu * x) / max(1e-8, iv_k * iv_k)))
        p2 = math.exp(expo) * norm_cdf((-x - mu * t_yr) / max(1e-6, st))
        p_yes = max(0.005, min(0.995, p1 + p2))
    else:
        st = iv_k * math.sqrt(t_yr)
        d2 = (-log_m + (float(r_annual) - 0.5 * iv_k * iv_k) * t_yr) / max(1e-6, st)
        phi_d2 = math.exp(-0.5 * d2 * d2) / math.sqrt(2.0 * math.pi)
        # Breeden-Litzenberger skew digital adjustment `-K * phi(d2) * sqrt(T) * (d sigma / d K)`
        skew_adj = -float(skew_slope) * iv_base * math.sqrt(t_yr) * phi_d2 * 0.35
        p_above = max(0.005, min(0.995, norm_cdf(d2) + skew_adj))
        p_yes = (1.0 - p_above) if dir_u == "BELOW" else p_above

    return {
        "p_yes_fair": round(p_yes, 5),
        "iv_at_strike": round(iv_k, 4),
        "effective_option_spot": basis["effective_option_spot"],
        "effective_option_strike": basis["effective_option_strike"],
        "moneyness": basis["moneyness"],
        "contract_kind": kind_u,
    }


def evaluate_t15a_v21_unit_safe_options_barrier_maker(
    *,
    market_id: str,
    event_id: str,
    question: str,
    spot_symbol: str,
    option_symbol: str,
    asset_class: str,
    contract_kind: str,
    direction: str,
    contract_strike: float,
    underlying_spot: float,
    option_proxy_spot: Optional[float],
    base_iv_annual: float,
    tte_days: float,
    tte_var_days: float,
    expiry_date_tag: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.035,
    max_edge_sanity: float = 0.28,
    min_volume_usd: float = 250.0,
    max_book_spread: float = 0.08,
) -> Optional[Dict[str, Any]]:
    """
    `T15A_V21_UNIT_SAFE_OPTIONS_BARRIER_MAKER` (`PCL-178` Wave-15, Strictly Shadow-Only):
    Unit-safe TradFi single-stock (`NVDA`/`AAPL`/`MSFT`/`COIN`/`MSTR`/...) & log-moneyness-projected
    futures/index (`CL=F -> USO`, `GC=F -> GLD`, `SI=F -> SLV`, `^GSPC -> SPY`, `^NDX -> QQQ`)
    `0%`-fee `POST_ONLY_MAKER` shadow strategy.

    Hard `POL-27` / `POL-28` / `D-001` & Anti-Ghost-Book Firewalls:
      1. Requires non-empty two-sided L2 books on BOTH `YES` and `NO` with `spread <= 0.08` and
         `volume_usd >= $250` (eliminates `0.01/0.99` `0.500`-midpoint ghost ladders!).
      2. Enforces fail-closed log-moneyness unit-basis projection (`[0.60, 1.65]` futures/index,
         `[0.45, 2.20]` single-stock) and rejects already-breached barriers.
      3. Strictly `0%`-fee `POST_ONLY_MAKER` (`allow_taker=False`), `0.08d <= TTE <= 21.0d`,
         and independent `(spot_symbol, expiry_date_tag)` cluster canonicalization.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or str(uma_status or "").strip().lower() == "disputed":
        return None
    tte_f = sf(tte_days, -1.0)
    if not (0.08 <= tte_f <= 21.0):
        return None
    if sf(volume_usd, 0.0) < float(min_volume_usd):
        return None

    # Mandatory non-empty two-sided L2 book guard (blocks 0.500 empty-book ghost midpoints!)
    if not (yes_book.bids and yes_book.asks and no_book.bids and no_book.asks):
        return None
    if yes_book.spread > float(max_book_spread) or no_book.spread > float(max_book_spread):
        return None
    if not (0.03 <= yes_book.best_bid < yes_book.best_ask <= 0.97):
        return None
    if not (0.03 <= no_book.best_bid < no_book.best_ask <= 0.97):
        return None
    yes_ask_notional = sum(float(px) * float(sz) for px, sz in yes_book.asks[:3])
    no_ask_notional = sum(float(px) * float(sz) for px, sz in no_book.asks[:3])
    if yes_ask_notional < 12.0 and no_ask_notional < 12.0:
        return None

    ac_u = str(asset_class or "EQUITY").strip().upper()
    skew_s = -0.06 if str(spot_symbol or "").upper() in ("GC=F", "SI=F", "GLD", "SLV") else -0.18
    fair_info = compute_t15a_unit_safe_fair_prob(
        contract_strike=contract_strike,
        underlying_spot=underlying_spot,
        option_proxy_spot=option_proxy_spot,
        asset_class=ac_u,
        contract_kind=contract_kind,
        direction=direction,
        tte_var_days=tte_var_days,
        base_iv_annual=base_iv_annual,
        skew_slope=skew_s,
    )
    if fair_info is None:
        return None

    p_yes = float(fair_info["p_yes_fair"])
    if not (0.03 <= p_yes <= 0.97):
        return None

    sym_clean = re.sub(r"[^A-Za-z0-9]", "", str(spot_symbol or "UNK")).upper() or "UNK"
    exp_clean = re.sub(r"[^A-Za-z0-9_-]", "", str(expiry_date_tag or event_id or "UNK"))[:24] or "UNK"
    unc_band = 0.020 if str(contract_kind).upper() == "BARRIER_ONETOUCH" else 0.015
    lo = max(0.005, p_yes - unc_band)
    hi = min(0.995, p_yes + unc_band)

    cand = _score_taker_or_maker_candidate(
        track="T15A_V21_UNIT_SAFE_OPTIONS_BARRIER_MAKER",
        sub_engine=f"T15A_{fair_info['contract_kind']}",
        market_id=str(market_id),
        event_id=str(event_id),
        cluster_id=f"T15A:{sym_clean}:{exp_clean}",
        factor_key=f"T15A:{sym_clean}:{exp_clean}",
        question=str(question or ""),
        p_yes_lo=lo,
        p_yes_hi=hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="finance",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=float(min_maker_edge),
        min_taker_edge=0.99,
        max_edge_sanity=float(max_edge_sanity),
        quote_ttl_sec=900.0,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=unc_band,
        allow_taker=False,
        max_spread=float(max_book_spread),
        extra_fields={
            "spot_symbol": str(spot_symbol),
            "option_symbol": str(option_symbol),
            "asset_class": ac_u,
            "contract_kind": fair_info["contract_kind"],
            "direction": str(direction).upper(),
            "contract_strike": round(float(contract_strike), 4),
            "underlying_spot": round(float(underlying_spot), 4),
            "effective_option_spot": fair_info["effective_option_spot"],
            "effective_option_strike": fair_info["effective_option_strike"],
            "moneyness": fair_info["moneyness"],
            "iv_at_strike": fair_info["iv_at_strike"],
            "p_yes_fair": p_yes,
            "tte_days": round(tte_f, 3),
            "tte_var_days": round(float(tte_var_days), 3),
        },
    )
    if cand is None:
        return None
    _sd_15 = str(cand.get("side") or "YES").upper()
    _ps_15 = p_yes if _sd_15 == "YES" else (1.0 - p_yes)
    _lim_15 = sf(cand.get("limit_px"), sf(cand.get("entry_px"), 0.50))
    if _ps_15 - 0.010 >= _lim_15 + 0.030:
        cand["early_recycle_bid_px"] = round(min(0.990, _ps_15 - 0.010), 4)
    return cand


# ---------------------------------------------------------------------------
# PCL-183 Wave-16 (`COLAB_WAVE4_SUBNICHE_SPLIT`):
#   1. `T15E_ISOLATED_SOCCER_ML_SHARP_MAKER` (Isolated 90m Regulation 1X2 Team-Win 0%-Fee Maker)
#   2. `T15F_ISOLATED_EQUITY_THRESHOLD_IV_MAKER` (Isolated Pure Single-Stock Equity Expiry Digital Maker)
# ---------------------------------------------------------------------------

T15E_SOCCER_ESPN_LEAGUES: frozenset[str] = frozenset({
    "EPL",
    "EFL",
    "LALIGA",
    "SERIEA",
    "BUNDESLIGA",
    "LIGUE1",
    "PRIMEIRA",
    "UCL",
    "UEL",
    "MLS",
})

_T15E_TEAM_WIN_QUESTION_RE = re.compile(r"\bwill\s+.+\s+win\b", re.IGNORECASE)
_T15E_SOCCER_REJECT_RE = re.compile(
    r"(?:"
    r"\b(?:draw|tie|end\s+in\s+a\s+draw|end\s+in\s+a\s+tie)\b"
    r"|\b(?:advance|qualify|next\s+round|lift\s+the\s+trophy|extra\s+time|penalt(?:y|ies)|shootout"
    r"|draw\s+no\s+bet|dnb|double\s+chance|or\s+draw)\b"
    r"|\bwin\s+the\s+(?:[\w.'\u2019-]+\s+){0,4}(?:cup|final|title|trophy|league|tournament|championship|group|shield|division|playoffs?)\b"
    r"|\b(?:spread|handicap|o/u|over\s+\d|under\s+\d|total\s+goals|both\s+teams\s+to\s+score|btts"
    r"|clean\s+sheet|exact\s+score|1st\s+half|first\s+half|2nd\s+half|second\s+half|halftime|corners|cards)\b"
    r")",
    re.IGNORECASE,
)


def evaluate_t15e_isolated_soccer_ml_sharp_maker(
    *,
    league: str,
    market_id: str,
    event_id: str,
    question: str,
    team_name: str,
    p_sharp: float,
    game_state: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    three_way: bool = True,
    p_home: Optional[float] = None,
    p_away: Optional[float] = None,
    p_draw: Optional[float] = None,
    outcomes: Optional[Sequence[Any]] = None,
    is_5050_outcome: bool = False,
    uma_status: str = "",
    tte_hours: Optional[float] = None,
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.020,
    max_edge_sanity: float = 0.10,
) -> Optional[Dict[str, Any]]:
    """
    `T15E_ISOLATED_SOCCER_ML_SHARP_MAKER` (`PCL-183` Wave-16, Strictly Shadow-Only):
    Isolated 3-way 90-minute regulation soccer team-win (`"Will <Club> win..."`, binary `Yes`/`No`)
    `0%`-fee pre-game passive maker spun out of `T2B` (Colab NB06 v2.3 / NB09: `+2,950 bps` CLV,
    `PF=3.61` vs losing US spreads/totals/2-way markets in `T2B`).

    Hard Glass-Box & `POL-27`/`POL-28` Invariants:
      1. `league` strictly in `T15E_SOCCER_ESPN_LEAGUES`, `three_way is True`, `game_state == "PREGAME"`.
      2. Verified 3-way de-vig proof (`0.03 <= p_draw <= 0.65` or `0 < p_home + p_away < 0.97`),
         hard-rejecting 2-way DNB / cup-advancement lines that omit the draw outcome!
      3. Binary `["yes", "no"]` team-win question (`"Will <Team> win..."`) ONLY; rejects draw/tie,
         advance/qualify/extra-time/penalties, spreads/handicaps, totals, BTTS, halftime, and `is5050Outcome`.
      4. Short-TTE (`0 < tte_hours <= 48.0`) and strictly `allow_taker=False` (`PREGAME_PASSIVE_MAKER`).
    """
    lg_u = str(league or "").strip().upper()
    if lg_u not in T15E_SOCCER_ESPN_LEAGUES:
        return None
    if three_way is not True or str(game_state or "").strip().upper() != "PREGAME":
        return None
    if bool(is_5050_outcome) or str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if "disput" in str(uma_status or "").strip().lower():
        return None
    if tte_hours is None or not (0.0 < float(tte_hours) <= 48.0):
        return None

    has_3way_devig = False
    if p_draw is not None and 0.03 <= sf(p_draw, -1.0) <= 0.65:
        has_3way_devig = True
    elif p_home is not None and p_away is not None:
        sum_2w = sf(p_home, 0.0) + sf(p_away, 0.0)
        if 0.10 <= sum_2w < 0.97:
            has_3way_devig = True
    if not has_3way_devig:
        return None

    if outcomes is not None:
        outs_norm = [str(x or "").strip().lower() for x in outcomes]
        if outs_norm != ["yes", "no"]:
            return None

    q_s = str(question or "").strip()
    if not q_s or not _T15E_TEAM_WIN_QUESTION_RE.search(q_s) or _T15E_SOCCER_REJECT_RE.search(q_s):
        return None

    cand = evaluate_t2b_sports_sharp_anchor(
        market_id=market_id,
        event_id=event_id,
        question=q_s,
        team_name=team_name,
        p_sharp=p_sharp,
        game_state=game_state,
        yes_book=yes_book,
        no_book=no_book,
        volume_usd=volume_usd,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=min_maker_edge,
        max_edge_sanity=max_edge_sanity,
        allow_taker=False,
    )
    if cand is None or str(cand.get("execution_mode") or "") != "PREGAME_PASSIVE_MAKER":
        return None
    out = dict(cand)
    out["track"] = "T15E_ISOLATED_SOCCER_ML_SHARP_MAKER"
    out["cluster_id"] = f"SOCCER_ML:{event_id}"
    out["factor_key"] = f"SOCCER_ML:{event_id}"
    out["fee_type"] = "zero_fee_maker"
    out["league"] = lg_u
    return out


T15F_ALLOWED_EQUITY_TICKERS: frozenset[str] = frozenset({
    "NVDA",
    "TSLA",
    "AAPL",
    "MSFT",
    "AMZN",
    "META",
    "GOOGL",
    "AMD",
    "PLTR",
    "NFLX",
    "COIN",
    "MSTR",
})


_T15F_BARRIER_PHRASE_VETO_RE = re.compile(
    r"\b(?:hit|hits|reach|reaches|touch|touches|dip|dips|drop|drops|fall|falls|plunge|plunges|spike|spikes|climb|climbs)\b"
    r"|at\s+any\s+(?:point|time)|\(high\)|\(low\)",
    re.IGNORECASE,
)


def compute_t15f_equity_digital_fair_prob(
    *,
    contract_strike: float,
    underlying_spot: float,
    base_iv_annual: float,
    tte_var_days: float,
    direction: str = "ABOVE",
) -> Optional[Tuple[float, float, float]]:
    """
    Cornish-Fisher terminal digital probability `(p_yes, iv_at_strike, moneyness)` for pure `1:1`
    single-stock US equity `EXPIRY_DIGITAL` thresholds (`T15F`).
    """
    s_u = sf(underlying_spot, 0.0)
    k_c = sf(contract_strike, 0.0)
    iv_b = sf(base_iv_annual, 0.0)
    vdays = sf(tte_var_days, 0.0)
    if s_u <= 0.0 or k_c <= 0.0 or vdays <= 0.0 or not (0.08 <= iv_b <= 2.50):
        return None
    moneyness = k_c / s_u
    if not (0.45 <= moneyness <= 2.20):
        return None
    log_m = max(-0.35, min(0.35, math.log(max(1e-9, moneyness))))
    iv_k = max(0.08, min(2.20, iv_b * (1.0 - 0.16 * log_m)))
    eff_tte_cf = max(0.04, vdays) * (365.0 / 252.0)
    p_above = cornish_fisher_digital_above_prob(
        spot=s_u,
        strike=k_c,
        iv_annual=iv_k,
        tte_days=eff_tte_cf,
        skew_gamma1=-0.22,
        excess_kurt_gamma2=0.45,
        drift_annual=0.043,
    )
    if p_above is None:
        return None
    dir_u = str(direction or "ABOVE").strip().upper()
    p_yes = (1.0 - float(p_above)) if dir_u == "BELOW" else float(p_above)
    if not (0.005 < p_yes < 0.995):
        return None
    return float(p_yes), float(iv_k), float(moneyness)


def evaluate_t15f_isolated_equity_threshold_iv_maker(
    *,
    market_id: str,
    event_id: str,
    question: str,
    spot_symbol: str,
    asset_class: str,
    contract_kind: str,
    direction: str,
    contract_strike: float,
    underlying_spot: float,
    base_iv_annual: float,
    tte_days: float,
    tte_var_days: float,
    expiry_date_tag: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    strike_hi: Optional[float] = None,
    now_ts: Optional[float] = None,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.035,
    max_edge_sanity: float = 0.25,
    min_volume_usd: float = 250.0,
    max_book_spread: float = 0.08,
) -> Optional[Dict[str, Any]]:
    """
    `T15F_ISOLATED_EQUITY_THRESHOLD_IV_MAKER` (`PCL-183` Wave-16, Strictly Shadow-Only):
    Isolated pure `1:1` US single-stock equity (`NVDA`/`TSLA`/`AAPL`/`MSFT`/`AMZN`/`META`/`GOOGL`/
    `AMD`/`PLTR`/`NFLX`/`COIN`/`MSTR`) single-strike terminal `EXPIRY_DIGITAL` (`THRESHOLD`)
    Cornish-Fisher IV skew `0%`-fee `POST_ONLY_MAKER` strategy (Colab NB06 v2.3: `+1,460.8 bps`
    `THRESHOLD` CLV / `+678 bps` equity CLV, `PF=7.27`, eliminating `100%` of commodity futures/ETF
    unit-basis and touch-barrier bleeders).
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or "disput" in str(uma_status or "").strip().lower():
        return None
    sym_u = str(spot_symbol or "").strip().upper()
    ac_u = str(asset_class or "").strip().upper()
    if sym_u not in T15F_ALLOWED_EQUITY_TICKERS or ac_u != "EQUITY":
        return None
    if str(contract_kind or "").strip().upper() != "EXPIRY_DIGITAL" or strike_hi is not None:
        return None
    q_s = str(question or "").strip()
    ql = f" {q_s.lower()} "
    if not q_s or any(bad in ql for bad in _EQUITY_REJECT_KEYWORDS):
        return None
    if "between " in ql or _T15A_RANGE_VETO_RE.search(q_s) or _T15F_BARRIER_PHRASE_VETO_RE.search(q_s):
        return None
    if now_ts is not None and _is_equity_commodity_weekend_closed(float(now_ts)):
        return None

    tte_f = sf(tte_days, -1.0)
    vdays = sf(tte_var_days, 0.0)
    if not (0.08 <= tte_f <= 7.0) or vdays <= 0.0:
        return None
    if sf(volume_usd, 0.0) < float(min_volume_usd):
        return None

    s_u = sf(underlying_spot, 0.0)
    k_c = sf(contract_strike, 0.0)
    iv_b = sf(base_iv_annual, 0.0)
    cf_res = compute_t15f_equity_digital_fair_prob(
        contract_strike=k_c,
        underlying_spot=s_u,
        base_iv_annual=iv_b,
        tte_var_days=vdays,
        direction=direction,
    )
    if cf_res is None:
        return None
    p_yes, iv_k, moneyness = cf_res
    if not (0.05 <= p_yes <= 0.95):
        return None

    if not (yes_book.bids and yes_book.asks and no_book.bids and no_book.asks):
        return None
    if yes_book.spread > float(max_book_spread) or no_book.spread > float(max_book_spread):
        return None
    if not (0.03 <= yes_book.best_bid < yes_book.best_ask <= 0.97):
        return None
    if not (0.03 <= no_book.best_bid < no_book.best_ask <= 0.97):
        return None
    if not (0.18 <= yes_book.midpoint <= 0.85):
        return None
    yes_ask_notional = sum(float(px) * float(sz) for px, sz in yes_book.asks[:3])
    no_ask_notional = sum(float(px) * float(sz) for px, sz in no_book.asks[:3])
    if yes_ask_notional < 12.0 and no_ask_notional < 12.0:
        return None
    dir_u = str(direction or "ABOVE").strip().upper()

    exp_clean = re.sub(r"[^A-Za-z0-9_-]", "", str(expiry_date_tag or event_id or "UNK"))[:24] or "UNK"
    unc_band = 0.015
    lo = max(0.005, p_yes - unc_band)
    hi = min(0.995, p_yes + unc_band)
    cand = _score_taker_or_maker_candidate(
        track="T15F_ISOLATED_EQUITY_THRESHOLD_IV_MAKER",
        sub_engine="T15F_EQUITY_THRESHOLD_CF",
        market_id=str(market_id),
        event_id=str(event_id),
        cluster_id=f"EQTHR:{sym_u}:{exp_clean}",
        factor_key=f"EQTHR:{sym_u}:{exp_clean}",
        question=q_s,
        p_yes_lo=lo,
        p_yes_hi=hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="finance",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=float(min_maker_edge),
        min_taker_edge=0.99,
        max_edge_sanity=float(max_edge_sanity),
        quote_ttl_sec=900.0,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=unc_band,
        allow_taker=False,
        max_spread=float(max_book_spread),
        extra_fields={
            "spot_symbol": sym_u,
            "asset_class": "EQUITY",
            "contract_kind": "EXPIRY_DIGITAL",
            "direction": dir_u,
            "contract_strike": round(k_c, 4),
            "underlying_spot": round(s_u, 4),
            "moneyness": round(moneyness, 6),
            "iv_at_strike": round(iv_k, 4),
            "p_yes_fair": round(p_yes, 5),
            "tte_days": round(tte_f, 3),
            "tte_var_days": round(vdays, 3),
        },
    )
    if cand is None:
        return None
    _sd_f = str(cand.get("side") or "YES").upper()
    _ps_f = p_yes if _sd_f == "YES" else (1.0 - p_yes)
    _lim_f = sf(cand.get("limit_px"), sf(cand.get("entry_px"), 0.50))
    if _ps_f - 0.010 >= _lim_f + 0.030:
        cand["early_recycle_bid_px"] = round(min(0.990, _ps_f - 0.010), 4)
    return cand


# ---------------------------------------------------------------------------
# PCL-185 Wave-17: 4 Deribit-Equivalent Institutional Pricing Tracks (Shadow-Only)
#   1. `T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER`       (OPRA Strike-Chain Breeden-Litzenberger Equity/ETF/MCap)
#   2. `T17C_KALSHI_CDF_AND_FED_RATES_MAKER`           (Kalshi Monotone CDF Spline + KXFED Rate-Step Curve)
#   3. `T17E_BINANCE_EAPI_METALS_ALT_SMILE_MAKER`      (Binance EAPI Native XAU/XAG/BNB/DOGE + Kalshi Commodity CDF)
#   4. `T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER`   (Sub-12h 0DTE 4-Venue Diurnal + Per-Expiry F_T Alt Smile)
# ---------------------------------------------------------------------------

T17A_EQUITY_CHAIN_SPECS: Tuple[Tuple[Tuple[str, ...], Dict[str, str]], ...] = (
    # Explicit 1:1 ETFs first
    (("(spy)", " spy "), {"spot_symbol": "SPY", "option_symbol": "SPY", "asset_class": "ETF", "nasdaq_cls": "etf"}),
    (("(qqq)", " qqq "), {"spot_symbol": "QQQ", "option_symbol": "QQQ", "asset_class": "ETF", "nasdaq_cls": "etf"}),
    (("(ewy)", "south korea etf", " ewy "), {"spot_symbol": "EWY", "option_symbol": "EWY", "asset_class": "ETF", "nasdaq_cls": "etf"}),
    (("(gld)", " gld "), {"spot_symbol": "GLD", "option_symbol": "GLD", "asset_class": "ETF", "nasdaq_cls": "etf"}),
    (("(slv)", " slv "), {"spot_symbol": "SLV", "option_symbol": "SLV", "asset_class": "ETF", "nasdaq_cls": "etf"}),
    (("(uso)", " uso "), {"spot_symbol": "USO", "option_symbol": "USO", "asset_class": "ETF", "nasdaq_cls": "etf"}),
    # Single-stock equities with deep OPRA chains (1:1 USD/share)
    (("nvidia", "(nvda)", " nvda "), {"spot_symbol": "NVDA", "option_symbol": "NVDA", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    (("tesla", "(tsla)", " tsla "), {"spot_symbol": "TSLA", "option_symbol": "TSLA", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    (("apple", "(aapl)", " aapl "), {"spot_symbol": "AAPL", "option_symbol": "AAPL", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    (("microsoft", "(msft)", " msft "), {"spot_symbol": "MSFT", "option_symbol": "MSFT", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    (("amazon", "(amzn)", " amzn "), {"spot_symbol": "AMZN", "option_symbol": "AMZN", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    (("alphabet", "google", "(googl)", "(goog)", " googl "), {"spot_symbol": "GOOGL", "option_symbol": "GOOGL", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    (("meta platforms", "(meta)", " meta "), {"spot_symbol": "META", "option_symbol": "META", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    (("palantir", "(pltr)", " pltr "), {"spot_symbol": "PLTR", "option_symbol": "PLTR", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    (("coinbase", "(coin)", " coin "), {"spot_symbol": "COIN", "option_symbol": "COIN", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    (("microstrategy", "strategy inc", "(mstr)", " mstr "), {"spot_symbol": "MSTR", "option_symbol": "MSTR", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    (("micron", "(mu)", " mu "), {"spot_symbol": "MU", "option_symbol": "MU", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    (("advanced micro devices", "(amd)", " amd "), {"spot_symbol": "AMD", "option_symbol": "AMD", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    (("netflix", "(nflx)", " nflx "), {"spot_symbol": "NFLX", "option_symbol": "NFLX", "asset_class": "EQUITY", "nasdaq_cls": "stocks"}),
    # Index log-moneyness projected onto SPY/QQQ OPRA chains
    (("s&p 500", "(spx)", " spx "), {"spot_symbol": "^GSPC", "option_symbol": "SPY", "asset_class": "INDEX", "nasdaq_cls": "etf"}),
    (("nasdaq 100", "nasdaq-100", "(ndx)", " ndx "), {"spot_symbol": "^NDX", "option_symbol": "QQQ", "asset_class": "INDEX", "nasdaq_cls": "etf"}),
)

# Approximate diluted shares outstanding (billions) strictly for unit-safe market-cap projection when
# validated against live option spot (fail-closed if implied share price outside [0.50, 2.00] * spot).
T17A_MARKET_CAP_DILUTED_SHARES_B: Dict[str, float] = {
    "NVDA": 24.40,
    "AAPL": 15.00,
    "MSFT": 7.43,
    "GOOGL": 12.15,
    "AMZN": 10.60,
    "META": 2.52,
    "TSLA": 3.22,
}

_T17A_REJECT_KEYWORDS: Tuple[str, ...] = (
    "earnings",
    "eps",
    "revenue",
    "beat quarterly",
    "deliveries",
    "subscribers",
    "ceo",
    "acquire",
    "acquisition",
    "bankrupt",
    "default",
    "split",
    "dividend",
    "ipo",
    "largest company",
    "most valuable",
    "outperform",
    "flip ",
)

_T17A_MCAP_STRIKE_RE = re.compile(
    r"(?:above|below|over|under|reach|hit|exceed|finish(?:es)?(?:\s+above|\s+below)?|"
    r"close(?:s)?(?:\s+above|\s+below)?|be\s+(?:above|below|over|under|at\s+least|less\s+than|more\s+than)?)\s*"
    r"\$?([0-9][0-9,]*(?:\.[0-9]+)?)\s*(trillion|billion|[tb])\b",
    re.IGNORECASE,
)

_T17A_RANGE_STRIKE_RE = re.compile(
    r"\bbetween\s+\$?([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:-|–|—|to|and)\s*\$?([0-9][0-9,]*(?:\.[0-9]+)?)\b",
    re.IGNORECASE,
)

_T17A_TRAILING_SCALE_WORD_RE = re.compile(r"^\s*(?:million|billion|trillion)\b", re.IGNORECASE)
_T17A_DOLLAR_HYPHEN_RANGE_RE = re.compile(
    r"(?:\$([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:-|–|—)\s*\$([0-9][0-9,]*(?:\.[0-9]+)?)\b|(?:close|closes|finish|finishes|settle|settles|end|ends)\s+(?:at\s+)?\$([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:-|–|—)\s*\$?([0-9][0-9,]*(?:\.[0-9]+)?)\b)",
    re.IGNORECASE,
)
_T17A_INEQ_STRIKE_RE = re.compile(
    r"(?:close|closes|finish|finishes|settle|settles|end|ends)\s+(?:at\s+)?([<>])\s*\$?([0-9][0-9,]*(?:\.[0-9]+)?)([tbm])?\b|([<>])\s*\$([0-9][0-9,]*(?:\.[0-9]+)?)([tbm])?\b",
    re.IGNORECASE,
)


def parse_t17a_strike_chain_question(
    question: str,
    *,
    event_title: str = "",
) -> Optional[Dict[str, Any]]:
    """
    PCL-185 (`T17A`): Parses Polymarket single-stock / ETF / index strike, range, barrier, or
    single-company market-cap contracts into a unit-safe OPRA option-chain descriptor.
    """
    q_raw = str(question or "").strip()
    if not q_raw:
        return None
    ql = q_raw.lower()
    etl = str(event_title or "").lower()
    blob = f" {ql} {etl} "
    if any(bad in blob for bad in _T17A_REJECT_KEYWORDS):
        return None
    if any(ct in blob for ct in _T15A_CRYPTO_EXCLUDE_TOKENS):
        return None

    spec: Optional[Dict[str, str]] = None
    for aliases, cand_spec in T17A_EQUITY_CHAIN_SPECS:
        if any(al in blob for al in aliases):
            spec = dict(cand_spec)
            break
    if spec is None:
        return None

    # 1. Single-company Market Cap ladder (`Nvidia's Market Cap above $3.5T` -> `K_share = MCap / diluted_shares`)
    if "market cap" in blob:
        sym_mc = spec["spot_symbol"]
        sh_b = T17A_MARKET_CAP_DILUTED_SHARES_B.get(sym_mc)
        if sh_b is None or sh_b <= 0.0:
            return None
        m_mc = _T17A_MCAP_STRIKE_RE.search(q_raw)
        if not m_mc:
            return None
        raw_v = sf(m_mc.group(1).replace(",", ""), 0.0)
        unit_mc = str(m_mc.group(2) or "").lower()
        mcap_b = raw_v * (1000.0 if unit_mc in ("t", "trillion") else 1.0)
        if not (50.0 <= mcap_b <= 20000.0):
            return None
        k_share = round(mcap_b / sh_b, 4)
        is_below_mc = bool(re.search(r"\b(below|under|less than|lower)\b|<\s*\$?", ql))
        return {
            **spec,
            "strike": k_share,
            "strike_hi": None,
            "direction": "BELOW" if is_below_mc else "ABOVE",
            "contract_kind": "MARKET_CAP_DIGITAL",
            "mcap_billions": round(mcap_b, 3),
        }

    # 2. Finite Range bracket (`between $120 and $130` or `$6,500-$7,000`)
    if "between " in ql:
        m_rg = _T17A_RANGE_STRIKE_RE.search(q_raw)
        if not m_rg:
            return None
        k_lo = sf(m_rg.group(1).replace(",", ""), 0.0)
        k_hi = sf(m_rg.group(2).replace(",", ""), 0.0)
        if not (1.0 <= k_lo < k_hi <= 100000.0):
            return None
        return {
            **spec,
            "strike": k_lo,
            "strike_hi": k_hi,
            "direction": "RANGE",
            "contract_kind": "EXPIRY_RANGE",
        }

    m_drg = _T17A_DOLLAR_HYPHEN_RANGE_RE.search(q_raw)
    if (
        m_drg is not None
        and re.search(r"\b(close|closes|finish|finishes|settle|settles|end|ends)\b", blob)
        and not re.search(r"\b(hit|hits|touch|touches|reach|reaches|dip|dips|drop|drops)\b", ql)
    ):
        q_rest = q_raw[:m_drg.start()] + q_raw[m_drg.end():]
        if (
            not _T17A_TRAILING_SCALE_WORD_RE.match(q_raw[m_drg.end():])
            and not _T15A_RANGE_VETO_RE.search(q_rest)
        ):
            s_lo_raw = m_drg.group(1) or m_drg.group(3) or ""
            s_hi_raw = m_drg.group(2) or m_drg.group(4) or ""
            k_lo = sf(s_lo_raw.replace(",", ""), 0.0)
            k_hi = sf(s_hi_raw.replace(",", ""), 0.0)
            if 1.0 <= k_lo < k_hi <= 100000.0:
                return {
                    **spec,
                    "strike": k_lo,
                    "strike_hi": k_hi,
                    "direction": "RANGE",
                    "contract_kind": "EXPIRY_RANGE",
                }
        return None

    if _T15A_RANGE_VETO_RE.search(q_raw):
        return None

    m_st = _T15A_STRIKE_RE.search(q_raw)
    if m_st is not None:
        if m_st.group(2) or _T17A_TRAILING_SCALE_WORD_RE.match(q_raw[m_st.end():]):
            return None
        strike_val = sf(m_st.group(1).replace(",", ""), 0.0)
    else:
        m_iq = _T17A_INEQ_STRIKE_RE.search(q_raw)
        if m_iq is None:
            return None
        scale_sfx = m_iq.group(3) or m_iq.group(6)
        if scale_sfx or _T17A_TRAILING_SCALE_WORD_RE.match(q_raw[m_iq.end():]):
            return None
        strike_raw = m_iq.group(2) or m_iq.group(5) or ""
        strike_val = sf(strike_raw.replace(",", ""), 0.0)
    if not (1.0 <= strike_val <= 100000.0):
        return None

    is_below = bool(
        "(low)" in ql
        or re.search(r"<\s*\$?", ql)
        or re.search(r"\b(dip|dips|drop|drops|fall|falls|below|under|less than|lower)\b", ql)
    )
    direction = "BELOW" if is_below else "ABOVE"
    if (
        re.search(
            r"\b(hit|hits|reach|reaches|touch|touches|dip|dips|drop|drops|fall|falls|plunge|plunges|spike|spikes|climb|climbs)\b"
            r"|at\s+any\s+(?:point|time)",
            ql,
        )
        or "(high)" in ql
        or "(low)" in ql
    ):
        contract_kind = "BARRIER_ONETOUCH"
    elif re.search(r"\b(close|closes|finish|finishes|settle|settles|above|below|over|under)\b", ql):
        contract_kind = "EXPIRY_DIGITAL"
    else:
        return None

    return {
        **spec,
        "strike": strike_val,
        "strike_hi": None,
        "direction": direction,
        "contract_kind": contract_kind,
    }


def _invert_bs_vanilla_iv(
    *,
    spot: float,
    strike: float,
    t_yr: float,
    r_annual: float,
    option_mid: float,
    is_call: bool,
) -> Optional[float]:
    """
    Exact monotonic Black-Scholes vanilla option IV bisection (`0.05..2.50`, 36 iterations).
    Strictly unique root everywhere (immune to the OTM two-positive-root digital `d2` trap).
    """
    if spot <= 0.0 or strike <= 0.0 or t_yr <= 1e-6 or option_mid <= 0.0:
        return None
    disc = math.exp(-float(r_annual) * t_yr)
    intrinsic = max(0.0, spot - strike * disc) if is_call else max(0.0, strike * disc - spot)
    if option_mid <= intrinsic + 1e-6:
        return None

    def _px(sig: float) -> float:
        st = sig * math.sqrt(t_yr)
        d1 = (math.log(spot / strike) + (float(r_annual) + 0.5 * sig * sig) * t_yr) / st
        d2 = d1 - st
        if is_call:
            return spot * norm_cdf(d1) - strike * disc * norm_cdf(d2)
        return strike * disc * norm_cdf(-d2) - spot * norm_cdf(-d1)

    lo_s, hi_s = 0.05, 2.50
    if _px(lo_s) > option_mid or _px(hi_s) < option_mid:
        return None
    for _ in range(36):
        mid_s = 0.5 * (lo_s + hi_s)
        if _px(mid_s) < option_mid:
            lo_s = mid_s
        else:
            hi_s = mid_s
    return 0.5 * (lo_s + hi_s)


def compute_opra_call_put_spread_bl_bounds(
    chain_strikes: Sequence[Mapping[str, Any]],
    *,
    spot: float,
    target_strike: float,
    opt_tte_days: float,
    target_tte_days: Optional[float] = None,
    r_annual: float = 0.043,
    max_rel_spread: float = 0.45,
    max_bracket_width_pct: float = 0.14,
) -> Optional[Dict[str, Any]]:
    """
    PCL-185 (`T17A`): Non-parametric Breeden-Litzenberger digital probability `P(S_T > K)`
    computed from adjacent listed OPRA strike pairs `m_j = 0.5*(K_j + K_{j+1})`:
      - Call spreads `e^{rT}(C(K_j) - C(K_{j+1})) / (K_{j+1} - K_j)` for `K >= 0.99 * S`
      - Put spreads `1 - e^{rT}(P(K_{j+1}) - P(K_j)) / (K_{j+1} - K_j)` for `K < 0.99 * S`
    Fits a monotone survival curve over midpoint coordinates `{m_j}` and probit-interpolates
    `S(target_strike)` strictly inside `[m_first, m_last]` (zero midpoint/endpoint bias!).
    Inverts strike-local BS implied volatility via strictly monotonic vanilla option price bisection.
    """
    s_val = sf(spot, 0.0)
    k_tgt = sf(target_strike, 0.0)
    t_opt_d = sf(opt_tte_days, 0.0)
    if s_val <= 0.0 or k_tgt <= 0.0 or t_opt_d <= 0.02:
        return None
    t_tgt_d = sf(target_tte_days, t_opt_d) if target_tte_days is not None else t_opt_d
    if t_tgt_d <= 0.02:
        return None
    if abs(t_opt_d - t_tgt_d) > max(4.5, 0.55 * max(t_opt_d, t_tgt_d)):
        return None

    t_opt_yr = max(1e-5, t_opt_d / 365.0)
    t_tgt_yr = max(1e-5, t_tgt_d / 365.0)
    disc_inv = math.exp(float(r_annual) * t_opt_yr)

    calls: List[Tuple[float, float, float, float]] = []
    puts: List[Tuple[float, float, float, float]] = []
    for row in chain_strikes or ():
        if not isinstance(row, Mapping):
            continue
        k = sf(row.get("strike"), 0.0)
        if k <= 0.0:
            continue
        cb = sf(row.get("c_bid"), -1.0)
        ca = sf(row.get("c_ask"), -1.0)
        if 0.0 < cb < ca:
            cm = 0.5 * (cb + ca)
            if (ca - cb) / max(1e-6, cm) <= float(max_rel_spread):
                calls.append((k, cb, ca, cm))
        pb = sf(row.get("p_bid"), -1.0)
        pa = sf(row.get("p_ask"), -1.0)
        if 0.0 < pb < pa:
            pm = 0.5 * (pb + pa)
            if (pa - pb) / max(1e-6, pm) <= float(max_rel_spread):
                puts.append((k, pb, pa, pm))

    def _eval_wing(rows: List[Tuple[float, float, float, float]], is_call: bool) -> Optional[Dict[str, Any]]:
        if len(rows) < 2:
            return None
        by_k: Dict[float, Tuple[float, float, float, float]] = {}
        for item in rows:
            k_r = round(item[0], 4)
            prev = by_k.get(k_r)
            if prev is None or (item[2] - item[1]) < (prev[2] - prev[1]):
                by_k[k_r] = item
        ordered = [by_k[k] for k in sorted(by_k.keys())]
        if len(ordered) < 2:
            return None

        # Compute exact MVT midpoint survival estimates `S(0.5*(K_j + K_{j+1}))` across consecutive pairs
        mid_pts: List[Tuple[float, float, float, float, float, float]] = []  # (k_mid, p_lo, p_mid, p_hi, k1, k2)
        for idx in range(len(ordered) - 1):
            k1, b1, a1, m1 = ordered[idx]
            k2, b2, a2, m2 = ordered[idx + 1]
            dk = k2 - k1
            if dk <= 1e-6 or (dk / s_val) > float(max_bracket_width_pct):
                continue
            if is_call:
                raw_diff = m1 - m2
                if raw_diff <= 0.0:
                    continue
                p_m = disc_inv * (raw_diff / dk)
            else:
                raw_diff = m2 - m1
                if raw_diff <= 0.0:
                    continue
                p_m = 1.0 - disc_inv * (raw_diff / dk)
            if not (0.004 <= p_m <= 0.996):
                continue
            sp_hw = max(0.008, min(0.060, disc_inv * (0.35 * ((a1 - b1) + (a2 - b2))) / dk))
            k_mid = 0.5 * (k1 + k2)
            mid_pts.append((k_mid, max(0.002, p_m - sp_hw), p_m, min(0.998, p_m + sp_hw), k1, k2))
        if not mid_pts:
            return None

        # Require `k_tgt` inside `[m_first, m_last]` (or exact match to a single midpoint within 1e-4)
        p_opt_mid: Optional[float] = None
        hw_opt = 0.015
        k1_rep, k2_rep = mid_pts[0][4], mid_pts[0][5]
        if len(mid_pts) == 1:
            if abs(k_tgt - mid_pts[0][0]) > 1e-4 * s_val:
                return None
            p_opt_mid = mid_pts[0][2]
            hw_opt = max(0.010, 0.5 * (mid_pts[0][3] - mid_pts[0][1]))
        else:
            cdf_wing = fit_monotone_kalshi_survival_cdf(
                [(pt[0], pt[1], pt[3]) for pt in mid_pts], max_spread=0.14
            )
            if len(cdf_wing) < 2:
                return None
            if k_tgt < cdf_wing[0][0] - 1e-6 or k_tgt > cdf_wing[-1][0] + 1e-6:
                return None
            pb_w = interpolate_kalshi_cdf_prob_bounds(cdf_wing, k_tgt, direction="ABOVE")
            if pb_w is None:
                return None
            p_opt_mid = float(pb_w[1])
            hw_opt = max(0.010, min(0.065, 0.5 * (float(pb_w[2]) - float(pb_w[0]))))
            # Pick nearest pair for reporting `(k1, k2)`
            nearest_pt = min(mid_pts, key=lambda pt: abs(pt[0] - k_tgt))
            k1_rep, k2_rep = nearest_pt[4], nearest_pt[5]

        # Monotonic vanilla BS IV bisection from the 1-2 listed strikes closest to `k_tgt`
        near_rows = sorted(ordered, key=lambda rec: abs(rec[0] - k_tgt))[:2]
        iv_vals: List[float] = []
        for nr in near_rows:
            iv_r = _invert_bs_vanilla_iv(
                spot=s_val, strike=nr[0], t_yr=t_opt_yr, r_annual=float(r_annual),
                option_mid=nr[3], is_call=is_call,
            )
            if iv_r is not None:
                iv_vals.append(iv_r)
        iv_loc = (sum(iv_vals) / len(iv_vals)) if iv_vals else None

        return {
            "p_above_opt_mid": max(0.005, min(0.995, p_opt_mid)),
            "half_width": hw_opt,
            "iv_local": iv_loc,
            "wing": "CALL_SPREAD" if is_call else "PUT_SPREAD",
            "k1": round(k1_rep, 4),
            "k2": round(k2_rep, 4),
        }

    primary_call = k_tgt >= (s_val * 0.99)
    res = _eval_wing(calls if primary_call else puts, is_call=primary_call)
    if res is None:
        res = _eval_wing(puts if primary_call else calls, is_call=(not primary_call))
    if res is None:
        return None

    p_opt = float(res["p_above_opt_mid"])
    hw = float(res["half_width"])
    iv_local: Optional[float] = res.get("iv_local")

    p_final = p_opt
    if abs(t_opt_d - t_tgt_d) > 0.25 and iv_local is not None:
        # Preserve exact non-parametric smile delta while time-scaling calendar variance from `t_opt_yr` -> `t_tgt_yr`
        st_opt = max(1e-6, iv_local * math.sqrt(t_opt_yr))
        d2_opt = (math.log(s_val / k_tgt) + (float(r_annual) - 0.5 * iv_local * iv_local) * t_opt_yr) / st_opt
        smile_z_shift = norm_ppf(max(0.005, min(0.995, p_opt))) - d2_opt
        st_tgt = max(1e-6, iv_local * math.sqrt(t_tgt_yr))
        d2_tgt = (math.log(s_val / k_tgt) + (float(r_annual) - 0.5 * iv_local * iv_local) * t_tgt_yr) / st_tgt
        p_final = max(0.005, min(0.995, norm_cdf(d2_tgt + max(-0.45, min(0.45, smile_z_shift)))))
        time_gap_pen = min(0.025, 0.015 * abs(t_opt_d - t_tgt_d) / max(1.0, t_tgt_d))
        hw = min(0.075, hw + time_gap_pen)
    elif abs(t_opt_d - t_tgt_d) > 1.0:
        return None

    return {
        "p_above_mid": round(p_final, 5),
        "p_above_lo": round(max(0.005, p_final - hw), 5),
        "p_above_hi": round(min(0.995, p_final + hw), 5),
        "half_width": round(hw, 5),
        "iv_local": round(iv_local, 4) if iv_local is not None else None,
        "wing": res["wing"],
        "k1": res["k1"],
        "k2": res["k2"],
    }


def evaluate_t17a_strike_chain_bl_equity_smile_maker(
    *,
    market_id: str,
    event_id: str,
    question: str,
    spot_symbol: str,
    option_symbol: str,
    asset_class: str,
    contract_kind: str,
    direction: str,
    contract_strike: float,
    underlying_spot: float,
    option_proxy_spot: Optional[float],
    chain_strikes: Sequence[Mapping[str, Any]],
    opt_tte_days: float,
    tte_days: float,
    tte_var_days: float,
    expiry_date_tag: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    strike_hi: Optional[float] = None,
    now_ts: Optional[float] = None,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.035,
    max_edge_sanity: float = 0.25,
    min_volume_usd: float = 250.0,
    max_book_spread: float = 0.08,
) -> Optional[Dict[str, Any]]:
    """
    `T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER` (`PCL-185` Wave-17, Strictly Shadow-Only):
    Non-parametric OPRA strike-chain Breeden-Litzenberger (`(C(K1)-C(K2))/(K2-K1)` / Put-spread)
    `0%`-fee `POST_ONLY_MAKER` pricer for US single stocks, ETFs (`SPY`/`QQQ`/`EWY`/`GLD`/`SLV`/`USO`),
    indices (`^GSPC -> SPY`, `^NDX -> QQQ`), and diluted-share-projected single-stock Market Cap ladders.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or "disput" in str(uma_status or "").strip().lower():
        return None
    if now_ts is not None and _is_equity_commodity_weekend_closed(float(now_ts)):
        return None
    tte_f = sf(tte_days, -1.0)
    if not (0.08 <= tte_f <= 21.0) or sf(volume_usd, 0.0) < float(min_volume_usd):
        return None
    if not (yes_book.bids and yes_book.asks and no_book.bids and no_book.asks):
        return None
    if yes_book.spread > float(max_book_spread) or no_book.spread > float(max_book_spread):
        return None
    if not (0.03 <= yes_book.best_bid < yes_book.best_ask <= 0.97):
        return None
    if not (0.03 <= no_book.best_bid < no_book.best_ask <= 0.97):
        return None
    yes_ask_notional = sum(float(px) * float(sz) for px, sz in yes_book.asks[:3])
    no_ask_notional = sum(float(px) * float(sz) for px, sz in no_book.asks[:3])
    if yes_ask_notional < 12.0 and no_ask_notional < 12.0:
        return None

    ac_u = str(asset_class or "EQUITY").strip().upper()
    kind_u = str(contract_kind or "EXPIRY_DIGITAL").strip().upper()
    dir_u = str(direction or "ABOVE").strip().upper()

    basis = project_t15a_unit_safe_strike_basis(
        contract_strike,
        underlying_spot=underlying_spot,
        option_proxy_spot=option_proxy_spot,
        asset_class=ac_u,
    )
    if not basis.get("valid"):
        return None
    s_opt = float(basis["effective_option_spot"])
    k_opt = float(basis["effective_option_strike"])

    bl_lo = compute_opra_call_put_spread_bl_bounds(
        chain_strikes,
        spot=s_opt,
        target_strike=k_opt,
        opt_tte_days=opt_tte_days,
        target_tte_days=tte_f,
    )
    if bl_lo is None:
        return None

    if kind_u == "EXPIRY_RANGE" and strike_hi is not None and float(strike_hi) > float(contract_strike):
        basis_hi = project_t15a_unit_safe_strike_basis(
            float(strike_hi),
            underlying_spot=underlying_spot,
            option_proxy_spot=option_proxy_spot,
            asset_class=ac_u,
        )
        if not basis_hi.get("valid"):
            return None
        bl_hi = compute_opra_call_put_spread_bl_bounds(
            chain_strikes,
            spot=s_opt,
            target_strike=float(basis_hi["effective_option_strike"]),
            opt_tte_days=opt_tte_days,
            target_tte_days=tte_f,
        )
        if bl_hi is None:
            return None
        p_yes_mid = max(0.005, min(0.995, float(bl_lo["p_above_mid"]) - float(bl_hi["p_above_mid"])))
        p_yes_lo = max(0.005, float(bl_lo["p_above_lo"]) - float(bl_hi["p_above_hi"]))
        p_yes_hi = min(0.995, float(bl_lo["p_above_hi"]) - float(bl_hi["p_above_lo"]))
        if p_yes_lo > p_yes_hi or (p_yes_hi - p_yes_lo) > 0.14:
            return None
    elif kind_u == "BARRIER_ONETOUCH":
        # Reject already-breached barriers fail-closed (Bucket 1 post-clinch territory)
        if (dir_u != "BELOW" and float(underlying_spot) >= float(contract_strike)) or (
            dir_u == "BELOW" and float(underlying_spot) <= float(contract_strike)
        ):
            return None
        iv_loc = bl_lo.get("iv_local")
        if iv_loc is None or not (0.08 <= float(iv_loc) <= 2.20):
            return None
        # Match `iv_local`'s exact calendar `/365.0` clock basis (prevents 365/252 double-counting!)
        t_yr_b = max(1e-5, tte_f / 365.0)
        iv_k = float(iv_loc)
        bgk_shift = 0.5826 * iv_k * math.sqrt(1.0 / (365.0 * 26.0))
        st = iv_k * math.sqrt(t_yr_b)
        if dir_u != "BELOW":
            k_eff = k_opt * math.exp(bgk_shift)
            x = math.log(max(1.0001, k_eff / s_opt))
            mu = 0.043 - 0.5 * iv_k * iv_k
        else:
            k_eff = k_opt * math.exp(-bgk_shift)
            x = math.log(max(1.0001, s_opt / k_eff))
            mu = -(0.043 - 0.5 * iv_k * iv_k)
        p1 = norm_cdf((-x + mu * t_yr_b) / max(1e-6, st))
        expo = max(-25.0, min(25.0, (2.0 * mu * x) / max(1e-8, iv_k * iv_k)))
        p2 = math.exp(expo) * norm_cdf((-x - mu * t_yr_b) / max(1e-6, st))
        p_yes_mid = max(0.005, min(0.995, p1 + p2))
        hw_b = min(0.065, float(bl_lo["half_width"]) + 0.015)
        p_yes_lo = max(0.005, p_yes_mid - hw_b)
        p_yes_hi = min(0.995, p_yes_mid + hw_b)
    else:
        if dir_u == "BELOW":
            p_yes_mid = 1.0 - float(bl_lo["p_above_mid"])
            p_yes_lo = 1.0 - float(bl_lo["p_above_hi"])
            p_yes_hi = 1.0 - float(bl_lo["p_above_lo"])
        else:
            p_yes_mid = float(bl_lo["p_above_mid"])
            p_yes_lo = float(bl_lo["p_above_lo"])
            p_yes_hi = float(bl_lo["p_above_hi"])

    if not (0.04 <= p_yes_mid <= 0.96) or (p_yes_hi - p_yes_lo) > 0.14:
        return None

    sym_clean = re.sub(r"[^A-Za-z0-9]", "", str(spot_symbol or "UNK")).upper() or "UNK"
    exp_clean = re.sub(r"[^A-Za-z0-9_-]", "", str(expiry_date_tag or event_id or "UNK"))[:24] or "UNK"
    cand = _score_taker_or_maker_candidate(
        track="T17A_STRIKE_CHAIN_BL_EQUITY_SMILE_MAKER",
        sub_engine=f"T17A_{kind_u}_{bl_lo['wing']}",
        market_id=str(market_id),
        event_id=str(event_id),
        cluster_id=f"T17A:{sym_clean}:{exp_clean}",
        factor_key=f"T17A:{sym_clean}:{exp_clean}",
        question=str(question or ""),
        p_yes_lo=p_yes_lo,
        p_yes_hi=p_yes_hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="finance",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=float(min_maker_edge),
        min_taker_edge=0.99,
        max_edge_sanity=float(max_edge_sanity),
        quote_ttl_sec=900.0,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=max(0.015, 0.5 * (p_yes_hi - p_yes_lo)),
        allow_taker=False,
        max_spread=float(max_book_spread),
        extra_fields={
            "spot_symbol": str(spot_symbol),
            "option_symbol": str(option_symbol),
            "asset_class": ac_u,
            "contract_kind": kind_u,
            "direction": dir_u,
            "contract_strike": round(float(contract_strike), 4),
            "effective_option_spot": round(s_opt, 4),
            "effective_option_strike": round(k_opt, 4),
            "opra_k1": bl_lo["k1"],
            "opra_k2": bl_lo["k2"],
            "opra_wing": bl_lo["wing"],
            "iv_local": bl_lo.get("iv_local"),
            "p_yes_fair": round(p_yes_mid, 5),
            "tte_days": round(tte_f, 3),
        },
    )
    if cand is None:
        return None
    _sd_17a = str(cand.get("side") or "YES").upper()
    _ps_17a = p_yes_mid if _sd_17a == "YES" else (1.0 - p_yes_mid)
    _lim_17a = sf(cand.get("limit_px"), sf(cand.get("entry_px"), 0.50))
    if _ps_17a - 0.010 >= _lim_17a + 0.030:
        cand["early_recycle_bid_px"] = round(min(0.990, _ps_17a - 0.010), 4)
    return cand


def fit_monotone_kalshi_survival_cdf(
    strike_quotes: Sequence[Tuple[float, float, float]],
    *,
    max_spread: float = 0.08,
) -> List[Tuple[float, float, float, float]]:
    """
    PCL-185 (`T17C` / `T17E`): Fits an arbitrage-free non-increasing survival curve
    `S(K) = P(X > K)` across all liquid two-sided Kalshi strikes `[(strike, yes_bid, yes_ask)]`.
    Applies isotonic Pool-Adjacent-Violators (PAV) on midpoints and monotone lower/upper bid-ask
    envelopes so `S(K_1) >= S(K_2)` holds strictly for all `K_1 < K_2`.
    Returns sorted `[(strike, s_lo, s_mid, s_hi), ...]`.
    """
    by_k: Dict[float, Tuple[float, float]] = {}
    for item in strike_quotes or ():
        if not isinstance(item, (tuple, list)) or len(item) < 3:
            continue
        k = sf(item[0], -1e18)
        yb = sf(item[1], -1.0)
        ya = sf(item[2], -1.0)
        if k <= -1e17 or not (0.0005 <= yb < ya <= 0.9995) or (ya - yb) > float(max_spread) + 1e-9:
            continue
        kr = round(k, 4)
        prev = by_k.get(kr)
        if prev is None or (ya - yb) < (prev[1] - prev[0]):
            by_k[kr] = (yb, ya)
    if len(by_k) < 2:
        return []

    ks = sorted(by_k.keys())
    mids = [0.5 * (by_k[k][0] + by_k[k][1]) for k in ks]
    # Non-increasing PAV on `mids`
    blocks: List[List[float]] = []  # [sum_val, count]
    for mv in mids:
        blocks.append([mv, 1.0])
        while len(blocks) >= 2 and (blocks[-2][0] / blocks[-2][1]) < (blocks[-1][0] / blocks[-1][1]):
            b_last = blocks.pop()
            blocks[-1][0] += b_last[0]
            blocks[-1][1] += b_last[1]
    iso_mids: List[float] = []
    for s_sum, cnt in blocks:
        avg = max(0.0005, min(0.9995, s_sum / cnt))
        iso_mids.extend([avg] * int(round(cnt)))

    # Monotone lower envelope (non-increasing left->right via reverse running max)
    raw_los = [by_k[k][0] for k in ks]
    raw_his = [by_k[k][1] for k in ks]
    mono_hi: List[float] = []
    run_min = 0.9995
    for hi_v in raw_his:
        run_min = min(run_min, hi_v)
        mono_hi.append(run_min)
    mono_lo_rev: List[float] = []
    run_max = 0.0005
    for lo_v in reversed(raw_los):
        run_max = max(run_max, lo_v)
        mono_lo_rev.append(run_max)
    mono_lo = list(reversed(mono_lo_rev))

    out: List[Tuple[float, float, float, float]] = []
    for k, lo_v, mid_v, hi_v in zip(ks, mono_lo, iso_mids, mono_hi):
        lo_c = max(0.0005, min(mid_v, lo_v))
        hi_c = min(0.9995, max(mid_v, hi_v))
        out.append((k, round(lo_c, 5), round(mid_v, 5), round(hi_c, 5)))
    return out


def interpolate_kalshi_cdf_prob_bounds(
    cdf_curve: Sequence[Tuple[float, float, float, float]],
    target_strike: float,
    *,
    direction: str = "ABOVE",
    strike_hi: Optional[float] = None,
) -> Optional[Tuple[float, float, float]]:
    """
    PCL-185 (`T17C` / `T17E`): Probit-space monotone interpolation on a fitted Kalshi survival
    curve `[(k, s_lo, s_mid, s_hi)]` returning `(p_yes_lo, p_yes_mid, p_yes_hi)` for ANY
    intermediate threshold (`ABOVE`/`BELOW`) or finite range (`[target_strike, strike_hi]`).
    Never extrapolates blindly outside `[k_min, k_max]` (except tight dominance tails `<= 0.04` / `>= 0.96`).
    """
    if not cdf_curve or len(cdf_curve) < 2:
        return None

    def _eval_survival(k_q: float) -> Optional[Tuple[float, float, float]]:
        k0, lo0, m0, hi0 = cdf_curve[0]
        kn, lon, mn, hin = cdf_curve[-1]
        if k_q < k0 - 1e-6:
            if m0 >= 0.96:
                return (lo0, m0, 0.998)
            return None
        if k_q > kn + 1e-6:
            if mn <= 0.04:
                return (0.002, mn, hi0 if kn == k0 else hin)
            return None
        for idx, (ki, loi, mi, hii) in enumerate(cdf_curve):
            if abs(ki - k_q) <= 1e-5:
                return (loi, mi, hii)
            if idx + 1 < len(cdf_curve):
                kj, loj, mj, hij = cdf_curve[idx + 1]
                if ki < k_q < kj:
                    alpha = (k_q - ki) / max(1e-9, kj - ki)
                    z_lo = (1.0 - alpha) * norm_ppf(max(0.002, min(0.998, loi))) + alpha * norm_ppf(max(0.002, min(0.998, loj)))
                    z_m = (1.0 - alpha) * norm_ppf(max(0.002, min(0.998, mi))) + alpha * norm_ppf(max(0.002, min(0.998, mj)))
                    z_hi = (1.0 - alpha) * norm_ppf(max(0.002, min(0.998, hii))) + alpha * norm_ppf(max(0.002, min(0.998, hij)))
                    # Interior interpolation conservatism cushion (max +0.008 at midpoint between strikes)
                    interp_pen = 0.008 * 4.0 * alpha * (1.0 - alpha)
                    s_m = max(0.002, min(0.998, norm_cdf(z_m)))
                    s_lo = max(0.002, min(s_m, norm_cdf(z_lo) - interp_pen))
                    s_hi = min(0.998, max(s_m, norm_cdf(z_hi) + interp_pen))
                    return (s_lo, s_m, s_hi)
        return None

    k_lo_q = sf(target_strike, -1e18)
    s1 = _eval_survival(k_lo_q)
    if s1 is None:
        return None
    dir_u = str(direction or "ABOVE").strip().upper()
    if strike_hi is not None and float(strike_hi) > k_lo_q:
        s2 = _eval_survival(float(strike_hi))
        if s2 is None:
            return None
        p_m = max(0.002, min(0.998, s1[1] - s2[1]))
        p_lo = max(0.002, min(p_m, s1[0] - s2[2]))
        p_hi = min(0.998, max(p_m, s1[2] - s2[0]))
        return (round(p_lo, 5), round(p_m, 5), round(p_hi, 5))
    if dir_u == "BELOW":
        return (round(1.0 - s1[2], 5), round(1.0 - s1[1], 5), round(1.0 - s1[0], 5))
    return (round(s1[0], 5), round(s1[1], 5), round(s1[2], 5))


def derive_kxfed_cut_count_bounds(
    kxfed_curve: Sequence[Tuple[float, float, float, float]],
    *,
    current_upper_rate_pct: float,
    n_cuts: int,
    op: str = "EXACT",  # "EXACT" | "AT_LEAST" | "AT_MOST"
) -> Optional[Tuple[float, float, float]]:
    """
    PCL-185 (`T17C`): Maps a monotone Kalshi `KXFED` upper-bound target-rate survival curve
    `S(r) = P(Rate_upper > r)` into cumulative 25 bps Fed cut-count probabilities (`0, 1, 2, ...` cuts).
    """
    if not kxfed_curve or len(kxfed_curve) < 2 or n_cuts < 0 or current_upper_rate_pct <= 0.25:
        return None
    # PCL-189 (`P1-2`): Fail closed when `KXFED` prices material (>8%) probability of net rate hikes
    # above `current_upper_rate_pct` (avoiding hike-path ambiguity), and treat `0` cuts (`EXACT 0`) as
    # `Rate >= current_upper_rate_pct` (`AT_MOST 0` cuts) so any sub-8% hike tail is included in `0 cuts`.
    s_cur = interpolate_kalshi_cdf_prob_bounds(kxfed_curve, round(float(current_upper_rate_pct), 4), direction="ABOVE")
    if s_cur is not None and float(s_cur[2]) > 0.08:
        return None
    op_u = str(op or "EXACT").strip().upper()
    if int(n_cuts) == 0 and op_u == "EXACT":
        op_u = "AT_MOST"
    r_target = round(float(current_upper_rate_pct) - 0.25 * int(n_cuts), 4)
    # `KXFED` strikes are upper-bound thresholds (`Above 4.25%` means `Rate > 4.25%`, i.e., `>= 4.50%`).
    # Exact rate == r_target corresponds to `P(r_target - 0.25 < Rate <= r_target)` = `S(r_target - 0.25) - S(r_target)`.
    if op_u == "AT_LEAST":
        # `>= n_cuts` cuts <=> `Rate <= r_target` <=> `1 - S(r_target)`
        return interpolate_kalshi_cdf_prob_bounds(kxfed_curve, r_target, direction="BELOW")
    if op_u == "AT_MOST":
        # `<= n_cuts` cuts <=> `Rate >= r_target` <=> `Rate > r_target - 0.25` <=> `S(r_target - 0.25)`
        return interpolate_kalshi_cdf_prob_bounds(kxfed_curve, round(r_target - 0.25, 4), direction="ABOVE")
    # EXACT `n_cuts` cuts
    r_below = round(r_target - 0.25, 4)
    return interpolate_kalshi_cdf_prob_bounds(kxfed_curve, r_below, direction="RANGE", strike_hi=r_target)


_T17C_ALLOWED_SUBDOMAINS = frozenset({
    "SPX_CDF",
    "NDX_CDF",
    "CPI_CDF",
    "FED_RATE_CDF",
    "FED_CUT_COUNT",
})


def evaluate_t17c_kalshi_cdf_and_fed_rates_maker(
    *,
    sub_domain: str,
    event_code: str,
    event_id: str,
    market_id: str,
    question: str,
    p_yes_lo: float,
    p_yes_hi: float,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    tte_days: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    category: str = "economics",
    n_kalshi_strikes: int = 2,
    zq_implied_rate_pct: Optional[float] = None,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.025,
    max_edge_sanity: float = 0.22,
    min_tte_days: float = 0.08,
    max_tte_days: float = 150.0,
) -> Optional[Dict[str, Any]]:
    """
    `T17C_KALSHI_CDF_AND_FED_RATES_MAKER` (`PCL-185` Wave-17, Strictly Shadow-Only):
    Full-strike monotone Kalshi CDF spline maker (`KXINX`/`KXINXY`/`KXNASDAQ100`/`KXCPI`) +
    `KXFED`/`ZQ=F`/`SR3=F` Fed Funds rate-step & cumulative-cut distribution `0%`-fee maker.
    """
    sd_u = str(sub_domain or "").strip().upper()
    if sd_u not in _T17C_ALLOWED_SUBDOMAINS:
        return None
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or "disput" in str(uma_status or "").strip().lower():
        return None
    tte_f = sf(tte_days, -1.0)
    if not (float(min_tte_days) <= tte_f <= float(max_tte_days)):
        return None
    lo = sf(p_yes_lo, -1.0)
    hi = sf(p_yes_hi, -1.0)
    if not (0.002 <= lo <= hi <= 0.998) or (hi - lo) > 0.095:
        return None
    p_mid = 0.5 * (lo + hi)
    if not (0.03 <= p_mid <= 0.97):
        return None
    if not (yes_book.bids and yes_book.asks and no_book.bids and no_book.asks):
        return None

    ev_c = re.sub(r"[^A-Za-z0-9_-]", "", str(event_code or event_id or "UNK")).upper()[:32] or "UNK"
    cand = _score_taker_or_maker_candidate(
        track="T17C_KALSHI_CDF_AND_FED_RATES_MAKER",
        sub_engine=f"T17C_{sd_u}",
        market_id=str(market_id),
        event_id=str(event_id),
        cluster_id=f"T17C:{sd_u}:{ev_c}",
        factor_key=f"T17C:{sd_u}:{ev_c}",
        question=str(question or ""),
        p_yes_lo=lo,
        p_yes_hi=hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category=str(category or "economics"),
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=float(min_maker_edge),
        min_taker_edge=0.99,
        max_edge_sanity=float(max_edge_sanity),
        quote_ttl_sec=900.0,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=max(0.015, 0.5 * (hi - lo) + 0.006),
        allow_taker=False,
        max_spread=0.08,
        extra_fields={
            "sub_domain": sd_u,
            "event_code": ev_c,
            "n_kalshi_strikes": int(n_kalshi_strikes),
            "zq_implied_rate_pct": round(float(zq_implied_rate_pct), 4) if zq_implied_rate_pct is not None else None,
            "p_yes_fair": round(p_mid, 5),
            "p_yes_lo": round(lo, 5),
            "p_yes_hi": round(hi, 5),
            "tte_days": round(tte_f, 3),
        },
    )
    if cand is None:
        return None
    _sd_c = str(cand.get("side") or "YES").upper()
    _ps_c = p_mid if _sd_c == "YES" else (1.0 - p_mid)
    _lim_c = sf(cand.get("limit_px"), sf(cand.get("entry_px"), 0.50))
    if _ps_c - 0.010 >= _lim_c + 0.025:
        cand["early_recycle_bid_px"] = round(min(0.990, _ps_c - 0.010), 4)
    return cand


def invert_kalshi_local_vol_from_cdf(
    cdf_curve: Sequence[Tuple[float, float, float, float]],
    *,
    spot: float,
    tte_days: float,
    target_strike: Optional[float] = None,
    r_annual: float = 0.043,
) -> Optional[float]:
    """
    PCL-185 (`T17E`): Inverts CFTC-regulated Kalshi-implied risk-neutral local volatility
    from a monotone commodity survival CDF (`KXGOLDD`, `KXSILVERD`, `KXWTI`, `KXWTIW`) via
    bounded 1D weighted least-squares minimization of `sum_i w_i (S(K_i) - Phi(d2(K_i; sigma)))^2`
    over `[0.06, 2.00]` across all interior strikes `0.08 <= S(K_i) <= 0.92` (strictly immune to
    the single-strike OTM two-positive-root trap).
    """
    s_val = sf(spot, 0.0)
    t_d = sf(tte_days, 0.0)
    if not cdf_curve or s_val <= 0.0 or t_d <= 0.02:
        return None
    t_yr = max(1e-5, t_d / 365.0)
    rt_t = math.sqrt(t_yr)
    k_ref = sf(target_strike, s_val) if target_strike is not None else s_val
    pts: List[Tuple[float, float, float]] = []  # (log_sk, s_mid, weight)
    for k, _, sm, _ in cdf_curve:
        if k <= 0.0 or not (0.08 <= sm <= 0.92):
            continue
        w = 1.0 / (1.0 + 4.0 * abs(math.log(k / max(1e-9, k_ref))))
        pts.append((math.log(s_val / k), float(sm), w))
    if not pts:
        return None

    def _sse(sig: float) -> float:
        st = max(1e-6, sig * rt_t)
        drift = (float(r_annual) - 0.5 * sig * sig) * t_yr
        tot = 0.0
        for lsk, sm_v, w_v in pts:
            err = norm_cdf((lsk + drift) / st) - sm_v
            tot += w_v * err * err
        return tot

    # Coarse grid search over [0.06, 2.00] followed by golden-section refinement -> global optimum!
    best_sig = 0.30
    best_err = 1e18
    step_g = 0.02
    g_val = 0.06
    while g_val <= 2.001:
        ev = _sse(g_val)
        if ev < best_err:
            best_err = ev
            best_sig = g_val
        g_val += step_g

    lo_s = max(0.06, best_sig - step_g)
    hi_s = min(2.00, best_sig + step_g)
    phi = 0.6180339887498949
    for _ in range(28):
        c1 = hi_s - phi * (hi_s - lo_s)
        c2 = lo_s + phi * (hi_s - lo_s)
        if _sse(c1) < _sse(c2):
            hi_s = c2
        else:
            lo_s = c1
    opt_sig = 0.5 * (lo_s + hi_s)
    if not (0.07 <= opt_sig <= 1.95):
        return None
    w_sum = sum(w for _, _, w in pts)
    rmse = math.sqrt(_sse(opt_sig) / max(1e-9, w_sum))
    if rmse > 0.12:
        return None
    return round(opt_sig, 4)


_T17E_ALLOWED_ASSETS = frozenset({"XAU", "XAG", "WTI", "BNB", "DOGE"})


def evaluate_t17e_binance_eapi_metals_alt_smile_maker(
    *,
    asset: str,
    market_id: str,
    event_id: str,
    question: str,
    contract_kind: str,  # "EXPIRY_DIGITAL" | "EXPIRY_RANGE" | "BARRIER_ONETOUCH"
    direction: str,      # "ABOVE" | "BELOW" | "RANGE"
    spot: float,
    strike: float,
    tte_days: float,
    expiry_date_tag: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    iv_annual: Optional[float] = None,
    iv_slope_d_sigma_dK: Optional[float] = None,
    iv_smile_lo: Optional[float] = None,
    iv_smile_hi: Optional[float] = None,
    smile_dk_usd: Optional[float] = None,
    iv_annual_hi: Optional[float] = None,
    iv_slope_d_sigma_dK_hi: Optional[float] = None,
    iv_smile_lo_hi: Optional[float] = None,
    iv_smile_hi_hi: Optional[float] = None,
    smile_dk_usd_hi: Optional[float] = None,
    iv_spread_half: float = 0.025,
    kalshi_p_yes_bounds: Optional[Tuple[float, float, float]] = None,
    strike_hi: Optional[float] = None,
    oracle_source: str = "BINANCE_EAPI",
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.035,
    max_edge_sanity: float = 0.26,
    min_volume_usd: float = 250.0,
    max_book_spread: float = 0.08,
) -> Optional[Dict[str, Any]]:
    """
    `T17E_BINANCE_EAPI_METALS_ALT_SMILE_MAKER` (`PCL-185` Wave-17, Strictly Shadow-Only):
    Native USD/oz Gold (`XAU`) & Silver (`XAG`) + `BNB`/`DOGE` Binance EAPI European options smile
    maker paired with Kalshi CFTC commodity CDF-reflection (`KXGOLDD`, `KXSILVERD`, `KXWTI`/`KXWTIW`).
    Zero ETF-vs-futures unit basis mismatch on metals/WTI, 24/7 quotes, strictly `0%`-fee maker.
    """
    au = str(asset or "").strip().upper()
    if au not in _T17E_ALLOWED_ASSETS:
        return None
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or "disput" in str(uma_status or "").strip().lower():
        return None
    tte_f = sf(tte_days, -1.0)
    if not (0.08 <= tte_f <= 21.0) or sf(volume_usd, 0.0) < float(min_volume_usd):
        return None
    s_val = sf(spot, 0.0)
    k_val = sf(strike, 0.0)
    if s_val <= 0.0 or k_val <= 0.0:
        return None
    if not (yes_book.bids and yes_book.asks and no_book.bids and no_book.asks):
        return None
    if yes_book.spread > float(max_book_spread) or no_book.spread > float(max_book_spread):
        return None
    if not (0.03 <= yes_book.best_bid < yes_book.best_ask <= 0.97):
        return None
    if not (0.03 <= no_book.best_bid < no_book.best_ask <= 0.97):
        return None
    yes_ask_notional = sum(float(px) * float(sz) for px, sz in yes_book.asks[:3])
    no_ask_notional = sum(float(px) * float(sz) for px, sz in no_book.asks[:3])
    if yes_ask_notional < 12.0 and no_ask_notional < 12.0:
        return None

    kind_u = str(contract_kind or "EXPIRY_DIGITAL").strip().upper()
    dir_u = str(direction or "ABOVE").strip().upper()
    is_crypto = au in ("BNB", "DOGE")
    r_ann = 0.0 if is_crypto else 0.043

    p_opt_lo: Optional[float] = None
    p_opt_mid: Optional[float] = None
    p_opt_hi: Optional[float] = None

    if iv_annual is not None and 0.08 <= float(iv_annual) <= 3.0:
        iv_b = float(iv_annual)
        vol_unc = max(0.06, min(0.18, float(iv_spread_half) / max(0.08, iv_b)))
        t_yr = max(1e-5, tte_f / 365.0)
        if kind_u == "BARRIER_ONETOUCH":
            # Reject already-breached barriers fail-closed
            if (dir_u != "BELOW" and s_val >= k_val * 0.996) or (dir_u == "BELOW" and s_val <= k_val * 1.004):
                return None
            p_vals_b: List[float] = []
            for mult in (1.0 - vol_unc, 1.0, 1.0 + vol_unc):
                sig_m = max(0.08, iv_b * mult)
                st = sig_m * math.sqrt(t_yr)
                if is_crypto:
                    # Empirical 1m Binance crash-wick calibration for crypto touch barriers
                    z_m = abs(math.log(k_val / s_val)) / max(1e-6, st)
                    w_m = empirical_binance_1m_wick_multiplier(z_m, "DOWN" if dir_u == "BELOW" else "UP")
                    w_tte = 1.0 if tte_f <= 2.0 else math.sqrt(2.0 / tte_f)
                    m_eff = 1.0 + w_tte * (w_m - 1.0)
                    p_raw = lognormal_barrier_hit_prob(
                        spot=s_val, strike=k_val, iv_annual=sig_m, tte_days=tte_f,
                        direction="DOWN" if dir_u == "BELOW" else "UP",
                        is_expiry_digital=False, vol_safety_mult=1.0,
                    )
                    p_adj = min(0.995, p_raw * m_eff) if m_eff >= 1.0 else p_raw * (1.0 - 0.30 * (1.0 - m_eff))
                else:
                    # BGK discrete-monitored reflection for metals/oil (15m bars)
                    bgk = 0.5826 * sig_m * math.sqrt(1.0 / (365.0 * 96.0))
                    if dir_u != "BELOW":
                        k_eff = k_val * math.exp(bgk)
                        x = math.log(max(1.0001, k_eff / s_val))
                        mu = r_ann - 0.5 * sig_m * sig_m
                    else:
                        k_eff = k_val * math.exp(-bgk)
                        x = math.log(max(1.0001, s_val / k_eff))
                        mu = -(r_ann - 0.5 * sig_m * sig_m)
                    p1 = norm_cdf((-x + mu * t_yr) / max(1e-6, st))
                    expo = max(-25.0, min(25.0, (2.0 * mu * x) / max(1e-8, sig_m * sig_m)))
                    p_adj = max(0.005, min(0.995, p1 + math.exp(expo) * norm_cdf((-x - mu * t_yr) / max(1e-6, st))))
                p_vals_b.append(max(0.005, min(0.995, p_adj)))
            p_opt_lo = max(0.005, min(p_vals_b) - 0.012)
            p_opt_mid = p_vals_b[1]
            p_opt_hi = min(0.995, max(p_vals_b) + 0.012)
        else:
            # Expiry digital / range with damped Breeden-Litzenberger skew (`w=0.50, cap=0.025`)
            def _abv(
                kk: float,
                mult_v: float,
                *,
                iv_use: float,
                sl_use: Optional[float],
                slo_use: Optional[float],
                shi_use: Optional[float],
                sdk_use: Optional[float],
            ) -> float:
                sig_c = max(0.08, iv_use * mult_v)
                rt_t = math.sqrt(t_yr)
                s_rt = max(1e-9, sig_c * rt_t)
                d2 = (math.log(s_val / kk) + (r_ann - 0.5 * sig_c * sig_c) * t_yr) / s_rt
                p_fl = norm_cdf(d2)
                if (
                    slo_use is not None
                    and shi_use is not None
                    and sdk_use is not None
                    and float(sdk_use) > 0.0
                    and (kk - float(sdk_use)) > 0.0
                ):
                    dk_f = float(sdk_use)
                    c1 = _bs_call_r0(s_val * math.exp(r_ann * t_yr), kk - dk_f, t_yr, max(0.08, float(slo_use) * mult_v))
                    c2 = _bs_call_r0(s_val * math.exp(r_ann * t_yr), kk + dk_f, t_yr, max(0.08, float(shi_use) * mult_v))
                    p_raw = max(0.0, min(1.0, (c1 - c2) / (2.0 * dk_f)))
                else:
                    d1 = d2 + s_rt
                    sl = float(sl_use) if sl_use is not None else 0.0
                    p_raw = max(0.0, min(1.0, p_fl - (s_val * norm_pdf(d1) * rt_t) * sl))
                adj = max(-0.025, min(0.025, 0.50 * (p_raw - p_fl)))
                return max(0.005, min(0.995, p_fl + adj))

            iv_b_hi = float(iv_annual_hi) if (iv_annual_hi is not None and 0.08 <= float(iv_annual_hi) <= 3.0) else iv_b
            sl_hi_u = iv_slope_d_sigma_dK_hi if iv_annual_hi is not None else iv_slope_d_sigma_dK
            slo_hi_u = iv_smile_lo_hi if iv_annual_hi is not None else iv_smile_lo
            shi_hi_u = iv_smile_hi_hi if iv_annual_hi is not None else iv_smile_hi
            sdk_hi_u = smile_dk_usd_hi if iv_annual_hi is not None else smile_dk_usd

            p_vals_d: List[float] = []
            for mult in (1.0 - vol_unc, 1.0, 1.0 + vol_unc):
                if kind_u == "EXPIRY_RANGE" and strike_hi is not None and float(strike_hi) > k_val:
                    p1_r = _abv(
                        k_val, mult, iv_use=iv_b, sl_use=iv_slope_d_sigma_dK,
                        slo_use=iv_smile_lo, shi_use=iv_smile_hi, sdk_use=smile_dk_usd,
                    )
                    p2_r = _abv(
                        float(strike_hi), mult, iv_use=iv_b_hi, sl_use=sl_hi_u,
                        slo_use=slo_hi_u, shi_use=shi_hi_u, sdk_use=sdk_hi_u,
                    )
                    pv = max(0.005, min(0.995, p1_r - p2_r))
                elif dir_u == "BELOW":
                    pv = 1.0 - _abv(
                        k_val, mult, iv_use=iv_b, sl_use=iv_slope_d_sigma_dK,
                        slo_use=iv_smile_lo, shi_use=iv_smile_hi, sdk_use=smile_dk_usd,
                    )
                else:
                    pv = _abv(
                        k_val, mult, iv_use=iv_b, sl_use=iv_slope_d_sigma_dK,
                        slo_use=iv_smile_lo, shi_use=iv_smile_hi, sdk_use=smile_dk_usd,
                    )
                p_vals_d.append(pv)
            p_opt_lo = max(0.005, min(p_vals_d) - 0.008)
            p_opt_mid = p_vals_d[1]
            p_opt_hi = min(0.995, max(p_vals_d) + 0.008)

    # Combine with Kalshi CFTC commodity CDF bounds when present (strict disagreement veto > 0.08!)
    if kalshi_p_yes_bounds is not None:
        k_lo, k_mid, k_hi = kalshi_p_yes_bounds
        if p_opt_mid is not None and p_opt_lo is not None and p_opt_hi is not None:
            if abs(p_opt_mid - k_mid) > 0.08:
                return None
            p_yes_mid = 0.5 * (p_opt_mid + k_mid)
            p_yes_lo = min(p_opt_lo, k_lo)
            p_yes_hi = max(p_opt_hi, k_hi)
        else:
            p_yes_lo, p_yes_mid, p_yes_hi = float(k_lo), float(k_mid), float(k_hi)
    elif p_opt_mid is not None and p_opt_lo is not None and p_opt_hi is not None:
        p_yes_lo, p_yes_mid, p_yes_hi = p_opt_lo, p_opt_mid, p_opt_hi
    else:
        return None

    if not (0.04 <= p_yes_mid <= 0.96) or (p_yes_hi - p_yes_lo) > 0.14:
        return None

    exp_clean = re.sub(r"[^A-Za-z0-9_-]", "", str(expiry_date_tag or event_id or "UNK"))[:24] or "UNK"
    cand = _score_taker_or_maker_candidate(
        track="T17E_BINANCE_EAPI_METALS_ALT_SMILE_MAKER",
        sub_engine=f"T17E_{au}_{kind_u}",
        market_id=str(market_id),
        event_id=str(event_id),
        cluster_id=f"T17E:{au}:{exp_clean}",
        factor_key=f"T17E:{au}:{exp_clean}",
        question=str(question or ""),
        p_yes_lo=p_yes_lo,
        p_yes_hi=p_yes_hi,
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category=("crypto" if is_crypto else "finance"),
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=float(min_maker_edge),
        min_taker_edge=0.99,
        max_edge_sanity=float(max_edge_sanity),
        quote_ttl_sec=600.0,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=max(0.015, 0.5 * (p_yes_hi - p_yes_lo)),
        allow_taker=False,
        max_spread=float(max_book_spread),
        extra_fields={
            "asset": au,
            "oracle_source": str(oracle_source or "BINANCE_EAPI"),
            "contract_kind": kind_u,
            "direction": dir_u,
            "spot": round(s_val, 4),
            "strike": round(k_val, 4),
            "strike_hi": round(float(strike_hi), 4) if strike_hi is not None else None,
            "iv_annual": round(float(iv_annual), 4) if iv_annual is not None else None,
            "p_yes_fair": round(p_yes_mid, 5),
            "tte_days": round(tte_f, 3),
        },
    )
    if cand is None:
        return None
    _sd_e = str(cand.get("side") or "YES").upper()
    _ps_e = p_yes_mid if _sd_e == "YES" else (1.0 - p_yes_mid)
    _lim_e = sf(cand.get("limit_px"), sf(cand.get("entry_px"), 0.50))
    if _ps_e - 0.010 >= _lim_e + 0.030:
        cand["early_recycle_bid_px"] = round(min(0.990, _ps_e - 0.010), 4)
    return cand


# Normalized UTC diurnal crypto variance weights (exact 24h mean == 1.0000):
# Asia 00:00-07:00 = 0.75, EU 07:00-13:30 = 1.00, US RTH 13:30-20:30 = 1.35, Late US 20:30-24:00 = 0.85
# Raw integral = 7*0.75 + 6.5*1.00 + 7*1.35 + 3.5*0.85 = 24.175 -> scale by 24.0 / 24.175
_CRYPTO_DIURNAL_NORM = 24.0 / 24.175


def compute_crypto_diurnal_variance_tte_days(now_ts: float, end_ts: float) -> float:
    """
    PCL-185 (`T17F`): Integrates UTC session-weighted crypto variance time in days (`24h` integral == `1.0d`)
    so sub-12h `0DTE` contracts accurately reflect higher US RTH (`13:30-20:30 UTC`) vs quieter Asia variance.
    """
    t0 = sf(now_ts, 0.0)
    t1 = sf(end_ts, 0.0)
    if t1 <= t0:
        return 0.0
    var_sec = 0.0
    cur = t0
    while cur < t1:
        step = min(900.0, t1 - cur)
        dt = datetime.fromtimestamp(cur + 0.5 * step, tz=timezone.utc)
        h = dt.hour + dt.minute / 60.0
        if h < 7.0:
            w = 0.75
        elif h < 13.5:
            w = 1.00
        elif h < 20.5:
            w = 1.35
        else:
            w = 0.85
        var_sec += step * (w * _CRYPTO_DIURNAL_NORM)
        cur += step
    return var_sec / 86400.0


def evaluate_t17f_sub12h_4venue_and_fwd_alt_maker(
    *,
    mode: str,  # "SUB12H_4V_DIURNAL" | "FWD_FT_ALT_SMILE"
    asset: str,
    event_id: str,
    market_id: str,
    question: str,
    expiry_date_tag: str,
    tte_days: float,
    diurnal_tte_days: float,
    probs_by_venue: Mapping[str, float],
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    forward_px: Optional[float] = None,
    spot_px: Optional[float] = None,
    min_venues: int = 2,
    max_dispersion: float = 0.055,
    uma_status: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_maker_edge: float = 0.030,
    max_edge_sanity: float = 0.22,
) -> Optional[Dict[str, Any]]:
    """
    `T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER` (`PCL-185` Wave-17, Strictly Shadow-Only):
      - `SUB12H_4V_DIURNAL`: Closes the `$1.45M/24h` `< 12h` (`0.06d..0.50d`) daily crypto strike &
        range blind spot missed by `T4C`/`T2C` using 4-venue (`Deribit`, `Deribit_USDC`, `Binance_EAPI`,
        `Bybit`/`OKX`) forward-anchored (`F_T`) BL consensus + UTC diurnal variance clock.
      - `FWD_FT_ALT_SMILE` (`T17D`): Prices `0.25d..2.50d` `SOL`, `XRP`, and `HYPE` midrange strikes
        off exact per-expiry option-implied forward `F_T` (`underlying_price`) + damped BL skew.
    Strictly `0%`-fee `POST_ONLY_MAKER` with short TTL (`180s` sub-12h / `300s` alt) + steam-cancel parity.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS or "disput" in str(uma_status or "").strip().lower():
        return None
    mode_u = str(mode or "").strip().upper()
    au = str(asset or "").strip().upper()
    tte_f = sf(tte_days, -1.0)
    if mode_u == "SUB12H_4V_DIURNAL":
        if au not in ("BTC", "ETH", "SOL", "XRP") or not (0.06 <= tte_f < 0.50):
            return None
        if sf(volume_usd, 0.0) < 1000.0:
            return None
        mid_lo, mid_hi = 0.15, 0.85
        ttl_s = 180.0
        drop_lim = 0.015
        max_sp = 0.06
    elif mode_u == "FWD_FT_ALT_SMILE":
        if au not in ("SOL", "XRP", "HYPE") or not (0.25 <= tte_f <= 2.50):
            return None
        if sf(volume_usd, 0.0) < 500.0:
            return None
        mid_lo, mid_hi = 0.18, 0.85
        ttl_s = 300.0
        drop_lim = 0.020
        max_sp = 0.07
    else:
        return None

    if not (yes_book.bids and yes_book.asks and no_book.bids and no_book.asks):
        return None
    if yes_book.spread > max_sp or no_book.spread > max_sp:
        return None
    if not (mid_lo <= yes_book.midpoint <= mid_hi):
        return None

    cons = compute_multi_venue_bl_consensus(
        probs_by_venue,
        min_venues=max(1, int(min_venues)),
        max_dispersion=float(max_dispersion),
    )
    if cons is None:
        return None
    p_med = float(cons["p_median"])
    hw = max(0.018, float(cons["half_width"]))
    exp_clean = re.sub(r"[^A-Za-z0-9_-]", "", str(expiry_date_tag or event_id or "UNK"))[:24] or "UNK"
    mode_tag = "0DTE" if mode_u == "SUB12H_4V_DIURNAL" else "FWDA"

    cand = _score_taker_or_maker_candidate(
        track="T17F_SUB12H_4VENUE_CRYPTO_AND_FWD_ALT_MAKER",
        sub_engine=f"T17F_{mode_u}_{au}_{cons['n_venues']}V",
        market_id=str(market_id),
        event_id=str(event_id),
        cluster_id=f"T17F:{mode_tag}:{au}:{exp_clean}",
        factor_key=f"T17F:{au}",
        question=str(question or ""),
        p_yes_lo=max(0.01, p_med - hw),
        p_yes_hi=min(0.99, p_med + hw),
        yes_book=yes_book,
        no_book=no_book,
        fees_enabled=fees_enabled,
        fee_type=fee_type,
        category="crypto",
        nav_usd=nav_usd,
        factor_headroom_usd=factor_headroom_usd,
        min_maker_edge=float(min_maker_edge),
        min_taker_edge=0.99,
        max_edge_sanity=float(max_edge_sanity),
        quote_ttl_sec=ttl_s,
        max_single_clip_pct=0.030,
        prob_uncertainty_se=max(0.020, hw),
        allow_taker=False,
        max_spread=max_sp,
        extra_fields={
            "asset": au,
            "mode": mode_u,
            "venues": cons["venues"],
            "n_venues": cons["n_venues"],
            "dispersion": cons["dispersion"],
            "forward_px": round(float(forward_px), 4) if forward_px is not None else None,
            "spot_px": round(float(spot_px), 4) if spot_px is not None else None,
            "p_yes_fair": round(p_med, 5),
            "tte_days": round(tte_f, 4),
            "diurnal_tte_days": round(sf(diurnal_tte_days, tte_f), 4),
            "volume_usd": round(float(volume_usd), 2),
        },
    )
    if cand is None:
        return None
    cand["cancel_on_mid_drop"] = drop_lim
    _sd_f = str(cand.get("side") or "YES").upper()
    _ps_f = p_med if _sd_f == "YES" else (1.0 - p_med)
    _lim_f = sf(cand.get("limit_px"), sf(cand.get("entry_px"), 0.50))
    if _ps_f - 0.010 >= _lim_f + 0.030:
        cand["early_recycle_bid_px"] = round(min(0.990, _ps_f - 0.010), 4)
    return cand

