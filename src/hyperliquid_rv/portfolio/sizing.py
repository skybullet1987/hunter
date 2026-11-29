"""Capital allocation, position sizing, margin-buffer, and anti-martingale engine (F-10)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import math
from typing import Any, Mapping, Optional, Sequence

from src.hyperliquid_rv.exchange.specs import (
    DEFAULT_PERP_MAKER_BPS,
    DEFAULT_PERP_TAKER_BPS,
    DEFAULT_SPOT_MAKER_BPS,
    DEFAULT_SPOT_TAKER_BPS,
    MIN_NOTIONAL_USD,
    AssetSpec,
    ExchangeSpecsRegistry,
    quantize_price,
    quantize_size,
)


@dataclass(frozen=True, slots=True)
class AllocationPlan:
    """Exact 8-field portfolio allocation contract (PROJECT.md § Interface Contracts #3).

    Must not raise when allowed=False on invalid/non-positive equity or rejected inputs.
    """

    equity_usd: float
    pair_id: str
    leg_notionals_usd: tuple[float, ...]
    leverage: float
    max_loss_usd: float
    correlation_penalty: float
    allowed: bool
    reject_reason: str


@dataclass(frozen=True, slots=True)
class SizingConfig:
    """Validated sizing hyperparameters for $250-$5,000 small-account RV allocation."""

    kelly_fraction: float = 0.25
    max_kelly_fraction_cap: float = 0.50
    target_vol_annual: float = 0.15
    min_leg_notional_usd: float = MIN_NOTIONAL_USD
    max_pair_gross_pct: float = 1.0
    max_leverage: float = 3.0
    drawdown_throttle_start: float = 0.05
    drawdown_halt_pct: float = 0.25
    backstop_buffer_mult: float = 3.0
    perp_maker_fee_bps: float = DEFAULT_PERP_MAKER_BPS
    perp_taker_fee_bps: float = DEFAULT_PERP_TAKER_BPS
    alo_slippage_bps: float = 0.0
    ioc_slippage_bps: float = 0.0
    expected_funding_hours: float = 24.0
    stop_z: float = 3.5
    default_expected_return_bps: float = 28.0
    default_spread_vol_bps: float = 45.0


def _parse_finite_float(val: Any) -> Optional[float]:
    if isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _is_finite_pos(val: Any) -> bool:
    f = _parse_finite_float(val)
    return f is not None and f > 0.0


def _default_balanced_weights(n_legs: int) -> tuple[float, ...]:
    if n_legs <= 0:
        return ()
    if n_legs == 1:
        return (1.0,)
    if n_legs % 2 == 0:
        w = 1.0 / float(n_legs)
        return tuple(-w if i % 2 == 0 else w for i in range(n_legs))
    n_long = n_legs // 2
    n_short = n_legs - n_long
    w_long = 0.5 / float(n_long)
    w_short = -0.5 / float(n_short)
    return tuple(w_long if i < n_long else w_short for i in range(n_legs))


def _normalize_weights(weights: Sequence[float]) -> tuple[float, ...]:
    vals: list[float] = []
    for w in weights:
        fw = _parse_finite_float(w)
        if fw is None:
            return ()
        vals.append(fw)
    if not vals:
        return ()
    l1 = math.fsum(abs(w) for w in vals)
    if l1 <= 0.0:
        return ()
    return tuple(w / l1 for w in vals)


def fractional_kelly_leverage(
    expected_edge_bps: float,
    vol_bps: float,
    kelly_fraction: float = 0.25,
    max_leverage: float = 5.0,
    drawdown_frac: float = 0.0,
    drawdown_halt_pct: float = 0.25,
    horizon_var_mult: float = 100.0,
) -> float:
    """Compute Fractional Kelly leverage with holding-period variance scaling and drawdown throttling.

    horizon_var_mult=100.0 converts 1-bar spread volatility (e.g. 40 bps/hr) to multi-bar
    holding-period + tail variance (10x sigma = 4.0% trade-cycle std), matching prudent RV sizing.
    Returns 0.0 for zero/negative expected edge or non-positive/non-finite volatility.
    """
    try:
        edge = float(expected_edge_bps)
        vol = float(vol_bps)
        k_frac = float(kelly_fraction)
        max_lev = float(max_leverage)
        dd = float(drawdown_frac)
        dd_halt = float(drawdown_halt_pct)
        var_mult = float(horizon_var_mult)
    except (TypeError, ValueError):
        return 0.0

    if (
        not math.isfinite(edge)
        or not math.isfinite(vol)
        or not math.isfinite(k_frac)
        or not math.isfinite(max_lev)
        or not math.isfinite(var_mult)
        or edge <= 0.0
        or vol <= 0.0
        or k_frac <= 0.0
        or max_lev <= 0.0
        or var_mult <= 0.0
    ):
        return 0.0

    mu = edge / 10_000.0
    sigma = vol / 10_000.0
    raw_kelly = mu / (var_mult * sigma * sigma)

    dd_safe = max(0.0, dd) if math.isfinite(dd) else 0.0
    halt_safe = max(1e-6, dd_halt) if math.isfinite(dd_halt) and dd_halt > 0.0 else 0.25
    dd_throttle = max(0.10, 1.0 - min(0.90, dd_safe / halt_safe))
    kappa = min(0.50, k_frac) * dd_throttle
    lev = kappa * raw_kelly
    return max(0.0, min(max_lev, lev))


def vol_target_notional(
    equity_usd: float,
    target_vol_annual: float,
    asset_vol_annual: float,
    max_leverage: float = 3.0,
) -> float:
    """Compute volatility-targeted gross notional capped by max_leverage."""
    try:
        eq = float(equity_usd)
        tgt = float(target_vol_annual)
        av = float(asset_vol_annual)
        max_lev = float(max_leverage)
    except (TypeError, ValueError):
        return 0.0

    if (
        not math.isfinite(eq)
        or not math.isfinite(tgt)
        or not math.isfinite(av)
        or not math.isfinite(max_lev)
        or eq <= 0.0
        or tgt <= 0.0
        or av <= 0.0
        or max_lev <= 0.0
    ):
        return 0.0

    lev = min(max_lev, tgt / max(1e-6, av))
    return max(0.0, eq * lev)


def risk_parity_weights(vols: Mapping[str, float]) -> dict[str, float]:
    """Compute normalized inverse-volatility risk parity weights summing to 1.0."""
    if not vols:
        return {}
    inv_vols: dict[str, float] = {}
    for coin, v in vols.items():
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fv) and fv > 0.0:
            inv_vols[str(coin)] = 1.0 / max(1e-9, fv)
    total = math.fsum(inv_vols.values())
    if total <= 0.0:
        return {}
    return {coin: val / total for coin, val in inv_vols.items()}


def correlation_adjusted_scale(avg_cross_corr: float, n_open_pairs: int = 1) -> float:
    """Return monotonic [0, 1] allocation scale factor decreasing in cross-pair correlation."""
    try:
        corr = float(avg_cross_corr)
    except (TypeError, ValueError):
        corr = 1.0
    if not math.isfinite(corr):
        corr = 1.0
    rho = max(0.0, min(1.0, abs(corr)))
    n_eff = max(1, int(n_open_pairs))
    return 1.0 / math.sqrt(1.0 + float(n_eff) * (rho * rho))


def correlation_penalty_score(avg_cross_corr: float) -> float:
    """Monotonically non-decreasing penalty in [0.0, 1.0] as correlation rises."""
    try:
        corr = float(avg_cross_corr)
    except (TypeError, ValueError):
        corr = 1.0
    if not math.isfinite(corr):
        corr = 1.0
    rho = max(0.0, min(1.0, abs(corr)))
    return rho * rho


def _derive_trade_stats_bps(trades: Sequence[Any]) -> tuple[Optional[float], Optional[float], Optional[float]]:
    """Derive causal mean net return (bps), std (bps), and avg MAE (bps) from BacktestTradeRecord sequence."""
    rets_bps: list[float] = []
    maes_bps: list[float] = []
    for tr in trades:
        ntl = _parse_finite_float(getattr(tr, "notional_usd", 0.0) or 0.0)
        if ntl is None or ntl <= 0.0:
            continue
        net_pnl = _parse_finite_float(getattr(tr, "net_pnl_usd", 0.0) or 0.0)
        mae = _parse_finite_float(getattr(tr, "max_adverse_excursion_usd", 0.0) or 0.0)
        if net_pnl is not None:
            rets_bps.append((net_pnl / ntl) * 10_000.0)
        if mae is not None and mae >= 0.0:
            maes_bps.append((mae / ntl) * 10_000.0)
    if not rets_bps:
        return None, None, None
    n = len(rets_bps)
    mean_bps = math.fsum(rets_bps) / float(n)
    if n >= 2:
        var = math.fsum((r - mean_bps) ** 2 for r in rets_bps) / float(n - 1)
        std_bps = math.sqrt(max(1e-9, var))
    else:
        std_bps = max(20.0, abs(mean_bps))
    avg_mae_bps = (math.fsum(maes_bps) / float(len(maes_bps))) if maes_bps else None
    return mean_bps, std_bps, avg_mae_bps


def _resolve_spec_safe(
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, AssetSpec]],
    coin: str,
) -> Optional[AssetSpec]:
    if specs is None:
        return None
    if isinstance(specs, ExchangeSpecsRegistry):
        try:
            return specs.get_spec(coin)
        except KeyError:
            return None
    if isinstance(specs, Mapping):
        return specs.get(coin)
    return None


def _reject_plan(
    equity_usd: float,
    pair_id: str,
    reason: str,
    corr_penalty: float = 0.0,
    leg_notionals_usd: tuple[float, ...] = (),
    leverage: float = 0.0,
    max_loss_usd: float = 0.0,
) -> AllocationPlan:
    eq_f = _parse_finite_float(equity_usd)
    safe_eq = eq_f if (eq_f is not None and eq_f > 0.0) else (eq_f if eq_f is not None else 0.0)
    lev_f = _parse_finite_float(leverage)
    ml_f = _parse_finite_float(max_loss_usd)
    cp_f = _parse_finite_float(corr_penalty)
    return AllocationPlan(
        equity_usd=safe_eq,
        pair_id=str(pair_id),
        leg_notionals_usd=tuple(leg_notionals_usd),
        leverage=lev_f if lev_f is not None else 0.0,
        max_loss_usd=ml_f if ml_f is not None else 0.0,
        correlation_penalty=cp_f if cp_f is not None else 0.0,
        allowed=False,
        reject_reason=str(reason),
    )


def _quantize_leg_notionals(
    raw_notionals: Sequence[float],
    leg_tuple: tuple[str, ...],
    leg_specs: list[Optional[AssetSpec]],
    parsed_ref_prices: Optional[dict[str, float]],
) -> tuple[float, ...]:
    if parsed_ref_prices is None:
        return tuple(raw_notionals)
    quantized: list[float] = []
    for coin, ntl_i, spec in zip(leg_tuple, raw_notionals, leg_specs):
        px_f = parsed_ref_prices.get(coin)
        if px_f is not None and spec is not None:
            raw_sz = round(abs(ntl_i) / px_f, max(8, int(spec.sz_decimals) + 4))
            q_sz_str = quantize_size(raw_sz, spec.sz_decimals)
            q_ntl = float(q_sz_str) * px_f
            quantized.append(q_ntl if ntl_i >= 0.0 else -q_ntl)
        else:
            quantized.append(ntl_i)
    return tuple(quantized)


def _apply_margin_buffer_cap(
    target_gross: float,
    eq: float,
    leg_tuple: tuple[str, ...],
    norm_w: tuple[float, ...],
    leg_specs: list[Optional[AssetSpec]],
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, AssetSpec]],
    eff_max_lev: float,
    cfg: SizingConfig,
    margin_mode: str = "cross",
) -> float:
    weighted_mmf = 0.0
    weighted_imf = 0.0
    n_legs = max(1, len(leg_tuple))
    eff_target = target_gross
    for coin, w_i, spec in zip(leg_tuple, norm_w, leg_specs):
        abs_w = abs(w_i)
        if abs_w <= 0.0:
            continue
        est_ntl = eff_target * abs_w
        if isinstance(specs, ExchangeSpecsRegistry) and spec is not None:
            tbl = specs.margin_table_for(coin)
            mmf_i = tbl.mmf_for_notional(est_ntl)
            imf_i = 1.0 / float(max(1, tbl.max_leverage_for_notional(est_ntl)))
        elif spec is not None:
            imf_i = 1.0 / float(max(1, spec.max_leverage))
            mmf_i = 0.5 * imf_i
        else:
            imf_i = 1.0 / float(max(1.0, eff_max_lev))
            mmf_i = 0.5 * imf_i
        weighted_mmf += abs_w * mmf_i
        weighted_imf += abs_w * imf_i
        if margin_mode == "isolated":
            leg_coeff = max(imf_i, cfg.backstop_buffer_mult * mmf_i)
            if leg_coeff > 0.0:
                leg_eq_share = eq / float(n_legs)
                max_leg_safe = (leg_eq_share * 0.95) / leg_coeff
                eff_target = min(eff_target, max_leg_safe / abs_w)
    margin_coeff = max(weighted_imf, cfg.backstop_buffer_mult * weighted_mmf)
    if margin_coeff > 0.0:
        max_safe_gross = (eq * 0.95) / margin_coeff
        return min(eff_target, max_safe_gross)
    return eff_target


def _balance_quantized_neutral_skew(
    leg_notionals: tuple[float, ...],
    leg_tuple: tuple[str, ...],
    leg_specs: list[Optional[AssetSpec]],
    parsed_ref_prices: Optional[dict[str, float]],
    min_leg: float,
) -> Optional[tuple[float, ...]]:
    gross = math.fsum(abs(x) for x in leg_notionals)
    if gross <= 0.0:
        return None
    net_sum = math.fsum(leg_notionals)
    if abs(net_sum) / gross <= 0.10:
        return leg_notionals
    if parsed_ref_prices is None:
        return None

    dom_positive = net_sum > 0.0
    dom_abs = math.fsum(abs(x) for x in leg_notionals if (x >= 0.0) == dom_positive)
    other_abs = gross - dom_abs
    if dom_abs <= 0.0 or other_abs <= 0.0:
        return None

    for target_dom_total in (other_abs, other_abs * (1.09 / 0.91)):
        scale_dom = min(1.0, target_dom_total / dom_abs)
        candidate: list[float] = []
        for coin, ntl_i, spec in zip(leg_tuple, leg_notionals, leg_specs):
            if (ntl_i >= 0.0) == dom_positive:
                scaled = abs(ntl_i) * scale_dom
                px_f = parsed_ref_prices.get(coin)
                if px_f is not None and spec is not None:
                    raw_sz = round(scaled / px_f, max(8, int(spec.sz_decimals) + 4))
                    q_sz = quantize_size(raw_sz, spec.sz_decimals)
                    q_ntl = float(q_sz) * px_f
                else:
                    q_ntl = scaled
                candidate.append(q_ntl if ntl_i >= 0.0 else -q_ntl)
            else:
                candidate.append(ntl_i)
        c_gross = math.fsum(abs(x) for x in candidate)
        if c_gross <= 0.0:
            continue
        c_skew = abs(math.fsum(candidate)) / c_gross
        if c_skew <= 0.10 and all(abs(x) >= min_leg - 1e-9 for x in candidate):
            return tuple(candidate)
    return None


def build_allocation_plan(
    equity_usd: float,
    pair_id: str,
    legs: Sequence[str],
    weights: Optional[Sequence[float]] = None,
    expected_return_bps: Optional[float] = None,
    spread_vol_bps: Optional[float] = None,
    *,
    expected_edge_bps: Optional[float] = None,
    trades: Optional[Sequence[Any]] = None,
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, AssetSpec]] = None,
    per_leg_notional_usd: Optional[float] = None,
    max_pair_gross_pct: Optional[float] = None,
    min_leg_notional_usd: float = MIN_NOTIONAL_USD,
    max_leverage: float = 3.0,
    kelly_fraction: float = 0.25,
    avg_cross_corr: float = 0.0,
    existing_pair_correlation: Optional[float] = None,
    correlation: Optional[float] = None,
    prior_trade_pnl_usd: float = 0.0,
    peak_equity_usd: Optional[float] = None,
    prior_leverage: Optional[float] = None,
    confidence: float = 1.0,
    funding_bleed_bps_hr: float = 0.0,
    expected_hold_hours: float = 12.0,
    is_net_return: Optional[bool] = None,
    margin_mode: str = "cross",
    order_type: str = "Alo",
    is_taker: bool = False,
    slippage_bps: Optional[float] = None,
    ref_prices: Optional[Mapping[str, float]] = None,
    config: Optional[SizingConfig] = None,
) -> AllocationPlan:
    """Build a margin-safe, anti-martingale, $10/leg-compliant AllocationPlan.

    Distinguishes gross pair L1 notional RT fee (core perp 3.0 bps Alo / 9.0 bps Ioc;
    spot 8.0 bps Alo / 14.0 bps Ioc; HIP-3 scaled by AssetSpec.deployer_fee_scale) from
    per-leg RT fee when evaluating expected return.

    When ref_prices is provided, all active legs must be present in ref_prices.
    Pass prior_leverage across sequential multi-step updates on coarse szDecimals=0
    accounts (e.g. XRP/XTEN) to guarantee strict plateau-free anti-martingale monotonicity.
    """
    cfg = config or SizingConfig()
    raw_corr = (
        existing_pair_correlation
        if existing_pair_correlation is not None
        else (correlation if correlation is not None else avg_cross_corr)
    )
    corr_val = _parse_finite_float(raw_corr)
    if corr_val is None:
        return _reject_plan(0.0, pair_id, "INVALID_CORRELATION", corr_penalty=1.0)
    corr_pen = correlation_penalty_score(corr_val)
    corr_scale = correlation_adjusted_scale(corr_val)

    eq = _parse_finite_float(equity_usd)
    if eq is None:
        return _reject_plan(0.0, pair_id, "INVALID_EQUITY", corr_penalty=corr_pen)
    if eq <= 0.0:
        return _reject_plan(eq, pair_id, "NON_POSITIVE_OR_NONFINITE_EQUITY", corr_penalty=corr_pen)

    leg_tuple = tuple(str(x) for x in legs)
    n_legs = len(leg_tuple)
    if n_legs == 0:
        return _reject_plan(eq, pair_id, "NO_LEGS_SPECIFIED", corr_penalty=corr_pen)

    if weights is None:
        norm_w = _default_balanced_weights(n_legs)
    else:
        if len(weights) != n_legs:
            return _reject_plan(eq, pair_id, "WEIGHT_LENGTH_MISMATCH", corr_penalty=corr_pen)
        norm_w = _normalize_weights(weights)
        if not norm_w:
            return _reject_plan(eq, pair_id, "INVALID_WEIGHTS", corr_penalty=corr_pen)

    min_leg = _parse_finite_float(min_leg_notional_usd)
    if min_leg is None or min_leg < 0.0:
        return _reject_plan(eq, pair_id, "INVALID_MIN_LEG_NOTIONAL", corr_penalty=corr_pen)

    # Validate reference prices if supplied (fail closed on missing, non-finite, or <= 0 leg prices)
    parsed_ref_prices: Optional[dict[str, float]] = None
    if ref_prices is not None:
        parsed_ref_prices = {}
        for coin in leg_tuple:
            if coin not in ref_prices:
                return _reject_plan(eq, pair_id, f"MISSING_REFERENCE_PRICE:{coin}", corr_penalty=corr_pen)
            px_val = _parse_finite_float(ref_prices[coin])
            if px_val is None or px_val <= 0.0:
                return _reject_plan(eq, pair_id, f"INVALID_REFERENCE_PRICE:{coin}", corr_penalty=corr_pen)
            parsed_ref_prices[coin] = px_val

    # Validate ExchangeSpecs eligibility (isDelisted, onlyIsolated) & strict margin_mode allowlist
    leg_specs: list[Optional[AssetSpec]] = []
    norm_mode = str(margin_mode or "cross").strip().lower()
    if norm_mode not in ("cross", "isolated"):
        return _reject_plan(eq, pair_id, f"INVALID_MARGIN_MODE:{margin_mode}", corr_penalty=corr_pen)
    for coin in leg_tuple:
        spec = _resolve_spec_safe(specs, coin)
        leg_specs.append(spec)
        if spec is not None:
            if spec.is_delisted:
                return _reject_plan(eq, pair_id, f"ASSET_DELISTED:{coin}", corr_penalty=corr_pen)
            if spec.only_isolated and norm_mode != "isolated":
                return _reject_plan(eq, pair_id, f"ONLY_ISOLATED_CROSS_FORBIDDEN:{coin}", corr_penalty=corr_pen)

    # Validate remaining numeric inputs fail-closed
    fund_bleed_val = _parse_finite_float(funding_bleed_bps_hr)
    hold_hours_val = _parse_finite_float(expected_hold_hours)
    if fund_bleed_val is None or hold_hours_val is None or hold_hours_val < 0.0:
        return _reject_plan(eq, pair_id, "INVALID_FUNDING_OR_HOLD_HOURS", corr_penalty=corr_pen)

    prior_pnl_val = _parse_finite_float(prior_trade_pnl_usd)
    if prior_pnl_val is None:
        return _reject_plan(eq, pair_id, "INVALID_PRIOR_TRADE_PNL", corr_penalty=corr_pen)

    peak_eq_val: Optional[float] = None
    if peak_equity_usd is not None:
        peak_eq_val = _parse_finite_float(peak_equity_usd)
        if peak_eq_val is None or peak_eq_val <= 0.0:
            return _reject_plan(eq, pair_id, "INVALID_PEAK_EQUITY", corr_penalty=corr_pen)

    prior_lev_val: Optional[float] = None
    if prior_leverage is not None:
        prior_lev_val = _parse_finite_float(prior_leverage)
        if prior_lev_val is None or prior_lev_val < 0.0:
            return _reject_plan(eq, pair_id, "INVALID_PRIOR_LEVERAGE", corr_penalty=corr_pen)

    conf_val = _parse_finite_float(confidence)
    if conf_val is None or conf_val <= 0.0:
        return _reject_plan(eq, pair_id, "NON_POSITIVE_CONFIDENCE", corr_penalty=corr_pen)
    conf = min(1.0, conf_val)

    eff_max_lev_in = _parse_finite_float(max_leverage)
    if eff_max_lev_in is None or eff_max_lev_in <= 0.0:
        return _reject_plan(eq, pair_id, "NON_POSITIVE_MAX_LEVERAGE", corr_penalty=corr_pen)

    kelly_frac_val = _parse_finite_float(kelly_fraction)
    if kelly_frac_val is None or kelly_frac_val <= 0.0:
        return _reject_plan(eq, pair_id, "INVALID_KELLY_FRACTION", corr_penalty=corr_pen)

    cap_pct_val: Optional[float] = None
    if max_pair_gross_pct is not None:
        cap_pct_val = _parse_finite_float(max_pair_gross_pct)
        if cap_pct_val is None or cap_pct_val <= 0.0:
            return _reject_plan(eq, pair_id, "INVALID_MAX_PAIR_GROSS_PCT", corr_penalty=corr_pen)

    req_per_leg_val: Optional[float] = None
    if per_leg_notional_usd is not None:
        req_per_leg_val = _parse_finite_float(per_leg_notional_usd)
        if req_per_leg_val is None:
            return _reject_plan(eq, pair_id, "INVALID_PER_LEG_NOTIONAL", corr_penalty=corr_pen)
        if req_per_leg_val < min_leg:
            return _reject_plan(
                eq,
                pair_id,
                f"BELOW_MIN_LEG_NOTIONAL: requested {req_per_leg_val:.2f} < {min_leg:.2f}",
                corr_penalty=corr_pen,
            )

    # Resolve expected return & spread volatility (trades fallback -> defaults)
    trade_mean_bps: Optional[float] = None
    trade_std_bps: Optional[float] = None
    trade_mae_bps: Optional[float] = None
    if trades:
        trade_mean_bps, trade_std_bps, trade_mae_bps = _derive_trade_stats_bps(trades)

    raw_edge = expected_return_bps if expected_return_bps is not None else expected_edge_bps
    if raw_edge is None:
        if trade_mean_bps is not None:
            raw_edge = trade_mean_bps
            net_mode = True if is_net_return is None else bool(is_net_return)
        else:
            raw_edge = cfg.default_expected_return_bps
            net_mode = False if is_net_return is None else bool(is_net_return)
    else:
        net_mode = False if is_net_return is None else bool(is_net_return)

    raw_vol = spread_vol_bps if spread_vol_bps is not None else (
        trade_std_bps if trade_std_bps is not None else cfg.default_spread_vol_bps
    )

    edge_val = _parse_finite_float(raw_edge)
    vol_val = _parse_finite_float(raw_vol)
    if edge_val is None or vol_val is None:
        return _reject_plan(eq, pair_id, "INVALID_EDGE_OR_VOL", corr_penalty=corr_pen)
    if vol_val <= 0.0:
        return _reject_plan(eq, pair_id, "NON_POSITIVE_OR_NONFINITE_VOL", corr_penalty=corr_pen)

    # Tier 0 fee on gross pair L1 notional: Alo maker vs Ioc taker, accounting for Spot & HIP-3 deployer_fee_scale
    norm_order = str(order_type or "Alo").strip().lower()
    taker_mode = bool(is_taker) or norm_order in {"ioc", "taker", "market"}
    fee_sched = getattr(specs, "fee_schedule", None)
    use_custom_cfg_fees = (
        config is not None
        and (
            abs(cfg.perp_maker_fee_bps - DEFAULT_PERP_MAKER_BPS) > 1e-12
            or abs(cfg.perp_taker_fee_bps - DEFAULT_PERP_TAKER_BPS) > 1e-12
        )
    )
    total_abs_w = math.fsum(abs(w) for w in norm_w)
    weighted_per_side_fee = 0.0
    for coin_i, w_i, spec in zip(leg_tuple, norm_w, leg_specs):
        abs_w = abs(w_i)
        if spec is not None:
            is_spot_leg = spec.market_type == "spot"
            raw_dfs = getattr(spec, "deployer_fee_scale", 1.0)
            d_scale = _parse_finite_float(1.0 if raw_dfs is None else raw_dfs)
            if d_scale is None or d_scale < 0.0:
                return _reject_plan(eq, pair_id, f"INVALID_DEPLOYER_FEE_SCALE:{coin_i}", corr_penalty=corr_pen)
            if fee_sched is not None and not use_custom_cfg_fees:
                leg_fee_bps = (
                    fee_sched.effective_rate(
                        is_spot=is_spot_leg,
                        is_maker=(not taker_mode),
                        deployer_fee_scale=d_scale,
                    )
                    * 10_000.0
                )
            else:
                base_bps = (
                    (DEFAULT_SPOT_TAKER_BPS if taker_mode else DEFAULT_SPOT_MAKER_BPS)
                    if is_spot_leg
                    else (cfg.perp_taker_fee_bps if taker_mode else cfg.perp_maker_fee_bps)
                )
                leg_fee_bps = base_bps * d_scale
        else:
            leg_fee_bps = cfg.perp_taker_fee_bps if taker_mode else cfg.perp_maker_fee_bps
        weighted_per_side_fee += abs_w * leg_fee_bps
    per_side_fee_bps = (
        weighted_per_side_fee / total_abs_w
        if total_abs_w > 0.0
        else (cfg.perp_taker_fee_bps if taker_mode else cfg.perp_maker_fee_bps)
    )
    if net_mode:
        net_edge_bps = edge_val
    else:
        gross_pair_rt_fee_bps = per_side_fee_bps * 2.0
        if slippage_bps is not None:
            slip_f = _parse_finite_float(slippage_bps)
            if slip_f is None or slip_f < 0.0:
                return _reject_plan(eq, pair_id, "INVALID_SLIPPAGE_BPS", corr_penalty=corr_pen)
            slip_drag = slip_f
        else:
            slip_drag = cfg.ioc_slippage_bps if taker_mode else cfg.alo_slippage_bps
        funding_drag = max(0.0, fund_bleed_val) * hold_hours_val
        net_edge_bps = edge_val - gross_pair_rt_fee_bps - slip_drag - funding_drag

    if edge_val <= 0.0 or net_edge_bps <= 0.0:
        return _reject_plan(eq, pair_id, "NON_POSITIVE_EXPECTED_EDGE", corr_penalty=corr_pen)

    # Anti-martingale drawdown & post-loss throttle
    peak_eq = max(eq, peak_eq_val) if peak_eq_val is not None else eq
    drawdown_frac = max(0.0, (peak_eq - eq) / peak_eq) if peak_eq > 0.0 else 0.0
    if drawdown_frac >= cfg.drawdown_halt_pct:
        return _reject_plan(eq, pair_id, "MAX_DRAWDOWN_HALT_EXCEEDED", corr_penalty=corr_pen)

    eff_max_lev = eff_max_lev_in
    asset_lev_caps = [float(s.max_leverage) for s in leg_specs if s is not None and s.max_leverage > 0]
    if asset_lev_caps:
        eff_max_lev = min(eff_max_lev, min(asset_lev_caps))

    kelly_lev = fractional_kelly_leverage(
        expected_edge_bps=net_edge_bps,
        vol_bps=vol_val,
        kelly_fraction=kelly_frac_val,
        max_leverage=eff_max_lev,
        drawdown_frac=drawdown_frac,
        drawdown_halt_pct=cfg.drawdown_halt_pct,
    )
    if kelly_lev <= 0.0:
        return _reject_plan(eq, pair_id, "ZERO_KELLY_ALLOCATION", corr_penalty=corr_pen)

    # Vol-targeting ceiling (hourly spread vol annualized ~ sqrt(8760))
    spread_vol_ann = (vol_val / 10_000.0) * math.sqrt(8760.0)
    vt_notional = vol_target_notional(
        equity_usd=eq,
        target_vol_annual=max(cfg.target_vol_annual, 0.35),
        asset_vol_annual=max(0.05, spread_vol_ann),
        max_leverage=eff_max_lev,
    )
    vt_lev = vt_notional / eq if eq > 0.0 else 0.0

    # Conviction & correlation adjustment
    target_lev = min(kelly_lev, max(0.05, vt_lev), eff_max_lev) * conf * corr_scale

    # Strict anti-martingale: smooth monotonic drawdown / post-loss envelope (never jumps upward at deeper DD)
    prior_loss = prior_pnl_val < 0.0
    if prior_loss or drawdown_frac > 0.0:
        post_loss_scale = min(0.85, max(0.25, 1.0 - 2.0 * drawdown_frac))
        target_lev *= post_loss_scale
        if prior_lev_val is not None and prior_lev_val > 0.0:
            target_lev = min(target_lev, prior_lev_val)

    target_gross = eq * target_lev

    if cap_pct_val is not None:
        target_gross = min(target_gross, eq * cap_pct_val)

    if req_per_leg_val is not None:
        target_gross = min(target_gross, req_per_leg_val * float(n_legs))

    # Margin & 2/3 MM backstop buffer cap: keep equity >= max(IM_req, backstop_buffer_mult * MM_req)
    target_gross = _apply_margin_buffer_cap(
        target_gross, eq, leg_tuple, norm_w, leg_specs, specs, eff_max_lev, cfg, margin_mode=norm_mode
    )

    # Apply weights and optional szDecimals lot quantization
    raw_notionals = [target_gross * w_i for w_i in norm_w]
    leg_notionals = _quantize_leg_notionals(raw_notionals, leg_tuple, leg_specs, parsed_ref_prices)
    actual_gross = math.fsum(abs(x) for x in leg_notionals)
    actual_lev = actual_gross / eq if eq > 0.0 else 0.0

    # Guard post-quantization directional imbalance on approximately neutral inputs
    is_input_neutral = abs(math.fsum(norm_w)) <= 0.05 * math.fsum(abs(w) for w in norm_w)
    if parsed_ref_prices is not None and is_input_neutral and actual_gross > 0.0:
        net_skew = abs(math.fsum(leg_notionals)) / actual_gross
        if net_skew > 0.10:
            balanced = _balance_quantized_neutral_skew(
                leg_notionals, leg_tuple, leg_specs, parsed_ref_prices, min_leg
            )
            if balanced is None:
                return _reject_plan(
                    eq,
                    pair_id,
                    f"POST_QUANTIZATION_DIRECTIONAL_IMBALANCE: skew={net_skew:.3f}",
                    corr_penalty=corr_pen,
                )
            leg_notionals = balanced
            actual_gross = math.fsum(abs(x) for x in leg_notionals)
            actual_lev = actual_gross / eq if eq > 0.0 else 0.0

    # Post-quantization anti-martingale check: prevent rounding truncation from raising actual_lev on drawdown/loss
    lev_cap: Optional[float] = None
    if prior_loss or drawdown_frac > 0.0:
        if prior_lev_val is not None and prior_lev_val > 0.0:
            lev_cap = prior_lev_val
        elif peak_eq_val is not None and eq < peak_eq_val and parsed_ref_prices is not None:
            kelly_peak = fractional_kelly_leverage(
                expected_edge_bps=net_edge_bps,
                vol_bps=vol_val,
                kelly_fraction=kelly_frac_val,
                max_leverage=eff_max_lev,
                drawdown_frac=0.0,
                drawdown_halt_pct=cfg.drawdown_halt_pct,
            )
            peak_vt_lev = (
                vol_target_notional(
                    equity_usd=peak_eq_val,
                    target_vol_annual=max(cfg.target_vol_annual, 0.35),
                    asset_vol_annual=max(0.05, spread_vol_ann),
                    max_leverage=eff_max_lev,
                )
                / peak_eq_val
            )
            peak_target_lev = min(kelly_peak, max(0.05, peak_vt_lev), eff_max_lev) * conf * corr_scale
            peak_gross = peak_eq_val * peak_target_lev
            if cap_pct_val is not None:
                peak_gross = min(peak_gross, peak_eq_val * cap_pct_val)
            if req_per_leg_val is not None:
                peak_gross = min(peak_gross, req_per_leg_val * float(n_legs))
            peak_gross = _apply_margin_buffer_cap(
                peak_gross, peak_eq_val, leg_tuple, norm_w, leg_specs, specs, eff_max_lev, cfg, margin_mode=norm_mode
            )
            peak_q = _quantize_leg_notionals(
                [peak_gross * w_i for w_i in norm_w], leg_tuple, leg_specs, parsed_ref_prices
            )
            peak_q_gross_raw = math.fsum(abs(x) for x in peak_q)
            if parsed_ref_prices is not None and is_input_neutral and peak_q_gross_raw > 0.0:
                if abs(math.fsum(peak_q)) / peak_q_gross_raw > 0.10:
                    bal_peak = _balance_quantized_neutral_skew(
                        peak_q, leg_tuple, leg_specs, parsed_ref_prices, min_leg
                    )
                    if bal_peak is not None:
                        peak_q = bal_peak
            peak_q_gross = math.fsum(abs(x) for x in peak_q)
            if peak_q_gross > 0.0:
                lev_cap = peak_q_gross / peak_eq_val

    if lev_cap is not None and actual_lev > lev_cap + 1e-9:
        capped_ok = False
        max_allowed_gross = lev_cap * eq
        for factor in (0.999, 0.98, 0.95, 0.90, 0.80, 0.70, 0.50):
            scaled_gross = max_allowed_gross * factor
            cand = _quantize_leg_notionals(
                [scaled_gross * w_i for w_i in norm_w], leg_tuple, leg_specs, parsed_ref_prices
            )
            if parsed_ref_prices is not None and is_input_neutral and math.fsum(abs(x) for x in cand) > 0.0:
                if abs(math.fsum(cand)) / math.fsum(abs(x) for x in cand) > 0.10:
                    bal = _balance_quantized_neutral_skew(
                        cand, leg_tuple, leg_specs, parsed_ref_prices, min_leg
                    )
                    if bal is None:
                        continue
                    cand = bal
            cand_gross = math.fsum(abs(x) for x in cand)
            cand_lev = cand_gross / eq if eq > 0.0 else 0.0
            if cand_lev <= lev_cap + 1e-9 and all(abs(x) >= min_leg - 1e-9 for x in cand):
                leg_notionals = cand
                actual_gross = cand_gross
                actual_lev = cand_lev
                capped_ok = True
                break
        if not capped_ok:
            return _reject_plan(
                eq,
                pair_id,
                f"ANTI_MARTINGALE_QUANTIZATION_ESCALATION: actual_lev={actual_lev:.6f} > cap={lev_cap:.6f}",
                corr_penalty=corr_pen,
            )

    # Enforce $10.00 min notional per leg using 5-sig-fig quantized price parity (never escalate leverage!)
    min_obs_list: list[float] = [abs(x) for x in leg_notionals]
    if parsed_ref_prices is not None:
        for idx_m, (coin, ntl_i, spec) in enumerate(zip(leg_tuple, leg_notionals, leg_specs)):
            px_f = parsed_ref_prices.get(coin)
            if px_f is not None and spec is not None:
                raw_sz = round(abs(ntl_i) / px_f, max(8, int(spec.sz_decimals) + 4))
                q_sz_str = quantize_size(raw_sz, spec.sz_decimals)
                q_px_str = quantize_price(px_f, spec.sz_decimals, is_spot=(spec.market_type == "spot"))
                q_ex_ntl = float(Decimal(q_px_str) * Decimal(q_sz_str))
                min_obs_list[idx_m] = min(min_obs_list[idx_m], q_ex_ntl)
    if any(x < min_leg - 1e-9 for x in min_obs_list):
        min_obs = min(min_obs_list) if min_obs_list else 0.0
        max_loss_est = max(0.01 * actual_gross, actual_gross * (cfg.stop_z * vol_val / 10_000.0))
        return _reject_plan(
            eq,
            pair_id,
            f"BELOW_MIN_LEG_NOTIONAL: min_leg={min_obs:.2f} < {min_leg:.2f}",
            corr_penalty=corr_pen,
            leg_notionals_usd=leg_notionals,
            leverage=actual_lev,
            max_loss_usd=max_loss_est,
        )

    stop_loss_frac = max(0.01, (cfg.stop_z * vol_val) / 10_000.0)
    if trade_mae_bps is not None:
        stop_loss_frac = max(stop_loss_frac, (2.0 * trade_mae_bps) / 10_000.0)
    max_loss_usd = min(eq, max(0.01 * actual_gross, actual_gross * stop_loss_frac))

    return AllocationPlan(
        equity_usd=eq,
        pair_id=str(pair_id),
        leg_notionals_usd=leg_notionals,
        leverage=actual_lev,
        max_loss_usd=max_loss_usd,
        correlation_penalty=corr_pen,
        allowed=True,
        reject_reason="",
    )


# Cross-tier E2E aliases (Tier 1 uses build_allocation_plan; Tier 2/3/4 use compute_allocation_plan / compute_allocation / size_position)
compute_allocation_plan = build_allocation_plan
compute_allocation = build_allocation_plan
size_position = build_allocation_plan


__all__ = [
    "AllocationPlan",
    "SizingConfig",
    "build_allocation_plan",
    "compute_allocation",
    "compute_allocation_plan",
    "correlation_adjusted_scale",
    "correlation_penalty_score",
    "fractional_kelly_leverage",
    "risk_parity_weights",
    "size_position",
    "vol_target_notional",
]
