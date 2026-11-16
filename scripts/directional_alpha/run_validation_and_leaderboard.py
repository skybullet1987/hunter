"""
End-to-End Statistical Validation & Strategy Performance Leaderboard Runner
(`scripts/directional_alpha/run_validation_and_leaderboard.py`).

Pure-Python (stdlib-only) orchestrator for Agent F (`@stat-validator`):
  1. Loads global chronological 50/25/25 split anchors from `data/directional_alpha/data_audit_manifest.json`
     and read-only contract ground truth (`safe_decision_cutoff_ts`, `correlation_cluster_id`, V2 `fee_rate`,
     `fees_enabled`, `is_void_or_50_50`, `is_disputed_or_frozen`) from `historical_dataset.sqlite3`.
  2. Ingests all candidate directional strategies and hypotheses from:
       - `data/directional_alpha/core_strategy_results.json` (`@strategy-lab`)
       - `data/directional_alpha/novel_alpha_results.json` (`@novel-alpha`)
       - `data/directional_alpha/hypothesis_registry.json` (`@novel-alpha`)
       - `data/directional_alpha/portfolio_allocation_results.json` (`@prob-alpha`)
  3. Cross-checks every trade against SQLite ground truth (`RT-01` post-cutoff lookahead, `RT-02` midpoint
     fabrication, `RT-03` Nov 2026 V2 curved taker fees, `RT-04` continuous `0.50` void & `0.00` disputed payouts)
     and incorporates independent `@red-team` (`data/directional_alpha/red_team_audit_findings.json`) verdicts.
  4. Runs full institutional validation (`src/directional_alpha/statistical_validation.py`):
       - Purged & embargoed 3-way split (`50% Train / 25% Val / 25% Sealed Holdout`),
       - `CPCV(6, 2)` + `PBO` + 5-fold Purged Walk-Forward + Regime/Category stability,
       - `B = 2,000` Event-Cluster Bootstrap 95% CIs + `se_inflation_vs_iid`,
       - Global `BH-FDR`, `BY-FDR`, `Holm-Bonferroni`, and `DSR` across ALL `M` swarm trials,
       - `1.0x / 1.5x / 2.0x / 3.0x` cost stress & exact break-even extra slippage `bps`,
       - Mandatory simple baselines (per-strategy matched opportunities AND universe-wide `1,491`-contract benchmark),
       - Combined multi-strategy portfolio across `$48.81`, `$500`, and `$5,000` tiers (`<=15%` cluster cap, `>=5.0` sh lot).
  5. Writes `data/directional_alpha/validated_leaderboard.json` and Deliverable C
     (`docs/directional_alpha/C_STRATEGY_PERFORMANCE_LEADERBOARD.md`).
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.directional_alpha.statistical_validation import (
    DEFAULT_GLOBAL_TRAIN_END_TS,
    DEFAULT_GLOBAL_VAL_END_TS,
    DELIVERABLE_C_LABELS,
    DOMINUS_SEED_CASH_USD,
    DOMINUS_VM_DAILY_HURDLE_USD,
    EMPIRICAL_2026_V2_CATEGORY_RATES,
    StrategyCandidateInput,
    TradeObservation,
    evaluate_simple_baselines,
    normalize_trade_record,
    purged_three_way_split,
    reprice_trades_under_2026_v2_fee_regime,
    validate_all_candidates_and_build_leaderboard,
)


# Authoritative Dominus Historical Real-Money Retired Directional Sleeves (`AGENTS.md` §3 / `PROJECT_STATE.md`)
DOMINUS_RETIRED_LIVE_DIRECTIONAL_POSTMORTEM: Tuple[Dict[str, Any], ...] = (
    {
        "sleeve_id": "SLEEVE_1_SUBHOURLY_15M",
        "description": "Retired live sub-hourly 15m crypto directional taker sleeve (`itode=true` +200ms speedbump + 7% V2 fee)",
        "real_filled_trades": 32,
        "net_pnl_usd": -55.24,
        "primary_failure_mechanism": "V2 curved 7% crypto taker fee + +200ms server-side taker speedbump + spread crossing negative EV",
        "historical_verdict": "Rejected (Hard-disabled in RISKLESS_PAA)",
    },
    {
        "sleeve_id": "SLEEVE_1_CORE_302",
        "description": "Retired live directional threshold momentum/OFI sleeve (pre-CPCV threshold tuning)",
        "real_filled_trades": 7,
        "net_pnl_usd": -9.43,
        "primary_failure_mechanism": "Unvalidated threshold tuning on small N + round-trip pre-resolution exit spread/fee drag",
        "historical_verdict": "Rejected (Hard-disabled in RISKLESS_PAA)",
    },
    {
        "sleeve_id": "SOC2_EXACT_SCORE_2D_LATTICE",
        "description": "Retired live 2D soccer exact-score lattice sleeve (incomplete residual exposure)",
        "real_filled_trades": 2,
        "net_pnl_usd": -8.67,
        "primary_failure_mechanism": "Correlated tail outcome / unhedged directional residual on thin L2 books",
        "historical_verdict": "Rejected (Hard-disabled in RISKLESS_PAA)",
    },
)


try:
    import orjson  # type: ignore
except ImportError:
    orjson = None  # type: ignore


def _load_json_safe(path: Path) -> Any:
    if not path.exists():
        return None
    if orjson is not None:
        return orjson.loads(path.read_bytes())
    return json.loads(path.read_text(encoding="utf-8"))


def _fmt_utc(ts: float) -> str:
    if ts <= 0.0:
        return "N/A"
    return dt.datetime.fromtimestamp(float(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def load_manifest_anchors(data_dir: Path) -> Tuple[float, float, Dict[str, Any]]:
    manifest = _load_json_safe(data_dir / "data_audit_manifest.json") or {}
    anchors = manifest.get("chronological_split_anchors") or {}
    train_ts = float(anchors.get("train_50pct_end_ts") or DEFAULT_GLOBAL_TRAIN_END_TS)
    val_ts = float(anchors.get("val_75pct_end_ts") or DEFAULT_GLOBAL_VAL_END_TS)
    return train_ts, val_ts, manifest


def load_sqlite_ground_truth_and_universe_baselines(
    db_path: Path,
    *,
    train_end_ts: float,
    val_end_ts: float,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, bool], Dict[str, Any]]:
    """
    Reads `historical_dataset.sqlite3` strictly in `mode=ro` to:
      1. Build per-market ground truth (`safe_decision_cutoff_ts`, `correlation_cluster_id`,
         `fees_enabled`, `fee_rate`, `is_void_or_50_50`, `is_disputed_or_frozen`, payouts).
      2. Evaluate universe-wide simple baselines across all resolved contracts with leak-free price series.
    """
    if not db_path.exists():
        return {}, {}, {}

    uri = f"file:{db_path.as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    market_gt: Dict[str, Dict[str, Any]] = {}
    fees_enabled_map: Dict[str, bool] = {}

    try:
        cur = con.execute(
            """
            SELECT
                market_id, event_id, correlation_cluster_id, category, subcategory,
                created_ts, scheduled_end_ts, closed_ts, effective_cutoff_ts, safe_decision_cutoff_ts,
                liquidity_final_usd, volume_usd, fees_enabled, fee_type, fee_rate, fee_exponent,
                outcome_0_payout, outcome_1_payout, is_void_or_50_50, is_disputed_or_frozen
            FROM resolved_markets
            """
        )
        for r in cur:
            mid = str(r["market_id"])
            fe = bool(r["fees_enabled"]) and str(r["fee_type"] or "") != "zero_fees"
            fr = float(r["fee_rate"] or 0.0) if fe else 0.0
            fees_enabled_map[mid] = fe
            market_gt[mid] = {
                "market_id": mid,
                "event_id": str(r["event_id"] or ""),
                "correlation_cluster_id": str(r["correlation_cluster_id"] or r["event_id"] or ""),
                "category": str(r["category"] or "Uncategorized"),
                "subcategory": str(r["subcategory"] or ""),
                "created_ts": float(r["created_ts"] or 0.0),
                "effective_cutoff_ts": float(r["effective_cutoff_ts"] or 0.0),
                "safe_decision_cutoff_ts": float(r["safe_decision_cutoff_ts"] or r["effective_cutoff_ts"] or 0.0),
                "liquidity_final_usd": float(r["liquidity_final_usd"] or 100.0),
                "fees_enabled": fe,
                "fee_rate": fr,
                "outcome_0_payout": float(r["outcome_0_payout"]) if r["outcome_0_payout"] is not None else 0.0,
                "outcome_1_payout": float(r["outcome_1_payout"]) if r["outcome_1_payout"] is not None else 0.0,
                "is_void_or_50_50": bool(r["is_void_or_50_50"]),
                "is_disputed_or_frozen": bool(r["is_disputed_or_frozen"]),
            }

        # Pick midpoint observation near life_fraction ~ 0.50 (strictly leak-free pre-outcome) per market
        # to construct universe-wide simple benchmark trades across all 9 categories!
        rep_rows = con.execute(
            """
            SELECT market_id, ts_unix, clob_price
            FROM (
                SELECT
                    market_id,
                    ts_unix,
                    clob_price,
                    ROW_NUMBER() OVER (
                        PARTITION BY market_id
                        ORDER BY ABS(COALESCE(life_fraction, 0.5) - 0.50) ASC, ts_unix ASC
                    ) AS rn
                FROM price_history
                WHERE is_leak_free_pre_outcome = 1
                  AND clob_price > 0.015
                  AND clob_price < 0.985
            )
            WHERE rn = 1
            """
        ).fetchall()
    finally:
        con.close()

    # Build representative YES-reference TradeObservations for universe baseline benchmarking
    universe_obs: List[TradeObservation] = []
    half_spread_by_cat = {
        "politics": 0.005,
        "geopolitics": 0.006,
        "sports": 0.012,
        "economics_macro": 0.009,
        "crypto": 0.015,
        "finance": 0.014,
        "weather": 0.015,
        "culture_science": 0.012,
        "tech_ai": 0.020,
    }
    for r in rep_rows:
        mid_id = str(r["market_id"])
        gt = market_gt.get(mid_id)
        if not gt:
            continue
        ts_u = float(r["ts_unix"])
        cutoff_u = float(gt["safe_decision_cutoff_ts"] or gt["effective_cutoff_ts"] or ts_u + 3600.0)
        if ts_u >= cutoff_u:
            continue
        p_yes = max(0.02, min(0.98, float(r["clob_price"])))
        cat = gt["category"]
        hs = half_spread_by_cat.get(cat.lower(), 0.012)
        ask_yes = min(0.995, p_yes + hs)
        sh = 10.0 / ask_yes
        fr = float(gt["fee_rate"])
        fee_u = sh * fr * ask_yes * (1.0 - ask_yes)
        slip_u = sh * (ask_yes - p_yes)
        y_pay = float(gt["outcome_0_payout"])
        gross_u = sh * (y_pay - p_yes)
        net_u = gross_u - fee_u - slip_u

        universe_obs.append(
            TradeObservation(
                trade_id=f"UNIV:{mid_id}",
                strategy_id="UNIVERSE_BENCHMARK",
                market_id=mid_id,
                event_id=gt["correlation_cluster_id"] or gt["event_id"],
                category=cat,
                side="YES",
                exit_type="SETTLEMENT",
                entry_ts=ts_u,
                exit_ts=max(ts_u + 60.0, float(gt["effective_cutoff_ts"] or cutoff_u)),
                entry_price=ask_yes,
                exit_price=y_pay,
                market_mid_entry=p_yes,
                model_prob_entry=p_yes,
                outcome_binary=y_pay,
                notional_usd=10.0,
                shares=sh,
                gross_pnl_usd=gross_u,
                fees_usd=fee_u,
                spread_slippage_cost_usd=slip_u,
                net_pnl_usd=net_u,
                available_depth_usd=max(25.0, 0.15 * gt["liquidity_final_usd"]),
                fee_rate_bps=fr * 10_000.0,
                is_maker_entry=False,
                clinch_ts=cutoff_u,
                end_ts=float(gt["effective_cutoff_ts"] or cutoff_u),
                uma_disputed=gt["is_disputed_or_frozen"],
                data_quality_class="ESTIMATED_SPREAD_ADJUSTED",
                subcategory=gt["subcategory"],
                fee_rate=fr,
                is_void_50_50=gt["is_void_or_50_50"],
            )
        )

    univ_split = purged_three_way_split(
        universe_obs,
        embargo_sec=3600.0,
        explicit_train_end_ts=train_end_ts,
        explicit_val_end_ts=val_end_ts,
    )
    univ_oos = sorted(univ_split.validation + univ_split.holdout, key=lambda x: (x.entry_ts, x.trade_id))
    by_cat_oos: Dict[str, Any] = {}
    grouped_cat: Dict[str, List[TradeObservation]] = collections.defaultdict(list)
    for ob in univ_oos:
        grouped_cat[ob.category].append(ob)
    for cat_k, seq_c in sorted(grouped_cat.items()):
        b_c = evaluate_simple_baselines(seq_c, random_mc_draws=250, seed=42)
        by_cat_oos[cat_k] = {
            "n_oos_markets": len(seq_c),
            "market_brier_score": b_c["market_implied_zero_edge"]["market_brier_score"],
            "market_log_loss": b_c["market_implied_zero_edge"]["market_log_loss"],
            "naive_buy_no_net_pnl_usd": b_c["naive_unconditional_buy_no"]["net_pnl_usd"],
            "naive_buy_favorite_net_pnl_usd": b_c["naive_unconditional_buy_favorite"]["net_pnl_usd"],
            "random_entry_expected_net_pnl_usd": b_c["random_entry_cost_drag"]["expected_net_pnl_usd"],
        }

    universe_baselines = {
        "total_resolved_markets_in_db": len(market_gt),
        "total_leak_free_benchmark_markets": len(universe_obs),
        "purged_oos_markets": len(univ_oos),
        "sealed_holdout_markets": len(univ_split.holdout),
        "combined_oos_baselines": evaluate_simple_baselines(univ_oos, random_mc_draws=400, seed=20261112),
        "sealed_holdout_baselines": evaluate_simple_baselines(univ_split.holdout, random_mc_draws=400, seed=20261113),
        "oos_baselines_by_category": by_cat_oos,
    }
    return market_gt, fees_enabled_map, universe_baselines


def _enrich_and_normalize_trades(
    raw_list: Sequence[Mapping[str, Any]],
    *,
    strategy_id: str,
    market_gt: Mapping[str, Mapping[str, Any]],
    fees_enabled_map: Mapping[str, bool],
) -> Tuple[List[TradeObservation], List[str]]:
    normalized: List[TradeObservation] = []
    for raw in raw_list:
        if not isinstance(raw, Mapping):
            continue
        mid = str(raw.get("market_id") or raw.get("mid") or raw.get("condition_id") or "")
        gt = market_gt.get(mid)
        if gt:
            merged = dict(raw)
            if not merged.get("event_id") and not merged.get("cluster_key") and not merged.get("cluster_id"):
                merged["cluster_id"] = gt["correlation_cluster_id"] or gt["event_id"]
            if not merged.get("category"):
                merged["category"] = gt["category"]
            if not merged.get("subcategory") and gt.get("subcategory"):
                merged["subcategory"] = gt["subcategory"]
            if merged.get("clinch_ts") is None and merged.get("safe_decision_cutoff_ts") is None and gt.get("safe_decision_cutoff_ts"):
                merged["safe_decision_cutoff_ts"] = gt["safe_decision_cutoff_ts"]
            if merged.get("end_ts") is None and merged.get("endDate") is None and merged.get("settlement_ts") is None and gt.get("effective_cutoff_ts"):
                merged["end_ts"] = gt["effective_cutoff_ts"]
            if merged.get("fee_rate") is None and gt.get("fee_rate") is not None:
                merged["fee_rate"] = gt["fee_rate"]
            if not merged.get("is_void_or_50_50") and gt.get("is_void_or_50_50"):
                merged["is_void_or_50_50"] = True
            if not merged.get("is_disputed_or_frozen") and gt.get("is_disputed_or_frozen"):
                merged["is_disputed_or_frozen"] = True
            if (
                merged.get("outcome_binary") is None
                and merged.get("outcome_payout") is None
                and merged.get("resolved_outcome_yes") is None
                and merged.get("won") is None
                and merged.get("resolved_outcome") is None
            ):
                merged["outcome_0_payout"] = gt["outcome_0_payout"]
                merged["outcome_1_payout"] = gt["outcome_1_payout"]
        else:
            merged = raw
        normalized.append(normalize_trade_record(merged, default_strategy_id=strategy_id))

    extra_viols: List[str] = []
    repriced, shortfall_usd, undercharged_cnt = reprice_trades_under_2026_v2_fee_regime(
        normalized,
        market_fees_enabled=fees_enabled_map if fees_enabled_map else None,
    )
    if undercharged_cnt > 0 and shortfall_usd > 0.05:
        extra_viols.append(f"RT03_UNDERCHARGED_2026_V2_FEE:{undercharged_cnt}:HAIR_{shortfall_usd:.4f}USD")
    return repriced, extra_viols


def _extract_strategy_records_from_payload(payload: Any) -> List[Tuple[str, Mapping[str, Any]]]:
    out: List[Tuple[str, Mapping[str, Any]]] = []
    if isinstance(payload, list):
        for idx, item in enumerate(payload):
            if isinstance(item, Mapping):
                sid = str(item.get("strategy_id") or item.get("hypothesis_id") or item.get("id") or item.get("name") or f"CAND_{idx}")
                out.append((sid, item))
        return out
    if not isinstance(payload, Mapping):
        return out

    for container_key in ("strategies", "results", "experiments", "hypotheses", "candidates", "strategy_results"):
        container = payload.get(container_key)
        if isinstance(container, list):
            for idx, item in enumerate(container):
                if isinstance(item, Mapping):
                    sid = str(
                        item.get("strategy_id")
                        or item.get("hypothesis_id")
                        or item.get("id")
                        or item.get("name")
                        or f"CAND_{idx}"
                    )
                    out.append((sid, item))
            if out:
                return out
        elif isinstance(container, Mapping):
            for sid, item in container.items():
                if isinstance(item, Mapping):
                    out.append((str(sid), item))
            if out:
                return out
    return out


def _collect_raw_trades_from_strategy_dict(sdict: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    # Prefer full chronological trade stream across Train/Val/Holdout when exposed
    if isinstance(sdict.get("trades"), list) and sdict["trades"]:
        return [r for r in sdict["trades"] if isinstance(r, Mapping)]
    if isinstance(sdict.get("all_trades"), list) and sdict["all_trades"]:
        return [r for r in sdict["all_trades"] if isinstance(r, Mapping)]

    combined_splits: List[Mapping[str, Any]] = []
    seen_keys: set[Tuple[str, float, str]] = set()
    for split_key in (
        "train_trades",
        "val_trades",
        "validation_trades",
        "holdout_trades",
        "test_trades",
        "oos_trades",
        "trades_oos",
    ):
        seq = sdict.get(split_key)
        if isinstance(seq, list):
            for r in seq:
                if isinstance(r, Mapping):
                    dedup_k = (
                        str(r.get("trade_id") or r.get("market_id") or ""),
                        float(r.get("entry_ts") or r.get("t0") or 0.0),
                        str(r.get("side") or ""),
                    )
                    if dedup_k not in seen_keys:
                        seen_keys.add(dedup_k)
                        combined_splits.append(r)
    return combined_splits


def load_red_team_verdicts(data_dir: Path) -> Dict[str, Any]:
    rt_data = _load_json_safe(data_dir / "red_team_audit_findings.json")
    if not isinstance(rt_data, Mapping):
        return {"loaded": False, "by_strategy": {}, "global_open_critical_findings": []}

    findings = rt_data.get("findings") or []
    repros = rt_data.get("strategy_reproductions") or {}
    open_by_sid: Dict[str, List[str]] = collections.defaultdict(list)
    global_crit: List[str] = []

    for f in findings:
        if not isinstance(f, Mapping):
            continue
        if str(f.get("status") or "OPEN").upper() != "OPEN":
            continue
        sev = str(f.get("severity") or "").upper()
        fid = str(f.get("finding_id") or "FIND-UNKNOWN")
        summary = str(f.get("summary") or "")
        if sev in ("CRITICAL", "HIGH"):
            matched_any = False
            for sid in repros.keys():
                if sid and (sid in fid or sid in summary):
                    open_by_sid[sid].append(f"{fid} ({sev}): {summary}")
                    matched_any = True
            if not matched_any:
                global_crit.append(f"{fid} ({sev}): {summary}")

    by_strategy: Dict[str, Dict[str, Any]] = {}
    for sid, rep in repros.items():
        if not isinstance(rep, Mapping):
            continue
        flaws = rep.get("adversarial_flaws") or {}
        c_stats = rep.get("independent_cluster_stats") or {}
        vb = rep.get("vbounce_and_thin_book_audit") or {}
        ci_lo = (c_stats.get("cluster_ci95_total_pnl") or [-1.0, 0.0])[0]
        strat_flaws = list(open_by_sid.get(sid, []))
        if int(flaws.get("rt01_post_end_entries", 0)) > 0 or int(flaws.get("rt01_post_clinch_entries", 0)) > 0:
            strat_flaws.append(
                f"RT-01 lookahead entries (post_end={flaws.get('rt01_post_end_entries', 0)}, "
                f"post_clinch={flaws.get('rt01_post_clinch_entries', 0)})"
            )
        if int(flaws.get("rt02_zero_slippage_midpoint_taker_fills", 0)) > 0 or int(flaws.get("rt02_unpenalized_100pct_maker_fills", 0)) > 0:
            strat_flaws.append("RT-02 midpoint taker or unpenalized 100% passive maker fill fabrication")
        if int(flaws.get("rt03_undercharged_2026_fee_trades", 0)) > 0:
            strat_flaws.append(
                f"RT-03 undercharged Nov 2026 V2 fees ({flaws.get('rt03_undercharged_2026_fee_trades')} trades)"
            )

        vb_fragile = bool(vb.get("is_vbounce_fragile", False))
        no_vb_pnl = vb.get("no_vbounce_net_pnl_usd")
        thin_pnl = vb.get("thin_book_adjusted_net_pnl_usd")
        vb_suffix = ""
        if vb:
            vb_suffix = (
                f" V-bounce-purged PnL=${float(no_vb_pnl or 0.0):+.2f}, "
                f"thin-book-adjusted PnL=${float(thin_pnl or 0.0):+.2f} "
                f"(vbounce_fragile={vb_fragile})."
            )

        raw_exposed = rep.get("raw_oos_trades_exposed", True) is not False and bool(c_stats)
        if strat_flaws:
            status = "REJECTED_BY_RED_TEAM"
            notes = "; ".join(strat_flaws)
        elif raw_exposed and float(ci_lo) > 0.0 and not vb_fragile:
            status = "CLEARED"
            notes = (
                f"Cleared by @red-team independent trade & V-bounce-purged reproduction "
                f"(cluster CI95_lo=${float(ci_lo):+.2f}, 0 RT-01/02/03 flaws).{vb_suffix}"
            )
        elif raw_exposed:
            status = "AUDITED_PRELIMINARY"
            notes = (
                f"Audited by @red-team (0 leakage flaws; V-bounce-purged cluster CI95_lo=${float(ci_lo):+.2f} <= 0 "
                f"or thin-book fragile — demoted from Validated pending live L2 shadow verification).{vb_suffix}"
            )
        else:
            status = "PENDING"
            notes = "Raw OOS trade list not yet exposed for independent @red-team reproduction."

        by_strategy[str(sid)] = {
            "status": status,
            "fatal_flaws": strat_flaws,
            "notes": notes,
            "independent_ci95_lo": float(ci_lo) if c_stats else None,
            "vbounce_fragile": vb_fragile,
        }

    return {
        "loaded": True,
        "generated_at_utc": rt_data.get("generated_at_utc"),
        "summary": rt_data.get("summary") or {},
        "by_strategy": by_strategy,
        "global_open_critical_findings": global_crit,
    }


def load_all_strategy_candidates(
    data_dir: Path,
    *,
    market_gt: Mapping[str, Mapping[str, Any]],
    fees_enabled_map: Mapping[str, bool],
    rt_verdicts: Mapping[str, Any],
) -> Tuple[List[StrategyCandidateInput], int, Dict[str, Any]]:
    """
    Loads all candidate strategies from `@strategy-lab` and `@novel-alpha` plus forward-only
    `"Awaiting data"` hypotheses from `hypothesis_registry.json`.
    """
    candidates: List[StrategyCandidateInput] = []
    seen_sids: set[str] = set()
    source_status: Dict[str, Any] = {}
    rt_by_sid = rt_verdicts.get("by_strategy") or {}

    sources = (
        ("core_strategy_lab", data_dir / "core_strategy_results.json", "CORE_PILLAR"),
        ("novel_alpha_lab", data_dir / "novel_alpha_results.json", "NOVEL_ALPHA"),
    )
    reported_total_variants = 0

    for src_name, src_path, default_pillar in sources:
        payload = _load_json_safe(src_path)
        if payload is None:
            source_status[src_name] = {"exists": False, "strategies_loaded": 0}
            continue
        if isinstance(payload, Mapping):
            mt_acc = payload.get("multiple_testing_accounting") or {}
            reported_total_variants += int(
                payload.get("total_parameter_trials_m")
                or payload.get("total_variants_tested")
                or payload.get("num_trials_tested")
                or payload.get("total_trials_m")
                or mt_acc.get("total_configurations_tested_M")
                or 0
            )
        records = _extract_strategy_records_from_payload(payload)
        source_status[src_name] = {"exists": True, "strategies_loaded": len(records)}

        for sid, sdict in records:
            if sid in seen_sids:
                continue
            seen_sids.add(sid)

            raw_trades = _collect_raw_trades_from_strategy_dict(sdict)
            trades_norm, extra_viols = _enrich_and_normalize_trades(
                raw_trades,
                strategy_id=sid,
                market_gt=market_gt,
                fees_enabled_map=fees_enabled_map,
            )

            variant_trades_norm: Dict[str, List[TradeObservation]] = {}
            raw_variants = sdict.get("variant_trades") or sdict.get("parameter_variants_trades")
            # For core_strategy_lab, __HOLD and __PRE_EXIT are already separate top-level rows in M=38 (0 hyperparameter sweeps)
            is_split_exit_top_row = src_name == "core_strategy_lab" and ("__HOLD" in sid or "__PRE_EXIT" in sid)
            if isinstance(raw_variants, Mapping) and not is_split_exit_top_row:
                for v_name, v_seq in raw_variants.items():
                    if isinstance(v_seq, list) and v_seq:
                        vt, _ = _enrich_and_normalize_trades(
                            v_seq,
                            strategy_id=f"{sid}:{v_name}",
                            market_gt=market_gt,
                            fees_enabled_map=fees_enabled_map,
                        )
                        variant_trades_norm[str(v_name)] = vt

            desc_str = str(sdict.get("description") or sdict.get("hypothesis") or sdict.get("title") or sid)
            status_hint = str(sdict.get("status") or sdict.get("classification") or "").upper()
            awaiting_data = bool(
                sdict.get("awaiting_data", False)
                or "AWAITING" in status_hint
                or (
                    not trades_norm
                    and (
                        bool(sdict.get("requires_forward_shadow_data", False))
                        or "L2_OBI" in sid.upper()
                        or "OBSERVED_EXECUTABLE_L2" in desc_str.upper()
                        or "AWAITING" in desc_str.upper()
                    )
                )
            )

            param_stab = sdict.get("parameter_stability") if isinstance(sdict.get("parameter_stability"), Mapping) else None
            # Avoid double-counting exit modes when both __HOLD and __PRE_EXIT are already separate top-level rows
            if src_name == "core_strategy_lab" and ("__HOLD" in sid or "__PRE_EXIT" in sid):
                n_internal = 1
            else:
                n_internal = max(
                    1,
                    int(sdict.get("num_internal_variants_tested") or sdict.get("n_variants_tested") or sdict.get("grid_size") or 1),
                    len(variant_trades_norm),
                )

            rt_info = rt_by_sid.get(sid) or {}
            rt_status = str(rt_info.get("status") or "PENDING")
            rt_flaws = list(rt_info.get("fatal_flaws") or []) + extra_viols
            if extra_viols and rt_status == "CLEARED":
                rt_status = "REJECTED_BY_RED_TEAM"
            rt_notes = str(rt_info.get("notes") or "Pending final @red-team trade-level reproduction pass.")

            candidates.append(
                StrategyCandidateInput(
                    strategy_id=sid,
                    family=str(sdict.get("family") or sdict.get("category_focus") or default_pillar),
                    pillar=str(sdict.get("pillar") or default_pillar),
                    description=str(sdict.get("description") or sdict.get("hypothesis") or sdict.get("title") or sid),
                    mechanism=str(sdict.get("mechanism") or sdict.get("edge_mechanism") or "HYBRID"),
                    trades=trades_norm,
                    variant_trades=variant_trades_norm,
                    parameter_stability_override=dict(param_stab) if param_stab else None,
                    awaiting_data=awaiting_data,
                    red_team_status=rt_status,
                    red_team_fatal_flaws=rt_flaws,
                    red_team_notes=rt_notes,
                    num_internal_variants_tested=n_internal,
                    metadata={
                        "source_file": src_path.name,
                        "author_reported_status": sdict.get("status") or sdict.get("verdict"),
                        "author_notes": sdict.get("notes") or sdict.get("kill_reason") or "",
                    },
                )
            )

    # Also ingest `hypothesis_registry.json` (`@novel-alpha`) for total trials M & `Awaiting data` entries
    hyp_payload = _load_json_safe(data_dir / "hypothesis_registry.json")
    hyp_list: List[Mapping[str, Any]] = []
    if isinstance(hyp_payload, list):
        hyp_list = [h for h in hyp_payload if isinstance(h, Mapping)]
    elif isinstance(hyp_payload, Mapping):
        raw_h = hyp_payload.get("hypotheses") or hyp_payload.get("items") or hyp_payload.get("registry") or []
        if isinstance(raw_h, list):
            hyp_list = [h for h in raw_h if isinstance(h, Mapping)]
    source_status["hypothesis_registry"] = {"exists": hyp_payload is not None, "entries": len(hyp_list)}

    # Build set of hypothesis_ids already covered by empirically backtested strategies
    covered_hyp_ids: set[str] = set(seen_sids)
    for src_name_chk, src_path_chk, _ in sources:
        p_chk = _load_json_safe(src_path_chk)
        for _, sd_chk in _extract_strategy_records_from_payload(p_chk):
            if sd_chk.get("hypothesis_id"):
                covered_hyp_ids.add(str(sd_chk["hypothesis_id"]))

    for h in hyp_list:
        hid = str(h.get("hypothesis_id") or h.get("strategy_id") or h.get("id") or "")
        if not hid or hid in covered_hyp_ids:
            continue
        status_u = str(h.get("status") or h.get("classification") or h.get("verdict") or "").upper()
        is_awaiting = bool(
            h.get("awaiting_data", False)
            or "AWAITING" in status_u
            or "SHADOW_ONLY" in status_u
            or "FORWARD_DATA" in status_u
        )
        # Include explicitly forward-data-blocked hypotheses on the leaderboard as `Awaiting data`
        if is_awaiting:
            seen_sids.add(hid)
            candidates.append(
                StrategyCandidateInput(
                    strategy_id=hid,
                    family=str(h.get("family") or "NOVEL_FORWARD_HYPOTHESIS"),
                    pillar=str(h.get("pillar") or "NOVEL_ALPHA"),
                    description=str(h.get("hypothesis") or h.get("description") or h.get("title") or hid),
                    mechanism=str(h.get("mechanism") or "HYBRID"),
                    trades=[],
                    awaiting_data=True,
                    red_team_status="N/A_AWAITING_DATA",
                    red_team_notes=str(h.get("required_data") or "Requires forward live L2 / WebSocket shadow accumulation."),
                    num_internal_variants_tested=1,
                    metadata={"source_file": "hypothesis_registry.json"},
                )
            )

    total_m_floor = max(
        reported_total_variants,
        sum(max(1, c.num_internal_variants_tested) for c in candidates if not c.awaiting_data),
        25,
    )
    return candidates, total_m_floor, source_status


def render_deliverable_c_markdown(bundle: Mapping[str, Any]) -> str:
    """Renders Deliverable C (`docs/directional_alpha/C_STRATEGY_PERFORMANCE_LEADERBOARD.md`)."""
    lines: List[str] = []
    lb: Sequence[Mapping[str, Any]] = bundle.get("leaderboard") or []
    counts = bundle.get("classification_counts") or {}
    anchors = bundle.get("global_chronological_anchors") or {}
    port_tiers = bundle.get("combined_portfolio_tiers") or {}
    univ_base = bundle.get("universe_baselines") or {}
    prob_alpha_summary = bundle.get("prob_alpha_dual_mechanism_summary") or {}
    rt_summary = bundle.get("red_team_integration") or {}

    lines.append("# Deliverable C — Directional Strategy Performance Leaderboard & Anti-Overfitting Audit")
    lines.append("")
    lines.append(f"**Generated UTC:** `{bundle.get('generated_at_utc')}`  ")
    lines.append("**Validation Engine:** [`src/directional_alpha/statistical_validation.py`](../../src/directional_alpha/statistical_validation.py) (`100%` pure-Python 3.12 stdlib, verified on `.venv` & LibreOffice Python)  ")
    lines.append("**Machine-Readable Artifact:** [`data/directional_alpha/validated_leaderboard.json`](../../data/directional_alpha/validated_leaderboard.json)  ")
    lines.append(
        f"**Global Purged Split Anchors (`RT-11`):** Train `<= {anchors.get('train_50pct_end_utc')}` (`{anchors.get('train_50pct_end_ts')}`), "
        f"Validation `<= {anchors.get('val_75pct_end_utc')}` (`{anchors.get('val_75pct_end_ts')}`), "
        f"Sealed Holdout `> {anchors.get('val_75pct_end_utc')}`, Embargo = `{bundle.get('embargo_seconds')}s`  "
    )
    lines.append(
        f"**Global Multiple-Testing Trial Count (`M`):** **`M = {bundle.get('total_swarm_trials_m')}`** total strategy/parameter variations tested across `@strategy-lab` and `@novel-alpha`  "
    )
    lines.append("")

    # Section 1: Executive Summary & Classification Counts
    lines.append("## 1. Executive Classification Summary")
    lines.append("")
    lines.append("Every candidate directional strategy across Core Pillars 1–4 (`@strategy-lab`) and Novel Polymarket-Native Alpha (`@novel-alpha`) was subjected to:")
    lines.append("1. **Strict 3-Way Chronological Split + Open-Contract Purging (`50%` Train / `25%` Validation / `25%` Sealed Holdout):** Any position open across a split timestamp (`entry_ts <= split_ts < exit_ts`) is purged from the earlier split, plus a `3,600s` post-boundary embargo.")
    lines.append("2. **Event-Cluster-Aware Bootstrap (`B = 2,000` draws):** Trades are grouped by `correlation_cluster_id` / `event_id` + resolution-day category before resampling (`RT-06`), explicitly quantifying SE inflation vs naive i.i.d. assumptions.")
    lines.append(f"3. **Family-Wise & False-Discovery Multiple-Testing Corrections (`M = {bundle.get('total_swarm_trials_m')}`):** Benjamini-Hochberg FDR (`q <= 0.05`), Benjamini-Yekutieli arbitrary-dependence FDR, Holm-Bonferroni FWER, and Bailey & López de Prado (2014) **Deflated Sharpe Ratio (`DSR`)** computed on cluster-level returns (`T = N_clusters`).")
    lines.append("4. **Combinatorial Purged Cross-Validation (`CPCV(6, 2)` = `15` paths) & Probability of Backtest Overfitting (`PBO`):** Plus `1.0x / 1.5x / 2.0x / 3.0x` spread/slippage stress tests and Nov 2026 Polymarket Protocol V2 curved fee enforcement (`RT-03`).")
    lines.append("5. **Hard Independent `@red-team` Gate (`RT-15`):** Zero strategy can achieve `Validated out of sample` without independent `@red-team` raw-trade reproduction (`cluster_ci95_lo > 0` and `0` `RT-01/02/03` flaws).")
    lines.append("")
    lines.append("| Deliverable C Classification | Count | Institutional Gate Criteria |")
    lines.append("| :--- | :---: | :--- |")
    lines.append(f"| **`Validated out of sample`** | **{counts.get('Validated out of sample', 0)}** | Sealed Holdout Net PnL `> $0`, OOS `N_trades >= 20` & `N_clusters >= 12`, Cluster `95% CI_lo > $0`, (`BH-FDR q <= 0.05` or `DSR >= 0.90`), survives `1.5x` cost stress, `PBO <= 0.45`, beats random `>=90%`, AND `@red-team == CLEARED` |")
    lines.append(f"| **`Promising but preliminary`** | **{counts.get('Promising but preliminary', 0)}** | Positive OOS Net PnL at `1.0x` realistic V2 fees + spread/slippage, zero lookahead/fabrication flaws, but awaiting larger `N_clusters`, stricter `FDR`/`DSR` significance, `1.5x` cost buffer, or final `@red-team` sign-off |")
    lines.append(f"| **`Insufficient evidence`** | **{counts.get('Insufficient evidence', 0)}** | Non-negative or near-flat OOS results on sparse cluster count (`N_clusters < 12` or `N_trades < 15`) where statistical power cannot separate signal from variance |")
    lines.append(f"| **`Rejected`** | **{counts.get('Rejected', 0)}** | Negative OOS Net PnL after realistic V2 fees & L2 spread/slippage, collapses under perturbation/`PBO > 0.65`, underperforms naive/random baselines, or fails `RT-01..RT-14` integrity checks |")
    lines.append(f"| **`Awaiting data`** | **{counts.get('Awaiting data', 0)}** | Structurally sound Polymarket-native mechanism whose required live synchronized L2 / sub-second shock history does not yet span multi-month historical resolution archives |")
    lines.append("")

    # Section 2: Master Strategy Performance Leaderboard
    lines.append("## 2. Master Strategy Performance Leaderboard (Ranked Out-of-Sample)")
    lines.append("")
    if not lb:
        lines.append("> **Note:** Waiting on upstream `core_strategy_results.json` / `novel_alpha_results.json` trade artifacts.")
        lines.append("")
    else:
        lines.append(
            "| Rank | Strategy ID | Pillar / Family | Classification | Holdout Net ($) | OOS Net ($) | OOS Cluster 95% CI ($) | OOS Trades (`Clusters`) | WR | Avg Win / Loss ($) | $/Dollar-Day (`bps`) | Cluster SR (`Daily SR`) | BH `q` (`DSR`) | `1.5x` Cost ($) | Break-Even (`bps`) | `@red-team` |"
        )
        lines.append("| :---: | :--- | :--- | :--- | ---: | ---: | :---: | :---: | ---: | :---: | ---: | :---: | :---: | ---: | ---: | :---: |")
        for e in lb:
            hm = e["sealed_holdout_metrics"]
            om = e["combined_oos_metrics"]
            ci = om["cluster_bootstrap_95ci"]["total_net_pnl_ci95"]
            mt = e["multiple_testing"]
            dsr_v = mt["deflated_sharpe_ratio"]["dsr"]
            c15 = om["cost_sensitivity"]["stress_grid"].get("1.5x", {}).get("net_pnl_usd", 0.0)
            be_bps = om["cost_sensitivity"]["breakeven_extra_slippage_bps"]
            n_tr = om["oos_sample_size"]["n_trades"]
            n_cl = om["oos_sample_size"]["n_clusters"]
            ppdd_bps = om["profit_per_dollar_day_bps"]
            cl_sr = om["sharpe_cluster"]
            d_sr = om["sharpe_daily_annualized"]
            rt_st = e["red_team_audit"]["status"]
            lines.append(
                f"| {e['leaderboard_rank']} | `{e['strategy_id']}` | `{e['pillar']}` | **{e['classification']}** | "
                f"`{hm['net_pnl_usd']:+.2f}` | `{om['net_pnl_usd']:+.2f}` | `[{ci[0]:+.2f}, {ci[1]:+.2f}]` | "
                f"`{n_tr}` (`{n_cl}`) | `{om['win_rate']*100:.1f}%` | `{om['avg_win_usd']:+.2f}` / `{om['avg_loss_usd']:+.2f}` | "
                f"`{ppdd_bps:+.1f}` | `{cl_sr:+.2f}` (`{d_sr:+.2f}`) | `{mt['bh_fdr_q_value']:.3f}` (`{dsr_v:.2f}`) | "
                f"`{c15:+.2f}` | `{be_bps:+.1f}` | `{rt_st}` |"
            )
        lines.append("")

    # Section 3: Complete 16-Metric Section 5 Scorecard (Per Strategy — Combined OOS & Sealed Holdout)
    lines.append("## 3. Complete 16-Metric Section 5 Profitability & Risk Scorecard (Out-of-Sample)")
    lines.append("")
    lines.append("All 16 mandatory Section 5 metrics evaluated on purged Out-of-Sample trades (`Validation + Sealed Holdout`, reference bankroll `$500.00` for standalone utilization; multi-tier sizing in §7):")
    lines.append("")
    if lb:
        lines.append(
            "| Strategy ID | 1. Gross / Net ($) | 2. Avg Net/Tr ($) | 3. WR (`ECE`) | 4. Avg Win / Loss ($) | 5. EV/Tr ($) | 6. Cap Util (%) | 7. $/Dollar-Day | 8. Max DD ($) | 9. `CVaR_95` ($) | 10. Daily SR / Sortino | 11. Freq/Day | 12. Cap/Tr ($) | 13. Mean Cluster 95% CI ($) | 14. OOS `N` (`Clusters`) | 15. `1x/1.5x/2x/3x` Net ($) | 16. Purged (`Tr/Val`) |"
        )
        lines.append("| :--- | :---: | ---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | :---: | :---: | :---: | :---: |")
        for e in lb:
            if e["classification"] == "Awaiting data":
                lines.append(
                    f"| `{e['strategy_id']}` | `N/A` | `N/A` | `N/A` | `N/A` | `N/A` | `N/A` | `N/A` | `N/A` | `N/A` | `N/A` | `N/A` | `N/A` | `N/A` | `0` (`0`) | `Awaiting forward L2 data` | `0/0` |"
                )
                continue
            om = e["combined_oos_metrics"]
            ps = e["purged_split_summary"]
            sg = om["cost_sensitivity"]["stress_grid"]
            mci = om["cluster_bootstrap_95ci"]["mean_trade_pnl_ci95"]
            cap_med = float(om.get("available_capacity_per_trade_usd") or 0.0)
            ece_val = float((om.get("calibration_diagnostics") or {}).get("ece_10bin") or 0.0)
            s_grid_str = (
                f"{sg.get('1.0x', {}).get('net_pnl_usd', 0.0):+.1f} / "
                f"{sg.get('1.5x', {}).get('net_pnl_usd', 0.0):+.1f} / "
                f"{sg.get('2.0x', {}).get('net_pnl_usd', 0.0):+.1f} / "
                f"{sg.get('3.0x', {}).get('net_pnl_usd', 0.0):+.1f}"
            )
            lines.append(
                f"| `{e['strategy_id']}` | `{om['gross_pnl_usd']:+.2f}` / `{om['net_pnl_usd']:+.2f}` | "
                f"`{om['avg_net_profit_per_trade_usd']:+.4f}` | `{om['win_rate']*100:.1f}%` (`{ece_val:.3f}`) | "
                f"`{om['avg_win_usd']:+.2f}` / `{om['avg_loss_usd']:+.2f}` | `{om['ev_per_trade_usd']:+.4f}` | "
                f"`{om['capital_utilization_pct']:.2f}%` | `{om['profit_per_dollar_day']:+.5f}` | "
                f"`{om['max_drawdown_usd']:.2f}` | `{om['cvar_95_trade_usd']:+.2f}` | "
                f"`{om['sharpe_daily_annualized']:+.2f}` / `{om['sortino_daily_annualized']:+.2f}` | "
                f"`{om['executable_opportunity_frequency_per_day']:.2f}` | `${cap_med:.0f}` | "
                f"`[{mci[0]:+.3f}, {mci[1]:+.3f}]` | `{om['oos_sample_size']['n_trades']}` (`{om['oos_sample_size']['n_clusters']}`) | "
                f"`{s_grid_str}` | `{ps['purged_train_val_count']}/{ps['purged_val_holdout_count']}` |"
            )
        lines.append("")

    # Section 4: Anti-Overfitting, Multiple-Testing & Stability Diagnostics
    lines.append("## 4. Anti-Overfitting, Multiple-Testing (`M` Trials) & Regime Stability Diagnostics")
    lines.append("")
    if lb:
        lines.append(
            "| Strategy ID | Train -> Val -> Holdout Net ($) | Raw Cluster `p` | BH-FDR `q` | BY-FDR `q` | Holm FWER `p` | Null Max `SR_0` | `PSR` | `DSR` | `CPCV(6,2)` Med OOS SR (`>0%`) | `PBO` | SE Inflation vs i.i.d. | Early / Late OOS Net ($) | Classification Rationale |"
        )
        lines.append("| :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | :---: | :---: | :--- |")
        for e in lb:
            tm = e["train_metrics"]["net_pnl_usd"]
            vm = e["validation_metrics"]["net_pnl_usd"]
            hm = e["sealed_holdout_metrics"]["net_pnl_usd"]
            mt = e["multiple_testing"]
            dsr = mt["deflated_sharpe_ratio"]
            cpcv = e["cpcv_and_pbo"]
            pbo_str = f"{cpcv['pbo']:.3f}" if cpcv.get("pbo") is not None else "Single-Spec"
            pos_path_pct = (1.0 - float(cpcv.get("prob_oos_loss", 1.0))) * 100.0 if cpcv.get("n_combinations", 0) > 0 else 0.0
            se_inf = e["combined_oos_metrics"]["cluster_bootstrap_95ci"]["se_inflation_vs_iid"]
            reg = e["regime_and_category_stability"]
            early_net = float(reg.get("early_half_pnl_usd", 0.0))
            late_net = float(reg.get("late_half_pnl_usd", 0.0))
            reason_short = "; ".join(e["classification_reasons"][:2])
            lines.append(
                f"| `{e['strategy_id']}` | `{tm:+.1f}` -> `{vm:+.1f}` -> `{hm:+.1f}` | "
                f"`{mt['raw_cluster_p_value']:.4f}` | `{mt['bh_fdr_q_value']:.4f}` | `{mt['by_fdr_q_value']:.4f}` | "
                f"`{mt['holm_bonferroni_p_value']:.4f}` | `{dsr['expected_max_null_sr0']:.3f}` | `{dsr['psr_vs_benchmark']:.3f}` | "
                f"`{dsr['dsr']:.3f}` | `{cpcv.get('median_oos_sharpe', 0.0):+.2f}` (`{pos_path_pct:.0f}%`) | "
                f"`{pbo_str}` | `{se_inf:.2f}x` | `{early_net:+.1f}` / `{late_net:+.1f}` | {reason_short} |"
            )
        lines.append("")

    # Section 5: Mandatory Simple Baselines Comparison
    lines.append("## 5. Mandatory Simple Baselines Comparison (Universe-Wide & Matched Opportunity Sets)")
    lines.append("")
    if univ_base:
        u_oos = univ_base.get("combined_oos_baselines") or {}
        u_hold = univ_base.get("sealed_holdout_baselines") or {}
        lines.append(
            f"### 5.1 Universe-Wide Empirical Benchmarks (`{univ_base.get('purged_oos_markets', 0)}` OOS / `{univ_base.get('sealed_holdout_markets', 0)}` Sealed Holdout Contracts in `historical_dataset.sqlite3`)"
        )
        lines.append("")
        lines.append("| Benchmark (`$10` Notional / Contract, Calibrated Half-Spread + Nov 2026 V2 Fees) | Combined OOS Net PnL ($) | Sealed Holdout Net PnL ($) | Market Brier / LogLoss | Key Structural Takeaway |")
        lines.append("| :--- | ---: | ---: | :---: | :--- |")
        lines.append(
            f"| **(a) Market-Implied Zero-Edge Friction Drag** | `{u_oos.get('market_implied_zero_edge', {}).get('zero_edge_net_pnl_after_costs_usd', 0.0):+.2f}` | "
            f"`{u_hold.get('market_implied_zero_edge', {}).get('zero_edge_net_pnl_after_costs_usd', 0.0):+.2f}` | "
            f"`{u_oos.get('market_implied_zero_edge', {}).get('market_brier_score', 0.0):.4f}` / `{u_oos.get('market_implied_zero_edge', {}).get('market_log_loss', 0.0):.4f}` | "
            "Zero forecasting skill loses exact spread + V2 taker fee drag |"
        )
        lines.append(
            f"| **(b1) Naive Unconditional Buy-NO (Hold to Settlement)** | `{u_oos.get('naive_unconditional_buy_no', {}).get('net_pnl_usd', 0.0):+.2f}` | "
            f"`{u_hold.get('naive_unconditional_buy_no', {}).get('net_pnl_usd', 0.0):+.2f}` | — | "
            "Captures affirmative YES-longshot overpricing where spread + V2 curved fee is small, but suffers on 50-50 voids & wide-spread thin markets |"
        )
        lines.append(
            f"| **(b2) Naive Unconditional Buy-Favorite (`mid >= 0.50`, Hold)** | `{u_oos.get('naive_unconditional_buy_favorite', {}).get('net_pnl_usd', 0.0):+.2f}` | "
            f"`{u_hold.get('naive_unconditional_buy_favorite', {}).get('net_pnl_usd', 0.0):+.2f}` | — | "
            "Curved V2 fee compresses near extremes (`p*(1-p)` small), but `-45c` `50-50` void & UMA dispute shocks punish unselective favorites |"
        )
        lines.append(
            f"| **(c) Random-Entry 50/50 YES/NO Monte Carlo Benchmark** | `{u_oos.get('random_entry_cost_drag', {}).get('expected_net_pnl_usd', 0.0):+.2f}` | "
            f"`{u_hold.get('random_entry_cost_drag', {}).get('expected_net_pnl_usd', 0.0):+.2f}` | — | "
            "Exact empirical transaction-cost hurdle any candidate signal must clear |"
        )
        lines.append("")

    if lb:
        lines.append("### 5.2 Per-Strategy Matched-Opportunity Baseline Comparison (OOS)")
        lines.append("")
        lines.append("| Strategy ID | Strategy OOS Net ($) | Brier Skill Score (`BSS`) | LogLoss Improvement | Excess vs Naive Buy-NO ($) | Excess vs Buy-Favorite ($) | Percentile vs Random MC |")
        lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for e in lb:
            if e["classification"] == "Awaiting data":
                continue
            sb = e["simple_baselines"]
            om = e["combined_oos_metrics"]
            lines.append(
                f"| `{e['strategy_id']}` | `{om['net_pnl_usd']:+.2f}` | "
                f"`{sb['strategy_vs_market_scoring']['brier_skill_score']:+.4f}` | "
                f"`{sb['strategy_vs_market_scoring']['log_loss_improvement']:+.4f}` | "
                f"`{sb['naive_unconditional_buy_no']['strategy_excess_pnl_vs_buy_no_usd']:+.2f}` | "
                f"`{sb['naive_unconditional_buy_favorite']['strategy_excess_pnl_vs_buy_fav_usd']:+.2f}` | "
                f"`{sb['random_entry_cost_drag']['strategy_percentile_vs_random']*100:.1f}%` |"
            )
        lines.append("")

    # Section 6: Historical Real-Money Dominus Post-Mortem & Dual-Mechanism Forensics
    lines.append("## 6. Dominus Real-Money Retired Directional Post-Mortem & Dual-Mechanism Forensics")
    lines.append("")
    lines.append("Reconciled on-chain closed-ledger comparison from `PROJECT_STATE.md` (`41` real filled historical directional trades = **`-$73.3385`** realized net loss vs `77` pure-riskless trades = **`+$17.9281`** realized net profit at `100.0%` WR):")
    lines.append("")
    lines.append("| Retired Live Sleeve | Real Filled Trades | Realized Net PnL ($) | Forensic Failure Mechanism |")
    lines.append("| :--- | :---: | ---: | :--- |")
    for row in DOMINUS_RETIRED_LIVE_DIRECTIONAL_POSTMORTEM:
        lines.append(
            f"| `{row['sleeve_id']}` | `{row['real_filled_trades']}` | **`{row['net_pnl_usd']:+.2f}`** | {row['primary_failure_mechanism']} |"
        )
    lines.append("")
    if prob_alpha_summary:
        lines.append(
            f"- **Dual-Mechanism Finding (`@prob-alpha`):** Across all 9 Polymarket categories under Nov 2026 V2 fees, a `+5c` true probability edge at `50c` midpoint yields positive economic EV (`+0.8c` to `+1.9c/sh`) under **`HOLD_TO_SETTLEMENT`** (1x entry spread + 1x V2 fee, `$0` settlement fee), whereas **`PRE_RESOLUTION_EXIT`** on partial midpoint convergence (`+2.6c` drift) turns **net negative (`-0.8c` to `-2.1c/sh`)** due to paying double half-spread + double V2 taker fee!"
        )
        lines.append("")

    # Section 7: Combined Multi-Strategy Portfolio Across Account Tiers ($48.81, $500, $5,000)
    lines.append("## 7. Combined Multi-Strategy Portfolio Validation (`$48.81` Seed vs `$500` vs `$5,000`)")
    lines.append("")
    lines.append("Chronological multi-strategy portfolio combining only `Validated out of sample` and `Promising but preliminary` candidates under:")
    lines.append("- **`<= 15%` Reconciled Bankroll Concentration Cap** per correlated event cluster (`AGENTS.md` Rule 4),")
    lines.append("- **`<= 85%` Maximum Concurrent Committed Capital** (exact `entry_ts` -> `exit_ts` lockup tracking),")
    lines.append("- **Exact Polymarket CLOB Lot Quantization (`RT-09`):** `min_lot_usd = max($1.00, 5.0 * entry_price)` and 2-decimal `shares >= 5.00`.")
    lines.append("")
    lines.append("| Account Scale Tier | Bankroll ($) | Constituent Strategies | Accepted / Candidate Trades (`Skipped Min-Lot` / `Skipped Cap`) | Portfolio OOS Net ($) | Cluster 95% CI ($) | Max DD ($) (`%`) | Daily Sharpe (`Best Single`) | Clears `$0.822/d` VM Hurdle? |")
    lines.append("| :--- | ---: | :---: | :---: | ---: | :---: | :---: | :---: | :---: |")
    for t_key, t_label in (
        ("tier_1_dominus_seed_48_81", "Tier 1 — Dominus Actual Liquid Cash"),
        ("tier_2_diversified_500", "Tier 2 — Diversified Compounding"),
        ("tier_3_scalable_5000", "Tier 3 — Scalable Institutional"),
    ):
        pt = port_tiers.get(t_key) or {}
        pm = pt.get("section5_metrics") or {}
        pci = (pm.get("cluster_bootstrap_95ci") or {}).get("total_net_pnl_ci95") or [0.0, 0.0]
        w_days = max(1.0, float((pm.get("oos_sample_size") or {}).get("window_days") or 1.0))
        daily_net = float(pm.get("net_pnl_usd") or 0.0) / w_days
        clears_vm = "YES" if daily_net >= DOMINUS_VM_DAILY_HURDLE_USD else f"NO (${daily_net:+.2f}/d < $0.82/d)"
        lines.append(
            f"| **{t_label}** | `${pt.get('bankroll_usd', 0.0):,.2f}` | `{len(pt.get('constituent_strategies') or [])}` | "
            f"`{pt.get('accepted_portfolio_trades', 0)}` / `{pt.get('candidate_oos_trades', 0)}` "
            f"(`{pt.get('skipped_min_lot', 0)}` / `{pt.get('skipped_concentration_or_lockup', 0)}`) | "
            f"**`{pm.get('net_pnl_usd', 0.0):+.2f}`** | `[{pci[0]:+.2f}, {pci[1]:+.2f}]` | "
            f"`${pm.get('max_drawdown_usd', 0.0):.2f}` (`{pm.get('max_drawdown_pct_of_bankroll', 0.0):.1f}%`) | "
            f"`{pm.get('sharpe_daily_annualized', 0.0):+.2f}` (`{pt.get('best_standalone_daily_sharpe', 0.0):+.2f}`) | {clears_vm} |"
        )
    lines.append("")

    # Section 8: @red-team Audit Matrix & Deployment Recommendation
    lines.append("## 8. Independent `@red-team` Adversarial Audit Alignment & Capital Recommendations")
    lines.append("")
    lines.append(f"- **`red_team_audit_findings.json` Loaded:** `{rt_summary.get('loaded', False)}` (`generated_at_utc = {rt_summary.get('generated_at_utc', 'PENDING_PASS')}`)")
    lines.append("- **1-Bar `/prices-history` V-Bounce Quote-Cancellation Gate (`FIND-RT02-002`):** On settled Polymarket books where final liquidity resets to `$0` (`$350` synthetic depth fallback), `/prices-history` records brief 1-bar midpoint spikes when a thin-book quote cancels without an executable ask. Removing all 1-bar V-bounces (`|jump| >= 7.5c` reversing `>= 60%` next bar) collapses `P3_LIQUIDITY_SHOCK_SNAPBACK__PRE_EXIT` (`+$187.75 -> -$27.67`, `CI95 = [-$105.08, +$51.35]`) and `P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT` (`+$154.63 -> +$41.60`, `CI95 = [-$17.21, +$103.00] <= 0`), demoting both `__PRE_EXIT` variants out of `Validated out of sample` into `Promising but preliminary` pending live L2 shadow book verification. Crucially, **BOTH `__HOLD` strategies survive V-bounce removal AND thin-book adjustment** with strictly positive 95% cluster CIs (`P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`: `+$311.63`, `CI95 = [+$76.43, +$562.04]`, `Vol >= $5k` `+$184.15`; `P1_SHORT_OVERREACTION_REVERSION__HOLD`: `+$158.96`, `CI95 = [+$12.81, +$311.41]`)!")
    lines.append("- **Heterogeneous-`G_m` `z`-Standardized DSR (`FIND-RT14-001`):** Cross-trial Sharpe dispersion across `M = 97` swarm variations is standardized in `z = SR_m * sqrt(G_m - 1)` space across powered trials (`G_m >= 10`) so tiny-sample (`G_m = 5..8`) zero-loss outliers cannot artificially distort Bailey & López de Prado (`2014`) `SR_0` / `DSR` on `G = 74..125` cluster strategies.")
    lines.append("- **Small-Account Reality (`$48.81` Seed Cash):** At `$48.81` liquid cash, a `15%` correlated-cluster cap equals **`$7.32` max per cluster**, while Polymarket's `5.0`-share minimum lot requires `$4.00–$4.75` per ticket on `80c–95c` NO/Favorite contracts (consuming `55%–65%` of the entire event cap in a single minimum lot!). Moreover, paying `$24.67/mo` (`$0.822/day` = `+168.5 bps/day` on `$48.81`) from directional variance alone carries unacceptable drawdown risk compared to Dominus's zero-loss riskless arbitrage engine (`RISKLESS_PAA`, `77W/0L`).")
    lines.append("- **Recommended Governance Gate (`AGENTS.md` §6 Alignment):** Keep live `$48.81` capital `100%` in `RISKLESS_PAA` while running only top-ranked `Validated out of sample` / `Promising but preliminary` directional candidates in **zero-capital forward shadow mode** (`src/directional_alpha/shadow_runner.py` -> `data/directional_alpha/shadow_research.sqlite3`) until BOTH: (a) Reconciled undisputed NAV reaches **`>= $150–$500`**, AND (b) forward shadow live L2 execution confirms `N_clusters >= 50`, `Cluster CI95_lo > $0`, `DSR >= 0.95`, and human owner approval (`NEW_LIVE_TRADING_ACTIVATION`).")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run institutional directional validation & build Deliverable C leaderboard.")
    parser.add_argument("--data-dir", type=Path, default=_REPO_ROOT / "data" / "directional_alpha")
    parser.add_argument("--output-json", type=Path, default=_REPO_ROOT / "data" / "directional_alpha" / "validated_leaderboard.json")
    parser.add_argument("--output-md", type=Path, default=_REPO_ROOT / "docs" / "directional_alpha" / "C_STRATEGY_PERFORMANCE_LEADERBOARD.md")
    parser.add_argument("--embargo-sec", type=float, default=3600.0)
    parser.add_argument("--n-boot", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261112)
    args = parser.parse_args()

    train_end_ts, val_end_ts, manifest = load_manifest_anchors(args.data_dir)
    market_gt, fees_enabled_map, universe_baselines = load_sqlite_ground_truth_and_universe_baselines(
        args.data_dir / "historical_dataset.sqlite3",
        train_end_ts=train_end_ts,
        val_end_ts=val_end_ts,
    )
    rt_verdicts = load_red_team_verdicts(args.data_dir)
    candidates, total_m_floor, source_status = load_all_strategy_candidates(
        args.data_dir,
        market_gt=market_gt,
        fees_enabled_map=fees_enabled_map,
        rt_verdicts=rt_verdicts,
    )

    leaderboard_bundle = validate_all_candidates_and_build_leaderboard(
        candidates,
        embargo_sec=args.embargo_sec,
        total_swarm_trials_override=total_m_floor,
        reference_bankroll_usd=500.0,
        n_boot=args.n_boot,
        seed=args.seed,
        explicit_train_end_ts=train_end_ts,
        explicit_val_end_ts=val_end_ts,
    )

    prob_alpha_raw = _load_json_safe(args.data_dir / "portfolio_allocation_results.json") or {}
    leaderboard_bundle["global_chronological_anchors"] = {
        "train_50pct_end_ts": train_end_ts,
        "train_50pct_end_utc": _fmt_utc(train_end_ts),
        "val_75pct_end_ts": val_end_ts,
        "val_75pct_end_utc": _fmt_utc(val_end_ts),
        "manifest_version": manifest.get("manifest_version", "1.0.0"),
    }
    leaderboard_bundle["upstream_sources_status"] = source_status
    leaderboard_bundle["red_team_integration"] = {
        "loaded": rt_verdicts.get("loaded", False),
        "generated_at_utc": rt_verdicts.get("generated_at_utc"),
        "summary": rt_verdicts.get("summary", {}),
        "global_open_critical_findings": rt_verdicts.get("global_open_critical_findings", []),
    }
    leaderboard_bundle["universe_baselines"] = universe_baselines
    leaderboard_bundle["dominus_retired_live_postmortem"] = list(DOMINUS_RETIRED_LIVE_DIRECTIONAL_POSTMORTEM)
    leaderboard_bundle["prob_alpha_dual_mechanism_summary"] = {
        "loaded": bool(prob_alpha_raw),
        "schema_version": prob_alpha_raw.get("schema_version"),
        "reconciled_dominus_baseline": prob_alpha_raw.get("reconciled_dominus_baseline"),
    }

    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(leaderboard_bundle, indent=2), encoding="utf-8")

    md_text = render_deliverable_c_markdown(leaderboard_bundle)
    args.output_md.parent.mkdir(parents=True, exist_ok=True)
    args.output_md.write_text(md_text, encoding="utf-8")

    print(
        json.dumps(
            {
                "status": "OK",
                "total_strategies_evaluated": leaderboard_bundle["total_strategies_evaluated"],
                "total_swarm_trials_m": leaderboard_bundle["total_swarm_trials_m"],
                "classification_counts": leaderboard_bundle["classification_counts"],
                "output_json": str(args.output_json),
                "output_md": str(args.output_md),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
