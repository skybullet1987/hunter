"""Run Phase 7 Real-Mainnet L2 Microstructure & Alo Execution Audit (Read-Only, Pure Stdlib).

Analyzes ``data/hyperliquid_rv/phase5_ws_live/ws_microstructure.sqlite`` (read-only mode)
and emits:
  - ``data/hyperliquid_rv/phase7_readiness/microstructure_audit.json``
  - ``docs/hyperliquid_rv/PHASE7_MICROSTRUCTURE_AUDIT.md``
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.research.microstructure_optimizer import analyze_mainnet_microstructure


def _fmt_ts(ts_ms: int) -> str:
    return datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def render_audit_markdown(res: dict[str, Any], out_md: Path) -> None:
    rec = res.get("recommended_ttl_summary") or {}
    lines = [
        "# Phase 7 Real-Mainnet L2 Microstructure & `Alo` Execution Audit",
        "",
        f"- **Generated (UTC):** `{res.get('generated_at_utc')}`",
        f"- **Database:** `{res.get('sqlite_path')}` (read-only audit)",
        f"- **Coverage:** `{res.get('total_rows', 0):,}` total rows (`L2={res.get('l2_rows', 0):,}`, `Ctx={res.get('ctx_rows', 0):,}`, `1mTrades={res.get('trade_1m_rows', 0):,}`) across `{res.get('distinct_coins', 0)}` coins over **`{res.get('span_days', 0.0)} days`** (`{_fmt_ts(int(res.get('min_ts_ms') or 0))}` → `{_fmt_ts(int(res.get('max_ts_ms') or 0))}`)",
        f"- **Optimal Empirically Verified `Alo` Wait TTL:** **`{res.get('recommended_ttl_sec')}s`** (Regime `{rec.get('regime', 'N/A')}`, Maker Leg Share `{rec.get('effective_maker_leg_share_pct', 0.0):.1f}%`, Total Implementation Shortfall `{rec.get('total_implementation_shortfall_bps', 0.0):+.2f} bps`)",
        "",
        "## 1. Zero-Lookahead Passive `Alo` Wait-TTL Optimization Curve",
        "",
        "Negative entry cost / shortfall means passive `Alo` spread capture exceeds exchange fees + anti-legging `Ioc` drift + 5m adverse selection.",
        "",
        "| Regime | Wait TTL | Trials | 1-Leg Alo Fill% | Both Alo% | 1 Alo + 1 Ioc% | Skip% | Eff. Maker% | Ioc Drift (bps) | Entry Cost (bps) | 5m AdvSel (bps) | Total Shortfall (bps) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in res.get("ttl_analysis") or []:
        lines.append(
            f"| `{r['regime']}` | `{r['ttl_sec']}s` | {r['trials']:,} | {r['single_leg_alo_fill_pct']:.1f}% | "
            f"{r['pair_both_alo_pct']:.1f}% | {r['pair_one_alo_one_ioc_pct']:.1f}% | {r['pair_neither_skip_pct']:.1f}% | "
            f"{r['effective_maker_leg_share_pct']:.1f}% | {r['avg_ioc_hedge_drift_bps']:+.2f} | "
            f"{r['avg_entry_cost_bps_executed']:+.2f} | {r['avg_5m_adverse_selection_bps']:+.2f} | "
            f"**{r['total_implementation_shortfall_bps']:+.2f}** |"
        )

    lines.extend([
        "",
        "## 2. Live Mainnet Per-Coin Liquidity & Spread Scorecard",
        "",
        "| Coin | Samples | Spread p50 (bps) | p90 (bps) | p99 (bps) | <=5 bps% | Med Top Depth ($) | Avg 1m Vol ($) | Avg |Fund| (bps/hr) | Execution Tier |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ])
    for c in res.get("coin_stats") or []:
        lines.append(
            f"| `{c['coin']}` | {c['l2_samples']:,} | {c['spread_p50_bps']:.2f} | {c['spread_p90_bps']:.2f} | "
            f"{c['spread_p99_bps']:.2f} | {c['pct_under_5bps_spread']:.1f}% | ${c['median_top_depth_usd']:,.0f} | "
            f"${c['avg_1m_vol_usd']:,.0f} | {c['avg_abs_funding_bps_hr']:.3f} | `{c['execution_tier']}` |"
        )

    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Run Phase 7 Live Mainnet Microstructure Audit.")
    p.add_argument(
        "--sqlite-path",
        default=str(REPO_ROOT / "data" / "hyperliquid_rv" / "phase5_ws_live" / "ws_microstructure.sqlite"),
    )
    p.add_argument(
        "--out-json",
        default=str(REPO_ROOT / "data" / "hyperliquid_rv" / "phase7_readiness" / "microstructure_audit.json"),
    )
    p.add_argument(
        "--out-md",
        default=str(REPO_ROOT / "docs" / "hyperliquid_rv" / "PHASE7_MICROSTRUCTURE_AUDIT.md"),
    )
    args = p.parse_args(argv)

    res = analyze_mainnet_microstructure(Path(args.sqlite_path))
    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(res, indent=2, sort_keys=True), encoding="utf-8")
    render_audit_markdown(res, Path(args.out_md))
    print(
        f"[phase7_micro] Audited {res['total_rows']:,} rows ({res['span_days']}d, {res['distinct_coins']} coins) | "
        f"Optimal Alo TTL={res['recommended_ttl_sec']}s -> {args.out_md}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
