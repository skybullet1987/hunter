"""Pure-Python 3.12 stdlib Phase 6 Orthogonal Multi-Sleeve Profit-Maximization Engine.

Builds cleanly on certified Phase 3 (``p3_cascade_liquid_basket``) without touching
M1-M7 baseline modules (``sleeves.py``, ``phase2_sleeves.py``, ``phase3_sleeves.py``).

All sleeve specifications and parameters were frozen strictly from blinded Pre-Holdout
(Train + Val ONLY across BOTH ``1h`` 145.8d and 2-year ``4h`` 573.2d) with ZERO Holdout access:

  1. ``p6_cascade_core``:
     Certified Top-30 symmetric ``2h`` liquidation-cascade fade (``p3_cascade_liquid_basket``),
     3 disjoint slots, ``8h`` right-tail rebound hold, individual + pair funding veto.
  2. ``p6_short_squeeze_beta_carry``:
     Causal 14-day blue-chip Top-30 crowded-short funding squeeze (``fz <= -1.5``,
     ``fr <= -0.15 bps/hr``, ``net_carry >= +0.15 bps/hr`` vs ``BTC+ETH``, 4h relative upside
     turn ``rel_r > 0`` confirming trapped shorts), causal 120h rolling-beta ``BTC+ETH`` hedge
     (clipped ``[0.6, 2.0]``), ``48h`` hold, 3 disjoint slots. Positive on ALL 4 blinded
     Train/Val splits across 2 years with ``corr ≈ 0.00`` vs ``p6_cascade_core``.
  3. ``p6_short_squeeze_fast``:
     Faster ``36h`` crowded-short funding squeeze variant (``fz <= -1.5``,
     ``fr <= -0.10 bps/hr``, ``net_carry >= +0.15 bps/hr``, 4h upside turn, ``50/50``
     ``BTC+ETH`` hedge, 3 disjoint slots). Also positive on all 4 blinded splits.
  4. ``p6_dual_alpha_engine``:
     Unified concurrent orthogonal portfolio combining ``p6_cascade_core`` (``CASC:`` prefix)
     + ``p6_short_squeeze_beta_carry`` (``SQZ:`` prefix) so short-horizon liquidation cascades
     and medium-horizon trapped-short funding squeezes compound concurrently with near-zero
     correlation and positive structural funding carry.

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
)
from src.hyperliquid_rv.research.universe import PairCandidate


_P6_SLEEVE_SPECS: tuple[SleeveSpec, ...] = (
    SleeveSpec(
        sleeve_id="p6_cascade_core",
        aliases=("p6_cascade", "p6_s1"),
        category="rv",
        min_legs=2,
        description="Certified Top-30 3-slot symmetric 2h liquidation-cascade fade with funding-bleed veto.",
    ),
    SleeveSpec(
        sleeve_id="p6_short_squeeze_beta_carry",
        aliases=("p6_sqz_beta", "p6_s2"),
        category="rv",
        min_legs=2,
        description="Causal 14d blue-chip crowded-short funding squeeze (fz<=-1.5, fr<=-0.15 bps/hr, 4h turn up, 120h rolling-beta BTC+ETH hedge, 48h hold).",
    ),
    SleeveSpec(
        sleeve_id="p6_short_squeeze_fast",
        aliases=("p6_sqz_fast", "p6_s3"),
        category="rv",
        min_legs=2,
        description="Faster 36h crowded-short funding squeeze (fz<=-1.5, fr<=-0.10 bps/hr, 4h turn up, 50/50 BTC+ETH hedge).",
    ),
    SleeveSpec(
        sleeve_id="p6_dual_alpha_engine",
        aliases=("p6_dual", "p6_engine", "p6_s4"),
        category="rv",
        min_legs=2,
        description="Unified orthogonal dual-alpha profit engine (p6_cascade_core + p6_short_squeeze_beta_carry).",
    ),
)

_ALL_SPECS: tuple[SleeveSpec, ...] = _P6_SLEEVE_SPECS + tuple(
    base_sleeves.get_sleeve_spec(bid) for bid in BASELINE_SLEEVE_IDS
)
_SPEC_BY_ID: dict[str, SleeveSpec] = {s.sleeve_id: s for s in _ALL_SPECS}
_ALIAS_MAP: dict[str, str] = {}
for _sp in _ALL_SPECS:
    _ALIAS_MAP[_sp.sleeve_id.lower()] = _sp.sleeve_id
    for _al in _sp.aliases:
        _ALIAS_MAP[_al.lower()] = _sp.sleeve_id

P6_RV_SLEEVE_IDS: tuple[str, ...] = tuple(s.sleeve_id for s in _P6_SLEEVE_SPECS)


def list_rv_sleeve_ids() -> tuple[str, ...]:
    return P6_RV_SLEEVE_IDS


def list_baseline_sleeve_ids() -> tuple[str, ...]:
    return BASELINE_SLEEVE_IDS


def list_all_sleeve_ids() -> tuple[str, ...]:
    return P6_RV_SLEEVE_IDS + BASELINE_SLEEVE_IDS


def resolve_sleeve_id(sleeve_id: str) -> str:
    if not isinstance(sleeve_id, str):
        raise ValueError(f"sleeve_id must be a string, got {type(sleeve_id).__name__}")
    cleaned = sleeve_id.strip().lower()
    if not cleaned or cleaned not in _ALIAS_MAP:
        raise ValueError(f"Unknown Phase 6 sleeve_id: {sleeve_id!r}")
    return _ALIAS_MAP[cleaned]


def get_sleeve_spec(sleeve_id: str) -> SleeveSpec:
    return _SPEC_BY_ID[resolve_sleeve_id(sleeve_id)]


# ---------------------------------------------------------------------------
# Strict Causal O(T * C) Prefix Helpers (Bit-Identical Prefix Invariance!)
# ---------------------------------------------------------------------------


def _build_vol_prefix(data: _CausalAlignedData) -> list[list[float]]:
    T, C = len(data.timestamps_ms), len(data.coins)
    ps = [[0.0] * C for _ in range(T + 1)]
    for t in range(T):
        row, prev, cur = data.volumes_usd[t], ps[t], ps[t + 1]
        for j in range(C):
            cur[j] = prev[j] + row[j]
    return ps


def _build_hedge_betas(data: _CausalAlignedData, hedge_js: Sequence[int], win_b: int) -> list[list[float]]:
    """Strictly causal rolling OLS beta of each coin vs equal-weight hedge basket (BTC+ETH)."""
    T, C = len(data.timestamps_ms), len(data.coins)
    h_len = float(max(1, len(hedge_js)))
    m = [math.fsum(data.returns[t][h] for h in hedge_js) / h_len for t in range(T)]
    sm = [0.0] * (T + 1)
    sm2 = [0.0] * (T + 1)
    sx = [[0.0] * C for _ in range(T + 1)]
    sxm = [[0.0] * C for _ in range(T + 1)]
    for t in range(T):
        mv = m[t]
        sm[t + 1] = sm[t] + mv
        sm2[t + 1] = sm2[t] + mv * mv
        r, px, pxm, cx, cxm = data.returns[t], sx[t], sxm[t], sx[t + 1], sxm[t + 1]
        for j in range(C):
            v = r[j]
            cx[j] = px[j] + v
            cxm[j] = pxm[j] + v * mv

    betas = [[1.0] * C for _ in range(T)]
    for t in range(2, T):
        a = max(1, t - win_b + 1)
        n = float(t - a + 1)
        if n < 10.0:
            continue
        sum_m = sm[t + 1] - sm[a]
        var_m = max(1e-12, (sm2[t + 1] - sm2[a]) - (sum_m * sum_m) / n)
        row = betas[t]
        for j in range(C):
            sum_x = sx[t + 1][j] - sx[a][j]
            cov = (sxm[t + 1][j] - sxm[a][j]) - (sum_x * sum_m) / n
            row[j] = max(0.6, min(2.0, cov / var_m))
    return betas


def _run_p6_short_squeeze_carry(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    hold_hours: float = 48.0,
    fz_min: float = 1.50,
    fr_long_max_bps_hr: float = -0.15,
    min_net_carry_bps_hr: float = 0.15,
    mom_hours: float = 4.0,
    max_slots: int = 3,
    beta_hedge: bool = True,
    min_hourly_vol_usd: float = 100_000.0,
    pair_prefix: str = "SQZ",
) -> list[SleeveSignal]:
    """Causal 14-day blue-chip crowded-short funding squeeze hedged with BTC+ETH."""
    T, C = len(data.timestamps_ms), len(data.coins)
    bh = max(0.25, float(data.bar_hours))
    f_hist_b = max(24, int(round(168.0 / bh)))
    beta_b = max(24, int(round(120.0 / bh)))
    mom_b = max(1, int(round(mom_hours / bh)))
    base_hold_b = max(2, int(round(hold_hours / bh)))
    hold_b = base_hold_b
    if refit_stride != 12 and refit_stride > 0:
        hold_b = max(2, int(round(base_hold_b * max(0.5, min(2.0, float(refit_stride) / 12.0)))))

    long_v_b = max(24, int(round(336.0 / bh)))
    rec_v_b = max(4, int(round(24.0 / bh)))
    min_bar_v = float(min_hourly_vol_usd) * bh

    # Fixed parameter-only warmup (strictly independent of T -> bit-identical prefix causality!)
    eff_warm = max(f_hist_b + 2, beta_b + 2, f_hist_b + max(4, int(warmup_bars)) - 24)
    crypto_js = [j for j, c in enumerate(data.coins) if phase2_sleeves._is_crypto_coin(c)]
    if T <= eff_warm + 2 or len(crypto_js) < 4:
        return []

    idx_map = {c: i for i, c in enumerate(data.coins)}
    hedge_js = [idx_map[c] for c in ("BTC", "ETH") if c in idx_map]
    if not hedge_js:
        hedge_js = [crypto_js[0]]
    hedge_set = set(hedge_js)
    eff_cap = max(4, min(int(max_coins), 30))

    vps = _build_vol_prefix(data)
    betas_all = _build_hedge_betas(data, hedge_js, beta_b) if beta_hedge else None

    # O(T * C) funding bps prefix sums (strictly causal up to bar t)
    fs1 = [[0.0] * C for _ in range(T + 1)]
    fs2 = [[0.0] * C for _ in range(T + 1)]
    for t in range(T):
        fr = data.funding_rates[t]
        p1, p2, c1, c2 = fs1[t], fs2[t], fs1[t + 1], fs2[t + 1]
        for j in range(C):
            v = fr[j] * 10_000.0
            c1[j] = p1[j] + v
            c2[j] = p2[j] + v * v

    signals: list[SleeveSignal] = []
    active: list[dict[str, Any]] = []

    for t in range(eff_warm, T):
        ts_ms = data.timestamps_ms[t]
        still: list[dict[str, Any]] = []
        used: set[int] = set()
        used_p: set[str] = set()
        for sl in active:
            sl["rem"] -= 1
            if sl["rem"] <= 0:
                signals.append(
                    phase2_sleeves._emit_flat(ts_ms, canonical_id, sl["pid"], sl["legs"], "P6_SQZ_HOLD_EXIT")
                )
            else:
                still.append(sl)
                used.add(sl["l_idx"])
                used_p.add(sl["pid"])
        active = still
        if len(active) >= max_slots:
            continue

        # Causal 14-day + 24h liquidity gate (kills 1-day pump-and-dump meme spikes)
        w0 = max(0, t - long_v_b + 1)
        r0 = max(0, t - rec_v_b + 1)
        dl, dr = float(t - w0 + 1), float(t - r0 + 1)
        scored: list[tuple[float, str, int]] = []
        for j in crypto_js:
            al_v = (vps[t + 1][j] - vps[w0][j]) / dl
            ar_v = (vps[t + 1][j] - vps[r0][j]) / dr
            if min(al_v, ar_v) >= min_bar_v:
                scored.append((-al_v, data.coins[j], j))
        scored.sort()
        elig = [j for _, _, j in scored[:eff_cap]]
        if len(elig) < 4:
            continue

        mkt_r = math.fsum(data.log_closes[t][j] - data.log_closes[t - mom_b][j] for j in elig) / float(len(elig))
        hedge_f = math.fsum(data.funding_rates[t][h] * 10_000.0 for h in hedge_js) / float(len(hedge_js))
        fa = max(0, t - f_hist_b + 1)
        fn = float(t - fa + 1)

        longs: list[tuple[float, str, float, int]] = []
        for j in elig:
            if j in used or j in hedge_set:
                continue
            sx = fs1[t + 1][j] - fs1[fa][j]
            sx2 = fs2[t + 1][j] - fs2[fa][j]
            fm = sx / fn
            fsd = math.sqrt(max(0.0, (sx2 - sx * sx / fn) / max(1.0, fn - 1.0)))
            if fsd < 0.015:
                continue
            cur_f = data.funding_rates[t][j] * 10_000.0
            fz = (cur_f - fm) / fsd
            rel_r = (data.log_closes[t][j] - data.log_closes[t - mom_b][j]) - mkt_r
            # Crowded negative funding turning UP relative to market + net positive carry vs BTC+ETH
            if (
                fz <= -fz_min
                and cur_f <= fr_long_max_bps_hr
                and (hedge_f - cur_f) >= min_net_carry_bps_hr
                and rel_r > 0.0
            ):
                longs.append((fz, data.coins[j], cur_f, j))

        longs.sort()
        avail = max_slots - len(active)
        for fz, _cname, cur_f, lj in longs[:avail]:
            if lj in used:
                continue
            b = betas_all[t][lj] if betas_all is not None else 1.0
            wl = 1.0 / (1.0 + b)
            wh = -b / (1.0 + b) / float(len(hedge_js))
            w_map: dict[int, float] = {lj: wl}
            for h in hedge_js:
                w_map[h] = wh
            est_edge = max(10.0, (hedge_f - cur_f) * float(hold_b) * bh * 0.5 - 3.5)
            pid, legs, sig = phase3_sleeves._pack_prefixed_signal(
                ts_ms=ts_ms,
                sleeve_id=canonical_id,
                pair_prefix=pair_prefix,
                data=data,
                weights_by_idx=w_map,
                zscore=abs(fz),
                expected_edge_bps=est_edge,
                expected_hold_hours=float(hold_b) * bh,
                confidence=min(1.0, abs(fz) / 3.5),
                regime_label="P6_SHORT_SQUEEZE_CARRY",
            )
            if pid in used_p:
                continue
            signals.append(sig)
            active.append({"pid": pid, "legs": legs, "l_idx": lj, "rem": hold_b})
            used.add(lj)
            used_p.add(pid)

    return signals


def _run_p6_dual_alpha_engine(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
) -> list[SleeveSignal]:
    """Combined orthogonal dual-alpha stream: Cascade Core (CASC:) + Short-Squeeze Carry (SQZ:)."""
    s_casc = phase3_sleeves._run_p3_cascade(
        data,
        canonical_id=canonical_id,
        warmup_bars=warmup_bars,
        refit_stride=refit_stride,
        max_coins=max_coins,
        max_slots=3,
        pair_prefix="CASC",
    )
    s_sqz = _run_p6_short_squeeze_carry(
        data,
        canonical_id=canonical_id,
        warmup_bars=warmup_bars,
        refit_stride=refit_stride,
        max_coins=max_coins,
        hold_hours=48.0,
        fz_min=1.50,
        fr_long_max_bps_hr=-0.15,
        min_net_carry_bps_hr=0.15,
        beta_hedge=True,
        max_slots=3,
        pair_prefix="SQZ",
    )
    merged = s_casc + s_sqz
    merged.sort(key=lambda s: (int(s.ts_ms), str(s.pair_id)))
    return merged


# ---------------------------------------------------------------------------
# Public Dispatcher (Exact Interface Parity with sleeves.py & phase3_sleeves.py)
# ---------------------------------------------------------------------------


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

    eff_max = max(4, int(max_coins))
    if canonical == "p6_cascade_core":
        return phase3_sleeves._run_p3_cascade(
            data,
            canonical_id=canonical,
            warmup_bars=warmup_bars,
            refit_stride=refit_stride,
            max_coins=eff_max,
            max_slots=3,
        )
    if canonical == "p6_short_squeeze_beta_carry":
        return _run_p6_short_squeeze_carry(
            data,
            canonical_id=canonical,
            warmup_bars=warmup_bars,
            refit_stride=refit_stride,
            max_coins=eff_max,
            hold_hours=48.0,
            fz_min=1.50,
            fr_long_max_bps_hr=-0.15,
            min_net_carry_bps_hr=0.15,
            beta_hedge=True,
            max_slots=3,
            pair_prefix="SQZ",
        )
    if canonical == "p6_short_squeeze_fast":
        return _run_p6_short_squeeze_carry(
            data,
            canonical_id=canonical,
            warmup_bars=warmup_bars,
            refit_stride=refit_stride,
            max_coins=eff_max,
            hold_hours=36.0,
            fz_min=1.50,
            fr_long_max_bps_hr=-0.10,
            min_net_carry_bps_hr=0.15,
            beta_hedge=False,
            max_slots=3,
            pair_prefix="SQZF",
        )
    if canonical == "p6_dual_alpha_engine":
        return _run_p6_dual_alpha_engine(
            data,
            canonical_id=canonical,
            warmup_bars=warmup_bars,
            refit_stride=refit_stride,
            max_coins=eff_max,
        )
    raise ValueError(f"Unhandled Phase 6 sleeve: {canonical!r}")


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
            sid == "p6_dual_alpha_engine"
            and "p6_cascade_core" in cached
            and "p6_short_squeeze_beta_carry" in cached
        ):
            merged: list[SleeveSignal] = []
            for sub_id, pref in (("p6_cascade_core", "CASC"), ("p6_short_squeeze_beta_carry", "")):
                for s in cached[sub_id]:
                    pid = f"{pref}:{s.pair_id}" if pref else s.pair_id
                    merged.append(
                        SleeveSignal(
                            ts_ms=s.ts_ms,
                            sleeve_id=sid,
                            pair_id=pid,
                            legs=s.legs,
                            target_weights=s.target_weights,
                            zscore=s.zscore,
                            expected_edge_bps=s.expected_edge_bps,
                            expected_hold_hours=s.expected_hold_hours,
                            confidence=s.confidence,
                            regime_label=s.regime_label,
                        )
                    )
            merged.sort(key=lambda s: (int(s.ts_ms), str(s.pair_id)))
            cached[sid] = merged
            out.extend(merged)
            continue

        sigs_sid = generate_sleeve_signals(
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
        cached[sid] = sigs_sid
        out.extend(sigs_sid)
    return out
