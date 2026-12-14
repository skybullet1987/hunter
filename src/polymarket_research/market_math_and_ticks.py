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

from datetime import datetime, timezone
import math
import os
import time
from typing import Any, Mapping, Optional, Tuple

# Scheduled Polymarket exchange maintenance windows (UTC ISO pairs, 10m pre/post buffer)
# Official Dec 14, 2026 Nex matching-engine cutover: 01:00-03:05 AM ET = 06:00-08:05 UTC.
SCHEDULED_POLYMARKET_MAINTENANCE_WINDOWS_UTC: Tuple[Tuple[str, str, str], ...] = (
    ("NEX_ENGINE_CUTOVER_2026_12_14", "2026-12-14T05:55:00Z", "2026-12-14T08:15:00Z"),
)


def _parse_utc_iso_ts(iso_s: str) -> float:
    s = str(iso_s or "").strip()
    if not s:
        return 0.0
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return float(dt.timestamp())
    except Exception:
        return 0.0


def is_scheduled_polymarket_maintenance_window(now_ts: Optional[float] = None) -> Tuple[bool, str]:
    """
    Returns `(True, label)` when `now_ts` falls inside a scheduled Polymarket exchange
    maintenance window (e.g. Dec 14, 2026 Nex cutover or `PM_MAINTENANCE_WINDOWS_UTC` env
    formatted as `label=start_iso..end_iso,start2..end2`). Used to pause new entries cleanly
    without tripping sticky `LIQUIDITY_CRISIS` / `CLOB_HTTP_500_SPIKE` halts.
    """
    ts = float(time.time() if now_ts is None else now_ts)
    if not math.isfinite(ts) or ts <= 0.0:
        return False, ""
    windows: list[Tuple[str, float, float]] = [
        (lbl, _parse_utc_iso_ts(s_iso), _parse_utc_iso_ts(e_iso))
        for lbl, s_iso, e_iso in SCHEDULED_POLYMARKET_MAINTENANCE_WINDOWS_UTC
    ]
    env_raw = str(os.environ.get("PM_MAINTENANCE_WINDOWS_UTC", "") or "").strip()
    if env_raw:
        for idx, tok in enumerate(env_raw.split(","), 1):
            part = tok.strip()
            if ".." not in part:
                continue
            lbl = f"ENV_MAINT_{idx}"
            if "=" in part.split("..", 1)[0]:
                lbl_raw, part = part.split("=", 1)
                if lbl_raw.strip():
                    lbl = lbl_raw.strip()
            s_raw, e_raw = part.split("..", 1)
            s_ts, e_ts = _parse_utc_iso_ts(s_raw), _parse_utc_iso_ts(e_raw)
            if s_ts > 0.0 and e_ts > s_ts:
                windows.append((lbl, s_ts, e_ts))
    for lbl, s_ts, e_ts in windows:
        if s_ts > 0.0 and e_ts > s_ts and s_ts <= ts <= e_ts:
            return True, lbl
    return False, ""


def classify_harvester_halt_state(
    state: Optional[Mapping[str, Any]],
    now_ts: Optional[float] = None,
) -> dict[str, Any]:
    """
    Fail-closed classifier distinguishing an active scheduled Polymarket maintenance
    pause from unexpected or stale post-window live harvester halts.
    """
    st_map = state if isinstance(state, Mapping) else {}
    raw_risk_state = st_map.get("risk_state")
    risk_st = raw_risk_state if isinstance(raw_risk_state, Mapping) else {}
    rc_halted = bool(risk_st.get("halted", False))
    rc_reason = str(risk_st.get("halt_reason") or "").strip()

    raw_global = st_map.get("global_halt_reasons")
    global_reasons: list[str] = []
    seen_global: set[str] = set()
    if isinstance(raw_global, (list, tuple)):
        for item in raw_global:
            txt = str(item or "").strip()
            if txt and txt not in seen_global:
                seen_global.add(txt)
                global_reasons.append(txt)

    is_halted = bool(st_map.get("risk_halt", False) or rc_halted)
    in_sched_maint, active_maint_lbl = is_scheduled_polymarket_maintenance_window(now_ts=now_ts)
    expected_maint_tag = (
        f"SCHEDULED_EXCHANGE_MAINTENANCE:{active_maint_lbl}"
        if (in_sched_maint and active_maint_lbl)
        else ""
    )

    maintenance_only = bool(
        is_halted
        and in_sched_maint
        and expected_maint_tag
        and (not rc_halted)
        and (not rc_reason)
        and global_reasons
        and all(reason == expected_maint_tag for reason in global_reasons)
    )

    reason_parts: list[str] = []
    for candidate in ([rc_reason] if rc_reason else []) + global_reasons:
        if candidate not in reason_parts:
            reason_parts.append(candidate)
    if is_halted and not reason_parts:
        halt_reason = "RISK_HALT_ACTIVE"
    else:
        halt_reason = "; ".join(reason_parts)

    return {
        "is_halted": is_halted,
        "maintenance_only": maintenance_only,
        "maintenance_label": active_maint_lbl if maintenance_only else "",
        "halt_reason": halt_reason,
        "global_halt_reasons": global_reasons,
    }

# Canonical Protocol V2/V3 Polymarket fee schedules (verified post-Nov 20, 2026)
DEFAULT_CRYPTO_FEE_RATE: float = 0.010
DEFAULT_CRYPTO_FEE_EXPONENT: float = 1.0
DEFAULT_SPORTS_FEE_RATE: float = 0.050
DEFAULT_SPORTS_FEE_EXPONENT: float = 1.0
DEFAULT_POLITICS_ELECTIONS_FEE_RATE: float = 0.050
DEFAULT_POLITICS_ELECTIONS_FEE_EXPONENT: float = 1.0

# Polymarket 2026 Tiered Maker Rebates Program: 0% below $200,000 30-day maker weighted volume (wV)
MAKER_REBATE_MIN_30D_WV_USD: float = 200_000.0
MAKER_REBATE_ACCOUNT_TIERS_30D_WV: Tuple[Tuple[float, float], ...] = (
    (10_000_000.0, 0.15),
    (4_000_000.0, 0.10),
    (1_000_000.0, 0.07),
    (200_000.0, 0.03),
)

CANONICAL_FEE_SCHEDULES_BPS = {
    "crypto_btc_5m_15m_fees": (500.0, 1.0),
    "crypto_fees": (100.0, 1.0),
    "crypto_fees_v2": (100.0, 1.0),
    "crypto_15_min": (2500.0, 2.0),
    "sports_fees": (200.0, 1.0),
    "sports_fees_v2": (300.0, 1.0),
    "sports_fees_nfl_cfb_oct26": (300.0, 1.0),
    "sports_fees_v3": (500.0, 1.0),
    "politics_elections_fees": (500.0, 1.0),
    "politics_fees": (100.0, 1.0),
    "finance_prices_fees": (500.0, 1.0),
    "tech_fees": (500.0, 1.0),
    "mentions_fees": (100.0, 1.0),
    "culture_fees": (100.0, 1.0),
    "economics_fees": (100.0, 1.0),
    "general_fees": (500.0, 1.0),
    "weather_fees": (100.0, 1.0),
    "weather_fees_v2": (100.0, 1.0),
}

CANONICAL_REBATE_RATES = {
    "zero_fees": 0.0,
    "zero_fee": 0.0,
    "crypto_btc_5m_15m_fees": 0.20,
    "crypto_fees": 0.20,
    "crypto_fees_v2": 0.20,
    "crypto_15_min": 0.20,
    "sports_fees": 0.15,
    "sports_fees_v2": 0.25,
    "sports_fees_nfl_cfb_oct26": 0.15,
    "sports_fees_v3": 0.15,
    "politics_elections_fees": 0.25,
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


def configured_account_30d_maker_wv_usd() -> float:
    """Returns configured account 30-day maker weighted volume in USD (defaults to 0.0 = sub-$200k 0% rebate)."""
    try:
        raw = os.environ.get("PM_ACCOUNT_30D_MAKER_WV_USD", "0.0")
        val = float(raw or 0.0)
        return max(0.0, val) if math.isfinite(val) else 0.0
    except (TypeError, ValueError):
        return 0.0


def account_maker_rebate_tier_rate(rolling_30d_maker_wv_usd: Optional[float] = None) -> float:
    """
    Polymarket 2026 Maker Rebates Program account-tier rate:
      - < $200,000 30d maker weighted volume -> 0.0 (0% rebate)
      - $200k .. <$1M -> 0.03 (3%)
      - $1M .. <$4M -> 0.07 (7%)
      - $4M .. <$10M -> 0.10 (10%)
      - >= $10M -> 0.15 (15%)
    """
    wv = configured_account_30d_maker_wv_usd() if rolling_30d_maker_wv_usd is None else float(rolling_30d_maker_wv_usd or 0.0)
    if not math.isfinite(wv) or wv < MAKER_REBATE_MIN_30D_WV_USD:
        return 0.0
    for min_wv, tier_rate in MAKER_REBATE_ACCOUNT_TIERS_30D_WV:
        if wv >= min_wv:
            return float(tier_rate)
    return 0.0


def extract_order_fill_ids(order_info: Optional[Mapping[str, Any]]) -> list[str]:
    """
    Dec 14, 2026 Nex-safe order fill ID extractor:
    Prefers `fill_ids` / `trades` / `trade_ids`, keeping deprecated `associate_trades` only as legacy fallback.
    """
    if not isinstance(order_info, Mapping):
        return []
    for k in ("fill_ids", "trades", "trade_ids", "associate_trades"):
        raw = order_info.get(k)
        if isinstance(raw, (list, tuple)) and len(raw) > 0:
            out = [str(x).strip() for x in raw if x is not None and str(x).strip()]
            if out:
                return out
    return []


def extract_order_avg_fill_price(order_info: Optional[Mapping[str, Any]], fallback_px: float = 0.0) -> float:
    """
    Dec 14, 2026 Nex-safe average fill price extractor:
    Prefers `avg_fill_price` / `fill_avg_price` / `trades_avg_price`, falling back to legacy
    `associate_trades_avg_price`, then `price`, then `fallback_px`.
    """
    if isinstance(order_info, Mapping):
        for k in ("avg_fill_price", "fill_avg_price", "trades_avg_price", "associate_trades_avg_price", "price"):
            v = order_info.get(k)
            if v not in (None, ""):
                try:
                    f = float(v)
                    if math.isfinite(f) and f > 0.0:
                        return f
                except (TypeError, ValueError):
                    pass
    try:
        fb = float(fallback_px)
        return fb if math.isfinite(fb) else 0.0
    except (TypeError, ValueError):
        return 0.0


def canonical_tick_size(
    price: float,
    explicit_tick: Optional[float] = None,
    *,
    enforce_explicit_coarse: bool = True,
) -> float:
    """
    Returns canonical Polymarket CLOB tick size for `price`.
    - When `explicit_tick` is valid (`0.0001`, `0.001`, `0.01`, `0.1`) and `enforce_explicit_coarse=True`,
      an explicit `0.01` override from CLOB `/tick-size` or 400 rejection is NEVER downgraded to `0.001`.
    - Preserves `0.0001` sub-millicent tick markets cleanly (`PCL-069`).
    - Otherwise applies Polymarket's standard extreme-price boundary:
      `price >= 0.96 - 1e-9 or price <= 0.04 + 1e-9` -> `0.001`, else `0.01`.
    """
    p = float(price)
    if explicit_tick is not None:
        try:
            et = float(explicit_tick)
            if et > 0.0 and math.isfinite(et):
                if et <= 0.00015:
                    return 0.0001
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
    p_raw = float(price)
    tk = canonical_tick_size(p_raw, explicit_tick=tick_size, enforce_explicit_coarse=enforce_explicit_coarse)
    lo_bound = 0.0001 if tk <= 0.00015 else 0.001
    hi_bound = round(1.0 - lo_bound, 4)
    p = max(lo_bound, min(hi_bound, p_raw))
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
    rolling_30d_maker_wv_usd: Optional[float] = None,
) -> float:
    """
    Exact Polymarket Protocol V2 maker rebate per filled share:
      `rebate_rate * r * (p * (1 - p))^exp`
    When `rolling_30d_maker_wv_usd` is supplied, enforces the 2026 `$200,000` 30-day maker
    weighted volume floor (`0.0` below `$200k`, `3%..15%` tiered above).
    """
    fee_ps = compute_v2_taker_fee_per_share(price, fee_rate, fee_exponent)
    if fee_ps <= 0.0:
        return 0.0
    if rolling_30d_maker_wv_usd is not None:
        tier_rr = account_maker_rebate_tier_rate(rolling_30d_maker_wv_usd)
        if tier_rr <= 0.0:
            return 0.0
        return float(tier_rr * fee_ps)
    rr = canonical_rebate_rate_for_fee_type(
        fee_type,
        fee_rate_bps=fee_rate_bps,
        fee_exponent=fee_exponent,
        explicit_rebate_rate=rebate_rate,
    )
    return float(rr * fee_ps)


def estimate_maker_rebate_share_frac(
    fee_rate_bps: float,
    fee_exponent: float = 1.0,
    *,
    rolling_30d_maker_wv_usd: Optional[float] = None,
) -> float:
    """Wrapper returning Polymarket V2 maker rebate share fraction (`0.0` when `fee_rate_bps <= 0` or sub-`$200k` 30d wV)."""
    try:
        bps = float(fee_rate_bps)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(bps) or bps <= 0.0:
        return 0.0
    if rolling_30d_maker_wv_usd is not None:
        return account_maker_rebate_tier_rate(rolling_30d_maker_wv_usd)
    return canonical_rebate_rate_for_fee_type(fee_rate_bps=bps, fee_exponent=fee_exponent)


def estimate_maker_rebate_per_share(
    price: float,
    fee_rate_bps: float,
    fee_exponent: float = 1.0,
    *,
    rolling_30d_maker_wv_usd: Optional[float] = None,
) -> float:
    """Wrapper returning Polymarket V2 maker rebate per share (`0.0` when `fee_rate_bps <= 0` or sub-`$200k` 30d wV)."""
    try:
        bps = float(fee_rate_bps)
        px = float(price)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(bps) or bps <= 0.0 or not (0.0 < px < 1.0):
        return 0.0
    share_frac = estimate_maker_rebate_share_frac(
        fee_rate_bps=bps,
        fee_exponent=fee_exponent,
        rolling_30d_maker_wv_usd=rolling_30d_maker_wv_usd,
    )
    return compute_v2_maker_rebate_per_share(
        price=px,
        fee_rate=bps / 10_000.0,
        fee_exponent=fee_exponent,
        rebate_rate=share_frac,
        fee_rate_bps=bps,
    )
