"""Pure-Python 3.12 stdlib realistic execution & margin backtest simulator (F-09).

Models Hyperliquid Tier-0 maker/taker fees (1.5/4.5 bps perp, 4.0/7.0 bps spot),
hourly oracle-settled funding cashflows, L2 order-book spread & depth impact
slippage (with conservative OHLC/volume fallback on historical candle-only
PitBars), latency & causal t -> t+delay_bars (delay_bars >= 1) execution,
partial fills, M1 quantize_price / quantize_size / $10 min notional (with
exact-close reduce_only exemption), onlyIsolated / isDelisted enforcement,
and cross vs isolated margin 2/3 MM backstop liquidation.

Strict PnL conservation invariant on every BacktestTradeRecord:
    net_pnl_usd == gross_pnl_usd - fee_usd + funding_usd - slippage_usd
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Any, Literal, Mapping, Optional, Sequence

from src.hyperliquid_rv.config import HyperliquidRVConfig
from src.hyperliquid_rv.data.pit_store import PitBar
from src.hyperliquid_rv.exchange.specs import (
    AssetSpec,
    ExchangeSpecsRegistry,
    FeeSchedule,
    MIN_NOTIONAL_USD,
    MarginTable,
    MarginTier,
    quantize_price,
    quantize_size,
    validate_order,
)


_EPS: float = 1e-12
_HOUR_MS: int = 3_600_000


@dataclass(frozen=True, slots=True)
class BacktestTradeRecord:
    trade_id: str
    sleeve_id: str
    pair_id: str
    entry_ts_ms: int
    exit_ts_ms: int
    gross_pnl_usd: float
    fee_usd: float
    funding_usd: float
    slippage_usd: float
    net_pnl_usd: float
    notional_usd: float
    max_adverse_excursion_usd: float
    exit_reason: str

    def __post_init__(self) -> None:
        for name, val in (
            ("gross_pnl_usd", self.gross_pnl_usd),
            ("fee_usd", self.fee_usd),
            ("funding_usd", self.funding_usd),
            ("slippage_usd", self.slippage_usd),
            ("net_pnl_usd", self.net_pnl_usd),
            ("notional_usd", self.notional_usd),
            ("max_adverse_excursion_usd", self.max_adverse_excursion_usd),
        ):
            if not math.isfinite(float(val)):
                raise ValueError(f"BacktestTradeRecord.{name} must be finite, got {val!r}")
        if self.notional_usd < 0.0:
            raise ValueError(f"notional_usd must be >= 0, got {self.notional_usd!r}")
        if self.max_adverse_excursion_usd < 0.0:
            raise ValueError(
                f"max_adverse_excursion_usd must be >= 0, got {self.max_adverse_excursion_usd!r}"
            )
        if self.entry_ts_ms < 0 or self.exit_ts_ms < self.entry_ts_ms:
            raise ValueError(
                f"Invalid timestamps entry={self.entry_ts_ms}, exit={self.exit_ts_ms}"
            )


@dataclass(frozen=True)
class BacktestConfig:
    delay_bars: int = 1
    latency_ms: int = 0
    default_order_type: str = "Ioc"
    maker_fill_prob: float = 1.0
    maker_fallback_to_taker: bool = False
    margin_mode: Literal["cross", "isolated"] = "cross"
    max_bar_volume_frac: float = 0.10
    max_l2_depth_frac: float = 0.80
    hedge_imbalance_mode: Literal["independent", "match_min"] = "independent"
    fallback_min_half_spread_bps: float = 1.0
    fallback_range_spread_coeff: float = 0.05
    l2_impact_coeff: float = 1.0
    vol_impact_coeff: float = 0.10
    latency_vol_coeff: float = 0.05
    cost_multiplier: float = 1.0
    force_taker_on_stop: bool = False

    def __post_init__(self) -> None:
        if self.delay_bars < 1:
            raise ValueError(f"delay_bars must be >= 1 for zero-lookahead execution, got {self.delay_bars}")
        if self.latency_ms < 0:
            raise ValueError(f"latency_ms must be >= 0, got {self.latency_ms}")
        if not (0.0 <= self.maker_fill_prob <= 1.0):
            raise ValueError(f"maker_fill_prob must be in [0, 1], got {self.maker_fill_prob}")
        if self.cost_multiplier < 0.0 or not math.isfinite(self.cost_multiplier):
            raise ValueError(f"cost_multiplier must be finite and >= 0, got {self.cost_multiplier}")

    @classmethod
    def from_rv_config(cls, cfg: HyperliquidRVConfig) -> BacktestConfig:
        _ = cfg
        return cls()


@dataclass(frozen=True, slots=True)
class SimulatedFill:
    accepted: bool
    reason: str
    coin: str
    is_buy: bool
    requested_sz: float
    filled_sz: float
    fill_ratio: float
    ref_px: float
    fill_px: float
    quantized_px: str
    quantized_sz: str
    notional_usd: float
    fee_usd: float
    slippage_usd: float
    is_maker: bool
    exec_ts_ms: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "reason": self.reason,
            "coin": self.coin,
            "is_buy": self.is_buy,
            "requested_sz": self.requested_sz,
            "filled_sz": self.filled_sz,
            "fill_ratio": self.fill_ratio,
            "ref_px": self.ref_px,
            "fill_px": self.fill_px,
            "quantized_px": self.quantized_px,
            "quantized_sz": self.quantized_sz,
            "notional_usd": self.notional_usd,
            "fee_usd": self.fee_usd,
            "slippage_usd": self.slippage_usd,
            "is_maker": self.is_maker,
            "exec_ts_ms": self.exec_ts_ms,
        }


# ---------------------------------------------------------------------------
# Panel Coercion & Spec Resolution
# ---------------------------------------------------------------------------


def _item_to_pitbar(coin: str, item: Any, idx: int) -> PitBar:
    if isinstance(item, PitBar):
        return item
    if isinstance(item, Mapping):
        ts = int(item.get("ts_ms", item.get("t", idx * _HOUR_MS)))
        t_close = int(item.get("T", ts + _HOUR_MS - 1))
        bar_close = int(item.get("bar_close_ts_ms", t_close + 1))
        close = float(item["close"] if "close" in item else item["c"])
        open_p = float(item.get("open", item.get("o", close)))
        high_p = float(item.get("high", item.get("h", close)))
        low_p = float(item.get("low", item.get("l", close)))
        vol = float(item.get("volume", item.get("v", 0.0)))
        mark = float(item.get("mark_px", close))
        oracle = float(item.get("oracle_px", close))
        fr = float(item.get("funding_rate", item.get("fundingRate", 0.0)))
        oi = float(item.get("open_interest", 0.0))
        bid = float(item.get("best_bid", close))
        ask = float(item.get("best_ask", close))
        bid_d = float(item.get("bid_depth_usd", 0.0))
        ask_d = float(item.get("ask_depth_usd", 0.0))
        ev = int(item.get("event_ts_ms", bar_close))
        rc = int(item.get("receipt_ts_ms", ev))
        return PitBar(
            ts_ms=ts, coin=coin, open=open_p, high=high_p, low=low_p, close=close,
            volume=vol, mark_px=mark, oracle_px=oracle, funding_rate=fr, open_interest=oi,
            best_bid=bid, best_ask=ask, bid_depth_usd=bid_d, ask_depth_usd=ask_d,
            event_ts_ms=ev, receipt_ts_ms=rc,
        )
    raise TypeError(f"Unsupported bar type for {coin}: {type(item).__name__}")


def _coerce_and_align_panel(
    panel_or_candles: Mapping[str, Sequence[Any]],
    legs: Optional[Sequence[str]] = None,
) -> dict[str, list[PitBar]]:
    if not panel_or_candles:
        return {}
    req_coins = list(dict.fromkeys(legs)) if legs is not None else sorted(panel_or_candles.keys())
    by_coin: dict[str, dict[int, PitBar]] = {}
    for c in req_coins:
        seq = panel_or_candles.get(c)
        if not seq:
            return {}
        m: dict[int, PitBar] = {}
        for idx, item in enumerate(seq):
            bar = _item_to_pitbar(c, item, idx)
            if not math.isfinite(bar.close) or bar.close <= 0.0:
                raise ValueError(f"Non-finite or non-positive close price in {c}: {bar.close!r}")
            m[bar.ts_ms] = bar
        by_coin[c] = m

    ts_sets = [set(by_coin[c].keys()) for c in req_coins]
    common_ts = sorted(set.intersection(*ts_sets)) if ts_sets else []
    if not common_ts:
        return {}
    return {c: [by_coin[c][ts] for ts in common_ts] for c in req_coins}


def _default_spec(coin: str) -> AssetSpec:
    return AssetSpec(
        coin=coin,
        asset_id=0,
        market_type="perp",
        dex="",
        sz_decimals=4,
        max_leverage=20,
        only_isolated=False,
        is_delisted=False,
        margin_table_id=20,
        min_notional=MIN_NOTIONAL_USD,
    )


def _resolve_spec_and_table(
    coin: str,
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, AssetSpec]],
) -> tuple[AssetSpec, MarginTable]:
    if specs is None:
        spec = _default_spec(coin)
        tbl = MarginTable(20, "default_20x", (MarginTier(0.0, 20),))
        return spec, tbl
    if hasattr(specs, "get_spec") and hasattr(specs, "margin_table_for"):
        try:
            return specs.get_spec(coin), specs.margin_table_for(coin)
        except KeyError:
            spec = _default_spec(coin)
            tbl = MarginTable(20, "synthetic_20x", (MarginTier(0.0, 20),))
            return spec, tbl
    if isinstance(specs, Mapping):
        spec = specs.get(coin) or _default_spec(coin)
        max_lev = max(1, int(spec.max_leverage))
        tbl = MarginTable(spec.margin_table_id, f"flat_{max_lev}x", (MarginTier(0.0, max_lev),))
        return spec, tbl
    raise TypeError(f"Unsupported specs type: {type(specs).__name__}")


def _resolve_fee_schedule(
    fee_schedule: Optional[FeeSchedule],
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, AssetSpec]],
) -> FeeSchedule:
    if fee_schedule is not None:
        return fee_schedule
    if specs is not None and hasattr(specs, "fee_schedule"):
        return specs.fee_schedule
    return FeeSchedule()


# ---------------------------------------------------------------------------
# L2 Book Slippage & Order Fill Modeling
# ---------------------------------------------------------------------------


def estimate_l2_slippage(
    book: Mapping[str, Any],
    notional_usd: float,
    *,
    is_buy: bool = True,
    is_maker: bool = False,
    cost_multiplier: float = 1.0,
) -> float:
    """Estimate USD execution slippage vs mid price by walking Hyperliquid L2 book levels."""
    req_ntl = float(notional_usd)
    if not math.isfinite(req_ntl) or req_ntl < 0.0:
        raise ValueError(f"notional_usd must be finite and >= 0, got {notional_usd!r}")
    if req_ntl == 0.0:
        return 0.0
    if not math.isfinite(cost_multiplier) or cost_multiplier < 0.0:
        raise ValueError(f"cost_multiplier must be finite and >= 0, got {cost_multiplier!r}")

    levels = book.get("levels")
    if not isinstance(levels, Sequence) or len(levels) < 2:
        raise ValueError("Invalid L2 book: missing levels[0..1]")
    bids = levels[0]
    asks = levels[1]
    if not bids or not asks:
        raise ValueError("Empty L2 book side")

    best_bid = float(bids[0]["px"])
    best_ask = float(asks[0]["px"])
    if not (math.isfinite(best_bid) and math.isfinite(best_ask)) or best_bid <= 0.0 or best_ask <= 0.0:
        raise ValueError(f"Invalid L2 BBO prices: bid={best_bid!r}, ask={best_ask!r}")
    if best_bid >= best_ask:
        raise ValueError(f"Crossed or locked L2 book: bid={best_bid}, ask={best_ask}")

    mid = 0.5 * (best_bid + best_ask)
    half_spread_rel = (best_ask - best_bid) / (2.0 * mid)
    side_levels = asks if is_buy else bids

    if is_maker:
        top_depth = max(1.0, float(side_levels[0]["px"]) * float(side_levels[0]["sz"]))
        adverse_sel = 0.10 * req_ntl * half_spread_rel * min(2.0, req_ntl / top_depth)
        return float(adverse_sel * cost_multiplier)

    rem_ntl = req_ntl
    filled_sz = 0.0
    filled_ntl = 0.0
    last_px = best_ask if is_buy else best_bid
    for lvl in side_levels:
        px = float(lvl["px"])
        sz = float(lvl["sz"])
        if not (math.isfinite(px) and math.isfinite(sz)) or px <= 0.0 or sz <= 0.0:
            continue
        last_px = px
        lvl_ntl = px * sz
        if lvl_ntl >= rem_ntl:
            take_sz = rem_ntl / px
            filled_sz += take_sz
            filled_ntl += rem_ntl
            rem_ntl = 0.0
            break
        filled_sz += sz
        filled_ntl += lvl_ntl
        rem_ntl -= lvl_ntl

    if filled_sz <= 0.0:
        raise ValueError("No valid depth levels on target L2 side")

    avg_px = filled_ntl / filled_sz
    walk_slip = (avg_px - mid) * filled_sz if is_buy else (mid - avg_px) * filled_sz
    overflow_slip = 0.0
    if rem_ntl > 0.0:
        tail_rel = abs(last_px - mid) / mid
        extra_impact = 0.0025 * (rem_ntl / max(1.0, filled_ntl))
        overflow_slip = rem_ntl * (tail_rel + extra_impact)
    return float(max(0.0, walk_slip + overflow_slip) * cost_multiplier)


simulate_l2_execution = estimate_l2_slippage


def _compute_bar_slippage_and_check(
    bar: PitBar,
    fill_notional_usd: float,
    *,
    is_buy: bool,
    is_maker: bool,
    latency_ms: int,
    bar_duration_ms: int,
    config: BacktestConfig,
    cost_multiplier: float,
) -> tuple[bool, str, float]:
    """Compute spread + depth + latency slippage on a PitBar, checking crossed/empty depth."""
    if bar.best_bid > 0.0 and bar.best_ask > 0.0 and bar.best_bid > bar.best_ask:
        return False, "CROSSED_BOOK", 0.0

    has_bbo = bar.best_bid > 0.0 and bar.best_ask > bar.best_bid
    range_rel = max(0.0, (bar.high - bar.low) / max(1e-9, bar.close))
    if has_bbo:
        half_spread_rel = (bar.best_ask - bar.best_bid) / max(1e-9, bar.best_ask + bar.best_bid)
    else:
        half_spread_rel = max(
            config.fallback_min_half_spread_bps / 10_000.0,
            config.fallback_range_spread_coeff * range_rel,
        )

    side_depth = bar.ask_depth_usd if is_buy else bar.bid_depth_usd
    bar_dollar_vol = max(0.0, bar.volume * bar.close)
    if side_depth > 0.0:
        eff_depth = side_depth
    elif bar_dollar_vol > 0.0:
        # Conservative historical candle fallback when L2 snapshots are absent (bid_depth_usd==0)
        eff_depth = max(100.0, 0.02 * bar_dollar_vol)
    else:
        return False, "NO_DEPTH", 0.0

    participation = fill_notional_usd / max(1.0, eff_depth)
    spread_rel = 0.0 if is_maker else half_spread_rel
    impact_scale = 0.15 if is_maker else 1.0
    impact_rel = impact_scale * (
        config.l2_impact_coeff * half_spread_rel * participation
        + config.vol_impact_coeff * max(range_rel, 0.001) * math.sqrt(participation)
    )
    latency_rel = (
        config.latency_vol_coeff * max(range_rel, 0.001) * math.sqrt(max(0, latency_ms) / max(1.0, float(bar_duration_ms)))
        if latency_ms > 0
        else 0.0
    )
    slip = fill_notional_usd * (spread_rel + impact_rel + latency_rel) * cost_multiplier
    return True, "OK", float(max(0.0, slip))


def _compute_dead_bar_exit_slippage(
    bar: PitBar,
    exit_notional_usd: float,
    *,
    config: BacktestConfig,
    cost_multiplier: float,
) -> float:
    """Conservative non-zero stress exit slippage when reduce_only closes on NO_DEPTH/CROSSED_BOOK."""
    ntl = max(0.0, float(exit_notional_usd))
    if ntl <= 0.0 or cost_multiplier <= 0.0:
        return 0.0
    range_rel = max(0.0, (bar.high - bar.low) / max(1e-9, bar.close))
    if bar.best_bid > 0.0 and bar.best_ask > 0.0 and bar.best_bid != bar.best_ask:
        obs_half_spread = abs(bar.best_ask - bar.best_bid) / max(1e-9, bar.best_ask + bar.best_bid)
    else:
        obs_half_spread = max(
            config.fallback_min_half_spread_bps / 10_000.0,
            config.fallback_range_spread_coeff * range_rel,
        )
    stress_half_spread = max(obs_half_spread, 0.0025)
    stress_depth = 100.0
    participation = ntl / stress_depth
    stress_rel = (
        stress_half_spread
        + config.l2_impact_coeff * stress_half_spread * participation
        + config.vol_impact_coeff * max(range_rel, 0.005) * math.sqrt(participation)
    )
    return float(max(ntl * 0.0025 * cost_multiplier, ntl * stress_rel * cost_multiplier))


def validate_sim_fill(
    spec: AssetSpec,
    px: float,
    sz: float,
    *,
    reduce_only: bool = False,
    position_abs_sz: Optional[float] = None,
    is_buy: bool = True,
    is_maker: bool = True,
    fee_schedule: Optional[FeeSchedule] = None,
    exec_ts_ms: int = 0,
) -> SimulatedFill:
    """Validate and quantize a single order fill via M1 validate_order."""
    ok, reason, q_px_str, q_sz_str = validate_order(
        spec, px, sz, reduce_only=reduce_only, position_abs_sz=position_abs_sz
    )
    q_px = float(q_px_str) if q_px_str != "0" else 0.0
    q_sz = float(q_sz_str) if q_sz_str != "0" else 0.0
    ntl = q_px * q_sz
    fees = fee_schedule or FeeSchedule()
    rate = fees.effective_rate(
        is_spot=(spec.market_type == "spot"),
        is_maker=is_maker,
        deployer_fee_scale=spec.deployer_fee_scale,
    )
    fee_usd = ntl * rate if ok else 0.0
    return SimulatedFill(
        accepted=ok,
        reason=reason,
        coin=spec.coin,
        is_buy=bool(is_buy),
        requested_sz=float(sz),
        filled_sz=q_sz if ok else 0.0,
        fill_ratio=(q_sz / sz) if (ok and sz > 0.0) else 0.0,
        ref_px=float(px),
        fill_px=q_px,
        quantized_px=q_px_str,
        quantized_sz=q_sz_str,
        notional_usd=ntl if ok else 0.0,
        fee_usd=fee_usd,
        slippage_usd=0.0,
        is_maker=bool(is_maker),
        exec_ts_ms=int(exec_ts_ms),
    )


def simulate_order_fill(
    *,
    coin: Optional[str] = None,
    spec: Optional[AssetSpec] = None,
    is_buy: bool = True,
    px: Optional[float] = None,
    sz: float = 0.0,
    l2_book: Optional[Mapping[str, Any]] = None,
    bar: Optional[PitBar] = None,
    signal_bar_idx: int = 0,
    latency_bars: Optional[int] = None,
    latency_ms: Optional[int] = None,
    bar_duration_ms: int = _HOUR_MS,
    order_type: Optional[str] = None,
    reduce_only: bool = False,
    position_abs_sz: Optional[float] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    config: Optional[BacktestConfig] = None,
    cost_multiplier: Optional[float] = None,
) -> SimulatedFill:
    """Simulate causal single-order fill with L2/bar capacity limits, quantization, and fees."""
    cfg = config or BacktestConfig()
    eff_latency_bars = int(latency_bars) if latency_bars is not None else cfg.delay_bars
    eff_latency_ms = int(latency_ms) if latency_ms is not None else cfg.latency_ms
    eff_order_type = str(order_type) if order_type is not None else cfg.default_order_type
    eff_cost_multiplier = float(cost_multiplier) if cost_multiplier is not None else cfg.cost_multiplier

    if eff_latency_bars < 1:
        raise ValueError(f"latency_bars must be >= 1, got {eff_latency_bars}")
    if eff_latency_ms < 0:
        raise ValueError(f"latency_ms must be >= 0, got {eff_latency_ms}")
    if not math.isfinite(eff_cost_multiplier) or eff_cost_multiplier < 0.0:
        raise ValueError(f"cost_multiplier must be finite and >= 0, got {eff_cost_multiplier!r}")

    eff_coin = coin or (spec.coin if spec is not None else "ETH")
    eff_spec = spec or _default_spec(eff_coin)
    is_maker = eff_order_type.strip().lower() == "alo"
    fees = fee_schedule or FeeSchedule()

    # Explicit L2 book check
    ref_px = float(px) if px is not None else 0.0
    if l2_book is not None:
        levels = l2_book.get("levels")
        if not isinstance(levels, Sequence) or len(levels) < 2 or not levels[0] or not levels[1]:
            return SimulatedFill(
                accepted=False, reason="NO_DEPTH", coin=eff_coin, is_buy=bool(is_buy),
                requested_sz=float(sz), filled_sz=0.0, fill_ratio=0.0,
                ref_px=ref_px, fill_px=0.0, quantized_px="0", quantized_sz="0",
                notional_usd=0.0, fee_usd=0.0, slippage_usd=0.0, is_maker=is_maker,
                exec_ts_ms=int(l2_book.get("time", 0)) + eff_latency_ms,
            )
        best_bid = float(levels[0][0]["px"])
        best_ask = float(levels[1][0]["px"])
        if best_bid <= 0.0 or best_ask <= 0.0 or best_bid >= best_ask:
            return SimulatedFill(
                accepted=False, reason="CROSSED_OR_INVALID_L2", coin=eff_coin, is_buy=bool(is_buy),
                requested_sz=float(sz), filled_sz=0.0, fill_ratio=0.0,
                ref_px=ref_px, fill_px=0.0, quantized_px="0", quantized_sz="0",
                notional_usd=0.0, fee_usd=0.0, slippage_usd=0.0, is_maker=is_maker,
                exec_ts_ms=int(l2_book.get("time", 0)) + eff_latency_ms,
            )
        if ref_px <= 0.0:
            ref_px = 0.5 * (best_bid + best_ask)

    if bar is not None and ref_px <= 0.0:
        ref_px = float(bar.close)

    if not math.isfinite(ref_px) or ref_px <= 0.0 or not math.isfinite(sz) or sz <= 0.0:
        return SimulatedFill(
            accepted=False, reason="INVALID_INPUT", coin=eff_coin, is_buy=bool(is_buy),
            requested_sz=float(sz), filled_sz=0.0, fill_ratio=0.0,
            ref_px=0.0, fill_px=0.0, quantized_px="0", quantized_sz="0",
            notional_usd=0.0, fee_usd=0.0, slippage_usd=0.0, is_maker=is_maker,
            exec_ts_ms=0,
        )

    req_notional = ref_px * float(sz)
    cap_notional = req_notional
    if not reduce_only and bar is not None:
        if bar.volume > 0.0:
            cap_notional = min(cap_notional, cfg.max_bar_volume_frac * bar.volume * ref_px)
        side_depth = bar.ask_depth_usd if is_buy else bar.bid_depth_usd
        if side_depth > 0.0:
            cap_notional = min(cap_notional, cfg.max_l2_depth_frac * side_depth)

    is_spot = eff_spec.market_type == "spot"
    try:
        q_px_str = quantize_price(ref_px, eff_spec.sz_decimals, is_spot=is_spot)
    except ValueError:
        return SimulatedFill(
            accepted=False, reason="INVALID_PRICE", coin=eff_coin, is_buy=bool(is_buy),
            requested_sz=float(sz), filled_sz=0.0, fill_ratio=0.0,
            ref_px=ref_px, fill_px=0.0, quantized_px="0", quantized_sz="0",
            notional_usd=0.0, fee_usd=0.0, slippage_usd=0.0, is_maker=is_maker,
            exec_ts_ms=0,
        )
    q_px = float(q_px_str)

    capped_sz = cap_notional / ref_px
    is_exact_close = bool(reduce_only and position_abs_sz is not None and abs(float(sz) - float(position_abs_sz)) <= _EPS)
    if is_maker and cfg.maker_fill_prob < 1.0 and not cfg.maker_fallback_to_taker:
        shrunk_sz = capped_sz * cfg.maker_fill_prob
        shrunk_q_sz = float(quantize_size(shrunk_sz, eff_spec.sz_decimals))
        if is_exact_close and req_notional >= eff_spec.min_notional and (shrunk_q_sz * q_px) < eff_spec.min_notional:
            # Partial maker fill would breach $10 min notional on an exact close: fall back to full taker close.
            is_maker = False
        elif not (is_exact_close and req_notional < eff_spec.min_notional):
            capped_sz = shrunk_sz

    ok, reason, q_px_str, q_sz_str = validate_order(
        eff_spec, q_px, capped_sz, reduce_only=reduce_only, position_abs_sz=position_abs_sz
    )
    exec_ts = (bar.ts_ms if bar is not None else int(l2_book.get("time", 0) if l2_book else signal_bar_idx * bar_duration_ms)) + eff_latency_ms
    if not ok:
        return SimulatedFill(
            accepted=False, reason=reason, coin=eff_coin, is_buy=bool(is_buy),
            requested_sz=float(sz), filled_sz=0.0, fill_ratio=0.0,
            ref_px=ref_px, fill_px=q_px, quantized_px=q_px_str, quantized_sz=q_sz_str,
            notional_usd=0.0, fee_usd=0.0, slippage_usd=0.0, is_maker=is_maker,
            exec_ts_ms=exec_ts,
        )

    q_sz = float(q_sz_str)
    fill_ntl = q_px * q_sz

    # Slippage calculation (with maker->taker blend when maker_fallback_to_taker=True)
    slip_usd = 0.0
    blend_fallback = bool(is_maker and cfg.maker_fallback_to_taker and cfg.maker_fill_prob < 1.0)
    if l2_book is not None:
        try:
            slip_m = estimate_l2_slippage(
                l2_book, fill_ntl, is_buy=is_buy, is_maker=is_maker, cost_multiplier=eff_cost_multiplier
            )
            if blend_fallback:
                slip_t = estimate_l2_slippage(
                    l2_book, fill_ntl, is_buy=is_buy, is_maker=False, cost_multiplier=eff_cost_multiplier
                )
                slip_usd = cfg.maker_fill_prob * slip_m + (1.0 - cfg.maker_fill_prob) * slip_t
            else:
                slip_usd = slip_m
        except ValueError as exc:
            return SimulatedFill(
                accepted=False, reason=str(exc), coin=eff_coin, is_buy=bool(is_buy),
                requested_sz=float(sz), filled_sz=0.0, fill_ratio=0.0,
                ref_px=ref_px, fill_px=q_px, quantized_px=q_px_str, quantized_sz=q_sz_str,
                notional_usd=0.0, fee_usd=0.0, slippage_usd=0.0, is_maker=is_maker,
                exec_ts_ms=exec_ts,
            )
    elif bar is not None:
        ok_s, s_reason, slip_m = _compute_bar_slippage_and_check(
            bar,
            fill_ntl,
            is_buy=is_buy,
            is_maker=is_maker,
            latency_ms=eff_latency_ms,
            bar_duration_ms=bar_duration_ms,
            config=cfg,
            cost_multiplier=eff_cost_multiplier,
        )
        if not ok_s:
            return SimulatedFill(
                accepted=False, reason=s_reason, coin=eff_coin, is_buy=bool(is_buy),
                requested_sz=float(sz), filled_sz=0.0, fill_ratio=0.0,
                ref_px=ref_px, fill_px=q_px, quantized_px=q_px_str, quantized_sz=q_sz_str,
                notional_usd=0.0, fee_usd=0.0, slippage_usd=0.0, is_maker=is_maker,
                exec_ts_ms=exec_ts,
            )
        if blend_fallback:
            _, _, slip_t = _compute_bar_slippage_and_check(
                bar,
                fill_ntl,
                is_buy=is_buy,
                is_maker=False,
                latency_ms=eff_latency_ms,
                bar_duration_ms=bar_duration_ms,
                config=cfg,
                cost_multiplier=eff_cost_multiplier,
            )
            slip_usd = cfg.maker_fill_prob * slip_m + (1.0 - cfg.maker_fill_prob) * slip_t
        else:
            slip_usd = slip_m

    maker_rate = fees.effective_rate(is_spot=is_spot, is_maker=True, deployer_fee_scale=eff_spec.deployer_fee_scale)
    taker_rate = fees.effective_rate(is_spot=is_spot, is_maker=False, deployer_fee_scale=eff_spec.deployer_fee_scale)
    if blend_fallback:
        eff_rate = cfg.maker_fill_prob * maker_rate + (1.0 - cfg.maker_fill_prob) * taker_rate
    else:
        eff_rate = maker_rate if is_maker else taker_rate

    fee_usd = fill_ntl * eff_rate * eff_cost_multiplier
    fill_px = q_px + (slip_usd / q_sz if is_buy else -slip_usd / q_sz)
    return SimulatedFill(
        accepted=True,
        reason=reason,
        coin=eff_coin,
        is_buy=bool(is_buy),
        requested_sz=float(sz),
        filled_sz=q_sz,
        fill_ratio=min(1.0, q_sz / float(sz)),
        ref_px=q_px,
        fill_px=max(1e-12, fill_px),
        quantized_px=q_px_str,
        quantized_sz=q_sz_str,
        notional_usd=fill_ntl,
        fee_usd=fee_usd,
        slippage_usd=slip_usd,
        is_maker=is_maker,
        exec_ts_ms=exec_ts,
    )


execute_simulated_order = simulate_order_fill


# ---------------------------------------------------------------------------
# Margin & 2/3 MM Cross vs Isolated Liquidation Evaluator
# ---------------------------------------------------------------------------


def _parse_finite_float_strict(val: Any, field_name: str, *, default: Optional[float] = None) -> float:
    if val is None:
        if default is not None:
            return float(default)
        raise ValueError(f"Missing required numeric field {field_name!r}")
    if isinstance(val, bool):
        raise ValueError(f"Boolean not allowed for {field_name!r}: {val!r}")
    try:
        out = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Non-numeric field {field_name!r}: {val!r}") from exc
    if not math.isfinite(out):
        raise ValueError(f"Non-finite field {field_name!r}: {val!r}")
    return out


def _parse_positive_int_strict(val: Any, field_name: str, *, default: Optional[int] = None) -> int:
    if val is None:
        if default is not None:
            return int(default)
        raise ValueError(f"Missing required integer field {field_name!r}")
    if isinstance(val, bool):
        raise ValueError(f"Boolean not allowed for {field_name!r}: {val!r}")
    if isinstance(val, float) and (not math.isfinite(val) or not val.is_integer()):
        raise ValueError(f"Non-integer float for {field_name!r}: {val!r}")
    if isinstance(val, str):
        s = val.strip()
        try:
            f = float(s)
        except ValueError as exc:
            raise ValueError(f"Non-integer string for {field_name!r}: {val!r}") from exc
        if not math.isfinite(f) or not f.is_integer():
            raise ValueError(f"Non-integer value for {field_name!r}: {val!r}")
        out = int(f)
    else:
        try:
            out = int(val)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid integer for {field_name!r}: {val!r}") from exc
    if out < 1:
        raise ValueError(f"{field_name!r} must be >= 1, got {out}")
    return out


def evaluate_liquidation_state(
    *,
    clearinghouse_state: Mapping[str, Any],
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, AssetSpec]] = None,
) -> dict[str, Any]:
    """Evaluate Hyperliquid Zone 1/2/3 cross and isolated 2/3 MM liquidation state (fail-closed)."""
    if not isinstance(clearinghouse_state, Mapping):
        raise ValueError("clearinghouse_state must be a Mapping")
    raw_ms = clearinghouse_state.get("marginSummary")
    if raw_ms is not None:
        if not isinstance(raw_ms, Mapping):
            raise ValueError("marginSummary must be a Mapping")
        for ms_key in ("accountValue", "totalMarginUsed", "totalNtlPos", "totalRawUsd"):
            if ms_key in raw_ms and raw_ms[ms_key] is not None:
                _parse_finite_float_strict(raw_ms[ms_key], f"marginSummary.{ms_key}")
    raw_cms = clearinghouse_state.get("crossMarginSummary")
    if raw_cms is not None and not isinstance(raw_cms, Mapping):
        raise ValueError("crossMarginSummary must be a Mapping")
    has_cross_summary = isinstance(raw_cms, Mapping)
    cross_summary = raw_cms or raw_ms or {}
    if not isinstance(cross_summary, Mapping):
        raise ValueError("crossMarginSummary/marginSummary must be a Mapping")
    raw_av = cross_summary.get("accountValue", 0.0)
    cross_eq = _parse_finite_float_strict(raw_av, "accountValue")
    reported_cross_mm = _parse_finite_float_strict(
        clearinghouse_state.get("crossMaintenanceMarginUsed", 0.0),
        "crossMaintenanceMarginUsed",
    )

    raw_positions = clearinghouse_state.get("assetPositions") or []
    if not isinstance(raw_positions, Sequence) or isinstance(raw_positions, (str, bytes)):
        raise ValueError("assetPositions must be a Sequence")
    cross_positions: list[dict[str, Any]] = []
    iso_positions: list[dict[str, Any]] = []

    cross_mm_calc = 0.0
    iso_margin_deduct = 0.0
    for wrapper in raw_positions:
        if not isinstance(wrapper, Mapping):
            raise ValueError("assetPositions entry must be a Mapping")
        pos = wrapper.get("position", wrapper)
        if not isinstance(pos, Mapping):
            raise ValueError("assetPositions.position must be a Mapping")
        if not pos:
            continue
        coin = str(pos.get("coin", ""))
        szi = _parse_finite_float_strict(pos.get("szi", 0.0), f"{coin}.szi")
        if abs(szi) <= 0.0:
            continue
        pos_val = abs(_parse_finite_float_strict(pos.get("positionValue", 0.0), f"{coin}.positionValue"))
        lev = pos.get("leverage") or {}
        if not isinstance(lev, Mapping):
            raise ValueError(f"{coin}.leverage must be a Mapping")
        lev_type = str(lev.get("type", "cross")).lower()
        raw_max_lev = pos.get("maxLeverage", lev.get("value", 20))
        max_lev = _parse_positive_int_strict(
            raw_max_lev if raw_max_lev is not None else 20,
            f"{coin}.maxLeverage",
        )

        if specs is not None:
            try:
                _, tbl = _resolve_spec_and_table(coin, specs)
                mm_i = tbl.maintenance_margin(pos_val)
            except Exception:
                mm_i = pos_val / (2.0 * max(1, max_lev))
        else:
            mm_i = pos_val / (2.0 * max(1, max_lev))

        if lev_type == "isolated":
            if "rawUsd" in lev:
                raw_usd = _parse_finite_float_strict(lev["rawUsd"], f"{coin}.leverage.rawUsd")
                signed_val = pos_val if szi >= 0.0 else -pos_val
                iso_eq = raw_usd + signed_val
            else:
                iso_eq = _parse_finite_float_strict(pos.get("marginUsed", 0.0), f"{coin}.marginUsed")
            if pos.get("marginUsed") is not None:
                iso_margin_deduct += max(0.0, _parse_finite_float_strict(pos.get("marginUsed"), f"{coin}.marginUsed"))
            elif iso_eq > 0.0:
                iso_margin_deduct += iso_eq
            iso_backstop = (2.0 / 3.0) * mm_i
            iso_positions.append(
                {
                    "coin": coin,
                    "szi": szi,
                    "position_value": pos_val,
                    "isolated_equity_usd": iso_eq,
                    "maintenance_margin_usd": mm_i,
                    "backstop_margin_usd": iso_backstop,
                    "book_liquidated": bool(mm_i > 0.0 and iso_eq < mm_i),
                    "backstop_liquidated": bool(mm_i > 0.0 and iso_eq < iso_backstop),
                }
            )
        else:
            cross_positions.append(dict(pos))
            cross_mm_calc += mm_i

    if not has_cross_summary and iso_margin_deduct > 0.0:
        cross_eq = max(0.0, cross_eq - iso_margin_deduct)

    cross_mm = max(cross_mm_calc, reported_cross_mm)
    cross_backstop = (2.0 / 3.0) * cross_mm

    cross_book_liq = bool(cross_mm > 0.0 and cross_eq < cross_mm)
    cross_backstop_liq = bool(cross_mm > 0.0 and cross_eq < cross_backstop)
    seizes_all_cross = bool(cross_backstop_liq and len(cross_positions) > 0)

    liq_iso_coins = [p["coin"] for p in iso_positions if p["book_liquidated"] or p["backstop_liquidated"]]
    iso_backstop_hit = any(p["backstop_liquidated"] for p in iso_positions)
    isolated_liquidated = len(liq_iso_coins) > 0

    return {
        "book_liquidation": bool(cross_book_liq or isolated_liquidated),
        "backstop_liquidation": bool(cross_backstop_liq or iso_backstop_hit),
        "backstop_liquidated": bool(cross_backstop_liq or iso_backstop_hit),
        "seizes_all_cross": seizes_all_cross,
        "cross_liquidated": bool(cross_book_liq),
        "isolated_liquidated": isolated_liquidated,
        "liquidated_isolated_coins": liq_iso_coins,
        "remaining_cross_positions": [] if seizes_all_cross else cross_positions,
        "remaining_cross_equity_usd": 0.0 if seizes_all_cross else cross_eq,
        "cross_equity_usd": cross_eq,
        "cross_maintenance_margin_usd": cross_mm,
        "cross_backstop_margin_usd": cross_backstop,
    }


simulate_margin_liquidation = evaluate_liquidation_state
check_margin_and_liquidation = evaluate_liquidation_state
evaluate_liquidation = evaluate_liquidation_state


# ---------------------------------------------------------------------------
# Pair / Multi-Leg Trade Simulator
# ---------------------------------------------------------------------------


def simulate_pair_trade(
    panel: Mapping[str, Sequence[Any]],
    legs: Sequence[str],
    weights: Sequence[float],
    entry_idx: int,
    exit_idx: int,
    notional_usd: float,
    *,
    order_type: Optional[str] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, AssetSpec]] = None,
    latency_ms: Optional[int] = None,
    delay_bars: Optional[int] = None,
    initial_equity_usd: Optional[float] = None,
    leverage: Optional[float] = None,
    margin_mode: Optional[Literal["cross", "isolated"]] = None,
    cost_multiplier: Optional[float] = None,
    config: Optional[BacktestConfig] = None,
    sleeve_id: str = "manual",
    pair_id: Optional[str] = None,
    trade_id: Optional[str] = None,
) -> BacktestTradeRecord:
    """Simulate a causal 1-leg or multi-leg trade from signal bar entry_idx to exit_idx."""
    base_cfg = config or BacktestConfig()
    eff_delay_bars = int(delay_bars) if delay_bars is not None else base_cfg.delay_bars
    eff_latency_ms = int(latency_ms) if latency_ms is not None else base_cfg.latency_ms
    eff_order_type = str(order_type) if order_type is not None else base_cfg.default_order_type
    eff_margin_mode: Literal["cross", "isolated"] = (
        margin_mode if margin_mode is not None else base_cfg.margin_mode
    )
    eff_cost_multiplier = (
        float(cost_multiplier) if cost_multiplier is not None else base_cfg.cost_multiplier
    )
    if eff_margin_mode not in ("cross", "isolated"):
        raise ValueError(f"Unsupported margin_mode: {eff_margin_mode!r}")

    cfg = replace(
        base_cfg,
        delay_bars=eff_delay_bars,
        latency_ms=eff_latency_ms,
        default_order_type=eff_order_type,
        margin_mode=eff_margin_mode,
        cost_multiplier=eff_cost_multiplier,
    )
    if len(legs) < 1 or len(legs) != len(weights):
        raise ValueError("simulate_pair_trade requires len(legs) == len(weights) >= 1")
    if not math.isfinite(notional_usd) or notional_usd <= 0.0:
        raise ValueError(f"notional_usd must be finite and > 0, got {notional_usd!r}")

    eff_pair_id = pair_id or "-".join(legs)
    eff_trade_id = trade_id or f"{sleeve_id}:{eff_pair_id}:{entry_idx}"
    aligned = _coerce_and_align_panel(panel, legs)
    if not aligned:
        return BacktestTradeRecord(
            trade_id=eff_trade_id, sleeve_id=sleeve_id, pair_id=eff_pair_id,
            entry_ts_ms=0, exit_ts_ms=0, gross_pnl_usd=0.0, fee_usd=0.0,
            funding_usd=0.0, slippage_usd=0.0, net_pnl_usd=0.0, notional_usd=0.0,
            max_adverse_excursion_usd=0.0, exit_reason="REJECT_EMPTY_PANEL",
        )

    n_bars = len(aligned[legs[0]])
    bar_dur_ms = (aligned[legs[0]][1].ts_ms - aligned[legs[0]][0].ts_ms) if n_bars >= 2 else _HOUR_MS
    bar_dur_ms = max(1, int(bar_dur_ms))
    extra_bars = max(0, eff_latency_ms) // bar_dur_ms
    rem_ms = max(0, eff_latency_ms) % bar_dur_ms

    exec_entry_idx = int(entry_idx) + eff_delay_bars + extra_bars
    exec_exit_idx = min(n_bars - 1, int(exit_idx) + eff_delay_bars + extra_bars)
    if entry_idx < 0 or exec_entry_idx >= n_bars or exec_exit_idx <= exec_entry_idx:
        raise ValueError(
            f"Out-of-bounds causal execution indices: entry={entry_idx}->{exec_entry_idx}, exit={exit_idx}->{exec_exit_idx}, n_bars={n_bars}"
        )

    l1_w = math.fsum(abs(float(w)) for w in weights)
    if l1_w <= _EPS:
        raise ValueError("weights L1 norm must be > 0")
    norm_w = [float(w) / l1_w for w in weights]

    fees = _resolve_fee_schedule(fee_schedule, specs)
    spec_tables = [_resolve_spec_and_table(c, specs) for c in legs]
    entry_bars = [aligned[c][exec_entry_idx] for c in legs]
    entry_ts_ms = entry_bars[0].ts_ms + rem_ms

    # Asset eligibility checks (isDelisted, onlyIsolated)
    for c, (sp, _) in zip(legs, spec_tables):
        if sp.is_delisted:
            return BacktestTradeRecord(
                trade_id=eff_trade_id, sleeve_id=sleeve_id, pair_id=eff_pair_id,
                entry_ts_ms=entry_ts_ms, exit_ts_ms=entry_ts_ms,
                gross_pnl_usd=0.0, fee_usd=0.0, funding_usd=0.0, slippage_usd=0.0,
                net_pnl_usd=0.0, notional_usd=0.0, max_adverse_excursion_usd=0.0,
                exit_reason=f"REJECT_ASSET_DELISTED:{c}",
            )
        if sp.only_isolated and eff_margin_mode == "cross":
            return BacktestTradeRecord(
                trade_id=eff_trade_id, sleeve_id=sleeve_id, pair_id=eff_pair_id,
                entry_ts_ms=entry_ts_ms, exit_ts_ms=entry_ts_ms,
                gross_pnl_usd=0.0, fee_usd=0.0, funding_usd=0.0, slippage_usd=0.0,
                net_pnl_usd=0.0, notional_usd=0.0, max_adverse_excursion_usd=0.0,
                exit_reason=f"REJECT_ONLY_ISOLATED:{c}",
            )

    # Simulate entry fills per leg
    entry_fills: list[SimulatedFill] = []
    for c, w_i, (sp, _), eb in zip(legs, norm_w, spec_tables, entry_bars):
        if abs(w_i) <= _EPS:
            continue
        leg_ntl = float(notional_usd) * abs(w_i)
        is_buy = w_i > 0.0
        req_sz = leg_ntl / eb.close
        fill = simulate_order_fill(
            coin=c, spec=sp, is_buy=is_buy, px=eb.close, sz=req_sz, bar=eb,
            signal_bar_idx=entry_idx, latency_bars=eff_delay_bars, latency_ms=eff_latency_ms,
            bar_duration_ms=bar_dur_ms, order_type=eff_order_type, reduce_only=False,
            fee_schedule=fees, config=cfg, cost_multiplier=eff_cost_multiplier,
        )
        if not fill.accepted:
            return BacktestTradeRecord(
                trade_id=eff_trade_id, sleeve_id=sleeve_id, pair_id=eff_pair_id,
                entry_ts_ms=entry_ts_ms, exit_ts_ms=entry_ts_ms,
                gross_pnl_usd=0.0, fee_usd=0.0, funding_usd=0.0, slippage_usd=0.0,
                net_pnl_usd=0.0, notional_usd=0.0, max_adverse_excursion_usd=0.0,
                exit_reason=f"REJECT_{fill.reason}",
            )
        entry_fills.append(fill)

    if not entry_fills:
        return BacktestTradeRecord(
            trade_id=eff_trade_id, sleeve_id=sleeve_id, pair_id=eff_pair_id,
            entry_ts_ms=entry_ts_ms, exit_ts_ms=entry_ts_ms,
            gross_pnl_usd=0.0, fee_usd=0.0, funding_usd=0.0, slippage_usd=0.0,
            net_pnl_usd=0.0, notional_usd=0.0, max_adverse_excursion_usd=0.0,
            exit_reason="REJECT_ZERO_FILLS",
        )

    # Optional match_min hedge synchronization (default "independent" keeps realistic partial-fill tail)
    signed_szs: list[float] = []
    entry_ref_pxs: list[float] = []
    leg_entry_fees: list[float] = []
    leg_entry_slips: list[float] = []
    active_indices = [idx for idx, w_i in enumerate(norm_w) if abs(w_i) > _EPS]

    if cfg.hedge_imbalance_mode == "match_min" and len(entry_fills) >= 2:
        min_ratio = min(f.fill_ratio for f in entry_fills)
        for idx_f, fill in enumerate(entry_fills):
            orig_i = active_indices[idx_f]
            sp_k, _ = spec_tables[orig_i]
            raw_adj_sz = fill.filled_sz * (min_ratio / max(_EPS, fill.fill_ratio))
            adj_sz = float(quantize_size(raw_adj_sz, sp_k.sz_decimals))
            if adj_sz <= 0.0:
                return BacktestTradeRecord(
                    trade_id=eff_trade_id, sleeve_id=sleeve_id, pair_id=eff_pair_id,
                    entry_ts_ms=entry_ts_ms, exit_ts_ms=entry_ts_ms,
                    gross_pnl_usd=0.0, fee_usd=0.0, funding_usd=0.0, slippage_usd=0.0,
                    net_pnl_usd=0.0, notional_usd=0.0, max_adverse_excursion_usd=0.0,
                    exit_reason="REJECT_ZERO_MATCH_MIN_SIZE",
                )
            scale = adj_sz / max(_EPS, fill.filled_sz)
            signed_szs.append(adj_sz if fill.is_buy else -adj_sz)
            entry_ref_pxs.append(fill.ref_px)
            leg_entry_fees.append(fill.fee_usd * scale)
            leg_entry_slips.append(fill.slippage_usd * scale)
    else:
        for fill in entry_fills:
            signed_szs.append(fill.filled_sz if fill.is_buy else -fill.filled_sz)
            entry_ref_pxs.append(fill.ref_px)
            leg_entry_fees.append(fill.fee_usd)
            leg_entry_slips.append(fill.slippage_usd)

    entry_notional = math.fsum(abs(signed_szs[k]) * entry_ref_pxs[k] for k in range(len(active_indices)))
    total_entry_fee = math.fsum(leg_entry_fees)
    total_entry_slip = math.fsum(leg_entry_slips)

    if initial_equity_usd is not None:
        eq_0 = float(initial_equity_usd)
    elif leverage is not None and leverage > 0.0:
        eq_0 = entry_notional / float(leverage)
    else:
        eq_0 = max(10_000.0, entry_notional * 5.0)

    n_active = len(active_indices)
    leg_open = [True] * n_active
    leg_gross_pnl = [0.0] * n_active
    leg_exit_fee = [0.0] * n_active
    leg_exit_slip = [0.0] * n_active
    leg_funding = [0.0] * n_active
    leg_forfeiture = [0.0] * n_active
    leg_absorption = [0.0] * n_active
    last_funding_hour_bkt: int = entry_bars[0].ts_ms // _HOUR_MS

    # Allocate isolated equity proportional to required IM per leg
    if eff_margin_mode == "isolated":
        ims = []
        for k, orig_i in enumerate(active_indices):
            _, tbl = spec_tables[orig_i]
            ntl_k = abs(signed_szs[k]) * entry_ref_pxs[k]
            max_lev_k = max(1, tbl.max_leverage_for_notional(ntl_k))
            ims.append(ntl_k / float(max_lev_k))
        tot_im = max(_EPS, math.fsum(ims))
        leg_eq_0 = [eq_0 * (im_k / tot_im) for im_k in ims]
    else:
        leg_eq_0 = [eq_0 / max(1, n_active)] * n_active

    mae_usd = 0.0
    exit_reason = "TIME_EXIT"
    actual_exit_ts_ms = aligned[legs[0]][exec_exit_idx].ts_ms + rem_ms
    forfeiture_cost = 0.0
    backstop_absorption_adj = 0.0

    def _close_leg_at_bar(k: int, bar_idx: int, *, force_taker: bool = False) -> None:
        orig_i = active_indices[k]
        coin = legs[orig_i]
        sp, _ = spec_tables[orig_i]
        bar = aligned[coin][bar_idx]
        sz_k = signed_szs[k]
        abs_sz = abs(sz_k)
        is_buy_exit = sz_k < 0.0
        o_type = "Ioc" if force_taker else eff_order_type
        exit_fill = simulate_order_fill(
            coin=coin, spec=sp, is_buy=is_buy_exit, px=bar.close, sz=abs_sz, bar=bar,
            signal_bar_idx=bar_idx, latency_bars=1, latency_ms=0, bar_duration_ms=bar_dur_ms,
            order_type=o_type, reduce_only=True, position_abs_sz=abs_sz,
            fee_schedule=fees, config=cfg, cost_multiplier=eff_cost_multiplier,
        )
        exit_px = exit_fill.ref_px if exit_fill.accepted and exit_fill.ref_px > 0.0 else float(quantize_price(bar.close, sp.sz_decimals, is_spot=(sp.market_type == "spot")))
        if not exit_fill.accepted:
            is_spot_k = sp.market_type == "spot"
            is_maker_k = (not force_taker) and (o_type.lower() == "alo")
            if exit_fill.reason == "BELOW_MIN_NOTIONAL" and cfg.maker_fill_prob < 1.0 and not cfg.maker_fallback_to_taker:
                is_maker_k = False
            rate_k = fees.effective_rate(is_spot=is_spot_k, is_maker=is_maker_k, deployer_fee_scale=sp.deployer_fee_scale)
            exit_ntl = abs_sz * exit_px
            leg_exit_fee[k] = exit_ntl * rate_k * eff_cost_multiplier
            ok_s, _, s_fallback = _compute_bar_slippage_and_check(
                bar, exit_ntl, is_buy=is_buy_exit, is_maker=is_maker_k,
                latency_ms=0, bar_duration_ms=bar_dur_ms, config=cfg, cost_multiplier=eff_cost_multiplier,
            )
            if not ok_s:
                s_fallback = _compute_dead_bar_exit_slippage(
                    bar, exit_ntl, config=cfg, cost_multiplier=eff_cost_multiplier
                )
            leg_exit_slip[k] = s_fallback
        elif exit_fill.filled_sz < abs_sz - 1e-12:
            # Close remaining maker-unfilled exit inventory via taker so 100% of position closes
            rem_sz = abs_sz - exit_fill.filled_sz
            rem_fill = simulate_order_fill(
                coin=coin, spec=sp, is_buy=is_buy_exit, px=bar.close, sz=rem_sz, bar=bar,
                signal_bar_idx=bar_idx, latency_bars=1, latency_ms=0, bar_duration_ms=bar_dur_ms,
                order_type="Ioc", reduce_only=True, position_abs_sz=rem_sz,
                fee_schedule=fees, config=cfg, cost_multiplier=eff_cost_multiplier,
            )
            if rem_fill.accepted:
                leg_exit_fee[k] = exit_fill.fee_usd + rem_fill.fee_usd
                leg_exit_slip[k] = exit_fill.slippage_usd + rem_fill.slippage_usd
            else:
                is_spot_k = sp.market_type == "spot"
                rate_k = fees.effective_rate(is_spot=is_spot_k, is_maker=False, deployer_fee_scale=sp.deployer_fee_scale)
                rem_ntl = rem_sz * exit_px
                ok_s, _, s_rem = _compute_bar_slippage_and_check(
                    bar, rem_ntl, is_buy=is_buy_exit, is_maker=False,
                    latency_ms=0, bar_duration_ms=bar_dur_ms, config=cfg, cost_multiplier=eff_cost_multiplier,
                )
                if not ok_s:
                    s_rem = _compute_dead_bar_exit_slippage(
                        bar, rem_ntl, config=cfg, cost_multiplier=eff_cost_multiplier
                    )
                leg_exit_fee[k] = exit_fill.fee_usd + rem_ntl * rate_k * eff_cost_multiplier
                leg_exit_slip[k] = exit_fill.slippage_usd + s_rem
        else:
            leg_exit_fee[k] = exit_fill.fee_usd
            leg_exit_slip[k] = exit_fill.slippage_usd
        leg_gross_pnl[k] = sz_k * (exit_px - entry_ref_pxs[k])
        leg_open[k] = False

    # Step bar-by-bar from exec_entry_idx + 1 to exec_exit_idx
    for t in range(exec_entry_idx + 1, exec_exit_idx + 1):
        bar0 = aligned[legs[0]][t]
        hour_bkt = bar0.ts_ms // _HOUR_MS
        settle_funding = hour_bkt > last_funding_hour_bkt
        if settle_funding:
            hours_crossed = hour_bkt - last_funding_hour_bkt
            last_funding_hour_bkt = hour_bkt
            funding_mult = float(max(1, hours_crossed))
        else:
            funding_mult = 0.0

        tot_upnl = 0.0
        tot_mm = 0.0
        for k, orig_i in enumerate(active_indices):
            if not leg_open[k]:
                continue
            coin = legs[orig_i]
            bar = aligned[coin][t]
            _, tbl = spec_tables[orig_i]
            if settle_funding:
                oracle = bar.oracle_px if bar.oracle_px > 0.0 else (bar.mark_px if bar.mark_px > 0.0 else bar.close)
                leg_funding[k] += -signed_szs[k] * oracle * bar.funding_rate * funding_mult
            mark = bar.mark_px if bar.mark_px > 0.0 else bar.close
            tot_upnl += signed_szs[k] * (mark - entry_ref_pxs[k])
            tot_mm += tbl.maintenance_margin(abs(signed_szs[k]) * mark)

        realized_closed_net = math.fsum(
            leg_gross_pnl[k] + leg_absorption[k] - leg_entry_fees[k] - leg_exit_fee[k] + leg_funding[k] - leg_entry_slips[k] - leg_exit_slip[k] - leg_forfeiture[k]
            for k in range(n_active) if not leg_open[k]
        )
        open_costs = math.fsum(
            leg_entry_fees[k] + leg_entry_slips[k] - leg_funding[k]
            for k in range(n_active) if leg_open[k]
        )
        equity_t = eq_0 + tot_upnl + realized_closed_net - open_costs
        mae_usd = max(mae_usd, max(0.0, eq_0 - equity_t))

        if eff_margin_mode == "cross":
            backstop_t = (2.0 / 3.0) * tot_mm
            if tot_mm > 0.0 and equity_t < backstop_t:
                for k in range(n_active):
                    if leg_open[k]:
                        _close_leg_at_bar(k, t, force_taker=True)
                natural_net = math.fsum(leg_gross_pnl) - (total_entry_fee + math.fsum(leg_exit_fee)) + math.fsum(leg_funding) - (total_entry_slip + math.fsum(leg_exit_slip))
                if natural_net > -eq_0:
                    # Backstop forfeits remaining collateral down to -eq_0
                    forfeiture_cost += natural_net - (-eq_0)
                elif natural_net < -eq_0:
                    # Bankruptcy absorption clamps loss at -eq_0
                    backstop_absorption_adj += (-eq_0) - natural_net
                exit_reason = "BACKSTOP_LIQUIDATION_CROSS"
                actual_exit_ts_ms = bar0.ts_ms + rem_ms
                break
            if tot_mm > 0.0 and equity_t < tot_mm:
                for k in range(n_active):
                    if leg_open[k]:
                        _close_leg_at_bar(k, t, force_taker=True)
                natural_net = math.fsum(leg_gross_pnl) - (total_entry_fee + math.fsum(leg_exit_fee)) + math.fsum(leg_funding) - (total_entry_slip + math.fsum(leg_exit_slip))
                if natural_net < -eq_0:
                    # Limited-liability bankruptcy absorption clamp at -eq_0
                    backstop_absorption_adj += (-eq_0) - natural_net
                exit_reason = "BOOK_LIQUIDATION_CROSS"
                actual_exit_ts_ms = bar0.ts_ms + rem_ms
                break
        else:
            # Isolated mode checks each open leg independently
            for k, orig_i in enumerate(active_indices):
                if not leg_open[k]:
                    continue
                coin = legs[orig_i]
                bar = aligned[coin][t]
                _, tbl = spec_tables[orig_i]
                mark = bar.mark_px if bar.mark_px > 0.0 else bar.close
                leg_upnl = signed_szs[k] * (mark - entry_ref_pxs[k])
                leg_eq_t = leg_eq_0[k] + leg_upnl - leg_entry_fees[k] + leg_funding[k] - leg_entry_slips[k]
                leg_mm = tbl.maintenance_margin(abs(signed_szs[k]) * mark)
                if leg_mm > 0.0 and leg_eq_t < (2.0 / 3.0) * leg_mm:
                    _close_leg_at_bar(k, t, force_taker=True)
                    leg_nat = leg_gross_pnl[k] - (leg_entry_fees[k] + leg_exit_fee[k]) + leg_funding[k] - (leg_entry_slips[k] + leg_exit_slip[k])
                    if leg_nat > -leg_eq_0[k]:
                        leg_forfeiture[k] += leg_nat - (-leg_eq_0[k])
                    elif leg_nat < -leg_eq_0[k]:
                        leg_absorption[k] += (-leg_eq_0[k]) - leg_nat
                    exit_reason = "BACKSTOP_LIQUIDATION_ISOLATED"
                elif leg_mm > 0.0 and leg_eq_t < leg_mm:
                    _close_leg_at_bar(k, t, force_taker=True)
                    leg_nat = leg_gross_pnl[k] - (leg_entry_fees[k] + leg_exit_fee[k]) + leg_funding[k] - (leg_entry_slips[k] + leg_exit_slip[k])
                    if leg_nat < -leg_eq_0[k]:
                        leg_absorption[k] += (-leg_eq_0[k]) - leg_nat
                    if exit_reason != "BACKSTOP_LIQUIDATION_ISOLATED":
                        exit_reason = "BOOK_LIQUIDATION_ISOLATED"
            if not any(leg_open):
                actual_exit_ts_ms = bar0.ts_ms + rem_ms
                break

    # Close any legs still open at exec_exit_idx
    closed_at_end = False
    for k in range(n_active):
        if leg_open[k]:
            _close_leg_at_bar(k, exec_exit_idx, force_taker=bool(cfg.force_taker_on_stop))
            closed_at_end = True
            if eff_margin_mode == "isolated":
                leg_nat = leg_gross_pnl[k] - (leg_entry_fees[k] + leg_exit_fee[k]) + leg_funding[k] - (leg_entry_slips[k] + leg_exit_slip[k])
                if leg_nat < -leg_eq_0[k]:
                    leg_absorption[k] += (-leg_eq_0[k]) - leg_nat

    if closed_at_end and eff_margin_mode == "cross":
        natural_net = math.fsum(leg_gross_pnl) - (total_entry_fee + math.fsum(leg_exit_fee)) + math.fsum(leg_funding) - (total_entry_slip + math.fsum(leg_exit_slip))
        if natural_net < -eq_0:
            backstop_absorption_adj += (-eq_0) - natural_net

    gross_pnl = math.fsum(leg_gross_pnl) + backstop_absorption_adj + math.fsum(leg_absorption)
    fee_total = total_entry_fee + math.fsum(leg_exit_fee)
    funding_total = math.fsum(leg_funding)
    slippage_total = total_entry_slip + math.fsum(leg_exit_slip) + forfeiture_cost + math.fsum(leg_forfeiture)
    net_pnl = gross_pnl - fee_total + funding_total - slippage_total

    return BacktestTradeRecord(
        trade_id=eff_trade_id,
        sleeve_id=sleeve_id,
        pair_id=eff_pair_id,
        entry_ts_ms=entry_ts_ms,
        exit_ts_ms=actual_exit_ts_ms,
        gross_pnl_usd=float(gross_pnl),
        fee_usd=float(fee_total),
        funding_usd=float(funding_total),
        slippage_usd=float(slippage_total),
        net_pnl_usd=float(net_pnl),
        notional_usd=float(entry_notional),
        max_adverse_excursion_usd=float(mae_usd),
        exit_reason=exit_reason,
    )


# ---------------------------------------------------------------------------
# Signal & Series Backtest Runners
# ---------------------------------------------------------------------------


def simulate_signals_backtest(
    panel: Mapping[str, Sequence[Any]],
    signals: Sequence[Any],
    *,
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, AssetSpec]] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    notional_usd: float = 1_000.0,
    initial_equity_usd: float = 10_000.0,
    order_type: Optional[str] = None,
    delay_bars: Optional[int] = None,
    latency_ms: Optional[int] = None,
    margin_mode: Optional[Literal["cross", "isolated"]] = None,
    cost_multiplier: Optional[float] = None,
    max_concurrent_positions: Optional[int] = None,
    config: Optional[BacktestConfig] = None,
) -> list[BacktestTradeRecord]:
    """Backtest an emitted sequence of SleeveSignal objects with strict t -> t+delay_bars execution."""
    base_cfg = config if config is not None else BacktestConfig(default_order_type="Alo")
    eff_delay_bars = int(delay_bars) if delay_bars is not None else base_cfg.delay_bars
    eff_latency_ms = int(latency_ms) if latency_ms is not None else base_cfg.latency_ms
    eff_order_type = str(order_type) if order_type is not None else base_cfg.default_order_type
    eff_margin_mode: Literal["cross", "isolated"] = (
        margin_mode if margin_mode is not None else base_cfg.margin_mode
    )
    eff_cost_multiplier = (
        float(cost_multiplier) if cost_multiplier is not None else base_cfg.cost_multiplier
    )
    eff_cfg = replace(
        base_cfg,
        delay_bars=eff_delay_bars,
        latency_ms=eff_latency_ms,
        default_order_type=eff_order_type,
        margin_mode=eff_margin_mode,
        cost_multiplier=eff_cost_multiplier,
    )
    if not panel or not signals:
        return []

    # Group signals by (sleeve_id, pair_id) preserving chronological order
    grouped: dict[tuple[str, str], list[Any]] = {}
    for sig in signals:
        key = (str(sig.sleeve_id), str(sig.pair_id))
        grouped.setdefault(key, []).append(sig)

    records: list[BacktestTradeRecord] = []
    for (sid, pid), sig_list in sorted(grouped.items()):
        sig_list.sort(key=lambda s: int(s.ts_ms))
        legs = tuple(sig_list[0].legs)
        if not legs:
            continue
        eval_legs = legs
        is_single_leg = len(legs) == 1

        aligned = _coerce_and_align_panel(panel, eval_legs)
        if not aligned:
            continue
        n_bars = len(aligned[eval_legs[0]])
        bar_dur_ms = (
            (aligned[eval_legs[0]][1].ts_ms - aligned[eval_legs[0]][0].ts_ms)
            if n_bars >= 2
            else _HOUR_MS
        )
        bar_dur_ms = max(1, int(bar_dur_ms))
        extra_bars = max(0, eff_latency_ms) // bar_dur_ms
        eff_offset = eff_delay_bars + extra_bars
        ts_to_idx = {bar.ts_ms: idx for idx, bar in enumerate(aligned[eval_legs[0]])}

        open_entry_idx: Optional[int] = None
        open_weights: Optional[tuple[float, ...]] = None
        trade_seq = 0

        for sig in sig_list:
            idx = ts_to_idx.get(int(sig.ts_ms))
            if idx is None:
                continue
            raw_w = tuple(float(w) for w in sig.target_weights)
            eff_w = (raw_w[0],) if is_single_leg else raw_w
            is_active = any(abs(w) > _EPS for w in eff_w)

            if open_entry_idx is None:
                if is_active and idx + eff_offset < n_bars - 1:
                    open_entry_idx = idx
                    open_weights = eff_w
            else:
                # Check if closed or flipped direction
                flipped = False
                if is_active and open_weights is not None and len(open_weights) == len(eff_w):
                    dot = math.fsum(a * b for a, b in zip(open_weights, eff_w))
                    flipped = dot < 0.0
                if not is_active or flipped:
                    if idx > open_entry_idx and idx + eff_offset < n_bars:
                        trade_seq += 1
                        rec = simulate_pair_trade(
                            aligned, eval_legs, open_weights or eff_w,
                            entry_idx=open_entry_idx, exit_idx=idx,
                            notional_usd=notional_usd, order_type=eff_order_type,
                            fee_schedule=fee_schedule, specs=specs,
                            latency_ms=eff_latency_ms, delay_bars=eff_delay_bars,
                            initial_equity_usd=initial_equity_usd,
                            margin_mode=eff_margin_mode, cost_multiplier=eff_cost_multiplier,
                            config=eff_cfg, sleeve_id=sid, pair_id=pid,
                            trade_id=f"{sid}:{pid}:{trade_seq}",
                        )
                        records.append(rec)
                        if flipped and idx + eff_offset < n_bars - 1:
                            open_entry_idx = idx
                            open_weights = eff_w
                        else:
                            open_entry_idx = None
                            open_weights = None

        if open_entry_idx is not None and open_weights is not None:
            close_idx = n_bars - 1 - eff_offset
            if close_idx > open_entry_idx:
                trade_seq += 1
                rec = simulate_pair_trade(
                    aligned, eval_legs, open_weights,
                    entry_idx=open_entry_idx, exit_idx=close_idx,
                    notional_usd=notional_usd, order_type=eff_order_type,
                    fee_schedule=fee_schedule, specs=specs,
                    latency_ms=eff_latency_ms, delay_bars=eff_delay_bars,
                    initial_equity_usd=initial_equity_usd,
                    margin_mode=eff_margin_mode, cost_multiplier=eff_cost_multiplier,
                    config=eff_cfg, sleeve_id=sid, pair_id=pid,
                    trade_id=f"{sid}:{pid}:{trade_seq}",
                )
                records.append(rec)

    if max_concurrent_positions is not None and int(max_concurrent_positions) > 0 and records:
        cap = int(max_concurrent_positions)
        records.sort(key=lambda r: (r.entry_ts_ms, r.exit_ts_ms, r.trade_id))
        active_exits: list[int] = []
        capped_records: list[BacktestTradeRecord] = []
        for rec in records:
            active_exits = [ex_ts for ex_ts in active_exits if ex_ts > rec.entry_ts_ms]
            if len(active_exits) < cap:
                capped_records.append(rec)
                active_exits.append(rec.exit_ts_ms)
        return capped_records

    return records


def run_pair_backtest(
    panel: Optional[Mapping[str, Sequence[Any]]] = None,
    *,
    candles_by_coin: Optional[Mapping[str, Sequence[Any]]] = None,
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, AssetSpec]] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    cost_multiplier: Optional[float] = None,
    forced_direction: Optional[Mapping[str, float]] = None,
    notional_usd: float = 1_000.0,
    initial_equity_usd: float = 10_000.0,
    order_type: Optional[str] = None,
    delay_bars: Optional[int] = None,
    latency_ms: Optional[int] = None,
    margin_mode: Optional[Literal["cross", "isolated"]] = None,
    config: Optional[BacktestConfig] = None,
) -> list[BacktestTradeRecord]:
    """Run a full causal pair backtest over a PitBar panel or raw candles dict."""
    base_cfg = config or BacktestConfig()
    eff_delay_bars = int(delay_bars) if delay_bars is not None else base_cfg.delay_bars
    eff_latency_ms = int(latency_ms) if latency_ms is not None else base_cfg.latency_ms
    eff_order_type = str(order_type) if order_type is not None else base_cfg.default_order_type
    eff_margin_mode: Literal["cross", "isolated"] = (
        margin_mode if margin_mode is not None else base_cfg.margin_mode
    )
    eff_cost_multiplier = (
        float(cost_multiplier) if cost_multiplier is not None else base_cfg.cost_multiplier
    )
    eff_cfg = replace(
        base_cfg,
        delay_bars=eff_delay_bars,
        latency_ms=eff_latency_ms,
        default_order_type=eff_order_type,
        margin_mode=eff_margin_mode,
        cost_multiplier=eff_cost_multiplier,
    )
    raw_panel = panel if panel is not None else candles_by_coin
    if not raw_panel:
        return []

    if forced_direction:
        legs = tuple(c for c in forced_direction.keys() if c in raw_panel)
        if len(legs) < 2:
            return []
        aligned = _coerce_and_align_panel(raw_panel, legs)
        if not aligned:
            return []
        n_bars = len(aligned[legs[0]])
        bar_dur_ms = (aligned[legs[0]][1].ts_ms - aligned[legs[0]][0].ts_ms) if n_bars >= 2 else _HOUR_MS
        bar_dur_ms = max(1, int(bar_dur_ms))
        extra_bars = max(0, eff_latency_ms) // bar_dur_ms
        eff_offset = eff_delay_bars + extra_bars
        if n_bars <= eff_offset + 2:
            return []
        raw_w = [float(forced_direction[c]) for c in legs]
        l1 = math.fsum(abs(w) for w in raw_w)
        if l1 <= _EPS:
            return []
        weights = tuple(w / l1 for w in raw_w)

        max_exit = n_bars - 1 - eff_offset
        step = 24
        records: list[BacktestTradeRecord] = []
        seq = 0
        start = 0
        while start < max_exit:
            end = min(max_exit, start + step)
            if end > start:
                seq += 1
                records.append(
                    simulate_pair_trade(
                        aligned, legs, weights, entry_idx=start, exit_idx=end,
                        notional_usd=notional_usd, order_type=eff_order_type,
                        fee_schedule=fee_schedule, specs=specs,
                        latency_ms=eff_latency_ms, delay_bars=eff_delay_bars,
                        initial_equity_usd=initial_equity_usd,
                        margin_mode=eff_margin_mode, cost_multiplier=eff_cost_multiplier,
                        config=eff_cfg, sleeve_id="forced_pair", pair_id="-".join(legs),
                        trade_id=f"forced:{'-'.join(legs)}:{seq}",
                    )
                )
            start = end + 1
        return records

    # Default pair selection (ETH-SOL if present, else first 2 populated coins)
    avail = [c for c in sorted(raw_panel.keys()) if raw_panel.get(c)]
    if len(avail) < 2:
        return []
    if "ETH" in avail and "SOL" in avail:
        legs = ("ETH", "SOL")
    else:
        legs = (avail[0], avail[1])

    aligned = _coerce_and_align_panel(raw_panel, legs)
    if not aligned:
        return []
    n_bars = len(aligned[legs[0]])
    if n_bars < 28:
        return []
    bar_dur_ms = (aligned[legs[0]][1].ts_ms - aligned[legs[0]][0].ts_ms) if n_bars >= 2 else _HOUR_MS
    bar_dur_ms = max(1, int(bar_dur_ms))
    extra_bars = max(0, eff_latency_ms) // bar_dur_ms
    eff_offset = eff_delay_bars + extra_bars

    # Causal rolling 24-bar log-price spread Z-score schedule (independent of cost_multiplier)
    log_a = [math.log(b.close) for b in aligned[legs[0]]]
    log_b = [math.log(b.close) for b in aligned[legs[1]]]
    spread = [a - b for a, b in zip(log_a, log_b)]
    window = 24
    max_exit = n_bars - 1 - eff_offset
    if max_exit <= window:
        return []

    schedule: list[tuple[int, int, tuple[float, float]]] = []
    open_idx: Optional[int] = None
    open_w: Optional[tuple[float, float]] = None
    for t in range(window, max_exit):
        win = spread[t - window + 1 : t + 1]
        mu = math.fsum(win) / window
        var = math.fsum((v - mu) ** 2 for v in win) / (window - 1)
        sd = math.sqrt(max(0.0, var))
        if sd <= 1e-10:
            continue
        z_t = (spread[t] - mu) / sd
        if open_idx is None:
            if abs(z_t) >= 1.25:
                open_idx = t
                open_w = (-0.5, 0.5) if z_t > 0.0 else (0.5, -0.5)
        else:
            held = t - open_idx
            if abs(z_t) <= 0.35 or held >= 24:
                if t > open_idx:
                    schedule.append((open_idx, t, open_w or (-0.5, 0.5)))
                open_idx = None
                open_w = None

    if open_idx is not None and open_w is not None and max_exit > open_idx:
        schedule.append((open_idx, max_exit, open_w))

    records = []
    pair_id = f"{legs[0]}-{legs[1]}"
    for seq, (e_idx, x_idx, w) in enumerate(schedule, start=1):
        rec = simulate_pair_trade(
            aligned, legs, w, entry_idx=e_idx, exit_idx=x_idx,
            notional_usd=notional_usd, order_type=eff_order_type,
            fee_schedule=fee_schedule, specs=specs,
            latency_ms=eff_latency_ms, delay_bars=eff_delay_bars,
            initial_equity_usd=initial_equity_usd,
            margin_mode=eff_margin_mode, cost_multiplier=eff_cost_multiplier,
            config=eff_cfg, sleeve_id="rolling_z_pair", pair_id=pair_id,
            trade_id=f"pair:{pair_id}:{seq}",
        )
        records.append(rec)
    return records


simulate_trades = run_pair_backtest
run_backtest = run_pair_backtest
simulate_series = run_pair_backtest
