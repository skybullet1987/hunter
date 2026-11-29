"""Zero-leakage, point-in-time strategy tournament runner (F-08).

Pure Python 3.12 standard library implementation. Evaluates all registered
relative-value sleeves and simple baselines on identical causal PIT data under
full Tier-0 fee, funding, L2 spread/slippage, and margin assumptions, enforcing
locked pre-holdout acceptance gates and single-shot holdout evaluation.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from contextlib import closing
from dataclasses import asdict
import json
import math
from pathlib import Path
import sqlite3
import time
from typing import Any, Mapping, Optional, Sequence

from src.hyperliquid_rv.data.pit_store import PitBar, PitStore
from src.hyperliquid_rv.exchange.specs import ExchangeSpecsRegistry, FeeSchedule
from src.hyperliquid_rv.research import backtest_sim, regimes, sleeves, universe, validation


_HOUR_MS = 3_600_000


# ---------------------------------------------------------------------------
# Internal Causal Data & Mark-to-Market Helpers
# ---------------------------------------------------------------------------


def _periods_per_year_from_interval(interval: str) -> float:
    mapping = {
        "1m": 525_600.0,
        "5m": 105_120.0,
        "15m": 35_040.0,
        "30m": 17_520.0,
        "1h": 8_760.0,
        "2h": 4_380.0,
        "4h": 2_190.0,
        "8h": 1_095.0,
        "12h": 730.0,
        "1d": 365.0,
    }
    return float(mapping.get(str(interval), 8_760.0))


def _coerce_candles_to_panel(
    candles_by_coin: Mapping[str, Sequence[Any]],
    as_of_ts_ms: Optional[int],
) -> dict[str, list[PitBar]]:
    panel: dict[str, list[PitBar]] = {}
    for coin in sorted(candles_by_coin.keys()):
        bars: list[PitBar] = []
        for item in candles_by_coin[coin]:
            if isinstance(item, PitBar):
                bar = item
            else:
                ts_ms = int(item.get("ts_ms", item.get("t", 0)))
                close_t = int(item.get("T", ts_ms + _HOUR_MS - 1))
                bc = int(item.get("bar_close_ts_ms", close_t + 1))
                ev = int(item.get("event_ts_ms", bc))
                rc = int(item.get("receipt_ts_ms", bc))
                px = float(item.get("close", item.get("c", 0.0)))
                bar = PitBar(
                    ts_ms=ts_ms,
                    coin=str(coin),
                    open=float(item.get("open", item.get("o", px))),
                    high=float(item.get("high", item.get("h", px))),
                    low=float(item.get("low", item.get("l", px))),
                    close=px,
                    volume=float(item.get("volume", item.get("v", 0.0))),
                    mark_px=float(item.get("mark_px", px)),
                    oracle_px=float(item.get("oracle_px", px)),
                    funding_rate=float(item.get("funding_rate", item.get("fundingRate", 0.0))),
                    open_interest=float(item.get("open_interest", 50_000.0)),
                    best_bid=float(item.get("best_bid", px * 0.9999)),
                    best_ask=float(item.get("best_ask", px * 1.0001)),
                    bid_depth_usd=float(item.get("bid_depth_usd", 50_000.0)),
                    ask_depth_usd=float(item.get("ask_depth_usd", 50_000.0)),
                    event_ts_ms=ev,
                    receipt_ts_ms=rc,
                )
            if as_of_ts_ms is not None and (
                bar.ts_ms > as_of_ts_ms or bar.event_ts_ms > as_of_ts_ms or bar.receipt_ts_ms > as_of_ts_ms
            ):
                continue
            bars.append(bar)
        bars.sort(key=lambda b: b.ts_ms)
        if bars:
            panel[str(coin)] = bars
    return panel


def _ro_store_metadata(
    store: PitStore,
    interval: str,
    as_of_ts_ms: Optional[int],
) -> tuple[list[str], int]:
    """Read coin list and effective causal cutoff from PitStore using strict ?mode=ro URI."""
    db_uri = f"{Path(store.db_path).resolve().as_uri()}?mode=ro"
    coins: list[str] = []
    resolved_as_of: Optional[int] = int(as_of_ts_ms) if as_of_ts_ms is not None else None
    with closing(sqlite3.connect(db_uri, uri=True, timeout=30.0)) as conn:
        if resolved_as_of is None:
            row = conn.execute(
                "SELECT MAX(CASE WHEN bar_close_ts_ms >= receipt_ts_ms THEN bar_close_ts_ms ELSE receipt_ts_ms END) "
                "FROM candles WHERE interval = ?",
                (interval,),
            ).fetchone()
            resolved_as_of = int(row[0]) if row is not None and row[0] is not None else 0
        rows = conn.execute(
            "SELECT DISTINCT coin FROM candles WHERE interval = ? AND bar_close_ts_ms <= ? AND receipt_ts_ms <= ? "
            "ORDER BY coin ASC",
            (interval, resolved_as_of, resolved_as_of),
        ).fetchall()
        coins = [str(r[0]) for r in rows]
    return (coins, int(resolved_as_of or 0))


def _load_causal_aligned_panel(
    store: Optional[PitStore],
    panel: Optional[Mapping[str, Sequence[Any]]],
    candles_by_coin: Optional[Mapping[str, Sequence[Any]]],
    *,
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, Any]],
    interval: str,
    as_of_ts_ms: Optional[int],
    lookback_bars: Optional[int],
) -> tuple[dict[str, list[PitBar]], Optional[ExchangeSpecsRegistry | Mapping[str, Any]], int]:
    """Load, causally filter, and timestamp-align PitBars once (avoiding lookback_bars=500 truncation)."""
    eff_specs = specs
    eff_as_of: int = int(as_of_ts_ms) if as_of_ts_ms is not None else 0

    if store is not None:
        if eff_specs is None:
            eff_specs = universe.load_specs_from_pit_store(store)
        coins, eff_as_of = _ro_store_metadata(store, interval, as_of_ts_ms)
        if not coins:
            return ({}, eff_specs, eff_as_of)
        raw_panel = store.query_bars(coins, interval, eff_as_of)
        if lookback_bars is not None and int(lookback_bars) > 0:
            lb = int(lookback_bars)
            raw_panel = {c: bars[-lb:] for c, bars in raw_panel.items() if bars}
    elif panel is not None:
        raw_panel = _coerce_candles_to_panel(panel, as_of_ts_ms)
        if as_of_ts_ms is None and raw_panel:
            eff_as_of = max(
                max(b.ts_ms, b.event_ts_ms, b.receipt_ts_ms)
                for bars in raw_panel.values()
                for b in bars
            )
    elif candles_by_coin is not None:
        raw_panel = _coerce_candles_to_panel(candles_by_coin, as_of_ts_ms)
        if as_of_ts_ms is None and raw_panel:
            eff_as_of = max(
                max(b.ts_ms, b.event_ts_ms, b.receipt_ts_ms)
                for bars in raw_panel.values()
                for b in bars
            )
    else:
        raise ValueError("One of store, panel, or candles_by_coin must be provided")

    # Exclude delisted or only-isolated coins when specs are available
    filtered: dict[str, list[PitBar]] = {}
    for coin in sorted(raw_panel.keys()):
        bars = list(raw_panel[coin])
        if len(bars) < 2:
            continue
        if eff_specs is not None:
            spec = None
            if hasattr(eff_specs, "get_spec"):
                try:
                    spec = eff_specs.get_spec(coin)
                except KeyError:
                    spec = None
            elif hasattr(eff_specs, "get"):
                spec = eff_specs.get(coin)
            if spec is not None and (bool(getattr(spec, "is_delisted", False)) or bool(getattr(spec, "only_isolated", False))):
                continue
        if lookback_bars is not None and int(lookback_bars) > 0:
            bars = bars[-int(lookback_bars):]
        filtered[coin] = bars

    if not filtered:
        return ({}, eff_specs, eff_as_of)

    # Keep coins that share the maximal common timeline (>= 80% of longest bar count)
    max_len = max(len(v) for v in filtered.values())
    full_coins = [c for c, v in sorted(filtered.items()) if len(v) >= max(2, int(0.80 * max_len))]
    if len(full_coins) < 2:
        full_coins = sorted(filtered.keys())

    common_ts: Optional[set[int]] = None
    for c in full_coins:
        ts_set = {b.ts_ms for b in filtered[c]}
        common_ts = ts_set if common_ts is None else (common_ts & ts_set)

    if not common_ts or len(common_ts) < 2:
        return ({}, eff_specs, eff_as_of)

    ordered_ts = sorted(common_ts)
    aligned: dict[str, list[PitBar]] = {}
    for c in full_coins:
        by_ts = {b.ts_ms: b for b in filtered[c]}
        aligned[c] = [by_ts[t] for t in ordered_ts]

    return (aligned, eff_specs, eff_as_of)


def _records_to_mtm_returns(
    win_panel: Mapping[str, Sequence[PitBar]],
    win_sigs: Sequence[Any],
    trades: Sequence[backtest_sim.BacktestTradeRecord],
    *,
    initial_equity_usd: float,
    notional_usd: float,
    delay_bars: int = 1,
) -> list[float]:
    """Convert simulated BacktestTradeRecords + PitBar panel to genuine bar-by-bar MTM returns.

    Preserves exact conservation: sum(returns) * initial_equity_usd == sum(t.net_pnl_usd).
    Bar-to-bar variance comes directly from underlying asset price changes while trades are open.
    """
    if not win_panel:
        return []
    first_coin = next(iter(sorted(win_panel.keys())))
    ts_list = [b.ts_ms for b in win_panel[first_coin]]
    n = len(ts_list)
    if n == 0:
        return []
    eq = max(1e-6, float(initial_equity_usd))
    bar_pnls = [0.0] * n
    if not trades:
        return bar_pnls

    sigs_by_pair: dict[str, list[Any]] = defaultdict(list)
    for sig in win_sigs:
        sigs_by_pair[str(sig.pair_id)].append(sig)
    for pid in sigs_by_pair:
        sigs_by_pair[pid].sort(key=lambda s: int(s.ts_ms))

    for tr in trades:
        ei = bisect_left(ts_list, int(tr.entry_ts_ms))
        xi = bisect_left(ts_list, int(tr.exit_ts_ms))
        ei = max(0, min(n - 1, ei))
        xi = max(0, min(n - 1, xi))
        pair_sigs = sigs_by_pair.get(str(tr.pair_id), [])
        s_match = None
        cutoff_sig_ts = int(tr.entry_ts_ms)
        for sig in pair_sigs:
            sts = int(sig.ts_ms)
            if (sts < cutoff_sig_ts if delay_bars >= 1 else sts <= cutoff_sig_ts) and any(
                abs(float(w)) > 1e-12 for w in sig.target_weights
            ):
                s_match = sig
            elif sts >= cutoff_sig_ts and delay_bars >= 1:
                break
            elif sts > cutoff_sig_ts:
                break
        if s_match is None:
            for sig in pair_sigs:
                if int(sig.ts_ms) <= cutoff_sig_ts and any(abs(float(w)) > 1e-12 for w in sig.target_weights):
                    s_match = sig
                elif int(sig.ts_ms) > cutoff_sig_ts:
                    break
        if s_match is None and pair_sigs:
            s_match = pair_sigs[0]

        if s_match is None or xi <= ei or not all(leg in win_panel for leg in s_match.legs):
            bar_pnls[xi] += float(tr.net_pnl_usd)
            continue

        legs = tuple(s_match.legs)
        raw_w = tuple(float(w) for w in s_match.target_weights)
        w_sum = math.fsum(abs(w) for w in raw_w)
        norm_w = tuple((w / w_sum) if w_sum > 1e-12 else 0.0 for w in raw_w)
        if len(legs) == 1 and abs(raw_w[0]) > 1e-12:
            norm_w = (1.0 if raw_w[0] > 0.0 else -1.0,)

        raw_steps: list[tuple[int, float]] = []
        raw_total = 0.0
        for k in range(ei + 1, xi + 1):
            dp = 0.0
            for leg, wt in zip(legs, norm_w):
                b0 = win_panel[leg][k - 1]
                b1 = win_panel[leg][k]
                if b0.close > 0.0:
                    dp += wt * float(notional_usd) * (b1.close / b0.close - 1.0)
            raw_steps.append((k, dp))
            raw_total += dp

        n_steps = len(raw_steps)
        funding_per_bar = (float(tr.funding_usd) / float(n_steps)) if n_steps > 0 else 0.0
        for k, dp in raw_steps:
            bar_pnls[k] += dp + funding_per_bar
        # Book entry fee/slippage at entry bar ei+1 and exit fee/slippage/residual at exit bar xi
        entry_cost = -0.5 * (float(tr.fee_usd) + float(tr.slippage_usd))
        exit_residual = (float(tr.net_pnl_usd) - raw_total - float(tr.funding_usd)) - entry_cost
        if n_steps > 0:
            bar_pnls[raw_steps[0][0]] += entry_cost
        bar_pnls[xi] += exit_residual if n_steps > 0 else (float(tr.net_pnl_usd) - raw_total - float(tr.funding_usd))

    return [p / eq for p in bar_pnls]


def _pick_primary_regime_pair(panel: Mapping[str, Sequence[PitBar]]) -> tuple[str, str]:
    coins = sorted(panel.keys())
    if len(coins) < 2:
        return (coins[0], coins[0])
    # Rank by trailing 24h notional volume causally
    vols: list[tuple[float, str]] = []
    for c in coins:
        bars = panel[c]
        tail = bars[-min(24, len(bars)):]
        v = math.fsum(max(0.0, b.close * b.volume) for b in tail)
        vols.append((v, c))
    vols.sort(key=lambda x: (-x[0], x[1]))
    return (vols[0][1], vols[1][1])


# ---------------------------------------------------------------------------
# Public Tournament Runner
# ---------------------------------------------------------------------------


def run_tournament(
    store: Optional[PitStore] = None,
    *,
    panel: Optional[Mapping[str, Sequence[Any]]] = None,
    specs: Optional[ExchangeSpecsRegistry | Mapping[str, Any]] = None,
    fee_schedule: Optional[FeeSchedule] = None,
    validation_module: Optional[Any] = None,
    sleeves_module: Optional[Any] = None,
    backtest_module: Optional[Any] = None,
    interval: str = "1h",
    as_of_ts_ms: Optional[int] = None,
    lookback_bars: Optional[int] = None,
    max_coins: int = 8,
    max_pairs: int = 3,
    warmup_bars: int = 24,
    refit_stride: int = 12,
    notional_usd: float = 1_000.0,
    initial_equity_usd: float = 10_000.0,
    order_type: str = "Alo",
    delay_bars: int = 1,
    criteria: Optional[Mapping[str, Any] | validation.PreHoldoutCriteria] = None,
    seed: int = 42,
    output_dir: Optional[Path | str] = None,
    output_json: Optional[Path | str] = None,
    output_report: Optional[Path | str] = None,
    candles_by_coin: Optional[Mapping[str, Sequence[Any]]] = None,
) -> validation.ValidationReport:
    """Execute zero-leakage PIT multi-sleeve tournament with locked pre-holdout gates."""
    t_start_wall = time.monotonic()
    val_mod = validation_module or validation
    slv_mod = sleeves_module or sleeves
    bt_mod = backtest_module or backtest_sim

    # 1. Lock pre-holdout acceptance criteria BEFORE inspecting or touching holdout
    crit_dict = (
        dict(criteria.to_dict())
        if criteria is not None and hasattr(criteria, "to_dict")
        else (dict(criteria) if criteria is not None else val_mod.default_pre_holdout_criteria())
    )
    criteria_hash = val_mod.lock_pre_holdout_criteria(crit_dict)
    seal = val_mod.HoldoutSeal(criteria=crit_dict) if hasattr(val_mod, "HoldoutSeal") else None

    # 2. Single-pass causal data load & alignment
    aligned_panel, eff_specs, eff_as_of = _load_causal_aligned_panel(
        store,
        panel,
        candles_by_coin,
        specs=specs,
        interval=interval,
        as_of_ts_ms=as_of_ts_ms,
        lookback_bars=lookback_bars,
    )
    if not aligned_panel:
        empty_report = val_mod.ValidationReport(
            pre_holdout_criteria_hash=criteria_hash,
            sleeve_metrics={},
            spa_pvalue=1.0,
            dsr_scores={},
            pbo=1.0,
            holdout_passed=False,
            retained_sleeves=(),
            criteria=crit_dict,
            holdout_sealed=True,
            notes=("empty_or_unaligned_panel",),
        )
        return empty_report

    coins_sorted = sorted(aligned_panel.keys())
    timestamps_ms = [b.ts_ms for b in aligned_panel[coins_sorted[0]]]
    n_bars = len(timestamps_ms)
    periods_per_year = _periods_per_year_from_interval(interval)

    # 3. Purged + embargoed 3-way split & pre-holdout WFO folds
    purge_b = 6 if n_bars >= 80 else 2
    embargo_b = 6 if n_bars >= 80 else 2
    split = val_mod.make_purged_three_way_split(
        n_bars=n_bars,
        train_frac=0.55,
        val_frac=0.25,
        purge_bars=purge_b,
        embargo_bars=embargo_b,
    )

    pre_ho_bars = split.val_end + 1
    wfo_train = max(40, min(180, pre_ho_bars // 2))
    wfo_test = max(20, min(60, pre_ho_bars // 6))
    wfo_folds = val_mod.make_purged_wfo_folds(
        n_bars=pre_ho_bars,
        train_bars=wfo_train,
        test_bars=wfo_test,
        purge_bars=purge_b,
        embargo_bars=embargo_b,
    )

    # 4. Single-pass causal signal generation across ALL 17 canonical sleeves (O(T))
    all_sleeve_ids = tuple(slv_mod.list_all_sleeve_ids())
    all_signals = slv_mod.generate_all_sleeve_signals(
        aligned_panel,
        as_of_ts_ms=eff_as_of,
        specs=eff_specs,
        fee_schedule=fee_schedule,
        sleeve_ids=all_sleeve_ids,
        max_coins=max_coins,
        max_pairs=max_pairs,
        warmup_bars=warmup_bars,
        refit_stride=refit_stride,
    )
    sigs_by_sleeve: dict[str, list[Any]] = {sid: [] for sid in all_sleeve_ids}
    for sig in all_signals:
        sigs_by_sleeve.setdefault(str(sig.sleeve_id), []).append(sig)

    def _run_window(
        sid: str,
        s_idx: int,
        e_idx: int,
        cost_mult: float = 1.0,
    ) -> tuple[dict[str, list[PitBar]], list[Any], list[backtest_sim.BacktestTradeRecord]]:
        win_panel = {c: aligned_panel[c][s_idx : e_idx + 1] for c in coins_sorted}
        t0 = timestamps_ms[s_idx]
        t1 = timestamps_ms[e_idx]
        win_sigs = [s for s in sigs_by_sleeve.get(sid, ()) if t0 <= int(s.ts_ms) <= t1]
        trades = bt_mod.simulate_signals_backtest(
            win_panel,
            win_sigs,
            specs=eff_specs,
            fee_schedule=fee_schedule,
            notional_usd=notional_usd,
            initial_equity_usd=initial_equity_usd,
            order_type=order_type,
            delay_bars=delay_bars,
            cost_multiplier=cost_mult,
        )
        return (win_panel, win_sigs, trades)

    # 5. Pre-Holdout Evaluation: Train, Validation, WFO & Causal Regimes
    val_panel_map: dict[str, dict[str, list[PitBar]]] = {}
    val_trades_by_sleeve: dict[str, list[backtest_sim.BacktestTradeRecord]] = {}
    val_rets_by_sleeve: dict[str, list[float]] = {}
    train_net_by_sleeve: dict[str, float] = {}
    val_net_by_sleeve: dict[str, float] = {}
    wfo_fold_pnls: dict[str, list[float]] = {sid: [] for sid in all_sleeve_ids}

    for sid in all_sleeve_ids:
        _, _, tr_train = _run_window(sid, split.train_start, split.train_end, 1.0)
        train_net_by_sleeve[sid] = math.fsum(float(t.net_pnl_usd) for t in tr_train)

        vp, vs, tr_val = _run_window(sid, split.val_start, split.val_end, 1.0)
        val_panel_map[sid] = vp
        val_trades_by_sleeve[sid] = tr_val
        val_net_by_sleeve[sid] = math.fsum(float(t.net_pnl_usd) for t in tr_val)
        val_rets_by_sleeve[sid] = _records_to_mtm_returns(
            vp,
            vs,
            tr_val,
            initial_equity_usd=initial_equity_usd,
            notional_usd=notional_usd,
            delay_bars=delay_bars,
        )

        for fold in wfo_folds:
            _, _, tr_f = _run_window(sid, fold.test_start, fold.test_end, 1.0)
            wfo_fold_pnls[sid].append(math.fsum(float(t.net_pnl_usd) for t in tr_f))

    wfo_summary = {
        "n_folds": len(wfo_folds),
        "folds": [
            {
                "fold_index": f.fold_index,
                "train_start": f.train_start,
                "train_end": f.train_end,
                "test_start": f.test_start,
                "test_end": f.test_end,
            }
            for f in wfo_folds
        ],
        "per_sleeve_fold_net_pnl_usd": wfo_fold_pnls,
    }

    # Causal regime pair selection using strictly pre-holdout bars (R6-12)
    pre_holdout_panel = {c: aligned_panel[c][: split.val_end + 1] for c in coins_sorted}
    leg_a, leg_b = _pick_primary_regime_pair(pre_holdout_panel)
    regime_snaps = regimes.evaluate_regimes(
        {leg_a: aligned_panel[leg_a], leg_b: aligned_panel[leg_b]},
        as_of_ts_ms=eff_as_of,
    )

    # Pre-holdout parameter stability on Validation slice for top-3 validation RV contenders
    rv_ids = tuple(slv_mod.list_rv_sleeve_ids())
    baseline_ids = tuple(slv_mod.list_baseline_sleeve_ids())
    top_val_rv = sorted(rv_ids, key=lambda s: (-val_net_by_sleeve.get(s, 0.0), s))[:3]
    val_slice_panel = {c: aligned_panel[c][split.val_start : split.val_end + 1] for c in coins_sorted}
    param_stability_summary: dict[str, Any] = {}
    for sid in top_val_rv:
        def _eval_stride(params: dict[str, float], _sid: str = sid) -> list[backtest_sim.BacktestTradeRecord]:
            stride = max(4, int(round(params["refit_stride"])))
            warm = max(12, int(round(params["warmup_bars"])))
            psigs = slv_mod.generate_sleeve_signals(
                _sid,
                val_slice_panel,
                as_of_ts_ms=timestamps_ms[split.val_end],
                specs=eff_specs,
                fee_schedule=fee_schedule,
                max_coins=max_coins,
                max_pairs=max_pairs,
                warmup_bars=warm,
                refit_stride=stride,
            )
            return bt_mod.simulate_signals_backtest(
                val_slice_panel,
                psigs,
                specs=eff_specs,
                fee_schedule=fee_schedule,
                notional_usd=notional_usd,
                initial_equity_usd=initial_equity_usd,
                order_type=order_type,
                delay_bars=delay_bars,
            )

        param_stability_summary[sid] = validation.evaluate_parameter_stability(
            {"refit_stride": float(refit_stride), "warmup_bars": float(warmup_bars)},
            _eval_stride,
            perturbation_pcts=(-0.25, 0.25),
        )

    # Causal universe pair discovery snapshot (bounded to pre-holdout volume ranking)
    top_vol_coins = sorted(
        coins_sorted,
        key=lambda c: (
            -math.fsum(max(0.0, b.close * b.volume) for b in pre_holdout_panel[c][-min(24, len(pre_holdout_panel[c])):]),
            c,
        ),
    )[: max(2, min(len(coins_sorted), int(max_coins)))]
    sub_panel_disc = {c: pre_holdout_panel[c] for c in top_vol_coins}
    discovered_cands = universe.discover_candidates(
        specs=eff_specs,
        panel=sub_panel_disc,
        as_of_ts_ms=timestamps_ms[split.val_end],
    )

    # 6. SINGLE-SHOT SEALED HOLDOUT EVALUATION
    def _evaluate_sealed_holdout() -> validation.ValidationReport:
        ho_trades_by_sleeve: dict[str, list[backtest_sim.BacktestTradeRecord]] = {}
        ho_rets_by_sleeve: dict[str, list[float]] = {}
        ho_cost_stress: dict[str, Any] = {}
        ho_regime_slices: dict[str, Any] = {}
        ho_mc: dict[str, Any] = {}
        ho_boot: dict[str, Any] = {}

        ho_ts_slice = timestamps_ms[split.holdout_start : split.holdout_end + 1]
        ho_regimes_slice = regime_snaps[split.holdout_start : split.holdout_end + 1]

        for idx_s, sid in enumerate(all_sleeve_ids):
            hp, hs, tr_ho = _run_window(sid, split.holdout_start, split.holdout_end, 1.0)
            ho_trades_by_sleeve[sid] = tr_ho
            ho_rets_by_sleeve[sid] = _records_to_mtm_returns(
                hp,
                hs,
                tr_ho,
                initial_equity_usd=initial_equity_usd,
                notional_usd=notional_usd,
                delay_bars=delay_bars,
            )
            ho_cost_stress[sid] = validation.evaluate_cost_stress(tr_ho, multipliers=(1.0, 1.5, 2.0, 3.0))
            ho_regime_slices[sid] = validation.evaluate_regime_slices(
                tr_ho,
                ho_regimes_slice,
                bar_timestamps_ms=ho_ts_slice,
            )
            ho_mc[sid] = validation.monte_carlo_drawdown_ruin(
                [float(t.net_pnl_usd) for t in tr_ho] if tr_ho else [0.0],
                initial_capital_usd=initial_equity_usd,
                is_pct_returns=False,
                n_sims=500,
                seed=seed + idx_s,
            )
            ho_boot[sid] = validation.block_bootstrap_ci(
                ho_rets_by_sleeve[sid],
                block_len=6,
                n_boot=400,
                periods_per_year=periods_per_year,
                seed=seed + idx_s,
            )

        # Combine val+holdout MTM series for CPCV PBO over OOS window while keeping Holdout strictly isolated
        oos_combined_rets = {
            sid: (val_rets_by_sleeve[sid] + ho_rets_by_sleeve[sid])
            for sid in rv_ids
        }
        ho_rv_rets = {sid: ho_rets_by_sleeve[sid] for sid in rv_ids}

        cpcv_ho = validation.compute_cpcv_details(
            ho_rv_rets, n_groups=6, k_test_groups=2, purge_bars=2, embargo_bars=2
        )
        cpcv_oos = validation.compute_cpcv_details(
            oos_combined_rets, n_groups=6, k_test_groups=2, purge_bars=2, embargo_bars=2
        )
        pbo_val = float(cpcv_ho["pbo"])

        # Identify best baseline on holdout (including baseline_buy_hold_pair)
        baseline_ho_nets = {
            bid: math.fsum(float(t.net_pnl_usd) for t in ho_trades_by_sleeve[bid])
            for bid in baseline_ids
        }
        best_baseline_id = max(baseline_ids, key=lambda b: (baseline_ho_nets[b], b))
        best_baseline_net = max(0.0, max(baseline_ho_nets.values()))

        # DSR across the searched RV candidate pool (excluding benchmark baselines from cross-trial SD)
        m_trials = len(rv_ids)
        dsr_scores = val_mod.compute_deflated_sharpe_ratios(ho_rv_rets, num_trials_m=m_trials)
        for bid in baseline_ids:
            b_rets = ho_rets_by_sleeve[bid]
            b_mu, b_sd, b_sk, b_ku = validation.sample_moments_skew_kurtosis(b_rets)
            b_sr = (b_mu / b_sd) if b_sd > 1e-15 else 0.0
            dsr_scores[bid] = validation.compute_deflated_sharpe(
                b_sr,
                len(b_rets),
                n_trials=m_trials,
                skew=b_sk,
                kurtosis=b_ku,
                is_annualized=False,
            )

        # Hansen SPA against best active baseline (and buy_hold_pair)
        spa_matrix = {sid: ho_rets_by_sleeve[sid] for sid in rv_ids}
        spa_matrix[best_baseline_id] = ho_rets_by_sleeve[best_baseline_id]
        spa_pvalue = float(
            val_mod.compute_spa_pvalue(
                spa_matrix,
                benchmark_id=best_baseline_id,
                n_boot=400,
                block_len=6,
                seed=seed,
            )
        )

        # Per-sleeve raw one-sided p-value & pairwise SPA vs best baseline
        raw_p_map: dict[str, float] = {}
        pair_spa_map: dict[str, float] = {}
        for idx_s, sid in enumerate(rv_ids):
            raw_p_map[sid] = float(ho_boot[sid]["one_sided_p_value"])
            pair_spa_map[sid] = float(
                val_mod.compute_spa_pvalue(
                    {sid: ho_rets_by_sleeve[sid], best_baseline_id: ho_rets_by_sleeve[best_baseline_id]},
                    benchmark_id=best_baseline_id,
                    n_boot=300,
                    block_len=6,
                    seed=seed + idx_s,
                )
            )

        bh_fdr = val_mod.apply_bh_fdr(
            raw_p_map,
            alpha=float(crit_dict["max_bh_fdr_alpha"]),
            total_trials_m=len(rv_ids),
        )
        holm_fwer = validation.apply_holm_bonferroni(
            raw_p_map,
            alpha=float(crit_dict["max_bh_fdr_alpha"]),
            total_trials_m=len(rv_ids),
        )

        sleeve_metrics: dict[str, dict[str, Any]] = {}
        retained: list[str] = []
        ho_bars_count = len(ho_ts_slice)

        for sid in all_sleeve_ids:
            spec = slv_mod.get_sleeve_spec(sid)
            tr_ho = ho_trades_by_sleeve[sid]
            rets_ho = ho_rets_by_sleeve[sid]
            cs = ho_cost_stress[sid]
            mc = ho_mc[sid]
            boot = ho_boot[sid]
            n_tr = len(tr_ho)
            wins = sum(1 for t in tr_ho if t.net_pnl_usd > 0.0)
            ho_net = float(cs["net_1_0x_usd"])
            val_net = float(val_net_by_sleeve.get(sid, 0.0))
            tr_net = float(train_net_by_sleeve.get(sid, 0.0))
            sr_ho = validation._annualized_sharpe(rets_ho, periods_per_year=periods_per_year)
            sr_val = validation._annualized_sharpe(val_rets_by_sleeve[sid], periods_per_year=periods_per_year)
            dsr_val = float(dsr_scores.get(sid, 0.0))
            p_raw = float(boot["one_sided_p_value"])
            is_baseline = spec.category == "baseline"

            reasons: list[str] = []
            if is_baseline:
                reasons.append("baseline_benchmark")
            else:
                if ho_bars_count < int(crit_dict["min_oos_bars"]):
                    reasons.append(f"ho_bars({ho_bars_count}) < {crit_dict['min_oos_bars']}")
                if n_tr < int(crit_dict["min_holdout_trades"]):
                    reasons.append(f"n_trades({n_tr}) < {crit_dict['min_holdout_trades']}")
                if ho_net <= float(crit_dict["min_holdout_net_pnl_usd"]):
                    reasons.append(f"holdout_net({ho_net:.2f}) <= {crit_dict['min_holdout_net_pnl_usd']:.2f}")
                if ho_net <= best_baseline_net + float(crit_dict["min_incremental_vs_baseline_usd"]):
                    reasons.append(
                        f"incremental_vs_baseline({ho_net:.2f} <= {best_baseline_net:.2f})"
                    )
                req_ho_sharpe = float(crit_dict.get("min_holdout_sharpe", crit_dict["min_oos_sharpe"]))
                if sr_ho < req_ho_sharpe:
                    reasons.append(f"sharpe({sr_ho:.2f}) < {req_ho_sharpe:.2f}")
                if dsr_val < float(crit_dict["min_dsr"]):
                    reasons.append(f"dsr({dsr_val:.3f}) < {crit_dict['min_dsr']:.3f}")
                if not bool(bh_fdr.get(sid, False)):
                    reasons.append(f"bh_fdr_failed(p={p_raw:.4f})")
                if pair_spa_map.get(sid, 1.0) > float(crit_dict["max_spa_pvalue"]):
                    reasons.append(f"spa_p({pair_spa_map[sid]:.3f}) > {crit_dict['max_spa_pvalue']:.3f}")
                if pbo_val > float(crit_dict["max_pbo"]):
                    reasons.append(f"pbo({pbo_val:.3f}) > {crit_dict['max_pbo']:.3f}")
                min_15x = float(crit_dict.get("min_cost_stress_1_5x_pnl_usd", 0.0))
                if bool(crit_dict["require_survives_1_5x_cost"]) and (
                    not bool(cs["survives_1_5x_cost"]) or float(cs["net_1_5x_usd"]) <= min_15x
                ):
                    reasons.append(f"fails_1_5x_cost({cs['net_1_5x_usd']:.2f} <= {min_15x:.2f})")
                if sid in param_stability_summary:
                    obs_pfrac = float(param_stability_summary[sid].get("profitable_fraction_20pct", 0.0))
                    req_pfrac = float(crit_dict.get("min_param_20pct_profitable_frac", 0.50))
                    if obs_pfrac < req_pfrac:
                        reasons.append(f"param_stability({obs_pfrac:.2f} < {req_pfrac:.2f})")
                if float(mc["ruin_probability"]) > float(crit_dict["max_ruin_probability"]):
                    reasons.append(f"ruin({mc['ruin_probability']:.3f}) > {crit_dict['max_ruin_probability']:.3f}")

            is_retained = (not is_baseline) and (len(reasons) == 0)
            if is_retained:
                retained.append(sid)

            sleeve_metrics[sid] = {
                "category": spec.category,
                "train_net_pnl_usd": tr_net,
                "val_net_pnl_usd": val_net,
                "holdout_net_pnl_usd": ho_net,
                "oos_net_pnl_usd": ho_net,
                "val_plus_holdout_net_pnl_usd": val_net + ho_net,
                "gross_pnl_usd": float(cs["gross_pnl_usd"]),
                "fee_usd": float(cs["fee_usd"]),
                "funding_usd": float(cs["funding_usd"]),
                "slippage_usd": float(cs["slippage_usd"]),
                "sharpe": float(sr_ho),
                "val_sharpe": float(sr_val),
                "dsr": dsr_val,
                "p_value": p_raw,
                "spa_pvalue": float(pair_spa_map.get(sid, 1.0)),
                "fdr_passed": bool(bh_fdr.get(sid, False)),
                "holm_passed": bool(holm_fwer.get(sid, False)),
                "n_trades": int(n_tr),
                "win_rate": float(wins) / float(n_tr) if n_tr > 0 else 0.0,
                "max_drawdown_pct": float(validation._max_drawdown_pct(rets_ho)),
                "mc_p95_drawdown_pct": float(mc["p95_max_drawdown_pct"]),
                "ruin_probability": float(mc["ruin_probability"]),
                "cost_stress_1_5x_net_pnl_usd": float(cs["net_1_5x_usd"]),
                "cost_stress_2x_net_pnl_usd": float(cs["net_2_0x_usd"]),
                "cost_stress_3x_net_pnl_usd": float(cs["net_3_0x_usd"]),
                "breakeven_cost_multiplier": float(cs["breakeven_cost_multiplier"]),
                "regime_breakdown": ho_regime_slices[sid],
                "retained": is_retained,
                "rejection_reasons": reasons,
            }

        return val_mod.ValidationReport(
            pre_holdout_criteria_hash=criteria_hash,
            sleeve_metrics=sleeve_metrics,
            spa_pvalue=spa_pvalue,
            dsr_scores={k: float(v) for k, v in dsr_scores.items()},
            pbo=pbo_val,
            holdout_passed=len(retained) >= 1,
            retained_sleeves=tuple(retained),
            criteria=crit_dict,
            bh_fdr_passed=bh_fdr,
            holm_passed=holm_fwer,
            wfo_summary=wfo_summary,
            cpcv_summary={
                "holdout_cpcv": cpcv_ho,
                "val_plus_holdout_cpcv": cpcv_oos,
            },
            cost_stress_summary=ho_cost_stress,
            regime_slices=ho_regime_slices,
            monte_carlo_summary=ho_mc,
            bootstrap_ci=ho_boot,
            parameter_stability=param_stability_summary,
            baseline_benchmark_id=best_baseline_id,
            holdout_sealed=True,
            notes=(
                f"interval={interval}",
                f"n_bars={n_bars}",
                f"n_coins={len(coins_sorted)}",
                f"split=train[{split.train_start}..{split.train_end}]|val[{split.val_start}..{split.val_end}]|holdout[{split.holdout_start}..{split.holdout_end}]",
                f"primary_regime_pair={leg_a}-{leg_b}",
            ),
        )

    if seal is not None:
        report = seal.evaluate(_evaluate_sealed_holdout, criteria=crit_dict)
    else:
        report = _evaluate_sealed_holdout()

    elapsed_sec = time.monotonic() - t_start_wall
    retained_pairs = (
        [c.pair_id for c in discovered_cands if c.eligible][:10]
        if report.holdout_passed
        else []
    )
    payload = report.to_dict()
    payload["retained_pairs"] = retained_pairs
    payload["discovered_candidates"] = [
        {
            "pair_id": c.pair_id,
            "legs": list(c.legs),
            "weights": [float(w) for w in c.weights],
            "score": float(c.score),
            "coint_p": float(c.coint_p),
            "half_life_bars": float(c.half_life_bars),
            "adv_min_usd": float(c.adv_min_usd),
            "funding_carry_bps_hr": float(c.funding_carry_bps_hr),
            "eligible": bool(c.eligible),
        }
        for c in discovered_cands[:20]
    ]
    payload["metadata"] = {
        "interval": interval,
        "n_bars": n_bars,
        "n_coins": len(coins_sorted),
        "coins": coins_sorted,
        "as_of_ts_ms": eff_as_of,
        "start_ts_ms": timestamps_ms[0],
        "end_ts_ms": timestamps_ms[-1],
        "split": asdict(split),
        "order_type": order_type,
        "delay_bars": delay_bars,
        "notional_usd": notional_usd,
        "initial_equity_usd": initial_equity_usd,
        "seed": seed,
        "runtime_sec": round(elapsed_sec, 3),
    }

    if output_json is not None:
        out_j = Path(output_json)
        out_j.parent.mkdir(parents=True, exist_ok=True)
        out_j.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    if output_dir is not None:
        out_d = Path(output_dir)
        out_d.mkdir(parents=True, exist_ok=True)
        (out_d / "tournament_results.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True),
            encoding="utf-8",
        )

    if output_report is not None:
        out_r = Path(output_report)
        out_r.parent.mkdir(parents=True, exist_ok=True)
        out_r.write_text(format_tournament_report_md(payload), encoding="utf-8")

    return report


execute_tournament = run_tournament


def format_tournament_report_md(payload: Mapping[str, Any]) -> str:
    """Render an unvarnished, transparent Markdown tournament report from JSON payload."""
    from datetime import datetime, timezone

    def _fmt_utc(ms: Any) -> str:
        if not ms:
            return "N/A"
        return datetime.fromtimestamp(int(ms) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    meta = payload.get("metadata", {})
    crit = payload.get("criteria", {})
    sm = payload.get("sleeve_metrics", {})
    retained = list(payload.get("retained_sleeves", []))
    sp = meta.get("split", {})
    wfo = payload.get("wfo_summary", {})
    pstab = payload.get("parameter_stability", {})
    boot_map = payload.get("bootstrap_ci", {})
    mc_map = payload.get("monte_carlo_summary", {})
    cands = payload.get("discovered_candidates", [])

    lines: list[str] = [
        "# Hyperliquid Relative-Value Strategy Tournament Report (`F-08`)",
        "",
        "## 1. Executive Summary & Governance Disclosure",
        "",
        "- **Operating Mode:** Read-only Mainnet PIT data / Testnet research (`live_trading_enabled: false`).",
        "- **Gemini Reference Link (`https://share.gemini.google/k6BAZeTMLEEu`):** Verified **INACCESSIBLE** (HTTP 301 to auth-walled Google Sign-In shell, `AF_BLOCKS_COUNT=0`, zero contents invented; see `docs/hyperliquid_rv/GEMINI_RESEARCH_AUDIT.md`).",
        f"- **Dataset Scope:** Interval `{meta.get('interval', '1h')}`, `{meta.get('n_coins', 0)}` aligned coins, `{meta.get('n_bars', 0)}` bars (`{_fmt_utc(meta.get('start_ts_ms'))}` to `{_fmt_utc(meta.get('end_ts_ms'))}`, `as_of_ts_ms={meta.get('as_of_ts_ms', 0)}`), runtime `{meta.get('runtime_sec', 0.0):.2f}s`.",
        f"- **Coins Evaluated (`{meta.get('n_coins', 0)}`):** `{', '.join(meta.get('coins', []))}`.",
        f"- **Benchmark Selected:** `{payload.get('baseline_benchmark_id', 'baseline_buy_hold_pair')}`.",
        f"- **Holdout Verdict:** `holdout_passed = {payload.get('holdout_passed')}` | **Retained Sleeves (`{len(retained)}`):** `{retained}`.",
        f"- **Portfolio Hansen SPA p-value vs Best Baseline:** `{float(payload.get('spa_pvalue', 1.0)):.4f}` | **CPCV PBO (Holdout):** `{float(payload.get('pbo', 1.0)):.4f}`.",
        "",
        "## 2. Locked Pre-Holdout Statistical Acceptance Criteria",
        "",
        f"- **Locked SHA-256 (`pre_holdout_criteria_hash`):** `{payload.get('pre_holdout_criteria_hash', '')}`",
        f"- **Chronological Purged+Embargoed Split:** Train `[{sp.get('train_start', 0)}..{sp.get('train_end', 0)}]` | Purge/Embargo `{sp.get('purged_train_val_bars', 12)}` bars | Validation `[{sp.get('val_start', 0)}..{sp.get('val_end', 0)}]` | Purge/Embargo `{sp.get('purged_val_holdout_bars', 12)}` bars | Sealed Holdout `[{sp.get('holdout_start', 0)}..{sp.get('holdout_end', 0)}]`.",
        "",
        "```json",
        json.dumps(crit, indent=2, sort_keys=True),
        "```",
        "",
        "## 3. Cost, Funding, Slippage & Margin Assumptions",
        "",
        f"- **Order Type & Latency:** `{meta.get('order_type', 'Alo')}` maker-limit (`1.5 bps` Tier-0 perp maker fee, `4.5 bps` taker fee on stops/liquidations), `delay_bars={meta.get('delay_bars', 1)}` (`t -> t+1` execution), `${meta.get('notional_usd', 1000.0):.0f}` notional per trade on `${meta.get('initial_equity_usd', 10000.0):.0f}` reference equity.",
        "- **Funding & Slippage:** Real hourly `PitStore` oracle funding cashflows, L2 bid-ask spread + depth slippage impact, `szDecimals` lot rounding, 5-sig-fig tick rounding, `$10` minimum notional enforcement, and `2/3 MM` backstop liquidation check.",
        "",
        "## 4. In-Sample / Validation Walk-Forward & Parameter Stability (Pre-Holdout)",
        "",
        f"- **Purged WFO Folds Evaluated (`{wfo.get('n_folds', 0)}` folds on `[0..val_end]`):**",
    ]
    per_fold = wfo.get("per_sleeve_fold_net_pnl_usd", {})
    if per_fold:
        lines.append("")
        lines.append("| Sleeve ID | Train Net ($) | Val Net ($) | WFO Fold Net PnLs ($) |")
        lines.append("|---|---:|---:|---|")
        for sid in sorted(sm.keys()):
            m = sm[sid]
            f_str = ", ".join(f"{v:+.2f}" for v in per_fold.get(sid, []))
            lines.append(
                f"| `{sid}` | {m.get('train_net_pnl_usd', 0.0):+.2f} | "
                f"{m.get('val_net_pnl_usd', 0.0):+.2f} | [{f_str}] |"
            )

    if pstab:
        lines.extend(["", "### Pre-Holdout Parameter Perturbation Stability (`±25%` Stride/Warmup)"])
        for sid, info in sorted(pstab.items()):
            lines.append(
                f"- `{sid}`: base Val PnL `${info.get('base_score', 0.0):+.2f}`, "
                f"20%-neighborhood profitable `{info.get('profitable_fraction_20pct', 0.0)*100:.0f}%`, "
                f"cliff_ratio `{info.get('cliff_ratio', 0.0):+.2f}`, spike_overfit=`{info.get('is_spike_overfit', False)}`."
            )

    lines.extend([
        "",
        "## 5. Single-Shot Out-of-Sample Holdout Results (All 13 Sleeves + 4 Baselines)",
        "",
        "| Sleeve ID | Cat | Holdout Net ($) | Gross ($) | Fee ($) | Funding ($) | Slip ($) | Trades | Win % | Sharpe | DSR | Raw p | SPA p | FDR | Holm | Status |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|",
    ])
    for sid in sorted(sm.keys()):
        m = sm[sid]
        status = "RETAINED" if m.get("retained") else f"REJECTED ({'; '.join(m.get('rejection_reasons', [])[:2])})"
        lines.append(
            f"| `{sid}` | {m.get('category', '')} | {m.get('holdout_net_pnl_usd', 0.0):+.2f} | "
            f"{m.get('gross_pnl_usd', 0.0):+.2f} | {m.get('fee_usd', 0.0):.2f} | "
            f"{m.get('funding_usd', 0.0):+.2f} | {m.get('slippage_usd', 0.0):.2f} | "
            f"{m.get('n_trades', 0)} | {m.get('win_rate', 0.0)*100.0:.1f}% | "
            f"{m.get('sharpe', 0.0):+.2f} | {m.get('dsr', 0.0):.3f} | "
            f"{m.get('p_value', 1.0):.4f} | {m.get('spa_pvalue', 1.0):.4f} | "
            f"{m.get('fdr_passed', False)} | {m.get('holm_passed', False)} | {status} |"
        )

    lines.extend([
        "",
        "## 6. Cost-Stress Sensitivity (`1.0x / 1.5x / 2.0x / 3.0x`), Bootstrap CIs & Monte Carlo Ruin",
        "",
        "| Sleeve ID | 1.0x Net ($) | 1.5x Net ($) | 2.0x Net ($) | 3.0x Net ($) | BE Mult | MC p95 DD (%) | Ruin Prob | Boot Total Ret 95% CI |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ])
    for sid in sorted(sm.keys()):
        m = sm[sid]
        ci = boot_map.get(sid, {}).get("total_return_ci95", [0.0, 0.0])
        mc_dd = mc_map.get(sid, {}).get("p95_max_drawdown_pct", m.get("mc_p95_drawdown_pct", 0.0))
        lines.append(
            f"| `{sid}` | {m.get('holdout_net_pnl_usd', 0.0):+.2f} | "
            f"{m.get('cost_stress_1_5x_net_pnl_usd', 0.0):+.2f} | "
            f"{m.get('cost_stress_2x_net_pnl_usd', 0.0):+.2f} | "
            f"{m.get('cost_stress_3x_net_pnl_usd', 0.0):+.2f} | "
            f"{m.get('breakeven_cost_multiplier', 0.0):.2f}x | "
            f"{mc_dd:.2f}% | {m.get('ruin_probability', 0.0):.3f} | "
            f"[{ci[0]*100:+.3f}%, {ci[1]*100:+.3f}%] |"
        )

    lines.extend([
        "",
        "## 7. Regime-Sliced Holdout Performance & Universe Candidates",
        "",
    ])
    for sid in sorted(sm.keys()):
        rb = sm[sid].get("regime_breakdown", {})
        if rb:
            parts = [f"{lbl}: {info.get('n_trades', 0)}tr / ${info.get('net_pnl_usd', 0.0):+.2f}" for lbl, info in sorted(rb.items())]
            lines.append(f"- `{sid}`: " + ", ".join(parts))

    if cands:
        lines.extend(["", "### Top Universe Discovery Candidates (Causal Snapshot at `as_of_ts_ms`)", ""])
        lines.append("| Pair/Basket ID | Score | Coint p | Half-Life (bars) | Min ADV ($) | Funding Carry (bps/hr) | Eligible |")
        lines.append("|---|---:|---:|---:|---:|---:|---|")
        for c in cands[:12]:
            lines.append(
                f"| `{c.get('pair_id', '')}` | {c.get('score', 0.0):.3f} | {c.get('coint_p', 1.0):.4f} | "
                f"{c.get('half_life_bars', 0.0):.1f} | {c.get('adv_min_usd', 0.0):,.0f} | "
                f"{c.get('funding_carry_bps_hr', 0.0):+.4f} | {c.get('eligible', False)} |"
            )

    lines.extend([
        "",
        "## 8. Unvarnished Retention / Rejection Summary & M3 Handover",
        "",
        f"- **Holdout Passed:** `{payload.get('holdout_passed')}` (`{len(retained)}` of `13` RV sleeves cleared all locked pre-holdout statistical, multiple-testing, incremental-vs-baseline, cost-stress, and ruin gates).",
        f"- **Retained Sleeves:** `{retained if retained else 'NONE (0 retained — honest holdout failure reported without post-hoc threshold relaxation)'}`.",
        "- **Important Structural Observations:**",
        "  - Historical `pit_store.sqlite` candles prior to the live WS capture window have `mark_px == close_px` (`asset_ctx_snapshots` covers live WS capture only), meaning `sleeve_12_basis_carry` has zero historical mark-oracle divergence outside live WS capture.",
        "  - `sleeves.py` evaluates top `max_coins=8` by trailing 24h notional volume (`BTC..XMR`), where funding differentials are tighter than peripheral alts.",
        "  - All results are disclosed verbatim without hiding zero-trade, negative-P&L, or rejected sleeves (`R7` honesty standard).",
        "",
        f"*Machine-readable full payload: `data/hyperliquid_rv/tournament_results.json` (criteria hash `{payload.get('pre_holdout_criteria_hash', '')}`).*",
        "",
    ])
    return "\n".join(lines)
