"""Pure-Python 3.12 stdlib Phase 3 Orthogonal Maker-First Relative-Value & Carry Sleeves.

Builds on Phase 2 empirical findings without modifying or disturbing certified M1-M7
baseline modules (``sleeves.py``) or Phase 2 artifacts (``phase2_sleeves.py``).

Structural upgrades engineered strictly from blinded Pre-Holdout (Train+Val) diagnostics:
  1. ``p3_cascade_liquid_pair``:
     Top-30 liquid crypto tier (>= $100k/hr trailing ADV), funding-bleed entry veto
     (<= 0.50 bps/hr adverse carry), preserves full right-tail rebound hold (no premature TP/SL).
  2. ``p3_cascade_liquid_basket``:
     Top-30 liquid diversified 3-slot vol-parity cascade fade with funding-bleed veto.
  3. ``p3_structural_coint_pairs``:
     Top-25 liquid Engle-Granger cointegration pairs (corr >= 0.68, EG p <= 0.06,
     4 <= HL <= 96 bars, z_enter = 2.0, funding veto) with up to 2 coin-disjoint
     concurrent slots (full 100% notional on single fire, balanced split on 2-slot overlap).
  4. ``p3_beta_neutral_funding_carry``:
     Causal 120h rolling-beta hedged negative-funding carry (w_hedge = -beta_alt_vs_btc_eth
     clipped to [0.6, 2.2]), >= 0.25 bps/hr net funding entry / >= 0.05 bps/hr keep hysteresis,
     falling-knife -2sigma filter; designed for strict post-only ``Alo`` (no taker chase).
  5. ``p3_orthogonal_portfolio``:
     Unified causal multi-sleeve stream combining ``p3_cascade_liquid_pair`` +
     ``p3_structural_coint_pairs`` + ``p3_beta_neutral_funding_carry`` with prefix-tagged
     disjoint ``pair_id``s so ``simulate_signals_backtest`` executes all 3 orthogonal sleeves
     concurrently without slot collisions.

Plus the 4 canonical simple baselines delegated directly to ``sleeves.py``.
"""

from __future__ import annotations

from itertools import combinations
import math
from typing import Any, Mapping, Optional, Sequence

from src.hyperliquid_rv.exchange.specs import ExchangeSpecsRegistry, FeeSchedule
from src.hyperliquid_rv.research import phase2_sleeves
from src.hyperliquid_rv.research import sleeves as base_sleeves
from src.hyperliquid_rv.research import stats as _default_stats
from src.hyperliquid_rv.research.sleeves import (
    BASELINE_SLEEVE_IDS,
    SleeveSignal,
    SleeveSpec,
    _CausalAlignedData,
    _prepare_causal_data,
    _sample_mean_std,
)
from src.hyperliquid_rv.research.universe import PairCandidate


_EPS: float = 1e-12


_P3_SLEEVE_SPECS: tuple[SleeveSpec, ...] = (
    SleeveSpec(
        sleeve_id="p3_cascade_liquid_pair",
        aliases=("p3_cascade_pair", "p3_s1"),
        category="rv",
        min_legs=2,
        description="Top-30 liquid crypto (>= $100k/hr) cascade dislocation pair fade with funding-bleed veto.",
    ),
    SleeveSpec(
        sleeve_id="p3_cascade_liquid_basket",
        aliases=("p3_cascade_basket", "p3_s2"),
        category="rv",
        min_legs=2,
        description="Top-30 liquid diversified multi-slot cascade dislocation fade with funding-bleed veto.",
    ),
    SleeveSpec(
        sleeve_id="p3_structural_coint_pairs",
        aliases=("p3_coint", "p3_s3"),
        category="rv",
        min_legs=2,
        description="Top-25 liquid Engle-Granger structural cointegration pairs (2 coin-disjoint slots, funding veto).",
    ),
    SleeveSpec(
        sleeve_id="p3_beta_neutral_funding_carry",
        aliases=("p3_beta_carry", "p3_s4"),
        category="carry_overlay",
        min_legs=2,
        description="Causal rolling-beta hedged negative-funding carry (>= 0.25 bps/hr) for strict post-only Alo.",
    ),
    SleeveSpec(
        sleeve_id="p3_orthogonal_portfolio",
        aliases=("p3_portfolio", "p3_s5"),
        category="rv",
        min_legs=2,
        description="Unified orthogonal 3-sleeve portfolio (Cascade Pair + Structural Coint + Beta-Neutral Carry).",
    ),
)

_ALL_SPECS: tuple[SleeveSpec, ...] = _P3_SLEEVE_SPECS + tuple(
    base_sleeves.get_sleeve_spec(bid) for bid in BASELINE_SLEEVE_IDS
)
_SPEC_BY_ID: dict[str, SleeveSpec] = {s.sleeve_id: s for s in _ALL_SPECS}
_ALIAS_MAP: dict[str, str] = {}
for _sp in _ALL_SPECS:
    _ALIAS_MAP[_sp.sleeve_id.lower()] = _sp.sleeve_id
    for _al in _sp.aliases:
        _ALIAS_MAP[_al.lower()] = _sp.sleeve_id

P3_RV_SLEEVE_IDS: tuple[str, ...] = tuple(s.sleeve_id for s in _P3_SLEEVE_SPECS)


def list_rv_sleeve_ids() -> tuple[str, ...]:
    return P3_RV_SLEEVE_IDS


def list_baseline_sleeve_ids() -> tuple[str, ...]:
    return BASELINE_SLEEVE_IDS


def list_all_sleeve_ids() -> tuple[str, ...]:
    return P3_RV_SLEEVE_IDS + BASELINE_SLEEVE_IDS


def resolve_sleeve_id(sleeve_id: str) -> str:
    if not isinstance(sleeve_id, str):
        raise ValueError(f"sleeve_id must be a string, got {type(sleeve_id).__name__}")
    cleaned = sleeve_id.strip().lower()
    if not cleaned or cleaned not in _ALIAS_MAP:
        raise ValueError(f"Unknown Phase 3 sleeve_id: {sleeve_id!r}")
    return _ALIAS_MAP[cleaned]


def get_sleeve_spec(sleeve_id: str) -> SleeveSpec:
    return _SPEC_BY_ID[resolve_sleeve_id(sleeve_id)]


def _pack_prefixed_signal(
    *,
    ts_ms: int,
    sleeve_id: str,
    pair_prefix: str,
    data: _CausalAlignedData,
    weights_by_idx: Mapping[int, float],
    zscore: float,
    expected_edge_bps: float,
    expected_hold_hours: float,
    confidence: float,
    regime_label: str,
) -> tuple[str, tuple[str, ...], SleeveSignal]:
    pid, legs, sig = phase2_sleeves._pack_basket_signal(
        ts_ms=ts_ms,
        sleeve_id=sleeve_id,
        data=data,
        weights_by_idx=weights_by_idx,
        zscore=zscore,
        expected_edge_bps=expected_edge_bps,
        expected_hold_hours=expected_hold_hours,
        confidence=confidence,
        regime_label=regime_label,
    )
    if pair_prefix:
        pref_pid = f"{pair_prefix}:{pid}"
        sig = SleeveSignal(
            ts_ms=sig.ts_ms,
            sleeve_id=sig.sleeve_id,
            pair_id=pref_pid,
            legs=sig.legs,
            target_weights=sig.target_weights,
            zscore=sig.zscore,
            expected_edge_bps=sig.expected_edge_bps,
            expected_hold_hours=sig.expected_hold_hours,
            confidence=sig.confidence,
            regime_label=sig.regime_label,
        )
        return pref_pid, legs, sig
    return pid, legs, sig


# ---------------------------------------------------------------------------
# Phase 3 Sleeve Implementations (Strict Point-In-Time Causality)
# ---------------------------------------------------------------------------


def _run_p3_cascade(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    max_slots: int = 1,
    min_hourly_vol_usd: float = 100_000.0,
    max_funding_bleed_bps_hr: float = 0.50,
    pair_prefix: str = "",
) -> list[SleeveSignal]:
    """Top-30 liquid crypto cascade dislocation fade with funding-bleed veto (no premature TP/SL)."""
    T = len(data.timestamps_ms)
    if data.bar_hours <= 0.5:
        lb_b, base_hold_b, vol_win, vavg_win = 4, 12, 96, 48
        z_min, vol_mult = 2.0, 1.0
    elif data.bar_hours <= 2.0:
        lb_b, base_hold_b, vol_win, vavg_win = 2, 8, 72, 48
        z_min, vol_mult = 2.25, 1.25
    else:
        lb_b, base_hold_b, vol_win, vavg_win = 2, 6, 36, 24
        z_min, vol_mult = 2.0, 1.0

    hold_b = base_hold_b
    if refit_stride != 12 and refit_stride > 0:
        hold_b = max(4, int(round(base_hold_b * max(0.5, min(2.0, float(refit_stride) / 12.0)))))

    # Fixed parameter-only warmup (strictly independent of series length T)
    eff_warm = max(vol_win, vol_win + max(4, int(warmup_bars)) - 24)
    if T <= eff_warm + 2 or len(data.coins) < 2:
        return []

    eff_cap = max(2, min(int(max_coins), 30))
    f_win_bars = max(2, int(round(8.0 / max(0.25, float(data.bar_hours)))))
    signals: list[SleeveSignal] = []
    active: list[dict[str, Any]] = []

    for t in range(eff_warm, T):
        ts_ms = data.timestamps_ms[t]
        still_open: list[dict[str, Any]] = []
        used_coins: set[int] = set()
        used_pids: set[str] = set()
        for slot in active:
            slot["rem"] -= 1
            if slot["rem"] <= 0:
                signals.append(
                    phase2_sleeves._emit_flat(ts_ms, canonical_id, slot["pid"], slot["legs"], "P3_CASCADE_HOLD_EXIT")
                )
            else:
                still_open.append(slot)
                used_coins.add(slot["l_idx"])
                used_coins.add(slot["s_idx"])
                used_pids.add(slot["pid"])
        active = still_open

        if len(active) >= max_slots:
            continue

        elig_all = phase2_sleeves._causal_eligible_crypto_indices(
            data, t, eff_cap, vol_lookback=vavg_win, min_hourly_vol_usd=min_hourly_vol_usd
        )
        if len(elig_all) < 2 or t < lb_b + 2:
            continue

        # Compute market shock across full eligible tier (independent of currently open slots)
        mkt_r = math.fsum(data.log_closes[t][j] - data.log_closes[t - lb_b][j] for j in elig_all) / float(len(elig_all))
        v_start = max(0, t - vavg_win)
        v_len = float(max(1, t - v_start))
        f_start = max(0, t - f_win_bars + 1)
        f_len = float(t - f_start + 1)

        cands: list[tuple[float, float, float, int]] = []
        for j in elig_all:
            if j in used_coins:
                continue
            avg_v = math.fsum(data.volumes_usd[u][j] for u in range(v_start, t)) / v_len
            cur_v = math.fsum(data.volumes_usd[u][j] for u in range(t - lb_b + 1, t + 1)) / float(lb_b)
            if avg_v <= 0.0 or cur_v < vol_mult * avg_v:
                continue
            sd_j = phase2_sleeves._rolling_vol(data, t, j, vol_win)
            rel_r = (data.log_closes[t][j] - data.log_closes[t - lb_b][j]) - mkt_r
            z_j = rel_r / (sd_j * math.sqrt(float(lb_b)))
            fr_bps_hr = (math.fsum(data.funding_rates[u][j] for u in range(f_start, t + 1)) / f_len) * 10_000.0
            cands.append((z_j, sd_j, fr_bps_hr, j))

        if len(cands) < 2:
            continue
        cands.sort(key=lambda x: (x[0], data.coins[x[3]]))

        long_cands = [c for c in cands if c[0] <= -z_min and c[2] <= max_funding_bleed_bps_hr]
        short_cands = [c for c in reversed(cands) if c[0] >= z_min and c[2] >= -max_funding_bleed_bps_hr]
        if not long_cands or not short_cands:
            continue

        slots_avail = max_slots - len(active)
        for lc, sc in zip(long_cands[:slots_avail], short_cands[:slots_avail]):
            lz, lsd, lfr, lj = lc
            sz, ssd, sfr, sj = sc
            if lj == sj or lj in used_coins or sj in used_coins:
                continue
            # Require combined net pair funding carry >= -max_funding_bleed_bps_hr
            net_fr_bps_hr = 0.5 * (sfr - lfr)
            if net_fr_bps_hr < -max_funding_bleed_bps_hr:
                continue
            avg_z = 0.5 * (abs(lz) + abs(sz))
            avg_sd_bps = 0.5 * (lsd + ssd) * 10_000.0
            est_edge = max(0.0, 0.35 * avg_z * avg_sd_bps * math.sqrt(float(lb_b)) - 3.5)
            pid, legs, sig = _pack_prefixed_signal(
                ts_ms=ts_ms,
                sleeve_id=canonical_id,
                pair_prefix=pair_prefix,
                data=data,
                weights_by_idx={lj: 0.5, sj: -0.5},
                zscore=avg_z,
                expected_edge_bps=est_edge,
                expected_hold_hours=float(hold_b) * float(data.bar_hours),
                confidence=min(1.0, avg_z / 4.0),
                regime_label="P3_CASCADE_LIQUID_FADE",
            )
            if pid in used_pids:
                continue
            signals.append(sig)
            active.append({"pid": pid, "legs": legs, "l_idx": lj, "s_idx": sj, "rem": hold_b})
            used_coins.add(lj)
            used_coins.add(sj)
            used_pids.add(pid)

    return signals


def _run_p3_structural_coint(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    stats_mod: Any,
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    max_slots: int = 2,
    pair_prefix: str = "",
) -> list[SleeveSignal]:
    """Top-25 liquid Engle-Granger structural cointegration pairs (up to 2 disjoint slots)."""
    T = len(data.timestamps_ms)
    bh = max(1.0 / 60.0, float(data.bar_hours))
    win_len = 240 if bh <= 1.5 else 180
    eff_warm = max(win_len, win_len + max(4, int(warmup_bars)) - 24)
    if T <= eff_warm + 4 or len(data.coins) < 2:
        return []

    scan_stride = max(12, int(round(48.0 / bh)))
    if refit_stride != 12 and refit_stride > 0:
        scan_stride = max(12, int(round(scan_stride * max(0.5, min(2.0, float(refit_stride) / 12.0)))))
    max_hold = max(18, int(round(96.0 / bh)))
    corr_win = min(120, win_len)
    eff_cap = max(2, min(int(max_coins), 25))

    signals: list[SleeveSignal] = []
    active: list[dict[str, Any]] = []
    ranked_pairs: list[tuple[int, int, float, float, float, float]] = []

    for t in range(eff_warm, T):
        ts_ms = data.timestamps_ms[t]
        if (t - eff_warm) % scan_stride == 0:
            elig = phase2_sleeves._causal_eligible_crypto_indices(
                data, t, eff_cap, vol_lookback=24, min_hourly_vol_usd=100_000.0
            )
            cands: list[tuple[float, float, int, int, float, float, float, float]] = []
            w0 = max(0, t - win_len + 1)
            c0 = max(1, t - corr_win + 1)
            # Precompute per-coin return vectors, means, stds & price slices ONCE per scan (bit-identical)
            ret_cache: dict[int, tuple[list[float], float, float]] = {}
            close_cache: dict[int, list[float]] = {}
            for k_idx in elig:
                rk = [data.returns[u][k_idx] for u in range(c0, t + 1)]
                mk, sdk = _sample_mean_std(rk)
                if sdk > 1e-10:
                    ret_cache[k_idx] = (rk, mk, sdk)
                    close_cache[k_idx] = [data.closes[u][k_idx] for u in range(w0, t + 1)]
            valid_elig = [k_idx for k_idx in elig if k_idx in ret_cache]
            for i, j in combinations(valid_elig, 2):
                ri, mi, sdi = ret_cache[i]
                rj, mj, sdj = ret_cache[j]
                corr = math.fsum((a - mi) * (b - mj) for a, b in zip(ri, rj)) / max(_EPS, (len(ri) - 1) * sdi * sdj)
                if corr < 0.68:
                    continue
                ry = close_cache[i]
                rx = close_cache[j]
                try:
                    eg = stats_mod.engle_granger_test(ry, rx)
                except Exception:
                    continue
                beta = float(eg.betas[0]) if eg.betas else 1.0
                if eg.p_value > 0.06 or not (0.35 <= beta <= 2.85):
                    continue
                sp = [data.log_closes[u][i] - eg.alpha - beta * data.log_closes[u][j] for u in range(w0, t + 1)]
                try:
                    ou = stats_mod.ou_half_life(sp)
                except Exception:
                    continue
                if not math.isfinite(ou.half_life_bars) or not (4.0 <= ou.half_life_bars <= 96.0):
                    continue
                mu_s, sd_s = _sample_mean_std(sp)
                if sd_s * 10_000.0 < 35.0:
                    continue
                cands.append((float(eg.p_value), -corr, i, j, float(eg.alpha), beta, mu_s, sd_s))
            cands.sort()
            ranked_pairs = [(i, j, a, b, m, s) for _, _, i, j, a, b, m, s in cands[:18]]

        still_open: list[dict[str, Any]] = []
        used_coins: set[int] = set()
        used_pids: set[str] = set()
        for act in active:
            act["held"] += 1
            i, j = act["i"], act["j"]
            sp_t = data.log_closes[t][i] - act["alpha"] - act["beta"] * data.log_closes[t][j]
            z_t = (sp_t - act["mu"]) / act["sd"]
            d = act["dir"]
            if (d == 1 and z_t >= -0.25) or (d == -1 and z_t <= 0.25) or abs(z_t) >= 4.5 or act["held"] >= max_hold:
                signals.append(phase2_sleeves._emit_flat(ts_ms, canonical_id, act["pid"], act["legs"], "P3_COINT_EXIT"))
            else:
                still_open.append(act)
                used_coins.add(i)
                used_coins.add(j)
                used_pids.add(act["pid"])
        active = still_open

        if len(active) >= max_slots:
            continue

        entry_cands: list[tuple[float, int, int, int, float, float, float, float]] = []
        for i, j, alpha, beta, mu_s, sd_s in ranked_pairs:
            if i in used_coins or j in used_coins:
                continue
            sp_t = data.log_closes[t][i] - alpha - beta * data.log_closes[t][j]
            z_t = (sp_t - mu_s) / sd_s
            if 2.0 <= abs(z_t) < 4.25:
                d = -1 if z_t > 0.0 else 1
                wi = d / (1.0 + beta)
                wj = -d * beta / (1.0 + beta)
                f0 = max(0, t - 11)
                fr_i = math.fsum(data.funding_rates[u][i] for u in range(f0, t + 1)) / float(t - f0 + 1)
                fr_j = math.fsum(data.funding_rates[u][j] for u in range(f0, t + 1)) / float(t - f0 + 1)
                if (-wi * fr_i - wj * fr_j) * 10_000.0 * 48.0 < -8.0:
                    continue
                entry_cands.append((abs(z_t), d, i, j, alpha, beta, mu_s, sd_s))
        entry_cands.sort(key=lambda x: (-x[0], data.coins[x[2]], data.coins[x[3]]))

        for az, d, i, j, alpha, beta, mu_s, sd_s in entry_cands:
            if len(active) >= max_slots:
                break
            if i in used_coins or j in used_coins:
                continue
            wi = d / (1.0 + beta)
            wj = -d * beta / (1.0 + beta)
            pid, legs, sig = _pack_prefixed_signal(
                ts_ms=ts_ms,
                sleeve_id=canonical_id,
                pair_prefix=pair_prefix,
                data=data,
                weights_by_idx={i: wi, j: wj},
                zscore=float(-d * az),
                expected_edge_bps=max(0.0, (az - 0.25) * sd_s * 10_000.0 - 3.5),
                expected_hold_hours=float(max_hold) * bh * 0.5,
                confidence=min(1.0, az / 4.0),
                regime_label="P3_STRUCTURAL_COINT_PAIR",
            )
            if pid in used_pids:
                continue
            signals.append(sig)
            active.append({
                "i": i, "j": j, "dir": d, "alpha": alpha, "beta": beta,
                "mu": mu_s, "sd": sd_s, "held": 0, "pid": pid, "legs": legs,
            })
            used_coins.add(i)
            used_coins.add(j)
            used_pids.add(pid)

    return signals


def _run_p3_beta_neutral_carry(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    min_carry_bps_hr: float = 0.25,
    keep_carry_bps_hr: float = 0.05,
    pair_prefix: str = "",
) -> list[SleeveSignal]:
    """Causal rolling-beta hedged negative-funding carry designed for strict post-only Alo."""
    T = len(data.timestamps_ms)
    bh = max(1.0 / 60.0, float(data.bar_hours))
    rebal_b = max(4, int(round(24.0 / bh)))
    if refit_stride != 12 and refit_stride > 0:
        rebal_b = max(4, int(round(rebal_b * max(0.5, min(2.0, float(refit_stride) / 12.0)))))
    fund_b = max(4, int(round(24.0 / bh)))
    beta_b = max(24, int(round(120.0 / bh)))

    eff_warm = max(beta_b + 2, beta_b + max(4, int(warmup_bars)) - 20)
    if T <= eff_warm + 2 or len(data.coins) < 3:
        return []

    coin_to_idx = {c: i for i, c in enumerate(data.coins)}
    hedge_idxs = [coin_to_idx[c] for c in ("BTC", "ETH") if c in coin_to_idx]
    if not hedge_idxs:
        hedge_idxs = [0]
    hedge_set = set(hedge_idxs)
    eff_cap = max(3, min(int(max_coins), 35))

    signals: list[SleeveSignal] = []
    open_pid: Optional[str] = None
    open_legs: tuple[str, ...] = ()
    open_longs: set[int] = set()

    for t in range(eff_warm, T):
        if (t - eff_warm) % rebal_b != 0:
            continue
        ts_ms = data.timestamps_ms[t]
        elig = phase2_sleeves._causal_eligible_crypto_indices(
            data, t, eff_cap, vol_lookback=fund_b, min_hourly_vol_usd=100_000.0
        )
        cand_idxs = [j for j in elig if j not in hedge_set]
        if not cand_idxs:
            continue

        w0 = max(1, t - beta_b + 1)
        h_rets = [
            math.fsum(data.returns[u][h] for h in hedge_idxs) / float(len(hedge_idxs))
            for u in range(w0, t + 1)
        ]
        mh, sdh = _sample_mean_std(h_rets)
        vh = max(1e-12, sdh * sdh)

        eff_f = min(fund_b, t)
        hedge_fr = math.fsum(
            math.fsum(data.funding_rates[u][h] for u in range(t - eff_f + 1, t + 1)) / float(eff_f)
            for h in hedge_idxs
        ) / float(len(hedge_idxs))

        betas: dict[int, float] = {}
        net_carry_bps: dict[int, float] = {}
        stab_ok: dict[int, bool] = {}
        for j in cand_idxs:
            jr = [data.returns[u][j] for u in range(w0, t + 1)]
            mj, sdj = _sample_mean_std(jr)
            cov = math.fsum((a - mj) * (b - mh) for a, b in zip(jr, h_rets)) / max(1, len(jr) - 1)
            beta = max(0.6, min(2.2, cov / vh))
            betas[j] = beta
            avg_fr_j = math.fsum(data.funding_rates[u][j] for u in range(t - eff_f + 1, t + 1)) / float(eff_f)
            wj = 1.0 / (1.0 + beta)
            wh = -beta / (1.0 + beta)
            net_carry_bps[j] = (-wj * avg_fr_j - wh * hedge_fr) * 10_000.0
            ret_24h = data.log_closes[t][j] - data.log_closes[max(0, t - eff_f)][j]
            stab_ok[j] = ret_24h > -2.0 * max(1e-4, sdj) * math.sqrt(float(eff_f))

        scored = sorted(cand_idxs, key=lambda j: (-net_carry_bps[j], data.coins[j]))
        kept = [j for j in scored if j in open_longs and net_carry_bps[j] >= keep_carry_bps_hr]
        selected = list(kept)
        for j in scored:
            if len(selected) >= 3:
                break
            if j not in selected and net_carry_bps[j] >= min_carry_bps_hr and stab_ok[j]:
                selected.append(j)
        selected = selected[:3]

        if not selected:
            if open_pid is not None:
                signals.append(phase2_sleeves._emit_flat(ts_ms, canonical_id, open_pid, open_legs, "P3_CARRY_FLAT"))
                open_pid, open_legs, open_longs = None, (), set()
            continue

        new_set = set(selected)
        if open_pid is not None and new_set == open_longs:
            continue
        if open_pid is not None:
            signals.append(phase2_sleeves._emit_flat(ts_ms, canonical_id, open_pid, open_legs, "P3_CARRY_REBAL"))

        w_map: dict[int, float] = {}
        total_beta = 0.0
        for j in selected:
            w_map[j] = 1.0 / float(len(selected))
            total_beta += betas[j] / float(len(selected))
        for h in hedge_idxs:
            w_map[h] = -total_beta / float(len(hedge_idxs))

        avg_c = math.fsum(net_carry_bps[j] for j in selected) / float(len(selected))
        pid, legs, sig = _pack_prefixed_signal(
            ts_ms=ts_ms,
            sleeve_id=canonical_id,
            pair_prefix=pair_prefix,
            data=data,
            weights_by_idx=w_map,
            zscore=avg_c * 5.0,
            expected_edge_bps=max(0.0, avg_c * 48.0 - 3.5),
            expected_hold_hours=48.0,
            confidence=min(1.0, max(0.0, avg_c * 48.0 / 25.0)),
            regime_label="P3_BETA_NEUTRAL_CARRY",
        )
        signals.append(sig)
        open_pid, open_legs, open_longs = pid, legs, new_set

    return signals


def _run_p3_orthogonal_portfolio(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    stats_mod: Any,
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
) -> list[SleeveSignal]:
    """Combined causal stream of the 3 orthogonal Phase 3 sleeves with disjoint pair prefixes."""
    s_casc = _run_p3_cascade(
        data,
        canonical_id=canonical_id,
        warmup_bars=warmup_bars,
        refit_stride=refit_stride,
        max_coins=max_coins,
        max_slots=1,
        pair_prefix="CASC",
    )
    s_coint = _run_p3_structural_coint(
        data,
        canonical_id=canonical_id,
        stats_mod=stats_mod,
        warmup_bars=warmup_bars,
        refit_stride=refit_stride,
        max_coins=max_coins,
        max_slots=2,
        pair_prefix="COINT",
    )
    s_carry = _run_p3_beta_neutral_carry(
        data,
        canonical_id=canonical_id,
        warmup_bars=warmup_bars,
        refit_stride=refit_stride,
        max_coins=max_coins,
        pair_prefix="CARRY",
    )
    merged = s_casc + s_coint + s_carry
    merged.sort(key=lambda s: (int(s.ts_ms), str(s.pair_id)))
    return merged


# ---------------------------------------------------------------------------
# Public Dispatcher (Exact Interface Parity with sleeves.py)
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
    interval: str = "4h",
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

    stats_mod = stats_module or _default_stats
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
    if canonical == "p3_cascade_liquid_pair":
        return _run_p3_cascade(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max, max_slots=1,
        )
    if canonical == "p3_cascade_liquid_basket":
        return _run_p3_cascade(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max, max_slots=3,
        )
    if canonical == "p3_structural_coint_pairs":
        return _run_p3_structural_coint(
            data, canonical_id=canonical, stats_mod=stats_mod,
            warmup_bars=warmup_bars, refit_stride=refit_stride, max_coins=eff_max, max_slots=2,
        )
    if canonical == "p3_beta_neutral_funding_carry":
        return _run_p3_beta_neutral_carry(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max,
        )
    if canonical == "p3_orthogonal_portfolio":
        return _run_p3_orthogonal_portfolio(
            data, canonical_id=canonical, stats_mod=stats_mod,
            warmup_bars=warmup_bars, refit_stride=refit_stride, max_coins=eff_max,
        )
    raise ValueError(f"Unhandled Phase 3 sleeve: {canonical!r}")


def generate_all_sleeve_signals(
    panel_or_store: Any,
    *,
    as_of_ts_ms: Optional[int] = None,
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, Any]] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    stats_module: Optional[Any] = None,
    regimes_module: Optional[Any] = None,
    sleeve_ids: Optional[Sequence[str]] = None,
    interval: str = "4h",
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
    cached_by_sid: dict[str, list[SleeveSignal]] = {}
    for sid in targets:
        if (
            sid == "p3_orthogonal_portfolio"
            and "p3_cascade_liquid_pair" in cached_by_sid
            and "p3_structural_coint_pairs" in cached_by_sid
            and "p3_beta_neutral_funding_carry" in cached_by_sid
        ):
            # Bit-identical reuse of the 3 orthogonal sub-sleeve streams (avoids 2x EG recomputation)
            merged: list[SleeveSignal] = []
            for sub_id, pref in (
                ("p3_cascade_liquid_pair", "CASC"),
                ("p3_structural_coint_pairs", "COINT"),
                ("p3_beta_neutral_funding_carry", "CARRY"),
            ):
                for s in cached_by_sid[sub_id]:
                    merged.append(
                        SleeveSignal(
                            ts_ms=s.ts_ms,
                            sleeve_id=sid,
                            pair_id=f"{pref}:{s.pair_id}",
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
            cached_by_sid[sid] = merged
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
        cached_by_sid[sid] = sigs_sid
        out.extend(sigs_sid)
    return out
