"""
DOMINUS — Standalone Read-Only Polymarket Rewards & Maker-Rebates Shadow Arena
(`scripts/shadow_rewards_arena.py`).

100% ISOLATED FROM LIVE PRODUCTION:
  - Public read-only endpoints ONLY (`clob.polymarket.com`, `gamma-api.polymarket.com`,
    `wss://ws-subscriptions-clob.polymarket.com/ws/market`).
  - Zero `.env` reads, zero private keys, zero order signing, zero touches to live prod services,
    and zero writes to `data/polymarket/` live state.
  - Swapless `D-010` RAM-safe: prunes idle books/metas + `gc.collect()` after every universe refresh
    (steady-state `< 90 MiB` RSS; fits cleanly inside `MemoryHigh=180M / MemoryMax=280M / CPUQuota=15%`).

Tracks ALL 12 virtual portfolios side-by-side on identical real-time Polymarket orderbook & trade tape:
   0. `0_CONTROL_V125`     : Exact live `v12.5` prod rules (top-360, behind-L1, [0.20, 0.80], >=$20/d, age>=48h)
   1. `1_S3_S2B_PURE_MATH` : Behind-L1 DUAL_BUY + $5+ full discovery + Adjusted Midpoint + Tightened UB + [0.105, 0.895]
   2. `2_S4_DEAD_1C_L1`    : Control + L1-join (b_y+b_n <= 0.99) on ultra-dead books (armor >= 3.0, vol <= $500, sp <= 3c)
   3. `3_S1_CHEAP_1SIDED`  : Cheap-leg single-sided (c = 3, p in [0.115, 0.29], behind-L1, cap <= 55sh, unlocks min_size=50/100)
   4. `4_S5_FRESH_CALM`    : Control + fresh calm long-dated pools (age 2-48h, TTE >= 30d, liq >= $1k, wall >= 200) + K_eff decay log
   5. `5_S4B_ASYMMETRIC_Q` : Control + Asymmetric Q1==Q2 (q_yes != q_no) joining L1 on thick >=1000sh wall & behind-L1 on thin side
   6. `6_S2A_EXTREME_TAIL` : Extreme-Tail (<0.10 / >0.90) two-sided vacuum where single-sided makers score 0 (competing Q <= min(Sb,Sa))
   7. `7_S6_PROACTIVE_LP2B`: Proactive LP_2B post-clinch (>0.94) two-sided tail lock (held SELL @ 0.999 + BUY @ bid)
   8. `8_S8_HOLDING_TRIPLE`: Holding Rewards (4.0% APY) + SPLIT_SELL Liquidity Rewards + Maker Rebates triple-stack
   9. `9_S9_WEATHER_WINDOW`: Time-windowed Weather LP (TTE 18-48h, <=$22/slot, auto-pulls +/-20m around 04:30/10:30/16:30/22:30 UTC NWP runs)
  10. `10_FULL_STACK_KKT`  : Unified KKT portfolio competing S3+S2b, S4, S1, S5, S4b, S2a, S8 under the exact same 75% NAV budget
  11. `11_S7_MAKER_REBATES`: Dedicated non-HFT Maker Rebates markout lab (`tech`, `politics_elections`, `finance`, `economics`, pre-game `sports`)
"""

from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict
import concurrent.futures
from datetime import datetime, timezone
import gc
import gzip
import http.client
import json
import logging
import math
import os
from pathlib import Path
import signal
import ssl
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple
import urllib.parse
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec
from src.polymarket_research.v8_profit_maximization_engines import (
    DOMAIN_A_FORTRESS_PLUS_JUMP_PATTERNS,
    DOMAIN_A_SPORTS_FUTURES_JUMP_PATTERNS,
    HOLDING_REWARDS_APY,
    V8NormalizedBook,
    classify_lp2a_catalyst_and_cluster,
    compute_equity_adaptive_lp2a_limits,
    compute_lp2a_dynamic_p_fill_scratch,
    compute_lp2a_fortress_armor_ratio,
    compute_polymarket_q_min,
    compute_polymarket_quadratic_spread_score,
    decide_lp2a_post_fill_inventory_action,
    evaluate_lp2a_catalyst_pull_window,
    evaluate_lp2a_inventory_bleed_shield,
    evaluate_lp_reward_and_rebate_market,
    is_domain_a_jump_market,
    passes_lp2a_fortress_calm_hard_gate,
    walk_l2_buy_cost_for_net_shares,
    walk_l2_sell_proceeds_for_shares,
)

try:
    import websockets  # type: ignore
except Exception:  # pragma: no cover - stdlib fallback when websockets absent
    websockets = None

DEFAULT_DATA_DIR = REPO_ROOT / "data" / "shadow_rewards_lab"
_POLYMARKET_DATA_DIR = Path(os.getenv("POLYMARKET_DATA_DIR", "").strip() or (REPO_ROOT / "data" / "polymarket"))
DEFAULT_LP_REWARDS_LEDGER_PATH = _POLYMARKET_DATA_DIR / "lp_rewards_ledger.json"
MARKET_WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
USER_AGENT = "DominusShadowRewardsLab/3.0 (ReadOnlyPublic)"

LP_PORTFOLIO_IDS: Tuple[str, ...] = (
    "0_CONTROL_V125",
    "1_S3_S2B_PURE_MATH",
    "2_S4_DEAD_1C_L1",
    "3_S1_CHEAP_1SIDED",
    "4_S5_FRESH_CALM",
    "5_S4B_ASYMMETRIC_Q",
    "6_S2A_EXTREME_TAIL",
    "7_S6_PROACTIVE_LP2B",
    "8_S8_HOLDING_TRIPLE",
    "9_S9_WEATHER_WINDOW",
    "10_FULL_STACK_KKT",
    "12_Q1_MKR_REWARD_LOCKED",
    "13_Q2_BEHIND_L1_RECENTER",
    "14_Q4_FORTRESS_PLUS",
    "16_A1_Q2_FORTRESS_CLEAN",
    "17_A2_Q2_ULTRA_DEAD_L1",
    "20_A3_PASSIVE_MERGE_RECOVERY",
    "21_A4_WIDE_SPREAD_MICRO_POOLS",
    "22_A5_CLEAN_S4B_ASYMMETRIC",
    "23_A6_OFFPEAK_WEEKEND_L1",
    "25_DUAL_DUTY_LP2B_TAIL",
    "26_COMBINED_LP_STACK",
    "27_A7_ZERO_BLEED_SHIELD",
    "28_A8_WIDE_5C_CATALYST_PULLER",
)
RECENTER_PORTFOLIO_IDS = frozenset({
    "13_Q2_BEHIND_L1_RECENTER",
    "14_Q4_FORTRESS_PLUS",
    "16_A1_Q2_FORTRESS_CLEAN",
    "17_A2_Q2_ULTRA_DEAD_L1",
    "20_A3_PASSIVE_MERGE_RECOVERY",
    "21_A4_WIDE_SPREAD_MICRO_POOLS",
    "22_A5_CLEAN_S4B_ASYMMETRIC",
    "23_A6_OFFPEAK_WEEKEND_L1",
    "25_DUAL_DUTY_LP2B_TAIL",
    "26_COMBINED_LP_STACK",
    "27_A7_ZERO_BLEED_SHIELD",
    "28_A8_WIDE_5C_CATALYST_PULLER",
})
PASSIVE_RECOVERY_PORTFOLIO_IDS = frozenset({
    "20_A3_PASSIVE_MERGE_RECOVERY",
    "26_COMBINED_LP_STACK",
    "27_A7_ZERO_BLEED_SHIELD",
    "28_A8_WIDE_5C_CATALYST_PULLER",
})
VACUUM_SAFE_PORTFOLIO_IDS = frozenset({
    "27_A7_ZERO_BLEED_SHIELD",
    "28_A8_WIDE_5C_CATALYST_PULLER",
})
CATALYST_PULLER_PORTFOLIO_IDS = frozenset({
    "28_A8_WIDE_5C_CATALYST_PULLER",
})
S7_PORTFOLIO_ID = "11_S7_MAKER_REBATES"
Q3_PORTFOLIO_ID = "15_Q3_EDGE_REBATE_MAKER"
B1_PORTFOLIO_ID = "18_B1_REBATE_POL_SPORTS_L1"
B2_PORTFOLIO_ID = "19_B2_OBI_POL_SPORTS"
B3_PORTFOLIO_ID = "24_B3_NO_TAKER_DUMP_POLITICS"
DOMAIN_B_RETIRED: bool = True
ALL_REBATE_STATE_KEYS: Tuple[str, ...] = (
    "s7_maker_rebates",
    "q3_edge_rebate_maker",
    "b1_rebate_pol_sports",
    "b2_obi_pol_sports",
    "b3_passive_merge_pol_sports",
)
DOMAIN_B_RT_STATE_KEYS: Tuple[str, ...] = (
    "b1_rebate_pol_sports",
    "b2_obi_pol_sports",
    "b3_passive_merge_pol_sports",
)
S7_ELIGIBLE_FEE_TYPES = {
    "tech_fees",
    "politics_elections_fees",
    "finance_prices_fees",
    "sports_fees_v3",
    "economics_fees",
}
Q3_BLOCKED_FEE_TYPES = frozenset({"tech_fees", "economics_fees"})
DOMAIN_B_ALLOWED_FEE_TYPES = frozenset({"politics_elections_fees", "sports_fees_v3"})
FORTRESS_PLUS_JUMP_PATTERNS: Tuple[str, ...] = DOMAIN_A_FORTRESS_PLUS_JUMP_PATTERNS
SPORTS_FUTURES_JUMP_PATTERNS: Tuple[str, ...] = DOMAIN_A_SPORTS_FUTURES_JUMP_PATTERNS
NWP_BLACKOUT_UTC_MINUTES: Tuple[int, ...] = (4 * 60 + 30, 10 * 60 + 30, 16 * 60 + 30, 22 * 60 + 30)

logger = logging.getLogger("shadow_rewards_arena")


# ============================================================================
# 1. Pure Math, Scoring, Adjusted Midpoint & Tightened Exact Upper Bound Lemma
# ============================================================================


def safe_float(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        f = float(val)
        return f if math.isfinite(f) else float(default)
    except (TypeError, ValueError):
        return float(default)


def parse_iso_ts(raw: Any) -> Optional[float]:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def compute_wall_3c(bk: Optional[V8NormalizedBook]) -> float:
    if bk is None or bk.best_bid is None:
        return 0.0
    bb = float(bk.best_bid)
    return round(sum(float(sz) for px, sz in bk.bids if float(px) >= bb - 0.0301), 4)


def compute_ahead_shares(bk: Optional[V8NormalizedBook], bid_px: float) -> float:
    if bk is None:
        return 0.0
    return round(sum(float(sz) for px, sz in bk.bids if float(px) > bid_px + 1e-6), 4)


def compute_size_at_price(levels: Sequence[Tuple[float, float]], target_px: float, tol: float = 1e-5) -> float:
    return round(sum(float(sz) for px, sz in levels if abs(float(px) - target_px) <= tol), 4)


def is_weather_nwp_blackout(now_ts: float, half_window_min: int = 20) -> bool:
    """True within +/-`half_window_min` minutes of 04:30 / 10:30 / 16:30 / 22:30 UTC NWP dumps."""
    dt = datetime.fromtimestamp(float(now_ts), tz=timezone.utc)
    cur_min = dt.hour * 60 + dt.minute
    for center in NWP_BLACKOUT_UTC_MINUTES:
        diff = abs(cur_min - center)
        diff = min(diff, 1440 - diff)
        if diff <= int(half_window_min):
            return True
    return False


def compute_adjusted_midpoint(
    bk: Optional[V8NormalizedBook],
    min_size: float,
    last_trade_price: Optional[float] = None,
) -> Tuple[Optional[float], Optional[float]]:
    if bk is None:
        return None, None
    raw_mid = bk.midpoint
    msz = max(0.0, float(min_size))
    fb = next((float(px) for px, sz in bk.bids if float(sz) >= msz - 1e-9), bk.best_bid)
    fa = next((float(px) for px, sz in bk.asks if float(sz) >= msz - 1e-9), bk.best_ask)
    if fb is None or fa is None or fb >= fa - 1e-9:
        adj_mid = raw_mid
    else:
        if (fa - fb) > 0.10 + 1e-9 and last_trade_price is not None and 0.0 < float(last_trade_price) < 1.0:
            adj_mid = float(last_trade_price)
        else:
            adj_mid = 0.5 * (fb + fa)
    return (
        round(raw_mid, 6) if raw_mid is not None else None,
        round(adj_mid, 6) if adj_mid is not None else None,
    )


def compute_tightened_pool_ub(
    yes_bk: Optional[V8NormalizedBook],
    max_spread: float,
    midpoint: Optional[float],
    min_size: float = 0.0,
) -> Tuple[float, float]:
    """
    Returns `(tightened_exact_ub, legacy_ub)`:
      - On `[0.10, 0.90]`: `sum Q_min,i <= (1/3)*max(S_b, S_a) + (2/3)*min(S_b, S_a)` (dust `< min_size` stripped).
      - Outside `[0.10, 0.90]`: `sum Q_min,i <= min(S_b, S_a)`.
    """
    if yes_bk is None or midpoint is None or max_spread <= 0.0:
        return 0.0, 0.0
    v = float(max_spread)
    m = float(midpoint)
    msz = max(0.0, float(min_size))
    sb_all = sum(((v - abs(px - m)) / v) ** 2 * sz for px, sz in yes_bk.bids if abs(px - m) < v)
    sa_all = sum(((v - abs(px - m)) / v) ** 2 * sz for px, sz in yes_bk.asks if abs(px - m) < v)
    sb_clean = sum(
        ((v - abs(px - m)) / v) ** 2 * sz
        for px, sz in yes_bk.bids
        if abs(px - m) < v and sz >= msz - 1e-9
    )
    sa_clean = sum(
        ((v - abs(px - m)) / v) ** 2 * sz
        for px, sz in yes_bk.asks
        if abs(px - m) < v and sz >= msz - 1e-9
    )
    if m < 0.10 or m > 0.90:
        return round(min(sb_clean, sa_clean), 6), round(min(sb_all, sa_all), 6)
    tight = (1.0 / 3.0) * max(sb_clean, sa_clean) + (2.0 / 3.0) * min(sb_clean, sa_clean)
    legacy = 0.5 * (sb_all + sa_all)
    return round(tight, 6), round(legacy, 6)


def compute_exact_maker_rebate_usd(
    shares: float,
    price: float,
    fee_rate: float,
    fee_exponent: float,
    rebate_rate: float,
) -> float:
    p = max(0.001, min(0.999, float(price)))
    q = max(0.0, float(shares))
    fr = max(0.0, float(fee_rate))
    fe = max(0.5, float(fee_exponent))
    rr = max(0.0, float(rebate_rate))
    if q <= 0.0 or fr <= 0.0 or rr <= 0.0:
        return 0.0
    return round(q * fr * ((p * (1.0 - p)) ** fe) * rr, 6)


def is_weather_market(question: str, cluster_key: str = "") -> bool:
    ql = str(question or "").lower()
    return (
        str(cluster_key or "").upper().startswith("CAT_WEATHER_")
        or ("highest temperature in " in ql)
        or ("lowest temperature in " in ql)
    )


def is_fortress_plus_jump_market(question: str, slug: str = "", description: str = "") -> bool:
    """Blocks the 4 jump-prone families proved in live shadow logs: Ornn indices, earnings, macro CPI/JOLTS, military strikes."""
    blob = f" {question or ''} {slug or ''} {(description or '')[:240]} ".lower()
    return any(pat in blob for pat in FORTRESS_PLUS_JUMP_PATTERNS)


def is_offpeak_or_weekend_utc(now_ts: float) -> bool:
    """True on Sat/Sun UTC OR overnight 02:00-12:00 UTC Mon-Fri (low US headline velocity for Track 23_A6)."""
    dt = datetime.fromtimestamp(float(now_ts), tz=timezone.utc)
    if dt.weekday() >= 5:
        return True
    return 2 <= dt.hour < 12


def compute_empirical_lp_calibration_ratio(
    control_portfolio: Mapping[str, Any],
    ledger_path: Optional[Path] = DEFAULT_LP_REWARDS_LEDGER_PATH,
    *,
    default_ratio: float = 0.60,
    started_ts: Optional[float] = None,
) -> Tuple[float, int, str]:
    """
    Computes empirical `actual_onchain_lp_usd / control_modeled_gross_usd` ratio across complete aligned
    24h UTC days (skipping today AND any partial start day when the arena started after 00:30 UTC).
    Clamped to `[0.45, 1.00]`; gracefully returns `default_ratio` (`0.60`) when ledger is unavailable.
    """
    if ledger_path is None:
        return float(default_ratio), 0, "default_no_ledger"
    lp_path = Path(ledger_path)
    if not lp_path.exists():
        return float(default_ratio), 0, "default_ledger_absent"
    try:
        doc = json.loads(lp_path.read_text(encoding="utf-8"))
    except Exception:
        return float(default_ratio), 0, "default_ledger_unreadable"
    daily_actual = doc.get("daily_usd") if isinstance(doc, Mapping) else None
    daily_ctrl = control_portfolio.get("daily_gross_by_utc_date") if isinstance(control_portfolio, Mapping) else None
    if not isinstance(daily_actual, Mapping) or not isinstance(daily_ctrl, Mapping):
        return float(default_ratio), 0, "default_no_overlap"
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    partial_start_day = ""
    if started_ts is not None and safe_float(started_ts) > 0.0:
        sdt = datetime.fromtimestamp(float(started_ts), tz=timezone.utc)
        if (sdt.hour * 60 + sdt.minute) >= 30:
            partial_start_day = sdt.strftime("%Y-%m-%d")
    sum_act = 0.0
    sum_mod = 0.0
    n_days = 0
    for dk, mod_v in daily_ctrl.items():
        if dk == today_utc or (partial_start_day and dk == partial_start_day):
            continue
        mf = safe_float(mod_v)
        af = safe_float(daily_actual.get(dk))
        if mf >= 1.50 and af >= 0.50:
            sum_act += af
            sum_mod += mf
            n_days += 1
    if n_days == 0 or sum_mod <= 1e-6:
        return float(default_ratio), 0, "default_awaiting_full_utc_day"
    ratio = max(0.45, min(1.00, sum_act / sum_mod))
    return round(ratio, 4), n_days, f"empirical_{n_days}d_actual_${sum_act:.2f}_vs_ctrl_${sum_mod:.2f}"


def compute_book_obi_3c(bk: Optional[V8NormalizedBook]) -> Tuple[float, float, float]:
    """Returns `(obi, bid_3c_shares, ask_3c_shares)` across top 3c of live L2 book."""
    if bk is None or bk.best_bid is None or bk.best_ask is None:
        return 0.0, 0.0, 0.0
    bb, ba = float(bk.best_bid), float(bk.best_ask)
    b3 = sum(float(sz) for px, sz in bk.bids if float(px) >= bb - 0.0301)
    a3 = sum(float(sz) for px, sz in bk.asks if float(px) <= ba + 0.0301)
    tot = b3 + a3
    if tot <= 1e-9:
        return 0.0, 0.0, 0.0
    return round((b3 - a3) / tot, 6), round(b3, 4), round(a3, 4)


# ============================================================================
# 2. Live Incremental L2 Orderbook Tracker (WS + REST Reconciliation)
# ============================================================================


class LiveBookState:
    __slots__ = (
        "token_id",
        "bids_map",
        "asks_map",
        "tick_size",
        "min_order_size",
        "last_trade_price",
        "last_update_ts",
        "ws_events",
        "_cached_v8",
        "_dirty",
    )

    def __init__(self, token_id: str, tick_size: float = 0.01, min_order_size: float = 5.0) -> None:
        self.token_id = str(token_id)
        self.bids_map: Dict[float, float] = {}
        self.asks_map: Dict[float, float] = {}
        self.tick_size = float(tick_size or 0.01)
        self.min_order_size = float(min_order_size or 5.0)
        self.last_trade_price: Optional[float] = None
        self.last_update_ts: float = 0.0
        self.ws_events: int = 0
        self._cached_v8: Optional[V8NormalizedBook] = None
        self._dirty: bool = True

    def apply_snapshot(
        self,
        bids: Sequence[Any],
        asks: Sequence[Any],
        ts: float,
        *,
        tick_size: Optional[float] = None,
        min_order_size: Optional[float] = None,
        last_trade_price: Optional[float] = None,
    ) -> None:
        nb: Dict[float, float] = {}
        for lv in bids or ():
            if isinstance(lv, Mapping):
                p, s = safe_float(lv.get("price")), safe_float(lv.get("size"))
            elif isinstance(lv, (list, tuple)) and len(lv) >= 2:
                p, s = safe_float(lv[0]), safe_float(lv[1])
            else:
                continue
            if 0.0 < p < 1.0 and s > 0.0:
                nb[round(p, 4)] = round(s, 4)
        na: Dict[float, float] = {}
        for lv in asks or ():
            if isinstance(lv, Mapping):
                p, s = safe_float(lv.get("price")), safe_float(lv.get("size"))
            elif isinstance(lv, (list, tuple)) and len(lv) >= 2:
                p, s = safe_float(lv[0]), safe_float(lv[1])
            else:
                continue
            if 0.0 < p < 1.0 and s > 0.0:
                na[round(p, 4)] = round(s, 4)
        self.bids_map = nb
        self.asks_map = na
        if tick_size is not None and 0.0001 <= float(tick_size) <= 0.1:
            self.tick_size = round(float(tick_size), 4)
        if min_order_size is not None and float(min_order_size) >= 1.0:
            self.min_order_size = float(min_order_size)
        if last_trade_price is not None and 0.0 < float(last_trade_price) < 1.0:
            self.last_trade_price = round(float(last_trade_price), 4)
        self.last_update_ts = float(ts)
        self._dirty = True

    def apply_price_change(self, side: str, price: float, size: float, ts: float) -> Tuple[float, float]:
        px = round(float(price), 4)
        sz = round(max(0.0, float(size)), 4)
        if not (0.0 < px < 1.0):
            return 0.0, 0.0
        su = str(side or "").strip().upper()
        book_map = self.bids_map if su in {"BUY", "BID", "B"} else self.asks_map
        prev_sz = book_map.get(px, 0.0)
        if sz <= 1e-6:
            book_map.pop(px, None)
        else:
            book_map[px] = sz
        self.last_update_ts = float(ts)
        self.ws_events += 1
        self._dirty = True
        return prev_sz, sz

    def to_v8_book(self) -> V8NormalizedBook:
        if not self._dirty and self._cached_v8 is not None:
            return self._cached_v8
        bids = tuple(sorted(self.bids_map.items(), key=lambda r: -r[0])[:25])
        asks = tuple(sorted(self.asks_map.items(), key=lambda r: r[0])[:25])
        self._cached_v8 = V8NormalizedBook(
            token_id=self.token_id,
            bids=bids,
            asks=asks,
            tick_size=self.tick_size,
            min_order_size=self.min_order_size,
        )
        self._dirty = False
        return self._cached_v8


# ============================================================================
# 3. General Fast Lagrangian KKT Allocator (Supports $0.05..$2.00 Unit Cost)
# ============================================================================


def solve_shadow_kkt(
    candidates: Sequence[Mapping[str, Any]],
    *,
    nav_usd: float,
    max_slots: int,
    max_slot_usd: float,
    total_nav_pct: float = 0.75,
    cluster_nav_pct: float = 0.15,
    max_scratch_usd: float = 1.00,
) -> List[Dict[str, Any]]:
    """
    Optimal Lagrangian bisection + 1-swap concave portfolio allocator supporting:
      - `DUAL_BUY` (`unit_cost ~ $0.96`),
      - `SINGLE_SIDED` (`unit_cost ~ $0.11`),
      - `ASYMMETRIC_DUAL` (`unit_cost = b_y*r_y + b_n*r_n`, scaled per base unit),
      - `LP_2B_TAIL` (`unit_cost ~ $1.98` for held winner + cash bid),
      - `SPLIT_SELL_HOLD` (`unit_cost = $1.00` + `4%` APY holding carry!).
    """
    tot_cap = max(0.0, float(nav_usd) * float(total_nav_pct))
    cl_cap = max(0.0, float(nav_usd) * float(cluster_nav_pct))
    scr_cap = max(0.25, float(max_scratch_usd))
    if max_slots <= 0 or tot_cap < 2.0:
        return []

    by_mid: Dict[str, Dict[str, Any]] = {}
    for p in candidates:
        uc = max(0.02, float(p["unit_cost_usd"]))
        qm = max(5, int(math.ceil(float(p["min_shares"]) - 1e-9)))
        armor = max(0.02, float(p.get("fortress_armor_ratio", 0.50)))
        sweep_adv = max(0.010, min(0.035, 0.015 * ((0.50 / armor) ** 0.25)))
        w1 = float(p.get("worst_1leg_ps", -0.015))
        p_fill = max(0.0, min(0.85, float(p.get("p_fill_scratch", 0.08))))
        c_scr = p_fill * max(max(0.0, -w1), sweep_adv) if p_fill > 0.0 else 0.0
        hold_ps_day = float(p.get("holding_yield_usd_per_unit_day", 0.0))
        eff_c = c_scr - hold_ps_day  # holding yield offsets linear per-share drag!

        slot_lim = min(float(max_slot_usd), float(p.get("slot_cap_override_usd", max_slot_usd)))
        u_slot = int(math.floor(slot_lim / uc))
        u_scr = (
            int(math.floor(scr_cap / max(0.01, max(abs(min(0.0, w1)), sweep_adv))))
            if p_fill > 0.0
            else u_slot
        )
        u_cap = int(p.get("max_shares_cap", 9999))
        u_i = min(u_slot, u_scr, u_cap, int(math.floor(tot_cap / uc)))
        if u_i < qm:
            continue
        k_i = max(0.0, float(p["k_eff"]))
        pool_d = max(0.0, float(p["eff_daily_pool_usd"]))

        def _ev(q: int, _pl: float = pool_d, _k: float = k_i, _c: float = eff_c) -> float:
            return _pl * (q / max(1e-9, _k + q)) - _c * q

        best_q, best_ev = qm, _ev(qm)
        if eff_c > 1e-12 and pool_d > 0.0 and k_i > 0.0:
            q_star = math.sqrt((pool_d * k_i) / eff_c) - k_i
            for qc in (qm, u_i, int(math.floor(q_star)), int(math.ceil(q_star))):
                if qm <= qc <= u_i and _ev(qc) > best_ev:
                    best_ev, best_q = _ev(qc), qc
        elif _ev(u_i) > best_ev:
            best_ev, best_q = _ev(u_i), u_i
        if best_ev <= 0.002:
            continue
        it = {
            "cand": dict(p),
            "uc": uc,
            "q_min": qm,
            "u_i": u_i,
            "k_i": k_i,
            "pool": pool_d,
            "c_scr": c_scr,
            "eff_c": eff_c,
            "hold_ps": hold_ps_day,
            "best_ev": best_ev,
            "dens": best_ev / max(0.5, best_q * uc),
            "ev0_dens": _ev(qm) / max(0.5, qm * uc),
            "ev_key": str(p.get("event_id") or p["market_id"]),
            "cl_key": str(p.get("cluster_key") or ""),
        }
        mid = str(p["market_id"])
        if mid not in by_mid or it["dens"] > by_mid[mid]["dens"]:
            by_mid[mid] = it

    items = list(by_mid.values())
    if not items:
        return []

    def _eval_subset(sub: Sequence[Dict[str, Any]]) -> Optional[Tuple[float, float, float, float, List[int]]]:
        n_s = len(sub)
        if n_s == 0:
            return 0.0, 0.0, 0.0, 0.0, []
        used_min = 0.0
        ev_m: Dict[str, float] = defaultdict(float)
        cl_m: Dict[str, float] = defaultdict(float)
        for it in sub:
            mu = it["q_min"] * it["uc"]
            used_min += mu
            if used_min > tot_cap + 1e-6:
                return None
            ev_m[it["ev_key"]] += mu
            if ev_m[it["ev_key"]] > cl_cap + 1e-6:
                return None
            if it["cl_key"]:
                cl_m[it["cl_key"]] += mu
                if cl_m[it["cl_key"]] > cl_cap + 1e-6:
                    return None

        def _qs_at(lam: float) -> Tuple[List[int], float, Dict[str, float], Dict[str, float]]:
            out_q: List[int] = []
            tot_u = 0.0
            ev_t: Dict[str, float] = defaultdict(float)
            cl_t: Dict[str, float] = defaultdict(float)
            for it in sub:
                qm, ui, k, pl, ec, uc = it["q_min"], it["u_i"], it["k_i"], it["pool"], it["eff_c"], it["uc"]
                den = ec + lam * uc
                q_raw = ui if (den <= 1e-12 or k <= 1e-9) else (math.sqrt((pl * k) / den) - k)
                q_i = max(qm, min(ui, int(math.floor(q_raw))))
                rem_e = cl_cap - ev_t[it["ev_key"]]
                rem_c = (cl_cap - cl_t[it["cl_key"]]) if it["cl_key"] else rem_e
                q_i = max(qm, min(q_i, int(math.floor(min(rem_e, rem_c) / uc))))
                out_q.append(q_i)
                sp_u = q_i * uc
                tot_u += sp_u
                ev_t[it["ev_key"]] += sp_u
                if it["cl_key"]:
                    cl_t[it["cl_key"]] += sp_u
            return out_q, tot_u, ev_t, cl_t

        qs, used, ev_t, cl_t = _qs_at(0.0)
        if used > tot_cap + 1e-6:
            lo, hi = 0.0, 10.0
            while _qs_at(hi)[1] > tot_cap + 1e-6 and hi < 1e6:
                hi *= 4.0
            for _ in range(18):
                mid_l = 0.5 * (lo + hi)
                if _qs_at(mid_l)[1] > tot_cap:
                    lo = mid_l
                else:
                    hi = mid_l
            qs, used, ev_t, cl_t = _qs_at(hi)

        for _ in range(25):
            bi, bm = -1, 0.0
            for i, it in enumerate(sub):
                if qs[i] >= it["u_i"]:
                    continue
                uc = it["uc"]
                rem = min(
                    tot_cap - used,
                    cl_cap - ev_t[it["ev_key"]],
                    (cl_cap - cl_t[it["cl_key"]]) if it["cl_key"] else (tot_cap - used),
                )
                if rem < uc - 1e-6:
                    continue
                q, k, pl, ec = qs[i], it["k_i"], it["pool"], it["eff_c"]
                d = (pl * ((q + 1) / (k + q + 1)) - ec * (q + 1)) - (pl * (q / (k + q)) - ec * q)
                if d > 1e-6 and (d / uc) > bm:
                    bm, bi = d / uc, i
            if bi < 0:
                break
            it = sub[bi]
            qs[bi] += 1
            used += it["uc"]
            ev_t[it["ev_key"]] += it["uc"]
            if it["cl_key"]:
                cl_t[it["cl_key"]] += it["uc"]

        gross = sum(sub[i]["pool"] * (qs[i] / max(1e-9, sub[i]["k_i"] + qs[i])) + sub[i]["hold_ps"] * qs[i] for i in range(n_s))
        scr = sum(sub[i]["c_scr"] * qs[i] for i in range(n_s))
        return gross - scr, gross, scr, used, qs

    best_overall = None
    for key_fn in (lambda x: -x["dens"], lambda x: -x["best_ev"], lambda x: -x["ev0_dens"]):
        ordered = sorted(items, key=key_fn)
        cur: List[Dict[str, Any]] = []
        used_m = 0.0
        ev_m: Dict[str, float] = defaultdict(float)
        cl_m: Dict[str, float] = defaultdict(float)
        for it in ordered:
            if len(cur) >= max_slots:
                break
            mu = it["q_min"] * it["uc"]
            if used_m + mu > tot_cap + 1e-6 or ev_m[it["ev_key"]] + mu > cl_cap + 1e-6:
                continue
            if it["cl_key"] and cl_m[it["cl_key"]] + mu > cl_cap + 1e-6:
                continue
            cur.append(it)
            used_m += mu
            ev_m[it["ev_key"]] += mu
            if it["cl_key"]:
                cl_m[it["cl_key"]] += mu
        res = _eval_subset(cur)
        if res is not None and (best_overall is None or res[0] > best_overall[0]):
            best_overall = (res[0], res[1], res[2], res[3], cur, res[4])

    if best_overall is None:
        return []

    cur_net, cur_g, cur_s, cur_u, cur_sub, cur_qs = best_overall
    top_ch = sorted(items, key=lambda x: -x["dens"])[:30]
    for _ in range(2):
        improved = False
        cur_ids = {it["cand"]["market_id"] for it in cur_sub}
        for ch in top_ch:
            if ch["cand"]["market_id"] in cur_ids:
                continue
            if len(cur_sub) < max_slots:
                r_try = _eval_subset(cur_sub + [ch])
                if r_try is not None and r_try[0] > cur_net + 1e-4:
                    cur_net, cur_g, cur_s, cur_u = r_try[0], r_try[1], r_try[2], r_try[3]
                    cur_sub, cur_qs = cur_sub + [ch], r_try[4]
                    cur_ids.add(ch["cand"]["market_id"])
                    improved = True
                    continue
            for idx in range(len(cur_sub)):
                trial = cur_sub[:idx] + cur_sub[idx + 1 :] + [ch]
                r_try = _eval_subset(trial)
                if r_try is not None and r_try[0] > cur_net + 1e-4:
                    cur_net, cur_g, cur_s, cur_u = r_try[0], r_try[1], r_try[2], r_try[3]
                    cur_sub, cur_qs = trial, r_try[4]
                    cur_ids = {it["cand"]["market_id"] for it in cur_sub}
                    improved = True
                    break
        if not improved:
            break

    out: List[Dict[str, Any]] = []
    for it, q in zip(cur_sub, cur_qs):
        c = dict(it["cand"])
        g_day = it["pool"] * (q / max(1e-9, it["k_i"] + q)) + it["hold_ps"] * q
        s_day = it["c_scr"] * q
        c["target_shares"] = int(q)
        # Support asymmetric yes/no share ratios (e.g. S4b)!
        ry = safe_float(c.get("yes_share_ratio"), 1.0)
        rn = safe_float(c.get("no_share_ratio"), 1.0)
        c["target_shares_yes"] = int(math.ceil(q * ry - 1e-9)) if safe_float(c.get("bid_yes_px")) > 0 or c.get("mode") in {"SPLIT_SELL_HOLD", "LP_2B_TAIL"} else 0
        c["target_shares_no"] = int(math.ceil(q * rn - 1e-9)) if safe_float(c.get("bid_no_px")) > 0 or c.get("mode") == "SPLIT_SELL_HOLD" else 0
        c["allocated_usd"] = round(q * it["uc"], 4)
        c["est_gross_usd_day"] = round(g_day, 4)
        c["est_scratch_usd_day"] = round(s_day, 4)
        c["est_net_usd_day"] = round(g_day - s_day, 4)
        out.append(c)
    out.sort(key=lambda r: -r["est_net_usd_day"])
    return out


# ============================================================================
# 4. Public Read-Only Market & Orderbook Harvester (Zero Auth)
# ============================================================================


class PublicPolymarketFetcher:
    def __init__(self, timeout_sec: float = 15.0) -> None:
        self.timeout_sec = float(timeout_sec)
        self.ssl_ctx = ssl.create_default_context()

    def fetch_all_clob_rewards(self, max_pages: int = 100) -> Dict[str, Dict[str, Any]]:
        conn = http.client.HTTPSConnection("clob.polymarket.com", timeout=self.timeout_sec, context=self.ssl_ctx)
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Connection": "keep-alive",
            "User-Agent": USER_AGENT,
        }
        out: Dict[str, Dict[str, Any]] = {}
        cursor = ""
        try:
            for _ in range(max_pages):
                path = "/rewards/markets/current" + (f"?next_cursor={urllib.parse.quote(cursor)}" if cursor else "")
                payload = None
                for attempt in range(3):
                    try:
                        conn.request("GET", path, headers=headers)
                        resp = conn.getresponse()
                        raw = resp.read()
                        if resp.status == 200:
                            if resp.getheader("Content-Encoding", "").lower() == "gzip":
                                raw = gzip.decompress(raw)
                            payload = json.loads(raw.decode("utf-8"))
                            break
                        time.sleep(0.3 * (attempt + 1))
                        conn.close()
                        conn = http.client.HTTPSConnection("clob.polymarket.com", timeout=self.timeout_sec, context=self.ssl_ctx)
                    except Exception:
                        time.sleep(0.4 * (attempt + 1))
                        try:
                            conn.close()
                        except Exception:
                            pass
                        conn = http.client.HTTPSConnection("clob.polymarket.com", timeout=self.timeout_sec, context=self.ssl_ctx)
                if not isinstance(payload, dict):
                    break
                rows = payload.get("data") or []
                if not rows:
                    break
                for r in rows:
                    if not isinstance(r, dict):
                        continue
                    cid = str(r.get("condition_id") or "").strip().lower()
                    if not cid:
                        continue
                    rcfgs = r.get("rewards_config") or []
                    cfg_sum = sum(safe_float(c.get("rate_per_day")) for c in rcfgs if isinstance(c, dict))
                    tot = max(cfg_sum, safe_float(r.get("total_daily_rate")), safe_float(r.get("native_daily_rate")))
                    nat = safe_float(r.get("native_daily_rate"))
                    msz = safe_float(r.get("rewards_min_size"))
                    msp = safe_float(r.get("rewards_max_spread"))
                    if 0.005 <= msp < 1.0:
                        msp = round(msp * 100.0, 4)
                    starts = [str(c.get("start_date") or "") for c in rcfgs if isinstance(c, dict) and c.get("start_date")]
                    if tot > 0.0 and msz > 0.0 and msp > 0.0:
                        out[cid] = {
                            "condition_id": cid,
                            "daily_pool_usd": round(tot, 4),
                            "native_daily_rate": round(nat, 4),
                            "rewards_min_size": round(msz, 4),
                            "rewards_max_spread_cents": round(msp, 4),
                            "latest_start_date": max(starts) if starts else "",
                        }
                nxt = str(payload.get("next_cursor") or "").strip()
                if not nxt or nxt == "LTE=" or nxt == cursor:
                    break
                cursor = nxt
        finally:
            try:
                conn.close()
            except Exception:
                pass
        return out

    def _gamma_get(self, url: str) -> List[Dict[str, Any]]:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=12.0, context=self.ssl_ctx) as resp:
                    raw = resp.read()
                    if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                        raw = gzip.decompress(raw)
                    data = json.loads(raw.decode("utf-8"))
                    return data if isinstance(data, list) else []
            except Exception:
                time.sleep(0.3 * (attempt + 1))
        return []

    def hydrate_gamma_markets(self, cids: Sequence[str], *, include_top_volume: bool = True) -> Dict[str, Dict[str, Any]]:
        chunks = [list(cids[i : i + 20]) for i in range(0, len(cids), 20)]
        urls = [
            "https://gamma-api.polymarket.com/markets?"
            + "&".join(f"condition_ids={urllib.parse.quote(c, safe='')}" for c in ch)
            + "&active=true&closed=false&limit=50"
            for ch in chunks
        ]
        if include_top_volume:
            urls.extend(
                f"https://gamma-api.polymarket.com/markets?active=true&closed=false&order=volume24hr&ascending=false&limit=100&offset={off}"
                for off in range(0, 500, 100)
            )
            urls.extend(
                f"https://gamma-api.polymarket.com/markets?active=true&closed=false&order=liquidityNum&ascending=false&limit=100&offset={off}"
                for off in range(0, 300, 100)
            )
        out: Dict[str, Dict[str, Any]] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            for batch in ex.map(self._gamma_get, urls):
                for m in batch:
                    if not isinstance(m, dict):
                        continue
                    cid = str(m.get("conditionId") or m.get("condition_id") or "").strip().lower()
                    if cid:
                        out[cid] = m
                time.sleep(0.015)
        return out

    def fetch_books_batched(self, token_ids: Sequence[str]) -> Dict[str, Dict[str, Any]]:
        uniq = list(dict.fromkeys(str(t).strip() for t in token_ids if str(t).strip()))
        chunks = [uniq[i : i + 200] for i in range(0, len(uniq), 200)]

        def _post(ch: List[str]) -> Dict[str, Dict[str, Any]]:
            body = json.dumps([{"token_id": t} for t in ch]).encode("utf-8")
            headers = {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Accept-Encoding": "gzip",
                "User-Agent": USER_AGENT,
            }
            for attempt in range(3):
                conn = None
                try:
                    conn = http.client.HTTPSConnection("clob.polymarket.com", timeout=self.timeout_sec, context=self.ssl_ctx)
                    conn.request("POST", "/books", body=body, headers=headers)
                    resp = conn.getresponse()
                    raw = resp.read()
                    if resp.status == 200:
                        if resp.getheader("Content-Encoding", "").lower() == "gzip":
                            raw = gzip.decompress(raw)
                        arr = json.loads(raw.decode("utf-8"))
                        res: Dict[str, Dict[str, Any]] = {}
                        if isinstance(arr, list):
                            for bk in arr:
                                if isinstance(bk, dict) and bk.get("asset_id"):
                                    res[str(bk["asset_id"])] = bk
                        return res
                    time.sleep(0.3 * (attempt + 1))
                except Exception:
                    time.sleep(0.4 * (attempt + 1))
                finally:
                    if conn is not None:
                        try:
                            conn.close()
                        except Exception:
                            pass
            return {}

        out: Dict[str, Dict[str, Any]] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            for part in ex.map(_post, chunks):
                out.update(part)
                time.sleep(0.015)
        return out


# ============================================================================
# 5. Candidate Evaluators for All 12 Shadow Tracks
# ============================================================================


def normalize_gamma_market_meta(m: Mapping[str, Any], rw: Optional[Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
    toks = m.get("clobTokenIds")
    if isinstance(toks, str):
        try:
            toks = json.loads(toks)
        except Exception:
            toks = []
    if not isinstance(toks, list) or len(toks) != 2:
        return None
    evs = m.get("events") if isinstance(m.get("events"), list) else []
    ev0 = evs[0] if (evs and isinstance(evs[0], Mapping)) else {}
    fs = m.get("feeSchedule") if isinstance(m.get("feeSchedule"), Mapping) else {}
    cid = str(m.get("conditionId") or m.get("condition_id") or "").strip().lower()
    if not cid:
        return None
    return {
        "market_id": str(m.get("id") or ""),
        "condition_id": cid,
        "event_id": str(ev0.get("id") or m.get("event_id") or m.get("id") or ""),
        "question": str(m.get("question") or ""),
        "slug": str(m.get("slug") or ""),
        "description": str(m.get("description") or "")[:500],
        "created_ts": parse_iso_ts(m.get("createdAt")),
        "end_ts": parse_iso_ts(m.get("endDate")),
        "game_start_ts": parse_iso_ts(m.get("gameStartTime") or ev0.get("startTime")),
        "neg_risk": bool(m.get("negRisk") or m.get("enableNegRisk")),
        "holding_rewards_enabled": bool(m.get("holdingRewardsEnabled") or m.get("holding_rewards_enabled")),
        "fees_enabled": bool(m.get("feesEnabled")),
        "fee_type": str(m.get("feeType") or "zero_fees"),
        "fee_rate": safe_float(fs.get("rate")) if m.get("feesEnabled") else 0.0,
        "fee_exponent": safe_float(fs.get("exponent"), 1.0),
        "rebate_rate": safe_float(fs.get("rebateRate")),
        "volume_24hr": safe_float(m.get("volume24hr")),
        "volume_1wk": safe_float(m.get("volume1wk")),
        "one_hour_price_change": (safe_float(m.get("oneHourPriceChange")) if m.get("oneHourPriceChange") is not None else None),
        "one_day_price_change": (safe_float(m.get("oneDayPriceChange")) if m.get("oneDayPriceChange") is not None else None),
        "one_week_price_change": (safe_float(m.get("oneWeekPriceChange")) if m.get("oneWeekPriceChange") is not None else None),
        "liquidity_usd": safe_float(m.get("liquidityNum") or m.get("liquidityClob")),
        "tick_size": safe_float(m.get("orderPriceMinTickSize"), 0.01) or 0.01,
        "min_order_size": safe_float(m.get("orderMinSize"), 5.0) or 5.0,
        "uma_status": str(m.get("umaResolutionStatus") or ""),
        "yes_token": str(toks[0]).strip(),
        "no_token": str(toks[1]).strip(),
        "daily_pool_usd": safe_float(rw.get("daily_pool_usd")) if rw else 0.0,
        "rewards_min_size": safe_float(rw.get("rewards_min_size")) if rw else 0.0,
        "rewards_max_spread_cents": safe_float(rw.get("rewards_max_spread_cents")) if rw else 0.0,
        "latest_start_date": str(rw.get("latest_start_date") or "") if rw else "",
    }


def _fee_spec_from_meta(meta: Mapping[str, Any]) -> FeeScheduleSpec:
    return FeeScheduleSpec(
        fee_type=str(meta.get("fee_type") or "zero_fees"),
        fees_enabled=bool(meta.get("fees_enabled")),
        rate=safe_float(meta.get("fee_rate")),
        exponent=safe_float(meta.get("fee_exponent"), 1.0),
        rebate_rate=safe_float(meta.get("rebate_rate")),
    )


def build_lp_candidate_dual_buy(
    meta: Mapping[str, Any],
    yb: V8NormalizedBook,
    nb: V8NormalizedBook,
    ltp_y: Optional[float],
    now_ts: float,
    *,
    tag: str,
    behind_l1: int = 1,
    allow_99_dead: bool = False,
    dead_min_armor: float = 3.0,
    dead_max_vol24: float = 500.0,
    dead_max_spread: float = 0.0305,
    dead_min_l1_ahead: float = 0.0,
    min_mid: float = 0.20,
    max_mid: float = 0.80,
    min_pool: float = 20.0,
    min_wall_3c: float = 300.0,
    use_adj_mid: bool = False,
    use_tightened_ub: bool = False,
    allow_fresh_calm: bool = False,
    fresh_decay_24h: float = 0.50,
    require_holding_rewards: bool = False,
    weather_only: bool = False,
) -> Optional[Dict[str, Any]]:
    pool_day = safe_float(meta.get("daily_pool_usd"))
    min_sz = max(5.0, safe_float(meta.get("rewards_min_size")))
    max_sp_c = safe_float(meta.get("rewards_max_spread_cents"))
    if pool_day < min_pool or max_sp_c <= 0.0:
        return None
    if require_holding_rewards and not bool(meta.get("holding_rewards_enabled")):
        return None
    if str(meta.get("uma_status") or "").lower() == "disputed":
        return None
    if yb.best_bid is None or yb.best_ask is None or nb.best_bid is None or nb.best_ask is None:
        return None
    if yb.best_bid >= yb.best_ask or nb.best_bid >= nb.best_ask:
        return None
    if (yb.best_bid + nb.best_bid) < (0.88 if weather_only else 0.92):
        return None

    end_ts = meta.get("end_ts")
    crt_ts = meta.get("created_ts")
    tte_h = max(0.0, (float(end_ts) - now_ts) / 3600.0) if end_ts is not None else None
    age_h = max(0.0, (now_ts - float(crt_ts)) / 3600.0) if crt_ts is not None else None

    cat_blk, _, cl_key = classify_lp2a_catalyst_and_cluster(
        meta["question"],
        meta["slug"],
        rem_tte_sec=(tte_h * 3600.0 if tte_h is not None else None),
        strict_calm_mode=True,
        block_weather_markets=False,
        description=meta.get("description", ""),
    )
    is_wx = is_weather_market(meta["question"], cl_key)
    if weather_only:
        if not is_wx or tte_h is None or not (18.0 <= tte_h <= 48.0):
            return None
        if is_weather_nwp_blackout(now_ts):
            return None
    else:
        if cat_blk or is_wx:
            return None
        if tte_h is not None and (tte_h < 2.0 or tte_h > 180.0 * 24.0):
            return None

    raw_mid, adj_mid = compute_adjusted_midpoint(yb, min_sz, ltp_y)
    m_ref = adj_mid if use_adj_mid else raw_mid
    if m_ref is None or m_ref < min_mid - 1e-9 or m_ref > max_mid + 1e-9:
        return None

    yw3, nw3 = compute_wall_3c(yb), compute_wall_3c(nb)
    min_w3 = min(yw3, nw3)
    if min_w3 < min_wall_3c:
        return None
    vol24 = safe_float(meta.get("volume_24hr"))
    liq = safe_float(meta.get("liquidity_usd"))
    armor = compute_lp2a_fortress_armor_ratio(min_w3, vol24)

    is_fresh_pool = bool(age_h is not None and age_h < 48.0)
    if not weather_only:
        if allow_fresh_calm and is_fresh_pool:
            if age_h < 2.0 or tte_h is None or tte_h < 30.0 * 24.0 or liq < 1000.0 or (yb.spread or 1.0) > 0.0301:
                return None
            ok_f, _ = passes_lp2a_fortress_calm_hard_gate(
                min_w3, vol24, market_liquidity_usd=liq, market_age_hours=999.0, tte_hours=tte_h, strict_calm_mode=True
            )
            if not ok_f:
                return None
        else:
            ok_f, _ = passes_lp2a_fortress_calm_hard_gate(
                min_w3, vol24, market_liquidity_usd=liq, market_age_hours=age_h, tte_hours=tte_h, strict_calm_mode=True
            )
            if not ok_f:
                return None

    fspec = _fee_spec_from_meta(meta)
    v = max_sp_c / 100.0

    if allow_99_dead and behind_l1 == 0:
        if armor < dead_min_armor or vol24 > dead_max_vol24 or (yb.spread or 1.0) > dead_max_spread:
            return None
        by_p, bn_p = round(float(yb.best_bid), 4), round(float(nb.best_bid), 4)
        if (by_p + bn_p) > 0.9901 or by_p >= yb.best_ask - 1e-9 or bn_p >= nb.best_ask - 1e-9:
            return None
        if dead_min_l1_ahead > 0.0:
            if (
                compute_size_at_price(yb.bids, by_p) < dead_min_l1_ahead
                or compute_size_at_price(nb.bids, bn_p) < dead_min_l1_ahead
            ):
                return None
        unw_y = walk_l2_sell_proceeds_for_shares(yb, min_sz, fspec)
        unw_n = walk_l2_sell_proceeds_for_shares(nb, min_sz, fspec)
        if unw_y is None or unw_n is None:
            return None
        w1 = min((unw_n[0] / min_sz) - bn_p, (unw_y[0] / min_sz) - by_p)
        p_fill = min(
            0.70,
            compute_lp2a_dynamic_p_fill_scratch(
                min_bid_wall_3c_shares=min_w3, volume_24hr=vol24, tte_hours=tte_h,
                market_liquidity_usd=liq, market_age_hours=age_h,
            ) * 3.0,
        )
    else:
        ev = evaluate_lp_reward_and_rebate_market(
            market_id=meta["market_id"], condition_id=meta["condition_id"],
            yes_book=yb, no_book=nb, fee_spec=fspec, daily_pool_usd=pool_day,
            rewards_min_size=min_sz, rewards_max_spread_cents=max_sp_c,
            holding_rewards_enabled=bool(meta["holding_rewards_enabled"]),
            is_post_clinch_locked=False, uma_status=meta["uma_status"], volume_24hr=vol24,
            min_live_cover_floor_per_share=(-0.020 if weather_only else -0.0130),
            enable_tight_qmin_offset=True, quote_mode="DUAL_BUY",
            defensive_behind_l1_ticks=behind_l1, market_liquidity_usd=liq,
            market_age_hours=age_h, tte_hours=tte_h,
        )
        if ev is None or ev.our_q_min_score <= 0.0:
            return None
        by_p, bn_p = round(ev.recommended_bid_px, 4), round(ev.recommended_bid_no_px, 4)
        if behind_l1 >= 1:
            req_ah = (20.0 if weather_only else max(40.0, 1.5 * min_sz))
            if compute_ahead_shares(yb, by_p) < req_ah or compute_ahead_shares(nb, bn_p) < req_ah:
                return None
        w1 = ev.worst_case_single_fill_pnl_per_share
        p_fill = ev.dynamic_p_fill_scratch * (1.75 if weather_only else (2.75 if behind_l1 == 0 else 1.0))

    sc_y = compute_polymarket_quadratic_spread_score(abs(m_ref - by_p), v, min_sz, min_sz)
    sc_n = compute_polymarket_quadratic_spread_score(abs((1.0 - bn_p) - m_ref), v, min_sz, min_sz)
    qm = compute_polymarket_q_min(sc_y, sc_n, m_ref)
    if qm <= 0.0:
        return None
    alpha = qm / min_sz
    tight_ub, leg_ub = compute_tightened_pool_ub(yb, v, m_ref, min_sz)
    ub = tight_ub if use_tightened_ub else leg_ub
    eff_pool = pool_day
    if is_fresh_pool and allow_fresh_calm:
        eff_pool = pool_day * (fresh_decay_24h if age_h < 24.0 else min(1.0, fresh_decay_24h + 0.25))
    elif weather_only:
        eff_pool = pool_day * 0.78  # ~78% duty cycle outside 4 NWP blackout windows

    mode = "SPLIT_SELL_HOLD" if require_holding_rewards else "DUAL_BUY"
    unit_cost = 1.0 if require_holding_rewards else round(min(1.0, max(0.02, by_p + bn_p)), 4)
    hold_day_ps = (HOLDING_REWARDS_APY / 365.0) if require_holding_rewards else 0.0

    return {
        "market_id": meta["market_id"],
        "condition_id": meta["condition_id"],
        "event_id": meta["event_id"],
        "cluster_key": cl_key,
        "question": meta["question"],
        "yes_token": meta["yes_token"],
        "no_token": meta["no_token"],
        "mode": mode,
        "tag": tag,
        "bid_yes_px": by_p,
        "bid_no_px": bn_p,
        "ask_yes_px": round(1.0 - bn_p, 4),
        "ask_no_px": round(1.0 - by_p, 4),
        "single_side": "",
        "yes_share_ratio": 1.0,
        "no_share_ratio": 1.0,
        "unit_cost_usd": unit_cost,
        "daily_pool_usd": pool_day,
        "eff_daily_pool_usd": round(eff_pool, 4),
        "holding_rewards_enabled": bool(meta.get("holding_rewards_enabled")),
        "holding_yield_usd_per_unit_day": round(hold_day_ps, 6),
        "rewards_min_size": min_sz,
        "min_shares": int(math.ceil(min_sz)),
        "rewards_max_spread_cents": max_sp_c,
        "alpha_q_factor": round(alpha, 6),
        "competing_ub": ub,
        "k_eff": round(ub / max(1e-9, alpha), 4),
        "worst_1leg_ps": round(w1, 6),
        "p_fill_scratch": round(min(0.75, p_fill), 6),
        "fortress_armor_ratio": armor,
        "min_wall_3c": min_w3,
        "volume_24hr": vol24,
        "age_hours": round(age_h, 2) if age_h is not None else None,
        "tte_hours": round(tte_h, 2) if tte_h is not None else None,
        "midpoint": m_ref,
        "max_shares_cap": 9999,
        "slot_cap_override_usd": (22.0 if weather_only else 9999.0),
        "behind_l1": int(behind_l1),
    }


def build_lp_candidate_zero_bleed_shield(
    meta: Mapping[str, Any],
    yb: V8NormalizedBook,
    nb: V8NormalizedBook,
    ltp_y: Optional[float],
    now_ts: float,
    *,
    tag: str = "A7_ZERO_BLEED_SHIELD",
) -> Optional[Dict[str, Any]]:
    """
    Track `27_A7_ZERO_BLEED_SHIELD` candidate builder (v14.1 parity with production `LP_2A` bleed shield):
      Evaluates multi-tick behind-L1 depths (`k=1..3`) plus ultra-dead L1-join (`k=0` when `vol_eff <= $300`,
      `wall_3c >= 500`, `spread <= 2c`, `>= 300sh` ahead), enforces `evaluate_lp2a_inventory_bleed_shield`
      (blocks 5%-fee NegRisk, active 5%-fee markets, unstable 1h/1d/1w trends, thin front queues, and
      4x-clip air-pocket cliffs), and selects the highest shielded Net EV depth.
    """
    if is_domain_a_jump_market(meta.get("question", ""), meta.get("slug", ""), meta.get("description", "")):
        return None
    fspec = _fee_spec_from_meta(meta)
    v24 = safe_float(meta.get("volume_24hr"))
    v1w = safe_float(meta.get("volume_1wk")) if meta.get("volume_1wk") is not None else None
    liq = safe_float(meta.get("liquidity_usd"))
    d1h = meta.get("one_hour_price_change")
    d1d = meta.get("one_day_price_change")
    d1w = meta.get("one_week_price_change")
    neg_r = bool(meta.get("neg_risk", False))
    _, _, cl_key = classify_lp2a_catalyst_and_cluster(
        str(meta.get("question") or ""),
        str(meta.get("slug") or ""),
        strict_calm_mode=True,
        block_weather_markets=True,
        description=str(meta.get("description") or ""),
    )

    best_cand: Optional[Dict[str, Any]] = None
    best_score = -1e18
    trials: List[Tuple[int, bool]] = [(1, False), (2, False), (3, False), (0, True)]
    for beh, is_l1 in trials:
        cand = build_lp_candidate_dual_buy(
            meta, yb, nb, ltp_y, now_ts,
            tag=(f"{tag}_L1" if is_l1 else f"{tag}_B{beh}"),
            behind_l1=beh,
            allow_99_dead=is_l1,
            dead_min_armor=5.0,
            dead_max_vol24=300.0,
            dead_max_spread=0.0205,
            dead_min_l1_ahead=300.0,
            min_mid=0.18,
            max_mid=0.82,
            min_pool=5.0,
            min_wall_3c=(500.0 if is_l1 else 300.0),
            use_adj_mid=True,
            use_tightened_ub=True,
        )
        if cand is None:
            continue
        q_chk = float(max(5, int(cand.get("min_shares") or 20)))
        ok_bs, _, bs_met = evaluate_lp2a_inventory_bleed_shield(
            yb,
            nb,
            bid_yes_px=safe_float(cand["bid_yes_px"]),
            bid_no_px=safe_float(cand["bid_no_px"]),
            shares=q_chk,
            fee_spec=fspec,
            neg_risk=neg_r,
            volume_24hr=v24,
            volume_1wk=v1w,
            market_liquidity_usd=liq,
            one_hour_price_change=(safe_float(d1h) if d1h is not None else None),
            one_day_price_change=(safe_float(d1d) if d1d is not None else None),
            one_week_price_change=(safe_float(d1w) if d1w is not None else None),
            is_l1_join=is_l1,
            for_entry=True,
        )
        if not ok_bs:
            continue
        pool_d = safe_float(cand.get("eff_daily_pool_usd"), safe_float(cand.get("daily_pool_usd")))
        k_eff = max(1.0, safe_float(cand.get("k_eff"), 100.0))
        gross_est = pool_d * (q_chk / (k_eff + q_chk))
        scr_est = safe_float(cand.get("p_fill_scratch")) * abs(safe_float(cand.get("worst_1leg_ps"))) * q_chk
        net_est = gross_est - scr_est
        if net_est > best_score:
            best_score = net_est
            cand["entry_ahead_shares"] = float(bs_met.get("min_ahead_sh", 0.0))
            cand["shield_days"] = float(bs_met.get("shield_days", 0.0))
            cand["max_sweep_4x_drop"] = float(bs_met.get("max_sweep_4x_drop", 0.0))
            cand["cluster_key"] = str(cl_key or "")
            best_cand = cand
    return best_cand


def build_lp_candidate_wide_5c_catalyst_puller(
    meta: Mapping[str, Any],
    yb: V8NormalizedBook,
    nb: V8NormalizedBook,
    ltp_y: Optional[float],
    now_ts: float,
    *,
    tag: str = "A8_WIDE_5C_CATALYST_PULLER",
) -> Optional[Dict[str, Any]]:
    """
    Track `28_A8_WIDE_5C_CATALYST_PULLER` candidate builder (`PCL-063`, strictly SHADOW-ONLY):
      Tests whether wide-band (`v >= 5.0c`) + `0.00`/`0.01`-fee calm pools + strict `2..3`-tick
      behind-L1 quoting (NEVER `k=0` L1-join and NEVER `1`-tick behind) + scheduled macro/expiry/
      intraday-vol catalyst quote-pulling can cut Finland adverse-selection bleed below `<40%`
      of gross rewards before ever risking live capital.
    """
    if safe_float(meta.get("rewards_max_spread_cents")) < 5.0 - 1e-6:
        return None
    if safe_float(meta.get("daily_pool_usd")) < 20.0 - 1e-6:
        return None
    if is_domain_a_jump_market(meta.get("question", ""), meta.get("slug", ""), meta.get("description", "")):
        return None
    fspec = _fee_spec_from_meta(meta)
    # Strictly restrict to 0.00 / 0.01-fee calm categories (never 0.05 sports/elections/finance/BTC-5m!)
    if bool(fspec.fees_enabled) and safe_float(fspec.rate) > 0.015 + 1e-9:
        return None
    should_pull, _ = evaluate_lp2a_catalyst_pull_window(
        str(meta.get("question") or ""),
        str(meta.get("slug") or ""),
        str(meta.get("description") or ""),
        now_ts=now_ts,
        end_ts=meta.get("end_ts"),
        game_start_ts=meta.get("game_start_ts"),
        one_hour_price_change=meta.get("one_hour_price_change"),
        one_day_price_change=meta.get("one_day_price_change"),
    )
    if should_pull:
        return None

    v24 = safe_float(meta.get("volume_24hr"))
    v1w = safe_float(meta.get("volume_1wk")) if meta.get("volume_1wk") is not None else None
    liq = safe_float(meta.get("liquidity_usd"))
    d1h = meta.get("one_hour_price_change")
    d1d = meta.get("one_day_price_change")
    d1w = meta.get("one_week_price_change")
    neg_r = bool(meta.get("neg_risk", False))
    _, _, cl_key = classify_lp2a_catalyst_and_cluster(
        str(meta.get("question") or ""),
        str(meta.get("slug") or ""),
        strict_calm_mode=True,
        block_weather_markets=True,
        description=str(meta.get("description") or ""),
    )

    v_band = safe_float(meta.get("rewards_max_spread_cents")) / 100.0
    best_cand: Optional[Dict[str, Any]] = None
    best_score = -1e18
    # Strictly deep behind-L1 (2..3 ticks behind L1; zero L1-join, zero 1-tick front exposure)
    for beh in (2, 3):
        cand = build_lp_candidate_dual_buy(
            meta, yb, nb, ltp_y, now_ts,
            tag=f"{tag}_B{beh}",
            behind_l1=beh,
            allow_99_dead=False,
            min_mid=0.18,
            max_mid=0.82,
            min_pool=20.0,
            min_wall_3c=400.0,
            use_adj_mid=True,
            use_tightened_ub=True,
        )
        if cand is None:
            continue
        m_ref = safe_float(cand.get("midpoint"))
        by_p = safe_float(cand.get("bid_yes_px"))
        bn_p = safe_float(cand.get("bid_no_px"))
        dist_y = abs(m_ref - by_p)
        dist_n = abs((1.0 - bn_p) - m_ref)
        # Guarantee genuine >= 2.0c distance from midpoint while staying cleanly inside (v - 0.5c)
        if min(dist_y, dist_n) < 0.020 - 1e-6 or max(dist_y, dist_n) > (v_band - 0.005) + 1e-6:
            continue
        q_chk = float(max(5, int(cand.get("min_shares") or 20)))
        ok_bs, _, bs_met = evaluate_lp2a_inventory_bleed_shield(
            yb,
            nb,
            bid_yes_px=by_p,
            bid_no_px=bn_p,
            shares=q_chk,
            fee_spec=fspec,
            neg_risk=neg_r,
            volume_24hr=v24,
            volume_1wk=v1w,
            market_liquidity_usd=liq,
            one_hour_price_change=(safe_float(d1h) if d1h is not None else None),
            one_day_price_change=(safe_float(d1d) if d1d is not None else None),
            one_week_price_change=(safe_float(d1w) if d1w is not None else None),
            max_1h_price_change=0.010,
            max_1d_price_change=0.020,
            is_l1_join=False,
            for_entry=True,
        )
        if not ok_bs:
            continue
        pool_d = safe_float(cand.get("eff_daily_pool_usd"), safe_float(cand.get("daily_pool_usd")))
        k_eff = max(1.0, safe_float(cand.get("k_eff"), 100.0))
        gross_est = pool_d * (q_chk / (k_eff + q_chk))
        scr_est = safe_float(cand.get("p_fill_scratch")) * abs(safe_float(cand.get("worst_1leg_ps"))) * q_chk
        net_est = gross_est - scr_est
        if net_est > best_score:
            best_score = net_est
            cand["entry_ahead_shares"] = float(bs_met.get("min_ahead_sh", 0.0))
            cand["shield_days"] = float(bs_met.get("shield_days", 0.0))
            cand["max_sweep_4x_drop"] = float(bs_met.get("max_sweep_4x_drop", 0.0))
            cand["cluster_key"] = str(cl_key or "")
            best_cand = cand
    return best_cand


def build_lp_candidate_cheap_single_sided(
    meta: Mapping[str, Any],
    yb: V8NormalizedBook,
    nb: V8NormalizedBook,
    ltp_y: Optional[float],
    now_ts: float,
    *,
    tag: str = "S1_CHEAP_1SIDED",
    behind_l1: int = 1,
    min_cheap_mid: float = 0.115,
    max_cheap_mid: float = 0.29,
    min_pool: float = 5.0,
    min_wall_3c: float = 300.0,
    max_shares_cap: int = 55,
    max_post_sweep_exit_loss_usd: float = 1.00,
) -> Optional[Dict[str, Any]]:
    pool_day = safe_float(meta.get("daily_pool_usd"))
    min_sz = max(5.0, safe_float(meta.get("rewards_min_size")))
    max_sp_c = safe_float(meta.get("rewards_max_spread_cents"))
    if pool_day < min_pool or max_sp_c <= 0.0:
        return None
    if str(meta.get("uma_status") or "").lower() == "disputed":
        return None
    if yb.best_bid is None or yb.best_ask is None or nb.best_bid is None or nb.best_ask is None:
        return None
    if yb.best_bid >= yb.best_ask or nb.best_bid >= nb.best_ask:
        return None

    end_ts = meta.get("end_ts")
    crt_ts = meta.get("created_ts")
    tte_h = max(0.0, (float(end_ts) - now_ts) / 3600.0) if end_ts is not None else None
    age_h = max(0.0, (now_ts - float(crt_ts)) / 3600.0) if crt_ts is not None else None
    if tte_h is not None and (tte_h < 24.0 or tte_h > 180.0 * 24.0):
        return None

    cat_blk, _, cl_key = classify_lp2a_catalyst_and_cluster(
        meta["question"], meta["slug"],
        rem_tte_sec=(tte_h * 3600.0 if tte_h is not None else None),
        strict_calm_mode=True, block_weather_markets=False, description=meta.get("description", ""),
    )
    if cat_blk or is_weather_market(meta["question"], cl_key):
        return None

    _, adj_mid = compute_adjusted_midpoint(yb, min_sz, ltp_y)
    if adj_mid is None:
        return None

    if min_cheap_mid <= adj_mid <= max_cheap_mid:
        side, bk, side_mid = "YES", yb, adj_mid
    elif (1.0 - max_cheap_mid) <= adj_mid <= (1.0 - min_cheap_mid):
        side, bk, side_mid = "NO", nb, 1.0 - adj_mid
    else:
        return None

    w3_side = compute_wall_3c(bk)
    if w3_side < min_wall_3c:
        return None
    vol24 = safe_float(meta.get("volume_24hr"))
    liq = safe_float(meta.get("liquidity_usd"))
    ok_f, _ = passes_lp2a_fortress_calm_hard_gate(
        w3_side, vol24, market_liquidity_usd=liq, market_age_hours=age_h, tte_hours=tte_h, strict_calm_mode=True
    )
    if not ok_f:
        return None

    tk = bk.tick_size if bk.tick_size > 0 else 0.01
    bb, ba = float(bk.best_bid), float(bk.best_ask)
    if behind_l1 >= 1:
        beh_off = max(float(behind_l1) * tk, 0.003 * float(behind_l1))
        bid_px = round(math.floor((bb - beh_off + 1e-9) / tk) * tk, 4)
        if bid_px < 0.05 or bid_px >= bb - 1e-9 or compute_ahead_shares(bk, bid_px) < max(40.0, 1.5 * min_sz):
            return None
    else:
        bid_px = round(bb, 4)
        if bid_px >= ba - 1e-9:
            return None

    v = max_sp_c / 100.0
    s_dist = abs(side_mid - bid_px)
    if s_dist >= v - 1e-6:
        return None

    # Exact post-sweep L2 exit-depth sizing cap:
    # If our bid at `bid_px` gets swept, bids >= `bid_px` are gone; walk ONLY resting bids < `bid_px`
    # so we NEVER oversize into an air-pocket below our quote!
    fspec = _fee_spec_from_meta(meta)
    post_sweep_bids = tuple((float(px), float(sz)) for px, sz in bk.bids if float(px) < bid_px - 1e-6)
    if not post_sweep_bids:
        return None
    post_sweep_bk = V8NormalizedBook(
        token_id=bk.token_id,
        bids=post_sweep_bids,
        asks=bk.asks,
        tick_size=bk.tick_size,
        min_order_size=bk.min_order_size,
    )
    q_min_int = max(5, int(math.ceil(min_sz - 1e-9)))
    unw_min = walk_l2_sell_proceeds_for_shares(post_sweep_bk, float(q_min_int), fspec)
    if unw_min is None:
        return None
    min_loss_usd = (bid_px * q_min_int) - float(unw_min[0])
    min_loss_ps = min_loss_usd / float(q_min_int)
    if min_loss_usd > float(max_post_sweep_exit_loss_usd) + 1e-6 or min_loss_ps > 0.030 + 1e-6:
        return None

    # Cap shares to <= 35% of remaining 3c post-sweep bid cushion and <= `max_post_sweep_exit_loss_usd`
    post_3c_depth = sum(sz for px, sz in post_sweep_bids if px >= bid_px - 0.0301)
    q_depth_cap = min(int(max_shares_cap), int(math.floor(post_3c_depth * 0.35)))
    if q_depth_cap < q_min_int:
        return None
    q_safe = q_min_int
    unw_safe = unw_min
    for q_try in range(q_depth_cap, q_min_int - 1, -1):
        u_try = walk_l2_sell_proceeds_for_shares(post_sweep_bk, float(q_try), fspec)
        if u_try is None:
            continue
        loss_try = (bid_px * q_try) - float(u_try[0])
        if loss_try <= float(max_post_sweep_exit_loss_usd) + 1e-6 and (loss_try / float(q_try)) <= 0.030 + 1e-6:
            q_safe = q_try
            unw_safe = u_try
            break
    worst_1leg_ps = round(min(-0.015, (float(unw_safe[0]) / float(q_safe)) - bid_px), 6)

    sc_raw = compute_polymarket_quadratic_spread_score(s_dist, v, min_sz, min_sz)
    qm = compute_polymarket_q_min(sc_raw, 0.0, adj_mid, single_sided_divisor=3.0)
    if qm <= 0.0:
        return None
    alpha = qm / min_sz
    tight_ub, _ = compute_tightened_pool_ub(yb, v, adj_mid, min_sz)
    armor_side = compute_lp2a_fortress_armor_ratio(w3_side, vol24)
    p_fill = compute_lp2a_dynamic_p_fill_scratch(
        min_bid_wall_3c_shares=w3_side, volume_24hr=vol24, tte_hours=tte_h,
        market_liquidity_usd=liq, market_age_hours=age_h,
    )

    return {
        "market_id": meta["market_id"],
        "condition_id": meta["condition_id"],
        "event_id": meta["event_id"],
        "cluster_key": cl_key,
        "question": meta["question"],
        "yes_token": meta["yes_token"],
        "no_token": meta["no_token"],
        "mode": "SINGLE_SIDED",
        "tag": tag,
        "bid_yes_px": bid_px if side == "YES" else 0.0,
        "bid_no_px": bid_px if side == "NO" else 0.0,
        "single_side": side,
        "yes_share_ratio": 1.0 if side == "YES" else 0.0,
        "no_share_ratio": 1.0 if side == "NO" else 0.0,
        "unit_cost_usd": round(bid_px, 4),
        "daily_pool_usd": pool_day,
        "eff_daily_pool_usd": pool_day,
        "holding_rewards_enabled": False,
        "holding_yield_usd_per_unit_day": 0.0,
        "rewards_min_size": min_sz,
        "min_shares": q_min_int,
        "rewards_max_spread_cents": max_sp_c,
        "alpha_q_factor": round(alpha, 6),
        "competing_ub": tight_ub,
        "k_eff": round(tight_ub / max(1e-9, alpha), 4),
        "worst_1leg_ps": worst_1leg_ps,
        "p_fill_scratch": round(p_fill, 6),
        "fortress_armor_ratio": armor_side,
        "min_wall_3c": w3_side,
        "volume_24hr": vol24,
        "age_hours": round(age_h, 2) if age_h is not None else None,
        "tte_hours": round(tte_h, 2) if tte_h is not None else None,
        "midpoint": adj_mid,
        "max_shares_cap": int(q_safe),
        "behind_l1": int(behind_l1),
    }


def build_lp_candidate_asymmetric_q(
    meta: Mapping[str, Any],
    yb: V8NormalizedBook,
    nb: V8NormalizedBook,
    ltp_y: Optional[float],
    now_ts: float,
    *,
    tag: str = "S4B_ASYM_Q",
    min_pool: float = 10.0,
) -> Optional[Dict[str, Any]]:
    """
    `S4b` Asymmetric `Q_1 == Q_2` (`q_yes != q_no`) on lopsided Fortress walls:
      Joins L1 on the thick fortress side (`wall >= 1,000` & `>= 1.5x` opposing wall) while
      staying behind L1 on the thinner side and scaling the thinner side's share count so `Q_1 == Q_2`.
    """
    pool_day = safe_float(meta.get("daily_pool_usd"))
    min_sz = max(5.0, safe_float(meta.get("rewards_min_size")))
    max_sp_c = safe_float(meta.get("rewards_max_spread_cents"))
    if pool_day < min_pool or max_sp_c <= 0.0:
        return None
    if str(meta.get("uma_status") or "").lower() == "disputed":
        return None
    if yb.best_bid is None or yb.best_ask is None or nb.best_bid is None or nb.best_ask is None:
        return None
    if yb.best_bid >= yb.best_ask or nb.best_bid >= nb.best_ask:
        return None
    end_ts, crt_ts = meta.get("end_ts"), meta.get("created_ts")
    tte_h = max(0.0, (float(end_ts) - now_ts) / 3600.0) if end_ts is not None else None
    age_h = max(0.0, (now_ts - float(crt_ts)) / 3600.0) if crt_ts is not None else None
    if tte_h is not None and (tte_h < 24.0 or tte_h > 180.0 * 24.0):
        return None
    cat_blk, _, cl_key = classify_lp2a_catalyst_and_cluster(
        meta["question"], meta["slug"],
        rem_tte_sec=(tte_h * 3600.0 if tte_h is not None else None),
        strict_calm_mode=True, block_weather_markets=False, description=meta.get("description", ""),
    )
    if cat_blk or is_weather_market(meta["question"], cl_key):
        return None
    _, adj_m = compute_adjusted_midpoint(yb, min_sz, ltp_y)
    if adj_m is None or not (0.15 <= adj_m <= 0.85):
        return None

    yw3, nw3 = compute_wall_3c(yb), compute_wall_3c(nb)
    min_w3 = min(yw3, nw3)
    if min_w3 < 200.0:
        return None
    vol24, liq = safe_float(meta.get("volume_24hr")), safe_float(meta.get("liquidity_usd"))
    ok_f, _ = passes_lp2a_fortress_calm_hard_gate(
        min_w3, vol24, market_liquidity_usd=liq, market_age_hours=age_h, tte_hours=tte_h, strict_calm_mode=True
    )
    if not ok_f:
        return None

    tk_y, tk_n = yb.tick_size or 0.01, nb.tick_size or 0.01
    if yw3 >= 1000.0 and yw3 >= 1.5 * nw3:
        by_p = round(float(yb.best_bid), 4)
        bn_p = round(math.floor((float(nb.best_bid) - max(tk_n, 0.003) + 1e-9) / tk_n) * tk_n, 4)
        if compute_ahead_shares(nb, bn_p) < max(40.0, 1.5 * min_sz):
            return None
    elif nw3 >= 1000.0 and nw3 >= 1.5 * yw3:
        bn_p = round(float(nb.best_bid), 4)
        by_p = round(math.floor((float(yb.best_bid) - max(tk_y, 0.003) + 1e-9) / tk_y) * tk_y, 4)
        if compute_ahead_shares(yb, by_p) < max(40.0, 1.5 * min_sz):
            return None
    else:
        return None

    if by_p <= 0.01 or bn_p <= 0.01 or (by_p + bn_p) > 0.985 or by_p >= yb.best_ask - 1e-9 or bn_p >= nb.best_ask - 1e-9:
        return None
    v = max_sp_c / 100.0
    ay = compute_polymarket_quadratic_spread_score(abs(adj_m - by_p), v, 1.0, 0.0)
    an = compute_polymarket_quadratic_spread_score(abs((1.0 - bn_p) - adj_m), v, 1.0, 0.0)
    if ay <= 1e-6 or an <= 1e-6:
        return None

    # Base unit = 1 share on tight side + ratio shares on behind-L1 side so Q_1 == Q_2!
    if ay >= an:
        ry, rn = 1.0, min(2.5, ay / an)
        eff_alpha = min(ay, rn * an)
    else:
        rn, ry = 1.0, min(2.5, an / ay)
        eff_alpha = min(an, ry * ay)
    unit_cost = round(by_p * ry + bn_p * rn, 4)
    tight_ub, _ = compute_tightened_pool_ub(yb, v, adj_m, min_sz)
    armor = compute_lp2a_fortress_armor_ratio(min_w3, vol24)
    p_fill = compute_lp2a_dynamic_p_fill_scratch(
        min_bid_wall_3c_shares=min_w3, volume_24hr=vol24, tte_hours=tte_h,
        market_liquidity_usd=liq, market_age_hours=age_h,
    ) * 1.85  # one side on L1 behind >=1000sh wall, other side behind L1

    return {
        "market_id": meta["market_id"],
        "condition_id": meta["condition_id"],
        "event_id": meta["event_id"],
        "cluster_key": cl_key,
        "question": meta["question"],
        "yes_token": meta["yes_token"],
        "no_token": meta["no_token"],
        "mode": "ASYMMETRIC_DUAL",
        "tag": tag,
        "bid_yes_px": by_p,
        "bid_no_px": bn_p,
        "single_side": "",
        "yes_share_ratio": round(ry, 4),
        "no_share_ratio": round(rn, 4),
        "unit_cost_usd": unit_cost,
        "daily_pool_usd": pool_day,
        "eff_daily_pool_usd": pool_day,
        "holding_rewards_enabled": False,
        "holding_yield_usd_per_unit_day": 0.0,
        "rewards_min_size": min_sz,
        "min_shares": int(math.ceil(min_sz)),
        "rewards_max_spread_cents": max_sp_c,
        "alpha_q_factor": round(eff_alpha, 6),
        "competing_ub": tight_ub,
        "k_eff": round(tight_ub / max(1e-9, eff_alpha), 4),
        "worst_1leg_ps": -0.015,
        "p_fill_scratch": round(min(0.65, p_fill), 6),
        "fortress_armor_ratio": armor,
        "min_wall_3c": min_w3,
        "volume_24hr": vol24,
        "age_hours": round(age_h, 2) if age_h is not None else None,
        "tte_hours": round(tte_h, 2) if tte_h is not None else None,
        "midpoint": adj_m,
        "max_shares_cap": 9999,
        "behind_l1": 0,
    }


def build_lp_candidate_extreme_tail(
    meta: Mapping[str, Any],
    yb: V8NormalizedBook,
    nb: V8NormalizedBook,
    ltp_y: Optional[float],
    now_ts: float,
    *,
    tag: str = "S2A_EXTREME_TAIL",
    min_pool: float = 5.0,
) -> Optional[Dict[str, Any]]:
    """`S2a` Extreme-Tail Vacuum (`mid in (0.015, 0.095]` or `[0.905, 0.985)` where single-sided scores 0)."""
    pool_day = safe_float(meta.get("daily_pool_usd"))
    min_sz = max(5.0, safe_float(meta.get("rewards_min_size")))
    max_sp_c = safe_float(meta.get("rewards_max_spread_cents"))
    if pool_day < min_pool or max_sp_c <= 0.0:
        return None
    if str(meta.get("uma_status") or "").lower() == "disputed":
        return None
    if yb.best_bid is None or yb.best_ask is None or nb.best_bid is None or nb.best_ask is None:
        return None
    if yb.best_bid >= yb.best_ask or nb.best_bid >= nb.best_ask:
        return None
    end_ts, crt_ts = meta.get("end_ts"), meta.get("created_ts")
    tte_h = max(0.0, (float(end_ts) - now_ts) / 3600.0) if end_ts is not None else None
    age_h = max(0.0, (now_ts - float(crt_ts)) / 3600.0) if crt_ts is not None else None
    if tte_h is not None and (tte_h < 24.0 or tte_h > 180.0 * 24.0):
        return None
    cat_blk, _, cl_key = classify_lp2a_catalyst_and_cluster(
        meta["question"], meta["slug"],
        rem_tte_sec=(tte_h * 3600.0 if tte_h is not None else None),
        strict_calm_mode=True, block_weather_markets=False, description=meta.get("description", ""),
    )
    if cat_blk or is_weather_market(meta["question"], cl_key):
        return None
    _, adj_m = compute_adjusted_midpoint(yb, min_sz, ltp_y)
    if adj_m is None or not (0.015 <= adj_m <= 0.095 or 0.905 <= adj_m <= 0.985):
        return None

    exp_bk = nb if adj_m < 0.10 else yb
    w3_exp = compute_wall_3c(exp_bk)
    if w3_exp < 300.0:
        return None
    vol24, liq = safe_float(meta.get("volume_24hr")), safe_float(meta.get("liquidity_usd"))
    ok_f, _ = passes_lp2a_fortress_calm_hard_gate(
        w3_exp, vol24, market_liquidity_usd=liq, market_age_hours=age_h, tte_hours=tte_h, strict_calm_mode=True
    )
    if not ok_f:
        return None

    tk_y, tk_n = yb.tick_size or 0.01, nb.tick_size or 0.01
    if adj_m < 0.10:
        by_p = round(float(yb.best_bid), 4)
        bn_p = round(math.floor((float(nb.best_bid) - max(tk_n, 0.003) + 1e-9) / tk_n) * tk_n, 4)
        if compute_ahead_shares(nb, bn_p) < max(40.0, 1.5 * min_sz):
            return None
    else:
        bn_p = round(float(nb.best_bid), 4)
        by_p = round(math.floor((float(yb.best_bid) - max(tk_y, 0.003) + 1e-9) / tk_y) * tk_y, 4)
        if compute_ahead_shares(yb, by_p) < max(40.0, 1.5 * min_sz):
            return None

    if by_p <= 0.001 or bn_p <= 0.001 or (by_p + bn_p) > 0.995 or by_p >= yb.best_ask - 1e-9 or bn_p >= nb.best_ask - 1e-9:
        return None
    v = max_sp_c / 100.0
    sc_y = compute_polymarket_quadratic_spread_score(abs(adj_m - by_p), v, min_sz, min_sz)
    sc_n = compute_polymarket_quadratic_spread_score(abs((1.0 - bn_p) - adj_m), v, min_sz, min_sz)
    qm = compute_polymarket_q_min(sc_y, sc_n, adj_m)
    if qm <= 0.0:
        return None
    alpha = qm / min_sz
    tight_ub, _ = compute_tightened_pool_ub(yb, v, adj_m, min_sz)
    armor_exp = compute_lp2a_fortress_armor_ratio(w3_exp, vol24)
    p_fill = compute_lp2a_dynamic_p_fill_scratch(
        min_bid_wall_3c_shares=w3_exp, volume_24hr=vol24, tte_hours=tte_h,
        market_liquidity_usd=liq, market_age_hours=age_h,
    )

    return {
        "market_id": meta["market_id"],
        "condition_id": meta["condition_id"],
        "event_id": meta["event_id"],
        "cluster_key": cl_key,
        "question": meta["question"],
        "yes_token": meta["yes_token"],
        "no_token": meta["no_token"],
        "mode": "DUAL_BUY",
        "tag": tag,
        "bid_yes_px": by_p,
        "bid_no_px": bn_p,
        "single_side": "",
        "yes_share_ratio": 1.0,
        "no_share_ratio": 1.0,
        "unit_cost_usd": round(min(1.0, by_p + bn_p), 4),
        "daily_pool_usd": pool_day,
        "eff_daily_pool_usd": pool_day,
        "holding_rewards_enabled": False,
        "holding_yield_usd_per_unit_day": 0.0,
        "rewards_min_size": min_sz,
        "min_shares": int(math.ceil(min_sz)),
        "rewards_max_spread_cents": max_sp_c,
        "alpha_q_factor": round(alpha, 6),
        "competing_ub": tight_ub,
        "k_eff": round(tight_ub / max(1e-9, alpha), 4),
        "worst_1leg_ps": -0.040,  # explicit 4c tail jump-up haircut
        "p_fill_scratch": round(p_fill, 6),
        "fortress_armor_ratio": armor_exp,
        "min_wall_3c": w3_exp,
        "volume_24hr": vol24,
        "age_hours": round(age_h, 2) if age_h is not None else None,
        "tte_hours": round(tte_h, 2) if tte_h is not None else None,
        "midpoint": adj_m,
        "max_shares_cap": 9999,
        "behind_l1": 1,
    }


def build_lp_candidate_proactive_lp2b(
    meta: Mapping[str, Any],
    yb: V8NormalizedBook,
    nb: V8NormalizedBook,
    ltp_y: Optional[float],
    now_ts: float,
    *,
    tag: str = "S6_PROACTIVE_LP2B",
) -> Optional[Dict[str, Any]]:
    """`S6` Proactive `LP_2B` Post-Clinch Two-Sided Tail Lock (`>0.94` clinched / UMA proposed reward pool)."""
    pool_day = safe_float(meta.get("daily_pool_usd"))
    min_sz = max(5.0, safe_float(meta.get("rewards_min_size")))
    max_sp_c = safe_float(meta.get("rewards_max_spread_cents"))
    if pool_day < 5.0 or max_sp_c <= 0.0:
        return None
    if str(meta.get("uma_status") or "").lower() == "disputed":
        return None
    _, adj_m = compute_adjusted_midpoint(yb, min_sz, ltp_y)
    if adj_m is None or not (adj_m >= 0.94 or adj_m <= 0.06):
        return None
    w_side = "YES" if adj_m >= 0.94 else "NO"
    w_mid = adj_m if w_side == "YES" else (1.0 - adj_m)
    end_ts = meta.get("end_ts")
    tte_h = max(0.0, (float(end_ts) - now_ts) / 3600.0) if end_ts is not None else None
    is_prop = str(meta.get("uma_status") or "").lower() == "proposed"
    if not (is_prop or (w_mid >= 0.975 and (tte_h is None or tte_h <= 72.0))):
        return None
    w_bk = yb if w_side == "YES" else nb
    if w_bk.best_bid is None or w_bk.best_ask is None:
        return None

    basis_px = min(0.996, float(w_bk.best_ask))
    ev2b = evaluate_lp_reward_and_rebate_market(
        market_id=meta["market_id"], condition_id=meta["condition_id"],
        yes_book=yb, no_book=nb, fee_spec=_fee_spec_from_meta(meta),
        daily_pool_usd=pool_day, rewards_min_size=min_sz, rewards_max_spread_cents=max_sp_c,
        holding_rewards_enabled=bool(meta.get("holding_rewards_enabled")),
        is_post_clinch_locked=True, clinched_winner_side=w_side, held_winner_basis_px=basis_px,
        uma_status=meta["uma_status"], volume_24hr=safe_float(meta.get("volume_24hr")),
    )
    if ev2b is None or ev2b.our_q_min_score <= 0.0 or not ev2b.live_riskless_eligible:
        return None
    alpha = ev2b.our_q_min_score / min_sz
    unit_cost = round(ev2b.recommended_bid_px + basis_px, 4)
    hold_ps = (HOLDING_REWARDS_APY / 365.0) if meta.get("holding_rewards_enabled") else 0.0

    return {
        "market_id": meta["market_id"],
        "condition_id": meta["condition_id"],
        "event_id": meta["event_id"],
        "cluster_key": "",
        "question": meta["question"],
        "yes_token": meta["yes_token"],
        "no_token": meta["no_token"],
        "mode": "LP_2B_TAIL",
        "tag": tag,
        "winner_side": w_side,
        "basis_px": round(basis_px, 4),
        "bid_yes_px": round(ev2b.recommended_bid_px, 4) if w_side == "YES" else 0.0,
        "bid_no_px": round(ev2b.recommended_bid_px, 4) if w_side == "NO" else 0.0,
        "ask_yes_px": round(ev2b.recommended_ask_px, 4) if w_side == "YES" else 0.0,
        "ask_no_px": round(ev2b.recommended_ask_px, 4) if w_side == "NO" else 0.0,
        "single_side": w_side,
        "yes_share_ratio": 1.0,
        "no_share_ratio": 1.0,
        "unit_cost_usd": unit_cost,
        "daily_pool_usd": pool_day,
        "eff_daily_pool_usd": pool_day,
        "holding_rewards_enabled": bool(meta.get("holding_rewards_enabled")),
        "holding_yield_usd_per_unit_day": round(hold_ps, 6),
        "rewards_min_size": min_sz,
        "min_shares": int(math.ceil(min_sz)),
        "rewards_max_spread_cents": max_sp_c,
        "alpha_q_factor": round(alpha, 6),
        "competing_ub": ev2b.competing_pool_q_upper_bound,
        "k_eff": round(ev2b.competing_pool_q_upper_bound / max(1e-9, alpha), 4),
        "worst_1leg_ps": ev2b.worst_case_single_fill_pnl_per_share,
        "p_fill_scratch": 0.02,  # near-R0 clinched lock
        "fortress_armor_ratio": 5.0,
        "min_wall_3c": compute_wall_3c(w_bk),
        "volume_24hr": safe_float(meta.get("volume_24hr")),
        "age_hours": None,
        "tte_hours": round(tte_h, 2) if tte_h is not None else None,
        "midpoint": adj_m,
        "max_shares_cap": 9999,
        "slot_cap_override_usd": 40.0,  # LP_2B requires 2x shares collateral (~$39 for min_size=20)
        "behind_l1": 0,
    }


def build_lp_candidate_mkr_reward_locked(
    meta: Mapping[str, Any],
    yb: V8NormalizedBook,
    nb: V8NormalizedBook,
    ltp_y: Optional[float],
    now_ts: float,
    *,
    tag: str = "Q1_MKR_LOCKED",
) -> Optional[Dict[str, Any]]:
    """
    Fixed `MKR_REWARD_LOCKED_CARRY` (Quarantined Strategy #1):
      - Removes the bogus per-market `$1.00/day` sweep floor (Polymarket aggregates across all markets).
      - Captures near-locked (`w_mid >= 0.945`, `best_bid >= 0.94`, `spread <= 0.030`, `wall_3c >= 300`)
        pre-UMA tail reward pools with two-sided inventory-backed `LP_2B_TAIL`.
      - Strictly enforces `ev2b.live_riskless_eligible` (`ask_px >= basis_px`) so zero below-basis traps enter.
    """
    pool_day = safe_float(meta.get("daily_pool_usd"))
    min_sz = max(5.0, safe_float(meta.get("rewards_min_size")))
    max_sp_c = safe_float(meta.get("rewards_max_spread_cents"))
    if pool_day < 5.0 or max_sp_c <= 0.0:
        return None
    if str(meta.get("uma_status") or "").lower() == "disputed":
        return None
    if is_fortress_plus_jump_market(meta.get("question", ""), meta.get("slug", ""), meta.get("description", "")):
        return None
    _, adj_m = compute_adjusted_midpoint(yb, min_sz, ltp_y)
    if adj_m is None or not (adj_m >= 0.945 or adj_m <= 0.055):
        return None
    w_side = "YES" if adj_m >= 0.945 else "NO"
    w_bk = yb if w_side == "YES" else nb
    if w_bk.best_bid is None or w_bk.best_ask is None:
        return None
    w_bb, w_ba = float(w_bk.best_bid), float(w_bk.best_ask)
    if w_bb < 0.94 or w_ba > 0.997 or w_bb >= w_ba or (w_ba - w_bb) > 0.0305:
        return None
    w_wall = compute_wall_3c(w_bk)
    if w_wall < 300.0:
        return None

    basis_px = min(0.996, w_ba)
    ev2b = evaluate_lp_reward_and_rebate_market(
        market_id=meta["market_id"], condition_id=meta["condition_id"],
        yes_book=yb, no_book=nb, fee_spec=_fee_spec_from_meta(meta),
        daily_pool_usd=pool_day, rewards_min_size=min_sz, rewards_max_spread_cents=max_sp_c,
        holding_rewards_enabled=bool(meta.get("holding_rewards_enabled")),
        is_post_clinch_locked=True, clinched_winner_side=w_side, held_winner_basis_px=basis_px,
        uma_status=meta["uma_status"], volume_24hr=safe_float(meta.get("volume_24hr")),
    )
    if ev2b is None or ev2b.our_q_min_score <= 0.0 or not ev2b.live_riskless_eligible:
        return None
    alpha = ev2b.our_q_min_score / min_sz
    unit_cost = round(ev2b.recommended_bid_px + basis_px, 4)
    hold_ps = (HOLDING_REWARDS_APY / 365.0) if meta.get("holding_rewards_enabled") else 0.0
    end_ts = meta.get("end_ts")
    tte_h = max(0.0, (float(end_ts) - now_ts) / 3600.0) if end_ts is not None else None

    return {
        "market_id": meta["market_id"],
        "condition_id": meta["condition_id"],
        "event_id": meta["event_id"],
        "cluster_key": "",
        "question": meta["question"],
        "yes_token": meta["yes_token"],
        "no_token": meta["no_token"],
        "mode": "LP_2B_TAIL",
        "tag": tag,
        "winner_side": w_side,
        "basis_px": round(basis_px, 4),
        "bid_yes_px": round(ev2b.recommended_bid_px, 4) if w_side == "YES" else 0.0,
        "bid_no_px": round(ev2b.recommended_bid_px, 4) if w_side == "NO" else 0.0,
        "ask_yes_px": round(ev2b.recommended_ask_px, 4) if w_side == "YES" else 0.0,
        "ask_no_px": round(ev2b.recommended_ask_px, 4) if w_side == "NO" else 0.0,
        "single_side": w_side,
        "yes_share_ratio": 1.0,
        "no_share_ratio": 1.0,
        "unit_cost_usd": unit_cost,
        "daily_pool_usd": pool_day,
        "eff_daily_pool_usd": pool_day,
        "holding_rewards_enabled": bool(meta.get("holding_rewards_enabled")),
        "holding_yield_usd_per_unit_day": round(hold_ps, 6),
        "rewards_min_size": min_sz,
        "min_shares": int(math.ceil(min_sz)),
        "rewards_max_spread_cents": max_sp_c,
        "alpha_q_factor": round(alpha, 6),
        "competing_ub": ev2b.competing_pool_q_upper_bound,
        "k_eff": round(ev2b.competing_pool_q_upper_bound / max(1e-9, alpha), 4),
        "worst_1leg_ps": ev2b.worst_case_single_fill_pnl_per_share,
        "p_fill_scratch": 0.025,
        "fortress_armor_ratio": 5.0,
        "min_wall_3c": w_wall,
        "volume_24hr": safe_float(meta.get("volume_24hr")),
        "age_hours": None,
        "tte_hours": round(tte_h, 2) if tte_h is not None else None,
        "midpoint": adj_m,
        "max_shares_cap": 9999,
        "slot_cap_override_usd": 45.0,
        "behind_l1": 0,
    }


def select_q3_edge_rebate_markets(
    metas: Mapping[str, Dict[str, Any]],
    books: Mapping[str, LiveBookState],
    now_ts: float,
    max_markets: int = 12,
    min_abs_obi: float = 0.40,
    min_cushion_shares: float = 120.0,
) -> List[Dict[str, Any]]:
    """
    Fixed `D1_REBATE_MAKER` / Shielded Edge-First Maker Rebates selector (Quarantined Strategy #3):
      - Excludes proven toxic `tech_fees` (Ornn GPU indices) & `economics_fees` + Fortress-Plus jump families.
      - Requires `rebate_rate >= 0.20`, `spread >= 0.015`, `vol24 >= $15k`, and strong L2 OBI (`|obi| >= 0.40`,
        supporting cushion >= `120` shares) so we quote ONLY the cushioned edge-supported side (`BUY` or `SELL`).
    """
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for meta in metas.values():
        if not meta.get("fees_enabled"):
            continue
        ft = str(meta.get("fee_type") or "")
        if ft in Q3_BLOCKED_FEE_TYPES or ft == "zero_fees":
            continue
        if safe_float(meta.get("rebate_rate")) < 0.20 - 1e-9:
            continue
        if str(meta.get("uma_status") or "").lower() == "disputed":
            continue
        if is_fortress_plus_jump_market(meta.get("question", ""), meta.get("slug", ""), meta.get("description", "")):
            continue
        vol24 = safe_float(meta.get("volume_24hr"))
        if vol24 < 15_000.0:
            continue
        if ft == "sports_fees_v3":
            gs = meta.get("game_start_ts")
            if gs is not None and (float(gs) - now_ts) < 7200.0:
                continue
        st_y = books.get(meta["yes_token"])
        if st_y is None:
            continue
        yb = st_y.to_v8_book()
        if yb.best_bid is None or yb.best_ask is None or yb.best_bid >= yb.best_ask:
            continue
        mid, sp = yb.midpoint, yb.spread
        if mid is None or sp is None or not (0.20 <= mid <= 0.80) or sp < 0.0149:
            continue
        obi, b3, a3 = compute_book_obi_3c(yb)
        if obi >= min_abs_obi and b3 >= min_cushion_shares:
            q_side, cush = "BUY", b3
        elif obi <= -min_abs_obi and a3 >= min_cushion_shares:
            q_side, cush = "SELL", a3
        else:
            continue
        reb_ps = compute_exact_maker_rebate_usd(
            1.0, mid, meta["fee_rate"], meta["fee_exponent"], meta["rebate_rate"]
        )
        if reb_ps <= 0.0005:
            continue
        score = (reb_ps + 0.5 * sp) * abs(obi) * math.log1p(vol24)
        scored.append((score, dict(meta, mid=mid, spread=sp, rebate_ps=reb_ps, quote_side=q_side, obi=obi, cushion_3c=cush)))
    scored.sort(key=lambda r: -r[0])
    chosen: List[Dict[str, Any]] = []
    by_ft: Dict[str, int] = defaultdict(int)
    for _, row in scored:
        if len(chosen) >= max_markets:
            break
        if by_ft[row["fee_type"]] >= 5:
            continue
        by_ft[row["fee_type"]] += 1
        chosen.append(row)
    return chosen


def select_b1_pol_sports_rebate_markets(
    metas: Mapping[str, Dict[str, Any]],
    books: Mapping[str, LiveBookState],
    now_ts: float,
    max_markets: int = 12,
    *,
    min_liq_usd: float = 2_500.0,
    min_cushion_3c_shares: float = 40.0,
    max_spread: float = 0.0205,
) -> List[Dict[str, Any]]:
    """
    Domain B (`18_B1_REBATE_POL_SPORTS_L1` / `24_B3_NO_TAKER_DUMP_POLITICS`) — Shielded Two-Sided L1 Maker
    Rebates strictly on `politics_elections_fees` + pre-game (`>= 2h`) `sports_fees_v3` (0% finance/tech/econ/jump).
    """
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for meta in metas.values():
        if not meta.get("fees_enabled"):
            continue
        ft = str(meta.get("fee_type") or "")
        if ft not in DOMAIN_B_ALLOWED_FEE_TYPES:
            continue
        if safe_float(meta.get("rebate_rate")) < 0.20 - 1e-9:
            continue
        if str(meta.get("uma_status") or "").lower() == "disputed":
            continue
        if ft != "sports_fees_v3" and (
            is_fortress_plus_jump_market(meta.get("question", ""), meta.get("slug", ""), meta.get("description", ""))
            or is_domain_a_jump_market(meta.get("question", ""), meta.get("slug", ""), meta.get("description", ""))
        ):
            continue
        vol24 = safe_float(meta.get("volume_24hr"))
        if vol24 < 15_000.0:
            continue
        liq = safe_float(meta.get("liquidity_usd"), 0.0)
        if min_liq_usd > 0.0 and liq > 0.0 and liq < min_liq_usd:
            continue
        if ft == "sports_fees_v3":
            gs = meta.get("game_start_ts")
            if gs is None or (float(gs) - now_ts) < 7200.0:
                continue
        st_y = books.get(meta["yes_token"])
        if st_y is None:
            continue
        yb = st_y.to_v8_book()
        if yb.best_bid is None or yb.best_ask is None or yb.best_bid >= yb.best_ask:
            continue
        mid, sp = yb.midpoint, yb.spread
        if mid is None or sp is None or not (0.15 <= mid <= 0.85) or sp < 0.0099 or sp > max_spread + 1e-9:
            continue
        _, b3, a3 = compute_book_obi_3c(yb)
        if min(b3, a3) < float(min_cushion_3c_shares):
            continue
        reb_ps = compute_exact_maker_rebate_usd(
            1.0, mid, meta["fee_rate"], meta["fee_exponent"], meta["rebate_rate"]
        )
        if reb_ps <= 0.0005:
            continue
        scored.append((reb_ps * math.log1p(vol24), dict(meta, mid=mid, spread=sp, rebate_ps=reb_ps, bid_cush_3c=b3, ask_cush_3c=a3)))
    scored.sort(key=lambda r: -r[0])
    chosen: List[Dict[str, Any]] = []
    by_ft: Dict[str, int] = defaultdict(int)
    for _, row in scored:
        if len(chosen) >= max_markets:
            break
        if by_ft[row["fee_type"]] >= 6:
            continue
        by_ft[row["fee_type"]] += 1
        chosen.append(row)
    return chosen


def select_b2_obi_pol_sports_markets(
    metas: Mapping[str, Dict[str, Any]],
    books: Mapping[str, LiveBookState],
    now_ts: float,
    max_markets: int = 12,
    min_abs_obi: float = 0.35,
    min_cushion_shares: float = 100.0,
) -> List[Dict[str, Any]]:
    """
    Domain B (`19_B2_OBI_POL_SPORTS`) — Fixed One-Sided OBI Edge-First Maker Rebates strictly on
    `politics_elections_fees` + pre-game (`>= 2h`) `sports_fees_v3` (`1c+` spread, `|obi| >= 0.35`, `cushion >= 100`).
    """
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for meta in metas.values():
        if not meta.get("fees_enabled"):
            continue
        ft = str(meta.get("fee_type") or "")
        if ft not in DOMAIN_B_ALLOWED_FEE_TYPES:
            continue
        if safe_float(meta.get("rebate_rate")) < 0.20 - 1e-9:
            continue
        if str(meta.get("uma_status") or "").lower() == "disputed":
            continue
        if is_fortress_plus_jump_market(meta.get("question", ""), meta.get("slug", ""), meta.get("description", "")):
            continue
        vol24 = safe_float(meta.get("volume_24hr"))
        if vol24 < 15_000.0:
            continue
        if ft == "sports_fees_v3":
            gs = meta.get("game_start_ts")
            if gs is not None and (float(gs) - now_ts) < 7200.0:
                continue
        st_y = books.get(meta["yes_token"])
        if st_y is None:
            continue
        yb = st_y.to_v8_book()
        if yb.best_bid is None or yb.best_ask is None or yb.best_bid >= yb.best_ask:
            continue
        mid, sp = yb.midpoint, yb.spread
        if mid is None or sp is None or not (0.20 <= mid <= 0.80) or sp < 0.0099:
            continue
        obi, b3, a3 = compute_book_obi_3c(yb)
        if obi >= min_abs_obi and b3 >= min_cushion_shares:
            q_side, cush = "BUY", b3
        elif obi <= -min_abs_obi and a3 >= min_cushion_shares:
            q_side, cush = "SELL", a3
        else:
            continue
        reb_ps = compute_exact_maker_rebate_usd(
            1.0, mid, meta["fee_rate"], meta["fee_exponent"], meta["rebate_rate"]
        )
        if reb_ps <= 0.0005:
            continue
        score = (reb_ps + 0.5 * sp) * abs(obi) * math.log1p(vol24)
        scored.append((score, dict(meta, mid=mid, spread=sp, rebate_ps=reb_ps, quote_side=q_side, obi=obi, cushion_3c=cush)))
    scored.sort(key=lambda r: -r[0])
    chosen: List[Dict[str, Any]] = []
    by_ft: Dict[str, int] = defaultdict(int)
    for _, row in scored:
        if len(chosen) >= max_markets:
            break
        if by_ft[row["fee_type"]] >= 6:
            continue
        by_ft[row["fee_type"]] += 1
        chosen.append(row)
    return chosen


def select_s7_maker_rebate_markets(
    metas: Mapping[str, Dict[str, Any]],
    books: Mapping[str, LiveBookState],
    now_ts: float,
    max_markets: int = 12,
) -> List[Dict[str, Any]]:
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for meta in metas.values():
        if not meta.get("fees_enabled"):
            continue
        ft = str(meta.get("fee_type") or "")
        if ft not in S7_ELIGIBLE_FEE_TYPES:
            continue
        if str(meta.get("uma_status") or "").lower() == "disputed":
            continue
        vol24 = safe_float(meta.get("volume_24hr"))
        if vol24 < 35_000.0:
            continue
        if ft == "sports_fees_v3":
            gs = meta.get("game_start_ts")
            if gs is not None and (float(gs) - now_ts) < 900.0:
                continue
        st_y = books.get(meta["yes_token"])
        if st_y is None:
            continue
        yb = st_y.to_v8_book()
        if yb.best_bid is None or yb.best_ask is None or yb.best_bid >= yb.best_ask:
            continue
        mid, sp = yb.midpoint, yb.spread
        if mid is None or sp is None or not (0.20 <= mid <= 0.80) or sp < 0.0099:
            continue
        reb_ps = compute_exact_maker_rebate_usd(
            1.0, mid, meta["fee_rate"], meta["fee_exponent"], meta["rebate_rate"]
        )
        if reb_ps <= 0.0005:
            continue
        scored.append((reb_ps * math.log1p(vol24), dict(meta, mid=mid, spread=sp, rebate_ps=reb_ps)))
    scored.sort(key=lambda r: -r[0])
    chosen: List[Dict[str, Any]] = []
    by_ft: Dict[str, int] = defaultdict(int)
    for _, row in scored:
        if len(chosen) >= max_markets:
            break
        if by_ft[row["fee_type"]] >= 4:
            continue
        by_ft[row["fee_type"]] += 1
        chosen.append(row)
    return chosen


# ============================================================================
# 6. Shadow Arena Engine (12 Tracks, Real-Time Fills, 500ms Unwinds, RAM Pruning)
# ============================================================================


class ShadowRewardsArena:
    def __init__(
        self,
        *,
        nav_usd: float = 263.94,
        data_dir: Path = DEFAULT_DATA_DIR,
        unwind_delay_sec: float = 0.50,
        refresh_interval_sec: float = 600.0,
        rest_reconcile_sec: float = 30.0,
        ws_outage_pull_sec: float = 10.0,
        ws_reconnect_grace_sec: float = 3.0,
        domain_b_budget_usd: float = 40.0,
        domain_b_rt_timeout_sec: float = 1200.0,
        domain_b3_rt_timeout_sec: float = 7200.0,
        domain_b_rt_stop_usd: float = 0.030,
        lp_passive_recovery_timeout_sec: float = 600.0,
        lp_passive_recovery_stop_usd: float = 0.025,
        lp_rewards_ledger_path: Optional[Path] = DEFAULT_LP_REWARDS_LEDGER_PATH,
    ) -> None:
        self.nav_usd = float(nav_usd)
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.data_dir / "arena_state.json"
        self.events_path = self.data_dir / "fills_and_events.jsonl"
        self.minutes_path = self.data_dir / "minute_snapshots.jsonl"
        self.scoreboard_path = self.data_dir / "SHADOW_SCOREBOARD.md"
        self.unwind_delay_sec = float(unwind_delay_sec)
        self.refresh_interval_sec = float(refresh_interval_sec)
        self.rest_reconcile_sec = float(rest_reconcile_sec)
        self.ws_outage_pull_sec = float(ws_outage_pull_sec)
        self.ws_reconnect_grace_sec = float(ws_reconnect_grace_sec)
        self.domain_b_budget_usd = float(domain_b_budget_usd)
        self.domain_b_rt_timeout_sec = float(domain_b_rt_timeout_sec)
        self.domain_b3_rt_timeout_sec = float(domain_b3_rt_timeout_sec)
        self.domain_b_rt_stop_usd = float(domain_b_rt_stop_usd)
        self.lp_passive_recovery_timeout_sec = float(lp_passive_recovery_timeout_sec)
        self.lp_passive_recovery_stop_usd = float(lp_passive_recovery_stop_usd)
        self.lp_rewards_ledger_path = Path(lp_rewards_ledger_path) if lp_rewards_ledger_path is not None else None

        self.fetcher = PublicPolymarketFetcher()
        self.books: Dict[str, LiveBookState] = {}
        self.metas: Dict[str, Dict[str, Any]] = {}
        self.token_to_markets: Dict[str, Set[str]] = defaultdict(set)
        self.desired_ws_tokens: Set[str] = set()
        self.ws_rx_count: int = 0
        self.ws_trade_prints: int = 0
        self.ws_connected: bool = False
        self.ws_ever_connected: bool = False
        self.ws_disconnected_since: Optional[float] = None
        self.ws_reconnect_grace_until: float = 0.0
        self._ws_pulled_for_current_outage: bool = False
        self._ws_rebalance_at_m: Optional[float] = None
        self.last_refresh_ts: float = 0.0
        self.last_minute_tick_ts: float = 0.0
        self._stop_requested: bool = False

        self.state = self._load_or_init_state()

    def _empty_lp_portfolio(self, pid: str) -> Dict[str, Any]:
        return {
            "portfolio_id": pid,
            "active_slots": {},
            "cooldown_until": {},
            "minutes_scored": 0,
            "zero_score_minutes": 0,
            "gross_reward_usd": 0.0,
            "gross_holding_usd": 0.0,
            "gross_reward_legacy_ub_usd": 0.0,
            "realized_scratch_pnl_usd": 0.0,
            "fills_1leg": 0,
            "fills_2leg_merge": 0,
            "prefill_shock_cancels": 0,
            "cliff_cancels": 0,
            "weather_blackout_cancels": 0,
            "catalyst_pull_cancels": 0,
            "ws_outage_cancels": 0,
            "quad_recenters": 0,
            "dynamic_upsizes": 0,
            "rotations": 0,
            "max_single_scratch_loss_usd": 0.0,
            "worst_daily_drawdown_usd": 0.0,
            "daily_net_by_utc_date": {},
            "daily_gross_by_utc_date": {},
            "daily_scratch_by_utc_date": {},
            "passive_recoveries": {},
            "passive_recoveries_opened": 0,
            "passive_recoveries_merged": 0,
            "passive_recoveries_maker_exited": 0,
            "passive_recoveries_taker_stopped": 0,
        }

    def _empty_r0_shadow_state(self, started_ts: Optional[float] = None) -> Dict[str, Any]:
        ts_now = float(time.time() if started_ts is None else started_ts)
        return {
            "started_ts": ts_now,
            "pending_checks": [],
            "cooldown_until": {},
            "elastic_c1_detected": 0,
            "elastic_c1_filled": 0,
            "elastic_c1_raced_missed": 0,
            "elastic_c1_pnl_usd": 0.0,
            "elastic_c1_notional_usd": 0.0,
            "bond3_detected": 0,
            "bond3_filled": 0,
            "bond3_raced_missed": 0,
            "bond3_pnl_usd": 0.0,
            "bond3_notional_usd": 0.0,
            "recent_events": [],
        }

    def _empty_s7_state(self, pid: str = S7_PORTFOLIO_ID, started_ts: Optional[float] = None) -> Dict[str, Any]:
        ts_now = float(time.time() if started_ts is None else started_ts)
        return {
            "portfolio_id": pid,
            "started_ts": ts_now,
            "active_quotes": {},
            "pending_markouts": [],
            "completed_fills": 0,
            "filled_notional_usd": 0.0,
            "total_rebates_usd": 0.0,
            "total_edge_5s_usd": 0.0,
            "total_edge_30s_usd": 0.0,
            "total_edge_120s_usd": 0.0,
            "gross_wins_30s_usd": 0.0,
            "gross_losses_30s_usd": 0.0,
            "shield_cancels": 0,
            "by_fee_type": {},
            # Realized Round-Trip Inventory Exit Validation (Domain B)
            "rt_started_ts": ts_now,
            "rt_minutes_active": 0,
            "rt_open_positions": {},
            "rt_closed_trades": 0,
            "rt_maker_exits": 0,
            "rt_merge_exits": 0,
            "rt_taker_timeout_exits": 0,
            "rt_taker_stop_exits": 0,
            "rt_realized_pnl_usd": 0.0,
            "rt_total_rebates_usd": 0.0,
            "rt_total_taker_fees_usd": 0.0,
            "rt_gross_wins_usd": 0.0,
            "rt_gross_losses_usd": 0.0,
            "rt_max_single_loss_usd": 0.0,
            "rt_by_fee_type": {},
        }

    def _load_or_init_state(self) -> Dict[str, Any]:
        now_ts = time.time()
        reb_defaults = (
            ("s7_maker_rebates", S7_PORTFOLIO_ID),
            ("q3_edge_rebate_maker", Q3_PORTFOLIO_ID),
            ("b1_rebate_pol_sports", B1_PORTFOLIO_ID),
            ("b2_obi_pol_sports", B2_PORTFOLIO_ID),
            ("b3_passive_merge_pol_sports", B3_PORTFOLIO_ID),
        )
        if self.state_path.exists():
            try:
                loaded = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and loaded.get("schema") == "dominus_shadow_rewards_arena_v2":
                    loaded.setdefault("pending_unwinds", [])
                    loaded.setdefault("s5_decay_tracker", {})
                    loaded.setdefault("ws_disconnects", 0)
                    loaded.setdefault("ws_outage_pulls", 0)
                    if not isinstance(loaded.get("r0_live_book_shadow"), dict):
                        loaded["r0_live_book_shadow"] = self._empty_r0_shadow_state(started_ts=now_ts)
                    else:
                        r0s = loaded["r0_live_book_shadow"]
                        for rk, rv in self._empty_r0_shadow_state(started_ts=now_ts).items():
                            r0s.setdefault(rk, rv)
                    base_start = safe_float(loaded.get("started_ts"), now_ts)
                    for rkey, rpid in reb_defaults:
                        if rkey not in loaded or not isinstance(loaded.get(rkey), dict):
                            loaded[rkey] = self._empty_s7_state(rpid, started_ts=now_ts)
                        else:
                            rb = loaded[rkey]
                            rb.setdefault("started_ts", base_start)
                            rb.setdefault("shield_cancels", 0)
                            rb.setdefault("rt_started_ts", now_ts)
                            rb.setdefault("rt_minutes_active", 0)
                            rb.setdefault("rt_open_positions", {})
                            rb.setdefault("rt_closed_trades", 0)
                            rb.setdefault("rt_maker_exits", 0)
                            rb.setdefault("rt_merge_exits", 0)
                            rb.setdefault("rt_taker_timeout_exits", 0)
                            rb.setdefault("rt_taker_stop_exits", 0)
                            rb.setdefault("rt_realized_pnl_usd", 0.0)
                            rb.setdefault("rt_total_rebates_usd", 0.0)
                            rb.setdefault("rt_total_taker_fees_usd", 0.0)
                            rb.setdefault("rt_gross_wins_usd", 0.0)
                            rb.setdefault("rt_gross_losses_usd", 0.0)
                            rb.setdefault("rt_max_single_loss_usd", 0.0)
                            rb.setdefault("rt_by_fee_type", {})
                    for pid in LP_PORTFOLIO_IDS:
                        p = loaded.setdefault("portfolios", {}).setdefault(pid, self._empty_lp_portfolio(pid))
                        p.setdefault("gross_holding_usd", 0.0)
                        p.setdefault("weather_blackout_cancels", 0)
                        p.setdefault("ws_outage_cancels", 0)
                        p.setdefault("quad_recenters", 0)
                        p.setdefault("dynamic_upsizes", 0)
                        p.setdefault("passive_recoveries", {})
                        p.setdefault("passive_recoveries_opened", 0)
                        p.setdefault("passive_recoveries_merged", 0)
                        p.setdefault("passive_recoveries_maker_exited", 0)
                        p.setdefault("passive_recoveries_taker_stopped", 0)
                        p.setdefault("cluster_cooldown_until", {})
                    return loaded
            except Exception as exc:
                logger.warning(f"Failed loading previous shadow state, starting fresh: {exc}")
        return {
            "schema": "dominus_shadow_rewards_arena_v2",
            "started_ts": now_ts,
            "started_utc": datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat(),
            "updated_ts": now_ts,
            "nav_usd": self.nav_usd,
            "universe_refresh_count": 0,
            "ws_disconnects": 0,
            "ws_outage_pulls": 0,
            "portfolios": {pid: self._empty_lp_portfolio(pid) for pid in LP_PORTFOLIO_IDS},
            "pending_unwinds": [],
            "s5_decay_tracker": {},
            "r0_live_book_shadow": self._empty_r0_shadow_state(started_ts=now_ts),
            **{rkey: self._empty_s7_state(rpid, started_ts=now_ts) for rkey, rpid in reb_defaults},
        }

    def save_state(self) -> None:
        self.state["updated_ts"] = time.time()
        self.state["nav_usd"] = self.nav_usd
        tmp = self.state_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, self.state_path)

    def _append_jsonl(self, path: Path, rec: Mapping[str, Any]) -> None:
        try:
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, separators=(",", ":")) + "\n")
        except Exception:
            pass

    def _utc_day(self, ts: float) -> str:
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")

    def _get_book(self, token_id: str) -> Optional[V8NormalizedBook]:
        st = self.books.get(str(token_id))
        return st.to_v8_book() if st is not None else None

    def _prune_idle_memory(self) -> None:
        """D-010 swapless RAM protection: retain only active/subscribed tokens & markets in RAM."""
        keep_toks: Set[str] = set(self.desired_ws_tokens)
        keep_mids: Set[str] = set()
        for pid in LP_PORTFOLIO_IDS:
            p_st = self.state["portfolios"][pid]
            for mid, sl in p_st["active_slots"].items():
                keep_mids.add(mid)
                keep_toks.add(sl["yes_token"])
                keep_toks.add(sl["no_token"])
            for mid, rec in (p_st.get("passive_recoveries") or {}).items():
                keep_mids.add(mid)
                keep_toks.add(rec["filled_token"])
                if rec.get("opp_token"):
                    keep_toks.add(rec["opp_token"])
        for u in self.state["pending_unwinds"]:
            keep_mids.add(u["market_id"])
            keep_toks.add(u["filled_token"])
            if u.get("opp_token"):
                keep_toks.add(u["opp_token"])
        for chk in (self.state.get("r0_live_book_shadow") or {}).get("pending_checks") or ():
            keep_mids.add(chk["market_id"])
            keep_toks.add(chk["yes_token"])
            keep_toks.add(chk["no_token"])
        for reb_key in ALL_REBATE_STATE_KEYS:
            rb_st = self.state.get(reb_key) or {}
            for mid, sq in (rb_st.get("active_quotes") or {}).items():
                keep_mids.add(mid)
                keep_toks.add(sq["yes_token"])
                if sq.get("no_token"):
                    keep_toks.add(sq["no_token"])
            for mk in (rb_st.get("pending_markouts") or ()):
                keep_mids.add(mk["market_id"])
                keep_toks.add(mk["yes_token"])
            for mid, rp in (rb_st.get("rt_open_positions") or {}).items():
                keep_mids.add(mid)
                keep_toks.add(rp["yes_token"])
                if rp.get("no_token"):
                    keep_toks.add(rp["no_token"])

        for tid in list(self.books.keys()):
            if tid not in keep_toks:
                del self.books[tid]
        for mid in list(self.metas.keys()):
            if mid not in keep_mids:
                del self.metas[mid]
        self.token_to_markets.clear()
        for mid, m in self.metas.items():
            self.token_to_markets[m["yes_token"]].add(mid)
            self.token_to_markets[m["no_token"]].add(mid)
        gc.collect()

    # ------------------------------------------------------------------
    # Universe Refresh & Virtual Portfolio Allocation / Rebalancing
    # ------------------------------------------------------------------

    def _collect_active_tokens(self) -> List[str]:
        tok_ids: List[str] = []
        for pid in LP_PORTFOLIO_IDS:
            p_st = self.state["portfolios"][pid]
            for sl in p_st["active_slots"].values():
                tok_ids.append(sl["yes_token"])
                tok_ids.append(sl["no_token"])
            for rec in (p_st.get("passive_recoveries") or {}).values():
                tok_ids.append(rec["filled_token"])
                if rec.get("opp_token"):
                    tok_ids.append(rec["opp_token"])
        for reb_key in ALL_REBATE_STATE_KEYS:
            rb_st = self.state.get(reb_key) or {}
            for sq in (rb_st.get("active_quotes") or {}).values():
                tok_ids.append(sq["yes_token"])
                if sq.get("no_token"):
                    tok_ids.append(sq["no_token"])
            for mk in (rb_st.get("pending_markouts") or ()):
                tok_ids.append(mk["yes_token"])
            for rp in (rb_st.get("rt_open_positions") or {}).values():
                tok_ids.append(rp["yes_token"])
                if rp.get("no_token"):
                    tok_ids.append(rp["no_token"])
        for u in self.state["pending_unwinds"]:
            tok_ids.append(u["filled_token"])
            if u.get("opp_token"):
                tok_ids.append(u["opp_token"])
        for chk in (self.state.get("r0_live_book_shadow") or {}).get("pending_checks") or ():
            tok_ids.append(chk["yes_token"])
            tok_ids.append(chk["no_token"])
        return tok_ids

    def _fetch_universe_snapshot_sync(
        self, extra_tokens: Sequence[str]
    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], float]:
        """Pure read-only network harvest safe to run in a background worker thread (zero `self` state mutation)."""
        fetch_start_ts = time.time()
        rw_map = self.fetcher.fetch_all_clob_rewards()
        cids_to_hydrate: Set[str] = set()
        for cid, r in rw_map.items():
            p = safe_float(r.get("daily_pool_usd"))
            ms = safe_float(r.get("rewards_min_size"))
            if (p >= 5.0 and ms <= 25.0) or (p >= 20.0 and ms <= 100.0) or (p >= 50.0 and ms <= 200.0):
                cids_to_hydrate.add(cid)

        gamma_map = self.fetcher.hydrate_gamma_markets(sorted(cids_to_hydrate), include_top_volume=True)
        new_metas: Dict[str, Dict[str, Any]] = {}
        tok_ids: List[str] = list(extra_tokens)
        for cid, gm in gamma_map.items():
            norm = normalize_gamma_market_meta(gm, rw_map.get(cid))
            if norm is None or not norm["market_id"]:
                continue
            new_metas[norm["market_id"]] = norm
            if norm["daily_pool_usd"] >= 5.0 or (norm["fees_enabled"] and norm["volume_24hr"] >= 15_000.0):
                tok_ids.append(norm["yes_token"])
                tok_ids.append(norm["no_token"])
        # Release raw Gamma/CLOB reward payloads before bulk book fetch to minimize peak RSS (D-010)
        del rw_map, gamma_map

        raw_books = self.fetcher.fetch_books_batched(tok_ids)
        return new_metas, raw_books, fetch_start_ts

    def _apply_universe_snapshot(
        self,
        new_metas: Dict[str, Dict[str, Any]],
        raw_books: Dict[str, Dict[str, Any]],
        fetch_start_ts: float,
        now_ts: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Fast main-thread apply: preserves fresher WS books (`last_update_ts > fetch_start_ts`) & prunes idle RAM."""
        now_f = float(time.time() if now_ts is None else now_ts)
        self.metas = new_metas
        self.token_to_markets.clear()
        for mid, m in new_metas.items():
            self.token_to_markets[m["yes_token"]].add(mid)
            self.token_to_markets[m["no_token"]].add(mid)

        for tid, rbk in raw_books.items():
            st = self.books.get(tid)
            if st is None:
                st = LiveBookState(tid)
                self.books[tid] = st
            elif st.last_update_ts > fetch_start_ts:
                # Never overwrite a newer live WebSocket update with an older REST snapshot from mid-scan!
                continue
            st.apply_snapshot(
                rbk.get("bids") or (),
                rbk.get("asks") or (),
                now_f,
                tick_size=safe_float(rbk.get("tick_size"), 0.01),
                min_order_size=safe_float(rbk.get("min_order_size"), 5.0),
                last_trade_price=safe_float(rbk.get("last_trade_price"), 0.0) or None,
            )

        self.last_refresh_ts = now_f
        self.state["universe_refresh_count"] = int(self.state.get("universe_refresh_count", 0)) + 1
        self.rebalance_all_portfolios(now_f)
        self._rebuild_desired_ws_tokens()
        n_hydrated, n_books = len(new_metas), len(raw_books)
        raw_books.clear()
        self._prune_idle_memory()
        return {
            "hydrated_markets": n_hydrated,
            "books_scanned": n_books,
            "ws_tokens_kept": len(self.desired_ws_tokens),
            "ram_books_kept": len(self.books),
            "elapsed_sec": round(time.time() - fetch_start_ts, 2),
        }

    def refresh_universe_sync(self, now_ts: Optional[float] = None) -> Dict[str, Any]:
        extra = self._collect_active_tokens()
        new_metas, raw_books, fetch_start_ts = self._fetch_universe_snapshot_sync(extra)
        return self._apply_universe_snapshot(new_metas, raw_books, fetch_start_ts, now_ts)

    def _apply_reconciled_books(
        self, raw_books: Dict[str, Dict[str, Any]], fetch_start_ts: float, now_ts: Optional[float] = None
    ) -> int:
        now_f = float(time.time() if now_ts is None else now_ts)
        applied = 0
        for tid, rbk in raw_books.items():
            st = self.books.get(tid)
            if st is None:
                st = LiveBookState(tid)
                self.books[tid] = st
            elif st.last_update_ts > fetch_start_ts:
                continue
            st.apply_snapshot(
                rbk.get("bids") or (),
                rbk.get("asks") or (),
                now_f,
                tick_size=safe_float(rbk.get("tick_size"), 0.01),
                min_order_size=safe_float(rbk.get("min_order_size"), 5.0),
                last_trade_price=safe_float(rbk.get("last_trade_price"), 0.0) or None,
            )
            self._check_fills_on_token(tid, now_f, trade_px=None, trade_sz=0.0, trade_side="")
            applied += 1
        return applied

    def reconcile_active_books_sync(self, now_ts: Optional[float] = None) -> int:
        toks = sorted(self.desired_ws_tokens)
        if not toks:
            return 0
        fetch_start_ts = time.time()
        raw_books = self.fetcher.fetch_books_batched(toks)
        return self._apply_reconciled_books(raw_books, fetch_start_ts, now_ts)

    def _rebuild_desired_ws_tokens(self) -> None:
        toks: Set[str] = set()
        for pid in LP_PORTFOLIO_IDS:
            p_st = self.state["portfolios"][pid]
            for sl in p_st["active_slots"].values():
                toks.add(sl["yes_token"])
                toks.add(sl["no_token"])
            for rec in (p_st.get("passive_recoveries") or {}).values():
                toks.add(rec["filled_token"])
                if rec.get("opp_token"):
                    toks.add(rec["opp_token"])
        for reb_key in ALL_REBATE_STATE_KEYS:
            rb_st = self.state.get(reb_key) or {}
            for sq in (rb_st.get("active_quotes") or {}).values():
                toks.add(sq["yes_token"])
                if sq.get("no_token"):
                    toks.add(sq["no_token"])
            for mk in (rb_st.get("pending_markouts") or ()):
                toks.add(mk["yes_token"])
            for rp in (rb_st.get("rt_open_positions") or {}).values():
                toks.add(rp["yes_token"])
                if rp.get("no_token"):
                    toks.add(rp["no_token"])
        for u in self.state["pending_unwinds"]:
            toks.add(u["filled_token"])
            if u.get("opp_token"):
                toks.add(u["opp_token"])
        for chk in (self.state.get("r0_live_book_shadow") or {}).get("pending_checks") or ():
            toks.add(chk["yes_token"])
            toks.add(chk["no_token"])
        self.desired_ws_tokens = toks

    def _compute_prod_top360_mids(self) -> Set[str]:
        lim = compute_equity_adaptive_lp2a_limits(self.nav_usd, {})
        eff_q = lim["eff_max_qmin"]
        ranked = sorted(
            [m for m in self.metas.values() if m["daily_pool_usd"] >= 20.0 and 0.0 < m["rewards_min_size"] <= eff_q],
            key=lambda m: -((1.5 if m["rewards_min_size"] <= 25.0 else 1.0) * (m["daily_pool_usd"] / max(20.0, m["rewards_min_size"]))),
        )
        return {m["market_id"] for m in ranked[:360]}

    def rebalance_all_portfolios(self, now_ts: float) -> None:
        lim = compute_equity_adaptive_lp2a_limits(self.nav_usd, {})
        base_slots = int(lim["max_slots"])
        slot_usd = float(lim["max_slot_usd"])
        scr_usd = float(lim["max_scratch_usd"])
        top360_mids = self._compute_prod_top360_mids()

        cand_base: List[Dict[str, Any]] = []
        cand_s3_s2b: List[Dict[str, Any]] = []
        cand_s4_dead: List[Dict[str, Any]] = []
        cand_s1_cheap: List[Dict[str, Any]] = []
        cand_s5_fresh: List[Dict[str, Any]] = []
        cand_s4b_asym: List[Dict[str, Any]] = []
        cand_s2a_tail: List[Dict[str, Any]] = []
        cand_s6_lp2b: List[Dict[str, Any]] = []
        cand_s8_hold: List[Dict[str, Any]] = []
        cand_s9_wx: List[Dict[str, Any]] = []
        cand_q1_mkr_locked: List[Dict[str, Any]] = []
        cand_q4_fortress_plus: List[Dict[str, Any]] = []
        cand_a1_clean: List[Dict[str, Any]] = []
        cand_a2_ultra_dead: List[Dict[str, Any]] = []
        cand_a4_wide_micro: List[Dict[str, Any]] = []
        cand_a5_clean_s4b: List[Dict[str, Any]] = []
        cand_a6_offpeak_l1: List[Dict[str, Any]] = []
        cand_a7_zero_bleed: List[Dict[str, Any]] = []
        cand_a8_wide_5c: List[Dict[str, Any]] = []
        cand_25_dual_duty: List[Dict[str, Any]] = []
        offpeak_active = is_offpeak_or_weekend_utc(now_ts)

        for mid, meta in self.metas.items():
            if meta["daily_pool_usd"] < 5.0:
                continue
            st_y = self.books.get(meta["yes_token"])
            st_n = self.books.get(meta["no_token"])
            if st_y is None or st_n is None:
                continue
            yb, nb = st_y.to_v8_book(), st_n.to_v8_book()
            ltp_y = st_y.last_trade_price
            is_jump = is_fortress_plus_jump_market(meta.get("question", ""), meta.get("slug", ""), meta.get("description", ""))
            is_dom_a_jump = is_domain_a_jump_market(meta.get("question", ""), meta.get("slug", ""), meta.get("description", ""))

            if mid in top360_mids:
                c0 = build_lp_candidate_dual_buy(
                    meta, yb, nb, ltp_y, now_ts, tag="BASE_V125", behind_l1=1,
                    min_mid=0.20, max_mid=0.80, min_pool=20.0, use_adj_mid=False, use_tightened_ub=False,
                )
                if c0:
                    cand_base.append(c0)

            c1 = build_lp_candidate_dual_buy(
                meta, yb, nb, ltp_y, now_ts, tag="S3_S2B", behind_l1=1,
                min_mid=0.105, max_mid=0.895, min_pool=5.0, use_adj_mid=True, use_tightened_ub=True,
            )
            if c1:
                cand_s3_s2b.append(c1)
                if not is_jump and meta["daily_pool_usd"] >= 10.0:
                    cand_q4_fortress_plus.append(dict(c1, tag="Q4_S3_CLEAN"))
                if not is_dom_a_jump and 0.20 <= safe_float(c1.get("midpoint")) <= 0.80:
                    cand_a1_clean.append(dict(c1, tag="A1_Q2_CLEAN"))
                if (
                    not is_dom_a_jump
                    and 0.15 <= safe_float(c1.get("midpoint")) <= 0.85
                    and (safe_float(c1.get("rewards_max_spread_cents")) >= 4.5 or safe_float(c1.get("rewards_min_size")) <= 15.0)
                ):
                    cand_a4_wide_micro.append(dict(c1, tag="A4_WIDE_MICRO"))

            c2 = build_lp_candidate_dual_buy(
                meta, yb, nb, ltp_y, now_ts, tag="S4_DEAD_1C_L1", behind_l1=0, allow_99_dead=True,
                min_mid=0.15, max_mid=0.85, min_pool=5.0, use_adj_mid=True, use_tightened_ub=True,
            )
            if c2:
                cand_s4_dead.append(c2)

            if not is_dom_a_jump:
                c_a2 = build_lp_candidate_dual_buy(
                    meta, yb, nb, ltp_y, now_ts, tag="A2_ULTRA_DEAD_L1", behind_l1=0, allow_99_dead=True,
                    dead_min_armor=5.0, dead_max_vol24=300.0, dead_max_spread=0.0205, dead_min_l1_ahead=100.0,
                    min_mid=0.20, max_mid=0.80, min_pool=5.0, min_wall_3c=500.0,
                    use_adj_mid=True, use_tightened_ub=True,
                )
                if c_a2:
                    cand_a2_ultra_dead.append(c_a2)
                if offpeak_active:
                    c_a6 = build_lp_candidate_dual_buy(
                        meta, yb, nb, ltp_y, now_ts, tag="A6_OFFPEAK_L1", behind_l1=0, allow_99_dead=True,
                        dead_min_armor=3.0, dead_max_vol24=1000.0, dead_max_spread=0.0305, dead_min_l1_ahead=100.0,
                        min_mid=0.15, max_mid=0.85, min_pool=5.0, min_wall_3c=400.0,
                        use_adj_mid=True, use_tightened_ub=True,
                    )
                    if c_a6:
                        cand_a6_offpeak_l1.append(c_a6)
                c_a7 = build_lp_candidate_zero_bleed_shield(meta, yb, nb, ltp_y, now_ts)
                if c_a7:
                    cand_a7_zero_bleed.append(c_a7)
                c_a8 = build_lp_candidate_wide_5c_catalyst_puller(meta, yb, nb, ltp_y, now_ts)
                if c_a8:
                    cand_a8_wide_5c.append(c_a8)

            c3 = build_lp_candidate_cheap_single_sided(
                meta, yb, nb, ltp_y, now_ts, tag="S1_CHEAP_1SIDED", behind_l1=1, max_shares_cap=55,
            )
            if c3:
                cand_s1_cheap.append(c3)
                if not is_jump and safe_float(c3.get("min_wall_3c")) >= 400.0:
                    cand_q4_fortress_plus.append(dict(c3, tag="Q4_S1_CLEAN"))

            if meta["created_ts"] is not None and (now_ts - float(meta["created_ts"])) < 48.0 * 3600.0:
                c4 = build_lp_candidate_dual_buy(
                    meta, yb, nb, ltp_y, now_ts, tag="S5_FRESH_CALM", behind_l1=1,
                    min_mid=0.20, max_mid=0.80, min_pool=15.0, min_wall_3c=200.0,
                    use_adj_mid=True, use_tightened_ub=True, allow_fresh_calm=True, fresh_decay_24h=0.50,
                )
                if c4:
                    cand_s5_fresh.append(c4)

            c5 = build_lp_candidate_asymmetric_q(meta, yb, nb, ltp_y, now_ts)
            if c5:
                cand_s4b_asym.append(c5)
                if not is_jump:
                    cand_q4_fortress_plus.append(dict(c5, tag="Q4_S4B_CLEAN"))
                if not is_dom_a_jump:
                    cand_a5_clean_s4b.append(dict(c5, tag="A5_CLEAN_S4B"))

            c6 = build_lp_candidate_extreme_tail(meta, yb, nb, ltp_y, now_ts)
            if c6:
                cand_s2a_tail.append(c6)
                if not is_jump:
                    cand_q4_fortress_plus.append(dict(c6, tag="Q4_S2A_CLEAN"))

            c7 = build_lp_candidate_proactive_lp2b(meta, yb, nb, ltp_y, now_ts)
            if c7:
                cand_s6_lp2b.append(c7)
                if not is_dom_a_jump:
                    cand_25_dual_duty.append(dict(c7, tag="25_LP2B_PROACTIVE"))

            c_q1 = build_lp_candidate_mkr_reward_locked(meta, yb, nb, ltp_y, now_ts)
            if c_q1:
                cand_q1_mkr_locked.append(c_q1)
                if not is_dom_a_jump and (safe_float(c_q1.get("midpoint")) >= 0.96 or safe_float(c_q1.get("midpoint")) <= 0.04):
                    cand_25_dual_duty.append(dict(c_q1, tag="25_LP2B_TAIL96"))

            if meta.get("holding_rewards_enabled"):
                c8 = build_lp_candidate_dual_buy(
                    meta, yb, nb, ltp_y, now_ts, tag="S8_HOLD_TRIPLE", behind_l1=1,
                    min_mid=0.15, max_mid=0.85, min_pool=5.0, use_adj_mid=True, use_tightened_ub=True,
                    require_holding_rewards=True,
                )
                if c8:
                    cand_s8_hold.append(c8)
                    if not is_dom_a_jump:
                        cand_25_dual_duty.append(dict(c8, tag="25_HOLD_TRIPLE"))

            if is_weather_market(meta["question"]):
                c9 = build_lp_candidate_dual_buy(
                    meta, yb, nb, ltp_y, now_ts, tag="S9_WX_WINDOW", behind_l1=1,
                    min_mid=0.15, max_mid=0.85, min_pool=5.0, min_wall_3c=50.0,
                    use_adj_mid=True, use_tightened_ub=True, weather_only=True,
                )
                if c9:
                    cand_s9_wx.append(c9)

        portfolio_specs: List[Tuple[str, List[Dict[str, Any]], int, float]] = [
            ("0_CONTROL_V125", cand_base, base_slots, slot_usd),
            ("1_S3_S2B_PURE_MATH", cand_s3_s2b, base_slots, slot_usd),
            ("2_S4_DEAD_1C_L1", cand_base + cand_s4_dead, base_slots, slot_usd),
            ("3_S1_CHEAP_1SIDED", cand_s1_cheap, max(base_slots, 16), slot_usd),
            ("4_S5_FRESH_CALM", cand_base + cand_s5_fresh, base_slots, slot_usd),
            ("5_S4B_ASYMMETRIC_Q", cand_base + cand_s4b_asym, base_slots, slot_usd),
            ("6_S2A_EXTREME_TAIL", cand_s2a_tail, base_slots, slot_usd),
            ("7_S6_PROACTIVE_LP2B", cand_s6_lp2b, 5, 40.0),
            ("8_S8_HOLDING_TRIPLE", cand_s8_hold, base_slots, slot_usd),
            ("9_S9_WEATHER_WINDOW", cand_s9_wx, 8, 22.0),
            (
                "10_FULL_STACK_KKT",
                cand_s3_s2b + cand_s4_dead + cand_s1_cheap + cand_s5_fresh + cand_s4b_asym + cand_s2a_tail + cand_s8_hold,
                max(base_slots, 16),
                slot_usd,
            ),
            ("12_Q1_MKR_REWARD_LOCKED", cand_q1_mkr_locked, 4, 45.0),
            ("13_Q2_BEHIND_L1_RECENTER", cand_s3_s2b, base_slots, slot_usd),
            ("14_Q4_FORTRESS_PLUS", cand_q4_fortress_plus, max(base_slots, 16), slot_usd),
            ("16_A1_Q2_FORTRESS_CLEAN", cand_a1_clean, base_slots, slot_usd),
            ("17_A2_Q2_ULTRA_DEAD_L1", cand_a1_clean + cand_a2_ultra_dead, base_slots, slot_usd),
            ("20_A3_PASSIVE_MERGE_RECOVERY", cand_a1_clean + cand_a2_ultra_dead, base_slots, slot_usd),
            ("21_A4_WIDE_SPREAD_MICRO_POOLS", cand_a4_wide_micro or cand_a1_clean, max(base_slots, 12), slot_usd),
            ("22_A5_CLEAN_S4B_ASYMMETRIC", cand_a1_clean + cand_a2_ultra_dead + cand_a5_clean_s4b, base_slots, slot_usd),
            ("23_A6_OFFPEAK_WEEKEND_L1", cand_a1_clean + cand_a6_offpeak_l1, base_slots, slot_usd),
            ("25_DUAL_DUTY_LP2B_TAIL", cand_25_dual_duty, 6, 40.0),
            (
                "26_COMBINED_LP_STACK",
                cand_a1_clean + cand_a2_ultra_dead + cand_a4_wide_micro + cand_a5_clean_s4b + cand_a6_offpeak_l1 + cand_25_dual_duty,
                max(base_slots, 12),
                slot_usd,
            ),
            ("27_A7_ZERO_BLEED_SHIELD", cand_a7_zero_bleed, base_slots, slot_usd),
            ("28_A8_WIDE_5C_CATALYST_PULLER", cand_a8_wide_5c, base_slots, slot_usd),
        ]

        for pid, raw_cands, m_slots, eff_slot_u in portfolio_specs:
            p_st = self.state["portfolios"][pid]
            cd_map = p_st["cooldown_until"]
            for mk in list(cd_map.keys()):
                if safe_float(cd_map[mk]) <= now_ts:
                    del cd_map[mk]
            cl_cd_map = p_st.setdefault("cluster_cooldown_until", {})
            for ck in list(cl_cd_map.keys()):
                if safe_float(cl_cd_map[ck]) <= now_ts:
                    del cl_cd_map[ck]
            elig = [
                c for c in raw_cands
                if c["market_id"] not in cd_map
                and (not c.get("cluster_key") or str(c.get("cluster_key")) not in cl_cd_map)
            ]
            target_alloc = solve_shadow_kkt(
                elig, nav_usd=self.nav_usd, max_slots=m_slots, max_slot_usd=eff_slot_u, max_scratch_usd=scr_usd
            )
            self._apply_portfolio_rebalance(
                p_st, target_alloc, now_ts, max_slots_limit=m_slots,
                allow_dynamic_upsize=(pid in RECENTER_PORTFOLIO_IDS),
            )

        # Track S5 fresh-pool K_eff crowding decay ranked by uncrowded yield proxy
        s5_tr = self.state["s5_decay_tracker"]
        s5_ranked = sorted(
            cand_s5_fresh,
            key=lambda c: -(safe_float(c["daily_pool_usd"]) / max(1.0, safe_float(c["k_eff"]) + 25.0)),
        )
        for c in s5_ranked[:25]:
            mid = c["market_id"]
            ent = s5_tr.get(mid)
            if ent is None:
                s5_tr[mid] = {
                    "market_id": mid, "question": c["question"][:60], "daily_pool_usd": c["daily_pool_usd"],
                    "first_ts": now_ts, "first_age_h": c["age_hours"], "first_k_eff": c["k_eff"],
                    "latest_ts": now_ts, "latest_age_h": c["age_hours"], "latest_k_eff": c["k_eff"], "samples": 1,
                }
            else:
                ent["latest_ts"] = now_ts
                ent["latest_age_h"] = c["age_hours"]
                ent["latest_k_eff"] = c["k_eff"]
                ent["samples"] = int(ent.get("samples", 0)) + 1

        self._rebalance_s7_quotes(now_ts)
        self._rebalance_q3_quotes(now_ts)
        self._rebalance_b1_quotes(now_ts)
        self._rebalance_b2_quotes(now_ts)
        self._rebalance_b3_quotes(now_ts)
        self.scan_r0_live_book_opportunities(now_ts)

    def _open_virtual_slot(self, cand: Mapping[str, Any], now_ts: float) -> Dict[str, Any]:
        yb = self._get_book(cand["yes_token"])
        nb = self._get_book(cand["no_token"])
        by_px = safe_float(cand.get("bid_yes_px"))
        bn_px = safe_float(cand.get("bid_no_px"))
        ay_px = safe_float(cand.get("ask_yes_px"))
        an_px = safe_float(cand.get("ask_no_px"))
        q = int(cand["target_shares"])
        q_y = int(cand.get("target_shares_yes", q))
        q_n = int(cand.get("target_shares_no", q))
        mode = str(cand["mode"])
        return {
            "market_id": cand["market_id"],
            "condition_id": cand["condition_id"],
            "event_id": cand["event_id"],
            "question": cand["question"][:70],
            "yes_token": cand["yes_token"],
            "no_token": cand["no_token"],
            "mode": mode,
            "tag": cand["tag"],
            "single_side": str(cand.get("single_side") or ""),
            "winner_side": str(cand.get("winner_side") or ""),
            "basis_px": safe_float(cand.get("basis_px")),
            "shares": q,
            "shares_yes": q_y,
            "shares_no": q_n,
            "allocated_usd": cand["allocated_usd"],
            "bid_yes_px": by_px,
            "bid_no_px": bn_px,
            "ask_yes_px": ay_px,
            "ask_no_px": an_px,
            "yes_queue_ahead": (
                compute_size_at_price(yb.asks, ay_px) if (yb and mode == "SPLIT_SELL_HOLD" and ay_px > 0)
                else (compute_size_at_price(yb.bids, by_px) if (yb and by_px > 0) else 0.0)
            ),
            "no_queue_ahead": (
                compute_size_at_price(nb.asks, an_px) if (nb and mode == "SPLIT_SELL_HOLD" and an_px > 0)
                else (compute_size_at_price(nb.bids, bn_px) if (nb and bn_px > 0) else 0.0)
            ),
            "lp2b_ask_queue_ahead": (
                compute_size_at_price((yb if cand.get("winner_side") == "YES" else nb).asks, ay_px if cand.get("winner_side") == "YES" else an_px)
                if (mode == "LP_2B_TAIL" and (yb if cand.get("winner_side") == "YES" else nb) is not None)
                else 0.0
            ),
            "yes_filled": False,
            "no_filled": False,
            "holding_rewards_enabled": bool(cand.get("holding_rewards_enabled")),
            "entry_ts": now_ts,
            "entry_midpoint": cand["midpoint"],
            "entry_wall_3c": cand["min_wall_3c"],
            "entry_ahead_shares": safe_float(cand.get("entry_ahead_shares")),
            "cluster_key": str(cand.get("cluster_key") or ""),
            "mid_1h_hist": [[round(now_ts, 3), round(safe_float(cand["midpoint"]), 6)]],
            "daily_pool_usd": cand["daily_pool_usd"],
            "rewards_min_size": cand["rewards_min_size"],
            "rewards_max_spread_cents": cand["rewards_max_spread_cents"],
            "est_net_usd_day": cand["est_net_usd_day"],
            "behind_l1": int(cand.get("behind_l1", 1)),
            "last_recenter_ts": now_ts,
            "minutes_held": 0,
            "accrued_gross_usd": 0.0,
            "accrued_holding_usd": 0.0,
        }

    def _apply_portfolio_rebalance(
        self,
        p_st: Dict[str, Any],
        target_alloc: Sequence[Dict[str, Any]],
        now_ts: float,
        *,
        max_slots_limit: int = 8,
        allow_dynamic_upsize: bool = False,
    ) -> None:
        active = p_st["active_slots"]
        by_target = {c["market_id"]: c for c in target_alloc}
        tot_cap = self.nav_usd * 0.75
        used_usd = sum(safe_float(s.get("allocated_usd")) for s in active.values())
        for mid in list(active.keys()):
            sl = active[mid]
            if mid not in self.metas or self.metas[mid]["daily_pool_usd"] <= 0.0:
                used_usd -= safe_float(sl.get("allocated_usd"))
                del active[mid]
                continue
            if mid in by_target:
                tgt = by_target[mid]
                sl["daily_pool_usd"] = tgt["daily_pool_usd"]
                sl["est_net_usd_day"] = tgt["est_net_usd_day"]
                # Fixed `v8_lp_2a_enable_dynamic_upsize`: scale shares up when K_eff thins or idle cash frees up!
                if allow_dynamic_upsize and sl.get("mode") == tgt.get("mode"):
                    cur_q = int(sl.get("shares", 0))
                    tgt_q = int(tgt.get("target_shares", cur_q))
                    delta_usd = safe_float(tgt.get("allocated_usd")) - safe_float(sl.get("allocated_usd"))
                    if tgt_q >= cur_q + max(5, int(cur_q * 0.20)) and delta_usd > 0.0 and (used_usd + delta_usd) <= tot_cap + 1.0:
                        sl["shares"] = tgt_q
                        sl["shares_yes"] = int(tgt.get("target_shares_yes", tgt_q))
                        sl["shares_no"] = int(tgt.get("target_shares_no", tgt_q))
                        sl["allocated_usd"] = round(safe_float(tgt["allocated_usd"]), 4)
                        used_usd += delta_usd
                        p_st["dynamic_upsizes"] = int(p_st.get("dynamic_upsizes", 0)) + 1
                continue
            hold_sec = now_ts - safe_float(sl.get("entry_ts"), now_ts)
            if hold_sec >= 1800.0:
                unheld = [c for c in target_alloc if c["market_id"] not in active]
                if unheld and unheld[0]["est_net_usd_day"] >= max(
                    safe_float(sl.get("est_net_usd_day")) * 1.50,
                    safe_float(sl.get("est_net_usd_day")) + 0.35,
                ):
                    used_usd -= safe_float(sl.get("allocated_usd"))
                    del active[mid]
                    p_st["rotations"] = int(p_st.get("rotations", 0)) + 1

        used_usd = sum(safe_float(s.get("allocated_usd")) for s in active.values())
        max_slots = max(len(target_alloc), max_slots_limit)
        for c in target_alloc:
            if len(active) >= max_slots:
                break
            mid = c["market_id"]
            if mid in active:
                continue
            if used_usd + safe_float(c["allocated_usd"]) > tot_cap + 1.0:
                continue
            active[mid] = self._open_virtual_slot(c, now_ts)
            used_usd += safe_float(c["allocated_usd"])

    def _rebalance_s7_quotes(self, now_ts: float) -> None:
        s7 = self.state["s7_maker_rebates"]
        chosen = select_s7_maker_rebate_markets(self.metas, self.books, now_ts, max_markets=12)
        if not chosen:
            return
        chosen_ids = {m["market_id"] for m in chosen}
        active = s7["active_quotes"]
        for mid in list(active.keys()):
            if mid not in chosen_ids:
                del active[mid]
        for m in chosen:
            mid = m["market_id"]
            yb = self._get_book(m["yes_token"])
            if yb is None or yb.best_bid is None or yb.best_ask is None or yb.best_bid >= yb.best_ask:
                continue
            cur = active.get(mid)
            if cur is None or (now_ts - safe_float(cur.get("quoted_ts"))) >= 30.0 or (
                abs(safe_float(cur.get("bid_px")) - yb.best_bid) > 1e-6
                and abs(safe_float(cur.get("ask_px")) - yb.best_ask) > 1e-6
            ):
                active[mid] = {
                    "market_id": mid,
                    "fee_type": m["fee_type"],
                    "question": m["question"][:60],
                    "yes_token": m["yes_token"],
                    "no_token": m["no_token"],
                    "fee_rate": m["fee_rate"],
                    "fee_exponent": m["fee_exponent"],
                    "rebate_rate": m["rebate_rate"],
                    "shares": 20,
                    "bid_px": round(float(yb.best_bid), 4),
                    "ask_px": round(float(yb.best_ask), 4),
                    "bid_queue_ahead": compute_size_at_price(yb.bids, float(yb.best_bid)),
                    "ask_queue_ahead": compute_size_at_price(yb.asks, float(yb.best_ask)),
                    "quoted_ts": now_ts,
                    "quoted_mid": round(float(yb.midpoint or 0.5), 4),
                }

    def _rebalance_q3_quotes(self, now_ts: float) -> None:
        """Maintains one-sided OBI-gated edge-first maker quotes for `15_Q3_EDGE_REBATE_MAKER`."""
        q3 = self.state["q3_edge_rebate_maker"]
        chosen = select_q3_edge_rebate_markets(self.metas, self.books, now_ts, max_markets=12)
        active = q3["active_quotes"]
        if not chosen:
            active.clear()
            return
        chosen_ids = {m["market_id"] for m in chosen}
        for mid in list(active.keys()):
            if mid not in chosen_ids:
                del active[mid]
        for m in chosen:
            mid = m["market_id"]
            yb = self._get_book(m["yes_token"])
            if yb is None or yb.best_bid is None or yb.best_ask is None or yb.best_bid >= yb.best_ask:
                continue
            q_side = str(m["quote_side"])
            cur = active.get(mid)
            if (
                cur is None
                or cur.get("quote_side") != q_side
                or (now_ts - safe_float(cur.get("quoted_ts"))) >= 30.0
            ):
                active[mid] = {
                    "market_id": mid,
                    "fee_type": m["fee_type"],
                    "question": m["question"][:60],
                    "yes_token": m["yes_token"],
                    "no_token": m["no_token"],
                    "fee_rate": m["fee_rate"],
                    "fee_exponent": m["fee_exponent"],
                    "rebate_rate": m["rebate_rate"],
                    "quote_side": q_side,
                    "entry_obi": safe_float(m.get("obi")),
                    "entry_cushion_shares": safe_float(m.get("cushion_3c")),
                    "shares": 20,
                    "bid_px": round(float(yb.best_bid), 4) if q_side == "BUY" else 0.0,
                    "ask_px": round(float(yb.best_ask), 4) if q_side == "SELL" else 0.0,
                    "bid_queue_ahead": compute_size_at_price(yb.bids, float(yb.best_bid)) if q_side == "BUY" else 0.0,
                    "ask_queue_ahead": compute_size_at_price(yb.asks, float(yb.best_ask)) if q_side == "SELL" else 0.0,
                    "quoted_ts": now_ts,
                    "quoted_mid": round(float(yb.midpoint or 0.5), 4),
                }

    def _rebalance_b1_quotes(self, now_ts: float) -> None:
        """Domain B (`18_B1_REBATE_POL_SPORTS_L1`): Shielded two-sided L1 on Politics + Pre-Game Sports ONLY."""
        b1 = self.state["b1_rebate_pol_sports"]
        active = b1["active_quotes"]
        if DOMAIN_B_RETIRED:
            active.clear()
            b1["retired"] = True
            return
        chosen = select_b1_pol_sports_rebate_markets(self.metas, self.books, now_ts, max_markets=12)
        rt_open = b1.get("rt_open_positions") or {}
        open_collat = sum(safe_float(p.get("collateral_usd")) for p in rt_open.values())
        if not chosen or open_collat >= self.domain_b_budget_usd - 5.0:
            active.clear()
            return
        chosen_ids = {m["market_id"] for m in chosen if m["market_id"] not in rt_open}
        for mid in list(active.keys()):
            if mid not in chosen_ids:
                del active[mid]
        for m in chosen:
            mid = m["market_id"]
            if mid in rt_open:
                continue
            yb = self._get_book(m["yes_token"])
            if yb is None or yb.best_bid is None or yb.best_ask is None or yb.best_bid >= yb.best_ask:
                continue
            cur = active.get(mid)
            if cur is None or (now_ts - safe_float(cur.get("quoted_ts"))) >= 30.0 or (
                abs(safe_float(cur.get("bid_px")) - yb.best_bid) > 1e-6
                and abs(safe_float(cur.get("ask_px")) - yb.best_ask) > 1e-6
            ):
                active[mid] = {
                    "market_id": mid,
                    "fee_type": m["fee_type"],
                    "question": m["question"][:60],
                    "yes_token": m["yes_token"],
                    "no_token": m["no_token"],
                    "fee_rate": m["fee_rate"],
                    "fee_exponent": m["fee_exponent"],
                    "rebate_rate": m["rebate_rate"],
                    "game_start_ts": m.get("game_start_ts"),
                    "entry_bid_cush": safe_float(m.get("bid_cush_3c")),
                    "entry_ask_cush": safe_float(m.get("ask_cush_3c")),
                    "shares": 20,
                    "bid_px": round(float(yb.best_bid), 4),
                    "ask_px": round(float(yb.best_ask), 4),
                    "bid_queue_ahead": compute_size_at_price(yb.bids, float(yb.best_bid)),
                    "ask_queue_ahead": compute_size_at_price(yb.asks, float(yb.best_ask)),
                    "quoted_ts": now_ts,
                    "quoted_mid": round(float(yb.midpoint or 0.5), 4),
                }

    def _rebalance_b2_quotes(self, now_ts: float) -> None:
        """Domain B (`19_B2_OBI_POL_SPORTS`): One-sided OBI-gated L1 on Politics + Pre-Game Sports ONLY."""
        b2 = self.state["b2_obi_pol_sports"]
        active = b2["active_quotes"]
        if DOMAIN_B_RETIRED:
            active.clear()
            b2["retired"] = True
            return
        chosen = select_b2_obi_pol_sports_markets(self.metas, self.books, now_ts, max_markets=12)
        rt_open = b2.get("rt_open_positions") or {}
        open_collat = sum(safe_float(p.get("collateral_usd")) for p in rt_open.values())
        if not chosen or open_collat >= self.domain_b_budget_usd - 5.0:
            active.clear()
            return
        chosen_ids = {m["market_id"] for m in chosen if m["market_id"] not in rt_open}
        for mid in list(active.keys()):
            if mid not in chosen_ids:
                del active[mid]
        for m in chosen:
            mid = m["market_id"]
            if mid in rt_open:
                continue
            yb = self._get_book(m["yes_token"])
            if yb is None or yb.best_bid is None or yb.best_ask is None or yb.best_bid >= yb.best_ask:
                continue
            q_side = str(m["quote_side"])
            cur = active.get(mid)
            if (
                cur is None
                or cur.get("quote_side") != q_side
                or (now_ts - safe_float(cur.get("quoted_ts"))) >= 30.0
            ):
                active[mid] = {
                    "market_id": mid,
                    "fee_type": m["fee_type"],
                    "question": m["question"][:60],
                    "yes_token": m["yes_token"],
                    "no_token": m["no_token"],
                    "fee_rate": m["fee_rate"],
                    "fee_exponent": m["fee_exponent"],
                    "rebate_rate": m["rebate_rate"],
                    "game_start_ts": m.get("game_start_ts"),
                    "quote_side": q_side,
                    "entry_obi": safe_float(m.get("obi")),
                    "entry_cushion_shares": safe_float(m.get("cushion_3c")),
                    "shares": 20,
                    "bid_px": round(float(yb.best_bid), 4) if q_side == "BUY" else 0.0,
                    "ask_px": round(float(yb.best_ask), 4) if q_side == "SELL" else 0.0,
                    "bid_queue_ahead": compute_size_at_price(yb.bids, float(yb.best_bid)) if q_side == "BUY" else 0.0,
                    "ask_queue_ahead": compute_size_at_price(yb.asks, float(yb.best_ask)) if q_side == "SELL" else 0.0,
                    "quoted_ts": now_ts,
                    "quoted_mid": round(float(yb.midpoint or 0.5), 4),
                }

    def _rebalance_b3_quotes(self, now_ts: float) -> None:
        """Domain B (`24_B3_NO_TAKER_DUMP_POLITICS`): Shielded L1 Politics + Pre-Game Sports with 2h passive/MERGE exit."""
        b3 = self.state["b3_passive_merge_pol_sports"]
        active = b3["active_quotes"]
        if DOMAIN_B_RETIRED:
            active.clear()
            b3["retired"] = True
            return
        # Match prod `domain_b_rebate_maker_live.py` liquidity, 250sh 3c cushion, <=2.05c spread, and slot realism!
        chosen = select_b1_pol_sports_rebate_markets(
            self.metas,
            self.books,
            now_ts,
            max_markets=4,
            min_liq_usd=2_500.0,
            min_cushion_3c_shares=250.0,
            max_spread=0.0205,
        )
        rt_open = b3.get("rt_open_positions") or {}
        open_collat = sum(safe_float(p.get("collateral_usd")) for p in rt_open.values())
        if not chosen or open_collat >= self.domain_b_budget_usd - 5.0:
            active.clear()
            return
        chosen_ids = {m["market_id"] for m in chosen if m["market_id"] not in rt_open}
        for mid in list(active.keys()):
            if mid not in chosen_ids:
                del active[mid]
        for m in chosen:
            mid = m["market_id"]
            if mid in rt_open:
                continue
            yb = self._get_book(m["yes_token"])
            if yb is None or yb.best_bid is None or yb.best_ask is None or yb.best_bid >= yb.best_ask:
                continue
            cur = active.get(mid)
            if cur is None or (now_ts - safe_float(cur.get("quoted_ts"))) >= 30.0 or (
                abs(safe_float(cur.get("bid_px")) - yb.best_bid) > 1e-6
                and abs(safe_float(cur.get("ask_px")) - yb.best_ask) > 1e-6
            ):
                active[mid] = {
                    "market_id": mid,
                    "fee_type": m["fee_type"],
                    "question": m["question"][:60],
                    "yes_token": m["yes_token"],
                    "no_token": m["no_token"],
                    "fee_rate": m["fee_rate"],
                    "fee_exponent": m["fee_exponent"],
                    "rebate_rate": m["rebate_rate"],
                    "game_start_ts": m.get("game_start_ts"),
                    "entry_bid_cush": safe_float(m.get("bid_cush_3c")),
                    "entry_ask_cush": safe_float(m.get("ask_cush_3c")),
                    "shares": 20,
                    "bid_px": round(float(yb.best_bid), 4),
                    "ask_px": round(float(yb.best_ask), 4),
                    "bid_queue_ahead": compute_size_at_price(yb.bids, float(yb.best_bid)),
                    "ask_queue_ahead": compute_size_at_price(yb.asks, float(yb.best_ask)),
                    "quoted_ts": now_ts,
                    "quoted_mid": round(float(yb.midpoint or 0.5), 4),
                }

    def scan_r0_live_book_opportunities(
        self, now_ts: float, *, market_ids: Optional[Sequence[str]] = None
    ) -> int:
        """
        Live-Book `500ms`-Verified `R0` Shadow Scanner (Zero extra HTTP calls):
          1. `ELASTIC_C1`: Binary complete-set (`yes_ask + no_ask + fees <= 0.9980`, `>= 5` net shares, `<= 35%` NAV).
          2. `BOND3_DEAD_SPLIT`: Non-disputed UMA-proposed or `>= 0.985` clinched binary where losing-side live bid
             `>= $0.008` (`>= 5` shares, `<= 15%` NAV) -> split `$1` and sell dead bid, winning share settles at `$1`.
        Schedules a `500ms` delayed confirmation on the live book so raced/phantom quotes are rejected honestly.
        """
        r0s = self.state.setdefault("r0_live_book_shadow", self._empty_r0_shadow_state(started_ts=now_ts))
        cd_map = r0s.setdefault("cooldown_until", {})
        for mk in list(cd_map.keys()):
            if safe_float(cd_map[mk]) <= now_ts:
                del cd_map[mk]
        pend_list = r0s.setdefault("pending_checks", [])
        pend_keys = {(str(c.get("kind")), str(c.get("market_id"))) for c in pend_list}
        mids_iter = list(market_ids) if market_ids is not None else list(self.metas.keys())
        max_c1_sh = max(5, int(math.floor(self.nav_usd * 0.35)))
        max_b3_sh = max(5, int(math.floor(self.nav_usd * 0.15)))
        queued = 0

        for mid in mids_iter:
            meta = self.metas.get(mid)
            if not meta or str(meta.get("uma_status") or "").lower() == "disputed":
                continue
            yb = self._get_book(meta["yes_token"])
            nb = self._get_book(meta["no_token"])
            if yb is None or nb is None:
                continue
            fspec = _fee_spec_from_meta(meta)

            # 1. Elastic C1 Complete-Set (`yes_ask + no_ask + fees <= 0.9980`, >= 20 bps net)
            c1_cd_key = f"C1:{mid}"
            if (
                yb.best_ask is not None
                and nb.best_ask is not None
                and (float(yb.best_ask) + float(nb.best_ask)) <= 0.9980 + 1e-9
                and c1_cd_key not in cd_map
                and ("ELASTIC_C1", mid) not in pend_keys
            ):
                l1_max = int(math.floor(min(yb.asks[0][1], nb.asks[0][1], float(max_c1_sh))))
                best_q, best_cost, best_pnl = 0, 0.0, 0.0
                for q_try in sorted({5, 10, 15, 25, 40, max(5, l1_max)}, reverse=True):
                    if q_try < 5 or q_try > max_c1_sh:
                        continue
                    wy = walk_l2_buy_cost_for_net_shares(yb, float(q_try), fspec)
                    wn = walk_l2_buy_cost_for_net_shares(nb, float(q_try), fspec)
                    if wy is None or wn is None:
                        continue
                    tot_c = float(wy[0]) + float(wn[0])
                    if (tot_c / q_try) <= 0.9980 + 1e-9 and (q_try - tot_c) >= 0.02:
                        best_q, best_cost, best_pnl = q_try, round(tot_c, 6), round(q_try - tot_c, 6)
                        break
                if best_q >= 5:
                    pend_list.append({
                        "kind": "ELASTIC_C1",
                        "market_id": mid,
                        "question": str(meta.get("question") or "")[:65],
                        "yes_token": meta["yes_token"],
                        "no_token": meta["no_token"],
                        "shares": best_q,
                        "detected_cost_usd": best_cost,
                        "detected_pnl_usd": best_pnl,
                        "detected_ts": now_ts,
                        "verify_at": now_ts + self.unwind_delay_sec,
                    })
                    r0s["elastic_c1_detected"] = int(r0s.get("elastic_c1_detected", 0)) + 1
                    cd_map[c1_cd_key] = now_ts + 300.0
                    pend_keys.add(("ELASTIC_C1", mid))
                    queued += 1

            # 2. BOND3 Dead-Leg Split (STRICT R0 ONLY: UMA `proposed` post-clinch OR true `sum_bids >= 1.0005` near expiry <=24h)
            # Never match normal long-dated unsettled 98.5%/1.5% markets (those are R1 directional tail risk, not R0!).
            b3_cd_key = f"B3:{mid}"
            if b3_cd_key not in cd_map and ("BOND3_DEAD_SPLIT", mid) not in pend_keys:
                is_prop = str(meta.get("uma_status") or "").lower() == "proposed"
                end_ts = meta.get("end_ts")
                tte_h = ((float(end_ts) - now_ts) / 3600.0) if end_ts is not None else 9999.0
                y_win = bool(yb.best_bid is not None and float(yb.best_bid) >= 0.985 and (yb.best_ask is None or float(yb.best_ask) >= 0.988))
                n_win = bool(nb.best_bid is not None and float(nb.best_bid) >= 0.985 and (nb.best_ask is None or float(nb.best_ask) >= 0.988))
                sum_bids = (float(yb.best_bid) + float(nb.best_bid)) if (yb.best_bid is not None and nb.best_bid is not None) else 0.0
                true_overround_near_exp = bool(sum_bids >= 1.0005 and tte_h <= 24.0)
                if (is_prop and (y_win or n_win)) or (true_overround_near_exp and (y_win or n_win)):
                    dead_side = "NO" if y_win else "YES"
                    dead_bk = nb if dead_side == "NO" else yb
                    if dead_bk.best_bid is not None and float(dead_bk.best_bid) >= 0.008 - 1e-9:
                        l1_d = int(math.floor(min(dead_bk.bids[0][1], float(max_b3_sh))))
                        best_q, best_proc = 0, 0.0
                        for q_try in sorted({5, 10, 20, max(5, l1_d)}, reverse=True):
                            if q_try < 5 or q_try > max_b3_sh:
                                continue
                            ws = walk_l2_sell_proceeds_for_shares(dead_bk, float(q_try), fspec)
                            if ws is None:
                                continue
                            proc = float(ws[0])
                            if (proc / q_try) >= 0.006 - 1e-9 and proc >= 0.03:
                                best_q, best_proc = q_try, round(proc, 6)
                                break
                        if best_q >= 5:
                            pend_list.append({
                                "kind": "BOND3_DEAD_SPLIT",
                                "market_id": mid,
                                "question": str(meta.get("question") or "")[:65],
                                "yes_token": meta["yes_token"],
                                "no_token": meta["no_token"],
                                "dead_side": dead_side,
                                "shares": best_q,
                                "detected_pnl_usd": best_proc,
                                "detected_ts": now_ts,
                                "verify_at": now_ts + self.unwind_delay_sec,
                            })
                            r0s["bond3_detected"] = int(r0s.get("bond3_detected", 0)) + 1
                            cd_map[b3_cd_key] = now_ts + 3600.0
                            pend_keys.add(("BOND3_DEAD_SPLIT", mid))
                            queued += 1
        return queued

    # ------------------------------------------------------------------
    # Real-Time Fill Detection, Shock Shield & Delayed 500ms Post-Sweep Unwinds
    # ------------------------------------------------------------------

    def on_ws_message(self, raw_text: str, now_ts: Optional[float] = None) -> None:
        if not raw_text or raw_text in {"PONG", "PING", "OK"} or raw_text[0] not in "{[":
            return
        now_f = float(time.time() if now_ts is None else now_ts)
        try:
            parsed = json.loads(raw_text)
        except Exception:
            return
        items = parsed if isinstance(parsed, list) else ([parsed] if isinstance(parsed, dict) else [])
        for item in items:
            if not isinstance(item, dict):
                continue
            self.ws_rx_count += 1
            ev = str(item.get("event_type") or item.get("type") or "").strip().lower()
            if ev == "last_trade_price":
                aid = str(item.get("asset_id") or "").strip()
                px = safe_float(item.get("price"))
                sz = safe_float(item.get("size"), 5.0)
                side = str(item.get("side") or "").strip().upper()
                if aid and 0.0 < px < 1.0:
                    st = self.books.get(aid)
                    if st is not None:
                        st.last_trade_price = round(px, 4)
                        st.last_update_ts = now_f
                    self.ws_trade_prints += 1
                    self._check_fills_on_token(aid, now_f, trade_px=px, trade_sz=sz, trade_side=side)
            elif "bids" in item and "asks" in item and item.get("asset_id"):
                aid = str(item["asset_id"]).strip()
                st = self.books.get(aid)
                if st is None:
                    st = LiveBookState(aid)
                    self.books[aid] = st
                st.apply_snapshot(item.get("bids") or (), item.get("asks") or (), now_f)
                self._check_fills_on_token(aid, now_f, trade_px=None, trade_sz=0.0, trade_side="")
            elif ev == "price_change" or "price_changes" in item:
                touched: Dict[str, List[Tuple[str, float, float, float]]] = defaultdict(list)
                for pc in item.get("price_changes") or ():
                    if not isinstance(pc, dict):
                        continue
                    aid = str(pc.get("asset_id") or "").strip()
                    if aid not in self.books:
                        continue
                    px = safe_float(pc.get("price"))
                    sz = safe_float(pc.get("size"))
                    side = str(pc.get("side") or "").strip().upper()
                    prev_s, new_s = self.books[aid].apply_price_change(side, px, sz, now_f)
                    touched[aid].append((side, px, prev_s, new_s))
                for aid, deltas in touched.items():
                    self._check_fills_on_token(aid, now_f, trade_px=None, trade_sz=0.0, trade_side="", l2_deltas=deltas)
            elif ev == "tick_size_change":
                aid = str(item.get("asset_id") or "").strip()
                tk = safe_float(item.get("new_tick_size") or item.get("tick_size"))
                if aid in self.books and 0.0001 <= tk <= 0.1:
                    self.books[aid].tick_size = tk

    def _check_buy_limit_fill(
        self,
        sl: Dict[str, Any],
        q_key: str,
        bid_px: float,
        bk: V8NormalizedBook,
        trade_px: Optional[float],
        trade_sz: float,
        l2_deltas: Sequence[Tuple[str, float, float, float]],
        *,
        allow_book_cross: bool = True,
    ) -> str:
        # 1. Real trade print strictly through our resting bid -> certain fill
        if trade_px is not None and trade_px < bid_px - 1e-6:
            return "TRADE_THROUGH_PRINT"
        # 2. Aggressive opposing ask crossed down onto/below our resting bid -> certain fill
        if allow_book_cross and bk.best_ask is not None and bk.best_ask <= bid_px + 1e-6:
            return "BOOK_ASK_CROSSED"
        # 3. Real trade print AT our exact resting bid drains our FIFO queue
        if trade_px is not None and abs(trade_px - bid_px) <= 1e-5:
            sl[q_key] = max(0.0, safe_float(sl[q_key]) - max(1.0, trade_sz))
            if sl[q_key] <= 1e-6:
                return "QUEUE_PRINT_FILL"
        # 4. Maker cancellations at our price advance our FIFO queue (never hallucinate a fill without a trade!)
        elif l2_deltas:
            for d_side, d_px, prev_s, new_s in l2_deltas:
                if d_side in {"BUY", "BID", "B"} and abs(d_px - bid_px) <= 1e-5 and new_s < prev_s:
                    sl[q_key] = min(safe_float(sl[q_key]), max(0.0, new_s))
        return ""

    def _check_sell_limit_fill(
        self,
        sl: Dict[str, Any],
        q_key: str,
        ask_px: float,
        bk: V8NormalizedBook,
        trade_px: Optional[float],
        trade_sz: float,
        l2_deltas: Sequence[Tuple[str, float, float, float]],
        *,
        allow_book_cross: bool = True,
    ) -> str:
        # 1. Real trade print strictly above our resting ask -> certain fill
        if trade_px is not None and trade_px > ask_px + 1e-6:
            return "TRADE_THROUGH_PRINT"
        # 2. Aggressive opposing bid crossed up onto/above our resting ask -> certain fill
        if allow_book_cross and bk.best_bid is not None and bk.best_bid >= ask_px - 1e-6:
            return "BOOK_BID_CROSSED"
        # 3. Real trade print AT our exact resting ask drains our FIFO queue
        if trade_px is not None and abs(trade_px - ask_px) <= 1e-5:
            sl[q_key] = max(0.0, safe_float(sl[q_key]) - max(1.0, trade_sz))
            if sl[q_key] <= 1e-6:
                return "QUEUE_PRINT_FILL"
        # 4. Maker cancellations at our price advance our FIFO queue (never hallucinate a fill without a trade!)
        elif l2_deltas:
            for d_side, d_px, prev_s, new_s in l2_deltas:
                if d_side in {"SELL", "ASK", "A"} and abs(d_px - ask_px) <= 1e-5 and new_s < prev_s:
                    sl[q_key] = min(safe_float(sl[q_key]), max(0.0, new_s))
        return ""

    def _check_fills_on_token(
        self,
        token_id: str,
        now_ts: float,
        *,
        trade_px: Optional[float],
        trade_sz: float,
        trade_side: str,
        l2_deltas: Sequence[Tuple[str, float, float, float]] = (),
    ) -> None:
        mids = self.token_to_markets.get(token_id)
        if not mids:
            return
        bk = self._get_book(token_id)
        if bk is None:
            return

        in_ws_grace = now_ts < self.ws_reconnect_grace_until
        for pid in LP_PORTFOLIO_IDS:
            p_st = self.state["portfolios"][pid]
            active = p_st["active_slots"]
            for mid in list(mids):
                sl = active.get(mid)
                if sl is None:
                    continue
                is_yes = (token_id == sl["yes_token"])
                is_no = (token_id == sl["no_token"])
                if not (is_yes or is_no):
                    continue
                mode = str(sl["mode"])
                allow_cross = (not in_ws_grace) and ((now_ts - safe_float(sl.get("entry_ts"), 0.0)) >= 2.0)

                if mode == "SPLIT_SELL_HOLD":
                    ask_px = safe_float(sl["ask_yes_px"] if is_yes else sl["ask_no_px"])
                    if ask_px <= 0.0:
                        continue
                    q_key = "yes_queue_ahead" if is_yes else "no_queue_ahead"
                    rsn = self._check_sell_limit_fill(sl, q_key, ask_px, bk, trade_px, trade_sz, l2_deltas, allow_book_cross=allow_cross)
                    if rsn:
                        self._handle_split_sell_fill(p_st, sl, is_yes=is_yes, fill_px=ask_px, reason=rsn, now_ts=now_ts)
                elif mode == "LP_2B_TAIL":
                    w_side = str(sl.get("winner_side") or "YES")
                    if (w_side == "YES" and not is_yes) or (w_side == "NO" and not is_no):
                        continue
                    bid_px = safe_float(sl["bid_yes_px"] if w_side == "YES" else sl["bid_no_px"])
                    ask_px = safe_float(sl["ask_yes_px"] if w_side == "YES" else sl["ask_no_px"])
                    rsn_a = self._check_sell_limit_fill(sl, "lp2b_ask_queue_ahead", ask_px, bk, trade_px, trade_sz, l2_deltas, allow_book_cross=allow_cross) if ask_px > 0 else ""
                    if rsn_a:
                        self._handle_lp2b_fill(p_st, sl, is_sell=True, fill_px=ask_px, reason=rsn_a, now_ts=now_ts)
                        continue
                    q_key = "yes_queue_ahead" if w_side == "YES" else "no_queue_ahead"
                    rsn_b = self._check_buy_limit_fill(sl, q_key, bid_px, bk, trade_px, trade_sz, l2_deltas, allow_book_cross=allow_cross) if bid_px > 0 else ""
                    if rsn_b:
                        self._handle_lp2b_fill(p_st, sl, is_sell=False, fill_px=bid_px, reason=rsn_b, now_ts=now_ts)
                else:
                    # DUAL_BUY, SINGLE_SIDED, or ASYMMETRIC_DUAL
                    bid_px = safe_float(sl["bid_yes_px"] if is_yes else sl["bid_no_px"])
                    if bid_px <= 0.0:
                        continue
                    if bool(sl["yes_filled"] if is_yes else sl["no_filled"]):
                        continue
                    q_key = "yes_queue_ahead" if is_yes else "no_queue_ahead"
                    rsn = self._check_buy_limit_fill(sl, q_key, bid_px, bk, trade_px, trade_sz, l2_deltas, allow_book_cross=allow_cross)
                    if rsn:
                        self._handle_lp_virtual_fill(p_st, sl, is_yes=is_yes, fill_px=bid_px, reason=rsn, now_ts=now_ts)

            # Passive-Merge Calm-Fill Recovery Exit Detection (`20_A3` & `26_COMBINED_LP_STACK`, FIFO-verified)
            if pid in PASSIVE_RECOVERY_PORTFOLIO_IDS:
                rec_map = p_st.get("passive_recoveries") or {}
                for mid in list(mids):
                    rec = rec_map.get(mid)
                    if rec is None:
                        continue
                    allow_rec_cross = (not in_ws_grace) and ((now_ts - safe_float(rec.get("opened_ts"), 0.0)) >= 2.0)
                    if token_id == rec["filled_token"]:
                        s_px = safe_float(rec.get("sell_px"))
                        if s_px > 0.0:
                            s_rsn = self._check_sell_limit_fill(
                                rec, "sell_queue_ahead", s_px, bk, trade_px, trade_sz, l2_deltas, allow_book_cross=allow_rec_cross
                            )
                            if s_rsn:
                                self._close_lp_passive_recovery(
                                    p_st, rec, exit_kind="MAKER_RECOVERY_EXIT", exit_reason=s_rsn, now_ts=now_ts, bk_filled=bk
                                )
                    elif rec.get("opp_token") and token_id == rec["opp_token"]:
                        m_px = safe_float(rec.get("merge_opp_px"))
                        if m_px > 0.0:
                            m_rsn = self._check_buy_limit_fill(
                                rec, "merge_queue_ahead", m_px, bk, trade_px, trade_sz, l2_deltas, allow_book_cross=allow_rec_cross
                            )
                            if m_rsn:
                                self._close_lp_passive_recovery(
                                    p_st, rec, exit_kind="PASSIVE_MERGE_EXIT", exit_reason=f"MERGE_{m_rsn}", now_ts=now_ts, bk_filled=self._get_book(rec["filled_token"])
                                )

        # Real-time R0 live-book scan on active touched markets (zero extra network calls)
        if mids:
            self.scan_r0_live_book_opportunities(now_ts, market_ids=list(mids))

        # S7 Naive Maker Rebates + Q3 Shielded One-Sided Edge Maker Rebates
        for reb_key in ALL_REBATE_STATE_KEYS:
            rb_st = self.state.get(reb_key)
            if not isinstance(rb_st, dict):
                continue
            rb_act = rb_st["active_quotes"]
            for mid in list(mids):
                sq = rb_act.get(mid)
                if sq is None or token_id != sq["yes_token"]:
                    continue
                b_px, a_px = safe_float(sq.get("bid_px")), safe_float(sq.get("ask_px"))
                fill_side, fill_px = "", 0.0
                if trade_px is not None:
                    if b_px > 0.0 and trade_px < b_px - 1e-6:
                        fill_side, fill_px = "BUY", b_px
                    elif b_px > 0.0 and abs(trade_px - b_px) <= 1e-5:
                        sq["bid_queue_ahead"] = max(0.0, safe_float(sq["bid_queue_ahead"]) - max(1.0, trade_sz))
                        if sq["bid_queue_ahead"] <= 1e-6:
                            fill_side, fill_px = "BUY", b_px
                    elif a_px > 0.0 and trade_px > a_px + 1e-6:
                        fill_side, fill_px = "SELL", a_px
                    elif a_px > 0.0 and abs(trade_px - a_px) <= 1e-5:
                        sq["ask_queue_ahead"] = max(0.0, safe_float(sq["ask_queue_ahead"]) - max(1.0, trade_sz))
                        if sq["ask_queue_ahead"] <= 1e-6:
                            fill_side, fill_px = "SELL", a_px
                elif (not in_ws_grace) and b_px > 0.0 and (now_ts - safe_float(sq.get("quoted_ts"), 0.0)) >= 2.0 and bk.best_ask is not None and bk.best_ask <= b_px + 1e-6:
                    fill_side, fill_px = "BUY", b_px
                elif (not in_ws_grace) and a_px > 0.0 and (now_ts - safe_float(sq.get("quoted_ts"), 0.0)) >= 2.0 and bk.best_bid is not None and bk.best_bid >= a_px - 1e-6:
                    fill_side, fill_px = "SELL", a_px
                elif l2_deltas:
                    for d_side, d_px, prev_s, new_s in l2_deltas:
                        if new_s < prev_s:
                            if b_px > 0.0 and d_side in {"BUY", "BID", "B"} and abs(d_px - b_px) <= 1e-5:
                                sq["bid_queue_ahead"] = min(safe_float(sq["bid_queue_ahead"]), max(0.0, new_s))
                            elif a_px > 0.0 and d_side in {"SELL", "ASK", "A"} and abs(d_px - a_px) <= 1e-5:
                                sq["ask_queue_ahead"] = min(safe_float(sq["ask_queue_ahead"]), max(0.0, new_s))
                if fill_side:
                    self._record_s7_virtual_fill(sq, fill_side=fill_side, fill_px=fill_px, now_ts=now_ts, state_key=reb_key)
                    del rb_act[mid]

            # Domain B Realized Round-Trip Passive Maker & Opposing-Leg MERGE Exit Fill Detection (FIFO queue-verified)
            if reb_key in DOMAIN_B_RT_STATE_KEYS:
                rt_open = rb_st.get("rt_open_positions") or {}
                for mid in list(mids):
                    pos = rt_open.get(mid)
                    if pos is None:
                        continue
                    allow_rt_cross = (not in_ws_grace) and ((now_ts - safe_float(pos.get("entry_ts"), 0.0)) >= 2.0)
                    if token_id == pos["yes_token"]:
                        ex_px = safe_float(pos.get("exit_px"))
                        if ex_px <= 0.0:
                            continue
                        if pos.get("exit_side") == "SELL":
                            ex_rsn = self._check_sell_limit_fill(
                                pos, "exit_queue_ahead", ex_px, bk, trade_px, trade_sz, l2_deltas, allow_book_cross=allow_rt_cross
                            )
                        else:
                            ex_rsn = self._check_buy_limit_fill(
                                pos, "exit_queue_ahead", ex_px, bk, trade_px, trade_sz, l2_deltas, allow_book_cross=allow_rt_cross
                            )
                        if ex_rsn:
                            self._close_domain_b_rt_position(
                                reb_key, pos, exit_kind="MAKER_EXIT", exit_reason=ex_rsn, now_ts=now_ts, yb=bk
                            )
                    elif pos.get("no_token") and token_id == pos["no_token"]:
                        opp_px = safe_float(pos.get("opp_exit_px"))
                        if opp_px <= 0.0:
                            continue
                        if pos.get("opp_exit_side") == "BUY":
                            opp_rsn = self._check_buy_limit_fill(
                                pos, "opp_exit_queue_ahead", opp_px, bk, trade_px, trade_sz, l2_deltas, allow_book_cross=allow_rt_cross
                            )
                        else:
                            opp_rsn = self._check_sell_limit_fill(
                                pos, "opp_exit_queue_ahead", opp_px, bk, trade_px, trade_sz, l2_deltas, allow_book_cross=allow_rt_cross
                            )
                        if opp_rsn:
                            self._close_domain_b_rt_position(
                                reb_key, pos, exit_kind="MAKER_MERGE_EXIT", exit_reason=f"OPP_MERGE_{opp_rsn}", now_ts=now_ts, yb=self._get_book(pos["yes_token"])
                            )

    def _book_realized_lp_pnl(self, p_st: Dict[str, Any], pnl_usd: float, now_ts: float, *, is_2leg: bool = False) -> None:
        if is_2leg:
            p_st["fills_2leg_merge"] = int(p_st.get("fills_2leg_merge", 0)) + 1
        else:
            p_st["fills_1leg"] = int(p_st.get("fills_1leg", 0)) + 1
        p_st["realized_scratch_pnl_usd"] = round(safe_float(p_st["realized_scratch_pnl_usd"]) + pnl_usd, 6)
        if pnl_usd < 0.0:
            p_st["max_single_scratch_loss_usd"] = round(
                max(safe_float(p_st.get("max_single_scratch_loss_usd")), abs(pnl_usd)), 6
            )
        dk = self._utc_day(now_ts)
        p_st["daily_scratch_by_utc_date"][dk] = round(safe_float(p_st["daily_scratch_by_utc_date"].get(dk)) + pnl_usd, 6)
        d_net = round(safe_float(p_st["daily_gross_by_utc_date"].get(dk)) + p_st["daily_scratch_by_utc_date"][dk], 6)
        p_st["daily_net_by_utc_date"][dk] = d_net
        if d_net < safe_float(p_st.get("worst_daily_drawdown_usd")):
            p_st["worst_daily_drawdown_usd"] = d_net

    def _handle_lp_virtual_fill(
        self, p_st: Dict[str, Any], sl: Dict[str, Any], *, is_yes: bool, fill_px: float, reason: str, now_ts: float
    ) -> None:
        if is_yes:
            sl["yes_filled"] = True
        else:
            sl["no_filled"] = True
        pid, mid = p_st["portfolio_id"], sl["market_id"]
        q_leg = int(sl.get("shares_yes" if is_yes else "shares_no", sl["shares"]))
        if q_leg <= 0:
            q_leg = int(sl["shares"])
        filled_tok = sl["yes_token"] if is_yes else sl["no_token"]
        opp_tok = sl["no_token"] if is_yes else sl["yes_token"]
        bk_f = self._get_book(filled_tok)
        cur_mid = float(bk_f.midpoint) if (bk_f is not None and bk_f.midpoint is not None) else safe_float(sl.get("entry_midpoint"), fill_px)
        cur_w3 = compute_wall_3c(bk_f) if bk_f is not None else safe_float(sl.get("entry_wall_3c"), 0.0)

        self.state["pending_unwinds"].append({
            "portfolio_id": pid,
            "market_id": mid,
            "question": sl["question"],
            "mode": sl["mode"],
            "tag": sl["tag"],
            "unwind_kind": "SELL_FILLED_TOKEN",
            "filled_token": filled_tok,
            "opp_token": opp_tok,
            "filled_side": "YES" if is_yes else "NO",
            "fill_px": fill_px,
            "shares": q_leg,
            "fill_ts": now_ts,
            "execute_at": now_ts + self.unwind_delay_sec,
            "reason": reason,
            "allow_passive_recovery": bool(pid in PASSIVE_RECOVERY_PORTFOLIO_IDS and sl.get("mode") in {"DUAL_BUY", "ASYMMETRIC_DUAL"}),
            "vacuum_safe_exit": bool(pid in VACUUM_SAFE_PORTFOLIO_IDS),
            "cluster_key": str(sl.get("cluster_key") or ""),
            "entry_mid_at_fill": round(cur_mid, 4),
            "wall_3c_at_fill": round(cur_w3, 4),
        })
        p_st["active_slots"].pop(mid, None)
        if pid in VACUUM_SAFE_PORTFOLIO_IDS:
            p_st["cooldown_until"][mid] = now_ts + 21600.0
            _ck_fill = str(sl.get("cluster_key") or "").strip()
            if _ck_fill:
                p_st.setdefault("cluster_cooldown_until", {})[_ck_fill] = max(
                    safe_float((p_st.get("cluster_cooldown_until") or {}).get(_ck_fill)),
                    now_ts + 7200.0,
                )
        else:
            p_st["cooldown_until"][mid] = now_ts + 900.0

    def _close_lp_passive_recovery(
        self,
        p_st: Dict[str, Any],
        rec: Mapping[str, Any],
        *,
        exit_kind: str,
        exit_reason: str,
        now_ts: float,
        bk_filled: Optional[V8NormalizedBook],
    ) -> None:
        mid = str(rec["market_id"])
        (p_st.get("passive_recoveries") or {}).pop(mid, None)
        q = int(rec["shares"])
        fill_px = safe_float(rec["fill_px"])
        meta = self.metas.get(mid, {})
        fspec = _fee_spec_from_meta(meta)
        entry_reb = safe_float(rec.get("entry_rebate_usd"))
        exit_reb = 0.0
        is_2leg = False

        if exit_kind == "PASSIVE_MERGE_EXIT":
            m_px = safe_float(rec["merge_opp_px"])
            exit_reb = compute_exact_maker_rebate_usd(
                q, m_px, fspec.rate if fspec.fees_enabled else 0.0, fspec.exponent, fspec.rebate_rate
            )
            pnl_usd = round((1.0 - fill_px - m_px) * q + entry_reb + exit_reb, 6)
            p_st["passive_recoveries_merged"] = int(p_st.get("passive_recoveries_merged", 0)) + 1
            is_2leg = True
            exit_vwap = round(1.0 - m_px, 4)
        elif exit_kind == "MAKER_RECOVERY_EXIT":
            s_px = safe_float(rec["sell_px"])
            exit_reb = compute_exact_maker_rebate_usd(
                q, s_px, fspec.rate if fspec.fees_enabled else 0.0, fspec.exponent, fspec.rebate_rate
            )
            pnl_usd = round((s_px - fill_px) * q + entry_reb + exit_reb, 6)
            p_st["passive_recoveries_maker_exited"] = int(p_st.get("passive_recoveries_maker_exited", 0)) + 1
            exit_vwap = round(s_px, 4)
        else:
            unw = walk_l2_sell_proceeds_for_shares(bk_filled, float(q), fspec) if bk_filled is not None else None
            sell_proc = float(unw[0]) if unw is not None else (max(0.005, fill_px - 0.05) * q)
            exit_vwap = round(sell_proc / max(1, q), 4)
            pnl_usd = round((sell_proc - fill_px * q) + entry_reb, 6)
            p_st["passive_recoveries_taker_stopped"] = int(p_st.get("passive_recoveries_taker_stopped", 0)) + 1

        self._book_realized_lp_pnl(p_st, pnl_usd, now_ts, is_2leg=is_2leg)
        if p_st.get("portfolio_id") in VACUUM_SAFE_PORTFOLIO_IDS:
            _severe_rec_scr = bool(pnl_usd < 0.0 and (abs(pnl_usd) / max(1, q)) >= 0.020 - 1e-9)
            _cd_sec_rec = 86400.0 if _severe_rec_scr else 21600.0
            p_st["cooldown_until"][mid] = max(safe_float(p_st["cooldown_until"].get(mid)), now_ts + _cd_sec_rec)
            _ck_rec = str(rec.get("cluster_key") or "").strip()
            if _ck_rec:
                p_st.setdefault("cluster_cooldown_until", {})[_ck_rec] = max(
                    safe_float((p_st.get("cluster_cooldown_until") or {}).get(_ck_rec)),
                    now_ts + 7200.0,
                )
        self._append_jsonl(self.events_path, {
            "ts": round(now_ts, 3),
            "type": "LP_PASSIVE_RECOVERY_CLOSE",
            "portfolio_id": p_st["portfolio_id"],
            "market_id": mid,
            "exit_kind": exit_kind,
            "exit_reason": exit_reason,
            "shares": q,
            "fill_px": fill_px,
            "exit_vwap": exit_vwap,
            "hold_sec": round(max(0.0, now_ts - safe_float(rec.get("opened_ts"), now_ts)), 2),
            "pnl_usd": pnl_usd,
            "question": str(rec.get("question") or "")[:60],
        })

    def _handle_split_sell_fill(
        self, p_st: Dict[str, Any], sl: Dict[str, Any], *, is_yes: bool, fill_px: float, reason: str, now_ts: float
    ) -> None:
        """SPLIT_SELL_HOLD: 1 leg SOLD at `fill_px`; after 500ms delay, sell remaining opposite share into its bid book."""
        pid, mid = p_st["portfolio_id"], sl["market_id"]
        q = int(sl["shares"])
        opp_tok = sl["no_token"] if is_yes else sl["yes_token"]
        self.state["pending_unwinds"].append({
            "portfolio_id": pid,
            "market_id": mid,
            "question": sl["question"],
            "mode": "SPLIT_SELL_HOLD",
            "tag": sl["tag"],
            "unwind_kind": "SPLIT_SELL_OPP_UNWIND",
            "filled_token": opp_tok,
            "filled_side": "YES_SOLD" if is_yes else "NO_SOLD",
            "fill_px": fill_px,
            "shares": q,
            "fill_ts": now_ts,
            "execute_at": now_ts + self.unwind_delay_sec,
            "reason": reason,
        })
        p_st["active_slots"].pop(mid, None)
        p_st["cooldown_until"][mid] = now_ts + 900.0

    def _handle_lp2b_fill(
        self, p_st: Dict[str, Any], sl: Dict[str, Any], *, is_sell: bool, fill_px: float, reason: str, now_ts: float
    ) -> None:
        pid, mid = p_st["portfolio_id"], sl["market_id"]
        q = int(sl["shares"])
        meta = self.metas.get(mid, {})
        reb = compute_exact_maker_rebate_usd(
            q, fill_px,
            safe_float(meta.get("fee_rate")) if meta.get("fees_enabled") else 0.0,
            safe_float(meta.get("fee_exponent"), 1.0),
            safe_float(meta.get("rebate_rate")),
        )
        if is_sell:
            pnl = round((fill_px - safe_float(sl.get("basis_px"), 0.996)) * q + reb, 6)
            self._book_realized_lp_pnl(p_st, pnl, now_ts, is_2leg=False)
            p_st["active_slots"].pop(mid, None)
            p_st["cooldown_until"][mid] = now_ts + 900.0
        else:
            # Avoid look-ahead bias: do NOT realize `$1.00` payout on a passive BUY before resolution!
            # Realize only earned maker rebate now and hold inventory until market settlement/exit.
            pnl = round(reb, 6)
            if reb > 0.0:
                self._book_realized_lp_pnl(p_st, pnl, now_ts, is_2leg=False)
            sl["filled_buy_px"] = float(fill_px)
            sl["basis_px"] = float(fill_px)
            sl["lp2b_holding_to_resolution"] = True
            sl["filled_buy_ts"] = float(now_ts)
            p_st["cooldown_until"][mid] = now_ts + 900.0
        self._append_jsonl(self.events_path, {
            "ts": round(now_ts, 3), "type": "LP2B_FILL", "portfolio_id": pid,
            "market_id": mid, "is_sell": is_sell, "shares": q, "fill_px": fill_px, "pnl_usd": pnl, "reason": reason,
        })

    def process_due_unwinds_and_markouts(self, now_ts: Optional[float] = None) -> int:
        now_f = float(time.time() if now_ts is None else now_ts)
        processed = 0

        remaining_unwinds: List[Dict[str, Any]] = []
        for u in self.state["pending_unwinds"]:
            if now_f < safe_float(u["execute_at"]):
                remaining_unwinds.append(u)
                continue
            processed += 1
            pid = u["portfolio_id"]
            p_st = self.state["portfolios"][pid]
            q = int(u["shares"])
            fill_px = safe_float(u["fill_px"])
            meta = self.metas.get(u["market_id"], {})
            fspec = _fee_spec_from_meta(meta)
            bk = self._get_book(u["filled_token"])
            unw = walk_l2_sell_proceeds_for_shares(bk, float(q), fspec) if bk is not None else None
            entry_rebate = compute_exact_maker_rebate_usd(
                q, fill_px, fspec.rate if fspec.fees_enabled else 0.0, fspec.exponent, fspec.rebate_rate
            )

            if u.get("unwind_kind") == "SPLIT_SELL_OPP_UNWIND":
                opp_proceeds = float(unw[0]) if unw is not None else (max(0.005, (1.0 - fill_px) - 0.05) * q)
                unwind_vwap = opp_proceeds / max(1, q)
                pnl_usd = round((fill_px * q + opp_proceeds) - (1.0 * q) + entry_rebate, 6)
            elif bool(u.get("allow_passive_recovery")) and bk is not None:
                rec_map = p_st.setdefault("passive_recoveries", {})
                if bool(u.get("vacuum_safe_exit")):
                    # Track 27_A7_ZERO_BLEED_SHIELD Spread-Gated Vacuum-Safe Post-Fill Exit:
                    # Separates post-sweep wide-spread air-pocket vacuums (NEVER taker-dump!) from
                    # confirmed tight-book repricings (cut cleanly before trend drift compounds).
                    tk = bk.tick_size if bk.tick_size > 0 else 0.01
                    vdec = decide_lp2a_post_fill_inventory_action(
                        fill_px=fill_px,
                        shares=float(q),
                        best_bid=bk.best_bid,
                        best_ask=bk.best_ask,
                        tick_size=tk,
                        fee_rate=(fspec.rate if fspec.fees_enabled else 0.0),
                        fee_exponent=fspec.exponent,
                        elapsed_sec=max(0.0, now_f - safe_float(u.get("fill_ts"), now_f)),
                        max_scratch_ps=0.025,
                        max_scratch_usd=1.00,
                    )
                    if (not bool(vdec.get("allow_taker_unwind"))) and u["market_id"] not in rec_map:
                        sell_px = round(max(tk, min(1.0 - tk, safe_float(vdec.get("target_maker_ask_px"), fill_px))), 4)
                        opp_tok = str(u.get("opp_token") or "")
                        bk_opp = self._get_book(opp_tok) if opp_tok else None
                        merge_opp_px = round(max(0.001, 1.0 - sell_px), 4)
                        if bk_opp is not None and bk_opp.best_ask is not None and merge_opp_px >= float(bk_opp.best_ask) - 1e-6:
                            merge_opp_px = round(max(0.001, float(bk_opp.best_bid)), 4) if bk_opp.best_bid is not None else 0.0
                        if merge_opp_px > round(1.0 - fill_px, 4) + 1e-6:
                            merge_opp_px = 0.0
                        rec_map[u["market_id"]] = {
                            "market_id": u["market_id"],
                            "question": u["question"],
                            "filled_token": u["filled_token"],
                            "opp_token": opp_tok,
                            "filled_side": u["filled_side"],
                            "fill_px": fill_px,
                            "shares": q,
                            "entry_rebate_usd": entry_rebate,
                            "sell_px": sell_px,
                            "sell_queue_ahead": compute_size_at_price(bk.asks, sell_px),
                            "merge_opp_px": merge_opp_px,
                            "merge_queue_ahead": compute_size_at_price(bk_opp.bids, merge_opp_px) if (bk_opp is not None and merge_opp_px > 0.0) else 0.0,
                            "opened_ts": now_f,
                            "stepped_breakeven": False,
                            "vacuum_safe_exit": True,
                            "cluster_key": str(u.get("cluster_key") or ""),
                        }
                        p_st["passive_recoveries_opened"] = int(p_st.get("passive_recoveries_opened", 0)) + 1
                        continue
                else:
                    # Track 20_A3 / 26_COMBINED calm-fill passive recovery gate:
                    # Toxic sweep (>= 2c adverse mid move OR >= 35% wall drop) -> immediate L2 taker unwind!
                    # Calm fill -> open FIFO-tracked passive SELL (+1c) + opposing BUY (for $0-fee merge)!
                    cur_mid = float(bk.midpoint) if bk.midpoint is not None else fill_px
                    cur_w3 = compute_wall_3c(bk)
                    ent_mid = safe_float(u.get("entry_mid_at_fill"), fill_px)
                    ent_w3 = safe_float(u.get("wall_3c_at_fill"), cur_w3)
                    is_toxic_sweep = bool(
                        (ent_mid - cur_mid) >= 0.020 - 1e-9
                        or (bk.best_bid is not None and float(bk.best_bid) <= fill_px - self.lp_passive_recovery_stop_usd + 1e-9)
                        or (ent_w3 > 50.0 and cur_w3 < ent_w3 * 0.65)
                    )
                    if not is_toxic_sweep and u["market_id"] not in rec_map:
                        tk = bk.tick_size if bk.tick_size > 0 else 0.01
                        sell_px = round(min(0.999, max(fill_px + tk, float(bk.best_ask) if bk.best_ask is not None else (fill_px + tk))), 4)
                        opp_tok = str(u.get("opp_token") or "")
                        bk_opp = self._get_book(opp_tok) if opp_tok else None
                        merge_opp_px = round(max(0.001, 1.0 - sell_px), 4)
                        if bk_opp is not None and bk_opp.best_ask is not None and merge_opp_px >= float(bk_opp.best_ask) - 1e-6:
                            merge_opp_px = round(max(0.001, float(bk_opp.best_bid)), 4) if bk_opp.best_bid is not None else 0.0
                        if merge_opp_px > round(1.0 - fill_px, 4) + 1e-6:
                            merge_opp_px = 0.0
                        rec_map[u["market_id"]] = {
                            "market_id": u["market_id"],
                            "question": u["question"],
                            "filled_token": u["filled_token"],
                            "opp_token": opp_tok,
                            "filled_side": u["filled_side"],
                            "fill_px": fill_px,
                            "shares": q,
                            "entry_rebate_usd": entry_rebate,
                            "sell_px": sell_px,
                            "sell_queue_ahead": compute_size_at_price(bk.asks, sell_px),
                            "merge_opp_px": merge_opp_px,
                            "merge_queue_ahead": compute_size_at_price(bk_opp.bids, merge_opp_px) if (bk_opp is not None and merge_opp_px > 0.0) else 0.0,
                            "opened_ts": now_f,
                            "stepped_breakeven": False,
                        }
                        p_st["passive_recoveries_opened"] = int(p_st.get("passive_recoveries_opened", 0)) + 1
                        continue
                sell_proceeds = float(unw[0]) if unw is not None else (max(0.005, fill_px - 0.05) * q)
                unwind_vwap = sell_proceeds / max(1, q)
                pnl_usd = round((sell_proceeds - (fill_px * q)) + entry_rebate, 6)
                if bool(u.get("vacuum_safe_exit")) and pnl_usd < 0.0 and (abs(pnl_usd) / max(1, q)) >= 0.020 - 1e-9:
                    p_st["cooldown_until"][u["market_id"]] = max(
                        safe_float(p_st["cooldown_until"].get(u["market_id"])),
                        now_f + 86400.0,
                    )
            else:
                sell_proceeds = float(unw[0]) if unw is not None else (max(0.005, fill_px - 0.05) * q)
                unwind_vwap = sell_proceeds / max(1, q)
                pnl_usd = round((sell_proceeds - (fill_px * q)) + entry_rebate, 6)

            self._book_realized_lp_pnl(p_st, pnl_usd, now_f, is_2leg=False)
            self._append_jsonl(self.events_path, {
                "ts": round(now_f, 3), "type": "LP_1LEG_DELAYED_UNWIND", "portfolio_id": pid,
                "market_id": u["market_id"], "mode": u["mode"], "tag": u["tag"],
                "side": u["filled_side"], "shares": q, "fill_px": fill_px,
                "unwind_vwap": round(unwind_vwap, 4), "entry_rebate_usd": entry_rebate,
                "pnl_usd": pnl_usd, "reason": u["reason"], "question": u["question"],
            })
        self.state["pending_unwinds"] = remaining_unwinds

        # Manage open LP Passive-Merge Calm-Fill Recoveries (`20_A3` & `26_COMBINED_LP_STACK`)
        for pid in PASSIVE_RECOVERY_PORTFOLIO_IDS:
            p_st = self.state["portfolios"].get(pid)
            if not isinstance(p_st, dict):
                continue
            rec_map = p_st.get("passive_recoveries") or {}
            for mid in list(rec_map.keys()):
                rec = rec_map.get(mid)
                if rec is None:
                    continue
                age = now_f - safe_float(rec.get("opened_ts"), now_f)
                fill_px = safe_float(rec.get("fill_px"))
                bk_f = self._get_book(rec["filled_token"])
                bk_o = self._get_book(rec["opp_token"]) if rec.get("opp_token") else None
                if pid in VACUUM_SAFE_PORTFOLIO_IDS or bool(rec.get("vacuum_safe_exit")):
                    if bk_f is not None:
                        meta_r = self.metas.get(mid, {})
                        fs_r = _fee_spec_from_meta(meta_r)
                        tk_r = bk_f.tick_size if bk_f.tick_size > 0 else 0.01
                        vdec_r = decide_lp2a_post_fill_inventory_action(
                            fill_px=fill_px,
                            shares=float(rec.get("shares") or 20),
                            best_bid=bk_f.best_bid,
                            best_ask=bk_f.best_ask,
                            tick_size=tk_r,
                            fee_rate=(fs_r.rate if fs_r.fees_enabled else 0.0),
                            fee_exponent=fs_r.exponent,
                            elapsed_sec=age,
                            max_scratch_ps=0.025,
                            max_scratch_usd=1.00,
                            prev_recovery_ask_px=safe_float(rec.get("sell_px")),
                        )
                        if bool(vdec_r.get("allow_taker_unwind")):
                            self._close_lp_passive_recovery(
                                p_st, rec, exit_kind="TAKER_STOP", exit_reason=str(vdec_r.get("reason") or "VACUUM_SAFE_CUT"), now_ts=now_f, bk_filled=bk_f
                            )
                            processed += 1
                            continue
                        new_s_px = round(safe_float(vdec_r.get("target_maker_ask_px")), 4)
                        cur_s_px = safe_float(rec.get("sell_px"))
                        if new_s_px > 0.0 and new_s_px < cur_s_px - 1e-6:
                            rec["sell_px"] = new_s_px
                            rec["sell_queue_ahead"] = compute_size_at_price(bk_f.asks, new_s_px)
                            rec["stepped_breakeven"] = True
                            if bk_o is not None:
                                new_m_px = round(min(1.0 - fill_px, 1.0 - new_s_px), 4)
                                if new_m_px > 0.0 and (bk_o.best_ask is None or new_m_px < float(bk_o.best_ask) - 1e-6) and new_m_px > safe_float(rec.get("merge_opp_px")) + 1e-6:
                                    rec["merge_opp_px"] = new_m_px
                                    rec["merge_queue_ahead"] = compute_size_at_price(bk_o.bids, new_m_px)
                    continue
                # 1. Hard -2.5c adverse stop -> immediate L2 taker unwind
                if bk_f is not None and bk_f.best_bid is not None and float(bk_f.best_bid) <= fill_px - self.lp_passive_recovery_stop_usd + 1e-6:
                    self._close_lp_passive_recovery(
                        p_st, rec, exit_kind="TAKER_STOP", exit_reason="ADVERSE_STOP_2_5C", now_ts=now_f, bk_filled=bk_f
                    )
                    processed += 1
                    continue
                # 2. Half-timeout (300s) passive breakeven step on BOTH direct SELL & opposing MERGE BUY
                if age >= 0.5 * self.lp_passive_recovery_timeout_sec:
                    opp_be = round(1.0 - fill_px, 4)
                    if bk_f is not None and (bk_f.best_bid is None or float(bk_f.best_bid) < fill_px - 1e-6) and safe_float(rec.get("sell_px")) > fill_px + 1e-6:
                        rec["sell_px"] = round(fill_px, 4)
                        rec["sell_queue_ahead"] = compute_size_at_price(bk_f.asks, fill_px)
                        rec["stepped_breakeven"] = True
                    if bk_o is not None and (bk_o.best_ask is None or float(bk_o.best_ask) > opp_be + 1e-6) and safe_float(rec.get("merge_opp_px")) < opp_be - 1e-6:
                        rec["merge_opp_px"] = opp_be
                        rec["merge_queue_ahead"] = compute_size_at_price(bk_o.bids, opp_be)
                        rec["stepped_breakeven"] = True
                # 3. 600s timeout -> forced L2 taker unwind
                if age >= self.lp_passive_recovery_timeout_sec:
                    self._close_lp_passive_recovery(
                        p_st, rec, exit_kind="TAKER_TIMEOUT", exit_reason="RECOVERY_TIMEOUT_600S", now_ts=now_f, bk_filled=bk_f
                    )
                    processed += 1

        # Verify due R0 Live-Book `500ms`-delayed checks (`ELASTIC_C1` & `BOND3_DEAD_SPLIT`)
        r0s = self.state.get("r0_live_book_shadow")
        if isinstance(r0s, dict) and r0s.get("pending_checks"):
            rem_r0: List[Dict[str, Any]] = []
            for chk in r0s["pending_checks"]:
                if now_f < safe_float(chk.get("verify_at")):
                    rem_r0.append(chk)
                    continue
                processed += 1
                mid = str(chk["market_id"])
                kind = str(chk["kind"])
                q = int(chk["shares"])
                meta = self.metas.get(mid, {})
                fspec = _fee_spec_from_meta(meta)
                yb = self._get_book(chk["yes_token"])
                nb = self._get_book(chk["no_token"])
                if kind == "ELASTIC_C1":
                    wy = walk_l2_buy_cost_for_net_shares(yb, float(q), fspec) if yb is not None else None
                    wn = walk_l2_buy_cost_for_net_shares(nb, float(q), fspec) if nb is not None else None
                    tot_c = (float(wy[0]) + float(wn[0])) if (wy is not None and wn is not None) else 999.0
                    if wy is not None and wn is not None and (tot_c / max(1, q)) <= 0.9990 + 1e-9 and (q - tot_c) >= 0.01:
                        pnl = round(q - tot_c, 6)
                        r0s["elastic_c1_filled"] = int(r0s.get("elastic_c1_filled", 0)) + 1
                        r0s["elastic_c1_pnl_usd"] = round(safe_float(r0s.get("elastic_c1_pnl_usd")) + pnl, 6)
                        r0s["elastic_c1_notional_usd"] = round(safe_float(r0s.get("elastic_c1_notional_usd")) + tot_c, 4)
                        ev_rec = {"ts": round(now_f, 3), "type": "R0_SHADOW_VERIFIED_FILL", "kind": kind, "market_id": mid, "shares": q, "cost_usd": round(tot_c, 4), "pnl_usd": pnl, "question": chk.get("question", "")}
                        r0s.setdefault("recent_events", []).append(ev_rec)
                        r0s["recent_events"] = r0s["recent_events"][-20:]
                        self._append_jsonl(self.events_path, ev_rec)
                    else:
                        r0s["elastic_c1_raced_missed"] = int(r0s.get("elastic_c1_raced_missed", 0)) + 1
                elif kind == "BOND3_DEAD_SPLIT":
                    dead_bk = nb if str(chk.get("dead_side")) == "NO" else yb
                    ws = walk_l2_sell_proceeds_for_shares(dead_bk, float(q), fspec) if dead_bk is not None else None
                    if ws is not None and (float(ws[0]) / max(1, q)) >= 0.006 - 1e-9 and float(ws[0]) >= 0.02:
                        pnl = round(float(ws[0]), 6)
                        r0s["bond3_filled"] = int(r0s.get("bond3_filled", 0)) + 1
                        r0s["bond3_pnl_usd"] = round(safe_float(r0s.get("bond3_pnl_usd")) + pnl, 6)
                        r0s["bond3_notional_usd"] = round(safe_float(r0s.get("bond3_notional_usd")) + float(q), 4)
                        ev_rec = {"ts": round(now_f, 3), "type": "R0_SHADOW_VERIFIED_FILL", "kind": kind, "market_id": mid, "shares": q, "cost_usd": float(q), "pnl_usd": pnl, "question": chk.get("question", "")}
                        r0s.setdefault("recent_events", []).append(ev_rec)
                        r0s["recent_events"] = r0s["recent_events"][-20:]
                        self._append_jsonl(self.events_path, ev_rec)
                    else:
                        r0s["bond3_raced_missed"] = int(r0s.get("bond3_raced_missed", 0)) + 1
            r0s["pending_checks"] = rem_r0

        for reb_key in ALL_REBATE_STATE_KEYS:
            s7 = self.state.get(reb_key)
            if not isinstance(s7, dict):
                continue
            still_pending: List[Dict[str, Any]] = []
            for mk in s7["pending_markouts"]:
                age = now_f - safe_float(mk["fill_ts"])
                yb = self._get_book(mk["yes_token"])
                cur_mid = yb.midpoint if (yb and yb.midpoint is not None) else safe_float(mk["mid_0"])
                sign = 1.0 if mk["fill_side"] == "BUY" else -1.0
                q = float(mk["shares"])
                reb = safe_float(mk["rebate_usd"])
                if mk.get("edge_5s_usd") is None and age >= 5.0:
                    mk["mid_5s"] = round(cur_mid, 4)
                    mk["edge_5s_usd"] = round(sign * (cur_mid - safe_float(mk["fill_px"])) * q + reb, 6)
                if mk.get("edge_30s_usd") is None and age >= 30.0:
                    mk["mid_30s"] = round(cur_mid, 4)
                    mk["edge_30s_usd"] = round(sign * (cur_mid - safe_float(mk["fill_px"])) * q + reb, 6)
                if mk.get("edge_120s_usd") is None and age >= 120.0:
                    mk["mid_120s"] = round(cur_mid, 4)
                    mk["edge_120s_usd"] = round(sign * (cur_mid - safe_float(mk["fill_px"])) * q + reb, 6)
                    self._finalize_s7_markout(mk, now_f, state_key=reb_key)
                    processed += 1
                else:
                    still_pending.append(mk)
            s7["pending_markouts"] = still_pending

            # Domain B Realized Round-Trip Exit Manager (3c Adverse Stop / 10m Passive Breakeven+Merge Step / 20m Taker Flatten)
            if reb_key in DOMAIN_B_RT_STATE_KEYS:
                rt_open = s7.get("rt_open_positions") or {}
                for mid in list(rt_open.keys()):
                    pos = rt_open.get(mid)
                    if pos is None:
                        continue
                    age = now_f - safe_float(pos.get("entry_ts"), now_f)
                    yb = self._get_book(pos["yes_token"])
                    nb = self._get_book(pos["no_token"]) if pos.get("no_token") else None
                    fill_px = safe_float(pos.get("entry_px"))
                    ent_side = str(pos.get("entry_side") or "BUY")

                    # 1. Adverse stop (>= 3c move against entry) -> immediate L2 taker flatten
                    if yb is not None:
                        if ent_side == "BUY" and yb.best_bid is not None and yb.best_bid <= fill_px - self.domain_b_rt_stop_usd + 1e-6:
                            self._close_domain_b_rt_position(
                                reb_key, pos, exit_kind="TAKER_STOP", exit_reason="ADVERSE_STOP_3C", now_ts=now_f, yb=yb
                            )
                            processed += 1
                            continue
                        if ent_side == "SELL" and yb.best_ask is not None and yb.best_ask >= fill_px + self.domain_b_rt_stop_usd - 1e-6:
                            self._close_domain_b_rt_position(
                                reb_key, pos, exit_kind="TAKER_STOP", exit_reason="ADVERSE_STOP_3C", now_ts=now_f, yb=yb
                            )
                            processed += 1
                            continue

                    # 2. Pre-game sports cutoff (< 90m to start) -> flatten before live in-play risk
                    gs = pos.get("game_start_ts")
                    if pos.get("fee_type") == "sports_fees_v3" and gs is not None and (float(gs) - now_f) < 5400.0:
                        self._close_domain_b_rt_position(
                            reb_key, pos, exit_kind="TAKER_TIMEOUT", exit_reason="SPORTS_PREGAME_CUTOFF", now_ts=now_f, yb=yb
                        )
                        processed += 1
                        continue

                    # 3. Passive breakeven step on BOTH direct & opposing-leg MERGE exit (0 spread + 2x rebates!)
                    # Track 24_B3 uses 2h passive hold (30m breakeven step) vs 20m (10m step) on 18_B1/19_B2.
                    eff_rt_timeout = (
                        self.domain_b3_rt_timeout_sec
                        if reb_key == "b3_passive_merge_pol_sports"
                        else self.domain_b_rt_timeout_sec
                    )
                    eff_be_step = (
                        min(1800.0, 0.5 * eff_rt_timeout)
                        if reb_key == "b3_passive_merge_pol_sports"
                        else (0.5 * eff_rt_timeout)
                    )
                    if age >= eff_be_step:
                        opp_be = round(1.0 - fill_px, 4)
                        if ent_side == "BUY":
                            if yb is not None and (yb.best_bid is None or yb.best_bid < fill_px - 1e-6) and safe_float(pos.get("exit_px")) > fill_px + 1e-6:
                                pos["exit_px"] = round(fill_px, 4)
                                pos["exit_queue_ahead"] = compute_size_at_price(yb.asks, fill_px)
                                pos["stepped_breakeven"] = True
                            if nb is not None and (nb.best_ask is None or nb.best_ask > opp_be + 1e-6) and safe_float(pos.get("opp_exit_px")) < opp_be - 1e-6:
                                pos["opp_exit_px"] = opp_be
                                pos["opp_exit_queue_ahead"] = compute_size_at_price(nb.bids, opp_be)
                                pos["stepped_breakeven"] = True
                        else:
                            if yb is not None and (yb.best_ask is None or yb.best_ask > fill_px + 1e-6) and safe_float(pos.get("exit_px")) < fill_px - 1e-6:
                                pos["exit_px"] = round(fill_px, 4)
                                pos["exit_queue_ahead"] = compute_size_at_price(yb.bids, fill_px)
                                pos["stepped_breakeven"] = True
                            if nb is not None and (nb.best_bid is None or nb.best_bid < opp_be - 1e-6) and safe_float(pos.get("opp_exit_px")) > opp_be + 1e-6:
                                pos["opp_exit_px"] = opp_be
                                pos["opp_exit_queue_ahead"] = compute_size_at_price(nb.asks, opp_be)
                                pos["stepped_breakeven"] = True

                    # 4. Timeout forced taker flatten walking live L2 book with exact Polymarket V2 taker fees
                    if age >= eff_rt_timeout:
                        self._close_domain_b_rt_position(
                            reb_key, pos, exit_kind="TAKER_TIMEOUT", exit_reason="HOLD_TIMEOUT", now_ts=now_f, yb=yb
                        )
                        processed += 1
        return processed

    def _record_s7_virtual_fill(
        self, sq: Mapping[str, Any], *, fill_side: str, fill_px: float, now_ts: float, state_key: str = "s7_maker_rebates"
    ) -> None:
        yb = self._get_book(sq["yes_token"])
        mid_0 = float(yb.midpoint) if (yb and yb.midpoint is not None) else safe_float(sq["quoted_mid"], fill_px)
        q = int(sq["shares"])
        reb = compute_exact_maker_rebate_usd(q, fill_px, sq["fee_rate"], sq["fee_exponent"], sq["rebate_rate"])
        rb_st = self.state[state_key]
        rb_st["pending_markouts"].append({
            "market_id": sq["market_id"], "fee_type": sq["fee_type"], "question": sq["question"],
            "yes_token": sq["yes_token"], "fill_side": fill_side, "fill_px": round(fill_px, 4),
            "mid_0": round(mid_0, 4), "shares": q, "notional_usd": round(q * fill_px, 4),
            "rebate_usd": reb, "fill_ts": now_ts,
            "edge_5s_usd": None, "edge_30s_usd": None, "edge_120s_usd": None,
        })

        # Open Realized Round-Trip Inventory Position on Domain B tracks (`18_B1` & `19_B2`) within dedicated budget
        if state_key in DOMAIN_B_RT_STATE_KEYS:
            rt_open = rb_st.setdefault("rt_open_positions", {})
            mid = str(sq["market_id"])
            collat = round(q * (fill_px if fill_side == "BUY" else (1.0 - fill_px)), 4)
            open_collat = sum(safe_float(p.get("collateral_usd")) for p in rt_open.values())
            if mid not in rt_open and (open_collat + collat) <= self.domain_b_budget_usd + 1e-6:
                tk = yb.tick_size if (yb is not None and yb.tick_size > 0) else 0.01
                no_tok = str(sq.get("no_token") or "")
                nb = self._get_book(no_tok) if no_tok else None
                if fill_side == "BUY":
                    ex_side = "SELL"
                    raw_ex = max(fill_px + tk, float(yb.best_ask)) if (yb is not None and yb.best_ask is not None) else (fill_px + tk)
                    ex_px = round(min(0.999, raw_ex), 4)
                    ex_q = compute_size_at_price(yb.asks, ex_px) if yb is not None else 0.0
                    # Opposing-leg passive MERGE exit: BUY NO @ (1 - ex_px) -> mergePositions = $1.00 ($0 taker fee + 2x rebates!)
                    opp_side = "BUY"
                    opp_px = round(max(0.001, 1.0 - ex_px), 4)
                    if nb is not None and nb.best_ask is not None and opp_px >= nb.best_ask - 1e-6:
                        opp_px = round(max(0.001, float(nb.best_bid)), 4) if nb.best_bid is not None else 0.0
                    if opp_px > round(1.0 - fill_px, 4) + 1e-6:
                        opp_px = 0.0
                    opp_q = compute_size_at_price(nb.bids, opp_px) if (nb is not None and opp_px > 0.0) else 0.0
                else:
                    ex_side = "BUY"
                    raw_ex = min(fill_px - tk, float(yb.best_bid)) if (yb is not None and yb.best_bid is not None) else (fill_px - tk)
                    ex_px = round(max(0.001, raw_ex), 4)
                    ex_q = compute_size_at_price(yb.bids, ex_px) if yb is not None else 0.0
                    # Opposing-leg passive exit on NO: SELL NO @ (1 - ex_px)
                    opp_side = "SELL"
                    opp_px = round(min(0.999, 1.0 - ex_px), 4)
                    if nb is not None and nb.best_bid is not None and opp_px <= nb.best_bid + 1e-6:
                        opp_px = round(min(0.999, float(nb.best_ask)), 4) if nb.best_ask is not None else 0.0
                    if 0.0 < opp_px < round(1.0 - fill_px, 4) - 1e-6:
                        opp_px = 0.0
                    opp_q = compute_size_at_price(nb.asks, opp_px) if (nb is not None and opp_px > 0.0) else 0.0
                rt_open[mid] = {
                    "market_id": mid,
                    "fee_type": str(sq["fee_type"]),
                    "question": str(sq["question"]),
                    "yes_token": str(sq["yes_token"]),
                    "no_token": no_tok,
                    "entry_side": fill_side,
                    "entry_px": round(fill_px, 4),
                    "exit_side": ex_side,
                    "exit_px": ex_px,
                    "exit_queue_ahead": ex_q,
                    "opp_exit_side": opp_side,
                    "opp_exit_px": opp_px,
                    "opp_exit_queue_ahead": opp_q,
                    "shares": q,
                    "collateral_usd": collat,
                    "fee_rate": safe_float(sq.get("fee_rate")),
                    "fee_exponent": safe_float(sq.get("fee_exponent"), 1.0),
                    "rebate_rate": safe_float(sq.get("rebate_rate")),
                    "entry_rebate_usd": reb,
                    "game_start_ts": sq.get("game_start_ts"),
                    "entry_ts": now_ts,
                    "stepped_breakeven": False,
                }

    def _close_domain_b_rt_position(
        self,
        state_key: str,
        pos: Mapping[str, Any],
        *,
        exit_kind: str,
        exit_reason: str,
        now_ts: float,
        yb: Optional[V8NormalizedBook],
    ) -> None:
        rb_st = self.state[state_key]
        mid = str(pos["market_id"])
        rb_st.get("rt_open_positions", {}).pop(mid, None)

        q = int(pos["shares"])
        ent_side = str(pos["entry_side"])
        ent_px = safe_float(pos["entry_px"])
        ent_reb = safe_float(pos["entry_rebate_usd"])
        f_rate = safe_float(pos["fee_rate"])
        f_exp = safe_float(pos.get("fee_exponent"), 1.0)
        r_rate = safe_float(pos["rebate_rate"])

        exit_reb = 0.0
        taker_fee = 0.0
        if exit_kind == "MAKER_EXIT":
            ex_px = safe_float(pos["exit_px"])
            exit_reb = compute_exact_maker_rebate_usd(q, ex_px, f_rate, f_exp, r_rate)
            gross_diff = ((ex_px - ent_px) * q) if ent_side == "BUY" else ((ent_px - ex_px) * q)
            pnl_usd = round(gross_diff + ent_reb + exit_reb, 6)
            rb_st["rt_maker_exits"] = int(rb_st.get("rt_maker_exits", 0)) + 1
        elif exit_kind == "MAKER_MERGE_EXIT":
            opp_px = safe_float(pos.get("opp_exit_px"))
            ex_px = round(1.0 - opp_px, 4)
            exit_reb = compute_exact_maker_rebate_usd(q, opp_px, f_rate, f_exp, r_rate)
            if ent_side == "BUY":
                # Complete-set mergePositions(YES @ ent_px + NO @ opp_px -> $1.00) with $0 taker fee + 2x rebates!
                gross_diff = (1.0 - ent_px - opp_px) * q
            else:
                gross_diff = (opp_px - (1.0 - ent_px)) * q
            pnl_usd = round(gross_diff + ent_reb + exit_reb, 6)
            rb_st["rt_maker_exits"] = int(rb_st.get("rt_maker_exits", 0)) + 1
            rb_st["rt_merge_exits"] = int(rb_st.get("rt_merge_exits", 0)) + 1
        else:
            fspec = FeeScheduleSpec(
                fee_type=str(pos.get("fee_type") or "politics_elections_fees"),
                fees_enabled=(f_rate > 0.0),
                rate=f_rate,
                exponent=f_exp,
                rebate_rate=r_rate,
            )
            if ent_side == "BUY":
                unw = walk_l2_sell_proceeds_for_shares(yb, float(q), fspec) if yb is not None else None
                if unw is not None:
                    net_proc, taker_fee = float(unw[0]), float(unw[1])
                else:
                    net_proc, taker_fee = max(0.005, ent_px - 0.05) * q, 0.0
                ex_px = net_proc / max(1, q)
                pnl_usd = round((net_proc - ent_px * q) + ent_reb, 6)
            else:
                unw = walk_l2_buy_cost_for_net_shares(yb, float(q), fspec) if yb is not None else None
                if unw is not None:
                    tot_cost, taker_fee = float(unw[0]), float(unw[2])
                else:
                    tot_cost, taker_fee = min(0.995, ent_px + 0.05) * q, 0.0
                ex_px = tot_cost / max(1, q)
                pnl_usd = round((ent_px * q - tot_cost) + ent_reb, 6)
            if exit_kind == "TAKER_STOP":
                rb_st["rt_taker_stop_exits"] = int(rb_st.get("rt_taker_stop_exits", 0)) + 1
            else:
                rb_st["rt_taker_timeout_exits"] = int(rb_st.get("rt_taker_timeout_exits", 0)) + 1

        tot_reb = round(ent_reb + exit_reb, 6)
        rb_st["rt_closed_trades"] = int(rb_st.get("rt_closed_trades", 0)) + 1
        rb_st["rt_realized_pnl_usd"] = round(safe_float(rb_st.get("rt_realized_pnl_usd")) + pnl_usd, 6)
        rb_st["rt_total_rebates_usd"] = round(safe_float(rb_st.get("rt_total_rebates_usd")) + tot_reb, 6)
        rb_st["rt_total_taker_fees_usd"] = round(safe_float(rb_st.get("rt_total_taker_fees_usd")) + taker_fee, 6)
        if pnl_usd >= 0.0:
            rb_st["rt_gross_wins_usd"] = round(safe_float(rb_st.get("rt_gross_wins_usd")) + pnl_usd, 6)
        else:
            rb_st["rt_gross_losses_usd"] = round(safe_float(rb_st.get("rt_gross_losses_usd")) + abs(pnl_usd), 6)
            rb_st["rt_max_single_loss_usd"] = round(
                max(safe_float(rb_st.get("rt_max_single_loss_usd")), abs(pnl_usd)), 6
            )

        ft = str(pos["fee_type"])
        rt_bf = rb_st.setdefault("rt_by_fee_type", {}).setdefault(ft, {
            "closed": 0, "maker_exits": 0, "taker_exits": 0, "pnl_usd": 0.0, "rebates_usd": 0.0, "taker_fees_usd": 0.0
        })
        rt_bf["closed"] += 1
        if exit_kind in {"MAKER_EXIT", "MAKER_MERGE_EXIT"}:
            rt_bf["maker_exits"] += 1
        else:
            rt_bf["taker_exits"] += 1
        rt_bf["pnl_usd"] = round(rt_bf["pnl_usd"] + pnl_usd, 6)
        rt_bf["rebates_usd"] = round(rt_bf["rebates_usd"] + tot_reb, 6)
        rt_bf["taker_fees_usd"] = round(rt_bf["taker_fees_usd"] + taker_fee, 6)

        ev_type = (
            "B3_ROUNDTRIP_CLOSE"
            if state_key == "b3_passive_merge_pol_sports"
            else ("B1_ROUNDTRIP_CLOSE" if state_key == "b1_rebate_pol_sports" else "B2_ROUNDTRIP_CLOSE")
        )
        self._append_jsonl(self.events_path, {
            "ts": round(now_ts, 3),
            "type": ev_type,
            "market_id": mid,
            "fee_type": ft,
            "entry_side": ent_side,
            "shares": q,
            "entry_px": ent_px,
            "exit_px": round(ex_px, 4),
            "exit_kind": exit_kind,
            "exit_reason": exit_reason,
            "hold_sec": round(max(0.0, now_ts - safe_float(pos.get("entry_ts"), now_ts)), 2),
            "entry_rebate_usd": ent_reb,
            "exit_rebate_usd": exit_reb,
            "taker_fee_usd": round(taker_fee, 6),
            "pnl_usd": pnl_usd,
            "question": str(pos.get("question") or "")[:60],
        })

    def _finalize_s7_markout(
        self, mk: Mapping[str, Any], now_ts: float, *, state_key: str = "s7_maker_rebates"
    ) -> None:
        s7 = self.state[state_key]
        e5, e30, e120 = safe_float(mk["edge_5s_usd"]), safe_float(mk["edge_30s_usd"]), safe_float(mk["edge_120s_usd"])
        reb, notional = safe_float(mk["rebate_usd"]), safe_float(mk["notional_usd"])
        s7["completed_fills"] = int(s7.get("completed_fills", 0)) + 1
        s7["filled_notional_usd"] = round(safe_float(s7["filled_notional_usd"]) + notional, 4)
        s7["total_rebates_usd"] = round(safe_float(s7["total_rebates_usd"]) + reb, 6)
        s7["total_edge_5s_usd"] = round(safe_float(s7["total_edge_5s_usd"]) + e5, 6)
        s7["total_edge_30s_usd"] = round(safe_float(s7["total_edge_30s_usd"]) + e30, 6)
        s7["total_edge_120s_usd"] = round(safe_float(s7["total_edge_120s_usd"]) + e120, 6)
        if e30 >= 0.0:
            s7["gross_wins_30s_usd"] = round(safe_float(s7["gross_wins_30s_usd"]) + e30, 6)
        else:
            s7["gross_losses_30s_usd"] = round(safe_float(s7["gross_losses_30s_usd"]) + abs(e30), 6)

        ft = str(mk["fee_type"])
        bf = s7["by_fee_type"].setdefault(ft, {
            "fills": 0, "shares": 0, "notional_usd": 0.0, "rebates_usd": 0.0,
            "edge_5s_usd": 0.0, "edge_30s_usd": 0.0, "edge_120s_usd": 0.0,
        })
        bf["fills"] += 1
        bf["shares"] += int(mk["shares"])
        bf["notional_usd"] = round(bf["notional_usd"] + notional, 4)
        bf["rebates_usd"] = round(bf["rebates_usd"] + reb, 6)
        bf["edge_5s_usd"] = round(bf["edge_5s_usd"] + e5, 6)
        bf["edge_30s_usd"] = round(bf["edge_30s_usd"] + e30, 6)
        bf["edge_120s_usd"] = round(bf["edge_120s_usd"] + e120, 6)
        ev_map = {
            "s7_maker_rebates": "S7_MARKOUT_COMPLETE",
            "q3_edge_rebate_maker": "Q3_MARKOUT_COMPLETE",
            "b1_rebate_pol_sports": "B1_MARKOUT_COMPLETE",
            "b2_obi_pol_sports": "B2_MARKOUT_COMPLETE",
            "b3_passive_merge_pol_sports": "B3_MARKOUT_COMPLETE",
        }
        ev_type = ev_map.get(state_key, "REBATE_MARKOUT_COMPLETE")
        self._append_jsonl(self.events_path, {"ts": round(now_ts, 3), "type": ev_type, **mk})

    # ------------------------------------------------------------------
    # Pre-Fill Shock Shield, WS Outage Dead-Man Guard & 1-Minute Accrual
    # ------------------------------------------------------------------

    def handle_ws_outage_guard(self, now_ts: Optional[float] = None) -> int:
        """
        Matches live production WS dead-man protection: if the live market WS stream stays
        disconnected for >= `ws_outage_pull_sec` (default 10s), cleanly pull resting virtual
        quotes (forgoing rewards during the outage rather than absorbing artificial blind-window
        reconnect sweeps) while keeping `desired_ws_tokens` & `metas` intact for fast re-arm.
        """
        if self.ws_connected or not self.ws_ever_connected or self.ws_disconnected_since is None:
            return 0
        if self._ws_pulled_for_current_outage:
            return 0
        now_f = float(time.time() if now_ts is None else now_ts)
        outage_sec = now_f - self.ws_disconnected_since
        if outage_sec < self.ws_outage_pull_sec:
            return 0

        pulled_lp = 0
        pulled_reb = 0
        for pid in LP_PORTFOLIO_IDS:
            p_st = self.state["portfolios"][pid]
            n_act = len(p_st["active_slots"])
            if n_act > 0:
                p_st["active_slots"].clear()
                p_st["ws_outage_cancels"] = int(p_st.get("ws_outage_cancels", 0)) + n_act
                pulled_lp += n_act
        for reb_key in ALL_REBATE_STATE_KEYS:
            rb_st = self.state.get(reb_key)
            if isinstance(rb_st, dict) and rb_st.get("active_quotes"):
                pulled_reb += len(rb_st["active_quotes"])
                rb_st["active_quotes"].clear()

        self._ws_pulled_for_current_outage = True
        self.state["ws_outage_pulls"] = int(self.state.get("ws_outage_pulls", 0)) + 1
        logger.warning(
            f"[SHADOW-WS] Outage >= {self.ws_outage_pull_sec:.1f}s ({outage_sec:.1f}s): "
            f"pulled {pulled_lp} LP slots & {pulled_reb} rebate quotes until WS recovers."
        )
        self._append_jsonl(self.events_path, {
            "ts": round(now_f, 3),
            "type": "WS_OUTAGE_PULL",
            "outage_sec": round(outage_sec, 2),
            "pulled_lp_slots": pulled_lp,
            "pulled_rebate_quotes": pulled_reb,
        })
        return pulled_lp + pulled_reb

    def run_prefill_shock_shield(self, now_ts: Optional[float] = None) -> int:
        now_f = float(time.time() if now_ts is None else now_ts)
        cancels = 0
        wx_blackout = is_weather_nwp_blackout(now_f)
        for pid in LP_PORTFOLIO_IDS:
            p_st = self.state["portfolios"][pid]
            active = p_st["active_slots"]
            for mid in list(active.keys()):
                sl = active[mid]
                # 0. Weather NWP model-release blackout guard (+/-20m around 04:30/10:30/16:30/22:30 UTC)
                if pid == "9_S9_WEATHER_WINDOW" and wx_blackout:
                    del active[mid]
                    p_st["weather_blackout_cancels"] = int(p_st.get("weather_blackout_cancels", 0)) + 1
                    cancels += 1
                    continue
                # 0B. PCL-063 Scheduled macro/expiry/pre-event/intraday-vol catalyst quote-puller (`28_A8`)
                if pid in CATALYST_PULLER_PORTFOLIO_IDS:
                    _meta_cp = self.metas.get(mid, {})
                    _pull_cp, _ = evaluate_lp2a_catalyst_pull_window(
                        str(_meta_cp.get("question") or sl.get("question") or ""),
                        str(_meta_cp.get("slug") or ""),
                        str(_meta_cp.get("description") or ""),
                        now_ts=now_f,
                        end_ts=_meta_cp.get("end_ts"),
                        game_start_ts=_meta_cp.get("game_start_ts"),
                        one_hour_price_change=_meta_cp.get("one_hour_price_change"),
                        one_day_price_change=_meta_cp.get("one_day_price_change"),
                    )
                    if _pull_cp:
                        del active[mid]
                        p_st["catalyst_pull_cancels"] = int(p_st.get("catalyst_pull_cancels", 0)) + 1
                        p_st["cooldown_until"][mid] = now_f + 300.0
                        cancels += 1
                        continue
                st_y = self.books.get(sl["yes_token"])
                st_n = self.books.get(sl["no_token"])
                if st_y is None or st_n is None:
                    continue
                yb, nb = st_y.to_v8_book(), st_n.to_v8_book()
                _, adj_m = compute_adjusted_midpoint(yb, sl["rewards_min_size"], st_y.last_trade_price)
                if adj_m is None:
                    continue
                if sl["mode"] == "SINGLE_SIDED" and (adj_m <= 0.110 or adj_m >= 0.890):
                    del active[mid]
                    p_st["cliff_cancels"] = int(p_st.get("cliff_cancels", 0)) + 1
                    p_st["cooldown_until"][mid] = now_f + 600.0
                    cancels += 1
                    continue
                if sl["mode"] == "LP_2B_TAIL":
                    continue
                cur_w3 = (
                    compute_wall_3c(yb if sl["single_side"] == "YES" else nb)
                    if sl["mode"] == "SINGLE_SIDED"
                    else min(compute_wall_3c(yb), compute_wall_3c(nb))
                )
                ent_w3 = safe_float(sl.get("entry_wall_3c"), cur_w3)
                ent_mid = safe_float(sl.get("entry_midpoint"), adj_m)
                if (ent_w3 > 50.0 and cur_w3 < ent_w3 * 0.60) or abs(adj_m - ent_mid) >= 0.020:
                    del active[mid]
                    p_st["prefill_shock_cancels"] = int(p_st.get("prefill_shock_cancels", 0)) + 1
                    p_st["cooldown_until"][mid] = now_f + 300.0
                    cancels += 1
                    continue
                if pid in VACUUM_SAFE_PORTFOLIO_IDS and sl["mode"] == "DUAL_BUY":
                    _mhist = [
                        [float(p[0]), float(p[1])]
                        for p in (sl.get("mid_1h_hist") or [])
                        if isinstance(p, (list, tuple)) and len(p) >= 2 and (now_f - float(p[0])) <= 3600.0
                    ]
                    if not _mhist or abs(adj_m - _mhist[-1][1]) >= 1e-4 or (now_f - _mhist[-1][0]) >= 30.0:
                        _mhist.append([round(now_f, 3), round(adj_m, 6)])
                        if len(_mhist) > 180:
                            _mhist = _mhist[-180:]
                    sl["mid_1h_hist"] = _mhist
                    _roll_1h_sh = round(max(p[1] for p in _mhist) - min(p[1] for p in _mhist), 6) if len(_mhist) >= 2 else None
                    _meta_sh = self.metas.get(mid, {})
                    _fs_sh = _fee_spec_from_meta(_meta_sh)
                    _ok_bs_sh, _, _met_bs_sh = evaluate_lp2a_inventory_bleed_shield(
                        yb,
                        nb,
                        bid_yes_px=safe_float(sl.get("bid_yes_px")),
                        bid_no_px=safe_float(sl.get("bid_no_px")),
                        shares=float(sl.get("shares") or 20),
                        fee_spec=_fs_sh,
                        neg_risk=bool(_meta_sh.get("neg_risk", False)),
                        volume_24hr=(safe_float(_meta_sh.get("volume_24hr")) if _meta_sh.get("volume_24hr") is not None else None),
                        volume_1wk=(safe_float(_meta_sh.get("volume_1wk")) if _meta_sh.get("volume_1wk") is not None else None),
                        market_liquidity_usd=(safe_float(_meta_sh.get("liquidity_usd")) if _meta_sh.get("liquidity_usd") is not None else None),
                        one_hour_price_change=_meta_sh.get("one_hour_price_change"),
                        one_day_price_change=_meta_sh.get("one_day_price_change"),
                        one_week_price_change=_meta_sh.get("one_week_price_change"),
                        rolling_1h_mid_range=_roll_1h_sh,
                        is_l1_join=(int(sl.get("behind_l1", 1)) == 0),
                        for_entry=False,
                    )
                    _cur_ah_sh = safe_float(_met_bs_sh.get("min_ahead_sh"))
                    _ent_ah_sh = safe_float(sl.get("entry_ahead_shares"))
                    if (not _ok_bs_sh) or (_ent_ah_sh >= 80.0 and _cur_ah_sh + 1e-6 < 0.40 * _ent_ah_sh):
                        del active[mid]
                        p_st["prefill_shock_cancels"] = int(p_st.get("prefill_shock_cancels", 0)) + 1
                        p_st["cooldown_until"][mid] = now_f + 1800.0
                        cancels += 1
                        continue
                # Fixed Behind-L1 `v8_lp_2a_enable_quad_recenter` (120s cooldown, >= 40sh ahead intact!)
                if pid in RECENTER_PORTFOLIO_IDS and sl["mode"] in {"DUAL_BUY", "SINGLE_SIDED"}:
                    self._maybe_recenter_behind_l1_slot(p_st, sl, yb, nb, adj_m, now_f)

        # Domain B One-Sided OBI Pre-Cancel Shields (`15_Q3` & `19_B2`): 50% Cushion-Decay or OBI-Flip
        for obi_key, flip_thr in (("q3_edge_rebate_maker", 0.15), ("b2_obi_pol_sports", 0.10)):
            q3 = self.state.get(obi_key)
            if isinstance(q3, dict):
                q3_act = q3.get("active_quotes") or {}
                for mid in list(q3_act.keys()):
                    sq = q3_act[mid]
                    yb = self._get_book(sq["yes_token"])
                    if yb is None:
                        continue
                    obi, b3, a3 = compute_book_obi_3c(yb)
                    q_side = str(sq.get("quote_side") or "")
                    ent_cush = safe_float(sq.get("entry_cushion_shares"), 0.0)
                    cur_cush = b3 if q_side == "BUY" else a3
                    obi_flipped = (q_side == "BUY" and obi < flip_thr) or (q_side == "SELL" and obi > -flip_thr)
                    if obi_flipped or (ent_cush > 20.0 and cur_cush < ent_cush * 0.50):
                        del q3_act[mid]
                        q3["shield_cancels"] = int(q3.get("shield_cancels", 0)) + 1
                        cancels += 1

        # Domain B Shielded Two-Sided L1 (`18_B1` & `24_B3`): 50% Cushion-Collapse or >= 2c Mid-Jump
        for sh_key in ("b1_rebate_pol_sports", "b3_passive_merge_pol_sports"):
            b1 = self.state.get(sh_key)
            if isinstance(b1, dict):
                b1_act = b1.get("active_quotes") or {}
                for mid in list(b1_act.keys()):
                    sq = b1_act[mid]
                    yb = self._get_book(sq["yes_token"])
                    if yb is None or yb.midpoint is None:
                        continue
                    _, b3, a3 = compute_book_obi_3c(yb)
                    eb = safe_float(sq.get("entry_bid_cush"), 0.0)
                    ea = safe_float(sq.get("entry_ask_cush"), 0.0)
                    q_mid = safe_float(sq.get("quoted_mid"), float(yb.midpoint))
                    cush_drop = (eb > 20.0 and b3 < eb * 0.50) or (ea > 20.0 and a3 < ea * 0.50)
                    if cush_drop or abs(float(yb.midpoint) - q_mid) >= 0.020:
                        del b1_act[mid]
                        b1["shield_cancels"] = int(b1.get("shield_cancels", 0)) + 1
                        cancels += 1
        return cancels

    def _maybe_recenter_behind_l1_slot(
        self,
        p_st: Dict[str, Any],
        sl: Dict[str, Any],
        yb: V8NormalizedBook,
        nb: V8NormalizedBook,
        adj_m: float,
        now_ts: float,
    ) -> bool:
        """
        Fixed behind-L1 `v8_lp_2a_enable_quad_recenter`:
          When slow drift drops quadratic spread efficiency `((v - s) / v)^2 < 0.45`,
          re-centers resting quote 1 tick behind L1 ONLY if queue armor (`>= max(40, 1.5*min_sz)` ahead)
          remains intact and efficiency improves meaningfully (`0` Relayer calls in `DUAL_BUY`).
        """
        if int(sl.get("behind_l1", 1)) < 1:
            return False
        if (now_ts - safe_float(sl.get("last_recenter_ts"), safe_float(sl.get("entry_ts")))) < 120.0:
            return False
        v = safe_float(sl.get("rewards_max_spread_cents"), 3.5) / 100.0
        min_sz = safe_float(sl.get("rewards_min_size"), 20.0)
        if v <= 0.0:
            return False
        req_ah = max(40.0, 1.5 * min_sz)

        if sl["mode"] == "SINGLE_SIDED":
            side = str(sl.get("single_side") or "")
            bk = yb if side == "YES" else nb
            side_m = adj_m if side == "YES" else (1.0 - adj_m)
            cur_px = safe_float(sl["bid_yes_px"] if side == "YES" else sl["bid_no_px"])
            if bk.best_bid is None or cur_px <= 0.0:
                return False
            cur_eff = max(0.0, (v - abs(side_m - cur_px)) / v) ** 2
            if cur_eff >= 0.45:
                return False
            tk = bk.tick_size if bk.tick_size > 0 else 0.01
            new_px = round(math.floor((float(bk.best_bid) - max(tk, 0.003) + 1e-9) / tk) * tk, 4)
            if abs(new_px - cur_px) < 1e-5 or new_px < 0.05 or new_px >= float(bk.best_bid) - 1e-9:
                return False
            if compute_ahead_shares(bk, new_px) < req_ah:
                return False
            new_eff = max(0.0, (v - abs(side_m - new_px)) / v) ** 2
            if new_eff < 0.25 or new_eff < max(cur_eff + 0.12, cur_eff * 1.40):
                return False
            if side == "YES":
                sl["bid_yes_px"] = new_px
                sl["yes_queue_ahead"] = compute_size_at_price(yb.bids, new_px)
            else:
                sl["bid_no_px"] = new_px
                sl["no_queue_ahead"] = compute_size_at_price(nb.bids, new_px)
            sl["entry_midpoint"] = adj_m
            sl["last_recenter_ts"] = now_ts
            p_st["quad_recenters"] = int(p_st.get("quad_recenters", 0)) + 1
            return True

        # DUAL_BUY behind-L1 recenter
        if yb.best_bid is None or nb.best_bid is None:
            return False
        cur_by, cur_bn = safe_float(sl.get("bid_yes_px")), safe_float(sl.get("bid_no_px"))
        if cur_by <= 0.0 or cur_bn <= 0.0:
            return False
        eff_y = max(0.0, (v - abs(adj_m - cur_by)) / v) ** 2
        eff_n = max(0.0, (v - abs((1.0 - cur_bn) - adj_m)) / v) ** 2
        cur_eff = min(eff_y, eff_n)
        if cur_eff >= 0.45:
            return False
        tk_y = yb.tick_size if yb.tick_size > 0 else 0.01
        tk_n = nb.tick_size if nb.tick_size > 0 else 0.01
        new_by = round(math.floor((float(yb.best_bid) - max(tk_y, 0.003) + 1e-9) / tk_y) * tk_y, 4)
        new_bn = round(math.floor((float(nb.best_bid) - max(tk_n, 0.003) + 1e-9) / tk_n) * tk_n, 4)
        if (abs(new_by - cur_by) < 1e-5 and abs(new_bn - cur_bn) < 1e-5):
            return False
        if new_by <= 0.05 or new_bn <= 0.05 or (new_by + new_bn) > 0.985:
            return False
        if compute_ahead_shares(yb, new_by) < req_ah or compute_ahead_shares(nb, new_bn) < req_ah:
            return False
        new_eff = min(
            max(0.0, (v - abs(adj_m - new_by)) / v) ** 2,
            max(0.0, (v - abs((1.0 - new_bn) - adj_m)) / v) ** 2,
        )
        if new_eff < 0.25 or new_eff < max(cur_eff + 0.12, cur_eff * 1.40):
            return False
        sl["bid_yes_px"] = new_by
        sl["bid_no_px"] = new_bn
        sl["yes_queue_ahead"] = compute_size_at_price(yb.bids, new_by)
        sl["no_queue_ahead"] = compute_size_at_price(nb.bids, new_bn)
        sl["entry_midpoint"] = adj_m
        sl["last_recenter_ts"] = now_ts
        p_st["quad_recenters"] = int(p_st.get("quad_recenters", 0)) + 1
        return True

    def score_one_minute_tick(self, now_ts: Optional[float] = None) -> Dict[str, float]:
        now_f = float(time.time() if now_ts is None else now_ts)
        dk = self._utc_day(now_f)
        tick_summary: Dict[str, float] = {}
        for pid in LP_PORTFOLIO_IDS:
            p_st = self.state["portfolios"][pid]
            p_st["minutes_scored"] = int(p_st.get("minutes_scored", 0)) + 1
            min_gross = 0.0
            min_hold = 0.0
            min_leg = 0.0
            for sl in p_st["active_slots"].values():
                sl["minutes_held"] = int(sl.get("minutes_held", 0)) + 1
                st_y = self.books.get(sl["yes_token"])
                st_n = self.books.get(sl["no_token"])
                if st_y is None:
                    continue
                yb = st_y.to_v8_book()
                min_sz = safe_float(sl["rewards_min_size"], 20.0)
                v = safe_float(sl["rewards_max_spread_cents"], 3.5) / 100.0
                _, adj_m = compute_adjusted_midpoint(yb, min_sz, st_y.last_trade_price)
                if adj_m is None or v <= 0.0:
                    p_st["zero_score_minutes"] = int(p_st.get("zero_score_minutes", 0)) + 1
                    continue
                mode = str(sl["mode"])
                qy = float(sl.get("shares_yes", sl["shares"]))
                qn = float(sl.get("shares_no", sl["shares"]))

                if mode == "LP_2B_TAIL":
                    w_side = str(sl.get("winner_side") or "YES")
                    w_m = adj_m if w_side == "YES" else (1.0 - adj_m)
                    b_px = safe_float(sl["bid_yes_px"] if w_side == "YES" else sl["bid_no_px"])
                    a_px = safe_float(sl["ask_yes_px"] if w_side == "YES" else sl["ask_no_px"])
                    sc_1 = compute_polymarket_quadratic_spread_score(abs(w_m - b_px), v, float(sl["shares"]), min_sz)
                    sc_2 = compute_polymarket_quadratic_spread_score(abs(a_px - w_m), v, float(sl["shares"]), min_sz)
                    qm = compute_polymarket_q_min(sc_1, sc_2, w_m)
                    w_bk = yb if w_side == "YES" else (st_n.to_v8_book() if st_n else yb)
                    tight_ub, leg_ub = compute_tightened_pool_ub(w_bk, v, w_m, min_sz)
                else:
                    by_px, bn_px = safe_float(sl["bid_yes_px"]), safe_float(sl["bid_no_px"])
                    sc_1 = compute_polymarket_quadratic_spread_score(abs(adj_m - by_px), v, qy, min_sz) if (by_px > 0 and qy > 0) else 0.0
                    sc_2 = compute_polymarket_quadratic_spread_score(abs((1.0 - bn_px) - adj_m), v, qn, min_sz) if (bn_px > 0 and qn > 0) else 0.0
                    qm = compute_polymarket_q_min(sc_1, sc_2, adj_m, single_sided_divisor=3.0)
                    tight_ub, leg_ub = compute_tightened_pool_ub(yb, v, adj_m, min_sz)

                # Holding Rewards (4.0% APY on held complete-set / held winner inventory!)
                if bool(sl.get("holding_rewards_enabled")) and mode in {"SPLIT_SELL_HOLD", "LP_2B_TAIL"}:
                    held_val = float(sl["shares"]) * (1.0 if mode == "SPLIT_SELL_HOLD" else safe_float(sl.get("basis_px"), 0.99))
                    h_min = held_val * HOLDING_REWARDS_APY / 525_600.0
                    min_hold += h_min
                    sl["accrued_holding_usd"] = round(safe_float(sl.get("accrued_holding_usd")) + h_min, 6)

                if qm <= 0.0:
                    p_st["zero_score_minutes"] = int(p_st.get("zero_score_minutes", 0)) + 1
                    continue
                pool_min = safe_float(sl["daily_pool_usd"]) / 1440.0
                r_tight = pool_min * (qm / max(qm, tight_ub + qm))
                r_leg = pool_min * (qm / max(qm, leg_ub + qm))
                min_gross += r_tight
                min_leg += r_leg
                sl["accrued_gross_usd"] = round(safe_float(sl.get("accrued_gross_usd")) + r_tight, 6)

            tot_min_g = min_gross + min_hold
            p_st["gross_reward_usd"] = round(safe_float(p_st["gross_reward_usd"]) + tot_min_g, 6)
            p_st["gross_holding_usd"] = round(safe_float(p_st.get("gross_holding_usd")) + min_hold, 6)
            p_st["gross_reward_legacy_ub_usd"] = round(safe_float(p_st["gross_reward_legacy_ub_usd"]) + min_leg + min_hold, 6)
            p_st["daily_gross_by_utc_date"][dk] = round(safe_float(p_st["daily_gross_by_utc_date"].get(dk)) + tot_min_g, 6)
            p_st["daily_net_by_utc_date"][dk] = round(
                p_st["daily_gross_by_utc_date"][dk] + safe_float(p_st["daily_scratch_by_utc_date"].get(dk)), 6
            )
            tick_summary[pid] = round(tot_min_g * 1440.0, 3)

        if not self._ws_pulled_for_current_outage:
            for reb_key in DOMAIN_B_RT_STATE_KEYS:
                rb_st = self.state.get(reb_key)
                if isinstance(rb_st, dict):
                    rb_st["rt_minutes_active"] = int(rb_st.get("rt_minutes_active", 0)) + 1

        self.last_minute_tick_ts = now_f
        self._append_jsonl(self.minutes_path, {
            "ts": round(now_f, 1),
            "ws_connected": self.ws_connected,
            "ws_rx": self.ws_rx_count,
            "ws_trades": self.ws_trade_prints,
            "run_rate_gross_usd_day": tick_summary,
        })
        return tick_summary

    # ------------------------------------------------------------------
    # Live Scoreboard Renderer (Markdown + Terminal Print)
    # ------------------------------------------------------------------

    def render_scoreboard_markdown(self, now_ts: Optional[float] = None) -> str:
        now_f = float(time.time() if now_ts is None else now_ts)
        up_h = max(1e-4, (now_f - safe_float(self.state.get("started_ts"), now_f)) / 3600.0)
        now_iso = datetime.fromtimestamp(now_f, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

        ctrl = self.state["portfolios"]["0_CONTROL_V125"]
        ctrl_mins = max(1, int(ctrl.get("minutes_scored", 0)))
        ctrl_net = safe_float(ctrl["gross_reward_usd"]) + safe_float(ctrl["realized_scratch_pnl_usd"])
        ctrl_rate = (ctrl_net / ctrl_mins) * 1440.0
        calib_ratio, calib_days, calib_src = compute_empirical_lp_calibration_ratio(
            ctrl, self.lp_rewards_ledger_path, started_ts=safe_float(self.state.get("started_ts"))
        )

        ws_disc = int(self.state.get("ws_disconnects", 0))
        ws_pulls = int(self.state.get("ws_outage_pulls", 0))
        offpeak_lbl = "OFFPEAK/WKND" if is_offpeak_or_weekend_utc(now_f) else "US_WEEKDAY"
        lines = [
            "# Dominus 24/7 Shadow Rewards Arena — Live 27-Track Realistic 3–5%+ Mode Scoreboard",
            "",
            f"**Updated:** `{now_iso}` | **Uptime:** `{up_h:.2f}h` | **Virtual NAV:** `${self.nav_usd:.2f}` (`75%` = `${self.nav_usd*0.75:.2f}` LP Budget) | **Live LP Calibration:** `{calib_ratio:.2f}x` (`{calib_src}`) | **Regime:** `{offpeak_lbl}` | **WS Connected:** `{self.ws_connected}` (`{self.ws_rx_count:,}` WS frames, `{self.ws_trade_prints:,}` trade prints, `{len(self.desired_ws_tokens)}` live tokens, `{ws_disc}` disc / `{ws_pulls}` outage pulls) | **Prod Impact:** `ZERO`",
            "",
            "## 1. Domain A — Passive Liquidity Rewards (`LP_2A`) Tracks vs Exact `v12.5` Control",
            "",
            "| Track | Active Slots (`$`) | Mins | Accrued Gross | Realized Scratch | **Raw Run-Rate (`$/d`)** | **Calib Net (`$/d` / `%/d`)** | **Delta vs Control** | Fills (`1L/2L`) | Cancels (`Shk/Clf/Wx`) | `Rec/Up` | Max Loss | 72h Gate |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
        for pid in LP_PORTFOLIO_IDS:
            p = self.state["portfolios"][pid]
            mins = max(1, int(p.get("minutes_scored", 0)))
            gr = safe_float(p["gross_reward_usd"])
            sc = safe_float(p["realized_scratch_pnl_usd"])
            nt = gr + sc
            rr_net = (nt / mins) * 1440.0
            cal_nt = gr * calib_ratio + sc
            cal_rr = (cal_nt / mins) * 1440.0
            cal_pct = (cal_rr / max(1.0, self.nav_usd)) * 100.0
            delta = rr_net - ctrl_rate
            d_str = "CONTROL" if pid == "0_CONTROL_V125" else f"`{delta:+.2f}/d`"
            n_sl = len(p["active_slots"])
            al_u = sum(safe_float(s.get("allocated_usd")) for s in p["active_slots"].values())
            scr_pct = (abs(min(0.0, sc)) / max(1e-6, gr)) if gr > 0 else 0.0
            max_l = safe_float(p.get("max_single_scratch_loss_usd"))
            if mins < 4320:
                gate = f"COLLECTING (`{mins/60.0:.1f}h/72h`)"
            elif pid == "0_CONTROL_V125":
                gate = "BASELINE"
            elif rr_net >= ctrl_rate * 1.15 and scr_pct < 0.30 and max_l <= 1.50:
                gate = "**PASS**"
            else:
                gate = "FAIL"
            canc = f"{p.get('prefill_shock_cancels',0)}/{p.get('cliff_cancels',0)}/{p.get('weather_blackout_cancels',0)}"
            rec_up = f"{p.get('quad_recenters',0)}/{p.get('dynamic_upsizes',0)}"
            lines.append(
                f"| `{pid}` | `{n_sl}` (`${al_u:.0f}`) | `{p.get('minutes_scored', 0)}` | `${gr:.4f}` | `${sc:+.4f}` | `${rr_net:.2f}/d` | **`${cal_rr:+.2f}/d` (`{cal_pct:+.2f}%`)** | {d_str} | `{p['fills_1leg']}/{p['fills_2leg_merge']}` | `{canc}` | `{rec_up}` | `${max_l:.2f}` | {gate} |"
            )

        # Passive-merge recovery diagnostic line for 20_A3, 26_COMBINED, 27_A7, and 28_A8
        rec_notes = []
        for rpid in ("20_A3_PASSIVE_MERGE_RECOVERY", "26_COMBINED_LP_STACK", "27_A7_ZERO_BLEED_SHIELD", "28_A8_WIDE_5C_CATALYST_PULLER"):
            rp = self.state["portfolios"][rpid]
            rec_notes.append(
                f"`{rpid}`: opened=`{rp.get('passive_recoveries_opened',0)}` open=`{len(rp.get('passive_recoveries') or {})}` "
                f"merged=`{rp.get('passive_recoveries_merged',0)}` maker=`{rp.get('passive_recoveries_maker_exited',0)}` "
                f"taker_stop=`{rp.get('passive_recoveries_taker_stopped',0)}`"
            )
        lines.extend(["", f"- **Passive-Merge Recovery Telemetry:** {' | '.join(rec_notes)}"])

        for sec_lbl, (reb_key, title_txt) in zip(("2A", "2B", "2C", "2D", "2E"), (
            ("b3_passive_merge_pol_sports", f"Domain B `{B3_PORTFOLIO_ID}` — Fixed 2h Passive/MERGE Exit (Politics + Pre-Game Sports ONLY)"),
            ("b1_rebate_pol_sports", f"Domain B `{B1_PORTFOLIO_ID}` — Shielded Two-Sided L1 20m Exit (Politics + Pre-Game Sports ONLY)"),
            ("b2_obi_pol_sports", f"Domain B `{B2_PORTFOLIO_ID}` — Fixed One-Sided OBI 20m Exit (Politics + Pre-Game Sports ONLY)"),
            ("s7_maker_rebates", f"Legacy `{S7_PORTFOLIO_ID}` — Naive Flat-L1 All 5 Fee Categories"),
            ("q3_edge_rebate_maker", f"Legacy `{Q3_PORTFOLIO_ID}` — OBI Edge-First (Included Finance)"),
        )):
            s7 = self.state[reb_key]
            cf = int(s7.get("completed_fills", 0))
            pf_30 = (
                safe_float(s7["gross_wins_30s_usd"]) / max(1e-6, safe_float(s7["gross_losses_30s_usd"]))
                if safe_float(s7["gross_losses_30s_usd"]) > 0
                else (99.0 if safe_float(s7["gross_wins_30s_usd"]) > 0 else 0.0)
            )
            sh_c = int(s7.get("shield_cancels", 0))
            lab_h = max(1e-3, (now_f - safe_float(s7.get("started_ts"), safe_float(self.state.get("started_ts"), now_f))) / 3600.0)
            rr30 = (safe_float(s7["total_edge_30s_usd"]) / lab_h) * 24.0
            rr120 = (safe_float(s7["total_edge_120s_usd"]) / lab_h) * 24.0
            lines.extend([
                "",
                f"## {sec_lbl}. {title_txt}",
                "",
                f"- **Markout (`{lab_h:.1f}h`):** Active Quoted: `{len(s7['active_quotes'])}` | Shield Cancels: `{sh_c}` | Pending: `{len(s7['pending_markouts'])}` | Completed Fills: `{cf}` | Notional: `${safe_float(s7['filled_notional_usd']):.2f}`",
                f"- **Markout Edge:** Rebates: `${safe_float(s7['total_rebates_usd']):.4f}` | Net (`+5s`/`+30s`/`+120s`): `${safe_float(s7['total_edge_5s_usd']):+.4f}` / **`${safe_float(s7['total_edge_30s_usd']):+.4f}`** / `${safe_float(s7['total_edge_120s_usd']):+.4f}` | Run-Rate (`+30s`/`+120s`): **`${rr30:+.2f}/d`** / `${rr120:+.2f}/d` | 30s PF: `{pf_30:.2f}`",
            ])
            if reb_key in DOMAIN_B_RT_STATE_KEYS:
                rt_open = s7.get("rt_open_positions") or {}
                rt_open_u = sum(safe_float(p.get("collateral_usd")) for p in rt_open.values())
                rt_cl = int(s7.get("rt_closed_trades", 0))
                rt_mk = int(s7.get("rt_maker_exits", 0))
                rt_mg = int(s7.get("rt_merge_exits", 0))
                rt_to = int(s7.get("rt_taker_timeout_exits", 0))
                rt_st = int(s7.get("rt_taker_stop_exits", 0))
                rt_tk = rt_to + rt_st
                mk_pct = (100.0 * rt_mk / rt_cl) if rt_cl > 0 else 0.0
                _rt_mins_act = int(s7.get("rt_minutes_active", 0))
                rt_h = (
                    max(1e-3, _rt_mins_act / 60.0)
                    if _rt_mins_act > 0
                    else max(1e-3, (now_f - safe_float(s7.get("rt_started_ts"), now_f)) / 3600.0)
                )
                rt_net = safe_float(s7.get("rt_realized_pnl_usd"))
                rt_rr = (rt_net / rt_h) * 24.0
                rt_pf = (
                    safe_float(s7.get("rt_gross_wins_usd")) / max(1e-6, safe_float(s7.get("rt_gross_losses_usd")))
                    if safe_float(s7.get("rt_gross_losses_usd")) > 0
                    else (99.0 if safe_float(s7.get("rt_gross_wins_usd")) > 0 else 0.0)
                )
                rt_to_lbl = "2h" if reb_key == "b3_passive_merge_pol_sports" else "20m"
                lines.append(
                    f"- **Realized Round-Trip (`{rt_h:.1f}h/48h`, `{rt_to_lbl}` merge-exit, `${self.domain_b_budget_usd:.0f}` cap):** Open: `{len(rt_open)}` (`${rt_open_u:.1f}`) | Closed: `{rt_cl}` (`{rt_mk}` maker [{rt_mg} merge] `{mk_pct:.0f}%` / `{rt_tk}` taker: `{rt_to}` to, `{rt_st}` stop) | **Realized Net:** **`${rt_net:+.4f}` (`${rt_rr:+.2f}/d`)** | Rebates: `${safe_float(s7.get('rt_total_rebates_usd')):.4f}` | Taker Fees: `-${safe_float(s7.get('rt_total_taker_fees_usd')):.4f}` | Max Loss: `${safe_float(s7.get('rt_max_single_loss_usd')):.2f}` | **Realized PF:** `{rt_pf:.2f}`"
                )
            lines.extend([
                "",
                "| Fee Category | Fills | Filled Shares | Exact Rebates | Net Edge `+5s` | Net Edge `+30s` | Net Edge `+120s` | Mean `+30s` (`bps/sh`) |",
                "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
            ])
            for ft, bf in sorted(s7.get("by_fee_type", {}).items(), key=lambda kv: -kv[1].get("fills", 0)):
                sh = max(1, int(bf.get("shares", 0)))
                bps30 = (safe_float(bf.get("edge_30s_usd")) / sh) * 10_000.0
                lines.append(
                    f"| `{ft}` | `{bf['fills']}` | `{bf['shares']}` | `${bf['rebates_usd']:.4f}` | `${bf['edge_5s_usd']:+.4f}` | `${bf['edge_30s_usd']:+.4f}` | `${bf['edge_120s_usd']:+.4f}` | `{bps30:+.1f} bps` |"
                )
            if not s7.get("by_fee_type"):
                lines.append("| *(awaiting first completed +120s fill markouts)* | `0` | `0` | `$0.0000` | `$0.0000` | `$0.0000` | `$0.0000` | `—` |")

        s5_items = sorted(
            self.state.get("s5_decay_tracker", {}).values(),
            key=lambda r: -(safe_float(r.get("daily_pool_usd")) / max(1.0, safe_float(r.get("latest_k_eff"), 1.0) + 25.0)),
        )[:8]
        lines.extend([
            "",
            "## 3. `S5` Fresh-Pool Crowding-Decay Tracker (`age < 48h`, `TTE >= 30d`)",
            "",
            "| Market ID | Pool/Day | First Age (`h`) | Latest Age (`h`) | First `K_eff` | Latest `K_eff` | Crowding Change | Question |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
        ])
        for it in s5_items:
            k0 = max(1e-6, safe_float(it.get("first_k_eff"), 1.0))
            k1 = safe_float(it.get("latest_k_eff"), k0)
            chg = ((k1 - k0) / k0) * 100.0
            lines.append(
                f"| `{it['market_id']}` | `${safe_float(it['daily_pool_usd']):.0f}` | `{safe_float(it['first_age_h']):.1f}h` | `{safe_float(it['latest_age_h']):.1f}h` | `{k0:.1f}` | `{k1:.1f}` | `{chg:+.1f}%` | {it['question']} |"
            )
        if not s5_items:
            lines.append("| *(no fresh calm pools active yet)* | — | — | — | — | — | — | — |")

        # Section 3B: Live-Book 500ms-Verified R0 Shadow Scanner (`ELASTIC_C1` + `BOND3_DEAD_SPLIT`)
        r0s = self.state.get("r0_live_book_shadow") or {}
        r0_h = max(0.0, (now_f - safe_float(r0s.get("started_ts"), now_f)) / 3600.0)
        c1_pnl = safe_float(r0s.get("elastic_c1_pnl_usd"))
        b3_pnl = safe_float(r0s.get("bond3_pnl_usd"))
        r0_tot_rr_str = f"`${((c1_pnl + b3_pnl) / r0_h) * 24.0:+.2f}/d`" if r0_h >= 1.0 else "`collecting (<1h)`"
        c1_rr_str = f"`${(c1_pnl / r0_h) * 24.0:+.2f}/d`" if r0_h >= 1.0 else "`<1h`"
        b3_rr_str = f"`${(b3_pnl / r0_h) * 24.0:+.2f}/d`" if r0_h >= 1.0 else "`<1h`"
        lines.extend([
            "",
            f"## 3B. Live-Book `500ms`-Verified `R0` Shadow Scanner (`{r0_h:.1f}h`, Combined Run-Rate: **{r0_tot_rr_str}**)",
            "",
            "| R0 Strategy | Detected | Verified Filled (`500ms`) | Raced/Missed | Verified Notional | **Realized Net** | **Run-Rate (`$/d`)** |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
            f"| `ELASTIC_C1` (`>=5sh`, `>=20bps`, `<=35% NAV`) | `{int(r0s.get('elastic_c1_detected',0))}` | `{int(r0s.get('elastic_c1_filled',0))}` | `{int(r0s.get('elastic_c1_raced_missed',0))}` | `${safe_float(r0s.get('elastic_c1_notional_usd')):.2f}` | **`${c1_pnl:+.4f}`** | **{c1_rr_str}** |",
            f"| `BOND3_DEAD_SPLIT` (`UMA proposed` / `>=1.0005` near-exp, `<=15% NAV`) | `{int(r0s.get('bond3_detected',0))}` | `{int(r0s.get('bond3_filled',0))}` | `{int(r0s.get('bond3_raced_missed',0))}` | `${safe_float(r0s.get('bond3_notional_usd')):.2f}` | **`${b3_pnl:+.4f}`** | **{b3_rr_str}** |",
        ])

        for sec_num, (slot_pid, sec_title) in enumerate((
            ("16_A1_Q2_FORTRESS_CLEAN", "Current Domain A `16_A1_Q2_FORTRESS_CLEAN` Active Virtual Slots"),
            ("17_A2_Q2_ULTRA_DEAD_L1", "Current Domain A `17_A2_Q2_ULTRA_DEAD_L1` Active Virtual Slots"),
            ("26_COMBINED_LP_STACK", "Current Engine 1 `26_COMBINED_LP_STACK` Active Virtual Slots"),
            ("27_A7_ZERO_BLEED_SHIELD", "Current Domain A `27_A7_ZERO_BLEED_SHIELD` Active Virtual Slots"),
            ("28_A8_WIDE_5C_CATALYST_PULLER", "Current Domain A `28_A8_WIDE_5C_CATALYST_PULLER` Active Virtual Slots"),
        ), start=4):
            fs_slots = sorted(
                self.state["portfolios"][slot_pid]["active_slots"].values(),
                key=lambda s: -safe_float(s.get("est_net_usd_day")),
            )
            lines.extend([
                "",
                f"## {sec_num}. {sec_title}",
                "",
                "| Market ID | Mode / Tag | Shares (`$`) | Quote (`YES / NO`) | Pool/Day | Est Net/Day | Accrued Gross | Question |",
                "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
            ])
            for sl in fs_slots[:16]:
                if sl.get("mode") == "SPLIT_SELL_HOLD":
                    q_str = f"S:{sl.get('ask_yes_px', 0.0):.3f}/{sl.get('ask_no_px', 0.0):.3f}"
                elif sl["single_side"] == "YES":
                    q_str = f"YES@{sl['bid_yes_px']:.3f}"
                elif sl["single_side"] == "NO":
                    q_str = f"NO@{sl['bid_no_px']:.3f}"
                else:
                    q_str = f"{sl['bid_yes_px']:.3f}/{sl['bid_no_px']:.3f}"
                sh_lbl = (
                    f"{sl['shares_yes']}/{sl['shares_no']}" if sl.get("mode") == "ASYMMETRIC_DUAL" else f"{sl['shares']}"
                )
                lines.append(
                    f"| `{sl['market_id']}` | `{sl['tag']}` | `{sh_lbl}` (`${safe_float(sl['allocated_usd']):.2f}`) | `{q_str}` | `${safe_float(sl['daily_pool_usd']):.0f}` | `${safe_float(sl['est_net_usd_day']):.2f}/d` | `${safe_float(sl['accrued_gross_usd']):.4f}` | {sl['question'][:48]} |"
                )

        md = "\n".join(lines) + "\n"
        tmp_md = self.scoreboard_path.with_suffix(".md.tmp")
        tmp_md.write_text(md, encoding="utf-8")
        os.replace(tmp_md, self.scoreboard_path)
        return md

    def print_terminal_status(self) -> None:
        now_f = time.time()
        up_h = max(0.0, (now_f - safe_float(self.state.get("started_ts"), now_f)) / 3600.0)
        print(f"\n=== DOMINUS 27-TRACK REALISTIC 3-5%+ SHADOW ARENA (uptime={up_h:.2f}h, nav=${self.nav_usd:.2f}, ws_connected={self.ws_connected}, ws_rx={self.ws_rx_count}, trades={self.ws_trade_prints}) ===")
        ctrl = self.state["portfolios"]["0_CONTROL_V125"]
        ctrl_rate = ((safe_float(ctrl["gross_reward_usd"]) + safe_float(ctrl["realized_scratch_pnl_usd"])) / max(1, int(ctrl.get("minutes_scored", 0)))) * 1440.0
        for pid in LP_PORTFOLIO_IDS:
            p = self.state["portfolios"][pid]
            mins = max(1, int(p.get("minutes_scored", 0)))
            gr = safe_float(p["gross_reward_usd"])
            sc = safe_float(p["realized_scratch_pnl_usd"])
            rr = ((gr + sc) / mins) * 1440.0
            al_u = sum(safe_float(s.get("allocated_usd")) for s in p["active_slots"].values())
            print(
                f"  {pid:28s} | sl={len(p['active_slots']):2d} (${al_u:5.0f}) | mins={p.get('minutes_scored',0):4d} | "
                f"gr=${gr:7.4f} scr=${sc:+7.4f} | rate=${rr:6.2f}/d ({rr-ctrl_rate:+6.2f}) | fl={p['fills_1leg']}/{p['fills_2leg_merge']} cn={p['prefill_shock_cancels']}/{p['cliff_cancels']}/{p.get('weather_blackout_cancels',0)} ru={p.get('quad_recenters',0)}/{p.get('dynamic_upsizes',0)}"
            )
        for reb_key, lbl in (
            ("b3_passive_merge_pol_sports", B3_PORTFOLIO_ID),
            ("b1_rebate_pol_sports", B1_PORTFOLIO_ID),
            ("b2_obi_pol_sports", B2_PORTFOLIO_ID),
            ("s7_maker_rebates", S7_PORTFOLIO_ID),
            ("q3_edge_rebate_maker", Q3_PORTFOLIO_ID),
        ):
            s7 = self.state[reb_key]
            rt_str = ""
            if reb_key in DOMAIN_B_RT_STATE_KEYS:
                rt_str = (
                    f" | RT={s7.get('rt_closed_trades',0):2d} "
                    f"(mk={s7.get('rt_maker_exits',0)}/tk={s7.get('rt_taker_timeout_exits',0)+s7.get('rt_taker_stop_exits',0)}) "
                    f"pnl=${safe_float(s7.get('rt_realized_pnl_usd')):+.4f}"
                )
            print(
                f"  {lbl:24s} | q={len(s7['active_quotes']):2d} (shc={s7.get('shield_cancels',0):3d}) | fills={s7['completed_fills']:3d} (pend={len(s7['pending_markouts'])}) | "
                f"not=${safe_float(s7['filled_notional_usd']):7.1f} | reb=${safe_float(s7['total_rebates_usd']):.4f} | "
                f"edge30s=${safe_float(s7['total_edge_30s_usd']):+.4f}{rt_str}"
            )
        print(f"Scoreboard: {self.scoreboard_path}")

    # ------------------------------------------------------------------
    # Asyncio Live Event Loop (WS Stream + Timers + Graceful Shutdown)
    # ------------------------------------------------------------------

    async def _ws_stream_loop(self) -> None:
        if websockets is None:
            logger.warning("`websockets` unavailable; running in REST-reconciliation mode only.")
            while not self._stop_requested:
                await asyncio.sleep(5.0)
            return

        backoff = 1.0
        while not self._stop_requested:
            cur_toks = sorted(self.desired_ws_tokens)[:490]
            if not cur_toks:
                await asyncio.sleep(2.0)
                continue
            try:
                async with websockets.connect(
                    MARKET_WS_URL, ping_interval=20, ping_timeout=20, open_timeout=20, max_size=4 * 1024 * 1024
                ) as ws:
                    conn_now = time.time()
                    outage_sec = (conn_now - self.ws_disconnected_since) if self.ws_disconnected_since is not None else 0.0
                    was_pulled = self._ws_pulled_for_current_outage
                    self.ws_connected = True
                    self.ws_ever_connected = True
                    self.ws_disconnected_since = None
                    self._ws_pulled_for_current_outage = False
                    if outage_sec > 0.0:
                        self.ws_reconnect_grace_until = conn_now + self.ws_reconnect_grace_sec
                        if was_pulled:
                            self._ws_rebalance_at_m = time.monotonic() + self.ws_reconnect_grace_sec
                    backoff = 1.0
                    subscribed = set(cur_toks)
                    await ws.send(json.dumps({
                        "assets_ids": cur_toks, "type": "market", "custom_feature_enabled": True
                    }))
                    outage_note = f" (recovered after {outage_sec:.1f}s outage)" if outage_sec > 0.0 else ""
                    logger.info(f"[SHADOW-WS] Connected & subscribed to {len(cur_toks)} live tokens{outage_note}.")
                    last_ping = time.monotonic()
                    last_sub_sync = last_ping
                    while not self._stop_requested:
                        now_m = time.monotonic()
                        if (now_m - last_ping) >= 9.0:
                            last_ping = now_m
                            await ws.send("PING")
                        if (now_m - last_sub_sync) >= 5.0:
                            last_sub_sync = now_m
                            desired = set(sorted(self.desired_ws_tokens)[:490])
                            removed = sorted(subscribed - desired)
                            added = sorted(desired - subscribed)
                            if removed:
                                await ws.send(json.dumps({"assets_ids": removed, "operation": "unsubscribe"}))
                                subscribed.difference_update(removed)
                            if added:
                                await ws.send(json.dumps({"assets_ids": added, "operation": "subscribe", "custom_feature_enabled": True}))
                                subscribed.update(added)
                        try:
                            msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        except asyncio.TimeoutError:
                            continue
                        if isinstance(msg, bytes):
                            msg = msg.decode("utf-8", errors="ignore")
                        if isinstance(msg, str):
                            self.on_ws_message(msg, now_ts=time.time())
            except Exception as exc:
                self.ws_connected = False
                if self.ws_ever_connected and self.ws_disconnected_since is None:
                    self.ws_disconnected_since = time.time()
                    self.state["ws_disconnects"] = int(self.state.get("ws_disconnects", 0)) + 1
                if not self._stop_requested:
                    logger.warning(f"[SHADOW-WS] Disconnected ({exc}); reconnecting in {backoff:.1f}s...")
                    await asyncio.sleep(backoff)
                    backoff = min(20.0, backoff * 1.8)
            finally:
                self.ws_connected = False
                if self.ws_ever_connected and self.ws_disconnected_since is None and not self._stop_requested:
                    self.ws_disconnected_since = time.time()
                    self.state["ws_disconnects"] = int(self.state.get("ws_disconnects", 0)) + 1

    async def run_forever(self, duration_sec: Optional[float] = None) -> None:
        start_m = time.monotonic()
        logger.info(f"Starting Dominus 27-Track Shadow Rewards Arena v3 (nav=${self.nav_usd:.2f}, data_dir={self.data_dir})")
        info = await asyncio.to_thread(self.refresh_universe_sync)
        logger.info(f"[INIT HARVEST] {info}")
        self.score_one_minute_tick()
        self.save_state()
        self.render_scoreboard_markdown()
        self.print_terminal_status()

        ws_task = asyncio.create_task(self._ws_stream_loop())
        refresh_task: Optional[asyncio.Task[Any]] = None
        reconcile_task: Optional[asyncio.Task[Any]] = None
        reconcile_start_ts: float = 0.0

        loop_t0 = time.monotonic()
        next_min_m = loop_t0 + 60.0
        last_shield_m = loop_t0
        last_s7_m = loop_t0
        last_reconcile_m = loop_t0
        last_refresh_m = loop_t0
        try:
            while not self._stop_requested:
                await asyncio.sleep(0.25)
                now_ts = time.time()
                now_m = time.monotonic()
                self.process_due_unwinds_and_markouts(now_ts)
                if self.handle_ws_outage_guard(now_ts) > 0:
                    self.save_state()
                    self.render_scoreboard_markdown(now_ts)

                # Re-arm virtual portfolios cleanly after WS recovers from an outage pull
                if self._ws_rebalance_at_m is not None and self.ws_connected and now_m >= self._ws_rebalance_at_m:
                    self._ws_rebalance_at_m = None
                    self.rebalance_all_portfolios(now_ts)
                    self._rebuild_desired_ws_tokens()
                    self.save_state()
                    self.render_scoreboard_markdown(now_ts)
                    logger.info("[SHADOW-WS] Re-armed virtual portfolios after WS recovery.")

                # Harvest completed background REST book reconciliation (non-blocking)
                if reconcile_task is not None and reconcile_task.done():
                    try:
                        raw_rec = reconcile_task.result()
                        if isinstance(raw_rec, dict) and raw_rec:
                            self._apply_reconciled_books(raw_rec, reconcile_start_ts, now_ts)
                    except Exception as exc:
                        logger.warning(f"[REST RECONCILE] background fetch failed: {exc}")
                    reconcile_task = None

                # Harvest completed background full-universe scan (non-blocking)
                if refresh_task is not None and refresh_task.done():
                    try:
                        new_metas, raw_books, f_start = refresh_task.result()
                        inf = self._apply_universe_snapshot(new_metas, raw_books, f_start, now_ts)
                        self.save_state()
                        self.render_scoreboard_markdown(now_ts)
                        logger.info(f"[UNIVERSE REFRESH] {inf}")
                    except Exception as exc:
                        logger.warning(f"[UNIVERSE REFRESH] background harvest failed: {exc}")
                    refresh_task = None
                    last_refresh_m = now_m  # Always leave a full refresh_interval_sec gap between scans!

                # Unblocked 5-second shock shield & weather blackout guard
                if (now_m - last_shield_m) >= 5.0:
                    last_shield_m = now_m
                    self.run_prefill_shock_shield(now_ts)

                # Unblocked 15-second Domain B maker-rebates quote refresh (S7 + Q3 + B1 + B2 + B3)
                if (now_m - last_s7_m) >= 15.0:
                    last_s7_m = now_m
                    self._rebalance_s7_quotes(now_ts)
                    self._rebalance_q3_quotes(now_ts)
                    self._rebalance_b1_quotes(now_ts)
                    self._rebalance_b2_quotes(now_ts)
                    self._rebalance_b3_quotes(now_ts)

                # Launch non-blocking 30-second active-book REST reconciliation
                if reconcile_task is None and refresh_task is None and (now_m - last_reconcile_m) >= self.rest_reconcile_sec:
                    toks = sorted(self.desired_ws_tokens)
                    last_reconcile_m = now_m
                    if toks:
                        reconcile_start_ts = now_ts
                        reconcile_task = asyncio.create_task(
                            asyncio.to_thread(self.fetcher.fetch_books_batched, toks)
                        )

                # Drift-free exact 1-minute scoring ticker (never misses minutes!)
                while now_m >= next_min_m:
                    next_min_m += 60.0
                    summary = self.score_one_minute_tick(now_ts)
                    self.save_state()
                    self.render_scoreboard_markdown(now_ts)
                    logger.info(f"[1-MIN TICK] ws_rx={self.ws_rx_count} trades={self.ws_trade_prints} ctrl=${summary.get('0_CONTROL_V125',0):.2f}/d full=${summary.get('10_FULL_STACK_KKT',0):.2f}/d")

                # Launch non-blocking 10-minute full-universe refresh in worker thread
                if refresh_task is None and (now_m - last_refresh_m) >= self.refresh_interval_sec:
                    last_refresh_m = now_m
                    extra_toks = self._collect_active_tokens()
                    refresh_task = asyncio.create_task(
                        asyncio.to_thread(self._fetch_universe_snapshot_sync, extra_toks)
                    )

                if duration_sec is not None and (now_m - start_m) >= float(duration_sec):
                    break
        finally:
            self._stop_requested = True
            for tsk in (ws_task, refresh_task, reconcile_task):
                if tsk is not None and not tsk.done():
                    tsk.cancel()
                    try:
                        await tsk
                    except BaseException:
                        pass
            self.process_due_unwinds_and_markouts(time.time())
            self.save_state()
            self.render_scoreboard_markdown(time.time())
            self.print_terminal_status()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Dominus Standalone 12-Track Read-Only Polymarket Rewards Shadow Arena")
    parser.add_argument("--nav", type=float, default=263.94, help="Virtual NAV USD (default: 263.94)")
    parser.add_argument("--data-dir", type=str, default=str(DEFAULT_DATA_DIR), help="Isolated shadow output directory")
    parser.add_argument("--refresh-sec", type=float, default=600.0, help="Full universe refresh interval sec (default: 600)")
    parser.add_argument("--once", action="store_true", help="Run 1 full harvest + allocation + 1-min tick and exit")
    parser.add_argument("--status", action="store_true", help="Print persisted shadow scoreboard and exit")
    parser.add_argument("--duration-sec", type=float, default=None, help="Optional run duration in seconds before clean exit")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    arena = ShadowRewardsArena(nav_usd=args.nav, data_dir=Path(args.data_dir), refresh_interval_sec=args.refresh_sec)
    if args.status:
        arena.render_scoreboard_markdown()
        arena.print_terminal_status()
        return 0
    if args.once:
        info = arena.refresh_universe_sync()
        logger.info(f"[ONCE HARVEST] {info}")
        arena.score_one_minute_tick()
        arena.save_state()
        arena.render_scoreboard_markdown()
        arena.print_terminal_status()
        return 0

    def _handle_sig(_signum: int, _frame: Any) -> None:
        arena._stop_requested = True

    try:
        signal.signal(signal.SIGINT, _handle_sig)
        signal.signal(signal.SIGTERM, _handle_sig)
    except Exception:
        pass

    asyncio.run(arena.run_forever(duration_sec=args.duration_sec))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
