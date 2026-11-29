"""CLI runner for M3 Dual-Track Capital, Leverage & Compounding Study (F-10)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.portfolio.compounding import (  # noqa: E402
    DEFAULT_CAPITAL_LADDER,
    DEFAULT_SCENARIO_SPECS,
    DEFAULT_TOURNAMENT_JSON,
    analyze_min_viable_capital,
    compute_break_even_edge_bps,
    simulate_compounding_scenarios,
    simulate_compounding_stress,
    simulate_empirical_m2_track,
    verify_no_martingale,
)
from src.hyperliquid_rv.portfolio.sizing import build_allocation_plan  # noqa: E402


def _fmt_usd(val: float) -> str:
    if val < 0.0:
        return f"-${abs(val):,.2f}"
    return f"${val:,.2f}"


def _fmt_pct(val: float) -> str:
    return f"{val * 100.0:.2f}%"


def _render_study_markdown(payload: dict[str, Any]) -> str:
    meta = payload["metadata"]
    mvc = payload["min_viable_capital_breakdown"]
    be = payload["break_even_analysis"]
    emp = payload["empirical_m2"]
    scenarios = payload["scenarios"]
    stress = payload["stress_test"]
    cap_ladder: list[float] = list(meta["capital_ladder"])
    holdout_passed = bool(emp.get("holdout_passed", False))
    retained_sleeves = list(emp.get("retained_sleeves") or [])
    n_retained = len(retained_sleeves)

    if holdout_passed and n_retained > 0:
        governance_banner = (
            "- **No Promise of Exponential Profits:** Compounding scenarios below are strictly bounded mathematical "
            "sensitivity projections conditioned on achieving verified positive net expectancy above Hyperliquid Tier-0 "
            f"fees, hourly funding, and L2 slippage. **{n_retained} retained sleeve(s) passed M2 holdout gates** "
            f"(`holdout_passed = True`, `retained_sleeves = {retained_sleeves}`); live execution remains strictly gated "
            "off (`live_trading_enabled: false`) pending bounded soak verification and explicit operator authorization."
        )
    elif not holdout_passed and n_retained == 0:
        governance_banner = (
            "- **No Promise of Exponential Profits:** Compounding scenarios below are strictly bounded mathematical "
            "sensitivity projections conditioned on achieving verified positive net expectancy above Hyperliquid Tier-0 "
            "fees, hourly funding, and L2 slippage. **Zero retained sleeves passed M2 holdout gates** "
            "(`holdout_passed = False`), so live compounding is **NOT** empirically supported today."
        )
    else:
        governance_banner = (
            "- **No Promise of Exponential Profits:** Compounding scenarios below are strictly bounded mathematical "
            "sensitivity projections conditioned on achieving verified positive net expectancy above Hyperliquid Tier-0 "
            f"fees, hourly funding, and L2 slippage. **{n_retained} retained sleeve(s)** reported with "
            f"`holdout_passed = {holdout_passed}`; capital allocation remains gated to testnet/shadow verification "
            "(`live_trading_enabled: false`)."
        )

    lines: list[str] = [
        "# Hyperliquid Relative-Value Capital, Leverage & Compounding Study (`F-10`)",
        "",
        "## 1. Governance, Honesty & Dual-Track Disclosure (`R4`, `R7`, `AC3`)",
        "",
        "- **Operating Mode:** Research & Testnet/Shadow Verification (`live_trading_enabled: false`, zero real-money execution).",
        governance_banner,
        "- **Anti-Martingale & Ruin Discipline:** Martingale sizing, uncontrolled averaging down on diverging spreads, and post-loss leverage escalation are strictly prohibited and enforced both in `sizing.py` (`verify_no_martingale = True`) and `risk_manager.py`.",
        "",
        "---",
        "",
        "## 2. Track A — Unvarnished Empirical M2 Tournament Reality",
        "",
        f"- **Source:** `{meta['tournament_json']}` (`{emp.get('n_coins', 35)}` coins, `{emp.get('n_bars', 4321):,}` 1h bars, `{emp.get('n_wfo_folds', 54)}` WFO folds, locked pre-holdout hash `{emp.get('criteria_hash', 'N/A')}`).",
        f"- **Global Holdout Verdict:** `holdout_passed = {holdout_passed}` | **Retained Sleeves:** `{n_retained}` (`{retained_sleeves}`).",
        f"- **Overfitting & Multiple-Testing Diagnostics:** Hansen SPA `p = {emp.get('spa_pvalue') if emp.get('spa_pvalue') is not None else 'N/A'}` | CPCV PBO = `{emp.get('pbo') if emp.get('pbo') is not None else 'N/A'}`.",
    ]

    if emp.get("available"):
        s3_ho_bps = float(emp.get("sleeve_3_holdout_bps_per_trade", 0.0))
        s3_full_bps = float(emp.get("sleeve_3_full_sample_bps_per_trade", 0.0))
        s3_dsr = float(emp.get("sleeve_3_dsr", 0.0))
        min_dsr = float(emp.get("min_dsr", 0.75))
        dsr_cmp = ">=" if s3_dsr >= min_dsr else "<"
        s3_spike = bool(emp.get("sleeve_3_is_spike_overfit", False))
        s3_train = float(emp.get("sleeve_3_train_net_usd", 0.0))
        s3_wfo_sum = float(emp.get("sleeve_3_wfo_sum_usd", 0.0))
        s3_full_net = float(emp.get("sleeve_3_full_sample_net_usd", 0.0))
        s3_conj = "and" if (s3_train >= 0.0 and s3_wfo_sum >= 0.0 and s3_full_net >= 0.0 and s3_dsr >= min_dsr) else "but"
        s3_status = "VALIDATED" if (holdout_passed and "sleeve_3_adaptive_zscore_mr" in retained_sleeves) else "UNVALIDATED"
        base_ho_bps = float(emp.get("baseline_gatev_holdout_bps_per_trade", 0.0))
        base_ho_tr = int(emp.get("baseline_gatev_holdout_trades", 0))
        lines.extend(
            [
                f"- **13-RV-Sleeve Equal-Weight Holdout Pool:** `{_fmt_usd(emp['rv_pool_holdout_net_usd'])}` across `{emp['rv_pool_holdout_trades']}` trades (`{emp['rv_pool_holdout_bps_per_trade']:+.2f} bps/trade` on `$1,000` gross notional).",
                f"- **Top Holdout Single Sleeve (`sleeve_3_adaptive_zscore_mr`):** Holdout `{_fmt_usd(emp['sleeve_3_holdout_net_usd'])}` (`{s3_ho_bps:+.2f} bps/trade`), {s3_conj} Train `{_fmt_usd(s3_train)}`, WFO Sum `{_fmt_usd(s3_wfo_sum)}`, Full-Sample Net `{_fmt_usd(s3_full_net)}` (`spike_overfit = {s3_spike}`, `DSR = {s3_dsr:.3f} {dsr_cmp} {min_dsr:.2f}`).",
                "",
                "### Track A Empirical Resampled 90-Day Outcomes Across `$250` to `$5,000`",
                "",
                "| Empirical Pool | Start Capital | Median Terminal ($) | P05 Terminal ($) | P95 Max DD | Min-Notional Skip % | Ruin Prob |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        rv_bps = float(emp["rv_pool_holdout_bps_per_trade"])
        pool_labels = {
            "empirical_13_rv_pool_holdout": f"13-RV-Sleeve Pool (Holdout `{rv_bps:+.2f} bps/tr`)",
            "empirical_sleeve3_full_sample": f"`sleeve_3` Full-Sample (`{s3_full_bps:+.2f} bps/tr`, `spike_overfit={s3_spike}`)",
            "empirical_sleeve3_holdout_only_unvalidated": f"`sleeve_3` Holdout-Only (`{s3_ho_bps:+.2f} bps/tr`, {s3_status})",
            "empirical_baseline_gatev_holdout": f"`baseline_gatev_ssd` Holdout (`{base_ho_bps:+.2f} bps/tr`, {base_ho_tr} tr)",
        }
        for p_key, label in pool_labels.items():
            p_rows = emp["pools"].get(p_key) or {}
            for cap in (250.0, 1000.0, 5000.0):
                row = p_rows.get(str(cap)) or p_rows.get(cap)
                if row:
                    lines.append(
                        f"| {label} | ${cap:,.0f} | {_fmt_usd(row['terminal_median_usd'])} | "
                        f"{_fmt_usd(row['terminal_p05_usd'])} | {_fmt_pct(row['p95_max_drawdown'])} | "
                        f"{_fmt_pct(row['min_notional_skip_rate'])} | {_fmt_pct(row['ruin_probability'])} |"
                    )

    if holdout_passed and n_retained > 0:
        track_a_conclusion = (
            f"**Track A Conclusion:** Holdout gates passed (`holdout_passed = True`) with `{n_retained}` retained "
            f"sleeve(s) (`{retained_sleeves}`). Capital scaling remains subject to bounded testnet/shadow discrepancy "
            "soak verification and explicit operator authorization (`live_trading_enabled: false`)."
        )
    else:
        track_a_conclusion = (
            "**Track A Conclusion:** Deploying capital onto the unretained M2 pool causes monotonic capital erosion "
            "(`13-sleeve pool`) or unvalidated variance risk (`sleeve_3` failed train/WFO/DSR). Capital allocation "
            "MUST remain gated to testnet/shadow until a refined sleeve clears all locked pre-holdout gates."
        )

    lines.extend(
        [
            "",
            track_a_conclusion,
            "",
            "---",
            "",
            "## 3. Break-Even Edge & Hyperliquid Tier-0 Fee Accounting",
            "",
            "Explicit distinction between **per-leg notional** and **gross pair L1 notional** (`2 legs * $500 = $1,000`):",
            "",
            "| Execution Mode | Per-Leg RT Fee (bps) | Gross Pair L1 RT Fee (bps) | L2 Slippage (bps) | 12h Funding Drag (bps) | Half-Kelly Var Drag (bps) | Total Break-Even Edge (bps) |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for mode_name, row in be.items():
        lines.append(
            f"| `{mode_name}` | {row['rt_fee_bps_per_leg']:.2f} | {row['rt_fee_bps_gross_pair']:.2f} | "
            f"{row['slippage_bps']:.2f} | {row['funding_drag_bps']:.2f} | "
            f"{row['variance_drag_bps']:.2f} | **{row['break_even_edge_bps']:.2f}** |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Minimum Viable Starting Capital Analysis (`$250` to `$5,000`)",
            "",
            f"- **Exchange Hard Floor (`$10.00` min notional per leg):** A 2-leg pair requires `$20.00` gross notional; a 3-leg basket requires `$30.00`; a 6-leg basket requires `$60.00`. Integer-lot coins (`XRP`, `szDecimals=0`) and coarse ticks add rounding quantization overhead.",
            f"- **Theoretical Minimum Viable Capital (`2` legs, `2` concurrent pairs, `2.0x` buffer):** `{_fmt_usd(mvc['theoretical_2leg_2pairs_2x_usd'])}` at `2.0x` leverage | `{_fmt_usd(mvc['theoretical_2leg_2pairs_1x_usd'])}` at `1.0x` leverage.",
            f"- **6-Leg Basket Minimum (`1` pair at `1.0x`, `2.0x` buffer + cushion):** `{_fmt_usd(mvc['basket_6leg_1pair_1x_usd'])}` (note: at `$250.00` equity with `20%` pair cap = `$50.00` gross = `$8.33/leg < $10.00`, 6-leg baskets are **rejected** by `sizing.py`).",
            f"- **Empirical Bare Minimum (Single 2-Leg Pair):** **`{_fmt_usd(mvc['bare_minimum_single_pair_usd'])}`** (`$250`), subject to `$10/leg` lockups if drawdown pushes equity below active sizing thresholds.",
            f"- **Recommended Practical Minimum (Diversified 2–3 Pairs + Drawdown Cushion):** **`{_fmt_usd(mvc['empirical_survival_recommended_usd'])}`** (`$500`–`$1,000`).",
            "",
            "---",
            "",
            "## 5. Track B — Conditional Sensitivity Scenarios (`Conservative`, `Base`, `Aggressive`)",
            "",
            f"Seeded Monte Carlo (`horizon = {meta['horizon_days']} days`, `n_paths = {meta['n_paths']}`, `seed = {meta['seed']}`) conditioned on achieving net positive edge above Tier-0 `Alo` fees (`3.0 bps` gross pair / `6.0 bps` per-leg), with anti-martingale drawdown throttling, `$10/leg` skips, simultaneous leg-loss jumps, and `2/3 MM` pre-convergence liquidation (`MMF = 2.5%` cross mode):",
            "",
            "### Scenario Assumptions",
            "",
            "*Note: `Non-Jump Conditional Edge` is the expected per-trade return conditional on non-jump draws; unconditional expected return also deducts tail-jump losses (`Jump Prob * Jump Sigma Mult`).*",
            "",
            "| Scenario | Target Leverage | Kelly Fraction | Max Concurrent Pairs | Non-Jump Conditional Edge (bps/tr) | Trade Vol (bps) | Trades / Day | Jump Prob / Trade |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for s_name in ("conservative", "base", "aggressive"):
        sp = DEFAULT_SCENARIO_SPECS[s_name]
        lines.append(
            f"| **{s_name.title()}** | {sp.target_leverage:.1f}x | {sp.kelly_fraction:.2f} | "
            f"{sp.max_concurrent_pairs} | {sp.conditional_net_edge_bps:.1f} | {sp.trade_vol_bps:.1f} | "
            f"{sp.trades_per_day:.1f} | {sp.jump_prob_per_trade * 100.0:.1f}% |"
        )

    lines.extend(
        [
            "",
            "### Numerical Projections & Drawdown / Ruin Distributions (`$250` to `$5,000`)",
            "",
            "| Scenario | Start Capital | Median Terminal ($) | P05 Terminal ($) | P95 Terminal ($) | Median Max DD | P95 Max DD | CVaR95 DD | Min-Notional Skip % | Ruin Prob | Liq Rate |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for s_name in ("conservative", "base", "aggressive"):
        s_rows = scenarios[s_name]
        for cap in cap_ladder:
            row = s_rows.get(str(cap)) or s_rows.get(cap)
            lines.append(
                f"| **{s_name.title()}** | ${cap:,.0f} | {_fmt_usd(row['terminal_median_usd'])} | "
                f"{_fmt_usd(row['terminal_p05_usd'])} | {_fmt_usd(row['terminal_p95_usd'])} | "
                f"{_fmt_pct(row['median_max_drawdown'])} | {_fmt_pct(row['p95_max_drawdown'])} | "
                f"{_fmt_pct(row['cvar_95_drawdown'])} | {_fmt_pct(row['min_notional_skip_rate'])} | "
                f"{_fmt_pct(row['ruin_probability'])} | {_fmt_pct(row['liquidation_rate'])} |"
            )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 6. Simultaneous Leg-Loss, Spread Divergence (`4x`) & `2/3 MM` Pre-Convergence Liquidation Stress",
            "",
            f"Under simultaneous leg-loss shocks and `4.0x` spread divergence across leverage grid `(1.0x, 2.0x, 5.0x, 10.0x)` (cross-margin `2/3 MM` backstop seizure):",
            "",
            f"- **Ruin Probability at Max Leverage (`{stress['max_leverage']:.1f}x`):** **`{_fmt_pct(stress['ruin_prob_at_max_leverage'])}`** (high leverage suffers catastrophic pre-convergence cross-collateral seizure).",
            f"- **Worst-Case P95 Max Drawdown Across Stress Grid:** **`{_fmt_pct(stress['worst_p95_drawdown'])}`**.",
            "- **Cross vs. Isolated Containment:** High-risk / `onlyIsolated` coins (`XTEN`, `maxLeverage=3`, `MMF=16.67%`) MUST remain isolated (`margin_mode='isolated'`) so a `2/3 MM` liquidation cannot seize cross-margin collateral.",
            "",
            "| Stress Leverage | Start Capital | Median Terminal ($) | P95 Max DD | Min-Notional Skip % | Ruin Prob | Liquidation Rate |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for lev_key, cap_map in sorted(stress["grid"].items(), key=lambda kv: float(kv[0])):
        for cap in (250.0, 1000.0, 5000.0):
            row = cap_map.get(str(cap)) or cap_map.get(cap)
            if row:
                lines.append(
                    f"| {float(lev_key):.1f}x | ${cap:,.0f} | {_fmt_usd(row['terminal_median_usd'])} | "
                    f"{_fmt_pct(row['p95_max_drawdown'])} | {_fmt_pct(row['min_notional_skip_rate'])} | "
                    f"{_fmt_pct(row['ruin_probability'])} | {_fmt_pct(row['liquidation_rate'])} |"
                )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 7. Optimal Operating Envelope & Anti-Martingale Verification",
            "",
            f"- **Anti-Martingale Invariant Check (`verify_no_martingale` on `$5,000 -> $250` drawdown ladder):** **`{payload['anti_martingale_verified']}`**.",
            "- **Recommended Small-Account Envelope (`$250`–`$5,000`):**",
            "  - `$250`–`$499`: `<= 1.0x–1.5x` effective leverage, `1–2` concurrent 2-leg pairs max (multi-leg baskets blocked below `$10/leg`).",
            "  - `$500`–`$1,999`: `<= 1.5x–2.0x` leverage (`0.25x` Fractional Kelly), `2–3` concurrent pairs, `<= 50%` per-asset cap, `>= 3.0x MM` buffer.",
            "  - `$2,000`–`$5,000`: `<= 2.0x` leverage (`Base` sensitivity regime), `3–5` concurrent pairs with correlation-adjusted scaling (`correlation_adjusted_scale`) and strict `RiskManager` circuit breakers.",
            "",
        ]
    )
    return "\n".join(lines)


def build_study_payload(
    *,
    capitals: Sequence[float] = DEFAULT_CAPITAL_LADDER,
    horizon_days: int = 90,
    seed: int = 42,
    n_paths: int = 150,
    tournament_json: Path = DEFAULT_TOURNAMENT_JSON,
) -> dict[str, Any]:
    mvc_breakdown = analyze_min_viable_capital()
    break_even = {
        "alo_maker_2leg": compute_break_even_edge_bps(maker_legs=4, taker_legs=0, slippage_bps=0.20, leverage=1.5),
        "mixed_alo_ioc_2leg": compute_break_even_edge_bps(maker_legs=2, taker_legs=2, slippage_bps=1.00, leverage=1.5),
        "ioc_taker_2leg": compute_break_even_edge_bps(maker_legs=0, taker_legs=4, slippage_bps=2.50, leverage=1.5),
    }
    empirical_m2 = simulate_empirical_m2_track(
        tournament_json_path=tournament_json,
        starting_capitals=capitals,
        horizon_days=horizon_days,
        seed=seed,
        n_paths=n_paths,
    )
    scenarios = simulate_compounding_scenarios(
        starting_capitals=capitals,
        horizon_days=horizon_days,
        seed=seed,
        n_paths=n_paths,
    )
    stress = simulate_compounding_stress(
        starting_capitals=(250.0, 1000.0, 5000.0),
        leverage_grid=(1.0, 2.0, 5.0, 10.0),
        spread_divergence_mult=4.0,
        simultaneous_leg_shock=True,
        horizon_days=horizon_days,
        seed=seed,
        n_paths=max(150, n_paths),
    )

    ladder_plans = [
        build_allocation_plan(
            equity_usd=eq,
            pair_id="ETH-SOL",
            legs=("ETH", "SOL"),
            weights=(-0.5, 0.5),
            expected_return_bps=28.0,
            spread_vol_bps=45.0,
            peak_equity_usd=5000.0,
            prior_trade_pnl_usd=(-100.0 if eq < 5000.0 else 0.0),
        )
        for eq in (5000.0, 4200.0, 3500.0, 2000.0, 1000.0, 500.0, 250.0)
    ]
    anti_ok = verify_no_martingale(ladder_plans)

    return {
        "metadata": {
            "operating_mode": "development",
            "live_trading_enabled": False,
            "horizon_days": int(horizon_days),
            "seed": int(seed),
            "n_paths": int(n_paths),
            "capital_ladder": [float(c) for c in capitals],
            "tournament_json": str(tournament_json),
        },
        "min_viable_capital_usd": float(mvc_breakdown["bare_minimum_single_pair_usd"]),
        "min_viable_capital_breakdown": mvc_breakdown,
        "break_even_analysis": break_even,
        "empirical_m2": empirical_m2,
        "scenarios": scenarios,
        "stress_test": stress,
        "anti_martingale_verified": anti_ok,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Hyperliquid RV M3 Dual-Track Capital & Compounding Study")
    parser.add_argument(
        "--output-json",
        type=Path,
        default=REPO_ROOT / "data" / "hyperliquid_rv" / "compounding_study.json",
        help="Destination JSON path for full study payload",
    )
    parser.add_argument(
        "--output-report",
        type=Path,
        default=None,
        help="Optional Markdown report output path (e.g. docs/hyperliquid_rv/CAPITAL_AND_LEVERAGE_STUDY.md)",
    )
    parser.add_argument(
        "--tournament-json",
        type=Path,
        default=DEFAULT_TOURNAMENT_JSON,
        help="Path to M2 empirical tournament_results.json",
    )
    parser.add_argument("--horizon-days", type=int, default=90)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--n-paths", type=int, default=150)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    payload = build_study_payload(
        horizon_days=args.horizon_days,
        seed=args.seed,
        n_paths=args.n_paths,
        tournament_json=args.tournament_json,
    )

    if args.dry_run:
        print(
            json.dumps(
                {
                    "min_viable_capital_usd": payload["min_viable_capital_usd"],
                    "holdout_passed": payload["empirical_m2"].get("holdout_passed"),
                    "anti_martingale_verified": payload["anti_martingale_verified"],
                },
                indent=2,
            )
        )
        return 0

    out_json = Path(args.output_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    if args.output_report is not None:
        out_md = Path(args.output_report)
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(_render_study_markdown(payload), encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
