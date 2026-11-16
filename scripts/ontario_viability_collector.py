#!/usr/bin/env python3
"""
Ontario Full-Universe Read-Only Market-Data & Paper-Fill Viability Collector.

100% READ-ONLY local market-data ingestion, L2 VWAP latency-decay arbitrage
simulation, SQLite WAL telemetry compaction, secret hot-reload provisioning,
and embedded loopback HTTP Viability Dashboard (`127.0.0.1:8788`).
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
from ctypes import wintypes
import gc
import json
import os
from pathlib import Path
import signal
import sys
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.ontario_viability.ca_crypto_arb_engine import CanadianCryptoArbEngine
from src.ontario_viability.on_event_and_sports_engine import OntarioEventAndSportsEngine
from src.ontario_viability.telemetry_store import (
    DEFAULT_DB_PATH,
    DEFAULT_ENV_PATH,
    OntarioTelemetryStore,
    ensure_ontario_env_template,
    generate_stx_ed25519_keypair,
    load_ontario_env,
    provision_ontario_secret_interactive,
    save_ontario_secrets,
)

DEFAULT_HEARTBEAT_PATH = REPO_ROOT / "data" / "ontario_viability" / "collector_heartbeat.json"
CANONICAL_VENUES = ("KRAKEN_CA", "NDAX", "STX_ON", "FORECASTEX", "KALSHI")
STANDARD_CLIPS = (100.0, 500.0, 2000.0)
STANDARD_CURRENCIES = ("CAD", "USD")


def _configure_stdio_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _resolve_repo_path(path_like: Path | str) -> Path:
    p = Path(path_like)
    return p if p.is_absolute() else (REPO_ROOT / p)


def _get_process_rss_mib() -> float:
    """Returns current process RSS / WorkingSetSize in MiB using stdlib only."""
    try:
        if sys.platform == "win32":

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            pmc = PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
            get_cur_proc = ctypes.windll.kernel32.GetCurrentProcess
            get_cur_proc.restype = wintypes.HANDLE
            handle = get_cur_proc()
            ok = False
            k32_fn = getattr(ctypes.windll.kernel32, "K32GetProcessMemoryInfo", None)
            if k32_fn is not None:
                k32_fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
                k32_fn.restype = wintypes.BOOL
                ok = bool(k32_fn(handle, ctypes.byref(pmc), pmc.cb))
            if not ok and hasattr(ctypes.windll, "psapi"):
                ps_fn = ctypes.windll.psapi.GetProcessMemoryInfo
                ps_fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
                ps_fn.restype = wintypes.BOOL
                ok = bool(ps_fn(handle, ctypes.byref(pmc), pmc.cb))
            if ok and pmc.WorkingSetSize > 0:
                return float(pmc.WorkingSetSize) / (1024.0 * 1024.0)
        else:
            status_file = Path("/proc/self/status")
            if status_file.exists():
                for line in status_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.startswith("VmRSS:"):
                        parts = line.split()
                        if len(parts) >= 2:
                            return float(parts[1]) / 1024.0
    except Exception:
        pass
    return 0.0


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    try:
        if sys.platform == "win32":
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not handle:
                return False
            try:
                exit_code = wintypes.DWORD()
                if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return int(exit_code.value) == STILL_ACTIVE
                return True
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
        else:
            os.kill(pid, 0)
            return True
    except Exception:
        return False


def _write_heartbeat(
    heartbeat_path: Path,
    payload: dict[str, Any],
) -> None:
    try:
        heartbeat_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = heartbeat_path.with_name(f"{heartbeat_path.name}.{os.getpid()}.tmp")
        tmp_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp_path, heartbeat_path)
    except Exception:
        pass


def _read_heartbeat(heartbeat_path: Path) -> dict[str, Any] | None:
    try:
        if heartbeat_path.exists():
            data = json.loads(heartbeat_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return None


def _get_db_size_mib(db_path: Path) -> float:
    total = 0
    for suffix in ("", "-wal", "-shm"):
        cand = Path(f"{db_path}{suffix}")
        try:
            if cand.exists():
                total += cand.stat().st_size
        except Exception:
            pass
    return float(total) / (1024.0 * 1024.0)


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None:
            return default
        return float(val)
    except Exception:
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        if val is None:
            return default
        return int(val)
    except Exception:
        return default


def _normalize_viability_payload(
    raw_summary: dict[str, Any],
    crypto_live: dict[str, Any] | None = None,
    event_live: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalizes store.get_viability_summary() + live engine RAM summaries into stable UI/CLI structures."""
    crypto_live = crypto_live if isinstance(crypto_live, dict) else {}
    event_live = event_live if isinstance(event_live, dict) else {}

    raw_venues = raw_summary.get("venues") or []
    venue_by_name: dict[str, dict[str, Any]] = {}
    if isinstance(raw_venues, dict):
        for k, v in raw_venues.items():
            if isinstance(v, dict):
                venue_by_name[str(k).upper()] = dict(v, venue=str(k).upper())
    elif isinstance(raw_venues, list):
        for item in raw_venues:
            if isinstance(item, dict) and item.get("venue"):
                vname = str(item["venue"]).upper()
                venue_by_name[vname] = dict(item)

    # Overlay live engine venue maps if exposed in RAM summaries
    for live_blob in (crypto_live, event_live):
        live_venues = live_blob.get("venues")
        if isinstance(live_venues, dict):
            for vname_raw, vinfo in live_venues.items():
                if not isinstance(vinfo, dict):
                    continue
                vname = str(vname_raw).upper()
                merged = dict(venue_by_name.get(vname, {"venue": vname}))
                for k, v in vinfo.items():
                    if v is not None:
                        merged[k] = v
                venue_by_name[vname] = merged

    ordered_names = list(CANONICAL_VENUES) + [
        k for k in sorted(venue_by_name.keys()) if k not in CANONICAL_VENUES
    ]
    venues_out: list[dict[str, Any]] = []
    for vname in ordered_names:
        v = venue_by_name.get(vname, {})
        venues_out.append(
            {
                "venue": vname,
                "ts_ms": _safe_int(v.get("ts_ms")),
                "mode": str(v.get("mode") or ("UNINITIALIZED" if not v else "PUBLIC_READONLY")),
                "discovered_instruments": _safe_int(v.get("discovered_instruments")),
                "hydrated_orderbooks": _safe_int(v.get("hydrated_orderbooks")),
                "ws_connected": bool(v.get("ws_connected", False)),
                "authenticated": bool(v.get("authenticated", False)),
                "frames_received": _safe_int(v.get("frames_received")),
                "signals_emitted": _safe_int(v.get("signals_emitted")),
                "last_error": str(v.get("last_error") or ""),
            }
        )

    raw_grad = raw_summary.get("graduation_168h") or {}
    if not isinstance(raw_grad, dict):
        raw_grad = {}
    elapsed_hours = _safe_float(raw_grad.get("elapsed_hours"), 0.0)
    pct_168h = _safe_float(
        raw_grad.get("pct_of_168h"),
        min(100.0, (elapsed_hours / 168.0) * 100.0) if elapsed_hours > 0 else 0.0,
    )
    grad_out = {
        "first_ts_ms": _safe_int(raw_grad.get("first_ts_ms"), 0),
        "elapsed_hours": round(elapsed_hours, 4),
        "pct_of_168h": round(pct_168h, 2),
        "ready_for_capital_review": bool(raw_grad.get("ready_for_capital_review", elapsed_hours >= 168.0)),
    }

    raw_totals = raw_summary.get("totals") or {}
    if not isinstance(raw_totals, dict):
        raw_totals = {}
    sum_disc = sum(v["discovered_instruments"] for v in venues_out)
    sum_hyd = sum(v["hydrated_orderbooks"] for v in venues_out)
    sum_frames = sum(v["frames_received"] for v in venues_out)
    totals_out = {
        "discovered_instruments": max(_safe_int(raw_totals.get("discovered_instruments")), sum_disc),
        "hydrated_orderbooks": max(_safe_int(raw_totals.get("hydrated_orderbooks")), sum_hyd),
        "total_frames_received": sum_frames,
        "total_signals": _safe_int(raw_totals.get("total_signals")),
        "positive_0ms_signals": _safe_int(raw_totals.get("positive_0ms_signals")),
        "positive_50ms_signals": _safe_int(raw_totals.get("positive_50ms_signals")),
        "positive_150ms_signals": _safe_int(raw_totals.get("positive_150ms_signals")),
    }

    # Normalize profit_by_clip across list or nested dict shapes
    raw_pbc = raw_summary.get("profit_by_clip") or []
    clip_map: dict[tuple[str, float], dict[str, Any]] = {}

    def _ingest_clip_entry(ccy: str, clip_val: float, entry: dict[str, Any]) -> None:
        key = (str(ccy).upper(), round(float(clip_val), 2))
        p0 = _safe_float(entry.get("net_profit_0ms", entry.get("sum_net_profit_0ms", 0.0)))
        p50 = _safe_float(entry.get("net_profit_50ms", entry.get("sum_net_profit_50ms", 0.0)))
        p150 = _safe_float(entry.get("net_profit_150ms", entry.get("sum_net_profit_150ms", 0.0)))
        eff_hours = max(elapsed_hours, 1.0 / 60.0) if (p0 != 0.0 or p50 != 0.0 or p150 != 0.0) else max(elapsed_hours, 1.0)
        daily_50 = _safe_float(
            entry.get("daily_rate_50ms", entry.get("daily_profit_50ms", entry.get("daily_rate"))),
            (p50 / eff_hours) * 24.0 if elapsed_hours > 0 else 0.0,
        )
        annual_50 = _safe_float(
            entry.get("annualized_rate_50ms", entry.get("annualized_profit_50ms", entry.get("annualized_rate"))),
            daily_50 * 365.0,
        )
        cnt = _safe_int(entry.get("signal_count", entry.get("count", entry.get("positive_signals", 0))))
        clip_map[key] = {
            "currency": key[0],
            "clip_notional": key[1],
            "signal_count": cnt,
            "net_profit_0ms": round(p0, 4),
            "net_profit_50ms": round(p50, 4),
            "net_profit_150ms": round(p150, 4),
            "daily_rate_50ms": round(daily_50, 4),
            "annualized_rate_50ms": round(annual_50, 2),
        }

    if isinstance(raw_pbc, list):
        for row in raw_pbc:
            if isinstance(row, dict) and row.get("currency") is not None and row.get("clip_notional") is not None:
                _ingest_clip_entry(str(row["currency"]), _safe_float(row["clip_notional"]), row)
    elif isinstance(raw_pbc, dict):
        for k1, v1 in raw_pbc.items():
            if isinstance(v1, dict):
                if "net_profit_0ms" in v1 or "net_profit_50ms" in v1 or "sum_net_profit_50ms" in v1:
                    ccy = str(v1.get("currency") or k1.split("_")[0]).upper()
                    clip_v = _safe_float(
                        v1.get("clip_notional"),
                        _safe_float(k1.split("_")[-1], 100.0),
                    )
                    _ingest_clip_entry(ccy, clip_v, v1)
                else:
                    for k2, v2 in v1.items():
                        if isinstance(v2, dict):
                            _ingest_clip_entry(str(k1), _safe_float(k2), v2)

    for ccy in STANDARD_CURRENCIES:
        for clip_val in STANDARD_CLIPS:
            key = (ccy, round(clip_val, 2))
            if key not in clip_map:
                clip_map[key] = {
                    "currency": ccy,
                    "clip_notional": round(clip_val, 2),
                    "signal_count": 0,
                    "net_profit_0ms": 0.0,
                    "net_profit_50ms": 0.0,
                    "net_profit_150ms": 0.0,
                    "daily_rate_50ms": 0.0,
                    "annualized_rate_50ms": 0.0,
                }

    profit_rows = sorted(clip_map.values(), key=lambda r: (r["currency"], r["clip_notional"]))

    raw_top = raw_summary.get("top_opportunities") or []
    top_out: list[dict[str, Any]] = []
    if isinstance(raw_top, list):
        for row in raw_top[:25]:
            if not isinstance(row, dict):
                continue
            top_out.append(
                {
                    "engine": str(row.get("engine") or ""),
                    "strategy_code": str(row.get("strategy_code") or ""),
                    "symbol_or_event": str(row.get("symbol_or_event") or ""),
                    "currency": str(row.get("currency") or ""),
                    "count": _safe_int(row.get("count", row.get("signal_count", 0))),
                    "best_net_edge_bps_0ms": round(
                        _safe_float(
                            row.get(
                                "best_net_edge_bps_0ms",
                                row.get("max_net_edge_bps_0ms", row.get("best_net_edge_bps_50ms", 0.0)),
                            )
                        ),
                        2,
                    ),
                    "best_net_edge_bps_50ms": round(
                        _safe_float(
                            row.get(
                                "best_net_edge_bps_50ms",
                                row.get("max_net_edge_bps_50ms", row.get("best_edge_bps_50ms", 0.0)),
                            )
                        ),
                        2,
                    ),
                    "avg_net_edge_bps_50ms": round(
                        _safe_float(
                            row.get("avg_net_edge_bps_50ms", row.get("avg_edge_bps_50ms", 0.0))
                        ),
                        2,
                    ),
                    "sum_net_profit_50ms": round(
                        _safe_float(
                            row.get(
                                "sum_net_profit_50ms",
                                row.get("total_net_profit_50ms", row.get("net_profit_50ms", 0.0)),
                            )
                        ),
                        4,
                    ),
                }
            )

    return {
        "venues": venues_out,
        "totals": totals_out,
        "profit_by_clip": profit_rows,
        "top_opportunities": top_out,
        "graduation_168h": grad_out,
    }


DASHBOARD_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Dominus Ontario Viability Collector (CA-ON Read-Only)</title>
  <style>
    :root {
      --bg: #090d16;
      --panel: #111827;
      --panel-alt: #172033;
      --border: #24324b;
      --text: #e5edf8;
      --muted: #8ea0be;
      --accent: #38bdf8;
      --green: #10b981;
      --amber: #f59e0b;
      --red: #ef4444;
      --mono: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
      --sans: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 20px 24px 48px;
      background: radial-gradient(circle at top right, #13203a 0%, var(--bg) 45%);
      color: var(--text);
      font-family: var(--sans);
      line-height: 1.45;
    }
    .wrap { max-width: 1440px; margin: 0 auto; }
    header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 14px;
      padding-bottom: 16px;
      border-bottom: 1px solid var(--border);
      margin-bottom: 18px;
    }
    h1 { margin: 0; font-size: 1.35rem; letter-spacing: 0.02em; }
    .sub { color: var(--muted); font-size: 0.85rem; margin-top: 4px; }
    .toolbar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 4px 10px;
      border-radius: 999px;
      font-size: 0.76rem;
      font-weight: 600;
      font-family: var(--mono);
      border: 1px solid var(--border);
      background: var(--panel);
    }
    .pill.ok { color: #34d399; border-color: rgba(16,185,129,0.45); background: rgba(16,185,129,0.1); }
    .pill.warn { color: #fbbf24; border-color: rgba(245,158,11,0.45); background: rgba(245,158,11,0.1); }
    .pill.err { color: #f87171; border-color: rgba(239,68,68,0.45); background: rgba(239,68,68,0.1); }
    button {
      background: var(--panel-alt);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 6px 12px;
      font-size: 0.8rem;
      cursor: pointer;
      transition: border-color 0.15s, background 0.15s;
    }
    button:hover { border-color: var(--accent); background: #1e2b45; }
    button:disabled { opacity: 0.55; cursor: wait; }
    .btn-primary {
      background: linear-gradient(135deg, #0284c7, #0ea5e9);
      border-color: #38bdf8;
      color: #ffffff;
      font-weight: 600;
      padding: 8px 16px;
    }
    .btn-primary:hover { background: linear-gradient(135deg, #0369a1, #0284c7); border-color: #7dd3fc; }
    .stx-card {
      background: linear-gradient(180deg, rgba(23, 32, 51, 0.96) 0%, rgba(17, 24, 39, 0.95) 100%);
      border: 1px solid rgba(56, 189, 248, 0.42);
      border-radius: 10px;
      padding: 15px 18px;
      margin-bottom: 18px;
      box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3);
    }
    .form-grid {
      display: grid;
      grid-template-columns: 1fr 1.25fr;
      gap: 14px;
      margin-top: 10px;
    }
    @media (max-width: 960px) { .form-grid { grid-template-columns: 1fr; } }
    .field-label {
      display: block;
      font-size: 0.78rem;
      font-weight: 600;
      color: #cfe0fc;
      margin-bottom: 5px;
    }
    .input-row { display: flex; gap: 8px; align-items: stretch; }
    .stx-input, .stx-textarea {
      width: 100%;
      background: #080c14;
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 8px 10px;
      font-family: var(--mono);
      font-size: 0.8rem;
    }
    .stx-input:focus, .stx-textarea:focus {
      outline: none;
      border-color: var(--accent);
      box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.18);
    }
    .stx-textarea { resize: vertical; min-height: 40px; }
    .action-row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-top: 12px;
    }
    .action-btns { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
    .status-banner {
      margin-top: 12px;
      padding: 10px 12px;
      border-radius: 8px;
      font-size: 0.82rem;
      font-family: var(--mono);
      border: 1px solid var(--border);
    }
    .status-banner.ok {
      color: #6ee7b7;
      background: rgba(16, 185, 129, 0.12);
      border-color: rgba(16, 185, 129, 0.45);
    }
    .status-banner.err {
      color: #fca5a5;
      background: rgba(239, 68, 68, 0.12);
      border-color: rgba(239, 68, 68, 0.45);
    }
    .kpis {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 12px;
      margin-bottom: 18px;
    }
    .card {
      background: rgba(17, 24, 39, 0.92);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px 16px;
      box-shadow: 0 6px 20px rgba(0, 0, 0, 0.25);
    }
    .kpi-label { color: var(--muted); font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.06em; }
    .kpi-val { font-family: var(--mono); font-size: 1.45rem; font-weight: 700; margin-top: 4px; }
    .kpi-foot { color: var(--muted); font-size: 0.76rem; margin-top: 4px; font-family: var(--mono); }
    .grid-2 {
      display: grid;
      grid-template-columns: 2fr 1fr;
      gap: 16px;
      margin-bottom: 16px;
    }
    @media (max-width: 1050px) { .grid-2 { grid-template-columns: 1fr; } }
    h2 {
      margin: 0 0 12px;
      font-size: 0.98rem;
      letter-spacing: 0.03em;
      color: #cfe0fc;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    table { width: 100%; border-collapse: collapse; font-size: 0.83rem; }
    th, td {
      padding: 8px 10px;
      text-align: left;
      border-bottom: 1px solid rgba(36, 50, 75, 0.7);
    }
    th {
      color: var(--muted);
      font-weight: 600;
      font-size: 0.74rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }
    td.num, th.num { text-align: right; font-family: var(--mono); }
    .mono { font-family: var(--mono); }
    .pos { color: #34d399; font-weight: 600; }
    .near { color: #fbbf24; }
    .neg { color: var(--muted); }
    .meter-bg {
      width: 100%;
      height: 14px;
      background: #0b1120;
      border: 1px solid var(--border);
      border-radius: 999px;
      overflow: hidden;
      margin: 8px 0 10px;
    }
    .meter-fill {
      height: 100%;
      background: linear-gradient(90deg, #0284c7, #10b981);
      width: 0%;
      transition: width 0.35s ease;
    }
    .cmd-box {
      background: #080c14;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 12px;
      margin-top: 10px;
    }
    .cmd-title { font-size: 0.76rem; color: var(--muted); margin-bottom: 6px; display: flex; justify-content: space-between; align-items: center; }
    .cmd-code {
      font-family: var(--mono);
      font-size: 0.76rem;
      color: #7dd3fc;
      word-break: break-all;
      user-select: all;
    }
    .section-gap { margin-bottom: 16px; }
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>DOMINUS ONTARIO (CA-ON) FULL-UNIVERSE VIABILITY COLLECTOR</h1>
        <div class="sub">100% Read-Only L2 Orderbook Streaming &amp; Latency-Decayed Paper Arbitrage Simulator &bull; Zero Live Order Execution</div>
      </div>
      <div class="toolbar">
        <span id="conn-pill" class="pill ok">CONNECTING...</span>
        <span id="sys-pill" class="pill">PID -- &bull; RSS -- MiB</span>
        <button id="btn-toggle" type="button">Auto-Refresh: ON (5s)</button>
        <button id="btn-refresh" type="button">Refresh Now</button>
      </div>
    </header>

    <div class="stx-card">
      <h2 style="margin-bottom:6px;">
        <span>Connect STX Ontario API Key (Zero-Terminal Setup)</span>
        <span id="stx-card-pill" class="pill warn">AUTH_PENDING_STX_KEY</span>
      </h2>
      <div class="sub">
        Paste your read-only STX Ontario credential below (auto-detects single token, 32B/64B hex, Base64/PKCS#8 <code>MC4CAQAw...</code>, inline PEM, or file path) &mdash; or edit pre-created <code>.env.ontario</code> in Notepad/IDE and click <strong>Save &amp; Test</strong>.
        Active <code>.env.ontario</code> keys: <span id="stx-configured-keys" class="mono" style="color:#7dd3fc;">none</span>
      </div>
      <div class="form-grid">
        <div>
          <label class="field-label" for="stx-api-key-id">STX API Key ID / Token</label>
          <div class="input-row">
            <input id="stx-api-key-id" class="stx-input" type="password" autocomplete="off" spellcheck="false" placeholder="Paste STX API Key ID or Bearer Token..." />
            <button id="btn-toggle-stx-vis" type="button" style="min-width:64px;">Show</button>
          </div>
        </div>
        <div>
          <label class="field-label" for="stx-secret-key">STX Private Key / Secret (optional &mdash; paste hex, base64, PEM, or file path)</label>
          <textarea id="stx-secret-key" class="stx-textarea" rows="2" spellcheck="false" placeholder="Optional: 32B/64B hex, Base64/PKCS#8 (MC4CAQAw...), -----BEGIN PRIVATE KEY----- PEM, or key file path"></textarea>
        </div>
      </div>
      <div class="action-row">
        <div class="action-btns">
          <button id="btn-save-stx" class="btn-primary" type="button">Save &amp; Test STX Connection</button>
          <button id="btn-gen-stx-keypair" type="button">Generate Fresh STX Ed25519 Keypair</button>
        </div>
        <div class="sub">100% local loopback (<code>127.0.0.1</code>) &bull; Secrets never echoed or transmitted outside STX read-only GET/WS</div>
      </div>
      <div id="stx-status-banner" class="status-banner" style="display:none;"></div>
      <div id="stx-pubkey-box" class="cmd-box" style="display:none;">
        <div class="cmd-title">
          <span id="stx-pubkey-label">Generated STX Ed25519 Public Key (Base64) &mdash; auto-wired in .env.ontario</span>
          <button type="button" onclick="copyCmd('stx-pubkey-val', this)">Copy Public Key</button>
        </div>
        <div id="stx-pubkey-val" class="cmd-code"></div>
        <div id="stx-privkey-path" class="sub" style="margin-top:4px;"></div>
      </div>
    </div>

    <div class="kpis">
      <div class="card">
        <div class="kpi-label">Discovered Universe</div>
        <div id="kpi-disc" class="kpi-val">--</div>
        <div id="kpi-hyd" class="kpi-foot">Hydrated L2 Books: --</div>
      </div>
      <div class="card">
        <div class="kpi-label">Live WS Frames Processed</div>
        <div id="kpi-frames" class="kpi-val">--</div>
        <div id="kpi-uptime" class="kpi-foot">Daemon Uptime: --</div>
      </div>
      <div class="card">
        <div class="kpi-label">Signals Recorded (24h)</div>
        <div id="kpi-sigs" class="kpi-val">--</div>
        <div id="kpi-pos-0" class="kpi-foot">Net &gt; 0 @ 0ms: --</div>
      </div>
      <div class="card">
        <div class="kpi-label">Latency Survival (50ms / 150ms)</div>
        <div id="kpi-surv" class="kpi-val">-- / --</div>
        <div id="kpi-db" class="kpi-foot">SQLite WAL: -- MiB</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <h2>
          <span>(a) Venue Connection, Discovery &amp; Auth Status</span>
          <span class="sub" id="last-updated">--</span>
        </h2>
        <table>
          <thead>
            <tr>
              <th>Venue</th>
              <th>Mode</th>
              <th>Transport / Auth</th>
              <th class="num">Discovered</th>
              <th class="num">Hydrated Books</th>
              <th class="num">WS Frames</th>
              <th class="num">Signals</th>
              <th>Diagnostic</th>
            </tr>
          </thead>
          <tbody id="venue-tbody"></tbody>
        </table>
      </div>

      <div class="card">
        <h2>
          <span>(d) 168h Viability Graduation Meter</span>
          <span id="grad-badge" class="pill warn">COLLECTING</span>
        </h2>
        <div class="mono" style="font-size:0.86rem;">
          Elapsed: <strong id="grad-hours">0.00h</strong> / 168.0h (<span id="grad-pct">0.00%</span>)
        </div>
        <div class="meter-bg"><div id="grad-bar" class="meter-fill"></div></div>
        <div id="grad-first" class="sub" style="margin-bottom:10px;">First Telemetry Sample: --</div>

        <div style="border-top:1px solid var(--border); padding-top:10px;">
          <div style="font-size:0.82rem; font-weight:600; color:#cfe0fc;">Hot-Reload STX Ontario API Key (Zero Restart)</div>
          <div class="sub">Secrets use non-echoing <code>getpass</code> and auto-reload from <code>.env.ontario</code> within 30s:</div>
          <div class="cmd-box">
            <div class="cmd-title">
              <span>1. Generate STX Ed25519 Keypair (Optional)</span>
              <button type="button" onclick="copyCmd('cmd-keypair', this)">Copy</button>
            </div>
            <div id="cmd-keypair" class="cmd-code">.venv\\Scripts\\python.exe scripts/ontario_viability_collector.py --generate-stx-keypair</div>
          </div>
          <div class="cmd-box">
            <div class="cmd-title">
              <span>2. Provision STX_API_KEY_ID</span>
              <button type="button" onclick="copyCmd('cmd-stx', this)">Copy</button>
            </div>
            <div id="cmd-stx" class="cmd-code">.venv\\Scripts\\python.exe scripts/ontario_viability_collector.py --provision-secret STX_API_KEY_ID</div>
          </div>
        </div>
      </div>
    </div>

    <div class="card section-gap">
      <h2>
        <span>(b) Simulated Post-Fee Riskless Profit &amp; Latency Survival ($100, $500, $2,000 Clips in CAD &amp; USD)</span>
        <span class="sub">Exact Exchange Taker/Maker &amp; Parabolic Fee Curves Applied</span>
      </h2>
      <table>
        <thead>
          <tr>
            <th>Currency</th>
            <th class="num">Clip Size</th>
            <th class="num">Signals</th>
            <th class="num">Net Profit @ 0ms</th>
            <th class="num">Net Profit @ 50ms</th>
            <th class="num">Net Profit @ 150ms</th>
            <th class="num">50ms Survival %</th>
            <th class="num">Est. Daily (@50ms)</th>
            <th class="num">Est. Annualized (@50ms)</th>
          </tr>
        </thead>
        <tbody id="clip-tbody"></tbody>
      </table>
    </div>

    <div class="card section-gap">
      <h2>
        <span>(c) Top 25 Profitable &amp; Near-Arb Pairs / Events Leaderboard (24h Window)</span>
        <span class="sub">Ranked by 50ms Latency-Decayed Net Edge &amp; Cumulative Profit</span>
      </h2>
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Engine</th>
            <th>Strategy</th>
            <th>Pair / Event</th>
            <th>CCY</th>
            <th class="num">Samples</th>
            <th class="num">Best 0ms (bps)</th>
            <th class="num">Best 50ms (bps)</th>
            <th class="num">Avg 50ms (bps)</th>
            <th class="num">Cum Profit @ 50ms</th>
          </tr>
        </thead>
        <tbody id="top-tbody"></tbody>
      </table>
    </div>
  </div>

  <script>
    let autoRefresh = true;
    let timerId = null;

    function esc(v) {
      return String(v === null || v === undefined ? '' : v)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
    }

    function fmtNum(n, dec = 2) {
      const x = Number(n || 0);
      return x.toLocaleString(undefined, { minimumFractionDigits: dec, maximumFractionDigits: dec });
    }

    function fmtInt(n) {
      return Math.round(Number(n || 0)).toLocaleString();
    }

    function fmtUptime(sec) {
      const s = Math.max(0, Math.floor(Number(sec || 0)));
      const h = Math.floor(s / 3600);
      const m = Math.floor((s % 3600) / 60);
      const r = s % 60;
      return `${h}h ${m}m ${r}s`;
    }

    function copyCmd(elId, btn) {
      const txt = document.getElementById(elId).innerText;
      navigator.clipboard.writeText(txt).then(() => {
        const prev = btn.innerText;
        btn.innerText = 'Copied!';
        setTimeout(() => { btn.innerText = prev; }, 1400);
      });
    }

    async function refreshStatus() {
      const pill = document.getElementById('conn-pill');
      try {
        const res = await fetch('/api/status?hours=24', { cache: 'no-store' });
        if (!res.ok) throw new Error('HTTP ' + res.status);
        const data = await res.json();
        const norm = data.normalized || data;
        const totals = norm.totals || {};
        const venues = norm.venues || [];
        const clips = norm.profit_by_clip || [];
        const top = norm.top_opportunities || [];
        const grad = norm.graduation_168h || {};

        pill.className = 'pill ok';
        pill.innerText = 'LIVE STREAMING';
        document.getElementById('sys-pill').innerText =
          `PID ${data.pid || '--'} • RSS ${fmtNum(data.rss_mib, 1)} MiB`;
        document.getElementById('last-updated').innerText =
          'Updated ' + new Date(data.ts_ms || Date.now()).toLocaleTimeString();

        const cfgKeys = Array.isArray(data.configured_env_keys) ? data.configured_env_keys : [];
        document.getElementById('stx-configured-keys').innerText =
          cfgKeys.length ? cfgKeys.join(', ') : 'none (.env.ontario template ready)';
        const stxVenue = venues.find(v => v.venue === 'STX_ON') || {};
        const stxCardPill = document.getElementById('stx-card-pill');
        if (stxVenue.authenticated) {
          stxCardPill.className = 'pill ok';
          stxCardPill.innerText = `CONNECTED (${stxVenue.mode || 'LIVE'})`;
        } else if (stxVenue.last_error && !String(stxVenue.mode || '').includes('PENDING')) {
          stxCardPill.className = 'pill err';
          stxCardPill.innerText = stxVenue.mode || 'AUTH REJECTED';
        } else {
          stxCardPill.className = 'pill warn';
          stxCardPill.innerText = stxVenue.mode || 'AUTH_PENDING_STX_KEY';
        }

        document.getElementById('kpi-disc').innerText = fmtInt(totals.discovered_instruments);
        document.getElementById('kpi-hyd').innerText = 'Hydrated L2 Books: ' + fmtInt(totals.hydrated_orderbooks);
        document.getElementById('kpi-frames').innerText = fmtInt(totals.total_frames_received);
        document.getElementById('kpi-uptime').innerText = 'Daemon Uptime: ' + fmtUptime(data.uptime_sec);
        document.getElementById('kpi-sigs').innerText = fmtInt(totals.total_signals);
        document.getElementById('kpi-pos-0').innerText = 'Net > 0 @ 0ms: ' + fmtInt(totals.positive_0ms_signals);
        document.getElementById('kpi-surv').innerText =
          `${fmtInt(totals.positive_50ms_signals)} / ${fmtInt(totals.positive_150ms_signals)}`;
        document.getElementById('kpi-db').innerText = `SQLite WAL: ${fmtNum(data.db_size_mib, 2)} MiB`;

        document.getElementById('venue-tbody').innerHTML = venues.map(v => {
          const mode = String(v.mode || '');
          const isPending = mode.includes('PENDING') || mode.includes('UNINIT');
          const hasErr = Boolean(v.last_error);
          let badgeCls = 'ok';
          if (hasErr && !v.hydrated_orderbooks) badgeCls = 'err';
          else if (isPending) badgeCls = 'warn';
          const wsTxt = v.ws_connected ? 'WS LIVE' : (v.hydrated_orderbooks > 0 ? 'REST READY' : 'STANDBY');
          const authTxt = v.authenticated ? 'AUTH' : 'PUBLIC';
          return `<tr>
            <td class="mono"><strong>${esc(v.venue)}</strong></td>
            <td><span class="pill ${badgeCls}">${esc(mode)}</span></td>
            <td class="mono">${esc(wsTxt)} / ${esc(authTxt)}</td>
            <td class="num">${fmtInt(v.discovered_instruments)}</td>
            <td class="num">${fmtInt(v.hydrated_orderbooks)}</td>
            <td class="num">${fmtInt(v.frames_received)}</td>
            <td class="num">${fmtInt(v.signals_emitted)}</td>
            <td class="sub" style="max-width:260px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${esc(v.last_error)}">${esc(v.last_error || 'OK')}</td>
          </tr>`;
        }).join('');

        const pct = Math.min(100, Math.max(0, Number(grad.pct_of_168h || 0)));
        document.getElementById('grad-hours').innerText = fmtNum(grad.elapsed_hours, 2) + 'h';
        document.getElementById('grad-pct').innerText = fmtNum(pct, 2) + '%';
        document.getElementById('grad-bar').style.width = pct + '%';
        const gBadge = document.getElementById('grad-badge');
        if (grad.ready_for_capital_review) {
          gBadge.className = 'pill ok';
          gBadge.innerText = '168H COMPLETE';
        } else {
          gBadge.className = 'pill warn';
          gBadge.innerText = 'COLLECTING (' + fmtNum(pct, 1) + '%)';
        }
        document.getElementById('grad-first').innerText = grad.first_ts_ms
          ? ('First Sample: ' + new Date(grad.first_ts_ms).toISOString())
          : 'First Sample: Awaiting initial telemetry write';

        document.getElementById('clip-tbody').innerHTML = clips.map(c => {
          const p0 = Number(c.net_profit_0ms || 0);
          const p50 = Number(c.net_profit_50ms || 0);
          const p150 = Number(c.net_profit_150ms || 0);
          const surv = p0 > 0 ? Math.max(0, Math.min(100, (p50 / p0) * 100)) : 0;
          const cls50 = p50 > 0 ? 'pos' : (p50 < 0 ? 'neg' : '');
          return `<tr>
            <td class="mono"><strong>${esc(c.currency)}</strong></td>
            <td class="num">$${fmtNum(c.clip_notional, 0)}</td>
            <td class="num">${fmtInt(c.signal_count)}</td>
            <td class="num ${p0 > 0 ? 'pos' : ''}">${c.currency} $${fmtNum(p0, 2)}</td>
            <td class="num ${cls50}">${c.currency} $${fmtNum(p50, 2)}</td>
            <td class="num ${p150 > 0 ? 'pos' : ''}">${c.currency} $${fmtNum(p150, 2)}</td>
            <td class="num">${p0 > 0 ? fmtNum(surv, 1) + '%' : '--'}</td>
            <td class="num ${c.daily_rate_50ms > 0 ? 'pos' : ''}">$${fmtNum(c.daily_rate_50ms, 2)}/d</td>
            <td class="num ${c.annualized_rate_50ms > 0 ? 'pos' : ''}">$${fmtNum(c.annualized_rate_50ms, 0)}/yr</td>
          </tr>`;
        }).join('');

        if (!top.length) {
          document.getElementById('top-tbody').innerHTML =
            '<tr><td colspan="10" class="sub" style="text-align:center; padding:18px;">No arb or near-arb signals recorded in window yet — orderbooks streaming cleanly.</td></tr>';
        } else {
          document.getElementById('top-tbody').innerHTML = top.map((r, idx) => {
            const b50 = Number(r.best_net_edge_bps_50ms || 0);
            const cls = b50 > 0 ? 'pos' : (b50 >= -5 ? 'near' : 'neg');
            return `<tr>
              <td class="mono">${idx + 1}</td>
              <td class="mono">${esc(r.engine)}</td>
              <td class="mono">${esc(r.strategy_code)}</td>
              <td class="mono"><strong>${esc(r.symbol_or_event)}</strong></td>
              <td class="mono">${esc(r.currency)}</td>
              <td class="num">${fmtInt(r.count)}</td>
              <td class="num">${fmtNum(r.best_net_edge_bps_0ms, 2)}</td>
              <td class="num ${cls}">${fmtNum(b50, 2)}</td>
              <td class="num">${fmtNum(r.avg_net_edge_bps_50ms, 2)}</td>
              <td class="num ${r.sum_net_profit_50ms > 0 ? 'pos' : ''}">${esc(r.currency)} $${fmtNum(r.sum_net_profit_50ms, 2)}</td>
            </tr>`;
          }).join('');
        }
      } catch (err) {
        pill.className = 'pill err';
        pill.innerText = 'OFFLINE / RETRYING';
      }
    }

    document.getElementById('btn-toggle-stx-vis').addEventListener('click', (ev) => {
      const inp = document.getElementById('stx-api-key-id');
      if (inp.type === 'password') {
        inp.type = 'text';
        ev.target.innerText = 'Hide';
      } else {
        inp.type = 'password';
        ev.target.innerText = 'Show';
      }
    });

    document.getElementById('btn-save-stx').addEventListener('click', async () => {
      const btn = document.getElementById('btn-save-stx');
      const banner = document.getElementById('stx-status-banner');
      const keyIdVal = document.getElementById('stx-api-key-id').value.trim();
      const secretVal = document.getElementById('stx-secret-key').value.trim();
      btn.disabled = true;
      const prevText = btn.innerText;
      btn.innerText = 'Saving & Probing STX...';
      banner.style.display = 'block';
      banner.className = 'status-banner';
      banner.innerText = 'Saving to .env.ontario and verifying STX Ontario REST + WebSocket connection...';
      try {
        const res = await fetch('/api/configure-stx', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            stx_api_key_id: keyIdVal,
            stx_secret_key: secretVal
          })
        });
        const out = await res.json();
        if (res.ok && out.authenticated) {
          banner.className = 'status-banner ok';
          banner.innerText = `[CONNECTED] Mode=${out.mode} | HTTP ${out.http_status} | Discovered=${out.discovered_instruments} | Hydrated=${out.hydrated_orderbooks} — ${out.message || 'OK'}`;
          document.getElementById('stx-api-key-id').value = '';
          document.getElementById('stx-secret-key').value = '';
        } else {
          banner.className = 'status-banner err';
          const detail = out.message || out.error || ('HTTP ' + res.status);
          banner.innerText = `[STATUS: ${out.mode || 'NOT_AUTHENTICATED'}] (HTTP ${out.http_status || res.status}) ${detail}`;
        }
        await refreshStatus();
      } catch (err) {
        banner.className = 'status-banner err';
        banner.innerText = '[ERROR] Failed to reach local collector API: ' + String(err);
      } finally {
        btn.disabled = false;
        btn.innerText = prevText;
      }
    });

    document.getElementById('btn-gen-stx-keypair').addEventListener('click', async () => {
      const btn = document.getElementById('btn-gen-stx-keypair');
      const box = document.getElementById('stx-pubkey-box');
      const banner = document.getElementById('stx-status-banner');
      btn.disabled = true;
      const prevText = btn.innerText;
      btn.innerText = 'Generating Ed25519 Keypair...';
      try {
        const res = await fetch('/api/generate-stx-keypair', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: '{}'
        });
        const out = await res.json();
        if (res.ok && out.ok) {
          box.style.display = 'block';
          document.getElementById('stx-pubkey-val').innerText = out.public_key_base64 || '';
          document.getElementById('stx-privkey-path').innerText =
            `Private key saved & wired in .env.ontario (${out.private_key_path || ''}). Copy the Public Key above into your STX Ontario API settings, then paste your STX API Key ID and click Save & Test!`;
          banner.style.display = 'block';
          banner.className = 'status-banner ok';
          banner.innerText = '[KEYPAIR READY] Local Ed25519 private key generated and auto-wired into .env.ontario.';
          await refreshStatus();
        } else {
          banner.style.display = 'block';
          banner.className = 'status-banner err';
          banner.innerText = '[ERROR] ' + (out.error || ('HTTP ' + res.status));
        }
      } catch (err) {
        banner.style.display = 'block';
        banner.className = 'status-banner err';
        banner.innerText = '[ERROR] Keypair generation failed: ' + String(err);
      } finally {
        btn.disabled = false;
        btn.innerText = prevText;
      }
    });

    document.getElementById('btn-refresh').addEventListener('click', refreshStatus);
    document.getElementById('btn-toggle').addEventListener('click', (ev) => {
      autoRefresh = !autoRefresh;
      ev.target.innerText = autoRefresh ? 'Auto-Refresh: ON (5s)' : 'Auto-Refresh: PAUSED';
    });

    refreshStatus();
    timerId = setInterval(() => { if (autoRefresh) refreshStatus(); }, 5000);
  </script>
</body>
</html>
"""


def _is_loopback_host_authority(authority: str) -> bool:
    val = str(authority or "").strip().lower()
    if val in ("127.0.0.1", "localhost"):
        return True
    for prefix in ("127.0.0.1:", "localhost:"):
        if val.startswith(prefix):
            port_part = val[len(prefix) :]
            return port_part.isdigit() and (1 <= int(port_part) <= 65535)
    return False


def _is_loopback_origin(origin_val: str) -> bool:
    val = str(origin_val or "").strip().lower()
    if not val.startswith("http://"):
        return False
    authority = val[len("http://") :]
    if any(ch in authority for ch in ("/", "?", "#", "@", "\\")):
        return False
    return _is_loopback_host_authority(authority)


class CollectorHttpServer:
    """Lightweight stdlib asyncio loopback HTTP server for `/`, `/api/status`, and local STX key setup."""

    def __init__(
        self,
        host: str,
        port: int,
        store: OntarioTelemetryStore,
        crypto_engine: CanadianCryptoArbEngine,
        event_engine: OntarioEventAndSportsEngine,
        db_path: Path,
        env_path: Path,
        started_ts_ms: int,
        default_hours: float = 24.0,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.store = store
        self.crypto_engine = crypto_engine
        self.event_engine = event_engine
        self.db_path = db_path
        self.env_path = env_path
        self.started_ts_ms = started_ts_ms
        self.default_hours = float(default_hours)
        self._server: asyncio.AbstractServer | None = None

    def _sync_engine_env(self, fresh_env: dict[str, str]) -> None:
        for eng in (self.crypto_engine, self.event_engine):
            if hasattr(eng, "env_path"):
                try:
                    setattr(eng, "env_path", self.env_path)
                except Exception:
                    pass
            if hasattr(eng, "env_cfg") and isinstance(getattr(eng, "env_cfg"), dict):
                getattr(eng, "env_cfg").clear()
                getattr(eng, "env_cfg").update(fresh_env)

    def _verify_loopback_post(
        self,
        req_headers: dict[str, str],
        peername: Any,
    ) -> tuple[bool, str]:
        if isinstance(peername, (tuple, list)) and len(peername) >= 1:
            peer_ip = str(peername[0] or "").strip()
            if peer_ip and peer_ip not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
                return (False, "forbidden_non_loopback_peer")

        host_hdr = req_headers.get("host", "")
        if not _is_loopback_host_authority(host_hdr):
            return (False, "forbidden_host_header")

        if "origin" in req_headers and not _is_loopback_origin(req_headers["origin"]):
            return (False, "forbidden_origin_header")

        return (True, "")

    async def _handle_configure_stx(self, body_dict: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        for k in body_dict.keys():
            ku = str(k).upper()
            if "WITHDRAW" in ku or "MNEMONIC" in ku:
                return (400, {"ok": False, "error": f"Forbidden credential key rejected: {k}"})

        api_key_id = str(
            body_dict.get("stx_api_key_id")
            or body_dict.get("STX_API_KEY_ID")
            or body_dict.get("api_key_id")
            or ""
        ).strip()
        secret_key = str(
            body_dict.get("stx_secret_key")
            or body_dict.get("STX_SECRET_KEY")
            or body_dict.get("secret_key")
            or ""
        ).strip()
        apps_token = str(
            body_dict.get("stx_apps_data_token")
            or body_dict.get("STX_APPS_DATA_TOKEN")
            or ""
        ).strip()

        updates: dict[str, str] = {}
        if api_key_id:
            updates["STX_API_KEY_ID"] = api_key_id
        if secret_key:
            updates["STX_SECRET_KEY"] = secret_key
        if apps_token:
            updates["STX_APPS_DATA_TOKEN"] = apps_token

        try:
            save_ontario_secrets(updates, env_path=self.env_path)
            fresh_env = load_ontario_env(self.env_path)
        except ValueError as exc:
            return (400, {"ok": False, "error": str(exc)})

        self._sync_engine_env(fresh_env)
        reload_fn = getattr(self.event_engine, "reload_and_verify_stx_auth", None)
        if callable(reload_fn):
            verify_res = await reload_fn()
        else:
            verify_res = {
                "ok": bool(fresh_env),
                "mode": "HOT_RELOADED",
                "authenticated": False,
                "discovered_instruments": 0,
                "hydrated_orderbooks": 0,
                "http_status": 0,
                "message": "Saved to .env.ontario.",
            }

        return (
            200,
            {
                "ok": bool(verify_res.get("ok", False)),
                "mode": str(verify_res.get("mode") or "AUTH_PENDING_STX_KEY"),
                "authenticated": bool(verify_res.get("authenticated", False)),
                "discovered_instruments": _safe_int(verify_res.get("discovered_instruments")),
                "hydrated_orderbooks": _safe_int(verify_res.get("hydrated_orderbooks")),
                "http_status": _safe_int(verify_res.get("http_status")),
                "message": str(verify_res.get("message") or ""),
                "configured_env_keys": sorted(fresh_env.keys()),
                "env_path": str(self.env_path),
            },
        )

    async def _handle_generate_stx_keypair(self) -> tuple[int, dict[str, Any]]:
        keys_dir = self.db_path.parent / "keys"
        priv_path, pub_b64 = generate_stx_ed25519_keypair(out_dir=keys_dir)
        save_ontario_secrets({"STX_ED25519_KEY_FILE": str(priv_path)}, env_path=self.env_path)
        fresh_env = load_ontario_env(self.env_path)
        self._sync_engine_env(fresh_env)
        return (
            200,
            {
                "ok": True,
                "public_key_base64": pub_b64,
                "private_key_path": str(priv_path),
                "configured_env_keys": sorted(fresh_env.keys()),
                "env_path": str(self.env_path),
                "message": "Generated Ed25519 keypair and wired STX_ED25519_KEY_FILE in .env.ontario.",
            },
        )

    def build_status_payload(self, hours: float | None = None) -> dict[str, Any]:
        win_hours = float(hours if hours is not None and hours > 0 else self.default_hours)
        now_ms = int(time.time() * 1000)
        uptime_sec = max(0.0, (now_ms - self.started_ts_ms) / 1000.0)
        raw_summary = self.store.get_viability_summary(hours=win_hours)
        try:
            crypto_live = self.crypto_engine.get_live_state_summary()
        except Exception as exc:
            crypto_live = {"error": str(exc)}
        try:
            event_live = self.event_engine.get_live_state_summary()
        except Exception as exc:
            event_live = {"error": str(exc)}

        try:
            env_keys = sorted(load_ontario_env(self.env_path).keys())
        except Exception:
            env_keys = []

        normalized = _normalize_viability_payload(raw_summary, crypto_live, event_live)
        return {
            "ok": True,
            "ts_ms": now_ms,
            "pid": os.getpid(),
            "uptime_sec": round(uptime_sec, 2),
            "rss_mib": round(_get_process_rss_mib(), 2),
            "host": self.host,
            "port": self.port,
            "dashboard_url": f"http://{self.host}:{self.port}",
            "db_path": str(self.db_path),
            "db_size_mib": round(_get_db_size_mib(self.db_path), 3),
            "configured_env_keys": env_keys,
            "hours_window": win_hours,
            "venues": normalized["venues"],
            "totals": normalized["totals"],
            "profit_by_clip": normalized["profit_by_clip"],
            "top_opportunities": normalized["top_opportunities"],
            "graduation_168h": normalized["graduation_168h"],
            "summary": raw_summary,
            "live_engines": {
                "crypto": crypto_live,
                "event": event_live,
            },
            "normalized": normalized,
        }

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._handle_client, host=self.host, port=self.port)
        sockets = self._server.sockets or []
        if sockets:
            bound_sockname = sockets[0].getsockname()
            if isinstance(bound_sockname, tuple) and len(bound_sockname) >= 2:
                self.port = int(bound_sockname[1])

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            try:
                await asyncio.wait_for(self._server.wait_closed(), timeout=3.0)
            except Exception:
                pass
            self._server = None

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            raw_req = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5.0)
        except asyncio.LimitOverrunError:
            await self._send_response(writer, 413, "application/json; charset=utf-8", b'{"ok":false,"error":"header_too_large"}')
            return
        except Exception:
            try:
                writer.close()
            except Exception:
                pass
            return

        try:
            header_block = raw_req[:-4].decode("latin-1", errors="replace")
            header_lines = header_block.split("\r\n")
            first_line = header_lines[0] if header_lines else ""
            parts = first_line.split(" ")
            method = parts[0].upper() if len(parts) >= 1 else "GET"
            raw_target = parts[1] if len(parts) >= 2 else "/"
            parsed = urllib.parse.urlsplit(raw_target)
            path = parsed.path or "/"
            qs = urllib.parse.parse_qs(parsed.query)

            req_headers: dict[str, str] = {}
            for hline in header_lines[1:]:
                if ":" in hline:
                    hk, hv = hline.split(":", 1)
                    req_headers[hk.strip().lower()] = hv.strip()

            async def _drain_small_body() -> None:
                try:
                    cl = int(req_headers.get("content-length", "0") or "0")
                    if 0 < cl <= 65536:
                        await asyncio.wait_for(reader.readexactly(cl), timeout=1.0)
                except Exception:
                    pass

            if method == "POST":
                peername = writer.get_extra_info("peername")
                allowed, deny_reason = self._verify_loopback_post(req_headers, peername)
                if not allowed:
                    await _drain_small_body()
                    body = json.dumps({"ok": False, "error": deny_reason}).encode("utf-8")
                    await self._send_response(writer, 403, "application/json; charset=utf-8", body, head_only=False)
                    return

                try:
                    content_length = int(req_headers.get("content-length", "0") or "0")
                except ValueError:
                    await self._send_response(
                        writer, 400, "application/json; charset=utf-8", b'{"ok":false,"error":"invalid_content_length"}'
                    )
                    return
                if content_length < 0:
                    await self._send_response(
                        writer, 400, "application/json; charset=utf-8", b'{"ok":false,"error":"negative_content_length"}'
                    )
                    return
                if content_length > 65536:
                    await self._send_response(
                        writer, 413, "application/json; charset=utf-8", b'{"ok":false,"error":"payload_too_large"}'
                    )
                    return

                raw_body = b""
                if content_length > 0:
                    raw_body = await asyncio.wait_for(reader.readexactly(content_length), timeout=5.0)

                if raw_body.strip():
                    try:
                        body_obj = json.loads(raw_body.decode("utf-8"))
                    except Exception:
                        await self._send_response(
                            writer, 400, "application/json; charset=utf-8", b'{"ok":false,"error":"invalid_json"}'
                        )
                        return
                    if not isinstance(body_obj, dict):
                        await self._send_response(
                            writer, 400, "application/json; charset=utf-8", b'{"ok":false,"error":"json_object_required"}'
                        )
                        return
                else:
                    body_obj = {}

                if path == "/api/configure-stx":
                    st_code, resp_dict = await self._handle_configure_stx(body_obj)
                    await self._send_response(
                        writer, st_code, "application/json; charset=utf-8", json.dumps(resp_dict).encode("utf-8")
                    )
                    return
                if path == "/api/generate-stx-keypair":
                    st_code, resp_dict = await self._handle_generate_stx_keypair()
                    await self._send_response(
                        writer, st_code, "application/json; charset=utf-8", json.dumps(resp_dict).encode("utf-8")
                    )
                    return

                body = json.dumps({"ok": False, "error": "not_found", "path": path}).encode("utf-8")
                await self._send_response(writer, 404, "application/json; charset=utf-8", body, head_only=False)
                return

            if method not in ("GET", "HEAD"):
                await _drain_small_body()
                body = json.dumps({"ok": False, "error": "method_not_allowed"}).encode("utf-8")
                await self._send_response(writer, 405, "application/json; charset=utf-8", body, head_only=False)
                return

            head_only = method == "HEAD"
            if path in ("/", "/index.html"):
                body = DASHBOARD_HTML_TEMPLATE.encode("utf-8")
                await self._send_response(writer, 200, "text/html; charset=utf-8", body, head_only=head_only)
            elif path == "/api/status":
                hours_param = None
                if "hours" in qs and qs["hours"]:
                    hours_param = _safe_float(qs["hours"][0], self.default_hours)
                payload = self.build_status_payload(hours=hours_param)
                body = json.dumps(payload).encode("utf-8")
                await self._send_response(writer, 200, "application/json; charset=utf-8", body, head_only=head_only)
            elif path == "/healthz":
                now_ms = int(time.time() * 1000)
                body = json.dumps(
                    {
                        "ok": True,
                        "pid": os.getpid(),
                        "uptime_sec": round(max(0.0, (now_ms - self.started_ts_ms) / 1000.0), 2),
                    }
                ).encode("utf-8")
                await self._send_response(writer, 200, "application/json; charset=utf-8", body, head_only=head_only)
            else:
                body = json.dumps({"ok": False, "error": "not_found", "path": path}).encode("utf-8")
                await self._send_response(writer, 404, "application/json; charset=utf-8", body, head_only=head_only)
        except Exception as exc:
            err_body = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
            await self._send_response(writer, 500, "application/json; charset=utf-8", err_body, head_only=False)

    async def _send_response(
        self,
        writer: asyncio.StreamWriter,
        status_code: int,
        content_type: str,
        body: bytes,
        head_only: bool = False,
    ) -> None:
        reasons = {
            200: "OK",
            400: "Bad Request",
            403: "Forbidden",
            404: "Not Found",
            405: "Method Not Allowed",
            413: "Payload Too Large",
            500: "Internal Server Error",
        }
        reason = reasons.get(status_code, "OK")
        headers = (
            f"HTTP/1.1 {status_code} {reason}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Cache-Control: no-store, no-cache, must-revalidate\r\n"
            "Connection: close\r\n"
            "\r\n"
        ).encode("latin-1")
        try:
            writer.write(headers if head_only else (headers + body))
            await writer.drain()
        except Exception:
            pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


def _format_ascii_table(headers: list[str], rows: list[list[str]], right_align_cols: set[int] | None = None) -> str:
    right_align_cols = right_align_cols or set()
    widths = [len(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            if i < len(widths):
                widths[i] = max(widths[i], len(str(cell)))

    sep = "+-" + "-+-".join("-" * w for w in widths) + "-+"
    hdr_cells = [
        (str(h).rjust(widths[i]) if i in right_align_cols else str(h).ljust(widths[i]))
        for i, h in enumerate(headers)
    ]
    lines = [sep, "| " + " | ".join(hdr_cells) + " |", sep]
    for r in rows:
        formatted = []
        for i in range(len(headers)):
            val = str(r[i]) if i < len(r) else ""
            formatted.append(val.rjust(widths[i]) if i in right_align_cols else val.ljust(widths[i]))
        lines.append("| " + " | ".join(formatted) + " |")
    lines.append(sep)
    return "\n".join(lines)


def _print_viability_report(
    normalized: dict[str, Any],
    hours: float,
    daemon_info: dict[str, Any] | None = None,
    probe_results: tuple[dict[str, Any], dict[str, Any]] | None = None,
    leaderboard_only: bool = False,
) -> None:
    print("=" * 98)
    print("DOMINUS ONTARIO (CA-ON) FULL-UNIVERSE VIABILITY REPORT [100% READ-ONLY PAPER SIMULATION]")
    print("=" * 98)

    if daemon_info:
        url_txt = str(daemon_info.get("dashboard_url") or "disabled")
        if daemon_info.get("daemon_live"):
            live_flag = "LIVE"
        elif url_txt == "probe-once":
            live_flag = "PROBE_ONCE"
        else:
            live_flag = "OFFLINE (SQLite Snapshot)"
        pid_txt = str(daemon_info.get("pid") or "--")
        up_txt = f"{_safe_float(daemon_info.get('uptime_sec')):.1f}s"
        rss_txt = f"{_safe_float(daemon_info.get('rss_mib')):.1f} MiB"
        print(f"Daemon Status : {live_flag} | PID: {pid_txt} | Uptime: {up_txt} | RSS: {rss_txt} | UI: {url_txt}")

    totals = normalized["totals"]
    grad = normalized["graduation_168h"]
    print(
        f"Universe      : {totals['discovered_instruments']} discovered | "
        f"{totals['hydrated_orderbooks']} hydrated books | "
        f"{totals['total_frames_received']} WS frames | "
        f"Window: {hours:.1f}h"
    )
    print(
        f"Signals       : {totals['total_signals']} total | "
        f"Net>0 @0ms: {totals['positive_0ms_signals']} | "
        f"@50ms: {totals['positive_50ms_signals']} | "
        f"@150ms: {totals['positive_150ms_signals']}"
    )
    print(
        f"168h Gate     : {grad['elapsed_hours']:.2f}h / 168.0h ({grad['pct_of_168h']:.2f}%) | "
        f"Ready for Capital Review: {'YES' if grad['ready_for_capital_review'] else 'NO (collecting)'}"
    )

    if not leaderboard_only:
        print("\n[1] VENUE DISCOVERY, ORDERBOOK HYDRATION & TRANSPORT HEALTH")
        v_rows: list[list[str]] = []
        stx_pending = False
        for v in normalized["venues"]:
            if v["venue"] == "STX_ON" and not v["authenticated"]:
                stx_pending = True
            v_rows.append(
                [
                    v["venue"],
                    v["mode"][:26],
                    "YES" if v["ws_connected"] else "NO",
                    "AUTH" if v["authenticated"] else "PUBLIC",
                    str(v["discovered_instruments"]),
                    str(v["hydrated_orderbooks"]),
                    str(v["frames_received"]),
                    str(v["signals_emitted"]),
                    (v["last_error"] or "OK")[:32],
                ]
            )
        print(
            _format_ascii_table(
                ["Venue", "Mode", "WS", "Auth", "Discovered", "Hydrated", "Frames", "Signals", "Status/Note"],
                v_rows,
                right_align_cols={4, 5, 6, 7},
            )
        )

        if probe_results is not None:
            crypto_probe, event_probe = probe_results
            print("\n[2] PROBE DISCOVERY, OVERLAPS & FEE SCHEDULE SUMMARY")
            p_rows: list[list[str]] = [
                [
                    "CA_CRYPTO",
                    f"Kraken CAD={crypto_probe.get('kraken_cad_pairs', 0)}, "
                    f"Kraken USD/USDC={crypto_probe.get('kraken_synth_pairs', 0)}, "
                    f"NDAX CAD={crypto_probe.get('ndax_cad_pairs', 0)}",
                    f"Direct={crypto_probe.get('direct_overlaps', 0)}, "
                    f"Synth={crypto_probe.get('synthetic_overlaps', 0)}",
                    "NDAX 20/20 bps | Kraken 25/40 bps (FX 20/20)",
                    f"{_safe_float(crypto_probe.get('best_net_edge_bps_0ms'), 0.0):.2f} bps",
                ],
                [
                    "ON_EVENT_SPORTS",
                    f"FX={event_probe.get('forecastex_discovered', event_probe.get('forecastex_contracts', 0))} "
                    f"({event_probe.get('forecastex_contracts', 0)} quoted), "
                    f"Kalshi={event_probe.get('kalshi_discovered', event_probe.get('kalshi_markets', 0))} "
                    f"({event_probe.get('kalshi_hydrated_books', 0)} L2), "
                    f"STX={event_probe.get('stx_markets', event_probe.get('stx_mode', 'AUTH_PENDING'))}",
                    f"Hydrated={event_probe.get('hydrated_books', 0)}, "
                    f"Cross={event_probe.get('cross_matches', event_probe.get('fx_kalshi_matches', 0))}",
                    "STX 2% net-win | FX $0.005+3.38% | Kalshi 7%p(1-p)",
                    f"{_safe_float(event_probe.get('best_net_edge_bps_0ms'), 0.0):.2f} bps",
                ],
            ]
            print(
                _format_ascii_table(
                    ["Engine", "Catalog Breakdown", "Overlaps / Hydration", "Fee Model", "Best 0ms"],
                    p_rows,
                    right_align_cols={4},
                )
            )

        print("\n[3] SIMULATED POST-FEE RISKLESS PROFIT BY CLIP & LATENCY SURVIVAL")
        c_rows: list[list[str]] = []
        for c in normalized["profit_by_clip"]:
            c_rows.append(
                [
                    c["currency"],
                    f"${c['clip_notional']:,.0f}",
                    str(c["signal_count"]),
                    f"${c['net_profit_0ms']:,.2f}",
                    f"${c['net_profit_50ms']:,.2f}",
                    f"${c['net_profit_150ms']:,.2f}",
                    f"${c['daily_rate_50ms']:,.2f}/d",
                    f"${c['annualized_rate_50ms']:,.0f}/yr",
                ]
            )
        print(
            _format_ascii_table(
                ["CCY", "Clip", "Signals", "Net @ 0ms", "Net @ 50ms", "Net @ 150ms", "Daily (@50ms)", "Annual (@50ms)"],
                c_rows,
                right_align_cols={1, 2, 3, 4, 5, 6, 7},
            )
        )

        if stx_pending:
            dash_hint = str((daemon_info or {}).get("dashboard_url") or "http://127.0.0.1:8788")
            if not dash_hint.startswith("http"):
                dash_hint = "http://127.0.0.1:8788"
            print(
                f"\n[TIP] Zero-Terminal STX Ontario Setup: open {dash_hint} in your browser and paste your key\n"
                "      into 'Connect STX Ontario API Key' (or edit pre-created `.env.ontario` in Notepad/IDE)!"
            )

    print(f"\n[{'4' if not leaderboard_only else '1'}] TOP 25 PROFITABLE / NEAR-ARB PAIRS & EVENTS LEADERBOARD ({hours:.1f}h)")
    top = normalized["top_opportunities"]
    if not top:
        print("  (No arb or near-arb signals recorded in the selected window yet.)")
    else:
        t_rows: list[list[str]] = []
        for idx, item in enumerate(top[:25], start=1):
            t_rows.append(
                [
                    str(idx),
                    item["engine"][:14],
                    item["strategy_code"][:22],
                    item["symbol_or_event"][:32],
                    item["currency"],
                    str(item["count"]),
                    f"{item['best_net_edge_bps_0ms']:.2f}",
                    f"{item['best_net_edge_bps_50ms']:.2f}",
                    f"{item['avg_net_edge_bps_50ms']:.2f}",
                    f"${item['sum_net_profit_50ms']:,.2f}",
                ]
            )
        print(
            _format_ascii_table(
                ["#", "Engine", "Strategy", "Pair / Event", "CCY", "Hits", "Best 0ms", "Best 50ms", "Avg 50ms", "Sum @50ms"],
                t_rows,
                right_align_cols={0, 5, 6, 7, 8, 9},
            )
        )


def _fetch_live_daemon_status(host: str, port: int, hours: float) -> dict[str, Any] | None:
    url = f"http://{host}:{port}/api/status?hours={hours}"
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "DominusOntarioViabilityCLI/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            if resp.status == 200:
                payload = json.loads(resp.read().decode("utf-8"))
                if isinstance(payload, dict) and payload.get("ok"):
                    return payload
    except Exception:
        pass
    return None


async def _run_supervised_engine(
    name: str,
    runner_coro_fn: Any,
    stop_event: asyncio.Event,
) -> None:
    while not stop_event.is_set():
        try:
            await runner_coro_fn(stop_event)
            if stop_event.is_set():
                break
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                pass
        except asyncio.CancelledError:
            break
        except Exception as exc:
            print(f"[WARN] {name} loop raised error ({exc}); restarting in 5s...", file=sys.stderr, flush=True)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                pass


async def _run_housekeeping_loop(
    stop_event: asyncio.Event,
    store: OntarioTelemetryStore,
    crypto_engine: CanadianCryptoArbEngine,
    event_engine: OntarioEventAndSportsEngine,
    db_path: Path,
    env_path: Path,
    heartbeat_path: Path,
    host: str,
    port_getter: Any,
    http_enabled: bool,
    started_ts_ms: int,
) -> None:
    last_compact_mono = 0.0
    last_env_reload_mono = 0.0
    while not stop_event.is_set():
        now_mono = time.monotonic()
        now_ms = int(time.time() * 1000)

        # Hourly 48h L2 snapshot compaction
        if last_compact_mono == 0.0 or (now_mono - last_compact_mono) >= 3600.0:
            try:
                compacted = store.compact_old_snapshots(48.0)
                store.set_meta("last_compaction_ts_ms", str(now_ms))
                store.set_meta("last_compacted_rows", str(compacted))
            except Exception as exc:
                print(f"[WARN] Snapshot compaction failed: {exc}", file=sys.stderr, flush=True)
            gc.collect()
            last_compact_mono = now_mono

        # Periodic .env.ontario hot-reload check (<30s guarantee)
        env_keys: list[str] = []
        if last_env_reload_mono == 0.0 or (now_mono - last_env_reload_mono) >= 15.0:
            try:
                fresh_env = load_ontario_env(env_path)
                env_keys = sorted(fresh_env.keys())
                for eng in (crypto_engine, event_engine):
                    if hasattr(eng, "env_cfg") and isinstance(getattr(eng, "env_cfg"), dict):
                        getattr(eng, "env_cfg").clear()
                        getattr(eng, "env_cfg").update(fresh_env)
            except Exception:
                pass
            last_env_reload_mono = now_mono
        else:
            try:
                env_keys = sorted(load_ontario_env(env_path).keys())
            except Exception:
                env_keys = []

        try:
            crypto_live = crypto_engine.get_live_state_summary()
        except Exception:
            crypto_live = {}
        try:
            event_live = event_engine.get_live_state_summary()
        except Exception:
            event_live = {}

        cur_port = int(port_getter())
        hb_payload = {
            "pid": os.getpid(),
            "mode": "daemon",
            "status": "running",
            "started_ts_ms": started_ts_ms,
            "updated_ts_ms": now_ms,
            "uptime_sec": round(max(0.0, (now_ms - started_ts_ms) / 1000.0), 2),
            "rss_mib": round(_get_process_rss_mib(), 2),
            "host": host,
            "port": cur_port,
            "http_enabled": bool(http_enabled),
            "dashboard_url": f"http://{host}:{cur_port}" if http_enabled else None,
            "db_path": str(db_path),
            "db_size_mib": round(_get_db_size_mib(db_path), 3),
            "configured_env_keys": env_keys,
            "crypto_live": crypto_live,
            "event_live": event_live,
        }
        _write_heartbeat(heartbeat_path, hb_payload)
        try:
            store.set_meta("daemon_heartbeat_ts_ms", str(now_ms))
            store.set_meta("daemon_pid", str(os.getpid()))
        except Exception:
            pass

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=10.0)
        except asyncio.TimeoutError:
            pass


async def _run_daemon_async(args: argparse.Namespace) -> int:
    db_path = _resolve_repo_path(args.db_path)
    env_path = _resolve_repo_path(args.env_path)
    heartbeat_path = _resolve_repo_path(args.heartbeat_path)

    ensure_ontario_env_template(env_path)
    env_cfg = load_ontario_env(env_path)
    store = OntarioTelemetryStore(db_path=db_path)
    crypto_engine = CanadianCryptoArbEngine(store=store, env_cfg=dict(env_cfg))
    event_engine = OntarioEventAndSportsEngine(store=store, env_cfg=dict(env_cfg), env_path=env_path)

    started_ts_ms = int(time.time() * 1000)
    if not store.get_meta("first_daemon_start_ts_ms"):
        store.set_meta("first_daemon_start_ts_ms", str(started_ts_ms))
    store.set_meta("last_daemon_start_ts_ms", str(started_ts_ms))

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def _trigger_shutdown(sig_name: str) -> None:
        if not stop_event.is_set():
            print(f"\n[INFO] Received {sig_name}; initiating graceful Ontario collector shutdown...", flush=True)
            loop.call_soon_threadsafe(stop_event.set)

    for sig_enum in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig_enum, lambda s, _f, name=sig_enum.name: _trigger_shutdown(name))
        except Exception:
            pass

    http_srv: CollectorHttpServer | None = None
    http_enabled = not bool(args.no_http)
    if http_enabled:
        http_srv = CollectorHttpServer(
            host=args.host,
            port=args.port,
            store=store,
            crypto_engine=crypto_engine,
            event_engine=event_engine,
            db_path=db_path,
            env_path=env_path,
            started_ts_ms=started_ts_ms,
            default_hours=args.hours,
        )
        await http_srv.start()
        dash_url = f"http://{args.host}:{http_srv.port}"
        print(
            f"[INFO] Ontario Viability Dashboard & Zero-Terminal STX Key Setup: {dash_url}",
            flush=True,
        )
        if getattr(args, "gui_open", False):
            try:
                webbrowser.open(dash_url)
            except Exception:
                pass

    print(
        f"[INFO] Collector daemon started (PID={os.getpid()}, DB={db_path}, Env={env_path}, Read-Only=True)",
        flush=True,
    )

    tasks = [
        asyncio.create_task(_run_supervised_engine("CanadianCryptoArbEngine", crypto_engine.run_forever, stop_event)),
        asyncio.create_task(_run_supervised_engine("OntarioEventAndSportsEngine", event_engine.run_forever, stop_event)),
        asyncio.create_task(
            _run_housekeeping_loop(
                stop_event=stop_event,
                store=store,
                crypto_engine=crypto_engine,
                event_engine=event_engine,
                db_path=db_path,
                env_path=env_path,
                heartbeat_path=heartbeat_path,
                host=args.host,
                port_getter=(lambda: http_srv.port if http_srv is not None else int(args.port)),
                http_enabled=http_enabled,
                started_ts_ms=started_ts_ms,
            )
        ),
    ]

    try:
        await stop_event.wait()
    finally:
        stop_event.set()
        if http_srv is not None:
            await http_srv.close()
        _, pending = await asyncio.wait(tasks, timeout=6.0)
        for p in pending:
            p.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

        end_ms = int(time.time() * 1000)
        _write_heartbeat(
            heartbeat_path,
            {
                "pid": os.getpid(),
                "mode": "daemon",
                "status": "stopped",
                "started_ts_ms": started_ts_ms,
                "updated_ts_ms": end_ms,
                "uptime_sec": round(max(0.0, (end_ms - started_ts_ms) / 1000.0), 2),
                "rss_mib": round(_get_process_rss_mib(), 2),
                "host": args.host,
                "port": http_srv.port if http_srv is not None else int(args.port),
                "http_enabled": http_enabled,
                "dashboard_url": None,
                "db_path": str(db_path),
            },
        )
        close_fn = getattr(store, "close", None)
        if callable(close_fn):
            try:
                close_fn()
            except Exception:
                pass
        print("[INFO] Ontario collector daemon shut down cleanly.", flush=True)
    return 0


async def _run_probe_once_async(args: argparse.Namespace) -> int:
    db_path = _resolve_repo_path(args.db_path)
    env_path = _resolve_repo_path(args.env_path)
    heartbeat_path = _resolve_repo_path(args.heartbeat_path)

    ensure_ontario_env_template(env_path)
    env_cfg = load_ontario_env(env_path)
    store = OntarioTelemetryStore(db_path=db_path)
    crypto_engine = CanadianCryptoArbEngine(store=store, env_cfg=dict(env_cfg))
    event_engine = OntarioEventAndSportsEngine(store=store, env_cfg=dict(env_cfg), env_path=env_path)

    started_ms = int(time.time() * 1000)
    try:
        crypto_res, event_res = await asyncio.gather(
            crypto_engine.run_once_probe(),
            event_engine.run_once_probe(),
        )
        if not isinstance(crypto_res, dict):
            crypto_res = {}
        if not isinstance(event_res, dict):
            event_res = {}

        raw_summary = store.get_viability_summary(hours=args.hours)
        crypto_live = crypto_engine.get_live_state_summary()
        event_live = event_engine.get_live_state_summary()
        normalized = _normalize_viability_payload(raw_summary, crypto_live, event_live)

        existing_hb = _read_heartbeat(heartbeat_path)
        existing_live = bool(
            existing_hb
            and existing_hb.get("mode") == "daemon"
            and existing_hb.get("status") == "running"
            and _is_pid_alive(_safe_int(existing_hb.get("pid")))
        )
        if not existing_live:
            end_ms = int(time.time() * 1000)
            _write_heartbeat(
                heartbeat_path,
                {
                    "pid": os.getpid(),
                    "mode": "probe_once",
                    "status": "completed",
                    "started_ts_ms": started_ms,
                    "updated_ts_ms": end_ms,
                    "uptime_sec": round(max(0.0, (end_ms - started_ms) / 1000.0), 2),
                    "rss_mib": round(_get_process_rss_mib(), 2),
                    "db_path": str(db_path),
                    "crypto_probe": crypto_res,
                    "event_probe": event_res,
                },
            )

        _print_viability_report(
            normalized=normalized,
            hours=args.hours,
            daemon_info={
                "daemon_live": existing_live,
                "pid": existing_hb.get("pid") if existing_live and existing_hb else os.getpid(),
                "uptime_sec": (int(time.time() * 1000) - started_ms) / 1000.0,
                "rss_mib": _get_process_rss_mib(),
                "dashboard_url": existing_hb.get("dashboard_url") if existing_live and existing_hb else "probe-once",
            },
            probe_results=(crypto_res, event_res),
            leaderboard_only=False,
        )
        return 0
    finally:
        close_fn = getattr(store, "close", None)
        if callable(close_fn):
            try:
                close_fn()
            except Exception:
                pass


def _run_status_or_leaderboard(args: argparse.Namespace) -> int:
    db_path = _resolve_repo_path(args.db_path)
    heartbeat_path = _resolve_repo_path(args.heartbeat_path)

    live_http = _fetch_live_daemon_status(args.host, args.port, args.hours)
    if live_http is not None:
        normalized = live_http.get("normalized") or _normalize_viability_payload(
            live_http.get("summary") or {},
            (live_http.get("live_engines") or {}).get("crypto"),
            (live_http.get("live_engines") or {}).get("event"),
        )
        daemon_info = {
            "daemon_live": True,
            "pid": live_http.get("pid"),
            "uptime_sec": live_http.get("uptime_sec"),
            "rss_mib": live_http.get("rss_mib"),
            "dashboard_url": live_http.get("dashboard_url") or f"http://{args.host}:{args.port}",
        }
    else:
        store = OntarioTelemetryStore(db_path=db_path)
        try:
            raw_summary = store.get_viability_summary(hours=args.hours)
        finally:
            close_fn = getattr(store, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass
        hb = _read_heartbeat(heartbeat_path) or {}
        hb_alive = bool(hb.get("status") == "running" and _is_pid_alive(_safe_int(hb.get("pid"))))
        normalized = _normalize_viability_payload(
            raw_summary,
            hb.get("crypto_live") if hb_alive else None,
            hb.get("event_live") if hb_alive else None,
        )
        daemon_info = {
            "daemon_live": hb_alive,
            "pid": hb.get("pid") if hb_alive else None,
            "uptime_sec": hb.get("uptime_sec") if hb_alive else 0.0,
            "rss_mib": hb.get("rss_mib") if hb_alive else _get_process_rss_mib(),
            "dashboard_url": hb.get("dashboard_url") if hb_alive else "offline",
        }

    leaderboard_only = bool(args.leaderboard and not args.status)
    _print_viability_report(
        normalized=normalized,
        hours=args.hours,
        daemon_info=daemon_info,
        probe_results=None,
        leaderboard_only=leaderboard_only,
    )
    return 0


def _read_secret_stdin_fallback(key_name: str) -> str:
    prompt = f"Enter read-only credential for {key_name} (stdin fallback — or use http://127.0.0.1:8788): "
    try:
        sys.stderr.write(prompt)
        sys.stderr.flush()
    except Exception:
        pass
    line = sys.stdin.readline()
    if not line:
        try:
            line = input()
        except EOFError:
            line = ""
    return line.rstrip("\r\n")


def _run_provision_secret(args: argparse.Namespace) -> int:
    env_path = _resolve_repo_path(args.env_path)
    ensure_ontario_env_template(env_path)
    key_name = str(args.provision_secret or "").strip()
    ku = key_name.upper()
    if "WITHDRAW" in ku or "MNEMONIC" in ku:
        print(
            f"[ERROR] Failed to provision secret '{key_name}': WITHDRAW/MNEMONIC keys are strictly forbidden.",
            file=sys.stderr,
        )
        return 2

    saved_path: Path | None = None
    try:
        saved_path = provision_ontario_secret_interactive(key_name=key_name, secret_value=None, env_path=env_path)
    except (EOFError, OSError):
        fallback_val = _read_secret_stdin_fallback(key_name)
        try:
            saved_path = provision_ontario_secret_interactive(
                key_name=key_name, secret_value=fallback_val, env_path=env_path
            )
        except Exception as exc2:
            print(f"[ERROR] Failed to provision secret '{key_name}': {exc2}", file=sys.stderr)
            return 2
    except ValueError as exc:
        if "Empty value rejected" in str(exc):
            fallback_val = _read_secret_stdin_fallback(key_name)
            if fallback_val:
                try:
                    saved_path = provision_ontario_secret_interactive(
                        key_name=key_name, secret_value=fallback_val, env_path=env_path
                    )
                except Exception as exc2:
                    print(f"[ERROR] Failed to provision secret '{key_name}': {exc2}", file=sys.stderr)
                    return 2
        if saved_path is None:
            print(f"[ERROR] Failed to provision secret '{key_name}': {exc}", file=sys.stderr)
            return 2
    except Exception as exc:
        print(f"[ERROR] Failed to provision secret '{key_name}': {exc}", file=sys.stderr)
        return 2

    print(f"[OK] Stored '{key_name}' atomically in {saved_path} (secret value never echoed).")
    print("[OK] Any running `--daemon` collector will automatically hot-reload `.env.ontario` within 30s.")
    print(f"[TIP] You can also manage & test STX keys directly in your browser at http://{args.host}:{args.port}")
    return 0


def _run_generate_stx_keypair(args: argparse.Namespace) -> int:
    db_path = _resolve_repo_path(args.db_path)
    env_path = _resolve_repo_path(args.env_path)
    keys_dir = db_path.parent / "keys"
    priv_path, pub_key_b64 = generate_stx_ed25519_keypair(out_dir=keys_dir)
    save_ontario_secrets({"STX_ED25519_KEY_FILE": str(priv_path)}, env_path=env_path)
    dash_url = f"http://{args.host}:{args.port}"
    print("=" * 88)
    print("STX ONTARIO ED25519 KEYPAIR GENERATED & WIRED IN .env.ontario (READ-ONLY)")
    print("=" * 88)
    print(f"Private Key Saved : {priv_path}")
    print(f"Auto-Wired Env    : {env_path} (STX_ED25519_KEY_FILE)")
    print(f"Public Key (B64)  : {pub_key_b64}")
    print("-" * 88)
    print("Next Steps:")
    print("  1. Register the Public Key (B64) above in your STX Ontario account API settings.")
    print(f"  2. Open {dash_url} in your browser, paste your STX API Key ID, and click [Save & Test STX Connection]!")
    print(f"     (Or edit {env_path} in Notepad/IDE and set STX_API_KEY_ID=...)")
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Ontario (CA-ON) Full-Universe Read-Only Market-Data & Paper-Arb Viability Collector",
    )
    parser.add_argument(
        "--daemon",
        action="store_true",
        help="Run continuous WS/REST collection, 48h snapshot compaction, and loopback HTTP dashboard (default mode).",
    )
    parser.add_argument(
        "--probe-once",
        action="store_true",
        help="Run a single concurrent discovery + orderbook hydration + fee/arb scan across all venues and exit 0.",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Print concise venue health, profit-by-clip, 168h graduation, and top signals report.",
    )
    parser.add_argument(
        "--leaderboard",
        action="store_true",
        help="Print the Top 25 profitable / near-arb pairs & events leaderboard.",
    )
    parser.add_argument(
        "--provision-secret",
        metavar="KEY_NAME",
        type=str,
        default=None,
        help="Interactively prompt (getpass with stdin fallback) to store KEY_NAME into .env.ontario.",
    )
    parser.add_argument(
        "--generate-stx-keypair",
        action="store_true",
        help="Generate an Ed25519 keypair for STX Ontario, auto-wire .env.ontario, and print the public key.",
    )
    parser.add_argument(
        "--gui-open",
        action="store_true",
        help="Open http://127.0.0.1:8788 in the default browser (attaches to live daemon or opens on startup).",
    )
    parser.add_argument(
        "--host",
        type=str,
        default="127.0.0.1",
        help="Loopback bind host for the embedded HTTP Viability Dashboard (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8788,
        help="Loopback TCP port for the embedded HTTP Viability Dashboard (default: 8788).",
    )
    parser.add_argument(
        "--no-http",
        action="store_true",
        help="Disable the embedded loopback HTTP server in --daemon mode.",
    )
    parser.add_argument(
        "--hours",
        type=float,
        default=24.0,
        help="Lookback window in hours for --status, --leaderboard, and /api/status (default: 24.0).",
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default=str(DEFAULT_DB_PATH),
        help=f"SQLite WAL telemetry database path (default: {DEFAULT_DB_PATH}).",
    )
    parser.add_argument(
        "--env-path",
        type=str,
        default=str(DEFAULT_ENV_PATH),
        help=f"Local Ontario credentials file path (default: {DEFAULT_ENV_PATH}).",
    )
    parser.add_argument(
        "--heartbeat-path",
        type=str,
        default=str(DEFAULT_HEARTBEAT_PATH),
        help="Daemon PID & heartbeat JSON path (default: data/ontario_viability/collector_heartbeat.json).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio_utf8()
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.generate_stx_keypair:
        return _run_generate_stx_keypair(args)
    if args.provision_secret is not None:
        return _run_provision_secret(args)
    if args.probe_once:
        return asyncio.run(_run_probe_once_async(args))
    if args.status or args.leaderboard:
        if args.gui_open:
            try:
                webbrowser.open(f"http://{args.host}:{args.port}")
            except Exception:
                pass
        return _run_status_or_leaderboard(args)
    if args.gui_open and not args.daemon:
        live = _fetch_live_daemon_status(args.host, args.port, args.hours)
        if live is not None:
            dash_url = f"http://{args.host}:{args.port}"
            try:
                webbrowser.open(dash_url)
            except Exception:
                pass
            print(f"[OK] Opened live Ontario Viability Dashboard: {dash_url} (PID={live.get('pid')})")
            return 0
    return asyncio.run(_run_daemon_async(args))


if __name__ == "__main__":
    raise SystemExit(main())
