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
) -> float:
    """
    Computes continuous first-passage barrier touch probability under risk-neutral
    log-diffusion with SVI wing implied vol `iv_annual`, plus:
      1. `wick_vol_multiplier`: accounts for 1-minute Binance High/Low candle wicks
         exceeding continuous mid-price diffusion (calibrated on Train split).
      2. `jump_tail_blend` scaled by `realized_vol_ratio` (`ChatGPT #7` dynamic regime-switching
         jump intensity): fat-tailed jump-diffusion mixture (1.65x vol stress regime).
      3. `forward_drift_annual` (`Gemini #14`): Deribit futures/forward carry drift `r_impl`.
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
