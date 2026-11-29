"""Pure-Python 3.12 stdlib causal tournament sleeves and baselines (F-07).

Implements 13 separately measurable relative-value / carry / overlay sleeves
plus 4 simple benchmarks:
  1. sleeve_1_cointegration       (Rolling causal Engle-Granger + OU half-life)
  2. sleeve_2_kalman_pairs        (Causal Joseph-stabilized Kalman filter pairs)
  3. sleeve_3_adaptive_zscore_mr  (OU-scaled & fee-floored adaptive Z-score MR)
  4. sleeve_4_pca_factor_residual (Causal PCA eigenportfolio & OU s-score)
  5. sleeve_5_ml_pair_selection   (Causal GBT + L2 Logistic + Bayesian + Platt)
  6. sleeve_6_regime_dependent_pairs (HMM + BPV jump + corr-breakdown gated)
  7. sleeve_7_lead_lag_rv         (Taxonomy & lagged cross-corr / cascade RV)
  8. sleeve_8_funding_aware       (Price-convergence + 1h funding/basis filter)
  9. sleeve_9_multi_asset_basket  (3-4 leg Johansen / dollar-neutral ridge-OLS)
 10. sleeve_10_market_neutral_mom_rev (Cross-sectional reversal + vol-adj mom)
 11. sleeve_11_funding_carry_arb  (Isolated pure 1h funding-rate carry arb)
 12. sleeve_12_basis_carry        (Isolated perp mark-vs-oracle basis carry)
 13. sleeve_13_directional_overlay (Isolated directional residual trend overlay)
Plus 4 simple baselines:
  B1. baseline_gatev_ssd
  B2. baseline_static_spread
  B3. baseline_naive_momentum
  B4. baseline_buy_hold_pair

Strict causality invariant: mutating or appending bars > t leaves every emitted
SleeveSignal with ts_ms <= t bit-identical across all sleeves and baselines.
"""

from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from itertools import combinations
import math
from pathlib import Path
import sqlite3
from typing import Any, Callable, Literal, Mapping, Optional, Sequence

from src.hyperliquid_rv.exchange.specs import FeeSchedule
from src.hyperliquid_rv.research import regimes as _default_regimes
from src.hyperliquid_rv.research import stats as _default_stats
from src.hyperliquid_rv.research.universe import PairCandidate, classify_asset_metadata


_EPS: float = 1e-12
_DEFAULT_WARMUP_BARS: int = 24
_DEFAULT_REFIT_STRIDE: int = 12
_DEFAULT_LOOKBACK_WINDOW: int = 240
_ML_LABEL_HORIZON_BARS: int = 6


@dataclass(frozen=True, slots=True)
class SleeveSignal:
    ts_ms: int
    sleeve_id: str
    pair_id: str
    legs: tuple[str, ...]
    target_weights: tuple[float, ...]
    zscore: float
    expected_edge_bps: float
    expected_hold_hours: float
    confidence: float
    regime_label: str

    def __post_init__(self) -> None:
        validate_sleeve_signal(self)


@dataclass(frozen=True, slots=True)
class SleeveSpec:
    sleeve_id: str
    aliases: tuple[str, ...]
    category: Literal["rv", "carry_overlay", "directional_overlay", "baseline"]
    min_legs: int
    description: str


_SLEEVE_SPECS: tuple[SleeveSpec, ...] = (
    SleeveSpec(
        sleeve_id="sleeve_1_cointegration",
        aliases=("traditional_cointegration", "s1_coint"),
        category="rv",
        min_legs=2,
        description="Rolling causal Engle-Granger cointegration with OU half-life and hysteresis Z-score.",
    ),
    SleeveSpec(
        sleeve_id="sleeve_2_kalman_pairs",
        aliases=("kalman_pairs", "s2_kalman"),
        category="rv",
        min_legs=2,
        description="Causal Joseph-form Kalman filter tracking time-varying alpha/beta and innovation Z-score.",
    ),
    SleeveSpec(
        sleeve_id="sleeve_3_adaptive_zscore_mr",
        aliases=("adaptive_zscore_mr", "s3_adaptive_mr"),
        category="rv",
        min_legs=2,
        description="Rolling OLS + OU theta adaptive Bertram/Leung-Li fee-floored entry/exit thresholds.",
    ),
    SleeveSpec(
        sleeve_id="sleeve_4_pca_factor_residual",
        aliases=("pca_factor_residual", "s4_pca_residual"),
        category="rv",
        min_legs=2,
        description="Causal PCA factor extraction and cumulative residual OU s-score mean reversion.",
    ),
    SleeveSpec(
        sleeve_id="sleeve_5_ml_pair_selection",
        aliases=("ml_pair_selection", "s5_ml_pair"),
        category="rv",
        min_legs=2,
        description="Causal Newton GBT + L2 Logistic + Empirical-Bayes Beta + Platt using settled labels tau+H<=t.",
    ),
    SleeveSpec(
        sleeve_id="sleeve_6_regime_dependent_pairs",
        aliases=("regime_dependent_pairs", "s6_regime_pairs"),
        category="rv",
        min_legs=2,
        description="Online Gaussian HMM + BPV jump + correlation-breakdown gated pairs strategy.",
    ),
    SleeveSpec(
        sleeve_id="sleeve_7_lead_lag_rv",
        aliases=("lead_lag_rv", "s7_lead_lag"),
        category="rv",
        min_legs=2,
        description="Leader/laggard taxonomy + causal lagged cross-correlation and cascade dislocation RV.",
    ),
    SleeveSpec(
        sleeve_id="sleeve_8_funding_aware",
        aliases=("funding_aware_pairs", "s8_funding_aware"),
        category="rv",
        min_legs=2,
        description="Combines price convergence with 1h funding carry & basis separation above fee hurdle.",
    ),
    SleeveSpec(
        sleeve_id="sleeve_9_multi_asset_basket",
        aliases=("multi_asset_basket_rv", "multi_asset_rv_baskets", "s9_basket"),
        category="rv",
        min_legs=3,
        description="3-4 leg Johansen / dollar-neutral ridge-OLS relative-value basket.",
    ),
    SleeveSpec(
        sleeve_id="sleeve_10_market_neutral_mom_rev",
        aliases=("market_neutral_mom_rev", "s10_mom_rev"),
        category="rv",
        min_legs=2,
        description="Cross-sectionally demeaned short-horizon reversal and medium-horizon vol-adjusted momentum.",
    ),
    SleeveSpec(
        sleeve_id="sleeve_11_funding_carry_arb",
        aliases=("funding_carry_arb", "s11_funding_carry"),
        category="carry_overlay",
        min_legs=2,
        description="Isolated pure 1h funding-rate differential carry arbitrage above Tier-0 costs.",
    ),
    SleeveSpec(
        sleeve_id="sleeve_12_basis_carry",
        aliases=("basis_carry", "s12_basis_carry"),
        category="carry_overlay",
        min_legs=2,
        description="Isolated perp mark-vs-oracle basis differential carry overlay.",
    ),
    SleeveSpec(
        sleeve_id="sleeve_13_directional_overlay",
        aliases=("directional_overlay", "s13_directional"),
        category="directional_overlay",
        min_legs=1,
        description="Isolated single/multi-asset directional residual trend overlay for attribution benchmarking.",
    ),
    SleeveSpec(
        sleeve_id="baseline_gatev_ssd",
        aliases=("gatev_ssd",),
        category="baseline",
        min_legs=2,
        description="Gatev, Goetzmann & Rouwenhorst (2006) normalized price SSD distance pairs baseline.",
    ),
    SleeveSpec(
        sleeve_id="baseline_static_spread",
        aliases=("static_spread",),
        category="baseline",
        min_legs=2,
        description="Static 1:1 equal-dollar log-price spread Z-score baseline.",
    ),
    SleeveSpec(
        sleeve_id="baseline_naive_momentum",
        aliases=("naive_momentum",),
        category="baseline",
        min_legs=2,
        description="Simple 24-bar return spread momentum baseline.",
    ),
    SleeveSpec(
        sleeve_id="baseline_buy_hold_pair",
        aliases=("buy_hold_pair",),
        category="baseline",
        min_legs=2,
        description="Static equal-weight (+0.5, -0.5) pair benchmark when dispersion > 0.",
    ),
)

_SPEC_BY_ID: dict[str, SleeveSpec] = {s.sleeve_id: s for s in _SLEEVE_SPECS}
_ALIAS_MAP: dict[str, str] = {}
for _spec in _SLEEVE_SPECS:
    _ALIAS_MAP[_spec.sleeve_id.lower()] = _spec.sleeve_id
    for _al in _spec.aliases:
        _ALIAS_MAP[_al.lower()] = _spec.sleeve_id

RV_SLEEVE_IDS: tuple[str, ...] = tuple(
    s.sleeve_id for s in _SLEEVE_SPECS if s.category != "baseline"
)
BASELINE_SLEEVE_IDS: tuple[str, ...] = tuple(
    s.sleeve_id for s in _SLEEVE_SPECS if s.category == "baseline"
)


def list_rv_sleeve_ids() -> tuple[str, ...]:
    """Return canonical IDs for the 9 primary RV sleeves + isolated overlays (indices 0..8 are core 9)."""
    return RV_SLEEVE_IDS


def list_baseline_sleeve_ids() -> tuple[str, ...]:
    """Return canonical IDs for the simple tournament baselines (disjoint from RV sleeves)."""
    return BASELINE_SLEEVE_IDS


def list_all_sleeve_ids() -> tuple[str, ...]:
    """Return all registered RV, overlay, and baseline sleeve IDs."""
    return RV_SLEEVE_IDS + BASELINE_SLEEVE_IDS


def resolve_sleeve_id(sleeve_id: str) -> str:
    """Resolve canonical sleeve ID or registered alias; raise ValueError on unknown/empty IDs."""
    if not isinstance(sleeve_id, str):
        raise ValueError(f"sleeve_id must be a string, got {type(sleeve_id).__name__}")
    cleaned = sleeve_id.strip().lower()
    if not cleaned or cleaned not in _ALIAS_MAP:
        raise ValueError(f"Unknown or unsupported sleeve_id: {sleeve_id!r}")
    return _ALIAS_MAP[cleaned]


def get_sleeve_spec(sleeve_id: str) -> SleeveSpec:
    """Return the SleeveSpec metadata for a canonical sleeve ID or alias."""
    return _SPEC_BY_ID[resolve_sleeve_id(sleeve_id)]


def validate_sleeve_signal(signal: SleeveSignal) -> bool:
    """Validate structural and numeric bounds of a SleeveSignal; raises ValueError on violation."""
    if not isinstance(signal, SleeveSignal):
        raise ValueError(f"Expected SleeveSignal, got {type(signal).__name__}")
    if not isinstance(signal.ts_ms, int) or signal.ts_ms < 0:
        raise ValueError(f"ts_ms must be int >= 0, got {signal.ts_ms!r}")
    if not isinstance(signal.sleeve_id, str) or not signal.sleeve_id.strip():
        raise ValueError("sleeve_id must be a non-empty string")
    if not isinstance(signal.pair_id, str) or not signal.pair_id.strip():
        raise ValueError("pair_id must be a non-empty string")
    if not signal.legs or any(not isinstance(leg, str) or not leg.strip() for leg in signal.legs):
        raise ValueError(f"legs must be non-empty tuple of non-empty strings, got {signal.legs!r}")
    if len(signal.legs) != len(signal.target_weights):
        raise ValueError(
            f"legs length ({len(signal.legs)}) != target_weights length ({len(signal.target_weights)})"
        )
    for w in signal.target_weights:
        if not math.isfinite(float(w)):
            raise ValueError(f"target_weights must be finite, got {signal.target_weights!r}")
    for name, val in (
        ("zscore", signal.zscore),
        ("expected_edge_bps", signal.expected_edge_bps),
        ("expected_hold_hours", signal.expected_hold_hours),
        ("confidence", signal.confidence),
    ):
        if not math.isfinite(float(val)):
            raise ValueError(f"{name} must be finite, got {val!r}")
    if signal.expected_hold_hours < 0.0:
        raise ValueError(f"expected_hold_hours must be >= 0, got {signal.expected_hold_hours!r}")
    if not (0.0 <= float(signal.confidence) <= 1.0):
        raise ValueError(f"confidence must be in [0.0, 1.0], got {signal.confidence!r}")
    if not isinstance(signal.regime_label, str):
        raise ValueError("regime_label must be a string")
    return True


def filter_signal_by_fee_hurdle(
    gross_expected_edge_bps: float,
    round_trip_fee_bps: float = 6.0,
    slippage_buffer_bps: float = 0.0,
    signal: Optional[SleeveSignal] = None,
) -> bool | SleeveSignal:
    """Enforce net-of-cost hurdle. Returns bool when signal is None, else flat/passed SleeveSignal."""
    gross = float(gross_expected_edge_bps)
    hurdle = float(round_trip_fee_bps) + max(0.0, float(slippage_buffer_bps))
    passed = bool(math.isfinite(gross) and math.isfinite(hurdle) and gross > hurdle)
    if signal is None:
        return passed
    if passed:
        return signal
    return SleeveSignal(
        ts_ms=signal.ts_ms,
        sleeve_id=signal.sleeve_id,
        pair_id=signal.pair_id,
        legs=signal.legs,
        target_weights=tuple(0.0 for _ in signal.legs),
        zscore=signal.zscore,
        expected_edge_bps=0.0,
        expected_hold_hours=signal.expected_hold_hours,
        confidence=0.0,
        regime_label=signal.regime_label,
    )


# ---------------------------------------------------------------------------
# Internal Causal Panel Preparation & Helpers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _CausalAlignedData:
    coins: tuple[str, ...]
    timestamps_ms: tuple[int, ...]
    closes: tuple[tuple[float, ...], ...]          # T x N
    log_closes: tuple[tuple[float, ...], ...]      # T x N
    returns: tuple[tuple[float, ...], ...]         # T x N (ret[0]=0.0)
    volumes_usd: tuple[tuple[float, ...], ...]     # T x N
    funding_rates: tuple[tuple[float, ...], ...]   # T x N
    mark_pxs: tuple[tuple[float, ...], ...]        # T x N
    oracle_pxs: tuple[tuple[float, ...], ...]      # T x N
    spread_bps: tuple[tuple[float, ...], ...]      # T x N
    bar_hours: float


def _get_spec_flags(specs: Any, coin: str) -> tuple[bool, bool]:
    """Return (is_delisted, only_isolated)."""
    if specs is None:
        return False, False
    spec = None
    if hasattr(specs, "get_spec"):
        try:
            spec = specs.get_spec(coin)
        except KeyError:
            return False, False
    elif isinstance(specs, Mapping):
        spec = specs.get(coin)
    if spec is None:
        return False, False
    return bool(getattr(spec, "is_delisted", False)), bool(getattr(spec, "only_isolated", False))


def _bar_to_fields(
    item: Any, coin: str, fallback_idx: int
) -> Optional[tuple[int, int, int, float, float, float, float, float, float]]:
    """Extract (ts_ms, event_ts_ms, receipt_ts_ms, close, volume_usd, funding_rate, mark_px, oracle_px, spread_bps) or None."""
    if isinstance(item, Mapping):
        ts = int(item.get("ts_ms", item.get("t", fallback_idx)))
        if item.get("event_ts_ms") is not None:
            ev = int(item["event_ts_ms"])
        elif item.get("bar_close_ts_ms") is not None:
            ev = int(item["bar_close_ts_ms"])
        elif item.get("T") is not None:
            ev = int(item["T"]) + 1
        else:
            ev = ts
        rc = int(item["receipt_ts_ms"]) if item.get("receipt_ts_ms") is not None else ev
        close = float(item.get("close", item.get("c", 0.0)))
        high = float(item.get("high", item.get("h", close)))
        low = float(item.get("low", item.get("l", close)))
        vol = float(item.get("volume", item.get("v", 0.0)))
        fr = float(item.get("funding_rate", item.get("fundingRate", 0.0)))
        mark = float(item.get("mark_px", close))
        oracle = float(item.get("oracle_px", close))
        bid = float(item.get("best_bid", close))
        ask = float(item.get("best_ask", close))
    else:
        ts = int(getattr(item, "ts_ms", fallback_idx))
        ev = int(getattr(item, "event_ts_ms", ts))
        rc = int(getattr(item, "receipt_ts_ms", ev))
        close = float(getattr(item, "close", 0.0))
        high = float(getattr(item, "high", close))
        low = float(getattr(item, "low", close))
        vol = float(getattr(item, "volume", 0.0))
        fr = float(getattr(item, "funding_rate", 0.0))
        mark = float(getattr(item, "mark_px", close))
        oracle = float(getattr(item, "oracle_px", close))
        bid = float(getattr(item, "best_bid", close))
        ask = float(getattr(item, "best_ask", close))

    if not math.isfinite(close) or close <= 0.0:
        return None
    vol_usd = max(0.0, vol * close) if math.isfinite(vol) else 0.0
    fr_clean = fr if math.isfinite(fr) else 0.0
    mark_clean = mark if (math.isfinite(mark) and mark > 0.0) else close
    oracle_clean = oracle if (math.isfinite(oracle) and oracle > 0.0) else close
    if math.isfinite(bid) and math.isfinite(ask) and bid > 0.0 and ask > bid:
        mid = 0.5 * (bid + ask)
        sp_bps = max(0.0, (ask - bid) / max(_EPS, mid) * 10_000.0)
    else:
        range_rel = (
            max(0.0, (high - low) / max(_EPS, close))
            if (math.isfinite(high) and math.isfinite(low) and high >= low > 0.0)
            else 0.0
        )
        sp_bps = max(2.0, 0.10 * range_rel * 10_000.0)
    return (ts, ev, rc, close, vol_usd, fr_clean, mark_clean, oracle_clean, sp_bps)


def _prepare_causal_data(
    panel_or_store: Any,
    *,
    as_of_ts_ms: Optional[int] = None,
    specs: Optional[Any] = None,
    candidate: Optional[PairCandidate] = None,
    include_isolated: bool = False,
    interval: str = "1h",
    lookback_bars: int = 500,
    min_legs: int = 2,
) -> Optional[_CausalAlignedData]:
    """Filter populated eligible coins and align timestamps causally without lookahead."""
    if panel_or_store is None:
        return None

    is_pit_store = hasattr(panel_or_store, "query_bars") and hasattr(panel_or_store, "get_panel")
    req_lookback = max(60, int(lookback_bars))
    min_anchor_needed = max(1, int(min_legs))
    if is_pit_store:
        stats_info = panel_or_store.summary_stats()
        coins_all = list(stats_info.get("candle_coins", []))
        if not coins_all:
            return None
        cutoff = as_of_ts_ms
        if cutoff is None:
            resolved_cutoff: Optional[int] = None
            db_path = getattr(panel_or_store, "db_path", None)
            if db_path is not None and str(db_path) != ":memory:":
                try:
                    ro_uri = f"{Path(db_path).resolve().as_uri()}?mode=ro"
                    with closing(sqlite3.connect(ro_uri, uri=True, timeout=10.0)) as conn:
                        row = conn.execute(
                            "SELECT MAX(CASE WHEN bar_close_ts_ms >= receipt_ts_ms THEN bar_close_ts_ms ELSE receipt_ts_ms END) "
                            "FROM candles WHERE interval = ?",
                            (interval,),
                        ).fetchone()
                        if row is not None and row[0] is not None:
                            resolved_cutoff = int(row[0])
                except sqlite3.Error:
                    resolved_cutoff = None
            if resolved_cutoff is None:
                max_ts = 0
                for c in coins_all:
                    rows = panel_or_store.get_raw_candle_timestamps(c, interval)
                    if rows:
                        max_ts = max(max_ts, rows[-1][1])
                resolved_cutoff = max_ts if max_ts > 0 else 0
            cutoff = resolved_cutoff
        if candidate is not None:
            coins_req = [c for c in candidate.legs if c in coins_all]
        else:
            coins_req = coins_all
        if not coins_req:
            return None
        panel_map: Mapping[str, Sequence[Any]] = panel_or_store.query_bars(
            coins_req, interval, int(cutoff)
        )
    elif isinstance(panel_or_store, Mapping):
        panel_map = panel_or_store
    else:
        raise TypeError(f"Unsupported panel type: {type(panel_or_store).__name__}")

    if not panel_map:
        return None

    if candidate is not None:
        raw_coins = list(dict.fromkeys(str(c) for c in candidate.legs))
        if len(raw_coins) < min_anchor_needed:
            return None
        for c in raw_coins:
            if c not in panel_map or not panel_map[c]:
                return None
            is_delisted, only_iso = _get_spec_flags(specs, c)
            if is_delisted or (only_iso and not include_isolated):
                return None
    else:
        raw_coins = sorted(str(c) for c in panel_map.keys())

    parsed_by_coin: dict[str, dict[int, tuple[float, float, float, float, float, float]]] = {}
    for coin in raw_coins:
        seq = panel_map.get(coin)
        if not seq:
            continue
        is_delisted, only_iso = _get_spec_flags(specs, coin)
        if is_delisted or (only_iso and not include_isolated):
            continue
        by_ts: dict[int, tuple[float, float, float, float, float, float]] = {}
        for idx, item in enumerate(seq):
            rec = _bar_to_fields(item, coin, idx)
            if rec is None:
                continue
            ts, ev, rc, close, vol_usd, fr, mark, oracle, sp_bps = rec
            if as_of_ts_ms is not None and (ts > as_of_ts_ms or ev > as_of_ts_ms or rc > as_of_ts_ms):
                continue
            by_ts[ts] = (close, vol_usd, fr, mark, oracle, sp_bps)
        if len(by_ts) >= 2:
            parsed_by_coin[coin] = by_ts

    if not parsed_by_coin:
        return None
    if candidate is not None and len(parsed_by_coin) != len(raw_coins):
        return None

    # Keep coins that share a common populated timeline without letting
    # late-listed, short, shifted-right/left, or tail-staggered coins collapse
    # pre-listing history when candidate is None.
    coins_sorted = tuple(sorted(parsed_by_coin.keys()))
    raw_ts_by_coin = {c: set(parsed_by_coin[c].keys()) for c in coins_sorted}
    eff_len: Callable[[int], int] = (
        (lambda length: min(length, req_lookback)) if is_pit_store else (lambda length: length)
    )

    if is_pit_store and candidate is None and len(coins_sorted) > min_anchor_needed:
        end_ts_list = sorted(max(raw_ts_by_coin[c]) for c in coins_sorted)
        n_ends = len(end_ts_list)
        end_freq: Counter[int] = Counter(end_ts_list)
        max_freq = max(end_freq.values())
        anchor_end_set: set[int] = {
            end_ts_list[(n_ends - 1) // 2],
            end_ts_list[n_ends // 2],
            end_ts_list[-1],
        }
        if max_freq >= 2:
            for ts_val, cnt in end_freq.items():
                if cnt == max_freq:
                    anchor_end_set.add(ts_val)
        anchor_ends = sorted(anchor_end_set)
        window_entries: list[tuple[tuple[str, ...], dict[str, set[int]]]] = []
        for end_ts in anchor_ends:
            recent_union = sorted(
                {ts for c in coins_sorted for ts in raw_ts_by_coin[c] if ts <= end_ts}
            )
            if len(recent_union) > req_lookback:
                start_floor = recent_union[-req_lookback]
                w_ts_all = {
                    c: {ts for ts in raw_ts_by_coin[c] if start_floor <= ts <= end_ts}
                    for c in coins_sorted
                }
            else:
                w_ts_all = {
                    c: {ts for ts in raw_ts_by_coin[c] if ts <= end_ts}
                    for c in coins_sorted
                }
            w_coins = tuple(c for c in coins_sorted if len(w_ts_all[c]) >= 2)
            if len(w_coins) >= min_anchor_needed:
                window_entries.append((w_coins, {c: w_ts_all[c] for c in w_coins}))
        if not window_entries:
            window_entries = [(coins_sorted, raw_ts_by_coin)]
    else:
        window_entries = [(coins_sorted, raw_ts_by_coin)]

    if candidate is None and len(coins_sorted) > min_anchor_needed:
        cand_best: dict[tuple[str, ...], tuple[int, int]] = {}

        def _record_cand(
            subset_key: tuple[str, ...], inter_len: int, anchor_idx: int
        ) -> None:
            prev = cand_best.get(subset_key)
            if prev is None or (eff_len(inter_len), inter_len, anchor_idx) > (
                eff_len(prev[0]),
                prev[0],
                prev[1],
            ):
                cand_best[subset_key] = (inter_len, anchor_idx)

        def _collect_window_candidates(
            w_coins: tuple[str, ...],
            w_ts: dict[str, set[int]],
            w_common_len: int,
            anchor_idx: int,
        ) -> None:
            _record_cand(w_coins, w_common_len, anchor_idx)
            if len(w_coins) <= min_anchor_needed or (is_pit_store and w_common_len >= req_lookback):
                return

            by_len_desc = sorted(w_coins, key=lambda c: (-len(w_ts[c]), c))
            min_ts_by_coin = {c: min(w_ts[c]) for c in w_coins}
            max_ts_by_coin = {c: max(w_ts[c]) for c in w_coins}

            def _emit_level_sets(ordered_coins: list[str]) -> None:
                cur_set: list[str] = []
                cur_inter: Optional[set[int]] = None
                i = 0
                n_ord = len(ordered_coins)
                while i < n_ord:
                    lvl_len = len(w_ts[ordered_coins[i]])
                    while i < n_ord and len(w_ts[ordered_coins[i]]) == lvl_len:
                        c = ordered_coins[i]
                        cur_set.append(c)
                        if cur_inter is None:
                            cur_inter = set(w_ts[c])
                        else:
                            cur_inter &= w_ts[c]
                        i += 1
                    if len(cur_set) >= min_anchor_needed and cur_inter is not None:
                        _record_cand(tuple(sorted(cur_set)), len(cur_inter), anchor_idx)

            # Source 1: Top-Down Length Level Sets U(ell) = {c : |T_c| >= ell}
            _emit_level_sets(by_len_desc)

            # Source 4: Temporal Window-Filtered Level Sets (protects against shifted-right/left rogue coins)
            seen_filtered: set[tuple[str, ...]] = {tuple(by_len_desc)}
            for end_bound in sorted(set(max_ts_by_coin.values())):
                sub = [c for c in by_len_desc if max_ts_by_coin[c] <= end_bound]
                if len(sub) >= min_anchor_needed:
                    sub_key = tuple(sub)
                    if sub_key not in seen_filtered:
                        seen_filtered.add(sub_key)
                        _emit_level_sets(sub)
            for start_bound in sorted(set(min_ts_by_coin.values())):
                sub = [c for c in by_len_desc if min_ts_by_coin[c] >= start_bound]
                if len(sub) >= min_anchor_needed:
                    sub_key = tuple(sub)
                    if sub_key not in seen_filtered:
                        seen_filtered.add(sub_key)
                        _emit_level_sets(sub)
            for min_b, max_b in sorted({(min_ts_by_coin[c], max_ts_by_coin[c]) for c in w_coins}):
                sub = [
                    c for c in by_len_desc
                    if min_ts_by_coin[c] >= min_b and max_ts_by_coin[c] <= max_b
                ]
                if len(sub) >= min_anchor_needed:
                    sub_key = tuple(sub)
                    if sub_key not in seen_filtered:
                        seen_filtered.add(sub_key)
                        _emit_level_sets(sub)

            # Sources 2 & 3: Bucketed Lossless Backward Greedy Peeling
            # (length-based fallback + co-occurrence multiplicity fallback)
            def _peel_greedy(use_cooccurrence_fallback: bool) -> None:
                ts_counts: Counter[int] = Counter()
                for c in w_coins:
                    ts_counts.update(w_ts[c])
                by_cnt: dict[int, set[int]] = {}
                for ts_val, cnt in ts_counts.items():
                    by_cnt.setdefault(cnt, set()).add(ts_val)
                remaining = list(w_coins)
                cur_inter_len = w_common_len

                while len(remaining) > min_anchor_needed:
                    max_rem_len = max(len(w_ts[c]) for c in remaining)
                    if eff_len(cur_inter_len) >= eff_len(max_rem_len):
                        break
                    rem_n = len(remaining)
                    almost_common = by_cnt.get(rem_n - 1)
                    if not almost_common:
                        if use_cooccurrence_fallback:
                            best_drop = max(
                                remaining,
                                key=lambda c: (
                                    -(sum(ts_counts[ts] for ts in w_ts[c]) / len(w_ts[c])),
                                    -len(w_ts[c]),
                                    min_ts_by_coin[c],
                                    c,
                                ),
                            )
                        else:
                            best_drop = max(
                                remaining,
                                key=lambda c: (-len(w_ts[c]), min_ts_by_coin[c], c),
                            )
                    else:
                        best_drop = max(
                            remaining,
                            key=lambda c: (
                                len(almost_common - w_ts[c]),
                                -len(w_ts[c]),
                                min_ts_by_coin[c],
                                c,
                            ),
                        )
                    for ts_val in w_ts[best_drop]:
                        old_cnt = ts_counts[ts_val]
                        by_cnt[old_cnt].discard(ts_val)
                        if not by_cnt[old_cnt]:
                            del by_cnt[old_cnt]
                        new_cnt = old_cnt - 1
                        if new_cnt > 0:
                            ts_counts[ts_val] = new_cnt
                            by_cnt.setdefault(new_cnt, set()).add(ts_val)
                        else:
                            del ts_counts[ts_val]
                    remaining.remove(best_drop)
                    cur_inter_len = len(by_cnt.get(len(remaining), ()))
                    _record_cand(tuple(sorted(remaining)), cur_inter_len, anchor_idx)

            _peel_greedy(use_cooccurrence_fallback=False)
            _peel_greedy(use_cooccurrence_fallback=True)

        for anchor_idx in range(len(window_entries) - 1, -1, -1):
            w_coins, w_ts = window_entries[anchor_idx]
            w_common_len = len(set.intersection(*(w_ts[c] for c in w_coins)))
            _collect_window_candidates(w_coins, w_ts, w_common_len, anchor_idx)
            if is_pit_store and len(w_coins) == len(coins_sorted) and w_common_len >= req_lookback:
                break

        # Global Selection: Floor-Constrained Coin-Bar Maximization
        l_anchor = max(eff_len(meta[0]) for meta in cand_best.values())
        if l_anchor < 2:
            best_c, (_, best_anchor_idx) = max(
                cand_best.items(),
                key=lambda kv: (kv[1][0], len(kv[0]), kv[1][1], kv[0]),
            )
        else:
            floor_len = min(l_anchor, max(min(12, l_anchor), int(0.75 * l_anchor)))
            eligible = [
                (k, meta) for k, meta in cand_best.items() if eff_len(meta[0]) >= floor_len
            ]
            if not eligible:
                eligible = list(cand_best.items())
            best_c, (_, best_anchor_idx) = max(
                eligible,
                key=lambda kv: (
                    len(kv[0]) * eff_len(kv[1][0]),
                    eff_len(kv[1][0]),
                    len(kv[0]),
                    kv[1][0],
                    kv[1][1],
                    kv[0],
                ),
            )
        coins_sorted = best_c
        win_ts = window_entries[best_anchor_idx][1]
        common_ts = sorted(set.intersection(*(win_ts[c] for c in coins_sorted)))
    else:
        ts_by_coin = window_entries[-1][1]
        coins_sorted = window_entries[-1][0]
        common_ts = sorted(set.intersection(*(ts_by_coin[c] for c in coins_sorted)))

    if is_pit_store and len(common_ts) > req_lookback:
        common_ts = common_ts[-req_lookback:]

    if len(common_ts) < 2:
        return None

    T = len(common_ts)
    N = len(coins_sorted)
    closes: list[tuple[float, ...]] = []
    log_closes: list[tuple[float, ...]] = []
    volumes_usd: list[tuple[float, ...]] = []
    funding_rates: list[tuple[float, ...]] = []
    mark_pxs: list[tuple[float, ...]] = []
    oracle_pxs: list[tuple[float, ...]] = []
    spread_bps: list[tuple[float, ...]] = []

    for ts in common_ts:
        row_c: list[float] = []
        row_lc: list[float] = []
        row_v: list[float] = []
        row_f: list[float] = []
        row_m: list[float] = []
        row_o: list[float] = []
        row_s: list[float] = []
        for coin in coins_sorted:
            c_px, v_usd, fr, mk, orc, sp = parsed_by_coin[coin][ts]
            row_c.append(c_px)
            row_lc.append(math.log(c_px))
            row_v.append(v_usd)
            row_f.append(fr)
            row_m.append(mk)
            row_o.append(orc)
            row_s.append(sp)
        closes.append(tuple(row_c))
        log_closes.append(tuple(row_lc))
        volumes_usd.append(tuple(row_v))
        funding_rates.append(tuple(row_f))
        mark_pxs.append(tuple(row_m))
        oracle_pxs.append(tuple(row_o))
        spread_bps.append(tuple(row_s))

    rets: list[tuple[float, ...]] = [(0.0,) * N]
    for t in range(1, T):
        rets.append(tuple(log_closes[t][j] - log_closes[t - 1][j] for j in range(N)))

    if T >= 2:
        diffs = [common_ts[i] - common_ts[i - 1] for i in range(1, T) if common_ts[i] > common_ts[i - 1]]
        diffs.sort()
        med_ms = diffs[len(diffs) // 2] if diffs else 3_600_000
        bar_hours = max(1.0 / 60.0, float(med_ms) / 3_600_000.0)
    else:
        bar_hours = 1.0

    return _CausalAlignedData(
        coins=coins_sorted,
        timestamps_ms=tuple(common_ts),
        closes=tuple(closes),
        log_closes=tuple(log_closes),
        returns=tuple(rets),
        volumes_usd=tuple(volumes_usd),
        funding_rates=tuple(funding_rates),
        mark_pxs=tuple(mark_pxs),
        oracle_pxs=tuple(oracle_pxs),
        spread_bps=tuple(spread_bps),
        bar_hours=bar_hours,
    )


def _round_trip_fee_bps(fee_schedule: Optional[FeeSchedule], n_legs: int, *, is_maker: bool = True) -> float:
    if fee_schedule is not None and callable(getattr(fee_schedule, "round_trip_bps", None)):
        if is_maker:
            return float(fee_schedule.round_trip_bps(maker_legs=2 * n_legs, taker_legs=0))
        return float(fee_schedule.round_trip_bps(maker_legs=0, taker_legs=2 * n_legs))
    return (3.0 if is_maker else 9.0) * float(n_legs)


def _sample_mean_std(vals: Sequence[float]) -> tuple[float, float]:
    n = len(vals)
    if n == 0:
        return 0.0, 0.0
    mu = math.fsum(vals) / n
    if n < 2:
        return mu, 0.0
    var = math.fsum((v - mu) ** 2 for v in vals) / (n - 1)
    return mu, math.sqrt(max(0.0, var))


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
    return max(-1.0, min(1.0, sxy / math.sqrt(sxx * syy)))


def _simple_ols(y: Sequence[float], x: Sequence[float]) -> tuple[float, float, float]:
    """Return (alpha, beta, r_squared) safely for 1D regression."""
    n = len(y)
    if n < 3:
        return 0.0, 1.0, 0.0
    mx = math.fsum(x) / n
    my = math.fsum(y) / n
    sxx = math.fsum((xi - mx) ** 2 for xi in x)
    syy = math.fsum((yi - my) ** 2 for yi in y)
    if sxx <= _EPS:
        return my, 1.0, 0.0
    sxy = math.fsum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
    beta = sxy / sxx
    alpha = my - beta * mx
    r2 = (sxy * sxy) / max(_EPS, sxx * syy) if syy > _EPS else 0.0
    return alpha, beta, max(0.0, min(1.0, r2))


def _clamp_beta(beta: float, lo: float = 0.25, hi: float = 4.0) -> float:
    if not math.isfinite(beta) or beta <= 0.0:
        return 1.0
    return max(lo, min(hi, beta))


def _pair_beta_weights(direction: int, beta: float) -> tuple[float, float]:
    """Normalize 2-leg weights to L1 = 1.0 (+direction on Y, -direction*beta on X)."""
    if direction == 0:
        return 0.0, 0.0
    b = _clamp_beta(beta)
    denom = 1.0 + b
    return float(direction) / denom, -float(direction) * b / denom


def _causal_top_coin_indices(data: _CausalAlignedData, t: int, max_coins: int) -> list[int]:
    """Select top max_coins strictly using trailing volume <= t (deterministic tie-break)."""
    N = len(data.coins)
    if N <= max_coins:
        return list(range(N))
    w_start = max(0, t - 23)
    scored = []
    for j in range(N):
        v = math.fsum(data.volumes_usd[u][j] for u in range(w_start, t + 1))
        scored.append((-v, data.coins[j], j))
    scored.sort()
    return sorted(item[2] for item in scored[:max_coins])


def _is_zero_dispersion(data: _CausalAlignedData, t: int, idxs: Sequence[int], window: int = 24) -> bool:
    """Return True if all selected assets have near-zero return dispersion up to t."""
    start = max(1, t - window + 1)
    if start > t:
        return True
    for j in idxs:
        rets = [data.returns[u][j] for u in range(start, t + 1)]
        _, sd = _sample_mean_std(rets)
        if sd > 1e-10:
            return False
    return True


def _causal_funding_carry_bps_hr(
    data: _CausalAlignedData,
    t: int,
    idxs: Sequence[int],
    weights: Sequence[float],
) -> float:
    """Compute expected carry (bps/hr) from causal trailing funding rates."""
    s_short = max(0, t - 3)
    s_long = max(0, t - 23)
    carry = 0.0
    for j, w in zip(idxs, weights):
        fr_4 = math.fsum(data.funding_rates[u][j] for u in range(s_short, t + 1)) / (t - s_short + 1)
        fr_24 = math.fsum(data.funding_rates[u][j] for u in range(s_long, t + 1)) / (t - s_long + 1)
        fr_est = 0.5 * fr_4 + 0.5 * fr_24
        carry -= float(w) * fr_est * 10_000.0
    return carry


def _causal_pair_spread_cost_bps(data: _CausalAlignedData, t: int, idxs: Sequence[int]) -> float:
    return math.fsum(data.spread_bps[t][j] for j in idxs)


def _solve_linear_ridge(a_mat: list[list[float]], b_vec: list[float], ridge: float = 1e-8) -> list[float]:
    n = len(b_vec)
    a = [[float(a_mat[i][j]) + (ridge if i == j else 0.0) for j in range(n)] for i in range(n)]
    b = [float(v) for v in b_vec]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[piv][col]) < 1e-14:
            a[piv][col] = 1e-12
        if piv != col:
            a[col], a[piv] = a[piv], a[col]
            b[col], b[piv] = b[piv], b[col]
        inv_p = 1.0 / a[col][col]
        for j in range(col, n):
            a[col][j] *= inv_p
        b[col] *= inv_p
        for r in range(n):
            if r != col and abs(a[r][col]) > 0.0:
                fac = a[r][col]
                for j in range(col, n):
                    a[r][j] -= fac * a[col][j]
                b[r] -= fac * b[col]
    return b


# ---------------------------------------------------------------------------
# Pure-Stdlib Causal ML Components (Sleeve 5)
# ---------------------------------------------------------------------------


def _sigmoid(z: float) -> float:
    if z >= 35.0:
        return 1.0 - 1e-15
    if z <= -35.0:
        return 1e-15
    return 1.0 / (1.0 + math.exp(-z))


@dataclass(frozen=True, slots=True)
class _CausalStump:
    feature_idx: int
    threshold: float
    left_val: float
    right_val: float


class _CausalMlEnsemble:
    """Strictly causal L2 Logistic + Newton GBT Stumps + Empirical-Bayes + Platt Calibrator."""

    def __init__(self, n_features: int, lr: float = 0.15, n_trees: int = 5, l2_reg: float = 2.0) -> None:
        self.n_features = n_features
        self.lr = lr
        self.n_trees = n_trees
        self.l2_reg = l2_reg
        self.means: list[float] = [0.0] * n_features
        self.stds: list[float] = [1.0] * n_features
        self.weights: list[float] = [0.0] * n_features
        self.bias: float = 0.0
        self.base_logit: float = 0.0
        self.trees: list[_CausalStump] = []
        self.platt_a: float = 1.0
        self.platt_b: float = 0.0
        self.bayes_prior_alpha: float = 4.0
        self.bayes_prior_beta: float = 4.0
        self.fitted: bool = False

    def fit(self, features: Sequence[Sequence[float]], labels: Sequence[int]) -> None:
        n = len(features)
        if n < 16 or len(labels) != n:
            self.fitted = False
            return

        # Chronological inner split: 75% core fit, 25% Platt calibration (all <= t - H)
        split = max(12, int(0.75 * n))
        x_tr = features[:split]
        y_tr = labels[:split]
        x_cal = features[split:] if split < n else features[-min(6, n) :]
        y_cal = labels[split:] if split < n else labels[-min(6, n) :]

        n_tr = len(x_tr)
        # 1. Standardize using training fold only
        means: list[float] = []
        stds: list[float] = []
        for j in range(self.n_features):
            col = [x_tr[i][j] for i in range(n_tr)]
            mu, sd = _sample_mean_std(col)
            means.append(mu)
            stds.append(sd if sd > 1e-9 else 1.0)
        self.means = means
        self.stds = stds

        xz_tr = [
            [max(-5.0, min(5.0, (row[j] - means[j]) / stds[j])) for j in range(self.n_features)]
            for row in x_tr
        ]

        # 2. L2-Regularized Logistic Regression via Newton/GD steps
        w = [0.0] * self.n_features
        b = 0.0
        pos_rate = max(0.05, min(0.95, math.fsum(y_tr) / n_tr))
        b = math.log(pos_rate / (1.0 - pos_rate))
        for _ in range(25):
            grad_w = [self.l2_reg * w[j] for j in range(self.n_features)]
            grad_b = 0.0
            for i in range(n_tr):
                z = b + math.fsum(w[j] * xz_tr[i][j] for j in range(self.n_features))
                err = _sigmoid(z) - float(y_tr[i])
                grad_b += err
                for j in range(self.n_features):
                    grad_w[j] += err * xz_tr[i][j]
            inv_n = 1.0 / n_tr
            b -= 0.25 * grad_b * inv_n
            for j in range(self.n_features):
                w[j] -= 0.25 * grad_w[j] * inv_n
        self.weights = w
        self.bias = b

        # 3. Newton-step Gradient Boosted Decision Stumps
        self.base_logit = math.log(pos_rate / (1.0 - pos_rate))
        f_scores = [self.base_logit] * n_tr
        trees: list[_CausalStump] = []
        for _ in range(self.n_trees):
            grads = [_sigmoid(f_scores[i]) - float(y_tr[i]) for i in range(n_tr)]
            hess = [max(1e-4, _sigmoid(f_scores[i]) * (1.0 - _sigmoid(f_scores[i]))) for i in range(n_tr)]
            best_gain = -1.0
            best_stump: Optional[_CausalStump] = None
            tot_g = math.fsum(grads)
            tot_h = math.fsum(hess)
            parent_score = (tot_g * tot_g) / (tot_h + self.l2_reg)

            for j in range(self.n_features):
                vals = sorted({xz_tr[i][j] for i in range(n_tr)})
                if len(vals) < 2:
                    continue
                # Candidate split midpoints (subsampled deterministically if > 10)
                step = max(1, (len(vals) - 1) // 8)
                cands = [0.5 * (vals[k] + vals[k + 1]) for k in range(0, len(vals) - 1, step)]
                for thr in cands:
                    gl = gr = hl = hr = 0.0
                    nl = nr = 0
                    for i in range(n_tr):
                        if xz_tr[i][j] <= thr:
                            gl += grads[i]
                            hl += hess[i]
                            nl += 1
                        else:
                            gr += grads[i]
                            hr += hess[i]
                            nr += 1
                    if nl < 3 or nr < 3:
                        continue
                    gain = (gl * gl) / (hl + self.l2_reg) + (gr * gr) / (hr + self.l2_reg) - parent_score
                    if gain > best_gain:
                        best_gain = gain
                        best_stump = _CausalStump(
                            feature_idx=j,
                            threshold=thr,
                            left_val=-gl / (hl + self.l2_reg),
                            right_val=-gr / (hr + self.l2_reg),
                        )
            if best_stump is None or best_gain <= 1e-6:
                break
            trees.append(best_stump)
            for i in range(n_tr):
                leaf = (
                    best_stump.left_val
                    if xz_tr[i][best_stump.feature_idx] <= best_stump.threshold
                    else best_stump.right_val
                )
                f_scores[i] += self.lr * leaf
        self.trees = trees

        # 4. Empirical-Bayes Beta posterior update + Platt calibration on x_cal
        wins = int(math.fsum(y_tr))
        self.bayes_prior_alpha = 4.0 + wins
        self.bayes_prior_beta = 4.0 + (n_tr - wins)

        if len(x_cal) >= 4:
            raw_scores = [self._raw_margin(row) for row in x_cal]
            pa, pb = 1.0, 0.0
            for _ in range(20):
                ga = gb = 0.0
                for s, yv in zip(raw_scores, y_cal):
                    p = _sigmoid(pa * s + pb)
                    err = p - float(yv)
                    ga += err * s
                    gb += err
                inv_c = 1.0 / len(x_cal)
                pa = max(0.1, min(5.0, pa - 0.15 * (ga * inv_c + 0.05 * (pa - 1.0))))
                pb = max(-3.0, min(3.0, pb - 0.15 * gb * inv_c))
            self.platt_a = pa
            self.platt_b = pb
        self.fitted = True

    def _raw_margin(self, row: Sequence[float]) -> float:
        xz = [max(-5.0, min(5.0, (row[j] - self.means[j]) / self.stds[j])) for j in range(self.n_features)]
        log_score = self.bias + math.fsum(self.weights[j] * xz[j] for j in range(self.n_features))
        gbt_score = self.base_logit
        for st in self.trees:
            gbt_score += self.lr * (st.left_val if xz[st.feature_idx] <= st.threshold else st.right_val)
        return 0.5 * log_score + 0.5 * gbt_score

    def predict_proba(self, row: Sequence[float]) -> float:
        if not self.fitted:
            return 0.5
        margin = self._raw_margin(row)
        p_platt = _sigmoid(self.platt_a * margin + self.platt_b)
        p_bayes = self.bayes_prior_alpha / max(1.0, self.bayes_prior_alpha + self.bayes_prior_beta)
        return max(0.01, min(0.99, 0.75 * p_platt + 0.25 * p_bayes))


# ---------------------------------------------------------------------------
# Core Per-Sleeve Trajectory Builders
# ---------------------------------------------------------------------------


def _build_pair_candidates_causal(
    data: _CausalAlignedData,
    t: int,
    candidate: Optional[PairCandidate],
    max_coins: int,
    max_pairs: int,
) -> list[tuple[int, int]]:
    if candidate is not None:
        idx_map = {c: i for i, c in enumerate(data.coins)}
        return [(idx_map[candidate.legs[0]], idx_map[candidate.legs[1]])]
    top_idxs = _causal_top_coin_indices(data, t, max_coins)
    all_pairs = list(combinations(top_idxs, 2))
    if len(all_pairs) <= max_pairs:
        return all_pairs
    # Rank causally up to bar t using rolling correlation & spread stationarity proxy (R6-18)
    w_start = max(1, t - 59)
    scored: list[tuple[float, str, tuple[int, int]]] = []
    for i, j in all_pairs:
        ri = [data.returns[u][i] for u in range(w_start, t + 1)]
        rj = [data.returns[u][j] for u in range(w_start, t + 1)]
        corr = _pearson_corr(ri, rj)
        li = [data.log_closes[u][i] for u in range(w_start - 1, t + 1)]
        lj = [data.log_closes[u][j] for u in range(w_start - 1, t + 1)]
        _, beta_p, _ = _simple_ols(li, lj)
        beta_p = _clamp_beta(beta_p) if beta_p > 0.0 else 1.0
        sp_p = [li[k] - beta_p * lj[k] for k in range(len(li))]
        vr_pen = 0.0
        if len(sp_p) >= 12:
            d1 = [sp_p[k] - sp_p[k - 1] for k in range(1, len(sp_p))]
            d4 = [sp_p[k] - sp_p[k - 4] for k in range(4, len(sp_p))]
            _, sd1 = _sample_mean_std(d1)
            _, sd4 = _sample_mean_std(d4)
            if sd1 > 1e-10:
                vr4 = (sd4 * sd4) / (4.0 * sd1 * sd1)
                vr_pen = 0.35 * max(-0.5, min(1.5, vr4 - 0.75))
        pair_name = f"{data.coins[i]}-{data.coins[j]}"
        scored.append((-corr + vr_pen, pair_name, (i, j)))
    scored.sort()
    return [item[2] for item in scored[:max_pairs]]


def _run_cointegration_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    stats_mod: Any,
    fee_schedule: Optional[FeeSchedule],
    candidate: Optional[PairCandidate],
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    max_pairs: int,
) -> list[SleeveSignal]:
    T = len(data.timestamps_ms)
    if T <= warmup_bars or len(data.coins) < 2 or (max_coins < 2 and candidate is None):
        return []
    fee_rt = _round_trip_fee_bps(fee_schedule, 2, is_maker=True)

    # Active pairs locked only from causal prefix at each refit bar
    signals: list[SleeveSignal] = []
    pair_state: dict[tuple[int, int], dict[str, Any]] = {}
    tracked_pairs: list[tuple[int, int]] = []

    for t in range(warmup_bars, T):
        if t == warmup_bars or (t - warmup_bars) % refit_stride == 0:
            tracked_pairs = _build_pair_candidates_causal(data, t, candidate, max_coins, max_pairs)
            tracked_set = set(tracked_pairs)
            for pk, pst in pair_state.items():
                if pk not in tracked_set:
                    if pst.get("dir", 0) != 0:
                        ca_x, cb_x = data.coins[pk[0]], data.coins[pk[1]]
                        signals.append(
                            SleeveSignal(
                                data.timestamps_ms[t], canonical_id, f"{ca_x}-{cb_x}",
                                (ca_x, cb_x), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT",
                            )
                        )
                    pst["dir"] = 0
                    pst["held"] = 0
            w_start = max(0, t - _DEFAULT_LOOKBACK_WINDOW + 1)
            for i, j in tracked_pairs:
                st = pair_state.setdefault((i, j), {"dir": 0, "held": 0, "alpha": 0.0, "beta": 1.0, "coint_ok": False, "hl": 24.0})
                ly = [data.log_closes[u][i] for u in range(w_start, t + 1)]
                lx = [data.log_closes[u][j] for u in range(w_start, t + 1)]
                if len(ly) >= 20:
                    try:
                        eg = stats_mod.engle_granger_test(ly, lx, trend="c", autolag="AIC", require_positive=False)
                        raw_beta = float(eg.hedge_ratio)
                        if not math.isfinite(raw_beta) or raw_beta <= 0.0:
                            st["coint_ok"] = False
                            continue
                        alpha = float(eg.alpha)
                        beta = _clamp_beta(raw_beta)
                        sp_win = [ly[k] - alpha - beta * lx[k] for k in range(len(ly))]
                        ou = stats_mod.ou_half_life(sp_win)
                        hl = float(ou.half_life_bars) if math.isfinite(ou.half_life_bars) else 999.0
                        adf_ok = True
                        if abs(beta - raw_beta) > 1e-3 and hasattr(stats_mod, "adf_test"):
                            adf_clamped = stats_mod.adf_test(sp_win, regression="c", autolag="AIC", n_coint_vars=2)
                            adf_ok = bool(adf_clamped.valid and adf_clamped.p_value <= 0.15)
                        coint_ok = bool(
                            eg.valid
                            and eg.p_value <= 0.15
                            and adf_ok
                            and ou.is_mean_reverting
                            and getattr(ou, "regime_status", "MEAN_REVERTING") == "MEAN_REVERTING"
                            and hl <= 120.0
                        )
                        st["alpha"] = alpha
                        st["beta"] = beta
                        st["coint_ok"] = coint_ok
                        st["hl"] = max(1.0, min(96.0, hl))
                    except Exception:
                        st["coint_ok"] = False

        for i, j in tracked_pairs:
            c_a, c_b = data.coins[i], data.coins[j]
            pair_id = f"{c_a}-{c_b}"
            ts_ms = data.timestamps_ms[t]
            st = pair_state[(i, j)]
            if _is_zero_dispersion(data, t, (i, j)):
                st["dir"] = 0
                st["held"] = 0
                signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
                continue

            alpha, beta = float(st["alpha"]), float(st["beta"])
            w_z = max(0, t - 59)
            sp_series = [data.log_closes[u][i] - alpha - beta * data.log_closes[u][j] for u in range(w_z, t + 1)]
            mu_s, sd_s = _sample_mean_std(sp_series)
            if sd_s <= 1e-10:
                st["dir"] = 0
                st["held"] = 0
                signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
                continue

            z_t = (sp_series[-1] - mu_s) / sd_s
            sp_bps_unit = sd_s * 10_000.0
            spread_cost = _causal_pair_spread_cost_bps(data, t, (i, j))
            entry_z = max(1.6, 0.35 + (fee_rt + spread_cost) / max(_EPS, sp_bps_unit))
            exit_z = 0.35
            stop_z = 4.2

            cur_dir = int(st["dir"])
            if cur_dir == 0:
                if st["coint_ok"] and abs(z_t) >= entry_z and abs(z_t) < stop_z:
                    cur_dir = -1 if z_t > 0.0 else 1
                    st["held"] = 1
            else:
                st["held"] += 1
                if (
                    not st["coint_ok"]
                    or abs(z_t) <= exit_z
                    or abs(z_t) >= stop_z
                    or st["held"] > int(min(72, max(12, round(3.0 * st["hl"]))))
                ):
                    cur_dir = 0
                    st["held"] = 0
            st["dir"] = cur_dir

            gross_edge = max(0.0, (abs(z_t) - exit_z) * sp_bps_unit) if cur_dir != 0 else 0.0
            net_edge = gross_edge - (fee_rt + spread_cost) if cur_dir != 0 else 0.0
            if cur_dir != 0 and net_edge <= 0.0:
                cur_dir = 0
                st["dir"] = 0
                st["held"] = 0
                net_edge = 0.0

            weights = _pair_beta_weights(cur_dir, beta)
            conf = max(0.0, min(1.0, abs(z_t) / 3.5)) if cur_dir != 0 else 0.0
            signals.append(
                SleeveSignal(
                    ts_ms=ts_ms,
                    sleeve_id=canonical_id,
                    pair_id=pair_id,
                    legs=(c_a, c_b),
                    target_weights=weights,
                    zscore=float(z_t),
                    expected_edge_bps=float(max(0.0, net_edge)),
                    expected_hold_hours=float(st["hl"] * data.bar_hours) if cur_dir != 0 else 0.0,
                    confidence=conf,
                    regime_label="COINT_ACTIVE" if st["coint_ok"] else "COINT_WEAK",
                )
            )
    return signals


def _run_kalman_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    stats_mod: Any,
    fee_schedule: Optional[FeeSchedule],
    candidate: Optional[PairCandidate],
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    max_pairs: int,
) -> list[SleeveSignal]:
    T = len(data.timestamps_ms)
    if T <= warmup_bars or len(data.coins) < 2 or (max_coins < 2 and candidate is None):
        return []
    fee_rt = _round_trip_fee_bps(fee_schedule, 2, is_maker=True)

    # Maintain incremental Kalman filter per active pair created strictly from t=0..current
    filters: dict[tuple[int, int], Any] = {}
    pair_dirs: dict[tuple[int, int], dict[str, int]] = {}
    signals: list[SleeveSignal] = []

    def _ensure_filter_at(i: int, j: int, up_to_t: int) -> tuple[Any, Any]:
        if (i, j) not in filters:
            kf = stats_mod.KalmanHedgeRatioFilter(
                n_predictors=1, include_intercept=True, delta=1e-3, init_cov_scale=5.0, adaptive_qr=True
            )
            # Warm causally from bar 0..up_to_t-1
            init_w = min(warmup_bars, up_to_t)
            if init_w >= 6:
                kf.warm_start_ols(
                    [data.log_closes[u][i] for u in range(init_w)],
                    [data.log_closes[u][j] for u in range(init_w)],
                )
            last_res = None
            for u in range(init_w, up_to_t):
                last_res = kf.step(data.log_closes[u][i], data.log_closes[u][j])
            filters[(i, j)] = (kf, up_to_t - 1, last_res)
            pair_dirs[(i, j)] = {"dir": 0, "held": 0}
        kf, synced_t, last_res = filters[(i, j)]
        for u in range(synced_t + 1, up_to_t + 1):
            last_res = kf.step(data.log_closes[u][i], data.log_closes[u][j])
        filters[(i, j)] = (kf, up_to_t, last_res)
        return kf, last_res

    tracked_pairs: list[tuple[int, int]] = []
    for t in range(warmup_bars, T):
        if t == warmup_bars or (t - warmup_bars) % refit_stride == 0:
            tracked_pairs = _build_pair_candidates_causal(data, t, candidate, max_coins, max_pairs)
            tracked_set = set(tracked_pairs)
            for pk, pst in pair_dirs.items():
                if pk not in tracked_set:
                    if pst.get("dir", 0) != 0:
                        ca_x, cb_x = data.coins[pk[0]], data.coins[pk[1]]
                        signals.append(
                            SleeveSignal(
                                data.timestamps_ms[t], canonical_id, f"{ca_x}-{cb_x}",
                                (ca_x, cb_x), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT",
                            )
                        )
                    pst["dir"] = 0
                    pst["held"] = 0

        # Advance any existing filter sequentially up to t? Only step tracked_pairs from their synced_t!
        for i, j in tracked_pairs:
            c_a, c_b = data.coins[i], data.coins[j]
            pair_id = f"{c_a}-{c_b}"
            ts_ms = data.timestamps_ms[t]
            _, k_step = _ensure_filter_at(i, j, t)
            st = pair_dirs[(i, j)]

            if _is_zero_dispersion(data, t, (i, j)) or k_step is None or not k_step.valid:
                st["dir"] = 0
                st["held"] = 0
                signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
                continue

            z_t = float(k_step.zscore)
            raw_beta = float(k_step.betas[0])
            if not math.isfinite(raw_beta) or raw_beta <= 0.0:
                st["dir"] = 0
                st["held"] = 0
                signals.append(
                    SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "NON_POSITIVE_BETA")
                )
                continue
            beta = _clamp_beta(raw_beta)
            inn_std_bps = math.sqrt(max(0.0, float(k_step.innovation_var))) * 10_000.0
            spread_cost = _causal_pair_spread_cost_bps(data, t, (i, j))
            entry_z = max(1.5, 0.30 + (fee_rt + spread_cost) / max(_EPS, inn_std_bps))
            exit_z = 0.30
            stop_z = 4.2

            cur_dir = st["dir"]
            if cur_dir == 0:
                if abs(z_t) >= entry_z and abs(z_t) < stop_z:
                    cur_dir = -1 if z_t > 0.0 else 1
                    st["held"] = 1
            else:
                st["held"] += 1
                if abs(z_t) <= exit_z or abs(z_t) >= stop_z or st["held"] > 48:
                    cur_dir = 0
                    st["held"] = 0
            st["dir"] = cur_dir

            gross_edge = max(0.0, (abs(z_t) - exit_z) * inn_std_bps) if cur_dir != 0 else 0.0
            net_edge = gross_edge - (fee_rt + spread_cost) if cur_dir != 0 else 0.0
            if cur_dir != 0 and net_edge <= 0.0:
                cur_dir = 0
                st["dir"] = 0
                st["held"] = 0
                net_edge = 0.0

            weights = _pair_beta_weights(cur_dir, beta)
            conf = max(0.0, min(1.0, abs(z_t) / 3.5)) if cur_dir != 0 else 0.0
            signals.append(
                SleeveSignal(
                    ts_ms=ts_ms,
                    sleeve_id=canonical_id,
                    pair_id=pair_id,
                    legs=(c_a, c_b),
                    target_weights=weights,
                    zscore=z_t,
                    expected_edge_bps=float(max(0.0, net_edge)),
                    expected_hold_hours=12.0 * data.bar_hours if cur_dir != 0 else 0.0,
                    confidence=conf,
                    regime_label="KALMAN_DYNAMIC",
                )
            )
    return signals


def _run_adaptive_zscore_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    stats_mod: Any,
    regimes_mod: Any,
    fee_schedule: Optional[FeeSchedule],
    candidate: Optional[PairCandidate],
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    max_pairs: int,
) -> list[SleeveSignal]:
    T = len(data.timestamps_ms)
    if T <= warmup_bars or len(data.coins) < 2 or (max_coins < 2 and candidate is None):
        return []
    fee_rt = _round_trip_fee_bps(fee_schedule, 2, is_maker=True)

    pair_state: dict[tuple[int, int], dict[str, Any]] = {}
    tracked_pairs: list[tuple[int, int]] = []
    signals: list[SleeveSignal] = []

    for t in range(warmup_bars, T):
        if t == warmup_bars or (t - warmup_bars) % refit_stride == 0:
            tracked_pairs = _build_pair_candidates_causal(data, t, candidate, max_coins, max_pairs)
            tracked_set = set(tracked_pairs)
            for pk, pst in pair_state.items():
                if pk not in tracked_set:
                    if pst.get("dir", 0) != 0:
                        ca_x, cb_x = data.coins[pk[0]], data.coins[pk[1]]
                        signals.append(
                            SleeveSignal(
                                data.timestamps_ms[t], canonical_id, f"{ca_x}-{cb_x}",
                                (ca_x, cb_x), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT",
                            )
                        )
                    pst["dir"] = 0
                    pst["held"] = 0
            w_start = max(0, t - 119)
            for i, j in tracked_pairs:
                st = pair_state.setdefault((i, j), {"dir": 0, "held": 0, "alpha": 0.0, "beta": 1.0, "theta": 0.1, "hl": 16.0, "beta_ok": False})
                ly = [data.log_closes[u][i] for u in range(w_start, t + 1)]
                lx = [data.log_closes[u][j] for u in range(w_start, t + 1)]
                alpha, raw_beta, _ = _simple_ols(ly, lx)
                if not math.isfinite(raw_beta) or raw_beta <= 0.0:
                    st["beta_ok"] = False
                    st["dir"] = 0
                    st["held"] = 0
                    continue
                beta = _clamp_beta(raw_beta)
                sp = [ly[k] - alpha - beta * lx[k] for k in range(len(ly))]
                ou = stats_mod.ou_half_life(sp)
                st["alpha"] = alpha
                st["beta"] = beta
                st["beta_ok"] = True
                st["theta"] = max(0.01, float(ou.theta)) if (ou.is_mean_reverting and math.isfinite(ou.theta)) else 0.02
                st["hl"] = max(1.0, min(96.0, float(ou.half_life_bars))) if math.isfinite(ou.half_life_bars) else 48.0

        for i, j in tracked_pairs:
            c_a, c_b = data.coins[i], data.coins[j]
            pair_id = f"{c_a}-{c_b}"
            ts_ms = data.timestamps_ms[t]
            st = pair_state[(i, j)]
            if _is_zero_dispersion(data, t, (i, j)):
                st["dir"] = 0
                st["held"] = 0
                signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
                continue
            if not st.get("beta_ok", False):
                st["dir"] = 0
                st["held"] = 0
                signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "NON_POSITIVE_BETA"))
                continue

            alpha, beta = float(st["alpha"]), float(st["beta"])
            w_z = max(0, t - 59)
            sp = [data.log_closes[u][i] - alpha - beta * data.log_closes[u][j] for u in range(w_z, t + 1)]
            mu_s, sd_s = _sample_mean_std(sp)
            if sd_s <= 1e-10:
                st["dir"] = 0
                st["held"] = 0
                signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
                continue

            z_t = (sp[-1] - mu_s) / sd_s
            sp_vol_bps = sd_s * 10_000.0
            spread_cost = _causal_pair_spread_cost_bps(data, t, (i, j))
            # Leung-Li / Bertram fee-floored adaptive entry threshold
            theta = float(st["theta"])
            fee_floor_z = (fee_rt + spread_cost) / max(_EPS, sp_vol_bps)
            entry_z = max(1.25 + 0.6 * math.exp(-5.0 * theta), fee_floor_z + 0.25)
            exit_z = max(0.15, 0.35 * math.exp(-3.0 * theta))
            stop_z = max(4.0, entry_z + 1.5)

            cur_dir = int(st["dir"])
            if cur_dir == 0:
                if abs(z_t) >= entry_z and abs(z_t) < stop_z:
                    cur_dir = -1 if z_t > 0.0 else 1
                    st["held"] = 1
            else:
                st["held"] += 1
                if abs(z_t) <= exit_z or abs(z_t) >= stop_z or st["held"] > 60:
                    cur_dir = 0
                    st["held"] = 0
            st["dir"] = cur_dir

            gross_edge = max(0.0, (abs(z_t) - exit_z) * sp_vol_bps) if cur_dir != 0 else 0.0
            net_edge = gross_edge - (fee_rt + spread_cost) if cur_dir != 0 else 0.0
            if cur_dir != 0 and net_edge <= 0.0:
                cur_dir = 0
                st["dir"] = 0
                st["held"] = 0
                net_edge = 0.0

            weights = _pair_beta_weights(cur_dir, beta)
            conf = max(0.0, min(1.0, abs(z_t) / max(1.0, entry_z + 1.5))) if cur_dir != 0 else 0.0
            signals.append(
                SleeveSignal(
                    ts_ms=ts_ms,
                    sleeve_id=canonical_id,
                    pair_id=pair_id,
                    legs=(c_a, c_b),
                    target_weights=weights,
                    zscore=float(z_t),
                    expected_edge_bps=float(max(0.0, net_edge)),
                    expected_hold_hours=float(st["hl"] * data.bar_hours) if cur_dir != 0 else 0.0,
                    confidence=conf,
                    regime_label="ADAPTIVE_OU",
                )
            )
    return signals


def _run_pca_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    stats_mod: Any,
    fee_schedule: Optional[FeeSchedule],
    candidate: Optional[PairCandidate],
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
) -> list[SleeveSignal]:
    T = len(data.timestamps_ms)
    if T <= warmup_bars or len(data.coins) < 2 or (max_coins < 2 and candidate is None):
        return []
    fee_rt = _round_trip_fee_bps(fee_schedule, 2, is_maker=True)

    signals: list[SleeveSignal] = []
    pca_model = None
    active_idxs: list[int] = []
    cached_scores: dict[str, Any] = {}
    pos_dir = 0
    held = 0
    active_pair: Optional[tuple[int, int]] = None

    for t in range(warmup_bars, T):
        if t == warmup_bars or (t - warmup_bars) % refit_stride == 0:
            active_idxs = _causal_top_coin_indices(data, t, max_coins)
            if candidate is not None:
                idx_map = {c: i for i, c in enumerate(data.coins)}
                for c in candidate.legs:
                    if idx_map[c] not in active_idxs:
                        active_idxs.append(idx_map[c])
                active_idxs.sort()
            w_start = max(1, t - 119)
            ret_mat = [[data.returns[u][j] for j in active_idxs] for u in range(w_start, t + 1)]
            coin_names = [data.coins[j] for j in active_idxs]
            if len(ret_mat) >= 20 and len(active_idxs) >= 2:
                try:
                    n_comp = min(2, max(1, len(active_idxs) - 1))
                    pca_model = stats_mod.fit_causal_pca_model(
                        ret_mat, coin_names, n_factors=n_comp, cov_shrinkage=0.05, min_valid_bars=20
                    )
                    w_score0 = max(1, t - 59)
                    sub_ret0 = [[data.returns[u][j] for j in active_idxs] for u in range(w_score0, t + 1)]
                    res0 = stats_mod.extract_pca_residuals(pca_model, sub_ret0, residual_mode="regression")
                    cached_scores = {
                        sc.coin: sc for sc in stats_mod.score_pca_residuals(pca_model, res0, demean_cum_residual=True)
                    }
                except Exception:
                    pca_model = None
                    cached_scores = {}

        ts_ms = data.timestamps_ms[t]
        if len(active_idxs) < 2:
            if pos_dir != 0 and active_pair is not None:
                ap0, ap1 = data.coins[active_pair[0]], data.coins[active_pair[1]]
                signals.append(SleeveSignal(ts_ms, canonical_id, f"{ap0}-{ap1}", (ap0, ap1), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT"))
            pos_dir = 0
            held = 0
            active_pair = None
            continue
        if _is_zero_dispersion(data, t, active_idxs) or pca_model is None or pca_model.n_factors == 0 or not cached_scores:
            c0, c1 = data.coins[active_idxs[0]], data.coins[active_idxs[1]]
            if pos_dir != 0 and active_pair is not None and active_pair != (active_idxs[0], active_idxs[1]):
                ap0, ap1 = data.coins[active_pair[0]], data.coins[active_pair[1]]
                signals.append(SleeveSignal(ts_ms, canonical_id, f"{ap0}-{ap1}", (ap0, ap1), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT"))
            pos_dir = 0
            held = 0
            active_pair = None
            signals.append(SleeveSignal(ts_ms, canonical_id, f"{c0}-{c1}", (c0, c1), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
            continue

        w_score = max(1, t - 59)
        sub_ret = [[data.returns[u][j] for j in active_idxs] for u in range(w_score, t + 1)]
        res_mat = stats_mod.extract_pca_residuals(pca_model, sub_ret, residual_mode="regression")

        live_scores: list[tuple[str, float, float, float]] = []
        for idx_col, coin in enumerate(pca_model.coins):
            ref_sc = cached_scores.get(coin)
            if ref_sc is None or not ref_sc.active:
                continue
            acc = 0.0
            cum_s: list[float] = []
            for r_row in res_mat:
                acc += float(r_row[idx_col])
                cum_s.append(acc)
            mu_c, sd_c = _sample_mean_std(cum_s)
            eq_sd = ref_sc.eq_std if (math.isfinite(ref_sc.eq_std) and ref_sc.eq_std > 1e-10) else max(1e-10, sd_c)
            s_cur = (cum_s[-1] - mu_c) / max(1e-10, eq_sd)
            if math.isfinite(s_cur):
                live_scores.append((coin, s_cur, eq_sd, ref_sc.ou_half_life_bars))

        if len(live_scores) < 2:
            c0, c1 = data.coins[active_idxs[0]], data.coins[active_idxs[1]]
            if pos_dir != 0 and active_pair is not None and active_pair != (active_idxs[0], active_idxs[1]):
                ap0, ap1 = data.coins[active_pair[0]], data.coins[active_pair[1]]
                signals.append(SleeveSignal(ts_ms, canonical_id, f"{ap0}-{ap1}", (ap0, ap1), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT"))
            pos_dir = 0
            held = 0
            active_pair = None
            signals.append(SleeveSignal(ts_ms, canonical_id, f"{c0}-{c1}", (c0, c1), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PCA_INACTIVE"))
            continue

        if candidate is not None and len(candidate.legs) >= 2:
            sc_map = {item[0]: item for item in live_scores}
            sc_a = sc_map.get(candidate.legs[0])
            sc_b = sc_map.get(candidate.legs[1])
            if sc_a is None or sc_b is None:
                c0, c1 = candidate.legs[0], candidate.legs[1]
                if pos_dir != 0 and active_pair is not None and (data.coins[active_pair[0]], data.coins[active_pair[1]]) != (c0, c1):
                    ap0, ap1 = data.coins[active_pair[0]], data.coins[active_pair[1]]
                    signals.append(SleeveSignal(ts_ms, canonical_id, f"{ap0}-{ap1}", (ap0, ap1), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT"))
                pos_dir = 0
                held = 0
                active_pair = None
                signals.append(SleeveSignal(ts_ms, canonical_id, f"{c0}-{c1}", (c0, c1), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PCA_INACTIVE"))
                continue
        else:
            sc_a = max(live_scores, key=lambda s: (s[1], s[0]))
            sc_b = min(live_scores, key=lambda s: (s[1], s[0]))
            if sc_a[0] == sc_b[0]:
                sc_b = sorted(live_scores, key=lambda s: (s[1], s[0]))[1]

        idx_map = {c: i for i, c in enumerate(data.coins)}
        ia, ib = idx_map[sc_a[0]], idx_map[sc_b[0]]
        pair_key = (ia, ib)
        pending_exit: Optional[SleeveSignal] = None
        if pair_key != active_pair:
            if pos_dir != 0 and active_pair is not None:
                ap0, ap1 = data.coins[active_pair[0]], data.coins[active_pair[1]]
                pending_exit = SleeveSignal(ts_ms, canonical_id, f"{ap0}-{ap1}", (ap0, ap1), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT")
            pos_dir = 0
            held = 0
            active_pair = pair_key

        z_diff = 0.5 * (sc_a[1] - sc_b[1])
        eq_bps = 0.5 * (sc_a[2] + sc_b[2]) * 10_000.0
        spread_cost = _causal_pair_spread_cost_bps(data, t, (ia, ib))
        entry_z = max(1.4, 0.3 + (fee_rt + spread_cost) / max(_EPS, eq_bps))
        exit_z = 0.30

        if pos_dir == 0:
            if abs(z_diff) >= entry_z and abs(z_diff) < 4.5:
                pos_dir = -1 if z_diff > 0.0 else 1
                held = 1
        else:
            held += 1
            if abs(z_diff) <= exit_z or abs(z_diff) >= 4.5 or held > 48:
                pos_dir = 0
                held = 0

        gross_edge = max(0.0, (abs(z_diff) - exit_z) * eq_bps) if pos_dir != 0 else 0.0
        net_edge = gross_edge - (fee_rt + spread_cost) if pos_dir != 0 else 0.0
        if pos_dir != 0 and net_edge <= 0.0:
            pos_dir = 0
            held = 0
            net_edge = 0.0

        w = (0.5 * pos_dir, -0.5 * pos_dir) if pos_dir != 0 else (0.0, 0.0)
        hl_est = min(48.0, max(2.0, 0.5 * (sc_a[3] + sc_b[3]))) if (
            math.isfinite(sc_a[3]) and math.isfinite(sc_b[3])
        ) else 16.0
        conf = max(0.0, min(1.0, abs(z_diff) / 3.5)) if pos_dir != 0 else 0.0
        signals.append(
            SleeveSignal(
                ts_ms=ts_ms,
                sleeve_id=canonical_id,
                pair_id=f"{sc_a[0]}-{sc_b[0]}",
                legs=(sc_a[0], sc_b[0]),
                target_weights=w,
                zscore=float(z_diff),
                expected_edge_bps=float(max(0.0, net_edge)),
                expected_hold_hours=hl_est * data.bar_hours if pos_dir != 0 else 0.0,
                confidence=conf,
                regime_label="PCA_RESIDUAL",
            )
        )
        if pending_exit is not None:
            signals.append(pending_exit)
    return signals


def _run_ml_pair_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    stats_mod: Any,
    fee_schedule: Optional[FeeSchedule],
    candidate: Optional[PairCandidate],
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    max_pairs: int,
) -> list[SleeveSignal]:
    T = len(data.timestamps_ms)
    if T <= warmup_bars or len(data.coins) < 2 or (max_coins < 2 and candidate is None):
        return []
    fee_rt = _round_trip_fee_bps(fee_schedule, 2, is_maker=True)
    H = _ML_LABEL_HORIZON_BARS

    # Pre-build per-pair causal feature history up to each bar t (NEVER accessing > t!)
    signals: list[SleeveSignal] = []
    pair_history: dict[tuple[int, int], list[tuple[int, list[float], float, float, float]]] = {}
    pair_models: dict[tuple[int, int], _CausalMlEnsemble] = {}
    pair_state: dict[tuple[int, int], dict[str, Any]] = {}
    tracked_pairs: list[tuple[int, int]] = []

    for t in range(warmup_bars, T):
        if t == warmup_bars or (t - warmup_bars) % refit_stride == 0:
            tracked_pairs = _build_pair_candidates_causal(data, t, candidate, max_coins, max_pairs)
            tracked_set = set(tracked_pairs)
            for pk, pst in pair_state.items():
                if pk not in tracked_set:
                    if pst.get("dir", 0) != 0:
                        ca_x, cb_x = data.coins[pk[0]], data.coins[pk[1]]
                        signals.append(
                            SleeveSignal(
                                data.timestamps_ms[t], canonical_id, f"{ca_x}-{cb_x}",
                                (ca_x, cb_x), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT",
                            )
                        )
                    pst["dir"] = 0
                    pst["held"] = 0

        for i, j in tracked_pairs:
            c_a, c_b = data.coins[i], data.coins[j]
            pair_id = f"{c_a}-{c_b}"
            ts_ms = data.timestamps_ms[t]
            hist = pair_history.setdefault((i, j), [])
            model = pair_models.setdefault((i, j), _CausalMlEnsemble(n_features=6))
            st = pair_state.setdefault((i, j), {"dir": 0, "held": 0, "beta": 1.0})

            if _is_zero_dispersion(data, t, (i, j)):
                st["dir"] = 0
                st["held"] = 0
                signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
                continue

            w_ols = max(0, t - 59)
            ly = [data.log_closes[u][i] for u in range(w_ols, t + 1)]
            lx = [data.log_closes[u][j] for u in range(w_ols, t + 1)]
            alpha, raw_beta, r2 = _simple_ols(ly, lx)
            if not math.isfinite(raw_beta) or raw_beta <= 0.0:
                st["dir"] = 0
                st["held"] = 0
                signals.append(
                    SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "NON_POSITIVE_BETA")
                )
                continue
            beta = _clamp_beta(raw_beta)
            st["beta"] = beta
            sp = [ly[k] - alpha - beta * lx[k] for k in range(len(ly))]
            mu_s, sd_s = _sample_mean_std(sp)
            if sd_s <= 1e-10:
                st["dir"] = 0
                st["held"] = 0
                signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
                continue

            z_t = (sp[-1] - mu_s) / sd_s
            sp_mom = (sp[-1] - sp[-min(4, len(sp))]) / max(_EPS, sd_s)
            corr_24 = _pearson_corr(
                [data.returns[u][i] for u in range(max(1, t - 23), t + 1)],
                [data.returns[u][j] for u in range(max(1, t - 23), t + 1)],
            )
            vol_ratio = sd_s * 10_000.0
            carry_dir = -1 if z_t > 0.0 else 1
            carry_bps = _causal_funding_carry_bps_hr(data, t, (i, j), _pair_beta_weights(carry_dir, beta))
            feat_t = [abs(z_t), -z_t * sp_mom, r2, corr_24, min(200.0, vol_ratio), carry_bps]
            sp_now = data.log_closes[t][i] - beta * data.log_closes[t][j]
            hist.append((t, feat_t, sp_now, beta, z_t))

            # Strictly causal model refit ONLY on settled labels: tau <= t - H
            if (t - warmup_bars) % refit_stride == 0:
                settled_x: list[list[float]] = []
                settled_y: list[int] = []
                for idx_h in range(len(hist)):
                    tau, f_tau, sp_tau, b_tau, z_tau = hist[idx_h]
                    if tau + H > t:
                        break
                    # Realized directional reversion at tau + H using beta fixed at tau
                    sp_fut = data.log_closes[tau + H][i] - b_tau * data.log_closes[tau + H][j]
                    pred_dir = -1.0 if z_tau >= 0.0 else 1.0
                    realized_rev = pred_dir * (sp_fut - sp_tau)
                    lbl = 1 if realized_rev > (fee_rt / 10_000.0) else 0
                    settled_x.append(f_tau)
                    settled_y.append(lbl)
                if len(settled_x) >= 18:
                    model.fit(settled_x[-180:], settled_y[-180:])

            p_win = model.predict_proba(feat_t)
            spread_cost = _causal_pair_spread_cost_bps(data, t, (i, j))
            sp_bps_unit = sd_s * 10_000.0
            exit_z = 0.35
            gross_edge = max(0.0, p_win * (abs(z_t) - exit_z) * sp_bps_unit)
            net_edge = gross_edge - (fee_rt + spread_cost)

            cur_dir = int(st["dir"])
            if cur_dir == 0:
                if model.fitted and p_win >= 0.52 and abs(z_t) >= 1.5 and abs(z_t) < 4.5 and net_edge > 0.0:
                    cur_dir = -1 if z_t > 0.0 else 1
                    st["held"] = 1
            else:
                st["held"] += 1
                if abs(z_t) <= exit_z or abs(z_t) >= 4.5 or st["held"] > 48:
                    cur_dir = 0
                    st["held"] = 0
            st["dir"] = cur_dir

            if cur_dir == 0:
                net_edge = 0.0
            weights = _pair_beta_weights(cur_dir, beta)
            conf = max(0.0, min(1.0, p_win)) if cur_dir != 0 else 0.0
            signals.append(
                SleeveSignal(
                    ts_ms=ts_ms,
                    sleeve_id=canonical_id,
                    pair_id=pair_id,
                    legs=(c_a, c_b),
                    target_weights=weights,
                    zscore=float(z_t),
                    expected_edge_bps=float(max(0.0, net_edge)),
                    expected_hold_hours=float(H * data.bar_hours) if cur_dir != 0 else 0.0,
                    confidence=conf,
                    regime_label="ML_BAYESIAN_ACTIVE" if model.fitted else "ML_WARMUP",
                )
            )
    return signals


def _run_regime_dependent_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    regimes_mod: Any,
    fee_schedule: Optional[FeeSchedule],
    candidate: Optional[PairCandidate],
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    max_pairs: int,
) -> list[SleeveSignal]:
    T = len(data.timestamps_ms)
    if T <= warmup_bars or len(data.coins) < 2 or (max_coins < 2 and candidate is None):
        return []
    fee_rt = _round_trip_fee_bps(fee_schedule, 2, is_maker=True)

    # Precompute strictly causal regime snapshots per pair over clean populated closes ONLY
    snaps_cache: dict[tuple[int, int], list[Any]] = {}
    pair_state: dict[tuple[int, int], dict[str, Any]] = {}
    tracked_pairs: list[tuple[int, int]] = []
    signals: list[SleeveSignal] = []

    for t in range(warmup_bars, T):
        if t == warmup_bars or (t - warmup_bars) % refit_stride == 0:
            tracked_pairs = _build_pair_candidates_causal(data, t, candidate, max_coins, max_pairs)
            tracked_set = set(tracked_pairs)
            for pk, pst in pair_state.items():
                if pk not in tracked_set:
                    if pst.get("dir", 0) != 0:
                        ca_x, cb_x = data.coins[pk[0]], data.coins[pk[1]]
                        signals.append(
                            SleeveSignal(
                                data.timestamps_ms[t], canonical_id, f"{ca_x}-{cb_x}",
                                (ca_x, cb_x), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT",
                            )
                        )
                    pst["dir"] = 0
                    pst["held"] = 0

        for i, j in tracked_pairs:
            c_a, c_b = data.coins[i], data.coins[j]
            pair_id = f"{c_a}-{c_b}"
            ts_ms = data.timestamps_ms[t]
            st = pair_state.setdefault((i, j), {"dir": 0, "held": 0})

            if _is_zero_dispersion(data, t, (i, j)):
                st["dir"] = 0
                st["held"] = 0
                signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
                continue

            if (i, j) not in snaps_cache:
                # Pass strictly clean populated series_a, series_b -> guaranteed causal bar-by-bar!
                px_a = [data.closes[u][i] for u in range(T)]
                px_b = [data.closes[u][j] for u in range(T)]
                try:
                    snaps_cache[(i, j)] = regimes_mod.evaluate_regimes(
                        px_a, px_b, fee_schedule=fee_schedule, min_bars=min(24, T)
                    )
                except Exception:
                    snaps_cache[(i, j)] = []

            snaps = snaps_cache[(i, j)]
            snap_t = snaps[t] if t < len(snaps) else None
            regime_lbl = snap_t.regime_label if snap_t is not None else "NORMAL_MR"
            tradable = bool(snap_t.thresholds.tradable) if snap_t is not None else True

            w_ols = max(0, t - 59)
            ly = [data.log_closes[u][i] for u in range(w_ols, t + 1)]
            lx = [data.log_closes[u][j] for u in range(w_ols, t + 1)]
            alpha, raw_beta, _ = _simple_ols(ly, lx)
            if not math.isfinite(raw_beta) or raw_beta <= 0.0:
                st["dir"] = 0
                st["held"] = 0
                signals.append(
                    SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "NON_POSITIVE_BETA")
                )
                continue
            beta = _clamp_beta(raw_beta)
            sp = [ly[k] - alpha - beta * lx[k] for k in range(len(ly))]
            mu_s, sd_s = _sample_mean_std(sp)
            if sd_s <= 1e-10:
                st["dir"] = 0
                st["held"] = 0
                signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
                continue

            z_t = (sp[-1] - mu_s) / sd_s
            sp_bps_unit = sd_s * 10_000.0
            spread_cost = _causal_pair_spread_cost_bps(data, t, (i, j))
            entry_z = float(snap_t.thresholds.entry_z) if snap_t is not None else 1.75
            exit_z = float(snap_t.thresholds.exit_z) if snap_t is not None else 0.35
            stop_z = float(snap_t.thresholds.stop_z) if snap_t is not None else 4.2

            # Suppress / flatten during correlation breakdown or crisis jump regimes
            regime_halted = (not tradable) or regime_lbl in (
                regimes_mod.REGIME_CORRELATION_BREAKDOWN,
                regimes_mod.REGIME_CRISIS_JUMP,
            )

            cur_dir = int(st["dir"])
            if regime_halted:
                cur_dir = 0
                st["held"] = 0
            elif cur_dir == 0:
                if abs(z_t) >= entry_z and abs(z_t) < stop_z:
                    cur_dir = -1 if z_t > 0.0 else 1
                    st["held"] = 1
            else:
                st["held"] += 1
                if abs(z_t) <= exit_z or abs(z_t) >= stop_z or st["held"] > 48:
                    cur_dir = 0
                    st["held"] = 0
            st["dir"] = cur_dir

            gross_edge = max(0.0, (abs(z_t) - exit_z) * sp_bps_unit) if cur_dir != 0 else 0.0
            net_edge = gross_edge - (fee_rt + spread_cost) if cur_dir != 0 else 0.0
            if cur_dir != 0 and net_edge <= 0.0:
                cur_dir = 0
                st["dir"] = 0
                st["held"] = 0
                net_edge = 0.0

            weights = _pair_beta_weights(cur_dir, beta)
            conf = max(0.0, min(1.0, abs(z_t) / max(1.0, entry_z + 1.5))) if cur_dir != 0 else 0.0
            signals.append(
                SleeveSignal(
                    ts_ms=ts_ms,
                    sleeve_id=canonical_id,
                    pair_id=pair_id,
                    legs=(c_a, c_b),
                    target_weights=weights,
                    zscore=float(z_t),
                    expected_edge_bps=float(max(0.0, net_edge)),
                    expected_hold_hours=12.0 * data.bar_hours if cur_dir != 0 else 0.0,
                    confidence=conf,
                    regime_label=str(regime_lbl),
                )
            )
    return signals


def _run_lead_lag_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    fee_schedule: Optional[FeeSchedule],
    candidate: Optional[PairCandidate],
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    max_pairs: int,
) -> list[SleeveSignal]:
    T = len(data.timestamps_ms)
    if T <= warmup_bars or len(data.coins) < 2 or (max_coins < 2 and candidate is None):
        return []
    fee_rt = _round_trip_fee_bps(fee_schedule, 2, is_maker=True)
    taxonomy = classify_asset_metadata(data.coins)

    pair_state: dict[tuple[int, int], dict[str, Any]] = {}
    tracked_pairs: list[tuple[int, int]] = []
    signals: list[SleeveSignal] = []

    for t in range(warmup_bars, T):
        if t == warmup_bars or (t - warmup_bars) % refit_stride == 0:
            tracked_pairs = _build_pair_candidates_causal(data, t, candidate, max_coins, max_pairs)
            tracked_set = set(tracked_pairs)
            for pk, pst in pair_state.items():
                if pk not in tracked_set:
                    if pst.get("dir", 0) != 0:
                        ca_x, cb_x = data.coins[pk[0]], data.coins[pk[1]]
                        signals.append(
                            SleeveSignal(
                                data.timestamps_ms[t], canonical_id, f"{ca_x}-{cb_x}",
                                (ca_x, cb_x), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT",
                            )
                        )
                    pst["dir"] = 0
                    pst["held"] = 0
            w_start = max(2, t - 47)
            for i, j in tracked_pairs:
                st = pair_state.setdefault((i, j), {"leader": i, "laggard": j, "lag": 1, "corr": 0.0, "beta": 1.0})
                ri = [data.returns[u][i] for u in range(w_start, t + 1)]
                rj = [data.returns[u][j] for u in range(w_start, t + 1)]
                # Test lag-1 and lag-2 in both orientations
                best = (0.0, i, j, 1)
                for lag in (1, 2):
                    if len(ri) > lag + 6:
                        c_ij = _pearson_corr(ri[:-lag], rj[lag:])
                        c_ji = _pearson_corr(rj[:-lag], ri[lag:])
                        if abs(c_ij) > abs(best[0]):
                            best = (c_ij, i, j, lag)
                        if abs(c_ji) > abs(best[0]):
                            best = (c_ji, j, i, lag)
                # Break ties with taxonomy leader_role when correlations are close
                ti = taxonomy.get(data.coins[i])
                tj = taxonomy.get(data.coins[j])
                if abs(best[0]) < 0.15 and ti is not None and tj is not None and ti.leader_role != tj.leader_role:
                    if ti.leader_role == "leader":
                        best = (0.15, i, j, 1)
                    else:
                        best = (0.15, j, i, 1)
                st["corr"] = best[0]
                st["leader"] = best[1]
                st["laggard"] = best[2]
                st["lag"] = best[3]

        for i, j in tracked_pairs:
            c_a, c_b = data.coins[i], data.coins[j]
            pair_id = f"{c_a}-{c_b}"
            ts_ms = data.timestamps_ms[t]
            st = pair_state[(i, j)]
            if _is_zero_dispersion(data, t, (i, j)):
                st["dir"] = 0
                st["held"] = 0
                signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
                continue

            ldr = int(st["leader"])
            lgr = int(st["laggard"])
            lag = int(st["lag"])
            corr = float(st["corr"])

            w_ret = max(1, t - 23)
            r_ldr_hist = [data.returns[u][ldr] for u in range(w_ret, t + 1)]
            r_lgr_hist = [data.returns[u][lgr] for u in range(w_ret, t + 1)]
            _, sd_ldr = _sample_mean_std(r_ldr_hist)
            _, sd_lgr = _sample_mean_std(r_lgr_hist)
            if sd_ldr <= 1e-10 or sd_lgr <= 1e-10:
                st["dir"] = 0
                st["held"] = 0
                signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
                continue

            # Expected laggard catch-up vs leader's recent lag-bar shock (or cascade dislocation)
            ldr_shock = math.fsum(data.returns[u][ldr] for u in range(max(1, t - lag + 1), t + 1))
            lgr_move = data.returns[t][lgr]
            z_ldr = ldr_shock / max(_EPS, sd_ldr * math.sqrt(lag))
            dislocation_z = z_ldr * (1.0 if corr >= 0.0 else -1.0) - (lgr_move / max(_EPS, sd_lgr))

            spread_cost = _causal_pair_spread_cost_bps(data, t, (i, j))
            # Expected catch-up edge in bps
            gross_edge = abs(dislocation_z) * abs(corr) * sd_lgr * 10_000.0
            net_edge = gross_edge - (fee_rt + spread_cost)

            if abs(dislocation_z) >= 1.25 and abs(corr) >= 0.12 and net_edge > 0.0:
                # Long laggard / short leader when dislocation_z > 0 (positive catch-up expected)
                lgr_dir = 1.0 if dislocation_z > 0.0 else -1.0
                if lgr == i:
                    w = (0.5 * lgr_dir, -0.5 * lgr_dir)
                else:
                    w = (-0.5 * lgr_dir, 0.5 * lgr_dir)
                conf = max(0.0, min(1.0, abs(dislocation_z) * abs(corr) / 2.5))
                st["dir"] = 1
            else:
                w = (0.0, 0.0)
                net_edge = 0.0
                conf = 0.0
                st["dir"] = 0

            signals.append(
                SleeveSignal(
                    ts_ms=ts_ms,
                    sleeve_id=canonical_id,
                    pair_id=pair_id,
                    legs=(c_a, c_b),
                    target_weights=w,
                    zscore=float(dislocation_z),
                    expected_edge_bps=float(max(0.0, net_edge)),
                    expected_hold_hours=float(max(1, lag) * data.bar_hours) if conf > 0.0 else 0.0,
                    confidence=conf,
                    regime_label="LEAD_LAG_CASCADE" if abs(dislocation_z) >= 2.5 else "LEAD_LAG_RV",
                )
            )
    return signals


def _run_funding_aware_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    stats_mod: Any = _default_stats,
    fee_schedule: Optional[FeeSchedule],
    candidate: Optional[PairCandidate],
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
    max_pairs: int,
    mode: Literal["combined", "funding_only", "basis_only"] = "combined",
) -> list[SleeveSignal]:
    """Implements sleeve_8 (combined), sleeve_11 (funding_only), sleeve_12 (basis_only)."""
    T = len(data.timestamps_ms)
    if T <= warmup_bars or len(data.coins) < 2 or (max_coins < 2 and candidate is None):
        return []
    fee_rt = _round_trip_fee_bps(fee_schedule, 2, is_maker=True)

    pair_state: dict[tuple[int, int], dict[str, Any]] = {}
    tracked_pairs: list[tuple[int, int]] = []
    signals: list[SleeveSignal] = []

    for t in range(warmup_bars, T):
        if t == warmup_bars or (t - warmup_bars) % refit_stride == 0:
            tracked_pairs = _build_pair_candidates_causal(data, t, candidate, max_coins, max_pairs)
            tracked_set = set(tracked_pairs)
            for pk, pst in pair_state.items():
                if pk not in tracked_set:
                    if pst.get("dir", 0) != 0:
                        ca_x, cb_x = data.coins[pk[0]], data.coins[pk[1]]
                        signals.append(
                            SleeveSignal(
                                data.timestamps_ms[t], canonical_id, f"{ca_x}-{cb_x}",
                                (ca_x, cb_x), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT",
                            )
                        )
                    pst["dir"] = 0
                    pst["held"] = 0

        for i, j in tracked_pairs:
            c_a, c_b = data.coins[i], data.coins[j]
            pair_id = f"{c_a}-{c_b}"
            ts_ms = data.timestamps_ms[t]
            st = pair_state.setdefault((i, j), {"dir": 0, "held": 0})
            spread_cost = _causal_pair_spread_cost_bps(data, t, (i, j))
            total_cost_bps = fee_rt + spread_cost

            # Causal funding carry (short positive-funding asset, long negative-funding asset)
            # Test weights (-0.5, 0.5) => short A, long B
            carry_short_a_bps_hr = _causal_funding_carry_bps_hr(data, t, (i, j), (-0.5, 0.5))
            carry_dir = 1 if carry_short_a_bps_hr < 0.0 else (-1 if carry_short_a_bps_hr > 0.0 else 0)
            best_carry_bps_hr = abs(carry_short_a_bps_hr)
            carry_24h_bps = best_carry_bps_hr * 24.0

            # Causal mark-vs-oracle basis differential (short overpriced basis, long underpriced basis)
            b_a = (data.mark_pxs[t][i] - data.oracle_pxs[t][i]) / max(_EPS, data.oracle_pxs[t][i]) * 10_000.0
            b_b = (data.mark_pxs[t][j] - data.oracle_pxs[t][j]) / max(_EPS, data.oracle_pxs[t][j]) * 10_000.0
            basis_diff_bps = 0.5 * (b_a - b_b)

            # Price mean-reversion component (only for combined mode)
            zero_disp = _is_zero_dispersion(data, t, (i, j))
            z_price = 0.0
            price_dir = 0
            price_edge_bps = 0.0
            price_hold_h = 12.0 * data.bar_hours
            if mode == "combined" and not zero_disp:
                w_ols = max(0, t - 59)
                ly = [data.log_closes[u][i] for u in range(w_ols, t + 1)]
                lx = [data.log_closes[u][j] for u in range(w_ols, t + 1)]
                alpha, raw_beta, _ = _simple_ols(ly, lx)
                if not math.isfinite(raw_beta) or raw_beta <= 0.0:
                    st["dir"] = 0
                    signals.append(
                        SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "NON_POSITIVE_BETA")
                    )
                    continue
                beta = _clamp_beta(raw_beta)
                sp = [ly[k] - alpha - beta * lx[k] for k in range(len(ly))]
                mu_s, sd_s = _sample_mean_std(sp)
                if sd_s > 1e-10:
                    z_price = (sp[-1] - mu_s) / sd_s
                    sp_bps_unit = sd_s * 10_000.0
                    if abs(z_price) >= 1.75:
                        price_dir = -1 if z_price > 0.0 else 1
                        price_edge_bps = max(0.0, (abs(z_price) - 0.35) * sp_bps_unit)
                        # R6-19: scale expected carry horizon using causal OU half-life
                        try:
                            ou_fit = stats_mod.ou_half_life(sp)
                            if math.isfinite(ou_fit.half_life_bars) and ou_fit.half_life_bars > 0.0:
                                price_hold_h = min(72.0, max(6.0, 1.5 * float(ou_fit.half_life_bars) * data.bar_hours))
                        except Exception:
                            pass

            if mode == "funding_only":
                if zero_disp and best_carry_bps_hr <= 1e-6:
                    w = (0.0, 0.0)
                    net_edge = 0.0
                    z_out = 0.0
                    hold_h = 0.0
                    conf = 0.0
                else:
                    net_carry = carry_24h_bps - total_cost_bps
                    if net_carry > 0.0 and carry_dir != 0:
                        w = (0.5 * carry_dir, -0.5 * carry_dir)
                        net_edge = net_carry
                        z_out = float(-carry_dir * best_carry_bps_hr)
                        hold_h = 24.0
                        conf = max(0.0, min(1.0, net_carry / 30.0))
                    else:
                        w = (0.0, 0.0)
                        net_edge = 0.0
                        z_out = 0.0
                        hold_h = 0.0
                        conf = 0.0
                st["dir"] = 1 if conf > 0.0 or any(abs(wx) > 0.0 for wx in w) else 0
                signals.append(
                    SleeveSignal(
                        ts_ms=ts_ms,
                        sleeve_id=canonical_id,
                        pair_id=pair_id,
                        legs=(c_a, c_b),
                        target_weights=w,
                        zscore=z_out,
                        expected_edge_bps=float(max(0.0, net_edge)),
                        expected_hold_hours=hold_h,
                        confidence=conf,
                        regime_label="FUNDING_CARRY_ARB",
                    )
                )
                continue

            if mode == "basis_only":
                net_basis = abs(basis_diff_bps) - total_cost_bps
                if net_basis > 2.0:
                    b_dir = -1.0 if basis_diff_bps > 0.0 else 1.0
                    w = (0.5 * b_dir, -0.5 * b_dir)
                    net_edge = net_basis
                    conf = max(0.0, min(1.0, net_basis / 25.0))
                    hold_h = 8.0
                else:
                    w = (0.0, 0.0)
                    net_edge = 0.0
                    conf = 0.0
                    hold_h = 0.0
                st["dir"] = 1 if any(abs(wx) > 0.0 for wx in w) else 0
                signals.append(
                    SleeveSignal(
                        ts_ms=ts_ms,
                        sleeve_id=canonical_id,
                        pair_id=pair_id,
                        legs=(c_a, c_b),
                        target_weights=w,
                        zscore=float(basis_diff_bps / 5.0),
                        expected_edge_bps=float(max(0.0, net_edge)),
                        expected_hold_hours=hold_h,
                        confidence=conf,
                        regime_label="BASIS_CARRY",
                    )
                )
                continue

            # Combined mode (sleeve_8_funding_aware):
            # 1) Pure funding-carry opportunity when carry_24h > cost + 2 bps
            # 2) Price-MR trade vetoed if expected OU-horizon funding carry erodes net edge <= 0
            chosen_dir = 0
            net_edge = 0.0
            hold_h = 0.0
            if price_dir != 0:
                p_carry_h = _causal_funding_carry_bps_hr(data, t, (i, j), (0.5 * price_dir, -0.5 * price_dir)) * price_hold_h
                cand_net = price_edge_bps + p_carry_h - total_cost_bps
                if cand_net > 0.0:
                    chosen_dir = price_dir
                    net_edge = cand_net
                    hold_h = price_hold_h
            if chosen_dir == 0 and carry_dir != 0:
                cand_carry_net = carry_24h_bps - total_cost_bps
                if cand_carry_net > 2.0:
                    chosen_dir = carry_dir
                    net_edge = cand_carry_net
                    hold_h = 24.0

            if zero_disp and best_carry_bps_hr <= 1e-6:
                chosen_dir = 0
                net_edge = 0.0
                hold_h = 0.0

            st["dir"] = 1 if chosen_dir != 0 else 0
            w = (0.5 * chosen_dir, -0.5 * chosen_dir) if chosen_dir != 0 else (0.0, 0.0)
            z_out = z_price if (price_dir != 0 and chosen_dir == price_dir) else (float(-chosen_dir * best_carry_bps_hr) if chosen_dir != 0 else float(z_price))
            conf = max(0.0, min(1.0, net_edge / 30.0)) if chosen_dir != 0 else 0.0
            signals.append(
                SleeveSignal(
                    ts_ms=ts_ms,
                    sleeve_id=canonical_id,
                    pair_id=pair_id,
                    legs=(c_a, c_b),
                    target_weights=w,
                    zscore=float(z_out),
                    expected_edge_bps=float(max(0.0, net_edge)),
                    expected_hold_hours=hold_h,
                    confidence=conf,
                    regime_label="FUNDING_CARRY" if (chosen_dir == carry_dir and carry_24h_bps > total_cost_bps + 2.0) else "FUNDING_FILTERED_MR",
                )
            )
    return signals


def _run_multi_asset_basket_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    stats_mod: Any,
    fee_schedule: Optional[FeeSchedule],
    candidate: Optional[PairCandidate],
    warmup_bars: int,
    refit_stride: int,
    max_coins: int,
) -> list[SleeveSignal]:
    T = len(data.timestamps_ms)
    if T <= warmup_bars or len(data.coins) < 3:
        return []

    signals: list[SleeveSignal] = []
    basket_idxs: tuple[int, ...] = ()
    base_weights: tuple[float, ...] = ()
    pos_dir = 0
    held = 0

    for t in range(warmup_bars, T):
        pending_exit: Optional[SleeveSignal] = None
        if t == warmup_bars or (t - warmup_bars) % refit_stride == 0:
            prev_basket = basket_idxs
            if candidate is not None and len(candidate.legs) >= 3:
                idx_map = {c: i for i, c in enumerate(data.coins)}
                basket_idxs = tuple(idx_map[c] for c in candidate.legs)
            else:
                top_idxs = _causal_top_coin_indices(data, t, min(4, max_coins))
                basket_idxs = tuple(top_idxs[: min(4, len(top_idxs))])
            if basket_idxs != prev_basket:
                if pos_dir != 0 and len(prev_basket) >= 3:
                    prev_legs = tuple(data.coins[idx] for idx in prev_basket)
                    pending_exit = SleeveSignal(
                        ts_ms=data.timestamps_ms[t],
                        sleeve_id=canonical_id,
                        pair_id="-".join(prev_legs),
                        legs=prev_legs,
                        target_weights=(0.0,) * len(prev_legs),
                        zscore=0.0,
                        expected_edge_bps=0.0,
                        expected_hold_hours=0.0,
                        confidence=0.0,
                        regime_label="PAIR_ROTATED_EXIT",
                    )
                pos_dir = 0
                held = 0

            k = len(basket_idxs)
            w_start = max(0, t - 239)
            win_len = t - w_start + 1
            if k >= 3 and win_len >= 20:
                # Dollar-neutral ridge-OLS reparameterization (exact universe.py:839-876)
                y_diff = [data.log_closes[u][basket_idxs[0]] - data.log_closes[u][basket_idxs[k - 1]] for u in range(w_start, t + 1)]
                x_diff = [
                    [1.0] + [data.log_closes[u][basket_idxs[m]] - data.log_closes[u][basket_idxs[k - 1]] for m in range(1, k - 1)]
                    for u in range(w_start, t + 1)
                ]
                p_dim = k - 1
                xtx = [[0.0] * p_dim for _ in range(p_dim)]
                xty = [0.0] * p_dim
                for row, yv in zip(x_diff, y_diff):
                    for a in range(p_dim):
                        xty[a] += row[a] * yv
                        for b in range(a, p_dim):
                            xtx[a][b] += row[a] * row[b]
                for a in range(p_dim):
                    for b in range(a):
                        xtx[a][b] = xtx[b][a]
                for a in range(1, p_dim):
                    xtx[a][a] += 1e-4 * win_len
                params = _solve_linear_ridge(xtx, xty, ridge=1e-8)
                gammas = params[1:]
                raw_w = [1.0] + [-g for g in gammas] + [-1.0 + math.fsum(gammas)]
                l1 = math.fsum(abs(x) for x in raw_w)
                w_list = [x / l1 for x in raw_w] if l1 > _EPS else ([0.5] + [-0.5 / (k - 1)] * (k - 1))
                if not (any(x > 0.02 for x in w_list) and any(x < -0.02 for x in w_list)) or max(abs(x) for x in w_list) > 0.70:
                    w_list = [0.5] + [-0.5 / (k - 1)] * (k - 1)
                w_list[-1] = -math.fsum(w_list[:-1])
                base_weights = tuple(w_list)

        k = len(basket_idxs)
        if k < 3 or len(base_weights) != k:
            if pending_exit is not None:
                signals.append(pending_exit)
            continue
        legs = tuple(data.coins[idx] for idx in basket_idxs)
        pair_id = "-".join(legs)
        ts_ms = data.timestamps_ms[t]

        if _is_zero_dispersion(data, t, basket_idxs):
            pos_dir = 0
            held = 0
            signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, legs, (0.0,) * k, 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
            if pending_exit is not None:
                signals.append(pending_exit)
            continue

        w_z = max(0, t - 59)
        sp = [
            math.fsum(base_weights[m] * data.log_closes[u][basket_idxs[m]] for m in range(k))
            for u in range(w_z, t + 1)
        ]
        mu_s, sd_s = _sample_mean_std(sp)
        if sd_s <= 1e-10:
            pos_dir = 0
            held = 0
            signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, legs, (0.0,) * k, 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
            if pending_exit is not None:
                signals.append(pending_exit)
            continue

        z_t = (sp[-1] - mu_s) / sd_s
        sp_bps_unit = sd_s * 10_000.0
        fee_rt = _round_trip_fee_bps(fee_schedule, k, is_maker=True)
        spread_cost = _causal_pair_spread_cost_bps(data, t, basket_idxs)
        entry_z = max(1.6, 0.35 + (fee_rt + spread_cost) / max(_EPS, sp_bps_unit))
        exit_z = 0.35

        if pos_dir == 0:
            if abs(z_t) >= entry_z and abs(z_t) < 4.5:
                pos_dir = -1 if z_t > 0.0 else 1
                held = 1
        else:
            held += 1
            if abs(z_t) <= exit_z or abs(z_t) >= 4.5 or held > 48:
                pos_dir = 0
                held = 0

        gross_edge = max(0.0, (abs(z_t) - exit_z) * sp_bps_unit) if pos_dir != 0 else 0.0
        net_edge = gross_edge - (fee_rt + spread_cost) if pos_dir != 0 else 0.0
        if pos_dir != 0 and net_edge <= 0.0:
            pos_dir = 0
            held = 0
            net_edge = 0.0

        w_out = tuple(float(pos_dir) * w for w in base_weights) if pos_dir != 0 else (0.0,) * k
        conf = max(0.0, min(1.0, abs(z_t) / 3.5)) if pos_dir != 0 else 0.0
        signals.append(
            SleeveSignal(
                ts_ms=ts_ms,
                sleeve_id=canonical_id,
                pair_id=pair_id,
                legs=legs,
                target_weights=w_out,
                zscore=float(z_t),
                expected_edge_bps=float(max(0.0, net_edge)),
                expected_hold_hours=16.0 * data.bar_hours if pos_dir != 0 else 0.0,
                confidence=conf,
                regime_label="MULTI_LEG_BASKET",
            )
        )
        if pending_exit is not None:
            signals.append(pending_exit)
    return signals


def _run_mom_rev_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    fee_schedule: Optional[FeeSchedule],
    warmup_bars: int,
    max_coins: int,
) -> list[SleeveSignal]:
    """Sleeve 10: Market-neutral cross-sectional short-term reversal + medium-term vol-adj momentum."""
    T = len(data.timestamps_ms)
    if T <= warmup_bars or len(data.coins) < 2 or max_coins < 2:
        return []
    fee_rt = _round_trip_fee_bps(fee_schedule, 2, is_maker=True)
    signals: list[SleeveSignal] = []
    active_pair: Optional[tuple[str, str]] = None

    for t in range(warmup_bars, T):
        idxs = _causal_top_coin_indices(data, t, max_coins)
        ts_ms = data.timestamps_ms[t]
        if len(idxs) < 2:
            if active_pair is not None:
                signals.append(
                    SleeveSignal(ts_ms, canonical_id, f"{active_pair[0]}-{active_pair[1]}", active_pair, (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT")
                )
                active_pair = None
            continue
        if _is_zero_dispersion(data, t, idxs):
            c0, c1 = data.coins[idxs[0]], data.coins[idxs[1]]
            if active_pair is not None and active_pair != (c0, c1):
                signals.append(
                    SleeveSignal(ts_ms, canonical_id, f"{active_pair[0]}-{active_pair[1]}", active_pair, (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT")
                )
            active_pair = None
            signals.append(SleeveSignal(ts_ms, canonical_id, f"{c0}-{c1}", (c0, c1), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
            continue

        scores: list[tuple[float, int]] = []
        for j in idxs:
            r_short = data.log_closes[t][j] - data.log_closes[max(0, t - 3)][j]
            r_med = data.log_closes[max(0, t - 3)][j] - data.log_closes[max(0, t - 24)][j]
            _, vol = _sample_mean_std([data.returns[u][j] for u in range(max(1, t - 23), t + 1)])
            if vol <= 1e-10:
                continue
            # Short-term reversal (-r_short) + medium-term momentum (+0.4 * r_med)
            sc = (-r_short + 0.4 * r_med) / vol
            scores.append((sc, j))

        if len(scores) < 2:
            c0, c1 = data.coins[idxs[0]], data.coins[idxs[1]]
            if active_pair is not None and active_pair != (c0, c1):
                signals.append(
                    SleeveSignal(ts_ms, canonical_id, f"{active_pair[0]}-{active_pair[1]}", active_pair, (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT")
                )
            active_pair = None
            signals.append(SleeveSignal(ts_ms, canonical_id, f"{c0}-{c1}", (c0, c1), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "LOW_VOL"))
            continue

        scores.sort(key=lambda x: (-x[0], data.coins[x[1]]))
        long_j = scores[0][1]
        short_j = scores[-1][1]
        z_diff = scores[0][0] - scores[-1][0]
        c_l, c_s = data.coins[long_j], data.coins[short_j]
        pending_exit: Optional[SleeveSignal] = None
        if active_pair is not None and active_pair != (c_l, c_s):
            pending_exit = SleeveSignal(
                ts_ms, canonical_id, f"{active_pair[0]}-{active_pair[1]}", active_pair, (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT"
            )
            active_pair = None
        spread_cost = _causal_pair_spread_cost_bps(data, t, (long_j, short_j))
        gross_edge = abs(z_diff) * 15.0
        net_edge = gross_edge - (fee_rt + spread_cost)
        if abs(z_diff) >= 1.25 and net_edge > 0.0:
            w = (0.5, -0.5)
            conf = max(0.0, min(1.0, abs(z_diff) / 4.0))
            active_pair = (c_l, c_s)
        else:
            w = (0.0, 0.0)
            net_edge = 0.0
            conf = 0.0
            active_pair = None

        signals.append(
            SleeveSignal(
                ts_ms=ts_ms,
                sleeve_id=canonical_id,
                pair_id=f"{c_l}-{c_s}",
                legs=(c_l, c_s),
                target_weights=w,
                zscore=float(z_diff),
                expected_edge_bps=float(max(0.0, net_edge)),
                expected_hold_hours=6.0 * data.bar_hours if conf > 0.0 else 0.0,
                confidence=conf,
                regime_label="XS_MOM_REV",
            )
        )
        if pending_exit is not None:
            signals.append(pending_exit)
    return signals


def _run_directional_overlay_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    fee_schedule: Optional[FeeSchedule],
    warmup_bars: int,
    max_coins: int,
) -> list[SleeveSignal]:
    """Sleeve 13: Explicitly isolated directional trend overlay (non-dollar-neutral)."""
    T = len(data.timestamps_ms)
    if T <= warmup_bars or len(data.coins) < 1:
        return []
    fee_rt = _round_trip_fee_bps(fee_schedule, 1, is_maker=True)
    signals: list[SleeveSignal] = []
    active_coin: Optional[str] = None

    for t in range(warmup_bars, T):
        idxs = _causal_top_coin_indices(data, t, max_coins)
        ts_ms = data.timestamps_ms[t]
        if not idxs:
            if active_coin is not None:
                signals.append(
                    SleeveSignal(ts_ms, canonical_id, active_coin, (active_coin,), (0.0,), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT")
                )
                active_coin = None
            continue
        j = idxs[0]
        coin = data.coins[j]
        if _is_zero_dispersion(data, t, (j,)):
            if active_coin is not None and active_coin != coin:
                signals.append(
                    SleeveSignal(ts_ms, canonical_id, active_coin, (active_coin,), (0.0,), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT")
                )
            active_coin = None
            signals.append(SleeveSignal(ts_ms, canonical_id, coin, (coin,), (0.0,), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
            continue

        rets = [data.returns[u][j] for u in range(max(1, t - 23), t + 1)]
        mu_r, sd_r = _sample_mean_std(rets)
        if sd_r <= 1e-10:
            if active_coin is not None and active_coin != coin:
                signals.append(
                    SleeveSignal(ts_ms, canonical_id, active_coin, (active_coin,), (0.0,), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT")
                )
            active_coin = None
            signals.append(SleeveSignal(ts_ms, canonical_id, coin, (coin,), (0.0,), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
            continue

        if active_coin is not None and active_coin != coin:
            signals.append(
                SleeveSignal(ts_ms, canonical_id, active_coin, (active_coin,), (0.0,), 0.0, 0.0, 0.0, 0.0, "PAIR_ROTATED_EXIT")
            )
            active_coin = None

        z_trend = (mu_r * math.sqrt(len(rets))) / sd_r
        spread_cost = data.spread_bps[t][j]
        gross_edge = abs(z_trend) * sd_r * 10_000.0 * 2.0
        net_edge = gross_edge - (fee_rt + spread_cost)
        if abs(z_trend) >= 1.5 and net_edge > 0.0:
            w = (1.0 if z_trend > 0.0 else -1.0,)
            conf = max(0.0, min(1.0, abs(z_trend) / 3.5))
            active_coin = coin
        else:
            w = (0.0,)
            net_edge = 0.0
            conf = 0.0
            active_coin = None

        signals.append(
            SleeveSignal(
                ts_ms=ts_ms,
                sleeve_id=canonical_id,
                pair_id=coin,
                legs=(coin,),
                target_weights=w,
                zscore=float(z_trend),
                expected_edge_bps=float(max(0.0, net_edge)),
                expected_hold_hours=12.0 * data.bar_hours if conf > 0.0 else 0.0,
                confidence=conf,
                regime_label="DIRECTIONAL_OVERLAY",
            )
        )
    return signals


def _run_baseline_sleeve(
    data: _CausalAlignedData,
    *,
    canonical_id: str,
    fee_schedule: Optional[FeeSchedule],
    candidate: Optional[PairCandidate],
    warmup_bars: int,
    max_coins: int,
) -> list[SleeveSignal]:
    T = len(data.timestamps_ms)
    if T <= warmup_bars or len(data.coins) < 2:
        return []
    fee_rt = _round_trip_fee_bps(fee_schedule, 2, is_maker=True)

    # Pick deterministic primary pair causally
    if candidate is not None and len(candidate.legs) >= 2:
        idx_map = {c: i for i, c in enumerate(data.coins)}
        ia, ib = idx_map[candidate.legs[0]], idx_map[candidate.legs[1]]
    else:
        ia, ib = 0, 1
        if "ETH" in data.coins and "SOL" in data.coins:
            ia, ib = data.coins.index("ETH"), data.coins.index("SOL")
    c_a, c_b = data.coins[ia], data.coins[ib]
    pair_id = f"{c_a}-{c_b}"

    signals: list[SleeveSignal] = []
    pos_dir = 0
    for t in range(warmup_bars, T):
        ts_ms = data.timestamps_ms[t]
        if _is_zero_dispersion(data, t, (ia, ib)):
            pos_dir = 0
            signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), (0.0, 0.0), 0.0, 0.0, 0.0, 0.0, "ZERO_DISPERSION"))
            continue

        spread_cost = _causal_pair_spread_cost_bps(data, t, (ia, ib))
        w_start = max(0, t - 59)

        if canonical_id == "baseline_buy_hold_pair":
            signals.append(
                SleeveSignal(
                    ts_ms=ts_ms,
                    sleeve_id=canonical_id,
                    pair_id=pair_id,
                    legs=(c_a, c_b),
                    target_weights=(0.5, -0.5),
                    zscore=0.0,
                    expected_edge_bps=0.0,
                    expected_hold_hours=24.0 * data.bar_hours,
                    confidence=0.5,
                    regime_label="BASELINE_STATIC",
                )
            )
            continue

        if canonical_id == "baseline_gatev_ssd":
            p_a0 = data.closes[w_start][ia]
            p_b0 = data.closes[w_start][ib]
            norm_diff = [
                (data.closes[u][ia] / p_a0) - (data.closes[u][ib] / p_b0)
                for u in range(w_start, t + 1)
            ]
            mu, sd = _sample_mean_std(norm_diff)
            z_t = (norm_diff[-1] - mu) / sd if sd > 1e-10 else 0.0
            if pos_dir == 0 and abs(z_t) >= 2.0:
                pos_dir = -1 if z_t > 0.0 else 1
            elif pos_dir != 0 and abs(z_t) <= 0.25:
                pos_dir = 0
            gross_edge = max(0.0, abs(z_t) * sd * 10_000.0) if pos_dir != 0 else 0.0
            net_edge = max(0.0, gross_edge - (fee_rt + spread_cost)) if pos_dir != 0 else 0.0
            w = (0.5 * pos_dir, -0.5 * pos_dir) if pos_dir != 0 else (0.0, 0.0)
            conf = max(0.0, min(1.0, abs(z_t) / 4.0)) if pos_dir != 0 else 0.0
            signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), w, float(z_t), float(net_edge), 24.0 if pos_dir != 0 else 0.0, conf, "BASELINE_GATEV_SSD"))
            continue

        if canonical_id == "baseline_static_spread":
            sp = [data.log_closes[u][ia] - data.log_closes[u][ib] for u in range(w_start, t + 1)]
            mu, sd = _sample_mean_std(sp)
            z_t = (sp[-1] - mu) / sd if sd > 1e-10 else 0.0
            if pos_dir == 0 and abs(z_t) >= 1.75:
                pos_dir = -1 if z_t > 0.0 else 1
            elif pos_dir != 0 and abs(z_t) <= 0.25:
                pos_dir = 0
            gross_edge = max(0.0, abs(z_t) * sd * 10_000.0) if pos_dir != 0 else 0.0
            net_edge = max(0.0, gross_edge - (fee_rt + spread_cost)) if pos_dir != 0 else 0.0
            w = (0.5 * pos_dir, -0.5 * pos_dir) if pos_dir != 0 else (0.0, 0.0)
            conf = max(0.0, min(1.0, abs(z_t) / 4.0)) if pos_dir != 0 else 0.0
            signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), w, float(z_t), float(net_edge), 16.0 if pos_dir != 0 else 0.0, conf, "BASELINE_STATIC_SPREAD"))
            continue

        # baseline_naive_momentum
        r_a = data.log_closes[t][ia] - data.log_closes[max(0, t - 24)][ia]
        r_b = data.log_closes[t][ib] - data.log_closes[max(0, t - 24)][ib]
        diff = r_a - r_b
        sp_rets = [data.returns[u][ia] - data.returns[u][ib] for u in range(max(1, t - 23), t + 1)]
        _, sd_r = _sample_mean_std(sp_rets)
        z_t = diff / max(_EPS, sd_r * math.sqrt(24.0)) if sd_r > 1e-10 else 0.0
        direction = 1 if z_t >= 1.0 else (-1 if z_t <= -1.0 else 0)
        gross_edge = abs(diff) * 10_000.0 * 0.25 if direction != 0 else 0.0
        net_edge = max(0.0, gross_edge - (fee_rt + spread_cost)) if direction != 0 else 0.0
        w = (0.5 * direction, -0.5 * direction) if direction != 0 else (0.0, 0.0)
        conf = max(0.0, min(1.0, abs(z_t) / 3.0)) if direction != 0 else 0.0
        signals.append(SleeveSignal(ts_ms, canonical_id, pair_id, (c_a, c_b), w, float(z_t), float(net_edge), 12.0 if direction != 0 else 0.0, conf, "BASELINE_NAIVE_MOM"))

    return signals


# ---------------------------------------------------------------------------
# Public Signal Generation Entrypoints
# ---------------------------------------------------------------------------


def generate_sleeve_signals(
    sleeve_id: str,
    panel: Any,
    *,
    as_of_ts_ms: Optional[int] = None,
    specs: Optional[Any] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    candidate: Optional[PairCandidate] = None,
    stats_module: Optional[Any] = None,
    regimes_module: Optional[Any] = None,
    include_isolated: bool = False,
    max_coins: int = 8,
    max_pairs: int = 3,
    warmup_bars: int = _DEFAULT_WARMUP_BARS,
    refit_stride: int = _DEFAULT_REFIT_STRIDE,
    interval: str = "1h",
    lookback_bars: int = 500,
) -> list[SleeveSignal]:
    """Generate a strictly causal chronological trajectory of SleeveSignal objects."""
    canonical = resolve_sleeve_id(sleeve_id)
    stats_mod = stats_module or _default_stats
    regimes_mod = regimes_module or _default_regimes

    data = _prepare_causal_data(
        panel,
        as_of_ts_ms=as_of_ts_ms,
        specs=specs,
        candidate=candidate,
        include_isolated=include_isolated,
        interval=interval,
        lookback_bars=lookback_bars,
        min_legs=get_sleeve_spec(canonical).min_legs,
    )
    if data is None:
        return []

    if canonical == "sleeve_1_cointegration":
        return _run_cointegration_sleeve(
            data, canonical_id=canonical, stats_mod=stats_mod, fee_schedule=fee_schedule,
            candidate=candidate, warmup_bars=warmup_bars, refit_stride=refit_stride,
            max_coins=max_coins, max_pairs=max_pairs,
        )
    if canonical == "sleeve_2_kalman_pairs":
        return _run_kalman_sleeve(
            data, canonical_id=canonical, stats_mod=stats_mod, fee_schedule=fee_schedule,
            candidate=candidate, warmup_bars=warmup_bars, refit_stride=refit_stride,
            max_coins=max_coins, max_pairs=max_pairs,
        )
    if canonical == "sleeve_3_adaptive_zscore_mr":
        return _run_adaptive_zscore_sleeve(
            data, canonical_id=canonical, stats_mod=stats_mod, regimes_mod=regimes_mod,
            fee_schedule=fee_schedule, candidate=candidate, warmup_bars=warmup_bars,
            refit_stride=refit_stride, max_coins=max_coins, max_pairs=max_pairs,
        )
    if canonical == "sleeve_4_pca_factor_residual":
        return _run_pca_sleeve(
            data, canonical_id=canonical, stats_mod=stats_mod, fee_schedule=fee_schedule,
            candidate=candidate, warmup_bars=warmup_bars, refit_stride=refit_stride,
            max_coins=max_coins,
        )
    if canonical == "sleeve_5_ml_pair_selection":
        return _run_ml_pair_sleeve(
            data, canonical_id=canonical, stats_mod=stats_mod, fee_schedule=fee_schedule,
            candidate=candidate, warmup_bars=warmup_bars, refit_stride=refit_stride,
            max_coins=max_coins, max_pairs=max_pairs,
        )
    if canonical == "sleeve_6_regime_dependent_pairs":
        return _run_regime_dependent_sleeve(
            data, canonical_id=canonical, regimes_mod=regimes_mod, fee_schedule=fee_schedule,
            candidate=candidate, warmup_bars=warmup_bars, refit_stride=refit_stride,
            max_coins=max_coins, max_pairs=max_pairs,
        )
    if canonical == "sleeve_7_lead_lag_rv":
        return _run_lead_lag_sleeve(
            data, canonical_id=canonical, fee_schedule=fee_schedule,
            candidate=candidate, warmup_bars=warmup_bars, refit_stride=refit_stride,
            max_coins=max_coins, max_pairs=max_pairs,
        )
    if canonical == "sleeve_8_funding_aware":
        return _run_funding_aware_sleeve(
            data, canonical_id=canonical, stats_mod=stats_mod, fee_schedule=fee_schedule,
            candidate=candidate, warmup_bars=warmup_bars, refit_stride=refit_stride,
            max_coins=max_coins, max_pairs=max_pairs, mode="combined",
        )
    if canonical == "sleeve_9_multi_asset_basket":
        return _run_multi_asset_basket_sleeve(
            data, canonical_id=canonical, stats_mod=stats_mod, fee_schedule=fee_schedule,
            candidate=candidate, warmup_bars=warmup_bars, refit_stride=refit_stride,
            max_coins=max_coins,
        )
    if canonical == "sleeve_10_market_neutral_mom_rev":
        return _run_mom_rev_sleeve(
            data, canonical_id=canonical, fee_schedule=fee_schedule,
            warmup_bars=warmup_bars, max_coins=max_coins,
        )
    if canonical == "sleeve_11_funding_carry_arb":
        return _run_funding_aware_sleeve(
            data, canonical_id=canonical, stats_mod=stats_mod, fee_schedule=fee_schedule,
            candidate=candidate, warmup_bars=warmup_bars, refit_stride=refit_stride,
            max_coins=max_coins, max_pairs=max_pairs, mode="funding_only",
        )
    if canonical == "sleeve_12_basis_carry":
        return _run_funding_aware_sleeve(
            data, canonical_id=canonical, stats_mod=stats_mod, fee_schedule=fee_schedule,
            candidate=candidate, warmup_bars=warmup_bars, refit_stride=refit_stride,
            max_coins=max_coins, max_pairs=max_pairs, mode="basis_only",
        )
    if canonical == "sleeve_13_directional_overlay":
        return _run_directional_overlay_sleeve(
            data, canonical_id=canonical, fee_schedule=fee_schedule,
            warmup_bars=warmup_bars, max_coins=max_coins,
        )
    return _run_baseline_sleeve(
        data, canonical_id=canonical, fee_schedule=fee_schedule,
        candidate=candidate, warmup_bars=warmup_bars, max_coins=max_coins,
    )


def generate_all_sleeve_signals(
    panel: Any,
    *,
    as_of_ts_ms: Optional[int] = None,
    specs: Optional[Any] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    stats_module: Optional[Any] = None,
    regimes_module: Optional[Any] = None,
    sleeve_ids: Optional[Sequence[str]] = None,
    include_isolated: bool = False,
    max_coins: int = 8,
    max_pairs: int = 3,
    warmup_bars: int = _DEFAULT_WARMUP_BARS,
    refit_stride: int = _DEFAULT_REFIT_STRIDE,
) -> list[SleeveSignal]:
    """Generate deterministic causal signals across all requested (or all registered) sleeves."""
    ids = tuple(resolve_sleeve_id(s) for s in sleeve_ids) if sleeve_ids is not None else list_all_sleeve_ids()
    out: list[SleeveSignal] = []
    for sid in ids:
        out.extend(
            generate_sleeve_signals(
                sid,
                panel,
                as_of_ts_ms=as_of_ts_ms,
                specs=specs,
                fee_schedule=fee_schedule,
                stats_module=stats_module,
                regimes_module=regimes_module,
                include_isolated=include_isolated,
                max_coins=max_coins,
                max_pairs=max_pairs,
                warmup_bars=warmup_bars,
                refit_stride=refit_stride,
            )
        )
    return out


def generate_signals(
    panel: Any,
    as_of_ts_ms: Optional[int] = None,
    *,
    sleeve_ids: Optional[Sequence[str]] = None,
    specs: Optional[Any] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    stats_module: Optional[Any] = None,
    regimes_module: Optional[Any] = None,
    include_isolated: bool = False,
    max_coins: int = 8,
    max_pairs: int = 3,
    warmup_bars: int = _DEFAULT_WARMUP_BARS,
    refit_stride: int = _DEFAULT_REFIT_STRIDE,
) -> list[SleeveSignal]:
    """Alias for generate_all_sleeve_signals with positional as_of_ts_ms support."""
    return generate_all_sleeve_signals(
        panel,
        as_of_ts_ms=as_of_ts_ms,
        specs=specs,
        fee_schedule=fee_schedule,
        stats_module=stats_module,
        regimes_module=regimes_module,
        sleeve_ids=sleeve_ids,
        include_isolated=include_isolated,
        max_coins=max_coins,
        max_pairs=max_pairs,
        warmup_bars=warmup_bars,
        refit_stride=refit_stride,
    )


def evaluate_funding_aware_sleeve(
    panel: Any,
    *,
    as_of_ts_ms: Optional[int] = None,
    specs: Optional[Any] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    candidate: Optional[PairCandidate] = None,
) -> SleeveSignal:
    """Evaluate sleeve_8_funding_aware and return the latest causal SleeveSignal."""
    sigs = generate_sleeve_signals(
        "sleeve_8_funding_aware",
        panel,
        as_of_ts_ms=as_of_ts_ms,
        specs=specs,
        fee_schedule=fee_schedule,
        candidate=candidate,
    )
    if not sigs:
        raise ValueError("Insufficient causal history to evaluate funding-aware sleeve")
    return sigs[-1]


run_sleeves = generate_all_sleeve_signals
evaluate_sleeves = generate_all_sleeve_signals
run_sleeve_8 = evaluate_funding_aware_sleeve
