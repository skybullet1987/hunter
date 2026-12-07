"""
DOMINUS — Deterministic Shadow Rewards Arena Graduation Gate & Live Promotion Manifest
(`scripts/evaluate_shadow_rewards_graduation.py`).

Read-only evaluator that grades live 20-track Shadow Rewards Arena telemetry
(`data/shadow_rewards_lab/arena_state.json`) separately for:
  - Domain A: Passive Liquidity Rewards (`LP_2A`: `13_Q2`, `16_A1`, `17_A2` vs `0_CONTROL_V125`)
  - Domain B: Active Maker Rebates (`18_B1`, `19_B2` strictly on Realized Round-Trip PnL & PF)

Emits `GRADUATION_REPORT.json` and `GRADUATION_REPORT.md` with exact pass/fail verdicts,
hours remaining, and — ONLY when objective gates officially PASS — the exact surgical
production merge & promotion manifest for `polymarket-live-harvester.service`.

ZERO touches to live production configs, keys, or daemons.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = REPO_ROOT / "data" / "shadow_rewards_lab"
REMOTE_HOST = "kraken-finland"
REMOTE_LAB_DIR = "/home/skybullet1987/quant_pipeline/data/shadow_rewards_lab"
REMOTE_PROD_DATA_DIR = "/home/skybullet1987/quant_pipeline/data/polymarket"
VM_DAILY_COST_USD = 0.0
DEFAULT_3TO5_NAV_USD = 210.0

# Objective Graduation Gate Thresholds (Non-Overridable)
MIN_DOMAIN_A_2LEG_FILLS = 5
MIN_DOMAIN_A_2LEG_MERGE_RATIO = 0.25
MIN_DOMAIN_A_OOS_PF = 1.15
DOMAIN_B_RETIRED = True
DOMAIN_A_FULL_GATE_HOURS = 72.0          # 4,320 mins for original tracks (`13_Q2`, `1_S3`)
DOMAIN_A_H2H_GATE_HOURS = 48.0           # 2,880 mins exact same-clock head-to-head for `16_A1`, `17_A2`, `20..26`
DOMAIN_A_MIN_REL_UPLIFT = 1.15           # >= +15% net run-rate above `0_CONTROL_V125`
DOMAIN_A_MIN_ABS_DELTA_DAY = 0.50        # >= +$0.50/day incremental net EV above Control
DOMAIN_A_MIN_ABS_RUN_RATE_DAY = 3.50     # >= +$3.50/day raw (~+$2.10/d calibrated) even if Control crashes on a jump!
DOMAIN_A_MAX_SCRATCH_TO_GROSS = 0.30     # < 30% realized scratch / accrued gross
DOMAIN_A_MAX_SINGLE_LOSS_USD = 1.50      # <= $1.50 max single-slot loss
DOMAIN_A_A2_OVER_A1_MIN_UPLIFT = 1.10    # `17_A2` L1-join only graduates over `16_A1` if >= +10% net better

B4_SHADOW_UNQUARANTINE_EPOCH = 1795756260.0  # 2026-11-27 05:11:00 UTC (`PCL-033` shadow unquarantine deploy)
B4_GATE_HOURS = 48.0                         # >= 48h live shadow observation post-unquarantine
B4_MIN_SETTLED_TRADES = 12                   # Statistically meaningful barrier-wick sample
B4_MIN_WIN_RATE_PCT = 92.0                   # >= 92% WR required for guarded R1 promotion
B4_MAX_LOSSES = 1                            # <= 1 loss in 48h validation window

DOMAIN_B_GATE_HOURS = 48.0               # Final 48h pass/fail clock on passive + opposing-leg MERGE exit
DOMAIN_B_MIN_CLOSED_TRADES = 20          # Statistically meaningful realized round-trip sample
DOMAIN_B_MIN_REALIZED_PF = 1.35          # Realized Profit Factor >= 1.35 (strictly after V2 taker fees)
DOMAIN_B_MIN_NET_DAY_USD = 1.00          # Realized net run-rate >= +$1.00/day on $40 dedicated budget
DOMAIN_B_MIN_MAKER_EXIT_PCT = 75.0       # >= 75% passive maker / MERGE exits (avoids 4:1 taker-fee bleed)
DOMAIN_B_MAX_SINGLE_LOSS_USD = 1.25      # <= $1.25 max single realized loss

# Only prod-wired Domain A v3 tracks are eligible for autonomous graduation!
# (`22_A5_CLEAN_S4B_ASYMMETRIC` and `25_DUAL_DUTY_LP2B_TAIL` remain shadow-observed until wired in prod.)
V3_DOMAIN_A_TRACKS: Tuple[str, ...] = (
    "28_A8_WIDE_5C_CATALYST_PULLER",
    "27_A7_ZERO_BLEED_SHIELD",
    "26_COMBINED_LP_STACK",
    "20_A3_PASSIVE_MERGE_RECOVERY",
    "21_A4_WIDE_SPREAD_MICRO_POOLS",
    "23_A6_OFFPEAK_WEEKEND_L1",
)
L1_JOIN_DOMAIN_A_TRACKS = frozenset({
    "17_A2_Q2_ULTRA_DEAD_L1",
    "20_A3_PASSIVE_MERGE_RECOVERY",
    "23_A6_OFFPEAK_WEEKEND_L1",
    "26_COMBINED_LP_STACK",
})


def _f(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        return float(val)
    except (TypeError, ValueError):
        return float(default)


def _parse_ts(val: Any) -> float:
    """Parses numeric Unix epoch seconds OR ISO-8601 UTC strings (`...Z` / `+00:00`)."""
    if val is None or isinstance(val, bool):
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return 0.0
        try:
            return float(s)
        except ValueError:
            pass
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
        except Exception:
            return 0.0
    return 0.0


def sync_remote_shadow_state(data_dir: Path, remote_host: str = REMOTE_HOST) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    for fname in (
        "arena_state.json",
        "arena_state.pre_20track.bak.json",
        "arena_state.pre_v3_3to5pct.bak.json",
        "SHADOW_SCOREBOARD.md",
    ):
        src = f"{remote_host}:{REMOTE_LAB_DIR}/{fname}"
        dst = str(data_dir / fname)
        res = subprocess.run(["scp", "-q", src, dst], capture_output=True, text=True)
        if res.returncode != 0 and fname == "arena_state.json":
            raise RuntimeError(f"Failed syncing {src}: {res.stderr.strip()}")
    prod_dir = data_dir / "prod_telemetry"
    prod_dir.mkdir(parents=True, exist_ok=True)
    for pfname in ("lp_rewards_ledger.json", "live_harvester_state.json", "alpha124_shadow_state.json"):
        subprocess.run(
            ["scp", "-q", f"{remote_host}:{REMOTE_PROD_DATA_DIR}/{pfname}", str(prod_dir / pfname)],
            capture_output=True,
            text=True,
        )


def _lp_metrics(p: Mapping[str, Any], baseline: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    b = baseline or {}
    mins = max(0, int(p.get("minutes_scored", 0)) - int(b.get("minutes_scored", 0)))
    gross = round(_f(p.get("gross_reward_usd")) - _f(b.get("gross_reward_usd")), 6)
    scratch = round(_f(p.get("realized_scratch_pnl_usd")) - _f(b.get("realized_scratch_pnl_usd")), 6)
    net = round(gross + scratch, 6)
    rr_net = round((net / max(1, mins)) * 1440.0, 4) if mins > 0 else 0.0
    scr_pct = round(abs(min(0.0, scratch)) / max(1e-6, gross), 4) if gross > 0 else (1.0 if scratch < 0 else 0.0)
    fills = max(0, int(p.get("fills_1leg", 0)) - int(b.get("fills_1leg", 0)))
    fills_2leg_merge = max(
        0,
        int(p.get("fills_2leg_merge", p.get("two_leg_merges", 0)) or 0)
        - int(b.get("fills_2leg_merge", b.get("two_leg_merges", 0)) or 0),
    )
    two_leg_merge_ratio = round(fills_2leg_merge / max(1, fills), 4)
    raw_daily_net = p.get("daily_net_by_utc_date") if isinstance(p.get("daily_net_by_utc_date"), Mapping) else {}
    base_daily_net = b.get("daily_net_by_utc_date") if isinstance(b.get("daily_net_by_utc_date"), Mapping) else {}
    daily_net_by_utc_date: Dict[str, float] = {}
    for dk, dv in raw_daily_net.items():
        dk_s = str(dk)
        delta_v = _f(dv) - _f(base_daily_net.get(dk_s), 0.0)
        if dk_s not in base_daily_net or abs(delta_v) > 1e-9:
            daily_net_by_utc_date[dk_s] = delta_v
    days = sorted(daily_net_by_utc_date.keys())
    if len(days) >= 2:
        mid = len(days) // 2
        oos_vals = [float(daily_net_by_utc_date[d]) for d in days[mid:]]
        oos_net_usd = round(sum(oos_vals), 6)
        oos_gw = sum(v for v in oos_vals if v > 0.0)
        oos_gl = sum(abs(v) for v in oos_vals if v < 0.0)
        oos_pf = round(oos_gw / oos_gl, 4) if oos_gl > 1e-9 else (99.0 if oos_gw > 0.0 else 0.0)
    else:
        oos_net_usd = 0.0
        oos_pf = 0.0
    best_day_usd = max((float(v) for v in daily_net_by_utc_date.values()), default=0.0)
    leave_best_day_out_net_usd = round(sum(float(v) for v in daily_net_by_utc_date.values()) - best_day_usd, 6)
    max_loss = round(_f(p.get("max_single_scratch_loss_usd")), 4)
    if baseline:
        # For newly created tracks (`16_A1`, `17_A2`), baseline is empty so max_loss is exact for the window.
        # For existing tracks compared in a delta window, if delta fills == 0 then window max loss is 0.0.
        if fills == 0 and abs(scratch) < 1e-9:
            max_loss = 0.0
    return {
        "minutes": mins,
        "hours": round(mins / 60.0, 2),
        "gross_usd": gross,
        "scratch_usd": scratch,
        "net_usd": net,
        "run_rate_usd_day": rr_net,
        "scratch_to_gross_pct": round(scr_pct * 100.0, 2),
        "fills_1leg": fills,
        "fills_2leg_merge": fills_2leg_merge,
        "two_leg_merge_ratio": two_leg_merge_ratio,
        "daily_days_count": len(days),
        "oos_net_usd": oos_net_usd,
        "oos_pf": oos_pf,
        "leave_best_day_out_net_usd": leave_best_day_out_net_usd,
        "quad_recenters": max(0, int(p.get("quad_recenters", 0)) - int(b.get("quad_recenters", 0))),
        "dynamic_upsizes": max(0, int(p.get("dynamic_upsizes", 0)) - int(b.get("dynamic_upsizes", 0))),
        "max_single_loss_usd": max_loss,
    }


def _domain_a_promotion_manifest(winner_id: str) -> Dict[str, Any]:
    include_ultra_dead_l1 = winner_id in {
        "17_A2_Q2_ULTRA_DEAD_L1",
        "20_A3_PASSIVE_MERGE_RECOVERY",
        "26_COMBINED_LP_STACK",
    }
    include_passive_recovery = winner_id in {
        "20_A3_PASSIVE_MERGE_RECOVERY",
        "26_COMBINED_LP_STACK",
        "27_A7_ZERO_BLEED_SHIELD",
        "28_A8_WIDE_5C_CATALYST_PULLER",
    }
    include_bleed_shield = winner_id in {"27_A7_ZERO_BLEED_SHIELD", "28_A8_WIDE_5C_CATALYST_PULLER"}
    include_wide_5c_catalyst = winner_id == "28_A8_WIDE_5C_CATALYST_PULLER"
    include_wide_micro = winner_id in {"21_A4_WIDE_SPREAD_MICRO_POOLS", "26_COMBINED_LP_STACK"}
    include_offpeak_l1 = winner_id in {"23_A6_OFFPEAK_WEEKEND_L1", "26_COMBINED_LP_STACK"}
    widen_mid = include_wide_micro or include_offpeak_l1
    config_deltas: Dict[str, Any] = {
        "riskless_boxes.v8_lp_2a_min_daily_pool_usd": 5.0,
        "riskless_boxes.v8_lp_2a_min_est_daily_yield_usd": 0.15,
        "riskless_boxes.v8_lp_2a_enable_dynamic_upsize": True,
        "riskless_boxes.v8_lp_2a_enable_quad_recenter": True,
        "riskless_boxes.v8_lp_2a_quad_recenter_min_eff": 0.45,
        "riskless_boxes.v8_lp_2a_quad_recenter_cooldown_sec": 120.0,
        "riskless_boxes.v8_lp_2a_min_entry_midpoint": 0.15 if widen_mid else (0.18 if include_bleed_shield else 0.20),
        "riskless_boxes.v8_lp_2a_max_entry_midpoint": 0.85 if widen_mid else (0.82 if include_bleed_shield else 0.80),
        "riskless_boxes.v8_lp_2a_exit_min_midpoint": 0.12 if widen_mid else 0.16,
        "riskless_boxes.v8_lp_2a_exit_max_midpoint": 0.88 if widen_mid else 0.84,
        "riskless_boxes.v8_lp_2a_enable_domain_a_jump_filter": True,
        "riskless_boxes.v8_lp_2a_enable_adjusted_midpoint_and_tight_ub": True,
        "riskless_boxes.v8_lp_2a_enable_ultra_dead_l1_join": include_ultra_dead_l1 or (include_bleed_shield and not include_wide_5c_catalyst),
        "riskless_boxes.v8_lp_2a_enable_inventory_bleed_shield": include_bleed_shield,
        "riskless_boxes.v8_lp_2a_enable_vacuum_safe_exit": include_bleed_shield,
    }
    if include_passive_recovery:
        config_deltas["riskless_boxes.v8_lp_2a_enable_calm_fill_passive_merge_recovery"] = True
    if include_wide_micro:
        config_deltas["riskless_boxes.v8_lp_2a_max_concurrent_slots"] = 12
    if include_offpeak_l1:
        config_deltas["riskless_boxes.v8_lp_2a_enable_offpeak_weekend_l1"] = True
    if include_ultra_dead_l1:
        config_deltas.update({
            "riskless_boxes.v8_lp_2a_ultra_dead_min_armor": 5.0,
            "riskless_boxes.v8_lp_2a_ultra_dead_max_vol24_usd": 300.0,
            "riskless_boxes.v8_lp_2a_ultra_dead_max_spread": 0.0205,
            "riskless_boxes.v8_lp_2a_ultra_dead_min_wall_3c_shares": 500.0,
            "riskless_boxes.v8_lp_2a_ultra_dead_min_l1_ahead_shares": 100.0,
        })
    if include_bleed_shield:
        config_deltas["riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set"] = True
        config_deltas["riskless_boxes.v8_lp_2a_allow_managed_loss_quoter"] = False
        config_deltas["riskless_boxes.v8_lp_2a_max_scratch_loss_usd"] = 1.0
        config_deltas["riskless_boxes.v8_lp_2a_max_concurrent_slots"] = 7
    return {
        "domain": "DOMAIN_A_LP_2A",
        "winner_track": winner_id,
        "target_service": "polymarket-live-harvester.service",
        "target_code_files": [
            "src/polymarket_research/v8_profit_maximization_engines.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/polymarket_live_harvester.py",
        ],
        "target_config_file": "config/polymarket_strategy_and_risk.json",
        "config_deltas": config_deltas,
        "remove_paused_riskless_sleeves": (["LP_2A_COVER_FLOOR_COMPLETE_SET"] if include_bleed_shield else []),
        "code_changes_required": [
            "Wire `compute_adjusted_midpoint` + `compute_tightened_pool_ub` (`1/3 max + 2/3 min`, dust < min_size stripped) into `evaluate_lp_reward_and_rebate_market`.",
            "Add `is_domain_a_jump_market` (Ornn GPU, corporate earnings/Q1-Q4/cRPO, macro CPI/JOLTS/FOMC, military strikes, NFL/NBA/MLB/NHL/soccer/esports season futures) to `classify_lp2a_catalyst_and_cluster`.",
            "Expand CLOB reward discovery from top-360 (`>=$20/d`) to full `$5+/d` calm pools.",
            "Apply behind-L1 `quad_recenter` threshold fix (`new_eff >= max(0.25, cur_eff+0.12, cur_eff*1.40)`, `120s` cooldown, `>= max(40, 1.5*min_sz)` ahead) and enable `v8_lp_2a_enable_dynamic_upsize`.",
            *(
                ["Enable selective `A2_ULTRA_DEAD_L1` L1 join (`sum <= 0.99`, `armor >= 5.0`, `vol <= $300`, `sp <= 2c`, `wall >= 500`, `>= 100 sh` ahead at L1) keeping L1 slots at L1 while recentering behind-L1 slots."]
                if include_ultra_dead_l1
                else ["Keep strictly behind-L1 (`defensive_behind_l1_ticks = 1`); do NOT enable L1 join."]
            ),
        ],
        "mandatory_pre_deploy_gates": [
            '& "C:\\Program Files\\LibreOffice\\program\\python.exe" -m unittest discover -s tests -p "test_*.py" -v',
            "Verify PermissionGate.inspect_candidate_diff == (True, [])",
            '& "C:\\Program Files\\LibreOffice\\program\\python.exe" scripts/deploy_polymarket_live.py --dry-run',
            "Record PCL entry in POLICY_CHANGE_LEDGER.md and backup remote config before hot-reload/restart.",
        ],
        "post_deploy_canary_checks": [
            "Verify 0 unexpected 1-leg scratches and 0 accounting discrepancies (<= $1.50) over first 6h live.",
            "Confirm `D-014` unified UTC daily loss circuit breaker ($7.50 net / $12.00 gross) remains armed.",
            "Rollback trigger: revert config_deltas immediately if live scratch/gross > 35% or any single LP_2A loss > $1.50.",
        ],
    }


def _domain_b_promotion_manifest(
    winner_id: str,
    *,
    allowed_fee_types: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    is_obi = winner_id == "19_B2_OBI_POL_SPORTS"
    is_b3_passive = winner_id == "24_B3_NO_TAKER_DUMP_POLITICS"
    eff_fts = list(allowed_fee_types) if allowed_fee_types else ["politics_elections_fees"]
    return {
        "domain": "DOMAIN_B_MAKER_REBATES",
        "winner_track": winner_id,
        "target_service": "polymarket-live-harvester.service",
        "target_config_file": "config/polymarket_strategy_and_risk.json",
        "config_deltas": {
            "riskless_boxes.enable_domain_b_rebate_maker_live": True,
            "riskless_boxes.domain_b_rebate_maker_cap_usd": 20.0,
            "riskless_boxes.domain_b_rebate_maker_max_slots": 2,
            "riskless_boxes.domain_b_rebate_maker_allowed_fee_types": eff_fts,
            "riskless_boxes.domain_b_rebate_maker_mode": ("ONE_SIDED_OBI" if is_obi else "SHIELDED_TWO_SIDED_L1"),
            "riskless_boxes.domain_b_rebate_maker_sports_min_pregame_sec": 7200.0,
            "riskless_boxes.domain_b_rebate_maker_rt_timeout_sec": 7200.0 if is_b3_passive else 1200.0,
            "riskless_boxes.domain_b_rebate_maker_rt_stop_usd": 0.030,
            "riskless_boxes.domain_b_rebate_maker_enable_opposing_leg_merge_exit": True,
        },
        "scaled_config_deltas_after_24h_canary": {
            "riskless_boxes.domain_b_rebate_maker_cap_usd": 40.0,
            "riskless_boxes.domain_b_rebate_maker_max_slots": 3,
        },
        "mandatory_pre_deploy_gates": [
            "Start with $20 canary cap (2 slots) for first 24h live before auto-scaling to full $40 budget (3 slots).",
            "Strictly isolate under `D-014` unified $7.50/day UTC circuit breaker (never impacts pure-R0 sleeves).",
            "Strictly enforce `politics_elections_fees` + pre-game (>=2h) `sports_fees_v3` ONLY (hard-block `politics_fees`, `finance_prices_fees`, `tech_fees`, `economics_fees`).",
            '& "C:\\Program Files\\LibreOffice\\program\\python.exe" -m unittest discover -s tests -p "test_*.py" -v',
            "Verify PermissionGate.inspect_candidate_diff == (True, [])",
            '& "C:\\Program Files\\LibreOffice\\program\\python.exe" scripts/deploy_polymarket_live.py --dry-run',
        ],
    }


def _evaluate_b4_shadow_graduation(
    alpha124_shadow_state: Optional[Mapping[str, Any]],
    *,
    now_ts: float,
    unquarantine_ts: float = B4_SHADOW_UNQUARANTINE_EPOCH,
) -> Dict[str, Any]:
    """48h post-unquarantine graduation gate for shadow `B4_TOUCHED_BARRIER_WICK_LOCK`."""
    hours_el = round(max(0.0, (now_ts - float(unquarantine_ts)) / 3600.0), 2)
    open_cnt, settled, wins, losses = 0, 0, 0, 0
    wr_pct, pnl_1k = 0.0, 0.0
    if isinstance(alpha124_shadow_state, Mapping):
        has_closed_list = isinstance(alpha124_shadow_state.get("closed_positions"), list)
        raw_rows = alpha124_shadow_state.get("closed_positions") if has_closed_list else (alpha124_shadow_state.get("recent_closed") or [])
        rows = [
            r for r in (raw_rows or [])
            if isinstance(r, Mapping)
            and str(r.get("sleeve") or "").upper() == "B4_TOUCHED_BARRIER_WICK_LOCK"
            and (_parse_ts(r.get("entry_ts")) or _parse_ts(r.get("closed_ts"))) >= float(unquarantine_ts) - 1e-6
        ]
        if rows or has_closed_list:
            settled = len(rows)
            row_pnls_1k: List[float] = []
            for r in rows:
                t_adj = r.get("legging_adjusted_tier_pnls_usd")
                t_raw = r.get("tier_pnls_usd")
                if isinstance(t_adj, Mapping) and "T1000" in t_adj:
                    row_pnls_1k.append(_f(t_adj.get("T1000")))
                elif isinstance(t_raw, Mapping) and "T1000" in t_raw:
                    row_pnls_1k.append(_f(t_raw.get("T1000")))
                else:
                    row_pnls_1k.append(_f(r.get("pnl_usd")) * (1000.0 / max(1.0, _f(r.get("notional_usd"), 100.0))))
            wins = sum(1 for p in row_pnls_1k if p > 0.0)
            losses = sum(1 for p in row_pnls_1k if p <= 0.0)
            wr_pct = round((100.0 * wins / settled), 2) if settled > 0 else 0.0
            pnl_1k = round(sum(row_pnls_1k), 4)
        else:
            b4_sum = (alpha124_shadow_state.get("by_sleeve") or {}).get("B4_TOUCHED_BARRIER_WICK_LOCK")
            if isinstance(b4_sum, Mapping):
                open_cnt = int(b4_sum.get("open", 0))
                settled = int(b4_sum.get("settled", b4_sum.get("closed", 0)))
                wins = int(b4_sum.get("wins", 0))
                losses = int(b4_sum.get("losses", 0))
                wr_pct = round(_f(b4_sum.get("win_rate_pct")), 2)
                pnl_1k = round(_f(b4_sum.get("legging_adjusted_pnl_t1000_usd"), _f(b4_sum.get("realized_pnl_t1000_usd"))), 4)
    checks = {
        "hours_met": hours_el >= B4_GATE_HOURS,
        "min_trades_met": settled >= B4_MIN_SETTLED_TRADES,
        "win_rate_ok": wr_pct >= B4_MIN_WIN_RATE_PCT,
        "losses_ok": losses <= B4_MAX_LOSSES,
        "pnl_positive": pnl_1k > 0.0,
    }
    if not checks["hours_met"]:
        status = "COLLECTING"
        manifest = None
    elif all(checks.values()):
        status = "READY_FOR_LIVE_GRADUATION"
        manifest = {
            "domain": "B4_TOUCHED_BARRIER_WICK_LOCK",
            "winner_track": "B4_TOUCHED_BARRIER_WICK_LOCK",
            "target_service": "polymarket-live-harvester.service",
            "target_config_file": "config/polymarket_strategy_and_risk.json",
            "remove_paused_riskless_sleeves": ["B4_TOUCHED_BARRIER_WICK_LOCK"],
            "config_deltas": {},
        }
    else:
        status = "NO_GRADUATION_KEEP_PAUSED"
        manifest = None
    return {
        "status": status,
        "hours_elapsed": hours_el,
        "required_hours": B4_GATE_HOURS,
        "hours_remaining": round(max(0.0, B4_GATE_HOURS - hours_el), 2),
        "open": open_cnt,
        "settled": settled,
        "wins": wins,
        "losses": losses,
        "win_rate_pct": wr_pct,
        "legging_adjusted_pnl_t1000_usd": pnl_1k,
        "checks": checks,
        "promotion_manifest": manifest,
    }


def _compute_full_3to5pct_mode_summary(
    state: Mapping[str, Any],
    *,
    domain_a_evals: Mapping[str, Mapping[str, Any]],
    domain_b_evals: Mapping[str, Mapping[str, Any]],
    lp_rewards_ledger: Optional[Mapping[str, Any]] = None,
    live_harvester_state: Optional[Mapping[str, Any]] = None,
    alpha124_shadow_state: Optional[Mapping[str, Any]] = None,
    nav_usd: Optional[float] = None,
    now_ts: float,
) -> Dict[str, Any]:
    """
    Unified `$210`-NAV 4-Engine "Full 3–5%+ Mode" Executive Rollup:
      - Engine 1: Calibrated LP Rewards (`26_COMBINED_LP_STACK` or best clean LP track x empirical live ratio).
      - Engine 2: `$210`-NAV normalized Guarded `R1` (live `B2`/`SP2`/`S2` + shadow `B4` & `CM_B2` at 3% vs 5.5% clip).
      - Engine 3: `R0` Carry (`BOND1`/`BOND2`) + `500ms`-verified `ELASTIC_C1` + `BOND3_DEAD_SPLIT`.
      - Engine 4: Fixed Maker Rebates (`24_B3_NO_TAKER_DUMP_POLITICS`, counted ONLY if net > 0 & PF >= 1.20).
      - VM infrastructure cost excluded (`VM_DAILY_COST_USD = 0.0`).
    """
    eff_nav = _f(nav_usd, _f(state.get("nav_usd"), DEFAULT_3TO5_NAV_USD))
    if eff_nav <= 1.0:
        eff_nav = DEFAULT_3TO5_NAV_USD

    # Empirical LP calibration ratio (actual on-chain / 0_CONTROL_V125 modeled gross)
    # Strictly excludes today AND any partial start UTC day (started >= 00:30 UTC).
    calib_ratio = 0.60
    calib_days = 0
    ctrl_p = (state.get("portfolios") or {}).get("0_CONTROL_V125") or {}
    daily_act = (lp_rewards_ledger or {}).get("daily_usd") if isinstance(lp_rewards_ledger, Mapping) else None
    daily_ctrl = ctrl_p.get("daily_gross_by_utc_date") if isinstance(ctrl_p, Mapping) else None
    if isinstance(daily_act, Mapping) and isinstance(daily_ctrl, Mapping):
        today_utc = datetime.fromtimestamp(now_ts, tz=timezone.utc).strftime("%Y-%m-%d")
        st_ts = _parse_ts(state.get("started_ts")) or _parse_ts(state.get("started_utc"))
        partial_start_day = ""
        if st_ts > 0.0:
            sdt = datetime.fromtimestamp(st_ts, tz=timezone.utc)
            if (sdt.hour * 60 + sdt.minute) >= 30:
                partial_start_day = sdt.strftime("%Y-%m-%d")
        s_act, s_mod = 0.0, 0.0
        for dk, mv in daily_ctrl.items():
            if dk == today_utc or (partial_start_day and dk == partial_start_day):
                continue
            mf, af = _f(mv), _f(daily_act.get(dk))
            if mf >= 1.50 and af >= 0.50:
                s_act += af
                s_mod += mf
                calib_days += 1
        if calib_days > 0 and s_mod > 1e-6:
            calib_ratio = round(max(0.45, min(1.00, s_act / s_mod)), 4)

    # Engine 1: Prefer 28_A8 / 27_A7 if >= 1h collected, else 26_COMBINED / 20_A3 / 17_A2 / 16_A1
    e1_track = "0_CONTROL_V125"
    e1_raw_gross_day, e1_scratch_day, e1_calib_net_day = 0.0, 0.0, 0.0
    for cand_pid in ("28_A8_WIDE_5C_CATALYST_PULLER", "27_A7_ZERO_BLEED_SHIELD", "26_COMBINED_LP_STACK", "20_A3_PASSIVE_MERGE_RECOVERY", "17_A2_Q2_ULTRA_DEAD_L1", "16_A1_Q2_FORTRESS_CLEAN", "0_CONTROL_V125"):
        ev_c = domain_a_evals.get(cand_pid)
        p_raw = (state.get("portfolios") or {}).get(cand_pid)
        mins_c = int((p_raw or {}).get("minutes_scored", 0))
        if mins_c >= 60 or cand_pid == "0_CONTROL_V125":
            e1_track = cand_pid
            if ev_c is not None:
                m_c = ev_c["metrics"]
                hrs_c = max(1e-3, m_c["minutes"] / 60.0)
                e1_raw_gross_day = (m_c["gross_usd"] / hrs_c) * 24.0
                e1_scratch_day = (m_c["scratch_usd"] / hrs_c) * 24.0
            elif isinstance(p_raw, Mapping) and mins_c > 0:
                e1_raw_gross_day = (_f(p_raw.get("gross_reward_usd")) / mins_c) * 1440.0
                e1_scratch_day = (_f(p_raw.get("realized_scratch_pnl_usd")) / mins_c) * 1440.0
            e1_calib_net_day = e1_raw_gross_day * calib_ratio + e1_scratch_day
            break

    # Engine 2 & Engine 3 (Live closed positions + Alpha124 shadow B4/CM_B2 + R0 live-book shadow)
    live_r1_day_3pct = 0.0
    live_r0_carry_day = 0.0
    live_r1_stats: Dict[str, Any] = {}
    if isinstance(live_harvester_state, Mapping):
        closed_live = live_harvester_state.get("closed_positions") or []
        win_sec = 7.0 * 86400.0
        r1_sum, r0_sum = 0.0, 0.0
        by_slv: Dict[str, Dict[str, float]] = {}
        for tr in closed_live:
            if not isinstance(tr, Mapping):
                continue
            ts_s = (
                _parse_ts(tr.get("settled_at_utc"))
                or _parse_ts(tr.get("closed_ts"))
                or _parse_ts(tr.get("exit_ts"))
                or _parse_ts(tr.get("entry_ts"))
            )
            if ts_s <= 0.0 or (now_ts - ts_s) > win_sec:
                continue
            slv = str(tr.get("strategy_id") or tr.get("sleeve") or "").upper()
            pnl = _f(tr.get("net_pnl_usd"))
            if any(k in slv for k in ("B2_BARRIER", "SP2_NBA", "S2_RTDS", "S2_EXACT")):
                r1_sum += pnl
                st_b = by_slv.setdefault(slv, {"trades": 0.0, "pnl": 0.0})
                st_b["trades"] += 1.0
                st_b["pnl"] += pnl
            elif any(k in slv for k in ("BOND1", "BOND2", "C1_BINARY", "D1_", "NR_M1", "NR2_", "ZEROFEE1")):
                r0_sum += pnl
        live_r1_day_3pct = r1_sum / 7.0
        live_r0_carry_day = r0_sum / 7.0
        live_r1_stats = {k: {"trades": int(v["trades"]), "pnl_7d": round(v["pnl"], 4)} for k, v in by_slv.items()}

    # Alpha124 Shadow B4 normalized from shadow clip -> 3% NAV & 5.5% NAV (supports both raw list & production `by_sleeve` summary)
    sh_clip_3pct = eff_nav * 0.03
    sh_clip_55pct = eff_nav * 0.055
    shadow_b4_day_3pct = 0.0
    shadow_b4_open = 0
    shadow_b4_trades = 0
    shadow_b4_wr = 0.0
    if isinstance(alpha124_shadow_state, Mapping):
        sh_closed = alpha124_shadow_state.get("closed_positions") or []
        b4_rows = [
            r for r in sh_closed
            if isinstance(r, Mapping)
            and str(r.get("sleeve") or "").upper() == "B4_TOUCHED_BARRIER_WICK_LOCK"
            and (now_ts - (_parse_ts(r.get("closed_ts")) or _parse_ts(r.get("entry_ts")))) <= 7.0 * 86400.0
        ]
        if b4_rows:
            shadow_b4_trades = len(b4_rows)
            wins_b4 = sum(1 for r in b4_rows if _f(r.get("pnl_usd")) > 0)
            shadow_b4_wr = round(100.0 * wins_b4 / len(b4_rows), 1)
            norm_pnl_b4 = sum(_f(r.get("pnl_usd")) * (sh_clip_3pct / max(1.0, _f(r.get("notional_usd"), 100.0))) for r in b4_rows)
            span_d = max(1.0, min(7.0, (now_ts - min(_parse_ts(r.get("entry_ts")) or now_ts for r in b4_rows)) / 86400.0))
            shadow_b4_day_3pct = norm_pnl_b4 / span_d
        else:
            b4_sum = ((alpha124_shadow_state.get("by_sleeve") or {}).get("B4_TOUCHED_BARRIER_WICK_LOCK") or {})
            if isinstance(b4_sum, Mapping):
                shadow_b4_open = int(b4_sum.get("open", 0))
                shadow_b4_trades = int(b4_sum.get("closed", 0))
                shadow_b4_wr = round(_f(b4_sum.get("win_rate_pct")), 1)
                if shadow_b4_trades > 0:
                    # `realized_pnl_t1000_usd` is normalized to $1,000/trade notional; scale cleanly to 3% NAV clip
                    pnl_1k = _f(b4_sum.get("legging_adjusted_pnl_t1000_usd"), _f(b4_sum.get("realized_pnl_t1000_usd")))
                    shadow_b4_day_3pct = (pnl_1k * (sh_clip_3pct / 1000.0)) / 7.0

    # R0 Live-Book 500ms-Verified Shadow Scanner (require >= 1.0h elapsed before annualizing to $/day!)
    r0s = state.get("r0_live_book_shadow") or {}
    r0_h = max(0.0, (now_ts - _parse_ts(r0s.get("started_ts") or now_ts)) / 3600.0)
    r0_c1_day = (_f(r0s.get("elastic_c1_pnl_usd")) / r0_h) * 24.0 if r0_h >= 1.0 else 0.0
    r0_b3_day = (_f(r0s.get("bond3_pnl_usd")) / r0_h) * 24.0 if r0_h >= 1.0 else 0.0
    e3_total_day = live_r0_carry_day + r0_c1_day + r0_b3_day

    # Engine 4: Fixed 24_B3_NO_TAKER_DUMP_POLITICS (counted ONLY if realized net > 0 & PF >= 1.20)
    b3_ev = domain_b_evals.get("24_B3_NO_TAKER_DUMP_POLITICS")
    e4_rebate_day = 0.0
    if b3_ev and b3_ev["realized_run_rate_usd_day"] > 0.0 and b3_ev["realized_pf"] >= 1.20:
        e4_rebate_day = float(b3_ev["realized_run_rate_usd_day"])

    e2_total_3pct = live_r1_day_3pct + shadow_b4_day_3pct
    e2_total_55pct = e2_total_3pct * (sh_clip_55pct / max(1e-6, sh_clip_3pct))
    comb_3pct_day = e1_calib_net_day + e2_total_3pct + e3_total_day + e4_rebate_day - VM_DAILY_COST_USD
    comb_55pct_day = e1_calib_net_day + e2_total_55pct + e3_total_day + e4_rebate_day - VM_DAILY_COST_USD

    return {
        "nav_usd": round(eff_nav, 2),
        "vm_daily_cost_usd": VM_DAILY_COST_USD,
        "lp_calibration_ratio": calib_ratio,
        "lp_calibration_days": calib_days,
        "engine_1_lp": {
            "track": e1_track,
            "raw_gross_usd_day": round(e1_raw_gross_day, 4),
            "scratch_usd_day": round(e1_scratch_day, 4),
            "calibrated_net_usd_day": round(e1_calib_net_day, 4),
        },
        "engine_2_r1_and_b4": {
            "live_r1_3pct_usd_day": round(live_r1_day_3pct, 4),
            "shadow_b4_open": shadow_b4_open,
            "shadow_b4_3pct_usd_day": round(shadow_b4_day_3pct, 4),
            "shadow_b4_trades_7d": shadow_b4_trades,
            "shadow_b4_win_rate_pct": shadow_b4_wr,
            "combined_3pct_usd_day": round(e2_total_3pct, 4),
            "combined_55pct_counterfactual_usd_day": round(e2_total_55pct, 4),
            "live_r1_breakdown": live_r1_stats,
        },
        "engine_3_r0": {
            "live_carry_usd_day": round(live_r0_carry_day, 4),
            "shadow_elastic_c1_usd_day": round(r0_c1_day, 4),
            "shadow_bond3_usd_day": round(r0_b3_day, 4),
            "shadow_elastic_c1_filled": int(r0s.get("elastic_c1_filled", 0)),
            "shadow_bond3_filled": int(r0s.get("bond3_filled", 0)),
            "combined_usd_day": round(e3_total_day, 4),
        },
        "engine_4_rebates": {
            "track": "24_B3_NO_TAKER_DUMP_POLITICS",
            "counted_usd_day": round(e4_rebate_day, 4),
            "raw_run_rate_usd_day": round(b3_ev["realized_run_rate_usd_day"], 4) if b3_ev else 0.0,
            "realized_pf": b3_ev["realized_pf"] if b3_ev else 0.0,
        },
        "combined_net_3pct_clip_usd_day": round(comb_3pct_day, 4),
        "combined_net_3pct_clip_pct_day": round((comb_3pct_day / eff_nav) * 100.0, 3),
        "combined_net_55pct_clip_usd_day": round(comb_55pct_day, 4),
        "combined_net_55pct_clip_pct_day": round((comb_55pct_day / eff_nav) * 100.0, 3),
        "meets_3pct_target": (comb_3pct_day / eff_nav) >= 0.03,
        "meets_5pct_target": (comb_55pct_day / eff_nav) >= 0.05,
    }


def evaluate_graduation(
    state: Mapping[str, Any],
    *,
    baseline_20track: Optional[Mapping[str, Any]] = None,
    baseline_v3: Optional[Mapping[str, Any]] = None,
    lp_rewards_ledger: Optional[Mapping[str, Any]] = None,
    live_harvester_state: Optional[Mapping[str, Any]] = None,
    alpha124_shadow_state: Optional[Mapping[str, Any]] = None,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    now_f = float(time.time() if now_ts is None else now_ts)
    ports = state.get("portfolios") or {}
    base_ports = (baseline_20track or {}).get("portfolios") or {}
    base_v3_ports = (baseline_v3 or {}).get("portfolios") or {}

    ctrl_full = _lp_metrics(ports.get("0_CONTROL_V125") or {})
    ctrl_h2h = (
        _lp_metrics(ports.get("0_CONTROL_V125") or {}, base_ports.get("0_CONTROL_V125"))
        if base_ports.get("0_CONTROL_V125")
        else ctrl_full
    )
    ctrl_v3_h2h = (
        _lp_metrics(ports.get("0_CONTROL_V125") or {}, base_v3_ports.get("0_CONTROL_V125"))
        if base_v3_ports.get("0_CONTROL_V125")
        else ctrl_h2h
    )

    domain_a_evals: Dict[str, Dict[str, Any]] = {}
    candidate_specs: List[Tuple[str, float, str]] = [
        ("17_A2_Q2_ULTRA_DEAD_L1", DOMAIN_A_H2H_GATE_HOURS, "H2H_20"),
        ("16_A1_Q2_FORTRESS_CLEAN", DOMAIN_A_H2H_GATE_HOURS, "H2H_20"),
        ("13_Q2_BEHIND_L1_RECENTER", DOMAIN_A_FULL_GATE_HOURS, "FULL"),
        ("1_S3_S2B_PURE_MATH", DOMAIN_A_FULL_GATE_HOURS, "FULL"),
    ]
    for v3_pid in V3_DOMAIN_A_TRACKS:
        if v3_pid in ports:
            candidate_specs.append((v3_pid, DOMAIN_A_H2H_GATE_HOURS, "H2H_V3"))

    # Compute empirical LP calibration ratio from aligned full UTC days (default 0.60x when < 1 full day)
    emp_calib_ratio = 0.60
    _ctrl_p_cal = ports.get("0_CONTROL_V125") or {}
    _daily_act_cal = (lp_rewards_ledger or {}).get("daily_usd") if isinstance(lp_rewards_ledger, Mapping) else None
    _daily_ctrl_cal = _ctrl_p_cal.get("daily_gross_by_utc_date") if isinstance(_ctrl_p_cal, Mapping) else None
    if isinstance(_daily_act_cal, Mapping) and isinstance(_daily_ctrl_cal, Mapping):
        _today_c = datetime.fromtimestamp(now_f, tz=timezone.utc).strftime("%Y-%m-%d")
        _st_ts_c = _parse_ts(state.get("started_ts")) or _parse_ts(state.get("started_utc"))
        _part_day_c = ""
        if _st_ts_c > 0.0:
            _sdt_c = datetime.fromtimestamp(_st_ts_c, tz=timezone.utc)
            if (_sdt_c.hour * 60 + _sdt_c.minute) >= 30:
                _part_day_c = _sdt_c.strftime("%Y-%m-%d")
        _s_act_c, _s_mod_c = 0.0, 0.0
        for _dk_c, _mv_c in _daily_ctrl_cal.items():
            if _dk_c == _today_c or (_part_day_c and _dk_c == _part_day_c):
                continue
            _mf_c, _af_c = _f(_mv_c), _f(_daily_act_cal.get(_dk_c))
            if _mf_c >= 1.50 and _af_c >= 0.50:
                _s_act_c += _af_c
                _s_mod_c += _mf_c
        if _s_mod_c > 1e-6:
            emp_calib_ratio = round(max(0.45, min(1.00, _s_act_c / _s_mod_c)), 4)

    for pid, req_h, mode_tag in candidate_specs:
        p = ports.get(pid)
        if not isinstance(p, Mapping):
            continue
        m = _lp_metrics(p)
        if mode_tag == "H2H_V3":
            ref = ctrl_v3_h2h
            cmp_lbl = "EXACT_H2H_V3_WINDOW"
        elif mode_tag == "H2H_20":
            ref = ctrl_h2h
            cmp_lbl = "EXACT_H2H_WINDOW"
        else:
            ref = ctrl_full
            cmp_lbl = "FULL_CUMULATIVE"
        ctrl_rr = ref["run_rate_usd_day"]
        is_bleed_shield_27 = pid in {"27_A7_ZERO_BLEED_SHIELD", "28_A8_WIDE_5C_CATALYST_PULLER"}
        if is_bleed_shield_27:
            # PCL-041: 27_A7_ZERO_BLEED_SHIELD is a defensive zero-bleed passive shield (0 toxic fills is optimal!).
            # Grade strictly on zero/low bleed (<20% scratch/gross, <=$1.00 max loss), >=+$0.60/d calibrated net,
            # and beating bleeding control by >=+$0.50/d without penalizing it for avoiding toxic fills!
            rel_target = max(1.00, ctrl_rr + DOMAIN_A_MIN_ABS_DELTA_DAY)
        else:
            rel_target = max(
                DOMAIN_A_MIN_ABS_RUN_RATE_DAY,
                ctrl_rr * DOMAIN_A_MIN_REL_UPLIFT,
                ctrl_rr + DOMAIN_A_MIN_ABS_DELTA_DAY,
            )
        hrs_m = max(1e-3, m["minutes"] / 60.0)
        cal_rr_060 = round(((m["gross_usd"] * emp_calib_ratio + m["scratch_usd"]) / hrs_m) * 24.0, 4) if m["minutes"] > 0 else 0.0
        if is_bleed_shield_27:
            checks = {
                "hours_met": m["hours"] >= req_h,
                "beats_control_margin": m["run_rate_usd_day"] >= rel_target,
                "calibrated_net_positive": cal_rr_060 >= 0.60,
                "scratch_ratio_ok": m["scratch_to_gross_pct"] < 20.0,
                "max_loss_ok": m["max_single_loss_usd"] <= 1.00 + 1e-9,
                "min_2leg_fills": (
                    (m["fills_1leg"] == 0 and m["scratch_usd"] >= -1e-9)
                    or (m["fills_1leg"] <= 3 and m["scratch_usd"] >= -1.00)
                    or (
                        m["fills_2leg_merge"] >= MIN_DOMAIN_A_2LEG_FILLS
                        and m["two_leg_merge_ratio"] >= MIN_DOMAIN_A_2LEG_MERGE_RATIO
                    )
                ),
                "oos_stress_positive": (
                    m["daily_days_count"] >= 2
                    and m["oos_net_usd"] > 0.0
                    and m["oos_pf"] >= MIN_DOMAIN_A_OOS_PF
                    and (m["daily_days_count"] < 3 or m["leave_best_day_out_net_usd"] > 0.0)
                ),
            }
        else:
            checks = {
                "hours_met": m["hours"] >= req_h,
                "beats_control_margin": m["run_rate_usd_day"] >= rel_target,
                "calibrated_net_positive": cal_rr_060 >= 1.50,
                "scratch_ratio_ok": m["scratch_to_gross_pct"] < (DOMAIN_A_MAX_SCRATCH_TO_GROSS * 100.0),
                "max_loss_ok": m["max_single_loss_usd"] <= DOMAIN_A_MAX_SINGLE_LOSS_USD + 1e-9,
                "min_2leg_fills": (
                    m["fills_2leg_merge"] >= MIN_DOMAIN_A_2LEG_FILLS
                    and m["two_leg_merge_ratio"] >= MIN_DOMAIN_A_2LEG_MERGE_RATIO
                ),
                "oos_stress_positive": (
                    m["daily_days_count"] >= 2
                    and m["oos_net_usd"] > 0.0
                    and m["oos_pf"] >= MIN_DOMAIN_A_OOS_PF
                    and (m["daily_days_count"] < 3 or m["leave_best_day_out_net_usd"] > 0.0)
                ),
            }
        if not checks["hours_met"]:
            verdict = "COLLECTING"
        elif all(checks.values()):
            verdict = "PASS"
        else:
            verdict = "FAIL"
        domain_a_evals[pid] = {
            "track": pid,
            "comparison_mode": cmp_lbl,
            "required_hours": req_h,
            "hours_remaining": round(max(0.0, req_h - m["hours"]), 2),
            "metrics": m,
            "calibrated_net_060_usd_day": cal_rr_060,
            "control_ref_run_rate_usd_day": ctrl_rr,
            "required_min_run_rate_usd_day": round(rel_target, 4),
            "delta_vs_control_usd_day": round(m["run_rate_usd_day"] - ctrl_rr, 4),
            "checks": checks,
            "verdict": verdict,
        }

    # Pick Domain A overall verdict & single winning profile (ranking passing v3 tracks by calibrated net `0.60x`!)
    a2 = domain_a_evals.get("17_A2_Q2_ULTRA_DEAD_L1")
    a1 = domain_a_evals.get("16_A1_Q2_FORTRESS_CLEAN")
    q2 = domain_a_evals.get("13_Q2_BEHIND_L1_RECENTER")
    s3 = domain_a_evals.get("1_S3_S2B_PURE_MATH")
    v3_passing = sorted(
        [domain_a_evals[k] for k in V3_DOMAIN_A_TRACKS if k in domain_a_evals and domain_a_evals[k]["verdict"] == "PASS"],
        key=lambda r: (-r["calibrated_net_060_usd_day"], -r["metrics"]["run_rate_usd_day"]),
    )

    domain_a_winner: Optional[str] = None
    if v3_passing:
        best_v3 = v3_passing[0]
        # Phase 2 guard: ANY L1-join v3 track must beat passing 16_A1 by >= +10% (same safety bar as 17_A2!)
        best_legacy_cal = max(
            [ev["calibrated_net_060_usd_day"] for ev in (a1, a2) if ev and ev["verdict"] == "PASS"],
            default=0.0,
        )
        l1_uplift_ok = True
        if best_v3["track"] in L1_JOIN_DOMAIN_A_TRACKS and a1 and a1["verdict"] == "PASS":
            l1_uplift_ok = best_v3["metrics"]["run_rate_usd_day"] >= a1["metrics"]["run_rate_usd_day"] * DOMAIN_A_A2_OVER_A1_MIN_UPLIFT
        if l1_uplift_ok and best_v3["calibrated_net_060_usd_day"] > best_legacy_cal:
            domain_a_winner = best_v3["track"]
    if domain_a_winner is None:
        if a2 and a2["verdict"] == "PASS":
            if a1 and a1["verdict"] == "PASS":
                if a2["metrics"]["run_rate_usd_day"] >= a1["metrics"]["run_rate_usd_day"] * DOMAIN_A_A2_OVER_A1_MIN_UPLIFT:
                    domain_a_winner = "17_A2_Q2_ULTRA_DEAD_L1"
                else:
                    domain_a_winner = "16_A1_Q2_FORTRESS_CLEAN"
            else:
                domain_a_winner = "17_A2_Q2_ULTRA_DEAD_L1"
        elif a1 and a1["verdict"] == "PASS":
            domain_a_winner = "16_A1_Q2_FORTRESS_CLEAN"
        elif q2 and q2["verdict"] == "PASS":
            domain_a_winner = "13_Q2_BEHIND_L1_RECENTER"
        elif s3 and s3["verdict"] == "PASS":
            domain_a_winner = "1_S3_S2B_PURE_MATH"

    any_a_collecting = any(ev["verdict"] == "COLLECTING" for ev in domain_a_evals.values())
    if domain_a_winner:
        # Wait until ALL active clean 48h H2H contenders (`16_A1`, `17_A2`, and any present `V3_DOMAIN_A_TRACKS`)
        # complete their 48h clocks before graduating, preventing an earlier-started track (e.g. 17_A2) from
        # locking out a higher-EV v3 track (e.g. 26_COMBINED / 20_A3 / 23_A6) that finishes 7.6h later!
        active_clean_48h_keys = ("16_A1_Q2_FORTRESS_CLEAN", "17_A2_Q2_ULTRA_DEAD_L1") + V3_DOMAIN_A_TRACKS
        clean_contenders_collecting = any(
            (domain_a_evals.get(k) or {}).get("verdict") == "COLLECTING"
            for k in active_clean_48h_keys
        )
        if clean_contenders_collecting:
            domain_a_status = "COLLECTING_WAIT_CLEAN_H2H"
            domain_a_manifest = None
        else:
            domain_a_status = "READY_FOR_LIVE_GRADUATION"
            domain_a_manifest = _domain_a_promotion_manifest(domain_a_winner)
    elif any_a_collecting:
        domain_a_status = "COLLECTING"
        domain_a_manifest = None
    else:
        domain_a_status = "NO_GRADUATION_KEEP_CONTROL"
        domain_a_manifest = None

    # Domain B Realized Round-Trip 48h Final Gate (`18_B1`, `19_B2`, plus fixed `24_B3_NO_TAKER_DUMP_POLITICS`)
    domain_b_evals: Dict[str, Dict[str, Any]] = {}
    for rkey, pid in (
        ("b3_passive_merge_pol_sports", "24_B3_NO_TAKER_DUMP_POLITICS"),
        ("b1_rebate_pol_sports", "18_B1_REBATE_POL_SPORTS_L1"),
        ("b2_obi_pol_sports", "19_B2_OBI_POL_SPORTS"),
    ):
        rb = state.get(rkey)
        if not isinstance(rb, Mapping):
            continue
        rt_start = _f(rb.get("rt_started_ts"), now_f)
        rt_mins_act = _f(rb.get("rt_minutes_active"), 0.0)
        rt_h = round(rt_mins_act / 60.0, 2) if rt_mins_act > 0.0 else round(max(0.0, (now_f - rt_start) / 3600.0), 2)
        # Per-category proof: only enable sports_fees_v3 in live manifest when >= 10 profitable sports fills exist!
        by_ft_b = rb.get("rt_by_fee_type") if isinstance(rb.get("rt_by_fee_type"), Mapping) else {}
        sp_rec_b = by_ft_b.get("sports_fees_v3") if isinstance(by_ft_b.get("sports_fees_v3"), Mapping) else {}
        sp_n_b = int(sp_rec_b.get("closed", sp_rec_b.get("trades", 0)) or 0)
        sp_pnl_b = _f(sp_rec_b.get("net_pnl_usd", sp_rec_b.get("pnl_usd")), 0.0)
        proven_fts_b = ["politics_elections_fees"] + (["sports_fees_v3"] if (sp_n_b >= 10 and sp_pnl_b > 0.0) else [])
        closed = int(rb.get("rt_closed_trades", 0))
        mk = int(rb.get("rt_maker_exits", 0))
        mg = int(rb.get("rt_merge_exits", 0))
        to_ex = int(rb.get("rt_taker_timeout_exits", 0))
        st_ex = int(rb.get("rt_taker_stop_exits", 0))
        mk_pct = round((100.0 * mk / closed), 2) if closed > 0 else 0.0
        rt_net = round(_f(rb.get("rt_realized_pnl_usd")), 6)
        rt_rr = round((rt_net / max(1e-3, rt_h)) * 24.0, 4) if rt_h > 0 else 0.0
        gw = _f(rb.get("rt_gross_wins_usd"))
        gl = _f(rb.get("rt_gross_losses_usd"))
        rt_pf = round(gw / max(1e-6, gl), 3) if gl > 0 else (99.0 if gw > 0 else 0.0)
        max_l = round(_f(rb.get("rt_max_single_loss_usd")), 4)

        checks = {
            "hours_met": rt_h >= DOMAIN_B_GATE_HOURS,
            "min_trades_met": closed >= DOMAIN_B_MIN_CLOSED_TRADES,
            "realized_pf_ok": rt_pf >= DOMAIN_B_MIN_REALIZED_PF,
            "realized_net_day_ok": rt_rr >= DOMAIN_B_MIN_NET_DAY_USD and rt_net > 0.0,
            "maker_exit_pct_ok": mk_pct >= DOMAIN_B_MIN_MAKER_EXIT_PCT,
            "max_loss_ok": max_l <= DOMAIN_B_MAX_SINGLE_LOSS_USD + 1e-9,
            "domain_b_not_retired": not DOMAIN_B_RETIRED,
        }
        if DOMAIN_B_RETIRED or pid.startswith(("18_B1", "19_B2", "24_B3")):
            verdict = "RETIRED_PERMANENTLY"
        elif not checks["hours_met"]:
            verdict = "COLLECTING"
        elif all(checks.values()):
            verdict = "PASS"
        else:
            verdict = "DEAD_RETIRE_PERMANENT"

        domain_b_evals[pid] = {
            "track": pid,
            "state_key": rkey,
            "required_hours": DOMAIN_B_GATE_HOURS,
            "hours_elapsed": rt_h,
            "hours_remaining": round(max(0.0, DOMAIN_B_GATE_HOURS - rt_h), 2),
            "closed_trades": closed,
            "maker_exits": mk,
            "merge_exits": mg,
            "taker_timeout_exits": to_ex,
            "taker_stop_exits": st_ex,
            "maker_exit_pct": mk_pct,
            "realized_pnl_usd": rt_net,
            "realized_run_rate_usd_day": rt_rr,
            "realized_pf": rt_pf,
            "rebates_usd": round(_f(rb.get("rt_total_rebates_usd")), 6),
            "taker_fees_usd": round(_f(rb.get("rt_total_taker_fees_usd")), 6),
            "max_single_loss_usd": max_l,
            "proven_fee_types": proven_fts_b,
            "checks": checks,
            "verdict": verdict,
        }

    b_pass = [ev for ev in domain_b_evals.values() if ev["verdict"] == "PASS"]
    b_coll = [ev for ev in domain_b_evals.values() if ev["verdict"] == "COLLECTING"]
    if DOMAIN_B_RETIRED:
        domain_b_winner = None
        domain_b_status = "RETIRED_PERMANENTLY"
        domain_b_manifest = None
    elif b_coll:
        # Wait until ALL active Domain B tracks (including `24_B3_NO_TAKER_DUMP_POLITICS`) finish their 48h clock
        # so an earlier-started track cannot prematurely crown a winner or declare retirement!
        domain_b_winner = None
        domain_b_status = "COLLECTING"
        domain_b_manifest = None
    elif b_pass:
        b_pass.sort(key=lambda r: -(r["realized_run_rate_usd_day"]))
        domain_b_winner = b_pass[0]["track"]
        domain_b_status = "READY_FOR_CANARY_GRADUATION"
        domain_b_manifest = _domain_b_promotion_manifest(
            domain_b_winner, allowed_fee_types=b_pass[0].get("proven_fee_types")
        )
    else:
        domain_b_winner = None
        domain_b_status = "DEAD_RETIRE_PERMANENT"
        domain_b_manifest = None

    b4_eval = _evaluate_b4_shadow_graduation(alpha124_shadow_state, now_ts=now_f)
    mode_summary = _compute_full_3to5pct_mode_summary(
        state,
        domain_a_evals=domain_a_evals,
        domain_b_evals=domain_b_evals,
        lp_rewards_ledger=lp_rewards_ledger,
        live_harvester_state=live_harvester_state,
        alpha124_shadow_state=alpha124_shadow_state,
        now_ts=now_f,
    )

    return {
        "schema": "dominus_shadow_graduation_report_v2",
        "evaluated_utc": datetime.fromtimestamp(now_f, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "control_full": ctrl_full,
        "control_h2h": ctrl_h2h,
        "control_v3_h2h": ctrl_v3_h2h,
        "domain_a": {
            "status": domain_a_status,
            "winner": domain_a_winner,
            "candidates": domain_a_evals,
            "promotion_manifest": domain_a_manifest,
        },
        "domain_b": {
            "status": domain_b_status,
            "winner": domain_b_winner,
            "candidates": domain_b_evals,
            "promotion_manifest": domain_b_manifest,
        },
        "b4_wick_lock": b4_eval,
        "full_3to5pct_mode_summary": mode_summary,
    }


def render_graduation_markdown(report: Mapping[str, Any]) -> str:
    da = report["domain_a"]
    db = report["domain_b"]
    lines = [
        "# Dominus Shadow-to-Prod Graduation & Promotion Report",
        "",
        f"**Evaluated:** `{report['evaluated_utc']}` | **Domain A Status:** `{da['status']}` | **Domain B Status:** `{db['status']}`",
        "",
        "## 1. Domain A — Passive Liquidity Rewards (`LP_2A`) Graduation Gate",
        f"- **Criteria:** `>= 72h` full (`>= 48h` exact H2H for `16_A1`/`17_A2`), `>= +15%` & `>= +$0.50/d` vs Control, scratch/gross `< 30%`, max 1-slot loss `<= $1.50`.",
        f"- **Control Reference:** Full = `${report['control_full']['run_rate_usd_day']:+.2f}/d` (`{report['control_full']['hours']:.1f}h`) | Exact H2H = `${report['control_h2h']['run_rate_usd_day']:+.2f}/d` (`{report['control_h2h']['hours']:.1f}h`)",
        "",
        "| Track | Mode | Progress | Run-Rate | vs Control | Scratch/Gross | Max Loss | Fills | Verdict |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for ev in da["candidates"].values():
        m = ev["metrics"]
        lines.append(
            f"| `{ev['track']}` | `{ev['comparison_mode']}` | `{m['hours']:.1f}h / {ev['required_hours']:.0f}h` | **`${m['run_rate_usd_day']:+.2f}/d`** | `{ev['delta_vs_control_usd_day']:+.2f}/d` | `{m['scratch_to_gross_pct']:.1f}%` | `${m['max_single_loss_usd']:.2f}` | `{m['fills_1leg']}` | **{ev['verdict']}** |"
        )
    if da.get("promotion_manifest"):
        pm = da["promotion_manifest"]
        lines.extend([
            "",
            f"### Domain A Winner Ready for Live Merge: `{pm['winner_track']}`",
            "```json",
            json.dumps(pm["config_deltas"], indent=2, sort_keys=True),
            "```",
        ])

    lines.extend([
        "",
        "## 2. Domain B — Active Maker Rebates (`20m` Passive + `MERGE` Exit) Final 48h Realized Gate",
        "- **Criteria:** `>= 48h`, `>= 20` closed round-trips, **Realized PF `>= 1.35`**, Realized Net `>= +$1.00/d`, Passive Maker/Merge Exits `>= 75%`, Max Loss `<= $1.25` (else **`DEAD_RETIRE_PERMANENT`**).",
        "",
        "| Track | Progress | Closed | Maker [Merge] % | Realized Net | Run-Rate | Rebates / Fees | Max Loss | Realized PF | Verdict |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for ev in db["candidates"].values():
        lines.append(
            f"| `{ev['track']}` | `{ev['hours_elapsed']:.1f}h / {ev['required_hours']:.0f}h` | `{ev['closed_trades']}` | `{ev['maker_exits']} [{ev['merge_exits']}] ({ev['maker_exit_pct']:.0f}%)` | `${ev['realized_pnl_usd']:+.4f}` | **`${ev['realized_run_rate_usd_day']:+.2f}/d`** | `${ev['rebates_usd']:.3f} / -${ev['taker_fees_usd']:.3f}` | `${ev['max_single_loss_usd']:.2f}` | **`{ev['realized_pf']:.2f}`** | **{ev['verdict']}** |"
        )
    if db.get("promotion_manifest"):
        pm = db["promotion_manifest"]
        lines.extend([
            "",
            f"### Domain B Winner Ready for `$20->$40` Canary Merge: `{pm['winner_track']}`",
            "```json",
            json.dumps(pm["config_deltas"], indent=2, sort_keys=True),
            "```",
        ])
    elif db["status"] == "DEAD_RETIRE_PERMANENT":
        lines.extend([
            "",
            "### Domain B Final Decision: `DEAD_RETIRE_PERMANENT`",
            "- Keep `riskless_boxes.enable_d1_rebate_maker_canary = false` permanently and archive findings in `docs/POLYMARKET_EXPERIMENT_GRAVEYARD_AND_LEDGER.md`.",
        ])

    ms = report.get("full_3to5pct_mode_summary")
    if isinstance(ms, Mapping):
        e1 = ms["engine_1_lp"]
        e2 = ms["engine_2_r1_and_b4"]
        e3 = ms["engine_3_r0"]
        e4 = ms["engine_4_rebates"]
        lines.extend([
            "",
            f"## 3. Unified `${ms['nav_usd']:.2f}`-NAV 4-Engine Full `3–5%+` Mode Executive Summary",
            f"- **Empirical LP Calibration Ratio:** `{ms['lp_calibration_ratio']:.2f}x` (`{ms['lp_calibration_days']}` aligned full UTC days vs `0_CONTROL_V125`)",
            "",
            "| Engine | Source / Track | Baseline (`3%` R1 Clip) | Guarded Counterfactual (`5.5%` R1 Clip) | Notes |",
            "| :--- | :--- | :---: | :---: | :--- |",
            f"| **Engine 1: LP Rewards** | `{e1['track']}` | `${e1['calibrated_net_usd_day']:+.2f}/d` | `${e1['calibrated_net_usd_day']:+.2f}/d` | Raw `${e1['raw_gross_usd_day']:.2f}/d` x `{ms['lp_calibration_ratio']:.2f}` + scratch `${e1['scratch_usd_day']:+.2f}/d` |",
            f"| **Engine 2: Guarded R1 + B4** | Live `B2`/`SP2`/`S2` + Shadow `B4` | `${e2['combined_3pct_usd_day']:+.2f}/d` | `${e2['combined_55pct_counterfactual_usd_day']:+.2f}/d` | Shadow `B4`: `{e2.get('shadow_b4_open', 0)}` open, `{e2['shadow_b4_trades_7d']}` closed (`{e2['shadow_b4_win_rate_pct']:.1f}%` WR) |",
            f"| **Engine 3: Pure R0** | Live `BOND1`/`2` + `500ms` `C1`/`BOND3` | `${e3['combined_usd_day']:+.2f}/d` | `${e3['combined_usd_day']:+.2f}/d` | Verified fills: `C1={e3['shadow_elastic_c1_filled']}`, `BOND3={e3['shadow_bond3_filled']}` |",
            f"| **Engine 4: Maker Rebates** | `{e4['track']}` | `${e4['counted_usd_day']:+.2f}/d` | `${e4['counted_usd_day']:+.2f}/d` | Raw `${e4['raw_run_rate_usd_day']:+.2f}/d`, PF=`{e4['realized_pf']:.2f}` (counted only if >0 & PF>=1.20) |",
            f"| **Infrastructure Cost** | `kraken-finland` VM | `-$0.000/d` | `-$0.000/d` | Excluded (sunk VM fixed cost) |",
            f"| **COMBINED NET** | **All 4 Engines Post-VM** | **`${ms['combined_net_3pct_clip_usd_day']:+.2f}/d` (`{ms['combined_net_3pct_clip_pct_day']:+.2f}%/d`)** | **`${ms['combined_net_55pct_clip_usd_day']:+.2f}/d` (`{ms['combined_net_55pct_clip_pct_day']:+.2f}%/d`)** | 3% target: `{ms['meets_3pct_target']}` / 5% target: `{ms['meets_5pct_target']}` |",
        ])
    return "\n".join(lines) + "\n"


def _load_json_optional(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else None
    except Exception:
        return None


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Dominus Shadow Rewards Arena Graduation Gate Evaluator")
    parser.add_argument("--data-dir", type=str, default=str(DEFAULT_DATA_DIR), help="Local shadow lab directory")
    parser.add_argument("--sync-remote", action="store_true", help="Pull latest read-only arena_state.json from kraken-finland first")
    parser.add_argument("--fail-unless-ready", action="store_true", help="Exit 2 unless at least one domain cleared graduation")
    args = parser.parse_args(argv)

    data_dir = Path(args.data_dir)
    if args.sync_remote:
        sync_remote_shadow_state(data_dir)

    state_path = data_dir / "arena_state.json"
    if not state_path.exists():
        print(f"ERROR: {state_path} not found. Pass --sync-remote to pull from {REMOTE_HOST}.", file=sys.stderr)
        return 1

    state = json.loads(state_path.read_text(encoding="utf-8"))
    baseline = _load_json_optional(data_dir / "arena_state.pre_20track.bak.json")
    baseline_v3 = _load_json_optional(data_dir / "arena_state.pre_v3_3to5pct.bak.json")
    prod_dir = data_dir / "prod_telemetry"
    lp_ledger = _load_json_optional(prod_dir / "lp_rewards_ledger.json") or _load_json_optional(REPO_ROOT / "data" / "polymarket" / "lp_rewards_ledger.json")
    live_st = _load_json_optional(prod_dir / "live_harvester_state.json") or _load_json_optional(REPO_ROOT / "data" / "polymarket" / "live_harvester_state.json")
    a124_st = _load_json_optional(prod_dir / "alpha124_shadow_state.json") or _load_json_optional(REPO_ROOT / "data" / "polymarket" / "alpha124_shadow_state.json")
    report = evaluate_graduation(
        state,
        baseline_20track=baseline,
        baseline_v3=baseline_v3,
        lp_rewards_ledger=lp_ledger,
        live_harvester_state=live_st,
        alpha124_shadow_state=a124_st,
    )
    md = render_graduation_markdown(report)

    out_json = data_dir / "GRADUATION_REPORT.json"
    out_md = data_dir / "GRADUATION_REPORT.md"
    tmp_j = out_json.with_suffix(".json.tmp")
    tmp_j.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp_j, out_json)
    tmp_m = out_md.with_suffix(".md.tmp")
    tmp_m.write_text(md, encoding="utf-8")
    os.replace(tmp_m, out_md)

    print(md)
    if args.fail_unless_ready:
        ready = report["domain_a"]["status"] == "READY_FOR_LIVE_GRADUATION" or report["domain_b"]["status"] in {
            "READY_FOR_CANARY_GRADUATION",
            "DEAD_RETIRE_PERMANENT",
        }
        return 0 if ready else 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
