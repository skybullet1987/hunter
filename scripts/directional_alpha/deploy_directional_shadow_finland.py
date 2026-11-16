#!/usr/bin/env python3
"""
Idempotent Isolated Deployer for `polymarket-directional-alpha-shadow.service` (`Phase 2`)
==========================================================================================
Uploads ONLY the isolated directional shadow files to `kraken-finland:/home/skybullet1987/quant_pipeline`
and activates `~/.config/systemd/user/polymarket-directional-alpha-shadow.service` with zero
interference to the `226` production `DEPLOY_MANIFEST` files or `polymarket-live-harvester.service`.

Modes:
  - `--check`   : Local pre-flight checks (`0` overlap with `DEPLOY_MANIFEST` / `protected_files`,
                  `0` CRLF bytes, `PermissionGate == (True, [])`) + remote read-only host check.
  - `--dry-run` : Builds LF-normalized tarball locally and prints exact upload manifest & SHA-256 digests.
  - `--deploy`  : Streams tarball directly to disk on `kraken-finland`, installs user systemd unit,
                  runs lightweight `py_compile` (NEVER `pytest`/`unittest`), starts service, and verifies
                  `2+` live cycles (`ActiveState=active`, `NRestarts=0`, `MemoryCurrent < 100 MiB`, `Swap=0 B`).
  - `--status`  : Fetches live systemd cgroup metrics, `free -m`, `directional_shadow_status.json`,
                  and confirms `polymarket-live-harvester.service` is untouched.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from paa_os.permissions import PermissionGate

REMOTE_HOST = "kraken-finland"
REMOTE_REPO_DIR = "/home/skybullet1987/quant_pipeline"
REMOTE_PYTHON = f"{REMOTE_REPO_DIR}/venv/bin/python"
SERVICE_NAME = "polymarket-directional-alpha-shadow.service"
LIVE_HARVESTER_SERVICE = "polymarket-live-harvester.service"


def resolve_ssh_binary() -> str:
    found = shutil.which("ssh")
    if found:
        return found
    win_ssh = Path(r"C:\Windows\System32\OpenSSH\ssh.exe")
    if win_ssh.exists():
        return str(win_ssh)
    raise FileNotFoundError("OpenSSH client (`ssh`) not found on PATH or System32.")


def collect_upload_relpaths() -> List[str]:
    """Collects ONLY the isolated directional shadow runtime files (`#33`)."""
    relpaths: List[str] = []
    for py_file in sorted((REPO_ROOT / "src" / "directional_alpha").glob("*.py")):
        relpaths.append(py_file.relative_to(REPO_ROOT).as_posix())
    relpaths.extend([
        "scripts/directional_alpha/run_directional_shadow_daemon.py",
        "data/directional_alpha/microstructure_calibration.json",
        f"systemd/{SERVICE_NAME}",
    ])
    return relpaths


def normalize_lf_in_place_if_needed(paths: List[Path]) -> int:
    """Ensures local text files have pure LF (`\\n`) line endings (`0` CRLF bytes)."""
    rewritten = 0
    for p in paths:
        raw = p.read_bytes()
        if b"\r\n" in raw:
            p.write_bytes(raw.replace(b"\r\n", b"\n"))
            rewritten += 1
    return rewritten


def verify_local_isolation_and_gates(normalize_lf: bool = True) -> Dict[str, Any]:
    """
    Verifies:
      1. All upload files exist and contain `0` CRLF (`\\r\\n`) bytes.
      2. Zero overlap with the `226` production `DEPLOY_MANIFEST` files or `16` `protected_files`.
      3. `PermissionGate().inspect_candidate_diff(...) == (True, [])` on all uploaded + deployer files.
    """
    from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, verify_local_manifest

    relpaths = collect_upload_relpaths()
    abs_paths = [REPO_ROOT / r for r in relpaths]
    missing = [r for r, p in zip(relpaths, abs_paths) if not p.exists()]
    if missing:
        raise FileNotFoundError(f"Missing required shadow deployment files: {missing}")

    check_paths = abs_paths + [Path(__file__).resolve()]
    if normalize_lf:
        normalize_lf_in_place_if_needed(check_paths)

    crlf_violations = [p.relative_to(REPO_ROOT).as_posix() for p in check_paths if b"\r\n" in p.read_bytes()]
    if crlf_violations:
        raise RuntimeError(f"CRLF byte violation detected in: {crlf_violations}")

    prod_manifest_set = {x.replace("\\", "/") for x in DEPLOY_MANIFEST}
    autonomy_cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
    protected_set = {str(x).replace("\\", "/") for x in autonomy_cfg.get("protected_files", [])}

    overlap_manifest = sorted(set(relpaths) & prod_manifest_set)
    overlap_protected = sorted(set(relpaths) & protected_set)
    if overlap_manifest or overlap_protected:
        raise RuntimeError(
            f"ISOLATION VIOLATION: overlap_manifest={overlap_manifest}, overlap_protected={overlap_protected}"
        )

    # Verify the 226 production manifest files remain valid locally (`riskless_only_mode == True`)
    prod_digests = verify_local_manifest()
    if not prod_digests:
        raise RuntimeError("Production DEPLOY_MANIFEST verification failed locally!")

    gate = PermissionGate()
    synth_chunks: List[str] = []
    digests: Dict[str, str] = {}
    for p in check_paths:
        rel = p.relative_to(REPO_ROOT).as_posix()
        raw = p.read_bytes()
        digests[rel] = hashlib.sha256(raw).hexdigest()
        txt = raw.decode("utf-8")
        added = "\n".join("+" + ln for ln in txt.splitlines())
        synth_chunks.append(f"diff --git a/{rel} b/{rel}\n--- /dev/null\n+++ b/{rel}\n@@ -0,0 +1 @@\n{added}\n")

    ok_gate, violations = gate.inspect_candidate_diff(
        [p.relative_to(REPO_ROOT).as_posix() for p in check_paths],
        "\n".join(synth_chunks),
    )
    if not ok_gate or violations:
        raise RuntimeError(f"PermissionGate zero-trust inspection failed: {violations}")

    return {
        "local_isolation_ok": True,
        "upload_file_count": len(relpaths),
        "upload_files": relpaths,
        "production_manifest_count": len(prod_digests),
        "overlap_with_production_manifest": 0,
        "overlap_with_protected_files": 0,
        "crlf_bytes_total": 0,
        "permission_gate_clean": True,
        "sha256": digests,
    }


def build_lf_tarball_bytes(relpaths: List[str]) -> bytes:
    """Builds an in-memory `.tar.gz` with pure LF bytes (`< 200 KiB`) for atomic SSH streaming."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for rel in relpaths:
            src = REPO_ROOT / rel
            raw = src.read_bytes()
            if b"\r\n" in raw:
                raise RuntimeError(f"Refusing to archive CRLF bytes in {rel}")
            ti = tarfile.TarInfo(name=rel)
            ti.size = len(raw)
            ti.mode = 0o755 if rel.endswith(".py") else 0o644
            ti.mtime = int(src.stat().st_mtime)
            tf.addfile(ti, io.BytesIO(raw))
    return buf.getvalue()


def run_ssh(remote_cmd: str, *, stdin_bytes: Optional[bytes] = None, timeout_sec: float = 45.0) -> Tuple[int, str, str]:
    ssh_bin = resolve_ssh_binary()
    proc = subprocess.run(
        [ssh_bin, "-o", "BatchMode=yes", "-o", "ConnectTimeout=12", REMOTE_HOST, remote_cmd],
        input=stdin_bytes,
        capture_output=True,
        timeout=timeout_sec,
    )
    return proc.returncode, proc.stdout.decode("utf-8", errors="replace"), proc.stderr.decode("utf-8", errors="replace")


def parse_systemctl_props(raw_text: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for line in raw_text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def fetch_remote_status() -> Dict[str, Any]:
    """Queries user systemd properties, `free -m`, and `directional_shadow_status.json` in 1 lightweight SSH call."""
    cmd = (
        "export XDG_RUNTIME_DIR=/run/user/$(id -u); "
        f"echo '===SHADOW_SHOW==='; "
        f"systemctl --user show {SERVICE_NAME} -p ActiveState,SubState,MainPID,NRestarts,MemoryCurrent,MemoryPeak,MemoryHigh,MemoryMax,MemorySwapCurrent,MemorySwapMax,ExecMainStatus 2>/dev/null || true; "
        f"echo '===HARVESTER_SHOW==='; "
        f"systemctl --user show {LIVE_HARVESTER_SERVICE} -p ActiveState,SubState,MainPID,NRestarts,MemoryCurrent 2>/dev/null || true; "
        "echo '===FREE_MB==='; "
        "free -b; "
        "echo '===STATUS_JSON==='; "
        f"cat {REMOTE_REPO_DIR}/data/directional_alpha/directional_shadow_status.json 2>/dev/null || echo '{{}}'; "
        "echo '===LOG_TAIL==='; "
        f"tail -n 12 {REMOTE_REPO_DIR}/data/directional_alpha/directional_shadow.log 2>/dev/null || true"
    )
    rc, stdout, stderr = run_ssh(cmd, timeout_sec=25.0)
    if rc != 0:
        raise RuntimeError(f"Remote SSH status query failed (rc={rc}): {stderr.strip()}")

    sections: Dict[str, str] = {}
    cur_key = "PRE"
    buf: List[str] = []
    for ln in stdout.splitlines():
        if ln.startswith("===") and ln.endswith("==="):
            sections[cur_key] = "\n".join(buf).strip()
            cur_key = ln.strip("=")
            buf = []
        else:
            buf.append(ln)
    sections[cur_key] = "\n".join(buf).strip()

    sh_props = parse_systemctl_props(sections.get("SHADOW_SHOW", ""))
    hv_props = parse_systemctl_props(sections.get("HARVESTER_SHOW", ""))

    mem_cur_b = int(sh_props.get("MemoryCurrent") or 0) if str(sh_props.get("MemoryCurrent", "")).isdigit() else 0
    mem_peak_b = int(sh_props.get("MemoryPeak") or 0) if str(sh_props.get("MemoryPeak", "")).isdigit() else 0
    swap_cur_b = int(sh_props.get("MemorySwapCurrent") or 0) if str(sh_props.get("MemorySwapCurrent", "")).isdigit() else 0

    host_ram: Dict[str, Any] = {}
    for ln in sections.get("FREE_MB", "").splitlines():
        parts = ln.split()
        if parts and parts[0].startswith("Mem:") and len(parts) >= 7:
            host_ram["mem_total_mib"] = round(int(parts[1]) / (1024 * 1024), 2)
            host_ram["mem_used_mib"] = round(int(parts[2]) / (1024 * 1024), 2)
            host_ram["mem_available_mib"] = round(int(parts[6]) / (1024 * 1024), 2)
        elif parts and parts[0].startswith("Swap:") and len(parts) >= 4:
            host_ram["swap_used_bytes"] = int(parts[2])

    try:
        daemon_json = json.loads(sections.get("STATUS_JSON") or "{}")
    except Exception:
        daemon_json = {}

    return {
        "shadow_service": {
            "unit": SERVICE_NAME,
            "ActiveState": sh_props.get("ActiveState", ""),
            "SubState": sh_props.get("SubState", ""),
            "MainPID": int(sh_props.get("MainPID") or 0),
            "NRestarts": int(sh_props.get("NRestarts") or 0),
            "ExecMainStatus": int(sh_props.get("ExecMainStatus") or 0),
            "MemoryCurrent_bytes": mem_cur_b,
            "MemoryCurrent_mib": round(mem_cur_b / (1024 * 1024), 2),
            "MemoryPeak_mib": round(mem_peak_b / (1024 * 1024), 2),
            "MemorySwapCurrent_bytes": swap_cur_b,
            "MemoryHigh": sh_props.get("MemoryHigh", ""),
            "MemoryMax": sh_props.get("MemoryMax", ""),
            "MemorySwapMax": sh_props.get("MemorySwapMax", ""),
        },
        "live_harvester_service": {
            "unit": LIVE_HARVESTER_SERVICE,
            "ActiveState": hv_props.get("ActiveState", ""),
            "SubState": hv_props.get("SubState", ""),
            "MainPID": int(hv_props.get("MainPID") or 0),
            "NRestarts": int(hv_props.get("NRestarts") or 0),
        },
        "host_memory": host_ram,
        "daemon_status_json": daemon_json,
        "recent_log_lines": sections.get("LOG_TAIL", "").splitlines()[-10:],
    }


def deploy_and_verify(wait_cycles: int = 2, timeout_sec: float = 165.0) -> Dict[str, Any]:
    pre_local = verify_local_isolation_and_gates(normalize_lf=True)
    tar_bytes = build_lf_tarball_bytes(pre_local["upload_files"])

    # 1. Capture pre-deploy `polymarket-live-harvester.service` baseline to prove 0 interference
    before_remote = fetch_remote_status()
    hv_before = before_remote["live_harvester_service"]
    if hv_before["ActiveState"] != "active" or hv_before["MainPID"] <= 0:
        raise RuntimeError(f"Refusing deploy: {LIVE_HARVESTER_SERVICE} is not active beforehand: {hv_before}")

    # 2. Stream LF-clean tarball directly to disk (zero `/tmp` tmpfs usage!) + install user systemd unit
    py_targets = " ".join(f'"{r}"' for r in pre_local["upload_files"] if r.endswith(".py"))
    upload_cmd = (
        f"set -euo pipefail; "
        f"mkdir -p {REMOTE_REPO_DIR}/data/directional_alpha ~/.config/systemd/user; "
        f"tar -xzf - -C {REMOTE_REPO_DIR}; "
        f"cp {REMOTE_REPO_DIR}/systemd/{SERVICE_NAME} ~/.config/systemd/user/{SERVICE_NAME}; "
        # Verify 0 CRLF bytes on installed systemd unit and uploaded daemon script
        f"{REMOTE_PYTHON} -c 'import pathlib, sys; "
        f"p1 = pathlib.Path.home() / \".config/systemd/user/{SERVICE_NAME}\"; "
        f"p2 = pathlib.Path(\"{REMOTE_REPO_DIR}/scripts/directional_alpha/run_directional_shadow_daemon.py\"); "
        f"sys.exit(1 if (b\"\\r\\n\" in p1.read_bytes() or b\"\\r\\n\" in p2.read_bytes()) else 0)'; "
        # Lightweight syntax-only py_compile check (<25 MiB RSS; NEVER pytest/unittest!)
        f"cd {REMOTE_REPO_DIR} && {REMOTE_PYTHON} -m py_compile {py_targets}; "
        # Reload user systemd, enable & restart ONLY `polymarket-directional-alpha-shadow.service`
        f"export XDG_RUNTIME_DIR=/run/user/$(id -u); "
        f"systemctl --user daemon-reload; "
        f"systemctl --user enable {SERVICE_NAME}; "
        f"systemctl --user reset-failed {SERVICE_NAME} 2>/dev/null || true; "
        f"systemctl --user restart {SERVICE_NAME}"
    )
    rc, out, err = run_ssh(upload_cmd, stdin_bytes=tar_bytes, timeout_sec=60.0)
    if rc != 0:
        raise RuntimeError(f"Remote deploy/activation failed (rc={rc}): stdout={out!r} stderr={err!r}")

    # 3. Poll gently until `session_cycles_run >= wait_cycles` (e.g. Cycle 0 + Cycle 1 = ~65s at 60s interval)
    deadline = time.monotonic() + float(timeout_sec)
    final_remote: Dict[str, Any] = {}
    while time.monotonic() < deadline:
        time.sleep(8.0)
        final_remote = fetch_remote_status()
        sh = final_remote["shadow_service"]
        dj = final_remote["daemon_status_json"]
        if sh["ActiveState"] != "active" or sh["NRestarts"] > 0:
            raise RuntimeError(
                f"Shadow daemon unhealthy during verification: {sh} | logs={final_remote['recent_log_lines']}"
            )
        sess_cycles = int(dj.get("session_cycles_run") or 0)
        same_pid = int(dj.get("pid") or -1) == int(sh["MainPID"])
        if same_pid and sess_cycles >= int(wait_cycles):
            break

    sh_final = final_remote["shadow_service"]
    hv_final = final_remote["live_harvester_service"]
    dj_final = final_remote["daemon_status_json"]
    sess_cycles_final = int(dj_final.get("session_cycles_run") or 0)

    invariants = {
        "active_running": sh_final["ActiveState"] == "active" and sh_final["SubState"] == "running",
        "zero_restarts": sh_final["NRestarts"] == 0,
        "memory_under_100_mib": 0 < sh_final["MemoryCurrent_mib"] < 100.0,
        "swap_zero_bytes": sh_final["MemorySwapCurrent_bytes"] == 0 and final_remote["host_memory"].get("swap_used_bytes", 0) == 0,
        "verified_cycles_reached": sess_cycles_final >= int(wait_cycles),
        "harvester_untouched_same_pid": (
            hv_final["ActiveState"] == "active"
            and hv_final["MainPID"] == hv_before["MainPID"]
            and hv_final["NRestarts"] == hv_before["NRestarts"]
        ),
    }
    if not all(invariants.values()):
        raise RuntimeError(f"Post-deploy verification invariant failed: {invariants} | remote={final_remote}")

    return {
        "deployed": True,
        "tarball_size_bytes": len(tar_bytes),
        "local_checks": {
            "upload_file_count": pre_local["upload_file_count"],
            "crlf_bytes_total": pre_local["crlf_bytes_total"],
            "permission_gate_clean": pre_local["permission_gate_clean"],
        },
        "invariants": invariants,
        "harvester_before": hv_before,
        "harvester_after": hv_final,
        "remote": final_remote,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Isolated Deployer for Polymarket Directional Alpha Shadow Daemon")
    grp = ap.add_mutually_exclusive_group()
    grp.add_argument("--check", action="store_true", help="Run local isolation/LF/PermissionGate + remote read-only check")
    grp.add_argument("--dry-run", action="store_true", help="Verify local manifest & build in-memory LF tarball without SSH writes")
    grp.add_argument("--deploy", action="store_true", help="Upload isolated files, activate systemd unit, and verify 2+ cycles")
    grp.add_argument("--status", action="store_true", help="Query live remote systemd + status JSON + harvester health")
    ap.add_argument("--wait-cycles", type=int, default=2, help="Number of live cycles to verify on --deploy (default: 2)")
    args = ap.parse_args(argv)

    if args.status:
        print(json.dumps(fetch_remote_status(), indent=2))
        return 0

    if args.check:
        local_res = verify_local_isolation_and_gates(normalize_lf=True)
        remote_res = fetch_remote_status()
        print(json.dumps({"local": local_res, "remote": remote_res}, indent=2))
        return 0

    if args.deploy:
        res = deploy_and_verify(wait_cycles=max(1, int(args.wait_cycles)))
        print(json.dumps(res, indent=2))
        return 0

    # Default: `--dry-run`
    local_res = verify_local_isolation_and_gates(normalize_lf=True)
    tar_bytes = build_lf_tarball_bytes(local_res["upload_files"])
    local_res["tarball_size_bytes"] = len(tar_bytes)
    print(json.dumps(local_res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
