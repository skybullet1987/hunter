"""Pure-Python 3.12 stdlib Phase 2 Maker-First Relative-Value & Carry Sleeves.

Extends the validated hyperliquid_rv research architecture without modifying or
disturbing the certified M1-M6 baseline sleeves in ``sleeves.py``.

All 7 Phase 2 candidate sleeves are designed for:
  - Full eligible liquid crypto universe (removing M2's 8-coin mega-cap cap)
  - Taxonomy-aware crypto filtering (excluding non-crypto commodities like PAXG)
  - Low-turnover holding & rank-hysteresis tuned for Hyperliquid Tier-0 Alo fees
    (1.5 bps/leg = 3.0 bps gross pair round-trip)
  - Strict point-in-time causality (mutating/appending bars > t leaves every
    emitted SleeveSignal with ts_ms <= t bit-identical)

Registered Phase 2 candidate sleeves:
  1. p2_cascade_dislocation_pair     (2-leg vol-confirmed cascade fade, $250+ native)
  2. p2_cascade_dislocation_basket   (4-8 leg diversified vol-parity cascade fade)
  3. p2_xs_rel_strength_mom          (Low-turnover vol-adj cross-sectional relative strength)
  4. p2_mom_funding_carry            (Funding-tilted momentum / anti-crowding carry)
  5. p2_asymmetric_neg_funding_carry (Isolated long negative-funding carry vs BTC/ETH hedge)
  6. p2_pullback_in_trend_rv         (Multi-horizon pullback-in-trend + funding RV)
  7. p2_structural_coint_pairs       (Full-universe low-turnover cointegration pairs)

Plus the 4 canonical simple baselines delegated directly to ``sleeves.py``:
  B1. baseline_gatev_ssd
  B2. baseline_static_spread
  B3. baseline_naive_momentum
  B4. baseline_buy_hold_pair
"""

from __future__ import annotations

from itertools import combinations
import math
from typing import Any, Mapping, Optional, Sequence

from src.hyperliquid_rv.exchange.specs import ExchangeSpecsRegistry, FeeSchedule
from src.hyperliquid_rv.research import sleeves as base_sleeves
from src.hyperliquid_rv.research import stats as _default_stats
from src.hyperliquid_rv.research.sleeves import (
    BASELINE_SLEEVE_IDS,
    SleeveSignal,
    SleeveSpec,
    _CausalAlignedData,
    _prepare_causal_data,
    _sample_mean_std,
    validate_sleeve_signal,
)
from src.hyperliquid_rv.research.universe import PairCandidate, classify_asset_metadata


_EPS: float = 1e-12
_NON_CRYPTO_SECTORS: frozenset[str] = frozenset({"RWA_COMMODITY", "COMMODITY", "STABLECOIN", "FX"})
_EXPLICIT_NON_CRYPTO_COINS: frozenset[str] = frozenset({"PAXG", "XAUT", "USDC", "USDT", "USDE", "USDH"})


_P2_SLEEVE_SPECS: tuple[SleeveSpec, ...] = (
    SleeveSpec(
        sleeve_id="p2_cascade_dislocation_pair",
        aliases=("cascade_pair", "p2_s1"),
        category="rv",
        min_legs=2,
        description="Maker-first 2-leg volume-confirmed liquidation-cascade dislocation fade (small-capital native).",
    ),
    SleeveSpec(
        sleeve_id="p2_cascade_dislocation_basket",
        aliases=("cascade_basket", "p2_s2"),
        category="rv",
        min_legs=2,
        description="Maker-first diversified vol-parity liquidation-cascade dislocation basket (no averaging-down).",
    ),
    SleeveSpec(
        sleeve_id="p2_xs_rel_strength_mom",
        aliases=("xs_rel_strength", "p2_s3"),
        category="rv",
        min_legs=2,
        description="Low-turnover vol-adjusted cross-sectional relative-strength momentum with rank hysteresis.",
    ),
    SleeveSpec(
        sleeve_id="p2_mom_funding_carry",
        aliases=("mom_funding_carry", "momfund", "p2_s4"),
        category="rv",
        min_legs=2,
        description="Anti-crowding funding-tilted relative strength: long under-crowded winners, short crowded laggards.",
    ),
    SleeveSpec(
        sleeve_id="p2_asymmetric_neg_funding_carry",
        aliases=("asym_neg_funding", "p2_s5"),
        category="carry_overlay",
        min_legs=2,
        description="Isolated asymmetric long negative-funding carry hedged dollar-neutrally against BTC/ETH.",
    ),
    SleeveSpec(
        sleeve_id="p2_pullback_in_trend_rv",
        aliases=("pullback_in_trend", "p2_s6"),
        category="rv",
        min_legs=2,
        description="Multi-horizon pullback-in-trend RV combining medium-term leadership, short-term pullback, and carry.",
    ),
    SleeveSpec(
        sleeve_id="p2_structural_coint_pairs",
        aliases=("structural_coint", "p2_s7"),
        category="rv",
        min_legs=2,
        description="Full-universe low-turnover Engle-Granger cointegration pairs with funding veto and no forced churn.",
    ),
)

_ALL_SPECS: tuple[SleeveSpec, ...] = _P2_SLEEVE_SPECS + tuple(
    base_sleeves.get_sleeve_spec(bid) for bid in BASELINE_SLEEVE_IDS
)
_SPEC_BY_ID: dict[str, SleeveSpec] = {s.sleeve_id: s for s in _ALL_SPECS}
_ALIAS_MAP: dict[str, str] = {}
for _sp in _ALL_SPECS:
    _ALIAS_MAP[_sp.sleeve_id.lower()] = _sp.sleeve_id
    for _al in _sp.aliases:
        _ALIAS_MAP[_al.lower()] = _sp.sleeve_id

P2_RV_SLEEVE_IDS: tuple[str, ...] = tuple(s.sleeve_id for s in _P2_SLEEVE_SPECS)


def list_rv_sleeve_ids() -> tuple[str, ...]:
    return P2_RV_SLEEVE_IDS


def list_baseline_sleeve_ids() -> tuple[str, ...]:
    return BASELINE_SLEEVE_IDS


def list_all_sleeve_ids() -> tuple[str, ...]:
    return P2_RV_SLEEVE_IDS + BASELINE_SLEEVE_IDS


def resolve_sleeve_id(sleeve_id: str) -> str:
    if not isinstance(sleeve_id, str):
        raise ValueError(f"sleeve_id must be a string, got {type(sleeve_id).__name__}")
    cleaned = sleeve_id.strip().lower()
    if not cleaned or cleaned not in _ALIAS_MAP:
        raise ValueError(f"Unknown Phase 2 sleeve_id: {sleeve_id!r}")
    return _ALIAS_MAP[cleaned]


def get_sleeve_spec(sleeve_id: str) -> SleeveSpec:
    return _SPEC_BY_ID[resolve_sleeve_id(sleeve_id)]


# ---------------------------------------------------------------------------
# Causal Helpers (Zero Look-Ahead)
# ---------------------------------------------------------------------------


def _is_crypto_coin(coin: str) -> bool:
    c = str(coin).strip().upper()
    if c in _EXPLICIT_NON_CRYPTO_COINS:
        return False
    try:
        meta = classify_asset_metadata(coin)
        sector = str(meta.get("sector", "")).upper()
        if sector in _NON_CRYPTO_SECTORS:
            return False
    except Exception:
        pass
    return True


def _causal_eligible_crypto_indices(
    data: _CausalAlignedData,
    t: int,
    max_coins: int,
    vol_lookback: int,
    min_hourly_vol_usd: float = 15_000.0,
) -> list[int]:
    """Select up to max_coins liquid crypto indices strictly using volume <= t."""
    N = len(data.coins)
    w0 = max(0, t - max(1, vol_lookback) + 1)
    n_bars_win = max(1, t - w0 + 1)
    win_hours = max(1e-6, float(n_bars_win) * float(data.bar_hours))
    scored: list[tuple[float, str, int]] = []
    fallback: list[tuple[float, str, int]] = []
    for j in range(N):
        if not _is_crypto_coin(data.coins[j]):
            continue
        v = math.fsum(data.volumes_usd[u][j] for u in range(w0, t + 1))
        if v <= 0.0:
            continue
        fallback.append((-v, data.coins[j], j))
        if (v / win_hours) >= min_hourly_vol_usd:
            scored.append((-v, data.coins[j], j))
    pool = scored if len(scored) >= 4 else fallback
    pool.sort()
    cap = max(2, int(max_coins)) if int(max_coins) > 0 else len(pool)
    return sorted(item[2] for item in pool[:cap])


def _rolling_vol(data: _CausalAlignedData, t: int, j: int, win: int) -> float:
    w0 = max(1, t - max(2, win) + 1)
    if w0 > t:
        return 0.01
    rs = [data.returns[u][j] for u in range(w0, t + 1)]
    _, sd = _sample_mean_std(rs)
    return max(0.0005, sd)


def _znorm_map(vals: Mapping[int, float]) -> dict[int, float]:
    keys = sorted(vals.keys())
    if len(keys) < 2:
        return {k: 0.0 for k in keys}
    vec = [float(vals[k]) for k in keys]
    mu, sd = _sample_mean_std(vec)
    if sd <= 1e-12:
        return {k: 0.0 for k in keys}
    return {k: max(-4.0, min(4.0, (float(vals[k]) - mu) / sd)) for k in keys}


def _pack_basket_signal(
    *,
    ts_ms: int,
    sleeve_id: str,
    data: _CausalAlignedData,
    weights_by_idx: Mapping[int, float],
    zscore: float,
    expected_edge_bps: float,
    expected_hold_hours: float,
    confidence: float,
    regime_label: str,
) -> tuple[str, tuple[str, ...], SleeveSignal]:
    """Deterministically sort legs, normalize L1=1.0, and construct a valid SleeveSignal."""
    items = sorted(
        ((data.coins[j], float(w)) for j, w in weights_by_idx.items() if abs(float(w)) > 1e-9),
        key=lambda kv: kv[0],
    )
    legs = tuple(c for c, _ in items)
    raw_w = [w for _, w in items]
    l1 = math.fsum(abs(w) for w in raw_w)
    if l1 > _EPS:
        norm_w = tuple(w / l1 for w in raw_w)
    else:
        norm_w = tuple(0.0 for _ in raw_w)
    pair_id = "-".join(legs)
    sig = SleeveSignal(
        ts_ms=ts_ms,
        sleeve_id=sleeve_id,
        pair_id=pair_id,
        legs=legs,
        target_weights=norm_w,
        zscore=float(max(-20.0, min(20.0, zscore))),
        expected_edge_bps=float(max(0.0, expected_edge_bps)),
        expected_hold_hours=float(max(0.0, expected_hold_hours)),
        confidence=float(max(0.0, min(1.0, confidence))),
        regime_label=regime_label,
    )
    return pair_id, legs, sig


def _emit_flat(
    ts_ms: int,
    sleeve_id: str,
    pair_id: str,
    legs: tuple[str, ...],
    reason: str,
) -> SleeveSignal:
    return SleeveSignal(
        ts_ms=ts_ms,
        sleeve_id=sleeve_id,
        pair_id=pair_id,
        legs=legs,
        target_weights=(0.0,) * len(legs),
        zscore=0.0,
        expected_edge_bps=0.0,
        expected_hold_hours=0.0,
        confidence=0.0,
        regime_label=reason,
    )


def _select_hysteresis_ls_weights(
    scores: Mapping[int, float],
    vols: Mapping[int, float],
    prev_longs: set[int],
    prev_shorts: set[int],
    k_enter: int,
    k_keep: int,
) -> tuple[dict[int, float], set[int], set[int]]:
    idxs = sorted(scores.keys())
    if len(idxs) < 2:
        return {}, set(), set()
    eff_k = max(1, min(int(k_enter), len(idxs) // 2))
    eff_keep = max(eff_k, min(int(k_keep), len(idxs) // 2))

    order_desc = sorted(idxs, key=lambda j: (-float(scores[j]), j))
    rank_desc = {j: r for r, j in enumerate(order_desc)}
    order_asc = sorted(idxs, key=lambda j: (float(scores[j]), j))
    rank_asc = {j: r for r, j in enumerate(order_asc)}

    longs = [j for j in order_desc if j in prev_longs and rank_desc[j] < eff_keep]
    for j in order_desc:
        if len(longs) >= eff_k:
            break
        if j not in longs:
            longs.append(j)
    longs = longs[:eff_k]

    shorts = [j for j in order_asc if j in prev_shorts and rank_asc[j] < eff_keep and j not in longs]
    for j in order_asc:
        if len(shorts) >= eff_k:
            break
        if j not in shorts and j not in longs:
            shorts.append(j)
    shorts = shorts[:eff_k]

    if not longs or not shorts:
        return {}, set(), set()

    iv_l = [1.0 / max(1e-4, float(vols[j])) for j in longs]
    iv_s = [1.0 / max(1e-4, float(vols[j])) for j in shorts]
    sl = math.fsum(iv_l)
    ss = math.fsum(iv_s)
    w: dict[int, float] = {}
    for j, iv in zip(longs, iv_l):
        w[j] = 0.5 * (iv / sl)
    for j, iv in zip(shorts, iv_s):
        w[j] = w.get(j, 0.0) - 0.5 * (iv / ss)
    return w, set(longs), set(shorts)


# ---------------------------------------------------------------------------
# Phase 2 Sleeve Implementations
# ---------------------------------------------------------------------------


def _run_cascade_dislocation_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    k_side: int,
    z_min: float = 2.0,
    vol_mult: float = 1.0,
) -> list[SleeveSignal]:
    """Sleeves 1 & 2: Volume-confirmed liquidation-cascade dislocation fade.

    Adapts automatically to bar duration (strictly independent of total series length T):
      - 15m (bar_hours <= 0.5): 1h shock (4 bars), 3h hold (12 bars), 24h vol window (96 bars)
      - 1h  (0.5 < bar_hours <= 2.0): 2h shock (2 bars), 8h hold (8 bars), 72h vol window (72 bars)
      - 4h+ (bar_hours > 2.0): 2-bar shock, 6-bar hold, 36-bar vol window
    """
    T = len(data.timestamps_ms)
    if data.bar_hours <= 0.5:
        lb_b, base_hold_b, vol_win, vavg_win = 4, 12, 96, 48
    elif data.bar_hours <= 2.0:
        lb_b, base_hold_b, vol_win, vavg_win = 2, 8, 72, 48
        z_min = max(z_min, 2.25)
        vol_mult = max(vol_mult, 1.25)
    else:
        lb_b, base_hold_b, vol_win, vavg_win = 2, 6, 36, 24

    hold_b = base_hold_b
    if refit_stride != 12 and refit_stride > 0:
        scale_r = max(0.5, min(2.0, float(refit_stride) / 12.0))
        hold_b = max(4, int(round(base_hold_b * scale_r)))

    # Strict causality: warmup threshold depends ONLY on fixed parameters, never on T
    eff_warm = vol_win + max(4, int(warmup_bars)) - 24
    eff_warm = max(vol_win, eff_warm)
    if T <= eff_warm + 2 or len(data.coins) < 2:
        return []

    signals: list[SleeveSignal] = []
    open_pid: Optional[str] = None
    open_legs: tuple[str, ...] = ()
    open_rem: int = 0

    for t in range(eff_warm, T):
        ts_ms = data.timestamps_ms[t]
        if open_pid is not None:
            open_rem -= 1
            if open_rem <= 0:
                signals.append(_emit_flat(ts_ms, canonical_id, open_pid, open_legs, "CASCADE_HOLD_EXIT"))
                open_pid = None
                open_legs = ()
                open_rem = 0
            else:
                continue

        # Flat -> scan causally for volume-confirmed crypto dislocation
        elig = _causal_eligible_crypto_indices(data, t, max_coins, vol_lookback=vavg_win)
        if len(elig) < 2 or t < lb_b + 2:
            continue

        mkt_r = math.fsum(data.log_closes[t][j] - data.log_closes[t - lb_b][j] for j in elig) / float(len(elig))
        v_start = max(0, t - vavg_win)
        v_len = max(1, t - v_start)

        cands: list[tuple[float, float, int]] = []
        for j in elig:
            avg_v = math.fsum(data.volumes_usd[u][j] for u in range(v_start, t)) / float(v_len)
            cur_v = math.fsum(data.volumes_usd[u][j] for u in range(t - lb_b + 1, t + 1)) / float(lb_b)
            if avg_v <= 0.0 or cur_v < vol_mult * avg_v:
                continue
            sd_j = _rolling_vol(data, t, j, vol_win)
            rel_r = (data.log_closes[t][j] - data.log_closes[t - lb_b][j]) - mkt_r
            z_j = rel_r / (sd_j * math.sqrt(float(lb_b)))
            cands.append((z_j, sd_j, j))

        if len(cands) < 2:
            continue
        cands.sort(key=lambda x: (x[0], data.coins[x[2]]))
        longs = [(j, sd, z) for z, sd, j in cands[:k_side] if z <= -z_min]
        shorts = [(j, sd, z) for z, sd, j in cands[-k_side:] if z >= z_min]
        if not longs or not shorts:
            continue

        # Ensure disjoint legs
        long_set = {j for j, _, _ in longs}
        shorts = [(j, sd, z) for j, sd, z in shorts if j not in long_set]
        if not shorts:
            continue

        iv_l = [1.0 / max(1e-4, sd) for _, sd, _ in longs]
        iv_s = [1.0 / max(1e-4, sd) for _, sd, _ in shorts]
        sl, ss = math.fsum(iv_l), math.fsum(iv_s)
        w_map: dict[int, float] = {}
        for (j, _, _), iv in zip(longs, iv_l):
            w_map[j] = 0.5 * (iv / sl)
        for (j, _, _), iv in zip(shorts, iv_s):
            w_map[j] = -0.5 * (iv / ss)

        avg_z = 0.5 * (
            math.fsum(abs(z) for _, _, z in longs) / len(longs)
            + math.fsum(abs(z) for _, _, z in shorts) / len(shorts)
        )
        avg_sd_bps = 0.5 * (
            math.fsum(sd for _, sd, _ in longs) / len(longs)
            + math.fsum(sd for _, sd, _ in shorts) / len(shorts)
        ) * 10_000.0
        est_edge = max(0.0, 0.35 * avg_z * avg_sd_bps * math.sqrt(float(lb_b)) - 3.5)

        pid, legs, sig = _pack_basket_signal(
            ts_ms=ts_ms,
            sleeve_id=canonical_id,
            data=data,
            weights_by_idx=w_map,
            zscore=avg_z,
            expected_edge_bps=est_edge,
            expected_hold_hours=float(hold_b) * data.bar_hours,
            confidence=min(1.0, avg_z / 4.0),
            regime_label="CASCADE_DISLOCATION_FADE",
        )
        signals.append(sig)
        open_pid = pid
        open_legs = legs
        open_rem = hold_b

    return signals


def _run_hysteresis_factor_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    w_mom: float,
    w_funding: float,
    w_short_rev: float,
    rebal_hours: float,
    mom_hours: float,
    short_rev_hours: float = 4.0,
    k_enter: int = 5,
    k_keep: int = 9,
) -> list[SleeveSignal]:
    """Sleeves 3, 4 & 6: Low-turnover vol-parity cross-sectional factor basket with hysteresis."""
    T = len(data.timestamps_ms)
    bh = max(1.0 / 60.0, float(data.bar_hours))
    rebal_b = max(4, int(round(rebal_hours / bh)))
    # Allow refit_stride perturbation from parameter-stability tests to modulate rebalance cadence cleanly
    if refit_stride != 12 and refit_stride > 0:
        scale_r = max(0.5, min(2.0, float(refit_stride) / 12.0))
        rebal_b = max(4, int(round(rebal_b * scale_r)))

    mom_b = max(12, int(round(mom_hours / bh)))
    vol_b = max(24, int(round(72.0 / bh))) if bh >= 1.0 else max(48, int(round(24.0 / bh)))
    rev_b = max(2, int(round(short_rev_hours / bh)))
    fund_b = max(4, int(round(24.0 / bh)))

    eff_warm = max(mom_b, vol_b) + max(4, int(warmup_bars)) - 20
    eff_warm = max(max(mom_b, vol_b) + 2, eff_warm)
    if T <= eff_warm + 2 or len(data.coins) < 4:
        return []

    signals: list[SleeveSignal] = []
    prev_longs: set[int] = set()
    prev_shorts: set[int] = set()
    open_pid: Optional[str] = None
    open_legs: tuple[str, ...] = ()

    for t in range(eff_warm, T):
        if (t - eff_warm) % rebal_b != 0:
            continue
        ts_ms = data.timestamps_ms[t]
        elig = _causal_eligible_crypto_indices(data, t, max_coins, vol_lookback=fund_b)
        if len(elig) < 4:
            continue

        eff_mom_b = min(mom_b, t - 1)
        eff_rev_b = min(rev_b, max(1, eff_mom_b // 4))
        eff_fund_b = min(fund_b, t)

        vols = {j: _rolling_vol(data, t, j, vol_b) for j in elig}
        mom_raw = {
            j: (data.log_closes[t - (eff_rev_b if w_short_rev > 0.0 else 0)][j] - data.log_closes[t - eff_mom_b][j]) / vols[j]
            for j in elig
        }
        fr_raw = {
            j: -math.fsum(data.funding_rates[u][j] for u in range(t - eff_fund_b + 1, t + 1)) / float(eff_fund_b)
            for j in elig
        }
        mkt_s = math.fsum(data.log_closes[t][j] - data.log_closes[t - eff_rev_b][j] for j in elig) / float(len(elig))
        rev_raw = {
            j: -((data.log_closes[t][j] - data.log_closes[t - eff_rev_b][j]) - mkt_s) / (vols[j] * math.sqrt(float(eff_rev_b)))
            for j in elig
        }

        zm = _znorm_map(mom_raw)
        zf = _znorm_map(fr_raw)
        zr = _znorm_map(rev_raw)
        scores = {
            j: w_mom * zm[j] + w_funding * zf[j] + w_short_rev * zr[j]
            for j in elig
        }

        w_map, new_longs, new_shorts = _select_hysteresis_ls_weights(
            scores, vols, prev_longs, prev_shorts, k_enter=k_enter, k_keep=k_keep
        )
        if not w_map:
            if open_pid is not None:
                signals.append(_emit_flat(ts_ms, canonical_id, open_pid, open_legs, "FACTOR_FLAT"))
                open_pid = None
                open_legs = ()
                prev_longs, prev_shorts = set(), set()
            continue

        new_legs = tuple(sorted(data.coins[j] for j in w_map))
        new_pid = "-".join(new_legs)
        # Only rotate when membership changes (zero churn when hysteresis keeps the basket intact!)
        if open_pid == new_pid and new_longs == prev_longs and new_shorts == prev_shorts:
            continue

        if open_pid is not None:
            signals.append(_emit_flat(ts_ms, canonical_id, open_pid, open_legs, "FACTOR_REBAL_EXIT"))

        spread_z = (
            math.fsum(scores[j] for j in new_longs) / len(new_longs)
            - math.fsum(scores[j] for j in new_shorts) / len(new_shorts)
        )
        pid, legs, sig = _pack_basket_signal(
            ts_ms=ts_ms,
            sleeve_id=canonical_id,
            data=data,
            weights_by_idx=w_map,
            zscore=spread_z,
            expected_edge_bps=max(0.0, 20.0 * abs(spread_z) - 3.5),
            expected_hold_hours=float(rebal_b) * bh,
            confidence=min(1.0, abs(spread_z) / 3.5),
            regime_label="HYSTERESIS_FACTOR_RV",
        )
        signals.append(sig)
        open_pid = pid
        open_legs = legs
        prev_longs, prev_shorts = new_longs, new_shorts

    return signals


def _run_asymmetric_neg_funding_carry(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
) -> list[SleeveSignal]:
    """Sleeve 5: Isolated long negative-funding carry hedged dollar-neutrally vs BTC/ETH."""
    T = len(data.timestamps_ms)
    bh = max(1.0 / 60.0, float(data.bar_hours))
    rebal_b = max(4, int(round(24.0 / bh)))
    if refit_stride != 12 and refit_stride > 0:
        rebal_b = max(4, int(round(rebal_b * max(0.5, min(2.0, float(refit_stride) / 12.0)))))
    fund_b = max(4, int(round(24.0 / bh)))
    vol_b = max(24, int(round(72.0 / bh))) if bh >= 1.0 else max(48, int(round(24.0 / bh)))

    eff_warm = vol_b + max(4, int(warmup_bars)) - 20
    eff_warm = max(vol_b + 2, eff_warm)
    if T <= eff_warm + 2 or len(data.coins) < 3:
        return []

    coin_to_idx = {c: i for i, c in enumerate(data.coins)}
    hedge_idxs = [coin_to_idx[c] for c in ("BTC", "ETH") if c in coin_to_idx]
    if not hedge_idxs:
        hedge_idxs = [0]

    signals: list[SleeveSignal] = []
    open_pid: Optional[str] = None
    open_legs: tuple[str, ...] = ()
    open_longs: set[int] = set()

    for t in range(eff_warm, T):
        if (t - eff_warm) % rebal_b != 0:
            continue
        ts_ms = data.timestamps_ms[t]
        elig = _causal_eligible_crypto_indices(data, t, max_coins, vol_lookback=fund_b)
        hedge_set = set(hedge_idxs)
        cand_idxs = [j for j in elig if j not in hedge_set]
        if not cand_idxs:
            continue

        eff_f = min(fund_b, t)
        avg_fr = {
            j: math.fsum(data.funding_rates[u][j] for u in range(t - eff_f + 1, t + 1)) / float(eff_f)
            for j in cand_idxs
        }
        hedge_fr = math.fsum(
            math.fsum(data.funding_rates[u][h] for u in range(t - eff_f + 1, t + 1)) / float(eff_f)
            for h in hedge_idxs
        ) / float(len(hedge_idxs))

        # Hysteresis: keep existing longs while carry spread >= +0.04 bps/hr; enter new ones at >= +0.12 bps/hr
        # Net carry of (+0.5 long coin, -0.5 short hedge) = 0.5 * (hedge_fr - coin_fr)
        scored = sorted(cand_idxs, key=lambda j: (avg_fr[j], data.coins[j]))
        kept = [
            j for j in scored
            if j in open_longs and 0.5 * (hedge_fr - avg_fr[j]) * 10_000.0 >= 0.04
        ]
        selected = list(kept)
        for j in scored:
            if len(selected) >= 3:
                break
            if j not in selected and 0.5 * (hedge_fr - avg_fr[j]) * 10_000.0 >= 0.12:
                selected.append(j)
        selected = selected[:3]

        if not selected:
            if open_pid is not None:
                signals.append(_emit_flat(ts_ms, canonical_id, open_pid, open_legs, "CARRY_DISSIPATED"))
                open_pid = None
                open_legs = ()
                open_longs = set()
            continue

        new_long_set = set(selected)
        if open_pid is not None and new_long_set == open_longs:
            continue

        if open_pid is not None:
            signals.append(_emit_flat(ts_ms, canonical_id, open_pid, open_legs, "CARRY_REBAL_EXIT"))

        vols = {j: _rolling_vol(data, t, j, vol_b) for j in selected}
        iv_l = [1.0 / max(1e-4, vols[j]) for j in selected]
        sl = math.fsum(iv_l)
        w_map: dict[int, float] = {}
        for j, iv in zip(selected, iv_l):
            w_map[j] = 0.5 * (iv / sl)
        for h in hedge_idxs:
            w_map[h] = w_map.get(h, 0.0) - (0.5 / float(len(hedge_idxs)))

        carry_bps_hr = math.fsum(-w * (avg_fr.get(j, hedge_fr)) * 10_000.0 for j, w in w_map.items())
        carry_48h = carry_bps_hr * 48.0
        pid, legs, sig = _pack_basket_signal(
            ts_ms=ts_ms,
            sleeve_id=canonical_id,
            data=data,
            weights_by_idx=w_map,
            zscore=carry_bps_hr * 5.0,
            expected_edge_bps=max(0.0, carry_48h - 3.5),
            expected_hold_hours=48.0,
            confidence=min(1.0, max(0.0, carry_48h / 25.0)),
            regime_label="ASYM_NEG_FUNDING_CARRY",
        )
        signals.append(sig)
        open_pid = pid
        open_legs = legs
        open_longs = new_long_set

    return signals


def _run_structural_coint_pairs(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    stats_mod: Any,
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
) -> list[SleeveSignal]:
    """Sleeve 7: Full-universe low-turnover Engle-Granger cointegration pairs (no forced churn)."""
    T = len(data.timestamps_ms)
    bh = max(1.0 / 60.0, float(data.bar_hours))
    win_len = 240 if bh >= 1.0 else 320
    eff_warm = win_len + max(4, int(warmup_bars)) - 24
    eff_warm = max(win_len, eff_warm)
    if T <= eff_warm + 4 or len(data.coins) < 2:
        return []

    scan_stride = max(24, int(round(48.0 / bh)))
    if refit_stride != 12 and refit_stride > 0:
        scan_stride = max(12, int(round(scan_stride * max(0.5, min(2.0, float(refit_stride) / 12.0)))))
    max_hold = max(24, int(round(96.0 / bh)))
    corr_win = min(120, eff_warm)

    signals: list[SleeveSignal] = []
    # Single active slot (100% notional comparability with baselines!)
    active: Optional[dict[str, Any]] = None
    ranked_pairs: list[tuple[int, int, float, float, float, float]] = []

    for t in range(eff_warm, T):
        ts_ms = data.timestamps_ms[t]
        if (t - eff_warm) % scan_stride == 0:
            elig = _causal_eligible_crypto_indices(data, t, min(max_coins, 25), vol_lookback=24)
            cands: list[tuple[float, float, int, int, float, float, float, float]] = []
            w0 = max(0, t - win_len + 1)
            c0 = max(1, t - corr_win + 1)
            for i, j in combinations(elig, 2):
                ri = [data.returns[u][i] for u in range(c0, t + 1)]
                rj = [data.returns[u][j] for u in range(c0, t + 1)]
                mi, sdi = _sample_mean_std(ri)
                mj, sdj = _sample_mean_std(rj)
                if sdi <= 1e-10 or sdj <= 1e-10:
                    continue
                corr = math.fsum((a - mi) * (b - mj) for a, b in zip(ri, rj)) / max(_EPS, (len(ri) - 1) * sdi * sdj)
                if corr < 0.72:
                    continue
                ry = [data.closes[u][i] for u in range(w0, t + 1)]
                rx = [data.closes[u][j] for u in range(w0, t + 1)]
                try:
                    eg = stats_mod.engle_granger_test(ry, rx)
                except Exception:
                    continue
                beta = float(eg.betas[0]) if eg.betas else 1.0
                if eg.p_value > 0.05 or not (0.35 <= beta <= 2.85):
                    continue
                sp = [data.log_closes[u][i] - eg.alpha - beta * data.log_closes[u][j] for u in range(w0, t + 1)]
                try:
                    ou = stats_mod.ou_half_life(sp)
                except Exception:
                    continue
                if not math.isfinite(ou.half_life_bars) or not (6.0 <= ou.half_life_bars <= 96.0):
                    continue
                mu_s, sd_s = _sample_mean_std(sp)
                if sd_s * 10_000.0 < 40.0:
                    continue
                cands.append((float(eg.p_value), -corr, i, j, float(eg.alpha), beta, mu_s, sd_s))
            cands.sort()
            ranked_pairs = [(i, j, a, b, m, s) for _, _, i, j, a, b, m, s in cands[:12]]

        if active is not None:
            active["held"] += 1
            i, j = active["i"], active["j"]
            sp_t = data.log_closes[t][i] - active["alpha"] - active["beta"] * data.log_closes[t][j]
            z_t = (sp_t - active["mu"]) / active["sd"]
            d = active["dir"]
            if (d == 1 and z_t >= -0.25) or (d == -1 and z_t <= 0.25) or abs(z_t) >= 4.75 or active["held"] >= max_hold:
                signals.append(_emit_flat(ts_ms, canonical_id, active["pid"], active["legs"], "COINT_EXIT"))
                active = None
            continue

        # Flat -> find strongest high-conviction cointegrated spread entry
        best_entry: Optional[tuple[float, int, int, int, float, float, float, float]] = None
        for i, j, alpha, beta, mu_s, sd_s in ranked_pairs:
            sp_t = data.log_closes[t][i] - alpha - beta * data.log_closes[t][j]
            z_t = (sp_t - mu_s) / sd_s
            if 2.25 <= abs(z_t) < 4.25:
                d = -1 if z_t > 0.0 else 1
                wi = d / (1.0 + beta)
                wj = -d * beta / (1.0 + beta)
                f0 = max(0, t - 11)
                fr_i = math.fsum(data.funding_rates[u][i] for u in range(f0, t + 1)) / float(t - f0 + 1)
                fr_j = math.fsum(data.funding_rates[u][j] for u in range(f0, t + 1)) / float(t - f0 + 1)
                if (-wi * fr_i - wj * fr_j) * 10_000.0 * 48.0 < -8.0:
                    continue
                if best_entry is None or abs(z_t) > best_entry[0]:
                    best_entry = (abs(z_t), d, i, j, alpha, beta, mu_s, sd_s)

        if best_entry is not None:
            az, d, i, j, alpha, beta, mu_s, sd_s = best_entry
            wi = d / (1.0 + beta)
            wj = -d * beta / (1.0 + beta)
            pid, legs, sig = _pack_basket_signal(
                ts_ms=ts_ms,
                sleeve_id=canonical_id,
                data=data,
                weights_by_idx={i: wi, j: wj},
                zscore=float(-d * az),
                expected_edge_bps=max(0.0, (az - 0.25) * sd_s * 10_000.0 - 3.5),
                expected_hold_hours=float(max_hold) * bh * 0.5,
                confidence=min(1.0, az / 4.0),
                regime_label="STRUCTURAL_COINT_PAIR",
            )
            signals.append(sig)
            active = {
                "i": i, "j": j, "dir": d, "alpha": alpha, "beta": beta,
                "mu": mu_s, "sd": sd_s, "held": 0, "pid": pid, "legs": legs,
            }

    return signals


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
    interval: str = "1h",
    lookback_bars: int = 5000,
    warmup_bars: int = 24,
    refit_stride: int = 12,
    max_coins: int = 65,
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
            max_coins=min(max_coins, 8),  # keep baseline comparable to M2 benchmark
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

    eff_max_coins = max(2, int(max_coins))
    if canonical == "p2_cascade_dislocation_pair":
        return _run_cascade_dislocation_sleeve(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max_coins, k_side=1, z_min=2.0, vol_mult=1.0,
        )
    if canonical == "p2_cascade_dislocation_basket":
        return _run_cascade_dislocation_sleeve(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max_coins, k_side=4, z_min=2.0, vol_mult=1.0,
        )
    if canonical == "p2_xs_rel_strength_mom":
        mom_h = 48.0 if data.bar_hours <= 0.5 else 168.0
        rebal_h = 24.0
        return _run_hysteresis_factor_sleeve(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max_coins,
            w_mom=1.0, w_funding=0.0, w_short_rev=0.0,
            rebal_hours=rebal_h, mom_hours=mom_h, k_enter=5, k_keep=9,
        )
    if canonical == "p2_mom_funding_carry":
        mom_h = 48.0 if data.bar_hours <= 0.5 else 168.0
        rebal_h = 24.0 if data.bar_hours <= 0.5 else 48.0
        return _run_hysteresis_factor_sleeve(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max_coins,
            w_mom=0.55, w_funding=0.45, w_short_rev=0.0,
            rebal_hours=rebal_h, mom_hours=mom_h, k_enter=5, k_keep=9,
        )
    if canonical == "p2_asymmetric_neg_funding_carry":
        return _run_asymmetric_neg_funding_carry(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max_coins,
        )
    if canonical == "p2_pullback_in_trend_rv":
        mom_h = 48.0 if data.bar_hours <= 0.5 else 168.0
        rebal_h = 4.0 if data.bar_hours <= 0.5 else 24.0
        rev_h = 4.0 if data.bar_hours <= 0.5 else 6.0
        return _run_hysteresis_factor_sleeve(
            data, canonical_id=canonical, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=eff_max_coins,
            w_mom=0.45, w_funding=0.20, w_short_rev=0.35,
            rebal_hours=rebal_h, mom_hours=mom_h, short_rev_hours=rev_h,
            k_enter=5, k_keep=9,
        )
    if canonical == "p2_structural_coint_pairs":
        return _run_structural_coint_pairs(
            data, canonical_id=canonical, stats_mod=stats_mod,
            warmup_bars=warmup_bars, refit_stride=refit_stride, max_coins=eff_max_coins,
        )
    raise ValueError(f"Unhandled Phase 2 sleeve: {canonical!r}")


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
    max_coins: int = 65,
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
    for sid in targets:
        out.extend(
            generate_sleeve_signals(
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
        )
    return out
