"""Phase 4 Single-Shot Zero-Leakage Tournament for the High-Velocity 3-Sleeve Profit Engine.

Evaluates the 4 Phase 4 sleeves + 4 canonical baselines on 1h (and optional 4h) under the
EXACT locked PreHoldoutCriteria (SHA-256 3aa9e603..., ZERO relaxation), plus:
  - 75% Alo / 25% Ioc AND 90% Alo / 10% Ioc realistic friction stress
  - Exact 183-day Full-Sample + Holdout Daily/Monthly/90d Compounding & Kelly Leverage Curve
  - Pairwise holdout correlation matrix across the 3 orthogonal sub-sleeves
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
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.hyperliquid_rv.run_phase2_tournament import (
    FastAlignedBacktestProxy,
    _corr_matrix,
    _fmt_ts_utc,
)
from src.hyperliquid_rv.data.pit_store import PitStore
from src.hyperliquid_rv.exchange.specs import FeeSchedule
from src.hyperliquid_rv.research import backtest_sim, phase4_super_sleeves, tournament, validation

_FAST_BT = FastAlignedBacktestProxy()


class _Phase4Adapter:
    def __init__(self, full_max_coins: int = 35) -> None:
        self._full_max_coins = int(full_max_coins)

    def __getattr__(self, name: str) -> Any:
        return getattr(phase4_super_sleeves, name)

    def generate_sleeve_signals(self, *args: Any, **kwargs: Any) -> list[Any]:
        kwargs["max_coins"] = self._full_max_coins
        return phase4_super_sleeves.generate_sleeve_signals(*args, **kwargs)

    def generate_all_sleeve_signals(self, *args: Any, **kwargs: Any) -> list[Any]:
        kwargs["max_coins"] = self._full_max_coins
        return phase4_super_sleeves.generate_all_sleeve_signals(*args, **kwargs)


def _compute_leverage_compounding_table(
    mtm_rets_10pct_slot: Sequence[float],
    days: float,
    *,
    slot_fracs: Sequence[float] = (0.25, 0.40, 0.55, 0.75, 1.00),
    avg_concurrent_slots: float = 3.5,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Evaluate realized + Monte Carlo 90-day daily/monthly compounding across slot sizes.

    Note: ``mtm_rets_10pct_slot`` is the bar-by-bar return when each slot deploys $1,000 on
    $10,000 equity (10% of equity per slot). Scaling by ``slot_frac / 0.10`` scales each
    slot to ``slot_frac`` of equity.
    """
    n_bars = len(mtm_rets_10pct_slot)
    if n_bars < 24 or days <= 0.0:
        return []
    bars_per_day = n_bars / days
    bars_90d = max(24, int(round(bars_per_day * 90.0)))
    block_len = max(4, int(round(bars_per_day)))  # 24h block bootstrap preserves intraday correlation!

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
            "approx_avg_gross_lev": round(sf * avg_concurrent_slots, 2),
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


def _render_report(summary: dict[str, Any], out_md: Path) -> None:
    lines = [
        "# Hyperliquid Relative-Value — Phase 4 High-Velocity 3-Sleeve Profit Engine Report",
        "",
        f"**Report Date:** `{summary['completed_at_utc']}`  ",
        f"**Data Store:** `{summary['db_path']}`  ",
        f"**Locked Criteria Hash (`PreHoldoutCriteria`):** `{summary['pre_holdout_criteria_hash']}` (ZERO relaxation)  ",
        "",
        "## 1. Executive Summary & Overall Verdict",
        "",
        f"- **Holdout Passed (`1h`):** `{summary['holdout_passed']}`",
        f"- **Retained Sleeves (`1h`):** `{summary['retained_sleeves']}`",
        f"- **Portfolio Hansen SPA p-value:** `{summary['spa_pvalue']:.4f}` | **Holdout CPCV PBO:** `{summary['pbo']:.4f}`",
        f"- **Updated Classification:** **`{summary['viability_classification']}`**",
        "",
        "## 2. Single-Shot Sealed Holdout Tournament (`1h`, 61 Coins, 4,377 Bars, `36.0d` Holdout)",
        "",
        "| Sleeve / Baseline ID | Train ($) | Val ($) | Holdout ($) | 1.5x ($) | 90/10 FB ($) | 75/25 FB ($) | Trades | Win% | Sharpe | DSR | Raw p | SPA p | Status |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for sid in phase4_super_sleeves.list_all_sleeve_ids():
        m = summary["sleeve_metrics"][sid]
        fb90 = summary["friction_90_10"].get(sid, {})
        fb75 = summary["friction_75_25"].get(sid, {})
        status = "RETAINED" if m.get("retained") else f"REJECTED ({'; '.join(m.get('rejection_reasons', [])[:2])})"
        lines.append(
            f"| `{sid}` | {m['train_net_pnl_usd']:+.2f} | {m['val_net_pnl_usd']:+.2f} | "
            f"{m['holdout_net_pnl_usd']:+.2f} | {m['cost_stress_1_5x_net_pnl_usd']:+.2f} | "
            f"{fb90.get('net_pnl_usd', 0.0):+.2f} | {fb75.get('net_pnl_usd', 0.0):+.2f} | "
            f"{m['n_trades']} | {m['win_rate']*100.0:.1f}% | {m['sharpe']:+.2f} | "
            f"{m['dsr']:.3f} | {m['p_value']:.4f} | {m['spa_pvalue']:.4f} | {status} |"
        )

    lines.extend(["", "## 3. Holdout Return Correlation Matrix (4 Phase 4 Sleeves)", ""])
    cmat = summary["holdout_corr_matrix"]
    rids = sorted(cmat.keys())
    lines.append("| Sleeve | " + " | ".join(f"`{r.replace('p4_', '')[:14]}`" for r in rids) + " |")
    lines.append("|---|" + "---:|" * len(rids))
    for r1 in rids:
        lines.append(f"| `{r1}` | " + " | ".join(f"{cmat[r1][r2]:+.2f}" for r2 in rids) + " |")

    for block_title, key in (
        ("Full 182.3-Day Realistic `75% Alo / 25% Ioc` Compounding (`p4_super_velocity_engine`)", "compounding_full_183d_75_25"),
        ("Full 182.3-Day Realistic `90% Alo / 10% Ioc` Compounding (`p4_super_velocity_engine`)", "compounding_full_183d_90_10"),
        ("Full 182.3-Day `100% Alo` Maker Compounding (`p4_super_velocity_engine`)", "compounding_full_183d_100_alo"),
    ):
        rows = summary.get(key) or []
        if rows:
            lines.extend([
                "",
                f"## 4. {block_title}",
                "",
                "| Slot Size (% Eq) | Avg Gross Lev | Daily ROI | Monthly ROI | Hist Max DD | 90d Med ROI | 90d P10..P90 | MC P95 DD | P(>=50% Ruin) |",
                "|---:|---:|---:|---:|---:|---:|---|---:|---:|",
            ])
            for r in rows:
                lines.append(
                    f"| {r['slot_pct_equity']:.0f}% | {r['approx_avg_gross_lev']:.2f}x | "
                    f"{r['realized_daily_pct']:+.3f}%/d | {r['realized_monthly_pct']:+.1f}%/mo | "
                    f"{r['realized_max_dd_pct']:.1f}% | {r['mc_90d_med_roi_pct']:+.1f}% | "
                    f"[{r['mc_90d_p10_roi_pct']:+.1f}%, {r['mc_90d_p90_roi_pct']:+.1f}%] | "
                    f"{r['mc_p95_max_dd_pct']:.1f}% | {r['ruin_50pct_prob_pct']:.1f}% |"
                )

    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Phase 4 High-Velocity 3-Sleeve Zero-Leakage Tournament.")
    parser.add_argument(
        "--db-path",
        type=str,
        default=str(REPO_ROOT / "data" / "hyperliquid_rv" / "phase4_high_velocity" / "pit_store.sqlite"),
    )
    parser.add_argument("--max-coins", type=int, default=35)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)

    db_path = Path(args.db_path)
    out_dir = db_path.parent
    store = PitStore(db_path)
    locked_criteria = validation.default_pre_holdout_criteria()
    locked_hash = validation.lock_pre_holdout_criteria(locked_criteria)

    t0 = time.monotonic()
    print("[phase4_tournament] Starting single-shot zero-leakage 1h tournament ...", flush=True)
    rep = tournament.run_tournament(
        store=store,
        sleeves_module=_Phase4Adapter(full_max_coins=args.max_coins),
        backtest_module=_FAST_BT,
        interval="1h",
        max_coins=10,
        max_pairs=3,
        warmup_bars=24,
        refit_stride=12,
        notional_usd=1_000.0,
        initial_equity_usd=10_000.0,
        order_type="Alo",
        delay_bars=1,
        criteria=locked_criteria,
        seed=args.seed,
        output_json=out_dir / "phase4_tournament_1h.json",
        output_report=out_dir / "phase4_tournament_1h.md",
    )

    # Run 90/10 & 75/25 holdout stress + full 183-day compounding tables
    aligned, eff_specs, eff_as_of = tournament._load_causal_aligned_panel(
        store, None, None, specs=None, interval="1h", as_of_ts_ms=None, lookback_bars=None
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

    all_ids = phase4_super_sleeves.list_all_sleeve_ids()
    all_sigs = phase4_super_sleeves.generate_all_sleeve_signals(
        aligned, as_of_ts_ms=eff_as_of, specs=eff_specs, fee_schedule=FeeSchedule(),
        sleeve_ids=all_ids, interval="1h", max_coins=args.max_coins, warmup_bars=24, refit_stride=12,
    )
    sigs_by_sid: dict[str, list[Any]] = {sid: [] for sid in all_ids}
    for s in all_sigs:
        sigs_by_sid.setdefault(str(s.sleeve_id), []).append(s)

    def _eval_ho(fill_prob: float) -> tuple[dict[str, dict[str, Any]], dict[str, list[float]]]:
        cfg = backtest_sim.BacktestConfig(
            delay_bars=1, default_order_type="Alo", maker_fill_prob=fill_prob,
            maker_fallback_to_taker=(fill_prob < 1.0), force_taker_on_stop=True,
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
            sr = validation._annualized_sharpe(rets, periods_per_year=8760.0)
            net = math.fsum(t.net_pnl_usd for t in tr)
            res_m[sid] = {
                "n_trades": len(tr),
                "net_pnl_usd": round(net, 4),
                "gross_pnl_usd": round(math.fsum(t.gross_pnl_usd for t in tr), 4),
                "fee_usd": round(math.fsum(t.fee_usd for t in tr), 4),
                "funding_usd": round(math.fsum(t.funding_usd for t in tr), 4),
                "slippage_usd": round(math.fsum(t.slippage_usd for t in tr), 4),
                "sharpe": round(sr, 4),
                "survives_stress": bool(net > 0.0 and sr > 0.25),
            }
            rets_m[sid] = rets
        return res_m, rets_m

    fb90, _ = _eval_ho(0.90)
    fb75, ho_rets_75 = _eval_ho(0.75)

    rv_ids = phase4_super_sleeves.list_rv_sleeve_ids()
    cmat = _corr_matrix({sid: ho_rets_75[sid] for sid in rv_ids if sid in ho_rets_75})

    # Full 183-day compounding tables for p4_super_velocity_engine under 75/25, 90/10, and 100% Alo
    sup_sigs = sigs_by_sid["p4_super_velocity_engine"]
    comp_tables: dict[str, list[dict[str, Any]]] = {}
    full_stats: dict[str, dict[str, Any]] = {}
    for label, fp in (("75_25", 0.75), ("90_10", 0.90), ("100_alo", 1.0)):
        cfg = backtest_sim.BacktestConfig(
            delay_bars=1, default_order_type="Alo", maker_fill_prob=fp,
            maker_fallback_to_taker=(fp < 1.0), force_taker_on_stop=True,
        )
        tr_all = _FAST_BT.simulate_signals_backtest(
            aligned, sup_sigs, specs=eff_specs, fee_schedule=FeeSchedule(),
            notional_usd=1_000.0, initial_equity_usd=10_000.0, config=cfg,
        )
        rets_all = tournament._records_to_mtm_returns(
            aligned, sup_sigs, tr_all, initial_equity_usd=10_000.0, notional_usd=1_000.0, delay_bars=1
        )
        sr_all = validation._annualized_sharpe(rets_all, periods_per_year=8760.0)
        full_stats[label] = {
            "days": round(full_days, 1),
            "n_trades": len(tr_all),
            "trades_per_day": round(len(tr_all) / full_days, 2),
            "net_pnl_usd_1k_slot": round(math.fsum(t.net_pnl_usd for t in tr_all), 2),
            "sharpe_183d": round(sr_all, 3),
        }
        comp_tables[f"compounding_full_183d_{label}"] = _compute_leverage_compounding_table(
            rets_all, full_days, seed=args.seed
        )

    any_ok = bool(rep.holdout_passed) and any(
        bool(fb75.get(sid, {}).get("survives_stress")) for sid in rep.retained_sleeves
    )
    classification = (
        "Validated for extended shadow/testnet operation"
        if any_ok
        else "Promising but insufficiently validated"
    )

    summary = {
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "runtime_sec": round(time.monotonic() - t0, 2),
        "db_path": str(db_path),
        "pre_holdout_criteria_hash": locked_hash,
        "holdout_passed": bool(rep.holdout_passed),
        "retained_sleeves": list(rep.retained_sleeves),
        "spa_pvalue": round(float(rep.spa_pvalue), 6),
        "pbo": round(float(rep.pbo), 6),
        "viability_classification": classification,
        "sleeve_metrics": rep.sleeve_metrics,
        "friction_90_10": fb90,
        "friction_75_25": fb75,
        "holdout_corr_matrix": cmat,
        "full_183d_super_engine_stats": full_stats,
        **comp_tables,
    }
    summary_path = out_dir / "phase4_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    report_path = REPO_ROOT / "docs" / "hyperliquid_rv" / "PHASE4_HIGH_VELOCITY_REPORT.md"
    _render_report(summary, report_path)
    print(
        f"[phase4_tournament] DONE in {summary['runtime_sec']}s | holdout_passed={rep.holdout_passed} "
        f"retained={list(rep.retained_sleeves)} SPA_p={rep.spa_pvalue:.4f} PBO={rep.pbo:.4f}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
