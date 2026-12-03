"""
DOMINUS — RISKLESS FULL THROTTLE
Multi-Cycle Live Shadow & Research Runner (`scripts/run_dominus_full_throttle.py`)

Owned exclusively by `@pipeline-shadow`.

Executes the 10-Stage Full-Throttle Opportunity Pipeline across `DISCOVERY_CYCLE`,
`FAST_CYCLE`, and `RESEARCH_CYCLE` against live public Polymarket Gamma `/events/keyset`
and batched CLOB `POST /books` endpoints (`< 180 MiB` RSS swapless-host safe),
updating `data/full_throttle/pipeline/*` and rendering `FULL_THROTTLE_DASHBOARD.md`.
"""

from __future__ import annotations

import os

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
os.environ.setdefault("MALLOC_ARENA_MAX", "2")
os.environ.setdefault("MALLOC_TRIM_THRESHOLD_", "65536")

import argparse
import ctypes
import gc
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.generate_full_throttle_dashboard import generate_dashboard_files
from src.polymarket_research.full_throttle_pipeline import (
    DEFAULT_LIVE_RECONCILED_NAV_USD,
    ExecutionMode,
    ExecutionModeGateConfig,
    FullThrottlePipeline,
    PipelineConfig,
)

_KMIA_FROZEN_MARKETS = frozenset({"6707502", "6707503"})
_QUARANTINED_SLEEVES_SET = frozenset({
    "M4_SHOCK_STRIKE_CATCHUP",
    "W2_ENSEMBLE_VALUE",
    "W2_MAKER_OVERROUND",
    "M1_SVI_MAKER_SCALP",
    "M2_STRIKE_CONVERGENCE",
    "P1_PREOPEN_MAKER_STRADDLE",
    "B1_CONVEX_TAIL_YES",
    "B4_TOUCHED_BARRIER_WICK_LOCK",
    "ZERO_FEE_MAKER_ANCHOR_BOX",
    "SLEEVE_XRP_V392_SHADOW",
    "D1_MAKER_ANCHOR_BOX",
    "ZF_INTRADAY_MAKER_BOX",
    "SHADOW_PHASE3A_MAKER",
    "NR_CONV_NO_BASKET_ARB",
    "V8_FLASH_SPLIT_OVERROUND",
    "V8FLOVR_FLASH_OVERROUND",
})
_RETIRED_OR_NON_RL_MARKERS = (
    "SLEEVE_1",
    "SOC2",
    "LATTICE",
    "DIRECTIONAL",
    "OFI",
    "MEAN_REV",
    "V8_FLASH",
    "V8FLOVR",
    "QUARANTINED",
    "MANUAL_WRITEOFF",
    "UMA_DISPUTE",
)


def _release_allocator_memory() -> None:
    gc.collect()
    if sys.platform.startswith("linux"):
        try:
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception:
            pass


def _is_disputed_kmia_position(pos: Dict[str, Any]) -> bool:
    if not isinstance(pos, dict):
        return False
    if bool(pos.get("uma_disputed")) or bool(pos.get("d001_frozen")) or str(pos.get("umaResolutionStatus") or "").strip().lower() == "disputed":
        return True
    mid = str(pos.get("market_id") or pos.get("condition_id") or "").strip()
    if mid in _KMIA_FROZEN_MARKETS:
        return True
    blob = " ".join(
        str(pos.get(k) or "")
        for k in ("slug", "question", "title", "strategy_id", "sleeve", "id")
    ).upper()
    return ("KMIA" in blob) and ("6707502" in blob or "6707503" in blob or "NOV 7" in blob or "DISPUT" in blob)


def _summarize_closed_pure_riskless_positions(closed: Any) -> Optional[Dict[str, Any]]:
    """Summarize pure-riskless closed ledger stats without retaining the full closed_positions list in RAM."""
    if not isinstance(closed, list) or not closed:
        return None
    rl_w = 0
    rl_l = 0
    rl_pnl = 0.0
    rl_fees = 0.0
    for rec in closed:
        if not isinstance(rec, dict):
            continue
        status_u = str(rec.get("status") or "").strip().upper()
        if status_u in {"NOT_EXECUTED", "ZERO_FILL_IGNORED", "CANCELLED"}:
            continue
        sh_raw = rec.get("shares") if rec.get("shares") is not None else rec.get("filled_shares")
        if sh_raw is not None and float(sh_raw or 0.0) <= 0.0:
            continue
        sid_u = str(
            rec.get("strategy_id") or rec.get("sleeve") or rec.get("alpha_id") or rec.get("reason") or ""
        ).upper()
        if sid_u in _QUARANTINED_SLEEVES_SET or any(m in sid_u for m in _RETIRED_OR_NON_RL_MARKERS):
            continue
        mid = str(rec.get("market_id") or rec.get("condition_id") or "").strip()
        rec_blob_u = " ".join(
            str(rec.get(k) or "")
            for k in ("question", "title", "slug", "reason", "umaResolutionStatus", "trade_id", "id")
        ).upper()
        if (
            mid in _KMIA_FROZEN_MARKETS
            or bool(rec.get("uma_disputed"))
            or bool(rec.get("is_disputed_kmia"))
            or ("DISPUT" in rec_blob_u and "KMIA" in rec_blob_u)
            or ("KMIA" in rec_blob_u and ("NOV 7" in rec_blob_u or "6707502" in rec_blob_u or "6707503" in rec_blob_u))
        ):
            continue
        pnl = float(
            rec.get("net_pnl_usd")
            or rec.get("realized_pnl_usd")
            or rec.get("realized_pnl")
            or rec.get("pnl_usd")
            or 0.0
        )
        fees = float(
            rec.get("fee_usd")
            or rec.get("fees_paid_usd")
            or rec.get("fees_usd")
            or rec.get("realized_exit_fee")
            or 0.0
        )
        if pnl > 1e-6:
            rl_w += 1
        elif pnl < -1e-6:
            rl_l += 1
        rl_pnl += pnl
        rl_fees += fees
    return {
        "cumulative_pure_riskless_live_wins": rl_w,
        "cumulative_pure_riskless_live_losses": rl_l,
        "cumulative_pure_riskless_live_net_pnl_usd": round(rl_pnl, 6),
        "cumulative_pure_riskless_fees_usd": round(rl_fees, 6),
    }


def resolve_live_portfolio_state(
    live_state_path: Optional[Path],
    reconciled_nav_override: Optional[float] = None,
) -> Tuple[Optional[Dict[str, Any]], float]:
    """Load reconciled liquid wallet cash and KMIA quarantine state from harvester JSON (slimmed for swapless RAM)."""
    raw: Optional[Dict[str, Any]] = None
    if live_state_path is not None:
        try:
            p = Path(live_state_path)
            if p.exists() and p.is_file():
                loaded = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    raw = loaded
        except Exception:
            raw = None

    if raw is None:
        nav = (
            float(reconciled_nav_override)
            if (reconciled_nav_override is not None and float(reconciled_nav_override) > 0.0)
            else float(DEFAULT_LIVE_RECONCILED_NAV_USD)
        )
        return None, nav

    cash = float(raw.get("live_bankroll") or 0.0)
    if cash <= 0.0:
        cash = float(raw.get("wallet_cash_usd") or raw.get("liquid_pusd_cash_usd") or 0.0)
    book_eq = float(raw.get("total_account_equity") or cash)

    act_raw = raw.get("active_positions")
    act_iter: List[Dict[str, Any]] = (
        [v for v in act_raw.values() if isinstance(v, dict)]
        if isinstance(act_raw, dict)
        else ([v for v in act_raw if isinstance(v, dict)] if isinstance(act_raw, list) else [])
    )
    frozen_pos = [p for p in act_iter if _is_disputed_kmia_position(p)]
    frozen_cnt = len(frozen_pos)
    frozen_cost = round(
        sum(
            float(
                p.get("remaining_cost_basis")
                or p.get("entry_cost_usd")
                or p.get("cost_usd")
                or p.get("notional_usd")
                or 0.0
            )
            for p in frozen_pos
        ),
        6,
    )
    if frozen_cnt == 0 and book_eq > cash + 0.01 and "disputed" in json.dumps(act_iter).lower():
        frozen_cost = round(max(0.0, book_eq - cash), 6)

    cash_eff = cash if cash > 0.0 else float(DEFAULT_LIVE_RECONCILED_NAV_USD)
    floor_nav = round(max(cash_eff, round(book_eq - frozen_cost, 6)), 6) if cash > 0.0 else float(DEFAULT_LIVE_RECONCILED_NAV_USD)
    nav = (
        float(reconciled_nav_override)
        if (reconciled_nav_override is not None and float(reconciled_nav_override) > 0.0)
        else floor_nav
    )
    closed_summary = _summarize_closed_pure_riskless_positions(raw.get("closed_positions"))
    # Retain ONLY active_positions + compact wallet/inventory metadata + summarized closed metrics
    # (drops the multi-MB closed_positions history list so full-throttle stays well below 180 MiB).
    enriched: Dict[str, Any] = {
        "live_bankroll": round(cash, 6),
        "total_account_equity": round(book_eq, 6),
        "active_positions": act_raw if isinstance(act_raw, (dict, list)) else {},
        "liquid_pusd_cash_usd": round(cash_eff if cash > 0.0 else nav, 6),
        "reconciled_nav_usd": round(nav, 6),
        "worst_case_guaranteed_floor_nav_usd": round(nav, 6),
        "mark_to_bid_liquidation_nav_usd": round(
            float(raw.get("mark_to_bid_liquidation_nav_usd") or nav),
            6,
        ),
        "persisted_harvester_book_equity_usd": round(max(nav, book_eq), 6),
        "frozen_disputed_kmia_positions_count": int(frozen_cnt),
        "frozen_disputed_kmia_cost_basis_usd": round(frozen_cost, 6),
    }
    if raw.get("open_positions") is not None:
        enriched["open_positions"] = raw.get("open_positions")
    if raw.get("pre_split_inventory_state") is not None:
        enriched["pre_split_inventory_state"] = raw.get("pre_split_inventory_state")
    if closed_summary is not None:
        enriched["closed_positions_summary"] = closed_summary
    del raw
    return enriched, nav


def _refresh_dashboard_wallet_telemetry(
    dashboard_json_path: Path,
    portfolio_state: Optional[Dict[str, Any]],
    nav_usd: float,
) -> Optional[Dict[str, Any]]:
    """Ensure dashboard_latest.json wallet/NAV/VM metrics reflect live harvester state, never stale static constants."""
    if portfolio_state is None or not dashboard_json_path.exists():
        return None
    try:
        payload = json.loads(dashboard_json_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None

    live_cash = float(portfolio_state.get("liquid_pusd_cash_usd") or nav_usd or DEFAULT_LIVE_RECONCILED_NAV_USD)
    worst_floor = float(portfolio_state.get("worst_case_guaranteed_floor_nav_usd") or live_cash)
    mtm_bid = float(portfolio_state.get("mark_to_bid_liquidation_nav_usd") or worst_floor)
    book_eq = float(portfolio_state.get("persisted_harvester_book_equity_usd") or live_cash)
    frozen_cnt = int(portfolio_state.get("frozen_disputed_kmia_positions_count") or 0)
    frozen_cost = float(portfolio_state.get("frozen_disputed_kmia_cost_basis_usd") or 0.0)

    u_cov = payload.setdefault("section_1_universe_coverage", {})
    act_raw = portfolio_state.get("active_positions")
    act_cnt = len(act_raw) if isinstance(act_raw, (dict, list)) else 0
    u_cov["d001_frozen_kmia_holdings_quarantined"] = frozen_cnt
    u_cov["recyclable_holdings_count"] = max(0, act_cnt - frozen_cnt)

    port = (
        payload.get("section_3b_portfolio_allocation_live_pusd")
        or payload.get("section_3b_portfolio_allocation_48_70_pusd")
    )
    if isinstance(port, dict):
        port["reference_liquid_pusd_budget"] = round(live_cash, 6)

    econ = payload.setdefault("section_3_segregated_economics", {})
    col2 = econ.setdefault("column_2_realistic_forward_shadow", {})
    col3 = econ.setdefault("column_3_verified_live_wallet_cash", {})
    vm_cmp = econ.setdefault("vm_infrastructure_hurdle_comparison", {})

    col3["liquid_pusd_cash_usd"] = round(live_cash, 6)
    col3["worst_case_guaranteed_floor_nav_usd"] = round(worst_floor, 6)
    col3["mark_to_bid_liquidation_nav_usd"] = round(mtm_bid, 6)
    col3["persisted_harvester_book_equity_usd"] = round(book_eq, 6)
    col3["frozen_disputed_kmia_positions_count"] = frozen_cnt
    col3["frozen_disputed_kmia_cost_basis_usd"] = round(frozen_cost, 6)

    closed_summary = portfolio_state.get("closed_positions_summary")
    if not isinstance(closed_summary, dict):
        closed_summary = _summarize_closed_pure_riskless_positions(portfolio_state.get("closed_positions"))
    if isinstance(closed_summary, dict):
        col3["cumulative_pure_riskless_live_wins"] = int(closed_summary.get("cumulative_pure_riskless_live_wins") or 0)
        col3["cumulative_pure_riskless_live_losses"] = int(closed_summary.get("cumulative_pure_riskless_live_losses") or 0)
        col3["cumulative_pure_riskless_live_net_pnl_usd"] = float(closed_summary.get("cumulative_pure_riskless_live_net_pnl_usd") or 0.0)
        col3["cumulative_pure_riskless_fees_usd"] = float(closed_summary.get("cumulative_pure_riskless_fees_usd") or 0.0)

    vm_monthly = 0.0
    vm_daily = 0.0
    vm_hourly = 0.0
    req_hr = 0.0
    req_day = 0.0
    bps_est = float(col2.get("estimated_capital_efficiency_bps_per_hr_non_guaranteed") or 0.0)
    est_daily_yield = float(
        col2.get("estimated_daily_yield_on_live_cash_usd_non_guaranteed")
        or ((bps_est / 10_000.0) * 24.0 * live_cash)
    )
    if bps_est > 0.0 and live_cash > 0.0:
        est_daily_yield = round((bps_est / 10_000.0) * 24.0 * live_cash, 6)
    col2["estimated_daily_yield_on_live_cash_usd_non_guaranteed"] = round(est_daily_yield, 6)
    vm_cmp["vm_monthly_cost_usd"] = 0.0
    vm_cmp["vm_daily_hurdle_usd"] = 0.0
    vm_cmp["vm_hourly_hurdle_usd"] = 0.0
    vm_cmp["required_portfolio_bps_per_hr_at_live_cash"] = 0.0
    vm_cmp["required_portfolio_bps_per_day_at_live_cash"] = 0.0
    vm_cmp["covers_vm_hurdle_at_live_cash"] = True
    vm_cmp["daily_surplus_or_deficit_vs_vm_at_live_usd"] = round(est_daily_yield, 6)
    col3["vm_hurdle_bps_per_day_on_live_cash"] = 0.0

    tmp_path = dashboard_json_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp_path.replace(dashboard_json_path)
    return payload


def parse_mode(raw: str) -> ExecutionMode:
    s = str(raw or "shadow").strip().upper()
    if s in ("RESEARCH", "MODE_1", "MODE_1_RESEARCH"):
        return ExecutionMode.MODE_1_RESEARCH
    if s in ("SHADOW", "MODE_2", "MODE_2_SHADOW"):
        return ExecutionMode.MODE_2_SHADOW
    if s in ("LIVE", "MODE_3", "MODE_3_LIVE"):
        return ExecutionMode.MODE_3_LIVE
    raise ValueError(f"Unsupported mode: {raw}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run DOMINUS Full-Throttle 10-Stage Opportunity Pipeline.")
    parser.add_argument("--mode", default="shadow", help="research | shadow (default) | live (hard-locked)")
    parser.add_argument("--jurisdiction", default="CA-ON", help="Jurisdiction gate code (default: CA-ON)")
    parser.add_argument(
        "--cycles",
        type=int,
        default=None,
        help="Total operating cycles to run in timer/oneshot mode (1 DISCOVERY_CYCLE + max(0, N-1) FAST_CYCLEs)",
    )
    parser.add_argument("--discovery-sweeps", type=int, default=1, help="Number of full Gamma keyset discovery sweeps")
    parser.add_argument("--fast-cycles", type=int, default=2, help="Number of FAST_CYCLE book refreshes per sweep")
    parser.add_argument("--no-research-cycle", action="store_true", help="Skip trailing RESEARCH_CYCLE")
    parser.add_argument("--inter-cycle-pause", type=float, default=1.5, help="Pause in seconds between fast cycles")
    parser.add_argument("--max-book-tokens-discovery", type=int, default=1200)
    parser.add_argument("--max-book-tokens-fast", type=int, default=800)
    parser.add_argument("--cold-rotation-tokens", type=int, default=300)
    parser.add_argument("--max-gamma-pages", type=int, default=700)
    parser.add_argument("--max-events", type=int, default=550)
    parser.add_argument("--resume-checkpoint", action="store_true", help="Load prior checkpoint_state.json before running")
    parser.add_argument(
        "--emit-harvester-candidates",
        action="store_true",
        help="Emit verified CLASS_A and <=2-leg CLASS_B opportunities to d1_live_box_candidates.jsonl",
    )
    parser.add_argument(
        "--harvester-candidates-path",
        type=Path,
        default=REPO_ROOT / "data" / "polymarket" / "d1_live_box_candidates.jsonl",
    )
    parser.add_argument("--harvester-dedupe-ttl-sec", type=float, default=45.0)
    parser.add_argument("--harvester-min-velocity-bps-hr", type=float, default=7.5)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "data" / "full_throttle" / "pipeline",
    )
    parser.add_argument(
        "--dashboard-md",
        type=Path,
        default=REPO_ROOT / "FULL_THROTTLE_DASHBOARD.md",
    )
    parser.add_argument(
        "--live-state-path",
        type=Path,
        default=REPO_ROOT / "data" / "polymarket" / "live_harvester_state.json",
        help="Live harvester state JSON used to ground reconciled NAV, wallet cash, and KMIA holdings",
    )
    parser.add_argument(
        "--reconciled-nav",
        type=float,
        default=None,
        help="Optional explicit override for reconciled live liquid NAV (USD)",
    )
    args = parser.parse_args(argv)

    live_portfolio_state, eff_nav_usd = resolve_live_portfolio_state(
        live_state_path=args.live_state_path,
        reconciled_nav_override=args.reconciled_nav,
    )

    exec_mode = parse_mode(args.mode)
    gate_cfg = ExecutionModeGateConfig(
        mode=exec_mode,
        jurisdiction_code=args.jurisdiction,
        reconciled_nav_usd=eff_nav_usd,
    )
    pipe_cfg = PipelineConfig(
        output_dir=args.output_dir,
        mode_gate=gate_cfg,
        reconciled_nav_usd=eff_nav_usd,
        available_liquid_pusd=eff_nav_usd,
        max_book_tokens_discovery=args.max_book_tokens_discovery,
        max_book_tokens_fast_cycle=args.max_book_tokens_fast,
        cold_layer_rotation_tokens=args.cold_rotation_tokens,
        max_gamma_pages=args.max_gamma_pages,
        max_gamma_events=args.max_events,
        emit_harvester_candidates=bool(args.emit_harvester_candidates),
        harvester_candidates_path=args.harvester_candidates_path,
        harvester_candidate_dedupe_ttl_sec=args.harvester_dedupe_ttl_sec,
        harvester_min_velocity_bps_per_hr=args.harvester_min_velocity_bps_hr,
    )

    if args.cycles is not None:
        eff_sweeps = 1
        eff_fast = max(0, int(args.cycles) - 1)
        eff_research = False
        should_resume = True
    else:
        eff_sweeps = args.discovery_sweeps
        eff_fast = args.fast_cycles
        eff_research = not args.no_research_cycle
        should_resume = bool(args.resume_checkpoint)

    pipeline = FullThrottlePipeline(config=pipe_cfg)
    if should_resume:
        pipeline.load_checkpoint()

    payload = pipeline.run_multi_cycle_campaign(
        discovery_sweeps=eff_sweeps,
        fast_cycles_per_sweep=eff_fast,
        include_research_cycle=eff_research,
        inter_cycle_pause_sec=args.inter_cycle_pause,
        portfolio_state=live_portfolio_state,
    )

    refreshed_payload = _refresh_dashboard_wallet_telemetry(
        dashboard_json_path=pipeline.dashboard_json_path,
        portfolio_state=live_portfolio_state,
        nav_usd=eff_nav_usd,
    )
    if refreshed_payload is not None:
        payload = refreshed_payload

    md_path = generate_dashboard_files(
        dashboard_json_path=pipeline.dashboard_json_path,
        markdown_out_path=args.dashboard_md,
    )
    _release_allocator_memory()

    camp = payload["campaign_summary"]
    ucov = payload["section_1_universe_coverage"]
    oppm = payload["section_2_opportunity_metrics"]
    dorm = payload["section_2c_dormant_opportunity_store"]
    mkr = payload.get("section_2d_hedged_maker_shadow_quoter") or {}
    brg = payload.get("section_2e_harvester_candidate_bridge") or {}
    print(
        json.dumps(
            {
                "status": "OK",
                "execution_mode": payload["execution_mode"],
                "cycles_executed": camp["total_cycles_executed"],
                "campaign_wall_time_sec": camp["campaign_wall_time_sec"],
                "peak_rss_mib": camp["peak_rss_mib"],
                "swapless_180mib_budget_ok": camp["swapless_180mib_budget_ok"],
                "observable_events": ucov.get("total_observable_events", 0),
                "observable_markets": ucov.get("total_observable_markets", 0),
                "class_counts": oppm.get("class_counts", {}),
                "active_dormant_opportunities": dorm.get("active_dormant_count", 0),
                "hedged_maker_resting_quotes": mkr.get("resting_passive_quotes_count", 0),
                "harvester_bridge_enabled": bool(brg.get("enabled", False)),
                "harvester_candidates_emitted": brg.get("total_emitted_across_campaign", 0),
                "dashboard_json": str(pipeline.dashboard_json_path),
                "dashboard_markdown": str(md_path),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
