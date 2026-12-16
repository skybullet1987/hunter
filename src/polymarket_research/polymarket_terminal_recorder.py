#!/usr/bin/env python3
"""
Futures/Spot -> Polymarket Information-Flow Experiment (Route 3 - Data Lab v2.6)
================================================================================
Empirical research pipeline testing information transmission between Binance USD(S)-M Futures,
Binance Spot, and Polymarket 1-Hour BTC Up/Down binary contract order books.

Microstructure, Econometric, and Invariant Foundations:
  1. Dual Binance Antennas (Unbatched Real-Time `@trade`):
       - Binance Spot:    wss://stream.binance.com:443/ws/btcusdt@trade (Polymarket Settlement Ref)
       - Binance Futures: wss://fstream.binance.com:443/ws/btcusdt@trade (Real-Time Unbatched Flow Antenna; -148ms vs /market @aggTrade)
       - Microsecond-resolution timestamps: t_binance_event (E), t_binance_trade (T), t_receive_local.
  2. Strict Causal Information Boundary (t0 Anchor):
       - t0 = exact end of qualifying 100-ms shock window.
       - All predictive features X_t strictly satisfy t_feature <= t0.
       - All impulse-response measurements Delta_q(Delta_t) start strictly after t0 + epsilon.
  3. L2 Order Book Invariants & OBI / Microprice Reconciliation:
       - Top-of-Book OBI: OBI_L1 = (Q_bid1 - Q_ask1) / (Q_bid1 + Q_ask1)
       - Top-of-Book Microprice: q_micro = (ask1 * Q_bid1 + bid1 * Q_ask1) / (Q_bid1 + Q_ask1)
       - Invariant: sign(q_micro - q_mid) MUST match sign(OBI_L1).
       - Runtime Assertion:
           if OBI_L1 > 1e-6: assert q_micro >= q_mid - 1e-6
           if OBI_L1 < -1e-6: assert q_micro <= q_mid + 1e-6
       - Depth OBI: OBI_depth = (sum(Q_bid[:5]) - sum(Q_ask[:5])) / (sum(Q_bid[:5]) + sum(Q_ask[:5]))
       - Book Invariants: best_bid < best_ask (unless locked/crossed), depth_i >= 0, VWAP(C) >= best_ask.
       - Explicit logging of: obi_depth_levels, microprice_formula, book_sequence_id, book_timestamp.
  4. Tripartite Quote Age Decomposition:
       - Age_book = time since any L2 message (snapshot or price_change).
       - Age_bid  = time since best bid changed (price or size).
       - Age_ask  = time since best ask changed (price or size) [stale executable quote metric].
  5. Basis & Delta Basis:
       - basis_t0 = P_futures - P_spot (signed USD and bps)
       - Delta_basis_100ms = basis(t0) - basis(t0 - 100ms)
       - |basis| (magnitude)
  6. Pre-Registered Econometric Models:
       - Model A (Spot):    Y = f(q, X_S, TTE, dist)
       - Model B (Futures): Y = f(q, X_F, TTE, dist)
       - Model C (Joint):   Y = f(q, X_S, X_F, basis, Delta_basis, TTE, dist)
       - Model D (Incr):    Y = f(q, X_S, TTE, dist) + g(X_F | X_S) -> Test H0: beta_{F|S} = 0.
  7. Pre-Registered Lead/Lag Cross-Correlation Grid:
       - Delta in {-500, -250, -100, -50, 0, +50, +100, +250, +500, +1000} ms.
  8. Executable Capacity Surface & Dynamic Fee Parameters:
       - EV(C) = p - VWAP(C) - Fee(C) for C in {1, 5, 20, 50, 100}.
       - fee_rate_market, fee_source, fee_enabled, fee_formula_version recorded per contract.
  9. Strategy Dichotomy:
       - Strategy R3-A: Terminal hold (p_t - q_t - fee) -> Primary scientific experiment.
       - Strategy R3-B: Momentum repricing (q_{t+Delta} - q_t - 2*fee - spread/slip) -> Secondary.
  10. Settlement Ground Truth Verification:
       - Y = 1[Close_1H >= Open_1H] verified directly from finalized Binance Spot 1H candle.
  11. Clustered Statistical Inference:
       - Standard errors clustered at market-hour and shock-episode.
       - Response curve IRF(tau) = E[Delta_q(tau)] bootstrapped at shock-event level.
  12. Operational Boundary:
       - Strictly read-only research pipeline; zero orders or authentication.
"""

from __future__ import annotations

import asyncio
import collections
import heapq
from collections import defaultdict, deque
import copy
import inspect
import statistics
import json
import logging
import math
import os
import random
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple, Set

try:
    import aiohttp
except ImportError:  # pragma: no cover
    aiohttp = None  # type: ignore

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None  # type: ignore

try:
    import websockets
except ImportError:  # pragma: no cover
    websockets = None  # type: ignore


_LAST_MALLOC_TRIM_MONO: float = 0.0
_CACHED_LIBC_HANDLE: Any = None
_SHARED_RECORDER_HTTP_SESSIONS: Dict[int, Any] = {}


def _release_unused_heap_memory(*, force: bool = False) -> bool:
    """Thread-safe cyclic GC + rate-limited glibc malloc_trim(0) (`F-01` / `D-010`).

    Skips `malloc_trim(0)` whenever background worker threads (`asyncio.to_thread` /
    `ThreadPoolExecutor`) are active to eliminate glibc per-thread arena races.
    """
    global _LAST_MALLOC_TRIM_MONO, _CACHED_LIBC_HANDLE
    import gc as _gc
    import threading as _threading

    if _threading.active_count() > 1:
        _gc.collect(0)
        return False
    now_mono = time.monotonic()
    if not force and _LAST_MALLOC_TRIM_MONO > 0.0 and (now_mono - _LAST_MALLOC_TRIM_MONO) < 600.0:
        _gc.collect(0)
        return False
    _gc.collect()
    _LAST_MALLOC_TRIM_MONO = now_mono
    if os.name != "nt":
        try:
            import ctypes

            if _CACHED_LIBC_HANDLE is None:
                _CACHED_LIBC_HANDLE = ctypes.CDLL("libc.so.6")
            return bool(_CACHED_LIBC_HANDLE.malloc_trim(0))
        except Exception:
            return False
    return True


def _enable_ws_nodelay(ws: Any) -> bool:
    try:
        tr = getattr(ws, "transport", None)
        sock = tr.get_extra_info("socket") if tr is not None else None
        if sock is not None:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            return True
    except Exception:
        pass
    return False


def _has_buffered_ws_message(ws: Any) -> bool:
    rm = getattr(ws, "recv_messages", None)
    if rm is not None:
        fq = getattr(getattr(rm, "frames", None), "queue", None)
        return bool(fq and getattr(fq[0], "fin", True))
    msgs = getattr(ws, "messages", None)
    if msgs is not None:
        qs = getattr(msgs, "qsize", None)
        return (int(qs()) > 0) if callable(qs) else bool(msgs)
    return False


async def _drain_ws_frames(ws: Any, first_msg: Any, max_batch: int = 64) -> List[Any]:
    batch = [first_msg]
    while len(batch) < max_batch and _has_buffered_ws_message(ws):
        batch.append(await ws.recv())
    return batch

try:
    import orjson as _orjson  # Fast JSON for the 25ms shared-memory tick bus
except Exception:  # pragma: no cover - graceful fallback
    _orjson = None


async def _fast_resp_json(resp: Any) -> Any:
    raw = await resp.read()
    if _orjson is not None:
        return _orjson.loads(raw)
    return json.loads(raw.decode("utf-8", errors="ignore"))

try:
    from src.polymarket_research.polymarket_ws_streams import (
        get_shared_chainlink_stream as _get_shared_cl_stream,
        ensure_shared_chainlink_stream_started as _ensure_shared_cl_stream,
    )
except Exception:
    try:
        from polymarket_ws_streams import (  # type: ignore
            get_shared_chainlink_stream as _get_shared_cl_stream,
            ensure_shared_chainlink_stream_started as _ensure_shared_cl_stream,
        )
    except Exception:
        _get_shared_cl_stream = None  # type: ignore
        _ensure_shared_cl_stream = None  # type: ignore

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = PROJECT_ROOT / "data" / "polymarket"
DATA_DIR.mkdir(parents=True, exist_ok=True)

TRIGGER_FILE = DATA_DIR / "live_shock_triggers.jsonl"
RESOLUTIONS_FILE = DATA_DIR / "finalized_market_resolutions.jsonl"

GAMMA_API_URL = "https://gamma-api.polymarket.com"
CLOB_API_URL = "https://clob.polymarket.com"
CLOB_WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
BINANCE_REST_URL = "https://api.binance.com"
BINANCE_FUTURES_REST_URL = "https://fapi.binance.com"
COINBASE_WS_URL = "wss://ws-feed.exchange.coinbase.com"

# v3.3 Zero-REST shared-memory fast tick bus (/dev/shm/pm_fast_tick_{ASSET}.json)
SHM_DIR = Path(os.getenv("PM_FAST_TICK_DIR", "/dev/shm"))
FAST_TICK_THROTTLE_SEC = 0.025
COINBASE_STALE_SEC = 5.0
EXP306_REALTIME_LEDGER = DATA_DIR / "exp306_realtime_boundary_merge.jsonl"


def fast_tick_path(asset: str) -> Path:
    return SHM_DIR / f"pm_fast_tick_{str(asset).upper()}.json"


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name != "nt":
        return Path(f"/proc/{pid}").exists()
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def cleanup_stale_shm_temp_files(shm_dir: Optional[Path] = None, *, max_age_sec: float = 300.0) -> int:
    """Remove orphaned `pm_fast_tick_*.tmp.<pid>` / `pm_lead_state_*.tmp.<pid>` files left by dead/restarted PIDs."""
    base = Path(shm_dir) if shm_dir is not None else SHM_DIR
    if not base.is_dir():
        return 0
    now = time.time()
    removed = 0
    for pattern in ("pm_fast_tick_*.tmp.*", "pm_lead_state_*.tmp.*"):
        try:
            candidates = list(base.glob(pattern))
        except Exception:
            continue
        for p in candidates:
            try:
                suffix = p.name.rsplit(".tmp.", 1)[-1]
                pid = int(suffix) if suffix.isdigit() else -1
                if pid > 0 and _pid_is_alive(pid):
                    continue
                if pid <= 0 and (now - float(p.stat().st_mtime)) < max_age_sec:
                    continue
                p.unlink(missing_ok=True)
                removed += 1
            except Exception:
                continue
    return removed


def cleanup_orphaned_shm_fast_ticks(
    active_assets: Any,
    shm_dir: Optional[Path] = None,
    *,
    max_age_sec: float = 120.0,
) -> int:
    """Remove orphaned `pm_fast_tick_<ASSET>.json` snapshots for inactive assets whose PID is gone.

    Fail-closed safety: never deletes files belonging to `active_assets`, files fresher than
    `max_age_sec`, or files whose `recorder_<asset>.pid` belongs to a running process.
    """
    base = Path(shm_dir) if shm_dir is not None else SHM_DIR
    if not base.is_dir():
        return 0
    active_set = {str(a or "").strip().upper() for a in (active_assets or ()) if str(a or "").strip()}
    now = time.time()
    removed = 0
    try:
        candidates = list(base.glob("pm_fast_tick_*.json"))
    except Exception:
        return 0
    for p in candidates:
        try:
            stem = p.name[len("pm_fast_tick_"):-len(".json")]
            asset_u = stem.strip().upper()
            if not asset_u or asset_u in active_set:
                continue
            age = now - float(p.stat().st_mtime)
            if age < float(max_age_sec):
                continue
            pid_p = DATA_DIR / f"recorder_{asset_u.lower()}.pid"
            if pid_p.exists():
                try:
                    pid_txt = pid_p.read_text(encoding="utf-8").strip()
                    pid_v = int(pid_txt) if pid_txt.isdigit() else -1
                    if pid_v > 0 and _pid_is_alive(pid_v):
                        continue
                except Exception:
                    pass
            p.unlink(missing_ok=True)
            removed += 1
        except Exception:
            continue
    return removed


# v3.4 BTC -> ETH cross-asset lead-state bridge (separate OS processes share BTC shock state via RAM)
LEAD_STATE_MAX_AGE_MS = 1500.0
LEAD_STATE_THROTTLE_SEC = 0.025
SYMPATHY_BTC_MAX_AGE_MS = 500.0
SYMPATHY_BTC_MIN_VOL_USD = 2_250_000.0
SYMPATHY_BTC_MIN_ABS_OFI = 0.85
SYMPATHY_THRESHOLD_MULT = 0.65
SYMPATHY_MIN_AGE_ASK_MS = 300.0

# v3.4 Adaptive session-volume shock threshold
ADAPTIVE_THRESH_MIN_MULT = 0.65
ADAPTIVE_THRESH_MAX_MULT = 1.35
ADAPTIVE_THRESH_VOL_MULT = 18.0
ADAPTIVE_THRESH_WINDOW_SEC = 300
ADAPTIVE_THRESH_MIN_COVERAGE_SEC = 60.0


_INPROC_BTC_LEAD_STATE: Optional[Dict[str, Any]] = None


def lead_state_path(asset: str = "BTC") -> Path:
    return SHM_DIR / f"pm_lead_state_{str(asset).upper()}.json"


def write_lead_state(state: Dict[str, Any], path: Optional[Path] = None) -> bool:
    """Atomic (tmp + os.replace) write of the BTC lead state into RAM. Never raises."""
    global _INPROC_BTC_LEAD_STATE
    default_btc_path = lead_state_path("BTC")
    path = path or default_btc_path
    if path == default_btc_path and isinstance(state, dict):
        _INPROC_BTC_LEAD_STATE = dict(state)
    try:
        payload = _orjson.dumps(state) if _orjson else json.dumps(state).encode("utf-8")
        tmp = path.with_suffix(f".tmp.{os.getpid()}")
        with open(tmp, "wb") as f:
            f.write(payload)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def read_lead_state_inproc(max_age_ms: float = LEAD_STATE_MAX_AGE_MS, now_ns: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Zero-syscall in-process read when BTC runs in the same uvloop process."""
    st = _INPROC_BTC_LEAD_STATE
    if not st:
        return None
    now_ns = now_ns if now_ns is not None else time.time_ns()
    if (now_ns - int(st.get("ts_ns") or 0)) / 1e6 > max_age_ms:
        return None
    return st


def read_lead_state(path: Optional[Path] = None, max_age_ms: float = LEAD_STATE_MAX_AGE_MS,
                    now_ns: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Reads the BTC lead state; returns None if missing, unparsable or older than max_age_ms (wall clock)."""
    path = path or lead_state_path("BTC")
    try:
        with open(path, "rb") as f:
            raw = f.read()
        st = _orjson.loads(raw) if _orjson else json.loads(raw)
        now_ns = now_ns if now_ns is not None else time.time_ns()
        if (now_ns - int(st.get("ts_ns") or 0)) / 1e6 > max_age_ms:
            return None
        return st
    except Exception:
        return None


def compute_adaptive_shock_threshold(base_threshold: float, avg_100ms_vol_5m: Optional[float]) -> float:
    """effective = clamp(18 * avg_100ms_vol_5m, 0.65 * base, 1.35 * base); base when no baseline."""
    if avg_100ms_vol_5m is None or not math.isfinite(avg_100ms_vol_5m) or avg_100ms_vol_5m <= 0.0:
        return float(base_threshold)
    return min(ADAPTIVE_THRESH_MAX_MULT * base_threshold,
               max(ADAPTIVE_THRESH_MIN_MULT * base_threshold, ADAPTIVE_THRESH_VOL_MULT * avg_100ms_vol_5m))


def evaluate_btc_sympathy(lead: Optional[Dict[str, Any]], eth_flow_dir: str, eth_target_age_ask_ms: Optional[float],
                          now_ns: Optional[int] = None) -> bool:
    """
    BTC-led ETH sympathy: BTC fired a shock within 500ms with vol >= $2.25M and |OFI| >= 0.85 in the
    same direction as ETH flow, and ETH's target Polymarket ask is stale (age_ask_ms >= 300ms).
    """
    if not lead or eth_target_age_ask_ms is None:
        return False
    try:
        now_ns = now_ns if now_ns is not None else time.time_ns()
        shock_ts_ns = int(lead.get("last_shock_ts_ns") or 0)
        if shock_ts_ns <= 0 or (now_ns - shock_ts_ns) / 1e6 > SYMPATHY_BTC_MAX_AGE_MS:
            return False
        if float(lead.get("last_shock_vol_100ms") or 0.0) < SYMPATHY_BTC_MIN_VOL_USD:
            return False
        if abs(float(lead.get("last_shock_ofi_100ms") or 0.0)) < SYMPATHY_BTC_MIN_ABS_OFI:
            return False
        if str(lead.get("last_shock_dir") or "").upper() != str(eth_flow_dir).upper():
            return False
        return float(eth_target_age_ask_ms) >= SYMPATHY_MIN_AGE_ASK_MS
    except Exception:
        return False


def evaluate_realtime_exp306_boundary_and_merge(
    asset: str,
    horizon: str,
    market_id: str,
    up_top: Dict[str, Any],
    down_top: Dict[str, Any],
    spot: float,
    strike_open: float,
    secs_left: float,
    fee_rate: float = 0.07,
    sigma_1h: Optional[float] = None,
    estimated_gas_usd: float = 0.015,
) -> Dict[str, Any]:
    """
    Pillar 5B: Read-only EXP-306 expiry-boundary + complementary merge evaluation.
    - Merge: P_ask(UP) + P_ask(DOWN) + taker fees + gas < 1.00 (>= 1.5c/share net).
    - Boundary: |S - K| / (sigma * sqrt(tau)) >= 3.5 within the final 120s.
    Never places orders; returns a diagnostic record only.
    """
    ask_up = float(up_top.get("best_ask") or 0.0)
    ask_dn = float(down_top.get("best_ask") or 0.0)
    sz_up = float(up_top.get("ask_size_l1") or 0.0)
    sz_dn = float(down_top.get("ask_size_l1") or 0.0)
    merge_net = None
    merge_ok = False
    if 0.0 < ask_up < 1.0 and 0.0 < ask_dn < 1.0 and min(sz_up, sz_dn) > 0:
        fee_up = fee_rate * ask_up * (1.0 - ask_up)
        fee_dn = fee_rate * ask_dn * (1.0 - ask_dn)
        gas_ps = estimated_gas_usd / min(sz_up, sz_dn)
        merge_net = round(1.0 - (ask_up + ask_dn + fee_up + fee_dn + gas_ps), 5)
        merge_ok = merge_net >= 0.015

    if sigma_1h is None:
        _a_up = str(asset).upper()
        sigma_1h = 0.0022 if _a_up == "XAU" else (0.0050 if _a_up == "BTC" else 0.0068)
    boundary_z = None
    boundary_ok = False
    boundary_side = None
    if spot > 0 and strike_open > 0 and 0 < secs_left <= 120.0:
        sig_rem = sigma_1h * math.sqrt(max(secs_left, 1.0) / 3600.0)
        boundary_z = round(abs(spot - strike_open) / (strike_open * max(sig_rem, 1e-9)), 3)
        boundary_side = "UP" if spot >= strike_open else "DOWN"
        boundary_ok = boundary_z >= 3.5

    return {
        "timestamp_unix": time.time(),
        "asset": str(asset).upper(),
        "horizon": horizon,
        "market_id": market_id,
        "secs_left": round(float(secs_left), 1),
        "ask_up": ask_up,
        "ask_down": ask_dn,
        "merge_net_per_share": merge_net,
        "merge_opportunity": merge_ok,
        "boundary_z": boundary_z,
        "boundary_side": boundary_side,
        "boundary_opportunity": boundary_ok,
        "mode": "READ_ONLY_SHADOW",
    }

ASSET_CONFIGS = {
    "BTC": {
        "series_slug": "btc-up-or-down-hourly",
        "binance_symbol": "BTCUSDT",
        "binance_spot_ws": "wss://stream.binance.com:443/ws/btcusdt@trade",
        "binance_futures_ws": "wss://fstream.binance.com:443/ws/btcusdt@trade",
        "default_shock_threshold": 1_500_000.0,
        "telemetry_file": DATA_DIR / "polymarket_hourly_telemetry.jsonl",
        "shock_file": DATA_DIR / "shock_responses.jsonl",
        "correlations_file": DATA_DIR / "leadlag_cross_correlations.jsonl",
        "log_file": DATA_DIR / "recorder.log",
        "pid_file": DATA_DIR / "recorder.pid",
    },
    "ETH": {
        "series_slug": "eth-up-or-down-hourly",
        "binance_symbol": "ETHUSDT",
        "binance_spot_ws": "wss://stream.binance.com:443/ws/ethusdt@trade",
        "binance_futures_ws": "wss://fstream.binance.com:443/ws/ethusdt@trade",
        "default_shock_threshold": 500_000.0,
        "telemetry_file": DATA_DIR / "polymarket_hourly_telemetry_eth.jsonl",
        "shock_file": DATA_DIR / "shock_responses_eth.jsonl",
        "correlations_file": DATA_DIR / "leadlag_cross_correlations_eth.jsonl",
        "log_file": DATA_DIR / "recorder_eth.log",
        "pid_file": DATA_DIR / "recorder_eth.pid",
    },
    "SOL": {
        "series_slug": "solana-up-or-down-hourly",
        "binance_symbol": "SOLUSDT",
        "binance_spot_ws": "wss://stream.binance.com:443/ws/solusdt@trade",
        "binance_futures_ws": "wss://fstream.binance.com:443/ws/solusdt@trade",
        "default_shock_threshold": 250_000.0,
        "telemetry_file": DATA_DIR / "polymarket_hourly_telemetry_sol.jsonl",
        "shock_file": DATA_DIR / "shock_responses_sol.jsonl",
        "correlations_file": DATA_DIR / "leadlag_cross_correlations_sol.jsonl",
        "log_file": DATA_DIR / "recorder_sol.log",
        "pid_file": DATA_DIR / "recorder_sol.pid",
    },
    "XRP": {
        "series_slug": "xrp-up-or-down-hourly",
        "binance_symbol": "XRPUSDT",
        "binance_spot_ws": "wss://stream.binance.com:443/ws/xrpusdt@trade",
        "binance_futures_ws": "wss://fstream.binance.com:443/ws/xrpusdt@trade",
        "default_shock_threshold": 100_000.0,
        "telemetry_file": DATA_DIR / "polymarket_hourly_telemetry_xrp.jsonl",
        "shock_file": DATA_DIR / "shock_responses_xrp.jsonl",
        "correlations_file": DATA_DIR / "leadlag_cross_correlations_xrp.jsonl",
        "log_file": DATA_DIR / "recorder_xrp.log",
        "pid_file": DATA_DIR / "recorder_xrp.pid",
    },
    "BNB": {
        "series_slug": "bnb-up-or-down-hourly",
        "binance_symbol": "BNBUSDT",
        "binance_spot_ws": "wss://stream.binance.com:443/ws/bnbusdt@trade",
        "binance_futures_ws": "wss://fstream.binance.com:443/ws/bnbusdt@trade",
        "default_shock_threshold": 150_000.0,
        "telemetry_file": DATA_DIR / "polymarket_hourly_telemetry_bnb.jsonl",
        "shock_file": DATA_DIR / "shock_responses_bnb.jsonl",
        "correlations_file": DATA_DIR / "leadlag_cross_correlations_bnb.jsonl",
        "log_file": DATA_DIR / "recorder_bnb.log",
        "pid_file": DATA_DIR / "recorder_bnb.pid",
    },
    "DOGE": {
        "series_slug": "doge-up-or-down-hourly",
        "binance_symbol": "DOGEUSDT",
        "binance_spot_ws": "wss://stream.binance.com:443/ws/dogeusdt@trade",
        "binance_futures_ws": "wss://fstream.binance.com:443/ws/dogeusdt@trade",
        "default_shock_threshold": 75_000.0,
        "telemetry_file": DATA_DIR / "polymarket_hourly_telemetry_doge.jsonl",
        "shock_file": DATA_DIR / "shock_responses_doge.jsonl",
        "correlations_file": DATA_DIR / "leadlag_cross_correlations_doge.jsonl",
        "log_file": DATA_DIR / "recorder_doge.log",
        "pid_file": DATA_DIR / "recorder_doge.pid",
    },
    "HYPE": {
        "series_slug": "hype-up-or-down-hourly",
        "binance_symbol": "HYPEUSDT",
        "binance_spot_ws": "",
        "binance_futures_ws": "wss://fstream.binance.com:443/ws/hypeusdt@trade",
        "futures_only_ref": True,
        "default_shock_threshold": 75_000.0,
        "telemetry_file": DATA_DIR / "polymarket_hourly_telemetry_hype.jsonl",
        "shock_file": DATA_DIR / "shock_responses_hype.jsonl",
        "correlations_file": DATA_DIR / "leadlag_cross_correlations_hype.jsonl",
        "log_file": DATA_DIR / "recorder_hype.log",
        "pid_file": DATA_DIR / "recorder_hype.pid",
    },
    "ZEC": {
        "series_slug": "zec-up-or-down-15m",
        "binance_symbol": "ZECUSDT",
        "binance_spot_ws": "wss://stream.binance.com:443/ws/zecusdt@trade",
        "binance_futures_ws": "wss://fstream.binance.com:443/ws/zecusdt@trade",
        "coinbase_product": "ZEC-USD",
        "default_shock_threshold": 50_000.0,
        "telemetry_file": DATA_DIR / "polymarket_hourly_telemetry_zec.jsonl",
        "shock_file": DATA_DIR / "shock_responses_zec.jsonl",
        "correlations_file": DATA_DIR / "leadlag_cross_correlations_zec.jsonl",
        "log_file": DATA_DIR / "recorder_zec.log",
        "pid_file": DATA_DIR / "recorder_zec.pid",
    },
    "XAU": {
        "series_slug": "gold-up-or-down-1h",
        "binance_symbol": "XAUUSDT",
        "binance_spot_ws": "",
        "binance_futures_ws": "wss://fstream.binance.com:443/ws/xauusdt@trade",
        "futures_only_ref": True,
        "coinbase_product": "USDT-USD",
        "default_shock_threshold": 200_000.0,
        "telemetry_file": DATA_DIR / "polymarket_hourly_telemetry_xau.jsonl",
        "shock_file": DATA_DIR / "shock_responses_xau.jsonl",
        "correlations_file": DATA_DIR / "leadlag_cross_correlations_xau.jsonl",
        "log_file": DATA_DIR / "recorder_xau.log",
        "pid_file": DATA_DIR / "recorder_xau.pid",
    },
    "XAG": {
        "series_slug": "silver-up-or-down-1h",
        "binance_symbol": "XAGUSDT",
        "binance_spot_ws": "",
        "binance_futures_ws": "wss://fstream.binance.com:443/ws/xagusdt@trade",
        "futures_only_ref": True,
        "coinbase_product": "USDT-USD",
        "default_shock_threshold": 150_000.0,
        "telemetry_file": DATA_DIR / "polymarket_hourly_telemetry_xag.jsonl",
        "shock_file": DATA_DIR / "shock_responses_xag.jsonl",
        "correlations_file": DATA_DIR / "leadlag_cross_correlations_xag.jsonl",
        "log_file": DATA_DIR / "recorder_xag.log",
        "pid_file": DATA_DIR / "recorder_xag.pid",
    },
}

logger = logging.getLogger("PolymarketDualFeed1H")

_FAST_IPC_SOCK = None
_FAST_IPC_ADDR = b"\x00polymarket_shock_notify"
_IPC_SEND_FAILURES = 0
_IPC_LAST_WARN_TS = 0.0
_LAST_GLOBAL_PREWARM_IPC_TS = 0.0


def _broadcast_fast_trigger_ipc(data: bytes) -> bool:
    """Zero-disk-jitter RAM datagram push to harvester (~15 us on Linux abstract AF_UNIX)."""
    global _FAST_IPC_SOCK, _IPC_SEND_FAILURES, _IPC_LAST_WARN_TS
    if os.name == "nt":
        return True
    try:
        import socket
        if _FAST_IPC_SOCK is None:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 262144)
            except OSError:
                pass
            s.setblocking(False)
            _FAST_IPC_SOCK = s
        # Resolved per send so `POLYMARKET_IPC_SOCKET_NAME` (same env var the harvester listens on) isolates tests
        ipc_addr = b"\x00" + os.environ.get("POLYMARKET_IPC_SOCKET_NAME", "polymarket_shock_notify").encode("utf-8")
        _FAST_IPC_SOCK.sendto(data, ipc_addr)
        return True
    except Exception as e:
        _IPC_SEND_FAILURES += 1
        now_u = time.time()
        if (now_u - _IPC_LAST_WARN_TS) >= 60.0:
            _IPC_LAST_WARN_TS = now_u
            logger.warning(f"[FAST IPC NOTICE] Abstract socket send missed ({_IPC_SEND_FAILURES} total, disk fallback active): {e}")
        return False


def _dumps_compact(payload: Dict[str, Any]) -> str:
    """Compact whitespace-free JSON serialization for high-frequency JSONL telemetry."""
    if _orjson is not None:
        return _orjson.dumps(payload).decode("utf-8")
    return json.dumps(payload, separators=(",", ":"))


_JSONL_BATCH_BUFFERS: Dict[str, List[str]] = {}
_JSONL_BATCH_FIRST_TS: Dict[str, float] = {}


def flush_jsonl_batches(target_path: Optional[Path] = None) -> int:
    """Flushes coalesced non-IPC JSONL telemetry buffers to disk (`D-010` syscall diet)."""
    flushed_lines = 0
    keys = [str(target_path)] if target_path is not None else list(_JSONL_BATCH_BUFFERS.keys())
    for k in keys:
        lines = _JSONL_BATCH_BUFFERS.pop(k, None)
        _JSONL_BATCH_FIRST_TS.pop(k, None)
        if not lines:
            continue
        _atomic_append_jsonl(Path(k), "".join(lines), broadcast_ipc=False)
        flushed_lines += len(lines)
    return flushed_lines


def _batched_append_jsonl(
    path: Path,
    line_str: str,
    *,
    max_lines: int = 16,
    max_age_sec: float = 2.0,
) -> int:
    """Coalesces non-urgent disk telemetry lines into bounded batches (`<= 16` lines or `2.0s`)."""
    if not line_str.endswith("\n"):
        line_str += "\n"
    key = str(path)
    now_m = time.monotonic()
    if key not in _JSONL_BATCH_BUFFERS and len(_JSONL_BATCH_BUFFERS) >= 32:
        flush_jsonl_batches()
    buf = _JSONL_BATCH_BUFFERS.setdefault(key, [])
    if not buf:
        _JSONL_BATCH_FIRST_TS[key] = now_m
    buf.append(line_str)
    if len(buf) >= max_lines or (now_m - _JSONL_BATCH_FIRST_TS.get(key, now_m)) >= max_age_sec:
        return flush_jsonl_batches(path)
    return 0


import atexit as _atexit

_atexit.register(flush_jsonl_batches)


def _atomic_append_jsonl(path: Path, line_str: str, broadcast_ipc: bool = True) -> None:
    """Atomically appends a single JSONL line across concurrent BTC/ETH recorder processes."""
    if not line_str.endswith("\n"):
        line_str += "\n"
    data = line_str.encode("utf-8")
    if broadcast_ipc and (path == TRIGGER_FILE or str(path).endswith("live_shock_triggers.jsonl")):
        _broadcast_fast_trigger_ipc(data)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o664)
    try:
        try:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX)
        except Exception:
            pass
        os.write(fd, data)
    finally:
        try:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
        except Exception:
            pass
        os.close(fd)


def _encode_trigger_fast(payload: Dict[str, Any]) -> Tuple[bytes, str]:
    """Serializes trigger payload once via orjson, returning (raw_bytes, line_str)."""
    if _orjson is not None:
        raw = _orjson.dumps(payload) + b"\n"
        return raw, raw.decode("utf-8")
    line_str = json.dumps(payload) + "\n"
    return line_str.encode("utf-8"), line_str


def _dispatch_trigger_fast(path: Path, payload: Dict[str, Any], defer_ipc: bool = False) -> Tuple[bytes, str]:
    """Serializes via orjson, broadcasts RAM IPC immediately (unless defer_ipc=True for coalescing), returns (raw_bytes, line_str)."""
    raw, line_str = _encode_trigger_fast(payload)
    if not defer_ipc and (path == TRIGGER_FILE or str(path).endswith("live_shock_triggers.jsonl")):
        _broadcast_fast_trigger_ipc(raw)
    return raw, line_str


def _persist_trigger_nonblocking(path: Path, line_str: str) -> None:
    """
    Fast non-blocking page-cache append after BOTH 1h & 15m RAM IPC datagrams have already fired.
    Attempts LOCK_EX | LOCK_NB (~15us page-cache write); if another recorder holds the lock,
    offloads blocking flock wait to run_in_executor so the asyncio loop never stalls.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    data = line_str.encode("utf-8")
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        try:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            fd = -1  # sentinel: already closed; finally must not unlock/close a recycled fd number
            try:
                loop = asyncio.get_running_loop()
                loop.run_in_executor(None, _atomic_append_jsonl, path, line_str, False)
                return
            except RuntimeError:
                _atomic_append_jsonl(path, line_str, False)
                return
        except Exception:
            pass
        os.write(fd, data)
    finally:
        if fd >= 0:
            try:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_UN)
            except Exception:
                pass
            try:
                os.close(fd)
            except OSError:
                pass

def setup_logging(asset: str = "BTC"):
    cfg = ASSET_CONFIGS.get(asset.upper(), ASSET_CONFIGS["BTC"])
    log_file = cfg["log_file"]
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s UTC] [%(levelname)s] [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[logging.FileHandler(log_file)] + ([logging.StreamHandler(sys.stdout)] if sys.stdout.isatty() else [])
    )
    global logger
    logger = logging.getLogger(f"PolymarketDualFeed1H-{asset.upper()}")

DEFAULT_FEE_RATE = 0.072  # 2026 Polymarket crypto fee parameter (7.2% * p * (1 - p))
TICKET_CAPACITY_LEVELS = [1.0, 5.0, 20.0, 25.0, 50.0, 100.0, 150.0, 200.0, 250.0]  # USD Notional capacity surface
CORRELATION_LAGS_MS = [-1000, -500, -250, -100, -50, 0, 50, 100, 250, 500, 1000]


def calculate_per_share_taker_fee(price: float, fee_rate: float = DEFAULT_FEE_RATE, fee_exponent: float = 1.0) -> float:
    """
    Computes Polymarket crypto taker fee per share: feeRate * (p * (1 - p)) ** fee_exponent.
    Multiply by the number of shares (not dollar notional) for the USD fee. Makers pay zero fee.
    (Renamed from the recorder's 2-arg calculate_taker_fee to avoid colliding with the executor's
    4-arg calculate_taker_fee(notional_usd, price, fee_rate, fee_exponent) in the unified bundle.)
    """
    p = max(0.001, min(0.999, price))
    return fee_rate * ((p * (1.0 - p)) ** fee_exponent)


class L2OrderBook:
    """
    Maintains continuous in-memory full L2 orderbook with exact microstructure invariants,
    OBI/microprice reconciliation, and tripartite quote age tracking.
    """
    def __init__(self, asset_id: str):
        self.asset_id = str(asset_id)
        self.token_id = str(asset_id)
        self.bids: Dict[float, float] = {}  # px -> sz
        self.asks: Dict[float, float] = {}  # px -> sz
        
        # Tripartite quote age tracking
        self.last_book_update_ts: float = 0.0
        self.last_best_bid_change_ts: float = 0.0
        self.last_best_ask_change_ts: float = 0.0
        
        self.prev_best_bid: Tuple[float, float] = (0.0, 0.0)  # (px, sz)
        self.prev_best_ask: Tuple[float, float] = (1.0, 0.0)  # (px, sz)
        
        self.book_sequence_id: int = 0
        self.tob_version: int = 0
        self.tob_price_version: int = 0
        self._last_tob_sig: Tuple[float, float, float, float] = (0.0, 1.0, 0.0, 0.0)
        self._last_tob_px_sig: Tuple[float, float] = (0.0, 1.0)
        self._top_levels: int = 15
        self._near_top_band: float = 0.03
        self.microprice_formula = "(best_ask * bid_sz_1 + best_bid * ask_sz_1) / (bid_sz_1 + ask_sz_1)"
        self.obi_depth_levels = 5

        # v3.4 sorted-level cache: deltas only mark the book dirty; sorting happens lazily, at most
        # once per book change, when get_metrics() is called (never on every WebSocket delta).
        self._dirty: bool = True
        self._best_bid_dirty: bool = True
        self._best_ask_dirty: bool = True
        self._cached_best_bid: float = 0.0
        self._cached_best_ask: float = 1.0
        self._sorted_bids: List[Tuple[float, float]] = []
        self._sorted_asks: List[Tuple[float, float]] = []
        self._bid_birth_ts: Dict[float, float] = {}
        self._ask_birth_ts: Dict[float, float] = {}
        self._empty_ask_since_ts: float = 0.0
        self._metrics_cache_key: Optional[Tuple[int, float, bool]] = None
        self._metrics_cache_payload: Optional[Dict[str, Any]] = None
        self._tob_cache_seq: int = -1
        self._tob_cache_payload: Optional[Dict[str, Any]] = None
        self._tob_dirty: bool = True
        self._tob_bid_floor: float = 0.0
        self._tob_ask_ceil: float = 1.0

    def _sorted_levels(self) -> Tuple[List[Tuple[float, float]], List[Tuple[float, float]]]:
        if self._dirty:
            self._sorted_bids = sorted(self.bids.items(), key=lambda x: x[0], reverse=True)
            self._sorted_asks = sorted(self.asks.items(), key=lambda x: x[0])
            self._dirty = False
        return self._sorted_bids, self._sorted_asks

    def _check_top_changes(self, now_ts: float, *, near_top_changed: bool = False):
        # O(1) cached best-level lookup on interior deltas; falls back to max/min only when best level is popped.
        if self.bids:
            if self._best_bid_dirty or self._cached_best_bid not in self.bids:
                self._cached_best_bid = max(self.bids)
                self._best_bid_dirty = False
            bb = self._cached_best_bid
            curr_best_bid = (bb, self.bids[bb])
            prev_bb = self.prev_best_bid[0]
            if prev_bb > 0.0 and bb < prev_bb - 1e-9:
                self._bid_birth_ts[bb] = now_ts
                self.last_best_bid_change_ts = now_ts
            else:
                self.last_best_bid_change_ts = self._bid_birth_ts.get(bb, now_ts)
        else:
            self._cached_best_bid = 0.0
            self._best_bid_dirty = False
            curr_best_bid = (0.0, 0.0)
            self.last_best_bid_change_ts = 0.0
        if self.asks:
            if self._best_ask_dirty or self._cached_best_ask not in self.asks:
                self._cached_best_ask = min(self.asks)
                self._best_ask_dirty = False
            ba = self._cached_best_ask
            curr_best_ask = (ba, self.asks[ba])
            prev_ba = self.prev_best_ask[0]
            if 0.0 < prev_ba < 1.0 and ba > prev_ba + 1e-9:
                self._ask_birth_ts[ba] = now_ts
                self.last_best_ask_change_ts = now_ts
            else:
                self.last_best_ask_change_ts = self._ask_birth_ts.get(ba, now_ts)
            self._empty_ask_since_ts = 0.0
        else:
            self._cached_best_ask = 1.0
            self._best_ask_dirty = False
            curr_best_ask = (1.0, 0.0)
            if self._empty_ask_since_ts <= 0.0:
                self._empty_ask_since_ts = now_ts
            self.last_best_ask_change_ts = 0.0
        self.prev_best_bid = curr_best_bid
        self.prev_best_ask = curr_best_ask
        new_tob_sig = (
            round(curr_best_bid[0], 4),
            round(curr_best_ask[0], 4),
            round(curr_best_bid[1], 1),
            round(curr_best_ask[1], 1),
        )
        if near_top_changed or new_tob_sig != self._last_tob_sig:
            self._last_tob_sig = new_tob_sig
            self.tob_version += 1
        new_px_sig = (new_tob_sig[0], new_tob_sig[1])
        if new_px_sig != self._last_tob_px_sig:
            self._last_tob_px_sig = new_px_sig
            self.tob_price_version += 1

    def _prune_deep_levels(self, max_keep: int = 40, trigger_len: int = 80) -> int:
        """Bounds retained L2 price levels & birth timestamps so multi-hour books never leak dust levels (`F-01`)."""
        dropped = 0
        if len(self.bids) > trigger_len:
            for px_drop in sorted(self.bids.keys(), reverse=True)[max_keep:]:
                self.bids.pop(px_drop, None)
                self._bid_birth_ts.pop(px_drop, None)
                dropped += 1
            self._dirty = True
        elif len(self._bid_birth_ts) > len(self.bids) + 8:
            for px_stale in [px for px in list(self._bid_birth_ts.keys()) if px not in self.bids]:
                self._bid_birth_ts.pop(px_stale, None)
        if len(self.asks) > trigger_len:
            for px_drop in sorted(self.asks.keys())[max_keep:]:
                self.asks.pop(px_drop, None)
                self._ask_birth_ts.pop(px_drop, None)
                dropped += 1
            self._dirty = True
        elif len(self._ask_birth_ts) > len(self.asks) + 8:
            for px_stale in [px for px in list(self._ask_birth_ts.keys()) if px not in self.asks]:
                self._ask_birth_ts.pop(px_stale, None)
        return dropped

    def apply_snapshot(self, bids: List[Dict[str, str]], asks: List[Dict[str, str]]):
        now_ts = time.time()
        self.bids = {float(b["price"]): float(b["size"]) for b in bids if float(b["size"]) > 0}
        self.asks = {float(a["price"]): float(a["size"]) for a in asks if float(a["size"]) > 0}
        self._bid_birth_ts = {px: self._bid_birth_ts.get(px, now_ts) for px in self.bids}
        self._ask_birth_ts = {px: self._ask_birth_ts.get(px, now_ts) for px in self.asks}
        self._prune_deep_levels()
        self.last_book_update_ts = now_ts
        self.book_sequence_id += 1
        self._dirty = True
        self._tob_dirty = True
        self._best_bid_dirty = True
        self._best_ask_dirty = True
        self._check_top_changes(now_ts, near_top_changed=True)

    def apply_price_changes(self, changes: List[Dict[str, str]]):
        now_ts = time.time()
        near_top_changed = False
        tob_affected = self._tob_dirty
        ref_bb = self._cached_best_bid
        ref_ba = self._cached_best_ask
        tob_b_floor = self._tob_bid_floor
        tob_a_ceil = self._tob_ask_ceil
        near_band = float(getattr(self, "_near_top_band", 0.03))
        for c in changes:
            px = float(c["price"])
            sz = float(c["size"])
            side = c.get("side", "").upper()
            if side == "BUY":
                is_near_b = ref_bb <= 0.0 or px >= (ref_bb - near_band)
                if is_near_b:
                    near_top_changed = True
                if not tob_affected and px >= tob_b_floor - 1e-9:
                    tob_affected = True
                if sz <= 0:
                    self.bids.pop(px, None)
                    self._bid_birth_ts.pop(px, None)
                    if abs(px - self._cached_best_bid) < 1e-9:
                        self._best_bid_dirty = True
                        tob_affected = True
                else:
                    if is_near_b or tob_affected:
                        old_b = self.bids.get(px, 0.0)
                        if old_b <= 0.0 or sz >= old_b * 1.25:
                            self._bid_birth_ts[px] = now_ts
                    self.bids[px] = sz
                    if px > self._cached_best_bid:
                        self._cached_best_bid = px
                        self._best_bid_dirty = False
                        tob_affected = True
            elif side == "SELL":
                is_near_a = ref_ba >= 1.0 or px <= (ref_ba + near_band)
                if is_near_a:
                    near_top_changed = True
                if not tob_affected and px <= tob_a_ceil + 1e-9:
                    tob_affected = True
                if sz <= 0:
                    self.asks.pop(px, None)
                    self._ask_birth_ts.pop(px, None)
                    if abs(px - self._cached_best_ask) < 1e-9:
                        self._best_ask_dirty = True
                        tob_affected = True
                else:
                    if is_near_a or tob_affected:
                        old_a = self.asks.get(px, 0.0)
                        if old_a <= 0.0 or sz >= old_a * 1.25:
                            self._ask_birth_ts[px] = now_ts
                    self.asks[px] = sz
                    if px < self._cached_best_ask:
                        self._cached_best_ask = px
                        self._best_ask_dirty = False
                        tob_affected = True
        if (
            len(self.bids) > 80
            or len(self.asks) > 80
            or len(self._bid_birth_ts) > len(self.bids) + 32
            or len(self._ask_birth_ts) > len(self.asks) + 32
        ):
            self._prune_deep_levels()
        self.last_book_update_ts = now_ts
        self.book_sequence_id += 1
        if changes:
            self._dirty = True
            if tob_affected:
                self._tob_dirty = True
            elif self._tob_cache_payload is not None:
                self._tob_cache_seq = self.book_sequence_id
        if tob_affected or near_top_changed or self._best_bid_dirty or self._best_ask_dirty:
            self._check_top_changes(now_ts, near_top_changed=near_top_changed)

    def top_of_book(self, obs_ts: Optional[float] = None) -> Dict[str, Any]:
        """Lightweight O(1) cached top-of-book snapshot for the 25ms shared-memory tick bus."""
        t_now = obs_ts if obs_ts is not None else time.time()
        base = self._tob_cache_payload
        if base is None or self._tob_dirty or self._tob_cache_seq != self.book_sequence_id:
            top_k = int(getattr(self, "_top_levels", 15))
            if not self._dirty:
                top_bids = self._sorted_bids[:top_k]
                top_asks = self._sorted_asks[:top_k]
            else:
                top_bids = (
                    heapq.nlargest(top_k, self.bids.items())
                    if len(self.bids) > top_k * 2
                    else sorted(self.bids.items(), key=lambda x: x[0], reverse=True)[:top_k]
                )
                top_asks = (
                    heapq.nsmallest(top_k, self.asks.items())
                    if len(self.asks) > top_k * 2
                    else sorted(self.asks.items(), key=lambda x: x[0])[:top_k]
                )
            best_bid, bid_sz = top_bids[0] if top_bids else (0.0, 0.0)
            best_ask, ask_sz = top_asks[0] if top_asks else (1.0, 0.0)
            denom = bid_sz + ask_sz
            base = {
                "best_bid": round(best_bid, 4),
                "best_ask": round(best_ask, 4),
                "bid_size_l1": round(bid_sz, 2),
                "ask_size_l1": round(ask_sz, 2),
                "spread": round(best_ask - best_bid, 4),
                "is_crossed": bool(best_bid > 0.0 and best_ask < 1.0 and best_bid >= best_ask),
                "q_mid": round((best_bid + best_ask) / 2.0, 4),
                "obi_l1": round((bid_sz - ask_sz) / denom, 3) if denom > 0 else 0.0,
                "raw_top_bids": top_bids,
                "raw_top_asks": top_asks,
                "_has_asks": bool(top_asks),
            }
            self._tob_bid_floor = top_bids[-1][0] if len(top_bids) >= top_k else 0.0
            self._tob_ask_ceil = top_asks[-1][0] if len(top_asks) >= top_k else 1.0
            self._tob_cache_seq = self.book_sequence_id
            self._tob_cache_payload = base
            self._tob_dirty = False
        out = dict(base)
        has_asks = out.pop("_has_asks", True)
        out["age_book_ms"] = round((t_now - self.last_book_update_ts) * 1000.0, 1) if self.last_book_update_ts > 0 else None
        out["age_ask_ms"] = round((t_now - self.last_best_ask_change_ts) * 1000.0, 1) if self.last_best_ask_change_ts > 0 else None
        out["empty_ask_ms"] = round((t_now - self._empty_ask_since_ts) * 1000.0, 1) if (not has_asks and self._empty_ask_since_ts > 0) else None
        return out

    def get_metrics(
        self,
        obs_ts: Optional[float] = None,
        fee_rate: float = DEFAULT_FEE_RATE,
        compact: bool = False,
    ) -> Dict[str, Any]:
        t_now = obs_ts if obs_ts is not None else time.time()
        # Tripartite Quote Ages (in milliseconds) — always computed from t_now
        age_book_ms = round((t_now - self.last_book_update_ts) * 1000.0, 1) if self.last_book_update_ts > 0 else None
        age_bid_ms = round((t_now - self.last_best_bid_change_ts) * 1000.0, 1) if self.last_best_bid_change_ts > 0 else None
        age_ask_ms = round((t_now - self.last_best_ask_change_ts) * 1000.0, 1) if self.last_best_ask_change_ts > 0 else None

        cache_key = (self.book_sequence_id, float(fee_rate), bool(compact))
        if self._metrics_cache_key == cache_key and self._metrics_cache_payload is not None:
            res = dict(self._metrics_cache_payload)
            res["age_book_ms"] = age_book_ms
            res["age_bid_ms"] = age_bid_ms
            res["age_ask_ms"] = age_ask_ms
            res["empty_ask_ms"] = (
                round((t_now - self._empty_ask_since_ts) * 1000.0, 1)
                if (not self.asks and getattr(self, "_empty_ask_since_ts", 0.0) > 0)
                else None
            )
            return res

        sorted_bids, sorted_asks = self._sorted_levels()

        best_bid = sorted_bids[0][0] if sorted_bids else 0.0
        bid_sz_1 = sorted_bids[0][1] if sorted_bids else 0.0
        best_ask = sorted_asks[0][0] if sorted_asks else 1.0
        ask_sz_1 = sorted_asks[0][1] if sorted_asks else 0.0

        # Book Consistency Invariants
        is_crossed = bool(best_bid > 0 and best_ask < 1.0 and best_bid >= best_ask)
        spread = best_ask - best_bid
        q_mid = (best_bid + best_ask) / 2.0

        # Top-of-Book Level 1 OBI & Microprice
        l1_denom = bid_sz_1 + ask_sz_1
        if l1_denom > 0:
            obi_l1 = (bid_sz_1 - ask_sz_1) / l1_denom
            q_micro = (best_bid * ask_sz_1 + best_ask * bid_sz_1) / l1_denom
        else:
            obi_l1 = 0.0
            q_micro = q_mid

        # Runtime Invariant Enforcement: sign(q_micro - q_mid) MUST equal sign(obi_l1)
        if not is_crossed and l1_denom > 0 and spread > 1e-5:
            if (obi_l1 > 1e-4 and q_micro < q_mid - 1e-4) or (obi_l1 < -1e-4 and q_micro > q_mid + 1e-4):
                logger.warning(
                    f"[BOOK INVARIANT NOTICE] OBI_L1={obi_l1:.4f}, q_micro={q_micro:.4f}, q_mid={q_mid:.4f}"
                )

        # Multi-level Depth OBI (Top 5 levels)
        top_bid_vol = sum(sz for _, sz in sorted_bids[:self.obi_depth_levels])
        top_ask_vol = sum(sz for _, sz in sorted_asks[:self.obi_depth_levels])
        depth_denom = top_bid_vol + top_ask_vol
        obi_depth = (top_bid_vol - top_ask_vol) / depth_denom if depth_denom > 0 else 0.0

        taker_fee = calculate_per_share_taker_fee(best_ask, fee_rate)
        executable_hurdle = best_ask + taker_fee

        # Single-pass O(L) Crossing Cost & Execution Surface across sorted ticket sizes
        execution_surface: Dict[str, Any] = {}
        cap_levels = (20.0, 25.0, 50.0) if compact else sorted(TICKET_CAPACITY_LEVELS)
        if sorted_asks:
            dollar_spent = 0.0
            shares_bought = 0.0
            total_fees = 0.0
            ask_idx = 0
            n_asks = len(sorted_asks)
            cur_px, cur_rem_sz = sorted_asks[0]
            for notional in cap_levels:
                while ask_idx < n_asks and dollar_spent < notional - 1e-6:
                    lvl_notional = cur_px * cur_rem_sz
                    need = notional - dollar_spent
                    if lvl_notional <= need:
                        shares = cur_rem_sz
                        fill_dollars = lvl_notional
                        dollar_spent += fill_dollars
                        shares_bought += shares
                        total_fees += shares * fee_rate * cur_px * (1.0 - cur_px)
                        ask_idx += 1
                        if ask_idx < n_asks:
                            cur_px, cur_rem_sz = sorted_asks[ask_idx]
                    else:
                        shares = need / cur_px
                        dollar_spent += need
                        shares_bought += shares
                        total_fees += shares * fee_rate * cur_px * (1.0 - cur_px)
                        cur_rem_sz -= shares

                if shares_bought > 0:
                    depth_sufficient = bool(dollar_spent >= notional - 1e-3)
                    vwap_val = round(dollar_spent / shares_bought, 4)
                    effective_px = round((dollar_spent + total_fees) / shares_bought, 4)
                    crossing_cost = round(effective_px - q_mid, 4)
                    if vwap_val < best_ask - 1e-4:
                        vwap_val = round(best_ask, 4)
                    execution_surface[f"vwap_${int(notional)}"] = vwap_val
                    execution_surface[f"depth_sufficient_${int(notional)}"] = depth_sufficient
                    if not compact:
                        execution_surface[f"effective_price_${int(notional)}"] = effective_px
                        execution_surface[f"crossing_cost_${int(notional)}"] = crossing_cost
                        execution_surface[f"fill_fees_${int(notional)}"] = round(total_fees, 5)
                    elif notional == 50.0:
                        execution_surface["effective_price_$50"] = effective_px
                        execution_surface["fill_fees_$50"] = round(total_fees, 5)
        elif not compact:
            for notional in cap_levels:
                execution_surface[f"vwap_${int(notional)}"] = None
                execution_surface[f"effective_price_${int(notional)}"] = None
                execution_surface[f"crossing_cost_${int(notional)}"] = None
                execution_surface[f"fill_fees_${int(notional)}"] = None

        empty_ask_ms = (
            round((t_now - self._empty_ask_since_ts) * 1000.0, 1)
            if (not sorted_asks and getattr(self, "_empty_ask_since_ts", 0.0) > 0)
            else None
        )

        if compact:
            static_payload: Dict[str, Any] = {
                "best_bid": round(best_bid, 4),
                "best_ask": round(best_ask, 4),
                "bid_size_l1": round(bid_sz_1, 2),
                "ask_size_l1": round(ask_sz_1, 2),
                "spread": round(spread, 4),
                "q_mid": round(q_mid, 4),
                "q_micro": round(q_micro, 4),
                "obi_l1": round(obi_l1, 3),
                "obi_depth": round(obi_depth, 3),
                "book_sequence_id": self.book_sequence_id,
                "book_timestamp": round(self.last_book_update_ts, 3) if self.last_book_update_ts > 0 else 0.0,
                "is_crossed": is_crossed,
                "age_book_ms": age_book_ms,
                "age_bid_ms": age_bid_ms,
                "age_ask_ms": age_ask_ms,
                "empty_ask_ms": empty_ask_ms,
                "taker_fee": round(taker_fee, 5),
                "executable_hurdle": round(executable_hurdle, 5),
                **execution_surface,
                "raw_top_bids": sorted_bids[:10],
                "raw_top_asks": sorted_asks[:10],
            }
        else:
            static_payload = {
                "best_bid": round(best_bid, 4),
                "best_ask": round(best_ask, 4),
                "bid_size_l1": round(bid_sz_1, 2),
                "ask_size_l1": round(ask_sz_1, 2),
                "spread": round(spread, 4),
                "q_mid": round(q_mid, 4),
                "q_micro": round(q_micro, 4),
                "obi_l1": round(obi_l1, 3),
                "obi_depth": round(obi_depth, 3),
                "obi_depth_levels": self.obi_depth_levels,
                "microprice_formula": self.microprice_formula,
                "book_sequence_id": self.book_sequence_id,
                "book_timestamp": self.last_book_update_ts,
                "is_crossed": is_crossed,
                "age_book_ms": age_book_ms,
                "age_bid_ms": age_bid_ms,
                "age_ask_ms": age_ask_ms,
                "empty_ask_ms": empty_ask_ms,
                "taker_fee": round(taker_fee, 5),
                "executable_hurdle": round(executable_hurdle, 5),
                **execution_surface,
                "raw_top_bids": sorted_bids[:15],
                "raw_top_asks": sorted_asks[:15],
            }

        self._metrics_cache_key = cache_key
        self._metrics_cache_payload = static_payload
        return dict(static_payload)


class PolymarketDualFeed1HRecorder:
    riskless_bus_only: bool = False

    def __init__(
        self,
        asset: str = "BTC",
        shock_threshold: Optional[float] = None,
        riskless_bus_only: bool = False,
    ):
        self.asset = asset.upper()
        if self.asset not in ASSET_CONFIGS:
            raise ValueError(f"Unsupported asset {self.asset}. Must be one of: {list(ASSET_CONFIGS.keys())}")
        self.riskless_bus_only: bool = bool(
            riskless_bus_only or os.environ.get("POLYMARKET_RISKLESS_BUS_ONLY") == "1"
        )
        self.cfg = ASSET_CONFIGS[self.asset]
        self.series_slug = self.cfg["series_slug"]
        self.binance_symbol = self.cfg["binance_symbol"]
        self.binance_spot_ws = (
            self.cfg["binance_spot_ws"].replace("@trade", "@aggTrade")
            if self.riskless_bus_only and self.cfg.get("binance_spot_ws")
            else self.cfg["binance_spot_ws"]
        )
        self.binance_futures_ws = (
            self.cfg["binance_futures_ws"].replace("@trade", "@aggTrade")
            if self.riskless_bus_only and self.cfg.get("binance_futures_ws")
            else self.cfg["binance_futures_ws"]
        )
        self.futures_only_ref: bool = bool(self.cfg.get("futures_only_ref", False))
        self.shock_threshold_usd = shock_threshold if shock_threshold is not None else self.cfg["default_shock_threshold"]
        
        self.telemetry_file = self.cfg["telemetry_file"]
        self.shock_file = self.cfg["shock_file"]
        self.correlations_file = self.cfg["correlations_file"]
        self.pid_file = self.cfg["pid_file"]
        self.log_file = self.cfg["log_file"]

        self.session: Optional[aiohttp.ClientSession] = None
        self.current_market: Optional[Dict[str, Any]] = None
        self.market_15m: Optional[Dict[str, Any]] = None
        self.market_5m: Optional[Dict[str, Any]] = None
        self.market_4h: Optional[Dict[str, Any]] = None
        self.books: Dict[str, L2OrderBook] = {}

        # Trade queues: (t_local_ns, exchange_event_ms, exchange_trade_ms, notional, is_buyer, px)
        _q_cap = 64 if self.riskless_bus_only else 30000
        self.spot_trades: collections.deque = collections.deque(maxlen=_q_cap)
        self.futures_trades: collections.deque = collections.deque(maxlen=_q_cap)
        self.basis_history: collections.deque = collections.deque(maxlen=128 if self.riskless_bus_only else 2000)  # (t_mono_ns, basis_bps)

        # Real-time state
        self.spot_price: float = 0.0
        self.futures_price: float = 0.0
        self.spot_price_ts: float = 0.0
        self.futures_price_ts: float = 0.0
        self.basis_usd: float = 0.0
        self.basis_bps: float = 0.0
        self.finalized_1h_open: float = 0.0
        
        # Fee configuration parameters
        self.fee_rate_market: float = DEFAULT_FEE_RATE
        self.fee_exponent: float = 1.0
        self.fee_source: str = "polymarket_crypto_schedule_v1"
        self.fee_enabled: bool = True
        self.fee_formula_version: str = "taker_fee_c_times_rate_times_p_one_minus_p"

        # Clock synchronization and offset estimation (Point 3)
        self.clock_offset_ms: float = 0.0
        self.clock_uncertainty_ms: float = 0.0
        self.last_clock_sync_ts: float = 0.0

        self.last_shock_ts: float = 0.0
        self.last_shock_ts_by_source: Dict[str, float] = defaultdict(float)
        self.last_cross_corr_ts: float = 0.0
        self.active_burst_tasks: Set[asyncio.Task] = set()
        self.running: bool = True
        self.clob_ws_connected: bool = False
        self.last_clob_ws_msg_ts: float = 0.0
        self._last_stale_exch_warn_ts: float = 0.0

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.telemetry_15m_file: Path = DATA_DIR / f"polymarket_15m_telemetry_{self.asset.lower()}.jsonl"
        self.telemetry_5m_file: Path = DATA_DIR / f"polymarket_5m_telemetry_{self.asset.lower()}.jsonl"
        self.telemetry_4h_file: Path = DATA_DIR / f"polymarket_4h_telemetry_{self.asset.lower()}.jsonl"
        self._last_telem_bbo_by_hz: Dict[str, Tuple[float, Tuple[Any, ...]]] = {}
        self._spot_1m_bucket: int = 0
        self._last_1m_spot: float = 0.0
        self._rolling_sigma_1h: float = {
            "XAU": 0.0022,
            "BTC": 0.0050,
            "ETH": 0.0068,
            "BNB": 0.0068,
            "SOL": 0.0075,
            "XRP": 0.0080,
            "DOGE": 0.0095,
            "HYPE": 0.0110,
        }.get(self.asset, 0.0068)

        # v3.3 Coinbase composite venue feed (fail-open) + /dev/shm fast tick bus
        self.coinbase_product = str(self.cfg.get("coinbase_product") or f"{self.asset}-USD")
        self.coinbase_spot: float = 0.0
        self.coinbase_spot_ts: float = 0.0
        self.coinbase_history: collections.deque = collections.deque(maxlen=120 if self.riskless_bus_only else 600)  # (t_unix, px)
        self._venue_div_history: collections.deque = collections.deque(maxlen=60 if self.riskless_bus_only else 200)  # causal rolling USDT/USD basis bps
        self._raw_usd_history: collections.deque = collections.deque(maxlen=180 if self.riskless_bus_only else 1500)  # (t_unix, uncalibrated_usd_px)
        self._cl_to_raw_usd_ratio: float = 1.0
        self._cl_basis_anchor_ts: float = 0.0
        self._cl_proxy_history: collections.deque = collections.deque(maxlen=180 if self.riskless_bus_only else 1200)  # (t_unix, cl_proxy_px) for 60s USD TWAP
        self.chainlink_last_updated_ts: float = 0.0
        self.chainlink_stream = _get_shared_cl_stream() if _get_shared_cl_stream is not None else None
        self.fast_tick_file: Path = fast_tick_path(self.asset)
        self._last_fast_tick_write: float = 0.0
        self._fast_tick_enabled: bool = SHM_DIR.is_dir()
        if self._fast_tick_enabled:
            try:
                cleanup_stale_shm_temp_files(SHM_DIR)
            except Exception:
                pass
        self._last_exp306_eval: float = 0.0

        # v3.4 BTC -> ETH lead-state bridge
        self.lead_state_file: Path = lead_state_path("BTC")
        self._last_lead_state_write: float = 0.0
        self._last_btc_shock: Dict[str, Any] = {}
        self._last_btc_flow_z: float = 0.0

        # v3.4 Adaptive session-volume threshold: 1-second dollar-volume buckets (spot + futures)
        self._vol_buckets: collections.deque = collections.deque(maxlen=16 if self.riskless_bus_only else (ADAPTIVE_THRESH_WINDOW_SEC + 2))  # [sec, usd]
        self._vol_first_sec: Optional[int] = None
        self._adaptive_cache: Tuple[float, float] = (0.0, float(self.shock_threshold_usd))  # (computed_at, value)

    # ------------------------------------------------------------------
    # v3.3 Coinbase composite venue helpers (fail-open when disconnected/stale)
    # ------------------------------------------------------------------
    def get_coinbase_spot(self, now: Optional[float] = None) -> float:
        now = now if now is not None else time.time()
        if getattr(self, "coinbase_product", "") == "USDT-USD":
            if self.spot_price <= 0:
                return 0.0
            peg_fresh = self.coinbase_spot > 0 and (now - self.coinbase_spot_ts) <= max(float(COINBASE_STALE_SEC), 60.0)
            peg_px = self.coinbase_spot if (peg_fresh and 0.98 <= self.coinbase_spot <= 1.02) else 1.0
            return round(self.spot_price * peg_px, 4)
        if self.coinbase_spot > 0 and (now - self.coinbase_spot_ts) <= COINBASE_STALE_SEC:
            return self.coinbase_spot
        return 0.0

    def get_venue_divergence_bps(self, now: Optional[float] = None) -> float:
        """Signed (Binance spot - Coinbase spot) / Coinbase in bps. 0.0 when Coinbase unavailable (fail-open)."""
        cb = self.get_coinbase_spot(now)
        if cb <= 0 or self.spot_price <= 0:
            return 0.0
        return round((self.spot_price - cb) / cb * 10000.0, 2)

    def _get_cached_venue_div_median(self, now_ts: float) -> Optional[float]:
        """0.50s cached median of trailing 200-sample USDT/USD basis to avoid redundant O(N log N) sorts."""
        hist = getattr(self, "_venue_div_history", None)
        if not hist or len(hist) < 10:
            return None
        c_ts = float(getattr(self, "_cached_div_med_ts", 0.0) or 0.0)
        c_len = int(getattr(self, "_cached_div_med_len", 0) or 0)
        if (now_ts - c_ts) < 0.50 and c_len == len(hist) and getattr(self, "_cached_div_med_val", None) is not None:
            return float(self._cached_div_med_val)
        med = float(statistics.median(hist))
        self._cached_div_med_ts = now_ts
        self._cached_div_med_len = len(hist)
        self._cached_div_med_val = med
        return med

    def get_venue_divergence_centered_bps(self, now: Optional[float] = None) -> float:
        """Causal basis-centered venue divergence (subtracts trailing 200-sample rolling median of USDT/USD basis)."""
        now_ts = now if now is not None else time.time()
        raw_div = self.get_venue_divergence_bps(now_ts)
        cb = self.get_coinbase_spot(now_ts)
        if cb <= 0 or self.spot_price <= 0:
            return 0.0
        med = self._get_cached_venue_div_median(now_ts)
        if med is not None:
            return round(raw_div - med, 2)
        return raw_div

    def _get_live_cl_spot(self, now_ts: float) -> Optional[float]:
        cl_s = getattr(self, "chainlink_stream", None)
        if cl_s is None:
            return None
        px = cl_s.get_latest_spot(self.asset, now_ts=now_ts, max_age_sec=4.5)
        return float(px) if px is not None and px > 0.0 else None

    def is_chainlink_basis_anchored(self, now: Optional[float] = None) -> bool:
        now_ts = now if now is not None else time.time()
        if self._get_live_cl_spot(now_ts) is not None:
            return True
        a_ts = float(getattr(self, "_cl_basis_anchor_ts", 0.0) or 0.0)
        r = float(getattr(self, "_cl_to_raw_usd_ratio", 1.0) or 1.0)
        return a_ts > 0.0 and -5.0 <= (now_ts - a_ts) <= 1800.0 and 0.975 <= r <= 1.025

    def get_chainlink_proxy_spot(self, now: Optional[float] = None) -> float:
        """Authoritative 1Hz Chainlink spot (PolyBolt V2 / RTDS) with causal CEX true-USD proxy fallback."""
        now_ts = now if now is not None else time.time()
        cb = self.get_coinbase_spot(now_ts)
        med_div = self._get_cached_venue_div_median(now_ts)
        bn_spot_age = now_ts - float(getattr(self, "spot_price_ts", 0.0) or 0.0)
        bn_usd = (
            self.spot_price / (1.0 + max(-250.0, min(250.0, med_div)) / 10000.0)
            if (self.spot_price > 0 and med_div is not None and 0.0 <= bn_spot_age <= 30.0)
            else 0.0
        )
        raw_usd_px = 0.5 * (cb + bn_usd) if (cb > 0 and bn_usd > 0) else (cb if cb > 0 else bn_usd)
        raw_hist = getattr(self, "_raw_usd_history", None)
        if raw_hist is not None and raw_usd_px > 0:
            if not raw_hist or (now_ts - raw_hist[-1][0]) >= 0.20:
                raw_hist.append((now_ts, round(raw_usd_px, 4)))
            while raw_hist and (now_ts - raw_hist[0][0]) > 240.0:
                raw_hist.popleft()
        live_cl = self._get_live_cl_spot(now_ts)
        if live_cl is not None:
            if raw_usd_px > 0 and 0.975 <= (live_cl / raw_usd_px) <= 1.025:
                self._cl_to_raw_usd_ratio = live_cl / raw_usd_px
                self._cl_basis_anchor_ts = now_ts
            cl_px = round(live_cl, 4)
        else:
            if raw_usd_px <= 0:
                return 0.0
            ratio = float(getattr(self, "_cl_to_raw_usd_ratio", 1.0) or 1.0) if self.is_chainlink_basis_anchored(now_ts) else 1.0
            cl_px = round(raw_usd_px * ratio, 4)
        hist = getattr(self, "_cl_proxy_history", None)
        if hist is not None and cl_px > 0:
            if not hist or (now_ts - hist[-1][0]) >= 0.20:
                hist.append((now_ts, cl_px))
            while hist and (now_ts - hist[0][0]) > 65.0:
                hist.popleft()
        return cl_px

    def get_chainlink_twap_60s(self, now: Optional[float] = None) -> float:
        """Authoritative 60-second rolling USD TWAP (PolyBolt V2 120s snapshot + 1Hz stream, CEX fallback)."""
        now_ts = now if now is not None else time.time()
        cl_now = self.get_chainlink_proxy_spot(now_ts)
        cl_s = getattr(self, "chainlink_stream", None)
        if cl_s is not None:
            tw_live = cl_s.get_rolling_twap_60s(self.asset, now_ts=now_ts, max_age_sec=4.5)
            if tw_live is not None and tw_live > 0:
                return round(float(tw_live), 4)
        hist = getattr(self, "_cl_proxy_history", None)
        if not hist:
            return cl_now
        pts = [px for t, px in hist if (now_ts - t) <= 60.0 and px > 0]
        if len(pts) < 2:
            return cl_now
        return round(statistics.mean(pts), 4)

    def get_settlement_twap_slice(self, end_ts: float, now: Optional[float] = None) -> Tuple[float, float]:
        """Exact `[end_ts - 60, now]` banked Chainlink TWAP slice `(mean_usd, locked_weight)` for final-60s settlement."""
        now_ts = now if now is not None else time.time()
        cl_s = getattr(self, "chainlink_stream", None)
        if cl_s is not None:
            sl_live = cl_s.get_settlement_twap_slice(self.asset, end_ts, now_ts=now_ts, max_age_sec=4.5)
            if sl_live is not None:
                return sl_live
        rem = float(end_ts) - now_ts
        if not (0.0 < rem < 60.0):
            return 0.0, 0.0
        hist = getattr(self, "_cl_proxy_history", None) or ()
        w0 = float(end_ts) - 60.0
        pts = [px for t, px in hist if w0 <= t <= now_ts + 0.5 and px > 0]
        if not pts:
            return 0.0, 0.0
        return round(statistics.mean(pts), 4), round((60.0 - rem) / 60.0, 4)

    async def fetch_polygon_chainlink_spot(self) -> float:
        """
        v3.8 Blueprint 3 / v3.9 R07: Lightweight Polygon AggregatorV3 latestRoundData() poller (0xfeaf968c)
        for BTC/USD (0xc907...7F6f) and ETH/USD (0xF968...5945). Rejects rounds > 20s stale so non-TWAP
        point feeds never distort 15m boundary anchors. Strictly fail-open (1.5s timeout).
        """
        agg_map = {
            "BTC": "0xc907E116054Ad103354f2D350FD2514433D57F6f",
            "ETH": "0xF9680D99D6C9589e2a93a78A04A279e509205945",
        }
        addr = agg_map.get(self.asset.upper())
        if not addr:
            return 0.0
        rpc_url = os.environ.get("POLYGON_RPC_URL", "https://polygon-bor-rpc.publicnode.com")
        try:
            session = await self.get_session()
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "eth_call",
                "params": [{"to": addr, "data": "0xfeaf968c"}, "latest"],
            }
            async with session.post(rpc_url, json=payload, timeout=1.5) as resp:
                if resp.status == 200:
                    res = await _fast_resp_json(resp)
                    hex_str = str(res.get("result") or "")
                    if hex_str.startswith("0x") and len(hex_str) >= 2 + 64 * 4:
                        ans = int(hex_str[2 + 64 : 2 + 128], 16)
                        upd = int(hex_str[2 + 192 : 2 + 256], 16)
                        if ans > 0 and (time.time() - upd) <= 20.0:
                            self.chainlink_last_updated_ts = float(upd)
                            return round(ans / 1e8, 4)
        except Exception as e:
            logger.debug(f"Polygon Chainlink AggregatorV3 fetch skipped ({self.asset}): {e}")
        return 0.0

    def get_coinbase_move_bps(self, window_sec: float = 2.0, now: Optional[float] = None) -> float:
        """Signed Coinbase spot move over the trailing window in bps (0.0 if unavailable)."""
        now = now if now is not None else time.time()
        cb = self.get_coinbase_spot(now)
        if cb <= 0 or not self.coinbase_history:
            return 0.0
        ref = None
        for t, px in self.coinbase_history:
            if now - t <= window_sec:
                ref = px
                break
        if not ref or ref <= 0:
            return 0.0
        return round((cb - ref) / ref * 10000.0, 2)

    _SHARED_CB_USDT_STATE: Dict[str, Any] = {"owner": None, "px": 0.0, "ts": 0.0}

    async def _coinbase_stream_worker(self):
        """Coinbase spot ticker stream for BTC-USD / ETH-USD. Fail-open: entries are never blocked by its absence."""
        is_shared_usdt = self.riskless_bus_only and getattr(self, "coinbase_product", "") == "USDT-USD"
        if is_shared_usdt:
            sh_cb = self._SHARED_CB_USDT_STATE
            if sh_cb.get("owner") not in (None, self.asset):
                while self.running:
                    await asyncio.sleep(0.5)
                    px_s = float(sh_cb.get("px") or 0.0)
                    ts_s = float(sh_cb.get("ts") or 0.0)
                    now_c = time.time()
                    if px_s > 0.0 and (now_c - ts_s) <= 15.0:
                        self.coinbase_spot = px_s
                        self.coinbase_spot_ts = ts_s
                        if self.spot_price > 0.0 and 0.95 <= px_s <= 1.05:
                            self.coinbase_history.append((now_c, round(self.spot_price * px_s, 4)))
                            while self.coinbase_history and now_c - self.coinbase_history[0][0] > 30.0:
                                self.coinbase_history.popleft()
                    elif sh_cb.get("owner") is None:
                        sh_cb["owner"] = self.asset
                        break
                if not self.running:
                    return
            else:
                sh_cb["owner"] = self.asset
        backoff = 2.0
        try:
            while self.running:
                try:
                    async with websockets.connect(COINBASE_WS_URL, ping_interval=20, ping_timeout=10, max_queue=512, compression=None) as ws:
                        _enable_ws_nodelay(ws)
                        await ws.send(json.dumps({
                            "type": "subscribe",
                            "product_ids": [self.coinbase_product],
                            "channels": ["ticker"],
                        }))
                        logger.info(f"[+] Subscribed to Coinbase ticker ({self.coinbase_product}) for composite venue filter.")
                        backoff = 2.0
                        async for msg_str in ws:
                            if not self.running:
                                break
                            data = _orjson.loads(msg_str) if _orjson else json.loads(msg_str)
                            if data.get("type") != "ticker" or data.get("product_id") != self.coinbase_product:
                                continue
                            px = float(data.get("price") or 0.0)
                            if px > 0:
                                now = time.time()
                                self.coinbase_spot = px
                                self.coinbase_spot_ts = now
                                if is_shared_usdt:
                                    self._SHARED_CB_USDT_STATE["px"] = px
                                    self._SHARED_CB_USDT_STATE["ts"] = now
                                eff_cb = (
                                    round(self.spot_price * px, 4)
                                    if (self.coinbase_product == "USDT-USD" and self.spot_price > 0 and 0.95 <= px <= 1.05)
                                    else (0.0 if self.coinbase_product == "USDT-USD" else px)
                                )
                                if eff_cb > 0:
                                    self.coinbase_history.append((now, eff_cb))
                                    if self.spot_price > 0:
                                        self._venue_div_history.append(round((self.spot_price - eff_cb) / eff_cb * 10000.0, 2))
                                while self.coinbase_history and now - self.coinbase_history[0][0] > 30.0:
                                    self.coinbase_history.popleft()
                except Exception as e:
                    logger.warning(f"Coinbase feed disconnected ({e}); fail-open, retrying in {backoff:.0f}s...")
                    await asyncio.sleep(backoff)
                    backoff = min(30.0, backoff * 2.0)
        finally:
            if is_shared_usdt and self._SHARED_CB_USDT_STATE.get("owner") == self.asset:
                self._SHARED_CB_USDT_STATE["owner"] = None

    # ------------------------------------------------------------------
    # v3.3 /dev/shm 25ms fast tick bus
    # ------------------------------------------------------------------
    def build_fast_tick_snapshot(self, now: Optional[float] = None) -> Dict[str, Any]:
        now = now if now is not None else time.time()
        cl_spot_val = self.get_chainlink_proxy_spot(now)
        cl_live_ok = self._get_live_cl_spot(now) is not None
        cl_src = getattr(getattr(self, "chainlink_stream", None), "active_source", "none") if cl_live_ok else "cex_proxy"
        snap: Dict[str, Any] = {
            "ts": now,
            "timestamp_unix": now,
            "asset": self.asset,
            "market_id": str(self.current_market["market_id"]) if self.current_market else None,
            "clob_ws_connected": bool(getattr(self, "clob_ws_connected", False)),
            "clob_ws_rx_age_ms": round(max(0.0, (now - float(self.last_clob_ws_msg_ts)) * 1000.0), 1) if getattr(self, "last_clob_ws_msg_ts", 0.0) > 0.0 else None,
            "spot": self.spot_price,
            "futures": self.futures_price,
            "spot_price": self.spot_price,
            "futures_price": self.futures_price,
            "spot_ts": round(self.spot_price_ts, 3) if getattr(self, "spot_price_ts", 0.0) > 0.0 else None,
            "futures_ts": round(self.futures_price_ts, 3) if getattr(self, "futures_price_ts", 0.0) > 0.0 else None,
            "coinbase_spot": self.get_coinbase_spot(now),
            "chainlink_spot": cl_spot_val,
            "chainlink_proxy_spot": cl_spot_val,
            "chainlink_twap_60s": self.get_chainlink_twap_60s(now),
            "chainlink_source": cl_src,
            "chainlink_basis_anchored": self.is_chainlink_basis_anchored(now),
            "venue_divergence_bps": self.get_venue_divergence_bps(now),
            "venue_divergence_centered_bps": self.get_venue_divergence_centered_bps(now),
            "coinbase_move_bps_2s": self.get_coinbase_move_bps(2.0, now),
            "basis_bps": round(self.basis_bps, 2),
            "finalized_1h_open": self.finalized_1h_open,
        }
        markets_map: Dict[str, Any] = {}
        if "UP" in self.books and "DOWN" in self.books:
            snap["UP"] = self.books["UP"].top_of_book(now)
            snap["DOWN"] = self.books["DOWN"].top_of_book(now)
            if self.current_market and "tokens" in self.current_market:
                snap["UP"]["token_id"] = self.current_market["tokens"].get("UP")
                snap["DOWN"]["token_id"] = self.current_market["tokens"].get("DOWN")
                if "end_dt" in self.current_market:
                    snap["expiry_ts_1h"] = self.current_market["end_dt"].timestamp()
                mid = str(self.current_market.get("market_id"))
                markets_map[mid] = {
                    "market_id": mid,
                    "condition_id": self.current_market.get("condition_id"),
                    "asset": self.asset,
                    "horizon": "1h",
                    "expiry_ts": snap.get("expiry_ts_1h"),
                    "neg_risk": bool(self.current_market.get("neg_risk", False)),
                    "fee_rate_market": 0.0 if (not getattr(self, "fee_enabled", True)) else self.fee_rate_market,
                    "timestamp_unix": now,
                    "spot_price": self.spot_price,
                    "futures_price": self.futures_price,
                    "authoritative_chainlink_open": self.current_market.get("authoritative_chainlink_open"),
                    "UP": snap["UP"],
                    "DOWN": snap["DOWN"],
                }
        for hz, attr_n, up_k, dn_k, snap_k in (
            ("5m", "market_5m", "UP_5M", "DOWN_5M", "m5"),
            ("15m", "market_15m", "UP_15M", "DOWN_15M", "m15"),
            ("4h", "market_4h", "UP_4H", "DOWN_4H", "h4"),
        ):
            mh = getattr(self, attr_n, None)
            if mh and up_k in self.books and dn_k in self.books:
                exp_h = mh["end_dt"].timestamp() if "end_dt" in mh else float(mh.get("expiry_ts") or 0.0)
                tw_m, tw_w = self.get_settlement_twap_slice(exp_h, now) if exp_h > 0 else (0.0, 0.0)
                fee_mh = mh.get("fee_metadata", {}).get("fee_rate_market")
                up_tob_h = self.books[up_k].top_of_book(now)
                up_tob_h["token_id"] = mh["tokens"].get("UP")
                dn_tob_h = self.books[dn_k].top_of_book(now)
                dn_tob_h["token_id"] = mh["tokens"].get("DOWN")
                snap[snap_k] = {
                    "market_id": mh.get("market_id"),
                    "condition_id": mh.get("condition_id"),
                    "horizon": hz,
                    "expiry_ts": exp_h,
                    "neg_risk": bool(mh.get("neg_risk", False)),
                    "fee_rate_market": fee_mh,
                    "finalized_open": mh.get("finalized_open", mh.get("finalized_15m_open")),
                    "finalized_15m_open": mh.get("finalized_15m_open"),
                    "authoritative_chainlink_open": mh.get("authoritative_chainlink_open"),
                    "twap_locked_mean": tw_m,
                    "twap_locked_weight": tw_w,
                    "UP": up_tob_h,
                    "DOWN": dn_tob_h,
                }
                mid_h = str(mh.get("market_id"))
                markets_map[mid_h] = {
                    "market_id": mid_h,
                    "condition_id": mh.get("condition_id"),
                    "asset": self.asset,
                    "horizon": hz,
                    "expiry_ts": exp_h,
                    "neg_risk": bool(mh.get("neg_risk", False)),
                    "fee_rate_market": fee_mh,
                    "finalized_open": mh.get("finalized_open", mh.get("finalized_15m_open")),
                    "authoritative_chainlink_open": mh.get("authoritative_chainlink_open"),
                    "timestamp_unix": now,
                    "spot_price": self.spot_price,
                    "futures_price": self.futures_price,
                    "twap_locked_mean": tw_m,
                    "twap_locked_weight": tw_w,
                    "UP": snap[snap_k]["UP"],
                    "DOWN": snap[snap_k]["DOWN"],
                }
        snap["markets"] = markets_map
        return snap

    def _has_urgent_c1_arb_raw(self) -> bool:
        def _bk_pair(mh: Any, up_role: str, dn_role: str) -> Tuple[Any, Any]:
            if not isinstance(mh, dict):
                return None, None
            bu = self.books.get(up_role) or (self.books.get(mh.get("up_id")) if mh.get("up_id") else None)
            bd = self.books.get(dn_role) or (self.books.get(mh.get("down_id")) if mh.get("down_id") else None)
            return bu, bd

        def _mh_exp(mh: Any) -> float:
            if not isinstance(mh, dict):
                return 0.0
            if "end_dt" in mh and hasattr(mh["end_dt"], "timestamp"):
                return float(mh["end_dt"].timestamp())
            return float(mh.get("expiry_ts") or mh.get("candle_close_ts") or 0.0)

        def _mh_strike(mh: Any) -> float:
            if not isinstance(mh, dict):
                return 0.0
            for k_s in ("authoritative_chainlink_open", "finalized_open", "finalized_15m_open"):
                v_s = mh.get(k_s)
                if v_s is not None:
                    try:
                        fv = float(v_s)
                        if fv > 0.0:
                            return fv
                    except (TypeError, ValueError):
                        pass
            return 0.0

        m5 = getattr(self, "market_5m", None)
        m15 = getattr(self, "market_15m", None)
        m1h = getattr(self, "current_market", None)
        for mh, ur, dr in ((m5, "UP_5M", "DOWN_5M"), (m15, "UP_15M", "DOWN_15M"), (m1h, "UP", "DOWN")):
            b_u, b_d = _bk_pair(mh, ur, dr)
            if b_u is None or b_d is None:
                continue
            ua = float(b_u.prev_best_ask[0])
            da = float(b_d.prev_best_ask[0])
            if 0.01 <= ua < 1.0 and 0.01 <= da < 1.0 and (ua + da) <= 0.992:
                return True
        for ml, url, drl, ms, urs, drs in (
            (m15, "UP_15M", "DOWN_15M", m5, "UP_5M", "DOWN_5M"),
            (m1h, "UP", "DOWN", m15, "UP_15M", "DOWN_15M"),
        ):
            exp_l, exp_s = _mh_exp(ml), _mh_exp(ms)
            if exp_l > 0.0 and exp_s > 0.0 and abs(exp_l - exp_s) <= 2.0:
                ul, dl = _bk_pair(ml, url, drl)
                us, ds = _bk_pair(ms, urs, drs)
                k_l, k_s = _mh_strike(ml), _mh_strike(ms)
                have_strikes = k_l > 0.0 and k_s > 0.0
                # True dominance box requires K_long <= K_short for UP_long+DOWN_short and K_short <= K_long
                # for UP_short+DOWN_long; checking the opposite direction triggers on anti-boxes (<$1.00)!
                if ul is not None and ds is not None and (not have_strikes or k_l <= k_s):
                    a1, a2 = float(ul.prev_best_ask[0]), float(ds.prev_best_ask[0])
                    if 0.01 <= a1 < 1.0 and 0.01 <= a2 < 1.0 and (a1 + a2) <= 0.9925:
                        return True
                if us is not None and dl is not None and (not have_strikes or k_s <= k_l):
                    a1, a2 = float(us.prev_best_ask[0]), float(dl.prev_best_ask[0])
                    if 0.01 <= a1 < 1.0 and 0.01 <= a2 < 1.0 and (a1 + a2) <= 0.9925:
                        return True
        return False

    def _fast_tick_throttle_sec(self, now: float) -> float:
        if not self.riskless_bus_only:
            return FAST_TICK_THROTTLE_SEC
        if self._has_urgent_c1_arb_raw():
            return FAST_TICK_THROTTLE_SEC
        if os.getenv("PM_RECORDER_DISABLE_S2_5M_WINDOW", "0") == "1":
            return 0.15
        rem_5m = 300.0 - (now % 300.0)
        return 0.05 if (0.0 < rem_5m <= 45.0) else 0.15

    def _maybe_write_fast_tick(self, force: bool = False) -> bool:
        """Atomic (tmp + os.replace) RAM snapshot, throttled to 25ms (or 50ms/150ms in riskless_bus_only). Never raises."""
        if not self._fast_tick_enabled:
            return False
        now = time.time()
        elapsed = now - self._last_fast_tick_write
        urgent_arb = False
        _s2_5m_on = os.getenv("PM_RECORDER_DISABLE_S2_5M_WINDOW", "0") != "1"
        if not force:
            if not self.riskless_bus_only:
                min_th = FAST_TICK_THROTTLE_SEC
            else:
                urgent_arb = self._has_urgent_c1_arb_raw()
                if urgent_arb:
                    min_th = FAST_TICK_THROTTLE_SEC
                else:
                    rem_5m_t = 300.0 - (now % 300.0)
                    min_th = 0.05 if (_s2_5m_on and 0.0 < rem_5m_t <= 45.0) else 0.15
            if elapsed < min_th:
                return False
        if self.riskless_bus_only:
            tob_sig = (
                tuple((k, b.tob_version) for k, b in self.books.items()),
                bool(self.clob_ws_connected),
            )
            px_sig = (
                tuple((k, getattr(b, "tob_price_version", b.tob_version)) for k, b in self.books.items()),
                bool(self.clob_ws_connected),
            )
            prev_sp = float(getattr(self, "_last_shm_spot_px", 0.0) or 0.0)
            spot_moved_bps = (
                (abs(self.spot_price - prev_sp) / prev_sp * 10000.0)
                if (prev_sp > 0.0 and self.spot_price > 0.0)
                else 999.0
            )
            rem_5m = 300.0 - (now % 300.0)
            in_final_twap = bool(_s2_5m_on and 0.0 < rem_5m <= 45.0)
            if not force and tob_sig == getattr(self, "_last_shm_tob_sig", None) and elapsed < 0.85:
                if spot_moved_bps < (1.5 if in_final_twap else 5.0):
                    return False
                if elapsed < (0.12 if in_final_twap else 0.35):
                    return False
            elif (
                not force
                and px_sig == getattr(self, "_last_shm_px_sig", None)
                and spot_moved_bps < (1.5 if in_final_twap else 5.0)
                and elapsed < (0.15 if in_final_twap else 0.40)
                and not urgent_arb
            ):
                return False
            self._last_shm_tob_sig = tob_sig
            self._last_shm_px_sig = px_sig
            self._last_shm_spot_px = self.spot_price
        sig = (
            self.spot_price,
            self.futures_price,
            self.coinbase_spot,
            tuple((k, b.book_sequence_id) for k, b in self.books.items()),
            bool(self.clob_ws_connected),
        )
        if not force and self.riskless_bus_only and sig == getattr(self, "_last_shm_write_sig", None) and elapsed < 0.85:
            return False
        self._last_shm_write_sig = sig
        self._last_fast_tick_write = now
        try:
            snap = self.build_fast_tick_snapshot(now)
            payload = _orjson.dumps(snap) if _orjson else json.dumps(snap).encode("utf-8")
            tmp = self.fast_tick_file.with_suffix(f".tmp.{os.getpid()}")
            with open(tmp, "wb") as f:
                f.write(payload)
            os.replace(tmp, self.fast_tick_file)
        except Exception as e:
            logger.debug(f"[FAST TICK] shm write notice: {e}")
            return False
        try:
            from src.polymarket_research.riskless_protocol_v2_expansion import maybe_emit_recorder_fast_riskless_ipc

            maybe_emit_recorder_fast_riskless_ipc(self, snap, now)
        except Exception:
            pass
        # Low-frequency (1s) read-only EXP-306 boundary/merge evaluation piggybacks on the tick bus
        if not self.riskless_bus_only and now - self._last_exp306_eval >= 1.0:
            self._last_exp306_eval = now
            self._run_exp306_realtime_eval(snap)
        return True

    def _run_exp306_realtime_eval(self, snap: Dict[str, Any]) -> None:
        try:
            recs = []
            if self.current_market and "UP" in snap and "DOWN" in snap:
                secs_left = (self.current_market["end_dt"] - datetime.now(timezone.utc)).total_seconds()
                recs.append(evaluate_realtime_exp306_boundary_and_merge(
                    self.asset, "1h", str(self.current_market["market_id"]), snap["UP"], snap["DOWN"],
                    self.spot_price, self.finalized_1h_open, secs_left, fee_rate=self.fee_rate_market,
                ))
            m15 = getattr(self, "market_15m", None)
            if m15 and "m15" in snap:
                secs_left_15 = (m15["end_dt"] - datetime.now(timezone.utc)).total_seconds()
                recs.append(evaluate_realtime_exp306_boundary_and_merge(
                    self.asset, "15m", str(m15.get("market_id")), snap["m15"]["UP"], snap["m15"]["DOWN"],
                    self.spot_price, float(m15.get("finalized_15m_open") or 0.0), secs_left_15,
                    fee_rate=float(m15.get("fee_metadata", {}).get("fee_rate_market", 0.07) or 0.07),
                    sigma_1h=self.get_rolling_sigma("1h"),
                ))
            hits = [r for r in recs if r.get("merge_opportunity") or r.get("boundary_opportunity")]
            if hits:
                for r in hits:
                    _persist_trigger_nonblocking(EXP306_REALTIME_LEDGER, _dumps_compact(r) + "\n")
        except Exception as e:
            logger.debug(f"[EXP306 REALTIME] evaluation notice: {e}")

    def _update_rolling_sigma(self, px: float, now_sec: Optional[float] = None) -> None:
        if px <= 0:
            return
        now_sec = now_sec if now_sec is not None else time.time()
        b1m = int(now_sec // 60)
        if b1m > self._spot_1m_bucket:
            if self._last_1m_spot > 0:
                ret_1m = math.log(px / self._last_1m_spot)
                var_1h_obs = 60.0 * (ret_1m ** 2)
                new_var = 0.95 * (self._rolling_sigma_1h ** 2) + 0.05 * var_1h_obs
                self._rolling_sigma_1h = max(0.0020, min(0.0300, math.sqrt(new_var)))
            self._last_1m_spot = px
            self._spot_1m_bucket = b1m

    def get_rolling_sigma(self, horizon: str = "1h") -> float:
        s1h = getattr(self, "_rolling_sigma_1h", 0.0050 if self.asset == "BTC" else 0.0068)
        if str(horizon).lower() == "15m":
            return round(s1h * 0.5, 5)
        return round(s1h, 5)

    async def get_session(self) -> aiohttp.ClientSession:
        if self.riskless_bus_only and aiohttp is not None:
            loop_key = id(asyncio.get_running_loop())
            shared = _SHARED_RECORDER_HTTP_SESSIONS.get(loop_key)
            if shared is not None and not getattr(shared, "closed", True):
                self.session = shared
                return shared
        if self.session is None or self.session.closed:
            conn_lim = 12 if self.riskless_bus_only else 20
            self.session = aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(limit=conn_lim, enable_cleanup_closed=True),
                timeout=aiohttp.ClientTimeout(total=10),
                headers={"User-Agent": "PolymarketDualFeedRecorder/2.7"},
                max_line_size=65536,
                max_field_size=65536,
            )
            if self.riskless_bus_only:
                _SHARED_RECORDER_HTTP_SESSIONS[id(asyncio.get_running_loop())] = self.session
        return self.session

    def _evict_recorder_memory(self, now_ts: Optional[float] = None, trim_heap: bool = False) -> Dict[str, int]:
        """Bounds per-asset recorder sets/cooldowns/books and optionally trims glibc arenas (`F-01`)."""
        now = float(now_ts if now_ts is not None else time.time())
        evicted = 0
        logged_ids = getattr(self, "_logged_resolution_market_ids", None)
        if isinstance(logged_ids, set) and len(logged_ids) > 512:
            keep_recent = sorted(logged_ids)[-256:]
            evicted += len(logged_ids) - len(keep_recent)
            logged_ids.clear()
            logged_ids.update(keep_recent)
        cooldowns = getattr(self, "_boundary_lock_cooldowns", None)
        if isinstance(cooldowns, dict):
            for k_cd, ts_cd in list(cooldowns.items()):
                if (now - float(ts_cd or 0.0)) > 3600.0:
                    cooldowns.pop(k_cd, None)
                    evicted += 1
        burst_tasks = getattr(self, "active_burst_tasks", None)
        if isinstance(burst_tasks, set) and burst_tasks:
            for t_b in [t for t in list(burst_tasks) if getattr(t, "done", lambda: False)()]:
                burst_tasks.discard(t_b)
                evicted += 1
        pruned_levels = 0
        _keep_lv = 20 if self.riskless_bus_only else 40
        _trig_lv = 40 if self.riskless_bus_only else 80
        for bk_obj in list((getattr(self, "books", None) or {}).values()):
            if isinstance(bk_obj, L2OrderBook):
                pruned_levels += bk_obj._prune_deep_levels(max_keep=_keep_lv, trigger_len=_trig_lv)
        if trim_heap:
            _release_unused_heap_memory()
        return {"evicted_entries": evicted, "pruned_book_levels": pruned_levels}

    async def calibrate_binance_clock_offset(self):
        """
        Calibrates local Tokyo clock offset against Binance server time using Cristian's algorithm.
        Offset = (t_req + t_resp)/2 - t_server
        Uncertainty = RTT / 2
        """
        session = await self.get_session()
        try:
            t0 = time.time() * 1000.0
            async with session.get(f"{BINANCE_REST_URL}/api/v3/time") as resp:
                if resp.status == 200:
                    data = await _fast_resp_json(resp)
                    server_time_ms = float(data["serverTime"])
                    t1 = time.time() * 1000.0
                    rtt = t1 - t0
                    t_mid = (t0 + t1) / 2.0
                    self.clock_offset_ms = round(t_mid - server_time_ms, 2)
                    self.clock_uncertainty_ms = round(rtt / 2.0, 2)
                    self.last_clock_sync_ts = time.time()
                    logger.info(f"[CLOCK CALIBRATION] Tokyo <-> Binance Offset: {self.clock_offset_ms:+.2f}ms "
                                f"(Uncertainty: +/-{self.clock_uncertainty_ms:.2f}ms, RTT: {rtt:.2f}ms)")
        except Exception as e:
            logger.warning(f"Clock calibration failed: {e}")

    @staticmethod
    def _extract_event_price_to_beat(event: Any) -> float:
        if not isinstance(event, dict):
            return 0.0
        meta = event.get("eventMetadata")
        if isinstance(meta, str):
            try:
                meta = _orjson.loads(meta) if _orjson is not None else json.loads(meta)
            except Exception:
                meta = None
        if isinstance(meta, dict):
            for k in ("priceToBeat", "openPrice"):
                v = meta.get(k)
                if v is not None:
                    try:
                        f = float(v)
                        if math.isfinite(f) and f > 0.0:
                            return f
                    except (TypeError, ValueError):
                        pass
        return 0.0

    async def discover_nearest_1h_market(self) -> Optional[Dict[str, Any]]:
        """Enforces: series_slug == self.series_slug and market_duration == 3600s."""
        session = await self.get_session()
        try:
            now = datetime.now(timezone.utc)
            now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
            url = (
                f"{GAMMA_API_URL}/events?series_slug={self.series_slug}"
                f"&limit=20&closed=false&end_date_min={now_iso}&order=endDate&ascending=true"
            )
            async with session.get(url) as resp:
                if resp.status == 200:
                    events = await _fast_resp_json(resp)
                    now = datetime.now(timezone.utc)
                    candidates = []
                    for event in events:
                        markets = event.get("markets", [])
                        if not markets:
                            continue
                        m = markets[0]
                        m_end_str = m.get("endDate") or event.get("endDate")
                        if not m_end_str:
                            continue
                        end_dt = datetime.fromisoformat(m_end_str.replace("Z", "+00:00"))
                        secs_left = (end_dt - now).total_seconds()
                        if 0 < secs_left <= 7200:  # within next 2 hours
                            candidates.append((secs_left, event, m, end_dt, m_end_str))

                    if not candidates:
                        return None

                    candidates.sort(key=lambda x: x[0])
                    secs_left, event, m, end_dt, m_end_str = candidates[0]

                    m_id = str(m.get("id"))
                    condition_id = str(m.get("conditionId") or "")
                    tokens_raw = m.get("clobTokenIds")
                    tokens = json.loads(tokens_raw) if isinstance(tokens_raw, str) else tokens_raw
                    outcomes_raw = m.get("outcomes", '["Up", "Down"]')
                    outcomes = json.loads(outcomes_raw) if isinstance(outcomes_raw, str) else outcomes_raw

                    candle_open_ts = int(end_dt.timestamp() - 3600)
                    candle_close_ts = int(end_dt.timestamp())

                    # Check dynamic fee parameters from market metadata
                    fee_schedule = m.get("feeSchedule", {})
                    self.fee_enabled = bool(m.get("feesEnabled", True))
                    if not self.fee_enabled:
                        self.fee_rate_market = 0.0
                        self.fee_exponent = 1.0
                        self.fee_source = "gamma_feesEnabled_false"
                    elif isinstance(fee_schedule, dict) and "rate" in fee_schedule:
                        self.fee_rate_market = float(fee_schedule["rate"])
                        self.fee_exponent = float(fee_schedule.get("exponent", 1.0))
                        self.fee_source = f"gamma_feeSchedule_{m.get('feeType', 'crypto_fees_v2')}"
                    elif m.get("takerBaseFee") is not None:
                        raw_taker = float(m.get("takerBaseFee"))
                        self.fee_rate_market = raw_taker / 10000.0 if raw_taker > 1.0 else raw_taker
                        self.fee_exponent = 1.0
                        self.fee_source = "gamma_takerBaseFee"
                    else:
                        self.fee_rate_market = DEFAULT_FEE_RATE
                        self.fee_exponent = 1.0
                        self.fee_source = "polymarket_crypto_schedule_v1"

                    self.fee_formula_version = str(m.get("feeType", "crypto_fees_v2"))

                    # Pre-populate spot and futures price via REST
                    url_spot = f"{BINANCE_REST_URL}/api/v3/ticker/price?symbol={self.binance_symbol}"
                    url_fut = f"{BINANCE_FUTURES_REST_URL}/fapi/v1/ticker/price?symbol={self.binance_symbol}"
                    try:
                        if not self.futures_only_ref:
                            async with session.get(url_spot) as resp_spot:
                                if resp_spot.status == 200:
                                    data_spot = await _fast_resp_json(resp_spot)
                                    self.spot_price = float(data_spot["price"])
                                    if self.spot_price > 0:
                                        self.spot_price_ts = time.time()
                        async with session.get(url_fut) as resp_fut:
                            if resp_fut.status == 200:
                                data_fut = await _fast_resp_json(resp_fut)
                                self.futures_price = float(data_fut["price"])
                                if self.futures_only_ref and self.futures_price > 0:
                                    self.spot_price = self.futures_price
                                    self.spot_price_ts = time.time()
                                self.update_basis()
                    except Exception:
                        pass

                    return {
                        "market_id": m_id,
                        "condition_id": condition_id,
                        "neg_risk": bool(m.get("negRisk", False)),
                        "title": event.get("title"),
                        "question": m.get("question"),
                        "slug": event.get("slug"),
                        "resolution_source": str(m.get("resolutionSource") or event.get("resolutionSource") or ""),
                        "end_date_iso": m_end_str,
                        "end_dt": end_dt,
                        "candle_open_ts": candle_open_ts,
                        "candle_close_ts": candle_close_ts,
                        "authoritative_chainlink_open": self._extract_event_price_to_beat(event) or None,
                        "tokens": {
                            "UP": tokens[0],
                            "DOWN": tokens[1]
                        },
                        "outcomes": outcomes,
                        "fee_metadata": {
                            "fee_rate_market": self.fee_rate_market,
                            "fee_exponent": self.fee_exponent,
                            "fee_source": self.fee_source,
                            "fee_enabled": self.fee_enabled,
                            "fee_formula_version": self.fee_formula_version,
                            "condition_id": condition_id,
                            "timestamp_utc": time.time(),
                        }
                    }
        except Exception as e:
            logger.error(f"Error discovering 1H market: {e}")
        return None

    async def discover_nearest_twap_market(self, horizon: str = "15m") -> Optional[Dict[str, Any]]:
        """
        Discovers active 5m, 15m, or 4h Chainlink-TWAP candle market from Gamma API.
        Fetches finalized Binance candle open + 60s TWAP + authoritative 15-digit Chainlink openPrice.
        """
        hz = str(horizon).lower()
        dur_sec = {"5m": 300, "15m": 900, "4h": 14400}.get(hz, 900)
        max_secs = {"5m": 600, "15m": 1800, "4h": 28800}.get(hz, 1800)
        session = await self.get_session()
        asset_lower = self.asset.lower()
        _alias_map = {"xau": "gold", "xag": "silver", "sol": "solana", "btc": "bitcoin", "eth": "ethereum"}
        _alias = _alias_map.get(asset_lower)
        slug_candidates = [
            f"{asset_lower}-up-or-down-{hz}",
            f"{asset_lower}-{hz}",
        ]
        if _alias:
            slug_candidates = [f"{_alias}-up-or-down-{hz}", f"{_alias}-{hz}"] + slug_candidates
        now = datetime.now(timezone.utc)
        now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        for s_slug in slug_candidates:
            try:
                url = (
                    f"{GAMMA_API_URL}/events?series_slug={s_slug}"
                    f"&limit=10&closed=false&end_date_min={now_iso}&order=endDate&ascending=true"
                )
                async with session.get(url) as resp:
                    if resp.status != 200:
                        continue
                    events = await _fast_resp_json(resp)
                    candidates = []
                    for event in events:
                        markets = event.get("markets", [])
                        if not markets:
                            continue
                        m = markets[0]
                        m_end_str = m.get("endDate") or event.get("endDate")
                        if not m_end_str:
                            continue
                        end_dt = datetime.fromisoformat(m_end_str.replace("Z", "+00:00"))
                        secs_left = (end_dt - now).total_seconds()
                        if 0 < secs_left <= max_secs:
                            candidates.append((secs_left, event, m, end_dt, m_end_str))
                    if not candidates:
                        continue
                    candidates.sort(key=lambda x: x[0])
                    secs_left, event, m, end_dt, m_end_str = candidates[0]
                    m_id = str(m.get("id"))
                    condition_id = str(m.get("conditionId") or "")
                    tokens_raw = m.get("clobTokenIds")
                    tokens = json.loads(tokens_raw) if isinstance(tokens_raw, str) else tokens_raw
                    outcomes_raw = m.get("outcomes", '["Up", "Down"]')
                    outcomes = json.loads(outcomes_raw) if isinstance(outcomes_raw, str) else outcomes_raw

                    candle_open_ts = int(end_dt.timestamp() - dur_sec)
                    candle_close_ts = int(end_dt.timestamp())

                    fee_schedule = m.get("feeSchedule", {})
                    fee_rate = DEFAULT_FEE_RATE
                    fee_exp = 1.0
                    if m.get("feesEnabled") is False:
                        fee_rate = 0.0
                    elif isinstance(fee_schedule, dict) and "rate" in fee_schedule:
                        fee_rate = float(fee_schedule["rate"])
                        fee_exp = float(fee_schedule.get("exponent", 1.0))
                    elif m.get("takerBaseFee") is not None:
                        raw_taker = float(m.get("takerBaseFee"))
                        fee_rate = raw_taker / 10000.0 if raw_taker > 1.0 else raw_taker

                    open_px, _ = await self.fetch_finalized_binance_candle(candle_open_ts, interval=hz)
                    twap_60s_px = await self.fetch_binance_60s_twap_open(candle_open_ts)
                    auth_cl_open = self._extract_event_price_to_beat(event)
                    if auth_cl_open <= 0.0:
                        auth_cl_open = await self.fetch_authoritative_chainlink_open(candle_open_ts, candle_close_ts, horizon=hz)
                    cl_open = auth_cl_open if auth_cl_open > 0.0 else 0.0
                    if cl_open <= 0.0 and abs(time.time() - candle_open_ts) <= 35.0:
                        cl_open = await self.fetch_polygon_chainlink_spot()

                    return {
                        "market_id": m_id,
                        "condition_id": condition_id,
                        "neg_risk": bool(m.get("negRisk", False)),
                        "horizon": hz,
                        "title": event.get("title"),
                        "question": m.get("question"),
                        "slug": event.get("slug"),
                        "series_slug": s_slug,
                        "resolution_source": str(m.get("resolutionSource") or event.get("resolutionSource") or ""),
                        "end_date_iso": m_end_str,
                        "end_dt": end_dt,
                        "candle_open_ts": candle_open_ts,
                        "candle_close_ts": candle_close_ts,
                        "tokens": {
                            "UP": tokens[0],
                            "DOWN": tokens[1]
                        },
                        "outcomes": outcomes,
                        "finalized_open": open_px,
                        "finalized_15m_open": open_px,
                        "twap_60s_open": twap_60s_px,
                        "authoritative_chainlink_open": auth_cl_open or None,
                        "chainlink_open_spot": cl_open or None,
                        "fee_metadata": {
                            "fee_rate_market": fee_rate,
                            "fee_exponent": fee_exp,
                            "fee_source": f"gamma_{hz}_crypto_fees",
                            "fee_enabled": True,
                            "fee_formula_version": "crypto_fees_v2",
                            "condition_id": condition_id,
                            "timestamp_utc": time.time(),
                        }
                    }
            except Exception as e:
                logger.debug(f"{hz} discovery notice for {s_slug}: {e}")
        return None

    async def discover_nearest_15m_market(self) -> Optional[Dict[str, Any]]:
        return await self.discover_nearest_twap_market("15m")

    async def discover_nearest_5m_market(self) -> Optional[Dict[str, Any]]:
        return await self.discover_nearest_twap_market("5m")

    async def discover_nearest_4h_market(self) -> Optional[Dict[str, Any]]:
        return await self.discover_nearest_twap_market("4h")

    async def _calibrate_chainlink_basis_anchor(self, candle_open_ts: int, auth_open_px: float) -> None:
        if not math.isfinite(auth_open_px) or auth_open_px <= 0.0:
            return
        now_t, open_i = time.time(), int(candle_open_ts)
        if open_i <= int(getattr(self, "_cl_basis_anchor_ts", 0.0) or 0.0) or abs(now_t - open_i) > 960.0:
            return
        raw_twap = 0.0
        raw_hist = getattr(self, "_raw_usd_history", None)
        if raw_hist:
            pts = [(t, p) for t, p in raw_hist if (open_i - 60.0) <= t <= (open_i + 0.5) and p > 0]
            if len(pts) >= 10 and (pts[-1][0] - pts[0][0]) >= 40.0:
                raw_twap = statistics.mean(p for _, p in pts)
        if raw_twap <= 0.0:
            try:
                session = await self.get_session()
                t0_c = open_i - 60
                if getattr(self, "coinbase_product", "") == "USDT-USD":
                    base_rest = BINANCE_FUTURES_REST_URL if self.futures_only_ref else BINANCE_REST_URL
                    ep_path = "/fapi/v1/klines" if self.futures_only_ref else "/api/v3/klines"
                    kl_url = f"{base_rest}{ep_path}?symbol={self.binance_symbol}&interval=1m&startTime={t0_c * 1000}&limit=1"
                    async with session.get(kl_url, timeout=aiohttp.ClientTimeout(total=2.5)) as resp:
                        if resp.status == 200:
                            rows = await _fast_resp_json(resp) or ()
                            if isinstance(rows, list) and rows and isinstance(rows[0], list) and len(rows[0]) >= 5:
                                peg_px = self.coinbase_spot if (0.98 <= self.coinbase_spot <= 1.02) else 1.0
                                raw_twap = 0.25 * (
                                    float(rows[0][1]) + float(rows[0][2]) + float(rows[0][3]) + float(rows[0][4])
                                ) * peg_px
                else:
                    fmt = lambda u: datetime.fromtimestamp(u, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    cb_url = f"https://api.exchange.coinbase.com/products/{self.coinbase_product}/candles?granularity=60&start={fmt(t0_c)}&end={fmt(open_i)}"
                    async with session.get(cb_url, timeout=aiohttp.ClientTimeout(total=2.5)) as resp:
                        if resp.status == 200:
                            for row in (await _fast_resp_json(resp) or ()):
                                if isinstance(row, list) and len(row) >= 5 and int(row[0]) == t0_c:
                                    raw_twap = 0.25 * (float(row[1]) + float(row[2]) + float(row[3]) + float(row[4]))
                                    break
            except Exception:
                pass
        if raw_twap > 0.0 and math.isfinite(raw_twap) and 0.975 <= (auth_open_px / raw_twap) <= 1.025:
            new_r = auth_open_px / raw_twap
            old_r = float(getattr(self, "_cl_to_raw_usd_ratio", 1.0) or 1.0) if self.is_chainlink_basis_anchored(now_t) else 1.0
            cl_hist = getattr(self, "_cl_proxy_history", None)
            if cl_hist and abs(new_r / old_r - 1.0) > 1e-9:
                scaled = [(t, round(p * (new_r / old_r), 4)) for t, p in cl_hist]
                cl_hist.clear()
                cl_hist.extend(scaled)
            self._cl_to_raw_usd_ratio, self._cl_basis_anchor_ts = new_r, float(open_i)
            logger.info(f"[{self.asset} CHAINLINK BASIS ANCHORED] open_ts={open_i} cl=${auth_open_px:,.4f} raw=${raw_twap:,.4f} ({(new_r - 1.0) * 10000.0:+.2f}bps)")

    async def fetch_authoritative_chainlink_open(
        self, candle_open_ts: int, candle_close_ts: int, horizon: str = "15m"
    ) -> float:
        """
        Queries Polymarket's exact 60s-TWAP endpoint (`twapEnabled=true&twapLookbackSeconds=60`)
        for `5m` (`fiveminute`), `15m` (`fifteen`), or `4h` (`fourhour`) to lock the 15-digit
        Chainlink `priceToBeat` at `t = +2s`, with finalized preceding-5m Gamma `finalPrice` fallback.
        """
        now_t = time.time()
        if now_t < float(candle_open_ts) + 2.0:
            return 0.0
        session = await self.get_session()
        asset_u = self.asset.upper()
        if asset_u in {"XAU", "XAG"}:
            # Commodities are excluded from /api/crypto/crypto-price (HTTP 400); read Gamma eventMetadata.priceToBeat.
            base_slug = "gold" if asset_u == "XAU" else "silver"
            hz_slug = "hourly" if str(horizon).lower() in ("1h", "hourly") else str(horizon).lower()
            try:
                g_u = f"{GAMMA_API_URL}/events?series_slug={base_slug}-up-or-down-{hz_slug}&limit=6&closed=false&order=endDate&ascending=true"
                async with session.get(g_u, timeout=aiohttp.ClientTimeout(total=3.5)) as resp:
                    if resp.status == 200:
                        evs = await _fast_resp_json(resp)
                        for ev in (evs if isinstance(evs, list) else [evs]):
                            m_ev = (ev.get("markets") or [{}])[0] if isinstance(ev, dict) else {}
                            end_s = (m_ev.get("endDate") or ev.get("endDate") or "") if isinstance(ev, dict) else ""
                            if end_s:
                                try:
                                    end_ts = datetime.fromisoformat(end_s.replace("Z", "+00:00")).timestamp()
                                except Exception:
                                    continue
                                if abs(end_ts - float(candle_close_ts)) <= 5.0:
                                    ptb = self._extract_event_price_to_beat(ev)
                                    if ptb > 0.0:
                                        return ptb
            except Exception as e:
                logger.debug(f"[{asset_u}] Authoritative {horizon} Gamma priceToBeat note: {e}")
            return 0.0
        variant = {"5m": "fiveminute", "15m": "fifteen", "4h": "fourhour"}.get(str(horizon).lower(), "fifteen")
        start_iso = datetime.fromtimestamp(int(candle_open_ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        end_iso = datetime.fromtimestamp(int(candle_close_ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        twap_url = (
            f"https://polymarket.com/api/crypto/crypto-price"
            f"?symbol={self.asset.upper()}&eventStartTime={start_iso}"
            f"&variant={variant}&endDate={end_iso}&twapEnabled=true&twapLookbackSeconds=60"
        )
        try:
            async with session.get(twap_url, timeout=aiohttp.ClientTimeout(total=3.5)) as resp:
                if resp.status == 200:
                    payload = await _fast_resp_json(resp)
                    if isinstance(payload, dict) and (payload.get("cached") is True or payload.get("completed") is True):
                        if payload.get("openPrice") is not None:
                            val = float(payload["openPrice"])
                            if math.isfinite(val) and val > 0.0:
                                await self._calibrate_chainlink_basis_anchor(candle_open_ts, val)
                                return val
        except Exception as e:
            logger.debug(f"[{self.asset}] Authoritative {horizon} TWAP query note: {e}")
        if now_t >= float(candle_open_ts) + 35.0:
            try:
                g_url = f"{GAMMA_API_URL}/events?slug={self.asset.lower()}-updown-5m-{int(candle_open_ts) - 300}"
                async with session.get(g_url, timeout=aiohttp.ClientTimeout(total=3.5)) as resp:
                    if resp.status == 200:
                        payload = await _fast_resp_json(resp)
                        ev = payload[0] if isinstance(payload, list) and payload else payload
                        if isinstance(ev, dict) and ev.get("closed") is True:
                            meta = ev.get("eventMetadata")
                            meta = json.loads(meta) if isinstance(meta, str) else meta
                            if isinstance(meta, dict) and meta.get("finalPrice") is not None:
                                val = float(meta["finalPrice"])
                                if math.isfinite(val) and val > 0.0:
                                    await self._calibrate_chainlink_basis_anchor(candle_open_ts, val)
                                    return val
            except Exception:
                pass
        return 0.0

    async def fetch_authoritative_chainlink_open_15m(self, candle_open_ts: int, candle_close_ts: int) -> float:
        return await self.fetch_authoritative_chainlink_open(candle_open_ts, candle_close_ts, "15m")

    async def fetch_binance_60s_twap_open(self, candle_open_ts: int) -> float:
        """
        Pulls the 60 finalized 1-second Binance Spot klines over [candle_open_ts - 60, candle_open_ts)
        (with 1-minute OHLC/4 fallback) to compute the exact 60-second time-weighted average price
        matching Chainlink's 60s TWAP reference strike on 15m Up/Down markets.
        """
        session = await self.get_session()
        start_ms = (int(candle_open_ts) - 60) * 1000
        if not self.futures_only_ref:
            try:
                url_1s = (
                    f"{BINANCE_REST_URL}/api/v3/klines"
                    f"?symbol={self.binance_symbol}&interval=1s&startTime={start_ms}&limit=60"
                )
                async with session.get(url_1s) as resp_1s:
                    if resp_1s.status == 200:
                        data_1s = await _fast_resp_json(resp_1s)
                        if isinstance(data_1s, list) and len(data_1s) >= 30:
                            twap = sum((float(k[1]) + float(k[4])) / 2.0 for k in data_1s) / len(data_1s)
                            return round(twap, 4)
            except Exception as e_1s:
                logger.debug(f"1s TWAP fetch fallback notice for {self.binance_symbol}: {e_1s}")
        try:
            kline_base = f"{BINANCE_FUTURES_REST_URL}/fapi/v1/klines" if self.futures_only_ref else f"{BINANCE_REST_URL}/api/v3/klines"
            url = (
                f"{kline_base}"
                f"?symbol={self.binance_symbol}&interval=1m&startTime={start_ms}&limit=1"
            )
            async with session.get(url) as resp:
                if resp.status == 200:
                    data = await _fast_resp_json(resp)
                    if data:
                        o_px = float(data[0][1])
                        h_px = float(data[0][2])
                        l_px = float(data[0][3])
                        c_px = float(data[0][4])
                        return round((o_px + h_px + l_px + c_px) / 4.0, 4)
        except Exception as e:
            logger.debug(f"Failed to fetch 60s TWAP open for {self.binance_symbol}: {e}")
        return 0.0

    async def fetch_finalized_binance_candle(
        self, candle_open_ts: int, interval: str = "1h"
    ) -> Tuple[float, float]:
        """Pulls exact finalized Binance Spot (or Futures when futures_only_ref) 5m, 15m, 1h, or 4h candle open and close prices."""
        session = await self.get_session()
        iv_low = str(interval).lower()
        if iv_low in ("5m", "300s"):
            binance_interval = "5m"
        elif iv_low in ("15m", "900s"):
            binance_interval = "15m"
        elif iv_low in ("4h", "14400s"):
            binance_interval = "4h"
        else:
            binance_interval = "1h"
        try:
            start_ms = int(candle_open_ts) * 1000
            kline_base = f"{BINANCE_FUTURES_REST_URL}/fapi/v1/klines" if self.futures_only_ref else f"{BINANCE_REST_URL}/api/v3/klines"
            url = (
                f"{kline_base}"
                f"?symbol={self.binance_symbol}&interval={binance_interval}&startTime={start_ms}&limit=1"
            )
            async with session.get(url) as resp:
                if resp.status == 200:
                    data = await _fast_resp_json(resp)
                    if data:
                        open_px = float(data[0][1])
                        close_px = float(data[0][4])
                        return open_px, close_px
        except Exception as e:
            logger.error(f"Failed to fetch Binance {binance_interval} candle for {self.binance_symbol}: {e}")
        return 0.0, 0.0

    async def verify_and_log_resolution(self, market: Dict[str, Any], max_polls: int = 60, poll_interval_sec: float = 30.0):
        """
        Polls official Polymarket Gamma API (`outcomePrices`) up to 30 minutes (`60 * 30s`)
        so Chainlink 60s-TWAP / UMA oracle settlements are captured authoritatively without
        contaminating ground-truth labels with Binance 1s spot mismatches.
        """
        if getattr(self, "riskless_bus_only", False):
            return
        m_id_str = str(market.get("market_id") or "")
        logged_set = getattr(self, "_logged_resolution_market_ids", None)
        if logged_set is None:
            logged_set = set()
            self._logged_resolution_market_ids = logged_set
        if not m_id_str or m_id_str in logged_set:
            return
        if len(logged_set) > 512:
            keep_recent = sorted(logged_set)[-256:]
            logged_set.clear()
            logged_set.update(keep_recent)
        logged_set.add(m_id_str)
        duration = int(market.get("candle_close_ts", 0)) - int(market.get("candle_open_ts", 0))
        default_hz = "5m" if 0 < duration <= 300 else ("15m" if 0 < duration <= 900 else ("4h" if duration >= 10800 else "1h"))
        horizon = str(market.get("horizon") or default_hz)
        logger.info(f"[*] Awaiting finalized {horizon} resolution for market {market['market_id']} ({market['title']})...")
        await asyncio.sleep(6.0)
        open_px, close_px = await self.fetch_finalized_binance_candle(market["candle_open_ts"], interval=horizon)
        binance_y_up = (1 if close_px >= open_px else 0) if (open_px > 0 and close_px > 0) else None
        binance_winner = ("UP" if binance_y_up == 1 else "DOWN") if binance_y_up is not None else None
        ret_pct = (((close_px - open_px) / open_px) * 100.0) if (open_px > 0 and close_px > 0) else 0.0

        gamma_winner = None
        res_source = str(market.get("resolution_source") or "")
        for attempt in range(max_polls):
            try:
                session = await self.get_session()
                async with session.get(f"{GAMMA_API_URL}/markets/{m_id_str}") as g_resp:
                    if g_resp.status == 200:
                        g_data = await _fast_resp_json(g_resp)
                        if isinstance(g_data, dict):
                            if not res_source and g_data.get("resolutionSource"):
                                res_source = str(g_data.get("resolutionSource"))
                            raw_prices = g_data.get("outcomePrices")
                            raw_outcomes = g_data.get("outcomes", '["Up", "Down"]')
                            prices = json.loads(raw_prices) if isinstance(raw_prices, str) else raw_prices
                            outcomes = json.loads(raw_outcomes) if isinstance(raw_outcomes, str) else raw_outcomes
                            if isinstance(prices, list) and len(prices) >= 2:
                                p0, p1 = float(prices[0]), float(prices[1])
                                o0 = str(outcomes[0]).upper() if isinstance(outcomes, list) and len(outcomes) >= 2 else "UP"
                                o1 = str(outcomes[1]).upper() if isinstance(outcomes, list) and len(outcomes) >= 2 else "DOWN"
                                if p0 >= 0.99 and p1 <= 0.01:
                                    gamma_winner = "UP" if "UP" in o0 or "YES" in o0 else ("DOWN" if "DOWN" in o0 or "NO" in o0 else o0)
                                    break
                                elif p1 >= 0.99 and p0 <= 0.01:
                                    gamma_winner = "UP" if "UP" in o1 or "YES" in o1 else ("DOWN" if "DOWN" in o1 or "NO" in o1 else o1)
                                    break
            except Exception as g_err:
                logger.debug(f"Gamma resolution check notice for {m_id_str}: {g_err}")
            if attempt + 1 < max_polls:
                await asyncio.sleep(poll_interval_sec)

        # Authoritative winner is strictly Gamma/Chainlink when available; never silently masquerade Binance as Gamma
        final_winner = gamma_winner
        y_up = (1 if final_winner == "UP" else 0) if final_winner in ("UP", "DOWN") else None
        y_down = (1 if final_winner == "DOWN" else 0) if final_winner in ("UP", "DOWN") else None
        oracle_mismatch = bool(gamma_winner and binance_winner and gamma_winner != binance_winner)
        if oracle_mismatch:
            logger.warning(
                f"[ORACLE MISMATCH ALERT] {market['title']} ({horizon}, m_id={m_id_str}): "
                f"Binance Spot={binance_winner} (${open_px:,.2f}->${close_px:,.2f}, {ret_pct:+.4f}%) "
                f"vs Official Gamma Settlement={gamma_winner} (source={res_source or 'unknown'})!"
            )

        res_record = {
            "timestamp_resolved": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "asset": self.asset,
            "horizon": horizon,
            "market_id": str(market["market_id"]),
            "title": market["title"],
            "candle_open_ts": market["candle_open_ts"],
            "candle_close_ts": market["candle_close_ts"],
            "authoritative_chainlink_open": market.get("authoritative_chainlink_open"),
            "binance_spot_open": open_px,
            "binance_spot_close": close_px,
            "candle_return_pct": round(ret_pct, 4),
            "Y_UP": y_up,
            "Y_DOWN": y_down,
            "winning_outcome": final_winner,
            "binance_winning_outcome": binance_winner,
            "gamma_winning_outcome": gamma_winner,
            "oracle_mismatch": oracle_mismatch,
            "resolution_source": res_source,
            "ground_truth_rule": "Official Polymarket Gamma/Chainlink Settlement (outcomePrices)",
        }
        _atomic_append_jsonl(RESOLUTIONS_FILE, json.dumps(res_record))
        logger.info(
            f"[GROUND TRUTH RESOLUTION LOGGED] {market['title']} ({horizon}) | "
            f"Gamma={gamma_winner} | BinanceDiag={binance_winner} ({ret_pct:+.3f}%)"
        )

    def update_basis(self):
        if self.spot_price > 0 and self.futures_price > 0:
            self.basis_usd = self.futures_price - self.spot_price
            self.basis_bps = (self.basis_usd / self.spot_price) * 10000.0
            if not self.riskless_bus_only:
                self.basis_history.append((time.monotonic_ns(), self.basis_bps))

    def get_delta_basis_100ms(self) -> float:
        """Computes signed basis change over the last 100ms in O(k) from newest to cutoff."""
        if not self.basis_history:
            return 0.0
        cutoff_ns = time.monotonic_ns() - 100_000_000
        oldest_in_window: Optional[float] = None
        for t_ns, b_bps in reversed(self.basis_history):
            if t_ns >= cutoff_ns:
                oldest_in_window = b_bps
            else:
                if (cutoff_ns - t_ns) <= 5_000_000_000:
                    oldest_in_window = b_bps
                break
        return round(self.basis_bps - oldest_in_window, 2) if oldest_in_window is not None else 0.0

    async def stream_binance_spot(self):
        """Real-time unbatched Binance Spot @trade stream (Polymarket Settlement Ref)."""
        if self.futures_only_ref or not self.binance_spot_ws:
            logger.info(f"[{self.asset}] futures_only_ref active; skipping Binance Spot WS (using Binance Futures + Coinbase USD).")
            return
        reconnect_backoff = 2.0
        while self.running:
            try:
                logger.info(f"Connecting to Binance Spot @trade ({self.binance_spot_ws})...")
                async with websockets.connect(self.binance_spot_ws, ping_interval=20, ping_timeout=25, max_queue=512, compression=None) as ws:
                    _enable_ws_nodelay(ws)
                    logger.info(f"[+] Subscribed to Binance Spot @trade stream ({self.binance_symbol}).")
                    burst_frames = 0
                    idle_timeouts = 0
                    while self.running:
                        try:
                            first_str = await asyncio.wait_for(ws.recv(), timeout=15.0)
                            idle_timeouts = 0
                            reconnect_backoff = 2.0
                        except asyncio.TimeoutError:
                            idle_timeouts += 1
                            try:
                                ping_res = ws.ping()
                                pong_waiter = await ping_res if inspect.isawaitable(ping_res) else ping_res
                                if inspect.isawaitable(pong_waiter):
                                    await asyncio.wait_for(pong_waiter, timeout=10.0)
                                idle_timeouts = 0
                                reconnect_backoff = 2.0
                                self.last_spot_ws_rx_ts = time.time()
                                self._maybe_write_fast_tick()
                            except Exception:
                                raise
                            continue
                        if not self.running:
                            break
                        _spot_max_b = 512 if self.riskless_bus_only else 64
                        frames = await _drain_ws_frames(ws, first_str, max_batch=_spot_max_b)
                        recv_mono_ns = time.monotonic_ns()
                        now_s = time.time()
                        big_frame_usd = 0.25 * float(self.shock_threshold_usd)
                        iter_s = (frames[-1],) if self.riskless_bus_only else frames
                        n_frames = len(iter_s)
                        for idx, msg_str in enumerate(iter_s):
                            msg = _orjson.loads(msg_str) if _orjson is not None else json.loads(msg_str)
                            px = float(msg.get("p", 0))
                            sz = float(msg.get("q", 0))
                            is_buyer = not msg.get("m", False)  # True = taker buy
                            e_ts = int(msg.get("E", 0))
                            t_ts = int(msg.get("T", 0))
                            notional = px * sz

                            self.spot_price = px
                            self.spot_price_ts = now_s
                            self.last_spot_ws_rx_ts = now_s
                            self.update_basis()
                            if not self.riskless_bus_only:
                                self._update_rolling_sigma(px)
                                self.spot_trades.append((recv_mono_ns, e_ts, t_ts, notional, is_buyer, px))
                                if idx == n_frames - 1 or notional >= big_frame_usd:
                                    self.evaluate_shock(recv_mono_ns, t_ts or e_ts, source="SPOT")
                                else:
                                    self._record_volume(notional, now_s)
                        self._maybe_write_fast_tick()
                        burst_frames += 1
                        if self.riskless_bus_only:
                            if len(frames) >= 64:
                                await asyncio.sleep(0)
                            else:
                                rem_5m_s = 300.0 - (now_s % 300.0)
                                await asyncio.sleep(0.025 if (0.0 < rem_5m_s <= 45.0) else 0.080)
                        elif (burst_frames & 31) == 0:
                            await asyncio.sleep(0)
            except Exception as e:
                if not self.running:
                    break
                wait_s = reconnect_backoff + random.uniform(0.2, 1.2)
                logger.warning(f"Binance Spot feed disconnected: {e}. Reconnecting in {wait_s:.1f}s...")
                await asyncio.sleep(wait_s)
                reconnect_backoff = min(60.0, reconnect_backoff * 2.0)

    async def stream_binance_futures(self):
        """Real-time unbatched Binance USDⓈ-M Futures @trade stream (/ws/<sym>@trade; zero 100ms batch lag)."""
        reconnect_backoff = 2.0
        while self.running:
            if self.riskless_bus_only and not self.books and not self.current_market and not getattr(self, "market_5m", None) and not getattr(self, "market_15m", None) and not getattr(self, "market_4h", None):
                await asyncio.sleep(5.0)
                continue
            try:
                logger.info(f"Connecting to Binance Futures @trade ({self.binance_futures_ws})...")
                async with websockets.connect(self.binance_futures_ws, ping_interval=20, ping_timeout=25, max_queue=512, compression=None) as ws:
                    _enable_ws_nodelay(ws)
                    logger.info(f"[+] Subscribed to Binance Futures @trade stream ({self.binance_symbol} unbatched /ws).")
                    burst_frames = 0
                    idle_timeouts = 0
                    while self.running:
                        try:
                            first_str = await asyncio.wait_for(ws.recv(), timeout=15.0)
                            idle_timeouts = 0
                            reconnect_backoff = 2.0
                        except asyncio.TimeoutError:
                            idle_timeouts += 1
                            try:
                                ping_res = ws.ping()
                                pong_waiter = await ping_res if inspect.isawaitable(ping_res) else ping_res
                                if inspect.isawaitable(pong_waiter):
                                    await asyncio.wait_for(pong_waiter, timeout=10.0)
                                idle_timeouts = 0
                                reconnect_backoff = 2.0
                                if self.futures_only_ref:
                                    self.last_spot_ws_rx_ts = time.time()
                                self._maybe_write_fast_tick()
                            except Exception:
                                raise
                            continue
                        if not self.running:
                            break
                        _fut_max_b = 512 if self.riskless_bus_only else 64
                        frames = await _drain_ws_frames(ws, first_str, max_batch=_fut_max_b)
                        recv_mono_ns = time.monotonic_ns()
                        now_f = time.time()
                        big_frame_usd = 0.25 * float(self.shock_threshold_usd)
                        iter_f = (frames[-1],) if self.riskless_bus_only else frames
                        n_frames = len(iter_f)
                        for idx, msg_str in enumerate(iter_f):
                            msg = _orjson.loads(msg_str) if _orjson is not None else json.loads(msg_str)
                            px = float(msg.get("p", 0))
                            sz = float(msg.get("q", 0))
                            is_buyer = not msg.get("m", False)
                            e_ts = int(msg.get("E", 0))
                            t_ts = int(msg.get("T", 0))
                            notional = px * sz

                            self.futures_price = px
                            self.futures_price_ts = now_f
                            if self.futures_only_ref:
                                self.spot_price = px
                                self.spot_price_ts = now_f
                                self.last_spot_ws_rx_ts = now_f
                                if not self.riskless_bus_only:
                                    self._update_rolling_sigma(px)
                                if self.coinbase_product == "USDT-USD" and 0.95 <= self.coinbase_spot <= 1.05:
                                    if (now_f - self.coinbase_spot_ts) <= COINBASE_STALE_SEC and (
                                        not self.coinbase_history or (now_f - self.coinbase_history[-1][0]) >= 0.20
                                    ):
                                        self.coinbase_history.append((now_f, round(px * self.coinbase_spot, 4)))
                                        while self.coinbase_history and now_f - self.coinbase_history[0][0] > 30.0:
                                            self.coinbase_history.popleft()
                            self.update_basis()
                            if not self.riskless_bus_only:
                                self.futures_trades.append((recv_mono_ns, e_ts, t_ts, notional, is_buyer, px))
                                if idx == n_frames - 1 or notional >= big_frame_usd:
                                    self.evaluate_shock(recv_mono_ns, t_ts or e_ts, source="FUTURES")
                                else:
                                    self._record_volume(notional, now_f)
                        self._maybe_write_fast_tick()
                        burst_frames += 1
                        if self.riskless_bus_only:
                            if len(frames) >= 64:
                                await asyncio.sleep(0)
                            else:
                                rem_5m_f = 300.0 - (now_f % 300.0)
                                await asyncio.sleep(0.025 if (0.0 < rem_5m_f <= 45.0) else 0.080)
                        elif (burst_frames & 31) == 0:
                            await asyncio.sleep(0)
            except Exception as e:
                if not self.running:
                    break
                wait_s = reconnect_backoff + random.uniform(0.2, 1.2)
                logger.warning(f"Binance Futures feed disconnected: {e}. Reconnecting in {wait_s:.1f}s...")
                await asyncio.sleep(wait_s)
                reconnect_backoff = min(60.0, reconnect_backoff * 2.0)

    # ------------------------------------------------------------------
    # v3.4 Adaptive session-volume threshold + BTC -> ETH lead-state bridge
    # ------------------------------------------------------------------
    def _record_volume(self, notional: float, now_sec: Optional[float] = None) -> None:
        sec = int(now_sec if now_sec is not None else time.time())
        if self._vol_first_sec is None:
            self._vol_first_sec = sec
        if self._vol_buckets and self._vol_buckets[-1][0] == sec:
            self._vol_buckets[-1][1] += notional
        else:
            self._vol_buckets.append([sec, float(notional)])

    def get_avg_100ms_vol_5m(self, now_sec: Optional[float] = None) -> Optional[float]:
        """Rolling 5-minute mean 100ms dollar volume (spot + futures); None with < 60s of coverage."""
        now_sec = now_sec if now_sec is not None else time.time()
        if self._vol_first_sec is None or (now_sec - self._vol_first_sec) < ADAPTIVE_THRESH_MIN_COVERAGE_SEC:
            return None
        cutoff = now_sec - ADAPTIVE_THRESH_WINDOW_SEC
        total = sum(v for s, v in self._vol_buckets if s >= cutoff)
        window = min(float(ADAPTIVE_THRESH_WINDOW_SEC), now_sec - self._vol_first_sec)
        if window <= 0:
            return None
        return total / (window * 10.0)

    def get_effective_shock_threshold(self, now_sec: Optional[float] = None) -> float:
        """Adaptive threshold in [0.65x, 1.35x] of base, recomputed at most once per second."""
        now_sec = now_sec if now_sec is not None else time.time()
        computed_at, val = self._adaptive_cache
        if now_sec - computed_at >= 1.0:
            val = compute_adaptive_shock_threshold(float(self.shock_threshold_usd), self.get_avg_100ms_vol_5m(now_sec))
            self._adaptive_cache = (now_sec, val)
        return val

    def _publish_btc_lead_state(self, vol_100ms: float, ofi_100ms: float, delta_basis: Optional[float] = None,
                                flow_dir: str = "BUY", z_btc: float = 0.0, force: bool = False) -> None:
        """BTC recorder only: throttled (25ms, forced on trigger) RAM publish of live shock state."""
        if self.asset != "BTC" or not self._fast_tick_enabled:
            return
        now = time.time()
        if not force and (now - self._last_lead_state_write) < LEAD_STATE_THROTTLE_SEC:
            return
        self._last_lead_state_write = now
        if delta_basis is None:
            delta_basis = self.get_delta_basis_100ms()
        state = {
            "asset": "BTC",
            "ts_ns": time.time_ns(),
            "t0_unix": now,
            "spot_px": self.spot_price,
            "spot_price": self.spot_price,
            "basis_bps": round(self.basis_bps, 2),
            "vol_100ms": round(vol_100ms, 0),
            "ofi_100ms": round(ofi_100ms, 3),
            "delta_basis_100ms": delta_basis,
            "shock_dir": flow_dir,
            "btc_shock_direction": flow_dir,
            "btc_target_token": "UP" if flow_dir in ("BUY", "UP") else ("DOWN" if flow_dir in ("SELL", "DOWN") else "FLAT"),
            "z_btc": round(z_btc, 4),
        }
        state.update(self._last_btc_shock)
        write_lead_state(state, self.lead_state_file)

    def evaluate_shock(self, recv_mono_ns: int, event_ts_ms: int, source: str):
        """
        Evaluates volume sweeps strictly over [t0 - 100ms, t0].
        t0 is anchored as the end of the qualifying shock window.
        Enforces both local receipt monotonicity AND exchange trade/event timestamp windowing
        plus a 1000ms live exchange-lag ceiling so socket burst-drains never fire phantom shocks.
        """
        trade_queue = self.spot_trades if source == "SPOT" else self.futures_trades
        if trade_queue:
            self._record_volume(float(trade_queue[-1][3]))

        now_wall_sec = time.time()
        exch_lag_ms = (now_wall_sec * 1000.0 - float(event_ts_ms)) if event_ts_ms > 0 else 0.0
        if event_ts_ms > 1_600_000_000_000 and 1000.0 < exch_lag_ms < 86_400_000.0:
            last_warn = float(getattr(self, "_last_stale_exch_warn_ts", 0.0) or 0.0)
            if now_wall_sec - last_warn >= 5.0:
                self._last_stale_exch_warn_ts = now_wall_sec
                logger.warning(
                    f"[STALE_EXCHANGE_EVENT_VETO] Dropping stale {source} {self.asset} packet "
                    f"(exch_lag_ms={exch_lag_ms:.1f}ms > 1000ms ceiling) to prevent burst-drain phantom shock."
                )
            return

        base_threshold = float(self.shock_threshold_usd)
        eff_threshold = self.get_effective_shock_threshold()
        cutoff_ns = recv_mono_ns - 100_000_000  # 100ms rolling window
        cutoff_40_ns = recv_mono_ns - 40_000_000  # 40ms fast-track impulse window
        vol_100ms = 0.0
        buy_vol = 0.0
        sell_vol = 0.0

        vol_40ms = 0.0
        buy_40ms = 0.0
        sell_40ms = 0.0

        vol_250ms = 0.0
        buy_250ms = 0.0
        sell_250ms = 0.0
        cutoff_250_ns = recv_mono_ns - 250_000_000  # 250ms institutional sweep window
        anchor_exch_ms = int((trade_queue[-1][2] or trade_queue[-1][1]) if trade_queue else 0) or int(event_ts_ms or 0)
        for t_mono, e_ts_i, t_ts_i, ntl, buyer, _ in reversed(trade_queue):
            if t_mono < cutoff_250_ns:
                break
            ts_i_ms = int(t_ts_i or e_ts_i or 0)
            if anchor_exch_ms > 0 and ts_i_ms > 0:
                dt_exch_ms = anchor_exch_ms - ts_i_ms
                if dt_exch_ms > 250:
                    break
                if dt_exch_ms < -50:
                    continue
                in_100ms = (dt_exch_ms <= 100) and (t_mono >= cutoff_ns)
                in_40ms = (dt_exch_ms <= 40) and (t_mono >= cutoff_40_ns)
            else:
                in_100ms = (t_mono >= cutoff_ns)
                in_40ms = (t_mono >= cutoff_40_ns)
            vol_250ms += ntl
            if buyer:
                buy_250ms += ntl
            else:
                sell_250ms += ntl
            if in_100ms:
                vol_100ms += ntl
                if buyer:
                    buy_vol += ntl
                else:
                    sell_vol += ntl
            if in_40ms:
                vol_40ms += ntl
                if buyer:
                    buy_40ms += ntl
                else:
                    sell_40ms += ntl

        # Cross-venue 100ms synchronized flow check (Spot + Futures) with early break & directional aggregation
        other_queue = self.futures_trades if source == "SPOT" else self.spot_trades
        other_100ms = 0.0
        other_buy_100ms = 0.0
        other_sell_100ms = 0.0
        for t_m, o_e_ts, o_t_ts, ntl, buyer, _ in reversed(other_queue):
            if t_m < cutoff_ns:
                break
            o_ts_ms = int(o_t_ts or o_e_ts or 0)
            if anchor_exch_ms > 0 and o_ts_ms > 0 and abs(anchor_exch_ms - o_ts_ms) > 120:
                if (anchor_exch_ms - o_ts_ms) > 120:
                    break
                continue
            other_100ms += ntl
            if buyer:
                other_buy_100ms += ntl
            else:
                other_sell_100ms += ntl
        combined_100ms = vol_100ms + 0.75 * other_100ms

        # v3.4 directional flow state (pre-trigger) for the BTC lead bridge / ETH sympathy
        flow_dir = "BUY" if buy_vol >= sell_vol else "SELL"
        ofi_raw_100ms = (buy_vol - sell_vol) / vol_100ms if vol_100ms > 0 else 0.0
        lead = None
        sympathy = False
        if self.asset in ("ETH", "SOL", "XRP"):
            if self.lead_state_file == lead_state_path("BTC"):
                lead = read_lead_state_inproc(max_age_ms=LEAD_STATE_MAX_AGE_MS)
            if lead is None:
                # Throttle disk fallback to once per 25ms when BTC runs in a separate process
                _ls_now = now_wall_sec
                if (_ls_now - float(getattr(self, "_last_disk_lead_poll_ts", 0.0) or 0.0)) >= 0.025 or self.lead_state_file != lead_state_path("BTC"):
                    self._last_disk_lead_poll_ts = _ls_now
                    self._cached_disk_lead = read_lead_state(self.lead_state_file, max_age_ms=LEAD_STATE_MAX_AGE_MS)
                lead = getattr(self, "_cached_disk_lead", None)
            if lead is not None:
                shock_ts_ns = int(lead.get("last_shock_ts_ns") or 0)
                if shock_ts_ns > 0 and (time.time_ns() - shock_ts_ns) <= int(SYMPATHY_BTC_MAX_AGE_MS * 1_000_000):
                    tgt_book = self.books.get("UP" if flow_dir == "BUY" else "DOWN")
                    tgt_age = (
                        round((now_wall_sec - tgt_book.last_best_ask_change_ts) * 1000.0, 1)
                        if (tgt_book is not None and tgt_book.last_best_ask_change_ts > 0.0)
                        else None
                    )
                    sympathy = evaluate_btc_sympathy(lead, flow_dir, tgt_age)
                    if sympathy:
                        eff_threshold = min(eff_threshold, SYMPATHY_THRESHOLD_MULT * base_threshold)
        elif self.asset == "BTC":
            z_now = (1.0 if flow_dir == "BUY" else -1.0) * abs(ofi_raw_100ms) * (vol_100ms / max(base_threshold, 1.0))
            self._publish_btc_lead_state(vol_100ms, ofi_raw_100ms, None, flow_dir, z_now)

        # 40ms Fast-Track Impulse Trigger (Institutional Sweeps)
        ofi_40ms = (buy_40ms - sell_40ms) / max(vol_40ms, 1e-6) if vol_40ms > 0 else 0.0
        is_40ms_fast_track = bool(vol_40ms >= 0.75 * eff_threshold and abs(ofi_40ms) >= 0.90)

        if is_40ms_fast_track:
            vol_100ms = vol_40ms
            buy_vol = buy_40ms
            sell_vol = sell_40ms
        elif vol_100ms < eff_threshold and vol_250ms >= (eff_threshold * 1.45):
            vol_100ms, buy_vol, sell_vol = vol_250ms, buy_250ms, sell_250ms
        elif vol_100ms < eff_threshold and combined_100ms >= (eff_threshold * 1.20):
            vol_100ms = vol_100ms + other_100ms
            buy_vol = buy_vol + other_buy_100ms
            sell_vol = sell_vol + other_sell_100ms

        now_sec = time.time()
        should_trigger = (is_40ms_fast_track or vol_100ms >= eff_threshold)
        global _LAST_GLOBAL_PREWARM_IPC_TS
        if (
            not should_trigger
            and vol_100ms >= 0.45 * eff_threshold
            and (now_sec - float(getattr(self, "_last_prewarm_ipc_ts", 0.0) or 0.0)) >= 2.5
            and (now_sec - _LAST_GLOBAL_PREWARM_IPC_TS) >= 1.5
        ):
            self._last_prewarm_ipc_ts = now_sec
            _LAST_GLOBAL_PREWARM_IPC_TS = now_sec
            self.get_rolling_sigma("15m")
            self.get_rolling_sigma("1h")
            _broadcast_fast_trigger_ipc(b'{"_prewarm_clob_tls":1}\n')
        if should_trigger and (now_sec - self.last_shock_ts > 2.5):
            up_book = self.books.get("UP")
            down_book = self.books.get("DOWN")
            has_1h = bool(up_book and down_book and self.current_market)
            has_15m = bool(getattr(self, "market_15m", None) and "UP_15M" in self.books and "DOWN_15M" in self.books)
            if not has_1h and not has_15m:
                return
            if source == "FUTURES" and not self.futures_only_ref:
                sp_ts = float(getattr(self, "spot_price_ts", 0.0) or 0.0)
                if sp_ts > 0.0 and (now_sec - sp_ts) > 15.0:
                    logger.warning(f"[STALE_SPOT_ANCHOR_VETO] Skipping {self.asset} FUTURES shock: spot_price_ts stale ({now_sec - sp_ts:.1f}s > 15s).")
                    return

            self.last_shock_ts_by_source[source] = now_sec
            self.last_shock_ts = now_sec
            shock_dir = "BUY" if buy_vol >= sell_vol else "SELL"
            ofi = (buy_vol - sell_vol) / vol_100ms if vol_100ms > 0 else 0.0
            trigger_px = self.spot_price if source == "SPOT" else self.futures_price
            shock_z = (1.0 if shock_dir == "BUY" else -1.0) * abs(ofi) * (vol_100ms / max(base_threshold, 1.0))
            if self.asset == "BTC":
                self._last_btc_shock = {
                    "last_shock_ts_ns": time.time_ns(),
                    "last_shock_vol_100ms": round(vol_100ms, 0),
                    "last_shock_ofi_100ms": round(ofi, 3),
                    "last_shock_dir": shock_dir,
                    "last_shock_z_btc": round(shock_z, 4),
                }

            # v3.4 cross-asset fields. BTC direction / z_btc are only attached when BTC actually fired a
            # shock within LEAD_STATE_MAX_AGE_MS (fail-open otherwise, so 100ms BTC noise never vetoes ETH).
            cross_fields: Dict[str, Any] = {
                "effective_shock_threshold": round(eff_threshold, 0),
                "btc_shock_direction": None,
                "z_btc": None,
            }
            if self.asset in ("ETH", "SOL", "XRP"):
                cross_fields["shock_z"] = round(shock_z, 4)
                cross_fields["sympathy_trigger"] = bool(sympathy)
                if lead is not None:
                    btc_shock_ns = int(lead.get("last_shock_ts_ns") or 0)
                    if btc_shock_ns > 0 and (time.time_ns() - btc_shock_ns) / 1e6 <= LEAD_STATE_MAX_AGE_MS:
                        cross_fields["btc_shock_direction"] = "UP" if str(lead.get("last_shock_dir")).upper() == "BUY" else "DOWN"
                        cross_fields["z_btc"] = float(lead.get("last_shock_z_btc") or 0.0)
                        cross_fields["btc_shock_age_ms"] = round((time.time_ns() - btc_shock_ns) / 1e6, 1)
            elif self.asset == "BTC":
                cross_fields["shock_z"] = round(shock_z, 4)
                cross_fields["btc_shock_direction"] = shock_dir
                cross_fields["z_btc"] = round(shock_z, 4)

            # Strict Causal Anchor: t0 = end of the qualifying 100-ms shock window
            t0_sec = now_sec
            t0_mono_ns = recv_mono_ns
            delta_basis_100ms = self.get_delta_basis_100ms()
            pre_shock_basis_signed = self.basis_bps
            pre_shock_basis_abs = abs(self.basis_bps)
            t0_spot = self.spot_price
            t0_futures = self.futures_price
            btc_lead_dir = cross_fields.get("btc_shock_direction")
            z_btc_val = cross_fields.get("z_btc")
            now_dt_t0 = datetime.fromtimestamp(t0_sec, tz=timezone.utc)
            ts_str_t0 = now_dt_t0.strftime("%Y-%m-%d %H:%M:%S UTC")
            cb_spot_t0 = self.get_coinbase_spot(t0_sec)
            cl_spot_t0 = self.get_chainlink_proxy_spot(t0_sec)
            cl_twap_t0 = self.get_chainlink_twap_60s(t0_sec)
            cl_anch_t0 = self.is_chainlink_basis_anchored(t0_sec)
            vdiv_t0 = self.get_venue_divergence_bps(t0_sec)
            vdiv_c_t0 = self.get_venue_divergence_centered_bps(t0_sec)
            cb_mv2s_t0 = self.get_coinbase_move_bps(2.0, t0_sec)

            # Kaizen #3: Build 15m FIRST, share computed t0 oracle/venue fields, and coalesce 15m+1h into ONE atomic AF_UNIX datagram
            ipc_chunks: List[bytes] = []
            line_15m = ""
            if has_15m:
                try:
                    m15 = self.market_15m
                    open_15m = float(m15.get("finalized_15m_open", 0.0) or 0.0)
                    auth_cl_15m = float(m15.get("authoritative_chainlink_open", 0.0) or 0.0)
                    cl_spot_15m = float(cl_spot_t0 or 0.0)
                    t0_15m_secs = (m15["end_dt"] - now_dt_t0).total_seconds()
                    if 0 < t0_15m_secs <= 900.0:
                        if auth_cl_15m > 0.0 and cl_spot_15m > 0.0:
                            dist_15m = ((cl_spot_15m - auth_cl_15m) / auth_cl_15m * 100.0)
                        else:
                            dist_15m = ((self.spot_price - open_15m) / open_15m * 100.0) if open_15m > 0 else 0.0
                        tau_frac_15m = max(0.001, t0_15m_secs / float(m15.get("duration_s", 900.0)))
                        candle_sigma_15m = self.get_rolling_sigma("15m")
                        signed_z_15m = (dist_15m / 100.0) / max(candle_sigma_15m * math.sqrt(tau_frac_15m), 1e-6)
                        z_alt_15m_val = round(signed_z_15m, 4) if self.asset in ("ETH", "SOL", "XRP") else None
                        up_15_metrics = self.books["UP_15M"].get_metrics(obs_ts=t0_sec, fee_rate=m15.get("fee_metadata", {}).get("fee_rate_market", 0.07))
                        down_15_metrics = self.books["DOWN_15M"].get_metrics(obs_ts=t0_sec, fee_rate=m15.get("fee_metadata", {}).get("fee_rate_market", 0.07))
                        up_15_metrics["token_id"] = m15["tokens"].get("UP")
                        down_15_metrics["token_id"] = m15["tokens"].get("DOWN")
                        shock_id_15m = f"{m15['market_id']}_{t0_sec:.6f}"
                        trigger_15m = {
                            "shock_id": shock_id_15m,
                            "event_id": shock_id_15m,
                            "timestamp": ts_str_t0,
                            "t0_unix": t0_sec,
                            "t0_mono_ns": t0_mono_ns,
                            "t0_definition": "local_receipt_boundary",
                            "exchange_event_ts_ms": event_ts_ms,
                            "clob_ws_connected": bool(getattr(self, "clob_ws_connected", True)),
                            "clob_ws_rx_age_ms": round(max(0.0, (t0_sec - float(self.last_clob_ws_msg_ts)) * 1000.0), 1) if getattr(self, "last_clob_ws_msg_ts", 0.0) > 0.0 else None,
                            "shock_source": source,
                            "asset": self.asset,
                            "horizon": "15m",
                            "candle_interval": "15m",
                            "series_slug": m15.get("series_slug", f"{self.asset.lower()}-up-or-down-15m"),
                            "slug": m15.get("slug", ""),
                            "resolution_source": m15.get("resolution_source", ""),
                            "market_id": m15["market_id"],
                            "condition_id": m15.get("condition_id", ""),
                            "title": m15["title"],
                            "seconds_to_expiry": round(t0_15m_secs, 1),
                            "expiry_ts": float(m15.get("candle_close_ts") or (t0_sec + t0_15m_secs)),
                            "candle_expiry_ts": float(m15.get("candle_close_ts") or (t0_sec + t0_15m_secs)),
                            "candle_open_ts": int(m15.get("candle_open_ts") or (int(m15["end_dt"].timestamp()) - 900)),
                            "candle_sigma": candle_sigma_15m,
                            "shock_volume_100ms": round(vol_100ms, 0),
                            "is_40ms_fast_track": is_40ms_fast_track,
                            "shock_direction": shock_dir,
                            "btc_shock_direction": btc_lead_dir,
                            "z_val": round(abs(signed_z_15m), 4),
                            "z_score": round(signed_z_15m, 4),
                            "z_btc": z_btc_val,
                            "z_eth": z_alt_15m_val,
                            "shock_ofi": round(ofi, 3),
                            "trigger_price": trigger_px,
                            "spot_at_t0": t0_spot,
                            "futures_at_t0": t0_futures,
                            "basis_signed_bps_t0": round(pre_shock_basis_signed, 2),
                            "basis_abs_bps_t0": round(pre_shock_basis_abs, 2),
                            "delta_basis_100ms": delta_basis_100ms,
                            "coinbase_spot": cb_spot_t0,
                            "chainlink_proxy_spot": cl_spot_t0,
                            "chainlink_twap_60s": cl_twap_t0,
                            "chainlink_basis_anchored": cl_anch_t0,
                            "venue_divergence_bps": vdiv_t0,
                            "venue_divergence_centered_bps": vdiv_c_t0,
                            "coinbase_move_bps_2s": cb_mv2s_t0,
                            **cross_fields,
                            "finalized_1h_open": open_15m,
                            "candle_open_spot": open_15m,
                            "twap_60s_open": float(m15.get("twap_60s_open", 0.0) or 0.0) or None,
                            "authoritative_chainlink_open": float(m15.get("authoritative_chainlink_open", 0.0) or 0.0) or None,
                            "chainlink_open_spot": float(m15.get("chainlink_open_spot", 0.0) or 0.0) or None,
                            "candle_distance_pct": round(dist_15m, 4),
                            "fee_metadata": dict(m15.get("fee_metadata", {})),
                            "pre_shock_features_t0": {
                                "UP": up_15_metrics,
                                "DOWN": down_15_metrics
                            }
                        }
                        try:
                            raw_15m, line_15m = _dispatch_trigger_fast(TRIGGER_FILE, trigger_15m, defer_ipc=True)
                            if isinstance(raw_15m, (bytes, bytearray)):
                                ipc_chunks.append(bytes(raw_15m))
                        except TypeError:
                            _, line_15m = _dispatch_trigger_fast(TRIGGER_FILE, trigger_15m)
                except Exception as ex_15m:
                    logger.debug(f"Notice: 15m shock emit skipped: {ex_15m}")

            immediate_trigger = None
            pre_shock_up: Dict[str, Any] = {}
            pre_shock_down: Dict[str, Any] = {}
            t0_secs_left = 0.0
            t0_dist_pct = 0.0
            m_id = ""
            m_title = ""
            fee_meta: Dict[str, Any] = {}
            line_1h = ""
            if has_1h:
                # SYNCHRONOUS IMMUTABLE CAUSAL SNAPSHOT AT t0 (Strict zero post-t0 leakage)
                pre_shock_up = up_book.get_metrics(obs_ts=t0_sec, fee_rate=self.fee_rate_market)
                pre_shock_down = down_book.get_metrics(obs_ts=t0_sec, fee_rate=self.fee_rate_market)
                if self.current_market and "tokens" in self.current_market:
                    pre_shock_up["token_id"] = self.current_market["tokens"].get("UP")
                    pre_shock_down["token_id"] = self.current_market["tokens"].get("DOWN")

                t0_secs_left = (self.current_market["end_dt"] - now_dt_t0).total_seconds()
                t0_dist_pct = ((self.spot_price - self.finalized_1h_open) / self.finalized_1h_open * 100.0) if self.finalized_1h_open > 0 else 0.0
                m_id = self.current_market["market_id"]
                condition_id = self.current_market.get("condition_id", "")
                m_title = self.current_market["title"]
                fee_meta = dict(self.current_market.get("fee_metadata", {}))
                horizon_str = str(self.current_market.get("horizon", "1h"))
                candle_sigma = self.get_rolling_sigma(horizon_str)
                tau_frac = max(0.001, t0_secs_left / float(self.current_market.get("duration_s", 3600.0)))
                signed_z = (t0_dist_pct / 100.0) / max(candle_sigma * math.sqrt(tau_frac), 1e-6)
                z_eth_val = round(signed_z, 4) if self.asset in ("ETH", "SOL", "XRP") else None

                shock_id_str = f"{m_id}_{t0_sec:.6f}"
                immediate_trigger = {
                    "shock_id": shock_id_str,
                    "event_id": shock_id_str,
                    "timestamp": ts_str_t0,
                    "t0_unix": t0_sec,
                    "t0_mono_ns": t0_mono_ns,
                    "t0_definition": "local_receipt_boundary",
                    "exchange_event_ts_ms": event_ts_ms,
                    "clob_ws_connected": bool(getattr(self, "clob_ws_connected", True)),
                    "clob_ws_rx_age_ms": round(max(0.0, (t0_sec - float(self.last_clob_ws_msg_ts)) * 1000.0), 1) if getattr(self, "last_clob_ws_msg_ts", 0.0) > 0.0 else None,
                    "shock_source": source,
                    "asset": self.asset,
                    "horizon": horizon_str,
                    "candle_interval": horizon_str,
                    "series_slug": self.series_slug,
                    "slug": self.current_market.get("slug", ""),
                    "resolution_source": self.current_market.get("resolution_source", ""),
                    "market_id": m_id,
                    "condition_id": condition_id,
                    "title": m_title,
                    "seconds_to_expiry": round(t0_secs_left, 1),
                    "expiry_ts": float(self.current_market.get("candle_close_ts") or (t0_sec + t0_secs_left)),
                    "candle_expiry_ts": float(self.current_market.get("candle_close_ts") or (t0_sec + t0_secs_left)),
                    "candle_open_ts": int(self.current_market.get("candle_open_ts") or (int(self.current_market["end_dt"].timestamp()) - 3600)),
                    "candle_sigma": candle_sigma,
                    "shock_volume_100ms": round(vol_100ms, 0),
                    "is_40ms_fast_track": is_40ms_fast_track,
                    "shock_direction": shock_dir,
                    "btc_shock_direction": btc_lead_dir,
                    "z_val": round(abs(signed_z), 4),
                    "z_score": round(signed_z, 4),
                    "z_btc": z_btc_val,
                    "z_eth": z_eth_val,
                    "shock_ofi": round(ofi, 3),
                    "trigger_price": trigger_px,
                    "spot_at_t0": t0_spot,
                    "futures_at_t0": t0_futures,
                    "basis_signed_bps_t0": round(pre_shock_basis_signed, 2),
                    "basis_abs_bps_t0": round(pre_shock_basis_abs, 2),
                    "delta_basis_100ms": delta_basis_100ms,
                    "coinbase_spot": cb_spot_t0,
                    "chainlink_proxy_spot": cl_spot_t0,
                    "chainlink_twap_60s": cl_twap_t0,
                    "chainlink_basis_anchored": cl_anch_t0,
                    "venue_divergence_bps": vdiv_t0,
                    "venue_divergence_centered_bps": vdiv_c_t0,
                    "coinbase_move_bps_2s": cb_mv2s_t0,
                    **cross_fields,
                    "finalized_1h_open": self.finalized_1h_open if horizon_str == "1h" else None,
                    "candle_open_spot": self.finalized_1h_open,
                    "twap_60s_open": float(getattr(self, "twap_60s_1h_open", 0.0) or 0.0) or None,
                    "chainlink_open_spot": float(getattr(self, "chainlink_1h_open", 0.0) or 0.0) or None,
                    "candle_distance_pct": round(t0_dist_pct, 4),
                    "fee_metadata": fee_meta,
                    "pre_shock_features_t0": {
                        "UP": pre_shock_up,
                        "DOWN": pre_shock_down
                    }
                }
                try:
                    try:
                        raw_1h, line_1h = _dispatch_trigger_fast(TRIGGER_FILE, immediate_trigger, defer_ipc=True)
                        if isinstance(raw_1h, (bytes, bytearray)):
                            ipc_chunks.append(bytes(raw_1h))
                    except TypeError:
                        _, line_1h = _dispatch_trigger_fast(TRIGGER_FILE, immediate_trigger)
                except Exception as trig_err:
                    logger.error(f"Failed to encode 1h trigger: {trig_err}")

            if ipc_chunks:
                batch_raw = b"".join(ipc_chunks)
                if len(batch_raw) <= 60000 and _broadcast_fast_trigger_ipc(batch_raw):
                    pass
                else:
                    for ch in ipc_chunks:
                        _broadcast_fast_trigger_ipc(ch)

            if self.asset == "BTC":
                self._publish_btc_lead_state(vol_100ms, ofi, delta_basis_100ms, shock_dir, shock_z, force=True)

            if line_1h:
                try:
                    _persist_trigger_nonblocking(TRIGGER_FILE, line_1h)
                except Exception as trig_err:
                    logger.error(f"Failed to persist zero-latency trigger: {trig_err}")
            if line_15m:
                try:
                    _persist_trigger_nonblocking(TRIGGER_FILE, line_15m)
                except Exception as ex_p15:
                    logger.debug(f"Notice: 15m trigger persist skipped: {ex_p15}")

            log_prefix = "40ms FAST-TRACK" if is_40ms_fast_track else "100ms"
            logger.info(f"\n[!!! {source} SHOCK TRIGGERED ({log_prefix}) !!!] Vol=${vol_100ms:,.0f} | Dir={shock_dir} | "
                        f"OFI={ofi:+.2f} | Spot=${self.spot_price:,.1f} | Fut=${self.futures_price:,.1f} | "
                        f"Basis={self.basis_bps:+.1f}bps | DeltaBasis100ms={delta_basis_100ms:+.1f}bps")

            if has_1h and len(self.active_burst_tasks) < 5:
                task = asyncio.create_task(self.capture_shock_burst(
                    t0_sec, t0_mono_ns, source, vol_100ms, shock_dir, ofi, trigger_px, delta_basis_100ms,
                    pre_shock_up, pre_shock_down, pre_shock_basis_signed, pre_shock_basis_abs,
                    t0_secs_left, t0_dist_pct, t0_spot, t0_futures, m_id, m_title, fee_meta
                ))
                self.active_burst_tasks.add(task)
                task.add_done_callback(self.active_burst_tasks.discard)
            elif has_1h:
                logger.warning(f"Concurrent burst tasks throttle reached ({len(self.active_burst_tasks)}). Skipping telemetry capture.")

    async def capture_shock_burst(
        self,
        t0: float,
        t0_mono_ns: int,
        source: str,
        shock_vol: float,
        shock_dir: str,
        ofi: float,
        trigger_px: float,
        delta_basis_100ms: float,
        pre_shock_up: Dict[str, Any],
        pre_shock_down: Dict[str, Any],
        pre_shock_basis_signed: float,
        pre_shock_basis_abs: float,
        t0_secs_left: float,
        t0_dist_pct: float,
        t0_spot: float,
        t0_futures: float,
        m_id: str,
        m_title: str,
        fee_meta: Dict[str, Any]
    ):
        """
        Captures the Probability Repricing Impulse-Response Function IRF(tau) = E[Delta_q(tau)].
        Strict Causal Separation:
          - Predictor features frozen strictly at t <= t0 via deep-copied synchronous snapshot.
          - Repricing measurements occur strictly after t0 + epsilon.
        """
        up_book = self.books.get("UP")
        down_book = self.books.get("DOWN")
        if not up_book or not down_book or not self.current_market:
            return

        ladder_delays = [0.10, 0.15, 0.25, 0.50, 4.0, 25.0]
        ladder_labels = ["100ms", "250ms", "500ms", "1s", "5s", "30s"]
        response_snapshots = {}

        for delay, label in zip(ladder_delays, ladder_labels):
            await asyncio.sleep(delay)
            t_sample = time.time()
            up_m = up_book.get_metrics(obs_ts=t_sample, fee_rate=self.fee_rate_market)
            down_m = down_book.get_metrics(obs_ts=t_sample, fee_rate=self.fee_rate_market)
            response_snapshots[label] = {
                "elapsed_sec": round(t_sample - t0, 3),
                "up_mid": up_m["q_mid"],
                "up_ask": up_m["best_ask"],
                "up_delta_q_ask": round(up_m["best_ask"] - pre_shock_up["best_ask"], 4),
                "up_delta_q_mid": round(up_m["q_mid"] - pre_shock_up["q_mid"], 4),
                "up_obi_l1": up_m["obi_l1"],
                "up_obi_depth": up_m["obi_depth"],
                "down_mid": down_m["q_mid"],
                "down_ask": down_m["best_ask"],
                "down_delta_q_ask": round(down_m["best_ask"] - pre_shock_down["best_ask"], 4),
                "down_delta_q_mid": round(down_m["q_mid"] - pre_shock_down["q_mid"], 4),
                "binance_spot": self.spot_price,
                "binance_futures": self.futures_price,
                "basis_bps": round(self.basis_bps, 2),
                "delta_basis_bps": round(self.basis_bps - pre_shock_basis_signed, 2)
            }

        cond_id = self.current_market.get("condition_id", "") if self.current_market else ""
        shock_record = {
            "timestamp": datetime.fromtimestamp(t0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "t0_unix": t0,
            "t0_mono_ns": t0_mono_ns,
            "shock_source": source,
            "market_id": m_id,
            "condition_id": cond_id,
            "title": m_title,
            "seconds_to_expiry": round(t0_secs_left, 1),
            "shock_volume_100ms": round(shock_vol, 0),
            "shock_direction": shock_dir,
            "shock_ofi": round(ofi, 3),
            "trigger_price": trigger_px,
            "spot_at_t0": t0_spot,
            "futures_at_t0": t0_futures,
            "basis_signed_bps_t0": round(pre_shock_basis_signed, 2),
            "basis_abs_bps_t0": round(pre_shock_basis_abs, 2),
            "delta_basis_100ms": delta_basis_100ms,
            "finalized_1h_open": self.finalized_1h_open,
            "candle_distance_pct": round(t0_dist_pct, 4),
            "fee_metadata": fee_meta,
            "pre_shock_features_t0": {
                "UP": pre_shock_up,
                "DOWN": pre_shock_down
            },
            "impulse_response": response_snapshots,
            "pre_registered_models": {
                "model_a_spot": "Y = f(q_mid, X_spot, TTE, dist)",
                "model_b_futures": "Y = f(q_mid, X_futures, TTE, dist)",
                "model_c_joint": "Y = f(q_mid, X_spot, X_futures, basis, delta_basis, TTE, dist)",
                "model_d_incremental": "Y = f(q_mid, X_spot, TTE, dist) + g(X_futures | X_spot) -> test beta_{F|S} = 0",
                "oos_training_invariant": "T_train_end < t0 (model trained strictly on completed prior markets)"
            },
            "clock_metadata": {
                "clock_offset_ms": self.clock_offset_ms,
                "clock_uncertainty_ms": self.clock_uncertainty_ms,
                "timestamp_designation": "exchange_to_local_delta_with_calibrated_offset"
            },
            "statistical_clustering": {
                "cluster_market_hour": m_id,
                "cluster_shock_episode": f"{m_id}_{int(t0)}",
                "variance_estimator": "IRF: shock-episode block bootstrap | Regressions: market-hour cluster-robust SE"
            }
        }

        _atomic_append_jsonl(self.shock_file, json.dumps(shock_record))

        up_30s_delta = response_snapshots["30s"]["up_delta_q_ask"]
        age_up_val = float(pre_shock_up.get("age_ask_ms") or 0.0)
        logger.info(f"[SHOCK BURST CAPTURED] Market {m_id} | Source={source} | "
                    f"AgeAsk(UP)={age_up_val:.0f}ms | UP ask={pre_shock_up['best_ask']:.3f} -> 30s Delta: {up_30s_delta:+.3f} | "
                    f"Basis={pre_shock_basis_signed:+.1f}bps (Observational episode, not yet evidence of persistent structural lag)")

    async def _refresh_quiet_books_batch(self, token_ids: List[str], subscribed_tokens: Dict[str, str]) -> int:
        if not token_ids:
            return 0
        updated = 0
        try:
            session = await self.get_session()
            payload = [{"token_id": str(t)} for t in dict.fromkeys(token_ids) if t]
            async with session.post(f"{CLOB_API_URL}/books", json=payload, timeout=1.5) as resp:
                if resp.status == 200:
                    items = await _fast_resp_json(resp)
                    if isinstance(items, list):
                        for item in items:
                            if not isinstance(item, dict):
                                continue
                            aid = str(item.get("asset_id") or "")
                            role = subscribed_tokens.get(aid)
                            if role and role in self.books:
                                self.books[role].apply_snapshot(item.get("bids", []), item.get("asks", []))
                                updated += 1
        except Exception as exc:
            logger.debug(f"[{self.asset}] Batch /books quiet-refresh notice: {exc}")
        if updated > 0:
            self._maybe_write_fast_tick()
        return updated

    def _new_book(self, token_id: str) -> L2OrderBook:
        bk = L2OrderBook(token_id)
        if self.riskless_bus_only:
            bk._top_levels = 5
            bk._near_top_band = 0.01
        return bk

    def _bus_horizon_ws_active(self, hz: str, end_ts: float, now_ts: float) -> bool:
        """
        Window-gated CLOB WS eligibility for `--riskless-bus-only` fee-enabled crypto horizons:
          - `1h` and `0%`-fee metals (`XAU`/`XAG`) stay subscribed 100% of the time (keeps WS + SHM heartbeat live).
          - `5m` (81% of WS bytes): active during `15m/5m` D1 overlap (`abs(exp_15m - exp_5m) <= 2s`),
            final 60s of every 5m candle (`S2` pre-warm + lock), or final 16m of 4h (`D1_4H`).
          - `15m` (18% of WS bytes): active during final 320s of every 15m candle (`D1` + `15m S2`) or final 16m of 4h.
          - `4h`: active during final 960s (`16m`) of every 4h candle (`D1_4H`).
        Outside active windows, tokens are unsubscribed in-place on the live WS and softly refreshed via batch REST.
        """
        if not self.riskless_bus_only or self.asset in {"XAU", "XAG"} or hz == "1h":
            return True
        rem_h = float(end_ts) - float(now_ts)
        if rem_h <= 0.0:
            return False
        m4 = getattr(self, "market_4h", None)
        rem_4h = 99999.0
        if isinstance(m4, dict):
            e4 = m4["end_dt"].timestamp() if "end_dt" in m4 and hasattr(m4["end_dt"], "timestamp") else float(m4.get("expiry_ts") or 0.0)
            if e4 > now_ts:
                rem_4h = e4 - now_ts
        if hz == "4h":
            return rem_h <= 960.0
        if hz == "15m":
            return rem_h <= 320.0 or rem_4h <= 960.0
        if hz == "5m":
            if (rem_h <= 60.0 and os.getenv("PM_RECORDER_DISABLE_S2_5M_WINDOW", "0") != "1") or rem_4h <= 960.0:
                return True
            m15 = getattr(self, "market_15m", None)
            if isinstance(m15, dict):
                e15 = m15["end_dt"].timestamp() if "end_dt" in m15 and hasattr(m15["end_dt"], "timestamp") else float(m15.get("expiry_ts") or 0.0)
                if e15 > now_ts and (abs(e15 - end_ts) <= 2.0 or (e15 - now_ts) <= 320.0):
                    return True
            return False
        return True

    async def stream_polymarket_clob(self):
        """Streams real-time L2 orderbook updates from Polymarket CLOB WebSocket with strict market_id rollover binding."""
        twap_disc_backoff: Dict[str, float] = {}
        while self.running:
            now_init = datetime.now(timezone.utc)
            now_init_ts = now_init.timestamp()
            subscribed_market = (
                self.current_market
                if self.current_market and (self.current_market["end_dt"] - now_init).total_seconds() > 0
                else None
            )
            subscribed_market_id = str(subscribed_market["market_id"]) if subscribed_market else ""
            subscribed_end_dt = subscribed_market["end_dt"] if subscribed_market else None
            subscribed_tokens: Dict[str, str] = {}
            all_horizon_tokens: Dict[str, str] = {}
            if subscribed_market:
                up_token = str(subscribed_market["tokens"]["UP"])
                down_token = str(subscribed_market["tokens"]["DOWN"])
                # Preserve existing 1H L2OrderBook across 15m rollovers so age_ask_ms is not reset to 0ms
                if "UP" not in self.books or getattr(self.books["UP"], "token_id", None) != up_token:
                    self.books["UP"] = self._new_book(up_token)
                if "DOWN" not in self.books or getattr(self.books["DOWN"], "token_id", None) != down_token:
                    self.books["DOWN"] = self._new_book(down_token)
                subscribed_tokens[up_token] = "UP"
                subscribed_tokens[down_token] = "DOWN"
                all_horizon_tokens[up_token] = "UP"
                all_horizon_tokens[down_token] = "DOWN"

            now_mono = time.monotonic()
            for hz, attr_n, up_k, dn_k in (
                ("5m", "market_5m", "UP_5M", "DOWN_5M"),
                ("15m", "market_15m", "UP_15M", "DOWN_15M"),
                ("4h", "market_4h", "UP_4H", "DOWN_4H"),
            ):
                mh_c = getattr(self, attr_n, None)
                if mh_c and (mh_c["end_dt"] - now_init).total_seconds() <= 0:
                    setattr(self, attr_n, None)
                    mh_c = None
                if not mh_c and (now_mono - twap_disc_backoff.get(hz, 0.0)) >= 15.0:
                    twap_disc_backoff[hz] = now_mono
                    try:
                        setattr(self, attr_n, await self.discover_nearest_twap_market(hz))
                    except Exception:
                        pass
                mh = getattr(self, attr_n, None)
                if mh and "tokens" in mh and (mh["end_dt"] - now_init).total_seconds() > 0:
                    up_h = str(mh["tokens"]["UP"])
                    dn_h = str(mh["tokens"]["DOWN"])
                    if up_k not in self.books or getattr(self.books[up_k], "token_id", None) != up_h:
                        self.books[up_k] = self._new_book(up_h)
                    if dn_k not in self.books or getattr(self.books[dn_k], "token_id", None) != dn_h:
                        self.books[dn_k] = self._new_book(dn_h)
                    all_horizon_tokens[up_h] = up_k
                    all_horizon_tokens[dn_h] = dn_k
                    exp_h_ts = mh["end_dt"].timestamp()
                    if self._bus_horizon_ws_active(hz, exp_h_ts, now_init_ts):
                        subscribed_tokens[up_h] = up_k
                        subscribed_tokens[dn_h] = dn_k

            # Guarantee at least one active token pair on the WS when 1h is absent and TWAP horizons are off-window
            if not subscribed_tokens and all_horizon_tokens:
                for tok_fb, role_fb in all_horizon_tokens.items():
                    if role_fb in ("UP_15M", "DOWN_15M"):
                        subscribed_tokens[tok_fb] = role_fb
                if not subscribed_tokens:
                    for tok_fb, role_fb in list(all_horizon_tokens.items())[:2]:
                        subscribed_tokens[tok_fb] = role_fb

            if not subscribed_tokens:
                await asyncio.sleep(10.0 if self.riskless_bus_only else 1.0)
                continue

            try:
                sub_assets = list(subscribed_tokens.keys())
                sub_lbl = subscribed_market_id or f"{self.asset}-TWAP"
                logger.info(
                    f"Connecting to Polymarket CLOB WS ({CLOB_WS_URL}) for market {sub_lbl} "
                    f"tokens ({list(subscribed_tokens.values())})..."
                )
                # Proactively seed any empty L2OrderBook via single batched POST /books so SHM never has one-sided books
                try:
                    empty_toks = [
                        tok_id
                        for tok_id, role_name in all_horizon_tokens.items()
                        if (bk_obj := self.books.get(role_name)) is not None and (not bk_obj.bids or not bk_obj.asks)
                    ]
                    if empty_toks:
                        await self._refresh_quiet_books_batch(empty_toks, all_horizon_tokens)
                except Exception as seed_err:
                    logger.debug(f"Initial REST book seed notice: {seed_err}")

                async with websockets.connect(CLOB_WS_URL, open_timeout=10.0, ping_interval=20, ping_timeout=20, max_queue=512, compression=None) as ws:
                    _enable_ws_nodelay(ws)
                    sub_msg = (
                        {"assets_ids": sub_assets, "type": "market"}
                        if self.riskless_bus_only
                        else {"assets_ids": sub_assets, "type": "market", "custom_feature_enabled": True}
                    )
                    await ws.send(json.dumps(sub_msg))
                    logger.info(f"[+] Subscribed to Polymarket L2 orderbooks for market {sub_lbl}.")
                    self._reconnect_clob = False
                    pending_sub_toks: Dict[str, float] = {}
                    last_ws_msg_ts = time.time()
                    last_ping_ts = last_ws_msg_ts
                    last_quiet_refresh_ts = last_ws_msg_ts
                    last_maint_chk_ts = 0.0
                    last_win_sync_ts = last_ws_msg_ts
                    loop_iter_cnt = 0
                    self.clob_ws_connected = True
                    self.last_clob_ws_msg_ts = last_ws_msg_ts

                    while self.running:
                        now_loop = time.time()
                        do_maint = (not self.riskless_bus_only) or (now_loop - last_maint_chk_ts) >= 0.25 or getattr(self, "_reconnect_clob", False)
                        if do_maint:
                            last_maint_chk_ts = now_loop
                            now_utc = datetime.fromtimestamp(now_loop, tz=timezone.utc)
                            # Check against the BOUND 1H market's expiry AND detect if telemetry_logger_loop rotated/activated current_market
                            cur_1h = (
                                self.current_market
                                if self.current_market and (self.current_market["end_dt"] - now_utc).total_seconds() > 0
                                else None
                            )
                            cur_1h_id = str(cur_1h["market_id"]) if cur_1h else ""
                            if (subscribed_end_dt is not None and (subscribed_end_dt - now_utc).total_seconds() <= 0) or (cur_1h_id != subscribed_market_id):
                                logger.info(
                                    f"[*] Market {subscribed_market_id or 'twap-only'} expired or rotated to "
                                    f"{cur_1h_id or 'twap-only'}. Rotating 1H subscription in-place."
                                )
                                old_1h_toks = [t for t, r in subscribed_tokens.items() if r in ("UP", "DOWN")]
                                if old_1h_toks:
                                    try:
                                        await ws.send(json.dumps({"assets_ids": old_1h_toks, "operation": "unsubscribe"}))
                                    except Exception:
                                        pass
                                for old_t in old_1h_toks:
                                    subscribed_tokens.pop(old_t, None)
                                    pending_sub_toks.pop(old_t, None)
                                for old_t in [t for t, r in all_horizon_tokens.items() if r in ("UP", "DOWN")]:
                                    all_horizon_tokens.pop(old_t, None)
                                if cur_1h and "tokens" in cur_1h:
                                    up_1h = str(cur_1h["tokens"]["UP"])
                                    dn_1h = str(cur_1h["tokens"]["DOWN"])
                                    if "UP" not in self.books or getattr(self.books["UP"], "token_id", None) != up_1h:
                                        self.books["UP"] = self._new_book(up_1h)
                                    if "DOWN" not in self.books or getattr(self.books["DOWN"], "token_id", None) != dn_1h:
                                        self.books["DOWN"] = self._new_book(dn_1h)
                                    subscribed_tokens[up_1h] = "UP"
                                    subscribed_tokens[dn_1h] = "DOWN"
                                    all_horizon_tokens[up_1h] = "UP"
                                    all_horizon_tokens[dn_1h] = "DOWN"
                                    subscribed_market = cur_1h
                                    subscribed_market_id = cur_1h_id
                                    subscribed_end_dt = cur_1h["end_dt"]
                                    _sub_1h_msg = (
                                        {"assets_ids": [up_1h, dn_1h], "operation": "subscribe"}
                                        if self.riskless_bus_only
                                        else {"assets_ids": [up_1h, dn_1h], "operation": "subscribe", "custom_feature_enabled": True}
                                    )
                                    await ws.send(json.dumps(_sub_1h_msg))
                                    now_sub_1h = time.time()
                                    pending_sub_toks[up_1h] = now_sub_1h
                                    pending_sub_toks[dn_1h] = now_sub_1h
                                    await self._refresh_quiet_books_batch([up_1h, dn_1h], all_horizon_tokens)
                                    pending_sub_toks.pop(up_1h, None)
                                    pending_sub_toks.pop(dn_1h, None)
                                else:
                                    self.books.pop("UP", None)
                                    self.books.pop("DOWN", None)
                                    subscribed_market = None
                                    subscribed_market_id = ""
                                    subscribed_end_dt = None
                                    if not subscribed_tokens:
                                        self.clob_ws_connected = False
                                        break

                            # Check if any 5m, 15m, or 4h TWAP market reached expiry
                            expired_twap = False
                            expired_twap_toks: List[str] = []
                            for hz, attr_n, up_k, dn_k in (
                                ("5m", "market_5m", "UP_5M", "DOWN_5M"),
                                ("15m", "market_15m", "UP_15M", "DOWN_15M"),
                                ("4h", "market_4h", "UP_4H", "DOWN_4H"),
                            ):
                                mh = getattr(self, attr_n, None)
                                if mh and (mh["end_dt"] - now_utc).total_seconds() <= 0:
                                    logger.info(f"[*] {hz.upper()} Market {mh['market_id']} reached expiry. Cycling to next.")
                                    if not self.riskless_bus_only:
                                        asyncio.create_task(self.verify_and_log_resolution(mh))
                                    setattr(self, attr_n, None)
                                    self.books.pop(up_k, None)
                                    self.books.pop(dn_k, None)
                                    for old_t in [t for t, r in all_horizon_tokens.items() if r in (up_k, dn_k)]:
                                        all_horizon_tokens.pop(old_t, None)
                                    for old_t in [t for t, r in subscribed_tokens.items() if r in (up_k, dn_k)]:
                                        subscribed_tokens.pop(old_t, None)
                                        pending_sub_toks.pop(old_t, None)
                                        expired_twap_toks.append(old_t)
                                    expired_twap = True
                            if expired_twap_toks:
                                try:
                                    await ws.send(json.dumps({"assets_ids": expired_twap_toks, "operation": "unsubscribe"}))
                                except Exception:
                                    pass

                            # 5m/15m/4h rollovers + window-gated in-place subscribe/unsubscribe on the live socket
                            do_win_sync = expired_twap or getattr(self, "_reconnect_clob", False) or (self.riskless_bus_only and (now_loop - last_win_sync_ts) >= 1.0)
                            if do_win_sync:
                                self._reconnect_clob = False
                                last_win_sync_ts = now_loop
                                added_toks: List[str] = []
                                dropped_win_toks: List[str] = []
                                for hz, attr_n, up_k, dn_k in (
                                    ("5m", "market_5m", "UP_5M", "DOWN_5M"),
                                    ("15m", "market_15m", "UP_15M", "DOWN_15M"),
                                    ("4h", "market_4h", "UP_4H", "DOWN_4H"),
                                ):
                                    mh = getattr(self, attr_n, None)
                                    if not (mh and "tokens" in mh):
                                        continue
                                    exp_h_w = mh["end_dt"].timestamp()
                                    want_ws_h = self._bus_horizon_ws_active(hz, exp_h_w, now_loop)
                                    for tok_n, role_n in ((str(mh["tokens"]["UP"]), up_k), (str(mh["tokens"]["DOWN"]), dn_k)):
                                        if role_n not in self.books or getattr(self.books[role_n], "token_id", None) != tok_n:
                                            self.books[role_n] = self._new_book(tok_n)
                                        if all_horizon_tokens.get(tok_n) != role_n:
                                            for old_t in [t for t, r in all_horizon_tokens.items() if r == role_n and t != tok_n]:
                                                all_horizon_tokens.pop(old_t, None)
                                            all_horizon_tokens[tok_n] = role_n
                                        if want_ws_h:
                                            if subscribed_tokens.get(tok_n) != role_n:
                                                for old_t in [t for t, r in subscribed_tokens.items() if r == role_n and t != tok_n]:
                                                    subscribed_tokens.pop(old_t, None)
                                                    pending_sub_toks.pop(old_t, None)
                                                subscribed_tokens[tok_n] = role_n
                                                added_toks.append(tok_n)
                                        elif tok_n in subscribed_tokens and len(subscribed_tokens) > 2:
                                            subscribed_tokens.pop(tok_n, None)
                                            pending_sub_toks.pop(tok_n, None)
                                            dropped_win_toks.append(tok_n)
                                if dropped_win_toks:
                                    try:
                                        await ws.send(json.dumps({"assets_ids": dropped_win_toks, "operation": "unsubscribe"}))
                                    except Exception:
                                        pass
                                if added_toks:
                                    _sub_tw_msg = (
                                        {"assets_ids": added_toks, "operation": "subscribe"}
                                        if self.riskless_bus_only
                                        else {"assets_ids": added_toks, "operation": "subscribe", "custom_feature_enabled": True}
                                    )
                                    await ws.send(json.dumps(_sub_tw_msg))
                                    now_sub = time.time()
                                    for tok_n in added_toks:
                                        pending_sub_toks[tok_n] = now_sub
                                    if self.riskless_bus_only:
                                        asyncio.create_task(self._refresh_quiet_books_batch(list(added_toks), dict(all_horizon_tokens)))
                                    logger.info(f"[+] In-place CLOB WS subscribe for {len(added_toks)} rolled TWAP token(s).")
                            # Fallback: if a dynamically subscribed token got no WS book within 8s, seed via batch REST /books first.
                            if pending_sub_toks and (now_loop - min(pending_sub_toks.values())) > 8.0:
                                pend_list = list(pending_sub_toks.keys())
                                seeded_n = await self._refresh_quiet_books_batch(pend_list, all_horizon_tokens)
                                if seeded_n > 0:
                                    for pt in pend_list:
                                        pending_sub_toks.pop(pt, None)
                                else:
                                    logger.warning("[*] In-place CLOB WS subscribe got no book within 8s. Reconnecting...")
                                    self.clob_ws_connected = False
                                    break

                            if (now_loop - last_ping_ts) >= 9.0:
                                last_ping_ts = now_loop
                                await ws.send("PING")

                            if (now_loop - last_quiet_refresh_ts) >= (8.0 if self.riskless_bus_only else 1.6):
                                last_quiet_refresh_ts = now_loop
                                qt_task = getattr(self, "_quiet_refresh_task", None)
                                if qt_task is None or qt_task.done():
                                    quiet_toks = [
                                        tok_q
                                        for tok_q, role_q in all_horizon_tokens.items()
                                        if role_q in ("UP", "DOWN", "UP_15M", "DOWN_15M", "UP_5M", "DOWN_5M", "UP_4H", "DOWN_4H")
                                        and role_q in self.books
                                        and (
                                            (now_loop - self.books[role_q].last_book_update_ts) >= (
                                                (10.0 if tok_q in subscribed_tokens else 12.0) if self.riskless_bus_only else 1.8
                                            )
                                            or (
                                                self.books[role_q].prev_best_bid[0] > 0.0
                                                and self.books[role_q].prev_best_ask[0] < 1.0
                                                and self.books[role_q].prev_best_bid[0] >= self.books[role_q].prev_best_ask[0]
                                            )
                                        )
                                    ]
                                    if quiet_toks:
                                        # Run REST /books off the WS loop so ws.recv() is never stalled by HTTP RTT.
                                        self._quiet_refresh_task = asyncio.create_task(
                                            self._refresh_quiet_books_batch(quiet_toks, dict(all_horizon_tokens))
                                        )

                            _ws_silence_lim = 45.0 if self.riskless_bus_only else 25.0
                            if now_loop - last_ws_msg_ts > _ws_silence_lim:
                                logger.warning(
                                    f"[*] CLOB WS silent for >{int(_ws_silence_lim)}s on market {subscribed_market_id}. Reconnecting..."
                                )
                                self.clob_ws_connected = False
                                break
                            if subscribed_tokens:
                                _newest_bk_ts = max(
                                    (
                                        float(getattr(self.books[r_sub], "last_book_update_ts", 0.0) or 0.0)
                                        for r_sub in subscribed_tokens.values()
                                        if r_sub in self.books
                                    ),
                                    default=now_loop,
                                )
                                if _newest_bk_ts > 0.0 and (now_loop - _newest_bk_ts) > 45.0:
                                    logger.warning(
                                        f"[*] CLOB WS & REST books stale >45s on market {subscribed_market_id}. Reconnecting..."
                                    )
                                    self.clob_ws_connected = False
                                    break

                        try:
                            msg_str = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        except asyncio.TimeoutError:
                            self._maybe_emit_boundary_lock_trigger()
                            continue

                        frames_c = await _drain_ws_frames(ws, msg_str, max_batch=128 if self.riskless_bus_only else 32)
                        rx_now_ts = time.time()
                        saw_book_frame = False
                        saw_valid_json_frame = False
                        saw_pong_or_ctrl_frame = False
                        prev_tob_sum = sum(b.tob_version for b in self.books.values()) if self.riskless_bus_only else 0
                        batch_pcs: Dict[str, List[Dict[str, Any]]] = {}

                        def _flush_batch_pcs() -> None:
                            nonlocal saw_book_frame
                            if not batch_pcs:
                                return
                            for r_k, r_pcs in batch_pcs.items():
                                bk_r = self.books.get(r_k)
                                if bk_r is not None:
                                    bk_r.apply_price_changes(r_pcs)
                                    saw_book_frame = True
                            batch_pcs.clear()

                        for frame_c in frames_c:
                            if not frame_c:
                                continue
                            if frame_c in ("PONG", "pong", "PING", "ping", b"PONG", b"pong", b"PING", b"ping"):
                                saw_pong_or_ctrl_frame = True
                                self.last_clob_ws_pong_ts = rx_now_ts
                                continue
                            _f0 = frame_c.lstrip() if isinstance(frame_c, (str, bytes, bytearray)) else ""
                            if not _f0 or (
                                (isinstance(_f0, str) and _f0[0] not in ("{", "["))
                                or (isinstance(_f0, (bytes, bytearray)) and _f0[0] not in (123, 91))
                            ):
                                logger.debug(f"[CLOB WS] Ignored non-JSON control frame: {str(_f0)[:48]}")
                                continue
                            saw_valid_json_frame = True
                            if self.riskless_bus_only:
                                if isinstance(_f0, str):
                                    if _f0[0] == "{" and '"price_change"' not in _f0 and '"book"' not in _f0:
                                        continue
                                elif isinstance(_f0, (bytes, bytearray)):
                                    if _f0[0] == 123 and b'"price_change"' not in _f0 and b'"book"' not in _f0:
                                        continue
                            data = _orjson.loads(_f0) if _orjson is not None else json.loads(_f0)
                            if isinstance(data, list):
                                _flush_batch_pcs()
                                for item in data:
                                    asset_id = str(item.get("asset_id") or "")
                                    pending_sub_toks.pop(asset_id, None)
                                    role = subscribed_tokens.get(asset_id)
                                    if role and role in self.books:
                                        self.books[role].apply_snapshot(item.get("bids", []), item.get("asks", []))
                                        saw_book_frame = True
                            elif isinstance(data, dict):
                                event_type = data.get("event_type")
                                if event_type == "price_change":
                                    for pc in data.get("price_changes", []):
                                        role = subscribed_tokens.get(str(pc.get("asset_id") or ""))
                                        if role:
                                            lst_r = batch_pcs.get(role)
                                            if lst_r is None:
                                                batch_pcs[role] = [pc]
                                            else:
                                                lst_r.append(pc)
                                elif event_type == "book":
                                    _flush_batch_pcs()
                                    asset_id = str(data.get("asset_id") or "")
                                    pending_sub_toks.pop(asset_id, None)
                                    role = subscribed_tokens.get(asset_id)
                                    if role and role in self.books:
                                        self.books[role].apply_snapshot(data.get("bids", []), data.get("asks", []))
                                        saw_book_frame = True
                                elif event_type == "best_bid_ask":
                                    asset_id = str(data.get("asset_id") or "")
                                    role = subscribed_tokens.get(asset_id)
                                    if role and role in self.books:
                                        bk_bbo = self.books[role]
                                        if bk_bbo.last_book_update_ts > 0.0 and (bk_bbo.bids or bk_bbo.asks):
                                            try:
                                                bb_w = float(data.get("best_bid") or 0.0)
                                                ba_w = float(data.get("best_ask") or 1.0)
                                                if abs(bb_w - bk_bbo.prev_best_bid[0]) < 1e-6 and abs(ba_w - bk_bbo.prev_best_ask[0]) < 1e-6:
                                                    bk_bbo.last_book_update_ts = rx_now_ts
                                                    last_ws_msg_ts = rx_now_ts
                                                    self.last_clob_ws_msg_ts = rx_now_ts
                                            except (TypeError, ValueError):
                                                pass
                        _flush_batch_pcs()
                        # Preserve Dec 6 zombie-gateway defense: bare text PONGs must NOT reset `last_ws_msg_ts`
                        # when zero JSON frames arrive, whereas any valid JSON frame (incl. non-book market events
                        # fast-skipped in `riskless_bus_only`) proves the market channel subscription is alive.
                        if saw_book_frame or saw_valid_json_frame:
                            last_ws_msg_ts = rx_now_ts
                            self.last_clob_ws_msg_ts = rx_now_ts

                        # HIGH-02: single 25ms-throttled writer (complete schema incl. raw_top_bids/asks).
                        if saw_book_frame:
                            if (
                                not self.riskless_bus_only
                                or sum(b.tob_version for b in self.books.values()) != prev_tob_sum
                                or (rx_now_ts - self._last_fast_tick_write) >= 0.85
                            ):
                                self._maybe_write_fast_tick()
                        self._maybe_emit_boundary_lock_trigger()
                        loop_iter_cnt += 1
                        if len(frames_c) >= 8 or (self.riskless_bus_only and (loop_iter_cnt & 7) == 0):
                            await asyncio.sleep(0)
            except Exception as e:
                self.clob_ws_connected = False
                logger.warning(f"Polymarket CLOB WS disconnected: {e}. Reconnecting in 1s...")
                await asyncio.sleep(1.0)

    def _maybe_emit_boundary_lock_trigger(self) -> None:
        """Rank #4: Emits a BOUNDARY_LOCK trigger when TTE in [12s, 75s], |z_strike| >= 3.0, and discounted retail asks (<=0.94) offer >=2.5c net edge."""
        if self.riskless_bus_only or self.spot_price <= 0:
            return
        now_sec = time.time()
        if now_sec - getattr(self, "_last_boundary_check_ts", 0.0) < 0.25:
            return
        self._last_boundary_check_ts = now_sec
        cooldowns = getattr(self, "_boundary_lock_cooldowns", None)
        if cooldowns is None:
            cooldowns = {}
            self._boundary_lock_cooldowns = cooldowns

        now_utc = datetime.now(timezone.utc)
        candidates = []
        if self.current_market and self.finalized_1h_open > 0 and "UP" in self.books and "DOWN" in self.books:
            candidates.append((self.current_market, float(self.finalized_1h_open), "UP", "DOWN", "1h", 3600.0))
        if getattr(self, "market_15m", None) and "UP_15M" in self.books and "DOWN_15M" in self.books:
            open_15m = float(self.market_15m.get("finalized_15m_open", 0.0) or 0.0)
            if open_15m > 0:
                candidates.append((self.market_15m, open_15m, "UP_15M", "DOWN_15M", "15m", 900.0))

        for mkt, open_px, up_key, down_key, horizon, dur_s in candidates:
            m_id = str(mkt.get("market_id") or "")
            if not m_id or (now_sec - cooldowns.get(m_id, 0.0)) < 15.0:
                continue
            secs_left = (mkt["end_dt"] - now_utc).total_seconds()
            if not (12.0 <= secs_left <= 75.0):
                continue
            auth_cl_bl = float(mkt.get("authoritative_chainlink_open", 0.0) or 0.0) if horizon == "15m" else 0.0
            cl_ref_bl = (
                self.get_chainlink_twap_60s(now_sec) if secs_left <= 60.0 else self.get_chainlink_proxy_spot(now_sec)
            ) if horizon == "15m" else 0.0
            if horizon == "15m" and auth_cl_bl > 0.0 and cl_ref_bl > 0.0:
                dist_pct = ((cl_ref_bl - auth_cl_bl) / auth_cl_bl) * 100.0
            else:
                dist_pct = ((self.spot_price - open_px) / open_px) * 100.0
            min_req_dist = 0.08 if horizon == "15m" else 0.12
            if abs(dist_pct) < min_req_dist:
                continue
            if self.asset == "XAU":
                sigma = 0.0012 if horizon == "15m" else 0.0022
            else:
                sigma = (0.0035 if self.asset == "BTC" else 0.0050) if horizon == "15m" else (0.0050 if self.asset == "BTC" else 0.0075)
            tau_frac = max(0.001, secs_left / dur_s)
            signed_z = (dist_pct / 100.0) / max(sigma * math.sqrt(tau_frac), 1e-6)
            if abs(signed_z) < 3.0:
                continue

            win_side = "UP" if dist_pct > 0 else "DOWN"
            win_book = self.books[up_key if win_side == "UP" else down_key]
            if not win_book.asks or not win_book.bids:
                continue
            best_ask = min(win_book.asks.keys())
            if not (0.62 <= best_ask <= 0.94):
                continue
            fee_meta = dict(mkt.get("fee_metadata", {}))
            fee_rate = float(fee_meta.get("fee_rate_market", self.fee_rate_market) or 0.07)
            fee_per_share = fee_rate * best_ask * (1.0 - best_ask)
            net_edge = (1.0 - best_ask) - fee_per_share
            if net_edge < 0.025:
                continue

            cooldowns[m_id] = now_sec
            up_m = self.books[up_key].get_metrics(obs_ts=now_sec, fee_rate=fee_rate)
            down_m = self.books[down_key].get_metrics(obs_ts=now_sec, fee_rate=fee_rate)
            up_m["token_id"] = mkt["tokens"].get("UP")
            down_m["token_id"] = mkt["tokens"].get("DOWN")
            shock_dir = "BUY" if win_side == "UP" else "SELL"
            shock_id = f"BOUNDARY_{m_id}_{now_sec:.6f}"
            cross_fields = self._read_cross_asset_fields(now_sec, signed_z, shock_dir) if hasattr(self, "_read_cross_asset_fields") else {}
            trig = {
                "shock_id": shock_id,
                "event_id": shock_id,
                "timestamp": datetime.fromtimestamp(now_sec, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                "t0_unix": now_sec,
                "t0_mono_ns": time.monotonic_ns(),
                "t0_definition": "boundary_lock_scanner",
                "shock_source": "BOUNDARY_LOCK",
                "regime_override": "REGIME_D_BOUNDARY_LOCK",
                "asset": self.asset,
                "horizon": horizon,
                "candle_interval": horizon,
                "series_slug": mkt.get("series_slug", self.series_slug),
                "slug": mkt.get("slug", ""),
                "market_id": m_id,
                "condition_id": mkt.get("condition_id", ""),
                "title": mkt.get("title", ""),
                "seconds_to_expiry": round(secs_left, 1),
                "expiry_ts": float(mkt.get("candle_close_ts") or (now_sec + secs_left)),
                "candle_expiry_ts": float(mkt.get("candle_close_ts") or (now_sec + secs_left)),
                "candle_open_ts": int(mkt.get("candle_open_ts") or (int(mkt["end_dt"].timestamp()) - int(dur_s))),
                "candle_sigma": sigma,
                "shock_volume_100ms": 2_000_000.0,
                "is_40ms_fast_track": True,
                "shock_direction": shock_dir,
                "btc_shock_direction": shock_dir if self.asset == "BTC" else cross_fields.get("btc_shock_direction", shock_dir),
                "z_val": round(abs(signed_z), 4),
                "z_score": round(signed_z, 4),
                "z_btc": round(signed_z, 4) if self.asset == "BTC" else cross_fields.get("z_btc", round(signed_z, 4)),
                "z_eth": round(signed_z, 4) if self.asset == "ETH" else None,
                "p_model": 0.985,
                "shock_ofi": 0.90 if win_side == "UP" else -0.90,
                "trigger_price": self.spot_price,
                "spot_at_t0": self.spot_price,
                "futures_at_t0": self.futures_price or self.spot_price,
                "basis_signed_bps_t0": round(self.basis_bps, 2),
                "basis_abs_bps_t0": round(abs(self.basis_bps), 2),
                "delta_basis_100ms": max(0.0, self.get_delta_basis_100ms()) if win_side == "UP" else min(0.0, self.get_delta_basis_100ms()),
                "coinbase_spot": self.get_coinbase_spot(now_sec),
                "chainlink_proxy_spot": self.get_chainlink_proxy_spot(now_sec),
                "chainlink_twap_60s": self.get_chainlink_twap_60s(now_sec),
                "chainlink_basis_anchored": self.is_chainlink_basis_anchored(now_sec),
                "resolution_source": mkt.get("resolution_source", ""),
                "authoritative_chainlink_open": mkt.get("authoritative_chainlink_open") if horizon == "15m" else None,
                "venue_divergence_bps": self.get_venue_divergence_bps(now_sec),
                "coinbase_move_bps_2s": self.get_coinbase_move_bps(2.0, now_sec),
                "finalized_1h_open": open_px,
                "candle_open_spot": open_px,
                "candle_distance_pct": round(dist_pct, 4),
                "fee_metadata": fee_meta,
                "pre_shock_features_t0": {"UP": up_m, "DOWN": down_m},
            }
            try:
                _, line_bl = _dispatch_trigger_fast(TRIGGER_FILE, trig)
                if line_bl:
                    _persist_trigger_nonblocking(TRIGGER_FILE, line_bl)
                logger.info(
                    f"[BOUNDARY LOCK TRIGGER] {self.asset} ({horizon}) {win_side} | TTE={secs_left:.1f}s | "
                    f"z={signed_z:+.2f} | dist={dist_pct:+.2f}% | BestAsk=${best_ask:.3f} | NetEdge=+{net_edge*100:.2f}c"
                )
            except Exception as e:
                logger.debug(f"Boundary lock emit error: {e}")

    def compute_leadlag_cross_correlation(self, spot_trades=None, futures_trades=None):
        """
        Pre-registered Lead/Lag cross-correlation estimation:
          Estimates Corr(epsilon_F(t), epsilon_S(t + Delta)) over Delta in CORRELATION_LAGS_MS
          using flow innovations (Point 2: do not perform primary lead/lag on raw levels).

        `spot_trades` / `futures_trades` are optional list snapshots taken on the event-loop thread
        (the live deques are mutated by WS coroutines, so iterating them from a worker thread can
        raise "deque mutated during iteration"). Defaults to the live deques for backward compatibility.
        """
        if spot_trades is None:
            spot_trades = self.spot_trades
        if futures_trades is None:
            futures_trades = self.futures_trades
        if len(spot_trades) < 200 or len(futures_trades) < 200:
            return

        now_ns = time.monotonic_ns()
        window_ns = 300_000_000_000  # 5-minute rolling analysis window
        t_start_ns = now_ns - window_ns

        # Bin signed order flow into 25ms time buckets
        bucket_size_ns = 25_000_000
        num_buckets = int(window_ns // bucket_size_ns)
        spot_bins = np.zeros(num_buckets, dtype=np.float64)
        fut_bins = np.zeros(num_buckets, dtype=np.float64)

        for t_mono, _, _, ntl, buyer, _ in spot_trades:
            if t_mono >= t_start_ns:
                idx = min(int((t_mono - t_start_ns) // bucket_size_ns), num_buckets - 1)
                spot_bins[idx] += (ntl if buyer else -ntl)

        for t_mono, _, _, ntl, buyer, _ in futures_trades:
            if t_mono >= t_start_ns:
                idx = min(int((t_mono - t_start_ns) // bucket_size_ns), num_buckets - 1)
                fut_bins[idx] += (ntl if buyer else -ntl)

        # De-autocorrelate: compute first-difference flow innovations epsilon_t = flow_t - flow_{t-1}
        spot_innovations = np.diff(spot_bins)
        fut_innovations = np.diff(fut_bins)

        corrs = {}
        for lag_ms in CORRELATION_LAGS_MS:
            shift_buckets = int(lag_ms * 1_000_000 / bucket_size_ns)
            if shift_buckets == 0:
                s = spot_innovations
                f = fut_innovations
            elif shift_buckets > 0:
                f = fut_innovations[:-shift_buckets]
                s = spot_innovations[shift_buckets:]
            else:
                shift = abs(shift_buckets)
                f = fut_innovations[shift:]
                s = spot_innovations[:-shift]

            if len(s) > 10 and np.std(s) > 1e-6 and np.std(f) > 1e-6:
                corr_val = float(np.corrcoef(f, s)[0, 1])
                corrs[str(lag_ms)] = round(corr_val, 4)
            else:
                corrs[str(lag_ms)] = 0.0

        max_lag = max(corrs.items(), key=lambda x: x[1]) if corrs else ("0", 0.0)

        record = {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "timestamp_unix": time.time(),
            "market_id": self.current_market["market_id"] if self.current_market else "none",
            "correlation_grid_lags_ms": corrs,
            "peak_correlation_lag_ms": int(max_lag[0]),
            "peak_correlation_val": max_lag[1],
            "metric_evaluated": "flow_innovations_cross_correlation (diff(signed_dollar_flow_25ms))",
            "telemetry_classification": "illustrative live telemetry, not evidence of persistent lead/lag",
            "null_hypothesis": "H0: no stable lead/lag structure across pre-registered grid",
            "clock_metadata": {
                "calibrated_offset_ms": self.clock_offset_ms,
                "clock_uncertainty_ms": self.clock_uncertainty_ms,
                "resolution_caveat": "Lags <= 50ms are within RTT uncertainty (+/-21.6ms) and must be evaluated strictly under pooled bootstrap bands."
            }
        }

        _atomic_append_jsonl(self.correlations_file, _dumps_compact(record), broadcast_ipc=False)

        logger.info(f"[LEAD/LAG INNOVATION TELEMETRY] Peak Lag: {max_lag[0]}ms (r={max_lag[1]:+.3f}) | Status: Illustrative telemetry (H0: no stable lead/lag)")

    async def telemetry_logger_loop(self):
        """Periodic 10s baseline telemetry logger, cross-correlation estimator, and rollover manager."""
        while self.running:
            try:
                now = datetime.now(timezone.utc)
                now_mono_disc = time.time()
                disc_backoff = self.__dict__.setdefault("_empty_discovery_backoff_ts", {})
                if not self.current_market or (self.current_market["end_dt"] - now).total_seconds() <= 0:
                    expired_market = self.current_market
                    if expired_market and not self.riskless_bus_only:
                        # Ground truth verification of finalized candle
                        asyncio.create_task(self.verify_and_log_resolution(expired_market))

                    market = getattr(self, "_cached_next_market", None)
                    if not market or (expired_market and market.get("market_id") == expired_market.get("market_id")):
                        if expired_market or (now_mono_disc - float(disc_backoff.get("1h") or 0.0)) >= 30.0:
                            market = await self.discover_nearest_1h_market()
                            if market is None:
                                disc_backoff["1h"] = now_mono_disc
                            else:
                                disc_backoff.pop("1h", None)
                    self._cached_next_market = None

                    if market:
                        self.current_market = market
                        open_px, _ = await self.fetch_finalized_binance_candle(market["candle_open_ts"])
                        self.twap_60s_1h_open = await self.fetch_binance_60s_twap_open(market["candle_open_ts"])
                        self.chainlink_1h_open = (
                            await self.fetch_polygon_chainlink_spot()
                            if abs(time.time() - float(market["candle_open_ts"])) <= 35.0
                            else 0.0
                        )
                        self._open_1h_provisional = False
                        if open_px <= 0.0 and self.spot_price > 0.0:
                            open_px = self.spot_price
                            self._open_1h_provisional = True
                        self.finalized_1h_open = open_px
                        logger.info(
                            f"[ACTIVE 1H LOADED: {self.asset}] {market['title']} (ID={market['market_id']}, End={market['end_date_iso']}, "
                            f"UP={market['tokens']['UP']}, DOWN={market['tokens']['DOWN']}, Open=${self.finalized_1h_open:,.2f}, Fee={self.fee_rate_market*100:.1f}%)"
                        )
                    elif self.current_market is not None:
                        logger.info(
                            f"[*] [{self.asset}] 1H market {self.current_market.get('market_id')} expired and no active 1H "
                            f"market within 2h window; clearing 1H slot while keeping 5m/15m/4h TWAP feeds live."
                        )
                        self.current_market = None
                        self.finalized_1h_open = 0.0
                        self.books.pop("UP", None)
                        self.books.pop("DOWN", None)

                # Pillar 5B: Discover, refresh, and lock Chainlink opens for 5m, 15m, and 4h TWAP markets
                for hz, attr_n in (("5m", "market_5m"), ("15m", "market_15m"), ("4h", "market_4h")):
                    mh_cur = getattr(self, attr_n, None)
                    if not mh_cur or (mh_cur["end_dt"] - now).total_seconds() <= 0:
                        expired_hz = bool(mh_cur and (mh_cur["end_dt"] - now).total_seconds() <= 0)
                        if expired_hz and not self.riskless_bus_only:
                            asyncio.create_task(self.verify_and_log_resolution(mh_cur))
                        if not expired_hz and (now_mono_disc - float(disc_backoff.get(hz) or 0.0)) < 30.0:
                            continue
                        try:
                            mh_new = await self.discover_nearest_twap_market(hz)
                            if mh_new:
                                disc_backoff.pop(hz, None)
                                prev_id = mh_cur.get("market_id") if mh_cur else None
                                setattr(self, attr_n, mh_new)
                                mh_cur = mh_new
                                if mh_new.get("market_id") != prev_id:
                                    logger.info(
                                        f"[ACTIVE {hz.upper()} PRODUCT LOADED: {self.asset}] {mh_new['title']} "
                                        f"(ID: {mh_new['market_id']}, Open: ${mh_new.get('finalized_open', 0.0):,.4f})"
                                    )
                                    self._reconnect_clob = True
                            else:
                                disc_backoff[hz] = now_mono_disc + (3570.0 if (self.futures_only_ref and hz == "5m") else 0.0)
                        except Exception as e:
                            logger.debug(f"{hz} discovery cycle note: {e}")

                if self.current_market and (self.finalized_1h_open <= 0.0 or getattr(self, "_open_1h_provisional", False)):
                    open_px, _ = await self.fetch_finalized_binance_candle(self.current_market["candle_open_ts"])
                    if open_px > 0.0:
                        self.finalized_1h_open = open_px
                        self._open_1h_provisional = False
                        if float(getattr(self, "twap_60s_1h_open", 0.0) or 0.0) <= 0.0:
                            self.twap_60s_1h_open = await self.fetch_binance_60s_twap_open(self.current_market["candle_open_ts"])
                        logger.info(f"[{self.asset} FINALIZED OPEN RECOVERED] Binance Spot 1H Open: ${self.finalized_1h_open:,.2f}")

                now_ts_int = int(datetime.now(timezone.utc).timestamp())
                for hz, attr_n, dur_s in (("5m", "market_5m", 300), ("15m", "market_15m", 900), ("4h", "market_4h", 14400)):
                    mh = getattr(self, attr_n, None)
                    if not mh:
                        continue
                    open_ts_h = int(mh.get("candle_open_ts", 0))
                    if now_ts_int < open_ts_h:
                        continue
                    if float(mh.get("finalized_open") or mh.get("finalized_15m_open") or 0.0) <= 0.0 or mh.get("_provisional_open", False):
                        open_h_px, _ = await self.fetch_finalized_binance_candle(open_ts_h, interval=hz)
                        if open_h_px > 0.0:
                            mh["finalized_open"] = open_h_px
                            mh["finalized_15m_open"] = open_h_px
                            mh["_provisional_open"] = False
                        elif float(mh.get("finalized_open") or 0.0) <= 0.0 and self.spot_price > 0.0:
                            mh["finalized_open"] = self.spot_price
                            mh["finalized_15m_open"] = self.spot_price
                            mh["_provisional_open"] = True
                    if float(mh.get("twap_60s_open") or 0.0) <= 0.0:
                        twap_h_px = await self.fetch_binance_60s_twap_open(open_ts_h)
                        if twap_h_px > 0.0:
                            mh["twap_60s_open"] = twap_h_px
                    if float(mh.get("authoritative_chainlink_open") or 0.0) <= 0.0:
                        close_ts_h = int(mh.get("candle_close_ts", open_ts_h + dur_s))
                        if (now_ts_int - float(mh.get("_last_auth_open_try", 0.0))) >= 5.0:
                            mh["_last_auth_open_try"] = float(now_ts_int)
                            auth_px = await self.fetch_authoritative_chainlink_open(open_ts_h, close_ts_h, horizon=hz)
                            if auth_px > 0.0:
                                mh["authoritative_chainlink_open"] = auth_px
                                mh["chainlink_open_spot"] = auth_px
                                logger.info(f"[{self.asset} {hz.upper()} AUTHORITATIVE CHAINLINK OPEN LOCKED] Polymarket openPrice: ${auth_px:,.6f}")

                now_ts_u = round(now.timestamp(), 3)
                if self.current_market and "UP" in self.books and "DOWN" in self.books:
                    secs_left = (self.current_market["end_dt"] - now).total_seconds()

                    # Upgrade 4: Proactive pre-warming at TTE <= 120s: pre-fetch next candle market
                    if 0 < secs_left <= 120.0 and getattr(self, "_prewarmed_market_id", None) != self.current_market["market_id"]:
                        self._prewarmed_market_id = self.current_market["market_id"]
                        logger.info(f"[PREWARM TTE={secs_left:.0f}s] Pre-fetching next 1H market from Gamma API to eliminate :00 open delay...")
                        try:
                            prewarmed = await self.discover_nearest_1h_market()
                            if prewarmed and prewarmed["market_id"] != self.current_market["market_id"]:
                                self._cached_next_market = prewarmed
                                logger.info(f"[PREWARM READY] Next market pre-cached: {prewarmed['title']} ({prewarmed['market_id']}).")
                        except Exception as e:
                            logger.debug(f"Prewarm error: {e}")

                    should_emit_1h_status = (
                        not self.riskless_bus_only
                        or (now_ts_u - float(self.__dict__.get("_last_bus_info_log_ts") or 0.0)) >= 60.0
                    )
                    if should_emit_1h_status:
                        self.__dict__["_last_bus_info_log_ts"] = now_ts_u
                        up_metrics = self.books["UP"].get_metrics(fee_rate=self.fee_rate_market, compact=True)
                        down_metrics = self.books["DOWN"].get_metrics(fee_rate=self.fee_rate_market, compact=True)
                        dist_pct = ((self.spot_price - self.finalized_1h_open) / self.finalized_1h_open * 100.0) if self.finalized_1h_open > 0 else 0.0

                        delta_basis_100ms = 0.0 if self.riskless_bus_only else self.get_delta_basis_100ms()
                        bbo_1h = (
                            self.current_market["market_id"],
                            up_metrics["best_bid"],
                            up_metrics["best_ask"],
                            down_metrics["best_bid"],
                            down_metrics["best_ask"],
                        )
                        prev_1h = self._last_telem_bbo_by_hz.get("1h")
                        if not self.riskless_bus_only and (
                            prev_1h is None
                            or prev_1h[1] != bbo_1h
                            or secs_left <= 900.0
                            or (now_ts_u - prev_1h[0]) >= 19.0
                        ):
                            self._last_telem_bbo_by_hz["1h"] = (now_ts_u, bbo_1h)
                            record = {
                                "timestamp": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
                                "timestamp_unix": now_ts_u,
                                "asset": self.asset,
                                "market_id": self.current_market["market_id"],
                                "title": self.current_market["title"],
                                "seconds_to_expiry": round(secs_left, 1),
                                "binance_spot": self.spot_price,
                                "binance_futures": self.futures_price,
                                "basis_signed_usd": round(self.basis_usd, 2),
                                "basis_signed_bps": round(self.basis_bps, 2),
                                "basis_abs_bps": round(abs(self.basis_bps), 2),
                                "delta_basis_100ms": delta_basis_100ms,
                                "binance_1h_open": self.finalized_1h_open,
                                "candle_distance_pct": round(dist_pct, 4),
                                "clock_metadata": {
                                    "clock_offset_ms": round(self.clock_offset_ms, 2),
                                    "clock_uncertainty_ms": round(self.clock_uncertainty_ms, 2),
                                },
                                "fee_metadata": {"fee_rate_market": self.fee_rate_market},
                                "UP": up_metrics,
                                "DOWN": down_metrics,
                            }
                            await asyncio.to_thread(
                                _batched_append_jsonl, self.telemetry_file, _dumps_compact(record)
                            )

                        logger.info(
                            f"[1H TELEMETRY: {self.asset}] {self.current_market['title'][:32]} | Tau: {secs_left/60.0:.1f}m ({secs_left:.0f}s) | "
                            f"UP ask={up_metrics['best_ask']:.3f} (mid={up_metrics['q_mid']:.3f}, hurdle={up_metrics['executable_hurdle']:.4f}) | "
                            f"Spot=${self.spot_price:,.1f} | Fut=${self.futures_price:,.1f} | Basis={self.basis_bps:+.1f}bp | dist={dist_pct:+.2f}%"
                        )

                cb_now = self.get_coinbase_spot(now_ts_u)
                cl_now = self.get_chainlink_proxy_spot(now_ts_u)
                for hz, attr_n, up_k, dn_k, out_f in (() if self.riskless_bus_only else (
                    ("5m", "market_5m", "UP_5M", "DOWN_5M", self.telemetry_5m_file),
                    ("15m", "market_15m", "UP_15M", "DOWN_15M", self.telemetry_15m_file),
                    ("4h", "market_4h", "UP_4H", "DOWN_4H", self.telemetry_4h_file),
                )):
                    mh = getattr(self, attr_n, None)
                    if mh and up_k in self.books and dn_k in self.books:
                        secs_h = (mh["end_dt"] - now).total_seconds()
                        if secs_h > 0:
                            f_h = float(mh.get("fee_metadata", {}).get("fee_rate_market", 0.07) or 0.07)
                            uph_m = self.books[up_k].get_metrics(fee_rate=f_h, compact=True)
                            dnh_m = self.books[dn_k].get_metrics(fee_rate=f_h, compact=True)
                            bbo_h = (
                                mh["market_id"],
                                uph_m["best_bid"],
                                uph_m["best_ask"],
                                dnh_m["best_bid"],
                                dnh_m["best_ask"],
                            )
                            prev_h = self._last_telem_bbo_by_hz.get(hz)
                            if hz == "4h" and secs_h > 1800.0 and prev_h is not None and prev_h[1] == bbo_h and (now_ts_u - prev_h[0]) < 58.0:
                                continue
                            if hz == "15m" and secs_h > 360.0 and prev_h is not None and prev_h[1] == bbo_h and (now_ts_u - prev_h[0]) < 28.0:
                                continue
                            self._last_telem_bbo_by_hz[hz] = (now_ts_u, bbo_h)
                            open_h = float(mh.get("finalized_open") or mh.get("finalized_15m_open") or 0.0)
                            auth_cl_h = mh.get("authoritative_chainlink_open")
                            usd_ref_h = cl_now if cl_now > 0 else cb_now
                            dist_h = ((self.spot_price - open_h) / open_h * 100.0) if open_h > 0 else 0.0
                            cl_dist_h = (
                                round(((usd_ref_h - float(auth_cl_h)) / float(auth_cl_h)) * 100.0, 4)
                                if auth_cl_h and float(auth_cl_h) > 0 and usd_ref_h > 0
                                else None
                            )
                            rec_h: Dict[str, Any] = {
                                "timestamp": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
                                "timestamp_unix": now_ts_u,
                                "asset": self.asset,
                                "horizon": hz,
                                "market_id": mh["market_id"],
                                "title": mh["title"],
                                "seconds_to_expiry": round(secs_h, 1),
                                "binance_spot": self.spot_price,
                                "binance_futures": self.futures_price,
                                "coinbase_usd_spot": round(cb_now, 6) if cb_now > 0 else 0.0,
                                "chainlink_proxy_usd_spot": round(cl_now, 6) if cl_now > 0 else 0.0,
                                "binance_open": open_h,
                                "candle_distance_pct": round(dist_h, 4),
                                "fee_metadata": {"fee_rate_market": f_h},
                                "UP": uph_m,
                                "DOWN": dnh_m,
                            }
                            if hz == "15m":
                                rec_h["binance_15m_open"] = open_h
                                if self.asset == "XAU":
                                    rec_h["binance_xau_usdt"] = self.futures_price or self.spot_price
                                    rec_h["coinbase_usdt_usd"] = round(cb_now, 6) if 0.980 <= cb_now <= 1.020 else 1.0
                            twap_h = mh.get("twap_60s_open")
                            if twap_h is not None:
                                rec_h["twap_60s_open"] = twap_h
                            if auth_cl_h is not None:
                                rec_h["authoritative_chainlink_open"] = auth_cl_h
                            if cl_dist_h is not None:
                                rec_h["chainlink_usd_distance_pct"] = cl_dist_h
                            await asyncio.to_thread(
                                _batched_append_jsonl, out_f, _dumps_compact(rec_h)
                            )

                if not self.riskless_bus_only and _JSONL_BATCH_BUFFERS:
                    await asyncio.to_thread(flush_jsonl_batches)

                # Periodic 60s cross-correlation estimation on flow innovations (offloaded from WS event loop)
                if not self.riskless_bus_only and time.time() - self.last_cross_corr_ts > 60.0:
                    self.last_cross_corr_ts = time.time()
                    # Snapshot deques on the loop thread (WS coroutines mutate them concurrently)
                    spot_snap = list(self.spot_trades)
                    fut_snap = list(self.futures_trades)
                    await asyncio.to_thread(self.compute_leadlag_cross_correlation, spot_snap, fut_snap)

                # Periodic 30s recorder memory & book-depth maintenance (`F-01`)
                now_mem_chk = time.time()
                _evict_iv = 30.0 if self.riskless_bus_only else 120.0
                if (now_mem_chk - float(self.__dict__.get("_last_recorder_mem_evict_ts") or 0.0)) >= _evict_iv:
                    self.__dict__["_last_recorder_mem_evict_ts"] = now_mem_chk
                    self._evict_recorder_memory(now_ts=now_mem_chk, trim_heap=(self.asset == "BTC"))

                # Periodic clock synchronization (900s for non-BTC co-assets in riskless_bus_only)
                clock_sync_iv = 900.0 if (self.riskless_bus_only and self.asset != "BTC") else 300.0
                if now_mem_chk - self.last_clock_sync_ts > clock_sync_iv:
                    asyncio.create_task(self.calibrate_binance_clock_offset())

                # Heartbeat fast-tick refresh during quiet / off-window periods ONLY when upstream feeds are genuinely alive.
                if (now_mem_chk - float(getattr(self, "_last_fast_tick_write", 0.0) or 0.0)) >= 9.0 and self._is_fast_tick_upstream_alive(now_mem_chk):
                    self._maybe_write_fast_tick()

                await asyncio.sleep(10.0)
            except Exception as e:
                logger.error(f"Error in telemetry loop: {e}", exc_info=True)
                await asyncio.sleep(10.0)

    def _is_fast_tick_upstream_alive(self, now_ts: float) -> bool:
        """
        PCL-189 (`P0-1`): Verifies actual upstream WS liveness (`<= 25s`) before refreshing
        `/dev/shm/pm_fast_tick_{asset}.json` via heartbeat so frozen/dead Binance or CLOB sockets
        can NEVER stamp fresh `timestamp_unix` / `st_mtime` and mask a hung feed from Harvester or PAAMonitor.
        """
        spot_rx_ts = float(getattr(self, "last_spot_ws_rx_ts", 0.0) or getattr(self, "spot_price_ts", 0.0) or 0.0)
        ref_fresh = bool(
            (float(getattr(self, "spot_price", 0.0) or 0.0) > 0.0 and spot_rx_ts > 0.0 and (now_ts - spot_rx_ts) <= 25.0)
            or (self._get_live_cl_spot(now_ts) is not None)
        )
        if not ref_fresh:
            return False
        has_books = bool(getattr(self, "books", None))
        if has_books:
            clob_rx_ts = float(getattr(self, "last_clob_ws_msg_ts", 0.0) or 0.0)
            newest_bk_ts = max(
                (float(getattr(b_v, "last_book_update_ts", 0.0) or 0.0) for b_v in self.books.values()),
                default=0.0,
            )
            clob_fresh = bool(
                getattr(self, "clob_ws_connected", False)
                and clob_rx_ts > 0.0
                and (now_ts - clob_rx_ts) <= 25.0
                and (newest_bk_ts <= 0.0 or (now_ts - newest_bk_ts) <= 45.0)
            )
            if not clob_fresh:
                return False
        return True

    async def _fast_tick_heartbeat_loop(self) -> None:
        """
        PCL-189: Independent 2.0s SHM fast-tick heartbeat across BTC + all co-assets so
        `/dev/shm/pm_fast_tick_{asset}.json` never exceeds Harvester's 15s `STALE_RECORDER_FEED`
        cliff or PAAMonitor's 30s restart cliff while `telemetry_logger_loop` awaits sequential
        Gamma/Chainlink HTTP candle rollovers. Strictly fail-closed on dead/stale upstream WS feeds.
        """
        if not getattr(self, "_fast_tick_enabled", False):
            return
        while getattr(self, "running", True):
            try:
                _now_ft = time.time()
                if (
                    (_now_ft - float(getattr(self, "_last_fast_tick_write", 0.0) or 0.0)) >= 4.0
                    and self._is_fast_tick_upstream_alive(_now_ft)
                ):
                    self._maybe_write_fast_tick(force=True)
            except Exception as exc_ft:
                logger.debug(f"Fast-tick SHM heartbeat note ({self.asset}): {exc_ft}")
            await asyncio.sleep(2.0)

    async def _btc_lead_heartbeat_loop(self):
        """BTC recorder only: keeps /dev/shm/pm_lead_state_BTC.json fresh across quiet orderflow windows."""
        if self.asset != "BTC" or not getattr(self, "_fast_tick_enabled", False):
            return
        bus_only = bool(getattr(self, "riskless_bus_only", False))
        hb_thresh = 1.80 if bus_only else 0.45
        hb_sleep = 2.00 if bus_only else 0.50
        _last_gov_reload_ts = 0.0
        while getattr(self, "running", True):
            try:
                _now_hb = time.time()
                if (_now_hb - _last_gov_reload_ts) >= 30.0:
                    _last_gov_reload_ts = _now_hb
                    try:
                        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _GGM_REC
                        _GGM_REC.maybe_reload()
                    except Exception:
                        pass
                if (_now_hb - float(getattr(self, "_last_lead_state_write", 0.0) or 0.0)) >= hb_thresh:
                    self._publish_btc_lead_state(0.0, 0.0, None, "FLAT", 0.0)
            except Exception as exc_hb:
                logger.debug(f"BTC lead heartbeat note: {exc_hb}")
            await asyncio.sleep(hb_sleep)

    async def run(self):
        logger.info(
            f"[RECORDER v2.8 {self.asset}] {self.binance_symbol} | Shock=${self.shock_threshold_usd:,.0f} | "
            f"Mode={'RISKLESS_SHM_BUS_ONLY' if self.riskless_bus_only else 'FULL_TELEMETRY'}"
        )

        self._pid_lock_fh = open(self.pid_file, "w")
        if os.name != "nt":
            try:
                import fcntl
                fcntl.flock(self._pid_lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                self._pid_lock_fh.close()
                raise RuntimeError(f"Another {self.asset} recorder already holds exclusive lock on {self.pid_file}")
        self._pid_lock_fh.write(str(os.getpid()))
        self._pid_lock_fh.flush()

        # Initial clock offset calibration + shared PolyBolt V2 / RTDS 1Hz Chainlink stream
        if _ensure_shared_cl_stream is not None:
            self.chainlink_stream = _ensure_shared_cl_stream()
        await self.calibrate_binance_clock_offset()

        _run_tasks = [
            self.stream_binance_spot(),
            self.stream_polymarket_clob(),
            self.telemetry_logger_loop(),
            self._coinbase_stream_worker(),
            self._fast_tick_heartbeat_loop(),
            self._btc_lead_heartbeat_loop(),
        ]
        if not self.riskless_bus_only or self.futures_only_ref:
            _run_tasks.append(self.stream_binance_futures())
        await asyncio.gather(*_run_tasks)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Polymarket Dual Feed 1H Telemetry Recorder")
    parser.add_argument(
        "--asset",
        choices=list(ASSET_CONFIGS.keys()),
        default="BTC",
        help=f"Asset to record ({', '.join(ASSET_CONFIGS.keys())}, default: BTC)",
    )
    parser.add_argument("--shock-threshold", type=float, default=None, help="Volume shock threshold in USD over 100ms")
    parser.add_argument("--co-assets", type=str, default="", help="Comma-separated co-resident assets sharing this uvloop process")
    parser.add_argument("--riskless-bus-only", action="store_true", help="Lean /dev/shm fast-tick bus only (no shock/JSONL disk telemetry)")
    args = parser.parse_args()

    setup_logging(args.asset)
    os.environ.setdefault("UV_USE_IO_URING", "0")
    try:
        import faulthandler; faulthandler.enable(all_threads=True)
    except Exception:
        pass
    if os.name != "nt":
        try:
            import uvloop
            uvloop.install()
        except Exception:
            pass
    co_syms = [s.strip().upper() for s in str(args.co_assets or "").split(",") if s.strip() and s.strip().upper() in ASSET_CONFIGS and s.strip().upper() != args.asset]
    recorders = [
        PolymarketDualFeed1HRecorder(asset=args.asset, shock_threshold=args.shock_threshold, riskless_bus_only=args.riskless_bus_only)
    ] + [
        PolymarketDualFeed1HRecorder(asset=sym, riskless_bus_only=args.riskless_bus_only) for sym in co_syms
    ]

    async def _run_multi_recorders() -> None:
        cleanup_orphaned_shm_fast_ticks([r.asset for r in recorders])
        await asyncio.gather(*(r.run() for r in recorders))

    try:
        asyncio.run(_run_multi_recorders())
    except KeyboardInterrupt:
        for r in recorders:
            r.running = False
        logger.info("Stopped by user.")
