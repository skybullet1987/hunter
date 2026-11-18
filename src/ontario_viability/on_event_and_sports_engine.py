"""Ontario Read-Only Event & P2P Sports Viability Engine (STX Ontario, ForecastEx, Kalshi)."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Callable, Mapping, Sequence
import csv
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import io
import json
import math
import os
from pathlib import Path
import re
import ssl
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import zipfile

try:
    import aiohttp as _aiohttp
except ImportError:  # pragma: no cover
    _aiohttp = None  # type: ignore[assignment]

try:
    import orjson as _orjson
except ImportError:  # pragma: no cover
    _orjson = None  # type: ignore[assignment]

try:
    import websockets as _websockets
except ImportError:  # pragma: no cover
    _websockets = None  # type: ignore[assignment]

from src.ontario_viability.models import (
    ArbSignalRecord,
    BookRollup5m,
    VenueHealthSnapshot,
)
from src.ontario_viability.telemetry_store import (
    DEFAULT_ENV_PATH,
    OntarioTelemetryStore,
    load_ontario_env,
)

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DominusOntarioViability/1.0"
ENGINE_NAME = "ON_EVENT_SPORTS"
CLIP_SIZES: tuple[float, ...] = (100.0, 500.0, 2000.0)
STX_COMMISSION_RATE: float = 0.0
STX_TAKER_FEE_FACTOR: float = 0.10
FORECASTEX_FEE_PER_SIDE: float = 0.005
FORECASTEX_COUPON_APY: float = 0.0338
MIN_RECORD_EDGE_BPS: float = -10.0

STX_API_BASE_URL = "https://api.on.stxapp.ca"
STX_APPS_DATA_URL = "https://apps.on.stxapp.ca/api/data/markets"
STX_WS_URL = "wss://api.on.stxapp.ca/socket/websocket?vsn=2.0.0"
FORECASTEX_BASE_URL = "https://forecastex.com"
KALSHI_API_BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"

KALSHI_TARGET_SERIES: tuple[str, ...] = (
    "KXFED",
    "KXFEDDECISION",
    "KXCPI",
    "KXCPIYOY",
    "KXCPICORE",
    "KXCPICOREYOY",
    "KXGDP",
    "KXU3",
    "KXPAYROLLS",
    "KXBTCD",
    "KXBTC",
    "KXETHD",
    "KXETH",
    "KXINX",
    "KXNASDAQ100",
    "KXHIGHNY",
    "KXHIGHMIA",
    "KXHIGHLAX",
    "KXHIGHCHI",
    "KXHIGHAUS",
    "KXHIGHPHIL",
)

_MONTH_TO_NUM: dict[str, str] = {
    "JAN": "01", "FEB": "02", "MAR": "03", "APR": "04",
    "MAY": "05", "JUN": "06", "JUL": "07", "AUG": "08",
    "SEP": "09", "OCT": "10", "NOV": "11", "DEC": "12",
}

_STX_MEX_RULES: frozenset[str] = frozenset({
    "home_winner",
    "away_winner",
    "draw",
    "home_winner_regulation_3way",
    "away_winner_regulation_3way",
    "draw_regulation_3way",
    "superbowl_champion",
    "stanley_cup_champion",
    "finals_winner",
    "race_winner",
})
_STX_3WAY_RULES: frozenset[str] = frozenset({
    "home_winner_regulation_3way",
    "away_winner_regulation_3way",
    "draw_regulation_3way",
})
_STX_FUTURES_RULES: frozenset[str] = frozenset({
    "superbowl_champion",
    "stanley_cup_champion",
    "finals_winner",
    "race_winner",
})
_STX_DEFAULT_MAX_PAGES: int = 150
_STX_WS_MAX_PENDING_TOPICS: int = 1500


def _first_not_none(*values: Any) -> Any:
    for val in values:
        if val is not None:
            return val
    return None


def _normalize_team_slug(label: str) -> str:
    cleaned = re.sub(r"\s*[+-]?\d+(?:\.\d+)?\s*$", "", str(label or "").strip())
    return re.sub(r"[^a-z0-9]+", "", cleaned.lower())


def _dumps_json(obj: Any) -> str:
    if _orjson is not None:
        return _orjson.dumps(obj).decode("utf-8")
    return json.dumps(obj, separators=(",", ":"), sort_keys=True)


def kalshi_taker_fee(price: float) -> float:
    """Exact Kalshi parabolic taker fee: ceil(0.07 * P * (1 - P) * 100) / 100 per contract."""
    p = float(price)
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return math.ceil(0.07 * p * (1.0 - p) * 100.0 - 1e-12) / 100.0


kalshi_fee_per_contract = kalshi_taker_fee
compute_kalshi_fee = kalshi_taker_fee
_kalshi_taker_fee = kalshi_taker_fee


def stx_parabolic_taker_fee(
    price: float,
    fee_factor: float = STX_TAKER_FEE_FACTOR,
    *,
    is_maker: bool = False,
) -> float:
    """June 22, 2026 STX Ontario schedule: 0% Maker; upfront Taker ceil(f * p * (1 - p) * 100) / 100."""
    p = float(price)
    if is_maker or p <= 0.0 or p >= 1.0 or fee_factor <= 0.0:
        return 0.0
    return math.ceil(float(fee_factor) * p * (1.0 - p) * 100.0 - 1e-12) / 100.0


def stx_net_win_payout(price: float, commission_rate: float = STX_COMMISSION_RATE) -> float:
    """Winning STX leg payout per $1.00-par CAD share (`1.00` under June 2026 `0%` win commission)."""
    p = max(0.0001, min(0.9999, float(price)))
    return 1.0 - max(0.0, float(commission_rate)) * (1.0 - p)


def forecastex_coupon_credit(
    price: float,
    days_to_expiry: float,
    apy: float = FORECASTEX_COUPON_APY,
) -> float:
    """ForecastEx 3.38% APY daily-accruing collateral coupon credit per contract."""
    p = max(0.0, min(1.0, float(price)))
    d = max(0.0, float(days_to_expiry))
    return p * max(0.0, float(apy)) * (d / 365.0)


@dataclass(slots=True)
class PriceLevel:
    price: float
    size: float


@dataclass
class EventMarketBook:
    venue: str
    market_id: str
    event_key: str
    title: str
    currency: str
    status: str = "OPEN"
    in_play: bool = False
    mutually_exclusive_group: str = ""
    outcome_label: str = "YES"
    market_kind: str = "BINARY"
    line_value: float | None = None
    upper_line_value: float | None = None
    team_key: str = ""
    opponent_key: str = ""
    canonical_cross_key: str = ""
    end_ts: int | None = None
    yes_bids: list[PriceLevel] = field(default_factory=list)
    yes_asks: list[PriceLevel] = field(default_factory=list)
    no_bids: list[PriceLevel] = field(default_factory=list)
    no_asks: list[PriceLevel] = field(default_factory=list)
    explicit_two_sided_asks: bool = False
    live_executable_quote: bool = True
    quote_ts_ms: int = 0
    hydrated: bool = False
    last_update_ms: int = 0
    prev_mid: float = 0.0
    quote_velocity_bps_per_s: float = 0.0

    def spread_bps(self) -> float:
        if self.yes_bids and self.yes_asks and self.yes_asks[0].price > 0:
            b = self.yes_bids[0].price
            a = self.yes_asks[0].price
            mid = max(0.01, 0.5 * (a + b))
            return max(0.0, ((a - b) / mid) * 10_000.0)
        return 120.0

    def top_ask_notional(self, side: str = "YES") -> float:
        lvls = self.yes_asks if side == "YES" else self.no_asks
        if not lvls:
            return 0.0
        return lvls[0].price * lvls[0].size


@dataclass
class _RollupAccum:
    bucket_start_ms: int
    venue: str
    instrument_id: str
    currency: str
    sample_count: int = 0
    sum_spread_bps: float = 0.0
    min_spread_bps: float = 1e9
    sum_top_bid_notional: float = 0.0
    sum_top_ask_notional: float = 0.0
    maker_fee_bps: float = 0.0
    taker_fee_bps: float = 0.0
    last_update_ms: int = 0

    def to_model(self) -> BookRollup5m:
        n = max(1, self.sample_count)
        return BookRollup5m(
            bucket_start_ms=self.bucket_start_ms,
            venue=self.venue,
            instrument_id=self.instrument_id,
            currency=self.currency,
            sample_count=self.sample_count,
            avg_spread_bps=round(self.sum_spread_bps / n, 4),
            min_spread_bps=round(0.0 if self.min_spread_bps >= 1e8 else self.min_spread_bps, 4),
            avg_top_bid_notional=round(self.sum_top_bid_notional / n, 4),
            avg_top_ask_notional=round(self.sum_top_ask_notional / n, 4),
            maker_fee_bps=round(self.maker_fee_bps, 4),
            taker_fee_bps=round(self.taker_fee_bps, 4),
            last_update_ms=self.last_update_ms,
        )


def walk_ask_levels(
    levels: Sequence[PriceLevel],
    shares: float,
    fee_fn: Callable[[float], float] | None = None,
) -> tuple[float, float, float] | None:
    """Walks ascending L2 ask levels for `shares`, returning `(principal_cost, total_fee, vwap)`."""
    if shares <= 0.0 or not levels:
        return None
    rem = shares
    cost = 0.0
    fees = 0.0
    for lvl in levels:
        if lvl.size <= 0.0 or lvl.price <= 0.0:
            continue
        take = min(rem, lvl.size)
        cost += take * lvl.price
        if fee_fn is not None:
            fees += take * fee_fn(lvl.price)
        rem -= take
        if rem <= 1e-8:
            break
    if rem > 1e-5:
        return None
    return (cost, fees, cost / shares)


def solve_stx_equalized_bundle(
    ladders: Sequence[Sequence[PriceLevel]],
    clip_notional: float,
    commission_rate: float = STX_COMMISSION_RATE,
    *,
    fee_factor: float = STX_TAKER_FEE_FACTOR,
    is_maker_legs: Sequence[bool] | None = None,
) -> dict[str, Any] | None:
    """
    Solves equalized-payout bundle across STX L2 ask ladders.
    Supports June 22, 2026 STX schedule (`0%` Maker + parabolic upfront Taker `ceil(f * p * (1 - p) * 100) / 100`,
    `0%` win commission) as well as explicit legacy `commission_rate > 0`.
    """
    k = len(ladders)
    if k < 2 or clip_notional <= 0.0 or any(not lad for lad in ladders):
        return None
    maker_flags = (
        [bool(is_maker_legs[i]) for i in range(k)]
        if is_maker_legs is not None and len(is_maker_legs) == k
        else [False] * k
    )

    max_leg_payouts: list[float] = []
    for lad in ladders:
        tot_sh = sum(lvl.size for lvl in lad if lvl.size > 0 and 0.0 < lvl.price < 1.0)
        if tot_sh <= 0.0:
            return None
        tot_cost = sum(lvl.size * lvl.price for lvl in lad if lvl.size > 0 and 0.0 < lvl.price < 1.0)
        vwap_all = tot_cost / tot_sh
        max_leg_payouts.append(tot_sh * stx_net_win_payout(vwap_all, commission_rate))
    max_w = min(max_leg_payouts)
    if max_w <= 0.0:
        return None

    # Compute exact max executable bundle notional at max_w
    exec_depth = 0.0
    for lad in ladders:
        tot_sh = sum(lvl.size for lvl in lad if lvl.size > 0 and 0.0 < lvl.price < 1.0)
        tot_cost = sum(lvl.size * lvl.price for lvl in lad if lvl.size > 0 and 0.0 < lvl.price < 1.0)
        v_est = stx_net_win_payout(tot_cost / tot_sh, commission_rate)
        q_cap = min(tot_sh, max_w / v_est)
        wres = walk_ask_levels(lad, q_cap)
        if wres is None:
            return None
        exec_depth += wres[0]
    if exec_depth + 1e-5 < clip_notional:
        return None

    vwaps = [lad[0].price for lad in ladders]
    shares = [0.0] * k
    for _ in range(5):
        net_rates = [stx_net_win_payout(p, commission_rate) for p in vwaps]
        unit_cost = sum(vwaps[i] / net_rates[i] for i in range(k))
        if unit_cost <= 0.0:
            return None
        target_w = clip_notional / unit_cost
        shares = [target_w / net_rates[i] for i in range(k)]
        new_vwaps: list[float] = []
        for i in range(k):
            wres = walk_ask_levels(ladders[i], shares[i])
            if wres is None:
                return None
            new_vwaps.append(wres[2])
        vwaps = new_vwaps

    leg_costs = [shares[i] * vwaps[i] for i in range(k)]
    total_cost = sum(leg_costs)
    if total_cost <= 0.0:
        return None
    # Final micro-rescale so total_cost == clip_notional
    scale = clip_notional / total_cost
    shares = [q * scale for q in shares]
    final_vwaps: list[float] = []
    final_costs: list[float] = []
    total_upfront_fees = 0.0
    for i in range(k):
        eff_fee_fn = None if (maker_flags[i] or commission_rate > 0.0) else (lambda px, _ff=fee_factor: stx_parabolic_taker_fee(px, _ff, is_maker=False))
        wres = walk_ask_levels(ladders[i], shares[i], fee_fn=eff_fee_fn)
        if wres is None:
            return None
        final_costs.append(wres[0])
        total_upfront_fees += wres[1]
        final_vwaps.append(wres[2])

    total_cost = sum(final_costs)
    leg_net_payouts = [shares[i] * stx_net_win_payout(final_vwaps[i], commission_rate) for i in range(k)]
    guaranteed_net_payout = min(leg_net_payouts)
    net_profit = guaranteed_net_payout - total_cost - total_upfront_fees
    net_edge_bps = (net_profit / total_cost) * 10_000.0

    sum_vwap = sum(final_vwaps)
    gross_edge_bps = ((1.0 / sum_vwap) - 1.0) * 10_000.0 if sum_vwap > 0.0 else 0.0
    fee_bps = max(0.0, gross_edge_bps - net_edge_bps)

    return {
        "shares": shares,
        "vwaps": final_vwaps,
        "total_cost": total_cost,
        "total_upfront_fees": total_upfront_fees,
        "guaranteed_net_payout": guaranteed_net_payout,
        "middle_payout": sum(leg_net_payouts),
        "gross_edge_bps": gross_edge_bps,
        "fee_bps": fee_bps,
        "net_edge_bps_0ms": net_edge_bps,
        "net_profit_0ms": net_profit,
        "executable_depth_notional": exec_depth,
    }


def solve_par_event_bundle(
    legs: Sequence[tuple[Sequence[PriceLevel], Callable[[float], float], float | None]],
    clip_notional: float,
) -> dict[str, Any] | None:
    """
    Solves equal-share $1.00-par event bundle across `legs` = `(ask_levels, fee_fn, fx_days_to_expiry)`.
    Walks exact piecewise-linear L2 depth so sum(principal_cost) == clip_notional.
    """
    if len(legs) < 2 or clip_notional <= 0.0:
        return None
    max_shares_list: list[float] = []
    for lvls, _, _ in legs:
        if not lvls:
            return None
        sh = sum(lvl.size for lvl in lvls if lvl.size > 0.0 and 0.0 < lvl.price < 1.0)
        if sh <= 0.0:
            return None
        max_shares_list.append(sh)
    q_max = min(max_shares_list)

    def _cost_at(q: float) -> float | None:
        tot = 0.0
        for lvls, _, _ in legs:
            w = walk_ask_levels(lvls, q)
            if w is None:
                return None
            tot += w[0]
        return tot

    exec_depth = _cost_at(q_max)
    if exec_depth is None or exec_depth + 1e-5 < clip_notional:
        return None

    lo, hi = 1e-6, q_max
    for _ in range(34):
        mid = 0.5 * (lo + hi)
        c_mid = _cost_at(mid)
        if c_mid is None or c_mid > clip_notional:
            hi = mid
        else:
            lo = mid
    q_star = 0.5 * (lo + hi)

    total_principal = 0.0
    total_fees = 0.0
    total_coupon = 0.0
    vwaps: list[float] = []
    for lvls, fee_fn, fx_days in legs:
        w = walk_ask_levels(lvls, q_star, fee_fn=fee_fn)
        if w is None:
            return None
        c_i, f_i, v_i = w
        total_principal += c_i
        total_fees += f_i
        vwaps.append(v_i)
        if fx_days is not None and fx_days > 0.0:
            total_coupon += q_star * forecastex_coupon_credit(v_i, fx_days)

    if total_principal <= 0.0:
        return None
    gross_payout = q_star * 1.0 + total_coupon
    gross_profit = gross_payout - total_principal
    net_profit = gross_profit - total_fees
    gross_edge_bps = (gross_profit / total_principal) * 10_000.0
    fee_bps = (total_fees / total_principal) * 10_000.0
    net_edge_bps = (net_profit / total_principal) * 10_000.0

    return {
        "shares": q_star,
        "vwaps": vwaps,
        "total_principal": total_principal,
        "total_fees": total_fees,
        "total_coupon": total_coupon,
        "gross_edge_bps": gross_edge_bps,
        "fee_bps": fee_bps,
        "net_edge_bps_0ms": net_edge_bps,
        "net_profit_0ms": net_profit,
        "executable_depth_notional": exec_depth,
    }


def verify_kalshi_bracket_threshold_box(
    *,
    bracket_low: float,
    bracket_high: float,
    low_threshold: float,
    high_threshold: float,
    box_variant: str = "BOX2",
) -> tuple[bool, float, str]:
    """
    Verifies Kalshi (`between [a, b]` vs `greater > k`) 3-leg payoff over continuous R:
      - `BOX1` (`NO(>k_lo) + YES([a, b]) + YES(>k_hi)`): HARD-VETOED (`$0.00` Triple-Zero
        in `(k_lo, a)` under unrounded 60s average BRTI).
      - `BOX2` (`NO([a, b]) + YES(>k_lo) + NO(>k_hi)`): strictly `$2.00` minimum payout
        (`$3.00` in `(k_lo, a)` / `(b, k_hi]`) whenever `k_lo < a <= b <= k_hi`.
    """
    if str(box_variant).upper() == "BOX1":
        return (False, 0.0, "KALSHI_BOX1_UNROUNDED_TRIPLE_ZERO_VETO")
    a = float(bracket_low)
    b = float(bracket_high)
    k_lo = float(low_threshold)
    k_hi = float(high_threshold)
    if k_lo >= a - 1e-9 or a > b + 1e-9 or b > k_hi + 1e-9:
        return (False, 1.0, "KALSHI_BOX2_BOUNDARY_GAP")
    test_pts = (
        k_lo - 1.0,
        k_lo,
        0.5 * (k_lo + a),
        a,
        0.5 * (a + b),
        b,
        0.5 * (b + k_hi),
        k_hi,
        k_hi + 1.0,
    )
    min_pay = 10.0
    for x in test_pts:
        no_br = 0.0 if (a - 1e-12 <= x <= b + 1e-12) else 1.0
        yes_lo = 1.0 if x > k_lo else 0.0
        no_hi = 0.0 if x > k_hi else 1.0
        min_pay = min(min_pay, no_br + yes_lo + no_hi)
    if min_pay < 2.0 - 1e-9:
        return (False, min_pay, "KALSHI_BOX2_MIN_PAYOUT_BELOW_2")
    return (True, min_pay, "OK")


def solve_kalshi_box2_bundle(
    legs: Sequence[tuple[Sequence[PriceLevel], Callable[[float], float]]],
    clip_notional: float,
) -> dict[str, Any] | None:
    """Solves 3-leg `KALSHI_BOX2` (`min_payout = $2.00 * shares`) across L2 ask ladders."""
    if len(legs) != 3 or clip_notional <= 0.0:
        return None
    q_max_list: list[float] = []
    for lvls, _ in legs:
        sh = sum(lvl.size for lvl in lvls if lvl.size > 0.0 and 0.0 < lvl.price < 1.0)
        if sh <= 0.0:
            return None
        q_max_list.append(sh)
    q_max = min(q_max_list)

    def _cost_at(q: float) -> float | None:
        tot = 0.0
        for lvls, _ in legs:
            w = walk_ask_levels(lvls, q)
            if w is None:
                return None
            tot += w[0]
        return tot

    exec_depth = _cost_at(q_max)
    if exec_depth is None or exec_depth + 1e-5 < clip_notional:
        return None
    lo, hi = 1e-6, q_max
    for _ in range(34):
        mid = 0.5 * (lo + hi)
        cm = _cost_at(mid)
        if cm is None or cm > clip_notional:
            hi = mid
        else:
            lo = mid
    q_star = 0.5 * (lo + hi)
    total_principal = 0.0
    total_fees = 0.0
    vwaps: list[float] = []
    for lvls, fee_fn in legs:
        w = walk_ask_levels(lvls, q_star, fee_fn=fee_fn)
        if w is None:
            return None
        total_principal += w[0]
        total_fees += w[1]
        vwaps.append(w[2])
    if total_principal <= 0.0:
        return None
    gross_payout = 2.0 * q_star
    gross_profit = gross_payout - total_principal
    net_profit = gross_profit - total_fees
    return {
        "shares": q_star,
        "vwaps": vwaps,
        "total_principal": total_principal,
        "total_fees": total_fees,
        "gross_edge_bps": (gross_profit / total_principal) * 10_000.0,
        "fee_bps": (total_fees / total_principal) * 10_000.0,
        "net_edge_bps_0ms": (net_profit / total_principal) * 10_000.0,
        "net_profit_0ms": net_profit,
        "executable_depth_notional": exec_depth,
    }


def _decode_ed25519_bytes(raw_bytes: bytes) -> Any | None:
    """Attempts to decode raw bytes (PEM, OpenSSH, PKCS#8 DER, 32B seed, or 64B keypair) into Ed25519PrivateKey."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    if not raw_bytes:
        return None
    b_txt = raw_bytes.strip()
    if b_txt.startswith(b"-----BEGIN OPENSSH"):
        try:
            k = serialization.load_ssh_private_key(b_txt, password=None)
            return k if isinstance(k, Ed25519PrivateKey) else None
        except Exception:
            return None
    if b_txt.startswith(b"-----BEGIN"):
        try:
            k = serialization.load_pem_private_key(b_txt, password=None)
            return k if isinstance(k, Ed25519PrivateKey) else None
        except Exception:
            return None
    if len(raw_bytes) == 32:
        return Ed25519PrivateKey.from_private_bytes(raw_bytes)
    if len(raw_bytes) == 64:
        return Ed25519PrivateKey.from_private_bytes(raw_bytes[:32])
    if len(raw_bytes) >= 44 and raw_bytes[0] == 0x30:
        try:
            k = serialization.load_der_private_key(raw_bytes, password=None)
            if isinstance(k, Ed25519PrivateKey):
                return k
        except Exception:
            if len(raw_bytes) == 48:
                return Ed25519PrivateKey.from_private_bytes(raw_bytes[-32:])
    return None


def _parse_ed25519_candidate(raw_val: str, *, strict_structured_only: bool = False) -> Any | None:
    """
    Parses an Ed25519 private key from any common STX credential representation:
      - 32-byte hex (64 hex chars) or 32-byte base64/urlsafe-base64 seed
      - 64-byte keypair hex (128 hex chars) or 64-byte base64 (first 32 bytes = seed)
      - 48-byte PKCS#8 DER hex/base64 (`MC4CAQAw...`)
      - Inline PEM / OpenSSH key (including escaped `\\n`) or path to key file
    """
    s = (raw_val or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        s = s[1:-1].strip()
    if not s:
        return None

    s_unesc = s.replace("\\r\\n", "\n").replace("\\n", "\n").strip()
    if "-----BEGIN" in s_unesc:
        return _decode_ed25519_bytes(s_unesc.encode("utf-8"))

    if "\n" not in s_unesc and len(s_unesc) <= 512:
        try:
            kp = Path(s_unesc).expanduser()
            if kp.is_file():
                fb = kp.read_bytes()
                k_file = _decode_ed25519_bytes(fb)
                if k_file is not None:
                    return k_file
                return _parse_ed25519_candidate(fb.decode("ascii", errors="ignore").strip(), strict_structured_only=False)
        except OSError:
            pass

    if strict_structured_only:
        # Only accept unambiguous PKCS#8 DER (`MC4CAQAw...`) when inspecting an ID/token field
        compact = re.sub(r"\s+", "", s_unesc)
        if compact.startswith("MC4CAQAw"):
            padded = compact + ("=" * ((-len(compact)) % 4))
            try:
                der_b = base64.urlsafe_b64decode(padded) if ("-" in compact or "_" in compact) else base64.b64decode(padded)
                return _decode_ed25519_bytes(der_b)
            except Exception:
                return None
        return None

    h = s_unesc[2:] if s_unesc.lower().startswith("0x") else s_unesc
    if len(h) in (64, 96, 128) and re.fullmatch(r"[0-9a-fA-F]+", h):
        return _decode_ed25519_bytes(bytes.fromhex(h))

    compact = re.sub(r"\s+", "", s_unesc)
    if len(compact) >= 40 and re.fullmatch(r"[A-Za-z0-9+/=_-]+", compact):
        padded = compact + ("=" * ((-len(compact)) % 4))
        try:
            raw_b = (
                base64.urlsafe_b64decode(padded)
                if ("-" in compact or "_" in compact)
                else base64.b64decode(padded, validate=True)
            )
            return _decode_ed25519_bytes(raw_b)
        except Exception:
            return None
    return None


def _load_stx_ed25519_private_key(env_cfg: Mapping[str, str]) -> Any | None:
    for field_name in ("STX_SECRET_KEY", "STX_ED25519_SEED_HEX", "STX_ED25519_KEY_FILE"):
        val = (env_cfg.get(field_name) or "").strip()
        if val:
            k = _parse_ed25519_candidate(val, strict_structured_only=False)
            if k is not None:
                return k
    for id_field in ("STX_API_KEY_ID", "STX_APPS_DATA_TOKEN"):
        val = (env_cfg.get(id_field) or "").strip()
        if val:
            k = _parse_ed25519_candidate(val, strict_structured_only=True)
            if k is not None:
                return k
    return None


def _load_stx_ed25519_sign_fn(env_cfg: Mapping[str, str]) -> Callable[[bytes], bytes] | None:
    """Loads Ed25519 signing function across all supported STX key fields and encodings."""
    priv = _load_stx_ed25519_private_key(env_cfg)
    return priv.sign if priv is not None else None


def build_stx_get_headers(
    path_with_query: str,
    env_cfg: Mapping[str, str],
    *,
    ts_ms: int | None = None,
) -> tuple[dict[str, str], str]:
    """Builds read-only GET headers for STX Ontario across Ed25519, HMAC, Apps Bearer, or Single-Token modes."""
    apps_tok = (env_cfg.get("STX_APPS_DATA_TOKEN") or "").strip()
    key_id = (env_cfg.get("STX_API_KEY_ID") or "").strip()
    secret_raw = (env_cfg.get("STX_SECRET_KEY") or "").strip()
    p_clean = path_with_query if path_with_query.startswith("/") else f"/{path_with_query}"

    priv = None
    try:
        priv = _load_stx_ed25519_private_key(env_cfg)
    except Exception:
        priv = None

    if priv is not None:
        from cryptography.hazmat.primitives import serialization

        eff_id = key_id or apps_tok
        if not eff_id or _parse_ed25519_candidate(eff_id, strict_structured_only=True) is not None:
            eff_id = (
                priv.public_key()
                .public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
                .hex()
            )
        stamp = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
        sig = base64.b64encode(priv.sign(f"{stamp}GET{p_clean}".encode("utf-8"))).decode("ascii")
        return (
            {
                "User-Agent": USER_AGENT,
                "X-STX-ACCESS-KEY": eff_id,
                "X-STX-ACCESS-TIMESTAMP": str(stamp),
                "X-STX-ACCESS-SIGNATURE": sig,
                "X-STX-Key-Id": eff_id,
                "X-STX-Timestamp": str(stamp),
                "X-STX-Signature": sig,
                "X-API-Key": eff_id,
                "Authorization": f"Bearer {eff_id}",
            },
            "ED25519_SIGNED",
        )

    if apps_tok:
        return (
            {
                "User-Agent": USER_AGENT,
                "Authorization": f"Bearer {apps_tok}",
                "X-API-Key": apps_tok,
                "X-STX-ACCESS-KEY": apps_tok,
                "X-STX-Key-Id": apps_tok,
            },
            "APPS_DATA_TOKEN",
        )

    if key_id and secret_raw and priv is None:
        stamp = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
        mac = base64.b64encode(
            hmac.new(secret_raw.encode("utf-8"), f"{stamp}GET{p_clean}".encode("utf-8"), hashlib.sha256).digest()
        ).decode("ascii")
        return (
            {
                "User-Agent": USER_AGENT,
                "Authorization": f"Bearer {key_id}",
                "X-API-Key": key_id,
                "X-STX-ACCESS-KEY": key_id,
                "X-STX-ACCESS-TIMESTAMP": str(stamp),
                "X-STX-ACCESS-SIGNATURE": mac,
                "X-STX-Key-Id": key_id,
                "X-STX-Timestamp": str(stamp),
                "X-STX-Signature": mac,
            },
            "API_KEY_HEADER",
        )

    single_tok = key_id or (secret_raw if priv is None else "")
    if single_tok:
        return (
            {
                "User-Agent": USER_AGENT,
                "Authorization": f"Bearer {single_tok}",
                "X-API-Key": single_tok,
                "X-STX-ACCESS-KEY": single_tok,
                "X-STX-Key-Id": single_tok,
            },
            "API_KEY_HEADER",
        )

    return ({"User-Agent": USER_AGENT}, "KEYLESS")


def _parse_iso_ts(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, (int, float)) and val > 0:
        iv = int(val)
        if iv > 10**14:
            return iv // 1_000_000
        if iv > 10**11:
            return iv // 1_000
        return iv
    s = str(val).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return int(datetime.fromisoformat(s).timestamp())
    except Exception:
        return None


def _norm_price_levels(raw_rows: Any, *, desc: bool, max_levels: int = 10) -> list[PriceLevel]:
    if not isinstance(raw_rows, Sequence) or isinstance(raw_rows, (str, bytes)):
        return []
    parsed: dict[float, float] = {}
    raw_pairs: list[tuple[float, float]] = []
    for row in raw_rows:
        try:
            if isinstance(row, Mapping):
                p_raw = row.get("price", row.get("p"))
                q_raw = row.get("size", row.get("q", row.get("quantity")))
                if p_raw is None or q_raw is None:
                    continue
                px, qty = float(p_raw), float(q_raw)
            elif isinstance(row, (list, tuple)) and len(row) >= 2:
                px, qty = float(row[0]), float(row[1])
            else:
                continue
            if qty > 0.0 and px > 0.0:
                raw_pairs.append((px, qty))
        except (TypeError, ValueError):
            continue

    if not raw_pairs:
        return []
    scale = 1.0
    max_px = max(p for p, _ in raw_pairs)
    if max_px > 100.0:
        scale = 10_000.0
    elif max_px > 1.0:
        scale = 100.0

    for px, qty in raw_pairs:
        p_norm = round(px / scale, 6)
        if 0.0001 <= p_norm <= 0.9999:
            parsed[p_norm] = parsed.get(p_norm, 0.0) + qty

    ordered = sorted(parsed.items(), key=lambda kv: kv[0], reverse=desc)[:max_levels]
    return [PriceLevel(price=p, size=round(q, 4)) for p, q in ordered]


def _fmt_strike_key(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{round(val, 4):g}"


def _build_fx_canonical_cross_key(pid: str, period_tok: str, strike: float | None, end_ts: int | None) -> str:
    if strike is None:
        return ""
    u_pid = pid.upper()
    # Period formats on ForecastEx: MMYY (e.g. 1126), MMDDYY (e.g. 121026), MMDDYYHH (e.g. 11122601), Q426
    ym = ""
    ymd = ""
    ymdh = ""
    qtr = ""
    if re.fullmatch(r"\d{4}", period_tok):
        ym = f"20{period_tok[2:4]}-{period_tok[0:2]}"
    elif re.fullmatch(r"20\d{2}(0[1-9]|1[0-2])", period_tok):
        ym = f"{period_tok[:4]}-{period_tok[4:6]}"
    elif re.fullmatch(r"\d{6}", period_tok):
        ym = f"20{period_tok[4:6]}-{period_tok[0:2]}"
        ymd = f"20{period_tok[4:6]}-{period_tok[0:2]}-{period_tok[2:4]}"
    elif re.fullmatch(r"20\d{2}(0[1-9]|1[0-2])\d{2}", period_tok):
        ym = f"{period_tok[:4]}-{period_tok[4:6]}"
        ymd = f"{period_tok[:4]}-{period_tok[4:6]}-{period_tok[6:8]}"
    elif re.fullmatch(r"\d{8}", period_tok):
        ymd = f"20{period_tok[4:6]}-{period_tok[0:2]}-{period_tok[2:4]}"
        ymdh = f"{ymd}H{period_tok[6:8]}"
    elif re.fullmatch(r"[A-Za-z]{3}\d{2}", period_tok) and period_tok[:3].upper() in _MONTH_TO_NUM:
        ym = f"20{period_tok[3:5]}-{_MONTH_TO_NUM[period_tok[:3].upper()]}"
    elif re.fullmatch(r"Q[1-4]\d{2}", period_tok.upper()):
        qtr = f"20{period_tok[2:4]}-{period_tok[:2].upper()}"

    if end_ts and not ymdh and u_pid in ("CFBTC", "CFETH"):
        dt_utc = datetime.fromtimestamp(end_ts, tz=timezone.utc)
        ymdh = dt_utc.strftime("%Y-%m-%dH%H")

    sk = _fmt_strike_key(strike)
    if u_pid in ("CPIY", "CPI") and ym:
        return f"US_CPI_YOY|{ym}|ABOVE|{sk}"
    if u_pid == "CPIC" and ym:
        return f"US_CORE_CPI_YOY|{ym}|ABOVE|{sk}"
    if u_pid in ("UNR", "USUNR") and ym:
        return f"US_UNEMP|{ym}|ABOVE|{sk}"
    if u_pid in ("RGDP", "GDP") and qtr:
        return f"US_RGDP|{qtr}|ABOVE|{sk}"
    if u_pid == "FF" and ym:
        return f"US_FED_RATE|{ym}|ABOVE|{sk}"
    if u_pid == "CFBTC" and ymdh:
        return f"BTC_SPOT|{ymdh}|ABOVE|{_fmt_strike_key(round(strike))}"
    if u_pid == "CFETH" and ymdh:
        return f"ETH_SPOT|{ymdh}|ABOVE|{_fmt_strike_key(round(strike))}"
    city_map = {
        "UHLGA": "NYC", "UHMIA": "MIA", "UHLAX": "LAX",
        "UHMDW": "CHI", "UHAUS": "AUS", "UHPHL": "PHL",
    }
    if u_pid in city_map and ymd:
        return f"TEMP_HIGH_{city_map[u_pid]}|{ymd}|ABOVE|{sk}"
    return ""


def _build_kalshi_canonical_cross_key(
    series_ticker: str,
    event_ticker: str,
    strike_type: str,
    floor_strike: float | None,
    close_ts: int | None,
    title: str,
) -> str:
    if floor_strike is None or strike_type not in ("greater", "greater_or_equal"):
        return ""
    st = series_ticker.upper()
    ev = event_ticker.upper()
    parts = ev.split("-")
    dt_tok = parts[1] if len(parts) >= 2 else ""

    ym = ""
    ymd = ""
    m_ym = re.match(r"^(\d{2})([A-Z]{3})$", dt_tok)
    m_ymd = re.match(r"^(\d{2})([A-Z]{3})(\d{2})", dt_tok)
    if m_ym and m_ym.group(2) in _MONTH_TO_NUM:
        ym = f"20{m_ym.group(1)}-{_MONTH_TO_NUM[m_ym.group(2)]}"
    elif m_ymd and m_ymd.group(2) in _MONTH_TO_NUM:
        ym = f"20{m_ymd.group(1)}-{_MONTH_TO_NUM[m_ymd.group(2)]}"
        ymd = f"{ym}-{m_ymd.group(3)}"

    sk = _fmt_strike_key(floor_strike)
    if st in ("KXCPIYOY", "KXUSCPIYEAR") and ym:
        return f"US_CPI_YOY|{ym}|ABOVE|{sk}"
    if st == "KXCPICOREYOY" and ym:
        return f"US_CORE_CPI_YOY|{ym}|ABOVE|{sk}"
    if st in ("KXU3", "KXU3EOY") and ym:
        return f"US_UNEMP|{ym}|ABOVE|{sk}"
    if st == "KXFED" and ym:
        return f"US_FED_RATE|{ym}|ABOVE|{sk}"
    if st == "KXGDP":
        m_q = re.search(r"Q([1-4])\s*(20\d{2})", title, re.IGNORECASE)
        if m_q:
            return f"US_RGDP|{m_q.group(2)}-Q{m_q.group(1)}|ABOVE|{sk}"
    if st in ("KXBTCD", "KXETHD") and close_ts:
        dt_utc = datetime.fromtimestamp(close_ts, tz=timezone.utc)
        ymdh = dt_utc.strftime("%Y-%m-%dH%H")
        # Kalshi uses floor_strike=64199.99 for "$64,200 or above" -> round(floor_strike + 0.01) if .99
        adj = round(floor_strike + 0.01) if abs((floor_strike % 1.0) - 0.99) < 0.02 else round(floor_strike)
        asset = "BTC_SPOT" if st == "KXBTCD" else "ETH_SPOT"
        return f"{asset}|{ymdh}|ABOVE|{_fmt_strike_key(float(adj))}"
    kal_city = {
        "KXHIGHNY": "NYC", "KXHIGHMIA": "MIA", "KXHIGHLAX": "LAX",
        "KXHIGHCHI": "CHI", "KXHIGHAUS": "AUS", "KXHIGHPHIL": "PHL",
    }
    if st in kal_city and ymd:
        return f"TEMP_HIGH_{kal_city[st]}|{ymd}|ABOVE|{sk}"
    return ""


def _extract_csv_from_bytes(raw_bytes: bytes) -> str:
    if not raw_bytes:
        return ""
    if raw_bytes[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
                for name in zf.namelist():
                    if name.lower().endswith(".csv"):
                        return zf.read(name).decode("utf-8", errors="replace")
                if zf.namelist():
                    return zf.read(zf.namelist()[0]).decode("utf-8", errors="replace")
        except Exception:
            return ""
    return raw_bytes.decode("utf-8", errors="replace")


class OntarioEventAndSportsEngine:
    """
    Full-universe read-only event & sports arbitrage engine for Ontario (`CA-ON`):
      1. STX Ontario (`on.stxapp.ca` — AGCO/iGO P2P Sports Exchange, CAD, 2.0% net-win commission)
      2. ForecastEx (`IBKR Canada` — CIRO 600+ contract universe, USD, $0.005/side + 3.38% APY coupon)
      3. Kalshi Public CLOB (`Wealthsimple Predict` mirror, USD, parabolic 7% P(1-P) taker fee)
    """

    kalshi_taker_fee = staticmethod(kalshi_taker_fee)
    kalshi_fee_per_contract = staticmethod(kalshi_taker_fee)
    compute_kalshi_fee = staticmethod(kalshi_taker_fee)
    _kalshi_taker_fee = staticmethod(kalshi_taker_fee)
    stx_net_win_payout = staticmethod(stx_net_win_payout)
    forecastex_coupon_credit = staticmethod(forecastex_coupon_credit)

    def __init__(
        self,
        store: OntarioTelemetryStore,
        env_cfg: dict[str, str] | None = None,
        *,
        env_path: Path = DEFAULT_ENV_PATH,
    ) -> None:
        self.store = store
        self.env_path = Path(env_path)
        if env_cfg is None:
            try:
                self.env_cfg: dict[str, str] = dict(load_ontario_env(self.env_path))
            except Exception:
                self.env_cfg = {}
        else:
            self.env_cfg = dict(env_cfg)
            if self.env_cfg.get("ONTARIO_ENV_PATH"):
                self.env_path = Path(self.env_cfg["ONTARIO_ENV_PATH"])

        self.stx_books: dict[str, EventMarketBook] = {}
        self.fx_books: dict[str, EventMarketBook] = {}
        self.kalshi_books: dict[str, EventMarketBook] = {}
        self._fx_discovered_products: set[str] = set()
        self._fx_total_discovered: int = 0
        self._kalshi_total_discovered: int = 0
        self._stx_total_discovered: int = 0

        self._rollups: dict[tuple[int, str, str], _RollupAccum] = {}
        self._venue_modes: dict[str, str] = {
            "STX_ON": "AUTH_PENDING_STX_KEY",
            "FORECASTEX": "PUBLIC_CFTC_PORTAL",
            "KALSHI": "PUBLIC_CLOB_REST",
        }
        self._venue_ws_connected: dict[str, bool] = {"STX_ON": False, "FORECASTEX": False, "KALSHI": False}
        self._venue_authenticated: dict[str, bool] = {"STX_ON": False, "FORECASTEX": False, "KALSHI": False}
        self._venue_frames: dict[str, int] = {"STX_ON": 0, "FORECASTEX": 0, "KALSHI": 0}
        self._venue_signals: dict[str, int] = {"STX_ON": 0, "FORECASTEX": 0, "KALSHI": 0}
        self._venue_errors: dict[str, str] = {"STX_ON": "", "FORECASTEX": "", "KALSHI": ""}
        self._venue_latencies_ms: dict[str, float] = {"STX_ON": 0.0, "FORECASTEX": 0.0, "KALSHI": 0.0}

        self._stx_joined_topics: set[str] = set()
        self._stx_pending_topics: set[str] = set()
        self._stx_3way_groups: set[str] = set()
        self._stx_ref: int = 1
        self._ibkr_last_tickle: float = 0.0
        self._fx_portal_cache: tuple[float, list[EventMarketBook], set[str], int] | None = None
        self._best_net_edge_bps_0ms: float = -9999.0
        self._deferred_tasks: set[asyncio.Task[Any]] = set()

    def _next_stx_ref(self) -> str:
        self._stx_ref += 1
        return str(self._stx_ref)

    def _hot_reload_env_if_present(self) -> bool:
        """Hot-reloads `.env.ontario` into `self.env_cfg` without restarting the daemon."""
        if not self.env_path.exists():
            return False
        try:
            fresh = load_ontario_env(self.env_path)
        except Exception:
            return False
        changed = fresh != self.env_cfg
        self.env_cfg.clear()
        self.env_cfg.update(fresh)
        return changed

    def _maybe_hot_reload_env(self, *, force: bool = False) -> bool:
        return self._hot_reload_env_if_present()

    def _build_stx_headers(self, method: str = "GET", path_with_query: str = "/api/v1/markets") -> dict[str, str]:
        _ = method
        hdrs, _ = build_stx_get_headers(path_with_query, self.env_cfg)
        return hdrs

    async def _http_get_bytes(
        self,
        session: Any,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        timeout_sec: float = 10.0,
        allow_self_signed: bool = False,
    ) -> tuple[int, bytes, float]:
        hdrs = {"User-Agent": USER_AGENT, "Accept": "*/*"}
        if headers:
            hdrs.update(headers)
        t0 = time.perf_counter()
        if session is not None and _aiohttp is not None:
            try:
                kwargs: dict[str, Any] = {"headers": hdrs, "timeout": _aiohttp.ClientTimeout(total=timeout_sec)}
                if allow_self_signed:
                    kwargs["ssl"] = False
                async with session.get(url, **kwargs) as resp:
                    body = await resp.read()
                    return (int(resp.status), body, (time.perf_counter() - t0) * 1000.0)
            except Exception:
                return (0, b"", (time.perf_counter() - t0) * 1000.0)

        def _sync() -> tuple[int, bytes, float]:
            s0 = time.perf_counter()
            req = urllib.request.Request(url, headers=hdrs, method="GET")
            ctx = ssl._create_unverified_context() if allow_self_signed else None
            try:
                with urllib.request.urlopen(req, timeout=timeout_sec, context=ctx) as resp:
                    return (int(resp.status), resp.read(), (time.perf_counter() - s0) * 1000.0)
            except urllib.error.HTTPError as he:
                try:
                    eb = he.read()
                except Exception:
                    eb = b""
                return (int(he.code), eb, (time.perf_counter() - s0) * 1000.0)
            except Exception:
                return (0, b"", (time.perf_counter() - s0) * 1000.0)

        return await asyncio.to_thread(_sync)

    async def _http_get_json(
        self,
        session: Any,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        timeout_sec: float = 10.0,
        allow_self_signed: bool = False,
    ) -> tuple[int, Any, float]:
        hdrs = {"Accept": "application/json"}
        if headers:
            hdrs.update(headers)
        st, raw, ms = await self._http_get_bytes(
            session, url, headers=hdrs, timeout_sec=timeout_sec, allow_self_signed=allow_self_signed
        )
        if not raw:
            return (st, None, ms)
        try:
            data = _orjson.loads(raw) if _orjson is not None else json.loads(raw.decode("utf-8", "replace"))
            return (st, data, ms)
        except Exception:
            return (st, None, ms)

    def _record_book_rollup(self, book: EventMarketBook) -> None:
        if not book.hydrated or (not book.yes_asks and not book.no_asks):
            return
        ts_ms = book.last_update_ms or int(time.time() * 1000)
        bucket = (ts_ms // 300_000) * 300_000
        key = (bucket, book.venue, book.market_id)
        mid_p = 0.50
        if book.yes_asks and book.yes_bids:
            mid_p = 0.5 * (book.yes_asks[0].price + book.yes_bids[0].price)
        elif book.yes_asks:
            mid_p = book.yes_asks[0].price

        if book.venue == "STX_ON":
            maker_bps = 0.0
            taker_bps = (stx_parabolic_taker_fee(mid_p) / max(0.05, mid_p)) * 10_000.0
        elif book.venue == "FORECASTEX":
            maker_bps = (FORECASTEX_FEE_PER_SIDE / max(0.05, mid_p)) * 10_000.0
            taker_bps = maker_bps
        else:
            maker_bps = 0.0
            taker_bps = (kalshi_taker_fee(mid_p) / max(0.05, mid_p)) * 10_000.0

        acc = self._rollups.get(key)
        if acc is None:
            if len(self._rollups) > 6000:
                self.flush_rollups()
            acc = _RollupAccum(
                bucket_start_ms=bucket,
                venue=book.venue,
                instrument_id=book.market_id,
                currency=book.currency,
                maker_fee_bps=maker_bps,
                taker_fee_bps=taker_bps,
            )
            self._rollups[key] = acc

        sp = book.spread_bps()
        bid_not = book.yes_bids[0].price * book.yes_bids[0].size if book.yes_bids else 0.0
        ask_not = book.yes_asks[0].price * book.yes_asks[0].size if book.yes_asks else 0.0
        acc.sample_count += 1
        acc.sum_spread_bps += sp
        acc.min_spread_bps = min(acc.min_spread_bps, sp)
        acc.sum_top_bid_notional += bid_not
        acc.sum_top_ask_notional += ask_not
        acc.last_update_ms = ts_ms

    def flush_rollups(self) -> int:
        if not self._rollups:
            return 0
        models = [acc.to_model() for acc in self._rollups.values() if acc.sample_count > 0]
        self._rollups.clear()
        if not models:
            return 0
        return self.store.upsert_rollups(models)

    def flush_venue_health(self, ts_ms: int | None = None) -> list[VenueHealthSnapshot]:
        now_ms = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
        stx_hyd = sum(1 for b in self.stx_books.values() if b.hydrated)
        fx_hyd = sum(1 for b in self.fx_books.values() if b.hydrated)
        kal_hyd = sum(1 for b in self.kalshi_books.values() if b.hydrated)

        snaps = [
            VenueHealthSnapshot(
                ts_ms=now_ms,
                venue="STX_ON",
                mode=self._venue_modes["STX_ON"],
                discovered_instruments=max(self._stx_total_discovered, len(self.stx_books)),
                hydrated_orderbooks=stx_hyd,
                ws_connected=self._venue_ws_connected["STX_ON"],
                authenticated=self._venue_authenticated["STX_ON"],
                frames_received=self._venue_frames["STX_ON"],
                signals_emitted=self._venue_signals["STX_ON"],
                last_error=self._venue_errors["STX_ON"],
            ),
            VenueHealthSnapshot(
                ts_ms=now_ms,
                venue="FORECASTEX",
                mode=self._venue_modes["FORECASTEX"],
                discovered_instruments=max(self._fx_total_discovered, len(self.fx_books)),
                hydrated_orderbooks=fx_hyd,
                ws_connected=self._venue_ws_connected["FORECASTEX"],
                authenticated=self._venue_authenticated["FORECASTEX"],
                frames_received=self._venue_frames["FORECASTEX"],
                signals_emitted=self._venue_signals["FORECASTEX"],
                last_error=self._venue_errors["FORECASTEX"],
            ),
            VenueHealthSnapshot(
                ts_ms=now_ms,
                venue="KALSHI",
                mode=self._venue_modes["KALSHI"],
                discovered_instruments=max(self._kalshi_total_discovered, len(self.kalshi_books)),
                hydrated_orderbooks=kal_hyd,
                ws_connected=self._venue_ws_connected["KALSHI"],
                authenticated=self._venue_authenticated["KALSHI"],
                frames_received=self._venue_frames["KALSHI"],
                signals_emitted=self._venue_signals["KALSHI"],
                last_error=self._venue_errors["KALSHI"],
            ),
        ]
        for s in snaps:
            self.store.upsert_venue_health(s)
        return snaps

    def flush_rollups_and_health(self, ts_ms: int | None = None) -> list[VenueHealthSnapshot]:
        self.flush_rollups()
        return self.flush_venue_health(ts_ms=ts_ms)

    def _update_velocity(self, prev: EventMarketBook | None, cur: EventMarketBook) -> None:
        mid = 0.0
        if cur.yes_asks and cur.yes_bids:
            mid = 0.5 * (cur.yes_asks[0].price + cur.yes_bids[0].price)
        elif cur.yes_asks:
            mid = cur.yes_asks[0].price
        cur.prev_mid = mid
        if prev is not None and prev.prev_mid > 0.0 and mid > 0.0 and cur.last_update_ms > prev.last_update_ms:
            dt_s = max(0.02, (cur.last_update_ms - prev.last_update_ms) / 1000.0)
            move_bps = abs(mid - prev.prev_mid) / max(0.05, prev.prev_mid) * 10_000.0
            cur.quote_velocity_bps_per_s = round(0.6 * prev.quote_velocity_bps_per_s + 0.4 * min(500.0, move_bps / dt_s), 3)

    def ingest_stx_market(self, raw: Mapping[str, Any], ts_ms: int | None = None) -> EventMarketBook | None:
        now_ms = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
        mid = str(raw.get("market_id") or raw.get("id") or raw.get("symbol") or "").strip()
        if not mid:
            return None
        status = str(raw.get("status") or "OPEN").strip().upper()
        if status in ("CLOSED", "SETTLED", "CANCELLED", "VOID", "RESOLVED"):
            self.stx_books.pop(mid, None)
            return None

        in_play = (
            status in ("IN_PLAY", "LIVE")
            or str(raw.get("event_status") or "").strip().lower() in ("live", "in_play", "inplay")
            or bool(raw.get("in_play") or raw.get("is_live") or raw.get("game_live"))
        )
        title = str(raw.get("title") or raw.get("name") or raw.get("symbol") or mid).strip()
        rules = str(raw.get("rules") or raw.get("market_type") or raw.get("type") or "").strip().lower()
        group_title = str(raw.get("group_title") or "").strip()
        position = str(raw.get("position") or "").strip()
        grouping_id = str(raw.get("grouping_id") or "").strip()

        ev_key = str(raw.get("event_id") or raw.get("fixture_id") or raw.get("game_id") or "").strip()
        if not ev_key and "-" in mid and mid.upper().startswith("STX"):
            parts = mid.split("-")
            if len(parts) >= 2:
                ev_key = f"{parts[0]}-{parts[1]}"
        if not ev_key:
            ev_key = f"STX_EV::{mid}"

        ob = raw.get("ob") if isinstance(raw.get("ob"), Mapping) else {}
        outcomes = raw.get("outcomes") if isinstance(raw.get("outcomes"), Sequence) and not isinstance(raw.get("outcomes"), (str, bytes)) else None

        if outcomes and len(outcomes) >= 3:
            last_book: EventMarketBook | None = None
            grp_tag = str(raw.get("mutually_exclusive_group") or (f"STX_GRP::{grouping_id}" if grouping_id else "") or f"STX_MEX::{mid}")
            for idx_o, out_item in enumerate(outcomes):
                if not isinstance(out_item, Mapping):
                    continue
                oid = str(out_item.get("id") or f"{mid}_{idx_o}")
                oname = str(out_item.get("name") or oid)
                last_book = self.ingest_stx_market(
                    {
                        "id": f"{mid}::{oid}",
                        "event_id": ev_key,
                        "title": f"{title} - {oname}",
                        "outcome_label": oname,
                        "status": status,
                        "in_play": in_play,
                        "mutually_exclusive_group": grp_tag,
                        "yes_asks": _first_not_none(out_item.get("asks"), out_item.get("offers"), out_item.get("yes_asks")),
                        "yes_bids": _first_not_none(out_item.get("bids"), out_item.get("yes_bids")),
                        "timestamp_ms": raw.get("timestamp_ms") or raw.get("updated_ts_ms") or now_ms,
                    },
                    ts_ms=now_ms,
                )
            return last_book

        out_0 = outcomes[0] if (outcomes and len(outcomes) >= 1 and isinstance(outcomes[0], Mapping)) else None
        out_1 = outcomes[1] if (outcomes and len(outcomes) >= 2 and isinstance(outcomes[1], Mapping)) else None

        raw_y_asks = _first_not_none(
            raw.get("yes_asks"),
            raw.get("asks"),
            raw.get("offers"),
            raw.get("team_a_asks"),
            ob.get("o"),
            ob.get("offers"),
            ob.get("asks"),
            out_0.get("asks") if out_0 else None,
            out_0.get("offers") if out_0 else None,
        )
        raw_y_bids = _first_not_none(
            raw.get("yes_bids"),
            raw.get("bids"),
            raw.get("team_a_bids"),
            ob.get("b"),
            ob.get("bids"),
            out_0.get("bids") if out_0 else None,
        )
        y_asks = _norm_price_levels(raw_y_asks, desc=False)
        y_bids = _norm_price_levels(raw_y_bids, desc=True)

        explicit_no_asks = _first_not_none(
            raw.get("no_asks"),
            raw.get("team_b_asks"),
            out_1.get("asks") if out_1 else None,
            out_1.get("offers") if out_1 else None,
        )
        explicit_no_bids = _first_not_none(
            raw.get("no_bids"),
            raw.get("team_b_bids"),
            out_1.get("bids") if out_1 else None,
        )
        has_explicit_two_sided = explicit_no_asks is not None
        if explicit_no_asks is not None:
            n_asks = _norm_price_levels(explicit_no_asks, desc=False)
        else:
            n_asks = sorted(
                [PriceLevel(round(1.0 - b.price, 6), b.size) for b in y_bids if 0.0001 <= round(1.0 - b.price, 6) <= 0.9999],
                key=lambda x: x.price,
            )[:10]
        if explicit_no_bids is not None:
            n_bids = _norm_price_levels(explicit_no_bids, desc=True)
        else:
            n_bids = sorted(
                [PriceLevel(round(1.0 - a.price, 6), a.size) for a in y_asks if 0.0001 <= round(1.0 - a.price, 6) <= 0.9999],
                key=lambda x: x.price,
                reverse=True,
            )[:10]

        kind = str(raw.get("market_kind") or "BINARY").strip().upper()
        if kind not in ("BINARY", "TOTAL_OVER", "TOTAL_UNDER", "SPREAD", "MONEYLINE"):
            kind = "BINARY"

        line_val: float | None = None
        raw_line_cand = _first_not_none(raw.get("line"), raw.get("handicap"), raw.get("total"))
        if raw_line_cand is not None:
            try:
                line_val = float(raw_line_cand)
            except (TypeError, ValueError):
                line_val = None
        if line_val is None and raw.get("specifier") is not None:
            spec_str = str(raw["specifier"]).strip()
            if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", spec_str):
                try:
                    line_val = float(spec_str)
                except ValueError:
                    line_val = None

        low_text = f"{rules} {title} {group_title} {position}".lower()
        m_over = re.search(r"\bover\s*([0-9]+(?:\.[0-9]+)?)", low_text)
        m_under = re.search(r"\bunder\s*([0-9]+(?:\.[0-9]+)?)", low_text)
        m_ou = re.search(r"\bOU\s*([0-9]+(?:\.[0-9]+)?)", title, re.IGNORECASE)
        m_sp = re.search(r"([+-][0-9]+(?:\.[0-9]+)?)", f"{position} {title}")

        team_key = _normalize_team_slug(str(raw.get("team") or raw.get("team_a") or raw.get("home_team") or ""))
        opp_key = _normalize_team_slug(str(raw.get("team_b") or raw.get("away_team") or ""))

        if not team_key and rules in (
            "spread",
            "home_winner",
            "away_winner",
            "home_winner_regulation_3way",
            "away_winner_regulation_3way",
        ):
            team_key = _normalize_team_slug(position) or _normalize_team_slug(group_title)

        participants = raw.get("participants")
        if team_key and not opp_key and isinstance(participants, Sequence) and not isinstance(participants, (str, bytes)):
            for part in participants:
                if not isinstance(part, Mapping):
                    continue
                cand_slugs = {
                    _normalize_team_slug(str(part.get("name") or "")),
                    _normalize_team_slug(str(part.get("short_name") or "")),
                    _normalize_team_slug(str(part.get("abbreviation") or "")),
                }
                cand_slugs.discard("")
                if cand_slugs and team_key not in cand_slugs:
                    opp_key = _normalize_team_slug(str(part.get("name") or part.get("short_name") or ""))
                    if opp_key:
                        break

        is_ou_rule = (rules == "over_under") or ("total" in rules)
        is_under_side = (
            bool(m_under)
            or str(raw.get("side") or "").strip().lower() == "under"
            or group_title.lower().startswith("under")
            or kind == "TOTAL_UNDER"
        )
        if kind in ("TOTAL_OVER", "TOTAL_UNDER") or m_over or m_under or is_ou_rule:
            if is_under_side and not (m_over and not m_under and not is_ou_rule):
                kind = "TOTAL_UNDER"
                if line_val is None and m_under:
                    line_val = float(m_under.group(1))
            else:
                kind = "TOTAL_OVER"
                if line_val is None and m_over:
                    line_val = float(m_over.group(1))
                elif line_val is None and m_ou:
                    line_val = float(m_ou.group(1))
                elif line_val is None and out_0:
                    m_o0 = re.search(r"([0-9]+(?:\.[0-9]+)?)", str(out_0.get("name") or ""))
                    if m_o0:
                        line_val = float(m_o0.group(1))
        elif kind == "SPREAD" or rules == "spread" or "spread" in low_text or "handicap" in low_text or (
            m_sp and "over" not in low_text and "under" not in low_text and rules not in ("player_stat_line", "event_stat_line")
        ):
            kind = "SPREAD"
            if line_val is None and m_sp:
                line_val = float(m_sp.group(1))
            if not team_key:
                prefix = re.split(r"[+-][0-9]", position or title)[0]
                team_key = _normalize_team_slug(prefix) or "side_a"
        elif kind == "MONEYLINE" or rules in (
            "home_winner",
            "away_winner",
            "draw",
            "home_winner_regulation_3way",
            "away_winner_regulation_3way",
            "draw_regulation_3way",
        ) or (("moneyline" in low_text or "winner" in low_text) and rules not in _STX_FUTURES_RULES):
            kind = "MONEYLINE"
            if line_val is None:
                line_val = 0.0

        mex_grp = str(raw.get("mutually_exclusive_group") or "").strip()
        if not mex_grp and grouping_id and rules in _STX_MEX_RULES:
            mex_grp = f"STX_GRP::{grouping_id}"
        if mex_grp and rules in _STX_3WAY_RULES:
            self._stx_3way_groups.add(mex_grp)
        hydrated = bool(y_asks or n_asks or y_bids or n_bids)
        book = EventMarketBook(
            venue="STX_ON",
            market_id=mid,
            event_key=ev_key,
            title=title,
            currency="CAD",
            status="IN_PLAY" if in_play else "OPEN",
            in_play=in_play,
            mutually_exclusive_group=mex_grp,
            outcome_label=str(raw.get("outcome_label") or raw.get("selection") or title),
            market_kind=kind,
            line_value=line_val,
            team_key=team_key,
            opponent_key=opp_key,
            end_ts=_parse_iso_ts(raw.get("event_start") or raw.get("game_ts") or raw.get("expiration_time")),
            yes_bids=y_bids,
            yes_asks=y_asks,
            no_bids=n_bids,
            no_asks=n_asks,
            explicit_two_sided_asks=has_explicit_two_sided,
            hydrated=hydrated,
            last_update_ms=int(raw.get("timestamp_ms") or raw.get("updated_ts_ms") or now_ms),
        )
        prev = self.stx_books.get(mid)
        self._update_velocity(prev, book)
        self.stx_books[mid] = book
        self._record_book_rollup(book)
        return book

    def _apply_stx_ws_frame(self, raw_frame: str) -> None:
        self._venue_frames["STX_ON"] += 1
        try:
            msg = _orjson.loads(raw_frame) if _orjson is not None else json.loads(raw_frame)
        except Exception:
            return
        now_ms = int(time.time() * 1000)
        if not isinstance(msg, (list, tuple)) or len(msg) < 5:
            if isinstance(msg, Mapping):
                self.ingest_stx_market(msg, ts_ms=now_ms)
            return

        topic = str(msg[2] or "")
        event = str(msg[3] or "")
        body = msg[4] if isinstance(msg[4], Mapping) else {}

        if topic in ("markets", "ticker", "trades"):
            mid = str(body.get("market_id") or body.get("id") or body.get("symbol") or "").strip()
            if mid:
                if (len(self._stx_joined_topics) + len(self._stx_pending_topics)) < _STX_WS_MAX_PENDING_TOPICS:
                    self._stx_pending_topics.add(f"market:{mid}")
                if event == "market_created":
                    self.ingest_stx_market(body, ts_ms=now_ms)
            elif topic == "markets" and event == "market_updated":
                for k_id in body.keys():
                    ks = str(k_id or "").strip()
                    if len(ks) >= 8 and (len(self._stx_joined_topics) + len(self._stx_pending_topics)) < _STX_WS_MAX_PENDING_TOPICS:
                        self._stx_pending_topics.add(f"market:{ks}")
            return

        if (topic.startswith("orderbook:") or topic.startswith("market:")) and event not in ("phx_close", "phx_error"):
            target_id = topic.split(":", 1)[1].strip()
            if event == "phx_reply" and str(body.get("status") or "").lower() == "ok":
                resp = body.get("response")
                if isinstance(resp, Mapping):
                    merged = dict(resp)
                    merged.setdefault("id", target_id)
                    self.ingest_stx_market(merged, ts_ms=now_ms)
            elif event in ("order_book_update", "orderbook_update", "snapshot", "update"):
                cur = self.stx_books.get(target_id)
                if cur is not None:
                    b_map = {lvl.price: lvl.size for lvl in cur.yes_bids}
                    a_map = {lvl.price: lvl.size for lvl in cur.yes_asks}
                    for side_key, side_map in (
                        ("b", b_map),
                        ("bids", b_map),
                        ("o", a_map),
                        ("asks", a_map),
                        ("offers", a_map),
                    ):
                        deltas = body.get(side_key)
                        if isinstance(deltas, Sequence) and not isinstance(deltas, (str, bytes)):
                            for d in deltas:
                                if isinstance(d, (list, tuple)) and len(d) >= 2:
                                    px_r, q_r = float(d[0]), float(d[1])
                                elif isinstance(d, Mapping):
                                    px_r = float(d.get("p", d.get("price", 0.0)) or 0.0)
                                    q_r = float(d.get("q", d.get("size", 0.0)) or 0.0)
                                else:
                                    continue
                                px_n = round(px_r / 100.0 if px_r > 1.0 else px_r, 6)
                                if q_r <= 0.0:
                                    side_map.pop(px_n, None)
                                elif 0.0001 <= px_n <= 0.9999:
                                    side_map[px_n] = q_r
                    self.ingest_stx_market(
                        {
                            "id": cur.market_id,
                            "event_id": cur.event_key,
                            "title": cur.title,
                            "status": cur.status,
                            "in_play": cur.in_play,
                            "market_kind": cur.market_kind,
                            "line": cur.line_value,
                            "team": cur.team_key,
                            "team_b": cur.opponent_key,
                            "mutually_exclusive_group": cur.mutually_exclusive_group,
                            "outcome_label": cur.outcome_label,
                            "expiration_time": cur.end_ts,
                            "yes_bids": [[p, q] for p, q in b_map.items()],
                            "yes_asks": [[p, q] for p, q in a_map.items()],
                        },
                        ts_ms=now_ms,
                    )
                else:
                    merged = dict(body)
                    merged.setdefault("id", target_id)
                    self.ingest_stx_market(merged, ts_ms=now_ms)

    async def _fetch_stx_markets_paginated(
        self,
        session: Any,
        *,
        base_path: str = "/api/v1/markets?limit=200",
        max_pages: int = _STX_DEFAULT_MAX_PAGES,
        timeout_sec: float = 8.0,
    ) -> tuple[int, list[Mapping[str, Any]], float, str]:
        """Fetches all STX market pages following cursor pagination without unbounded loops."""
        all_rows: list[Mapping[str, Any]] = []
        cursor = ""
        seen_cursors: set[str] = set()
        last_status = 0
        last_ms = 0.0
        last_tag = "KEYLESS"

        for _ in range(max(1, int(max_pages))):
            sep = "&" if "?" in base_path else "?"
            path = f"{base_path}{sep}cursor={urllib.parse.quote(cursor, safe='')}" if cursor else base_path
            hdrs, auth_tag = build_stx_get_headers(path, self.env_cfg)
            last_tag = auth_tag
            st, data, ms = await self._http_get_json(
                session, f"{STX_API_BASE_URL}{path}", headers=hdrs, timeout_sec=timeout_sec
            )
            last_status = st or last_status
            last_ms = ms
            if st != 200 or not isinstance(data, (Mapping, list)):
                break
            cand = (data.get("markets") or data.get("data")) if isinstance(data, Mapping) else data
            if not isinstance(cand, list) or not cand:
                break
            all_rows.extend(r for r in cand if isinstance(r, Mapping))
            next_cursor = str(data.get("cursor") or "").strip() if isinstance(data, Mapping) else ""
            if not next_cursor or next_cursor in seen_cursors:
                break
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        return (last_status, all_rows, last_ms, last_tag)

    async def _poll_stx_rest_and_probe_ws(self, session: Any, *, probe_ws_briefly: bool = False) -> int:
        apps_token = (self.env_cfg.get("STX_APPS_DATA_TOKEN") or "").strip()
        key_id = (self.env_cfg.get("STX_API_KEY_ID") or "").strip()
        secret_key = (self.env_cfg.get("STX_SECRET_KEY") or "").strip()
        seed_hex = (self.env_cfg.get("STX_ED25519_SEED_HEX") or "").strip()
        key_file = (self.env_cfg.get("STX_ED25519_KEY_FILE") or "").strip()

        has_active_creds = bool(apps_token or key_id or secret_key or seed_hex)
        only_keyfile_generated = bool(key_file) and not has_active_creds

        rows: list[Mapping[str, Any]] = []
        auth_ok = False
        last_err = ""
        last_http_status = 0
        auth_tag = "KEYLESS"

        if apps_token:
            st, data, ms = await self._http_get_json(
                session,
                STX_APPS_DATA_URL,
                headers={"Authorization": f"Bearer {apps_token}", "X-API-Key": apps_token},
                timeout_sec=7.0,
            )
            last_http_status = st or last_http_status
            self._venue_latencies_ms["STX_ON"] = round(ms, 2)
            if st == 200 and isinstance(data, (Mapping, list)):
                cand = (data.get("markets") or data.get("data")) if isinstance(data, Mapping) else data
                if isinstance(cand, list):
                    rows = [r for r in cand if isinstance(r, Mapping)]
                    auth_ok = True
                    self._venue_modes["STX_ON"] = "LIVE_APPS_TOKEN"
            elif st in (401, 403):
                last_err = f"STX rejected STX_APPS_DATA_TOKEN (HTTP {st})"

            if not auth_ok:
                st_p, p_rows, ms_p, _ = await self._fetch_stx_markets_paginated(session)
                last_http_status = st_p or last_http_status
                self._venue_latencies_ms["STX_ON"] = round(ms_p, 2)
                if st_p == 200 and p_rows:
                    rows = p_rows
                    auth_ok = True
                    self._venue_modes["STX_ON"] = "LIVE_APPS_TOKEN"
                elif st_p in (401, 403):
                    last_err = f"STX rejected STX_APPS_DATA_TOKEN (HTTP {st_p})"

        if not auth_ok and (has_active_creds or only_keyfile_generated):
            st, p_rows, ms, auth_tag = await self._fetch_stx_markets_paginated(session)
            last_http_status = st or last_http_status
            self._venue_latencies_ms["STX_ON"] = round(ms, 2)
            if st == 200:
                rows = p_rows
                auth_ok = True
                self._venue_modes["STX_ON"] = "LIVE_ED25519" if auth_tag == "ED25519_SIGNED" else "LIVE_API_KEY"
            elif (key_id or secret_key) and not apps_token:
                # Single-token fallback: also probe apps.on.stxapp.ca in case user pasted an apps data token
                tok_val = key_id or secret_key
                st_app, dat_app, ms_app = await self._http_get_json(
                    session,
                    STX_APPS_DATA_URL,
                    headers={"Authorization": f"Bearer {tok_val}", "X-API-Key": tok_val},
                    timeout_sec=6.0,
                )
                if st_app == 200 and isinstance(dat_app, (Mapping, list)):
                    cand = (dat_app.get("markets") or dat_app.get("data")) if isinstance(dat_app, Mapping) else dat_app
                    if isinstance(cand, list):
                        rows = [r for r in cand if isinstance(r, Mapping)]
                        auth_ok = True
                        last_http_status = 200
                        self._venue_latencies_ms["STX_ON"] = round(ms_app, 2)
                        self._venue_modes["STX_ON"] = "LIVE_API_KEY"

            if not auth_ok and has_active_creds:
                if last_http_status in (401, 403):
                    if auth_tag == "ED25519_SIGNED":
                        last_err = (
                            f"STX rejected Ed25519 signature (HTTP {last_http_status}): verify STX API Key ID matches "
                            "the Ed25519 Public Key registered on on.stxapp.ca."
                        )
                    else:
                        last_err = (
                            f"STX rejected single-token credential (HTTP {last_http_status}): paste your STX Ed25519 "
                            "Private Key / Secret as well, or verify your STX token on on.stxapp.ca."
                        )
                elif last_http_status > 0:
                    last_err = f"STX REST returned HTTP {last_http_status}"
                else:
                    last_err = "STX REST endpoint unreachable"

        if not has_active_creds and not only_keyfile_generated:
            st, _, ms = await self._http_get_json(session, f"{STX_API_BASE_URL}/api/v1/markets", timeout_sec=5.0)
            last_http_status = st
            self._venue_latencies_ms["STX_ON"] = round(ms, 2)
            self._venue_modes["STX_ON"] = "AUTH_PENDING_STX_KEY"
            self._venue_authenticated["STX_ON"] = False
            self._venue_errors["STX_ON"] = ""
        elif only_keyfile_generated and not auth_ok:
            self._venue_modes["STX_ON"] = "KEYPAIR_READY_AWAITING_KEY_ID"
            self._venue_authenticated["STX_ON"] = False
            self._venue_errors["STX_ON"] = ""
        else:
            self._venue_authenticated["STX_ON"] = auth_ok
            self._venue_errors["STX_ON"] = "" if auth_ok else last_err
            if not auth_ok:
                self._venue_modes["STX_ON"] = (
                    f"AUTH_REJECTED_HTTP_{last_http_status}" if last_http_status > 0 else "AUTH_UNREACHABLE"
                )

        if rows:
            self._stx_total_discovered = max(self._stx_total_discovered, len(rows))
            sem = asyncio.Semaphore(10)
            priority_topics: list[str] = []
            secondary_topics: list[str] = []

            async def _hydrate_one(r: Mapping[str, Any]) -> None:
                st_val = str(r.get("status") or "OPEN").upper()
                if st_val not in ("OPEN", "ACTIVE", "IN_PLAY", "LIVE"):
                    return
                mid_r = str(r.get("market_id") or r.get("id") or r.get("symbol") or "").strip()
                merged = dict(r)
                has_embedded_book = isinstance(r.get("ob"), Mapping) or any(
                    k in r for k in ("bids", "offers", "asks", "yes_asks", "yes_bids")
                )
                if mid_r and not has_embedded_book and auth_ok:
                    ob_path = f"/api/v1/markets/{urllib.parse.quote(mid_r)}/orderbook"
                    ob_hdrs, _ = build_stx_get_headers(ob_path, self.env_cfg)
                    async with sem:
                        ost, odata, _ = await self._http_get_json(
                            session, f"{STX_API_BASE_URL}{ob_path}", headers=ob_hdrs, timeout_sec=6.0
                        )
                    if ost == 200 and isinstance(odata, Mapping):
                        merged.update(odata)
                b = self.ingest_stx_market(merged)
                if b is not None:
                    topic = f"market:{b.market_id}"
                    if topic not in self._stx_joined_topics:
                        if b.hydrated or b.mutually_exclusive_group or b.market_kind != "BINARY":
                            priority_topics.append(topic)
                        else:
                            secondary_topics.append(topic)

            await asyncio.gather(*(_hydrate_one(r) for r in rows))
            budget = max(0, _STX_WS_MAX_PENDING_TOPICS - len(self._stx_joined_topics))
            for t in (priority_topics + secondary_topics)[:budget]:
                self._stx_pending_topics.add(t)

        if probe_ws_briefly and _websockets is not None:
            ws_hdrs, _ = build_stx_get_headers("/socket/websocket", self.env_cfg)
            try:
                async with _websockets.connect(
                    STX_WS_URL,
                    additional_headers=ws_hdrs,
                    open_timeout=4.0,
                    close_timeout=1.5,
                ) as ws:
                    self._venue_ws_connected["STX_ON"] = True
                    for ch in ("markets", "ticker", "trades"):
                        r_id = self._next_stx_ref()
                        await ws.send(_dumps_json(["1", r_id, ch, "phx_join", {}]))
                    join_payload: dict[str, str] = {}
                    if key_id or apps_token or secret_key:
                        join_payload["token"] = apps_token or key_id or secret_key
                    for topic in sorted(self._stx_pending_topics)[:200]:
                        r_id = self._next_stx_ref()
                        await ws.send(_dumps_json(["1", r_id, topic, "phx_join", join_payload]))
                    await ws.send(_dumps_json(["null", self._next_stx_ref(), "phoenix", "heartbeat", {}]))
                    deadline = time.monotonic() + 1.2
                    while time.monotonic() < deadline:
                        try:
                            fr = await asyncio.wait_for(ws.recv(), timeout=0.35)
                            txt = fr.decode("utf-8", "replace") if isinstance(fr, bytes) else str(fr)
                            self._apply_stx_ws_frame(txt)
                        except asyncio.TimeoutError:
                            break
                    if not auth_ok and has_active_creds and len(self.stx_books) > 0:
                        self._venue_modes["STX_ON"] = "LIVE_WS_AUTH"
                        self._venue_authenticated["STX_ON"] = True
                        self._venue_errors["STX_ON"] = ""
            except Exception:
                self._venue_ws_connected["STX_ON"] = False

        return int(last_http_status)

    async def reload_and_verify_stx_auth(self) -> dict[str, Any]:
        """Hot-reloads `.env.ontario`, immediately probes STX REST + Phoenix WS, flushes health, and returns status."""
        self._hot_reload_env_if_present()
        if _aiohttp is not None:
            async with _aiohttp.ClientSession(headers={"User-Agent": USER_AGENT}) as session:
                http_status = await self._poll_stx_rest_and_probe_ws(
                    session, probe_ws_briefly=(not self._venue_ws_connected["STX_ON"])
                )
        else:
            http_status = await self._poll_stx_rest_and_probe_ws(None, probe_ws_briefly=False)

        if self.stx_books:
            self.evaluate_all_signals(record_to_store=True)
            self.flush_rollups()
        self.flush_venue_health()

        mode = self._venue_modes["STX_ON"]
        auth_ok = bool(self._venue_authenticated["STX_ON"])
        disc = max(self._stx_total_discovered, len(self.stx_books))
        hyd = sum(1 for b in self.stx_books.values() if b.hydrated)
        err = self._venue_errors["STX_ON"]
        if auth_ok:
            msg = f"Connected to STX Ontario ({mode}): {disc} markets discovered, {hyd} orderbooks hydrated."
        elif mode == "KEYPAIR_READY_AWAITING_KEY_ID":
            msg = "Ed25519 keypair wired; register your Public Key on on.stxapp.ca and paste your STX API Key ID."
        elif err:
            msg = err
        else:
            msg = "No STX API key configured yet in .env.ontario (mode=AUTH_PENDING_STX_KEY)."

        return {
            "ok": auth_ok,
            "mode": mode,
            "authenticated": auth_ok,
            "discovered_instruments": disc,
            "hydrated_orderbooks": hyd,
            "http_status": int(http_status),
            "message": msg,
        }

    def ingest_forecastex_market(self, raw: Mapping[str, Any], ts_ms: int | None = None) -> EventMarketBook | None:
        now_ms = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
        mid = str(raw.get("market_id") or raw.get("event_contract") or raw.get("contract_id") or "").strip()
        if not mid:
            return None
        parts = mid.split("_")
        pid = str(raw.get("product_id") or raw.get("symbol") or (parts[0] if parts else mid)).strip().upper()
        period_tok = str(raw.get("period_token") or raw.get("event_date") or (parts[1] if len(parts) >= 2 else "GEN")).strip()
        strike_val: float | None = None
        if raw.get("strike") is not None:
            try:
                strike_val = float(raw["strike"])
            except (TypeError, ValueError):
                strike_val = None
        elif len(parts) >= 3:
            try:
                strike_val = float(parts[-1])
            except ValueError:
                strike_val = None

        end_ts = _parse_iso_ts(raw.get("end_ts") or raw.get("expiration_date"))
        if end_ts is None and re.fullmatch(r"20\d{2}(0[1-9]|1[0-2])\d{2}", period_tok):
            try:
                end_ts = int(
                    datetime(int(period_tok[:4]), int(period_tok[4:6]), int(period_tok[6:8]), tzinfo=timezone.utc).timestamp()
                )
            except ValueError:
                end_ts = None

        y_asks = _norm_price_levels(raw.get("yes_asks"), desc=False)
        y_bids = _norm_price_levels(raw.get("yes_bids"), desc=True)
        n_asks = _norm_price_levels(raw.get("no_asks"), desc=False)
        n_bids = _norm_price_levels(raw.get("no_bids"), desc=True)
        if not y_asks and raw.get("yes_price") is not None:
            try:
                yp_s = float(raw["yes_price"])
                sh_s = max(10.0, float(raw.get("oi") or raw.get("size") or 5000.0))
                if 0.0 < yp_s < 1.0:
                    y_asks = [PriceLevel(round(yp_s, 6), sh_s)]
                    if not y_bids and yp_s > 0.01:
                        y_bids = [PriceLevel(round(max(0.01, yp_s - 0.01), 6), sh_s)]
            except (TypeError, ValueError):
                pass
        if not n_asks and raw.get("no_price") is not None:
            try:
                np_s = float(raw["no_price"])
                sh_n = max(10.0, float(raw.get("oi") or raw.get("size") or 5000.0))
                if 0.0 < np_s < 1.0:
                    n_asks = [PriceLevel(round(np_s, 6), sh_n)]
                    if not n_bids and np_s > 0.01:
                        n_bids = [PriceLevel(round(max(0.01, np_s - 0.01), 6), sh_n)]
            except (TypeError, ValueError):
                pass

        title_str = str(raw.get("title") or f"ForecastEx {pid} ({mid})")
        low_t = title_str.lower()
        dir_hint = str(raw.get("direction") or "").strip().upper()

        categorical_pids = {"FEDRC", "BOCRC", "ECBRC", "BOERC", "BOJRC", "RBARC", "SNBRC", "FFDEC"}
        if strike_val is None or pid in categorical_pids or any(
            kw in low_t for kw in ("rate change", "decision", "winner", "election", "control")
        ):
            kind = "BINARY"
        elif dir_hint == "BELOW" or pid.startswith("YXL") or "lowest price" in low_t or "minimum" in low_t:
            kind = "THRESHOLD_BELOW"
        else:
            kind = "THRESHOLD_ABOVE"

        cross_key = str(raw.get("canonical_cross_key") or "").strip()
        if not cross_key and kind == "THRESHOLD_ABOVE":
            cross_key = _build_fx_canonical_cross_key(pid, period_tok, strike_val, end_ts)

        mex_grp = f"FX_PART::{pid}::{period_tok}" if (strike_val is None and pid == "FFDEC") else ""
        live_exec = bool(raw.get("live_executable_quote", True))
        q_ts_ms = int(raw.get("quote_ts_ms") or 0)
        book = EventMarketBook(
            venue="FORECASTEX",
            market_id=mid,
            event_key=f"FX::{pid}::{period_tok}",
            title=title_str,
            currency="USD",
            status="OPEN",
            mutually_exclusive_group=mex_grp,
            outcome_label=mid,
            market_kind=kind,
            line_value=strike_val,
            canonical_cross_key=cross_key,
            end_ts=end_ts,
            yes_bids=y_bids,
            yes_asks=y_asks,
            no_bids=n_bids,
            no_asks=n_asks,
            explicit_two_sided_asks=True,
            live_executable_quote=live_exec,
            quote_ts_ms=q_ts_ms,
            hydrated=bool(y_asks and n_asks),
            last_update_ms=now_ms,
        )
        prev = self.fx_books.get(mid)
        self._update_velocity(prev, book)
        self.fx_books[mid] = book
        self._fx_discovered_products.add(pid)
        self._record_book_rollup(book)
        return book

    async def _poll_forecastex_and_ibkr(self, session: Any) -> None:
        now_s = int(time.time())
        now_ms = now_s * 1000

        # 1. Full keyless public CFTC/CIRO ForecastEx portal (`0` 5-symbol or 600-contract caps!)
        if self._fx_portal_cache is not None and (time.time() - self._fx_portal_cache[0]) < 240.0:
            _, cached_books, cached_prods, total_disc = self._fx_portal_cache
            self._fx_total_discovered = total_disc
            self._fx_discovered_products.update(cached_prods)
            for cb in cached_books:
                if cb.end_ts is None or cb.end_ts > now_s:
                    self.fx_books[cb.market_id] = cb
        else:
            base_dt = datetime.fromtimestamp(now_s, tz=timezone.utc)
            prices_txt = ""
            summary_txt = ""
            pairs_txt = ""
            for back_days in range(0, 7):
                ds = (base_dt - timedelta(days=back_days)).strftime("%Y%m%d")
                st, p_bytes, ms = await self._http_get_bytes(
                    session, f"{FORECASTEX_BASE_URL}/api/download?type=prices&date={ds}", timeout_sec=14.0
                )
                self._venue_latencies_ms["FORECASTEX"] = round(ms, 2)
                cand_txt = _extract_csv_from_bytes(p_bytes) if st == 200 else ""
                if "event_contract," in cand_txt:
                    prices_txt = cand_txt
                    (_, s_bytes, _), (_, k_bytes, _) = await asyncio.gather(
                        self._http_get_bytes(session, f"{FORECASTEX_BASE_URL}/api/download?type=summary&date={ds}", timeout_sec=10.0),
                        self._http_get_bytes(session, f"{FORECASTEX_BASE_URL}/api/download?type=pairs&date={ds}", timeout_sec=10.0),
                    )
                    summary_txt = _extract_csv_from_bytes(s_bytes)
                    pairs_txt = _extract_csv_from_bytes(k_bytes)
                    break

            if not prices_txt:
                # HTML fallback discovery if ForecastEx rotates /api/download URL paths
                st_h, h_bytes, _ = await self._http_get_bytes(session, f"{FORECASTEX_BASE_URL}/data", timeout_sec=8.0)
                if st_h == 200 and h_bytes:
                    html = h_bytes.decode("utf-8", "replace")
                    for m_link in re.findall(r'href=["\']([^"\']*prices[^"\']*)["\']', html, re.IGNORECASE)[:2]:
                        u_link = m_link if m_link.startswith("http") else f"{FORECASTEX_BASE_URL}/{m_link.lstrip('/')}"
                        st_f, f_bytes, _ = await self._http_get_bytes(session, u_link, timeout_sec=12.0)
                        cand_f = _extract_csv_from_bytes(f_bytes) if st_f == 200 else ""
                        if "event_contract," in cand_f:
                            prices_txt = cand_f
                            break

            if prices_txt:
                prod_names: dict[str, str] = {}
                if "product_id," in summary_txt:
                    for srow in csv.DictReader(io.StringIO(summary_txt)):
                        pid = str(srow.get("product_id") or "").strip().upper()
                        if pid:
                            prod_names[pid] = str(srow.get("product_name") or pid).strip()
                            self._fx_discovered_products.add(pid)

                pair_prints: dict[str, tuple[float, float, float, int]] = {}
                if "event_contract," in pairs_txt:
                    for krow in csv.DictReader(io.StringIO(pairs_txt)):
                        ec = str(krow.get("event_contract") or "").strip()
                        try:
                            yp = float(krow.get("yes_price") or 0.0)
                            np = float(krow.get("no_price") or 0.0)
                            qty = float(krow.get("quantity") or 0.0)
                            p_ts_s = _parse_iso_ts(krow.get("pair_time"))
                            p_ts_ms = (p_ts_s * 1000) if p_ts_s is not None else now_ms
                            if ec and 0.0 < yp < 1.0 and 0.0 < np < 1.0 and qty > 0.0:
                                prev_pp = pair_prints.get(ec)
                                if prev_pp is None or p_ts_ms >= prev_pp[3]:
                                    pair_prints[ec] = (yp, np, qty, p_ts_ms)
                        except ValueError:
                            continue

                grouped: dict[str, dict[str, Mapping[str, str]]] = {}
                for prow in csv.DictReader(io.StringIO(prices_txt)):
                    ec = str(prow.get("event_contract") or "").strip()
                    sub = str(prow.get("subtype") or "").strip().upper()
                    if ec and sub in ("YES", "NO"):
                        grouped.setdefault(ec, {})[sub] = prow

                parsed_books: list[EventMarketBook] = []
                unexpired_count = 0
                for ec, legs in grouped.items():
                    y_row = legs.get("YES")
                    n_row = legs.get("NO")
                    if not y_row or not n_row:
                        continue
                    end_ts = _parse_iso_ts(y_row.get("expiration_date"))
                    if end_ts is not None and end_ts <= now_s:
                        continue
                    unexpired_count += 1
                    parts = ec.split("_")
                    pid = parts[0].upper() if parts else ec.upper()
                    self._fx_discovered_products.add(pid)
                    try:
                        oi = max(1.0, float(y_row.get("open_interest") or 10.0))
                    except ValueError:
                        oi = 10.0
                    depth_sh = min(500.0, max(10.0, round(oi * 0.25, 2)))

                    is_live_print = False
                    print_ts_ms = 0
                    if ec in pair_prints:
                        yp, np, pq, print_ts_ms = pair_prints[ec]
                        ya = min(0.99, round(yp + 0.01, 2))
                        yb = max(0.01, round(yp - 0.01, 2))
                        na = min(0.99, round(np + 0.01, 2))
                        nb = max(0.01, round(np - 0.01, 2))
                        sh = max(depth_sh, pq)
                        is_live_print = True
                    else:
                        try:
                            yp = float(y_row.get("end_price") or y_row.get("settlement_price") or 0.0)
                            np = float(n_row.get("end_price") or n_row.get("settlement_price") or 0.0)
                        except ValueError:
                            continue
                        if not (0.01 <= yp <= 0.99 and 0.01 <= np <= 0.99):
                            continue
                        ya = min(0.99, round(yp + 0.01, 2))
                        yb = max(0.01, round(yp - 0.01, 2))
                        na = min(0.99, round(np + 0.01, 2))
                        nb = max(0.01, round(np - 0.01, 2))
                        sh = depth_sh

                    pname = prod_names.get(pid, pid)
                    b = self.ingest_forecastex_market(
                        {
                            "market_id": ec,
                            "product_id": pid,
                            "title": f"ForecastEx {pname} ({ec})",
                            "end_ts": end_ts,
                            "yes_asks": [[ya, sh]],
                            "yes_bids": [[yb, sh]],
                            "no_asks": [[na, sh]],
                            "no_bids": [[nb, sh]],
                            "live_executable_quote": is_live_print,
                            "quote_ts_ms": print_ts_ms,
                        },
                        ts_ms=now_ms,
                    )
                    if b is not None:
                        parsed_books.append(b)

                self._fx_total_discovered = max(unexpired_count, len(parsed_books))
                self._fx_portal_cache = (time.time(), parsed_books, set(self._fx_discovered_products), self._fx_total_discovered)
                self._venue_modes["FORECASTEX"] = "PUBLIC_CFTC_PORTAL"
                self._venue_errors["FORECASTEX"] = ""
            else:
                self._venue_errors["FORECASTEX"] = "FORECASTEX_PUBLIC_FEED_UNAVAILABLE"

        # 2. Live IBKR Client Portal Web API auto-upgrade across ALL discovered ForecastEx symbols!
        gw = (self.env_cfg.get("IBKR_GATEWAY_URL") or "").strip().rstrip("/")
        if gw:
            is_local = gw.startswith("https://localhost") or gw.startswith("https://127.0.0.1")
            st_a, a_data, ms_a = await self._http_get_json(
                session, f"{gw}/iserver/auth/status", timeout_sec=4.0, allow_self_signed=is_local
            )
            if st_a == 200 and isinstance(a_data, Mapping):
                auth_ok = bool(a_data.get("authenticated")) and bool(a_data.get("connected"))
                if not auth_ok and a_data.get("connected"):
                    await self._http_get_json(session, f"{gw}/iserver/reauthenticate", timeout_sec=4.0, allow_self_signed=is_local)
                if auth_ok:
                    self._venue_authenticated["FORECASTEX"] = True
                    self._venue_modes["FORECASTEX"] = "IBKR_GATEWAY_LIVE"
                    self._venue_latencies_ms["FORECASTEX"] = round(ms_a, 2)
                    if (time.time() - self._ibkr_last_tickle) >= 50.0:
                        await self._http_get_json(session, f"{gw}/tickle", timeout_sec=4.0, allow_self_signed=is_local)
                        self._ibkr_last_tickle = time.time()

                    symbols = sorted(self._fx_discovered_products) or ["FF", "CPIY", "CPIC", "RGDP", "CAUNR", "CFBTC", "CFETH"]
                    sem_ib = asyncio.Semaphore(6)
                    conid_pairs: list[tuple[str, str, str, str]] = []

                    async def _discover_sym(sym: str) -> None:
                        async with sem_ib:
                            s_st, s_dat, _ = await self._http_get_json(
                                session, f"{gw}/iserver/secdef/search?symbol={urllib.parse.quote(sym)}", timeout_sec=5.0, allow_self_signed=is_local
                            )
                        if s_st != 200 or not isinstance(s_dat, list) or not s_dat:
                            return
                        ind_cid = str(s_dat[0].get("conid") or "").strip()
                        if not ind_cid:
                            return
                        async with sem_ib:
                            i_st, i_dat, _ = await self._http_get_json(
                                session, f"{gw}/iserver/secdef/info?conid={ind_cid}&sectype=OPT&exchange=FORECASTX", timeout_sec=6.0, allow_self_signed=is_local
                            )
                        if i_st != 200 or not isinstance(i_dat, list):
                            return
                        by_mat_strk: dict[tuple[str, str], dict[str, str]] = {}
                        for r in i_dat:
                            if isinstance(r, Mapping):
                                k = (str(r.get("maturityDate") or ""), str(r.get("strike") or ""))
                                right = str(r.get("right") or "").upper()
                                cid = str(r.get("conid") or "")
                                if cid and right in ("C", "P"):
                                    by_mat_strk.setdefault(k, {})[right] = cid
                        for (mat, strk), sides in by_mat_strk.items():
                            if "C" in sides and "P" in sides:
                                conid_pairs.append((f"{sym}_{mat}_{strk}", sym, sides["C"], sides["P"]))

                    await asyncio.gather(*(_discover_sym(s) for s in symbols))
                    all_cids = [c for _, _, yc, nc in conid_pairs for c in (yc, nc)]
                    q_by_cid: dict[str, Mapping[str, Any]] = {}
                    for idx in range(0, len(all_cids), 80):
                        batch_c = all_cids[idx : idx + 80]
                        snap_u = f"{gw}/iserver/marketdata/snapshot?conids={','.join(batch_c)}&fields=31,84,85,86,88,6509"
                        q_st, q_dat, _ = await self._http_get_json(session, snap_u, timeout_sec=6.0, allow_self_signed=is_local)
                        if q_st == 200 and isinstance(q_dat, list):
                            if not any(isinstance(x, Mapping) and ("84" in x or "86" in x) for x in q_dat):
                                await asyncio.sleep(0.15)
                                q_st, q_dat, _ = await self._http_get_json(session, snap_u, timeout_sec=6.0, allow_self_signed=is_local)
                            if q_st == 200 and isinstance(q_dat, list):
                                for x in q_dat:
                                    if isinstance(x, Mapping) and x.get("conid") is not None:
                                        q_by_cid[str(x["conid"])] = x

                    def _ib_lvl(q: Mapping[str, Any], pf: str, sf: str) -> list[list[float]]:
                        if q.get(pf) is None:
                            return []
                        try:
                            p_v = float(re.sub(r"[^0-9.\-]", "", str(q[pf])) or 0.0)
                            s_v = float(re.sub(r"[^0-9.\-]", "", str(q.get(sf) or 10.0)) or 10.0)
                            return [[p_v, max(1.0, s_v)]] if 0.0 < p_v < 1.0 else []
                        except ValueError:
                            return []

                    for slug, sym, yc, nc in conid_pairs:
                        yq = q_by_cid.get(yc, {})
                        nq = q_by_cid.get(nc, {})
                        ya = _ib_lvl(yq, "86", "85")
                        na = _ib_lvl(nq, "86", "85")
                        if ya and na:
                            self.ingest_forecastex_market(
                                {
                                    "market_id": slug,
                                    "product_id": sym,
                                    "title": f"ForecastEx IBKR {slug}",
                                    "yes_asks": ya,
                                    "yes_bids": _ib_lvl(yq, "84", "88"),
                                    "no_asks": na,
                                    "no_bids": _ib_lvl(nq, "84", "88"),
                                },
                                ts_ms=now_ms,
                            )

    def ingest_kalshi_market(
        self,
        raw_market: Mapping[str, Any],
        raw_orderbook: Mapping[str, Any] | None = None,
        *,
        event_meta: Mapping[str, Any] | None = None,
        ts_ms: int | None = None,
    ) -> EventMarketBook | None:
        now_ms = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
        ticker = str(raw_market.get("ticker") or raw_market.get("market_id") or "").strip()
        if not ticker:
            return None
        ev_ticker = str(raw_market.get("event_ticker") or (event_meta or {}).get("event_ticker") or ticker.rsplit("-", 1)[0]).strip()
        series_ticker = str(
            raw_market.get("series_ticker")
            or (event_meta or {}).get("series_ticker")
            or ev_ticker.split("-")[0]
        ).strip()
        title = str(raw_market.get("title") or (event_meta or {}).get("title") or ticker).strip()

        strike_type = str(raw_market.get("strike_type") or "").strip().lower()
        floor_s: float | None = None
        cap_s: float | None = None
        if raw_market.get("floor_strike") is not None:
            try:
                floor_s = float(raw_market["floor_strike"])
            except (TypeError, ValueError):
                floor_s = None
        if raw_market.get("cap_strike") is not None:
            try:
                cap_s = float(raw_market["cap_strike"])
            except (TypeError, ValueError):
                cap_s = None

        kind = "BINARY"
        line_val: float | None = None
        upper_val: float | None = None
        if strike_type in ("greater", "greater_or_equal") and floor_s is not None:
            kind = "THRESHOLD_ABOVE"
            line_val = floor_s
        elif strike_type in ("less", "less_or_equal") and cap_s is not None:
            kind = "THRESHOLD_BELOW"
            line_val = cap_s
        elif strike_type == "between" and floor_s is not None and cap_s is not None:
            kind = "BRACKET_BETWEEN"
            line_val = floor_s
            upper_val = cap_s

        mut_ex = bool(raw_market.get("mutually_exclusive") or (event_meta or {}).get("mutually_exclusive"))
        mex_grp = f"KAL_MEX::{ev_ticker}" if mut_ex else ""

        close_ts = _parse_iso_ts(raw_market.get("close_time") or raw_market.get("expiration_time"))
        end_ts = _parse_iso_ts(raw_market.get("expiration_time") or raw_market.get("close_time"))
        cross_key = str(raw_market.get("canonical_cross_key") or "").strip()
        if not cross_key:
            cross_key = _build_kalshi_canonical_cross_key(series_ticker, ev_ticker, strike_type, floor_s, close_ts, title)

        y_bids: list[PriceLevel] = []
        n_bids: list[PriceLevel] = []
        y_asks: list[PriceLevel] = []
        n_asks: list[PriceLevel] = []
        hydrated = False

        if raw_orderbook is not None:
            ob_fp = raw_orderbook.get("orderbook_fp") if isinstance(raw_orderbook.get("orderbook_fp"), Mapping) else None
            ob_leg = raw_orderbook.get("orderbook") if isinstance(raw_orderbook.get("orderbook"), Mapping) else None
            if ob_fp is not None:
                y_bids = _norm_price_levels(ob_fp.get("yes_dollars"), desc=True)
                n_bids = _norm_price_levels(ob_fp.get("no_dollars"), desc=True)
            elif ob_leg is not None:
                y_bids = _norm_price_levels(ob_leg.get("yes"), desc=True)
                n_bids = _norm_price_levels(ob_leg.get("no"), desc=True)
            else:
                y_bids = _norm_price_levels(raw_orderbook.get("yes_bids"), desc=True)
                n_bids = _norm_price_levels(raw_orderbook.get("no_bids"), desc=True)
                y_asks = _norm_price_levels(raw_orderbook.get("yes_asks"), desc=False)
                n_asks = _norm_price_levels(raw_orderbook.get("no_asks"), desc=False)

            if not y_asks and n_bids:
                y_asks = sorted(
                    [PriceLevel(round(1.0 - b.price, 4), b.size) for b in n_bids if 0.0001 <= round(1.0 - b.price, 4) <= 0.9999],
                    key=lambda x: x.price,
                )[:10]
            if not n_asks and y_bids:
                n_asks = sorted(
                    [PriceLevel(round(1.0 - b.price, 4), b.size) for b in y_bids if 0.0001 <= round(1.0 - b.price, 4) <= 0.9999],
                    key=lambda x: x.price,
                )[:10]
            hydrated = True
        elif raw_market.get("yes_asks") is not None or raw_market.get("no_asks") is not None:
            y_asks = _norm_price_levels(raw_market.get("yes_asks"), desc=False)
            y_bids = _norm_price_levels(raw_market.get("yes_bids"), desc=True)
            n_asks = _norm_price_levels(raw_market.get("no_asks"), desc=False)
            n_bids = _norm_price_levels(raw_market.get("no_bids"), desc=True)
            hydrated = bool(y_asks or n_asks)

        book = EventMarketBook(
            venue="KALSHI",
            market_id=ticker,
            event_key=f"KAL::{ev_ticker}",
            title=title,
            currency="USD",
            status="OPEN",
            mutually_exclusive_group=mex_grp,
            outcome_label=str(raw_market.get("yes_sub_title") or raw_market.get("subtitle") or ticker),
            market_kind=kind,
            line_value=line_val,
            upper_line_value=upper_val,
            canonical_cross_key=cross_key,
            end_ts=end_ts,
            yes_bids=y_bids,
            yes_asks=y_asks,
            no_bids=n_bids,
            no_asks=n_asks,
            explicit_two_sided_asks=True,
            hydrated=hydrated,
            last_update_ms=now_ms,
        )
        prev = self.kalshi_books.get(ticker)
        self._update_velocity(prev, book)
        self.kalshi_books[ticker] = book
        if hydrated:
            self._record_book_rollup(book)
        return book

    async def _poll_kalshi_catalog_and_books(self, session: Any, *, max_hydrate: int = 120) -> None:
        now_ms = int(time.time() * 1000)
        discovered_raw: dict[str, tuple[Mapping[str, Any], Mapping[str, Any] | None]] = {}

        # 1. Paginated open markets (`mve_filter=exclude` skips parlay spam)
        cursor = ""
        for _ in range(3):
            u = f"{KALSHI_API_BASE_URL}/markets?status=open&mve_filter=exclude&limit=200"
            if cursor:
                u += f"&cursor={urllib.parse.quote(cursor)}"
            st, data, ms = await self._http_get_json(session, u, timeout_sec=10.0)
            self._venue_latencies_ms["KALSHI"] = round(ms, 2)
            if st != 200 or not isinstance(data, Mapping):
                break
            mkts = data.get("markets")
            if not isinstance(mkts, list) or not mkts:
                break
            for m in mkts:
                if isinstance(m, Mapping) and m.get("ticker"):
                    discovered_raw[str(m["ticker"])] = (m, None)
            cursor = str(data.get("cursor") or "").strip()
            if not cursor or len(mkts) < 200:
                break

        # 2. Targeted macro, economic, crypto, financial & climate series with nested markets
        sem_ev = asyncio.Semaphore(6)

        async def _fetch_series(series: str) -> None:
            u_s = f"{KALSHI_API_BASE_URL}/events?status=open&with_nested_markets=true&series_ticker={series}&limit=30"
            async with sem_ev:
                st_s, dat_s, _ = await self._http_get_json(session, u_s, timeout_sec=10.0)
            if st_s == 200 and isinstance(dat_s, Mapping) and isinstance(dat_s.get("events"), list):
                for ev in dat_s["events"]:
                    if not isinstance(ev, Mapping):
                        continue
                    for m in ev.get("markets") or []:
                        if isinstance(m, Mapping) and m.get("ticker"):
                            discovered_raw[str(m["ticker"])] = (m, ev)

        await asyncio.gather(*(_fetch_series(s) for s in KALSHI_TARGET_SERIES))

        if not discovered_raw:
            self._venue_errors["KALSHI"] = "KALSHI_DISCOVERY_EMPTY"
            return

        self._kalshi_total_discovered = len(discovered_raw)
        self._venue_errors["KALSHI"] = ""
        fx_cross_keys = {b.canonical_cross_key for b in self.fx_books.values() if b.canonical_cross_key}

        def _score_market(item: tuple[str, tuple[Mapping[str, Any], Mapping[str, Any] | None]]) -> tuple[int, float]:
            tkr, (m, ev) = item
            st_tok = str((ev or {}).get("series_ticker") or m.get("event_ticker") or "").split("-")[0].upper()
            b_preview = self.ingest_kalshi_market(m, None, event_meta=ev, ts_ms=now_ms)
            has_cross = 0 if (b_preview and b_preview.canonical_cross_key in fx_cross_keys) else 1
            in_target = 0 if st_tok in KALSHI_TARGET_SERIES else 1
            try:
                ya = float(m.get("yes_ask_dollars") or 1.0)
                yb = float(m.get("yes_bid_dollars") or 0.0)
                oi = float(m.get("open_interest_fp") or m.get("volume_fp") or 0.0)
            except (TypeError, ValueError):
                ya, yb, oi = 1.0, 0.0, 0.0
            active_quote = 0 if (0.01 <= ya <= 0.99 and yb >= 0.01) else 1
            return (has_cross * 4 + in_target * 2 + active_quote, -oi)

        ranked_tickers = [k for k, _ in sorted(discovered_raw.items(), key=_score_market)]
        hydrate_targets = ranked_tickers[:max_hydrate]

        sem_ob = asyncio.Semaphore(8)

        async def _hydrate_ticker(tkr: str) -> None:
            m_raw, ev_raw = discovered_raw[tkr]
            u_ob = f"{KALSHI_API_BASE_URL}/markets/{urllib.parse.quote(tkr)}/orderbook"
            async with sem_ob:
                st_o, dat_o, ms_o = await self._http_get_json(session, u_ob, timeout_sec=8.0)
                await asyncio.sleep(0.03)
            if st_o == 200 and isinstance(dat_o, Mapping):
                self._venue_latencies_ms["KALSHI"] = round(ms_o, 2)
                self._venue_frames["KALSHI"] += 1
                self.ingest_kalshi_market(m_raw, dat_o, event_meta=ev_raw, ts_ms=now_ms)

        await asyncio.gather(*(_hydrate_ticker(t) for t in hydrate_targets))

    def _compute_latency_decayed_edges(
        self,
        edge_0ms: float,
        books: Sequence[EventMarketBook],
        sides: Sequence[str],
        clip_notional: float,
    ) -> tuple[float, float]:
        leg_alloc = clip_notional / max(1, len(books))
        decay_50 = 0.0
        decay_150 = 0.0
        for b, side in zip(books, sides):
            sp = min(350.0, max(8.0, b.spread_bps()))
            top_not = max(5.0, b.top_ask_notional(side))
            depl = min(2.0, leg_alloc / top_not)
            mult = 1.6 if b.in_play else (1.0 if b.venue == "STX_ON" else 0.75)
            vel = b.quote_velocity_bps_per_s
            decay_50 += mult * (vel * 0.050 + 0.05 * sp * (0.25 + 0.35 * depl))
            decay_150 += mult * (vel * 0.150 + 0.14 * sp * (0.25 + 0.35 * depl))
        decay_50 = max(0.25, decay_50)
        decay_150 = max(decay_50 + 0.50, decay_150)
        return (edge_0ms - decay_50, edge_0ms - decay_150)

    def _emit_signal(
        self,
        *,
        ts_ms: int,
        strategy_code: str,
        symbol_or_event: str,
        leg_summary: str,
        currency: str,
        clip_notional: float,
        gross_edge_bps: float,
        fee_bps: float,
        net_edge_0ms: float,
        books: Sequence[EventMarketBook],
        sides: Sequence[str],
        exec_depth: float,
        extra_meta: Mapping[str, Any] | None = None,
        record_to_store: bool = True,
    ) -> ArbSignalRecord | None:
        self._best_net_edge_bps_0ms = max(self._best_net_edge_bps_0ms, net_edge_0ms)
        if net_edge_0ms < MIN_RECORD_EDGE_BPS:
            return None
        e50, e150 = self._compute_latency_decayed_edges(net_edge_0ms, books, sides, clip_notional)
        p0 = clip_notional * (net_edge_0ms / 10_000.0)
        p50 = clip_notional * (e50 / 10_000.0)
        p150 = clip_notional * (e150 / 10_000.0)

        venues_involved = {b.venue for b in books}
        lat_map = {v: self._venue_latencies_ms.get(v, 0.0) for v in sorted(venues_involved)}
        snap: dict[str, Any] = {
            "legs": [
                {
                    "venue": b.venue,
                    "id": b.market_id,
                    "side": s,
                    "asks": [[lvl.price, lvl.size] for lvl in (b.yes_asks if s == "YES" else b.no_asks)[:3]],
                }
                for b, s in zip(books, sides)
            ]
        }
        if extra_meta:
            snap.update(extra_meta)

        rec = ArbSignalRecord(
            ts_ms=ts_ms,
            engine=ENGINE_NAME,
            strategy_code=strategy_code,
            symbol_or_event=symbol_or_event,
            leg_summary=leg_summary,
            currency=currency,
            clip_notional=round(clip_notional, 2),
            gross_edge_bps=round(gross_edge_bps, 4),
            fee_bps=round(fee_bps, 4),
            net_edge_bps_0ms=round(net_edge_0ms, 4),
            net_edge_bps_50ms=round(e50, 4),
            net_edge_bps_150ms=round(e150, 4),
            net_profit_0ms=round(p0, 6),
            net_profit_50ms=round(p50, 6),
            net_profit_150ms=round(p150, 6),
            executable_depth_notional=round(exec_depth, 2),
            venue_latencies_ms=lat_map,
            l2_snapshot_json=_dumps_json(snap),
        )
        if record_to_store and self.store.record_signal(rec):
            for v in venues_involved:
                self._venue_signals[v] = self._venue_signals.get(v, 0) + 1
        return rec

    def evaluate_all_signals(self, ts_ms: int | None = None, *, record_to_store: bool = True) -> list[ArbSignalRecord]:
        now_ms = int(time.time() * 1000) if ts_ms is None else int(ts_ms)
        now_s = now_ms / 1000.0
        emitted: list[ArbSignalRecord] = []

        # --- SUB-ENGINE 1: STX ONTARIO (CAD, June 2026: 0% Maker + Parabolic Taker) ---
        stx_hydrated = [b for b in self.stx_books.values() if b.hydrated]
        by_stx_mex: dict[str, list[EventMarketBook]] = {}
        by_stx_ev: dict[str, list[EventMarketBook]] = {}
        total_stx_mex_counts: dict[str, int] = {}
        for all_b in self.stx_books.values():
            if all_b.mutually_exclusive_group:
                total_stx_mex_counts[all_b.mutually_exclusive_group] = (
                    total_stx_mex_counts.get(all_b.mutually_exclusive_group, 0) + 1
                )
        for b in stx_hydrated:
            by_stx_ev.setdefault(b.event_key, []).append(b)
            if b.mutually_exclusive_group:
                by_stx_mex.setdefault(b.mutually_exclusive_group, []).append(b)

        # 1a. STX_COMPLETE_SET (2-sided binary or multi-outcome mutually-exclusive group)
        for b in stx_hydrated:
            if b.yes_asks and b.no_asks:
                for clip in CLIP_SIZES:
                    sol = solve_stx_equalized_bundle([b.yes_asks, b.no_asks], clip)
                    if sol is not None:
                        sig = self._emit_signal(
                            ts_ms=now_ms,
                            strategy_code="STX_COMPLETE_SET",
                            symbol_or_event=b.market_id,
                            leg_summary=f"STX Complete Set {b.title} YES@{sol['vwaps'][0]:.3f} + NO@{sol['vwaps'][1]:.3f}",
                            currency="CAD",
                            clip_notional=clip,
                            gross_edge_bps=sol["gross_edge_bps"],
                            fee_bps=sol["fee_bps"],
                            net_edge_0ms=sol["net_edge_bps_0ms"],
                            books=[b, b],
                            sides=["YES", "NO"],
                            exec_depth=sol["executable_depth_notional"],
                            extra_meta={"shares": [round(q, 4) for q in sol["shares"]]},
                            record_to_store=record_to_store,
                        )
                        if sig is not None:
                            emitted.append(sig)
            # STX_OVERROUND_MAKER passive 0%-Maker bid on wide spread + Taker opposite leg
            if b.yes_bids and b.yes_asks and b.no_asks:
                passive_yes_px = round(b.yes_bids[0].price + 0.01, 2)
                if 0.02 <= passive_yes_px < b.yes_asks[0].price:
                    synth_yes = [PriceLevel(passive_yes_px, max(200.0, b.yes_bids[0].size))]
                    sol_m = solve_stx_equalized_bundle([synth_yes, b.no_asks], 100.0, is_maker_legs=(True, False))
                    if sol_m is not None and sol_m["net_edge_bps_0ms"] >= MIN_RECORD_EDGE_BPS:
                        sig_m = self._emit_signal(
                            ts_ms=now_ms,
                            strategy_code="STX_OVERROUND_MAKER",
                            symbol_or_event=b.market_id,
                            leg_summary=f"STX Maker Anchor {b.title} MakerYES@{passive_yes_px:.2f} + TakerNO@{sol_m['vwaps'][1]:.2f}",
                            currency="CAD",
                            clip_notional=100.0,
                            gross_edge_bps=sol_m["gross_edge_bps"],
                            fee_bps=sol_m["fee_bps"],
                            net_edge_0ms=sol_m["net_edge_bps_0ms"],
                            books=[b, b],
                            sides=["YES", "NO"],
                            exec_depth=sol_m["executable_depth_notional"],
                            extra_meta={"execution_mode": "PASSIVE_MAKER_TAKER_0PCT"},
                            record_to_store=record_to_store,
                        )
                        if sig_m is not None:
                            emitted.append(sig_m)

        for grp_id, grp_books in by_stx_mex.items():
            min_outcomes = 3 if grp_id in self._stx_3way_groups else 2
            if len(grp_books) < min_outcomes or len(grp_books) != total_stx_mex_counts.get(grp_id, 0):
                continue
            if all(gb.yes_asks for gb in grp_books):
                for clip in CLIP_SIZES:
                    sol = solve_stx_equalized_bundle([gb.yes_asks for gb in grp_books], clip)
                    if sol is not None:
                        sig = self._emit_signal(
                            ts_ms=now_ms,
                            strategy_code="STX_COMPLETE_SET",
                            symbol_or_event=grp_id,
                            leg_summary=f"STX {len(grp_books)}-Way Complete Set ({grp_id})",
                            currency="CAD",
                            clip_notional=clip,
                            gross_edge_bps=sol["gross_edge_bps"],
                            fee_bps=sol["fee_bps"],
                            net_edge_0ms=sol["net_edge_bps_0ms"],
                            books=grp_books,
                            sides=["YES"] * len(grp_books),
                            exec_depth=sol["executable_depth_notional"],
                            record_to_store=record_to_store,
                        )
                        if sig is not None:
                            emitted.append(sig)

        # 1b. STX_DOMINANCE & STX_INPLAY_STALE within same sporting event
        for ev_k, ev_books in by_stx_ev.items():
            ref_upd = max(now_ms, max(eb.last_update_ms for eb in ev_books))
            for eb in ev_books:
                if eb.in_play and (ref_upd - eb.last_update_ms) >= 15_000 and eb.yes_asks and eb.no_asks:
                    sol_s = solve_stx_equalized_bundle([eb.yes_asks, eb.no_asks], 100.0)
                    if sol_s is not None:
                        sig_s = self._emit_signal(
                            ts_ms=now_ms,
                            strategy_code="STX_INPLAY_STALE",
                            symbol_or_event=eb.market_id,
                            leg_summary=f"STX In-Play Stale ({ref_upd - eb.last_update_ms}ms lag) {eb.title}",
                            currency="CAD",
                            clip_notional=100.0,
                            gross_edge_bps=sol_s["gross_edge_bps"],
                            fee_bps=sol_s["fee_bps"],
                            net_edge_0ms=sol_s["net_edge_bps_0ms"],
                            books=[eb, eb],
                            sides=["YES", "NO"],
                            exec_depth=sol_s["executable_depth_notional"],
                            record_to_store=record_to_store,
                        )
                        if sig_s is not None:
                            emitted.append(sig_s)

            # Totals dominance: Over X + Under Y where X < Y
            overs = [(eb, eb.line_value, eb.yes_asks, "YES") for eb in ev_books if eb.market_kind == "TOTAL_OVER" and eb.line_value is not None and eb.yes_asks]
            unders = [(eb, eb.line_value, eb.yes_asks, "YES") for eb in ev_books if eb.market_kind == "TOTAL_UNDER" and eb.line_value is not None and eb.yes_asks]
            unders.extend([(eb, eb.line_value, eb.no_asks, "NO") for eb in ev_books if eb.market_kind == "TOTAL_OVER" and eb.line_value is not None and eb.no_asks])

            for b_o, x_val, o_asks, o_side in overs:
                for b_u, y_val, u_asks, u_side in unders:
                    if b_o.market_id == b_u.market_id or x_val is None or y_val is None or x_val >= y_val:
                        continue
                    for clip in CLIP_SIZES:
                        sol = solve_stx_equalized_bundle([o_asks, u_asks], clip)
                        if sol is not None:
                            sig = self._emit_signal(
                                ts_ms=now_ms,
                                strategy_code="STX_DOMINANCE",
                                symbol_or_event=ev_k,
                                leg_summary=f"STX Total Middle Over {x_val:g}@{sol['vwaps'][0]:.3f} + Under {y_val:g}@{sol['vwaps'][1]:.3f}",
                                currency="CAD",
                                clip_notional=clip,
                                gross_edge_bps=sol["gross_edge_bps"],
                                fee_bps=sol["fee_bps"],
                                net_edge_0ms=sol["net_edge_bps_0ms"],
                                books=[b_o, b_u],
                                sides=[o_side, u_side],
                                exec_depth=sol["executable_depth_notional"],
                                extra_meta={"middle_payout_cad": round(sol["middle_payout"], 4)},
                                record_to_store=record_to_store,
                            )
                            if sig is not None:
                                emitted.append(sig)

            # Spread / Moneyline dominance
            spreads = [eb for eb in ev_books if eb.market_kind in ("SPREAD", "MONEYLINE") and eb.line_value is not None]
            for i_s, b1 in enumerate(spreads):
                for b2 in spreads[i_s + 1 :]:
                    assert b1.line_value is not None and b2.line_value is not None
                    pair_legs: tuple[EventMarketBook, list[PriceLevel], str, EventMarketBook, list[PriceLevel], str, str] | None = None
                    if b1.team_key and b1.team_key == b2.team_key and b1.line_value != b2.line_value:
                        dom, sub = (b1, b2) if b1.line_value > b2.line_value else (b2, b1)
                        if dom.yes_asks and sub.no_asks:
                            pair_legs = (dom, dom.yes_asks, "YES", sub, sub.no_asks, "NO", f"{dom.team_key} {dom.line_value:+g} vs NO({sub.line_value:+g})")
                    elif b1.team_key and b2.team_key and b1.team_key != b2.team_key and (b1.line_value + b2.line_value) > 0.0:
                        if b1.yes_asks and b2.yes_asks:
                            pair_legs = (b1, b1.yes_asks, "YES", b2, b2.yes_asks, "YES", f"{b1.team_key} {b1.line_value:+g} + {b2.team_key} {b2.line_value:+g}")
                    if pair_legs is not None:
                        lb1, lad1, s1, lb2, lad2, s2, desc = pair_legs
                        for clip in CLIP_SIZES:
                            sol = solve_stx_equalized_bundle([lad1, lad2], clip)
                            if sol is not None:
                                sig = self._emit_signal(
                                    ts_ms=now_ms,
                                    strategy_code="STX_DOMINANCE",
                                    symbol_or_event=ev_k,
                                    leg_summary=f"STX Spread Dominance {desc}",
                                    currency="CAD",
                                    clip_notional=clip,
                                    gross_edge_bps=sol["gross_edge_bps"],
                                    fee_bps=sol["fee_bps"],
                                    net_edge_0ms=sol["net_edge_bps_0ms"],
                                    books=[lb1, lb2],
                                    sides=[s1, s2],
                                    exec_depth=sol["executable_depth_notional"],
                                    record_to_store=record_to_store,
                                )
                                if sig is not None:
                                    emitted.append(sig)

        # --- SUB-ENGINE 2A: INTRA-VENUE STRIKE DOMINANCE (`KALSHI_INTRA_D1` & `FX_INTRA_D1`) ---
        for venue_books, strat_code, fee_fn, is_fx in (
            (self.kalshi_books, "KALSHI_INTRA_D1", kalshi_taker_fee, False),
            (self.fx_books, "FX_INTRA_D1", (lambda _p: FORECASTEX_FEE_PER_SIDE), True),
        ):
            by_ev: dict[str, list[EventMarketBook]] = {}
            by_mex: dict[str, list[EventMarketBook]] = {}
            total_mex_counts: dict[str, int] = {}
            for b in venue_books.values():
                if b.mutually_exclusive_group:
                    total_mex_counts[b.mutually_exclusive_group] = total_mex_counts.get(b.mutually_exclusive_group, 0) + 1
                if not b.hydrated or (is_fx and not b.live_executable_quote):
                    continue
                by_ev.setdefault(b.event_key, []).append(b)
                if b.mutually_exclusive_group:
                    by_mex.setdefault(b.mutually_exclusive_group, []).append(b)

            for ev_k, ladders in by_ev.items():
                aboves = sorted(
                    [b for b in ladders if b.market_kind == "THRESHOLD_ABOVE" and b.line_value is not None and b.yes_asks and b.no_asks],
                    key=lambda x: float(x.line_value or 0.0),
                )
                # Check adjacent & best-ask dominance pairs (K1 < K2: Buy YES(K1) + Buy NO(K2))
                for idx_a, b_low in enumerate(aboves):
                    for b_high in aboves[idx_a + 1 : idx_a + 6]:
                        if (b_low.line_value or 0.0) >= (b_high.line_value or 0.0):
                            continue
                        if is_fx and b_low.quote_ts_ms > 0 and b_high.quote_ts_ms > 0:
                            if abs(b_low.quote_ts_ms - b_high.quote_ts_ms) > 120_000:
                                continue
                        if (b_low.yes_asks[0].price + b_high.no_asks[0].price) > 1.03:
                            continue
                        d_low = max(0.0, ((b_low.end_ts or now_s) - now_s) / 86400.0) if is_fx else None
                        d_high = max(0.0, ((b_high.end_ts or now_s) - now_s) / 86400.0) if is_fx else None
                        for clip in CLIP_SIZES:
                            sol = solve_par_event_bundle(
                                [(b_low.yes_asks, fee_fn, d_low), (b_high.no_asks, fee_fn, d_high)],
                                clip,
                            )
                            if sol is not None:
                                sig = self._emit_signal(
                                    ts_ms=now_ms,
                                    strategy_code=strat_code,
                                    symbol_or_event=ev_k,
                                    leg_summary=f"{strat_code} YES>{b_low.line_value:g}@{sol['vwaps'][0]:.3f} + NO>{b_high.line_value:g}@{sol['vwaps'][1]:.3f}",
                                    currency="USD",
                                    clip_notional=clip,
                                    gross_edge_bps=sol["gross_edge_bps"],
                                    fee_bps=sol["fee_bps"],
                                    net_edge_0ms=sol["net_edge_bps_0ms"],
                                    books=[b_low, b_high],
                                    sides=["YES", "NO"],
                                    exec_depth=sol["executable_depth_notional"],
                                    record_to_store=record_to_store,
                                )
                                if sig is not None:
                                    emitted.append(sig)

                belows = sorted(
                    [b for b in ladders if b.market_kind == "THRESHOLD_BELOW" and b.line_value is not None and b.yes_asks and b.no_asks],
                    key=lambda x: float(x.line_value or 0.0),
                )
                # For <= K contracts (K1 < K2): Buy NO(<=K1) + Buy YES(<=K2)
                for idx_b, b_low in enumerate(belows):
                    for b_high in belows[idx_b + 1 : idx_b + 6]:
                        if (b_low.line_value or 0.0) >= (b_high.line_value or 0.0):
                            continue
                        if is_fx and b_low.quote_ts_ms > 0 and b_high.quote_ts_ms > 0:
                            if abs(b_low.quote_ts_ms - b_high.quote_ts_ms) > 120_000:
                                continue
                        if (b_low.no_asks[0].price + b_high.yes_asks[0].price) > 1.03:
                            continue
                        d_low = max(0.0, ((b_low.end_ts or now_s) - now_s) / 86400.0) if is_fx else None
                        d_high = max(0.0, ((b_high.end_ts or now_s) - now_s) / 86400.0) if is_fx else None
                        for clip in CLIP_SIZES:
                            sol_b = solve_par_event_bundle(
                                [(b_low.no_asks, fee_fn, d_low), (b_high.yes_asks, fee_fn, d_high)],
                                clip,
                            )
                            if sol_b is not None:
                                sig_b = self._emit_signal(
                                    ts_ms=now_ms,
                                    strategy_code=strat_code,
                                    symbol_or_event=ev_k,
                                    leg_summary=f"{strat_code} NO<={b_low.line_value:g}@{sol_b['vwaps'][0]:.3f} + YES<={b_high.line_value:g}@{sol_b['vwaps'][1]:.3f}",
                                    currency="USD",
                                    clip_notional=clip,
                                    gross_edge_bps=sol_b["gross_edge_bps"],
                                    fee_bps=sol_b["fee_bps"],
                                    net_edge_0ms=sol_b["net_edge_bps_0ms"],
                                    books=[b_low, b_high],
                                    sides=["NO", "YES"],
                                    exec_depth=sol_b["executable_depth_notional"],
                                    record_to_store=record_to_store,
                                )
                                if sig_b is not None:
                                    emitted.append(sig_b)

            # Exhaustive mutually-exclusive bracket bundle (requires ALL discovered outcomes in group to be hydrated!)
            for mex_id, m_books in by_mex.items():
                if len(m_books) < 2 or len(m_books) != total_mex_counts.get(mex_id, 0) or not all(mb.yes_asks for mb in m_books):
                    continue
                has_numeric = any(mb.market_kind in ("THRESHOLD_BELOW", "BRACKET_BETWEEN", "THRESHOLD_ABOVE") for mb in m_books)
                if has_numeric:
                    has_lo = any(mb.market_kind == "THRESHOLD_BELOW" for mb in m_books)
                    has_hi = any(mb.market_kind == "THRESHOLD_ABOVE" for mb in m_books)
                    if not (has_lo and has_hi):
                        continue
                top_sum = sum(mb.yes_asks[0].price for mb in m_books)
                if top_sum > 1.03 or top_sum < 0.50:
                    continue
                legs_spec = [
                    (mb.yes_asks, fee_fn, (max(0.0, ((mb.end_ts or now_s) - now_s) / 86400.0) if is_fx else None))
                    for mb in m_books
                ]
                for clip in CLIP_SIZES:
                    sol = solve_par_event_bundle(legs_spec, clip)
                    if sol is not None:
                        sig = self._emit_signal(
                            ts_ms=now_ms,
                            strategy_code=strat_code,
                            symbol_or_event=mex_id,
                            leg_summary=f"{strat_code} {len(m_books)}-Bracket Partition ({mex_id})",
                            currency="USD",
                            clip_notional=clip,
                            gross_edge_bps=sol["gross_edge_bps"],
                            fee_bps=sol["fee_bps"],
                            net_edge_0ms=sol["net_edge_bps_0ms"],
                            books=m_books,
                            sides=["YES"] * len(m_books),
                            exec_depth=sol["executable_depth_notional"],
                            record_to_store=record_to_store,
                        )
                        if sig is not None:
                            emitted.append(sig)

            # `KALSHI_INTRA_BOX2`: 3-leg `NO([a,b]) + YES(>k_lo) + NO(>k_hi)` (`min $2.00` payout;
            # strictly avoids `BOX1` Triple-Zero hole on `(k_lo, a)` under unrounded 60s BRTI average).
            if strat_code == "KALSHI_INTRA_D1":
                kal_series_buckets: dict[tuple[str, str], list[EventMarketBook]] = {}
                for kb in venue_books.values():
                    if not kb.hydrated or kb.market_kind not in ("BRACKET_BETWEEN", "THRESHOLD_ABOVE"):
                        continue
                    ev_u = kb.event_key.upper()
                    parts_k = ev_u.split("-", 1)
                    ser_u = {"KXBTCD": "KXBTC", "KXETHD": "KXETH", "KXINXD": "KXINX", "KXSOLD": "KXSOL"}.get(parts_k[0], parts_k[0])
                    exp_tag = parts_k[1] if len(parts_k) == 2 else str((kb.end_ts or 0) // 60)
                    kal_series_buckets.setdefault((ser_u, exp_tag), []).append(kb)
                for (ser_u, exp_tag), k_books in kal_series_buckets.items():
                    brs = [b for b in k_books if b.market_kind == "BRACKET_BETWEEN" and b.line_value is not None and b.upper_line_value is not None and b.no_asks]
                    abvs = sorted(
                        [b for b in k_books if b.market_kind == "THRESHOLD_ABOVE" and b.line_value is not None and b.yes_asks and b.no_asks],
                        key=lambda x: float(x.line_value or 0.0),
                    )
                    if not brs or len(abvs) < 2:
                        continue
                    for b_br in brs:
                        a_val = float(b_br.line_value or 0.0)
                        b_val = float(b_br.upper_line_value or 0.0)
                        low_cands = [t for t in abvs if float(t.line_value or 0.0) < a_val - 1e-9]
                        high_cands = [t for t in abvs if float(t.line_value or 0.0) >= b_val - 1e-9]
                        if not low_cands or not high_cands:
                            continue
                        t_lo = low_cands[-1]
                        t_hi = high_cands[0]
                        if b_br.end_ts and t_lo.end_ts and abs(b_br.end_ts - t_lo.end_ts) > 60:
                            continue
                        if b_br.end_ts and t_hi.end_ts and abs(b_br.end_ts - t_hi.end_ts) > 60:
                            continue
                        ok_b2, _, _ = verify_kalshi_bracket_threshold_box(
                            bracket_low=a_val,
                            bracket_high=b_val,
                            low_threshold=float(t_lo.line_value or 0.0),
                            high_threshold=float(t_hi.line_value or 0.0),
                            box_variant="BOX2",
                        )
                        if not ok_b2:
                            continue
                        top3_taker = b_br.no_asks[0].price + t_lo.yes_asks[0].price + t_hi.no_asks[0].price
                        if top3_taker < 2.00:
                            for clip in CLIP_SIZES:
                                sol_b2 = solve_kalshi_box2_bundle(
                                    [(b_br.no_asks, kalshi_taker_fee), (t_lo.yes_asks, kalshi_taker_fee), (t_hi.no_asks, kalshi_taker_fee)],
                                    clip,
                                )
                                if sol_b2 is not None and sol_b2["net_profit_0ms"] > 0.0:
                                    sig_b2 = self._emit_signal(
                                        ts_ms=now_ms,
                                        strategy_code="KALSHI_INTRA_BOX2",
                                        symbol_or_event=f"{ser_u}-{exp_tag}",
                                        leg_summary=f"KALSHI_BOX2 NO[{a_val:g},{b_val:g}]@{sol_b2['vwaps'][0]:.3f}+YES>{t_lo.line_value:g}@{sol_b2['vwaps'][1]:.3f}+NO>{t_hi.line_value:g}@{sol_b2['vwaps'][2]:.3f}",
                                        currency="USD",
                                        clip_notional=clip,
                                        gross_edge_bps=sol_b2["gross_edge_bps"],
                                        fee_bps=sol_b2["fee_bps"],
                                        net_edge_0ms=sol_b2["net_edge_bps_0ms"],
                                        books=[b_br, t_lo, t_hi],
                                        sides=["NO", "YES", "NO"],
                                        exec_depth=sol_b2["executable_depth_notional"],
                                        extra_meta={
                                            "box_variant": "BOX2",
                                            "min_guaranteed_payout_per_set": 2.0,
                                            "jurisdiction": "US_SHADOW_ONLY_D008",
                                            "d007_min_nav_usd": 500.0,
                                            "execution_mode": "TAKER",
                                        },
                                        record_to_store=record_to_store,
                                    )
                                    if sig_b2 is not None:
                                        emitted.append(sig_b2)
                        # Also evaluate 0%-fee Maker join-bid path on wide L1 spreads
                        if b_br.no_bids and t_lo.yes_bids and t_hi.no_bids:
                            def _join_lvl(asks: list[PriceLevel], bids: list[PriceLevel]) -> list[PriceLevel]:
                                px = round(min(asks[0].price - 0.01, bids[0].price + 0.01), 2) if (asks[0].price - bids[0].price) >= 0.02 else asks[0].price
                                return [PriceLevel(px, min(asks[0].size, bids[0].size))]
                            m_legs = [
                                (_join_lvl(b_br.no_asks, b_br.no_bids), (lambda _p: 0.0)),
                                (_join_lvl(t_lo.yes_asks, t_lo.yes_bids), (lambda _p: 0.0)),
                                (_join_lvl(t_hi.no_asks, t_hi.no_bids), (lambda _p: 0.0)),
                            ]
                            if sum(lv[0].price for lv, _ in m_legs) < 1.995:
                                sol_m2 = solve_kalshi_box2_bundle(m_legs, 100.0)
                                if sol_m2 is not None and sol_m2["net_profit_0ms"] > 0.0:
                                    sig_m2 = self._emit_signal(
                                        ts_ms=now_ms,
                                        strategy_code="KALSHI_INTRA_BOX2",
                                        symbol_or_event=f"{ser_u}-{exp_tag}",
                                        leg_summary=f"KALSHI_BOX2_MAKER NO[{a_val:g},{b_val:g}]@{sol_m2['vwaps'][0]:.2f}+YES>{t_lo.line_value:g}@{sol_m2['vwaps'][1]:.2f}+NO>{t_hi.line_value:g}@{sol_m2['vwaps'][2]:.2f}",
                                        currency="USD",
                                        clip_notional=100.0,
                                        gross_edge_bps=sol_m2["gross_edge_bps"],
                                        fee_bps=0.0,
                                        net_edge_0ms=sol_m2["net_edge_bps_0ms"],
                                        books=[b_br, t_lo, t_hi],
                                        sides=["NO", "YES", "NO"],
                                        exec_depth=sol_m2["executable_depth_notional"],
                                        extra_meta={
                                            "box_variant": "BOX2",
                                            "min_guaranteed_payout_per_set": 2.0,
                                            "jurisdiction": "US_SHADOW_ONLY_D008",
                                            "d007_min_nav_usd": 500.0,
                                            "execution_mode": "PASSIVE_MAKER_0PCT",
                                        },
                                        record_to_store=record_to_store,
                                    )
                                    if sig_m2 is not None:
                                        emitted.append(sig_m2)

        # --- SUB-ENGINE 2B: FORECASTEX <-> KALSHI CROSS-VENUE (`FX_KALSHI_CROSS`) ---
        fx_by_cross: dict[str, list[EventMarketBook]] = {}
        for fb in self.fx_books.values():
            if not fb.hydrated or not fb.canonical_cross_key or not fb.live_executable_quote:
                continue
            if fb.quote_ts_ms > 0 and abs(now_ms - fb.quote_ts_ms) > 900_000:
                continue
            fx_by_cross.setdefault(fb.canonical_cross_key, []).append(fb)

        fx_fee_fn = lambda _p: FORECASTEX_FEE_PER_SIDE
        for kb in self.kalshi_books.values():
            if not kb.hydrated or not kb.canonical_cross_key:
                continue
            for fb in fx_by_cross.get(kb.canonical_cross_key, ()):
                fx_days = max(0.0, ((fb.end_ts or now_s) - now_s) / 86400.0)
                # Direction 1: Buy ForecastEx YES + Buy Kalshi NO
                if fb.yes_asks and kb.no_asks and (fb.yes_asks[0].price + kb.no_asks[0].price) <= 1.04:
                    for clip in CLIP_SIZES:
                        sol1 = solve_par_event_bundle(
                            [(fb.yes_asks, fx_fee_fn, fx_days), (kb.no_asks, kalshi_taker_fee, None)],
                            clip,
                        )
                        if sol1 is not None:
                            sig1 = self._emit_signal(
                                ts_ms=now_ms,
                                strategy_code="FX_KALSHI_CROSS",
                                symbol_or_event=kb.canonical_cross_key,
                                leg_summary=f"Buy FX YES ({fb.market_id})@{sol1['vwaps'][0]:.3f} + Buy Kalshi NO ({kb.market_id})@{sol1['vwaps'][1]:.3f}",
                                currency="USD",
                                clip_notional=clip,
                                gross_edge_bps=sol1["gross_edge_bps"],
                                fee_bps=sol1["fee_bps"],
                                net_edge_0ms=sol1["net_edge_bps_0ms"],
                                books=[fb, kb],
                                sides=["YES", "NO"],
                                exec_depth=sol1["executable_depth_notional"],
                                extra_meta={"fx_coupon_usd": round(sol1["total_coupon"], 6), "fx_days": round(fx_days, 2)},
                                record_to_store=record_to_store,
                            )
                            if sig1 is not None:
                                emitted.append(sig1)

                # Direction 2: Buy Kalshi YES + Buy ForecastEx NO
                if kb.yes_asks and fb.no_asks and (kb.yes_asks[0].price + fb.no_asks[0].price) <= 1.04:
                    for clip in CLIP_SIZES:
                        sol2 = solve_par_event_bundle(
                            [(kb.yes_asks, kalshi_taker_fee, None), (fb.no_asks, fx_fee_fn, fx_days)],
                            clip,
                        )
                        if sol2 is not None:
                            sig2 = self._emit_signal(
                                ts_ms=now_ms,
                                strategy_code="FX_KALSHI_CROSS",
                                symbol_or_event=kb.canonical_cross_key,
                                leg_summary=f"Buy Kalshi YES ({kb.market_id})@{sol2['vwaps'][0]:.3f} + Buy FX NO ({fb.market_id})@{sol2['vwaps'][1]:.3f}",
                                currency="USD",
                                clip_notional=clip,
                                gross_edge_bps=sol2["gross_edge_bps"],
                                fee_bps=sol2["fee_bps"],
                                net_edge_0ms=sol2["net_edge_bps_0ms"],
                                books=[kb, fb],
                                sides=["YES", "NO"],
                                exec_depth=sol2["executable_depth_notional"],
                                extra_meta={"fx_coupon_usd": round(sol2["total_coupon"], 6), "fx_days": round(fx_days, 2)},
                                record_to_store=record_to_store,
                            )
                            if sig2 is not None:
                                emitted.append(sig2)

        return emitted

    evaluate_all = evaluate_all_signals

    def _count_cross_matches(self) -> int:
        fx_keys = {b.canonical_cross_key for b in self.fx_books.values() if b.canonical_cross_key}
        return sum(1 for kb in self.kalshi_books.values() if kb.canonical_cross_key and kb.canonical_cross_key in fx_keys)

    async def run_once_probe(self) -> dict[str, Any]:
        """Discovers full ForecastEx, Kalshi, and STX catalogs, hydrates books, evaluates arbs, and flushes store."""
        self._hot_reload_env_if_present()
        if _aiohttp is not None:
            async with _aiohttp.ClientSession(headers={"User-Agent": USER_AGENT}) as session:
                await self._poll_forecastex_and_ibkr(session)
                await asyncio.gather(
                    self._poll_kalshi_catalog_and_books(session, max_hydrate=100),
                    self._poll_stx_rest_and_probe_ws(session, probe_ws_briefly=True),
                )
        else:
            await self._poll_forecastex_and_ibkr(None)
            await self._poll_kalshi_catalog_and_books(None, max_hydrate=60)
            await self._poll_stx_rest_and_probe_ws(None, probe_ws_briefly=False)

        sigs = self.evaluate_all_signals(record_to_store=True)
        self.flush_rollups()
        self.flush_venue_health()

        fx_hyd = sum(1 for b in self.fx_books.values() if b.hydrated)
        kal_hyd = sum(1 for b in self.kalshi_books.values() if b.hydrated)
        stx_hyd = sum(1 for b in self.stx_books.values() if b.hydrated)
        cross_cnt = self._count_cross_matches()
        best_0 = 0.0 if self._best_net_edge_bps_0ms < -9000.0 else round(self._best_net_edge_bps_0ms, 4)

        return {
            "forecastex_discovered": max(self._fx_total_discovered, len(self.fx_books)),
            "forecastex_contracts": len(self.fx_books),
            "forecastex_products": len(self._fx_discovered_products),
            "kalshi_discovered": max(self._kalshi_total_discovered, len(self.kalshi_books)),
            "kalshi_markets": len(self.kalshi_books),
            "kalshi_hydrated_books": kal_hyd,
            "stx_mode": self._venue_modes["STX_ON"],
            "stx_markets": len(self.stx_books) if self.stx_books else self._venue_modes["STX_ON"],
            "hydrated_books": fx_hyd + kal_hyd + stx_hyd,
            "cross_matches": cross_cnt,
            "fx_kalshi_matches": cross_cnt,
            "signals_recorded": len(sigs),
            "best_net_edge_bps_0ms": best_0,
        }

    async def _run_stx_phoenix_ws_loop(self, stop_event: asyncio.Event) -> None:
        if _websockets is None:
            return
        backoff = 2.0
        while not stop_event.is_set():
            ws_hdrs, _ = build_stx_get_headers("/socket/websocket", self.env_cfg)
            try:
                async with _websockets.connect(
                    STX_WS_URL,
                    additional_headers=ws_hdrs,
                    open_timeout=8.0,
                    close_timeout=2.0,
                    ping_interval=25.0,
                ) as ws:
                    self._venue_ws_connected["STX_ON"] = True
                    self._stx_joined_topics.clear()
                    backoff = 2.0
                    for base_ch in ("markets", "ticker", "trades"):
                        r_id = self._next_stx_ref()
                        await ws.send(_dumps_json(["1", r_id, base_ch, "phx_join", {}]))
                        self._stx_joined_topics.add(base_ch)

                    last_hb = time.monotonic()
                    while not stop_event.is_set():
                        # Subscribe to ALL discovered OPEN/IN_PLAY STX orderbook channels (`0` channel cap!)
                        unjoined = [t for t in sorted(self._stx_pending_topics) if t not in self._stx_joined_topics]
                        for idx in range(0, len(unjoined), 50):
                            for t in unjoined[idx : idx + 50]:
                                r_id = self._next_stx_ref()
                                await ws.send(_dumps_json(["1", r_id, t, "phx_join", {}]))
                                self._stx_joined_topics.add(t)
                                self._stx_pending_topics.discard(t)
                            if len(unjoined) > 50:
                                await asyncio.sleep(0.02)

                        if (time.monotonic() - last_hb) >= 30.0:
                            await ws.send(_dumps_json(["null", self._next_stx_ref(), "phoenix", "heartbeat", {}]))
                            last_hb = time.monotonic()

                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                            txt = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
                            self._apply_stx_ws_frame(txt)
                        except asyncio.TimeoutError:
                            continue
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._venue_ws_connected["STX_ON"] = False
                if self._venue_authenticated["STX_ON"]:
                    self._venue_errors["STX_ON"] = f"WS:{type(exc).__name__}"
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=min(30.0, backoff))
                except asyncio.TimeoutError:
                    pass
                backoff = min(30.0, backoff * 1.8)
        self._venue_ws_connected["STX_ON"] = False

    async def _deferred_recheck(self, stop_event: asyncio.Event) -> None:
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=0.050)
            return
        except asyncio.TimeoutError:
            self.evaluate_all_signals(record_to_store=True)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=0.100)
            return
        except asyncio.TimeoutError:
            self.evaluate_all_signals(record_to_store=True)

    async def run_forever(self, stop_event: asyncio.Event) -> None:
        """Continuous STX Phoenix WS + ForecastEx/IBKR + Kalshi polling, 30s .env.ontario hot-reload & rollups."""
        ws_task = asyncio.create_task(self._run_stx_phoenix_ws_loop(stop_event))
        last_env_reload = 0.0
        last_fx_poll = 0.0
        last_kalshi_poll = 0.0
        last_stx_rest = 0.0
        last_rollup_flush = time.monotonic()

        session_ctx = _aiohttp.ClientSession(headers={"User-Agent": USER_AGENT}) if _aiohttp is not None else None
        session = await session_ctx.__aenter__() if session_ctx is not None else None
        try:
            while not stop_event.is_set():
                now_m = time.monotonic()
                env_changed = False
                if last_env_reload == 0.0 or (now_m - last_env_reload) >= 30.0:
                    env_changed = self._hot_reload_env_if_present()
                    last_env_reload = now_m

                if env_changed or last_fx_poll == 0.0 or (now_m - last_fx_poll) >= 120.0:
                    await self._poll_forecastex_and_ibkr(session)
                    last_fx_poll = time.monotonic()

                if env_changed or last_stx_rest == 0.0 or (now_m - last_stx_rest) >= 90.0:
                    await self._poll_stx_rest_and_probe_ws(session, probe_ws_briefly=False)
                    last_stx_rest = time.monotonic()

                if last_kalshi_poll == 0.0 or (now_m - last_kalshi_poll) >= 25.0:
                    await self._poll_kalshi_catalog_and_books(session, max_hydrate=120)
                    last_kalshi_poll = time.monotonic()

                sigs = self.evaluate_all_signals(record_to_store=True)
                if any(s.net_edge_bps_0ms > 0.0 for s in sigs) and len(self._deferred_tasks) < 8:
                    t_def = asyncio.create_task(self._deferred_recheck(stop_event))
                    self._deferred_tasks.add(t_def)
                    t_def.add_done_callback(self._deferred_tasks.discard)

                self.flush_venue_health()
                if (time.monotonic() - last_rollup_flush) >= 60.0:
                    self.flush_rollups()
                    last_rollup_flush = time.monotonic()

                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=5.0)
                except asyncio.TimeoutError:
                    pass
        finally:
            self.flush_rollups()
            self.flush_venue_health()
            ws_task.cancel()
            for t in list(self._deferred_tasks):
                t.cancel()
            await asyncio.gather(ws_task, *self._deferred_tasks, return_exceptions=True)
            if session_ctx is not None:
                await session_ctx.__aexit__(None, None, None)

    def get_live_state_summary(self) -> dict[str, Any]:
        now_ms = int(time.time() * 1000)
        stx_hyd = sum(1 for b in self.stx_books.values() if b.hydrated)
        fx_hyd = sum(1 for b in self.fx_books.values() if b.hydrated)
        kal_hyd = sum(1 for b in self.kalshi_books.values() if b.hydrated)
        live_exec_raw = str(self.env_cfg.get("CROSS_VENUE_LIVE_EXECUTION_ENABLED") or os.environ.get("CROSS_VENUE_LIVE_EXECUTION_ENABLED") or "false").strip().lower()
        return {
            "engine": ENGINE_NAME,
            "ts_ms": now_ms,
            "read_only_mode": True,
            "live_execution_enabled": live_exec_raw in {"1", "true", "yes", "enabled"},
            "forecastex_contracts": len(self.fx_books),
            "forecastex_products": len(self._fx_discovered_products),
            "kalshi_markets": len(self.kalshi_books),
            "kalshi_hydrated_books": kal_hyd,
            "stx_markets": len(self.stx_books),
            "cross_matches": self._count_cross_matches(),
            "best_net_edge_bps_0ms": (
                0.0 if self._best_net_edge_bps_0ms < -9000.0 else round(self._best_net_edge_bps_0ms, 4)
            ),
            "venues": {
                "STX_ON": {
                    "ts_ms": now_ms,
                    "mode": self._venue_modes["STX_ON"],
                    "discovered_instruments": max(self._stx_total_discovered, len(self.stx_books)),
                    "hydrated_orderbooks": stx_hyd,
                    "ws_connected": self._venue_ws_connected["STX_ON"],
                    "authenticated": self._venue_authenticated["STX_ON"],
                    "frames_received": self._venue_frames["STX_ON"],
                    "signals_emitted": self._venue_signals["STX_ON"],
                    "last_error": self._venue_errors["STX_ON"],
                },
                "FORECASTEX": {
                    "ts_ms": now_ms,
                    "mode": self._venue_modes["FORECASTEX"],
                    "discovered_instruments": max(self._fx_total_discovered, len(self.fx_books)),
                    "hydrated_orderbooks": fx_hyd,
                    "ws_connected": self._venue_ws_connected["FORECASTEX"],
                    "authenticated": self._venue_authenticated["FORECASTEX"],
                    "frames_received": self._venue_frames["FORECASTEX"],
                    "signals_emitted": self._venue_signals["FORECASTEX"],
                    "last_error": self._venue_errors["FORECASTEX"],
                },
                "KALSHI": {
                    "ts_ms": now_ms,
                    "mode": self._venue_modes["KALSHI"],
                    "discovered_instruments": max(self._kalshi_total_discovered, len(self.kalshi_books)),
                    "hydrated_orderbooks": kal_hyd,
                    "ws_connected": self._venue_ws_connected["KALSHI"],
                    "authenticated": self._venue_authenticated["KALSHI"],
                    "frames_received": self._venue_frames["KALSHI"],
                    "signals_emitted": self._venue_signals["KALSHI"],
                    "last_error": self._venue_errors["KALSHI"],
                },
            },
        }


__all__ = [
    "CLIP_SIZES",
    "ENGINE_NAME",
    "EventMarketBook",
    "FORECASTEX_COUPON_APY",
    "FORECASTEX_FEE_PER_SIDE",
    "OntarioEventAndSportsEngine",
    "PriceLevel",
    "STX_COMMISSION_RATE",
    "STX_TAKER_FEE_FACTOR",
    "USER_AGENT",
    "_load_stx_ed25519_sign_fn",
    "build_stx_get_headers",
    "compute_kalshi_fee",
    "forecastex_coupon_credit",
    "kalshi_fee_per_contract",
    "kalshi_taker_fee",
    "solve_kalshi_box2_bundle",
    "solve_par_event_bundle",
    "verify_kalshi_bracket_threshold_box",
    "stx_parabolic_taker_fee",
    "solve_stx_equalized_bundle",
    "stx_net_win_payout",
    "walk_ask_levels",
]
