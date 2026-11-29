"""Live signal evaluator and TradeThesis contract emitter (F-12)."""

from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from src.hyperliquid_rv.exchange.specs import (
    MIN_NOTIONAL_USD,
    ExchangeSpecsRegistry,
    FeeSchedule,
    quantize_size,
)


@dataclass(frozen=True, slots=True)
class TradeThesis:
    """Exact 13-field live TradeThesis contract (PROJECT.md § Interface Contracts #4)."""

    thesis_id: str
    sleeve_id: str
    pair_id: str
    legs: tuple[str, ...]
    target_sizes: tuple[float, ...]
    hedge_ratio: float
    entry_z: float
    target_z: float
    stop_z: float
    time_stop_sec: int
    max_exposure_usd: float
    expected_net_edge_bps: float
    created_ts_ms: int


def compute_expected_net_edge_bps(
    gross_edge_bps: float,
    fee_schedule: Optional[FeeSchedule] = None,
    maker_legs: int = 2,
    taker_legs: int = 2,
    expected_funding_bps: float = 0.0,
    expected_slippage_bps: float = 0.0,
    *,
    is_spot: bool = False,
    deployer_fee_scale: float = 1.0,
    leg_specs: Optional[Sequence[Any]] = None,
    leg_weights: Optional[Sequence[float]] = None,
) -> float:
    """Compute net expected edge in bps after fees, signed funding carry, and slippage."""
    for name, val in (
        ("gross_edge_bps", gross_edge_bps),
        ("expected_funding_bps", expected_funding_bps),
        ("expected_slippage_bps", expected_slippage_bps),
        ("deployer_fee_scale", deployer_fee_scale),
    ):
        if not math.isfinite(float(val)):
            raise ValueError(f"{name} must be finite, got {val!r}")
    if int(maker_legs) < 0 or int(taker_legs) < 0:
        raise ValueError("maker_legs and taker_legs must be >= 0")
    if float(deployer_fee_scale) < 0.0:
        raise ValueError("deployer_fee_scale must be >= 0.0")

    fs = fee_schedule or FeeSchedule()
    if leg_specs:
        n_specs = len(leg_specs)
        if leg_weights is not None and len(leg_weights) == n_specs:
            abs_w = [abs(float(w)) for w in leg_weights]
            tot_w = math.fsum(abs_w)
            norm_w = [w / tot_w for w in abs_w] if tot_w > 0.0 else [1.0 / n_specs] * n_specs
        else:
            norm_w = [1.0 / n_specs] * n_specs
        fee_bps = 0.0
        for w_i, sp in zip(norm_w, leg_specs):
            sp_is_spot = bool(getattr(sp, "market_type", "perp") == "spot")
            sp_scale = float(getattr(sp, "deployer_fee_scale", 1.0))
            if not math.isfinite(sp_scale) or sp_scale < 0.0:
                raise ValueError(f"deployer_fee_scale must be finite and >= 0.0, got {sp_scale!r}")
            fee_bps += w_i * fs.round_trip_bps(
                int(maker_legs),
                int(taker_legs),
                is_spot=sp_is_spot,
                deployer_fee_scale=sp_scale,
            )
    else:
        fee_bps = fs.round_trip_bps(
            int(maker_legs),
            int(taker_legs),
            is_spot=bool(is_spot),
            deployer_fee_scale=float(deployer_fee_scale),
        )
    return (
        float(gross_edge_bps)
        - float(fee_bps)
        + float(expected_funding_bps)
        - abs(float(expected_slippage_bps))
    )


def validate_trade_thesis(thesis: TradeThesis) -> bool:
    """Validate all structural, numeric, and z-score geometry invariants on a TradeThesis."""
    if not isinstance(thesis, TradeThesis):
        raise ValueError("thesis must be a TradeThesis instance")
    if not str(thesis.thesis_id).strip():
        raise ValueError("thesis_id must be non-empty")
    if not str(thesis.sleeve_id).strip():
        raise ValueError("sleeve_id must be non-empty")
    if not str(thesis.pair_id).strip():
        raise ValueError("pair_id must be non-empty")
    if not thesis.legs or any(not str(c).strip() for c in thesis.legs):
        raise ValueError("legs must be a non-empty tuple of asset names")
    if len(thesis.legs) != len(thesis.target_sizes):
        raise ValueError("legs and target_sizes must have equal length")
    for sz in thesis.target_sizes:
        if not math.isfinite(float(sz)) or float(sz) == 0.0:
            raise ValueError(f"target_sizes must contain finite non-zero values, got {thesis.target_sizes!r}")

    hr = float(thesis.hedge_ratio)
    if not math.isfinite(hr) or hr == 0.0:
        raise ValueError(f"hedge_ratio must be finite and non-zero, got {thesis.hedge_ratio!r}")

    ez = float(thesis.entry_z)
    tz = float(thesis.target_z)
    sz_stop = float(thesis.stop_z)
    if not (math.isfinite(ez) and math.isfinite(tz) and math.isfinite(sz_stop)):
        raise ValueError("entry_z, target_z, and stop_z must be finite")
    if ez == 0.0:
        raise ValueError("entry_z must be non-zero")
    if sz_stop == 0.0:
        raise ValueError("stop_z must be non-zero")
    if abs(tz) >= abs(ez):
        raise ValueError(f"abs(target_z)={abs(tz)} must be < abs(entry_z)={abs(ez)}")
    if abs(sz_stop) <= abs(ez):
        raise ValueError(f"abs(stop_z)={abs(sz_stop)} must be > abs(entry_z)={abs(ez)}")
    if ez < 0.0 and not (sz_stop < ez < tz):
        raise ValueError(f"For negative entry_z={ez}, require stop_z ({sz_stop}) < entry_z < target_z ({tz})")
    if ez > 0.0 and not (tz < ez < sz_stop):
        raise ValueError(f"For positive entry_z={ez}, require target_z ({tz}) < entry_z < stop_z ({sz_stop})")

    if int(thesis.time_stop_sec) <= 0:
        raise ValueError(f"time_stop_sec must be > 0, got {thesis.time_stop_sec!r}")
    max_exp = float(thesis.max_exposure_usd)
    if not math.isfinite(max_exp) or max_exp <= 0.0:
        raise ValueError(f"max_exposure_usd must be finite and > 0, got {thesis.max_exposure_usd!r}")
    net_edge = float(thesis.expected_net_edge_bps)
    if not math.isfinite(net_edge) or net_edge <= 0.0:
        raise ValueError(f"expected_net_edge_bps must be finite and > 0, got {thesis.expected_net_edge_bps!r}")
    if int(thesis.created_ts_ms) <= 0:
        raise ValueError(f"created_ts_ms must be > 0, got {thesis.created_ts_ms!r}")
    return True


def _parse_legs_from_pair_id(pair_id: str) -> tuple[str, ...]:
    cleaned = str(pair_id or "").strip()
    if not cleaned:
        return ()
    for sep in ("-", "/", ":", ","):
        if sep in cleaned:
            parts = tuple(p.strip() for p in cleaned.split(sep) if p.strip())
            if len(parts) >= 2:
                return parts
    return ()


def _bar_close(bar: Any) -> Optional[float]:
    raw = bar.get("close", bar.get("c")) if isinstance(bar, Mapping) else getattr(bar, "close", None)
    if raw is None:
        return None
    val = float(raw)
    return val if math.isfinite(val) and val > 0.0 else None


def _bar_funding(bar: Any) -> float:
    raw = bar.get("funding_rate", bar.get("fundingRate", 0.0)) if isinstance(bar, Mapping) else getattr(bar, "funding_rate", 0.0)
    if raw is None:
        return 0.0
    val = float(raw)
    return val if math.isfinite(val) else 0.0


def _bar_ts(bar: Any) -> int:
    if isinstance(bar, Mapping):
        for k in ("event_ts_ms", "bar_close_ts_ms", "ts_ms", "T", "t"):
            if bar.get(k) is not None:
                return int(bar[k])
        return 0
    for k in ("event_ts_ms", "ts_ms"):
        v = getattr(bar, k, None)
        if v is not None:
            return int(v)
    return 0


def _extract_panel_prices_and_ts(
    legs: tuple[str, ...],
    panel: Optional[Mapping[str, Sequence[Any]]],
    ref_prices: Optional[Mapping[str, float]],
    as_of_ts_ms: Optional[int],
) -> tuple[Optional[dict[str, float]], int]:
    prices: dict[str, float] = {}
    max_ts = int(as_of_ts_ms) if as_of_ts_ms is not None else 0

    for coin in legs:
        px: Optional[float] = None
        if ref_prices and coin in ref_prices and ref_prices[coin] is not None:
            cand = float(ref_prices[coin])
            if math.isfinite(cand) and cand > 0.0:
                px = cand
        if px is None and panel and coin in panel:
            bars = panel[coin]
            if bars:
                filtered = (
                    [b for b in bars if _bar_ts(b) <= int(as_of_ts_ms)]
                    if as_of_ts_ms is not None
                    else list(bars)
                )
                if filtered:
                    last_bar = filtered[-1]
                    px = _bar_close(last_bar)
                    max_ts = max(max_ts, _bar_ts(last_bar))
        if px is None:
            return None, max_ts
        prices[coin] = px

    if max_ts <= 0:
        max_ts = int(time.time() * 1000)
    return prices, max_ts


def _estimate_spread_vol_bps(
    legs: tuple[str, ...],
    panel: Optional[Mapping[str, Sequence[Any]]],
    hedge_ratio: float,
) -> float:
    if not panel or len(legs) < 2:
        return 30.0
    hr = float(hedge_ratio)
    if not math.isfinite(hr) or hr == 0.0:
        return 30.0
    b0 = panel.get(legs[0], ())
    b1 = panel.get(legs[1], ())
    n = min(len(b0), len(b1))
    if n < 10:
        return 30.0
    closes0 = [_bar_close(b) for b in b0[-min(n, 120):]]
    closes1 = [_bar_close(b) for b in b1[-min(n, 120):]]
    pairs = [(c0, c1) for c0, c1 in zip(closes0, closes1) if c0 and c1]
    if len(pairs) < 10:
        return 30.0
    hedged_spreads = [c0 - hr * c1 for c0, c1 in pairs]
    mean_s = sum(hedged_spreads) / len(hedged_spreads)
    var_s = sum((v - mean_s) ** 2 for v in hedged_spreads) / max(1, len(hedged_spreads) - 1)
    mean_gross = sum(c0 + abs(hr) * c1 for c0, c1 in pairs) / len(pairs)
    if mean_gross <= 0.0:
        return 30.0
    std_bps = (math.sqrt(max(0.0, var_s)) / mean_gross) * 10_000.0
    return max(5.0, std_bps)


def build_trade_thesis(
    sleeve_id: str = "sleeve_1_cointegration",
    pair_id: str = "",
    legs: Optional[Sequence[str]] = None,
    panel: Optional[Mapping[str, Sequence[Any]]] = None,
    specs: Optional[ExchangeSpecsRegistry] = None,
    notional_usd: float = 200.0,
    zscore: Optional[float] = None,
    hedge_ratio: Optional[float] = None,
    expected_gross_edge_bps: Optional[float] = None,
    *,
    weights: Optional[Sequence[float]] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    maker_legs: Optional[int] = None,
    taker_legs: Optional[int] = None,
    expected_funding_bps: Optional[float] = None,
    expected_slippage_bps: float = 0.0,
    target_z: float = 0.0,
    stop_z: Optional[float] = None,
    time_stop_sec: int = 86400,
    max_exposure_usd: Optional[float] = None,
    risk_check: Optional[Any] = None,
    stats_module: Optional[Any] = None,
    regimes_module: Optional[Any] = None,
    sleeves_module: Optional[Any] = None,
    zscore_override: Optional[float] = None,
    forced_direction: Optional[Mapping[str, float]] = None,
    order_type: str = "Alo",
    margin_mode: str = "cross",
    ref_prices: Optional[Mapping[str, float]] = None,
    expected_hold_hours: Optional[float] = None,
    created_ts_ms: Optional[int] = None,
    as_of_ts_ms: Optional[int] = None,
) -> Optional[TradeThesis]:
    """Evaluate signal, regime, precision, and net-edge hurdles to emit a TradeThesis or None."""
    if risk_check is not None:
        rc_allowed = bool(getattr(risk_check, "allowed", True))
        rc_state = str(getattr(risk_check, "state", "RUNNING")).strip().upper()
        if not rc_allowed or rc_state == "HALTED":
            return None

    try:
        notional_f = float(notional_usd)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(notional_f) or notional_f <= 0.0:
        return None

    eff_max_exp = notional_f if max_exposure_usd is None else float(max_exposure_usd)
    if not math.isfinite(eff_max_exp) or eff_max_exp <= 0.0:
        return None

    if int(time_stop_sec) <= 0:
        return None

    if stop_z is not None:
        stop_z_f = float(stop_z)
        if not math.isfinite(stop_z_f) or stop_z_f == 0.0:
            return None

    if hedge_ratio is not None:
        hr_check = float(hedge_ratio)
        if not math.isfinite(hr_check) or hr_check == 0.0:
            return None

    try:
        if not math.isfinite(float(expected_slippage_bps)):
            return None
        if expected_gross_edge_bps is not None and not math.isfinite(float(expected_gross_edge_bps)):
            return None
        if expected_funding_bps is not None and not math.isfinite(float(expected_funding_bps)):
            return None
        if expected_hold_hours is not None and (
            not math.isfinite(float(expected_hold_hours)) or float(expected_hold_hours) <= 0.0
        ):
            return None
    except (TypeError, ValueError):
        return None

    resolved_legs = tuple(str(c).strip() for c in (legs or ()) if str(c).strip())
    if not resolved_legs:
        resolved_legs = _parse_legs_from_pair_id(pair_id)
    if not resolved_legs or len(set(resolved_legs)) != len(resolved_legs):
        return None

    resolved_pair_id = str(pair_id).strip() or "-".join(resolved_legs)

    eff_fees = fee_schedule
    norm_margin_mode = str(margin_mode or "cross").strip().lower()
    if norm_margin_mode not in ("cross", "isolated"):
        return None
    if specs is not None:
        if eff_fees is None:
            eff_fees = specs.fee_schedule
        for coin in resolved_legs:
            try:
                spec = specs.get_spec(coin)
            except KeyError:
                return None
            if spec.is_delisted:
                return None
            if spec.only_isolated and norm_margin_mode != "isolated":
                return None
    if eff_fees is None:
        eff_fees = FeeSchedule()

    prices, inferred_ts_ms = _extract_panel_prices_and_ts(resolved_legs, panel, ref_prices, as_of_ts_ms)
    if prices is None:
        return None
    eff_ts_ms = int(created_ts_ms) if created_ts_ms is not None else inferred_ts_ms
    if eff_ts_ms <= 0:
        eff_ts_ms = int(time.time() * 1000)

    if panel:
        if as_of_ts_ms is not None:
            cutoff_ts = int(as_of_ts_ms)
            sub_panel = {
                c: [b for b in panel[c] if _bar_ts(b) <= cutoff_ts]
                for c in resolved_legs
                if c in panel
            }
        else:
            sub_panel = {c: list(panel[c]) for c in resolved_legs if c in panel}
    else:
        sub_panel = {}

    regime_snap: Any = None
    if regimes_module is not None and len(sub_panel) >= 2:
        eval_fn = getattr(regimes_module, "evaluate_regime", None)
        if callable(eval_fn):
            try:
                regime_snap = eval_fn(
                    sub_panel,
                    fee_schedule=eff_fees,
                    as_of_ts_ms=as_of_ts_ms,
                )
            except Exception:
                return None
        if regime_snap is not None:
            reg_label = str(getattr(regime_snap, "regime_label", "")).strip().upper()
            is_breakdown = bool(getattr(getattr(regime_snap, "correlation", None), "is_breakdown", False))
            is_jump = bool(getattr(getattr(regime_snap, "bpv", None), "is_jump", False))
            thresholds = getattr(regime_snap, "thresholds", None)
            tradable = bool(getattr(thresholds, "tradable", True))
            if (
                is_breakdown
                or is_jump
                or not tradable
                or reg_label in {"CORRELATION_BREAKDOWN", "CRISIS_JUMP", "CRISIS", "CRASH_HERDING", "CASCADE"}
            ):
                return None

    # Resolve hedge ratio & statistical summary
    eff_hr: Optional[float] = float(hedge_ratio) if hedge_ratio is not None else None
    inferred_z: Optional[float] = None
    inferred_hl_bars: Optional[float] = None
    if stats_module is not None and len(resolved_legs) == 2 and len(sub_panel) == 2:
        b0 = sub_panel[resolved_legs[0]]
        b1 = sub_panel[resolved_legs[1]]
        c0 = [px for b in b0 if (px := _bar_close(b)) is not None]
        c1 = [px for b in b1 if (px := _bar_close(b)) is not None]
        n_c = min(len(c0), len(c1))
        if n_c >= 10:
            c0 = c0[-n_c:]
            c1 = c1[-n_c:]
            if eff_hr is None:
                kalman_fn = getattr(stats_module, "run_kalman_hedge_ratio", None)
                ols_fn = getattr(stats_module, "estimate_ols_hedge_ratio", None)
                if callable(kalman_fn):
                    try:
                        k_steps = kalman_fn(c0, c1, warmup_bars=min(24, max(5, n_c // 4)))
                        if k_steps:
                            beta_k = float(getattr(k_steps[-1], "beta", 0.0))
                            if math.isfinite(beta_k) and abs(beta_k) > 1e-6:
                                eff_hr = beta_k
                                inferred_z = float(getattr(k_steps[-1], "zscore", 0.0))
                    except Exception:
                        pass
                if eff_hr is None and callable(ols_fn):
                    try:
                        ols_res = ols_fn(c0, c1)
                        beta_o = float(getattr(ols_res, "beta", 0.0))
                        if math.isfinite(beta_o) and abs(beta_o) > 1e-6:
                            eff_hr = beta_o
                    except Exception:
                        pass
            ou_fn = getattr(stats_module, "ou_half_life", None)
            if callable(ou_fn) and eff_hr is not None:
                try:
                    spread = [y - eff_hr * x for y, x in zip(c0, c1)]
                    ou_res = ou_fn(spread)
                    hl = float(getattr(ou_res, "half_life_bars", 0.0))
                    if math.isfinite(hl) and hl > 0.0:
                        inferred_hl_bars = hl
                except Exception:
                    pass

    if eff_hr is None:
        if len(resolved_legs) == 2:
            eff_hr = prices[resolved_legs[0]] / max(1e-9, prices[resolved_legs[1]])
        else:
            eff_hr = 1.0
    if not math.isfinite(eff_hr) or eff_hr == 0.0:
        return None

    # Resolve sleeve signals if sleeves_module was provided
    active_sleeve_sig: Any = None
    if sleeves_module is not None and sub_panel:
        gen_all = getattr(sleeves_module, "generate_all_sleeve_signals", None)
        gen_one = getattr(sleeves_module, "generate_sleeve_signals", None)
        cand_sigs: list[Any] = []
        try:
            if callable(gen_all):
                cand_sigs = list(
                    gen_all(
                        sub_panel,
                        as_of_ts_ms=as_of_ts_ms,
                        specs=specs,
                        fee_schedule=eff_fees,
                        stats_module=stats_module,
                        regimes_module=regimes_module,
                        max_coins=max(4, len(resolved_legs)),
                    )
                )
            elif callable(gen_one):
                cand_sigs = list(
                    gen_one(
                        sleeve_id,
                        sub_panel,
                        as_of_ts_ms=as_of_ts_ms,
                        specs=specs,
                        fee_schedule=eff_fees,
                        stats_module=stats_module,
                        regimes_module=regimes_module,
                    )
                )
        except Exception:
            cand_sigs = []

        target_leg_set = set(resolved_legs)
        matching = [
            s
            for s in cand_sigs
            if set(getattr(s, "legs", ())) == target_leg_set
            and float(getattr(s, "expected_edge_bps", 0.0)) > 0.0
        ]
        if matching:
            matching.sort(key=lambda s: (int(getattr(s, "ts_ms", 0)), float(getattr(s, "expected_edge_bps", 0.0))), reverse=True)
            active_sleeve_sig = matching[0]

    # Resolve entry_z
    eff_entry_z: Optional[float] = None
    if zscore_override is not None:
        eff_entry_z = float(zscore_override)
    elif zscore is not None:
        eff_entry_z = float(zscore)
    elif inferred_z is not None and math.isfinite(inferred_z) and inferred_z != 0.0:
        eff_entry_z = float(inferred_z)
    elif active_sleeve_sig is not None and math.isfinite(float(getattr(active_sleeve_sig, "zscore", 0.0))):
        sig_z = float(active_sleeve_sig.zscore)
        if sig_z != 0.0:
            eff_entry_z = sig_z
    elif forced_direction:
        d0 = float(forced_direction.get(resolved_legs[0], 0.0))
        if d0 != 0.0:
            eff_entry_z = -2.0 if d0 > 0.0 else 2.0

    if eff_entry_z is None or not math.isfinite(eff_entry_z) or eff_entry_z == 0.0:
        return None

    # Suppress sub-threshold z-scores when caller did not supply explicit gross edge or active sleeve override
    if expected_gross_edge_bps is None:
        if active_sleeve_sig is not None:
            if abs(eff_entry_z) < 0.5:
                return None
        else:
            thresholds = getattr(regime_snap, "thresholds", None) if regime_snap is not None else None
            min_entry_z = float(getattr(thresholds, "entry_z", 1.5)) if thresholds is not None else 1.5
            if abs(eff_entry_z) < max(0.5, min_entry_z):
                return None

    eff_target_z = float(target_z)
    if not math.isfinite(eff_target_z) or abs(eff_target_z) >= abs(eff_entry_z):
        eff_target_z = 0.0

    if stop_z is not None:
        eff_stop_z = float(stop_z)
        if (
            abs(eff_stop_z) <= abs(eff_entry_z)
            or (eff_entry_z < 0.0 and not (eff_stop_z < eff_entry_z < eff_target_z))
            or (eff_entry_z > 0.0 and not (eff_target_z < eff_entry_z < eff_stop_z))
        ):
            return None
    else:
        eff_stop_z = math.copysign(max(abs(eff_entry_z) + 1.5, abs(eff_entry_z) * 1.6), eff_entry_z)

    # Determine signed leg sizes
    raw_sizes: list[float] = []
    if forced_direction is not None:
        raw_dir = [float(forced_direction.get(c, 0.0)) for c in resolved_legs]
        l1 = sum(abs(x) for x in raw_dir)
        if l1 <= 0.0 or any(not math.isfinite(x) or x == 0.0 for x in raw_dir):
            return None
        raw_sizes = [(w / l1) * notional_f / prices[c] for w, c in zip(raw_dir, resolved_legs)]
    elif weights is not None:
        if len(weights) != len(resolved_legs):
            return None
        w_floats = [float(w) for w in weights]
        l1 = sum(abs(w) for w in w_floats)
        if l1 <= 0.0 or any(not math.isfinite(w) or w == 0.0 for w in w_floats):
            return None
        raw_sizes = [(w / l1) * notional_f / prices[c] for w, c in zip(w_floats, resolved_legs)]
    elif (
        active_sleeve_sig is not None
        and expected_gross_edge_bps is None
        and len(getattr(active_sleeve_sig, "target_weights", ())) == len(resolved_legs)
    ):
        sig_map = dict(zip(active_sleeve_sig.legs, active_sleeve_sig.target_weights))
        w_floats = [float(sig_map[c]) for c in resolved_legs]
        l1 = sum(abs(w) for w in w_floats)
        if l1 <= 0.0 or any(not math.isfinite(w) or w == 0.0 for w in w_floats):
            return None
        raw_sizes = [(w / l1) * notional_f / prices[c] for w, c in zip(w_floats, resolved_legs)]
    elif len(resolved_legs) == 2:
        sign0 = 1.0 if eff_entry_z < 0.0 else -1.0
        sign1 = -sign0
        denom = prices[resolved_legs[0]] + abs(eff_hr) * prices[resolved_legs[1]]
        if denom <= 0.0:
            return None
        abs_sz0 = notional_f / denom
        abs_sz1 = abs(eff_hr) * abs_sz0
        raw_sizes = [sign0 * abs_sz0, sign1 * abs_sz1]
    else:
        n_legs = len(resolved_legs)
        per_leg = notional_f / float(n_legs)
        for idx, coin in enumerate(resolved_legs):
            sign = 1.0 if (idx % 2 == 0) else -1.0
            if eff_entry_z > 0.0:
                sign = -sign
            raw_sizes.append(sign * per_leg / prices[coin])

    # Precision quantization and $10 min-notional verification
    quantized_sizes: list[float] = []
    for coin, r_sz in zip(resolved_legs, raw_sizes):
        if not math.isfinite(r_sz) or r_sz == 0.0:
            return None
        if specs is not None:
            spec = specs.get_spec(coin)
            q_abs = float(quantize_size(abs(r_sz), spec.sz_decimals))
            min_ntl = float(spec.min_notional)
        else:
            q_abs = math.floor(abs(r_sz) * 1_000_000.0 + 1e-12) / 1_000_000.0
            min_ntl = MIN_NOTIONAL_USD
        if q_abs <= 0.0 or (q_abs * prices[coin]) < min_ntl - 1e-9:
            return None
        quantized_sizes.append(math.copysign(q_abs, r_sz))

    # Compute signed notional weights for funding carry evaluation
    leg_ntls = [sz * prices[c] for sz, c in zip(quantized_sizes, resolved_legs)]
    total_abs_ntl = sum(abs(x) for x in leg_ntls)
    if total_abs_ntl <= 0.0 or total_abs_ntl > eff_max_exp + 1e-6:
        return None
    norm_weights = [x / total_abs_ntl for x in leg_ntls]

    eff_hold_hrs = (
        float(expected_hold_hours)
        if expected_hold_hours is not None
        else (max(1.0, min(12.0, inferred_hl_bars)) if inferred_hl_bars is not None else 4.0)
    )

    if expected_funding_bps is not None:
        eff_funding_bps = float(expected_funding_bps)
    elif sub_panel:
        carry_bps_hr = 0.0
        for nw, coin in zip(norm_weights, resolved_legs):
            bars = sub_panel.get(coin, ())
            if bars:
                tail = bars[-min(24, len(bars)):]
                mean_fr = sum(_bar_funding(b) for b in tail) / float(len(tail))
                carry_bps_hr += -nw * mean_fr * 10_000.0
        eff_funding_bps = carry_bps_hr * eff_hold_hrs
    else:
        eff_funding_bps = 0.0
    if not math.isfinite(eff_funding_bps):
        return None

    eff_maker_legs = (
        int(maker_legs)
        if maker_legs is not None
        else (2 * len(resolved_legs) if str(order_type).strip().lower() == "alo" else 0)
    )
    eff_taker_legs = (
        int(taker_legs)
        if taker_legs is not None
        else (0 if str(order_type).strip().lower() == "alo" else 2 * len(resolved_legs))
    )

    if expected_gross_edge_bps is not None:
        eff_gross_edge = float(expected_gross_edge_bps)
    elif active_sleeve_sig is not None:
        eff_gross_edge = float(active_sleeve_sig.expected_edge_bps)
    else:
        spread_vol_bps = _estimate_spread_vol_bps(resolved_legs, sub_panel, eff_hr)
        eff_gross_edge = max(0.0, (abs(eff_entry_z) - abs(eff_target_z)) * spread_vol_bps * 0.5)

    if not math.isfinite(eff_gross_edge):
        return None

    resolved_leg_specs = [specs.get_spec(c) for c in resolved_legs] if specs is not None else None
    try:
        net_edge_bps = compute_expected_net_edge_bps(
            gross_edge_bps=eff_gross_edge,
            fee_schedule=eff_fees,
            maker_legs=eff_maker_legs,
            taker_legs=eff_taker_legs,
            expected_funding_bps=eff_funding_bps,
            expected_slippage_bps=float(expected_slippage_bps),
            leg_specs=resolved_leg_specs,
            leg_weights=norm_weights,
        )
    except ValueError:
        return None
    if not math.isfinite(net_edge_bps) or net_edge_bps <= 0.0:
        return None

    eff_sleeve_id = str(sleeve_id or getattr(active_sleeve_sig, "sleeve_id", "sleeve_1_cointegration")).strip()
    seed = f"{eff_sleeve_id}|{resolved_pair_id}|{resolved_legs}|{quantized_sizes}|{eff_entry_z:.6f}|{eff_ts_ms}"
    thesis_id = "th-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]

    thesis = TradeThesis(
        thesis_id=thesis_id,
        sleeve_id=eff_sleeve_id,
        pair_id=resolved_pair_id,
        legs=resolved_legs,
        target_sizes=tuple(quantized_sizes),
        hedge_ratio=float(eff_hr),
        entry_z=float(eff_entry_z),
        target_z=float(eff_target_z),
        stop_z=float(eff_stop_z),
        time_stop_sec=int(time_stop_sec),
        max_exposure_usd=float(eff_max_exp),
        expected_net_edge_bps=float(net_edge_bps),
        created_ts_ms=int(eff_ts_ms),
    )
    try:
        validate_trade_thesis(thesis)
    except ValueError:
        return None
    return thesis


generate_trade_thesis = build_trade_thesis
evaluate_trade_thesis = build_trade_thesis

__all__ = [
    "TradeThesis",
    "build_trade_thesis",
    "compute_expected_net_edge_bps",
    "evaluate_trade_thesis",
    "generate_trade_thesis",
    "validate_trade_thesis",
]
