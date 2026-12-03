#!/usr/bin/env python3
"""
AUTONOMOUS POST-TRADE FORENSIC AUDITOR (LIVE REAL-MONEY KRAKEN-FINLAND ONLY)
============================================================================
1. Queries `kraken-finland:/home/skybullet1987/quant_pipeline/data/polymarket/live_harvester_state.json`
   for real-money Polymarket trades and `polymarket-live-harvester.service` health.
2. Automatically marks winning real-money trades (`won == True`) as `PROFIT_OK`.
3. Surfaces any newly settled losing real-money trades (`won == False`) in `uninspected_losses`.
4. Provides deterministic CLI actions for the Antigravity Forensic Agent:
   - `python audit_losing_trades.py --check`
   - `python audit_losing_trades.py --mark-audited <trade_id> --verdict <EXPECTED_LOSS|BUG_FIXED> --notes "<reason>"`
   - `python audit_losing_trades.py --redeploy`
"""
import argparse
import contextlib
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

REPO_DIR = Path(os.getenv("DOMINUS_REPO_DIR") or Path(__file__).resolve().parent)
DATA_DIR = Path(os.getenv("POLYMARKET_DATA_DIR", "").strip() or (REPO_DIR / "data" / "polymarket"))
AUDIT_STATE_FILE = DATA_DIR / "forensic_audit_state.json"
_DEFAULT_AUDIT_LOCK_FILE = DATA_DIR / "forensic_audit_state.lock"
AUDIT_LOCK_FILE = _DEFAULT_AUDIT_LOCK_FILE
AUDIT_LEDGER_FILE = DATA_DIR / "forensic_audit_ledger.jsonl"
WFO_HYPOTHESIS_QUEUE_FILE = DATA_DIR / "wfo_hypothesis_queue.jsonl"


def _resolve_audit_paths(data_dir: Optional[Path] = None) -> tuple[Path, Path, Path]:
    if data_dir is not None:
        d = Path(data_dir)
        return (
            d / "forensic_audit_state.json",
            d / "forensic_audit_ledger.jsonl",
            d / "wfo_hypothesis_queue.jsonl",
        )
    return (Path(AUDIT_STATE_FILE), Path(AUDIT_LEDGER_FILE), Path(WFO_HYPOTHESIS_QUEUE_FILE))


@contextlib.contextmanager
def _audit_state_lock(timeout_sec: float = 10.0, data_dir: Optional[Path] = None) -> Iterator[None]:
    """Cross-process atomic file lock preventing concurrent monitor/PAA races on forensic_audit_state.json."""
    lock_path = (
        (Path(data_dir) / "forensic_audit_state.lock")
        if data_dir is not None
        else ((Path(DATA_DIR) / "forensic_audit_state.lock") if AUDIT_LOCK_FILE == _DEFAULT_AUDIT_LOCK_FILE else Path(AUDIT_LOCK_FILE))
    )
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "r+b" if lock_path.exists() else "w+b")
    deadline = time.monotonic() + max(0.5, timeout_sec)
    locked = False
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    fh.seek(0, os.SEEK_END)
                    if fh.tell() == 0:
                        fh.write(b"\x00")
                        fh.flush()
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out acquiring exclusive audit lock: {lock_path}")
                time.sleep(0.05)
        yield
    finally:
        if locked:
            try:
                if os.name == "nt":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        fh.close()

AUDIT_CLASSIFICATIONS = (
    "PLUMBING_0_PARAM",
    "SEQUENCE_TELEMETRY_REQUIRED",
    "PARAM_WFO_REQUIRED",
    "EXPECTED_VARIANCE_NO_CHANGE",
    "WIN_AUTO_CLEARED",
)
_TYPE2_PARAM_TOKENS = (
    "min_cushion", "dist_pct", "z_strike", "min_z", "sigma_1h", "max_px", "min_px", "kelly", "wrong_side_thresh",
)
_TUNE_VERBS = ("tighten", "widen", "raise", "lower", "increase", "decrease", "tune", "adjust threshold")
RISKLESS_PAA_LOCK_TS = 1793757900.0
from src.polymarket_research.sleeve_registry import (
    ALWAYS_QUARANTINED_LIVE_SLEEVES as _CANON_ALWAYS_QUARANTINED_LIVE_SLEEVES,
    GRADUATED_TOURNAMENT_SLEEVES as _CANON_GRADUATED_TOURNAMENT_SLEEVES,
    GUARDED_R1_CANARY_SLEEVES as _CANON_GUARDED_R1_CANARY_SLEEVES,
    MANAGED_BOUNDED_RISK_SLEEVES as _CANON_MANAGED_SLEEVES,
    RETIRED_DIRECTIONAL_SLEEVES as _CANON_RETIRED_DIRECTIONAL_SLEEVES,
)

LEGACY_DIRECTIONAL_SLEEVES = set(_CANON_RETIRED_DIRECTIONAL_SLEEVES)
MANAGED_R1_AND_FAML_SLEEVES = set(_CANON_MANAGED_SLEEVES) | set(_CANON_GRADUATED_TOURNAMENT_SLEEVES)
MANAGED_BOUNDED_RISK_SLEEVES = MANAGED_R1_AND_FAML_SLEEVES
ALWAYS_QUARANTINED_LIVE_SLEEVES = set(_CANON_ALWAYS_QUARANTINED_LIVE_SLEEVES)
_RISK_ANOMALY_STATUSES = {"UNRESOLVED_BALANCE_DISCREPANCY", "ENTRY_OUTCOME_UNKNOWN", "EXIT_CANCEL_PENDING"}
_SETTLING_LEDGER_STATUSES = {
    "MATCHED_PENDING_SETTLEMENT",
    "AWAITING_ONCHAIN_SETTLEMENT",
    "PENDING_CONFIRMATION",
    "AWAITING_REDEMPTION",
    "RESTING_MAKER_EXIT",
    "MERGE_IN_FLIGHT",
}

# Historical closed trades already audited prior to 2026-10-23 02:00 UTC
HISTORICAL_BASELINE_TRADES = {
    "LIVE_6011767_1792677997_DOWN",
    "LIVE_6011823_1792678868_UP",
    "LIVE_6011834_1792678920_UP",
    "LIVE_6012053_1792679970_UP",
    "LIVE_6012062_1792679970_UP",
    "LIVE_5969579_1792680240_UP",
    "LIVE_6012995_1792682563_UP",
    "LIVE_6013539_1792683334_UP",
    "LIVE_6014317_1792684214_UP",
    "LIVE_5972389_1792686568_DOWN",
    "LIVE_6016117_1792686984_DOWN",
    "LIVE_6017333_1792688700_DOWN",
    "LIVE_5978915_1792691143_UP",
    "LIVE_6019058_1792692519_DOWN",
    "LIVE_6022563_1792694165_UP",
    "LIVE_6024982_1792697736_DOWN",
    "LIVE_6026368_1792702377_DOWN",
    "LIVE_6027101_1792704984_DOWN",
    "LIVE_6032439_1792715250_DOWN",
    "LIVE_6032790_1792716941_UP",
}


def load_audit_state(data_dir: Optional[Path] = None) -> Dict[str, Any]:
    state_file, _, _ = _resolve_audit_paths(data_dir)
    if state_file.exists():
        try:
            st = json.loads(state_file.read_text(encoding="utf-8"))
            audited = st.setdefault("audited_trades", {})
            for tid in HISTORICAL_BASELINE_TRADES:
                if tid not in audited:
                    audited[tid] = {"trade_id": tid, "verdict": "HISTORICAL_BASELINE"}
            return st
        except Exception:
            try:
                backup_path = state_file.with_name(f"{state_file.name}.corrupt.{int(time.time())}")
                os.replace(state_file, backup_path)
            except Exception:
                pass
    return {
        "updated_at": None,
        "audited_trades": {tid: {"trade_id": tid, "verdict": "HISTORICAL_BASELINE"} for tid in HISTORICAL_BASELINE_TRADES},
        "stats": {
            "profits_skipped": 0,
            "expected_losses_ok": 0,
            "bugs_fixed_and_redeployed": 0,
            "total_redeployments": 0,
        },
        "recent_verdicts": [],
    }


def save_audit_state(st: Dict[str, Any], data_dir: Optional[Path] = None) -> None:
    state_file, _, _ = _resolve_audit_paths(data_dir)
    state_file.parent.mkdir(parents=True, exist_ok=True)
    st["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    tmp = state_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=2), encoding="utf-8")
    os.replace(tmp, state_file)


def append_audit_ledger(rec: Dict[str, Any], data_dir: Optional[Path] = None) -> None:
    _, ledger_file, _ = _resolve_audit_paths(data_dir)
    ledger_file.parent.mkdir(parents=True, exist_ok=True)
    with open(ledger_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")


def append_wfo_hypothesis_queue(rec: Dict[str, Any], data_dir: Optional[Path] = None) -> None:
    _, _, wfo_file = _resolve_audit_paths(data_dir)
    wfo_file.parent.mkdir(parents=True, exist_ok=True)
    with open(wfo_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")


def _parse_ts(val: Any) -> float:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    if isinstance(val, str):
        raw = val.strip()
        if not raw:
            return 0.0
        try:
            return float(raw)
        except ValueError:
            try:
                iso = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
                dt = datetime.fromisoformat(iso)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.timestamp()
            except ValueError:
                return 0.0
    return 0.0


def _read_optional_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _is_disputed_uma(rec: Any) -> bool:
    return (
        isinstance(rec, dict)
        and str(rec.get("umaResolutionStatus") or rec.get("uma_resolution_status") or "").strip().lower() == "disputed"
    )


def classify_losing_trade_forensics(
    rec: Dict[str, Any],
    strategy_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    def _safe_float(val: Any, default: float = 0.0) -> float:
        try:
            f = float(val)
            return f if f == f else default
        except (TypeError, ValueError):
            return default

    tid = str(rec.get("trade_id") or "")
    slv = str(rec.get("sleeve") or rec.get("sleeve_source") or "")
    slv_u = slv.strip().upper()
    st = str(rec.get("status") or "").upper()
    eos = str(rec.get("exit_order_status") or "").upper()
    cr = str(rec.get("close_reason") or "").upper()
    em = str(rec.get("entry_mode") or "").upper()
    rec_ts = max(_parse_ts(rec.get(k)) for k in ("exit_ts", "closed_at_ts", "settled_at_utc", "entry_ts", "timestamp"))
    if (
        st in _RISK_ANOMALY_STATUSES
        or eos in _RISK_ANOMALY_STATUSES
        or "ERROR" in cr
        or "OVERROUND_PARTIAL_LEG_UNWOUND" in cr
    ):
        return {"suggested_classification": "PLUMBING_0_PARAM", "rationale": "Deterministic state/reconciliation anomaly."}
    if "PRE_KICKOFF" in cr or (tid.startswith("SPORTS_CORRIDOR_LIVE_") and slv_u == "SOC2_EXACT_SCORE_2D_LATTICE"):
        return {
            "suggested_classification": "EXPECTED_VARIANCE_NO_CHANGE",
            "rationale": "Authorized pre-kickoff Maker scratch / T-5m protection on legacy pre-v5.4.2 SOC2 corridor leg (SOC2 live routing already disabled in v5.4.2+); record EXPECTED_LOSS and do NOT edit code or restart.",
        }
    if slv_u in MANAGED_R1_AND_FAML_SLEEVES or "LP_2A_MANAGED_SCRATCH" in cr:
        cfg_eff = strategy_cfg if isinstance(strategy_cfg, dict) else (_read_optional_json(REPO_DIR / "config" / "polymarket_strategy_and_risk.json") or {})
        rb_cfg = cfg_eff.get("riskless_boxes") or {}
        raw_pnl_f = rec.get("net_pnl_usd") if rec.get("net_pnl_usd") is not None else rec.get("realized_pnl_usd")
        loss_usd = max(0.0, -_safe_float(raw_pnl_f, 0.0))
        paused_set = {str(x).strip().upper() for x in (rb_cfg.get("paused_riskless_sleeves") or []) if str(x).strip()}
        fee_rate_f = max(
            _safe_float(rec.get("fee_rate"), 0.0),
            _safe_float(rec.get("leg_a_fee_rate"), 0.0),
            _safe_float(rec.get("entry_fee_rate"), 0.0),
            _safe_float(rec.get("exit_fee_rate"), 0.0),
        )
        fees_paid_usd = (
            _safe_float(rec.get("fee_usd"), 0.0)
            + _safe_float(rec.get("realized_exit_fee"), 0.0)
            + _safe_float(rec.get("entry_fee_cash_usd"), 0.0)
        )
        if slv_u == "LP_2A_COVER_FLOOR_COMPLETE_SET" or "LP_2A" in cr:
            max_scratch_usd = _safe_float(
                rec.get("effective_max_scratch_usd") or rb_cfg.get("v8_lp_2a_max_scratch_loss_usd"),
                1.00,
            )
            if loss_usd > max_scratch_usd + 1e-6:
                return {
                    "suggested_classification": "PLUMBING_0_PARAM",
                    "rationale": f"LP_2A loss ${loss_usd:.2f} breached v8_lp_2a_max_scratch_loss_usd=${max_scratch_usd:.2f}; inspect stop/recovery plumbing.",
                }
            if fee_rate_f > 1e-9 or fees_paid_usd > 0.01:
                return {
                    "suggested_classification": "PLUMBING_0_PARAM",
                    "rationale": f"LP_2A traded excluded fee-bearing market (fee_rate={fee_rate_f:.4f}, fees=${fees_paid_usd:.4f}).",
                }
            fee_source = str(rec.get("fee_source") or "").strip().lower()
            _is_zero_fee_source = (
                "non_zero" not in fee_source
                and "nonzero" not in fee_source
                and "non-zero" not in fee_source
                and (
                    "zero_fee" in fee_source
                    or "zero-fee" in fee_source
                    or bool(re.search(r"(?<![a-z])zero(?![a-z])", fee_source))
                )
            )
            if (
                fee_source
                and "maker" not in fee_source
                and not _is_zero_fee_source
                and "exempt" not in fee_source
            ):
                return {
                    "suggested_classification": "PLUMBING_0_PARAM",
                    "rationale": f"LP_2A traded non-maker/fee-bearing market (fee_source={fee_source}, fee_rate={fee_rate_f:.4f}, fees=${fees_paid_usd:.4f}).",
                }
        if (
            slv_u in paused_set
            or (
                slv_u in (_CANON_GUARDED_R1_CANARY_SLEEVES | {"B4_TOUCHED_BARRIER_WICK_LOCK"})
                and bool(rb_cfg)
                and not bool(rb_cfg.get("enable_guarded_r1_canaries_live", True))
            )
            or (
                slv_u == "LP_2A_COVER_FLOOR_COMPLETE_SET"
                and bool(rb_cfg)
                and not bool(rb_cfg.get("enable_v8_lp_2a_cover_floor_complete_set", False))
            )
            or (
                slv_u in {"S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"}
                and bool(rb_cfg)
                and not bool(rb_cfg.get("enable_s2_twap_lock_live", False))
            )
            or (
                slv_u == "DOMAIN_B_REBATE_MAKER"
                and bool(rb_cfg)
                and not bool(rb_cfg.get("enable_domain_b_rebate_maker_live", False))
            )
            or (
                slv_u in {"MODE_4B_MAKER_FOK_CANARY", "MODE_4B_MAKER_FOK", "MODE_4B_COMPLETE_SET_MAKER_FOK"}
                and bool(rb_cfg)
                and not bool(rb_cfg.get("enable_mode_4b_maker_fok_canary", False))
            )
        ):
            return {
                "suggested_classification": "PLUMBING_0_PARAM",
                "rationale": f"Loss occurred in disabled/paused sleeve {slv_u}; inspect quarantine gate.",
            }
        max_r1_clip = _safe_float(rb_cfg.get("r1_max_daily_loss_usd"), 7.50)
        if slv_u in _CANON_GRADUATED_TOURNAMENT_SLEEVES:
            _gt_daily = _safe_float(rb_cfg.get("graduated_tournament_daily_net_loss_usd"), 7.50)
            _gt_not = _safe_float(rec.get("notional_usd"), 0.0)
            max_r1_clip = max(max_r1_clip, _gt_daily * 1.6, 12.0, min(50.0, _gt_not * 1.05))
        if loss_usd > max_r1_clip + 1e-6:
            return {
                "suggested_classification": "PLUMBING_0_PARAM",
                "rationale": f"Managed R1 loss ${loss_usd:.2f} exceeded bounded daily/clip guardrail ${max_r1_clip:.2f}.",
            }
        return {
            "suggested_classification": "EXPECTED_VARIANCE_NO_CHANGE",
            "rationale": "Owner-authorized bounded-risk R1/Fam-L variance within configured scratch/clip caps; record EXPECTED_LOSS and preserve R0 operation.",
        }
    if slv_u in {"WS_FLASH_SPLIT_OVERROUND", "V8_FLASH_SPLIT_OVERROUND"}:
        cfg_eff = strategy_cfg if isinstance(strategy_cfg, dict) else (_read_optional_json(REPO_DIR / "config" / "polymarket_strategy_and_risk.json") or {})
        rb_cfg = cfg_eff.get("riskless_boxes") or {}
        paused_set = {str(x).strip().upper() for x in (rb_cfg.get("paused_riskless_sleeves") or []) if str(x).strip()}
        if slv_u in paused_set or (bool(rb_cfg) and not bool(rb_cfg.get("enable_v8_ws_flash_split_overround", False))):
            return {
                "suggested_classification": "PLUMBING_0_PARAM",
                "rationale": f"Loss occurred in disabled/paused sleeve {slv_u}; inspect quarantine gate.",
            }
    if rec_ts >= RISKLESS_PAA_LOCK_TS and slv_u in (ALWAYS_QUARANTINED_LIVE_SLEEVES | LEGACY_DIRECTIONAL_SLEEVES):
        return {
            "suggested_classification": "PLUMBING_0_PARAM",
            "rationale": f"Loss occurred in retired/quarantined sleeve {slv_u} after RISKLESS_PAA lock; inspect quarantine gate.",
        }
    if (slv_u not in LEGACY_DIRECTIONAL_SLEEVES) and (
        rec_ts >= RISKLESS_PAA_LOCK_TS
        or bool(rec.get("pure_riskless") or rec.get("is_dominance_box") or rec.get("hold_to_maturity_lock"))
        or (bool(slv_u) and rec_ts > 0.0)
    ):
        return {
            "suggested_classification": "PLUMBING_0_PARAM",
            "rationale": "Realized loss in RISKLESS_PAA mode violates worst-case payoff >= $0.00; inspect deterministic fill/fee/merge/legging bug.",
        }
    if "LEGGED_OUT" in cr or any(k in em for k in ("RESCUE", "FALLBACK", "DOWNSNAP")):
        return {"suggested_classification": "SEQUENCE_TELEMETRY_REQUIRED", "rationale": "Sequence/timing event; check simulator."}
    return {"suggested_classification": "EXPECTED_VARIANCE_NO_CHANGE", "rationale": "Variance; threshold edits need PARAM_WFO_REQUIRED."}


def fetch_kraken_live_state() -> Dict[str, Any]:
    local_root = Path("/home/skybullet1987/quant_pipeline")
    local_state = local_root / "data" / "polymarket" / "live_harvester_state.json"
    if os.name != "nt" and local_state.exists():
        res = subprocess.run(
            ["systemctl", "--user", "is-active", "polymarket-live-harvester.service"],
            capture_output=True,
            text=True,
            timeout=5.0,
        )
        svc_line = (res.stdout or "").strip().splitlines()
        svc_status = svc_line[0].strip() if svc_line else "unknown"
        sg_p = local_root / "data" / "polymarket" / "paa" / "ACCOUNTING_SAFEGUARD_ACTIVE.json"
        return {
            "service_status": svc_status,
            "state": json.loads(local_state.read_text(encoding="utf-8")),
            "ledger": _read_optional_json(local_root / "data" / "polymarket" / "paa" / "authoritative_financial_ledger.json"),
            "safeguard_active": sg_p.exists(),
            "safeguard": _read_optional_json(sg_p),
            "strategy_cfg": _read_optional_json(local_root / "config" / "polymarket_strategy_and_risk.json"),
        }
    remote_py = (
        "import json, pathlib, subprocess; "
        "r = pathlib.Path('/home/skybullet1987/quant_pipeline'); "
        "svc = subprocess.run(['systemctl', '--user', 'is-active', 'polymarket-live-harvester.service'], capture_output=True, text=True).stdout.strip().splitlines(); "
        "rd = lambda p: json.loads(p.read_text(encoding='utf-8')) if p.exists() else None; "
        "sg_p = r / 'data/polymarket/paa/ACCOUNTING_SAFEGUARD_ACTIVE.json'; "
        "print(json.dumps({"
        "'service_status': (svc[0].strip() if svc else 'unknown'), "
        "'state': json.loads((r / 'data/polymarket/live_harvester_state.json').read_text(encoding='utf-8')), "
        "'ledger': rd(r / 'data/polymarket/paa/authoritative_financial_ledger.json'), "
        "'safeguard_active': sg_p.exists(), "
        "'safeguard': rd(sg_p), "
        "'strategy_cfg': rd(r / 'config/polymarket_strategy_and_risk.json'), "
        "'remote_audit_state': rd(r / 'data/polymarket/forensic_audit_state.json')"
        "}))"
    )
    cmd = [
        "ssh", "-n", "-o", "ConnectTimeout=5", "kraken-finland",
        f'/home/skybullet1987/quant_pipeline/venv/bin/python -c "{remote_py}"',
    ]
    res: Optional[subprocess.CompletedProcess[str]] = None
    for _att in range(2):
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=15.0)
            if res.returncode == 0 or res.stdout.strip():
                break
            if _att == 0:
                time.sleep(1.0)
                continue
            raise RuntimeError(res.stderr.strip() or "SSH to kraken-finland failed")
        except subprocess.TimeoutExpired:
            if _att == 0:
                time.sleep(1.0)
                continue
            raise
    assert res is not None
    payload = json.loads(res.stdout.strip())
    return {
        "service_status": str(payload.get("service_status") or "unknown"),
        "state": payload.get("state") or {},
        "ledger": payload.get("ledger"),
        "safeguard_active": bool(payload.get("safeguard_active", False)),
        "safeguard": payload.get("safeguard"),
        "strategy_cfg": payload.get("strategy_cfg"),
        "remote_audit_state": payload.get("remote_audit_state"),
    }


def inspect_live_riskless_invariants(
    state: Dict[str, Any],
    *,
    strategy_cfg: Optional[Dict[str, Any]] = None,
    ledger_data: Optional[Dict[str, Any]] = None,
    safeguard_active: bool = False,
    safeguard_payload: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Checks live RISKLESS_PAA invariants prior to trade settlement (respects D-001 UMA disputes)."""
    anomalies: List[Dict[str, Any]] = []
    if not isinstance(state, dict):
        return anomalies
    risk_st = state.get("risk_state") or {}
    if bool(state.get("risk_halt", False) or risk_st.get("halted", False)):
        anomalies.append({
            "code": "RISK_HALT_ACTIVE",
            "severity": "CRITICAL",
            "detail": f"Live harvester risk_halt active: {risk_st.get('halt_reason') or 'unspecified'}",
            "suggested_classification": "PLUMBING_0_PARAM",
        })
    if bool(safeguard_active) or bool((ledger_data or {}).get("safeguard_engaged")):
        sg_reason = (safeguard_payload or {}).get("reason") or (ledger_data or {}).get("safeguard_reason") or "ACCOUNTING_SAFEGUARD_ACTIVE"
        anomalies.append({
            "code": "ACCOUNTING_SAFEGUARD_ACTIVE",
            "severity": "CRITICAL",
            "detail": f"PAA Accountant safeguard engaged: {sg_reason}",
            "suggested_classification": "PLUMBING_0_PARAM",
        })

    act_pos = state.get("active_positions") if isinstance(state.get("active_positions"), dict) else {}
    pend_intents = state.get("pending_entry_intents") if isinstance(state.get("pending_entry_intents"), dict) else {}
    closed_map = {
        str(c.get("trade_id") or ""): c
        for c in (state.get("closed_positions") or [])
        if isinstance(c, dict) and str(c.get("trade_id") or "")
    }

    if isinstance(ledger_data, dict):
        if ledger_data.get("discrepancy_vs_harvester_cash_usd") is not None:
            disc = abs(float(ledger_data["discrepancy_vs_harvester_cash_usd"] or 0.0))
            if disc > 1.50:
                anomalies.append({
                    "code": "WALLET_CASH_DISCREPANCY",
                    "severity": "CRITICAL",
                    "detail": f"Wallet vs harvester cash drift ${disc:.2f} > $1.50",
                    "suggested_classification": "PLUMBING_0_PARAM",
                })
        elif ledger_data.get("free_cash_pusd") is not None and state.get("live_bankroll") is not None:
            onchain_cands = [float(ledger_data["free_cash_pusd"] or 0.0)]
            if ledger_data.get("free_cash_pusd_only") is not None:
                onchain_cands.append(float(ledger_data["free_cash_pusd_only"] or 0.0))
            if isinstance(ledger_data.get("open_positions"), list):
                ledger_ts = _parse_ts(ledger_data.get("reconciled_at_utc") or ledger_data.get("timestamp"))
                ledger_open_map = {
                    str(op.get("trade_id") or ""): op
                    for op in ledger_data["open_positions"]
                    if isinstance(op, dict) and str(op.get("trade_id") or "")
                }
                closed_inflow_since_ledger = 0.0
                for tid, _op in ledger_open_map.items():
                    if tid not in act_pos and tid in closed_map:
                        c_rec = closed_map[tid]
                        close_ts = max(_parse_ts(c_rec.get(k)) for k in ("exit_ts", "closed_at_ts", "settled_at_utc"))
                        if ledger_ts <= 0.0 or close_ts >= ledger_ts - 5.0:
                            payout_v = c_rec.get("payout_usd")
                            closed_inflow_since_ledger += float(
                                payout_v if payout_v is not None else (c_rec.get("realized_exit_cash") or 0.0)
                            )
                opened_outflow_since_ledger = 0.0
                for tid, p_rec in act_pos.items():
                    if isinstance(p_rec, dict) and tid not in ledger_open_map:
                        entry_ts = _parse_ts(p_rec.get("entry_ts") or p_rec.get("opened_at_ts") or p_rec.get("entry_time_utc"))
                        if ledger_ts <= 0.0 or entry_ts >= ledger_ts - 5.0:
                            opened_outflow_since_ledger += float(
                                p_rec.get("notional_usd") or p_rec.get("entry_cost_usd") or p_rec.get("box_total_cost_usd") or 0.0
                            )
                roundtrip_pnl_since_ledger = 0.0
                if ledger_ts > 0.0:
                    for tid, c_rec in closed_map.items():
                        if tid not in ledger_open_map:
                            entry_ts = _parse_ts(
                                c_rec.get("entry_ts") or c_rec.get("opened_at_ts") or c_rec.get("entry_time_utc")
                            )
                            if entry_ts >= ledger_ts - 2.0:
                                roundtrip_pnl_since_ledger += float(c_rec.get("net_pnl_usd") or 0.0)
                transition_delta = closed_inflow_since_ledger - opened_outflow_since_ledger + roundtrip_pnl_since_ledger
                if abs(transition_delta) > 1e-6:
                    onchain_cands.extend([oc + transition_delta for oc in list(onchain_cands)])
            harv_cash = float(state.get("live_bankroll") or 0.0)
            ps_st = state.get("pre_split_inventory_state") if isinstance(state.get("pre_split_inventory_state"), dict) else {}
            eff_cash = harv_cash + (float(ps_st.get("realized_cash_usd") or 0.0) if ps_st.get("active") else 0.0)
            pend_dicts = [v for v in pend_intents.values() if isinstance(v, dict)]
            inflight_usd = sum(float(v.get("inflight_usd") or v.get("notional_usd") or 0.0) for v in pend_dicts)
            matched_usd = sum(float(v.get("matched_notional_usd") or 0.0) for v in pend_dicts)
            cash_cands = [eff_cash]
            if inflight_usd > 0.0 or matched_usd > 0.0:
                cash_cands.extend([
                    max(0.0, eff_cash - matched_usd),
                    max(0.0, eff_cash - inflight_usd),
                    max(0.0, eff_cash - matched_usd - inflight_usd),
                ])
            raw_diff = min(abs(oc - cc) for oc in onchain_cands for cc in cash_cands)
            settling_open = any(
                isinstance(p, dict) and (
                    str(p.get("status") or "").upper() in _SETTLING_LEDGER_STATUSES
                    or str(p.get("exit_order_status") or "").upper() in _SETTLING_LEDGER_STATUSES
                    or bool(p.get("_pre_redeemed_onchain"))
                )
                for p in act_pos.values()
            )
            if raw_diff > 1.50 and not settling_open:
                anomalies.append({
                    "code": "WALLET_CASH_DISCREPANCY",
                    "severity": "CRITICAL",
                    "detail": f"On-chain pUSD vs harvester cash unaccounted drift ${raw_diff:.2f} > $1.50",
                    "suggested_classification": "PLUMBING_0_PARAM",
                })

        untracked_cnt = int(ledger_data.get("untracked_positions_count") or 0)
        if untracked_cnt > 0:
            anomalies.append({
                "code": "UNTRACKED_OR_SHORTFALL_ONCHAIN_POSITIONS",
                "severity": "CRITICAL",
                "detail": f"{untracked_cnt} untracked on-chain position(s) in authoritative ledger",
                "suggested_classification": "PLUMBING_0_PARAM",
            })
        tok_groups: Dict[str, Dict[str, Any]] = {}
        for idx_op, op in enumerate(ledger_data.get("open_positions") or []):
            if not isinstance(op, dict):
                continue
            tid_op = str(op.get("trade_id") or "")
            if tid_op and tid_op not in act_pos and tid_op in closed_map:
                continue
            pos_ref = act_pos.get(tid_op) if isinstance(act_pos.get(tid_op), dict) else {}
            if _is_disputed_uma(op) or _is_disputed_uma(pos_ref):
                continue
            tk = str(op.get("token_id") or "").strip() or f"__op__:{tid_op or idx_op}"
            st_op = str(op.get("status") or pos_ref.get("status") or "").upper()
            eos_op = str(op.get("exit_order_status") or pos_ref.get("exit_order_status") or "").upper()
            pre_red = bool(op.get("_pre_redeemed_onchain") or pos_ref.get("_pre_redeemed_onchain") or eos_op == "AWAITING_REDEMPTION")
            grp = tok_groups.setdefault(tk, {"tids": [], "led": 0.0, "pre": 0.0, "chain": op.get("shares_onchain"), "settling": False})
            grp["tids"].append(tid_op)
            sh_l = float(op.get("shares_ledger") or 0.0)
            grp["led"] += sh_l
            if pre_red:
                grp["pre"] += sh_l
            if st_op in _SETTLING_LEDGER_STATUSES or eos_op in _SETTLING_LEDGER_STATUSES:
                grp["settling"] = True
            if grp["chain"] is None and op.get("shares_onchain") is not None:
                grp["chain"] = op.get("shares_onchain")
        for tk, grp in tok_groups.items():
            if grp["chain"] is not None and not grp["settling"]:
                ch_f = float(grp["chain"] or 0.0)
                eff_led = max(0.0, grp["led"] - grp["pre"]) if ch_f <= 0.75 else grp["led"]
                sh_shortfall = min(grp["led"] - ch_f, eff_led - ch_f)
                if sh_shortfall > 0.75:
                    anomalies.append({
                        "code": "UNTRACKED_OR_SHORTFALL_ONCHAIN_POSITIONS",
                        "severity": "CRITICAL",
                        "detail": f"On-chain share shortfall on {tk} ({'+'.join(grp['tids'])}): ledger={grp['led']:.2f} vs onchain={ch_f:.2f}",
                        "suggested_classification": "PLUMBING_0_PARAM",
                    })

    rb = (strategy_cfg.get("riskless_boxes") or {}) if isinstance(strategy_cfg, dict) else {}
    disallowed_any = (
        set(ALWAYS_QUARANTINED_LIVE_SLEEVES)
        | set(LEGACY_DIRECTIONAL_SLEEVES)
        | {"SP1_NBA_SPREAD_POLISH_MIDDLE", "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE"}
        | {str(x).strip().upper() for x in (rb.get("paused_riskless_sleeves") or []) if str(x).strip()}
    )
    if not bool(rb.get("enable_guarded_r1_canaries_live", True)):
        disallowed_any.update(_CANON_GUARDED_R1_CANARY_SLEEVES | {"B4_TOUCHED_BARRIER_WICK_LOCK"})
    if not bool(rb.get("enable_s2_twap_lock_live", False)):
        disallowed_any.update({"S2_RTDS_EXACT_TWAP_INTEGRATOR", "S2_EXACT_TWAP_LOCK"})
    if not bool(rb.get("enable_v8_lp_2a_cover_floor_complete_set", False)):
        disallowed_any.add("LP_2A_COVER_FLOOR_COMPLETE_SET")
    if not bool(rb.get("enable_domain_b_rebate_maker_live", False)):
        disallowed_any.add("DOMAIN_B_REBATE_MAKER")
    if not bool(rb.get("enable_mode_4b_maker_fok_canary", False)):
        disallowed_any.update({"MODE_4B_MAKER_FOK_CANARY", "MODE_4B_MAKER_FOK", "MODE_4B_COMPLETE_SET_MAKER_FOK"})
    if not bool(rb.get("enable_v8_ws_flash_split_overround", False)):
        disallowed_any.update({"WS_FLASH_SPLIT_OVERROUND", "V8_FLASH_SPLIT_OVERROUND"})
    disallowed_maker = {"W_PRUNE1_DEAD_NO_BOND"} if not bool(rb.get("enable_wprune1_weather_maker_live", False)) else set()

    for pid, pos in act_pos.items():
        if not isinstance(pos, dict) or _is_disputed_uma(pos):
            continue
        pst = str(pos.get("status") or "").upper()
        peos = str(pos.get("exit_order_status") or "").upper()
        wc_pnl = pos.get("worst_case_pnl_usd")
        if (pst in _RISK_ANOMALY_STATUSES or peos in _RISK_ANOMALY_STATUSES or bool(pos.get("unhedged_residual")) or (wc_pnl is not None and float(wc_pnl) < -0.01)):
            anomalies.append({
                "code": "OPEN_POSITION_ANOMALY",
                "severity": "CRITICAL",
                "detail": f"Open position {pid} violates pure-riskless invariant (status={pst}, eos={peos}, worst_case_pnl={wc_pnl}, unhedged={pos.get('unhedged_residual')})",
                "suggested_classification": "PLUMBING_0_PARAM",
            })
        pslv = str(pos.get("sleeve") or pos.get("sleeve_source") or "").strip().upper()
        pmode = str(pos.get("entry_mode") or pos.get("box_type") or "").upper()
        if pslv and (pslv in disallowed_any or (pslv in disallowed_maker and "MAKER" in pmode)):
            anomalies.append({
                "code": "QUARANTINED_LIVE_SLEEVE_ACTIVE",
                "severity": "HIGH",
                "detail": f"Active position {pid} belongs to quarantined/disabled sleeve {pslv}",
                "suggested_classification": "PLUMBING_0_PARAM",
            })
        snote = str(pos.get("status_note") or "").strip().upper()
        if snote in {"LP_2A_CANCEL_PENDING_RECONCILE", "LP_2A_MERGE_RETRY_PENDING", "LP_2A_REDEMPTION_PENDING"}:
            stuck_ts = _parse_ts(pos.get("_lp2a_stuck_since_ts")) or _parse_ts(
                pos.get("entry_ts") or pos.get("opened_at_ts") or pos.get("entry_time_utc")
            )
            if stuck_ts > 0.0:
                stuck_age_s = time.time() - stuck_ts
                if stuck_age_s > 180.0:
                    anomalies.append({
                        "code": "OPEN_POSITION_ANOMALY",
                        "severity": "CRITICAL",
                        "detail": f"Open position {pid} stuck in {snote} for {stuck_age_s:.0f}s (>180s)",
                        "suggested_classification": "PLUMBING_0_PARAM",
                    })
        elif snote == "LP_2A_AWAITING_RELAYER_QUOTA_RESET":
            has_open_asks = bool(str(pos.get("ask_yes_order_id") or "").strip() or str(pos.get("ask_no_order_id") or "").strip())
            q_rst = _parse_ts(pos.get("relayer_quota_reset_ts"))
            if has_open_asks or q_rst <= 0.0 or (time.time() - q_rst) > 600.0:
                anomalies.append({
                    "code": "OPEN_POSITION_ANOMALY",
                    "severity": "CRITICAL",
                    "detail": f"Open position {pid} invalid or overdue in {snote} (asks={has_open_asks}, q_rst={q_rst:.0f})",
                    "suggested_classification": "PLUMBING_0_PARAM",
                })

    for iid, iv in pend_intents.items():
        if not isinstance(iv, dict):
            continue
        islv = str(iv.get("sleeve") or iv.get("sleeve_source") or "").strip().upper()
        is_mkr = bool(iv.get("live_maker_anchor_inflight", True)) or "MAKER" in str(iv.get("entry_mode") or iv.get("box_type") or "").upper()
        if islv and (islv in disallowed_any or (islv in disallowed_maker and is_mkr)):
            anomalies.append({
                "code": "QUARANTINED_LIVE_SLEEVE_ACTIVE",
                "severity": "HIGH",
                "detail": f"Pending intent {iid} belongs to quarantined/disabled sleeve {islv}",
                "suggested_classification": "PLUMBING_0_PARAM",
            })
    return anomalies


def scan_trades(remote_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    try:
        remote = remote_override if remote_override is not None else fetch_kraken_live_state()
        svc_status = remote["service_status"]
        st = remote["state"]
        risk_st = st.get("risk_state") or {}
        is_halted = bool(st.get("risk_halt", False) or risk_st.get("halted", False))
        healthy = (svc_status == "active") and (not is_halted) and (st.get("status") == "RUNNING")
        closed_positions = list(st.get("closed_positions", []))
        live_anomalies = inspect_live_riskless_invariants(
            st,
            strategy_cfg=remote.get("strategy_cfg"),
            ledger_data=remote.get("ledger"),
            safeguard_active=bool(remote.get("safeguard_active", False)),
            safeguard_payload=remote.get("safeguard"),
        )
    except Exception as e:
        audit_st = load_audit_state()
        return {
            "status": "ACTION_REQUIRED",
            "daemon_health": {"healthy": False, "error": str(e)},
            "newly_cleared_wins": 0,
            "uninspected_losses_count": 0,
            "uninspected_losses": [],
            "live_riskless_anomalies_count": 0,
            "live_riskless_anomalies": [],
            "audit_stats": audit_st.get("stats", {}),
        }

    with _audit_state_lock():
        audit_st = load_audit_state()
        audited = audit_st.setdefault("audited_trades", {})
        synced_from_remote = 0
        rem_audit = remote.get("remote_audit_state") if isinstance(remote, dict) else None
        if isinstance(rem_audit, dict) and isinstance(rem_audit.get("audited_trades"), dict):
            for r_tid, r_rec in rem_audit["audited_trades"].items():
                if not isinstance(r_rec, dict) or not r_tid:
                    continue
                cur_rec = audited.get(r_tid)
                if cur_rec is None or (
                    isinstance(cur_rec, dict)
                    and cur_rec.get("verdict") in (None, "HISTORICAL_BASELINE")
                    and r_rec.get("verdict") not in (None, "HISTORICAL_BASELINE")
                ):
                    audited[r_tid] = dict(r_rec)
                    synced_from_remote += 1
        uninspected_losses: List[Dict[str, Any]] = []
        newly_skipped_wins = 0

        active_positions_map = st.get("active_positions") or {}
        active_box_ids = {
            str(p.get("box_id") or "").strip()
            for p in (active_positions_map.values() if isinstance(active_positions_map, dict) else [])
            if isinstance(p, dict) and str(p.get("box_id") or "").strip()
        }
        closed_by_box: Dict[str, List[Dict[str, Any]]] = {}
        for _r in closed_positions:
            if isinstance(_r, dict):
                _bk = str(_r.get("box_id") or "").strip()
                if _bk:
                    closed_by_box.setdefault(_bk, []).append(_r)

        for rec in closed_positions:
            tid = str(rec.get("trade_id") or "")
            if not tid or tid in audited:
                continue
            # Skip positions still awaiting on-chain redemption resolution if PnL is not yet finalized
            if (
                rec.get("exit_order_status") == "AWAITING_REDEMPTION"
                or rec.get("status") == "AWAITING_ONCHAIN_SETTLEMENT"
            ) and rec.get("net_pnl_usd") is None:
                continue

            bk = str(rec.get("box_id") or "").strip()
            is_pure_sll = bool(rec.get("is_single_leg_lock") and not rec.get("is_dominance_box"))
            is_box_group = bool(bk) and not is_pure_sll and (bool(rec.get("is_dominance_box")) or len(closed_by_box.get(bk, ())) > 1)
            if is_box_group and bk in active_box_ids:
                # Partner leg of the same box is still active / settling; wait for full box resolution
                continue

            raw_pnl = rec.get("net_pnl_usd")
            if is_box_group and len(closed_by_box.get(bk, ())) >= 2:
                box_legs = closed_by_box[bk]
                if any(
                    (
                        x.get("exit_order_status") == "AWAITING_REDEMPTION"
                        or x.get("status") == "AWAITING_ONCHAIN_SETTLEMENT"
                    )
                    and x.get("net_pnl_usd") is None
                    for x in box_legs
                ):
                    continue
                box_net_pnl = sum(
                    float(x.get("net_pnl_usd") if x.get("net_pnl_usd") is not None else (x.get("realized_pnl_usd") or 0.0))
                    for x in box_legs
                )
                won = box_net_pnl >= -1e-6
            elif raw_pnl is not None:
                won = float(raw_pnl) >= 0.0
            else:
                won = bool(rec.get("won") is True)
            if won:
                win_note = (
                    f"Winning multi-leg box leg (box_id={bk}) — auto-cleared."
                    if is_box_group and float(raw_pnl or 0.0) < 0.0
                    else "Winning real-money trade — auto-cleared."
                )
                entry = {
                    "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "trade_id": tid,
                    "sleeve": rec.get("sleeve"),
                    "asset": rec.get("asset"),
                    "net_pnl_usd": rec.get("net_pnl_usd"),
                    "verdict": "PROFIT_OK",
                    "classification": "WIN_AUTO_CLEARED",
                    "notes": win_note,
                }
                audited[tid] = entry
                audit_st["stats"]["profits_skipped"] = audit_st["stats"].get("profits_skipped", 0) + 1
                newly_skipped_wins += 1
                append_audit_ledger(entry)
            else:
                rec_enriched = dict(rec)
                rec_enriched["forensic_classification_hint"] = classify_losing_trade_forensics(
                    rec,
                    strategy_cfg=remote.get("strategy_cfg"),
                )
                uninspected_losses.append(rec_enriched)

        if newly_skipped_wins > 0 or synced_from_remote > 0 or not AUDIT_STATE_FILE.exists():
            save_audit_state(audit_st)
        stats_snapshot = dict(audit_st.get("stats", {}))
        if synced_from_remote > 0:
            stats_snapshot["synced_from_remote"] = synced_from_remote

    health = {
        "mode": "LIVE_REAL_MONEY_KRAKEN_FINLAND",
        "healthy": healthy,
        "service_status": svc_status,
        "status": st.get("status"),
        "risk_halt": is_halted,
        "halt_reason": (st.get("risk_state") or {}).get("halt_reason", ""),
        "live_bankroll_usd": round(float(st.get("live_bankroll") or 0.0), 2),
        "total_account_equity_usd": round(float(st.get("total_account_equity") or 0.0), 2),
        "open_positions_count": st.get("active_positions_count", 0),
        "open_position_ids": st.get("active_position_ids", []),
        "closed_positions_count": st.get("closed_positions_count", 0),
        "trades_this_hour": st.get("trades_this_hour", 0),
    }

    status_code = "ACTION_REQUIRED" if (uninspected_losses or live_anomalies or not healthy) else "ALL_GOOD"
    return {
        "status": status_code,
        "daemon_health": health,
        "newly_cleared_wins": newly_skipped_wins,
        "uninspected_losses_count": len(uninspected_losses),
        "uninspected_losses": uninspected_losses,
        "live_riskless_anomalies_count": len(live_anomalies),
        "live_riskless_anomalies": live_anomalies,
        "audit_stats": stats_snapshot,
    }


def check_losses(remote_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return scan_trades(remote_override=remote_override)


def mark_audited(
    trade_id: str,
    verdict: str,
    notes: str,
    classification: Optional[str] = None,
    wfo_grid: str = "",
    data_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    default_cls = {
        "EXPECTED_LOSS": "EXPECTED_VARIANCE_NO_CHANGE",
        "BUG_FIXED": "PLUMBING_0_PARAM",
        "PARAM_WFO_REQUIRED": "PARAM_WFO_REQUIRED",
        "PROFIT_OK": "WIN_AUTO_CLEARED",
    }
    resolved_cls = classification or default_cls.get(verdict, "EXPECTED_VARIANCE_NO_CHANGE")
    if resolved_cls not in AUDIT_CLASSIFICATIONS:
        raise ValueError(f"Unsupported classification: {resolved_cls}")

    notes_low = (notes or "").lower()
    if verdict == "BUG_FIXED":
        if resolved_cls != "PLUMBING_0_PARAM":
            raise ValueError(
                f"GOVERNANCE_VIOLATION: verdict=BUG_FIXED requires classification=PLUMBING_0_PARAM (got {resolved_cls})."
            )
        if any(tok in notes_low for tok in _TYPE2_PARAM_TOKENS) and any(
            vb in notes_low for vb in _TUNE_VERBS
        ):
            raise ValueError(
                "GOVERNANCE_VIOLATION: Numerical strategy/risk parameter tuning cannot be recorded as BUG_FIXED; "
                "use --verdict PARAM_WFO_REQUIRED."
            )

    with _audit_state_lock(data_dir=data_dir):
        audit_st = load_audit_state(data_dir=data_dir)
        audited = audit_st.setdefault("audited_trades", {})
        existing = audited.get(trade_id)
        if isinstance(existing, dict) and existing.get("verdict") not in (None, "HISTORICAL_BASELINE"):
            print(json.dumps({"ok": True, "already_audited": True, "recorded": existing}, indent=2))
            return existing

        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        entry: Dict[str, Any] = {
            "timestamp": now_str,
            "trade_id": trade_id,
            "verdict": verdict,
            "classification": resolved_cls,
            "notes": notes,
        }
        if wfo_grid:
            entry["wfo_grid"] = wfo_grid
        audited[trade_id] = entry

        if verdict == "EXPECTED_LOSS":
            audit_st["stats"]["expected_losses_ok"] = audit_st["stats"].get("expected_losses_ok", 0) + 1
        elif verdict == "BUG_FIXED":
            audit_st["stats"]["bugs_fixed_and_redeployed"] = audit_st["stats"].get("bugs_fixed_and_redeployed", 0) + 1
        elif verdict == "PARAM_WFO_REQUIRED":
            audit_st["stats"]["param_wfo_queued"] = audit_st["stats"].get("param_wfo_queued", 0) + 1

        if verdict == "PARAM_WFO_REQUIRED" or resolved_cls in ("PARAM_WFO_REQUIRED", "SEQUENCE_TELEMETRY_REQUIRED"):
            append_wfo_hypothesis_queue({
                "queued_at": now_str,
                "trade_id": trade_id,
                "verdict": verdict,
                "classification": resolved_cls,
                "wfo_grid": wfo_grid,
                "notes": notes,
                "status": "QUEUED_FOR_PURGED_WFO",
            }, data_dir=data_dir)

        recent = audit_st.setdefault("recent_verdicts", [])
        recent.append(entry)
        audit_st["recent_verdicts"] = recent[-30:]
        save_audit_state(audit_st, data_dir=data_dir)
        append_audit_ledger(entry, data_dir=data_dir)
    print(json.dumps({"ok": True, "recorded": entry}, indent=2))
    return entry


def _is_restart_safe_frozen_uma_lock(pos: Dict[str, Any], now_ts: Optional[float] = None) -> bool:
    """
    Matches `scripts/paa_flat_harvester_redeploy_once.py:_is_restart_safe_frozen_uma_lock` and
    `riskless_protocol_v2_expansion.py:is_post_expiry_uma_frozen_lock`: returns True ONLY for
    passive post-expiry (`>= expiry + 60s`) UMA-disputed or `>= 4h` oracle-lagged positions
    carrying zero active CLOB exit/unwind orders (`KMIA` Nov 7 safe-restart invariant `POL-07`).
    """
    if not isinstance(pos, dict):
        return False
    now_f = float(time.time() if now_ts is None else now_ts)
    eos_u = str(pos.get("exit_order_status") or "").strip().upper()
    st_u = str(pos.get("status") or "").strip().upper()
    if eos_u in (
        "UNWIND_RETRY_REQUIRED",
        "UNWIND_EXECUTION_OUTCOME_UNKNOWN",
        "PARTIAL_UNWIND_REMAINING",
        "EXIT_CANCEL_PENDING",
        "ENTRY_OUTCOME_UNKNOWN",
        "UNRESOLVED_BALANCE_DISCREPANCY",
    ) or st_u in _RISK_ANOMALY_STATUSES:
        return False
    uma_st = str(pos.get("umaResolutionStatus") or pos.get("uma_resolution_status") or "").strip().lower()
    if pos.get("is_legged_out_residual") and not pos.get("hold_to_maturity_lock") and uma_st != "disputed":
        return False
    if pos.get("is_liquidating") or pos.get("exit_order_id") or pos.get("unwind_order_id"):
        return False
    bt_frz = str(pos.get("box_type") or "").strip().upper()
    if not (
        pos.get("is_single_leg_lock")
        or pos.get("is_dominance_box")
        or pos.get("hold_to_maturity_lock")
        or bt_frz in {"SINGLE_LEG_LOCK", "SINGLE_LEG_MAKER_LOCK", "MULTI_LEG_RESIDUAL", "MULTI_LEG_BUNDLE", "DOMINANCE"}
    ):
        return False
    exp_ts = float(pos.get("candle_expiry_ts") or 0.0)
    if exp_ts <= 0.0 or now_f < exp_ts + 60.0:
        return False
    anchor_ts = max(exp_ts, float(pos.get("entry_ts") or 0.0))
    if uma_st == "disputed" or now_f >= anchor_ts + 14400.0:
        return True
    try:
        from scripts.paa_flat_harvester_redeploy_once import _is_restart_safe_frozen_uma_lock as _flat_uma_lock
        return bool(_flat_uma_lock(pos, now_f))
    except Exception:
        return False


def is_harvester_state_restart_safe(st: Dict[str, Any], now_ts: Optional[float] = None) -> tuple[bool, List[str]]:
    """
    Evaluates whether `live_harvester_state.json` is safe for a graceful `systemctl --user restart`:
      - Allows restart when `active_positions` is empty OR consists solely of post-expiry frozen UMA locks
        (such as the 4 disputed `KMIA` positions with `exit_order_id=None`, `unwind_order_id=None`).
      - Fails closed on any pre-expiry trade, active exit/unwind order, `pre_split_inventory_state.active`,
        `_prepost_sll_reserved_usd > 0`, non-maker `pending_entry_intents`, or missing position detail.
    """
    if not isinstance(st, dict):
        return False, ["INVALID_STATE_PAYLOAD"]
    now_f = float(time.time() if now_ts is None else now_ts)
    blocking: List[str] = []
    if bool((st.get("pre_split_inventory_state") or {}).get("active", False)):
        blocking.append("PRE_SPLIT_INVENTORY_ACTIVE")
    if float(st.get("_prepost_sll_reserved_usd") or 0.0) > 0.0:
        blocking.append("PREPOST_SLL_RESERVED_USD_ACTIVE")
    pend = st.get("pending_entry_intents") or {}
    if isinstance(pend, dict):
        for pk, pv in pend.items():
            if isinstance(pv, dict) and not pv.get("live_maker_anchor_inflight"):
                blocking.append(f"PENDING_ENTRY_INTENT:{pk}")

    act = st.get("active_positions")
    raw_cnt = int(
        st.get("active_positions_count")
        if st.get("active_positions_count") is not None
        else (len(act) if isinstance(act, dict) else 0)
    )
    if raw_cnt > 0 and (not isinstance(act, dict) or len(act) < raw_cnt):
        fallback_ids = [str(x) for x in (st.get("active_position_ids") or [])] or [f"UNSPECIFIED_OPEN_POSITIONS({raw_cnt})"]
        blocking.extend(fallback_ids)
    elif isinstance(act, dict):
        for pid, pos in act.items():
            if not _is_restart_safe_frozen_uma_lock(pos, now_f):
                blocking.append(str(pid))

    return (len(blocking) == 0), blocking


def redeploy_daemon(force: bool = False) -> None:
    if not force:
        pre = fetch_kraken_live_state()["state"]
        safe_ok, blocking_reasons = is_harvester_state_restart_safe(pre)
        if not safe_ok:
            open_cnt = int(pre.get("active_positions_count") or len(pre.get("active_positions") or {}))
            ps_active = bool((pre.get("pre_split_inventory_state") or {}).get("active", False))
            raise RuntimeError(
                f"Refusing to restart live harvester with {open_cnt} open position(s) / pre_split_active={ps_active} "
                f"(blocking={blocking_reasons}): {pre.get('active_position_ids', [])}. Wait until flat."
            )

    cmd = [
        "ssh", "-n", "kraken-finland",
        (
            "/home/skybullet1987/quant_pipeline/venv/bin/python -m py_compile "
            "/home/skybullet1987/quant_pipeline/src/polymarket_research/holistic_strategy_governance.py "
            "/home/skybullet1987/quant_pipeline/src/polymarket_research/riskless_machine_gun_engine.py "
            "/home/skybullet1987/quant_pipeline/src/polymarket_research/riskless_protocol_v2_expansion.py "
            "/home/skybullet1987/quant_pipeline/src/polymarket_research/polymarket_terminal_recorder.py "
            "/home/skybullet1987/quant_pipeline/src/polymarket_research/polymarket_live_executor.py "
            "/home/skybullet1987/quant_pipeline/src/polymarket_research/polymarket_live_harvester.py && "
            "systemctl --user daemon-reload && "
            "systemctl --user reset-failed polymarket-live-harvester.service || true && "
            "systemctl --user restart polymarket-live-harvester.service && "
            "for i in 1 2 3 4 5 6 7 8 9 10; do "
            "sleep 2; "
            "if grep -q '\"status\": \"RUNNING\"' /home/skybullet1987/quant_pipeline/data/polymarket/live_harvester_state.json 2>/dev/null; then break; fi; "
            "done && "
            "systemctl --user is-active polymarket-live-harvester.service"
        ),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=45.0)
    if res.returncode != 0:
        raise RuntimeError(f"Redeploy on kraken-finland failed: {res.stderr or res.stdout}")

    with _audit_state_lock():
        audit_st = load_audit_state()
        audit_st["stats"]["total_redeployments"] = audit_st["stats"].get("total_redeployments", 0) + 1
        save_audit_state(audit_st)
    scan_res = scan_trades()
    print(json.dumps({"redeployed": True, "daemon_health": scan_res["daemon_health"]}, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous Post-Trade Forensic Auditor (Real-Money Live Harvester)")
    parser.add_argument("--check", action="store_true", help="Scan for uninspected real-money losing trades and live harvester health")
    parser.add_argument("--sync-remote", action="store_true", help="Sync audited verdicts from kraken-finland into local forensic_audit_state.json and run check")
    parser.add_argument("--mark-audited", type=str, help="Trade ID to mark as audited")
    parser.add_argument("--verdict", type=str, choices=["EXPECTED_LOSS", "BUG_FIXED", "PARAM_WFO_REQUIRED", "PROFIT_OK"], default="EXPECTED_LOSS")
    parser.add_argument("--classification", type=str, choices=list(AUDIT_CLASSIFICATIONS), default=None, help="Structured Type 0 / Type 1 / Type 2 forensic classification")
    parser.add_argument("--wfo-grid", type=str, default="", help="Optional Purged WFO grid specification routed to wfo_hypothesis_queue.jsonl")
    parser.add_argument("--notes", type=str, default="", help="Forensic explanation or patch summary")
    parser.add_argument("--redeploy", action="store_true", help="Compile-check and restart polymarket-live-harvester.service on kraken-finland")
    parser.add_argument("--force-redeploy", action="store_true", help="Override open-position safety lock during emergency recovery")
    args = parser.parse_args()

    if args.mark_audited:
        mark_audited(args.mark_audited, args.verdict, args.notes, classification=args.classification, wfo_grid=args.wfo_grid)
    elif args.redeploy:
        redeploy_daemon(force=args.force_redeploy)
    else:
        res = scan_trades()
        print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
