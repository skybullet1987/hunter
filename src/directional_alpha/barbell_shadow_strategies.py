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

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import math
import random
import re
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
    "T3A_HRRR_WEATHER_NO",
    "T3B_P4_PREMATURE_UMA_PANIC",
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
)

# US weather ICAO stations for 3km HRRR (`KMIA` explicitly excluded per D-001)
HRRR_US_STATIONS: Dict[str, Tuple[float, float, Tuple[str, ...]]] = {
    "KLGA": (40.7769, -73.8740, ("new york", "nyc", "laguardia", "klga")),
    "KORD": (41.9742, -87.9073, ("chicago", "o'hare", "ohare", "kord")),
    "KLAX": (33.9416, -118.4085, ("los angeles", "lax", "klax")),
    "KDFW": (32.8998, -97.0403, ("dallas", "dfw", "kdfw")),
    "KATL": (33.6407, -84.4277, ("atlanta", "katl")),
    "KSEA": (47.4502, -122.3088, ("seattle", "ksea")),
    "KDEN": (39.8561, -104.6737, ("denver", "kden")),
    "KBOS": (42.3656, -71.0096, ("boston", "kbos")),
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

def evaluate_s4a_disputed_merge(
    *,
    market_id: str,
    question: str,
    uma_status: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    category: str = "",
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    max_taker_combined_cost: float = 0.985,
    max_passive_combined_bid: float = 0.960,
) -> Optional[Dict[str, Any]]:
    """
    Pure-R0 Disputed-Book Complete-Set Merge (`$0` DVM outcome risk):
    While `umaResolutionStatus == "disputed"`, `CTF.mergePositions` still burns
    `1 YES + 1 NO -> $1.00 pUSD` instantaneously regardless of eventual UMA vote.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if str(uma_status or "").strip().lower() != "disputed":
        return None
    if not yes_book.asks or not no_book.asks or not yes_book.bids or not no_book.bids:
        return None

    rate, exp, _, ft = resolve_canonical_fee_params(
        fees_enabled=fees_enabled, fee_type=fee_type, category=category
    )
    eff_y, _ = compute_buy_effective_price(yes_book.best_ask, fee_rate=rate, fee_exponent=exp)
    eff_n, _ = compute_buy_effective_price(no_book.best_ask, fee_rate=rate, fee_exponent=exp)
    eff_y_15x, _ = compute_buy_effective_price(
        min(0.999, yes_book.best_ask + 0.002), fee_rate=rate, fee_exponent=exp, cost_stress_mult=1.5
    )
    eff_n_15x, _ = compute_buy_effective_price(
        min(0.999, no_book.best_ask + 0.002), fee_rate=rate, fee_exponent=exp, cost_stress_mult=1.5
    )
    comb_taker = eff_y + eff_n
    comb_taker_15x = eff_y_15x + eff_n_15x
    max_sh = min(yes_book.best_ask_size, no_book.best_ask_size)

    if comb_taker <= max_taker_combined_cost and max_sh >= MIN_ORDER_SHARES:
        clip_usd = min(nav_usd * 0.15, max_sh * comb_taker)
        shares = clip_usd / comb_taker
        if shares >= MIN_ORDER_SHARES:
            edge_ps = 1.0 - comb_taker
            edge_ps_15x = 1.0 - comb_taker_15x
            return {
                "track": "S4A_DISPUTED_COMPLETE_SET_MERGE",
                "mode": "TAKER_INSTANT_MERGE",
                "market_id": str(market_id),
                "cluster_id": f"S4A:{market_id}",
                "question": question[:100],
                "fee_type": ft,
                "shares": round(shares, 4),
                "combined_cost": round(comb_taker, 5),
                "combined_cost_15x": round(comb_taker_15x, 5),
                "notional_usd": round(clip_usd, 4),
                "realized_pnl_usd": round(shares * edge_ps, 4),
                "realized_pnl_15x_usd": round(shares * edge_ps_15x, 4),
                "edge_bps": round(edge_ps * 10000.0, 1),
            }

    # Passive complete-set catch-bid diagnostic (both legs must rest below $0.96 combined)
    comb_bid = yes_book.best_bid + no_book.best_bid
    if 0.20 < comb_bid <= max_passive_combined_bid and min(yes_book.best_bid_size, no_book.best_bid_size) >= MIN_ORDER_SHARES:
        return {
            "track": "S4A_DISPUTED_COMPLETE_SET_MERGE",
            "mode": "PASSIVE_CATCH_OBSERVED",
            "market_id": str(market_id),
            "cluster_id": f"S4A_PASSIVE:{market_id}",
            "question": question[:100],
            "fee_type": ft,
            "combined_bid": round(comb_bid, 5),
            "yes_bid": round(yes_book.best_bid, 4),
            "no_bid": round(no_book.best_bid, 4),
            "potential_edge_bps": round((1.0 - comb_bid) * 10000.0, 1),
        }
    return None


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


def evaluate_t2b_sports_sharp_anchor(
    *,
    market_id: str,
    event_id: str,
    question: str,
    team_name: str,
    p_sharp: float,
    game_state: str,  # "PREGAME", "PAUSE", "LIVE"
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_taker_edge: float = 0.025,
    min_maker_edge: float = 0.025,
) -> Optional[Dict[str, Any]]:
    """
    Evaluates Sharp Sportsbook Anchor on Moneyline markets:
      - Blocks live active play (`game_state == "LIVE"`): ONLY `PREGAME` or verified `PAUSE` (halftime/intermission).
      - Checks both YES (team win) and NO (opponent win) for `HOLD_TO_SETTLEMENT` taker edge `>= +2.5c` net of V3 fees
        OR pre-game `0%`-fee passive maker limit quote.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if game_state not in ("PREGAME", "PAUSE"):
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
        eff_ask, _ = compute_buy_effective_price(
            bk.best_ask + 0.0015, fee_rate=rate, fee_exponent=exp, is_maker=False
        )
        taker_edge = p_true - eff_ask
        if taker_edge >= min_taker_edge and 0.12 <= bk.best_ask <= 0.88:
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
            if fill.filled and (p_true - fill.eff_px) >= min_taker_edge:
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
        elif game_state == "PREGAME":
            # Pre-game 0%-fee passive maker limit shadow quote (`p_true - 2.5c`, non-crossing)
            lim_raw = min(bk.best_ask - canonical_tick_size(bk.best_ask), p_true - min_maker_edge)
            if lim_raw >= max(0.12, bk.best_bid):
                lim_px, _ = snap_price_to_tick(lim_raw, "BUY")
                if lim_px < bk.best_ask and (p_true - lim_px) >= min_maker_edge:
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
                        if best_cand is None:
                            best_cand = cand
    return best_cand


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
) -> Optional[Dict[str, Any]]:
    """
    Strictly `>= $0.88` `BUY NO` on `1d–14d` crypto strikes/barriers so canonical linear
    `crypto_fees_v2` (`720bps, exp=1.0`) stays `< 95 bps` of stake!
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if not (0.5 <= tte_days <= 14.0) or volume_usd < 5000.0:
        return None
    if not no_book.asks or not no_book.bids:
        return None
    if no_book.best_ask < min_no_ask or no_book.best_ask > 0.965:
        return None

    p_yes = lognormal_barrier_hit_prob(
        spot=spot,
        strike=strike,
        iv_annual=iv_annual,
        tte_days=tte_days,
        direction=direction,
        is_expiry_digital=is_expiry_digital,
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
        prob_uncertainty_se=0.012,
        max_single_clip_pct=0.05,
        factor_headroom_usd=factor_headroom_usd,
    )
    fill = simulate_l2_buy_sweep(
        no_book, notional, fee_rate=rate, fee_exponent=exp, max_price=min(0.97, p_no - 0.01)
    )
    if not fill.filled or (p_no - fill.eff_px) < min_edge:
        return None

    return {
        "track": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
        "sub_engine": "DERIBIT_IV_CRYPTO_NO_GE88C",
        "market_id": str(market_id),
        "cluster_id": f"CRYPTO_IV:{asset.upper()}:{market_id}",
        "factor_key": f"CRYPTO:{asset.upper()}",
        "question": question[:100],
        "side": "NO",
        "p_model": round(p_no, 5),
        "iv_annual": round(iv_annual, 4),
        "spot": round(spot, 2),
        "strike": round(strike, 2),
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


def evaluate_t2c_zero_fee_deadline_ladder_rv(
    *,
    ladder_key: str,
    rungs: Sequence[Dict[str, Any]],  # [{"market_id", "question", "tte_days", "yes_book", "no_book", "volume_usd"}]
    nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
    factor_headroom_usd: Optional[float] = None,
    min_edge: float = 0.035,
) -> Optional[Dict[str, Any]]:
    """
    Constant-hazard term-structure smoothness RV on `0%`-fee deadline ladders ($T_1 < T_2 < T_3$).
    Given endpoints $P(T_1)$ and $P(T_3)$, smooth hazard-interpolated survival predicts:
      `1 - P_hat(T_2) = (1 - P(T_1))^(1 - w) * (1 - P(T_3))^w`, `w = (T_2 - T_1)/(T_3 - T_1)`.
    Triggers single-leg `0%`-fee `HOLD_TO_SETTLEMENT` whenever an interior rung deviates `>= +3.5c`.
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
        p1 = max(0.01, min(0.99, r1["yes_book"].midpoint))
        p3 = max(0.01, min(0.99, r3["yes_book"].midpoint))
        if p3 < p1 - 0.01:
            continue
        w = (t2 - t1) / (t3 - t1)
        surv2 = ((1.0 - p1) ** (1.0 - w)) * ((1.0 - p3) ** w)
        p2_hat = max(0.01, min(0.99, 1.0 - surv2))

        for side, p_true, bk in (("YES", p2_hat, r2["yes_book"]), ("NO", 1.0 - p2_hat, r2["no_book"])):
            edge = p_true - (bk.best_ask + 0.0015)
            if edge < min_edge or not (0.10 <= bk.best_ask <= 0.90):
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
    """Parses Elon tweet count brackets like '200-219', 'less than 100', '400+', '400 or more'."""
    q = question.lower().replace(",", "")
    m_rng = re.search(r"(\d{1,4})\s*(?:-|to)\s*(\d{1,4})", q)
    if m_rng:
        a, b = int(m_rng.group(1)), int(m_rng.group(2))
        if a <= b:
            return a, b
    m_lt = re.search(r"(?:less than|under|fewer than|<)\s*(\d{1,4})", q)
    if m_lt:
        return 0, max(0, int(m_lt.group(1)) - 1)
    m_ge = re.search(r"(\d{1,4})\s*(?:\+|or more|and above)", q)
    if m_ge:
        return int(m_ge.group(1)), None
    return None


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
) -> Optional[Dict[str, Any]]:
    """
    Shrinks empirical observed tweet pace toward a historical prior rate (`prior_weight = 24h`),
    applies Negative-Binomial Hawkes overdispersion (`2.5x`), and shadows `BUY NO` / `BUY YES`
    edges `>= +3.5c` net with `<= 10%` NAV per weekly event cluster.
    """
    if str(market_id) in FROZEN_KMIA_MARKET_IDS:
        return None
    if elapsed_hours < 6.0 or remaining_hours < 2.0 or volume_usd < 5000.0:
        return None
    bounds = parse_count_bucket_bounds(question)
    if bounds is None:
        return None
    lo, hi = bounds

    # Empirical Bayes shrinkage of observed pace toward baseline rate
    prior_h = 24.0
    blended_rate = (current_count + prior_rate_per_hour * prior_h) / (elapsed_hours + prior_h)
    exp_rem = blended_rate * remaining_hours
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
        if (p_true - eff_ask) < min_edge:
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
        if fill.filled and (p_true - fill.eff_px) >= min_edge:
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
) -> Optional[Dict[str, Any]]:
    """
    3km `ncep_hrrr_conus` peak-temp + `D-006` `±1.15C` uncertainty -> strictly `BUY NO`
    on narrow `1C/2F` weather brackets (`78c–95c`, `KMIA` permanently excluded).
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
    is_r0 = track_id == "S4A_DISPUTED_COMPLETE_SET_MERGE"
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
        "ci95_lo_positive": ci95_lo > 0.0,
        "bss_ok": True if (is_r0 or is_mm) else (bss >= GRAD_MIN_BSS),
    }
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
