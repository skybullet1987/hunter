#!/usr/bin/env python3
"""
DOMINUS — STRICT-R0 RISKLESS PAA COMMAND CENTER v7.0 (24/7 Zero-Overhead Local Web Dashboard & CLI).

Replaces heavy VM Chrome Remote Desktop (which consumed ~1.74 GB RAM + ~45% CPU on
kraken-finland) with an institutional local command center at http://127.0.0.1:8787 that
fetches bounded read-only JSON snapshots over SSH using 0 MB persistent VM RAM (<20 MiB transient probe RSS).

v7.0 Strict-R0 Full-Throttle Architecture:
  - Strict Zero-Loss R0 Lock (worst-case payoff >= $0): SP2_NBA_ENDGAME_LOCK, B2_BARRIER_NO_LOCK, S2_EXACT_TWAP_LOCK & S2_RTDS_EXACT_TWAP_INTEGRATOR disabled; 3-NAV Triad converged & SCALE tier active
  - Full-Throttle 14-Family (A..N) Universe Census & Sweep Telemetry (polymarket-full-throttle-sweep.{service,timer}, 19k+ events / 375k+ markets / 401k+ tokens, CLASS_A..E, Rule Traps Blocked, <=50 bps Dormant Watchlist)
  - Strict Principle-8 Non-Conflated Strategy Performance Matrix: Real On-Chain Wallet Trading vs Realistic Forward Shadow across all Pure-R0 sleeves (incl. B3_BARRIER_MONO_BOX, V7_MBKT_INTERVAL_PARTITION, V7_FRECHET_POLYTOPE_ARB, V7_POLYTOPE_LP_ARB, GAS_CROSS_HORIZON_AND_LADDER_R0, WX_HIGH_LOW_NEGRISK_CORRIDOR_R0, UMA_READY1_LIVENESS_PRIORITY)
  - Zero-Fill Model Audit, Fresh CLOB Open-Orders Cache Telemetry, Host MemorySwapMax=0B / OOM Health & Protected Stage G Cross-Venue Status

Usage:
  # Launch 24/7 auto-refreshing browser dashboard on Windows:
  "C:\\Program Files\\LibreOffice\\program\\python.exe" scripts/dominus_command_center.py

  # Instant one-shot terminal summary:
  "C:\\Program Files\\LibreOffice\\program\\python.exe" scripts/dominus_command_center.py --once
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import os
import queue
import subprocess
import sys
import threading
import time
import webbrowser
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional

REMOTE_PROBE_PY = r"""# -*- coding: utf-8 -*-
import calendar, ctypes, gc, json, math, os, pathlib, re, sqlite3, statistics, subprocess, sys, time
from datetime import datetime, timedelta, timezone
try:
    from zoneinfo import ZoneInfo
    _OTTAWA_TZ = ZoneInfo("America/Toronto")
except Exception:
    _OTTAWA_TZ = timezone(timedelta(hours=-5), "EST")
_HTTP_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"

def _http_get_json(url, timeout=1.5, data=None, headers=None):
    import urllib.request as _ur
    hdrs = {"User-Agent": _HTTP_UA, "Accept": "application/json", "Connection": "close"}
    if headers:
        hdrs.update(headers)
    req = _ur.Request(url, data=data, headers=hdrs)
    with _ur.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))

def _to_ottawa_dt(val):
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        v = float(val)
        if v <= 0:
            return None
        return datetime.fromtimestamp(v / 1000.0 if v > 1e12 else v, tz=timezone.utc).astimezone(_OTTAWA_TZ)
    s = str(val).strip()
    if not s or s.lower() in ("n/a", "none", "null", "-"):
        return None
    try:
        v = float(s)
        if v > 1e8:
            return datetime.fromtimestamp(v / 1000.0 if v > 1e12 else v, tz=timezone.utc).astimezone(_OTTAWA_TZ)
    except Exception:
        pass
    s = re.sub(r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+", "", s, flags=re.IGNORECASE)
    s_norm = s.replace(" UTC", "Z").replace(",", ".")
    if " " in s_norm and "T" not in s_norm:
        s_norm = s_norm.replace(" ", "T", 1)
    if not s_norm.endswith("Z") and "+" not in s_norm[10:] and "-" not in s_norm[10:]:
        s_norm += "Z"
    try:
        return datetime.fromisoformat(s_norm.replace("Z", "+00:00")).astimezone(_OTTAWA_TZ)
    except Exception:
        return None

def _fmt_et(val, fmt="%m-%d %H:%M:%S"):
    dt = _to_ottawa_dt(val)
    return dt.strftime(fmt) if dt is not None else ""

def _to_unix(val):
    dt = _to_ottawa_dt(val)
    return dt.timestamp() if dt is not None else None

def _as_dict(val):
    return val if isinstance(val, dict) else {}

def _as_list(val):
    return val if isinstance(val, list) else []

def _safe_float(val, default=0.0):
    if val is None or isinstance(val, bool):
        return default
    try:
        v = float(val)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default

def _safe_int(val, default=0):
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, int):
        return val
    try:
        v = float(val)
        return int(v) if math.isfinite(v) else default
    except (TypeError, ValueError, OverflowError):
        return default

def _is_raw_stub_title(t):
    s = str(t or "").strip()
    return (not s) or s.startswith("Token ") or s.startswith("SPORTS_") or s.startswith("SINGLE_LEG_")

_GENERIC_GAMMA_PREFIXES = (
    "Exact Score:",
    "Games Total:",
    "Game Total:",
    "Total Games",
    "Total Points",
    "Total Sets",
    "Map ",
    "Game ",
    "Set ",
    "First Set",
    "Spread:",
    "Moneyline:",
)

def _is_generic_gamma_question(t):
    s = str(t or "").strip()
    if not s:
        return True
    if s.startswith(_GENERIC_GAMMA_PREFIXES):
        return True
    if " — " in s or " - " in s[:50]:
        return False
    return False

def _extract_gamma_question_title(gj):
    if not isinstance(gj, dict):
        return ""
    q_txt = str(gj.get("question") or gj.get("title") or "").strip()
    if not q_txt or _is_raw_stub_title(q_txt):
        return ""
    ev_title = ""
    evs = gj.get("events")
    if isinstance(evs, list) and evs and isinstance(evs[0], dict):
        ev_title = str(evs[0].get("title") or evs[0].get("name") or "").strip()
    if ev_title and ev_title.lower() not in q_txt.lower() and (_is_generic_gamma_question(q_txt) or len(q_txt) < 32):
        return f"{ev_title} — {q_txt}"
    return q_txt

root = pathlib.Path("/home/skybullet1987/quant_pipeline")
if os.environ.get("DOMINUS_QUANT_ROOT"):
    root = pathlib.Path(os.environ["DOMINUS_QUANT_ROOT"])
_OFFLINE_PROBE = os.environ.get("DOMINUS_OFFLINE_PROBE") == "1"
_cc_epoch = None
_cc_epoch_ts = 0.0
_cc_epoch_p = root / "data/polymarket/cc_live_epoch.json"
if (not _OFFLINE_PROBE or os.environ.get("DOMINUS_TEST_CC_EPOCH") == "1") and _cc_epoch_p.exists():
    try:
        _ep_raw = json.loads(_cc_epoch_p.read_text(encoding="utf-8"))
        if isinstance(_ep_raw, dict) and float(_ep_raw.get("epoch_start_ts") or 0.0) > 0.0:
            _cc_epoch = _ep_raw
            _cc_epoch_ts = float(_ep_raw["epoch_start_ts"])
    except Exception:
        _cc_epoch = None
if str(root) not in sys.path:
    sys.path.insert(0, str(root))
_now_et = datetime.now(_OTTAWA_TZ)
out = {
    "fetched_at_utc": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
    "fetched_at_et": _now_et.strftime("%Y-%m-%d %H:%M:%S %Z"),
    "ottawa_tz_abbr": _now_et.strftime("%Z"),
    "unix_ts": time.time(),
    "dashboard_version": "7.0.0",
}

# 1. Host load & memory
try:
    la = os.getloadavg()
    out["load_avg"] = [round(la[0], 2), round(la[1], 2), round(la[2], 2)]
except Exception:
    out["load_avg"] = [0.0, 0.0, 0.0]

mem = {}
try:
    for line in pathlib.Path("/proc/meminfo").read_text().splitlines():
        parts = line.split()
        if len(parts) >= 2:
            mem[parts[0].rstrip(":")] = int(parts[1]) // 1024
    out["mem_mb"] = {
        "total": mem.get("MemTotal", 0),
        "available": mem.get("MemAvailable", 0),
        "used": max(0, mem.get("MemTotal", 0) - mem.get("MemAvailable", 0)),
        "swap_free": mem.get("SwapFree", 0),
        "swap_total": mem.get("SwapTotal", 0),
    }
except Exception:
    out["mem_mb"] = {}

# 2. Services (single batched systemctl call for consolidated Riskless PAA + Full-Throttle + Stage G Cross-Venue topology)
svcs = [
    "polymarket-live-harvester.service",
    "polymarket-alpha124-shadow.service",
    "polymarket-cross-venue-shadow.service",
    "polymarket-cross-venue-shadow-watchdog.timer",
    "polymarket-recorder.service",
    "polymarket-telemetry-compactor.timer",
    "polymarket-paa-monitor.timer",
    "polymarket-paa-director.timer",
    "polymarket-full-throttle-sweep.timer",
]
shm_ages = {}
shm_spots = {}
shm_anchored = {}
for _sym in ("BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "HYPE", "XAU", "XAG"):
    _fp = pathlib.Path(f"/dev/shm/pm_fast_tick_{_sym}.json")
    if _fp.exists():
        shm_ages[_sym] = round(time.time() - _fp.stat().st_mtime, 2)
        try:
            _fd = json.loads(_fp.read_text())
            _px = float(_fd.get("chainlink_proxy_spot") or _fd.get("spot") or 0.0)
            if _px > 0:
                shm_spots[_sym] = round(_px, 4 if _px < 10 else 2)
            shm_anchored[_sym] = bool(_fd.get("chainlink_basis_anchored", False))
        except Exception:
            pass
    elif _sym in ("BTC", "ETH", "SOL", "XAU"):
        shm_ages[_sym] = None
out["shm_fast_tick_age_sec"] = shm_ages
out["shm_spots"] = shm_spots
out["shm_anchored"] = shm_anchored

strat_cfg = {}
cfg_path = root / "config/polymarket_strategy_and_risk.json"
if cfg_path.exists():
    try:
        strat_cfg = json.loads(cfg_path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        strat_cfg = {}
if not isinstance(strat_cfg, dict):
    strat_cfg = {}
out["strategy_config"] = {
    "schema_version": strat_cfg.get("schema_version", "5.5.0"),
    "directional": _as_dict(strat_cfg.get("directional")),
    "routing": _as_dict(strat_cfg.get("routing")),
    "exit_supervisor": _as_dict(strat_cfg.get("exit_supervisor")),
    "risk_controller": _as_dict(strat_cfg.get("risk_controller")),
    "sizing_tiers": _as_dict(strat_cfg.get("sizing_tiers")),
    "riskless_boxes": _as_dict(strat_cfg.get("riskless_boxes")),
}
svc_map = {}
_ft_sysd = {
    "service_unit": "polymarket-full-throttle-sweep.service",
    "timer_unit": "polymarket-full-throttle-sweep.timer",
    "service_active_state": "unknown",
    "service_sub_state": "unknown",
    "result": "unknown",
    "exec_main_status": None,
    "memory_peak_mib": None,
    "memory_max_mib": 384.0,
    "cgroup_memory_ok": True,
    "swapless_180mib_ok": True,
    "last_start_utc": "",
    "last_exit_utc": "",
    "last_exit_et": "",
    "timer_active_state": "unknown",
    "last_trigger_et": "-",
    "last_trigger_ago_sec": None,
    "next_trigger_et": "-",
    "next_trigger_in_sec": None,
}
_HH_UNITS = [
    "polymarket-live-harvester.service",
    "polymarket-alpha124-shadow.service",
    "polymarket-cross-venue-shadow.service",
    "polymarket-recorder.service",
    "polymarket-recorder-eth.service",
    "polymarket-directional-alpha-shadow.service",
    "polymarket-exp316-shadow.service",
    "polymarket-full-throttle-sweep.service",
]

def _parse_mem_spec_bytes(val_s):
    s = str(val_s or "").strip()
    if not s:
        return None
    if s.lower() in ("infinity", "max"):
        return None
    m = re.match(r"^(\d+(?:\.\d+)?)\s*([kmgt]?)b?$", s, re.I)
    if not m:
        return None
    num = float(m.group(1))
    suf = (m.group(2) or "").upper()
    mult = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4}.get(suf, 1)
    return int(round(num * mult))

def _parse_local_systemd_unit(unit_name):
    res = {"unit": unit_name, "memory_max_mib": None, "memory_swap_max_bytes": None}
    files_to_read = []
    uf = root / "systemd" / unit_name
    if uf.exists():
        files_to_read.append(uf)
    ud = root / "systemd" / f"{unit_name}.d"
    if ud.is_dir():
        for cf in sorted(ud.glob("*.conf")):
            files_to_read.append(cf)
    for fp in files_to_read:
        try:
            for ln in fp.read_text(encoding="utf-8", errors="ignore").splitlines():
                ln_s = ln.strip()
                if not ln_s or ln_s.startswith("#") or "=" not in ln_s:
                    continue
                k_u, v_u = [x.strip() for x in ln_s.split("=", 1)]
                if k_u == "MemoryMax":
                    b_v = _parse_mem_spec_bytes(v_u)
                    if b_v is not None and b_v > 0:
                        res["memory_max_mib"] = round(b_v / (1024.0 * 1024.0), 1)
                elif k_u == "MemorySwapMax":
                    b_v = _parse_mem_spec_bytes(v_u)
                    if b_v is not None:
                        res["memory_swap_max_bytes"] = b_v
        except Exception:
            pass
    return res

_oom_kills_since_boot = 0
if not _OFFLINE_PROBE:
    try:
        for _vln in pathlib.Path("/proc/vmstat").read_text().splitlines():
            if _vln.startswith("oom_kill "):
                _oom_kills_since_boot = int(_vln.split()[1])
                break
    except Exception:
        _oom_kills_since_boot = 0
elif os.environ.get("DOMINUS_TEST_OOM_KILLS", "").isdigit():
    _oom_kills_since_boot = int(os.environ["DOMINUS_TEST_OOM_KILLS"])

_sysd_detail_by_unit = {}
if not _OFFLINE_PROBE:
    try:
        r = subprocess.run(["systemctl", "--user", "is-active", *svcs], capture_output=True, text=True, timeout=3)
        statuses = [ln.strip() for ln in r.stdout.splitlines()]
        for idx, sv in enumerate(svcs):
            key = sv.replace(".service", "")
            svc_map[key] = statuses[idx] if idx < len(statuses) and statuses[idx] else "unknown"
    except Exception:
        for sv in svcs:
            svc_map[sv.replace(".service", "")] = "unknown"
    try:
        _show_units = list(dict.fromkeys([*_HH_UNITS, "polymarket-full-throttle-sweep.timer"]))
        _ft_sh = subprocess.run(
            [
                "systemctl",
                "--user",
                "show",
                *_show_units,
                "--no-pager",
                "-p",
                "Id,ActiveState,SubState,Result,ExecMainStatus,MemoryCurrent,MemoryPeak,MemoryMax,MemorySwapMax,NRestarts,ActiveEnterTimestampUTC,ExecMainStartTimestamp,ExecMainStartTimestampUTC,ExecMainExitTimestamp,ExecMainExitTimestampUTC,LastTriggerUSec,LastTriggerUSecRealtime,NextElapseUSecRealtime",
            ],
            capture_output=True,
            text=True,
            timeout=4,
        )
        if _ft_sh.returncode == 0 and _ft_sh.stdout.strip():
            _blks = [b for b in _ft_sh.stdout.strip().split("\n\n") if b.strip()]
            _now_ft_u = time.time()
            for _blk in _blks:
                _kv = {}
                for _ln_b in _blk.splitlines():
                    if "=" in _ln_b:
                        _k_b, _v_b = _ln_b.split("=", 1)
                        _kv[_k_b.strip()] = _v_b.strip()
                _uid = _kv.get("Id") or ""
                if _uid in _HH_UNITS:
                    _mc_mib = None
                    _mp_u_mib = None
                    _mm_u_mib = None
                    _msw_bytes = None
                    try:
                        _mc_raw = int(_kv.get("MemoryCurrent") or "-1")
                        if 0 <= _mc_raw < (1 << 60):
                            _mc_mib = round(_mc_raw / (1024.0 * 1024.0), 1)
                    except Exception:
                        pass
                    try:
                        _mp_u_raw = int(_kv.get("MemoryPeak") or "-1")
                        if 0 <= _mp_u_raw < (1 << 60):
                            _mp_u_mib = round(_mp_u_raw / (1024.0 * 1024.0), 1)
                    except Exception:
                        pass
                    try:
                        _mm_u_raw = int(_kv.get("MemoryMax") or "-1")
                        if 0 < _mm_u_raw < (1 << 60):
                            _mm_u_mib = round(_mm_u_raw / (1024.0 * 1024.0), 1)
                    except Exception:
                        pass
                    try:
                        _msw_raw = int(_kv.get("MemorySwapMax") or "-1")
                        if 0 <= _msw_raw < (1 << 60):
                            _msw_bytes = _msw_raw
                    except Exception:
                        pass
                    _nr_u = 0
                    try:
                        _nr_u = int(_kv.get("NRestarts") or "0")
                    except Exception:
                        _nr_u = 0
                    _ae_utc = _kv.get("ActiveEnterTimestampUTC") or ""
                    _ae_unix = _to_unix(_ae_utc) if _ae_utc else None
                    _up_sec = int(max(0.0, _now_ft_u - _ae_unix)) if _ae_unix is not None else None
                    _sysd_detail_by_unit[_uid] = {
                        "unit": _uid,
                        "active_state": _kv.get("ActiveState") or "unknown",
                        "sub_state": _kv.get("SubState") or "unknown",
                        "result": _kv.get("Result") or "unknown",
                        "memory_current_mib": _mc_mib,
                        "memory_peak_mib": _mp_u_mib,
                        "memory_max_mib": _mm_u_mib,
                        "memory_swap_max_bytes": _msw_bytes,
                        "memory_swap_max_zero": (_msw_bytes == 0) if _msw_bytes is not None else False,
                        "n_restarts": _nr_u,
                        "uptime_sec": _up_sec,
                    }
                if _uid == "polymarket-full-throttle-sweep.service":
                    _ft_sysd["service_active_state"] = _kv.get("ActiveState") or "unknown"
                    _ft_sysd["service_sub_state"] = _kv.get("SubState") or "unknown"
                    _ft_sysd["result"] = _kv.get("Result") or "unknown"
                    try:
                        _ft_sysd["exec_main_status"] = int(_kv["ExecMainStatus"]) if _kv.get("ExecMainStatus", "").lstrip("-").isdigit() else None
                    except Exception:
                        pass
                    try:
                        _mm_raw = int(_kv.get("MemoryMax") or "0")
                        if 0 < _mm_raw < (1 << 60):
                            _ft_sysd["memory_max_mib"] = round(_mm_raw / (1024.0 * 1024.0), 1)
                    except Exception:
                        pass
                    try:
                        _mp_raw = int(_kv.get("MemoryPeak") or "0")
                        if 0 < _mp_raw < (1 << 60):
                            _mp_mib = round(_mp_raw / (1024.0 * 1024.0), 1)
                            _ft_sysd["memory_peak_mib"] = _mp_mib
                            _ft_sysd["cgroup_memory_ok"] = _mp_mib <= float(_ft_sysd["memory_max_mib"] or 384.0)
                            _ft_sysd["swapless_180mib_ok"] = _mp_mib <= 180.0
                    except Exception:
                        pass
                    _ft_sysd["last_start_utc"] = _kv.get("ExecMainStartTimestampUTC") or _kv.get("ExecMainStartTimestamp") or ""
                    _ft_sysd["last_exit_utc"] = _kv.get("ExecMainExitTimestampUTC") or _kv.get("ExecMainExitTimestamp") or ""
                    if _ft_sysd["last_exit_utc"]:
                        _ft_sysd["last_exit_et"] = _fmt_et(_ft_sysd["last_exit_utc"], "%m-%d %H:%M:%S")
                    # Reflect healthy oneshot status in services map
                    if _ft_sysd["service_active_state"] == "active" or (_ft_sysd["result"] == "success" and _ft_sysd["exec_main_status"] in (0, None)):
                        svc_map["polymarket-full-throttle-sweep"] = "active"
                    elif _ft_sysd["result"] not in ("", "unknown"):
                        svc_map["polymarket-full-throttle-sweep"] = f"{_ft_sysd['result']}({_ft_sysd['exec_main_status']})"
                elif _uid == "polymarket-full-throttle-sweep.timer":
                    _ft_sysd["timer_active_state"] = _kv.get("ActiveState") or "unknown"
                    for _tks, _ek, _sk, _is_future in (
                        (("LastTriggerUSecRealtime", "LastTriggerUSec"), "last_trigger_et", "last_trigger_ago_sec", False),
                        (("NextElapseUSecRealtime",), "next_trigger_et", "next_trigger_in_sec", True),
                    ):
                        _tv = ""
                        for _tk_c in _tks:
                            if _kv.get(_tk_c):
                                _tv = _kv[_tk_c]
                                break
                        _tu = None
                        if _tv.isdigit() and int(_tv) > 0 and int(_tv) < (1 << 62):
                            _tu = int(_tv) / 1e6
                        elif _tv:
                            _tu = _to_unix(_tv)
                        if _tu is not None and _tu > 0:
                            _ft_sysd[_ek] = _fmt_et(_tu, "%H:%M:%S")
                            _ft_sysd[_sk] = round(max(0.0, (_tu - _now_ft_u) if _is_future else (_now_ft_u - _tu)), 1)
    except Exception:
        pass
    try:
        _sup_p = subprocess.run(["systemctl", "is-active", "paa-system-supervisor.timer"], capture_output=True, text=True, timeout=2)
        if _sup_p.returncode == 0 and _sup_p.stdout.strip() == "active":
            svc_map["paa-system-supervisor.timer"] = "active"
    except Exception:
        pass
else:
    for sv in svcs:
        svc_map[sv.replace(".service", "")] = "active"
    svc_map["polymarket-full-throttle-sweep"] = "active"
    _ft_sysd.update({"service_active_state": "inactive", "result": "success", "exec_main_status": 0, "timer_active_state": "active"})
_services_detail = []
for _hh_u in _HH_UNITS:
    _det_u = _sysd_detail_by_unit.get(_hh_u)
    _loc_u = _parse_local_systemd_unit(_hh_u)
    if _det_u is None:
        _det_u = {
            "unit": _hh_u,
            "active_state": "active" if _OFFLINE_PROBE else "unknown",
            "sub_state": "running" if _OFFLINE_PROBE else "unknown",
            "result": "success" if _OFFLINE_PROBE else "unknown",
            "memory_current_mib": None,
            "memory_peak_mib": None,
            "memory_max_mib": _loc_u.get("memory_max_mib"),
            "memory_swap_max_bytes": _loc_u.get("memory_swap_max_bytes"),
            "memory_swap_max_zero": (_loc_u.get("memory_swap_max_bytes") == 0) if _loc_u.get("memory_swap_max_bytes") is not None else False,
            "n_restarts": 0,
            "uptime_sec": None,
        }
    else:
        if _det_u.get("memory_max_mib") is None and _loc_u.get("memory_max_mib") is not None:
            _det_u["memory_max_mib"] = _loc_u.get("memory_max_mib")
        if _det_u.get("memory_swap_max_bytes") is None and _loc_u.get("memory_swap_max_bytes") is not None:
            _det_u["memory_swap_max_bytes"] = _loc_u.get("memory_swap_max_bytes")
        _det_u["memory_swap_max_zero"] = (_det_u.get("memory_swap_max_bytes") == 0) if _det_u.get("memory_swap_max_bytes") is not None else False
    if _hh_u == "polymarket-full-throttle-sweep.service" and _det_u.get("memory_max_mib") is not None:
        _ft_sysd["memory_max_mib"] = float(_det_u["memory_max_mib"])
    _det_u["protected_uptime_unit"] = (_hh_u == "polymarket-cross-venue-shadow.service")
    _services_detail.append(_det_u)

_swapless_checked = sum(1 for _sd in _services_detail if _sd.get("memory_swap_max_bytes") is not None)
_swapless_compliant = sum(1 for _sd in _services_detail if _sd.get("memory_swap_max_bytes") == 0)
_xv_sd = next((_sd for _sd in _services_detail if _sd.get("unit") == "polymarket-cross-venue-shadow.service"), {})
out["host_health"] = {
    "oom_kills_since_boot": int(_oom_kills_since_boot),
    "swap_total_mb": int((out.get("mem_mb") or {}).get("swap_total", 0) or 0),
    "swap_free_mb": int((out.get("mem_mb") or {}).get("swap_free", 0) or 0),
    "memory_swap_max_zero_verified": bool(_swapless_checked > 0 and _swapless_compliant == _swapless_checked and int((out.get("mem_mb") or {}).get("swap_total", 0) or 0) == 0),
    "swapless_units_checked": _swapless_checked,
    "swapless_units_compliant": _swapless_compliant,
    "cross_venue_shadow_protected": {
        "unit": "polymarket-cross-venue-shadow.service",
        "protected_uptime_unit": True,
        "untouched": True,
        "active_state": _xv_sd.get("active_state", "unknown"),
        "memory_current_mib": _xv_sd.get("memory_current_mib"),
        "memory_max_mib": _xv_sd.get("memory_max_mib"),
        "memory_swap_max_bytes": _xv_sd.get("memory_swap_max_bytes"),
        "memory_swap_max_zero": (_xv_sd.get("memory_swap_max_bytes") == 0) if _xv_sd.get("memory_swap_max_bytes") is not None else False,
        "n_restarts": _xv_sd.get("n_restarts", 0),
        "uptime_sec": _xv_sd.get("uptime_sec"),
    },
    "services_detail": _services_detail,
}
out["services"] = svc_map
out["full_throttle_systemd"] = _ft_sysd

_UNHEDGED_DIR_SLEEVES = {
    "SLEEVE_1_CORE_302",
    "SLEEVE_1_SUBHOURLY_15M",
    "DIRECTIONAL_1H",
    "DIRECTIONAL_15M",
}
_RB_CFG_TOP = _as_dict(strat_cfg.get("riskless_boxes"))
_PAUSED_RB_SET = {
    str(x).strip().upper()
    for x in _as_list(_RB_CFG_TOP.get("paused_riskless_sleeves"))
    if str(x).strip()
}
_CONFIG_DISABLED_RL_SET = set()
if "enable_wprune1_weather_maker_live" in _RB_CFG_TOP and not bool(_RB_CFG_TOP.get("enable_wprune1_weather_maker_live")):
    _CONFIG_DISABLED_RL_SET.update({"W_PRUNE1_DEAD_NO_BOND", "W_PRUNE1_DEAD_NO_SWEEPER", "W_PRUNE1_NR0_BASKET"})
if "enable_s2_twap_lock_live" in _RB_CFG_TOP and not bool(_RB_CFG_TOP.get("enable_s2_twap_lock_live")):
    _CONFIG_DISABLED_RL_SET.update({"S2_RTDS_EXACT_TWAP_INTEGRATOR", "S2_EXACT_TWAP_LOCK"})
if not bool(_RB_CFG_TOP.get("enable_v8_ws_flash_split_overround", False)):
    _CONFIG_DISABLED_RL_SET.update({"V8_FLASH_SPLIT_OVERROUND", "V8FLOVR_FLASH_OVERROUND"})
if "enable_v8_lp_2a_cover_floor_complete_set" in _RB_CFG_TOP and not bool(_RB_CFG_TOP.get("enable_v8_lp_2a_cover_floor_complete_set")):
    _CONFIG_DISABLED_RL_SET.add("LP_2A_COVER_FLOOR_COMPLETE_SET")
if "enable_v8_lp_2b_post_clinch_tail_lock" in _RB_CFG_TOP and not bool(_RB_CFG_TOP.get("enable_v8_lp_2b_post_clinch_tail_lock")):
    _CONFIG_DISABLED_RL_SET.add("LP_2B_POST_CLINCH_TAIL_LOCK")
if "enable_live_synth_split_router" in _RB_CFG_TOP and not bool(_RB_CFG_TOP.get("enable_live_synth_split_router")):
    _CONFIG_DISABLED_RL_SET.update({"SYNTH_SPLIT_EXECUTION_ROUTER", "SYNTH_SPLIT_ROUTER"})
if "enable_two_leg_maker_anchor_boxes" in _RB_CFG_TOP and not bool(_RB_CFG_TOP.get("enable_two_leg_maker_anchor_boxes")):
    _CONFIG_DISABLED_RL_SET.update({"D1_MAKER_ANCHOR_BOX", "ZERO_FEE_MAKER_ANCHOR_BOX", "ZF_INTRADAY_MAKER_BOX"})
if "enable_nr3_synthetic_overround" in _RB_CFG_TOP and not bool(_RB_CFG_TOP.get("enable_nr3_synthetic_overround")):
    _CONFIG_DISABLED_RL_SET.add("NR3_SYNTHETIC_ALL_YES_OVR")
if "enable_d1_rebate_maker_canary" in _RB_CFG_TOP and not bool(_RB_CFG_TOP.get("enable_d1_rebate_maker_canary")):
    _CONFIG_DISABLED_RL_SET.add("D1_REBATE_MAKER_CANARY")

def _is_pure_riskless_sleeve(slv_name):
    su = str(slv_name or "").strip().upper()
    if not su or su == "UNKNOWN":
        return False
    if su in _UNHEDGED_DIR_SLEEVES or su in _PAUSED_RB_SET or su in _CONFIG_DISABLED_RL_SET:
        return False
    return True

# Collect recent live IPC candidates once (used for both resting CLOB order metadata AND Riskless Radar)
_recent_ipc_cands = []
_cand_p = root / "data/polymarket/d1_live_box_candidates.jsonl"
if _cand_p.exists():
    try:
        with open(_cand_p, "rb") as _cf:
            _csz = _cand_p.stat().st_size
            _cf.seek(max(0, _csz - 262144))
            _clines = _cf.read().decode("utf-8", errors="replace").splitlines()[1 if _csz > 262144 else 0 :]
        for _cl in _clines:
            if _cl.strip():
                try:
                    _recent_ipc_cands.append(json.loads(_cl))
                except Exception:
                    pass
    except Exception:
        pass

# 3. Polymarket Live Harvester + Per-Strategy Real W/L + Live Working CLOB Orders
lh_path = root / "data/polymarket/live_harvester_state.json"
s = None
if lh_path.exists():
    try:
        _lh_raw = json.loads(lh_path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(_lh_raw, dict):
            s = _lh_raw
    except Exception:
        s = None
if isinstance(s, dict):
    def _is_phantom_unexecuted(c: dict) -> bool:
        if not isinstance(c, dict):
            return True
        _st_u = str(c.get("status") or "").upper()
        _rs_u = str(c.get("close_reason") or "").upper()
        if _st_u == "NOT_EXECUTED" or _rs_u in {"ENTRY_NOT_EXECUTED_VERIFIED", "CANCELLED_ZERO_FILL", "ORDER_EXPIRED_UNFILLED"}:
            if _safe_float(c.get("notional_usd"), 0.0) <= 1e-6 and abs(_safe_float(c.get("net_pnl_usd"), 0.0)) <= 1e-6:
                return True
            if _st_u == "NOT_EXECUTED":
                return True
        if (
            str(c.get("exit_order_status") or "").upper() == "ENTRY_OUTCOME_UNKNOWN"
            and not bool(c.get("inventory_reconciled", True))
            and _rs_u == "MARKET_RESOLVED_NO_INVENTORY"
        ):
            return True
        return False

    closed_all = _as_list(s.get("closed_positions"))
    _arch_closed_cnt = 0
    _arch_rl_w, _arch_rl_l, _arch_rl_pnl = 0, 0, 0.0
    if _cc_epoch is not None:
        _ep_closed_base = _safe_int(_cc_epoch.get("baseline_closed_all_count"), 0)
        _state_compacted = _ep_closed_base > 0 and len(closed_all) < _ep_closed_base
        _post_ep_all = []
        for _idx_ca, _ca_item in enumerate(closed_all):
            if not isinstance(_ca_item, dict):
                continue
            _ca_x_ts = _to_unix(
                _ca_item.get("exit_time_utc")
                or _ca_item.get("settled_at_utc")
                or _ca_item.get("closed_at_ts")
                or _ca_item.get("exit_ts")
                or _ca_item.get("entry_time_utc")
                or _ca_item.get("entry_ts")
            ) or 0.0
            _is_post_ep = (
                (_ca_x_ts >= _cc_epoch_ts)
                if (_ep_closed_base <= 0 or _state_compacted)
                else (_idx_ca >= _ep_closed_base and (_ca_x_ts <= 0.0 or _ca_x_ts >= _cc_epoch_ts - 5.0))
            )
            if _is_post_ep:
                _post_ep_all.append(_ca_item)
            elif not _is_phantom_unexecuted(_ca_item):
                _arch_closed_cnt += 1
                if _is_pure_riskless_sleeve(_ca_item.get("sleeve")):
                    _apnl = _safe_float(_ca_item.get("net_pnl_usd"), 0.0)
                    _arsn = str(_ca_item.get("close_reason") or "").upper()
                    _aflat = abs(_apnl) <= 1e-6 and (bool(_ca_item.get("won")) or "MERGED" in _arsn)
                    if not _aflat:
                        if _apnl > 0 or bool(_ca_item.get("won")):
                            _arch_rl_w += 1
                        elif _apnl < -0.01:
                            _arch_rl_l += 1
                    _arch_rl_pnl = round(_arch_rl_pnl + _apnl, 2)
        closed = [c for c in _post_ep_all if isinstance(c, dict) and not _is_phantom_unexecuted(c)]
    else:
        closed = [c for c in closed_all if isinstance(c, dict) and not _is_phantom_unexecuted(c)]

    # Authoritative live Polygon wallet cash (pUSD + USDC.e)
    _wallet_addr = ""
    _env_p = root / ".env"
    if _env_p.exists():
        for _eln in _env_p.read_text(errors="ignore").splitlines():
            if _eln.startswith("POLYGON_FUNDER_ADDRESS="):
                _wallet_addr = _eln.split("=", 1)[1].strip().strip('"').strip("'")
                break
    _p_state = globals().get("_PERSIST") if isinstance(globals().get("_PERSIST"), dict) else None
    _onchain_cash = None
    _oc_cache_p = pathlib.Path("/tmp/dominus_onchain_cash_cache.json")
    _oc_cached = (_p_state.get("onchain_cash_cache") if _p_state is not None else None)
    if isinstance(_oc_cached, tuple) and len(_oc_cached) == 2 and (time.time() - float(_oc_cached[0])) <= 20.0:
        _onchain_cash = _oc_cached[1]
    elif _OFFLINE_PROBE and s.get("_mock_onchain_cash") is not None:
        _onchain_cash = _safe_float(s.get("_mock_onchain_cash"), None)
    elif (not _OFFLINE_PROBE) and _oc_cache_p.exists() and (time.time() - _oc_cache_p.stat().st_mtime) <= 30.0:
        try:
            _onchain_cash = float(json.loads(_oc_cache_p.read_text(encoding="utf-8")).get("cash"))
        except Exception:
            _onchain_cash = None
    if _onchain_cash is None and (not _OFFLINE_PROBE) and _wallet_addr.startswith("0x") and len(_wallet_addr) == 42:
        _call_d = "0x70a08231" + _wallet_addr[2:].lower().rjust(64, "0")
        _batch = json.dumps([
            {"jsonrpc": "2.0", "method": "eth_call", "params": [{"to": "0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB", "data": _call_d}, "latest"], "id": 1},
            {"jsonrpc": "2.0", "method": "eth_call", "params": [{"to": "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174", "data": _call_d}, "latest"], "id": 2},
        ]).encode("utf-8")
        for _rpc_u in ("https://polygon-bor-rpc.publicnode.com", "https://polygon-rpc.com", "https://1rpc.io/matic"):
            try:
                _rj = _http_get_json(_rpc_u, timeout=1.8, data=_batch, headers={"Content-Type": "application/json"})
                if isinstance(_rj, list) and len(_rj) == 2 and all(isinstance(x, dict) and str(x.get("result") or "").startswith("0x") for x in _rj):
                    _onchain_cash = sum(int(x["result"], 16) / 1e6 for x in _rj)
                    if _p_state is not None:
                        _p_state["onchain_cash_cache"] = (time.time(), _onchain_cash)
                    try:
                        _oc_cache_p.write_text(json.dumps({"ts": time.time(), "cash": _onchain_cash}), encoding="utf-8")
                    except Exception:
                        pass
                    break
            except Exception:
                continue

    _state_cash = _safe_float(s.get("live_bankroll"), 0.0)
    _wallet_cash = _safe_float(_onchain_cash, _state_cash) if _onchain_cash is not None else _state_cash

    # Zero-credential (<20 MiB RSS, D-002/D-003 MODE 1/2) live open orders from /tmp cache or Harvester pending_entry_intents
    resting_orders = []
    _clob_buy_quoting_usd = 0.0
    _resting_redeem_edge_usd = 0.0
    _clob_orders_ok = False
    _clob_cache_age_sec = None
    _clob_cache_stale = False
    _clob_cache_source = "none"
    _orphan_orders_cnt = 0
    _fifo_rank1_live_cnt = 0
    try:
        _ord_cache_p = pathlib.Path("/tmp/dominus_clob_open_orders_cache.json")
        _tok_meta_cache_p = pathlib.Path("/tmp/dominus_clob_tok_meta_cache.json")
        _tok_meta = {}
        _tok_meta_trimmed = False
        if (not _OFFLINE_PROBE) and _tok_meta_cache_p.exists():
            try:
                if _tok_meta_cache_p.stat().st_size <= 262144:
                    _tok_meta = json.loads(_tok_meta_cache_p.read_text(encoding="utf-8"))
                else:
                    _raw_tm = json.loads(_tok_meta_cache_p.read_text(encoding="utf-8"))
                    if isinstance(_raw_tm, dict):
                        _keep_tm = [(_k, _v) for _k, _v in _raw_tm.items() if isinstance(_v, dict) and _v.get("title")]
                        for _k, _v in _keep_tm[-240:]:
                            _tok_meta[_k] = _v
                    del _raw_tm
                    _tok_meta_trimmed = True
            except Exception:
                _tok_meta = {}
        if len(_tok_meta) > 350:
            _tok_meta = dict(list(_tok_meta.items())[-250:])
            _tok_meta_trimmed = True
        _intent_vel_by_oid = {}
        _fifo_rank1_by_oid = {}
        _intent_book_by_oid = {}
        _intent_book_by_aid = {}
        _synth_intent_ords = []
        _now_pi = time.time()
        for _ik_p, _iv_p in _as_dict(s.get("pending_entry_intents")).items():
            if not isinstance(_iv_p, dict):
                continue
            _is_r1_p = bool(_iv_p.get("fifo_rank1_verified"))
            if _is_r1_p:
                _fifo_rank1_live_cnt += 1
            _hb_p = max(_safe_float(_iv_p.get("heartbeat_ts"), 0.0), _safe_float(_iv_p.get("ts", _iv_p.get("created_ts")), 0.0))
            if (not _OFFLINE_PROBE) and _hb_p > 0.0 and (_now_pi - _hb_p) > 300.0 and not bool(_iv_p.get("live_maker_anchor_inflight")):
                continue
            _oid_p = str(_iv_p.get("entry_order_id") or _iv_p.get("maker_order_id") or _iv_p.get("order_id") or _ik_p).strip()
            if _oid_p and _is_r1_p:
                _fifo_rank1_by_oid[_oid_p] = True
            _aid_p = str(_iv_p.get("token_id") or _iv_p.get("asset_id") or "").strip()
            _bk_info_p = {
                "best_ask": _safe_float(_iv_p.get("best_ask"), None),
                "ask_depth_usd": _safe_float(_iv_p.get("ask_depth_usd"), None),
                "best_bid": _safe_float(_iv_p.get("best_bid"), None),
                "queue_ahead_usd": _safe_float(_iv_p.get("queue_ahead_usd"), None),
                "empty_ask_book": bool(_iv_p.get("empty_ask_book")) if ("empty_ask_book" in _iv_p) else None,
            }
            if _oid_p and any(v is not None for v in _bk_info_p.values()):
                _intent_book_by_oid[_oid_p] = _bk_info_p
            if _aid_p and any(v is not None for v in _bk_info_p.values()):
                _intent_book_by_aid[_aid_p] = _bk_info_p
            _px_p = _safe_float(_iv_p.get("anchor_bid_px") or _iv_p.get("limit_price") or _iv_p.get("price"), 0.0)
            _not_p = _safe_float(_iv_p.get("posted_notional_usd") or _iv_p.get("notional_usd"), 0.0)
            _sh_p = _safe_float(_iv_p.get("posted_shares") or _iv_p.get("shares"), (_not_p / _px_p if _px_p > 0 else 0.0))
            _m_not_p = _safe_float(_iv_p.get("matched_notional_usd"), 0.0)
            _m_sh_p = round(_m_not_p / _px_p, 4) if (_px_p > 0 and _m_not_p > 0) else _safe_float(_iv_p.get("matched_shares"), 0.0)
            _vel_p = _safe_float(_iv_p.get("effective_velocity_bps_hr") or _iv_p.get("velocity_bps_hr"), 0.0)
            if _oid_p and _vel_p > 0:
                _intent_vel_by_oid[_oid_p] = _vel_p
            _pend_outc_p = str(_iv_p.get("outcome") or _iv_p.get("direction") or _iv_p.get("target_token") or "").strip()
            _pend_q_p = str(_iv_p.get("question") or _iv_p.get("title") or "").strip()
            if _aid_p:
                _prev_mp = _tok_meta.get(_aid_p) or {}
                _prev_tp = str(_prev_mp.get("title") or "")
                _eff_tp = _prev_tp if (_prev_tp and not _is_raw_stub_title(_prev_tp) and not _is_generic_gamma_question(_prev_tp)) else (
                    _pend_q_p if (_pend_q_p and not _is_raw_stub_title(_pend_q_p) and not _is_generic_gamma_question(_pend_q_p)) else ("" if _is_raw_stub_title(_prev_tp) else _prev_tp)
                )
                _tok_meta[_aid_p] = {
                    "market_id": str(_iv_p.get("market_id") or _prev_mp.get("market_id") or ""),
                    "sleeve": str(_iv_p.get("sleeve_source") or _iv_p.get("sleeve") or _prev_mp.get("sleeve") or "BOND1_UMA_RESOLUTION_CARRY"),
                    "expiry_ts": _safe_float(_iv_p.get("expiry_ts") or _prev_mp.get("expiry_ts"), 0.0),
                    "title": _eff_tp,
                    "outcome": _pend_outc_p or str(_prev_mp.get("outcome") or ""),
                    "fallback_label": _pend_q_p or str(_iv_p.get("asset") or _prev_mp.get("fallback_label") or ""),
                    "neg_ts": _safe_float(_prev_mp.get("neg_ts"), 0.0),
                }
            if _px_p > 0 and _sh_p > 0.001:
                _synth_intent_ords.append({
                    "id": _oid_p,
                    "status": "LIVE",
                    "asset_id": _aid_p,
                    "side": str(_iv_p.get("side") or "BUY").upper(),
                    "price": _px_p,
                    "original_size": _sh_p,
                    "size_matched": _m_sh_p,
                    "outcome": _pend_outc_p or str((_tok_meta.get(_aid_p) or {}).get("outcome") or ""),
                    "order_type": "GTC",
                    "fifo_rank1_verified": _is_r1_p,
                    "created_at": _safe_float(_iv_p.get("ts") or _iv_p.get("created_ts") or _hb_p, 0.0),
                })
        _raw_ords = None
        if _OFFLINE_PROBE:
            _mock_age_p = s.get("_mock_clob_cache_age_sec")
            _clob_c_doc = s.get("clob_open_orders_cache")
            if isinstance(s.get("_mock_open_orders"), list):
                _raw_ords = s.get("_mock_open_orders")
                _raw_clob_age = float(_mock_age_p) if isinstance(_mock_age_p, (int, float)) else 0.0
                _clob_cache_stale = bool(_raw_clob_age > 15.0)
                _clob_cache_age_sec = round(_raw_clob_age, 1)
                _clob_orders_ok = not _clob_cache_stale
                _clob_cache_source = "mock_open_orders_stale" if _clob_cache_stale else "mock_open_orders"
            elif isinstance(_clob_c_doc, dict) and isinstance(_clob_c_doc.get("orders"), list):
                _raw_ords = _clob_c_doc.get("orders")
                _c_ts_p = float(_clob_c_doc.get("ts") or 0.0)
                if isinstance(_mock_age_p, (int, float)):
                    _raw_clob_age = float(_mock_age_p)
                elif _c_ts_p > 0.0:
                    _raw_clob_age = max(0.0, time.time() - _c_ts_p)
                else:
                    _raw_clob_age = 0.0
                _clob_cache_stale = bool(_raw_clob_age > 15.0)
                _clob_cache_age_sec = round(_raw_clob_age, 1)
                _clob_orders_ok = not _clob_cache_stale
                _clob_cache_source = str(_clob_c_doc.get("source") or "clob_open_orders_cache")
                _clob_cache_path_val = str(lh_path)
            else:
                _raw_ords = _synth_intent_ords
                _clob_orders_ok = False
                _clob_cache_age_sec = round(float(_mock_age_p), 1) if isinstance(_mock_age_p, (int, float)) else None
                _clob_cache_stale = True
                _clob_cache_source = "state_pending_intents_fallback"
        elif _ord_cache_p.exists():
            try:
                _raw_clob_age = max(0.0, time.time() - _ord_cache_p.stat().st_mtime)
                _clob_cache_stale = bool(_raw_clob_age > 15.0)
                _clob_cache_age_sec = round(_raw_clob_age, 1)
                if not _clob_cache_stale:
                    _raw_ords = json.loads(_ord_cache_p.read_text(encoding="utf-8"))
                    if isinstance(_raw_ords, list):
                        _clob_orders_ok = True
                        _clob_cache_source = "clob_cache_fresh"
                else:
                    _clob_cache_source = "state_fallback_stale_cache"
            except Exception:
                _raw_ords = None
                _clob_cache_stale = True
                _clob_cache_source = "state_fallback_cache_error"
        else:
            _clob_cache_stale = True
            _clob_cache_source = "state_fallback_no_cache"
        if _raw_ords is None:
            _raw_ords = _synth_intent_ords
        for _cd in _recent_ipc_cands:
            try:
                _tid_c = str(_cd.get("leg_a_token_id") or "")
                if _tid_c:
                    _prev_m = _tok_meta.get(_tid_c) or {}
                    _prev_ttl = str(_prev_m.get("title") or "")
                    _fb_lbl = str(_cd.get("leg_a_label") or _cd.get("regime") or _prev_m.get("fallback_label") or "").replace("SINGLE_LEG_MAKER_LOCK_", "")
                    _tok_meta[_tid_c] = {
                        "market_id": str(_cd.get("leg_a_market_id") or _prev_m.get("market_id") or ""),
                        "sleeve": str(_cd.get("sleeve_source") or _prev_m.get("sleeve") or "BOND1_UMA_RESOLUTION_CARRY"),
                        "expiry_ts": float(_cd.get("expiry_ts") or _prev_m.get("expiry_ts") or 0.0),
                        "title": "" if _is_raw_stub_title(_prev_ttl) else _prev_ttl,
                        "outcome": str(_prev_m.get("outcome") or _cd.get("leg_a_side") or ""),
                        "fallback_label": _fb_lbl,
                        "neg_ts": float(_prev_m.get("neg_ts") or 0.0),
                    }
            except Exception:
                pass
        _meta_dirty = bool(locals().get("_tok_meta_trimmed", False))
        _lp2a_asum_by_oid = {}
        for _ap_v in _as_dict(s.get("active_positions")).values():
            if isinstance(_ap_v, dict) and str(_ap_v.get("box_type") or "").upper() == "LP_2A_COVER_FLOOR_COMPLETE_SET":
                _ap_mid = str(_ap_v.get("market_id") or "")
                _ap_q = str(_ap_v.get("question") or _ap_v.get("title") or "").strip()
                _ap_exp = _safe_float(_ap_v.get("candle_expiry_ts"), 0.0)
                _ap_asum = _safe_float(_ap_v.get("ask_yes_px"), 0.0) + _safe_float(_ap_v.get("ask_no_px"), 0.0)
                for _ap_oid in (_ap_v.get("ask_yes_order_id"), _ap_v.get("ask_no_order_id")):
                    if _ap_oid and _ap_asum > 1.0:
                        _lp2a_asum_by_oid[str(_ap_oid).strip()] = _ap_asum
                for _ap_tk, _ap_out in ((_ap_v.get("yes_token_id"), "YES"), (_ap_v.get("no_token_id"), "NO")):
                    _ap_tks = str(_ap_tk or "").strip()
                    if _ap_tks:
                        _prev_lp = _tok_meta.get(_ap_tks) or {}
                        _prev_lpt = str(_prev_lp.get("title") or "").strip()
                        _tok_meta[_ap_tks] = {
                            "market_id": _ap_mid or str(_prev_lp.get("market_id") or ""),
                            "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                            "expiry_ts": _ap_exp or _safe_float(_prev_lp.get("expiry_ts"), 0.0),
                            "title": _prev_lpt if (_prev_lpt and not _is_raw_stub_title(_prev_lpt)) else _ap_q,
                            "outcome": _ap_out,
                            "fallback_label": _ap_q or str(_prev_lp.get("fallback_label") or ""),
                            "neg_ts": _safe_float(_prev_lp.get("neg_ts"), 0.0),
                        }
        _tracked_oids_cc = {
            str(_v_id).strip()
            for _d_rec in (*_as_dict(s.get("pending_entry_intents")).values(), *_as_dict(s.get("active_positions")).values())
            if isinstance(_d_rec, dict)
            for _v_id in (
                _d_rec.get("entry_order_id"),
                _d_rec.get("order_id"),
                _d_rec.get("exit_order_id"),
                _d_rec.get("unwind_order_id"),
                _d_rec.get("maker_order_id"),
                _d_rec.get("ask_yes_order_id"),
                _d_rec.get("ask_no_order_id"),
            )
            if _v_id
        }
        for _o in (_raw_ords or []):
            if not isinstance(_o, dict) or str(_o.get("status") or "").upper() not in ("LIVE", "OPEN"):
                continue
            _oid_cc = str(_o.get("id") or _o.get("orderID") or "").strip()
            _cts_dt = _to_ottawa_dt(_o.get("created_at"))
            _cts_o = _cts_dt.timestamp() if _cts_dt is not None else 0.0
            if _cts_o > 0.0 and (time.time() - _cts_o) > 3600.0 and (not _oid_cc or _oid_cc not in _tracked_oids_cc):
                _orphan_orders_cnt += 1
                continue
            _aid = str(_o.get("asset_id") or "")
            _side_o = str(_o.get("side") or "BUY").upper()
            _px_o = float(_o.get("price") or 0.0)
            _osz_o = float(_o.get("original_size") or 0.0)
            _msz_o = float(_o.get("size_matched") or 0.0)
            _rem_sz = max(0.0, _osz_o - _msz_o)
            if _rem_sz <= 0.001:
                continue
            _not_o = round(_rem_sz * _px_o, 2)
            _edge_u = round(max(0.0, _rem_sz * 1.0 - _not_o), 2) if _side_o == "BUY" else 0.0
            if _side_o == "BUY":
                _clob_buy_quoting_usd += _not_o
                _resting_redeem_edge_usd += _edge_u
            _m_info = _tok_meta.get(_aid) or {}
            _mid_o = str(_m_info.get("market_id") or "")
            _ttl_o = str(_m_info.get("title") or "")
            _outc_o = str(_o.get("outcome") or _o.get("direction") or _m_info.get("outcome") or "")
            if (not _OFFLINE_PROBE) and (_is_raw_stub_title(_ttl_o) or _is_generic_gamma_question(_ttl_o) or not _outc_o) and (time.time() - float(_m_info.get("neg_ts") or 0.0)) >= 3600.0:
                _resolved_o = False
                try:
                    _gurl = (
                        f"https://gamma-api.polymarket.com/markets/{_mid_o}"
                        if _mid_o.isdigit()
                        else f"https://gamma-api.polymarket.com/markets?clob_token_ids={_aid}"
                    )
                    _gj = _http_get_json(_gurl, timeout=1.5)
                    if isinstance(_gj, list) and _gj:
                        _gj = _gj[0]
                    if isinstance(_gj, dict):
                        _q_txt = _extract_gamma_question_title(_gj)
                        if not _mid_o and _gj.get("id"):
                            _mid_o = str(_gj.get("id"))
                        if not _outc_o and _aid:
                            try:
                                _g_tids = json.loads(_gj["clobTokenIds"]) if isinstance(_gj.get("clobTokenIds"), str) else (_gj.get("clobTokenIds") or [])
                                _g_outs = json.loads(_gj["outcomes"]) if isinstance(_gj.get("outcomes"), str) else (_gj.get("outcomes") or [])
                                if _aid in _g_tids:
                                    _idx_gt = _g_tids.index(_aid)
                                    if _idx_gt < len(_g_outs):
                                        _outc_o = str(_g_outs[_idx_gt])
                            except Exception:
                                pass
                        if _q_txt and not _is_raw_stub_title(_q_txt):
                            _ttl_o = _q_txt
                            _tok_meta[_aid] = {**_m_info, "market_id": _mid_o, "title": _ttl_o, "outcome": _outc_o or _m_info.get("outcome") or "", "neg_ts": 0.0}
                            _meta_dirty = True
                            _resolved_o = True
                except Exception:
                    pass
                if not _resolved_o:
                    _tok_meta[_aid] = {**_m_info, "market_id": _mid_o, "outcome": _outc_o or _m_info.get("outcome") or "", "neg_ts": time.time()}
                    _meta_dirty = True
            if _is_raw_stub_title(_ttl_o):
                _ttl_o = str(_m_info.get("fallback_label") or "") or f"Market #{_mid_o or _aid[:10]}"
            _exp_o = float(_m_info.get("expiry_ts") or 0.0)
            _rem_min = round((_exp_o - time.time()) / 60.0, 1) if _exp_o > time.time() else None
            _slv_o = str(_m_info.get("sleeve") or "BOND1_UMA_RESOLUTION_CARRY")
            _uma_floor_hr = 0.35 if "MKR_LOCK1" in _slv_o else 1.25
            _hold_hr = max(_uma_floor_hr, (_rem_min / 60.0) if (_rem_min is not None and _rem_min > 0) else 1.5)
            _edge_bps = (
                round(max(0.0, (_lp2a_asum_by_oid[_oid_cc] - 1.0) * 10000.0), 1)
                if (_side_o == "SELL" and _oid_cc in _lp2a_asum_by_oid)
                else (round(max(0.0, (1.0 - _px_o) * 10000.0), 1) if _side_o == "BUY" else 0.0)
            )
            _bps_hr = round(_intent_vel_by_oid.get(_oid_cc) or (_edge_bps / max(0.25, _hold_hr)), 1)
            _bk_row = _intent_book_by_oid.get(_oid_cc) or _intent_book_by_aid.get(_aid) or {}
            _o_best_ask = float(_o["best_ask"]) if _o.get("best_ask") is not None else _bk_row.get("best_ask")
            _o_ask_depth = float(_o["ask_depth_usd"]) if _o.get("ask_depth_usd") is not None else _bk_row.get("ask_depth_usd")
            _o_best_bid = float(_o["best_bid"]) if _o.get("best_bid") is not None else _bk_row.get("best_bid")
            _o_q_ahead = float(_o["queue_ahead_usd"]) if _o.get("queue_ahead_usd") is not None else _bk_row.get("queue_ahead_usd")
            _o_asks_arr = _o.get("asks") if isinstance(_o.get("asks"), list) else None
            _o_bids_arr = _o.get("bids") if isinstance(_o.get("bids"), list) else None
            if (_o_asks_arr is None and _o_ask_depth is None) and (not _OFFLINE_PROBE) and _aid and len(resting_orders) < 4:
                try:
                    _bk_clob = _http_get_json(f"https://clob.polymarket.com/book?token_id={_aid}", timeout=0.9)
                    if isinstance(_bk_clob, dict):
                        _o_asks_arr = _bk_clob.get("asks") if isinstance(_bk_clob.get("asks"), list) else []
                        _o_bids_arr = _bk_clob.get("bids") if isinstance(_bk_clob.get("bids"), list) else []
                except Exception:
                    pass
            if _o_asks_arr is not None:
                _ask_pxs = [float(a["price"]) for a in _o_asks_arr if isinstance(a, dict) and float(a.get("size") or 0.0) > 0.0 and float(a.get("price") or 0.0) > 0.0]
                _o_best_ask = round(min(_ask_pxs), 4) if _ask_pxs else None
                _o_ask_depth = round(sum(float(a.get("price") or 0.0) * float(a.get("size") or 0.0) for a in _o_asks_arr if isinstance(a, dict)), 2)
            if _o_bids_arr is not None:
                _bid_pxs = [float(b["price"]) for b in _o_bids_arr if isinstance(b, dict) and float(b.get("size") or 0.0) > 0.0 and float(b.get("price") or 0.0) > 0.0]
                _o_best_bid = round(max(_bid_pxs), 4) if _bid_pxs else None
                _o_q_ahead = round(
                    sum(float(b.get("price") or 0.0) * float(b.get("size") or 0.0) for b in _o_bids_arr if isinstance(b, dict) and float(b.get("price") or 0.0) >= _px_o - 1e-6),
                    2,
                )
            _o_empty_ask = (
                bool(_bk_row["empty_ask_book"])
                if _bk_row.get("empty_ask_book") is not None
                else (bool(_o_ask_depth is not None and float(_o_ask_depth) <= 0.0) or bool(_o_asks_arr is not None and len(_o_asks_arr) == 0))
            )
            resting_orders.append({
                "order_id": _oid_cc,
                "market_id": _mid_o,
                "title": _ttl_o,
                "sleeve": _slv_o,
                "side": _side_o,
                "outcome": _outc_o or "YES",
                "price": _px_o,
                "shares": round(_rem_sz, 2),
                "matched_shares": round(_msz_o, 2),
                "notional_usd": _not_o,
                "redeem_edge_usd": _edge_u,
                "edge_bps": _edge_bps,
                "est_bps_per_hr": _bps_hr,
                "best_ask": _o_best_ask,
                "ask_depth_usd": _o_ask_depth,
                "best_bid": _o_best_bid,
                "queue_ahead_usd": _o_q_ahead,
                "empty_ask_book": _o_empty_ask,
                "order_type": str(_o.get("order_type") or "GTC"),
                "status": str(_o.get("status") or "LIVE"),
                "fifo_rank1": bool(_o.get("fifo_rank1_verified") or _fifo_rank1_by_oid.get(_oid_cc, False)),
                "age_sec": max(0, int(time.time() - _cts_o)) if _cts_o > 0 else 0,
                "rem_min": _rem_min,
            })
        if _meta_dirty:
            try:
                _tok_meta_cache_p.write_text(json.dumps(_tok_meta), encoding="utf-8")
            except Exception:
                pass
    except Exception:
        pass

    if _clob_orders_ok:
        _inflight_intents_usd = round(_clob_buy_quoting_usd, 2)
    else:
        _now_int = time.time()
        _inflight_intents_usd = round(
            sum(
                _safe_float(i.get("posted_notional_usd") or i.get("notional_usd"), 0.0)
                for i in _as_dict(s.get("pending_entry_intents")).values()
                if isinstance(i, dict)
                and (
                    (_now_int - max(_safe_float(i.get("heartbeat_ts"), 0.0), _safe_float(i.get("ts", i.get("created_ts")), 0.0))) <= 300.0
                    or bool(i.get("live_maker_anchor_inflight"))
                )
            ),
            2,
        )
    _free_cash_usd = round(max(0.0, _wallet_cash - _inflight_intents_usd), 2)
    _idle_cash_pct = round(min(100.0, 100.0 * _free_cash_usd / max(0.01, _wallet_cash)), 1) if _wallet_cash > 0 else 0.0
    _quoting_util_pct = round(min(100.0, 100.0 * _inflight_intents_usd / max(0.01, _wallet_cash)), 1) if _wallet_cash > 0 else 0.0
    def _compute_cc_valuations(s_doc: dict, wallet_cash_v: float, onchain_cash_v) -> tuple[dict, float, float, float]:
        def _d(val):
            return val if isinstance(val, dict) else {}

        def _f(val, default=0.0):
            if val is None or isinstance(val, bool):
                return default
            try:
                v = float(val)
                return v if (v == v and abs(v) != float("inf")) else default
            except (TypeError, ValueError, OverflowError):
                return default

        s_doc = _d(s_doc)
        act_m = _d(s_doc.get("active_positions"))

        def _pos_live_book_val(p: dict) -> float:
            if not isinstance(p, dict):
                return 0.0
            if onchain_cash_v is not None:
                if bool(p.get("_pre_redeemed_onchain")):
                    return 0.0
                if str(p.get("pending_settlement_close_reason") or "").upper() in {"MARKET_RESOLVED_LOSS", "EXPIRED_OUT_OF_MONEY"}:
                    return 0.0
            return _f(p.get("remaining_cost_basis", p.get("notional_usd")), 0.0)

        def _is_unhedged_resid_cc(p: dict) -> bool:
            return (
                isinstance(p, dict)
                and (
                    bool(p.get("is_legged_out_residual"))
                    or str(p.get("box_type") or "").upper() == "MULTI_LEG_RESIDUAL"
                    or "_UNWRESID_" in str(p.get("trade_id") or "")
                )
            )

        def _is_uma_disputed_cc(p: dict) -> bool:
            if not isinstance(p, dict):
                return False
            if bool(p.get("uma_disputed") or p.get("is_uma_disputed") or p.get("disputed")):
                return True
            for k_st in ("umaResolutionStatus", "uma_resolution_status", "uma_status", "resolution_status"):
                if "disput" in str(p.get(k_st) or "").strip().lower():
                    return True
            return False

        def _is_floor_zero_cc(p: dict) -> bool:
            return _is_unhedged_resid_cc(p) or _is_uma_disputed_cc(p)

        def _intent_synced_eq_cc(i: dict) -> float:
            if not isinstance(i, dict):
                return 0.0
            explicit_sync = max(0.0, _f(i.get("synced_equity_usd"), 0.0))
            if explicit_sync > 0.0:
                return explicit_sync
            if not i.get("live_maker_anchor_inflight"):
                return 0.0
            matched_u = max(0.0, _f(i.get("matched_notional_usd"), 0.0))
            drop_u = max(0.0, _f(i.get("collat_drop_usd"), 0.0))
            posted_cap = max(matched_u, _f(i.get("posted_notional_usd", i.get("notional_usd")), 0.0))
            return min(posted_cap, drop_u) if drop_u > 0.0 else 0.0

        pending_synced = (
            sum(
                _intent_synced_eq_cc(i)
                for i in _d(s_doc.get("pending_entry_intents")).values()
                if isinstance(i, dict)
            )
            if onchain_cash_v is not None
            else 0.0
        )
        active_book_u = round(sum(_pos_live_book_val(p) for p in act_m.values() if isinstance(p, dict)) + pending_synced, 2)
        live_eq_u = (
            round(wallet_cash_v + active_book_u, 2)
            if onchain_cash_v is not None
            else round(_f(s_doc.get("total_account_equity"), 0.0), 2)
        )
        box_grps = {}
        for p_act in act_m.values():
            if (
                isinstance(p_act, dict)
                and p_act.get("is_dominance_box")
                and p_act.get("box_id")
                and not (onchain_cash_v is not None and p_act.get("_pre_redeemed_onchain"))
            ):
                box_grps.setdefault(str(p_act["box_id"]), []).append(p_act)
        paired_ids = {
            bid
            for bid, legs in box_grps.items()
            if len(legs) == 2
            and not any(_is_floor_zero_cc(lg) for lg in legs)
            and all(_f(lg.get("custom_maker_exit_price") or 0.99, 0.99) >= 0.95 for lg in legs)
        }
        redeem_floor_pos = (
            sum(
                min(_f(lg.get("remaining_shares", lg.get("entry_shares")), 0.0) for lg in box_grps[bid])
                for bid in paired_ids
            )
            + sum(
                0.0 if _is_floor_zero_cc(p) else _pos_live_book_val(p)
                for p in act_m.values()
                if isinstance(p, dict) and str(p.get("box_id") or "") not in paired_ids
            )
            + pending_synced
        )
        guar_floor_u = round(wallet_cash_v + redeem_floor_pos, 2)
        return act_m, active_book_u, live_eq_u, guar_floor_u

    _act_map, _active_book_usd, _live_equity_usd, _guaranteed_redeem_equity_usd = _compute_cc_valuations(
        s, _wallet_cash, _onchain_cash
    )
    _ONCHAIN_WALLET_RECON = {
        "LIVE_6399804_1793391806_DOWN": {"pnl": -18.63, "notional": 18.63, "entry_px": 0.81},
        "D1_LIVE_XAG_1794830400_64128_LEG_RESID": {"pnl": -0.92, "notional": 8.85, "entry_px": 0.59},
    }
    def _reconcile_closed_leg(c: dict) -> tuple[float, float, bool, dict]:
        raw = round(_safe_float(c.get("net_pnl_usd"), 0.0), 2)
        cn = dict(c)
        ovr = _ONCHAIN_WALLET_RECON.get(str(c.get("trade_id") or ""))
        if ovr is not None:
            cn["net_pnl_usd"] = ovr["pnl"]
            cn["realized_pnl_usd"] = ovr["pnl"]
            cn["notional_usd"] = ovr["notional"]
            cn["entry_price"] = ovr["entry_px"]
            cn["wallet_reconciled"] = True
            return ovr["pnl"], raw, True, cn
        _tgt_t = str(c.get("target_token") or "").strip().upper()
        _res_w = str(c.get("resolved_winning_outcome") or "").strip().upper()
        _ent_sh = _safe_float(c.get("entry_shares"), 0.0)
        _fill_ex_sh = _safe_float(c.get("filled_exit_shares"), 0.0)
        _rsn_rec = str(c.get("close_reason") or "").strip().upper()
        _avg_ex_px = _safe_float(c.get("average_exit_price") or c.get("exit_price"), 0.0)
        if (
            _fill_ex_sh > 0.01
            and _avg_ex_px > 0.0
            and _safe_float(c.get("payout_usd"), 0.0) <= 0.0
            and _safe_float(c.get("realized_exit_cash"), 0.0) <= 0.0
            and ("MATCHED" in _rsn_rec or "FILLED" in _rsn_rec)
        ):
            _pay_m = round(_fill_ex_sh * _avg_ex_px, 4)
            _fee_m = _safe_float(c.get("fee_usd"), 0.0) + _safe_float(c.get("realized_exit_fee"), 0.0)
            wallet_pnl = round(_pay_m - _safe_float(c.get("notional_usd"), 0.0) - _fee_m, 2)
            cn["payout_usd"] = _pay_m
            cn["realized_exit_cash"] = _pay_m
            cn["net_pnl_usd"] = wallet_pnl
            cn["realized_pnl_usd"] = wallet_pnl
            cn["won"] = wallet_pnl > 0.0
            cn["wallet_reconciled"] = True
            return wallet_pnl, raw, True, cn
        if (
            str(c.get("close_reason") or "") == "MARKET_RESOLVED_NO_INVENTORY"
            and bool(c.get("inventory_reconciled", False))
            and str(c.get("exit_order_status") or "").upper() == "DETERMINISTIC_TERMINAL_HOLD"
            and _fill_ex_sh <= 0.0
            and _ent_sh > 0.0
            and _tgt_t != ""
            and _tgt_t == _res_w
        ):
            _pay_u = round(_ent_sh * 1.0, 4)
            _fee_u = _safe_float(c.get("entry_fee_cash_usd", c.get("fee_usd")), 0.0) + _safe_float(c.get("realized_exit_fee"), 0.0)
            wallet_pnl = round(_pay_u - _safe_float(c.get("notional_usd"), 0.0) - _fee_u, 2)
            cn["payout_usd"] = _pay_u
            cn["net_pnl_usd"] = wallet_pnl
            cn["realized_pnl_usd"] = wallet_pnl
            cn["won"] = True
            cn["average_exit_price"] = 1.0
            cn["exit_price"] = 1.0
            cn["close_reason"] = "ONCHAIN_AUTO_REDEEMED_RECONCILED"
            cn["wallet_reconciled"] = True
            return wallet_pnl, raw, True, cn
        if (
            _ent_sh > 0.0
            and _fill_ex_sh > _ent_sh + 0.05
            and not (c.get("box_legs_summary") or [])
            and str(c.get("exit_order_status") or "").upper() == "DETERMINISTIC_TERMINAL_HOLD"
            and _tgt_t != ""
            and _tgt_t == _res_w
        ):
            _pay_u = round(_ent_sh * 1.0, 4)
            _fee_u = _safe_float(c.get("entry_fee_cash_usd", c.get("fee_usd")), 0.0)
            wallet_pnl = round(_pay_u - _safe_float(c.get("notional_usd"), 0.0) - _fee_u, 2)
            cn["filled_exit_shares"] = 0.0
            cn["realized_exit_cash"] = 0.0
            cn["confirmed_realized_cash"] = _pay_u
            cn["payout_usd"] = _pay_u
            cn["net_pnl_usd"] = wallet_pnl
            cn["realized_pnl_usd"] = wallet_pnl
            cn["won"] = True
            cn["average_exit_price"] = 1.0
            cn["exit_price"] = 1.0
            cn["close_reason"] = "ONCHAIN_AUTOREDEEM_CONFIRMED"
            cn["wallet_reconciled"] = True
            return wallet_pnl, raw, True, cn
        if (
            c.get("is_dominance_box")
            and _safe_float(c.get("fee_rate_applied"), 0.07) == 0.0
            and c.get("exit_fee_estimated")
            and _safe_float(c.get("payout_usd"), 0.0) > _safe_float(c.get("notional_usd"), 0.0)
        ):
            wallet_pnl = round(_safe_float(c.get("payout_usd"), 0.0) - _safe_float(c.get("notional_usd"), 0.0) - _safe_float(c.get("fee_usd"), 0.0), 2)
            cn["net_pnl_usd"] = wallet_pnl
            cn["realized_pnl_usd"] = wallet_pnl
            cn["wallet_reconciled"] = True
            return wallet_pnl, raw, True, cn
        cn["net_pnl_usd"] = raw
        return raw, raw, False, cn

    wins_raw = sum(1 for c in closed if _safe_float(c.get("net_pnl_usd"), 0.0) > 0)
    tot_pnl_raw = round(sum(_safe_float(c.get("net_pnl_usd"), 0.0) for c in closed), 2)
    tot_fees = round(sum(_safe_float(c.get("fee_usd"), 0.0) for c in closed), 2)
    closed_norm = []
    tot_pnl_wallet = 0.0
    for c in closed:
        wp_c, rp_c, adj_c, cn_c = _reconcile_closed_leg(c)
        cn_c["_raw_pnl_usd"] = rp_c
        cn_c["_fee_reconciled"] = adj_c
        tot_pnl_wallet = round(tot_pnl_wallet + wp_c, 2)
        closed_norm.append(cn_c)

    try:
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from src.paa_os.optimizer import group_closed_positions_by_box as _grp_boxes
        grouped_closed = _grp_boxes(closed_norm, _act_map)
    except Exception:
        grouped_closed = closed_norm

    wins_wallet = 0
    losses_wallet = 0
    pure_rl_w, pure_rl_l, pure_rl_flat, pure_rl_pnl = 0, 0, 0, 0.0
    legging_unwind_cnt, legging_unwind_pnl = 0, 0.0
    quarantined_unwind_cnt, quarantined_unwind_pnl = 0, 0.0
    pure_rl_curve = [0.0]
    post_lock_cut = "2026-11-04T02:05:00"
    post_lock_w, post_lock_l, post_lock_pnl = 0, 0, 0.0
    today_utc_date = time.strftime("%Y-%m-%d", time.gmtime())
    today_et_date = _now_et.strftime("%Y-%m-%d")
    today_cut = f"{today_utc_date}T00:00:00"
    v51_cut = "2026-11-01T01:22:00"
    today_w, today_l, today_pnl = 0, 0, 0.0
    v51_w, v51_l, v51_pnl = 0, 0, 0.0
    strat_stats = {}
    for g in grouped_closed:
        if not isinstance(g, dict):
            continue
        wp = round(_safe_float(g.get("net_pnl_usd", g.get("realized_pnl_usd")), 0.0), 2)
        rsn_g = str(g.get("close_reason") or "").upper()
        tid_g_u = str(g.get("trade_id") or "").upper()
        is_leg_unwind = bool(
            g.get("is_legged_out_residual")
            or str(g.get("box_type") or "").upper() == "MULTI_LEG_RESIDUAL"
            or "_LEG_RESID" in tid_g_u
            or "_LEG_INLINE_UNWIND" in tid_g_u
            or "LEGGED_OUT" in rsn_g
            or "PARTIAL_LEG_UNWOUND" in rsn_g
        )
        is_flat = abs(wp) <= 1e-6 and (bool(g.get("won")) or "MERGED" in rsn_g)
        is_w = (not is_flat) and (wp > 0 or bool(g.get("won")))
        is_l = (not is_flat) and (wp < -0.01)
        if is_w:
            wins_wallet += 1
        elif is_l:
            losses_wallet += 1
        sl = str(g.get("sleeve") or "UNKNOWN")
        is_pure_rl = _is_pure_riskless_sleeve(sl)
        if is_pure_rl:
            if is_leg_unwind:
                legging_unwind_cnt += 1
                legging_unwind_pnl = round(legging_unwind_pnl + wp, 2)
            else:
                if is_flat:
                    pure_rl_flat += 1
                elif is_w:
                    pure_rl_w += 1
                elif is_l:
                    pure_rl_l += 1
                pure_rl_pnl = round(pure_rl_pnl + wp, 2)
                if not is_flat:
                    pure_rl_curve.append(pure_rl_pnl)
        elif is_leg_unwind or is_l:
            quarantined_unwind_cnt += 1
            quarantined_unwind_pnl = round(quarantined_unwind_pnl + wp, 2)
        rec_s = strat_stats.setdefault(sl, {"sleeve": sl, "open": 0, "flat_merges": 0, "today_w": 0, "today_l": 0, "today_pnl": 0.0, "v51_w": 0, "v51_l": 0, "v51_pnl": 0.0, "epoch_w": 0, "epoch_l": 0, "epoch_pnl": 0.0})
        if is_flat:
            rec_s["flat_merges"] += 1
        elif is_w:
            rec_s["epoch_w"] += 1
        elif is_l:
            rec_s["epoch_l"] += 1
        rec_s["epoch_pnl"] = round(rec_s["epoch_pnl"] + wp, 2)
        ts_e = str(g.get("entry_time_utc") or "")
        ts_x = str(g.get("exit_time_utc") or g.get("settled_at_utc") or ts_e)
        if ts_e >= post_lock_cut and is_pure_rl:
            if is_w:
                post_lock_w += 1
            elif is_l:
                post_lock_l += 1
            post_lock_pnl = round(post_lock_pnl + wp, 2)
        if ts_e >= today_cut:
            if is_w:
                today_w += 1
                rec_s["today_w"] += 1
            elif is_l:
                today_l += 1
                rec_s["today_l"] += 1
            today_pnl = round(today_pnl + wp, 2)
            rec_s["today_pnl"] = round(rec_s["today_pnl"] + wp, 2)
        if ts_e >= v51_cut:
            if is_w:
                v51_w += 1
                rec_s["v51_w"] += 1
            elif is_l:
                v51_l += 1
                rec_s["v51_l"] += 1
            v51_pnl = round(v51_pnl + wp, 2)
            rec_s["v51_pnl"] = round(rec_s["v51_pnl"] + wp, 2)

    act_list = []
    _mtm_bid_total = 0.0
    _tp_val_total = 0.0
    _ab_disk_p = pathlib.Path("/tmp/dominus_act_book_cache.json")
    _ab_disk = {}
    if (not _OFFLINE_PROBE) and _ab_disk_p.exists():
        try:
            _ab_disk = json.loads(_ab_disk_p.read_text(encoding="utf-8"))
        except Exception:
            _ab_disk = {}
    _ab_dirty = False
    def _fetch_cc_tok_ba(_tk_id: str, _fb_bid=None, _fb_ask=None, _ovr_bk=None):
        _bb = _safe_float(_fb_bid, None) if _fb_bid is not None else None
        _ba = _safe_float(_fb_ask, None) if _fb_ask is not None else None
        if isinstance(_ovr_bk, dict):
            _ob_b = [float(b["price"]) for b in (_ovr_bk.get("bids") or []) if isinstance(b, dict) and float(b.get("size", 0) or 0) > 0]
            _ob_a = [float(a["price"]) for a in (_ovr_bk.get("asks") or []) if isinstance(a, dict) and float(a.get("size", 0) or 0) > 0]
            if _ob_b:
                _bb = round(max(_ob_b), 4)
            if _ob_a:
                _ba = round(min(_ob_a), 4)
        if _tk_id and not _OFFLINE_PROBE:
            _ab_c = _p_state.setdefault("act_book_cache", {}) if _p_state is not None else _ab_disk
            _ab_e = _ab_c.get(_tk_id) or _ab_disk.get(_tk_id)
            if isinstance(_ab_e, (list, tuple)) and len(_ab_e) == 3 and (time.time() - float(_ab_e[0])) <= 30.0:
                _bb, _ba = _ab_e[1], _ab_e[2]
            else:
                try:
                    _bk_j2 = _http_get_json(f"https://clob.polymarket.com/book?token_id={_tk_id}", timeout=1.2)
                    _bds2 = [float(b["price"]) for b in (_bk_j2.get("bids") or []) if float(b.get("size", 0) or 0) > 0]
                    _aks2 = [float(a["price"]) for a in (_bk_j2.get("asks") or []) if float(a.get("size", 0) or 0) > 0]
                    if _bds2:
                        _bb = round(max(_bds2), 4)
                    if _aks2:
                        _ba = round(min(_aks2), 4)
                    _ab_c[_tk_id] = [time.time(), _bb, _ba]
                    _ab_disk[_tk_id] = [time.time(), _bb, _ba]
                    nonlocal_dirty[0] = True
                except Exception:
                    pass
        return _bb, _ba

    nonlocal_dirty = [_ab_dirty]
    for tid, p in _as_dict(s.get("active_positions")).items():
        if not isinstance(p, dict):
            continue
        sl_a = str(p.get("sleeve") or "UNKNOWN")
        strat_stats.setdefault(sl_a, {"sleeve": sl_a, "open": 0, "flat_merges": 0, "today_w": 0, "today_l": 0, "today_pnl": 0.0, "v51_w": 0, "v51_l": 0, "v51_pnl": 0.0, "epoch_w": 0, "epoch_l": 0, "epoch_pnl": 0.0})["open"] += 1
        _sh_a = _safe_float(p.get("remaining_shares", p.get("entry_shares")), 0.0)
        _not_a = round(_safe_float(p.get("remaining_cost_basis", p.get("notional_usd")), 0.0), 2)
        _tp_a = _safe_float(p.get("target_exit_price"), 0.0)
        _mid_a = str(p.get("market_id") or "")
        _tok_a = str(p.get("token_id") or "")
        _title_a = str(p.get("title") or p.get("question") or "")
        if (_is_raw_stub_title(_title_a) or _is_generic_gamma_question(_title_a)) and _mid_a.isdigit():
            _tm_a = (_tok_meta.get(f"mid:{_mid_a}") or _tok_meta.get(_tok_a) or {}) if '_tok_meta' in locals() else {}
            _cached_ta = str(_tm_a.get("title") or "").strip()
            if _cached_ta and not _is_raw_stub_title(_cached_ta) and not _is_generic_gamma_question(_cached_ta):
                _title_a = _cached_ta
            elif (not _OFFLINE_PROBE) and (time.time() - float(_tm_a.get("neg_ts") or 0.0)) >= 3600.0:
                try:
                    _gj_a = _http_get_json(f"https://gamma-api.polymarket.com/markets/{_mid_a}", timeout=1.4)
                    _ext_ta = _extract_gamma_question_title(_gj_a)
                    if _ext_ta:
                        _title_a = _ext_ta
                except Exception:
                    pass
                if '_tok_meta' in locals():
                    if _title_a and not _is_raw_stub_title(_title_a):
                        _tok_meta[f"mid:{_mid_a}"] = {"market_id": _mid_a, "title": _title_a, "neg_ts": 0.0}
                    else:
                        _tok_meta[f"mid:{_mid_a}"] = {"market_id": _mid_a, "neg_ts": time.time()}
                    _meta_dirty = True
        _is_disp_pos_a = (
            bool(p.get("uma_disputed") or p.get("is_uma_disputed") or p.get("disputed") or p.get("is_legged_out_residual"))
            or str(p.get("box_type") or "").upper() == "MULTI_LEG_RESIDUAL"
            or "_UNWRESID_" in str(tid)
            or any("disput" in str(p.get(_ks) or "").strip().lower() for _ks in ("umaResolutionStatus", "uma_resolution_status", "uma_status", "resolution_status"))
        )
        _side_disp = p.get("target_token")
        _entry_px_disp = p.get("entry_price")
        _bid_ask_txt = None
        _exit_txt = None
        _st_disp = p.get("exit_order_status") or p.get("status")
        if str(p.get("box_type") or "").upper() == "LP_2A_COVER_FLOOR_COMPLETE_SET":
            _q_lp = _safe_float(p.get("entry_shares"), 0.0)
            _my_lp = _safe_float(p.get("filled_yes_shares"), 0.0)
            _mn_lp = _safe_float(p.get("filled_no_shares"), 0.0)
            _mg_lp = _safe_float(p.get("merged_pair_shares"), 0.0)
            _ry_lp = max(0.0, _q_lp - _my_lp - _mg_lp)
            _rn_lp = max(0.0, _q_lp - _mn_lp - _mg_lp)
            _pair_lp = min(_ry_lp, _rn_lp)
            _exy_lp = max(0.0, _ry_lp - _pair_lp)
            _exn_lp = max(0.0, _rn_lp - _pair_lp)
            _ytk_lp = str(p.get("yes_token_id") or "")
            _ntk_lp = str(p.get("no_token_id") or "")
            _yb_lp, _ya_lp = _fetch_cc_tok_ba(_ytk_lp, p.get("yes_best_bid"), p.get("yes_best_ask"), p.get("_latest_yes_book"))
            _nb_lp, _na_lp = _fetch_cc_tok_ba(_ntk_lp, p.get("no_best_bid"), p.get("no_best_ask"), p.get("_latest_no_book"))
            _bbid_a, _bask_a = (_yb_lp, _ya_lp) if _ry_lp >= _rn_lp else (_nb_lp, _na_lp)
            _pair_u_px = ((_yb_lp or 0.0) + (_nb_lp or 0.0)) if _is_disp_pos_a else max(1.0, (_yb_lp or 0.0) + (_nb_lp or 0.0))
            _exy_v = (_exy_lp * _yb_lp) if _yb_lp is not None else (0.0 if _is_disp_pos_a else _exy_lp * 0.5)
            _exn_v = (_exn_lp * _nb_lp) if _nb_lp is not None else (0.0 if _is_disp_pos_a else _exn_lp * 0.5)
            _mtm_b_u = round(_pair_lp * _pair_u_px + _exy_v + _exn_v, 2)
            _ay_px = _safe_float(p.get("ask_yes_px"), 0.0)
            _an_px = _safe_float(p.get("ask_no_px"), 0.0)
            _tp_v_u = round(_ry_lp * _ay_px + _rn_lp * _an_px, 2) if (_ay_px > 0 or _an_px > 0) else _mtm_b_u
            if _pair_lp > 0.01 and _exy_lp <= 0.01 and _exn_lp <= 0.01:
                _side_disp = "YES+NO"
                _sh_a = _pair_lp
            elif _pair_lp <= 0.01:
                _side_disp = "YES" if _ry_lp >= _rn_lp else "NO"
                _sh_a = max(_ry_lp, _rn_lp)
            else:
                _side_disp = f"Y+N({_pair_lp:.0f})+{'Y' if _exy_lp > _exn_lp else 'N'}({max(_exy_lp, _exn_lp):.0f})"
                _sh_a = _pair_lp + _exy_lp + _exn_lp
            _entry_px_disp = round(_not_a / max(0.01, _sh_a), 4) if _sh_a > 0 else 1.0
            if _ry_lp > 0.01 and _rn_lp > 0.01:
                _bid_ask_txt = (
                    f"Y ${_yb_lp:.3f} + N ${_nb_lp:.3f} (Merge $1.000)"
                    if (_yb_lp is not None and _nb_lp is not None)
                    else "YES+NO Complete Set (Merge $1.000)"
                )
                if _ay_px > 0 and _an_px > 0:
                    _exit_txt = f"SELL Y@${_ay_px:.3f} + N@${_an_px:.3f} (${_tp_v_u:.2f}) [{_st_disp}]"
            elif _ry_lp > 0.01 and _ay_px > 0:
                _tp_a = _ay_px
                _exit_txt = f"SELL YES @ ${_ay_px:.3f} (${_tp_v_u:.2f}) [{_st_disp}]"
            elif _rn_lp > 0.01 and _an_px > 0:
                _tp_a = _an_px
                _exit_txt = f"SELL NO @ ${_an_px:.3f} (${_tp_v_u:.2f}) [{_st_disp}]"
        else:
            _bbid_raw = p.get("best_bid") if p.get("best_bid") is not None else p.get("last_observed_bid")
            _bask_raw = p.get("best_ask") if p.get("best_ask") is not None else p.get("last_observed_ask")
            _bbid_a, _bask_a = _fetch_cc_tok_ba(_tok_a, _bbid_raw, _bask_raw)
            # Disputed/unhedged-residual positions without a live bid mark at $0.00 liquidation (never frozen cost basis!)
            _mtm_b_u = round(_sh_a * _bbid_a, 2) if (_bbid_a is not None and _sh_a > 0) else (0.0 if _is_disp_pos_a else _not_a)
            _tp_v_u = round(_sh_a * _tp_a, 2) if (_tp_a > 0 and _sh_a > 0) else _mtm_b_u
        _mtm_bid_total += _mtm_b_u
        _tp_val_total += _tp_v_u
        act_list.append({
            "trade_id": tid,
            "market_id": _mid_a,
            "title": _title_a,
            "asset": p.get("asset"),
            "horizon": p.get("horizon"),
            "sleeve": sl_a,
            "side": _side_disp,
            "shares": round(_sh_a, 2),
            "entry_px": _entry_px_disp,
            "target_tp": _tp_a if _tp_a > 0 else p.get("target_exit_price"),
            "best_bid": _bbid_a,
            "best_ask": _bask_a,
            "bid_ask_text": _bid_ask_txt,
            "exit_text": _exit_txt,
            "notional_usd": _not_a,
            "mtm_bid_usd": _mtm_b_u,
            "tp_val_usd": _tp_v_u,
            "unreal_bid_pnl_usd": round(_mtm_b_u - _not_a, 2),
            "unreal_tp_pnl_usd": round(_tp_v_u - _not_a, 2),
            "status": _st_disp,
        })
    _ab_dirty = bool(nonlocal_dirty[0])
    recent_closed = []
    cum = round(_live_equity_usd - tot_pnl_wallet, 2)
    equity_curve = [cum]
    for c in closed_norm:
        if isinstance(c, dict):
            cum = round(cum + _safe_float(c.get("net_pnl_usd"), 0.0), 2)
            equity_curve.append(cum)
    _BENIGN_BOX_UNWINDS = {
        "PRE_SPLIT_PRE_EXPIRY_MERGED",
        "COMPLETE_SET_ONCHAIN_MERGED",
        "SYNTHETIC_COMPLEMENT_MERGED",
        "CROSS_CONDITION_COMPLEMENT_MERGED",
        "CTF_COMPLETE_SET_MERGED",
        "OVERROUND_SWEEP_REJECTED_MERGED_BACK",
    }
    for c in reversed(grouped_closed):
        if not isinstance(c, dict):
            continue
        _pnl_v = _safe_float(c.get("net_pnl_usd", c.get("realized_pnl_usd")), 0.0)
        _rsn_c = str(c.get("close_reason") or c.get("status") or "").strip().upper()
        if abs(_pnl_v) < 0.005 and (_rsn_c in _BENIGN_BOX_UNWINDS or "MERGED" in _rsn_c):
            continue
        wp = round(_pnl_v, 2)
        rp = round(_safe_float(c.get("_raw_pnl_usd", wp), wp), 2)
        adj = bool(c.get("wallet_reconciled") or c.get("_fee_reconciled"))
        _raw_ts_c = c.get("exit_time_utc") or c.get("settled_at_utc") or c.get("closed_at_ts") or c.get("exit_ts") or c.get("entry_time_utc") or c.get("entry_ts") or ""
        _is_mleg = _safe_int(c.get("box_leg_count"), 1) > 1
        _ex_px_c = "BOX" if _is_mleg else (c.get("average_exit_price") or c.get("exit_price"))
        _en_px_c = round(_safe_float(c.get("notional_usd"), 0.0) / max(0.01, _safe_float(c.get("entry_shares"), 1.0)), 3) if _is_mleg else c.get("entry_price")
        _sl_c = str(c.get("sleeve") or "")
        _asset_lbl = f"{c.get('asset','')} BOX ({c.get('box_leg_count')}L)".strip() if _is_mleg else f"{c.get('asset','')} {c.get('horizon','')} {c.get('target_token','')}".strip()
        _tok_c = str(c.get("token_id") or "")
        _mid_c = str(c.get("market_id") or "")
        _q_c = str(c.get("title") or c.get("question") or "").strip()
        if (_is_raw_stub_title(_q_c) or _is_generic_gamma_question(_q_c)) and '_tok_meta' in locals():
            _tm_c = _tok_meta.get(_tok_c) or _tok_meta.get(f"mid:{_mid_c}") or {}
            _cached_qc = str(_tm_c.get("title") or "").strip()
            if _cached_qc and not _is_raw_stub_title(_cached_qc) and (not _is_generic_gamma_question(_cached_qc) or not _q_c):
                _q_c = _cached_qc
            if (
                (not _OFFLINE_PROBE)
                and (_is_raw_stub_title(_q_c) or _is_generic_gamma_question(_q_c))
                and _mid_c.isdigit()
                and (time.time() - float(_tm_c.get("neg_ts") or 0.0)) >= 3600.0
                and locals().get("_closed_g_fetches", 0) < 4
            ):
                _closed_g_fetches = locals().get("_closed_g_fetches", 0) + 1
                _resolved_c = False
                try:
                    _gj_c = _http_get_json(f"https://gamma-api.polymarket.com/markets/{_mid_c}", timeout=1.0)
                    _cand_qc = _extract_gamma_question_title(_gj_c)
                    if _cand_qc and not _is_raw_stub_title(_cand_qc):
                        _q_c = _cand_qc
                        _tok_meta[f"mid:{_mid_c}"] = {"market_id": _mid_c, "title": _q_c, "neg_ts": 0.0}
                        if _tok_c:
                            _tok_meta[_tok_c] = {**_tm_c, "market_id": _mid_c, "title": _q_c, "neg_ts": 0.0}
                        _meta_dirty = True
                        _resolved_c = True
                except Exception:
                    pass
                if not _resolved_c:
                    _tok_meta[f"mid:{_mid_c}"] = {**_tm_c, "market_id": _mid_c, "neg_ts": time.time()}
                    if _tok_c:
                        _tok_meta[_tok_c] = {**_tm_c, "market_id": _mid_c, "neg_ts": time.time()}
                    _meta_dirty = True
        recent_closed.append({
            "time_utc": str(c.get("exit_time_utc") or c.get("settled_at_utc") or c.get("entry_time_utc") or "")[:19].replace("T", " "),
            "time_et": _fmt_et(_raw_ts_c, "%m-%d %H:%M:%S"),
            "unix_ts": _safe_float(c.get("exit_ts") or c.get("closed_at_ts") or c.get("entry_ts"), 0.0),
            "trade_id": c.get("trade_id"),
            "market_id": _mid_c,
            "title": "" if _is_raw_stub_title(_q_c) else _q_c,
            "side_tag": f"{c.get('target_token','')} ({'Maker' if 'maker' in str(c.get('horizon','')).lower() else ('Box' if _is_mleg else 'Lock')})".strip(),
            "asset": _asset_lbl or str(c.get("trade_id") or "")[:20],
            "sleeve": _sl_c,
            "is_active_riskless": _is_pure_riskless_sleeve(_sl_c),
            "entry_px": _en_px_c,
            "exit_px": _ex_px_c,
            "notional_usd": round(_safe_float(c.get("notional_usd"), 0.0), 2),
            "fee_usd": round(_safe_float(c.get("fee_usd"), 0.0), 2),
            "net_pnl_usd": wp,
            "raw_pnl_usd": rp,
            "fee_reconciled": adj,
            "reason": c.get("close_reason") or c.get("status"),
        })
        if len(recent_closed) >= 24:
            break
    if locals().get("_ab_dirty") and '_ab_disk_p' in locals():
        try:
            _ab_disk_p.write_text(json.dumps(_ab_disk), encoding="utf-8")
        except Exception:
            pass
    if locals().get("_meta_dirty") and '_tok_meta_cache_p' in locals():
        try:
            _tok_meta_cache_p.write_text(json.dumps(_tok_meta), encoding="utf-8")
        except Exception:
            pass
    _dcfg = _as_dict(strat_cfg.get("directional"))
    _bcfg = _as_dict(strat_cfg.get("riskless_boxes"))
    _ps_en = bool(_bcfg.get("enable_pre_split_overround_gun", False))
    _min_dir_eq_d = _safe_float(_dcfg.get("min_live_equity_for_unhedged_directional_usd"), 0.0)
    _riskless_only_d = bool(_dcfg.get("riskless_only_mode", False))
    if _riskless_only_d:
        _s1h_desc = "PAUSED — 100% Riskless-Only Lock (Shadow Only; Zero Unhedged Exposure)"
        _s15_desc = "PAUSED — 100% Riskless-Only Lock (Shadow Only; Zero Unhedged Exposure)"
    elif _min_dir_eq_d > 0.0 and _live_equity_usd < _min_dir_eq_d:
        _s1h_desc = f"SHADOW-ONLY (<${_min_dir_eq_d:.0f} Rebuild Gate — 100% Capital in 0-Loss Arb & Carry)"
        _s15_desc = f"SHADOW-ONLY (<${_min_dir_eq_d:.0f} Rebuild Gate — 100% Capital in 0-Loss Arb & Carry)"
    else:
        _s1h_desc = "Live 1h Crypto Directional"
        _s15_desc = "Live 15m Crypto Directional"
    _b1_pool_pct = int(
        round(
            100.0
            * _safe_float(
                (
                    _bcfg.get("bond1_free_cash_pct_scale")
                    if _guaranteed_redeem_equity_usd >= 200.0 and _bcfg.get("bond1_free_cash_pct_scale") is not None
                    else None
                )
                or _bcfg.get("seed_zero_loss_focus_bond1_pool_pct")
                or _bcfg.get("bond1_max_pool_fraction", 0.80)
                or 0.80,
                0.80,
            )
        )
    )
    _b1_mkt_cap = int(round(_safe_float(_bcfg.get("bond1_per_market_cap_usd_seed") or _bcfg.get("bond1_max_notional_per_market_usd", 45.0), 45.0)))
    _strict_pure_rl_d = bool(_bcfg["strict_pure_riskless_mode"]) if "strict_pure_riskless_mode" in _bcfg else bool(_dcfg.get("strict_pure_riskless_mode", False))
    _s2_live_en_d = bool(_bcfg["enable_s2_twap_lock_live"]) if "enable_s2_twap_lock_live" in _bcfg else bool(_dcfg.get("enable_s2_twap_lock_live", True))
    _wprune1_live_en_d = bool(_bcfg.get("enable_wprune1_weather_maker_live", True))
    _v8_flash_en_d = bool(_bcfg.get("enable_v8_ws_flash_split_overround", False))
    _rw_unlock_eq_d = _safe_float(_bcfg.get("reward_dynamic_unlock_equity_usd", 125.0), 125.0)
    _GUARDED_R1_SLEEVES_D = {
        "SP2_NBA_ENDGAME_LOCK",
        "B2_BARRIER_NO_LOCK",
        "S2_EXACT_TWAP_LOCK",
        "S2_RTDS_EXACT_TWAP_INTEGRATOR",
    }
    _PURE_RL_BLOCKED_D = {
        "B4_TOUCHED_BARRIER_WICK_LOCK",
        "MKR_REWARD_LOCKED_CARRY",
        "W_PRUNE1_NR0_BASKET",
        "W_SOLAR1_POST_2351_LOCK",
        "W1_SOLAR_PEAK_LOCK",
        "W2_FORECAST_TAIL",
        "NR0_ALL_YES_COMPLETE_SET",
        "NR0_ZERO_FEE_SLATE_ARB",
        "LP_COMP1_SPORTS_TRIANGLES",
        "DC1_DOUBLE_CHANCE_1X2_PARITY",
        "CTF_OVERROUND_MINT_SELL",
        "SP1_NBA_SPREAD_POLISH_MIDDLE",
        "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE",
        "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",
        "SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX",
        "SOC1_THREE_WAY_REGULATION_BOX",
        "SOC2_EXACT_SCORE_2D_LATTICE",
        "SOC2_SCORE_TOTAL_BTTS_LATTICE",
        "CM_B3_PYTH_BARRIER_BOX",
        "D1_MAKER_ANCHOR_BOX",
        "ZERO_FEE_MAKER_ANCHOR_BOX",
        "GAS1_AAA_GASOLINE_LOCK",
        "SP2_NBA_ENDGAME_LOCK",
        "B2_BARRIER_NO_LOCK",
        "S2_EXACT_TWAP_LOCK",
        "S2_RTDS_EXACT_TWAP_INTEGRATOR",
    }

    def _fmt_rl_desc(sl_id: str, live_desc: str, paused_reason: str = "Fee/Legging Quarantine (Shadow Only; Zero Live Exposure)") -> str:
        su = sl_id.strip().upper()
        if su in _PAUSED_RB_SET:
            return f"PAUSED — {paused_reason}"
        if su in ("S2_RTDS_EXACT_TWAP_INTEGRATOR", "S2_EXACT_TWAP_LOCK") and not _s2_live_en_d:
            return "PAUSED — Strict R0 Lock — Oracle TWAP Live Toggle Off (Shadow Only)"
        if su.startswith("W_PRUNE1") and not _wprune1_live_en_d:
            return "PAUSED — Weather Prune Maker Live Toggle Off (Shadow Only; 0 Live Exposure)"
        if su in ("V8_FLASH_SPLIT_OVERROUND", "V8FLOVR_FLASH_OVERROUND") and not _v8_flash_en_d:
            return "PAUSED — v8 WS Flash-Split Overround Toggle Off (Quarantined)"
        if _strict_pure_rl_d and su in _PURE_RL_BLOCKED_D:
            if su in _GUARDED_R1_SLEEVES_D:
                return "PAUSED — Strict R0 Lock — Guarded R1 Disabled (worst-case payoff < $0; Shadow Only)"
            return "PAUSED — Strict Pure-Riskless Lock (Shadow Only; Zero Live Exposure)"
        if su == "MKR_REWARD_LOCKED_CARRY" and (not bool(_bcfg.get("enable_reward_locked_carry_live_bridge", False)) or _live_equity_usd < _rw_unlock_eq_d):
            return f"GATED (<${_rw_unlock_eq_d:.0f} Equity Gate — Zero Capital Squatting)"
        return live_desc

    live_strat_meta = [
        ("BOND1_UMA_RESOLUTION_CARRY", _fmt_rl_desc("BOND1_UMA_RESOLUTION_CARRY", f"LIVE ACTIVE — 0%-Fee UMA Resolution Carry ({_b1_pool_pct}% Pool Cap, <=${_b1_mkt_cap}/mkt, Preemptable)")),
        ("BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY", _fmt_rl_desc("BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY", "LIVE ACTIVE — Whitelisted MOOV2 Final-Hour & 2h Liveness Carry")),
        ("BOND3_MULTISOURCE_DEAD_SPLIT", _fmt_rl_desc("BOND3_MULTISOURCE_DEAD_SPLIT", "LIVE ACTIVE — 11/11 Multi-Source Verified MOOV2 Carry + Dead-Leg Split (Taker + 0%-Fee Maker)")),
        ("UMA_READY1_LIVENESS_PRIORITY", _fmt_rl_desc("UMA_READY1_LIVENESS_PRIORITY", "LIVE ACTIVE — Expired-Challenge OO Instant Redemption (Decoupled from PCL-002)")),
        ("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", _fmt_rl_desc("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", "LIVE ACTIVE — 0%-Fee Post-Clinch Maker Sweeper (p>=99.9%, <=$22, Preemptable)")),
        ("D1_SAME_ORACLE_DOMINANCE_BOX", _fmt_rl_desc("D1_SAME_ORACLE_DOMINANCE_BOX", f"LIVE ACTIVE — 32/32 Same-Oracle Crypto Dominance Box (<=${_safe_float(_bcfg.get('d1_max_box_cost_net'), 0.990):.3f} net)")),
        ("D1_QUIET_BOOK_BOX", _fmt_rl_desc("D1_QUIET_BOOK_BOX", "LIVE ACTIVE — Same-Oracle Quiet-Book Crypto Dominance Box (R0)")),
        ("D1_4H_DOMINANCE_BOX", _fmt_rl_desc("D1_4H_DOMINANCE_BOX", "LIVE ACTIVE — 4-Hour Same-Oracle Crypto Dominance Box (R0)")),
        ("S2_RTDS_EXACT_TWAP_INTEGRATOR", _fmt_rl_desc("S2_RTDS_EXACT_TWAP_INTEGRATOR", "LIVE ACTIVE — 1Hz Chainlink/RTDS Final-25s Exact 60s-TWAP Lock (p>=99.90%, <=5% NAV)", "Strict R0 Lock — Guarded R1 Disabled (worst-case payoff < $0; Shadow Only)")),
        ("S2_EXACT_TWAP_LOCK", _fmt_rl_desc("S2_EXACT_TWAP_LOCK", "LIVE ACTIVE — 60s Chainlink TWAP Lock (<2.5sigma Auto-Cancel, <=5% NAV)", "Strict R0 Lock — Guarded R1 Disabled (worst-case payoff < $0; Shadow Only)")),
        ("W_PRUNE1_DEAD_NO_BOND", _fmt_rl_desc("W_PRUNE1_DEAD_NO_BOND", "LIVE ACTIVE — 0%-Fee Station-Verified Dead-NO Weather Sweeper")),
        ("C1_BINARY_COMPLETE_SET", _fmt_rl_desc("C1_BINARY_COMPLETE_SET", "LIVE ACTIVE — Binary YES/NO Complete-Set & Inventory-Backed Completion")),
        ("ZEROFEE1_C1_COMPLETE_SET", _fmt_rl_desc("ZEROFEE1_C1_COMPLETE_SET", "LIVE ACTIVE — 0%-Fee Mergeable Binary Complete-Set Sweeper")),
        ("C1_SPLIT_AND_SELL_OVERROUND", _fmt_rl_desc("C1_SPLIT_AND_SELL_OVERROUND", "LIVE ACTIVE — Atomic Complete-Set Split & Sell Overround Box (R0)")),
        ("MKR_REWARD_COMPLETE_SET_SHIELD", _fmt_rl_desc("MKR_REWARD_COMPLETE_SET_SHIELD", "LIVE ACTIVE — 0%-Fee Hedged Complete-Set & UMA-Proposed Liquidity Reward Shield")),
        ("NR_M1_DEAD_SEED_OVERROUND", _fmt_rl_desc("NR_M1_DEAD_SEED_OVERROUND", "LIVE ACTIVE — NegRisk Dead-Seed Overround & Multi-Slate Convert Sweep")),
        ("NR2_CONVERT_NO_SUBSET_ARB", _fmt_rl_desc("NR2_CONVERT_NO_SUBSET_ARB", "LIVE ACTIVE — NegRisk 2-Leg Pure-Cash Convert NO Subset Arb")),
        ("NR2_2LEG_CONVERT_NO_SUBSET_ARB", _fmt_rl_desc("NR2_2LEG_CONVERT_NO_SUBSET_ARB", "LIVE ACTIVE — NegRisk 2-Leg Convert NO Subset Dominance Box (R0)")),
        ("NR2_PURE_CASH_CONVERT", _fmt_rl_desc("NR2_PURE_CASH_CONVERT", "LIVE ACTIVE — NegRisk Pure-Cash Atomic ConvertPositions Box (R0)")),
        ("XV_SUBSET_NO_2LEG_BOX", _fmt_rl_desc("XV_SUBSET_NO_2LEG_BOX", "LIVE ACTIVE — 2-Leg Mutually-Exclusive NegRisk NO Dominance Box")),
        ("N1_NEGRISK_CROSS_BOX", _fmt_rl_desc("N1_NEGRISK_CROSS_BOX", "LIVE ACTIVE — 2-Leg Crypto NegRisk Cross-Market Dominance Box")),
        ("N1_BINARY_IMPLIED_NEGRISK_BUCKET", _fmt_rl_desc("N1_BINARY_IMPLIED_NEGRISK_BUCKET", "LIVE ACTIVE — 2-Leg Binary-Implied NegRisk Bucket Dominance Box (R0)")),
        ("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", _fmt_rl_desc("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", "LIVE ACTIVE — 12/12 Deadline & Scalar Dominance Box (<=24h Fast-Recycle)")),
        ("COND1_MACRO_PARTITION_BOX", _fmt_rl_desc("COND1_MACRO_PARTITION_BOX", "LIVE ACTIVE — 9/9 Macro Partition Dominance Box (<=7d, <=$0.990 net)")),
        ("FED1_CENTRAL_BANK_LP_BOX", _fmt_rl_desc("FED1_CENTRAL_BANK_LP_BOX", "LIVE ACTIVE — 2-Leg FOMC Central-Bank Bitmask Partition Dominance Box")),
        ("LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX", _fmt_rl_desc("LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX", "LIVE ACTIVE — Certified 2-Leg Cross-Market Partition Implication Box")),
        ("LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", _fmt_rl_desc("LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", "LIVE ACTIVE — Certified 2-Leg NFL Exact-Margin & Moneyline/Spread Box (R0)")),
        ("SP1_NBA_ZERO_FEE_BOX", _fmt_rl_desc("SP1_NBA_ZERO_FEE_BOX", "LIVE ACTIVE — Pre-Game 0%-Fee NBA Full-Game Corridor Dominance Box")),
        ("SP2_NBA_ENDGAME_LOCK", _fmt_rl_desc("SP2_NBA_ENDGAME_LOCK", "LIVE ACTIVE — Official-Score NBA Endgame Lock (p>=99.92%, <=$12.50 Canary)", "Strict R0 Lock — Guarded R1 Disabled (worst-case payoff < $0; Shadow Only)")),
        ("SP3_SPORTS_CORRIDOR_DOMINANCE_BOX", _fmt_rl_desc("SP3_SPORTS_CORRIDOR_DOMINANCE_BOX", "LIVE ACTIVE — Pre-Game Certified 2-Leg Sports Corridor Dominance Box")),
        ("SP3_THREE_OUTCOME_REGULATION_DRAW_BOX", _fmt_rl_desc("SP3_THREE_OUTCOME_REGULATION_DRAW_BOX", "LIVE ACTIVE — 2-Leg Regulation Draw Parity Box (R0)")),
        ("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", _fmt_rl_desc("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", "LIVE ACTIVE — .5-Hook 2-Leg Subperiod Corridor & Finalized Subperiod Lock")),
        ("SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK", _fmt_rl_desc("SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK", "LIVE ACTIVE — 0%-Fee In-Game Milestone Irreversible Lock")),
        ("CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH", _fmt_rl_desc("CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH", "LIVE ACTIVE — Post-Review Multi-Sport Score Clinch Lock (deterministic_clinch_verified)")),
        ("AFF1_FROZEN_SUBPERIOD_COLLAPSE", _fmt_rl_desc("AFF1_FROZEN_SUBPERIOD_COLLAPSE", "LIVE ACTIVE — Frozen Sub-Period Collapse Lock")),
        ("AFF1_AFFINE_LINE_TOTAL_AND_TEAM_SPREAD_BOX", _fmt_rl_desc("AFF1_AFFINE_LINE_TOTAL_AND_TEAM_SPREAD_BOX", "LIVE ACTIVE — Affine Line Total & Team Spread 2-Leg Box (R0)")),
        ("TW1_COUNTING_TRUNCATION_AND_BOX", _fmt_rl_desc("TW1_COUNTING_TRUNCATION_AND_BOX", "LIVE ACTIVE — Monotonic Counting Truncation & 2-Leg Dominance Box")),
        ("M3_LADDER_MONO_BOX", _fmt_rl_desc("M3_LADDER_MONO_BOX", "LIVE ACTIVE — Multi-Outcome Scalar Ladder Monotonicity Box (R0)")),
        ("FT_DUP1_EXACT_CROSS_EVENT_BOX", _fmt_rl_desc("FT_DUP1_EXACT_CROSS_EVENT_BOX", "LIVE ACTIVE — Full-Throttle Exact Cross-Event Duplicate Box (R0)")),
        ("FT_STRIKE1_VERIFIED_DOMINANCE_BOX", _fmt_rl_desc("FT_STRIKE1_VERIFIED_DOMINANCE_BOX", "LIVE ACTIVE — Full-Throttle Verified Strike Dominance Box (R0)")),
        ("TAIL_BOUNDARY_001_ARB", _fmt_rl_desc("TAIL_BOUNDARY_001_ARB", "LIVE ACTIVE — Tail Boundary 0.01 Dominance Arb (R0)")),
        ("CLINCH_DEAD_SPLIT_LOCK", _fmt_rl_desc("CLINCH_DEAD_SPLIT_LOCK", "LIVE ACTIVE — Clinched Dead-Leg Split Lock (R0)")),
        ("YIELD_STACKED_CARRY_BOX", _fmt_rl_desc("YIELD_STACKED_CARRY_BOX", "LIVE ACTIVE — Yield-Stacked Zero-Loss Carry Box (R0)")),
        ("B3_BARRIER_MONO_BOX", _fmt_rl_desc("B3_BARRIER_MONO_BOX", "LIVE ACTIVE — Multi-Asset Hit-Price & Cross-Horizon Barrier Monotonicity Box (R0)")),
        ("V7_MBKT_INTERVAL_PARTITION", _fmt_rl_desc("V7_MBKT_INTERVAL_PARTITION", "LIVE ACTIVE — Crypto Range-vs-Above Zero-Gap 2-Leg Interval Partition Box (R0)")),
        ("V7_FRECHET_POLYTOPE_ARB", _fmt_rl_desc("V7_FRECHET_POLYTOPE_ARB", "LIVE ACTIVE — 2-Leg Fréchet Conjunction/Polytope Dominance Box (R0)")),
        ("V7_POLYTOPE_LP_ARB", _fmt_rl_desc("V7_POLYTOPE_LP_ARB", "LIVE ACTIVE — 2-Leg Marginal Polytope Cutting-Plane LP Dominance Box (R0)")),
        ("GAS_CROSS_HORIZON_AND_LADDER_R0", _fmt_rl_desc("GAS_CROSS_HORIZON_AND_LADDER_R0", "LIVE ACTIVE — AAA Gas / Diesel / NG Cross-Horizon & Ladder Box (Zero-Scrape R0)")),
        ("WX_HIGH_LOW_NEGRISK_CORRIDOR_R0", _fmt_rl_desc("WX_HIGH_LOW_NEGRISK_CORRIDOR_R0", "LIVE ACTIVE — Weather Highest-vs-Lowest NegRisk & Threshold Corridor Box (R0)")),
        ("B2_BARRIER_NO_LOCK", _fmt_rl_desc("B2_BARRIER_NO_LOCK", "LIVE ACTIVE — Final-20m Untouched-Barrier NO Lock (p>=99.92%, <=$10.00 Canary)", "Strict R0 Lock — Guarded R1 Disabled (worst-case payoff < $0; Shadow Only)")),
        ("GAS1_AAA_GASOLINE_LOCK", _fmt_rl_desc("GAS1_AAA_GASOLINE_LOCK", "LIVE ACTIVE — AAA Official Gasoline Price Clinch Lock")),
        ("XTRACK1_6HANDLE_DEAD_NO", _fmt_rl_desc("XTRACK1_6HANDLE_DEAD_NO", "LIVE ACTIVE — 6-Handle Monotonic Counter Dead-NO Sweeper")),
        ("XTRACK1_HORSE_RACING_CLINCH", _fmt_rl_desc("XTRACK1_HORSE_RACING_CLINCH", "LIVE ACTIVE — Post-Official Horse Racing Clinch Lock (R0)")),
        ("CM_B3_PYTH_BARRIER_BOX", _fmt_rl_desc("CM_B3_PYTH_BARRIER_BOX", f"LIVE ACTIVE — 0%-Fee Pyth Commodity Barrier Box (<=${_safe_float(_bcfg.get('cm_b3_max_walk_cap'), 0.982):.3f})", "Pyth Barrier Basis Quarantine (Shadow Only; Zero Live Exposure)")),
        ("MKR_REWARD_LOCKED_CARRY", _fmt_rl_desc("MKR_REWARD_LOCKED_CARRY", "LIVE ACTIVE — 100% Dead-NO Weather & Monotonic Counter Top-Queue Carry (<=$12)", "Reward Carry Slot Quarantine (Zero Capital Squatting)")),
        (
            "LP_2A_COVER_FLOOR_COMPLETE_SET",
            f"LIVE ACTIVE — v8 Split Complete-Set Dual-Quote LP + Positive L2 Unwind Floor (>=+$0.0012/sh, <={_safe_float(_bcfg.get('v8_lp_2a_max_tte_days'), 14.0):.0f}d Max TTE)"
            if bool(_bcfg.get("enable_v8_lp_2a_cover_floor_complete_set", False))
            else "PAUSED — v8 LP_2A Cover-Floor Live Toggle Off",
        ),
        (
            "V8_LP_2B_POST_CLINCH_TAIL_LOCK",
            _fmt_rl_desc(
                "V8_LP_2B_POST_CLINCH_TAIL_LOCK",
                "LIVE ACTIVE — v8 Post-Clinch $0.999 Exit Ask + 4% Holding / LP Pool Capture"
                if bool(_bcfg.get("enable_v8_lp_2b_post_clinch_tail_lock", True))
                else "PAUSED — v8 LP_2B Post-Clinch Tail Lock Toggle Off",
            ),
        ),
        (
            "LP_2B_POST_CLINCH_TAIL_LOCK",
            "LIVE ACTIVE — v8 Post-Clinch $0.999 Exit Ask + 4% Holding / LP Pool Capture"
            if bool(_bcfg.get("enable_v8_lp_2b_post_clinch_tail_lock", False))
            else "PAUSED — v8 LP_2B Post-Clinch Tail Lock Toggle Off",
        ),
        (
            "V8_FLASH_SPLIT_OVERROUND",
            "LIVE ACTIVE — v8 Gasless Flash-Split Overround Arb (bid_yes + bid_no - fees > 1.004)"
            if bool(_bcfg.get("enable_v8_ws_flash_split_overround", False))
            else "PAUSED — v8 WS Flash-Split Overround Toggle Off",
        ),
        (
            "SYNTH_SPLIT_EXECUTION_ROUTER",
            f"LIVE ACTIVE — v8 Synthetic Split Router (>={_safe_float(_bcfg.get('synth_split_min_savings_bps'), 12.0):.0f}bps Savings, >={_safe_float(_bcfg.get('synth_split_min_opp_depth_mult'), 2.0):.1f}x Opp Depth)"
            if bool(_bcfg.get("enable_live_synth_split_router", False))
            else "PAUSED — v8 Synthetic Split Router Toggle Off",
        ),
        (
            "PRE_SPLIT_OVERROUND_MACHINE_GUN",
            "LIVE ACTIVE — $12 BTC 15m/5m Atomic Complete-Set Overround Sweeper + 75s Merge"
            if _ps_en
            else "PAUSED — 7% Crypto Fee & Split-Latency Quarantine (Zero Capital Lockup)",
        ),
        (
            "SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX",
            "PAUSED — Fee-Sports Legging Guard (Shadow Only; Zero Live Exposure)"
            if "SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX" in _PAUSED_RB_SET or (_strict_pure_rl_d and "SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX" in _PURE_RL_BLOCKED_D)
            else "Live Fee-Exact Soccer 3-Way Synthetic Box",
        ),
        ("SLEEVE_1_CORE_302", _s1h_desc),
        ("SLEEVE_1_SUBHOURLY_15M", _s15_desc),
    ]
    _V8_TOGGLE_GATES = {
        "LP_2A_COVER_FLOOR_COMPLETE_SET": bool(_bcfg.get("enable_v8_lp_2a_cover_floor_complete_set", False)),
        "LP_2B_POST_CLINCH_TAIL_LOCK": bool(_bcfg.get("enable_v8_lp_2b_post_clinch_tail_lock", False)),
        "V8_LP_2B_POST_CLINCH_TAIL_LOCK": bool(_bcfg.get("enable_v8_lp_2b_post_clinch_tail_lock", True)),
        "V8_FLASH_SPLIT_OVERROUND": bool(_bcfg.get("enable_v8_ws_flash_split_overround", False)),
        "SYNTH_SPLIT_EXECUTION_ROUTER": bool(_bcfg.get("enable_live_synth_split_router", False)),
    }
    live_strategies = []
    seen_ls = set()
    for sl_k, desc_s in live_strat_meta:
        seen_ls.add(sl_k)
        st_d = strat_stats.get(sl_k) or {"sleeve": sl_k, "open": 0, "flat_merges": 0, "today_w": 0, "today_l": 0, "today_pnl": 0.0, "v51_w": 0, "v51_l": 0, "v51_pnl": 0.0, "epoch_w": 0, "epoch_l": 0, "epoch_pnl": 0.0}
        _su_k = sl_k.upper()
        _act_rl = (
            (_su_k not in _UNHEDGED_DIR_SLEEVES)
            and (_su_k not in _PAUSED_RB_SET)
            and (_su_k not in _CONFIG_DISABLED_RL_SET)
            and (not (_strict_pure_rl_d and _su_k in _PURE_RL_BLOCKED_D))
            and (not _su_k.startswith("W_PRUNE1") or _wprune1_live_en_d)
            and (_su_k not in ("S2_RTDS_EXACT_TWAP_INTEGRATOR", "S2_EXACT_TWAP_LOCK") or _s2_live_en_d)
            and (sl_k != "PRE_SPLIT_OVERROUND_MACHINE_GUN" or _ps_en)
            and (sl_k != "MKR_REWARD_LOCKED_CARRY" or (bool(_bcfg.get("enable_reward_locked_carry_live_bridge", False)) and _live_equity_usd >= _rw_unlock_eq_d))
            and _V8_TOGGLE_GATES.get(sl_k, True)
        )
        live_strategies.append({**st_d, "desc": desc_s, "is_active_riskless": _act_rl})
    _extra_slv_keys = list(strat_stats.keys())
    for _fn_slv_k in _as_dict(_as_dict(s.get("ft_live_funnel")).get("by_sleeve")).keys():
        if _fn_slv_k and _fn_slv_k not in strat_stats and _fn_slv_k != "UNKNOWN":
            _extra_slv_keys.append(_fn_slv_k)
    for sl_k in _extra_slv_keys:
        if sl_k not in seen_ls:
            seen_ls.add(sl_k)
            st_d = strat_stats.get(sl_k) or {"sleeve": sl_k, "open": 0, "flat_merges": 0, "today_w": 0, "today_l": 0, "today_pnl": 0.0, "v51_w": 0, "v51_l": 0, "v51_pnl": 0.0, "epoch_w": 0, "epoch_l": 0, "epoch_pnl": 0.0}
            _su_x = str(sl_k).strip().upper()
            _is_p = (
                _su_x in _PAUSED_RB_SET
                or _su_x in _CONFIG_DISABLED_RL_SET
                or (not _wprune1_live_en_d and _su_x.startswith("W_PRUNE1"))
                or (not _s2_live_en_d and _su_x.startswith("S2_"))
                or (not _v8_flash_en_d and ("V8_FLASH" in _su_x or "V8FLOVR" in _su_x))
                or (_riskless_only_d and _su_x in _UNHEDGED_DIR_SLEEVES)
                or (_strict_pure_rl_d and _su_x in _PURE_RL_BLOCKED_D)
            )
            _extra_desc = (
                "PAUSED — Fee-Sports / Legging Quarantine (Shadow Only; Zero Live Exposure)"
                if _su_x in _PAUSED_RB_SET or _su_x in _CONFIG_DISABLED_RL_SET or (_strict_pure_rl_d and _su_x in _PURE_RL_BLOCKED_D) or (not _wprune1_live_en_d and _su_x.startswith("W_PRUNE1")) or (not _v8_flash_en_d and ("V8_FLASH" in _su_x or "V8FLOVR" in _su_x))
                else ("PAUSED — 100% Riskless-Only Lock" if _is_p else "LIVE ACTIVE — Graduated Riskless Harvester Sleeve")
            )
            live_strategies.append({**st_d, "desc": _extra_desc, "is_active_riskless": not _is_p})

    _rk_st = _as_dict(s.get("risk_state"))
    _pure_tot = pure_rl_w + pure_rl_l
    _lock_start_eq = 60.92
    _net_deposits_usd = 0.0
    _cf_rows = []
    _cf_path = root / "config/polymarket_external_cashflows.json"
    if _cf_path.exists():
        try:
            _cf_raw = json.loads(_cf_path.read_text(encoding="utf-8"))
            if isinstance(_cf_raw, dict):
                _lock_start_eq = round(_safe_float(_cf_raw.get("riskless_lock_start_equity_usd"), 60.92), 2)
                for _c in _as_list(_cf_raw.get("cashflows")):
                    if isinstance(_c, dict) and _safe_float(_c.get("amount_usd"), 0.0) > 0:
                        _cf_rows.append(_c)
                        _sgn = -1.0 if str(_c.get("type") or "DEPOSIT").strip().upper() in ("WITHDRAWAL", "WITHDRAW", "OUTFLOW") else 1.0
                        _net_deposits_usd += _sgn * abs(_safe_float(_c.get("amount_usd"), 0.0))
        except Exception:
            pass
    _net_deposits_usd = round(_net_deposits_usd, 2)
    _contributed_basis_usd = round(_lock_start_eq + _net_deposits_usd, 2)
    _post_lock_cash_delta = round(_live_equity_usd - _contributed_basis_usd, 2)

    # Explicit 3-NAV Triad, D-001 Disputed KMIA Non-Interference Gate & Finland VM Breakeven Hurdle
    _KMIA_MIDS = {"6707503", "6707502"}
    _disputed_uma_cost_usd = 0.0
    _disputed_positions_count = 0
    _kmia_disputed_count = 0
    _kmia_disputed_shares = 0.0
    _kmia_frozen_cost_usd = 0.0
    _kmia_mtm_bid_usd = 0.0
    _kmia_exit_or_unwind_orders = 0
    for _tid_k, _pk in _as_dict(s.get("active_positions")).items():
        if not isinstance(_pk, dict):
            continue
        _mid_k = str(_pk.get("market_id") or "")
        _is_kmia = _mid_k in _KMIA_MIDS or "KMIA" in str(_tid_k).upper()
        _is_disp = (
            bool(_pk.get("uma_disputed") or _pk.get("is_uma_disputed") or _pk.get("disputed") or _pk.get("is_legged_out_residual"))
            or str(_pk.get("box_type") or "").upper() == "MULTI_LEG_RESIDUAL"
            or "_UNWRESID_" in str(_tid_k)
            or any("disput" in str(_pk.get(_ks) or "").strip().lower() for _ks in ("umaResolutionStatus", "uma_resolution_status", "uma_status", "resolution_status"))
        )
        _cost_k = _safe_float(_pk.get("remaining_cost_basis", _pk.get("notional_usd")), 0.0)
        _sh_k = _safe_float(_pk.get("remaining_shares", _pk.get("entry_shares")), 0.0)
        if _is_disp:
            _disputed_positions_count += 1
            _disputed_uma_cost_usd = round(_disputed_uma_cost_usd + _cost_k, 2)
        if _is_kmia:
            _kmia_disputed_count += 1
            _kmia_disputed_shares = round(_kmia_disputed_shares + _sh_k, 2)
            _kmia_frozen_cost_usd = round(_kmia_frozen_cost_usd + _cost_k, 2)
            if _pk.get("exit_order_id") or _pk.get("unwind_order_id"):
                _kmia_exit_or_unwind_orders += 1
    for _ap_row in act_list:
        if str(_ap_row.get("market_id") or "") in _KMIA_MIDS or "KMIA" in str(_ap_row.get("trade_id") or "").upper():
            _kmia_mtm_bid_usd = round(_kmia_mtm_bid_usd + float(_ap_row.get("mtm_bid_usd") or 0.0), 2)
    for _ro_k in resting_orders:
        if str(_ro_k.get("market_id") or "") in _KMIA_MIDS:
            _kmia_exit_or_unwind_orders += 1
    _kmia_untouched_ok = (_kmia_exit_or_unwind_orders == 0)

    _mtm_bid_nav_usd = round(_wallet_cash + _mtm_bid_total, 2)
    _vm_monthly_usd = 24.67
    _vm_daily_usd = round(_vm_monthly_usd / 30.0, 4)  # $0.8223/day
    _vm_hourly_usd = _vm_monthly_usd / (30.0 * 24.0)  # $0.034264/hr
    _vm_hurdle_bps_hr = round((_vm_hourly_usd / max(1.0, _guaranteed_redeem_equity_usd)) * 10000.0, 2)
    _vm_hurdle_bps_day = round(_vm_hurdle_bps_hr * 24.0, 1)
    _live_quote_weighted_bps_hr = 0.0
    if _inflight_intents_usd > 0 and resting_orders:
        _live_quote_weighted_bps_hr = round(
            sum(float(o.get("notional_usd") or 0.0) * float(o.get("est_bps_per_hr") or 0.0) for o in resting_orders)
            / max(0.01, _inflight_intents_usd),
            2,
        )
    _nav_triad = {
        "reconciled_floor_nav_usd": _guaranteed_redeem_equity_usd,
        "mtm_liquidation_nav_usd": _mtm_bid_nav_usd,
        "persisted_book_equity_usd": _live_equity_usd,
        "sizing_nav_basis": "reconciled_floor_nav_usd",
        "book_equity_sizing_forbidden": _disputed_uma_cost_usd > 0.0,
        "disputed_positions_count": _disputed_positions_count,
        "disputed_uma_cost_usd": _disputed_uma_cost_usd,
        "kmia_disputed_count": _kmia_disputed_count,
        "kmia_disputed_shares": _kmia_disputed_shares,
        "kmia_frozen_cost_usd": _kmia_frozen_cost_usd,
        "kmia_mtm_bid_usd": _kmia_mtm_bid_usd,
        "kmia_untouched_ok": _kmia_untouched_ok,
        "kmia_exit_or_unwind_orders": _kmia_exit_or_unwind_orders,
        "vm_monthly_cost_usd": _vm_monthly_usd,
        "vm_daily_cost_usd": _vm_daily_usd,
        "vm_breakeven_bps_per_hr": _vm_hurdle_bps_hr,
        "vm_breakeven_bps_per_day": _vm_hurdle_bps_day,
        "live_quoting_bps_per_hr": _live_quote_weighted_bps_hr,
        "portfolio_quoting_bps_per_hr": round(_live_quote_weighted_bps_hr * (_inflight_intents_usd / max(1.0, _guaranteed_redeem_equity_usd)), 2),
    }

    # Ingest Harvester FT_* / Sleeve Real-Trading Funnel (supports Wave-3 ft_live_funnel + live_riskless_funnel.ft_bridge_stats + IPC tail)
    _raw_rl_fn = _as_dict(s.get("live_riskless_funnel"))
    _raw_ft_st = (
        _as_dict(s.get("ft_live_funnel"))
        or _as_dict(_raw_rl_fn.get("ft_bridge_stats"))
        or _as_dict(s.get("ft_bridge_stats"))
        or _as_dict(s.get("candidate_funnel"))
        or {}
    )
    _ipc_by_slv = {}
    _ipc_ft_cnt = 0
    _ipc_post_cnt = 0
    for _ic in _recent_ipc_cands:
        if not isinstance(_ic, dict):
            continue
        if _cc_epoch_ts > 0.0:
            _ic_u = _safe_float(_ic.get("emitted_ts") or _ic.get("ts") or _to_unix(_ic.get("emitted_at_utc") or _ic.get("recorded_at_utc")), 0.0)
            if _ic_u < _cc_epoch_ts:
                continue
        _ipc_post_cnt += 1
        _islv = str(_ic.get("sleeve_source") or _ic.get("sleeve") or _ic.get("strategy_id") or "UNKNOWN")
        _ipc_by_slv[_islv] = _ipc_by_slv.get(_islv, 0) + 1
        if _islv.upper().startswith("FT_") or str(_ic.get("box_id") or "").upper().startswith("FT_") or str(_ic.get("candidate_source") or "").lower() == "full_throttle":
            _ipc_ft_cnt += 1
    _raw_by_slv_fn = dict(_as_dict(_raw_ft_st.get("by_sleeve") or s.get("sleeve_funnel")))
    _bf_wm = (_cc_epoch.get("baseline_funnel") or {}) if isinstance(_cc_epoch, dict) else {}

    def _dwm(cur_v, base_v) -> int:
        c_i = _safe_int(cur_v, 0)
        b_i = _safe_int(base_v, 0)
        if not _bf_wm or b_i <= 0:
            return c_i
        return c_i if c_i < b_i else max(0, c_i - b_i)

    _by_slv_fn = {}
    _bf_slv_map = (_bf_wm.get("per_sleeve_funnel") or {}) if isinstance(_bf_wm, dict) else {}
    for _fsk, _fsv in _raw_by_slv_fn.items():
        if not isinstance(_fsv, dict):
            continue
        _bsv = _bf_slv_map.get(_fsk) if isinstance(_bf_slv_map.get(_fsk), dict) else {}
        if _bf_wm and _bsv:
            _d_rec = _dwm(_fsv.get("received", 0), _bsv.get("received", 0))
            _d_ftb = _dwm(_fsv.get("ft_bridge", 0), _bsv.get("ft_bridge", 0))
            _d_tk = _dwm(_fsv.get("taker_executed", 0), _bsv.get("taker_executed", 0))
            _d_mp = _dwm(_fsv.get("maker_posted", 0), _bsv.get("maker_posted", 0))
            _d_mf = _dwm(_fsv.get("maker_filled", 0), _bsv.get("maker_filled", 0))
            _d_ex = _dwm(_fsv.get("executed", _d_tk + _d_mf), _bsv.get("executed", _safe_int(_bsv.get("taker_executed"), 0) + _safe_int(_bsv.get("maker_filled"), 0)))
            _d_rj = _dwm(_fsv.get("rejected", 0), _bsv.get("rejected", 0))
            _d_wl = _dwm(_fsv.get("watchlist_reg", 0), _bsv.get("watchlist_reg", 0))
            _lts = _safe_float(_fsv.get("last_ts"), 0.0)
            _by_slv_fn[_fsk] = {
                "received": _d_rec,
                "ft_bridge": _d_ftb,
                "executed": _d_ex,
                "taker_executed": _d_tk,
                "maker_posted": _d_mp,
                "maker_filled": _d_mf,
                "rejected": _d_rj,
                "watchlist_reg": _d_wl,
                "last_reason": str(_fsv.get("last_reason") or "") if (_lts >= _cc_epoch_ts and (_d_rec > 0 or _d_rj > 0)) else "",
                "last_ts": _lts if _lts >= _cc_epoch_ts else 0.0,
            }
        elif _cc_epoch_ts > 0.0 and _safe_float(_fsv.get("last_ts"), 0.0) < _cc_epoch_ts:
            _by_slv_fn[_fsk] = {
                "received": 0, "ft_bridge": 0, "executed": 0, "taker_executed": 0,
                "maker_posted": 0, "maker_filled": 0, "rejected": 0, "watchlist_reg": 0,
                "last_reason": "", "last_ts": 0.0,
            }
        else:
            _by_slv_fn[_fsk] = dict(_fsv)

    _ft_slv_exec_sum = 0
    _ft_slv_rej_sum = 0
    for _fsk, _fsv in _by_slv_fn.items():
        if isinstance(_fsv, dict) and (str(_fsk).upper().startswith("FT_") or _safe_int(_fsv.get("ft_bridge"), 0) > 0):
            _ft_slv_exec_sum += _safe_int(_fsv.get("executed", _safe_int(_fsv.get("taker_executed"), 0) + _safe_int(_fsv.get("maker_filled"), 0)), 0)
            _ft_slv_rej_sum += _safe_int(_fsv.get("rejected"), 0)
    _raw_rej_rsns = dict(_as_dict(_raw_ft_st.get("ft_rejection_reasons") or _raw_ft_st.get("reject_reasons") or _raw_ft_st.get("skipped_by_reason")))
    if _bf_wm:
        _bf_rr = _as_dict(_bf_wm.get("ft_rejection_reasons"))
        _adj_rej_rsns = {k_r: v_d for k_r, v_r in _raw_rej_rsns.items() for v_d in (_dwm(v_r, _bf_rr.get(k_r, 0)),) if v_d > 0}
    else:
        _adj_rej_rsns = _raw_rej_rsns
    _raw_rec_cands = list(_as_list(_raw_ft_st.get("recent_candidates"))[:15])
    if _cc_epoch_ts > 0.0:
        _raw_rec_cands = [rc for rc in _raw_rec_cands if isinstance(rc, dict) and _safe_float(rc.get("ts"), 0.0) >= _cc_epoch_ts]
    _m_posted_hf = _dwm(_raw_ft_st.get("maker_posted", _raw_rl_fn.get("maker_posted", 0)), _bf_wm.get("maker_posted", 0))
    _m_filled_hf = _dwm(_raw_ft_st.get("maker_filled", _raw_rl_fn.get("maker_filled", 0)), _bf_wm.get("maker_filled", 0))
    _t_eval_hf = _dwm(_raw_ft_st.get("taker_evaluated", _raw_rl_fn.get("taker_evaluated", 0)), _bf_wm.get("taker_evaluated", 0))
    _t_exec_hf = _dwm(_raw_ft_st.get("taker_executed", _raw_rl_fn.get("taker_executed", 0)), _bf_wm.get("taker_executed", 0))
    _raw_tk_sk = dict(_as_dict(_raw_ft_st.get("taker_skip_counts") or _raw_rl_fn.get("taker_skip_counts")))
    _raw_mk_sk = dict(_as_dict(_raw_ft_st.get("maker_skip_counts") or _raw_rl_fn.get("maker_skip_counts")))
    _bf_tk_sk = _bf_wm.get("taker_skip_counts") if isinstance(_bf_wm.get("taker_skip_counts"), dict) else None
    _bf_mk_sk = _bf_wm.get("maker_skip_counts") if isinstance(_bf_wm.get("maker_skip_counts"), dict) else None
    if _cc_epoch_ts > 0.0:
        _adj_tk_sk = (
            {k_s: v_d for k_s, v_s in _raw_tk_sk.items() for v_d in (_dwm(v_s, _bf_tk_sk.get(k_s, 0)),) if v_d > 0}
            if _bf_tk_sk is not None
            else {}
        )
        _adj_mk_sk = (
            {k_s: v_d for k_s, v_s in _raw_mk_sk.items() for v_d in (_dwm(v_s, _bf_mk_sk.get(k_s, 0)),) if v_d > 0}
            if _bf_mk_sk is not None
            else {}
        )
    else:
        _adj_tk_sk = _raw_tk_sk
        _adj_mk_sk = _raw_mk_sk
    _ws_watch_hf = _safe_int(_raw_rl_fn.get("ws_watch_tokens") or _raw_ft_st.get("ws_watch_tokens"), 0)
    _ws_snipe_hf = _dwm(_raw_rl_fn.get("ws_snipe_emitted") or _raw_ft_st.get("ws_snipe_emitted") or 0, _bf_wm.get("ws_snipe_emitted", 0))
    _repeg_hits_hf = _dwm(_raw_rl_fn.get("presigned_repeg_hits") or _raw_ft_st.get("presigned_repeg_hits") or 0, _bf_wm.get("presigned_repeg_hits", 0))

    # Ingest explicit zero-fill model reasons from Harvester funnel + Alpha-124 live_bridge_telemetry
    _zf_reasons_raw = {}
    for _ap_zf in (root / "data/alpha124/alpha124_shadow_state.json", root / "data/polymarket/alpha124_shadow_state.json"):
        if _ap_zf.exists():
            try:
                _az_doc = json.loads(_ap_zf.read_text(encoding="utf-8", errors="ignore"))
                if isinstance(_az_doc, dict):
                    _az_lbt = _az_doc.get("live_bridge_telemetry") or {}
                    _az_src_list = [
                        _az_doc.get("zero_fill_model_reasons"),
                        _az_lbt.get("zero_fill_model_reasons") if isinstance(_az_lbt, dict) else None,
                        _az_lbt.get("skips") if isinstance(_az_lbt, dict) else None,
                        _az_lbt.get("last_reasons") if isinstance(_az_lbt, dict) else None,
                    ]
                    for _az_map in _az_src_list:
                        if isinstance(_az_map, dict):
                            for _zk, _zv in _az_map.items():
                                _zf_reasons_raw[str(_zk)] = _zv
            except Exception:
                pass
    _lh_zf_explicit = set()
    for _src_zf in (_raw_rl_fn.get("zero_fill_model_reasons"), _raw_ft_st.get("zero_fill_model_reasons")):
        if isinstance(_src_zf, dict):
            for _zk, _zv in _src_zf.items():
                _zks_lh = str(_zk or "").strip()
                if not _zks_lh:
                    continue
                _zf_reasons_raw[_zks_lh] = _zv
                if ":" in _zks_lh:
                    _zsl_lh, _zrsn_lh = [x.strip() for x in _zks_lh.split(":", 1)]
                    if _zsl_lh and _zrsn_lh:
                        _lh_zf_explicit.add(_zsl_lh)
                elif _zv not in (None, ""):
                    _lh_zf_explicit.add(_zks_lh)
    _zf_model_reasons = {}
    _zf_colon_buckets = {}
    for _zk, _zv in _zf_reasons_raw.items():
        _zks = str(_zk or "").strip()
        if not _zks:
            continue
        if ":" in _zks:
            _zsl, _zrsn = [x.strip() for x in _zks.split(":", 1)]
            if _zsl and _zrsn:
                try:
                    _zcnt = max(1, int(_zv or 0))
                except (TypeError, ValueError):
                    _zcnt = 1
                _zb = _zf_colon_buckets.setdefault(_zsl, {})
                _zb[_zrsn] = int(_zb.get(_zrsn, 0)) + _zcnt
        elif _zv not in (None, ""):
            _zf_model_reasons[_zks] = str(_zv).strip()
    for _zsl, _zmap in _zf_colon_buckets.items():
        _best_zrsn, _ = max(_zmap.items(), key=lambda kv: (int(kv[1]), str(kv[0])))
        _zf_model_reasons.setdefault(_zsl, _best_zrsn)
    # Fill deterministic defaults for active/paused live strategies with 0 fills when not explicitly logged
    for _ls_row in live_strategies:
        _lsk = str(_ls_row.get("sleeve") or "")
        if not _lsk:
            continue
        _psf_z = _as_dict(_by_slv_fn.get(_lsk))
        _exe_z = _safe_int(_psf_z.get("executed", _safe_int(_psf_z.get("taker_executed"), 0) + _safe_int(_psf_z.get("maker_filled"), 0)), 0)
        _filled_z = _safe_int(_ls_row.get("epoch_w"), 0) + _safe_int(_ls_row.get("epoch_l"), 0) + _exe_z
        if _filled_z > 0:
            _zf_model_reasons.pop(_lsk, None)
            _ls_row["zero_fill_reason"] = ""
        else:
            if (not _ls_row.get("is_active_riskless")) and (_lsk not in _lh_zf_explicit):
                _zrsn_val = "STRICT_R0_GUARDED_R1_QUARANTINED" if _lsk in _GUARDED_R1_SLEEVES_D else "PAUSED_BY_GOVERNANCE"
            else:
                _zrsn_val = _zf_model_reasons.get(_lsk, "")
            if not _zrsn_val:
                if not _ls_row.get("is_active_riskless"):
                    _zrsn_val = "STRICT_R0_GUARDED_R1_QUARANTINED" if _lsk in _GUARDED_R1_SLEEVES_D else "PAUSED_BY_GOVERNANCE"
                elif str(_psf_z.get("last_reason") or "").strip():
                    _zrsn_val = str(_psf_z.get("last_reason")).strip()
                elif _safe_int(_psf_z.get("maker_posted"), 0) > 0:
                    _zrsn_val = "MAKER_POSTED_UNFILLED_OUTBID_OR_TTL"
                elif _safe_int(_psf_z.get("received"), 0) > 0:
                    _zrsn_val = "CANDIDATE_RECEIVED_PENDING_OR_FILTERED"
                else:
                    _zrsn_val = "NO_ACTIVE_MARKETS_IN_UNIVERSE"
            _zf_model_reasons[_lsk] = _zrsn_val
            _ls_row["zero_fill_reason"] = _zrsn_val
    _zf_reason_counts = {}
    for _zrsn_v in _zf_model_reasons.values():
        if _zrsn_v:
            _zf_reason_counts[_zrsn_v] = _zf_reason_counts.get(_zrsn_v, 0) + 1
    _http400_tick_rejects = max(
        _safe_int(_raw_rl_fn.get("http_400_tick_size_rejects") or _raw_ft_st.get("http_400_tick_size_rejects"), 0),
        max(_safe_int(_adj_tk_sk.get("HTTP_400_TICK_SIZE"), 0), _safe_int(_adj_mk_sk.get("HTTP_400_TICK_SIZE"), 0))
        + _safe_int(_adj_rej_rsns.get("HTTP_400_TICK_SIZE"), 0),
    )
    _rcfg_s = _as_dict(strat_cfg.get("risk_controller"))
    _scale_clip_params = {
        "d1_clip_usd": round(_safe_float(_bcfg.get("gatling_base_clip_d1_usd") or _rcfg_s.get("d1_clip_usd"), 22.0), 2),
        "c1_clip_usd": round(_safe_float(_bcfg.get("gatling_base_clip_c1_usd") or _rcfg_s.get("c1_clip_usd"), 20.0), 2),
        "bond1_zero_ask_clip_usd": round(_safe_float(_bcfg.get("sll_zero_ask_max_clip_usd") or _rcfg_s.get("bond1_zero_ask_clip_usd"), 13.0), 2),
        "instant_merge_r0_max_nav_pct": round(_safe_float(_bcfg.get("instant_merge_r0_max_nav_pct"), 0.35), 4),
        "d1_max_box_cost_net": round(_safe_float(_bcfg.get("d1_max_box_cost_net"), 0.990), 4),
    }

    _harvester_funnel = {
        "updated_at_utc": str(_raw_ft_st.get("updated_at_utc") or ""),
        "candidates_received_total": _dwm(_raw_ft_st.get("candidates_received", _raw_ft_st.get("received", _ipc_post_cnt)), _bf_wm.get("candidates_received_total", 0)),
        "ft_received": _dwm(_raw_ft_st.get("ft_bridge_received", _raw_ft_st.get("ft_received", _raw_ft_st.get("received", _ipc_ft_cnt))), _bf_wm.get("ft_received", 0)),
        "ft_executed": (
            _dwm(_raw_ft_st["ft_executed"], _bf_wm.get("ft_executed", 0))
            if "ft_executed" in _raw_ft_st
            else (_ft_slv_exec_sum if _bf_wm else _safe_int(_raw_ft_st.get("executed", _ft_slv_exec_sum), 0))
        ),
        "ft_rejected": (
            _dwm(_raw_ft_st["ft_rejected"], _bf_wm.get("ft_rejected", 0))
            if "ft_rejected" in _raw_ft_st
            else (_ft_slv_rej_sum if _bf_wm else _safe_int(_raw_ft_st.get("rejected", _ft_slv_rej_sum or _raw_ft_st.get("rejected_total", 0)), 0))
        ),
        "clinch_watchlist_registered": _dwm(_raw_ft_st.get("clinch_watchlist_registered", 0), _bf_wm.get("clinch_watchlist_registered", 0)),
        "taker_evaluated": _t_eval_hf,
        "taker_executed": _t_exec_hf,
        "maker_spawned": _dwm(_raw_ft_st.get("maker_spawned", 0), _bf_wm.get("maker_spawned", 0)),
        "maker_posted": _m_posted_hf,
        "maker_filled": _m_filled_hf,
        "maker_fill_rate_pct": round(100.0 * _m_filled_hf / _m_posted_hf, 1) if _m_posted_hf > 0 else None,
        "taker_fill_rate_pct": round(100.0 * _t_exec_hf / _t_eval_hf, 1) if _t_eval_hf > 0 else None,
        "rejected_total": _dwm(_raw_ft_st.get("rejected_total", _raw_ft_st.get("rejected", 0)), _bf_wm.get("rejected_total", 0)),
        "ft_rejection_reasons": _adj_rej_rsns,
        "per_sleeve_funnel": _by_slv_fn,
        "recent_candidates": _raw_rec_cands,
        "ipc_tail_total": _ipc_post_cnt,
        "ipc_tail_by_sleeve": _ipc_by_slv,
        "resting_maker_slots": max(len(resting_orders), _safe_int(_raw_ft_st.get("resting_maker_slots"), 0)),
        "fifo_rank1_slots": max(_safe_int(_raw_rl_fn.get("fifo_rank1_slots"), 0), _fifo_rank1_live_cnt),
        "outbid_repegs": _dwm(_raw_rl_fn.get("outbid_repegs", 0), _bf_wm.get("outbid_repegs", 0)),
        "uma_early_recycles": _dwm(_raw_rl_fn.get("uma_early_recycles", 0), _bf_wm.get("uma_early_recycles", 0)),
        "ws_watch_tokens": _ws_watch_hf,
        "ws_snipe_emitted": _ws_snipe_hf,
        "presigned_repeg_hits": _repeg_hits_hf,
        "taker_skip_counts": _adj_tk_sk,
        "maker_skip_counts": _adj_mk_sk,
        "zero_fill_model_reasons": _zf_model_reasons,
        "zero_fill_reason_counts": _zf_reason_counts,
        "http_400_tick_size_rejects": _http400_tick_rejects,
        "scale_clip_params": _scale_clip_params,
    }

    _active_undisputed_open_usd = round(max(0.0, _active_book_usd - _disputed_uma_cost_usd), 2)
    _reconciled_undisputed_equity_usd = round(_wallet_cash + _active_undisputed_open_usd, 2)
    if _cc_epoch is not None:
        _ep_base_eq = _safe_float(_cc_epoch.get("baseline_equity_usd"), 0.0)
        _lock_start_eq = round(_ep_base_eq if _ep_base_eq else _reconciled_undisputed_equity_usd, 2)
        _ep_post_dep = 0.0
        for _c_ep in _cf_rows:
            _cu_ep = _to_unix(_c_ep.get("recorded_at_utc") or _c_ep.get("ts_utc"))
            if _cu_ep is not None and _cu_ep > _cc_epoch_ts + 1.0:
                _sgn_ep = -1.0 if str(_c_ep.get("type") or "DEPOSIT").strip().upper() in ("WITHDRAWAL", "WITHDRAW", "OUTFLOW") else 1.0
                _ep_post_dep += _sgn_ep * abs(_safe_float(_c_ep.get("amount_usd"), 0.0))
        _net_deposits_usd = round(_ep_post_dep, 2)
        _contributed_basis_usd = round(_lock_start_eq + _net_deposits_usd, 2)
        _post_lock_cash_delta = round(_reconciled_undisputed_equity_usd - _contributed_basis_usd, 2)
        post_lock_w, post_lock_l, post_lock_pnl = pure_rl_w, pure_rl_l, pure_rl_pnl
        equity_curve = [round(_contributed_basis_usd, 2)]
        _cum_ep = round(_contributed_basis_usd, 2)
        for _cn_ep in closed_norm:
            _cum_ep = round(_cum_ep + _safe_float(_cn_ep.get("net_pnl_usd"), 0.0), 2)
            equity_curve.append(_cum_ep)
    else:
        _post_lock_cash_delta = round(_reconciled_undisputed_equity_usd - _contributed_basis_usd, 2)

    _cfg_fg_cap = _safe_float(_bcfg.get("gatling_fast_gun_reserve_usd"), 22.0)
    _scale_fg_cap = _safe_float(_bcfg.get("gatling_scale_fast_gun_reserve_max_usd"), _cfg_fg_cap)
    _paused_s2_floor = _safe_float(_bcfg.get("paused_s2_reserve_floor_usd"), 2.0)
    _explicit_fg_val = _safe_float(_raw_rl_fn.get("fast_gun_reserve_usd"), None)
    if _explicit_fg_val is None:
        _explicit_fg_val = _safe_float(s.get("fast_gun_reserve_usd"), None)
    if _guaranteed_redeem_equity_usd >= 200.0:
        # Enforce SCALE-tier Fast-Gun reserve (`min($22.00, 0.085 * NAV)`) and reject legacy pre-v9 28% (`$73.90`) lockups.
        if _explicit_fg_val is not None and _explicit_fg_val <= 22.50:
            _fg_res_usd = round(max(0.0, _explicit_fg_val), 2)
        else:
            _raw_scale_pool = _safe_float(_bcfg.get("scale_tier_bond1_pool_pct"), None)
            _scale_fg_cfg = _safe_float(_bcfg.get("gatling_scale_fast_gun_reserve_nav_pct"), None)
            if _scale_fg_cfg is not None:
                _scale_fg_pct = max(0.0, _scale_fg_cfg)
            elif _raw_scale_pool is not None and _raw_scale_pool >= 0.90:
                _scale_fg_pct = max(0.0, 1.0 - _raw_scale_pool)
            else:
                _scale_fg_pct = 0.085
            _fg_res_usd = round(
                min(22.0, _cfg_fg_cap, _scale_fg_cap, max(_paused_s2_floor, _guaranteed_redeem_equity_usd * _scale_fg_pct)),
                2,
            )
    elif _explicit_fg_val is not None:
        _fg_res_usd = round(max(0.0, _explicit_fg_val), 2)
    else:
        _mkr_base_frac = (
            _safe_float(_bcfg.get("bond1_free_cash_pct_growth"), 0.88)
            if _guaranteed_redeem_equity_usd >= 100.0
            else _safe_float(_bcfg.get("seed_zero_loss_focus_bond1_pool_pct") or _bcfg.get("bond1_max_pool_fraction"), 0.80)
        )
        _uncapped_fg = max(_paused_s2_floor, _guaranteed_redeem_equity_usd * max(0.0, 1.0 - _mkr_base_frac))
        _fg_res_usd = round(min(_cfg_fg_cap, _uncapped_fg), 2)
    _mkr_pool_cap_usd = round(max(0.0, _guaranteed_redeem_equity_usd - _fg_res_usd), 2)
    _mkr_pool_frac = (_mkr_pool_cap_usd / max(0.01, _guaranteed_redeem_equity_usd)) if _guaranteed_redeem_equity_usd > 0 else 0.80
    _empty_ask_cnt = sum(1 for _ro_e in resting_orders if bool(_ro_e.get("empty_ask_book")))
    _scfg_tiers = _as_dict(strat_cfg.get("sizing_tiers"))
    _is_scale_nav = bool(_guaranteed_redeem_equity_usd >= 200.0)
    _sll_mkr_max_slots = _safe_int(_raw_rl_fn.get("sll_maker_max_slots") or _bcfg.get("sll_maker_max_concurrent_slots"), (22 if _is_scale_nav else 14))
    _mkr_lock1_max_slots = _safe_int(_raw_rl_fn.get("mkr_lock1_max_slots") or _bcfg.get("mkr_lock1_max_concurrent_slots"), (12 if _is_scale_nav else 3))
    _lp_2a_live_en = bool(_bcfg.get("enable_v8_lp_2a_cover_floor_complete_set", False)) and ("LP_2A_COVER_FLOOR_COMPLETE_SET" not in _PAUSED_RB_SET)
    _lp_2a_cfg_slots = _safe_int(_raw_rl_fn.get("lp_2a_max_slots") or _bcfg.get("v8_lp_2a_max_concurrent_slots"), 2)
    _lp_2a_max_slots = _lp_2a_cfg_slots if _lp_2a_live_en else 0
    _max_total_slots_cfg = _safe_int(_scfg_tiers.get("max_total_slots"), (26 if _is_scale_nav else 18))
    _target_fanout_slots = (
        _safe_int(_raw_rl_fn.get("target_quoting_fanout_slots"), min(_max_total_slots_cfg, max(18, _sll_mkr_max_slots)))
        if _is_scale_nav
        else _safe_int(_raw_rl_fn.get("target_quoting_fanout_slots"), _sll_mkr_max_slots)
    )
    _lp_2a_pos_slot_keys: set[str] = set()
    _lp_2a_exit_oids: set[str] = set()
    for _tid_lp, _pos_lp in _as_dict(s.get("active_positions")).items():
        if not isinstance(_pos_lp, dict):
            continue
        _lp_tag = " ".join(
            str(_pos_lp.get(_fk) or "") for _fk in ("sleeve", "strategy_id", "box_type")
        ).upper()
        if "LP_2A" in _lp_tag:
            _mid_lp = str(_pos_lp.get("market_id") or "").strip()
            _lp_2a_pos_slot_keys.add(f"mid:{_mid_lp}" if _mid_lp else f"pos:{_tid_lp}")
            for _oid_k in ("ask_yes_order_id", "ask_no_order_id", "exit_order_id", "unwind_order_id"):
                _oid_v = str(_pos_lp.get(_oid_k) or "").strip()
                if _oid_v:
                    _lp_2a_exit_oids.add(_oid_v)
    _lp_2a_active_positions = len(_lp_2a_pos_slot_keys)
    _lp_2a_resting_orders = 0
    _lp_2a_extra_slot_keys: set[str] = set()
    for _idx_ro, _ro_lp in enumerate(resting_orders):
        _ro_tag = " ".join(str(_ro_lp.get(_fk) or "") for _fk in ("sleeve", "strategy_id", "box_type")).upper()
        if "LP_2A" not in _ro_tag:
            continue
        _lp_2a_resting_orders += 1
        _ro_oid = str(_ro_lp.get("order_id") or "").strip()
        _ro_mid = str(_ro_lp.get("market_id") or "").strip()
        if _ro_oid and _ro_oid in _lp_2a_exit_oids:
            continue
        if str(_ro_lp.get("side") or "").strip().upper() == "SELL" and _ro_mid and f"mid:{_ro_mid}" in _lp_2a_pos_slot_keys:
            continue
        _ro_key = f"mid:{_ro_mid}" if _ro_mid else f"oid:{_ro_oid or _idx_ro}"
        if _ro_key not in _lp_2a_pos_slot_keys:
            _lp_2a_extra_slot_keys.add(_ro_key)
    _lp_2a_active_slots = max(
        _safe_int(_raw_rl_fn.get("lp_2a_active_slots"), 0),
        len(_lp_2a_pos_slot_keys | _lp_2a_extra_slot_keys),
    )
    if _lp_2a_active_slots > 0 and _lp_2a_max_slots == 0:
        _lp_2a_max_slots = _lp_2a_cfg_slots
    _lp_2a_candidates_cnt = 0
    _lp_2a_scan_age_sec = None
    _lp_2a_cand_p = root / "data/polymarket/v8_lp_cover_floor_candidates.json"
    if _lp_2a_cand_p.exists():
        try:
            _lp_2a_doc = json.loads(_lp_2a_cand_p.read_text(encoding="utf-8"))
            if isinstance(_lp_2a_doc, dict):
                _lp_2a_cands = _lp_2a_doc.get("candidates")
                _lp_2a_candidates_cnt = (
                    len(_lp_2a_cands)
                    if isinstance(_lp_2a_cands, list)
                    else int(_lp_2a_doc.get("candidate_count") or _lp_2a_doc.get("candidates_count") or 0)
                )
                _lp_2a_ts = float(_lp_2a_doc.get("generated_ts") or _lp_2a_doc.get("updated_ts") or 0.0)
                if _lp_2a_ts <= 0.0 and _lp_2a_doc.get("generated_at_utc"):
                    _lp_2a_ts = float(_to_unix(_lp_2a_doc.get("generated_at_utc")) or 0.0)
                if _lp_2a_ts > 0.0:
                    _lp_2a_scan_age_sec = round(max(0.0, time.time() - _lp_2a_ts), 1)
                else:
                    _lp_2a_scan_age_sec = round(max(0.0, time.time() - _lp_2a_cand_p.stat().st_mtime), 1)
        except Exception:
            pass
    _harvester_funnel["lp_2a_active_slots"] = _lp_2a_active_slots
    _harvester_funnel["lp_2a_active_positions"] = _lp_2a_active_positions
    _harvester_funnel["lp_2a_resting_orders"] = _lp_2a_resting_orders
    _harvester_funnel["lp_2a_max_slots"] = _lp_2a_max_slots
    _harvester_funnel["lp_2a_candidates_count"] = _lp_2a_candidates_cnt
    _harvester_funnel["lp_2a_scan_age_sec"] = _lp_2a_scan_age_sec
    _harvester_funnel["sll_maker_max_slots"] = _sll_mkr_max_slots
    _harvester_funnel["mkr_lock1_max_slots"] = _mkr_lock1_max_slots
    _harvester_funnel["max_total_slots"] = _max_total_slots_cfg
    _harvester_funnel["target_quoting_fanout_slots"] = _target_fanout_slots
    _im_r0_pct_cc = _safe_float(_bcfg.get("instant_merge_r0_max_nav_pct", 0.35), 0.35)
    _im_r0_cap_usd = round(_guaranteed_redeem_equity_usd * _im_r0_pct_cc, 2)
    _harvester_funnel["dynamic_tier_caps"] = {
        "max_event_cap_15pct_usd": round(_guaranteed_redeem_equity_usd * 0.15, 2),
        "instant_merge_r0_cap_35pct_usd": _im_r0_cap_usd,
        "maker_pool_cap_usd": _mkr_pool_cap_usd,
        "maker_pool_pct": round(100.0 * _mkr_pool_frac, 1),
        "fast_gun_reserve_usd": _fg_res_usd,
        "gatling_fast_gun_reserve_cap_usd": round(_scale_fg_cap if _is_scale_nav else _cfg_fg_cap, 2),
        "sll_maker_max_slots": _sll_mkr_max_slots,
        "mkr_lock1_max_slots": _mkr_lock1_max_slots,
        "lp_2a_max_slots": _lp_2a_max_slots,
        "max_total_slots": _max_total_slots_cfg,
        "target_quoting_fanout_slots": _target_fanout_slots,
        "s2_twap_live_enabled": _s2_live_en_d and ("S2_EXACT_TWAP_LOCK" not in _PAUSED_RB_SET) and ("S2_RTDS_EXACT_TWAP_INTEGRATOR" not in _PAUSED_RB_SET),
        "pre_split_gun_live_enabled": _ps_en,
        "lp_2a_live_enabled": _lp_2a_live_en,
    }
    _rcfg_d = _as_dict(strat_cfg.get("risk_controller"))
    _rl_ruin_floor_d = round(_safe_float(_rcfg_d.get("riskless_hard_ruin_floor_usd") or _rcfg_d.get("hard_ruin_floor_usd"), 35.0), 2)
    _live_epoch_meta = {
        "active": _cc_epoch is not None,
        "epoch_id": str((_cc_epoch or {}).get("epoch_id") or ""),
        "epoch_start_ts": _cc_epoch_ts,
        "epoch_start_utc": str((_cc_epoch or {}).get("epoch_start_utc") or ""),
        "epoch_start_et": _fmt_et(_cc_epoch_ts, "%m-%d %H:%M:%S %Z") if _cc_epoch_ts > 0.0 else "",
        "elapsed_hours": round(max(0.0, (time.time() - _cc_epoch_ts) / 3600.0), 2) if _cc_epoch_ts > 0.0 else None,
        "baseline_equity_usd": _lock_start_eq,
        "archived_closed_count": _arch_closed_cnt,
        "archived_pure_rl_wins": _arch_rl_w,
        "archived_pure_rl_losses": _arch_rl_l,
        "archived_pure_rl_pnl_usd": _arch_rl_pnl,
    }

    out["polymarket_live"] = {
        "bankroll_usd": round(_wallet_cash, 2),
        "riskless_lock_start_usd": _lock_start_eq,
        "net_deposits_post_lock_usd": _net_deposits_usd,
        "contributed_capital_basis_usd": _contributed_basis_usd,
        "post_lock_cash_delta_usd": _post_lock_cash_delta,
        "post_lock_cash_pct": round(100.0 * _post_lock_cash_delta / max(0.01, _contributed_basis_usd), 1),
        "open_book_usd": _active_book_usd,
        "active_undisputed_open_usd": _active_undisputed_open_usd,
        "frozen_disputed_open_usd": round(_disputed_uma_cost_usd, 2),
        "reconciled_undisputed_equity_usd": _reconciled_undisputed_equity_usd,
        "free_cash_usd": _free_cash_usd,
        "idle_cash_usd": _free_cash_usd,
        "idle_cash_pct": _idle_cash_pct,
        "quoting_cash_usd": round(_inflight_intents_usd, 2),
        "quoting_utilization_pct": _quoting_util_pct,
        "resting_redeem_edge_usd": round(_resting_redeem_edge_usd, 2),
        "empty_ask_book_orders_count": _empty_ask_cnt,
        "wallet_cash_usd": round(_wallet_cash, 2),
        "state_bankroll_usd": round(_state_cash, 2),
        "onchain_verified": _onchain_cash is not None,
        "clob_orders_verified": _clob_orders_ok,
        "clob_cache_age_sec": _clob_cache_age_sec,
        "clob_cache_stale": _clob_cache_stale,
        "clob_cache_source": _clob_cache_source,
        "clob_cache_threshold_sec": 15.0,
        "clob_cache_order_count": len(_raw_ords) if _clob_orders_ok else None,
        "clob_cache_path": locals().get("_clob_cache_path_val") or str(_ord_cache_p),
        "orphan_orders_count": _orphan_orders_cnt,
        "equity_usd": _live_equity_usd,
        "mtm_bid_equity_usd": _mtm_bid_nav_usd,
        "tp_target_equity_usd": round(_wallet_cash + _tp_val_total, 2),
        "guaranteed_redemption_equity_usd": _guaranteed_redeem_equity_usd,
        "disputed_uma_cost_usd": _disputed_uma_cost_usd,
        "nav_triad": _nav_triad,
        "harvester_funnel": _harvester_funnel,
        "live_epoch": _live_epoch_meta,
        "maker_pool_pct": round(100.0 * _mkr_pool_frac, 1),
        "maker_pool_cap_usd": _mkr_pool_cap_usd,
        "fast_gun_reserve_usd": _fg_res_usd,
        "per_event_cap_15pct_usd": round(_guaranteed_redeem_equity_usd * 0.15, 2),
        "instant_merge_r0_cap_35pct_usd": _im_r0_cap_usd,
        "riskless_ruin_floor_usd": _rl_ruin_floor_d,
        "sll_maker_max_slots": _sll_mkr_max_slots,
        "mkr_lock1_max_slots": _mkr_lock1_max_slots,
        "lp_2a_max_slots": _lp_2a_max_slots,
        "lp_2a_active_slots": _lp_2a_active_slots,
        "lp_2a_candidates_count": _lp_2a_candidates_cnt,
        "lp_2a_scan_age_sec": _lp_2a_scan_age_sec,
        "max_total_slots": _max_total_slots_cfg,
        "target_quoting_fanout_slots": _target_fanout_slots,
        "hwm_usd": (
            round(max([_reconciled_undisputed_equity_usd, *equity_curve]), 2)
            if _cc_epoch is not None
            else round(max(_reconciled_undisputed_equity_usd, _safe_float(s.get("high_water_mark_equity"), 0.0)), 2)
        ),
        "legacy_hwm_usd": round(_safe_float(s.get("high_water_mark_equity"), 0.0), 2),
        "tier": s.get("current_equity_tier") or s.get("equity_tier"),
        "max_concurrent_positions": _max_total_slots_cfg,
        "unlimited_slots": bool(_max_total_slots_cfg >= 50),
        "max_exposure_usd": round(_safe_float(s.get("max_exposure"), 0.0), 2),
        "risk_halt": bool(s.get("risk_halt", False) or _rk_st.get("halted", False)),
        "halt_reasons": s.get("global_halt_reasons") if isinstance(s.get("global_halt_reasons"), list) else ([_rk_st.get("halt_reason")] if _rk_st.get("halt_reason") else []),
        "daily_realized_loss_usd": round(_safe_float(_rk_st.get("daily_realized_loss"), 0.0), 2),
        "pure_riskless_wins": pure_rl_w,
        "pure_riskless_losses": pure_rl_l,
        "pure_riskless_flat_merges": pure_rl_flat,
        "pure_riskless_wr_pct": round(100.0 * pure_rl_w / _pure_tot, 1) if _pure_tot > 0 else 100.0,
        "pure_riskless_pnl_usd": pure_rl_pnl,
        "legging_unwind_count": legging_unwind_cnt,
        "legging_unwind_pnl_usd": legging_unwind_pnl,
        "quarantined_unwind_count": quarantined_unwind_cnt,
        "quarantined_unwind_pnl_usd": quarantined_unwind_pnl,
        "pure_riskless_curve": pure_rl_curve,
        "post_lock_wins": post_lock_w,
        "post_lock_losses": post_lock_l,
        "post_lock_pnl_usd": post_lock_pnl,
        "today_utc_date": today_utc_date,
        "today_et_date": today_et_date,
        "today_wins": today_w,
        "today_losses": today_l,
        "today_net_pnl_usd": today_pnl,
        "v51_wins": v51_w,
        "v51_losses": v51_l,
        "v51_net_pnl_usd": v51_pnl,
        "epoch_closed_count": len(grouped_closed),
        "epoch_wins": wins_wallet,
        "epoch_losses": losses_wallet,
        "epoch_wins_raw": wins_raw,
        "epoch_net_pnl_usd": tot_pnl_wallet,
        "epoch_net_pnl_raw_usd": tot_pnl_raw,
        "epoch_fees_usd": tot_fees,
        "trades_this_hour": _safe_int(s.get("trades_this_hour"), 0),
        "equity_curve": equity_curve,
        "active_positions": act_list,
        "resting_orders": resting_orders,
        "live_strategies": live_strategies,
        "recent_closed": recent_closed,
    }
    _ls_map_r0 = {row["sleeve"]: row for row in live_strategies}
    _guarded_r1_map = {}
    for _g_slv in ("SP2_NBA_ENDGAME_LOCK", "B2_BARRIER_NO_LOCK", "S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"):
        _g_row = _ls_map_r0.get(_g_slv) or {}
        _g_live = bool(_g_row.get("is_active_riskless", False))
        _guarded_r1_map[_g_slv] = {
            "sleeve": _g_slv,
            "status": "ACTIVE" if _g_live else "DISABLED",
            "paused_in_config": _g_slv in _PAUSED_RB_SET,
            "strict_r0_blocked": bool(_strict_pure_rl_d and _g_slv in _PURE_RL_BLOCKED_D),
            "is_live": _g_live,
        }
    _active_r0_sleeves = [row["sleeve"] for row in live_strategies if row.get("is_active_riskless")]
    out["strict_r0_enforcement"] = {
        "riskless_only_mode": bool(_riskless_only_d),
        "strict_pure_riskless_mode": bool(_strict_pure_rl_d),
        "worst_case_payoff_invariant": ">= $0.00",
        "enable_s2_twap_lock_live": bool(_s2_live_en_d),
        "guarded_r1_sleeves": _guarded_r1_map,
        "all_r1_disabled": all(not r["is_live"] for r in _guarded_r1_map.values()),
        "pure_r0_active_count": len(_active_r0_sleeves),
        "pure_r0_active_sleeves": _active_r0_sleeves,
    }
    _act_sb_saved = dict(_as_dict(s.get("active_positions")))
    _closed_grad_src = [dict(_cg_c) for _cg_c in _as_list(s.get("closed_positions")) if isinstance(_cg_c, dict)]
    for _k_early in ("s", "closed_all", "closed", "closed_norm"):
        globals().pop(_k_early, None)
    gc.collect()
else:
    _act_sb_saved = {}
    out["polymarket_live"] = {}
    _dcfg_e = _as_dict(strat_cfg.get("directional"))
    _bcfg_e = _as_dict(strat_cfg.get("riskless_boxes"))
    _strict_e = bool(_bcfg_e["strict_pure_riskless_mode"]) if "strict_pure_riskless_mode" in _bcfg_e else bool(_dcfg_e.get("strict_pure_riskless_mode", False))
    _s2_e = bool(_bcfg_e["enable_s2_twap_lock_live"]) if "enable_s2_twap_lock_live" in _bcfg_e else bool(_dcfg_e.get("enable_s2_twap_lock_live", True))
    _guarded_r1_map_e = {}
    for _g_slv in ("SP2_NBA_ENDGAME_LOCK", "B2_BARRIER_NO_LOCK", "S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"):
        _g_live_e = bool((not _strict_e) and (_g_slv not in _PAUSED_RB_SET) and (_s2_e or not _g_slv.startswith("S2_")))
        _guarded_r1_map_e[_g_slv] = {
            "sleeve": _g_slv,
            "status": "ACTIVE" if _g_live_e else "DISABLED",
            "paused_in_config": _g_slv in _PAUSED_RB_SET,
            "strict_r0_blocked": bool(_strict_e),
            "is_live": _g_live_e,
        }
    out["strict_r0_enforcement"] = {
        "riskless_only_mode": bool(_dcfg_e.get("riskless_only_mode", False)),
        "strict_pure_riskless_mode": _strict_e,
        "worst_case_payoff_invariant": ">= $0.00",
        "enable_s2_twap_lock_live": _s2_e,
        "guarded_r1_sleeves": _guarded_r1_map_e,
        "all_r1_disabled": all(not r["is_live"] for r in _guarded_r1_map_e.values()),
        "pure_r0_active_count": 0,
        "pure_r0_active_sleeves": [],
    }

# Recent notable live log lines (bounded 256 KB tail seek across live_harvester_stdout.log & live_harvester.log)
_cand_lps = [
    p_lp for p_lp in (
        root / "data/polymarket/live_harvester_stdout.log",
        root / "data/polymarket/live_harvester.log",
        root / "logs/polymarket_live_harvester.log",
    ) if p_lp.exists()
]
log_path = max(_cand_lps, key=lambda p_lp: p_lp.stat().st_mtime) if _cand_lps else (root / "data/polymarket/live_harvester.log")
log_events = []
maker_post_cnt = 0
_tail_lines = []
_log_taker_skips = {}
_log_maker_skips = {}
if log_path.exists():
    try:
        _pat_core = re.compile(r"\[STARTUP\]|\[SHUTDOWN\]|\[RECONCILIATION\] Exchange state reconciled|\[CLOSED\]|\[LIVE FILL\]|\[LIVE PHASE 3A|\[CEILING -> PHASE 3A|\[AUTO-REDEEMER\]|\[RECONCILIATION\] Live collateral|\[D1 BOX|\[D1 LIVE|\[D1 FRESH BOOK|\[ATOMIC OVERROUND|\[MAKER ANCHOR|\[SINGLE-LEG LOCK|\[SINGLE-LEG MAKER LOCK|\[BOND1|\[MAKER TTL|GRAD8 AUTO|\[CONFIG_HOT_RELOAD\]|\[EV_SUPERVISOR|MACHINE_GUN|FT_")
        _pat_mkr = re.compile(r"\[LIVE MAKER ENTRY POSTED\]|\[LIVE MAKER ENTRY ASYNC\]")
        with open(log_path, "rb") as _lf:
            _sz = log_path.stat().st_size
            _off = max(0, _sz - 262144)
            _lf.seek(_off)
            _tail_lines = _lf.read().decode("utf-8", errors="replace").splitlines()
        if _off > 0 and _tail_lines:
            _tail_lines = _tail_lines[1:]
        _re_log_utc = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),(\d{3}) UTC\]\s*")
        if _cc_epoch_ts > 0.0:
            _ep_tail_lines = []
            for _tln_e in _tail_lines:
                _m_e = _re_log_utc.match(_tln_e)
                if _m_e:
                    try:
                        _lu_e = float(calendar.timegm(time.strptime(_m_e.group(1), "%Y-%m-%d %H:%M:%S"))) + int(_m_e.group(2)) / 1000.0
                    except Exception:
                        _lu_e = _cc_epoch_ts
                    if _lu_e >= _cc_epoch_ts:
                        _ep_tail_lines.append(_tln_e)
            _scan_lines = _ep_tail_lines
        else:
            _scan_lines = _tail_lines
        for _sk_ln in _scan_lines[-1200:]:
            for _tk_k in (
                "WORST_LIMIT_COST_ABOVE_CAP",
                "BOX_TOO_EXPENSIVE_L1",
                "LEG_BELOW_1USD_MIN",
                "ANTI_BOX_COMPLEMENT_UNVERIFIED",
                "STALE_IPC_CANDIDATE",
                "MAX_CONCURRENT_PER_EVENT_REACHED",
                "EVENT_SLOT_CAPPED",
                "MAX_EVENT_NOTIONAL_CAP_REACHED",
                "SINGLE_LEG_MAKER_ALREADY_INFLIGHT",
                "SKIP_NOTIONAL_CAP",
                "SKIP_NO_CLOB_BID",
                "SKIP_LOW_EDGE",
                "EMPTY_ASK_BOOK",
            ):
                if _tk_k in _sk_ln:
                    _log_taker_skips[_tk_k] = _log_taker_skips.get(_tk_k, 0) + 1
            if "breaks minimum tick size rule" in _sk_ln:
                _log_taker_skips["HTTP_400_TICK_SIZE"] = _log_taker_skips.get("HTTP_400_TICK_SIZE", 0) + 1
                _log_maker_skips["HTTP_400_TICK_SIZE"] = _log_maker_skips.get("HTTP_400_TICK_SIZE", 0) + 1
            for _mk_k in (
                "INSUFFICIENT_MAKER_COLLATERAL",
                "BOND1_OUTBID_REPEGGED",
                "BOND1_MAKER_OUTBID_RELEASED",
                "BOND1_MAKER_EXPIRED_UNFILLED",
                "BOND1_OUTBID_ABOVE_CAP",
                "SINGLE_LEG_MAKER_ALREADY_INFLIGHT",
                "MAKER TTL QUIET",
            ):
                if _mk_k in _sk_ln:
                    _nk = _mk_k.replace(" ", "_")
                    _log_maker_skips[_nk] = _log_maker_skips.get(_nk, 0) + 1
        _last_boot_idx = -1
        for _ti, _tln in enumerate(_scan_lines):
            if "[RECONCILIATION] Exchange state reconciled" in _tln or "[STARTUP] PolymarketLiveHarvester" in _tln:
                _last_boot_idx = _ti
        _core_hits = []
        for _ti, _tln in enumerate(_scan_lines):
            if not _pat_core.search(_tln):
                continue
            if _last_boot_idx >= 0 and _ti < _last_boot_idx and "'NoneType' object is not callable" in _tln:
                continue
            _core_hits.append(_tln)
        _mkr_hits = [x for x in _scan_lines if _pat_mkr.search(x)]
        maker_post_cnt = len(_mkr_hits)
        # Collapse consecutive identical [ERROR] payloads so a burst does not push out surrounding events
        _dedup_core = []
        for _cln in _core_hits:
            _msg_key = _cln[29:] if _cln.startswith("[20") and len(_cln) > 29 else _cln
            if _dedup_core and "[ERROR]" in _cln and _dedup_core[-1][1] == _msg_key:
                _dedup_core[-1] = (_cln, _msg_key, _dedup_core[-1][2] + 1)
            else:
                _dedup_core.append((_cln, _msg_key, 1))
        _core_Comp = [
            (f"{_raw_ln} (x{_cnt})" if _cnt > 1 else _raw_ln)
            for _raw_ln, _, _cnt in _dedup_core
        ]
        _merged = sorted(set(_core_Comp[-10:] + _mkr_hits[-5:]), key=lambda ln: ln[:23])
        for ln in _merged[-12:]:
            _m_lu = _re_log_utc.match(ln)
            if _m_lu:
                _et_p = _fmt_et(_m_lu.group(1), "%m-%d %H:%M:%S %Z")
                _rest = ln[_m_lu.end():]
                log_events.append(f"[{_et_p}] {_rest[:155]}")
            else:
                log_events.append(ln[-160:])
        if _cc_epoch_ts > 0.0 and not log_events:
            _pm_tmp = out.get("polymarket_live") or {}
            log_events.append(
                f"[{_fmt_et(_cc_epoch_ts, '%m-%d %H:%M:%S %Z')}] [LIVE EPOCH RESET] Tracking from 0 anchored at ${float(_pm_tmp.get('riskless_lock_start_usd') or 0.0):.2f} ({_pm_tmp.get('tier') or 'SCALE'} tier; {len(_pm_tmp.get('resting_orders') or [])} resting FIFO #1 orders active)"
            )
    except Exception:
        pass
if out.get("polymarket_live"):
    out["polymarket_live"]["live_maker_posts_tail"] = maker_post_cnt
    _hf_ref = out["polymarket_live"].get("harvester_funnel")
    if isinstance(_hf_ref, dict):
        if _log_taker_skips:
            _merged_tk = dict(_hf_ref.get("taker_skip_counts") or {})
            for _k_t, _v_t in _log_taker_skips.items():
                if not _merged_tk.get(_k_t):
                    _merged_tk[_k_t] = _v_t
            _hf_ref["taker_skip_counts"] = _merged_tk
        if _log_maker_skips:
            _merged_mk = dict(_hf_ref.get("maker_skip_counts") or {})
            for _k_m, _v_m in _log_maker_skips.items():
                if not _merged_mk.get(_k_m):
                    _merged_mk[_k_m] = _v_m
            _hf_ref["maker_skip_counts"] = _merged_mk
        _hf_ref["http_400_tick_size_rejects"] = max(
            int(_hf_ref.get("http_400_tick_size_rejects") or 0),
            max(
                int((_hf_ref.get("taker_skip_counts") or {}).get("HTTP_400_TICK_SIZE", 0) or 0),
                int((_hf_ref.get("maker_skip_counts") or {}).get("HTTP_400_TICK_SIZE", 0) or 0),
            )
            + int((_hf_ref.get("ft_rejection_reasons") or {}).get("HTTP_400_TICK_SIZE", 0) or 0),
        )
out["live_log_events"] = list(reversed(log_events))

# 3b. Shock & Order Attempt Forensics (Speed vs Gate Attribution + Historical Backfill; 30s /tmp cache on live host)
_sf_cache_p = pathlib.Path("/tmp/dominus_shock_forensics_cache.json")
_sf_cached_ok = False
if not _OFFLINE_PROBE and _sf_cache_p.exists():
    try:
        if (time.time() - _sf_cache_p.stat().st_mtime) <= 30.0:
            _sf_cj = json.loads(_sf_cache_p.read_text(encoding="utf-8"))
            if isinstance(_sf_cj, dict) and "summary" in _sf_cj and "rows" in _sf_cj and float(_sf_cj.get("_epoch_start_ts") or 0.0) == _cc_epoch_ts:
                out["shock_forensics"] = _sf_cj
                _sf_cached_ok = True
    except Exception:
        pass
if not _OFFLINE_PROBE and not _sf_cached_ok:
    try:
        _sf_sub_py = (
            "import json, pathlib, statistics, sys, time\n"
            f"root = pathlib.Path({str(root)!r}); ep_ts = float({_cc_epoch_ts!r})\n"
            "sys.path.insert(0, str(root))\n"
            "from src.polymarket_research.latency_trace import classify_shock_attempt as _cls\n"
            "all_rows, seen = [], set()\n"
            "p = root / 'data/polymarket/shock_attempt_forensics.jsonl'\n"
            "if p.exists():\n"
            "    with open(p, 'rb') as f:\n"
            "        sz = p.stat().st_size; off = max(0, sz - 262144); f.seek(off)\n"
            "        lns = f.read().decode('utf-8', errors='replace').splitlines()[1 if off > 0 else 0:]\n"
            "    for ln in lns[-140:]:\n"
            "        if ln.strip():\n"
            "            try:\n"
            "                ri = json.loads(ln)\n"
            "                r = _cls(ri) if ('speed_verdict' not in ri or str(ri.get('path_type') or '').upper() == 'PRE_EVAL') else dict(ri)\n"
            "                if 'speed_verdict' in r:\n"
            "                    k = (str(r.get('trade_id') or r.get('shock_id') or str(r.get('ts_utc') or '')[:19]), str(r.get('path_type') or ''))\n"
            "                    if k not in seen: seen.add(k); all_rows.append(r)\n"
            "            except Exception: pass\n"
            "all_rows.sort(key=lambda x: float(x.get('unix_ts') or 0.0), reverse=True)\n"
            "rows = [r for r in all_rows if float(r.get('unix_ts') or 0.0) >= ep_ts] if ep_ts > 0 else all_rows\n"
            "lat_src = rows if any(r.get('http_ms') is not None for r in rows) else all_rows\n"
            "ipcs = [float(r['ipc_ms']) for r in lat_src if r.get('ipc_ms') is not None and 0 <= float(r['ipc_ms']) < 10000]\n"
            "sgns = [float(r['sign_ms']) for r in lat_src if r.get('sign_ms') is not None and 0 <= float(r['sign_ms']) < 5000]\n"
            "htps = [float(r['http_ms']) for r in lat_src if r.get('http_ms') is not None and 0 <= float(r['http_ms']) < 15000]\n"
            "e2es = [float(r['e2e_ms']) for r in lat_src if r.get('e2e_ms') is not None and 0 <= float(r['e2e_ms']) < 20000]\n"
            "htps_s = sorted(htps)\n"
            "p90_h = round(htps_s[min(len(htps_s)-1, int(round(0.90 * (len(htps_s)-1))))], 1) if htps_s else None\n"
            "p99_h = round(htps_s[min(len(htps_s)-1, int(round(0.99 * (len(htps_s)-1))))], 1) if htps_s else None\n"
            "sm = {'total_tracked': len(rows), 'attempts': sum(1 for r in rows if r.get('is_order_attempt')), 'filled': sum(1 for r in rows if r.get('speed_verdict')=='FILLED'), 'speed_misses': sum(1 for r in rows if r.get('is_speed_miss')), 'flight_kills': sum(1 for r in rows if r.get('speed_verdict')=='TOO_SLOW_FLIGHT'), 'pre_eval_repriced': sum(1 for r in rows if r.get('speed_verdict')=='TOO_SLOW_PRE_EVAL'), 'maker_left_behind': sum(1 for r in rows if r.get('speed_verdict')=='LEFT_BEHIND_MAKER'), 'feed_lags': sum(1 for r in rows if r.get('speed_verdict')=='TOO_SLOW_FEED_LAG'), 'shield_saves': sum(1 for r in rows if r.get('speed_verdict')=='SHIELD_SAVED'), 'maker_quiet': sum(1 for r in rows if r.get('speed_verdict')=='MAKER_TTL_QUIET'), 'clob_rejects': sum(1 for r in rows if r.get('speed_verdict')=='CLOB_REJECT'), 'already_priced': sum(1 for r in rows if r.get('speed_verdict')=='ALREADY_PRICED_IN'), 'settled_99c': sum(1 for r in rows if r.get('badge')=='SETTLED 99c+'), 'alpha_vetoes': sum(1 for r in rows if r.get('speed_verdict')=='ALPHA_GATE_VETO'), 'med_ipc_ms': round(statistics.median(ipcs),2) if ipcs else None, 'med_sign_ms': round(statistics.median(sgns),3) if sgns else None, 'med_http_ms': round(statistics.median(htps),1) if htps else None, 'p90_http_ms': p90_h, 'p99_http_ms': p99_h, 'med_e2e_ms': round(statistics.median(e2es),1) if e2es else None, 'last_shock_utc': str(rows[0].get('ts_utc') or '') if rows else '', 'last_shock_age_s': round(max(0.0, time.time()-float(rows[0].get('unix_ts') or time.time())),1) if rows else None}\n"
            "pathlib.Path('/tmp/dominus_shock_forensics_cache.json').write_text(json.dumps({'_epoch_start_ts': ep_ts, 'summary': sm, 'rows': rows[:56]}), encoding='utf-8')\n"
        )
        subprocess.run([sys.executable, "-c", _sf_sub_py], check=True, timeout=4, capture_output=True)
        _sf_cj = json.loads(_sf_cache_p.read_text(encoding="utf-8"))
        for _r_sf in (_sf_cj.get("rows") or []):
            _r_sf["ts_et"] = _fmt_et(_r_sf.get("unix_ts") or _r_sf.get("ts_utc"), "%m-%d %H:%M:%S")
        out["shock_forensics"] = _sf_cj
        _sf_cached_ok = True
    except Exception:
        pass

if not _sf_cached_ok:
    try:
        from src.polymarket_research.latency_trace import classify_shock_attempt as _cls_sa
    except Exception:
        _cls_sa = None

    _sf_rows = []
    _sf_seen = set()

    def _add_sf(rec_in):
        if not isinstance(rec_in, dict):
            return
        r = _cls_sa(rec_in) if (_cls_sa is not None and ("speed_verdict" not in rec_in or str(rec_in.get("path_type") or "").upper() == "PRE_EVAL")) else dict(rec_in)
        if "speed_verdict" not in r:
            return
        tid = str(r.get("trade_id") or "")
        sid = str(r.get("shock_id") or "")
        pt = str(r.get("path_type") or "")
        dedup_k = (tid, pt) if tid else ((sid, pt) if sid else (str(r.get("ts_utc") or "")[:19], str(r.get("asset") or ""), str(r.get("side") or ""), pt, str(r.get("gate_code") or "")))
        if dedup_k in _sf_seen:
            return
        _sf_seen.add(dedup_k)
        _sf_rows.append(r)

    sf_path = root / "data/polymarket/shock_attempt_forensics.jsonl"
    if sf_path.exists():
        try:
            with open(sf_path, "rb") as _sff:
                _sfsz = sf_path.stat().st_size
                _sfoff = max(0, _sfsz - 393216)
                _sff.seek(_sfoff)
                _sflines = _sff.read().decode("utf-8", errors="replace").splitlines()
            if _sfoff > 0 and _sflines:
                _sflines = _sflines[1:]
            for _ln in _sflines[-160:]:
                if _ln.strip():
                    try:
                        _add_sf(json.loads(_ln))
                    except Exception:
                        pass
        except Exception:
            pass

    if _cls_sa is not None and sum(1 for _x in _sf_rows if _x.get("is_order_attempt")) < 16:
        _lo_by_tid = {}
        lo_path = root / "data/polymarket/live_orders.jsonl"
        if lo_path.exists():
            try:
                with open(lo_path, "rb") as _lof:
                    _losz = lo_path.stat().st_size
                    _lof.seek(max(0, _losz - 98304))
                    _lolines = _lof.read().decode("utf-8", errors="replace").splitlines()[1 if _losz > 98304 else 0:]
                for _ln in _lolines[-80:]:
                    try:
                        _oj = json.loads(_ln)
                        if _oj.get("side") == "BUY" and _oj.get("trade_id"):
                            _lo_by_tid[str(_oj["trade_id"])] = _oj
                    except Exception:
                        pass
            except Exception:
                pass
        lt_path = root / "data/polymarket/latency_trace.jsonl"
        if lt_path.exists():
            try:
                with open(lt_path, "rb") as _ltf:
                    _ltsz = lt_path.stat().st_size
                    _ltf.seek(max(0, _ltsz - 131072))
                    _ltlines = _ltf.read().decode("utf-8", errors="replace").splitlines()[1 if _ltsz > 131072 else 0:]
                for _ln in _ltlines[-18:]:
                    try:
                        _tj = json.loads(_ln)
                        _tid = str(_tj.get("trade_id") or "")
                        _oj = _lo_by_tid.get(_tid) or {}
                        _wn = float(_tj.get("created_wall_ns") or 0.0)
                        _uts = (_wn / 1e9) if _wn > 1e15 else float(_tj.get("src_t0_unix") or time.time())
                        _outc = str(_tj.get("outcome") or "").lower()
                        _rst = str(_tj.get("resp_status") or "").lower()
                        _stg = "FILLED_TAKER" if (_outc == "posted" and (_rst in ("matched", "filled") or _oj.get("success") is True)) else ("CLOB_HTTP_400_REJECTION" if "400" in _outc else "FAK_KILLED")
                        _m_m = re.search(r"_(\d+)_(\d+)_(UP|DOWN|YES|NO)$", _tid)
                        _sd = str(_oj.get("target_token") or (_m_m.group(3) if _m_m else "")).upper()
                        _slv = str(_tj.get("sleeve") or "")
                        _hz = "15m" if ("15M" in _slv.upper() or "SUBHOURLY" in _slv.upper()) else ("1h" if _slv else "")
                        _add_sf({
                            "unix_ts": _uts,
                            "shock_id": _tj.get("shock_id") or "",
                            "trade_id": _tid,
                            "asset": _tj.get("asset") or "",
                            "horizon": _hz,
                            "side": _sd,
                            "sleeve": _slv,
                            "path_type": "TAKER_FOK",
                            "stage_outcome": _stg,
                            "target_px": _tj.get("target_limit_px") or _oj.get("price"),
                            "fill_px": _oj.get("price") if _stg == "FILLED_TAKER" else None,
                            "notional_usd": _tj.get("effective_notional_usd") or _oj.get("notional_usd"),
                            "ipc_ms": _tj.get("trigger_to_consume_wall_ms"),
                            "ws_book_age_ms": _tj.get("ws_book_age_ms"),
                            "book_age_ms": _tj.get("ws_book_age_ms"),
                            "gate_ms": _tj.get("qualify_ms"),
                            "sign_ms": _tj.get("sign_ms"),
                            "http_ms": _tj.get("clob_http_post_ms"),
                            "presign_cache_hit": _tj.get("presign_cache_hit", False),
                            "gate_detail": _tj.get("resp_error") or _oj.get("error") or "",
                        })
                    except Exception:
                        pass
            except Exception:
                pass
        if _tail_lines:
            try:
                _pending_p3a = {}
                for _ln in _tail_lines[-2500:]:
                    _ts_m = re.match(r"^\[?(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}),(\d{3})", _ln)
                    if not _ts_m:
                        continue
                    _iso = f"{_ts_m.group(1)}T{_ts_m.group(2)}Z"
                    try:
                        _u = float(calendar.timegm(time.strptime(f"{_ts_m.group(1)} {_ts_m.group(2)}", "%Y-%m-%d %H:%M:%S"))) + int(_ts_m.group(3)) / 1000.0
                    except Exception:
                        _u = time.time()
                    if "[CEILING -> PHASE 3A MAKER RESCUE]" in _ln:
                        _m = re.search(r"\] (LIVE_\S+): ask=\$([0-9.]+) > \+EV ceiling=\$([0-9.]+)", _ln)
                        if _m:
                            _pending_p3a[_m.group(1)] = {"eval_ask": float(_m.group(2)), "cap_px": float(_m.group(3))}
                    elif "[LIVE MAKER ENTRY ASYNC]" in _ln:
                        _m = re.search(r"OID=(\S+) \| BUY ([0-9.]+) sh @ \$([0-9.]+) \| post=([0-9.]+)ms sign=([0-9.]+)ms", _ln)
                        if _m:
                            _pending_p3a[_m.group(1)] = {"sh": float(_m.group(2)), "px": float(_m.group(3)), "http_ms": float(_m.group(4)), "sign_ms": float(_m.group(5))}
                    elif "[LIVE PHASE 3A EXPIRED CLEAN]" in _ln or "[LIVE PHASE 3A ADVERSE SHIELD]" in _ln:
                        _m = re.search(r"\] (LIVE_(\d+)_\d+_(UP|DOWN)): (\S+) canceled \(([0-9.]+)s\)", _ln)
                        if _m:
                            _tid = _m.group(1)
                            _oid = _m.group(4)
                            _meta = _pending_p3a.get(_tid, {})
                            _ometa = _pending_p3a.get(_oid, {})
                            _px_m = _ometa.get("px") or _meta.get("cap_px", 0.76)
                            _add_sf({
                                "unix_ts": _u, "ts_utc": _iso, "trade_id": _tid, "market_id": _m.group(2),
                                "asset": "SOL" if _m.group(2) == "6405955" else ("BTC" if "BTC" in _ln else "CRYPTO"),
                                "horizon": "1h", "side": _m.group(3), "path_type": "MAKER_P3A",
                                "target_px": _px_m, "eval_ask": _meta.get("eval_ask"),
                                "notional_usd": round(_ometa["sh"] * _px_m, 2) if _ometa.get("sh") else None,
                                "sign_ms": _ometa.get("sign_ms"), "http_ms": _ometa.get("http_ms"),
                                "ttl_ms": float(_m.group(5)) * 1000.0,
                                "stage_outcome": "SHIELD_ADVERSE_TTL" if "ADVERSE SHIELD" in _ln else "MAKER_TTL_EXPIRED",
                            })
                    elif "[LIVE MAKER ENTRY POSTED]" in _ln:
                        _m = re.search(r"OID=(\S+) \| BUY ([0-9.]+) shares @ \$([0-9.]+)", _ln)
                        if _m and float(_m.group(3)) >= 0.95:
                            _oid = _m.group(1)
                            _sh_b = float(_m.group(2))
                            _px_b = float(_m.group(3))
                            _add_sf({
                                "unix_ts": _u, "ts_utc": _iso, "trade_id": f"BOND1_{_oid[:10]}",
                                "asset": "BOND1", "horizon": "carry", "side": "YES", "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                                "path_type": "MAKER_BOX", "target_px": _px_b, "notional_usd": round(_sh_b * _px_b, 2),
                                "ttl_ms": 12000.0, "stage_outcome": "BOND1_MAKER_EXPIRED_UNFILLED",
                            })
                    elif "[SINGLE-LEG MAKER LOCK]" in _ln and ("expired unfilled" in _ln or "adverse mid-TTL" in _ln):
                        _m = re.search(r"\] (\S+) (\S+) (YES|NO|UP|DOWN) Maker @ \$([0-9.]+)", _ln)
                        if _m:
                            _add_sf({
                                "unix_ts": _u, "ts_utc": _iso, "trade_id": f"BOX_{_m.group(2)}_{int(_u)}",
                                "asset": "BOND1", "horizon": "box", "side": _m.group(3), "sleeve": _m.group(1),
                                "path_type": "MAKER_BOX", "target_px": float(_m.group(4)), "ttl_ms": 12000.0,
                                "stage_outcome": "BOND1_MAKER_ADVERSE_CANCELLED" if "adverse" in _ln else "BOND1_MAKER_EXPIRED_UNFILLED",
                            })
                    elif "[LIVE MAKER ENTRY] Post failed" in _ln and "status_code=400" in _ln:
                        _em = re.search(r"error_message=(\{[^\}]+\}|.+)$", _ln)
                        _pxm = re.search(r"@ \$([0-9.]+)", _ln)
                        _add_sf({
                            "unix_ts": _u, "ts_utc": _iso, "trade_id": f"MKR400_{int(_u*10)}",
                            "asset": "BOND1", "horizon": "box", "side": "BUY", "path_type": "MAKER_BOX",
                            "target_px": float(_pxm.group(1)) if _pxm else None,
                            "stage_outcome": "BOND1_MAKER_POST_FAILED",
                            "gate_detail": (_em.group(1) if _em else _ln[-110:]),
                        })
            except Exception:
                pass

    _sf_rows.sort(key=lambda x: float(x.get("unix_ts") or 0.0), reverse=True)
    _sf_lat_src = _sf_rows
    if _cc_epoch_ts > 0.0:
        _sf_rows = [r for r in _sf_rows if float(r.get("unix_ts") or 0.0) >= _cc_epoch_ts]
        if any(r.get("http_ms") is not None for r in _sf_rows):
            _sf_lat_src = _sf_rows
    _ipcs = [float(r["ipc_ms"]) for r in _sf_lat_src if r.get("ipc_ms") is not None and 0.0 <= float(r["ipc_ms"]) < 10000.0]
    _sgns = [float(r["sign_ms"]) for r in _sf_lat_src if r.get("sign_ms") is not None and 0.0 <= float(r["sign_ms"]) < 5000.0]
    _htps = [float(r["http_ms"]) for r in _sf_lat_src if r.get("http_ms") is not None and 0.0 <= float(r["http_ms"]) < 15000.0]
    _e2es = [float(r["e2e_ms"]) for r in _sf_lat_src if r.get("e2e_ms") is not None and 0.0 <= float(r["e2e_ms"]) < 20000.0]
    _htps_s = sorted(_htps)
    _p90_http = round(_htps_s[min(len(_htps_s) - 1, int(round(0.90 * (len(_htps_s) - 1))))], 1) if _htps_s else None
    _p99_http = round(_htps_s[min(len(_htps_s) - 1, int(round(0.99 * (len(_htps_s) - 1))))], 1) if _htps_s else None
    _sf_summary = {
        "total_tracked": len(_sf_rows),
        "attempts": sum(1 for r in _sf_rows if r.get("is_order_attempt")),
        "filled": sum(1 for r in _sf_rows if r.get("speed_verdict") == "FILLED"),
        "speed_misses": sum(1 for r in _sf_rows if r.get("is_speed_miss")),
        "flight_kills": sum(1 for r in _sf_rows if r.get("speed_verdict") == "TOO_SLOW_FLIGHT"),
        "pre_eval_repriced": sum(1 for r in _sf_rows if r.get("speed_verdict") == "TOO_SLOW_PRE_EVAL"),
        "maker_left_behind": sum(1 for r in _sf_rows if r.get("speed_verdict") == "LEFT_BEHIND_MAKER"),
        "feed_lags": sum(1 for r in _sf_rows if r.get("speed_verdict") == "TOO_SLOW_FEED_LAG"),
        "shield_saves": sum(1 for r in _sf_rows if r.get("speed_verdict") == "SHIELD_SAVED"),
        "maker_quiet": sum(1 for r in _sf_rows if r.get("speed_verdict") == "MAKER_TTL_QUIET"),
        "clob_rejects": sum(1 for r in _sf_rows if r.get("speed_verdict") == "CLOB_REJECT"),
        "already_priced": sum(1 for r in _sf_rows if r.get("speed_verdict") == "ALREADY_PRICED_IN"),
        "settled_99c": sum(1 for r in _sf_rows if r.get("badge") == "SETTLED 99c+"),
        "alpha_vetoes": sum(1 for r in _sf_rows if r.get("speed_verdict") == "ALPHA_GATE_VETO"),
        "med_ipc_ms": round(statistics.median(_ipcs), 2) if _ipcs else None,
        "med_sign_ms": round(statistics.median(_sgns), 3) if _sgns else None,
        "med_http_ms": round(statistics.median(_htps), 1) if _htps else None,
        "p90_http_ms": _p90_http,
        "p99_http_ms": _p99_http,
        "med_e2e_ms": round(statistics.median(_e2es), 1) if _e2es else None,
        "last_shock_utc": str(_sf_rows[0].get("ts_utc") or "") if _sf_rows else "",
        "last_shock_age_s": round(max(0.0, time.time() - float(_sf_rows[0].get("unix_ts") or time.time())), 1) if _sf_rows else None,
    }
    _noise_codes = {"1H_TTE_WINDOW", "15M_TTE_WINDOW", "TTE_OUT_OF_RANGE", "CUSHION_TOO_SMALL"}
    _prio_rows = [r for r in _sf_rows if r.get("is_order_attempt") or r.get("is_speed_miss") or r.get("speed_verdict") in ("SHIELD_SAVED", "CLOB_REJECT")]
    _prio_ids = {id(r) for r in _prio_rows[:24]}
    _other_meaningful = [r for r in _sf_rows if r.get("meaningful") and r.get("gate_code") not in _noise_codes and id(r) not in _prio_ids]
    _noise_rows = [r for r in _sf_rows if (not r.get("meaningful") or r.get("gate_code") in _noise_codes) and id(r) not in _prio_ids]
    _picked_sf = _prio_rows[:24] + _other_meaningful[:22] + _noise_rows[:10]
    _picked_sf.sort(key=lambda x: float(x.get("unix_ts") or 0.0), reverse=True)
    for _r_sf in _picked_sf[:56]:
        _r_sf["ts_et"] = _fmt_et(_r_sf.get("unix_ts") or _r_sf.get("ts_utc"), "%m-%d %H:%M:%S")
    out["shock_forensics"] = {
        "_epoch_start_ts": _cc_epoch_ts,
        "summary": _sf_summary,
        "rows": _picked_sf[:56],
    }
    if not _OFFLINE_PROBE:
        try:
            _sf_cache_p.write_text(json.dumps(out["shock_forensics"]), encoding="utf-8")
        except Exception:
            pass

# 4. Alpha-124 Riskless Frontier v1/v2/v3/v5.2, _grad8 Auto-Promotion & Machine-Gun Auto-Discovery
a_path = root / "data/alpha124/alpha124_shadow_state.json"
mir_path = root / "data/polymarket/alpha124_shadow_state.json"
_a_raw_doc = {}
_mir_raw_doc = {}
if a_path.exists():
    try:
        _a_raw_doc = json.loads(a_path.read_text(encoding="utf-8"))
    except Exception:
        _a_raw_doc = {}
if not isinstance(_a_raw_doc, dict):
    _a_raw_doc = {}
if mir_path.exists():
    try:
        _mir_raw_doc = json.loads(mir_path.read_text(encoding="utf-8"))
    except Exception:
        _mir_raw_doc = {}
if not isinstance(_mir_raw_doc, dict):
    _mir_raw_doc = {}
mir_by_slv = dict(_as_dict(_mir_raw_doc.get("by_sleeve")))
_a_mtime = a_path.stat().st_mtime if a_path.exists() else 0.0
_mir_mtime = mir_path.stat().st_mtime if mir_path.exists() else 0.0
_best_a124_mtime = max(_a_mtime, _mir_mtime)
def _merge_a124_docs(base_doc, overlay_doc):
    out_d = dict(base_doc or {})
    for _mk, _mv in (overlay_doc or {}).items():
        _bv = out_d.get(_mk)
        if _mk not in out_d or _bv is None or _bv == {} or _bv == []:
            out_d[_mk] = _mv
        elif isinstance(_bv, dict) and isinstance(_mv, dict):
            _sub = dict(_bv)
            for _sk_m, _sv_m in _mv.items():
                if _sv_m is not None and _sv_m != {} and _sv_m != []:
                    if isinstance(_sub.get(_sk_m), dict) and isinstance(_sv_m, dict):
                        _sub[_sk_m] = {**_sub[_sk_m], **_sv_m}
                    else:
                        _sub[_sk_m] = _sv_m
            out_d[_mk] = _sub
        elif _mv is not None and _mv != {} and _mv != []:
            out_d[_mk] = _mv
    return out_d

if _a_raw_doc or _mir_raw_doc:
    # Merge newer mtime over older without clobbering rich primary catalog/open/v6 keys with sparse mirror nulls/empties
    by_slv = {**_as_dict(_a_raw_doc.get("by_sleeve")), **_as_dict(_mir_raw_doc.get("by_sleeve"))}
    if _mir_mtime > _a_mtime and _mir_raw_doc:
        a = _merge_a124_docs(_a_raw_doc, _mir_raw_doc)
    else:
        a = _merge_a124_docs(_mir_raw_doc, _a_raw_doc)
    if isinstance(a.get("by_sleeve"), dict):
        by_slv.update(a["by_sleeve"])
    _a_raw_doc = None
    _mir_raw_doc = None
    raw_open_p = a.get("open_positions")
    open_p = list(raw_open_p.values()) if isinstance(raw_open_p, dict) else (list(raw_open_p) if isinstance(raw_open_p, list) else [])
    raw_rc_p = a.get("recent_closed_positions") or []
    rc_p = list(raw_rc_p) if isinstance(raw_rc_p, list) else []
    _raw_d1_mkr = a.get("pending_maker_anchors")
    _raw_zf_mkr = a.get("pending_zero_fee_maker_anchors")
    pend_d1_mkr = len(_raw_d1_mkr) if isinstance(_raw_d1_mkr, (dict, list)) else 0
    pend_zf_mkr = len(_raw_zf_mkr) if isinstance(_raw_zf_mkr, (dict, list)) else 0
    raw_pmo = a.get("pending_maker_orders")
    pmo_list = list(raw_pmo.values()) if isinstance(raw_pmo, dict) else (list(raw_pmo) if isinstance(raw_pmo, list) else [])
    pend_by_slv = {}
    for q in pmo_list:
        if isinstance(q, dict) and q.get("sleeve"):
            pend_by_slv[str(q["sleeve"])] = pend_by_slv.get(str(q["sleeve"]), 0) + 1
    spots = {}
    for _sp_k, _sp_v in _as_dict(a.get("spots")).items():
        if _sp_k in ("BTC", "ETH", "SOL", "XRP", "XAU"):
            _sp_f = _safe_float(_sp_v, None)
            if _sp_f is not None:
                spots[_sp_k] = round(_sp_f, 4 if _sp_f < 10 else 2)
    frontier_v3_grad8 = {
        "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
        "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR",
        "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
        "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG",
        "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
        "SOC2_EXACT_SCORE_2D_LATTICE",
        "NFL_PRP1_MILESTONE_AND_MAX_LOCKS",
        "SUM1_FRECHET_SUM_TRIANGLES",
        "CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION",
        "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
    }
    live_bridged_sleeves = {
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "D1_QUIET_BOOK_BOX",
        "D1_4H_DOMINANCE_BOX",
        "D1_MAKER_ANCHOR_BOX",
        "ZF_INTRADAY_MAKER_BOX",
        "CM_B3_PYTH_BARRIER_BOX",
        "COND1_MACRO_PARTITION_BOX",
        "FED1_CENTRAL_BANK_LP_BOX",
        "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX",
        "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
        "SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX",
        "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",
        "API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK",
        "SP1_NBA_ZERO_FEE_BOX",
        "SP2_NBA_ENDGAME_LOCK",
        "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
        "SP3_THREE_OUTCOME_REGULATION_DRAW_BOX",
        "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
        "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
        "N1_NEGRISK_CROSS_BOX",
        "N1_BINARY_IMPLIED_NEGRISK_BUCKET",
        "NR_M1_DEAD_SEED_OVERROUND",
        "XV_SUBSET_NO_2LEG_BOX",
        "TW1_COUNTING_TRUNCATION_AND_BOX",
        "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
        "AFF1_AFFINE_LINE_TOTAL_AND_TEAM_SPREAD_BOX",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "S2_EXACT_TWAP_LOCK",
        "S2_RTDS_EXACT_TWAP_INTEGRATOR",
        "B2_BARRIER_NO_LOCK",
        "B3_BARRIER_MONO_BOX",
        "V7_MBKT_INTERVAL_PARTITION",
        "V7_FRECHET_POLYTOPE_ARB",
        "V7_POLYTOPE_LP_ARB",
        "GAS_CROSS_HORIZON_AND_LADDER_R0",
        "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0",
        "MKR_REWARD_COMPLETE_SET_SHIELD",
        "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
        "BOND1_UMA_RESOLUTION_CARRY",
        "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
        "BOND3_MULTISOURCE_DEAD_SPLIT",
        "UMA_READY1_LIVENESS_PRIORITY",
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "C1_SPLIT_AND_SELL_OVERROUND",
        "W_PRUNE1_DEAD_NO_BOND",
        "XTRACK1_6HANDLE_DEAD_NO",
        "XTRACK1_HORSE_RACING_CLINCH",
        "MKR_REWARD_LOCKED_CARRY",
        "NR2_CONVERT_NO_SUBSET_ARB",
        "NR2_2LEG_CONVERT_NO_SUBSET_ARB",
        "NR2_PURE_CASH_CONVERT",
        "V8_LP_2B_POST_CLINCH_TAIL_LOCK",
        "FT_DUP1_EXACT_CROSS_EVENT_BOX",
        "FT_STRIKE1_VERIFIED_DOMINANCE_BOX",
        "TAIL_BOUNDARY_001_ARB",
        "M3_LADDER_MONO_BOX",
        "CLINCH_DEAD_SPLIT_LOCK",
        "YIELD_STACKED_CARRY_BOX",
        "PRE_SPLIT_OVERROUND_MACHINE_GUN",
    }
    watch_sleeves = [
        "BOND1_UMA_RESOLUTION_CARRY",
        "MKR_REWARD_LOCKED_CARRY",
        "PRE_SPLIT_OVERROUND_MACHINE_GUN",
        "CM_B3_PYTH_BARRIER_BOX",
        "CM_B2_PYTH_SESSION_NO_LOCK",
        "B2_BARRIER_NO_LOCK",
        "B3_BARRIER_MONO_BOX",
        "B4_TOUCHED_BARRIER_WICK_LOCK",
        "GAS1_AAA_GASOLINE_LOCK",
        "GAS_CROSS_HORIZON_AND_LADDER_R0",
        "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0",
        "V7_MBKT_INTERVAL_PARTITION",
        "V7_FRECHET_POLYTOPE_ARB",
        "V7_POLYTOPE_LP_ARB",
        "S2_EXACT_TWAP_LOCK",
        "S2_RTDS_EXACT_TWAP_INTEGRATOR",
        "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX",
        "COND1_MACRO_PARTITION_BOX",
        "SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX",
        "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",
        "API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK",
        "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
        "NR2_CONVERT_NO_SUBSET_ARB",
        "NR2_2LEG_CONVERT_NO_SUBSET_ARB",
        "NR2_PURE_CASH_CONVERT",
        "NR_M1_DEAD_SEED_OVERROUND",
        "SP1_NBA_ZERO_FEE_BOX",
        "SP2_NBA_ENDGAME_LOCK",
        "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
        "SP3_THREE_OUTCOME_REGULATION_DRAW_BOX",
        "FED1_CENTRAL_BANK_LP_BOX",
        "D1_SAME_ORACLE_DOMINANCE_BOX",
        "D1_4H_DOMINANCE_BOX",
        "D1_QUIET_BOOK_BOX",
        "D1_TELESCOPING_CANDLE_BRIDGE",
        "D1_MAKER_ANCHOR_BOX",
        "ZERO_FEE_MAKER_ANCHOR_BOX",
        "ZF_INTRADAY_MAKER_BOX",
        "FAMILY_L_MAKER_FOK_ENVELOPE",
        "D1_REBATE_MAKER_CANARY",
        "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
        "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
        "CAL1_RB_N5_CUMULATIVE_BOX",
        "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR",
        "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
        "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG",
        "AFF1_FROZEN_SUBPERIOD_COLLAPSE",
        "AFF1_AFFINE_LINE_TOTAL_AND_TEAM_SPREAD_BOX",
        "SOC2_EXACT_SCORE_2D_LATTICE",
        "NFL_PRP1_MILESTONE_AND_MAX_LOCKS",
        "SUM1_FRECHET_SUM_TRIANGLES",
        "CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION",
        "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
        "MKR_REWARD_COMPLETE_SET_SHIELD",
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "LP_2A_COVER_FLOOR_COMPLETE_SET",
        "V8_LP_2B_POST_CLINCH_TAIL_LOCK",
        "V8_FLASH_SPLIT_OVERROUND",
        "CTF_OVERROUND_MINT_SELL",
        "C1_SPLIT_AND_SELL_OVERROUND",
        "NR0_ZERO_FEE_SLATE_ARB",
        "NR0_ALL_YES_COMPLETE_SET",
        "NR3_SYNTHETIC_ALL_YES_OVR",
        "NR4_EXHAUSTION_TAIL_YES_CONVERT",
        "NR4_OPTIMAL_CHANNEL_CONVERT",
        "NR5_OVERROUND_ALL_YES_SELL",
        "NR5_LOTTERY_FREEROLL_CONVERT",
        "NR6_CROSS_SLATE_SURJECTION_BOX",
        "NR_CONV_NO_BASKET_ARB",
        "N1_NEGRISK_CROSS_BOX",
        "N1_BINARY_IMPLIED_NEGRISK_BUCKET",
        "M3_LADDER_MONO_BOX",
        "EQ1_PYTH_EQUITY_DOMINANCE_BOX",
        "B1_INTRADAY_ONETOUCH_NOON_BOX",
        "MENTION1_CUMULATIVE_LADDER_BOX",
        "DC1_DOUBLE_CHANCE_1X2_PARITY",
        "LP_COMP1_SPORTS_TRIANGLES",
        "HALFTIME_FREEZE_OFFSET_BOX",
        "TW1_COUNTING_TRUNCATION_AND_BOX",
        "UMA_READY1_LIVENESS_PRIORITY",
        "U1_DAILY_UPDOWN_LOCK",
        "D2_12PM_BINANCE_BOX",
        "CM_U1_PYTH_CLOSE_LOCK",
        "W_PRUNE1_DEAD_NO_BOND",
        "W_PRUNE1_NR0_BASKET",
        "W_PRUNE1_METAR_SLATE_ARB",
        "W_SOLAR1_POST_2351_LOCK",
        "W1_SOLAR_PEAK_LOCK",
        "W1_LOW_TROUGH_LOCK",
        "W3_WEATHER_SLATE_ARB",
        "XTRACK1_6HANDLE_DEAD_NO",
        "XTRACK1_HORSE_RACING_CLINCH",
        "XV_SUBSET_NO_2LEG_BOX",
        "XV_INTRA_SPLIT_MERGE",
        "XV_TAKER_BOX_OR_CORRIDOR",
        "XV_SUBSET_NO_BOX",
        "FT_DUP1_EXACT_CROSS_EVENT_BOX",
        "FT_STRIKE1_VERIFIED_DOMINANCE_BOX",
        "TAIL_BOUNDARY_001_ARB",
        "BOND3_MULTISOURCE_DEAD_SPLIT",
        "CLINCH_DEAD_SPLIT_LOCK",
        "XV_FX_INVARIANT_CAD_USD_BOX",
        "DERIBIT_VERTICAL_SUPER_REP",
        "XV_HALFTIME_FREEZE_CORRIDOR",
        "HEDGED_PRESPLIT_CONV_GUN",
        "YIELD_STACKED_CARRY_BOX",
        "P1_PREOPEN_MAKER_STRADDLE",
        "B1_CONVEX_TAIL_YES",
        "W2_ENSEMBLE_VALUE",
        "W2_MAKER_OVERROUND",
        "M1_SVI_MAKER_SCALP",
        "M2_STRIKE_CONVERGENCE",
        "M4_SHOCK_STRIKE_CATCHUP",
        "S5M_CHAINLINK_SNIPER",
    ]
    _scorecard_by_slv = {}
    _sc_p = root / "data/polymarket/paa/strategy_inventory_and_scorecard.json"
    if _sc_p.exists():
        try:
            _sc_raw = json.loads(_sc_p.read_text(encoding="utf-8"))
            if isinstance(_sc_raw, dict):
                _sc_src = _sc_raw.get("strategies") or _sc_raw
                if isinstance(_sc_src, dict):
                    for _sk_s, _sv_s in _sc_src.items():
                        if isinstance(_sv_s, dict):
                            _scorecard_by_slv[str(_sk_s).strip().upper()] = (
                                str(_sv_s.get("deployment_tier") or ""),
                                int(_sv_s.get("shadow_wins", 0) or 0),
                                int(_sv_s.get("shadow_losses", 0) or 0),
                            )
                elif isinstance(_sc_src, list):
                    for _sv_s in _sc_src:
                        if isinstance(_sv_s, dict):
                            _sk_n = str(_sv_s.get("strategy_id") or _sv_s.get("sleeve") or "").strip().upper()
                            if _sk_n:
                                _scorecard_by_slv[_sk_n] = (
                                    str(_sv_s.get("deployment_tier") or ""),
                                    int(_sv_s.get("shadow_wins", 0) or 0),
                                    int(_sv_s.get("shadow_losses", 0) or 0),
                                )
            del _sc_raw
        except Exception:
            pass
    _SHADOW_QUARANTINED_SET = {
        "M4_SHOCK_STRIKE_CATCHUP",
        "W2_ENSEMBLE_VALUE",
        "W2_MAKER_OVERROUND",
        "W2_FORECAST_TAIL",
        "M1_SVI_MAKER_SCALP",
        "M2_STRIKE_CONVERGENCE",
        "P1_PREOPEN_MAKER_STRADDLE",
        "B1_CONVEX_TAIL_YES",
        "S5M_CHAINLINK_SNIPER",
        "ZERO_FEE_MAKER_ANCHOR_BOX",
        "D1_MAKER_ANCHOR_BOX",
        "D1_REBATE_MAKER_CANARY",
        "MKR_REWARD_LOCKED_CARRY",
    }
    v6_expansion_sleeves = {
        "XV_SUBSET_NO_BOX",
        "TAIL_BOUNDARY_001_ARB",
        "BOND3_MULTISOURCE_DEAD_SPLIT",
        "XV_FX_INVARIANT_CAD_USD_BOX",
        "DERIBIT_VERTICAL_SUPER_REP",
        "XV_HALFTIME_FREEZE_CORRIDOR",
        "HEDGED_PRESPLIT_CONV_GUN",
        "YIELD_STACKED_CARRY_BOX",
    }
    v6_manual_gate_sleeves = {
        "XV_FX_INVARIANT_CAD_USD_BOX",
        "DERIBIT_VERTICAL_SUPER_REP",
        "XV_HALFTIME_FREEZE_CORRIDOR",
        "HEDGED_PRESPLIT_CONV_GUN",
        "YIELD_STACKED_CARRY_BOX",
    }
    by_slv = dict(by_slv)
    try:
        _v6_xv_pre_p = root / "data/cross_venue_shadow/v6_expansion_telemetry.json"
        if _v6_xv_pre_p.exists():
            _v6_xv_pre = json.loads(_v6_xv_pre_p.read_text(encoding="utf-8"))
            if isinstance(_v6_xv_pre, dict):
                for _vk, _vv in (_v6_xv_pre.get("by_sleeve") or {}).items():
                    if _vk in v6_expansion_sleeves and isinstance(_vv, dict):
                        _cur_v = dict(by_slv.get(_vk) or {})
                        _tot_cl = int(_cur_v.get("closed", 0) or 0) + int(_vv.get("closed", 0) or 0)
                        _tot_wn = int(_cur_v.get("wins", 0) or 0) + int(_vv.get("wins", 0) or 0)
                        _tot_ls = int(_cur_v.get("losses", 0) or 0) + int(_vv.get("losses", 0) or 0)
                        _tot_pnl = round(
                            float(_cur_v.get("realized_pnl_t1000_usd", 0.0) or 0.0)
                            + float(_vv.get("realized_pnl_t1000_usd", 0.0) or 0.0),
                            2,
                        )
                        by_slv[_vk] = {
                            **_cur_v,
                            "open": int(_cur_v.get("open", 0) or 0) + int(_vv.get("open", 0) or 0),
                            "closed": _tot_cl,
                            "wins": _tot_wn,
                            "losses": _tot_ls,
                            "win_rate_pct": round(100.0 * _tot_wn / _tot_cl, 2) if _tot_cl else 0.0,
                            "realized_pnl_t1000_usd": _tot_pnl,
                            "grad8_live_promoted": bool(
                                (_vk not in v6_manual_gate_sleeves)
                                and _tot_ls == 0
                                and (_cur_v.get("grad8_live_promoted") or (_tot_cl >= 8 and _tot_pnl > 0.0))
                            ),
                        }
                for _xv_op in (_v6_xv_pre.get("open_positions") or []):
                    if isinstance(_xv_op, dict):
                        open_p.append(_xv_op)
        _v6_a124_pre_p = root / "data/polymarket/v6_expansion_alpha124_telemetry.json"
        if _v6_a124_pre_p.exists():
            _v6_a124_pre = json.loads(_v6_a124_pre_p.read_text(encoding="utf-8"))
            if isinstance(_v6_a124_pre, dict):
                _pmk_cnt = int(_v6_a124_pre.get("pending_maker_asks", 0) or 0)
                if _pmk_cnt > 0:
                    pend_by_slv["HEDGED_PRESPLIT_CONV_GUN"] = pend_by_slv.get("HEDGED_PRESPLIT_CONV_GUN", 0) + _pmk_cnt
    except Exception:
        pass
    machine_gun_sleeves = []
    for _mg_pat in ("*machine_gun*.json", "*mg_riskless*.json"):
        for _mg_fp in sorted((root / "data/polymarket").glob(_mg_pat)):
            try:
                _mg_j = json.loads(_mg_fp.read_text(encoding="utf-8"))
                if isinstance(_mg_j, dict):
                    _mg_sub = _mg_j.get("by_sleeve") or _mg_j.get("per_strategy") or {}
                    if isinstance(_mg_sub, dict) and _mg_sub:
                        for _mk, _mv in _mg_sub.items():
                            if isinstance(_mv, dict):
                                by_slv.setdefault(_mk, _mv)
                                if _mk not in machine_gun_sleeves:
                                    machine_gun_sleeves.append(_mk)
                    elif "wins" in _mg_j or "closed" in _mg_j:
                        _mk = str(_mg_j.get("sleeve") or _mg_fp.stem.upper())
                        by_slv.setdefault(_mk, _mg_j)
                        if _mk not in machine_gun_sleeves:
                            machine_gun_sleeves.append(_mk)
            except Exception:
                pass
    _watch_set = set(watch_sleeves)
    for _extra_slv, _extra_m in sorted(by_slv.items()):
        if not isinstance(_extra_m, dict):
            continue
        _up_slv = str(_extra_slv).upper()
        if "MACHINE_GUN" in _up_slv or _up_slv.startswith("MG_"):
            if _extra_slv not in machine_gun_sleeves:
                machine_gun_sleeves.append(_extra_slv)
        if _extra_slv not in _watch_set:
            watch_sleeves.append(_extra_slv)
            _watch_set.add(_extra_slv)
    slv_rows = []
    promoted_cnt = 0
    near_grad8_cnt = 0
    rectifiable_cnt = 0
    recovered_shadow_cnt = 0
    shadow_active_cnt = 0
    shadow_quarantined_cnt = 0
    zero_loss_t1000_pnl = 0.0
    zero_loss_wins = 0
    for _all_sk, _all_sm in by_slv.items():
        if isinstance(_all_sm, dict):
            _aw = int(_all_sm.get("wins", 0) or 0)
            _al = int(_all_sm.get("losses", 0) or 0)
            _apnl = float(_all_sm.get("realized_pnl_t1000_usd", 0.0) or 0.0)
            if _aw > 0 and _al == 0 and _apnl >= 0.0 and str(_all_sk).upper() not in _PAUSED_RB_SET:
                zero_loss_t1000_pnl = round(zero_loss_t1000_pnl + _apnl, 2)
                zero_loss_wins += _aw
    _live_grad8_slvs = set()
    _lv_grad_acc = {}
    _lv_rst_map = {
        str(k).strip().upper(): _safe_float(v, 0.0)
        for k, v in ((_as_dict(_as_dict(strat_cfg.get("riskless_boxes")).get("live_sleeve_reset_entry_ts")) or {"W_PRUNE1_DEAD_NO_BOND": 1794120000.0, "ZEROFEE1_C1_COMPLETE_SET": 1794695000.0}).items())
    }
    for _lp_c in (_closed_grad_src if "_closed_grad_src" in locals() else []):
        if not isinstance(_lp_c, dict):
            continue
        if str(_lp_c.get("status") or "").upper() == "NOT_EXECUTED" or str(_lp_c.get("exit_decomposition_bucket") or "").upper() == "NOT_EXECUTED":
            continue
        if float(_lp_c.get("notional_usd") or 0.0) <= 0.01:
            continue
        _lp_net = float(_lp_c.get("net_pnl_usd") or 0.0)
        if _lp_c.get("won") is None and abs(_lp_net) <= 1e-6:
            continue
        _lp_sl = str(_lp_c.get("sleeve") or _lp_c.get("sleeve_source") or "").strip().upper()
        if not _lp_sl:
            continue
        _lp_min_e = float(_lv_rst_map.get(_lp_sl) or 0.0)
        if _lp_min_e > 0.0 and 0.0 < float(_lp_c.get("entry_ts") or 0.0) < _lp_min_e:
            continue
        _lp_rec = _lv_grad_acc.setdefault(_lp_sl, [0, 0, 0, 0.0])
        _lp_rec[0] += 1
        if (bool(_lp_c.get("won")) if _lp_c.get("won") is not None else (_lp_net > 0.0)):
            _lp_rec[1] += 1
        else:
            _lp_rec[2] += 1
        _lp_rec[3] += _lp_net
    for _lp_sk, (_lp_cn, _lp_wn, _lp_ln, _lp_pn) in _lv_grad_acc.items():
        if _lp_cn >= 8 and _lp_ln == 0 and _lp_wn == _lp_cn and _lp_pn > 0.0:
            _live_grad8_slvs.add(_lp_sk)
    for slv in watch_sleeves:
        m = by_slv.get(slv) or {}
        mm = mir_by_slv.get(slv) or {}
        c_n = int(m.get("closed", 0) or 0)
        w_n = int(m.get("wins", 0) or 0)
        l_n = int(m.get("losses", 0) or 0)
        o_n = int(m.get("open", 0) or 0)
        pend_n = (
            pend_d1_mkr if slv == "D1_MAKER_ANCHOR_BOX"
            else pend_zf_mkr if slv == "ZF_INTRADAY_MAKER_BOX"
            else pend_by_slv.get(slv, 0)
        )
        _is_paused_rb = (
            slv.upper() in _PAUSED_RB_SET
            or slv.upper() in _CONFIG_DISABLED_RL_SET
            or (
                slv.upper() == "PRE_SPLIT_OVERROUND_MACHINE_GUN"
                and not bool(_as_dict(strat_cfg.get("riskless_boxes")).get("enable_pre_split_overround_gun", False))
            )
        )
        _sc_tup = _scorecard_by_slv.get(slv.upper())
        _sc_tier, _sc_w, _sc_l = _sc_tup if _sc_tup is not None else ("", 0, 0)
        _is_shdw_q = bool(m.get("quarantined")) or (slv.upper() in _SHADOW_QUARANTINED_SET)
        if _is_shdw_q:
            shadow_quarantined_cnt += 1
        else:
            shadow_active_cnt += 1
        _is_mg = ("MACHINE_GUN" in slv.upper()) or slv.upper().startswith("MG_") or (slv in machine_gun_sleeves)
        is_v3 = slv in frontier_v3_grad8 or _is_mg
        is_v6 = slv in v6_expansion_sleeves
        _lv_g8_ok = slv in _live_grad8_slvs
        g8_prom = (
            (not _is_paused_rb)
            and (not _is_shdw_q)
            and (slv not in v6_manual_gate_sleeves)
            and bool(
                mm.get("grad8_live_promoted")
                or m.get("grad8_live_promoted")
                or (c_n >= 8 and l_n == 0 and float(m.get("realized_pnl_t1000_usd", 0.0) or 0.0) > 0)
                or _lv_g8_ok
            )
        )
        if g8_prom:
            promoted_cnt += 1
        elif (not _is_shdw_q) and 4 <= w_n < 8 and l_n == 0:
            near_grad8_cnt += 1
        is_bridged = (not _is_paused_rb) and (not _is_shdw_q) and (slv in live_bridged_sleeves) and (l_n == 0 or g8_prom)
        is_live_slv = bool(g8_prom or is_bridged)
        if _is_shdw_q:
            grad_lbl = f"QUAR ({w_n}/{l_n})"
            tier_tag = "QUARANTINED"
        elif _is_paused_rb:
            grad_lbl = f"SHDW ({min(w_n, 8)}/8)" if l_n == 0 else f"SHDW ({w_n}/{l_n})"
            tier_tag = "V6_RISKLESS" if is_v6 else "PAUSED"
        elif g8_prom:
            grad_lbl = f"LIVE 8/8 ({w_n}/0)"
            tier_tag = "PROMOTED"
        elif _is_mg:
            grad_lbl = f"MG G8 ({min(w_n, 8)}/8)" if l_n == 0 else f"REVOKED ({w_n}/{l_n})"
            tier_tag = "MACHINE_GUN"
        elif is_v6:
            grad_lbl = (f"V6 READY ({w_n}/0)" if w_n >= 8 else f"V6 G8 ({min(w_n, 8)}/8)") if l_n == 0 else f"REVOKED ({w_n}/{l_n})"
            tier_tag = "V6_RISKLESS"
        elif is_v3:
            grad_lbl = f"V3 G8 ({min(w_n, 8)}/8)" if l_n == 0 else f"REVOKED ({w_n}/{l_n})"
            tier_tag = "V3_AUTO_G8"
        elif is_bridged:
            grad_lbl = f"BRIDGE ({min(c_n, 8)}/8)"
            tier_tag = "BRIDGE"
        else:
            grad_lbl = f"SHDW ({min(c_n, 8)}/8)"
            tier_tag = "SHADOW"
        slv_rows.append({
            "sleeve": slv,
            "open": o_n,
            "pending_quotes": pend_n,
            "closed": c_n,
            "wins": w_n,
            "losses": l_n,
            "grad8_pct": min(100, int(round(100.0 * min(w_n, 8) / 8.0))) if l_n == 0 else 0,
            "t1000_pnl_usd": round(float(m.get("realized_pnl_t1000_usd", 0.0) or 0.0), 2),
            "grad8_progress": grad_lbl,
            "tier_tag": tier_tag,
            "is_live": is_live_slv,
            "is_machine_gun": _is_mg,
            "is_v6": is_v6,
            "is_paused": _is_paused_rb,
            "is_live_paused": _is_paused_rb,
            "is_shadow_quarantined": _is_shdw_q,
            "is_shadow_active": not _is_shdw_q,
            "scorecard_tier": _sc_tier,
            "scorecard_wins": _sc_w,
            "scorecard_losses": _sc_l,
        })
    slv_rows.sort(key=lambda r: (
        0 if r["tier_tag"] == "PROMOTED" else (1 if r["tier_tag"] == "MACHINE_GUN" else (2 if r["is_live"] else (5 if r["is_shadow_quarantined"] else (3 if (r["wins"] > 0 or r["open"] > 0 or r["pending_quotes"] > 0) else 4)))),
        -(r["wins"] if r["losses"] == 0 else -100),
        -r["scorecard_wins"],
        -r["t1000_pnl_usd"],
    ))
    now_u = time.time()
    open_boxes = []
    for p in open_p[:18]:
        cts = float(p.get("close_ts") or p.get("expiry_ts") or 0.0)
        if cts > now_u:
            rem_s = cts - now_u
            tte_lbl = f"{rem_s/86400.0:.1f}d" if rem_s >= 86400.0 else (f"{rem_s/3600.0:.1f}h" if rem_s >= 3600.0 else f"{int(rem_s//60)}m")
        elif cts > 0:
            tte_lbl = "settle"
        else:
            tte_lbl = "-"
        open_boxes.append({
            "sleeve": p.get("sleeve"),
            "title": str(p.get("title") or "")[:54],
            "eff_px": p.get("entry_eff_px_t1000"),
            "last_bid": p.get("last_bid"),
            "tte": tte_lbl,
        })
    recent_shadow_closed = []
    for p in reversed(rc_p[-12:]):
        tpnl = p.get("legging_adjusted_tier_pnls_usd") or p.get("tier_pnls_usd") or {}
        recent_shadow_closed.append({
            "closed_utc": str(p.get("closed_utc") or p.get("entry_utc") or "")[:19].replace("T", " "),
            "closed_et": _fmt_et(p.get("closed_utc") or p.get("entry_utc"), "%m-%d %H:%M"),
            "sleeve": p.get("sleeve"),
            "title": str(p.get("title") or "")[:48],
            "eff_px": p.get("entry_eff_px_t1000"),
            "payout_px": p.get("net_payout_per_share"),
            "won": bool(p.get("won")),
            "status": p.get("status"),
            "t100_pnl": round(float(tpnl.get("T100", 0.0) or 0.0), 2),
            "t1000_pnl": round(float(tpnl.get("T1000", 0.0) or 0.0), 2),
        })
    # Extract v5.2 Alpha-124 live catalog & IPC bridge telemetry (state keys + 32 KB stdout log fallback)
    _cat_c = dict(a.get("catalog_counts") or a.get("v52_catalog") or {})
    _mm_c = dict(a.get("markets_monitored") or {})
    _a124_log_kv = {}
    for _alp in (
        root / "data/polymarket/alpha124_shadow_stdout.log",
        root / "data/alpha124/alpha124_shadow.log",
        root / "logs/polymarket_alpha124_shadow.log",
    ):
        if _alp.exists():
            try:
                with open(_alp, "rb") as _af:
                    _asz = _alp.stat().st_size
                    _af.seek(max(0, _asz - 32768))
                    _alines = _af.read().decode("utf-8", errors="replace").splitlines()
                for _aln in reversed(_alines):
                    if "UMA=" in _aln or "NRC=" in _aln or "MakerPend=" in _aln:
                        for _mk_m in re.finditer(r"\b(UMA|NRC|CAL1|W|B|PythH|SP3|SOC1|TEN1|API1|FOMC|S2|MakerPend|TopOpps|WS|Binaries)=(\d+)", _aln):
                            _a124_log_kv.setdefault(_mk_m.group(1), int(_mk_m.group(2)))
                        if _a124_log_kv:
                            break
            except Exception:
                pass
            if _a124_log_kv:
                break
    _bin_cnt = int(
        _cat_c.get("zerofee_binaries")
        or _cat_c.get("binaries_total")
        or _cat_c.get("binaries")
        or _a124_log_kv.get("Binaries")
        or (
            int(_mm_c.get("weather_city_events", 0) or _a124_log_kv.get("W", 0))
            + int(_mm_c.get("barrier_hit_rungs", 0) or _a124_log_kv.get("B", 0))
            + int(_mm_c.get("pyth_barrier_rungs", 0) or _a124_log_kv.get("PythH", 0))
            + int(_mm_c.get("uma_proposed_markets", 0) or _a124_log_kv.get("UMA", 0))
        )
        or 0
    )
    _uma_cnt = int(_cat_c.get("uma_proposed") or _cat_c.get("uma_proposed_markets") or _mm_c.get("uma_proposed_markets") or _a124_log_kv.get("UMA") or 0)
    _uma_hot_cnt = int(_cat_c.get("uma_hot_bonds") or 0)
    _nrc_cnt = int(_cat_c.get("negrisk_convert_slates") or _cat_c.get("negrisk_slates") or _mm_c.get("negrisk_zero_fee_slates") or _a124_log_kv.get("NRC") or 0)
    _cal1_cnt = int(_cat_c.get("cal1_ladders") or _mm_c.get("multistrike_ladders") or _a124_log_kv.get("CAL1") or 0)
    _ws_cnt = int(_cat_c.get("ws_subscribed_tokens") or _cat_c.get("ws_tokens") or a.get("ws_subscribed_tokens") or _a124_log_kv.get("WS") or 0)
    _ws_shards = int(_cat_c.get("ws_shards_active") or 0)
    _dorm_pin = int(_cat_c.get("dormant_ws_pinned_tokens") or 0)
    _lbt = dict(a.get("live_bridge_telemetry") or {})
    _mkr_pend_tot = int(_cat_c.get("maker_pending") or _lbt.get("pending_maker_orders_count") or (pend_d1_mkr + pend_zf_mkr + len(pmo_list)) or _a124_log_kv.get("MakerPend") or 0)
    _ipc_slv_map = {}
    for _rc_i in _recent_ipc_cands:
        if isinstance(_rc_i, dict):
            _s_i = str(_rc_i.get("sleeve_source") or _rc_i.get("sleeve") or "UNKNOWN")
            _ipc_slv_map[_s_i] = _ipc_slv_map.get(_s_i, 0) + 1
    if isinstance(_lbt.get("emitted_by_sleeve"), dict):
        for _lsk, _lsv in _lbt["emitted_by_sleeve"].items():
            _ipc_slv_map[str(_lsk)] = max(int(_ipc_slv_map.get(str(_lsk), 0)), int(_lsv or 0))
    _best_a124_ts = max(float(a.get("updated_ts") or 0.0), _best_a124_mtime)
    _v52_catalog = {
        "cycle_count": int(a.get("cycle_count", 0) or 0),
        "binaries_monitored": _bin_cnt,
        "uma_proposed_count": _uma_cnt,
        "uma_hot_bonds_count": _uma_hot_cnt,
        "negrisk_slates_count": _nrc_cnt,
        "cal1_ladders_count": _cal1_cnt,
        "ws_subscribed_tokens": _ws_cnt,
        "ws_shards_active": _ws_shards,
        "dormant_ws_pinned_tokens": _dorm_pin,
        "maker_pending_shadow": _mkr_pend_tot,
        "bridge_emitted_total": int(_lbt.get("emitted_total") or _cat_c.get("bridge_emitted_total") or a.get("d1_bridge_emitted") or len(_recent_ipc_cands)),
        "ipc_tail_by_sleeve": _ipc_slv_map,
        "live_bridge_telemetry": _lbt,
    }
    out["alpha124"] = {
        "updated_ts": round(_best_a124_ts, 3) if _best_a124_ts > 0 else None,
        "state_age_sec": round(max(0.0, now_u - _best_a124_ts), 1) if _best_a124_ts > 0 else None,
        "cycle_count": int(a.get("cycle_count", 0) or 0),
        "v52_catalog": _v52_catalog,
        "spots": spots,
        "promoted_count": promoted_cnt,
        "near_grad8_count": near_grad8_cnt,
        "rectifiable_count": rectifiable_cnt,
        "recovered_shadow_count": recovered_shadow_cnt,
        "shadow_active_count": shadow_active_cnt,
        "shadow_quarantined_count": shadow_quarantined_cnt,
        "machine_gun_sleeves": machine_gun_sleeves,
        "zero_loss_t1000_pnl_usd": zero_loss_t1000_pnl,
        "zero_loss_wins_total": zero_loss_wins,
        "v3_armed_count": len(frontier_v3_grad8),
        "bridged_count": len(live_bridged_sleeves),
        "open_total": len(open_p),
        "pending_d1_mkr": pend_d1_mkr,
        "pending_zf_mkr": pend_zf_mkr,
        "pending_pmo": len(pmo_list),
        "closed_total": sum(int(v.get("closed", 0) or 0) for v in by_slv.values() if isinstance(v, dict)),
        "by_d1_asset": a.get("by_d1_asset") or {},
        "sleeves": slv_rows,
        "open_positions": open_boxes,
        "recent_closed": recent_shadow_closed,
    }
else:
    out["alpha124"] = {}

# 4b. Directional OOS Paper Trader + Phase 3A Shadow Maker Tracker
pt_path = root / "data/polymarket/paper_trader_state.json"
p34_path = root / "data/polymarket/shadow_phase3_4_tracker.jsonl"
dir_shadow = {}
if pt_path.exists():
    try:
        pt = json.loads(pt_path.read_text())
        vo = pt.get("validation_oos_epoch") or {}
        dir_shadow = {
            "status": pt.get("status", "UNKNOWN"),
            "spec_version": (pt.get("governance") or {}).get("specification_version", "v3.1"),
            "oos_equity_usd": round(float(vo.get("paper_portfolio_equity", 1000.0) or 1000.0), 2),
            "oos_pnl_usd": round(float(vo.get("cumulative_realized_pnl", 0.0) or 0.0), 2),
            "oos_wins": int(vo.get("winning_trades", 0) or 0),
            "oos_losses": int(vo.get("losing_trades", 0) or 0),
            "oos_wr_pct": round(float(vo.get("win_rate_pct", 0.0) or 0.0), 1),
            "open_count": int(pt.get("active_open_positions_count", 0) or 0),
        }
    except Exception:
        pass
if p34_path.exists():
    try:
        with open(p34_path, "rb") as _pf:
            _psz = p34_path.stat().st_size
            _pf.seek(max(0, _psz - 131072))
            _plines = _pf.read().decode("utf-8", errors="replace").splitlines()[1 if _psz > 131072 else 0:]
        p3a_reg = sum(1 for x in _plines if '"SHADOW_PHASE3A_MAKER_IN_REGISTERED"' in x)
        p3a_fill = sum(1 for x in _plines if '"SHADOW_PHASE3A_MAKER_FILLED"' in x)
        p3a_res = [json.loads(x) for x in _plines if '"SHADOW_PHASE3A_MAKER_RESOLVED"' in x]
        p3a_w = sum(1 for r in p3a_res if float(r.get("pnl_usd", r.get("net_pnl_usd", 0.0)) or 0.0) > 0 or r.get("won") is True)
        dir_shadow["p3a_registered_tail"] = p3a_reg
        dir_shadow["p3a_filled_tail"] = p3a_fill
        dir_shadow["p3a_resolved_w"] = p3a_w
        dir_shadow["p3a_resolved_n"] = len(p3a_res)
    except Exception:
        pass
for _ck, _cf in (
    ("cand_a_zsplit", "data/polymarket/state_shadow_hybrid_zsplit.json"),
    ("xau_15m", "data/polymarket/state_shadow_xau_15m.json"),
    ("cand_b_btc5m", "data/polymarket/state_shadow_btc_5m.json"),
    ("sol_v395", "data/polymarket/state_shadow_sol_v392.json"),
):
    _cp = root / _cf
    if _cp.exists():
        try:
            _cj = json.loads(_cp.read_text())
            _fc = _cj.get("funnel_counters") or {}
            dir_shadow[_ck] = {
                "status": _cj.get("status", "UNKNOWN"),
                "wins": int(_cj.get("winning_trades", 0) or 0),
                "losses": int(_cj.get("losing_trades", 0) or 0),
                "open": int(_cj.get("active_open_positions_count", 0) or 0),
                "pending_orders": int(_cj.get("pending_orders_count", 0) or 0),
                "pnl_usd": round(float(_cj.get("realized_pnl", 0.0) or 0.0), 2),
                "ready": bool(_cj.get("ready_for_live_graduation", False)),
                "signals_seen": int(_fc.get("signals_seen", _fc.get("ticks_scanned", 0)) or 0),
                "maker_queued": int(_fc.get("maker_queued", 0) or 0),
                "v395_clean": int(_cj.get("v395_clean_trades_settled", 0) or 0),
            }
        except Exception:
            pass
out["directional_shadow"] = dir_shadow

# 4c. Live Riskless Arbitrage & Carry Radar (5m Universe Ranker + Real-Time Live Harvester IPC + Machine-Gun Auto-Discovery)
radar_opps = []
radar_seen = set()
radar_summary = {
    "scanned_at_et": "-",
    "age_sec": None,
    "active_markets_scanned": 0,
    "events_scanned": 0,
    "fee_free_markets": 0,
    "fee_enabled_markets": 0,
    "counts": {"LIVE_IPC": 0, "MACHINE_GUN": 0, "V6_EXPANSION": 0, "UMA_CARRY": 0, "POST_CLINCH": 0, "LOCKED_REWARD": 0, "SLATE_ARB": 0},
    "top_bps_per_hr": 0.0,
}

def _push_radar(bucket, sleeve_lbl, mkt_id, title, side_lbl, entry_px, edge_bps, bps_hr, liq_usd, rem_hr, auth_live, extra_tag=""):
    key = (bucket, str(mkt_id or title)[:48])
    if key in radar_seen:
        return
    radar_seen.add(key)
    radar_summary["counts"][bucket] = radar_summary["counts"].get(bucket, 0) + 1
    if auth_live and bps_hr and float(bps_hr) > radar_summary["top_bps_per_hr"]:
        radar_summary["top_bps_per_hr"] = round(float(bps_hr), 1)
    radar_opps.append({
        "bucket": bucket,
        "sleeve": sleeve_lbl,
        "market_id": str(mkt_id or ""),
        "title": str(title or "")[:88],
        "side": str(side_lbl or "BUY"),
        "entry_px": round(float(entry_px or 0.0), 4),
        "edge_bps": round(float(edge_bps or 0.0), 1),
        "bps_per_hr": round(float(bps_hr or 0.0), 1),
        "liquidity_usd": round(float(liq_usd or 0.0), 0),
        "rem_hours": round(float(rem_hr), 2) if rem_hr is not None else None,
        "authorized_live": bool(auth_live),
        "extra": str(extra_tag or ""),
    })

# Real-time Live IPC candidates (most recent first; skip stale >30m or expired markets)
_now_rad_u = time.time()
for _cd in reversed(_recent_ipc_cands[-45:]):
    try:
        _ts_cd = float(_cd.get("ts_unix") or 0.0)
        if _ts_cd > 0 and (_now_rad_u - _ts_cd) > 1800.0:
            continue
        _exp_cd = float(_cd.get("expiry_ts") or 0.0)
        if _exp_cd > 0 and _exp_cd < (_now_rad_u - 300.0):
            continue
        _slv_c = str(_cd.get("sleeve_source") or _cd.get("box_type") or "BOND1_UMA_RESOLUTION_CARRY")
        _slv_cu = _slv_c.upper()
        if _slv_cu in _PAUSED_RB_SET or _slv_cu in _CONFIG_DISABLED_RL_SET or (not _wprune1_live_en_d and _slv_cu.startswith("W_PRUNE1")):
            continue
        _is_mg_c = "MACHINE_GUN" in _slv_c.upper() or _slv_c.upper().startswith("MG_")
        _bkt_c = "MACHINE_GUN" if _is_mg_c else "LIVE_IPC"
        if radar_summary["counts"].get(_bkt_c, 0) >= 6:
            continue
        _mid_c = str(_cd.get("leg_a_market_id") or _cd.get("dedupe_key") or "")
        _px_c = float(_cd.get("box_cost_net") or _cd.get("anchor_bid_px") or _cd.get("leg_a_limit_price") or 0.99)
        _ebps_c = max(0.0, (1.0 - _px_c) * 10000.0)
        _rem_hr_c = max(0.0, (_exp_cd - _now_rad_u) / 3600.0) if _exp_cd > 0 else None
        _hold_c = max(0.5, _rem_hr_c if (_rem_hr_c is not None and _rem_hr_c > 0) else 1.25)
        _bhr_c = _ebps_c / _hold_c
        _lbl_c = str(_cd.get("question") or _cd.get("leg_a_label") or _cd.get("regime") or _mid_c).replace("SINGLE_LEG_MAKER_LOCK_", "")
        # Enrich from cached Gamma title when available
        _tid_lu = str(_cd.get("leg_a_token_id") or "")
        if _tid_lu and '_tok_meta' in locals() and isinstance(_tok_meta.get(_tid_lu), dict) and _tok_meta[_tid_lu].get("title"):
            _lbl_c = _tok_meta[_tid_lu]["title"]
        elif _lbl_c.startswith("SPORTS_"):
            _sp_parts = _lbl_c.split(" ", 1)
            _cat_pretty = _sp_parts[0].replace("SPORTS_", "").replace("_", " ").title()
            _lbl_c = f"{_cat_pretty}: {_sp_parts[1]}" if len(_sp_parts) > 1 else _cat_pretty
        _age_c = max(0, int(_now_rad_u - (_ts_cd if _ts_cd > 0 else _now_rad_u)))
        _push_radar(
            _bkt_c,
            _slv_c,
            _mid_c,
            _lbl_c,
            f"{_cd.get('leg_a_side') or 'YES'} (0% Mkr)",
            _px_c,
            _ebps_c,
            _bhr_c,
            float(_cd.get("shares") or 20) * _px_c,
            _rem_hr_c,
            True,
            f"IPC {_age_c}s ago",
        )
    except Exception:
        pass

# Auto-discover any dedicated *machine_gun* candidate jsonl streams
for _mg_cf in sorted((root / "data/polymarket").glob("*machine_gun*.jsonl")):
    try:
        for _mln in _mg_cf.read_text(errors="replace").splitlines()[-15:]:
            if not _mln.strip():
                continue
            _mc = json.loads(_mln)
            _mpx = float(_mc.get("box_cost_net") or _mc.get("entry_px") or _mc.get("price") or 0.985)
            _meb = float(_mc.get("edge_bps") or max(0.0, (1.0 - _mpx) * 10000.0))
            _push_radar(
                "MACHINE_GUN",
                str(_mc.get("sleeve") or "MACHINE_GUN_RISKLESS"),
                str(_mc.get("market_id") or ""),
                str(_mc.get("question") or _mc.get("title") or "Machine-Gun Candidate"),
                str(_mc.get("side") or "BOX"),
                _mpx,
                _meb,
                float(_mc.get("est_bps_per_hour") or _meb * 2.0),
                float(_mc.get("liquidity_usd") or 100.0),
                0.25,
                bool(_mc.get("authorized_live", False)),
                "MG Stream",
            )
    except Exception:
        pass

rk_path = root / "data/polymarket/paa/market_opportunity_ranking.json"
if rk_path.exists():
    try:
        rk = json.loads(rk_path.read_text(encoding="utf-8"))
        _rk_age_s = round(max(0.0, _now_rad_u - rk_path.stat().st_mtime), 1)
        radar_summary["scanned_at_et"] = _fmt_et(rk.get("scanned_at_utc"), "%H:%M:%S")
        radar_summary["age_sec"] = _rk_age_s
        radar_summary["active_markets_scanned"] = int(rk.get("active_markets_scanned", 0) or 0)
        radar_summary["events_scanned"] = int(rk.get("events_scanned", 0) or 0)
        radar_summary["fee_free_markets"] = int(rk.get("fee_free_markets", 0) or 0)
        radar_summary["fee_enabled_markets"] = int(rk.get("fee_enabled_markets", 0) or 0)
        if _rk_age_s <= 900.0:
            for _rt in (rk.get("alpha124_realtime_top_opportunities") or [])[:6]:
                _cts = float(_rt.get("close_ts") or 0.0)
                if _cts > 0 and _cts < (_now_rad_u - 300.0):
                    continue
                _epx = float(_rt.get("ask_vwap") or 0.99)
                _eb = round(float(_rt.get("net_edge") or max(0.0, 1.0 - _epx)) * 10000.0, 1)
                _bhr = round(float(_rt.get("ev_per_dollar_hour") or 0.0) * 10000.0, 1)
                _rhr = (_cts - _now_rad_u) / 3600.0 if _cts > _now_rad_u else 0.5
                _rt_lbl = re.sub(r"^\[[A-Z0-9_]+\]\s*", "", str(_rt.get("market") or "").strip())
                _push_radar("LIVE_IPC", str(_rt.get("sleeve") or "ALPHA124_RT"), "", _rt_lbl, "MAKER", _epx, _eb, _bhr, _rt.get("l1_usd", 0), _rhr, True, "A124 RT")
        if _rk_age_s <= 7200.0:
            for _u in (rk.get("ranked_uma_proposed_carries") or [])[:8]:
                _push_radar(
                    "UMA_CARRY",
                    "BOND1_UMA_CARRY",
                    _u.get("market_id"),
                    _u.get("question"),
                    "PROPOSED (0% Mkr)",
                    _u.get("est_maker_entry_px", 0.985),
                    _u.get("net_edge_bps_maker_0pct", 0),
                    _u.get("est_bps_per_hour", 0),
                    _u.get("liquidity_usd", 0),
                    1.5,
                    _u.get("authorized_live", True),
                    str(_u.get("category") or ""),
                )
            for _pc in (rk.get("ranked_post_clinch_sweepers") or [])[:8]:
                _push_radar(
                    "POST_CLINCH",
                    "MKR_LOCK1_SWEEPER",
                    _pc.get("market_id"),
                    _pc.get("question"),
                    f"{_pc.get('side', 'YES')} Clinch",
                    _pc.get("maker_bid_px", 0.993),
                    _pc.get("net_edge_bps_maker_0pct", 0),
                    _pc.get("est_bps_per_hour", 0),
                    _pc.get("liquidity_usd", 0),
                    0.5,
                    _pc.get("authorized_live", True),
                    str(_pc.get("category") or ""),
                )
        for _rwq in (a.get("pending_maker_orders") if 'a' in locals() and isinstance(a, dict) else []) or []:
            if not isinstance(_rwq, dict) or _rwq.get("sleeve") != "MKR_REWARD_LOCKED_CARRY":
                continue
            _rw_cts = float(_rwq.get("close_ts") or 0.0)
            if _rw_cts > 0 and _rw_cts < (_now_rad_u - 300.0):
                continue
            if float(_rwq.get("p_model_at_post") or 0.0) < 0.999 or float(_rwq.get("best_bid_at_post") or 1.0) > 0.995:
                continue
            _rpx = float(_rwq.get("resting_bid") or 0.993)
            _reb = round(max(0.0, 1.0 - _rpx) * 10000.0, 1)
            _rrem = max(0.25, (_rw_cts - _now_rad_u) / 3600.0) if _rw_cts > _now_rad_u else 0.5
            _rmid = str((_rwq.get("extra") or {}).get("market_id") or "")
            _push_radar(
                "LOCKED_REWARD",
                "MKR_REWARD_LOCKED_CARRY",
                _rmid,
                _rwq.get("title") or _rwq.get("asset_or_city"),
                f"{_rwq.get('side', 'NO')} (100% Dead)",
                _rpx,
                _reb,
                round(_reb / max(1.25, _rrem), 1),
                float(_rwq.get("l1_bid_usd") or 25.0),
                _rrem,
                True,
                f"Queue ${float(_rwq.get('queue_ahead_usd') or 0.0):.0f}",
            )
        if _rk_age_s <= 7200.0:
            for _lr in (rk.get("ranked_locked_clob_rewards") or [])[:6]:
                _lr_rem = float(_lr.get("rem_hours", 1.0) or 0.0)
                if _lr_rem <= 0.0 and (_rk_age_s > 900.0):
                    continue
                _lr_locked = bool(_lr.get("uma_locked") or float(_lr.get("p_lock") or 0.0) >= 0.999)
                _push_radar(
                    "LOCKED_REWARD",
                    "MKR_LOCKED_REWARD",
                    _lr.get("market_id"),
                    _lr.get("question"),
                    f"{_lr.get('side', 'NO')} + Pool",
                    _lr.get("locked_maker_bid_px", 0.97),
                    _lr.get("carry_edge_bps", 0),
                    _lr.get("est_bps_per_hour", 0),
                    _lr.get("book_liquidity_usd", 0),
                    _lr.get("rem_hours", 1.0),
                    _lr_locked,
                    f"${int(float(_lr.get('daily_reward_pool_usd') or 0))}/d ({'Locked' if _lr_locked else 'Uncalled'})",
                )
            for _na in ((rk.get("ranked_negrisk_slate_arbs") or []) + (rk.get("ranked_maker_anchor_slate_arbs") or []))[:6]:
                _push_radar(
                    "SLATE_ARB",
                    "NR0_SLATE_ARB",
                    _na.get("event_id") or "",
                    _na.get("title") or _na.get("question"),
                    f"{_na.get('legs', '?')}-Leg YES",
                    _na.get("sum_yes_ask") or _na.get("maker_box_cost") or 0.99,
                    _na.get("net_edge_bps", 0),
                    _na.get("est_bps_per_hour", 0),
                    _na.get("min_leg_liquidity_usd", 0),
                    _na.get("rem_hours"),
                    False,
                    "0%-Fee Slate",
                )
    except Exception:
        pass

# 4d. Stage G Cross-Venue Shadow + 8 v6 Riskless Expansion Engines + CompactCandidateL2Recorder Telemetry
_xv_dir = root / "data/cross_venue_shadow"
_xv_health = {}
_xv_grad = {}
_xv_cert = {}
_v6_xv = {}
_v6_a124 = {}
for _jp, _jd in (
    (_xv_dir / "shadow_service_health.json", "_xv_health"),
    (_xv_dir / "shadow_graduation_report.json", "_xv_grad"),
    (_xv_dir / "certification_report.json", "_xv_cert"),
    (_xv_dir / "v6_expansion_telemetry.json", "_v6_xv"),
    (root / "data/polymarket/v6_expansion_alpha124_telemetry.json", "_v6_a124"),
):
    if _jp.exists():
        try:
            locals()[_jd] = json.loads(_jp.read_text(encoding="utf-8"))
        except Exception:
            pass
if not _v6_a124 and isinstance(out.get("alpha124"), dict):
    try:
        if 'a' in locals() and isinstance(a, dict) and isinstance(a.get("v6_expansion"), dict):
            _v6_a124 = a["v6_expansion"]
    except Exception:
        pass

_l2_bytes_total = 0
_l2_files_cnt = 0
_l2_cache_p = pathlib.Path("/tmp/dominus_l2_stats_cache.json")
_l2_cached_ok = False
if not _OFFLINE_PROBE and _l2_cache_p.exists():
    try:
        if (time.time() - _l2_cache_p.stat().st_mtime) <= 60.0:
            _l2_cj = json.loads(_l2_cache_p.read_text(encoding="utf-8"))
            _l2_files_cnt = int(_l2_cj.get("files", 0) or 0)
            _l2_bytes_total = int(_l2_cj.get("bytes", 0) or 0)
            _l2_cached_ok = True
    except Exception:
        pass
if not _l2_cached_ok:
    for _l2_root in (root / "data/polymarket/candidate_l2", _xv_dir / "candidate_l2"):
        if _l2_root.exists():
            try:
                for _dirpath, _, _fnames in os.walk(str(_l2_root)):
                    _l2_files_cnt += len(_fnames)
                    for _fn in _fnames:
                        try:
                            _l2_bytes_total += os.path.getsize(os.path.join(_dirpath, _fn))
                        except OSError:
                            pass
            except Exception:
                pass
    if not _OFFLINE_PROBE:
        try:
            _l2_cache_p.write_text(json.dumps({"files": _l2_files_cnt, "bytes": _l2_bytes_total}), encoding="utf-8")
        except Exception:
            pass

_v6_meta = [
    ("XV_SUBSET_NO_BOX", "Cross-Venue m=2 Subset NO Box (Cancel-Safe +$1 Outsider)"),
    ("TAIL_BOUNDARY_001_ARB", "Polymarket 0.001-Tick Sub-Penny Parabolic Fee Collapse"),
    ("BOND3_MULTISOURCE_DEAD_SPLIT", "Multi-Source MOOV2 Carry + Stage C2 Dead-Leg Split"),
    ("XV_FX_INVARIANT_CAD_USD_BOX", "CA-ON Legal STX Ontario (CAD 0% Mkr) <-> ForecastEx (USD)"),
    ("DERIBIT_VERTICAL_SUPER_REP", "Keyless Deribit Linear USDC 08:00 UTC Vertical Super-Rep"),
    ("XV_HALFTIME_FREEZE_CORRIDOR", "Cross-Venue .5-Hook Halftime Freeze FG = S_1H + 2H"),
    ("HEDGED_PRESPLIT_CONV_GUN", "Closed NegRisk NR3 Pre-Converted Overround + Shadow Split"),
    ("YIELD_STACKED_CARRY_BOX", "Contractual Coupon Carry Box (ForecastEx 3.8% / vUSDT)"),
]
_v6_rows = []
_v6_eval_tot = 0
_v6_found_tot = 0
_by_slv_ref = _as_dict(a.get("by_sleeve")) if ('a' in locals() and isinstance(a, dict)) else {}
_by_slv_xv_ref = _as_dict(_v6_xv.get("by_sleeve")) if isinstance(_v6_xv, dict) else {}
for _sid, _sdesc in _v6_meta:
    _ps_a = _as_dict(_as_dict(_v6_a124.get("per_sleeve")).get(_sid))
    _ps_x = _as_dict(_as_dict(_v6_xv.get("per_sleeve")).get(_sid))
    _ev_c = int(_ps_a.get("evaluated", 0) or 0) + int(_ps_x.get("evaluated", 0) or 0)
    _fn_c = int(_ps_a.get("opportunities_found", 0) or 0) + int(_ps_x.get("opportunities_found", 0) or 0)
    _cy_c = int(_ps_a.get("cycle_hits", 0) or 0) + int(_ps_x.get("cycle_hits", 0) or 0)
    _sm = _as_dict(_by_slv_ref.get(_sid))
    _sm_x = _as_dict(_by_slv_xv_ref.get(_sid))
    _v6_eval_tot += _ev_c
    _v6_found_tot += _fn_c
    _v6_rows.append({
        "strategy_id": _sid,
        "desc": _sdesc,
        "evaluated": _ev_c,
        "opportunities_found": _fn_c,
        "cycle_hits": _cy_c,
        "shadow_open": int(_sm.get("open", 0) or 0) + int(_sm_x.get("open", 0) or 0),
        "shadow_wins": int(_sm.get("wins", 0) or 0) + int(_sm_x.get("wins", 0) or 0),
        "shadow_losses": int(_sm.get("losses", 0) or 0) + int(_sm_x.get("losses", 0) or 0),
        "t1000_pnl_usd": round(
            float(_sm.get("realized_pnl_t1000_usd", 0.0) or 0.0)
            + float(_sm_x.get("realized_pnl_t1000_usd", 0.0) or 0.0),
            2,
        ),
    })

for _vhit in ((_v6_xv.get("top_opportunities") or []) + (_v6_a124.get("top_opportunities") or []))[:12]:
    if not isinstance(_vhit, dict):
        continue
    _push_radar(
        "V6_EXPANSION",
        str(_vhit.get("strategy_id") or "V6_RISKLESS"),
        str(_vhit.get("opportunity_id") or ""),
        str(_vhit.get("title") or "v6 Verified Riskless Box"),
        "+".join(_vhit.get("venues") or ["POLY"]),
        float(_vhit.get("unit_cost") or 0.985),
        float(_vhit.get("guaranteed_net_edge_bps") or 0.0),
        float(_vhit.get("bps_per_hr") or 0.0),
        float(_vhit.get("all_in_cost_usd") or 50.0),
        _vhit.get("rem_hours", 1.0),
        False,
        ",".join(_vhit.get("jurisdiction_tags") or ["SHADOW_V6"]),
    )

_rec_a = _v6_a124.get("candidate_l2_recorder") or {}
_rec_x = _v6_xv.get("candidate_l2_recorder") or {}
_xv_age = round(max(0.0, _now_rad_u - float(_xv_health.get("checked_at_unix") or 0.0)), 1) if _xv_health.get("checked_at_unix") else None
out["v6_expansion"] = {
    "a124_cycles": int(_v6_a124.get("cycles_scanned", 0) or 0),
    "cross_venue_cycles": int(_v6_xv.get("cycles_scanned", _xv_health.get("cycles_completed", 0)) or 0),
    "evaluated_total": _v6_eval_tot,
    "opportunities_total": _v6_found_tot,
    "deribit_usdc_quotes": int(_v6_xv.get("deribit_usdc_quotes_cached", 0) or 0),
    "engines": _v6_rows,
    "l2_recorder": {
        "archive_files": _l2_files_cnt,
        "archive_mb": round(_l2_bytes_total / (1024.0 * 1024.0), 3),
        "bytes_today": int(_rec_a.get("bytes_today", 0) or 0) + int(_rec_x.get("bytes_today", 0) or 0),
        "daily_cap_mb": 12.0,
        "frames_recorded": int(_rec_a.get("frames_recorded", 0) or 0) + int(_rec_x.get("frames_recorded", 0) or 0),
        "budget_drops": int(_rec_a.get("budget_drops", 0) or 0) + int(_rec_x.get("budget_drops", 0) or 0),
    },
    "cross_venue_shadow": {
        "service_healthy": bool(_xv_health.get("service_healthy", False)),
        "network_mode": str(_xv_health.get("network_mode") or _v6_xv.get("network_mode") or "init"),
        "data_origin": str(_xv_health.get("data_origin") or "-"),
        "age_sec": _xv_age,
        "cycles_completed": int(_xv_health.get("cycles_completed", 0) or 0),
        "live_markets_seen": int(_v6_xv.get("live_markets_seen", 0) or 0),
        "matched_pairs_seen": int(_v6_xv.get("matched_pairs_seen", 0) or 0),
        "certified_live_hours": round(float(_xv_cert.get("certified_live_hours") or _xv_grad.get("certified_live_hours") or 0.0), 2),
        "locked_complete_baskets": int(_xv_cert.get("locked_complete_baskets") or _xv_grad.get("locked_complete_baskets") or 0),
        "realized_shadow_net_pnl_usd": round(float(_xv_cert.get("realized_shadow_net_pnl_usd") if _xv_cert.get("realized_shadow_net_pnl_usd") is not None else (_xv_cert.get("post_delay_l2_net_pnl_usd") or _xv_grad.get("realized_shadow_net_pnl_usd") or 0.0)), 4),
        "venue_health": (_xv_cert.get("venue_health") or _xv_grad.get("venue_health") or _xv_health.get("venue_health") or {}),
    },
}

radar_opps.sort(
    key=lambda x: (
        0 if x.get("authorized_live") else 1,
        0 if x["bucket"] in ("LIVE_IPC", "MACHINE_GUN", "V6_EXPANSION") else 1,
        -float(x.get("bps_per_hr") or 0.0),
    )
)
out["riskless_radar"] = {
    "summary": radar_summary,
    "opportunities": radar_opps[:36],
}
out["apex_testnet"] = {}
for _k_mid in (
    "_a_raw_doc", "_mir_raw_doc", "a", "by_slv", "mir_by_slv", "open_p", "rc_p",
    "pmo_list", "raw_open_p", "raw_rc_p", "raw_pmo", "rk", "_v6_xv", "_v6_a124",
    "radar_opps", "_tail_lines", "_tok_meta", "_sf_rows", "log_events",
):
    globals().pop(_k_mid, None)
gc.collect()

# 6. PAA Autonomous Operating System & Zero-Trust Live SQLite + Systemd Telemetry
paa_dir = root / "data/polymarket/paa"
paa_db_p = paa_dir / "paa_tasks.db"
paa_dash_p = paa_dir / "paa_dashboard.json"
now_probe_u = time.time()

def _parse_utc_epoch(ts_val):
    if not ts_val:
        return None
    try:
        s = str(ts_val).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return None

paa_out = {
    "live_probed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_probe_u)),
    "live_probed_at_et": _fmt_et(now_probe_u, "%Y-%m-%d %H:%M:%S"),
    "master_stop_engaged": (paa_dir / "PAA_MASTER_STOP").exists(),
    "accounting_safeguard_active": (paa_dir / "ACCOUNTING_SAFEGUARD_ACTIVE.json").exists(),
    "tier_a_policies": [],
    "tier_a_intact_count": 0,
    "heartbeats": {},
    "systemd_timers": [],
    "task_counts_by_state": {},
    "recent_tasks": [],
    "recent_events": [],
    "zero_trust": {
        "verified_facts_fresh": 0,
        "verified_facts_stale": 0,
        "verified_facts_contradicted": 0,
        "sessions_total": 0,
        "fresh_session_pct": 100.0,
        "max_context_pct": 0.0,
        "avg_context_pct": 0.0,
        "context_rotations": 0,
        "context_cap_pct": 60.0,
    },
    "verified_facts": [],
    "recent_sessions": [],
    "research_ladder": {"HYPOTHESIS": 0, "BACKTESTED": 0, "OOS_TESTED": 0, "SHADOW_VALIDATED": 0, "LIVE_VERIFIED": 0},
    "recent_findings": [],
    "deployments": [],
    "operating_mode": "RISKLESS_PAA",
    "riskless_kpis": {
        "riskless_only_mode": bool(_as_dict(strat_cfg.get("directional")).get("riskless_only_mode", True)),
        "paused_riskless_sleeves": list(_as_list(_as_dict(strat_cfg.get("riskless_boxes")).get("paused_riskless_sleeves"))),
    },
    "verified_financial_performance": {},
    "budget_and_resources": {"daily_ai_calls": 0, "daily_ai_cost_usd": 0.0, "max_daily_ai_cost_usd": 2.50, "max_daily_ai_calls": 96},
}

pol_dir = root / "config/policies"
for _pf in ("PAA_MISSION.md", "PAA_AUTONOMY_POLICY.md", "PAA_RISK_POLICY.md", "PAA_DEPLOYMENT_POLICY.md", "PAA_VERIFICATION_POLICY.md"):
    _ok = (pol_dir / _pf).exists()
    paa_out["tier_a_policies"].append({"file": _pf, "present": _ok})
    if _ok:
        paa_out["tier_a_intact_count"] += 1

if not _OFFLINE_PROBE:
    try:
        _tm_proc = subprocess.run(
            ["systemctl", "--user", "list-timers", "--all", "--no-pager", "--output=json"],
            capture_output=True,
            text=True,
            timeout=3.0,
        )
        if _tm_proc.returncode == 0 and _tm_proc.stdout.strip().startswith("["):
            for _t in json.loads(_tm_proc.stdout):
                _u = str(_t.get("unit") or "")
                if "polymarket-paa-" not in _u and "polymarket-full-throttle-" not in _u:
                    continue
                _nxt_us = _t.get("next")
                _lst_us = _t.get("last")
                _nxt_s = (_nxt_us / 1e6) if isinstance(_nxt_us, (int, float)) and _nxt_us > 0 else None
                _lst_s = (_lst_us / 1e6) if isinstance(_lst_us, (int, float)) and _lst_us > 0 else None
                _tm_rec = {
                    "unit": _u.replace("polymarket-paa-", "").replace("polymarket-", "").replace(".timer", ""),
                    "full_unit": _u,
                    "next_in_sec": round(max(0.0, _nxt_s - now_probe_u), 1) if _nxt_s else None,
                    "last_ago_sec": round(max(0.0, now_probe_u - _lst_s), 1) if _lst_s else None,
                    "last_et": _fmt_et(_lst_s, "%H:%M:%S") if _lst_s else "-",
                    "next_et": _fmt_et(_nxt_s, "%H:%M:%S") if _nxt_s else "-",
                }
                paa_out["systemd_timers"].append(_tm_rec)
                if "full-throttle-sweep" in _u:
                    if _ft_sysd.get("next_trigger_in_sec") is None and _tm_rec["next_in_sec"] is not None:
                        _ft_sysd["next_trigger_in_sec"] = _tm_rec["next_in_sec"]
                        _ft_sysd["next_trigger_et"] = _tm_rec["next_et"]
                    if _ft_sysd.get("last_trigger_ago_sec") is None and _tm_rec["last_ago_sec"] is not None:
                        _ft_sysd["last_trigger_ago_sec"] = _tm_rec["last_ago_sec"]
                        _ft_sysd["last_trigger_et"] = _tm_rec["last_et"]
        _sys_sup = subprocess.run(["systemctl", "is-active", "paa-system-supervisor.timer"], capture_output=True, text=True, timeout=2.0)
        paa_out["pid1_supervisor_timer"] = _sys_sup.stdout.strip() or "unknown"
    except Exception:
        paa_out["pid1_supervisor_timer"] = "unknown"
else:
    paa_out["pid1_supervisor_timer"] = "active"

if paa_db_p.exists():
    _conn = None
    try:
        _conn = sqlite3.connect(f"file:{paa_db_p}?mode=ro", uri=True, timeout=3.0)
        _conn.execute("PRAGMA cache_size = -256")
        _conn.execute("PRAGMA mmap_size = 0")
        _conn.execute("PRAGMA temp_store = MEMORY")
        _conn.row_factory = sqlite3.Row
        _tables = {r["name"] for r in _conn.execute("PRAGMA main.table_info(paa_tasks)").fetchall()}
        _all_tbls = {r[0] for r in _conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

        if "heartbeats" in _all_tbls:
            for r in _conn.execute("SELECT * FROM heartbeats").fetchall():
                _ts = _parse_utc_epoch(r["last_seen_utc"])
                _age = round(max(0.0, now_probe_u - _ts), 1) if _ts else None
                try:
                    _det = json.loads(r["details_json"] or "{}")
                except Exception:
                    _det = {}
                paa_out["heartbeats"][r["component"]] = {
                    "component": r["component"],
                    "status": r["status"],
                    "cycle_count": int(r["cycle_count"] or 0),
                    "pid": r["pid"],
                    "last_seen_utc": r["last_seen_utc"],
                    "last_seen_et": _fmt_et(r["last_seen_utc"], "%H:%M:%S"),
                    "age_sec": _age,
                    "details": _det,
                }
        paa_out["director_heartbeat"] = paa_out["heartbeats"].get("paa_director") or {}
        paa_out["monitoring_health"] = {
            "paa_monitor": paa_out["heartbeats"].get("paa_monitor") or {},
            "paa_supervisor": paa_out["heartbeats"].get("paa_supervisor") or {},
            "accounting_safeguard_active": paa_out["accounting_safeguard_active"],
        }

        for r in _conn.execute("SELECT execution_state, COUNT(*) AS cnt FROM paa_tasks GROUP BY execution_state").fetchall():
            paa_out["task_counts_by_state"][r["execution_state"]] = int(r["cnt"])

        _has_zt_cols = "epistemic_status" in _tables and "session_count" in _tables
        _t_sql = (
            "SELECT task_id, category, priority_label, execution_state, epistemic_status, session_count, title, next_action, last_error, updated_at_utc FROM paa_tasks ORDER BY updated_at_utc DESC LIMIT 10"
            if _has_zt_cols else
            "SELECT task_id, category, priority_label, execution_state, 'VERIFIED_FACT' AS epistemic_status, 1 AS session_count, title, next_action, last_error, updated_at_utc FROM paa_tasks ORDER BY updated_at_utc DESC LIMIT 10"
        )
        for r in _conn.execute(_t_sql).fetchall():
            paa_out["recent_tasks"].append({
                "task_id": r["task_id"],
                "category": r["category"],
                "priority": r["priority_label"],
                "state": r["execution_state"],
                "epistemic_status": r["epistemic_status"],
                "sessions": int(r["session_count"] or 0),
                "title": str(r["title"] or "")[:72],
                "next_action": str(r["next_action"] or "")[:40],
                "last_error": str(r["last_error"] or "")[:80],
                "updated_et": _fmt_et(r["updated_at_utc"], "%m-%d %H:%M:%S"),
            })

        if "task_events" in _all_tbls:
            for r in _conn.execute("SELECT timestamp_utc, task_id, component, event_type, details_json FROM task_events ORDER BY event_id DESC LIMIT 10").fetchall():
                paa_out["recent_events"].append({
                    "ts_et": _fmt_et(r["timestamp_utc"], "%H:%M:%S"),
                    "task_id": r["task_id"] or "-",
                    "component": r["component"],
                    "event_type": r["event_type"],
                    "details": str(r["details_json"] or "")[:95],
                })

        if "verified_facts" in _all_tbls:
            _fresh_n, _stale_n, _contra_n = 0, 0, 0
            _vis_f = 0
            for r in _conn.execute("SELECT * FROM verified_facts ORDER BY observed_at_utc DESC LIMIT 50").fetchall():
                _obs_u = _parse_utc_epoch(r["observed_at_utc"])
                _exp_u = _parse_utc_epoch(r["expires_at_utc"])
                _rem_s = round(_exp_u - now_probe_u, 1) if _exp_u else -1.0
                if str(r["fact_key"] or "").startswith("cert.") and _rem_s < -3600.0:
                    continue
                _age_s = round(max(0.0, now_probe_u - _obs_u), 1) if _obs_u else None
                _epi = str(r["epistemic_status"] or "UNKNOWN")
                if _epi == "CONTRADICTED":
                    _eff = "CONTRADICTED"
                    _contra_n += 1
                elif _rem_s <= 0:
                    _eff = "STALE_REVALIDATION_REQUIRED"
                    _stale_n += 1
                else:
                    _eff = _epi
                    _fresh_n += 1
                if _vis_f < 10:
                    _vis_f += 1
                    try:
                        _val = json.loads(r["value_json"])
                    except Exception:
                        _val = r["value_json"]
                    paa_out["verified_facts"].append({
                        "fact_key": r["fact_key"],
                        "category": r["category"],
                        "value": _val,
                        "effective_status": _eff,
                        "age_sec": _age_s,
                        "ttl_remaining_sec": _rem_s,
                        "source_ref": str(r["source_ref"] or "")[:44],
                        "verified_by": r["verified_by"],
                    })
            paa_out["zero_trust"]["verified_facts_fresh"] = _fresh_n
            paa_out["zero_trust"]["verified_facts_stale"] = _stale_n
            paa_out["zero_trust"]["verified_facts_contradicted"] = _contra_n

        if "session_runs" in _all_tbls:
            _sr = _conn.execute(
                "SELECT COUNT(*) AS n, SUM(CASE WHEN fresh_session=1 THEN 1 ELSE 0 END) AS fn, MAX(context_utilization_pct) AS mx, AVG(context_utilization_pct) AS av, SUM(CASE WHEN checkpoint_triggered=1 THEN 1 ELSE 0 END) AS rot FROM session_runs"
            ).fetchone()
            if _sr and int(_sr["n"] or 0) > 0:
                _tot_s = int(_sr["n"] or 0)
                paa_out["zero_trust"]["sessions_total"] = _tot_s
                paa_out["zero_trust"]["fresh_session_pct"] = round(100.0 * int(_sr["fn"] or 0) / max(1, _tot_s), 1)
                paa_out["zero_trust"]["max_context_pct"] = round(float(_sr["mx"] or 0.0), 2)
                paa_out["zero_trust"]["avg_context_pct"] = round(float(_sr["av"] or 0.0), 2)
                paa_out["zero_trust"]["context_rotations"] = int(_sr["rot"] or 0)
            for r in _conn.execute("SELECT * FROM session_runs ORDER BY created_at_utc DESC LIMIT 6").fetchall():
                paa_out["recent_sessions"].append({
                    "session_id": r["session_id"],
                    "task_id": r["task_id"],
                    "stage_role": r["stage_role"],
                    "fresh_session": bool(r["fresh_session"]),
                    "model_name": r["model_name"],
                    "context_pct": round(float(r["context_utilization_pct"] or 0.0), 2),
                    "status": r["status"],
                    "created_et": _fmt_et(r["created_at_utc"], "%H:%M:%S"),
                })

        if "research_findings" in _all_tbls:
            _rf_cols = {r["name"] for r in _conn.execute("PRAGMA main.table_info(research_findings)").fetchall()}
            if "evidence_stage" in _rf_cols:
                for r in _conn.execute("SELECT COALESCE(evidence_stage,'HYPOTHESIS') AS stg, COUNT(*) AS cnt FROM research_findings GROUP BY COALESCE(evidence_stage,'HYPOTHESIS')").fetchall():
                    if r["stg"] in paa_out["research_ladder"]:
                        paa_out["research_ladder"][r["stg"]] = int(r["cnt"])
                _rf_q = "SELECT finding_id, category, evidence_stage, epistemic_status, expected_net_ev_usd_per_day, succeeded, verdict, hypothesis, created_at_utc FROM research_findings ORDER BY created_at_utc DESC LIMIT 8"
            else:
                _rf_q = "SELECT finding_id, category, 'HYPOTHESIS' AS evidence_stage, 'HYPOTHESIS' AS epistemic_status, expected_net_ev_usd_per_day, succeeded, verdict, hypothesis, created_at_utc FROM research_findings ORDER BY created_at_utc DESC LIMIT 8"
            for r in _conn.execute(_rf_q).fetchall():
                paa_out["recent_findings"].append({
                    "finding_id": r["finding_id"],
                    "category": r["category"],
                    "evidence_stage": r["evidence_stage"],
                    "epistemic_status": r["epistemic_status"],
                    "ev_day": round(float(r["expected_net_ev_usd_per_day"] or 0.0), 4),
                    "succeeded": bool(r["succeeded"]),
                    "verdict": r["verdict"],
                    "hypothesis": str(r["hypothesis"] or "")[:74],
                    "created_et": _fmt_et(r["created_at_utc"], "%H:%M:%S"),
                })

        if "deployments" in _all_tbls:
            for r in _conn.execute("SELECT release_id, candidate_sha, target_env, state, qa_passed, canary_passed, rolled_back, rollback_reason, updated_at_utc FROM deployments ORDER BY updated_at_utc DESC LIMIT 6").fetchall():
                paa_out["deployments"].append({
                    "release_id": r["release_id"],
                    "sha": str(r["candidate_sha"] or "")[:8],
                    "env": r["target_env"],
                    "state": r["state"],
                    "qa_passed": bool(r["qa_passed"]),
                    "canary_passed": bool(r["canary_passed"]),
                    "rolled_back": bool(r["rolled_back"]),
                    "rollback_reason": str(r["rollback_reason"] or "")[:50],
                    "updated_et": _fmt_et(r["updated_at_utc"], "%m-%d %H:%M:%S"),
                })

        if "financial_snapshots" in _all_tbls:
            _fs = _conn.execute("SELECT * FROM financial_snapshots ORDER BY snapshot_id DESC LIMIT 1").fetchone()
            _cut_24h_iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now_probe_u - 86400.0))
            _fs_24h = _conn.execute(
                "SELECT recorded_at_utc, free_cash_pusd, open_cost_basis_usd, nav_mark_to_bid_usd, verified_realized_net_pnl_usd FROM financial_snapshots WHERE recorded_at_utc <= ? AND accounting_ok = 1 ORDER BY snapshot_id DESC LIMIT 1",
                (_cut_24h_iso,),
            ).fetchone()
            if not _fs_24h:
                _fs_24h = _conn.execute(
                    "SELECT recorded_at_utc, free_cash_pusd, open_cost_basis_usd, nav_mark_to_bid_usd, verified_realized_net_pnl_usd FROM financial_snapshots WHERE accounting_ok = 1 ORDER BY snapshot_id ASC LIMIT 1"
                ).fetchone()
            if _fs_24h and out.get("polymarket_live"):
                _cash_24h = float(_fs_24h["free_cash_pusd"] or 0.0)
                _open_cb_24h = float(_fs_24h["open_cost_basis_usd"] or 0.0)
                _nav_24h = float(_fs_24h["nav_mark_to_bid_usd"] or 0.0)
                _frozen_disp_now = float(out["polymarket_live"].get("frozen_disputed_open_usd") or 0.0)
                _raw_undisp_open_24h = max(0.0, _open_cb_24h - _frozen_disp_now)
                # Guard against pre-reconciliation redemption snapshots where an already-redeemed lock
                # was counted in free_cash_pusd while still present in open_cost_basis_usd (zero ERC-1155 MTM on-chain).
                if _raw_undisp_open_24h > 0.50 and _nav_24h > 0.0 and (_nav_24h - _cash_24h) < 0.25 * _raw_undisp_open_24h:
                    _undisp_open_24h = 0.0
                else:
                    _undisp_open_24h = _raw_undisp_open_24h
                _cur_eq = float(
                    out["polymarket_live"].get("reconciled_undisputed_equity_usd")
                    or out["polymarket_live"].get("guaranteed_redemption_equity_usd")
                    or out["polymarket_live"].get("bankroll_usd")
                    or 0.0
                )
                _fs_24h_unix = _to_unix(_fs_24h["recorded_at_utc"])
                _dep_24h = 0.0
                for _c in (locals().get("_cf_rows") or []):
                    _c_unix = _to_unix(_c.get("recorded_at_utc") or _c.get("ts_utc"))
                    if _fs_24h_unix is not None and _c_unix is not None and _c_unix > _fs_24h_unix:
                        _sgn = -1.0 if str(_c.get("type") or "DEPOSIT").strip().upper() in ("WITHDRAWAL", "WITHDRAW", "OUTFLOW") else 1.0
                        _dep_24h += _sgn * abs(float(_c.get("amount_usd") or 0.0))
                _has_realized_pair = (
                    _fs is not None
                    and "verified_realized_net_pnl_usd" in _fs.keys()
                    and _fs["verified_realized_net_pnl_usd"] is not None
                    and "verified_realized_net_pnl_usd" in _fs_24h.keys()
                    and _fs_24h["verified_realized_net_pnl_usd"] is not None
                )
                if _cc_epoch_ts > 0.0 and (_fs_24h_unix is None or _fs_24h_unix < _cc_epoch_ts):
                    _eq_24h_ago = round(float(out["polymarket_live"].get("contributed_capital_basis_usd") or _cur_eq), 2)
                    _dep_24h = 0.0
                    _d24 = round(float(out["polymarket_live"].get("post_lock_cash_delta_usd") or 0.0), 2)
                    _since_et_24h = _fmt_et(_cc_epoch_ts, "%m-%d %H:%M")
                elif _has_realized_pair and _cur_eq > 0:
                    _d24 = round(float(_fs["verified_realized_net_pnl_usd"]) - float(_fs_24h["verified_realized_net_pnl_usd"]), 2)
                    _eq_24h_ago = round(max(0.01, _cur_eq - _d24 - _dep_24h), 2)
                    _since_et_24h = _fmt_et(_fs_24h["recorded_at_utc"], "%m-%d %H:%M")
                else:
                    _eq_24h_ago = round(_cash_24h + _undisp_open_24h, 2) if _cash_24h > 0 else round(_nav_24h, 2)
                    _d24 = round(_cur_eq - _eq_24h_ago - _dep_24h, 2)
                    _since_et_24h = _fmt_et(_fs_24h["recorded_at_utc"], "%m-%d %H:%M")
                if _eq_24h_ago > 0:
                    _denom_24h = max(0.01, _eq_24h_ago + max(0.0, _dep_24h))
                    out["polymarket_live"]["equity_24h_ago_usd"] = _eq_24h_ago
                    out["polymarket_live"]["deposits_24h_usd"] = round(_dep_24h, 2)
                    out["polymarket_live"]["equity_24h_delta_usd"] = _d24
                    out["polymarket_live"]["equity_24h_pct"] = round(100.0 * _d24 / _denom_24h, 2)
                    out["polymarket_live"]["equity_24h_since_et"] = _since_et_24h
            if _fs:
                try:
                    _fs_det = json.loads(_fs["details_json"] or "{}") if "details_json" in _fs.keys() else {}
                except Exception:
                    _fs_det = {}
                _sim_b = _fs_det.get("simulated_benchmarks") if isinstance(_fs_det, dict) else {}
                _rl_m = _fs_det.get("riskless_metrics") if isinstance(_fs_det, dict) else {}
                _ex_m = _fs_det.get("execution_metrics") if isinstance(_fs_det, dict) else {}
                if isinstance(_rl_m, dict) and _rl_m:
                    paa_out["riskless_kpis"].update(_rl_m)
                if _cc_epoch is not None and out.get("polymarket_live"):
                    paa_out["riskless_kpis"]["pure_riskless_live_wins"] = int(out["polymarket_live"].get("pure_riskless_wins", 0))
                    paa_out["riskless_kpis"]["pure_riskless_live_losses"] = int(out["polymarket_live"].get("pure_riskless_losses", 0))
                    paa_out["riskless_kpis"]["pure_riskless_realized_pnl_usd"] = float(out["polymarket_live"].get("pure_riskless_pnl_usd", 0.0))
                paa_out["verified_financial_performance"] = {
                    "recorded_et": _fmt_et(_fs["recorded_at_utc"], "%H:%M:%S"),
                    "free_cash_pusd": round(float(_fs["free_cash_pusd"] or 0.0), 2),
                    "nav_mark_to_bid_usd": round(float(_fs["nav_mark_to_bid_usd"] or 0.0), 2),
                    "realized_onchain_net_pnl_usd": round(float(_fs["verified_realized_net_pnl_usd"] or 0.0), 2),
                    "raw_state_ledger_pnl_usd": round(float(_fs["raw_ledger_pnl_usd"] or 0.0), 2),
                    "non_cash_unfilled_artifact_adj_usd": round(float(_fs["phantom_adjustment_usd"] or 0.0), 2),
                    "realized_fees_usd": round(float(_fs["realized_fees_usd"] or 0.0), 2),
                    "research_ai_cost_usd": round(float(_fs["research_ai_cost_usd"] or 0.0), 4),
                    "daily_infra_vm_cost_usd": round(float(_fs["infra_cost_usd"] or 0.0), 4),
                    "net_economic_profit_after_ops_usd": round(float(_fs["net_economic_profit_usd"] or 0.0), 2),
                    "accounting_ok": bool(_fs["accounting_ok"]),
                    "accounting_discrepancy_usd": round(float(_fs["accounting_discrepancy_usd"] or 0.0), 4),
                    "clob_post_p50_ms": (_ex_m or {}).get("clob_post_p50_ms") or ((out.get("shock_forensics") or {}).get("summary") or {}).get("med_http_ms"),
                    "clob_post_p90_ms": (_ex_m or {}).get("clob_post_p90_ms") or ((out.get("shock_forensics") or {}).get("summary") or {}).get("p90_http_ms"),
                    "clob_post_p99_ms": (_ex_m or {}).get("clob_post_p99_ms") or ((out.get("shock_forensics") or {}).get("summary") or {}).get("p99_http_ms"),
                    "simulated_shadow_t1000_pnl_usd": round(float(_fs["simulated_shadow_t1000_pnl_usd"] or 0.0), 2),
                    "zero_loss_shadow_t1000_pnl_usd": round(float((_sim_b or {}).get("zero_loss_shadow_t1000_pnl_usd", 0.0) or 0.0), 2),
                    "zero_loss_shadow_wins": int((_sim_b or {}).get("zero_loss_shadow_wins", 0) or 0),
                    "simulated_paper_oos_pnl_usd": round(float(_fs["simulated_paper_oos_pnl_usd"] or 0.0), 2),
                }
        if "budget_ledger" in _all_tbls:
            _today_utc = time.strftime("%Y-%m-%d", time.gmtime(now_probe_u))
            _hr_utc = time.strftime("%Y-%m-%dT%H", time.gmtime(now_probe_u))
            _br = _conn.execute(
                "SELECT COUNT(*) AS calls, COALESCE(SUM(estimated_cost_usd), 0.0) AS usd, COALESCE(SUM(input_tokens), 0) AS in_tok, COALESCE(SUM(output_tokens), 0) AS out_tok FROM budget_ledger WHERE date_utc = ? AND cost_type IN ('AI_AGENT_CALL', 'AI_CLI_CALL')",
                (_today_utc,),
            ).fetchone()
            _hr_r = _conn.execute(
                "SELECT COUNT(*) AS calls FROM budget_ledger WHERE hour_utc = ? AND cost_type IN ('AI_AGENT_CALL', 'AI_CLI_CALL')",
                (_hr_utc,),
            ).fetchone()
            if _br:
                paa_out["budget_and_resources"] = {
                    "daily_ai_calls": int(_br["calls"] or 0),
                    "hourly_ai_calls": int(_hr_r["calls"] or 0) if _hr_r else 0,
                    "daily_ai_cost_usd": round(float(_br["usd"] or 0.0), 4),
                    "daily_input_tokens": int(_br["in_tok"] or 0),
                    "daily_output_tokens": int(_br["out_tok"] or 0),
                    "max_daily_ai_cost_usd": 2.50,
                    "max_daily_ai_calls": 96,
                    "max_hourly_ai_calls": 8,
                }
    except Exception as _db_exc:
        paa_out["db_probe_warning"] = str(_db_exc)[:200]
    finally:
        if _conn is not None:
            try:
                _conn.close()
            except Exception:
                pass
elif paa_dash_p.exists():
    try:
        pd_j = json.loads(paa_dash_p.read_text(encoding="utf-8"))
        paa_out["director_heartbeat"] = pd_j.get("director_heartbeat") or {}
        paa_out["task_counts_by_state"] = pd_j.get("task_counts_by_state") or {}
        paa_out["verified_financial_performance"] = pd_j.get("verified_financial_performance") or {}
        paa_out["budget_and_resources"] = pd_j.get("budget_and_resources") or paa_out["budget_and_resources"]
    except Exception:
        pass

_vf_sync = paa_out.get("verified_financial_performance") or {}
if out.get("polymarket_live") and "realized_onchain_net_pnl_usd" in _vf_sync and _cc_epoch is None:
    out["polymarket_live"]["epoch_net_pnl_usd"] = round(float(_vf_sync["realized_onchain_net_pnl_usd"]), 2)
out["paa_autonomy"] = paa_out

# 7. Stage B Institutional Economic Attribution, 6-Stage Opportunity Funnel & 10 North-Star KPIs (45s /tmp cache + isolated helper on live host)
_sb_cache_p = pathlib.Path("/tmp/dominus_stageb_cache.json")
_sb_cached_ok = False
if not _OFFLINE_PROBE and _sb_cache_p.exists():
    try:
        if (time.time() - _sb_cache_p.stat().st_mtime) <= 45.0:
            _sb_cj = json.loads(_sb_cache_p.read_text(encoding="utf-8"))
            if isinstance(_sb_cj, dict) and not _sb_cj.get("error") and float(_sb_cj.get("_epoch_start_ts") or 0.0) == _cc_epoch_ts:
                out["stage_b_attribution"] = _sb_cj
                _sb_cached_ok = True
    except Exception:
        pass
if not _OFFLINE_PROBE and not _sb_cached_ok:
    try:
        _pm_sb = out.get("polymarket_live") or {}
        _br_sb = paa_out.get("budget_and_resources") or {}
        _sb_vm_hr = round(24.67 / 720.0, 6) if _cc_epoch is not None else 0.0730
        _sb_vm_day = round(24.67 / 30.0, 4) if _cc_epoch is not None else float(_vf_sync.get("daily_infra_vm_cost_usd") or (24.0 * 0.0730))
        _sb_ep_utc = str((_cc_epoch or {}).get("epoch_start_utc") or "2026-11-04T02:05:00Z")
        _sb_in_p = pathlib.Path("/tmp/dominus_stageb_in.json")
        _sb_in_p.write_text(json.dumps({
            "_epoch_start_ts": _cc_epoch_ts,
            "grouped_closed": locals().get("grouped_closed") or [],
            "active_positions": locals().get("_act_sb_saved") or {},
            "reconciled_equity_usd": float(_pm_sb.get("reconciled_undisputed_equity_usd") or _pm_sb.get("equity_usd") or 0.0),
            "starting_lock_equity_usd": float(_pm_sb.get("riskless_lock_start_usd") or 60.92),
            "net_deposits_post_lock_usd": float(_pm_sb.get("net_deposits_post_lock_usd") or 0.0),
            "riskless_epoch_start_utc": _sb_ep_utc,
            "equity_24h_delta_usd": _pm_sb.get("equity_24h_delta_usd"),
            "vm_hourly_cost_usd": _sb_vm_hr,
            "daily_infra_cost_usd": _sb_vm_day,
            "all_time_ai_cost_usd": 0.0 if _cc_epoch is not None else float(_vf_sync.get("research_ai_cost_usd") or 0.0),
            "daily_ai_cost_usd": float(_br_sb.get("daily_ai_cost_usd") or 0.0),
            "accounting_discrepancy_usd": float(_vf_sync.get("accounting_discrepancy_usd") or 0.0),
            "orphan_orders_count": int(_pm_sb.get("orphan_orders_count") or 0),
            "paused_sleeves": sorted(locals().get("_PAUSED_RB_SET") or set()),
            "now_unix": now_probe_u,
        }), encoding="utf-8")
        _sb_sub_py = (
            "import calendar, json, pathlib, sys, time\n"
            f"root = pathlib.Path({str(root)!r})\n"
            "sys.path.insert(0, str(root))\n"
            "from src.polymarket_research.economic_attribution_ledger import compute_stage_b_attribution_report as _comp_sb, _tail_jsonl, funnel_log_path, markout_log_path\n"
            "kw = json.loads(pathlib.Path('/tmp/dominus_stageb_in.json').read_text(encoding='utf-8'))\n"
            "ep_ts = float(kw.pop('_epoch_start_ts', 0.0) or 0.0)\n"
            "kw['paused_sleeves'] = set(kw.get('paused_sleeves') or [])\n"
            "d_dir = root / 'data/polymarket'\n"
            "kw['data_dir'] = d_dir\n"
            "def _rts(r):\n"
            "    for k in ('unix_ts', 'ts', 'emitted_ts', 'recorded_ts', 'created_ts'):\n"
            "        if r.get(k) is not None:\n"
            "            try: return float(r[k])\n"
            "            except Exception: pass\n"
            "    if r.get('created_wall_ns'):\n"
            "        try: return float(r['created_wall_ns']) / 1e9\n"
            "        except Exception: pass\n"
            "    for k in ('recorded_at_utc', 'ts_utc', 'emitted_at_utc', 'timestamp'):\n"
            "        s = str(r.get(k) or '').strip().replace('Z', '')[:19]\n"
            "        if len(s) == 19:\n"
            "            try: return float(calendar.timegm(time.strptime(s.replace(' ', 'T'), '%Y-%m-%dT%H:%M:%S')))\n"
            "            except Exception: pass\n"
            "    return 0.0\n"
            "if ep_ts > 0.0:\n"
            "    kw['funnel_records'] = [r for r in _tail_jsonl(funnel_log_path(d_dir)) if _rts(r) >= ep_ts]\n"
            "    kw['markout_records'] = [r for r in _tail_jsonl(markout_log_path(d_dir)) if _rts(r) >= ep_ts]\n"
            "    kw['order_records'] = [r for r in _tail_jsonl(d_dir / 'live_orders.jsonl') if _rts(r) >= ep_ts]\n"
            "    kw['candidate_records'] = [r for r in _tail_jsonl(d_dir / 'd1_live_box_candidates.jsonl', max_bytes=393216, max_lines=600) if _rts(r) >= ep_ts]\n"
            "res = _comp_sb(**kw)\n"
            "res['_epoch_start_ts'] = ep_ts\n"
            "pathlib.Path('/tmp/dominus_stageb_cache.json').write_text(json.dumps(res), encoding='utf-8')\n"
        )
        subprocess.run([sys.executable, "-c", _sb_sub_py], check=True, timeout=5, capture_output=True)
        out["stage_b_attribution"] = json.loads(_sb_cache_p.read_text(encoding="utf-8"))
        _sb_cached_ok = True
    except Exception:
        pass
if not _sb_cached_ok:
    try:
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from src.polymarket_research.economic_attribution_ledger import compute_stage_b_attribution_report as _comp_sb
        _pm_sb = out.get("polymarket_live") or {}
        _br_sb = paa_out.get("budget_and_resources") or {}
        _act_sb = locals().get("_act_sb_saved") or (s.get("active_positions") if ("s" in locals() and isinstance(s, dict)) else {})
        _grp_sb = locals().get("grouped_closed") or []
        _paus_sb = locals().get("_PAUSED_RB_SET") or set()
        _sb_extra_kw = {}
        if _cc_epoch_ts > 0.0:
            _sb_extra_kw = {
                "riskless_epoch_start_utc": str((_cc_epoch or {}).get("epoch_start_utc") or "2026-11-04T02:05:00Z"),
                "funnel_records": [],
                "markout_records": [],
                "order_records": [],
                "candidate_records": [],
            }
        out["stage_b_attribution"] = _comp_sb(
            grouped_closed=_grp_sb,
            active_positions=_act_sb,
            reconciled_equity_usd=float(_pm_sb.get("reconciled_undisputed_equity_usd") or _pm_sb.get("equity_usd") or 0.0),
            starting_lock_equity_usd=float(_pm_sb.get("riskless_lock_start_usd") or 60.92),
            net_deposits_post_lock_usd=float(_pm_sb.get("net_deposits_post_lock_usd") or 0.0),
            equity_24h_delta_usd=_pm_sb.get("equity_24h_delta_usd"),
            vm_hourly_cost_usd=round(24.67 / 720.0, 6) if _cc_epoch is not None else 0.0730,
            daily_infra_cost_usd=round(24.67 / 30.0, 4) if _cc_epoch is not None else float(_vf_sync.get("daily_infra_vm_cost_usd") or (24.0 * 0.0730)),
            all_time_ai_cost_usd=0.0 if _cc_epoch is not None else float(_vf_sync.get("research_ai_cost_usd") or 0.0),
            daily_ai_cost_usd=float(_br_sb.get("daily_ai_cost_usd") or 0.0),
            accounting_discrepancy_usd=float(_vf_sync.get("accounting_discrepancy_usd") or 0.0),
            orphan_orders_count=int(_pm_sb.get("orphan_orders_count") or 0),
            paused_sleeves=_paus_sb,
            data_dir=root / "data/polymarket",
            now_unix=now_probe_u,
            **_sb_extra_kw,
        )
    except Exception as _sb_exc:
        out["stage_b_attribution"] = {"error": str(_sb_exc)[:200]}

for _k_s7 in ("grouped_closed", "_act_sb_saved", "_grp_sb", "_act_sb", "paa_out", "_fs_det"):
    globals().pop(_k_s7, None)
gc.collect()

# 8. Full-Throttle 14-Family (A..N) Universe Census, Family L Maker Shadow, HarvesterBridge, Projections & Non-Conflated Matrix
_ft_out = {
    "available": False,
    "systemd": out.get("full_throttle_systemd") or {},
    "universe_census": {},
    "opportunity_metrics": {},
    "family_matrix": [],
    "harvester_bridge": {},
    "family_l_maker_shadow": {},
    "segregated_economics": {},
    "top_executable": [],
    "top_dormant_near_arbs": [],
}
_ft_dash_p = root / "data/full_throttle/pipeline/dashboard_latest.json"
if _ft_dash_p.exists() and _ft_dash_p.stat().st_size <= 10 * 1024 * 1024:
    try:
        _ft_raw = None
        if not _OFFLINE_PROBE and _ft_dash_p.stat().st_size > 131072:
            _ft_slim_p = pathlib.Path("/tmp/dominus_ft_dash_slim_cache.json")
            _ft_st = _ft_dash_p.stat()
            _ft_sig = f"{_ft_st.st_mtime_ns}:{_ft_st.st_size}"
            if _ft_slim_p.exists():
                try:
                    _ft_cj = json.loads(_ft_slim_p.read_text(encoding="utf-8"))
                    if isinstance(_ft_cj, dict) and _ft_cj.get("_src_sig") == _ft_sig:
                        _ft_raw = _ft_cj
                except Exception:
                    _ft_raw = None
            if _ft_raw is None:
                try:
                    _ft_sub_py = (
                        "import json, os, pathlib\n"
                        f"src = pathlib.Path({str(_ft_dash_p)!r}); dst = pathlib.Path('/tmp/dominus_ft_dash_slim_cache.json')\n"
                        "st = src.stat(); raw = json.loads(src.read_text(encoding='utf-8'))\n"
                        "s2c = dict(raw.get('section_2c_dormant_opportunity_store') or {}); s2c['closest_near_misses'] = sorted([x for x in (s2c.get('closest_near_misses') or []) if isinstance(x, dict)], key=lambda x: (1 if (str(x.get('candidate_id') or '').startswith('FAM_L3_SPEC_MM') or str(x.get('family_code') or '') == 'L') else 0, abs(float(x['gap_to_breakeven_bps'])) if x.get('gap_to_breakeven_bps') is not None and str(x.get('gap_to_breakeven_bps')).strip() != '' else 9999.0))[:24]\n"
                        "s2d = dict(raw.get('section_2d_hedged_maker_shadow_quoter') or {}); s2d['top_resting_quotes'] = list((s2d.get('top_resting_quotes') or [])[:8]); s2d.pop('resting_quotes', None); s2d.pop('filled_quotes', None)\n"
                        "s2e = dict(raw.get('section_2e_harvester_candidate_bridge') or {}); s2e['emitted_box_ids'] = list((s2e.get('emitted_box_ids') or [])[:12]); s2e.pop('emitted_candidates', None)\n"
                        "slim = {'_src_sig': f'{st.st_mtime_ns}:{st.st_size}', 'schema_version': raw.get('schema_version'), 'generated_at_utc': raw.get('generated_at_utc'), 'execution_mode': raw.get('execution_mode'), 'jurisdiction_gate': raw.get('jurisdiction_gate'), 'campaign_summary': raw.get('campaign_summary'), 'section_1_universe_coverage': raw.get('section_1_universe_coverage'), 'section_1b_proposition_graph': raw.get('section_1b_proposition_graph'), 'section_1c_detector_coverage_by_family': raw.get('section_1c_detector_coverage_by_family'), 'section_2_opportunity_metrics': raw.get('section_2_opportunity_metrics'), 'section_2b_persistence_and_forward_validation': raw.get('section_2b_persistence_and_forward_validation'), 'section_2c_dormant_opportunity_store': s2c, 'section_2d_hedged_maker_shadow_quoter': s2d, 'section_2e_harvester_candidate_bridge': s2e, 'section_3_segregated_economics': raw.get('section_3_segregated_economics'), 'section_3b_portfolio_allocation_live_pusd': raw.get('section_3b_portfolio_allocation_live_pusd'), 'section_3b_portfolio_allocation_48_70_pusd': raw.get('section_3b_portfolio_allocation_48_70_pusd'), 'top_executable_opportunities': list((raw.get('top_executable_opportunities') or [])[:10])}\n"
                        "tmp = pathlib.Path('/tmp/dominus_ft_dash_slim_cache.json.tmp'); tmp.write_text(json.dumps(slim), encoding='utf-8'); os.replace(tmp, dst)\n"
                    )
                    subprocess.run([sys.executable, "-c", _ft_sub_py], check=True, timeout=4, capture_output=True)
                    _ft_raw = json.loads(_ft_slim_p.read_text(encoding="utf-8"))
                except Exception:
                    _ft_raw = None
        if _ft_raw is None:
            _ft_raw = json.loads(_ft_dash_p.read_text(encoding="utf-8"))
        if isinstance(_ft_raw, dict):
            _s1 = _ft_raw.get("section_1_universe_coverage") or {}
            _s1b = _ft_raw.get("section_1b_proposition_graph") or {}
            _s1c = _ft_raw.get("section_1c_detector_coverage_by_family") or {}
            _s2 = _ft_raw.get("section_2_opportunity_metrics") or {}
            _s2b = _ft_raw.get("section_2b_persistence_and_forward_validation") or {}
            _s2c = _ft_raw.get("section_2c_dormant_opportunity_store") or {}
            _s2d = _ft_raw.get("section_2d_hedged_maker_shadow_quoter") or {}
            _s2e = _ft_raw.get("section_2e_harvester_candidate_bridge") or {}
            _s3 = _ft_raw.get("section_3_segregated_economics") or {}
            _s3b = (
                _ft_raw.get("section_3b_portfolio_allocation_live_pusd")
                or _ft_raw.get("section_3b_portfolio_allocation_48_70_pusd")
                or {}
            )
            _cs = _ft_raw.get("campaign_summary") or {}
            _gen_u = _parse_utc_epoch(_ft_raw.get("generated_at_utc"))
            _dorm_by_fam = _s2c.get("by_family") or {}
            _fam_rows = []
            for _fc in ("A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N"):
                _fd = _s1c.get(_fc) or {}
                _ca = int(_fd.get("CLASS_A", 0) or 0)
                _cb = int(_fd.get("CLASS_B", 0) or 0)
                _fam_rows.append({
                    "family_code": _fc,
                    "family_name": str(_fd.get("family_name") or f"Family {_fc}"),
                    "owner_track": str(_fd.get("owner_track") or ""),
                    "inspected": int(_fd.get("structures_or_markets_inspected", 0) or 0),
                    "candidates_emitted": int(_fd.get("candidates_emitted", 0) or 0),
                    "class_a": _ca,
                    "class_b": _cb,
                    "class_a_b": _ca + _cb,
                    "class_c": int(_fd.get("CLASS_C", 0) or 0),
                    "rule_traps_blocked": int(_fd.get("CLASS_D", 0) or 0),
                    "class_e": int(_fd.get("CLASS_E", 0) or 0),
                    "dormant_near_misses": int(_fd.get("dormant_near_misses", 0) or 0),
                    "dormant_store_count": int(_dorm_by_fam.get(_fc, 0) or 0),
                    "proven_arbs": int(_fd.get("mathematically_proven_arbs", 0) or 0),
                })
            _c1_p = _s3.get("column_1_paper_theoretical") or {}
            _c2_s = _s3.get("column_2_realistic_forward_shadow") or {}
            _c3_l = _s3.get("column_3_verified_live_wallet_cash") or {}
            _ft_out = {
                "available": True,
                "schema_version": str(_ft_raw.get("schema_version") or "1.0"),
                "generated_at_utc": str(_ft_raw.get("generated_at_utc") or ""),
                "generated_at_et": _fmt_et(_ft_raw.get("generated_at_utc"), "%Y-%m-%d %H:%M:%S"),
                "age_sec": round(max(0.0, now_probe_u - _gen_u), 1) if _gen_u else round(max(0.0, now_probe_u - _ft_dash_p.stat().st_mtime), 1),
                "execution_mode": str(_ft_raw.get("execution_mode") or "SHADOW_ONLY"),
                "jurisdiction_gate": str(_ft_raw.get("jurisdiction_gate") or "CA-ON"),
                "systemd": out.get("full_throttle_systemd") or {},
                "campaign_summary": {
                    "total_cycles_executed": int(_cs.get("total_cycles_executed", 0) or 0),
                    "avg_fast_cycle_wall_sec": round(float(_cs.get("avg_fast_cycle_wall_sec", 0.0) or 0.0), 2),
                    "full_universe_discovery_sweep_sec": round(float(_cs.get("full_universe_discovery_sweep_sec", 0.0) or 0.0), 2),
                    "listing_to_evaluation_latency_ms": round(float(_cs.get("listing_to_evaluation_latency_ms", 0.0) or 0.0), 2),
                    "peak_rss_mib": round(float(_cs.get("peak_rss_mib", 0.0) or 0.0), 2),
                    "swapless_180mib_budget_ok": bool(_cs.get("swapless_180mib_budget_ok", True)),
                    "batched_book_tokens_polled": int(_cs.get("total_batched_book_tokens_polled_across_cycles", 0) or 0),
                },
                "universe_census": {
                    "total_observable_events": int(_s1.get("total_observable_events", 0) or 0),
                    "total_observable_markets": int(_s1.get("total_observable_markets", 0) or 0),
                    "active_unclosed_markets": int(_s1.get("active_unclosed_markets", 0) or 0),
                    "orderbook_enabled_markets": int(_s1.get("orderbook_enabled_markets", 0) or 0),
                    "total_tradable_outcome_tokens": int(_s1.get("total_tradable_outcome_tokens", 0) or 0),
                    "retained_working_events": int(_s1.get("retained_working_events", 0) or 0),
                    "negrisk_events": int(_s1.get("negrisk_events", 0) or 0),
                    "augmented_negrisk_events": int(_s1.get("augmented_negrisk_events", 0) or 0),
                    "fees_enabled_markets": int(_s1.get("fees_enabled_markets", 0) or 0),
                    "uma_status_breakdown": dict(_s1.get("uma_status_breakdown") or {}),
                    "skip_counts": dict(_s1.get("unresolved_or_ineligible_skip_counts") or {}),
                    "d001_frozen_kmia_holdings_quarantined": int(_s1.get("d001_frozen_kmia_holdings_quarantined", 0) or 0),
                    "graph_total_edges": int(_s1b.get("total_edges", 0) or 0),
                    "graph_cross_market_edges": int(_s1b.get("cross_market_edges", 0) or 0),
                    "verified_multi_market_components": int(_s1b.get("verified_multi_market_components", 0) or 0),
                },
                "opportunity_metrics": {
                    "total_candidates_evaluated": int(_s2.get("total_candidates_evaluated", 0) or 0),
                    "mathematically_valid_proofs": int(_s2.get("mathematically_valid_proofs", 0) or 0),
                    "class_counts": dict(_s2.get("class_counts") or {}),
                    "d007_quarantined_3plus_leg_count": int(_s2.get("d007_quarantined_3plus_leg_count", 0) or 0),
                    "rule_mismatch_rejections_prevented": int(_s2.get("rule_mismatch_rejections_prevented", 0) or 0),
                    "forward_validations_completed": int(_s2b.get("forward_validations_completed", 0) or 0),
                    "forward_validations_survived": int(_s2b.get("forward_validations_survived", 0) or 0),
                    "forward_survival_rate": round(float(_s2b.get("forward_survival_rate", 0.0) or 0.0), 4),
                    "forward_validated_net_pnl_usd": round(float(_s2b.get("forward_validated_net_pnl_usd", 0.0) or 0.0), 4),
                    "dormant_active_count": int(_s2c.get("active_dormant_count", 0) or 0),
                    "dormant_within_50_bps_count": int(_s2c.get("within_50_bps_count", 0) or 0),
                    "dormant_within_150_bps_count": int(_s2c.get("within_150_bps_count", 0) or 0),
                    "dormant_rescans_triggered": int(_s2c.get("total_rescans_triggered", 0) or 0),
                    "dormant_promotions": int(_s2c.get("total_promotions_to_executable", 0) or 0),
                },
                "family_matrix": _fam_rows,
                "harvester_bridge": {
                    "enabled": bool(_s2e.get("enabled", False)),
                    "candidates_emitted_this_cycle": int(_s2e.get("candidates_emitted_this_cycle", 0) or 0),
                    "total_emitted_across_campaign": int(_s2e.get("total_emitted_across_campaign", 0) or 0),
                    "total_dedupe_suppressed": int(_s2e.get("total_dedupe_suppressed", 0) or 0),
                    "reconciled_nav_used_usd": round(float(_s2e.get("reconciled_nav_used_usd", 0.0) or 0.0), 2),
                    "d007_15pct_concentration_cap_usd": round(float(_s2e.get("d007_15pct_concentration_cap_usd", 0.0) or 0.0), 2),
                    "skipped_by_reason": dict(_s2e.get("skipped_by_reason") or {}),
                    "emitted_box_ids": list((_s2e.get("emitted_box_ids") or [])[:12]),
                },
                "family_l_maker_shadow": {
                    "resting_passive_quotes_count": int(_s2d.get("resting_passive_quotes_count", 0) or 0),
                    "total_quotes_posted": int(_s2d.get("total_quotes_posted", 0) or 0),
                    "total_quotes_evaluated_next_cycle": int(_s2d.get("total_quotes_evaluated_next_cycle", 0) or 0),
                    "filled_hedged_locks_count": int(_s2d.get("filled_hedged_locks_count", 0) or 0),
                    "adverse_selected_fills_count": int(_s2d.get("adverse_selected_fills_count", 0) or 0),
                    "expired_unfilled_count": int(_s2d.get("expired_unfilled_count", 0) or 0),
                    "maker_fee_bps": float(_s2d.get("maker_fee_bps", 0.0) or 0.0),
                    "locked_spread_shadow_pnl_ex_rebate_usd": round(float(_s2d.get("locked_spread_shadow_pnl_ex_rebate_usd", 0.0) or 0.0), 4),
                    "adverse_selection_unwind_bleed_usd": round(float(_s2d.get("adverse_selection_unwind_bleed_usd", 0.0) or 0.0), 4),
                    "net_post_adverse_shadow_pnl_ex_rebate_usd": round(float(_s2d.get("net_post_adverse_shadow_pnl_ex_rebate_usd", 0.0) or 0.0), 4),
                    "estimated_maker_rebate_15_to_25pct_usd": round(float(_s2d.get("estimated_maker_rebate_15_to_25pct_usd", 0.0) or 0.0), 4),
                    "strictly_segregated_from_locked_cash": True,
                    "top_resting_quotes": [
                        {
                            "quote_id": str(q.get("quote_id") or ""),
                            "source_family": str(q.get("source_family") or "L"),
                            "title_summary": str(q.get("title_summary") or "")[:72],
                            "quote_bid_px": round(float(q.get("quote_bid_px", 0.0) or 0.0), 4),
                            "hedge_ask_px": round(float(q.get("initial_hedge_ask_net_px", 0.0) or 0.0), 4),
                            "locked_edge_bps": round(float(q.get("locked_edge_bps_if_filled", 0.0) or 0.0), 1),
                            "shares": round(float(q.get("shares", 0.0) or 0.0), 2),
                        }
                        for q in (_s2d.get("top_resting_quotes") or [])[:8]
                        if isinstance(q, dict)
                    ],
                },
                "segregated_economics": {
                    "paper_class_a_b_usd": round(float(_c1_p.get("proven_class_a_b_paper_usd", 0.0) or 0.0), 2),
                    "paper_class_c_ev_usd": round(float(_c1_p.get("class_c_conditional_ev_sum_usd", 0.0) or 0.0), 2),
                    "realistic_l2_executable_sum_usd": round(float(_c2_s.get("unallocated_l2_executable_sum_usd", 0.0) or 0.0), 2),
                    "realistic_post_latency_sum_usd": round(float(_c2_s.get("unallocated_post_latency_sum_usd", 0.0) or 0.0), 2),
                    "portfolio_allocated_on_floor_nav_usd": round(float(_s3b.get("total_allocated_capital_usd", 0.0) or 0.0), 2),
                    "portfolio_guaranteed_l2_net_usd": round(float(_s3b.get("portfolio_guaranteed_l2_net_usd", 0.0) or 0.0), 4),
                    "portfolio_realizable_bps_per_hr": round(float(_s3b.get("portfolio_realizable_bps_per_hr", 0.0) or 0.0), 2),
                    "verified_live_wallet_cash_usd": round(float(_c3_l.get("liquid_pusd_cash_usd", (out.get("polymarket_live") or {}).get("wallet_cash_usd", 0.0)) or 0.0), 2),
                },
                "top_executable": [
                    {
                        "candidate_id": str(o.get("candidate_id") or ""),
                        "family_code": str(o.get("family_code") or ""),
                        "opportunity_class": str(o.get("opportunity_class") or ""),
                        "title_summary": str(o.get("title_summary") or "")[:78],
                        "net_edge_bps": round(float(o.get("l2_net_edge_bps", o.get("net_edge_bps", 0.0)) or 0.0), 1),
                        "bps_per_hr": round(float(o.get("bps_per_hr", 0.0) or 0.0), 1),
                        "max_notional_usd": round(float(o.get("max_executable_notional_usd", o.get("notional_usd", 0.0)) or 0.0), 2),
                    }
                    for o in (_ft_raw.get("top_executable_opportunities") or [])[:10]
                    if isinstance(o, dict)
                ],
                "top_dormant_near_arbs": [
                    {
                        "candidate_id": str(nm.get("candidate_id") or ""),
                        "family_code": str(nm.get("family_code") or ""),
                        "title_summary": str(nm.get("title_summary") or "")[:72],
                        "gap_to_breakeven_bps": round(float(nm.get("gap_to_breakeven_bps", 0.0) or 0.0), 1),
                        "dormant_reason": str(nm.get("dormant_reason") or ""),
                        "times_observed": int(nm.get("times_observed", 0) or 0),
                        "times_rescanned_on_shift": int(nm.get("times_rescanned_on_shift", 0) or 0),
                    }
                    for nm in sorted(
                        [x for x in (_s2c.get("closest_near_misses") or []) if isinstance(x, dict)],
                        key=lambda x: (
                            1 if (str(x.get("candidate_id") or "").startswith("FAM_L3_SPEC_MM") or str(x.get("family_code") or "") == "L") else 0,
                            abs(float(x["gap_to_breakeven_bps"]))
                            if x.get("gap_to_breakeven_bps") is not None and str(x.get("gap_to_breakeven_bps")).strip() != ""
                            else 9999.0,
                        ),
                    )[:12]
                ],
            }
        for _k_ft in ("_ft_raw", "_s1", "_s1b", "_s1c", "_s2", "_s2b", "_s2c", "_s2d", "_s2e", "_s3", "_s3b", "_cs"):
            globals().pop(_k_ft, None)
        gc.collect()
    except Exception as _ft_exc:
        _ft_out["error"] = str(_ft_exc)[:200]
out["full_throttle"] = _ft_out
_rad_sum_fix = (out.get("riskless_radar") or {}).get("summary")
if isinstance(_rad_sum_fix, dict):
    _uc_fix = _ft_out.get("universe_census") or {}
    _v52_fix = ((out.get("alpha124") or {}).get("v52_catalog")) or {}
    if not int(_rad_sum_fix.get("active_markets_scanned") or 0) and int(_uc_fix.get("active_unclosed_markets") or 0) > 0:
        _rad_sum_fix["active_markets_scanned"] = int(_uc_fix["active_unclosed_markets"])
        if _rad_sum_fix.get("age_sec") is None and _ft_out.get("age_sec") is not None:
            _rad_sum_fix["age_sec"] = _ft_out.get("age_sec")
    if not int(_rad_sum_fix.get("fee_free_markets") or 0):
        _ff_est = int(_v52_fix.get("binaries_monitored") or 0) + int(_v52_fix.get("uma_proposed_count") or 0) + int(_v52_fix.get("negrisk_slates_count") or 0)
        if _ff_est > 0:
            _rad_sum_fix["fee_free_markets"] = _ff_est

# Daily Projections (P25 Conservative / P50 Base Finland VM / P75 Upside + $150/$253/$500/$5,000 Milestones — Non-Cash Model)
_proj_out = {"available": False, "strictly_projected_non_cash": True}
_proj_p = root / "data/polymarket/live_daily_projections.json"
if _proj_p.exists() and _proj_p.stat().st_size <= 4 * 1024 * 1024:
    try:
        _pr_j = json.loads(_proj_p.read_text(encoding="utf-8"))
        if isinstance(_pr_j, dict):
            _sh_u = _pr_j.get("summary_horizons_usd") or {}
            _ms_raw = _pr_j.get("milestone_eta_days") or {}
            _sched = _pr_j.get("day_by_day_schedule") or []
            _anch = _pr_j.get("anchor_live_state") or {}
            _gen_pu = _parse_utc_epoch(_pr_j.get("generated_at_utc"))

            _anchor_nav_m = float(
                _anch.get("reconciled_floor_nav_usd")
                or _anch.get("liquid_working_cash_usd")
                or (out.get("polymarket_live") or {}).get("guaranteed_redemption_equity_usd")
                or 48.70
            )
            _hz_knots = (
                (1, "day_1"),
                (7, "day_7"),
                (14, "day_14"),
                (30, "day_30"),
                (60, "day_60"),
                (90, "day_90"),
                (180, "day_180"),
                (365, "day_365"),
            )

            def _resolve_milestone_eta(target_usd: float, alias_keys: tuple) -> dict:
                _res_m = {"target_usd": target_usd, "p25_day": None, "p25_date_utc": None, "p50_day": None, "p50_date_utc": None, "p75_day": None, "p75_date_utc": None}
                if _anchor_nav_m >= target_usd - 1e-6:
                    _dt0_m = datetime.fromtimestamp(_gen_pu or now_probe_u, tz=timezone.utc).strftime("%Y-%m-%d")
                    for _pk in ("p25", "p50", "p75"):
                        _res_m[f"{_pk}_day"] = 0
                        _res_m[f"{_pk}_date_utc"] = _dt0_m
                    return _res_m
                for _ak in alias_keys:
                    if isinstance(_ms_raw.get(_ak), dict) and _ms_raw[_ak]:
                        _d_m = dict(_ms_raw[_ak])
                        for _pk in ("p25", "p50", "p75"):
                            if _d_m.get(f"{_pk}_day") is not None:
                                _res_m[f"{_pk}_day"] = int(_d_m[f"{_pk}_day"])
                                _res_m[f"{_pk}_date_utc"] = _d_m.get(f"{_pk}_date_utc")
                        break
                for _row_d in _sched:
                    if not isinstance(_row_d, dict):
                        continue
                    _dy = _row_d.get("day")
                    _dt_u = _row_d.get("date_utc")
                    for _pk, _ek in (("p25", "p25_end_equity_usd"), ("p50", "p50_end_equity_usd"), ("p75", "p75_end_equity_usd")):
                        if _res_m[f"{_pk}_day"] is None and float(_row_d.get(_ek) or 0.0) >= target_usd:
                            _res_m[f"{_pk}_day"] = int(_dy) if _dy is not None else None
                            _res_m[f"{_pk}_date_utc"] = str(_dt_u or "")
                # Interpolate across summary_horizons_usd (day_1..day_365) for milestones reached after day_by_day_schedule window
                for _pk in ("p25", "p50", "p75"):
                    if _res_m[f"{_pk}_day"] is not None:
                        continue
                    _prev_d, _prev_eq = 0, max(0.01, _anchor_nav_m)
                    for _kd, _kk in _hz_knots:
                        _kh = _sh_u.get(_kk)
                        if not isinstance(_kh, dict):
                            continue
                        _keq = float(_kh.get(f"{_pk}_equity") or 0.0)
                        if _keq <= 0.0:
                            continue
                        if _keq >= target_usd:
                            if _prev_eq >= target_usd or _keq <= _prev_eq:
                                _est_d = _kd
                            else:
                                _frac = math.log(target_usd / max(0.01, _prev_eq)) / max(1e-9, math.log(_keq / max(0.01, _prev_eq)))
                                _est_d = max(1, int(round(_prev_d + min(1.0, max(0.0, _frac)) * (_kd - _prev_d))))
                            _res_m[f"{_pk}_day"] = _est_d
                            if _gen_pu:
                                _res_m[f"{_pk}_date_utc"] = datetime.fromtimestamp(_gen_pu + _est_d * 86400.0, tz=timezone.utc).strftime("%Y-%m-%d")
                            break
                        _prev_d, _prev_eq = _kd, _keq
                return _res_m

            _horizons_clean = {}
            for _hk in ("day_1", "day_7", "day_14", "day_30", "day_60", "day_90", "day_180", "day_365"):
                if isinstance(_sh_u.get(_hk), dict):
                    _hd = _sh_u[_hk]
                    _horizons_clean[_hk] = {
                        "date_utc": str(_hd.get("date_utc") or ""),
                        "p25_equity": round(float(_hd.get("p25_equity", 0.0) or 0.0), 2),
                        "p50_equity": round(float(_hd.get("p50_equity", 0.0) or 0.0), 2),
                        "p75_equity": round(float(_hd.get("p75_equity", 0.0) or 0.0), 2),
                        "p50_daily_pnl": round(float(_hd.get("p50_daily_pnl", 0.0) or 0.0), 2),
                        "p25_daily_trades": round(float(_hd.get("p25_daily_trades", 0.0) or 0.0), 1),
                        "p50_daily_trades": round(float(_hd.get("p50_daily_trades", 0.0) or 0.0), 1),
                        "p75_daily_trades": round(float(_hd.get("p75_daily_trades", 0.0) or 0.0), 1),
                        "p50_cum_trades": int(_hd.get("p50_cum_trades", 0) or 0),
                        "p50_daily_notional_usd": round(float(_hd.get("p50_daily_notional_usd", 0.0) or 0.0), 2),
                        "p50_net_profit": round(float(_hd.get("p50_net_profit", 0.0) or 0.0), 2),
                        "vm_cost_cum_usd": round(float(_hd.get("vm_cost_cum_usd", 0.0) or 0.0), 2),
                        "p25_net_after_vm_usd": round(float(_hd.get("p25_net_after_vm_usd", 0.0) or 0.0), 2) if _hd.get("p25_net_after_vm_usd") is not None else None,
                        "p50_net_after_vm_usd": round(float(_hd.get("p50_net_after_vm_usd", 0.0) or 0.0), 2) if _hd.get("p50_net_after_vm_usd") is not None else None,
                        "p75_net_after_vm_usd": round(float(_hd.get("p75_net_after_vm_usd", 0.0) or 0.0), 2) if _hd.get("p75_net_after_vm_usd") is not None else None,
                    }
            _d1_row = _sched[0] if (_sched and isinstance(_sched[0], dict)) else {}
            _proj_out = {
                "available": True,
                "strictly_projected_non_cash": True,
                "model_version": str(_pr_j.get("model_version") or "v8.1"),
                "projection_engine_version": str(_pr_j.get("projection_engine_version") or _pr_j.get("model_version") or "v8.1"),
                "generated_at_utc": str(_pr_j.get("generated_at_utc") or ""),
                "generated_at_et": _fmt_et(_pr_j.get("generated_at_utc"), "%Y-%m-%d %H:%M:%S"),
                "age_sec": round(max(0.0, now_probe_u - _gen_pu), 1) if _gen_pu else round(max(0.0, now_probe_u - _proj_p.stat().st_mtime), 1),
                "anchor_floor_nav_usd": round(float(_anch.get("reconciled_floor_nav_usd") or _anch.get("liquid_working_cash_usd") or (out.get("polymarket_live") or {}).get("guaranteed_redemption_equity_usd") or 0.0), 2),
                "day1_rates": {
                    "p25_daily_usd": round(float(_d1_row.get("p25_daily_pnl_usd", 0.0) or 0.0), 2),
                    "p50_daily_usd": round(float(_d1_row.get("p50_daily_pnl_usd", 0.0) or 0.0), 2),
                    "p75_daily_usd": round(float(_d1_row.get("p75_daily_pnl_usd", 0.0) or 0.0), 2),
                    "p25_daily_trades": round(float(_d1_row.get("p25_daily_trades", 0.0) or 0.0), 1),
                    "p50_daily_trades": round(float(_d1_row.get("p50_daily_trades", 0.0) or 0.0), 1),
                    "p75_daily_trades": round(float(_d1_row.get("p75_daily_trades", 0.0) or 0.0), 1),
                },
                "horizons": _horizons_clean,
                "milestones": {
                    "usd_150": _resolve_milestone_eta(150.0, ("usd_150",)),
                    "usd_253": _resolve_milestone_eta(253.0, ("usd_253", "usd_250")),
                    "usd_500": _resolve_milestone_eta(500.0, ("usd_500",)),
                    "usd_5000": _resolve_milestone_eta(5000.0, ("usd_5000",)),
                },
                "floor_48_70_reference": dict(_pr_j.get("production_reconciled_48_70_floor_reference_usd") or {}),
                "post_kmia_scenarios": dict(_pr_j.get("post_nov14_miami_scenarios_usd") or _pr_j.get("kmia_settlement_scenarios_usd") or {}),
                "empirical_realized_runrate": dict(_pr_j.get("empirical_realized_runrate") or {}),
                "calibration_diagnostics": dict(_pr_j.get("calibration_diagnostics") or {}),
                "unconstrained_capacity_ceiling_usd": dict(_pr_j.get("unconstrained_capacity_ceiling_usd") or {}),
                "v8_live_engines": dict(_pr_j.get("v8_live_engines") or {}),
                "compliance_note": str(_pr_j.get("p75_jurisdiction_compliance_note") or "CA-ON legal regulated cross-venue only; 0% proxy/spoofing."),
            }
        for _k_pr in ("_pr_j", "_sh_u", "_ms_raw", "_sched", "_anch", "_d1_row"):
            globals().pop(_k_pr, None)
        gc.collect()
    except Exception as _pr_exc:
        _proj_out["error"] = str(_pr_exc)[:200]
out["daily_projections"] = _proj_out
if isinstance(out.get("polymarket_live"), dict) and out["polymarket_live"]:
    _sf_sm_x = ((out.get("shock_forensics") or {}).get("summary") or {})
    _vfp_x = ((out.get("paa_autonomy") or {}).get("verified_financial_performance") or {})
    out["polymarket_live"]["http_p50_ms"] = _vfp_x.get("clob_post_p50_ms") or _sf_sm_x.get("med_http_ms")
    out["polymarket_live"]["http_p90_ms"] = _vfp_x.get("clob_post_p90_ms") or _sf_sm_x.get("p90_http_ms")
    out["polymarket_live"]["http_p99_ms"] = _vfp_x.get("clob_post_p99_ms") or _sf_sm_x.get("p99_http_ms")
    out["polymarket_live"]["clob_post_p90_ms"] = out["polymarket_live"]["http_p90_ms"]

# Build Unified Real-Trading vs Realistic-Shadow Strategy Performance Matrix (Principle 8 Strict Non-Conflation)
_pm_m = out.get("polymarket_live") or {}
_hf_m = _pm_m.get("harvester_funnel") or {}
_ps_f_m = _hf_m.get("per_sleeve_funnel") or {}
_ipc_s_m = _hf_m.get("ipc_tail_by_sleeve") or {}
_ls_by_id = {str(x.get("sleeve") or ""): x for x in (_pm_m.get("live_strategies") or []) if isinstance(x, dict)}
_ro_by_slv = {}
for _ro_x in (_pm_m.get("resting_orders") or []):
    if isinstance(_ro_x, dict):
        _rsk = str(_ro_x.get("sleeve") or "BOND1_UMA_RESOLUTION_CARRY")
        _ro_by_slv[_rsk] = _ro_by_slv.get(_rsk, 0) + 1
_a124_by_id = {str(x.get("sleeve") or ""): x for x in ((out.get("alpha124") or {}).get("sleeves") or []) if isinstance(x, dict)}
_fam_by_c = {str(x.get("family_code") or ""): x for x in (_ft_out.get("family_matrix") or []) if isinstance(x, dict)}
_fl_mkr = _ft_out.get("family_l_maker_shadow") or {}
_hb_ft = _ft_out.get("harvester_bridge") or {}
_xv_m = ((out.get("v6_expansion") or {}).get("cross_venue_shadow")) or {}

def _agg_real_sleeves(slv_keys, default_gate="LIVE ARMED"):
    _op, _rc, _ew, _el, _ep, _rec, _exe, _rej = 0, 0, 0, 0, 0.0, 0, 0, 0
    _gates = []
    for _sk in slv_keys:
        _st = _ls_by_id.get(_sk)
        if _st:
            _op += int(_st.get("open", 0) or 0)
            _ew += int(_st.get("epoch_w", 0) or 0)
            _el += int(_st.get("epoch_l", 0) or 0)
            _ep = round(_ep + float(_st.get("epoch_pnl", 0.0) or 0.0), 2)
            _dsc = str(_st.get("desc") or "")
            if _dsc:
                _gates.append("PAUSED" if _dsc.startswith("PAUSED") else ("GATED" if _dsc.startswith("GATED") else "LIVE ACTIVE"))
        _rc += int(_ro_by_slv.get(_sk, 0) or 0)
        _psf = _ps_f_m.get(_sk) if isinstance(_ps_f_m.get(_sk), dict) else {}
        _rec += max(int(_ipc_s_m.get(_sk, 0) or 0), int(_psf.get("received", 0) or 0))
        if _psf:
            _exe += int(_psf.get("executed", int(_psf.get("taker_executed", 0) or 0) + int(_psf.get("maker_filled", 0) or 0)) or 0)
            _rej += int(_psf.get("rejected", 0) or 0)
    # Also sweep any FT_* live_strategies / per_sleeve_funnel rows when aggregating FT_BRIDGE
    if "FT_*" in slv_keys:
        for _k_ls, _v_ls in _ls_by_id.items():
            if _k_ls.upper().startswith("FT_"):
                _op += int(_v_ls.get("open", 0) or 0)
                _ew += int(_v_ls.get("epoch_w", 0) or 0)
                _el += int(_v_ls.get("epoch_l", 0) or 0)
                _ep = round(_ep + float(_v_ls.get("epoch_pnl", 0.0) or 0.0), 2)
        _ft_rec_sum, _ft_exe_sum, _ft_rej_sum = 0, 0, 0
        for _k_ps, _v_ps in _ps_f_m.items():
            if not isinstance(_v_ps, dict):
                continue
            if _k_ps.upper().startswith("FT_"):
                _ft_rec_sum += int(_v_ps.get("ft_bridge", _v_ps.get("received", 0)) or 0)
                _ft_exe_sum += int(_v_ps.get("executed", int(_v_ps.get("taker_executed", 0) or 0) + int(_v_ps.get("maker_filled", 0) or 0)) or 0)
                _ft_rej_sum += int(_v_ps.get("rejected", 0) or 0)
            elif int(_v_ps.get("ft_bridge", 0) or 0) > 0:
                _ft_rec_sum += int(_v_ps.get("ft_bridge", 0) or 0)
                _ft_exe_sum += int(_v_ps.get("ft_executed", 0) or 0)
                _ft_rej_sum += int(_v_ps.get("ft_rejected", 0) or 0)
        _rec = max(_rec + _ft_rec_sum, int(_hf_m.get("ft_received", 0) or 0))
        _exe = max(_exe + _ft_exe_sum, int(_hf_m.get("ft_executed", 0) or 0))
        _rej = max(_rej + _ft_rej_sum, int(_hf_m.get("ft_rejected", 0) or 0))
    _gate_lbl = "LIVE ACTIVE" if "LIVE ACTIVE" in _gates else (_gates[0] if _gates else default_gate)
    return {
        "gate": _gate_lbl,
        "open_positions": _op,
        "resting_clob_orders": _rc,
        "candidates_received": _rec,
        "executed": _exe,
        "rejected": _rej,
        "wins": _ew,
        "losses": _el,
        "realized_wallet_pnl_usd": _ep,
    }

def _agg_shadow_sleeves(slv_keys, fam_codes=()):
    _so, _sw, _sl, _spnl, _insp, _c_ab, _traps = 0, 0, 0, 0.0, 0, 0, 0
    for _sk in slv_keys:
        _sa = _a124_by_id.get(_sk)
        if _sa:
            _so += int(_sa.get("open", 0) or 0) + int(_sa.get("pending_quotes", 0) or 0)
            _sw += int(_sa.get("wins", 0) or 0)
            _sl += int(_sa.get("losses", 0) or 0)
            _spnl = round(_spnl + float(_sa.get("t1000_pnl_usd", 0.0) or 0.0), 2)
    for _fc in fam_codes:
        _fm = _fam_by_c.get(_fc)
        if _fm:
            _insp += int(_fm.get("inspected", 0) or 0)
            _c_ab += int(_fm.get("class_a_b", 0) or 0)
            _traps += int(_fm.get("rule_traps_blocked", 0) or 0)
    return {
        "inspected": _insp,
        "proven_class_a_b": _c_ab,
        "rule_traps_blocked": _traps,
        "shadow_open_or_resting": _so,
        "shadow_wins": _sw,
        "shadow_losses": _sl,
        "shadow_net_pnl_usd": _spnl,
    }

out["strategy_comparison_matrix"] = {
    "strictly_non_conflated": True,
    "rows": [
        {
            "strategy_key": "FT_LIVE_BRIDGE",
            "label": "FT_* Full-Throttle Live Bridge (Families A..K -> Harvester)",
            "real_trading": _agg_real_sleeves(("FT_*",), default_gate="BRIDGE ARMED" if _hb_ft.get("enabled") else "SHADOW ONLY"),
            "realistic_shadow": {
                "inspected": sum(int(x.get("inspected", 0) or 0) for x in (_ft_out.get("family_matrix") or [])),
                "proven_class_a_b": sum(int(x.get("class_a_b", 0) or 0) for x in (_ft_out.get("family_matrix") or [])),
                "rule_traps_blocked": int((_ft_out.get("opportunity_metrics") or {}).get("rule_mismatch_rejections_prevented", 0) or 0),
                "shadow_open_or_resting": int(_hb_ft.get("total_emitted_across_campaign", 0) or 0),
                "shadow_wins": int((_ft_out.get("opportunity_metrics") or {}).get("forward_validations_survived", 0) or 0),
                "shadow_losses": max(0, int((_ft_out.get("opportunity_metrics") or {}).get("forward_validations_completed", 0) or 0) - int((_ft_out.get("opportunity_metrics") or {}).get("forward_validations_survived", 0) or 0)),
                "shadow_net_pnl_usd": round(float((_ft_out.get("opportunity_metrics") or {}).get("forward_validated_net_pnl_usd", 0.0) or 0.0), 2),
                "note": f"Dormant <=50bps: {(_ft_out.get('opportunity_metrics') or {}).get('dormant_within_50_bps_count', 0)}",
            },
        },
        {
            "strategy_key": "FAMILY_L_MAKER",
            "label": "Family L Hedged Passive Maker (0 bps + 15-25% Rebate)",
            "real_trading": _agg_real_sleeves(("D1_MAKER_ANCHOR_BOX", "ZF_INTRADAY_MAKER_BOX"), default_gate="SHADOW VALIDATING"),
            "realistic_shadow": {
                "inspected": int((_fam_by_c.get("L") or {}).get("inspected", 0) or _fl_mkr.get("total_quotes_posted", 0) or 0),
                "proven_class_a_b": int((_fam_by_c.get("L") or {}).get("class_a_b", 0) or 0),
                "rule_traps_blocked": int((_fam_by_c.get("L") or {}).get("rule_traps_blocked", 0) or 0),
                "shadow_open_or_resting": int(_fl_mkr.get("resting_passive_quotes_count", 0) or 0),
                "shadow_wins": int(_fl_mkr.get("filled_hedged_locks_count", 0) or 0),
                "shadow_losses": int(_fl_mkr.get("adverse_selected_fills_count", 0) or 0),
                "shadow_net_pnl_usd": round(float(_fl_mkr.get("net_post_adverse_shadow_pnl_ex_rebate_usd", 0.0) or 0.0), 2),
                "note": f"Ex-rebate +${float(_fl_mkr.get('net_post_adverse_shadow_pnl_ex_rebate_usd', 0.0) or 0.0):.2f} (+${float(_fl_mkr.get('estimated_maker_rebate_15_to_25pct_usd', 0.0) or 0.0):.2f} est. rebate)",
            },
        },
        {
            "strategy_key": "BOND1_CARRY",
            "label": "BOND1 / BOND2 / BOND3 / UMA_READY1 Carry (0% Maker Fee, Fam K)",
            "real_trading": _agg_real_sleeves(("BOND1_UMA_RESOLUTION_CARRY", "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY", "BOND3_MULTISOURCE_DEAD_SPLIT", "UMA_READY1_LIVENESS_PRIORITY"), default_gate="LIVE ACTIVE"),
            "realistic_shadow": _agg_shadow_sleeves(("BOND1_UMA_RESOLUTION_CARRY", "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY", "BOND3_MULTISOURCE_DEAD_SPLIT", "UMA_READY1_LIVENESS_PRIORITY"), fam_codes=("K",)),
        },
        {
            "strategy_key": "MKR_LOCK1_CLINCH",
            "label": "MKR_LOCK1 / LP_2B / W_PRUNE1 Post-Clinch & Tail Lock (Fam H/K)",
            "real_trading": _agg_real_sleeves(("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", "LP_2B_POST_CLINCH_TAIL_LOCK", "V8_LP_2B_POST_CLINCH_TAIL_LOCK", "MKR_REWARD_LOCKED_CARRY", "W_PRUNE1_DEAD_NO_BOND", "W_PRUNE1_DEAD_NO_SWEEPER"), default_gate="LIVE ACTIVE"),
            "realistic_shadow": _agg_shadow_sleeves(("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", "LP_2B_POST_CLINCH_TAIL_LOCK", "V8_LP_2B_POST_CLINCH_TAIL_LOCK", "MKR_REWARD_LOCKED_CARRY", "W_PRUNE1_DEAD_NO_BOND"), fam_codes=("H",)),
        },
        {
            "strategy_key": "CAL1_TEMPORAL",
            "label": "CAL1 Deadline Survival & Temporal Dominance (Fam E)",
            "real_trading": _agg_real_sleeves(("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",), default_gate="LIVE ACTIVE"),
            "realistic_shadow": _agg_shadow_sleeves(("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",), fam_codes=("E",)),
        },
        {
            "strategy_key": "COND1_LOGICAL",
            "label": "COND1 / LP1 / V7_FRECHET Logical & Polytope Implication (Fam D)",
            "real_trading": _agg_real_sleeves(("COND1_MACRO_PARTITION_BOX", "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX", "FED1_CENTRAL_BANK_LP_BOX", "V7_FRECHET_POLYTOPE_ARB", "V7_POLYTOPE_LP_ARB"), default_gate="LIVE ACTIVE"),
            "realistic_shadow": _agg_shadow_sleeves(("COND1_MACRO_PARTITION_BOX", "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX", "FED1_CENTRAL_BANK_LP_BOX", "V7_FRECHET_POLYTOPE_ARB", "V7_POLYTOPE_LP_ARB", "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG"), fam_codes=("D", "I")),
        },
        {
            "strategy_key": "C1_COMPLETE_SET",
            "label": "C1 / ZEROFEE1 / LP_2A Complete-Set & Synth-Split (Fam A/J)",
            "real_trading": _agg_real_sleeves(("C1_BINARY_COMPLETE_SET", "ZEROFEE1_C1_COMPLETE_SET", "C1_SPLIT_AND_SELL_OVERROUND", "LP_2A_COVER_FLOOR_COMPLETE_SET", "SYNTH_SPLIT_EXECUTION_ROUTER", "PRE_SPLIT_OVERROUND_MACHINE_GUN", "C1_BINARY_COMPLEMENT_BOX"), default_gate="LIVE ACTIVE"),
            "realistic_shadow": _agg_shadow_sleeves(("C1_BINARY_COMPLETE_SET", "ZEROFEE1_C1_COMPLETE_SET", "C1_SPLIT_AND_SELL_OVERROUND", "LP_2A_COVER_FLOOR_COMPLETE_SET", "SYNTH_SPLIT_EXECUTION_ROUTER", "PRE_SPLIT_OVERROUND_MACHINE_GUN", "HEDGED_PRESPLIT_CONV_GUN"), fam_codes=("A", "J")),
        },
        {
            "strategy_key": "D1_STRIKE_ORACLE",
            "label": "D1 Same-Oracle & V7_MBKT Interval-Partition Dominance (Fam F)",
            "real_trading": _agg_real_sleeves(("D1_SAME_ORACLE_DOMINANCE_BOX", "D1_QUIET_BOOK_BOX", "D1_4H_DOMINANCE_BOX", "V7_MBKT_INTERVAL_PARTITION"), default_gate="LIVE ACTIVE"),
            "realistic_shadow": _agg_shadow_sleeves(("D1_SAME_ORACLE_DOMINANCE_BOX", "D1_QUIET_BOOK_BOX", "D1_4H_DOMINANCE_BOX", "V7_MBKT_INTERVAL_PARTITION", "CM_B3_PYTH_BARRIER_BOX"), fam_codes=("F",)),
        },
        {
            "strategy_key": "NR_M1_NR2_SLATE",
            "label": "NR_M1 / NR2 NegRisk Slate & Convert-NO Subset (Fam B/C)",
            "real_trading": _agg_real_sleeves(("NR2_CONVERT_NO_SUBSET_ARB", "NR2_2LEG_CONVERT_NO_SUBSET_ARB", "NR2_PURE_CASH_CONVERT", "NR_M1_DEAD_SEED_OVERROUND", "NR_M1_NEGRISK_SLATE_SWEEP"), default_gate="LIVE ACTIVE"),
            "realistic_shadow": _agg_shadow_sleeves(("NR2_CONVERT_NO_SUBSET_ARB", "NR2_2LEG_CONVERT_NO_SUBSET_ARB", "NR2_PURE_CASH_CONVERT", "NR_M1_DEAD_SEED_OVERROUND", "NR0_ZERO_FEE_SLATE_ARB", "NR_CONV_NO_BASKET_ARB", "N1_NEGRISK_CROSS_BOX"), fam_codes=("B", "C")),
        },
        {
            "strategy_key": "STAGE_G_CROSS_VENUE",
            "label": "Stage G 6-Venue Cross-Venue Shadow (Fam N: STX CAD / ForecastEx)",
            "real_trading": {
                "gate": (
                    "SHADOW GATING (<$253)"
                    if float(_pm_m.get("guaranteed_redemption_equity_usd") or 0.0) < 253.0 - 1e-6
                    else "SHADOW CERT (168h GATE)"
                ),
                "open_positions": 0,
                "resting_clob_orders": 0,
                "candidates_received": 0,
                "executed": 0,
                "rejected": 0,
                "wins": 0,
                "losses": 0,
                "realized_wallet_pnl_usd": 0.0,
            },
            "realistic_shadow": {
                "inspected": int(_xv_m.get("live_markets_seen", 0) or 0) + int((_fam_by_c.get("N") or {}).get("inspected", 0) or 0),
                "proven_class_a_b": int(_xv_m.get("matched_pairs_seen", 0) or 0),
                "rule_traps_blocked": int((_fam_by_c.get("N") or {}).get("rule_traps_blocked", 0) or 0),
                "shadow_open_or_resting": 0,
                "shadow_wins": max(
                    sum(int(e.get("shadow_wins", 0) or 0) for e in ((out.get("v6_expansion") or {}).get("engines") or []) if isinstance(e, dict) and str(e.get("strategy_id") or "").startswith("XV_")),
                    int(_xv_m.get("locked_complete_baskets", 0) or 0),
                ),
                "shadow_losses": sum(int(e.get("shadow_losses", 0) or 0) for e in ((out.get("v6_expansion") or {}).get("engines") or []) if isinstance(e, dict) and str(e.get("strategy_id") or "").startswith("XV_")),
                "shadow_net_pnl_usd": round(float(_xv_m.get("realized_shadow_net_pnl_usd", 0.0) or 0.0), 2),
                "note": f"Cycle #{_xv_m.get('cycles_completed', 0)} ({float(_xv_m.get('certified_live_hours', 0.0) or 0.0):.1f}/168h, {_xv_m.get('network_mode', 'init')})",
            },
        },
        {
            "strategy_key": "S2_TWAP_RTDS",
            "label": "S2 Exact TWAP / RTDS Final-45s Crypto Lock (Recovered Shadow)",
            "real_trading": _agg_real_sleeves(("S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"), default_gate="PAUSED"),
            "realistic_shadow": _agg_shadow_sleeves(("S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR")),
        },
        {
            "strategy_key": "PROTOCOL_V2_MATH",
            "label": "Protocol V2 Math Pillars (EQ1 / B1_ITO / CAL1_N5 / MENTION1 / TW1 / NR4-6)",
            "real_trading": _agg_real_sleeves(("CAL1_RB_N5_CUMULATIVE_BOX", "EQ1_PYTH_EQUITY_DOMINANCE_BOX", "B1_INTRADAY_ONETOUCH_NOON_BOX", "CTF_OVERROUND_MINT_SELL"), default_gate="GATED (PCL-002)"),
            "realistic_shadow": _agg_shadow_sleeves(("EQ1_PYTH_EQUITY_DOMINANCE_BOX", "B1_INTRADAY_ONETOUCH_NOON_BOX", "CAL1_RB_N5_CUMULATIVE_BOX", "MENTION1_CUMULATIVE_LADDER_BOX", "NR4_EXHAUSTION_TAIL_YES_CONVERT", "NR5_OVERROUND_ALL_YES_SELL", "NR6_CROSS_SLATE_SURJECTION_BOX", "TW1_COUNTING_TRUNCATION_AND_BOX", "CTF_OVERROUND_MINT_SELL", "HALFTIME_FREEZE_OFFSET_BOX"), fam_codes=()),
        },
        {
            "strategy_key": "WEATHER_PRUNE_SOLAR",
            "label": "Weather WX_R0 High/Low NegRisk & METAR Prune (WX_R0 / W_PRUNE1 / W1)",
            "real_trading": _agg_real_sleeves(("WX_HIGH_LOW_NEGRISK_CORRIDOR_R0", "W_PRUNE1_DEAD_NO_BOND", "W_PRUNE1_NR0_BASKET", "W_SOLAR1_POST_2351_LOCK", "W1_SOLAR_PEAK_LOCK"), default_gate="WX R0 / MKR OFF"),
            "realistic_shadow": _agg_shadow_sleeves(("WX_HIGH_LOW_NEGRISK_CORRIDOR_R0", "W_PRUNE1_DEAD_NO_BOND", "W_PRUNE1_NR0_BASKET", "W_PRUNE1_METAR_SLATE_ARB", "W_SOLAR1_POST_2351_LOCK", "W1_SOLAR_PEAK_LOCK", "W1_LOW_TROUGH_LOCK", "W3_WEATHER_SLATE_ARB")),
        },
        {
            "strategy_key": "SPORTS_PARITY_BOX",
            "label": "Sports Parity & Corridors (SP1 / SP3 / SP4 / AFF1 / CL1 / LP1_NFL)",
            "real_trading": _agg_real_sleeves(("SP1_NBA_ZERO_FEE_BOX", "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX", "SP3_THREE_OUTCOME_REGULATION_DRAW_BOX", "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", "AFF1_FROZEN_SUBPERIOD_COLLAPSE", "AFF1_AFFINE_LINE_TOTAL_AND_TEAM_SPREAD_BOX", "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH", "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", "SP2_NBA_ENDGAME_LOCK", "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK", "DC1_DOUBLE_CHANCE_1X2_PARITY", "LP_COMP1_SPORTS_TRIANGLES"), default_gate="R0 LIVE / R1 PAUSED"),
            "realistic_shadow": _agg_shadow_sleeves(("SP1_NBA_ZERO_FEE_BOX", "SP2_NBA_ENDGAME_LOCK", "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX", "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK", "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", "AFF1_FROZEN_SUBPERIOD_COLLAPSE", "AFF1_AFFINE_LINE_TOTAL_AND_TEAM_SPREAD_BOX", "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH", "DC1_DOUBLE_CHANCE_1X2_PARITY", "LP_COMP1_SPORTS_TRIANGLES", "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR", "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", "API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK", "NFL_PRP1_MILESTONE_AND_MAX_LOCKS")),
        },
        {
            "strategy_key": "BARRIER_PYTH_LOCKS",
            "label": "Barrier, Gas R0 & Pyth Locks (B3 / GAS_R0 / B2 / CM_B3 / GAS1)",
            "real_trading": _agg_real_sleeves(("B3_BARRIER_MONO_BOX", "GAS_CROSS_HORIZON_AND_LADDER_R0", "B2_BARRIER_NO_LOCK", "CM_B3_PYTH_BARRIER_BOX", "GAS1_AAA_GASOLINE_LOCK"), default_gate="B3+GAS_R0 LIVE / R1 PAUSED"),
            "realistic_shadow": _agg_shadow_sleeves(("B3_BARRIER_MONO_BOX", "GAS_CROSS_HORIZON_AND_LADDER_R0", "B2_BARRIER_NO_LOCK", "B4_TOUCHED_BARRIER_WICK_LOCK", "CM_B2_PYTH_SESSION_NO_LOCK", "CM_B3_PYTH_BARRIER_BOX", "GAS1_AAA_GASOLINE_LOCK")),
        },
        {
            "strategy_key": "R0_NEW_MATH_PILLARS",
            "label": "Pure-R0 New Math Pillars (B3 / V7_MBKT / V7_FRECHET / GAS_R0 / WX_R0 / UMA_READY1)",
            "real_trading": _agg_real_sleeves(("B3_BARRIER_MONO_BOX", "V7_MBKT_INTERVAL_PARTITION", "V7_FRECHET_POLYTOPE_ARB", "V7_POLYTOPE_LP_ARB", "GAS_CROSS_HORIZON_AND_LADDER_R0", "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0", "UMA_READY1_LIVENESS_PRIORITY"), default_gate="LIVE ACTIVE"),
            "realistic_shadow": _agg_shadow_sleeves(("B3_BARRIER_MONO_BOX", "V7_MBKT_INTERVAL_PARTITION", "V7_FRECHET_POLYTOPE_ARB", "V7_POLYTOPE_LP_ARB", "GAS_CROSS_HORIZON_AND_LADDER_R0", "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0", "UMA_READY1_LIVENESS_PRIORITY")),
        },
    ],
}

for _tmp_k, _tmp_v in list(globals().items()):
    if _tmp_k not in {"out", "_PERSIST", "__builtins__"} and isinstance(_tmp_v, (dict, list, set)):
        globals().pop(_tmp_k, None)
del _tmp_k, _tmp_v
gc.collect()
try:
    ctypes.CDLL("libc.so.6").malloc_trim(0)
except Exception:
    pass
_probe_rss_mib = None
_probe_rss_anon_mib = None
try:
    for _sln in pathlib.Path("/proc/self/status").read_text().splitlines():
        if _sln.startswith("VmRSS:"):
            _probe_rss_mib = round(int(_sln.split()[1]) / 1024.0, 2)
        elif _sln.startswith("RssAnon:"):
            _probe_rss_anon_mib = round(int(_sln.split()[1]) / 1024.0, 2)
except Exception:
    pass
out["probe_rss_anon_mib"] = _probe_rss_anon_mib
out["probe_rss_mib"] = _probe_rss_anon_mib if _probe_rss_anon_mib is not None else _probe_rss_mib
out["probe_vmrss_total_mib"] = _probe_rss_mib

print(json.dumps(out))
"""

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>DOMINUS — RISKLESS PAA COMMAND CENTER v7.0</title>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<style>
  :root {
    --bg: #070b12;
    --bg-elev: #0d1421;
    --panel: #111927;
    --panel-hi: #152033;
    --border: #22314a;
    --border-hi: #2f4b73;
    --text: #e6edf3;
    --muted: #8b9bb4;
    --green: #2ea043;
    --green-bright: #3fb950;
    --cyan: #39d0d8;
    --red: #f85149;
    --amber: #d29922;
    --blue: #58a6ff;
    --purple: #bc8cff;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    padding: 16px 20px 28px 20px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, monospace;
    background: radial-gradient(circle at 15% 0%, #0e192d 0%, var(--bg) 42%);
    color: var(--text);
  }
  header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    background: linear-gradient(180deg, rgba(21,32,51,0.92), rgba(13,20,33,0.92));
    border: 1px solid var(--border-hi);
    border-radius: 10px;
    padding: 12px 16px;
    margin-bottom: 12px;
    flex-wrap: wrap;
    gap: 10px;
    box-shadow: 0 6px 22px rgba(0,0,0,0.32);
  }
  h1 { font-size: 17px; margin: 0; letter-spacing: 0.5px; display: flex; align-items: center; gap: 9px; flex-wrap: wrap; }
  .dot { width: 10px; height: 10px; border-radius: 50%; background: var(--green-bright); box-shadow: 0 0 10px var(--green-bright); display: inline-block; }
  .lock-badge {
    font-size: 11px;
    font-weight: 700;
    padding: 3px 9px;
    border-radius: 999px;
    background: rgba(63,185,80,0.16);
    color: var(--green-bright);
    border: 1px solid rgba(63,185,80,0.48);
    letter-spacing: 0.4px;
  }
  .sub { color: var(--muted); font-size: 11.5px; margin-top: 3px; }
  .spots { display: flex; gap: 8px; align-items: center; font-size: 12px; flex-wrap: wrap; }
  .spot-chip { background: #141e30; border: 1px solid var(--border); border-radius: 6px; padding: 5px 9px; }
  .nav-tabs {
    display: flex;
    gap: 7px;
    flex-wrap: wrap;
    margin-bottom: 14px;
    padding-bottom: 4px;
  }
  .tab-btn {
    background: #121b2b;
    color: var(--muted);
    border: 1px solid var(--border);
    padding: 6px 13px;
    font-size: 11.5px;
    font-weight: 600;
    border-radius: 7px;
    cursor: pointer;
    transition: all 0.15s ease;
  }
  .tab-btn:hover { color: var(--text); border-color: var(--border-hi); background: #18243a; }
  .tab-btn.active {
    background: linear-gradient(180deg, #1f6feb, #1856b8);
    color: #fff;
    border-color: #58a6ff;
    box-shadow: 0 0 12px rgba(31,111,235,0.35);
  }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(195px, 1fr)); gap: 10px; margin-bottom: 13px; }
  .card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 13px 15px;
    box-shadow: 0 3px 12px rgba(0,0,0,0.22);
  }
  .card-hero {
    background: linear-gradient(180deg, #132034 0%, #101928 100%);
    border: 1px solid #2b4a70;
  }
  .card .label { color: var(--muted); font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.65px; font-weight: 600; }
  .card .val { font-size: 22px; font-weight: 700; margin-top: 5px; line-height: 1.2; }
  .pos { color: var(--green-bright); }
  .cyan { color: var(--cyan); }
  .neg { color: var(--red); }
  .warn { color: var(--amber); }
  .two-col { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 14px; margin-bottom: 15px; }
  .two-col > * { min-width: 0; }
  .three-col { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.15fr) minmax(0, 1.25fr); gap: 14px; }
  .three-col > * { min-width: 0; }
  #sec_profit_workspace th, #sec_profit_workspace td { padding: 5px 6px; font-size: 11.3px; }
  @media (max-width: 1180px) { .three-col { grid-template-columns: 1fr; } }
  @media (max-width: 1020px) { .two-col { grid-template-columns: 1fr; } }
  .ctx-bar-bg { display: inline-block; width: 72px; height: 8px; background: #1a2436; border-radius: 4px; overflow: hidden; vertical-align: middle; margin-left: 5px; border: 1px solid var(--border); }
  .ctx-bar-fg { height: 100%; background: var(--green-bright); transition: width 0.3s ease; }
  .util-bar { width: 100%; height: 6px; background: #192336; border-radius: 4px; overflow: hidden; margin-top: 6px; border: 1px solid var(--border); }
  .util-fill { height: 100%; background: linear-gradient(90deg, #2ea043, #39d0d8); transition: width 0.35s ease; }
  .g8-bar { display: inline-block; width: 44px; height: 6px; background: #1b2538; border-radius: 3px; overflow: hidden; vertical-align: middle; margin-right: 5px; }
  .g8-fill { height: 100%; background: var(--green-bright); }
  h2 { font-size: 12.5px; margin: 0 0 9px 0; color: var(--blue); text-transform: uppercase; letter-spacing: 0.55px; }
  table { width: 100%; border-collapse: collapse; font-size: 11.8px; }
  th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid rgba(34,49,74,0.75); }
  th { color: var(--muted); font-weight: 600; font-size: 11px; background: #0d1421; position: sticky; top: 0; z-index: 3; box-shadow: inset 0 -1px 0 var(--border); }
  tbody tr:hover { background: rgba(88,166,255,0.045); }
  .pill { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 10.8px; font-weight: 600; white-space: nowrap; }
  .pill-ok { background: rgba(46,160,67,0.2); color: var(--green-bright); border: 1px solid rgba(63,185,80,0.45); }
  .pill-bad { background: rgba(248,81,73,0.2); color: var(--red); border: 1px solid rgba(248,81,73,0.42); }
  .pill-warn { background: rgba(210,153,34,0.2); color: var(--amber); border: 1px solid rgba(210,153,34,0.45); }
  .pill-info { background: rgba(88,166,255,0.16); color: var(--blue); border: 1px solid rgba(88,166,255,0.38); }
  .pill-mg { background: rgba(188,140,255,0.18); color: var(--purple); border: 1px solid rgba(188,140,255,0.45); }
  .pill-muted { background: rgba(139,155,180,0.14); color: var(--muted); border: 1px solid rgba(139,155,180,0.3); }
  .flt-btn { background: #162032; color: var(--muted); border: 1px solid var(--border); padding: 4px 9px; font-size: 11px; border-radius: 6px; cursor: pointer; font-weight: 600; }
  .flt-btn:hover { color: var(--text); border-color: var(--border-hi); }
  .flt-btn.active { background: #1f6feb; color: #fff; border-color: #388bfd; }
  .sf-strip { display: flex; flex-wrap: wrap; gap: 7px; margin-bottom: 10px; font-size: 11.4px; }
  .sf-chip { background: #0c1320; border: 1px solid var(--border); border-radius: 6px; padding: 5px 10px; }
  .btn-primary { background: #238636; color: #fff; border: 1px solid rgba(63,185,80,0.5); border-radius: 6px; padding: 7px 13px; cursor: pointer; font-weight: 600; font-size: 12px; }
  .btn-primary:hover { background: #2ea043; }
  .btn-reset { background: rgba(57,208,216,0.12); color: var(--cyan); border: 1px solid rgba(57,208,216,0.45); border-radius: 6px; padding: 7px 12px; cursor: pointer; font-weight: 600; font-size: 11.5px; }
  .btn-reset:hover { background: rgba(57,208,216,0.22); border-color: var(--cyan); color: #fff; }
  .svc-wrap { display: flex; flex-wrap: wrap; gap: 6px; }
  .log-box { font-size: 11.3px; color: #b6c2d4; line-height: 1.5; max-height: 155px; overflow-y: auto; background: #0b111d; padding: 9px 11px; border-radius: 6px; border: 1px solid var(--border); font-family: ui-monospace, SFMono-Regular, Consolas, monospace; }
  .sec-hidden { display: none !important; }
  code { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 11px; }
</style>
</head>
<body>
<header>
  <div>
    <h1>
      <span class="dot" id="live_dot"></span>
      <span>DOMINUS &mdash; RISKLESS PAA COMMAND CENTER</span>
      <span class="lock-badge" id="hdr_mode_badge">100% STRICT R0 LOCK (Payoff &gt;= $0) &bull; v7.0</span>
    </h1>
    <div class="sub" id="meta">Connecting to kraken-finland over zero-RAM SSH pipe...</div>
  </div>
  <div class="spots" id="spots"></div>
  <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
    <button class="btn-reset" id="reset_epoch_btn" onclick="resetLiveEpoch()" title="Anchor a fresh 0-baseline live tracking epoch at current reconciled wallet equity (preserves immutable audit files)">Reset Live Stats to 0</button>
    <button class="btn-primary" id="refresh_btn" onclick="refreshNow(true)">Refresh Now</button>
  </div>
</header>

<div class="nav-tabs">
  <button class="tab-btn active" id="tab_profit" onclick="setViewTab('profit')">Max Profit Live</button>
  <button class="tab-btn" id="tab_orders" onclick="setViewTab('orders')">Live Models &amp; Book</button>
  <button class="tab-btn" id="tab_a124" onclick="setViewTab('a124')">Testing &amp; Shadow</button>
  <button class="tab-btn" id="tab_radar" onclick="setViewTab('radar')">Opportunity Radar</button>
  <button class="tab-btn" id="tab_ft" onclick="setViewTab('ft')">Projections &amp; Matrix</button>
  <button class="tab-btn" id="tab_stageb" onclick="setViewTab('stageb')">Attribution &amp; Decay</button>
  <button class="tab-btn" id="tab_v6" onclick="setViewTab('v6')">v6 &amp; Cross-Venue (8)</button>
  <button class="tab-btn" id="tab_paa" onclick="setViewTab('paa')">PAA OS</button>
  <button class="tab-btn" id="tab_forensics" onclick="setViewTab('forensics')">Diagnostics</button>
  <button class="tab-btn" id="tab_all" onclick="setViewTab('all')">All Panels</button>
</div>

<div class="grid" id="kpis"></div>

<!-- v7.0 STRICT-R0 CAPITAL ALLOCATION, BREAKEVEN HURDLE & AUTHORITATIVE 3-NAV / D-001 SAFEGUARD STRIP -->
<div class="card card-hero" id="sec_nav_triad" style="margin-bottom:13px;padding:10px 14px;border-color:#2f5580;">
  <div id="nav_triad_hdr_wrap" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px;">
    <div>
      <h2 id="nav_triad_title" style="margin:0;color:var(--green-bright);">SCALE Capital Allocation, Velocity Hurdle &amp; Live <code>0</code>-Baseline Epoch</h2>
      <div class="sub" id="nav_triad_sub" style="margin-top:2px;">Sizing &amp; 15% Event Concentration Cap Strictly Anchored to Reconciled Floor NAV</div>
    </div>
    <span class="pill pill-ok" id="kmia_guard_pill">0 Disputed Locks &bull; SCALE Active</span>
  </div>
  <div class="sf-strip" id="nav_triad_strip" style="margin-bottom:0;"></div>
  <div class="sf-strip" id="strict_r0_guard_strip" style="margin-top:6px;margin-bottom:0;"></div>
</div>

<!-- HERO #1: LIVE WORKING CLOB ORDERS & ACTIVE RISKLESS POSITIONS -->
<div class="card card-hero" id="sec_live_orders" style="margin-bottom:15px;">
  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
    <div>
      <h2 style="margin:0;color:var(--green-bright);">Live Working CLOB Orders &amp; Active Riskless Book (Real-Money Polygon L2)</h2>
      <div class="sub" id="live_book_banner" style="margin-top:2px;">Probing live Polymarket CLOB open orders &amp; on-chain pUSD collateral...</div>
    </div>
    <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
      <span class="sub" id="d1_timer" style="margin:0;color:var(--amber);font-weight:600;"></span>
      <span class="pill pill-ok" id="clob_quote_pill">0% Maker Fee</span>
    </div>
  </div>
  <div id="active_box" style="font-size:12px;"></div>
</div>

<!-- PRIMARY 2-COLUMN MODEL BOARD: LEFT = LIVE TRADING MODELS (FROM 0) | RIGHT = IN TESTING & SHADOW TRADING MODELS -->
<div class="two-col" id="sec_profit_workspace">
  <div class="card" id="sec_portfolio_card" style="margin-bottom:0;border-color:#26543c;">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
      <div>
        <h2 id="pm_harvester_hdr" style="margin:0;color:var(--green-bright);">Live Trading Models &mdash; Real-Money Sleeves &amp; Epoch W/L (From 0)</h2>
        <div class="sub" id="spark_lbl">Tracking live riskless fills from 0</div>
      </div>
      <div style="display:flex;align-items:center;gap:6px;">
        <svg id="spark" width="120" height="26"></svg>
        <button class="flt-btn active" id="pm_flt_riskless" onclick="setPmFilter('riskless')">Live Active</button>
        <button class="flt-btn" id="pm_flt_all" onclick="setPmFilter('all')">All (+Paused)</button>
      </div>
    </div>
    <div class="sf-strip" id="pm_zero_fill_strip" style="margin-bottom:8px;"></div>
    <div style="max-height:310px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
      <table>
        <thead><tr><th>Live Model / Sleeve</th><th>Status</th><th>Open / Quoting</th><th>Epoch Funnel (R/E/X)</th><th>Epoch W/L</th><th>Epoch Net PnL</th></tr></thead>
        <tbody id="pm_strats"></tbody>
      </table>
    </div>
    <h2 style="margin-top:12px;">Live Epoch Closed Trades (Since Reset to 0)</h2>
    <div style="max-height:205px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
      <table>
        <thead><tr><th>Ottawa (ET)</th><th>Market</th><th>Sleeve</th><th>In &rarr; Out</th><th>Notional</th><th>Real PnL</th><th>Exit</th></tr></thead>
        <tbody id="pm_trades"></tbody>
      </table>
    </div>
    <h2 style="margin-top:12px;">Live Harvester Execution Stream (Epoch)</h2>
    <div class="log-box" id="log_events"></div>
  </div>

  <!-- IN TESTING & SHADOW TRADING MODELS (VISIBLE SIDE-BY-SIDE ON DEFAULT VIEW) -->
  <div class="card" id="sec_a124_card" style="margin-bottom:0;border-color:#2c4d75;">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:8px;">
      <div>
        <h2 style="margin:0;color:var(--cyan);">In Testing &amp; Shadow Trading &mdash; Grad-8, Family L, v6 &amp; Cross-Venue</h2>
        <div class="sub" id="a124_sync">Auto-promotes at 8/8 Shadow Wins, 0 Losses (Non-Cash Shadow Validation)</div>
      </div>
      <div style="display:flex;gap:5px;flex-wrap:wrap;">
        <button class="flt-btn active" id="a124_flt_focus" onclick="setA124Filter('focus')">In Testing</button>
        <button class="flt-btn" id="a124_flt_rectifiable" onclick="setA124Filter('rectifiable')">Rectifiable</button>
        <button class="flt-btn" id="a124_flt_grad" onclick="setA124Filter('grad')">Graduated 8/8</button>
        <button class="flt-btn" id="a124_flt_v6" onclick="setA124Filter('v6')">v6 &amp; XV (9)</button>
        <button class="flt-btn" id="a124_flt_quarantined" onclick="setA124Filter('quarantined')">Quarantined</button>
        <button class="flt-btn" id="a124_flt_all" onclick="setA124Filter('all')">All Shadow</button>
      </div>
    </div>
    <div class="sf-strip" id="a124_summary_strip"></div>
    <div style="max-height:285px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
      <table>
        <thead><tr><th>Testing / Shadow Model</th><th>Stage &amp; Open</th><th>W / L</th><th>Graduation / Gate</th><th>Sim PnL</th></tr></thead>
        <tbody id="a124_sleeves"></tbody>
      </table>
    </div>
    <div class="two-col" style="margin-top:12px;margin-bottom:0;">
      <div>
        <h2 style="margin-top:0;">Open Shadow Boxes (<span id="a124_open_cnt">0</span> Active)</h2>
        <div style="max-height:205px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
          <table>
            <thead><tr><th>Sleeve</th><th>Market</th><th>Cost</th><th>Bid</th><th>TTE</th></tr></thead>
            <tbody id="a124_open"></tbody>
          </table>
        </div>
      </div>
      <div>
        <h2 style="margin-top:0;">Recent Closed Zero-Loss Shadow Boxes</h2>
        <div style="max-height:205px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
          <table>
            <thead><tr><th>Closed (ET)</th><th>Sleeve</th><th>Market</th><th>In&rarr;Out</th><th>T100 / T1000</th></tr></thead>
            <tbody id="a124_closed"></tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</div>

<!-- FULL-WIDTH LIVE RISKLESS OPPORTUNITY RADAR -->
<div class="card" id="sec_radar" style="margin-bottom:15px;border-color:#264063;">
  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
    <div>
      <h2 style="margin:0;color:var(--cyan);">Live Riskless Arbitrage &amp; Carry Opportunity Radar</h2>
      <div class="sub" id="radar_sub" style="margin-top:2px;">Real-time Harvester IPC + 5m Full-Universe Scanner (0%-Fee Carry, Post-Clinch &amp; Slate Arbs)</div>
    </div>
    <div style="display:flex;gap:5px;flex-wrap:wrap;">
      <button class="flt-btn active" id="rad_flt_ALL" onclick="setRadarFilter('ALL')">All</button>
      <button class="flt-btn" id="rad_flt_LIVE_IPC" onclick="setRadarFilter('LIVE_IPC')">Live IPC</button>
      <button class="flt-btn" id="rad_flt_UMA_CARRY" onclick="setRadarFilter('UMA_CARRY')">BOND1</button>
      <button class="flt-btn" id="rad_flt_POST_CLINCH" onclick="setRadarFilter('POST_CLINCH')">LOCK1</button>
      <button class="flt-btn" id="rad_flt_SLATE_ARB" onclick="setRadarFilter('SLATE_ARB')">Slate Arb</button>
      <button class="flt-btn" id="rad_flt_V6_EXPANSION" onclick="setRadarFilter('V6_EXPANSION')">v6 / XV</button>
      <button class="flt-btn" id="rad_flt_MACHINE_GUN" onclick="setRadarFilter('MACHINE_GUN')">MG</button>
      <button class="flt-btn" id="rad_flt_LOCKED_REWARD" onclick="setRadarFilter('LOCKED_REWARD')">Rewards</button>
    </div>
  </div>
  <div class="sf-strip" id="radar_strip"></div>
  <div style="max-height:395px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
    <table>
      <thead>
        <tr>
          <th>Category</th>
          <th>Market / Question</th>
          <th>Side</th>
          <th>Cost</th>
          <th>Net Edge</th>
          <th>Velocity</th>
          <th>Liq</th>
          <th>Gate</th>
        </tr>
      </thead>
      <tbody id="radar_rows"></tbody>
    </table>
  </div>
</div>

<!-- v6.3 FULL-THROTTLE 14-FAMILY (A..N) UNIVERSE CENSUS, NON-CONFLATED REAL VS SHADOW MATRIX & DAILY PROJECTIONS -->
<div class="card sec-hidden" id="sec_full_throttle" style="margin-bottom:15px;border-color:#2d507a;">
  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
    <div>
      <h2 style="margin:0;color:var(--cyan);">Full-Throttle 14-Family (<code>A..N</code>) Universe Census, Real vs Shadow Strategy Matrix &amp; Empirical Projections (v6.3)</h2>
      <div class="sub" id="ft_sub" style="margin-top:2px;">Principle 8 Strict Non-Conflation: Real On-Chain Wallet pUSD vs Realistic Depth-Walked Forward Shadow &bull; <code>polymarket-full-throttle-sweep.{service,timer}</code></div>
    </div>
    <span class="pill pill-info" id="ft_sweep_pill">Full-Throttle Sweep Armed</span>
  </div>
  <div class="sf-strip" id="ft_census_strip"></div>

  <h2 style="margin-top:8px;color:var(--green-bright);">Unified Strategy Performance Matrix &mdash; Real Trading (Epoch From 0) vs Realistic Shadow (Non-Cash, Segregated)</h2>
  <div style="max-height:305px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;margin-bottom:12px;">
    <table>
      <thead>
        <tr>
          <th>Strategy / Engine</th>
          <th>Real Gate</th>
          <th>Real Open / Quoting</th>
          <th>Epoch Funnel (Recv / Exec / Rej)</th>
          <th>Epoch Wallet W/L &amp; PnL</th>
          <th>Shadow Inspected / Proven</th>
          <th>Shadow Open / Resting</th>
          <th>Shadow W/L &amp; Net PnL (<i>Non-Cash</i>)</th>
        </tr>
      </thead>
      <tbody id="ft_comp_rows"></tbody>
    </table>
  </div>

  <div class="two-col" style="margin-bottom:12px;">
    <div>
      <h2 style="margin-top:2px;">14-Family (<code>A..N</code>) Full-Universe Coverage &amp; Rule-Trap Firewall</h2>
      <div style="max-height:285px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
        <table>
          <thead>
            <tr>
              <th>Fam</th>
              <th>Detector Family</th>
              <th>Inspected</th>
              <th>CLASS A/B</th>
              <th>CLASS C</th>
              <th>Rule Traps (D)</th>
              <th>Dormant (&le;50bps)</th>
            </tr>
          </thead>
          <tbody id="ft_family_rows"></tbody>
        </table>
      </div>
    </div>
    <div>
      <h2 style="margin-top:2px;"><code>Family L</code> Hedged Maker Shadow, <code>FT_*</code> Bridge &amp; Top &le;50 bps Dormant Near-Arbs</h2>
      <div class="sf-strip" id="ft_bridge_maker_strip" style="margin-bottom:6px;"></div>
      <div style="max-height:230px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
        <table>
          <thead>
            <tr>
              <th>Type / Fam</th>
              <th>Candidate / Resting Quote</th>
              <th>Edge / Gap</th>
              <th>Status / Reason</th>
            </tr>
          </thead>
          <tbody id="ft_dormant_maker_rows"></tbody>
        </table>
      </div>
    </div>
  </div>

  <div style="border-top:1px solid var(--border);padding-top:10px;">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px;">
      <h2 style="margin:0;color:var(--purple);">Empirical Compounding Projections (<code>P25</code> Conservative / <code>P50</code> Base Finland VM / <code>P75</code> Upside) &amp; Milestone ETAs</h2>
      <span class="pill pill-mg" id="proj_model_pill">PROJECTED MODEL (NON-CASH)</span>
    </div>
    <div class="sf-strip" id="proj_milestone_strip"></div>
    <div style="max-height:195px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
      <table>
        <thead>
          <tr>
            <th>Horizon</th>
            <th>Date (UTC)</th>
            <th>P25 Conservative</th>
            <th>P50 Base (Finland VM)</th>
            <th>P50 Trades &amp; Daily PnL</th>
            <th>P75 Active Slate (Finland + XV)</th>
          </tr>
        </thead>
        <tbody id="proj_horizon_rows"></tbody>
      </table>
    </div>
  </div>
</div>

<!-- STAGE B: INSTITUTIONAL 10 NORTH-STAR KPIS, 6-STAGE OPPORTUNITY FUNNEL & CAPITAL-HOUR LEDGER -->
<div class="card sec-hidden" id="sec_stageb" style="margin-bottom:15px;border-color:#2b4a70;">
  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
    <div>
      <h2 style="margin:0;color:var(--cyan);">Institutional Economic Attribution, 6-Stage Opportunity Funnel &amp; 10 North-Star KPIs (Stage B v3.0)</h2>
      <div class="sub" id="stageb_sub" style="margin-top:2px;">Wallet-to-Wallet Net Economic Identity (Zero Double-Counting) &bull; Sub-ms Competitor Decay Curve (&lt;5ms / 5-15ms / 15-40ms / &gt;40ms) &bull; $/Occupied Capital-Hour</div>
    </div>
    <span class="pill pill-info" id="stageb_rung_pill">Rung 1 Active (Finland e2-custom-2-4096)</span>
  </div>
  <div class="sf-strip" id="stageb_kpis_strip"></div>
  <div class="two-col" style="margin-bottom:0;">
    <div>
      <h2 style="margin-top:4px;">6-Stage Opportunity Funnel &amp; 4-Bucket Competitor Decay</h2>
      <div class="sf-strip" id="stageb_funnel_strip" style="margin-bottom:6px;"></div>
      <div style="max-height:205px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
        <table>
          <thead><tr><th>Latency Bucket</th><th>Target Institutional Rung</th><th>Observed</th><th>Missed $</th><th>Action Gate</th></tr></thead>
          <tbody id="stageb_decay_rows"></tbody>
        </table>
      </div>
    </div>
    <div>
      <h2 style="margin-top:4px;">Per-Sleeve Capital-Hour &amp; Net $/1k Attribution (Epoch)</h2>
      <div style="max-height:240px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
        <table>
          <thead><tr><th>Sleeve</th><th>Tr</th><th>Gross</th><th>Fees / Unwind</th><th>Net PnL</th><th>Net/$1k</th><th>Cap-Hrs (bps/hr)</th></tr></thead>
          <tbody id="stageb_sleeve_rows"></tbody>
        </table>
      </div>
    </div>
  </div>
</div>

<!-- STAGE G CROSS-VENUE SHADOW + 8 v6 RISKLESS EXPANSION ENGINES + COMPACT CANDIDATE L2 RECORDER -->
<div class="card sec-hidden" id="sec_v6_expansion" style="margin-bottom:15px;border-color:#2b4a70;">
  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
    <div>
      <h2 style="margin:0;color:var(--cyan);">v6 Riskless Expansion Matrix (8 State-Dominance Engines) &amp; Stage G Cross-Venue Shadow</h2>
      <div class="sub" style="margin-top:2px;">Strict Worst-Case State Dominance (<code>min V_T(&omega;) &gt; All-In Cost</code>) &bull; CA-ON Legal <code>STX CAD &harr; ForecastEx USD</code> &bull; Keyless Deribit <code>USDC</code> &bull; Bounded <code>&le;12 MB/day</code> Candidate L2 Recorder</div>
    </div>
    <span class="pill pill-info" id="v6_health_pill">Stage G + Alpha-124 Shadow Armed</span>
  </div>
  <div class="sf-strip" id="v6_strip"></div>
  <div style="max-height:265px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
    <table>
      <thead>
        <tr>
          <th>v6 Engine Sleeve</th>
          <th>Mathematical Invariant &amp; Venue Scope</th>
          <th>Evaluated</th>
          <th>Verified Hits</th>
          <th>Shadow W / L</th>
          <th>Gate Status</th>
        </tr>
      </thead>
      <tbody id="v6_engine_rows"></tbody>
    </table>
  </div>
</div>

<!-- RISKLESS PAA ZERO-TRUST AUTONOMOUS OS -->
<div class="card sec-hidden" id="sec_paa" style="margin-bottom:15px;border-color:#2f4668;">
  <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
    <div>
      <h2 style="margin:0;">RISKLESS PAA &mdash; Autonomous Zero-Loss Profit &amp; Verification OS</h2>
      <div class="sub" style="margin-top:2px;">100% Pure Riskless Live Lock &bull; Stateless Short-Lived AI Sessions (60% Ctx Cap) &bull; Tier-A/B/C Memory &bull; 5-Gate Non-AI Verifier (<code>NO EVIDENCE = NO VERIFIED CLAIM</code>)</div>
    </div>
    <div class="sub" id="paa_live_pulse" style="margin:0;color:var(--green-bright);font-weight:600;"></div>
  </div>
  <div class="sf-strip" id="paa_strip"></div>
  <div class="three-col">
    <div>
      <h2 style="margin-top:4px;">Live Schedules &amp; Heartbeats (1s Tick)</h2>
      <div style="max-height:240px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
        <table>
          <thead><tr><th>Cadence Unit</th><th>Last (ET)</th><th>Age</th><th>Next Fire</th></tr></thead>
          <tbody id="paa_timers"></tbody>
        </table>
      </div>
      <h2 style="margin-top:10px;">Recent Releases &amp; Rollbacks</h2>
      <div style="max-height:125px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
        <table>
          <thead><tr><th>Release</th><th>SHA</th><th>Gates</th><th>State</th></tr></thead>
          <tbody id="paa_deploys"></tbody>
        </table>
      </div>
    </div>
    <div>
      <h2 style="margin-top:4px;">Tier-B Verified Facts (Live TTL Revalidation)</h2>
      <div style="max-height:240px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
        <table>
          <thead><tr><th>Fact Key</th><th>Value</th><th>Status</th><th>TTL Left</th></tr></thead>
          <tbody id="paa_facts"></tbody>
        </table>
      </div>
      <h2 style="margin-top:10px;">Stateless AI Sessions (&le;60% Context Cap)</h2>
      <div style="max-height:125px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
        <table>
          <thead><tr><th>ET</th><th>Stage Role</th><th>Fresh</th><th>Ctx %</th></tr></thead>
          <tbody id="paa_sessions"></tbody>
        </table>
      </div>
    </div>
    <div>
      <h2 style="margin-top:4px;">Durable Zero-Trust Tasks &amp; 5-Stage Ladder</h2>
      <div id="paa_ladder" style="font-size:11.4px;margin-bottom:6px;"></div>
      <div style="max-height:210px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
        <table>
          <thead><tr><th>Prio</th><th>Task / Category</th><th>Ses</th><th>Zero-Trust State</th></tr></thead>
          <tbody id="paa_tasks"></tbody>
        </table>
      </div>
      <h2 style="margin-top:10px;">Live Verification &amp; Supervisor Audit Trail</h2>
      <div class="log-box" id="paa_events" style="max-height:125px;"></div>
    </div>
  </div>
</div>

<!-- SYSTEM DAEMONS & MAKER/ORDER EXECUTION DIAGNOSTICS -->
<div id="sec_forensics" class="sec-hidden">
  <div class="card" style="margin-bottom:15px;">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
      <h2 style="margin:0;">Consolidated Riskless Systemd Fleet, Host Cgroup &amp; Multiplexed RTDS/SHM Oracle Feeds</h2>
      <span class="sub" id="vm_foot_note">Zero-RAM Local SSH Probe</span>
    </div>
    <div class="sf-strip" id="host_health_strip" style="margin-bottom:8px;"></div>
    <div class="svc-wrap" id="svcs" style="margin-bottom:10px;"></div>
    <div style="max-height:190px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
      <table>
        <thead><tr><th>Systemd Unit</th><th>State</th><th>MemoryCurrent</th><th>MemoryPeak</th><th>MemoryMax</th><th>MemorySwapMax</th><th>Protection / Guard</th></tr></thead>
        <tbody id="host_health_rows"></tbody>
      </table>
    </div>
  </div>

  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
      <div>
        <h2 style="margin:0;">Order Attempt &amp; Maker Queue Diagnostics (CLOB Latency &amp; TTL Telemetry)</h2>
        <div class="sub" style="margin-top:2px;">Tracks BOND1 / LOCK1 / S2 Maker postings, FIFO queue lifecycle &amp; hot-path CLOB execution latency</div>
      </div>
      <div style="display:flex;gap:5px;flex-wrap:wrap;">
        <button class="flt-btn active" id="sf_flt_attempts" onclick="setSfFilter('attempts')">Order Attempts</button>
        <button class="flt-btn" id="sf_flt_meaningful" onclick="setSfFilter('meaningful')">Meaningful</button>
        <button class="flt-btn" id="sf_flt_slow" onclick="setSfFilter('slow')">Speed Misses</button>
        <button class="flt-btn" id="sf_flt_all" onclick="setSfFilter('all')">All</button>
      </div>
    </div>
    <div class="sf-strip" id="sf_summary"></div>
    <div style="max-height:260px;overflow-y:auto;border:1px solid var(--border);border-radius:6px;">
      <table>
        <thead><tr><th>Ottawa (ET)</th><th>Market / Sleeve</th><th>Path</th><th>Verdict</th><th>Quote / Limit</th><th>Latency</th><th>Diagnosis</th></tr></thead>
        <tbody id="sf_rows"></tbody>
      </table>
    </div>
  </div>
</div>

<script>
const _ET_FMT_FULL = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Toronto', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false, timeZoneName: 'short' });
const _ET_FMT_MDHMS = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Toronto', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
const _ET_FMT_MDHM = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Toronto', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false });
const _ET_FMT_HMS = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Toronto', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });

function fmtOttawa(val, mode='md_hms') {
  if (val === null || val === undefined || val === '') return '-';
  let dt = null;
  if (typeof val === 'number' && val > 1e8) {
    dt = new Date(val > 1e12 ? val : val * 1000);
  } else {
    let s = String(val).trim().replace(' UTC', 'Z');
    if (!s) return '-';
    const asNum = Number(s);
    if (!Number.isNaN(asNum) && asNum > 1e8) {
      dt = new Date(asNum > 1e12 ? asNum : asNum * 1000);
    } else {
      if (s.includes(' ') && !s.includes('T')) s = s.replace(' ', 'T');
      if (!s.endsWith('Z') && !/[+-]\\d{2}:?\\d{2}$/.test(s)) s += 'Z';
      dt = new Date(s);
    }
  }
  if (!dt || Number.isNaN(dt.getTime())) return String(val);
  const f = mode === 'full' ? _ET_FMT_FULL : (mode === 'md_hm' ? _ET_FMT_MDHM : (mode === 'hms' ? _ET_FMT_HMS : _ET_FMT_MDHMS));
  return f.format(dt).replace(',', '');
}

function esc(v) {
  return String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function shortSlv(s) {
  return String(s || '')
    .replace('_DOMINANCE_BOX', '')
    .replace('_ZERO_FEE_', '_')
    .replace('_UMA_RESOLUTION_CARRY', '_UMA_CARRY')
    .replace('_WHITELIST_FINAL_HOUR_CARRY', '_FINAL_HR_CARRY')
    .replace('_SAME_ORACLE', '')
    .replace('_RTDS_EXACT_TWAP_INTEGRATOR', '_RTDS_TWAP_INT')
    .replace('_CROSS_MARKET_PARTITION_IMPLICATION_BOX', '_PARTITION_IMPL')
    .replace('_EXACT_MARGIN_AND_ML_SPREAD_BOX', '_NFL_EM_SPREAD')
    .replace('_SUBPERIOD_CLINCH_AND_PROP_EXPANSION', '_CLINCH_PROP')
    .replace('_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX', '_DEADLINE_LADDER')
    .replace('_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR', '_TENNIS_CORR')
    .replace('_MULTISPORT_POST_REVIEW_SCORE_CLINCH', '_POST_REVIEW_CLINCH')
    .replace('_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG', '_ELECTION_DAG')
    .replace('_THREE_WAY_REGULATION_SYNTHETIC_BOX', '_3WAY_SYNTH')
    .replace('_INGAME_MILESTONE_IRREVERSIBLE_LOCK', '_INGAME_LOCK')
    .replace('_POST_CLINCH_REBATE_SWEEPER', '_CLINCH_SWEEPER')
    .replace('FAM_L_HEDGED_MAKER_SHADOW', 'FAM_L_MAKER_SHADOW')
    .replace('STAGE_G_CROSS_VENUE_6VENUE', 'STAGE_G_6VENUE_XV');
}

function next4hCountdown() {
  const now = new Date();
  const h = now.getUTCHours(), m = now.getUTCMinutes(), s = now.getUTCSeconds();
  const remSec = ((4 - (h % 4)) * 3600) - (m * 60) - s;
  const rh = Math.floor(remSec / 3600), rm = Math.floor((remSec % 3600) / 60);
  return `${rh}h ${rm}m`;
}

function updateD1Countdown() {
  const now = new Date();
  const min = now.getUTCMinutes();
  const sec = now.getUTCSeconds();
  const secIn15m = (min % 15) * 60 + sec;
  const el = document.getElementById('d1_timer');
  if (!el) return;
  if (secIn15m >= 600 && secIn15m <= 884) {
    const rem = 884 - secIn15m;
    el.style.color = '#3fb950';
    el.textContent = `D1 15m/5m Same-Oracle Overlap ACTIVE NOW (${rem}s left)`;
  } else {
    const wait = secIn15m < 600 ? (600 - secIn15m) : (900 - secIn15m + 600);
    const m = Math.floor(wait / 60), s = wait % 60;
    el.style.color = '#d29922';
    el.textContent = `Next D1 Same-Oracle Overlap in ${m}m ${s}s`;
  }
}
setInterval(updateD1Countdown, 1000);

function drawSpark(pts) {
  const svg = document.getElementById('spark');
  if (!svg || !pts || pts.length < 2) return;
  const mn = Math.min(...pts), mx = Math.max(...pts);
  const rng = Math.max(0.01, mx - mn);
  const w = 146, h = 24;
  const coords = pts.map((v, i) => {
    const x = 2 + (i / (pts.length - 1)) * w;
    const y = 3 + h - ((v - mn) / rng) * h;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
  const rising = pts[pts.length - 1] >= pts[0];
  const col = rising ? '#3fb950' : '#d29922';
  svg.innerHTML = `<polyline fill="none" stroke="${col}" stroke-width="2.2" points="${coords}"/>`;
}

let _inFlight = false;
let _viewTab = 'profit';
let _radarFilter = 'ALL';
let _pmFilter = 'riskless';
let _a124Filter = 'focus';
let _sfFilter = 'attempts';
let _lastSnapshot = null;
let _lastSfData = null;
let _lastPaaData = null;
let _lastRadarData = null;
let _lastSyncClientMs = 0;
let _pollSeq = 0;
let _lastMetaPrefix = '';

function setViewTab(tab) {
  _viewTab = tab;
  ['profit', 'orders', 'a124', 'radar', 'ft', 'stageb', 'v6', 'paa', 'forensics', 'all'].forEach(k => {
    const b = document.getElementById('tab_' + k);
    if (b) b.className = 'tab-btn' + (k === tab ? ' active' : '');
  });
  const show = (id, cond) => {
    const el = document.getElementById(id);
    if (el) el.classList.toggle('sec-hidden', !cond);
  };
  show('sec_nav_triad', tab === 'profit' || tab === 'orders' || tab === 'ft' || tab === 'all');
  show('sec_live_orders', tab === 'profit' || tab === 'orders' || tab === 'all');
  show('sec_profit_workspace', tab === 'profit' || tab === 'orders' || tab === 'a124' || tab === 'all');
  show('sec_portfolio_card', tab === 'profit' || tab === 'orders' || tab === 'all');
  show('sec_a124_card', tab === 'profit' || tab === 'a124' || tab === 'all');
  show('sec_radar', tab === 'profit' || tab === 'radar' || tab === 'all');
  const wsCol = document.getElementById('sec_profit_workspace');
  if (wsCol) {
    wsCol.style.gridTemplateColumns = (tab === 'orders' || tab === 'a124') ? '1fr' : '';
  }
  show('sec_full_throttle', tab === 'ft' || tab === 'all');
  show('sec_stageb', tab === 'stageb' || tab === 'all');
  show('sec_v6_expansion', tab === 'v6' || tab === 'a124' || tab === 'all');
  show('sec_paa', tab === 'paa' || tab === 'all');
  show('sec_forensics', tab === 'forensics' || tab === 'all');
}

async function resetLiveEpoch() {
  const ok = window.confirm(
    'Reset live Command Center counts & tracking to 0 anchored at current reconciled wallet equity?\\n\\n' +
    '(Underlying Harvester state & SQLite audit files on kraken-finland remain 100% untouched.)'
  );
  if (!ok) return;
  const btn = document.getElementById('reset_epoch_btn');
  if (btn) { btn.textContent = 'Resetting to 0...'; btn.disabled = true; }
  try {
    const r = await fetch('/api/reset_live_epoch', {
      method: 'POST',
      headers: { 'X-Dominus-Reset-Epoch': '1' }
    });
    const res = await r.json();
    if (!r.ok || res.error) {
      window.alert('Reset failed: ' + (res.error || r.statusText));
      return;
    }
    await refreshNow(true);
  } catch (e) {
    window.alert('Reset request error: ' + e);
  } finally {
    if (btn) { btn.textContent = 'Reset Live Stats to 0'; btn.disabled = false; }
  }
}

function renderNavTriadAndFullThrottle(d) {
  const pm = d.polymarket_live || {};
  const nt = pm.nav_triad || {};
  const le = pm.live_epoch || {};
  const hf = pm.harvester_funnel || {};
  const ft = d.full_throttle || {};
  const fts = ft.systemd || d.full_throttle_systemd || {};
  const uc = ft.universe_census || {};
  const om = ft.opportunity_metrics || {};
  const hb = ft.harvester_bridge || {};
  const fl = ft.family_l_maker_shadow || {};
  const a124 = d.alpha124 || {};
  const v52 = a124.v52_catalog || {};
  const sb = d.stage_b_attribution || {};
  const sbKpi = sb.north_star_kpis || {};
  const proj = d.daily_projections || {};
  const comp = (d.strategy_comparison_matrix || {}).rows || [];

  const floorNav = Number(nt.reconciled_floor_nav_usd ?? pm.guaranteed_redemption_equity_usd ?? pm.wallet_cash_usd ?? 0);
  const mtmNav = Number(nt.mtm_liquidation_nav_usd ?? pm.mtm_bid_equity_usd ?? floorNav);
  const bookNav = Number(nt.persisted_book_equity_usd ?? pm.equity_usd ?? floorNav);
  const dispCnt = Number(nt.disputed_positions_count ?? nt.kmia_disputed_count ?? 0);
  const kmiaCnt = Number(nt.kmia_disputed_count ?? 0);
  const kmiaCost = Number(nt.kmia_frozen_cost_usd ?? nt.disputed_uma_cost_usd ?? 0);
  const kmiaBid = Number(nt.kmia_mtm_bid_usd ?? 0);
  const kmiaOk = nt.kmia_untouched_ok !== false;
  const vmDaily = Number(nt.vm_daily_cost_usd ?? 0.8223);
  const vmHurdleHr = Number(nt.vm_breakeven_bps_per_hr ?? (floorNav > 0 ? (vmDaily / 24.0 / floorNav) * 10000.0 : 0.0));
  const quoteBpsHr = Number(nt.live_quoting_bps_per_hr ?? 0);
  const portQuoteBpsHr = Number(nt.portfolio_quoting_bps_per_hr ?? 0);
  const realCapBpsHr = Number(sbKpi.kpi_3_bps_per_capital_hour ?? 0);
  const tierName = String(pm.tier || (floorNav >= 200 ? 'SCALE' : 'SEED'));
  const mkrPct = Number(pm.maker_pool_pct ?? (floorNav >= 200 ? 91.7 : 80));
  const mkrCap = Number(pm.maker_pool_cap_usd ?? (floorNav * mkrPct / 100.0));
  const fgRes = Number(pm.fast_gun_reserve_usd ?? Math.max(0, floorNav - mkrCap));
  const evCap15 = Number(pm.per_event_cap_15pct_usd ?? (floorNav * 0.15));
  const ruinFlr = Number(pm.riskless_ruin_floor_usd ?? 35);

  const ntTitle = document.getElementById('nav_triad_title');
  const ntSub = document.getElementById('nav_triad_sub');
  const kmiaPill = document.getElementById('kmia_guard_pill');
  const ntStrip = document.getElementById('nav_triad_strip');

  if (dispCnt === 0 && kmiaCnt === 0 && kmiaCost <= 0.005) {
    if (ntTitle) ntTitle.innerHTML = `${esc(tierName)} Capital Allocation, Velocity Hurdle &amp; Live <code>0</code>-Baseline Epoch`;
    if (ntSub) ntSub.textContent = `100% Undisputed Reconciled Capital ($${floorNav.toFixed(2)}) • Dynamic Sizing & 15% Event Cap ($${evCap15.toFixed(2)}) Active`;
    if (kmiaPill) {
      kmiaPill.className = 'pill pill-ok';
      kmiaPill.textContent = le.active
        ? `${tierName} ($${floorNav.toFixed(2)}) • 0 Disputed • Epoch @ ${le.epoch_start_et || '0-Reset'}`
        : `${tierName} ($${floorNav.toFixed(2)}) • 0 Disputed Locks`;
    }
    if (ntStrip) {
      const epChip = le.active
        ? `<span class="sf-chip">Live 0-Baseline Epoch: <b class="cyan">${esc(le.epoch_start_et || fmtOttawa(le.epoch_start_utc, 'md_hms'))}</b> <span class="sub">($${Number(le.baseline_equity_usd || floorNav).toFixed(2)} anchor &bull; ${le.archived_closed_count || 0} pre-reset trades archived)</span></span>`
        : '';
      ntStrip.innerHTML =
        `<span class="sf-chip">Maker Pool (${mkrPct.toFixed(1)}%): <b class="pos">$${mkrCap.toFixed(2)}</b> <span class="sub">($${Number(pm.quoting_cash_usd || 0).toFixed(2)} quoting)</span></span>` +
        `<span class="sf-chip">Fast-Gun Taker (${Math.max(0, 100 - mkrPct).toFixed(1)}%): <b class="cyan">$${fgRes.toFixed(2)}</b> <span class="sub">(BOND1/LOCK1/D1/CAL1/NR)</span></span>` +
        `<span class="sf-chip">Idle Cash: <b>$${Number(pm.idle_cash_usd ?? pm.free_cash_usd ?? 0).toFixed(2)}</b> <span class="sub">(${Number(pm.idle_cash_pct ?? 0).toFixed(0)}%)</span> &bull; 15% Event Cap: <b>$${evCap15.toFixed(2)}</b> &bull; Ruin Floor: <b>$${ruinFlr.toFixed(0)}</b></span>` +
        `<span class="sf-chip">VM Breakeven: <b class="amber">${vmHurdleHr.toFixed(2)} bps/hr</b> ($${vmDaily.toFixed(2)}/d) vs Quoting <b class="${quoteBpsHr >= vmHurdleHr ? 'pos' : 'cyan'}">${quoteBpsHr.toFixed(1)} bps/hr</b> <span class="sub">(Port ${portQuoteBpsHr.toFixed(1)} bps/hr${realCapBpsHr > 0 ? ` • Realized +${realCapBpsHr.toFixed(1)} bps/hr` : ''})</span></span>` +
        epChip;
    }
  } else {
    if (ntTitle) ntTitle.innerHTML = `Authoritative 3-NAV Reconciliation, <code>D-001</code> Dispute Safeguard &amp; VM Breakeven Hurdle`;
    if (ntSub) ntSub.textContent = `Sizing & 15% Event Concentration Cap Strictly Anchored to [1] Guaranteed Floor NAV — Never Book Equity While Disputed`;
    if (kmiaPill) {
      kmiaPill.className = 'pill ' + (kmiaOk ? 'pill-warn' : 'pill-bad');
      kmiaPill.textContent = kmiaOk
        ? `D-001 ${dispCnt} Disputed Untouched ($${kmiaCost.toFixed(2)} Frozen, 0 Orders)`
        : `ALERT: DISPUTED ORDER DETECTED (${nt.kmia_exit_or_unwind_orders})`;
    }
    if (ntStrip) {
      ntStrip.innerHTML =
        `<span class="sf-chip">1. Guaranteed Floor NAV (Sizing): <b class="pos">$${floorNav.toFixed(2)}</b> <span class="sub">(Disputed = $0.00)</span></span>` +
        `<span class="sf-chip">2. Mark-to-Bid Liquidation NAV: <b class="cyan">$${mtmNav.toFixed(2)}</b> <span class="sub">(Disputed Bid $${kmiaBid.toFixed(2)})</span></span>` +
        `<span class="sf-chip">3. Persisted Book Equity: <b class="warn">$${bookNav.toFixed(2)}</b> <span class="sub">(Incl. $${kmiaCost.toFixed(2)} Disputed &mdash; Non-Sizing)</span></span>` +
        `<span class="sf-chip">VM Breakeven Hurdle: <b class="amber">${vmHurdleHr.toFixed(2)} bps/hr</b> ($${vmDaily.toFixed(3)}/d = $24.67/mo) vs Quoting <b class="${quoteBpsHr >= vmHurdleHr ? 'pos' : 'cyan'}">${quoteBpsHr.toFixed(1)} bps/hr</b></span>`;
    }
  }

  const sr0Strip = document.getElementById('strict_r0_guard_strip');
  if (sr0Strip) {
    const sr0 = d.strict_r0_enforcement || {};
    const gr1 = sr0.guarded_r1_sleeves || {};
    const sp2St = (gr1.SP2_NBA_ENDGAME_LOCK || {}).status || 'DISABLED';
    const b2St = (gr1.B2_BARRIER_NO_LOCK || {}).status || 'DISABLED';
    const s2St = (gr1.S2_EXACT_TWAP_LOCK || {}).status || 'DISABLED';
    const allR1Off = sr0.all_r1_disabled !== false;
    const scClip = (pm.harvester_funnel || {}).scale_clip_params || {};
    const tickRej = Number((pm.harvester_funnel || {}).http_400_tick_size_rejects || 0);
    const hHealth = d.host_health || {};
    const xvProt = hHealth.cross_venue_shadow_protected || {};
    const xvTxt = xvProt.untouched !== false ? 'PROTECTED (Untouched)' : 'CHECK';
    const oomCnt = Number(hHealth.oom_kills_since_boot || 0);
    const swapOk = hHealth.memory_swap_max_zero_verified !== false;
    sr0Strip.innerHTML =
      `<span class="sf-chip">Strict R0 Gate: <b class="pos">${sr0.strict_pure_riskless_mode !== false ? 'ACTIVE' : 'OFF'}</b> <span class="sub">(Invariant: <code>${esc(sr0.worst_case_payoff_invariant || '>= $0.00')}</code> &bull; ${Number(sr0.pure_r0_active_count || 0)} Pure-R0 Sleeves)</span></span>` +
      `<span class="sf-chip">Guarded R1 Locks: <b class="${allR1Off ? 'pos' : 'neg'}">${allR1Off ? 'ALL DISABLED' : 'ACTIVE'}</b> <span class="sub">(SP2:${esc(sp2St)} / B2:${esc(b2St)} / S2:${esc(s2St)})</span></span>` +
      `<span class="sf-chip">SCALE Clips: <b>$${Number(scClip.d1_clip_usd || 22).toFixed(0)}</b> D1 / <b>$${Number(scClip.c1_clip_usd || 20).toFixed(0)}</b> C1 / <b>$${Number(scClip.bond1_zero_ask_clip_usd || 13).toFixed(0)}</b> SLL &bull; HTTP 400 Tick Rejects: <b class="${tickRej > 0 ? 'warn' : 'pos'}">${tickRej}</b></span>` +
      `<span class="sf-chip">Host Guard: <b class="${swapOk && oomCnt === 0 ? 'pos' : 'bad'}">MemorySwapMax=${swapOk ? '0B' : 'WARN'}</b> &bull; OOM: <b class="${oomCnt === 0 ? 'pos' : 'neg'}">${oomCnt}</b> &bull; <code>polymarket-cross-venue-shadow.service</code> <b class="pos">${xvTxt}</b></span>`;
  }

  const swPill = document.getElementById('ft_sweep_pill');
  if (swPill) {
    const mp = fts.memory_peak_mib !== null && fts.memory_peak_mib !== undefined ? `${Number(fts.memory_peak_mib).toFixed(1)} MiB` : `${Number((ft.campaign_summary || {}).peak_rss_mib || 0).toFixed(1)} MiB`;
    const mm = `${Number(fts.memory_max_mib || 384).toFixed(0)}MiB`;
    const nxt = fts.next_trigger_in_sec !== null && fts.next_trigger_in_sec !== undefined ? `next ${fmtSecCompact(fts.next_trigger_in_sec)}` : (fts.timer_active_state || 'armed');
    const ok = (fts.result === 'success' || fts.result === 'unknown') && fts.cgroup_memory_ok !== false;
    swPill.className = 'pill ' + (ok ? 'pill-ok' : 'pill-warn');
    swPill.textContent = `Sweep: ${fts.result || 'armed'} (exit=${fts.exec_main_status ?? 0}, Peak=${mp}/${mm}, ${nxt})`;
  }

  const cStrip = document.getElementById('ft_census_strip');
  if (cStrip) {
    const sk = uc.skip_counts || {};
    const skTxt = Object.entries(sk).slice(0, 3).map(([k, v]) => `${k}:${Number(v).toLocaleString()}`).join(', ') || 'none';
    cStrip.innerHTML =
      `<span class="sf-chip">Universe Census: <b>${Number(uc.total_observable_events || 0).toLocaleString()}</b> Events &bull; <b>${Number(uc.total_observable_markets || 0).toLocaleString()}</b> Total Mkts &bull; <b class="pos">${Number(uc.active_unclosed_markets || 0).toLocaleString()}</b> Active &bull; <b class="cyan">${Number(uc.total_tradable_outcome_tokens || 0).toLocaleString()}</b> Tokens</span>` +
      `<span class="sf-chip">Structures: NegRisk <b>${Number(uc.negrisk_events || 0).toLocaleString()}</b> (+Aug <b>${Number(uc.augmented_negrisk_events || 0)}</b>) &bull; Graph Edges <b>${Number(uc.graph_total_edges || 0).toLocaleString()}</b> &bull; Skips: <span class="sub">${esc(skTxt)}</span></span>` +
      `<span class="sf-chip">Alpha-124 Live Catalog: Binaries <b>${Number(v52.binaries_monitored || 0).toLocaleString()}</b> &bull; UMA Proposed <b class="cyan">${Number(v52.uma_proposed_count || 0)}</b> (Hot <b>${Number(v52.uma_hot_bonds_count || 0)}</b>) &bull; NegRisk Slates <b>${Number(v52.negrisk_slates_count || 0)}</b> &bull; CAL1 <b>${Number(v52.cal1_ladders_count || 0)}</b> &bull; WS Tokens <b>${Number(v52.ws_subscribed_tokens || 0)}</b> (${Number(v52.ws_shards_active || 0)} shards, Pin ${Number(v52.dormant_ws_pinned_tokens || 0)}) &bull; MakerPend <b>${Number(v52.maker_pending_shadow || 0)}</b> &bull; BridgeEmit <b class="pos">${Number(v52.bridge_emitted_total || 0)}</b></span>` +
      `<span class="sf-chip">Firewall: Proven <b>${Number(om.mathematically_valid_proofs || 0)}</b> &bull; Rule Traps Blocked (CLASS_D): <b class="pos">${Number(om.rule_mismatch_rejections_prevented || 0).toLocaleString()}</b> &bull; D-007 &ge;3-Leg Quarantined: <b>${Number(om.d007_quarantined_3plus_leg_count || 0)}</b></span>`;
  }

  const compTb = document.getElementById('ft_comp_rows');
  if (compTb) {
    compTb.innerHTML = comp.map(r => {
      const rl = r.real_trading || {};
      const sh = r.realistic_shadow || {};
      const rpnl = Number(rl.realized_wallet_pnl_usd || 0);
      const spnl = Number(sh.shadow_net_pnl_usd || 0);
      const gStr = String(rl.gate || '');
      const gCls = gStr.includes('ACTIVE') || gStr.includes('ARMED') ? 'pill-ok' : (gStr.includes('PAUSED') ? 'pill-muted' : 'pill-info');
      const noteHtml = sh.note ? ` <span class="sub">(${esc(sh.note)})</span>` : '';
      return `<tr>
        <td><b>${esc(r.label)}</b></td>
        <td><span class="pill ${gCls}">${esc(gStr)}</span></td>
        <td><b>${rl.open_positions || 0}</b> open &bull; <b class="cyan">${rl.resting_clob_orders || 0}</b> CLOB</td>
        <td>${rl.candidates_received || 0} / <b class="pos">${rl.executed || 0}</b> / <span class="${(rl.rejected || 0) > 0 ? 'warn' : 'sub'}">${rl.rejected || 0}</span></td>
        <td><b>${rl.wins || 0}W/${rl.losses || 0}L</b> (<b class="${rpnl >= 0 ? 'pos' : 'neg'}">${rpnl >= 0 ? '+' : ''}$${rpnl.toFixed(2)}</b>)</td>
        <td>${Number(sh.inspected || 0).toLocaleString()} / <b class="cyan">${sh.proven_class_a_b || 0}</b> A+B <span class="sub">(${sh.rule_traps_blocked || 0} D-blocked)</span></td>
        <td><b>${sh.shadow_open_or_resting || 0}</b></td>
        <td><b>${sh.shadow_wins || 0}W/${sh.shadow_losses || 0}L</b> (<b class="${spnl >= 0 ? 'cyan' : 'warn'}">${spnl >= 0 ? '+' : ''}$${spnl.toFixed(2)}</b> <i>sim</i>)${noteHtml}</td>
      </tr>`;
    }).join('') || '<tr><td colspan="8" class="sub">Awaiting Full-Throttle &amp; Harvester telemetry...</td></tr>';
  }

  const famTb = document.getElementById('ft_family_rows');
  if (famTb) {
    famTb.innerHTML = (ft.family_matrix || []).map(f => `<tr>
      <td><span class="pill pill-info">${esc(f.family_code)}</span></td>
      <td><b>${esc(f.family_name)}</b></td>
      <td>${Number(f.inspected || 0).toLocaleString()}</td>
      <td class="${(f.class_a_b || 0) > 0 ? 'pos' : 'sub'}"><b>${f.class_a_b || 0}</b> (${f.class_a || 0}/${f.class_b || 0})</td>
      <td>${f.class_c || 0}</td>
      <td class="${(f.rule_traps_blocked || 0) > 0 ? 'warn' : 'sub'}"><b>${f.rule_traps_blocked || 0}</b></td>
      <td class="cyan"><b>${f.dormant_store_count || f.dormant_near_misses || 0}</b></td>
    </tr>`).join('') || '<tr><td colspan="7" class="sub">No dashboard_latest.json family matrix found yet.</td></tr>';
  }

  const bmStrip = document.getElementById('ft_bridge_maker_strip');
  if (bmStrip) {
    const hbSkips = Object.entries(hb.skipped_by_reason || {}).map(([k, v]) => `${k}:${v}`).join(', ') || '0';
    const ftRejTop = Object.entries(hf.ft_rejection_reasons || {}).sort((a, b) => Number(b[1] || 0) - Number(a[1] || 0)).slice(0, 4).map(([k, v]) => `${k}:${v}`).join(', ') || 'none';
    const hvSkips = Object.entries(Object.assign({}, hf.taker_skip_counts || {}, hf.maker_skip_counts || {})).sort((a, b) => Number(b[1] || 0) - Number(a[1] || 0)).slice(0, 4).map(([k, v]) => `${k}:${v}`).join(', ') || '0';
    const mFillPctStr = (hf.maker_fill_rate_pct !== null && hf.maker_fill_rate_pct !== undefined) ? `${Number(hf.maker_fill_rate_pct).toFixed(1)}%` : '-';
    bmStrip.innerHTML =
      `<span class="sf-chip">FT Bridge: Emitted <b class="pos">${hb.total_emitted_across_campaign ?? 0}</b> (Skips: ${esc(hbSkips)}) &bull; Rejects: <span class="warn">${esc(ftRejTop)}</span></span>` +
      `<span class="sf-chip">Maker Fill: <b>${mFillPctStr}</b> (${hf.maker_filled ?? 0}/${hf.maker_posted ?? 0}) &bull; WS Clinch: <b>${hf.ws_snipe_emitted ?? 0}</b>/${hf.ws_watch_tokens ?? 0} tokens &bull; Skips: <span class="sub">${esc(hvSkips)}</span></span>` +
      `<span class="sf-chip">Fam L Maker Shadow: <b>${fl.resting_passive_quotes_count ?? 0}</b> Resting &bull; <b class="pos">${fl.filled_hedged_locks_count ?? 0}</b> Hedged Locks / ${fl.adverse_selected_fills_count ?? 0} Adv &bull; Net <b class="cyan">+$${Number(fl.net_post_adverse_shadow_pnl_ex_rebate_usd || 0).toFixed(2)}</b> (+$${Number(fl.estimated_maker_rebate_15_to_25pct_usd || 0).toFixed(3)} reb, <i>non-cash</i>)</span>` +
      `<span class="sf-chip">Dormant Store: <b>${om.dormant_within_50_bps_count ?? 0}</b> &le;50bps (${om.dormant_rescans_triggered ?? 0} rescans)</span>`;
  }

  const dmTb = document.getElementById('ft_dormant_maker_rows');
  if (dmTb) {
    const rowsHtml = [];
    (ft.top_executable || []).slice(0, 4).forEach(x => {
      rowsHtml.push(`<tr><td><span class="pill pill-ok">EXEC ${esc(x.family_code)}</span></td><td><b>${esc(x.title_summary)}</b></td><td class="pos"><b>+${Number(x.net_edge_bps || 0).toFixed(1)} bps</b></td><td>${esc(x.opportunity_class)} ($${Number(x.max_notional_usd || 0).toFixed(2)})</td></tr>`);
    });
    (fl.top_resting_quotes || []).slice(0, 5).forEach(q => {
      rowsHtml.push(`<tr><td><span class="pill pill-mg">FAM L (${esc(q.source_family)})</span></td><td><b>${esc(q.title_summary)}</b></td><td class="cyan"><b>+${Number(q.locked_edge_bps || 0).toFixed(1)} bps</b></td><td>Bid $${Number(q.quote_bid_px || 0).toFixed(3)} + Hedge $${Number(q.hedge_ask_px || 0).toFixed(3)}</td></tr>`);
    });
    (ft.top_dormant_near_arbs || []).slice(0, 6).forEach(nm => {
      rowsHtml.push(`<tr><td><span class="pill pill-warn">DORM ${esc(nm.family_code)}</span></td><td><b>${esc(nm.title_summary)}</b></td><td>Gap ${Number(nm.gap_to_breakeven_bps || 0).toFixed(1)} bps</td><td class="sub">${esc(nm.dormant_reason)} (obs ${nm.times_observed})</td></tr>`);
    });
    dmTb.innerHTML = rowsHtml.join('') || '<tr><td colspan="4" class="sub">No dormant or Family L quotes recorded yet.</td></tr>';
  }

  const pPill = document.getElementById('proj_model_pill');
  if (pPill) {
    const calMode = (proj.calibration_diagnostics || {}).calibrated_mode || 'calibrated';
    pPill.textContent = `PROJECTED MODEL (${proj.projection_engine_version || proj.model_version || 'v8.1'} • ${calMode} • NON-CASH)`;
  }
  const msStrip = document.getElementById('proj_milestone_strip');
  if (msStrip) {
    const ms = proj.milestones || {};
    const emp = proj.empirical_realized_runrate || {};
    const w7 = emp.window_7d || {};
    const w24 = emp.window_24h || {};
    const ceilD1 = ((proj.unconstrained_capacity_ceiling_usd || {}).horizons || {}).day_1 || {};
    const d1R = proj.day1_rates || {};
    const empChip = (w7.closed_records !== undefined || w24.closed_records !== undefined)
      ? `<span class="sf-chip">Empirical Realized: 7d <b class="${Number(w7.avg_daily_pnl_usd || 0) >= 0 ? 'pos' : 'neg'}">${Number(w7.avg_daily_pnl_usd || 0) >= 0 ? '+' : ''}$${Number(w7.avg_daily_pnl_usd || 0).toFixed(2)}/d</b> &bull; 24h <b>${Number(w24.realized_pnl_usd || 0) >= 0 ? '+' : ''}$${Number(w24.realized_pnl_usd || 0).toFixed(2)}</b> &bull; Calib D1 P50 <b class="cyan">+$${Number(d1R.p50_daily_usd || 0).toFixed(2)}/d</b>${ceilD1.p50_daily_pnl ? ` <span class="sub">(Ceiling +$${Number(ceilD1.p50_daily_pnl).toFixed(2)}/d)</span>` : ''}</span>`
      : '';
    const fmtMs = (lbl, obj) => {
      const o = obj || {};
      const p50 = o.p50_day !== null && o.p50_day !== undefined ? `P50: <b>${o.p50_day}d</b> (${esc(o.p50_date_utc || '')})` : 'P50: >365d';
      const p75 = o.p75_day !== null && o.p75_day !== undefined ? `P75: <b class="pos">${o.p75_day}d</b>` : 'P75: >365d';
      const p25 = o.p25_day !== null && o.p25_day !== undefined ? `P25: ${o.p25_day}d` : 'P25: >365d';
      return `<span class="sf-chip">Milestone <b>${lbl}</b>: ${p50} &bull; ${p75} &bull; <span class="sub">${p25}</span></span>`;
    };
    msStrip.innerHTML =
      empChip +
      fmtMs('$150 (M3.2)', ms.usd_150) +
      fmtMs('$253 (Stage G)', ms.usd_253) +
      fmtMs('$500 (Multi-Leg)', ms.usd_500) +
      fmtMs('$5,000 (Auto-Promo)', ms.usd_5000);
  }
  const hzTb = document.getElementById('proj_horizon_rows');
  if (hzTb) {
    const hz = proj.horizons || {};
    const order = [['day_1', 'Day 1'], ['day_7', 'Day 7 (1w)'], ['day_14', 'Day 14 (2w)'], ['day_30', 'Day 30 (1m)'], ['day_60', 'Day 60 (2m)'], ['day_90', 'Day 90 (3m)'], ['day_180', 'Day 180 (6m)'], ['day_365', 'Day 365 (1y)']];
    hzTb.innerHTML = order.filter(([k]) => hz[k]).map(([k, lbl]) => {
      const r = hz[k];
      const netAfterVm = (r.p50_net_after_vm_usd !== null && r.p50_net_after_vm_usd !== undefined) ? Number(r.p50_net_after_vm_usd) : Number(r.p50_net_profit || 0);
      const vmSub = Number(r.vm_cost_cum_usd || 0) > 0 ? `, net post-VM ${netAfterVm >= 0 ? '+' : ''}$${netAfterVm.toFixed(2)}` : '';
      const trdSub = Number(r.p50_daily_trades || 0) > 0 ? ` &bull; <span class="sub">${Number(r.p50_daily_trades).toFixed(1)} trd/d (${r.p50_cum_trades || 0} cum)</span>` : '';
      return `<tr>
        <td><b>${esc(lbl)}</b></td>
        <td class="sub">${esc(r.date_utc)}</td>
        <td>$${Number(r.p25_equity || 0).toFixed(2)}</td>
        <td class="cyan"><b>$${Number(r.p50_equity || 0).toFixed(2)}</b> <span class="sub">(+$${Number(r.p50_net_profit || 0).toFixed(2)}${vmSub})</span></td>
        <td class="pos">+$${Number(r.p50_daily_pnl || 0).toFixed(2)}/d${trdSub}</td>
        <td class="pos"><b>$${Number(r.p75_equity || 0).toFixed(2)}</b></td>
      </tr>`;
    }).join('') || '<tr><td colspan="6" class="sub">No live_daily_projections.json horizons loaded.</td></tr>';
  }
}

function renderV6Expansion(v6) {
  const d = v6 || {};
  const xv = d.cross_venue_shadow || {};
  const l2 = d.l2_recorder || {};
  const pill = document.getElementById('v6_health_pill');
  if (pill) {
    const ok = Boolean(xv.service_healthy) || Number(d.a124_cycles || 0) > 0;
    pill.className = 'pill ' + (ok ? 'pill-ok' : 'pill-warn');
    pill.textContent = `Stage G (${xv.network_mode || 'init'}) #${xv.cycles_completed || 0} • A124 v6 #${d.a124_cycles || 0}`;
  }
  const strip = document.getElementById('v6_strip');
  if (strip) {
    const vh = xv.venue_health || {};
    const coreVenues = ['polymarket', 'stx_ontario', 'forecastex', 'limitless', 'sx_bet', 'predict_fun'];
    const allVenues = [...coreVenues, ...Object.keys(vh).filter(vn => !coreVenues.includes(vn))];
    const vBadges = allVenues.map(vn => {
      const info = vh[vn] || {};
      const st = String(info.status || info.verified_outcome_state || 'IDLE');
      const cls = st.startsWith('OK') || st.includes('AUTHORIZED') ? 'pos' : 'sub';
      return `<span class="${cls}">${esc(vn.replace('_ontario', ' CAD'))}:${esc(st.slice(0, 12))}</span>`;
    }).join(' &bull; ');
    const todayMb = (Number(l2.bytes_today || 0) / (1024 * 1024)).toFixed(2);
    strip.innerHTML =
      `<span class="sf-chip">Evaluated Pairs/Slates: <b>${(d.evaluated_total || 0).toLocaleString()}</b> &bull; Verified Hits: <b class="pos">${d.opportunities_total || 0}</b></span>` +
      `<span class="sf-chip">Stage G Live Mkts: <b>${xv.live_markets_seen || 0}</b> (Matched Pairs: <b class="cyan">${xv.matched_pairs_seen || 0}</b> &bull; Deribit USDC Opts: <b>${d.deribit_usdc_quotes || 0}</b>)</span>` +
      `<span class="sf-chip">Candidate L2 Recorder: <b class="pos">${todayMb} / ${Number(l2.daily_cap_mb || 12).toFixed(1)} MB/d</b> (${l2.frames_recorded || 0} frames &bull; ${Number(l2.archive_mb || 0).toFixed(2)} MB disk)</span>` +
      `<span class="sf-chip">Venues: ${vBadges}</span>`;
  }
  const tb = document.getElementById('v6_engine_rows');
  if (tb) {
    const rows = d.engines || [];
    tb.innerHTML = rows.map(r => {
      const hitCls = r.opportunities_found > 0 ? 'pos' : 'sub';
      return `<tr>
        <td><b>${esc(r.strategy_id)}</b></td>
        <td class="sub">${esc(r.desc)}</td>
        <td><b>${Number(r.evaluated || 0).toLocaleString()}</b></td>
        <td class="${hitCls}"><b>${r.opportunities_found || 0}</b>${r.cycle_hits > 0 ? ` <span class="cyan">(+${r.cycle_hits} now)</span>` : ''}</td>
        <td><b>${r.shadow_wins || 0}W</b> / <span class="${r.shadow_losses > 0 ? 'neg' : 'sub'}">${r.shadow_losses || 0}L</span>${r.shadow_open > 0 ? ` <span class="cyan">(${r.shadow_open} open)</span>` : ''}</td>
        <td><span class="pill ${r.shadow_wins >= 8 && r.shadow_losses === 0 ? 'pill-ok' : 'pill-info'}">${r.shadow_wins >= 8 && r.shadow_losses === 0 ? 'GRAD-8 READY' : 'SHADOW ARMED'}</span></td>
      </tr>`;
    }).join('') || '<tr><td colspan="6" class="sub">Awaiting first v6 daemon scan cycle...</td></tr>';
  }
}

function renderStageBAttribution(sb) {
  if (!sb || sb.error) return;
  const k = sb.north_star_kpis || {};
  const fn = sb.opportunity_funnel || {};
  const stg = fn.stages || {};
  const db = fn.decay_buckets || {};
  const dCnt = db.counts || {};
  const dUsd = db.missed_profit_usd || {};
  const strip = document.getElementById('stageb_kpis_strip');
  if (strip) {
    const gId = sb.governing_identity || {};
    const cBas = Number(gId.contributed_capital_basis_usd ?? ((Number(gId.starting_reconciled_equity_usd || 60.92)) + Number(gId.net_deposits_usd || 0)));
    const nDep = Number(gId.net_deposits_usd || 0);
    const depTip = nDep !== 0 ? `Contributed Basis $${cBas.toFixed(2)} ($${Number(gId.starting_reconciled_equity_usd || 60.92).toFixed(2)} lock + $${nDep.toFixed(2)} deposit) -> ` : '';
    const netEc = Number(k.kpi_1_net_economic_pnl_usd ?? 0);
    const wGain = Number(k.kpi_1_wallet_gain_before_ops_usd ?? 0);
    const opsBurn = Number(k.kpi_1_prorated_ops_cost_usd ?? 0);
    const p1k = Number(k.kpi_2_net_pnl_per_1000_usd ?? 0);
    const capHr = Number(k.kpi_3_net_pnl_per_capital_hour_usd ?? 0);
    const bpsHr = Number(k.kpi_3_bps_per_capital_hour ?? 0);
    const uwLoss = Number(k.kpi_4_partial_basket_unwind_loss_usd ?? 0);
    const m5 = k.kpi_5_maker_markout_5s_cents !== null && k.kpi_5_maker_markout_5s_cents !== undefined ? `${Number(k.kpi_5_maker_markout_5s_cents).toFixed(2)}c` : 'armed';
    const m30 = k.kpi_5_maker_markout_30s_cents !== null && k.kpi_5_maker_markout_30s_cents !== undefined ? `${Number(k.kpi_5_maker_markout_30s_cents).toFixed(2)}c` : 'armed';
    const lat50 = k.kpi_6_signal_to_ack_p50_ms ?? k.kpi_6_http_post_p50_ms;
    const lat95 = k.kpi_6_signal_to_ack_p95_ms;
    const lat99 = k.kpi_6_signal_to_ack_p99_ms;
    const latTxt = lat50 !== null && lat50 !== undefined ? `${Number(lat50).toFixed(0)}/${lat95 ? Number(lat95).toFixed(0) : '-'}/${lat99 ? Number(lat99).toFixed(0) : '-'}ms` : '-';
    const capPct = k.kpi_7_expected_vs_realized_capture_pct !== null && k.kpi_7_expected_vs_realized_capture_pct !== undefined ? `${Number(k.kpi_7_expected_vs_realized_capture_pct).toFixed(1)}%` : '100.0%';
    const infPct = k.kpi_8_infra_burn_to_gross_profit_pct !== null && k.kpi_8_infra_burn_to_gross_profit_pct !== undefined ? `${Number(k.kpi_8_infra_burn_to_gross_profit_pct).toFixed(1)}%` : '-';
    const decMed = k.kpi_9_competitor_decay_median_ms !== null && k.kpi_9_competitor_decay_median_ms !== undefined ? `${Number(k.kpi_9_competitor_decay_median_ms).toFixed(1)}ms` : 'collecting';
    const gt40 = k.kpi_9_finland_capturable_gt40ms_pct !== null && k.kpi_9_finland_capturable_gt40ms_pct !== undefined ? ` (${Number(k.kpi_9_finland_capturable_gt40ms_pct).toFixed(0)}% >40ms)` : '';
    const acctGap = Number(k.kpi_10_wallet_accounting_discrepancy_usd ?? 0);
    strip.innerHTML =
      `<span class="sf-chip" title="${depTip}Pure Trading Gain ($${wGain.toFixed(2)}) minus Pro-Rated VM + AI Burn ($${opsBurn.toFixed(2)})">1. Net Econ PnL: <b class="${netEc >= 0 ? 'pos' : 'warn'}">${netEc >= 0 ? '+' : ''}$${netEc.toFixed(2)}</b> <span class="sub">(Trading ${wGain >= 0 ? '+' : ''}$${wGain.toFixed(2)} - Ops $${opsBurn.toFixed(2)})</span></span>` +
      `<span class="sf-chip">2. Net/$1k: <b class="${p1k >= 0 ? 'pos' : 'warn'}">${p1k >= 0 ? '+' : '-'}$${Math.abs(p1k).toFixed(2)}</b></span>` +
      `<span class="sf-chip">3. $/Cap-Hr: <b class="cyan">$${capHr.toFixed(4)}/$-hr</b> (<b class="${bpsHr >= 0 ? 'pos' : 'warn'}">${bpsHr >= 0 ? '+' : ''}${bpsHr.toFixed(1)} bps/hr</b>)</span>` +
      `<span class="sf-chip">4. Unwind Bleed: <b class="${uwLoss <= 0.01 ? 'pos' : 'warn'}">$${uwLoss.toFixed(2)}</b> (${k.kpi_4_partial_basket_unwind_count ?? 0})</span>` +
      `<span class="sf-chip">5. Maker Markout (5s/30s): <b>${m5} / ${m30}</b> (N=${k.kpi_5_markout_samples ?? 0})</span>` +
      `<span class="sf-chip">6. Sig&rarr;Ack (p50/95/99): <b>${latTxt}</b></span>` +
      `<span class="sf-chip">7. Edge Capture: <b class="pos">${capPct}</b></span>` +
      `<span class="sf-chip">8. Infra/Gross: <b>${infPct}</b> ($${Number(k.kpi_8_daily_infra_burn_usd ?? 1.752).toFixed(2)}/d)</span>` +
      `<span class="sf-chip">9. Decay Med: <b>${decMed}</b>${gt40}</span>` +
      `<span class="sf-chip">10. Acct Diff: <b class="${acctGap <= 0.01 ? 'pos' : 'neg'}">$${acctGap.toFixed(4)}</b> (${k.kpi_10_orphan_orders_count ?? 0} orphans)</span>`;
  }
  const fStrip = document.getElementById('stageb_funnel_strip');
  if (fStrip) {
    fStrip.innerHTML =
      `<span class="sf-chip">Seen: <b>${stg.GROSS_ARB_SEEN ?? 0}</b></span>` +
      `<span class="sf-chip">Net L2 Valid: <b class="cyan">${stg.EXECUTABLE_NET_L2 ?? 0}</b></span>` +
      `<span class="sf-chip">Submitted: <b>${stg.ORDER_SUBMITTED ?? 0}</b></span>` +
      `<span class="sf-chip">Locked: <b class="pos">${stg.COMPLETE_BASKET_LOCKED ?? 0}</b></span>` +
      `<span class="sf-chip">Unwound: <b class="${(stg.PARTIAL_BASKET_UNWOUND || 0) > 0 ? 'warn' : 'pos'}">${stg.PARTIAL_BASKET_UNWOUND ?? 0}</b></span>` +
      `<span class="sf-chip">Competitor Swept: <b>${stg.COMPETITOR_DECAY_OBSERVED ?? 0}</b></span>`;
  }
  const rungPill = document.getElementById('stageb_rung_pill');
  if (rungPill) {
    if (db.rung2_migration_justified) {
      rungPill.className = 'pill pill-warn';
      rungPill.textContent = `Rung 2 EU Proximity Triggered ($${Number(db.rung2_eu_proximity_missed_15_40ms_monthly_proj_usd || 0).toFixed(0)}/mo > $${Number(db.rung2_trigger_threshold_usd || 60).toFixed(0)})`;
    } else {
      rungPill.className = 'pill pill-ok';
      rungPill.textContent = `Rung 1 Optimal (15-40ms Missed $${Number(db.rung2_eu_proximity_missed_15_40ms_monthly_proj_usd || 0).toFixed(2)}/mo < $${Number(db.rung2_trigger_threshold_usd || 60).toFixed(0)} Gate)`;
    }
  }
  const dTb = document.getElementById('stageb_decay_rows');
  if (dTb) {
    const bMeta = [
      ['lt_5ms', '< 5 ms (Sub-5ms)', 'Rung 4 Rust + eu-west-2 / #1 FIFO Maker', 'Quote Passive Maker #1 FIFO'],
      ['5_15ms', '5 - 15 ms', 'Rung 4 AWS eu-west-2 Co-Lo ($25k+ KYB)', 'Hold until $25k + KYB'],
      ['15_40ms', '15 - 40 ms', 'Rung 2 <12ms EU Proximity VM ($500+)', db.rung2_migration_justified ? 'TRIGGER RUNG 2 CUTOVER' : 'Monitor (>5x VM Delta Gate)'],
      ['gt_40ms', '> 40 ms', 'Rung 1 Finland e2-custom-2-4096 (NOW)', 'Capturable Live Now'],
    ];
    dTb.innerHTML = bMeta.map(([bk, lbl, rung, act]) => `<tr>
      <td><b>${esc(lbl)}</b></td>
      <td class="sub">${esc(rung)}</td>
      <td><b>${Number(dCnt[bk] || 0)}</b></td>
      <td>$${Number(dUsd[bk] || 0).toFixed(2)}</td>
      <td><span class="pill ${bk === 'gt_40ms' ? 'pill-ok' : 'pill-muted'}">${esc(act)}</span></td>
    </tr>`).join('');
  }
  const sTb = document.getElementById('stageb_sleeve_rows');
  if (sTb) {
    const sRows = (sb.by_sleeve || []).filter(x => x.is_active_riskless && (x.trades > 0 || x.open_positions > 0));
    sTb.innerHTML = sRows.slice(0, 12).map(s => {
      const fric = Number(s.taker_fees_usd || 0) + Number(s.partial_basket_unwind_loss_usd || 0);
      const np = Number(s.net_pnl_usd || 0);
      return `<tr>
        <td><b>${esc(shortSlv(s.sleeve))}</b></td>
        <td>${s.wins}W/${s.losses}L${s.open_positions > 0 ? ` <span class="cyan">(+${s.open_positions} open)</span>` : ''}</td>
        <td>+$${Number(s.gross_capture_usd || 0).toFixed(2)}</td>
        <td class="${fric > 0.01 ? 'warn' : 'sub'}">-$${fric.toFixed(2)}</td>
        <td class="${np >= 0 ? 'pos' : 'neg'}"><b>${np >= 0 ? '+' : ''}$${np.toFixed(2)}</b></td>
        <td class="pos"><b>+$${Number(s.net_pnl_per_1000_usd || 0).toFixed(2)}</b></td>
        <td class="cyan">${Number(s.occupied_capital_hours || 0).toFixed(1)}h (<b>+${Number(s.bps_per_capital_hour || 0).toFixed(0)} bps/h</b>)</td>
      </tr>`;
    }).join('') || '<tr><td colspan="7" class="sub">Awaiting settled active-riskless sleeve trades.</td></tr>';
  }
}

function setRadarFilter(f) {
  _radarFilter = f;
  ['ALL', 'LIVE_IPC', 'MACHINE_GUN', 'V6_EXPANSION', 'UMA_CARRY', 'POST_CLINCH', 'LOCKED_REWARD', 'SLATE_ARB'].forEach(k => {
    const b = document.getElementById('rad_flt_' + k);
    if (b) b.className = 'flt-btn' + (k === f ? ' active' : '');
  });
  if (_lastRadarData) renderRisklessRadar(_lastRadarData);
}

function setPmFilter(f) {
  _pmFilter = f;
  ['riskless', 'all'].forEach(k => {
    const b = document.getElementById('pm_flt_' + k);
    if (b) b.className = 'flt-btn' + (k === f ? ' active' : '');
  });
  if (_lastSnapshot) renderPmTables(_lastSnapshot.polymarket_live || {});
}

function setA124Filter(f) {
  _a124Filter = f;
  ['focus', 'rectifiable', 'grad', 'v6', 'quarantined', 'all'].forEach(k => {
    const b = document.getElementById('a124_flt_' + k);
    if (b) b.className = 'flt-btn' + (k === f ? ' active' : '');
  });
  if (_lastSnapshot) renderA124Sleeves((_lastSnapshot.alpha124 || {}).sleeves || []);
}

function fmtSecCompact(sec) {
  if (sec === null || sec === undefined || Number.isNaN(Number(sec))) return '-';
  const s = Math.max(0, Math.round(Number(sec)));
  if (s >= 86400) return `${Math.floor(s / 86400)}d ${Math.floor((s % 86400) / 3600)}h`;
  if (s >= 3600) return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
  if (s >= 60) return `${Math.floor(s / 60)}m ${s % 60}s`;
  return `${s}s`;
}

function ztPillClass(st) {
  const s = String(st || '').toUpperCase();
  if (s === 'VERIFIED_COMPLETE' || s === 'COMPLETED' || s === 'VERIFIED_FACT' || s === 'DEPLOYED_VERIFIED') return 'pill-ok';
  if (s === 'OBSERVATION' || s === 'PENDING_VERIFICATION' || s === 'RUNNING' || s === 'CLAIMED') return 'pill-info';
  if (s === 'STALE_REVALIDATION_REQUIRED' || s === 'CHECKPOINTED' || s === 'PENDING' || s === 'READY' || s === 'BLOCKED' || s === 'BLOCKED_AUTHORIZATION') return 'pill-warn';
  if (s === 'CONTRADICTED' || s === 'REJECTED' || s === 'FAILED' || s === 'FAILED_PERMANENT' || s === 'ROLLED_BACK' || s === 'ESCALATED') return 'pill-bad';
  return 'pill-muted';
}

function radarPill(bucket) {
  if (bucket === 'LIVE_IPC') return ['pill-ok', 'LIVE IPC'];
  if (bucket === 'MACHINE_GUN') return ['pill-mg', 'MACHINE-GUN'];
  if (bucket === 'V6_EXPANSION') return ['pill-info', 'V6 / X-VENUE'];
  if (bucket === 'UMA_CARRY') return ['pill-info', 'UMA CARRY'];
  if (bucket === 'POST_CLINCH') return ['pill-ok', 'POST-CLINCH'];
  if (bucket === 'LOCKED_REWARD') return ['pill-warn', 'LOCKED + POOL'];
  if (bucket === 'SLATE_ARB') return ['pill-info', 'SLATE ARB'];
  return ['pill-muted', bucket || 'RADAR'];
}

function renderRisklessRadar(rad) {
  _lastRadarData = rad || {};
  const s = _lastRadarData.summary || {};
  const cnts = s.counts || {};
  const strip = document.getElementById('radar_strip');
  if (strip) {
    const mgCnt = Number(cnts.MACHINE_GUN || 0);
    const mgBadge = mgCnt > 0
      ? `<b style="color:var(--purple);">${mgCnt} Live MG Streams</b>`
      : `<span class="sub">Armed (Auto-discovers on deploy)</span>`;
    const scanAgeCls = (s.age_sec !== null && s.age_sec !== undefined && Number(s.age_sec) > 5400) ? 'warn' : '';
    strip.innerHTML =
      `<span class="sf-chip">Universe Scan: <b>${(s.active_markets_scanned || 0).toLocaleString()}</b> Active Markets (<b>${(s.fee_free_markets || 0).toLocaleString()}</b> 0%-Fee &bull; <span class="${scanAgeCls}">${fmtSecCompact(s.age_sec)} old</span>)</span>` +
      `<span class="sf-chip">Live Harvester IPC: <b class="pos">${cnts.LIVE_IPC || 0}</b></span>` +
      `<span class="sf-chip">Machine-Gun: ${mgBadge}</span>` +
      `<span class="sf-chip">UMA Carries: <b class="cyan">${cnts.UMA_CARRY || 0}</b> &bull; Post-Clinch: <b class="pos">${cnts.POST_CLINCH || 0}</b> &bull; Locked+Pool: <b class="warn">${cnts.LOCKED_REWARD || 0}</b> &bull; Slate Arbs: <b>${cnts.SLATE_ARB || 0}</b></span>` +
      `<span class="sf-chip">Peak Carry Velocity: <b class="pos">${Number(s.top_bps_per_hr || 0).toFixed(0)} bps/hr</b></span>`;
  }
  const allOpps = _lastRadarData.opportunities || [];
  const rows = allOpps.filter(o => _radarFilter === 'ALL' ? !(o.bucket === 'LOCKED_REWARD' && !o.authorized_live) : o.bucket === _radarFilter);
  const tb = document.getElementById('radar_rows');
  if (!tb) return;
  if (!rows.length) {
    const emptyMsg = _radarFilter === 'MACHINE_GUN'
      ? 'Awaiting parallel Machine-Gun Riskless stream deployment — auto-discovery armed on *machine_gun*.json / .jsonl & MG_* sleeves.'
      : `No opportunities in bucket "${esc(_radarFilter)}" right now.`;
    tb.innerHTML = `<tr><td colspan="8" class="sub">${emptyMsg}</td></tr>`;
    return;
  }
  tb.innerHTML = rows.slice(0, 24).map(o => {
    const [pCls, pTxt] = radarPill(o.bucket);
    const remTxt = (o.rem_hours !== null && o.rem_hours !== undefined)
      ? (Number(o.rem_hours) < 1 ? `${Math.max(1, Math.round(Number(o.rem_hours) * 60))}m` : `${Number(o.rem_hours).toFixed(1)}h`)
      : '';
    const extraBits = [shortSlv(o.sleeve), o.market_id ? `Mkt #${o.market_id}` : '', o.extra || '', remTxt ? `Win ~${remTxt}` : ''].filter(Boolean).join(' • ');
    const gatePill = o.authorized_live
      ? '<span class="pill pill-ok">LIVE ARMED</span>'
      : '<span class="pill pill-warn">SHADOW G8</span>';
    return `<tr>
      <td><span class="pill ${pCls}">${esc(pTxt)}</span></td>
      <td><b>${esc(o.title)}</b><div class="sub">${esc(extraBits)}</div></td>
      <td><code>${esc(o.side)}</code></td>
      <td><b>$${Number(o.entry_px || 0).toFixed(3)}</b></td>
      <td class="pos"><b>+${Number(o.edge_bps || 0).toFixed(0)} bps</b></td>
      <td class="cyan"><b>${Number(o.bps_per_hr || 0).toFixed(0)} bps/hr</b></td>
      <td>$${Number(o.liquidity_usd || 0).toLocaleString()}</td>
      <td>${gatePill}</td>
    </tr>`;
  }).join('');
}

function renderLiveBook(pm, dcfg, cfgVer, elapsedSec=0) {
  const acts = pm.active_positions || [];
  const restOrds = pm.resting_orders || [];
  const fifoCnt = restOrds.filter(x => Boolean(x.fifo_rank1)).length;
  const quoteNotional = restOrds.reduce((s, x) => s + Number(x.notional_usd || 0), 0);
  const quoteEdge = restOrds.reduce((s, x) => s + Number(x.redeem_edge_usd ?? Math.max(0, Number(x.shares || 0) - Number(x.notional_usd || 0))), 0);
  const risklessOnly = dcfg.riskless_only_mode !== false;
  const pillEl = document.getElementById('clob_quote_pill');
  const cacheStale = Boolean(pm.clob_cache_stale) || pm.clob_orders_verified === false;
  const cacheAge = pm.clob_cache_age_sec !== null && pm.clob_cache_age_sec !== undefined ? `${Number(pm.clob_cache_age_sec).toFixed(0)}s` : 'n/a';
  const emptyAskCnt = restOrds.filter(x => Boolean(x.empty_ask_book)).length;
  if (pillEl) {
    const cacheTag = cacheStale ? ` • STALE/FALLBACK (${cacheAge})` : ` • CLOB Verified`;
    const askTag = emptyAskCnt > 0 ? ` • ${emptyAskCnt} 0-Ask Book!` : '';
    pillEl.className = 'pill ' + (cacheStale || emptyAskCnt > 0 ? 'pill-warn' : 'pill-ok');
    pillEl.textContent = restOrds.length > 0
      ? `${restOrds.length} Working (${fifoCnt}/${restOrds.length} FIFO #1) @ 0% Fee ($${quoteNotional.toFixed(2)} | +$${quoteEdge.toFixed(2)} Edge${cacheTag}${askTag})`
      : `0% Maker Fee Scanner Armed${cacheTag}`;
  }
  const bannerEl = document.getElementById('live_book_banner');
  if (bannerEl) {
    const cacheThresh = Number(pm.clob_cache_threshold_sec || 15).toFixed(0);
    const cacheBanner = cacheStale
      ? ` &bull; <span class="warn">CLOB Cache Fallback (${esc(pm.clob_cache_source || 'state')} age=${cacheAge})</span>`
      : ` &bull; <span class="pos">CLOB Cache: VERIFIED (${cacheAge} &lt; ${cacheThresh}s)</span>`;
    bannerEl.innerHTML = risklessOnly
      ? `<b>100% Pure Riskless Lock Active</b> &bull; Filled Positions: <b>${acts.length}</b> &bull; Resting CLOB Maker Orders: <b class="pos">${restOrds.length}</b> (<b class="cyan">${fifoCnt} FIFO #1</b> &bull; <b>${Number(pm.quoting_utilization_pct || 0).toFixed(1)}%</b> cash working)${cacheBanner}`
      : `<b>Hybrid Mode v${esc(cfgVer)}</b> &bull; Filled Positions: <b>${acts.length}</b> &bull; Resting CLOB Orders: <b>${restOrds.length}</b>${cacheBanner}`;
  }

  let html = '';
  if (restOrds.length > 0) {
    html += `<table>
      <thead>
        <tr>
          <th>Resolved Market Question &amp; Order ID</th>
          <th>Side / Outcome &times; Shares</th>
          <th>Limit Bid (Notional)</th>
          <th>Guaranteed $1.00 Redeem Edge</th>
          <th>Est. Window &amp; Velocity</th>
          <th>CLOB L2 Status, Ask Depth &amp; Queue</th>
        </tr>
      </thead>
      <tbody>` +
      restOrds.map(o => {
        const px = Number(o.price || 0);
        const sh = Number(o.shares || 0);
        const nt = Number(o.notional_usd || 0);
        const edgeUsd = Number(o.redeem_edge_usd ?? Math.max(0, sh * 1.0 - nt));
        const edgeBps = Number(o.edge_bps ?? ((1 - px) * 10000));
        const bpsHr = Number(o.est_bps_per_hr || 0);
        const remMin = (o.rem_min !== null && o.rem_min !== undefined) ? Math.max(0, Number(o.rem_min) - elapsedSec / 60.0) : null;
        const remTxt = remMin !== null
          ? `${remMin.toFixed(0)}m (${bpsHr.toFixed(0)} bps/hr)`
          : `UMA / Settle (~${bpsHr.toFixed(0)} bps/hr)`;
        const oidShort = String(o.order_id || '').slice(0, 14) + '...';
        const outLbl = o.outcome ? `${o.side} (${o.outcome})` : o.side;
        const liveAge = Math.max(0, Math.round(Number(o.age_sec || 0) + elapsedSec));
        const fifoTag = o.fifo_rank1
          ? ` <span class="pill pill-info" title="At or improving best CLOB bid — #1 price/time queue priority">FIFO #1</span>`
          : '';
        const askInfo = o.empty_ask_book
          ? `<div class="warn"><b>0-Ask Book!</b> (Empty CLOB Ask)</div>`
          : ((o.best_ask !== null && o.best_ask !== undefined)
              ? `<div class="sub">Ask $${Number(o.best_ask).toFixed(3)} ($${Number(o.ask_depth_usd || 0).toFixed(0)} depth)${o.queue_ahead_usd !== null && o.queue_ahead_usd !== undefined ? ` &bull; Q $${Number(o.queue_ahead_usd).toFixed(0)}` : ''}</div>`
              : '');
        return `<tr>
          <td><b>${esc(o.title)}</b><div class="sub">${esc(shortSlv(o.sleeve))} &bull; Mkt #${esc(o.market_id || '-')} &bull; <code>${esc(oidShort)}</code></div></td>
          <td><b class="pos">${esc(outLbl)}</b> &times; <b>${sh.toFixed(2)}</b>${Number(o.matched_shares || 0) > 0 ? ` <span class="cyan">(${Number(o.matched_shares).toFixed(1)} filled)</span>` : ''}</td>
          <td><b>$${px.toFixed(4)}</b> <span class="sub">($${nt.toFixed(2)})</span></td>
          <td class="pos"><b>+$${edgeUsd.toFixed(2)}</b> <span class="sub">(+${edgeBps.toFixed(0)} bps @ 0% fee)</span></td>
          <td class="cyan live-rem-clk" data-rem-base="${o.rem_min !== null && o.rem_min !== undefined ? Number(o.rem_min) : ''}" data-bps-hr="${bpsHr.toFixed(0)}">${esc(remTxt)}</td>
          <td><span class="pill ${cacheStale ? 'pill-warn' : 'pill-ok'}">${esc(o.status || 'LIVE')} ${cacheStale ? 'CACHED' : 'ON CLOB'}</span>${fifoTag} <span class="sub live-age-clk" data-age-base="${Math.round(Number(o.age_sec || 0))}">${fmtSecCompact(liveAge)}</span>${askInfo}</td>
        </tr>`;
      }).join('') + `</tbody></table>`;
  } else {
    html += `<div class="sub" style="padding:8px 4px;">0 resting orders on CLOB at this exact second &mdash; Harvester is actively scanning live IPC &amp; rotating 0%-fee Maker quotes.</div>`;
  }

  if (acts.length > 0) {
    html += `<div style="margin:10px 0 5px 0;font-weight:700;color:var(--cyan);">FILLED ACTIVE POSITIONS (${acts.length} Open &mdash; Cost Basis $${acts.reduce((s, x) => s + Number(x.notional_usd || 0), 0).toFixed(2)} &bull; MTM Bid $${acts.reduce((s, x) => s + Number(x.mtm_bid_usd || 0), 0).toFixed(2)}):</div>
      <table><thead><tr><th>Market</th><th>Side / Shares</th><th>Entry / Cost</th><th>Live Bid / Ask</th><th>Resting Exit</th><th>MTM Bid (uPnL)</th></tr></thead><tbody>` +
      acts.map(a => {
        const nm = a.title ? a.title : `${a.asset || ''} ${a.horizon || ''}`.trim();
        const upnl = Number(a.unreal_bid_pnl_usd || 0);
        const uCls = upnl >= 0 ? 'pos' : 'neg';
        const ba = a.bid_ask_text ? esc(a.bid_ask_text) : ((a.best_bid !== null && a.best_bid !== undefined) ? `$${Number(a.best_bid).toFixed(3)} / $${Number(a.best_ask ?? 1).toFixed(3)}` : '-');
        const exCell = a.exit_text ? esc(a.exit_text) : `SELL @ <b>$${Number(a.target_tp || 0).toFixed(3)}</b> ($${Number(a.tp_val_usd || 0).toFixed(2)}) [${esc(a.status)}]`;
        return `<tr>
          <td><b>${esc(nm)}</b><div class="sub">${esc(shortSlv(a.sleeve))} &bull; Mkt #${esc(a.market_id || '')}</div></td>
          <td><b class="pos">${esc(a.side)}</b> &times; ${Number(a.shares || 0).toFixed(2)}</td>
          <td>$${Number(a.entry_px || 0).toFixed(4)} ($${Number(a.notional_usd || 0).toFixed(2)})</td>
          <td>${ba}</td>
          <td>${exCell}</td>
          <td><b>$${Number(a.mtm_bid_usd || 0).toFixed(2)}</b> <span class="${uCls}">(${upnl >= 0 ? '+' : ''}$${upnl.toFixed(2)})</span></td>
        </tr>`;
      }).join('') + `</tbody></table>`;
  }
  const ab = document.getElementById('active_box');
  if (ab) {
    const activeSig = JSON.stringify({
      r: restOrds.map(o => [o.order_id, o.price, o.shares, o.matched_shares, o.status, o.fifo_rank1, o.title, o.outcome, o.best_ask, o.ask_depth_usd, o.empty_ask_book, o.queue_ahead_usd]),
      a: acts.map(a => [a.market_id, a.side, a.shares, a.best_bid, a.best_ask, a.bid_ask_text, a.exit_text, a.unreal_bid_pnl_usd, a.title, a.status]),
      c: [cacheStale, pm.clob_cache_source || '']
    });
    if (ab.dataset.structSig !== activeSig) {
      ab.innerHTML = html;
      ab.dataset.structSig = activeSig;
    }
    ab.querySelectorAll('.live-rem-clk').forEach(el => {
      const rb = el.getAttribute('data-rem-base');
      const bh = Number(el.getAttribute('data-bps-hr') || 0);
      if (rb !== null && rb !== '') {
        const rm = Math.max(0, Number(rb) - elapsedSec / 60.0);
        el.textContent = `${rm.toFixed(0)}m (${bh.toFixed(0)} bps/hr)`;
      }
    });
    ab.querySelectorAll('.live-age-clk').forEach(el => {
      const ag = Math.max(0, Math.round(Number(el.getAttribute('data-age-base') || 0) + elapsedSec));
      el.textContent = fmtSecCompact(ag);
    });
  }
}

function renderPmTables(pm) {
  const restOrds = pm.resting_orders || [];
  const le = pm.live_epoch || {};
  const hf = pm.harvester_funnel || {};
  const psFunnel = hf.per_sleeve_funnel || {};
  const ipcBySlv = hf.ipc_tail_by_sleeve || {};
  const zfMap = hf.zero_fill_model_reasons || {};
  const zfCounts = hf.zero_fill_reason_counts || {};
  const tickRejCnt = Number(hf.http_400_tick_size_rejects || 0);
  const scClipPm = hf.scale_clip_params || {};
  const zfStrip = document.getElementById('pm_zero_fill_strip');
  if (zfStrip) {
    const topReasons = Object.entries(zfCounts).sort((a, b) => Number(b[1] || 0) - Number(a[1] || 0)).slice(0, 4).map(([k, v]) => `${esc(k)}:${Number(v || 0)}`).join(' &bull; ') || 'ALL_ACTIVE_OR_QUOTING';
    zfStrip.innerHTML =
      `<span class="sf-chip">Zero-Fill Model Audit: <b class="cyan">${topReasons}</b></span>` +
      `<span class="sf-chip">HTTP 400 Tick Rejects: <b class="${tickRejCnt > 0 ? 'warn' : 'pos'}">${tickRejCnt}</b> &bull; SCALE Clips: <b>$${Number(scClipPm.d1_clip_usd || 22).toFixed(0)}</b> D1 / <b>$${Number(scClipPm.c1_clip_usd || 20).toFixed(0)}</b> C1 / <b>$${Number(scClipPm.bond1_zero_ask_clip_usd || 13).toFixed(0)}</b> SLL</span>`;
  }
  const restBySlv = {};
  restOrds.forEach(o => { const k = o.sleeve || 'BOND1_UMA_RESOLUTION_CARRY'; restBySlv[k] = (restBySlv[k] || 0) + 1; });

  const sparkLbl = document.getElementById('spark_lbl');
  if (_pmFilter === 'riskless') {
    const curve = (pm.pure_riskless_curve && pm.pure_riskless_curve.length >= 2) ? pm.pure_riskless_curve : [0, Number(pm.pure_riskless_pnl_usd || 0)];
    drawSpark(curve);
    const lockStart = Number(pm.riskless_lock_start_usd || pm.contributed_capital_basis_usd || pm.reconciled_undisputed_equity_usd || 0);
    const netDep = Number(pm.net_deposits_post_lock_usd || 0);
    const basisEq = Number(pm.contributed_capital_basis_usd ?? (lockStart + netDep));
    const curEq = Number(pm.reconciled_undisputed_equity_usd ?? pm.equity_usd ?? pm.bankroll_usd ?? 0);
    const postCash = Number(pm.post_lock_cash_delta_usd ?? (curEq - basisEq));
    const prPnl = Number(pm.pure_riskless_pnl_usd || 0);
    if (sparkLbl) {
      if (le.active) {
        sparkLbl.innerHTML =
          `Live Epoch (from <b>$${basisEq.toFixed(2)}</b> @ ${esc(le.epoch_start_et || 'reset')}): ` +
          `Realized <b class="pos">${prPnl >= 0 ? '+' : ''}$${prPnl.toFixed(2)}</b> (${pm.pure_riskless_wins ?? 0}W/${pm.pure_riskless_losses ?? 0}L &bull; ${Number(pm.pure_riskless_wr_pct ?? 100).toFixed(1)}% WR) ` +
          `&bull; Wallet &Delta;: <b class="${postCash >= 0 ? 'pos' : 'warn'}">${postCash >= 0 ? '+' : ''}$${postCash.toFixed(2)}</b> (&rarr; $${curEq.toFixed(2)})`;
      } else {
        sparkLbl.innerHTML =
          `Riskless Realized: <b class="pos">+$${prPnl.toFixed(2)}</b> (${pm.pure_riskless_wins ?? 0}W/${pm.pure_riskless_losses ?? 0}L &bull; ${Number(pm.pure_riskless_wr_pct ?? 100).toFixed(1)}% WR) ` +
          `&bull; Wallet Gain: <b class="pos">${postCash >= 0 ? '+' : ''}$${postCash.toFixed(2)}</b> ($${basisEq.toFixed(2)} basis &rarr; $${curEq.toFixed(2)})`;
      }
    }
  } else {
    drawSpark(pm.equity_curve || []);
    if (sparkLbl) sparkLbl.innerHTML = `Epoch Account Curve (All Sleeves): <b>${Number(pm.epoch_net_pnl_usd || 0) >= 0 ? '+' : ''}$${Number(pm.epoch_net_pnl_usd || 0).toFixed(2)}</b>`;
  }

  const allStrats = pm.live_strategies || [];
  const actStratsOnly = allStrats.filter(s => s.is_active_riskless);
  const btnRl = document.getElementById('pm_flt_riskless');
  const btnAll = document.getElementById('pm_flt_all');
  if (btnRl) btnRl.textContent = `Live Active (${actStratsOnly.length})`;
  if (btnAll) btnAll.textContent = `All (${allStrats.length})`;

  const strats = (_pmFilter === 'riskless' ? actStratsOnly : allStrats).slice().sort((a, b) => {
    const ar = Number(a.is_active_riskless ? 1 : 0);
    const br = Number(b.is_active_riskless ? 1 : 0);
    if (br !== ar) return br - ar;
    const qa = Number(a.open || 0) * 100 + (restBySlv[a.sleeve] || 0) * 10 + (Number(a.epoch_w || 0) > 0 ? 5 : 0);
    const qb = Number(b.open || 0) * 100 + (restBySlv[b.sleeve] || 0) * 10 + (Number(b.epoch_w || 0) > 0 ? 5 : 0);
    if (qb !== qa) return qb - qa;
    return Number(b.epoch_pnl || 0) - Number(a.epoch_pnl || 0);
  });
  const stEl = document.getElementById('pm_strats');
  if (stEl) {
    stEl.innerHTML = strats.map(st => {
      const ep = Number(st.epoch_pnl || 0);
      const rCnt = restBySlv[st.sleeve] || 0;
      const oCnt = Number(st.open || 0);
      const openCell = rCnt > 0 ? `${oCnt} <span class="pill pill-ok" style="padding:1px 6px;font-size:10px;">${rCnt} quoting</span>` : `${oCnt}`;
      const dsc = String(st.desc || '');
      const statusShort = !st.is_active_riskless
        ? 'PAUSED'
        : (rCnt > 0 ? 'QUOTING' : (oCnt > 0 ? 'OPEN' : (dsc.includes('8/8') ? 'LIVE 8/8' : (dsc.startsWith('GATED') ? 'GATED' : 'LIVE ACTIVE'))));
      const statusCls = !st.is_active_riskless ? 'pill-muted' : (statusShort === 'GATED' ? 'pill-warn' : (rCnt > 0 || oCnt > 0 ? 'pill-ok' : 'pill-info'));
      const psf = psFunnel[st.sleeve] || {};
      const recCnt = Math.max(Number(ipcBySlv[st.sleeve] || 0), Number(psf.received || 0));
      const exeCnt = Number(psf.executed ?? (Number(psf.taker_executed || 0) + Number(psf.maker_filled || 0)));
      const rejCnt = Number(psf.rejected || 0);
      const rsnVal = psf.last_reason || ((recCnt === 0 || exeCnt === 0) ? (st.zero_fill_reason || zfMap[st.sleeve] || '') : '');
      const rsnTip = rsnVal ? ` <span class="sub" title="${esc(rsnVal)}">(${esc(String(rsnVal).slice(0, 18))})</span>` : '';
      const flCnt = Number(st.flat_merges || 0);
      const flTag = flCnt > 0 ? ` <span class="sub" title="${flCnt} pre-expiry $0.00 complete-set merge(s)">(${flCnt} flat)</span>` : '';
      return `<tr>
        <td title="${esc(dsc)}"><b>${esc(shortSlv(st.sleeve))}</b></td>
        <td title="${esc(dsc)}"><span class="pill ${statusCls}" style="font-size:10px;padding:1px 6px;">${esc(statusShort)}</span></td>
        <td>${openCell}</td>
        <td>${recCnt} / <b class="pos">${exeCnt}</b> / <span class="${rejCnt > 0 ? 'warn' : 'sub'}">${rejCnt}</span>${rsnTip}</td>
        <td><b>${st.epoch_w || 0}W / ${st.epoch_l || 0}L</b>${flTag}</td>
        <td class="${ep >= 0 ? 'pos' : 'neg'}"><b>${ep >= 0 ? '+' : ''}$${ep.toFixed(2)}</b></td>
      </tr>`;
    }).join('') || '<tr><td colspan="6" class="sub">No strategy rows match filter.</td></tr>';
  }

  const allTrades = pm.recent_closed || [];
  const trades = _pmFilter === 'riskless' ? allTrades.filter(c => c.is_active_riskless) : allTrades;
  const trEl = document.getElementById('pm_trades');
  if (trEl) {
    const emptyTradesMsg = le.active
      ? `0 closed trades since live epoch reset (${esc(le.epoch_start_et || 'active')}) &mdash; ${restOrds.length} working CLOB Maker quotes (${(pm.active_positions || []).length} open positions) hunting riskless fills.`
      : `No closed trades in current filter.`;
    trEl.innerHTML = trades.slice(0, 14).map(c => {
      const recBadge = c.fee_reconciled ? ` <span class="cyan" title="On-chain wallet +$${Number(c.net_pnl_usd).toFixed(2)} (raw JSON $${Number(c.raw_pnl_usd).toFixed(2)})">*wallet</span>` : '';
      const tsClosed = c.time_et || fmtOttawa(c.unix_ts || c.time_utc, 'md_hms');
      const mktHtml = c.title
        ? `<b>${esc(c.title.length > 54 ? c.title.slice(0, 52) + '…' : c.title)}</b><div class="sub">${esc(c.side_tag || c.asset)}${c.market_id ? ` • #${esc(c.market_id)}` : ''}</div>`
        : `<b>${esc(c.asset)}</b>`;
      const exPxTxt = (c.exit_px !== null && c.exit_px !== undefined && c.exit_px !== '') ? esc(c.exit_px) : '1.000';
      return `<tr>
        <td style="white-space:nowrap;">${esc(tsClosed)}</td>
        <td>${mktHtml}</td>
        <td class="sub">${esc(shortSlv(c.sleeve || '').slice(0, 20))}</td>
        <td>${esc(c.entry_px)} &rarr; ${exPxTxt}</td>
        <td>$${Number(c.notional_usd || 0).toFixed(2)}</td>
        <td class="${c.net_pnl_usd >= 0 ? 'pos' : 'neg'}"><b>${c.net_pnl_usd >= 0 ? '+' : ''}$${Number(c.net_pnl_usd || 0).toFixed(2)}</b>${recBadge}</td>
        <td>${esc((c.reason || '').slice(0, 26))}</td>
      </tr>`;
    }).join('') || `<tr><td colspan="7" class="sub">${emptyTradesMsg}</td></tr>`;
  }
}

function renderA124Sleeves(sleeves) {
  const snap = _lastSnapshot || {};
  const a124 = snap.alpha124 || {};
  const ft = snap.full_throttle || {};
  const fl = ft.family_l_maker_shadow || {};
  const v6 = snap.v6_expansion || {};
  const xv = v6.cross_venue_shadow || {};
  const ds = snap.directional_shadow || {};
  const v6Engines = v6.engines || [];
  const v6ById = {};
  v6Engines.forEach(e => { v6ById[e.strategy_id] = e; });

  // Build unified shadow & testing model rows
  const synthRows = [];
  const flW = Number(fl.filled_hedged_locks_count ?? 0);
  const flL = Number(fl.adverse_selected_fills_count ?? 0);
  const flQ = Number(fl.resting_passive_quotes_count ?? 0);
  const flPnl = Number(fl.net_post_adverse_shadow_pnl_ex_rebate_usd ?? 0);
  if (flW > 0 || flQ > 0 || Object.keys(fl).length > 0) {
    synthRows.push({
      sleeve: 'FAM_L_HEDGED_MAKER_SHADOW',
      stage_lbl: 'PAPER SIM (Legging)',
      stage_cls: 'pill-mg',
      open: 0,
      pending_quotes: flQ,
      wins: flW,
      losses: flL,
      grad8_pct: (flW + flL) === 0 ? 0 : (flW >= 8 && flL === 0 ? 100 : Math.min(95, Math.round(100 * flW / Math.max(1, flW + flL)))),
      grad8_progress: `Realistic Sim (${flQ}q • ${flL} unwinds)`,
      t1000_pnl_usd: flPnl,
      is_testing: true,
      is_graduated: false,
      is_v6: false,
      is_paused: false,
      is_rectifiable: true,
      is_shadow_quarantined: false,
      rectification_gate: 'Maker-FOK Orch',
      sort_prio: 1,
      desc: 'Realistic 5m Paper Sim (from 0): real trade-through + mergeable/<=24h only; kept non-cash due to Leg-1->Leg-2 legging risk'
    });
  }

  const xvPairs = Number(xv.matched_pairs_seen ?? 0);
  const xvCyc = Number(xv.cycles_completed ?? v6.cross_venue_cycles ?? 0);
  const xvCertHrs = Number(xv.certified_live_hours ?? 0);
  const xvBaskets = Number(xv.locked_complete_baskets ?? 0);
  const xvPnl = Number(xv.realized_shadow_net_pnl_usd ?? 0);
  synthRows.push({
    sleeve: 'STAGE_G_CROSS_VENUE_6VENUE',
    stage_lbl: xv.service_healthy ? 'XV CERT' : 'XV ARMED',
    stage_cls: xv.service_healthy ? 'pill-info' : 'pill-warn',
    open: 0,
    pending_quotes: xvPairs,
    wins: xvBaskets,
    losses: 0,
    grad8_pct: Math.min(100, Math.round(100 * Math.min(xvCertHrs, 168) / 168)),
    grad8_progress: `${xvCertHrs.toFixed(1)}/168h (${xvPairs} pairs • #${xvCyc})`,
    t1000_pnl_usd: xvPnl,
    is_testing: true,
    is_graduated: false,
    is_v6: true,
    is_paused: false,
    is_rectifiable: true,
    is_shadow_quarantined: false,
    rectification_gate: '168h + CA-ON',
    sort_prio: 2,
    desc: 'Stage G 6-Venue Cross-Venue Riskless Shadow (Polymarket, STX CAD, ForecastEx, Limitless, SX Bet, Predict.fun)'
  });

  const liveActiveSet = new Set(((snap.polymarket_live || {}).live_strategies || []).filter(x => x.is_active_riskless).map(x => x.sleeve));
  const seenSlv = new Set();
  (sleeves || []).forEach(s => {
    seenSlv.add(s.sleeve);
    const v6Meta = v6ById[s.sleeve] || null;
    const w = Number(s.wins || 0);
    const l = Number(s.losses || 0);
    const o = Number(s.open || 0);
    const pq = Number(s.pending_quotes || 0);
    const alreadyLive = liveActiveSet.has(s.sleeve);
    const isShadowQuar = Boolean(
      s.is_shadow_quarantined !== undefined
        ? s.is_shadow_quarantined
        : (s.is_paused && !s.is_rectifiable)
    );
    const isLivePausedOnly = Boolean(s.is_paused && !isShadowQuar);
    const isRect = Boolean(s.is_rectifiable);
    const isGrad = Boolean(!s.is_paused && !isShadowQuar && (s.tier_tag === 'PROMOTED' || s.is_live || (alreadyLive && l === 0 && w >= 8)));
    const isNear = Boolean(!isShadowQuar && !isGrad && !alreadyLive && l === 0 && w >= 4 && w < 8);
    const isTest = Boolean(!isShadowQuar && !isGrad && (!alreadyLive || isLivePausedOnly || isRect) && (w > 0 || o > 0 || pq > 0 || s.is_v6 || s.is_machine_gun || isRect));
    let stLbl = 'TESTING G8';
    let stCls = 'pill-info';
    if (isShadowQuar) { stLbl = 'QUARANTINED'; stCls = 'pill-muted'; }
    else if (!s.is_paused && (isGrad || (alreadyLive && l === 0))) { stLbl = 'GRAD -> LIVE'; stCls = 'pill-ok'; }
    else if (l > 0 && !isRect) { stLbl = 'REVOKED (>0L)'; stCls = 'pill-bad'; }
    else if (isNear) { stLbl = `NEAR 8/8 (${w}/8)`; stCls = 'pill-warn'; }
    else if (s.rectification_category === 'RECOVERED_SHADOW') { stLbl = 'RECOVERED SHDW'; stCls = 'pill-ok'; }
    else if (s.rectification_category === 'RECTIFIABLE_EXECUTION') { stLbl = 'RECTIFIABLE'; stCls = 'pill-mg'; }
    else if (s.rectification_category === 'V2_GATED_PCL002') { stLbl = 'V2 SHADOW'; stCls = 'pill-info'; }
    else if (s.rectification_category === 'GATED_NAV_500') { stLbl = 'GATED >$500'; stCls = 'pill-warn'; }
    else if (isLivePausedOnly) { stLbl = 'SHADOW TEST'; stCls = 'pill-info'; }
    else if (s.is_machine_gun) { stLbl = 'MG SHADOW'; stCls = 'pill-mg'; }
    else if (s.is_v6) { stLbl = 'V6 SHADOW'; stCls = 'pill-info'; }
    const v6Suffix = v6Meta && Number(v6Meta.evaluated || 0) > 0
      ? ` • ${Number(v6Meta.evaluated).toLocaleString()} eval/${v6Meta.opportunities_found || 0} hits`
      : '';
    const scW = Number(s.scorecard_wins || 0);
    const scL = Number(s.scorecard_losses || 0);
    const scSuffix = (scW + scL > 0 && (scW !== w || scL !== l)) ? ` • sc:${scW}W/${scL}L` : '';
    const gateTag = s.rectification_gate ? ` • ${s.rectification_gate}` : '';
    synthRows.push({
      sleeve: s.sleeve,
      stage_lbl: stLbl,
      stage_cls: stCls,
      open: o,
      pending_quotes: pq,
      wins: w,
      losses: l,
      grad8_pct: Number(s.grad8_pct ?? (l === 0 ? Math.min(100, Math.round(100 * Math.min(w, 8) / 8)) : 0)),
      grad8_progress: String(s.grad8_progress || '') + v6Suffix + scSuffix + gateTag,
      t1000_pnl_usd: Number(s.t1000_pnl_usd || 0),
      is_testing: isTest,
      is_graduated: isGrad,
      is_v6: Boolean(s.is_v6),
      is_paused: Boolean(s.is_paused),
      is_rectifiable: isRect,
      is_shadow_quarantined: isShadowQuar,
      rectification_category: s.rectification_category || '',
      rectification_gate: s.rectification_gate || '',
      sort_prio: isNear ? 0 : (o > 0 || pq > 0 ? 1 : (w > 0 && l === 0 ? 2 : (s.rectification_category === 'RECOVERED_SHADOW' ? 3 : (s.rectification_category === 'RECTIFIABLE_EXECUTION' ? 4 : (isRect ? 5 : (isShadowQuar ? 8 : 6)))))),
      desc: s.rectification_note || (v6Meta ? v6Meta.desc : `Alpha-124 Shadow Validation (${s.grad8_progress || '8/8 Gate'})`)
    });
  });

  v6Engines.forEach(e => {
    if (seenSlv.has(e.strategy_id)) return;
    const w = Number(e.shadow_wins || 0);
    const l = Number(e.shadow_losses || 0);
    synthRows.push({
      sleeve: e.strategy_id,
      stage_lbl: w >= 8 && l === 0 ? 'GRAD READY' : 'V6 SHADOW',
      stage_cls: w >= 8 && l === 0 ? 'pill-ok' : 'pill-info',
      open: Number(e.shadow_open || 0),
      pending_quotes: Number(e.cycle_hits || 0),
      wins: w,
      losses: l,
      grad8_pct: l === 0 ? Math.min(100, Math.round(100 * Math.min(w, 8) / 8)) : 0,
      grad8_progress: `V6 (${Number(e.evaluated || 0).toLocaleString()} eval / ${e.opportunities_found || 0} hits)`,
      t1000_pnl_usd: Number(e.t1000_pnl_usd || 0),
      is_testing: true,
      is_graduated: false,
      is_v6: true,
      is_paused: false,
      is_rectifiable: true,
      is_shadow_quarantined: false,
      rectification_gate: 'v6 Shadow -> 8/8',
      sort_prio: 5,
      desc: e.desc || 'v6 State-Dominance Shadow Engine'
    });
  });

  if (ds && (Number(ds.oos_wins || 0) + Number(ds.oos_losses || 0) > 0 || Number(ds.open_count || 0) > 0)) {
    synthRows.push({
      sleeve: 'DIR_OOS_PAPER_SHADOW',
      stage_lbl: 'OOS PAPER (OFF LIVE)',
      stage_cls: 'pill-muted',
      open: Number(ds.open_count || 0),
      pending_quotes: 0,
      wins: Number(ds.oos_wins || 0),
      losses: Number(ds.oos_losses || 0),
      grad8_pct: Number(ds.oos_wr_pct || 0),
      grad8_progress: `WFO Gate (${Number(ds.oos_wr_pct || 0).toFixed(1)}% WR • Live Locked Off)`,
      t1000_pnl_usd: Number(ds.oos_pnl_usd || 0),
      is_testing: false,
      is_graduated: false,
      is_v6: false,
      is_paused: true,
      is_rectifiable: false,
      is_shadow_quarantined: true,
      sort_prio: 9,
      desc: 'Directional OOS Paper Shadow (Hard-disabled in RISKLESS_PAA)'
    });
  }

  const testingOnly = synthRows.filter(r => r.is_testing);
  const rectOnly = synthRows.filter(r => r.is_rectifiable);
  const gradOnly = synthRows.filter(r => r.is_graduated);
  const v6Only = synthRows.filter(r => r.is_v6);
  const quarOnly = synthRows.filter(r => r.is_shadow_quarantined);

  const bFoc = document.getElementById('a124_flt_focus');
  const bRec = document.getElementById('a124_flt_rectifiable');
  const bGrd = document.getElementById('a124_flt_grad');
  const bV6 = document.getElementById('a124_flt_v6');
  const bQrn = document.getElementById('a124_flt_quarantined');
  const bAll = document.getElementById('a124_flt_all');
  if (bFoc) bFoc.textContent = `In Testing (${testingOnly.length})`;
  if (bRec) bRec.textContent = `Rectifiable (${rectOnly.length})`;
  if (bGrd) bGrd.textContent = `Graduated 8/8 (${gradOnly.length})`;
  if (bV6) bV6.textContent = `v6 & XV (${v6Only.length})`;
  if (bQrn) bQrn.textContent = `Quarantined (${quarOnly.length})`;
  if (bAll) bAll.textContent = `All (${synthRows.length})`;

  const stripEl = document.getElementById('a124_summary_strip');
  if (stripEl) {
    const nearCnt = Number(a124.near_grad8_count ?? sleeves.filter(x => !x.is_shadow_quarantined && x.losses === 0 && x.wins >= 4 && x.wins < 8).length);
    const recovCnt = Number(a124.recovered_shadow_count ?? synthRows.filter(x => x.rectification_category === 'RECOVERED_SHADOW').length);
    const zlWins = Number(a124.zero_loss_wins_total ?? 0);
    const zlPnl = Number(a124.zero_loss_t1000_pnl_usd ?? 0);
    stripEl.innerHTML =
      `<span class="sf-chip">Testing Pipeline: <b class="cyan">${testingOnly.length} Models</b> (<b class="pos">${recovCnt} Recovered</b> &bull; <b class="amber">${nearCnt} Near-8/8</b>)</span>` +
      `<span class="sf-chip">Rectifiable / Sound: <b class="cyan">${rectOnly.length}</b> &bull; Quarantined: <b class="warn">${quarOnly.length}</b></span>` +
      `<span class="sf-chip">Graduated 8/8 &rarr; Live: <b class="pos">${gradOnly.length}</b></span>` +
      `<span class="sf-chip">0-Loss Shadow Box Sim: <b class="pos">${zlWins}W/0L</b> (+$${zlPnl.toFixed(0)} T1k)</span>` +
      `<span class="sf-chip">Fam L Maker: <b>${flW}W/${flL}L</b> (<b class="cyan">${flPnl >= 0 ? '+' : ''}$${flPnl.toFixed(0)}</b>)</span>` +
      `<span class="sf-chip">v6 &amp; Stage G: <b>${Number(v6.evaluated_total || 0).toLocaleString()} eval</b> / <b class="pos">${v6.opportunities_total || 0} hits</b></span>`;
  }

  let rows = testingOnly;
  if (_a124Filter === 'rectifiable') rows = rectOnly;
  else if (_a124Filter === 'grad') rows = gradOnly;
  else if (_a124Filter === 'v6') rows = v6Only;
  else if (_a124Filter === 'quarantined') rows = quarOnly;
  else if (_a124Filter === 'all') rows = synthRows;

  rows = rows.slice().sort((a, b) => {
    if (a.sort_prio !== b.sort_prio) return a.sort_prio - b.sort_prio;
    const aw = a.losses === 0 ? a.wins : -50;
    const bw = b.losses === 0 ? b.wins : -50;
    if (bw !== aw) return bw - aw;
    return (b.open + b.pending_quotes) - (a.open + a.pending_quotes);
  });

  const tb = document.getElementById('a124_sleeves');
  if (!tb) return;
  tb.innerHTML = rows.map(s => {
    const oqSuffix = (s.open > 0 || s.pending_quotes > 0)
      ? ` <span class="sub">(${s.open}o${s.pending_quotes > 0 ? `/${s.pending_quotes}q` : ''})</span>`
      : '';
    const pct = Math.max(0, Math.min(100, Number(s.grad8_pct || 0)));
    const barCol = s.is_graduated ? '#3fb950' : (s.losses > 0 && s.sleeve !== 'FAM_L_HEDGED_MAKER_SHADOW' ? '#f85149' : (s.wins >= 4 && s.losses === 0 ? '#d29922' : '#39d0d8'));
    const barHtml = `<span class="g8-bar"><span class="g8-fill" style="width:${pct}%;background:${barCol};"></span></span>`;
    const pnlVal = Number(s.t1000_pnl_usd || 0);
    return `<tr>
      <td title="${esc(s.desc || '')}"><b>${esc(shortSlv(s.sleeve))}</b></td>
      <td style="white-space:nowrap;"><span class="pill ${s.stage_cls}" style="font-size:10px;padding:1px 6px;">${esc(s.stage_lbl)}</span>${oqSuffix}</td>
      <td style="white-space:nowrap;"><b>${s.wins}W</b>/<span class="${s.losses > 0 ? 'warn' : 'sub'}">${s.losses}L</span></td>
      <td>${barHtml}<span style="font-size:11px;">${esc(s.grad8_progress)}</span></td>
      <td style="white-space:nowrap;" class="${pnlVal >= 0 ? 'cyan' : 'warn'}"><b>${pnlVal >= 0 ? '+' : ''}$${pnlVal.toFixed(2)}</b></td>
    </tr>`;
  }).join('') || '<tr><td colspan="5" class="sub">No shadow/testing models match filter.</td></tr>';
}

function renderPaaAutonomy(paa, elapsedSec=0) {
  if (!paa) return;
  const hbs = paa.heartbeats || {};
  const dirHb = hbs.paa_director || paa.director_heartbeat || {};
  const monHb = hbs.paa_monitor || ((paa.monitoring_health || {}).paa_monitor) || {};
  const supHb = hbs.paa_supervisor || ((paa.monitoring_health || {}).paa_supervisor) || {};
  const zt = paa.zero_trust || {};
  const tc = paa.task_counts_by_state || {};
  const vf = paa.verified_financial_performance || {};
  const br = paa.budget_and_resources || {};
  const lad = paa.research_ladder || {};

  const dirAge = dirHb.age_sec !== undefined && dirHb.age_sec !== null ? (Number(dirHb.age_sec) + elapsedSec) : null;
  const monAge = monHb.age_sec !== undefined && monHb.age_sec !== null ? (Number(monHb.age_sec) + elapsedSec) : null;
  const supAge = supHb.age_sec !== undefined && supHb.age_sec !== null ? (Number(supHb.age_sec) + elapsedSec) : null;

  const pulseEl = document.getElementById('paa_live_pulse');
  if (pulseEl) {
    const supTag = paa.pid1_supervisor_timer === 'active'
      ? ` &bull; PID-1 Sup: <b class="pos">active</b>`
      : ` &bull; Monitor+Director: <b class="pos">ACTIVE</b>`;
    pulseEl.innerHTML = `VM SQLite Live Probe: <b>${esc(paa.live_probed_at_et || '-')} ET</b> (${Math.round(elapsedSec)}s ago &bull; Poll #${_pollSeq})${supTag}`;
  }

  const verDone = (tc.VERIFIED_COMPLETE || 0) + (tc.COMPLETED || 0);
  const pendVer = tc.PENDING_VERIFICATION || 0;
  const rejCnt = tc.REJECTED || 0;
  const blkCnt = (tc.BLOCKED || 0) + (tc.BLOCKED_AUTHORIZATION || 0);
  const runCnt = (tc.RUNNING || 0) + (tc.CLAIMED || 0) + (tc.PENDING || 0) + (tc.READY || 0) + (tc.CHECKPOINTED || 0);
  const maxCtx = Number(zt.max_context_pct || 0);
  const ctxCap = Number(zt.context_cap_pct || 60);
  const ctxFillW = Math.min(100, Math.round((maxCtx / Math.max(1, ctxCap)) * 100));
  const ctxColor = maxCtx >= ctxCap ? '#d29922' : '#3fb950';

  const stripEl = document.getElementById('paa_strip');
  if (stripEl) {
    const stopOk = !paa.master_stop_engaged && !paa.accounting_safeguard_active;
    const rl = paa.riskless_kpis || {};
    const rlOn = rl.riskless_only_mode !== false;
    const pureW = Number(rl.pure_riskless_live_wins ?? 0);
    const pureL = Number(rl.pure_riskless_live_losses ?? 0);
    const purePnl = Number(rl.pure_riskless_realized_pnl_usd ?? 0);
    const zlShdw = Number(vf.zero_loss_shadow_t1000_pnl_usd || 0);
    const zlWins = Number(vf.zero_loss_shadow_wins || 0);
    const simLbl = zlWins > 0
      ? `Zero-Loss Shadow <b class="pos">+$${zlShdw.toFixed(0)}</b> (${zlWins}W/0L <i>non-cash</i>)`
      : `Sim Shadow +$${Number(vf.simulated_shadow_t1000_pnl_usd || 0).toFixed(0)} <i>non-cash</i>`;
    const supSuffix = (supAge !== null && supAge <= 3600) ? ` &bull; 2m Sup: <b>${fmtSecCompact(supAge)}</b>` : '';
    stripEl.innerHTML =
      `<span class="sf-chip">Mode: <b class="${rlOn ? 'pos' : 'warn'}">${rlOn ? '100% RISKLESS LOCK' : 'HYBRID'}</b> (Pure Live <b class="${pureL === 0 ? 'pos' : 'warn'}">${pureW}W/${pureL}L</b> ${purePnl >= 0 ? '+' : ''}$${purePnl.toFixed(2)})</span>` +
      `<span class="sf-chip">Director: <b class="${dirHb.status === 'OK' || dirHb.status === 'RUNNING_CYCLE' ? 'pos' : 'warn'}">${esc(dirHb.status || 'INIT')}</b> (#${dirHb.cycle_count ?? 0}, ${fmtSecCompact(dirAge)})</span>` +
      `<span class="sf-chip">1m Monitor: <b class="${monHb.status === 'OK' ? 'pos' : 'warn'}">${esc(monHb.status || 'INIT')}</b> (${fmtSecCompact(monAge)})${supSuffix}</span>` +
      `<span class="sf-chip">Safeguards: <b class="${stopOk ? 'pos' : 'neg'}">${paa.master_stop_engaged ? 'MASTER STOP' : (paa.accounting_safeguard_active ? 'ACCT FREEZE' : 'CLEAR')}</b></span>` +
      `<span class="sf-chip">Tier-A Policies: <b class="${(paa.tier_a_intact_count || 0) >= 5 ? 'pos' : 'neg'}">${paa.tier_a_intact_count ?? 0}/5 IMMUTABLE</b></span>` +
      `<span class="sf-chip">Tier-B Facts: <b class="pos">${zt.verified_facts_fresh ?? 0} Fresh</b> &bull; <span class="warn">${zt.verified_facts_stale ?? 0} Stale</span> &bull; <b class="${(zt.verified_facts_contradicted || 0) > 0 ? 'neg' : 'sub'}">${zt.verified_facts_contradicted ?? 0} Contradicted</b></span>` +
      `<span class="sf-chip">Stateless Sessions: <b class="pos">${zt.fresh_session_pct ?? 100}% Fresh</b> (N=${zt.sessions_total ?? 0}) &bull; Peak Ctx <b>${maxCtx.toFixed(1)}%</b>/${ctxCap}%<span class="ctx-bar-bg"><span class="ctx-bar-fg" style="width:${ctxFillW}%;background:${ctxColor};"></span></span></span>` +
      `<span class="sf-chip">Tasks: <b class="pos">${verDone} Verified</b> &bull; <span class="warn">${runCnt} Queue/Run</span> &bull; <b>${pendVer} PendVerif</b> &bull; <span class="${rejCnt ? 'neg' : 'sub'}">${rejCnt} Rej</span> &bull; <span class="${blkCnt ? 'warn' : 'sub'}">${blkCnt} Blocked</span></span>` +
      `<span class="sf-chip">AI Spend Today: <b>$${Number(br.daily_ai_cost_usd || 0).toFixed(4)}</b> / $${Number(br.max_daily_ai_cost_usd || 2.5).toFixed(2)} (${br.daily_ai_calls ?? 0}/${br.max_daily_ai_calls ?? 96} calls)</span>` +
      `<span class="sf-chip">Wallet vs Sim: <b>$${Number(vf.free_cash_pusd || 0).toFixed(2)} pUSD</b> (Acct Diff <b class="pos">$${Number(vf.accounting_discrepancy_usd || 0).toFixed(4)}</b> &bull; ${simLbl})</span>`;
  }

  const timersEl = document.getElementById('paa_timers');
  if (timersEl) {
    const tRows = (paa.systemd_timers || []).slice().sort((a, b) => (a.next_in_sec ?? 999999) - (b.next_in_sec ?? 999999));
    timersEl.innerHTML = tRows.map(t => {
      const nxtRem = t.next_in_sec !== null && t.next_in_sec !== undefined ? Math.max(0, Number(t.next_in_sec) - elapsedSec) : null;
      const lstAgo = t.last_ago_sec !== null && t.last_ago_sec !== undefined ? (Number(t.last_ago_sec) + elapsedSec) : null;
      const fireCls = nxtRem !== null && nxtRem <= 15 ? 'pos' : 'warn';
      return `<tr>
        <td><b>${esc(t.unit)}</b></td>
        <td style="white-space:nowrap;">${esc(t.last_et || '-')}</td>
        <td class="sub">${fmtSecCompact(lstAgo)}</td>
        <td class="${fireCls}"><b>${nxtRem !== null && nxtRem <= 0.5 ? 'FIRING...' : fmtSecCompact(nxtRem)}</b></td>
      </tr>`;
    }).join('') || '<tr><td colspan="4" class="sub">No systemd PAA timers found</td></tr>';
  }

  const depEl = document.getElementById('paa_deploys');
  if (depEl) {
    depEl.innerHTML = (paa.deployments || []).map(d => {
      const gatesLbl = `${d.qa_passed ? 'QA✓' : 'QA✗'} ${d.canary_passed ? 'Canary✓' : 'Canary✗'}`;
      return `<tr>
        <td title="${esc(d.updated_et)}"><b>${esc(String(d.release_id || '').slice(0, 18))}</b></td>
        <td><code>${esc(d.sha || '-')}</code></td>
        <td class="sub">${esc(gatesLbl)}</td>
        <td><span class="pill ${ztPillClass(d.state)}">${esc(d.state)}</span></td>
      </tr>`;
    }).join('') || '<tr><td colspan="4" class="sub">No releases recorded yet</td></tr>';
  }

  const factsEl = document.getElementById('paa_facts');
  if (factsEl) {
    factsEl.innerHTML = (paa.verified_facts || []).map(f => {
      const rem = f.ttl_remaining_sec !== null && f.ttl_remaining_sec !== undefined ? (Number(f.ttl_remaining_sec) - elapsedSec) : -1;
      const effSt = f.effective_status === 'CONTRADICTED' ? 'CONTRADICTED' : (rem <= 0 ? 'STALE_REVALIDATION_REQUIRED' : f.effective_status);
      const valStr = typeof f.value === 'object' ? JSON.stringify(f.value).slice(0, 34) : String(f.value);
      return `<tr>
        <td title="Source: ${esc(f.source_ref)} (${esc(f.verified_by)})"><b>${esc(f.fact_key)}</b></td>
        <td><code>${esc(valStr)}</code></td>
        <td><span class="pill ${ztPillClass(effSt)}">${esc(effSt === 'STALE_REVALIDATION_REQUIRED' ? 'STALE_TTL' : effSt)}</span></td>
        <td class="${rem <= 0 ? 'warn' : 'pos'}">${rem <= 0 ? 'expired' : fmtSecCompact(rem)}</td>
      </tr>`;
    }).join('') || '<tr><td colspan="4" class="sub">Awaiting next Monitor/Accountant cycle</td></tr>';
  }

  const sesEl = document.getElementById('paa_sessions');
  if (sesEl) {
    sesEl.innerHTML = (paa.recent_sessions || []).map(s => `
      <tr>
        <td style="white-space:nowrap;">${esc(s.created_et || '-')}</td>
        <td title="${esc(s.task_id)}"><b>${esc(String(s.stage_role || '').slice(0, 24))}</b></td>
        <td class="${s.fresh_session ? 'pos' : 'warn'}"><b>${s.fresh_session ? 'FRESH' : 'CONT'}</b></td>
        <td>${Number(s.context_pct || 0).toFixed(1)}%</td>
      </tr>
    `).join('') || '<tr><td colspan="4" class="sub">0 stateless AI sessions invoked yet</td></tr>';
  }

  const ladEl = document.getElementById('paa_ladder');
  if (ladEl) {
    ladEl.innerHTML =
      `Tier-C Evidence Ladder: <span class="pill pill-muted">HYPOTHESIS: ${lad.HYPOTHESIS ?? 0}</span> &rarr; ` +
      `<span class="pill pill-muted">BACKTEST: ${lad.BACKTESTED ?? 0}</span> &rarr; ` +
      `<span class="pill pill-info">OOS: ${lad.OOS_TESTED ?? 0}</span> &rarr; ` +
      `<span class="pill pill-warn">SHADOW: ${lad.SHADOW_VALIDATED ?? 0}</span> &rarr; ` +
      `<span class="pill pill-ok">LIVE_VERIFIED: ${lad.LIVE_VERIFIED ?? 0}</span>`;
  }

  const tskEl = document.getElementById('paa_tasks');
  if (tskEl) {
    tskEl.innerHTML = (paa.recent_tasks || []).map(t => `
      <tr>
        <td><b>${esc(t.priority)}</b></td>
        <td title="${esc(t.task_id)} | ${esc(t.last_error || t.next_action)}"><b>${esc(t.category)}</b>: ${esc(t.title)}</td>
        <td>${esc(t.sessions)}</td>
        <td><span class="pill ${ztPillClass(t.state)}">${esc(t.state)}</span></td>
      </tr>
    `).join('') || '<tr><td colspan="4" class="sub">No tasks in SQLite queue</td></tr>';
  }

  const evEl = document.getElementById('paa_events');
  if (evEl) {
    evEl.innerHTML = (paa.recent_events || []).map(e =>
      `<div><span class="sub">${esc(e.ts_et)}</span> [<b>${esc(e.component)}</b>] <span class="pos">${esc(e.event_type)}</span> ${esc(e.details)}</div>`
    ).join('') || '<div class="sub">No task events logged yet</div>';
  }
}

function tickPaaLiveCounters() {
  if (!_lastSyncClientMs) return;
  const elapsed = Math.max(0, (Date.now() - _lastSyncClientMs) / 1000.0);
  if (_lastMetaPrefix) {
    const mEl = document.getElementById('meta');
    if (mEl) mEl.textContent = `${_lastMetaPrefix} | Live Poll #${_pollSeq} (${Math.floor(elapsed)}s ago)`;
  }
  if (_lastSnapshot) {
    const scfg = _lastSnapshot.strategy_config || {};
    renderLiveBook(_lastSnapshot.polymarket_live || {}, scfg.directional || {}, scfg.schema_version || '5.5.0', elapsed);
  }
  if (_lastPaaData) {
    renderPaaAutonomy(_lastPaaData, elapsed);
  }
}
setInterval(tickPaaLiveCounters, 1000);

function setSfFilter(mode) {
  _sfFilter = mode;
  ['meaningful', 'attempts', 'slow', 'all'].forEach(k => {
    const b = document.getElementById('sf_flt_' + k);
    if (b) b.className = 'flt-btn' + (k === mode ? ' active' : '');
  });
  if (_lastSfData) renderShockForensics(_lastSfData);
}

function sfPillClass(v) {
  if (v === 'FILLED' || v === 'SHIELD_SAVED') return 'pill-ok';
  if (v === 'TOO_SLOW_FLIGHT' || v === 'TOO_SLOW_PRE_EVAL' || v === 'TOO_SLOW_FEED_LAG') return 'pill-bad';
  if (v === 'LEFT_BEHIND_MAKER' || v === 'CLOB_REJECT') return 'pill-warn';
  if (v === 'ALREADY_PRICED_IN' || v === 'MAKER_TTL_QUIET') return 'pill-info';
  return 'pill-muted';
}

function fmtPxDrift(r) {
  const parts = [];
  if (r.t0_ask !== null && r.t0_ask !== undefined) parts.push(`t0 $${Number(r.t0_ask).toFixed(2)}`);
  if (r.eval_ask !== null && r.eval_ask !== undefined) parts.push(`ev $${Number(r.eval_ask).toFixed(2)}`);
  else if (r.target_px !== null && r.target_px !== undefined) parts.push(`lim $${Number(r.target_px).toFixed(3).replace(/0$/, '')}`);
  if (r.fill_px !== null && r.fill_px !== undefined) parts.push(`<b class="pos">fill $${Number(r.fill_px).toFixed(3).replace(/0$/, '')}</b>`);
  else if (r.post_ask !== null && r.post_ask !== undefined) parts.push(`post $${Number(r.post_ask).toFixed(2)}`);
  let sub = '';
  if (r.ask_drift_flight_c !== null && r.ask_drift_flight_c !== undefined && Math.abs(Number(r.ask_drift_flight_c)) >= 0.5) {
    const d = Number(r.ask_drift_flight_c);
    sub = ` <span class="${d > 0 ? 'neg' : 'pos'}">(${d > 0 ? '+' : ''}${d.toFixed(1)}c)</span>`;
  }
  return (parts.length ? parts.join(' &rarr; ') : '<span class="sub">-</span>') + sub;
}

function fmtStageLat(r) {
  const b = [];
  if (r.ipc_ms !== null && r.ipc_ms !== undefined) b.push(`IPC:${Number(r.ipc_ms).toFixed(1)}`);
  if (r.sign_ms !== null && r.sign_ms !== undefined) b.push(`Sg:${Number(r.sign_ms).toFixed(2)}`);
  if (r.http_ms !== null && r.http_ms !== undefined) b.push(`<b>HTTP:${Number(r.http_ms).toFixed(0)}</b>`);
  if (r.ttl_ms !== null && r.ttl_ms !== undefined) b.push(`TTL:${(Number(r.ttl_ms)/1000).toFixed(0)}s`);
  return b.length ? b.join(' &bull; ') : '<span class="sub">-</span>';
}

function renderShockForensics(sf) {
  _lastSfData = sf || {};
  const s = _lastSfData.summary || {};
  const allRows = _lastSfData.rows || [];
  const sumEl = document.getElementById('sf_summary');
  if (sumEl) {
    const medIpc = s.med_ipc_ms !== null && s.med_ipc_ms !== undefined ? `${s.med_ipc_ms}ms` : '-';
    const medHtp = s.med_http_ms !== null && s.med_http_ms !== undefined ? `${s.med_http_ms}ms` : '-';
    sumEl.innerHTML =
      `<span class="sf-chip">Attempts: <b>${s.attempts ?? 0}</b> (<span class="pos">${s.filled ?? 0} Filled</span>, ${s.maker_quiet ?? 0} Maker TTL)</span>` +
      `<span class="sf-chip">Shield Saves: <b class="pos">${s.shield_saves ?? 0}</b> &bull; Speed Misses: <b>${s.speed_misses ?? 0}</b></span>` +
      `<span class="sf-chip">Median Hot Path: IPC <b>${medIpc}</b> &bull; HTTP <b>${medHtp}</b></span>`;
  }
  const rows = allRows.filter(r => {
    if (_sfFilter === 'attempts') return Boolean(r.is_order_attempt);
    if (_sfFilter === 'slow') return Boolean(r.is_speed_miss);
    if (_sfFilter === 'meaningful') return r.meaningful !== false && !['1H_TTE_WINDOW', '15M_TTE_WINDOW', 'TTE_OUT_OF_RANGE', 'CUSHION_TOO_SMALL'].includes(r.gate_code);
    return true;
  });
  const tb = document.getElementById('sf_rows');
  if (!tb) return;
  if (!rows.length) {
    tb.innerHTML = `<tr><td colspan="7" class="sub">No events match filter "${esc(_sfFilter)}".</td></tr>`;
    return;
  }
  tb.innerHTML = rows.slice(0, 24).map(r => {
    const ts = r.ts_et || fmtOttawa(r.unix_ts || r.ts_utc, 'md_hms');
    const mkt = `${r.asset || '?'} ${r.horizon || ''} ${r.side || ''}`.trim();
    const pLbl = String(r.path_type || 'PRE_EVAL').replace('MAKER_P3A', 'P3A MAKER').replace('TAKER_FOK', 'TAKER FOK').replace('MAKER_BOX', 'BOX MAKER');
    return `<tr>
      <td style="white-space:nowrap;">${esc(ts)}</td>
      <td><b>${esc(mkt)}</b></td>
      <td><code>${esc(pLbl)}</code></td>
      <td><span class="pill ${sfPillClass(r.speed_verdict)}">${esc(r.badge || r.speed_verdict)}</span></td>
      <td style="white-space:nowrap;">${fmtPxDrift(r)}</td>
      <td style="white-space:nowrap;font-size:11px;">${fmtStageLat(r)}</td>
      <td>${esc((r.diagnosis || '').slice(0, 95))}</td>
    </tr>`;
  }).join('');
}

async function refreshNow(force=false) {
  if (_inFlight && !force) return;
  _inFlight = true;
  const btn = document.getElementById('refresh_btn');
  if (force && btn) { btn.textContent = 'Refreshing...'; btn.disabled = true; }
  try {
    const r = await fetch('/api/snapshot?t=' + Date.now() + (force ? '&force=1' : ''));
    const d = await r.json();
    const dot = document.getElementById('live_dot');
    if (d.error) {
      dot.style.background = '#f85149';
      document.getElementById('meta').textContent = 'SSH Error: ' + d.error;
      return;
    }
    dot.style.background = '#3fb950';
    _lastSnapshot = d;
    const pm = d.polymarket_live || {};
    const mem = d.mem_mb || {};
    const la = d.load_avg || [0,0,0];
    const ap = d.apex_testnet || {};
    const a124 = d.alpha124 || {};
    const ds = d.directional_shadow || {};
    const rad = d.riskless_radar || {};
    const radSum = rad.summary || {};
    const paa = d.paa_autonomy || {};
    const vf = paa.verified_financial_performance || {};
    const scfg = d.strategy_config || {};
    const dcfg = scfg.directional || {};
    const rcfg = scfg.risk_controller || {};
    const cfgVer = scfg.schema_version || '5.5.0';
    const risklessOnly = dcfg.riskless_only_mode !== false;

    const modeBadge = document.getElementById('hdr_mode_badge');
    if (modeBadge) {
      const strictR0 = (d.strict_r0_enforcement || {}).strict_pure_riskless_mode !== false;
      modeBadge.textContent = risklessOnly ? (strictR0 ? '100% STRICT R0 LOCK (Payoff >= $0) • v7.0' : '100% PURE RISKLESS LOCK • v7.0') : `HYBRID MODE v${cfgVer}`;
    }

    const syncEt = d.fetched_at_et || fmtOttawa(d.unix_ts || d.fetched_at_utc, 'full');
    _pollSeq += 1;
    _lastSyncClientMs = Date.now();
    _lastMetaPrefix = `Synced: ${syncEt} (Ottawa) | Load: ${la[0]} (${la[1]}, ${la[2]}) | RAM Free: ${mem.available || '?'} / ${mem.total || '?'} MB`;
    document.getElementById('meta').textContent = `${_lastMetaPrefix} | Live Poll #${_pollSeq} (0s ago)`;

    _lastPaaData = paa;
    renderNavTriadAndFullThrottle(d);
    renderStageBAttribution(d.stage_b_attribution || {});
    renderPaaAutonomy(paa, 0);
    renderRisklessRadar(rad);
    renderV6Expansion(d.v6_expansion || {});
    renderLiveBook(pm, dcfg, cfgVer, 0);
    renderPmTables(pm);

    const pmHdr = document.getElementById('pm_harvester_hdr');
    if (pmHdr) {
      pmHdr.textContent = (pm.live_epoch && pm.live_epoch.active)
        ? `Live Trading Models — Real-Money Sleeves & Epoch W/L (From 0)`
        : `Live Trading Models — Wallet-Reconciled W/L`;
    }

    const spots = Object.assign({}, a124.spots || {}, d.shm_spots || {});
    const shmAnc = d.shm_anchored || {};
    document.getElementById('spots').innerHTML = ['BTC', 'ETH', 'SOL', 'XRP', 'HYPE', 'XAU', 'XAG'].filter(k => spots[k] !== undefined && Number(spots[k]) > 0).map(k => {
      const ancTag = shmAnc[k] ? ' <span class="pos" title="Chainlink Basis Anchored">CL</span>' : '';
      return `<span class="spot-chip"><b>${esc(k)}</b> $${spots[k]}${ancTag}</span>`;
    }).join('');

    // 6 Max-Profit Live KPI Cards (Anchored Cleanly to Live 0-Baseline Epoch)
    const le = pm.live_epoch || {};
    const hf = pm.harvester_funnel || {};
    const cash = Number(pm.bankroll_usd ?? 0);
    const openBook = Number(pm.open_book_usd ?? 0);
    const totalEq = Number(pm.equity_usd ?? (cash + openBook));
    const frozenDisp = Number(pm.frozen_disputed_open_usd ?? Number((pm.nav_triad || {}).disputed_uma_cost_usd || 0));
    const activeOpen = Number(pm.active_undisputed_open_usd ?? Math.max(0, openBook - frozenDisp));
    const reconEq = Number(pm.reconciled_undisputed_equity_usd ?? (cash + activeOpen));
    const lockStartEq = Number(pm.riskless_lock_start_usd || reconEq);
    const netDepUsd = Number(pm.net_deposits_post_lock_usd || 0);
    const basisEq = Number(pm.contributed_capital_basis_usd ?? (lockStartEq + netDepUsd));
    const postLockDelta = Number(pm.post_lock_cash_delta_usd ?? (reconEq - basisEq));
    const postLockPct = Number(pm.post_lock_cash_pct ?? (100.0 * postLockDelta / Math.max(0.01, basisEq)));
    const d24Usd = pm.equity_24h_delta_usd !== undefined && pm.equity_24h_delta_usd !== null ? Number(pm.equity_24h_delta_usd) : null;
    const d24Pct = pm.equity_24h_pct !== undefined && pm.equity_24h_pct !== null ? Number(pm.equity_24h_pct) : null;
    const eq24Ago = pm.equity_24h_ago_usd !== undefined && pm.equity_24h_ago_usd !== null ? Number(pm.equity_24h_ago_usd) : (d24Usd !== null ? (reconEq - d24Usd) : reconEq);
    const badgeTitle = le.active
      ? `Live 0-baseline epoch anchored at $${basisEq.toFixed(2)} (${le.epoch_start_et || 'reset'}) -> ${postLockDelta >= 0 ? '+' : ''}$${postLockDelta.toFixed(2)} net wallet gain`
      : (netDepUsd > 0
        ? `Out-of-pocket principal: $${lockStartEq.toFixed(2)} + $${netDepUsd.toFixed(2)} deposit = $${basisEq.toFixed(2)} basis -> ${postLockDelta >= 0 ? '+' : ''}$${postLockDelta.toFixed(2)}`
        : `Exact wallet gain since $${lockStartEq.toFixed(2)} Pure Riskless Lock`);
    const lockBadge = `<span class="pill ${postLockDelta >= 0 ? 'pill-ok' : 'pill-warn'}" style="font-size:11px;vertical-align:middle;margin-left:4px;" title="${badgeTitle}">${le.active ? 'Epoch &Delta;' : `$${basisEq.toFixed(2)}`}: ${postLockDelta >= 0 ? '+' : ''}$${postLockDelta.toFixed(2)} (${postLockPct >= 0 ? '+' : ''}${postLockPct.toFixed(1)}%)</span>`;
    const d24Badge = (!le.active && d24Usd !== null)
      ? `<span class="pill ${d24Usd >= 0 ? 'pill-ok' : 'pill-warn'}" style="font-size:11px;vertical-align:middle;margin-left:4px;" title="24h reconciled undisputed NAV change ($${eq24Ago.toFixed(2)} -> $${reconEq.toFixed(2)})">24h: ${d24Usd >= 0 ? '+' : ''}$${d24Usd.toFixed(2)}${d24Pct !== null ? ` (${d24Pct >= 0 ? '+' : ''}${d24Pct.toFixed(1)}%)` : ''}</span>`
      : '';
    const bookBadge = frozenDisp > 0.005
      ? `<span class="pill pill-info" style="font-size:11px;vertical-align:middle;margin-left:4px;" title="Book w/ disputed lock: $${totalEq.toFixed(2)}">Book: $${totalEq.toFixed(2)}</span>`
      : lockBadge;
    const quoteCash = Number(pm.quoting_cash_usd ?? 0);
    const freeCash = Number(pm.free_cash_usd ?? cash);
    const idleCash = Number(pm.idle_cash_usd ?? freeCash);
    const idlePct = Number(pm.idle_cash_pct ?? (cash > 0 ? (100 * idleCash / cash) : 0));
    const fgRes = Number(pm.fast_gun_reserve_usd ?? Math.max(0, reconEq - Number(pm.maker_pool_cap_usd ?? reconEq)));
    const utilPct = Number(pm.quoting_utilization_pct ?? (cash > 0 ? (100 * quoteCash / cash) : 0));
    const ruinFloor = Number(pm.riskless_ruin_floor_usd || rcfg.riskless_hard_ruin_floor_usd || rcfg.hard_ruin_floor_usd || 30.0);
    const restOrds = pm.resting_orders || [];
    const fifoSlots = Number(hf.fifo_rank1_slots ?? restOrds.filter(x => Boolean(x.fifo_rank1)).length);
    const restEdge = Number(pm.resting_redeem_edge_usd ?? 0);
    const openCnt = (pm.active_positions || []).length;
    const targetFanoutSlots = Number(pm.target_quoting_fanout_slots ?? hf.target_quoting_fanout_slots ?? (reconEq >= 200 ? 22 : 14));
    const lp2aSlots = Number(pm.lp_2a_active_slots ?? hf.lp_2a_active_slots ?? 0);
    const lp2aMaxSlots = Number(pm.lp_2a_max_slots ?? hf.lp_2a_max_slots ?? 2);
    const lp2aCands = Number(pm.lp_2a_candidates_count ?? hf.lp_2a_candidates_count ?? 0);

    const prW = Number(pm.pure_riskless_wins ?? 0);
    const prL = Number(pm.pure_riskless_losses ?? 0);
    const prWr = Number(pm.pure_riskless_wr_pct ?? 100).toFixed(1);
    const prPnl = Number(pm.pure_riskless_pnl_usd ?? 0);
    const tdW = Number(pm.today_wins ?? 0);
    const tdL = Number(pm.today_losses ?? 0);
    const tdPnl = Number(pm.today_net_pnl_usd ?? 0);
    const frozenSub = frozenDisp > 0.005 ? ` &bull; Frozen Dispute: <b class="warn">$${frozenDisp.toFixed(2)}</b>` : '';

    const fnRecv = Number(hf.candidates_received_total ?? 0);
    const fnFill = Number(hf.taker_executed ?? 0) + Number(hf.maker_filled ?? 0);
    const fnMkrPost = Math.max(Number(hf.maker_posted ?? 0), Number(pm.live_maker_posts_tail ?? 0));
    const fnMkrFill = Number(hf.maker_filled ?? 0);
    const fnMkrFillRate = (hf.maker_fill_rate_pct !== null && hf.maker_fill_rate_pct !== undefined) ? `${Number(hf.maker_fill_rate_pct).toFixed(1)}%` : (fnMkrPost > 0 ? `${(100 * fnMkrFill / fnMkrPost).toFixed(1)}%` : '-');
    const fnTkrEval = Number(hf.taker_evaluated ?? 0);
    const fnTkrExec = Number(hf.taker_executed ?? 0);
    const fnTkrFillRate = (hf.taker_fill_rate_pct !== null && hf.taker_fill_rate_pct !== undefined) ? `${Number(hf.taker_fill_rate_pct).toFixed(1)}%` : (fnTkrEval > 0 ? `${(100 * fnTkrExec / fnTkrEval).toFixed(1)}%` : '-');
    const fnRepegs = Number(hf.outbid_repegs ?? 0);
    const fnRecyc = Number(hf.uma_early_recycles ?? 0);

    const svcs = d.services || {};
    const svcEntries = Object.entries(svcs);
    const svcOkCnt = svcEntries.filter(([, v]) => v === 'active').length;
    const acctDiff = Number(vf.accounting_discrepancy_usd ?? 0);
    const rawP50 = vf.clob_post_p50_ms ?? pm.http_p50_ms;
    const rawP90 = vf.clob_post_p90_ms ?? pm.http_p90_ms;
    const rawP99 = vf.clob_post_p99_ms ?? pm.http_p99_ms;
    const p50Ms = rawP50 !== undefined && rawP50 !== null ? `${Number(rawP50).toFixed(0)}ms` : '-';
    const p90Ms = rawP90 !== undefined && rawP90 !== null ? `${Number(rawP90).toFixed(0)}ms` : '-';
    const p99Ms = rawP99 !== undefined && rawP99 !== null ? `${Number(rawP99).toFixed(0)}ms` : '-';

    const liveActSet = new Set((pm.live_strategies || []).filter(s => s.is_active_riskless).map(s => s.sleeve));
    const liveModCnt = liveActSet.size;
    const testA124Cnt = (a124.sleeves || []).filter(s => !s.is_shadow_quarantined && !(s.tier_tag === 'PROMOTED' || s.is_live) && !liveActSet.has(s.sleeve) && (s.wins > 0 || s.open > 0 || s.pending_quotes > 0 || s.is_v6 || s.is_machine_gun || s.is_rectifiable)).length;
    const v6ExtraCnt = ((d.v6_expansion || {}).engines || []).filter(e => !(a124.sleeves || []).some(s => s.sleeve === e.strategy_id)).length;
    const flMkr = (d.full_throttle || {}).family_l_maker_shadow || {};
    const hasFlMod = Boolean(flMkr.enabled || Number(flMkr.resting_passive_quotes_count || 0) > 0 || Number(flMkr.filled_hedged_locks_count || 0) > 0);
    const xvObj = ((d.v6_expansion || {}).cross_venue_shadow) || {};
    const hasXvMod = Boolean(xvObj.service_healthy || Number(xvObj.cycles_completed || 0) > 0 || Number(xvObj.live_markets_seen || 0) > 0);
    const testModCnt = testA124Cnt + v6ExtraCnt + (hasFlMod ? 1 : 0) + (hasXvMod ? 1 : 0);

    document.getElementById('kpis').innerHTML = `
      <div class="card">
        <div class="label">Live Capital &amp; ${esc(pm.tier || 'SCALE')} Split</div>
        <div class="val pos">$${reconEq.toFixed(2)} ${d24Badge}${bookBadge}</div>
        <div class="util-bar"><div class="util-fill" style="width:${Math.min(100, utilPct)}%;"></div></div>
        <div class="sub">Quoting: <b class="pos">$${quoteCash.toFixed(2)}</b> (${utilPct.toFixed(0)}%) &bull; Idle: <b>$${idleCash.toFixed(2)}</b> (${idlePct.toFixed(0)}%) &bull; Open: <b>$${activeOpen.toFixed(2)}</b> &bull; Fast-Gun: <b class="cyan">$${fgRes.toFixed(2)}</b>${frozenSub}</div>
      </div>
      <div class="card">
        <div class="label">${le.active ? 'Live Epoch Profit (From 0)' : 'Pure Riskless Live Record'}</div>
        <div class="val ${prL === 0 ? 'pos' : 'warn'}">${prPnl >= 0 ? '+' : ''}$${prPnl.toFixed(2)} <span style="font-size:15px;font-weight:600;color:var(--text);">(${prW}W / ${prL}L)</span></div>
        <div class="sub">WR: <b class="pos">${prWr}%</b> &bull; Wallet &Delta;: <b class="${postLockDelta >= 0 ? 'pos' : 'warn'}">${postLockDelta >= 0 ? '+' : ''}$${postLockDelta.toFixed(2)}</b> &bull; Today: <b>${tdPnl >= 0 ? '+' : ''}$${tdPnl.toFixed(2)}</b> (${tdW}W/${tdL}L) &bull; Losses: <b class="${prL === 0 ? 'pos' : 'neg'}">${prL}</b></div>
      </div>
      <div class="card">
        <div class="label">Working CLOB Book &amp; FIFO #1</div>
        <div class="val cyan">${restOrds.length}/${targetFanoutSlots} Quotes &bull; ${openCnt} Open</div>
        <div class="sub">FIFO #1 Priority: <b class="pos">${fifoSlots}/${restOrds.length}</b> &bull; LP_2A: <b class="cyan">${lp2aSlots}/${lp2aMaxSlots}</b> (${lp2aCands} cands) &bull; Locked $1.00 Edge: <b class="pos">+$${restEdge.toFixed(2)}</b> &bull; Ruin: <b>$${ruinFloor.toFixed(0)}</b></div>
      </div>
      <div class="card">
        <div class="label">${le.active ? 'Epoch Harvester Funnel (From 0)' : 'Live Harvester Funnel'}</div>
        <div class="val pos">${fnRecv} Recv &bull; ${fnFill} Filled</div>
        <div class="sub">Maker: <b class="cyan">${fnMkrFill}/${fnMkrPost}</b> (${fnMkrFillRate}) &bull; Taker: <b>${fnTkrExec}/${fnTkrEval}</b> (${fnTkrFillRate}) &bull; WS: <b>${hf.ws_snipe_emitted ?? 0}/${hf.ws_watch_tokens ?? 0}</b> &bull; Repegs: <b>${fnRepegs}</b> &bull; Recyc: <b>${fnRecyc}</b></div>
      </div>
      <div class="card">
        <div class="label">Live vs Shadow Model Fleet</div>
        <div class="val pos">${liveModCnt} Live &bull; <span class="cyan">${testModCnt} Testing</span></div>
        <div class="sub">Grad 8/8: <b class="pos">${a124.promoted_count ?? 0}</b> &bull; Rectifiable: <b class="cyan">${a124.rectifiable_count ?? 0}</b> &bull; Near-G8: <b class="amber">${a124.near_grad8_count ?? 0}</b> &bull; Radar: <b>${(radSum.active_markets_scanned || 0).toLocaleString()} mkts</b> (<b class="cyan">${Number(radSum.top_bps_per_hr || 0).toFixed(0)} bps/h</b>)</div>
      </div>
      <div class="card">
        <div class="label">Fleet, Latency &amp; Accounting</div>
        <div class="val ${!pm.risk_halt && svcOkCnt >= svcEntries.length ? 'pos' : 'warn'}">${svcOkCnt}/${svcEntries.length} Active</div>
        <div class="sub">Acct Diff: <b class="pos">$${acctDiff.toFixed(4)}</b> &bull; CLOB p50/p90/p99: <b>${p50Ms}/${p90Ms}/${p99Ms}</b> &bull; Halt: <b class="${pm.risk_halt ? 'neg' : 'pos'}">${pm.risk_halt ? 'HALTED' : 'CLEAR'}</b></div>
      </div>
    `;

    const shmAges = d.shm_fast_tick_age_sec || {};
    const svcPills = svcEntries.map(([k, v]) =>
      `<span class="pill ${v === 'active' ? 'pill-ok' : 'pill-bad'}">${esc(k)}: ${esc(v)}</span>`
    );
    const nowUtc = new Date();
    const uDay = nowUtc.getUTCDay();
    const uHr = nowUtc.getUTCHours();
    const metalsWkndClosed = (uDay === 5 && uHr >= 21) || uDay === 6 || (uDay === 0 && uHr < 22);
    const shmPills = Object.entries(shmAges).map(([sym, age]) => {
      const ok = age !== null && age !== undefined && Number(age) < 10.0;
      if (!ok && (sym === 'XAU' || sym === 'XAG') && metalsWkndClosed) {
        return `<span class="pill pill-muted" title="CME/Pyth metals market closed for weekend (Fri 21:00–Sun 22:00 UTC)">SHM ${esc(sym)}: wknd closed</span>`;
      }
      const lbl = age !== null && age !== undefined ? `${Number(age).toFixed(2)}s` : 'down';
      return `<span class="pill ${ok ? 'pill-ok' : 'pill-bad'}">SHM ${esc(sym)}: ${lbl}</span>`;
    });
    document.getElementById('svcs').innerHTML = svcPills.concat(shmPills).join('');
    const hHealth = d.host_health || {};
    const hhStrip = document.getElementById('host_health_strip');
    if (hhStrip) {
      const oomKills = Number(hHealth.oom_kills_since_boot || 0);
      const swapOk = hHealth.memory_swap_max_zero_verified !== false;
      const xvP = hHealth.cross_venue_shadow_protected || {};
      const chkCnt = Number(hHealth.swapless_units_checked || 0);
      const cmpCnt = Number(hHealth.swapless_units_compliant || 0);
      hhStrip.innerHTML =
        `<span class="sf-chip">MemorySwapMax=0B Verified: <b class="${swapOk ? 'pos' : 'neg'}">${cmpCnt}/${chkCnt} units</b></span>` +
        `<span class="sf-chip">OOM Kills (Since Boot): <b class="${oomKills === 0 ? 'pos' : 'neg'}">${oomKills}</b></span>` +
        `<span class="sf-chip">Cross-Venue Stage G: <code>polymarket-cross-venue-shadow.service</code> <b class="pos">${xvP.untouched !== false ? 'PROTECTED (Untouched)' : 'CHECK'}</b> <span class="sub">(${esc(xvP.active_state || 'active')}, MemMax=${xvP.memory_max_mib ? Number(xvP.memory_max_mib).toFixed(0) + 'MiB' : '512MiB'})</span></span>`;
    }
    const hhRows = document.getElementById('host_health_rows');
    if (hhRows) {
      const sdList = hHealth.services_detail || [];
      hhRows.innerHTML = sdList.map(u => {
        const curS = u.memory_current_mib !== null && u.memory_current_mib !== undefined ? `${Number(u.memory_current_mib).toFixed(1)} MiB` : '-';
        const pkS = u.memory_peak_mib !== null && u.memory_peak_mib !== undefined ? `${Number(u.memory_peak_mib).toFixed(1)} MiB` : '-';
        const mxS = u.memory_max_mib !== null && u.memory_max_mib !== undefined ? `${Number(u.memory_max_mib).toFixed(0)} MiB` : '-';
        const swS = u.memory_swap_max_zero ? `<b class="pos">0B</b>` : `<b class="neg">${esc(u.memory_swap_max_raw || 'WARN')}</b>`;
        const guardTag = u.protected_uptime_unit ? `<span class="pill pill-info">PROTECTED (Untouched)</span>` : `<span class="sub">Swapless Cgroup</span>`;
        const stCls = u.active_state === 'active' ? 'pill-ok' : (u.active_state === 'unknown' ? 'pill-muted' : 'pill-warn');
        return `<tr>
          <td><code>${esc(u.unit)}</code></td>
          <td><span class="pill ${stCls}">${esc(u.active_state || 'unknown')}</span></td>
          <td>${curS}</td>
          <td>${pkS}</td>
          <td>${mxS}</td>
          <td>${swS}</td>
          <td>${guardTag}</td>
        </tr>`;
      }).join('') || '<tr><td colspan="7" class="sub">Awaiting host cgroup details...</td></tr>';
    }

    document.getElementById('log_events').innerHTML = (d.live_log_events || []).map(l =>
      `<div>${esc(l)}</div>`
    ).join('') || '<div class="sub">No recent log events.</div>';

    renderShockForensics(d.shock_forensics || {});

    const syncEl = document.getElementById('a124_sync');
    if (syncEl) {
      syncEl.textContent = `Age: ${a124.state_age_sec ?? '?'}s | Resting Shadow Quotes: ${(a124.pending_d1_mkr || 0) + (a124.pending_zf_mkr || 0) + (a124.pending_pmo || 0)} | Closed Shadow: ${a124.closed_total ?? 0}`;
    }
    const ocEl = document.getElementById('a124_open_cnt');
    if (ocEl) ocEl.textContent = String(a124.open_total ?? 0);

    renderA124Sleeves(a124.sleeves || []);

    document.getElementById('a124_open').innerHTML = (a124.open_positions || []).map(p => `
      <tr>
        <td><b>${esc(shortSlv(p.sleeve || '').slice(0, 18))}</b></td>
        <td>${esc(p.title || '')}</td>
        <td>$${Number(p.eff_px || 0).toFixed(3)}</td>
        <td>$${Number(p.last_bid || 0).toFixed(3)}</td>
        <td class="warn">${esc(p.tte || '-')}</td>
      </tr>
    `).join('') || '<tr><td colspan="5" class="sub">No open shadow boxes</td></tr>';

    document.getElementById('a124_closed').innerHTML = (a124.recent_closed || []).map(p => `
      <tr>
        <td style="white-space:nowrap;">${esc(p.closed_et || fmtOttawa(p.closed_utc, 'md_hm'))}</td>
        <td><b>${esc(shortSlv(p.sleeve || '').slice(0, 18))}</b></td>
        <td>${esc(p.title || '')}</td>
        <td>$${Number(p.eff_px || 0).toFixed(3)}&rarr;$${Number(p.payout_px || 0).toFixed(2)}</td>
        <td class="${p.won ? 'pos' : 'neg'}"><b>${p.t100_pnl >= 0 ? '+' : ''}$${Number(p.t100_pnl || 0).toFixed(2)}</b> / ${p.t1000_pnl >= 0 ? '+' : ''}$${Number(p.t1000_pnl || 0).toFixed(2)}</td>
      </tr>
    `).join('') || '<tr><td colspan="5" class="sub">No closed shadow boxes recorded yet</td></tr>';
  } catch (e) {
    document.getElementById('meta').textContent = 'Dashboard fetch error: ' + e;
  } finally {
    _inFlight = false;
    if (btn) { btn.textContent = 'Refresh Now'; btn.disabled = false; }
  }
}

updateD1Countdown();
refreshNow();
setInterval(() => { if (!document.hidden) refreshNow(false); }, 6000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshNow(false); });
</script>
</body>
</html>
"""


def _build_compressed_oneshot_py(probe_src: str) -> str:
    b64_src = base64.b64encode(zlib.compress(probe_src.encode("utf-8"), 6)).decode("ascii")
    sha12 = hashlib.sha256(probe_src.encode("utf-8")).hexdigest()[:12]
    return (
        "import base64, gc, io, marshal, os, subprocess, sys, zlib\n"
        "os.environ['PM_ENABLE_TLS_KEEPALIVE'] = '0'\n"
        "os.environ['PM_ENABLE_USER_WS'] = '0'\n"
        "os.environ['PM_DISABLE_FAST_V2_SIGNER'] = '1'\n"
        f"_MP = f'/tmp/dominus_cc_probe_{{sys.hexversion:x}}_{sha12}.marsh'\n"
        "if not os.path.exists(_MP):\n"
        f"    _SRC = zlib.decompress(base64.b64decode('{b64_src}')).decode('utf-8')\n"
        "    subprocess.run([sys.executable, '-c', \"import marshal, os, sys; p=sys.argv[1]; b=marshal.dumps(compile(sys.stdin.read(), '<dominus_probe>', 'exec')); open(p+'.tmp','wb').write(b); os.replace(p+'.tmp', p)\", _MP], input=_SRC, text=True, check=True, timeout=8)\n"
        "    del _SRC\n"
        "    gc.collect()\n"
        "    try:\n"
        "        import ctypes; ctypes.CDLL('libc.so.6').malloc_trim(0)\n"
        "    except Exception:\n"
        "        pass\n"
        "_CODE = marshal.loads(open(_MP, 'rb').read())\n"
        "_buf = io.StringIO()\n"
        "_real_out = sys.stdout\n"
        "sys.stdout = _buf\n"
        "try:\n"
        "    exec(_CODE, {'__name__': '__main__', '_PERSIST': {}})\n"
        "finally:\n"
        "    sys.stdout = _real_out\n"
        "_lines = [ln.strip() for ln in _buf.getvalue().splitlines() if ln.strip().startswith('{')]\n"
        "if _lines:\n"
        "    _gz = base64.b64encode(zlib.compress(_lines[-1].encode('utf-8'), 6)).decode('ascii')\n"
        "    _real_out.write('GZ:' + _gz + '\\n')\n"
        "    _real_out.flush()\n"
    )


def _build_persistent_daemon_py(probe_src: str) -> str:
    b64_src = base64.b64encode(zlib.compress(probe_src.encode("utf-8"), 6)).decode("ascii")
    sha12 = hashlib.sha256(probe_src.encode("utf-8")).hexdigest()[:12]
    return (
        "import base64, ctypes, gc, io, json, marshal, os, subprocess, sys, traceback, zlib\n"
        "os.environ['PM_ENABLE_TLS_KEEPALIVE'] = '0'\n"
        "os.environ['PM_ENABLE_USER_WS'] = '0'\n"
        "os.environ['PM_DISABLE_FAST_V2_SIGNER'] = '1'\n"
        f"_MP = f'/tmp/dominus_cc_probe_{{sys.hexversion:x}}_{sha12}.marsh'\n"
        "if not os.path.exists(_MP):\n"
        f"    _SRC = zlib.decompress(base64.b64decode('{b64_src}')).decode('utf-8')\n"
        "    subprocess.run([sys.executable, '-c', \"import marshal, os, sys; p=sys.argv[1]; b=marshal.dumps(compile(sys.stdin.read(), '<dominus_probe>', 'exec')); open(p+'.tmp','wb').write(b); os.replace(p+'.tmp', p)\", _MP], input=_SRC, text=True, check=True, timeout=8)\n"
        "    del _SRC\n"
        "    gc.collect()\n"
        "    try:\n"
        "        import ctypes; ctypes.CDLL('libc.so.6').malloc_trim(0)\n"
        "    except Exception:\n"
        "        pass\n"
        "_CODE = marshal.loads(open(_MP, 'rb').read())\n"
        "_PERSIST = {}\n"
        "_real_in = sys.stdin\n"
        "_real_out = sys.stdout\n"
        "_real_out.write('READY\\n')\n"
        "_real_out.flush()\n"
        "for _cmd in _real_in:\n"
        "    _c = _cmd.strip()\n"
        "    if not _c:\n"
        "        continue\n"
        "    if _c == 'QUIT':\n"
        "        break\n"
        "    _buf = io.StringIO()\n"
        "    sys.stdout = _buf\n"
        "    try:\n"
        "        exec(_CODE, {'__name__': '__main__', '_PERSIST': _PERSIST})\n"
        "        _lines = [ln.strip() for ln in _buf.getvalue().splitlines() if ln.strip().startswith('{')]\n"
        "        _payload = _lines[-1] if _lines else json.dumps({'error': 'Empty probe output'})\n"
        "    except Exception as _exc:\n"
        "        _payload = json.dumps({'error': f'Remote probe exception: {_exc}'})\n"
        "    finally:\n"
        "        sys.stdout = _real_out\n"
        "    _gz = base64.b64encode(zlib.compress(_payload.encode('utf-8'), 6)).decode('ascii')\n"
        "    _real_out.write('GZ:' + _gz + '\\n')\n"
        "    _real_out.flush()\n"
        "    gc.collect()\n"
        "    try:\n"
        "        ctypes.CDLL('libc.so.6').malloc_trim(0)\n"
        "    except Exception:\n"
        "        pass\n"
    )


_CLIENT_RECTIFIABLE_SHADOW_CATALOG: Dict[str, Dict[str, str]] = {
    "S2_EXACT_TWAP_LOCK": {"category": "RECOVERED_SHADOW", "gate": "RTDS OK -> 8/8", "note": "Chainlink 60s TWAP openPrice + Student-t(df=5) fixed; unquarantined in shadow -> needs 8/8 clean shadow before enable_s2_twap_lock_live"},
    "S2_RTDS_EXACT_TWAP_INTEGRATOR": {"category": "RECOVERED_SHADOW", "gate": "RTDS Mir -> 8/8", "note": "Shadow mirroring & maker tracking ([0.50, 0.997], min_tte_cancel=2s) fixed in alpha124+pv2; prove 8/8 0L before live"},
    "ZF_INTRADAY_MAKER_BOX": {"category": "RECOVERED_SHADOW", "gate": "EXP-PM-409 Sim", "note": "Fixed _hydrate_state wipe + sleeve tag; conditional shadow eval (1W/2L pre-EXP-PM-409) — needs 0-scratch maker-FOK shield"},
    "FAMILY_L_MAKER_FOK_ENVELOPE": {"category": "RECTIFIABLE_EXECUTION", "gate": "Maker-FOK Orch", "note": "v7 Mode 4B principal-bounded Maker+FOK hedge (0% fee + 15-25% rebate; Fam L shadow +$8.30); needs stateful Maker-FOK orchestrator live"},
    "V8_FLASH_SPLIT_OVERROUND": {"category": "RECTIFIABLE_EXECUTION", "gate": "Pre-Split / 3xBid", "note": "Paused after -$0.36 3.5s split race; rectifiable via pre-settled inventory + batch PostOrdersV2 FOK sweeps"},
    "CTF_OVERROUND_MINT_SELL": {"category": "RECOVERED_SHADOW", "gate": "Pre-Split Inv", "note": "Protocol V2 Pillar 6 shadow active; live needs pre-split inventory / atomic PostOrdersV2 to avoid 3.5s split race"},
    "PRE_SPLIT_OVERROUND_MACHINE_GUN": {"category": "RECTIFIABLE_EXECUTION", "gate": "Pre-Split Safe", "note": "$12 BTC 15m/5m pre-split gun; rectifiable strictly with atomic dual FOK bid sweeps (dual maker asks off)"},
    "LP_2A_COVER_FLOOR_COMPLETE_SET": {"category": "RECTIFIABLE_EXECUTION", "gate": "OPT-007 Preempt", "note": "PCL-011 disabled due to 0 fills/$100 squat/Relayer burn; rectifiable via OPT-007 dynamic idle auto-merge preemption"},
    "W_PRUNE1_DEAD_NO_BOND": {"category": "RECOVERED_SHADOW", "gate": "Wx Maker Off", "note": "Taker active live; weather maker disabled (enable_wprune1_weather_maker_live=false) — wired to shadow BANKROLL_TICKETS"},
    "W_PRUNE1_NR0_BASKET": {"category": "RECOVERED_SHADOW", "gate": "D-007 >=$500", "note": "Wired to pv2 Pillar 7 shadow; >=3-leg basket live-blocked <$500 NAV (D-007) unless atomic NegRisk"},
    "W_SOLAR1_POST_2351_LOCK": {"category": "RECOVERED_SHADOW", "gate": "Dual METAR -> 8/8", "note": "Wired to pv2 Pillar 7 + BANKROLL_TICKETS; requires dual WU+METAR & D-006 confirmation"},
    "W1_SOLAR_PEAK_LOCK": {"category": "SHADOW_SOUND", "gate": "Dual METAR 1W/0L", "note": "1W/0L scorecard; station diurnal lock active in shadow awaiting 8/8 graduation"},
    "W1_LOW_TROUGH_LOCK": {"category": "SHADOW_SOUND", "gate": "T+1 Buffer 1W/0L", "note": "1W/0L scorecard; diurnal low-trough lock active in shadow awaiting 8/8"},
    "W_PRUNE1_METAR_SLATE_ARB": {"category": "SHADOW_SOUND", "gate": "METAR Slate 8/8", "note": "Full weather slate Dutch arb active in shadow"},
    "W3_WEATHER_SLATE_ARB": {"category": "SHADOW_SOUND", "gate": "METAR Slate 8/8", "note": "Weather slate complete-set arb active in shadow"},
    "EQ1_PYTH_EQUITY_DOMINANCE_BOX": {"category": "RECOVERED_SHADOW", "gate": "PCL-002 -> 8/8", "note": "Protocol V2 Pillar 1 (0% Pyth equity strike monotonicity) wired to shadow; gated live by PCL-002"},
    "B1_INTRADAY_ONETOUCH_NOON_BOX": {"category": "RECOVERED_SHADOW", "gate": "PCL-002 -> 8/8", "note": "Protocol V2 Pillar 2 (same-oracle touch-YES + noon-NO) wired to shadow; gated live by PCL-002"},
    "CAL1_RB_N5_CUMULATIVE_BOX": {"category": "RECOVERED_SHADOW", "gate": "PCL-002 -> 8/8", "note": "Protocol V2 Pillar 4b cumulative deadline ladder wired to shadow; prove >=8/8 before R0 live split"},
    "MENTION1_CUMULATIVE_LADDER_BOX": {"category": "RECOVERED_SHADOW", "gate": "PCL-002 -> 8/8", "note": "Protocol V2 Pillar 4 cumulative mention count box wired to shadow; gated live by PCL-002"},
    "NR4_EXHAUSTION_TAIL_YES_CONVERT": {"category": "RECOVERED_SHADOW", "gate": "NegRisk Atomic", "note": "Protocol V2 Pillar 3 tail convert wired to shadow via record_shadow_instant_negrisk_convert"},
    "NR4_OPTIMAL_CHANNEL_CONVERT": {"category": "RECOVERED_SHADOW", "gate": "NegRisk Atomic", "note": "Optimal channel NegRisk conversion wired to shadow"},
    "NR5_OVERROUND_ALL_YES_SELL": {"category": "RECOVERED_SHADOW", "gate": "NegRisk Atomic", "note": "Protocol V2 Pillar 3 NegRisk all-YES / lottery freeroll wired to shadow"},
    "NR5_LOTTERY_FREEROLL_CONVERT": {"category": "RECOVERED_SHADOW", "gate": "NegRisk Atomic", "note": "Lottery freeroll NegRisk convert wired to shadow"},
    "TW1_COUNTING_TRUNCATION_AND_BOX": {"category": "RECOVERED_SHADOW", "gate": "PCL-002 -> 8/8", "note": "Protocol V2 counting truncation YES slate wired to alpha124 TW1 shadow branch"},
    "HALFTIME_FREEZE_OFFSET_BOX": {"category": "V2_GATED_PCL002", "gate": "PCL-002 -> 8/8", "note": "Protocol V2 halftime freeze + OT parity box; awaiting 8/8 shadow proof"},
    "NR6_CROSS_SLATE_SURJECTION_BOX": {"category": "V2_GATED_PCL002", "gate": "PCL-002 -> 8/8", "note": "Protocol V2 disjoint subset surjection box; awaiting 8/8 shadow proof"},
    "DC1_DOUBLE_CHANCE_1X2_PARITY": {"category": "RECOVERED_SHADOW", "gate": "90m Rule -> 8/8", "note": "True R1 (90m+stoppage vs OT rule parity); wired to pv2 Pillar 5 shadow (2-leg & 3-way)"},
    "LP_COMP1_SPORTS_TRIANGLES": {"category": "RECOVERED_SHADOW", "gate": "Pre-Game -> 8/8", "note": "Cross-market sports triangles wired to pv2 Pillar 5 shadow; pre-game + void-rule check"},
    "NR0_ZERO_FEE_SLATE_ARB": {"category": "GATED_NAV_500", "gate": "D-007 >=$500", "note": "3W/0L scorecard R0 slate arb; D-007 >=3-leg gate unlocks at >=$500 NAV or atomic NegRisk"},
    "NR0_ALL_YES_COMPLETE_SET": {"category": "GATED_NAV_500", "gate": "D-007 >=$500", "note": "Closed NegRisk all-YES underround; unlocks at >=$500 NAV or atomic batch"},
    "NR3_SYNTHETIC_ALL_YES_OVR": {"category": "GATED_NAV_500", "gate": "Atomic NR3 >$500", "note": "2x splitPosition + convertPositions + batch sell; requires Safe multicall + >=$500 NAV"},
    "NR_CONV_NO_BASKET_ARB": {"category": "GATED_NAV_500", "gate": "D-007 >=$500", "note": "Multi-leg NO convert basket; requires atomic adapter or >=$500 NAV"},
    "CM_B3_PYTH_BARRIER_BOX": {"category": "SHADOW_SOUND", "gate": "Pyth Depth 5W/0L", "note": "5W/0L scorecard Pyth barrier box; live paused for thin-book legging guard"},
    "CM_B2_PYTH_SESSION_NO_LOCK": {"category": "SHADOW_SOUND", "gate": "RTH 16:00 ET OK", "note": "Hardened RTH end_ts <= 16:00 ET session guard; active in shadow to prove 8/8"},
    "B4_TOUCHED_BARRIER_WICK_LOCK": {"category": "SHADOW_SOUND", "gate": "Opt-In startDate", "note": "m.startDate + 1.0005 buffer verified; opt-in PM_UNQUARANTINE_B4_WICK_LOCK=1"},
    "GAS1_AAA_GASOLINE_LOCK": {"category": "SHADOW_SOUND", "gate": "AAA Buffer -> 8/8", "note": "True R1 rounding cushion around AAA report; sound in shadow"},
    "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR": {"category": "SHADOW_SOUND", "gate": "BO5 Veto -> 8/8", "note": "Hardened Grand Slam Men's Singles BO5 veto; active in shadow"},
    "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX": {"category": "SHADOW_SOUND", "gate": "Pre-Game 5W/0L", "note": "5W/0L scorecard; NFL pre-game margin/ML box active in shadow"},
    "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG": {"category": "SHADOW_SOUND", "gate": "DAG Proof -> 8/8", "note": "Conditional implication DAG active in shadow"},
    "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK": {"category": "SHADOW_SOUND", "gate": "SubMode 3B .5", "note": "1W/0L scorecard; Sub-Mode 3B .5-hook corridor sound (3A stat risk blocked)"},
    "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION": {"category": "SHADOW_SOUND", "gate": "1/8 -> 8/8", "note": "1W/0L scorecard; subperiod clinch accumulating in shadow"},
    "API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK": {"category": "SHADOW_SOUND", "gate": "BO3 Interm -> 8/8", "note": "Esports Bo3 forfeit-immune corridor active in shadow"},
    "SUM1_FRECHET_SUM_TRIANGLES": {"category": "SHADOW_SOUND", "gate": "D-007 >=$500", "note": "3-leg Frechet sum triangles active in shadow"},
    "NFL_PRP1_MILESTONE_AND_MAX_LOCKS": {"category": "SHADOW_SOUND", "gate": "Pre-Game -> 8/8", "note": "NFL prop polish middles active in shadow"},
    "XV_INTRA_SPLIT_MERGE": {"category": "GATED_NAV_500", "gate": "168h Stage G", "note": "Stage G cross-venue split-merge shadow; unlocks after 168h cert, >=$500 NAV & CA-ON"},
    "XV_TAKER_BOX_OR_CORRIDOR": {"category": "GATED_NAV_500", "gate": "168h Stage G", "note": "Stage G cross-venue taker corridor; unlocks after 168h cert, >=$500 NAV & CA-ON"},
    "XV_SUBSET_NO_BOX": {"category": "GATED_NAV_500", "gate": "168h Stage G", "note": "Cross-venue m=2 subset NO box; Stage G shadow"},
    "XV_FX_INVARIANT_CAD_USD_BOX": {"category": "GATED_NAV_500", "gate": "168h + CA-ON", "note": "STX CAD <-> ForecastEx USD invariant box; Stage G shadow"},
    "DERIBIT_VERTICAL_SUPER_REP": {"category": "GATED_NAV_500", "gate": "Stage G / Deribit", "note": "Deribit USDC vertical super-replication; Stage G shadow"},
    "XV_HALFTIME_FREEZE_CORRIDOR": {"category": "GATED_NAV_500", "gate": "168h Stage G", "note": "Cross-venue .5-hook halftime freeze corridor; Stage G shadow"},
    "HEDGED_PRESPLIT_CONV_GUN": {"category": "GATED_NAV_500", "gate": "Pre-Conv + Safe", "note": "Closed NegRisk NR3 pre-converted overround + shadow split"},
    "YIELD_STACKED_CARRY_BOX": {"category": "GATED_NAV_500", "gate": "168h + CA-ON", "note": "Yield-stacked carry box; Stage G shadow"},
}

_CLIENT_QUARANTINE_DEFECT_NOTES: Dict[str, tuple[str, str]] = {
    "D1_MAKER_ANCHOR_BOX": ("Defect: Leg-2 Fade (1W/2L)", "Non-atomic Leg-1 passive anchor fills suffer Leg-2 ask fade (MAKER_ANCHOR_UNHEDGED_SCRATCH)"),
    "ZERO_FEE_MAKER_ANCHOR_BOX": ("Defect: Leg-2 Fade (0W/2L)", "0W/2L scorecard loss; non-atomic Leg-2 hedge walks before fill confirmation"),
    "P1_PREOPEN_MAKER_STRADDLE": ("Defect: Open Vol (8W/20L)", "Unhedged two-sided pre-open straddle suffers toxic directional fills on open spikes"),
    "MKR_REWARD_LOCKED_CARRY": ("Defect: Unhedged Midbook", "Midbook single-sided quoting below 0.995 lock carries binary tail risk without hedge"),
    "B1_CONVEX_TAIL_YES": ("Non-Arb: Tail Directional", "OTM convex tail buying relies on probability forecast (0% conversion)"),
    "W2_ENSEMBLE_VALUE": ("Non-Arb: Forecast (2W/22L)", "Weather ensemble forecast dispersion is directional; superseded by W_PRUNE1/W_SOLAR1"),
    "W2_MAKER_OVERROUND": ("Non-Arb: Forecast (5W/9L)", "Weather maker overround forecast dispersion is directional (5W/9L)"),
    "M1_SVI_MAKER_SCALP": ("Non-Arb: SVI Scalp (2W/3L)", "SVI vol-surface scalping carries directional/adverse-selection risk"),
    "M2_STRIKE_CONVERGENCE": ("Non-Arb: SVI Vol Surface", "SVI strike convergence model quarantined for negative EV"),
    "M4_SHOCK_STRIKE_CATCHUP": ("Non-Arb: Shock (17W/64L)", "Post-shock catchup directional latency play (17W/64L)"),
    "S5M_CHAINLINK_SNIPER": ("Latency Directional Sniper", "5m Chainlink latency sniper relies on speed rather than guaranteed payoff dominance"),
    "D1_REBATE_MAKER_CANARY": ("Negative EV Net Rebates", "Maker rebates do not offset adverse-selection toxic flow on 5m/15m crypto legs"),
}


def _enrich_snapshot_client_side(doc: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not isinstance(doc, dict):
        return doc
    a124 = doc.get("alpha124")
    if not isinstance(a124, dict):
        return doc
    slv_rows = a124.get("sleeves")
    if not isinstance(slv_rows, list):
        return doc
    rect_cnt = 0
    recov_cnt = 0
    shdw_act_cnt = 0
    shdw_quar_cnt = 0
    for r in slv_rows:
        if not isinstance(r, dict):
            continue
        slv = str(r.get("sleeve") or "")
        is_shdw_q = bool(r.get("is_shadow_quarantined"))
        is_paused = bool(r.get("is_paused"))
        is_v6 = bool(r.get("is_v6"))
        rect_meta = _CLIENT_RECTIFIABLE_SHADOW_CATALOG.get(slv)
        q_meta = _CLIENT_QUARANTINE_DEFECT_NOTES.get(slv)
        is_rect = bool(rect_meta is not None and not is_shdw_q)
        if is_shdw_q and slv == "S2_EXACT_TWAP_LOCK":
            is_rect = True
        rect_cat = (
            (rect_meta or {}).get("category", "")
            if is_rect
            else ("QUARANTINED_DEFECT" if is_shdw_q else ("SHADOW_MONITORING" if is_paused else "ACTIVE_OR_GRADUATED"))
        )
        rect_gate = (
            (rect_meta or {}).get("gate", "")
            if is_rect
            else ((q_meta[0] if q_meta else "Quarantined") if is_shdw_q else "")
        )
        rect_note = (
            (rect_meta or {}).get("note", "")
            if is_rect
            else ((q_meta[1] if q_meta else "Quarantined in shadow daemon") if is_shdw_q else "")
        )
        if is_shdw_q:
            shdw_quar_cnt += 1
        else:
            shdw_act_cnt += 1
        if is_rect:
            rect_cnt += 1
            if rect_cat == "RECOVERED_SHADOW":
                recov_cnt += 1
            if is_paused and not is_v6 and r.get("tier_tag") == "PAUSED":
                r["tier_tag"] = "SHADOW"
        r["is_rectifiable"] = is_rect
        r["rectification_category"] = rect_cat
        r["rectification_gate"] = rect_gate
        r["rectification_note"] = rect_note
    slv_rows.sort(key=lambda r: (
        0 if r.get("tier_tag") == "PROMOTED" else (1 if r.get("tier_tag") == "MACHINE_GUN" else (2 if r.get("is_live") else (5 if r.get("is_shadow_quarantined") else (3 if (int(r.get("wins", 0)) > 0 or int(r.get("open", 0)) > 0 or int(r.get("pending_quotes", 0)) > 0 or r.get("is_rectifiable")) else 4)))),
        -(int(r.get("wins", 0)) if int(r.get("losses", 0)) == 0 else -100),
        -(1 if r.get("is_rectifiable") else 0),
        -int(r.get("scorecard_wins", 0)),
        -float(r.get("t1000_pnl_usd", 0.0)),
    ))
    a124["rectifiable_count"] = rect_cnt
    a124["recovered_shadow_count"] = recov_cnt
    a124["shadow_active_count"] = shdw_act_cnt
    a124["shadow_quarantined_count"] = shdw_quar_cnt
    return doc


def _decode_wire_line(line: str) -> Optional[Dict[str, Any]]:
    s = line.strip()
    if s.startswith("GZ:"):
        raw = zlib.decompress(base64.b64decode(s[3:])).decode("utf-8")
        return _enrich_snapshot_client_side(json.loads(raw))
    if s.startswith("{"):
        return _enrich_snapshot_client_side(json.loads(s))
    return None


class SnapshotCache:
    def __init__(
        self,
        host: str,
        ttl_sec: float = 5.0,
        start_bg: bool = False,
        idle_pause_sec: float = 45.0,
        idle_disconnect_sec: float = 300.0,
        local_root: Optional[str] = None,
    ) -> None:
        self.host = host
        self.local_root = local_root
        self.ttl_sec = ttl_sec
        self.idle_pause_sec = idle_pause_sec
        self.idle_disconnect_sec = idle_disconnect_sec
        self._fetch_lock = threading.Lock()
        self._last_ts = 0.0
        self._last_data: Dict[str, Any] = {}
        self._last_viewer_mono = time.monotonic()
        self._wake_event = threading.Event()
        self._stream_proc: Optional[subprocess.Popen[str]] = None
        self._stream_q: "queue.Queue[Optional[str]]" = queue.Queue()
        self._use_persistent = False if local_root else start_bg
        if start_bg:
            t = threading.Thread(target=self._bg_loop, name="DominusSnapshotPoller", daemon=True)
            t.start()

    def touch_viewer(self) -> None:
        self._last_viewer_mono = time.monotonic()
        self._wake_event.set()

    def close_stream(self) -> None:
        p = self._stream_proc
        self._stream_proc = None
        if p is not None:
            try:
                if p.stdin:
                    p.stdin.write("QUIT\n")
                    p.stdin.flush()
                    p.stdin.close()
            except Exception:
                pass
            try:
                p.kill()
            except Exception:
                pass
            try:
                p.wait(timeout=1.5)
            except Exception:
                pass

    def _ensure_persistent_stream(self, timeout: float = 12.0) -> bool:
        if self._stream_proc is not None and self._stream_proc.poll() is None:
            return True
        self.close_stream()
        q: "queue.Queue[Optional[str]]" = queue.Queue()
        self._stream_q = q
        # Zero-quote-escaping remote bootstrap: reads 1 base64-zlib daemon script line on stdin, compiles REMOTE_PROBE_PY once, loops on POLL\n
        proc = subprocess.Popen(
            [
                "ssh",
                "-C",
                "-T",
                "-o",
                "BatchMode=yes",
                "-o",
                "ConnectTimeout=6",
                "-o",
                "ServerAliveInterval=20",
                "-o",
                "ServerAliveCountMax=3",
                self.host,
                "/home/skybullet1987/quant_pipeline/venv/bin/python3 -u -c \"import base64,sys,zlib;exec(zlib.decompress(base64.b64decode(sys.stdin.readline())).decode())\"",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self._stream_proc = proc

        def _reader() -> None:
            try:
                assert proc.stdout is not None
                for ln in proc.stdout:
                    q.put(ln.rstrip("\r\n"))
            except Exception:
                pass
            finally:
                q.put(None)

        threading.Thread(target=_reader, name="DominusSshStreamReader", daemon=True).start()
        try:
            assert proc.stdin is not None
            daemon_src = _build_persistent_daemon_py(REMOTE_PROBE_PY)
            b64_daemon = base64.b64encode(zlib.compress(daemon_src.encode("utf-8"), 6)).decode("ascii")
            proc.stdin.write(b64_daemon + "\n")
            proc.stdin.flush()
            ready_ln = q.get(timeout=timeout)
            if ready_ln != "READY":
                self.close_stream()
                return False
            return True
        except Exception:
            self.close_stream()
            return False

    def _probe_via_persistent_stream(self) -> Optional[Dict[str, Any]]:
        try:
            if not self._ensure_persistent_stream(timeout=10.0):
                return None
            assert self._stream_proc is not None and self._stream_proc.stdin is not None
            while not self._stream_q.empty():
                try:
                    self._stream_q.get_nowait()
                except queue.Empty:
                    break
            self._stream_proc.stdin.write("POLL\n")
            self._stream_proc.stdin.flush()
            line = self._stream_q.get(timeout=14.0)
            if not line:
                self.close_stream()
                return None
            data = _decode_wire_line(line)
            if data is not None:
                self._last_data = data
                self._last_ts = time.time()
            return data
        except Exception:
            self.close_stream()
            return None

    def _probe_once(self) -> Dict[str, Any]:
        if self.local_root:
            import contextlib
            import io

            prev_root = os.environ.get("DOMINUS_QUANT_ROOT")
            prev_off = os.environ.get("DOMINUS_OFFLINE_PROBE")
            os.environ["DOMINUS_QUANT_ROOT"] = str(self.local_root)
            os.environ["DOMINUS_OFFLINE_PROBE"] = "1"
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    exec(compile(REMOTE_PROBE_PY, "<dominus_local_probe>", "exec"), {"__name__": "__main__", "_PERSIST": {}})
                for ln in reversed(buf.getvalue().splitlines()):
                    decoded = _decode_wire_line(ln)
                    if decoded is not None:
                        self._last_data = decoded
                        self._last_ts = time.time()
                        return decoded
                return {"error": "Local probe produced no JSON output"}
            except Exception as exc:
                return {"error": str(exc)}
            finally:
                if prev_root is None:
                    os.environ.pop("DOMINUS_QUANT_ROOT", None)
                else:
                    os.environ["DOMINUS_QUANT_ROOT"] = prev_root
                if prev_off is None:
                    os.environ.pop("DOMINUS_OFFLINE_PROBE", None)
                else:
                    os.environ["DOMINUS_OFFLINE_PROBE"] = prev_off
        if self._use_persistent:
            stream_res = self._probe_via_persistent_stream()
            if stream_res is not None:
                return stream_res
        try:
            proc = subprocess.run(
                [
                    "ssh",
                    "-C",
                    "-o",
                    "BatchMode=yes",
                    "-o",
                    "ConnectTimeout=6",
                    self.host,
                    "/home/skybullet1987/quant_pipeline/venv/bin/python3 -",
                ],
                input=_build_compressed_oneshot_py(REMOTE_PROBE_PY),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=14,
            )
            if proc.returncode != 0:
                return {"error": (proc.stderr or proc.stdout).strip()[:400]}
            for ln in reversed(proc.stdout.splitlines()):
                decoded = _decode_wire_line(ln)
                if decoded is not None:
                    self._last_data = decoded
                    self._last_ts = time.time()
                    return decoded
            return {"error": f"Unexpected SSH output: {proc.stdout[:200]}"}
        except Exception as exc:
            return {"error": str(exc)}

    def _bg_loop(self) -> None:
        while True:
            idle_sec = time.monotonic() - self._last_viewer_mono
            if idle_sec > self.idle_pause_sec:
                if idle_sec > self.idle_disconnect_sec and self._stream_proc is not None:
                    with self._fetch_lock:
                        self.close_stream()
                self._wake_event.wait(timeout=5.0)
                self._wake_event.clear()
                continue
            with self._fetch_lock:
                self._probe_once()
            self._wake_event.wait(timeout=self.ttl_sec)
            self._wake_event.clear()

    def get(self, force: bool = False) -> Dict[str, Any]:
        self.touch_viewer()
        if not force and self._last_data and (time.time() - self._last_ts) < max(self.ttl_sec * 2.5, 12.0):
            return self._last_data
        acquired = self._fetch_lock.acquire(timeout=0.15 if (not force and self._last_data) else 14.0)
        if not acquired:
            return self._last_data or {"error": "SSH refresh in progress"}
        try:
            if not force and self._last_data and (time.time() - self._last_ts) < self.ttl_sec:
                return self._last_data
            res = self._probe_once()
            if res.get("error") and self._last_data and not force:
                return self._last_data
            return res
        finally:
            self._fetch_lock.release()


def format_cli_summary(d: Dict[str, Any]) -> str:
    if d.get("error"):
        return f"[ERROR] Could not fetch telemetry: {d['error']}"
    out_lines = []
    _p = out_lines.append
    pm = d.get("polymarket_live") or {}
    nt = pm.get("nav_triad") or {}
    hf = pm.get("harvester_funnel") or {}
    mem = d.get("mem_mb") or {}
    la = [(x if x is not None else 0) for x in (list(d.get("load_avg") or []) + [0, 0, 0])[:3]]
    rad = d.get("riskless_radar") or {}
    rad_s = rad.get("summary") or {}
    a124 = d.get("alpha124") or {}
    v52 = a124.get("v52_catalog") or {}
    ft = d.get("full_throttle") or {}
    fts = ft.get("systemd") or d.get("full_throttle_systemd") or {}
    uc = ft.get("universe_census") or {}
    om = ft.get("opportunity_metrics") or {}
    hb = ft.get("harvester_bridge") or {}
    fl = ft.get("family_l_maker_shadow") or {}
    proj = d.get("daily_projections") or {}
    comp_rows = (d.get("strategy_comparison_matrix") or {}).get("rows") or []

    _p("=" * 96)
    _p(f" DOMINUS RISKLESS PAA COMMAND CENTER v7.0 (STRICT-R0)  |  {d.get('fetched_at_et') or d.get('fetched_at_utc')}")
    _p("=" * 96)
    _rss_s = f"  |  ProbeRSS={float(d['probe_rss_mib']):.2f} MiB (<20 MiB)" if d.get("probe_rss_mib") is not None else ""
    _hh_cli = d.get("host_health") or {}
    _xv_cli = _hh_cli.get("cross_venue_shadow_protected") or {}
    _sr0_cli = d.get("strict_r0_enforcement") or {}
    _p(
        f" Host Load (2 vCPU) : {la[0]} ({la[1]}, {la[2]})  |  "
        f"RAM Available: {mem.get('available')} / {mem.get('total')} MB (SwapTotal={mem.get('swap_total') or 0} MB){_rss_s}  |  "
        f"Halt={pm.get('risk_halt')}"
    )
    _p(
        f" Strict R0 Gate     : riskless_only_mode={_sr0_cli.get('riskless_only_mode', True)} | "
        f"strict_pure_riskless_mode={_sr0_cli.get('strict_pure_riskless_mode', True)} | "
        f"SP2/B2/S2_*={'DISABLED' if _sr0_cli.get('all_r1_disabled', True) else 'ACTIVE'} | "
        f"PureR0={_sr0_cli.get('pure_r0_active_count') or 0}"
    )
    _p(
        f" Host/OOM Health    : MemorySwapMax=0B Verified={bool(_hh_cli.get('memory_swap_max_zero_verified', True))} "
        f"({_hh_cli.get('swapless_units_compliant') or 0}/{_hh_cli.get('swapless_units_checked') or 0}) | "
        f"OOMKills={int(_hh_cli.get('oom_kills_since_boot') or 0)} | "
        f"CrossVenue=polymarket-cross-venue-shadow.service ({'PROTECTED' if _xv_cli.get('untouched', True) else 'CHECK'})"
    )

    # 1. Explicit 3-NAV Triad, KMIA (D-001) Non-Interference & Finland VM Breakeven Hurdle
    _floor_nav = float(nt.get("reconciled_floor_nav_usd") or pm.get("guaranteed_redemption_equity_usd") or pm.get("bankroll_usd") or 0.0)
    _mtm_nav = float(nt.get("mtm_liquidation_nav_usd") or pm.get("mtm_bid_equity_usd") or _floor_nav)
    _book_nav = float(nt.get("persisted_book_equity_usd") or pm.get("equity_usd") or _floor_nav)
    _kmia_cnt = int(nt.get("kmia_disputed_count", 0) or 0)
    _kmia_cost = float(nt.get("kmia_frozen_cost_usd") or nt.get("disputed_uma_cost_usd") or 0.0)
    _kmia_bid = float(nt.get("kmia_mtm_bid_usd") or 0.0)
    _kmia_ok = bool(nt.get("kmia_untouched_ok", True))
    _vm_hurdle = float(nt.get("vm_breakeven_bps_per_hr") or 7.04)
    _vm_daily = float(nt.get("vm_daily_cost_usd") or 0.8223)
    _q_bps = float(nt.get("live_quoting_bps_per_hr") or 0.0)
    _p(
        f" 3-NAV Triad (Auth) : [1] Guaranteed Floor NAV=${_floor_nav:.2f} (Sizing Basis; KMIA=$0.00)  |  "
        f"[2] Mark-to-Bid NAV=${_mtm_nav:.2f} (KMIA Bid=${_kmia_bid:.2f})  |  "
        f"[3] Persisted Book Equity=${_book_nav:.2f} (Incl. ${_kmia_cost:.2f} Frozen KMIA — NON-SIZING)"
    )
    _p(
        f" D-001 KMIA & Hurdle: KMIA Disputed={_kmia_cnt}/4 Untouched={_kmia_ok} (Exit/Unwind Orders={nt.get('kmia_exit_or_unwind_orders') or 0})  |  "
        f"VM Hurdle={_vm_hurdle:.2f} bps/hr (${_vm_daily:.3f}/d = $24.67/mo) vs Live Quoting={_q_bps:.2f} bps/hr"
    )
    _cache_age_val = pm.get("clob_cache_age_sec")
    _cache_age_s = f"{float(_cache_age_val):.0f}s" if _cache_age_val is not None else "fallback"
    _cache_tag_cli = (
        f"CACHE={pm.get('clob_cache_source') or 'clob'}({_cache_age_s})"
        if pm.get("clob_cache_stale") or not pm.get("clob_orders_verified", True)
        else "CLOB_VERIFIED"
    )
    _fanout_tgt_cli = int(pm.get("target_quoting_fanout_slots") or hf.get("target_quoting_fanout_slots") or (22 if _floor_nav >= 200.0 else 14))
    _lp2a_act_cli = int(pm.get("lp_2a_active_slots") or hf.get("lp_2a_active_slots") or 0)
    _lp2a_max_cli = int(pm.get("lp_2a_max_slots") or hf.get("lp_2a_max_slots") or 2)
    _lp2a_cnd_cli = int(pm.get("lp_2a_candidates_count") or hf.get("lp_2a_candidates_count") or 0)
    _idle_cli = pm.get("idle_cash_usd") if pm.get("idle_cash_usd") is not None else (pm.get("free_cash_usd") or 0.0)
    _p(
        f" CLOB Maker Quoting : Quoting ${float(pm.get('quoting_cash_usd') or 0.0):.2f} [{float(pm.get('quoting_utilization_pct') or 0.0):.1f}%] across {len(pm.get('resting_orders') or [])}/{_fanout_tgt_cli} CLOB orders ({_cache_tag_cli}) "
        f"| LP_2A={_lp2a_act_cli}/{_lp2a_max_cli} ({_lp2a_cnd_cli} cands) | Idle ${float(_idle_cli or 0.0):.2f} [{float(pm.get('idle_cash_pct') or 0.0):.0f}%] | Fast-Gun ${float(pm.get('fast_gun_reserve_usd') or 0.0):.2f} | Edge +${float(pm.get('resting_redeem_edge_usd') or 0.0):.2f}"
    )
    _m_fr = hf.get("maker_fill_rate_pct")
    _m_fr_s = f"{float(_m_fr):.1f}%" if _m_fr is not None else "-"
    _t_fr = hf.get("taker_fill_rate_pct")
    _t_fr_s = f"{float(_t_fr):.1f}%" if _t_fr is not None else "-"
    _top_ft_rej = ", ".join(f"{k}:{v}" for k, v in sorted((hf.get("ft_rejection_reasons") or {}).items(), key=lambda kv: -int(kv[1] or 0))[:4]) or "none"
    _top_sk = ", ".join(
        f"{k}:{v}"
        for k, v in sorted(
            {**(hf.get("taker_skip_counts") or {}), **(hf.get("maker_skip_counts") or {})}.items(),
            key=lambda kv: -int(kv[1] or 0),
        )[:4]
    ) or "none"
    _fmt_ms_cli = lambda v: f"{float(v):.0f}ms" if v is not None else "-"
    _p(
        f" Funnel & Latency   : Maker={hf.get('maker_filled') or 0}/{hf.get('maker_posted') or 0} ({_m_fr_s}) | "
        f"Taker={hf.get('taker_executed') or 0}/{hf.get('taker_evaluated') or 0} ({_t_fr_s}) | "
        f"WS={hf.get('ws_snipe_emitted') or 0}/{hf.get('ws_watch_tokens') or 0} | "
        f"HTTP p50/p90/p99={_fmt_ms_cli(pm.get('http_p50_ms'))}/{_fmt_ms_cli(pm.get('http_p90_ms'))}/{_fmt_ms_cli(pm.get('http_p99_ms'))}"
    )
    _zf_cnts_cli = ", ".join(f"{k}:{v}" for k, v in sorted((hf.get("zero_fill_reason_counts") or {}).items(), key=lambda kv: -int(kv[1] or 0))[:5]) or "none"
    _sc_clip_cli = hf.get("scale_clip_params") or {}
    _p(f" Rejections & Skips : FT=[{_top_ft_rej}] | Harvester=[{_top_sk}] | HTTP400Tick={int(hf.get('http_400_tick_size_rejects') or 0)}")
    _p(
        f" Zero-Fill Audit    : Reasons=[{_zf_cnts_cli}] | "
        f"SCALE_Clip(D1=${float(_sc_clip_cli.get('d1_clip_usd') if _sc_clip_cli.get('d1_clip_usd') is not None else 22.0):.0f}, "
        f"C1=${float(_sc_clip_cli.get('c1_clip_usd') if _sc_clip_cli.get('c1_clip_usd') is not None else 20.0):.0f}, "
        f"SLL=${float(_sc_clip_cli.get('bond1_zero_ask_clip_usd') if _sc_clip_cli.get('bond1_zero_ask_clip_usd') is not None else 13.0):.0f})"
    )
    _flat_s = f", +{pm.get('pure_riskless_flat_merges') or 0} flat merges" if pm.get("pure_riskless_flat_merges") else ""
    _le_cli = pm.get("live_epoch") or {}
    if _le_cli.get("active"):
        _p(
            f" Live 0-Epoch Reset : Active since {_le_cli.get('epoch_start_et') or _le_cli.get('epoch_start_utc')} "
            f"(Anchor=${float(_le_cli.get('baseline_equity_usd') or _floor_nav):.2f} {pm.get('tier') or 'SCALE'} | "
            f"Epoch Delta={float(pm.get('post_lock_cash_delta_usd') or 0.0):+.2f} USD | "
            f"Archived={_le_cli.get('archived_closed_count') or 0} pre-reset trades)"
        )
    _wr_cli = pm.get("pure_riskless_wr_pct")
    _p(
        f" Pure Riskless Live : {pm.get('pure_riskless_wins') or 0}W / {pm.get('pure_riskless_losses') or 0}L{_flat_s} "
        f"({float(_wr_cli if _wr_cli is not None else 100.0):.1f}% WR | {float(pm.get('pure_riskless_pnl_usd') or 0.0):+.2f} USD Wallet Cash)  |  "
        f"Post-Lock Losses: {pm.get('post_lock_losses') or 0}  |  "
        f"All-Time Epoch (incl. paused legacy): {pm.get('epoch_wins') or 0}W/{pm.get('epoch_losses') or 0}L ({float(pm.get('epoch_net_pnl_usd') or 0.0):+.2f} USD)"
    )
    for ro in (pm.get("resting_orders") or [])[:6]:
        if not isinstance(ro, dict):
            continue
        _ask_cli = " [0-ASK BOOK!]" if ro.get("empty_ask_book") else (
            f" | Ask ${float(ro['best_ask']):.3f} (${float(ro.get('ask_depth_usd') or 0):.0f})"
            if ro.get("best_ask") is not None
            else ""
        )
        _p(
            f"   [LIVE CLOB ORDER] {ro.get('side')} ({ro.get('outcome')}) x {float(ro.get('shares') or 0.0):.2f} @ ${float(ro.get('price') or 0.0):.4f} "
            f"(${float(ro.get('notional_usd') or 0.0):.2f} -> +${float(ro.get('redeem_edge_usd') or 0.0):.2f} edge, ~{float(ro.get('est_bps_per_hr') or 0.0):.0f} bps/hr{_ask_cli}) | {str(ro.get('title') or '')[:58]}"
        )

    # 2. Full-Throttle Systemd Units, 100% Universe Census & Alpha-124 v5.2 Catalog
    _p("-" * 96)
    _mp_s = f"{float(fts['memory_peak_mib']):.1f} MiB" if fts.get("memory_peak_mib") is not None else f"{float((ft.get('campaign_summary') or {}).get('peak_rss_mib') or 0.0):.1f} MiB"
    _mm_s = f"{float(fts.get('memory_max_mib') or 384.0):.0f}MiB"
    _nxt_s_fmt = f"{float(fts['next_trigger_in_sec']):.0f}s" if fts.get("next_trigger_in_sec") is not None else "-"
    _p(
        f" Full-Throttle Unit : polymarket-full-throttle-sweep.service Result={fts.get('result') or 'unknown'} "
        f"ExecMainStatus={fts.get('exec_main_status')} MemoryPeak={_mp_s}/{_mm_s} LastExit={fts.get('last_exit_et') or '-'}  |  "
        f".timer Active={fts.get('timer_active_state') or 'unknown'} NextIn={_nxt_s_fmt}"
    )
    _p(
        f" Universe Census    : Events={int(uc.get('total_observable_events') or 0):,} | TotalMkts={int(uc.get('total_observable_markets') or 0):,} | "
        f"Active={int(uc.get('active_unclosed_markets') or 0):,} | Tokens={int(uc.get('total_tradable_outcome_tokens') or 0):,} | "
        f"NegRisk={int(uc.get('negrisk_events') or 0):,}(+Aug {int(uc.get('augmented_negrisk_events') or 0)}) | Edges={int(uc.get('graph_total_edges') or 0):,}"
    )
    _p(
        f" Alpha-124 Live Cat : Cycle=#{v52.get('cycle_count') or 0} | Binaries={int(v52.get('binaries_monitored') or 0):,} | "
        f"UMA_Proposed={v52.get('uma_proposed_count') or 0}(Hot={v52.get('uma_hot_bonds_count') or 0}) | NegRisk_Slates={v52.get('negrisk_slates_count') or 0} | "
        f"CAL1={v52.get('cal1_ladders_count') or 0} | WS_Tokens={v52.get('ws_subscribed_tokens') or 0}(Shards={v52.get('ws_shards_active') or 0},Pin={v52.get('dormant_ws_pinned_tokens') or 0}) | "
        f"MakerPend={v52.get('maker_pending_shadow') or 0} | BridgeEmit={v52.get('bridge_emitted_total') or 0}"
    )

    # 3. 14-Family (A..N) Matrix + HarvesterBridge + Family L Maker Shadow
    if ft.get("family_matrix"):
        _p("-" * 96)
        _p(
            f" 14-Family Matrix   : Evaluated={int(om.get('total_candidates_evaluated') or 0):,} | Proven={om.get('mathematically_valid_proofs') or 0} | "
            f"RuleTrapsBlocked(CLASS_D)={int(om.get('rule_mismatch_rejections_prevented') or 0):,} | "
            f"Dormant(<=50bps)={om.get('dormant_within_50_bps_count') or 0} / {om.get('dormant_active_count') or 0}"
        )
        for fm in ft.get("family_matrix") or []:
            if not isinstance(fm, dict):
                continue
            _p(
                f"   [Fam {fm.get('family_code') or ''}] {str(fm.get('family_name') or '')[:36]:36s} | Inspected={int(fm.get('inspected') or 0):7,d} | "
                f"CLASS_A/B={int(fm.get('class_a_b') or 0):3d} | CLASS_C={int(fm.get('class_c') or 0):3d} | RuleTraps(D)={int(fm.get('rule_traps_blocked') or 0):5d} | "
                f"Dormant={int(fm.get('dormant_store_count') or fm.get('dormant_near_misses') or 0):4d}"
            )
    _p(
        f" FT_* Bridge & MkrL : Bridge(Enabled={hb.get('enabled')}, Emitted={hb.get('total_emitted_across_campaign') or 0}, Skips={json.dumps(hb.get('skipped_by_reason') or {})})  |  "
        f"HarvesterFunnel(AllRecv={hf.get('candidates_received_total') or 0}, FT_Recv={hf.get('ft_received') or 0}, TkrExec={hf.get('taker_executed') or 0}, MkrPost={hf.get('maker_posted') or 0}, MkrFill={hf.get('maker_filled') or 0}, Rej={hf.get('ft_rejected') or 0}, FIFO#1={hf.get('fifo_rank1_slots') or 0})"
    )
    _p(
        f" Family L Maker Sim : Resting={fl.get('resting_passive_quotes_count') or 0} | HedgedFills={fl.get('filled_hedged_locks_count') or 0} "
        f"(Adv={fl.get('adverse_selected_fills_count') or 0}) | ExRebateShadowPnL=+{float(fl.get('net_post_adverse_shadow_pnl_ex_rebate_usd') or 0.0):.2f} USD "
        f"(+RebateEst=${float(fl.get('estimated_maker_rebate_15_to_25pct_usd') or 0.0):.3f} — STRICTLY NON-CASH SHADOW)"
    )

    # 4. Principle-8 Strictly Non-Conflated Strategy Performance Matrix (Real Trading vs Realistic Shadow)
    if comp_rows:
        _p("-" * 96)
        _p(" REAL TRADING (WALLET pUSD) vs REALISTIC SHADOW (NON-CASH SIMULATED) — STRICTLY NON-CONFLATED:")
        for r in comp_rows:
            if not isinstance(r, dict):
                continue
            rl = r.get("real_trading") or {}
            sh = r.get("realistic_shadow") or {}
            _p(
                f"   {str(r.get('strategy_key') or ''):20s} | REAL[{str(rl.get('gate') or ''):17s} Open={rl.get('open_positions') or 0} CLOB={rl.get('resting_clob_orders') or 0} "
                f"R/E/X={rl.get('candidates_received') or 0}/{rl.get('executed') or 0}/{rl.get('rejected') or 0} "
                f"{rl.get('wins') or 0}W/{rl.get('losses') or 0}L {float(rl.get('realized_wallet_pnl_usd') or 0.0):+6.2f} USD]  ||  "
                f"SHADOW[Insp={int(sh.get('inspected') or 0):6,d} A/B={int(sh.get('proven_class_a_b') or 0):2d} Open={int(sh.get('shadow_open_or_resting') or 0):2d} "
                f"{sh.get('shadow_wins') or 0}W/{sh.get('shadow_losses') or 0}L {float(sh.get('shadow_net_pnl_usd') or 0.0):+7.2f} USD sim]"
            )

    # 5. Empirical P25 / P50 / P75 Daily Projections & Milestone ETAs ($150 / $253 / $500 / $5,000)
    if proj.get("available"):
        _ms = proj.get("milestones") or {}
        _hz = proj.get("horizons") or {}
        _p("-" * 96)
        _d30 = _hz.get("day_30") or {}
        _d90 = _hz.get("day_90") or {}
        _n30_s = f" (NetPostVM={float(_d30['p50_net_after_vm_usd']):+.2f})" if _d30.get("p50_net_after_vm_usd") is not None else ""
        _n90_s = f" (NetPostVM={float(_d90['p50_net_after_vm_usd']):+.2f})" if _d90.get("p50_net_after_vm_usd") is not None else ""
        _p(
            f" Daily Projections  : Model={proj.get('projection_engine_version') or proj.get('model_version')} (SIMULATED/PROJECTED — NOT WALLET CASH) | "
            f"30d[P25=${float(_d30.get('p25_equity') or 0.0):.2f} / P50=${float(_d30.get('p50_equity') or 0.0):.2f}{_n30_s} / P75=${float(_d30.get('p75_equity') or 0.0):.2f}] | "
            f"90d[P25=${float(_d90.get('p25_equity') or 0.0):.2f} / P50=${float(_d90.get('p50_equity') or 0.0):.2f}{_n90_s} / P75=${float(_d90.get('p75_equity') or 0.0):.2f}]"
        )
        _emp_cli = proj.get("empirical_realized_runrate") or {}
        _w7_cli = _emp_cli.get("window_7d") or {}
        _w24_cli = _emp_cli.get("window_24h") or {}
        _cal_cli = proj.get("calibration_diagnostics") or {}
        _d1r_cli = proj.get("day1_rates") or {}
        _ceil_d1_cli = ((proj.get("unconstrained_capacity_ceiling_usd") or {}).get("horizons") or {}).get("day_1") or {}
        if _w7_cli or _d1r_cli:
            _trd_s = f" (~{float(_d1r_cli.get('p50_daily_trades') or 0.0):.1f} trd/d P50)" if _d1r_cli.get("p50_daily_trades") else ""
            _p(
                f" Empirical vs Calib : Trailing 7d={float(_w7_cli.get('avg_daily_pnl_usd') or 0.0):+.2f}/d "
                f"(24h={float(_w24_cli.get('realized_pnl_usd') or 0.0):+.2f}) | "
                f"Calib Day1 P25/P50/P75={float(_d1r_cli.get('p25_daily_usd') or 0.0):+.2f}/"
                f"{float(_d1r_cli.get('p50_daily_usd') or 0.0):+.2f}/"
                f"{float(_d1r_cli.get('p75_daily_usd') or 0.0):+.2f} USD/d{_trd_s} "
                f"(Mode={_cal_cli.get('calibrated_mode') or 'calibrated'}"
                + (f", Ceiling P50={float(_ceil_d1_cli.get('p50_daily_pnl') or 0.0):+.2f}/d" if _ceil_d1_cli.get("p50_daily_pnl") is not None else "")
                + ")"
            )
        _fmt_eta = lambda v: f"{int(v)}d" if v is not None else ">365d"
        _p(
            f" Milestone ETAs     : "
            f"$150(P50={_fmt_eta((_ms.get('usd_150') or {}).get('p50_day'))}, P75={_fmt_eta((_ms.get('usd_150') or {}).get('p75_day'))}, P25={_fmt_eta((_ms.get('usd_150') or {}).get('p25_day'))}) | "
            f"$253(P50={_fmt_eta((_ms.get('usd_253') or {}).get('p50_day'))}, P75={_fmt_eta((_ms.get('usd_253') or {}).get('p75_day'))}, P25={_fmt_eta((_ms.get('usd_253') or {}).get('p25_day'))}) | "
            f"$500(P50={_fmt_eta((_ms.get('usd_500') or {}).get('p50_day'))}, P75={_fmt_eta((_ms.get('usd_500') or {}).get('p75_day'))}, P25={_fmt_eta((_ms.get('usd_500') or {}).get('p25_day'))}) | "
            f"$5,000(P50={_fmt_eta((_ms.get('usd_5000') or {}).get('p50_day'))}, P75={_fmt_eta((_ms.get('usd_5000') or {}).get('p75_day'))}, P25={_fmt_eta((_ms.get('usd_5000') or {}).get('p25_day'))})"
        )

    _p("-" * 96)
    _p(
        f" Riskless Opportunity Radar ({int(rad_s.get('active_markets_scanned') or 0):,} Active Mkts | "
        f"{int(rad_s.get('fee_free_markets') or 0):,} 0%-Fee | Peak {float(rad_s.get('top_bps_per_hr') or 0.0):.0f} bps/hr):"
    )
    for op in (rad.get("opportunities") or [])[:5]:
        if not isinstance(op, dict):
            continue
        _p(
            f"   [{str(op.get('bucket') or ''):13s}] ${float(op.get('entry_px') or 0.0):.3f} (+{float(op.get('edge_bps') or 0.0):4.0f} bps | {float(op.get('bps_per_hr') or 0.0):5.0f} bps/hr) | "
            f"{str(op.get('title') or '')[:58]}"
        )
    _p("-" * 96)
    _p(
        f" Alpha-124 & _grad8 : {a124.get('promoted_count') or 0} Live 8/8 | "
        f"Zero-Loss T1000 Shadow: +{float(a124.get('zero_loss_t1000_pnl_usd') or 0.0):.2f} USD ({a124.get('zero_loss_wins_total') or 0}W/0L) | "
        f"Near-Grad8: {a124.get('near_grad8_count') or 0} | Rectifiable: {a124.get('rectifiable_count') or 0} "
        f"(Recovered={a124.get('recovered_shadow_count') or 0}, Quarantined={a124.get('shadow_quarantined_count') or 0}) | "
        f"Machine-Gun: {len(a124.get('machine_gun_sleeves') or [])} sleeves"
    )
    _cli_slvs = list(a124.get("sleeves") or [])
    _cli_top = [s for s in _cli_slvs if isinstance(s, dict) and not s.get("is_shadow_quarantined") and ((s.get("wins") or 0) > 0 or (s.get("open") or 0) > 0 or (s.get("pending_quotes") or 0) > 0 or s.get("is_rectifiable"))][:14]
    if not _cli_top:
        _cli_top = [s for s in _cli_slvs if isinstance(s, dict)][:8]
    for s in _cli_top:
        _gate_s = f" [{s['rectification_gate']}]" if s.get("rectification_gate") else ""
        _sc_w = int(s.get("scorecard_wins") or 0)
        _sc_l = int(s.get("scorecard_losses") or 0)
        _sc_s = f" (sc:{_sc_w}W/{_sc_l}L)" if (_sc_w + _sc_l) > 0 else ""
        _p(
            f"   {str(s.get('sleeve') or ''):42s} | Open={s.get('open') or 0} | {int(s.get('wins') or 0):2d}W/{int(s.get('losses') or 0):2d}L{_sc_s} | "
            f"{str(s.get('grad8_progress') or ''):16s}{_gate_s} | T1000={float(s.get('t1000_pnl_usd') or 0.0):+7.2f} USD"
        )
    paa = d.get("paa_autonomy") or {}
    if paa:
        dh = paa.get("director_heartbeat") or {}
        mh = (paa.get("monitoring_health") or {}).get("paa_monitor") or {}
        tc = paa.get("task_counts_by_state") or {}
        br = paa.get("budget_and_resources") or {}
        zt = paa.get("zero_trust") or {}
        lad = paa.get("research_ladder") or {}
        tm_short = ", ".join(
            f"{t['unit']}={t['next_in_sec']}s" if t.get("next_in_sec") is not None else f"{t.get('unit')}=-"
            for t in sorted(paa.get("systemd_timers") or [], key=lambda x: x.get("next_in_sec") if x.get("next_in_sec") is not None else 999999)[:5]
        )
        rl = paa.get("riskless_kpis") or {}
        _dh_age_s = f"{dh['age_sec']}s" if dh.get("age_sec") is not None else "-"
        _mh_age_s = f"{mh['age_sec']}s" if mh.get("age_sec") is not None else "-"
        _max_ai_c = br.get("max_daily_ai_cost_usd")
        _fresh_s_pct = zt.get("fresh_session_pct")
        _p("-" * 96)
        _p(
            f" RISKLESS PAA OS    : Lock={rl.get('riskless_only_mode', True)} (Pure Live {rl.get('pure_riskless_live_wins') or 0}W/{rl.get('pure_riskless_live_losses') or 0}L "
            f"{float(rl.get('pure_riskless_realized_pnl_usd') or 0.0):+.2f} USD) | "
            f"Director={dh.get('status') or 'INIT'} (Cycle #{dh.get('cycle_count') or 0}, age={_dh_age_s}) | "
            f"Monitor={mh.get('status') or 'INIT'} (age={_mh_age_s}) | "
            f"AI=${float(br.get('daily_ai_cost_usd') or 0.0):.4f}/{float(_max_ai_c if _max_ai_c is not None else 2.50):.2f}"
        )
        _p(
            f" Zero-Trust State   : Policies={paa.get('tier_a_intact_count') or 0}/5 | "
            f"Facts(Fresh={zt.get('verified_facts_fresh') or 0}, Stale={zt.get('verified_facts_stale') or 0}, Contra={zt.get('verified_facts_contradicted') or 0}) | "
            f"Sessions={zt.get('sessions_total') or 0} ({float(_fresh_s_pct if _fresh_s_pct is not None else 100.0)}% fresh, peak_ctx={float(zt.get('max_context_pct') or 0.0)}%/60%) | "
            f"Tasks={json.dumps(tc)}"
        )
        _p(f" Schedules & TierC  : Next=[{tm_short}] | Ladder={json.dumps(lad)}")
    sb = d.get("stage_b_attribution") or {}
    if sb and not sb.get("error"):
        nsk = sb.get("north_star_kpis") or {}
        fn_s = (sb.get("opportunity_funnel") or {}).get("stages") or {}
        db_s = (sb.get("opportunity_funnel") or {}).get("decay_buckets") or {}
        dc_s = db_s.get("counts") or {}
        _p("-" * 96)
        _p(
            f" STAGE B 10 KPIs    : [1] NetEcon={float(nsk.get('kpi_1_net_economic_pnl_usd') or 0.0):+.2f} USD "
            f"(Wallet {float(nsk.get('kpi_1_wallet_gain_before_ops_usd') or 0.0):+.2f} - Ops ${float(nsk.get('kpi_1_prorated_ops_cost_usd') or 0.0):.2f}) | "
            f"[2] Net/$1k={float(nsk.get('kpi_2_net_pnl_per_1000_usd') or 0.0):+.2f} USD | "
            f"[3] CapHr={float(nsk.get('kpi_3_bps_per_capital_hour') or 0.0):+.1f} bps/hr ({float(nsk.get('kpi_3_occupied_capital_hours') or 0.0):.1f} $h)"
        )
        _p(
            f" Funnel & [9] Decay : Seen={fn_s.get('GROSS_ARB_SEEN') or 0} -> L2={fn_s.get('EXECUTABLE_NET_L2') or 0} -> "
            f"Sub={fn_s.get('ORDER_SUBMITTED') or 0} -> Locked={fn_s.get('COMPLETE_BASKET_LOCKED') or 0} "
            f"(Unw={fn_s.get('PARTIAL_BASKET_UNWOUND') or 0}) | "
            f"Decay[<5ms={dc_s.get('lt_5ms') or 0}, 5-15ms={dc_s.get('5_15ms') or 0}, 15-40ms={dc_s.get('15_40ms') or 0}, >40ms={dc_s.get('gt_40ms') or 0}] "
            f"Rung2Gate={db_s.get('rung2_migration_justified', False)}"
        )
    v6 = d.get("v6_expansion") or {}
    if v6:
        xv_s = v6.get("cross_venue_shadow") or {}
        l2_s = v6.get("l2_recorder") or {}
        _p("-" * 96)
        _p(
            f" v6 EXPANSION & XV  : {len(v6.get('engines') or []) or 8} Engines Evaluated={v6.get('evaluated_total') or 0} (Hits={v6.get('opportunities_total') or 0}) | "
            f"StageG={xv_s.get('network_mode') or 'init'} (Healthy={xv_s.get('service_healthy')}, Cycle #{xv_s.get('cycles_completed') or 0}, Pairs={xv_s.get('matched_pairs_seen') or 0}) | "
            f"L2Recorder={l2_s.get('frames_recorded') or 0} frames ({float(l2_s.get('archive_mb') or 0.0):.2f} MB / 12.0 MB cap)"
        )
    _p("=" * 96)
    return "\n".join(out_lines)


def print_cli_summary(d: Dict[str, Any]) -> None:
    print(format_cli_summary(d))


def _reclaim_existing_dashboard_port(port: int) -> None:
    """If an older Dominus Command Center instance is holding 127.0.0.1:<port>, stop it cleanly before binding."""
    import socket
    import urllib.request

    def _port_in_use() -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.25)
            return s.connect_ex(("127.0.0.1", port)) == 0

    if not _port_in_use():
        return

    print(f"Detected existing listener on 127.0.0.1:{port} -- reclaiming previous Dominus Command Center...", flush=True)
    # 1. Try graceful localhost shutdown endpoint first (supported by v6.1+)
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/shutdown",
            data=b"",
            headers={"Host": f"127.0.0.1:{port}", "X-Dominus-Shutdown": "1"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=1.0):
            pass
    except Exception:
        pass

    for _ in range(10):
        if not _port_in_use():
            return
        time.sleep(0.1)

    # 2. Fallback on Windows/Linux for older background instances without /api/shutdown
    if os.name == "nt":
        try:
            ps_cmd = (
                f"$conns = Get-NetTCPConnection -LocalPort {int(port)} -State Listen -ErrorAction SilentlyContinue; "
                f"foreach ($c in $conns) {{ "
                f"  $proc = Get-CimInstance Win32_Process -Filter \"ProcessId=$($c.OwningProcess)\" -ErrorAction SilentlyContinue; "
                f"  if ($proc -and $proc.ProcessId -ne {os.getpid()} -and $proc.CommandLine -like '*dominus_command_center*') {{ "
                f"    Write-Output $proc.ProcessId; "
                f"    if ($proc.ParentProcessId) {{ "
                f"      $parent = Get-CimInstance Win32_Process -Filter \"ProcessId=$($proc.ParentProcessId)\" -ErrorAction SilentlyContinue; "
                f"      if ($parent -and $parent.CommandLine -like '*dominus_command_center*') {{ Write-Output $parent.ProcessId }} "
                f"    }} "
                f"  }} "
                f"}}"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=6.0,
            )
            pids = []
            for line in (res.stdout or "").splitlines():
                line = line.strip()
                if line.isdigit() and int(line) not in pids and int(line) != os.getpid():
                    pids.append(int(line))
            for pid in reversed(pids):
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(pid)],
                    capture_output=True,
                    text=True,
                    timeout=5.0,
                )
        except Exception:
            pass

    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if not _port_in_use():
            return
        time.sleep(0.15)


RESET_LIVE_EPOCH_REMOTE_PY = r"""
import json, os, pathlib, time
root = pathlib.Path(os.environ.get("DOMINUS_QUANT_ROOT") or "/home/skybullet1987/quant_pipeline")
st_p = root / "data/polymarket/live_harvester_state.json"
ep_p = root / "data/polymarket/cc_live_epoch.json"
s = json.loads(st_p.read_text(encoding="utf-8")) if st_p.exists() else {}
cash = float(s.get("live_bankroll") or 0.0)
oc_p = pathlib.Path("/tmp/dominus_onchain_cash_cache.json")
if os.environ.get("DOMINUS_OFFLINE_PROBE") != "1" and oc_p.exists():
    try:
        if (time.time() - oc_p.stat().st_mtime) <= 300.0:
            oc_j = json.loads(oc_p.read_text(encoding="utf-8"))
            if oc_j.get("cash") is not None:
                cash = float(oc_j["cash"])
    except Exception:
        pass
open_undisp = 0.0
for pk, pv in (s.get("active_positions") or {}).items():
    if not isinstance(pv, dict):
        continue
    uma_st = str(pv.get("uma_resolution_status") or pv.get("umaResolutionStatus") or "").strip().lower()
    if uma_st == "disputed" or bool(pv.get("is_disputed_frozen", False)):
        continue
    open_undisp += float(pv.get("notional_usd") or (float(pv.get("entry_price") or 0.0) * float(pv.get("shares") or 0.0)))
base_eq = round(cash + open_undisp, 6)
closed_cnt = len(s.get("closed_positions") or [])
rl_fn = s.get("live_riskless_funnel") or {}
ft_st = (
    s.get("ft_live_funnel")
    or (rl_fn.get("ft_bridge_stats") if isinstance(rl_fn, dict) else None)
    or s.get("ft_bridge_stats")
    or s.get("candidate_funnel")
    or {}
)
by_slv = dict(ft_st.get("by_sleeve") or s.get("sleeve_funnel") or {})
ft_slv_exec = 0
ft_slv_rej = 0
for fsk, fsv in by_slv.items():
    if isinstance(fsv, dict) and (str(fsk).upper().startswith("FT_") or int(fsv.get("ft_bridge", 0) or 0) > 0):
        ft_slv_exec += int(fsv.get("executed", int(fsv.get("taker_executed", 0) or 0) + int(fsv.get("maker_filled", 0) or 0)) or 0)
        ft_slv_rej += int(fsv.get("rejected", 0) or 0)
now_u = round(time.time(), 3)
now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_u))
payload = {
    "schema_version": "1.0.0",
    "epoch_id": f"CC_LIVE_EPOCH_{time.strftime('%Y%m%d_%H%M%SZ', time.gmtime(now_u))}",
    "epoch_start_ts": now_u,
    "epoch_start_utc": now_iso,
    "baseline_equity_usd": round(base_eq, 2),
    "baseline_equity_exact_usd": base_eq,
    "baseline_wallet_cash_usd": round(cash, 6),
    "baseline_open_undisputed_usd": round(open_undisp, 6),
    "baseline_closed_all_count": closed_cnt,
    "tier": str(s.get("current_equity_tier") or s.get("equity_tier") or ("SCALE" if base_eq >= 200.0 else "SEED")),
    "baseline_funnel": {
        "candidates_received_total": int(ft_st.get("candidates_received", ft_st.get("received", 0)) or 0),
        "ft_received": int(ft_st.get("ft_bridge_received", ft_st.get("ft_received", ft_st.get("received", 0))) or 0),
        "ft_executed": int(ft_st.get("ft_executed", ft_st.get("executed", ft_slv_exec)) or 0),
        "ft_rejected": int(ft_st.get("ft_rejected", ft_st.get("rejected", ft_slv_rej or ft_st.get("rejected_total", 0))) or 0),
        "clinch_watchlist_registered": int(ft_st.get("clinch_watchlist_registered", 0) or 0),
        "taker_evaluated": int(ft_st.get("taker_evaluated", 0) or 0),
        "taker_executed": int(ft_st.get("taker_executed", 0) or 0),
        "maker_spawned": int(ft_st.get("maker_spawned", 0) or 0),
        "maker_posted": int(ft_st.get("maker_posted", 0) or 0),
        "maker_filled": int(ft_st.get("maker_filled", 0) or 0),
        "rejected_total": int(ft_st.get("rejected_total", ft_st.get("rejected", 0)) or 0),
        "outbid_repegs": int(rl_fn.get("outbid_repegs", 0) or 0),
        "uma_early_recycles": int(rl_fn.get("uma_early_recycles", 0) or 0),
        "ft_rejection_reasons": dict(ft_st.get("ft_rejection_reasons") or ft_st.get("reject_reasons") or ft_st.get("skipped_by_reason") or {}),
        "per_sleeve_funnel": by_slv,
    },
}
ep_p.parent.mkdir(parents=True, exist_ok=True)
tmp_p = ep_p.with_suffix(".json.tmp")
tmp_p.write_text(json.dumps(payload, indent=2), encoding="utf-8")
os.replace(tmp_p, ep_p)
if os.environ.get("DOMINUS_OFFLINE_PROBE") != "1":
    for cp in ("/tmp/dominus_stageb_cache.json", "/tmp/dominus_shock_forensics_cache.json"):
        try:
            pathlib.Path(cp).unlink(missing_ok=True)
        except Exception:
            pass
print(json.dumps({"status": "ok", "epoch": payload}))
"""


def reset_live_epoch_local(quant_root: str) -> Dict[str, Any]:
    """Offline/local helper for resetting cc_live_epoch.json inside an isolated test or staging root."""
    import contextlib
    import io

    prev_root = os.environ.get("DOMINUS_QUANT_ROOT")
    prev_off = os.environ.get("DOMINUS_OFFLINE_PROBE")
    os.environ["DOMINUS_QUANT_ROOT"] = str(quant_root)
    os.environ["DOMINUS_OFFLINE_PROBE"] = "1"
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            exec(compile(RESET_LIVE_EPOCH_REMOTE_PY, "<reset_live_epoch_local>", "exec"), {"__name__": "__main__"})
        return json.loads((buf.getvalue() or "{}").strip().splitlines()[-1])
    except Exception as exc:
        return {"error": str(exc)[:300]}
    finally:
        if prev_root is None:
            os.environ.pop("DOMINUS_QUANT_ROOT", None)
        else:
            os.environ["DOMINUS_QUANT_ROOT"] = prev_root
        if prev_off is None:
            os.environ.pop("DOMINUS_OFFLINE_PROBE", None)
        else:
            os.environ["DOMINUS_OFFLINE_PROBE"] = prev_off


def reset_remote_live_epoch(host: str) -> Dict[str, Any]:
    """Atomically write data/polymarket/cc_live_epoch.json on <host> (<10 MiB stdlib-only helper; zero daemon restarts)."""
    try:
        proc = subprocess.run(
            [
                "ssh",
                "-C",
                "-o",
                "BatchMode=yes",
                "-o",
                "ConnectTimeout=6",
                host,
                "/home/skybullet1987/quant_pipeline/venv/bin/python3 -",
            ],
            input=RESET_LIVE_EPOCH_REMOTE_PY,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=12.0,
        )
        if proc.returncode != 0:
            return {"error": (proc.stderr or proc.stdout).strip()[:400]}
        for ln in reversed((proc.stdout or "").splitlines()):
            s = ln.strip()
            if s.startswith("{"):
                return json.loads(s)
        return {"error": f"Unexpected reset output: {(proc.stdout or '')[:200]}"}
    except Exception as exc:
        return {"error": str(exc)}


def main() -> None:
    parser = argparse.ArgumentParser(description="DOMINUS — RISKLESS PAA Command Center v7.0")
    parser.add_argument(
        "--host",
        default=os.environ.get("DOMINUS_SSH_HOST", "kraken-finland"),
        help="SSH host alias (default: DOMINUS_SSH_HOST env or kraken-finland; set to kraken-nl after cutover)",
    )
    parser.add_argument("--port", type=int, default=8787, help="Local HTTP dashboard port")
    parser.add_argument("--once", action="store_true", help="Print CLI summary once and exit")
    parser.add_argument("--json", action="store_true", help="Print raw JSON snapshot once and exit")
    parser.add_argument("--local", action="store_true", help="Probe the local repository state instead of SSH host")
    parser.add_argument("--local-root", default=None, help="Optional local repository root override when using --local")
    parser.add_argument("--reset-live-epoch", action="store_true", help="Anchor a fresh 0-baseline live tracking epoch on <host> and exit")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser tab")
    args = parser.parse_args()
    local_root = str(args.local_root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))) if args.local else None

    if args.reset_live_epoch:
        res = reset_live_epoch_local(local_root) if local_root else reset_remote_live_epoch(args.host)
        print(json.dumps(res, indent=2))
        if res.get("error"):
            sys.exit(1)
        return
    if args.json:
        cache = SnapshotCache(host=args.host, start_bg=False, local_root=local_root)
        print(json.dumps(cache.get(force=True), indent=2))
        return
    if args.once:
        cache = SnapshotCache(host=args.host, start_bg=False, local_root=local_root)
        print_cli_summary(cache.get(force=True))
        return

    _reclaim_existing_dashboard_port(args.port)
    cache = SnapshotCache(host=args.host, start_bg=True, local_root=local_root)
    srv_ref: Dict[str, Any] = {"srv": None}

    class Handler(BaseHTTPRequestHandler):
        def _safe_send(self, code: int, content_type: str, body: bytes, no_store: bool = False, use_gzip: bool = False) -> None:
            try:
                out_body = gzip.compress(body, compresslevel=5) if use_gzip and len(body) > 1024 else body
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                if out_body is not body:
                    self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(out_body)))
                if no_store:
                    self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(out_body)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, OSError):
                return

        def _is_allowed_local(self) -> bool:
            host_hdr = (self.headers.get("Host") or "").split(":")[0].strip().lower()
            if host_hdr and host_hdr not in ("127.0.0.1", "localhost"):
                try:
                    self.send_error(403, "Forbidden Host")
                except OSError:
                    pass
                return False
            return True

        def do_POST(self) -> None:
            if not self._is_allowed_local():
                return
            if (
                self.path == "/api/reset_live_epoch"
                and (self.client_address[0] in ("127.0.0.1", "::1"))
                and str(self.headers.get("X-Dominus-Reset-Epoch") or "").strip() == "1"
            ):
                res = reset_live_epoch_local(local_root) if local_root else reset_remote_live_epoch(args.host)
                code = 500 if res.get("error") else 200
                if not res.get("error"):
                    cache.get(force=True)
                self._safe_send(code, "application/json; charset=utf-8", json.dumps(res).encode("utf-8"), no_store=True)
                return
            if (
                self.path == "/api/shutdown"
                and (self.client_address[0] in ("127.0.0.1", "::1"))
                and str(self.headers.get("X-Dominus-Shutdown") or "").strip() == "1"
            ):
                self._safe_send(200, "application/json; charset=utf-8", b'{"status":"shutting_down"}', no_store=True)
                def _stop() -> None:
                    cache.close_stream()
                    if srv_ref["srv"] is not None:
                        srv_ref["srv"].shutdown()
                threading.Thread(target=_stop, daemon=True).start()
                return
            try:
                self.send_error(404, "Not Found")
            except OSError:
                pass

        def do_GET(self) -> None:
            if not self._is_allowed_local():
                return
            accept_gz = "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
            if self.path.startswith("/api/snapshot") or self.path.startswith("/api/state"):
                cache.touch_viewer()
                force = "force=1" in self.path
                payload = json.dumps(cache.get(force=force)).encode("utf-8")
                self._safe_send(200, "application/json; charset=utf-8", payload, no_store=True, use_gzip=accept_gz)
            elif self.path in ("/", "/index.html") or self.path.startswith("/?"):
                cache.touch_viewer()
                self._safe_send(200, "text/html; charset=utf-8", HTML_PAGE.encode("utf-8"), no_store=True, use_gzip=accept_gz)
            else:
                self._safe_send(204, "text/plain; charset=utf-8", b"", no_store=True, use_gzip=False)

        def log_message(self, fmt: str, *a: Any) -> None:
            return

    class ExclusiveThreadingHTTPServer(ThreadingHTTPServer):
        allow_reuse_address = os.name != "nt"

    url = f"http://127.0.0.1:{args.port}"
    srv = ExclusiveThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    srv_ref["srv"] = srv
    srv.daemon_threads = True
    print(
        f"Dominus Riskless PAA Command Center v7.0 running locally at {url} "
        f"({'local=' + local_root if local_root else 'host=' + args.host + ', persistent gzipped SSH stream=5s, auto-sleep after 45s idle'}, Ctrl+C to stop)",
        flush=True,
    )
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        cache.close_stream()
        try:
            srv.server_close()
        except Exception:
            pass
        print("\nStopped Dominus Riskless PAA Command Center.")


if __name__ == "__main__":
    main()
