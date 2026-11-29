"""Portfolio risk manager, 13 stress-derived controls, circuit breakers & dead-man switch (F-11)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
import threading
from typing import Any, Literal, Mapping, Optional, Sequence

from src.hyperliquid_rv.exchange.specs import AssetSpec, ExchangeSpecsRegistry
from src.hyperliquid_rv.research.backtest_sim import evaluate_liquidation_state


RiskState = Literal["RUNNING", "DEGRADED", "HALTED"]


@dataclass(frozen=True, slots=True)
class RiskCheckResult:
    """Exact 4-field portfolio risk decision contract (PROJECT.md § Interface Contracts #3)."""

    allowed: bool
    state: RiskState
    breaches: tuple[str, ...]
    required_actions: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "state": self.state,
            "breaches": list(self.breaches),
            "required_actions": list(self.required_actions),
        }


@dataclass(frozen=True, slots=True)
class DeadManSwitchCommand:
    """Hyperliquid scheduleCancel action recommendation honoring 10/UTC-day quota."""

    action: Literal["NONE", "ARM", "REFRESH", "DISARM", "CANCEL_NOW"]
    cancel_time_ms: Optional[int]
    reason: str
    utc_day: str
    triggers_used_today: int
    triggers_remaining_today: int


@dataclass(frozen=True, slots=True)
class RiskConfig:
    """Stress-derived portfolio risk limits and hysteresis parameters."""

    max_gross_leverage: float = 3.0
    max_net_fraction: float = 0.25
    max_net_beta_fraction: float = 0.30
    max_pair_fraction: float = 0.60
    max_asset_fraction: float = 0.50
    max_concurrent_pairs: int = 5
    max_cross_pair_corr: float = 0.75
    max_correlated_cluster_fraction: float = 0.75
    cluster_corr_threshold: float = 0.60
    max_funding_bleed_bps_hr: float = 5.0
    max_daily_funding_bleed_bps: float = 120.0
    max_hourly_funding_equity_pct: float = 0.005
    max_margin_utilization: float = 0.85
    default_exchange_leverage: float = 5.0
    min_liq_distance_pct: float = 0.10
    min_mm_buffer_mult: float = 1.5
    min_l2_depth_usd: float = 100.0
    min_depth_to_leg_notional_mult: float = 0.25
    max_spread_blowout_mult: float = 5.0
    max_bbo_spread_bps: float = 50.0
    default_stop_z: float = 3.5
    max_pair_mae_equity_pct: float = 0.10
    degraded_drawdown_pct: float = 0.20
    halt_drawdown_pct: float = 0.25
    recover_drawdown_pct: float = 0.10
    degraded_leverage_scale: float = 0.50
    halt_cooldown_ms: int = 300_000
    min_healthy_recovery_checks: int = 1
    heartbeat_timeout_ms: int = 30_000
    max_clock_skew_ms: int = 5000
    dead_man_window_ms: int = 60_000
    dead_man_refresh_margin_ms: int = 20_000
    max_schedule_cancel_per_day: int = 10
    schedule_cancel_emergency_reserve: int = 2
    halt_on_high_vol: bool = False
    halt_on_corr_breakdown: bool = False

    def __post_init__(self) -> None:
        float_fields = (
            "max_gross_leverage",
            "max_net_fraction",
            "max_net_beta_fraction",
            "max_pair_fraction",
            "max_asset_fraction",
            "max_cross_pair_corr",
            "max_correlated_cluster_fraction",
            "cluster_corr_threshold",
            "max_funding_bleed_bps_hr",
            "max_daily_funding_bleed_bps",
            "max_hourly_funding_equity_pct",
            "max_margin_utilization",
            "default_exchange_leverage",
            "min_liq_distance_pct",
            "min_mm_buffer_mult",
            "min_l2_depth_usd",
            "min_depth_to_leg_notional_mult",
            "max_spread_blowout_mult",
            "max_bbo_spread_bps",
            "default_stop_z",
            "max_pair_mae_equity_pct",
            "degraded_drawdown_pct",
            "halt_drawdown_pct",
            "recover_drawdown_pct",
            "degraded_leverage_scale",
        )
        for fname in float_fields:
            raw_val = getattr(self, fname)
            if isinstance(raw_val, bool):
                raise ValueError(f"RiskConfig.{fname} must be a non-bool finite float >= 0, got {raw_val!r}")
            try:
                val = float(raw_val)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"RiskConfig.{fname} must be finite and >= 0, got {raw_val!r}") from exc
            if not math.isfinite(val) or val < 0.0:
                raise ValueError(f"RiskConfig.{fname} must be finite and >= 0, got {val!r}")

        int_fields = (
            "max_concurrent_pairs",
            "halt_cooldown_ms",
            "min_healthy_recovery_checks",
            "heartbeat_timeout_ms",
            "max_clock_skew_ms",
            "dead_man_window_ms",
            "dead_man_refresh_margin_ms",
            "max_schedule_cancel_per_day",
            "schedule_cancel_emergency_reserve",
        )
        for iname in int_fields:
            ival = getattr(self, iname)
            if isinstance(ival, bool) or not isinstance(ival, int) or ival < 0:
                raise ValueError(f"RiskConfig.{iname} must be a non-negative integer, got {ival!r}")

        if self.degraded_drawdown_pct > self.halt_drawdown_pct:
            raise ValueError("RiskConfig.degraded_drawdown_pct must be <= halt_drawdown_pct")
        if self.dead_man_window_ms < 5000:
            raise ValueError("Hyperliquid scheduleCancel requires dead_man_window_ms >= 5000")
        if self.dead_man_refresh_margin_ms >= self.dead_man_window_ms:
            raise ValueError("RiskConfig.dead_man_refresh_margin_ms must be < dead_man_window_ms")
        if self.max_schedule_cancel_per_day < self.schedule_cancel_emergency_reserve:
            raise ValueError("RiskConfig.max_schedule_cancel_per_day must be >= schedule_cancel_emergency_reserve")

    @classmethod
    def conservative(cls) -> RiskConfig:
        """Strict live-deployment stress defaults (5% degraded / 12% halt drawdown)."""
        return cls(
            max_gross_leverage=2.0,
            max_pair_fraction=0.50,
            max_margin_utilization=0.65,
            min_liq_distance_pct=0.15,
            min_mm_buffer_mult=2.0,
            degraded_drawdown_pct=0.05,
            halt_drawdown_pct=0.12,
            recover_drawdown_pct=0.025,
            min_healthy_recovery_checks=3,
        )


@dataclass(frozen=True, slots=True)
class _NormalizedEntry:
    pair_id: str
    legs: tuple[str, ...]
    leg_notionals_usd: tuple[float, ...]
    gross_notional_usd: float
    net_notional_usd: float
    leverage: float
    max_loss_usd: float
    expected_net_edge_bps: Optional[float]
    stop_z: Optional[float]
    allowed: bool
    reject_reason: str


def _parse_finite_float(val: Any) -> Optional[float]:
    if isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _pair_gross_notional(pinfo: Mapping[str, Any]) -> Optional[float]:
    raw_pg = pinfo.get("gross_notional_usd")
    if raw_pg is not None:
        pg = _parse_finite_float(raw_pg)
        return abs(pg) if pg is not None else None
    leg_ntls = pinfo.get("leg_notionals_usd")
    if isinstance(leg_ntls, Sequence) and not isinstance(leg_ntls, (str, bytes)) and len(leg_ntls) > 0:
        parsed_ntls: list[float] = []
        for x in leg_ntls:
            xf = _parse_finite_float(x)
            if xf is None:
                return None
            parsed_ntls.append(abs(xf))
        return math.fsum(parsed_ntls)
    return 0.0


def _pair_net_notional(pinfo: Mapping[str, Any]) -> Optional[float]:
    raw_pn = pinfo.get("net_notional_usd")
    if raw_pn is not None:
        return _parse_finite_float(raw_pn)
    leg_ntls = pinfo.get("leg_notionals_usd")
    if isinstance(leg_ntls, Sequence) and not isinstance(leg_ntls, (str, bytes)) and len(leg_ntls) > 0:
        parsed_ntls: list[float] = []
        for x in leg_ntls:
            xf = _parse_finite_float(x)
            if xf is None:
                return None
            parsed_ntls.append(xf)
        return math.fsum(parsed_ntls)
    return 0.0


def _parse_pair_legs(pair_id: str) -> tuple[str, ...]:
    raw = str(pair_id or "").strip()
    if not raw:
        return ()
    if raw.upper().startswith("BASKET:"):
        raw = raw.split(":", 1)[1]
    for sep in ("-", "/", "_"):
        if sep in raw:
            parts = tuple(p.strip() for p in raw.split(sep) if p.strip())
            if len(parts) >= 2:
                return parts
    return ()


def _invalid_normalized_entry(pair_id: str, legs: tuple[str, ...], reason: str) -> _NormalizedEntry:
    return _NormalizedEntry(
        pair_id=pair_id,
        legs=legs,
        leg_notionals_usd=(),
        gross_notional_usd=0.0,
        net_notional_usd=0.0,
        leverage=0.0,
        max_loss_usd=0.0,
        expected_net_edge_bps=None,
        stop_z=None,
        allowed=False,
        reject_reason=reason,
    )


def _normalize_entry(
    plan_or_thesis: Any,
    equity_usd: float,
    ref_prices: Optional[Mapping[str, float]] = None,
    fallback_legs: Optional[Sequence[str]] = None,
) -> Optional[_NormalizedEntry]:
    if plan_or_thesis is None:
        return None
    pair_id = str(getattr(plan_or_thesis, "pair_id", "") or "")
    legs = tuple(str(x) for x in (getattr(plan_or_thesis, "legs", ()) or ()))
    if not legs and fallback_legs:
        legs = tuple(str(x).strip() for x in fallback_legs if str(x).strip())
    if not legs:
        legs = _parse_pair_legs(pair_id)

    # AllocationPlan path
    if hasattr(plan_or_thesis, "leg_notionals_usd"):
        if hasattr(plan_or_thesis, "equity_usd"):
            plan_eq = _parse_finite_float(getattr(plan_or_thesis, "equity_usd"))
            if plan_eq is None:
                return _invalid_normalized_entry(pair_id, legs, "NON_FINITE_ENTRY_VALUE:equity_usd")

        plan_allowed = bool(getattr(plan_or_thesis, "allowed", True))
        raw_seq = getattr(plan_or_thesis, "leg_notionals_usd", None)
        if raw_seq is None or isinstance(raw_seq, (str, bytes, Mapping)):
            return _invalid_normalized_entry(pair_id, legs, "INVALID_ALLOCATION_PLAN:INVALID_leg_notionals_usd")
        try:
            raw_seq_iter = list(raw_seq)
        except TypeError:
            return _invalid_normalized_entry(pair_id, legs, "INVALID_ALLOCATION_PLAN:INVALID_leg_notionals_usd")
        raw_ntls_list: list[float] = []
        for x in raw_seq_iter:
            fx = _parse_finite_float(x)
            if fx is None:
                return _invalid_normalized_entry(pair_id, legs, "NON_FINITE_ENTRY_VALUE:leg_notionals_usd")
            raw_ntls_list.append(fx)
        raw_ntls = tuple(raw_ntls_list)
        if not plan_allowed:
            raw_lev_rej = _parse_finite_float(getattr(plan_or_thesis, "leverage", 0.0))
            raw_ml_rej = _parse_finite_float(getattr(plan_or_thesis, "max_loss_usd", 0.0))
            gross_rej = math.fsum(abs(x) for x in raw_ntls)
            net_rej = math.fsum(raw_ntls)
            return _NormalizedEntry(
                pair_id=pair_id,
                legs=legs,
                leg_notionals_usd=raw_ntls,
                gross_notional_usd=gross_rej,
                net_notional_usd=net_rej,
                leverage=max(0.0, raw_lev_rej or 0.0),
                max_loss_usd=max(0.0, raw_ml_rej or 0.0),
                expected_net_edge_bps=None,
                stop_z=None,
                allowed=False,
                reject_reason=str(getattr(plan_or_thesis, "reject_reason", "") or ""),
            )
        if plan_allowed and not legs:
            return _invalid_normalized_entry(pair_id, legs, "INVALID_ALLOCATION_PLAN:EMPTY_legs")
        if plan_allowed and not raw_ntls:
            return _invalid_normalized_entry(pair_id, legs, "INVALID_ALLOCATION_PLAN:EMPTY_leg_notionals_usd")
        if legs and (plan_allowed or raw_ntls) and len(legs) != len(raw_ntls):
            return _invalid_normalized_entry(pair_id, legs, "INVALID_ALLOCATION_PLAN:LEG_COUNT_MISMATCH")

        raw_lev = getattr(plan_or_thesis, "leverage", 0.0)
        lev = _parse_finite_float(raw_lev)
        if lev is None or lev < 0.0:
            return _invalid_normalized_entry(pair_id, legs, "NON_FINITE_ENTRY_VALUE:leverage")

        raw_max_loss = getattr(plan_or_thesis, "max_loss_usd", 0.0)
        max_loss = _parse_finite_float(raw_max_loss)
        if max_loss is None or max_loss < 0.0:
            return _invalid_normalized_entry(pair_id, legs, "NON_FINITE_ENTRY_VALUE:max_loss_usd")

        if hasattr(plan_or_thesis, "correlation_penalty"):
            cp = _parse_finite_float(getattr(plan_or_thesis, "correlation_penalty"))
            if cp is None:
                return _invalid_normalized_entry(pair_id, legs, "NON_FINITE_ENTRY_VALUE:correlation_penalty")

        gross = math.fsum(abs(x) for x in raw_ntls)
        if plan_allowed and gross <= 0.0:
            return _invalid_normalized_entry(
                pair_id, legs, "INVALID_ALLOCATION_PLAN:NON_POSITIVE_GROSS_NOTIONAL"
            )
        net = math.fsum(raw_ntls)
        computed_lev = (gross / equity_usd) if (equity_usd > 0.0 and gross > 0.0) else 0.0
        effective_lev = max(lev, computed_lev)
        allowed = bool(getattr(plan_or_thesis, "allowed", True))
        reject_reason = str(getattr(plan_or_thesis, "reject_reason", "") or "")
        return _NormalizedEntry(
            pair_id=pair_id,
            legs=legs,
            leg_notionals_usd=raw_ntls,
            gross_notional_usd=gross,
            net_notional_usd=net,
            leverage=effective_lev,
            max_loss_usd=max_loss,
            expected_net_edge_bps=None,
            stop_z=None,
            allowed=allowed,
            reject_reason=reject_reason,
        )

    # TradeThesis duck-typed path (M4 integration) — strictly fail-closed on missing or invalid fields
    raw_max_exp = getattr(plan_or_thesis, "max_exposure_usd", None)
    if raw_max_exp is None:
        return _invalid_normalized_entry(pair_id, legs, "INVALID_TRADE_THESIS:MISSING_max_exposure_usd")
    max_exp = _parse_finite_float(raw_max_exp)
    if max_exp is None or max_exp <= 0.0:
        return _invalid_normalized_entry(pair_id, legs, "INVALID_TRADE_THESIS:INVALID_max_exposure_usd")

    raw_target_sizes = getattr(plan_or_thesis, "target_sizes", None)
    if raw_target_sizes is None or isinstance(raw_target_sizes, (str, bytes)):
        return _invalid_normalized_entry(pair_id, legs, "INVALID_TRADE_THESIS:MISSING_target_sizes")
    try:
        raw_target_iter = list(raw_target_sizes)
    except TypeError:
        return _invalid_normalized_entry(pair_id, legs, "INVALID_TRADE_THESIS:INVALID_target_sizes")
    target_sizes_list: list[float] = []
    for x in raw_target_iter:
        fx = _parse_finite_float(x)
        if fx is None:
            return _invalid_normalized_entry(pair_id, legs, "NON_FINITE_ENTRY_VALUE:target_sizes")
        target_sizes_list.append(fx)
    target_sizes = tuple(target_sizes_list)
    if not target_sizes:
        return _invalid_normalized_entry(pair_id, legs, "INVALID_TRADE_THESIS:EMPTY_target_sizes")
    if all(abs(sz) <= 0.0 for sz in target_sizes):
        return _invalid_normalized_entry(pair_id, legs, "INVALID_TRADE_THESIS:ZERO_target_sizes")

    raw_stop_z = getattr(plan_or_thesis, "stop_z", None)
    if raw_stop_z is None:
        return _invalid_normalized_entry(pair_id, legs, "INVALID_TRADE_THESIS:MISSING_stop_z")
    stop_z_f = _parse_finite_float(raw_stop_z)
    if stop_z_f is None or abs(stop_z_f) <= 0.0:
        return _invalid_normalized_entry(pair_id, legs, "INVALID_TRADE_THESIS:INVALID_stop_z")
    stop_z = abs(stop_z_f)

    if not legs or len(legs) != len(target_sizes):
        return _invalid_normalized_entry(pair_id, legs, "INVALID_TRADE_THESIS:LEG_COUNT_MISMATCH")

    raw_edge = getattr(plan_or_thesis, "expected_net_edge_bps", None)
    edge_bps: Optional[float] = None
    if raw_edge is not None:
        edge_bps = _parse_finite_float(raw_edge)
        if edge_bps is None:
            return _invalid_normalized_entry(pair_id, legs, "NON_FINITE_ENTRY_VALUE:expected_net_edge_bps")
        if edge_bps <= 0.0:
            return _invalid_normalized_entry(pair_id, legs, "INVALID_TRADE_THESIS:NON_POSITIVE_expected_net_edge_bps")

    n_legs = len(legs)
    leg_ntls: tuple[float, ...] = ()
    if ref_prices:
        priced: list[float] = []
        for c, sz in zip(legs, target_sizes):
            if c in ref_prices and ref_prices[c] is not None:
                px_f = _parse_finite_float(ref_prices[c])
                if px_f is None or px_f <= 0.0:
                    return _invalid_normalized_entry(pair_id, legs, f"NON_FINITE_ENTRY_VALUE:ref_prices:{c}")
                priced.append(sz * px_f)
        if len(priced) == n_legs:
            raw_gross = math.fsum(abs(x) for x in priced)
            if raw_gross > 0.0:
                scale = min(1.0, max_exp / raw_gross)
                leg_ntls = tuple(x * scale for x in priced)
    if not leg_ntls:
        nonzero_count = sum(1 for sz in target_sizes if abs(sz) > 0.0)
        per_leg = max_exp / float(max(1, nonzero_count))
        leg_ntls = tuple(
            (per_leg if sz > 0.0 else (-per_leg if sz < 0.0 else 0.0))
            for sz in target_sizes
        )

    gross = math.fsum(abs(x) for x in leg_ntls)
    net = math.fsum(leg_ntls)
    lev = (gross / equity_usd) if equity_usd > 0.0 else 0.0
    return _NormalizedEntry(
        pair_id=pair_id,
        legs=legs,
        leg_notionals_usd=leg_ntls,
        gross_notional_usd=gross,
        net_notional_usd=net,
        leverage=lev,
        max_loss_usd=max(0.0, gross * 0.15),
        expected_net_edge_bps=edge_bps,
        stop_z=stop_z,
        allowed=True,
        reject_reason="",
    )


def _resolve_spec(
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


def _validate_clearinghouse_state_numerics(ch_state: Mapping[str, Any]) -> bool:
    """Validate that numeric fields in a Hyperliquid clearinghouseState payload are finite."""
    for sum_key in ("marginSummary", "crossMarginSummary"):
        if sum_key in ch_state and ch_state[sum_key] is not None:
            summary = ch_state[sum_key]
            if not isinstance(summary, Mapping):
                return False
            for fkey in ("accountValue", "totalMarginUsed", "totalNtlPos", "totalRawUsd"):
                if fkey in summary and _parse_finite_float(summary[fkey]) is None:
                    return False

    if "crossMaintenanceMarginUsed" in ch_state:
        if _parse_finite_float(ch_state["crossMaintenanceMarginUsed"]) is None:
            return False

    if "assetPositions" in ch_state and ch_state["assetPositions"] is not None:
        raw_positions = ch_state["assetPositions"]
        if not isinstance(raw_positions, Sequence) or isinstance(raw_positions, (str, bytes)):
            return False
        for wrapper in raw_positions:
            if not isinstance(wrapper, Mapping):
                return False
            pos = wrapper.get("position", wrapper)
            if not isinstance(pos, Mapping):
                return False
            if pos:
                for pkey in ("szi", "positionValue", "marginUsed", "maxLeverage"):
                    if pkey in pos and pos[pkey] is not None and _parse_finite_float(pos[pkey]) is None:
                        return False
                if "leverage" in pos and pos["leverage"] is not None:
                    lev = pos["leverage"]
                    if not isinstance(lev, Mapping):
                        return False
                    for lkey in ("value", "rawUsd"):
                        if lkey in lev and lev[lkey] is not None and _parse_finite_float(lev[lkey]) is None:
                            return False
    return True


def _utc_day_str(ts_ms: int) -> str:
    return datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")


class RiskManager:
    """13-control portfolio risk engine with stress-derived circuit breakers and scheduleCancel quota."""

    def __init__(self, config: Optional[RiskConfig] = None, **overrides: Any) -> None:
        base = config or RiskConfig()
        if overrides:
            valid_fields = set(RiskConfig.__dataclass_fields__.keys())
            unknown = sorted(k for k in overrides if k not in valid_fields)
            if unknown:
                raise TypeError(f"Unexpected RiskManager keyword argument(s): {', '.join(unknown)}")
            cfg_dict = {f: getattr(base, f) for f in valid_fields}
            cfg_dict.update(overrides)
            if "degraded_drawdown_pct" in overrides and "recover_drawdown_pct" not in overrides:
                cfg_dict["recover_drawdown_pct"] = min(
                    float(cfg_dict["recover_drawdown_pct"]),
                    0.5 * float(cfg_dict["degraded_drawdown_pct"]),
                )
            base = RiskConfig(**cfg_dict)
        self.config: RiskConfig = base
        self._state: RiskState = "RUNNING"
        self._dead_man_active: bool = False
        self._dead_man_reason: str = ""
        self._hard_halt_latched: bool = False
        self._hard_halt_reason: str = ""
        self._halt_ts_ms: Optional[int] = None
        self._halt_needs_ts_anchor: bool = False
        self._last_ts_ms: Optional[int] = None
        self._healthy_recovery_streak: int = 0
        self._schedule_cancel_counts: dict[str, int] = {}
        self._armed_cancel_until_ms: Optional[int] = None
        self._lock = threading.RLock()

    @property
    def state(self) -> RiskState:
        with self._lock:
            return self._state

    # Expose config fields directly as properties for clean introspection
    def __getattr__(self, name: str) -> Any:
        if name in RiskConfig.__dataclass_fields__:
            return getattr(self.config, name)
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")

    def trigger_dead_man_switch(
        self,
        reason: str = "dead_man_switch",
        *,
        now_ms: Optional[int] = None,
    ) -> RiskCheckResult:
        with self._lock:
            self._dead_man_active = True
            self._dead_man_reason = str(reason or "dead_man_switch")
            self._state = "HALTED"
            self._healthy_recovery_streak = 0
            if now_ms is not None:
                self._halt_ts_ms = int(now_ms)
                self._halt_needs_ts_anchor = False
            else:
                self._halt_needs_ts_anchor = self._halt_ts_ms is None
            return RiskCheckResult(
                allowed=False,
                state="HALTED",
                breaches=(f"DEAD_MAN_SWITCH:{self._dead_man_reason}",),
                required_actions=("CANCEL_ALL_OPEN_ORDERS", "FLATTEN_POSITIONS", "HALT_NEW_ENTRIES"),
            )

    def clear_dead_man_switch(self, *, operator_ack: bool = False, reason: str = "") -> RiskCheckResult:
        if not operator_ack:
            raise ValueError("Clearing dead-man switch requires explicit operator_ack=True")
        _ = reason
        with self._lock:
            self._dead_man_active = False
            self._dead_man_reason = ""
            if not self._hard_halt_latched:
                self._state = "RUNNING"
                self._halt_ts_ms = None
                self._halt_needs_ts_anchor = False
            return RiskCheckResult(
                allowed=(self._state != "HALTED"),
                state=self._state,
                breaches=() if self._state != "HALTED" else (f"HARD_HALT_LATCHED:{self._hard_halt_reason}",),
                required_actions=(),
            )

    reset_dead_man_switch = clear_dead_man_switch

    def reset_circuit_breaker(self, *, operator_ack: bool = False, reason: str = "") -> RiskCheckResult:
        if not operator_ack:
            raise ValueError("Resetting latched circuit breaker requires explicit operator_ack=True")
        _ = reason
        with self._lock:
            self._dead_man_active = False
            self._dead_man_reason = ""
            self._hard_halt_latched = False
            self._hard_halt_reason = ""
            self._halt_ts_ms = None
            self._halt_needs_ts_anchor = False
            self._last_ts_ms = None
            self._healthy_recovery_streak = 0
            self._state = "RUNNING"
            return RiskCheckResult(allowed=True, state="RUNNING", breaches=(), required_actions=())

    def recommend_schedule_cancel(
        self,
        now_ms: int,
        *,
        has_open_orders: bool,
        is_halted: Optional[bool] = None,
    ) -> DeadManSwitchCommand:
        """Recommend Hyperliquid scheduleCancel action obeying 10/UTC-day quota & >=5000ms window."""
        with self._lock:
            return self._recommend_schedule_cancel_unlocked(
                now_ms, has_open_orders=has_open_orders, is_halted=is_halted
            )

    def _recommend_schedule_cancel_unlocked(
        self,
        now_ms: int,
        *,
        has_open_orders: bool,
        is_halted: Optional[bool] = None,
    ) -> DeadManSwitchCommand:
        now_i = int(now_ms)
        day = _utc_day_str(now_i)
        used = int(self._schedule_cancel_counts.get(day, 0))
        max_day = int(self.config.max_schedule_cancel_per_day)
        reserve = int(self.config.schedule_cancel_emergency_reserve)
        remaining = max(0, max_day - used)

        halted = (self._state == "HALTED" or self._dead_man_active) if is_halted is None else bool(is_halted)
        if halted:
            if remaining > 0 and has_open_orders:
                cancel_ts = now_i + max(5000, 5500)
                return DeadManSwitchCommand(
                    action="CANCEL_NOW",
                    cancel_time_ms=cancel_ts,
                    reason="HALTED_EMERGENCY_CANCEL",
                    utc_day=day,
                    triggers_used_today=used,
                    triggers_remaining_today=remaining,
                )
            return DeadManSwitchCommand(
                action="NONE",
                cancel_time_ms=None,
                reason="HALTED_NO_OPEN_ORDERS_OR_QUOTA_EXHAUSTED",
                utc_day=day,
                triggers_used_today=used,
                triggers_remaining_today=remaining,
            )

        if not has_open_orders:
            if self._armed_cancel_until_ms is not None:
                if now_i >= self._armed_cancel_until_ms:
                    self._armed_cancel_until_ms = None
                    return DeadManSwitchCommand(
                        action="NONE",
                        cancel_time_ms=None,
                        reason="NO_OPEN_ORDERS_ALREADY_EXPIRED",
                        utc_day=day,
                        triggers_used_today=used,
                        triggers_remaining_today=remaining,
                    )
                if used < (max_day - reserve):
                    return DeadManSwitchCommand(
                        action="DISARM",
                        cancel_time_ms=None,
                        reason="NO_OPEN_ORDERS_DISARM",
                        utc_day=day,
                        triggers_used_today=used,
                        triggers_remaining_today=remaining,
                    )
            return DeadManSwitchCommand(
                action="NONE",
                cancel_time_ms=None,
                reason="NO_OPEN_ORDERS",
                utc_day=day,
                triggers_used_today=used,
                triggers_remaining_today=remaining,
            )

        # Keep emergency reserve intact during normal ARM/REFRESH cycles
        if used >= max(0, max_day - reserve):
            return DeadManSwitchCommand(
                action="NONE",
                cancel_time_ms=None,
                reason="DAILY_SCHEDULE_CANCEL_QUOTA_RESERVED",
                utc_day=day,
                triggers_used_today=used,
                triggers_remaining_today=remaining,
            )

        target_cancel_ts = now_i + max(5000, int(self.config.dead_man_window_ms))
        if self._armed_cancel_until_ms is None:
            return DeadManSwitchCommand(
                action="ARM",
                cancel_time_ms=target_cancel_ts,
                reason="ARM_DEAD_MAN_WINDOW",
                utc_day=day,
                triggers_used_today=used,
                triggers_remaining_today=remaining,
            )

        time_left = self._armed_cancel_until_ms - now_i
        if time_left <= int(self.config.dead_man_refresh_margin_ms):
            return DeadManSwitchCommand(
                action="REFRESH",
                cancel_time_ms=target_cancel_ts,
                reason="REFRESH_EXPIRING_DEAD_MAN_WINDOW",
                utc_day=day,
                triggers_used_today=used,
                triggers_remaining_today=remaining,
            )

        return DeadManSwitchCommand(
            action="NONE",
            cancel_time_ms=None,
            reason="ARMED_WITHIN_VALID_WINDOW",
            utc_day=day,
            triggers_used_today=used,
            triggers_remaining_today=remaining,
        )

    def record_schedule_cancel_sent(self, now_ms: int, cancel_time_ms: Optional[int]) -> None:
        with self._lock:
            day = _utc_day_str(int(now_ms))
            self._schedule_cancel_counts[day] = int(self._schedule_cancel_counts.get(day, 0)) + 1
            self._armed_cancel_until_ms = int(cancel_time_ms) if cancel_time_ms is not None else None

    def reserve_schedule_cancel(
        self,
        now_ms: int,
        *,
        has_open_orders: bool,
        is_halted: Optional[bool] = None,
    ) -> DeadManSwitchCommand:
        """Atomically recommend and reserve scheduleCancel quota under RLock (eliminates TOCTOU)."""
        with self._lock:
            cmd = self._recommend_schedule_cancel_unlocked(
                now_ms, has_open_orders=has_open_orders, is_halted=is_halted
            )
            if cmd.action != "NONE":
                day = cmd.utc_day
                self._schedule_cancel_counts[day] = int(self._schedule_cancel_counts.get(day, 0)) + 1
                self._armed_cancel_until_ms = cmd.cancel_time_ms
            return cmd

    def evaluate_portfolio(self, portfolio_state: Mapping[str, Any]) -> RiskCheckResult:
        """Evaluate portfolio-level health and risk controls without an entry proposal."""
        with self._lock:
            return self._evaluate(None, portfolio_state)

    def approve_entry(self, plan: Any, portfolio_state: Mapping[str, Any]) -> RiskCheckResult:
        """Evaluate all 13 portfolio risk controls against an AllocationPlan or TradeThesis."""
        with self._lock:
            is_map = isinstance(portfolio_state, Mapping)
            ref_prices = portfolio_state.get("ref_prices") if is_map else None
            fallback_legs = portfolio_state.get("legs") if is_map else None
            raw_eq = portfolio_state.get("equity_usd", getattr(plan, "equity_usd", 0.0)) if is_map else 0.0
            eq_val = _parse_finite_float(raw_eq)
            entry = _normalize_entry(
                plan,
                eq_val if (eq_val is not None and eq_val > 0.0) else 0.0,
                ref_prices=ref_prices if isinstance(ref_prices, Mapping) else None,
                fallback_legs=fallback_legs if isinstance(fallback_legs, Sequence) and not isinstance(fallback_legs, (str, bytes)) else None,
            )
            return self._evaluate(entry, portfolio_state)

    gate_trade_thesis = approve_entry
    approve_thesis = approve_entry

    def _evaluate(
        self,
        entry: Optional[_NormalizedEntry],
        portfolio_state: Mapping[str, Any],
    ) -> RiskCheckResult:
        cfg = self.config
        breaches: list[str] = []
        actions: list[str] = []
        hard_halt_trigger = False
        halt_trigger = False
        degrade_trigger = False

        def _add_action(act: str) -> None:
            if act not in actions:
                actions.append(act)

        def _add_breach(msg: str) -> None:
            if msg not in breaches:
                breaches.append(msg)

        if not isinstance(portfolio_state, Mapping):
            non_map_ts_f = _parse_finite_float(getattr(portfolio_state, "ts_ms", None))
            eff_ts_ms = int(non_map_ts_f) if non_map_ts_f is not None else self._last_ts_ms
            if self._state != "HALTED" or (self._halt_ts_ms is None and not self._halt_needs_ts_anchor):
                if eff_ts_ms is not None:
                    self._halt_ts_ms = eff_ts_ms
                    self._halt_needs_ts_anchor = False
                else:
                    self._halt_needs_ts_anchor = True
            self._state = "HALTED"
            self._healthy_recovery_streak = 0
            return RiskCheckResult(
                allowed=False,
                state="HALTED",
                breaches=("INVALID_PORTFOLIO_STATE",),
                required_actions=("CANCEL_ALL_OPEN_ORDERS", "HALT_NEW_ENTRIES"),
            )

        ts_raw = portfolio_state.get("ts_ms")
        ts_ms: Optional[int] = None
        if ts_raw is not None:
            ts_f = _parse_finite_float(ts_raw)
            if ts_f is None:
                _add_breach("NON_FINITE_RISK_METRIC:ts_ms")
                degrade_trigger = True
            else:
                ts_ms = int(ts_f)
                self._last_ts_ms = ts_ms if self._last_ts_ms is None else max(self._last_ts_ms, ts_ms)
                if self._state == "HALTED" and self._halt_needs_ts_anchor:
                    self._halt_ts_ms = ts_ms
                    self._halt_needs_ts_anchor = False

        # 1. Equity & drawdown sanity
        raw_eq = portfolio_state.get("equity_usd")
        if raw_eq is None and entry is not None:
            raw_eq = getattr(entry, "equity_usd", None)
        eq_f = _parse_finite_float(raw_eq) if raw_eq is not None else 0.0
        eq = eq_f if eq_f is not None else 0.0
        if eq_f is None or eq <= 0.0:
            _add_breach("INVALID_OR_NON_POSITIVE_EQUITY")
            _add_action("CANCEL_ALL_OPEN_ORDERS")
            _add_action("HALT_NEW_ENTRIES")
            eff_ts_ms = ts_ms if ts_ms is not None else self._last_ts_ms
            if self._state != "HALTED" or (self._halt_ts_ms is None and not self._halt_needs_ts_anchor):
                if eff_ts_ms is not None:
                    self._halt_ts_ms = eff_ts_ms
                    self._halt_needs_ts_anchor = False
                else:
                    self._halt_needs_ts_anchor = True
            self._state = "HALTED"
            self._healthy_recovery_streak = 0
            return RiskCheckResult(
                allowed=False,
                state="HALTED",
                breaches=tuple(breaches),
                required_actions=tuple(actions),
            )

        # Upfront fail-closed finite validation across all portfolio_state numeric telemetry
        invalid_scalar_keys: set[str] = set()
        non_negative_keys: frozenset[str] = frozenset(
            {
                "bbo_spread_bps",
                "spread_blowout_mult",
                "l2_depth_usd",
                "min_l2_depth_usd",
                "prior_leverage",
                "prev_leverage",
                "prior_notional_usd",
                "exchange_leverage",
                "drawdown_pct",
                "gross_exposure_usd",
                "margin_used_usd",
                "recent_loss_streak",
            }
        )
        scalar_numeric_keys = (
            "peak_equity_usd",
            "drawdown_pct",
            "prior_equity_usd",
            "gross_exposure_usd",
            "net_exposure_usd",
            "net_beta_usd",
            "margin_used_usd",
            "exchange_leverage",
            "liq_distance_pct",
            "l2_depth_usd",
            "min_l2_depth_usd",
            "spread_blowout_mult",
            "bbo_spread_bps",
            "spread_z",
            "stop_z",
            "expected_funding_bleed_bps_hr",
            "daily_funding_bleed_bps",
            "hourly_funding_usd",
            "cross_pair_corr",
            "max_cross_pair_corr",
            "prior_leverage",
            "prev_leverage",
            "prior_notional_usd",
            "prior_trade_pnl_usd",
            "last_heartbeat_ms",
            "recent_loss_streak",
        )
        for skey in scalar_numeric_keys:
            if skey in portfolio_state and portfolio_state[skey] is not None:
                sval = _parse_finite_float(portfolio_state[skey])
                if sval is None or (skey == "peak_equity_usd" and sval <= 0.0):
                    invalid_scalar_keys.add(skey)
                    _add_breach(f"NON_FINITE_RISK_METRIC:{skey}")
                    degrade_trigger = True
                elif skey in non_negative_keys and sval < 0.0:
                    invalid_scalar_keys.add(skey)
                    _add_breach(
                        "NON_FINITE_RISK_METRIC:drawdown_pct"
                        if skey == "drawdown_pct"
                        else f"INVALID_NEGATIVE_RISK_METRIC:{skey}"
                    )
                    degrade_trigger = True

        # Validate mapping telemetry values
        for map_key in (
            "open_pair_zscores",
            "open_pair_unrealized_pnl",
            "asset_exposures_usd",
            "ref_prices",
            "asset_betas",
            "l2_depths_usd",
        ):
            mval = portfolio_state.get(map_key)
            if isinstance(mval, Mapping):
                for mk, mv in mval.items():
                    if mv is not None:
                        mv_f = _parse_finite_float(mv)
                        if mv_f is None or (map_key == "l2_depths_usd" and mv_f < 0.0):
                            _add_breach(f"NON_FINITE_RISK_METRIC:{map_key}:{mk}")
                            degrade_trigger = True

        raw_open_pairs = portfolio_state.get("open_pairs")
        open_pairs: Mapping[str, Any] = raw_open_pairs if isinstance(raw_open_pairs, Mapping) else {}
        open_pair_numeric_keys = (
            "gross_notional_usd",
            "net_notional_usd",
            "zscore",
            "stop_z",
            "mae_usd",
            "corr",
            "correlation",
            "cross_corr",
            "unrealized_pnl_usd",
            "leverage",
        )
        for pid, pinfo in open_pairs.items():
            if isinstance(pinfo, Mapping):
                for pk in open_pair_numeric_keys:
                    if pk in pinfo and pinfo[pk] is not None and _parse_finite_float(pinfo[pk]) is None:
                        _add_breach(f"NON_FINITE_RISK_METRIC:open_pairs.{pid}.{pk}")
                        degrade_trigger = True
                p_ntls = pinfo.get("leg_notionals_usd")
                if isinstance(p_ntls, Sequence) and not isinstance(p_ntls, (str, bytes)):
                    if any(_parse_finite_float(x) is None for x in p_ntls):
                        _add_breach(f"NON_FINITE_RISK_METRIC:open_pairs.{pid}.leg_notionals_usd")
                        degrade_trigger = True

        raw_peak = portfolio_state.get("peak_equity_usd")
        if raw_peak is not None and "peak_equity_usd" not in invalid_scalar_keys:
            peak_eq = max(eq, float(raw_peak))
        else:
            peak_eq = eq
        if "drawdown_pct" in portfolio_state and portfolio_state["drawdown_pct"] is not None and "drawdown_pct" not in invalid_scalar_keys:
            drawdown_pct = max(0.0, float(portfolio_state["drawdown_pct"]))
        else:
            drawdown_pct = max(0.0, (peak_eq - eq) / peak_eq) if peak_eq > 0.0 else 0.0

        # Explicit upstream halt state
        ext_state = str(portfolio_state.get("state") or "").strip().upper()
        if ext_state == "HALTED":
            _add_breach("EXTERNAL_HALT_STATE")
            halt_trigger = True
            _add_action("HALT_NEW_ENTRIES")
        elif ext_state == "DEGRADED":
            degrade_trigger = True

        # Entry plan validity & effective leverage
        effective_leverage = 0.0
        if entry is not None:
            effective_leverage = max(entry.leverage, (entry.gross_notional_usd / eq) if eq > 0.0 else 0.0)
            if not entry.allowed:
                reason_str = entry.reject_reason or "UNSPECIFIED"
                if reason_str.startswith(("NON_FINITE_", "INVALID_TRADE_THESIS", "INVALID_ALLOCATION_PLAN")):
                    _add_breach(reason_str)
                else:
                    _add_breach(f"PLAN_REJECTED:{reason_str}")
            if entry.expected_net_edge_bps is not None and entry.expected_net_edge_bps <= 0.0:
                _add_breach("NON_POSITIVE_NET_EDGE")

        # 2. Sticky latches & heartbeat timeout
        if self._dead_man_active:
            _add_breach(f"DEAD_MAN_SWITCH:{self._dead_man_reason}")
            halt_trigger = True
            _add_action("CANCEL_ALL_OPEN_ORDERS")
            _add_action("FLATTEN_POSITIONS")
            _add_action("HALT_NEW_ENTRIES")

        if self._hard_halt_latched:
            _add_breach(f"HARD_HALT_LATCHED:{self._hard_halt_reason}")
            halt_trigger = True
            _add_action("CANCEL_ALL_OPEN_ORDERS")
            _add_action("REQUIRE_OPERATOR_RESET")

        last_hb = portfolio_state.get("last_heartbeat_ms")
        if last_hb is not None and ts_ms is not None and "last_heartbeat_ms" not in invalid_scalar_keys:
            if (ts_ms - int(float(last_hb))) > int(cfg.heartbeat_timeout_ms):
                self._dead_man_active = True
                self._dead_man_reason = "HEARTBEAT_TIMEOUT"
                _add_breach("DEAD_MAN_SWITCH:HEARTBEAT_TIMEOUT")
                halt_trigger = True
                _add_action("CANCEL_ALL_OPEN_ORDERS")
                _add_action("FLATTEN_POSITIONS")

        # 3. Control 12 — Exchange / feed outage & DataQualityReport
        if portfolio_state.get("exchange_healthy") is False or portfolio_state.get("ws_connected") is False:
            _add_breach("EXCHANGE_OR_WS_OUTAGE")
            halt_trigger = True
            _add_action("CANCEL_ALL_OPEN_ORDERS")
            _add_action("HALT_NEW_ENTRIES")

        dq = portfolio_state.get("data_quality")
        if dq is not None and not bool(getattr(dq, "is_healthy", True)):
            _add_breach("DATA_QUALITY_UNHEALTHY")
            stale = tuple(getattr(dq, "stale_coins", ()) or ())
            crossed = tuple(getattr(dq, "crossed_books", ()) or ())
            gaps = tuple(getattr(dq, "seq_gaps", ()) or ())
            skew = int(getattr(dq, "max_clock_skew_ms", 0) or 0)
            if stale:
                _add_breach(f"STALE_FEED:{','.join(stale)}")
            if crossed:
                _add_breach(f"CROSSED_BOOK:{','.join(crossed)}")
            if gaps:
                _add_breach(f"SEQ_GAP:{','.join(gaps)}")
            if skew > int(cfg.max_clock_skew_ms):
                _add_breach(f"CLOCK_SKEW:{skew}ms")
            halt_trigger = True
            _add_action("CANCEL_ALL_OPEN_ORDERS")
            _add_action("HALT_NEW_ENTRIES")

        # Open-pairs parsing (never double-count against explicit gross_exposure_usd)
        if portfolio_state.get("gross_exposure_usd") is not None and "gross_exposure_usd" not in invalid_scalar_keys:
            current_gross = max(0.0, float(portfolio_state["gross_exposure_usd"]))
        else:
            current_gross = math.fsum(
                abs(g)
                for v in open_pairs.values()
                if isinstance(v, Mapping)
                for g in (_pair_gross_notional(v),)
                if g is not None
            )
        if portfolio_state.get("net_exposure_usd") is not None and "net_exposure_usd" not in invalid_scalar_keys:
            current_net = float(portfolio_state["net_exposure_usd"])
        else:
            current_net = math.fsum(
                n
                for v in open_pairs.values()
                if isinstance(v, Mapping)
                for n in (_pair_net_notional(v),)
                if n is not None
            )

        # 4. Control 11 — Regime shift
        reg_snap = portfolio_state.get("regime_snapshot")
        raw_regime = ""
        if reg_snap is not None and getattr(reg_snap, "regime_label", None):
            raw_regime = str(reg_snap.regime_label)
        elif portfolio_state.get("regime_label") or portfolio_state.get("regime"):
            raw_regime = str(portfolio_state.get("regime_label") or portfolio_state.get("regime"))
        norm_regime = raw_regime.strip().upper()

        snap_breakdown = bool(getattr(getattr(reg_snap, "correlation", None), "is_breakdown", False))
        snap_jump = bool(getattr(getattr(reg_snap, "bpv", None), "is_jump", False))

        if norm_regime in {"CRISIS_JUMP", "CRISIS", "CRASH_HERDING", "CASCADE"} or snap_jump:
            _add_breach(f"REGIME_CRISIS:{norm_regime or 'CRISIS_JUMP'}")
            halt_trigger = True
            _add_action("HALT_NEW_ENTRIES")
            _add_action("REDUCE_GROSS_EXPOSURE")
        elif norm_regime in {"CORRELATION_BREAKDOWN", "REGIME_SHIFT"} or snap_breakdown:
            _add_breach(f"REGIME_CORRELATION_BREAKDOWN:{norm_regime or 'BREAKDOWN'}")
            if cfg.halt_on_corr_breakdown or current_gross > 0.0:
                halt_trigger = True
            else:
                degrade_trigger = True
            _add_action("BLOCK_NEW_ENTRIES")
            _add_action("REVIEW_OR_EXIT_PAIR")
        elif norm_regime == "HIGH_VOL":
            degrade_trigger = True
            if cfg.halt_on_high_vol:
                _add_breach("REGIME_HIGH_VOL")
                halt_trigger = True
                _add_action("BLOCK_NEW_ENTRIES")

        # 5. Control 9 — Liquidity collapse & spread blowout
        scalar_depth_candidates: list[float] = []
        for k in ("l2_depth_usd", "min_l2_depth_usd"):
            if k in portfolio_state and portfolio_state[k] is not None and k not in invalid_scalar_keys:
                scalar_depth_candidates.append(float(portfolio_state[k]))
        open_portfolio_coins: set[str] = set()
        open_max_leg = 0.0
        for pid, pinfo in open_pairs.items():
            if isinstance(pinfo, Mapping):
                p_legs_raw = pinfo.get("legs")
                if isinstance(p_legs_raw, Sequence) and not isinstance(p_legs_raw, (str, bytes)) and len(p_legs_raw) > 0:
                    open_portfolio_coins.update(str(x) for x in p_legs_raw)
                else:
                    open_portfolio_coins.update(_parse_pair_legs(str(pid)))
                p_ntls = pinfo.get("leg_notionals_usd")
                if isinstance(p_ntls, Sequence) and not isinstance(p_ntls, (str, bytes)):
                    for x in p_ntls:
                        xf = _parse_finite_float(x)
                        if xf is not None:
                            open_max_leg = max(open_max_leg, abs(xf))
        raw_aexp_depth = portfolio_state.get("asset_exposures_usd")
        if isinstance(raw_aexp_depth, Mapping):
            for ak, av in raw_aexp_depth.items():
                af = _parse_finite_float(av)
                if af is not None and abs(af) > 0.0:
                    open_portfolio_coins.add(str(ak))

        portfolio_depth_candidates: list[float] = list(scalar_depth_candidates)
        entry_depth_candidates: list[float] = list(scalar_depth_candidates)
        l2_depths_map = portfolio_state.get("l2_depths_usd")
        if isinstance(l2_depths_map, Mapping):
            port_coins_depth = (
                open_portfolio_coins
                if open_portfolio_coins
                else (set(str(k) for k in l2_depths_map.keys()) if entry is None else set())
            )
            for dc in port_coins_depth:
                if dc in l2_depths_map and l2_depths_map[dc] is not None:
                    df = _parse_finite_float(l2_depths_map[dc])
                    if df is not None and df >= 0.0:
                        portfolio_depth_candidates.append(df)
            if entry is not None:
                for dc in set(entry.legs):
                    if dc in l2_depths_map and l2_depths_map[dc] is not None:
                        df = _parse_finite_float(l2_depths_map[dc])
                        if df is not None and df >= 0.0:
                            entry_depth_candidates.append(df)

        port_obs_depth = min(portfolio_depth_candidates) if portfolio_depth_candidates else None
        entry_obs_depth = min(entry_depth_candidates) if (entry is not None and entry_depth_candidates) else None
        entry_max_leg = max((abs(x) for x in entry.leg_notionals_usd), default=0.0) if entry is not None else 0.0
        portfolio_depth_breach = port_obs_depth is not None and (
            port_obs_depth < cfg.min_l2_depth_usd
            or (open_max_leg > 0.0 and port_obs_depth < open_max_leg * cfg.min_depth_to_leg_notional_mult)
        )
        entry_depth_breach = entry is not None and entry_obs_depth is not None and (
            entry_obs_depth < cfg.min_l2_depth_usd
            or (entry_max_leg > 0.0 and entry_obs_depth < entry_max_leg * cfg.min_depth_to_leg_notional_mult)
        )
        if portfolio_depth_breach:
            assert port_obs_depth is not None
            _add_breach(f"LIQUIDITY_COLLAPSE:{port_obs_depth:.2f}")
            if port_obs_depth < 0.25 * cfg.min_l2_depth_usd and current_gross > 0.0:
                halt_trigger = True
            else:
                degrade_trigger = True
            _add_action("USE_REDUCE_ONLY_PASSIVE_EXITS")
            _add_action("BLOCK_NEW_ENTRIES")
        elif entry_depth_breach:
            assert entry_obs_depth is not None
            _add_breach(f"LIQUIDITY_COLLAPSE:{entry_obs_depth:.2f}")
            _add_action("BLOCK_NEW_ENTRIES")

        blowout = portfolio_state.get("spread_blowout_mult")
        if blowout is not None and "spread_blowout_mult" not in invalid_scalar_keys and float(blowout) >= cfg.max_spread_blowout_mult:
            _add_breach(f"SPREAD_BLOWOUT:{float(blowout):.2f}x")
            degrade_trigger = True
            _add_action("BLOCK_NEW_ENTRIES")

        bbo_bps = portfolio_state.get("bbo_spread_bps")
        if bbo_bps is not None and "bbo_spread_bps" not in invalid_scalar_keys and float(bbo_bps) > cfg.max_bbo_spread_bps:
            _add_breach(f"BBO_SPREAD_WIDE:{float(bbo_bps):.2f}bps")
            degrade_trigger = True
            _add_action("BLOCK_NEW_ENTRIES")

        # 6. Control 10 — Spread divergence stop & MAE stop
        top_stop_z = portfolio_state.get("stop_z")
        if top_stop_z is not None and "stop_z" not in invalid_scalar_keys:
            default_stop = float(top_stop_z)
        else:
            default_stop = entry.stop_z if entry is not None and entry.stop_z is not None else cfg.default_stop_z

        open_pair_zscores = portfolio_state.get("open_pair_zscores")
        z_map: dict[str, float] = {}
        if isinstance(open_pair_zscores, Mapping):
            for pid, zv in open_pair_zscores.items():
                z_f = _parse_finite_float(zv)
                if z_f is not None:
                    z_map[str(pid)] = z_f
        for pid, pinfo in open_pairs.items():
            if not isinstance(pinfo, Mapping):
                continue
            if pinfo.get("zscore") is not None:
                z_f = _parse_finite_float(pinfo["zscore"])
                if z_f is not None:
                    z_map[str(pid)] = z_f
            mae_f = _parse_finite_float(pinfo["mae_usd"]) if pinfo.get("mae_usd") is not None else 0.0
            upnl_f = _parse_finite_float(pinfo["unrealized_pnl_usd"]) if pinfo.get("unrealized_pnl_usd") is not None else 0.0
            eff_adverse = max(abs(mae_f or 0.0), max(0.0, -(upnl_f or 0.0)))
            if eff_adverse >= cfg.max_pair_mae_equity_pct * eq:
                _add_breach(f"MAE_STOP_BREACH:{pid}")
                degrade_trigger = True
                _add_action(f"UNWIND_EXIT_PAIR:{pid}")
                _add_action("CLOSE_REDUCE_ONLY")

        if portfolio_state.get("spread_z") is not None and "spread_z" not in invalid_scalar_keys:
            sz_pid = entry.pair_id if (entry is not None and entry.pair_id and entry.pair_id not in z_map) else "PORTFOLIO"
            if sz_pid not in z_map:
                z_map[sz_pid] = float(portfolio_state["spread_z"])

        for pid, zval in z_map.items():
            pair_stop = default_stop
            if pid in open_pairs and isinstance(open_pairs[pid], Mapping) and open_pairs[pid].get("stop_z") is not None:
                ps_f = _parse_finite_float(open_pairs[pid]["stop_z"])
                if ps_f is not None:
                    pair_stop = ps_f
            if abs(zval) >= abs(pair_stop) > 0.0:
                _add_breach(f"SPREAD_DIVERGENCE_STOP:{pid}")
                degrade_trigger = True
                _add_action(f"UNWIND_EXIT_PAIR:{pid}")
                _add_action("CLOSE_REDUCE_ONLY")

        # 7. Control 8 — Distance-to-liquidation & 2/3 MM cross vs isolated check
        liq_dist = portfolio_state.get("liq_distance_pct")
        if liq_dist is not None and "liq_distance_pct" not in invalid_scalar_keys and float(liq_dist) < cfg.min_liq_distance_pct:
            _add_breach(f"LIQUIDATION_DISTANCE_BREACH:{float(liq_dist):.4f}")
            halt_trigger = True
            _add_action("FLATTEN_REDUCE_ONLY")
            _add_action("CANCEL_ALL_OPEN_ORDERS")

        specs = portfolio_state.get("specs")
        ch_state = portfolio_state.get("clearinghouse_state")
        if "clearinghouse_state" in portfolio_state and ch_state is not None and not isinstance(ch_state, Mapping):
            _add_breach("NON_FINITE_RISK_METRIC:clearinghouse_state")
            degrade_trigger = True
            _add_action("BLOCK_NEW_ENTRIES")
        elif isinstance(ch_state, Mapping):
            if not _validate_clearinghouse_state_numerics(ch_state):
                _add_breach("NON_FINITE_RISK_METRIC:clearinghouse_state")
                degrade_trigger = True
                _add_action("BLOCK_NEW_ENTRIES")
            else:
                try:
                    liq_eval = evaluate_liquidation_state(clearinghouse_state=ch_state, specs=specs)
                except (TypeError, ValueError, AttributeError, LookupError):
                    liq_eval = None
                if not isinstance(liq_eval, Mapping):
                    _add_breach("NON_FINITE_RISK_METRIC:clearinghouse_state")
                    degrade_trigger = True
                    _add_action("BLOCK_NEW_ENTRIES")
                else:
                    cross_mm = _parse_finite_float(liq_eval.get("cross_maintenance_margin_usd", 0.0))
                    cross_eq = _parse_finite_float(liq_eval.get("cross_equity_usd", eq))
                    cross_backstop = _parse_finite_float(liq_eval.get("cross_backstop_margin_usd", 0.0))
                    rem_cross_eq = _parse_finite_float(liq_eval.get("remaining_cross_equity_usd", 0.0))
                    if (
                        cross_mm is None
                        or cross_eq is None
                        or cross_backstop is None
                        or rem_cross_eq is None
                    ):
                        _add_breach("NON_FINITE_RISK_METRIC:clearinghouse_state")
                        degrade_trigger = True
                        _add_action("BLOCK_NEW_ENTRIES")
                    else:
                        if cross_mm > 0.0:
                            if cross_eq < (2.0 / 3.0) * cross_mm:
                                _add_breach("BACKSTOP_LIQUIDATION_BREACH")
                                hard_halt_trigger = True
                                halt_trigger = True
                                _add_action("CANCEL_ALL_OPEN_ORDERS")
                                _add_action("FLATTEN_REDUCE_ONLY")
                            elif cross_eq < cross_mm:
                                _add_breach("BOOK_LIQUIDATION_BREACH")
                                halt_trigger = True
                                _add_action("FLATTEN_REDUCE_ONLY")
                            elif cross_eq < cfg.min_mm_buffer_mult * cross_mm:
                                _add_breach("INSUFFICIENT_MM_BUFFER")
                                degrade_trigger = True
                                _add_action("REDUCE_GROSS_EXPOSURE")
                        if bool(liq_eval.get("isolated_liquidated")):
                            iso_coins = ",".join(str(c) for c in (liq_eval.get("liquidated_isolated_coins") or ()))
                            _add_breach(f"ISOLATED_LIQ_RISK:{iso_coins}")
                            degrade_trigger = True
                            _add_action("CONTAIN_ISOLATED_POSITION")

        # 8. Control 7 — Margin utilization ceiling (per-leg IM using AssetSpec.max_leverage when available)
        if "margin_used_usd" not in invalid_scalar_keys:
            cur_margin_raw = portfolio_state.get("margin_used_usd")
            if cur_margin_raw is None and isinstance(ch_state, Mapping):
                ms = ch_state.get("marginSummary")
                if isinstance(ms, Mapping):
                    cur_margin_raw = ms.get("totalMarginUsed", 0.0)
                elif ms is not None:
                    cur_margin_raw = float("nan")
            cur_margin_f = _parse_finite_float(cur_margin_raw) if cur_margin_raw is not None else 0.0
            if cur_margin_f is None:
                _add_breach("NON_FINITE_RISK_METRIC:margin_used_usd")
                degrade_trigger = True
            else:
                cur_margin = cur_margin_f
                ex_lev_raw = portfolio_state.get("exchange_leverage")
                ex_lev = (
                    max(1.0, float(ex_lev_raw))
                    if (ex_lev_raw is not None and "exchange_leverage" not in invalid_scalar_keys)
                    else max(1.0, float(cfg.default_exchange_leverage))
                )
                inc_im = 0.0
                if entry is not None:
                    if entry.leg_notionals_usd and len(entry.leg_notionals_usd) == len(entry.legs):
                        for coin, ntl_i in zip(entry.legs, entry.leg_notionals_usd):
                            spec = _resolve_spec(specs, coin)
                            leg_lev = (
                                min(ex_lev, float(spec.max_leverage))
                                if (spec is not None and spec.max_leverage > 0)
                                else ex_lev
                            )
                            inc_im += abs(ntl_i) / max(1.0, leg_lev)
                    else:
                        inc_im = entry.gross_notional_usd / ex_lev
                if cur_margin > eq * cfg.max_margin_utilization or (cur_margin + inc_im) > eq * cfg.max_margin_utilization:
                    _add_breach("MARGIN_UTILIZATION_LIMIT")
                    if cur_margin >= eq:
                        halt_trigger = True
                    elif cur_margin > eq * cfg.max_margin_utilization:
                        # Only existing portfolio margin overload degrades state; an unexecuted entry proposal is simply rejected
                        degrade_trigger = True
                    _add_action("REDUCE_MARGIN_UTILIZATION")

        # 9. Control 5 — Cross-pair correlation concentration (evaluated before recovery transition)
        corr_vals: list[float] = []
        for pid, pinfo in open_pairs.items():
            if entry is not None and str(pid) == entry.pair_id:
                continue
            if isinstance(pinfo, Mapping):
                for ck in ("corr", "correlation", "cross_corr"):
                    if pinfo.get(ck) is not None:
                        cf = _parse_finite_float(pinfo[ck])
                        if cf is not None:
                            corr_vals.append(abs(cf))
        for top_ck in ("max_cross_pair_corr", "cross_pair_corr"):
            if portfolio_state.get(top_ck) is not None and top_ck not in invalid_scalar_keys:
                corr_vals.append(abs(float(portfolio_state[top_ck])))
        max_corr = max(corr_vals) if corr_vals else 0.0
        if max_corr > cfg.max_cross_pair_corr:
            _add_breach(f"CROSS_PAIR_CORRELATION_LIMIT:{max_corr:.2f}")

        if len(open_pairs) >= 1:
            cluster_gross = entry.gross_notional_usd if entry is not None else 0.0
            for pid, pinfo in open_pairs.items():
                if (entry is not None and str(pid) == entry.pair_id) or not isinstance(pinfo, Mapping):
                    continue
                raw_c = pinfo.get("corr")
                if raw_c is None:
                    raw_c = pinfo.get("correlation")
                if raw_c is None:
                    raw_c = pinfo.get("cross_corr")
                cf = _parse_finite_float(raw_c) if raw_c is not None else 0.0
                c_val = abs(cf) if cf is not None else 0.0
                if c_val >= cfg.cluster_corr_threshold:
                    pg_f = _pair_gross_notional(pinfo)
                    cluster_gross += abs(pg_f) if pg_f is not None else 0.0
            if cluster_gross > eq * cfg.max_correlated_cluster_fraction + 1e-9:
                _add_breach("CORRELATED_CLUSTER_EXPOSURE_LIMIT")

        # 10. Control 6 — Net 1h & 24h funding bleed budget (evaluated before recovery transition)
        bleed_hr = (
            float(portfolio_state["expected_funding_bleed_bps_hr"])
            if (portfolio_state.get("expected_funding_bleed_bps_hr") is not None and "expected_funding_bleed_bps_hr" not in invalid_scalar_keys)
            else 0.0
        )
        if bleed_hr > cfg.max_funding_bleed_bps_hr:
            _add_breach(f"FUNDING_BLEED_HOURLY_BUDGET:{bleed_hr:.2f}bps_hr")
            degrade_trigger = True
        raw_daily_bleed = portfolio_state.get("daily_funding_bleed_bps")
        if raw_daily_bleed is None:
            daily_bleed = bleed_hr * 24.0
        elif "daily_funding_bleed_bps" not in invalid_scalar_keys:
            daily_bleed = float(raw_daily_bleed)
        else:
            daily_bleed = 0.0
        if daily_bleed > cfg.max_daily_funding_bleed_bps:
            _add_breach(f"FUNDING_BLEED_DAILY_BUDGET:{daily_bleed:.2f}bps_day")
            degrade_trigger = True
        hourly_fund_usd = portfolio_state.get("hourly_funding_usd")
        if hourly_fund_usd is not None and "hourly_funding_usd" not in invalid_scalar_keys and float(hourly_fund_usd) < 0.0:
            if abs(float(hourly_fund_usd)) > eq * cfg.max_hourly_funding_equity_pct:
                _add_breach("FUNDING_BLEED_EQUITY_BUDGET")
                degrade_trigger = True

        # 11. Drawdown state calculation (before scale-dependent exposure caps)
        if drawdown_pct >= cfg.halt_drawdown_pct:
            _add_breach(f"MAX_DRAWDOWN_HALT:{drawdown_pct:.4f}")
            halt_trigger = True
            _add_action("CANCEL_ALL_OPEN_ORDERS")
            _add_action("FLATTEN_REDUCE_ONLY")
        elif drawdown_pct >= cfg.degraded_drawdown_pct:
            degrade_trigger = True
            _add_action("THROTTLE_DEGRADED_RISK")

        if hard_halt_trigger:
            self._hard_halt_latched = True
            self._hard_halt_reason = "BACKSTOP_LIQUIDATION_BREACH"

        # State transition with hysteresis & non-bypassable timestamped cooldown
        next_state: RiskState
        if halt_trigger or hard_halt_trigger or self._dead_man_active or self._hard_halt_latched:
            next_state = "HALTED"
            eff_ts_ms = ts_ms if ts_ms is not None else self._last_ts_ms
            if self._state != "HALTED" or (self._halt_ts_ms is None and not self._halt_needs_ts_anchor):
                if eff_ts_ms is not None:
                    self._halt_ts_ms = eff_ts_ms
                    self._halt_needs_ts_anchor = False
                else:
                    self._halt_needs_ts_anchor = True
            self._healthy_recovery_streak = 0
        elif self._state == "HALTED":
            cooldown_blocked = (
                self._halt_needs_ts_anchor
                or (
                    self._halt_ts_ms is not None
                    and (ts_ms is None or (ts_ms - self._halt_ts_ms) < int(cfg.halt_cooldown_ms))
                )
            )
            if cooldown_blocked or breaches:
                next_state = "HALTED"
                self._healthy_recovery_streak = 0
            elif drawdown_pct > cfg.recover_drawdown_pct or degrade_trigger:
                next_state = "DEGRADED"
                self._healthy_recovery_streak = 0
            else:
                self._healthy_recovery_streak += 1
                if self._healthy_recovery_streak >= int(cfg.min_healthy_recovery_checks):
                    next_state = "RUNNING"
                    self._halt_ts_ms = None
                else:
                    next_state = "DEGRADED"
        elif degrade_trigger:
            next_state = "DEGRADED"
            self._healthy_recovery_streak = 0
        elif self._state == "DEGRADED":
            if drawdown_pct > cfg.recover_drawdown_pct or breaches:
                next_state = "DEGRADED"
                self._healthy_recovery_streak = 0
            else:
                self._healthy_recovery_streak += 1
                if self._healthy_recovery_streak >= int(cfg.min_healthy_recovery_checks):
                    next_state = "RUNNING"
                    self._halt_ts_ms = None
                else:
                    next_state = "DEGRADED"
        else:
            next_state = "RUNNING"

        scale = cfg.degraded_leverage_scale if next_state == "DEGRADED" else 1.0

        # 12. Controls 1, 2, 3, 4 — Gross, Net/Beta, Per-Pair, Per-Asset & Exchange Spec Eligibility
        # Evaluated unconditionally for existing portfolio state AND proposed entry (PF-02, PF-06)
        entry_gross = entry.gross_notional_usd if entry is not None else 0.0
        entry_net = entry.net_notional_usd if entry is not None else 0.0

        post_gross = current_gross + entry_gross
        if post_gross > eq * cfg.max_gross_leverage * scale + 1e-9 or effective_leverage > cfg.max_gross_leverage * scale + 1e-9:
            _add_breach("GROSS_EXPOSURE_LIMIT")

        post_net = current_net + entry_net
        if abs(post_net) > eq * cfg.max_net_fraction * scale + 1e-9:
            _add_breach("NET_EXPOSURE_LIMIT")

        asset_betas_raw = portfolio_state.get("asset_betas")
        asset_betas: dict[str, float] = {}
        if isinstance(asset_betas_raw, Mapping):
            for bk, bv in asset_betas_raw.items():
                bf = _parse_finite_float(bv)
                if bf is not None:
                    asset_betas[str(bk)] = bf

        def _legs_beta(lgs: Sequence[str], ntls: Sequence[float], fallback_net: float) -> float:
            if asset_betas and lgs and len(lgs) == len(ntls):
                return math.fsum(float(ntls[i]) * asset_betas.get(str(lgs[i]), 1.0) for i in range(len(lgs)))
            return fallback_net

        entry_beta = _legs_beta(entry.legs, entry.leg_notionals_usd, entry_net) if entry is not None else 0.0
        net_beta = portfolio_state.get("net_beta_usd")
        if net_beta is not None and "net_beta_usd" not in invalid_scalar_keys:
            if abs(float(net_beta) + entry_beta) > eq * cfg.max_net_beta_fraction * scale + 1e-9:
                _add_breach("NET_BETA_LIMIT")
        elif asset_betas:
            open_beta = 0.0
            for pid, pinfo in open_pairs.items():
                if not isinstance(pinfo, Mapping):
                    continue
                p_legs_raw = pinfo.get("legs")
                p_legs = (
                    tuple(str(x) for x in p_legs_raw)
                    if (isinstance(p_legs_raw, Sequence) and not isinstance(p_legs_raw, (str, bytes)) and len(p_legs_raw) > 0)
                    else _parse_pair_legs(str(pid))
                )
                p_ntls_raw = pinfo.get("leg_notionals_usd")
                p_ntls: list[float] = []
                if isinstance(p_ntls_raw, Sequence) and not isinstance(p_ntls_raw, (str, bytes)):
                    p_ntls = [float(x) for x in p_ntls_raw if _parse_finite_float(x) is not None]
                p_net = _pair_net_notional(pinfo) or 0.0
                open_beta += _legs_beta(p_legs, p_ntls, p_net)
            if abs(open_beta + entry_beta) > eq * cfg.max_net_beta_fraction * scale + 1e-9:
                _add_breach("NET_BETA_LIMIT")
        elif entry is None and abs(current_net) > eq * cfg.max_net_beta_fraction * scale + 1e-9:
            _add_breach("NET_BETA_LIMIT")

        if entry is not None:
            pair_info = open_pairs.get(entry.pair_id)
            ep_gross = _pair_gross_notional(pair_info) if isinstance(pair_info, Mapping) else 0.0
            existing_pair_gross = abs(ep_gross) if ep_gross is not None else 0.0
            if (existing_pair_gross + entry.gross_notional_usd) > eq * cfg.max_pair_fraction * scale + 1e-9:
                _add_breach("PAIR_EXPOSURE_LIMIT")

            if entry.pair_id not in open_pairs and len(open_pairs) >= int(cfg.max_concurrent_pairs):
                _add_breach("MAX_CONCURRENT_PAIRS")
        else:
            for pid, pinfo in open_pairs.items():
                if not isinstance(pinfo, Mapping):
                    continue
                ep_gross = _pair_gross_notional(pinfo)
                if ep_gross is not None and abs(ep_gross) > eq * cfg.max_pair_fraction * scale + 1e-9:
                    _add_breach("PAIR_EXPOSURE_LIMIT")
                    break
            if len(open_pairs) > int(cfg.max_concurrent_pairs):
                _add_breach("MAX_CONCURRENT_PAIRS")

        asset_exp_raw = portfolio_state.get("asset_exposures_usd")
        running_asset_exp: dict[str, float] = {}
        if isinstance(asset_exp_raw, Mapping):
            for ak, av in asset_exp_raw.items():
                af = _parse_finite_float(av)
                if af is not None:
                    running_asset_exp[str(ak)] = abs(af)
        else:
            for pid, pinfo in open_pairs.items():
                if not isinstance(pinfo, Mapping):
                    continue
                p_legs_raw = pinfo.get("legs")
                if isinstance(p_legs_raw, Sequence) and not isinstance(p_legs_raw, (str, bytes)) and len(p_legs_raw) > 0:
                    p_legs = tuple(str(x) for x in p_legs_raw)
                else:
                    p_legs = _parse_pair_legs(str(pid))
                p_ntls = pinfo.get("leg_notionals_usd")
                if isinstance(p_ntls, Sequence) and not isinstance(p_ntls, (str, bytes)) and len(p_ntls) == len(p_legs):
                    for pc, pntl in zip(p_legs, p_ntls):
                        pf = _parse_finite_float(pntl)
                        if pf is not None:
                            running_asset_exp[pc] = running_asset_exp.get(pc, 0.0) + abs(pf)
                elif p_legs:
                    pg = _parse_finite_float(pinfo.get("gross_notional_usd", 0.0))
                    if pg is not None and abs(pg) > 0.0:
                        per_coin = abs(pg) / float(len(p_legs))
                        for pc in p_legs:
                            running_asset_exp[pc] = running_asset_exp.get(pc, 0.0) + per_coin

        raw_margin_mode = portfolio_state.get("margin_mode")
        margin_mode = str(raw_margin_mode if raw_margin_mode not in (None, "") else "cross").strip().lower()
        if margin_mode not in ("cross", "isolated"):
            _add_breach(f"INVALID_MARGIN_MODE:{raw_margin_mode}")
        checked_coins: set[str] = set()

        if entry is not None:
            for idx, coin in enumerate(entry.legs):
                leg_ntl = abs(entry.leg_notionals_usd[idx]) if idx < len(entry.leg_notionals_usd) else 0.0
                running_asset_exp[coin] = running_asset_exp.get(coin, 0.0) + leg_ntl
                if running_asset_exp[coin] > eq * cfg.max_asset_fraction * scale + 1e-9:
                    _add_breach(f"ASSET_EXPOSURE_LIMIT:{coin}")

                spec = _resolve_spec(specs, coin)
                if spec is not None:
                    if spec.is_delisted:
                        _add_breach(f"ASSET_DELISTED:{coin}")
                    if spec.only_isolated and margin_mode != "isolated":
                        _add_breach(f"ONLY_ISOLATED_CROSS_FORBIDDEN:{coin}")
                    if effective_leverage > float(spec.max_leverage) + 1e-9:
                        _add_breach(f"ASSET_MAX_LEVERAGE:{coin}")
                checked_coins.add(coin)

        for coin, exp_usd in running_asset_exp.items():
            if coin not in checked_coins and exp_usd > eq * cfg.max_asset_fraction * scale + 1e-9:
                _add_breach(f"ASSET_EXPOSURE_LIMIT:{coin}")
            if coin not in checked_coins:
                spec = _resolve_spec(specs, coin)
                if spec is not None:
                    if spec.is_delisted:
                        _add_breach(f"ASSET_DELISTED:{coin}")
                    if spec.only_isolated and margin_mode != "isolated":
                        _add_breach(f"ONLY_ISOLATED_CROSS_FORBIDDEN:{coin}")
                checked_coins.add(coin)

        for coin in sorted(open_portfolio_coins - checked_coins):
            spec = _resolve_spec(specs, coin)
            if spec is not None:
                if spec.is_delisted:
                    _add_breach(f"ASSET_DELISTED:{coin}")
                if spec.only_isolated and margin_mode != "isolated":
                    _add_breach(f"ONLY_ISOLATED_CROSS_FORBIDDEN:{coin}")
            checked_coins.add(coin)

        # 13. Control 13 — Anti-martingale / no averaging down / no post-loss leverage escalation
        if bool(portfolio_state.get("is_averaging_down", False)):
            _add_breach("MARTINGALE_AVERAGING_DOWN_FORBIDDEN")

        if entry is not None and (entry.pair_id or entry.legs):
            open_pnl_map = portfolio_state.get("open_pair_unrealized_pnl")
            entry_canon = tuple(sorted(entry.legs)) if entry.legs else tuple(sorted(_parse_pair_legs(entry.pair_id)))
            pair_upnl = 0.0
            if isinstance(open_pnl_map, Mapping):
                if entry.pair_id and entry.pair_id in open_pnl_map:
                    pf = _parse_finite_float(open_pnl_map[entry.pair_id])
                    pair_upnl = pf if pf is not None else 0.0
                elif entry_canon:
                    for op_pid, op_val in open_pnl_map.items():
                        if tuple(sorted(_parse_pair_legs(str(op_pid)))) == entry_canon:
                            pf = _parse_finite_float(op_val)
                            if pf is not None and pf < pair_upnl:
                                pair_upnl = pf
            if pair_upnl >= 0.0:
                if entry.pair_id and entry.pair_id in open_pairs and isinstance(open_pairs[entry.pair_id], Mapping):
                    pf = _parse_finite_float(open_pairs[entry.pair_id].get("unrealized_pnl_usd", 0.0))
                    pair_upnl = pf if pf is not None else 0.0
                elif entry_canon:
                    for op_pid, op_info in open_pairs.items():
                        if not isinstance(op_info, Mapping):
                            continue
                        op_legs_raw = op_info.get("legs")
                        op_legs = (
                            tuple(sorted(str(x) for x in op_legs_raw))
                            if (isinstance(op_legs_raw, Sequence) and not isinstance(op_legs_raw, (str, bytes)))
                            else tuple(sorted(_parse_pair_legs(str(op_pid))))
                        )
                        if op_legs == entry_canon:
                            pf = _parse_finite_float(op_info.get("unrealized_pnl_usd", 0.0))
                            if pf is not None and pf < pair_upnl:
                                pair_upnl = pf
            if pair_upnl < 0.0:
                _add_breach("AVERAGING_DOWN_LOSING_SPREAD_FORBIDDEN")

        raw_prior_eq = portfolio_state.get("prior_equity_usd")
        prior_eq = float(raw_prior_eq) if (raw_prior_eq is not None and "prior_equity_usd" not in invalid_scalar_keys) else eq
        loss_streak = (
            int(float(portfolio_state["recent_loss_streak"]))
            if (portfolio_state.get("recent_loss_streak") is not None and "recent_loss_streak" not in invalid_scalar_keys)
            else 0
        )
        prior_trade_pnl = (
            float(portfolio_state["prior_trade_pnl_usd"])
            if (portfolio_state.get("prior_trade_pnl_usd") is not None and "prior_trade_pnl_usd" not in invalid_scalar_keys)
            else 0.0
        )
        is_post_loss = (
            eq < peak_eq - 1e-9
            or eq < prior_eq - 1e-9
            or loss_streak > 0
            or prior_trade_pnl < 0.0
        )
        if entry is not None and is_post_loss:
            cumulative_lev = ((current_gross + entry.gross_notional_usd) / eq) if eq > 0.0 else effective_leverage
            check_lev = max(effective_leverage, cumulative_lev)
            prev_lev_key = "prior_leverage" if "prior_leverage" in portfolio_state else "prev_leverage"
            prev_lev = portfolio_state.get("prior_leverage", portfolio_state.get("prev_leverage"))
            if prev_lev is not None and prev_lev_key not in invalid_scalar_keys:
                if check_lev > float(prev_lev) + 1e-9:
                    _add_breach("POST_LOSS_LEVERAGE_ESCALATION_FORBIDDEN")
            elif prev_lev is None:
                def _pair_lev(pinfo: Mapping[str, Any]) -> Optional[float]:
                    lv = _parse_finite_float(pinfo.get("leverage"))
                    if lv is not None and lv > 0.0:
                        return lv
                    pg = _pair_gross_notional(pinfo)
                    if pg is not None and abs(pg) > 0.0 and eq > 0.0:
                        return abs(pg) / eq
                    return None

                if entry.pair_id in open_pairs and isinstance(open_pairs[entry.pair_id], Mapping):
                    op_lev = _pair_lev(open_pairs[entry.pair_id])
                    if op_lev is not None and check_lev > op_lev + 1e-9:
                        _add_breach("POST_LOSS_LEVERAGE_ESCALATION_FORBIDDEN")
                elif open_pairs:
                    open_levs = [
                        lv
                        for pinfo in open_pairs.values()
                        if isinstance(pinfo, Mapping)
                        for lv in (_pair_lev(pinfo),)
                        if lv is not None and lv > 0.0
                    ]
                    if open_levs and check_lev > math.fsum(open_levs) + 1e-9:
                        _add_breach("POST_LOSS_LEVERAGE_ESCALATION_FORBIDDEN")
            prior_ntl = portfolio_state.get("prior_notional_usd")
            if prior_ntl is not None and "prior_notional_usd" not in invalid_scalar_keys:
                if (
                    entry.gross_notional_usd > float(prior_ntl) + 1e-9
                    or (current_gross + entry.gross_notional_usd) > float(prior_ntl) + 1e-9
                ):
                    _add_breach("ANTI_MARTINGALE_NOTIONAL_ESCALATION_FORBIDDEN")

        if breaches and not actions:
            _add_action("BLOCK_NEW_ENTRIES")

        self._state = next_state
        allowed = (next_state != "HALTED") and (len(breaches) == 0)
        return RiskCheckResult(
            allowed=allowed,
            state=next_state,
            breaches=tuple(breaches),
            required_actions=tuple(actions),
        )


__all__ = [
    "DeadManSwitchCommand",
    "RiskCheckResult",
    "RiskConfig",
    "RiskManager",
    "RiskState",
]
