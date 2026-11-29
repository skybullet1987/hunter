"""Phase 6 Single-Shot Zero-Leakage Sealed Holdout Tournament (1h + 2-Year 4h).

Evaluates the 4 frozen Phase 6 sleeves + 4 canonical baselines under the EXACT locked
``PreHoldoutCriteria`` (SHA-256 ``3aa9e603...``, ZERO relaxation) on:
  1. ``1h`` (61 coins, 4,377 bars, 36.0d sealed Holdout)
  2. 2-year ``4h`` (31 coins, 4,301 bars, 141.3d sealed Holdout)

Plus realistic maker/taker friction stress (100% Alo, 90/10 Alo/Ioc, 75/25 Alo/Ioc),
pairwise Holdout return correlation matrix, and full-sample leveraged Kelly compounding tables.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import random
import sys
import time
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.hyperliquid_rv.run_phase2_tournament import (
    FastAlignedBacktestProxy,
    _corr_matrix,
)
from src.hyperliquid_rv.data.pit_store import PitStore
from src.hyperliquid_rv.exchange.specs import FeeSchedule
from src.hyperliquid_rv.research import backtest_sim, phase6_profit_sleeves, tournament, validation

_FAST_BT = FastAlignedBacktestProxy()


class _Phase6Adapter:
    def __init__(self, full_max_coins: int = 35) -> None:
        self._full_max_coins = int(full_max_coins)

    def __getattr__(self, name: str) -> Any:
        return getattr(phase6_profit_sleeves, name)

    def generate_sleeve_signals(self, *args: Any, **kwargs: Any) -> list[Any]:
        kwargs["max_coins"] = self._full_max_coins
        return phase6_profit_sleeves.generate_sleeve_signals(*args, **kwargs)

    def generate_all_sleeve_signals(self, *args: Any, **kwargs: Any) -> list[Any]:
        kwargs["max_coins"] = self._full_max_coins
        return phase6_profit_sleeves.generate_all_sleeve_signals(*args, **kwargs)


def _compute_leverage_compounding_table(
    mtm_rets_10pct_slot: Sequence[float],
    days: float,
    *,
    slot_fracs: Sequence[float] = (0.50, 0.75, 1.00, 1.25, 1.50, 2.00),
    avg_concurrent_slots: float = 1.0,
    max_slots: int = 6,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Evaluate realized + 24h block-bootstrap Monte Carlo 90-day compounding across slot sizes."""
    n_bars = len(mtm_rets_10pct_slot)
    if n_bars < 24 or days <= 0.0:
        return []
    bars_per_day = n_bars / days
    bars_90d = max(24, int(round(bars_per_day * 90.0)))
    block_len = max(4, int(round(bars_per_day)))

    rows = []
    for sf in slot_fracs:
        mult = float(sf) / 0.10
        eq, pk, mdd = 1.0, 1.0, 0.0
        for r in mtm_rets_10pct_slot:
            eq *= max(0.0, 1.0 + mult * r)
            if eq > pk:
                pk = eq
            dd = (pk - eq) / max(1e-12, pk)
            if dd > mdd:
                mdd = dd
        daily_pct = (eq ** (1.0 / days) - 1.0) * 100.0 if eq > 0.0 else -100.0
        monthly_pct = ((1.0 + daily_pct / 100.0) ** 30.0 - 1.0) * 100.0

        rng = random.Random(seed + int(sf * 1000))
        ends, dds, ruins = [], [], 0
        n_paths = 500
        for _ in range(n_paths):
            e, p, md = 1.0, 1.0, 0.0
            ruined = False
            b_cnt = 0
            while b_cnt < bars_90d:
                start = rng.randrange(max(1, n_bars - block_len + 1))
                for u in range(start, min(n_bars, start + block_len)):
                    if b_cnt >= bars_90d:
                        break
                    e *= max(0.0, 1.0 + mult * mtm_rets_10pct_slot[u])
                    if e <= 0.50:
                        ruined = True
                    if e > p:
                        p = e
                    d = (p - e) / max(1e-12, p)
                    if d > md:
                        md = d
                    b_cnt += 1
            ends.append(e)
            dds.append(md * 100.0)
            if ruined:
                ruins += 1
        ends.sort()
        dds.sort()
        rows.append({
            "slot_pct_equity": round(sf * 100.0, 1),
            "max_gross_lev": round(sf * max_slots, 2),
            "avg_gross_lev": round(sf * avg_concurrent_slots, 2),
            "realized_daily_pct": round(daily_pct, 3),
            "realized_monthly_pct": round(monthly_pct, 2),
            "realized_max_dd_pct": round(mdd * 100.0, 2),
            "mc_90d_med_roi_pct": round((ends[n_paths // 2] - 1.0) * 100.0, 1),
            "mc_90d_p10_roi_pct": round((ends[n_paths // 10] - 1.0) * 100.0, 1),
            "mc_90d_p90_roi_pct": round((ends[9 * n_paths // 10] - 1.0) * 100.0, 1),
            "mc_p95_max_dd_pct": round(dds[int(0.95 * n_paths)], 1),
            "ruin_50pct_prob_pct": round((ruins / float(n_paths)) * 100.0, 1),
        })
    return rows


def _run_interval_suite(
    store: PitStore,
    *,
    interval: str,
    ppy: float,
    max_coins: int,
    locked_criteria: validation.PreHoldoutCriteria,
    out_dir: Path,
    seed: int,
) -> dict[str, Any]:
    print(f"[phase6_tournament] Running single-shot zero-leakage {interval} tournament ...", flush=True)
    rep = tournament.run_tournament(
        store=store,
        sleeves_module=_Phase6Adapter(full_max_coins=max_coins),
        backtest_module=_FAST_BT,
        interval=interval,
        max_coins=10,
        max_pairs=3,
        warmup_bars=24,
        refit_stride=12,
        notional_usd=1_000.0,
        initial_equity_usd=10_000.0,
        order_type="Alo",
        delay_bars=1,
        criteria=locked_criteria,
        seed=seed,
        output_json=out_dir / f"phase6_tournament_{interval}.json",
        output_report=out_dir / f"phase6_tournament_{interval}.md",
    )

    aligned, eff_specs, eff_as_of = tournament._load_causal_aligned_panel(
        store, None, None, specs=None, interval=interval, as_of_ts_ms=None, lookback_bars=None
    )
    coins = sorted(aligned.keys())
    ts_list = [b.ts_ms for b in aligned[coins[0]]]
    n_bars = len(ts_list)
    full_days = max(1.0, (ts_list[-1] - ts_list[0]) / 86_400_000.0)
    split = validation.make_purged_three_way_split(
        n_bars=n_bars, train_frac=0.55, val_frac=0.25, purge_bars=6, embargo_bars=6
    )
    ho_panel = {c: aligned[c][split.holdout_start : split.holdout_end + 1] for c in coins}
    ho_t0, ho_t1 = ts_list[split.holdout_start], ts_list[split.holdout_end]
    ho_days = max(1.0, (ho_t1 - ho_t0) / 86_400_000.0)

    all_ids = phase6_profit_sleeves.list_all_sleeve_ids()
    all_sigs = phase6_profit_sleeves.generate_all_sleeve_signals(
        aligned, as_of_ts_ms=eff_as_of, specs=eff_specs, fee_schedule=FeeSchedule(),
        sleeve_ids=all_ids, interval=interval, max_coins=max_coins, warmup_bars=24, refit_stride=12,
    )
    sigs_by_sid: dict[str, list[Any]] = {sid: [] for sid in all_ids}
    for s in all_sigs:
        sigs_by_sid.setdefault(str(s.sleeve_id), []).append(s)

    def _eval_ho(fill_prob: float) -> tuple[dict[str, dict[str, Any]], dict[str, list[float]]]:
        cfg = backtest_sim.BacktestConfig(
            delay_bars=1, default_order_type="Alo", maker_fill_prob=fill_prob,
            maker_fallback_to_taker=(fill_prob < 1.0), force_taker_on_stop=False,
        )
        res_m: dict[str, dict[str, Any]] = {}
        rets_m: dict[str, list[float]] = {}
        for sid in all_ids:
            hs = [s for s in sigs_by_sid.get(sid, ()) if ho_t0 <= int(s.ts_ms) <= ho_t1]
            tr = _FAST_BT.simulate_signals_backtest(
                ho_panel, hs, specs=eff_specs, fee_schedule=FeeSchedule(),
                notional_usd=1_000.0, initial_equity_usd=10_000.0, config=cfg,
            )
            rets = tournament._records_to_mtm_returns(
                ho_panel, hs, tr, initial_equity_usd=10_000.0, notional_usd=1_000.0, delay_bars=1
            )
            sr = validation._annualized_sharpe(rets, periods_per_year=ppy)
            net = math.fsum(t.net_pnl_usd for t in tr)
            res_m[sid] = {
                "n_trades": len(tr),
                "net_pnl_usd": round(net, 4),
                "gross_pnl_usd": round(math.fsum(t.gross_pnl_usd for t in tr), 4),
                "fee_usd": round(math.fsum(t.fee_usd for t in tr), 4),
                "funding_usd": round(math.fsum(t.funding_usd for t in tr), 4),
                "sharpe": round(sr, 4),
                "survives_stress": bool(net > 0.0 and sr > 0.25),
            }
            rets_m[sid] = rets
        return res_m, rets_m

    fb100, _ = _eval_ho(1.00)
    fb90, ho_rets_90 = _eval_ho(0.90)
    fb75, _ = _eval_ho(0.75)

    rv_ids = phase6_profit_sleeves.list_rv_sleeve_ids()
    cmat = _corr_matrix({sid: ho_rets_90[sid] for sid in rv_ids if sid in ho_rets_90})

    # Full-sample realistic compounding for p6_dual_alpha_engine AND p6_short_squeeze_beta_carry AND p6_cascade_core
    comp_by_sleeve: dict[str, dict[str, Any]] = {}
    for target_sid, max_sl in (
        ("p6_dual_alpha_engine", 6),
        ("p6_short_squeeze_beta_carry", 3),
        ("p6_cascade_core", 3),
    ):
        tsigs = sigs_by_sid[target_sid]
        sl_block: dict[str, Any] = {}
        for lbl, fp in (("100_alo", 1.0), ("90_10", 0.90), ("75_25", 0.75)):
            cfg = backtest_sim.BacktestConfig(
                delay_bars=1, default_order_type="Alo", maker_fill_prob=fp,
                maker_fallback_to_taker=(fp < 1.0), force_taker_on_stop=False,
            )
            tr_all = _FAST_BT.simulate_signals_backtest(
                aligned, tsigs, specs=eff_specs, fee_schedule=FeeSchedule(),
                notional_usd=1_000.0, initial_equity_usd=10_000.0, config=cfg,
            )
            rets_all = tournament._records_to_mtm_returns(
                aligned, tsigs, tr_all, initial_equity_usd=10_000.0, notional_usd=1_000.0, delay_bars=1
            )
            sr_all = validation._annualized_sharpe(rets_all, periods_per_year=ppy)
            avg_slots = math.fsum((t.exit_ts_ms - t.entry_ts_ms) / 3_600_000.0 for t in tr_all) / max(1.0, full_days * 24.0)
            sl_block[lbl] = {
                "days": round(full_days, 1),
                "n_trades": len(tr_all),
                "trades_per_day": round(len(tr_all) / full_days, 2),
                "avg_concurrent_slots": round(avg_slots, 2),
                "net_pnl_usd_1k_slot": round(math.fsum(t.net_pnl_usd for t in tr_all), 2),
                "funding_usd_1k_slot": round(math.fsum(t.funding_usd for t in tr_all), 2),
                "sharpe_full": round(sr_all, 3),
                "compounding": _compute_leverage_compounding_table(
                    rets_all, full_days,
                    slot_fracs=(0.50, 0.75, 1.00, 1.25, 1.50, 2.00),
                    avg_concurrent_slots=avg_slots,
                    max_slots=max_sl,
                    seed=seed,
                ),
            }
        comp_by_sleeve[target_sid] = sl_block

    return {
        "interval": interval,
        "n_coins": len(coins),
        "n_bars": n_bars,
        "full_days": round(full_days, 1),
        "holdout_days": round(ho_days, 1),
        "holdout_passed": bool(rep.holdout_passed),
        "retained_sleeves": list(rep.retained_sleeves),
        "spa_pvalue": round(float(rep.spa_pvalue), 6),
        "pbo": round(float(rep.pbo), 6),
        "sleeve_metrics": rep.sleeve_metrics,
        "friction_100_alo": fb100,
        "friction_90_10": fb90,
        "friction_75_25": fb75,
        "holdout_corr_matrix": cmat,
        "full_compounding": comp_by_sleeve,
    }


def _render_report(summary: dict[str, Any], out_md: Path) -> None:
    lines = [
        "# Hyperliquid Relative-Value — Phase 6 Dual-Alpha Profit-Maximization Tournament Report",
        "",
        f"**Report Date:** `{summary['completed_at_utc']}`  ",
        f"**Data Store:** `{summary['db_path']}`  ",
        f"**Locked Criteria Hash (`PreHoldoutCriteria`):** `{summary['pre_holdout_criteria_hash']}` (ZERO relaxation)  ",
        "",
    ]
    for iv in ("1h", "4h"):
        blk = summary["intervals"].get(iv)
        if not blk:
            continue
        lines.extend([
            f"## {iv.upper()} Sealed Holdout Tournament ({blk['n_coins']} Coins, {blk['n_bars']} Bars, `{blk['holdout_days']}d` Sealed Holdout)",
            "",
            f"- **Holdout Passed:** `{blk['holdout_passed']}` | **Retained Sleeves:** `{blk['retained_sleeves']}`",
            f"- **Hansen SPA p-value:** `{blk['spa_pvalue']:.4f}` | **Holdout CPCV PBO:** `{blk['pbo']:.4f}`",
            "",
            "| Sleeve / Baseline ID | Train ($) | Val ($) | Holdout ($) | 1.5x ($) | 100% Alo ($) | 90/10 ($) | 75/25 ($) | Trades | Win% | Sharpe | DSR | Raw p | SPA p | Status |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ])
        for sid in phase6_profit_sleeves.list_all_sleeve_ids():
            m = blk["sleeve_metrics"][sid]
            f100 = blk["friction_100_alo"].get(sid, {})
            f90 = blk["friction_90_10"].get(sid, {})
            f75 = blk["friction_75_25"].get(sid, {})
            status = "RETAINED" if m.get("retained") else f"REJECTED ({'; '.join(m.get('rejection_reasons', [])[:2])})"
            lines.append(
                f"| `{sid}` | {m['train_net_pnl_usd']:+.2f} | {m['val_net_pnl_usd']:+.2f} | "
                f"{m['holdout_net_pnl_usd']:+.2f} | {m['cost_stress_1_5x_net_pnl_usd']:+.2f} | "
                f"{f100.get('net_pnl_usd', 0.0):+.2f} | {f90.get('net_pnl_usd', 0.0):+.2f} | "
                f"{f75.get('net_pnl_usd', 0.0):+.2f} | {m['n_trades']} | {m['win_rate']*100.0:.1f}% | "
                f"{m['sharpe']:+.2f} | {m['dsr']:.3f} | {m['p_value']:.4f} | {m['spa_pvalue']:.4f} | {status} |"
            )

        cmat = blk["holdout_corr_matrix"]
        rids = sorted(cmat.keys())
        lines.extend([
            "",
            f"### {iv.upper()} Holdout Return Correlation Matrix",
            "",
            "| Sleeve | " + " | ".join(f"`{r}`" for r in rids) + " |",
            "|---|" + "---:|" * len(rids),
        ])
        for r1 in rids:
            lines.append(f"| `{r1}` | " + " | ".join(f"{cmat[r1][r2]:+.2f}" for r2 in rids) + " |")
        lines.append("")

        for target_sid in ("p6_dual_alpha_engine", "p6_short_squeeze_beta_carry", "p6_cascade_core"):
            sl_b = blk["full_compounding"].get(target_sid, {})
            b90 = sl_b.get("90_10")
            if not b90:
                continue
            lines.extend([
                f"### {iv.upper()} Full-Sample (`{b90['days']}d`) `90/10 Alo/Ioc` Compounding — `{target_sid}` "
                f"(`n={b90['n_trades']}`, `{b90['trades_per_day']}/d`, `avg_slots={b90['avg_concurrent_slots']}`, "
                f"`SR={b90['sharpe_full']:+.2f}`, `Fund=${b90['funding_usd_1k_slot']:+.2f}`)",
                "",
                "| Slot Size (% Eq) | Max / Avg Gross Lev | Daily ROI | Monthly ROI | Hist Max DD | 90d Med ROI | 90d P10..P90 | MC P95 DD | P(>=50% Ruin) |",
                "|---:|---|---:|---:|---:|---:|---|---:|---:|",
            ])
            for r in b90["compounding"]:
                lines.append(
                    f"| {r['slot_pct_equity']:.0f}% | {r['max_gross_lev']:.1f}x / {r['avg_gross_lev']:.2f}x | "
                    f"{r['realized_daily_pct']:+.3f}%/d | {r['realized_monthly_pct']:+.1f}%/mo | "
                    f"{r['realized_max_dd_pct']:.1f}% | {r['mc_90d_med_roi_pct']:+.1f}% | "
                    f"[{r['mc_90d_p10_roi_pct']:+.1f}%, {r['mc_90d_p90_roi_pct']:+.1f}%] | "
                    f"{r['mc_p95_max_dd_pct']:.1f}% | {r['ruin_50pct_prob_pct']:.1f}% |"
                )
            lines.append("")

    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Phase 6 Dual-Alpha Single-Shot Zero-Leakage Tournament.")
    parser.add_argument(
        "--db-path",
        type=str,
        default=str(REPO_ROOT / "data" / "hyperliquid_rv" / "phase3_deep" / "pit_store.sqlite"),
    )
    parser.add_argument("--max-coins", type=int, default=35)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)

    db_path = Path(args.db_path)
    out_dir = REPO_ROOT / "data" / "hyperliquid_rv" / "phase6_profit"
    out_dir.mkdir(parents=True, exist_ok=True)
    store = PitStore(db_path)
    locked_criteria = validation.default_pre_holdout_criteria()
    locked_hash = validation.lock_pre_holdout_criteria(locked_criteria)

    t0 = time.monotonic()
    intervals_out: dict[str, Any] = {}
    for iv, ppy in (("1h", 8760.0), ("4h", 2190.0)):
        intervals_out[iv] = _run_interval_suite(
            store,
            interval=iv,
            ppy=ppy,
            max_coins=args.max_coins,
            locked_criteria=locked_criteria,
            out_dir=out_dir,
            seed=args.seed,
        )

    summary = {
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "runtime_sec": round(time.monotonic() - t0, 2),
        "db_path": str(db_path),
        "pre_holdout_criteria_hash": locked_hash,
        "intervals": intervals_out,
    }
    out_json = out_dir / "phase6_summary.json"
    out_json.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    out_md = REPO_ROOT / "docs" / "hyperliquid_rv" / "PHASE6_PROFIT_MAXIMIZATION_REPORT.md"
    _render_report(summary, out_md)
    print(f"[phase6_tournament] DONE in {summary['runtime_sec']}s -> {out_md}", flush=True)
    for iv in ("1h", "4h"):
        b = intervals_out[iv]
        print(
            f"  [{iv}] holdout_passed={b['holdout_passed']} retained={b['retained_sleeves']} "
            f"SPA_p={b['spa_pvalue']:.4f} PBO={b['pbo']:.4f}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
