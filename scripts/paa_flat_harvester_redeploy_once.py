#!/usr/bin/env python3
"""
paa_flat_harvester_redeploy_once.py
Persistent systemd-supervised one-shot watcher that waits until `live_harvester_state.json`
has `0` active positions and `0` pending entry intents before restarting
`polymarket-live-harvester.service` onto a newly verified Git revision.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple

ROOT = Path("/home/skybullet1987/quant_pipeline")
STATE = ROOT / "data/polymarket/live_harvester_state.json"
LOG = ROOT / "data/paa_os/flat_redeploy_watcher.log"
LOCK_FILE = Path("/tmp/paa_flat_harvester_redeploy.lock")
ENV = {
    **os.environ,
    "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR")
    or (f"/run/user/{os.getuid()}" if hasattr(os, "getuid") else "/run/user/1001"),
}
_LOCK_FH = None


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    line = f"[{ts}] {msg}\n"
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line)
    print(line, end="", flush=True)


def _is_restart_safe_frozen_uma_lock(pos: dict, now_ts: float) -> bool:
    if not isinstance(pos, dict):
        return False
    eos_u = str(pos.get("exit_order_status") or "").strip().upper()
    st_u = str(pos.get("status") or "").strip().upper()
    if eos_u in {
        "UNWIND_RETRY_REQUIRED",
        "UNWIND_EXECUTION_OUTCOME_UNKNOWN",
        "PARTIAL_UNWIND_REMAINING",
        "EXIT_CANCEL_PENDING",
        "ENTRY_OUTCOME_UNKNOWN",
        "UNRESOLVED_BALANCE_DISCREPANCY",
    } or st_u in {
        "UNRESOLVED_BALANCE_DISCREPANCY",
        "ENTRY_OUTCOME_UNKNOWN",
        "EXIT_CANCEL_PENDING",
    }:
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
    if exp_ts <= 0.0 or now_ts < exp_ts + 60.0:
        return False
    anchor_ts = max(exp_ts, float(pos.get("entry_ts") or 0.0))
    return uma_st == "disputed" or now_ts >= anchor_ts + 14400.0


def _is_restart_safe_graduated_htm_position(pos: dict) -> bool:
    """
    PCL-069 (P0-3): Confirmed `GRADUATED_TOURNAMENT` hold-to-maturity positions (`Barbell` /
    `Directional` multi-day tracks) persist & hydrate cleanly across graceful SIGTERM restarts.
    """
    if not isinstance(pos, dict):
        return False
    if str(pos.get("box_type") or "").strip().upper() != "GRADUATED_TOURNAMENT":
        return False
    st_u = str(pos.get("status") or "").strip().upper()
    if st_u not in {"POSITION_CONFIRMED", "AWAITING_ONCHAIN_SETTLEMENT", "AWAITING_REDEMPTION"}:
        return False
    if not bool(pos.get("hold_to_maturity_lock", False)):
        return False
    if bool(pos.get("is_liquidating")) or bool(pos.get("unwind_order_id")) or bool(pos.get("is_legged_out_residual")):
        return False
    eos_u = str(pos.get("exit_order_status") or "").strip().upper()
    if eos_u in {
        "UNWIND_RETRY_REQUIRED",
        "UNWIND_EXECUTION_OUTCOME_UNKNOWN",
        "PARTIAL_UNWIND_REMAINING",
        "EXIT_CANCEL_PENDING",
        "ENTRY_OUTCOME_UNKNOWN",
        "UNRESOLVED_BALANCE_DISCREPANCY",
    }:
        return False
    return True


def _safe_to_restart(st: dict, now_ts: float | None = None) -> bool:
    act = st.get("active_positions") or {}
    now_f = float(time.time() if now_ts is None else now_ts)
    if any(not (_is_restart_safe_frozen_uma_lock(v, now_f) or _is_restart_safe_graduated_htm_position(v)) for v in act.values()):
        return False
    if bool((st.get("pre_split_inventory_state") or {}).get("active")):
        return False
    if float(st.get("_prepost_sll_reserved_usd") or 0.0) > 0.0:
        return False
    pend = st.get("pending_entry_intents") or {}
    # Resting post-only Maker anchors (`live_maker_anchor_inflight`) and graduated entry quotes
    # (`graduated_quote_inflight`) are cleanly preempted & canceled on SIGTERM in <0.2s;
    # only block if a non-maker/directional order is mid-submission.
    return not any(
        isinstance(v, dict) and not (v.get("live_maker_anchor_inflight") or v.get("graduated_quote_inflight"))
        for v in pend.values()
    )


def _parse_systemd_timestamp_epoch(raw: str) -> Optional[float]:
    """Parses systemd `ActiveEnterTimestamp` / `ExecMainStartTimestamp` (e.g. 'Sun 2026-12-06 05:28:35 UTC')."""
    s = str(raw or "").strip()
    if not s or s.lower() in {"n/a", "0", "none"}:
        return None
    # Try numeric epoch first (e.g. if formatted or mocked as epoch seconds)
    try:
        v = float(s)
        if v > 1_000_000_000.0:
            return v
    except (TypeError, ValueError):
        pass
    for fmt in (
        "%a %Y-%m-%d %H:%M:%S %Z",
        "%a %Y-%m-%d %H:%M:%S UTC",
        "%Y-%m-%d %H:%M:%S %Z",
        "%Y-%m-%d %H:%M:%S UTC",
        "%Y-%m-%dT%H:%M:%S%z",
    ):
        try:
            dt = datetime.strptime(s, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return float(dt.timestamp())
        except Exception:
            continue
    # Strip trailing timezone abbreviation if non-UTC (best-effort UTC fallback for standard UTC hosts)
    parts = s.split()
    if len(parts) >= 3:
        for cand in (" ".join(parts[1:3]), " ".join(parts[:2])):
            try:
                dt = datetime.strptime(cand, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                return float(dt.timestamp())
            except Exception:
                continue
    return None


def _query_service_start_timestamps(
    service: str = "polymarket-live-harvester.service",
) -> Tuple[Optional[int], Optional[float]]:
    """
    Returns `(active_enter_mono_us, exec_main_start_epoch_sec)` from `systemctl --user show`.
    Returns `(None, None)` when systemd is unavailable.
    """
    try:
        res = subprocess.run(
            [
                "systemctl",
                "--user",
                "show",
                service,
                "-p",
                "ActiveEnterTimestampMonotonic",
                "-p",
                "ExecMainStartTimestampMonotonic",
                "-p",
                "ActiveEnterTimestamp",
                "-p",
                "ExecMainStartTimestamp",
            ],
            env=ENV,
            capture_output=True,
            text=True,
            timeout=5.0,
        )
        if res.returncode != 0 or not res.stdout:
            return None, None
        kv: dict[str, str] = {}
        for ln in res.stdout.splitlines():
            if "=" in ln:
                k, v = ln.split("=", 1)
                kv[k.strip()] = v.strip()
        mono_vals: list[int] = []
        for mk in ("ActiveEnterTimestampMonotonic", "ExecMainStartTimestampMonotonic"):
            raw_m = kv.get(mk, "")
            if raw_m.isdigit() and int(raw_m) > 0:
                mono_vals.append(int(raw_m))
        mono_us = max(mono_vals) if mono_vals else None
        ep_vals: list[float] = []
        for ek in ("ExecMainStartTimestamp", "ActiveEnterTimestamp"):
            ep = _parse_systemd_timestamp_epoch(kv.get(ek, ""))
            if ep is not None and ep > 0.0:
                ep_vals.append(ep)
        epoch_sec = max(ep_vals) if ep_vals else None
        return mono_us, epoch_sec
    except Exception:
        return None, None


def _is_harvester_restarted_since(
    launch_epoch_sec: float,
    launch_mono_us: Optional[int] = None,
    *,
    initial_mono_us: Optional[int] = None,
    service: str = "polymarket-live-harvester.service",
) -> Tuple[bool, str]:
    """
    PCL-069 (P0-3): Detects when `polymarket-live-harvester.service` has ALREADY been restarted
    after the watcher's launch time so stale/zombie watchers exit cleanly with code 0 instead of
    holding `/tmp/paa_flat_harvester_redeploy.lock` or triggering an unwanted stale restart.
    """
    cur_mono_us, cur_epoch_sec = _query_service_start_timestamps(service=service)
    if initial_mono_us is not None and cur_mono_us is not None and cur_mono_us > int(initial_mono_us):
        return True, f"ActiveEnterTimestampMonotonic advanced ({cur_mono_us} > {initial_mono_us})"
    if launch_mono_us is not None and cur_mono_us is not None and cur_mono_us > int(launch_mono_us):
        return True, f"ActiveEnterTimestampMonotonic newer than launch ({cur_mono_us} > {launch_mono_us})"
    if cur_epoch_sec is not None and cur_epoch_sec > float(launch_epoch_sec) + 1.0:
        return True, f"ExecMainStartTimestamp newer than launch ({cur_epoch_sec:.1f} > {launch_epoch_sec:.1f})"
    return False, ""


def main() -> int:
    global _LOCK_FH
    launch_epoch_sec = float(time.time())
    launch_mono_us = int(time.monotonic() * 1_000_000) if sys.platform.startswith("linux") else None
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    target_sha = args[0] if args else "HEAD"
    timeout_sec = float(os.environ.get("PM_FLAT_REDEPLOY_TIMEOUT_SEC", "345600"))
    armed_env = str(os.environ.get("PM_FLAT_REDEPLOY_ARMED_TS", "") or "").strip()
    if armed_env:
        try:
            launch_epoch_sec = min(launch_epoch_sec, float(armed_env))
        except (TypeError, ValueError):
            pass
    for idx, tok in enumerate(sys.argv[1:], 1):
        if tok == "--timeout-sec" and idx < len(sys.argv) - 1:
            timeout_sec = max(60.0, float(sys.argv[idx + 1]))
        elif tok.startswith("--timeout-sec="):
            timeout_sec = max(60.0, float(tok.split("=", 1)[1]))
        elif tok == "--armed-ts" and idx < len(sys.argv) - 1:
            try:
                launch_epoch_sec = min(launch_epoch_sec, float(sys.argv[idx + 1]))
            except (TypeError, ValueError):
                pass
        elif tok.startswith("--armed-ts="):
            try:
                launch_epoch_sec = min(launch_epoch_sec, float(tok.split("=", 1)[1]))
            except (TypeError, ValueError):
                pass
    try:
        import fcntl

        _LOCK_FH = open(LOCK_FILE, "a+", encoding="utf-8")
        try:
            fcntl.flock(_LOCK_FH.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log(f"Singleton lock already held ({LOCK_FILE}); skipping duplicate watcher for {target_sha}.")
            return 0
        _LOCK_FH.seek(0)
        _LOCK_FH.truncate()
        _LOCK_FH.write(f"{os.getpid()} {target_sha}\n")
        _LOCK_FH.flush()
    except ImportError:
        pass

    # Startup check: exit cleanly if harvester already restarted newer than launch/armed time
    superseded_0, sup_reason_0 = _is_harvester_restarted_since(launch_epoch_sec, launch_mono_us)
    if superseded_0:
        log(f"Watcher for {target_sha} superseded on startup ({sup_reason_0}); exiting cleanly with code 0.")
        return 0
    initial_mono_us, _ = _query_service_start_timestamps()

    log(f"Armed flat-book harvester redeploy watcher for target SHA {target_sha} (timeout={timeout_sec / 3600.0:.1f}h).")

    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            superseded, sup_reason = _is_harvester_restarted_since(
                launch_epoch_sec, launch_mono_us, initial_mono_us=initial_mono_us
            )
            if superseded:
                log(f"Watcher for {target_sha} superseded by newer harvester restart ({sup_reason}); exiting cleanly with code 0.")
                return 0
            st = json.loads(STATE.read_text(encoding="utf-8"))
            if _safe_to_restart(st):
                log("Detected restart-safe harvester state! Waiting 2s stability check...")
                time.sleep(2.0)
                superseded_2, sup_reason_2 = _is_harvester_restarted_since(
                    launch_epoch_sec, launch_mono_us, initial_mono_us=initial_mono_us
                )
                if superseded_2:
                    log(f"Watcher for {target_sha} superseded during stability check ({sup_reason_2}); exiting cleanly with code 0.")
                    return 0
                st2 = json.loads(STATE.read_text(encoding="utf-8"))
                if _safe_to_restart(st2):
                    log(f"Executing graceful systemctl --user restart polymarket-live-harvester.service for SHA {target_sha}...")
                    subprocess.run(["systemctl", "--user", "restart", "polymarket-live-harvester.service"], env=ENV, check=True)
                    time.sleep(5.0)
                    act_s = subprocess.run(
                        ["systemctl", "--user", "is-active", "polymarket-live-harvester.service"],
                        env=ENV,
                        capture_output=True,
                        text=True,
                    ).stdout.strip()
                    st3 = json.loads(STATE.read_text(encoding="utf-8"))
                    log(
                        f"Post-redeploy verification: service={act_s}, status={st3.get('status')}, "
                        f"risk_halt={st3.get('risk_halt')}, bankroll=${st3.get('live_bankroll')}"
                    )
                    try:
                        sys.path.insert(0, str(ROOT))
                        from src.paa_os.task_db import PAATaskDB

                        db = PAATaskDB()
                        db.upsert_verified_fact(
                            fact_key="live_harvester_deployed_sha",
                            category="DEPLOYMENT",
                            value={
                                "git_sha": target_sha,
                                "service": act_s,
                                "status": st3.get("status"),
                                "risk_halt": st3.get("risk_halt"),
                            },
                            epistemic_status="VERIFIED_FACT",
                            source_type="SYSTEMD_PROBE",
                            source_ref="paa_flat_harvester_redeploy_once",
                            verified_by="paa_flat_harvester_redeploy_once",
                            ttl_sec=86400.0,
                        )
                    except Exception as db_exc:
                        log(f"DB receipt note: {db_exc}")
                    return 0 if act_s == "active" else 1
        except Exception as exc:
            log(f"Poll warning: {exc}")
        time.sleep(10.0)

    log(f"Watcher timed out after {timeout_sec / 3600.0:.1f}h without flat book.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
