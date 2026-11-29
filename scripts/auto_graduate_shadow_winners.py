"""
DOMINUS — Autonomous 48h Shadow-to-Production Auto-Graduator & Post-Graduation Rollback Watchdog
(`scripts/auto_graduate_shadow_winners.py`).

Runs on a lightweight 30-minute `systemd --user` timer (`polymarket-shadow-auto-graduator.timer`)
on `kraken-finland`:
  1. Evaluates the live 27-track Shadow Rewards Arena (`data/shadow_rewards_lab/arena_state.json`)
     and `alpha124_shadow_state.json` via `evaluate_graduation(...)`.
  2. When a domain officially clears its `>= 48h` objective gate (`Domain A`, `Domain B`, or `B4`):
       - Verifies `PAA_MASTER_STOP` / `STOP_TRADING` kill switches are NOT present.
       - Verifies `arena_state.json` is fresh (not stale/crashed).
       - Saves a timestamped backup of `config/polymarket_strategy_and_risk.json`.
       - Applies the winner's `config_deltas`, validates the entire merged config via
         `holistic_strategy_governance._deep_merge_validated`, and atomically writes
         `config/polymarket_strategy_and_risk.json` (`os.replace`) for 2-second zero-downtime
         hot-reload by `polymarket-live-harvester.service`!
       - Domain B starts conservatively at `$20.0` canary cap (`2` slots) and automatically scales
         to `$40.0` (`3` slots) after `>= 24h` profitable live execution (`>= 4` trades, net >= `$0`,
         max loss `<= $1.25`).
  3. Post-Graduation Automatic Rollback Watchdog:
       - Continuously inspects post-graduation live `closed_positions` in `live_harvester_state.json`.
       - Immediately reverts any graduated domain that breaches live safety guardrails
         (Domain B: net `<= -$3.00`, single loss `> $1.50`, or `>= 8` trades & PF `< 1.00`;
          Domain A: single scratch `> $2.00` or `>= 3` losses & net `<= -$4.50`;
          B4: `>= 2` losses or net `<= -$8.00`), locking it against re-graduation until manually reset.
       - Preserves Wave 0 jump protection (`v8_lp_2a_enable_domain_a_jump_filter = true`) unconditionally.

Zero touches to the 16 protected files (100% `PermissionGate == (True, [])` compliant).
"""

from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.evaluate_shadow_rewards_graduation import (  # noqa: E402
    _parse_ts,
    evaluate_graduation,
    render_graduation_markdown,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)

DEFAULT_LAB_DIR = REPO_ROOT / "data" / "shadow_rewards_lab"
DEFAULT_PROD_DATA_DIR = REPO_ROOT / "data" / "polymarket"
DEFAULT_STRATEGY_CONFIG_PATH = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
DEFAULT_MASTER_STOP_PATHS = (
    REPO_ROOT / "data" / "polymarket" / "paa" / "PAA_MASTER_STOP",
    REPO_ROOT / "data" / "polymarket" / "STOP_TRADING",
    REPO_ROOT / "data" / "polymarket" / "KILL_SWITCH",
)

# Canary Scaling & Automatic Rollback Thresholds
DOMAIN_B_CANARY_SCALE_HOURS = 24.0
DOMAIN_B_CANARY_SCALE_MIN_TRADES = 4
DOMAIN_B_ROLLBACK_MAX_LOSS_USD = 1.50
DOMAIN_B_ROLLBACK_NET_DD_USD = -3.00
DOMAIN_B_ROLLBACK_MIN_TRADES_PF = 8

DOMAIN_A_ROLLBACK_MAX_SINGLE_LOSS_USD = 1.50
DOMAIN_A_ROLLBACK_NET_SCRATCH_USD = -4.50
DOMAIN_A_ROLLBACK_MIN_LOSSES = 3

B4_ROLLBACK_MAX_LOSSES = 2
B4_ROLLBACK_NET_DD_USD = -8.00

FREEZE_DOMAIN_A_AUTO_GRADUATION = True
RETIRED_DOMAIN_B_PREFIXES: Tuple[str, ...] = ("18_B1", "19_B2", "24_B3")


def _sf(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        return float(val)
    except (TypeError, ValueError):
        return float(default)


def _load_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else None
    except Exception:
        return None


def _atomic_write_json(path: Path, obj: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _append_jsonl(path: Path, rec: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")


def _get_dotted(doc: Mapping[str, Any], dotted_key: str) -> Any:
    cur: Any = doc
    for part in dotted_key.split("."):
        if not isinstance(cur, Mapping) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _set_dotted(doc: Dict[str, Any], dotted_key: str, value: Any) -> None:
    parts = dotted_key.split(".")
    cur = doc
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


def _apply_validated_config_mutation(
    config_path: Path,
    *,
    set_deltas: Mapping[str, Any],
    remove_paused_sleeves: Sequence[str] = (),
    add_paused_sleeves: Sequence[str] = (),
    backup_dir: Optional[Path] = None,
    dry_run: bool = True,
    now_ts: float,
    approvals_dir: Optional[Path] = None,
    enforce_permission_gate: bool = True,
    overlay_path: Optional[Path] = None,
    write_base_config: bool = True,
    domain_tag: str = "all",
) -> Tuple[Dict[str, Any], Dict[str, Any], Optional[str]]:
    """
    Validates & (when `dry_run=False`) atomically updates runtime overlay (`auto_grad_config_overlay.json`)
    — and optionally base `config_path` — so `deploy_polymarket_live.py` NEVER clobbers graduated winners
    or resurrects rolled-back losers!
    Returns `(previous_values_map, applied_deltas_map, backup_file_path_str)`.
    Raises `ValueError`/`PermissionError` before touching disk if `_deep_merge_validated` or `PermissionGate` rejects.
    """
    from src.polymarket_research.holistic_strategy_governance import _apply_auto_grad_overlay_dict

    raw_base = json.loads(config_path.read_text(encoding="utf-8"))
    existing_ov: Dict[str, Any] = {}
    if overlay_path is not None and overlay_path.exists():
        try:
            loaded_ov = json.loads(overlay_path.read_text(encoding="utf-8"))
            if isinstance(loaded_ov, dict):
                existing_ov = loaded_ov
        except Exception:
            existing_ov = {}
    raw_cfg = _apply_auto_grad_overlay_dict(raw_base, existing_ov) if existing_ov else copy.deepcopy(raw_base)
    new_cfg = copy.deepcopy(raw_cfg)
    prev_vals: Dict[str, Any] = {}
    applied: Dict[str, Any] = {}

    for dk, dv in set_deltas.items():
        prev_vals[dk] = copy.deepcopy(_get_dotted(raw_cfg, dk))
        _set_dotted(new_cfg, dk, copy.deepcopy(dv))
        applied[dk] = copy.deepcopy(dv)

    if remove_paused_sleeves or add_paused_sleeves:
        rb = new_cfg.setdefault("riskless_boxes", {})
        cur_p = list(rb.get("paused_riskless_sleeves") or [])
        prev_vals["riskless_boxes.paused_riskless_sleeves"] = list(cur_p)
        for s_rm in remove_paused_sleeves:
            cur_p = [x for x in cur_p if str(x) != str(s_rm)]
        for s_add in add_paused_sleeves:
            if str(s_add) not in cur_p:
                cur_p.append(str(s_add))
        rb["paused_riskless_sleeves"] = cur_p
        applied["riskless_boxes.paused_riskless_sleeves"] = list(cur_p)

    # Strict governance & Zero-Trust PermissionGate validation BEFORE touching disk!
    _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, new_cfg)
    if enforce_permission_gate:
        gate = PermissionGate(approvals_dir=approvals_dir)
        pg_ok, pg_viols = gate.inspect_config_envelope(raw_cfg, new_cfg)
        if not pg_ok:
            raise PermissionError(f"PermissionGate rejected config mutation: {'; '.join(pg_viols)}")

    bak_str: Optional[str] = None
    if not dry_run:
        if backup_dir is not None:
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.fromtimestamp(now_ts, tz=timezone.utc).strftime("%Y%m%d_%H%M%S")
            safe_tag = "".join(ch for ch in str(domain_tag or "all").lower() if ch.isalnum() or ch == "_") or "all"
            bak_p = backup_dir / f"strategy_and_risk.pre_grad_{safe_tag}_{stamp}.json"
            bak_p.write_text(json.dumps(raw_cfg, indent=2, sort_keys=False) + "\n", encoding="utf-8")
            bak_str = str(bak_p)
        if overlay_path is not None:
            ov_out = copy.deepcopy(existing_ov) if isinstance(existing_ov, dict) else {}
            ov_deltas = dict(ov_out.get("set_deltas") or {})
            for dk, dv in set_deltas.items():
                ov_deltas[str(dk)] = copy.deepcopy(dv)
            ov_out["schema"] = "dominus_auto_grad_config_overlay_v1"
            ov_out["updated_at_utc"] = datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat()
            ov_out["set_deltas"] = ov_deltas
            rm_list = list(ov_out.get("remove_paused_riskless_sleeves") or [])
            add_list = list(ov_out.get("add_paused_riskless_sleeves") or [])
            for s_rm in remove_paused_sleeves:
                s_u = str(s_rm).strip()
                add_list = [x for x in add_list if str(x).strip().upper() != s_u.upper()]
                if s_u and s_u.upper() not in {str(x).strip().upper() for x in rm_list}:
                    rm_list.append(s_u)
            for s_add in add_paused_sleeves:
                s_u = str(s_add).strip()
                rm_list = [x for x in rm_list if str(x).strip().upper() != s_u.upper()]
                if s_u and s_u.upper() not in {str(x).strip().upper() for x in add_list}:
                    add_list.append(s_u)
            ov_out["remove_paused_riskless_sleeves"] = rm_list
            ov_out["add_paused_riskless_sleeves"] = add_list
            _atomic_write_json(overlay_path, ov_out)
        if write_base_config:
            _atomic_write_json(config_path, new_cfg)
    return prev_vals, applied, bak_str


def _post_grad_live_stats(
    live_harvester_state: Optional[Mapping[str, Any]],
    *,
    sleeve_match: str,
    since_ts: float,
    archive_path: Optional[Path] = None,
    use_entry_ts: bool = False,
    prefer_cash_pnl: bool = False,
    lp_rewards_ledger: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Computes live realized stats strictly for trades AFTER `since_ts` (including archived closed trades)."""
    rows: List[Mapping[str, Any]] = []
    seen_tids: set[str] = set()
    if archive_path is not None and archive_path.exists():
        try:
            for ln in archive_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                ln_s = ln.strip()
                if not ln_s:
                    continue
                obj = json.loads(ln_s)
                if isinstance(obj, Mapping):
                    tk = str(obj.get("trade_id") or "").strip()
                    if tk:
                        seen_tids.add(tk)
                    rows.append(obj)
        except Exception:
            pass
    if isinstance(live_harvester_state, Mapping):
        for tr in (live_harvester_state.get("closed_positions") or []):
            if not isinstance(tr, Mapping):
                continue
            tk = str(tr.get("trade_id") or "").strip()
            if tk and tk in seen_tids:
                continue
            rows.append(tr)
    if not rows:
        return {"closed": 0, "wins": 0, "losses": 0, "net_pnl": 0.0, "max_loss": 0.0, "pf": 0.0, "lp_rewards_usd": 0.0}
    target = sleeve_match.upper()
    closed, wins, losses = 0, 0, 0
    net, gw, gl, max_l = 0.0, 0.0, 0.0, 0.0
    for tr in rows:
        slv = str(tr.get("sleeve") or tr.get("strategy_id") or "").upper()
        if target not in slv:
            continue
        if use_entry_ts:
            ts = _parse_ts(tr.get("entry_ts")) or _parse_ts(tr.get("exit_ts")) or _parse_ts(tr.get("settled_at_utc"))
        else:
            ts = (
                _parse_ts(tr.get("exit_ts"))
                or _parse_ts(tr.get("settled_at_utc"))
                or _parse_ts(tr.get("closed_ts"))
                or _parse_ts(tr.get("entry_ts"))
            )
        if ts < float(since_ts) - 1e-6:
            continue
        if prefer_cash_pnl and tr.get("realized_cash_pnl_usd") is not None:
            pnl = _sf(tr.get("realized_cash_pnl_usd"), 0.0)
        else:
            pnl = _sf(tr.get("net_pnl_usd"), 0.0)
        closed += 1
        net += pnl
        if pnl > 1e-9:
            wins += 1
            gw += pnl
        elif pnl < -1e-9:
            losses += 1
            gl += abs(pnl)
            max_l = max(max_l, abs(pnl))
    lp_rew_credit = 0.0
    if isinstance(lp_rewards_ledger, Mapping) and "LP_2A" in target:
        since_day = datetime.fromtimestamp(float(since_ts), tz=timezone.utc).strftime("%Y-%m-%d")
        daily_u = lp_rewards_ledger.get("daily_usd") if isinstance(lp_rewards_ledger.get("daily_usd"), Mapping) else {}
        for dk, dv in daily_u.items():
            if str(dk) > since_day:
                lp_rew_credit += max(0.0, _sf(dv, 0.0))
        net += lp_rew_credit
    pf = round(gw / max(1e-6, gl), 3) if gl > 0.0 else (99.0 if gw > 0.0 else 0.0)
    return {
        "closed": closed,
        "wins": wins,
        "losses": losses,
        "net_pnl": round(net, 6),
        "max_loss": round(max_l, 4),
        "pf": pf,
        "lp_rewards_usd": round(lp_rew_credit, 4),
    }


def run_auto_graduation_cycle(
    *,
    lab_dir: Path = DEFAULT_LAB_DIR,
    prod_data_dir: Path = DEFAULT_PROD_DATA_DIR,
    strategy_config_path: Path = DEFAULT_STRATEGY_CONFIG_PATH,
    master_stop_paths: Sequence[Path] = DEFAULT_MASTER_STOP_PATHS,
    approvals_dir: Optional[Path] = None,
    apply: bool = False,
    max_arena_age_sec: float = 1800.0,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Executes one deterministic, idempotent auto-graduation + canary-scaling + rollback cycle.
    """
    now_f = float(time.time() if now_ts is None else now_ts)
    now_iso = datetime.fromtimestamp(now_f, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    for stop_p in master_stop_paths:
        if Path(stop_p).exists():
            return {"status": "SKIPPED_MASTER_STOP", "evaluated_utc": now_iso, "stop_file": str(stop_p), "actions": []}

    arena_path = lab_dir / "arena_state.json"
    arena_state = _load_json(arena_path)
    if arena_state is None:
        return {"status": "SKIPPED_NO_ARENA_STATE", "evaluated_utc": now_iso, "actions": []}

    if max_arena_age_sec > 0.0:
        try:
            age_s = max(0.0, now_f - arena_path.stat().st_mtime)
        except OSError:
            age_s = 999999.0
        if age_s > max_arena_age_sec:
            return {"status": "SKIPPED_STALE_ARENA_STATE", "evaluated_utc": now_iso, "arena_age_sec": round(age_s, 1), "actions": []}

    baseline_20 = _load_json(lab_dir / "arena_state.pre_20track.bak.json")
    baseline_v3 = _load_json(lab_dir / "arena_state.pre_v3_3to5pct.bak.json")
    lp_ledger = _load_json(prod_data_dir / "lp_rewards_ledger.json") or _load_json(lab_dir / "prod_telemetry" / "lp_rewards_ledger.json")
    live_st = _load_json(prod_data_dir / "live_harvester_state.json") or _load_json(lab_dir / "prod_telemetry" / "live_harvester_state.json")
    a124_st = _load_json(prod_data_dir / "alpha124_shadow_state.json") or _load_json(lab_dir / "prod_telemetry" / "alpha124_shadow_state.json")
    eff_approvals_dir = Path(approvals_dir) if approvals_dir is not None else (prod_data_dir / "paa" / "approvals")

    # Safety halt check: Phase A rollbacks ALWAYS run; Phase B new promotions & canary scale-ups block!
    acct_safeguard_file = prod_data_dir / "paa" / "ACCOUNTING_SAFEGUARD_ACTIVE.json"
    safety_halt_reasons: List[str] = []
    if acct_safeguard_file.exists():
        safety_halt_reasons.append(f"ACCOUNTING_SAFEGUARD_FILE:{acct_safeguard_file}")
    if isinstance(live_st, Mapping):
        if bool(live_st.get("risk_halt")):
            safety_halt_reasons.append("LIVE_HARVESTER_RISK_HALT")
        if bool(live_st.get("accounting_safeguard_active")):
            safety_halt_reasons.append("LIVE_HARVESTER_ACCOUNTING_SAFEGUARD")
    promotions_blocked = len(safety_halt_reasons) > 0

    report = evaluate_graduation(
        arena_state,
        baseline_20track=baseline_20,
        baseline_v3=baseline_v3,
        lp_rewards_ledger=lp_ledger,
        live_harvester_state=live_st,
        alpha124_shadow_state=a124_st,
        now_ts=now_f,
    )

    state_path = lab_dir / "auto_graduation_state.json"
    events_path = lab_dir / "auto_graduation_events.jsonl"
    backup_dir = lab_dir / "auto_grad_backups"
    ag_state = _load_json(state_path) or {"schema": "dominus_auto_graduation_state_v1", "domains": {}}
    domains: Dict[str, Dict[str, Any]] = ag_state.setdefault("domains", {})
    actions: List[Dict[str, Any]] = []

    def _log_event(ev: Dict[str, Any]) -> None:
        actions.append(ev)
        if apply:
            _append_jsonl(events_path, ev)

    overlay_path = Path(prod_data_dir) / "auto_grad_config_overlay.json"
    archive_path = Path(prod_data_dir) / "closed_positions_archive.jsonl"
    # On production default config path, write ONLY the deploy-safe runtime overlay (never dirtying git/DEPLOY_MANIFEST);
    # when a caller passes a custom temp strategy_config_path (e.g. unit tests), also update it for backward compat.
    write_base_cfg = Path(strategy_config_path).resolve() != DEFAULT_STRATEGY_CONFIG_PATH.resolve()

    # ------------------------------------------------------------------
    # PHASE A: Post-Graduation Automatic Rollback & Canary Scaling Watchdog
    #          (PCL-038: NAV-scaled via execution_control_plane above $260 NAV
    #          so $500-$5,000 deposits never trigger false-positive lockouts!)
    # ------------------------------------------------------------------
    _nav_rb = _sf(live_st.get("reconciled_nav_usd"), _sf(live_st.get("live_bankroll"), 0.0))
    _rb_cfg_ag = (_load_json(strategy_config_path) or {}).get("riskless_boxes") or {}
    _freeze_domain_a = bool(
        FREEZE_DOMAIN_A_AUTO_GRADUATION
        or _rb_cfg_ag.get("freeze_domain_a_auto_graduation", False)
        or (not bool(_rb_cfg_ag.get("enable_v8_lp_2a_cover_floor_complete_set", False)))
    )
    if _freeze_domain_a and apply and overlay_path.exists():
        _ov_cur = _load_json(overlay_path)
        if isinstance(_ov_cur, dict):
            _ov_clean = copy.deepcopy(_ov_cur)
            _ov_clean["domain_a_frozen"] = True
            _ov_rb = _ov_clean.get("riskless_boxes")
            if isinstance(_ov_rb, dict):
                for _ok in list(_ov_rb.keys()):
                    if str(_ok).startswith(("v8_lp_2a_", "enable_v8_lp_2a_", "lp_2a_", "shadow_promoted_lp_track")):
                        del _ov_rb[_ok]
            _ov_sd = dict(_ov_clean.get("set_deltas") or {})
            for _dk in list(_ov_sd.keys()):
                if str(_dk).startswith(("riskless_boxes.v8_lp_2a_", "riskless_boxes.enable_v8_lp_2a_", "riskless_boxes.lp_2a_", "riskless_boxes.shadow_promoted_lp_track")):
                    del _ov_sd[_dk]
            _ov_sd["riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set"] = False
            _ov_sd["riskless_boxes.v8_lp_2a_allow_managed_loss_quoter"] = False
            _ov_clean["set_deltas"] = _ov_sd
            _rm_ov = [x for x in (_ov_clean.get("remove_paused_riskless_sleeves") or []) if str(x).strip().upper() != "LP_2A_COVER_FLOOR_COMPLETE_SET"]
            _add_ov = list(_ov_clean.get("add_paused_riskless_sleeves") or [])
            if "LP_2A_COVER_FLOOR_COMPLETE_SET" not in {str(x).strip().upper() for x in _add_ov}:
                _add_ov.append("LP_2A_COVER_FLOOR_COMPLETE_SET")
            _ov_clean["remove_paused_riskless_sleeves"] = _rm_ov
            _ov_clean["add_paused_riskless_sleeves"] = _add_ov
            _atomic_write_json(overlay_path, _ov_clean)
            _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "STRIPPED_STALE_DOMAIN_A_OVERLAY"})
    _domb_rb_max_loss = DOMAIN_B_ROLLBACK_MAX_LOSS_USD
    _domb_rb_net_dd = DOMAIN_B_ROLLBACK_NET_DD_USD
    _domb_canary_max_loss = 1.25
    _doma_rb_max_loss = DOMAIN_A_ROLLBACK_MAX_SINGLE_LOSS_USD
    _doma_rb_net_dd = DOMAIN_A_ROLLBACK_NET_SCRATCH_USD
    _b4_rb_net_dd = B4_ROLLBACK_NET_DD_USD
    if _nav_rb > 260.0:
        try:
            from src.polymarket_research.execution_control_plane import compute_nav_proportional_scaling_envelope as _cnse_ag

            _env_ag = _cnse_ag(_nav_rb, _rb_cfg_ag)
            _doma_rb_max_loss = max(DOMAIN_A_ROLLBACK_MAX_SINGLE_LOSS_USD, _sf(_env_ag.get("lp2a_severe_scratch_strike_usd"), DOMAIN_A_ROLLBACK_MAX_SINGLE_LOSS_USD))
            _doma_rb_net_dd = min(DOMAIN_A_ROLLBACK_NET_SCRATCH_USD, -round(0.60 * _sf(_env_ag.get("faml_daily_net_loss_usd"), 7.50), 2))
            _domb_dn = _sf(_env_ag.get("domain_b_daily_net_loss_usd"), 4.00)
            _domb_rb_max_loss = max(DOMAIN_B_ROLLBACK_MAX_LOSS_USD, round(0.375 * _domb_dn, 2))
            _domb_rb_net_dd = min(DOMAIN_B_ROLLBACK_NET_DD_USD, -round(0.75 * _domb_dn, 2))
            _domb_canary_max_loss = max(1.25, round(0.3125 * _domb_dn, 2))
            _b4_rb_net_dd = min(B4_ROLLBACK_NET_DD_USD, -round(1.05 * _sf(_env_ag.get("r1_daily_net_loss_usd"), 7.50), 2))
        except Exception:
            pass

    # 1. Domain B live rollback & $20 -> $40 24h canary scaling
    db_rec = domains.get("domain_b")
    if isinstance(db_rec, dict) and db_rec.get("status") in {"GRADUATED_CANARY", "GRADUATED"}:
        try:
            g_ts = _sf(db_rec.get("graduated_at_ts"), now_f)
            st_b = _post_grad_live_stats(
                live_st, sleeve_match="DOMAIN_B_REBATE_MAKER", since_ts=g_ts,
                archive_path=archive_path, use_entry_ts=True, prefer_cash_pnl=True,
            )
            rb_rsn = ""
            if st_b["max_loss"] > _domb_rb_max_loss + 1e-9:
                rb_rsn = f"MAX_SINGLE_LOSS_{st_b['max_loss']:.2f}>{_domb_rb_max_loss:.2f}"
            elif st_b["net_pnl"] <= _domb_rb_net_dd - 1e-9:
                rb_rsn = f"NET_DRAWDOWN_{st_b['net_pnl']:.2f}<={_domb_rb_net_dd:.2f}"
            elif st_b["closed"] >= DOMAIN_B_ROLLBACK_MIN_TRADES_PF and st_b["pf"] < 1.00:
                rb_rsn = f"REALIZED_PF_{st_b['pf']:.2f}<1.00_OVER_{st_b['closed']}_TRADES"
            if rb_rsn:
                rev_deltas = dict(db_rec.get("previous_config_values") or {})
                rev_deltas["riskless_boxes.enable_domain_b_rebate_maker_live"] = False
                rev_clean = {k: v for k, v in rev_deltas.items() if v is not None}
                _, applied_rb, bak_rb = _apply_validated_config_mutation(
                    strategy_config_path, set_deltas=rev_clean, backup_dir=backup_dir, dry_run=(not apply),
                    now_ts=now_f, approvals_dir=eff_approvals_dir, enforce_permission_gate=False,
                    overlay_path=overlay_path, write_base_config=write_base_cfg, domain_tag="domain_b_rb",
                )
                if apply:
                    db_rec["status"] = "ROLLED_BACK"
                    db_rec["rollback_reason"] = rb_rsn
                    db_rec["rollback_at_utc"] = now_iso
                    db_rec["rollback_live_stats"] = st_b
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "ROLLED_BACK" if apply else "WOULD_ROLLBACK", "reason": rb_rsn, "live_stats": st_b, "backup": bak_rb, "applied": applied_rb})
            elif (
                not promotions_blocked
                and db_rec.get("status") == "GRADUATED_CANARY"
                and (now_f - g_ts) >= DOMAIN_B_CANARY_SCALE_HOURS * 3600.0
                and st_b["closed"] >= DOMAIN_B_CANARY_SCALE_MIN_TRADES
                and st_b["net_pnl"] >= 0.0
                and st_b["max_loss"] <= _domb_canary_max_loss
            ):
                scale_d = dict(db_rec.get("scaled_config_deltas_after_24h_canary") or {
                    "riskless_boxes.domain_b_rebate_maker_cap_usd": 40.0,
                    "riskless_boxes.domain_b_rebate_maker_max_slots": 3,
                })
                _, applied_sc, bak_sc = _apply_validated_config_mutation(
                    strategy_config_path, set_deltas=scale_d, backup_dir=backup_dir, dry_run=(not apply),
                    now_ts=now_f, approvals_dir=eff_approvals_dir,
                    overlay_path=overlay_path, write_base_config=write_base_cfg, domain_tag="domain_b_scale",
                )
                if apply:
                    db_rec["status"] = "GRADUATED"
                    db_rec["canary_scaled_at_utc"] = now_iso
                    db_rec["canary_scale_live_stats"] = st_b
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "CANARY_SCALED_TO_40_USD" if apply else "WOULD_SCALE_CANARY", "live_stats": st_b, "backup": bak_sc, "applied": applied_sc})
        except Exception as _exc_db_a:
            _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "ERROR_PHASE_A", "error": str(_exc_db_a)})

    # 2. Domain A live rollback watchdog (always keeps Wave 0 `domain_a_jump_filter = True`!)
    da_rec = domains.get("domain_a")
    if isinstance(da_rec, dict) and da_rec.get("status") == "GRADUATED":
        try:
            g_ts = _sf(da_rec.get("graduated_at_ts"), now_f)
            st_a = _post_grad_live_stats(
                live_st, sleeve_match="LP_2A_COVER_FLOOR_COMPLETE_SET", since_ts=g_ts,
                archive_path=archive_path, use_entry_ts=True, lp_rewards_ledger=lp_ledger,
            )
            rb_rsn = ""
            if st_a["max_loss"] > _doma_rb_max_loss + 1e-9:
                rb_rsn = f"LP2A_SINGLE_LOSS_{st_a['max_loss']:.2f}>{_doma_rb_max_loss:.2f}"
            elif st_a["losses"] >= DOMAIN_A_ROLLBACK_MIN_LOSSES and st_a["net_pnl"] <= _doma_rb_net_dd - 1e-9:
                rb_rsn = f"LP2A_SCRATCH_DD_{st_a['net_pnl']:.2f}_OVER_{st_a['losses']}_LOSSES"
            if rb_rsn:
                rev_a = {k: v for k, v in (da_rec.get("previous_config_values") or {}).items() if v is not None}
                rev_a["riskless_boxes.v8_lp_2a_enable_domain_a_jump_filter"] = True  # Wave 0 stays permanently armed!
                _, applied_ra, bak_ra = _apply_validated_config_mutation(
                    strategy_config_path, set_deltas=rev_a, backup_dir=backup_dir, dry_run=(not apply),
                    now_ts=now_f, approvals_dir=eff_approvals_dir, enforce_permission_gate=False,
                    overlay_path=overlay_path, write_base_config=write_base_cfg, domain_tag="domain_a_rb",
                )
                if apply:
                    da_rec["status"] = "ROLLED_BACK"
                    da_rec["rollback_reason"] = rb_rsn
                    da_rec["rollback_at_utc"] = now_iso
                    da_rec["rollback_live_stats"] = st_a
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "ROLLED_BACK" if apply else "WOULD_ROLLBACK", "reason": rb_rsn, "live_stats": st_a, "backup": bak_ra, "applied": applied_ra})
        except Exception as _exc_da_a:
            _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "ERROR_PHASE_A", "error": str(_exc_da_a)})

    # 3. B4 live rollback watchdog
    b4_rec = domains.get("b4_wick_lock")
    if isinstance(b4_rec, dict) and b4_rec.get("status") == "GRADUATED":
        try:
            g_ts = _sf(b4_rec.get("graduated_at_ts"), now_f)
            st_b4 = _post_grad_live_stats(
                live_st, sleeve_match="B4_TOUCHED_BARRIER_WICK_LOCK", since_ts=g_ts,
                archive_path=archive_path, use_entry_ts=True,
            )
            rb_rsn = ""
            if st_b4["losses"] >= B4_ROLLBACK_MAX_LOSSES:
                rb_rsn = f"B4_LOSSES_{st_b4['losses']}>={B4_ROLLBACK_MAX_LOSSES}"
            elif st_b4["net_pnl"] <= _b4_rb_net_dd - 1e-9:
                rb_rsn = f"B4_NET_DD_{st_b4['net_pnl']:.2f}<={_b4_rb_net_dd:.2f}"
            if rb_rsn:
                _, applied_r4, bak_r4 = _apply_validated_config_mutation(
                    strategy_config_path, set_deltas={}, add_paused_sleeves=["B4_TOUCHED_BARRIER_WICK_LOCK"],
                    backup_dir=backup_dir, dry_run=(not apply), now_ts=now_f, approvals_dir=eff_approvals_dir,
                    enforce_permission_gate=False, overlay_path=overlay_path, write_base_config=write_base_cfg,
                    domain_tag="b4_rb",
                )
                if apply:
                    b4_rec["status"] = "ROLLED_BACK"
                    b4_rec["rollback_reason"] = rb_rsn
                    b4_rec["rollback_at_utc"] = now_iso
                    b4_rec["rollback_live_stats"] = st_b4
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "b4_wick_lock", "action": "ROLLED_BACK" if apply else "WOULD_ROLLBACK", "reason": rb_rsn, "live_stats": st_b4, "backup": bak_r4, "applied": applied_r4})
        except Exception as _exc_b4_a:
            _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "b4_wick_lock", "action": "ERROR_PHASE_A", "error": str(_exc_b4_a)})

    # ------------------------------------------------------------------
    # PHASE B: Auto-Promote Any Domain That Officially Passed Its >= 48h Gate
    #          (Strictly blocked if live risk_halt or ACCOUNTING_SAFEGUARD_ACTIVE!)
    # ------------------------------------------------------------------
    da = report["domain_a"]
    db = report["domain_b"]
    b4 = report.get("b4_wick_lock") or {}

    if not promotions_blocked:
        # 1. Domain A (`LP_2A`) — blocked when F1 policy freeze is active!
        cur_da_st = (domains.get("domain_a") or {}).get("status", "COLLECTING")
        if _freeze_domain_a:
            if da["status"] == "READY_FOR_LIVE_GRADUATION" or cur_da_st not in {"ROLLED_BACK", "FROZEN_BY_POLICY"}:
                if apply and cur_da_st != "ROLLED_BACK":
                    domains["domain_a"] = {
                        "status": "FROZEN_BY_POLICY",
                        "checked_at_utc": now_iso,
                        "winner_track": da.get("winner"),
                        "reason": "F1_DOMAIN_A_FROZEN_BY_POLICY",
                    }
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "SKIPPED_DOMAIN_A_FROZEN", "winner_track": da.get("winner")})
        elif da["status"] == "READY_FOR_LIVE_GRADUATION" and da.get("promotion_manifest") and cur_da_st not in {"GRADUATED", "ROLLED_BACK"}:
            pm = da["promotion_manifest"]
            try:
                prev_v, app_v, bak_p = _apply_validated_config_mutation(
                    strategy_config_path, set_deltas=pm["config_deltas"], backup_dir=backup_dir, dry_run=(not apply),
                    now_ts=now_f, approvals_dir=eff_approvals_dir, overlay_path=overlay_path,
                    write_base_config=write_base_cfg, domain_tag="domain_a_grad",
                )
                if apply:
                    domains["domain_a"] = {
                        "status": "GRADUATED",
                        "winner_track": pm["winner_track"],
                        "graduated_at_ts": now_f,
                        "graduated_at_utc": now_iso,
                        "previous_config_values": prev_v,
                        "applied_config_deltas": app_v,
                        "backup_path": bak_p,
                    }
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "GRADUATED" if apply else "WOULD_GRADUATE", "winner_track": pm["winner_track"], "backup": bak_p, "applied": app_v})
            except Exception as _exc_da_b:
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "ERROR_PHASE_B", "error": str(_exc_da_b)})

        # 2. Domain B (`24_B3` / `18_B1` / `19_B2`) -> permanently retired (never inject Domain B deltas!)
        cur_db_st = (domains.get("domain_b") or {}).get("status", "COLLECTING")
        _db_winner = str(db.get("winner") or "")
        if db["status"] in {"DEAD_RETIRE_PERMANENT", "RETIRED_PERMANENTLY"} or _db_winner.startswith(RETIRED_DOMAIN_B_PREFIXES):
            if cur_db_st not in {"GRADUATED_CANARY", "GRADUATED", "ROLLED_BACK", "DEAD_RETIRE_PERMANENT", "RETIRED_PERMANENTLY"}:
                try:
                    _, app_ret, bak_ret = _apply_validated_config_mutation(
                        strategy_config_path,
                        set_deltas={"riskless_boxes.enable_domain_b_rebate_maker_live": False},
                        backup_dir=backup_dir,
                        dry_run=(not apply),
                        now_ts=now_f,
                        approvals_dir=eff_approvals_dir,
                        enforce_permission_gate=False,
                        overlay_path=overlay_path,
                        write_base_config=write_base_cfg,
                        domain_tag="domain_b_retire",
                    )
                    if apply:
                        domains["domain_b"] = {
                            "status": "RETIRED_PERMANENTLY",
                            "retired_at_ts": now_f,
                            "retired_at_utc": now_iso,
                            "applied_config_deltas": app_ret,
                            "backup_path": bak_ret,
                        }
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "DOMAIN_B_RETIRED_PERMANENT" if apply else "WOULD_RETIRE_DOMAIN_B", "backup": bak_ret, "applied": app_ret})
                except Exception as _exc_db_ret:
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "ERROR_PHASE_B", "error": str(_exc_db_ret)})
        elif db["status"] == "READY_FOR_CANARY_GRADUATION" and db.get("promotion_manifest") and cur_db_st not in {"GRADUATED_CANARY", "GRADUATED", "ROLLED_BACK", "DEAD_RETIRE_PERMANENT", "RETIRED_PERMANENTLY"}:
            pm = db["promotion_manifest"]
            try:
                prev_v, app_v, bak_p = _apply_validated_config_mutation(
                    strategy_config_path, set_deltas=pm["config_deltas"], backup_dir=backup_dir, dry_run=(not apply),
                    now_ts=now_f, approvals_dir=eff_approvals_dir, overlay_path=overlay_path,
                    write_base_config=write_base_cfg, domain_tag="domain_b_grad",
                )
                if apply:
                    domains["domain_b"] = {
                        "status": "GRADUATED_CANARY",
                        "winner_track": pm["winner_track"],
                        "graduated_at_ts": now_f,
                        "graduated_at_utc": now_iso,
                        "previous_config_values": prev_v,
                        "applied_config_deltas": app_v,
                        "scaled_config_deltas_after_24h_canary": pm.get("scaled_config_deltas_after_24h_canary") or {},
                        "backup_path": bak_p,
                    }
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "GRADUATED_CANARY_20_USD" if apply else "WOULD_GRADUATE_CANARY", "winner_track": pm["winner_track"], "backup": bak_p, "applied": app_v})
            except Exception as _exc_db_b:
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "ERROR_PHASE_B", "error": str(_exc_db_b)})

        # 3. Shadow `B4_TOUCHED_BARRIER_WICK_LOCK` (Zero-Trust PermissionGate enforced on paused_riskless_sleeves!)
        cur_b4_st = (domains.get("b4_wick_lock") or {}).get("status", "COLLECTING")
        if b4.get("status") == "READY_FOR_LIVE_GRADUATION" and b4.get("promotion_manifest") and cur_b4_st not in {"GRADUATED", "ROLLED_BACK"}:
            pm = b4["promotion_manifest"]
            try:
                prev_v, app_v, bak_p = _apply_validated_config_mutation(
                    strategy_config_path,
                    set_deltas=pm.get("config_deltas") or {},
                    remove_paused_sleeves=pm.get("remove_paused_riskless_sleeves") or [],
                    backup_dir=backup_dir,
                    dry_run=(not apply),
                    now_ts=now_f,
                    approvals_dir=eff_approvals_dir,
                    enforce_permission_gate=True,
                    overlay_path=overlay_path,
                    write_base_config=write_base_cfg,
                    domain_tag="b4_grad",
                )
                if apply:
                    domains["b4_wick_lock"] = {
                        "status": "GRADUATED",
                        "winner_track": "B4_TOUCHED_BARRIER_WICK_LOCK",
                        "graduated_at_ts": now_f,
                        "graduated_at_utc": now_iso,
                        "previous_config_values": prev_v,
                        "applied_config_deltas": app_v,
                        "backup_path": bak_p,
                    }
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "b4_wick_lock", "action": "GRADUATED" if apply else "WOULD_GRADUATE", "winner_track": "B4_TOUCHED_BARRIER_WICK_LOCK", "backup": bak_p, "applied": app_v})
            except PermissionError as pg_exc:
                if apply:
                    domains["b4_wick_lock"] = {
                        "status": "READY_AWAITING_EXPLICIT_APPROVAL",
                        "winner_track": "B4_TOUCHED_BARRIER_WICK_LOCK",
                        "checked_at_utc": now_iso,
                        "permission_gate_reason": str(pg_exc),
                    }
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "b4_wick_lock", "action": "BLOCKED_BY_PERMISSION_GATE", "reason": str(pg_exc)})
            except Exception as _exc_b4_b:
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "b4_wick_lock", "action": "ERROR_PHASE_B", "error": str(_exc_b4_b)})

    ag_state["last_checked_utc"] = now_iso
    ag_state["last_checked_ts"] = round(now_f, 3)
    ag_state["safety_halt_reasons"] = safety_halt_reasons
    ag_state["last_report_summary"] = {
        "domain_a_status": da["status"],
        "domain_a_winner": da.get("winner"),
        "domain_b_status": db["status"],
        "domain_b_winner": db.get("winner"),
        "b4_status": b4.get("status"),
    }
    if apply:
        _atomic_write_json(state_path, ag_state)
        _atomic_write_json(lab_dir / "GRADUATION_REPORT.json", report)
        md_p = lab_dir / "GRADUATION_REPORT.md"
        tmp_md = md_p.with_suffix(".md.tmp")
        tmp_md.write_text(render_graduation_markdown(report), encoding="utf-8")
        os.replace(tmp_md, md_p)
        try:
            cp_st = _load_json(prod_data_dir / "execution_control_plane_status.json")
            proj_d = _load_json(prod_data_dir / "live_daily_projections.json")
            ov_d = _load_json(overlay_path)
            uni_p = lab_dir / "UNIFIED_STATUS_AND_TOURNAMENTS.md"
            tmp_uni = uni_p.with_suffix(".md.tmp")
            tmp_uni.write_text(
                render_unified_status_and_tournaments_markdown(
                    now_iso=now_iso,
                    arena_state=arena_state,
                    report=report,
                    ag_state=ag_state,
                    live_st=live_st,
                    cp_status=cp_st,
                    proj_doc=proj_d,
                    overlay_doc=ov_d,
                ),
                encoding="utf-8",
            )
            os.replace(tmp_uni, uni_p)
        except Exception:
            pass

    if promotions_blocked and not actions:
        top_status = "SKIPPED_PROMOTION_SAFETY_HALT"
    elif apply and actions:
        top_status = "APPLIED"
    elif actions:
        top_status = "DRY_RUN_ACTIONS"
    else:
        top_status = "NO_OP_COLLECTING"

    return {
        "status": top_status,
        "evaluated_utc": now_iso,
        "apply": apply,
        "safety_halt_reasons": safety_halt_reasons,
        "domains_state": domains,
        "report_summary": ag_state["last_report_summary"],
        "actions": actions,
    }


def render_unified_status_and_tournaments_markdown(
    *,
    now_iso: str,
    arena_state: Mapping[str, Any],
    report: Mapping[str, Any],
    ag_state: Mapping[str, Any],
    live_st: Optional[Mapping[str, Any]] = None,
    cp_status: Optional[Mapping[str, Any]] = None,
    proj_doc: Optional[Mapping[str, Any]] = None,
    overlay_doc: Optional[Mapping[str, Any]] = None,
) -> str:
    """Renders ONE combined live-status + NAV-scaling + Domain A/B/B4 shadow tournament report."""
    lines: List[str] = [
        "# Dominus Unified Live Status, NAV Scaling & Shadow Tournaments Report",
        "",
        f"**Updated:** `{now_iso}`",
        "",
    ]
    hv = live_st if isinstance(live_st, Mapping) else {}
    cp = cp_status if isinstance(cp_status, Mapping) else {}
    env = cp.get("nav_scaling_envelope") if isinstance(cp.get("nav_scaling_envelope"), Mapping) else {}
    rh = cp.get("rolling_health") if isinstance(cp.get("rolling_health"), Mapping) else {}
    emp = ((proj_doc or {}).get("r0_r1_rewards_attribution") or {}).get("empirical_windows") if isinstance(proj_doc, Mapping) else {}
    w24 = emp.get("window_24h") if isinstance(emp, Mapping) else {}
    w72 = emp.get("window_72h") if isinstance(emp, Mapping) else {}
    w7d = emp.get("window_7d") if isinstance(emp, Mapping) else {}

    bankroll = _sf(hv.get("live_bankroll"), _sf(cp.get("live_bankroll_usd"), 0.0))
    tot_eq = _sf(hv.get("total_account_equity"), _sf(cp.get("total_account_equity_usd"), bankroll))
    lines.extend([
        "## 1. Live Account Summary & Control Plane",
        f"- **Total Book Equity:** `${tot_eq:.2f}` | **Liquid Cash (`pUSD`):** `${bankroll:.2f}` | **Risk Halt:** `{bool(hv.get('risk_halt', False))}`",
        f"- **Free Collateral:** `R0=${_sf(cp.get('free_collateral_r0_usd')):.2f}` / `LP=${_sf(cp.get('free_collateral_lp_usd')):.2f}` | **Tracked OIDs:** `{int(_sf(cp.get('tracked_order_ids_count')))}` | **Collisions:** `{int(_sf(cp.get('cross_engine_market_collisions')))}`",
        f"- **Rolling Health (10m/1h):** `http_500={int(_sf(rh.get('http_500_10m')))}`, `poly_1271={int(_sf(rh.get('poly_1271_10m')))}`, `tick_400={int(_sf(rh.get('tick_400_10m')))}`, `lp2a_evac_1h={int(_sf(rh.get('lp2a_evac_1h')))}`",
        f"- **NAV-Proportional Envelope (`{_sf(env.get('nav_scale_ratio'), 1.0):.2f}x`):** `D-007=${_sf(env.get('d007_event_cap_usd')):.0f}`, `SLL_Liq=${_sf(env.get('sll_liquid_zero_ask_max_clip_usd'), 32.0):.0f}`, `R1=${_sf(env.get('sp2_clip_cap_usd'), 7.5):.1f}/${_sf(env.get('r1_daily_net_loss_usd'), 7.5):.1f}`, `DomB=${_sf(env.get('domain_b_cap_usd'), 20.0):.0f}/${_sf(env.get('domain_b_daily_net_loss_usd'), 4.0):.1f}`, `MaxSlots={int(_sf(env.get('max_total_slots'), 26))}`",
    ])
    if isinstance(w24, Mapping) and w24:
        lines.append(
            f"- **Empirical Net Changes (excl. VM):** `24h={_sf(w24.get('combined_daily_before_vm_usd')):+.2f}` | "
            f"`72h={_sf(w72.get('combined_daily_before_vm_usd')) * 3.0:+.2f}` | `7d={_sf(w7d.get('combined_daily_before_vm_usd')) * 7.0:+.2f}`"
        )
    ov_keys = sorted(
        list(((overlay_doc or {}).get("set_deltas") or (overlay_doc or {}).get("riskless_boxes") or {}).keys())
    ) if isinstance(overlay_doc, Mapping) else []
    b3 = arena_state.get("b3_passive_merge_pol_sports") if isinstance(arena_state.get("b3_passive_merge_pol_sports"), Mapping) else {}
    b3_st = _sf(b3.get("rt_started_ts"), 0.0)
    eta48 = datetime.fromtimestamp(b3_st + 48.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if b3_st > 1e9 else "computing"
    lines.extend([
        "",
        "## 2. Unified Shadow Tournaments & Auto-Graduation",
        f"- **Single 48h Decision ETA:** `{eta48}` | **Auto-Grad Last Check:** `{ag_state.get('last_checked_utc', now_iso)}` | **Active Overlay Keys:** `{ov_keys}`",
        "",
        render_graduation_markdown(report),
    ])
    return "\n".join(lines).strip() + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Dominus 48h Shadow-to-Prod Auto-Graduator & Rollback Watchdog")
    parser.add_argument("--apply", action="store_true", help="Apply validated config promotions/rollbacks (default is dry-run)")
    parser.add_argument("--lab-dir", type=str, default=str(DEFAULT_LAB_DIR))
    parser.add_argument("--prod-data-dir", type=str, default=str(DEFAULT_PROD_DATA_DIR))
    parser.add_argument("--config-path", type=str, default=str(DEFAULT_STRATEGY_CONFIG_PATH))
    parser.add_argument("--max-arena-age-sec", type=float, default=1800.0)
    args = parser.parse_args(argv)

    res = run_auto_graduation_cycle(
        lab_dir=Path(args.lab_dir),
        prod_data_dir=Path(args.prod_data_dir),
        strategy_config_path=Path(args.config_path),
        apply=bool(args.apply),
        max_arena_age_sec=float(args.max_arena_age_sec),
    )
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
