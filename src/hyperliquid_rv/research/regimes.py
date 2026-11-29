"""Strictly causal point-in-time market regime, jump, correlation & adaptive threshold engine."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Optional, Sequence


REGIME_LOW_VOL_MR: str = "LOW_VOL_MR"
REGIME_NORMAL_MR: str = "NORMAL_MR"
REGIME_HIGH_VOL: str = "HIGH_VOL"
REGIME_CRISIS_JUMP: str = "CRISIS_JUMP"
REGIME_CORRELATION_BREAKDOWN: str = "CORRELATION_BREAKDOWN"

_EPS: float = 1e-12
_MU_4_3_INV3: float = (
    (2.0 ** (2.0 / 3.0)) * (math.gamma(7.0 / 6.0) / math.gamma(0.5))
) ** (-3.0)
_THETA_BNS: float = (math.pi / 2.0) ** 2 + math.pi - 5.0


@dataclass(frozen=True, slots=True)
class HmmConfig:
    n_states: int = 3
    warmup_bars: int = 24
    sticky_prob: float = 0.95
    ewma_decay: float = 0.985
    prior_anchor_weight: float = 0.15
    min_state_sep_ratio: float = 1.35
    min_sigma: float = 1e-5


@dataclass(frozen=True, slots=True)
class BpvConfig:
    window: int = 24
    min_obs: int = 12
    jump_z_threshold: float = 2.5
    min_jump_ratio: float = 0.25
    single_bar_shock_sigma: float = 4.0


@dataclass(frozen=True, slots=True)
class CorrelationBreakdownConfig:
    short_window: int = 24
    long_window: int = 120
    min_pair_corr: float = 0.35
    max_corr_drop: float = 0.40
    fisher_z_threshold: float = -2.5
    herding_corr_floor: float = 0.88
    herding_vol_ratio: float = 2.0


@dataclass(frozen=True, slots=True)
class AdaptiveThresholdConfig:
    base_entry_z: float = 2.0
    base_exit_z: float = 0.25
    base_stop_z: float = 3.75
    max_tradable_entry_z: float = 6.0
    high_vol_entry_bump: float = 0.60
    jump_entry_bump: float = 0.75
    round_trip_fee_bps: float = 6.0
    slippage_buffer_bps: float = 2.0
    halt_on_breakdown: bool = True
    halt_on_crisis_jump: bool = True


@dataclass(frozen=True, slots=True)
class HmmStepState:
    state_index: int
    state_label: str
    state_probs: tuple[float, ...]
    emission_sigmas: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class BpvJumpStats:
    realized_variance: float
    bipower_variation: float
    tripower_quarticity: float
    relative_jump_ratio: float
    jump_z_stat: float
    continuous_vol_bar: float
    jump_vol_bar: float
    is_jump: bool


@dataclass(frozen=True, slots=True)
class CorrelationBreakdownStats:
    corr_short: float
    corr_baseline: float
    corr_delta: float
    fisher_z: float
    vol_short: float
    vol_baseline: float
    vol_ratio: float
    cross_sectional_dispersion: float
    is_decoupling_breakdown: bool
    is_crash_herding: bool
    is_breakdown: bool


@dataclass(frozen=True, slots=True)
class AdaptiveThresholds:
    entry_z: float
    exit_z: float
    stop_z: float
    fee_floor_z: float
    min_required_edge_bps: float
    expected_gross_edge_bps: float
    expected_net_edge_bps: float
    tradable: bool
    halt_reason: str
    regime_label: str


@dataclass(frozen=True, slots=True)
class RegimeSnapshot:
    bar_index: int
    ts_ms: int
    regime_label: str
    hmm: HmmStepState
    bpv: BpvJumpStats
    correlation: CorrelationBreakdownStats
    thresholds: Optional[AdaptiveThresholds] = None


# ---------------------------------------------------------------------------
# Strict Causal Online Hamilton (1989) Gaussian HMM Forward Filter
# ---------------------------------------------------------------------------


class OnlineGaussianHmmFilter:
    """Strictly forward-only 2- or 3-state zero-mean Gaussian volatility HMM."""

    def __init__(self, config: HmmConfig = HmmConfig()) -> None:
        if config.n_states not in (2, 3):
            raise ValueError(f"HmmConfig.n_states must be 2 or 3, got {config.n_states}")
        if config.warmup_bars < 4:
            raise ValueError(f"HmmConfig.warmup_bars must be >= 4, got {config.warmup_bars}")
        if not math.isfinite(config.sticky_prob) or not (0.0 < config.sticky_prob < 1.0):
            raise ValueError(f"HmmConfig.sticky_prob must lie in (0, 1), got {config.sticky_prob}")
        if not math.isfinite(config.ewma_decay) or not (0.0 <= config.ewma_decay < 1.0):
            raise ValueError(f"HmmConfig.ewma_decay must be finite and in [0, 1), got {config.ewma_decay}")
        if not math.isfinite(config.prior_anchor_weight) or not (0.0 <= config.prior_anchor_weight <= 1.0):
            raise ValueError(
                f"HmmConfig.prior_anchor_weight must be finite and in [0, 1], got {config.prior_anchor_weight}"
            )
        if not math.isfinite(config.min_state_sep_ratio) or config.min_state_sep_ratio < 1.0:
            raise ValueError(
                f"HmmConfig.min_state_sep_ratio must be finite and >= 1.0, got {config.min_state_sep_ratio}"
            )
        if not math.isfinite(config.min_sigma) or config.min_sigma <= 0.0:
            raise ValueError(f"HmmConfig.min_sigma must be finite and > 0, got {config.min_sigma}")
        self.config = config
        self.n_states = config.n_states

        k = self.n_states
        p_stay = config.sticky_prob
        p_off = (1.0 - p_stay) / (k - 1)
        self.trans = [[p_stay if i == j else p_off for j in range(k)] for i in range(k)]

        self._probs: list[float] = [1.0 / k] * k
        self._t: int = 0
        self._warmup_sq_sum: float = 0.0
        self._warmup_vars: list[float] = []
        self._anchor_sigmas: list[float] = self._multipliers_to_sigmas(0.01)
        self._ew_vars: list[float] = [s * s for s in self._anchor_sigmas]

    def _multipliers_to_sigmas(self, base_sigma: float) -> list[float]:
        b = max(self.config.min_sigma, float(base_sigma))
        if self.n_states == 2:
            raw = [0.95 * b, 2.40 * b]
        else:
            raw = [0.55 * b, 1.15 * b, 2.60 * b]
        return self._enforce_ordering(raw)

    def _enforce_ordering(self, sigmas: Sequence[float]) -> list[float]:
        out = [max(self.config.min_sigma, float(sigmas[0]))]
        sep = self.config.min_state_sep_ratio
        for idx in range(1, len(sigmas)):
            out.append(max(self.config.min_sigma, float(sigmas[idx]), out[-1] * sep))
        return out

    def _state_label(self, idx: int) -> str:
        if self.n_states == 2:
            return "LOW_VOL" if idx == 0 else "HIGH_VOL"
        if idx == 0:
            return "LOW_VOL"
        if idx == 1:
            return "NORMAL_VOL"
        return "HIGH_VOL"

    def step(self, r_t: float) -> HmmStepState:
        val = float(r_t)
        if not math.isfinite(val):
            raise ValueError(f"HMM observation must be finite, got {r_t!r}")

        k = self.n_states
        cfg = self.config

        # Evaluate emission likelihood strictly with PRIOR sigmas (never peeking at r_t!)
        if self._t < cfg.warmup_bars:
            if self._t == 0:
                prior_base = 0.01
            else:
                prior_base = math.sqrt(max(cfg.min_sigma * cfg.min_sigma, self._warmup_sq_sum / self._t))
            sigmas_prior = self._multipliers_to_sigmas(prior_base)
        else:
            sigmas_prior = self._enforce_ordering([math.sqrt(max(cfg.min_sigma * cfg.min_sigma, v)) for v in self._ew_vars])

        # 1. Predict
        p_pred = [
            math.fsum(self._probs[j] * self.trans[j][i] for j in range(k))
            for i in range(k)
        ]

        # 2. Emission log-likelihood & log-sum-exp update
        log_post: list[float] = []
        for i in range(k):
            sig = max(cfg.min_sigma, sigmas_prior[i])
            ll = -0.5 * math.log(2.0 * math.pi * sig * sig) - 0.5 * (val * val) / (sig * sig)
            log_post.append(math.log(max(1e-15, p_pred[i])) + ll)
        m = max(log_post)
        exps = [math.exp(lp - m) for lp in log_post]
        denom = max(1e-30, math.fsum(exps))
        probs_new = [e / denom for e in exps]

        best_idx = max(range(k), key=lambda i: probs_new[i])
        state_out = HmmStepState(
            state_index=best_idx,
            state_label=self._state_label(best_idx),
            state_probs=tuple(probs_new),
            emission_sigmas=tuple(sigmas_prior),
        )

        # 3. Causal POST-EMIT update
        self._probs = probs_new
        if self._t < cfg.warmup_bars:
            self._warmup_sq_sum += val * val
            self._warmup_vars.append(val * val)
            if self._t == cfg.warmup_bars - 1:
                sorted_abs = sorted(math.sqrt(v) for v in self._warmup_vars)
                n_w = len(sorted_abs)
                rms = math.sqrt(max(cfg.min_sigma * cfg.min_sigma, self._warmup_sq_sum / n_w))
                q25 = sorted_abs[max(0, int(0.25 * (n_w - 1)))]
                q50 = sorted_abs[max(0, int(0.50 * (n_w - 1)))]
                if k == 2:
                    raw_anc = [max(cfg.min_sigma, rms), max(cfg.min_sigma, 2.50 * rms)]
                else:
                    raw_anc = [
                        max(cfg.min_sigma, 0.70 * min(q25, 0.65 * rms)),
                        max(cfg.min_sigma, 1.05 * max(q50, rms)),
                        max(cfg.min_sigma, 2.50 * rms),
                    ]
                self._anchor_sigmas = self._enforce_ordering(raw_anc)
                self._ew_vars = [s * s for s in self._anchor_sigmas]
        else:
            lam = cfg.ewma_decay
            w_anc = cfg.prior_anchor_weight
            updated_sigmas: list[float] = []
            for i in range(k):
                w_i = (1.0 - lam) * probs_new[i]
                ew_v = (1.0 - w_i) * self._ew_vars[i] + w_i * (val * val)
                anc_v = self._anchor_sigmas[i] * self._anchor_sigmas[i]
                blended_v = (1.0 - w_anc) * ew_v + w_anc * anc_v
                updated_sigmas.append(math.sqrt(max(cfg.min_sigma * cfg.min_sigma, blended_v)))
            ordered_sigmas = self._enforce_ordering(updated_sigmas)
            self._ew_vars = [s * s for s in ordered_sigmas]

        self._t += 1
        return state_out

    @classmethod
    def filter_series(cls, returns: Sequence[float], config: HmmConfig = HmmConfig()) -> list[HmmStepState]:
        filt = cls(config=config)
        return [filt.step(r) for r in returns]


# ---------------------------------------------------------------------------
# Causal Bipower Variation (BPV) & Tripower Quarticity (TQ) Jump Detector
# ---------------------------------------------------------------------------


def _single_window_bpv(win: Sequence[float], prev_sigma_bv: float, cfg: BpvConfig) -> BpvJumpStats:
    M = len(win)
    if M < 3:
        r0 = abs(win[-1]) if win else 0.0
        return BpvJumpStats(r0 * r0, r0 * r0, 0.0, 0.0, 0.0, r0, 0.0, False)

    rv = math.fsum(r * r for r in win)
    bv = (math.pi / 2.0) * (M / (M - 1.0)) * math.fsum(abs(win[i]) * abs(win[i - 1]) for i in range(1, M))
    tq = (
        M
        * _MU_4_3_INV3
        * (M / (M - 2.0))
        * math.fsum((abs(win[i]) * abs(win[i - 1]) * abs(win[i - 2])) ** (4.0 / 3.0) for i in range(2, M))
    )

    rj = max(0.0, rv - bv) / rv if rv > 1e-18 else 0.0
    single_shock = abs(win[-1]) / max(1e-6, prev_sigma_bv) if (M >= cfg.min_obs and prev_sigma_bv > 1e-9) else 0.0
    if bv > 1e-18 and rv > 1e-18 and M >= cfg.min_obs:
        quad_ratio = max(1.0, tq / max(1e-30, bv * bv))
        denom = math.sqrt(max(1e-30, _THETA_BNS * (1.0 / M) * quad_ratio))
        z_j = math.log(max(1e-18, rv) / max(1e-18, bv)) / denom
    elif M >= cfg.min_obs and rv > 1e-18 and bv <= 1e-18:
        if abs(win[-1]) >= cfg.single_bar_shock_sigma * 1e-3 or math.sqrt(rv) >= 0.005:
            shock_ref = max(abs(win[-1]), math.sqrt(rv))
            single_shock = max(single_shock, shock_ref / max(1e-4, prev_sigma_bv))
            z_j = max(cfg.jump_z_threshold + 1.0, single_shock)
        else:
            z_j = 0.0
    else:
        z_j = 0.0

    cont_vol = math.sqrt(max(0.0, bv / M))
    jump_vol = math.sqrt(max(0.0, max(0.0, rv - bv) / M))
    is_jump = bool((M >= cfg.min_obs and z_j >= cfg.jump_z_threshold and rj >= cfg.min_jump_ratio) or (single_shock >= cfg.single_bar_shock_sigma))

    return BpvJumpStats(
        realized_variance=rv,
        bipower_variation=bv,
        tripower_quarticity=tq,
        relative_jump_ratio=rj,
        jump_z_stat=z_j,
        continuous_vol_bar=cont_vol,
        jump_vol_bar=jump_vol,
        is_jump=is_jump,
    )


def compute_causal_bpv_series(
    returns_by_leg: Sequence[Sequence[float]],
    config: BpvConfig = BpvConfig(),
) -> list[BpvJumpStats]:
    if not returns_by_leg:
        return []
    n_rets = len(returns_by_leg[0])
    out: list[BpvJumpStats] = []
    prev_bv_sigmas = [0.0] * len(returns_by_leg)

    for t in range(n_rets):
        start = max(0, t - config.window + 1)
        leg_stats: list[BpvJumpStats] = []
        for idx, seq in enumerate(returns_by_leg):
            win = seq[start : t + 1]
            st = _single_window_bpv(win, prev_bv_sigmas[idx], config)
            leg_stats.append(st)
            prev_bv_sigmas[idx] = st.continuous_vol_bar

        worst = max(leg_stats, key=lambda s: (1 if s.is_jump else 0, s.jump_z_stat, s.relative_jump_ratio))
        out.append(worst)
    return out


# ---------------------------------------------------------------------------
# Causal Rolling Correlation-Breakdown & Crash-Herding Detector
# ---------------------------------------------------------------------------


def _pearson_corr(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    if n < 3:
        return 0.0
    mx = math.fsum(xs) / n
    my = math.fsum(ys) / n
    sxx = math.fsum((x - mx) ** 2 for x in xs)
    syy = math.fsum((y - my) ** 2 for y in ys)
    if sxx <= _EPS or syy <= _EPS:
        return 0.0
    sxy = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return max(-0.9999, min(0.9999, sxy / math.sqrt(sxx * syy)))


def _sample_std(xs: Sequence[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mu = math.fsum(xs) / n
    return math.sqrt(max(0.0, math.fsum((x - mu) ** 2 for x in xs) / (n - 1)))


def compute_causal_correlation_series(
    returns_by_leg: Sequence[Sequence[float]],
    config: CorrelationBreakdownConfig = CorrelationBreakdownConfig(),
    *,
    extra_panel_returns: Optional[Sequence[Sequence[float]]] = None,
) -> list[CorrelationBreakdownStats]:
    if not returns_by_leg:
        return []
    n_rets = len(returns_by_leg[0])
    n_legs = len(returns_by_leg)
    all_legs = list(returns_by_leg) + (list(extra_panel_returns) if extra_panel_returns else [])

    out: list[CorrelationBreakdownStats] = []
    for t in range(n_rets):
        s_start = max(0, t - config.short_window + 1)
        s_len = t - s_start + 1

        b_end = s_start
        b_start = max(0, t - config.long_window + 1)
        b_len = b_end - b_start

        if n_legs >= 2 and s_len >= 8:
            pair_corrs_s = [
                _pearson_corr(returns_by_leg[i][s_start : t + 1], returns_by_leg[j][s_start : t + 1])
                for i in range(n_legs)
                for j in range(i + 1, n_legs)
            ]
            corr_s = math.fsum(pair_corrs_s) / len(pair_corrs_s)
        else:
            corr_s = 1.0

        if n_legs >= 2 and b_len >= 8:
            pair_corrs_b = [
                _pearson_corr(returns_by_leg[i][b_start:b_end], returns_by_leg[j][b_start:b_end])
                for i in range(n_legs)
                for j in range(i + 1, n_legs)
            ]
            corr_b = math.fsum(pair_corrs_b) / len(pair_corrs_b)
        else:
            corr_b = corr_s

        corr_delta = corr_b - corr_s
        if s_len >= 6 and b_len >= 6 and n_legs >= 2:
            se = math.sqrt((1.0 / max(1, s_len - 3)) + (1.0 / max(1, b_len - 3)))
            fz = (math.atanh(max(-0.9999, min(0.9999, corr_s))) - math.atanh(max(-0.9999, min(0.9999, corr_b)))) / se
        else:
            fz = 0.0

        vols_s = [_sample_std(seq[s_start : t + 1]) for seq in returns_by_leg]
        vol_s = math.fsum(vols_s) / len(vols_s)
        if b_len >= 8:
            vols_b = [_sample_std(seq[b_start:b_end]) for seq in returns_by_leg]
            vol_b = math.fsum(vols_b) / len(vols_b)
        else:
            vol_b = vol_s
        vol_ratio = vol_s / max(1e-9, vol_b) if vol_b > 1e-9 else 1.0

        cur_rets = [seq[t] for seq in all_legs]
        disp = _sample_std(cur_rets) if len(cur_rets) >= 2 else 0.0

        # Crash-herding correlation across panel legs if >= 3, else abs(corr_s)
        if len(all_legs) >= 3 and s_len >= 8:
            m_corrs = [
                abs(_pearson_corr(all_legs[i][s_start : t + 1], all_legs[j][s_start : t + 1]))
                for i in range(len(all_legs))
                for j in range(i + 1, len(all_legs))
            ]
            herd_corr = math.fsum(m_corrs) / len(m_corrs)
        else:
            herd_corr = abs(corr_s)

        is_decouple = bool(
            n_legs >= 2
            and s_len >= 8
            and (
                corr_s < config.min_pair_corr
                or (corr_delta >= config.max_corr_drop and fz <= config.fisher_z_threshold)
            )
        )
        is_herd = bool(
            len(all_legs) >= 2
            and s_len >= 8
            and b_len >= 8
            and herd_corr >= config.herding_corr_floor
            and vol_ratio >= config.herding_vol_ratio
        )
        out.append(
            CorrelationBreakdownStats(
                corr_short=corr_s,
                corr_baseline=corr_b,
                corr_delta=corr_delta,
                fisher_z=fz,
                vol_short=vol_s,
                vol_baseline=vol_b,
                vol_ratio=vol_ratio,
                cross_sectional_dispersion=disp,
                is_decoupling_breakdown=is_decouple,
                is_crash_herding=is_herd,
                is_breakdown=is_decouple or is_herd,
            )
        )
    return out


# ---------------------------------------------------------------------------
# Adaptive Z-Score Thresholds (Tier 0 Fee-Floored)
# ---------------------------------------------------------------------------


def compute_adaptive_thresholds(
    spread_vol_bps: float,
    hmm_state: HmmStepState,
    bpv: BpvJumpStats,
    corr: CorrelationBreakdownStats,
    regime_label: str,
    config: AdaptiveThresholdConfig = AdaptiveThresholdConfig(),
    *,
    fee_schedule: Optional[Any] = None,
    maker_legs: int = 4,
    taker_legs: int = 0,
) -> AdaptiveThresholds:
    if fee_schedule is not None and callable(getattr(fee_schedule, "round_trip_bps", None)):
        rt_fee = float(fee_schedule.round_trip_bps(maker_legs=maker_legs, taker_legs=taker_legs))
    else:
        rt_fee = float(config.round_trip_fee_bps)
    min_edge = rt_fee + float(config.slippage_buffer_bps)

    p_crisis = float(hmm_state.state_probs[-1]) if hmm_state.state_probs else 0.0
    z_stat = config.base_entry_z + config.high_vol_entry_bump * p_crisis + (config.jump_entry_bump if bpv.is_jump else 0.0)
    exit_z = max(0.05, config.base_exit_z * (1.0 - 0.5 * p_crisis))

    if not math.isfinite(spread_vol_bps) or spread_vol_bps <= 1e-6:
        fee_floor_z = 99.0
        entry_z = 99.0
        stop_z = max(config.base_stop_z, entry_z + 1.5)
        return AdaptiveThresholds(
            entry_z=entry_z,
            exit_z=exit_z,
            stop_z=stop_z,
            fee_floor_z=fee_floor_z,
            min_required_edge_bps=min_edge,
            expected_gross_edge_bps=0.0,
            expected_net_edge_bps=-min_edge,
            tradable=False,
            halt_reason="ZERO_SPREAD_VOL",
            regime_label=regime_label,
        )

    fee_floor_z = min_edge / spread_vol_bps
    entry_z = max(z_stat, exit_z + fee_floor_z)
    stop_z = max(config.base_stop_z, entry_z + 1.5)
    gross_edge = max(0.0, (entry_z - exit_z) * spread_vol_bps)
    net_edge = gross_edge - min_edge

    halt_reasons: list[str] = []
    if corr.is_breakdown and config.halt_on_breakdown:
        halt_reasons.append("CORRELATION_BREAKDOWN" if corr.is_decoupling_breakdown else "CRASH_HERDING")
    if regime_label == REGIME_CRISIS_JUMP and config.halt_on_crisis_jump:
        halt_reasons.append("CRISIS_JUMP")
    if entry_z > config.max_tradable_entry_z:
        halt_reasons.append("SUB_FEE_SPREAD_VOL")

    return AdaptiveThresholds(
        entry_z=entry_z,
        exit_z=exit_z,
        stop_z=stop_z,
        fee_floor_z=fee_floor_z,
        min_required_edge_bps=min_edge,
        expected_gross_edge_bps=gross_edge,
        expected_net_edge_bps=net_edge,
        tradable=(len(halt_reasons) == 0),
        halt_reason="|".join(halt_reasons) if halt_reasons else "OK",
        regime_label=regime_label,
    )


# ---------------------------------------------------------------------------
# Input Extraction & Unified Regime Evaluation Entrypoints
# ---------------------------------------------------------------------------


def _extract_prices_and_timestamps(
    seq: Sequence[Any],
    label: str,
    *,
    as_of_ts_ms: Optional[int] = None,
) -> tuple[list[int], list[float]]:
    ts_list: list[int] = []
    px_list: list[float] = []
    for idx, item in enumerate(seq):
        if isinstance(item, Mapping):
            ts = int(item.get("ts_ms", item.get("t", idx)))
            ev_ts = int(item.get("event_ts_ms", ts))
            rc_ts = int(item.get("receipt_ts_ms", ev_ts))
            if as_of_ts_ms is not None and (ts > as_of_ts_ms or ev_ts > as_of_ts_ms or rc_ts > as_of_ts_ms):
                continue
            px = float(item["close"] if "close" in item else item["c"])
        elif hasattr(item, "close"):
            ts = int(item.ts_ms)
            ev_ts = int(getattr(item, "event_ts_ms", ts))
            rc_ts = int(getattr(item, "receipt_ts_ms", ev_ts))
            if as_of_ts_ms is not None and (ts > as_of_ts_ms or ev_ts > as_of_ts_ms or rc_ts > as_of_ts_ms):
                continue
            px = float(item.close)
        else:
            ts = idx
            ev_ts = idx
            rc_ts = idx
            if as_of_ts_ms is not None and (ts > as_of_ts_ms or ev_ts > as_of_ts_ms or rc_ts > as_of_ts_ms):
                continue
            px = float(item)

        if not math.isfinite(px) or px <= 0.0:
            raise ValueError(f"{label}[{idx}] price must be finite and > 0, got {px!r}")
        ts_list.append(ts)
        px_list.append(px)
    return ts_list, px_list


def _extract_aligned_series(
    panel_or_a: Mapping[str, Sequence[Any]] | Sequence[Any],
    series_b: Optional[Sequence[Any]] = None,
    *,
    pair: Optional[Any] = None,
    min_bars: int = 24,
    as_of_ts_ms: Optional[int] = None,
) -> tuple[list[int], tuple[str, ...], list[list[float]], list[list[float]]]:
    """Validate and causally align price series into (timestamps, pair_legs, pair_closes, extra_closes)."""
    if isinstance(panel_or_a, Mapping):
        if not panel_or_a:
            raise ValueError("Empty panel passed to regime detector")
        if pair is None:
            pair_legs = tuple(sorted(panel_or_a.keys()))
        elif hasattr(pair, "legs"):
            pair_legs = tuple(pair.legs)
        else:
            pair_legs = tuple(str(x) for x in pair)
        if not pair_legs:
            raise ValueError("Empty pair specification")

        pair_coins = list(dict.fromkeys(pair_legs))
        parsed: dict[str, dict[int, float]] = {}
        pair_ts_sets: list[set[int]] = []
        for coin in pair_coins:
            if coin not in panel_or_a:
                raise ValueError(f"Missing leg {coin!r} in panel")
            ts_c, px_c = _extract_prices_and_timestamps(panel_or_a[coin], coin, as_of_ts_ms=as_of_ts_ms)
            parsed[coin] = dict(zip(ts_c, px_c))
            pair_ts_sets.append(set(ts_c))

        common_ts = sorted(set.intersection(*pair_ts_sets)) if pair_ts_sets else []
        if len(common_ts) < min_bars:
            raise ValueError(f"Insufficient aligned history: {len(common_ts)} < {min_bars}")
        common_ts_set = set(common_ts)
        pair_closes = [[parsed[c][ts] for ts in common_ts] for c in pair_legs]

        extra_closes: list[list[float]] = []
        for coin in sorted(panel_or_a.keys()):
            if coin in parsed:
                continue
            try:
                ts_c, px_c = _extract_prices_and_timestamps(panel_or_a[coin], coin, as_of_ts_ms=as_of_ts_ms)
            except Exception:
                continue
            if not common_ts_set.issubset(set(ts_c)):
                continue
            coin_map = dict(zip(ts_c, px_c))
            extra_closes.append([coin_map[ts] for ts in common_ts])
        return common_ts, pair_legs, pair_closes, extra_closes

    # Raw sequence mode (series_a, optional series_b)
    ts_a, px_a = _extract_prices_and_timestamps(panel_or_a, "series_a", as_of_ts_ms=as_of_ts_ms)
    if len(px_a) < min_bars:
        raise ValueError(f"Insufficient history: {len(px_a)} < {min_bars}")
    if series_b is None:
        return ts_a, ("A",), [px_a], []
    _, px_b = _extract_prices_and_timestamps(series_b, "series_b", as_of_ts_ms=as_of_ts_ms)
    if len(px_b) != len(px_a):
        raise ValueError(f"Length mismatch: {len(px_a)} != {len(px_b)}")
    return ts_a, ("A", "B"), [px_a, px_b], []


def evaluate_regimes(
    panel_or_a: Mapping[str, Sequence[Any]] | Sequence[Any],
    series_b: Optional[Sequence[Any]] = None,
    *,
    pair: Optional[Any] = None,
    hmm_config: HmmConfig = HmmConfig(),
    bpv_config: BpvConfig = BpvConfig(),
    corr_config: CorrelationBreakdownConfig = CorrelationBreakdownConfig(),
    threshold_config: AdaptiveThresholdConfig = AdaptiveThresholdConfig(),
    fee_schedule: Optional[Any] = None,
    min_bars: int = 24,
    as_of_ts_ms: Optional[int] = None,
) -> list[RegimeSnapshot]:
    timestamps, pair_legs, pair_closes, extra_closes = _extract_aligned_series(
        panel_or_a,
        series_b,
        pair=pair,
        min_bars=min_bars,
        as_of_ts_ms=as_of_ts_ms,
    )
    n_bars = len(timestamps)
    pair_rets = [[math.log(seq[t] / seq[t - 1]) for t in range(1, n_bars)] for seq in pair_closes]
    extra_rets = [[math.log(seq[t] / seq[t - 1]) for t in range(1, n_bars)] for seq in extra_closes]

    pair_weights = getattr(pair, "weights", None) if pair is not None else None
    if pair_weights is not None and len(pair_weights) == len(pair_rets):
        w_vals = [float(w) for w in pair_weights]
        spread_rets = [
            math.fsum(w_vals[j] * pair_rets[j][t] for j in range(len(pair_rets)))
            for t in range(n_bars - 1)
        ]
    elif len(pair_rets) >= 2:
        # Spread log-ratio return + composite leg return for HMM vol state
        spread_rets = [pair_rets[0][t] - pair_rets[1][t] for t in range(n_bars - 1)]
    else:
        spread_rets = list(pair_rets[0])

    if len(pair_rets) >= 2:
        leg_avg_rets = [math.fsum(pair_rets[j][t] for j in range(len(pair_rets))) / len(pair_rets) for t in range(n_bars - 1)]
        # Track leg-average return volatility so market-wide crash spikes are seen by HMM too
        hmm_input = [max(abs(spread_rets[t]), abs(leg_avg_rets[t])) * (1.0 if spread_rets[t] >= 0.0 else -1.0) for t in range(n_bars - 1)]
    else:
        hmm_input = list(pair_rets[0])

    hmm_states = OnlineGaussianHmmFilter.filter_series(hmm_input, config=hmm_config)
    bpv_series = compute_causal_bpv_series(pair_rets, config=bpv_config)
    corr_series = compute_causal_correlation_series(pair_rets, config=corr_config, extra_panel_returns=extra_rets)

    # Bar 0 neutral warmup snapshot (strictly causal)
    k = hmm_config.n_states
    init_probs = tuple(1.0 / k for _ in range(k))
    init_sigmas = tuple(OnlineGaussianHmmFilter(hmm_config)._multipliers_to_sigmas(0.01))
    hmm0 = HmmStepState(0, "LOW_VOL", init_probs, init_sigmas)
    bpv0 = BpvJumpStats(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, False)
    corr0 = CorrelationBreakdownStats(1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, False, False, False)
    thresh0 = compute_adaptive_thresholds(0.0, hmm0, bpv0, corr0, REGIME_LOW_VOL_MR, threshold_config, fee_schedule=fee_schedule)

    snapshots: list[RegimeSnapshot] = [
        RegimeSnapshot(
            bar_index=0,
            ts_ms=timestamps[0],
            regime_label=REGIME_LOW_VOL_MR,
            hmm=hmm0,
            bpv=bpv0,
            correlation=corr0,
            thresholds=thresh0,
        )
    ]

    for r_idx in range(n_bars - 1):
        bar_idx = r_idx + 1
        hmm_s = hmm_states[r_idx]
        bpv_s = bpv_series[r_idx]
        corr_s = corr_series[r_idx]

        if corr_s.is_decoupling_breakdown:
            label = REGIME_CORRELATION_BREAKDOWN
        elif corr_s.is_crash_herding or (bpv_s.is_jump and hmm_s.state_index == k - 1):
            label = REGIME_CRISIS_JUMP
        elif hmm_s.state_index == k - 1 or bpv_s.is_jump:
            label = REGIME_HIGH_VOL
        elif hmm_s.state_index == 0:
            label = REGIME_LOW_VOL_MR
        else:
            label = REGIME_NORMAL_MR

        # Causal rolling spread volatility in bps for adaptive fee-floored Z-threshold
        sp_start = max(0, r_idx - 23)
        sp_win = spread_rets[sp_start : r_idx + 1]
        sp_vol_bps = _sample_std(sp_win) * 10_000.0 if len(sp_win) >= 2 else 0.0
        thresh = compute_adaptive_thresholds(
            sp_vol_bps,
            hmm_s,
            bpv_s,
            corr_s,
            label,
            threshold_config,
            fee_schedule=fee_schedule,
        )
        snapshots.append(
            RegimeSnapshot(
                bar_index=bar_idx,
                ts_ms=timestamps[bar_idx],
                regime_label=label,
                hmm=hmm_s,
                bpv=bpv_s,
                correlation=corr_s,
                thresholds=thresh,
            )
        )

    return snapshots


def evaluate_regime(
    panel_or_a: Mapping[str, Sequence[Any]] | Sequence[Any],
    series_b: Optional[Sequence[Any]] = None,
    *,
    pair: Optional[Any] = None,
    hmm_config: HmmConfig = HmmConfig(),
    bpv_config: BpvConfig = BpvConfig(),
    corr_config: CorrelationBreakdownConfig = CorrelationBreakdownConfig(),
    threshold_config: AdaptiveThresholdConfig = AdaptiveThresholdConfig(),
    fee_schedule: Optional[Any] = None,
    min_bars: int = 24,
    as_of_ts_ms: Optional[int] = None,
) -> RegimeSnapshot:
    return evaluate_regimes(
        panel_or_a,
        series_b,
        pair=pair,
        hmm_config=hmm_config,
        bpv_config=bpv_config,
        corr_config=corr_config,
        threshold_config=threshold_config,
        fee_schedule=fee_schedule,
        min_bars=min_bars,
        as_of_ts_ms=as_of_ts_ms,
    )[-1]


def detect_regimes(
    panel: Mapping[str, Sequence[Any]] | Sequence[Any],
    series_b: Optional[Sequence[Any]] = None,
    *,
    pair: Optional[Any] = None,
    hmm_config: HmmConfig = HmmConfig(),
    bpv_config: BpvConfig = BpvConfig(),
    corr_config: CorrelationBreakdownConfig = CorrelationBreakdownConfig(),
    threshold_config: AdaptiveThresholdConfig = AdaptiveThresholdConfig(),
    min_bars: int = 24,
    as_of_ts_ms: Optional[int] = None,
) -> list[str]:
    snaps = evaluate_regimes(
        panel,
        series_b,
        pair=pair,
        hmm_config=hmm_config,
        bpv_config=bpv_config,
        corr_config=corr_config,
        threshold_config=threshold_config,
        min_bars=min_bars,
        as_of_ts_ms=as_of_ts_ms,
    )
    return [s.regime_label for s in snaps]


def detect_regime(
    panel: Mapping[str, Sequence[Any]] | Sequence[Any],
    series_b: Optional[Sequence[Any]] = None,
    *,
    pair: Optional[Any] = None,
    hmm_config: HmmConfig = HmmConfig(),
    bpv_config: BpvConfig = BpvConfig(),
    corr_config: CorrelationBreakdownConfig = CorrelationBreakdownConfig(),
    threshold_config: AdaptiveThresholdConfig = AdaptiveThresholdConfig(),
    min_bars: int = 24,
    as_of_ts_ms: Optional[int] = None,
) -> str:
    return evaluate_regime(
        panel,
        series_b,
        pair=pair,
        hmm_config=hmm_config,
        bpv_config=bpv_config,
        corr_config=corr_config,
        threshold_config=threshold_config,
        min_bars=min_bars,
        as_of_ts_ms=as_of_ts_ms,
    ).regime_label


classify_regime = detect_regime
