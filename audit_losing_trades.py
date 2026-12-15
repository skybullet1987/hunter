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
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

REPO_DIR = Path(os.getenv("DOMINUS_REPO_DIR") or Path(__file__).resolve().parent)
if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

from src.polymarket_research.market_math_and_ticks import classify_harvester_halt_state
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
PCL074_T5B_WEATHER_PAUSE_TS = 1796576510.0  # 2026-12-06T17:01:50Z when enable_barbell_t5b_weather_live=False deployed
POL28_SHORT_TTE_EXEMPT_EFFECTIVE_TS = 1797120000.0  # 2026-12-13T00:00:00Z (PCL-153 / POL-28 active)
DEFAULT_BARBELL_TRACK_PAUSE_TS: Dict[str, float] = {
    "T4B_STRIKE_LADDER_CONVEXITY_RV": 1796578900.0,  # 2026-12-06T17:41:40Z M4 pause (legacy GTRN_7477735/7505457 entered prior)
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV": 1797084999.64,  # 2026-12-12T14:16:39Z live fast-fail auto-pause + PCL-150/151 pause
}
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


def _load_effective_strategy_cfg(root_dir: Path) -> Optional[Dict[str, Any]]:
    base_cfg = _read_optional_json(root_dir / "config" / "polymarket_strategy_and_risk.json")
    if not isinstance(base_cfg, dict):
        return base_cfg
    overlay_cfg = _read_optional_json(root_dir / "data" / "polymarket" / "auto_grad_config_overlay.json")
    if isinstance(overlay_cfg, dict):
        try:
            from src.polymarket_research.holistic_strategy_governance import _apply_auto_grad_overlay_dict

            return _apply_auto_grad_overlay_dict(
                base_cfg,
                overlay_cfg,
                approvals_dir=root_dir / "data" / "polymarket" / "paa" / "approvals",
            )
        except Exception:
            pass
    return base_cfg


def _is_disputed_uma(rec: Any) -> bool:
    return (
        isinstance(rec, dict)
        and str(rec.get("umaResolutionStatus") or rec.get("uma_resolution_status") or "").strip().lower() == "disputed"
    )


def _load_recent_barbell_signals(data_dir: Optional[Path] = None, max_bytes: int = 524288) -> List[Dict[str, Any]]:
    base_data = Path(data_dir) if data_dir is not None else Path(DATA_DIR)
    candidates = [
        base_data.parent / "barbell_shadow_arena" / "live_graduated_signals.jsonl",
        REPO_DIR / "data" / "barbell_shadow_arena" / "live_graduated_signals.jsonl",
        base_data / "live_graduated_signals.jsonl",
    ]
    seen_p: set[Path] = set()
    out: List[Dict[str, Any]] = []
    for p in candidates:
        try:
            rp = p.resolve()
        except Exception:
            rp = p
        if rp in seen_p or not p.is_file():
            continue
        seen_p.add(rp)
        try:
            sz = p.stat().st_size
            with open(p, "rb") as fh:
                if sz > max_bytes:
                    fh.seek(sz - max_bytes)
                    _ = fh.readline()  # discard partial leading line
                raw_txt = fh.read().decode("utf-8", errors="ignore")
            for ln in raw_txt.splitlines():
                ln_s = ln.strip()
                if not ln_s:
                    continue
                try:
                    obj = json.loads(ln_s)
                    if isinstance(obj, dict):
                        out.append(obj)
                except Exception:
                    continue
            if out:
                return out
        except Exception:
            continue
    return out


def _is_forecast_weather_barbell_record(rec: Dict[str, Any], slv_u: str, tr_u: str) -> bool:
    if tr_u == "T3E_LIVE_METAR_WEATHER_LOCK" or slv_u == "BARBELL_T3E_METAR_LOCK":
        return False
    if not (slv_u.startswith("BARBELL_T5B") or tr_u.startswith("T5B")):
        return False
    fk_u = str(rec.get("factor_key") or "").strip().upper()
    cl_u = str(rec.get("cluster_id") or "").strip().upper()
    q_u = str(rec.get("question") or rec.get("title") or "").strip().upper()
    if fk_u.startswith(("WX:", "WEATHER:")) or cl_u.startswith(("WX:", "WEATHER:")) or "KXHIGH" in fk_u or "KXHIGH" in cl_u:
        return True
    if "°F" in q_u or "°C" in q_u:
        return True
    return bool(re.search(r"\b(TEMPERATURE|HIGHEST\s+TEMP|LOWEST\s+TEMP|HIGH\s+TEMP|LOW\s+TEMP|RAINFALL|SNOWFALL)\b", q_u))


def classify_losing_trade_forensics(
    rec: Dict[str, Any],
    strategy_cfg: Optional[Dict[str, Any]] = None,
    *,
    barbell_signals: Optional[List[Dict[str, Any]]] = None,
    data_dir: Optional[Path] = None,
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
    _tr_u_top = str(rec.get("track_id") or rec.get("strategy_id") or "").strip().upper()
    _is_pure_r0_tourn = (
        slv_u.startswith("BARBELL_R0_")
        or slv_u == "BARBELL_S4A_DISPUTED_MERGE"
        or _tr_u_top.startswith("R0_")
    )
    if (not _is_pure_r0_tourn) and (slv_u in MANAGED_R1_AND_FAML_SLEEVES or "LP_2A_MANAGED_SCRATCH" in cr):
        cfg_eff = strategy_cfg if isinstance(strategy_cfg, dict) else (_load_effective_strategy_cfg(REPO_DIR) or {})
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
        if slv_u in _CANON_GRADUATED_TOURNAMENT_SLEEVES or slv_u.startswith("BARBELL_"):
            entry_ts_f = max(
                _parse_ts(rec.get("entry_ts")),
                _parse_ts(rec.get("opened_at_ts")),
                _parse_ts(rec.get("entry_time_utc")),
            )
            exit_ts_f = max(
                _parse_ts(rec.get("exit_ts")),
                _parse_ts(rec.get("closed_at_ts")),
                _parse_ts(rec.get("settled_at_utc")),
            )
            tr_u = str(rec.get("track_id") or rec.get("strategy_id") or "").strip().upper()
            mid_s = str(rec.get("market_id") or "").strip()
            side_u = str(rec.get("side") or rec.get("target_token") or "").strip().upper()
            reset_map = {
                str(k).strip().upper(): _parse_ts(v)
                for k, v in (rb_cfg.get("live_sleeve_reset_entry_ts") or {}).items()
                if str(k).strip()
            }

            # 1. Paused sub-engine check (strictly gated on entry_ts >= pause_effective_ts so legacy open
            #    pre-PCL-074 T5B weather positions are NOT falsely flagged upon settlement).
            if (
                _is_forecast_weather_barbell_record(rec, slv_u, tr_u)
                and bool(rb_cfg)
                and not bool(rb_cfg.get("enable_barbell_t5b_weather_live", True))
            ):
                pause_eff_ts = max(
                    _safe_float(rec.get("pause_effective_ts"), 0.0),
                    _safe_float(rb_cfg.get("barbell_t5b_weather_pause_effective_ts"), 0.0),
                    reset_map.get("BARBELL_T5B_WEATHER", 0.0),
                    PCL074_T5B_WEATHER_PAUSE_TS,
                )
                if entry_ts_f > 0.0 and entry_ts_f >= pause_eff_ts:
                    return {
                        "suggested_classification": "PLUMBING_0_PARAM",
                        "rationale": (
                            f"Paused T5B weather sub-engine violation: entry_ts={entry_ts_f:.0f} >= "
                            f"pause_effective_ts={pause_eff_ts:.0f} while enable_barbell_t5b_weather_live=False."
                        ),
                    }

            # 2. Paused Barbell track check (strictly gated on entry_ts >= track_pause_effective_ts)
            grad_tracks = {str(x).strip().upper() for x in (rb_cfg.get("barbell_graduated_tracks") or []) if str(x).strip()}
            wave1_tracks = {
                str(x).strip().upper()
                for x in (rb_cfg.get("graduated_wave1_allowed_barbell_tracks") or [])
                if str(x).strip()
            }
            if tr_u and grad_tracks and (tr_u not in grad_tracks) and (tr_u not in wave1_tracks):
                track_pause_map = rb_cfg.get("barbell_track_pause_effective_ts") or {}
                hist_pause_ts = _safe_float(DEFAULT_BARBELL_TRACK_PAUSE_TS.get(tr_u), 0.0)
                tr_reset_ts = max(reset_map.get(tr_u, 0.0), reset_map.get(slv_u, 0.0))
                if hist_pause_ts > 0.0 and entry_ts_f >= hist_pause_ts and (tr_reset_ts <= hist_pause_ts or entry_ts_f < tr_reset_ts):
                    return {
                        "suggested_classification": "PLUMBING_0_PARAM",
                        "rationale": (
                            f"Barbell track {tr_u} entered during historical pause window "
                            f"[{hist_pause_ts:.0f}, {tr_reset_ts:.0f}) at entry_ts={entry_ts_f:.0f}."
                        ),
                    }
                re_pause_ts = (
                    _safe_float(rb_cfg.get("barbell_hwm_reset_ts"), 0.0)
                    if (tr_reset_ts > hist_pause_ts > 0.0)
                    else 0.0
                )
                tr_pause_ts = max(
                    _safe_float(rec.get("pause_effective_ts"), 0.0),
                    _safe_float(track_pause_map.get(tr_u) if isinstance(track_pause_map, dict) else 0.0, 0.0),
                    re_pause_ts,
                    tr_reset_ts,
                    hist_pause_ts,
                )
                if tr_pause_ts > 0.0 and entry_ts_f > 0.0 and entry_ts_f >= tr_pause_ts:
                    return {
                        "suggested_classification": "PLUMBING_0_PARAM",
                        "rationale": (
                            f"Paused Barbell track {tr_u} entered at entry_ts={entry_ts_f:.0f} >= "
                            f"pause_effective_ts={tr_pause_ts:.0f}; inspect graduation gate."
                        ),
                    }
                if (
                    tr_u == "T4B_STRIKE_LADDER_CONVEXITY_RV"
                    and bool(rb_cfg.get("barbell_t4b_maker_only_live", False))
                    and tr_reset_ts > 0.0
                    and entry_ts_f >= tr_reset_ts
                    and (
                        str(rec.get("execution_mode") or "").strip().upper() == "TAKER"
                        or _safe_float(rec.get("entry_fee_cash_usd"), 0.0) > 0.0
                    )
                ):
                    return {
                        "suggested_classification": "PLUMBING_0_PARAM",
                        "rationale": (
                            f"T4B maker-only canary violation at entry_ts={entry_ts_f:.0f} >= {tr_reset_ts:.0f} "
                            f"(mode={rec.get('execution_mode')}, fee={rec.get('fee_rate_applied')})."
                        ),
                    }
            elif tr_u and tr_u in DEFAULT_BARBELL_TRACK_PAUSE_TS:
                hist_pause_ts = _safe_float(DEFAULT_BARBELL_TRACK_PAUSE_TS.get(tr_u), 0.0)
                tr_reset_ts = max(reset_map.get(tr_u, 0.0), reset_map.get(slv_u, 0.0))
                if hist_pause_ts > 0.0 and entry_ts_f >= hist_pause_ts and (tr_reset_ts <= hist_pause_ts or entry_ts_f < tr_reset_ts):
                    return {
                        "suggested_classification": "PLUMBING_0_PARAM",
                        "rationale": (
                            f"Barbell track {tr_u} entered during historical pause window "
                            f"[{hist_pause_ts:.0f}, {tr_reset_ts:.0f}) at entry_ts={entry_ts_f:.0f}."
                        ),
                    }
                if (
                    tr_u == "T4B_STRIKE_LADDER_CONVEXITY_RV"
                    and bool(rb_cfg.get("barbell_t4b_maker_only_live", False))
                    and tr_reset_ts > 0.0
                    and entry_ts_f >= tr_reset_ts
                    and (
                        str(rec.get("execution_mode") or "").strip().upper() == "TAKER"
                        or _safe_float(rec.get("entry_fee_cash_usd"), 0.0) > 0.0
                    )
                ):
                    return {
                        "suggested_classification": "PLUMBING_0_PARAM",
                        "rationale": (
                            f"T4B maker-only canary violation at entry_ts={entry_ts_f:.0f} >= {tr_reset_ts:.0f} "
                            f"(mode={rec.get('execution_mode')}, fee={rec.get('fee_rate_applied')})."
                        ),
                    }

            # 3. Veto invariant check (explicit veto flag or Deribit probability-scaled wing violation)
            if bool(rec.get("veto_invariant_violated")) or bool(rec.get("deribit_wing_veto_violated")):
                return {
                    "suggested_classification": "PLUMBING_0_PARAM",
                    "rationale": f"Veto invariant violated on {slv_u} ({tr_u or mid_s}); inspect pre-trade veto gate.",
                }
            if rec.get("deribit_p_side") is not None and rec.get("p_side_model") is not None:
                _dp = _safe_float(rec.get("deribit_p_side"), -1.0)
                _mp = _safe_float(rec.get("p_side_model"), -1.0)
                _veto_eff = _safe_float(rec.get("veto_effective_ts"), _safe_float(rb_cfg.get("barbell_veto_effective_ts"), 0.0))
                if 0.0 < _dp < 1.0 and 0.0 < _mp < 1.0 and (_veto_eff <= 0.0 or (entry_ts_f > 0.0 and entry_ts_f >= _veto_eff)):
                    _max_wing_gap = min(0.05, 0.30 * min(_dp, 1.0 - _dp))
                    if abs(_mp - _dp) > _max_wing_gap + 1e-9:
                        return {
                            "suggested_classification": "PLUMBING_0_PARAM",
                            "rationale": (
                                f"Deribit wing veto invariant violated on {tr_u or slv_u}: "
                                f"|p_model={_mp:.4f}-p_deribit={_dp:.4f}| > {_max_wing_gap:.4f}."
                            ),
                        }

            # 4. Contradictory BARBELL signal on the same market
            if (
                bool(rec.get("contradictory_barbell_signal"))
                or bool(rec.get("contradictory_signal"))
                or bool(rec.get("opposite_barbell_signal"))
            ):
                return {
                    "suggested_classification": "PLUMBING_0_PARAM",
                    "rationale": f"Contradictory BARBELL signal recorded on same market {mid_s or tid} ({tr_u or slv_u}).",
                }
            if mid_s and side_u in {"YES", "NO"}:
                sigs = list(barbell_signals) if barbell_signals is not None else _load_recent_barbell_signals(data_dir=data_dir)
                _sig_pause_map = (rb_cfg.get("barbell_track_pause_effective_ts") or {}) if isinstance(rb_cfg, dict) else {}
                _sig_live_tracks = grad_tracks | wave1_tracks | ({tr_u} if tr_u else set())
                for sig in sigs:
                    if not isinstance(sig, dict):
                        continue
                    if str(sig.get("market_id") or "").strip() != mid_s:
                        continue
                    s_side = str(sig.get("side") or "").strip().upper()
                    if s_side not in {"YES", "NO"} or s_side == side_u:
                        continue
                    s_tr = str(sig.get("track_id") or sig.get("strategy_id") or "").strip().upper()
                    s_src = str(sig.get("source") or "BARBELL").strip().upper()
                    if "BARBELL" not in s_src and not s_tr.startswith(
                        ("T2", "T3", "T4", "T5", "T6", "T7", "T8", "T9", "T10", "T11", "T12", "T13", "T14", "T15", "T16")
                    ):
                        continue
                    s_ts = max(
                        _parse_ts(sig.get("emitted_ts")),
                        _parse_ts(sig.get("ts")),
                        _parse_ts(sig.get("timestamp_utc")),
                    )
                    if s_ts <= 0.0:
                        continue
                    if s_tr:
                        _sig_hist_pause = _safe_float(DEFAULT_BARBELL_TRACK_PAUSE_TS.get(s_tr), 0.0)
                        _sig_cfg_pause = _safe_float(_sig_pause_map.get(s_tr), 0.0)
                        _sig_reset_ts = max(reset_map.get(s_tr, 0.0), 0.0)
                        _sig_pause_ts = max(_sig_cfg_pause, _sig_hist_pause)
                        if (
                            _sig_pause_ts > 0.0
                            and s_ts >= _sig_pause_ts
                            and not (_sig_reset_ts > _sig_pause_ts and s_ts >= _sig_reset_ts)
                        ):
                            continue
                        if grad_tracks or wave1_tracks:
                            _was_hist_live = bool(_sig_pause_ts > 0.0 and s_ts < _sig_pause_ts)
                            if s_tr not in _sig_live_tracks and not _was_hist_live:
                                continue
                    if entry_ts_f > 0.0:
                        if s_ts < entry_ts_f - 1800.0 or s_ts > entry_ts_f + 60.0:
                            continue
                    elif exit_ts_f > 0.0 and s_ts > exit_ts_f + 60.0:
                        continue
                    return {
                        "suggested_classification": "PLUMBING_0_PARAM",
                        "rationale": (
                            f"Contradictory BARBELL signal on mkt={mid_s}: position={tr_u or slv_u}:{side_u} "
                            f"vs signal={s_tr or 'BARBELL'}:{s_side} (p={_safe_float(sig.get('p_side_model'), 0.0):.4f})."
                        ),
                    }

            # 5. POL-28 short-TTE HARD_STOP_LOSS invariant (<= 48h, or <= barbell_t2c_max_tte_days*24h on T2C)
            if "HARD_STOP_LOSS" in cr and exit_ts_f >= POL28_SHORT_TTE_EXEMPT_EFFECTIVE_TS and bool(rb_cfg):
                _sl_exempt_h = max(0.0, _safe_float(rb_cfg.get("barbell_disable_mtm_stop_loss_short_tte_hours"), 0.0))
                if _sl_exempt_h > 0.0 and (tr_u == "T2C_DERIBIT_IV_AND_MACRO_LADDERS" or slv_u == "BARBELL_T2C_DERIBIT_IV"):
                    _sl_exempt_h = max(_sl_exempt_h, max(1.0, _safe_float(rb_cfg.get("barbell_t2c_max_tte_days"), 2.0)) * 24.0)
                end_ts_f = max(
                    _parse_ts(rec.get("end_ts")),
                    _parse_ts(rec.get("candle_expiry_ts")),
                )
                _mid_5 = mid_s
                if not _mid_5 and tid:
                    _m_tid_5 = re.match(r"^(?:GTRN|LIVE)_(\d+)_", tid)
                    if _m_tid_5:
                        _mid_5 = _m_tid_5.group(1)
                if end_ts_f <= 0.0 and _mid_5:
                    sigs_5 = list(barbell_signals) if barbell_signals is not None else _load_recent_barbell_signals(data_dir=data_dir)
                    for sig_5 in sigs_5:
                        if isinstance(sig_5, dict) and str(sig_5.get("market_id") or "").strip() == _mid_5:
                            end_ts_f = max(end_ts_f, _parse_ts(sig_5.get("end_ts")), _parse_ts(sig_5.get("candle_expiry_ts")))
                if _sl_exempt_h > 0.0 and end_ts_f > exit_ts_f > 0.0:
                    _tte_exit_h = (end_ts_f - exit_ts_f) / 3600.0
                    if _tte_exit_h <= (_sl_exempt_h + 1e-6):
                        return {
                            "suggested_classification": "PLUMBING_0_PARAM",
                            "rationale": (
                                f"POL-28 short-TTE HARD_STOP_LOSS invariant violated on {tr_u or slv_u}: "
                                f"exited at TTE={_tte_exit_h:.2f}h <= {_sl_exempt_h:.1f}h exemption."
                            ),
                        }

        return {
            "suggested_classification": "EXPECTED_VARIANCE_NO_CHANGE",
            "rationale": "Owner-authorized bounded-risk R1/Fam-L variance within configured scratch/clip caps; record EXPECTED_LOSS and preserve R0 operation.",
        }
    if slv_u in {"WS_FLASH_SPLIT_OVERROUND", "V8_FLASH_SPLIT_OVERROUND"}:
        cfg_eff = strategy_cfg if isinstance(strategy_cfg, dict) else (_load_effective_strategy_cfg(REPO_DIR) or {})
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
        or _is_pure_r0_tourn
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
        core_units = (
            "polymarket-live-harvester.service",
            "polymarket-recorder.service",
            "polymarket-alpha124-shadow.service",
            "polymarket-barbell-shadow-arena.service",
        )
        u_map: Dict[str, str] = {}
        for u_n in core_units:
            r_u = subprocess.run(["systemctl", "--user", "is-active", u_n], capture_output=True, text=True, timeout=5.0)
            u_l = (r_u.stdout or "").strip().splitlines()
            u_map[u_n] = u_l[0].strip() if u_l else ("active" if r_u.returncode == 0 else "inactive")
        now_l = time.time()
        shm_ages: Dict[str, float] = {}
        for tk_fn in ("pm_fast_tick_BTC.json", "pm_fast_tick_ETH.json", "pm_fast_tick_SOL.json", "pm_fast_tick_XRP.json", "pm_fast_tick_HYPE.json"):
            sp = Path("/dev/shm") / tk_fn
            if sp.is_file():
                shm_ages[tk_fn] = round(now_l - sp.stat().st_mtime, 2)
        bb_st = local_root / "data" / "barbell_shadow_arena" / "barbell_shadow_state.json"
        bb_age = round(now_l - bb_st.stat().st_mtime, 2) if bb_st.is_file() else None
        try:
            from scripts.paa_autonomous_controller import scan_recent_daemon_runtime_bugs
            rt_bugs = scan_recent_daemon_runtime_bugs(data_pm=local_root / "data" / "polymarket", now_ts=now_l)
        except Exception:
            rt_bugs = []
        sg_p = local_root / "data" / "polymarket" / "paa" / "ACCOUNTING_SAFEGUARD_ACTIVE.json"
        return {
            "service_status": svc_status,
            "state": json.loads(local_state.read_text(encoding="utf-8")),
            "ledger": _read_optional_json(local_root / "data" / "polymarket" / "paa" / "authoritative_financial_ledger.json"),
            "safeguard_active": sg_p.exists(),
            "safeguard": _read_optional_json(sg_p),
            "strategy_cfg": _load_effective_strategy_cfg(local_root),
            "barbell_signals": _load_recent_barbell_signals(data_dir=local_root / "data" / "polymarket"),
            "bus_and_daemons": {
                "core_units": u_map,
                "shm_bus_ages_sec": shm_ages,
                "barbell_state_age_sec": bb_age,
                "runtime_bug_alerts": rt_bugs,
            },
        }
    remote_py = (
        "import json, pathlib, subprocess, sys, time; "
        "r = pathlib.Path('/home/skybullet1987/quant_pipeline'); "
        "sys.path.insert(0, str(r)); "
        "now_r = time.time(); "
        "core_u = ('polymarket-live-harvester.service', 'polymarket-recorder.service', 'polymarket-alpha124-shadow.service', 'polymarket-barbell-shadow-arena.service'); "
        "u_map = {u: ((subprocess.run(['systemctl', '--user', 'is-active', u], capture_output=True, text=True).stdout.strip().splitlines() or ['inactive'])[0].strip()) for u in core_u}; "
        "shm_ages = {fn: round(now_r - (pathlib.Path('/dev/shm') / fn).stat().st_mtime, 2) for fn in ('pm_fast_tick_BTC.json', 'pm_fast_tick_ETH.json', 'pm_fast_tick_SOL.json', 'pm_fast_tick_XRP.json', 'pm_fast_tick_HYPE.json') if (pathlib.Path('/dev/shm') / fn).is_file()}; "
        "bb_p = r / 'data/barbell_shadow_arena/barbell_shadow_state.json'; "
        "bb_age = round(now_r - bb_p.stat().st_mtime, 2) if bb_p.is_file() else None; "
        "rt_bugs = []; "
        "\ntry:\n"
        "  from scripts.paa_autonomous_controller import scan_recent_daemon_runtime_bugs\n"
        "  rt_bugs = scan_recent_daemon_runtime_bugs(data_pm=r / 'data/polymarket', now_ts=now_r)\n"
        "except Exception: pass\n"
        "rd = lambda p: json.loads(p.read_text(encoding='utf-8')) if p.exists() else None; "
        "st = json.loads((r / 'data/polymarket/live_harvester_state.json').read_text(encoding='utf-8')); "
        "mids = {str(c.get('market_id') or '').strip() for c in (st.get('closed_positions') or []) if isinstance(c, dict) and c.get('market_id')} | {str(p.get('market_id') or '').strip() for p in (st.get('active_positions') or {}).values() if isinstance(p, dict) and p.get('market_id')}; "
        "sig_p = r / 'data/barbell_shadow_arena/live_graduated_signals.jsonl'; "
        "sigs = []; "
        "\nfor _ln in (sig_p.read_text(encoding='utf-8', errors='ignore').splitlines()[-2500:] if sig_p.exists() else []):\n"
        "  try:\n"
        "    _obj = json.loads(_ln) if _ln.strip() else None\n"
        "    if isinstance(_obj, dict) and str(_obj.get('market_id') or '').strip() in mids: sigs.append(_obj)\n"
        "  except Exception: pass\n"
        "sg_p = r / 'data/polymarket/paa/ACCOUNTING_SAFEGUARD_ACTIVE.json'; "
        "print(json.dumps({"
        "'service_status': u_map.get('polymarket-live-harvester.service', 'unknown'), "
        "'state': st, "
        "'ledger': rd(r / 'data/polymarket/paa/authoritative_financial_ledger.json'), "
        "'safeguard_active': sg_p.exists(), "
        "'safeguard': rd(sg_p), "
        "'strategy_cfg': rd(r / 'config/polymarket_strategy_and_risk.json'), "
        "'auto_grad_overlay': rd(r / 'data/polymarket/auto_grad_config_overlay.json'), "
        "'remote_audit_state': rd(r / 'data/polymarket/forensic_audit_state.json'), "
        "'barbell_signals': sigs, "
        "'bus_and_daemons': {'core_units': u_map, 'shm_bus_ages_sec': shm_ages, 'barbell_state_age_sec': bb_age, 'runtime_bug_alerts': rt_bugs}"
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
    eff_st_cfg = payload.get("strategy_cfg")
    ov_st_cfg = payload.get("auto_grad_overlay")
    if isinstance(eff_st_cfg, dict) and isinstance(ov_st_cfg, dict):
        try:
            from src.polymarket_research.holistic_strategy_governance import _apply_auto_grad_overlay_dict

            eff_st_cfg = _apply_auto_grad_overlay_dict(
                eff_st_cfg,
                ov_st_cfg,
                approvals_dir=REPO_DIR / "data" / "polymarket" / "paa" / "approvals",
            )
        except Exception:
            pass
    return {
        "service_status": str(payload.get("service_status") or "unknown"),
        "state": payload.get("state") or {},
        "ledger": payload.get("ledger"),
        "safeguard_active": bool(payload.get("safeguard_active", False)),
        "safeguard": payload.get("safeguard"),
        "strategy_cfg": eff_st_cfg,
        "remote_audit_state": payload.get("remote_audit_state"),
        "barbell_signals": payload.get("barbell_signals"),
        "bus_and_daemons": payload.get("bus_and_daemons"),
    }


def inspect_live_riskless_invariants(
    state: Dict[str, Any],
    *,
    strategy_cfg: Optional[Dict[str, Any]] = None,
    ledger_data: Optional[Dict[str, Any]] = None,
    safeguard_active: bool = False,
    safeguard_payload: Optional[Dict[str, Any]] = None,
    now_ts: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Checks live RISKLESS_PAA invariants prior to trade settlement (respects D-001 UMA disputes)."""
    anomalies: List[Dict[str, Any]] = []
    if not isinstance(state, dict):
        return anomalies
    halt_info = classify_harvester_halt_state(state, now_ts=now_ts)
    if halt_info["is_halted"] and not halt_info["maintenance_only"]:
        anomalies.append({
            "code": "RISK_HALT_ACTIVE",
            "severity": "CRITICAL",
            "detail": f"Live harvester risk_halt active: {halt_info['halt_reason'] or 'unspecified'}",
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
    mtm_info = summarize_open_near_zero_mtm_positions(state, strategy_cfg=strategy_cfg)
    _rb_mtm = (
        strategy_cfg.get("riskless_boxes")
        if isinstance(strategy_cfg, dict) and isinstance(strategy_cfg.get("riskless_boxes"), dict)
        else (strategy_cfg if isinstance(strategy_cfg, dict) else {})
    )
    try:
        _gt_daily_cap = float(_rb_mtm.get("graduated_tournament_daily_net_loss_usd", 18.0) or 18.0)
    except (TypeError, ValueError):
        _gt_daily_cap = 18.0
    if _gt_daily_cap > 0.0 and float(mtm_info["open_near_zero_active_loss_usd"]) >= _gt_daily_cap - 1e-9:
        anomalies.append({
            "code": "OPEN_NEAR_ZERO_MTM_BREACH",
            "severity": "HIGH",
            "detail": (
                f"Active non-legacy GRAD_TOURN open near-zero MTM loss "
                f"${mtm_info['open_near_zero_active_loss_usd']:.2f} >= daily cap ${_gt_daily_cap:.2f} "
                f"(total near-zero=${mtm_info['open_near_zero_mtm_loss_usd']:.2f} across "
                f"{mtm_info['open_near_zero_mtm_count']} positions)"
            ),
            "suggested_classification": "PLUMBING_0_PARAM",
        })
    return anomalies


def summarize_open_near_zero_mtm_positions(
    state: Dict[str, Any],
    *,
    strategy_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Summarizes honest mark-to-bid open equity and identifies unsettled near-zero open
    `GRADUATED_TOURNAMENT` positions (`best_bid <= 0.05`, `entry_price >= 0.15`,
    `best_bid <= 0.25 * entry_price`, non-disputed per `D-001`) so `--check` never masks
    severe unrealized drawdowns behind cost-basis `total_account_equity`.
    """
    def _sf_local(val: Any, default: float = 0.0) -> float:
        try:
            f = float(val)
            return f if f == f else default
        except (TypeError, ValueError):
            return default

    act_pos = state.get("active_positions") if isinstance(state.get("active_positions"), dict) else {}
    rb_cfg = (
        strategy_cfg.get("riskless_boxes")
        if isinstance(strategy_cfg, dict) and isinstance(strategy_cfg.get("riskless_boxes"), dict)
        else (strategy_cfg if isinstance(strategy_cfg, dict) else {})
    )
    wx_paused = not bool(rb_cfg.get("enable_barbell_t5b_weather_live", True))
    reset_map = rb_cfg.get("live_sleeve_reset_entry_ts") if isinstance(rb_cfg.get("live_sleeve_reset_entry_ts"), dict) else {}
    wx_pause_ts = max(
        _sf_local(rb_cfg.get("barbell_t5b_weather_pause_effective_ts"), 0.0),
        _sf_local(reset_map.get("BARBELL_T5B_WEATHER"), 0.0),
        PCL074_T5B_WEATHER_PAUSE_TS,
    )
    live_tracks_raw = rb_cfg.get("barbell_graduated_tracks")
    live_tracks = {str(x).strip().upper() for x in live_tracks_raw} if isinstance(live_tracks_raw, list) else None

    total_cost = 0.0
    total_bid_val = 0.0
    near_zero_rows: List[Dict[str, Any]] = []
    nz_total_loss = 0.0
    nz_active_loss = 0.0
    nz_legacy_loss = 0.0

    for pid, pos in act_pos.items():
        if not isinstance(pos, dict):
            continue
        sh = _sf_local(pos.get("remaining_shares", pos.get("shares", pos.get("entry_shares"))), 0.0)
        cost = _sf_local(
            pos.get("remaining_cost_basis", pos.get("cost_basis_usd", pos.get("cost_usd", pos.get("collateral_usd")))),
            0.0,
        )
        raw_bb = pos.get("best_bid")
        has_bb = raw_bb is not None and not isinstance(raw_bb, bool)
        bb = _sf_local(raw_bb, -1.0) if has_bb else -1.0
        total_cost += max(0.0, cost)
        if has_bb and bb >= 0.0 and sh > 0.0:
            total_bid_val += sh * bb
        else:
            total_bid_val += max(0.0, cost)

        slv_u = str(pos.get("sleeve") or pos.get("sleeve_source") or pos.get("live_sleeve") or "").strip().upper()
        tr_u = str(pos.get("track_id") or pos.get("strategy_id") or "").strip().upper()
        if slv_u not in _CANON_GRADUATED_TOURNAMENT_SLEEVES:
            continue
        if _is_disputed_uma(pos) or not has_bb or not (0.0 <= bb <= 0.05 + 1e-9):
            continue
        ep = _sf_local(pos.get("entry_price", pos.get("entry_px")), 0.0)
        if ep < 0.15 - 1e-9 or bb > (0.25 * ep + 1e-9):
            continue
        if sh <= 0.0 or cost <= 0.01:
            continue
        bid_val = sh * bb
        loss_usd = max(0.0, cost - bid_val)
        if loss_usd <= 0.01:
            continue
        ent_ts = _parse_ts(pos.get("entry_ts") or pos.get("opened_at_ts") or pos.get("entry_time_utc"))
        is_legacy_paused = False
        if wx_paused and _is_forecast_weather_barbell_record(pos, slv_u, tr_u):
            if 0.0 < ent_ts < wx_pause_ts:
                is_legacy_paused = True
        elif tr_u and tr_u in DEFAULT_BARBELL_TRACK_PAUSE_TS:
            tr_paused = (live_tracks is None) or (tr_u not in live_tracks)
            if tr_paused and 0.0 < ent_ts < _sf_local(DEFAULT_BARBELL_TRACK_PAUSE_TS.get(tr_u), 0.0):
                is_legacy_paused = True
        nz_total_loss += loss_usd
        if is_legacy_paused:
            nz_legacy_loss += loss_usd
        else:
            nz_active_loss += loss_usd
        near_zero_rows.append({
            "trade_id": str(pos.get("trade_id") or pid),
            "sleeve": slv_u,
            "track_id": tr_u,
            "market_id": str(pos.get("market_id") or ""),
            "side": str(pos.get("side") or ""),
            "shares": round(sh, 4),
            "entry_price": round(ep, 4),
            "best_bid": round(bb, 4),
            "cost_basis_usd": round(cost, 4),
            "bid_value_usd": round(bid_val, 4),
            "unrealized_loss_usd": round(loss_usd, 4),
            "pre_pause_legacy": bool(is_legacy_paused),
        })

    cash = _sf_local(state.get("live_bankroll"), 0.0)
    raw_rec_nav = state.get("reconciled_nav_usd")
    rec_nav = _sf_local(raw_rec_nav, cash + total_bid_val) if raw_rec_nav is not None else (cash + total_bid_val)
    return {
        "reconciled_nav_usd": round(rec_nav, 2),
        "open_cost_basis_usd": round(total_cost, 2),
        "open_mark_to_bid_usd": round(total_bid_val, 2),
        "open_unrealized_pnl_bid_usd": round(total_bid_val - total_cost, 2),
        "open_near_zero_mtm_count": len(near_zero_rows),
        "open_near_zero_mtm_loss_usd": round(nz_total_loss, 2),
        "open_near_zero_active_loss_usd": round(nz_active_loss, 2),
        "open_near_zero_legacy_loss_usd": round(nz_legacy_loss, 2),
        "open_near_zero_mtm_positions": sorted(
            near_zero_rows, key=lambda r: float(r["unrealized_loss_usd"]), reverse=True
        ),
    }


def evaluate_bus_and_runtime_alerts(
    bus_and_daemons: Optional[Dict[str, Any]],
    *,
    cleared_bug_signatures: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Evaluates /dev/shm market-data bus freshness, core systemd daemons, and unhandled runtime tracebacks."""
    if not isinstance(bus_and_daemons, dict):
        return []
    alerts: List[Dict[str, Any]] = []
    core_units = bus_and_daemons.get("core_units")
    if isinstance(core_units, dict):
        for u_name, u_st in core_units.items():
            if str(u_st or "").strip() != "active":
                alerts.append({
                    "code": "CORE_DAEMON_INACTIVE",
                    "severity": "CRITICAL" if u_name == "polymarket-live-harvester.service" else "HIGH",
                    "component": u_name,
                    "detail": f"Required production/shadow daemon {u_name} is {u_st}",
                    "suggested_classification": "PLUMBING_0_PARAM",
                })
    shm_ages = bus_and_daemons.get("shm_bus_ages_sec")
    if isinstance(shm_ages, dict):
        btc_age = shm_ages.get("pm_fast_tick_BTC.json")
        if btc_age is not None and float(btc_age) > 90.0:
            alerts.append({
                "code": "RECORDER_SHM_BUS_STALE",
                "severity": "HIGH",
                "component": "polymarket-recorder.service",
                "detail": f"/dev/shm/pm_fast_tick_BTC.json stale ({float(btc_age):.1f}s > 90s)",
                "suggested_classification": "PLUMBING_0_PARAM",
            })
        for tk_alt in ("pm_fast_tick_ETH.json", "pm_fast_tick_SOL.json"):
            alt_age = shm_ages.get(tk_alt)
            if alt_age is not None and float(alt_age) > 120.0:
                alerts.append({
                    "code": "RECORDER_SHM_BUS_STALE",
                    "severity": "HIGH",
                    "component": "polymarket-recorder.service",
                    "detail": f"/dev/shm/{tk_alt} stale ({float(alt_age):.1f}s > 120s)",
                    "suggested_classification": "PLUMBING_0_PARAM",
                })
    bb_age = bus_and_daemons.get("barbell_state_age_sec")
    if bb_age is not None and float(bb_age) > 1200.0:
        alerts.append({
            "code": "BARBELL_ARENA_STALLED",
            "severity": "HIGH",
            "component": "polymarket-barbell-shadow-arena.service",
            "detail": f"barbell_shadow_state.json stale ({float(bb_age):.1f}s > 1200s)",
            "suggested_classification": "PLUMBING_0_PARAM",
        })

    cleared_map = cleared_bug_signatures if isinstance(cleared_bug_signatures, dict) else {}
    for rt_b in (bus_and_daemons.get("runtime_bug_alerts") or []):
        if not isinstance(rt_b, dict):
            continue
        sig = str(rt_b.get("signature") or "").strip()
        if sig and isinstance(cleared_map.get(sig), dict):
            cl_ts = float(cleared_map[sig].get("cleared_ts", 0.0) or 0.0)
            if cl_ts >= float(rt_b.get("timestamp_epoch", 0.0) or 0.0) - 2.0:
                continue
        alerts.append({
            "code": "UNHANDLED_RUNTIME_TRACEBACK",
            "severity": "HIGH",
            "signature": sig,
            "component": rt_b.get("component"),
            "timestamp_epoch": rt_b.get("timestamp_epoch"),
            "detail": f"{rt_b.get('component')}: {rt_b.get('exception')} ({rt_b.get('location')})",
            "snippet": rt_b.get("snippet"),
            "suggested_classification": "PLUMBING_0_PARAM",
        })
    return alerts


def scan_trades(
    remote_override: Optional[Dict[str, Any]] = None,
    *,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    try:
        remote = remote_override if remote_override is not None else fetch_kraken_live_state()
        svc_status = remote["service_status"]
        st = remote["state"]
        halt_info = classify_harvester_halt_state(st, now_ts=now_ts)
        is_halted = bool(halt_info["is_halted"])
        maint_only = bool(halt_info["maintenance_only"])
        healthy = (svc_status == "active") and ((not is_halted) or maint_only) and (st.get("status") == "RUNNING")
        closed_positions = list(st.get("closed_positions", []))
        live_anomalies = inspect_live_riskless_invariants(
            st,
            strategy_cfg=remote.get("strategy_cfg"),
            ledger_data=remote.get("ledger"),
            safeguard_active=bool(remote.get("safeguard_active", False)),
            safeguard_payload=remote.get("safeguard"),
            now_ts=now_ts,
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
        if isinstance(rem_audit, dict) and isinstance(rem_audit.get("cleared_bug_signatures"), dict):
            local_cl = audit_st.setdefault("cleared_bug_signatures", {})
            for b_sig, b_rec in rem_audit["cleared_bug_signatures"].items():
                if isinstance(b_rec, dict) and b_sig not in local_cl:
                    local_cl[b_sig] = dict(b_rec)
                    synced_from_remote += 1
        bus_and_daemons_info = remote.get("bus_and_daemons") if isinstance(remote, dict) else None
        bus_runtime_alerts = evaluate_bus_and_runtime_alerts(
            bus_and_daemons_info,
            cleared_bug_signatures=audit_st.get("cleared_bug_signatures"),
        )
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
                    barbell_signals=remote.get("barbell_signals"),
                )
                uninspected_losses.append(rec_enriched)

        if newly_skipped_wins > 0 or synced_from_remote > 0 or not AUDIT_STATE_FILE.exists():
            save_audit_state(audit_st)
        stats_snapshot = dict(audit_st.get("stats", {}))
        if synced_from_remote > 0:
            stats_snapshot["synced_from_remote"] = synced_from_remote

    open_mtm_summary = summarize_open_near_zero_mtm_positions(st, strategy_cfg=remote.get("strategy_cfg"))
    health = {
        "mode": "LIVE_REAL_MONEY_KRAKEN_FINLAND",
        "healthy": healthy,
        "service_status": svc_status,
        "status": st.get("status"),
        "risk_halt": is_halted,
        "halt_reason": halt_info["halt_reason"],
        "global_halt_reasons": halt_info["global_halt_reasons"],
        "scheduled_maintenance_active": maint_only,
        "scheduled_maintenance_label": halt_info["maintenance_label"],
        "live_bankroll_usd": round(float(st.get("live_bankroll") or 0.0), 2),
        "total_account_equity_usd": round(float(st.get("total_account_equity") or 0.0), 2),
        "reconciled_nav_usd": open_mtm_summary["reconciled_nav_usd"],
        "open_unrealized_pnl_bid_usd": open_mtm_summary["open_unrealized_pnl_bid_usd"],
        "open_near_zero_mtm_count": open_mtm_summary["open_near_zero_mtm_count"],
        "open_near_zero_mtm_loss_usd": open_mtm_summary["open_near_zero_mtm_loss_usd"],
        "open_positions_count": st.get("active_positions_count", 0),
        "open_position_ids": st.get("active_position_ids", []),
        "closed_positions_count": st.get("closed_positions_count", 0),
        "trades_this_hour": st.get("trades_this_hour", 0),
    }

    status_code = (
        "ACTION_REQUIRED"
        if (uninspected_losses or live_anomalies or bus_runtime_alerts or not healthy)
        else "ALL_GOOD"
    )
    out_doc: Dict[str, Any] = {
        "status": status_code,
        "daemon_health": health,
        "open_mtm_summary": open_mtm_summary,
        "newly_cleared_wins": newly_skipped_wins,
        "uninspected_losses_count": len(uninspected_losses),
        "uninspected_losses": uninspected_losses,
        "live_riskless_anomalies_count": len(live_anomalies),
        "live_riskless_anomalies": live_anomalies,
        "bus_and_runtime_alerts_count": len(bus_runtime_alerts),
        "bus_and_runtime_alerts": bus_runtime_alerts,
        "audit_stats": stats_snapshot,
    }
    if isinstance(bus_and_daemons_info, dict):
        out_doc["bus_and_daemons"] = {
            "core_units": bus_and_daemons_info.get("core_units"),
            "shm_bus_ages_sec": bus_and_daemons_info.get("shm_bus_ages_sec"),
            "barbell_state_age_sec": bus_and_daemons_info.get("barbell_state_age_sec"),
        }
    return out_doc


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


def _is_restart_safe_graduated_htm_position(pos: Dict[str, Any]) -> bool:
    """
    PCL-069 (P0-3): Confirmed `GRADUATED_TOURNAMENT` hold-to-maturity positions (`Barbell` /
    `Directional` multi-day tracks) persist & re-hydrate cleanly across graceful SIGTERM
    restarts (`_hydrate_graduated_state` + `reconcile_with_exchange`), while SIGTERM cancels
    resting `GTRN_Q_*` entry BUY quotes and preserves resting Early-TP SELL exits.
    Non-confirmed, unhedged, liquidating, or pending-unwind positions remain strictly unsafe.
    """
    if not isinstance(pos, dict):
        return False
    bt_u = str(pos.get("box_type") or "").strip().upper()
    if bt_u != "GRADUATED_TOURNAMENT":
        return False
    st_u = str(pos.get("status") or "").strip().upper()
    if st_u != "POSITION_CONFIRMED" or st_u in _RISK_ANOMALY_STATUSES:
        return False
    if not bool(pos.get("hold_to_maturity_lock", False)):
        return False
    if bool(pos.get("is_liquidating")) or bool(pos.get("unwind_order_id")) or bool(pos.get("is_legged_out_residual")):
        return False
    eos_u = str(pos.get("exit_order_status") or "").strip().upper()
    if eos_u in (
        "UNWIND_RETRY_REQUIRED",
        "UNWIND_EXECUTION_OUTCOME_UNKNOWN",
        "PARTIAL_UNWIND_REMAINING",
        "EXIT_CANCEL_PENDING",
        "ENTRY_OUTCOME_UNKNOWN",
        "UNRESOLVED_BALANCE_DISCREPANCY",
    ):
        return False
    return True


def is_harvester_state_restart_safe(st: Dict[str, Any], now_ts: Optional[float] = None) -> tuple[bool, List[str]]:
    """
    Evaluates whether `live_harvester_state.json` is safe for a graceful `systemctl --user restart`:
      - Allows restart when `active_positions` is empty OR consists solely of post-expiry frozen UMA locks
        (such as the 4 disputed `KMIA` positions with `exit_order_id=None`, `unwind_order_id=None`)
        OR confirmed `GRADUATED_TOURNAMENT` HTM positions (`status=="POSITION_CONFIRMED"`,
        `hold_to_maturity_lock==True`, not liquidating, no `unwind_order_id`).
      - Fails closed on any other pre-expiry trade, active unwind order, `pre_split_inventory_state.active`,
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
            if isinstance(pv, dict) and not (pv.get("live_maker_anchor_inflight") or pv.get("graduated_quote_inflight")):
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
            if not (_is_restart_safe_frozen_uma_lock(pos, now_f) or _is_restart_safe_graduated_htm_position(pos)):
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


def clear_runtime_bug(signature: str, notes: str, data_dir: Optional[Path] = None) -> Dict[str, Any]:
    sig = str(signature or "").strip()
    if not sig:
        raise ValueError("Bug signature must be non-empty.")
    now_f = time.time()
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    with _audit_state_lock(data_dir=data_dir):
        audit_st = load_audit_state(data_dir=data_dir)
        cleared = audit_st.setdefault("cleared_bug_signatures", {})
        rec = {
            "signature": sig,
            "cleared_ts": round(now_f, 3),
            "cleared_at_utc": now_str,
            "notes": notes or "Deterministic runtime bug patched and verified.",
        }
        cleared[sig] = rec
        save_audit_state(audit_st, data_dir=data_dir)
        append_audit_ledger({"timestamp": now_str, "event": "RUNTIME_BUG_CLEARED", **rec}, data_dir=data_dir)
    print(json.dumps({"ok": True, "cleared_bug": rec}, indent=2))
    return rec


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous Post-Trade Forensic Auditor (Real-Money Live Harvester)")
    parser.add_argument("--check", action="store_true", help="Scan for uninspected real-money losing trades, bus health, and runtime bugs")
    parser.add_argument("--sync-remote", action="store_true", help="Sync audited verdicts from kraken-finland into local forensic_audit_state.json and run check")
    parser.add_argument("--mark-audited", type=str, help="Trade ID to mark as audited")
    parser.add_argument("--clear-bug", type=str, help="Runtime bug signature (bug_...) to mark cleared after deterministic fix")
    parser.add_argument("--verdict", type=str, choices=["EXPECTED_LOSS", "BUG_FIXED", "PARAM_WFO_REQUIRED", "PROFIT_OK"], default="EXPECTED_LOSS")
    parser.add_argument("--classification", type=str, choices=list(AUDIT_CLASSIFICATIONS), default=None, help="Structured Type 0 / Type 1 / Type 2 forensic classification")
    parser.add_argument("--wfo-grid", type=str, default="", help="Optional Purged WFO grid specification routed to wfo_hypothesis_queue.jsonl")
    parser.add_argument("--notes", type=str, default="", help="Forensic explanation or patch summary")
    parser.add_argument("--redeploy", action="store_true", help="Compile-check and restart polymarket-live-harvester.service on kraken-finland")
    parser.add_argument("--force-redeploy", action="store_true", help="Override open-position safety lock during emergency recovery")
    args = parser.parse_args()

    if args.clear_bug:
        clear_runtime_bug(args.clear_bug, args.notes)
    elif args.mark_audited:
        mark_audited(args.mark_audited, args.verdict, args.notes, classification=args.classification, wfo_grid=args.wfo_grid)
    elif args.redeploy:
        redeploy_daemon(force=args.force_redeploy)
    else:
        res = scan_trades()
        print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
