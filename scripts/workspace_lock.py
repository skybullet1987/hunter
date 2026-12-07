#!/usr/bin/env python3
"""
DOMINUS — Shared Atomic Workspace & Deploy Lock (`scripts/workspace_lock.py`, PCL-082).

Prevents concurrent scheduled automations (`trade-loss-forensics`,
`dominus-profit-orchestrator`, `dominus-tournament-master`, interactive sessions)
from editing, bundling, or running `scripts/deploy_polymarket_live.py --apply`
simultaneously against `C:\\Users\\Anton\\source\\repos\\Dominus`.

Reuses cross-process `O_CREAT | O_EXCL` atomic creation semantics matching
`AtomicMissionLock` in `src/paa_os/profit_orchestrator.py`, with dead-PID,
0-byte/corrupt file, and TTL expiration reclamation on both Windows and Linux.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from typing import Any, Dict, Iterator, Mapping, Optional, Sequence
import uuid

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOCK_PATH = REPO_ROOT / "ops" / "autonomy" / "state" / "workspace_deploy.lock"
LOCK_OWNER_ENV_KEY = "DOMINUS_WORKSPACE_LOCK_OWNER"
DEFAULT_TTL_SEC = 1800.0
DEFAULT_POLL_INTERVAL_SEC = 2.0


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso_utc(raw: str) -> Optional[datetime]:
    s = str(raw or "").strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes

            process_query_limited = 0x1000
            still_active = 259
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
            handle = kernel32.OpenProcess(process_query_limited, False, int(pid))
            if not handle:
                err = ctypes.get_last_error()
                # Access denied (5) means the process exists under another privilege context
                return err == 5
            try:
                exit_code = ctypes.c_ulong()
                if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return int(exit_code.value) == still_active
                return True
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _read_lock_doc(lock_path: Path) -> Dict[str, Any]:
    try:
        raw = lock_path.read_text(encoding="utf-8", errors="ignore").strip()
        if not raw:
            return {}
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def is_lock_stale(lock_path: Path, doc: Mapping[str, Any], *, ttl_sec: float = DEFAULT_TTL_SEC) -> bool:
    """Returns True if an existing lock file is corrupt/empty, TTL-expired, or owned by a dead local PID."""
    now = _utc_now()
    if not doc or not str(doc.get("owner_id") or "").strip():
        try:
            age_s = time.time() - float(lock_path.stat().st_mtime)
            return age_s >= min(5.0, max(0.2, float(ttl_sec)))
        except OSError:
            return True
    exp_dt = _parse_iso_utc(str(doc.get("expires_at_utc") or ""))
    if exp_dt is not None and now >= exp_dt:
        return True
    pid = int(doc.get("pid") or 0)
    host = str(doc.get("hostname") or "")
    if pid > 0 and host == socket.gethostname() and not _is_pid_alive(pid):
        return True
    return False


class WorkspaceLockBusyError(RuntimeError):
    """Raised when `workspace_deploy.lock` is actively held by another live process beyond `wait_sec`."""

    def __init__(self, message: str, holder: Optional[Mapping[str, Any]] = None) -> None:
        super().__init__(message)
        self.holder = dict(holder or {})


def inspect_workspace_lock(lock_path: Path = DEFAULT_LOCK_PATH) -> Dict[str, Any]:
    """Read-only snapshot of the current workspace deploy lock state."""
    lp = Path(lock_path)
    if not lp.exists():
        return {"locked": False, "stale": False, "lock_path": str(lp), "holder": None}
    doc = _read_lock_doc(lp)
    stale = is_lock_stale(lp, doc)
    return {
        "locked": not stale,
        "stale": stale,
        "file_present": True,
        "lock_path": str(lp),
        "holder": doc or None,
    }


def acquire_workspace_lock(
    *,
    owner: str = "manual",
    reason: str = "",
    lock_path: Path = DEFAULT_LOCK_PATH,
    ttl_sec: float = DEFAULT_TTL_SEC,
    wait_sec: float = 0.0,
    poll_interval_sec: float = DEFAULT_POLL_INTERVAL_SEC,
    owner_id: Optional[str] = None,
    pid: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Atomically acquires `lock_path` via `O_CREAT | O_EXCL`.
    Reclaims stale locks (dead local PID, expired TTL, or corrupt/empty file >= 5s old).
    If `DOMINUS_WORKSPACE_LOCK_OWNER` matches the active holder's `owner_id`, returns a
    re-entrant view (`reentrant=True`) without taking ownership away from the outer scope.
    """
    lp = Path(lock_path)
    lp.parent.mkdir(parents=True, exist_ok=True)
    ttl_eff = max(5.0, float(ttl_sec))
    poll_eff = max(0.05, float(poll_interval_sec))
    deadline = time.monotonic() + max(0.0, float(wait_sec))
    env_owner_id = str(os.environ.get(LOCK_OWNER_ENV_KEY) or "").strip()
    eff_pid = int(pid) if pid is not None else int(os.getpid())
    eff_owner_id = str(owner_id or "").strip() or f"{owner}-{eff_pid}-{uuid.uuid4().hex[:8]}"
    host = socket.gethostname()

    reclaimed_stale = False
    while True:
        now = _utc_now()
        payload = {
            "owner": str(owner or "manual"),
            "owner_id": eff_owner_id,
            "reason": str(reason or ""),
            "pid": eff_pid,
            "hostname": host,
            "acquired_at_utc": now.isoformat(),
            "expires_at_utc": datetime.fromtimestamp(now.timestamp() + ttl_eff, tz=timezone.utc).isoformat(),
            "ttl_sec": round(ttl_eff, 2),
        }
        encoded = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
        try:
            fd = os.open(str(lp), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, encoded)
                os.fsync(fd)
            finally:
                os.close(fd)
            return {**payload, "lock_path": str(lp), "reentrant": False, "reclaimed_stale": reclaimed_stale}
        except FileExistsError:
            existing = _read_lock_doc(lp)
            ex_oid = str(existing.get("owner_id") or "").strip()
            if env_owner_id and ex_oid and ex_oid == env_owner_id and not is_lock_stale(lp, existing, ttl_sec=ttl_eff):
                return {**existing, "lock_path": str(lp), "reentrant": True, "reclaimed_stale": False}
            if is_lock_stale(lp, existing, ttl_sec=ttl_eff):
                # Double-check before unlink so two racers never unlink a fresh winner
                recheck = _read_lock_doc(lp)
                if str(recheck.get("owner_id") or "").strip() == ex_oid:
                    try:
                        lp.unlink(missing_ok=True)
                        reclaimed_stale = True
                        continue
                    except OSError:
                        pass
            if time.monotonic() >= deadline:
                raise WorkspaceLockBusyError(
                    f"Workspace deploy lock busy at {lp} (held by owner={existing.get('owner')!r}, "
                    f"owner_id={ex_oid!r}, pid={existing.get('pid')}, expires={existing.get('expires_at_utc')})",
                    holder=existing,
                )
            time.sleep(min(poll_eff, max(0.05, deadline - time.monotonic())))


def release_workspace_lock(
    *,
    owner_id: str = "",
    owner: str = "",
    force: bool = False,
    lock_path: Path = DEFAULT_LOCK_PATH,
) -> Dict[str, Any]:
    """Releases `lock_path` only if owned by `owner_id` (or `owner` prefix when unambiguous), stale, or `force=True`."""
    lp = Path(lock_path)
    if not lp.exists():
        return {"released": False, "reason": "NOT_LOCKED", "lock_path": str(lp)}
    doc = _read_lock_doc(lp)
    ex_oid = str(doc.get("owner_id") or "").strip()
    ex_owner = str(doc.get("owner") or "").strip()
    stale = is_lock_stale(lp, doc)
    oid_match = bool(owner_id and ex_oid == str(owner_id).strip())
    owner_match = bool(not owner_id and owner and ex_owner == str(owner).strip())
    if force or stale or oid_match or owner_match:
        try:
            lp.unlink(missing_ok=True)
            return {
                "released": True,
                "reason": "FORCE" if force else ("STALE" if stale else "OWNER_MATCH"),
                "previous_holder": doc or None,
                "lock_path": str(lp),
            }
        except OSError as exc:
            return {"released": False, "reason": f"UNLINK_ERROR:{exc}", "lock_path": str(lp)}
    return {
        "released": False,
        "reason": "OWNER_MISMATCH",
        "holder": doc or None,
        "lock_path": str(lp),
    }


@contextmanager
def workspace_deploy_lock(
    *,
    owner: str = "deploy",
    reason: str = "",
    lock_path: Path = DEFAULT_LOCK_PATH,
    ttl_sec: float = DEFAULT_TTL_SEC,
    wait_sec: float = 300.0,
    poll_interval_sec: float = DEFAULT_POLL_INTERVAL_SEC,
) -> Iterator[Dict[str, Any]]:
    """Context manager holding `workspace_deploy.lock` and propagating `DOMINUS_WORKSPACE_LOCK_OWNER`."""
    rec = acquire_workspace_lock(
        owner=owner,
        reason=reason,
        lock_path=lock_path,
        ttl_sec=ttl_sec,
        wait_sec=wait_sec,
        poll_interval_sec=poll_interval_sec,
    )
    is_reentrant = bool(rec.get("reentrant", False))
    prev_env = os.environ.get(LOCK_OWNER_ENV_KEY)
    if not is_reentrant:
        os.environ[LOCK_OWNER_ENV_KEY] = str(rec["owner_id"])
    try:
        yield rec
    finally:
        if not is_reentrant:
            if prev_env is None:
                os.environ.pop(LOCK_OWNER_ENV_KEY, None)
            else:
                os.environ[LOCK_OWNER_ENV_KEY] = prev_env
            release_workspace_lock(owner_id=str(rec["owner_id"]), lock_path=lock_path)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Atomic cross-automation workspace & deploy lock for Dominus.")
    ap.add_argument("--lock-path", default=str(DEFAULT_LOCK_PATH), help="Path to lock JSON file.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Inspect current lock state (exit 0 always).")

    p_acq = sub.add_parser("acquire", help="Acquire lock explicitly (exit 2 if busy).")
    p_acq.add_argument("--owner", required=True, help="Logical owner name (e.g. trade-loss-forensics).")
    p_acq.add_argument("--owner-id", default="", help="Optional explicit unique owner_id.")
    p_acq.add_argument("--reason", default="", help="Optional human-readable task reason.")
    p_acq.add_argument("--ttl", type=float, default=DEFAULT_TTL_SEC, help="Lock TTL in seconds (default 1800).")
    p_acq.add_argument("--wait-sec", type=float, default=0.0, help="Max wait seconds before returning busy.")
    p_acq.add_argument("--pid", type=int, default=0, help="Override recorded PID (default: current PID).")

    p_rel = sub.add_parser("release", help="Release an existing lock.")
    p_rel.add_argument("--owner-id", default="", help="Exact owner_id returned by acquire.")
    p_rel.add_argument("--owner", default="", help="Logical owner label (if owner-id omitted).")
    p_rel.add_argument("--force", action="store_true", help="Force release even if held by another owner.")

    p_run = sub.add_parser("run", help="Hold lock for the duration of a child command, releasing cleanly on exit.")
    p_run.add_argument("--owner", required=True, help="Logical owner name.")
    p_run.add_argument("--reason", default="", help="Optional task description.")
    p_run.add_argument("--ttl", type=float, default=DEFAULT_TTL_SEC, help="Lock TTL in seconds (default 1800).")
    p_run.add_argument("--wait-sec", type=float, default=300.0, help="Max wait seconds before exit 2.")
    p_run.add_argument("command", nargs=argparse.REMAINDER, help="Command after `--`.")

    args = ap.parse_args(argv)
    lp = Path(args.lock_path)

    if args.cmd == "status":
        print(json.dumps(inspect_workspace_lock(lp), indent=2))
        return 0
    if args.cmd == "acquire":
        try:
            rec = acquire_workspace_lock(
                owner=args.owner,
                reason=args.reason,
                lock_path=lp,
                ttl_sec=args.ttl,
                wait_sec=args.wait_sec,
                owner_id=(args.owner_id or None),
                pid=(args.pid if args.pid > 0 else None),
            )
            print(json.dumps({"ok": True, **rec}, indent=2))
            return 0
        except WorkspaceLockBusyError as exc:
            print(json.dumps({"ok": False, "error": str(exc), "holder": exc.holder}, indent=2), file=sys.stderr)
            return 2
    if args.cmd == "release":
        res = release_workspace_lock(owner_id=args.owner_id, owner=args.owner, force=bool(args.force), lock_path=lp)
        print(json.dumps(res, indent=2))
        return 0 if res.get("released") or res.get("reason") == "NOT_LOCKED" else 1
    if args.cmd == "run":
        cmd = list(args.command or [])
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        if not cmd:
            print("ERROR: `workspace_lock.py run` requires a command after `--`.", file=sys.stderr)
            return 2
        try:
            with workspace_deploy_lock(owner=args.owner, reason=args.reason, lock_path=lp, ttl_sec=args.ttl, wait_sec=args.wait_sec):
                proc = subprocess.run(cmd)
                return int(proc.returncode)
        except WorkspaceLockBusyError as exc:
            print(json.dumps({"ok": False, "error": str(exc), "holder": exc.holder}, indent=2), file=sys.stderr)
            return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
