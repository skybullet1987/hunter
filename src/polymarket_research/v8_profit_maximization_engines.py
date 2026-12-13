"""
DOMINUS v8.0 — Profit-Maximization Execution Routers, LP/Rebate Harvesters & Velocity Engines
(`src/polymarket_research/v8_profit_maximization_engines.py`).

Pure Python 3.12 stdlib + internal `universal_arb_verifier` / `detectors_microstructure_and_portfolio`
primitives (`0` external runtime dependencies; `< 40 MiB` swapless host safe per `D-010`).

Implements 6 mathematically verified `v8` profit-maximization engines:
  1. `SYNTH_SPLIT_ROUTER` (`evaluate_binary_synth_acquisition_route`,
     `upgrade_two_leg_box_with_synth_routing`, `evaluate_closed_negrisk_convert_acquisition`):
     Routes leg acquisitions across Direct CLOB Ask vs Gasless Relayer V2 `CTF.splitPosition($1.00)`
     + FOK Bid Sweep (`1.00 - net_bid(opp)`) and Closed-NegRisk `convertPositions` (`N-1` `NO`s ->
     `(N-2)` `pUSD` + `YES_target`). Eliminates Polymarket Protocol V2 buy-share fee haircut
     amplification (`f(p)^2 / (p - f(p))`), avoids fractional-share merge dust, and preserves a
     `$0.00`-loss `CTF.mergePositions` fallback if the complementary bid is raced.
  2. `LP_REWARD_ARB` (`evaluate_lp_reward_and_rebate_market`):
     Exact Polymarket Quadratic Spread Scoring `((v - s) / v)^2 * q`, two-sided vs `1/3` single-sided
     `Q_min` rule, tail `[0, 0.10) U (0.90, 1.0]` strict two-sided rule, `4.00%` APY Holding Rewards,
     maker rebates, and the Public-L2 Competing-Pool Upper Bound (`Q_pool <= 0.5 * (S_1 + S_2)`),
     strictly segregating live-safe `CLASS_A` Post-Clinch Tail LP locks from `CLASS_C` midbook quotes
     (`UNHEDGED_MIDBOOK_CLOB_REWARDS` blocked in `RISKLESS_PAA`).
  3. `OVERROUND_SPLIT_ARB` (`evaluate_binary_flash_split_overround`,
     `evaluate_closed_negrisk_flash_overround`):
     Multi-rung L2 optimal clip `q*` for `<15s` gasless `splitPosition` -> dual FOK bid sweeps and
     closed non-augmented `NegRisk` `NR3` flash-convert overrounds / complete-set underrounds,
     unconditionally blocking `negRiskAugmented == True`, placeholders, and mutable `Other` slots.
  4. `V8_STRUCTURAL_SCAN` (`scan_event_v8_structural_boxes`):
     Cross-market exact-rule 2-leg dominance scanner (`D-007` sub-`$500` NAV compliant) with
     integrated `SYNTH_SPLIT_ROUTER` leg pricing across:
       - Temporal ladders (`FIRST_PASSAGE` `NO(T1)+YES(T2)` vs `SURVIVAL` `YES(T1)+NO(T2)`),
       - Scalar strike corridors (`YES(>=K_low)+NO(>=K_high)` with `1h` Binance vs `5m/15m/4h`
         Chainlink cross-oracle veto),
       - Sports Regulation-Win vs Advance/Moneyline (`NO(RegWin)+YES(Advance)`) & `.5`-hook totals.
  5. `QUEUE_JUMP_HTM_OPTIMIZER` (`optimize_post_clinch_queue_jump_and_recycle`):
     Fixes `BOND1` `3.4%` passive fill rate via: (a) Early-UMA-Proposal Dispute Shield (blocking
     premature proposals on unelapsed future events), (b) `$0.01 -> $0.001` (`p >= 0.96`) tick-regime
     queue-jump `postOnly` bid optimization, and (c) Parabolic-Fee-Collapse `$0.999` Instant Taker /
     Maker `HTM` Cash Recycler (`0.00-0.70 bps` taker fee at `$0.999` vs `2.2h` UMA lockup).
  6. `NR_CLINCH_CONVERT_RECYCLER` (`evaluate_negrisk_post_clinch_convert_recycler`):
     Instant `<6s` UMA-lockup bypass on clinched `N=3` (and inventory-backed `N>=4`) closed NegRisk
     slates: `2` clinched `NO` legs -> `NegRiskAdapterV2.convertPositions` -> `$1.00 pUSD` cash +
     `1.0 YES_winner` FOK-sold into the deep `$0.998-$0.999` headline winner bid wall.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import heapq
import math
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec
from src.polymarket_research.universal_arb_verifier import (
    DEFAULT_D007_MULTILEG_NAV_FLOOR_USD,
    DEFAULT_MIN_MARKETABLE_BUY_USD,
    DEFAULT_MIN_ORDER_SHARES,
    FROZEN_DISPUTED_MARKET_IDS,
    FROZEN_DISPUTED_TRADE_SUBSTRINGS,
    OpportunityClass,
    compute_net_buy_cost_per_delivered_share,
    compute_net_sell_proceeds_per_share,
    compute_polymarket_taker_fee_per_gross_share,
    compute_v2_buy_share_haircut_frac,
    infer_polymarket_tick_size,
    quantize_polymarket_price,
)

# Authoritative infrastructure hurdle & live bankroll constants (`2026-11-15 UTC` `SCALE` tier post-KMIA UMA settlement; VM cost removed per R3)
LIVE_RECONCILED_NAV_USD: float = 263.8585
VM_MONTHLY_COST_USD: float = 0.0
VM_DAILY_COST_USD: float = 0.0
VM_HOURLY_COST_USD: float = 0.0
HOLDING_REWARDS_APY: float = 0.04
SINGLE_EVENT_CONCENTRATION_CAP_FRAC: float = 0.15
DOMINANCE_BOX_CONCENTRATION_CAP_FRAC: float = 0.25


# ============================================================================
# 0. Shared Safety, Sizing, L2 Book Normalization & Oracle/Partition Guards
# ============================================================================


@dataclass(frozen=True)
class V8NormalizedBook:
    """Strictly sorted multi-level L2 orderbook (`bids` desc, `asks` asc)."""

    token_id: str
    bids: Tuple[Tuple[float, float], ...]
    asks: Tuple[Tuple[float, float], ...]
    tick_size: float = 0.01
    min_order_size: float = DEFAULT_MIN_ORDER_SHARES

    @property
    def best_bid(self) -> Optional[float]:
        return self.bids[0][0] if self.bids else None

    @property
    def best_ask(self) -> Optional[float]:
        return self.asks[0][0] if self.asks else None

    @property
    def best_bid_size(self) -> float:
        return self.bids[0][1] if self.bids else 0.0

    @property
    def best_ask_size(self) -> float:
        return self.asks[0][1] if self.asks else 0.0

    @property
    def midpoint(self) -> Optional[float]:
        if self.bids and self.asks:
            return 0.5 * (self.bids[0][0] + self.asks[0][0])
        return None

    @property
    def spread(self) -> Optional[float]:
        if self.bids and self.asks:
            return max(0.0, self.asks[0][0] - self.bids[0][0])
        return None


def normalize_l2_book(
    raw_book: Optional[Mapping[str, Any]],
    *,
    token_id: str = "",
    explicit_tick_size: Optional[float] = None,
    min_order_size: float = DEFAULT_MIN_ORDER_SHARES,
) -> V8NormalizedBook:
    """
    Normalizes any CLOB `/books` or internal L2 dict into strictly sorted `(price, size)` tuples.
    Crucial: raw Polymarket `POST /books` returns bids ascending (`0.01 -> best`) and asks
    descending (`0.99 -> best`); this function guarantees `bids[0]` == highest bid and
    `asks[0]` == lowest ask, rejecting crossed/invalid levels outside `(0, 1)`.
    """
    if not isinstance(raw_book, Mapping):
        return V8NormalizedBook(
            token_id=str(token_id),
            bids=(),
            asks=(),
            tick_size=float(explicit_tick_size or 0.01),
            min_order_size=max(1.0, float(min_order_size or DEFAULT_MIN_ORDER_SHARES)),
        )

    tid = str(token_id or raw_book.get("asset_id") or raw_book.get("token_id") or "")
    bids_list: List[Tuple[float, float]] = []
    asks_list: List[Tuple[float, float]] = []

    for item in raw_book.get("bids") or ():
        if isinstance(item, Mapping):
            px, sz = float(item.get("price") or 0.0), float(item.get("size") or 0.0)
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            px, sz = float(item[0] or 0.0), float(item[1] or 0.0)
        else:
            continue
        if math.isfinite(px) and math.isfinite(sz) and 0.0 < px < 1.0 and sz > 0.0:
            bids_list.append((round(px, 6), round(sz, 6)))

    for item in raw_book.get("asks") or ():
        if isinstance(item, Mapping):
            px, sz = float(item.get("price") or 0.0), float(item.get("size") or 0.0)
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            px, sz = float(item[0] or 0.0), float(item[1] or 0.0)
        else:
            continue
        if math.isfinite(px) and math.isfinite(sz) and 0.0 < px < 1.0 and sz > 0.0:
            asks_list.append((round(px, 6), round(sz, 6)))

    bids_list.sort(key=lambda r: r[0], reverse=True)
    asks_list.sort(key=lambda r: r[0])

    raw_tk = explicit_tick_size if explicit_tick_size is not None else (
        raw_book.get("tick_size") if raw_book.get("tick_size") is not None else raw_book.get("minimum_tick_size")
    )
    sample_px = bids_list[0][0] if bids_list else (asks_list[0][0] if asks_list else 0.50)
    parsed_tk = float(raw_tk) if raw_tk is not None and float(raw_tk or 0.0) > 0.0 else None
    has_subcent_levels = any(
        abs(round(px * 100.0) - px * 100.0) > 1e-6 for px, _ in (bids_list + asks_list)
    )
    if parsed_tk is not None and parsed_tk >= 0.009 and not (
        (sample_px >= 0.96 - 1e-9 or sample_px <= 0.04 + 1e-9) and has_subcent_levels
    ):
        # Preserve coarse `0.01` pre-flip tick when CLOB book has not yet flipped to sub-cent levels
        eff_tick = round(parsed_tk, 4)
    else:
        eff_tick = infer_polymarket_tick_size(sample_px, parsed_tk)
    raw_min = raw_book.get("min_order_size")
    eff_min = max(1.0, float(raw_min) if raw_min is not None and float(raw_min or 0.0) > 0.0 else float(min_order_size))
    return V8NormalizedBook(
        token_id=tid,
        bids=tuple(bids_list),
        asks=tuple(asks_list),
        tick_size=eff_tick,
        min_order_size=eff_min,
    )


_LP2A_DISCRETE_CATALYST_PATTERNS: Tuple[Tuple[str, str, bool], ...] = (
    # (substring_pattern, cluster_key, always_block_even_far_tte)
    ("finish gta vi", "CAT_STREAMER_GTA_VI", True),
    ("finish gta 6", "CAT_STREAMER_GTA_VI", True),
    ("gta vi by", "CAT_STREAMER_GTA_VI", True),
    ("ohnepixel", "CAT_STREAMER_GTA_VI", True),
    ("theburntpeanut", "CAT_STREAMER_GTA_VI", True),
    ("jynxzi", "CAT_STREAMER_GTA_VI", True),
    ("will cz post", "CAT_SOCIAL_POST_COUNT", True),
    ("will elon musk post", "CAT_SOCIAL_POST_COUNT", True),
    ("will donald trump post", "CAT_SOCIAL_POST_COUNT", True),
    ("posts from ", "CAT_SOCIAL_POST_COUNT", True),
    ("tweets from ", "CAT_SOCIAL_POST_COUNT", True),
    ("tweets by ", "CAT_SOCIAL_POST_COUNT", True),
    ("post again on x", "CAT_SOCIAL_POST_COUNT", True),
    ("post on x", "CAT_SOCIAL_POST_COUNT", True),
    ("posts on x", "CAT_SOCIAL_POST_COUNT", True),
    ("tweet again", "CAT_SOCIAL_POST_COUNT", True),
    ("truth social", "CAT_SOCIAL_POST_COUNT", True),
    ("ceasefire", "CAT_NEWS_GEOPOLITICS", True),
    ("airstrike", "CAT_NEWS_GEOPOLITICS", True),
    ("invasion", "CAT_NEWS_GEOPOLITICS", True),
    ("invade ", "CAT_NEWS_GEOPOLITICS", True),
    ("north korea", "CAT_NEWS_GEOPOLITICS", True),
    ("missile", "CAT_NEWS_GEOPOLITICS", True),
    ("nuclear test", "CAT_NEWS_GEOPOLITICS", True),
    ("ballistic", "CAT_NEWS_GEOPOLITICS", True),
    ("houthis", "CAT_NEWS_GEOPOLITICS", True),
    ("blockade", "CAT_NEWS_GEOPOLITICS", True),
    ("affair reported", "CAT_NEWS_SCANDAL", True),
    ("software or configuration error", "CAT_NEWS_OUTAGE", True),
    ("critical incident", "CAT_NEWS_OUTAGE", True),
    ("major incident", "CAT_NEWS_OUTAGE", True),
    ("longest incident", "CAT_NEWS_OUTAGE", True),
    ("service incident", "CAT_NEWS_OUTAGE", True),
    ("outage", "CAT_NEWS_OUTAGE", True),
    ("downtime", "CAT_NEWS_OUTAGE", True),
    ("status page", "CAT_NEWS_OUTAGE", True),
    ("earthquake", "CAT_DISASTER_JUMP", True),
    ("unemployment rate", "CAT_MACRO_LABOR", False),
    ("nonfarm payroll", "CAT_MACRO_LABOR", False),
    ("jobless claims", "CAT_MACRO_LABOR", False),
    ("jolts", "CAT_MACRO_LABOR", False),
    ("job openings", "CAT_MACRO_LABOR", False),
    ("cpi ", "CAT_MACRO_INFLATION", False),
    ("inflation rate", "CAT_MACRO_INFLATION", False),
    ("annual inflation", "CAT_MACRO_INFLATION", False),
    ("monthly inflation", "CAT_MACRO_INFLATION", False),
    ("pce ", "CAT_MACRO_INFLATION", False),
    ("producer price", "CAT_MACRO_INFLATION", False),
    ("ppi ", "CAT_MACRO_INFLATION", False),
    ("fomc", "CAT_MACRO_CENTRAL_BANK", False),
    ("fed interest rate", "CAT_MACRO_CENTRAL_BANK", False),
    ("federal reserve", "CAT_MACRO_CENTRAL_BANK", False),
    ("bank of canada", "CAT_MACRO_CENTRAL_BANK", False),
    ("bank of england", "CAT_MACRO_CENTRAL_BANK", False),
    ("bank rate", "CAT_MACRO_CENTRAL_BANK", False),
    ("bank of japan", "CAT_MACRO_CENTRAL_BANK", False),
    ("reserve bank of australia", "CAT_MACRO_CENTRAL_BANK", False),
    ("boe ", "CAT_MACRO_CENTRAL_BANK", False),
    ("boj ", "CAT_MACRO_CENTRAL_BANK", False),
    ("rba ", "CAT_MACRO_CENTRAL_BANK", False),
    ("swiss national bank", "CAT_MACRO_CENTRAL_BANK", False),
    ("snb ", "CAT_MACRO_CENTRAL_BANK", False),
    ("ecb ", "CAT_MACRO_CENTRAL_BANK", False),
    ("gdp ", "CAT_MACRO_GDP", False),
    ("ism manufacturing", "CAT_MACRO_GDP", False),
    ("retail sales", "CAT_MACRO_GDP", False),
    ("earnings per share", "CAT_EQUITY_EARNINGS", False),
    ("quarterly earnings", "CAT_EQUITY_EARNINGS", False),
)

_LP2A_STRICT_CALM_JUMP_PATTERNS: Tuple[Tuple[str, str], ...] = (
    ("ipo", "CAT_IPO_EQUITY"),
    ("close below its", "CAT_IPO_EQUITY"),
    ("close above its", "CAT_IPO_EQUITY"),
    ("market cap", "CAT_IPO_EQUITY"),
    ("stock price", "CAT_IPO_EQUITY"),
    ("share price", "CAT_IPO_EQUITY"),
    ("presidential odds", "CAT_POLITICS_NEWS"),
    ("best chinese ai model", "CAT_TECH_NEWS"),
    ("ai model", "CAT_TECH_NEWS"),
    ("claude model", "CAT_TECH_NEWS"),
    ("humanity's last exam", "CAT_TECH_NEWS"),
    ("humanity\u2019s last exam", "CAT_TECH_NEWS"),
    ("rate cut", "CAT_MACRO_CENTRAL_BANK"),
    ("rate hike", "CAT_MACRO_CENTRAL_BANK"),
    ("fed decision", "CAT_MACRO_CENTRAL_BANK"),
    ("fomc decision", "CAT_MACRO_CENTRAL_BANK"),
    ("rate decision", "CAT_MACRO_CENTRAL_BANK"),
    ("dissent the ", "CAT_MACRO_CENTRAL_BANK"),
    ("target for the overnight rate", "CAT_MACRO_CENTRAL_BANK"),
    ("hike 25 bps", "CAT_MACRO_CENTRAL_BANK"),
    ("hike 50 bps", "CAT_MACRO_CENTRAL_BANK"),
    ("cut 25 bps", "CAT_MACRO_CENTRAL_BANK"),
    ("cut 50 bps", "CAT_MACRO_CENTRAL_BANK"),
    ("fed increase", "CAT_MACRO_CENTRAL_BANK"),
    ("fed decrease", "CAT_MACRO_CENTRAL_BANK"),
    ("fed cut", "CAT_MACRO_CENTRAL_BANK"),
    ("fed hike", "CAT_MACRO_CENTRAL_BANK"),
    ("january fed", "CAT_MACRO_CENTRAL_BANK"),
    ("march fed", "CAT_MACRO_CENTRAL_BANK"),
    ("may fed", "CAT_MACRO_CENTRAL_BANK"),
    ("june fed", "CAT_MACRO_CENTRAL_BANK"),
    ("july fed", "CAT_MACRO_CENTRAL_BANK"),
    ("september fed", "CAT_MACRO_CENTRAL_BANK"),
    ("october fed", "CAT_MACRO_CENTRAL_BANK"),
    ("november fed", "CAT_MACRO_CENTRAL_BANK"),
    ("december fed", "CAT_MACRO_CENTRAL_BANK"),
    ("tariff", "CAT_MACRO_POLICY"),
    ("up or down", "CAT_CRYPTO_SHORT_TTE"),
    ("up/down", "CAT_CRYPTO_SHORT_TTE"),
    ("released by", "CAT_POP_CULTURE_CLIFF"),
    ("release date", "CAT_POP_CULTURE_CLIFF"),
    ("announcement", "CAT_ANNOUNCEMENT_CLIFF"),
    ("announce ", "CAT_ANNOUNCEMENT_CLIFF"),
    ("announces ", "CAT_ANNOUNCEMENT_CLIFF"),
    ("announced ", "CAT_ANNOUNCEMENT_CLIFF"),
    ("trailer", "CAT_POP_CULTURE_CLIFF"),
    ("album", "CAT_POP_CULTURE_CLIFF"),
    ("box office", "CAT_POP_CULTURE_CLIFF"),
    ("domestic gross", "CAT_POP_CULTURE_CLIFF"),
    ("rotten tomatoes", "CAT_POP_CULTURE_CLIFF"),
    ("metacritic", "CAT_POP_CULTURE_CLIFF"),
    ("opening weekend", "CAT_POP_CULTURE_CLIFF"),
    ("iranian rial", "CAT_FX_SPOT"),
    ("exchange rate", "CAT_FX_SPOT"),
    ("forex", "CAT_FX_SPOT"),
    ("usd be between", "CAT_FX_SPOT"),
    ("eur/usd", "CAT_FX_SPOT"),
    ("usd/jpy", "CAT_FX_SPOT"),
    ("gbp/usd", "CAT_FX_SPOT"),
    ("usd/cad", "CAT_FX_SPOT"),
    ("expels a russian diplomat", "CAT_NEWS_GEOPOLITICS"),
    ("expel a russian diplomat", "CAT_NEWS_GEOPOLITICS"),
    ("strait of hormuz", "CAT_NEWS_GEOPOLITICS"),
    ("no listed leader", "CAT_NEWS_GEOPOLITICS"),
    (" say \"", "CAT_LIVE_SPEECH_MENTION"),
    (" say '", "CAT_LIVE_SPEECH_MENTION"),
    (" say \u201c", "CAT_LIVE_SPEECH_MENTION"),
    ("turkey pardon", "CAT_LIVE_SPEECH_MENTION"),
    ("press conference", "CAT_LIVE_SPEECH_MENTION"),
    ("earnings call", "CAT_LIVE_SPEECH_MENTION"),
    ("state of the union", "CAT_LIVE_SPEECH_MENTION"),
    ("say during", "CAT_LIVE_SPEECH_MENTION"),
    ("post on x", "CAT_TWEET_POST_CLIFF"),
    ("post again on x", "CAT_TWEET_POST_CLIFF"),
    ("tweets", "CAT_TWEET_POST_CLIFF"),
    ("tweet ", "CAT_TWEET_POST_CLIFF"),
    ("spotify", "CAT_POP_CULTURE_CLIFF"),
    ("billboard", "CAT_POP_CULTURE_CLIFF"),
    ("netflix", "CAT_POP_CULTURE_CLIFF"),
    ("apple music", "CAT_POP_CULTURE_CLIFF"),
    ("hot 100", "CAT_POP_CULTURE_CLIFF"),
    ("song this week", "CAT_POP_CULTURE_CLIFF"),
    ("#1 song", "CAT_POP_CULTURE_CLIFF"),
    ("#2 song", "CAT_POP_CULTURE_CLIFF"),
    ("#3 song", "CAT_POP_CULTURE_CLIFF"),
    ("top song", "CAT_POP_CULTURE_CLIFF"),
    ("top 10 song", "CAT_POP_CULTURE_CLIFF"),
    ("most streamed", "CAT_POP_CULTURE_CLIFF"),
    ("most-streamed", "CAT_POP_CULTURE_CLIFF"),
    ("ultimate self-defense", "CAT_POP_CULTURE_CLIFF"),
    ("#1 movie", "CAT_POP_CULTURE_CLIFF"),
    ("#2 movie", "CAT_POP_CULTURE_CLIFF"),
    ("movie this week", "CAT_POP_CULTURE_CLIFF"),
    ("#1 show", "CAT_POP_CULTURE_CLIFF"),
    ("#2 show", "CAT_POP_CULTURE_CLIFF"),
    ("show this week", "CAT_POP_CULTURE_CLIFF"),
    ("youtube video", "CAT_POP_CULTURE_CLIFF"),
    ("music video", "CAT_POP_CULTURE_CLIFF"),
    ("grammy", "CAT_POP_CULTURE_CLIFF"),
    ("debut at #", "CAT_POP_CULTURE_CLIFF"),
    ("dancing with the stars", "CAT_POP_CULTURE_CLIFF"),
    ("big brother", "CAT_POP_CULTURE_CLIFF"),
    ("love island", "CAT_POP_CULTURE_CLIFF"),
    ("the masked singer", "CAT_POP_CULTURE_CLIFF"),
    ("american idol", "CAT_POP_CULTURE_CLIFF"),
    ("the bachelor", "CAT_POP_CULTURE_CLIFF"),
    ("the bachelorette", "CAT_POP_CULTURE_CLIFF"),
    ("survivor:", "CAT_POP_CULTURE_CLIFF"),
    ("survivor season", "CAT_POP_CULTURE_CLIFF"),
    ("subathon", "CAT_STREAMER_CLIFF"),
    ("subscriber", "CAT_STREAMER_CLIFF"),
    ("ludwig", "CAT_STREAMER_CLIFF"),
    ("kaicenat", "CAT_STREAMER_CLIFF"),
    ("kai cenat", "CAT_STREAMER_CLIFF"),
    ("ishowspeed", "CAT_STREAMER_CLIFF"),
    ("mrbeast", "CAT_STREAMER_CLIFF"),
    (" vs. ", "CAT_LIVE_MATCH_H2H"),
    (" vs ", "CAT_LIVE_MATCH_H2H"),
    ("end in a draw", "CAT_LIVE_MATCH_H2H"),
    ("win on penalties", "CAT_LIVE_MATCH_H2H"),
    ("match winner", "CAT_LIVE_MATCH_H2H"),
    ("chess", "CAT_LIVE_MATCH_H2H"),
    ("davis cup", "CAT_LIVE_MATCH_H2H"),
)
_LP2A_IMMINENT_TOURNAMENT_PATTERNS: Tuple[str, ...] = (
    "davis cup",
    "finals",
    "world cup",
    "playoffs",
    "championship",
    "tournament",
    "grand slam",
    "australian open",
    "wimbledon",
    "us open",
    "french open",
    "roland garros",
    "super bowl",
    "stanley cup",
    "world series",
    "march madness",
    "champions league",
    "europa league",
    "copa america",
)
_LP2A_IMMINENT_ELECTION_PATTERNS: Tuple[str, ...] = (
    "election",
    "elections",
    "mayoral",
    "referendum",
    "voter turnout",
    "on the ballot",
    "midterm",
)
# v13.1.5: Live single-day broadcast / holiday parade / awards ceremonies resolve during a live TV
# window ~12-16h BEFORE Polymarket's 04:59 UTC endDate (e.g. mkt=7359699 Macy's Thanksgiving Day Parade
# starting 13:30 UTC vs endDate 04:59 UTC next day). Preserve calm advance harvesting (>36h TTE)
# and cleanly evacuate at $0.00 loss inside <=36h TTE before overnight forecasts / live broadcast start.
_LP2A_IMMINENT_LIVE_BROADCAST_PATTERNS: Tuple[str, ...] = (
    "thanksgiving day parade",
    "thanksgiving parade",
    "parade",
    "halftime show",
    "academy awards",
    "oscars",
    "emmy awards",
    "golden globes",
    "tony awards",
    "eurovision",
    "met gala",
    "ball drop",
)
_LP2A_SHORT_TTE_CRYPTO_RE = re.compile(r"\b(?:5|15)\s*(?:m|min|mins|minute|minutes)\b")

# Wave 0 / Domain A Jump-Risk Exclusion Lists (opt-in via `v8_lp_2a_enable_domain_a_jump_filter`
# / `block_domain_a_jump_markets=True` so legacy unit tests remain 100% backward-compatible):
# Blocks discrete news/earnings/GPU-index/macro/kinetic-strike/sports-futures jump traps that
# caused 83% of live LP_2A scratch losses on Nov 26 (Anthropic Q4 revenue, NY Giants, Mbappé, Ornn).
DOMAIN_A_FORTRESS_PLUS_JUMP_PATTERNS: Tuple[str, ...] = (
    # 1. Ornn GPU rental / hardware indices & Parcl Labs daily housing price indices
    #    (discrete daily oracle prints that gap 15-30c in 1s on thin books, e.g. mkt=5194659 -$3.57 on Nov 28)
    "ornn",
    "h100 rental",
    "h200 index",
    "b200 rental",
    "b300 rental",
    "rtx 5090 index",
    "gpu compute",
    "parcl",
    "median home value",
    "sales price index",
    # 2. Corporate earnings / quarterly financials
    "crpo",
    "same store sales",
    "gross margin",
    "organic net sales",
    "earnings per share",
    "quarterly revenue",
    "q1 ",
    "q2 ",
    "q3 ",
    "q4 ",
    " eps ",
    # 3. Macro CPI / inflation / labor / FOMC releases
    "annual inflation",
    "cpi ",
    "consumer price",
    "jolts",
    "job openings",
    "nonfarm",
    "payrolls",
    "pce ",
    "unemployment rate",
    "fomc",
    "interest rate decision",
    "gdp growth",
    # 4. Military / kinetic strike markets
    "military action",
    "airstrike",
    "missile strike",
    "strike on ",
    "invade ",
    "ceasefire",
)
DOMAIN_A_SPORTS_FUTURES_JUMP_PATTERNS: Tuple[str, ...] = (
    # 5. Season-long sports player/team award, division & esports futures (jump 15-25c on game days)
    "nfl ",
    "nba ",
    "mlb ",
    "nhl ",
    "ncaa ",
    "regular season",
    "rushing yards",
    "receiving yards",
    "passing yards",
    "touchdowns",
    "coach of the year",
    " mvp",
    "super bowl",
    "stanley cup",
    "world series",
    "premier league",
    "champions league",
    "clean sheets",
    "la liga",
    "serie a",
    "bundesliga",
    "pgl major",
    "counter-strike",
    "cs2 ",
    "dota ",
    "valorant",
    "heisman",
    "ballon d'or",
    "lead the nba",
    "lead the nfl",
    "home runs",
    "strikeouts",
    "d1 rushing",
    "nfc east",
    "nfc west",
    "nfc north",
    "nfc south",
    "afc east",
    "afc west",
    "afc north",
    "afc south",
    "most goals in",
    "score the most goals",
    "top goalscorer",
    "golden boot",
    # College football / NCAA conference championship futures (e.g. mkt=3249932 Buffalo Bulls 2026 MAC Championship, 5%-fee sports_fees_v3)
    "mac championship",
    "sec championship",
    "acc championship",
    "big ten championship",
    "big 12 championship",
    "big east championship",
    "pac-12 championship",
    "aac championship",
    "mountain west championship",
    "sun belt championship",
    "conference usa championship",
    "cfb championship",
    "college football",
    "national championship",
)


def is_domain_a_jump_market(question: str = "", slug: str = "", description: str = "") -> bool:
    """
    Domain A Jump-Risk Classifier (`PCL-033` / Wave 0 live bleed stopper):
    Returns True for Ornn GPU indices, corporate quarterly earnings/revenue/cRPO,
    macro CPI/JOLTS/FOMC/GDP prints, kinetic military strikes, and season-long
    sports/esports player/team/division futures.
    """
    txt = f" {str(question or '').lower()} {str(slug or '').lower().replace('-', ' ')} "
    desc_low = f" {str(description or '').lower()[:500]} "
    for pat in DOMAIN_A_FORTRESS_PLUS_JUMP_PATTERNS:
        if pat in txt or pat in desc_low:
            return True
    for pat in DOMAIN_A_SPORTS_FUTURES_JUMP_PATTERNS:
        if pat in txt:
            return True
    return False


def classify_lp2a_catalyst_and_cluster(
    question: str = "",
    slug: str = "",
    *,
    rem_tte_sec: Optional[float] = None,
    macro_blackout_sec: float = 86400.0,
    strict_calm_mode: bool = False,
    block_weather_markets: bool = False,
    block_domain_a_jump_markets: bool = False,
    description: str = "",
) -> Tuple[bool, str, str]:
    """
    v11.0/v11.2 Discrete-Catalyst Screen & Cross-Event Keyword Cluster Classifier for `LP_2A`.
    Returns `(is_blocked, block_reason, cluster_key)`:
      - Always blocks sudden streamer-deadline, social post-count, and geopolitical/outage headline jump traps.
      - Blocks scheduled binary macro/earnings prints inside `macro_blackout_sec` (default 24h), OR at ALL TTEs
        (along with IPO/equity/stock/AI-news, short-TTE crypto up/down, and pop-culture/announcement cliffs)
        when `strict_calm_mode=True`.
      - Groups correlated same-topic / same-city weather / IPO markets into a canonical `cluster_key`
        even when Gamma assigns separate `event_id`s.
    """
    txt = f"{str(question or '').lower()} {str(slug or '').lower().replace('-', ' ')}".strip()
    desc_low = str(description or "").lower().strip()
    if not txt and not desc_low:
        return False, "", ""
    if strict_calm_mode and desc_low:
        for d_pat, d_cl in (
            ("spotify", "CAT_POP_CULTURE_CLIFF"),
            ("billboard", "CAT_POP_CULTURE_CLIFF"),
            ("apple music", "CAT_POP_CULTURE_CLIFF"),
            ("most streamed", "CAT_POP_CULTURE_CLIFF"),
            ("most-streamed", "CAT_POP_CULTURE_CLIFF"),
            ("box office", "CAT_POP_CULTURE_CLIFF"),
            ("rotten tomatoes", "CAT_POP_CULTURE_CLIFF"),
            ("wunderground", "CAT_WEATHER_GENERAL"),
            ("metar", "CAT_WEATHER_GENERAL"),
            ("status page", "CAT_NEWS_OUTAGE"),
            ("githubstatus", "CAT_NEWS_OUTAGE"),
            ("downdetector", "CAT_NEWS_OUTAGE"),
            ("cloudflarestatus", "CAT_NEWS_OUTAGE"),
            ("status.aws", "CAT_NEWS_OUTAGE"),
            ("status.openai", "CAT_NEWS_OUTAGE"),
            ("major outage", "CAT_NEWS_OUTAGE"),
            ("critical incident", "CAT_NEWS_OUTAGE"),
            ("final episode", "CAT_POP_CULTURE_CLIFF"),
            ("reality dance competition", "CAT_POP_CULTURE_CLIFF"),
        ):
            if d_pat in desc_low:
                return True, f"LP2A_STRICT_CALM_DESC_SOURCE_BLOCKED:{d_cl}", d_cl
    for pat, cl_key, always_blk in _LP2A_DISCRETE_CATALYST_PATTERNS:
        if pat in txt:
            if always_blk or strict_calm_mode:
                return True, f"LP2A_DISCRETE_CATALYST_BLOCKED:{cl_key}", cl_key
            if rem_tte_sec is not None and float(rem_tte_sec) <= float(macro_blackout_sec) + 1e-6:
                return True, f"LP2A_MACRO_BLACKOUT_24H:{cl_key}", cl_key
            return False, "", cl_key
    if "ipo" in txt and ("anthropic" in txt or "openai" in txt or "spacex" in txt or "stripe" in txt):
        for co in ("anthropic", "openai", "spacex", "stripe"):
            if co in txt:
                ck_ipo = f"CAT_IPO_{co.upper()}"
                if strict_calm_mode:
                    return True, f"LP2A_STRICT_CALM_IPO_BLOCKED:{ck_ipo}", ck_ipo
                return False, "", ck_ipo
    if strict_calm_mode:
        for s_pat, s_cl in _LP2A_STRICT_CALM_JUMP_PATTERNS:
            if s_pat in txt:
                return True, f"LP2A_STRICT_CALM_JUMP_BLOCKED:{s_cl}", s_cl
        if _LP2A_SHORT_TTE_CRYPTO_RE.search(txt) and any(
            k in txt for k in ("btc", "bitcoin", "eth", "ethereum", "sol", "solana", "xrp", "doge", "crypto", "up", "down", "above", "below")
        ):
            return True, "LP2A_STRICT_CALM_CRYPTO_SHORT_TTE:CAT_CRYPTO_SHORT_TTE", "CAT_CRYPTO_SHORT_TTE"
        # v12.8.4 Imminent Live Tournament (<=14d) & Imminent Election/Referendum (<=5d) Blackouts:
        # Preserves calm far-dated futures (e.g. 2027 Australian Open @ 66d, 2027 French Presidential @ 144d)
        # while blocking/evacuating in-progress tournaments (Davis Cup Finals 96h) and final-week election cliffs
        # (2026 Taiwan local elections 77h, 2026 Spanish general election 101h) at $0.00 loss.
        if rem_tte_sec is not None:
            _tte_sec_f = float(rem_tte_sec)
            if _tte_sec_f <= 14.0 * 86400.0 + 1e-6 and any(tp in txt for tp in _LP2A_IMMINENT_TOURNAMENT_PATTERNS):
                return True, "LP2A_IMMINENT_TOURNAMENT_BLOCKED:CAT_LIVE_TOURNAMENT", "CAT_LIVE_TOURNAMENT"
            if _tte_sec_f <= 5.0 * 86400.0 + 1e-6 and any(ep in txt for ep in _LP2A_IMMINENT_ELECTION_PATTERNS):
                return True, "LP2A_IMMINENT_ELECTION_BLOCKED:CAT_IMMINENT_ELECTION", "CAT_IMMINENT_ELECTION"
            if _tte_sec_f <= 36.0 * 3600.0 + 1e-6 and any(bp in txt for bp in _LP2A_IMMINENT_LIVE_BROADCAST_PATTERNS):
                return True, "LP2A_IMMINENT_LIVE_BROADCAST_BLOCKED:CAT_LIVE_BROADCAST", "CAT_LIVE_BROADCAST"
    if block_domain_a_jump_markets and is_domain_a_jump_market(question, slug, description):
        return True, "LP2A_DOMAIN_A_JUMP_BLOCKED:CAT_DOMAIN_A_JUMP", "CAT_DOMAIN_A_JUMP"
    if "highest temperature in " in txt or "lowest temperature in " in txt or "temperature in " in txt or "snowfall" in txt or "rainfall" in txt:
        import re as _re_wx
        m_city = _re_wx.search(r"(?:highest|lowest)?\s*temperature in ([a-z][a-z\s]{1,24}?)(?:\s+be\b|\s+on\b|$)", txt)
        city_ck = (f"CAT_WEATHER_{'_'.join(m_city.group(1).strip().split()).upper()}" if m_city else "CAT_WEATHER_GENERAL")
        if block_weather_markets:
            return True, f"LP2A_WEATHER_BLOCKED:{city_ck}", city_ck
        if m_city:
            return False, "", city_ck
    # v12.6 D-007 Cross-Month Underlying Correlation Clustering (non-blocking):
    # Groups separate monthly Gamma event_ids on the same underlying (e.g. OpenAI Nov vs Dec valuation)
    # so combined exposure strictly honors the <= 15% NAV per-cluster D-007 cap.
    if "valuation" in txt:
        for co in ("openai", "anthropic", "spacex", "stripe", "xai", "databricks", "bytedance"):
            if co in txt:
                return False, "", f"CAT_VALUATION_{co.upper()}"
    if "revenue" in txt:
        for co in ("anthropic", "openai", "spacex", "stripe", "xai", "nvidia", "tesla"):
            if co in txt:
                return False, "", f"CAT_REVENUE_{co.upper()}"
    if "south african inflation" in txt or "south africa inflation" in txt:
        return False, "", "CAT_INFLATION_SOUTH_AFRICA"
    if "general mills" in txt:
        return False, "", "CAT_EARNINGS_GENERAL_MILLS"
    if "kroger" in txt:
        return False, "", "CAT_EARNINGS_KROGER"
    if "net worth" in txt and "elon musk" in txt:
        return False, "", "CAT_NETWORTH_ELON_MUSK"
    if "median home value in " in txt:
        import re as _re_hv
        m_hv = _re_hv.search(r"median home value in ([a-z][a-z\s]{1,24}?)(?:\s+be\b|\s+on\b|$)", txt)
        if m_hv:
            return False, "", f"CAT_HOMEVAL_{'_'.join(m_hv.group(1).strip().split()).upper()}"
    if "dozen eggs" in txt:
        return False, "", "CAT_CPI_DOZEN_EGGS"
    if "ornn " in txt:
        for gpu in ("rtx 5090", "rtx 4090", "h200", "h100", "b200"):
            if gpu in txt:
                return False, "", f"CAT_ORNN_{gpu.replace(' ', '_').upper()}"
    # v12.8.2 D-007 Cross-Event Political Leader / Election Correlation Clustering (non-blocking):
    # Prevents double-stacking correlated markets on the same leader/election across separate Gamma event_ids
    # (e.g. mkt=2750302 "Benjamin Netanyahu next leader out" + mkt=6254929 "Netanyahu out by March 31, 2027").
    for leader_pat, leader_ck in (
        ("netanyahu", "CAT_LEADER_NETANYAHU"),
        ("howard lutnick", "CAT_LEADER_LUTNICK"),
        ("lutnick", "CAT_LEADER_LUTNICK"),
        ("jerome powell", "CAT_LEADER_POWELL"),
        ("donald trump", "CAT_LEADER_TRUMP"),
        ("keir starmer", "CAT_LEADER_STARMER"),
        ("emmanuel macron", "CAT_LEADER_MACRON"),
        ("zelensky", "CAT_LEADER_ZELENSKY"),
        ("vladimir putin", "CAT_LEADER_PUTIN"),
        ("khamenei", "CAT_LEADER_KHAMENEI"),
        ("gabriel attal", "CAT_POLITICS_FRANCE_ELECTION"),
        ("douard philippe", "CAT_POLITICS_FRANCE_ELECTION"),
        ("marine le pen", "CAT_POLITICS_FRANCE_ELECTION"),
        ("french presidential election", "CAT_POLITICS_FRANCE_ELECTION"),
        ("france presidential", "CAT_POLITICS_FRANCE_ELECTION"),
        ("spanish general election", "CAT_POLITICS_SPAIN_ELECTION"),
        ("spain general election", "CAT_POLITICS_SPAIN_ELECTION"),
        ("taiwan local election", "CAT_POLITICS_TAIWAN_ELECTION"),
        ("new taipei", "CAT_POLITICS_TAIWAN_ELECTION"),
        ("kaohsiung", "CAT_POLITICS_TAIWAN_ELECTION"),
        ("searched person on google", "CAT_GOOGLE_MOST_SEARCHED"),
        ("most searched people", "CAT_GOOGLE_MOST_SEARCHED"),
        # v13.1.6 D-007 Cross-Event Russia-Ukraine Frontline Correlation Clustering (non-blocking):
        # Prevents double-stacking adjacent Donetsk/frontline capture markets across separate Gamma event_ids
        # (e.g. mkt=6026026 Novyi Donbas + mkt=7299933 Dobropillia = 21% NAV > 15% D-007 cap).
        ("russia capture", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("russia re-enter", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("russia enter", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("donbas", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("donetsk", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("dobropillia", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("pokrovsk", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("chasiv yar", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("kupiansk", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("kupyansk", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("toretsk", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("kostyantynivka", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("sloviansk", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("kramatorsk", "CAT_UKRAINE_RUSSIA_FRONT"),
        ("zaporizhzhia", "CAT_UKRAINE_RUSSIA_FRONT"),
    ):
        if leader_pat in txt:
            return False, "", leader_ck
    return False, "", ""


def check_v8_market_safety_guard(
    *,
    market_ids: Sequence[str] = (),
    uma_statuses: Sequence[str] = (),
    trade_ids: Sequence[str] = (),
    questions: Sequence[str] = (),
    slugs: Sequence[str] = (),
    rem_tte_sec: Optional[float] = None,
    block_discrete_catalysts: bool = False,
) -> Tuple[bool, str]:
    """
    Enforces non-overridable `D-001` non-interference on the 4 disputed `KMIA` Nov 7 positions
    (`6707502`, `6707503`), any market in `umaResolutionStatus == "disputed"`, and (when
    `block_discrete_catalysts=True`) v11.0 `LP_2A` discrete-catalyst jump blackouts.
    """
    for mid in market_ids:
        m_clean = str(mid or "").strip()
        if m_clean in FROZEN_DISPUTED_MARKET_IDS:
            return False, f"D001_FROZEN_KMIA_MARKET_BLOCKED:{m_clean}"
    for tid in trade_ids:
        t_up = str(tid or "").strip().upper()
        if any(sub in t_up for sub in FROZEN_DISPUTED_TRADE_SUBSTRINGS):
            return False, f"D001_FROZEN_KMIA_POSITION_BLOCKED:{tid}"
    for st in uma_statuses:
        if str(st or "").strip().lower() == "disputed":
            return False, "D001_UMA_DISPUTED_STATUS_BLOCKED"
    if block_discrete_catalysts:
        q_join = " ".join(str(x or "") for x in questions)
        s_join = " ".join(str(x or "") for x in slugs)
        blk_c, rsn_c, _ = classify_lp2a_catalyst_and_cluster(q_join, s_join, rem_tte_sec=rem_tte_sec)
        if blk_c:
            return False, rsn_c
    return True, "OK"



def compute_v8_reconciled_concentration_cap_usd(
    reconciled_nav_usd: float,
    *,
    is_two_leg_opposing_box: bool = False,
    existing_event_exposure_usd: float = 0.0,
) -> float:
    """
    Computes remaining USD clip headroom strictly off reconciled floor/mark-to-bid NAV
    (NEVER inflated book equity `$99.67`), enforcing `<= 15%` per correlated single-event /
    weather station (`§7.1a` / `D-007`) and `<= 25%` per opposing 2-leg dominance/complete-set box.
    """
    nav = max(0.0, float(reconciled_nav_usd or 0.0))
    if not math.isfinite(nav) or nav <= 0.0:
        return 0.0
    cap_frac = DOMINANCE_BOX_CONCENTRATION_CAP_FRAC if is_two_leg_opposing_box else SINGLE_EVENT_CONCENTRATION_CAP_FRAC
    gross_cap = nav * cap_frac
    used = max(0.0, float(existing_event_exposure_usd or 0.0))
    return round(max(0.0, gross_cap - used), 6)


def compute_vm_hurdle_bps_per_hr(reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD) -> float:
    """Portfolio-wide hourly VM hurdle (bps/hr) — zeroed per R3 (VM cost removed from profitability hurdles)."""
    _ = reconciled_nav_usd
    return 0.0


def verify_same_oracle_compatibility(
    *,
    asset_a: str,
    asset_b: str,
    oracle_a: str,
    oracle_b: str,
    horizon_a: str = "",
    horizon_b: str = "",
) -> Tuple[bool, str]:
    """
    Enforces strict oracle parity (`R1` vs `R3`):
      - Blocks `1h` Crypto (`Binance spot candle`) paired against `5m/15m/4h` Crypto (`Chainlink 60s TWAP`).
      - Permits `5m/15m/4h` Crypto pairs on identical asset + `chainlink_twap_60s`.
      - Permits `15m/1h` Metals (`XAU`, `XAG`) on identical `chainlink_forex` stream.
    """
    sym_a = str(asset_a or "").strip().upper()
    sym_b = str(asset_b or "").strip().upper()
    if not sym_a or sym_a != sym_b:
        return False, f"ASSET_MISMATCH:{sym_a}!={sym_b}"

    hz_a = str(horizon_a or "").strip().lower()
    hz_b = str(horizon_b or "").strip().lower()
    is_metal = sym_a in {"XAU", "XAG", "GOLD", "SILVER"}

    # Explicit 1h Binance vs 5m/15m/4h Chainlink crypto trap guard
    if not is_metal and ({hz_a, hz_b} & {"1h", "hourly"}) and ({hz_a, hz_b} & {"5m", "15m", "4h"}):
        return False, "CROSS_ORACLE_CRYPTO_1H_BINANCE_VS_CHAINLINK_TWAP_BLOCKED"

    ora_a = str(oracle_a or "").strip().lower()
    ora_b = str(oracle_b or "").strip().lower()
    if not ora_a or not ora_b or ora_a != ora_b:
        return False, f"ORACLE_MISMATCH:{ora_a}!={ora_b}"
    return True, "OK"



_HEX64_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")


@dataclass(frozen=True)
class V8NegRiskOutcomeInput:
    market_id: str
    condition_id: str
    label: str
    yes_token_id: str
    no_token_id: str
    yes_book: V8NormalizedBook
    no_book: V8NormalizedBook
    fee_spec: FeeScheduleSpec
    neg_risk_market_id: str = ""
    neg_risk_augmented: bool = False
    enable_neg_risk_other: bool = False
    is_placeholder: bool = False
    is_other: bool = False
    is_closed: bool = False
    uma_status: str = ""


def verify_closed_intact_negrisk_slate(
    outcomes: Sequence[V8NegRiskOutcomeInput],
    *,
    event_neg_risk: bool,
    event_neg_risk_augmented: bool,
    expected_market_count: Optional[int] = None,
    skipped_unresolved_sibling_count: int = 0,
) -> Tuple[bool, str]:
    """
    Unconditionally blocks incomplete, event-grouped, augmented, placeholder, or mutable-`Other`
    NegRisk slates (`R4` + `@verifier` strict 64-hex `negRiskMarketID` partition invariant).
    """
    if not event_neg_risk:
        return False, "NOT_NEGRISK_EVENT"
    if event_neg_risk_augmented:
        return False, "NEGRISK_AUGMENTED_PARTITION_TRAP_BLOCKED"
    if int(skipped_unresolved_sibling_count or 0) > 0:
        return False, f"SKIPPED_UNRESOLVED_SIBLINGS_IN_SLATE:{int(skipped_unresolved_sibling_count)}"
    n = len(outcomes)
    if n < 3:
        return False, f"INSUFFICIENT_NEGRISK_OUTCOMES:{n}"
    if expected_market_count is not None and int(expected_market_count) != n:
        return False, f"INCOMPLETE_SLATE_MARKET_COUNT:{n}!={int(expected_market_count)}"

    ok_safe, rsn_safe = check_v8_market_safety_guard(
        market_ids=[o.market_id for o in outcomes],
        uma_statuses=[o.uma_status for o in outcomes],
    )
    if not ok_safe:
        return False, rsn_safe

    nr_ids = {str(o.neg_risk_market_id or "").strip().lower() for o in outcomes}
    if len(nr_ids) != 1:
        return False, "MISMATCHED_NEGRISK_MARKET_IDS_ACROSS_SLATE"
    sole_nr_id = next(iter(nr_ids))
    if not _HEX64_RE.match(sole_nr_id):
        return False, f"MISSING_OR_NON_HEX64_NEGRISK_MARKET_ID:{sole_nr_id}"

    for o in outcomes:
        if o.neg_risk_augmented:
            return False, f"MARKET_LEVEL_NEGRISK_AUGMENTED_BLOCKED:{o.market_id}"
        if o.enable_neg_risk_other:
            return False, f"MARKET_LEVEL_NEGRISK_OTHER_ENABLED_BLOCKED:{o.market_id}"
        if o.is_closed:
            return False, f"CLOSED_SUBMARKET_IN_SLATE:{o.market_id}"
        if o.is_placeholder:
            return False, f"PLACEHOLDER_OUTCOME_BLOCKED:{o.label}"
        if o.is_other:
            return False, f"MUTABLE_OTHER_OUTCOME_BLOCKED:{o.label}"
        lbl_l = str(o.label or "").strip().lower()
        if lbl_l in {"other", "others", "field", "none of the above", "any other"} or lbl_l.startswith("placeholder"):
            return False, f"IMPLICIT_OTHER_OR_PLACEHOLDER_BLOCKED:{o.label}"
    return True, "OK"



# ============================================================================
# L2 Multi-Rung Exact Fee-Curve Walkers
# ============================================================================


def walk_l2_buy_cost_for_net_shares(
    book: V8NormalizedBook,
    target_net_shares: float,
    fee_spec: FeeScheduleSpec,
) -> Optional[Tuple[float, float, float, float]]:
    """
    Walks `book.asks` to acquire exact `target_net_shares` AFTER Polymarket Protocol V2
    outcome-share fee haircut (`h(p) = fee_ps(p) / p`).
    Returns `(total_usdc_cost, gross_shares_ordered, total_fee_usdc, worst_ask_px)` or `None` if depth insufficient.
    """
    q_req = float(target_net_shares or 0.0)
    if q_req <= 0.0 or not book.asks:
        return None
    rate = fee_spec.rate if fee_spec.fees_enabled else 0.0
    exp = fee_spec.exponent
    rem_net = q_req
    tot_usd = 0.0
    tot_gross_sh = 0.0
    tot_fee_usd = 0.0
    worst_px = book.asks[0][0]

    for px, avail_gross in book.asks:
        q_px, _ = quantize_polymarket_price(px, "BUY", explicit_tick_size=book.tick_size, is_maker=False)
        h = compute_v2_buy_share_haircut_frac(q_px, fee_rate=rate, fee_exponent=exp, is_maker=False)
        net_deliverable = avail_gross * max(0.50, 1.0 - h)
        if net_deliverable <= 1e-9:
            continue
        take_net = min(rem_net, net_deliverable)
        take_gross = take_net / max(0.50, 1.0 - h)
        rung_usd = take_gross * q_px
        rung_pure = take_net * q_px
        tot_usd += rung_usd
        tot_gross_sh += take_gross
        tot_fee_usd += max(0.0, rung_usd - rung_pure)
        worst_px = q_px
        rem_net -= take_net
        if rem_net <= 1e-9:
            return round(tot_usd, 6), round(tot_gross_sh, 6), round(tot_fee_usd, 6), round(worst_px, 6)
    return None


def walk_l2_sell_proceeds_for_shares(
    book: V8NormalizedBook,
    sell_shares: float,
    fee_spec: FeeScheduleSpec,
) -> Optional[Tuple[float, float, float]]:
    """
    Walks `book.bids` to sell exact `sell_shares` gross/net shares, deducting cash taker fee.
    Returns `(net_usdc_proceeds, total_fee_usdc, worst_bid_px)` or `None` if depth insufficient.
    """
    q_sell = float(sell_shares or 0.0)
    if q_sell <= 0.0 or not book.bids:
        return None
    rate = fee_spec.rate if fee_spec.fees_enabled else 0.0
    exp = fee_spec.exponent
    rem = q_sell
    tot_net_usd = 0.0
    tot_fee_usd = 0.0
    worst_px = book.bids[0][0]

    for px, avail_sh in book.bids:
        q_px, _ = quantize_polymarket_price(px, "SELL", explicit_tick_size=book.tick_size, is_maker=False)
        net_ps, _, fee_ps = compute_net_sell_proceeds_per_share(
            q_px, fee_rate=rate, fee_exponent=exp, is_maker=False
        )
        take = min(rem, avail_sh)
        if take <= 0.0:
            continue
        tot_net_usd += take * net_ps
        tot_fee_usd += take * fee_ps
        worst_px = q_px
        rem -= take
        if rem <= 1e-9:
            return round(tot_net_usd, 6), round(tot_fee_usd, 6), round(worst_px, 6)
    return None


def strip_l2_bids_above_price(
    book: V8NormalizedBook,
    max_bid_px: float,
    *,
    strict_below: bool = False,
) -> V8NormalizedBook:
    """
    Option P1-A (`Dominus v12.11`): Returns a `V8NormalizedBook` view excluding pre-fill bids
    strictly above `max_bid_px` (Mode B: `strict_below=False`, keeping `px <= max_bid_px`),
    or at-and-above `max_bid_px` (Mode A: `strict_below=True`, keeping `px < max_bid_px`).
    Used by `DUAL_BUY` post-fill unwind-floor and 2.5x stress-cliff evaluations so a behind-L1
    bid never counts strictly-higher pre-fill L1 bids (already swept before our bid fills)
    as available post-fill exit liquidity.
    """
    lim = float(max_bid_px)
    kept = tuple(
        (px, sz)
        for px, sz in (book.bids or ())
        if (px < lim - 1e-9 if strict_below else px <= lim + 1e-9)
    )
    return V8NormalizedBook(
        token_id=book.token_id,
        bids=kept,
        asks=book.asks,
        tick_size=book.tick_size,
        min_order_size=book.min_order_size,
    )


# ============================================================================
# Engine 1 (`SYNTH_SPLIT_ROUTER`): Synthetic Split-Sell & NegRisk Convert Router
# ============================================================================


@dataclass(frozen=True)
class SynthBinaryRouteQuote:
    market_id: str
    target_side: str  # "YES" | "NO"
    shares: float
    recommended_route: str  # "SYNTH_SPLIT_SELL" | "DIRECT_ASK" | "UNFILLABLE"
    effective_unit_cost: float
    direct_unit_cost: Optional[float]
    synth_split_unit_cost: Optional[float]
    savings_per_share: float
    savings_bps: float
    integer_shares_preserved: bool
    raced_bid_fallback: str  # "CTF_MERGE_ZERO_LOSS"
    direct_gross_shares_needed: Optional[float] = None
    opp_worst_bid_px: Optional[float] = None
    target_worst_ask_px: Optional[float] = None


def compute_v2_haircut_asymmetry_savings_per_share(
    price: float,
    *,
    fee_rate: float,
    fee_exponent: float = 1.0,
) -> float:
    """
    Closed-form V8 Protocol-V2 Haircut Asymmetry Theorem:
    When `ask(target) == p` and `bid(opp) == 1 - p` on a fee-bearing binary market,
    `f(p) = r * (p*(1 - p))**exp == f(1 - p)`:
      Cost_direct(p) = p / (1 - f(p)/p) = p + f(p) + f(p)^2 / (p - f(p))
      Cost_synth(p)  = 1 - ((1 - p) - f(1 - p)) = p + f(p)
      Savings(p)     = Cost_direct(p) - Cost_synth(p) = f(p)^2 / (p - f(p)) > 0  for all r > 0!
    """
    p = float(price)
    if fee_rate <= 0.0 or p <= 0.001 or p >= 0.999:
        return 0.0
    f = compute_polymarket_taker_fee_per_gross_share(p, fee_rate=fee_rate, fee_exponent=fee_exponent, is_maker=False)
    if f <= 0.0 or p <= f:
        return 0.0
    return round((f * f) / (p - f), 8)


def is_ctf_v1_onchain_split_eligible(
    *,
    condition_id: str = "",
    neg_risk: bool = False,
    order_version: Optional[int] = None,
    market_version: str = "",
    position_ids: Optional[Sequence[Any]] = None,
    ctf_v1_split_verified: Optional[bool] = None,
    require_verified_for_zero_ask: bool = False,
) -> Tuple[bool, str]:
    """
    Verifies whether a binary market condition is eligible for live on-chain Gnosis CTF V1
    `splitPosition` when `pre_split_held=False`.
    Fails closed on NegRisk conditions, Exchange V3 / Protocol V2 markets (`order_version >= 3`,
    `version == "v2"`, bit-packed `positionIds`, or right-zero-padded 20-byte V2 `0x01...0000`
    condition IDs such as `mkt=7721058`), and unverified conditions when `direct` ask is `None`.
    """
    if ctf_v1_split_verified is False:
        return False, "CTF_V1_SPLIT_EXPLICITLY_DISABLED"
    if bool(neg_risk):
        return False, "NEGRISK_CONDITION_NOT_CTF_V1_SPLIT"
    if order_version is not None and not isinstance(order_version, bool):
        try:
            if int(order_version) >= 3:
                return False, "EXCHANGE_V3_PROTOCOL_V2_SPLIT_UNSUPPORTED"
        except (TypeError, ValueError):
            return False, "INVALID_ORDER_VERSION_FOR_SPLIT"
    ver_l = str(market_version or "").strip().lower()
    if ver_l in {"v2", "3", "v3", "exchange_v3", "protocol_v2", "v2_position"}:
        return False, "PROTOCOL_V2_MARKET_SPLIT_UNSUPPORTED"
    if position_ids is not None:
        if isinstance(position_ids, (list, tuple, set)) and len(position_ids) > 0:
            return False, "PROTOCOL_V2_POSITION_IDS_SPLIT_UNSUPPORTED"
        if isinstance(position_ids, str) and position_ids.strip() not in {"", "[]", "null", "None", "none"}:
            return False, "PROTOCOL_V2_POSITION_IDS_SPLIT_UNSUPPORTED"
    cid_s = str(condition_id or "").strip().lower()
    cid_hex = cid_s[2:] if cid_s.startswith("0x") else cid_s
    is_valid_32b_hex = bool(
        cid_s.startswith("0x")
        and len(cid_hex) == 64
        and all(ch in "0123456789abcdef" for ch in cid_hex)
        and cid_hex != ("0" * 64)
    )
    if is_valid_32b_hex and cid_hex[:8] != "00000000" and cid_hex.endswith("0" * 24):
        return False, "V2_PACKED_CONDITION_ID_SPLIT_UNSUPPORTED"
    if require_verified_for_zero_ask:
        if not cid_s or not is_valid_32b_hex:
            return False, "UNVERIFIED_CONDITION_ID_FOR_ZERO_ASK_SPLIT"
        has_explicit_v1 = bool(
            ctf_v1_split_verified is True
            or (order_version is not None and not isinstance(order_version, bool) and int(order_version) == 2)
            or ver_l in {"v1", "2", "ctf"}
        )
        if not has_explicit_v1:
            return False, "UNVERIFIED_CTF_V1_ZERO_ASK_SPLIT_BLOCKED"
    return True, "OK"


def evaluate_binary_synth_acquisition_route(
    *,
    market_id: str,
    target_side: str,
    target_book: V8NormalizedBook,
    opp_book: V8NormalizedBook,
    fee_spec: FeeScheduleSpec,
    shares: float = 10.0,
    uma_status: str = "",
    relayer_split_gas_usd: float = 0.0,
    pre_split_held: bool = True,
    ctf_v1_split_eligible: bool = True,
    min_opp_bid_depth_mult: float = 1.0,
    max_synth_unit_cost: Optional[float] = None,
) -> SynthBinaryRouteQuote:
    """
    Compares acquiring `shares` net integer shares of `target_side` via:
      1. `DIRECT_ASK`: crossing `target_book.asks` (`Cost_direct`), vs
      2. `SYNTH_SPLIT_SELL`: gasless Relayer V2 `CTF.splitPosition($1.00 * Q)` -> immediate FOK
         `SELL Q` of `opp_side` into `opp_book.bids` (`Cost_synth = Q - NetRev(opp) + gas`).
    If `SELL opp` kills (raced bid), caller holds `Q YES + Q NO` and merges via `CTF.mergePositions`
    for `$1.00 * Q` cash (`$0.00` directional principal loss).
    """
    q = float(math.floor(max(0.0, float(shares)) + 1e-9))
    ok_s, _ = check_v8_market_safety_guard(market_ids=(market_id,), uma_statuses=(uma_status,))
    if not ok_s or q < max(target_book.min_order_size, DEFAULT_MIN_ORDER_SHARES):
        return SynthBinaryRouteQuote(
            market_id=str(market_id),
            target_side=target_side.upper(),
            shares=q,
            recommended_route="UNFILLABLE",
            effective_unit_cost=9.99,
            direct_unit_cost=None,
            synth_split_unit_cost=None,
            savings_per_share=0.0,
            savings_bps=0.0,
            integer_shares_preserved=False,
            raced_bid_fallback="CTF_MERGE_ZERO_LOSS",
        )

    dir_walk = walk_l2_buy_cost_for_net_shares(target_book, q, fee_spec)
    opp_walk = walk_l2_sell_proceeds_for_shares(opp_book, q, fee_spec)

    dir_unit: Optional[float] = None
    dir_gross: Optional[float] = None
    t_worst: Optional[float] = None
    if dir_walk is not None and dir_walk[0] >= DEFAULT_MIN_MARKETABLE_BUY_USD:
        dir_unit = round(dir_walk[0] / q, 6)
        dir_gross = dir_walk[1]
        t_worst = dir_walk[3]

    syn_unit: Optional[float] = None
    o_worst: Optional[float] = None
    synth_allowed = bool(pre_split_held or ctf_v1_split_eligible)
    if opp_walk is not None and synth_allowed:
        tot_syn_cost = (1.0 * q) - opp_walk[0] + max(0.0, float(relayer_split_gas_usd))
        if tot_syn_cost > 0.0:
            cand_syn_unit = round(tot_syn_cost / q, 6)
            cand_o_worst = opp_walk[2]
            depth_ok = True
            if not pre_split_held and float(min_opp_bid_depth_mult) > 1.0 + 1e-9:
                fr_s = fee_spec.rate if fee_spec.fees_enabled else 0.0
                fe_s = fee_spec.exponent
                unit_cap_s = (
                    float(max_synth_unit_cost)
                    if (max_synth_unit_cost is not None and math.isfinite(float(max_synth_unit_cost)))
                    else (
                        1.0
                        - compute_net_sell_proceeds_per_share(
                            max(0.01, float(cand_o_worst or 0.01)),
                            fee_rate=fr_s,
                            fee_exponent=fe_s,
                        )[0]
                        + 1e-6
                    )
                )
                qual_opp_sh = sum(
                    float(sz_b)
                    for px_b, sz_b in opp_book.bids
                    if (1.0 - compute_net_sell_proceeds_per_share(px_b, fee_rate=fr_s, fee_exponent=fe_s)[0])
                    <= unit_cap_s + 1e-9
                )
                if qual_opp_sh + 1e-6 < float(min_opp_bid_depth_mult) * q:
                    depth_ok = False
            if max_synth_unit_cost is not None and math.isfinite(float(max_synth_unit_cost)):
                if cand_syn_unit > float(max_synth_unit_cost) + 1e-9:
                    depth_ok = False
            if depth_ok:
                syn_unit = cand_syn_unit
                o_worst = cand_o_worst

    if dir_unit is None and syn_unit is None:
        return SynthBinaryRouteQuote(
            market_id=str(market_id),
            target_side=target_side.upper(),
            shares=q,
            recommended_route="UNFILLABLE",
            effective_unit_cost=9.99,
            direct_unit_cost=None,
            synth_split_unit_cost=None,
            savings_per_share=0.0,
            savings_bps=0.0,
            integer_shares_preserved=False,
            raced_bid_fallback="CTF_MERGE_ZERO_LOSS",
        )

    if syn_unit is not None and (dir_unit is None or syn_unit < dir_unit - 1e-6):
        sav = round((dir_unit - syn_unit) if dir_unit is not None else 0.0, 6)
        return SynthBinaryRouteQuote(
            market_id=str(market_id),
            target_side=target_side.upper(),
            shares=q,
            recommended_route="SYNTH_SPLIT_SELL",
            effective_unit_cost=syn_unit,
            direct_unit_cost=dir_unit,
            synth_split_unit_cost=syn_unit,
            savings_per_share=sav,
            savings_bps=round(sav * 10_000.0, 2),
            integer_shares_preserved=True,
            raced_bid_fallback="CTF_MERGE_ZERO_LOSS",
            direct_gross_shares_needed=dir_gross,
            opp_worst_bid_px=o_worst,
            target_worst_ask_px=t_worst,
        )

    assert dir_unit is not None
    return SynthBinaryRouteQuote(
        market_id=str(market_id),
        target_side=target_side.upper(),
        shares=q,
        recommended_route="DIRECT_ASK",
        effective_unit_cost=dir_unit,
        direct_unit_cost=dir_unit,
        synth_split_unit_cost=syn_unit,
        savings_per_share=0.0,
        savings_bps=0.0,
        integer_shares_preserved=bool(not fee_spec.fees_enabled or fee_spec.rate <= 0.0),
        raced_bid_fallback="CTF_MERGE_ZERO_LOSS",
        direct_gross_shares_needed=dir_gross,
        opp_worst_bid_px=o_worst,
        target_worst_ask_px=t_worst,
    )


@dataclass(frozen=True)
class UpgradedBoxRoutePlan:
    box_id: str
    shares: float
    leg_a_route: SynthBinaryRouteQuote
    leg_b_route: SynthBinaryRouteQuote
    direct_box_unit_cost: Optional[float]
    routed_box_unit_cost: float
    guaranteed_floor_payout_per_share: float
    corridor_payout_per_share: float
    direct_net_floor_per_share: Optional[float]
    routed_net_floor_per_share: float
    route_savings_bps: float
    turned_sub_hurdle_into_positive: bool
    executable_net_floor_usd: float
    lockup_hours: float
    velocity_bps_per_hr: float
    live_eligible: bool
    block_reason: str = ""

    @property
    def leg_a_chosen_route(self) -> str:
        return (
            "SYNTH_SPLIT_SELL_OPP"
            if self.leg_a_route.recommended_route == "SYNTH_SPLIT_SELL"
            else self.leg_a_route.recommended_route
        )

    @property
    def leg_b_chosen_route(self) -> str:
        return (
            "SYNTH_SPLIT_SELL_OPP"
            if self.leg_b_route.recommended_route == "SYNTH_SPLIT_SELL"
            else self.leg_b_route.recommended_route
        )


def upgrade_two_leg_box_with_synth_routing(
    *,
    box_id: str,
    leg_a_market_id: str,
    leg_a_side: str,
    leg_a_target_book: V8NormalizedBook,
    leg_a_opp_book: V8NormalizedBook,
    leg_a_fee: FeeScheduleSpec,
    leg_b_market_id: str,
    leg_b_side: str,
    leg_b_target_book: V8NormalizedBook,
    leg_b_opp_book: V8NormalizedBook,
    leg_b_fee: FeeScheduleSpec,
    shares: float = 10.0,
    guaranteed_floor_payout_per_share: float = 1.0,
    corridor_payout_per_share: float = 2.0,
    min_net_edge_per_share: float = 0.004,
    lockup_hours: float = 0.25,
    reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD,
    existing_event_exposure_usd: float = 0.0,
    uma_statuses: Sequence[str] = (),
    same_correlated_event: bool = False,
    leg_a_pre_split_held: bool = True,
    leg_b_pre_split_held: bool = True,
    leg_a_ctf_v1_split_eligible: bool = True,
    leg_b_ctf_v1_split_eligible: bool = True,
    min_unsplit_opp_depth_mult: float = 1.0,
    max_box_unit_cost: Optional[float] = None,
) -> UpgradedBoxRoutePlan:
    """
    Evaluates all 4 `(DIRECT_ASK | SYNTH_SPLIT_SELL)^2` execution paths for a 2-leg structural
    box (`D1`, `CAL1`, `COND1`, `C1`, `SP1`, `SP3`) and checks whether synthetic split-sell routing
    lifts a sub-hurdle box above `min_net_edge_per_share` while respecting `15%` (`D-007` same-event)
    or `25%` (cross-event opposing box) reconciled-NAV sizing.
    """
    ok_s, rsn_s = check_v8_market_safety_guard(
        market_ids=(leg_a_market_id, leg_b_market_id),
        uma_statuses=uma_statuses,
    )
    cap_usd = compute_v8_reconciled_concentration_cap_usd(
        reconciled_nav_usd,
        is_two_leg_opposing_box=(not bool(same_correlated_event)),
        existing_event_exposure_usd=existing_event_exposure_usd,
    )
    q = float(math.floor(max(0.0, float(shares)) + 1e-9))

    qa = evaluate_binary_synth_acquisition_route(
        market_id=leg_a_market_id,
        target_side=leg_a_side,
        target_book=leg_a_target_book,
        opp_book=leg_a_opp_book,
        fee_spec=leg_a_fee,
        shares=q,
        pre_split_held=bool(leg_a_pre_split_held),
        ctf_v1_split_eligible=bool(leg_a_ctf_v1_split_eligible),
        min_opp_bid_depth_mult=(1.0 if leg_a_pre_split_held else max(1.0, float(min_unsplit_opp_depth_mult))),
    )
    qb = evaluate_binary_synth_acquisition_route(
        market_id=leg_b_market_id,
        target_side=leg_b_side,
        target_book=leg_b_target_book,
        opp_book=leg_b_opp_book,
        fee_spec=leg_b_fee,
        shares=q,
        pre_split_held=bool(leg_b_pre_split_held),
        ctf_v1_split_eligible=bool(leg_b_ctf_v1_split_eligible),
        min_opp_bid_depth_mult=(1.0 if leg_b_pre_split_held else max(1.0, float(min_unsplit_opp_depth_mult))),
    )

    if not ok_s or qa.recommended_route == "UNFILLABLE" or qb.recommended_route == "UNFILLABLE":
        return UpgradedBoxRoutePlan(
            box_id=box_id,
            shares=q,
            leg_a_route=qa,
            leg_b_route=qb,
            direct_box_unit_cost=None,
            routed_box_unit_cost=9.99,
            guaranteed_floor_payout_per_share=guaranteed_floor_payout_per_share,
            corridor_payout_per_share=corridor_payout_per_share,
            direct_net_floor_per_share=None,
            routed_net_floor_per_share=-8.99,
            route_savings_bps=0.0,
            turned_sub_hurdle_into_positive=False,
            executable_net_floor_usd=0.0,
            lockup_hours=max(0.01, float(lockup_hours)),
            velocity_bps_per_hr=0.0,
            live_eligible=False,
            block_reason=(rsn_s if not ok_s else "UNFILLABLE_L2_DEPTH"),
        )

    dir_box = (
        round(qa.direct_unit_cost + qb.direct_unit_cost, 6)
        if (qa.direct_unit_cost is not None and qb.direct_unit_cost is not None)
        else None
    )
    routed_box = round(qa.effective_unit_cost + qb.effective_unit_cost, 6)
    floor_ps = float(guaranteed_floor_payout_per_share)
    dir_net = round(floor_ps - dir_box, 6) if dir_box is not None else None
    routed_net = round(floor_ps - routed_box, 6)
    sav_bps = round(((dir_box - routed_box) * 10_000.0) if dir_box is not None else 0.0, 2)
    flipped = bool(
        routed_net >= min_net_edge_per_share - 1e-9
        and (dir_net is None or dir_net < min_net_edge_per_share - 1e-9)
    )

    tot_cost_usd = routed_box * q
    block_r = ""
    if max_box_unit_cost is not None and math.isfinite(float(max_box_unit_cost)) and routed_box > float(max_box_unit_cost) + 1e-9:
        block_r = f"EXCEEDS_MAX_BOX_UNIT_COST:{routed_box:.6f}>{float(max_box_unit_cost):.6f}"
    elif routed_net < min_net_edge_per_share - 1e-9:
        block_r = f"BELOW_MIN_NET_EDGE:{routed_net:.5f}<{min_net_edge_per_share:.5f}"
    elif tot_cost_usd > cap_usd + 1e-6:
        _cap_lbl = "EXCEEDS_15PCT_RECONCILED_NAV_EVENT_CAP" if same_correlated_event else "EXCEEDS_25PCT_RECONCILED_NAV_BOX_CAP"
        block_r = f"{_cap_lbl}:{tot_cost_usd:.2f}>{cap_usd:.2f}"

    eff_h = max(0.008, float(lockup_hours))
    vel_bps_hr = round(((routed_net / max(0.05, routed_box)) * 10_000.0) / eff_h, 2) if routed_net > 0 else 0.0
    return UpgradedBoxRoutePlan(
        box_id=box_id,
        shares=q,
        leg_a_route=qa,
        leg_b_route=qb,
        direct_box_unit_cost=dir_box,
        routed_box_unit_cost=routed_box,
        guaranteed_floor_payout_per_share=floor_ps,
        corridor_payout_per_share=float(corridor_payout_per_share),
        direct_net_floor_per_share=dir_net,
        routed_net_floor_per_share=routed_net,
        route_savings_bps=sav_bps,
        turned_sub_hurdle_into_positive=flipped,
        executable_net_floor_usd=round(routed_net * q, 6),
        lockup_hours=eff_h,
        velocity_bps_per_hr=vel_bps_hr,
        live_eligible=(block_r == ""),
        block_reason=block_r,
    )


@dataclass(frozen=True)
class NegRiskConvertSynthQuote:
    event_id: str
    target_market_id: str
    target_label: str
    n_outcomes: int
    clob_buy_legs_count: int
    shares: float
    direct_yes_unit_cost: Optional[float]
    synth_convert_yes_unit_cost: float
    savings_per_share: float
    savings_bps: float
    instant_roundtrip_bid_px: Optional[float]
    instant_roundtrip_net_arb_per_share: float
    d007_live_eligible_at_nav: bool
    block_reason: str = ""


def evaluate_closed_negrisk_convert_acquisition(
    *,
    event_id: str,
    outcomes: Sequence[V8NegRiskOutcomeInput],
    event_neg_risk: bool = True,
    event_neg_risk_augmented: bool = False,
    expected_market_count: Optional[int] = None,
    skipped_unresolved_sibling_count: int = 0,
    shares: float = 10.0,
    negrisk_fee_bips: int = 0,
    reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD,
    certified_multileg_3plus_live_enabled: bool = False,
) -> List[NegRiskConvertSynthQuote]:
    """
    Evaluates acquiring `YES_i` across a verified closed non-augmented `NegRisk` slate by buying
    the `N - 1` complementary `NO_j` (`j != i`) legs and calling `NegRiskAdapterV2.convertPositions`:
      `m = N - 1` `NO` shares -> `(N - 2)*(1 - c)` `pUSD` cash + `(1 - c)` `YES_i` shares!
    When `N == 3` (e.g., 3-way sports `Home/Draw/Away` or 3-bracket Fed decision), `clob_buy_legs_count == 2`,
    which is 100% `D-007` live-eligible below `$500` reconciled NAV! For `N >= 4` (`>= 3` CLOB legs),
    tags `D007_MULTILEG_3PLUS_QUARANTINED_BELOW_500_NAV` unless `reconciled_nav_usd >= 500` and certified.
    """
    ok_nr, _ = verify_closed_intact_negrisk_slate(
        outcomes,
        event_neg_risk=event_neg_risk,
        event_neg_risk_augmented=event_neg_risk_augmented,
        expected_market_count=expected_market_count,
        skipped_unresolved_sibling_count=skipped_unresolved_sibling_count,
    )
    if not ok_nr:
        return []

    q_out = float(math.floor(max(DEFAULT_MIN_ORDER_SHARES, float(shares)) + 1e-9))
    c_fee = max(0.0, min(0.10, float(negrisk_fee_bips or 0) / 10_000.0))
    one_minus_c = 1.0 - c_fee
    if one_minus_c <= 0.50:
        return []
    q_no_in = q_out / one_minus_c

    no_walks: List[Optional[Tuple[float, float, float, float]]] = [
        walk_l2_buy_cost_for_net_shares(o.no_book, q_no_in, o.fee_spec) for o in outcomes
    ]

    n = len(outcomes)
    clob_legs = n - 1
    d007_ok = bool(
        clob_legs <= 2
        or (float(reconciled_nav_usd) >= DEFAULT_D007_MULTILEG_NAV_FLOOR_USD and certified_multileg_3plus_live_enabled)
    )
    d007_reason = "" if d007_ok else "D007_MULTILEG_3PLUS_QUARANTINED_BELOW_500_NAV"

    results: List[NegRiskConvertSynthQuote] = []
    for idx, out in enumerate(outcomes):
        # Target `idx`'s own `no_book` (`j == idx`) is NEVER bought; only check complementary `j != idx`!
        if any(no_walks[j] is None for j in range(n) if j != idx):
            continue
        comp_no_usd = sum(no_walks[j][0] for j in range(n) if j != idx and no_walks[j] is not None)
        cash_returned_usd = float(n - 2) * q_out
        synth_tot_usd = comp_no_usd - cash_returned_usd
        if synth_tot_usd <= 0.0:
            # Even better than cheap acquisition: freeroll / pure cash arbitrage!
            synth_unit = round(synth_tot_usd / q_out, 6)
        else:
            synth_unit = round(synth_tot_usd / q_out, 6)

        dir_y_walk = walk_l2_buy_cost_for_net_shares(out.yes_book, q_out, out.fee_spec)
        dir_unit = round(dir_y_walk[0] / q_out, 6) if dir_y_walk is not None else None

        sell_y_walk = walk_l2_sell_proceeds_for_shares(out.yes_book, q_out, out.fee_spec)
        rt_bid_px = out.yes_book.best_bid
        rt_net_ps = round((sell_y_walk[0] / q_out) - synth_unit, 6) if sell_y_walk is not None else -9.99

        if dir_unit is None or synth_unit < dir_unit - 1e-6 or rt_net_ps > 0.0:
            sav = round((dir_unit - synth_unit) if dir_unit is not None else 0.0, 6)
            results.append(
                NegRiskConvertSynthQuote(
                    event_id=str(event_id),
                    target_market_id=out.market_id,
                    target_label=out.label,
                    n_outcomes=n,
                    clob_buy_legs_count=clob_legs,
                    shares=q_out,
                    direct_yes_unit_cost=dir_unit,
                    synth_convert_yes_unit_cost=synth_unit,
                    savings_per_share=sav,
                    savings_bps=round(sav * 10_000.0, 2),
                    instant_roundtrip_bid_px=rt_bid_px,
                    instant_roundtrip_net_arb_per_share=rt_net_ps,
                    d007_live_eligible_at_nav=d007_ok,
                    block_reason=d007_reason,
                )
            )
    results.sort(key=lambda r: (r.instant_roundtrip_net_arb_per_share, r.savings_per_share), reverse=True)
    return results


# ============================================================================
# Engine 2 (`LP_REWARD_ARB`): Polymarket Liquidity Rewards + Holding + Rebates
# ============================================================================


@dataclass(frozen=True)
class LPRewardEvaluation:
    market_id: str
    condition_id: str
    mode: str  # "LP_2B_POST_CLINCH_TAIL_LOCK" | "LP_2A_COVER_FLOOR_COMPLETE_SET" | "LP_2A_UNHEDGED_MIDBOOK_SHADOW"
    opportunity_class: str  # OpportunityClass value
    live_riskless_eligible: bool
    daily_pool_usd: float
    rewards_min_size: float
    rewards_max_spread_cents: float
    midpoint: float
    spread: float
    competing_pool_q_upper_bound: float
    our_quote_shares: float
    capital_required_usd: float
    our_q_min_score: float
    conservative_lp_reward_usd_per_day: float
    holding_reward_usd_per_day: float
    total_yield_usd_per_day: float
    yield_per_dollar_day: float
    velocity_bps_per_hr: float
    worst_case_single_fill_pnl_per_share: float
    both_fill_pnl_per_share: float
    scaled_daily_usd_at_49_nav: float
    scaled_daily_usd_at_150_nav: float
    scaled_daily_usd_at_264_live_nav: float
    scaled_daily_usd_at_500_nav: float
    policy_note: str = ""
    recommended_bid_px: float = 0.0
    recommended_ask_px: float = 0.0
    recommended_ask_no_px: float = 0.0
    fee_rate_bps: float = 0.0
    volume_24hr: float = 0.0
    composite_rank_score: float = 0.0
    recommended_bid_no_px: float = 0.0
    alpha_q_factor: float = 0.0
    k_eff: float = 0.0
    fortress_armor_ratio: float = 0.0
    dynamic_p_fill_scratch: float = 0.08
    market_liquidity_usd: Optional[float] = None
    market_age_hours: Optional[float] = None


def _safe_finite_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        f = float(val)
    except (TypeError, ValueError):
        return float(default)
    return f if math.isfinite(f) else float(default)


def compute_lp2a_fortress_armor_ratio(
    min_bid_wall_3c_shares: Optional[float],
    volume_24hr: float,
) -> float:
    """
    v12.3 Fortress Volume-Armor Ratio:
      `min(yes_bid_wall_3c, no_bid_wall_3c) / max($100, volume_24hr)`, bounded to `[0.0, 100.0]`.
      - `>= 2.0`: ultra-calm Fortress (`$4-$500/d` vol backed by `500+` sh walls -> days of volume to breach 3c wall)
      - `0.50..2.0`: calm Fortress (`$200-$1,000/d` vol backed by `300-1,500` sh walls)
      - `< 0.25`: high-turnover headline (`$25k-$100k/d` vol churning the 3c wall multiple times per day)
    """
    w_sh = max(0.0, _safe_finite_float(min_bid_wall_3c_shares, 0.0))
    if w_sh <= 0.0:
        return 0.0
    vol_u = max(0.0, _safe_finite_float(volume_24hr, 0.0))
    return round(min(100.0, w_sh / max(100.0, vol_u)), 6)


def compute_lp2a_fortress_armor_multiplier(
    min_bid_wall_3c_shares: Optional[float],
    volume_24hr: float,
    *,
    market_liquidity_usd: Optional[float] = None,
    market_age_hours: Optional[float] = None,
) -> float:
    """
    v12.3 Bounded Fortress Volume-Armor ranking multiplier (`[0.30, 1.30]`):
      - Returns `1.0` when `min_bid_wall_3c_shares is None` (strictly preserves legacy callers).
      - Lifts ultra-calm Fortress pools (`ratio > 0.50`) smoothly up to `1.30x`.
      - Demotes high-turnover headline pools (`ratio < 0.50`) smoothly down to `0.55x`, while preserving
        a `0.72x` mega-wall floor when `min_bid_wall_3c_shares >= 5,000` so massive-wall high-pool markets
        are ranked honestly behind calmer pools without ever being blindly banned.
      - Applies additional bounded dampening when thin total liquidity (`< $1,500`) or freshly-minted
        market age (`< 48h`) signals unseasoned binary-release cliff exposure (e.g., `mkt=7212482`).
    """
    if min_bid_wall_3c_shares is None:
        return 1.0
    w_sh = max(0.0, _safe_finite_float(min_bid_wall_3c_shares, 0.0))
    vol_u = max(0.0, _safe_finite_float(volume_24hr, 0.0))
    ratio = compute_lp2a_fortress_armor_ratio(w_sh, vol_u)
    if ratio >= 0.50:
        mult = 1.0 + min(0.30, 0.10 * math.log1p((ratio - 0.50) * 1.5))
    else:
        mult = 0.55 + 0.45 * math.sqrt(max(0.0, ratio) / 0.50)
        if w_sh >= 5000.0:
            mult = max(0.72, mult)
    if market_liquidity_usd is not None:
        liq_f = _safe_finite_float(market_liquidity_usd, -1.0)
        if 0.0 < liq_f < 1500.0:
            mult *= max(0.55, 0.55 + 0.45 * (liq_f / 1500.0))
    if market_age_hours is not None:
        age_f = _safe_finite_float(market_age_hours, -1.0)
        if 0.0 <= age_f < 48.0:
            mult *= max(0.60, 0.60 + 0.40 * (age_f / 48.0))
    return round(max(0.30, min(1.30, mult)), 6)


def passes_lp2a_fortress_calm_hard_gate(
    min_bid_wall_3c_shares: Optional[float],
    volume_24hr: Optional[float] = None,
    *,
    market_liquidity_usd: Optional[float] = None,
    market_age_hours: Optional[float] = None,
    tte_hours: Optional[float] = None,
    strict_calm_mode: bool = True,
    max_volume_24hr_usd: float = 25000.0,
    min_armor_ratio_high_vol: float = 0.15,
    min_armor_volume_usd: float = 2500.0,
    min_liquidity_hard_usd: float = 1000.0,
    min_liquidity_low_armor_usd: float = 2000.0,
    min_age_hours: float = 48.0,
    mega_wall_shares: float = 8000.0,
    seasoned_wall_shares: float = 5000.0,
    for_entry: bool = False,
    daily_pool_usd: Optional[float] = None,
    fee_rate: Optional[float] = None,
) -> Tuple[bool, str]:
    """
    v12.5 Hard Fortress Calm-Pool Entry/Carry/Supervision Veto (`strict_calm_mode=True`),
    extended in v12.9.1 with a surgical high-fee active low-pool guard (`fee_rate >= 4%`,
    `vol24 >= $1,000/d`, `daily_pool < $100/d` blocked on entry, replaying `mkt=1447965` -$1.37
    & `mkt=4370533` -$1.94) while preserving all `0%`/`1%`-fee Fortresses and ultra-calm or mega pools:
        1. Unseasoned fresh markets (`age < 48h`) blocked unless backed by `wall >= 1,500` sh
           AND `liquidity >= $5,000` (e.g. `mkt=7212482` release cliff blocked).
        2. Thin total liquidity (`< $1,000` unconditionally, or `< $2,000` with `armor < 0.50`,
           or `< $3,000` with `tte < 120h`) blocked unless `wall >= 5,000` sh.
        3. High-turnover headline churn (`volume_24hr > $25,000/day`, e.g. `mkt=4418549` Riemann
           `$103.5k/d`) blocked unless backed by a `>= 8,000` sh mega-wall.
        4. Low Fortress armor (`volume_24hr >= $2,500/day` AND `armor < 0.15`, e.g. `$13k/d`
           churning a `997` sh wall 13x/day) blocked unless `>= 8,000` sh mega-wall.
      When all optional telemetry fields are `None` (legacy callers / synthetic unit tests),
      returns `(True, "OK")`.
    """
    if not strict_calm_mode:
        return True, "OK"

    has_wall = (
        min_bid_wall_3c_shares is not None
        and not isinstance(min_bid_wall_3c_shares, bool)
        and math.isfinite(_safe_finite_float(min_bid_wall_3c_shares, float("nan")))
    )
    w_sh = max(0.0, _safe_finite_float(min_bid_wall_3c_shares, 0.0)) if has_wall else None
    has_vol = (
        volume_24hr is not None
        and not isinstance(volume_24hr, bool)
        and math.isfinite(_safe_finite_float(volume_24hr, float("nan")))
    )
    vol_u = max(0.0, _safe_finite_float(volume_24hr, 0.0)) if has_vol else None
    liq_f = (
        _safe_finite_float(market_liquidity_usd, -1.0)
        if (market_liquidity_usd is not None and not isinstance(market_liquidity_usd, bool))
        else -1.0
    )
    age_f = (
        _safe_finite_float(market_age_hours, -1.0)
        if (market_age_hours is not None and not isinstance(market_age_hours, bool))
        else -1.0
    )
    tte_f = (
        _safe_finite_float(tte_hours, -1.0)
        if (tte_hours is not None and not isinstance(tte_hours, bool))
        else -1.0
    )
    is_mega_wall = bool(w_sh is not None and w_sh >= float(mega_wall_shares) - 1e-6)
    is_seasoned_wall = bool(w_sh is not None and w_sh >= float(seasoned_wall_shares) - 1e-6)
    armor_opt = (
        compute_lp2a_fortress_armor_ratio(w_sh, vol_u if vol_u is not None else 0.0)
        if w_sh is not None
        else None
    )

    # 1. Fresh unseasoned market (< 48h) — allow only deep-liquid (>= $5k) & >= 1,500sh wall
    if 0.0 <= age_f < float(min_age_hours):
        _fresh_deep_ok = bool(
            w_sh is not None and w_sh >= 1500.0 - 1e-6 and (liq_f < 0.0 or liq_f >= 5000.0 - 1e-6)
        )
        if not _fresh_deep_ok:
            return False, f"LP2A_FORTRESS_FRESH_MARKET_LT_{int(min_age_hours)}H"

    # 2. Thin total market liquidity (v12.6 config-driven hard floor; defaults to $1,000 for legacy callers)
    _eff_liq_hard = max(500.0, float(min_liquidity_hard_usd))
    _eff_liq_low_armor = max(float(min_liquidity_low_armor_usd), _eff_liq_hard)
    _eff_liq_short_tte = max(3000.0, _eff_liq_hard)
    if 0.0 < liq_f < _eff_liq_hard and not is_seasoned_wall:
        return False, f"LP2A_FORTRESS_THIN_LIQ_LT_{int(_eff_liq_hard)}"
    if (
        0.0 < liq_f < _eff_liq_low_armor
        and not is_seasoned_wall
        and (armor_opt is None or armor_opt < 0.50 - 1e-9)
    ):
        return False, f"LP2A_FORTRESS_THIN_LIQ_LOW_ARMOR_LT_{int(_eff_liq_low_armor)}"
    if 0.0 <= tte_f < 120.0 and 0.0 < liq_f < _eff_liq_short_tte and not is_seasoned_wall:
        return False, "LP2A_FORTRESS_SHORT_TTE_THIN_LIQ"
    if bool(for_entry) and 0.0 <= tte_f < 48.0 and vol_u is not None and vol_u >= float(min_armor_volume_usd) - 1e-6:
        return False, f"LP2A_FORTRESS_SHORT_TTE_ACTIVE_CLIFF:{tte_f:.1f}h:{vol_u:.0f}"

    # 3. High-turnover headline churn (> $25k/day) unless backed by >= 8,000sh mega-wall
    if vol_u is not None and vol_u > float(max_volume_24hr_usd) + 1e-6 and not is_mega_wall:
        return False, f"LP2A_FORTRESS_HIGH_VOL_GT_{int(max_volume_24hr_usd)}"

    # 4. Low Fortress volume-armor ratio (< 0.15 exit / < 0.22 entry Schmitt hysteresis on vol >= $2,500/day)
    #    plus v12.9 active-book low-pool gap-trap guard (blocks active non-Fortress vol>=$2.5k / armor<0.50
    #    markets with tiny <$50/d reward pools such as geopolitical leader-exit brackets where gap risk >> reward).
    eff_min_armor = (
        max(float(min_armor_ratio_high_vol), 0.22)
        if bool(for_entry)
        else float(min_armor_ratio_high_vol)
    )
    if (
        armor_opt is not None
        and vol_u is not None
        and vol_u >= float(min_armor_volume_usd) - 1e-6
        and armor_opt < eff_min_armor - 1e-9
        and not is_mega_wall
    ):
        return False, f"LP2A_FORTRESS_LOW_ARMOR_RATIO:{armor_opt:.4f}"
    if (
        bool(for_entry)
        and daily_pool_usd is not None
        and not isinstance(daily_pool_usd, bool)
        and vol_u is not None
        and vol_u >= float(min_armor_volume_usd) - 1e-6
        and (armor_opt is None or armor_opt < 0.50 - 1e-9)
        and not is_mega_wall
    ):
        _dp_f = _safe_finite_float(daily_pool_usd, -1.0)
        if 0.0 < _dp_f < 50.0 - 1e-6:
            return False, f"LP2A_FORTRESS_ACTIVE_BOOK_LOW_POOL_GAP_TRAP:{_dp_f:.1f}"
    # 5. v12.9.2 High-Fee (>=4%, e.g. 5% sports/business/crypto) Active-Churn Guard:
    #    Empirical official Polymarket per-market attribution (Nov 25-27):
    #      - 0%/1%-fee pools: ~$0.05/scratch -> net-positive even at $7.4k/d vol (Lindsay Clancy +$0.49 NET).
    #      - 5%-fee ultra-calm (<$1k/d vol): 0 scratches (Tesla Cybercab $105/d +$1.49 NET, NVIDIA $201/d +$0.87 NET).
    #      - 5%-fee active-churn (>=$1.2k/d vol): $0.46-$1.94/scratch (5% taker fee alone ~$0.25/fill) bleeds net-negative
    #        EVEN on $400/d mega-wall pools (Anthropic Q4 rev $2.1k-$15.6k/d: $0.95 rew vs -$1.92 scr = -$0.97 NET;
    #        Giants -$1.37; Mbappe -$1.94).
    #    Schmitt hysteresis: entry blocks vol24 >= $1,200/d (or >= $1,000/d on <$100/d non-mega pools);
    #    supervision evacuates active slots at $0.00 loss if vol24 >= $1,800/d.
    if fee_rate is not None and not isinstance(fee_rate, bool) and vol_u is not None:
        _fr_gate = _safe_finite_float(fee_rate, 0.0)
        if _fr_gate >= 0.04 - 1e-9:
            _hf_max_vol = 1200.0 if bool(for_entry) else 1800.0
            if vol_u >= _hf_max_vol - 1e-6:
                return False, f"LP2A_FORTRESS_HIGH_FEE_ACTIVE_CHURN:{_fr_gate:.4f}:{vol_u:.0f}"
            _dp_hf = (
                _safe_finite_float(daily_pool_usd, -1.0)
                if (daily_pool_usd is not None and not isinstance(daily_pool_usd, bool))
                else -1.0
            )
            if bool(for_entry) and not is_mega_wall and vol_u >= 1000.0 - 1e-6 and (0.0 < _dp_hf < 100.0 - 1e-6):
                return False, f"LP2A_FORTRESS_HIGH_FEE_ACTIVE_LOW_POOL:{_fr_gate:.4f}:{_dp_hf:.1f}"

    return True, "OK"


def evaluate_lp2a_inventory_bleed_shield(
    yes_book: Optional[V8NormalizedBook],
    no_book: Optional[V8NormalizedBook],
    *,
    bid_yes_px: float,
    bid_no_px: float,
    shares: float,
    fee_spec: FeeScheduleSpec,
    neg_risk: bool = False,
    volume_24hr: Optional[float] = None,
    volume_1wk: Optional[float] = None,
    market_liquidity_usd: Optional[float] = None,
    one_hour_price_change: Optional[float] = None,
    one_day_price_change: Optional[float] = None,
    one_week_price_change: Optional[float] = None,
    rolling_1h_mid_range: Optional[float] = None,
    is_l1_join: bool = False,
    block_negrisk_markets: bool = False,
    block_fee5_negrisk: bool = True,
    max_fee5_vol_eff_usd: float = 600.0,
    min_ahead_shares: float = 100.0,
    min_shield_days: float = 0.15,
    max_4x_sweep_drop: float = 0.035,
    max_1h_price_change: float = 0.015,
    max_1d_price_change: float = 0.030,
    max_1w_price_change: float = 0.080,
    max_rolling_1h_range: float = 0.025,
    negrisk_min_liquidity_usd: float = 5000.0,
    negrisk_max_1w_price_change: float = 0.050,
    for_entry: bool = True,
) -> Tuple[bool, str, Dict[str, float]]:
    """
    Canonical `LP_2A` Inventory-Bleed Structural Shield (v14.1):
      Eliminates the 4 empirically proven root causes of LP rewards inventory bleed:
        1. Fee x NegRisk toxicity (`5%`-fee NegRisk = 59.5% of post-Nov-25 live bleed; NegRisk = 81% of
           shadow bleed due to atomic cross-outcome `NegRiskAdapter` sweeps).
        2. Active trend/news repricing (`|d1h|`, `|d1d|`, `|d1w|`, live rolling 1h mid range, and effective
           turnover `max(vol_24hr, vol_1wk / 7)` catching hidden weekly churn).
        3. Unshielded front-of-book exposure (`ahead_shares` strictly above our bid & `shield_days`
           = `ahead_usd / max($100, vol_eff)` — NOT total `wall_3c` which includes bids behind us).
        4. Post-sweep air-pocket cliffs (`4 * shares` strict-below-bid L2 walk drop <= `max_4x_sweep_drop`).
    """
    metrics: Dict[str, float] = {
        "y_ahead_sh": 0.0,
        "n_ahead_sh": 0.0,
        "min_ahead_sh": 0.0,
        "min_ahead_usd": 0.0,
        "vol_eff_usd": 0.0,
        "shield_days": 0.0,
        "max_sweep_4x_drop": 1.0,
    }
    if yes_book is None or no_book is None:
        return False, "LP2A_BLEED_SHIELD_NO_BOOK", metrics

    q_f = max(5.0, _safe_finite_float(shares, 20.0))
    by_f = _safe_finite_float(bid_yes_px, 0.0)
    bn_f = _safe_finite_float(bid_no_px, 0.0)
    if not (0.01 <= by_f <= 0.99 and 0.01 <= bn_f <= 0.99):
        return False, "LP2A_BLEED_SHIELD_INVALID_BIDS", metrics

    fr = max(0.0, _safe_finite_float(getattr(fee_spec, "rate", 0.0), 0.0)) if getattr(fee_spec, "fees_enabled", False) else 0.0
    v24 = max(0.0, _safe_finite_float(volume_24hr, 0.0)) if volume_24hr is not None else 0.0
    v1w = max(0.0, _safe_finite_float(volume_1wk, 0.0)) if volume_1wk is not None else 0.0
    vol_eff = max(v24, v1w / 7.0)
    metrics["vol_eff_usd"] = round(vol_eff, 2)

    # 1. Fee x NegRisk Structural Toxicity Gate
    if bool(neg_risk):
        if bool(block_negrisk_markets):
            return False, "LP2A_BLEED_SHIELD_NEGRISK_BLOCKED", metrics
        if bool(block_fee5_negrisk) and fr >= 0.04 - 1e-9:
            return False, f"LP2A_BLEED_SHIELD_FEE5_NEGRISK:{fr:.4f}", metrics
        if market_liquidity_usd is not None:
            liq_f = _safe_finite_float(market_liquidity_usd, -1.0)
            if 0.0 <= liq_f < float(negrisk_min_liquidity_usd) - 1e-6:
                return False, f"LP2A_BLEED_SHIELD_NEGRISK_THIN_LIQ:{liq_f:.0f}", metrics
    if fr >= 0.04 - 1e-9 and (volume_24hr is not None or volume_1wk is not None):
        _eff_fee5_cap = float(max_fee5_vol_eff_usd) * (1.0 if bool(for_entry) else 1.5)
        if vol_eff > _eff_fee5_cap + 1e-6:
            return False, f"LP2A_BLEED_SHIELD_FEE5_ACTIVE:{fr:.4f}:{vol_eff:.0f}", metrics

    # 2. Realized Price-Stability Gate (blocks trending / news-repricing regimes)
    _hyst = 1.0 if bool(for_entry) else 1.35
    if one_hour_price_change is not None and not isinstance(one_hour_price_change, bool):
        d1h = abs(_safe_finite_float(one_hour_price_change, 0.0))
        if d1h >= float(max_1h_price_change) * _hyst - 1e-9:
            return False, f"LP2A_BLEED_SHIELD_UNSTABLE_1H:{d1h:.4f}", metrics
    if one_day_price_change is not None and not isinstance(one_day_price_change, bool):
        d1d = abs(_safe_finite_float(one_day_price_change, 0.0))
        if d1d >= float(max_1d_price_change) * _hyst - 1e-9:
            return False, f"LP2A_BLEED_SHIELD_UNSTABLE_1D:{d1d:.4f}", metrics
    if one_week_price_change is not None and not isinstance(one_week_price_change, bool):
        d1w = abs(_safe_finite_float(one_week_price_change, 0.0))
        _d1w_lim = min(float(max_1w_price_change), float(negrisk_max_1w_price_change)) if bool(neg_risk) else float(max_1w_price_change)
        if d1w >= _d1w_lim * _hyst - 1e-9:
            return False, f"LP2A_BLEED_SHIELD_UNSTABLE_1W:{d1w:.4f}", metrics
    if rolling_1h_mid_range is not None and not isinstance(rolling_1h_mid_range, bool):
        r1h = abs(_safe_finite_float(rolling_1h_mid_range, 0.0))
        if r1h >= float(max_rolling_1h_range) - 1e-9:
            return False, f"LP2A_BLEED_SHIELD_ROLLING_1H_DRIFT:{r1h:.4f}", metrics

    # 3. Strict Front-Shield Queue Depth Gate (external depth strictly ahead of our bid, or >= bid on L1-join)
    def _ahead_stats(bk: V8NormalizedBook, b_px: float) -> Tuple[float, float]:
        sh_tot = 0.0
        usd_tot = 0.0
        for lvl in (bk.bids or ()):
            px = float(lvl[0]) if isinstance(lvl, (tuple, list)) else float(lvl.price)
            sz = max(0.0, float(lvl[1]) if isinstance(lvl, (tuple, list)) else float(lvl.size))
            if (px >= b_px - 1e-6) if is_l1_join else (px > b_px + 1e-6):
                sh_tot += sz
                usd_tot += px * sz
        return sh_tot, usd_tot

    y_ah_sh, y_ah_usd = _ahead_stats(yes_book, by_f)
    n_ah_sh, n_ah_usd = _ahead_stats(no_book, bn_f)
    min_ah_sh = min(y_ah_sh, n_ah_sh)
    min_ah_usd = min(y_ah_usd, n_ah_usd)
    shield_days = min_ah_usd / max(100.0, vol_eff)
    metrics["y_ahead_sh"] = round(y_ah_sh, 2)
    metrics["n_ahead_sh"] = round(n_ah_sh, 2)
    metrics["min_ahead_sh"] = round(min_ah_sh, 2)
    metrics["min_ahead_usd"] = round(min_ah_usd, 2)
    metrics["shield_days"] = round(shield_days, 4)

    _nr_mult = 2.0 if bool(neg_risk) else 1.0
    _req_ah_sh = (
        max(300.0, float(min_ahead_shares) * _nr_mult, 4.0 * q_f)
        if is_l1_join
        else max(float(min_ahead_shares) * _nr_mult, 4.0 * q_f)
    )
    if not bool(for_entry):
        _req_ah_sh = max(50.0, 0.50 * _req_ah_sh, 2.0 * q_f)
    if min_ah_sh + 1e-6 < _req_ah_sh:
        return False, f"LP2A_BLEED_SHIELD_THIN_FRONT_QUEUE:{min_ah_sh:.1f}<{_req_ah_sh:.1f}", metrics

    _req_sh_days = float(min_shield_days) * _nr_mult * (1.0 if bool(for_entry) else 0.50)
    if (volume_24hr is not None or volume_1wk is not None) and min_ah_sh < 500.0 - 1e-6 and shield_days + 1e-9 < _req_sh_days:
        return False, f"LP2A_BLEED_SHIELD_LOW_SHIELD_DAYS:{shield_days:.3f}<{_req_sh_days:.3f}", metrics

    # 4. Post-Sweep Air-Pocket Immunity Gate (4x-clip L2 sweep strictly below our bid on BOTH sides)
    _walk_q = 4.0 * q_f
    _uy = walk_l2_sell_proceeds_for_shares(strip_l2_bids_above_price(yes_book, by_f, strict_below=True), _walk_q, fee_spec)
    _un = walk_l2_sell_proceeds_for_shares(strip_l2_bids_above_price(no_book, bn_f, strict_below=True), _walk_q, fee_spec)
    if _uy is None or _un is None:
        return False, "LP2A_BLEED_SHIELD_AIR_POCKET_4X_DEPTH", metrics
    drop_y = max(0.0, by_f - (_uy[0] / _walk_q))
    drop_n = max(0.0, bn_f - (_un[0] / _walk_q))
    max_swp = max(drop_y, drop_n)
    metrics["max_sweep_4x_drop"] = round(max_swp, 6)
    _eff_max_swp = float(max_4x_sweep_drop) * (0.80 if bool(neg_risk) else 1.0) * (1.0 if bool(for_entry) else 1.35)
    if max_swp > _eff_max_swp + 1e-9:
        return False, f"LP2A_BLEED_SHIELD_AIR_POCKET_SWEEP:{max_swp:.4f}>{_eff_max_swp:.4f}", metrics

    return True, "OK", metrics


_LP2A_MACRO_CATALYST_PATTERNS: Tuple[str, ...] = (
    r"\bfed\b",
    r"\bfomc\b",
    r"\bpowell\b",
    r"\brate cut\b",
    r"\brate hike\b",
    r"\binterest rate\b",
    r"\bcpi\b",
    r"\binflation\b",
    r"\bpce\b",
    r"\bppi\b",
    r"\bgdp\b",
    r"\bpayroll\b",
    r"\bnonfarm\b",
    r"\bunemployment\b",
    r"\bjobs report\b",
    r"\bjobless\b",
    r"\brecession\b",
    r"\btariff\b",
    r"\bbitcoin\b",
    r"\bbtc\b",
    r"\bethereum\b",
    r"\beth\b",
    r"\bsolana\b",
    r"\bcrypto\b",
    r"\bs&p\b",
    r"\bnasdaq\b",
    r"\btreasury\b",
    r"\byield\b",
    r"\beconom",
    r"\btrump\b",
    r"\bwhite house\b",
    r"\bcongress\b",
    r"\bsenate\b",
    r"\bshutdown\b",
)
_LP2A_MACRO_CATALYST_RE = re.compile("|".join(_LP2A_MACRO_CATALYST_PATTERNS), re.IGNORECASE)
# Scheduled US macro release centers in minutes-since-00:00 UTC (covers both EDT and EST):
#   12:30 / 13:30 UTC = 08:30 AM ET (CPI, NFP, PPI, GDP, Retail Sales, Jobless Claims)
#   14:00 / 15:00 UTC = 10:00 AM ET (ISM, JOLTS, Consumer Sentiment)
#   18:00 / 19:00 UTC = 02:00 PM ET (FOMC statement & press conference)
_LP2A_SCHEDULED_MACRO_CENTERS_MIN_UTC: Tuple[int, ...] = (
    12 * 60 + 30,
    13 * 60 + 30,
    14 * 60,
    15 * 60,
    18 * 60,
    19 * 60,
)


def evaluate_lp2a_catalyst_pull_window(
    question: str,
    slug: str = "",
    description: str = "",
    *,
    now_ts: float,
    end_ts: Optional[float] = None,
    game_start_ts: Optional[float] = None,
    one_hour_price_change: Optional[float] = None,
    one_day_price_change: Optional[float] = None,
    expiry_blackout_sec: float = 86400.0,
    pre_event_blackout_sec: float = 900.0,
    macro_half_window_min: int = 20,
    max_1h_vol_pull: float = 0.010,
    max_1d_vol_pull: float = 0.020,
) -> Tuple[bool, str]:
    """
    Canonical `PCL-063` Wide-Band (`v >= 5.0c`) `LP_2A` Scheduled Catalyst & Intraday-Vol Quote Puller.

    Returns `(should_pull, reason)`:
      1. `FINAL_24H_EXPIRY_BLACKOUT`: market expires within `expiry_blackout_sec` (`24h`) or past expiry.
      2. `PRE_EVENT_START_15M_BLACKOUT`: scheduled `game_start_ts` / event start within `pre_event_blackout_sec` (`15m`),
         or event already underway (`-4h <= start - now <= 15m`).
      3. `INTRADAY_VOL_SPIKE_PULL_*`: `|1h change| >= 1.0c` or `|1d change| >= 2.0c` so quotes pull BEFORE
         news-driven flow sweeps through the behind-L1 protective wall.
      4. `SCHEDULED_MACRO_BLACKOUT`: Mon-Fri `+/-20m` around 08:30/10:00/14:00 ET (both EDT & EST UTC offsets)
         on macro/economics/Fed/crypto/finance/US-policy sensitive markets.
    """
    now_f = _safe_finite_float(now_ts, 0.0)
    if end_ts is not None and not isinstance(end_ts, bool):
        end_f = _safe_finite_float(end_ts, 0.0)
        if end_f > 0.0:
            rem_end = end_f - now_f
            if rem_end <= float(expiry_blackout_sec):
                return True, f"FINAL_24H_EXPIRY_BLACKOUT:{rem_end/3600.0:.2f}h"

    if game_start_ts is not None and not isinstance(game_start_ts, bool):
        gs_f = _safe_finite_float(game_start_ts, 0.0)
        if gs_f > 0.0:
            rem_gs = gs_f - now_f
            if -14400.0 <= rem_gs <= float(pre_event_blackout_sec):
                return True, f"PRE_EVENT_START_15M_BLACKOUT:{rem_gs/60.0:.1f}m"

    if one_hour_price_change is not None and not isinstance(one_hour_price_change, bool):
        d1h = abs(_safe_finite_float(one_hour_price_change, 0.0))
        if d1h >= float(max_1h_vol_pull) - 1e-9:
            return True, f"INTRADAY_VOL_SPIKE_PULL_1H:{d1h:.4f}"

    if one_day_price_change is not None and not isinstance(one_day_price_change, bool):
        d1d = abs(_safe_finite_float(one_day_price_change, 0.0))
        if d1d >= float(max_1d_vol_pull) - 1e-9:
            return True, f"INTRADAY_VOL_SPIKE_PULL_1D:{d1d:.4f}"

    if now_f > 0.0:
        dt = datetime.fromtimestamp(now_f, tz=timezone.utc)
        if dt.weekday() < 5:
            blob = f"{question or ''} {slug or ''} {description or ''}"
            if _LP2A_MACRO_CATALYST_RE.search(blob):
                cur_min = dt.hour * 60 + dt.minute
                hw = max(1, int(macro_half_window_min))
                for ctr in _LP2A_SCHEDULED_MACRO_CENTERS_MIN_UTC:
                    if abs(cur_min - ctr) <= hw:
                        return True, f"SCHEDULED_MACRO_BLACKOUT:{ctr//60:02d}:{ctr%60:02d}UTC"

    return False, "OK"


def decide_lp2a_post_fill_inventory_action(
    *,
    fill_px: float,
    shares: float,
    best_bid: Optional[float],
    best_ask: Optional[float],
    tick_size: float = 0.01,
    fee_rate: float = 0.0,
    fee_exponent: float = 1.0,
    elapsed_sec: float = 0.0,
    max_scratch_ps: float = 0.025,
    max_scratch_usd: float = 1.00,
    prev_recovery_ask_px: float = 0.0,
    vacuum_spread_threshold: float = 0.040,
    vacuum_bid_drop_threshold: float = 0.035,
    tight_reprice_cut_drop: float = 0.020,
    calm_passive_wait_sec: float = 45.0,
    high_fee_passive_wait_sec: float = 180.0,
    vacuum_hold_be_sec: float = 180.0,
    vacuum_max_workout_sec: float = 900.0,
) -> Dict[str, Any]:
    """
    Canonical Spread-Gated Two-Regime Post-Fill Inventory Exit Machine (v14.1):
      Cleanly separates TEMPORARY POST-SWEEP LIQUIDITY VACUUMS (`best_bid` plunged while `best_ask`
      stayed near `fill_px` -> wide spread >= 4c) from CONFIRMED TIGHT-BOOK REPRICINGS (`best_bid`
      and `best_ask` moved down together -> spread <= 3.5c):
        1. `INSTANT_BE_OR_PROFIT_UNWIND`: live net bid after taker fee >= `fill_px` -> exit immediately.
        2. `VACUUM_PASSIVE_WORKOUT` (`allow_taker_unwind=False`): NEVER panic-dump into a post-sweep
           air pocket! Rest a `0%`-fee `postOnly` maker `SELL` inside the spread (continuing to earn
           `Q_two / 3` LP rewards) until competing LP bots refill and spread compresses, stepping
           monotonically toward live mid after `vacuum_hold_be_sec`.
        3. `CALM_TIGHT_PASSIVE_BOUNCE` (`allow_taker_unwind=False`): on calm `<= 1.5c` fills on a tight
           book, work a `0%`-fee `postOnly` maker `SELL` near `fill_px` for `45s` (`180s` on `>= 4%` fee)
           to recover at `$0` / `+1c` without paying spread + taker fee.
        4. `CONFIRMED_TIGHT_REPRICING_CUT` (`allow_taker_unwind=True`): when real two-sided liquidity is
           intact (`spread <= 3.5c`) and price genuinely repriced `>= 2.0c` (or bounce window elapsed),
           cut cleanly via bounded FOK/FAK before genuine trend drift compounds to `-15c..-35c`.
    """
    tk = max(0.001, _safe_finite_float(tick_size, 0.01))
    fp = max(tk, min(1.0 - tk, _safe_finite_float(fill_px, 0.50)))
    q = max(1.0, _safe_finite_float(shares, 20.0))
    fr = max(0.0, _safe_finite_float(fee_rate, 0.0))
    fe = max(0.5, _safe_finite_float(fee_exponent, 1.0))
    age = max(0.0, _safe_finite_float(elapsed_sec, 0.0))
    bb = _safe_finite_float(best_bid, -1.0) if best_bid is not None else -1.0
    ba = _safe_finite_float(best_ask, -1.0) if best_ask is not None else -1.0
    if not (0.0 < bb < 1.0):
        bb = -1.0
    if not (0.0 < ba < 1.0):
        ba = -1.0

    def _q_floor(px: float) -> float:
        return round(max(tk, min(1.0 - tk, math.floor((px + 1e-9) / tk) * tk)), 4)

    def _q_ceil(px: float) -> float:
        return round(max(tk, min(1.0 - tk, math.ceil((px - 1e-9) / tk) * tk)), 4)

    # 0. Missing bid -> never cross at $0; rest passive SELL below best_ask if ask exists
    if bb <= 0.0:
        target_ask = _q_floor(min(ba - tk, fp)) if ba > tk else _q_ceil(fp)
        return {
            "action": "VACUUM_PASSIVE_WORKOUT",
            "allow_taker_unwind": False,
            "is_vacuum": True,
            "reason": "MISSING_BID_VACUUM",
            "target_maker_ask_px": target_ask,
            "taker_min_px": 0.0,
            "spread_now": 1.0,
            "bid_drop": fp,
        }

    eff_ba = ba if (ba > bb + 1e-9) else min(1.0 - tk, round(bb + tk, 4))
    spread_now = round(max(0.0, eff_ba - bb), 6)
    mid_now = round(0.5 * (bb + eff_ba), 6)
    bid_drop = round(fp - bb, 6)
    ask_drop = round(fp - eff_ba, 6)
    fee_ps_at_bid = (fr * ((bb * (1.0 - bb)) ** fe)) if fr > 0.0 else 0.0
    net_bid_ps = round(bb - fee_ps_at_bid, 6)

    # 1. Instant breakeven or profitable unwind (net of exact taker fee!)
    if net_bid_ps >= fp - 1e-6:
        return {
            "action": "INSTANT_BE_OR_PROFIT_UNWIND",
            "allow_taker_unwind": True,
            "is_vacuum": False,
            "reason": "NET_BID_AT_OR_ABOVE_FILL",
            "target_maker_ask_px": 0.0,
            "taker_min_px": _q_floor(bb),
            "spread_now": spread_now,
            "bid_drop": bid_drop,
        }

    # 2. Post-Sweep Liquidity Vacuum Check:
    # Wide spread (>= 4c) OR bid plunged >= 3.5c while ask stayed within < 3c of fill_px!
    is_wide_vacuum = bool(
        spread_now >= float(vacuum_spread_threshold) - 1e-9
        or (bid_drop >= float(vacuum_bid_drop_threshold) - 1e-9 and ask_drop < 0.030 - 1e-9)
    )
    if is_wide_vacuum:
        # After max workout window, ONLY permit taker cut if spread re-compressed <= 4.5c AND drop <= 6c
        if (
            age >= float(vacuum_max_workout_sec)
            and spread_now <= 0.045 + 1e-9
            and bb >= max(0.05, fp - 0.060) - 1e-9
        ):
            return {
                "action": "CONFIRMED_TIGHT_REPRICING_CUT",
                "allow_taker_unwind": True,
                "is_vacuum": False,
                "reason": "VACUUM_RECOMPRESSED_TIMEOUT_CUT",
                "target_maker_ask_px": 0.0,
                "taker_min_px": _q_floor(max(tk, bb - tk)),
                "spread_now": spread_now,
                "bid_drop": bid_drop,
            }
        # Otherwise NEVER panic-dump into a wide air pocket: work a 0%-fee postOnly maker SELL inside spread
        comp_under = _q_floor(eff_ba - tk)
        if age < float(vacuum_hold_be_sec):
            raw_ask = min(comp_under, _q_ceil(fp))
            raw_ask = max(raw_ask, _q_floor(max(bb + tk, fp - 0.025)))
        elif age < float(vacuum_max_workout_sec):
            frac = min(1.0, (age - float(vacuum_hold_be_sec)) / max(60.0, float(vacuum_max_workout_sec) - float(vacuum_hold_be_sec)))
            anchor_p = fp * (1.0 - frac) + max(mid_now, bb + tk) * frac
            raw_ask = min(comp_under, _q_floor(anchor_p))
        else:
            raw_ask = _q_floor(bb + tk)
        target_ask = max(_q_ceil(bb + tk), min(_q_floor(1.0 - tk), raw_ask))
        if prev_recovery_ask_px > 0.0:
            target_ask = min(target_ask, round(prev_recovery_ask_px, 4))
            target_ask = max(_q_ceil(bb + tk), target_ask)
        return {
            "action": "VACUUM_PASSIVE_WORKOUT",
            "allow_taker_unwind": False,
            "is_vacuum": True,
            "reason": f"WIDE_VACUUM_SPREAD_{spread_now*100:.1f}C",
            "target_maker_ask_px": round(target_ask, 4),
            "taker_min_px": 0.0,
            "spread_now": spread_now,
            "bid_drop": bid_drop,
        }

    # 3. Intact Tight Book (`spread_now < 4c`):
    # Calm <= 1.5c fill -> 0%-fee passive bounce window (45s on 0-1% fee; 180s on >=4% fee)
    eff_wait = float(high_fee_passive_wait_sec) if fr >= 0.04 - 1e-9 else float(calm_passive_wait_sec)
    eff_cut_drop = max(0.015, min(float(max_scratch_ps), float(tight_reprice_cut_drop)))
    unreal_loss = max(0.0, (fp - net_bid_ps) * q)
    if (
        bid_drop < eff_cut_drop - 1e-9
        and unreal_loss < max(0.25, float(max_scratch_usd)) - 1e-6
        and age < eff_wait
    ):
        comp_under = _q_floor(eff_ba - tk) if eff_ba > bb + tk + 1e-9 else _q_ceil(bb + tk)
        target_ask = max(_q_ceil(bb + tk), min(comp_under, _q_ceil(fp)))
        if prev_recovery_ask_px > 0.0:
            target_ask = max(_q_ceil(bb + tk), min(target_ask, round(prev_recovery_ask_px, 4)))
        return {
            "action": "CALM_TIGHT_PASSIVE_BOUNCE",
            "allow_taker_unwind": False,
            "is_vacuum": False,
            "reason": f"TIGHT_BOUNCE_WINDOW_{age:.0f}S",
            "target_maker_ask_px": round(target_ask, 4),
            "taker_min_px": 0.0,
            "spread_now": spread_now,
            "bid_drop": bid_drop,
        }

    # 4. Confirmed Tight-Book Repricing or Bounce Window Elapsed -> Clean Bounded Taker Cut!
    return {
        "action": "CONFIRMED_TIGHT_REPRICING_CUT",
        "allow_taker_unwind": True,
        "is_vacuum": False,
        "reason": (
            f"TIGHT_REPRICE_DROP_{bid_drop*100:.1f}C"
            if bid_drop >= eff_cut_drop - 1e-9
            else f"TIGHT_BOUNCE_TIMEOUT_{age:.0f}S"
        ),
        "target_maker_ask_px": 0.0,
        "taker_min_px": _q_floor(max(tk, bb - tk)),
        "spread_now": spread_now,
        "bid_drop": bid_drop,
    }


def compute_lp2a_dynamic_p_fill_scratch(
    *,
    min_bid_wall_3c_shares: Optional[float],
    volume_24hr: float,
    base_p_fill_scratch: float = 0.08,
    is_short_tte_weather: bool = False,
    tte_hours: Optional[float] = None,
    market_liquidity_usd: Optional[float] = None,
    market_age_hours: Optional[float] = None,
) -> float:
    """
    v12.3 Dynamic Turnover- & Armor-Scaled Scratch Fill Hazard (`dynamic_p_fill_scratch`, bounded `[0.02, 0.45]`):
      - Dead-calm Fortress (`$4-$500/d` vol + `500+` sh walls -> `ratio >= 2.0`): drops to `0.02 - 0.04`.
      - Balanced Fortress (`ratio ~ 0.50`): near `base_p_fill_scratch` (`0.08`).
      - High-turnover headline (`$25k-$100k/d` vol -> `ratio ~ 0.08-0.12`): rises to `~0.15 - 0.18`
        (softened modestly by up to `12%` when `wall >= 5,000` shares so massive-wall high-pool books
        aren't over-penalized).
      - Thin high-vol / short-TTE (`< 96h`) / thin-liquidity (`< $1,500`) / fresh (`< 48h`) traps:
        rises up to `0.45`.
    """
    base = 0.16 if is_short_tte_weather else _safe_finite_float(base_p_fill_scratch, 0.08)
    base = max(0.01, min(0.50, base))
    vol_u = max(0.0, _safe_finite_float(volume_24hr, 0.0))
    has_wall = (
        min_bid_wall_3c_shares is not None
        and not isinstance(min_bid_wall_3c_shares, bool)
        and math.isfinite(_safe_finite_float(min_bid_wall_3c_shares, float("nan")))
    )
    w_sh = max(0.0, _safe_finite_float(min_bid_wall_3c_shares, 0.0)) if has_wall else 500.0
    tte_f = _safe_finite_float(tte_hours, -1.0) if tte_hours is not None else -1.0
    liq_f = _safe_finite_float(market_liquidity_usd, -1.0) if market_liquidity_usd is not None else -1.0
    age_f = _safe_finite_float(market_age_hours, -1.0) if market_age_hours is not None else -1.0
    if not has_wall and vol_u <= 0.0 and tte_f < 0.0 and liq_f <= 0.0 and age_f < 0.0:
        return round(base, 6)

    ratio = compute_lp2a_fortress_armor_ratio(w_sh, vol_u)
    hazard_mult = (0.50 / max(0.01, ratio)) ** 0.45
    mega_relief = (
        max(0.88, 1.0 - 0.12 * min(1.0, max(0.0, (w_sh - 5000.0) / 10000.0)))
        if has_wall
        else 1.0
    )
    tte_mult = (1.0 + 0.75 * ((96.0 - tte_f) / 96.0)) if (0.0 <= tte_f < 96.0) else 1.0
    liq_mult = (1.0 + 1.10 * ((1500.0 - liq_f) / 1500.0)) if (0.0 < liq_f < 1500.0) else 1.0
    age_mult = (1.0 + 0.90 * ((48.0 - age_f) / 48.0)) if (0.0 <= age_f < 48.0) else 1.0
    p_dyn = base * hazard_mult * mega_relief * tte_mult * liq_mult * age_mult
    return round(max(0.02, min(0.45, p_dyn)), 6)


def compute_lp2a_composite_rank_score(
    *,
    scaled_daily_lp_plus_hold_usd: float,
    daily_pool_usd: float,
    holding_reward_usd_per_day: float,
    volume_24hr: float,
    worst_case_single_fill_pnl_per_share: float = 0.0,
    min_bid_wall_3c_shares: Optional[float] = None,
    midpoint: Optional[float] = None,
    market_liquidity_usd: Optional[float] = None,
    market_age_hours: Optional[float] = None,
) -> float:
    """
    Ranks `LP_2A` Complete-Set Cover-Floor candidates jointly by:
      1. Scaled conservative daily LP reward + `4%` APY holding yield USD at live NAV (`$263.94`),
      2. Total daily market reward pool depth (`log1p(daily_pool_usd)` tie-breaker),
      3. Positive 1-leg L2 unwind cover floor cushion (`worst_case_single_fill_pnl_per_share`),
      4. v10.26 Fortress 3c bid-wall depth (`min_bid_wall_3c_shares`) & non-extreme midpoint `[0.10, 0.90]`,
      5. v12.3 Fortress Volume-Armor (`min_bid_wall_3c_shares / max($100, volume_24hr)` + liquidity/age
         dampening) so dead-calm Fortress books outrank high-turnover headline/thin-liquidity traps
         while never banning massive-wall high-pool markets.
    """
    yld_u = max(0.0, _safe_finite_float(scaled_daily_lp_plus_hold_usd, 0.0))
    pool_u = max(0.0, _safe_finite_float(daily_pool_usd, 0.0))
    hold_u = max(0.0, _safe_finite_float(holding_reward_usd_per_day, 0.0))
    vol_u = max(0.0, _safe_finite_float(volume_24hr, 0.0))
    fl_raw = _safe_finite_float(worst_case_single_fill_pnl_per_share, 0.0)
    flr_u = max(0.0, fl_raw)
    # v10.24: Strongly prefer positive cover-floor (zero-loss 1-leg unwind) $200-$500/day pools (1.35x)
    # over negative-floor volatile weather pools (0.75x) to slash daily scratch drag while maximizing net rewards!
    fl_qual_mult = 1.35 if fl_raw >= 0.0012 else (0.75 if fl_raw < 0.0 else 1.0)
    # v10.26 + v12.3: Reward deep fortress bid walls (>=400sh -> 1.20x), heavily penalize thin <100sh air-pocket
    # traps (0.25x), extreme non-scoring <0.10/>0.90 tails (0.30x), and scale by Fortress volume-armor ratio.
    wall_mult = 1.0
    armor_mult = 1.0
    if min_bid_wall_3c_shares is not None:
        w_sh = max(0.0, _safe_finite_float(min_bid_wall_3c_shares, 0.0))
        wall_mult = 1.20 if w_sh >= 400.0 else (1.05 if w_sh >= 150.0 else (0.25 if w_sh < 100.0 else 1.0))
        armor_mult = compute_lp2a_fortress_armor_multiplier(
            w_sh,
            vol_u,
            market_liquidity_usd=market_liquidity_usd,
            market_age_hours=market_age_hours,
        )
    tail_mult = 1.0
    if midpoint is not None:
        m_f = _safe_finite_float(midpoint, 0.5)
        if m_f < 0.10 or m_f > 0.90:
            tail_mult = 0.30
    # When bid-wall armor is evaluated, turnover risk is priced via `armor_mult` (do NOT reward high turnover);
    # preserve legacy `turnover_boost` only when `min_bid_wall_3c_shares is None`.
    turnover_boost = (
        min(0.12, 0.02 * math.log1p(vol_u / 250.0))
        if (min_bid_wall_3c_shares is None and vol_u > 0.0)
        else 0.0
    )
    pool_boost = min(0.08, 0.015 * math.log1p(pool_u))
    floor_boost = min(0.15, flr_u * 8.0)
    return round(
        (yld_u * 2.5 * fl_qual_mult * wall_mult * armor_mult * tail_mult)
        + (hold_u * 2.0)
        + turnover_boost
        + pool_boost
        + floor_boost,
        6,
    )


def compute_polymarket_quadratic_spread_score(
    distance_from_mid: float,
    max_spread: float,
    size_shares: float,
    min_size_shares: float,
) -> float:
    """Exact Polymarket LP score `((v - s) / v)^2 * size` for `0 <= s < v` and `size >= min_size`."""
    v = float(max_spread)
    s = abs(float(distance_from_mid))
    q = float(size_shares)
    if v <= 0.0 or s >= v or q < float(min_size_shares) - 1e-9 or q <= 0.0:
        return 0.0
    ratio = (v - s) / v
    return round((ratio * ratio) * q, 6)


def compute_polymarket_q_min(
    q_one: float,
    q_two: float,
    midpoint: float,
    *,
    single_sided_divisor: float = 3.0,
) -> float:
    """
    Polymarket official two-sided multiplier rule:
      - If `midpoint in [0.10, 0.90]`: `max(min(Q_one, Q_two), max(Q_one / c, Q_two / c))` (`c = 3.0`).
      - If `midpoint < 0.10` or `midpoint > 0.90` (tail / post-clinch zone): strict two-sided
        liquidity required (`min(Q_one, Q_two)` — single-sided quotes score `0.0`!).
    """
    q1 = max(0.0, float(q_one))
    q2 = max(0.0, float(q_two))
    m = float(midpoint)
    if m < 0.10 or m > 0.90:
        return round(min(q1, q2), 6)
    c = max(1.0, float(single_sided_divisor))
    return round(max(min(q1, q2), max(q1 / c, q2 / c)), 6)


def compute_public_l2_competing_pool_upper_bound(
    yes_book: V8NormalizedBook,
    *,
    max_spread: float,
    midpoint: Optional[float] = None,
) -> float:
    """
    Exact Public-L2 Competing-Pool Upper Bound Lemma:
      For every individual maker `i` with side scores `(x_i, y_i)`:
        `Q_min,i = max(min(x_i, y_i), max(x_i, y_i)/3) <= 0.5 * (x_i + y_i)` on `[0.10, 0.90]`,
        and `Q_min,i = min(x_i, y_i)` in tails (`< 0.10` or `> 0.90`).
      Summing across all makers on the public L2 book guarantees:
        `sum_i Q_min,i <= 0.5 * (S_bids + S_asks)` on `[0.10, 0.90]`, and `<= min(S_bids, S_asks)` in tails!
      Using this upper bound in `R_daily * our_Q / (Q_pool_ub + our_Q)` produces a strictly
      conservative lower bound on realized daily LP reward USD.
    """
    mid = midpoint if midpoint is not None else yes_book.midpoint
    v = float(max_spread)
    if mid is None or v <= 0.0:
        return 0.0
    s_bids = sum(
        ((v - abs(px - mid)) / v) ** 2 * sz
        for px, sz in yes_book.bids
        if abs(px - mid) < v
    )
    s_asks = sum(
        ((v - abs(px - mid)) / v) ** 2 * sz
        for px, sz in yes_book.asks
        if abs(px - mid) < v
    )
    if mid < 0.10 or mid > 0.90:
        return round(min(s_bids, s_asks), 6)
    return round(0.5 * (s_bids + s_asks), 6)


def compute_lp2a_adjusted_midpoint(
    yes_book: Optional[V8NormalizedBook],
    min_size: float = 0.0,
    last_trade_price: Optional[float] = None,
) -> Optional[float]:
    """
    Polymarket-exact LP adjusted midpoint (`PCL-034`): ignores dust orders `< rewards_min_size`,
    and falls back to `last_trade_price` when filtered spread exceeds `10c`.
    """
    if yes_book is None:
        return None
    raw_mid = yes_book.midpoint
    msz = max(0.0, _safe_finite_float(min_size, 0.0))
    fb = next(
        (
            float(lvl[0] if isinstance(lvl, (tuple, list)) else lvl.price)
            for lvl in (yes_book.bids or ())
            if float(lvl[1] if isinstance(lvl, (tuple, list)) else lvl.size) >= msz - 1e-9
        ),
        yes_book.best_bid,
    )
    fa = next(
        (
            float(lvl[0] if isinstance(lvl, (tuple, list)) else lvl.price)
            for lvl in (yes_book.asks or ())
            if float(lvl[1] if isinstance(lvl, (tuple, list)) else lvl.size) >= msz - 1e-9
        ),
        yes_book.best_ask,
    )
    if fb is None or fa is None or fb >= fa - 1e-9:
        return raw_mid
    if (fa - fb) > 0.10 + 1e-9 and last_trade_price is not None and 0.0 < float(last_trade_price) < 1.0:
        return round(float(last_trade_price), 6)
    return round(0.5 * (fb + fa), 6)


def compute_lp2a_tightened_pool_ub(
    yes_book: Optional[V8NormalizedBook],
    *,
    max_spread: float,
    midpoint: Optional[float],
    min_size: float = 0.0,
) -> float:
    """
    Tightened competing pool upper bound (`PCL-034`): strips dust `< min_size` and applies the exact
    `(1/3)*max(S_b, S_a) + (2/3)*min(S_b, S_a)` bound on `[0.10, 0.90]` (`min(S_b, S_a)` outside).
    """
    if yes_book is None or midpoint is None or max_spread <= 0.0:
        return 0.0
    v = float(max_spread)
    m = float(midpoint)
    msz = max(0.0, _safe_finite_float(min_size, 0.0))
    sb = sum(
        ((v - abs(float(lvl[0] if isinstance(lvl, (tuple, list)) else lvl.price) - m)) / v) ** 2
        * float(lvl[1] if isinstance(lvl, (tuple, list)) else lvl.size)
        for lvl in (yes_book.bids or ())
        if abs(float(lvl[0] if isinstance(lvl, (tuple, list)) else lvl.price) - m) < v
        and float(lvl[1] if isinstance(lvl, (tuple, list)) else lvl.size) >= msz - 1e-9
    )
    sa = sum(
        ((v - abs(float(lvl[0] if isinstance(lvl, (tuple, list)) else lvl.price) - m)) / v) ** 2
        * float(lvl[1] if isinstance(lvl, (tuple, list)) else lvl.size)
        for lvl in (yes_book.asks or ())
        if abs(float(lvl[0] if isinstance(lvl, (tuple, list)) else lvl.price) - m) < v
        and float(lvl[1] if isinstance(lvl, (tuple, list)) else lvl.size) >= msz - 1e-9
    )
    if m < 0.10 or m > 0.90:
        return round(min(sb, sa), 6)
    return round((1.0 / 3.0) * max(sb, sa) + (2.0 / 3.0) * min(sb, sa), 6)


def is_lp2a_offpeak_or_weekend_utc(now_ts: float) -> bool:
    """True on Sat/Sun UTC or overnight 02:00-12:00 UTC Mon-Fri (low US headline velocity for Track `23_A6`)."""
    from datetime import datetime, timezone
    dt = datetime.fromtimestamp(float(now_ts), tz=timezone.utc)
    if dt.weekday() >= 5:
        return True
    return 2 <= dt.hour < 12


def qualifies_lp2a_selective_l1_join(
    yes_book: Optional[V8NormalizedBook],
    no_book: Optional[V8NormalizedBook],
    *,
    volume_24hr: float,
    now_ts: float,
    enable_ultra_dead_l1_join: bool = False,
    enable_offpeak_weekend_l1: bool = False,
    min_armor: float = 5.0,
    max_vol24_usd: float = 300.0,
    max_spread: float = 0.0205,
    min_wall_3c_shares: float = 500.0,
    min_l1_ahead_shares: float = 100.0,
) -> Tuple[bool, str]:
    """
    Selective L1 join gate for graduated `17_A2` (`ULTRA_DEAD_L1`) or `23_A6` (`OFFPEAK_WEEKEND_L1`).
    Requires `yes_bb + no_bb <= 0.9901`, `spread <= max_spread`, thick 3c walls (`>= min_wall_3c_shares`),
    and real external L1 queue ahead (`>= min_l1_ahead_shares` on BOTH sides).
    """
    if not (enable_ultra_dead_l1_join or enable_offpeak_weekend_l1):
        return False, "DISABLED"
    if yes_book is None or no_book is None:
        return False, "NO_BOOK"
    y_bb, y_ba = yes_book.best_bid, yes_book.best_ask
    n_bb, n_ba = no_book.best_bid, no_book.best_ask
    if y_bb is None or y_ba is None or n_bb is None or n_ba is None:
        return False, "MISSING_TOP"
    if y_bb >= y_ba - 1e-9 or n_bb >= n_ba - 1e-9 or (y_bb + n_bb) > 0.9901 + 1e-9:
        return False, "BID_SUM_OR_CROSS"
    sp = max(float(y_ba - y_bb), float(n_ba - n_bb))
    # Phase 2 parity fix: evaluate A2 (sp<=0.0205, vol<=300, armor>=5) and A6 offpeak/weekend
    # (sp<=0.0305, vol<=1000, armor>=3) independently so A2's stricter spread cap never rejects A6!
    eff_max_sp_any = max(float(max_spread), 0.0305 if enable_offpeak_weekend_l1 else float(max_spread))
    if sp > eff_max_sp_any + 1e-9:
        return False, "WIDE_SPREAD"
    y_w3 = sum(
        float(lvl[1] if isinstance(lvl, (tuple, list)) else lvl.size)
        for lvl in (yes_book.bids or ())
        if float(lvl[0] if isinstance(lvl, (tuple, list)) else lvl.price) >= y_bb - 0.0301
    )
    n_w3 = sum(
        float(lvl[1] if isinstance(lvl, (tuple, list)) else lvl.size)
        for lvl in (no_book.bids or ())
        if float(lvl[0] if isinstance(lvl, (tuple, list)) else lvl.price) >= n_bb - 0.0301
    )
    min_w3 = min(y_w3, n_w3)
    if min_w3 + 1e-6 < float(min_wall_3c_shares):
        return False, "THIN_WALL_3C"
    y_l1 = sum(
        float(lvl[1] if isinstance(lvl, (tuple, list)) else lvl.size)
        for lvl in (yes_book.bids or ())
        if abs(float(lvl[0] if isinstance(lvl, (tuple, list)) else lvl.price) - y_bb) <= 1e-5
    )
    n_l1 = sum(
        float(lvl[1] if isinstance(lvl, (tuple, list)) else lvl.size)
        for lvl in (no_book.bids or ())
        if abs(float(lvl[0] if isinstance(lvl, (tuple, list)) else lvl.price) - n_bb) <= 1e-5
    )
    if min(y_l1, n_l1) + 1e-6 < float(min_l1_ahead_shares):
        return False, "THIN_L1_AHEAD"
    vol24 = max(0.0, _safe_finite_float(volume_24hr, 0.0))
    armor = compute_lp2a_fortress_armor_ratio(min_w3, vol24)
    if (
        enable_ultra_dead_l1_join
        and sp <= float(max_spread) + 1e-9
        and armor >= float(min_armor) - 1e-9
        and vol24 <= float(max_vol24_usd) + 1e-6
    ):
        return True, "A2_ULTRA_DEAD_L1"
    if (
        enable_offpeak_weekend_l1
        and is_lp2a_offpeak_or_weekend_utc(now_ts)
        and sp <= 0.0305 + 1e-9
        and armor >= 3.0 - 1e-9
        and vol24 <= 1000.0 + 1e-6
    ):
        return True, "A6_OFFPEAK_WEEKEND_L1"
    return False, "BELOW_ARMOR_OR_VOL"


def evaluate_lp_reward_and_rebate_market(
    *,
    market_id: str,
    condition_id: str,
    yes_book: V8NormalizedBook,
    no_book: V8NormalizedBook,
    fee_spec: FeeScheduleSpec,
    daily_pool_usd: float,
    rewards_min_size: float,
    rewards_max_spread_cents: float,
    holding_rewards_enabled: bool = False,
    is_post_clinch_locked: bool = False,
    clinched_winner_side: str = "",  # "YES" | "NO" | ""
    held_winner_basis_px: Optional[float] = None,
    uma_status: str = "",
    volume_24hr: float = 0.0,
    min_live_cover_floor_per_share: float = 0.0012,
    enable_tight_qmin_offset: bool = False,
    quote_mode: str = "SPLIT_SELL",
    allow_in_spread_step_in: bool = False,
    in_spread_max_step_ticks: int = 2,
    defensive_behind_l1_ticks: int = 0,
    market_liquidity_usd: Optional[float] = None,
    market_age_hours: Optional[float] = None,
    tte_hours: Optional[float] = None,
    use_adjusted_midpoint_and_tight_ub: bool = False,
    allow_bid_sum_up_to_099: bool = False,
    enable_inventory_bleed_shield: bool = False,
    neg_risk: bool = False,
    volume_1wk: Optional[float] = None,
    one_hour_price_change: Optional[float] = None,
    one_day_price_change: Optional[float] = None,
    one_week_price_change: Optional[float] = None,
    bleed_shield_cfg: Optional[Mapping[str, Any]] = None,
) -> Optional[LPRewardEvaluation]:
    """
    Quantifies exact conservative LP reward + Holding reward yield across `$49.12`, `$150`, and `$500`
    reconciled NAV, while enforcing Dominus `D-005` / `UNHEDGED_MIDBOOK_CLOB_REWARDS` classification:
      - `LP_2B_POST_CLINCH_TAIL_LOCK`: when `is_post_clinch_locked=True` (`p_lock == 1.00`), pairs
        `BUY WINNER @ bid_px` + held `SELL WINNER @ 0.999` inside `rewards_max_spread`, unlocking
        two-sided `Q_min > 0` in the `m > 0.90` tail. Marked `CLASS_A` / `live_riskless_eligible=True`
        ONLY when `held_winner_basis_px <= ask_px` (`worst_case_single_fill_pnl_per_share >= $0.00`
        strictly ex-rewards per `D-005`!). If quoting from a fresh `$1.00` split (`basis = 1.000`),
        `sell_leg_pnl = -0.001/sh` so it is classified `CLASS_B` (`live_riskless_eligible=False`).
      - `LP_2A_COVER_FLOOR_COMPLETE_SET` (`CLASS_B` under strict `1-leg L2 unwind floor >= +$0.0012/sh`,
        `live_riskless_eligible=True` for stateful complete-set cover-floor orchestrator) vs
        `LP_2A_UNHEDGED_MIDBOOK_SHADOW` (`CLASS_C`, strictly shadow-only `live_riskless_eligible=False`
        due to single-fill jump/adverse-selection exposure).
    """
    ok_s, _ = check_v8_market_safety_guard(market_ids=(market_id,), uma_statuses=(uma_status,))
    pool_f = _safe_finite_float(daily_pool_usd, 0.0)
    max_sp_c_f = _safe_finite_float(rewards_max_spread_cents, 0.0)
    min_sz_raw = _safe_finite_float(rewards_min_size, 0.0)
    if not ok_s or pool_f <= 0.0 or max_sp_c_f <= 0.0 or min_sz_raw <= 0.0:
        return None

    fee_bps_val = round(max(0.0, _safe_finite_float(getattr(fee_spec, "rate", 0.0), 0.0)) * 10_000.0, 4)
    vol24_val = max(0.0, _safe_finite_float(volume_24hr, 0.0))
    liq_opt = _safe_finite_float(market_liquidity_usd, -1.0) if market_liquidity_usd is not None else -1.0
    liq_clean: Optional[float] = round(liq_opt, 2) if liq_opt > 0.0 else None
    age_opt = _safe_finite_float(market_age_hours, -1.0) if market_age_hours is not None else -1.0
    age_clean: Optional[float] = round(age_opt, 2) if age_opt >= 0.0 else None
    tte_opt = _safe_finite_float(tte_hours, -1.0) if tte_hours is not None else -1.0
    tte_clean: Optional[float] = tte_opt if tte_opt >= 0.0 else None
    v = max_sp_c_f / 100.0
    min_sz = max(DEFAULT_MIN_ORDER_SHARES, min_sz_raw)

    # Case 2B: Post-Clinch Tail Two-Sided LP Lock (`p_lock == 1.00`) — evaluated BEFORE `yes_book.midpoint`
    # so `NO`-winner clinches whose dead `yes_book` has empty bids (`midpoint is None`) still succeed!
    if is_post_clinch_locked and clinched_winner_side.upper() in {"YES", "NO"}:
        w_side = clinched_winner_side.upper()
        w_book = yes_book if w_side == "YES" else no_book
        w_mid = w_book.midpoint
        w_bb = w_book.best_bid
        w_ba = w_book.best_ask
        if (
            w_mid is None
            or w_bb is None
            or w_ba is None
            or not (math.isfinite(w_mid) and math.isfinite(w_bb) and math.isfinite(w_ba))
            or w_bb >= w_ba - 1e-9
            or w_mid < 0.92
        ):
            return None
        q_pool_ub = compute_public_l2_competing_pool_upper_bound(w_book, max_spread=v, midpoint=w_mid)
        tk = 0.01 if (w_mid < 0.96 - 1e-9 or w_book.tick_size >= 0.009) else 0.001
        top_ask = 0.99 if tk >= 0.009 else 0.999
        max_in_band_ask = round(math.floor(((w_mid + v - 1e-6) / tk) + 1e-9) * tk, 2 if tk >= 0.009 else 3)
        ask_px = min(top_ask, max_in_band_ask)
        if ask_px <= w_bb + 1e-9:
            return None
        raw_bid = min(0.996, w_ba - tk, ask_px - tk, max(w_mid - min(v * 0.60, 0.005), 0.90))
        bid_tk = 0.01 if (raw_bid < 0.96 - 1e-9 or tk >= 0.009) else 0.001
        bid_px = round(math.floor(min(raw_bid, w_ba - 1e-6, ask_px - 1e-6) / bid_tk) * bid_tk, 2 if bid_tk >= 0.009 else 3)
        if bid_px <= 0.0 or bid_px >= w_ba - 1e-9 or bid_px >= ask_px - 1e-9:
            return None
        s_bid = abs(w_mid - bid_px)
        s_ask = abs(ask_px - w_mid)
        sc_bid = compute_polymarket_quadratic_spread_score(s_bid, v, min_sz, min_sz)
        sc_ask = compute_polymarket_quadratic_spread_score(s_ask, v, min_sz, min_sz)
        our_q = compute_polymarket_q_min(sc_bid, sc_ask, w_mid)
        if our_q <= 0.0:
            return None
        basis_px = 1.0 if held_winner_basis_px is None else _safe_finite_float(held_winner_basis_px, 1.0)
        if not math.isfinite(basis_px) or basis_px <= 0.0 or basis_px > 1.0:
            basis_px = 1.0
        # Capital required for two-sided tail lock: `min_sz * bid_px` cash bid + `min_sz * basis_px` held/split winner
        cap_req = round(min_sz * (bid_px + basis_px), 4)
        lp_day = pool_f * (our_q / max(our_q, q_pool_ub + our_q))
        hold_day = (min_sz * 1.0 * HOLDING_REWARDS_APY / 365.0) if holding_rewards_enabled else 0.0
        tot_day = lp_day + hold_day
        yld_d = tot_day / max(1.0, cap_req)
        vel_hr = (yld_d / 24.0) * 10_000.0

        buy_fill_pnl_ps = 1.0 - bid_px
        sell_fill_pnl_ps = ask_px - basis_px
        worst_1leg_ps = round(min(buy_fill_pnl_ps, sell_fill_pnl_ps), 6)
        both_2leg_ps = round(buy_fill_pnl_ps + sell_fill_pnl_ps, 6)
        ex_reward_zero_loss = bool(worst_1leg_ps >= -1e-9 and both_2leg_ps >= -1e-9)

        def _scale_clinch(nav: float) -> float:
            # Single-event 15% cap applies to post-clinch carry (`§7.1a`)
            slot_cap = 0.15 * nav
            if slot_cap < cap_req:
                return 0.0
            mult = math.floor(slot_cap / cap_req)
            q_s = our_q * mult
            return round(
                pool_f * (q_s / max(q_s, q_pool_ub + q_s)) + hold_day * mult,
                4,
            )

        scaled_live_clinch = _scale_clinch(LIVE_RECONCILED_NAV_USD)
        w_wall_3c = sum(
            _safe_finite_float(lvl[1] if isinstance(lvl, (tuple, list)) else getattr(lvl, "size", 0.0), 0.0)
            for lvl in (w_book.bids or ())
            if _safe_finite_float(lvl[0] if isinstance(lvl, (tuple, list)) else getattr(lvl, "price", 0.0), 0.0) >= w_bb - 0.0301
        )
        armor_ratio_clinch = compute_lp2a_fortress_armor_ratio(w_wall_3c, vol24_val)
        dyn_pfill_clinch = compute_lp2a_dynamic_p_fill_scratch(
            min_bid_wall_3c_shares=w_wall_3c,
            volume_24hr=vol24_val,
            tte_hours=tte_clean,
            market_liquidity_usd=liq_clean,
            market_age_hours=age_clean,
        )
        comp_score_clinch = compute_lp2a_composite_rank_score(
            scaled_daily_lp_plus_hold_usd=scaled_live_clinch,
            daily_pool_usd=pool_f,
            holding_reward_usd_per_day=hold_day,
            volume_24hr=vol24_val,
            worst_case_single_fill_pnl_per_share=worst_1leg_ps,
            market_liquidity_usd=liq_clean,
            market_age_hours=age_clean,
        )

        return LPRewardEvaluation(
            market_id=str(market_id),
            condition_id=str(condition_id),
            mode="LP_2B_POST_CLINCH_TAIL_LOCK",
            opportunity_class=(OpportunityClass.CLASS_A.value if ex_reward_zero_loss else OpportunityClass.CLASS_B.value),
            live_riskless_eligible=ex_reward_zero_loss,
            daily_pool_usd=round(pool_f, 4),
            rewards_min_size=min_sz,
            rewards_max_spread_cents=max_sp_c_f,
            midpoint=round(w_mid, 6),
            spread=round(w_book.spread or 0.0, 6),
            competing_pool_q_upper_bound=q_pool_ub,
            our_quote_shares=min_sz,
            capital_required_usd=cap_req,
            our_q_min_score=our_q,
            conservative_lp_reward_usd_per_day=round(lp_day, 6),
            holding_reward_usd_per_day=round(hold_day, 6),
            total_yield_usd_per_day=round(tot_day, 6),
            yield_per_dollar_day=round(yld_d, 6),
            velocity_bps_per_hr=round(vel_hr, 2),
            worst_case_single_fill_pnl_per_share=worst_1leg_ps,
            both_fill_pnl_per_share=both_2leg_ps,
            scaled_daily_usd_at_49_nav=_scale_clinch(49.12),
            scaled_daily_usd_at_150_nav=_scale_clinch(150.0),
            scaled_daily_usd_at_264_live_nav=scaled_live_clinch,
            scaled_daily_usd_at_500_nav=_scale_clinch(500.0),
            policy_note=(
                f"Post-clinch two-sided tail quote (`{bid_px:.3f}/{ask_px:.3f}`, basis={basis_px:.4f}); "
                f"ex-reward 1-leg floor={worst_1leg_ps:+.4f}/sh; 15% NAV event cap enforced."
            ),
            recommended_bid_px=bid_px,
            recommended_ask_px=ask_px,
            recommended_ask_no_px=round(max(0.001, 1.0 - bid_px), 4),
            fee_rate_bps=fee_bps_val,
            volume_24hr=round(vol24_val, 2),
            composite_rank_score=comp_score_clinch,
            fortress_armor_ratio=armor_ratio_clinch,
            dynamic_p_fill_scratch=dyn_pfill_clinch,
            market_liquidity_usd=liq_clean,
            market_age_hours=age_clean,
        )

    mid = (
        compute_lp2a_adjusted_midpoint(yes_book, min_sz)
        if use_adjusted_midpoint_and_tight_ub
        else yes_book.midpoint
    )
    sp = yes_book.spread
    if (
        mid is None
        or sp is None
        or not (math.isfinite(mid) and math.isfinite(sp) and 0.0 < mid < 1.0)
        or (yes_book.best_bid is not None and yes_book.best_ask is not None and yes_book.best_bid >= yes_book.best_ask - 1e-9)
        or (no_book.best_bid is not None and no_book.best_ask is not None and no_book.best_bid >= no_book.best_ask - 1e-9)
    ):
        return None
    q_pool_ub = (
        compute_lp2a_tightened_pool_ub(yes_book, max_spread=v, midpoint=mid, min_size=min_sz)
        if use_adjusted_midpoint_and_tight_ub
        else compute_public_l2_competing_pool_upper_bound(yes_book, max_spread=v, midpoint=mid)
    )

    # Case 2A: Complete-Set Pre-Split (`$1.00 -> 1 YES + 1 NO`) or Dual-BUY (`BUY YES @ b_y`, `BUY NO @ b_n`)
    tk_mid = infer_polymarket_tick_size(mid, yes_book.tick_size)
    tk_yes = infer_polymarket_tick_size(mid, yes_book.tick_size)
    tk_no = infer_polymarket_tick_size(1.0 - mid, no_book.tick_size)
    unw_no = walk_l2_sell_proceeds_for_shares(no_book, min_sz, fee_spec)
    unw_yes = walk_l2_sell_proceeds_for_shares(yes_book, min_sz, fee_spec)
    min_floor_req = max(0.0, _safe_finite_float(min_live_cover_floor_per_share, 0.0012))
    eff_min_floor = _safe_finite_float(min_live_cover_floor_per_share, 0.0012) if enable_tight_qmin_offset else min_floor_req
    q_mode_u = str(quote_mode or "SPLIT_SELL").strip().upper()

    ask_yes_px = 0.0
    ask_no_px = 0.0
    bid_yes_px = 0.0
    bid_no_px = 0.0
    found_tight_opt = False

    if enable_tight_qmin_offset:
        # Joint EV-optimal offset search inside `v`: join L1 rather than crossing into toxic flow,
        # avoid forced `+1` tick push-out above +0.0012/sh when `eff_min_floor < 0` (`managed_min_floor`),
        # and satisfy `b_y + b_n <= 0.98` (`a_y + a_n >= 1.02`), `postOnly`, and `worst_1leg >= eff_min_floor`.
        # v11.6 Lever #1 (`allow_in_spread_step_in=True`, calm non-weather wide-spread DUAL_BUY pools only):
        # also evaluate up to `in_spread_max_step_ticks` (1-2 ticks) inside wide >=3-tick spreads (still >=2 ticks
        # below best_ask, <= ref_mid - tk, b_y+b_n <= 0.98, and >= eff_min_floor), ranked by net EV after 3x fill penalty.
        yes_bb = yes_book.best_bid
        yes_ba = yes_book.best_ask
        no_bb = no_book.best_bid
        no_ba = no_book.best_ask
        _beh_ticks_eff = max(0, min(3, int(defensive_behind_l1_ticks or 0))) if q_mode_u == "DUAL_BUY" else 0
        _step_ticks_eff = max(0, min(3, int(in_spread_max_step_ticks or 0)))
        _step_in_active = bool(
            allow_in_spread_step_in
            and _beh_ticks_eff == 0
            and q_mode_u == "DUAL_BUY"
            and _step_ticks_eff >= 1
            and v >= 0.045 - 1e-9
        )

        def _gen_bid_cands(ref_mid: float, tk_side: float, bb_side: Optional[float], ba_side: Optional[float]) -> List[Tuple[float, bool]]:
            cands: List[Tuple[float, bool]] = []
            seen_px: set[float] = set()
            max_post_px = round((ba_side - tk_side) if ba_side is not None else (1.0 - tk_side), 4)
            if _beh_ticks_eff >= 1:
                if bb_side is None:
                    return []
                # v12.2: On sub-penny 0.001 tick books, 1 tick is only 0.1c; enforce >= 0.3c per behind-L1 step!
                _beh_off = max(float(_beh_ticks_eff) * tk_side, 0.003 * float(_beh_ticks_eff))
                l1_cap = min(max_post_px, round(bb_side - _beh_off, 4))
            else:
                l1_cap = min(max_post_px, round(bb_side, 4)) if bb_side is not None else min(max_post_px, round(ref_mid - tk_side, 4))
            # v11.6 Safe in-spread step-in ticks on wide calm books (>= 3 ticks wide, keeping >= 2 ticks below best_ask)
            if (
                _step_in_active
                and bb_side is not None
                and ba_side is not None
                and (ba_side - bb_side) >= (3.0 * tk_side - 1e-9)
            ):
                safe_step_ceil = min(
                    round(ba_side - 2.0 * tk_side, 4),
                    round(ref_mid - tk_side, 4),
                    round(bb_side + float(_step_ticks_eff) * tk_side, 4),
                )
                px_up = round(math.floor((safe_step_ceil + 1e-9) / tk_side) * tk_side, 4)
                while px_up > bb_side + 1e-9:
                    if px_up >= 0.01 - 1e-9 and abs(ref_mid - px_up) < v - 1e-6 and px_up not in seen_px:
                        seen_px.add(px_up)
                        cands.append((px_up, False))
                    px_up = round(px_up - tk_side, 4)
            # Prefer L1 join (or strictly behind-L1 when _beh_ticks_eff >= 1) & deeper ticks inside `v`
            px_cur = round(math.floor((l1_cap + 1e-9) / tk_side) * tk_side, 4)
            for _ in range(40):
                if px_cur < 0.01 - 1e-9:
                    break
                if abs(ref_mid - px_cur) < v - 1e-6 and px_cur <= max_post_px + 1e-9:
                    if px_cur not in seen_px:
                        seen_px.add(px_cur)
                        is_l1_safe = (bb_side is None) or (px_cur <= bb_side + 1e-9)
                        cands.append((px_cur, is_l1_safe))
                elif px_cur < ref_mid - v:
                    break
                px_cur = round(px_cur - tk_side, 4)
            # Only if no L1-safe tick sits inside `v` (wide spread), allow ticks up to `max_post_px`
            # (NEVER fall back to L1 / in-spread when `defensive_behind_l1_ticks >= 1`!)
            if not cands and _beh_ticks_eff == 0:
                px_cur = round(math.floor((max_post_px + 1e-9) / tk_side) * tk_side, 4)
                for _ in range(40):
                    if px_cur < 0.01 - 1e-9 or px_cur < ref_mid - v:
                        break
                    if abs(ref_mid - px_cur) < v - 1e-6 and px_cur not in seen_px:
                        seen_px.add(px_cur)
                        cands.append((px_cur, (bb_side is None) or (px_cur <= bb_side + 1e-9)))
                    px_cur = round(px_cur - tk_side, 4)
            return cands

        by_cands = _gen_bid_cands(mid, tk_yes, yes_bb, yes_ba)
        bn_cands = _gen_bid_cands(1.0 - mid, tk_no, no_bb, no_ba)
        best_score_tuple: Optional[Tuple[Any, ...]] = None
        best_pair: Optional[Tuple[float, float, float, float]] = None
        unw_y_ps = (unw_yes[0] / min_sz) if unw_yes is not None else None
        unw_n_ps = (unw_no[0] / min_sz) if unw_no is not None else None
        _db_unw_y_cache: Dict[float, Optional[float]] = {}
        _db_unw_n_cache: Dict[float, Optional[float]] = {}

        def _post_fill_unw_ps(book_s: V8NormalizedBook, bid_px: float, cache_d: Dict[float, Optional[float]]) -> Optional[float]:
            if bid_px not in cache_d:
                w_p = walk_l2_sell_proceeds_for_shares(
                    strip_l2_bids_above_price(book_s, bid_px, strict_below=False),
                    min_sz,
                    fee_spec,
                )
                cache_d[bid_px] = (w_p[0] / min_sz) if w_p is not None else None
            return cache_d[bid_px]

        _max_bid_sum_opt = 0.9901 if (allow_bid_sum_up_to_099 and q_mode_u == "DUAL_BUY" and _beh_ticks_eff == 0) else 0.98
        _use_bleed_shield_opt = bool(enable_inventory_bleed_shield and q_mode_u == "DUAL_BUY")
        _bs_cfg = bleed_shield_cfg if isinstance(bleed_shield_cfg, Mapping) else {}
        _bs_min_ah = max(20.0, _safe_finite_float(_bs_cfg.get("v8_lp_2a_min_ahead_shares"), 100.0))
        _bs_min_shd = max(0.0, _safe_finite_float(_bs_cfg.get("v8_lp_2a_min_shield_days"), 0.15))
        _bs_max_swp = max(0.01, _safe_finite_float(_bs_cfg.get("v8_lp_2a_max_4x_sweep_drop"), 0.035))
        _bs_blk_nr = bool(_bs_cfg.get("v8_lp_2a_block_negrisk_markets", False))
        _bs_blk_f5nr = bool(_bs_cfg.get("v8_lp_2a_block_fee5_negrisk", True))
        _bs_max_f5v = max(0.0, _safe_finite_float(_bs_cfg.get("v8_lp_2a_max_fee5_vol_eff_usd"), 600.0))
        _bs_max_1h = max(0.005, _safe_finite_float(_bs_cfg.get("v8_lp_2a_max_1h_price_change"), 0.015))
        _bs_max_1d = max(0.005, _safe_finite_float(_bs_cfg.get("v8_lp_2a_max_1d_price_change"), 0.030))
        _bs_max_1w = max(0.010, _safe_finite_float(_bs_cfg.get("v8_lp_2a_max_1w_price_change"), 0.080))
        _bs_nr_liq = max(1000.0, _safe_finite_float(_bs_cfg.get("v8_lp_2a_negrisk_min_liquidity_usd"), 5000.0))
        _bs_nr_1w = max(0.010, _safe_finite_float(_bs_cfg.get("v8_lp_2a_negrisk_max_1w_price_change"), 0.050))
        _fr_ev_opt = float(fee_spec.rate) if getattr(fee_spec, "fees_enabled", False) else 0.0
        for by_c, by_l1 in by_cands:
            ay_from_bn_lim = round(1.0 - (yes_bb + tk_yes), 4) if (q_mode_u == "SPLIT_SELL" and yes_bb is not None) else 0.99
            unw_y_c = _post_fill_unw_ps(yes_book, by_c, _db_unw_y_cache) if q_mode_u == "DUAL_BUY" else unw_y_ps
            for bn_c, bn_l1 in bn_cands:
                if by_c + bn_c > _max_bid_sum_opt + 1e-9:
                    continue
                if bn_c > ay_from_bn_lim + 1e-9:
                    continue
                ay_c = round(1.0 - bn_c, 4)
                an_c = round(1.0 - by_c, 4)
                if q_mode_u == "SPLIT_SELL":
                    if (yes_bb is not None and ay_c <= yes_bb + 1e-9) or (no_bb is not None and an_c <= no_bb + 1e-9):
                        continue
                sy_c = abs(mid - by_c)
                sn_c = abs((1.0 - bn_c) - mid)
                scy_c = compute_polymarket_quadratic_spread_score(sy_c, v, min_sz, min_sz)
                scn_c = compute_polymarket_quadratic_spread_score(sn_c, v, min_sz, min_sz)
                qm_c = compute_polymarket_q_min(scn_c, scy_c, mid)
                if qm_c <= 0.0:
                    continue
                unw_n_c = _post_fill_unw_ps(no_book, bn_c, _db_unw_n_cache) if q_mode_u == "DUAL_BUY" else unw_n_ps
                sf_y_c = (unw_n_c - bn_c) if unw_n_c is not None else (ay_c - 1.0)
                sf_n_c = (unw_y_c - by_c) if unw_y_c is not None else (an_c - 1.0)
                w1_c = min(sf_y_c, sf_n_c)
                if w1_c < eff_min_floor - 1e-9:
                    continue
                lp_day_c = float(daily_pool_usd) * (qm_c / max(qm_c, q_pool_ub + qm_c))
                both_l1 = bool(by_l1 and bn_l1)
                if _use_bleed_shield_opt:
                    _bs_ok, _, _bs_m = evaluate_lp2a_inventory_bleed_shield(
                        yes_book,
                        no_book,
                        bid_yes_px=by_c,
                        bid_no_px=bn_c,
                        shares=min_sz,
                        fee_spec=fee_spec,
                        neg_risk=bool(neg_risk),
                        volume_24hr=vol24_val,
                        volume_1wk=volume_1wk,
                        market_liquidity_usd=liq_clean,
                        one_hour_price_change=one_hour_price_change,
                        one_day_price_change=one_day_price_change,
                        one_week_price_change=one_week_price_change,
                        is_l1_join=bool(allow_bid_sum_up_to_099 and _beh_ticks_eff == 0),
                        block_negrisk_markets=_bs_blk_nr,
                        block_fee5_negrisk=_bs_blk_f5nr,
                        max_fee5_vol_eff_usd=_bs_max_f5v,
                        min_ahead_shares=_bs_min_ah,
                        min_shield_days=_bs_min_shd,
                        max_4x_sweep_drop=_bs_max_swp,
                        max_1h_price_change=_bs_max_1h,
                        max_1d_price_change=_bs_max_1d,
                        max_1w_price_change=_bs_max_1w,
                        negrisk_min_liquidity_usd=_bs_nr_liq,
                        negrisk_max_1w_price_change=_bs_nr_1w,
                        for_entry=True,
                    )
                    if not _bs_ok:
                        continue
                    _sh_d_c = max(0.05, float(_bs_m.get("shield_days") or 0.05))
                    _swp_c = float(_bs_m.get("max_sweep_4x_drop") or 0.035)
                    _lam_c = min(0.50, (0.025 / _sh_d_c) * (1.4 if bool(neg_risk) else 1.0))
                    _fee_ps_c = _fr_ev_opt * ((mid * (1.0 - mid)) ** float(getattr(fee_spec, "exponent", 1.0)))
                    _ev_net_c = (0.60 * lp_day_c) - (_lam_c * min_sz * (0.012 + _fee_ps_c + 0.35 * _swp_c))
                    key_t = (1 if both_l1 else 0, round(_ev_net_c, 6), round(-_swp_c, 6), round(qm_c, 6))
                else:
                    s_min_c = min(sy_c, sn_c)
                    p_fill_est = (0.10 if both_l1 else 0.30) * max(0.15, (v - s_min_c) / max(v, 1e-4))
                    ev_c = lp_day_c - (p_fill_est * max(0.0, -w1_c) * min_sz)
                    if _step_in_active:
                        key_t = (round(ev_c, 6), 1 if both_l1 else 0, round(w1_c, 6), round(qm_c, 6))
                    else:
                        key_t = (1 if both_l1 else 0, round(ev_c, 6), round(w1_c, 6), round(qm_c, 6))
                if best_score_tuple is None or key_t > best_score_tuple:
                    best_score_tuple = key_t
                    best_pair = (by_c, bn_c, ay_c, an_c)

        if best_pair is not None:
            bid_yes_px, bid_no_px, ask_yes_px, ask_no_px = best_pair
            found_tight_opt = True
        elif _beh_ticks_eff >= 1 or _use_bleed_shield_opt:
            return None

    if not found_tight_opt:
        # Legacy offset placement: `max(best_ask, mid + max(tk, 0.01))` inside `mid + v`
        target_offset = max(tk_mid, 0.01, min(sp * 0.5 + tk_mid, v * 0.55))
        if target_offset >= v:
            target_offset = v * 0.75
        if target_offset >= v or target_offset <= 0.0:
            return None

        raw_ask_yes = mid + target_offset
        raw_ask_no = (1.0 - mid) + target_offset
        tk_yes = infer_polymarket_tick_size(raw_ask_yes, yes_book.tick_size)
        tk_no = infer_polymarket_tick_size(raw_ask_no, no_book.tick_size)
        ask_yes_px, _ = quantize_polymarket_price(raw_ask_yes, "SELL", explicit_tick_size=tk_yes, is_maker=True)
        ask_no_px, _ = quantize_polymarket_price(raw_ask_no, "SELL", explicit_tick_size=tk_no, is_maker=True)
        if yes_book.best_bid is not None and ask_yes_px <= yes_book.best_bid + 1e-9:
            tk_y_step = infer_polymarket_tick_size(yes_book.best_bid + tk_yes, yes_book.tick_size)
            ask_yes_px = round(yes_book.best_bid + tk_y_step, 4)
        if no_book.best_bid is not None and ask_no_px <= no_book.best_bid + 1e-9:
            tk_n_step = infer_polymarket_tick_size(no_book.best_bid + tk_no, no_book.tick_size)
            ask_no_px = round(no_book.best_bid + tk_n_step, 4)

        # If a 1-tick step upward inside `mid + v` lifts a borderline `0.0000/sh` unwind floor above `+$0.0012/sh`
        # while remaining eligible for quadratic LP rewards, apply the exact 1-tick cover-floor lift
        # (disabled when `enable_tight_qmin_offset=True` and `eff_min_floor < 0` so managed slots keep L1 `Q_min`).
        if (not enable_tight_qmin_offset or eff_min_floor >= 0.0) and sp <= 0.03 + 1e-9 and unw_no is not None and unw_yes is not None:
            sf_y0 = (ask_yes_px + (unw_no[0] / min_sz)) - 1.0
            sf_n0 = (ask_no_px + (unw_yes[0] / min_sz)) - 1.0
            if -0.01 <= sf_y0 < min_floor_req:
                cand_ay = round(ask_yes_px + tk_yes, 4)
                if cand_ay < 1.0 and abs(cand_ay - mid) < v - 1e-6 and (cand_ay + (unw_no[0] / min_sz) - 1.0) >= min_floor_req - 1e-9:
                    ask_yes_px = cand_ay
            if -0.01 <= sf_n0 < min_floor_req:
                cand_an = round(ask_no_px + tk_no, 4)
                if cand_an < 1.0 and abs((1.0 - cand_an) - mid) < v - 1e-6 and (cand_an + (unw_yes[0] / min_sz) - 1.0) >= min_floor_req - 1e-9:
                    ask_no_px = cand_an
        bid_yes_px = round(max(0.001, min(ask_yes_px - 0.001, 1.0 - ask_no_px)), 4)
        bid_no_px = round(max(0.001, min(ask_no_px - 0.001, 1.0 - ask_yes_px)), 4)

    s_y = abs(ask_yes_px - mid)
    s_n = abs((1.0 - ask_no_px) - mid)  # `SELL NO @ ask_no` == `BUY YES @ 1 - ask_no` on side 1!
    sc_two = compute_polymarket_quadratic_spread_score(s_y, v, min_sz, min_sz)
    sc_one = compute_polymarket_quadratic_spread_score(s_n, v, min_sz, min_sz)
    our_q = compute_polymarket_q_min(sc_one, sc_two, mid)
    if our_q <= 0.0:
        return None

    if q_mode_u == "DUAL_BUY":
        unw_no_eff = walk_l2_sell_proceeds_for_shares(
            strip_l2_bids_above_price(no_book, bid_no_px, strict_below=False), min_sz, fee_spec
        )
        unw_yes_eff = walk_l2_sell_proceeds_for_shares(
            strip_l2_bids_above_price(yes_book, bid_yes_px, strict_below=False), min_sz, fee_spec
        )
    else:
        unw_no_eff = unw_no
        unw_yes_eff = unw_yes

    single_fill_yes_pnl = ((ask_yes_px + (unw_no_eff[0] / min_sz)) - 1.0) if unw_no_eff is not None else (ask_yes_px - 1.0)
    single_fill_no_pnl = ((ask_no_px + (unw_yes_eff[0] / min_sz)) - 1.0) if unw_yes_eff is not None else (ask_no_px - 1.0)
    worst_single_fill_ps = round(min(single_fill_yes_pnl, single_fill_no_pnl), 6)
    both_fill_ps = round((ask_yes_px + ask_no_px) - 1.0, 6)

    cover_floor_intact = bool(worst_single_fill_ps >= -1e-9 and sp <= 0.03 + 1e-9)
    live_cover_floor_ok = bool(cover_floor_intact and worst_single_fill_ps >= min_floor_req - 1e-9 and both_fill_ps >= min_floor_req - 1e-9)
    mode_lbl = "LP_2A_COVER_FLOOR_COMPLETE_SET" if cover_floor_intact else "LP_2A_UNHEDGED_MIDBOOK_SHADOW"
    opp_cls = OpportunityClass.CLASS_B.value if cover_floor_intact else OpportunityClass.CLASS_C.value

    unit_cap_ps = min(1.0, max(0.01, bid_yes_px + bid_no_px)) if q_mode_u == "DUAL_BUY" else 1.0
    cap_req = round(min_sz * unit_cap_ps, 4)  # `$0.98` (Dual-BUY) or `$1.00` (Split-Sell) per share pair
    lp_day = float(daily_pool_usd) * (our_q / max(our_q, q_pool_ub + our_q))
    hold_day = (cap_req * HOLDING_REWARDS_APY / 365.0) if holding_rewards_enabled else 0.0
    tot_day = lp_day + hold_day
    yld_d = tot_day / max(1.0, cap_req)
    vel_hr = (yld_d / 24.0) * 10_000.0
    alpha_q_fac = round(our_q / max(1e-9, min_sz), 6)
    k_eff_val = round(q_pool_ub / max(1e-9, alpha_q_fac), 4) if alpha_q_fac > 0.0 else 0.0

    def _scale_cs(nav: float) -> float:
        # 25% box/complete-set per-market cap on reconciled NAV
        mkt_cap = 0.25 * nav
        if mkt_cap < cap_req:
            return 0.0
        mult = max(1, int(math.floor(mkt_cap / cap_req)))
        q_s = our_q * mult
        return round(
            float(daily_pool_usd) * (q_s / max(q_s, q_pool_ub + q_s)) + hold_day * mult,
            4,
        )

    scaled_live_cs = _scale_cs(LIVE_RECONCILED_NAV_USD)
    _yw3_cs = (
        sum(
            max(0.0, _safe_finite_float(lvl[1] if isinstance(lvl, (tuple, list)) else getattr(lvl, "size", 0.0), 0.0))
            for lvl in (yes_book.bids or ())
            if _safe_finite_float(lvl[0] if isinstance(lvl, (tuple, list)) else getattr(lvl, "price", 0.0), 0.0) >= float(yes_book.best_bid) - 0.0301
        )
        if yes_book.best_bid is not None
        else 0.0
    )
    _nw3_cs = (
        sum(
            max(0.0, _safe_finite_float(lvl[1] if isinstance(lvl, (tuple, list)) else getattr(lvl, "size", 0.0), 0.0))
            for lvl in (no_book.bids or ())
            if _safe_finite_float(lvl[0] if isinstance(lvl, (tuple, list)) else getattr(lvl, "price", 0.0), 0.0) >= float(no_book.best_bid) - 0.0301
        )
        if no_book.best_bid is not None
        else 0.0
    )
    min_wall_3c_cs = min(_yw3_cs, _nw3_cs)
    armor_ratio_cs = compute_lp2a_fortress_armor_ratio(min_wall_3c_cs, vol24_val)
    dyn_pfill_cs = compute_lp2a_dynamic_p_fill_scratch(
        min_bid_wall_3c_shares=min_wall_3c_cs,
        volume_24hr=vol24_val,
        tte_hours=tte_clean,
        market_liquidity_usd=liq_clean,
        market_age_hours=age_clean,
    )
    comp_score_cs = compute_lp2a_composite_rank_score(
        scaled_daily_lp_plus_hold_usd=(scaled_live_cs if scaled_live_cs > 0.0 else tot_day),
        daily_pool_usd=pool_f,
        holding_reward_usd_per_day=hold_day,
        volume_24hr=vol24_val,
        worst_case_single_fill_pnl_per_share=worst_single_fill_ps,
        min_bid_wall_3c_shares=min_wall_3c_cs,
        midpoint=mid,
        market_liquidity_usd=liq_clean,
        market_age_hours=age_clean,
    )

    return LPRewardEvaluation(
        market_id=str(market_id),
        condition_id=str(condition_id),
        mode=mode_lbl,
        opportunity_class=opp_cls,
        live_riskless_eligible=live_cover_floor_ok,
        daily_pool_usd=round(pool_f, 4),
        rewards_min_size=min_sz,
        rewards_max_spread_cents=max_sp_c_f,
        midpoint=round(mid, 6),
        spread=round(sp, 6),
        competing_pool_q_upper_bound=q_pool_ub,
        our_quote_shares=min_sz,
        capital_required_usd=cap_req,
        our_q_min_score=our_q,
        conservative_lp_reward_usd_per_day=round(lp_day, 6),
        holding_reward_usd_per_day=round(hold_day, 6),
        total_yield_usd_per_day=round(tot_day, 6),
        yield_per_dollar_day=round(yld_d, 6),
        velocity_bps_per_hr=round(vel_hr, 2),
        worst_case_single_fill_pnl_per_share=worst_single_fill_ps,
        both_fill_pnl_per_share=both_fill_ps,
        recommended_bid_px=bid_yes_px,
        recommended_ask_px=round(ask_yes_px, 4),
        recommended_ask_no_px=round(ask_no_px, 4),
        fee_rate_bps=fee_bps_val,
        volume_24hr=round(vol24_val, 2),
        composite_rank_score=comp_score_cs,
        recommended_bid_no_px=bid_no_px,
        alpha_q_factor=alpha_q_fac,
        k_eff=k_eff_val,
        fortress_armor_ratio=armor_ratio_cs,
        dynamic_p_fill_scratch=dyn_pfill_cs,
        market_liquidity_usd=liq_clean,
        market_age_hours=age_clean,
        scaled_daily_usd_at_49_nav=_scale_cs(49.12),
        scaled_daily_usd_at_150_nav=_scale_cs(150.0),
        scaled_daily_usd_at_264_live_nav=scaled_live_cs,
        scaled_daily_usd_at_500_nav=_scale_cs(500.0),
        policy_note=(
            (
                f"Live cover-floor eligible (`LP_2A_COVER_FLOOR_COMPLETE_SET`, `CLASS_B`): "
                f"1-leg unwind floor={worst_single_fill_ps:+.4f}/sh >= +{min_floor_req:.4f}/sh, "
                f"2-leg fill={both_fill_ps:+.4f}/sh, armor={armor_ratio_cs:.3f}, p_scr={dyn_pfill_cs:.3f}, rank={comp_score_cs:.4f}."
            )
            if live_cover_floor_ok
            else (
                "Shadow-only under `RISKLESS_PAA` (`UNHEDGED_MIDBOOK_CLOB_REWARDS`); "
                f"1-leg unwind floor={worst_single_fill_ps:+.4f}/sh, 2-leg fill={both_fill_ps:+.4f}/sh, "
                f"armor={armor_ratio_cs:.3f}, p_scr={dyn_pfill_cs:.3f}."
            )
        ),
    )


def compute_equity_adaptive_lp2a_limits(
    reconciled_nav_usd: float,
    cfg: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Dominus v12.4 Deterministic Equity-Adaptive `LP_2A` Scaling Schedule:
      Pure, fail-closed progression from current `$211` live bankroll (`8` slots / `$25` cap)
      through `q_min = 50 / 100 / 200` reward pools up to `$2,200+` NAV (`28` slots / `$230` cap),
      strictly respecting:
        - `D-007` correlated cluster/event concentration ceiling (`<= 15.0%` NAV),
        - Single-slot concentration ceiling (`<= 12.5%` NAV on every adaptive step-up),
        - Total `LP_2A` allocation ceiling (`<= 75.0%` NAV),
        - Never downgrading below configured `cfg` base minimums when `NAV < $280`,
        - Explicit opt-out via `cfg.get("v8_lp_2a_enable_equity_adaptive_scaling", True)`
          (defaulting to `True` in code — no new key required in `polymarket_strategy_and_risk.json`).
    """
    if isinstance(reconciled_nav_usd, bool):
        nav = 0.0
    else:
        nav = max(0.0, _safe_finite_float(reconciled_nav_usd, 0.0))

    cfg_map = cfg if isinstance(cfg, Mapping) else {}
    raw_en = cfg_map.get("v8_lp_2a_enable_equity_adaptive_scaling", True)
    adaptive_enabled = bool(raw_en) if raw_en is not None else True

    raw_slots = cfg_map.get("v8_lp_2a_max_concurrent_slots")
    cfg_slots = (
        max(1, int(_safe_finite_float(raw_slots, 8.0)))
        if (raw_slots is not None and not isinstance(raw_slots, bool))
        else 8
    )

    raw_slot_usd = cfg_map.get("v8_lp_2a_max_slot_usd")
    if raw_slot_usd is not None and not isinstance(raw_slot_usd, bool):
        _slot_f = _safe_finite_float(raw_slot_usd, 25.0)
        cfg_slot_usd = max(5.0, _slot_f) if _slot_f > 0.0 else 25.0
    else:
        cfg_slot_usd = 25.0

    raw_tot_pct = cfg_map.get("v8_lp_2a_max_total_nav_pct")
    cfg_tot_pct = (
        min(0.75, max(0.05, _safe_finite_float(raw_tot_pct, 0.75)))
        if (raw_tot_pct is not None and not isinstance(raw_tot_pct, bool))
        else 0.75
    )

    raw_cl_pct = cfg_map.get("v8_lp_2a_max_cluster_nav_pct")
    cfg_cl_pct = (
        min(0.15, max(0.05, _safe_finite_float(raw_cl_pct, 0.15)))
        if (raw_cl_pct is not None and not isinstance(raw_cl_pct, bool))
        else 0.15
    )

    raw_scr = cfg_map.get("v8_lp_2a_max_scratch_loss_usd")
    cfg_scratch = (
        max(0.0, min(25.0, _safe_finite_float(raw_scr, 1.00)))
        if (raw_scr is not None and not isinstance(raw_scr, bool))
        else 1.00
    )

    raw_cands = cfg_map.get("v8_lp_2a_max_candidates")
    cfg_cands = (
        max(1, min(120, int(_safe_finite_float(raw_cands, 35.0))))
        if (raw_cands is not None and not isinstance(raw_cands, bool))
        else 35
    )

    base_eff_qmin = max(26.0, round(cfg_slot_usd * 1.04, 2))
    base_payload_bytes = 65_536

    if not adaptive_enabled:
        tier_name = "BASE_STATIC"
        eff_slots = cfg_slots
        eff_slot_usd = round(cfg_slot_usd, 2)
        eff_qmin = round(base_eff_qmin, 2)
        eff_cands = cfg_cands
        eff_payload_bytes = base_payload_bytes
        eff_scratch = round(cfg_scratch, 2)
    elif nav < 280.0:
        tier_name = "BASE_LT_280"
        eff_slots = cfg_slots
        eff_slot_usd = round(cfg_slot_usd, 2)
        eff_qmin = round(base_eff_qmin, 2)
        eff_cands = cfg_cands
        eff_payload_bytes = base_payload_bytes
        eff_scratch = round(max(cfg_scratch, min(25.0, round(eff_slot_usd * 0.035, 2))), 2) if cfg_scratch > 0.0 else 0.0
    else:
        if nav >= 5000.0:
            tier_name, t_slots, t_slot_usd, t_qmin, t_cands, t_bytes = (
                "STAGE6_QMIN350_5000", 36, 420.0, 350.0, 120, 327_680
            )
        elif nav >= 2200.0:
            tier_name, t_slots, t_slot_usd, t_qmin, t_cands, t_bytes = (
                "STAGE5_QMIN200_2200", 28, 230.0, 210.0, 100, 262_144
            )
        elif nav >= 950.0:
            tier_name, t_slots, t_slot_usd, t_qmin, t_cands, t_bytes = (
                "STAGE4_QMIN100_950", 18, 115.0, 110.0, 80, 196_608
            )
        elif nav >= 480.0:
            tier_name, t_slots, t_slot_usd, t_qmin, t_cands, t_bytes = (
                "STAGE3_QMIN50_480", 12, 60.0, 60.0, 65, 160_000
            )
        elif nav >= 350.0:
            tier_name, t_slots, t_slot_usd, t_qmin, t_cands, t_bytes = (
                "STAGE2_350", 10, 40.0, 44.0, 55, 131_072
            )
        else:
            tier_name, t_slots, t_slot_usd, t_qmin, t_cands, t_bytes = (
                "STAGE1_280", 9, 35.0, 38.0, 45, 98_304
            )
        # Adaptive step-up strictly honors <= 12.5% single-slot cap AND <= D-007 cluster cap
        max_adaptive_slot = min(round(nav * 0.125, 2), round(nav * cfg_cl_pct, 2))
        eff_slots = max(cfg_slots, t_slots)
        eff_slot_usd = round(max(cfg_slot_usd, min(t_slot_usd, max_adaptive_slot)), 2)
        eff_qmin = round(max(base_eff_qmin, min(t_qmin, round(eff_slot_usd * 1.15, 2))), 2)
        eff_cands = max(cfg_cands, t_cands)
        eff_payload_bytes = max(base_payload_bytes, t_bytes)
        eff_scratch = round(max(cfg_scratch, min(25.0, round(eff_slot_usd * 0.035, 2))), 2) if cfg_scratch > 0.0 else 0.0

    return {
        "tier_name": tier_name,
        "adaptive_enabled": adaptive_enabled,
        "reconciled_nav_usd": round(nav, 4),
        "max_slots": int(eff_slots),
        "max_slot_usd": float(eff_slot_usd),
        "eff_max_qmin": float(eff_qmin),
        "max_candidates": int(eff_cands),
        "max_payload_bytes": int(eff_payload_bytes),
        "max_scratch_usd": float(eff_scratch),
        "max_total_nav_pct": round(cfg_tot_pct, 4),
        "max_cluster_nav_pct": round(cfg_cl_pct, 4),
        "max_total_usd": round(nav * cfg_tot_pct, 2),
        "max_cluster_usd": round(nav * cfg_cl_pct, 2),
    }


def allocate_concave_lp2a_portfolio(
    pools: Sequence[Mapping[str, Any]],
    *,
    max_slots: int = 4,
    max_slot_usd: float = 25.0,
    max_total_usd: float = 131.97,
    max_cluster_usd: float = 39.59,
    max_scratch_usd: float = 1.50,
    existing_cluster_usd: Optional[Mapping[str, float]] = None,
    existing_slots_used: int = 0,
    p_fill_scratch_default: float = 0.08,
    full_portfolio_budget_usd: Optional[float] = None,
) -> Dict[str, Any]:
    """
    v11.2 / v12.3 KKT Concave Multi-Pool Portfolio Allocator for `LP_2A`:
      Solves `argmax sum_i [Pool_i * q_i / (K_i + q_i) - c_scr_i * q_i]` where `K_i = C_i / alpha_i`,
      subject to:
        - `<= max_slots` concurrent active pools (scaled up to `8` at `75%` NAV in v12.3),
        - `q_i in {0} U [q_min_i, u_i]` with `q_i * unit_cost_i <= max_slot_usd` (`<= $25.00`),
        - `sum_i q_i * unit_cost_i <= max_total_usd` (`<= 75%` NAV & deployable cash),
        - `sum_{i in cluster c} q_i * unit_cost_i <= max_cluster_usd` (`<= 15%` NAV per `D-007`),
        - `sum_{i in event e} q_i * unit_cost_i <= event_rem_usd` (shared `D-007` per-event cap across sibling brackets),
        - `q_i * max(0, -worst_1leg_i) <= max_scratch_usd` (`<= $1.00`).
    v12.3 Fortress Volume-Armor upgrade:
      - When volume/wall/liquidity/age/TTE armor telemetry is supplied on a pool dict, computes
        `fortress_armor_ratio` and `dynamic_p_fill_scratch` and applies an adverse sweep/tail-gap
        cost floor `max(max(0, -fl_ps), sweep_adv_ps)` so high-turnover headline or thin-liquidity/fresh
        pools carry honest scratch drag even when their static pre-sweep floor `fl_ps >= 0`.
      - Hardened against `NaN`/`inf`/missing inputs on every field; expands `prune_cap` to `min(28, max(18, rem_slots * 3))`
        for `rem_slots > 4` with event+cluster diverse pruning and 1-swap slot-backfill refinement.
    """
    from itertools import combinations as _comb

    max_slots_i = max(0, int(_safe_finite_float(max_slots, 0.0)))
    ex_slots_i = max(0, int(_safe_finite_float(existing_slots_used, 0.0)))
    rem_slots = max(0, max_slots_i - ex_slots_i)
    tot_cap = max(0.0, _safe_finite_float(max_total_usd, 0.0))
    slot_cap = max(0.0, _safe_finite_float(max_slot_usd, 0.0))
    cl_cap = max(0.0, _safe_finite_float(max_cluster_usd, 0.0))
    scr_cap = max(0.0, _safe_finite_float(max_scratch_usd, 0.0))
    p_def = max(0.0, min(1.0, _safe_finite_float(p_fill_scratch_default, 0.08)))
    full_bud = _safe_finite_float(full_portfolio_budget_usd, -1.0) if full_portfolio_budget_usd is not None else -1.0
    ex_cl = {
        str(k): max(0.0, _safe_finite_float(v, 0.0))
        for k, v in (existing_cluster_usd or {}).items()
        if str(k)
    }

    if rem_slots <= 0 or tot_cap < 5.0 or slot_cap < 5.0:
        return {
            "allocations": [],
            "by_market_id": {},
            "total_expected_net_usd_day": 0.0,
            "total_allocated_usd": 0.0,
            "slots_allocated": 0,
        }

    items: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    for p in pools:
        if not isinstance(p, Mapping):
            continue
        mid = str(p.get("market_id") or p.get("pool_id") or p.get("id") or "").strip()
        if not mid or mid in seen_ids:
            continue
        # Fail closed on any explicitly supplied non-finite / corrupted numeric field
        # (prevents e.g. `k_eff=inf` silently falling back to `k_i=0` = fake 100% pool share!).
        _corrupt_pool = False
        for _crit_k in (
            "daily_pool_usd",
            "k_eff",
            "alpha_q_factor",
            "competing_pool_q_upper_bound",
            "our_q_min_score",
            "min_shares",
            "rewards_min_size",
            "unit_cost_usd",
            "worst_case_single_fill_pnl_per_share",
            "worst_1leg_ps",
            "p_fill_scratch",
            "dynamic_p_fill_scratch",
            "fortress_armor_ratio",
            "event_rem_usd",
            "max_depth_shares",
        ):
            _cv = p.get(_crit_k)
            if _cv is not None:
                if isinstance(_cv, bool):
                    _corrupt_pool = True
                    break
                try:
                    if not math.isfinite(float(_cv)):
                        _corrupt_pool = True
                        break
                except (TypeError, ValueError):
                    _corrupt_pool = True
                    break
        if _corrupt_pool:
            continue
        pool_day = _safe_finite_float(p.get("daily_pool_usd"), 0.0)
        if pool_day <= 0.0:
            continue
        alpha_f = max(0.0, _safe_finite_float(p.get("alpha_q_factor"), 0.0))
        comp_q = max(0.0, _safe_finite_float(p.get("competing_pool_q_upper_bound"), 0.0))
        k_eff_raw = _safe_finite_float(p.get("k_eff"), -1.0) if p.get("k_eff") is not None else -1.0
        if k_eff_raw >= 0.0:
            k_i = k_eff_raw
        elif alpha_f > 1e-6:
            k_i = comp_q / alpha_f
        else:
            q_sc = max(0.0, _safe_finite_float(p.get("our_q_min_score"), 0.0))
            q_sh_hint = max(1.0, _safe_finite_float(p.get("our_quote_shares") or p.get("rewards_min_size"), 5.0))
            eff_a = q_sc / q_sh_hint if q_sc > 0.0 else 1.0
            k_i = comp_q / max(1e-6, eff_a)
        if not math.isfinite(k_i) or k_i < 0.0:
            continue

        raw_min_sz = _safe_finite_float(p.get("min_shares") if p.get("min_shares") is not None else p.get("rewards_min_size"), 5.0)
        if raw_min_sz <= 0.0:
            raw_min_sz = 5.0
        q_min = max(5, int(math.ceil(raw_min_sz - 1e-9)))

        unit_cost = _safe_finite_float(p.get("unit_cost_usd"), 0.0)
        if unit_cost <= 0.0:
            by_p = _safe_finite_float(p.get("bid_yes_px"), 0.0)
            bn_p = _safe_finite_float(p.get("bid_no_px"), 0.0)
            if by_p > 0.0 and bn_p > 0.0 and (by_p + bn_p) <= 1.0:
                unit_cost = by_p + bn_p
            else:
                unit_cost = 1.0
        unit_cost = max(0.50, min(1.0, unit_cost))

        fl_raw_val = (
            p.get("worst_case_single_fill_pnl_per_share")
            if p.get("worst_case_single_fill_pnl_per_share") is not None
            else p.get("worst_1leg_ps")
        )
        fl_ps = _safe_finite_float(fl_raw_val, 0.0)

        # v12.3 Fortress Volume-Armor & Dynamic Scratch Hazard resolution
        has_wall_pair = (p.get("yes_bid_wall_3c") is not None and p.get("no_bid_wall_3c") is not None)
        wall_opt: Optional[float] = None
        if p.get("min_bid_wall_3c_shares") is not None:
            _w_tmp = _safe_finite_float(p.get("min_bid_wall_3c_shares"), -1.0)
            if _w_tmp >= 0.0:
                wall_opt = _w_tmp
        elif has_wall_pair:
            _wy_tmp = _safe_finite_float(p.get("yes_bid_wall_3c"), -1.0)
            _wn_tmp = _safe_finite_float(p.get("no_bid_wall_3c"), -1.0)
            if _wy_tmp >= 0.0 and _wn_tmp >= 0.0:
                wall_opt = min(_wy_tmp, _wn_tmp)
        has_vol = ("volume_24hr" in p and p.get("volume_24hr") is not None)
        vol_opt = max(0.0, _safe_finite_float(p.get("volume_24hr"), 0.0)) if has_vol else 0.0
        tte_raw = p.get("tte_hours")
        tte_opt = _safe_finite_float(tte_raw, -1.0) if tte_raw is not None else -1.0
        tte_clean = tte_opt if tte_opt >= 0.0 else None
        liq_raw = p.get("market_liquidity_usd") if p.get("market_liquidity_usd") is not None else p.get("liquidity_usd")
        liq_opt = _safe_finite_float(liq_raw, -1.0) if liq_raw is not None else -1.0
        liq_clean = liq_opt if liq_opt > 0.0 else None
        age_raw = p.get("market_age_hours")
        age_opt = _safe_finite_float(age_raw, -1.0) if age_raw is not None else -1.0
        age_clean = age_opt if age_opt >= 0.0 else None
        explicit_ratio = _safe_finite_float(p.get("fortress_armor_ratio"), -1.0) if p.get("fortress_armor_ratio") is not None else -1.0
        explicit_dyn_pf = _safe_finite_float(p.get("dynamic_p_fill_scratch"), -1.0) if p.get("dynamic_p_fill_scratch") is not None else -1.0

        has_armor_telemetry = bool(
            wall_opt is not None
            or has_vol
            or explicit_ratio >= 0.0
            or explicit_dyn_pf >= 0.0
            or liq_clean is not None
            or age_clean is not None
            or tte_clean is not None
        )
        base_pf = max(0.0, min(1.0, _safe_finite_float(p.get("p_fill_scratch"), p_def))) if p.get("p_fill_scratch") is not None else p_def
        if has_armor_telemetry:
            if explicit_ratio >= 0.0:
                armor_ratio_i = round(min(100.0, explicit_ratio), 6)
            else:
                armor_ratio_i = compute_lp2a_fortress_armor_ratio(
                    wall_opt if wall_opt is not None else 500.0,
                    vol_opt,
                )
            if explicit_dyn_pf >= 0.0:
                p_fill = max(0.0, min(1.0, explicit_dyn_pf))
            else:
                p_fill = compute_lp2a_dynamic_p_fill_scratch(
                    min_bid_wall_3c_shares=wall_opt,
                    volume_24hr=vol_opt,
                    base_p_fill_scratch=base_pf,
                    tte_hours=tte_clean,
                    market_liquidity_usd=liq_clean,
                    market_age_hours=age_clean,
                )
            # Adverse-sweep / tail-gap cost floor ensures high-turnover headline & thin-liquidity/fresh
            # pools carry real scratch drag even when static pre-sweep `fl_ps >= 0` (fixes #7 Bug 3a).
            # v12.9 Fee-Exact Scratch Cost: include Polymarket parabolic taker unwind fee `rate * (m*(1-m))^exp`
            # so 5%-fee mid-book markets (e.g. $0.50 -> +$0.0125/sh unwind fee) face honest net-of-fee EV!
            _fee_r_kkt = max(0.0, min(0.15, _safe_finite_float(p.get("fee_rate"), 0.0)))
            _fee_e_kkt = max(1.0, min(3.0, _safe_finite_float(p.get("fee_exponent"), 1.0)))
            _mid_kkt = _safe_finite_float(p.get("midpoint"), 0.5)
            if not (0.01 <= _mid_kkt <= 0.99):
                _mid_kkt = 0.5
            _taker_unwind_fee_ps = (
                _fee_r_kkt * ((_mid_kkt * (1.0 - _mid_kkt)) ** _fee_e_kkt)
                if _fee_r_kkt > 0.0
                else 0.0
            )
            sweep_adv_ps = max(0.010, min(0.035, 0.015 * ((0.50 / max(0.02, armor_ratio_i)) ** 0.25)))
            if liq_clean is not None and liq_clean < 1500.0:
                sweep_adv_ps *= 1.0 + 0.80 * ((1500.0 - liq_clean) / 1500.0)
            if age_clean is not None and age_clean < 48.0:
                sweep_adv_ps *= 1.0 + 0.50 * ((48.0 - age_clean) / 48.0)
            sweep_adv_ps = min(0.095, sweep_adv_ps + _taker_unwind_fee_ps)
            c_scr = p_fill * max(max(0.0, -fl_ps), sweep_adv_ps)
        else:
            armor_ratio_i = 0.0
            p_fill = base_pf
            _fee_r_leg = max(0.0, min(0.15, _safe_finite_float(p.get("fee_rate"), 0.0)))
            _fee_e_leg = max(1.0, min(3.0, _safe_finite_float(p.get("fee_exponent"), 1.0)))
            _mid_leg = _safe_finite_float(p.get("midpoint"), 0.5)
            if not (0.01 <= _mid_leg <= 0.99):
                _mid_leg = 0.5
            _fee_leg_ps = (
                _fee_r_leg * ((_mid_leg * (1.0 - _mid_leg)) ** _fee_e_leg)
                if _fee_r_leg > 0.0
                else 0.0
            )
            c_scr = p_fill * (max(0.0, -fl_ps) + _fee_leg_ps)

        cl_key = str(p.get("cluster_key") or "").strip()
        cl_rem = max(0.0, cl_cap - ex_cl.get(cl_key, 0.0)) if cl_key else slot_cap
        ev_key = str(p.get("event_id") or "").strip()
        if p.get("event_rem_usd") is not None:
            ev_rem = max(0.0, _safe_finite_float(p.get("event_rem_usd"), 0.0))
        else:
            ev_rem = (cl_cap if (ev_key and cl_cap > 0.0) else slot_cap)
        if p.get("max_depth_shares") is not None:
            dp_raw = _safe_finite_float(p.get("max_depth_shares"), -1.0)
            if dp_raw < 0.0:
                continue
            dp_sh = int(math.floor(min(1_000_000.0, dp_raw)))
        else:
            dp_sh = 10_000

        # PCL-038: Only apply legacy fair-share lean cap on micro (<$20) slot caps so KKT's
        # exact concave Lagrangian + scr_sh_cap (<=max_scratch_usd) + D-007 cluster cap can
        # allocate up to full slot_cap ($25 BASE, $35 Stage-1, $60+ Stage-3+) on top Fortresses
        # instead of crushing every slot into a flat [20, 22] share band.
        eff_slot_cap_i = slot_cap
        if max_slots_i >= 5 and full_bud > 0.0 and slot_cap < 20.0:
            fair_share_usd = full_bud / float(max(1, max_slots_i))
            eff_slot_cap_i = min(slot_cap, max(float(q_min) * unit_cost + 2.0, fair_share_usd))
        slot_sh_cap = int(math.floor((eff_slot_cap_i + 1e-9) / unit_cost))
        tot_sh_cap = int(math.floor((tot_cap + 1e-9) / unit_cost))
        cl_sh_cap = int(math.floor((cl_rem + 1e-9) / unit_cost)) if cl_key else slot_sh_cap
        ev_sh_cap = int(math.floor((max(0.0, ev_rem) + 1e-9) / unit_cost))
        # Phase 0 P0-1: Always enforce max_scratch_usd against realistic post-sweep adverse loss
        # on DUAL_BUY Fortress pools (unit_cost < 0.995) whose static pre-sweep floor is ~$0.00/sh.
        _eff_scr_ps = max(
            abs(min(0.0, fl_ps)),
            sweep_adv_ps if (has_armor_telemetry and fl_ps <= 1e-6 and unit_cost < 0.995) else 0.0,
        )
        if _eff_scr_ps > 1e-6:
            scr_sh_cap = int(math.floor((scr_cap + 1e-9) / _eff_scr_ps)) if scr_cap > 0.0 else 0
        else:
            scr_sh_cap = slot_sh_cap
        u_i = min(slot_sh_cap, tot_sh_cap, cl_sh_cap, ev_sh_cap, scr_sh_cap, dp_sh)
        if u_i < q_min:
            continue

        def _net_ev_at(q_sh: int, _pool: float = pool_day, _k: float = k_i, _cs: float = c_scr) -> float:
            if q_sh <= 0:
                return 0.0
            lp = _pool * (float(q_sh) / max(1e-9, _k + float(q_sh)))
            return lp - (_cs * float(q_sh))

        # Best standalone EV for pre-filtering when > prune_cap pools (including concave interior peak q*)
        best_solo_ev = max(_net_ev_at(q_min), _net_ev_at(u_i))
        if c_scr > 1e-12 and pool_day > 0.0 and k_i > 0.0:
            q_star = math.sqrt((pool_day * k_i) / c_scr) - k_i
            if math.isfinite(q_star) and q_min < q_star < u_i:
                q_fl = max(q_min, min(u_i, int(math.floor(q_star))))
                q_cl = max(q_min, min(u_i, int(math.ceil(q_star))))
                best_solo_ev = max(best_solo_ev, _net_ev_at(q_fl), _net_ev_at(q_cl))
        if not math.isfinite(best_solo_ev) or best_solo_ev <= 0.0:
            continue
        seen_ids.add(mid)
        items.append(
            {
                "market_id": mid,
                "event_id": ev_key,
                "daily_pool_usd": pool_day,
                "k_eff": k_i,
                "pk_prod": pool_day * k_i,
                "q_min": q_min,
                "u_i": u_i,
                "unit_cost": unit_cost,
                "c_scr": c_scr,
                "fortress_armor_ratio": armor_ratio_i,
                "dynamic_p_fill_scratch": round(p_fill, 6),
                "cluster_key": cl_key,
                "cl_rem": cl_rem,
                "ev_rem": ev_rem,
                "best_solo_ev": best_solo_ev,
                "ev_per_min_usd": best_solo_ev / max(1.0, float(q_min) * unit_cost),
                "net_fn": _net_ev_at,
            }
        )

    if not items:
        return {
            "allocations": [],
            "by_market_id": {},
            "total_expected_net_usd_day": 0.0,
            "total_allocated_usd": 0.0,
            "slots_allocated": 0,
        }

    # v12.4 Bound search up to 80 pools (keeping exact 10-pool cap for rem_slots <= 4 legacy parity)
    prune_cap = 10 if rem_slots <= 4 else min(80, max(28, rem_slots * 4))
    if len(items) > prune_cap:
        by_solo = sorted(items, key=lambda it: (-it["best_solo_ev"], it["market_id"]))
        by_dens = sorted(items, key=lambda it: (-it["ev_per_min_usd"], it["market_id"]))
        kept: List[Dict[str, Any]] = []
        kept_ids: set[str] = set()
        cl_kept_counts: Dict[str, int] = {}
        ev_kept_counts: Dict[str, int] = {}

        def _try_keep(it_c: Dict[str, Any], max_per_group: int) -> bool:
            if it_c["market_id"] in kept_ids:
                return False
            ck = it_c["cluster_key"]
            ek = it_c["event_id"]
            min_slot_cost = max(1.0, float(it_c["q_min"]) * float(it_c["unit_cost"]))
            if ck:
                cl_limit = max(1, min(max_per_group, int(math.floor((float(it_c["cl_rem"]) + 1e-6) / min_slot_cost))))
                if cl_kept_counts.get(ck, 0) >= cl_limit:
                    return False
            if ek:
                ev_limit = max(1, min(max_per_group, int(math.floor((float(it_c["ev_rem"]) + 1e-6) / min_slot_cost))))
                if ev_kept_counts.get(ek, 0) >= ev_limit:
                    return False
            if ck:
                cl_kept_counts[ck] = cl_kept_counts.get(ck, 0) + 1
            if ek:
                ev_kept_counts[ek] = ev_kept_counts.get(ek, 0) + 1
            kept.append(it_c)
            kept_ids.add(it_c["market_id"])
            return True

        solo_quota = prune_cap if rem_slots <= 4 else max(1, int(prune_cap * 0.70))
        grp_cap = 2 if rem_slots <= 4 else 3
        for it in by_solo:
            if len(kept) >= solo_quota:
                break
            _try_keep(it, grp_cap)
        if len(kept) < prune_cap:
            for it in by_dens:
                if len(kept) >= prune_cap:
                    break
                _try_keep(it, grp_cap)
        if len(kept) < prune_cap:
            for it in by_solo:
                if it["market_id"] in kept_ids:
                    continue
                kept.append(it)
                kept_ids.add(it["market_id"])
                if len(kept) >= prune_cap:
                    break
        items = kept

    # Pre-extract flat parallel arrays once for zero-overhead Lagrange KKT bisection
    n_pool = len(items)
    _pool_a = [float(it["daily_pool_usd"]) for it in items]
    _k_a = [float(it["k_eff"]) for it in items]
    _pk_a = [float(it["pk_prod"]) for it in items]
    _qmin_a = [int(it["q_min"]) for it in items]
    _u_a = [int(it["u_i"]) for it in items]
    _uc_a = [float(it["unit_cost"]) for it in items]
    _c_a = [float(it["c_scr"]) for it in items]
    _ck_a = [str(it["cluster_key"]) for it in items]
    _ek_a = [str(it["event_id"]) for it in items]
    _clrem_a = [float(it["cl_rem"]) for it in items]
    _evrem_a = [float(it["ev_rem"]) for it in items]
    _minusd_a = [float(it["q_min"]) * float(it["unit_cost"]) for it in items]
    _evdens_a = [float(it["ev_per_min_usd"]) for it in items]
    _sqrt = math.sqrt
    _floor = math.floor

    def _solve_subset(sub_idxs: Tuple[int, ...]) -> Optional[Tuple[float, List[int]]]:
        """
        v12.4 Exact Lagrange Multiplier Bisection + Discrete Heap Residual Top-Up:
          Solves `q_i*(lam) = clip(sqrt(Pool_i * K_i / (c_scr_i + lam * uc_i)) - K_i, q_min_i, u_i)`
          with nested shared cluster/event projection and exact `heapq` discrete marginal-utility
          residual top-up (`O(|S| log |S|)` instead of `O(budget * |S|)` 1-share scanning).
        """
        sub_n = len(sub_idxs)
        if sub_n == 0:
            return 0.0, []

        min_tot_usd = 0.0
        cl_used: Dict[str, float] = {}
        cl_cap_sub: Dict[str, float] = {}
        cl_groups: Dict[str, List[int]] = {}
        ev_used: Dict[str, float] = {}
        ev_cap_sub: Dict[str, float] = {}
        ev_groups: Dict[str, List[int]] = {}

        for pos, idx in enumerate(sub_idxs):
            min_usd_i = _minusd_a[idx]
            min_tot_usd += min_usd_i
            if min_tot_usd > tot_cap + 1e-6:
                return None
            ck = _ck_a[idx]
            if ck:
                cap_c = _clrem_a[idx]
                prev_c = cl_cap_sub.get(ck)
                if prev_c is not None and prev_c < cap_c:
                    cap_c = prev_c
                cl_cap_sub[ck] = cap_c
                nu_c = cl_used.get(ck, 0.0) + min_usd_i
                if nu_c > cap_c + 1e-6:
                    return None
                cl_used[ck] = nu_c
                grp_c = cl_groups.get(ck)
                if grp_c is None:
                    cl_groups[ck] = [pos]
                else:
                    grp_c.append(pos)
            ek = _ek_a[idx]
            if ek:
                cap_e = _evrem_a[idx]
                prev_e = ev_cap_sub.get(ek)
                if prev_e is not None and prev_e < cap_e:
                    cap_e = prev_e
                ev_cap_sub[ek] = cap_e
                nu_e = ev_used.get(ek, 0.0) + min_usd_i
                if nu_e > cap_e + 1e-6:
                    return None
                ev_used[ek] = nu_e
                grp_e = ev_groups.get(ek)
                if grp_e is None:
                    ev_groups[ek] = [pos]
                else:
                    grp_e.append(pos)

        shared_groups: List[Tuple[List[int], float]] = []
        n_sh_cl = 0
        for ck, grp in cl_groups.items():
            if len(grp) > 1:
                shared_groups.append((grp, cl_cap_sub[ck]))
                n_sh_cl += 1
        n_sh_ev = 0
        for ek, grp in ev_groups.items():
            if len(grp) > 1:
                shared_groups.append((grp, ev_cap_sub[ek]))
                n_sh_ev += 1
        has_shared = bool(shared_groups)
        proj_passes = 2 if (n_sh_cl > 0 and n_sh_ev > 0) else 1

        s_pool = [_pool_a[i] for i in sub_idxs]
        s_k = [_k_a[i] for i in sub_idxs]
        s_pk = [_pk_a[i] for i in sub_idxs]
        s_qm = [_qmin_a[i] for i in sub_idxs]
        s_u = [_u_a[i] for i in sub_idxs]
        s_uc = [_uc_a[i] for i in sub_idxs]
        s_c = [_c_a[i] for i in sub_idxs]

        # Step 1: Evaluate unconstrained-by-total-budget continuous KKT (lam = 0.0)
        q_cont = [0.0] * sub_n
        cost0 = 0.0
        for p in range(sub_n):
            kv = s_k[p]
            if kv <= 1e-12:
                qv = float(s_qm[p])
            else:
                cv = s_c[p]
                if cv <= 1e-18:
                    qv = float(s_u[p])
                else:
                    qv = _sqrt(s_pk[p] / cv) - kv
                    if qv < s_qm[p]:
                        qv = float(s_qm[p])
                    elif qv > s_u[p]:
                        qv = float(s_u[p])
            q_cont[p] = qv
            cost0 += qv * s_uc[p]

        if has_shared:
            for _ in range(proj_passes):
                for grp, g_cap in shared_groups:
                    g_cost = 0.0
                    for p in grp:
                        g_cost += q_cont[p] * s_uc[p]
                    if g_cost <= g_cap + 1e-6:
                        continue
                    g_hi = 0.0
                    for p in grp:
                        kv = s_k[p]
                        if kv > 1e-12:
                            m_p = (s_pk[p] / ((kv + s_qm[p]) ** 2) - s_c[p]) / s_uc[p]
                            if m_p > g_hi:
                                g_hi = m_p
                    g_lo = 0.0
                    g_hi = max(g_hi * 1.01, 1e-9)
                    for _ in range(14):
                        g_mid = 0.5 * (g_lo + g_hi)
                        c_m = 0.0
                        for p in grp:
                            kv = s_k[p]
                            if kv <= 1e-12:
                                qv = float(s_qm[p])
                            else:
                                dn = s_c[p] + g_mid * s_uc[p]
                                if dn <= 1e-18:
                                    qv = q_cont[p]
                                else:
                                    qv = _sqrt(s_pk[p] / dn) - kv
                                    if qv < s_qm[p]:
                                        qv = float(s_qm[p])
                                    elif qv > q_cont[p]:
                                        qv = q_cont[p]
                            c_m += qv * s_uc[p]
                        if c_m > g_cap:
                            g_lo = g_mid
                        else:
                            g_hi = g_mid
                            if g_cap - c_m <= 0.5:
                                break
                    for p in grp:
                        kv = s_k[p]
                        if kv <= 1e-12:
                            q_cont[p] = float(s_qm[p])
                        else:
                            dn = s_c[p] + g_hi * s_uc[p]
                            if dn > 1e-18:
                                qv = _sqrt(s_pk[p] / dn) - kv
                                if qv < s_qm[p]:
                                    qv = float(s_qm[p])
                                elif qv > q_cont[p]:
                                    qv = q_cont[p]
                                q_cont[p] = qv
            cost0 = 0.0
            for p in range(sub_n):
                cost0 += q_cont[p] * s_uc[p]

        # Step 2: Lagrange multiplier bisection if total budget binds (18 steps max + early exit within $0.50!)
        if cost0 > tot_cap + 1e-9:
            lam_hi = 0.0
            for p in range(sub_n):
                kv = s_k[p]
                if kv > 1e-12:
                    m0 = (s_pk[p] / ((kv + s_qm[p]) ** 2) - s_c[p]) / s_uc[p]
                    if m0 > lam_hi:
                        lam_hi = m0
            lam_lo = 0.0
            lam_hi = max(lam_hi * 1.01, 1e-9)
            tol_usd = max(1.0, 0.5 * sub_n)
            for _ in range(13):
                lam_mid = 0.5 * (lam_lo + lam_hi)
                c_mid = 0.0
                if not has_shared:
                    for p in range(sub_n):
                        kv = s_k[p]
                        if kv <= 1e-12:
                            qv = float(s_qm[p])
                        else:
                            dn = s_c[p] + lam_mid * s_uc[p]
                            if dn <= 1e-18:
                                qv = float(s_u[p])
                            else:
                                qv = _sqrt(s_pk[p] / dn) - kv
                                if qv < s_qm[p]:
                                    qv = float(s_qm[p])
                                elif qv > s_u[p]:
                                    qv = float(s_u[p])
                        q_cont[p] = qv
                        c_mid += qv * s_uc[p]
                else:
                    for p in range(sub_n):
                        kv = s_k[p]
                        if kv <= 1e-12:
                            qv = float(s_qm[p])
                        else:
                            dn = s_c[p] + lam_mid * s_uc[p]
                            if dn <= 1e-18:
                                qv = float(s_u[p])
                            else:
                                qv = _sqrt(s_pk[p] / dn) - kv
                                if qv < s_qm[p]:
                                    qv = float(s_qm[p])
                                elif qv > s_u[p]:
                                    qv = float(s_u[p])
                        q_cont[p] = qv
                    for _ in range(proj_passes):
                        for grp, g_cap in shared_groups:
                            g_cost = 0.0
                            for p in grp:
                                g_cost += q_cont[p] * s_uc[p]
                            if g_cost <= g_cap + 1e-6:
                                continue
                            g_lo = lam_mid
                            g_hi = lam_hi
                            for _ in range(7):
                                g_m = 0.5 * (g_lo + g_hi)
                                cm = 0.0
                                for p in grp:
                                    kv = s_k[p]
                                    if kv <= 1e-12:
                                        qv = float(s_qm[p])
                                    else:
                                        dn = s_c[p] + g_m * s_uc[p]
                                        qv = q_cont[p] if dn <= 1e-18 else _sqrt(s_pk[p] / dn) - kv
                                        if qv < s_qm[p]:
                                            qv = float(s_qm[p])
                                        elif qv > q_cont[p]:
                                            qv = q_cont[p]
                                    cm += qv * s_uc[p]
                                if cm > g_cap:
                                    g_lo = g_m
                                else:
                                    g_hi = g_m
                                    if g_cap - cm <= 1.0:
                                        break
                            for p in grp:
                                kv = s_k[p]
                                if kv > 1e-12:
                                    dn = s_c[p] + g_hi * s_uc[p]
                                    if dn > 1e-18:
                                        qv = _sqrt(s_pk[p] / dn) - kv
                                        if qv < s_qm[p]:
                                            qv = float(s_qm[p])
                                        elif qv > q_cont[p]:
                                            qv = q_cont[p]
                                        q_cont[p] = qv
                    for p in range(sub_n):
                        c_mid += q_cont[p] * s_uc[p]
                if c_mid > tot_cap:
                    lam_lo = lam_mid
                else:
                    lam_hi = lam_mid
                    if tot_cap - c_mid <= tol_usd:
                        break
            # Final feasible evaluation at lam_hi
            for p in range(sub_n):
                kv = s_k[p]
                if kv <= 1e-12:
                    qv = float(s_qm[p])
                else:
                    dn = s_c[p] + lam_hi * s_uc[p]
                    if dn <= 1e-18:
                        qv = float(s_u[p])
                    else:
                        qv = _sqrt(s_pk[p] / dn) - kv
                        if qv < s_qm[p]:
                            qv = float(s_qm[p])
                        elif qv > s_u[p]:
                            qv = float(s_u[p])
                q_cont[p] = qv
            if has_shared:
                for _ in range(proj_passes):
                    for grp, g_cap in shared_groups:
                        g_cost = 0.0
                        for p in grp:
                            g_cost += q_cont[p] * s_uc[p]
                        if g_cost <= g_cap + 1e-6:
                            continue
                        g_lo = lam_hi
                        g_hi = max(lam_hi * 2.0, lam_hi + 1.0)
                        for p in grp:
                            kv = s_k[p]
                            if kv > 1e-12:
                                mp = (s_pk[p] / ((kv + s_qm[p]) ** 2) - s_c[p]) / s_uc[p]
                                if mp > g_hi:
                                    g_hi = mp
                        g_hi *= 1.01
                        for _ in range(9):
                            g_m = 0.5 * (g_lo + g_hi)
                            cm = 0.0
                            for p in grp:
                                kv = s_k[p]
                                if kv <= 1e-12:
                                    qv = float(s_qm[p])
                                else:
                                    dn = s_c[p] + g_m * s_uc[p]
                                    qv = q_cont[p] if dn <= 1e-18 else _sqrt(s_pk[p] / dn) - kv
                                    if qv < s_qm[p]:
                                        qv = float(s_qm[p])
                                    elif qv > q_cont[p]:
                                        qv = q_cont[p]
                                cm += qv * s_uc[p]
                            if cm > g_cap:
                                g_lo = g_m
                            else:
                                g_hi = g_m
                                if g_cap - cm <= 1.0:
                                    break
                        for p in grp:
                            kv = s_k[p]
                            if kv > 1e-12:
                                dn = s_c[p] + g_hi * s_uc[p]
                                if dn > 1e-18:
                                    qv = _sqrt(s_pk[p] / dn) - kv
                                    if qv < s_qm[p]:
                                        qv = float(s_qm[p])
                                    elif qv > q_cont[p]:
                                        qv = q_cont[p]
                                    q_cont[p] = qv

        # Step 3: Safe integer floor strictly <= continuous KKT + exact heapq discrete marginal top-up
        step_back = 2 if has_shared else 1
        qs = [0] * sub_n
        used_usd = 0.0
        cl_used_cur: Dict[str, float] = {}
        ev_used_cur: Dict[str, float] = {}
        heap: List[Tuple[float, int]] = []
        for p in range(sub_n):
            q_init = int(_floor(q_cont[p])) - step_back
            if q_init < s_qm[p]:
                q_init = s_qm[p]
            elif q_init > s_u[p]:
                q_init = s_u[p]
            qs[p] = q_init
            uc = s_uc[p]
            c_p = q_init * uc
            used_usd += c_p
            if has_shared:
                idx = sub_idxs[p]
                ck = _ck_a[idx]
                if ck:
                    cl_used_cur[ck] = cl_used_cur.get(ck, 0.0) + c_p
                ek = _ek_a[idx]
                if ek:
                    ev_used_cur[ek] = ev_used_cur.get(ek, 0.0) + c_p
            if q_init < s_u[p]:
                kv = s_k[p]
                marg = ((s_pk[p] / ((kv + q_init) * (kv + q_init + 1.0))) - s_c[p]) / uc if kv > 1e-12 else (-s_c[p] / uc)
                if marg > 1e-9:
                    heapq.heappush(heap, (-marg, p))

        if not has_shared:
            while heap:
                _, p = heapq.heappop(heap)
                uc = s_uc[p]
                if used_usd + uc > tot_cap + 1e-6:
                    continue
                q_nxt = qs[p] + 1
                qs[p] = q_nxt
                used_usd += uc
                if q_nxt < s_u[p]:
                    kv = s_k[p]
                    marg_nxt = ((s_pk[p] / ((kv + q_nxt) * (kv + q_nxt + 1.0))) - s_c[p]) / uc if kv > 1e-12 else (-s_c[p] / uc)
                    if marg_nxt > 1e-9:
                        heapq.heappush(heap, (-marg_nxt, p))
        else:
            while heap:
                _, p = heapq.heappop(heap)
                uc = s_uc[p]
                if used_usd + uc > tot_cap + 1e-6:
                    continue
                idx = sub_idxs[p]
                ck = _ck_a[idx]
                if ck and (cl_used_cur.get(ck, 0.0) + uc > cl_cap_sub[ck] + 1e-6):
                    continue
                ek = _ek_a[idx]
                if ek and (ev_used_cur.get(ek, 0.0) + uc > ev_cap_sub[ek] + 1e-6):
                    continue
                q_nxt = qs[p] + 1
                qs[p] = q_nxt
                used_usd += uc
                if ck:
                    cl_used_cur[ck] = cl_used_cur.get(ck, 0.0) + uc
                if ek:
                    ev_used_cur[ek] = ev_used_cur.get(ek, 0.0) + uc
                if q_nxt < s_u[p]:
                    kv = s_k[p]
                    marg_nxt = ((s_pk[p] / ((kv + q_nxt) * (kv + q_nxt + 1.0))) - s_c[p]) / uc if kv > 1e-12 else (-s_c[p] / uc)
                    if marg_nxt > 1e-9:
                        heapq.heappush(heap, (-marg_nxt, p))

        tot_ev = 0.0
        for p in range(sub_n):
            qp = float(qs[p])
            tot_ev += s_pool[p] * (qp / max(1e-9, s_k[p] + qp)) - s_c[p] * qp
        return tot_ev, qs

    best_ev = -1e18
    best_sub: Tuple[int, ...] = ()
    best_qs: List[int] = []
    max_k = min(rem_slots, n_pool)
    if n_pool <= 10 or max_k <= 4:
        for k_sz in range(1, max_k + 1):
            for sub in _comb(range(n_pool), k_sz):
                res_s = _solve_subset(sub)
                if res_s is not None and res_s[0] > best_ev + 1e-9:
                    best_ev, best_qs = res_s
                    best_sub = sub
    else:
        # v12.4 O(N log N) Lagrange Dual Path + Capital-Efficiency Seeding + Bounded Guided Polish:
        # Scales smoothly to 80 pools / 28 slots in <10 ms while honoring non-convex q_min lots & D-007 caps.
        _sub_cache: Dict[Tuple[int, ...], Optional[Tuple[float, List[int]]]] = {}

        def _eval_sub_cached(sub: Tuple[int, ...]) -> Optional[Tuple[float, List[int]]]:
            if sub not in _sub_cache:
                _sub_cache[sub] = _solve_subset(sub)
            return _sub_cache[sub]

        def _pick_feasible_subset(scored_idxs: Sequence[Tuple[float, int]]) -> Tuple[int, ...]:
            picked: List[int] = []
            tot_m = 0.0
            cl_m: Dict[str, float] = {}
            ev_m: Dict[str, float] = {}
            ev_c: Dict[str, float] = {}
            for sc_v, idx_i in scored_idxs:
                if sc_v <= 0.0:
                    continue
                m_usd = _minusd_a[idx_i]
                if tot_m + m_usd > tot_cap + 1e-6:
                    continue
                ck_i = _ck_a[idx_i]
                if ck_i and (cl_m.get(ck_i, 0.0) + m_usd > _clrem_a[idx_i] + 1e-6):
                    continue
                ek_i = _ek_a[idx_i]
                if ek_i:
                    cap_e = _evrem_a[idx_i]
                    pe = ev_c.get(ek_i)
                    if pe is not None and pe < cap_e:
                        cap_e = pe
                    if ev_m.get(ek_i, 0.0) + m_usd > cap_e + 1e-6:
                        continue
                    ev_c[ek_i] = cap_e
                picked.append(idx_i)
                tot_m += m_usd
                if ck_i:
                    cl_m[ck_i] = cl_m.get(ck_i, 0.0) + m_usd
                if ek_i:
                    ev_m[ek_i] = ev_m.get(ek_i, 0.0) + m_usd
                if len(picked) >= max_k:
                    break
            picked.sort()
            return tuple(picked)

        def _lagrangian_subset_at(lam_v: float) -> Tuple[Tuple[int, ...], float]:
            scored: List[Tuple[float, int, float]] = []
            for idx_i in range(n_pool):
                kv = _k_a[idx_i]
                uc = _uc_a[idx_i]
                qm = float(_qmin_a[idx_i])
                ui = float(_u_a[idx_i])
                if kv <= 1e-12:
                    qv = qm
                else:
                    denom = _c_a[idx_i] + lam_v * uc
                    if denom <= 1e-18:
                        qv = ui
                    else:
                        qv = _sqrt(_pk_a[idx_i] / denom) - kv
                        if qv < qm:
                            qv = qm
                        elif qv > ui:
                            qv = ui
                ev_c = _pool_a[idx_i] * (qv / max(1e-9, kv + qv)) - _c_a[idx_i] * qv
                surplus = ev_c - lam_v * uc * qv
                if surplus > 1e-9:
                    scored.append((surplus, idx_i, qv * uc))
            scored.sort(key=lambda r: (-r[0], r[1]))
            sub_p = _pick_feasible_subset([(r[0], r[1]) for r in scored])
            if not sub_p:
                return (), 0.0
            cost_map = {r[1]: r[2] for r in scored}
            return sub_p, sum(cost_map.get(i, 0.0) for i in sub_p)

        lam_max_all = 0.0
        for idx_i in range(n_pool):
            kv = _k_a[idx_i]
            if kv > 1e-12:
                m_i = (_pk_a[idx_i] / ((kv + _qmin_a[idx_i]) ** 2) - _c_a[idx_i]) / _uc_a[idx_i]
                if m_i > lam_max_all:
                    lam_max_all = m_i
            if _evdens_a[idx_i] > lam_max_all:
                lam_max_all = _evdens_a[idx_i]
        lam_max_all = max(lam_max_all * 1.05, 1e-6)

        cand_subsets: set[Tuple[int, ...]] = set()

        # 1. Exact Lagrangian shadow-price bisection (16 steps) + targeted dual probes
        sub0, spend0 = _lagrangian_subset_at(0.0)
        if sub0:
            cand_subsets.add(sub0)
        if spend0 > tot_cap + 1e-6:
            d_lo, d_hi = 0.0, lam_max_all
            for _ in range(16):
                d_mid = 0.5 * (d_lo + d_hi)
                sub_m, sp_m = _lagrangian_subset_at(d_mid)
                if sub_m:
                    cand_subsets.add(sub_m)
                if sp_m > tot_cap:
                    d_lo = d_mid
                else:
                    d_hi = d_mid
            for frac in (0.5, 0.85, 1.15, 1.45):
                sub_p, _ = _lagrangian_subset_at(d_hi * frac)
                if sub_p:
                    cand_subsets.add(sub_p)

        # 2. Fast capital-efficiency & solo-EV constructive seeds (catches non-convex q_min packing!)
        for seed_scores in (
            sorted([(items[i]["best_solo_ev"], i) for i in range(n_pool)], key=lambda r: (-r[0], r[1])),
            sorted([(_evdens_a[i], i) for i in range(n_pool)], key=lambda r: (-r[0], r[1])),
            sorted(
                [(items[i]["best_solo_ev"] / _sqrt(max(1.0, _minusd_a[i])), i) for i in range(n_pool)],
                key=lambda r: (-r[0], r[1]),
            ),
        ):
            s_sub = _pick_feasible_subset(seed_scores)
            if s_sub:
                cand_subsets.add(s_sub)

        cur_sub: Tuple[int, ...] = ()
        cur_ev = -1e18
        cur_qs: List[int] = []
        for s_cand in cand_subsets:
            res_c = _eval_sub_cached(s_cand)
            if res_c is not None and res_c[0] > cur_ev + 1e-9:
                cur_sub, cur_ev, cur_qs = s_cand, res_c[0], res_c[1]

        # 3. Fast Lagrangian-guided backfill & O(1)-backfill bounded 1-swap polish
        def _rank_challengers(active_sub: Tuple[int, ...], active_qs: List[int]) -> Tuple[float, List[int]]:
            act_set = set(active_sub)
            used_c = sum(active_qs[p] * _uc_a[idx] for p, idx in enumerate(active_sub))
            lam_e = 0.0
            if active_sub and (tot_cap - used_c) < 2.0:
                lam_e = min(
                    max(
                        0.0,
                        ((_pk_a[idx] / ((_k_a[idx] + active_qs[p]) * (_k_a[idx] + active_qs[p] + 1.0))) - _c_a[idx])
                        / _uc_a[idx]
                        if _k_a[idx] > 1e-12
                        else 0.0,
                    )
                    for p, idx in enumerate(active_sub)
                )
            out_scored: List[Tuple[float, int]] = []
            for j in range(n_pool):
                if j in act_set:
                    continue
                kv = _k_a[j]
                uc = _uc_a[j]
                qm = float(_qmin_a[j])
                ui = float(_u_a[j])
                if kv <= 1e-12:
                    qv = qm
                else:
                    dn = _c_a[j] + lam_e * uc
                    qv = ui if dn <= 1e-18 else max(qm, min(ui, _sqrt(_pk_a[j] / dn) - kv))
                ev_j = _pool_a[j] * (qv / max(1e-9, kv + qv)) - _c_a[j] * qv
                surp_j = ev_j - lam_e * uc * qv
                out_scored.append((max(surp_j, _evdens_a[j] * 0.01), j))
            out_scored.sort(key=lambda r: (-r[0], r[1]))
            return lam_e, [j for _, j in out_scored[: min(10, len(out_scored))]]

        if cur_sub:
            # One-pass feasible backfill if empty slots & spare minimum-lot budget remain
            if len(cur_sub) < max_k:
                _, init_ch = _rank_challengers(cur_sub, cur_qs)
                min_used_cur = sum(_minusd_a[i] for i in cur_sub)
                for cj in init_ch:
                    if len(cur_sub) >= max_k:
                        break
                    if min_used_cur + _minusd_a[cj] > tot_cap + 1e-6:
                        continue
                    trial = tuple(sorted(cur_sub + (cj,)))
                    res_t = _eval_sub_cached(trial)
                    if res_t is not None and res_t[0] > cur_ev + 1e-9:
                        cur_sub, cur_ev, cur_qs = trial, res_t[0], res_t[1]
                        min_used_cur += _minusd_a[cj]

            # Single bounded Lagrangian-guided 1-swap (+ O(1) packed 1-for-2 backfill when freeing big q_min)
            for _swap_round in range(2):
                lam_est, top_ch = _rank_challengers(cur_sub, cur_qs)
                if not top_ch:
                    break
                top_swap_ch = top_ch[: min(4, len(top_ch))]
                ch_cks = {_ck_a[j] for j in top_swap_ch if _ck_a[j]}
                ch_eks = {_ek_a[j] for j in top_swap_ch if _ek_a[j]}
                inc_scored: List[Tuple[float, int]] = []
                for r_pos, idx_i in enumerate(cur_sub):
                    qp = float(cur_qs[r_pos])
                    ev_i = _pool_a[idx_i] * (qp / max(1e-9, _k_a[idx_i] + qp)) - _c_a[idx_i] * qp
                    surp_i = ev_i - lam_est * qp * _uc_a[idx_i]
                    if (_ck_a[idx_i] and _ck_a[idx_i] in ch_cks) or (_ek_a[idx_i] and _ek_a[idx_i] in ch_eks):
                        surp_i -= 1e3
                    inc_scored.append((surp_i, r_pos))
                inc_scored.sort(key=lambda r: (r[0], r[1]))
                test_rem_positions = [rp for _, rp in inc_scored[: min(5, len(inc_scored))]]

                min_tot_cur = sum(_minusd_a[i] for i in cur_sub)
                improved = False
                for rem_pos in test_rem_positions:
                    rem_idx = cur_sub[rem_pos]
                    base_sub = cur_sub[:rem_pos] + cur_sub[rem_pos + 1 :]
                    base_min_usd = min_tot_cur - _minusd_a[rem_idx]
                    for add_idx in top_swap_ch:
                        if base_min_usd + _minusd_a[add_idx] > tot_cap + 1e-6:
                            continue
                        trial = tuple(sorted(base_sub + (add_idx,)))
                        res_t = _eval_sub_cached(trial)
                        if res_t is None:
                            continue
                        cand_sub, cand_ev, cand_qs = trial, res_t[0], res_t[1]
                        # O(1) packed 1-for-2 backfill if removing a big-qmin pool freed room for extra challengers
                        if len(cand_sub) < max_k and _qmin_a[rem_idx] > _qmin_a[add_idx]:
                            rem_room = tot_cap - (base_min_usd + _minusd_a[add_idx])
                            packed = list(cand_sub)
                            cand_set = set(packed)
                            cl_pk: Dict[str, float] = {}
                            ev_pk: Dict[str, float] = {}
                            for pi in packed:
                                if _ck_a[pi]:
                                    cl_pk[_ck_a[pi]] = cl_pk.get(_ck_a[pi], 0.0) + _minusd_a[pi]
                                if _ek_a[pi]:
                                    ev_pk[_ek_a[pi]] = ev_pk.get(_ek_a[pi], 0.0) + _minusd_a[pi]
                            added_any = False
                            for bf_idx in top_ch:
                                if bf_idx in cand_set or _minusd_a[bf_idx] > rem_room + 1e-6:
                                    continue
                                ck_b = _ck_a[bf_idx]
                                if ck_b and cl_pk.get(ck_b, 0.0) + _minusd_a[bf_idx] > _clrem_a[bf_idx] + 1e-6:
                                    continue
                                ek_b = _ek_a[bf_idx]
                                if ek_b and ev_pk.get(ek_b, 0.0) + _minusd_a[bf_idx] > _evrem_a[bf_idx] + 1e-6:
                                    continue
                                packed.append(bf_idx)
                                cand_set.add(bf_idx)
                                rem_room -= _minusd_a[bf_idx]
                                if ck_b:
                                    cl_pk[ck_b] = cl_pk.get(ck_b, 0.0) + _minusd_a[bf_idx]
                                if ek_b:
                                    ev_pk[ek_b] = ev_pk.get(ek_b, 0.0) + _minusd_a[bf_idx]
                                added_any = True
                                if len(packed) >= max_k:
                                    break
                            if added_any:
                                trial2 = tuple(sorted(packed))
                                res_t2 = _eval_sub_cached(trial2)
                                if res_t2 is not None and res_t2[0] > cand_ev + 1e-9:
                                    cand_sub, cand_ev, cand_qs = trial2, res_t2[0], res_t2[1]
                        if cand_ev > cur_ev + 1e-9:
                            cur_sub, cur_ev, cur_qs = cand_sub, cand_ev, cand_qs
                            improved = True
                            break
                    if improved:
                        break
                if not improved:
                    break
            best_sub, best_ev, best_qs = cur_sub, cur_ev, cur_qs

    if not best_sub:
        return {
            "allocations": [],
            "by_market_id": {},
            "total_expected_net_usd_day": 0.0,
            "total_allocated_usd": 0.0,
            "slots_allocated": 0,
        }

    allocs: List[Dict[str, Any]] = []
    by_mid: Dict[str, Dict[str, Any]] = {}
    tot_alloc_usd = 0.0
    for pos, idx in enumerate(best_sub):
        it = items[idx]
        q_i = best_qs[pos]
        cap_i = round(q_i * it["unit_cost"], 4)
        tot_alloc_usd += cap_i
        lp_i = it["daily_pool_usd"] * (float(q_i) / max(1e-9, it["k_eff"] + float(q_i)))
        scr_i = it["c_scr"] * float(q_i)
        net_i = lp_i - scr_i
        marg_next = (it["net_fn"](q_i + 1) - it["net_fn"](q_i)) / it["unit_cost"]
        rec = {
            "market_id": it["market_id"],
            "event_id": it["event_id"],
            "shares": q_i,
            "capital_usd": cap_i,
            "unit_cost_usd": round(it["unit_cost"], 4),
            "expected_lp_usd_day": round(lp_i, 6),
            "expected_scratch_drag_usd_day": round(scr_i, 6),
            "expected_net_usd_day": round(net_i, 6),
            "marginal_yield_per_dollar": round(marg_next, 6),
            "cluster_key": it["cluster_key"],
            "k_eff": round(it["k_eff"], 4),
            "fortress_armor_ratio": it["fortress_armor_ratio"],
            "dynamic_p_fill_scratch": it["dynamic_p_fill_scratch"],
        }
        allocs.append(rec)
        by_mid[it["market_id"]] = rec
    allocs.sort(key=lambda a: (-a["expected_net_usd_day"], a["market_id"]))
    return {
        "allocations": allocs,
        "by_market_id": by_mid,
        "total_expected_net_usd_day": round(best_ev, 6),
        "total_allocated_usd": round(tot_alloc_usd, 4),
        "slots_allocated": len(allocs),
    }


# ============================================================================
# Engine 3 (`OVERROUND_SPLIT_ARB`): Atomic Flash-Split Overround & NR3 Scanner
# ============================================================================


@dataclass(frozen=True)
class FlashOverroundOpportunity:
    arb_type: str  # "BINARY_FLASH_SPLIT_OVERROUND" | "NEGRISK_CLOSED_FLASH_OVERROUND" | "NEGRISK_CLOSED_UNDERROUND"
    id_key: str
    n_legs: int
    optimal_shares: float
    capital_required_usd: float
    executable_net_profit_usd: float
    net_edge_bps: float
    expected_hold_hours: float
    velocity_bps_per_hr: float
    worst_case_raced_fallback: str
    live_eligible_at_nav: bool
    block_reason: str = ""


def evaluate_binary_flash_split_overround(
    *,
    market_id: str,
    condition_id: str,
    yes_book: V8NormalizedBook,
    no_book: V8NormalizedBook,
    fee_spec: FeeScheduleSpec,
    max_budget_usd: float = 65.96,
    min_net_profit_usd: float = 0.02,
    relayer_gas_usd: float = 0.0,
    uma_status: str = "",
) -> Optional[FlashOverroundOpportunity]:
    """
    Finds exact multi-rung L2 profit-maximizing integer share lot `q*` where gasless Relayer
    `CTF.splitPosition($1.00 * q*)` -> immediate dual FOK sweep of `bids(YES)` + `bids(NO)`
    nets `Rev_YES(q*) + Rev_NO(q*) - q* - gas >= min_net_profit_usd` (`<15s` hold).
    """
    ok_s, _ = check_v8_market_safety_guard(market_ids=(market_id,), uma_statuses=(uma_status,))
    if not ok_s or not yes_book.bids or not no_book.bids:
        return None

    min_sh = int(math.ceil(max(DEFAULT_MIN_ORDER_SHARES, yes_book.min_order_size, no_book.min_order_size)))
    max_sh = int(math.floor(max(0.0, float(max_budget_usd))))
    if max_sh < min_sh:
        return None

    # Fast top-of-book screen before walking L2 breakpoints
    r = fee_spec.rate if fee_spec.fees_enabled else 0.0
    top_y, _, _ = compute_net_sell_proceeds_per_share(yes_book.bids[0][0], fee_rate=r, fee_exponent=fee_spec.exponent)
    top_n, _, _ = compute_net_sell_proceeds_per_share(no_book.bids[0][0], fee_rate=r, fee_exponent=fee_spec.exponent)
    if top_y + top_n <= 1.0001:
        return None

    cand_qs = {min_sh, max_sh}
    cum_y = 0.0
    for _, sz in yes_book.bids[:6]:
        cum_y += sz
        qi = int(math.floor(cum_y))
        if min_sh <= qi <= max_sh:
            cand_qs.add(qi)
    cum_n = 0.0
    for _, sz in no_book.bids[:6]:
        cum_n += sz
        qi = int(math.floor(cum_n))
        if min_sh <= qi <= max_sh:
            cand_qs.add(qi)

    best_q = 0
    best_net = 0.0
    for q in sorted(cand_qs):
        wy = walk_l2_sell_proceeds_for_shares(yes_book, float(q), fee_spec)
        wn = walk_l2_sell_proceeds_for_shares(no_book, float(q), fee_spec)
        if wy is None or wn is None:
            continue
        net_usd = (wy[0] + wn[0]) - float(q) - max(0.0, float(relayer_gas_usd))
        if net_usd > best_net:
            best_net = net_usd
            best_q = q

    if best_q < min_sh or best_net < float(min_net_profit_usd) - 1e-9:
        return None

    hold_h = 15.0 / 3600.0  # 15 seconds atomic split + FOK sweep
    edge_bps = (best_net / float(best_q)) * 10_000.0
    return FlashOverroundOpportunity(
        arb_type="BINARY_FLASH_SPLIT_OVERROUND",
        id_key=f"BIN_OVR_{market_id}_{condition_id[:10]}",
        n_legs=2,
        optimal_shares=float(best_q),
        capital_required_usd=float(best_q),
        executable_net_profit_usd=round(best_net, 6),
        net_edge_bps=round(edge_bps, 2),
        expected_hold_hours=round(hold_h, 6),
        velocity_bps_per_hr=round(edge_bps / hold_h, 2),
        worst_case_raced_fallback="CTF_MERGE_REMAINING_COMPLETE_SET",
        live_eligible_at_nav=True,
    )


def evaluate_closed_negrisk_flash_overround(
    *,
    event_id: str,
    outcomes: Sequence[V8NegRiskOutcomeInput],
    event_neg_risk: bool = True,
    event_neg_risk_augmented: bool = False,
    expected_market_count: Optional[int] = None,
    skipped_unresolved_sibling_count: int = 0,
    max_budget_usd: float = 65.96,
    min_net_profit_usd: float = 0.03,
    negrisk_fee_bips: int = 0,
    reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD,
    certified_multileg_3plus_live_enabled: bool = False,
    safe_atomic_nr3_available: bool = False,
) -> Optional[FlashOverroundOpportunity]:
    """
    Scans verified closed non-augmented `NegRisk` partitions (`negRiskAugmented == False`) for:
      1. `NEGRISK_CLOSED_FLASH_OVERROUND` (`NR3`): `2x splitPosition + convertPositions(0b11)`
         minting all `N` `YES` shares for `$1.00 * q / (1 - c)` -> batch FOK SELL all `N` bids!
      2. `NEGRISK_CLOSED_UNDERROUND` (`NR0`): buying all `N` `YES` asks for `< $1.00 * q`.
    Unconditionally rejects `negRiskAugmented == True`, placeholders, and `Other` outcomes!
    """
    ok_nr, rsn_nr = verify_closed_intact_negrisk_slate(
        outcomes,
        event_neg_risk=event_neg_risk,
        event_neg_risk_augmented=event_neg_risk_augmented,
        expected_market_count=expected_market_count,
        skipped_unresolved_sibling_count=skipped_unresolved_sibling_count,
    )
    if not ok_nr:
        return None

    n = len(outcomes)
    c_fee = max(0.0, min(0.10, float(negrisk_fee_bips or 0) / 10_000.0))
    one_minus_c = 1.0 - c_fee
    unit_net_cost = 1.0 + c_fee  # `2x splitPosition(q)` ($2q) minus `convertPositions` refund `q*(1 - c)` == `q*(1 + c)`
    eff_cap_usd = max(0.0, float(max_budget_usd))
    if reconciled_nav_usd is not None and float(reconciled_nav_usd) > 0.0:
        eff_cap_usd = min(eff_cap_usd, float(reconciled_nav_usd))
    min_sh = int(math.ceil(max(DEFAULT_MIN_ORDER_SHARES, max(o.yes_book.min_order_size for o in outcomes))))
    max_sh_ovr = int(math.floor((eff_cap_usd / unit_net_cost) + 1e-9))
    max_sh_und = int(math.floor(eff_cap_usd + 1e-9))
    if max(max_sh_ovr, max_sh_und) < min_sh:
        return None

    ovr_opp: Optional[FlashOverroundOpportunity] = None
    # Check Overround (`sum(net_bid_yes) * (1 - c) > 1.0 + c`)
    # Note: 2x splitPosition + convertPositions incurs `$1.00 * q * (1 + c)` net outlay after convert refund
    # (upfront peak before multicall refund is `$2.00 * q`), leaving `c * q` positive-only residual YES on the 2 split markets.
    if max_sh_ovr >= min_sh and all(bool(o.yes_book.bids) for o in outcomes):
        cand_qs = {min_sh, max_sh_ovr}
        for o in outcomes:
            cum = 0.0
            for _, sz in o.yes_book.bids[:8]:
                cum += sz
                qi = int(math.floor(cum / max(0.5, one_minus_c)))
                for q_probe in (qi - 1, qi):
                    if min_sh <= q_probe <= max_sh_ovr:
                        cand_qs.add(q_probe)
        best_q, best_net, best_cost = 0, 0.0, 0.0
        for q in sorted(cand_qs):
            net_cost_u = float(q) * unit_net_cost
            if net_cost_u > eff_cap_usd + 1e-9:
                continue
            y_sh = float(q) * one_minus_c
            if y_sh < DEFAULT_MIN_ORDER_SHARES - 1e-9:
                continue
            revs = [walk_l2_sell_proceeds_for_shares(o.yes_book, y_sh, o.fee_spec) for o in outcomes]
            if any(w is None for w in revs):
                continue
            tot_rev = sum(w[0] for w in revs if w is not None)
            net_u = tot_rev - net_cost_u
            if net_u > best_net:
                best_net, best_q, best_cost = net_u, q, net_cost_u

        if best_q >= min_sh and best_net >= float(min_net_profit_usd) - 1e-9:
            d007_ok = bool(
                safe_atomic_nr3_available
                or (float(reconciled_nav_usd) >= DEFAULT_D007_MULTILEG_NAV_FLOOR_USD and certified_multileg_3plus_live_enabled)
            )
            hold_h = 20.0 / 3600.0
            ebps = (best_net / max(1e-9, best_cost)) * 10_000.0
            ovr_opp = FlashOverroundOpportunity(
                arb_type="NEGRISK_CLOSED_FLASH_OVERROUND",
                id_key=f"NR3_OVR_{event_id}",
                n_legs=n,
                optimal_shares=float(best_q),
                capital_required_usd=round(best_cost, 6),
                executable_net_profit_usd=round(best_net, 6),
                net_edge_bps=round(ebps, 2),
                expected_hold_hours=round(hold_h, 6),
                velocity_bps_per_hr=round(ebps / hold_h, 2),
                worst_case_raced_fallback="HOLDS_EXHAUSTIVE_ALL_YES_COMPLETE_SET_REDEEMABLE_AT_1USD",
                live_eligible_at_nav=d007_ok,
                block_reason="" if d007_ok else "D007_NR3_REQUIRES_ATOMIC_SAFE_OR_500_NAV_CERT",
            )

    und_opp: Optional[FlashOverroundOpportunity] = None
    # Check Underround (`sum(net_ask_yes) < 1.0`) — ONLY if labels do NOT look like open-ended partial buckets
    if max_sh_und >= min_sh and all(bool(o.yes_book.asks) for o in outcomes):
        cand_qs_u = {min_sh, max_sh_und}
        for q_step in range(min_sh, min(max_sh_und, min_sh + 4) + 1):
            cand_qs_u.add(q_step)
        for o in outcomes:
            cum_gross = 0.0
            cum_net = 0.0
            r_o = o.fee_spec.rate if o.fee_spec.fees_enabled else 0.0
            e_o = o.fee_spec.exponent
            for px_a, sz_a in o.yes_book.asks[:8]:
                cum_gross += sz_a
                h_a = compute_v2_buy_share_haircut_frac(px_a, fee_rate=r_o, fee_exponent=e_o, is_maker=False)
                cum_net += sz_a * max(0.50, 1.0 - h_a)
                for raw_q in (cum_net, cum_gross):
                    qi = int(math.floor(raw_q + 1e-9))
                    for q_probe in (qi - 1, qi):
                        if min_sh <= q_probe <= max_sh_und:
                            cand_qs_u.add(q_probe)
        best_qu, best_netu, best_costu = 0, 0.0, 0.0
        for q in sorted(cand_qs_u):
            walks = [walk_l2_buy_cost_for_net_shares(o.yes_book, float(q), o.fee_spec) for o in outcomes]
            if any(w is None for w in walks):
                continue
            tot_c = sum(w[0] for w in walks if w is not None)
            if tot_c > eff_cap_usd + 1e-9:
                continue
            net_u = float(q) - tot_c
            if net_u > best_netu:
                best_netu, best_qu, best_costu = net_u, q, tot_c

        if best_qu >= min_sh and best_netu >= float(min_net_profit_usd) - 1e-9:
            d007_ok = bool(
                float(reconciled_nav_usd) >= DEFAULT_D007_MULTILEG_NAV_FLOOR_USD
                and certified_multileg_3plus_live_enabled
            )
            hold_h = 0.50  # Convert/merge back to $1.00 or hold
            ebps = (best_netu / max(1.0, best_costu)) * 10_000.0
            und_opp = FlashOverroundOpportunity(
                arb_type="NEGRISK_CLOSED_UNDERROUND",
                id_key=f"NR0_UND_{event_id}",
                n_legs=n,
                optimal_shares=float(best_qu),
                capital_required_usd=round(best_costu, 6),
                executable_net_profit_usd=round(best_netu, 6),
                net_edge_bps=round(ebps, 2),
                expected_hold_hours=hold_h,
                velocity_bps_per_hr=round(ebps / hold_h, 2),
                worst_case_raced_fallback="SEQUENTIAL_MULTILEG_LEGGING_EXPOSED",
                live_eligible_at_nav=d007_ok,
                block_reason="" if d007_ok else "D007_MULTILEG_3PLUS_QUARANTINED_BELOW_500_NAV",
            )

    if ovr_opp is not None and und_opp is not None:
        return ovr_opp if ovr_opp.executable_net_profit_usd >= und_opp.executable_net_profit_usd else und_opp
    return ovr_opp or und_opp


# ============================================================================
# Engine 4 (`V8_STRUCTURAL_SCAN`): Exact-Rule Cross-Market 2-Leg Dominance Boxes
# ============================================================================


_NEGATED_PREDICATE_RE = re.compile(
    r"\b(?:not|no|never|without|avoid|avoids|prevent|prevents|fail\s+to|fails\s+to)\b",
    re.IGNORECASE,
)
_TOUCH_OR_PATH_BARRIER_RE = re.compile(
    r"\b(?:reach|reaches|hit|hits|touch|touches|spike\s+to|surge\s+to|climb\s+to|rally\s+to|all[\s\-]time\s+high|ath)\b",
    re.IGNORECASE,
)
_INVERTED_UNDER_TOTAL_RE = re.compile(
    r"\b(?:under|fewer|less|at\s+most|no\s+more\s+than|below|maximum)\b",
    re.IGNORECASE,
)
_SURVIVAL_PERSISTENCE_RE = re.compile(
    r"\b(?:continues?\s+through|hold(?:s)?\s+through|remain(?:s)?\s+(?:in|above|below|at|under|ceasefire)|"
    r"stay(?:s)?\s+(?:in|above|below|at)|last(?:s)?\s+through|survive(?:s)?\s+through|still\s+in\s+office)\b",
    re.IGNORECASE,
)
_FIRST_PASSAGE_DEADLINE_RE = re.compile(
    r"^(?P<stem>.+?)\s+\b(?:by|before|prior\s+to|on\s+or\s+before|in)\s+(?P<deadline>[A-Za-z0-9,\s\-]+?)\??$",
    re.IGNORECASE,
)
_SURVIVAL_STEM_RE = re.compile(
    r"^(?P<stem>.+?\b(?:continues?|holds?|remains?|stays?|lasts?)\s+through)\s+(?P<deadline>[A-Za-z0-9,\s\-]+?)\??$",
    re.IGNORECASE,
)
_ABOVE_STRIKE_RE = re.compile(
    r"^(?P<stem>.+?)\b(?P<verb>above|over|exceeds?|at\s+least|higher\s+than|greater\s+than)\s+\$?(?P<num>\d+(?:,\d{3})*(?:\.\d+)?)\s*(?P<unit>[kmbtr%]?)\b(?P<tail>.*)$",
    re.IGNORECASE,
)
_DIP_STRIKE_RE = re.compile(
    r"^(?P<stem>.+?)\b(?P<verb>dip\s+to|below|under|drop\s+to|fall\s+below)\s+\$?(?P<num>\d+(?:,\d{3})*(?:\.\d+)?)\s*(?P<unit>[kmbtr%]?)\b(?P<tail>.*)$",
    re.IGNORECASE,
)
_TOTAL_OU_RE = re.compile(
    r"\b(?:o/u|over/under|total(?:\s+points|\s+goals|\s+runs|\s+games)?)\s*[:\-]?\s*(?P<line>\d+\.5)\b",
    re.IGNORECASE,
)
_REGWIN_TEAM_RE = re.compile(
    r"^will\s+(?P<team>[A-Za-z0-9\.\-'\s]+?)\s+win\s+in\s+(?:regulation|90\s+minutes)\??$",
    re.IGNORECASE,
)
_INCL_OT_TEAM_RE = re.compile(
    r"^will\s+(?P<team>[A-Za-z0-9\.\-'\s]+?)\s+win\s+(?:including\s+(?:overtime(?:\s+and\s+shootout)?|ot|extra\s+time(?:\s+and\s+penalties)?)|the\s+single[\s\-]game\s+final)\??$",
    re.IGNORECASE,
)
_TWO_LEG_AGGREGATE_TIE_RE = re.compile(
    r"\b(?:1st\s+leg|2nd\s+leg|leg\s+1|leg\s+2|aggregate|game\s*[1-7]|series|best\s+of|"
    r"semifinals?|semi\-finals?|quarterfinals?|quarter\-finals?|round\s+of)\b",
    re.IGNORECASE,
)


def _normalize_stem(txt: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (txt or "").lower())).strip()


def _parse_scaled_number(num_s: str, unit_s: str) -> float:
    base = float(str(num_s).replace(",", ""))
    mult = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12, "%": 1.0}.get((unit_s or "").lower(), 1.0)
    return base * mult


def _outcomes_are_yes_no(outcomes: Sequence[str]) -> bool:
    if len(outcomes) != 2:
        return False
    return str(outcomes[0] or "").strip().lower() == "yes" and str(outcomes[1] or "").strip().lower() == "no"


def _outcomes_are_standard_ou_or_yes_no(outcomes: Sequence[str]) -> bool:
    if len(outcomes) != 2:
        return False
    pair = (str(outcomes[0] or "").strip().lower(), str(outcomes[1] or "").strip().lower())
    return pair in {("yes", "no"), ("over", "under")}


def _upgrade_same_event_box_fitted(
    *,
    shares: float,
    reconciled_nav_usd: float,
    leg_a_target_book: V8NormalizedBook,
    leg_b_target_book: V8NormalizedBook,
    **kwargs: Any,
) -> RoutedTwoLegBoxPlan:
    """Routes a same-event structural box, auto-downsizing integer shares inside the 15% event cap."""
    plan = upgrade_two_leg_box_with_synth_routing(
        shares=shares,
        reconciled_nav_usd=reconciled_nav_usd,
        leg_a_target_book=leg_a_target_book,
        leg_b_target_book=leg_b_target_book,
        same_correlated_event=True,
        **kwargs,
    )
    if (
        "EXCEEDS_15PCT_RECONCILED_NAV_EVENT_CAP" in plan.block_reason
        and float(plan.routed_box_unit_cost or 0.0) > 0.0
        and float(reconciled_nav_usd or 0.0) > 0.0
    ):
        cap_15 = compute_v8_reconciled_concentration_cap_usd(reconciled_nav_usd, is_two_leg_opposing_box=False)
        min_sh = max(
            DEFAULT_MIN_ORDER_SHARES,
            float(leg_a_target_book.min_order_size),
            float(leg_b_target_book.min_order_size),
        )
        fit_sh = float(math.floor((cap_15 / float(plan.routed_box_unit_cost)) + 1e-9))
        if min_sh <= fit_sh < float(shares):
            return upgrade_two_leg_box_with_synth_routing(
                shares=fit_sh,
                reconciled_nav_usd=reconciled_nav_usd,
                leg_a_target_book=leg_a_target_book,
                leg_b_target_book=leg_b_target_book,
                same_correlated_event=True,
                **kwargs,
            )
    return plan


def classify_temporal_monotonicity_mode(question: str) -> Tuple[str, str]:
    """
    Distinguishes:
      - `"SURVIVAL_PERSISTENCE"` (`S(T_late) => S(T_early)` -> safe box is `YES(T_early) + NO(T_late)`!)
      - `"FIRST_PASSAGE_CUMULATIVE"` (`E(T_early) => E(T_late)` -> safe box is `NO(T_early) + YES(T_late)`!)
      - `("NONE", "")` when ambiguous, negated (`no|not|never|without|avoid|prevent|fail to`), or window-specific!
    """
    q = (question or "").strip()
    if _NEGATED_PREDICATE_RE.search(q):
        return "NONE", ""
    if _SURVIVAL_PERSISTENCE_RE.search(q):
        m_s = _SURVIVAL_STEM_RE.match(q)
        if m_s:
            return "SURVIVAL_PERSISTENCE", _normalize_stem(m_s.group("stem"))
        return "NONE", ""

    # Block disjoint calendar periods (`in January` vs `in February`, `in Q1` vs `in Q2`)
    if re.search(r"\bin\s+(?:q[1-4]|january|february|march|april|may|june|july|august|september|october|november|december)\b", q, re.IGNORECASE):
        if not re.search(r"\b(?:by|before|prior\s+to)\b", q, re.IGNORECASE):
            return "NONE", ""

    m_fp = _FIRST_PASSAGE_DEADLINE_RE.match(q)
    if m_fp and re.search(r"\b(?:by|before|prior\s+to|on\s+or\s+before)\b", q, re.IGNORECASE):
        return "FIRST_PASSAGE_CUMULATIVE", _normalize_stem(m_fp.group("stem"))
    return "NONE", ""


@dataclass(frozen=True)
class V8MarketDescriptor:
    event_id: str
    market_id: str
    condition_id: str
    question: str
    yes_book: V8NormalizedBook
    no_book: V8NormalizedBook
    fee_spec: FeeScheduleSpec
    end_ts: Optional[float] = None
    uma_status: str = ""
    oracle_signature: str = "polymarket_uma"
    asset_symbol: str = ""
    horizon: str = ""
    outcomes: Tuple[str, str] = ("Yes", "No")
    neg_risk: Optional[bool] = None
    cancel_rule: str = ""
    created_ts: Optional[float] = None
    event_title: str = ""
    description: str = ""


@dataclass(frozen=True)
class V8StructuralBoxCandidate:
    structure_type: str
    event_id: str
    leg_a_market_id: str
    leg_a_side: str
    leg_b_market_id: str
    leg_b_side: str
    implication_proof: str
    route_plan: UpgradedBoxRoutePlan


def scan_event_v8_structural_boxes(
    markets: Sequence[V8MarketDescriptor],
    *,
    shares: float = 10.0,
    min_net_edge_per_share: float = -0.025,  # Retain near-arbs >= -250 bps for empirical ranking; mark `live_eligible` >= +40 bps
    live_min_net_edge_per_share: float = 0.004,
    reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD,
    now_ts: float = 0.0,
) -> List[V8StructuralBoxCandidate]:
    """
    Scans multi-market events for exact 2-leg (`D-007` sub-`$500` NAV compliant) dominance boxes
    upgraded via Engine 1 (`SYNTH_SPLIT_ROUTER`):
      1. `TEMPORAL_FIRST_PASSAGE_BOX` (`NO(early) + YES(late)`) & `TEMPORAL_SURVIVAL_BOX` (`YES(early) + NO(late)`),
      2. `SCALAR_ABOVE_CORRIDOR_BOX` (`YES(>=K_low) + NO(>=K_high)`) & `SCALAR_DIP_CORRIDOR_BOX` (`NO(<=K_low) + YES(<=K_high)`),
      3. `SPORTS_HALF_HOOK_TOTAL_CORRIDOR` (`YES(Over L_low.5) + NO(Over L_high.5)` where `NO(Over)` == `Under`!).
    """
    out: List[V8StructuralBoxCandidate] = []
    n = len(markets)
    if n < 2:
        return out

    for i in range(n):
        for j in range(i + 1, n):
            ma, mb = markets[i], markets[j]
            if ma.market_id == mb.market_id:
                continue
            if not ma.event_id or ma.event_id != mb.event_id:
                continue
            ok_s, _ = check_v8_market_safety_guard(
                market_ids=(ma.market_id, mb.market_id),
                uma_statuses=(ma.uma_status, mb.uma_status),
            )
            if not ok_s:
                continue
            if ma.oracle_signature != mb.oracle_signature:
                continue
            if ma.neg_risk is not None and mb.neg_risk is not None and bool(ma.neg_risk) != bool(mb.neg_risk):
                continue
            if (
                ma.cancel_rule
                and mb.cancel_rule
                and ma.cancel_rule.strip().lower() != mb.cancel_rule.strip().lower()
            ):
                continue
            if ma.asset_symbol and mb.asset_symbol:
                ok_o, _ = verify_same_oracle_compatibility(
                    asset_a=ma.asset_symbol,
                    asset_b=mb.asset_symbol,
                    oracle_a=ma.oracle_signature,
                    oracle_b=mb.oracle_signature,
                    horizon_a=ma.horizon,
                    horizon_b=mb.horizon,
                )
                if not ok_o:
                    continue

            std_yn = _outcomes_are_yes_no(ma.outcomes) and _outcomes_are_yes_no(mb.outcomes)
            std_ou_or_yn = _outcomes_are_standard_ou_or_yes_no(ma.outcomes) and _outcomes_are_standard_ou_or_yes_no(mb.outcomes)

            # 4A. Temporal Monotonicity Check (`FIRST_PASSAGE` vs `SURVIVAL_PERSISTENCE`)
            creation_window_aligned = not (
                ma.created_ts is not None
                and mb.created_ts is not None
                and float(ma.created_ts) > 0.0
                and float(mb.created_ts) > 0.0
                and abs(float(ma.created_ts) - float(mb.created_ts)) > 3600.0
            )
            if creation_window_aligned and std_yn and ma.end_ts and mb.end_ts and abs(ma.end_ts - mb.end_ts) >= 86400.0:
                mode_a, stem_a = classify_temporal_monotonicity_mode(ma.question)
                mode_b, stem_b = classify_temporal_monotonicity_mode(mb.question)
                if mode_a != "NONE" and mode_a == mode_b and stem_a and stem_a == stem_b:
                    early, late = (ma, mb) if ma.end_ts < mb.end_ts else (mb, ma)
                    lock_h = max(0.25, ((late.end_ts or now_ts) - now_ts) / 3600.0) if now_ts > 0 and late.end_ts else 24.0
                    if mode_a == "FIRST_PASSAGE_CUMULATIVE":
                        # E(T_early) => E(T_late): NO(early) + YES(late) >= $1.00 ($2.00 if occurs in (T_early, T_late])
                        plan = _upgrade_same_event_box_fitted(
                            box_id=f"V8_TEMP_FP_{early.market_id}_{late.market_id}",
                            leg_a_market_id=early.market_id,
                            leg_a_side="NO",
                            leg_a_target_book=early.no_book,
                            leg_a_opp_book=early.yes_book,
                            leg_a_fee=early.fee_spec,
                            leg_b_market_id=late.market_id,
                            leg_b_side="YES",
                            leg_b_target_book=late.yes_book,
                            leg_b_opp_book=late.no_book,
                            leg_b_fee=late.fee_spec,
                            shares=shares,
                            min_net_edge_per_share=live_min_net_edge_per_share,
                            lockup_hours=lock_h,
                            reconciled_nav_usd=reconciled_nav_usd,
                        )
                        if plan.routed_net_floor_per_share >= min_net_edge_per_share:
                            out.append(
                                V8StructuralBoxCandidate(
                                    structure_type="TEMPORAL_FIRST_PASSAGE_BOX",
                                    event_id=early.event_id,
                                    leg_a_market_id=early.market_id,
                                    leg_a_side="NO",
                                    leg_b_market_id=late.market_id,
                                    leg_b_side="YES",
                                    implication_proof="Event(T_early) => Event(T_late) => NO(T_early) + YES(T_late) in {1, 2}",
                                    route_plan=plan,
                                )
                            )
                    elif mode_a == "SURVIVAL_PERSISTENCE":
                        # S(T_late) => S(T_early): YES(early) + NO(late) >= $1.00 ($2.00 if breaks in (T_early, T_late])
                        plan = _upgrade_same_event_box_fitted(
                            box_id=f"V8_TEMP_SURV_{early.market_id}_{late.market_id}",
                            leg_a_market_id=early.market_id,
                            leg_a_side="YES",
                            leg_a_target_book=early.yes_book,
                            leg_a_opp_book=early.no_book,
                            leg_a_fee=early.fee_spec,
                            leg_b_market_id=late.market_id,
                            leg_b_side="NO",
                            leg_b_target_book=late.no_book,
                            leg_b_opp_book=late.yes_book,
                            leg_b_fee=late.fee_spec,
                            shares=shares,
                            min_net_edge_per_share=live_min_net_edge_per_share,
                            lockup_hours=lock_h,
                            reconciled_nav_usd=reconciled_nav_usd,
                        )
                        if plan.routed_net_floor_per_share >= min_net_edge_per_share:
                            out.append(
                                V8StructuralBoxCandidate(
                                    structure_type="TEMPORAL_SURVIVAL_BOX",
                                    event_id=early.event_id,
                                    leg_a_market_id=early.market_id,
                                    leg_a_side="YES",
                                    leg_b_market_id=late.market_id,
                                    leg_b_side="NO",
                                    implication_proof="Survive(T_late) => Survive(T_early) => YES(T_early) + NO(T_late) in {1, 2}",
                                    route_plan=plan,
                                )
                            )

            # 4B. Co-Expiring Scalar Strike Corridor (`YES(>=K_low) + NO(>=K_high)` or `NO(dip<=K_low) + YES(dip<=K_high)`)
            if ma.end_ts and mb.end_ts and abs(ma.end_ts - mb.end_ts) <= 60.0:
                lock_h_s = max(0.15, ((ma.end_ts or now_ts) - now_ts) / 3600.0) if now_ts > 0 and ma.end_ts else 6.0
                no_neg_or_touch = (
                    std_yn
                    and not _NEGATED_PREDICATE_RE.search(ma.question)
                    and not _NEGATED_PREDICATE_RE.search(mb.question)
                    and not _TOUCH_OR_PATH_BARRIER_RE.search(ma.question)
                    and not _TOUCH_OR_PATH_BARRIER_RE.search(mb.question)
                )
                ab_a = _ABOVE_STRIKE_RE.match(ma.question) if no_neg_or_touch else None
                ab_b = _ABOVE_STRIKE_RE.match(mb.question) if no_neg_or_touch else None
                if ab_a and ab_b:
                    st_a = "|".join(
                        (_normalize_stem(ab_a.group("stem")), _normalize_stem(ab_a.group("verb")), _normalize_stem(ab_a.group("tail")))
                    )
                    st_b = "|".join(
                        (_normalize_stem(ab_b.group("stem")), _normalize_stem(ab_b.group("verb")), _normalize_stem(ab_b.group("tail")))
                    )
                    ka = _parse_scaled_number(ab_a.group("num"), ab_a.group("unit"))
                    kb = _parse_scaled_number(ab_b.group("num"), ab_b.group("unit"))
                    if st_a == st_b and abs(ka - kb) > 1e-9:
                        m_lo, m_hi = (ma, mb) if ka < kb else (mb, ma)
                        plan = _upgrade_same_event_box_fitted(
                            box_id=f"V8_STRIKE_UP_{m_lo.market_id}_{m_hi.market_id}",
                            leg_a_market_id=m_lo.market_id,
                            leg_a_side="YES",
                            leg_a_target_book=m_lo.yes_book,
                            leg_a_opp_book=m_lo.no_book,
                            leg_a_fee=m_lo.fee_spec,
                            leg_b_market_id=m_hi.market_id,
                            leg_b_side="NO",
                            leg_b_target_book=m_hi.no_book,
                            leg_b_opp_book=m_hi.yes_book,
                            leg_b_fee=m_hi.fee_spec,
                            shares=shares,
                            min_net_edge_per_share=live_min_net_edge_per_share,
                            lockup_hours=lock_h_s,
                            reconciled_nav_usd=reconciled_nav_usd,
                        )
                        if plan.routed_net_floor_per_share >= min_net_edge_per_share:
                            out.append(
                                V8StructuralBoxCandidate(
                                    structure_type="SCALAR_ABOVE_CORRIDOR_BOX",
                                    event_id=m_lo.event_id,
                                    leg_a_market_id=m_lo.market_id,
                                    leg_a_side="YES",
                                    leg_b_market_id=m_hi.market_id,
                                    leg_b_side="NO",
                                    implication_proof="(X >= K_high) => (X >= K_low) => YES(K_low) + NO(K_high) in {1, 2}",
                                    route_plan=plan,
                                )
                            )

                dp_a = _DIP_STRIKE_RE.match(ma.question) if no_neg_or_touch else None
                dp_b = _DIP_STRIKE_RE.match(mb.question) if no_neg_or_touch else None
                if dp_a and dp_b:
                    st_a = "|".join(
                        (_normalize_stem(dp_a.group("stem")), _normalize_stem(dp_a.group("verb")), _normalize_stem(dp_a.group("tail")))
                    )
                    st_b = "|".join(
                        (_normalize_stem(dp_b.group("stem")), _normalize_stem(dp_b.group("verb")), _normalize_stem(dp_b.group("tail")))
                    )
                    ka = _parse_scaled_number(dp_a.group("num"), dp_a.group("unit"))
                    kb = _parse_scaled_number(dp_b.group("num"), dp_b.group("unit"))
                    if st_a == st_b and abs(ka - kb) > 1e-9:
                        m_lo, m_hi = (ma, mb) if ka < kb else (mb, ma)
                        # Dip <= K_low => Dip <= K_high -> NO(dip<=K_low) + YES(dip<=K_high) >= $1.00
                        plan = _upgrade_same_event_box_fitted(
                            box_id=f"V8_STRIKE_DIP_{m_lo.market_id}_{m_hi.market_id}",
                            leg_a_market_id=m_lo.market_id,
                            leg_a_side="NO",
                            leg_a_target_book=m_lo.no_book,
                            leg_a_opp_book=m_lo.yes_book,
                            leg_a_fee=m_lo.fee_spec,
                            leg_b_market_id=m_hi.market_id,
                            leg_b_side="YES",
                            leg_b_target_book=m_hi.yes_book,
                            leg_b_opp_book=m_hi.no_book,
                            leg_b_fee=m_hi.fee_spec,
                            shares=shares,
                            min_net_edge_per_share=live_min_net_edge_per_share,
                            lockup_hours=lock_h_s,
                            reconciled_nav_usd=reconciled_nav_usd,
                        )
                        if plan.routed_net_floor_per_share >= min_net_edge_per_share:
                            out.append(
                                V8StructuralBoxCandidate(
                                    structure_type="SCALAR_DIP_CORRIDOR_BOX",
                                    event_id=m_lo.event_id,
                                    leg_a_market_id=m_lo.market_id,
                                    leg_a_side="NO",
                                    leg_b_market_id=m_hi.market_id,
                                    leg_b_side="YES",
                                    implication_proof="(Min <= K_low) => (Min <= K_high) => NO(K_low) + YES(K_high) in {1, 2}",
                                    route_plan=plan,
                                )
                            )

                # 4C. Sports Half-Hook Total Corridor (`Over L_low.5` == `YES` + `Under L_high.5` == `NO`, identical period)
                qa_wo_ou = re.sub(r"\b(?:o/u|over/under)\b", " ", ma.question, flags=re.IGNORECASE)
                qb_wo_ou = re.sub(r"\b(?:o/u|over/under)\b", " ", mb.question, flags=re.IGNORECASE)
                ou_safe = (
                    std_ou_or_yn
                    and not _NEGATED_PREDICATE_RE.search(qa_wo_ou)
                    and not _NEGATED_PREDICATE_RE.search(qb_wo_ou)
                    and not _INVERTED_UNDER_TOTAL_RE.search(qa_wo_ou)
                    and not _INVERTED_UNDER_TOTAL_RE.search(qb_wo_ou)
                )
                ou_a = _TOTAL_OU_RE.search(ma.question) if ou_safe else None
                ou_b = _TOTAL_OU_RE.search(mb.question) if ou_safe else None
                if ou_a and ou_b:
                    # Strip the half-hook number and verify identical matchup + game period (`1H`/`Q1`/Full-Game)
                    norm_qa = _normalize_stem(_TOTAL_OU_RE.sub("LINE", ma.question))
                    norm_qb = _normalize_stem(_TOTAL_OU_RE.sub("LINE", mb.question))
                    la, lb = float(ou_a.group("line")), float(ou_b.group("line"))
                    if norm_qa == norm_qb and abs(la - lb) >= 1.0:
                        m_lo, m_hi = (ma, mb) if la < lb else (mb, ma)
                        plan = _upgrade_same_event_box_fitted(
                            box_id=f"V8_TOTAL_OU_{m_lo.market_id}_{m_hi.market_id}",
                            leg_a_market_id=m_lo.market_id,
                            leg_a_side="YES",  # Over L_low.5
                            leg_a_target_book=m_lo.yes_book,
                            leg_a_opp_book=m_lo.no_book,
                            leg_a_fee=m_lo.fee_spec,
                            leg_b_market_id=m_hi.market_id,
                            leg_b_side="NO",   # Under L_high.5
                            leg_b_target_book=m_hi.no_book,
                            leg_b_opp_book=m_hi.yes_book,
                            leg_b_fee=m_hi.fee_spec,
                            shares=shares,
                            min_net_edge_per_share=live_min_net_edge_per_share,
                            lockup_hours=min(4.0, lock_h_s),
                            reconciled_nav_usd=reconciled_nav_usd,
                        )
                        if plan.routed_net_floor_per_share >= min_net_edge_per_share:
                            out.append(
                                V8StructuralBoxCandidate(
                                    structure_type="SPORTS_HALF_HOOK_TOTAL_CORRIDOR",
                                    event_id=m_lo.event_id,
                                    leg_a_market_id=m_lo.market_id,
                                    leg_a_side="YES",
                                    leg_b_market_id=m_hi.market_id,
                                    leg_b_side="NO",
                                    implication_proof="Over(L_low.5) + Under(L_high.5) >= $1.00 ($2.00 on integer middle)",
                                    route_plan=plan,
                                )
                            )

                # 4D. Single-Game Sports Regulation-Win vs Win-Incl-OT Corridor (`NO(RegWin) + YES(InclOT)`)
                # Blocks 2-legged aggregate ties, multi-game series (`Game 1-7`), and tournament stage traps!
                ma_ctx_4d = f"{ma.question} {ma.event_title} {ma.description}".strip()
                mb_ctx_4d = f"{mb.question} {mb.event_title} {mb.description}".strip()
                ma_hdr_4d = f"{ma.question} {ma.event_title}".strip()
                mb_hdr_4d = f"{mb.question} {mb.event_title}".strip()
                if (
                    std_yn
                    and not _TWO_LEG_AGGREGATE_TIE_RE.search(ma_ctx_4d)
                    and not _TWO_LEG_AGGREGATE_TIE_RE.search(mb_ctx_4d)
                    and not _NEGATED_PREDICATE_RE.search(ma_hdr_4d)
                    and not _NEGATED_PREDICATE_RE.search(mb_hdr_4d)
                ):
                    rw_a, ot_b = _REGWIN_TEAM_RE.match(ma.question.strip()), _INCL_OT_TEAM_RE.match(mb.question.strip())
                    rw_b, ot_a = _REGWIN_TEAM_RE.match(mb.question.strip()), _INCL_OT_TEAM_RE.match(ma.question.strip())
                    reg_m, ot_m, tm_rw, tm_ot = (None, None, "", "")
                    if rw_a and ot_b:
                        reg_m, ot_m = ma, mb
                        tm_rw, tm_ot = _normalize_stem(rw_a.group("team")), _normalize_stem(ot_b.group("team"))
                    elif rw_b and ot_a:
                        reg_m, ot_m = mb, ma
                        tm_rw, tm_ot = _normalize_stem(rw_b.group("team")), _normalize_stem(ot_a.group("team"))
                    if reg_m is not None and ot_m is not None and tm_rw and tm_rw == tm_ot:
                        plan = _upgrade_same_event_box_fitted(
                            box_id=f"V8_REG_OT_{reg_m.market_id}_{ot_m.market_id}",
                            leg_a_market_id=reg_m.market_id,
                            leg_a_side="NO",   # Not win in regulation
                            leg_a_target_book=reg_m.no_book,
                            leg_a_opp_book=reg_m.yes_book,
                            leg_a_fee=reg_m.fee_spec,
                            leg_b_market_id=ot_m.market_id,
                            leg_b_side="YES",  # Win incl. OT / lift trophy
                            leg_b_target_book=ot_m.yes_book,
                            leg_b_opp_book=ot_m.no_book,
                            leg_b_fee=ot_m.fee_spec,
                            shares=shares,
                            min_net_edge_per_share=live_min_net_edge_per_share,
                            lockup_hours=min(4.0, lock_h_s),
                            reconciled_nav_usd=reconciled_nav_usd,
                        )
                        if plan.routed_net_floor_per_share >= min_net_edge_per_share:
                            out.append(
                                V8StructuralBoxCandidate(
                                    structure_type="SPORTS_REGWIN_VS_INCL_OT_CORRIDOR",
                                    event_id=reg_m.event_id,
                                    leg_a_market_id=reg_m.market_id,
                                    leg_a_side="NO",
                                    leg_b_market_id=ot_m.market_id,
                                    leg_b_side="YES",
                                    implication_proof="RegWin(Team) => WinInclOT(Team) => NO(RegWin) + YES(InclOT) in {1, 2} ($2 on OT win)",
                                    route_plan=plan,
                                )
                            )

    out.sort(key=lambda c: c.route_plan.routed_net_floor_per_share, reverse=True)
    return out


# ============================================================================
# Engine 5 (`QUEUE_JUMP_HTM_OPTIMIZER`): Queue-Jump Tick & `0.999` HTM Recycler
# ============================================================================


@dataclass(frozen=True)
class PostClinchVelocityPlan:
    market_id: str
    winner_side: str
    eligible: bool
    veto_reason: str
    tick_regime: str  # "FINE_001_TICK" | "COARSE_01_PRE_FLIP_WINDOW"
    recommended_entry_action: str  # "POST_ONLY_QUEUE_JUMP" | "POST_ONLY_JOIN_L1" | "TAKER_SWEEP_PRE_TICK_FLIP" | "SKIP_CONGESTED_0999_WALL"
    optimal_entry_px: float
    estimated_entry_fill_prob: float
    recommended_exit_action: str  # "INSTANT_TAKER_INTO_0999_WALL" | "MAKER_HTM_0999_RECYCLE" | "HOLD_TO_UMA_SETTLEMENT"
    target_exit_net_px: float
    locked_net_edge_bps: float
    expected_cycle_hours: float
    expected_velocity_bps_per_hr: float
    clears_vm_hurdle: bool
    maker_rebate_telemetry_bps: float = 0.0


def optimize_post_clinch_queue_jump_and_recycle(
    *,
    market_id: str,
    winner_side: str,
    winner_book: V8NormalizedBook,
    fee_spec: FeeScheduleSpec,
    now_ts: float,
    event_end_ts: Optional[float],
    uma_status: str = "",
    uma_remaining_hours: float = 2.0,
    deterministic_clinch_verified: bool = False,
    order_shares: float = 15.0,
    min_locked_edge_bps: float = 25.0,
    reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD,
    max_early_proposal_lead_sec: float = 1800.0,
    force_coarse_01_tick: bool = False,
) -> PostClinchVelocityPlan:
    """
    Solves the empirical `BOND1` `3.4%` passive fill bottleneck and `2.2h` UMA lockup drag:
      1. **Early-Proposal Dispute Shield:** Blocks `uma_status == "proposed"` when `event_end_ts`
         is still in the future (`> now_ts + max_early_proposal_lead_sec`) without `deterministic_clinch_verified`
         (preventing multi-day dispute traps on premature political/macro UMA proposals).
      2. **Congested `$0.999` Wall Filter:** When `best_bid >= 0.999` with `>= $250` L1 queue, passive
         sub-`$0.999` bids have `< 1%` fill rate (`SKIP_CONGESTED_0999_WALL`).
      3. **`$0.01 -> $0.001` Tick-Flip & Queue-Jump Optimizer:** Evaluates stepping `+1` valid tick ahead of
         congested bids (honoring `force_coarse_01_tick` / `0.01` pre-flip books across all `bb`) and gates
         `INSTANT_TAKER_INTO_0999_WALL` strictly on a verified `>= 0.9985` resting bid wall (otherwise modeling
         honest `HOLD_TO_UMA_SETTLEMENT` over `uma_remaining_hours`).
    """
    init_tick_reg = "COARSE_01_PRE_FLIP_WINDOW" if (force_coarse_01_tick or winner_book.tick_size >= 0.009) else "FINE_001_TICK"
    ok_s, rsn_s = check_v8_market_safety_guard(market_ids=(market_id,), uma_statuses=(uma_status,))
    vm_hurdle = 0.0
    if not ok_s:
        return PostClinchVelocityPlan(
            market_id=market_id, winner_side=winner_side, eligible=False, veto_reason=rsn_s,
            tick_regime=init_tick_reg, recommended_entry_action="SKIP_CONGESTED_0999_WALL",
            optimal_entry_px=0.0, estimated_entry_fill_prob=0.0,
            recommended_exit_action="HOLD_TO_UMA_SETTLEMENT", target_exit_net_px=1.0,
            locked_net_edge_bps=0.0, expected_cycle_hours=2.0, expected_velocity_bps_per_hr=0.0,
            clears_vm_hurdle=False,
        )

    uma_l = str(uma_status or "").strip().lower()
    if uma_l == "proposed" and not deterministic_clinch_verified:
        if event_end_ts is not None and float(event_end_ts) > float(now_ts) + float(max_early_proposal_lead_sec):
            return PostClinchVelocityPlan(
                market_id=market_id, winner_side=winner_side, eligible=False,
                veto_reason="EARLY_UMA_PROPOSAL_DISPUTE_HAZARD",
                tick_regime=init_tick_reg, recommended_entry_action="SKIP_CONGESTED_0999_WALL",
                optimal_entry_px=0.0, estimated_entry_fill_prob=0.0,
                recommended_exit_action="HOLD_TO_UMA_SETTLEMENT", target_exit_net_px=1.0,
                locked_net_edge_bps=0.0, expected_cycle_hours=2.0, expected_velocity_bps_per_hr=0.0,
                clears_vm_hurdle=False,
            )

    if not deterministic_clinch_verified and uma_l != "proposed":
        return PostClinchVelocityPlan(
            market_id=market_id, winner_side=winner_side, eligible=False,
            veto_reason="UNCLINCHED_MARKET_NOT_ELIGIBLE",
            tick_regime=init_tick_reg, recommended_entry_action="SKIP_CONGESTED_0999_WALL",
            optimal_entry_px=0.0, estimated_entry_fill_prob=0.0,
            recommended_exit_action="HOLD_TO_UMA_SETTLEMENT", target_exit_net_px=1.0,
            locked_net_edge_bps=0.0, expected_cycle_hours=2.0, expected_velocity_bps_per_hr=0.0,
            clears_vm_hurdle=False,
        )

    bb = winner_book.best_bid
    ba = winner_book.best_ask
    bb_sz = winner_book.best_bid_size
    if bb is None or bb < 0.90:
        return PostClinchVelocityPlan(
            market_id=market_id, winner_side=winner_side, eligible=False,
            veto_reason="LOW_OR_EMPTY_WINNER_BID_ANOMALY",
            tick_regime=init_tick_reg, recommended_entry_action="SKIP_CONGESTED_0999_WALL",
            optimal_entry_px=0.0, estimated_entry_fill_prob=0.0,
            recommended_exit_action="HOLD_TO_UMA_SETTLEMENT", target_exit_net_px=1.0,
            locked_net_edge_bps=0.0, expected_cycle_hours=2.0, expected_velocity_bps_per_hr=0.0,
            clears_vm_hurdle=False,
        )

    # Enforce coarse `0.01` tick regime whenever `force_coarse_01_tick=True`, `winner_book.tick_size >= 0.01`, or `bb < 0.96`
    is_coarse_pre_flip = bool(force_coarse_01_tick or winner_book.tick_size >= 0.009 or bb < 0.96 - 1e-9)
    t_sz = 0.01 if is_coarse_pre_flip else 0.001
    tick_reg = "COARSE_01_PRE_FLIP_WINDOW" if is_coarse_pre_flip else "FINE_001_TICK"

    r_fee = fee_spec.rate if fee_spec.fees_enabled else 0.0
    net_0999_taker, _, _ = compute_net_sell_proceeds_per_share(0.999, fee_rate=r_fee, fee_exponent=fee_spec.exponent, is_maker=False)
    rem_uma_h = max(0.15, float(uma_remaining_hours))
    q_sh = max(DEFAULT_MIN_ORDER_SHARES, float(order_shares))
    has_actual_0999_bid_wall = bool(bb >= 0.9985 and bb_sz >= q_sh)

    # Hard skip when `$0.999` bid wall is already saturated
    if bb >= 0.9985 and bb_sz >= 250.0 and (ba is None or ba >= 0.999):
        return PostClinchVelocityPlan(
            market_id=market_id, winner_side=winner_side, eligible=False,
            veto_reason=f"CONGESTED_0999_WALL:size={bb_sz:.1f}",
            tick_regime=tick_reg, recommended_entry_action="SKIP_CONGESTED_0999_WALL",
            optimal_entry_px=round(math.floor((bb + 1e-9) / t_sz) * t_sz, 3), estimated_entry_fill_prob=0.01,
            recommended_exit_action="HOLD_TO_UMA_SETTLEMENT", target_exit_net_px=1.0,
            locked_net_edge_bps=round((1.0 - bb) * 10_000.0, 2), expected_cycle_hours=rem_uma_h,
            expected_velocity_bps_per_hr=0.1, clears_vm_hurdle=False,
        )

    best_plan: Optional[PostClinchVelocityPlan] = None
    dec_places = 2 if is_coarse_pre_flip else 3

    # Evaluate direct taker sweep on valid on-tick ask `ba_lim` alongside maker options so highest expected velocity wins
    if ba is not None and ba <= (0.99 if is_coarse_pre_flip else 0.996) + 1e-9:
        ba_lim = round(math.ceil((ba - 1e-9) / t_sz) * t_sz, dec_places)
        if ba_lim < 1.0 - 1e-9:
            t_cost_ps, _, _ = compute_net_buy_cost_per_delivered_share(ba_lim, fee_rate=r_fee, fee_exponent=fee_spec.exponent, is_maker=False)
            t_fill_p = 0.92
            if has_actual_0999_bid_wall:
                edge_taker_0999_bps = ((net_0999_taker - t_cost_ps) / t_cost_ps) * 10_000.0
                if edge_taker_0999_bps >= min_locked_edge_bps - 1e-9:
                    cyc_h = 0.15
                    exp_vel = (t_fill_p * edge_taker_0999_bps) / cyc_h
                    cand_t0999 = PostClinchVelocityPlan(
                        market_id=market_id, winner_side=winner_side, eligible=True, veto_reason="",
                        tick_regime=tick_reg, recommended_entry_action="TAKER_SWEEP_PRE_TICK_FLIP",
                        optimal_entry_px=ba_lim, estimated_entry_fill_prob=t_fill_p,
                        recommended_exit_action="INSTANT_TAKER_INTO_0999_WALL",
                        target_exit_net_px=round(net_0999_taker, 6),
                        locked_net_edge_bps=round(edge_taker_0999_bps, 2),
                        expected_cycle_hours=cyc_h, expected_velocity_bps_per_hr=round(exp_vel, 2),
                        clears_vm_hurdle=(exp_vel >= vm_hurdle),
                    )
                    best_plan = cand_t0999
            edge_taker_hold_bps = ((1.0 - t_cost_ps) / t_cost_ps) * 10_000.0
            if edge_taker_hold_bps >= min_locked_edge_bps - 1e-9:
                exp_vel_h = (t_fill_p * edge_taker_hold_bps) / rem_uma_h
                cand_thold = PostClinchVelocityPlan(
                    market_id=market_id, winner_side=winner_side, eligible=True, veto_reason="",
                    tick_regime=tick_reg, recommended_entry_action="TAKER_SWEEP_PRE_TICK_FLIP",
                    optimal_entry_px=ba_lim, estimated_entry_fill_prob=t_fill_p,
                    recommended_exit_action="HOLD_TO_UMA_SETTLEMENT",
                    target_exit_net_px=1.0,
                    locked_net_edge_bps=round(edge_taker_hold_bps, 2),
                    expected_cycle_hours=rem_uma_h, expected_velocity_bps_per_hr=round(exp_vel_h, 2),
                    clears_vm_hurdle=(exp_vel_h >= vm_hurdle),
                )
                if best_plan is None or cand_thold.expected_velocity_bps_per_hr > best_plan.expected_velocity_bps_per_hr:
                    best_plan = cand_thold

    # Optimize passive `postOnly` bid quantized strictly to `t_sz` (`0.01` when coarse, `0.001` when fine)
    cap_top = 0.99 if is_coarse_pre_flip else 0.996
    if ba is not None:
        ba_ceil = round(math.ceil((ba - 1e-9) / t_sz) * t_sz, dec_places)
        max_maker_bid = round(min(cap_top, ba_ceil - t_sz), dec_places)
    else:
        max_maker_bid = cap_top

    bb_aligned = round(math.floor((bb + 1e-9) / t_sz) * t_sz, dec_places)
    candidates_px: List[Tuple[str, float, float]] = []
    join_prob = min(0.65, max(0.034, 0.45 * (q_sh / (q_sh + max(0.0, bb_sz)))))
    if 0.90 <= bb_aligned <= max_maker_bid + 1e-9:
        candidates_px.append(("POST_ONLY_JOIN_L1", bb_aligned, join_prob))
    jump_px = round(bb_aligned + t_sz, dec_places)
    # Note: if `jump_px >= 0.96` while book was only coarse due to `bb < 0.96` (NOT `force_coarse_01_tick` or `tick_size>=0.01`),
    # stepping onto `0.96` stays whole-cent aligned anyway (`0.96`). On `force_coarse_01_tick`, steps strictly by `0.01` (`0.96 -> 0.97 -> 0.98 -> 0.99`).
    if jump_px <= max_maker_bid + 1e-9:
        candidates_px.append(("POST_ONLY_QUEUE_JUMP", jump_px, 0.58))

    for act_name, b_px, p_fill in candidates_px:
        reb_bps = round((fee_spec.estimated_maker_rebate_per_share(b_px) / b_px) * 10_000.0, 2)
        # Gate `INSTANT_TAKER_INTO_0999_WALL` strictly on an actual `>= 0.9985` resting bid wall!
        if has_actual_0999_bid_wall:
            exit_options = [
                ("INSTANT_TAKER_INTO_0999_WALL", net_0999_taker, 0.18),
                ("HOLD_TO_UMA_SETTLEMENT", 1.000, rem_uma_h),
            ]
        else:
            exit_options = [
                ("HOLD_TO_UMA_SETTLEMENT", 1.000, rem_uma_h),
            ]
        for ex_act, ex_px, cyc_h in exit_options:
            edge_bps = ((ex_px - b_px) / b_px) * 10_000.0
            if edge_bps < min_locked_edge_bps - 1e-9:
                continue
            exp_vel = (p_fill * edge_bps) / max(0.10, cyc_h)
            plan = PostClinchVelocityPlan(
                market_id=market_id,
                winner_side=winner_side,
                eligible=True,
                veto_reason="",
                tick_regime=tick_reg,
                recommended_entry_action=act_name,
                optimal_entry_px=round(b_px, dec_places),
                estimated_entry_fill_prob=round(p_fill, 4),
                recommended_exit_action=ex_act,
                target_exit_net_px=round(ex_px, 6),
                locked_net_edge_bps=round(edge_bps, 2),
                expected_cycle_hours=round(cyc_h, 4),
                expected_velocity_bps_per_hr=round(exp_vel, 2),
                clears_vm_hurdle=(exp_vel >= vm_hurdle),
                maker_rebate_telemetry_bps=reb_bps,
            )
            if best_plan is None or plan.expected_velocity_bps_per_hr > best_plan.expected_velocity_bps_per_hr:
                best_plan = plan

    if best_plan is not None:
        return best_plan

    return PostClinchVelocityPlan(
        market_id=market_id, winner_side=winner_side, eligible=False,
        veto_reason="SUB_MIN_LOCKED_EDGE_AT_ALL_TICKS",
        tick_regime=tick_reg, recommended_entry_action="SKIP_CONGESTED_0999_WALL",
        optimal_entry_px=round(math.floor((bb + 1e-9) / t_sz) * t_sz, dec_places), estimated_entry_fill_prob=0.0,
        recommended_exit_action="HOLD_TO_UMA_SETTLEMENT", target_exit_net_px=1.0,
        locked_net_edge_bps=0.0, expected_cycle_hours=rem_uma_h, expected_velocity_bps_per_hr=0.0,
        clears_vm_hurdle=False,
    )


def evaluate_open_carry_0999_instant_recycle(
    *,
    entry_cost_per_share: float,
    shares: float,
    winner_book: V8NormalizedBook,
    fee_spec: FeeScheduleSpec,
    remaining_uma_hours: float,
    queued_next_opportunity_bps_per_hr: float = 40.0,
    min_locked_profit_per_share: float = 0.001,
) -> Dict[str, Any]:
    """
    Evaluates an ALREADY-HELD `BOND1` / `MKR_LOCK1` / `W_PRUNE1` winner position against a live
    `$0.998-$0.999` institutional bid wall:
      Should we immediately taker-sell into `winner_book.bids` now (`0.1s` cash release) vs hold
      `remaining_uma_hours` for `$1.00`?
    Guarantees `net_proceeds_per_share >= entry_cost_per_share + min_locked_profit_per_share` (`0` loss!).
    """
    q = float(shares or 0.0)
    basis = float(entry_cost_per_share or 0.0)
    rem_h = max(0.05, float(remaining_uma_hours or 1.0))
    w_sell = walk_l2_sell_proceeds_for_shares(winner_book, q, fee_spec)
    if w_sell is None or q <= 0.0 or basis <= 0.0:
        return {"should_recycle_now": False, "reason": "NO_BID_LIQUIDITY"}

    net_ps = w_sell[0] / q
    locked_profit_ps = net_ps - basis
    if locked_profit_ps < float(min_locked_profit_per_share) - 1e-9:
        return {
            "should_recycle_now": False,
            "reason": f"BELOW_PROFIT_FLOOR:{locked_profit_ps:.5f}",
            "net_exit_px": round(net_ps, 6),
        }

    forfeited_bps = max(0.0, (1.0 - net_ps) / net_ps) * 10_000.0
    hold_remaining_bps_hr = forfeited_bps / rem_h
    should_exit = bool(float(queued_next_opportunity_bps_per_hr) > hold_remaining_bps_hr)
    return {
        "should_recycle_now": should_exit,
        "reason": "RECYCLE_DOMINATES_UMA_WAIT" if should_exit else "HOLD_REMAINING_YIELD_HIGHER",
        "net_exit_px": round(net_ps, 6),
        "locked_net_profit_usd": round(locked_profit_ps * q, 6),
        "forfeited_remaining_bps": round(forfeited_bps, 2),
        "hold_remaining_bps_per_hr": round(hold_remaining_bps_hr, 2),
        "redeploy_bps_per_hr": round(float(queued_next_opportunity_bps_per_hr), 2),
    }


# ============================================================================
# Engine 6 (`NR_CLINCH_CONVERT_RECYCLER`): Instant NegRisk UMA-Bypass Convert
# ============================================================================


@dataclass(frozen=True)
class NegRiskClinchConvertPlan:
    event_id: str
    winner_market_id: str
    burned_no_market_ids: Tuple[str, str]
    shares: float
    total_no_buy_cost_usd: float
    instant_convert_cash_usd: float
    winner_yes_sell_proceeds_usd: float
    net_instant_profit_usd: float
    net_edge_bps: float
    velocity_bps_per_hr: float
    d007_live_eligible: bool


def evaluate_negrisk_post_clinch_convert_recycler(
    *,
    event_id: str,
    outcomes: Sequence[V8NegRiskOutcomeInput],
    clinched_winner_market_id: str,
    event_neg_risk: bool = True,
    event_neg_risk_augmented: bool = False,
    expected_market_count: Optional[int] = None,
    skipped_unresolved_sibling_count: int = 0,
    shares: float = 10.0,
    negrisk_fee_bips: int = 0,
    min_net_profit_usd: float = 0.02,
    reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD,
    deterministic_clinch_verified: bool = False,
    now_ts: float = 0.0,
    event_end_ts: Optional[float] = None,
    max_early_proposal_lead_sec: float = 1800.0,
) -> Optional[NegRiskClinchConvertPlan]:
    """
    Novel V8 Engine (`NR_CLINCH_CONVERT_RECYCLER`):
    On a verified closed `N == 3` NegRisk slate (e.g., 3-way soccer `Home / Draw / Away`) once
    outcome `w` has deterministically clinched (`YES_w -> $1.00`, `NO_a -> $1.00`, `NO_b -> $1.00`):
      - Buy `NO_a` + `NO_b` (`2` CLOB legs -> `D-007` sub-`$500` NAV compliant!),
      - Call gasless `NegRiskAdapterV2.convertPositions({a, b})` -> instantly receives
        `$1.00 * q * (1 - c)` `pUSD` cash + `q * (1 - c)` shares of `YES_w`,
      - Immediately FOK-sell `YES_w` into the deep `$0.998-$0.999` headline winner bid wall!
    Safety invariant: Because a raced `YES_w` FOK sell leaves Dominus holding `YES_w` to settlement,
    requires either `deterministic_clinch_verified=True` or a non-premature `w_out.uma_status == "proposed"`
    plus `w_out.yes_book.best_bid >= 0.95`.
    """
    ok_nr, _ = verify_closed_intact_negrisk_slate(
        outcomes,
        event_neg_risk=event_neg_risk,
        event_neg_risk_augmented=event_neg_risk_augmented,
        expected_market_count=expected_market_count,
        skipped_unresolved_sibling_count=skipped_unresolved_sibling_count,
    )
    if not ok_nr or len(outcomes) != 3:
        return None

    win_outs = [o for o in outcomes if o.market_id == clinched_winner_market_id]
    lose_outs = [o for o in outcomes if o.market_id != clinched_winner_market_id]
    if len(win_outs) != 1 or len(lose_outs) != 2:
        return None

    w_out = win_outs[0]
    w_uma = str(w_out.uma_status or "").strip().lower()
    if (w_out.yes_book.best_bid or 0.0) < 0.95:
        return None
    if not deterministic_clinch_verified:
        if w_uma != "proposed":
            return None
        if event_end_ts is not None and float(now_ts) > 0.0 and float(event_end_ts) > float(now_ts) + float(max_early_proposal_lead_sec):
            return None
    l1, l2 = lose_outs[0], lose_outs[1]
    q = float(math.floor(max(DEFAULT_MIN_ORDER_SHARES, float(shares)) + 1e-9))
    c_fee = max(0.0, min(0.10, float(negrisk_fee_bips or 0) / 10_000.0))
    one_minus_c = 1.0 - c_fee

    w_no1 = walk_l2_buy_cost_for_net_shares(l1.no_book, q, l1.fee_spec)
    w_no2 = walk_l2_buy_cost_for_net_shares(l2.no_book, q, l2.fee_spec)
    if w_no1 is None or w_no2 is None:
        return None

    out_sh = q * one_minus_c
    if out_sh < max(DEFAULT_MIN_ORDER_SHARES, w_out.yes_book.min_order_size) - 1e-9:
        return None
    w_yes_sell = walk_l2_sell_proceeds_for_shares(w_out.yes_book, out_sh, w_out.fee_spec)
    if w_yes_sell is None:
        return None

    tot_cost = w_no1[0] + w_no2[0]
    conv_cash = 1.0 * out_sh
    yes_rev = w_yes_sell[0]
    net_prof = (conv_cash + yes_rev) - tot_cost
    if net_prof < float(min_net_profit_usd) - 1e-9:
        return None

    cap_usd = compute_v8_reconciled_concentration_cap_usd(
        reconciled_nav_usd,
        is_two_leg_opposing_box=True,
    )
    ebps = (net_prof / tot_cost) * 10_000.0
    hold_h = 6.0 / 3600.0
    return NegRiskClinchConvertPlan(
        event_id=str(event_id),
        winner_market_id=w_out.market_id,
        burned_no_market_ids=(l1.market_id, l2.market_id),
        shares=q,
        total_no_buy_cost_usd=round(tot_cost, 6),
        instant_convert_cash_usd=round(conv_cash, 6),
        winner_yes_sell_proceeds_usd=round(yes_rev, 6),
        net_instant_profit_usd=round(net_prof, 6),
        net_edge_bps=round(ebps, 2),
        velocity_bps_per_hr=round(ebps / hold_h, 2),
        d007_live_eligible=bool(tot_cost <= cap_usd + 1e-6),
    )


def serialize_v8_object(obj: Any) -> Dict[str, Any]:
    """Deterministic stdlib dataclass serializer for JSON / CLI reporting."""
    return asdict(obj)


# Bound against `alpha_124_shadow_daemon` module `globals()` via `_bind_a124_method`:
import asyncio

_parse_clob_tokens: Any = None
find_state_matrix_dominance_boxes: Any = None
walk_equal_shares_dominance_box: Any = None
walk_equal_shares_multi_leg_box: Any = None
BANKROLL_TICKETS: Any = None
detect_lp2_seat_convert_implication_arbs: Any = None
detect_sp4_subperiod_and_ext_prop_boxes: Any = None
GLOBAL_GOVERNANCE_MANAGER: Any = None
detect_cal1_monotonic_boxes: Any = None
detect_multisport_ml_spread_polish_middles: Any = None
evaluate_ten1_tennis_opportunities: Any = None
fetch_espn_multisport_board_sync: Any = None
evaluate_cl1_soccer_tree_clinch_locks: Any = None
evaluate_cl1_multisport_corridor_clinch_locks: Any = None
classify_market_rule_dispute_risk: Any = None
extract_best_bid: Any = None
walk_l2_book_asks_depth_capped: Any = None


async def _a124__scan_frontier_v3_sleeves(self: Any, opps_out: List[Dict[str, Any]], now: float) -> None:
    # 7E. `LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG`: Midterm Seats, Tossup Cube, & Conditional Partitions (`0%` Fee)
    if self.lp2_implication_groups or self.lp2_events_by_slug:
        lp2_toks_set = {
            str(lg["token_id"])
            for _, lgs in self.lp2_implication_groups
            for lg in lgs
            if float(lg.get("end_ts") or 0.0) > now + 60
        }
        for sl_conv in (
            "republican-house-seats-after-the-2026-midterm-elections",
            "republican-senate-seats-after-the-2026-midterm-elections-927",
            "which-party-will-win-the-house-in-2026",
            "which-party-will-win-the-senate-in-2026",
        ):
            ev_cv = self.lp2_events_by_slug.get(sl_conv) or {}
            for m_cv in ev_cv.get("markets") or []:
                if not m_cv.get("closed"):
                    tk_cv = _parse_clob_tokens(m_cv)
                    if tk_cv:
                        lp2_toks_set.update(tk_cv)
        if lp2_toks_set:
            lp2_bks = await self.fetch_books_batch(sorted(lp2_toks_set), timeout=4.0)
            lp2_asks = {t: p for t, bk in lp2_bks.items() for p, s in [self._best_ask_sz(bk)] if p < 1.0 and p * s >= 8.0}
            for grp_name, grp_legs in self.lp2_implication_groups:
                bx_lp2 = find_state_matrix_dominance_boxes(grp_legs, lp2_asks, max_2leg_cost_net=1.045, max_3leg_cost_net=0.992)
                if bx_lp2:
                    b0_l2 = bx_lp2[0]
                    self._record_market_telemetry(
                        f"LP2_{grp_name}", 90.0,
                        {"type": "LP2_DAG_BOX_BEST", "group": grp_name, "n_legs": b0_l2["n_legs"], "label": b0_l2["label"], "net_box_l1": b0_l2["box_cost_net"], "jackpot_states": b0_l2["jackpot_states"]},
                        now_ts=now, sig=(b0_l2["label"], b0_l2["box_cost_net"]),
                    )
                for bx in bx_lp2[:6]:
                    if float(bx["box_cost_net"]) > 0.992:
                        continue
                    lgs_2 = bx["legs"]
                    if int(bx["n_legs"]) == 2:
                        la_2, lb_2 = lgs_2[0], lgs_2[1]
                        bka_2, bkb_2 = lp2_bks.get(la_2["token_id"]), lp2_bks.get(lb_2["token_id"])
                        if not bka_2 or not bkb_2:
                            continue
                        w_l2 = walk_equal_shares_dominance_box(
                            bka_2.get("asks") or [], bkb_2.get("asks") or [],
                            BANKROLL_TICKETS["T1000"]["LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG"],
                            float(la_2["fee_rate"]), float(lb_2["fee_rate"]),
                            fee_exponent_a=float(la_2["fee_exponent"]), fee_exponent_b=float(lb_2["fee_exponent"]),
                            max_box_cost_net=0.992, min_shares=6, min_box_notional_usd=5.5,
                        )
                        if w_l2.get("filled"):
                            dk_l2 = f"LP2_{grp_name}_{la_2['token_id'][-8:]}_{lb_2['token_id'][-8:]}"
                            opps_out.append({
                                "sleeve": "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG",
                                "market": f"{grp_name}: {bx['label']}",
                                "ask_vwap": w_l2["box_cost_net"], "p_model": float(bx["min_payout"]),
                                "net_edge": round(float(bx["min_payout"]) - float(w_l2["box_cost_net"]), 4),
                                "l1_usd": w_l2["l1_usd"], "close_ts": bx["close_ts"],
                            })
                            if (
                                self._can_emit_zero_loss_math_live("LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG", float(bx["close_ts"]), now)
                                and float(bx["min_payout"]) >= 1.0 - 1e-6
                                and float(w_l2["box_cost_net"]) <= 0.990
                                and la_2.get("market_id") != lb_2.get("market_id")
                                and 0.0 < (float(bx["close_ts"]) - now) <= 604800.0
                            ):
                                self.emit_live_two_leg_box_candidate(
                                    sleeve_source="LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG",
                                    box_type="MACRO_DOMINANCE",
                                    asset="MACRO",
                                    dedupe_key=dk_l2,
                                    leg_a=la_2,
                                    leg_b=lb_2,
                                    bk_a=bka_2,
                                    bk_b=bkb_2,
                                    close_ts=float(bx["close_ts"]),
                                    now_ts=now,
                                    k_low=100.0,
                                    k_high=101.0 if int(bx.get("jackpot_states") or 0) > 0 else 100.0,
                                )
                            await self.open_shadow_two_leg_box(
                                "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG", dk_l2, grp_name,
                                f"{grp_name}: {bx['label']}", la_2, lb_2, bka_2, bkb_2, float(bx["close_ts"]), 0.992,
                                {"is_two_leg_box": True, "group": grp_name, "guaranteed_payout": bx["min_payout"], "max_payout": bx["max_payout"], "jackpot_states": bx["jackpot_states"]},
                            )
                    elif int(bx["n_legs"]) == 3 and all(x["token_id"] in lp2_bks for x in lgs_2):
                        dk_l2_3 = f"LP2_3L_{grp_name}_{'_'.join(x['token_id'][-6:] for x in lgs_2)}"
                        w_l2_3 = walk_equal_shares_multi_leg_box(
                            [{"asks": lp2_bks[x["token_id"]].get("asks") or [], "fee_rate": float(x["fee_rate"]), "fee_exponent": float(x["fee_exponent"])} for x in lgs_2],
                            BANKROLL_TICKETS["T1000"]["LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG"], float(bx["min_payout"]), 0.992, min_shares=6, min_box_notional_usd=5.5,
                        )
                        if w_l2_3.get("filled"):
                            opps_out.append({
                                "sleeve": "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG",
                                "market": f"{grp_name} 3-Leg: {bx['label']}",
                                "ask_vwap": w_l2_3["box_cost_net"], "p_model": float(bx["min_payout"]),
                                "net_edge": round(float(bx["min_payout"]) - float(w_l2_3["box_cost_net"]), 4),
                                "l1_usd": w_l2_3["l1_usd"], "close_ts": bx["close_ts"],
                            })
                            await self.open_shadow_multi_leg_bundle(
                                "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG", dk_l2_3, grp_name,
                                f"{grp_name} 3-Leg: {bx['label']}", lgs_2, lp2_bks, float(bx["close_ts"]),
                                float(bx["min_payout"]), 0.992,
                                {"is_multi_leg_bundle": True, "guaranteed_payout": bx["min_payout"], "max_payout": bx["max_payout"]},
                            )
            conv_l2 = await asyncio.to_thread(
                detect_lp2_seat_convert_implication_arbs,
                self.lp2_events_by_slug, lp2_bks,
                BANKROLL_TICKETS["T1000"]["LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG"], 1.035,
            )
            if conv_l2:
                c0_l2 = conv_l2[0]
                self._record_market_telemetry(
                    f"LP2_CONV_{c0_l2['mode']}", 90.0,
                    {"type": "LP2_CONVERT_MIDDLE_SNAP", "mode": c0_l2["mode"], "synthetic_box_cost_net": c0_l2["synthetic_box_cost_net"], "shares_out": c0_l2["shares_out"]},
                    now_ts=now, sig=(c0_l2["mode"], c0_l2["synthetic_box_cost_net"]),
                )
                for cv in conv_l2:
                    if float(cv["synthetic_box_cost_net"]) <= 0.992:
                        m_no = int(cv["m_no_legs"])
                        guar_gross = float(m_no)
                        max_gross = float(m_no - 1) + 0.992
                        dk_cv2 = f"LP2_CV_{cv['mode']}"
                        opps_out.append({
                            "sleeve": "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG",
                            "market": cv["label"], "ask_vwap": cv["synthetic_box_cost_net"],
                            "p_model": 1.0, "net_edge": cv["guaranteed_floor_edge_ps"],
                            "l1_usd": cv["l1_usd"], "close_ts": cv["close_ts"],
                        })
                        await self.open_shadow_multi_leg_bundle(
                            "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG", dk_cv2, "LP2_CONVERT",
                            cv["label"], cv["legs"], lp2_bks, float(cv["close_ts"]),
                            guar_gross, max_gross,
                            {"is_multi_leg_bundle": True, "guaranteed_payout": guar_gross, "mode": cv["mode"], "index_set_int": cv["index_set_int"]},
                        )

    # 7F. `SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION` (2B/2C): `1H/Q1` Tie-Proof `ML+Dog` & `Steals/Blocks` Corridors (`0%` Fee)
    active_sub_nba = [s for s in self.nba_subperiod_slates.values() if s.settle_est_ts > now + 120]
    for sl_sub in active_sub_nba[:10]:
        sub_toks = [t for rgs in sl_sub.ext_props_by_player_stat.values() if len(rgs) >= 2 for r in rgs for t in (r.yes_token, r.no_token)]
        sub_toks += [t for sm in sl_sub.subperiod_markets if sm.period_scope in ("1H", "Q1") and sm.kind in ("ML", "SPREAD") for t in (sm.tok_0, sm.tok_1)]
        if not sub_toks:
            continue
        sub_bks = await self.fetch_books_batch(sorted(set(sub_toks)), timeout=3.5)
        sub_asks = {t: p for t, bk in sub_bks.items() for p, s in [self._best_ask_sz(bk)] if p < 1.0 and p * s >= 8.0}
        sub_boxes = detect_sp4_subperiod_and_ext_prop_boxes(sl_sub, sub_asks, max_box_cost_net=1.045)
        if sub_boxes:
            sb0 = sub_boxes[0]
            self._record_market_telemetry(
                f"SP4_SUB_{sl_sub.event_id}", 90.0,
                {"type": "SP4_SUBPERIOD_BOX_BEST", "game": sl_sub.title[:60], "mode": sb0["mode"], "label": sb0["label"], "net_box_l1": sb0["box_cost_net"]},
                now_ts=now, sig=(sb0["label"], sb0["box_cost_net"]),
            )
        for sbx in sub_boxes[:8]:
            if float(sbx["box_cost_net"]) > 0.992:
                continue
            la_s, lb_s = sbx["leg_a"], sbx["leg_b"]
            bka_s, bkb_s = sub_bks.get(la_s["token_id"]), sub_bks.get(lb_s["token_id"])
            if not bka_s or not bkb_s:
                continue
            w_sb = walk_equal_shares_dominance_box(
                bka_s.get("asks") or [], bkb_s.get("asks") or [],
                BANKROLL_TICKETS["T1000"]["SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION"],
                float(la_s["fee_rate"]), float(lb_s["fee_rate"]),
                fee_exponent_a=float(la_s.get("fee_exponent", 1.0)),
                fee_exponent_b=float(lb_s.get("fee_exponent", 1.0)),
                max_box_cost_net=0.992, min_shares=6, min_box_notional_usd=5.5,
            )
            if not w_sb.get("filled"):
                w_sb = walk_equal_shares_dominance_box(
                    bka_s.get("asks") or [], bkb_s.get("asks") or [],
                    BANKROLL_TICKETS["T100"]["SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION"],
                    float(la_s["fee_rate"]), float(lb_s["fee_rate"]),
                    fee_exponent_a=float(la_s.get("fee_exponent", 1.0)),
                    fee_exponent_b=float(lb_s.get("fee_exponent", 1.0)),
                    max_box_cost_net=0.992, min_shares=5, min_box_notional_usd=5.0,
                )
            if w_sb.get("filled"):
                dk_sb = f"SP4_SUB_{la_s['market_id']}_{lb_s['market_id']}"
                opps_out.append({
                    "sleeve": "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
                    "market": f"NBA [{sbx['mode']}] {sbx['label']}",
                    "ask_vwap": w_sb["box_cost_net"], "p_model": 1.0,
                    "net_edge": round(1.0 - float(w_sb["box_cost_net"]), 4),
                    "l1_usd": w_sb["l1_usd"], "close_ts": sbx["close_ts"],
                })
                if (
                    self._can_emit_zero_loss_math_live("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", float(sbx["close_ts"]), now)
                    and float(w_sb["box_cost_net"]) <= 0.990
                    and la_s.get("market_id") != lb_s.get("market_id")
                    and 0.0 < (float(sbx["close_ts"]) - now) <= 259200.0
                ):
                    def _extract_sp4_strike(leg_d: Mapping[str, Any], default_val: float) -> float:
                        for k_st in ("strike", "line", "threshold", "margin"):
                            rv = leg_d.get(k_st)
                            if rv is not None and str(rv).strip() != "":
                                try:
                                    return float(rv)
                                except (TypeError, ValueError):
                                    pass
                        m_num = re.search(r"([+-]?\d+(?:\.\d+)?)", str(leg_d.get("label") or ""))
                        if m_num:
                            try:
                                return float(m_num.group(1))
                            except ValueError:
                                pass
                        return default_val

                    _sp4_ka = _extract_sp4_strike(la_s, 0.5)
                    _sp4_kb = _extract_sp4_strike(lb_s, _sp4_ka + 1.0)
                    _sp4_klow = min(_sp4_ka, _sp4_kb)
                    _sp4_khigh = max(_sp4_ka, _sp4_kb) if abs(_sp4_kb - _sp4_ka) > 1e-6 else (_sp4_klow + 0.5)
                    self.emit_live_two_leg_box_candidate(
                        sleeve_source="SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
                        box_type="SPORTS_CORRIDOR",
                        asset="NBA",
                        dedupe_key=dk_sb,
                        leg_a=la_s,
                        leg_b=lb_s,
                        bk_a=bka_s,
                        bk_b=bkb_s,
                        close_ts=float(sbx["close_ts"]),
                        now_ts=now,
                        k_low=_sp4_klow,
                        k_high=_sp4_khigh,
                    )
                await self.open_shadow_two_leg_box(
                    "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", dk_sb, "NBA_SUBPERIOD",
                    f"{sl_sub.title} [{sbx['label']}]", la_s, lb_s, bka_s, bkb_s, float(sbx["close_ts"]), 0.992,
                    {"is_two_leg_box": True, "mode": sbx["mode"]},
                )

    # 7G. `CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX`: Survival, Cumulative Deadline, & Scalar Ladders
    _allow_scalar_lad = bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes", {}).get("enable_rt_mono1_scalar_ladders", True))
    active_cal = [
        sp for sp in self.cal1_ladders.values()
        if sp.rungs and sp.rungs[-1].end_ts > now + 120 and (_allow_scalar_lad or "SCALAR" not in str(sp.ladder_kind or "").upper())
    ]
    if active_cal:
        cal_toks = sorted({t for sp in active_cal for r in sp.rungs for t in (r.yes_token, r.no_token)})
        cal_bks = await self.fetch_books_batch(cal_toks, timeout=4.0)
        cal_asks = {t: p for t, bk in cal_bks.items() for p, s in [self._best_ask_sz(bk)] if p < 1.0 and s >= 8.0 and p * s >= 1.05}
        _cal_boxes_seen = 0
        _cal_live_emitted = False
        _cal_long_tte_seen = False
        for sp_cal in active_cal:
            cal_boxes = detect_cal1_monotonic_boxes(sp_cal, cal_asks, max_box_cost_net=1.15)
            if cal_boxes:
                _cal_boxes_seen += len(cal_boxes)
                cb0 = cal_boxes[0]
                self._record_market_telemetry(
                    f"CAL1_{sp_cal.event_id}", 90.0,
                    {"type": "CAL1_LADDER_BOX_BEST", "kind": sp_cal.ladder_kind, "label": cb0["label"], "net_box_l1": cb0["box_cost_net"]},
                    now_ts=now, sig=(cb0["label"], cb0["box_cost_net"]),
                )
            for cbx in cal_boxes[:6]:
                la_c, lb_c = cbx["leg_a"], cbx["leg_b"]
                bka_c, bkb_c = cal_bks.get(la_c["token_id"]), cal_bks.get(lb_c["token_id"])
                if not bka_c or not bkb_c:
                    continue
                if float(cbx["box_cost_net"]) > 0.992:
                    from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _ggm_cal

                    _cal_xm_max_fee = max(
                        0.0,
                        min(
                            0.075,
                            float(
                                _ggm_cal.snapshot.get("riskless_boxes", {}).get(
                                    "xm_passive_maker_max_hedge_fee_rate", 0.075
                                )
                                or 0.0
                            ),
                        ),
                    )
                    _cal_max_fr = max(float(la_c.get("fee_rate", 0.0)), float(lb_c.get("fee_rate", 0.0)))
                    if (
                        float(cbx["box_cost_net"]) <= 1.15
                        and _cal_max_fr <= (_cal_xm_max_fee + 1e-9)
                        and la_c.get("market_id") != lb_c.get("market_id")
                        and (float(cbx.get("early_leg_close_ts") or cbx["close_ts"]) - now) >= 65.0
                    ):
                        _cal_xm_ambig = False
                        if sp_cal.ladder_kind == "SCALAR_ABOVE":
                            from src.polymarket_research.full_throttle_pipeline import has_ambiguous_numeric_barrier_direction

                            _cal_xm_ambig = has_ambiguous_numeric_barrier_direction(
                                [
                                    str(la_c.get("question") or la_c.get("label") or ""),
                                    str(lb_c.get("question") or lb_c.get("label") or ""),
                                ],
                                [
                                    str(la_c.get("description") or ""),
                                    str(lb_c.get("description") or ""),
                                ],
                                source_module="riskless_frontier_v3_engine",
                            )
                        if not _cal_xm_ambig and hasattr(self, "post_xm_passive_maker_anchor"):
                            self.post_xm_passive_maker_anchor(
                                sleeve_source="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                                asset="MACRO",
                                dedupe_key=f"XMP_CAL1_{la_c['market_id']}_{lb_c['market_id']}",
                                leg_a=la_c,
                                leg_b=lb_c,
                                bk_a=bka_c,
                                bk_b=bkb_c,
                                close_ts=float(cbx["close_ts"]),
                                title=str(cbx["label"]),
                                now_ts=now,
                                prefetched_books=cal_bks,
                            )
                        if float(cbx["box_cost_net"]) <= 1.035 and _cal_max_fr == 0.0:
                            self.post_zero_fee_maker_anchor_box(
                                "CAL1_LADDER",
                                "MACRO",
                                f"ZF_CAL1_{la_c['market_id']}_{lb_c['market_id']}",
                                la_c,
                                lb_c,
                                bka_c,
                                bkb_c,
                                float(cbx["close_ts"]),
                                str(cbx["label"]),
                                now,
                                prefetched_books=cal_bks,
                            )
                    continue
                w_cb = walk_equal_shares_dominance_box(
                    bka_c.get("asks") or [], bkb_c.get("asks") or [],
                    BANKROLL_TICKETS["T1000"]["CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"],
                    float(la_c["fee_rate"]), float(lb_c["fee_rate"]),
                    fee_exponent_a=float(la_c["fee_exponent"]), fee_exponent_b=float(lb_c["fee_exponent"]),
                    max_box_cost_net=0.992, min_shares=6, min_box_notional_usd=5.5,
                )
                dk_cb = f"CAL1_{la_c['market_id']}_{lb_c['market_id']}"
                _cal_rem = float(cbx["close_ts"]) - now
                _cal_cap = 0.992 if _cal_rem <= 172800.0 else 0.988
                _cal_box = w_cb if (w_cb.get("filled") and float(w_cb["box_cost_net"]) <= _cal_cap) else self._walk_2l_live_clip(bka_c, bkb_c, la_c, lb_c, _cal_cap)
                if _cal_rem > 604800.0:
                    _cal_long_tte_seen = True
                if (
                    _cal_box.get("filled")
                    and float(_cal_box["box_cost_net"]) <= _cal_cap
                    and self._can_emit_zero_loss_math_live("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", float(cbx["close_ts"]), now)
                    and la_c.get("market_id") != lb_c.get("market_id")
                    and 0.0 < _cal_rem <= 604800.0
                    and (float(cbx.get("early_leg_close_ts") or cbx["close_ts"]) - now) >= 60.0
                ):
                    if sp_cal.ladder_kind == "SCALAR_ABOVE":
                        from src.polymarket_research.full_throttle_pipeline import has_ambiguous_numeric_barrier_direction

                        if has_ambiguous_numeric_barrier_direction(
                            [
                                str(la_c.get("question") or la_c.get("label") or ""),
                                str(lb_c.get("question") or lb_c.get("label") or ""),
                            ],
                            [
                                str(la_c.get("description") or ""),
                                str(lb_c.get("description") or ""),
                            ],
                            source_module="riskless_frontier_v3_engine",
                        ):
                            continue
                    if self.emit_live_two_leg_box_candidate(
                        sleeve_source="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                        box_type="MACRO_DOMINANCE",
                        asset="MACRO",
                        dedupe_key=dk_cb,
                        leg_a=la_c,
                        leg_b=lb_c,
                        bk_a=bka_c,
                        bk_b=bkb_c,
                        close_ts=float(cbx["close_ts"]),
                        now_ts=now,
                        k_low=float(la_c["strike"]) if la_c.get("strike") is not None else 0.0,
                        k_high=float(lb_c["strike"]) if lb_c.get("strike") is not None else 101.0,
                        max_box_cost_override=_cal_cap,
                        extra_fields={
                            "leg_a_deadline_ts": float(la_c.get("end_ts") or cbx["close_ts"]),
                            "leg_b_deadline_ts": float(lb_c.get("end_ts") or cbx["close_ts"]),
                        },
                    ):
                        _cal_live_emitted = True
                if w_cb.get("filled"):
                    opps_out.append({
                        "sleeve": "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                        "market": cbx["label"], "ask_vwap": w_cb["box_cost_net"], "p_model": 1.0,
                        "net_edge": round(1.0 - float(w_cb["box_cost_net"]), 4),
                        "l1_usd": w_cb["l1_usd"], "close_ts": cbx["close_ts"],
                    })
                    await self.open_shadow_two_leg_box(
                        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", dk_cb, f"CAL1_{sp_cal.ladder_kind}",
                        cbx["label"], la_c, lb_c, bka_c, bkb_c, float(cbx["close_ts"]), 0.992,
                        {"is_two_leg_box": True, "mode": cbx["mode"], "ladder_kind": sp_cal.ladder_kind},
                    )
        if not _cal_live_emitted and hasattr(self, "_record_zero_fill_model_reason"):
            self._record_zero_fill_model_reason(
                "OUTSIDE_168H_TTE" if _cal_long_tte_seen else ("L1_ASK_SUM_ABOVE_PAR" if _cal_boxes_seen > 0 else "THIN_BOOK_OR_NO_COMPAT_PAIR"),
                "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
            )

    # 7H. `LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX`: 11-State NFL Exact-Margin + Multi-Sport Tie-Proof Polish Middles
    for nfl_b in list(self.lp1_nfl_em_bundles.values())[:32]:
        if float(nfl_b["end_ts"]) <= now + 60:
            continue
        nfl_toks = sorted({str(lg["token_id"]) for lg in nfl_b["legs"]})
        nfl_bks = await self.fetch_books_batch(nfl_toks, timeout=3.5)
        nfl_asks = {t: p for t, bk in nfl_bks.items() for p, s in [self._best_ask_sz(bk)] if p < 1.0 and p * s >= 8.0}
        nfl_boxes = find_state_matrix_dominance_boxes(nfl_b["legs"], nfl_asks, max_2leg_cost_net=1.045, max_3leg_cost_net=0.990)
        if nfl_boxes:
            nb0 = nfl_boxes[0]
            self._record_market_telemetry(
                f"LP1_NFL_EM_{nfl_b['event_id']}", 90.0,
                {"type": "LP1_NFL_EM_BOX_BEST", "game": nfl_b["title"][:60], "n_legs": nb0["n_legs"], "label": nb0["label"], "net_box_l1": nb0["box_cost_net"]},
                now_ts=now, sig=(nb0["label"], nb0["box_cost_net"]),
            )
        for nbx in nfl_boxes[:6]:
            if float(nbx["box_cost_net"]) > 0.990 or int(nbx["n_legs"]) != 2:
                continue
            la_nf, lb_nf = nbx["legs"][0], nbx["legs"][1]
            bka_nf, bkb_nf = nfl_bks.get(la_nf["token_id"]), nfl_bks.get(lb_nf["token_id"])
            if not bka_nf or not bkb_nf:
                continue
            w_nf = walk_equal_shares_dominance_box(
                bka_nf.get("asks") or [], bkb_nf.get("asks") or [],
                BANKROLL_TICKETS["T1000"]["LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX"],
                float(la_nf["fee_rate"]), float(lb_nf["fee_rate"]),
                fee_exponent_a=float(la_nf["fee_exponent"]), fee_exponent_b=float(lb_nf["fee_exponent"]),
                max_box_cost_net=0.990, min_shares=6, min_box_notional_usd=5.5,
            )
            if w_nf.get("filled"):
                dk_nf = f"LP1_NFLEM_{nfl_b['event_id']}_{la_nf['token_id'][-8:]}_{lb_nf['token_id'][-8:]}"
                opps_out.append({
                    "sleeve": "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
                    "market": f"NFL EM [{nfl_b['title']}]: {nbx['label']}",
                    "ask_vwap": w_nf["box_cost_net"], "p_model": 1.0,
                    "net_edge": round(1.0 - float(w_nf["box_cost_net"]), 4),
                    "l1_usd": w_nf["l1_usd"], "close_ts": nbx["close_ts"],
                })
                _lp1_nf_start_ts = self._resolve_lp1_game_start_ts(nfl_b)
                _lp1_nf_in_play = bool(_lp1_nf_start_ts > 0.0 and now >= (_lp1_nf_start_ts - 60.0))
                _lp1_nf_cap = 0.992 if max(float(la_nf["fee_rate"]), float(lb_nf["fee_rate"])) == 0.0 else 0.990
                if (
                    not _lp1_nf_in_play
                    and self._can_emit_zero_loss_math_live("LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", float(nbx["close_ts"]), now)
                    and float(nbx.get("min_payout", 1.0)) >= 1.0 - 1e-6
                    and float(w_nf["box_cost_net"]) <= _lp1_nf_cap
                    and la_nf.get("market_id") != lb_nf.get("market_id")
                    and 0.0 < (float(nbx["close_ts"]) - now) <= 604800.0
                ):
                    self.emit_live_two_leg_box_candidate(
                        sleeve_source="LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
                        box_type="SPORTS_CORRIDOR",
                        asset="NFL",
                        dedupe_key=dk_nf,
                        leg_a=la_nf,
                        leg_b=lb_nf,
                        bk_a=bka_nf,
                        bk_b=bkb_nf,
                        close_ts=float(nbx["close_ts"]),
                        now_ts=now,
                        k_low=100.0,
                        k_high=101.0 if float(nbx.get("max_payout", 1.0)) > 1.05 else 100.0,
                        max_box_cost_override=_lp1_nf_cap,
                        extra_fields={"game_start_ts": _lp1_nf_start_ts, "in_play_sports": _lp1_nf_in_play},
                    )
                await self.open_shadow_two_leg_box(
                    "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", dk_nf, "NFL_EM",
                    f"{nfl_b['title']} [{nbx['label']}]", la_nf, lb_nf, bka_nf, bkb_nf, float(nbx["close_ts"]), 0.990,
                    {"is_two_leg_box": True, "mode": "NFL_EXACT_MARGIN_DOMINANCE", "max_payout": nbx["max_payout"]},
                )

    ms_pm_evts = list(self.multisport_raw_events.values())[:64]
    if ms_pm_evts:
        ms_pm_toks: List[str] = []
        for _, ev_ms in ms_pm_evts:
            for m_ms in ev_ms.get("markets") or []:
                if not m_ms.get("closed") and str(m_ms.get("sportsMarketType") or "").lower() in (
                    "moneyline", "spreads", "first_half_moneyline", "first_half_spreads", "q1_moneyline", "q1_spreads"
                ):
                    tk_ms = _parse_clob_tokens(m_ms)
                    if tk_ms:
                        ms_pm_toks.extend(tk_ms)
        if ms_pm_toks:
            ms_pm_bks = await self.fetch_books_batch(sorted(set(ms_pm_toks)), timeout=3.5)
            ms_pm_asks = {t: p for t, bk in ms_pm_bks.items() for p, s in [self._best_ask_sz(bk)] if p < 1.0 and p * s >= 8.0}
            for sp_tag_m, ev_ms in ms_pm_evts:
                pm_boxes = detect_multisport_ml_spread_polish_middles(ev_ms, ms_pm_asks, sport_hint=sp_tag_m, max_box_cost_net=1.04)
                for pbx in pm_boxes[:4]:
                    if float(pbx["box_cost_net"]) > 0.988:
                        continue
                    la_p, lb_p = pbx["leg_a"], pbx["leg_b"]
                    bka_p, bkb_p = ms_pm_bks.get(la_p["token_id"]), ms_pm_bks.get(lb_p["token_id"])
                    if not bka_p or not bkb_p:
                        continue
                    w_pm = walk_equal_shares_dominance_box(
                        bka_p.get("asks") or [], bkb_p.get("asks") or [],
                        BANKROLL_TICKETS["T1000"]["LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX"],
                        float(la_p["fee_rate"]), float(lb_p["fee_rate"]),
                        fee_exponent_a=float(la_p["fee_exponent"]), fee_exponent_b=float(lb_p["fee_exponent"]),
                        max_box_cost_net=0.988, min_shares=6, min_box_notional_usd=5.5,
                    )
                    if w_pm.get("filled"):
                        dk_pm = f"LP1_MSPM_{la_p['market_id']}_{lb_p['market_id']}"
                        opps_out.append({
                            "sleeve": "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
                            "market": pbx["label"], "ask_vwap": w_pm["box_cost_net"], "p_model": 1.0,
                            "net_edge": round(1.0 - float(w_pm["box_cost_net"]), 4),
                            "l1_usd": w_pm["l1_usd"], "close_ts": pbx["close_ts"],
                        })
                        _lp1_pm_start_ts = self._resolve_lp1_game_start_ts(pbx, ev_ms)
                        _lp1_pm_in_play = bool(_lp1_pm_start_ts > 0.0 and now >= (_lp1_pm_start_ts - 60.0))
                        if (
                            not _lp1_pm_in_play
                            and self._can_emit_zero_loss_math_live("LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", float(pbx["close_ts"]), now)
                            and la_p.get("market_id") != lb_p.get("market_id")
                            and 0.0 < (float(pbx["close_ts"]) - now) <= 604800.0
                        ):
                            self.emit_live_two_leg_box_candidate(
                                sleeve_source="LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
                                box_type="SPORTS_CORRIDOR",
                                asset=str(sp_tag_m).upper(),
                                dedupe_key=dk_pm,
                                leg_a=la_p,
                                leg_b=lb_p,
                                bk_a=bka_p,
                                bk_b=bkb_p,
                                close_ts=float(pbx["close_ts"]),
                                now_ts=now,
                                k_low=100.0,
                                k_high=101.0,
                                extra_fields={"game_start_ts": _lp1_pm_start_ts, "in_play_sports": _lp1_pm_in_play},
                            )
                        await self.open_shadow_two_leg_box(
                            "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", dk_pm, f"{sp_tag_m}_MIDDLE",
                            pbx["label"], la_p, lb_p, bka_p, bkb_p, float(pbx["close_ts"]), 0.988,
                            {"is_two_leg_box": True, "mode": pbx["mode"]},
                        )

    if ms_pm_evts:
        await self._scan_multisport_novel_polytopes_and_corners(
            opps_out, [ev_ms for _, ev_ms in ms_pm_evts], ms_pm_bks if ms_pm_toks else {}, ms_pm_asks if ms_pm_toks else {}, now
        )

    # 7I. `TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR`: ATP/WTA BO3 Retirement-Immune Set/Match Corridors & `1-1` Split Box
    active_ten = [t for t in self.tennis_specs.values() if t.end_ts > now + 60]
    if active_ten:
        ten_toks: List[str] = []
        for sp_t in active_ten[:25]:
            for rgs_t in sp_t.totals_by_scope.values():
                for r_t in rgs_t:
                    ten_toks.extend([r_t.over_token, r_t.under_token])
            for tk_opt in (
                sp_t.set1_a_token, sp_t.set1_b_token, sp_t.set2_a_token, sp_t.set2_b_token,
                sp_t.sets_ou25_over_token, sp_t.sets_ou25_under_token, sp_t.comp_yes_token, sp_t.comp_no_token,
            ):
                if tk_opt:
                    ten_toks.append(tk_opt)
        if ten_toks:
            ten_bks = await self.fetch_books_batch(sorted(set(ten_toks)), timeout=3.5)
            ten_asks = {t: p for t, bk in ten_bks.items() for p, s in [self._best_ask_sz(bk)] if p < 1.0 and p * s >= 8.0}
            for sp_t in active_ten[:25]:
                t_boxes = evaluate_ten1_tennis_opportunities(sp_t, ten_bks, ten_asks, max_box_cost_net=1.045)
                if t_boxes:
                    tbx0 = t_boxes[0]
                    self._record_market_telemetry(
                        f"TEN1_{sp_t.event_id}", 90.0,
                        {"type": "TEN1_CORRIDOR_BEST", "match": sp_t.title[:60], "mode": tbx0["mode"], "label": tbx0["label"], "net_box_l1": tbx0["box_cost_net"]},
                        now_ts=now, sig=(tbx0["label"], tbx0["box_cost_net"]),
                    )
                for tbx in t_boxes[:4]:
                    if float(tbx["box_cost_net"]) > 0.988:
                        continue
                    la_tn, lb_tn = tbx["leg_a"], tbx["leg_b"]
                    bka_tn, bkb_tn = ten_bks.get(la_tn["token_id"]), ten_bks.get(lb_tn["token_id"])
                    if not bka_tn or not bkb_tn:
                        continue
                    w_tn = walk_equal_shares_dominance_box(
                        bka_tn.get("asks") or [], bkb_tn.get("asks") or [],
                        BANKROLL_TICKETS["T1000"]["TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR"],
                        float(la_tn["fee_rate"]), float(lb_tn["fee_rate"]),
                        fee_exponent_a=float(la_tn["fee_exponent"]), fee_exponent_b=float(lb_tn["fee_exponent"]),
                        max_box_cost_net=0.988, min_shares=6, min_box_notional_usd=5.5,
                    )
                    if w_tn.get("filled"):
                        dk_tn = f"TEN1_{la_tn['market_id']}_{lb_tn['market_id']}"
                        opps_out.append({
                            "sleeve": "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR",
                            "market": tbx["label"], "ask_vwap": w_tn["box_cost_net"], "p_model": 1.0,
                            "net_edge": round(1.0 - float(w_tn["box_cost_net"]), 4),
                            "l1_usd": w_tn["l1_usd"], "close_ts": tbx["close_ts"],
                        })
                        _ten_start_ts = float(getattr(sp_t, "start_ts", 0.0) or 0.0)
                        _ten_in_play = bool(_ten_start_ts > 0.0 and now >= (_ten_start_ts - 60.0))
                        if (
                            not _ten_in_play
                            and self._can_emit_zero_loss_math_live("TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR", float(tbx["close_ts"]), now)
                            and la_tn.get("market_id") != lb_tn.get("market_id")
                            and 0.0 < (float(tbx["close_ts"]) - now) <= 259200.0
                        ):
                            self.emit_live_two_leg_box_candidate(
                                sleeve_source="TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR",
                                box_type="SPORTS_CORRIDOR",
                                asset="TENNIS",
                                dedupe_key=dk_tn,
                                leg_a=la_tn,
                                leg_b=lb_tn,
                                bk_a=bka_tn,
                                bk_b=bkb_tn,
                                close_ts=float(tbx["close_ts"]),
                                now_ts=now,
                                k_low=float(la_tn.get("strike") or 100.0),
                                k_high=float(lb_tn.get("strike") or 101.0),
                                extra_fields={"game_start_ts": _ten_start_ts, "in_play_sports": _ten_in_play},
                            )
                        await self.open_shadow_two_leg_box(
                            "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR", dk_tn, "TENNIS_BO3",
                            tbx["label"], la_tn, lb_tn, bka_tn, bkb_tn, float(tbx["close_ts"]), 0.988,
                            {"is_two_leg_box": True, "mode": tbx["mode"]},
                        )

    # 7J. `CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH`: Post-VAR Soccer, Post-Challenge NHL, & Replay-Safe NFL/CFB Locks
    sports_to_poll: List[str] = []
    if any((tr.end_ts - 3.5 * 3600.0) <= now <= (tr.end_ts + 2.0 * 3600.0) for tr in self.soccer_trees.values()):
        sports_to_poll.append("SOCCER")
    for sp_k in ("NHL", "NFL", "CFB"):
        if any(ms.sport == sp_k and (ms.start_ts - 900.0) <= now <= (ms.start_ts + 6.0 * 3600.0) for ms in self.multi_sport_games.values()):
            sports_to_poll.append(sp_k)
    boards_now: Dict[str, Any] = {}

    def _ms_ttl(sp_k: str) -> float:
        b_ent = self.live_multisport_boards.get(sp_k)
        gms = (b_ent[1] or []) if b_ent else []
        has_live = any(getattr(gm, "state", "") == "in" for gm in gms)
        is_eg = any(
            getattr(gm, "state", "") == "in"
            and (float(getattr(gm, "clock_sec", 9999) or 9999) <= 125.0 or bool(getattr(gm, "is_halftime", False)))
            for gm in gms
        )
        try:
            from src.polymarket_research.polymarket_direct_feeds import compute_adaptive_sports_poll_interval_sec
            return min(20.0, float(compute_adaptive_sports_poll_interval_sec(is_endgame_or_halftime=is_eg, has_live_games=has_live)))
        except Exception:
            return 0.75 if is_eg else (5.5 if has_live else 20.0)

    fetch_sp_list = [
        sp_k for sp_k in sports_to_poll
        if sp_k not in self.live_multisport_boards
        or (now - self.live_multisport_boards[sp_k][0]) >= _ms_ttl(sp_k)
    ]
    _use_df_ms = not self.single_scan and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes", {}).get("enable_official_league_direct_feeds", True))
    if fetch_sp_list:
        fetched_bds = await asyncio.gather(*(asyncio.to_thread(fetch_espn_multisport_board_sync, sp_k) for sp_k in fetch_sp_list))
        for sp_k, bd_res in zip(fetch_sp_list, fetched_bds):
            if _use_df_ms and sp_k in ("NHL", "MLB"):
                try:
                    from src.polymarket_research.polymarket_direct_feeds import (
                        fetch_mlb_statsapi_scoreboard_sync,
                        fetch_nhl_official_scoreboard_sync,
                        reconcile_multisport_dual_source_boards,
                    )
                    _off_fn = fetch_nhl_official_scoreboard_sync if sp_k == "NHL" else fetch_mlb_statsapi_scoreboard_sync
                    bd_res = reconcile_multisport_dual_source_boards(sp_k, bd_res, await asyncio.to_thread(_off_fn))
                except Exception:
                    pass
            self.live_multisport_boards[sp_k] = (now, bd_res)
    if _use_df_ms:
        for _tour in ("ATP", "WTA"):
            _prev_t = self.live_multisport_boards.get(_tour)
            _t_live = any((gm.get("state") == "in") if isinstance(gm, dict) else False for gm in ((_prev_t[1] or []) if _prev_t else []))
            if _prev_t is None or (now - _prev_t[0]) >= (1.0 if _t_live else 30.0):
                try:
                    from src.polymarket_research.polymarket_direct_feeds import fetch_atp_wta_live_scores_sync
                    _t_res = await asyncio.to_thread(fetch_atp_wta_live_scores_sync, _tour.lower())
                    self.live_multisport_boards[_tour] = (now, _t_res)
                except Exception:
                    pass
    for sp_k in sports_to_poll:
        if sp_k in self.live_multisport_boards:
            boards_now[sp_k] = self.live_multisport_boards[sp_k][1]

    cl1_cands: List[Dict[str, Any]] = []
    if "SOCCER" in boards_now and boards_now["SOCCER"]:
        for tr in self.soccer_trees.values():
            for lk_s in evaluate_cl1_soccer_tree_clinch_locks(tr, boards_now["SOCCER"], self.score_confirm_tracker, now):
                dk_cl = f"CL1_SOC_{lk_s['market_id']}"
                if dk_cl not in self.entered_keys and dk_cl not in self.inflight_keys:
                    cl1_cands.append({**lk_s, "dedupe_key": dk_cl, "title": getattr(tr, "title", ""), "rules_text": getattr(tr, "rules_text", "")})
    for ms_sp in self.multi_sport_games.values():
        if ms_sp.sport in boards_now and boards_now[ms_sp.sport]:
            for lk_m in evaluate_cl1_multisport_corridor_clinch_locks(ms_sp, boards_now, self.score_confirm_tracker, now):
                dk_clm = f"CL1_{ms_sp.sport}_{lk_m['market_id']}"
                if dk_clm not in self.entered_keys and dk_clm not in self.inflight_keys:
                    cl1_cands.append({**lk_m, "dedupe_key": dk_clm, "title": getattr(ms_sp, "title", ""), "rules_text": getattr(ms_sp, "rules_text", "")})
    if cl1_cands:
        cl1_bks = await self.fetch_books_batch(sorted({t for c in cl1_cands for t in (c["token_id"], c["opp_token_id"])}), timeout=3.0)
        for c_cl in cl1_cands:
            if "FINAL" not in str(c_cl.get("mode") or "").upper() and classify_market_rule_dispute_risk(c_cl)["veto_pre_final_clinch"]:
                continue
            bk_w_cl, bk_o_cl = cl1_bks.get(c_cl["token_id"]), cl1_bks.get(c_cl["opp_token_id"])
            if not bk_w_cl or not bk_o_cl:
                continue
            opp_b_cl, _ = extract_best_bid(bk_o_cl.get("bids") or [])
            if opp_b_cl > 0.04:
                continue
            fr_cl = float(c_cl.get("fee_rate") or 0.0)
            fe_cl = float(c_cl.get("fee_exponent") or 1.0)
            w_cl = walk_l2_book_asks_depth_capped(
                bk_w_cl.get("asks") or [],
                BANKROLL_TICKETS["T1000"]["CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH"],
                BANKROLL_TICKETS["T100"]["CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH"],
                fee_rate=fr_cl, min_l1_usd=15.0, max_ask_px=0.9821, fee_exponent=fe_cl,
            )
            if w_cl.get("filled"):
                eff_cl = float(w_cl["eff_px"])
                p_cl = float(c_cl["p_lock"])
                edg_cl = round(p_cl - eff_cl, 4)
                if 0.72 <= eff_cl <= 0.982 and edg_cl >= 0.015:
                    close_cl = max(now + 600.0, float(c_cl["close_ts"]))
                    opps_out.append({
                        "sleeve": "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
                        "market": f"[{c_cl['mode']}] {c_cl['display_label']}",
                        "ask_vwap": eff_cl, "p_model": p_cl, "net_edge": edg_cl,
                        "l1_usd": w_cl["l1_usd"], "close_ts": close_cl,
                    })
                    if self._can_emit_zero_loss_math_live("CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH", close_cl, now, p_model=p_cl):
                        _cl1_mode_u = str(c_cl.get("mode") or "").upper()
                        _cl1_det_ver = (
                            ("FINAL" in _cl1_mode_u)
                            or float(p_cl) >= 0.999
                            or ("POST_VAR" in _cl1_mode_u)
                            or ("POST_CHALLENGE" in _cl1_mode_u)
                        )
                        self.emit_live_single_leg_lock_candidate(
                            sleeve_source="CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
                            asset=str(c_cl["sport"]).upper(),
                            dedupe_key=str(c_cl["dedupe_key"]),
                            token_id=str(c_cl["token_id"]),
                            opp_token_id=str(c_cl["opp_token_id"]),
                            market_id=str(c_cl["market_id"]),
                            condition_id=str(c_cl["condition_id"]),
                            side_label=str(c_cl["side_label"]),
                            display_label=str(c_cl["display_label"]),
                            bk_win=bk_w_cl,
                            bk_opp=bk_o_cl,
                            fee_rate=fr_cl,
                            fee_exponent=fe_cl,
                            neg_risk=bool(c_cl.get("neg_risk", False)),
                            close_ts=close_cl,
                            now_ts=now,
                            max_lock_eff_px=0.982,
                            max_opp_bid=0.025,
                            hold_to_maturity=True,
                            p_model=p_cl,
                            deterministic_clinch_verified=_cl1_det_ver,
                        )
                    await self.open_shadow_position(
                        "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH", c_cl["dedupe_key"], c_cl["sport"],
                        c_cl["display_label"], str(c_cl["side_label"]), str(c_cl["token_id"]),
                        fr_cl, p_cl, close_cl,
                        {"market_id": c_cl["market_id"], "condition_id": c_cl["condition_id"], "opp_token_id": c_cl["opp_token_id"], "mode": c_cl["mode"], "fee_exponent": fe_cl},
                        prefetched_book=bk_w_cl,
                    )

