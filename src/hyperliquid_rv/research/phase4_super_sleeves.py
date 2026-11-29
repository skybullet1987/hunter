"""Pure-Python 3.12 stdlib Phase 4 High-Velocity Orthogonal Profit Engine Sleeves.

Combines three structurally orthogonal, high-turnover maker-first (`Alo`) sleeves on
Hyperliquid's Top-25/30 hyper-liquid crypto perps (zero overlap with certified M1-M7
baseline modules):

  1. ``p4_cascade_liquid_basket``:
     8h liquidation-cascade dislocation fade (Top-30 liquid, 3 slots, funding-bleed veto).
  2. ``p4_premium_flow_momentum``:
     24h informed whale order-flow continuation exploiting causal Hyperliquid perp-vs-oracle
     premium ``(mark_px - oracle_px) / oracle_px`` (Top-25 liquid, 4h smoothed, >= 8 bps
     cross-sectional spread, inverse-vol weights, 4 coin-disjoint slots).
  3. ``p4_prem_aligned_breakout``:
     12h premium-aligned BTC/ETH beta-residual breakout continuation (Top-25 liquid,
     2h volume-confirmed >= 1.2x residual |z| >= 1.8 aligned with perp premium sign, 4 slots).
  4. ``p4_super_velocity_engine``:
     Unified orthogonal 3-sleeve high-velocity portfolio merging all three uncorrelated
     signal streams with disjoint pair prefixes (``CASC:``, ``PREM:``, ``BRK:``).

Plus the 4 canonical simple baselines delegated directly to ``sleeves.py``.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Optional, Sequence

from src.hyperliquid_rv.exchange.specs import ExchangeSpecsRegistry, FeeSchedule
from src.hyperliquid_rv.research import phase2_sleeves, phase3_sleeves
from src.hyperliquid_rv.research import sleeves as base_sleeves
from src.hyperliquid_rv.research.sleeves import (
    BASELINE_SLEEVE_IDS,
    SleeveSignal,
    SleeveSpec,
    _CausalAlignedData,
    _prepare_causal_data,
    _sample_mean_std,
)
from src.hyperliquid_rv.research.universe import PairCandidate


_P4_SLEEVE_SPECS: tuple[SleeveSpec, ...] = (
    SleeveSpec(
        sleeve_id="p4_cascade_liquid_basket",
        aliases=("p4_cascade", "p4_s1"),
        category="rv",
        min_legs=2,
        description="Top-30 liquid 8h liquidation-cascade fade (3 slots, funding-bleed veto).",
    ),
    SleeveSpec(
        sleeve_id="p4_premium_flow_momentum",
        aliases=("p4_prem_flow", "p4_s2"),
        category="rv",
        min_legs=2,
        description="Top-25 liquid 24h Hyperliquid perp-vs-oracle premium informed-flow continuation (4 slots).",
    ),
    SleeveSpec(
        sleeve_id="p4_prem_aligned_breakout",
        aliases=("p4_prem_brk", "p4_s3"),
        category="rv",
        min_legs=2,
        description="Top-25 liquid 12h premium-aligned BTC/ETH beta-residual breakout continuation (4 slots).",
    ),
    SleeveSpec(
        sleeve_id="p4_super_velocity_engine",
        aliases=("p4_super", "p4_s4"),
        category="rv",
        min_legs=2,
        description="Unified high-velocity 3-sleeve orthogonal engine (Cascade Fade + Premium Flow + Aligned Breakout).",
    ),
)

_ALL_SPECS: tuple[SleeveSpec, ...] = _P4_SLEEVE_SPECS + tuple(
    base_sleeves.get_sleeve_spec(bid) for bid in BASELINE_SLEEVE_IDS
)
_SPEC_BY_ID: dict[str, SleeveSpec] = {s.sleeve_id: s for s in _ALL_SPECS}
_ALIAS_MAP: dict[str, str] = {}
for _sp in _ALL_SPECS:
    _ALIAS_MAP[_sp.sleeve_id.lower()] = _sp.sleeve_id
    for _al in _sp.aliases:
        _ALIAS_MAP[_al.lower()] = _sp.sleeve_id

P4_RV_SLEEVE_IDS: tuple[str, ...] = tuple(s.sleeve_id for s in _P4_SLEEVE_SPECS)


def list_rv_sleeve_ids() -> tuple[str, ...]:
    return P4_RV_SLEEVE_IDS


def list_baseline_sleeve_ids() -> tuple[str, ...]:
    return BASELINE_SLEEVE_IDS


def list_all_sleeve_ids() -> tuple[str, ...]:
    return P4_RV_SLEEVE_IDS + BASELINE_SLEEVE_IDS


def resolve_sleeve_id(sleeve_id: str) -> str:
    if not isinstance(sleeve_id, str):
        raise ValueError(f"sleeve_id must be a string, got {type(sleeve_id).__name__}")
    cleaned = sleeve_id.strip().lower()
    if not cleaned or cleaned not in _ALIAS_MAP:
        raise ValueError(f"Unknown Phase 4 sleeve_id: {sleeve_id!r}")
    return _ALIAS_MAP[cleaned]


def get_sleeve_spec(sleeve_id: str) -> SleeveSpec:
    return _SPEC_BY_ID[resolve_sleeve_id(sleeve_id)]


def _causal_prem_bps(data: _CausalAlignedData, t: int, j: int) -> float:
    """Extract causal perp-vs-oracle premium in bps strictly at bar t."""
    ora = float(data.oracle_pxs[t][j])
    mk = float(data.mark_pxs[t][j])
    if ora <= 1e-12 or mk <= 1e-12:
        return 0.0
    return ((mk - ora) / ora) * 10_000.0


def _run_p4_premium_flow(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    prem_avg_bars: int = 4,
    base_hold_bars: int = 24,
    min_spread_bps: float = 8.0,
    max_slots: int = 4,
    exit_rev_bps: float = -2.0,
    pair_prefix: str = "",
) -> list[SleeveSignal]:
    """Informed whale perp-oracle premium continuation (Long High-Prem / Short Discounted)."""
    T = len(data.timestamps_ms)
    vol_win = 72 if data.bar_hours <= 1.5 else 36
    hold_b = base_hold_bars if data.bar_hours <= 1.5 else max(6, int(round(base_hold_bars / max(1.0, data.bar_hours))))
    if refit_stride != 12 and refit_stride > 0:
        hold_b = max(4, int(round(hold_b * max(0.5, min(2.0, float(refit_stride) / 12.0)))))

    # Strictly parameter-only warmup (independent of total length T)
    eff_warm = max(vol_win, vol_win + max(4, int(warmup_bars)) - 24)
    if T <= eff_warm + 2 or len(data.coins) < 2:
        return []

    eff_cap = max(2, min(int(max_coins), 25))
    signals: list[SleeveSignal] = []
    active: list[dict[str, Any]] = []

    for t in range(eff_warm, T):
        ts_ms = data.timestamps_ms[t]
        still_open: list[dict[str, Any]] = []
        used_coins: set[int] = set()
        used_pids: set[str] = set()
        for sl in active:
            sl["rem"] -= 1
            li, si = sl["l_idx"], sl["s_idx"]
            cur_flow = _causal_prem_bps(data, t, li) - _causal_prem_bps(data, t, si)
            if sl["rem"] <= 0 or cur_flow <= exit_rev_bps:
                signals.append(phase2_sleeves._emit_flat(ts_ms, canonical_id, sl["pid"], sl["legs"], "P4_PREM_EXIT"))
            else:
                still_open.append(sl)
                used_coins.add(li)
                used_coins.add(si)
                used_pids.add(sl["pid"])
        active = still_open

        if len(active) >= max_slots:
            continue

        elig = phase2_sleeves._causal_eligible_crypto_indices(
            data, t, eff_cap, vol_lookback=24, min_hourly_vol_usd=100_000.0
        )
        p0 = max(0, t - max(1, int(prem_avg_bars)) + 1)
        plen = float(t - p0 + 1)

        cands: list[tuple[float, float, int]] = []
        for j in elig:
            if j in used_coins:
                continue
            p_bps = math.fsum(_causal_prem_bps(data, u, j) for u in range(p0, t + 1)) / plen
            if abs(p_bps) > 80.0:
                continue
            sd_j = phase2_sleeves._rolling_vol(data, t, j, vol_win)
            cands.append((p_bps, sd_j, j))

        if len(cands) < 2:
            continue
        cands.sort(key=lambda x: (x[0], data.coins[x[2]]))
        shorts = [c for c in cands if c[0] <= -0.35 * min_spread_bps]
        longs = [c for c in reversed(cands) if c[0] >= 0.35 * min_spread_bps]
        if not longs or not shorts:
            continue

        slots_avail = max_slots - len(active)
        for lc, sc in zip(longs[:slots_avail], shorts[:slots_avail]):
            lp, lsd, lj = lc
            sp, ssd, sj = sc
            if lj == sj or lj in used_coins or sj in used_coins:
                continue
            spread_bps = lp - sp
            if spread_bps < min_spread_bps:
                continue
            iv_l = 1.0 / max(1e-4, lsd)
            iv_s = 1.0 / max(1e-4, ssd)
            tot = iv_l + iv_s
            w_map = {lj: iv_l / tot, sj: -iv_s / tot}
            pid, legs, sig = phase3_sleeves._pack_prefixed_signal(
                ts_ms=ts_ms,
                sleeve_id=canonical_id,
                pair_prefix=pair_prefix,
                data=data,
                weights_by_idx=w_map,
                zscore=spread_bps / 5.0,
                expected_edge_bps=max(0.0, spread_bps),
                expected_hold_hours=float(hold_b) * float(data.bar_hours),
                confidence=min(1.0, spread_bps / 25.0),
                regime_label="P4_PREMIUM_FLOW_MOM",
            )
            if pid in used_pids:
                continue
            signals.append(sig)
            active.append({"pid": pid, "legs": legs, "l_idx": lj, "s_idx": sj, "rem": hold_b})
            used_coins.add(lj)
            used_coins.add(sj)
            used_pids.add(pid)

    return signals


def _run_p4_prem_aligned_breakout(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    lb_b: int = 2,
    base_hold_bars: int = 12,
    z_enter: float = 1.8,
    vol_mult: float = 1.2,
    max_slots: int = 4,
    pair_prefix: str = "",
) -> list[SleeveSignal]:
    """Premium-aligned BTC/ETH beta-residual breakout continuation (Long leaders / Short laggards)."""
    T = len(data.timestamps_ms)
    N = len(data.coins)
    beta_win = 72 if data.bar_hours <= 1.5 else 36
    vavg_win = 48 if data.bar_hours <= 1.5 else 24
    hold_b = base_hold_bars if data.bar_hours <= 1.5 else max(4, int(round(base_hold_bars / max(1.0, data.bar_hours))))
    if refit_stride != 12 and refit_stride > 0:
        hold_b = max(4, int(round(hold_b * max(0.5, min(2.0, float(refit_stride) / 12.0)))))

    eff_warm = max(beta_win + 4, beta_win + max(4, int(warmup_bars)) - 20)
    if T <= eff_warm + 2 or N < 2:
        return []

    c_to_i = {c: i for i, c in enumerate(data.coins)}
    btc_i = c_to_i.get("BTC", 0)
    eth_i = c_to_i.get("ETH", min(1, N - 1))
    eff_cap = max(2, min(int(max_coins), 25))

    signals: list[SleeveSignal] = []
    active: list[dict[str, Any]] = []

    for t in range(eff_warm, T):
        ts_ms = data.timestamps_ms[t]
        still_open: list[dict[str, Any]] = []
        used_coins: set[int] = set()
        used_pids: set[str] = set()
        for sl in active:
            sl["rem"] -= 1
            if sl["rem"] <= 0:
                signals.append(phase2_sleeves._emit_flat(ts_ms, canonical_id, sl["pid"], sl["legs"], "P4_BRK_EXIT"))
            else:
                still_open.append(sl)
                used_coins.add(sl["l_idx"])
                used_coins.add(sl["s_idx"])
                used_pids.add(sl["pid"])
        active = still_open

        if len(active) >= max_slots:
            continue

        elig = phase2_sleeves._causal_eligible_crypto_indices(
            data, t, eff_cap, vol_lookback=vavg_win, min_hourly_vol_usd=100_000.0
        )
        if len(elig) < 2 or t < lb_b + 2:
            continue

        w0 = t - beta_win + 1
        m_rets = [0.5 * (data.returns[u][btc_i] + data.returns[u][eth_i]) for u in range(w0, t + 1)]
        mm, sdm = _sample_mean_std(m_rets)
        vm = max(1e-12, sdm * sdm)
        mkt_lb = 0.5 * (
            (data.log_closes[t][btc_i] - data.log_closes[t - lb_b][btc_i])
            + (data.log_closes[t][eth_i] - data.log_closes[t - lb_b][eth_i])
        )
        v_start = max(0, t - vavg_win)
        v_len = float(max(1, t - v_start))

        cands: list[tuple[float, float, float, int]] = []
        for j in elig:
            if j in used_coins:
                continue
            avg_v = math.fsum(data.volumes_usd[u][j] for u in range(v_start, t)) / v_len
            cur_v = math.fsum(data.volumes_usd[u][j] for u in range(t - lb_b + 1, t + 1)) / float(lb_b)
            if avg_v <= 0.0 or cur_v < vol_mult * avg_v:
                continue
            rj = [data.returns[u][j] for u in range(w0, t + 1)]
            mj, sdj = _sample_mean_std(rj)
            if sdj <= 1e-5:
                continue
            cov = math.fsum((a - mj) * (b - mm) for a, b in zip(rj, m_rets)) / max(1, len(rj) - 1)
            beta = max(0.3, min(2.5, cov / vm))
            res_s = [a - beta * b for a, b in zip(rj, m_rets)]
            _, res_sd = _sample_mean_std(res_s)
            res_sd = max(1e-4, res_sd)
            rel_r = (data.log_closes[t][j] - data.log_closes[t - lb_b][j]) - beta * mkt_lb
            z_j = rel_r / (res_sd * math.sqrt(float(lb_b)))
            p_bps = _causal_prem_bps(data, t, j)
            cands.append((z_j, p_bps, sdj, j))

        if len(cands) < 2:
            continue
        cands.sort(key=lambda x: (x[0], data.coins[x[3]]))
        shorts = [c for c in cands if c[0] <= -z_enter and c[1] <= 0.0]
        longs = [c for c in reversed(cands) if c[0] >= z_enter and c[1] >= 0.0]
        if not longs or not shorts:
            continue

        slots_avail = max_slots - len(active)
        for lc, sc in zip(longs[:slots_avail], shorts[:slots_avail]):
            lz, _, lsd, lj = lc
            sz, _, ssd, sj = sc
            if lj == sj or lj in used_coins or sj in used_coins:
                continue
            iv_l = 1.0 / max(1e-4, lsd)
            iv_s = 1.0 / max(1e-4, ssd)
            tot = iv_l + iv_s
            w_map = {lj: iv_l / tot, sj: -iv_s / tot}
            pid, legs, sig = phase3_sleeves._pack_prefixed_signal(
                ts_ms=ts_ms,
                sleeve_id=canonical_id,
                pair_prefix=pair_prefix,
                data=data,
                weights_by_idx=w_map,
                zscore=0.5 * (abs(lz) + abs(sz)),
                expected_edge_bps=max(0.0, 25.0 * (abs(lz) + abs(sz))),
                expected_hold_hours=float(hold_b) * float(data.bar_hours),
                confidence=min(1.0, 0.5 * (abs(lz) + abs(sz)) / 4.0),
                regime_label="P4_PREM_ALIGNED_BRK",
            )
            if pid in used_pids:
                continue
            signals.append(sig)
            active.append({"pid": pid, "legs": legs, "l_idx": lj, "s_idx": sj, "rem": hold_b})
            used_coins.add(lj)
            used_coins.add(sj)
            used_pids.add(pid)

    return signals


def _retag_signals(sigs: Sequence[SleeveSignal], sleeve_id: str, prefix: str) -> list[SleeveSignal]:
    return [
        SleeveSignal(
            ts_ms=s.ts_ms,
            sleeve_id=sleeve_id,
            pair_id=f"{prefix}:{s.pair_id}",
            legs=s.legs,
            target_weights=s.target_weights,
            zscore=s.zscore,
            expected_edge_bps=s.expected_edge_bps,
            expected_hold_hours=s.expected_hold_hours,
            confidence=s.confidence,
            regime_label=s.regime_label,
        )
        for s in sigs
    ]


def generate_sleeve_signals(
    sleeve_id: str,
    panel_or_store: Any,
    *,
    as_of_ts_ms: Optional[int] = None,
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, Any]] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    stats_module: Optional[Any] = None,
    regimes_module: Optional[Any] = None,
    candidate: Optional[PairCandidate] = None,
    interval: str = "1h",
    lookback_bars: int = 5000,
    warmup_bars: int = 24,
    refit_stride: int = 12,
    max_coins: int = 35,
    max_pairs: int = 3,
    _prepared: Optional[_CausalAlignedData] = None,
) -> list[SleeveSignal]:
    canonical = resolve_sleeve_id(sleeve_id)
    if canonical in BASELINE_SLEEVE_IDS:
        return base_sleeves.generate_sleeve_signals(
            canonical,
            panel_or_store,
            as_of_ts_ms=as_of_ts_ms,
            specs=specs,
            fee_schedule=fee_schedule,
            stats_module=stats_module,
            regimes_module=regimes_module,
            candidate=candidate,
            interval=interval,
            lookback_bars=lookback_bars,
            warmup_bars=warmup_bars,
            refit_stride=refit_stride,
            max_coins=min(max_coins, 8),
            max_pairs=max_pairs,
        )

    data = _prepared if _prepared is not None else _prepare_causal_data(
        panel_or_store,
        as_of_ts_ms=as_of_ts_ms,
        specs=specs,
        interval=interval,
        lookback_bars=lookback_bars,
        candidate=candidate,
    )
    if data is None or len(data.timestamps_ms) < 2:
        return []

    eff_max = max(2, int(max_coins))
    if canonical == "p4_cascade_liquid_basket":
        return phase3_sleeves._run_p3_cascade(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max, max_slots=3,
        )
    if canonical == "p4_premium_flow_momentum":
        return _run_p4_premium_flow(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max,
        )
    if canonical == "p4_prem_aligned_breakout":
        return _run_p4_prem_aligned_breakout(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max,
        )
    if canonical == "p4_super_velocity_engine":
        s_casc = phase3_sleeves._run_p3_cascade(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max, max_slots=3, pair_prefix="CASC",
        )
        s_prem = _run_p4_premium_flow(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max, pair_prefix="PREM",
        )
        s_brk = _run_p4_prem_aligned_breakout(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max, pair_prefix="BRK",
        )
        merged = s_casc + s_prem + s_brk
        merged.sort(key=lambda s: (int(s.ts_ms), str(s.pair_id)))
        return merged
    raise ValueError(f"Unhandled Phase 4 sleeve: {canonical!r}")


def generate_all_sleeve_signals(
    panel_or_store: Any,
    *,
    as_of_ts_ms: Optional[int] = None,
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, Any]] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    stats_module: Optional[Any] = None,
    regimes_module: Optional[Any] = None,
    sleeve_ids: Optional[Sequence[str]] = None,
    interval: str = "1h",
    lookback_bars: int = 5000,
    warmup_bars: int = 24,
    refit_stride: int = 12,
    max_coins: int = 35,
    max_pairs: int = 3,
) -> list[SleeveSignal]:
    targets = tuple(resolve_sleeve_id(s) for s in (sleeve_ids or list_all_sleeve_ids()))
    prepared = _prepare_causal_data(
        panel_or_store,
        as_of_ts_ms=as_of_ts_ms,
        specs=specs,
        interval=interval,
        lookback_bars=lookback_bars,
    )
    if prepared is None:
        return []
    out: list[SleeveSignal] = []
    cached: dict[str, list[SleeveSignal]] = {}
    for sid in targets:
        if (
            sid == "p4_super_velocity_engine"
            and "p4_cascade_liquid_basket" in cached
            and "p4_premium_flow_momentum" in cached
            and "p4_prem_aligned_breakout" in cached
        ):
            merged = (
                _retag_signals(cached["p4_cascade_liquid_basket"], sid, "CASC")
                + _retag_signals(cached["p4_premium_flow_momentum"], sid, "PREM")
                + _retag_signals(cached["p4_prem_aligned_breakout"], sid, "BRK")
            )
            merged.sort(key=lambda s: (int(s.ts_ms), str(s.pair_id)))
            cached[sid] = merged
            out.extend(merged)
            continue

        sigs = generate_sleeve_signals(
            sid,
            panel_or_store,
            as_of_ts_ms=as_of_ts_ms,
            specs=specs,
            fee_schedule=fee_schedule,
            stats_module=stats_module,
            regimes_module=regimes_module,
            interval=interval,
            lookback_bars=lookback_bars,
            warmup_bars=warmup_bars,
            refit_stride=refit_stride,
            max_coins=max_coins,
            max_pairs=max_pairs,
            _prepared=prepared,
        )
        cached[sid] = sigs
        out.extend(sigs)
    return out
