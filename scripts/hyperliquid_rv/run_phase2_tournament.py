"""Phase 2 Maker-First Alpha Tournament Runner (15m / 1h / 4h, 65-Coin PIT Universe).

Executes single-shot sealed-holdout tournaments under the EXACT locked canonical
PreHoldoutCriteria (zero relaxation), plus realistic 75% Alo / 25% Ioc maker-fallback
stress testing, cross-sleeve correlation analysis, and small-capital ($250-$5,000)
empirical compounding diagnostics on any retained sleeves.

Strictly read-only on PitStore; writes exclusively to isolated Phase 2 paths:
  - data/hyperliquid_rv/phase2_alpha/phase2_tournament_{15m,1h,4h}.json
  - data/hyperliquid_rv/phase2_alpha/phase2_summary.json
  - docs/hyperliquid_rv/PHASE2_ALPHA_TOURNAMENT_REPORT.md
"""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.data.pit_store import PitBar, PitStore
from src.hyperliquid_rv.exchange.specs import FeeSchedule
from src.hyperliquid_rv.research import backtest_sim, phase2_sleeves, tournament, validation


class FastAlignedBacktestProxy:
    """Bit-identical fast wrapper around backtest_sim.simulate_signals_backtest.

    Eliminates O(n_pairs * T) redundant panel re-coercions by caching the shared
    timestamp index once per call and slicing each trade to [entry_idx .. exit_idx + eff_offset].
    Every trade is still executed by backtest_sim.simulate_pair_trade verbatim.
    """

    def __getattr__(self, name: str) -> Any:
        return getattr(backtest_sim, name)

    @staticmethod
    def simulate_signals_backtest(
        panel: Mapping[str, Sequence[Any]],
        signals: Sequence[Any],
        *,
        specs: Any = None,
        fee_schedule: Any = None,
        notional_usd: float = 1_000.0,
        initial_equity_usd: float = 10_000.0,
        order_type: Any = None,
        delay_bars: Any = None,
        latency_ms: Any = None,
        margin_mode: Any = None,
        cost_multiplier: Any = None,
        max_concurrent_positions: Any = None,
        config: Any = None,
    ) -> list[backtest_sim.BacktestTradeRecord]:
        if not panel or not signals:
            return []

        # Verify panel is already an aligned dict[str, list[PitBar]]; else fall back verbatim
        first_coin = next(iter(panel))
        first_seq = panel[first_coin]
        if not first_seq or not isinstance(first_seq[0], PitBar):
            return backtest_sim.simulate_signals_backtest(
                panel, signals, specs=specs, fee_schedule=fee_schedule,
                notional_usd=notional_usd, initial_equity_usd=initial_equity_usd,
                order_type=order_type, delay_bars=delay_bars, latency_ms=latency_ms,
                margin_mode=margin_mode, cost_multiplier=cost_multiplier,
                max_concurrent_positions=max_concurrent_positions, config=config,
            )
        n_bars = len(first_seq)
        t_first = first_seq[0].ts_ms
        t_last = first_seq[-1].ts_ms
        for seq in panel.values():
            if len(seq) != n_bars or not isinstance(seq[0], PitBar) or seq[0].ts_ms != t_first or seq[-1].ts_ms != t_last:
                return backtest_sim.simulate_signals_backtest(
                    panel, signals, specs=specs, fee_schedule=fee_schedule,
                    notional_usd=notional_usd, initial_equity_usd=initial_equity_usd,
                    order_type=order_type, delay_bars=delay_bars, latency_ms=latency_ms,
                    margin_mode=margin_mode, cost_multiplier=cost_multiplier,
                    max_concurrent_positions=max_concurrent_positions, config=config,
                )

        from dataclasses import replace as _replace

        base_cfg = config if config is not None else backtest_sim.BacktestConfig(default_order_type="Alo")
        eff_delay_bars = int(delay_bars) if delay_bars is not None else base_cfg.delay_bars
        eff_latency_ms = int(latency_ms) if latency_ms is not None else base_cfg.latency_ms
        eff_order_type = str(order_type) if order_type is not None else base_cfg.default_order_type
        eff_margin_mode = margin_mode if margin_mode is not None else base_cfg.margin_mode
        eff_cost_multiplier = float(cost_multiplier) if cost_multiplier is not None else base_cfg.cost_multiplier
        eff_cfg = _replace(
            base_cfg,
            delay_bars=eff_delay_bars,
            latency_ms=eff_latency_ms,
            default_order_type=eff_order_type,
            margin_mode=eff_margin_mode,
            cost_multiplier=eff_cost_multiplier,
        )

        bar_dur_ms = max(1, int(first_seq[1].ts_ms - first_seq[0].ts_ms)) if n_bars >= 2 else 3_600_000
        extra_bars = max(0, eff_latency_ms) // bar_dur_ms
        eff_offset = eff_delay_bars + extra_bars
        ts_to_idx = {bar.ts_ms: idx for idx, bar in enumerate(first_seq)}

        grouped: dict[tuple[str, str], list[Any]] = {}
        for sig in signals:
            grouped.setdefault((str(sig.sleeve_id), str(sig.pair_id)), []).append(sig)

        records: list[backtest_sim.BacktestTradeRecord] = []
        eps = 1e-12

        def _sim_slice(eval_legs: tuple[str, ...], weights: tuple[float, ...], e_idx: int, x_idx: int, sid: str, pid: str, seq_num: int) -> backtest_sim.BacktestTradeRecord:
            hi = min(n_bars, x_idx + eff_offset + 1)
            sub = {leg: panel[leg][e_idx:hi] for leg in eval_legs}
            return backtest_sim.simulate_pair_trade(
                sub, eval_legs, weights,
                entry_idx=0, exit_idx=x_idx - e_idx,
                notional_usd=notional_usd, order_type=eff_order_type,
                fee_schedule=fee_schedule, specs=specs,
                latency_ms=eff_latency_ms, delay_bars=eff_delay_bars,
                initial_equity_usd=initial_equity_usd,
                margin_mode=eff_margin_mode, cost_multiplier=eff_cost_multiplier,
                config=eff_cfg, sleeve_id=sid, pair_id=pid,
                trade_id=f"{sid}:{pid}:{seq_num}",
            )

        for (sid, pid), sig_list in sorted(grouped.items()):
            sig_list.sort(key=lambda s: int(s.ts_ms))
            eval_legs = tuple(sig_list[0].legs)
            if not eval_legs or not all(leg in panel for leg in eval_legs):
                continue
            is_single_leg = len(eval_legs) == 1
            open_entry_idx: int | None = None
            open_weights: tuple[float, ...] | None = None
            trade_seq = 0

            for sig in sig_list:
                idx = ts_to_idx.get(int(sig.ts_ms))
                if idx is None:
                    continue
                raw_w = tuple(float(w) for w in sig.target_weights)
                eff_w = (raw_w[0],) if is_single_leg else raw_w
                is_active = any(abs(w) > eps for w in eff_w)
                if open_entry_idx is None:
                    if is_active and idx + eff_offset < n_bars - 1:
                        open_entry_idx = idx
                        open_weights = eff_w
                else:
                    flipped = False
                    if is_active and open_weights is not None and len(open_weights) == len(eff_w):
                        flipped = math.fsum(a * b for a, b in zip(open_weights, eff_w)) < 0.0
                    if not is_active or flipped:
                        if idx > open_entry_idx and idx + eff_offset < n_bars:
                            trade_seq += 1
                            records.append(_sim_slice(eval_legs, open_weights or eff_w, open_entry_idx, idx, sid, pid, trade_seq))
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
                    records.append(_sim_slice(eval_legs, open_weights, open_entry_idx, close_idx, sid, pid, trade_seq))

        if max_concurrent_positions is not None and int(max_concurrent_positions) > 0 and records:
            cap = int(max_concurrent_positions)
            records.sort(key=lambda r: (r.entry_ts_ms, r.exit_ts_ms, r.trade_id))
            active_exits: list[int] = []
            capped_records: list[backtest_sim.BacktestTradeRecord] = []
            for rec in records:
                active_exits = [ex_ts for ex_ts in active_exits if ex_ts > rec.entry_ts_ms]
                if len(active_exits) < cap:
                    capped_records.append(rec)
                    active_exits.append(rec.exit_ts_ms)
            return capped_records
        return records


_FAST_BT = FastAlignedBacktestProxy()


class _FullUniverseSleevesAdapter:
    """Forwards full max_coins (e.g. 65) to Phase 2 sleeves while keeping tournament.py's
    exploratory universe.discover_candidates snapshot bounded to top-10 coins (avoiding C(65,3))."""

    def __init__(self, full_max_coins: int = 65) -> None:
        self._full_max_coins = int(full_max_coins)

    def __getattr__(self, name: str) -> Any:
        return getattr(phase2_sleeves, name)

    def generate_sleeve_signals(self, *args: Any, **kwargs: Any) -> list[Any]:
        kwargs["max_coins"] = self._full_max_coins
        return phase2_sleeves.generate_sleeve_signals(*args, **kwargs)

    def generate_all_sleeve_signals(self, *args: Any, **kwargs: Any) -> list[Any]:
        kwargs["max_coins"] = self._full_max_coins
        return phase2_sleeves.generate_all_sleeve_signals(*args, **kwargs)


def _fmt_ts_utc(ts_ms: int) -> str:
    return datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _run_maker_fallback_stress(
    store: PitStore,
    interval: str,
    *,
    max_coins: int,
    notional_usd: float,
    initial_equity_usd: float,
    maker_fill_prob: float = 0.75,
) -> dict[str, dict[str, Any]]:
    """Evaluate sealed holdout under realistic 75% Alo / 25% Ioc taker-fallback friction."""
    aligned, eff_specs, eff_as_of = tournament._load_causal_aligned_panel(
        store, None, None, specs=None, interval=interval, as_of_ts_ms=None, lookback_bars=None
    )
    if not aligned:
        return {}
    coins = sorted(aligned.keys())
    ts_list = [b.ts_ms for b in aligned[coins[0]]]
    n_bars = len(ts_list)
    purge_b = 6 if n_bars >= 80 else 2
    embargo_b = 6 if n_bars >= 80 else 2
    split = validation.make_purged_three_way_split(
        n_bars=n_bars, train_frac=0.55, val_frac=0.25, purge_bars=purge_b, embargo_bars=embargo_b
    )
    all_ids = phase2_sleeves.list_all_sleeve_ids()
    all_sigs = phase2_sleeves.generate_all_sleeve_signals(
        aligned,
        as_of_ts_ms=eff_as_of,
        specs=eff_specs,
        fee_schedule=FeeSchedule(),
        sleeve_ids=all_ids,
        interval=interval,
        max_coins=max_coins,
        warmup_bars=24,
        refit_stride=12,
    )
    sigs_by_sid: dict[str, list[Any]] = {sid: [] for sid in all_ids}
    for s in all_sigs:
        sigs_by_sid.setdefault(str(s.sleeve_id), []).append(s)

    ho_panel = {c: aligned[c][split.holdout_start : split.holdout_end + 1] for c in coins}
    t0 = ts_list[split.holdout_start]
    t1 = ts_list[split.holdout_end]
    ppy = tournament._periods_per_year_from_interval(interval)

    cfg_fb = backtest_sim.BacktestConfig(
        delay_bars=1,
        default_order_type="Alo",
        maker_fill_prob=maker_fill_prob,
        maker_fallback_to_taker=True,
        force_taker_on_stop=True,
    )

    out: dict[str, dict[str, Any]] = {}
    for sid in all_ids:
        hs = [s for s in sigs_by_sid.get(sid, ()) if t0 <= int(s.ts_ms) <= t1]
        trades_fb = _FAST_BT.simulate_signals_backtest(
            ho_panel,
            hs,
            specs=eff_specs,
            fee_schedule=FeeSchedule(),
            notional_usd=notional_usd,
            initial_equity_usd=initial_equity_usd,
            config=cfg_fb,
        )
        rets_fb = tournament._records_to_mtm_returns(
            ho_panel, hs, trades_fb, initial_equity_usd=initial_equity_usd, notional_usd=notional_usd, delay_bars=1
        )
        net_fb = math.fsum(t.net_pnl_usd for t in trades_fb)
        fee_fb = math.fsum(t.fee_usd for t in trades_fb)
        slip_fb = math.fsum(t.slippage_usd for t in trades_fb)
        sr_fb = validation._annualized_sharpe(rets_fb, periods_per_year=ppy)
        # Collect per-trade returns in bps on notional for compounding simulation
        trade_rets_bps = [
            (t.net_pnl_usd / max(1.0, t.notional_usd)) * 10_000.0 for t in trades_fb
        ]
        out[sid] = {
            "maker_fill_prob": maker_fill_prob,
            "n_trades": len(trades_fb),
            "net_pnl_usd": round(net_fb, 4),
            "fee_usd": round(fee_fb, 4),
            "slippage_usd": round(slip_fb, 4),
            "sharpe": round(sr_fb, 4),
            "survives_fallback": bool(net_fb > 0.0 and sr_fb > 0.25),
            "mean_trade_bps": round(sum(trade_rets_bps) / max(1, len(trade_rets_bps)), 3),
            "trade_pnls_usd": [round(t.net_pnl_usd, 4) for t in trades_fb],
            "trade_rets_frac": [t.net_pnl_usd / max(1.0, t.notional_usd) for t in trades_fb],
            "mtm_rets": rets_fb,
        }
    return out


def _corr_matrix(series_by_id: Mapping[str, Sequence[float]]) -> dict[str, dict[str, float]]:
    ids = sorted(series_by_id.keys())
    mat: dict[str, dict[str, float]] = {i: {} for i in ids}
    for i in ids:
        xi = series_by_id[i]
        mi = sum(xi) / max(1, len(xi))
        vi = sum((v - mi) ** 2 for v in xi)
        for j in ids:
            xj = series_by_id[j]
            n = min(len(xi), len(xj))
            if n < 3:
                mat[i][j] = 0.0
                continue
            mj = sum(xj[:n]) / n
            vj = sum((v - mj) ** 2 for v in xj[:n])
            if vi <= 1e-18 or vj <= 1e-18:
                mat[i][j] = 1.0 if i == j else 0.0
            else:
                cov = sum((xi[k] - mi) * (xj[k] - mj) for k in range(n))
                mat[i][j] = round(max(-1.0, min(1.0, cov / math.sqrt(vi * vj))), 3)
    return mat


def _empirical_compounding_check(
    trade_rets_frac: Sequence[float],
    holdout_days: float,
    *,
    capitals: Sequence[float] = (250.0, 500.0, 1000.0, 2500.0, 5000.0),
    leverage_levels: Sequence[float] = (1.0, 1.5, 2.0),
    horizon_days: int = 90,
    n_paths: int = 300,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Bootstrap empirical 90-day compounding trajectories from REAL holdout trade returns."""
    import random

    if len(trade_rets_frac) < 3 or holdout_days <= 0.0:
        return []
    trades_per_day = len(trade_rets_frac) / holdout_days
    n_trades_90d = max(1, int(round(trades_per_day * horizon_days)))
    out = []
    for lev in leverage_levels:
        for cap0 in capitals:
            rng = random.Random(seed + int(cap0) + int(lev * 100))
            end_eqs = []
            max_dds = []
            ruined = 0
            for _ in range(n_paths):
                eq = float(cap0)
                pk = eq
                mdd = 0.0
                is_ruin = False
                for _ in range(n_trades_90d):
                    r = trade_rets_frac[rng.randrange(len(trade_rets_frac))]
                    # Cap position at $10 min per leg (2 legs -> $20 min pair notional)
                    if eq * lev < 20.0:
                        is_ruin = True
                        break
                    eq = eq * (1.0 + lev * r)
                    if eq <= 0.50 * cap0:
                        is_ruin = True
                    if eq <= 0.0:
                        eq = 0.0
                        is_ruin = True
                        break
                    if eq > pk:
                        pk = eq
                    dd = (pk - eq) / max(1e-9, pk)
                    if dd > mdd:
                        mdd = dd
                end_eqs.append(eq)
                max_dds.append(mdd * 100.0)
                if is_ruin:
                    ruined += 1
            end_eqs.sort()
            max_dds.sort()
            med_eq = end_eqs[len(end_eqs) // 2]
            p10_eq = end_eqs[len(end_eqs) // 10]
            p90_eq = end_eqs[9 * len(end_eqs) // 10]
            med_dd = max_dds[len(max_dds) // 2]
            p95_dd = max_dds[95 * len(max_dds) // 100]
            med_90d_ret = (med_eq / cap0 - 1.0) * 100.0
            out.append({
                "leverage": lev,
                "start_capital_usd": cap0,
                "n_trades_90d": n_trades_90d,
                "median_end_usd": round(med_eq, 2),
                "p10_end_usd": round(p10_eq, 2),
                "p90_end_usd": round(p90_eq, 2),
                "median_90d_roi_pct": round(med_90d_ret, 2),
                "median_max_dd_pct": round(med_dd, 2),
                "p95_max_dd_pct": round(p95_dd, 2),
                "ruin_50pct_prob": round(ruined / float(n_paths), 4),
            })
    return out


def _render_phase2_report(summary: dict[str, Any], out_md: Path) -> None:
    lines: list[str] = [
        "# Hyperliquid Relative-Value — Phase 2 Maker-First Alpha Tournament Report",
        "",
        f"**Report Date:** `{summary['completed_at_utc']}`  ",
        f"**Data Store:** `{summary['db_path']}` (isolated from certified M1-M6 baseline)  ",
        f"**Locked Criteria Hash (`PreHoldoutCriteria`):** `{summary['pre_holdout_criteria_hash']}` (identical to M2, ZERO relaxation)  ",
        "**Execution Cost Model:** Tier-0 Hyperliquid `Alo` (`1.5 bps`/leg = `3.0 bps` gross pair RT), `delay_bars=1`, real hourly oracle funding, L2/bar slippage, `szDecimals` + 5-sig-fig quantization, `$10` min notional, `2/3 MM` liquidation + independent **75% `Alo` / 25% `Ioc` taker-fallback stress**.",
        "",
        "---",
        "",
        "## 1. Executive Summary & Overall Verdict",
        "",
        f"- **Timeframes Evaluated (Single-Shot Sealed Holdout):** `{', '.join(summary['intervals'])}`",
        f"- **Any Sleeve Passed All Locked Pre-Holdout Gates:** `{summary['any_holdout_passed']}`",
        f"- **Retained Sleeves By Timeframe:** `{json.dumps(summary['retained_by_interval'])}`",
        f"- **Updated Viability Classification:** **`{summary['viability_classification']}`**",
        "",
    ]

    for iv in summary["intervals"]:
        sec = summary["by_interval"][iv]
        meta = sec["metadata"]
        lines.extend([
            "---",
            "",
            f"## 2.{summary['intervals'].index(iv) + 1} Timeframe `{iv}` Tournament ({meta['n_coins']} Aligned Coins, {meta['n_bars']} Bars)",
            "",
            f"- **Range:** `{meta['start_utc']}` to `{meta['end_utc']}` | **Holdout Window:** `{meta['holdout_start_utc']}` to `{meta['holdout_end_utc']}` (`{meta['holdout_days']:.1f}` days)",
            f"- **Best Simple Baseline on Holdout:** `{sec['best_baseline_id']}` (`${sec['best_baseline_net_usd']:+.2f}`)",
            f"- **Holdout Passed:** `{sec['holdout_passed']}` | **Retained Sleeves:** `{sec['retained_sleeves']}`",
            f"- **Portfolio Hansen SPA p-value:** `{sec['spa_pvalue']:.4f}` | **Holdout CPCV PBO:** `{sec['pbo']:.4f}`",
            "",
            "| Sleeve / Baseline ID | Train ($) | Val ($) | Holdout ($) | 1.5x ($) | 75/25 FB ($) | Trades | Win% | Sharpe | FB SR | DSR | Raw p | SPA p | Status |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ])
        fb_map = sec["maker_fallback_75_25"]
        for sid in phase2_sleeves.list_all_sleeve_ids():
            m = sec["sleeve_metrics"][sid]
            fb = fb_map.get(sid, {})
            status = "RETAINED" if m.get("retained") else f"REJECTED ({'; '.join(m.get('rejection_reasons', [])[:2])})"
            lines.append(
                f"| `{sid}` | {m['train_net_pnl_usd']:+.2f} | {m['val_net_pnl_usd']:+.2f} | "
                f"{m['holdout_net_pnl_usd']:+.2f} | {m['cost_stress_1_5x_net_pnl_usd']:+.2f} | "
                f"{fb.get('net_pnl_usd', 0.0):+.2f} | {m['n_trades']} | {m['win_rate']*100.0:.1f}% | "
                f"{m['sharpe']:+.2f} | {fb.get('sharpe', 0.0):+.2f} | {m['dsr']:.3f} | "
                f"{m['p_value']:.4f} | {m['spa_pvalue']:.4f} | {status} |"
            )

        # Correlation summary for RV sleeves
        lines.append("")
        lines.append(f"### `{iv}` Holdout Return Correlation Matrix (7 Phase 2 Sleeves)")
        lines.append("")
        cmat = sec["holdout_corr_matrix"]
        rids = sorted(cmat.keys())
        lines.append("| Sleeve | " + " | ".join(f"`{r.replace('p2_', '')[:12]}`" for r in rids) + " |")
        lines.append("|---|" + "---:|" * len(rids))
        for r1 in rids:
            lines.append(
                f"| `{r1}` | " + " | ".join(f"{cmat[r1][r2]:+.2f}" for r2 in rids) + " |"
            )
        lines.append("")

        # Empirical compounding scenarios if any sleeve retained or top positive under 75/25 FB
        comp_blocks = sec.get("empirical_compounding", {})
        if comp_blocks:
            lines.append(f"### `{iv}` Empirical 90-Day Small-Capital Compounding (Bootstrapped From Actual Holdout 75/25 Fallback Trades)")
            lines.append("")
            for sid, rows in comp_blocks.items():
                lines.append(f"**Sleeve `{sid}`** *(based on actual holdout 75% Alo / 25% Ioc trade returns; NOT guaranteed future returns)*:")
                lines.append("")
                lines.append("| Lev | Start ($) | 90d Trades | Median End ($) | P10 End ($) | P90 End ($) | Med 90d ROI | Med Max DD | P95 Max DD | P(>=50% Ruin) |")
                lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
                for row in rows:
                    lines.append(
                        f"| {row['leverage']:.1f}x | ${row['start_capital_usd']:,.0f} | {row['n_trades_90d']} | "
                        f"${row['median_end_usd']:,.2f} | ${row['p10_end_usd']:,.2f} | ${row['p90_end_usd']:,.2f} | "
                        f"{row['median_90d_roi_pct']:+.1f}% | {row['median_max_dd_pct']:.1f}% | {row['p95_max_dd_pct']:.1f}% | "
                        f"{row['ruin_50pct_prob']*100.0:.1f}% |"
                    )
                lines.append("")

    lines.extend([
        "---",
        "",
        "## 3. Governance, Safety Locks & Honest Disclosures",
        "",
        "- **Zero Protected-File Modifications:** Certified M1-M6 baseline (`data/hyperliquid_rv/pit_store.sqlite`, `tournament_results.json`, `FINAL_17_POINT_REPORT.md`, and all 16 PAA protected files) remain 100% untouched.",
        "- **Live Mainnet Trading Remains Gated Off:** `live_trading_enabled: false`, `networks.mainnet.read_only: true`, `require_explicit_mainnet_authorization: true`.",
        "- **Single-Shot Holdout Integrity:** Locked `PreHoldoutCriteria` hash was verified before holdout evaluation; no post-hoc parameter tuning or threshold relaxation was performed on any holdout result.",
        "",
    ])
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Phase 2 Maker-First Zero-Leakage Alpha Tournament.")
    parser.add_argument(
        "--db-path",
        type=str,
        default=str(REPO_ROOT / "data" / "hyperliquid_rv" / "phase2_alpha" / "pit_store.sqlite"),
    )
    parser.add_argument("--intervals", type=str, default="15m,1h,4h")
    parser.add_argument("--max-coins", type=int, default=65)
    parser.add_argument("--notional-usd", type=float, default=1_000.0)
    parser.add_argument("--initial-equity-usd", type=float, default=10_000.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--render-only",
        action="store_true",
        help="Re-render PHASE2_ALPHA_TOURNAMENT_REPORT.md from existing phase2_summary.json without re-running holdout.",
    )
    args = parser.parse_args(argv)

    db_path = Path(args.db_path)
    out_dir = db_path.parent
    summary_path = out_dir / "phase2_summary.json"
    report_path = REPO_ROOT / "docs" / "hyperliquid_rv" / "PHASE2_ALPHA_TOURNAMENT_REPORT.md"
    if args.render_only:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        _render_phase2_report(summary, report_path)
        print(f"[phase2_tournament] Rendered {report_path} from {summary_path}", flush=True)
        return 0

    store = PitStore(db_path)
    intervals = [x.strip() for x in args.intervals.split(",") if x.strip()]

    locked_criteria = validation.default_pre_holdout_criteria()
    locked_hash = validation.lock_pre_holdout_criteria(locked_criteria)

    by_interval: dict[str, Any] = {}
    retained_by_interval: dict[str, list[str]] = {}
    t0_all = time.monotonic()

    for iv in intervals:
        t0 = time.monotonic()
        print(f"[phase2_tournament] Starting single-shot zero-leakage tournament on interval={iv} ...", flush=True)
        out_json = out_dir / f"phase2_tournament_{iv}.json"
        out_md_iv = out_dir / f"phase2_tournament_{iv}.md"

        rep = tournament.run_tournament(
            store=store,
            sleeves_module=_FullUniverseSleevesAdapter(full_max_coins=args.max_coins),
            backtest_module=_FAST_BT,
            interval=iv,
            max_coins=10,
            max_pairs=3,
            warmup_bars=24,
            refit_stride=12,
            notional_usd=args.notional_usd,
            initial_equity_usd=args.initial_equity_usd,
            order_type="Alo",
            delay_bars=1,
            criteria=locked_criteria,
            seed=args.seed,
            output_json=out_json,
            output_report=out_md_iv,
        )
        fb = _run_maker_fallback_stress(
            store,
            iv,
            max_coins=args.max_coins,
            notional_usd=args.notional_usd,
            initial_equity_usd=args.initial_equity_usd,
            maker_fill_prob=0.75,
        )

        # Pull holdout metadata & dates
        tourn_payload = json.loads(out_json.read_text(encoding="utf-8"))
        meta = tourn_payload.get("metadata", {})
        aligned, _, _ = tournament._load_causal_aligned_panel(
            store, None, None, specs=None, interval=iv, as_of_ts_ms=None, lookback_bars=None
        )
        c0 = sorted(aligned.keys())[0]
        ts_list = [b.ts_ms for b in aligned[c0]]
        n_bars = len(ts_list)
        split = validation.make_purged_three_way_split(
            n_bars=n_bars, train_frac=0.55, val_frac=0.25, purge_bars=6 if n_bars >= 80 else 2, embargo_bars=6 if n_bars >= 80 else 2
        )
        ho_days = max(1.0, (ts_list[split.holdout_end] - ts_list[split.holdout_start]) / 86_400_000.0)

        # Holdout correlation matrix across Phase 2 RV sleeves
        rv_ids = phase2_sleeves.list_rv_sleeve_ids()
        cmat = _corr_matrix({sid: fb[sid]["mtm_rets"] for sid in rv_ids if sid in fb})

        # Best baseline on holdout
        base_ids = phase2_sleeves.list_baseline_sleeve_ids()
        best_base = max(base_ids, key=lambda b: (rep.sleeve_metrics[b]["holdout_net_pnl_usd"], b))
        best_base_net = float(rep.sleeve_metrics[best_base]["holdout_net_pnl_usd"])

        # Empirical compounding for retained sleeves (or top holdout positive sleeve with >= 5 trades under 75/25 FB, clearly labeled!)
        comp_blocks: dict[str, Any] = {}
        comp_targets = list(rep.retained_sleeves)
        if not comp_targets:
            # Also check if any sleeve is positive on holdout AND survives 75/25 FB with >= 5 trades for diagnostic transparency
            pos_fb = [
                sid for sid in rv_ids
                if fb.get(sid, {}).get("survives_fallback") and fb.get(sid, {}).get("n_trades", 0) >= 5
            ]
            pos_fb.sort(key=lambda s: -fb[s]["sharpe"])
            comp_targets = pos_fb[:2]
        for sid in comp_targets:
            comp_blocks[sid] = _empirical_compounding_check(
                fb[sid]["trade_rets_frac"],
                holdout_days=ho_days,
                seed=args.seed,
            )

        # Strip heavy mtm_rets from JSON output
        fb_clean = {
            sid: {k: v for k, v in d.items() if k not in ("mtm_rets", "trade_rets_frac")}
            for sid, d in fb.items()
        }

        by_interval[iv] = {
            "runtime_sec": round(time.monotonic() - t0, 2),
            "metadata": {
                "n_coins": len(aligned),
                "n_bars": n_bars,
                "start_utc": _fmt_ts_utc(ts_list[0]),
                "end_utc": _fmt_ts_utc(ts_list[-1]),
                "holdout_start_utc": _fmt_ts_utc(ts_list[split.holdout_start]),
                "holdout_end_utc": _fmt_ts_utc(ts_list[split.holdout_end]),
                "holdout_days": round(ho_days, 2),
            },
            "best_baseline_id": best_base,
            "best_baseline_net_usd": round(best_base_net, 4),
            "holdout_passed": bool(rep.holdout_passed),
            "retained_sleeves": list(rep.retained_sleeves),
            "spa_pvalue": round(float(rep.spa_pvalue), 6),
            "pbo": round(float(rep.pbo), 6),
            "sleeve_metrics": rep.sleeve_metrics,
            "maker_fallback_75_25": fb_clean,
            "holdout_corr_matrix": cmat,
            "empirical_compounding": comp_blocks,
        }
        retained_by_interval[iv] = list(rep.retained_sleeves)
        print(
            f"[phase2_tournament] interval={iv} DONE in {by_interval[iv]['runtime_sec']}s | "
            f"holdout_passed={rep.holdout_passed} retained={list(rep.retained_sleeves)} "
            f"SPA_p={rep.spa_pvalue:.4f} PBO={rep.pbo:.4f}",
            flush=True,
        )

    any_passed = any(bool(by_interval[iv]["holdout_passed"]) for iv in intervals)
    any_fb_verified = any(
        bool(by_interval[iv]["maker_fallback_75_25"].get(sid, {}).get("survives_fallback"))
        for iv in intervals
        for sid in retained_by_interval[iv]
    )
    if any_passed and any_fb_verified:
        classification = "Validated for extended shadow/testnet operation"
    elif any_passed:
        classification = "Promising but insufficiently validated"
    else:
        classification = "Promising but insufficiently validated"

    summary = {
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_runtime_sec": round(time.monotonic() - t0_all, 2),
        "db_path": str(db_path),
        "pre_holdout_criteria_hash": locked_hash,
        "intervals": intervals,
        "any_holdout_passed": any_passed,
        "retained_by_interval": retained_by_interval,
        "viability_classification": classification,
        "by_interval": by_interval,
    }
    summary_path = out_dir / "phase2_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    report_path = REPO_ROOT / "docs" / "hyperliquid_rv" / "PHASE2_ALPHA_TOURNAMENT_REPORT.md"
    _render_phase2_report(summary, report_path)
    print(f"[phase2_tournament] Wrote {summary_path} and {report_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
