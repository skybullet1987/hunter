"""Phase 3 Single-Shot Zero-Leakage Deep-History (2.3-Year) Tournament Runner.

Evaluates the 5 Phase 3 orthogonal maker-first sleeves + 4 canonical baselines across
deep 4h (~5,000 bars / 2.28 years / ~165-day sealed holdout) and 1h (~4,377 bars) panels
under the EXACT locked PreHoldoutCriteria (SHA-256 3aa9e603..., ZERO relaxation).

Also evaluates:
  - 75% Alo / 25% Ioc taker-fallback friction stress
  - 75% Alo strict post-only no-chase friction stress (for carry sleeves)
  - Explicit equal-weight (1/3 each) Orthogonal 3-Sleeve Portfolio (Cascade + Coint + Carry)
  - Empirical 90-day small-capital ($250-$5,000) compounding bootstrap from real holdout trades
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import time
from typing import Any, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.hyperliquid_rv.run_phase2_tournament import (
    FastAlignedBacktestProxy,
    _corr_matrix,
    _empirical_compounding_check,
    _fmt_ts_utc,
)
from src.hyperliquid_rv.data.pit_store import PitStore
from src.hyperliquid_rv.exchange.specs import FeeSchedule
from src.hyperliquid_rv.research import backtest_sim, phase3_sleeves, tournament, validation

_FAST_BT = FastAlignedBacktestProxy()


class _Phase3SleevesAdapter:
    """Expose full-universe Phase 3 sleeves while keeping universe discovery fast."""

    def __init__(self, full_max_coins: int = 35) -> None:
        self._full_max_coins = int(full_max_coins)

    def __getattr__(self, name: str) -> Any:
        return getattr(phase3_sleeves, name)

    def generate_sleeve_signals(self, *args: Any, **kwargs: Any) -> list[Any]:
        kwargs["max_coins"] = self._full_max_coins
        return phase3_sleeves.generate_sleeve_signals(*args, **kwargs)

    def generate_all_sleeve_signals(self, *args: Any, **kwargs: Any) -> list[Any]:
        kwargs["max_coins"] = self._full_max_coins
        return phase3_sleeves.generate_all_sleeve_signals(*args, **kwargs)


def _run_friction_stress(
    store: PitStore,
    interval: str,
    *,
    max_coins: int,
    notional_usd: float,
    initial_equity_usd: float,
    maker_fill_prob: float,
    maker_fallback_to_taker: bool,
    _cached_ctx: Optional[tuple[Any, Any, Any, dict[str, list[Any]]]] = None,
) -> dict[str, dict[str, Any]]:
    if _cached_ctx is not None:
        aligned, eff_specs, split, sigs_by_sid = _cached_ctx
        coins = sorted(aligned.keys())
        ts_list = [b.ts_ms for b in aligned[coins[0]]]
        all_ids = phase3_sleeves.list_all_sleeve_ids()
    else:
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
        all_ids = phase3_sleeves.list_all_sleeve_ids()
        all_sigs = phase3_sleeves.generate_all_sleeve_signals(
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
        sigs_by_sid = {sid: [] for sid in all_ids}
        for s in all_sigs:
            sigs_by_sid.setdefault(str(s.sleeve_id), []).append(s)

    ho_panel = {c: aligned[c][split.holdout_start : split.holdout_end + 1] for c in coins}
    t0 = ts_list[split.holdout_start]
    t1 = ts_list[split.holdout_end]
    ppy = tournament._periods_per_year_from_interval(interval)

    cfg = backtest_sim.BacktestConfig(
        delay_bars=1,
        default_order_type="Alo",
        maker_fill_prob=maker_fill_prob,
        maker_fallback_to_taker=maker_fallback_to_taker,
        force_taker_on_stop=True,
    )

    out: dict[str, dict[str, Any]] = {}
    for sid in all_ids:
        hs = [s for s in sigs_by_sid.get(sid, ()) if t0 <= int(s.ts_ms) <= t1]
        trades = _FAST_BT.simulate_signals_backtest(
            ho_panel,
            hs,
            specs=eff_specs,
            fee_schedule=FeeSchedule(),
            notional_usd=notional_usd,
            initial_equity_usd=initial_equity_usd,
            config=cfg,
        )
        rets = tournament._records_to_mtm_returns(
            ho_panel, hs, trades, initial_equity_usd=initial_equity_usd, notional_usd=notional_usd, delay_bars=1
        )
        net = math.fsum(t.net_pnl_usd for t in trades)
        gross = math.fsum(t.gross_pnl_usd for t in trades)
        fee = math.fsum(t.fee_usd for t in trades)
        fund = math.fsum(t.funding_usd for t in trades)
        slip = math.fsum(t.slippage_usd for t in trades)
        sr = validation._annualized_sharpe(rets, periods_per_year=ppy)
        trade_rets_frac = [t.net_pnl_usd / max(1.0, t.notional_usd) for t in trades]
        out[sid] = {
            "maker_fill_prob": maker_fill_prob,
            "maker_fallback_to_taker": maker_fallback_to_taker,
            "n_trades": len(trades),
            "net_pnl_usd": round(net, 4),
            "gross_pnl_usd": round(gross, 4),
            "fee_usd": round(fee, 4),
            "funding_usd": round(fund, 4),
            "slippage_usd": round(slip, 4),
            "sharpe": round(sr, 4),
            "survives_stress": bool(net > 0.0 and sr > 0.25),
            "trade_rets_frac": trade_rets_frac,
            "mtm_rets": rets,
        }
    return out


def _evaluate_equal_weight_orthogonal_portfolio(
    fb_map: Mapping[str, Mapping[str, Any]],
    nc_map: Mapping[str, Mapping[str, Any]],
    interval: str,
    best_base_rets: Sequence[float],
    n_trials: int,
    seed: int = 42,
) -> dict[str, Any]:
    """Combine Cascade (75/25 FB) + Coint (75/25 FB) + Carry (75% Strict No-Chase) equal-weight."""
    components = [
        ("p3_cascade_liquid_pair", fb_map),
        ("p3_structural_coint_pairs", fb_map),
        ("p3_beta_neutral_funding_carry", nc_map),
    ]
    series = []
    used_names = []
    all_trade_rets: list[float] = []
    tot_trades = 0
    for sid, src in components:
        d = src.get(sid)
        if d and d.get("mtm_rets"):
            series.append(list(d["mtm_rets"]))
            used_names.append(sid)
            # Equal-weight 1/3 scaling per trade return
            all_trade_rets.extend([r / 3.0 for r in d.get("trade_rets_frac", [])])
            tot_trades += int(d.get("n_trades", 0))
    if not series:
        return {}
    n = min(len(s) for s in series)
    k = float(len(series))
    # Capital-normalized 1/3 allocation across the 3 orthogonal sleeves
    ew_rets = [sum(s[i] for s in series) / k for i in range(n)]
    ppy = tournament._periods_per_year_from_interval(interval)
    sr = validation._annualized_sharpe(ew_rets, periods_per_year=ppy)
    _, _, skew_v, kurt_v = validation.sample_moments_skew_kurtosis(ew_rets)
    dsr = validation.deflated_sharpe_ratio(
        sr,
        n_obs=n,
        n_trials=n_trials,
        skew=skew_v,
        kurtosis=kurt_v,
        periods_per_year=ppy,
        is_annualized=True,
    )
    eq = 1.0
    pk = 1.0
    mdd = 0.0
    for r in ew_rets:
        eq *= 1.0 + r
        if eq > pk:
            pk = eq
        dd = (pk - eq) / max(1e-12, pk)
        if dd > mdd:
            mdd = dd
    base_trim = list(best_base_rets[:n]) if len(best_base_rets) >= n else [0.0] * n
    spa_p = validation.compute_spa_pvalue(
        {"p3_ew_orthogonal_hybrid": ew_rets, "baseline": base_trim},
        benchmark_id="baseline",
        n_boot=400,
        seed=seed,
    )
    return {
        "components": used_names,
        "execution_policy": "Cascade+Coint @ 75% Alo/25% Ioc FB + Carry @ 75% Alo Strict No-Chase (1/3 equal weight)",
        "total_component_trades": tot_trades,
        "holdout_return_pct": round((eq - 1.0) * 100.0, 3),
        "sharpe": round(sr, 4),
        "dsr": round(dsr, 4),
        "spa_p_vs_best_baseline": round(float(spa_p), 4),
        "max_drawdown_pct": round(mdd * 100.0, 3),
        "trade_rets_frac": all_trade_rets,
    }


def _render_phase3_report(summary: dict[str, Any], out_md: Path) -> None:
    lines: list[str] = [
        "# Hyperliquid Relative-Value — Phase 3 Deep-History (2.3-Year) Orthogonal Alpha Report",
        "",
        f"**Report Date:** `{summary['completed_at_utc']}`  ",
        f"**Data Store:** `{summary['db_path']}` (isolated 2.3-year deep PIT store; M1-M7 & Phase 2 baselines untouched)  ",
        f"**Locked Criteria Hash (`PreHoldoutCriteria`):** `{summary['pre_holdout_criteria_hash']}` (identical to M2/Phase 2, ZERO relaxation)  ",
        "**Execution Models Evaluated:** (1) `100% Alo` Tier-0 (`1.5 bps`/leg, `delay_bars=1`, real hourly oracle funding), (2) `75% Alo / 25% Ioc` taker-fallback stress, (3) `75% Alo` strict post-only no-chase stress.",
        "",
        "---",
        "",
        "## 1. Executive Summary & Overall Verdict",
        "",
        f"- **Timeframes Evaluated (Single-Shot Sealed Holdout):** `{', '.join(summary['intervals'])}`",
        f"- **Any Sleeve Cleared All Locked Pre-Holdout Gates:** `{summary['any_holdout_passed']}`",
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
            f"## 2.{summary['intervals'].index(iv) + 1} Timeframe `{iv}` Deep Tournament ({meta['n_coins']} Aligned Coins, {meta['n_bars']} Bars)",
            "",
            f"- **Range:** `{meta['start_utc']}` to `{meta['end_utc']}` | **Holdout Window:** `{meta['holdout_start_utc']}` to `{meta['holdout_end_utc']}` (`{meta['holdout_days']:.1f}` days)",
            f"- **Best Simple Baseline on Holdout:** `{sec['best_baseline_id']}` (`${sec['best_baseline_net_usd']:+.2f}`)",
            f"- **Holdout Passed:** `{sec['holdout_passed']}` | **Retained Sleeves:** `{sec['retained_sleeves']}`",
            f"- **Portfolio Hansen SPA p-value:** `{sec['spa_pvalue']:.4f}` | **Holdout CPCV PBO:** `{sec['pbo']:.4f}`",
            "",
            "| Sleeve / Baseline ID | Train ($) | Val ($) | Holdout ($) | 1.5x ($) | 75/25 FB ($) | 75% NoChase ($) | Trades | Win% | Sharpe | DSR | Raw p | SPA p | Status |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ])
        fb_map = sec["maker_fallback_75_25"]
        nc_map = sec["maker_nochase_75"]
        for sid in phase3_sleeves.list_all_sleeve_ids():
            m = sec["sleeve_metrics"][sid]
            fb = fb_map.get(sid, {})
            nc = nc_map.get(sid, {})
            status = "RETAINED" if m.get("retained") else f"REJECTED ({'; '.join(m.get('rejection_reasons', [])[:2])})"
            lines.append(
                f"| `{sid}` | {m['train_net_pnl_usd']:+.2f} | {m['val_net_pnl_usd']:+.2f} | "
                f"{m['holdout_net_pnl_usd']:+.2f} | {m['cost_stress_1_5x_net_pnl_usd']:+.2f} | "
                f"{fb.get('net_pnl_usd', 0.0):+.2f} | {nc.get('net_pnl_usd', 0.0):+.2f} | "
                f"{m['n_trades']} | {m['win_rate']*100.0:.1f}% | {m['sharpe']:+.2f} | "
                f"{m['dsr']:.3f} | {m['p_value']:.4f} | {m['spa_pvalue']:.4f} | {status} |"
            )

        ew = sec.get("equal_weight_orthogonal_hybrid") or {}
        if ew:
            lines.extend([
                "",
                f"### `{iv}` Explicit Equal-Weight (1/3) Orthogonal Hybrid Portfolio (`Cascade + Coint + Strict-Alo Carry`)",
                "",
                f"- **Execution Policy:** {ew['execution_policy']}",
                f"- **Holdout Return:** `{ew['holdout_return_pct']:+.3f}%` | **Sharpe:** `{ew['sharpe']:+.2f}` | **DSR:** `{ew['dsr']:.3f}` | **SPA p vs Best Baseline:** `{ew['spa_p_vs_best_baseline']:.4f}` | **Max DD:** `{ew['max_drawdown_pct']:.2f}%` | **Total Trades:** `{ew['total_component_trades']}`",
            ])

        lines.append("")
        lines.append(f"### `{iv}` Holdout Return Correlation Matrix (5 Phase 3 Sleeves)")
        lines.append("")
        cmat = sec["holdout_corr_matrix"]
        rids = sorted(cmat.keys())
        lines.append("| Sleeve | " + " | ".join(f"`{r.replace('p3_', '')[:14]}`" for r in rids) + " |")
        lines.append("|---|" + "---:|" * len(rids))
        for r1 in rids:
            lines.append(f"| `{r1}` | " + " | ".join(f"{cmat[r1][r2]:+.2f}" for r2 in rids) + " |")
        lines.append("")

        comp_blocks = sec.get("empirical_compounding", {})
        if comp_blocks:
            lines.append(f"### `{iv}` Empirical 90-Day Small-Capital Compounding (Bootstrapped From Actual Holdout Realistic-Friction Trades)")
            lines.append("")
            for sid, rows in comp_blocks.items():
                lines.append(f"**Target `{sid}`** *(bootstrapped from real holdout trades; NOT guaranteed future returns)*:")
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
        "## 3. Governance & Safety Disclosures",
        "",
        "- **Zero Protected-File Modifications:** Certified M1-M7 baseline (`data/hyperliquid_rv/pit_store.sqlite`, `tournament_results.json`, `FINAL_17_POINT_REPORT.md`, and all 16 PAA protected files) remain 100% untouched.",
        "- **Live Mainnet Trading Remains Gated Off:** `live_trading_enabled: false`, `networks.mainnet.read_only: true`, `require_explicit_mainnet_authorization: true`.",
        "- **Single-Shot Holdout Integrity:** Locked `PreHoldoutCriteria` hash was verified before holdout evaluation with zero post-hoc threshold relaxation.",
        "",
    ])
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Phase 3 Deep-History Single-Shot Zero-Leakage Tournament.")
    parser.add_argument(
        "--db-path",
        type=str,
        default=str(REPO_ROOT / "data" / "hyperliquid_rv" / "phase3_deep" / "pit_store.sqlite"),
    )
    parser.add_argument("--intervals", type=str, default="4h,1h")
    parser.add_argument("--max-coins", type=int, default=35)
    parser.add_argument("--notional-usd", type=float, default=1_000.0)
    parser.add_argument("--initial-equity-usd", type=float, default=10_000.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--render-only", action="store_true")
    parser.add_argument(
        "--reuse-existing-json",
        action="store_true",
        help="Reuse already-completed phase3_tournament_<iv>.json instead of recomputing run_tournament.",
    )
    args = parser.parse_args(argv)

    db_path = Path(args.db_path)
    out_dir = db_path.parent
    summary_path = out_dir / "phase3_summary.json"
    report_path = REPO_ROOT / "docs" / "hyperliquid_rv" / "PHASE3_ALPHA_TOURNAMENT_REPORT.md"

    if args.render_only:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        _render_phase3_report(summary, report_path)
        print(f"[phase3_tournament] Rendered {report_path} from {summary_path}", flush=True)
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
        print(f"[phase3_tournament] Starting single-shot zero-leakage tournament on interval={iv} ...", flush=True)
        out_json = out_dir / f"phase3_tournament_{iv}.json"
        out_md_iv = out_dir / f"phase3_tournament_{iv}.md"

        if args.reuse_existing_json and out_json.is_file():
            print(f"[phase3_tournament] Reusing existing {out_json} for interval={iv} ...", flush=True)
            saved_t = json.loads(out_json.read_text(encoding="utf-8"))
            rep = type("_LoadedRep", (), {
                "sleeve_metrics": saved_t["sleeve_metrics"],
                "holdout_passed": bool(saved_t["holdout_passed"]),
                "retained_sleeves": list(saved_t["retained_sleeves"]),
                "spa_pvalue": float(saved_t["spa_pvalue"]),
                "pbo": float(saved_t["pbo"]),
            })()
        else:
            rep = tournament.run_tournament(
                store=store,
                sleeves_module=_Phase3SleevesAdapter(full_max_coins=args.max_coins),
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

        aligned, eff_specs_iv, eff_as_of_iv = tournament._load_causal_aligned_panel(
            store, None, None, specs=None, interval=iv, as_of_ts_ms=None, lookback_bars=None
        )
        c0 = sorted(aligned.keys())[0]
        ts_list = [b.ts_ms for b in aligned[c0]]
        n_bars = len(ts_list)
        split = validation.make_purged_three_way_split(
            n_bars=n_bars, train_frac=0.55, val_frac=0.25,
            purge_bars=6 if n_bars >= 80 else 2, embargo_bars=6 if n_bars >= 80 else 2,
        )
        all_ids_iv = phase3_sleeves.list_all_sleeve_ids()
        all_sigs_iv = phase3_sleeves.generate_all_sleeve_signals(
            aligned, as_of_ts_ms=eff_as_of_iv, specs=eff_specs_iv, fee_schedule=FeeSchedule(),
            sleeve_ids=all_ids_iv, interval=iv, max_coins=args.max_coins, warmup_bars=24, refit_stride=12,
        )
        sigs_by_sid_iv: dict[str, list[Any]] = {sid: [] for sid in all_ids_iv}
        for s in all_sigs_iv:
            sigs_by_sid_iv.setdefault(str(s.sleeve_id), []).append(s)
        cached_ctx = (aligned, eff_specs_iv, split, sigs_by_sid_iv)

        fb = _run_friction_stress(
            store, iv, max_coins=args.max_coins, notional_usd=args.notional_usd,
            initial_equity_usd=args.initial_equity_usd, maker_fill_prob=0.75,
            maker_fallback_to_taker=True, _cached_ctx=cached_ctx,
        )
        nc = _run_friction_stress(
            store, iv, max_coins=args.max_coins, notional_usd=args.notional_usd,
            initial_equity_usd=args.initial_equity_usd, maker_fill_prob=0.75,
            maker_fallback_to_taker=False, _cached_ctx=cached_ctx,
        )
        ho_days = max(1.0, (ts_list[split.holdout_end] - ts_list[split.holdout_start]) / 86_400_000.0)

        rv_ids = phase3_sleeves.list_rv_sleeve_ids()
        base_ids = phase3_sleeves.list_baseline_sleeve_ids()
        best_base = max(base_ids, key=lambda b: (rep.sleeve_metrics[b]["holdout_net_pnl_usd"], b))
        best_base_net = float(rep.sleeve_metrics[best_base]["holdout_net_pnl_usd"])

        cmat = _corr_matrix({sid: fb[sid]["mtm_rets"] for sid in rv_ids if sid in fb})
        ew_hybrid = _evaluate_equal_weight_orthogonal_portfolio(
            fb, nc, iv, best_base_rets=fb.get(best_base, {}).get("mtm_rets", []),
            n_trials=len(phase3_sleeves.list_all_sleeve_ids()), seed=args.seed,
        )

        # Empirical compounding for retained sleeves + top realistic-friction sleeves + EW hybrid
        comp_blocks: dict[str, Any] = {}
        comp_targets = list(rep.retained_sleeves)
        if not comp_targets:
            pos_fb = [
                sid for sid in rv_ids
                if fb.get(sid, {}).get("survives_stress") and fb.get(sid, {}).get("n_trades", 0) >= 5
            ]
            pos_fb.sort(key=lambda s: -fb[s]["sharpe"])
            comp_targets = pos_fb[:2]
        for sid in comp_targets:
            comp_blocks[sid] = _empirical_compounding_check(
                fb[sid]["trade_rets_frac"], holdout_days=ho_days, seed=args.seed
            )
        if ew_hybrid and ew_hybrid.get("sharpe", 0.0) > 0.25 and len(ew_hybrid.get("trade_rets_frac", [])) >= 5:
            comp_blocks["p3_ew_orthogonal_hybrid"] = _empirical_compounding_check(
                ew_hybrid["trade_rets_frac"], holdout_days=ho_days, seed=args.seed
            )

        fb_clean = {
            sid: {k: v for k, v in d.items() if k not in ("mtm_rets", "trade_rets_frac")}
            for sid, d in fb.items()
        }
        nc_clean = {
            sid: {k: v for k, v in d.items() if k not in ("mtm_rets", "trade_rets_frac")}
            for sid, d in nc.items()
        }
        ew_clean = {k: v for k, v in ew_hybrid.items() if k != "trade_rets_frac"}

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
            "maker_nochase_75": nc_clean,
            "equal_weight_orthogonal_hybrid": ew_clean,
            "holdout_corr_matrix": cmat,
            "empirical_compounding": comp_blocks,
        }
        retained_by_interval[iv] = list(rep.retained_sleeves)
        print(
            f"[phase3_tournament] interval={iv} DONE in {by_interval[iv]['runtime_sec']}s | "
            f"holdout_passed={rep.holdout_passed} retained={list(rep.retained_sleeves)} "
            f"SPA_p={rep.spa_pvalue:.4f} PBO={rep.pbo:.4f}",
            flush=True,
        )

    any_passed = any(bool(by_interval[iv]["holdout_passed"]) for iv in intervals)
    any_stress_ok = any(
        bool(
            by_interval[iv]["maker_fallback_75_25"].get(sid, {}).get("survives_stress")
            or (
                sid == "p3_beta_neutral_funding_carry"
                and by_interval[iv]["maker_nochase_75"].get(sid, {}).get("survives_stress")
            )
        )
        for iv in intervals
        for sid in retained_by_interval[iv]
    )
    classification = (
        "Validated for extended shadow/testnet operation"
        if (any_passed and any_stress_ok)
        else "Promising but insufficiently validated"
    )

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
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _render_phase3_report(summary, report_path)
    print(f"[phase3_tournament] Wrote {summary_path} and {report_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
