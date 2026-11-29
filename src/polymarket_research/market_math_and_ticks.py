"""
DOMINUS — Canonical Polymarket Protocol V2 Market Math & Tick Snapping (`market_math_and_ticks.py`).

Single source of truth for:
  1. Polymarket CLOB dynamic tick-size boundaries (`>= 0.96` or `<= 0.04` -> `0.001`, else `0.01`,
     strictly honoring explicit exchange `0.01` overrides when present).
  2. Exact directional price quantization (`BUY` floors, `SELL` ceils).
  3. Exact Protocol V2 parabolic taker fee per share: `r * (p * (1 - p))^exp`.
  4. Exact Protocol V2 BUY share-haircut effective price: `p / (1 - h)` where `h = fee_ps / p`.
  5. Exact Protocol V2 SELL net proceeds per share: `max(0, p - fee_ps)`.
  6. Exact Protocol V2 maker rebate per share: `rebate_rate * r * (p * (1 - p))^exp` (no extra `* p`!).

Replaces divergent inline copies across 67 tick sites and 37 fee/rebate sites.
"""

from __future__ import annotations

import math
from typing import Any, Optional, Tuple

# Canonical Protocol V2/V3 Polymarket fee schedules (verified Nov 2026)
DEFAULT_CRYPTO_FEE_RATE: float = 0.072
DEFAULT_CRYPTO_FEE_EXPONENT: float = 1.0
DEFAULT_SPORTS_FEE_RATE: float = 0.030
DEFAULT_SPORTS_FEE_EXPONENT: float = 1.0
DEFAULT_POLITICS_ELECTIONS_FEE_RATE: float = 0.040
DEFAULT_POLITICS_ELECTIONS_FEE_EXPONENT: float = 1.0

CANONICAL_FEE_SCHEDULES_BPS = {
    "crypto_fees": (720.0, 1.0),
    "crypto_fees_v2": (700.0, 1.0),
    "crypto_15_min": (2500.0, 2.0),
    "sports_fees": (200.0, 1.0),
    "sports_fees_v2": (300.0, 1.0),
    "sports_fees_nfl_cfb_oct26": (300.0, 1.0),
    "sports_fees_v3": (500.0, 1.0),
    "politics_elections_fees": (400.0, 1.0),
    "politics_fees": (400.0, 1.0),
    "finance_prices_fees": (400.0, 1.0),
    "tech_fees": (400.0, 1.0),
    "mentions_fees": (400.0, 1.0),
    "culture_fees": (500.0, 1.0),
    "economics_fees": (500.0, 1.0),
    "general_fees": (500.0, 1.0),
    "weather_fees": (500.0, 1.0),
    "weather_fees_v2": (500.0, 1.0),
}

CANONICAL_REBATE_RATES = {
    "zero_fees": 0.0,
    "zero_fee": 0.0,
    "crypto_fees": 0.20,
    "crypto_fees_v2": 0.20,
    "crypto_15_min": 0.20,
    "sports_fees": 0.15,
    "sports_fees_v2": 0.25,
    "sports_fees_nfl_cfb_oct26": 0.15,
    "sports_fees_v3": 0.15,
    "politics_elections_fees": 0.20,
    "politics_fees": 0.25,
    "finance_prices_fees": 0.25,
    "economics_fees": 0.25,
    "tech_fees": 0.25,
    "mentions_fees": 0.25,
    "culture_fees": 0.25,
    "general_fees": 0.25,
    "weather_fees": 0.25,
    "weather_fees_v2": 0.25,
}


def canonical_tick_size(
    price: float,
    explicit_tick: Optional[float] = None,
    *,
    enforce_explicit_coarse: bool = True,
) -> float:
    """
    Returns canonical Polymarket CLOB tick size for `price`.
    - When `explicit_tick` is valid (`0.001`, `0.01`, `0.1`) and `enforce_explicit_coarse=True`,
      an explicit `0.01` override from CLOB `/tick-size` or 400 rejection is NEVER downgraded to `0.001`.
    - Otherwise applies Polymarket's standard extreme-price boundary:
      `price >= 0.96 - 1e-9 or price <= 0.04 + 1e-9` -> `0.001`, else `0.01`.
    """
    p = float(price)
    if explicit_tick is not None:
        try:
            et = float(explicit_tick)
            if et > 0.0 and math.isfinite(et):
                if et <= 0.0015:
                    return 0.001
                if et >= 0.095:
                    return 0.1
                if enforce_explicit_coarse:
                    return 0.01
        except (TypeError, ValueError):
            pass
    if p >= 0.96 - 1e-9 or p <= 0.04 + 1e-9:
        return 0.001
    return 0.01


def snap_price_to_tick(
    price: float,
    side: str = "BUY",
    tick_size: Optional[float] = None,
    *,
    enforce_explicit_coarse: bool = True,
) -> Tuple[float, float]:
    """
    Snaps `price` cleanly to the CLOB tick grid:
    - `BUY`: rounds DOWN (`math.floor`) to avoid accidental crossing / overpaying.
    - `SELL`: rounds UP (`math.ceil`) to avoid accidental crossing / underpricing.
    Returns `(snapped_price, tick_used)`.
    """
    p = max(0.001, min(0.999, float(price)))
    tk = canonical_tick_size(p, explicit_tick=tick_size, enforce_explicit_coarse=enforce_explicit_coarse)
    inv = round(1.0 / tk)
    side_u = str(side or "BUY").strip().upper()
    if side_u == "SELL":
        snapped = math.ceil((p * inv) - 1e-9) / inv
    else:
        snapped = math.floor((p * inv) + 1e-9) / inv
    lo = tk
    hi = round(1.0 - tk, 4)
    snapped = round(max(lo, min(hi, snapped)), 4)
    return snapped, tk


def compute_v2_taker_fee_per_share(
    price: float,
    fee_rate: float,
    fee_exponent: float = 1.0,
) -> float:
    """Exact Polymarket Protocol V2 parabolic taker fee per share: `r * (p * (1 - p))^exp`."""
    r = max(0.0, float(fee_rate or 0.0))
    if r <= 0.0:
        return 0.0
    p = max(0.0, min(1.0, float(price)))
    if p <= 0.0 or p >= 1.0:
        return 0.0
    exp = max(0.5, min(3.0, float(fee_exponent or 1.0)))
    return float(r * ((p * (1.0 - p)) ** exp))


def compute_v2_buy_share_haircut_frac(
    price: float,
    fee_rate: float,
    fee_exponent: float = 1.0,
) -> float:
    """
    Exact Protocol V2 BUY share haircut fraction `h = fee_ps / p`.
    Buying `Q` gross shares at `p` delivers `Q * (1 - h)` net shares on-chain.
    """
    p = max(1e-6, min(1.0, float(price)))
    fee_ps = compute_v2_taker_fee_per_share(p, fee_rate, fee_exponent)
    return max(0.0, min(0.95, fee_ps / p))


def compute_v2_buy_effective_price(
    price: float,
    fee_rate: float,
    fee_exponent: float = 1.0,
) -> float:
    """
    Exact Protocol V2 BUY effective cost per net delivered share: `p / (1 - h)`.
    Strictly more accurate than additive `p + fee_ps` (which understates cost by 7–14 bps at p=0.10–0.20).
    """
    p = max(0.0, min(1.0, float(price)))
    if p <= 0.0:
        return 0.0
    h = compute_v2_buy_share_haircut_frac(p, fee_rate, fee_exponent)
    return float(p / max(1e-6, 1.0 - h))


# Ergonomic aliases for shadow & live callers
polymarket_taker_fee_per_share = compute_v2_taker_fee_per_share
polymarket_buy_share_haircut = compute_v2_buy_share_haircut_frac
polymarket_buy_effective_price = compute_v2_buy_effective_price


def compute_v2_sell_net_price(
    price: float,
    fee_rate: float,
    fee_exponent: float = 1.0,
) -> float:
    """Exact Protocol V2 SELL net USDC proceeds per share: `max(0, p - fee_ps)`."""
    p = max(0.0, min(1.0, float(price)))
    fee_ps = compute_v2_taker_fee_per_share(p, fee_rate, fee_exponent)
    return max(0.0, float(p - fee_ps))


def canonical_rebate_rate_for_fee_type(
    fee_type: Any = None,
    *,
    fee_rate_bps: Optional[float] = None,
    fee_exponent: Optional[float] = None,
    explicit_rebate_rate: Optional[float] = None,
) -> float:
    """Returns canonical Polymarket V2/V3 maker rebate share fraction (`0.0..0.30`)."""
    if explicit_rebate_rate is not None:
        try:
            rr = float(explicit_rebate_rate)
            if 0.0 <= rr <= 0.50 and math.isfinite(rr):
                return rr
        except (TypeError, ValueError):
            pass
    ft = str(fee_type or "").strip().lower()
    if ft in CANONICAL_REBATE_RATES:
        return CANONICAL_REBATE_RATES[ft]
    if "crypto" in ft:
        return 0.20
    if "sport" in ft:
        return 0.15
    if "politic" in ft or "election" in ft:
        return 0.20
    if any(k in ft for k in ("finance", "econ", "tech", "macro", "mention", "culture", "weather", "general")):
        return 0.25
    if fee_rate_bps is not None:
        try:
            bps = float(fee_rate_bps)
            if not math.isfinite(bps) or bps <= 0.0:
                return 0.0
            exp_val = float(fee_exponent) if fee_exponent is not None else 1.0
            if bps >= 650.0:
                return 0.20  # Crypto (720 bps)
            if 450.0 <= bps < 650.0:
                return 0.25  # Finance / Economics / Tech (500 bps)
            if 350.0 <= bps < 450.0:
                return 0.20  # Politics / Elections (400 bps)
            if 150.0 <= bps < 350.0:
                if math.isfinite(exp_val) and exp_val >= 1.5:
                    return 0.20  # V2 dynamic crypto (250 bps, exp=2.0)
                return 0.15  # Sports (300 bps, exp=1.0)
        except (TypeError, ValueError):
            pass
    return 0.15


def compute_v2_maker_rebate_per_share(
    price: float,
    fee_rate: float,
    fee_exponent: float = 1.0,
    *,
    rebate_rate: Optional[float] = None,
    fee_type: Any = None,
    fee_rate_bps: Optional[float] = None,
) -> float:
    """
    Exact Polymarket Protocol V2 maker rebate per filled share:
      `rebate_rate * r * (p * (1 - p))^exp`
    (Fixes the legacy extra `* p` bug in `full_throttle_pipeline.py`.)
    """
    fee_ps = compute_v2_taker_fee_per_share(price, fee_rate, fee_exponent)
    if fee_ps <= 0.0:
        return 0.0
    rr = canonical_rebate_rate_for_fee_type(
        fee_type,
        fee_rate_bps=fee_rate_bps,
        fee_exponent=fee_exponent,
        explicit_rebate_rate=rebate_rate,
    )
    return float(rr * fee_ps)


def estimate_maker_rebate_share_frac(fee_rate_bps: float, fee_exponent: float = 1.0) -> float:
    """Wrapper returning Polymarket V2 maker rebate share fraction (`0.0` when `fee_rate_bps <= 0`)."""
    try:
        bps = float(fee_rate_bps)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(bps) or bps <= 0.0:
        return 0.0
    return canonical_rebate_rate_for_fee_type(fee_rate_bps=bps, fee_exponent=fee_exponent)


def estimate_maker_rebate_per_share(price: float, fee_rate_bps: float, fee_exponent: float = 1.0) -> float:
    """Wrapper returning Polymarket V2 maker rebate per share (`0.0` when `fee_rate_bps <= 0`)."""
    try:
        bps = float(fee_rate_bps)
        px = float(price)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(bps) or bps <= 0.0 or not (0.0 < px < 1.0):
        return 0.0
    share_frac = estimate_maker_rebate_share_frac(fee_rate_bps=bps, fee_exponent=fee_exponent)
    return compute_v2_maker_rebate_per_share(
        price=px,
        fee_rate=bps / 10_000.0,
        fee_exponent=fee_exponent,
        rebate_rate=share_frac,
        fee_rate_bps=bps,
    )
