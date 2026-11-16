#!/usr/bin/env python3
"""CLI runner for Agent H (`@novel-alpha`) Novel Directional Alpha Laboratory.

Executes all 17 empirical novel directional hypotheses + parameter perturbation
variants against `data/directional_alpha/historical_dataset.sqlite3`, writes:
  - `data/directional_alpha/hypothesis_registry.json`
  - `data/directional_alpha/novel_alpha_results.json`
and prints a full diagnostic scorecard.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(REPO_ROOT / "src"), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from directional_alpha.novel_alpha_lab import (  # noqa: E402
    DEFAULT_CORE_RESULTS_JSON,
    DEFAULT_HISTORICAL_DB,
    DEFAULT_HYPOTHESIS_REGISTRY_JSON,
    DEFAULT_MANIFEST_JSON,
    DEFAULT_NOVEL_RESULTS_JSON,
    json_dumps_pretty,
    run_all_novel_alpha_experiments,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Novel Alpha Laboratory experiments (Agent H).")
    parser.add_argument("--db-path", type=Path, default=DEFAULT_HISTORICAL_DB)
    parser.add_argument("--manifest-path", type=Path, default=DEFAULT_MANIFEST_JSON)
    parser.add_argument("--core-results-path", type=Path, default=DEFAULT_CORE_RESULTS_JSON)
    parser.add_argument("--registry-out", type=Path, default=DEFAULT_HYPOTHESIS_REGISTRY_JSON)
    parser.add_argument("--results-out", type=Path, default=DEFAULT_NOVEL_RESULTS_JSON)
    parser.add_argument("--n-boot", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261112)
    args = parser.parse_args()

    registry_payload, results_payload = run_all_novel_alpha_experiments(
        db_path=args.db_path,
        manifest_path=args.manifest_path,
        core_results_path=args.core_results_path,
        n_boot=args.n_boot,
        seed=args.seed,
    )

    args.registry_out.parent.mkdir(parents=True, exist_ok=True)
    args.results_out.parent.mkdir(parents=True, exist_ok=True)

    args.registry_out.write_text(json_dumps_pretty(registry_payload) + "\n", encoding="utf-8")
    args.results_out.write_text(json_dumps_pretty(results_payload) + "\n", encoding="utf-8")

    print("=" * 110)
    print("DOMINUS NOVEL ALPHA RESEARCH LABORATORY (AGENT H) — EXECUTION SUMMARY")
    print("=" * 110)
    print(f"Dataset Contracts Loaded : {results_payload['dataset_contracts_loaded']}")
    print(f"Total Novel Hypotheses   : {registry_payload['total_novel_hypotheses']}")
    print(f"Empirically Tested       : {results_payload['total_strategies_tested']}")
    print(f"Total Parameter Trials M : {results_payload['total_parameter_trials_m']}")
    print(f"Synced Core Lab Entries  : {len(registry_payload.get('synced_core_strategy_lab_entries', []))}")
    print(f"Status Breakdown         : {registry_payload['status_breakdown']}")
    print("-" * 110)
    header = (
        f"{'ID':<8} {'Code':<26} {'Status':<26} "
        f"{'Trn($)':>8} {'Val($)':>8} {'Hld($)':>8} {'OOS($)':>9} "
        f"{'N_OOS':>6} {'Clst':>5} {'BE_bps':>7} {'BrierS':>7} {'Viol':>4}"
    )
    print(header)
    print("-" * 110)

    for s in results_payload["strategies"]:
        hid = s["hypothesis_id"]
        code = s["code_name"][:25]
        status = s["classification"][:25]
        trn = float(s["train_metrics"]["net_pnl_usd"])
        val = float(s["validation_metrics"]["net_pnl_usd"])
        hld = float(s["sealed_holdout_metrics"]["net_pnl_usd"])
        oos = float(s["combined_oos_metrics"]["net_pnl_usd"])
        n_oos = int(s["combined_oos_metrics"]["oos_sample_size"]["n_trades"])
        n_cl = int(s["combined_oos_metrics"]["oos_sample_size"]["n_clusters"])
        be_bps = float(s["combined_oos_metrics"]["cost_sensitivity"]["breakeven_extra_slippage_bps"] or 0.0)
        bs = float(s["simple_baselines"]["strategy_vs_market_scoring"]["brier_skill_score"] or 0.0)
        viol = len(s["integrity_violations"])
        print(
            f"{hid:<8} {code:<26} {status:<26} "
            f"{trn:>8.2f} {val:>8.2f} {hld:>8.2f} {oos:>9.2f} "
            f"{n_oos:>6d} {n_cl:>5d} {be_bps:>7.1f} {bs:>7.4f} {viol:>4d}"
        )

    print("-" * 110)
    print("HYP-027 Conviction Filter Ablation:", results_payload["hyp027_conviction_ablation"])
    print(f"Wrote registry -> {args.registry_out}")
    print(f"Wrote results  -> {args.results_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
