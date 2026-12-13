#!/usr/bin/env python3
"""
Option #2: Crypto One-Touch Barrier ("Hit / Dip") Jump-SVI Engine
=================================================================
Models Polymarket's Daily, Weekly, and Monthly One-Touch Barrier contracts:
  - "What price will Bitcoin/Ethereum/Solana/XRP hit on [Date] / [Week] / [Month]?"
  - Exact Oracle Rule: Resolves "Yes" IMMEDIATELY if ANY finalized Binance 1-minute
    Spot USDT candle (`High >= K` for upward rungs, `Low <= K` for downward rungs)
    touches the barrier within the active window.

Why Retail Misprices These Ladders:
  1. Retail confuses terminal expiry digital probability P(S_T >= K) with continuous
     first-passage probability P(max_{0<=t<=T} S_t >= K) ~= 2 * P(S_T >= K).
  2. Furthermore, because settlement triggers on 1-minute Binance candle WICKS
     (`High`/`Low`) under fat-tailed crypto jump-diffusion, empirical barrier touch
     rates exceed flat-vol Gaussian reflection unless skew + wick/jump scaling is applied.

Two Sub-Sleeves:
  - B1_CONVEX_TAIL_YES: Underpriced OTM `YES` touch rungs ($0.04 <= ask <= $0.35)
    with strong positive EV and asymmetry (+3x to +15x payoff), tracked both for
    `2x` 0%-fee Maker Scalp exit AND full $1.00 barrier touch settlement.
  - B2_BARRIER_NO_LOCK: Final-window (`1h <= TTE <= 12h`) `NO` ("will NOT touch")
    convergence when barrier remains untouched with strong vol-adjusted safety cushion.
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

_INV_SQRT2 = 0.7071067811865475


def _fast_norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x * _INV_SQRT2))


try:
    from src.polymarket_research.deribit_svi_surface import (
        GLOBAL_SVI_ENGINE,
        SVIParams,
        scale_svi_sticky_delta,
    )
except Exception:
    GLOBAL_SVI_ENGINE = None
    SVIParams = Any  # type: ignore
    scale_svi_sticky_delta = None  # type: ignore

logger = logging.getLogger("BarrierOneTouchEngine")

GAMMA_API_URL = "https://gamma-api.polymarket.com"
BINANCE_API_URL = "https://api.binance.com"
BINANCE_FAPI_URL = "https://fapi.binance.com"

HIT_SERIES = [
    ("BTC", "DAILY", "bitcoin-hit-price-daily"),
    ("BTC", "WEEKLY", "bitcoin-hit-price-weekly"),
    ("BTC", "MONTHLY", "bitcoin-hit-price-monthly"),
    ("ETH", "DAILY", "ethereum-hit-price-daily"),
    ("ETH", "WEEKLY", "ethereum-hit-price-weekly"),
    ("ETH", "MONTHLY", "ethereum-hit-price-monthly"),
    ("SOL", "DAILY", "solana-hit-price-daily"),
    ("SOL", "WEEKLY", "solana-hit-price-weekly"),
    ("SOL", "MONTHLY", "solana-hit-price-monthly"),
    ("XRP", "DAILY", "xrp-hit-price-daily"),
    ("XRP", "WEEKLY", "xrp-hit-price-weekly"),
    ("XRP", "MONTHLY", "xrp-hit-price-monthly"),
    ("BNB", "MONTHLY", "bnb-hit-price-monthly"),
    ("DOGE", "MONTHLY", "dogecoin-hit-price-monthly"),
    ("HYPE", "MONTHLY", "hyperliquid-hit-price-monthly"),
    ("LINK", "MONTHLY", "chainlink-hit-price-monthly"),
    ("ENA", "MONTHLY", "ethena-hit-price-monthly"),
    ("GOOGL", "MONTHLY", "googl-hit-price-monthly"),
    ("GOOGL", "WEEKLY", "google-hit-price-weekly"),
    ("PLTR", "MONTHLY", "pltr-hit-price-monthly"),
    ("PLTR", "WEEKLY", "palantir-hit-price-weekly"),
    ("NVDA", "MONTHLY", "nvidia-hit-price-monthly"),
    ("NVDA", "WEEKLY", "nvidia-hit-price-weekly"),
    ("WTI", "MONTHLY", "crude-oil-cl-hit"),
    ("WTI", "WEEKLY", "wti-crude-oil-hit-price-weekly"),
    ("XAU", "WEEKLY", "gold-hit-price-weekly"),
    ("XAU", "MONTHLY", "xauusd-hit-month"),
    ("XAG", "WEEKLY", "silver-hit-price-weekly"),
    ("XAG", "MONTHLY", "xagusd-hit-month"),
    ("SPX", "MONTHLY", "spx-hit-price-monthly"),
    ("NG", "WEEKLY", "natural-gas-hit-price-weekly"),
    ("GAS", "MONTHLY", "us-gas-price-hit-monthly"),
]

ASSET_BINANCE_SYMBOL = {
    "BTC": "BTCUSDT",
    "ETH": "ETHUSDT",
    "SOL": "SOLUSDT",
    "XRP": "XRPUSDT",
    "BNB": "BNBUSDT",
    "DOGE": "DOGEUSDT",
    "HYPE": "HYPEUSDT",
    "LINK": "LINKUSDT",
    "ENA": "ENAUSDT",
}

ASSET_BINANCE_FUTURES_ONLY = frozenset({"HYPE"})

ASSET_VOL_MULT_VS_BTC = {
    "BTC": 1.00,
    "ETH": 1.28,
    "SOL": 1.75,
    "XRP": 1.85,
    "BNB": 1.45,
    "DOGE": 2.10,
    "HYPE": 2.35,
    "LINK": 1.85,
    "ENA": 2.35,
}

# PCL-062: Fail-closed Non-Crypto TradFi & Metals B2 Touch-Barrier Oracle Specification.
# - Equities (`NVDA`, `SPY`, `GOOGL`, `PLTR`, `SPX`): consolidated 1m Yahoo Finance history + Pyth Hermes cross-check.
# - Metals (`XAU`, `XAG`): live spot REQUIRED from Pyth Hermes (`Metal.XAU/USD`, `Metal.XAG/USD`) — NEVER futures spot —
#   while Yahoo `GC=F`/`SI=F` 1m history is used strictly with a conservative futures-basis touch buffer (`2.0%`/`2.5%`).
# - All TradFi assets fail CLOSED if `(now - start_ts) > 5.25 days` (incomplete 1m candle history since creation).
ASSET_TRADFI_BARRIER_SPEC: Dict[str, Dict[str, Any]] = {
    "NVDA": {"yahoo": "NVDA", "pyth": "NVDA", "require_pyth_spot": False, "vol_floor": 0.50, "basis_buf": 0.003, "asset_class": "EQUITY"},
    "SPY": {"yahoo": "SPY", "pyth": "SPY", "require_pyth_spot": False, "vol_floor": 0.22, "basis_buf": 0.002, "asset_class": "EQUITY"},
    "GOOGL": {"yahoo": "GOOGL", "pyth": "GOOGL", "require_pyth_spot": False, "vol_floor": 0.35, "basis_buf": 0.003, "asset_class": "EQUITY"},
    "PLTR": {"yahoo": "PLTR", "pyth": "", "require_pyth_spot": False, "vol_floor": 0.65, "basis_buf": 0.003, "asset_class": "EQUITY"},
    "SPX": {"yahoo": "^GSPC", "pyth": "", "require_pyth_spot": False, "vol_floor": 0.22, "basis_buf": 0.002, "asset_class": "EQUITY"},
    "XAU": {"yahoo": "GC=F", "pyth": "XAU", "require_pyth_spot": True, "vol_floor": 0.24, "basis_buf": 0.020, "asset_class": "METAL"},
    "XAG": {"yahoo": "SI=F", "pyth": "XAG", "require_pyth_spot": True, "vol_floor": 0.42, "basis_buf": 0.025, "asset_class": "METAL"},
}


def _fetch_metals_live_spot_sync(ast_u: str, now: float, *, timeout: float = 3.0) -> Optional[float]:
    """
    Fetches verified real-time spot `XAU`/`XAG` (`XAUUSD`/`XAGUSD`) from unauthenticated public
    spot feeds (`Swissquote` FX BBO + `gold-api.com`, plus optional `Pyth Hermes` when available).
    Never uses COMEX futures prices (`GC=F`/`SI=F`) as spot. Fails closed if no live spot
    responds or if two live spot quotes diverge by `> 1.0%`.
    """
    ast_c = str(ast_u or "").strip().upper()
    if ast_c not in {"XAU", "XAG"}:
        return None
    quotes: List[float] = []
    # 1. Optional Pyth Hermes (kept first so unit tests or authenticated setups are honored)
    try:
        try:
            from src.polymarket_research.riskless_fast_feeds import fetch_pyth_hermes_latest_sync
        except ImportError:
            from polymarket_research.riskless_fast_feeds import fetch_pyth_hermes_latest_sync

        p_map = fetch_pyth_hermes_latest_sync([ast_c], timeout=min(2.0, float(timeout)))
        pq = p_map.get(ast_c) if isinstance(p_map, dict) else None
        if isinstance(pq, dict):
            p_px = float(pq.get("price") or 0.0)
            p_ts = float(pq.get("publish_time") or pq.get("rx_ts") or 0.0)
            if p_px > 0.0 and (p_ts <= 0.0 or (now - p_ts) <= 180.0):
                quotes.append(p_px)
    except Exception:
        pass

    # 2. Swissquote public spot BBO (`XAU/USD`, `XAG/USD`)
    try:
        sq_url = f"https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/{ast_c}/USD"
        req = urllib.request.Request(sq_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=min(2.5, float(timeout))) as resp:
            sq_data = json.loads(resp.read().decode("utf-8"))
        if isinstance(sq_data, list) and sq_data and isinstance(sq_data[0], dict):
            sp_rows = sq_data[0].get("spreadProfilePrices") or []
            mids = [
                0.5 * (float(r["bid"]) + float(r["ask"]))
                for r in sp_rows
                if isinstance(r, dict) and float(r.get("bid") or 0.0) > 0.0 and float(r.get("ask") or 0.0) > 0.0
            ]
            if mids:
                quotes.append(sum(mids) / len(mids))
    except Exception:
        pass

    # 3. gold-api.com real-time spot with ISO-8601 freshness verification
    try:
        ga_url = f"https://api.gold-api.com/price/{ast_c}"
        req = urllib.request.Request(ga_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=min(2.5, float(timeout))) as resp:
            ga_data = json.loads(resp.read().decode("utf-8"))
        if isinstance(ga_data, dict):
            ga_px = float(ga_data.get("price") or 0.0)
            upd_s = str(ga_data.get("updatedAt") or "").strip()
            fresh_ok = True
            if upd_s:
                try:
                    upd_ts = datetime.fromisoformat(upd_s.replace("Z", "+00:00")).timestamp()
                    fresh_ok = (now - upd_ts) <= 180.0
                except Exception:
                    fresh_ok = True
            if ga_px > 0.0 and fresh_ok:
                quotes.append(ga_px)
    except Exception:
        pass

    if not quotes:
        return None
    if len(quotes) >= 2:
        hi_q, lo_q = max(quotes), min(quotes)
        if lo_q <= 0.0 or (hi_q - lo_q) / lo_q > 0.010:
            return None
    quotes.sort()
    return float(quotes[len(quotes) // 2])


def fetch_tradfi_barrier_extremes_sync(
    asset: str,
    start_ts: float,
    now_ts: Optional[float] = None,
    *,
    timeout: float = 5.0,
) -> Optional[Dict[str, float]]:
    """
    Fail-closed since-creation High/Low + verified live spot + conservative annual vol
    for non-crypto `B2_BARRIER_NO_LOCK` assets (`NVDA`, `SPY`, `GOOGL`, `PLTR`, `SPX`, `XAU`, `XAG`).
    Uses Yahoo `1m` (`period1/period2`) up to 6.8d (full weekly coverage incl. Sunday Globex open)
    and `5m` (`range=1mo`, mathematically identical session High/Low) for 6.8d..29.0d monthly ladders.
    Returns `None` (fail closed!) if:
      - `asset` is unsupported or `(now - start_ts) > 29.0 days`,
      - Yahoo history returns fewer than 10 valid bars or starts `> start_ts + 96h` (truncated history),
      - `require_pyth_spot=True` (`XAU`/`XAG`) and live spot (`Swissquote`/`gold-api`/`Pyth`) is missing/stale/divergent,
      - equity Pyth Hermes spot (when reachable) diverges from Yahoo spot by `> 1.5%`.
    """
    import urllib.parse

    ast_u = str(asset or "").strip().upper()
    spec = ASSET_TRADFI_BARRIER_SPEC.get(ast_u)
    if not spec:
        return None
    now = float(time.time() if now_ts is None else now_ts)
    st_f = float(start_ts or 0.0)
    age_sec = now - st_f
    if st_f <= 0.0 or age_sec < -300.0 or age_sec > (29.0 * 86400.0):
        return None

    y_sym = str(spec["yahoo"])
    if age_sec <= (6.8 * 86400.0):
        p1 = int(max(now - 6.9 * 86400.0, st_f - 3600.0))
        p2 = int(now + 60.0)
        bar_min = 1
        qs = f"interval=1m&period1={p1}&period2={p2}&includePrePost=true"
    else:
        bar_min = 5
        qs = "interval=5m&range=1mo&includePrePost=true"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(y_sym)}?{qs}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=float(timeout)) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None

    res_list = ((payload.get("chart") or {}).get("result") or []) if isinstance(payload, dict) else []
    if not res_list or not isinstance(res_list[0], dict):
        return None
    r0 = res_list[0]
    ts_arr = r0.get("timestamp") or []
    quote_list = (r0.get("indicators") or {}).get("quote") or []
    if not ts_arr or not quote_list or not isinstance(quote_list[0], dict):
        return None
    q0 = quote_list[0]
    hs = q0.get("high") or []
    ls = q0.get("low") or []
    cs = q0.get("close") or []
    if len(ts_arr) < 10:
        return None

    # Weekly markets created Friday evening (~23:00 UTC) have first regular trading session Monday
    # 14:30 UTC (~63.5h later, or ~87.5h after a 3-day market holiday). Allow up to 96h gap from
    # creation to first bar while rejecting genuinely truncated histories.
    first_bar_ts = float(ts_arr[0] or 0.0)
    if first_bar_ts > st_f + (96.0 * 3600.0):
        return None

    win_hi = 0.0
    win_lo = float("inf")
    closes_valid: List[float] = []
    last_bar_ts = 0.0
    for i, t_raw in enumerate(ts_arr):
        if t_raw is None:
            continue
        bt = float(t_raw)
        if bt < st_f - (bar_min * 60.0) or bt > now + 60.0:
            continue
        hi_v = hs[i] if i < len(hs) else None
        lo_v = ls[i] if i < len(ls) else None
        cl_v = cs[i] if i < len(cs) else None
        if hi_v is not None and float(hi_v) > 0.0:
            win_hi = max(win_hi, float(hi_v))
        if lo_v is not None and float(lo_v) > 0.0:
            win_lo = min(win_lo, float(lo_v))
        if cl_v is not None and float(cl_v) > 0.0:
            closes_valid.append(float(cl_v))
            last_bar_ts = max(last_bar_ts, bt)

    if win_hi <= 0.0 or not math.isfinite(win_lo) or win_lo <= 0.0 or len(closes_valid) < 10:
        return None
    y_spot = closes_valid[-1]

    # Realized annualized vol (conservative floor + 1.25x cushion)
    log_rets: List[float] = []
    tail_c = closes_valid[-360:]
    for j in range(1, len(tail_c)):
        if tail_c[j] > 0.0 and tail_c[j - 1] > 0.0:
            lr = math.log(tail_c[j] / tail_c[j - 1])
            if abs(lr) < 0.15:
                log_rets.append(lr)
    realized_ann = 0.0
    if len(log_rets) >= 20:
        mean_r = sum(log_rets) / len(log_rets)
        var_r = sum((x - mean_r) ** 2 for x in log_rets) / max(1, len(log_rets) - 1)
        bars_per_year = (365.25 * 24.0 * 60.0 if spec["asset_class"] == "METAL" else 252.0 * 390.0) / float(bar_min)
        realized_ann = math.sqrt(max(0.0, var_r) * bars_per_year)
    iv_eff = max(float(spec["vol_floor"]), min(2.0, realized_ann * 1.25))

    if bool(spec.get("require_pyth_spot")):
        live_spot = _fetch_metals_live_spot_sync(ast_u, now, timeout=min(3.0, float(timeout)))
        if live_spot is None or live_spot <= 0.0:
            return None
        eff_spot = live_spot
    else:
        pyth_sym = str(spec.get("pyth") or "").strip().upper()
        pyth_spot: Optional[float] = None
        if pyth_sym:
            try:
                try:
                    from src.polymarket_research.riskless_fast_feeds import fetch_pyth_hermes_latest_sync
                except ImportError:
                    from polymarket_research.riskless_fast_feeds import fetch_pyth_hermes_latest_sync

                p_map = fetch_pyth_hermes_latest_sync([pyth_sym], timeout=min(2.0, float(timeout)))
                pq = p_map.get(pyth_sym) if isinstance(p_map, dict) else None
                if isinstance(pq, dict):
                    p_px = float(pq.get("price") or 0.0)
                    p_ts = float(pq.get("publish_time") or pq.get("rx_ts") or 0.0)
                    if p_px > 0.0 and (p_ts <= 0.0 or (now - p_ts) <= 180.0):
                        pyth_spot = p_px
            except Exception:
                pyth_spot = None
        if pyth_spot is not None and pyth_spot > 0.0:
            if abs(pyth_spot - y_spot) / max(y_spot, 1e-6) > 0.015:
                return None
            eff_spot = pyth_spot
        else:
            eff_spot = y_spot

    buf = float(spec["basis_buf"])
    # For metals (`GC=F`/`SI=F` futures history vs spot `XAU`/`XAG`), anchor the historical
    # high/low offset conservatively using the observed futures-to-spot basis PLUS explicit buffer.
    if spec["asset_class"] == "METAL" and y_spot > 0.0:
        basis_ratio = eff_spot / y_spot
        hi_adj = max(eff_spot, win_hi * basis_ratio) * (1.0 + buf)
        lo_adj = min(eff_spot, win_lo * basis_ratio) * (1.0 - buf)
    else:
        hi_adj = max(eff_spot, win_hi) * (1.0 + buf)
        lo_adj = min(eff_spot, win_lo) * (1.0 - buf)

    return {
        "high": round(hi_adj, 6),
        "low": round(lo_adj, 6),
        "spot": round(eff_spot, 6),
        "iv_annual": round(iv_eff, 4),
        "last_bar_ts": last_bar_ts,
        "bars": float(len(closes_valid)),
    }


@dataclass
class BarrierRungSpec:
    event_id: str
    series_slug: str
    horizon_group: str
    asset: str
    market_id: str
    condition_id: str
    question: str
    group_label: str
    strike: float
    direction: str  # "UP" ("reach") or "DOWN" ("dip to")
    start_ts: float
    end_ts: float
    yes_token: str
    no_token: str
    fee_rate: float = 0.07
    resolved_yes: Optional[int] = None
    fee_exponent: float = 1.0
    neg_risk: bool = False
    uma_resolution_status: str = ""
    neg_risk_augmented: bool = False
    is_other_outcome: bool = False
    is_placeholder_outcome: bool = False
    neg_risk_market_id: str = ""
    cancel_rule_tag: str = ""
    tz_tag: str = "UNSPECIFIED"
    oracle_feed: str = ""
    desc_rule_sig: str = ""
    description: str = ""
    event_title: str = ""
    volume_24hr: float = 0.0
    volume_total: float = 0.0
    volume_known: bool = False
    order_version: Optional[int] = None


_STRIKE_MULTS = {"k": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9, "t": 1e12, "tn": 1e12, "trillion": 1e12}
_STRIKE_TAIL_RE = r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)(?:\s*(million|billion|trillion|[kmbt]n?))?(?!,\d|\.\d|\d|[a-zA-Z%])"
_EXPLICIT_DOLLAR_STRIKE_RE = re.compile(rf"\$\s*{_STRIKE_TAIL_RE}", re.I)
_ANCHORED_BARRIER_STRIKE_RE = re.compile(rf"(?:↑|↓|\b(?:reach|hit|touch|dip(?:\s+to)?|drop(?:\s+to)?|above|below|over|under)\b)\s*\$?\s*{_STRIKE_TAIL_RE}", re.I)


def parse_strike_from_text(question: str, group_label: str = "") -> Optional[float]:
    for pat in (_EXPLICIT_DOLLAR_STRIKE_RE, _ANCHORED_BARRIER_STRIKE_RE):
        for txt in (question, group_label):
            m = pat.search(txt)
            if m:
                raw = m.group(1).replace(",", "")
                try:
                    val = float(raw)
                    if m.group(2):
                        val *= _STRIKE_MULTS[m.group(2).lower()]
                    if val > 0:
                        return val
                except ValueError:
                    continue
    return None


def parse_barrier_direction(question: str, group_label: str = "") -> Optional[str]:
    try:
        from src.polymarket_research.r3_pure_r0_models import b3_parse_barrier_direction
        return b3_parse_barrier_direction(question, group_label)
    except ImportError:
        return None


def parse_hit_event(ev: Dict[str, Any], asset: str, horizon_group: str, series_slug: str) -> List[BarrierRungSpec]:
    try:
        from src.polymarket_research.r3_pure_r0_models import b3_parse_hit_event_impl
        return b3_parse_hit_event_impl(ev, asset, horizon_group, series_slug, BarrierRungSpec)
    except ImportError:
        return []


# PCL-155 (Colab NB05): Direction-aware empirical 1-minute Binance candle wick-touch
# ratios P_emp(touch) / (2 * N(-z)) calibrated across 521,280 real finalized 1m candles
# (260,640 BTCUSDT + 260,640 ETHUSDT, 50% chronological Train / 50% Sealed Holdout;
# cut Sealed Holdout RMSE by -48.4%: 602.6 -> 310.8 bps).
EMPIRICAL_BINANCE_1M_WICK_Z_KNOTS: Tuple[float, ...] = (0.0, 0.6, 1.0, 1.5, 2.0, 2.5)
EMPIRICAL_BINANCE_1M_WICK_RATIO_UP: Tuple[float, ...] = (1.0, 0.7626, 0.7359, 0.9045, 1.3502, 2.7831)
EMPIRICAL_BINANCE_1M_WICK_RATIO_DOWN: Tuple[float, ...] = (1.0, 0.9026, 0.9683, 1.2234, 2.0949, 4.5535)
EMPIRICAL_BINANCE_1M_4PARAM_COEFFS: Tuple[float, float, float, float] = (
    1.38637,
    -1.09272,
    0.67546,
    -0.42831,
)


def empirical_binance_1m_wick_multiplier(
    z_dist: float,
    direction: str = "UP",
) -> float:
    """
    Returns the pure-Python direction-aware empirical 1-minute Binance candle wick multiplier
    `P_emp(touch) / (2 * N(-z))` via smooth log-linear interpolation across the 521,280-candle
    empirical knots (`EMPIRICAL_BINANCE_1M_WICK_Z_KNOTS`).
    Properties verified across `z in [0, 4]`:
      - Strictly `DOWN > UP` for all `z > 0` (liquidation crash wicks hit barriers more often).
      - `2 * N(-z) * empirical_binance_1m_wick_multiplier(z, direction)` is strictly monotonically
        decreasing in `z` (no-arbitrage strike monotonicity preserved everywhere).
    """
    z = float(z_dist)
    if not math.isfinite(z) or z <= 0.0:
        return 1.0
    dir_u = str(direction or "UP").strip().upper()
    ratios = EMPIRICAL_BINANCE_1M_WICK_RATIO_UP if dir_u == "UP" else EMPIRICAL_BINANCE_1M_WICK_RATIO_DOWN
    if z >= EMPIRICAL_BINANCE_1M_WICK_Z_KNOTS[-1]:
        return float(ratios[-1])
    for idx in range(len(EMPIRICAL_BINANCE_1M_WICK_Z_KNOTS) - 1):
        z0 = EMPIRICAL_BINANCE_1M_WICK_Z_KNOTS[idx]
        z1 = EMPIRICAL_BINANCE_1M_WICK_Z_KNOTS[idx + 1]
        if z0 <= z <= z1:
            w = (z - z0) / max(1e-12, z1 - z0)
            return float(math.exp((1.0 - w) * math.log(ratios[idx]) + w * math.log(ratios[idx + 1])))
    return float(ratios[-1])


def empirical_binance_1m_wick_touch_prob(
    spot: float,
    strike: float,
    tte_seconds: float,
    iv_annual: float,
    direction: str,
) -> float:
    """
    Direct direction-aware empirical 1-minute Binance wick first-passage touch probability:
    `2 * N(-z) * empirical_binance_1m_wick_multiplier(z, direction)`.
    """
    if spot <= 0.0 or strike <= 0.0:
        return 0.0
    dir_u = str(direction or "UP").strip().upper()
    if dir_u == "UP" and spot >= strike:
        return 1.0
    if dir_u == "DOWN" and spot <= strike:
        return 1.0
    if tte_seconds <= 1.0:
        return 0.0
    t_years = float(tte_seconds) / (365.25 * 86400.0)
    sig_eff = max(0.08, min(4.0, float(iv_annual)))
    v_sqrt_t = sig_eff * math.sqrt(t_years)
    if v_sqrt_t <= 1e-8:
        return 0.0
    z = abs(math.log(float(strike) / float(spot))) / v_sqrt_t
    p_gauss = 2.0 * _fast_norm_cdf(-z)
    p_emp = p_gauss * empirical_binance_1m_wick_multiplier(z, dir_u)
    return max(0.0001, min(0.9999, p_emp))


def first_passage_touch_prob(
    spot: float,
    strike: float,
    tte_seconds: float,
    iv_annual: float,
    direction: str,
    wick_vol_multiplier: float = 1.12,
    jump_tail_blend: float = 0.08,
    forward_drift_annual: float = 0.0,
    realized_vol_ratio: float = 1.0,
    use_empirical_1m_wick_curve: bool = False,
) -> float:
    """
    Computes continuous first-passage barrier touch probability under risk-neutral
    log-diffusion with SVI wing implied vol `iv_annual`, plus:
      1. `wick_vol_multiplier`: accounts for 1-minute Binance High/Low candle wicks
         exceeding continuous mid-price diffusion (calibrated on Train split).
      2. `jump_tail_blend` scaled by `realized_vol_ratio` (`ChatGPT #7` dynamic regime-switching
         jump intensity): fat-tailed jump-diffusion mixture (1.65x vol stress regime).
      3. `forward_drift_annual` (`Gemini #14`): Deribit futures/forward carry drift `r_impl`.
      4. `use_empirical_1m_wick_curve` (`PCL-155` / Colab NB05): when True (crypto Binance 1m
         barriers), applies the direction-aware (`UP` vs `DOWN`) empirical 1-minute Binance wick
         calibration (full weight on `<= 48h` short-TTE barriers, smoothly `sqrt(48h/tte)`-blended
         into jump-diffusion for longer maturities).
    """
    if spot <= 0.0 or strike <= 0.0:
        return 0.0
    if direction == "UP" and spot >= strike:
        return 1.0
    if direction == "DOWN" and spot <= strike:
        return 1.0
    if tte_seconds <= 1.0:
        return 0.0

    t_years = tte_seconds / (365.25 * 86400.0)
    b = abs(math.log(strike / spot))
    r_drift = max(-0.30, min(0.40, float(forward_drift_annual or 0.0)))

    def _single_regime_touch(sig: float) -> float:
        sig_eff = max(0.08, min(4.0, sig))
        v_sqrt_t = sig_eff * math.sqrt(t_years)
        if v_sqrt_t <= 1e-8:
            return 0.0
        # Log-price drift mu = (r_drift - 0.5 * sig^2) toward UP (+b), or (-r_drift + 0.5 * sig^2) toward DOWN (-b)
        mu = (r_drift - 0.5 * (sig_eff ** 2)) if direction == "UP" else (-r_drift + 0.5 * (sig_eff ** 2))
        d1 = (-b + mu * t_years) / v_sqrt_t
        d2 = (-b - mu * t_years) / v_sqrt_t
        exponent = max(-60.0, min(60.0, (2.0 * mu * b) / (sig_eff ** 2)))
        p = _fast_norm_cdf(d1) + math.exp(exponent) * _fast_norm_cdf(d2)
        return max(0.0001, min(0.9999, p))

    sig_base = iv_annual * wick_vol_multiplier
    p_normal = _single_regime_touch(sig_base)
    p_jump = _single_regime_touch(sig_base * 1.65)
    rv_mult = max(0.5, min(3.5, float(realized_vol_ratio or 1.0))) ** 1.5
    eff_jump_blend = min(0.35, max(0.02, float(jump_tail_blend) * rv_mult)) if abs(realized_vol_ratio - 1.0) > 1e-6 else float(jump_tail_blend)
    p_total = (1.0 - eff_jump_blend) * p_normal + eff_jump_blend * p_jump
    if use_empirical_1m_wick_curve:
        p_emp = empirical_binance_1m_wick_touch_prob(spot, strike, tte_seconds, iv_annual, direction)
        w_emp = 1.0 if float(tte_seconds) <= (48.0 * 3600.0) else math.sqrt((48.0 * 3600.0) / float(tte_seconds))
        p_total = w_emp * p_emp + (1.0 - w_emp) * p_total
    return max(0.0001, min(0.9999, p_total))


def evaluate_barrier_no_net_ev(
    p_touch: float,
    ask_no: float,
    fee_rate: float = 0.07,
    min_net_ev_per_share: float = 0.035,
    max_loss_to_gain_ratio: float = 9.0,
) -> Dict[str, Any]:
    """
    Payoff-asymmetry gate for high-probability `B2_BARRIER_NO_LOCK` (`ChatGPT #7`):
    Verifies net-of-fee expected dollar value AND caps downside-loss / net-gain asymmetry.
    """
    p_no = max(0.0001, min(0.9999, 1.0 - float(p_touch)))
    px = max(0.01, min(0.99, float(ask_no)))
    h_no = min(0.50, max(0.0, float(fee_rate) * (1.0 - px))) if float(fee_rate) > 0.0 else 0.0
    eff_cost = px / (1.0 - h_no) if h_no > 0.0 else px
    net_gain_if_win = max(1e-6, 1.0 - eff_cost)
    ev_net = p_no - eff_cost
    loss_gain_ratio = eff_cost / net_gain_if_win
    eligible = bool(ev_net >= min_net_ev_per_share and loss_gain_ratio <= max_loss_to_gain_ratio)
    return {
        "eligible": eligible,
        "p_no": round(p_no, 5),
        "eff_cost_no": round(eff_cost, 5),
        "ev_net_per_share": round(ev_net, 5),
        "loss_to_gain_ratio": round(loss_gain_ratio, 3),
    }


def get_wing_implied_vol(
    asset: str,
    spot: float,
    strike: float,
    tte_seconds: float,
    dvol_annual_override: Optional[float] = None,
) -> Tuple[float, str]:
    """
    Returns (iv_annual, source) at strike `K`, incorporating Deribit SVI wing smile
    when live, or parametric crypto volatility skew around `dvol_annual_override` in backtests.
    """
    asset_u = asset.upper()
    t_years = max(1e-5, tte_seconds / (365.25 * 86400.0))
    k = math.log(strike / spot) if (spot > 0 and strike > 0) else 0.0

    if dvol_annual_override is None and GLOBAL_SVI_ENGINE is not None:
        svi = GLOBAL_SVI_ENGINE.get_svi_params(
            asset_u, allow_sync_if_empty=True, target_tte_sec=tte_seconds
        )
        if svi is not None:
            # Path-integrated ATM-to-barrier implied vol (`H-03`: avoids pure wing vol overpricing first-passage)
            iv_atm = float(svi.implied_vol(0.0, t_override=t_years))
            iv_bar = float(svi.implied_vol(k, t_override=t_years))
            return 0.5 * (iv_atm + iv_bar), "DERIBIT_SVI_WING"
        if asset_u in ("SOL", "XRP", "BNB", "DOGE", "HYPE", "LINK", "ENA"):
            btc_svi = GLOBAL_SVI_ENGINE.get_svi_params(
                "BTC", allow_sync_if_empty=True, target_tte_sec=tte_seconds
            )
            if btc_svi is not None:
                mult = ASSET_VOL_MULT_VS_BTC.get(asset_u, 1.75)
                if scale_svi_sticky_delta is not None:
                    alt_svi = scale_svi_sticky_delta(btc_svi, mult, spot if spot > 0 else 100.0)
                    iv_atm = float(alt_svi.implied_vol(0.0, t_override=t_years))
                    iv_bar = float(alt_svi.implied_vol(k, t_override=t_years))
                    return 0.5 * (iv_atm + iv_bar), "BTC_SVI_STICKY_DELTA"
                return float(btc_svi.implied_vol(k / mult, t_override=t_years) * mult), "BTC_SVI_SCALED"

    base_iv = dvol_annual_override if dvol_annual_override is not None else (0.42 * ASSET_VOL_MULT_VS_BTC.get(asset_u, 1.0))
    # Empirical crypto volatility smile: OTM wings carry higher implied vol (convexity + downside skew)
    wing_convexity = 1.0 + 1.35 * min(0.25, abs(k)) + (-0.20 * k if k < 0 else 0.08 * k)
    return max(0.15, min(3.0, base_iv * wing_convexity)), "DVOL_SMILE_PARAMETRIC"


def _is_barrier_row_blocked(q: Dict[str, Any]) -> bool:
    return (
        str(q.get("market_id") or "").strip() in {"6707502", "6707503"}
        or str(q.get("umaResolutionStatus") or q.get("uma_resolution_status") or "").strip().lower() == "disputed"
        or q.get("closed") is True
        or any(q.get(k) is False for k in ("active", "enableOrderBook", "enable_order_book", "acceptingOrders", "accepting_orders"))
        or any(bool(q.get(k)) for k in ("neg_risk_augmented", "is_other_outcome", "is_placeholder_outcome"))
    )


def _finite_pos_ts(val: Any) -> Optional[float]:
    if val in (None, ""):
        return None
    try:
        f = float(val)
        return f if (math.isfinite(f) and f > 0.0) else None
    except (TypeError, ValueError):
        return None


_KNOWN_BARRIER_CANCEL_TAGS = frozenset({
    "50_50",
    "NEGRISK_NO",
    "NEGRISK_YES",
    "CANCEL_RESOLVES_NO",
    "CANCEL_RESOLVES_YES",
    "CANCEL_RESOLVES_NEITHER",
    "ATOMIC_COHORT",
})


def _b3_row_tz_tag(q: Dict[str, Any]) -> str:
    raw = str(q.get("tz_tag") or "").strip().upper()
    if raw:
        return raw
    txts = [str(q.get(k) or "").strip() for k in ("question", "group_label", "event_title", "description")]
    if any(txts):
        try:
            from src.polymarket_research.r3_pure_r0_models import b3_extract_tz_tag
            return b3_extract_tz_tag(*txts).upper()
        except ImportError:
            return "CONFLICTING_TZ_UNAVAILABLE"
    return ""


def detect_barrier_monotonicity_boxes(
    quote_rows: List[Dict[str, Any]],
    fee_rate: float = 0.07,
    max_box_cost_net: float = 0.995,
    *,
    require_identity: bool = False,
) -> List[Dict[str, Any]]:
    """
    Detects deterministic same-event One-Touch Barrier Monotonicity Boxes (`B3_BARRIER_MONO_BOX`):
      - Upward barriers (`direction == "UP"`, `K_low < K_high`):
          `YES(↑K_low) + NO(↑K_high)` pays >= $1.00 everywhere ($2.00 when `max S_t in [K_low, K_high)`).
      - Downward barriers (`direction == "DOWN"`, `K_low < K_high`):
          `YES(↓K_high) + NO(↓K_low)` pays >= $1.00 everywhere ($2.00 when `min S_t in (K_low, K_high]`).
    """
    arbs: List[Dict[str, Any]] = []
    try:
        from src.polymarket_research.r3_pure_r0_models import b3_rows_rule_compatible as _b3_rrc
    except ImportError:
        _b3_rrc = None
    _hc = lambda px, fr, fe: min(0.50, (fr * ((px * (1.0 - px)) ** fe)) / px) if fr > 0.0 else 0.0
    for direction in ("UP", "DOWN"):
        sub = sorted(
            [
                q
                for q in quote_rows
                if str(q.get("direction") or "").upper() == direction
                and float(q.get("strike") or 0.0) > 0.0
                and not _is_barrier_row_blocked(q)
            ],
            key=lambda x: float(x["strike"]),
        )
        for i in range(len(sub)):
            for j in range(i + 1, len(sub)):
                q_lo, q_hi = sub[i], sub[j]
                k_lo, k_hi = float(q_lo["strike"]), float(q_hi["strike"])
                if k_hi <= k_lo * 1.0005:
                    continue
                if direction == "UP":
                    leg_yes_q, leg_no_q = q_lo, q_hi
                    lbl = f"YES(↑{k_lo:g})+NO(↑{k_hi:g})"
                else:
                    leg_yes_q, leg_no_q = q_hi, q_lo
                    lbl = f"YES(↓{k_hi:g})+NO(↓{k_lo:g})"
                ay = leg_yes_q.get("ask_yes") if leg_yes_q.get("ask_yes") is not None else leg_yes_q.get("best_ask_yes")
                an = leg_no_q.get("ask_no") if leg_no_q.get("ask_no") is not None else leg_no_q.get("best_ask_no")
                if ay is None or an is None:
                    continue
                py, pn = float(ay), float(an)
                if not (0.01 <= py <= 0.99 and 0.01 <= pn <= 0.99):
                    continue
                fr_y = float(leg_yes_q.get("fee_rate", fee_rate))
                fr_n = float(leg_no_q.get("fee_rate", fee_rate))
                fe_y = float(leg_yes_q.get("fee_exponent", 1.0))
                fe_n = float(leg_no_q.get("fee_exponent", 1.0))
                hy, hn = _hc(py, fr_y, fe_y), _hc(pn, fr_n, fe_n)
                net_cost = (py / (1.0 - hy)) + (pn / (1.0 - hn))
                if not (0.900 <= net_cost <= max_box_cost_net):
                    continue
                s_yes = _finite_pos_ts(leg_yes_q.get("start_ts"))
                s_no = _finite_pos_ts(leg_no_q.get("start_ts"))
                if s_yes is None or s_no is None or s_yes > s_no + 1e-6:
                    continue
                e_yes_raw = leg_yes_q.get("end_ts")
                e_no_raw = leg_no_q.get("end_ts")
                if (e_yes_raw is None) != (e_no_raw is None):
                    continue
                if e_yes_raw is not None:
                    e_yes = _finite_pos_ts(e_yes_raw)
                    e_no = _finite_pos_ts(e_no_raw)
                    if e_yes is None or e_no is None or e_yes < e_no - 1e-6:
                        continue
                nr_yes = bool(leg_yes_q.get("neg_risk", False))
                nr_no = bool(leg_no_q.get("neg_risk", False))
                raw_tag_yes = str(leg_yes_q.get("cancel_rule_tag") or "").strip().upper()
                raw_tag_no = str(leg_no_q.get("cancel_rule_tag") or "").strip().upper()
                if (raw_tag_yes and raw_tag_yes not in _KNOWN_BARRIER_CANCEL_TAGS) or (raw_tag_no and raw_tag_no not in _KNOWN_BARRIER_CANCEL_TAGS):
                    continue
                c_yes = raw_tag_yes or ("NEGRISK_NO" if nr_yes else "50_50")
                c_no = raw_tag_no or ("NEGRISK_NO" if nr_no else "50_50")
                if nr_yes != nr_no or c_yes != c_no or c_yes in {"CANCEL_RESOLVES_NEITHER", "VOID_REFUND", "DIVERGENT"} or (not nr_yes and c_yes not in {"50_50", "ATOMIC_COHORT"}):
                    continue
                _gs = lambda qd, k: str(qd.get(k) or "").strip()
                ev_yes, ev_no = _gs(leg_yes_q, "event_id"), _gs(leg_no_q, "event_id")
                asset_yes, asset_no = _gs(leg_yes_q, "asset").upper(), _gs(leg_no_q, "asset").upper()
                if ev_yes != ev_no or asset_yes != asset_no or _gs(leg_yes_q, "series_slug").lower() != _gs(leg_no_q, "series_slug").lower():
                    continue
                nrm_yes, nrm_no = _gs(leg_yes_q, "neg_risk_market_id"), _gs(leg_no_q, "neg_risk_market_id")
                if nrm_yes != nrm_no or (nr_yes and not nrm_yes and c_yes != "ATOMIC_COHORT"):
                    continue
                tz_yes, tz_no = _b3_row_tz_tag(leg_yes_q), _b3_row_tz_tag(leg_no_q)
                if tz_yes.startswith("CONFLICTING_TZ") or tz_no.startswith("CONFLICTING_TZ") or ((tz_yes or tz_no) and tz_yes != tz_no):
                    continue
                if require_identity and (not ev_yes or not asset_yes or not raw_tag_yes or not raw_tag_no):
                    continue
                if _b3_rrc is None or not _b3_rrc(leg_yes_q, leg_no_q, require_identity):
                    continue
                arbs.append({
                    "direction": direction,
                    "label": lbl,
                    "low_strike": k_lo,
                    "high_strike": k_hi,
                    "leg_yes_market_id": str(leg_yes_q["market_id"]),
                    "leg_yes_condition_id": str(leg_yes_q.get("condition_id") or ""),
                    "yes_token": str(leg_yes_q["yes_token"]),
                    "yes_opp_token": str(leg_yes_q.get("no_token") or ""),
                    "leg_yes_fee_rate": fr_y,
                    "leg_yes_fee_exponent": fe_y,
                    "leg_no_market_id": str(leg_no_q["market_id"]),
                    "leg_no_condition_id": str(leg_no_q.get("condition_id") or ""),
                    "no_token": str(leg_no_q["no_token"]),
                    "no_opp_token": str(leg_no_q.get("yes_token") or ""),
                    "leg_no_fee_rate": fr_n,
                    "leg_no_fee_exponent": fe_n,
                    "box_cost_gross": round(py + pn, 5),
                    "box_cost_net": round(net_cost, 5),
                    "guaranteed_edge": round(1.0 - net_cost, 5),
                })
    arbs.sort(key=lambda x: x["box_cost_net"])
    return arbs


def _fetch_finalized_klines(
    sym: str,
    st_ms: int,
    en_ms: int,
    interval: str,
    timeout: float,
) -> List[List[Any]]:
    url = f"{BINANCE_FAPI_URL}/fapi/v1" if sym == "HYPEUSDT" else f"{BINANCE_API_URL}/api/v3"
    url += f"/klines?symbol={sym}&interval={interval}&startTime={st_ms}&endTime={en_ms}&limit=1000"
    req = urllib.request.Request(url, headers={"User-Agent": "DominusBarrierEngine/1.0"})
    rows = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8"))
    if not isinstance(rows, list):
        return []
    # Strictly retain finalized candles whose closeTime (r[6]) <= en_ms (exact Polymarket 1m oracle rule)
    return [r for r in rows if len(r) >= 7 and int(r[6]) <= en_ms]


def fetch_binance_window_extremes_sync(
    asset: str,
    start_ts: float,
    end_ts: float,
    interval: str = "1m",
    timeout: float = 6.0,
) -> Optional[Tuple[float, float, float]]:
    """
    Returns (max_high, min_low, latest_close) over `[start_ts, end_ts]` from finalized Binance
    Spot USDT klines (`closeTime <= end_ts`).
    For windows > 950 minutes (e.g. Weekly/Monthly barriers), stitches finalized `1h` extremes
    across `[start_ts, end_ts]` with finalized `1m` candles over the latest 2 hours so `limit=1000`
    never truncates multi-day history AND recent wicks are checked at exact 1-minute resolution.
    """
    sym = ASSET_BINANCE_SYMBOL.get(asset.upper())
    if not sym or end_ts <= start_ts:
        return None
    st_ms = int(start_ts * 1000)
    en_ms = int(end_ts * 1000)
    span_sec = end_ts - start_ts
    try:
        combined: List[List[Any]] = []
        if span_sec > 57000.0 and interval in ("1m", "5m"):
            # Exact finalized 1m candles cover any mid-hour start before the first whole 1h kline (`H-04`)
            head_en_ms = min(en_ms, ((st_ms // 3_600_000) + 1) * 3_600_000 + 60_000)
            if head_en_ms > st_ms:
                combined.extend(_fetch_finalized_klines(sym, st_ms, head_en_ms, "1m", timeout))
            # Coarse finalized 1h candles cover up to 41.6 days without truncation
            combined.extend(_fetch_finalized_klines(sym, st_ms, en_ms, "1h", timeout))
            # Exact finalized 1m candles cover the latest 2 hours (including any partial current hour)
            tail_st_ms = max(st_ms, en_ms - 7200 * 1000)
            combined.extend(_fetch_finalized_klines(sym, tail_st_ms, en_ms, "1m", timeout))
        else:
            combined.extend(_fetch_finalized_klines(sym, st_ms, en_ms, interval, timeout))

        if not combined:
            return None
        max_h = max(float(r[2]) for r in combined)
        min_l = min(float(r[3]) for r in combined)
        latest_row = max(combined, key=lambda r: int(r[6]))
        last_c = float(latest_row[4])
        return max_h, min_l, last_c
    except Exception:
        return None
