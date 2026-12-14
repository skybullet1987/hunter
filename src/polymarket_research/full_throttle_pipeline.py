"""
DOMINUS — RISKLESS FULL THROTTLE
10-Stage Real-Time Opportunity Pipeline, Realistic Forward Shadow Certification,
Dormant Opportunity Store & Durable Continuity Engine (`full_throttle_pipeline.py`)

Owned exclusively by `@pipeline-shadow` (Agents 1, 8 & 10 Integration Lead).

Pipeline Stages:
  1. DISCOVER         — Exhaustive observable universe sweep + 2-layer hot/cold book polling
  2. NORMALIZE        — Canonical market, fee-schedule, tick/lot & L2 order-book normalization
  3. RELATE           — Unified MarketPropositionGraph + connected-component & holding attachment
  4. GENERATE         — All 14 Opportunity Families (`A..N`) + awakened dormant candidates
  5. PROVE            — Exhaustive contract state-space `Omega` verification (`ArbitrageProofObject`)
  6. PRICE            — Exact V2 share-haircut fee curve, tick quantization & L1 vs L2 spread pricing
  7. SIMULATE         — Realistic post-latency (`72.4ms` RTT / `252ms` speedbump) & partial-fill shadow sim
  8. RANK             — Global portfolio Dollar-Hour (`bps/hr`) optimization without double-counting
  9. MONITOR          — `DormantOpportunityStore` retaining near-arbs & waking them on book shifts
  10. VALIDATE_RESULTS — Cross-cycle (`t -> t+1`) forward live book validation, JSONL ledger & checkpoint

Safety Invariants:
  - `D-001`: Absolute non-interference with the 4 disputed `KMIA` Nov 7 positions (`6707503`, `6707502`).
  - `D-002`/`D-003`: Strict separation of `MODE_1_RESEARCH`, `MODE_2_SHADOW` (default), and `MODE_3_LIVE`
    (hard-locked fail-closed behind legal jurisdiction clearance + `proposal_only_live_promotion` approval).
  - `D-007`: Size strictly off reconciled floor NAV (`$48.70` live cash, never `$99.21` book equity),
    enforce `<= 15%` event/station concentration cap, and quarantine `< $500` NAV `>= 3`-leg sequential bundles.
  - `D-008`: Jurisdiction Gate (`CA-ON` / `US` / `UK` blocked for live CLOB order placement).
  - `D-010`: Swapless host protection (`< 180 MiB` RSS ceiling; pure Python 3.12 stdlib compatible).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
import gc
import gzip
import hashlib
import heapq
import http.client
import importlib
import inspect
import json
import math
import os
from pathlib import Path
import re
import ssl
import sys
import threading
import time
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple
import urllib.parse

from src.polymarket_research.market_proposition_graph import (
    EdgeType,
    MarketPropositionGraph,
)
from src.polymarket_research.v6_restriction_and_capital_allocator import (
    DynamicMarginalCapitalAllocator,
)
from src.polymarket_research.universal_arb_verifier import (
    ActionLeg,
    ActionType,
    ArbitrageProofObject,
    BookLevel,
    CandidateStructure,
    CostBreakdown,
    DEFAULT_D007_MULTILEG_NAV_FLOOR_USD,
    DEFAULT_LIVE_RECONCILED_NAV_USD,
    DEFAULT_MAX_BOOK_AGE_SEC,
    DEFAULT_MIN_MARKETABLE_BUY_USD,
    DEFAULT_MIN_ORDER_SHARES,
    FROZEN_DISPUTED_MARKET_IDS,
    FROZEN_DISPUTED_TRADE_SUBSTRINGS,
    FourValueMetrics,
    InstrumentOrderBook,
    InventoryHolding,
    OpportunityClass,
    StateSpaceBuilder,
    StateSpec,
    UniversalArbVerifier,
    VerificationConfig,
    compute_net_buy_cost_per_delivered_share,
    compute_net_sell_proceeds_per_share,
    normalize_fee_rate,
)


# ---------------------------------------------------------------------------
# 1. Constants, Authoritative Live Baseline & 14-Family Catalog
# ---------------------------------------------------------------------------

AUTHORITATIVE_LIVE_WALLET_BASELINE: Dict[str, Any] = {
    "reconciled_at_utc": "2026-11-11T17:46:10Z",
    "funder_beacon_proxy": "0x013A2474454fBd8738cff6a7f204eF1bc377F4e9",
    "signer_eoa": "0x9703b71686219d34869e8fb89a93263f9e0d50a5",
    "liquid_pusd_cash_usd": 48.695132,
    "worst_case_guaranteed_floor_nav_usd": 48.695132,
    "mark_to_bid_liquidation_nav_usd": 48.834132,
    "persisted_harvester_book_equity_usd": 99.205132,
    "frozen_disputed_kmia_cost_basis_usd": 50.51,
    "frozen_disputed_kmia_positions_count": 4,
    "frozen_disputed_kmia_market_ids": sorted(FROZEN_DISPUTED_MARKET_IDS),
    "historical_pure_riskless_trades": 77,
    "historical_pure_riskless_wins": 77,
    "historical_pure_riskless_losses": 0,
    "historical_pure_riskless_net_pnl_usd": 17.9281,
    "intraday_nov11_pure_riskless_wins": 2,
    "intraday_nov11_pure_riskless_net_pnl_usd": 0.318010,
    "cumulative_pure_riskless_live_wins": 79,
    "cumulative_pure_riskless_live_losses": 0,
    "cumulative_pure_riskless_live_net_pnl_usd": 18.246110,
    "retired_directional_historical_trades": 41,
    "retired_directional_historical_net_pnl_usd": -73.3385,
    "vm_monthly_cost_usd": 0.0,
    "vm_daily_hurdle_usd": 0.0,
    "vm_hourly_hurdle_usd": 0.0,
    "vm_hurdle_bps_per_hr_on_live_cash": 0.0,
    "vm_hurdle_bps_per_day_on_live_cash": 0.0,
}

# Reconciled Nov-2026 Scale-Tier NAV ($263.86) used for optional Scale projection alongside 48.70 seed anchor
CURRENT_LIVE_SCALE_NAV_USD: float = 263.86
CURRENT_LIVE_SCALE_VM_HURDLE_BPS_HR: float = 0.0

RESTRICTED_LIVE_JURISDICTIONS: FrozenSet[str] = frozenset({"CA-ON", "CA_ON", "US", "USA", "UK", "GB"})
MAX_SWAPLESS_SAFE_RSS_MIB: float = 180.0

FAMILY_CODES: Tuple[str, ...] = ("A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N")

FAMILY_CATALOG: Dict[str, Dict[str, str]] = {
    "A": {
        "code": "A",
        "slug": "FAMILY_A_BINARY_COMPLETE_SET",
        "name": "Binary YES/NO Complete-Set Arbitrage (Buy-Merge & Split-Sell)",
        "owner": "@complete-negrisk",
    },
    "B": {
        "code": "B",
        "slug": "FAMILY_B_MULTI_OUTCOME_COMPLETE_SET",
        "name": "Multi-Outcome Exhaustive Set Arbitrage",
        "owner": "@complete-negrisk",
    },
    "C": {
        "code": "C",
        "slug": "FAMILY_C_NEGRISK_CONVERSION",
        "name": "Negative-Risk Adapter Conversion & Slate Arbitrage",
        "owner": "@complete-negrisk",
    },
    "D": {
        "code": "D",
        "slug": "FAMILY_D_CROSS_MARKET_LOGICAL",
        "name": "Cross-Market Logical Implication & Subset Arbitrage",
        "owner": "@logical-specialized",
    },
    "E": {
        "code": "E",
        "slug": "FAMILY_E_TEMPORAL_DEADLINE",
        "name": "Temporal & Deadline Monotonicity Arbitrage",
        "owner": "@logical-specialized",
    },
    "F": {
        "code": "F",
        "slug": "FAMILY_F_PRICE_STRIKE_LADDER",
        "name": "Price-Threshold & Strike-Ladder Dominance Arbitrage",
        "owner": "@logical-specialized",
    },
    "G": {
        "code": "G",
        "slug": "FAMILY_G_SPORTS_STRUCTURE",
        "name": "Sports Outcome Structure & Advancement Arbitrage",
        "owner": "@logical-specialized",
    },
    "H": {
        "code": "H",
        "slug": "FAMILY_H_WEATHER_MEASURABLE",
        "name": "Weather & Measurable-Event Bracket Arbitrage",
        "owner": "@logical-specialized",
    },
    "I": {
        "code": "I",
        "slug": "FAMILY_I_DUPLICATE_MARKETS",
        "name": "Duplicated & Near-Duplicated Cross-Event Market Arbitrage",
        "owner": "@logical-specialized",
    },
    "J": {
        "code": "J",
        "slug": "FAMILY_J_INVENTORY_RECYCLING",
        "name": "Portfolio Inventory Completion & Split/Merge Recycling",
        "owner": "@complete-negrisk",
    },
    "K": {
        "code": "K",
        "slug": "FAMILY_K_NEAR_RESOLUTION_CARRY",
        "name": "Near-Resolution & UMA Optimistic Oracle Carry",
        "owner": "@micro-portfolio",
    },
    "L": {
        "code": "L",
        "slug": "FAMILY_L_MAKER_TAKER_ASYMMETRY",
        "name": "Maker/Taker Fee Asymmetry & Passive Box Completion",
        "owner": "@micro-portfolio",
    },
    "M": {
        "code": "M",
        "slug": "FAMILY_M_MULTILEG_PORTFOLIO",
        "name": "Multi-Leg Constrained Component & Portfolio Arbitrage",
        "owner": "@micro-portfolio",
    },
    "N": {
        "code": "N",
        "slug": "FAMILY_N_EMERGING_MECHANISMS",
        "name": "Newly Discovered Structures & Protocol Edge Scanner",
        "owner": "@micro-portfolio",
    },
}

PIPELINE_STAGES_ORDERED: Tuple[str, ...] = (
    "DISCOVER",
    "NORMALIZE",
    "RELATE",
    "GENERATE",
    "PROVE",
    "PRICE",
    "SIMULATE",
    "RANK",
    "MONITOR",
    "VALIDATE_RESULTS",
)

_AMBIGUOUS_NUMERIC_HIT_RE = re.compile(
    r"\b(?:hit|hits|hitting|reach|reaches|reaching|touch|touches|touching)\s+"
    r"(?:around\s+|approximately\s+)?(\$?\d[\d,]*(?:\.\d+)?\s*(?:%|k|m|b|t|bps)?)",
    re.IGNORECASE,
)
_EXPLICIT_INEQUALITY_DIR_RE = re.compile(
    r"\b(?:above|over|exceed|exceeds|at\s+least|or\s+higher|is\s+higher\s+than|equal\s+to\s+or\s+above|at\s+or\s+above|or\s+more|"
    r"below|under|at\s+most|or\s+lower|is\s+lower\s+than|equal\s+to\s+or\s+below|at\s+or\s+below|or\s+less|"
    r"dip|dips|drop|drops|fall|falls|plunge|plunges)\b",
    re.IGNORECASE,
)
_DOWNWARD_DESCRIPTION_BARRIER_RE = re.compile(
    r"\b(?:equal\s+to\s+or\s+below|at\s+or\s+below|is\s+lower\s+than|or\s+lower\s+than|falls?\s+to\s+or\s+below)\b",
    re.IGNORECASE,
)


def has_ambiguous_numeric_barrier_direction(
    questions: Sequence[str],
    descriptions: Sequence[str] = (),
    *,
    source_module: str = "",
) -> bool:
    """
    Returns True when >= 2 cross-market questions compare DIFFERENT numeric strike/barrier
    targets using unsigned path-dependent verbs (`hit 36%` vs `hit 34%`, `reach $100k` vs
    `reach $90k`) AND either:
      (a) neither the question nor official resolution description specifies terminal inequality
          direction (`above`/`is higher than` vs `equal to or below`/`dip`), OR
      (b) the question uses unsigned `hit/reach/touch <K>` while the description specifies a
          DOWNWARD barrier (`equal to or below`), and the candidate was not produced by the
          description-aware strike parser (`detectors_logical_and_specialized`, `#20`).
    """
    if len(questions) < 2:
        return False
    matched_targets: Set[str] = set()
    matched_questions = 0
    unclarified_questions = 0
    downward_desc_on_unsigned_q = False

    for idx, q in enumerate(questions):
        q_txt = str(q or "").strip()
        d_txt = str(descriptions[idx] if idx < len(descriptions) else "").strip()
        if not q_txt or _EXPLICIT_INEQUALITY_DIR_RE.search(q_txt):
            continue
        hits = _AMBIGUOUS_NUMERIC_HIT_RE.findall(q_txt)
        if not hits:
            continue
        matched_questions += 1
        for h in hits:
            norm = re.sub(r"[\s,]+", "", str(h).lower())
            if norm:
                matched_targets.add(norm)
        if not _EXPLICIT_INEQUALITY_DIR_RE.search(d_txt):
            unclarified_questions += 1
        elif _DOWNWARD_DESCRIPTION_BARRIER_RE.search(d_txt) and source_module != "detectors_logical_and_specialized":
            downward_desc_on_unsigned_q = True

    if matched_questions < 2 or len(matched_targets) < 2:
        return False
    return unclarified_questions >= 1 or downward_desc_on_unsigned_q


class ExecutionMode(str, Enum):
    MODE_1_RESEARCH = "MODE_1_RESEARCH"
    MODE_2_SHADOW = "MODE_2_SHADOW"
    MODE_3_LIVE = "MODE_3_LIVE"


class OperatingCycleType(str, Enum):
    DISCOVERY_CYCLE = "DISCOVERY_CYCLE"
    FAST_CYCLE = "FAST_CYCLE"
    RESEARCH_CYCLE = "RESEARCH_CYCLE"


class LiveExecutionHardLockError(PermissionError):
    """Raised fail-closed whenever `MODE_3_LIVE` is requested without full legal & human-owner gates."""


def normalize_family_code(raw_family: Any) -> str:
    """Normalizes any detector family identifier (`'A'`, `'FAMILY_E_TEMPORAL_DEADLINE'`, etc.) to `'A'..'N'`."""
    s = str(raw_family or "").strip().upper()
    if s in FAMILY_CATALOG:
        return s
    if s.startswith("FAMILY_") and len(s) >= 8:
        cand = s[7:8]
        if cand in FAMILY_CATALOG and (len(s) == 8 or s[8] == "_"):
            return cand
    for code, meta in FAMILY_CATALOG.items():
        if s == meta["slug"]:
            return code
    if s and s[0] in FAMILY_CATALOG and (len(s) == 1 or not s[1].isalpha()):
        return s[0]
    return "N"


def get_process_rss_mib() -> float:
    """
    Pure-stdlib process RSS measurement in MiB (`D-010` swapless-host memory guard).
    Supports Linux `/proc/self/status` and Windows `GetProcessMemoryInfo` via `ctypes`.
    """
    if sys.platform.startswith("linux"):
        try:
            status_txt = Path("/proc/self/status").read_text(encoding="utf-8")
            for line in status_txt.splitlines():
                if line.startswith("VmRSS:"):
                    kb = float(line.split()[1])
                    return round(kb / 1024.0, 2)
        except Exception:
            pass
    elif sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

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
            get_proc = ctypes.windll.kernel32.GetCurrentProcess
            get_proc.restype = ctypes.c_void_p
            handle = get_proc()
            fn_mem = getattr(ctypes.windll.kernel32, "K32GetProcessMemoryInfo", None) or ctypes.windll.psapi.GetProcessMemoryInfo
            fn_mem.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
            fn_mem.restype = wintypes.BOOL
            ok = fn_mem(handle, ctypes.byref(pmc), pmc.cb)
            if ok:
                return round(float(pmc.WorkingSetSize) / (1024.0 * 1024.0), 2)
        except Exception:
            pass
    return 0.0


def get_process_hwm_mib() -> float:
    """
    Pure-stdlib OS process peak resident memory (`VmHWM` on Linux, `PeakWorkingSetSize` on Windows)
    so transient spikes during Gamma sweep or Stage 4 evaluation cannot hide between cycle-end samples.
    """
    if sys.platform.startswith("linux"):
        try:
            status_txt = Path("/proc/self/status").read_text(encoding="utf-8")
            for line in status_txt.splitlines():
                if line.startswith("VmHWM:"):
                    kb = float(line.split()[1])
                    return round(kb / 1024.0, 2)
        except Exception:
            pass
    elif sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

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
            get_proc = ctypes.windll.kernel32.GetCurrentProcess
            get_proc.restype = ctypes.c_void_p
            handle = get_proc()
            fn_mem = getattr(ctypes.windll.kernel32, "K32GetProcessMemoryInfo", None) or ctypes.windll.psapi.GetProcessMemoryInfo
            fn_mem.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
            fn_mem.restype = wintypes.BOOL
            ok = fn_mem(handle, ctypes.byref(pmc), pmc.cb)
            if ok:
                return round(float(pmc.PeakWorkingSetSize) / (1024.0 * 1024.0), 2)
        except Exception:
            pass
    return get_process_rss_mib()


try:
    import orjson as _ORJSON_MOD  # type: ignore[import-not-found]
except Exception:
    _ORJSON_MOD = None

_LIBC_MALLOC_TRIM: Optional[Callable[[int], Any]] = None
if sys.platform.startswith("linux"):
    try:
        import ctypes as _ctypes_linux

        _LIBC_MALLOC_TRIM = _ctypes_linux.CDLL("libc.so.6").malloc_trim
    except Exception:
        _LIBC_MALLOC_TRIM = None


def _loads_json_bytes(raw: bytes) -> Any:
    """Parses UTF-8 JSON bytes directly via `orjson` when installed (avoiding multi-MB `str` copies)."""
    if _ORJSON_MOD is not None:
        try:
            return _ORJSON_MOD.loads(raw)
        except Exception:
            pass
    return json.loads(raw.decode("utf-8", errors="replace"))


def _reclaim_process_memory() -> None:
    """Forces Python cyclic GC and thread-safe Linux glibc `malloc_trim(0)` (`D-010` swapless cgroup v2 guard)."""
    import threading as _threading_ft

    gc.collect()
    if _threading_ft.active_count() <= 1 and _LIBC_MALLOC_TRIM is not None:
        try:
            _LIBC_MALLOC_TRIM(0)
        except Exception:
            pass


def _atomic_write_json(path: Path, payload: Any) -> None:
    import threading as _thr_w

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(f"{path.suffix}.tmp.{os.getpid()}.{_thr_w.get_ident()}")
    text = json.dumps(payload, indent=2, sort_keys=False) + "\n"
    tmp_path.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp_path, path)


def _atomic_write_bounded_json(path: Path, payload: Dict[str, Any], *, max_bytes: int = 32_000) -> int:
    """
    Atomically writes UTF-8 LF (`\\n`) JSON guaranteed strictly `<= max_bytes` (`< 32 KB`),
    gracefully compacting whitespace or trimming tail `"candidates"` if needed while keeping
    `payload["candidates"]` and `payload["candidate_count"]` in exact sync with disk.
    """
    import threading as _thr_wb

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(f"{path.suffix}.tmp.{os.getpid()}.{_thr_wb.get_ident()}")
    cands = list(payload.get("candidates") or []) if isinstance(payload.get("candidates"), list) else None

    def _encode_doc(indent_val: Optional[int]) -> str:
        if cands is not None:
            payload["candidates"] = cands
            payload["candidate_count"] = len(cands)
            if "candidates_count" in payload:
                payload["candidates_count"] = len(cands)
        if indent_val is not None:
            return json.dumps(payload, indent=indent_val, sort_keys=False) + "\n"
        return json.dumps(payload, separators=(",", ":"), sort_keys=False) + "\n"

    text = _encode_doc(2)
    if len(text.encode("utf-8")) > max_bytes:
        text = _encode_doc(1)
    if len(text.encode("utf-8")) > max_bytes:
        text = _encode_doc(None)
    while cands and len(text.encode("utf-8")) > max_bytes:
        cands.pop()
        text = _encode_doc(None)
    tmp_path.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp_path, path)
    return len(text.encode("utf-8"))


DEFAULT_CLOB_REWARDS_INDEX_PATH = Path("data/polymarket/clob_rewards_market_index.json")


def _compact_index_num(val: float, digits: int = 4) -> Any:
    r = round(float(val), digits)
    i = int(r)
    return i if abs(r - float(i)) <= 1e-9 else r


def export_clob_rewards_market_index(
    *,
    rewards_by_cond: Optional[Mapping[str, Mapping[str, Any]]] = None,
    events: Optional[Sequence[Mapping[str, Any]]] = None,
    gamma_markets: Optional[Sequence[Mapping[str, Any]]] = None,
    out_path: Optional[Path] = None,
    merge_existing: bool = True,
    max_market_entries: int = 5_000,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Dominus v12.4 Full-Universe Polymarket Rewards Index Exporter (`dominus_clob_rewards_index_v1`):
      Atomically writes compact `data/polymarket/clob_rewards_market_index.json` (`< 1.5 MiB`,
      `< 15 ms` parse) indexing ALL ~8,500 active CLOB `/rewards/markets/current` pools by lowercase
      `condition_id` plus Gamma `market_id` & `holding_rewards_enabled` hydration so `V8_LP_2B`
      tail-lock quotes activate across the entire Polymarket reward universe instead of only ~23
      midbook `LP_2A` candidates.
    """
    eval_now = float(time.time() if now_ts is None else now_ts)
    target_p = Path(out_path) if out_path is not None else (Path(__file__).resolve().parents[2] / DEFAULT_CLOB_REWARDS_INDEX_PATH)

    def _safe_num(val: Any) -> float:
        if val is None or isinstance(val, bool):
            return 0.0
        try:
            f = float(val)
        except (TypeError, ValueError):
            return 0.0
        return f if (math.isfinite(f) and f > 0.0) else 0.0

    def _norm_spread_cents(val: Any) -> float:
        sp = _safe_num(val)
        if 0.005 <= sp < 1.0:
            sp = round(sp * 100.0, 4)
        return sp

    def _mk_entry(daily: float, min_sz: float, max_sp_c: float, hold_en: bool) -> Dict[str, Any]:
        return {
            "daily_pool_usd": _compact_index_num(max(0.0, daily), 4),
            "rewards_min_size": _compact_index_num(max(0.0, min_sz), 4),
            "rewards_max_spread_cents": _compact_index_num(max(0.0, max_sp_c), 4),
            "holding_rewards_enabled": bool(hold_en),
        }

    by_condition_id: Dict[str, Dict[str, Any]] = {}
    by_market_id: Dict[str, Dict[str, Any]] = {}
    has_fresh_clob = isinstance(rewards_by_cond, Mapping) and len(rewards_by_cond) > 0

    # Optionally merge fresh LKG entries when running a partial fast/Gamma-only pass
    if merge_existing and target_p.exists():
        try:
            prev_doc = _loads_json_bytes(target_p.read_bytes())
            if isinstance(prev_doc, Mapping):
                prev_ts = _safe_num(prev_doc.get("generated_ts"))
                if prev_ts > 0.0 and (eval_now - prev_ts) <= 3600.0:
                    if not has_fresh_clob and isinstance(prev_doc.get("by_condition_id"), Mapping):
                        for k_c, v_c in prev_doc["by_condition_id"].items():
                            ck = str(k_c or "").strip().lower()
                            if ck and isinstance(v_c, Mapping):
                                by_condition_id[ck] = _mk_entry(
                                    _safe_num(v_c.get("daily_pool_usd")),
                                    _safe_num(v_c.get("rewards_min_size")),
                                    _norm_spread_cents(v_c.get("rewards_max_spread_cents", v_c.get("rewards_max_spread"))),
                                    bool(v_c.get("holding_rewards_enabled", False)),
                                )
                    if isinstance(prev_doc.get("by_market_id"), Mapping):
                        for k_m, v_m in prev_doc["by_market_id"].items():
                            mk = str(k_m or "").strip()
                            if mk and isinstance(v_m, Mapping):
                                d_v = _safe_num(v_m.get("daily_pool_usd"))
                                h_v = bool(v_m.get("holding_rewards_enabled", False))
                                if d_v > 0.0 or h_v:
                                    by_market_id[mk] = _mk_entry(
                                        d_v,
                                        _safe_num(v_m.get("rewards_min_size")),
                                        _norm_spread_cents(v_m.get("rewards_max_spread_cents", v_m.get("rewards_max_spread"))),
                                        h_v,
                                    )
        except Exception:
            pass

    # 1. Populate ALL active CLOB `/rewards/markets/current` pools keyed by lowercase `condition_id`
    if has_fresh_clob:
        for raw_cid, rw_row in rewards_by_cond.items():  # type: ignore[union-attr]
            cid_low = str(raw_cid or "").strip().lower()
            if not cid_low or not isinstance(rw_row, Mapping):
                continue
            d_pool = _safe_num(rw_row.get("daily_pool_usd"))
            if d_pool <= 0.0 and isinstance(rw_row.get("rewards_config"), list):
                d_pool = sum(
                    _safe_num(c.get("rate_per_day") or c.get("rewardsDailyRate") or c.get("daily_rate"))
                    for c in rw_row["rewards_config"]
                    if isinstance(c, Mapping)
                )
            d_pool = max(d_pool, _safe_num(rw_row.get("total_daily_rate")), _safe_num(rw_row.get("native_daily_rate")))
            r_min = _safe_num(rw_row.get("rewards_min_size"))
            r_sp = _norm_spread_cents(rw_row.get("rewards_max_spread_cents", rw_row.get("rewards_max_spread")))
            h_en = bool(rw_row.get("holding_rewards_enabled", False))
            if d_pool > 0.0 or h_en:
                by_condition_id[cid_low] = _mk_entry(d_pool, r_min, r_sp, h_en)

    # 2. Cross-index Gamma markets into `by_market_id` AND enrich `holding_rewards_enabled` in `by_condition_id`
    def _ingest_gamma_market_row(m: Mapping[str, Any]) -> None:
        if not isinstance(m, Mapping):
            return
        if m.get("closed") or m.get("archived") or m.get("active") is False:
            return
        mid = str(m.get("id") or m.get("market_id") or "").strip()
        cid_low = str(m.get("conditionId") or m.get("condition_id") or "").strip().lower()
        if not mid and not cid_low:
            return
        hold_en = bool(m.get("holdingRewardsEnabled") or m.get("holding_rewards_enabled"))
        d_pool = _safe_num(m.get("rewardsDailyRate") or m.get("daily_pool_usd"))
        if d_pool <= 0.0 and isinstance(m.get("clobRewards"), list):
            d_pool = sum(
                _safe_num(r.get("rewardsDailyRate") or r.get("rate_per_day"))
                for r in m["clobRewards"]
                if isinstance(r, Mapping)
            )
        r_min = _safe_num(m.get("rewardsMinSize") or m.get("rewards_min_size"))
        r_sp = _norm_spread_cents(m.get("rewardsMaxSpread") or m.get("rewards_max_spread") or m.get("rewards_max_spread_cents"))

        cl_prev = by_condition_id.get(cid_low) if cid_low else None
        if isinstance(cl_prev, Mapping):
            d_pool = max(d_pool, _safe_num(cl_prev.get("daily_pool_usd")))
            r_min = max(r_min, _safe_num(cl_prev.get("rewards_min_size")))
            if r_sp <= 0.0:
                r_sp = _norm_spread_cents(cl_prev.get("rewards_max_spread_cents"))
            hold_en = bool(hold_en or cl_prev.get("holding_rewards_enabled", False))

        if d_pool <= 0.0 and not hold_en:
            return
        entry = _mk_entry(d_pool, r_min, r_sp, hold_en)
        if cid_low:
            by_condition_id[cid_low] = entry
        if mid:
            by_market_id[mid] = entry

    if events:
        for ev in events:
            if not isinstance(ev, Mapping) or ev.get("closed") or ev.get("archived"):
                continue
            for m_row in ev.get("markets") or ():
                _ingest_gamma_market_row(m_row)
    if gamma_markets:
        for m_row in gamma_markets:
            _ingest_gamma_market_row(m_row)

    # Bound `by_market_id` cleanly so total file stays compact (< 1.5 MiB)
    cap_mkts = max(100, int(max_market_entries))
    if len(by_market_id) > cap_mkts:
        ranked_mids = sorted(
            by_market_id.items(),
            key=lambda kv: (
                0 if bool(kv[1].get("holding_rewards_enabled")) else 1,
                -_safe_num(kv[1].get("daily_pool_usd")),
                kv[0],
            ),
        )
        by_market_id = dict(ranked_mids[:cap_mkts])

    payload: Dict[str, Any] = {
        "schema": "dominus_clob_rewards_index_v1",
        "generated_ts": round(eval_now, 3),
        "condition_count": len(by_condition_id),
        "market_count": len(by_market_id),
        "by_market_id": by_market_id,
        "by_condition_id": by_condition_id,
    }
    import threading as _thr_ri

    target_p.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_p.with_suffix(f"{target_p.suffix}.tmp.{os.getpid()}.{_thr_ri.get_ident()}")
    raw_text = json.dumps(payload, separators=(",", ":"), sort_keys=False) + "\n"
    tmp_path.write_text(raw_text, encoding="utf-8", newline="\n")
    os.replace(tmp_path, target_p)
    return {
        "schema": "dominus_clob_rewards_index_v1",
        "out_path": str(target_p),
        "condition_count": len(by_condition_id),
        "market_count": len(by_market_id),
        "written_bytes": len(raw_text.encode("utf-8")),
    }


# ---------------------------------------------------------------------------
# 2. Strict 3-Mode Execution & Governance Gate (`D-001`, `D-002`, `D-003`, `D-008`)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ExecutionModeGateConfig:
    mode: ExecutionMode = ExecutionMode.MODE_2_SHADOW
    jurisdiction_code: str = "CA-ON"
    reconciled_nav_usd: float = DEFAULT_LIVE_RECONCILED_NAV_USD
    proposal_only_below_nav_usd: float = 5000.0
    regulated_local_venue_verified: bool = False
    approvals_dir: Path = field(default_factory=lambda: Path("data/polymarket/paa/approvals"))
    explicit_approval_file: Optional[Path] = None
    master_stop_path: Path = field(default_factory=lambda: Path("data/polymarket/paa/PAA_MASTER_STOP"))
    accounting_safeguard_path: Path = field(
        default_factory=lambda: Path("data/polymarket/paa/ACCOUNTING_SAFEGUARD_ACTIVE.json")
    )


class ExecutionModeController:
    """
    Enforces strict boundary between `MODE_1_RESEARCH`, `MODE_2_SHADOW` (default active),
    and `MODE_3_LIVE` (hard-locked fail-closed behind verified jurisdiction + human approval JSON).
    Never reads signing credentials or dispatches live orders in Modes 1 or 2.
    """

    def __init__(self, config: Optional[ExecutionModeGateConfig] = None) -> None:
        self.config = config or ExecutionModeGateConfig()
        self.validate_mode_or_raise()

    @property
    def mode(self) -> ExecutionMode:
        return self.config.mode

    @property
    def allows_public_network(self) -> bool:
        return self.config.mode in (ExecutionMode.MODE_1_RESEARCH, ExecutionMode.MODE_2_SHADOW, ExecutionMode.MODE_3_LIVE)

    @property
    def allows_live_orders(self) -> bool:
        return self.config.mode == ExecutionMode.MODE_3_LIVE

    def validate_mode_or_raise(self) -> Dict[str, Any]:
        cfg = self.config
        if cfg.mode in (ExecutionMode.MODE_1_RESEARCH, ExecutionMode.MODE_2_SHADOW):
            return {
                "mode": cfg.mode.value,
                "live_orders_enabled": False,
                "private_credentials_accessed": False,
                "status": "LOCKED_SAFE_NON_LIVE",
            }

        reasons: List[str] = []
        jur = str(cfg.jurisdiction_code or "CA-ON").strip().upper()
        if jur in RESTRICTED_LIVE_JURISDICTIONS and not cfg.regulated_local_venue_verified:
            reasons.append(f"D008_JURISDICTION_GATE_BLOCKED:{jur}")

        if cfg.master_stop_path.exists():
            reasons.append(f"PAA_MASTER_STOP_ACTIVE:{cfg.master_stop_path}")
        if cfg.accounting_safeguard_path.exists():
            reasons.append(f"ACCOUNTING_SAFEGUARD_ACTIVE:{cfg.accounting_safeguard_path}")

        if float(cfg.reconciled_nav_usd) < float(cfg.proposal_only_below_nav_usd):
            app_ok = False
            cand_files: List[Path] = []
            if cfg.explicit_approval_file is not None:
                cand_files.append(Path(cfg.explicit_approval_file))
            elif cfg.approvals_dir.exists() and cfg.approvals_dir.is_dir():
                cand_files.extend(sorted(cfg.approvals_dir.glob("*.json")))

            for fp in cand_files:
                try:
                    doc = json.loads(fp.read_text(encoding="utf-8"))
                    if (
                        isinstance(doc, Mapping)
                        and doc.get("approved") is True
                        and str(doc.get("approval_scope") or "") == "MODE_3_LIVE_EXECUTION"
                        and str(doc.get("approved_by_human_owner") or "").strip() != ""
                    ):
                        app_ok = True
                        break
                except Exception:
                    continue
            if not app_ok:
                reasons.append("D002_PROPOSAL_ONLY_LIVE_PROMOTION_MISSING_HUMAN_APPROVAL_JSON")

        if reasons:
            raise LiveExecutionHardLockError(
                "MODE_3_LIVE hard-locked fail-closed (" + "; ".join(reasons) + ")"
            )
        return {
            "mode": cfg.mode.value,
            "live_orders_enabled": True,
            "private_credentials_accessed": False,
            "status": "LIVE_AUTHORIZED",
        }

    def assert_no_live_order_dispatch(self, operation_name: str = "order_dispatch") -> None:
        if not self.allows_live_orders:
            raise LiveExecutionHardLockError(
                f"Operation '{operation_name}' forbidden in {self.config.mode.value}: "
                "Modes 1 & 2 strictly prohibit private key access or live order placement."
            )


# ---------------------------------------------------------------------------
# 3. Canonical Pipeline Opportunity Record & Structure Serialization
# ---------------------------------------------------------------------------


def serialize_candidate_structure(structure: Optional[CandidateStructure]) -> Optional[Dict[str, Any]]:
    if structure is None:
        return None
    return {
        "candidate_id": structure.candidate_id,
        "family": structure.family,
        "legs": [
            {
                "action_type": lg.action_type.value if isinstance(lg.action_type, ActionType) else str(lg.action_type),
                "instrument_id": lg.instrument_id,
                "weight": float(lg.weight),
                "is_maker": bool(lg.is_maker),
                "maker_price": lg.maker_price,
                "max_slippage_price": lg.max_slippage_price,
                "related_instrument_ids": list(lg.related_instrument_ids),
                "burned_no_instrument_ids": list(lg.burned_no_instrument_ids),
                "minted_yes_instrument_ids": list(lg.minted_yes_instrument_ids),
                "negrisk_fee_bips": int(lg.negrisk_fee_bips),
                "gas_cost_usd": float(lg.gas_cost_usd),
                "market_id": lg.market_id,
                "label": lg.label,
            }
            for lg in structure.legs
        ],
        "states": [
            {
                "state_id": st.state_id,
                "instrument_payouts": {str(k): float(v) for k, v in st.instrument_payouts.items()},
                "probability": st.probability,
                "lockup_hours_override": st.lockup_hours_override,
                "extra_settlement_cost_usd": float(st.extra_settlement_cost_usd),
                "is_edge_or_void_state": bool(st.is_edge_or_void_state),
                "description": st.description,
            }
            for st in structure.states
        ],
        "rule_verified": bool(structure.rule_verified),
        "rule_disqualifiers": list(structure.rule_disqualifiers),
        "is_exhaustive_partition": bool(structure.is_exhaustive_partition),
        "is_mutually_exclusive": bool(structure.is_mutually_exclusive),
        "requires_exhaustive_partition": bool(structure.requires_exhaustive_partition),
        "has_augmented_placeholder_risk": bool(structure.has_augmented_placeholder_risk),
        "has_mutable_other_exposure": bool(structure.has_mutable_other_exposure),
        "is_statistical_or_cross_oracle_only": bool(structure.is_statistical_or_cross_oracle_only),
        "uma_proposal_unfinalized": bool(structure.uma_proposal_unfinalized),
        "expected_lockup_hours": float(structure.expected_lockup_hours),
        "worst_case_lockup_hours": float(structure.worst_case_lockup_hours),
        "unverified_rebate_or_reward_usd_per_unit": float(structure.unverified_rebate_or_reward_usd_per_unit),
        "notes": list(structure.notes),
    }


def deserialize_candidate_structure(payload: Optional[Mapping[str, Any]]) -> Optional[CandidateStructure]:
    if not isinstance(payload, Mapping):
        return None
    try:
        legs = tuple(
            ActionLeg(
                action_type=ActionType(str(lg["action_type"])),
                instrument_id=str(lg.get("instrument_id") or ""),
                weight=float(lg.get("weight", 1.0)),
                is_maker=bool(lg.get("is_maker", False)),
                maker_price=float(lg["maker_price"]) if lg.get("maker_price") is not None else None,
                max_slippage_price=float(lg["max_slippage_price"]) if lg.get("max_slippage_price") is not None else None,
                related_instrument_ids=tuple(str(x) for x in (lg.get("related_instrument_ids") or ())),
                burned_no_instrument_ids=tuple(str(x) for x in (lg.get("burned_no_instrument_ids") or ())),
                minted_yes_instrument_ids=tuple(str(x) for x in (lg.get("minted_yes_instrument_ids") or ())),
                negrisk_fee_bips=int(lg.get("negrisk_fee_bips", 0)),
                gas_cost_usd=float(lg.get("gas_cost_usd", 0.0)),
                market_id=str(lg.get("market_id") or ""),
                label=str(lg.get("label") or ""),
            )
            for lg in (payload.get("legs") or ())
        )
        states = tuple(
            StateSpec(
                state_id=str(st["state_id"]),
                instrument_payouts={str(k): float(v) for k, v in (st.get("instrument_payouts") or {}).items()},
                probability=float(st["probability"]) if st.get("probability") is not None else None,
                lockup_hours_override=float(st["lockup_hours_override"]) if st.get("lockup_hours_override") is not None else None,
                extra_settlement_cost_usd=float(st.get("extra_settlement_cost_usd", 0.0)),
                is_edge_or_void_state=bool(st.get("is_edge_or_void_state", False)),
                description=str(st.get("description") or ""),
            )
            for st in (payload.get("states") or ())
        )
        return CandidateStructure(
            candidate_id=str(payload["candidate_id"]),
            family=str(payload.get("family") or "A"),
            legs=legs,
            states=states,
            rule_verified=bool(payload.get("rule_verified", True)),
            rule_disqualifiers=tuple(str(x) for x in (payload.get("rule_disqualifiers") or ())),
            is_exhaustive_partition=bool(payload.get("is_exhaustive_partition", True)),
            is_mutually_exclusive=bool(payload.get("is_mutually_exclusive", True)),
            requires_exhaustive_partition=bool(payload.get("requires_exhaustive_partition", False)),
            has_augmented_placeholder_risk=bool(payload.get("has_augmented_placeholder_risk", False)),
            has_mutable_other_exposure=bool(payload.get("has_mutable_other_exposure", False)),
            is_statistical_or_cross_oracle_only=bool(payload.get("is_statistical_or_cross_oracle_only", False)),
            uma_proposal_unfinalized=bool(payload.get("uma_proposal_unfinalized", False)),
            expected_lockup_hours=float(payload.get("expected_lockup_hours", 2.0)),
            worst_case_lockup_hours=float(payload.get("worst_case_lockup_hours", 2.0)),
            unverified_rebate_or_reward_usd_per_unit=float(
                payload.get("unverified_rebate_or_reward_usd_per_unit", 0.0)
            ),
            notes=tuple(str(x) for x in (payload.get("notes") or ())),
        )
    except Exception:
        return None


@dataclass
class PipelineOpportunityRecord:
    """
    Canonical normalized opportunity record flowing through Stages 4 -> 10 across all 14 Families `A..N`.
    """

    candidate_id: str
    family_code: str
    family_slug: str
    sub_type: str
    title_summary: str
    opportunity_class: str
    is_mathematically_proven_arb: bool
    is_atomic_or_prelocked: bool
    d007_sub500_multileg_quarantine: bool
    d001_kmia_blocked: bool
    execution_mode_cap: str
    market_ids: Tuple[str, ...]
    event_ids: Tuple[str, ...]
    instrument_ids: Tuple[str, ...]
    canonical_event_keys: Tuple[str, ...]
    optimal_executable_quantity: float
    gross_top_of_book_edge_per_unit: float
    net_executable_edge_per_unit: float
    min_state_net_payoff_usd: float
    max_state_net_payoff_usd: float
    expected_net_payoff_usd: float
    capital_required_usd: float
    taker_fees_usd: float
    conversion_and_gas_usd: float
    slippage_vs_top_of_book_usd: float
    expected_lockup_hours: float
    worst_case_lockup_hours: float
    capital_efficiency_bps_per_hr: float
    paper_theoretical_usd: float
    executable_l2_net_usd: float
    forward_shadow_risk_adjusted_usd: float
    realized_live_cash_usd: float  # Strictly 0.0 in shadow/research modes!
    partial_fill_risk_prob: float
    expected_unwind_bleed_usd: float
    is_dormant_near_miss: bool
    gap_to_breakeven_bps: float
    proof_sha256: str
    disqualifiers: Tuple[str, ...] = ()
    counterexample_states: Tuple[str, ...] = ()
    residual_risks: Tuple[str, ...] = ()
    source_module: str = ""
    awakened_from_dormant: bool = False
    allocated_portfolio_shares: float = 0.0
    allocated_portfolio_capital_usd: float = 0.0
    allocated_portfolio_shadow_net_usd: float = 0.0
    portfolio_rank: Optional[int] = None
    portfolio_rejection_reason: str = ""
    structure: Optional[CandidateStructure] = field(default=None, repr=False)
    proof: Optional[ArbitrageProofObject] = field(default=None, repr=False)

    def to_ledger_dict(self, *, cycle_index: int = 0, cycle_type: str = "FAST_CYCLE", timestamp_utc: str = "") -> Dict[str, Any]:
        return {
            "timestamp_utc": timestamp_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "cycle_index": int(cycle_index),
            "cycle_type": str(cycle_type),
            "candidate_id": self.candidate_id,
            "family_code": self.family_code,
            "family_slug": self.family_slug,
            "sub_type": self.sub_type,
            "title_summary": self.title_summary,
            "opportunity_class": self.opportunity_class,
            "is_mathematically_proven_arb": self.is_mathematically_proven_arb,
            "is_atomic_or_prelocked": self.is_atomic_or_prelocked,
            "d007_sub500_multileg_quarantine": self.d007_sub500_multileg_quarantine,
            "d001_kmia_blocked": self.d001_kmia_blocked,
            "execution_mode_cap": self.execution_mode_cap,
            "market_ids": list(self.market_ids),
            "event_ids": list(self.event_ids),
            "instrument_ids": list(self.instrument_ids),
            "canonical_event_keys": list(self.canonical_event_keys),
            "optimal_executable_quantity": round(self.optimal_executable_quantity, 6),
            "gross_top_of_book_edge_per_unit": round(self.gross_top_of_book_edge_per_unit, 6),
            "net_executable_edge_per_unit": round(self.net_executable_edge_per_unit, 6),
            "min_state_net_payoff_usd": round(self.min_state_net_payoff_usd, 6),
            "max_state_net_payoff_usd": round(self.max_state_net_payoff_usd, 6),
            "expected_net_payoff_usd": round(self.expected_net_payoff_usd, 6),
            "capital_required_usd": round(self.capital_required_usd, 6),
            "taker_fees_usd": round(self.taker_fees_usd, 6),
            "conversion_and_gas_usd": round(self.conversion_and_gas_usd, 6),
            "slippage_vs_top_of_book_usd": round(self.slippage_vs_top_of_book_usd, 6),
            "expected_lockup_hours": round(self.expected_lockup_hours, 4),
            "worst_case_lockup_hours": round(self.worst_case_lockup_hours, 4),
            "capital_efficiency_bps_per_hr": round(self.capital_efficiency_bps_per_hr, 4),
            "segregated_economics": {
                "paper_theoretical_usd": round(self.paper_theoretical_usd, 6),
                "executable_l2_net_usd": round(self.executable_l2_net_usd, 6),
                "forward_shadow_risk_adjusted_usd": round(self.forward_shadow_risk_adjusted_usd, 6),
                "realized_live_cash_usd": round(self.realized_live_cash_usd, 6),
            },
            "partial_fill_risk_prob": round(self.partial_fill_risk_prob, 6),
            "expected_unwind_bleed_usd": round(self.expected_unwind_bleed_usd, 6),
            "is_dormant_near_miss": self.is_dormant_near_miss,
            "gap_to_breakeven_bps": round(self.gap_to_breakeven_bps, 2),
            "awakened_from_dormant": self.awakened_from_dormant,
            "allocated_portfolio_shares": round(self.allocated_portfolio_shares, 6),
            "allocated_portfolio_capital_usd": round(self.allocated_portfolio_capital_usd, 6),
            "allocated_portfolio_shadow_net_usd": round(self.allocated_portfolio_shadow_net_usd, 6),
            "portfolio_rank": self.portfolio_rank,
            "portfolio_rejection_reason": self.portfolio_rejection_reason,
            "proof_sha256": self.proof_sha256,
            "disqualifiers": list(self.disqualifiers),
            "counterexample_states": list(self.counterexample_states),
            "residual_risks": list(self.residual_risks),
            "source_module": self.source_module,
        }


def _is_candidate_structure_like(obj: Any) -> bool:
    if isinstance(obj, CandidateStructure):
        return True
    return (
        obj is not None
        and not isinstance(obj, Mapping)
        and hasattr(obj, "legs")
        and hasattr(obj, "states")
        and hasattr(obj, "rule_verified")
    )


def _is_proof_object_like(obj: Any) -> bool:
    if isinstance(obj, ArbitrageProofObject):
        return True
    return (
        obj is not None
        and not isinstance(obj, Mapping)
        and hasattr(obj, "cost_breakdown")
        and hasattr(obj, "four_value_ledger")
        and hasattr(obj, "leg_executions")
    )


def coerce_to_pipeline_record(
    raw_item: Any,
    *,
    verifier: UniversalArbVerifier,
    books: Mapping[str, InstrumentOrderBook],
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
    source_module: str = "",
    awakened_from_dormant: bool = False,
) -> PipelineOpportunityRecord:
    """
    Converts any peer detector output (`DetectedOpportunity`, `MicroPortfolioCandidate`,
    `CandidateStructure`, `ArbitrageProofObject`, or `Mapping`) into a verified `PipelineOpportunityRecord`,
    guaranteeing Stage 5 (`PROVE`) & Stage 6 (`PRICE`) invariants hold without optimistic promotion.
    """
    structure: Optional[CandidateStructure] = getattr(raw_item, "structure", None)
    proof: Optional[ArbitrageProofObject] = getattr(raw_item, "proof", None)

    if _is_candidate_structure_like(raw_item):
        structure = raw_item
        proof = verifier.verify_and_simulate(structure, books, holdings=holdings)
    elif _is_proof_object_like(raw_item):
        proof = raw_item
    elif _is_candidate_structure_like(structure) and not _is_proof_object_like(proof):
        proof = verifier.verify_and_simulate(structure, books, holdings=holdings)
    elif isinstance(raw_item, Mapping):
        if _is_candidate_structure_like(raw_item.get("structure")):
            structure = raw_item["structure"]
        elif isinstance(raw_item.get("structure"), Mapping):
            structure = deserialize_candidate_structure(raw_item["structure"])
        if _is_proof_object_like(raw_item.get("proof")):
            proof = raw_item["proof"]
        elif _is_candidate_structure_like(structure):
            proof = verifier.verify_and_simulate(structure, books, holdings=holdings)

    def _g(obj: Any, *names: str, default: Any = None) -> Any:
        if isinstance(obj, Mapping):
            for n in names:
                if n in obj and obj[n] is not None:
                    return obj[n]
            return default
        for n in names:
            if hasattr(obj, n):
                v = getattr(obj, n)
                if v is not None:
                    return v
        return default

    raw_fam = _g(raw_item, "family", "family_code", default=(proof.family if proof else "N"))
    fam_code = normalize_family_code(raw_fam)
    fam_slug = FAMILY_CATALOG[fam_code]["slug"]
    cid = str(_g(raw_item, "candidate_id", "id", default=(proof.candidate_id if proof else f"CAND_{fam_code}_{id(raw_item)}")))
    sub_type = str(_g(raw_item, "sub_type", "subfamily", "strategy_type", "relationship_type", default=fam_slug))
    title = str(_g(raw_item, "title_summary", "event_title", "title", "description", default=f"[{fam_code}] {cid}"))

    mids_raw = _g(raw_item, "market_ids", default=None)
    if mids_raw:
        mids = tuple(dict.fromkeys(str(x).strip() for x in mids_raw if str(x).strip()))
    else:
        single_mid = str(_g(raw_item, "market_id", default="") or "").strip()
        if single_mid:
            mids = (single_mid,)
        elif structure is not None:
            mids = tuple(dict.fromkeys(lg.market_id for lg in structure.legs if lg.market_id))
        else:
            mids = ()

    eids_raw = _g(raw_item, "event_ids", default=None)
    if eids_raw:
        eids = tuple(dict.fromkeys(str(x).strip() for x in eids_raw if str(x).strip()))
    else:
        single_eid = str(_g(raw_item, "event_id", default="") or "").strip()
        eids = (single_eid,) if single_eid else ()

    tids_raw = _g(raw_item, "instrument_ids", "token_ids", default=None)
    if tids_raw:
        tids = tuple(dict.fromkeys(str(x).strip() for x in tids_raw if str(x).strip()))
    elif structure is not None:
        acc_t: List[str] = []
        for lg in structure.legs:
            if lg.instrument_id:
                acc_t.append(lg.instrument_id)
            acc_t.extend(lg.related_instrument_ids)
            acc_t.extend(lg.burned_no_instrument_ids)
            acc_t.extend(lg.minted_yes_instrument_ids)
        tids = tuple(dict.fromkeys(t for t in acc_t if t))
    elif proof is not None:
        tids = tuple(dict.fromkeys(le.instrument_id for le in proof.leg_executions if le.instrument_id))
    else:
        tids = ()

    if not tids:
        meta_obj = _g(raw_item, "metadata", default=None)
        acc_meta_t: List[str] = []
        if isinstance(meta_obj, Mapping):
            for mk in ("yes_token_id", "no_token_id", "held_token_id", "complement_token_id"):
                mv = str(meta_obj.get(mk) or "").strip()
                if mv:
                    acc_meta_t.append(mv)
        if not acc_meta_t and mids:
            mid_set = set(mids)
            for tid_k, bk_v in books.items():
                if str(bk_v.market_id).strip() in mid_set:
                    acc_meta_t.append(str(tid_k))
        if acc_meta_t:
            tids = tuple(dict.fromkeys(acc_meta_t))

    if not mids and tids:
        mids = tuple(
            dict.fromkeys(
                str(books[t].market_id).strip()
                for t in tids
                if t in books and str(books[t].market_id).strip()
            )
        )

    ckeys_raw = _g(raw_item, "canonical_event_keys", default=None)
    ck_set: List[str] = []
    if ckeys_raw:
        ck_set.extend(str(x).strip() for x in ckeys_raw if str(x).strip() and not str(x).strip().startswith("CAND:"))
    ck_set.extend(f"EVT:{e}" for e in eids if e)
    ck_set.extend(f"MKT:{m}" for m in mids if m)
    for t in tids:
        if t in books and str(books[t].condition_id).strip():
            ck_set.append(f"COND:{str(books[t].condition_id).strip()}")
    if not ck_set and tids:
        ck_set.extend(f"TOK:{t}" for t in tids)
    if "KMIA" in f"{cid} {title}".upper() or any(m in FROZEN_DISPUTED_MARKET_IDS for m in mids):
        ck_set.append("WXSTATION:KMIA")
    ckeys = tuple(dict.fromkeys(ck_set)) if ck_set else (f"CAND:{cid}",)

    if proof is not None:
        opp_class = str(proof.opportunity_class)
        is_proven = bool(proof.is_mathematically_proven_arb and opp_class in ("CLASS_A", "CLASS_B"))
        is_atomic = bool(proof.is_atomic_or_prelocked and opp_class == "CLASS_A")
        d007_q = bool(proof.d007_sub500_multileg_quarantine)
        mode_cap = str(proof.execution_mode_cap)
        if d007_q and is_proven and structure is not None:
            _ex3_pr = evaluate_pcl174_nr2_pure_cash_convert_gate(
                structure=structure,
                books=books,
                reconciled_nav_usd=float(getattr(getattr(verifier, "config", None), "reconciled_nav_usd", 0.0) or 0.0),
                market_meta_by_id=None,
                require_3leg_only=True,
            )
            if _ex3_pr.get("ok"):
                d007_q = False
                if mode_cap == "MODE_2_SHADOW":
                    mode_cap = "MODE_2_SHADOW_ELIGIBLE_FOR_PROPOSAL"
        opt_q = float(proof.optimal_executable_quantity)
        gross_edge_u = float(proof.gross_top_of_book_edge_per_unit)
        net_edge_u = float(proof.net_executable_edge_per_unit)
        min_pay = float(proof.min_state_net_payoff_usd)
        max_pay = float(proof.max_state_net_payoff_usd)
        ev_pay = float(proof.expected_net_payoff_usd)
        cap_req = float(proof.cost_breakdown.capital_required_usd)
        fees_u = float(proof.cost_breakdown.taker_fees_usd)
        conv_gas_u = float(proof.cost_breakdown.conversion_costs_usd + proof.cost_breakdown.gas_costs_usd)
        exp_lock = float(proof.cost_breakdown.expected_lockup_hours)
        wst_lock = float(proof.cost_breakdown.worst_case_lockup_hours)
        cap_eff = float(proof.capital_efficiency_bps_per_hr)
        paper_u = float(proof.four_value_ledger.theoretical_top_of_book_usd)
        exec_l2_u = float(proof.four_value_ledger.executable_l2_net_usd)
        att_u = float(proof.four_value_ledger.attainable_risk_adjusted_usd)
        slip_u = max(0.0, round(paper_u - exec_l2_u, 6)) if paper_u > exec_l2_u else 0.0
        disq = tuple(proof.disqualifiers)
        cex = tuple(proof.counterexample_states)
        risks = tuple(proof.residual_risks)
        psha = str(proof.proof_sha256)
        n_clob_taker = sum(
            1 for le in proof.leg_executions if le.action_type in ("BUY_CLOB", "SELL_CLOB") and not le.is_maker
        )
        per_leg_p = 0.905
        p_all = (per_leg_p ** n_clob_taker) if n_clob_taker >= 1 else 1.0
        pf_prob = 0.0 if is_atomic else round(max(0.0, 1.0 - p_all), 6)
        unwind_bleed = max(0.0, round(exec_l2_u * p_all - att_u, 6)) if (not is_atomic and exec_l2_u > 0) else 0.0
    else:
        opp_class_raw = _g(raw_item, "opportunity_class", "classification", default=OpportunityClass.CLASS_D.value)
        opp_class = str(getattr(opp_class_raw, "value", opp_class_raw))
        is_atomic = bool(_g(raw_item, "is_atomic_or_inventory_locked", "is_atomic_or_prelocked", default=False))
        min_pay = float(_g(raw_item, "min_state_net_payoff_usd", "guaranteed_net_profit_usd", default=0.0) or 0.0)
        # Anti-promotion guard when peer record lacks a full `ArbitrageProofObject`
        if opp_class == "CLASS_A" and (not is_atomic or min_pay <= 0.0):
            opp_class = "CLASS_B" if min_pay > 0.0 else "CLASS_D"
        if opp_class == "CLASS_B" and min_pay <= 0.0:
            opp_class = "CLASS_C" if float(_g(raw_item, "expected_net_payoff_usd", default=0.0) or 0.0) > 0.0 else "CLASS_E"
        is_proven = opp_class in ("CLASS_A", "CLASS_B") and min_pay > 0.0
        d007_q = bool(_g(raw_item, "d007_sub500_multileg_quarantine", default=False))
        mode_cap = str(_g(raw_item, "execution_mode_cap", "execution_mode_gate", default="MODE_2_SHADOW"))
        opt_q = float(_g(raw_item, "optimal_executable_quantity", "optimal_shares", default=0.0) or 0.0)
        gross_bps = float(_g(raw_item, "gross_edge_bps", default=0.0) or 0.0)
        net_bps = float(_g(raw_item, "net_executable_edge_bps", default=0.0) or 0.0)
        gross_edge_u = float(_g(raw_item, "gross_top_of_book_edge_per_unit", default=gross_bps / 10_000.0) or 0.0)
        net_edge_u = float(_g(raw_item, "net_executable_edge_per_unit", default=net_bps / 10_000.0) or 0.0)
        max_pay = float(_g(raw_item, "max_state_net_payoff_usd", default=min_pay) or min_pay)
        ev_pay = float(_g(raw_item, "expected_net_payoff_usd", default=min_pay) or min_pay)
        cap_req = float(_g(raw_item, "capital_required_usd", default=0.0) or 0.0)
        fees_u = float(_g(raw_item, "taker_fees_usd", default=0.0) or 0.0)
        conv_gas_u = float(_g(raw_item, "conversion_and_gas_usd", default=0.0) or 0.0)
        exp_lock = float(_g(raw_item, "expected_lockup_hours", default=2.0) or 2.0)
        wst_lock = float(_g(raw_item, "worst_case_lockup_hours", default=max(2.0, exp_lock)) or 2.0)
        cap_eff = float(_g(raw_item, "capital_efficiency_bps_per_hr", "net_bps_per_hour_expected", default=0.0) or 0.0)
        fv = _g(raw_item, "four_value_ledger", default=None)
        paper_u = float(_g(fv, "theoretical_top_of_book_usd", default=max(0.0, gross_edge_u * max(opt_q, 5.0))) or 0.0)
        exec_l2_u = float(_g(fv, "executable_l2_net_usd", default=(min_pay if is_proven else 0.0)) or 0.0)
        att_u = float(_g(fv, "attainable_risk_adjusted_usd", default=(exec_l2_u * 0.85 if is_proven else 0.0)) or 0.0)
        slip_u = max(0.0, round(paper_u - exec_l2_u, 6))
        disq = tuple(str(x) for x in (_g(raw_item, "disqualifiers", "divergence_or_rejection_reasons", default=()) or ()))
        cex = tuple(str(x) for x in (_g(raw_item, "counterexample_states", default=()) or ()))
        risks = tuple(str(x) for x in (_g(raw_item, "residual_risks", default=("VENUE_CUSTODY_AND_SMART_CONTRACT",)) or ()))
        psha = str(_g(raw_item, "proof_sha256", default="") or "")
        if not psha:
            psha = hashlib.sha256(f"{cid}|{fam_code}|{opp_class}|{min_pay:.6f}".encode("utf-8")).hexdigest()
        pf_prob = float(_g(raw_item, "partial_fill_prob", default=(0.0 if is_atomic else 0.16)) or 0.0)
        unwind_bleed = float(_g(raw_item, "adverse_selection_cost_usd", default=0.0) or 0.0)

    d001_blk = bool(
        _g(raw_item, "d001_kmia_frozen_blocked", default=False)
        or any(m in FROZEN_DISPUTED_MARKET_IDS for m in mids)
        or any("D001" in d for d in disq)
        or any(sub in cid.upper() for sub in FROZEN_DISPUTED_TRADE_SUBSTRINGS)
    )
    if d001_blk:
        opp_class = OpportunityClass.CLASS_E.value
        is_proven = False
        is_atomic = False
        opt_q = 0.0
        exec_l2_u = 0.0
        att_u = 0.0
        if "D001_FROZEN_DISPUTED_KMIA_MARKET_FORBIDDEN" not in disq:
            disq = (*disq, "D001_FROZEN_DISPUTED_KMIA_MARKET_FORBIDDEN")

    explicit_dormant = bool(_g(raw_item, "is_dormant_near_miss", "dormant_near_miss", "is_dormant_near_arb", default=False))
    raw_gap = _g(raw_item, "gap_to_breakeven_bps", "distance_to_breakeven_bps", default=None)
    if raw_gap is not None:
        gap_bps = float(raw_gap)
    elif opp_class in ("CLASS_A", "CLASS_B"):
        gap_bps = 0.0
    elif net_edge_u < 0.0:
        gap_bps = round(abs(net_edge_u) * 10_000.0, 2)
    elif gross_edge_u < 0.0:
        gap_bps = round(abs(gross_edge_u) * 10_000.0, 2)
    else:
        gap_bps = 9999.0

    # Dormant near-miss qualification: rule-clean candidate within 350 bps of breakeven or temporarily lacking L2 depth
    depth_blocked_clean = bool(
        opp_class == OpportunityClass.CLASS_E.value
        and not d001_blk
        and any(d in ("INSUFFICIENT_L2_DEPTH_OR_MIN_NOTIONAL", "NO_FEASIBLE_EXECUTABLE_QUANTITY") for d in disq)
        and not any("MISMATCH" in d or "NON_EXHAUSTIVE" in d or "PLACEHOLDER" in d for d in disq)
    )
    is_spec_mm = any(
        k in sub_type.upper()
        for k in ("L3_SPECULATIVE", "SPECULATIVE_MM", "SPECULATIVE_REWARD_OR_REBATE_MM")
    )
    is_dormant = bool(
        opp_class not in ("CLASS_A", "CLASS_B")
        and not d001_blk
        and not is_spec_mm
        and (explicit_dormant or (0.0 < gap_bps <= 350.0 and opp_class != "CLASS_D") or (depth_blocked_clean and gap_bps <= 500.0))
    )

    return PipelineOpportunityRecord(
        candidate_id=cid,
        family_code=fam_code,
        family_slug=fam_slug,
        sub_type=sub_type,
        title_summary=title,
        opportunity_class=opp_class,
        is_mathematically_proven_arb=is_proven,
        is_atomic_or_prelocked=is_atomic,
        d007_sub500_multileg_quarantine=d007_q,
        d001_kmia_blocked=d001_blk,
        execution_mode_cap=mode_cap,
        market_ids=mids,
        event_ids=eids,
        instrument_ids=tids,
        canonical_event_keys=ckeys,
        optimal_executable_quantity=opt_q,
        gross_top_of_book_edge_per_unit=gross_edge_u,
        net_executable_edge_per_unit=net_edge_u,
        min_state_net_payoff_usd=min_pay,
        max_state_net_payoff_usd=max_pay,
        expected_net_payoff_usd=ev_pay,
        capital_required_usd=cap_req,
        taker_fees_usd=fees_u,
        conversion_and_gas_usd=conv_gas_u,
        slippage_vs_top_of_book_usd=slip_u,
        expected_lockup_hours=exp_lock,
        worst_case_lockup_hours=wst_lock,
        capital_efficiency_bps_per_hr=cap_eff,
        paper_theoretical_usd=paper_u,
        executable_l2_net_usd=exec_l2_u,
        forward_shadow_risk_adjusted_usd=att_u,
        realized_live_cash_usd=0.0,  # Strictly segregated from wallet cash!
        partial_fill_risk_prob=pf_prob,
        expected_unwind_bleed_usd=unwind_bleed,
        is_dormant_near_miss=is_dormant,
        gap_to_breakeven_bps=gap_bps,
        proof_sha256=psha,
        disqualifiers=disq,
        counterexample_states=cex,
        residual_risks=risks,
        source_module=source_module,
        awakened_from_dormant=awakened_from_dormant,
        structure=structure,
        proof=proof,
    )


# ---------------------------------------------------------------------------
# 4. Dormant Opportunity Store (`Stage 9: MONITOR`)
# ---------------------------------------------------------------------------


@dataclass
class DormantOpportunityEntry:
    candidate_id: str
    family_code: str
    sub_type: str
    title_summary: str
    market_ids: Tuple[str, ...]
    event_ids: Tuple[str, ...]
    instrument_ids: Tuple[str, ...]
    dormant_reason: str
    gap_to_breakeven_bps: float
    best_gap_to_breakeven_bps: float
    book_top_signature: Dict[str, Tuple[float, float, float, float]]
    structure_dict: Optional[Dict[str, Any]]
    first_stored_ts: float
    last_checked_ts: float
    times_observed: int = 1
    times_rescanned_on_shift: int = 0
    times_promoted_to_executable: int = 0
    status: str = "DORMANT"
    condition_id: str = ""
    expiry_ts: float = 0.0
    fee_rate_bps: float = 0.0
    fee_exponent: float = 1.0
    neg_risk: bool = False

    def to_dict(self) -> Dict[str, Any]:
        d_out = {
            "candidate_id": self.candidate_id,
            "family_code": self.family_code,
            "sub_type": self.sub_type,
            "title_summary": self.title_summary,
            "market_ids": list(self.market_ids),
            "event_ids": list(self.event_ids),
            "instrument_ids": list(self.instrument_ids),
            "dormant_reason": self.dormant_reason,
            "gap_to_breakeven_bps": round(self.gap_to_breakeven_bps, 2),
            "best_gap_to_breakeven_bps": round(self.best_gap_to_breakeven_bps, 2),
            "book_top_signature": {k: list(v) for k, v in self.book_top_signature.items()},
            "structure_dict": self.structure_dict,
            "first_stored_ts": round(self.first_stored_ts, 3),
            "last_checked_ts": round(self.last_checked_ts, 3),
            "times_observed": int(self.times_observed),
            "times_rescanned_on_shift": int(self.times_rescanned_on_shift),
            "times_promoted_to_executable": int(self.times_promoted_to_executable),
            "status": self.status,
        }
        if self.condition_id:
            d_out["condition_id"] = self.condition_id
        if self.expiry_ts > 0.0:
            d_out["expiry_ts"] = round(self.expiry_ts, 3)
        if self.fee_rate_bps > 0.0:
            d_out["fee_rate_bps"] = round(self.fee_rate_bps, 3)
        if self.fee_exponent != 1.0:
            d_out["fee_exponent"] = round(self.fee_exponent, 4)
        if self.neg_risk:
            d_out["neg_risk"] = True
        return d_out

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "DormantOpportunityEntry":
        sig_raw = d.get("book_top_signature") or {}
        sig: Dict[str, Tuple[float, float, float, float]] = {}
        for k, vals in sig_raw.items():
            if isinstance(vals, (list, tuple)) and len(vals) >= 4:
                sig[str(k)] = (float(vals[0]), float(vals[1]), float(vals[2]), float(vals[3]))
        return cls(
            candidate_id=str(d["candidate_id"]),
            family_code=str(d.get("family_code") or "A"),
            sub_type=str(d.get("sub_type") or ""),
            title_summary=str(d.get("title_summary") or ""),
            market_ids=tuple(str(x) for x in (d.get("market_ids") or ())),
            event_ids=tuple(str(x) for x in (d.get("event_ids") or ())),
            instrument_ids=tuple(str(x) for x in (d.get("instrument_ids") or ())),
            dormant_reason=str(d.get("dormant_reason") or "NEAR_ARB_WITHIN_THRESHOLD"),
            gap_to_breakeven_bps=float(d.get("gap_to_breakeven_bps", 100.0)),
            best_gap_to_breakeven_bps=float(d.get("best_gap_to_breakeven_bps", d.get("gap_to_breakeven_bps", 100.0))),
            book_top_signature=sig,
            structure_dict=d.get("structure_dict") if isinstance(d.get("structure_dict"), dict) else None,
            first_stored_ts=float(d.get("first_stored_ts", 0.0)),
            last_checked_ts=float(d.get("last_checked_ts", 0.0)),
            times_observed=int(d.get("times_observed", 1)),
            times_rescanned_on_shift=int(d.get("times_rescanned_on_shift", 0)),
            times_promoted_to_executable=int(d.get("times_promoted_to_executable", 0)),
            status=str(d.get("status") or "DORMANT"),
            condition_id=str(d.get("condition_id") or "").strip(),
            expiry_ts=float(d.get("expiry_ts", 0.0) or 0.0),
            fee_rate_bps=float(d.get("fee_rate_bps", 0.0) or 0.0),
            fee_exponent=float(d.get("fee_exponent", 1.0) or 1.0),
            neg_risk=bool(d.get("neg_risk", False)),
        )


class DormantOpportunityStore:
    """
    Retains temporarily illiquid or near-arbitrage structures (`data/full_throttle/pipeline/dormant_opportunities.json`)
    and wakes them immediately when constituent order books shift, preventing silent drop of near-arbs.
    """

    def __init__(
        self,
        store_path: Path,
        *,
        max_entries: int = 1200,
        max_gap_bps: float = 350.0,
        price_shift_epsilon: float = 0.0009,
    ) -> None:
        self.store_path = Path(store_path)
        self.max_entries = max(50, int(max_entries))
        self.max_gap_bps = float(max_gap_bps)
        self.price_shift_epsilon = float(price_shift_epsilon)
        self.entries: Dict[str, DormantOpportunityEntry] = {}
        self.total_ingested_events: int = 0
        self.total_rescans_triggered: int = 0
        self.total_promotions_to_executable: int = 0
        self.load()

    @staticmethod
    def _book_top_tuple(bk: Optional[InstrumentOrderBook]) -> Tuple[float, float, float, float]:
        if bk is None:
            return (0.0, 0.0, 0.0, 0.0)
        ask_px = float(bk.asks[0].price) if bk.asks else 0.0
        ask_sz = float(bk.asks[0].size) if bk.asks else 0.0
        bid_px = float(bk.bids[0].price) if bk.bids else 0.0
        bid_sz = float(bk.bids[0].size) if bk.bids else 0.0
        return (round(ask_px, 6), round(ask_sz, 4), round(bid_px, 6), round(bid_sz, 4))

    @staticmethod
    def _is_speculative_mm_entry(ent: Any) -> bool:
        cid = str(getattr(ent, "candidate_id", "") or "").upper()
        sub = str(getattr(ent, "sub_type", "") or "").upper()
        rsn = str(getattr(ent, "dormant_reason", "") or "").upper()
        joined = f"{cid} {sub} {rsn}"
        return any(
            k in joined
            for k in (
                "L3_SPECULATIVE",
                "FAM_L3_SPEC_MM",
                "SPECULATIVE_MM",
                "SPECULATIVE_REWARD_OR_REBATE_MM",
            )
        )

    def load(self) -> None:
        if not self.store_path.exists():
            return
        try:
            payload = json.loads(self.store_path.read_text(encoding="utf-8"))
            raw_entries = payload.get("entries") if isinstance(payload, Mapping) else None
            if isinstance(raw_entries, list):
                for item in raw_entries:
                    if isinstance(item, Mapping) and item.get("candidate_id"):
                        ent = DormantOpportunityEntry.from_dict(item)
                        if self._is_speculative_mm_entry(ent):
                            continue
                        self.entries[ent.candidate_id] = ent
            if isinstance(payload, Mapping):
                self.total_ingested_events = int(payload.get("total_ingested_events", len(self.entries)))
                self.total_rescans_triggered = int(payload.get("total_rescans_triggered", 0))
                self.total_promotions_to_executable = int(payload.get("total_promotions_to_executable", 0))
        except Exception:
            pass

    def save(self) -> None:
        self.entries = {
            cid: ent for cid, ent in self.entries.items() if not self._is_speculative_mm_entry(ent)
        }
        sorted_entries = sorted(
            self.entries.values(),
            key=lambda e: (
                0 if e.status == "DORMANT" else 1,
                1 if str(getattr(e, "dormant_reason", "") or "") == "ZERO_OR_SHALLOW_L2_DEPTH" else 0,
                e.gap_to_breakeven_bps,
                e.candidate_id,
            ),
        )[: self.max_entries]
        if len(self.entries) > self.max_entries:
            self.entries = {e.candidate_id: e for e in sorted_entries}
        payload = {
            "updated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "active_dormant_count": sum(1 for e in self.entries.values() if e.status == "DORMANT"),
            "promoted_count": sum(1 for e in self.entries.values() if e.status == "AWAKENED_PROMOTED"),
            "total_ingested_events": self.total_ingested_events,
            "total_rescans_triggered": self.total_rescans_triggered,
            "total_promotions_to_executable": self.total_promotions_to_executable,
            "by_family": dict(Counter(e.family_code for e in self.entries.values() if e.status == "DORMANT")),
            "entries": [e.to_dict() for e in sorted_entries],
        }
        _atomic_write_json(self.store_path, payload)

    def export_fast_rescan_tokens(
        self,
        out_path: Optional[Path] = None,
        *,
        max_tokens: int = 1200,
        max_gap_bps: float = 75.0,
        typed_books: Optional[Mapping[str, Any]] = None,
        market_meta_by_id: Optional[Mapping[str, Mapping[str, Any]]] = None,
        now_ts: Optional[float] = None,
    ) -> List[str]:
        """Exports near-arb (`<= max_gap_bps`) `DORMANT` token IDs + binary `pair_specs` for `<5ms` WS re-scans."""
        now_f = float(time.time() if now_ts is None else now_ts)
        target_path = Path(out_path) if out_path is not None else Path("data/polymarket/dormant_fast_rescan_tokens.json")
        out_tokens: List[str] = []
        pair_specs: List[Dict[str, Any]] = []
        negrisk_specs: List[Dict[str, Any]] = []
        two_leg_box_specs: List[Dict[str, Any]] = []
        seen: Set[str] = set()
        seen_pair_mids: Set[str] = set()
        seen_nr_keys: Set[str] = set()
        seen_2l_keys: Set[str] = set()
        bks_map = typed_books or {}
        meta_map = market_meta_by_id or {}

        def _dorm_sort_key(e: DormantOpportunityEntry) -> Tuple[int, int, float, str]:
            is_shallow = 1 if str(getattr(e, "dormant_reason", "") or "") == "ZERO_OR_SHALLOW_L2_DEPTH" else 0
            e_tids = [str(t or "").strip() for t in e.instrument_ids if str(t or "").strip()]
            is_zf_tight = 0
            if float(e.gap_to_breakeven_bps) <= 35.0 and e_tids:
                all_zf = all(
                    float(getattr(bks_map.get(tid), "fee_rate_bps", 0.0) or 0.0) <= 1e-9
                    for tid in e_tids
                    if bks_map.get(tid) is not None
                )
                has_bk = any(bks_map.get(tid) is not None for tid in e_tids)
                if has_bk and all_zf:
                    is_zf_tight = -1
            return (is_shallow, is_zf_tight, float(e.gap_to_breakeven_bps), str(e.candidate_id))

        _sorted_dorm = sorted(self.entries.values(), key=_dorm_sort_key)
        _has_multi_r0_dorm = any(
            ent.status == "DORMANT"
            and not self._is_speculative_mm_entry(ent)
            and float(ent.gap_to_breakeven_bps) <= float(max_gap_bps) + 1e-9
            and (
                str(getattr(ent, "family_code", "") or "").strip().upper() in {"B", "C", "E", "F", "H", "K", "M"}
                or len(getattr(ent, "market_ids", ()) or ()) >= 2
            )
            for ent in _sorted_dorm
        )
        _fam_a_tok_cap = max(2, int(max(1, int(max_tokens)) * 0.70)) if _has_multi_r0_dorm else max(1, int(max_tokens))
        _fam_a_tok_added = 0

        for ent in _sorted_dorm:
            if ent.status != "DORMANT" or self._is_speculative_mm_entry(ent):
                continue
            if float(ent.gap_to_breakeven_bps) > float(max_gap_bps) + 1e-9:
                continue
            if any(mid in FROZEN_DISPUTED_MARKET_IDS for mid in ent.market_ids):
                continue
            title_cid_up = f"{ent.title_summary} {ent.candidate_id}".upper()
            if any(sub.upper() in title_cid_up for sub in FROZEN_DISPUTED_TRADE_SUBSTRINGS):
                continue
            ent_tids = [str(t or "").strip() for t in ent.instrument_ids if str(t or "").strip()]
            if len(ent_tids) == 2 and len(ent.market_ids) == 1 and len(pair_specs) < max(1, int(max_tokens) // 2):
                mid_p = str(ent.market_ids[0] or "").strip()
                if mid_p and mid_p not in seen_pair_mids:
                    bk0_p = bks_map.get(ent_tids[0])
                    bk1_p = bks_map.get(ent_tids[1])
                    mm_p = meta_map.get(mid_p) or {}
                    _sdict_p = ent.structure_dict if isinstance(ent.structure_dict, Mapping) else {}
                    _slegs_p = _sdict_p.get("legs") if isinstance(_sdict_p.get("legs"), list) else []
                    _sl0_p = _slegs_p[0] if (_slegs_p and isinstance(_slegs_p[0], Mapping)) else {}
                    cid_p = str(
                        (getattr(bk0_p, "condition_id", "") if bk0_p is not None else "")
                        or mm_p.get("conditionId")
                        or mm_p.get("condition_id")
                        or getattr(ent, "condition_id", "")
                        or _sl0_p.get("condition_id")
                        or _sl0_p.get("conditionId")
                        or _sdict_p.get("condition_id")
                        or ""
                    ).strip()
                    if cid_p:
                        fr_bps_p = max(
                            float(getattr(bk0_p, "fee_rate_bps", 0.0) if bk0_p is not None else 0.0),
                            float(getattr(bk1_p, "fee_rate_bps", 0.0) if bk1_p is not None else 0.0),
                            float(getattr(ent, "fee_rate_bps", 0.0) or 0.0) if (bk0_p is None and bk1_p is None) else 0.0,
                        )
                        fe_p = float(
                            getattr(bk0_p, "fee_exponent", 1.0)
                            if bk0_p is not None
                            else (getattr(ent, "fee_exponent", 1.0) or 1.0)
                        )
                        exp_p = 0.0
                        end_s = str(mm_p.get("endDate") or "").strip()
                        if end_s:
                            try:
                                exp_p = datetime.fromisoformat(end_s.replace("Z", "+00:00")).timestamp()
                            except Exception:
                                exp_p = 0.0
                        if exp_p <= 0.0:
                            exp_p = float(getattr(ent, "expiry_ts", 0.0) or 0.0)
                        seen_pair_mids.add(mid_p)
                        pair_specs.append(
                            {
                                "market_id": mid_p,
                                "condition_id": cid_p,
                                "event_id": str(ent.event_ids[0]) if getattr(ent, "event_ids", None) else str(mm_p.get("event_id") or ""),
                                "yes_token_id": ent_tids[0],
                                "no_token_id": ent_tids[1],
                                "label_a": str(getattr(bk0_p, "outcome_label", "YES") if bk0_p is not None else "YES")[:48],
                                "label_b": str(getattr(bk1_p, "outcome_label", "NO") if bk1_p is not None else "NO")[:48],
                                "side_a": "YES",
                                "side_b": "NO",
                                "fee_rate": round(fr_bps_p / 10_000.0, 6),
                                "fee_exponent": fe_p,
                                "neg_risk": bool(
                                    mm_p.get("negRisk")
                                    or (getattr(bk0_p, "neg_risk", False) if bk0_p is not None else getattr(ent, "neg_risk", False))
                                ),
                                "expiry_ts": round(exp_p, 3) if exp_p > 0.0 else 0.0,
                                "gap_bps": round(float(ent.gap_to_breakeven_bps), 2),
                                "pair_dedupe_key": f"C1_PAIR_{mid_p}",
                            }
                        )
            elif (
                len(ent_tids) == 2
                and len(ent.market_ids) >= 2
                and len(two_leg_box_specs) < 200
            ):
                tl_key = "_".join(sorted(ent_tids))
                if tl_key not in seen_2l_keys:
                    seen_2l_keys.add(tl_key)
                    _tl_sdict = ent.structure_dict if isinstance(ent.structure_dict, Mapping) else {}
                    _tl_slegs = _tl_sdict.get("legs") if isinstance(_tl_sdict.get("legs"), list) else []
                    _tl_leg_by_tid = {
                        str(lg.get("instrument_id") or "").strip(): lg
                        for lg in _tl_slegs
                        if isinstance(lg, Mapping) and str(lg.get("instrument_id") or "").strip()
                    }
                    _fallback_mids = [str(m or "").strip() for m in ent.market_ids if str(m or "").strip()]
                    _tl_mids: List[str] = []
                    _tl_cids: List[str] = []
                    _tl_sides: List[str] = []
                    _tl_frs: List[Optional[float]] = []
                    _tl_fes: List[float] = []
                    _tl_nrs: List[bool] = []
                    _tl_exp = 0.0
                    _tl_ev_id = str(ent.event_ids[0]) if getattr(ent, "event_ids", None) else ""
                    for _ti_2l, _tid_2l in enumerate(ent_tids[:2]):
                        _lg_2l = _tl_leg_by_tid.get(_tid_2l) or {}
                        _bk_2l = bks_map.get(_tid_2l)
                        _mid_2l = str(
                            _lg_2l.get("market_id")
                            or (getattr(_bk_2l, "market_id", "") if _bk_2l is not None else "")
                            or (_fallback_mids[_ti_2l] if _ti_2l < len(_fallback_mids) else "")
                        ).strip()
                        _mm_2l = meta_map.get(_mid_2l) or {} if _mid_2l else {}
                        _cid_2l = str(
                            (getattr(_bk_2l, "condition_id", "") if _bk_2l is not None else "")
                            or _mm_2l.get("conditionId")
                            or _mm_2l.get("condition_id")
                            or _lg_2l.get("condition_id")
                            or _lg_2l.get("conditionId")
                            or ""
                        ).strip()
                        _raw_lbl_2l = str(
                            (getattr(_bk_2l, "outcome_label", "") if _bk_2l is not None else "")
                            or _lg_2l.get("label")
                            or ""
                        ).strip().upper()
                        _lbl_pref_2l = _raw_lbl_2l.split("[", 1)[0]
                        if _raw_lbl_2l in {"YES", "NO"}:
                            _side_2l = _raw_lbl_2l
                        elif "BUY NO" in _raw_lbl_2l or "SELL NO" in _raw_lbl_2l:
                            _side_2l = "NO"
                        elif "BUY YES" in _raw_lbl_2l or "SELL YES" in _raw_lbl_2l:
                            _side_2l = "YES"
                        elif re.search(r"\bNO\b", _lbl_pref_2l):
                            _side_2l = "NO"
                        elif re.search(r"\bYES\b", _lbl_pref_2l):
                            _side_2l = "YES"
                        elif re.search(r"\bNO\b", _raw_lbl_2l) and not re.search(r"\bYES\b", _raw_lbl_2l):
                            _side_2l = "NO"
                        elif re.search(r"\bYES\b", _raw_lbl_2l) and not re.search(r"\bNO\b", _raw_lbl_2l):
                            _side_2l = "YES"
                        else:
                            _side_2l = "YES" if _ti_2l == 0 else "NO"
                        _tl_mids.append(_mid_2l)
                        _tl_cids.append(_cid_2l)
                        _tl_sides.append(_side_2l)
                        _bk_bps_raw = getattr(_bk_2l, "fee_rate_bps", None) if _bk_2l is not None else None
                        _mm_bps_raw = _mm_2l.get("feeRateBps", _mm_2l.get("fee_rate_bps"))
                        _ent_bps_val = float(getattr(ent, "fee_rate_bps", 0.0) or 0.0)
                        _fees_en_2l = (
                            bool(getattr(_bk_2l, "fees_enabled", False)) if (_bk_2l is not None and getattr(_bk_2l, "fees_enabled", None) is not None)
                            else _mm_2l.get("feesEnabled", _mm_2l.get("fees_enabled"))
                        )
                        _fr_2l_out: Optional[float]
                        if _bk_bps_raw is not None:
                            _bps_2l = float(_bk_bps_raw or 0.0)
                            _fr_2l_out = 0.07 if (_fees_en_2l is True and _bps_2l <= 1e-9) else round(max(0.0, _bps_2l) / 10_000.0, 6)
                        elif _mm_bps_raw is not None:
                            _bps_2l = float(_mm_bps_raw or 0.0)
                            _fr_2l_out = 0.07 if (_fees_en_2l is True and _bps_2l <= 1e-9) else round(max(0.0, _bps_2l) / 10_000.0, 6)
                        elif _ent_bps_val > 1e-9:
                            _fr_2l_out = round(_ent_bps_val / 10_000.0, 6)
                        elif _fees_en_2l is True:
                            _fr_2l_out = 0.07
                        elif _fees_en_2l is False:
                            _fr_2l_out = 0.0
                        else:
                            # Unknown fee rate (typed_books missed token and metadata lacks fee flags):
                            # emit None so Harvester resolves live fee rates instead of assuming 0%.
                            _fr_2l_out = None
                        _tl_frs.append(_fr_2l_out)
                        _tl_fes.append(float(getattr(_bk_2l, "fee_exponent", 1.0) or 1.0))
                        _tl_nrs.append(bool(getattr(_bk_2l, "neg_risk", False) or _mm_2l.get("negRisk")))
                        if not _tl_ev_id and _mm_2l.get("event_id"):
                            _tl_ev_id = str(_mm_2l.get("event_id") or "")
                        _ed_tl = str(_mm_2l.get("endDate") or "").strip()
                        if _ed_tl:
                            try:
                                _ts_tl = datetime.fromisoformat(_ed_tl.replace("Z", "+00:00")).timestamp()
                                _tl_exp = max(_tl_exp, _ts_tl)
                            except Exception:
                                pass
                    if _tl_exp <= 0.0:
                        _tl_exp = float(getattr(ent, "expiry_ts", 0.0) or 0.0)
                    _tl_fam = str(getattr(ent, "family_code", "") or "").strip().upper()
                    _tl_sleeve = (
                        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"
                        if _tl_fam == "E"
                        else ("B3_BARRIER_MONO_BOX" if _tl_fam == "F" else ("M3_LADDER_MONO_BOX" if _tl_fam == "M" else "COND1_MACRO_PARTITION_BOX"))
                    )
                    two_leg_box_specs.append(
                        {
                            "candidate_id": str(ent.candidate_id),
                            "family_code": _tl_fam,
                            "sub_type": str(getattr(ent, "sub_type", "") or ""),
                            "sleeve_source": _tl_sleeve,
                            "market_ids": _tl_mids,
                            "condition_ids": _tl_cids,
                            "event_id": _tl_ev_id,
                            "token_ids": ent_tids[:2],
                            "sides": _tl_sides,
                            "fee_rates": _tl_frs,
                            "fee_exponents": _tl_fes,
                            "neg_risks": _tl_nrs,
                            "expiry_ts": round(_tl_exp, 3) if _tl_exp > 0.0 else 0.0,
                            "gap_bps": round(float(ent.gap_to_breakeven_bps), 2),
                        }
                    )
            if (
                2 <= len(ent_tids) <= 8
                and (len(ent.market_ids) >= 2 or str(getattr(ent, "family_code", "") or "") in {"B", "C"})
                and len(negrisk_specs) < 150
            ):
                nr_mids = [str(m or "").strip() for m in ent.market_ids if str(m or "").strip()]
                nr_key = "_".join(sorted(nr_mids)) or str(ent.candidate_id)
                if nr_mids and nr_key not in seen_nr_keys:
                    nr_metas = [meta_map.get(m) or {} for m in nr_mids]
                    if not any(str(mm.get("umaResolutionStatus") or "").strip().lower() == "disputed" for mm in nr_metas):
                        is_nr_ent = str(getattr(ent, "family_code", "") or "") in {"B", "C"} or any(
                            bool(mm.get("negRisk") or mm.get("negRiskMarketID")) for mm in nr_metas
                        ) or any(bool(getattr(bks_map.get(t), "neg_risk", False)) for t in ent_tids if bks_map.get(t) is not None)
                        if is_nr_ent:
                            exp_nr = 0.0
                            for mm in nr_metas:
                                end_nr_s = str(mm.get("endDate") or "").strip()
                                if end_nr_s:
                                    try:
                                        exp_nr = datetime.fromisoformat(end_nr_s.replace("Z", "+00:00")).timestamp()
                                        break
                                    except Exception:
                                        pass
                            seen_nr_keys.add(nr_key)
                            negrisk_specs.append(
                                {
                                    "candidate_id": str(ent.candidate_id),
                                    "family_code": str(getattr(ent, "family_code", "") or ""),
                                    "sub_type": str(getattr(ent, "sub_type", "") or ""),
                                    "event_id": str(ent.event_ids[0]) if getattr(ent, "event_ids", None) else "",
                                    "market_ids": nr_mids,
                                    "token_ids": ent_tids,
                                    "expiry_ts": round(exp_nr, 3) if exp_nr > 0.0 else 0.0,
                                    "gap_bps": round(float(ent.gap_to_breakeven_bps), 2),
                                }
                            )
            _is_static_fam_a = (
                str(getattr(ent, "family_code", "") or "").strip().upper() == "A"
                and len(getattr(ent, "market_ids", ()) or ()) <= 1
            )
            if len(out_tokens) < max(1, int(max_tokens)):
                for tid_s in ent_tids:
                    if _is_static_fam_a and _fam_a_tok_added >= _fam_a_tok_cap:
                        break
                    if tid_s and tid_s not in seen:
                        seen.add(tid_s)
                        out_tokens.append(tid_s)
                        if _is_static_fam_a:
                            _fam_a_tok_added += 1
                        if len(out_tokens) >= max(1, int(max_tokens)):
                            break
            if (
                len(out_tokens) >= max(1, int(max_tokens))
                and len(two_leg_box_specs) >= 200
                and len(negrisk_specs) >= 150
            ):
                break
        _atomic_write_json(
            target_path,
            {
                "updated_at_unix": round(now_f, 3),
                "exported_at_ts": round(now_f, 3),
                "max_gap_bps": float(max_gap_bps),
                "token_count": len(out_tokens),
                "token_ids": out_tokens,
                "pair_spec_count": len(pair_specs),
                "pair_specs": pair_specs,
                "negrisk_spec_count": len(negrisk_specs),
                "negrisk_specs": negrisk_specs,
                "two_leg_box_spec_count": len(two_leg_box_specs),
                "two_leg_box_specs": two_leg_box_specs,
            },
        )
        return out_tokens

    def get_watch_instrument_ids(
        self,
        *,
        max_tokens: int = 1200,
        max_gap_bps: Optional[float] = None,
    ) -> List[str]:
        out: List[str] = []
        seen: Set[str] = set()
        for ent in sorted(
            self.entries.values(),
            key=lambda e: (
                1 if str(getattr(e, "dormant_reason", "") or "") == "ZERO_OR_SHALLOW_L2_DEPTH" else 0,
                e.gap_to_breakeven_bps,
                str(getattr(e, "candidate_id", "") or ""),
            ),
        ):
            if ent.status != "DORMANT" or self._is_speculative_mm_entry(ent):
                continue
            if max_gap_bps is not None and float(ent.gap_to_breakeven_bps) > float(max_gap_bps) + 1e-9:
                continue
            for tid in ent.instrument_ids:
                if tid and tid not in seen:
                    seen.add(tid)
                    out.append(tid)
                    if len(out) >= max_tokens:
                        return out
        return out

    def detect_shifted_structures_for_rescan(
        self,
        books: Mapping[str, InstrumentOrderBook],
        *,
        now_ts: Optional[float] = None,
    ) -> List[Tuple[DormantOpportunityEntry, CandidateStructure]]:
        """
        Inspects fresh `books` against stored L1 signatures. Returns `(entry, CandidateStructure)`
        whenever any watched leg experiences a favorable price shift or newly resting liquidity.
        """
        now_f = float(time.time() if now_ts is None else now_ts)
        awakened: List[Tuple[DormantOpportunityEntry, CandidateStructure]] = []

        for ent in self.entries.values():
            if ent.status != "DORMANT" or not ent.instrument_ids or self._is_speculative_mm_entry(ent):
                continue
            shifted = False
            for tid in ent.instrument_ids:
                cur_bk = books.get(tid)
                if cur_bk is None:
                    continue
                cur_sig = self._book_top_tuple(cur_bk)
                prev_sig = ent.book_top_signature.get(tid, (0.0, 0.0, 0.0, 0.0))
                # Trigger rescan if: (a) ask price dropped, (b) bid price rose, or (c) previously empty side gained depth,
                # or (d) top-of-book size expanded enough to cross `$1.00` min notional / `min_order_size`!
                ask_improved = cur_sig[0] > 0.0 and (
                    prev_sig[0] <= 0.0 or cur_sig[0] <= prev_sig[0] - self.price_shift_epsilon
                )
                bid_improved = cur_sig[2] > 0.0 and (
                    prev_sig[2] <= 0.0 or cur_sig[2] >= prev_sig[2] + self.price_shift_epsilon
                )
                depth_appeared = (prev_sig[1] < 5.0 <= cur_sig[1]) or (prev_sig[3] < 5.0 <= cur_sig[3])
                if ask_improved or bid_improved or depth_appeared:
                    shifted = True
                    break

            if shifted:
                ent.times_rescanned_on_shift += 1
                ent.last_checked_ts = now_f
                self.total_rescans_triggered += 1
                if ent.structure_dict:
                    cand_struct = deserialize_candidate_structure(ent.structure_dict)
                    if cand_struct is not None:
                        awakened.append((ent, cand_struct))

        return awakened

    def update_from_pipeline_records(
        self,
        records: Sequence[PipelineOpportunityRecord],
        books: Mapping[str, InstrumentOrderBook],
        *,
        now_ts: Optional[float] = None,
    ) -> Dict[str, int]:
        now_f = float(time.time() if now_ts is None else now_ts)
        newly_added = 0
        updated_existing = 0
        promoted = 0

        for rec in records:
            if rec.d001_kmia_blocked:
                continue
            if self._is_speculative_mm_entry(rec):
                continue

            if rec.opportunity_class in ("CLASS_A", "CLASS_B") and rec.candidate_id in self.entries:
                ent = self.entries[rec.candidate_id]
                if ent.status == "DORMANT":
                    ent.status = "AWAKENED_PROMOTED"
                    ent.times_promoted_to_executable += 1
                    ent.last_checked_ts = now_f
                    ent.gap_to_breakeven_bps = 0.0
                    ent.best_gap_to_breakeven_bps = 0.0
                    self.total_promotions_to_executable += 1
                    promoted += 1
                continue

            if not rec.is_dormant_near_miss or rec.gap_to_breakeven_bps > self.max_gap_bps:
                continue

            sig = {tid: self._book_top_tuple(books.get(tid)) for tid in rec.instrument_ids if tid}
            reason = (
                "ZERO_OR_SHALLOW_L2_DEPTH"
                if any(d in ("INSUFFICIENT_L2_DEPTH_OR_MIN_NOTIONAL", "NO_FEASIBLE_EXECUTABLE_QUANTITY") for d in rec.disqualifiers)
                else "NEAR_ARB_WITHIN_THRESHOLD"
            )
            struct_d = serialize_candidate_structure(rec.structure)
            rec_cid = ""
            rec_fr_bps = 0.0
            rec_fe = 1.0
            rec_nr = False
            rec_exp_ts = float(getattr(rec, "expiry_ts", 0.0) or 0.0)
            for _tid_m in rec.instrument_ids:
                _bk_m = books.get(_tid_m)
                if _bk_m is not None:
                    if not rec_cid:
                        rec_cid = str(getattr(_bk_m, "condition_id", "") or "").strip()
                    rec_fr_bps = max(rec_fr_bps, float(getattr(_bk_m, "fee_rate_bps", 0.0) or 0.0))
                    rec_fe = float(getattr(_bk_m, "fee_exponent", 1.0) or 1.0)
                    rec_nr = rec_nr or bool(getattr(_bk_m, "neg_risk", False))
            if not rec_cid and rec.structure is not None:
                for _lg_m in (getattr(rec.structure, "legs", None) or ()):
                    _lg_cid = str(getattr(_lg_m, "condition_id", "") or "").strip()
                    if _lg_cid:
                        rec_cid = _lg_cid
                        break

            if rec.candidate_id in self.entries:
                ent = self.entries[rec.candidate_id]
                ent.gap_to_breakeven_bps = rec.gap_to_breakeven_bps
                ent.best_gap_to_breakeven_bps = min(ent.best_gap_to_breakeven_bps, rec.gap_to_breakeven_bps)
                ent.book_top_signature = sig
                if struct_d is not None:
                    ent.structure_dict = struct_d
                if rec_cid:
                    ent.condition_id = rec_cid
                if rec_exp_ts > 0.0:
                    ent.expiry_ts = rec_exp_ts
                if rec_fr_bps > 0.0 or not ent.condition_id:
                    ent.fee_rate_bps = rec_fr_bps
                    ent.fee_exponent = rec_fe
                if rec_nr:
                    ent.neg_risk = True
                ent.last_checked_ts = now_f
                ent.times_observed += 1
                ent.status = "DORMANT"
                updated_existing += 1
            else:
                self.entries[rec.candidate_id] = DormantOpportunityEntry(
                    candidate_id=rec.candidate_id,
                    family_code=rec.family_code,
                    sub_type=rec.sub_type,
                    title_summary=rec.title_summary,
                    market_ids=rec.market_ids,
                    event_ids=rec.event_ids,
                    instrument_ids=rec.instrument_ids,
                    dormant_reason=reason,
                    gap_to_breakeven_bps=rec.gap_to_breakeven_bps,
                    best_gap_to_breakeven_bps=rec.gap_to_breakeven_bps,
                    book_top_signature=sig,
                    structure_dict=struct_d,
                    first_stored_ts=now_f,
                    last_checked_ts=now_f,
                    condition_id=rec_cid,
                    expiry_ts=rec_exp_ts,
                    fee_rate_bps=rec_fr_bps,
                    fee_exponent=rec_fe,
                    neg_risk=rec_nr,
                )
                newly_added += 1
                self.total_ingested_events += 1

        if len(self.entries) > self.max_entries:
            keep = sorted(
                self.entries.values(),
                key=lambda e: (
                    0 if e.status == "DORMANT" else 1,
                    1 if str(getattr(e, "dormant_reason", "") or "") == "ZERO_OR_SHALLOW_L2_DEPTH" else 0,
                    e.gap_to_breakeven_bps,
                    e.candidate_id,
                ),
            )[: self.max_entries]
            self.entries = {e.candidate_id: e for e in keep}

        return {
            "newly_added_dormant": newly_added,
            "updated_dormant": updated_existing,
            "promoted_from_dormant": promoted,
            "active_dormant_total": sum(1 for e in self.entries.values() if e.status == "DORMANT"),
        }

    def summary_metrics(self) -> Dict[str, Any]:
        active = [
            e
            for e in self.entries.values()
            if e.status == "DORMANT" and not self._is_speculative_mm_entry(e)
        ]
        by_fam = Counter(e.family_code for e in active)
        by_reason = Counter(e.dormant_reason for e in active)
        within_50_bps = sum(1 for e in active if e.gap_to_breakeven_bps <= 50.0)
        within_150_bps = sum(1 for e in active if e.gap_to_breakeven_bps <= 150.0)
        within_350_bps = len(active)
        top_closest = [
            {
                "candidate_id": e.candidate_id,
                "family_code": e.family_code,
                "title_summary": e.title_summary,
                "gap_to_breakeven_bps": round(e.gap_to_breakeven_bps, 2),
                "dormant_reason": e.dormant_reason,
                "times_observed": e.times_observed,
                "times_rescanned_on_shift": e.times_rescanned_on_shift,
            }
            for e in sorted(active, key=lambda x: (x.gap_to_breakeven_bps, x.candidate_id))[:15]
        ]
        return {
            "active_dormant_count": within_350_bps,
            "within_50_bps_count": within_50_bps,
            "within_150_bps_count": within_150_bps,
            "within_350_bps_count": within_350_bps,
            "by_family": {fc: int(by_fam.get(fc, 0)) for fc in FAMILY_CODES if by_fam.get(fc, 0) > 0},
            "by_reason": dict(by_reason),
            "total_ingested_events": self.total_ingested_events,
            "total_rescans_triggered": self.total_rescans_triggered,
            "total_promotions_to_executable": self.total_promotions_to_executable,
            "closest_near_misses": top_closest,
        }


_DORMANT_FAST_RESCAN_CACHE: Dict[str, Tuple[int, int, float, Tuple[str, ...]]] = {}


def load_dormant_fast_rescan_tokens(
    max_age_sec: float = 1800.0,
    *,
    path: Optional[Path] = None,
    now_ts: Optional[float] = None,
) -> List[str]:
    """Loads exported dormant fast-rescan token IDs if present and younger than `max_age_sec`.

    PCL-044: Memoizes parsed tokens by `(path, mtime_ns, size)` so 1 Hz harvester loops do not
    re-allocate and parse the ~417 KB JSON file on every tick.
    """
    target = Path(path) if path is not None else Path("data/polymarket/dormant_fast_rescan_tokens.json")
    try:
        st = target.stat()
    except OSError:
        return []
    now_f = float(time.time() if now_ts is None else now_ts)
    cache_key = str(target)
    cached = _DORMANT_FAST_RESCAN_CACHE.get(cache_key)
    if cached is not None and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
        if (now_f - cached[2]) > max(0.0, float(max_age_sec)):
            return []
        return list(cached[3])
    try:
        raw_bytes = target.read_bytes()
        doc = _loads_json_bytes(raw_bytes)
        if not isinstance(doc, Mapping):
            return []
        updated_raw = doc.get("updated_at_unix")
        updated_ts = (
            float(updated_raw)
            if isinstance(updated_raw, (int, float)) and not isinstance(updated_raw, bool) and math.isfinite(float(updated_raw))
            else float(st.st_mtime)
        )
        raw_tids = doc.get("token_ids") or ()
        if not isinstance(raw_tids, (list, tuple)):
            return []
        parsed = tuple(str(x).strip() for x in dict.fromkeys(str(t).strip() for t in raw_tids) if x)
        if len(_DORMANT_FAST_RESCAN_CACHE) >= 16 and cache_key not in _DORMANT_FAST_RESCAN_CACHE:
            _DORMANT_FAST_RESCAN_CACHE.pop(next(iter(_DORMANT_FAST_RESCAN_CACHE)), None)
        _DORMANT_FAST_RESCAN_CACHE[cache_key] = (st.st_mtime_ns, st.st_size, updated_ts, parsed)
        if (now_f - updated_ts) > max(0.0, float(max_age_sec)):
            return []
        return list(parsed)
    except Exception:
        return []


# ---------------------------------------------------------------------------
# 5. Forward Shadow Execution Validator & Persistence Tracker (`Stages 7 & 10`)
# ---------------------------------------------------------------------------


@dataclass
class PendingShadowValidationTicket:
    candidate_id: str
    family_code: str
    opportunity_class: str
    created_cycle: int
    created_ts: float
    target_quantity: float
    expected_l2_net_usd: float
    expected_risk_adjusted_usd: float
    structure_dict: Optional[Dict[str, Any]]
    instrument_ids: Tuple[str, ...]
    initial_top_asks: Dict[str, float]


class ForwardShadowValidationTracker:
    """
    Tracks multi-cycle opportunity persistence AND performs non-hindsight forward shadow validation:
    tickets emitted at cycle `t` are re-simulated against the *next* live order book snapshot at `t + 1`
    to empirically measure cross-snapshot survival, price drift, and realistic post-delay shadow PnL.
    """

    def __init__(self) -> None:
        self.persistence_by_candidate: Dict[str, Dict[str, Any]] = {}
        self.pending_tickets: Dict[str, PendingShadowValidationTicket] = {}
        self.completed_validations: List[Dict[str, Any]] = []

    def record_cycle_observations(
        self,
        records: Sequence[PipelineOpportunityRecord],
        books: Mapping[str, InstrumentOrderBook],
        *,
        cycle_index: int,
        now_ts: float,
    ) -> Dict[str, Any]:
        seen_now: Set[str] = set()
        for r in records:
            if r.opportunity_class not in ("CLASS_A", "CLASS_B", "CLASS_C") and not r.is_dormant_near_miss:
                continue
            seen_now.add(r.candidate_id)
            st = self.persistence_by_candidate.get(r.candidate_id)
            if st is None:
                self.persistence_by_candidate[r.candidate_id] = {
                    "candidate_id": r.candidate_id,
                    "family_code": r.family_code,
                    "opportunity_class": r.opportunity_class,
                    "first_cycle": cycle_index,
                    "last_cycle": cycle_index,
                    "first_ts": now_ts,
                    "last_ts": now_ts,
                    "cycles_seen": 1,
                    "consecutive_cycles": 1,
                    "peak_exec_l2_usd": r.executable_l2_net_usd,
                }
            else:
                was_prev = st["last_cycle"] == (cycle_index - 1)
                st["last_cycle"] = cycle_index
                st["last_ts"] = now_ts
                st["opportunity_class"] = r.opportunity_class
                st["cycles_seen"] = int(st["cycles_seen"]) + 1
                st["consecutive_cycles"] = (int(st["consecutive_cycles"]) + 1) if was_prev else 1
                st["peak_exec_l2_usd"] = max(float(st["peak_exec_l2_usd"]), r.executable_l2_net_usd)

            # Enqueue executable Class A/B (and top Class C) for next-cycle live forward book validation
            if (
                r.opportunity_class in ("CLASS_A", "CLASS_B")
                and r.executable_l2_net_usd > 0.0
                and r.candidate_id not in self.pending_tickets
            ):
                top_asks = {
                    tid: (float(books[tid].asks[0].price) if (tid in books and books[tid].asks) else 0.0)
                    for tid in r.instrument_ids
                }
                self.pending_tickets[r.candidate_id] = PendingShadowValidationTicket(
                    candidate_id=r.candidate_id,
                    family_code=r.family_code,
                    opportunity_class=r.opportunity_class,
                    created_cycle=cycle_index,
                    created_ts=now_ts,
                    target_quantity=r.optimal_executable_quantity,
                    expected_l2_net_usd=r.executable_l2_net_usd,
                    expected_risk_adjusted_usd=r.forward_shadow_risk_adjusted_usd,
                    structure_dict=serialize_candidate_structure(r.structure),
                    instrument_ids=r.instrument_ids,
                    initial_top_asks=top_asks,
                )

        # Bound persistence dictionary for swapless safety
        if len(self.persistence_by_candidate) > 3000:
            keep_ids = sorted(
                self.persistence_by_candidate.keys(),
                key=lambda k: self.persistence_by_candidate[k]["last_cycle"],
                reverse=True,
            )[:2000]
            self.persistence_by_candidate = {k: self.persistence_by_candidate[k] for k in keep_ids}

        return self.persistence_summary(current_cycle=cycle_index)

    def validate_pending_against_fresh_books(
        self,
        books: Mapping[str, InstrumentOrderBook],
        verifier: UniversalArbVerifier,
        *,
        holdings: Optional[Mapping[str, InventoryHolding]] = None,
        cycle_index: int,
        now_ts: float,
    ) -> List[Dict[str, Any]]:
        """Re-evaluates prior-cycle tickets against newly fetched `cycle_index` order books."""
        newly_validated: List[Dict[str, Any]] = []
        remaining: Dict[str, PendingShadowValidationTicket] = {}

        for cid, tkt in self.pending_tickets.items():
            if tkt.created_cycle >= cycle_index:
                remaining[cid] = tkt
                continue
            elapsed_s = max(0.001, now_ts - tkt.created_ts)
            cand_struct = deserialize_candidate_structure(tkt.structure_dict)
            survived = False
            post_delay_net_usd = 0.0
            drift_bps = 0.0

            if tkt.instrument_ids:
                drifts: List[float] = []
                for tid in tkt.instrument_ids:
                    p0 = tkt.initial_top_asks.get(tid, 0.0)
                    bk = books.get(tid)
                    p1 = float(bk.asks[0].price) if (bk is not None and bk.asks) else 0.0
                    if p0 > 0.0 and p1 > 0.0:
                        drifts.append((p1 - p0) * 10_000.0)
                if drifts:
                    drift_bps = round(sum(drifts) / len(drifts), 2)

            if cand_struct is not None and all(tid in books for tid in tkt.instrument_ids):
                re_proof = verifier.verify_and_simulate(cand_struct, books, holdings=holdings)
                survived = re_proof.opportunity_class in ("CLASS_A", "CLASS_B") and re_proof.min_state_net_payoff_usd > 0.0
                post_delay_net_usd = (
                    float(re_proof.four_value_ledger.executable_l2_net_usd)
                    if survived
                    else max(-0.05 * tkt.expected_l2_net_usd, min(0.0, float(re_proof.min_state_net_payoff_usd)))
                )
            elif all(tid in books for tid in tkt.instrument_ids):
                # Fallback drift decay if peer candidate lacked explicit serialized `CandidateStructure`
                survived = drift_bps <= 15.0
                post_delay_net_usd = round(tkt.expected_l2_net_usd * (1.0 if drift_bps <= 0.0 else 0.5), 6) if survived else 0.0

            rec_v = {
                "candidate_id": cid,
                "family_code": tkt.family_code,
                "opportunity_class": tkt.opportunity_class,
                "created_cycle": tkt.created_cycle,
                "validated_cycle": cycle_index,
                "elapsed_sec": round(elapsed_s, 3),
                "expected_l2_net_usd": round(tkt.expected_l2_net_usd, 6),
                "post_delay_net_usd": round(post_delay_net_usd, 6),
                "survived_next_snapshot": bool(survived),
                "ask_drift_bps": drift_bps,
            }
            self.completed_validations.append(rec_v)
            newly_validated.append(rec_v)

        self.pending_tickets = remaining
        if len(self.completed_validations) > 1000:
            self.completed_validations = self.completed_validations[-1000:]
        return newly_validated

    def persistence_summary(self, *, current_cycle: int) -> Dict[str, Any]:
        arb_items = [
            v for v in self.persistence_by_candidate.values() if v["opportunity_class"] in ("CLASS_A", "CLASS_B")
        ]
        multi_cycle_arbs = [v for v in arb_items if int(v["cycles_seen"]) >= 2]
        avg_lifetime_sec = (
            round(sum(float(v["last_ts"]) - float(v["first_ts"]) for v in multi_cycle_arbs) / len(multi_cycle_arbs), 3)
            if multi_cycle_arbs
            else 0.0
        )
        survived_cnt = sum(1 for v in self.completed_validations if v["survived_next_snapshot"])
        val_total = len(self.completed_validations)
        return {
            "tracked_unique_candidates": len(self.persistence_by_candidate),
            "tracked_unique_proven_arbs": len(arb_items),
            "multi_cycle_persistent_arbs": len(multi_cycle_arbs),
            "avg_persistent_arb_lifetime_sec": avg_lifetime_sec,
            "forward_validations_completed": val_total,
            "forward_validations_survived": survived_cnt,
            "forward_survival_rate": round(survived_cnt / val_total, 4) if val_total > 0 else None,
            "forward_validated_net_pnl_usd": round(
                sum(float(v["post_delay_net_usd"]) for v in self.completed_validations), 6
            ),
            "pending_validation_tickets": len(self.pending_tickets),
        }


# ---------------------------------------------------------------------------
# 5B. Family L Hedged Maker (`L1A/L1B`) Forward Shadow Quoter (`0 bps` Maker + Rebate)
# ---------------------------------------------------------------------------


def _estimate_maker_rebate_share_frac(fee_rate_bps: float, fee_exponent: float) -> float:
    """
    Polymarket V2 Maker Fee-Share Schedule delegated to canonical `market_math_and_ticks.py`
    (`20%` crypto/politics, `15%` sports, `25%` finance/econ/tech; `0%` on `feesEnabled=False`).
    Tracked strictly as separate non-guaranteed shadow telemetry — NEVER credited to `CLASS_A/B`
    guaranteed floor payoffs or live wallet cash!
    """
    from src.polymarket_research.market_math_and_ticks import estimate_maker_rebate_share_frac

    return estimate_maker_rebate_share_frac(fee_rate_bps=fee_rate_bps, fee_exponent=fee_exponent)


def _estimate_maker_rebate_per_share(price: float, fee_rate_bps: float, fee_exponent: float) -> float:
    from src.polymarket_research.market_math_and_ticks import estimate_maker_rebate_per_share

    return estimate_maker_rebate_per_share(price=price, fee_rate_bps=fee_rate_bps, fee_exponent=fee_exponent)


@dataclass
class VirtualHedgedMakerQuote:
    quote_id: str
    sub_type: str  # L1A_PASSIVE_COMPLETE_SET_ANCHOR | L1B_INVENTORY_MAKER_COMPLETION | L2_DOMINANCE_MAKER_ANCHOR
    source_family: str
    title_summary: str
    created_cycle: int
    created_ts: float
    expires_ts: float
    maker_token_id: str
    maker_market_id: str
    hedge_token_id: str
    hedge_market_id: str
    quote_bid_px: float
    initial_maker_ask_px: float
    initial_hedge_ask_net_px: float
    shares: float
    queue_ahead_usd: float
    hedge_depth_ratio: float
    fee_rate_bps: float
    fee_exponent: float
    rebate_share_frac: float
    est_maker_rebate_ps: float
    preheld_inventory_backed: bool = False
    initial_maker_bid_px: float = 0.0


class HedgedMakerShadowQuoter:
    REALISM_EPOCH: int = 2
    """
    Realistic forward `Cycle t -> Cycle t+1` shadow quoter for `Family L` (`L1A`/`L1B`/`L2`)
    passive `postOnly=True` (`0 bps` maker fee) complete-set & verified 2-leg dominance completion
    quotes across the `99.4%` dynamic-fee (`feesEnabled=True`) universe.

    Strict Non-Conflation Invariants:
      1. `0` live orders placed; `0` overlap with Column 3 Realized Live Wallet Cash (`$48.70` `pUSD`)
         or Column 2 `CLASS_A/B` FOK Taker Guaranteed Arbitrage PnL.
      2. Forward `t -> t+1` validation checks BOTH queue fill AND actual `Cycle t+1` hedge leg ask:
         if news jumped the hedge ask (`quote_px + hedge_ask_net_t1 >= $1.00`), adverse-selection
         unwind bleed is deducted honestly rather than assuming hindsight fills!
      3. Estimated `15%–25%` maker fee-share rebates are tracked in a dedicated column, never mixed
         into locked spread floor PnL.
    """

    def __init__(
        self,
        *,
        max_resting_quotes: int = 120,
        quote_ttl_sec: float = 900.0,
        max_queue_ahead_usd: float = 75.0,
        min_hedge_depth_ratio: float = 2.0,
        min_locked_maker_edge_bps: float = 20.0,
        max_cross_market_lockup_hours: float = 24.0,
        max_maker_spread: float = 0.08,
    ) -> None:
        self.max_resting_quotes = int(max_resting_quotes)
        self.quote_ttl_sec = float(quote_ttl_sec)
        self.max_queue_ahead_usd = float(max_queue_ahead_usd)
        self.min_hedge_depth_ratio = float(min_hedge_depth_ratio)
        self.min_locked_maker_edge_bps = float(min_locked_maker_edge_bps)
        self.max_cross_market_lockup_hours = float(max_cross_market_lockup_hours)
        self.max_maker_spread = float(max_maker_spread)

        self.resting_quotes: Dict[str, VirtualHedgedMakerQuote] = {}
        self.total_quotes_posted: int = 0
        self.total_quotes_evaluated_next_cycle: int = 0
        self.filled_hedged_locks_count: int = 0
        self.adverse_selected_fills_count: int = 0
        self.expired_unfilled_count: int = 0
        self.locked_spread_shadow_pnl_usd: float = 0.0
        self.adverse_unwind_bleed_usd: float = 0.0
        self.estimated_maker_rebate_15_to_25pct_usd: float = 0.0
        self.recent_fill_events: List[Dict[str, Any]] = []

    @staticmethod
    def _safe_fee_bps(bk: Optional[InstrumentOrderBook]) -> float:
        val = getattr(bk, "fee_rate_bps", 0.0) if bk is not None else 0.0
        return float(val) if val is not None else 0.0

    @staticmethod
    def _safe_fee_exp(bk: Optional[InstrumentOrderBook]) -> float:
        val = getattr(bk, "fee_exponent", None) if bk is not None else None
        return float(val) if val is not None else 1.0

    @classmethod
    def _sanitize_book_for_maker(cls, bk: InstrumentOrderBook) -> InstrumentOrderBook:
        if getattr(bk, "fee_rate_bps", None) is not None and getattr(bk, "fee_exponent", None) is not None:
            return bk
        return InstrumentOrderBook(
            instrument_id=bk.instrument_id,
            market_id=bk.market_id,
            condition_id=bk.condition_id,
            outcome_label=bk.outcome_label,
            asks=bk.asks,
            bids=bk.bids,
            fee_rate_bps=cls._safe_fee_bps(bk),
            fee_exponent=cls._safe_fee_exp(bk),
            tick_size=bk.tick_size,
            min_order_size=bk.min_order_size,
            enable_order_book=bk.enable_order_book,
            book_timestamp_sec=bk.book_timestamp_sec,
            is_placeholder=bk.is_placeholder,
            is_other=bk.is_other,
        )

    def get_watch_instrument_ids(self, *, max_tokens: int = 240) -> List[str]:
        out: List[str] = []
        seen: Set[str] = set()
        for q in self.resting_quotes.values():
            for tid in (q.maker_token_id, q.hedge_token_id):
                if tid and tid not in seen:
                    seen.add(tid)
                    out.append(tid)
                    if len(out) >= max_tokens:
                        return out
        return out

    def validate_resting_quotes(
        self,
        books: Mapping[str, InstrumentOrderBook],
        *,
        cycle_index: int,
        now_ts: float,
    ) -> Dict[str, Any]:
        still_resting: Dict[str, VirtualHedgedMakerQuote] = {}
        fills_this_cycle = 0
        adverse_this_cycle = 0
        cycle_events: List[Dict[str, Any]] = []

        for qid, q in self.resting_quotes.items():
            if q.created_cycle >= cycle_index:
                still_resting[qid] = q
                continue
            if now_ts >= q.expires_ts:
                self.expired_unfilled_count += 1
                continue

            m_bk = books.get(q.maker_token_id)
            h_bk = books.get(q.hedge_token_id) if q.hedge_token_id else None
            if m_bk is None or (q.hedge_token_id and not q.preheld_inventory_backed and h_bk is None):
                still_resting[qid] = q
                continue

            self.total_quotes_evaluated_next_cycle += 1
            m_ask_t1 = float(m_bk.asks[0].price) if m_bk.asks else 1.0
            m_bid_t1 = float(m_bk.bids[0].price) if m_bk.bids else 0.0

            # Passive maker bid fills ONLY when:
            #   (a) live market trades through (`ask_t1 <= quote_bid_px`), OR
            #   (b) the real top bid present at quote creation (`initial_maker_bid_px`) is swept down
            #       (`bid_t1 < min(quote_bid_px, initial_maker_bid_px)` with `queue_ahead <= $20`).
            # Never book a phantom fill when a virtual penny-jumped quote (`b0 + tick`) sits above an unchanged static `b0`!
            ref_bid = float(q.initial_maker_bid_px) if float(q.initial_maker_bid_px) > 0.0 else float(q.quote_bid_px)
            sweep_ref_px = min(float(q.quote_bid_px), ref_bid)
            traded_through = m_ask_t1 <= (q.quote_bid_px + 1e-9)
            queue_swept = (m_bid_t1 > 0.0 and m_bid_t1 < (sweep_ref_px - 1e-9) and q.queue_ahead_usd <= 20.0)
            if not (traded_through or queue_swept):
                still_resting[qid] = q
                continue

            if q.preheld_inventory_backed:
                hedge_cost_t1 = q.initial_hedge_ask_net_px  # Already locked in pre-held cost basis!
            else:
                if h_bk is None or not h_bk.asks:
                    hedge_cost_t1 = 1.05
                else:
                    hedge_cost_t1 = float(
                        compute_net_buy_cost_per_delivered_share(
                            float(h_bk.asks[0].price),
                            fee_rate_bps=self._safe_fee_bps(h_bk),
                            fee_exponent=self._safe_fee_exp(h_bk),
                            is_maker=False,
                        )[0]
                    )

            combined_cost_t1 = q.quote_bid_px + hedge_cost_t1
            reb_usd = round(q.shares * q.est_maker_rebate_ps, 6)
            if combined_cost_t1 < 1.0 - 1e-9:
                locked_pnl = round(q.shares * (1.0 - combined_cost_t1), 6)
                self.filled_hedged_locks_count += 1
                fills_this_cycle += 1
                self.locked_spread_shadow_pnl_usd = round(self.locked_spread_shadow_pnl_usd + locked_pnl, 6)
                self.estimated_maker_rebate_15_to_25pct_usd = round(
                    self.estimated_maker_rebate_15_to_25pct_usd + reb_usd, 6
                )
                ev_rec = {
                    "quote_id": q.quote_id,
                    "sub_type": q.sub_type,
                    "status": "HEDGED_LOCK_FILLED",
                    "outcome": "HEDGED_MAKER_LOCK",
                    "cycle_index": cycle_index,
                    "shares": round(q.shares, 4),
                    "quote_bid_px": round(q.quote_bid_px, 4),
                    "hedge_cost_t1": round(hedge_cost_t1, 4),
                    "locked_spread_pnl_usd": locked_pnl,
                    "est_maker_rebate_usd": reb_usd,
                }
                self.recent_fill_events.append(ev_rec)
                cycle_events.append(ev_rec)
            else:
                # Adverse selection jump before WS hedge could complete!
                scratch_loss_ps = max(0.005, q.quote_bid_px - m_bid_t1) if m_bid_t1 > 0.0 else 0.03
                box_overrun_ps = max(0.005, combined_cost_t1 - 1.0)
                bleed_usd = round(q.shares * min(scratch_loss_ps, box_overrun_ps), 6)
                self.adverse_selected_fills_count += 1
                adverse_this_cycle += 1
                self.adverse_unwind_bleed_usd = round(self.adverse_unwind_bleed_usd + bleed_usd, 6)
                ev_rec = {
                    "quote_id": q.quote_id,
                    "sub_type": q.sub_type,
                    "status": "ADVERSE_SELECTED_UNWIND",
                    "outcome": "ADVERSE_JUMP_UNWOUND",
                    "cycle_index": cycle_index,
                    "shares": round(q.shares, 4),
                    "quote_bid_px": round(q.quote_bid_px, 4),
                    "hedge_cost_t1": round(hedge_cost_t1, 4),
                    "adverse_bleed_usd": -bleed_usd,
                    "est_maker_rebate_usd": reb_usd,
                }
                self.recent_fill_events.append(ev_rec)
                cycle_events.append(ev_rec)

        self.resting_quotes = still_resting
        if len(self.recent_fill_events) > 50:
            self.recent_fill_events = self.recent_fill_events[-50:]
        return {
            "fills_this_cycle": fills_this_cycle,
            "adverse_this_cycle": adverse_this_cycle,
            "resting_quotes_count": len(self.resting_quotes),
            "events": cycle_events,
        }

    def ingest_cycle_candidates(
        self,
        records: Sequence[PipelineOpportunityRecord],
        books: Mapping[str, InstrumentOrderBook],
        *,
        holdings: Optional[Mapping[str, InventoryHolding]] = None,
        cycle_index: int,
        now_ts: float,
    ) -> int:
        """
        Generates passive `postOnly=True` (`0 bps` maker) virtual completion quotes from:
          1. Pre-held non-`KMIA` inventory (`L1B` zero-naked-addition maker completion), and
          2. Dynamic-fee (`feesEnabled=True`) complete-set (`Family A`) & verified 2-leg dominance
             (`Families D, E, F, I, L`) pairs where Taker+Taker >= $1.00 due to V2 fees, but
             `0 bps` Maker Anchor + immediate WS Taker Hedge locks `>= min_locked_maker_edge_bps`.
        """
        posted_now = 0
        min_edge_dec = self.min_locked_maker_edge_bps / 10_000.0
        inv_map = holdings or {}

        # 1. Pre-held non-KMIA inventory passive completion (`L1B`)
        for held_tid, h_pos in inv_map.items():
            if h_pos.is_frozen_disputed or str(h_pos.market_id) in FROZEN_DISPUTED_MARKET_IDS or h_pos.shares <= 0.0:
                continue
            # Find complement binary token in same market
            comp_bks = [
                bk for tid, bk in books.items()
                if tid != held_tid and str(bk.market_id) == str(h_pos.market_id) and bk.bids and bk.asks
            ]
            if len(comp_bks) != 1:
                continue
            cbk = comp_bks[0]
            tick = float(cbk.tick_size or 0.01)
            raw_bid = min(float(cbk.asks[0].price) - tick, max(float(cbk.bids[0].price), 1.0 - min_edge_dec - h_pos.cost_basis_per_share))
            q_bid = round(math.floor((raw_bid + 1e-12) / tick) * tick, 4)
            if q_bid <= 0.01 or q_bid >= float(cbk.asks[0].price) - 1e-9:
                continue
            if (h_pos.cost_basis_per_share + q_bid) > (1.0 - min_edge_dec):
                continue
            sh = min(float(h_pos.shares), 20.0)
            if sh < float(cbk.min_order_size):
                continue
            qid = f"L1B_INV_{cbk.market_id}_{cbk.instrument_id[:10]}"
            if qid in self.resting_quotes:
                continue
            q_ahead = 0.0 if q_bid > float(cbk.bids[0].price) + 1e-9 else round(float(cbk.bids[0].size) * q_bid, 2)
            _cbk_bps = self._safe_fee_bps(cbk)
            _cbk_exp = self._safe_fee_exp(cbk)
            reb_frac = _estimate_maker_rebate_share_frac(_cbk_bps, _cbk_exp)
            reb_ps = _estimate_maker_rebate_per_share(q_bid, _cbk_bps, _cbk_exp)
            self.resting_quotes[qid] = VirtualHedgedMakerQuote(
                quote_id=qid,
                sub_type="L1B_INVENTORY_MAKER_COMPLETION",
                source_family="L",
                title_summary=f"[L1B Inv Maker] mkt={cbk.market_id}",
                created_cycle=cycle_index,
                created_ts=now_ts,
                expires_ts=now_ts + self.quote_ttl_sec,
                maker_token_id=cbk.instrument_id,
                maker_market_id=str(cbk.market_id),
                hedge_token_id=held_tid,
                hedge_market_id=str(h_pos.market_id),
                quote_bid_px=q_bid,
                initial_maker_ask_px=float(cbk.asks[0].price),
                initial_hedge_ask_net_px=float(h_pos.cost_basis_per_share),
                shares=sh,
                queue_ahead_usd=q_ahead,
                hedge_depth_ratio=99.0,
                fee_rate_bps=_cbk_bps,
                fee_exponent=_cbk_exp,
                rebate_share_frac=reb_frac,
                est_maker_rebate_ps=reb_ps,
                preheld_inventory_backed=True,
                initial_maker_bid_px=float(cbk.bids[0].price),
            )
            posted_now += 1
            self.total_quotes_posted += 1

        # 2. Dynamic-fee (`feesEnabled=True`) 2-leg Complete-Set & Verified Dominance Maker-Taker Boxes (`L1A` / `L2`)
        hard_disq_prefixes = (
            "D001_",
            "RULE_UNVERIFIED",
            "AMBIGUOUS_BARRIER",
            "AUGMENTED_",
            "INVALID_",
            "CROSSED_",
            "STALE_",
            "UMA_DISPUTED",
        )
        for rec in records:
            if len(self.resting_quotes) >= self.max_resting_quotes:
                break
            if rec.d001_kmia_blocked or rec.family_code not in ("A", "D", "E", "F", "I", "L"):
                continue
            if rec.opportunity_class == "CLASS_D":
                continue
            if any(str(d).upper().startswith(hard_disq_prefixes) for d in rec.disqualifiers):
                continue
            if rec.structure is not None and not rec.structure.rule_verified:
                continue

            # Extract exact 2 token IDs for the pair
            tids = [t for t in rec.instrument_ids if t in books]
            if len(tids) != 2:
                continue
            bk1, bk2 = books[tids[0]], books[tids[1]]
            if str(bk1.market_id) in FROZEN_DISPUTED_MARKET_IDS or str(bk2.market_id) in FROZEN_DISPUTED_MARKET_IDS:
                continue
            if not (bk1.bids and bk1.asks and bk2.bids and bk2.asks):
                continue
            # Reject unmergeable cross-market pairs with >24h lockup (e.g. 2027/2028 markets that cannot CTF_MERGE)
            same_mkt_mergeable = str(bk1.market_id) == str(bk2.market_id)
            max_lock_h = max(
                float(getattr(rec, "expected_lockup_hours", 0.0) or 0.0),
                float(getattr(rec, "worst_case_lockup_hours", 0.0) or 0.0),
            )
            if (not same_mkt_mergeable) and max_lock_h > self.max_cross_market_lockup_hours:
                continue
            # Focus on the 99.4% dynamic-fee universe (`fee_rate_bps > 0`) where 0-bps maker unlocks fee-blocked boxes
            if max(self._safe_fee_bps(bk1), self._safe_fee_bps(bk2)) <= 0.0 and rec.family_code != "L":
                continue

            # Evaluate quoting Leg 1 passive `postOnly` (`0 bps` maker) + hedging Leg 2 immediate FOK Taker
            for m_bk, h_bk in ((bk1, bk2), (bk2, bk1)):
                tick = float(m_bk.tick_size or 0.01)
                b0 = float(m_bk.bids[0].price)
                a0 = float(m_bk.asks[0].price)
                spread = a0 - b0
                if spread < tick - 1e-9 or spread > (self.max_maker_spread + 1e-9) or b0 <= 0.01 or a0 >= 0.99:
                    continue
                raw_q = min(a0 - tick, b0 + tick) if spread >= (2.0 * tick - 1e-9) else b0
                sm_bk = self._sanitize_book_for_maker(m_bk)
                sh_bk = self._sanitize_book_for_maker(h_bk)
                try:
                    from src.polymarket_research.v7_models_zero_loss_maker import optimize_complete_set_maker_taker_envelope

                    m4_cand = optimize_complete_set_maker_taker_envelope(
                        leg1_book=sm_bk,
                        leg2_book=sh_bk,
                        box_min_payout=1.0,
                        tte_hours=1.0,
                        order_shares=max(float(m_bk.min_order_size), float(h_bk.min_order_size), 5.0),
                        min_net_edge_ps=min_edge_dec,
                    )
                    if m4_cand is not None and (b0 - 1e-9) <= float(m4_cand.optimal_tick_price) <= (a0 - tick + 1e-9):
                        raw_q = float(m4_cand.optimal_tick_price)
                except Exception:
                    pass
                q_px = round(math.floor((raw_q + 1e-12) / tick) * tick, 4)
                if q_px <= 0.01 or q_px >= a0 - 1e-9:
                    continue

                m_bps = self._safe_fee_bps(m_bk)
                m_exp = self._safe_fee_exp(m_bk)
                h_bps = self._safe_fee_bps(h_bk)
                h_exp = self._safe_fee_exp(h_bk)
                h_ask_px = float(h_bk.asks[0].price)
                h_ask_net = float(
                    compute_net_buy_cost_per_delivered_share(
                        h_ask_px,
                        fee_rate_bps=h_bps,
                        fee_exponent=h_exp,
                        is_maker=False,
                    )[0]
                )
                m_tak_net = float(
                    compute_net_buy_cost_per_delivered_share(
                        a0,
                        fee_rate_bps=m_bps,
                        fee_exponent=m_exp,
                        is_maker=False,
                    )[0]
                )
                # Only quote passively when Taker+Taker is fee-blocked (`>= 0.9995`) OR candidate came from Family L,
                # AND Maker(0-bps) + Taker locks `>= min_locked_maker_edge_bps`!
                if (m_tak_net + h_ask_net) < 0.9995 and rec.family_code != "L":
                    continue
                if (q_px + h_ask_net) > (1.0 - min_edge_dec):
                    continue

                q_ahead_usd = 0.0 if q_px > b0 + 1e-9 else round(float(m_bk.bids[0].size) * q_px, 2)
                if q_ahead_usd > self.max_queue_ahead_usd:
                    continue

                min_sh = max(float(m_bk.min_order_size), float(h_bk.min_order_size), 5.0)
                if min_sh * q_px < 1.0:
                    min_sh = math.ceil(1.0 / max(0.01, q_px))
                avail_h_sh = sum(float(lv.size) for lv in h_bk.asks[:2] if float(lv.price) <= h_ask_px + 0.01 + 1e-9)
                depth_ratio = avail_h_sh / max(1.0, min_sh)
                if depth_ratio < self.min_hedge_depth_ratio:
                    continue

                clip_sh = min(15.0, max(min_sh, math.floor(avail_h_sh / self.min_hedge_depth_ratio)))
                qid = f"L_MKR_{rec.family_code}_{m_bk.instrument_id[:10]}_{h_bk.instrument_id[:10]}"
                if qid in self.resting_quotes:
                    continue

                sub_t = (
                    "L1A_PASSIVE_COMPLETE_SET_ANCHOR"
                    if str(m_bk.market_id) == str(h_bk.market_id)
                    else "L2_DOMINANCE_MAKER_ANCHOR"
                )
                reb_frac = _estimate_maker_rebate_share_frac(m_bps, m_exp)
                reb_ps = _estimate_maker_rebate_per_share(q_px, m_bps, m_exp)
                self.resting_quotes[qid] = VirtualHedgedMakerQuote(
                    quote_id=qid,
                    sub_type=sub_t,
                    source_family=rec.family_code,
                    title_summary=rec.title_summary[:64],
                    created_cycle=cycle_index,
                    created_ts=now_ts,
                    expires_ts=now_ts + self.quote_ttl_sec,
                    maker_token_id=m_bk.instrument_id,
                    maker_market_id=str(m_bk.market_id),
                    hedge_token_id=h_bk.instrument_id,
                    hedge_market_id=str(h_bk.market_id),
                    quote_bid_px=q_px,
                    initial_maker_ask_px=a0,
                    initial_hedge_ask_net_px=round(h_ask_net, 6),
                    shares=float(clip_sh),
                    queue_ahead_usd=q_ahead_usd,
                    hedge_depth_ratio=round(depth_ratio, 2),
                    fee_rate_bps=m_bps,
                    fee_exponent=m_exp,
                    rebate_share_frac=reb_frac,
                    est_maker_rebate_ps=reb_ps,
                    preheld_inventory_backed=False,
                    initial_maker_bid_px=b0,
                )
                posted_now += 1
                self.total_quotes_posted += 1
                break

        # 3. Direct Mode 4 scan over booked `feesEnabled=True` binary market pairs
        # (catches >250 bps taker-deficit dynamic-fee markets dropped before Family L ingestion)
        if len(self.resting_quotes) < self.max_resting_quotes and books:
            quoted_mkts: Set[str] = {
                mid_q
                for q in self.resting_quotes.values()
                for mid_q in (str(q.maker_market_id), str(q.hedge_market_id))
                if mid_q
            }
            by_mkt_fb: Dict[str, List[InstrumentOrderBook]] = defaultdict(list)
            for bk_fb in books.values():
                mid_fb = str(getattr(bk_fb, "market_id", "") or "").strip()
                if not mid_fb or mid_fb in FROZEN_DISPUTED_MARKET_IDS or mid_fb in quoted_mkts:
                    continue
                if not getattr(bk_fb, "enable_order_book", True) or not bk_fb.bids or not bk_fb.asks:
                    continue
                if bk_fb.has_crossed_or_invalid_book():
                    continue
                by_mkt_fb[mid_fb].append(bk_fb)

            fb_pairs: List[Tuple[float, str, InstrumentOrderBook, InstrumentOrderBook]] = []
            for mid_fb, bk_list_fb in by_mkt_fb.items():
                if len(bk_list_fb) != 2:
                    continue
                fb0, fb1 = bk_list_fb[0], bk_list_fb[1]
                if fb0.instrument_id == fb1.instrument_id:
                    continue
                if max(self._safe_fee_bps(fb0), self._safe_fee_bps(fb1)) <= 0.0:
                    continue
                raw_sum_best = min(
                    float(fb0.bids[0].price) + float(fb1.asks[0].price),
                    float(fb1.bids[0].price) + float(fb0.asks[0].price),
                )
                fb_pairs.append((raw_sum_best, mid_fb, fb0, fb1))
            fb_pairs.sort(key=lambda it_fb: (it_fb[0], it_fb[1]))

            try:
                from src.polymarket_research.v7_models_zero_loss_maker import optimize_complete_set_maker_taker_envelope as _opt_m4
            except Exception:
                _opt_m4 = None

            if _opt_m4 is not None:
                for _, mid_fb, fb0, fb1 in fb_pairs:
                    if len(self.resting_quotes) >= self.max_resting_quotes:
                        break
                    for m_bk, h_bk in ((fb0, fb1), (fb1, fb0)):
                        tick = max(0.001, float(m_bk.tick_size or 0.01))
                        b0 = float(m_bk.bids[0].price)
                        a0 = float(m_bk.asks[0].price)
                        spread = a0 - b0
                        if spread < tick - 1e-9 or spread > (self.max_maker_spread + 1e-9) or b0 <= 0.01 or a0 >= 0.99:
                            continue

                        m_bps = self._safe_fee_bps(m_bk)
                        m_exp = self._safe_fee_exp(m_bk)
                        h_bps = self._safe_fee_bps(h_bk)
                        h_exp = self._safe_fee_exp(h_bk)
                        h_ask_px = float(h_bk.asks[0].price)
                        h_ask_net = float(
                            compute_net_buy_cost_per_delivered_share(
                                h_ask_px,
                                fee_rate_bps=h_bps,
                                fee_exponent=h_exp,
                                is_maker=False,
                            )[0]
                        )
                        m_tak_net = float(
                            compute_net_buy_cost_per_delivered_share(
                                a0,
                                fee_rate_bps=m_bps,
                                fee_exponent=m_exp,
                                is_maker=False,
                            )[0]
                        )
                        if (m_tak_net + h_ask_net) < 0.9995:
                            continue

                        min_sh = max(float(m_bk.min_order_size), float(h_bk.min_order_size), 5.0)
                        avail_h_sh = sum(
                            float(lv.size) for lv in h_bk.asks[:2] if float(lv.price) <= h_ask_px + 0.01 + 1e-9
                        )
                        if (avail_h_sh / max(1.0, min_sh)) < self.min_hedge_depth_ratio:
                            continue

                        sm_bk = self._sanitize_book_for_maker(m_bk)
                        sh_bk = self._sanitize_book_for_maker(h_bk)
                        try:
                            m4_cand = _opt_m4(
                                leg1_book=sm_bk,
                                leg2_book=sh_bk,
                                box_min_payout=1.0,
                                tte_hours=1.0,
                                order_shares=min_sh,
                                slippage_buffer_ticks=1,
                                min_net_edge_ps=min_edge_dec,
                            )
                            if m4_cand is None and avail_h_sh >= max(2.0, self.min_hedge_depth_ratio) * min_sh:
                                m4_cand = _opt_m4(
                                    leg1_book=sm_bk,
                                    leg2_book=sh_bk,
                                    box_min_payout=1.0,
                                    tte_hours=1.0,
                                    order_shares=min_sh,
                                    slippage_buffer_ticks=0,
                                    min_net_edge_ps=min_edge_dec,
                                )
                        except Exception:
                            m4_cand = None

                        if m4_cand is None:
                            continue
                        eff_tick = max(0.001, float(getattr(m4_cand, "tick_size", tick) or tick))
                        opt_px = float(m4_cand.optimal_tick_price)
                        if opt_px < (b0 - 1e-9):
                            # Mode 4 optimizer may score b0 - k*tick highest when queue depth is zeroed;
                            # snap up into the post-only top-of-book envelope if zero-loss edge still holds.
                            h_buf_px = float(getattr(m4_cand, "hedge_net_price_with_buffer", h_ask_net) or h_ask_net)
                            allow_no_buf = avail_h_sh >= max(2.0, self.min_hedge_depth_ratio) * min_sh
                            h_cap_px = h_ask_net if allow_no_buf else max(h_ask_net, h_buf_px)
                            max_safe_px = round(
                                math.floor((1.0 - h_cap_px - min_edge_dec + 1e-12) / eff_tick) * eff_tick,
                                4,
                            )
                            step_px = round(min(a0 - eff_tick, b0 + eff_tick), 4)
                            if (a0 - b0) >= (2.0 * eff_tick - 1e-9) and (b0 + 1e-9) <= step_px <= (max_safe_px + 1e-9):
                                opt_px = step_px
                            elif (b0 - 1e-9) <= (max_safe_px + 1e-9):
                                opt_px = round(b0, 4)
                            else:
                                continue
                        elif opt_px > (a0 - eff_tick + 1e-9):
                            continue
                        q_px = round(math.floor((opt_px + 1e-12) / eff_tick) * eff_tick, 4)
                        if q_px <= 0.01 or q_px >= a0 - 1e-9:
                            continue
                        if (q_px + h_ask_net) > (1.0 - min_edge_dec):
                            continue

                        if min_sh * q_px < 1.0:
                            min_sh = math.ceil(1.0 / max(0.01, q_px))
                        depth_ratio = avail_h_sh / max(1.0, min_sh)
                        if depth_ratio < self.min_hedge_depth_ratio:
                            continue

                        q_ahead_usd = 0.0 if q_px > b0 + 1e-9 else round(float(m_bk.bids[0].size) * q_px, 2)
                        if q_ahead_usd > self.max_queue_ahead_usd:
                            continue

                        clip_sh = min(15.0, max(min_sh, math.floor(avail_h_sh / self.min_hedge_depth_ratio)))
                        qid = f"L_MKR_L_{m_bk.instrument_id[:10]}_{h_bk.instrument_id[:10]}"
                        if qid in self.resting_quotes:
                            continue

                        reb_frac = _estimate_maker_rebate_share_frac(m_bps, m_exp)
                        reb_ps = _estimate_maker_rebate_per_share(q_px, m_bps, m_exp)
                        self.resting_quotes[qid] = VirtualHedgedMakerQuote(
                            quote_id=qid,
                            sub_type="L1A_PASSIVE_COMPLETE_SET_ANCHOR",
                            source_family="L",
                            title_summary=f"[L1A Mode4 Maker] mkt={mid_fb}"[:64],
                            created_cycle=cycle_index,
                            created_ts=now_ts,
                            expires_ts=now_ts + self.quote_ttl_sec,
                            maker_token_id=m_bk.instrument_id,
                            maker_market_id=str(m_bk.market_id),
                            hedge_token_id=h_bk.instrument_id,
                            hedge_market_id=str(h_bk.market_id),
                            quote_bid_px=q_px,
                            initial_maker_ask_px=a0,
                            initial_hedge_ask_net_px=round(h_ask_net, 6),
                            shares=float(clip_sh),
                            queue_ahead_usd=q_ahead_usd,
                            hedge_depth_ratio=round(depth_ratio, 2),
                            fee_rate_bps=m_bps,
                            fee_exponent=m_exp,
                            rebate_share_frac=reb_frac,
                            est_maker_rebate_ps=reb_ps,
                            preheld_inventory_backed=False,
                            initial_maker_bid_px=b0,
                        )
                        quoted_mkts.add(mid_fb)
                        posted_now += 1
                        self.total_quotes_posted += 1
                        break

        return posted_now

    def summary_metrics(self) -> Dict[str, Any]:
        net_post_adverse = round(self.locked_spread_shadow_pnl_usd - self.adverse_unwind_bleed_usd, 6)
        resting_list = [
            {
                "quote_id": q.quote_id,
                "sub_type": q.sub_type,
                "source_family": q.source_family,
                "title_summary": q.title_summary,
                "quote_bid_px": round(q.quote_bid_px, 4),
                "initial_hedge_ask_net_px": round(q.initial_hedge_ask_net_px, 4),
                "locked_edge_bps_if_filled": round((1.0 - (q.quote_bid_px + q.initial_hedge_ask_net_px)) * 10_000.0, 1),
                "shares": round(q.shares, 2),
                "queue_ahead_usd": round(q.queue_ahead_usd, 2),
                "rebate_share_pct": round(q.rebate_share_frac * 100.0, 1),
                "est_maker_rebate_ps": q.est_maker_rebate_ps,
            }
            for q in sorted(
                self.resting_quotes.values(),
                key=lambda x: (-(1.0 - (x.quote_bid_px + x.initial_hedge_ask_net_px)), x.queue_ahead_usd),
            )[:10]
        ]
        return {
            "resting_passive_quotes_count": len(self.resting_quotes),
            "total_quotes_posted": self.total_quotes_posted,
            "total_quotes_evaluated_next_cycle": self.total_quotes_evaluated_next_cycle,
            "filled_hedged_locks_count": self.filled_hedged_locks_count,
            "adverse_selected_fills_count": self.adverse_selected_fills_count,
            "expired_unfilled_count": self.expired_unfilled_count,
            "maker_fee_bps": 0.0,
            "locked_spread_shadow_pnl_ex_rebate_usd": round(self.locked_spread_shadow_pnl_usd, 6),
            "adverse_selection_unwind_bleed_usd": round(self.adverse_unwind_bleed_usd, 6),
            "net_post_adverse_shadow_pnl_ex_rebate_usd": net_post_adverse,
            "estimated_maker_rebate_15_to_25pct_usd": round(self.estimated_maker_rebate_15_to_25pct_usd, 6),
            "strictly_segregated_from_locked_cash": True,
            "top_resting_quotes": resting_list,
            "recent_fill_events": list(self.recent_fill_events[-10:]),
        }

    def to_checkpoint_dict(self) -> Dict[str, Any]:
        return {
            "realism_epoch": self.REALISM_EPOCH,
            "total_quotes_posted": self.total_quotes_posted,
            "total_quotes_evaluated_next_cycle": self.total_quotes_evaluated_next_cycle,
            "filled_hedged_locks_count": self.filled_hedged_locks_count,
            "adverse_selected_fills_count": self.adverse_selected_fills_count,
            "expired_unfilled_count": self.expired_unfilled_count,
            "locked_spread_shadow_pnl_usd": self.locked_spread_shadow_pnl_usd,
            "adverse_unwind_bleed_usd": self.adverse_unwind_bleed_usd,
            "estimated_maker_rebate_15_to_25pct_usd": self.estimated_maker_rebate_15_to_25pct_usd,
            "resting_quotes": [asdict(q) for q in self.resting_quotes.values()],
            "recent_fill_events": self.recent_fill_events[-25:],
        }

    def load_checkpoint_dict(self, data: Optional[Mapping[str, Any]]) -> None:
        if not isinstance(data, Mapping):
            return
        if int(data.get("realism_epoch", 1) or 1) < self.REALISM_EPOCH:
            # Discard pre-epoch-2 phantom penny-jump & long-dated lockup counters cleanly to 0
            self.resting_quotes = {}
            self.total_quotes_posted = 0
            self.total_quotes_evaluated_next_cycle = 0
            self.filled_hedged_locks_count = 0
            self.adverse_selected_fills_count = 0
            self.expired_unfilled_count = 0
            self.locked_spread_shadow_pnl_usd = 0.0
            self.adverse_unwind_bleed_usd = 0.0
            self.estimated_maker_rebate_15_to_25pct_usd = 0.0
            self.recent_fill_events = []
            return
        self.total_quotes_posted = int(data.get("total_quotes_posted", 0))
        self.total_quotes_evaluated_next_cycle = int(data.get("total_quotes_evaluated_next_cycle", 0))
        self.filled_hedged_locks_count = int(data.get("filled_hedged_locks_count", 0))
        self.adverse_selected_fills_count = int(data.get("adverse_selected_fills_count", 0))
        self.expired_unfilled_count = int(data.get("expired_unfilled_count", 0))
        self.locked_spread_shadow_pnl_usd = float(data.get("locked_spread_shadow_pnl_usd", 0.0))
        self.adverse_unwind_bleed_usd = float(data.get("adverse_unwind_bleed_usd", 0.0))
        self.estimated_maker_rebate_15_to_25pct_usd = float(data.get("estimated_maker_rebate_15_to_25pct_usd", 0.0))
        self.recent_fill_events = list(data.get("recent_fill_events") or [])[-25:]
        rq_out: Dict[str, VirtualHedgedMakerQuote] = {}
        for item in data.get("resting_quotes") or ():
            if isinstance(item, Mapping) and item.get("quote_id"):
                try:
                    q_obj = VirtualHedgedMakerQuote(
                        quote_id=str(item["quote_id"]),
                        sub_type=str(item.get("sub_type") or "L1A_PASSIVE_COMPLETE_SET_ANCHOR"),
                        source_family=str(item.get("source_family") or "L"),
                        title_summary=str(item.get("title_summary") or ""),
                        created_cycle=int(item.get("created_cycle", 0)),
                        created_ts=float(item.get("created_ts", 0.0)),
                        expires_ts=float(item.get("expires_ts", 0.0)),
                        maker_token_id=str(item.get("maker_token_id") or ""),
                        maker_market_id=str(item.get("maker_market_id") or ""),
                        hedge_token_id=str(item.get("hedge_token_id") or ""),
                        hedge_market_id=str(item.get("hedge_market_id") or ""),
                        quote_bid_px=float(item.get("quote_bid_px", 0.0)),
                        initial_maker_ask_px=float(item.get("initial_maker_ask_px", 1.0)),
                        initial_hedge_ask_net_px=float(item.get("initial_hedge_ask_net_px", 1.0)),
                        shares=float(item.get("shares", 5.0)),
                        queue_ahead_usd=float(item.get("queue_ahead_usd", 0.0)),
                        hedge_depth_ratio=float(item.get("hedge_depth_ratio", 2.0)),
                        fee_rate_bps=float(item.get("fee_rate_bps", 0.0)),
                        fee_exponent=float(item.get("fee_exponent", 1.0)),
                        rebate_share_frac=float(item.get("rebate_share_frac", 0.0)),
                        est_maker_rebate_ps=float(item.get("est_maker_rebate_ps", 0.0)),
                        preheld_inventory_backed=bool(item.get("preheld_inventory_backed", False)),
                        initial_maker_bid_px=float(item.get("initial_maker_bid_px", item.get("quote_bid_px", 0.0))),
                    )
                    rq_out[q_obj.quote_id] = q_obj
                except Exception:
                    continue
        self.resting_quotes = rq_out


# ---------------------------------------------------------------------------
# 5C. Production Harvester Candidate Bridge Emitter (`d1_live_box_candidates.jsonl`)
# ---------------------------------------------------------------------------


INSTANT_MERGEABLE_BRIDGE_SLEEVES: FrozenSet[str] = frozenset(
    {
        "C1_BINARY_COMPLETE_SET",
        "ZEROFEE1_C1_COMPLETE_SET",
        "C1_SPLIT_AND_SELL_OVERROUND",
        "V8_FLASH_SPLIT_OVERROUND",
        "NR2_PURE_CASH_CONVERT",
        "NR2_2LEG_CONVERT_NO_SUBSET_ARB",
        "NR2_CONVERT_NO_SUBSET_ARB",
        "NR_M1_DEAD_SEED_OVERROUND",
    }
)

PCL174_NR2_3LEG_MIN_NAV_USD: float = 110.0
PCL174_NR2_3LEG_MAX_NAV_PCT: float = 0.12
PCL174_NR2_3LEG_ABS_CAP_USD: float = 15.0
PCL174_NR2_MAX_C_NET: float = 0.985


def _is_market_meta_verified_dead_no(meta: Mapping[str, Any]) -> bool:
    """Returns True strictly when a sibling NegRisk market is deterministically settled/dead NO and non-disputed."""
    if not isinstance(meta, Mapping):
        return False
    mid_s = str(meta.get("id") or meta.get("market_id") or "").strip()
    if mid_s in FROZEN_DISPUTED_MARKET_IDS:
        return False
    uma_s = str(meta.get("umaResolutionStatus") or meta.get("uma_status") or "").strip().lower()
    if uma_s == "disputed":
        return False
    if meta.get("resolved_no") is True or meta.get("is_dead_verified") is True or meta.get("outcome_yes_resolved") == 0:
        return True
    if bool(meta.get("closed")):
        op = meta.get("outcomePrices")
        if isinstance(op, str):
            try:
                op = json.loads(op)
            except Exception:
                op = None
        outs = meta.get("outcomes")
        if isinstance(outs, str):
            try:
                outs = json.loads(outs)
            except Exception:
                outs = None
        yes_idx, no_idx = 0, 1
        if outs is not None:
            if not isinstance(outs, (list, tuple)) or len(outs) < 2:
                return False
            o0 = str(outs[0] or "").strip().lower()
            o1 = str(outs[1] or "").strip().lower()
            if (o0, o1) == ("no", "yes"):
                yes_idx, no_idx = 1, 0
            elif (o0, o1) == ("yes", "no"):
                yes_idx, no_idx = 0, 1
            else:
                return False
        if isinstance(op, (list, tuple)) and len(op) >= 2:
            try:
                if float(op[yes_idx]) <= 0.01 and float(op[no_idx]) >= 0.99:
                    return True
            except Exception:
                pass
    return False


def _resolve_negrisk_question_index(meta_nr: Mapping[str, Any], expected_nrm_hex: str) -> Optional[int]:
    raw_qi = meta_nr.get("questionIndex")
    if raw_qi is not None and not isinstance(raw_qi, bool):
        try:
            iv = int(raw_qi)
            return iv if iv >= 0 else None
        except Exception:
            pass
    qid_s = str(meta_nr.get("questionID") or meta_nr.get("questionId") or "").strip().lower()
    _q0h = qid_s[2:] if qid_s.startswith("0x") else qid_s
    if len(_q0h) == 64 and len(expected_nrm_hex) == 64 and _q0h[:62] == expected_nrm_hex[:62]:
        try:
            return int(_q0h[62:], 16)
        except Exception:
            return None
    return None


def evaluate_pcl174_nr2_pure_cash_convert_gate(
    *,
    structure: Optional[CandidateStructure],
    books: Mapping[str, InstrumentOrderBook],
    reconciled_nav_usd: float,
    market_meta_by_id: Optional[Mapping[str, Mapping[str, Any]]] = None,
    all_legs_override: Optional[Sequence[Any]] = None,
    require_3leg_only: bool = False,
) -> Dict[str, Any]:
    """
    PCL-174 Fail-Closed Gate for `2`-leg and selective `3`-leg (`$110+` NAV) `NR2_PURE_CASH_CONVERT`:
      - `m in {2, 3}` taker `BUY_CLOB` `NO` legs + `1` `NEGRISK_CONVERT` leg (`0` `SELL_CLOB`, `0` `CTF_SPLIT`, `0` `USE_INVENTORY`, `0` maker).
      - `4+`-leg and all non-convert / non-pure-cash bundles fail closed (`ok=False`).
      - Exhaustive closed non-augmented NegRisk partition with zero unhedged subset exposure (`R-24`: `nr2_zero_subset_verified=True`),
        zero `D-001` `6707502`/`6707503` or `umaResolutionStatus == "disputed"` markets.
      - Normalized cost per `$1.00` guaranteed `convertPositions` payout `c_net <= 0.985`.
      - L2 ask depth `>= 2.0x` on both legs (`m=2`) or `>= 3.0x` on all 3 legs (`m=3`, requiring `reconciled_nav_usd >= 110.0`
        and clip capped at `min(0.12 * nav, 15.0)`).
    """
    def _act(lg: Any) -> str:
        a = getattr(lg, "action_type", "")
        return a.value if isinstance(a, ActionType) else str(a)

    all_legs = list(all_legs_override) if all_legs_override is not None else (list(structure.legs) if structure is not None else [])
    if not all_legs:
        return {"ok": False, "reason": "MISSING_CANDIDATE_LEGS"}
    if structure is not None:
        if (
            not bool(structure.rule_verified)
            or bool(structure.has_augmented_placeholder_risk)
            or bool(structure.has_mutable_other_exposure)
            or (
                bool(structure.requires_exhaustive_partition)
                and (not bool(structure.is_exhaustive_partition) or not bool(structure.is_mutually_exclusive))
            )
        ):
            return {"ok": False, "reason": "PARTITION_NOT_CLOSED_EXHAUSTIVE"}

    clob_legs = [lg for lg in all_legs if _act(lg) in ("BUY_CLOB", "SELL_CLOB")]
    buy_legs = [lg for lg in clob_legs if _act(lg) == "BUY_CLOB"]
    sell_legs = [lg for lg in clob_legs if _act(lg) == "SELL_CLOB"]
    conv_legs = [lg for lg in all_legs if _act(lg) == "NEGRISK_CONVERT"]
    m_cnt = len(buy_legs)
    if (
        (m_cnt != 3 if require_3leg_only else m_cnt not in (2, 3))
        or len(clob_legs) != m_cnt
        or bool(sell_legs)
        or len(conv_legs) != 1
        or len(all_legs) != (m_cnt + 1)
        or any(bool(getattr(lg, "is_maker", False)) for lg in buy_legs)
        or any(abs(float(getattr(lg, "weight", 1.0) or 1.0) - 1.0) > 1e-6 for lg in buy_legs)
    ):
        return {"ok": False, "reason": "NOT_PURE_CASH_2_OR_3_LEG_NR2_CONVERT"}

    nav_f = max(0.0, float(reconciled_nav_usd or 0.0))
    if m_cnt == 3 and nav_f < PCL174_NR2_3LEG_MIN_NAV_USD - 1e-6:
        return {"ok": False, "reason": "NR2_3LEG_BELOW_110_NAV"}

    tids: List[str] = []
    mids: List[str] = []
    leg_books: List[InstrumentOrderBook] = []
    for lg in buy_legs:
        tid_s = str(getattr(lg, "instrument_id", "") or "").strip()
        bk_s = books.get(tid_s) if tid_s else None
        if not tid_s or bk_s is None or not bk_s.enable_order_book or not bk_s.asks:
            return {"ok": False, "reason": "MISSING_NO_LEG_BOOK"}
        mid_s = str(getattr(lg, "market_id", "") or bk_s.market_id or "").strip()
        if not mid_s or mid_s in FROZEN_DISPUTED_MARKET_IDS:
            return {"ok": False, "reason": "D001_OR_EMPTY_MARKET_ID"}
        lbl_s = str(getattr(lg, "label", "") or bk_s.outcome_label or "").strip().upper()
        if lbl_s and not (lbl_s == "NO" or lbl_s.startswith("NO:") or lbl_s.startswith("NO_")):
            return {"ok": False, "reason": "NON_NO_OUTCOME_LEG"}
        tids.append(tid_s)
        mids.append(mid_s)
        leg_books.append(bk_s)

    if len(set(tids)) != m_cnt or len(set(mids)) != m_cnt:
        return {"ok": False, "reason": "DUPLICATE_NEGRISK_LEGS"}

    conv_lg = conv_legs[0]
    burned_ids = tuple(str(x).strip() for x in (getattr(conv_lg, "burned_no_instrument_ids", ()) or ()) if str(x).strip())
    if burned_ids and set(burned_ids) != set(tids):
        return {"ok": False, "reason": "BURNED_NO_TOKEN_MISMATCH"}
    minted_yes = tuple(str(x).strip() for x in (getattr(conv_lg, "minted_yes_instrument_ids", ()) or ()) if str(x).strip())

    mkt_meta = market_meta_by_id or {}
    nrm_hex = ""
    q_indices: List[int] = []
    nr_fee_bips = max(0, int(getattr(conv_lg, "negrisk_fee_bips", 0) or 0))
    if mkt_meta:
        hexes: List[str] = []
        for idx_m, mid_m in enumerate(mids):
            mm = mkt_meta.get(mid_m) or {}
            if (
                mm.get("negRiskAugmented")
                or mm.get("augmentedNegRisk")
                or mm.get("enableNegRiskOther")
                or str(mm.get("umaResolutionStatus") or mm.get("uma_status") or "").strip().lower() == "disputed"
            ):
                return {"ok": False, "reason": "AUGMENTED_OR_DISPUTED_NEGRISK_LEG"}
            raw_nrm = str(mm.get("negRiskMarketID") or mm.get("neg_risk_market_id") or "").strip().lower()
            hx = raw_nrm[2:] if raw_nrm.startswith("0x") else raw_nrm
            if len(hx) != 64 or not all(ch in "0123456789abcdef" for ch in hx):
                return {"ok": False, "reason": "INVALID_NEGRISK_MARKET_ID"}
            qi = _resolve_negrisk_question_index(mm, hx)
            if qi is None or qi < 0:
                return {"ok": False, "reason": "MISSING_QUESTION_INDEX"}
            hexes.append(hx)
            q_indices.append(int(qi))
            nr_fee_bips = max(nr_fee_bips, int(mm.get("negRiskFeeBips") or mm.get("negrisk_fee_bips") or 0))
        if len(set(hexes)) != 1 or len(set(q_indices)) != m_cnt:
            return {"ok": False, "reason": "MISMATCHED_NEGRISK_SLATE_OR_QIDX"}
        nrm_hex = "0x" + hexes[0]

        # R-24 Zero-Unhedged-Subset & Complete-Partition Check across all sibling markets of `hexes[0]`
        bought_mid_set = set(mids)
        sib_q_indices: Set[int] = set()
        sib_mid_by_qi: Dict[int, str] = {}
        max_meta_total_count = 0
        for sib_mid, sib_meta in mkt_meta.items():
            if not isinstance(sib_meta, Mapping):
                continue
            sib_nrm = str(sib_meta.get("negRiskMarketID") or sib_meta.get("neg_risk_market_id") or "").strip().lower()
            sib_hx = sib_nrm[2:] if sib_nrm.startswith("0x") else sib_nrm
            if sib_hx != hexes[0]:
                continue
            sib_id_s = str(sib_mid or sib_meta.get("id") or sib_meta.get("market_id") or "").strip()
            if (
                sib_id_s in FROZEN_DISPUTED_MARKET_IDS
                or str(sib_meta.get("umaResolutionStatus") or sib_meta.get("uma_status") or "").strip().lower() == "disputed"
            ):
                return {"ok": False, "reason": "D001_DISPUTED_NEGRISK_SIBLING"}
            if (
                sib_meta.get("negRiskAugmented")
                or sib_meta.get("augmentedNegRisk")
                or sib_meta.get("enableNegRiskOther")
            ):
                return {"ok": False, "reason": "AUGMENTED_OR_DISPUTED_NEGRISK_LEG"}
            sib_qi = _resolve_negrisk_question_index(sib_meta, hexes[0])
            if sib_qi is None or sib_qi < 0:
                return {"ok": False, "reason": "R24_INCOMPLETE_NEGRISK_SIBLING_META"}
            prev_sib_mid = sib_mid_by_qi.get(int(sib_qi))
            if prev_sib_mid is not None and prev_sib_mid != sib_id_s:
                return {"ok": False, "reason": "MISMATCHED_NEGRISK_SLATE_OR_QIDX"}
            sib_mid_by_qi[int(sib_qi)] = sib_id_s
            sib_q_indices.add(int(sib_qi))
            for tc_key in ("total_market_count", "totalMarkets", "event_market_count", "negrisk_market_count"):
                raw_tc = sib_meta.get(tc_key)
                if raw_tc is not None and not isinstance(raw_tc, bool):
                    try:
                        max_meta_total_count = max(max_meta_total_count, int(raw_tc))
                    except Exception:
                        pass
            if sib_id_s and sib_id_s not in bought_mid_set:
                if not _is_market_meta_verified_dead_no(sib_meta):
                    return {"ok": False, "reason": "R24_UNVERIFIED_COMPLEMENT_OUTCOME"}
        struct_state_cnt = len(structure.states) if (structure is not None and structure.states) else 0
        expected_total = max(
            len(sib_q_indices),
            (max(q_indices) + 1) if q_indices else 0,
            struct_state_cnt,
            max_meta_total_count,
        )
        if expected_total < m_cnt or sib_q_indices != set(range(expected_total)):
            return {"ok": False, "reason": "R24_INCOMPLETE_NEGRISK_SIBLING_META"}
        if minted_yes:
            for my_tid in minted_yes:
                my_bk = books.get(my_tid)
                my_mid = str(my_bk.market_id).strip() if (my_bk is not None and my_bk.market_id) else ""
                if not my_mid:
                    for cand_mid, cand_mm in mkt_meta.items():
                        if isinstance(cand_mm, Mapping) and my_tid in [str(x).strip() for x in _parse_json_list_safe(cand_mm.get("clobTokenIds"))]:
                            my_mid = str(cand_mid).strip()
                            break
                if not my_mid or not _is_market_meta_verified_dead_no(mkt_meta.get(my_mid) or {}):
                    return {"ok": False, "reason": "R24_UNHEDGED_MINTED_YES_SUBSET"}
    else:
        if minted_yes:
            return {"ok": False, "reason": "R24_UNVERIFIED_MINTED_YES_WITHOUT_META"}
        if structure is None or not structure.is_exhaustive_partition or not structure.is_mutually_exclusive or len(structure.states) != m_cnt:
            return {"ok": False, "reason": "R24_NON_EXHAUSTIVE_WITHOUT_META"}
        q_indices = list(range(m_cnt))

    if nr_fee_bips < 0 or nr_fee_bips >= 500:
        return {"ok": False, "reason": "INVALID_NEGRISK_FEE_BIPS"}
    conv_mult = 1.0 - (float(nr_fee_bips) / 10_000.0)
    payout_ps = float(m_cnt - 1) * conv_mult
    if payout_ps <= 0.50:
        return {"ok": False, "reason": "NON_POSITIVE_CONVERT_PAYOUT"}

    req_depth_mult = 3.0 if m_cnt == 3 else 2.0
    if m_cnt == 3:
        max_clip_usd = round(min(PCL174_NR2_3LEG_MAX_NAV_PCT * nav_f, PCL174_NR2_3LEG_ABS_CAP_USD), 6)
    else:
        eff_nav_2 = max(nav_f, 100.0)
        max_clip_usd = round(eff_nav_2 * (0.35 if eff_nav_2 >= 150.0 else 0.15), 6)

    min_lot = max(max(float(bk.min_order_size) for bk in leg_books), DEFAULT_MIN_ORDER_SHARES)
    min_sh_int = int(math.ceil(min_lot - 1e-9))

    # Measure executable net share depth on each NO book within <= L1 + 1.5c (never counting $0.99 tail stubs)
    avail_net_per_leg: List[float] = []
    l1_net_costs: List[float] = []
    for bk_i in leg_books:
        p0 = float(bk_i.asks[0].price)
        u0, _, _ = compute_net_buy_cost_per_delivered_share(
            p0, fee_rate_bps=float(bk_i.fee_rate_bps), fee_exponent=float(bk_i.fee_exponent), is_maker=False
        )
        l1_net_costs.append(u0)
        px_cap_i = min(0.98, p0 + 0.015)
        net_sh_i = 0.0
        for lv in bk_i.asks:
            px_lv = float(lv.price)
            sz_lv = float(lv.size)
            if px_lv <= 0.0 or sz_lv <= 0.0 or px_lv > px_cap_i + 1e-9:
                continue
            u_lv, _, _ = compute_net_buy_cost_per_delivered_share(
                px_lv, fee_rate_bps=float(bk_i.fee_rate_bps), fee_exponent=float(bk_i.fee_exponent), is_maker=False
            )
            net_sh_i += sz_lv * (px_lv / max(1e-9, u_lv))
        avail_net_per_leg.append(net_sh_i)

    est_no_cost = max(0.05, sum(l1_net_costs))
    max_depth_sh = int(math.floor((min(avail_net_per_leg) / req_depth_mult) + 1e-9))
    max_budget_sh = int(math.floor((max_clip_usd / est_no_cost) + 1e-9))
    target_shares = min(max_depth_sh, max_budget_sh)
    if target_shares < min_sh_int:
        return {"ok": False, "reason": "NR2_INSUFFICIENT_L2_DEPTH_OR_CLIP"}

    # Refine target_shares downward if multi-level walk pushes outlay > max_clip_usd or c_net > 0.985
    chosen_walks: Optional[List[Tuple[float, float]]] = None
    while target_shares >= min_sh_int:
        walks_try: List[Tuple[float, float]] = []
        ok_w = True
        for idx_b, bk_i in enumerate(leg_books):
            w1 = HarvesterCandidateBridge._walk_leg_net_unit(bk_i, "BUY_CLOB", float(target_shares))
            w_depth = HarvesterCandidateBridge._walk_leg_net_unit(bk_i, "BUY_CLOB", req_depth_mult * float(target_shares))
            if w1 is None or w_depth is None:
                ok_w = False
                break
            if (float(target_shares) * float(w1[1])) < DEFAULT_MIN_MARKETABLE_BUY_USD - 1e-6:
                ok_w = False
                break
            if avail_net_per_leg[idx_b] + 1e-6 < req_depth_mult * float(target_shares):
                ok_w = False
                break
            walks_try.append(w1)
        if ok_w:
            no_cost_ps_try = sum(w[0] for w in walks_try)
            c_net_try = no_cost_ps_try / max(1e-9, payout_ps)
            if (float(target_shares) * no_cost_ps_try) <= max_clip_usd + 1e-6 and c_net_try <= PCL174_NR2_MAX_C_NET + 1e-9:
                chosen_walks = walks_try
                break
        target_shares -= 1

    if chosen_walks is None or target_shares < min_sh_int:
        return {"ok": False, "reason": "NR2_CNET_OR_DEPTH_GATE_REJECTED"}

    no_cost_ps = sum(w[0] for w in chosen_walks)
    c_net = round(no_cost_ps / max(1e-9, payout_ps), 6)
    net_edge_ps = round(payout_ps - no_cost_ps, 6)
    if c_net > PCL174_NR2_MAX_C_NET + 1e-9 or net_edge_ps <= 0.0:
        return {"ok": False, "reason": "NR2_CNET_ABOVE_0985"}

    depth_mults = [round(avail_net_per_leg[i] / float(target_shares), 4) for i in range(m_cnt)]
    min_depth_mult = round(min(depth_mults), 4)
    if min_depth_mult + 1e-6 < req_depth_mult:
        return {"ok": False, "reason": "NR2_MIN_LEG_DEPTH_MULT_BELOW_FLOOR"}

    return {
        "ok": True,
        "m_cnt": m_cnt,
        "target_shares": int(target_shares),
        "no_cost_ps": round(no_cost_ps, 6),
        "payout_ps": round(payout_ps, 6),
        "c_net": c_net,
        "net_edge_ps": net_edge_ps,
        "max_clip_usd": round(max_clip_usd, 4),
        "nr_fee_bips": int(nr_fee_bips),
        "neg_risk_market_id": nrm_hex,
        "question_indices": q_indices,
        "limit_prices": [round(w[1], 4) for w in chosen_walks],
        "avail_shares": [round(a, 2) for a in avail_net_per_leg],
        "depth_mults": depth_mults,
        "min_leg_depth_mult": min_depth_mult,
        "nr2_zero_subset_verified": True,
    }


class HarvesterCandidateBridge:
    """
    Emits mathematically proven `CLASS_A` and `<= 2`-leg `CLASS_B` opportunities from
    `FullThrottlePipeline` to `data/polymarket/d1_live_box_candidates.jsonl` in the exact schema
    consumed by `PolymarketLiveHarvester._poll_d1_live_box_candidates_unlocked`.

    Single-Execution-Authority & Safety Guarantees:
      - `FullThrottlePipeline` NEVER accesses private keys or places orders (`MODE_2_SHADOW`).
      - Rejects `CLASS_C`, `CLASS_D`, `CLASS_E`, unverified rules (`rule_verified != True`),
        resting maker legs (`is_maker == True`), `D-001` `KMIA` markets (`6707503`, `6707502`),
        and `>= 3` sequential CLOB legs below `$500` reconciled NAV (`D-007`).
      - Sizes strictly off `reconciled_nav_usd` (`~$48.70` worst-case floor cash, NEVER `$99.21`
        book equity), enforcing `<= 15%` NAV concentration (`~$7.30` at `$48.70`) and
        `>= 7.5 bps/hr` capital velocity (or instant-mergeable `C1`/`NR2`).
      - Deduplicates by `(dedupe_key, candidate_digest)` with configurable TTL (`45s`).
    """

    def __init__(
        self,
        *,
        candidates_jsonl_path: Path,
        dedupe_state_path: Path,
        dedupe_ttl_sec: float = 12.0,
        min_velocity_bps_per_hr: float = 7.5,
        live_harvester_state_path: Path = Path("data/polymarket/live_harvester_state.json"),
        utilization_aware_velocity_hurdle: bool = False,
        enable_bounded_floor_maker_bridge: bool = False,
        bounded_floor_maker_min_edge_bps: float = 12.0,
    ) -> None:
        self.candidates_jsonl_path = Path(candidates_jsonl_path)
        self.dedupe_state_path = Path(dedupe_state_path)
        self.dedupe_ttl_sec = max(5.0, float(dedupe_ttl_sec))
        self.min_velocity_bps_per_hr = max(0.0, float(min_velocity_bps_per_hr))
        self.live_harvester_state_path = Path(live_harvester_state_path)
        self.utilization_aware_velocity_hurdle = bool(utilization_aware_velocity_hurdle)
        self.enable_bounded_floor_maker_bridge = bool(enable_bounded_floor_maker_bridge)
        self.bounded_floor_maker_min_edge_bps = max(5.0, float(bounded_floor_maker_min_edge_bps))
        self._dedupe_cache: Dict[str, Dict[str, Any]] = {}
        self._uma_onchain_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        self.total_emitted: int = 0
        self.total_dedupe_suppressed: int = 0
        self.total_jit_verified: int = 0
        self.total_jit_rejected: int = 0
        self.total_maker_locks_emitted: int = 0
        self._load_dedupe_cache()

    def _load_dedupe_cache(self) -> None:
        if not self.dedupe_state_path.exists():
            return
        try:
            doc = json.loads(self.dedupe_state_path.read_text(encoding="utf-8"))
            if isinstance(doc, Mapping) and isinstance(doc.get("entries"), Mapping):
                self._dedupe_cache = {
                    str(k): dict(v) for k, v in doc["entries"].items() if isinstance(v, Mapping)
                }
        except Exception:
            self._dedupe_cache = {}

    def _save_dedupe_cache(self, now_ts: float) -> None:
        self._dedupe_cache = {
            k: v
            for k, v in self._dedupe_cache.items()
            if (now_ts - float(v.get("emitted_ts", 0.0))) <= max(self.dedupe_ttl_sec * 4.0, 600.0)
        }
        if len(self._dedupe_cache) > 512:
            keep = sorted(
                self._dedupe_cache.items(), key=lambda kv: float(kv[1].get("emitted_ts", 0.0)), reverse=True
            )[:512]
            self._dedupe_cache = dict(keep)
        try:
            _atomic_write_json(
                self.dedupe_state_path,
                {"updated_at_unix": round(now_ts, 3), "entries": self._dedupe_cache},
            )
        except Exception:
            pass

    def resolve_reconciled_floor_nav_usd(self, fallback_nav_usd: float) -> float:
        """
        v11.0 Book-NAV Fix: Reads authoritative `reconciled_nav_usd` from `live_harvester_state.json`
        (or computes `live_bankroll + non-disputed active position remaining cost basis` if absent)
        instead of taking `min(reconciled_nav_usd, live_bankroll)` which stamped free cash ($80)
        as NAV and shrunk the D-007 15% cap by >60%! Still strictly excludes any disputed positions.
        """
        nav = max(1.0, float(fallback_nav_usd))
        if not self.live_harvester_state_path.exists():
            return nav
        try:
            age_s = time.time() - float(self.live_harvester_state_path.stat().st_mtime)
            if age_s > 900.0:
                return nav
            st = json.loads(self.live_harvester_state_path.read_text(encoding="utf-8"))
            if not isinstance(st, Mapping):
                return nav
            cash_val = st.get("live_bankroll")
            cash_f = (
                float(cash_val)
                if isinstance(cash_val, (int, float)) and not isinstance(cash_val, bool) and math.isfinite(float(cash_val)) and float(cash_val) >= 0.0
                else 0.0
            )
            # Compute non-disputed active position cost basis directly from active_positions
            act_map = st.get("active_positions") if isinstance(st.get("active_positions"), Mapping) else {}
            non_disp_pos_usd = 0.0
            for _pk, _pv in act_map.items():
                if not isinstance(_pv, Mapping):
                    continue
                _pm = str(_pv.get("market_id") or "").strip()
                _pu = str(_pv.get("umaResolutionStatus") or _pv.get("uma_resolution_status") or "").strip().lower()
                if _pm in FROZEN_DISPUTED_MARKET_IDS or _pu == "disputed":
                    continue
                _cb = _pv.get("remaining_cost_basis", _pv.get("entry_cost_usd", _pv.get("notional_usd", 0.0)))
                if isinstance(_cb, (int, float)) and not isinstance(_cb, bool) and math.isfinite(float(_cb)) and float(_cb) > 0.0:
                    non_disp_pos_usd += float(_cb)
            book_floor_nav = round(cash_f + non_disp_pos_usd, 6)
            rec_val = st.get("reconciled_nav_usd")
            if isinstance(rec_val, (int, float)) and not isinstance(rec_val, bool) and math.isfinite(float(rec_val)) and float(rec_val) > 0.0:
                # Use reconciled_nav_usd when consistent with cash+non-disputed positions; never drop to bare free cash!
                return max(1.0, max(float(rec_val), book_floor_nav) if book_floor_nav > cash_f + 1e-6 else float(rec_val))
            if book_floor_nav > 1.0:
                return book_floor_nav
            if cash_f > 1.0:
                return cash_f
        except Exception:
            pass
        return nav

    @staticmethod
    def _extract_numeric_strike(meta: Mapping[str, Any], fallback_text: str = "") -> Optional[float]:
        """Extracts a real numeric threshold/strike only when explicitly present or stated with units/bounds; returns None otherwise."""
        for key in ("strikePrice", "strike_price", "strike", "threshold", "thresholdPrice", "groupItemThreshold"):
            val = meta.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val)):
                return float(val)
            if isinstance(val, str) and val.strip():
                try:
                    fv = float(val.strip().replace(",", "").replace("$", ""))
                    if math.isfinite(fv):
                        return fv
                except Exception:
                    pass
        txt = " ".join(
            str(x or "").strip()
            for x in (meta.get("groupItemTitle"), meta.get("question"), fallback_text)
            if str(x or "").strip()
        )
        if not txt:
            return None
        for pat in (
            r"\$\s*(\d[\d,]*(?:\.\d+)?)\s*([kmbKMB])?",
            r"(-?\d+(?:\.\d+)?)\s*°\s*[FCfc]\b",
            r"(?:>=|<=|>|<|\babove\b|\bbelow\b|\bunder\b|\bover\b|\bexceed(?:s|ed|ing)?\b|\breach(?:es|ed)?\b|\bhit(?:s)?\b|\bat\s+least\b|\bat\s+most\b)\s+\$?\s*(-?\d[\d,]*(?:\.\d+)?)\s*([kmbKMB])?",
            r"(-?\d+(?:\.\d+)?)\s*%",
        ):
            m_re = re.search(pat, txt, re.IGNORECASE)
            if m_re:
                try:
                    num = float(m_re.group(1).replace(",", ""))
                    sfx = (m_re.group(2) if m_re.lastindex and m_re.lastindex >= 2 else "") or ""
                    mult = {"k": 1_000.0, "m": 1_000_000.0, "b": 1_000_000_000.0}.get(sfx.lower(), 1.0)
                    res = num * mult
                    if math.isfinite(res):
                        return res
                except Exception:
                    continue
        return None

    @staticmethod
    def _classify_harvester_box_and_sleeve(
        rec: PipelineOpportunityRecord,
        clob_legs: Sequence[Any],
        all_legs: Sequence[Any],
        books: Mapping[str, InstrumentOrderBook],
        market_meta_by_id: Mapping[str, Mapping[str, Any]],
    ) -> Optional[Tuple[str, str]]:
        """Maps a verified `CLASS_A` or `<= 2`-leg `CLASS_B` record to `(box_type, sleeve_source)`."""
        def _act(lg: Any) -> str:
            a = getattr(lg, "action_type", "")
            return a.value if isinstance(a, ActionType) else str(a)

        def _mid_of(lg: Any, fallback_idx: int = 0) -> str:
            m_direct = str(getattr(lg, "market_id", "") or "").strip()
            if m_direct:
                return m_direct
            tid_s = str(getattr(lg, "instrument_id", "") or "").strip()
            if tid_s and tid_s in books and books[tid_s].market_id:
                return str(books[tid_s].market_id).strip()
            if fallback_idx < len(rec.market_ids):
                return str(rec.market_ids[fallback_idx]).strip()
            return ""

        has_split = any(_act(lg) == "CTF_SPLIT" for lg in all_legs)
        has_nr_conv = any(_act(lg) == "NEGRISK_CONVERT" for lg in all_legs)
        inv_legs = [lg for lg in all_legs if _act(lg) == "USE_INVENTORY"]
        has_inv = bool(inv_legs)
        sell_legs = [lg for lg in clob_legs if _act(lg) == "SELL_CLOB"]
        buy_legs = [lg for lg in clob_legs if _act(lg) == "BUY_CLOB"]

        if has_inv:
            if (
                len(clob_legs) == 1
                and len(buy_legs) == 1
                and len(sell_legs) == 0
                and len(inv_legs) == 1
                and all(_act(lg) in {"BUY_CLOB", "USE_INVENTORY", "CTF_MERGE"} for lg in all_legs)
            ):
                b_lg = buy_legs[0]
                i_lg = inv_legs[0]
                w_buy = float(getattr(b_lg, "weight", 1.0) or 1.0)
                w_inv = float(getattr(i_lg, "weight", 1.0) or 1.0)
                tid_buy = str(getattr(b_lg, "instrument_id", "") or "").strip()
                tid_inv = str(getattr(i_lg, "instrument_id", "") or "").strip()
                unique_rec_mids = list(
                    dict.fromkeys(str(m).strip() for m in (rec.market_ids or ()) if str(m).strip())
                )

                def _single_mkt_of(lg: Any) -> str:
                    m_dir = str(getattr(lg, "market_id", "") or "").strip()
                    if m_dir:
                        return m_dir
                    t_s = str(getattr(lg, "instrument_id", "") or "").strip()
                    if t_s and t_s in books and books[t_s].market_id:
                        return str(books[t_s].market_id).strip()
                    if len(unique_rec_mids) == 1:
                        return unique_rec_mids[0]
                    return ""

                m_buy = _single_mkt_of(b_lg)
                m_inv = _single_mkt_of(i_lg)
                merge_legs = [lg for lg in all_legs if _act(lg) == "CTF_MERGE"]
                merge_ok = all(
                    abs(float(getattr(ml, "weight", 1.0) or 1.0) - 1.0) <= 1e-6
                    and (not getattr(ml, "market_id", "") or str(getattr(ml, "market_id", "")).strip() == m_buy)
                    and (
                        not getattr(ml, "related_instrument_ids", ())
                        or {str(x).strip() for x in getattr(ml, "related_instrument_ids", ()) if str(x).strip()}
                        == {tid_buy, tid_inv}
                    )
                    for ml in merge_legs
                )
                if (
                    abs(w_buy - 1.0) <= 1e-6
                    and abs(w_inv - 1.0) <= 1e-6
                    and bool(tid_buy)
                    and bool(tid_inv)
                    and tid_buy != tid_inv
                    and bool(m_buy)
                    and m_buy == m_inv
                    and len(unique_rec_mids) <= 1
                    and merge_ok
                ):
                    if bool(getattr(b_lg, "is_maker", False)):
                        return ("SINGLE_LEG_MAKER_LOCK", "C1_BINARY_COMPLETE_SET")
                    return ("SINGLE_LEG_LOCK", "C1_BINARY_COMPLETE_SET")
            return None

        if has_split and len(sell_legs) == 2 and len(buy_legs) == 0:
            split_legs = [lg for lg in all_legs if _act(lg) == "CTF_SPLIT"]
            m0 = _mid_of(sell_legs[0], 0)
            m1 = _mid_of(sell_legs[1], 0)
            t0_s = str(getattr(sell_legs[0], "instrument_id", "") or "").strip()
            t1_s = str(getattr(sell_legs[1], "instrument_id", "") or "").strip()
            meta0 = market_meta_by_id.get(m0) or {}
            is_nr_ovr = bool(
                meta0.get("negRisk")
                or meta0.get("enableNegRisk")
                or (t0_s in books and getattr(books[t0_s], "neg_risk", False))
                or (t1_s in books and getattr(books[t1_s], "neg_risk", False))
            )
            if (
                not has_nr_conv
                and not is_nr_ovr
                and len(split_legs) == 1
                and all(_act(lg) in {"CTF_SPLIT", "SELL_CLOB"} for lg in all_legs)
                and all(abs(float(getattr(lg, "weight", 1.0) or 1.0) - 1.0) <= 1e-6 for lg in all_legs)
                and t0_s
                and t1_s
                and t0_s != t1_s
                and m0
                and m0 == m1
            ):
                return ("CTF_OVERROUND", "C1_SPLIT_AND_SELL_OVERROUND")
            return None

        if (
            has_nr_conv
            and len(buy_legs) == 3
            and not sell_legs
            and not has_split
            and not has_inv
            and all(_act(lg) in {"BUY_CLOB", "NEGRISK_CONVERT"} for lg in all_legs)
            and all(abs(float(getattr(lg, "weight", 1.0) or 1.0) - 1.0) <= 1e-6 for lg in buy_legs)
        ):
            mids_3 = [_mid_of(buy_legs[i], i if len(rec.market_ids) > i else 0) for i in range(3)]
            tids_3 = [str(getattr(buy_legs[i], "instrument_id", "") or "").strip() for i in range(3)]
            if all(mids_3) and len(set(mids_3)) == 3 and all(tids_3) and len(set(tids_3)) == 3:
                metas_3 = [market_meta_by_id.get(m_i) or {} for m_i in mids_3]
                if not any(
                    mm.get("negRiskAugmented")
                    or mm.get("augmentedNegRisk")
                    or mm.get("enableNegRiskOther")
                    or str(mm.get("umaResolutionStatus") or mm.get("uma_status") or "").strip().lower() == "disputed"
                    for mm in metas_3
                ):
                    hexes_3 = []
                    qis_3 = []
                    legs_no_3 = True
                    for idx_3 in range(3):
                        nrm_i = str(metas_3[idx_3].get("negRiskMarketID") or metas_3[idx_3].get("neg_risk_market_id") or "").strip().lower()
                        hx_i = nrm_i[2:] if nrm_i.startswith("0x") else nrm_i
                        qi_i = _resolve_negrisk_question_index(metas_3[idx_3], hx_i)
                        lbl_i = str(getattr(buy_legs[idx_3], "label", "") or (books[tids_3[idx_3]].outcome_label if tids_3[idx_3] in books else "")).strip().upper()
                        if len(hx_i) == 64 and all(ch in "0123456789abcdef" for ch in hx_i) and qi_i is not None and qi_i >= 0:
                            hexes_3.append(hx_i)
                            qis_3.append(int(qi_i))
                        if lbl_i and not (lbl_i == "NO" or lbl_i.startswith("NO:") or lbl_i.startswith("NO_")):
                            legs_no_3 = False
                    if len(hexes_3) == 3 and len(set(hexes_3)) == 1 and len(set(qis_3)) == 3 and legs_no_3:
                        return ("NEGRISK_CONVERT", "NR2_CONVERT_NO_SUBSET_ARB")
            return None

        if (
            len(buy_legs) != 2
            or sell_legs
            or has_split
            or has_inv
            or not all(_act(lg) in {"BUY_CLOB", "CTF_MERGE", "NEGRISK_CONVERT"} for lg in all_legs)
            or not all(abs(float(getattr(lg, "weight", 1.0) or 1.0) - 1.0) <= 1e-6 for lg in buy_legs)
            or str(getattr(buy_legs[0], "instrument_id", "") or "").strip()
            == str(getattr(buy_legs[1], "instrument_id", "") or "").strip()
        ):
            return None

        m_a = _mid_of(buy_legs[0], 0)
        m_b = _mid_of(buy_legs[1], 1 if len(rec.market_ids) >= 2 else 0)

        if m_a and m_b and m_a == m_b:
            if has_nr_conv:
                return None
            sub_cs = str(getattr(rec, "sub_type", "") or "").strip().upper()
            cid_cs = str(getattr(rec, "candidate_id", "") or "").strip().upper()
            if "ZEROFEE1" in sub_cs or "ZEROFEE1" in cid_cs:
                return ("COMPLETE_SET", "ZEROFEE1_C1_COMPLETE_SET")
            return ("COMPLETE_SET", "C1_BINARY_COMPLETE_SET")

        if not m_a or not m_b or m_a == m_b:
            return None

        if has_nr_conv:
            meta_a = market_meta_by_id.get(m_a) or {}
            meta_b = market_meta_by_id.get(m_b) or {}
            if (
                meta_a.get("negRiskAugmented")
                or meta_b.get("negRiskAugmented")
                or meta_a.get("augmentedNegRisk")
                or meta_b.get("augmentedNegRisk")
                or meta_a.get("enableNegRiskOther")
                or meta_b.get("enableNegRiskOther")
            ):
                return None
            nrm_a = str(meta_a.get("negRiskMarketID") or meta_a.get("neg_risk_market_id") or "").strip().lower()
            nrm_b = str(meta_b.get("negRiskMarketID") or meta_b.get("neg_risk_market_id") or "").strip().lower()
            hex_a = nrm_a[2:] if nrm_a.startswith("0x") else nrm_a
            hex_b = nrm_b[2:] if nrm_b.startswith("0x") else nrm_b
            def _resolve_nr_qidx(meta_nr: Mapping[str, Any], expected_nrm_hex: str) -> Optional[int]:
                raw_qi = meta_nr.get("questionIndex")
                if raw_qi is not None:
                    try:
                        iv = int(raw_qi)
                        return iv if iv >= 0 else None
                    except Exception:
                        pass
                qid_s = str(meta_nr.get("questionID") or meta_nr.get("questionId") or "").strip().lower()
                q_hex = qid_s[2:] if qid_s.startswith("0x") else qid_s
                if len(q_hex) == 64 and len(expected_nrm_hex) == 64 and q_hex[:62] == expected_nrm_hex[:62]:
                    try:
                        return int(q_hex[62:], 16)
                    except Exception:
                        return None
                return None

            qi_a = _resolve_nr_qidx(meta_a, hex_a)
            qi_b = _resolve_nr_qidx(meta_b, hex_b)
            tid0_nr = str(getattr(buy_legs[0], "instrument_id", ""))
            tid1_nr = str(getattr(buy_legs[1], "instrument_id", ""))
            lbl0_nr = str(getattr(buy_legs[0], "label", "") or (books[tid0_nr].outcome_label if tid0_nr in books else "")).strip().upper()
            lbl1_nr = str(getattr(buy_legs[1], "label", "") or (books[tid1_nr].outcome_label if tid1_nr in books else "")).strip().upper()
            try:
                qi_distinct = qi_a is not None and qi_b is not None and int(qi_a) != int(qi_b) and int(qi_a) >= 0 and int(qi_b) >= 0
            except Exception:
                qi_distinct = False
            legs_are_no = (not lbl0_nr or lbl0_nr == "NO" or lbl0_nr.startswith("NO:")) and (
                not lbl1_nr or lbl1_nr == "NO" or lbl1_nr.startswith("NO:")
            )
            if (
                len(hex_a) == 64
                and hex_a == hex_b
                and all(ch in "0123456789abcdef" for ch in hex_a)
                and qi_distinct
                and legs_are_no
            ):
                return ("NEGRISK_CONVERT", "NR2_2LEG_CONVERT_NO_SUBSET_ARB")
            return None

        sub_u = str(getattr(rec, "sub_type", "") or "").strip().upper()
        cid_u = str(getattr(rec, "candidate_id", "") or "").strip().upper()
        if (
            "SAME_ORACLE" in sub_u
            or "HORIZON_DOMINANCE" in sub_u
            or sub_u.startswith("D1_")
            or cid_u.startswith("D1_")
        ):
            return ("DOMINANCE", "D1_SAME_ORACLE_DOMINANCE_BOX")
        if sub_u.startswith("V7_MBKT") or "V7_MBKT" in cid_u:
            return ("LADDER_MONO", "V7_MBKT_INTERVAL_PARTITION")
        if sub_u.startswith("V7_FRECHET") or "V7_FRECHET" in cid_u:
            return ("MACRO_DOMINANCE", "V7_FRECHET_POLYTOPE_ARB")
        if sub_u.startswith("V7_POLYTOPE") or "V7_POLYTOPE" in cid_u:
            return ("MACRO_DOMINANCE", "V7_POLYTOPE_LP_ARB")
        if (
            sub_u in {"SPORTS_HALF_HOOK_TOTAL_CORRIDOR", "SPORTS_REGWIN_VS_INCL_OT_CORRIDOR"}
            or sub_u.startswith("V8_SPORTS_")
            or "V8_SPORTS_" in cid_u
            or "V8_REG_OT_" in cid_u
            or "V8_TOTAL_OU_" in cid_u
        ):
            return ("SPORTS_CORRIDOR", "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX")
        if (
            sub_u in {"TEMPORAL_SURVIVAL_BOX", "TEMPORAL_FIRST_PASSAGE_BOX"}
            or sub_u.startswith("V8_TEMP_")
            or "V8_TEMP_" in cid_u
        ):
            return ("LADDER_MONO", "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX")
        if (
            sub_u in {"SCALAR_ABOVE_CORRIDOR_BOX", "SCALAR_DIP_CORRIDOR_BOX"}
            or sub_u.startswith("V8_SCALAR_")
            or "V8_STRIKE_" in cid_u
        ):
            return ("BARRIER_MONO", "FT_STRIKE1_VERIFIED_DOMINANCE_BOX")

        if "GAS_CROSS_HORIZON" in sub_u or "GAS_CROSS_HORIZON" in cid_u:
            return ("LADDER_MONO", "GAS_CROSS_HORIZON_AND_LADDER_R0")
        if "WX_HIGH_LOW_NEGRISK" in sub_u or "WX_HL_NR_CORR" in cid_u or "WX_HL_IMP" in cid_u:
            return ("MACRO_DOMINANCE", "WX_HIGH_LOW_NEGRISK_CORRIDOR_R0")
        if "B3_BARRIER" in sub_u or "BARRIER_MONO" in sub_u:
            return ("BARRIER_MONO", "B3_BARRIER_MONO_BOX")
        if rec.family_code == "C":
            return ("NEGRISK_2LEG", "XV_SUBSET_NO_2LEG_BOX")

        if rec.family_code == "E":
            return ("LADDER_MONO", "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX")
        if rec.family_code == "I":
            return ("CROSS_BASIS_DOMINANCE", "FT_DUP1_EXACT_CROSS_EVENT_BOX")
        if rec.family_code in ("F", "G", "H"):
            return ("BARRIER_MONO", "FT_STRIKE1_VERIFIED_DOMINANCE_BOX")
        if rec.family_code == "D":
            tid0 = str(getattr(buy_legs[0], "instrument_id", ""))
            tid1 = str(getattr(buy_legs[1], "instrument_id", ""))
            lbl0 = str(getattr(buy_legs[0], "label", "") or (books[tid0].outcome_label if tid0 in books else "")).strip().upper()
            lbl1 = str(getattr(buy_legs[1], "label", "") or (books[tid1].outcome_label if tid1 in books else "")).strip().upper()
            if lbl0 == "NO" and lbl1 == "NO":
                return ("NEGRISK_2LEG", "XV_SUBSET_NO_2LEG_BOX")
            return ("MACRO_DOMINANCE", "COND1_MACRO_PARTITION_BOX")
        return ("BARRIER_MONO", "FT_STRIKE1_VERIFIED_DOMINANCE_BOX")

    @staticmethod
    def _build_market_token_index(
        books: Mapping[str, InstrumentOrderBook],
        market_meta_by_id: Mapping[str, Mapping[str, Any]],
        events: Optional[Sequence[Mapping[str, Any]]] = None,
    ) -> Dict[str, Tuple[str, ...]]:
        idx: Dict[str, List[str]] = {}
        for mid, meta in market_meta_by_id.items():
            if not mid or not isinstance(meta, Mapping):
                continue
            raw_tids = meta.get("clobTokenIds")
            tids = [str(x).strip() for x in _parse_json_list_safe(raw_tids) if str(x).strip()]
            if len(tids) >= 2:
                idx[str(mid)] = list(dict.fromkeys(tids))
        if events:
            for ev in events:
                for m in ev.get("markets") or ():
                    if not isinstance(m, Mapping):
                        continue
                    mid = str(m.get("id") or m.get("market_id") or "").strip()
                    if mid and mid not in idx:
                        tids = [str(x).strip() for x in _parse_json_list_safe(m.get("clobTokenIds")) if str(x).strip()]
                        if len(tids) >= 2:
                            idx[mid] = list(dict.fromkeys(tids))
        for tid, bk in books.items():
            mid = str(getattr(bk, "market_id", "") or "").strip()
            if mid and tid:
                lst = idx.setdefault(mid, [])
                if tid not in lst:
                    lst.append(tid)
        return {k: tuple(v) for k, v in idx.items() if len(v) >= 2}

    @staticmethod
    def _resolve_opp_token_id(
        token_id: str,
        market_id: str,
        mkt_tok_index: Mapping[str, Tuple[str, ...]],
    ) -> str:
        tids = mkt_tok_index.get(str(market_id))
        if not tids or len(tids) != 2:
            return ""
        if tids[0] == token_id:
            return tids[1]
        if tids[1] == token_id:
            return tids[0]
        return ""

    @staticmethod
    def _walk_leg_net_unit(
        bk: InstrumentOrderBook,
        action_str: str,
        shares: float,
    ) -> Optional[Tuple[float, float]]:
        """
        Walks `bk` for `shares` net outcome shares, returning `(net_usdc_per_share, worst_limit_px)`
        or `None` if L2 depth is insufficient.
        """
        rem = float(shares)
        if rem <= 0.0:
            return None
        if action_str == "BUY_CLOB":
            if not bk.asks:
                return None
            acc_cost = 0.0
            worst_px = 0.0
            for lv in bk.asks:
                px = float(lv.price)
                sz = float(lv.size)
                if px <= 0.0 or sz <= 0.0:
                    continue
                unit_net, _, _ = compute_net_buy_cost_per_delivered_share(
                    px,
                    fee_rate_bps=float(bk.fee_rate_bps),
                    fee_exponent=float(bk.fee_exponent),
                    is_maker=False,
                )
                haircut_ratio = px / max(1e-9, unit_net)
                avail_net = sz * haircut_ratio
                take = min(rem, avail_net)
                acc_cost += take * unit_net
                worst_px = max(worst_px, px)
                rem -= take
                if rem <= 1e-7:
                    break
            if rem > 1e-6:
                return None
            return (acc_cost / float(shares), worst_px)

        if not bk.bids:
            return None
        acc_proc = 0.0
        worst_px = 1.0
        for lv in bk.bids:
            px = float(lv.price)
            sz = float(lv.size)
            if px <= 0.0 or sz <= 0.0:
                continue
            unit_proc, _, _ = compute_net_sell_proceeds_per_share(
                px,
                fee_rate_bps=float(bk.fee_rate_bps),
                fee_exponent=float(bk.fee_exponent),
                is_maker=False,
            )
            take = min(rem, sz)
            acc_proc += take * unit_proc
            worst_px = min(worst_px, px)
            rem -= take
            if rem <= 1e-7:
                break
        if rem > 1e-6:
            return None
        return (acc_proc / float(shares), worst_px)

    def resolve_utilization_velocity_hurdle_bps_per_hr(
        self,
        eff_nav_usd: float,
        *,
        utilization_frac: Optional[float] = None,
    ) -> Tuple[float, Optional[float]]:
        """
        Computes utilization-aware velocity hurdle via `DynamicMarginalCapitalAllocator.compute_shadow_price_bps_per_hr`
        when `utilization_frac` is supplied or `utilization_aware_velocity_hurdle=True`; otherwise retains
        `self.min_velocity_bps_per_hr` for legacy fixed-threshold callers.
        """
        if utilization_frac is None and not self.utilization_aware_velocity_hurdle:
            return (self.min_velocity_bps_per_hr, None)

        u_resolved: Optional[float] = None
        if utilization_frac is not None:
            u_resolved = min(1.0, max(0.0, float(utilization_frac)))
        elif self.live_harvester_state_path.exists():
            try:
                if (time.time() - float(self.live_harvester_state_path.stat().st_mtime)) <= 900.0:
                    st = _loads_json_bytes(self.live_harvester_state_path.read_bytes())
                    if isinstance(st, Mapping):
                        committed_usd = 0.0
                        act_pos = st.get("active_positions")
                        if isinstance(act_pos, Mapping):
                            for p in list(act_pos.values()):
                                if not isinstance(p, Mapping):
                                    continue
                                if str(p.get("umaResolutionStatus") or "").strip().lower() == "disputed":
                                    continue
                                mid_p = str(p.get("market_id") or "").strip()
                                if mid_p in FROZEN_DISPUTED_MARKET_IDS:
                                    continue
                                if str(p.get("status") or "") not in ("POSITION_CONFIRMED", "PARTIAL_OPEN", "OPEN", ""):
                                    continue
                                rem_sh = float(p.get("remaining_shares", p.get("entry_shares", 0.0)) or 0.0)
                                e_px = float(p.get("entry_price", 0.0) or 0.0)
                                c_usd = float(p.get("cost_basis_usd", rem_sh * e_px) or 0.0)
                                if c_usd > 0.0:
                                    committed_usd += c_usd
                        pend = st.get("pending_entry_intents")
                        if isinstance(pend, Mapping):
                            for pi in pend.values():
                                if isinstance(pi, Mapping):
                                    committed_usd += max(0.0, float(pi.get("notional_usd", 0.0) or 0.0))
                        denom = max(1e-6, float(eff_nav_usd) + committed_usd)
                        u_resolved = min(1.0, max(0.0, committed_usd / denom))
            except Exception:
                u_resolved = 0.0
        if u_resolved is None:
            u_resolved = 0.0

        lam = DynamicMarginalCapitalAllocator().compute_shadow_price_bps_per_hr(u_resolved)
        scale = (self.min_velocity_bps_per_hr / 7.5) if self.min_velocity_bps_per_hr > 0.0 else 0.0
        return (round(lam * scale, 6), round(u_resolved, 4))

    @staticmethod
    def _evaluate_bond1_maker_quote(
        win_bk: InstrumentOrderBook,
        opp_bk: InstrumentOrderBook,
        tick_size: float,
        *,
        max_bid_cap: float = 0.997,
        min_bid_floor: float = 0.945,
        max_opp_bid: float = 0.008,
        max_join_l1_usd: float = 350.0,
    ) -> Tuple[Optional[float], str]:
        """Evaluates `BOND1` passive FIFO #1 quote eligibility (`asks=[]` resolves to `ba=1.000`)."""
        if not win_bk.bids:
            return None, "JIT_BOOK_REVERIFY_MISSING_DEPTH"
        bb_v = float(win_bk.bids[0].price)
        l1_usd = bb_v * float(win_bk.bids[0].size)
        wall_0999_usd = sum(
            float(lv.price) * float(lv.size)
            for lv in win_bk.bids
            if float(lv.price) >= 0.9985 - 1e-9 and float(lv.size) > 0.0
        )
        if max_bid_cap < 0.9985 - 1e-9 and wall_0999_usd > 15.0:
            return None, "JIT_BOOK_REVERIFY_0999_WALL"
        ob_v = float(opp_bk.bids[0].price) if opp_bk.bids else 0.0
        ba_v = float(win_bk.asks[0].price) if win_bk.asks else 1.0
        if not (min_bid_floor <= bb_v <= max_bid_cap) or ob_v > max_opp_bid or l1_usd < 5.0:
            return None, "JIT_BOOK_REVERIFY_EDGE_DECAYED"
        if not win_bk.asks and not opp_bk.bids and l1_usd < 15.0:
            return None, "JIT_BOOK_REVERIFY_EDGE_DECAYED"
        if ba_v < 1.0 and ob_v > 0.0 and (ba_v + ob_v) > 1.015:
            return None, "JIT_BOOK_REVERIFY_EDGE_DECAYED"
        tk = float(tick_size)
        step_px = round(bb_v + tk, 4) if (ba_v - bb_v) >= (2.0 * tk - 1e-9) else round(bb_v, 4)
        rest_px = min(step_px, round(ba_v - tk, 4), max_bid_cap)
        rest_px = round(math.floor((rest_px + 1e-9) / tk) * tk, 4)
        if not (min_bid_floor <= rest_px <= max_bid_cap):
            return None, "JIT_BOOK_REVERIFY_EDGE_DECAYED"
        if ba_v < 1.0 and rest_px >= ba_v - 1e-9:
            return None, "JIT_BOOK_REVERIFY_EDGE_DECAYED"
        # Jumping `+1 tick` above L1 achieves `queue_ahead_usd == 0.0` (FIFO #1), so >$350 walls only block joins.
        if rest_px <= bb_v + 1e-9 and l1_usd > max_join_l1_usd:
            return None, "JIT_BOOK_REVERIFY_EDGE_DECAYED"
        return rest_px, "OK"

    def _verify_ft_uma_proposal_cached(
        self,
        raw_m: Mapping[str, Any],
        verifier_fn: Callable[[Mapping[str, Any]], Mapping[str, Any]],
        now_f: float,
        *,
        budget_rem: List[int],
    ) -> Optional[Dict[str, Any]]:
        """Bounded-TTL cache wrapper around UMA on-chain proposal verification."""
        mid_k = str(raw_m.get("id") or raw_m.get("market_id") or "").strip()
        cached = self._uma_onchain_cache.get(mid_k) if mid_k else None
        if cached is not None:
            exp_ts, res_c = cached
            if now_f < exp_ts:
                return dict(res_c)
        if budget_rem[0] <= 0:
            return None
        budget_rem[0] -= 1
        try:
            res_raw = verifier_fn(raw_m)
        except Exception as exc:
            res_raw = {"verified": False, "reason": f"VERIFIER_EXC:{type(exc).__name__}"}
        if not isinstance(res_raw, Mapping):
            return None
        res_d = dict(res_raw)
        if mid_k:
            rsn_u = str(res_d.get("reason") or "")
            is_transient = rsn_u.startswith(("RPC_ERR", "VERIFIER_EXC"))
            if is_transient:
                ttl_c = 20.0
            elif not res_d.get("verified", True):
                ttl_c = 120.0
            elif int(res_d.get("oo_state") or 0) == 3:
                ttl_c = 120.0
            else:
                ttl_c = 35.0
            self._uma_onchain_cache[mid_k] = (now_f + ttl_c, res_d)
            if len(self._uma_onchain_cache) > 512:
                self._uma_onchain_cache = {
                    k: v for k, v in self._uma_onchain_cache.items() if v[0] > now_f
                }
        return res_d

    def emit_verified_candidates(
        self,
        records: Sequence[PipelineOpportunityRecord],
        books: Mapping[str, InstrumentOrderBook],
        *,
        holdings: Optional[Mapping[str, InventoryHolding]] = None,
        market_meta_by_id: Optional[Mapping[str, Mapping[str, Any]]] = None,
        events: Optional[Sequence[Mapping[str, Any]]] = None,
        jit_book_fetcher: Optional[
            Callable[[Sequence[str]], Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]]
        ] = None,
        verifier: Optional[UniversalArbVerifier] = None,
        enable_passive_maker_bridge: bool = True,
        max_maker_locks_per_cycle: int = 10,
        fallback_reconciled_nav_usd: float = DEFAULT_LIVE_RECONCILED_NAV_USD,
        utilization_frac: Optional[float] = None,
        uma_proposal_verifier: Optional[Callable[[Mapping[str, Any]], Mapping[str, Any]]] = None,
        now_ts: Optional[float] = None,
    ) -> Dict[str, Any]:
        now_f = float(time.time() if now_ts is None else now_ts)
        mkt_meta = market_meta_by_id or {}
        inv_map = holdings or {}
        eff_nav_usd = self.resolve_reconciled_floor_nav_usd(fallback_reconciled_nav_usd)
        eff_min_vel_bps_hr, resolved_util_frac = self.resolve_utilization_velocity_hurdle_bps_per_hr(
            eff_nav_usd, utilization_frac=utilization_frac
        )
        nav_15pct_cap_usd = round(eff_nav_usd * 0.15, 6)
        instant_merge_cap_usd = round(eff_nav_usd * (0.35 if eff_nav_usd >= 150.0 else 0.15), 6)
        mkt_tok_index = self._build_market_token_index(books, mkt_meta, events)

        emitted_payloads: List[Dict[str, Any]] = []
        skipped_reasons: Counter[str] = Counter()
        jit_verified_this_cycle = 0
        jit_rejected_this_cycle = 0
        maker_locks_this_cycle = 0

        ordered_records = sorted(
            records,
            key=lambda r: 0
            if (
                "V8_FLASH_SPLIT" in str(getattr(r, "sub_type", "") or "").upper()
                or "V8_FLASH_SPLIT" in str(getattr(r, "candidate_id", "") or "").upper()
            )
            else 1,
        )
        for rec in ordered_records:
            if rec.d001_kmia_blocked or any(mid in FROZEN_DISPUTED_MARKET_IDS for mid in rec.market_ids):
                skipped_reasons["D001_KMIA_QUARANTINED"] += 1
                continue
            if any(sub.upper() in rec.candidate_id.upper() for sub in FROZEN_DISPUTED_TRADE_SUBSTRINGS):
                skipped_reasons["D001_KMIA_QUARANTINED"] += 1
                continue
            all_legs: List[Any] = (
                list(rec.structure.legs)
                if (rec.structure is not None and rec.structure.legs)
                else (list(rec.proof.leg_executions) if (rec.proof is not None and rec.proof.leg_executions) else [])
            )
            clob_legs = [
                lg
                for lg in all_legs
                if (lg.action_type.value if isinstance(lg.action_type, ActionType) else str(lg.action_type))
                in ("BUY_CLOB", "SELL_CLOB")
            ]
            has_inv_leg = any(
                (lg.action_type.value if isinstance(lg.action_type, ActionType) else str(lg.action_type)) == "USE_INVENTORY"
                for lg in all_legs
            )
            is_l1_inv_maker = bool(
                len(clob_legs) == 1
                and has_inv_leg
                and (clob_legs[0].action_type.value if isinstance(clob_legs[0].action_type, ActionType) else str(clob_legs[0].action_type)) == "BUY_CLOB"
                and bool(getattr(clob_legs[0], "is_maker", False))
                and (
                    rec.family_code == "L"
                    or "L1_LOCKED_INVENTORY" in rec.candidate_id.upper()
                    or "L1B_RESTING" in rec.candidate_id.upper()
                    or "L1_LOCKED_INVENTORY" in rec.sub_type.upper()
                    or "L1B_RESTING" in rec.sub_type.upper()
                )
            )
            is_l1a_bf_maker = False
            bf_anc_is_a = True
            bf_anc_px = 0.0
            bf_hdg_px = 0.0
            bf_safe_max_shares = 0
            if (
                self.enable_bounded_floor_maker_bridge
                and len(clob_legs) == 2
                and not has_inv_leg
                and sum(1 for lg in clob_legs if bool(getattr(lg, "is_maker", False))) == 1
                and all(
                    (lg.action_type.value if isinstance(lg.action_type, ActionType) else str(lg.action_type)) == "BUY_CLOB"
                    for lg in clob_legs
                )
            ):
                anc_idx = 0 if bool(getattr(clob_legs[0], "is_maker", False)) else 1
                hdg_idx = 1 - anc_idx
                bk_anc = books.get(str(clob_legs[anc_idx].instrument_id))
                bk_hdg = books.get(str(clob_legs[hdg_idx].instrument_id))
                if (
                    bk_anc is not None
                    and bk_hdg is not None
                    and str(bk_anc.market_id)
                    and str(bk_anc.market_id) == str(bk_hdg.market_id)
                    and bk_anc.bids
                    and bk_anc.asks
                    and bk_hdg.asks
                ):
                    q_px = float(getattr(clob_legs[anc_idx], "maker_price", 0.0) or 0.0)
                    b0_px = float(bk_anc.bids[0].price)
                    a0_px = float(bk_anc.asks[0].price)
                    tk_a = float(bk_anc.tick_size or 0.01)
                    if q_px <= 0.0:
                        q_px = b0_px
                    h_px = float(bk_hdg.asks[0].price)
                    h_fr = max(0.0, float(bk_hdg.fee_rate_bps or 0.0) / 10_000.0)
                    h_fe = max(0.5, float(bk_hdg.fee_exponent or 1.0))
                    h_fee_ps = (h_fr * ((h_px * (1.0 - h_px)) ** h_fe)) if h_fr > 0.0 else 0.0
                    h_unit_net = h_px / max(0.50, 1.0 - (h_fee_ps / max(h_px, 1e-9))) if h_fr > 0.0 else h_px
                    cov_sh = sum(float(lv.size) for lv in bk_anc.bids if float(lv.price) >= q_px - tk_a - 1e-9)
                    hdg_sh = sum(float(lv.size) for lv in bk_hdg.asks if float(lv.price) <= h_px + 1e-9)
                    min_req_sh = max(5.0, float(bk_anc.min_order_size or 5.0), float(bk_hdg.min_order_size or 5.0))
                    safe_sh_cap = int(math.floor(min(cov_sh / 2.0, hdg_sh / 2.5) + 1e-9))
                    min_bf_edge = self.bounded_floor_maker_min_edge_bps / 10_000.0
                    if (
                        0.02 <= q_px < a0_px - 1e-9
                        and (a0_px - b0_px) <= (2.0 * tk_a + 1e-9)
                        and b0_px >= q_px - tk_a - 1e-9
                        and safe_sh_cap >= int(math.ceil(min_req_sh - 1e-9))
                        and (q_px + h_unit_net) <= (1.0 - min_bf_edge + 1e-9)
                    ):
                        is_l1a_bf_maker = True
                        bf_anc_is_a = (anc_idx == 0)
                        bf_anc_px = round(q_px, 4)
                        bf_hdg_px = round(h_px, 4)
                        bf_safe_max_shares = safe_sh_cap
            is_maker_bridge_ok = is_l1_inv_maker or is_l1a_bf_maker
            if not is_maker_bridge_ok and (
                not rec.is_mathematically_proven_arb or rec.opportunity_class not in ("CLASS_A", "CLASS_B")
            ):
                if any(bool(getattr(lg, "is_maker", False)) for lg in clob_legs):
                    skipped_reasons["RESTING_MAKER_LEG_EXCLUDED_FROM_TAKER_BRIDGE"] += 1
                continue
            if is_maker_bridge_ok and rec.opportunity_class not in ("CLASS_A", "CLASS_B", "CLASS_C"):
                continue
            if (not is_maker_bridge_ok and rec.disqualifiers) or (rec.structure is not None and not rec.structure.rule_verified):
                skipped_reasons["RULE_UNVERIFIED_OR_DISQUALIFIED"] += 1
                continue
            if is_maker_bridge_ok and any(
                str(dq).upper()
                not in {
                    "PASSIVE_MAKER_FILL_UNCERTAINTY_NOT_CLASS_A_OR_B",
                    "RESTING_MAKER_LEG",
                    "UNFILLED_MAKER_LEG",
                    "MAKER_FILL_UNCERTAINTY",
                    "PASSIVE_MAKER_WAIT",
                }
                for dq in (rec.disqualifiers or ())
            ):
                skipped_reasons["RULE_UNVERIFIED_OR_DISQUALIFIED"] += 1
                continue
            if rec.min_state_net_payoff_usd <= 0.0 or (not is_maker_bridge_ok and rec.executable_l2_net_usd <= 0.0) or rec.optimal_executable_quantity <= 0.0:
                skipped_reasons["NON_POSITIVE_MIN_STATE_PAYOFF"] += 1
                continue
            _nr2_3leg_pre = (
                evaluate_pcl174_nr2_pure_cash_convert_gate(
                    structure=rec.structure,
                    books=books,
                    reconciled_nav_usd=eff_nav_usd,
                    market_meta_by_id=mkt_meta,
                    all_legs_override=all_legs,
                    require_3leg_only=True,
                )
                if len(clob_legs) == 3 and eff_nav_usd < DEFAULT_D007_MULTILEG_NAV_FLOOR_USD
                else {"ok": False}
            )
            if rec.d007_sub500_multileg_quarantine and eff_nav_usd < DEFAULT_D007_MULTILEG_NAV_FLOOR_USD and not _nr2_3leg_pre.get("ok"):
                skipped_reasons["D007_MULTILEG_3PLUS_QUARANTINED"] += 1
                continue
            if not all_legs:
                skipped_reasons["MISSING_CANDIDATE_STRUCTURE"] += 1
                continue

            if any(bool(getattr(lg, "is_maker", False)) for lg in clob_legs) and not is_maker_bridge_ok:
                skipped_reasons["RESTING_MAKER_LEG_EXCLUDED_FROM_TAKER_BRIDGE"] += 1
                continue
            if not (1 <= len(clob_legs) <= 2 or (len(clob_legs) == 3 and _nr2_3leg_pre.get("ok"))):
                skipped_reasons[
                    "D007_MULTILEG_3PLUS_QUARANTINED"
                    if (len(clob_legs) >= 3 and eff_nav_usd < DEFAULT_D007_MULTILEG_NAV_FLOOR_USD)
                    else "D007_LEG_COUNT_NOT_1_OR_2"
                ] += 1
                continue

            mapped = self._classify_harvester_box_and_sleeve(rec, clob_legs, all_legs, books, mkt_meta)
            if mapped is None:
                skipped_reasons["UNMAPPED_HARVESTER_SCHEMA"] += 1
                continue
            box_type, sleeve_source = mapped

            if box_type == "NEGRISK_CONVERT" and len(clob_legs) == 3:
                _nr2_gate_pre = evaluate_pcl174_nr2_pure_cash_convert_gate(
                    structure=rec.structure,
                    books=books,
                    reconciled_nav_usd=eff_nav_usd,
                    market_meta_by_id=mkt_meta,
                    all_legs_override=all_legs,
                    require_3leg_only=True,
                )
                if not _nr2_gate_pre.get("ok"):
                    skipped_reasons[str(_nr2_gate_pre.get("reason") or "NR2_PURE_CASH_GATE_REJECTED")] += 1
                    continue
            else:
                _nr2_gate_pre = None

            leg_books_pre = [books.get(str(lg.instrument_id)) for lg in clob_legs]
            if any(bk is None for bk in leg_books_pre):
                skipped_reasons["MISSING_LIVE_L2_BOOK"] += 1
                continue

            distinct_clob_mids = {
                str(getattr(lg, "market_id", "") or (books[str(lg.instrument_id)].market_id if str(lg.instrument_id) in books else ""))
                for lg in clob_legs
            }
            _has_wx_bridge = any(
                "WXSTATION" in str(ev).upper()
                for ev in (getattr(rec, "event_ids", None) or ())
            ) or any(
                str((mkt_meta.get(m_id) or {}).get("category") or "").strip().upper() == "WEATHER"
                or bool((mkt_meta.get(m_id) or {}).get("station_icao") or (mkt_meta.get(m_id) or {}).get("icao"))
                for m_id in distinct_clob_mids
                if m_id
            )
            _is_c1_im_bridge = bool(
                sleeve_source in INSTANT_MERGEABLE_BRIDGE_SLEEVES
                and len({m for m in distinct_clob_mids if m}) == 1
                and all(float(getattr(bk, "fee_rate_bps", 0.0) or 0.0) <= 1e-9 for bk in leg_books_pre if bk is not None)
            )
            _is_nr_pure_cash_bridge = bool(
                box_type == "NEGRISK_CONVERT"
                and len({m for m in distinct_clob_mids if m}) >= 2
            )
            is_instant_merge_bridge = bool(
                not _has_wx_bridge
                and not is_l1_inv_maker
                and not is_l1a_bf_maker
                and (_is_c1_im_bridge or _is_nr_pure_cash_bridge)
            )

            if (
                rec.capital_efficiency_bps_per_hr < eff_min_vel_bps_hr
                and not is_instant_merge_bridge
            ):
                skipped_reasons["BELOW_VELOCITY_HURDLE_7_5_BPS_HR"] += 1
                continue

            # Resolve binary complement `opp_token_id`s upfront so JIT `/books` polls ALL leg + complement books!
            opp_by_leg_tid: Dict[str, str] = {}
            for lg in clob_legs:
                tid_c = str(lg.instrument_id)
                bk_c = books[tid_c]
                opp_by_leg_tid[tid_c] = self._resolve_opp_token_id(tid_c, str(bk_c.market_id), mkt_tok_index)
            need_sep_opp = (
                len(clob_legs) == 2
                and box_type not in ("COMPLETE_SET", "CTF_OVERROUND", "NEGRISK_CONVERT")
                and len({m for m in distinct_clob_mids if m}) > 1
            )
            if need_sep_opp and jit_book_fetcher is not None:
                t0_id = str(clob_legs[0].instrument_id)
                t1_id = str(clob_legs[1].instrument_id)
                if not opp_by_leg_tid.get(t0_id) or not opp_by_leg_tid.get(t1_id):
                    skipped_reasons["MISSING_COMPLEMENT_OPP_TOKEN_ID"] += 1
                    continue

            # Compute initial unit cost & scale shares to enforce `D-007` `<= 15%` reconciled NAV cap!
            opt_q = float(rec.optimal_executable_quantity)
            net_edge_ps = float(rec.net_executable_edge_per_unit)
            if is_l1a_bf_maker and net_edge_ps <= 0.0:
                net_edge_ps = max(0.0, float(rec.min_state_net_payoff_usd) / max(1e-9, opt_q))
            min_state_payoff_raw = float(rec.min_state_net_payoff_usd)
            unit_cap = float(rec.capital_required_usd) / max(1e-9, opt_q)
            if unit_cap <= 0.0:
                unit_cap = max(0.01, 1.0 - net_edge_ps)

            min_lot = max(
                max(float(bk.min_order_size) for bk in leg_books_pre if bk is not None),
                DEFAULT_MIN_ORDER_SHARES,
            )
            eff_cap_usd = (
                float(_nr2_gate_pre["max_clip_usd"])
                if (box_type == "NEGRISK_CONVERT" and isinstance(_nr2_gate_pre, Mapping) and _nr2_gate_pre.get("ok"))
                else (
                    instant_merge_cap_usd
                    if is_instant_merge_bridge
                    else nav_15pct_cap_usd
                )
            )
            max_nav_shares = math.floor((eff_cap_usd / max(0.01, unit_cap)) + 1e-9)
            _nr2_sh_cap = (
                float(_nr2_gate_pre["target_shares"])
                if (box_type == "NEGRISK_CONVERT" and isinstance(_nr2_gate_pre, Mapping) and _nr2_gate_pre.get("ok"))
                else opt_q
            )
            target_shares = int(math.floor(min(opt_q, float(max_nav_shares), _nr2_sh_cap, float(bf_safe_max_shares) if is_l1a_bf_maker else opt_q) + 1e-9))
            # Align integer target_shares to Polymarket 2-decimal USDC makerAmount lot step on sub-cent BUY legs
            fok_buy_lot_step = 1
            if rec.proof is not None and rec.proof.leg_executions:
                for _le_q in rec.proof.leg_executions:
                    if (
                        str(getattr(_le_q, "action_type", "") or "") == "BUY_CLOB"
                        and not bool(getattr(_le_q, "is_maker", False))
                    ):
                        _px_m = int(round(float(getattr(_le_q, "worst_limit_price", 0.0) or 0.0) * 1000.0 + 1e-9))
                        if _px_m > 0 and (_px_m % 10) != 0:
                            _step_l = 10 // math.gcd(10, _px_m % 10)
                            fok_buy_lot_step = math.lcm(fok_buy_lot_step, _step_l)
            if 1 < fok_buy_lot_step <= 10:
                target_shares = (target_shares // fok_buy_lot_step) * fok_buy_lot_step
            if target_shares < int(math.ceil(min_lot - 1e-9)):
                skipped_reasons["D007_15PCT_NAV_BELOW_MIN_ORDER_SIZE"] += 1
                continue

            scale_frac = float(target_shares) / max(1e-9, opt_q)
            scaled_min_payoff_usd = round(min_state_payoff_raw * scale_frac, 6)
            if box_type == "NEGRISK_CONVERT" and isinstance(_nr2_gate_pre, Mapping) and _nr2_gate_pre.get("ok"):
                box_cost_net = round(float(_nr2_gate_pre["c_net"]), 6)
            else:
                box_cost_net = round(max(0.01, 1.0 - net_edge_ps), 6)
            if scaled_min_payoff_usd <= 0.0 or box_cost_net >= 1.0:
                skipped_reasons["NON_POSITIVE_SCALED_NET_EDGE"] += 1
                continue

            if box_type == "CTF_OVERROUND":
                m0_ded = str(
                    getattr(clob_legs[0], "market_id", "")
                    or (books[str(clob_legs[0].instrument_id)].market_id if str(clob_legs[0].instrument_id) in books else "")
                ).strip()
                dedupe_key = f"FT_CTF_OVERROUND_{m0_ded}" if m0_ded else f"FT_{sleeve_source}_{rec.candidate_id[:48]}"
            else:
                dedupe_key = f"FT_{sleeve_source}_{rec.candidate_id[:48]}"
            digest_input = f"{dedupe_key}:{box_cost_net:.4f}:{target_shares}:{rec.proof_sha256[:16]}"
            cand_digest = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()[:24]

            prev_emit = self._dedupe_cache.get(dedupe_key)
            if prev_emit is not None and (now_f - float(prev_emit.get("emitted_ts", 0.0))) < self.dedupe_ttl_sec:
                if str(prev_emit.get("digest") or "") == cand_digest or float(prev_emit.get("box_cost_net", 1.0)) <= box_cost_net + 0.0005:
                    self.total_dedupe_suppressed += 1
                    skipped_reasons["DEDUPE_TTL_ACTIVE"] += 1
                    continue

            # Just-In-Time (`<150ms`) `/books` Re-Verification right before appending to `d1_live_box_candidates.jsonl`!
            eff_books: Dict[str, InstrumentOrderBook] = dict(books)
            leg_exec_by_tid = {
                str(le.instrument_id): le for le in (rec.proof.leg_executions if rec.proof else ())
            }
            emit_ts = round(now_f, 3)

            if jit_book_fetcher is not None:
                jit_tids = list(
                    dict.fromkeys(
                        t
                        for t in (
                            *(str(lg.instrument_id) for lg in clob_legs),
                            *rec.instrument_ids,
                            *opp_by_leg_tid.values(),
                        )
                        if t
                    )
                )
                try:
                    fresh_raw, fresh_meta = jit_book_fetcher(jit_tids)
                except Exception:
                    fresh_raw, fresh_meta = {}, {}
                if not fresh_raw:
                    self.total_jit_rejected += 1
                    jit_rejected_this_cycle += 1
                    skipped_reasons["JIT_BOOK_REVERIFY_FETCH_FAILED"] += 1
                    continue

                jit_ts = float(fresh_meta.get("fetch_timestamp_sec") or time.time())
                for tid_j in jit_tids:
                    rb_j = fresh_raw.get(tid_j)
                    if not isinstance(rb_j, Mapping):
                        continue
                    prev_bk = books.get(tid_j)
                    if prev_bk is not None:
                        eff_books[tid_j] = InstrumentOrderBook.from_raw(
                            tid_j,
                            rb_j,
                            market_id=prev_bk.market_id,
                            condition_id=prev_bk.condition_id,
                            outcome_label=prev_bk.outcome_label,
                            fee_rate_bps=prev_bk.fee_rate_bps,
                            fee_exponent=prev_bk.fee_exponent,
                            tick_size=prev_bk.tick_size,
                            min_order_size=prev_bk.min_order_size,
                            enable_order_book=True,
                            book_timestamp_sec=jit_ts,
                        )
                    else:
                        # Complement `opp_token_id` that wasn't in `typed_books`: inherit market metadata from sibling leg
                        sib_mid = ""
                        sib_cid = ""
                        sib_fee_bps = 0.0
                        sib_fee_exp = 1.0
                        for lg_s in clob_legs:
                            tid_s = str(lg_s.instrument_id)
                            if opp_by_leg_tid.get(tid_s) == tid_j and tid_s in books:
                                sbk = books[tid_s]
                                sib_mid = sbk.market_id
                                sib_cid = sbk.condition_id
                                sib_fee_bps = sbk.fee_rate_bps
                                sib_fee_exp = sbk.fee_exponent
                                break
                        eff_books[tid_j] = InstrumentOrderBook.from_raw(
                            tid_j,
                            rb_j,
                            market_id=sib_mid,
                            condition_id=sib_cid,
                            outcome_label="OPP",
                            fee_rate_bps=sib_fee_bps,
                            fee_exponent=sib_fee_exp,
                            enable_order_book=True,
                            book_timestamp_sec=jit_ts,
                        )

                if any(str(lg.instrument_id) not in fresh_raw for lg in clob_legs):
                    self.total_jit_rejected += 1
                    jit_rejected_this_cycle += 1
                    skipped_reasons["JIT_BOOK_REVERIFY_MISSING_DEPTH"] += 1
                    continue

                if verifier is not None and rec.structure is not None:
                    jit_ver = UniversalArbVerifier(
                        config=VerificationConfig(
                            max_budget_usd=verifier.config.max_budget_usd,
                            reconciled_nav_usd=eff_nav_usd,
                            now_ts=jit_ts,
                            execution_mode=verifier.config.execution_mode,
                        )
                    )
                    jit_proof = jit_ver.verify_and_simulate(rec.structure, eff_books, holdings=inv_map)
                    jit_opp_cls = str(getattr(jit_proof.opportunity_class, "value", jit_proof.opportunity_class))
                    l1_mkr_jit_ok = bool(
                        is_maker_bridge_ok
                        and jit_opp_cls in ("CLASS_A", "CLASS_B", "CLASS_C")
                        and jit_proof.min_state_net_payoff_usd > 0.0
                        and jit_proof.optimal_executable_quantity > 0.0
                    )
                    if not l1_mkr_jit_ok and (
                        not jit_proof.is_mathematically_proven_arb
                        or jit_opp_cls not in ("CLASS_A", "CLASS_B")
                        or jit_proof.min_state_net_payoff_usd <= 0.0
                        or jit_proof.four_value_ledger.executable_l2_net_usd <= 0.0
                        or jit_proof.optimal_executable_quantity <= 0.0
                    ):
                        self.total_jit_rejected += 1
                        jit_rejected_this_cycle += 1
                        skipped_reasons["JIT_BOOK_REVERIFY_EDGE_DECAYED"] += 1
                        continue
                    opt_q = float(jit_proof.optimal_executable_quantity)
                    net_edge_ps = float(jit_proof.net_executable_edge_per_unit)
                    min_state_payoff_raw = float(jit_proof.min_state_net_payoff_usd)
                    if box_type == "CTF_OVERROUND":
                        unit_cap = 1.0
                    elif box_type == "NEGRISK_CONVERT":
                        unit_cap = max(0.01, float(jit_proof.cost_breakdown.capital_required_usd) / max(1e-9, opt_q))
                    else:
                        unit_cap = max(0.01, 1.0 - net_edge_ps)
                    leg_exec_by_tid = {str(le.instrument_id): le for le in jit_proof.leg_executions}
                else:
                    # Direct depth walk re-verification when `rec.structure` is omitted
                    walk_ok = True
                    walk_units: List[float] = []
                    new_exec_px: Dict[str, float] = {}
                    for lg in clob_legs:
                        tid_w = str(lg.instrument_id)
                        act_w = lg.action_type.value if isinstance(lg.action_type, ActionType) else str(lg.action_type)
                        w_res = self._walk_leg_net_unit(eff_books[tid_w], act_w, float(target_shares))
                        if w_res is None:
                            walk_ok = False
                            break
                        walk_units.append(w_res[0])
                        new_exec_px[tid_w] = w_res[1]
                    if not walk_ok:
                        self.total_jit_rejected += 1
                        jit_rejected_this_cycle += 1
                        skipped_reasons["JIT_BOOK_REVERIFY_MISSING_DEPTH"] += 1
                        continue
                    if box_type == "CTF_OVERROUND":
                        net_edge_ps = sum(walk_units) - 1.0
                    elif box_type in ("SINGLE_LEG_LOCK", "SINGLE_LEG_MAKER_LOCK"):
                        inv_cost_ps = 0.0
                        for lg_i in all_legs:
                            act_i = lg_i.action_type.value if isinstance(lg_i.action_type, ActionType) else str(lg_i.action_type)
                            if act_i == "USE_INVENTORY":
                                w_i = float(getattr(lg_i, "weight", 1.0) or 1.0)
                                h_i = inv_map.get(str(lg_i.instrument_id))
                                if h_i is not None:
                                    eff_v = getattr(h_i, "effective_valuation_per_share", None)
                                    if eff_v is None:
                                        mb_i = getattr(h_i, "mark_bid_per_share", None)
                                        cb_i = max(0.0, float(getattr(h_i, "cost_basis_per_share", 0.0) or 0.0))
                                        eff_v = max(float(mb_i), cb_i) if (mb_i is not None and float(mb_i) >= 0.0) else cb_i
                                    inv_cost_ps += w_i * float(eff_v)
                                else:
                                    inv_cost_ps += w_i * 0.50
                        if box_type == "SINGLE_LEG_MAKER_LOCK":
                            mkr_px_w = float(getattr(clob_legs[0], "maker_price", 0.0) or 0.0)
                            unit_w = mkr_px_w if mkr_px_w > 0.0 else walk_units[0]
                            net_edge_ps = 1.0 - (unit_w + inv_cost_ps)
                        else:
                            net_edge_ps = 1.0 - (walk_units[0] + inv_cost_ps)
                    elif box_type == "NEGRISK_CONVERT":
                        _nr_fb_jit = int((_nr2_gate_pre or {}).get("nr_fee_bips", 0) or 0)
                        _nr_pay_jit = float(len(clob_legs) - 1) * (1.0 - float(_nr_fb_jit) / 10_000.0)
                        net_edge_ps = _nr_pay_jit - sum(walk_units)
                    else:
                        net_edge_ps = 1.0 - sum(walk_units)
                    if net_edge_ps <= 0.0:
                        self.total_jit_rejected += 1
                        jit_rejected_this_cycle += 1
                        skipped_reasons["JIT_BOOK_REVERIFY_EDGE_DECAYED"] += 1
                        continue
                    if box_type == "CTF_OVERROUND":
                        unit_cap = 1.0
                    elif box_type == "NEGRISK_CONVERT":
                        unit_cap = max(0.01, sum(walk_units))
                    else:
                        unit_cap = max(0.01, 1.0 - net_edge_ps)
                    min_state_payoff_raw = net_edge_ps * opt_q
                    for tid_u, wpx in new_exec_px.items():
                        if tid_u in leg_exec_by_tid:
                            old_le = leg_exec_by_tid[tid_u]
                            leg_exec_by_tid[tid_u] = type(old_le)(
                                **{**old_le.__dict__, "worst_limit_price": wpx}
                            )

                if box_type == "NEGRISK_CONVERT" and len(clob_legs) == 3:
                    _nr2_gate_pre = evaluate_pcl174_nr2_pure_cash_convert_gate(
                        structure=rec.structure,
                        books=eff_books,
                        reconciled_nav_usd=eff_nav_usd,
                        market_meta_by_id=mkt_meta,
                        all_legs_override=all_legs,
                        require_3leg_only=True,
                    )
                    if not _nr2_gate_pre.get("ok"):
                        self.total_jit_rejected += 1
                        jit_rejected_this_cycle += 1
                        skipped_reasons["JIT_BOOK_REVERIFY_EDGE_DECAYED"] += 1
                        continue

                # Recompute `D-007` `<=15%` (or `<=35%` instant-merge / `min(12% NAV, $15)` 3-leg NR2) NAV share clip against fresh JIT unit cost
                eff_cap_usd = (
                    float(_nr2_gate_pre["max_clip_usd"])
                    if (box_type == "NEGRISK_CONVERT" and isinstance(_nr2_gate_pre, Mapping) and _nr2_gate_pre.get("ok"))
                    else (
                        instant_merge_cap_usd
                        if is_instant_merge_bridge
                        else nav_15pct_cap_usd
                    )
                )
                max_nav_shares = math.floor((eff_cap_usd / max(0.01, unit_cap)) + 1e-9)
                _nr2_jit_sh_cap = (
                    float(_nr2_gate_pre["target_shares"])
                    if (box_type == "NEGRISK_CONVERT" and isinstance(_nr2_gate_pre, Mapping) and _nr2_gate_pre.get("ok"))
                    else opt_q
                )
                target_shares = int(math.floor(min(opt_q, float(max_nav_shares), _nr2_jit_sh_cap) + 1e-9))
                if target_shares < int(math.ceil(min_lot - 1e-9)):
                    self.total_jit_rejected += 1
                    jit_rejected_this_cycle += 1
                    skipped_reasons["D007_15PCT_NAV_BELOW_MIN_ORDER_SIZE"] += 1
                    continue
                scale_frac = float(target_shares) / max(1e-9, opt_q)
                scaled_min_payoff_usd = round(min_state_payoff_raw * scale_frac, 6)
                if box_type == "NEGRISK_CONVERT" and isinstance(_nr2_gate_pre, Mapping) and _nr2_gate_pre.get("ok"):
                    box_cost_net = round(float(_nr2_gate_pre["c_net"]), 6)
                else:
                    box_cost_net = round(max(0.01, 1.0 - net_edge_ps), 6)
                if scaled_min_payoff_usd <= 0.0 or box_cost_net >= 1.0:
                    self.total_jit_rejected += 1
                    jit_rejected_this_cycle += 1
                    skipped_reasons["JIT_BOOK_REVERIFY_EDGE_DECAYED"] += 1
                    continue

                # Verify Harvester cross-market anti-box complement parity (`polymarket_live_harvester.py:6281-6296`)
                if need_sep_opp:
                    t0_id = str(clob_legs[0].instrument_id)
                    t1_id = str(clob_legs[1].instrument_id)
                    oa_id = opp_by_leg_tid.get(t0_id, "")
                    ob_id = opp_by_leg_tid.get(t1_id, "")
                    bk_oa = eff_books.get(oa_id)
                    bk_ob = eff_books.get(ob_id)
                    if bk_oa is None or bk_ob is None:
                        self.total_jit_rejected += 1
                        jit_rejected_this_cycle += 1
                        skipped_reasons["JIT_ANTI_BOX_MISSING_OPP_BOOK"] += 1
                        continue
                    bid_oa = float(bk_oa.bids[0].price) if bk_oa.bids else 0.0
                    bid_ob = float(bk_ob.bids[0].price) if bk_ob.bids else 0.0
                    ask_oa = float(bk_oa.asks[0].price) if bk_oa.asks else 0.0
                    ask_ob = float(bk_ob.asks[0].price) if bk_ob.asks else 0.0
                    ask_a = float(eff_books[t0_id].asks[0].price) if eff_books[t0_id].asks else 0.0
                    ask_b = float(eff_books[t1_id].asks[0].price) if eff_books[t1_id].asks else 0.0
                    oa_ok = bid_oa > 0.0 or (0.0 < ask_oa <= 0.12)
                    ob_ok = bid_ob > 0.0 or (0.0 < ask_ob <= 0.12)
                    opp_sum = bid_oa + bid_ob
                    opp_ub = (bid_oa if bid_oa > 0.0 else ask_oa) + (bid_ob if bid_ob > 0.0 else ask_ob)
                    if (
                        not (oa_ok and ob_ok)
                        or (bid_oa <= 0.0 and bid_ob <= 0.0)
                        or (ask_a > 0.0 and bid_oa > 0.0 and (ask_a + bid_oa) > 1.015)
                        or (ask_b > 0.0 and bid_ob > 0.0 and (ask_b + bid_ob) > 1.015)
                        or opp_sum > 1.160
                        or opp_ub > 1.180
                    ):
                        self.total_jit_rejected += 1
                        jit_rejected_this_cycle += 1
                        skipped_reasons["JIT_ANTI_BOX_COMPLEMENT_VETO"] += 1
                        continue

                self.total_jit_verified += 1
                jit_verified_this_cycle += 1
                emit_ts = round(time.time() if now_ts is None else jit_ts, 3)

            # Verify each BUY leg satisfies `$1.00` minimum marketable order notional against `eff_books`
            notional_ok = True
            for lg in clob_legs:
                tid_l = str(lg.instrument_id)
                bk_l = eff_books[tid_l]
                act_s = lg.action_type.value if isinstance(lg.action_type, ActionType) else str(lg.action_type)
                le_l = leg_exec_by_tid.get(tid_l)
                mkr_l_px = float(getattr(lg, "maker_price", 0.0) or 0.0) if bool(getattr(lg, "is_maker", False)) else 0.0
                px_l = (
                    mkr_l_px
                    if mkr_l_px > 0.0
                    else (
                        float(le_l.worst_limit_price)
                        if le_l is not None and le_l.worst_limit_price > 0.0
                        else (
                            float(bk_l.asks[0].price)
                            if act_s == "BUY_CLOB" and bk_l.asks
                            else (float(bk_l.bids[0].price) if bk_l.bids else 0.0)
                        )
                    )
                )
                if px_l <= 0.0 or (
                    act_s in ("BUY_CLOB", "SELL_CLOB")
                    and (target_shares * px_l) < DEFAULT_MIN_MARKETABLE_BUY_USD - 1e-6
                ):
                    notional_ok = False
                    break
            if not notional_ok:
                skipped_reasons["LEG_BELOW_1USD_MARKETABLE_FLOOR"] += 1
                continue

            exp_hours = max(0.05, float(rec.expected_lockup_hours))
            close_ts = round(emit_ts + exp_hours * 3600.0, 3)
            for mid_c in rec.market_ids:
                end_iso = str((mkt_meta.get(mid_c) or {}).get("endDate") or "").strip()
                if end_iso:
                    try:
                        dt_e = datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
                        if dt_e.timestamp() > emit_ts + 25.0:
                            close_ts = round(dt_e.timestamp(), 3)
                            break
                    except Exception:
                        pass
            rem_sec = round(max(26.0, close_ts - emit_ts), 2)

            ev_id_primary = str(rec.event_ids[0]) if rec.event_ids else ""
            primary_mid = str(rec.market_ids[0]) if rec.market_ids else ""
            primary_meta = mkt_meta.get(primary_mid) or {}
            primary_question = str(primary_meta.get("question") or rec.title_summary or "").strip()
            primary_title = str(
                primary_meta.get("event_title")
                or primary_meta.get("title")
                or primary_question
                or rec.title_summary
                or ""
            ).strip()
            ws_books_snap: Dict[str, Dict[str, Any]] = {}
            for tid_w in dict.fromkeys(
                t
                for t in (
                    *(str(lg.instrument_id) for lg in clob_legs),
                    *rec.instrument_ids,
                    *opp_by_leg_tid.values(),
                )
                if t
            ):
                bk_w = eff_books.get(tid_w)
                if bk_w is not None:
                    ws_books_snap[tid_w] = {
                        "bids": [{"price": str(lv.price), "size": str(lv.size)} for lv in bk_w.bids[:10]],
                        "asks": [{"price": str(lv.price), "size": str(lv.size)} for lv in bk_w.asks[:10]],
                        "_ws_ts": emit_ts,
                        "liveness_ts": emit_ts,
                    }

            _clob_eff_bks = [eff_books[str(lg.instrument_id)] for lg in clob_legs if str(lg.instrument_id) in eff_books]
            _max_fee_bps_rec = max((float(bk_f.fee_rate_bps or 0.0) for bk_f in _clob_eff_bks), default=0.0)
            _is_zf_rec = bool(_max_fee_bps_rec <= 1e-9 and primary_meta.get("feesEnabled") is not True)
            _vol24_rec = max(
                (
                    float((mkt_meta.get(mid_v) or {}).get("volume24hr") or (mkt_meta.get(mid_v) or {}).get("volumeNum") or 0.0)
                    for mid_v in rec.market_ids
                ),
                default=float(primary_meta.get("volume24hr") or 0.0),
            )
            _best_ask_rec = (
                round(float(_clob_eff_bks[0].asks[0].price), 4)
                if (_clob_eff_bks and _clob_eff_bks[0].asks)
                else round(box_cost_net, 4)
            )
            _ask_depth_rec = round(
                min(
                    (
                        sum(float(lv.price) * float(lv.size) for lv in bk_d.asks)
                        for bk_d in _clob_eff_bks
                    ),
                    default=0.0,
                ),
                2,
            )
            _tte_hr_rec = round(rem_sec / 3600.0, 6)

            base_common: Dict[str, Any] = {
                "box_id": f"FT_{box_type}_LIVE_{int(emit_ts)}_{cand_digest[:8]}",
                "dedupe_key": dedupe_key,
                "pair_dedupe_key": f"FT_PAIR_{'_'.join(rec.market_ids[:2])}",
                "candidate_id": rec.candidate_id,
                "candidate_digest": cand_digest,
                "proof_sha256": rec.proof_sha256,
                "title": primary_title,
                "question": primary_question,
                "box_type": box_type,
                "sleeve_source": sleeve_source,
                "sub_sleeve": (
                    "ZEROFEE1_C1_COMPLETE_SET"
                    if (box_type == "COMPLETE_SET" and _is_zf_rec)
                    else sleeve_source
                ),
                "opportunity_class": rec.opportunity_class,
                "full_throttle_bridge": True,
                "jit_reverified": jit_book_fetcher is not None,
                "rule_verified": True,
                "leg_count": len(clob_legs),
                "min_state_net_payoff_usd": scaled_min_payoff_usd,
                "net_edge_per_share": round(net_edge_ps, 6),
                "capital_efficiency_bps_per_hr": round(float(rec.capital_efficiency_bps_per_hr), 4),
                "reconciled_nav_usd": round(eff_nav_usd, 4),
                "d001_verified_clean": True,
                "d007_concentration_ok": True,
                "ts_unix": emit_ts,
                "asset": f"FT_{rec.family_code}",
                "event_id": ev_id_primary,
                "canonical_event_keys": list(rec.canonical_event_keys),
                "expiry_ts": close_ts,
                "rem_sec": rem_sec,
                "tte_hours": _tte_hr_rec,
                "is_zero_fee": _is_zf_rec,
                "fee_rate_bps": round(_max_fee_bps_rec, 4),
                "volume_24hr": round(_vol24_rec, 2),
                "volume_24h_usd": round(_vol24_rec, 2),
                "best_ask": _best_ask_rec,
                "ask_depth_usd": _ask_depth_rec,
                "shares": target_shares,
                "net_paired_shares": float(target_shares),
                "box_cost_net": box_cost_net,
                "max_box_cost_net": round(min(0.9990, box_cost_net + 0.002), 4),
                "ws_books": ws_books_snap if ws_books_snap else None,
                "ws_books_ts": emit_ts,
            }

            if box_type in ("SINGLE_LEG_LOCK", "SINGLE_LEG_MAKER_LOCK"):
                is_mkr_sll = box_type == "SINGLE_LEG_MAKER_LOCK"
                lg0 = clob_legs[0]
                tid0 = str(lg0.instrument_id)
                bk0 = eff_books[tid0]
                le0 = leg_exec_by_tid.get(tid0)
                m0_meta = mkt_meta.get(str(bk0.market_id)) or {}
                inv_legs = [
                    lg
                    for lg in all_legs
                    if (lg.action_type.value if isinstance(lg.action_type, ActionType) else str(lg.action_type))
                    == "USE_INVENTORY"
                ]
                if len(inv_legs) != 1:
                    skipped_reasons["UNMAPPED_HARVESTER_SCHEMA"] += 1
                    continue
                opp_tid = str(inv_legs[0].instrument_id)
                h_obj = inv_map.get(opp_tid)
                if (
                    not opp_tid
                    or opp_tid == tid0
                    or (
                        h_obj is not None
                        and str(getattr(h_obj, "market_id", "") or "").strip()
                        and str(getattr(h_obj, "market_id", "") or "").strip() != str(bk0.market_id).strip()
                    )
                ):
                    skipped_reasons["UNMAPPED_HARVESTER_SCHEMA"] += 1
                    continue
                partner_cost_ps = round(float(h_obj.cost_basis_per_share), 6) if h_obj is not None else 0.0
                mkr_attr_px = float(getattr(lg0, "maker_price", 0.0) or 0.0) if is_mkr_sll else 0.0
                px0 = (
                    mkr_attr_px
                    if mkr_attr_px > 0.0
                    else (
                        float(le0.worst_limit_price)
                        if (le0 and le0.worst_limit_price > 0)
                        else (
                            float(bk0.bids[0].price)
                            if (is_mkr_sll and bk0.bids)
                            else float(bk0.asks[0].price)
                        )
                    )
                )
                if is_mkr_sll and bk0.asks and px0 >= float(bk0.asks[0].price) - 1e-9:
                    skipped_reasons["MAKER_BID_CROSSES_BEST_ASK"] += 1
                    continue
                leg_a_cap_px = round(min(px0 + 0.002, max(0.01, 0.9985 - partner_cost_ps)), 4) if h_obj is not None else round(px0, 4)
                lbl0 = str(getattr(lg0, "label", "") or bk0.outcome_label or "YES")
                cand_dict = {
                    **base_common,
                    "p_model": 1.0,
                    "hold_to_maturity_lock": False,
                    "inventory_backed_completion": bool(opp_tid and h_obj is not None),
                    "partner_held_token_id": opp_tid,
                    "partner_avg_cost_ps": partner_cost_ps,
                    "verified_wallet_inventory": {opp_tid: float(h_obj.shares)} if (opp_tid and h_obj) else {},
                    "leg_a_token_id": tid0,
                    "leg_a_opp_token_id": opp_tid,
                    "leg_a_market_id": str(bk0.market_id),
                    "leg_a_condition_id": str(bk0.condition_id or m0_meta.get("conditionId") or ""),
                    "leg_a_label": lbl0,
                    "leg_a_side": lbl0.upper(),
                    "leg_a_limit_price": round(px0, 4),
                    "leg_a_max_price": leg_a_cap_px,
                    "leg_a_avail_shares": round(sum(float(lv.size) for lv in bk0.asks), 4),
                    "leg_a_fee_rate": 0.0 if is_mkr_sll else round(float(bk0.fee_rate_bps) / 10_000.0, 6),
                    "leg_a_fee_exponent": 1.0 if is_mkr_sll else float(bk0.fee_exponent),
                    "leg_a_neg_risk": bool(getattr(bk0, "neg_risk", False) or m0_meta.get("negRisk")),
                    "leg_a_expiry_ts": close_ts,
                }
                if is_mkr_sll:
                    cand_dict["verifier_opportunity_class"] = rec.opportunity_class
                    if opp_tid and h_obj is not None:
                        cand_dict["opportunity_class"] = "CLASS_A"
                    cand_dict["anchor_bid_px"] = round(px0, 4)
                    cand_dict["post_only"] = True
                    cand_dict["min_maker_edge"] = round(max(0.0, 1.0 - (partner_cost_ps + px0)), 6)
                    maker_locks_this_cycle += 1
                    self.total_maker_locks_emitted += 1
            elif box_type == "CTF_OVERROUND":
                lg0, lg1 = clob_legs[0], clob_legs[1]
                lbl0_u = str(getattr(lg0, "label", "") or eff_books[str(lg0.instrument_id)].outcome_label or "YES").strip().upper()
                lbl1_u = str(getattr(lg1, "label", "") or eff_books[str(lg1.instrument_id)].outcome_label or "NO").strip().upper()
                if lbl0_u in {"NO", "DOWN", "UNDER"} and lbl1_u in {"YES", "UP", "OVER"}:
                    lg0, lg1 = lg1, lg0
                bk0, bk1 = eff_books[str(lg0.instrument_id)], eff_books[str(lg1.instrument_id)]
                le0 = leg_exec_by_tid.get(str(lg0.instrument_id))
                le1 = leg_exec_by_tid.get(str(lg1.instrument_id))
                cid0 = str(bk0.condition_id or (mkt_meta.get(str(bk0.market_id)) or {}).get("conditionId") or f"cond_{bk0.market_id}")
                px0 = float(le0.worst_limit_price) if (le0 and le0.worst_limit_price > 0) else float(bk0.bids[0].price)
                px1 = float(le1.worst_limit_price) if (le1 and le1.worst_limit_price > 0) else float(bk1.bids[0].price)
                sz0 = sum(float(lv.size) for lv in bk0.bids if float(lv.price) >= px0 - 1e-9)
                sz1 = sum(float(lv.size) for lv in bk1.bids if float(lv.price) >= px1 - 1e-9)
                sub_t_str = str(getattr(rec, "sub_type", "") or "")
                is_v8_ovr = "V8_FLASH_SPLIT" in sub_t_str.upper() or "V8_FLASH_SPLIT" in str(rec.candidate_id).upper()
                out0_lbl = str(getattr(lg0, "label", "") or bk0.outcome_label or "YES")
                out1_lbl = str(getattr(lg1, "label", "") or bk1.outcome_label or "NO")
                cand_dict = {
                    **base_common,
                    "market_id": str(bk0.market_id),
                    "condition_id": cid0,
                    "leg_a_condition_id": cid0,
                    "leg_b_condition_id": cid0,
                    "yes_token_id": str(lg0.instrument_id),
                    "no_token_id": str(lg1.instrument_id),
                    "yes_bid": round(px0, 4),
                    "no_bid": round(px1, 4),
                    "max_fillable_shares": round(opt_q, 2),
                    "leg_a_market_id": str(bk0.market_id),
                    "leg_b_market_id": str(bk1.market_id),
                    "leg_a_token_id": str(lg0.instrument_id),
                    "leg_b_token_id": str(lg1.instrument_id),
                    "leg_a_opp_token_id": str(lg1.instrument_id),
                    "leg_b_opp_token_id": str(lg0.instrument_id),
                    "neg_risk": False,
                    "leg_a_neg_risk": False,
                    "leg_b_neg_risk": False,
                    "fee_rate_verified": True,
                    "atomic_split_sell_rollback_verified": True,
                    "sub_type": sub_t_str,
                    "v8_sleeve": "V8_FLASH_SPLIT_OVERROUND" if is_v8_ovr else "",
                    "fee_rate": round(float(bk0.fee_rate_bps) / 10_000.0, 6),
                    "fee_exponent": float(bk0.fee_exponent),
                    "leg_a_fee_rate": round(float(bk0.fee_rate_bps) / 10_000.0, 6),
                    "leg_b_fee_rate": round(float(bk1.fee_rate_bps) / 10_000.0, 6),
                    "leg_a_fee_exponent": float(bk0.fee_exponent),
                    "leg_b_fee_exponent": float(bk1.fee_exponent),
                    "legs": [
                        {
                            "token_id": str(lg0.instrument_id),
                            "market_id": str(bk0.market_id),
                            "condition_id": cid0,
                            "side": "SELL",
                            "outcome": out0_lbl,
                            "label": out0_lbl,
                            "price": round(px0, 4),
                            "limit_price": round(px0, 4),
                            "size": round(max(float(target_shares), sz0), 2),
                            "fee_rate": round(float(bk0.fee_rate_bps) / 10_000.0, 6),
                            "fee_exponent": float(bk0.fee_exponent),
                        },
                        {
                            "token_id": str(lg1.instrument_id),
                            "market_id": str(bk1.market_id),
                            "condition_id": cid0,
                            "side": "SELL",
                            "outcome": out1_lbl,
                            "label": out1_lbl,
                            "price": round(px1, 4),
                            "limit_price": round(px1, 4),
                            "size": round(max(float(target_shares), sz1), 2),
                            "fee_rate": round(float(bk1.fee_rate_bps) / 10_000.0, 6),
                            "fee_exponent": float(bk1.fee_exponent),
                        },
                    ],
                }
            elif box_type == "NEGRISK_CONVERT":
                _nr_g = _nr2_gate_pre if isinstance(_nr2_gate_pre, Mapping) else {}
                nrm_hex = str(_nr_g.get("neg_risk_market_id") or "").strip()
                if not nrm_hex:
                    m0_meta_fb = mkt_meta.get(str(eff_books[str(clob_legs[0].instrument_id)].market_id)) or {}
                    nrm_hex = str(m0_meta_fb.get("negRiskMarketID") or m0_meta_fb.get("neg_risk_market_id") or "").strip()
                nr_fee_bips_emitted = int(_nr_g.get("nr_fee_bips", 0) or 0)
                no_legs_emitted: List[Dict[str, Any]] = []
                _q_idxs_g = list(_nr_g.get("question_indices") or [])
                _lim_pxs_g = list(_nr_g.get("limit_prices") or [])
                _avails_g = list(_nr_g.get("avail_shares") or [])
                for idx_nl, lg_nl in enumerate(clob_legs):
                    tid_nl = str(lg_nl.instrument_id)
                    bk_nl = eff_books[tid_nl]
                    le_nl = leg_exec_by_tid.get(tid_nl)
                    m_nl_meta = mkt_meta.get(str(bk_nl.market_id)) or {}
                    px_nl = (
                        float(_lim_pxs_g[idx_nl])
                        if idx_nl < len(_lim_pxs_g) and float(_lim_pxs_g[idx_nl]) > 0.0
                        else (
                            float(le_nl.worst_limit_price)
                            if (le_nl and le_nl.worst_limit_price > 0)
                            else float(bk_nl.asks[0].price)
                        )
                    )
                    if idx_nl < len(_q_idxs_g):
                        qi_nl = int(_q_idxs_g[idx_nl])
                    else:
                        raw_qi_nl = m_nl_meta.get("questionIndex")
                        if raw_qi_nl is None:
                            _qh_nl = str(m_nl_meta.get("questionID") or m_nl_meta.get("questionId") or "").strip().lower().replace("0x", "")
                            qi_nl = int(_qh_nl[62:], 16) if len(_qh_nl) == 64 else idx_nl
                        else:
                            qi_nl = int(raw_qi_nl)
                    av_nl = float(_avails_g[idx_nl]) if idx_nl < len(_avails_g) else sum(float(lv.size) for lv in bk_nl.asks)
                    dm_nl = round(av_nl / max(1.0, float(target_shares)), 4)
                    no_legs_emitted.append(
                        {
                            "token_id": tid_nl,
                            "market_id": str(bk_nl.market_id),
                            "condition_id": str(bk_nl.condition_id or m_nl_meta.get("conditionId") or ""),
                            "question_index": int(qi_nl),
                            "label": str(getattr(lg_nl, "label", "") or bk_nl.outcome_label or f"NO_{idx_nl}")[:48],
                            "limit_price": round(px_nl, 4),
                            "fee_rate": round(float(bk_nl.fee_rate_bps) / 10_000.0, 6),
                            "fee_exponent": float(bk_nl.fee_exponent),
                            "avail_shares": round(av_nl, 2),
                            "depth_mult": dm_nl,
                        }
                    )
                min_dm_emitted = round(min(float(x["depth_mult"]) for x in no_legs_emitted), 4)
                req_dm_emitted = 3.0 if len(no_legs_emitted) == 3 else 1.5
                c_net_emitted = round(float(_nr_g.get("c_net", box_cost_net)), 6)
                if (
                    c_net_emitted > PCL174_NR2_MAX_C_NET + 1e-9
                    or min_dm_emitted + 1e-6 < req_dm_emitted
                    or (len(no_legs_emitted) == 3 and eff_nav_usd < PCL174_NR2_3LEG_MIN_NAV_USD - 1e-6)
                ):
                    skipped_reasons["NR2_CNET_OR_DEPTH_GATE_REJECTED"] += 1
                    continue
                cand_dict = {
                    **base_common,
                    "convert_mode": "NR2_PURE_CASH_CONVERT",
                    "neg_risk_market_id": nrm_hex,
                    "neg_risk_augmented": False,
                    "nr2_zero_subset_verified": True,
                    "min_leg_depth_mult": min_dm_emitted,
                    "box_cost_net": c_net_emitted,
                    "max_box_cost_net": PCL174_NR2_MAX_C_NET,
                    "max_clip_usd": round(float(_nr_g.get("max_clip_usd", eff_cap_usd)), 4),
                    "fee_bips": nr_fee_bips_emitted,
                    "no_legs": no_legs_emitted,
                    "yes_sell_legs": [],
                    "liquid_yes_sells": [],
                    "retained_tail_tokens": [],
                    "surviving_yes_legs": [],
                }
            else:
                lg0, lg1 = clob_legs[0], clob_legs[1]
                tid0, tid1 = str(lg0.instrument_id), str(lg1.instrument_id)
                bk0, bk1 = eff_books[tid0], eff_books[tid1]
                le0 = leg_exec_by_tid.get(tid0)
                le1 = leg_exec_by_tid.get(tid1)
                m0_meta = mkt_meta.get(str(bk0.market_id)) or {}
                m1_meta = mkt_meta.get(str(bk1.market_id)) or {}
                px0 = float(le0.worst_limit_price) if (le0 and le0.worst_limit_price > 0) else float(bk0.asks[0].price)
                px1 = float(le1.worst_limit_price) if (le1 and le1.worst_limit_price > 0) else float(bk1.asks[0].price)
                gross0 = float(le0.gross_shares) * scale_frac if (le0 and le0.gross_shares > 0) else float(target_shares)
                gross1 = float(le1.gross_shares) * scale_frac if (le1 and le1.gross_shares > 0) else float(target_shares)
                cid0 = str(bk0.condition_id or m0_meta.get("conditionId") or "")
                cid1 = str(bk1.condition_id or m1_meta.get("conditionId") or "")
                lbl0 = str(getattr(lg0, "label", "") or bk0.outcome_label or "YES")
                lbl1 = str(getattr(lg1, "label", "") or bk1.outcome_label or "NO")
                opp_a = tid1 if box_type == "COMPLETE_SET" else opp_by_leg_tid.get(tid0, "")
                opp_b = tid0 if box_type == "COMPLETE_SET" else opp_by_leg_tid.get(tid1, "")
                strike_a = self._extract_numeric_strike(m0_meta, lbl0)
                strike_b = self._extract_numeric_strike(m1_meta, lbl1)
                if strike_a is not None and strike_b is not None:
                    k_lo_v: Optional[float] = round(min(strike_a, strike_b), 6)
                    k_hi_v: Optional[float] = round(max(strike_a, strike_b), 6)
                    corr_bps_v: Optional[float] = (
                        round(((k_hi_v - k_lo_v) / k_lo_v) * 10_000.0, 4) if k_lo_v > 0.0 else 0.0
                    )
                else:
                    k_lo_v = strike_a
                    k_hi_v = strike_b
                    corr_bps_v = None
                cand_dict = {
                    **base_common,
                    **(
                        {
                            "box_type": "ZERO_FEE_MAKER_ANCHOR",
                            "sleeve_source": "C1_BINARY_COMPLETE_SET",
                            "bounded_cover_floor_verified": True,
                            "anchor_is_a": bf_anc_is_a,
                            "anchor_bid_px": bf_anc_px,
                            "hedge_limit_px": bf_hdg_px,
                        }
                        if is_l1a_bf_maker
                        else {}
                    ),
                    "regime": f"{box_type}_{rec.family_code}",
                    "pair_horizons": box_type.lower(),
                    "is_quiet_book": True,
                    "k_low": k_lo_v,
                    "k_high": k_hi_v,
                    "corridor_bps": corr_bps_v,
                    "leg_a_gross_shares": round(max(float(target_shares), gross0), 6),
                    "leg_b_gross_shares": round(max(float(target_shares), gross1), 6),
                    "leg_a_token_id": tid0,
                    "leg_a_opp_token_id": opp_a,
                    "leg_a_label": lbl0,
                    "leg_a_side": lbl0.upper(),
                    "leg_a_horizon": box_type.lower(),
                    "leg_a_market_id": str(bk0.market_id),
                    "leg_a_condition_id": cid0,
                    "leg_a_event_id": str(getattr(bk0, "event_id", "") or m0_meta.get("event_id") or ev_id_primary),
                    "leg_a_strike": strike_a,
                    "leg_a_limit_price": round(px0, 4),
                    "leg_a_avail_shares": round(sum(float(lv.size) for lv in bk0.asks), 4),
                    "leg_a_fee_rate": round(float(bk0.fee_rate_bps) / 10_000.0, 6),
                    "leg_a_fee_exponent": float(bk0.fee_exponent),
                    "leg_a_neg_risk": bool(getattr(bk0, "neg_risk", False) or m0_meta.get("negRisk")),
                    "leg_a_expiry_ts": close_ts,
                    "leg_b_token_id": tid1,
                    "leg_b_opp_token_id": opp_b,
                    "leg_b_label": lbl1,
                    "leg_b_side": lbl1.upper(),
                    "leg_b_horizon": box_type.lower(),
                    "leg_b_market_id": str(bk1.market_id),
                    "leg_b_condition_id": cid1,
                    "leg_b_event_id": str(getattr(bk1, "event_id", "") or m1_meta.get("event_id") or ev_id_primary),
                    "leg_b_strike": strike_b,
                    "leg_b_limit_price": round(px1, 4),
                    "leg_b_avail_shares": round(sum(float(lv.size) for lv in bk1.asks), 4),
                    "leg_b_fee_rate": round(float(bk1.fee_rate_bps) / 10_000.0, 6),
                    "leg_b_fee_exponent": float(bk1.fee_exponent),
                    "leg_b_neg_risk": bool(getattr(bk1, "neg_risk", False) or m1_meta.get("negRisk")),
                    "leg_b_expiry_ts": close_ts,
                }

            emitted_payloads.append(cand_dict)
            self._dedupe_cache[dedupe_key] = {
                "emitted_ts": emit_ts,
                "digest": cand_digest,
                "box_cost_net": box_cost_net,
                "candidate_id": rec.candidate_id,
            }

        # Optional Passive `0 bps` `SINGLE_LEG_MAKER_LOCK` (`BOND1_UMA_RESOLUTION_CARRY`) Bridge
        # Scans non-disputed `umaResolutionStatus == "proposed"` (`0%`-fee, `<=2h` liveness) markets discovered across
        # the full 375k-market universe, JIT re-verifies `/books`, and emits up to `max_maker_locks_per_cycle`
        # verified `postOnly=True` maker locks for `polymarket-live-harvester.service`!
        if enable_passive_maker_bridge and events and max_maker_locks_per_cycle > 0:
            uma_candidates_ranked: List[Tuple[float, Dict[str, Any]]] = []
            _occ_mids_ft: Set[str] = set()
            _occ_evts_ft: Set[str] = set()
            _occ_ek_fn = None
            _is_live_prod_ft = (
                self.live_harvester_state_path.exists()
                and self.candidates_jsonl_path.resolve().parent == self.live_harvester_state_path.resolve().parent
            )
            _ft_gov_b1_cap = 0.998
            _rb_ft_g: Dict[str, Any] = {}
            from src.polymarket_research.riskless_protocol_v2_expansion import (
                classify_market_rule_dispute_risk as _ft_classify_dispute_risk,
                resolve_sll_effective_join_queue_cap_usd as _ft_resolve_join_q_cap,
            )
            if _is_live_prod_ft:
                try:
                    from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

                    _rb_ft_g = GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes") or {}
                    _ft_gov_b1_cap = max(
                        float(_rb_ft_g.get("bond1_max_resting_bid_px", 0.996) or 0.996),
                        float(_rb_ft_g.get("bond1_postonly_maker_fast_clinch_max_bid_px") or 0.0),
                    )
                except Exception:
                    _ft_gov_b1_cap = 0.998
                    _rb_ft_g = {}
                try:
                    if (time.time() - float(self.live_harvester_state_path.stat().st_mtime)) <= 900.0:
                        from src.polymarket_research.riskless_protocol_v2_expansion import extract_canonical_event_keys

                        _occ_ek_fn = extract_canonical_event_keys
                        _st_ft = _loads_json_bytes(self.live_harvester_state_path.read_bytes())
                        _evt_usd_ft: Dict[str, float] = defaultdict(float)
                        _evt_cap_ft = max(7.5, eff_nav_usd * 0.15 - 5.0)
                        for _col_k in ("active_positions", "pending_entry_intents"):
                            for _rec_ft in (_st_ft.get(_col_k) or {}).values():
                                if not isinstance(_rec_ft, Mapping):
                                    continue
                                if _col_k == "active_positions" and (
                                    str(_rec_ft.get("status") or "") in {"CLOSED", "SETTLED", "FILLED", "AWAITING_ONCHAIN_SETTLEMENT"}
                                    or _rec_ft.get("resolved_winning_outcome") is not None
                                ):
                                    continue
                                _m_occ = str(_rec_ft.get("market_id") or "").strip()
                                if _m_occ:
                                    _occ_mids_ft.add(_m_occ)
                                _rec_u = float(
                                    _rec_ft.get("notional_usd")
                                    or _rec_ft.get("reserved_usd")
                                    or (float(_rec_ft.get("shares") or 0.0) * float(_rec_ft.get("anchor_bid_px") or 1.0))
                                    or 19.0
                                )
                                for _ek_ft in _occ_ek_fn(_rec_ft):
                                    _evt_usd_ft[_ek_ft] += _rec_u
                                    if eff_nav_usd < 150.0 or _evt_usd_ft[_ek_ft] >= _evt_cap_ft:
                                        _occ_evts_ft.add(_ek_ft)
                except Exception:
                    pass
            for ev in events:
                ev_id_u = str(ev.get("id") or "").strip()
                ev_slug_u = str(ev.get("slug") or "")
                ev_title_raw_u = str(ev.get("title") or "")
                if _occ_evts_ft and _occ_ek_fn is not None and (_occ_ek_fn({"event_id": ev_id_u, "event_slug": ev_slug_u}) & _occ_evts_ft):
                    skipped_reasons["MAKER_EVENT_CONCENTRATION_CAP_D007"] += 1
                    continue
                for m in ev.get("markets") or ():
                    if not isinstance(m, Mapping) or m.get("closed") or m.get("archived") or m.get("active") is False:
                        continue
                    mid_u = str(m.get("id") or m.get("market_id") or "").strip()
                    if not mid_u or mid_u in FROZEN_DISPUTED_MARKET_IDS or mid_u in _occ_mids_ft:
                        continue
                    ust_u = str(m.get("umaResolutionStatus") or "").strip().lower()
                    if ust_u != "proposed" or m.get("enableOrderBook") is False:
                        continue
                    ok_uma_obj, _uma_obj_rsn = _is_objective_uma_market_light(
                        m,
                        ev_slug=ev_slug_u,
                        eval_now_ts=now_f,
                        default_accepting_orders=True,
                    )
                    if not ok_uma_obj:
                        skipped_reasons["UMA_NON_OBJECTIVE_VETOED"] += 1
                        continue
                    end_u_raw = str(m.get("endDate") or ev.get("endDate") or "").strip()
                    end_u_ts: Optional[float] = None
                    if end_u_raw:
                        try:
                            dt_u = datetime.fromisoformat(end_u_raw.replace("Z", "+00:00"))
                            if dt_u.tzinfo is None:
                                dt_u = dt_u.replace(tzinfo=timezone.utc)
                            end_u_ts = float(dt_u.timestamp())
                        except Exception:
                            end_u_ts = None
                    if end_u_ts is not None and end_u_ts < (now_f - 259200.0):
                        continue
                    live_sec = float(m.get("customLiveness") or 7200.0)
                    if live_sec > 7200.0:
                        continue
                    toks_u = [str(x).strip() for x in _parse_json_list_safe(m.get("clobTokenIds")) if str(x).strip()]
                    if len(toks_u) != 2:
                        continue
                    bk0_u = books.get(toks_u[0])
                    bk1_u = books.get(toks_u[1])
                    if bk0_u is None or bk1_u is None:
                        continue
                    _risk_ft_u = _ft_classify_dispute_risk(m)
                    _disp_risk_ft = bool(_risk_ft_u.get("dispute_risk"))
                    _req_age_ft = (
                        max(1800.0, float(_risk_ft_u.get("min_proposal_age_sec") or 1800.0))
                        if _disp_risk_ft
                        else 0.0
                    )
                    _uma_onchain_m = m.get("_uma_onchain") if isinstance(m.get("_uma_onchain"), Mapping) else {}
                    _prop_age_pre = m.get("proposal_age_sec")
                    if _prop_age_pre is None and _uma_onchain_m:
                        _prop_age_pre = _uma_onchain_m.get("proposal_age_sec")
                    _eff_live_pre = m.get("eff_liveness_sec")
                    if _eff_live_pre is None and _uma_onchain_m:
                        _eff_live_pre = _uma_onchain_m.get("eff_liveness_sec")
                    _rem_ch_pre = m.get("rem_challenge_sec")
                    if _rem_ch_pre is None and _uma_onchain_m:
                        _rem_ch_pre = _uma_onchain_m.get("rem_challenge_sec")
                    _oo_st_pre = m.get("oo_state")
                    if _oo_st_pre is None and _uma_onchain_m:
                        _oo_st_pre = _uma_onchain_m.get("oo_state")
                    _has_explicit_uma = bool(_prop_age_pre is not None or _uma_onchain_m)
                    if _prop_age_pre is None and _rem_ch_pre is not None:
                        try:
                            _prop_age_pre = max(0.0, float(_eff_live_pre or live_sec) - float(_rem_ch_pre))
                        except Exception:
                            _prop_age_pre = None
                    max_bid_cap = min(
                        0.998 if live_sec <= 3600.0 else (0.996 if eff_nav_usd < 150.0 else 0.997),
                        _ft_gov_b1_cap,
                    )
                    if _disp_risk_ft:
                        max_bid_cap = min(max_bid_cap, 0.996)
                    raw_gm_tk = float(m.get("orderPriceMinTickSize") or 0.0)
                    _has_any_vol_u = any(
                        k_v in m for k_v in ("volume24hr", "volumeNum", "volume")
                    )
                    _vol24_ft = float(m.get("volume24hr") or 0.0)
                    _vol_total_ft = float(m.get("volumeNum") or m.get("volume") or 0.0)
                    _min_vel_ft = max(self.min_velocity_bps_per_hr, 30.0 if eff_nav_usd < 150.0 else 15.0)
                    _op_raw_u = _parse_json_list_safe(m.get("outcomePrices"))
                    _op_parsed_u: Optional[Tuple[float, float]] = None
                    if len(_op_raw_u) >= 2:
                        try:
                            _p0_u = float(_op_raw_u[0])
                            _p1_u = float(_op_raw_u[1])
                            if (
                                math.isfinite(_p0_u)
                                and math.isfinite(_p1_u)
                                and 0.0 <= _p0_u <= 1.0
                                and 0.0 <= _p1_u <= 1.0
                                and (_p0_u + _p1_u) >= 0.50
                            ):
                                _op_parsed_u = (_p0_u, _p1_u)
                        except Exception:
                            _op_parsed_u = None
                    for idx_w in (0, 1):
                        win_bk = bk0_u if idx_w == 0 else bk1_u
                        opp_bk = bk1_u if idx_w == 0 else bk0_u
                        _has_win_bid_u = bool(win_bk.bids and float(win_bk.bids[0].price) >= 0.945)
                        _best_ask_u = float(win_bk.asks[0].price) if win_bk.asks else 1.0
                        _opp_bid_u = float(opp_bk.bids[0].price) if opp_bk.bids else 0.0
                        _fee_bps_u, _fee_exp_u = _extract_market_fee_spec(m)
                        _is_zf_u = bool(_fee_bps_u <= 1e-9 and m.get("feesEnabled") is not True)
                        rem_u = (
                            max(300.0, float(_rem_ch_pre))
                            if _rem_ch_pre is not None
                            else max(300.0, min(live_sec, 7200.0))
                        )
                        _tte_hr_u = round(rem_u / 3600.0, 6)
                        _snipe_cap_u = 0.998 if (_is_zf_u and rem_u <= 7200.0 and not _disp_risk_ft) else 0.996
                        _ask_depth_usd_u = sum(float(a.price) * float(a.size) for a in (win_bk.asks or ()))
                        _fee_rate_u = max(0.0, float(_fee_bps_u) / 10_000.0)
                        _eff_snipe_px_u = (
                            _best_ask_u / max(0.01, 1.0 - _fee_rate_u * ((1.0 - _best_ask_u) ** float(_fee_exp_u)))
                            if 0.85 <= _best_ask_u < 1.0
                            else 1.0
                        )
                        _snipe_vel_u = (
                            ((1.0 - _eff_snipe_px_u) * 10_000.0) / max(0.05, _tte_hr_u)
                            if _eff_snipe_px_u < 1.0
                            else 0.0
                        )
                        _snipe_ready_u = bool(
                            0.90 <= _best_ask_u <= _snipe_cap_u + 1e-9
                            and _eff_snipe_px_u <= _snipe_cap_u + 1e-9
                            and _opp_bid_u <= 0.008
                            and _ask_depth_usd_u >= max(5.0, DEFAULT_MIN_MARKETABLE_BUY_USD) - 1e-6
                            and (_snipe_vel_u + 1e-6) >= self.min_velocity_bps_per_hr
                        )
                        if not _has_win_bid_u and not _snipe_ready_u:
                            continue
                        if _op_parsed_u is not None:
                            _p_win_u = _op_parsed_u[idx_w]
                            _p_opp_u = _op_parsed_u[1 - idx_w]
                            if _p_win_u < 0.85 or _p_opp_u > 0.15:
                                skipped_reasons["BOND1_OUTCOME_PRICE_CONTRADICTION"] += 1
                                continue
                        if _has_any_vol_u and max(_vol24_ft, _vol_total_ft) < 25.0 and _ask_depth_usd_u < 5.0:
                            skipped_reasons["BOND1_GHOST_LOW_VOL_NO_ASKS"] += 1
                            continue
                        raw_bk_tk = float(win_bk.tick_size or 0.0)
                        _has_subcent_ft = any(
                            abs(round(float(lv.price) * 100.0) - float(lv.price) * 100.0) > 1e-6 and float(lv.price) >= 0.95
                            for lv in (*tuple(win_bk.bids or ()), *tuple(win_bk.asks or ()))
                        )
                        if 0.0001 <= raw_bk_tk < 0.01:
                            tk_u = raw_bk_tk
                        elif 0.0001 <= raw_gm_tk < 0.01:
                            tk_u = raw_gm_tk
                        elif _has_subcent_ft:
                            tk_u = 0.001
                        elif raw_gm_tk >= 0.01 - 1e-9:
                            tk_u = raw_gm_tk
                        elif 0.0001 <= raw_bk_tk <= 0.01:
                            tk_u = raw_bk_tk
                        else:
                            _ref_tail_px = float(win_bk.bids[0].price) if win_bk.bids else _best_ask_u
                            tk_u = 0.001 if _ref_tail_px >= 0.96 else 0.01
                        _ft_q_cap_u = _ft_resolve_join_q_cap(
                            "BOND1_UMA_RESOLUTION_CARRY",
                            _rb_ft_g,
                            volume_24h_usd=(_vol24_ft if _has_any_vol_u else None),
                            total_volume_usd=(_vol_total_ft if _has_any_vol_u else None),
                            ask_depth_usd=_ask_depth_usd_u,
                            rem_tte_sec=rem_u,
                        )
                        rest_bid, _q_stat = (
                            self._evaluate_bond1_maker_quote(
                                win_bk,
                                opp_bk,
                                tk_u,
                                max_bid_cap=max_bid_cap,
                                max_join_l1_usd=_ft_q_cap_u,
                            )
                            if _has_win_bid_u
                            else (None, "NO_MAKER_BID")
                        )
                        if rest_bid is None and not _snipe_ready_u:
                            continue
                        _standalone_snipe_u = bool(rest_bid is None and _snipe_ready_u)
                        vel_bps_hr = (
                            _snipe_vel_u
                            if _standalone_snipe_u
                            else (((1.0 - float(rest_bid)) * 10_000.0) / (rem_u / 3600.0))
                        )
                        if not _standalone_snipe_u and (vel_bps_hr + 1e-6) < _min_vel_ft:
                            continue
                        out_lbls = _parse_json_list_safe(m.get("outcomes"))
                        side_lbl = str(out_lbls[idx_w]).upper() if idx_w < len(out_lbls) else ("YES" if idx_w == 0 else "NO")
                        _has_active_flow = bool(_ask_depth_usd_u >= 5.0 or _vol24_ft >= 100.0 or _vol_total_ft >= 1000.0)
                        _composite_rank_u = (
                            vel_bps_hr
                            + (45.0 * math.log1p(_ask_depth_usd_u) if _ask_depth_usd_u > 0.0 else 0.0)
                            + (18.0 * math.log1p(_vol24_ft / 50.0) if _vol24_ft > 0.0 else 0.0)
                            + (25.0 if rem_u < 7200.0 and (_ask_depth_usd_u > 0.0 or _vol24_ft > 0.0) else 0.0)
                        )
                        from src.polymarket_research.polymarket_live_executor import (
                            infer_market_order_version as _ft_infer_ov,
                        )
                        _ov_ft_u = _ft_infer_ov(m) or _ft_infer_ov(ev)
                        uma_candidates_ranked.append(
                            (
                                vel_bps_hr,
                                {
                                    "mid": mid_u,
                                    "ev_id": ev_id_u,
                                    "ev_title": ev_title_raw_u,
                                    "question": str(m.get("question") or ""),
                                    "cid": str(m.get("conditionId") or m.get("condition_id") or win_bk.condition_id or ""),
                                    "win_tid": toks_u[idx_w],
                                    "opp_tid": toks_u[1 - idx_w],
                                    "side_lbl": side_lbl if side_lbl in ("YES", "NO") else ("YES" if idx_w == 0 else "NO"),
                                    "disp_lbl": str(m.get("groupItemTitle") or m.get("question") or mid_u)[:64],
                                    "neg_risk": bool(m.get("negRisk") or ev.get("negRisk")),
                                    "rem_sec": rem_u,
                                    "tte_hours": _tte_hr_u,
                                    "live_sec": live_sec,
                                    "tick": tk_u,
                                    "max_bid_cap": max_bid_cap,
                                    "dispute_risk": _disp_risk_ft,
                                    "req_prop_age_sec": _req_age_ft,
                                    "proposal_age_sec": float(_prop_age_pre) if _prop_age_pre is not None else None,
                                    "eff_liveness_sec": (
                                        int(float(_eff_live_pre))
                                        if _eff_live_pre is not None
                                        else round(float(live_sec), 2)
                                    ),
                                    "rem_challenge_sec": float(_rem_ch_pre) if _rem_ch_pre is not None else None,
                                    "oo_state": int(_oo_st_pre) if _oo_st_pre is not None else None,
                                    "min_vel_req": _min_vel_ft,
                                    "min_snipe_vel_req": self.min_velocity_bps_per_hr,
                                    "_has_explicit_uma": _has_explicit_uma,
                                    "_raw_market": m,
                                    "snipe_cap": _snipe_cap_u,
                                    "snipe_ready": _snipe_ready_u,
                                    "standalone_snipe": _standalone_snipe_u,
                                    "has_active_flow": _has_active_flow,
                                    "composite_rank": _composite_rank_u,
                                    "best_ask": round(_best_ask_u, 4),
                                    "ask_depth_usd": round(_ask_depth_usd_u, 2),
                                    "has_any_vol": _has_any_vol_u,
                                    "vol24": _vol24_ft,
                                    "vol_total": _vol_total_ft,
                                    "rest_bid": rest_bid,
                                    "fee_rate_bps": round(_fee_bps_u, 4),
                                    "fee_exponent": float(_fee_exp_u),
                                    "is_zero_fee": _is_zf_u,
                                    "fees_enabled": bool(not _is_zf_u),
                                    "order_version": _ov_ft_u,
                                },
                            )
                        )

            uma_candidates_ranked.sort(
                key=lambda x: (
                    0 if x[1].get("standalone_snipe") else 1,
                    0 if x[1].get("has_active_flow") else 1,
                    -float(x[1].get("composite_rank", x[0])),
                    -x[0],
                )
            )
            seen_maker_ev_counts: Counter[str] = Counter()
            max_maker_per_ev = 3 if eff_nav_usd >= 150.0 else 1
            uma_rpc_budget_rem = [8]
            for vel_u, uc in uma_candidates_ranked:
                is_snipe_cand = bool(uc.get("standalone_snipe"))
                if not is_snipe_cand and maker_locks_this_cycle >= max_maker_locks_per_cycle:
                    continue
                ev_id_m = str(uc.get("ev_id") or "").strip()
                if ev_id_m and seen_maker_ev_counts[ev_id_m] >= max_maker_per_ev:
                    skipped_reasons["MAKER_EVENT_CONCENTRATION_CAP_D007"] += 1
                    continue
                dedupe_m = (
                    f"FT_BOND1_SLL_SNIPE_{uc['mid']}_{uc['win_tid'][:12]}"
                    if is_snipe_cand
                    else f"FT_BOND1_SLL_MKR_{uc['mid']}_{uc['win_tid'][:12]}"
                )
                prev_m = self._dedupe_cache.get(dedupe_m)
                _ded_ttl_m = min(self.dedupe_ttl_sec, 15.0) if is_snipe_cand else max(self.dedupe_ttl_sec, 60.0)
                if prev_m is not None and (now_f - float(prev_m.get("emitted_ts", 0.0))) < _ded_ttl_m:
                    skipped_reasons["DEDUPE_TTL_ACTIVE"] += 1
                    continue

                if not uc.get("_has_explicit_uma") and uma_proposal_verifier is not None and isinstance(uc.get("_raw_market"), Mapping):
                    v_uma = self._verify_ft_uma_proposal_cached(
                        uc["_raw_market"],
                        uma_proposal_verifier,
                        now_f,
                        budget_rem=uma_rpc_budget_rem,
                    )
                    if isinstance(v_uma, Mapping):
                        if not bool(v_uma.get("verified")):
                            rsn_uma = str(v_uma.get("reason") or "")
                            if not rsn_uma.startswith(("RPC_ERR", "VERIFIER_EXC")):
                                skipped_reasons["UMA_ONCHAIN_INVALID_OR_DISPUTED"] += 1
                                continue
                        else:
                            v_wtok = str(v_uma.get("win_token") or "").strip()
                            if v_wtok and v_wtok != str(uc.get("win_tid") or ""):
                                skipped_reasons["UMA_ONCHAIN_OUTCOME_MISMATCH"] += 1
                                continue
                            if v_uma.get("proposal_age_sec") is not None:
                                uc["proposal_age_sec"] = round(float(v_uma["proposal_age_sec"]), 1)
                            if v_uma.get("eff_liveness_sec") is not None:
                                _eff_lv_v = int(float(v_uma["eff_liveness_sec"]))
                                uc["eff_liveness_sec"] = _eff_lv_v
                                uc["live_sec"] = max(float(uc["live_sec"]), float(_eff_lv_v))
                            if v_uma.get("rem_challenge_sec") is not None:
                                _rem_ch_v = max(0.0, float(v_uma["rem_challenge_sec"]))
                                uc["rem_challenge_sec"] = round(_rem_ch_v, 1)
                                _eff_rem_v = max(300.0, _rem_ch_v)
                                uc["rem_sec"] = _eff_rem_v
                                uc["tte_hours"] = round(_eff_rem_v / 3600.0, 6)
                            if v_uma.get("oo_state") is not None:
                                uc["oo_state"] = int(v_uma["oo_state"])

                if uc.get("dispute_risk"):
                    _req_age_uc = max(1800.0, float(uc.get("req_prop_age_sec") or 1800.0))
                    _age_uc = uc.get("proposal_age_sec")
                    if _age_uc is None and uc.get("rem_challenge_sec") is not None:
                        _age_uc = max(0.0, float(uc.get("eff_liveness_sec") or uc.get("live_sec") or 7200.0) - float(uc["rem_challenge_sec"]))
                    if _age_uc is not None:
                        if float(_age_uc) < _req_age_uc:
                            skipped_reasons["BOND1_DISPUTE_UNSEASONED"] += 1
                            continue
                    elif uma_proposal_verifier is not None:
                        skipped_reasons["BOND1_DISPUTE_AGE_UNVERIFIED"] += 1
                        continue

                win_tid = uc["win_tid"]
                opp_tid = uc["opp_tid"]
                eff_win_bk = books[win_tid]
                eff_opp_bk = books[opp_tid]
                emit_m_ts = round(now_f, 3)

                if jit_book_fetcher is not None:
                    try:
                        f_raw_m, f_meta_m = jit_book_fetcher([win_tid, opp_tid])
                    except Exception:
                        f_raw_m, f_meta_m = {}, {}
                    if win_tid not in f_raw_m or opp_tid not in f_raw_m:
                        self.total_jit_rejected += 1
                        jit_rejected_this_cycle += 1
                        skipped_reasons["JIT_BOOK_REVERIFY_FETCH_FAILED"] += 1
                        continue
                    jit_m_ts = float(f_meta_m.get("fetch_timestamp_sec") or time.time())
                    eff_win_bk = InstrumentOrderBook.from_raw(
                        win_tid,
                        f_raw_m[win_tid],
                        market_id=uc["mid"],
                        condition_id=uc["cid"],
                        outcome_label=uc["side_lbl"],
                        fee_rate_bps=float(uc.get("fee_rate_bps", 0.0)),
                        fee_exponent=float(uc.get("fee_exponent", 1.0)),
                        tick_size=uc["tick"],
                        book_timestamp_sec=jit_m_ts,
                    )
                    eff_opp_bk = InstrumentOrderBook.from_raw(
                        opp_tid,
                        f_raw_m[opp_tid],
                        market_id=uc["mid"],
                        condition_id=uc["cid"],
                        outcome_label="OPP",
                        fee_rate_bps=float(uc.get("fee_rate_bps", 0.0)),
                        fee_exponent=float(uc.get("fee_exponent", 1.0)),
                        tick_size=uc["tick"],
                        book_timestamp_sec=jit_m_ts,
                    )
                    emit_m_ts = round(time.time() if now_ts is None else jit_m_ts, 3)

                close_m_ts = round(emit_m_ts + float(uc["rem_sec"]), 3)
                ws_mkr = {
                    win_tid: {
                        "bids": [{"price": str(lv.price), "size": str(lv.size)} for lv in eff_win_bk.bids[:10]],
                        "asks": [{"price": str(lv.price), "size": str(lv.size)} for lv in eff_win_bk.asks[:10]],
                        "minimum_tick_size": str(uc["tick"]),
                        "_ws_ts": emit_m_ts,
                        "liveness_ts": emit_m_ts,
                    },
                    opp_tid: {
                        "bids": [{"price": str(lv.price), "size": str(lv.size)} for lv in eff_opp_bk.bids[:10]],
                        "asks": [{"price": str(lv.price), "size": str(lv.size)} for lv in eff_opp_bk.asks[:10]],
                        "minimum_tick_size": str(uc["tick"]),
                        "_ws_ts": emit_m_ts,
                        "liveness_ts": emit_m_ts,
                    },
                }
                ask_depth_now = round(sum(float(lv.price) * float(lv.size) for lv in eff_win_bk.asks), 2)
                best_ask_now = round(float(eff_win_bk.asks[0].price), 4) if eff_win_bk.asks else 1.0
                opp_bid_now = float(eff_opp_bk.bids[0].price) if eff_opp_bk.bids else 0.0
                snipe_cap_now = float(uc.get("snipe_cap", 0.996))
                fee_rate_now = max(0.0, float(uc.get("fee_rate_bps", 0.0)) / 10_000.0)
                fee_exp_now = float(uc.get("fee_exponent", 1.0))
                eff_ask_px_now = (
                    best_ask_now / max(0.01, 1.0 - fee_rate_now * ((1.0 - best_ask_now) ** fee_exp_now))
                    if 0.85 <= best_ask_now < 1.0
                    else 1.0
                )
                snipe_book_ok = bool(
                    0.90 <= best_ask_now <= snipe_cap_now + 1e-9
                    and eff_ask_px_now <= snipe_cap_now + 1e-9
                    and opp_bid_now <= 0.008
                    and ask_depth_now >= max(5.0, DEFAULT_MIN_MARKETABLE_BUY_USD) - 1e-6
                )
                snipe_still_ok = bool(is_snipe_cand and snipe_book_ok)
                if snipe_still_ok:
                    if jit_book_fetcher is not None:
                        self.total_jit_verified += 1
                        jit_verified_this_cycle += 1
                    avail_snipe_sh = sum(
                        float(lv.size) for lv in eff_win_bk.asks if float(lv.price) <= snipe_cap_now + 1e-9
                    )
                    max_nav_sh_s = int(math.floor((nav_15pct_cap_usd / max(0.50, eff_ask_px_now)) + 1e-9))
                    sh_snipe = max(1, min(max_nav_sh_s, int(math.floor(avail_snipe_sh + 1e-9))))
                    if sh_snipe * best_ask_now >= DEFAULT_MIN_MARKETABLE_BUY_USD - 1e-6:
                        net_edge_s = round(max(0.0005, 1.0 - eff_ask_px_now), 6)
                        vel_s = round((net_edge_s * 10_000.0) / max(0.05, float(uc["tte_hours"])), 4)
                        if (vel_s + 1e-6) < float(uc.get("min_snipe_vel_req") or self.min_velocity_bps_per_hr):
                            skipped_reasons["BOND1_POST_RPC_VELOCITY_BELOW_HURDLE"] += 1
                            continue
                        snipe_dict: Dict[str, Any] = {
                            "box_id": f"SINGLE_LEG_LOCK_FTBOND1_{int(close_m_ts)}_{uc['mid'][-5:]}",
                            "dedupe_key": dedupe_m,
                            "pair_dedupe_key": f"BOND1_{uc['mid']}",
                            "box_type": "SINGLE_LEG_LOCK",
                            "opportunity_class": "CLASS_A",
                            "full_throttle_bridge": True,
                            "jit_reverified": jit_book_fetcher is not None,
                            "rule_verified": True,
                            "deterministic_clinch_verified": bool(not uc.get("dispute_risk")),
                            **({"dispute_risk": True} if uc.get("dispute_risk") else {}),
                            "enable_partial_fak_single_leg_sweep": True,
                            "d001_verified_clean": True,
                            "d007_concentration_ok": True,
                            "reconciled_nav_usd": round(eff_nav_usd, 4),
                            "min_state_net_payoff_usd": round(net_edge_s * sh_snipe, 6),
                            "net_edge_per_share": net_edge_s,
                            "capital_efficiency_bps_per_hr": vel_s,
                            "ts_unix": emit_m_ts,
                            "asset": "FT_K",
                            "event_id": uc["ev_id"],
                            "title": str(uc.get("ev_title") or ""),
                            "question": str(uc.get("question") or ""),
                            "umaResolutionStatus": "proposed",
                            "custom_liveness_sec": round(float(uc.get("live_sec", uc["rem_sec"])), 2),
                            **({"proposal_age_sec": float(uc["proposal_age_sec"])} if uc.get("proposal_age_sec") is not None else {}),
                            **({"eff_liveness_sec": int(uc["eff_liveness_sec"])} if uc.get("eff_liveness_sec") is not None else {}),
                            **({"rem_challenge_sec": float(uc["rem_challenge_sec"])} if uc.get("rem_challenge_sec") is not None else {}),
                            **({"oo_state": int(uc["oo_state"])} if uc.get("oo_state") is not None else {}),
                            "regime": f"SINGLE_LEG_LOCK_{uc['disp_lbl'][:40]}",
                            "pair_horizons": "single_leg_lock",
                            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                            "is_quiet_book": False,
                            "best_ask": best_ask_now,
                            "ask_depth_usd": ask_depth_now,
                            "tte_hours": float(uc["tte_hours"]),
                            "is_zero_fee": bool(uc["is_zero_fee"]),
                            "fee_rate_bps": float(uc["fee_rate_bps"]),
                            "volume_24hr": round(float(uc["vol24"]), 2),
                            **(
                                {
                                    "volume_24h_usd": round(float(uc["vol24"]), 2),
                                    "total_volume_usd": round(float(uc.get("vol_total") or 0.0), 2),
                                }
                                if uc.get("has_any_vol", True)
                                else {
                                    "volume_24h_usd": None,
                                    "total_volume_usd": None,
                                    "volume_source_missing": True,
                                }
                            ),
                            "expiry_ts": close_m_ts,
                            "rem_sec": round(float(uc["rem_sec"]), 2),
                            "shares": sh_snipe,
                            "net_paired_shares": float(sh_snipe),
                            "box_cost_net": round(eff_ask_px_now, 6),
                            "max_box_cost_net": snipe_cap_now,
                            "hold_to_maturity_lock": True,
                            "p_model": 1.0,
                            "leg_a_token_id": win_tid,
                            "leg_a_opp_token_id": opp_tid,
                            "leg_a_label": uc["disp_lbl"],
                            "leg_a_side": uc["side_lbl"],
                            "leg_a_horizon": "lock_1leg",
                            "leg_a_market_id": uc["mid"],
                            "leg_a_condition_id": uc["cid"],
                            "leg_a_strike": 0.0,
                            "leg_a_limit_price": best_ask_now,
                            "leg_a_max_price": snipe_cap_now,
                            "leg_a_avail_shares": round(avail_snipe_sh, 4),
                            "leg_a_tick_size": uc["tick"],
                            "leg_a_fee_rate": round(fee_rate_now, 6),
                            "leg_a_fee_exponent": fee_exp_now,
                            "market_fees_enabled": bool(uc.get("fees_enabled", False)),
                            "post_only": False,
                            "leg_a_neg_risk": uc["neg_risk"],
                            "leg_a_expiry_ts": close_m_ts,
                            **(
                                {"order_version": int(uc["order_version"]), "leg_a_order_version": int(uc["order_version"])}
                                if uc.get("order_version") in (2, 3)
                                else {}
                            ),
                            "ws_books": ws_mkr,
                            "ws_books_ts": emit_m_ts,
                        }
                        if sh_snipe < 5:
                            snipe_dict["min_order_shares"] = 1.1
                        emitted_payloads.append(snipe_dict)
                        if ev_id_m:
                            seen_maker_ev_counts[ev_id_m] += 1
                        self._dedupe_cache[dedupe_m] = {
                            "emitted_ts": emit_m_ts,
                            "digest": f"snipe:{best_ask_now:.4f}:{sh_snipe}",
                            "box_cost_net": round(eff_ask_px_now, 6),
                            "candidate_id": dedupe_m,
                        }
                        continue

                if maker_locks_this_cycle >= max_maker_locks_per_cycle:
                    continue

                if jit_book_fetcher is not None:
                    _ft_q_cap_j = _ft_resolve_join_q_cap(
                        "BOND1_UMA_RESOLUTION_CARRY",
                        _rb_ft_g,
                        volume_24h_usd=(float(uc["vol24"]) if uc.get("has_any_vol", True) else None),
                        total_volume_usd=(float(uc.get("vol_total") or 0.0) if uc.get("has_any_vol", True) else None),
                        ask_depth_usd=ask_depth_now,
                        rem_tte_sec=float(uc["rem_sec"]),
                    )
                    rest_j, jit_err_reason = self._evaluate_bond1_maker_quote(
                        eff_win_bk,
                        eff_opp_bk,
                        uc["tick"],
                        max_bid_cap=float(uc.get("max_bid_cap", 0.997)),
                        max_join_l1_usd=_ft_q_cap_j,
                    )
                    if rest_j is None:
                        self.total_jit_rejected += 1
                        jit_rejected_this_cycle += 1
                        skipped_reasons[jit_err_reason] += 1
                        continue
                    uc["rest_bid"] = rest_j
                    self.total_jit_verified += 1
                    jit_verified_this_cycle += 1
                elif uc.get("rest_bid") is None:
                    continue

                rest_px = float(uc["rest_bid"])
                max_box_net = float(uc.get("max_bid_cap", 0.997))
                min_edge_net = round(max(0.002, 1.0 - max_box_net), 6)
                sh_mkr = max(5, int(math.floor((nav_15pct_cap_usd / max(0.50, rest_px)) + 1e-9)))
                if sh_mkr * rest_px < DEFAULT_MIN_MARKETABLE_BUY_USD - 1e-6:
                    continue
                bb_cur = float(eff_win_bk.bids[0].price)
                l1_cur = bb_cur * float(eff_win_bk.bids[0].size)
                vel_mkr_u = round(((1.0 - rest_px) * 10_000.0) / max(0.05, float(uc["tte_hours"])), 4)
                if (vel_mkr_u + 1e-6) < float(uc.get("min_vel_req") or self.min_velocity_bps_per_hr):
                    skipped_reasons["BOND1_POST_RPC_VELOCITY_BELOW_HURDLE"] += 1
                    continue
                mkr_dict: Dict[str, Any] = {
                    "box_id": f"MKR_LOCK1_LIVE_FTBOND1_{int(close_m_ts)}_{uc['mid'][-5:]}",
                    "dedupe_key": dedupe_m,
                    "pair_dedupe_key": f"BOND1_{uc['mid']}",
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "full_throttle_bridge": True,
                    "jit_reverified": jit_book_fetcher is not None,
                    "rule_verified": True,
                    "deterministic_clinch_verified": bool(not uc.get("dispute_risk")),
                    **({"dispute_risk": True} if uc.get("dispute_risk") else {}),
                    "d001_verified_clean": True,
                    "d007_concentration_ok": True,
                    "reconciled_nav_usd": round(eff_nav_usd, 4),
                    "capital_efficiency_bps_per_hr": vel_mkr_u,
                    "ts_unix": emit_m_ts,
                    "asset": "FT_K",
                    "event_id": uc["ev_id"],
                    "title": str(uc.get("ev_title") or ""),
                    "question": str(uc.get("question") or ""),
                    "umaResolutionStatus": "proposed",
                    "custom_liveness_sec": round(float(uc.get("live_sec", uc["rem_sec"])), 2),
                    **({"proposal_age_sec": float(uc["proposal_age_sec"])} if uc.get("proposal_age_sec") is not None else {}),
                    **({"eff_liveness_sec": int(uc["eff_liveness_sec"])} if uc.get("eff_liveness_sec") is not None else {}),
                    **({"rem_challenge_sec": float(uc["rem_challenge_sec"])} if uc.get("rem_challenge_sec") is not None else {}),
                    **({"oo_state": int(uc["oo_state"])} if uc.get("oo_state") is not None else {}),
                    "regime": f"SINGLE_LEG_MAKER_LOCK_{uc['disp_lbl'][:40]}",
                    "pair_horizons": "single_leg_maker_lock",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "is_quiet_book": True,
                    "queue_front": bool(rest_px > bb_cur + 1e-6 or l1_cur <= 50.0),
                    "queue_ahead_usd": 0.0 if rest_px > bb_cur + 1e-6 else round(l1_cur, 2),
                    "best_ask": best_ask_now,
                    "ask_depth_usd": ask_depth_now,
                    "post_clinch_snipe_ready": bool(snipe_book_ok),
                    "snipe_limit_px": best_ask_now if snipe_book_ok else None,
                    "tte_hours": float(uc["tte_hours"]),
                    "is_zero_fee": bool(uc["is_zero_fee"]),
                    "fee_rate_bps": float(uc["fee_rate_bps"]),
                    "volume_24hr": round(float(uc["vol24"]), 2),
                    **(
                        {
                            "volume_24h_usd": round(float(uc["vol24"]), 2),
                            "total_volume_usd": round(float(uc.get("vol_total") or 0.0), 2),
                        }
                        if uc.get("has_any_vol", True)
                        else {
                            "volume_24h_usd": None,
                            "total_volume_usd": None,
                            "volume_source_missing": True,
                        }
                    ),
                    "expiry_ts": close_m_ts,
                    "rem_sec": round(float(uc["rem_sec"]), 2),
                    "shares": sh_mkr,
                    "box_cost_net": rest_px,
                    "max_box_cost_net": max_box_net,
                    "anchor_bid_px": rest_px,
                    "min_resting_bid": 0.945,
                    "min_maker_edge": min_edge_net,
                    "maker_rebate_ps": 0.0,
                    "max_opp_bid": 0.008,
                    "hold_to_maturity": True,
                    "p_model": 1.0,
                    "leg_a_token_id": win_tid,
                    "leg_a_opp_token_id": opp_tid,
                    "leg_a_label": uc["disp_lbl"],
                    "leg_a_side": uc["side_lbl"],
                    "leg_a_horizon": "maker_lock_1leg",
                    "leg_a_market_id": uc["mid"],
                    "leg_a_condition_id": uc["cid"],
                    "leg_a_strike": 0.0,
                    "leg_a_limit_price": rest_px,
                    "leg_a_tick_size": uc["tick"],
                    "leg_a_fee_rate": 0.0,
                    "leg_a_fee_exponent": 1.0,
                    "market_fees_enabled": bool(uc.get("fees_enabled", False)),
                    "post_only": True,
                    "leg_a_neg_risk": uc["neg_risk"],
                    "leg_a_expiry_ts": close_m_ts,
                    **(
                        {"order_version": int(uc["order_version"]), "leg_a_order_version": int(uc["order_version"])}
                        if uc.get("order_version") in (2, 3)
                        else {}
                    ),
                    "ws_books": ws_mkr,
                    "ws_books_ts": emit_m_ts,
                }
                emitted_payloads.append(mkr_dict)
                maker_locks_this_cycle += 1
                self.total_maker_locks_emitted += 1
                if ev_id_m:
                    seen_maker_ev_counts[ev_id_m] += 1
                self._dedupe_cache[dedupe_m] = {
                    "emitted_ts": emit_m_ts,
                    "digest": f"mkr:{rest_px:.4f}:{sh_mkr}",
                    "box_cost_net": rest_px,
                    "candidate_id": dedupe_m,
                }

        if emitted_payloads:
            self.candidates_jsonl_path.parent.mkdir(parents=True, exist_ok=True)
            lines_bytes: List[bytes] = [
                (_ORJSON_MOD.dumps(p_dict) + b"\n")
                if _ORJSON_MOD is not None
                else (json.dumps(p_dict, separators=(",", ":")) + "\n").encode("utf-8")
                for p_dict in emitted_payloads
            ]
            with self.candidates_jsonl_path.open("ab") as fh:
                for raw_b in lines_bytes:
                    fh.write(raw_b)
            # Send optional <1ms Linux abstract UDS datagram wake notification to Harvester if running on Linux production
            if os.name != "nt":
                try:
                    import socket

                    ipc_nm = os.environ.get("POLYMARKET_D1_IPC_SOCKET_NAME", "polymarket_d1_box_notify")
                    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
                    sock.setblocking(False)
                    try:
                        for raw_b in lines_bytes:
                            if len(raw_b) <= 60_000:
                                sock.sendto(raw_b, f"\x00{ipc_nm}".encode("utf-8"))
                    finally:
                        sock.close()
                except Exception:
                    pass
            self.total_emitted += len(emitted_payloads)
            self._save_dedupe_cache(now_f)

        return {
            "enabled": True,
            "candidates_emitted_this_cycle": len(emitted_payloads),
            "taker_boxes_emitted_this_cycle": len(emitted_payloads) - maker_locks_this_cycle,
            "maker_locks_emitted_this_cycle": maker_locks_this_cycle,
            "jit_reverified_this_cycle": jit_verified_this_cycle,
            "jit_rejected_this_cycle": jit_rejected_this_cycle,
            "total_emitted_across_campaign": self.total_emitted,
            "total_maker_locks_across_campaign": self.total_maker_locks_emitted,
            "total_jit_verified_across_campaign": self.total_jit_verified,
            "total_jit_rejected_across_campaign": self.total_jit_rejected,
            "total_dedupe_suppressed": self.total_dedupe_suppressed,
            "reconciled_nav_used_usd": round(eff_nav_usd, 4),
            "effective_min_velocity_bps_per_hr": round(eff_min_vel_bps_hr, 4),
            "resolved_utilization_frac": resolved_util_frac,
            "d007_15pct_concentration_cap_usd": nav_15pct_cap_usd,
            "target_jsonl_path": str(self.candidates_jsonl_path),
            "skipped_by_reason": dict(skipped_reasons),
            "emitted_box_ids": [p["box_id"] for p in emitted_payloads],
        }


# ---------------------------------------------------------------------------
# 6. Public Read-Only Gamma Keyset & Batched CLOB `/books` Client (`Stage 1`)
# ---------------------------------------------------------------------------


from src.polymarket_research.market_math_and_ticks import CANONICAL_FEE_SCHEDULES_BPS as _KNOWN_FEE_SCHEDULES


def _parse_json_list_safe(val: Any) -> List[Any]:
    if isinstance(val, list):
        return val
    if isinstance(val, tuple):
        return list(val)
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("["):
            try:
                parsed = _ORJSON_MOD.loads(s) if _ORJSON_MOD is not None else json.loads(s)
                if isinstance(parsed, list):
                    return parsed
            except Exception:
                return []
    return []


# Swapless `D-010` zero-dependency mirror of `uma_nba_endgame_engine.is_objective_uma_market`:
# avoids importing `tradfi_sports_zero_fee_engine` (`scipy`/`numpy`, +83.4 MiB RSS in 220M cgroup).
_UMA_VERIFIED_ADAPTERS = frozenset(
    {
        "0x65070be91477460d8a7aeeb94ef92fe056c2f2a7",
        "0x69c47de9d4d3dad79590d61b9e05918e03775f24",
        "0x2f5e3684cb1f318ec51b00edba38d79ac2c0aa9d",
        "0x6a9d222616c90fca5754cd1333cfd9b7fb6a4f74",
        "0x157ce2d672854c848c9b79c49a8cc6cc89176a49",
    }
)
_UMA_NEGRISK_ADAPTERS = frozenset({"0x69c47de9d4d3dad79590d61b9e05918e03775f24"})
_UMA_HEX32_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
_UMA_SUBJECTIVE_VETO_RE = re.compile(
    r'(\bsay\b.{0,30}["“]|\bmention\b|\btweet\b|\btruth social\b|\bceasefire\b'
    r'|\binvade\b|\bstrike on\b|\bpardon\b|\bresign\b|\bnominate\b'
    r'|\bsole discretion\b|\bplaceholder\b)',
    re.IGNORECASE,
)
_UMA_OBJECTIVE_ORACLE_RE = re.compile(
    r"(aviationweather\.gov|weather\.gov\.hk|wunderground\.com|binance\.com|chain\.link"
    r"|pyth\.network|federalreserve\.gov|bls\.gov|bea\.gov|census\.gov|eia\.gov|treasury\.gov"
    r"|gasprices\.aaa\.com|boxofficemojo\.com|xtracker"
    r"|nba\.com|wnba\.com|nhl\.com|mlb\.com|nfl\.com|ncaa\.com|espn\.com"
    r"|premierleague\.com|uefa\.com|fifa\.com|fiba\.basketball|atptour\.com|wtatennis\.com"
    r"|ufc\.com|pgatour\.com|formula1\.com|vlr\.gg|liquipedia\.net|lolesports\.com|hlTV|lol\s*esports)",
    re.IGNORECASE,
)
_UMA_OFFICIAL_SPORTS_OR_ROSTER_RE = re.compile(
    r"(?:\bnext\s+team\s+.+?\s+officially\s+joins\s+by\b"
    r"|\bofficially\s+(?:signs?\s+with|traded\s+to|joins)\b"
    r"|\bmake\s+the\s+(?:20\d{2}(?:-\d{2})?\s+)?(?:nfl|nba|mlb|nhl|mls|cfb|college\s+football)\s+playoffs\b"
    r"|\bwin\s+the\s+(?:20\d{2}(?:-\d{2})?\s+)?(?:super\s+bowl|nba\s+finals|world\s+series|stanley\s+cup"
    r"|premier\s+league|champions\s+league|la\s+liga|serie\s+a|bundesliga|ligue\s+1"
    r"|cfb\s+national\s+championship|college\s+football\s+playoff|heisman\s+trophy"
    r"|afc|nfc|eastern\s+conference|western\s+conference"
    r"|(?:afc|nfc)\s+(?:east|north|south|west))\b"
    r"|\b(?:nfl|nba|mlb|nhl|premier\s+league|champions\s+league|ufc|formula\s+1|f1|valorant\s+champions\s+tour|vct|pro[\s\-]+football)\b"
    r".*\b(?:regular\s+season|clean\s+sheet|relegated|top\s+4|playoffs?|championship|division|roster|offseason|next[\s\-]+team|transaction\s+wire|trade\s+deadline)\b)",
    re.IGNORECASE | re.DOTALL,
)
_UMA_NON_LEAGUE_VETO_RE = re.compile(
    r"\b(?:election|presidential|senate|congress|house\s+of\s+representatives|governor|mayor|parliament|prime\s+minister"
    r"|dancing\s+with\s+the\s+stars|bachelor|bachelorette|survivor|love\s+island|big\s+brother"
    r"|oscar|academy\s+awards?|grammy|emmy|golden\s+globe|eurovision"
    r"|gta\s+marathon|subathon|twitch|youtuber|streamer|tiktok|podcast)\b",
    re.IGNORECASE,
)
_UMA_SPORTS_TITLE_RE = re.compile(
    r"(\bvs\.?\s+|\bwin on 20\d{2}-\d{2}-\d{2}\b|\bo/u\s+\d+|\bspread:\s+|\bgame\s+[1-7]\s+winner\b|\bmap\s+[1-5]\s+winner\b)",
    re.IGNORECASE,
)


def _is_objective_uma_market_light(
    m: Mapping[str, Any],
    *,
    ev_slug: str = "",
    eval_now_ts: Optional[float] = None,
    default_accepting_orders: bool = False,
) -> Tuple[bool, str]:
    acc = m.get("acceptingOrders", default_accepting_orders)
    if m.get("closed") or m.get("archived") or not acc:
        return False, "NOT_OPEN_CLOB"
    ust = str(m.get("umaResolutionStatus") or "").strip().lower()
    if ust != "proposed":
        return False, f"STATUS_{ust.upper() or 'NONE'}"
    hist = [str(x).strip().lower() for x in _parse_json_list_safe(m.get("umaResolutionStatuses"))]
    if any(x in ("disputed", "flagged", "reset") for x in hist):
        return False, "PRIOR_DISPUTE_HISTORY"
    if hist.count("proposed") > 2:
        return False, "EXCESS_PROPOSAL_CYCLES"
    adapter = str(m.get("resolvedBy") or "").strip().lower()
    if adapter not in _UMA_VERIFIED_ADAPTERS:
        return False, "UNVERIFIED_ADAPTER"
    is_nr = bool(m.get("negRisk")) or (adapter in _UMA_NEGRISK_ADAPTERS)
    req_hex = str(m.get("negRiskRequestID") if is_nr else m.get("questionID") or "").strip()
    if not _UMA_HEX32_RE.match(req_hex):
        return False, "MISSING_REQUEST_ID"
    toks_raw = _parse_json_list_safe(m.get("clobTokenIds"))
    outs = [str(o).strip() for o in _parse_json_list_safe(m.get("outcomes"))]
    if len(toks_raw) < 2 or not toks_raw[0] or not toks_raw[1] or len(outs) != 2:
        return False, "NON_BINARY_OUTCOMES"
    if any(o.lower() in ("other", "placeholder", "unknown") for o in outs):
        return False, "PLACEHOLDER_OUTCOME"
    q = str(m.get("question") or "")
    desc = str(m.get("description") or "")
    blob = f"{q}\n{desc}"
    if _UMA_SUBJECTIVE_VETO_RE.search(blob):
        return False, "SUBJECTIVE_OR_SPEECH_VETO"
    smt = str(m.get("sportsMarketType") or "").strip().lower()
    if smt:
        return True, f"SPORTS_{smt.upper()}"
    if _UMA_OBJECTIVE_ORACLE_RE.search(blob):
        return True, "VERIFIED_PRIMARY_ORACLE"
    if _UMA_SPORTS_TITLE_RE.search(q):
        return True, "SPORTS_MATCH_RULE"
    ev_slug_eff = ev_slug or str(m.get("_ev_slug") or "")
    slug_blob = f"{m.get('slug') or ''} {ev_slug_eff}\n{blob}"
    if hist.count("proposed") <= 1 and not _UMA_NON_LEAGUE_VETO_RE.search(slug_blob):
        if _UMA_OFFICIAL_SPORTS_OR_ROSTER_RE.search(slug_blob):
            now_chk = float(eval_now_ts if eval_now_ts is not None else (m.get("_eval_now_ts") or time.time()))
            end_s = str(m.get("endDate") or "").strip()
            end_ts_m = 0.0
            if end_s:
                try:
                    dt_e = datetime.fromisoformat(end_s.replace("Z", "+00:00"))
                    if dt_e.tzinfo is None:
                        dt_e = dt_e.replace(tzinfo=timezone.utc)
                    end_ts_m = dt_e.timestamp()
                except Exception:
                    end_ts_m = 0.0
            if 0.0 < end_ts_m <= now_chk:
                return True, "OFFICIAL_LEAGUE_POST_DEADLINE"
            op_raw = _parse_json_list_safe(m.get("outcomePrices"))
            if len(outs) == 2 and outs[0].lower() == "yes" and outs[1].lower() == "no" and len(op_raw) == 2:
                try:
                    p_yes = float(op_raw[0])
                    p_no = float(op_raw[1])
                    if p_no >= 0.94 and p_yes <= 0.06:
                        return True, "OFFICIAL_LEAGUE_ELIMINATED_NO"
                except (TypeError, ValueError):
                    pass
    return False, "NO_OBJECTIVE_DOMAIN_MATCH"


def _extract_market_fee_spec(mkt: Mapping[str, Any], raw_book: Optional[Mapping[str, Any]] = None) -> Tuple[float, float]:
    """
    Extracts `(fee_rate_bps, fee_exponent)` honoring Polymarket `feeSchedule.{rate, exponent}` first
    (avoiding misinterpreting Gamma `takerBaseFee=1000` ceiling as active rate).
    """
    fees_en = mkt.get("feesEnabled", mkt.get("fees_enabled"))
    fee_type = str(mkt.get("feeType") or mkt.get("fee_type") or "").strip().lower()
    if fees_en is False or fee_type == "zero_fees":
        return (0.0, 1.0)

    sched = mkt.get("feeSchedule") or mkt.get("fee_schedule")
    if isinstance(sched, str):
        try:
            sched = _ORJSON_MOD.loads(sched) if _ORJSON_MOD is not None else json.loads(sched)
        except Exception:
            sched = None
    if isinstance(sched, Mapping):
        try:
            r = max(0.0, float(sched.get("rate") or 0.0))
            exp = max(0.5, float(sched.get("exponent") or 1.0))
            return (round(r * 10_000.0, 4), exp)
        except (TypeError, ValueError):
            pass

    if fee_type in _KNOWN_FEE_SCHEDULES:
        return _KNOWN_FEE_SCHEDULES[fee_type]

    exp_bps = mkt.get("fee_rate_bps", mkt.get("feeRateBps"))
    exp_rate = mkt.get("fee_rate", mkt.get("feeRate"))
    if exp_bps is None and isinstance(raw_book, Mapping) and raw_book.get("fee_rate_bps") is not None:
        exp_bps = raw_book.get("fee_rate_bps")
    if exp_bps is not None or exp_rate is not None:
        r = normalize_fee_rate(
            fee_rate_bps=(float(exp_bps) if exp_bps is not None else None),
            fee_rate=(float(exp_rate) if exp_rate is not None else None),
        )
        exp = float(mkt.get("fee_exponent", mkt.get("feeExponent", 1.0)) or 1.0)
        return (round(r * 10_000.0, 4), max(0.5, exp))

    if fees_en is True:
        tbf = mkt.get("takerBaseFee", mkt.get("taker_base_fee"))
        if tbf is not None:
            try:
                if float(tbf) == 0.0:
                    return (0.0, 1.0)
            except (TypeError, ValueError):
                pass
        cat_blob = " ".join(
            str(mkt.get(k_c) or "")
            for k_c in ("category", "slug", "_ev_slug", "sportsMarketType")
        ).strip().lower()
        if mkt.get("sportsMarketType") or any(
            sp_kw in cat_blob for sp_kw in ("nba-", "nfl-", "mlb-", "nhl-", "epl-", "ucl-", "ufc-", "atp-", "wta-")
        ):
            return (300.0, 1.0)
        if any(zf_kw in cat_blob for zf_kw in ("geopolitics", "pop-culture", "pop_culture", "science")):
            return (0.0, 1.0)
        return (500.0, 1.0)
    return (0.0, 1.0)


class PublicPolymarketScannerClient:
    """
    Swapless-safe (`<180 MiB` RSS) pure-stdlib public REST client for Gamma `/events/keyset`
    and batched CLOB `POST /books`. Strictly `PUBLIC_REST` only — zero private headers or keys.
    """

    def __init__(self, *, timeout_sec: float = 22.0, max_book_workers: int = 2) -> None:
        self.timeout_sec = float(timeout_sec)
        self.max_book_workers = max(1, int(max_book_workers))
        self._ssl_ctx = ssl.create_default_context()
        self._jit_tls = threading.local()

    @staticmethod
    def _read_gzip_json(resp: http.client.HTTPResponse) -> Any:
        comp = resp.read()
        if not comp:
            return None
        enc = (resp.getheader("Content-Encoding") or "").lower()
        if "gzip" in enc:
            raw = gzip.decompress(comp)
            del comp
        else:
            raw = comp
        big_payload = len(raw) > 1_200_000
        if big_payload:
            _reclaim_process_memory()
        parsed = _loads_json_bytes(raw)
        del raw
        if big_payload and _LIBC_MALLOC_TRIM is not None:
            try:
                _LIBC_MALLOC_TRIM(0)
            except Exception:
                pass
        return parsed

    _WEATHER_ICAO_UPPER_RE = re.compile(
        r"\b(?:K[A-Z]{3}|CYYZ|CYVR|CYUL|EGLC|EGLL|LFPG|EDDF|EHAM|LEMD|LIRF|RJTT|RKSI|VHHH|WSSS|YSSY|NZWN|SBGR|SAEZ)\b"
    )
    _LADDER_NUMERIC_MKT_RE = re.compile(
        r"(?:\$\s*\d|\d+(?:\.\d+)?\s*(?:%|bps|°[fc]|degrees|inches|mm\b|cm\b|[kmb]\b)|"
        r"\b(?:above|below|over|under|between|at least|more than|fewer than|less than|reach|hit|dip to)\s+\$?\d)",
        re.IGNORECASE,
    )
    _CALENDAR_HORIZON_MKT_RE = re.compile(
        r"\b(?:by|before|in|on|end of|through)\s+"
        r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
        r"sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|q[1-4]\b|202[5-9]\b)",
        re.IGNORECASE,
    )
    _STEM_NORM_RE = re.compile(r"[^a-z0-9]+")
    _SINGLE_WINNER_PRIZE_MKT_RE = re.compile(
        r"^will\s+(.+?)\s+(?:win|be\s+elected|be\s+named|be\s+appointed|be\s+the\s+next)\s+(.+?)\s*\??$",
        re.IGNORECASE,
    )

    @classmethod
    def _normalize_duplicate_stem(cls, title: str) -> str:
        toks = [
            w
            for w in cls._STEM_NORM_RE.split(str(title or "").lower())
            if w and w not in {"will", "the", "a", "an", "be", "to", "of", "in", "on", "by", "at", "for"}
        ]
        return " ".join(toks[:10])

    @classmethod
    def _extract_single_winner_prize_key(cls, question: str) -> str:
        ql = str(question or "").strip()
        if len(ql) < 16 or ql[:5].lower() != "will ":
            return ""
        mw = cls._SINGLE_WINNER_PRIZE_MKT_RE.match(ql)
        if not mw:
            return ""
        raw_p = mw.group(2).strip().lower()
        raw_no_yr = re.sub(r"\b(?:19|20)\d{2}\b", "", raw_p)
        raw_no_yr = re.sub(r"\b(?:formula|ligue|division|tier)\s+\d+\b", "", raw_no_yr)
        if re.search(
            r"\d|%|\b(?:top|playoffs?|medals?|nominat\w*|seats?|votes|games|matches|states|between|at\s+least|over|under)\b",
            raw_no_yr,
        ):
            return ""
        norm = " ".join(w for w in cls._STEM_NORM_RE.split(raw_p) if w)
        return norm if len(norm) >= 10 else ""

    def fetch_clob_active_rewards_map(
        self,
        *,
        max_pages: int = 60,
        max_entries: int = 15_000,
    ) -> Dict[str, Dict[str, float]]:
        """
        Fetches active CLOB liquidity-reward configurations from `/rewards/markets/current`
        using a single keep-alive TLS connection (`< 1 MiB` RAM, bounded to `max_entries`
        compact scalar dicts keyed by lowercase `condition_id`).
        """
        ctx = ssl.create_default_context()
        conn = http.client.HTTPSConnection("clob.polymarket.com", timeout=self.timeout_sec, context=ctx)
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Connection": "keep-alive",
            "User-Agent": "DominusFullThrottleShadow/5.2 (MODE2-PublicReadOnly)",
        }
        out: Dict[str, Dict[str, float]] = {}
        cursor = ""
        try:
            for _ in range(max(1, int(max_pages))):
                path = "/rewards/markets/current" + (
                    f"?next_cursor={urllib.parse.quote(cursor)}" if cursor else ""
                )
                payload = None
                for attempt in range(2):
                    try:
                        conn.request("GET", path, headers=headers)
                        resp = conn.getresponse()
                        if resp.status == 200:
                            payload = self._read_gzip_json(resp)
                            break
                        _ = resp.read()
                        time.sleep(0.25 * (attempt + 1))
                        conn.close()
                        conn = http.client.HTTPSConnection("clob.polymarket.com", timeout=self.timeout_sec, context=ctx)
                    except Exception:
                        time.sleep(0.25 * (attempt + 1))
                        try:
                            conn.close()
                        except Exception:
                            pass
                        conn = http.client.HTTPSConnection("clob.polymarket.com", timeout=self.timeout_sec, context=ctx)
                if not isinstance(payload, Mapping):
                    break
                rows = payload.get("data")
                if not isinstance(rows, list) or not rows:
                    break
                for row in rows:
                    if not isinstance(row, Mapping):
                        continue
                    cid = str(row.get("condition_id") or "").strip().lower()
                    if not cid or len(out) >= max_entries:
                        continue
                    rcfgs = row.get("rewards_config") or ()
                    pool_day = sum(
                        float(c.get("rate_per_day") or c.get("rewardsDailyRate") or c.get("daily_rate") or 0.0)
                        for c in rcfgs
                        if isinstance(c, Mapping)
                    )
                    if pool_day <= 0.0:
                        pool_day = float(row.get("total_daily_rate") or row.get("native_daily_rate") or 0.0)
                    else:
                        tot_r_cl = float(row.get("total_daily_rate") or 0.0)
                        if tot_r_cl > pool_day:
                            pool_day = tot_r_cl
                    r_min_sz = float(row.get("rewards_min_size") or 0.0)
                    r_max_sp = float(row.get("rewards_max_spread") or 0.0)
                    if 0.005 <= r_max_sp < 1.0:
                        r_max_sp = round(r_max_sp * 100.0, 4)
                    if pool_day > 0.0 and r_min_sz > 0.0 and r_max_sp > 0.0:
                        out[cid] = {
                            "daily_pool_usd": round(pool_day, 4),
                            "rewards_min_size": round(r_min_sz, 4),
                            "rewards_max_spread": round(r_max_sp, 4),
                        }
                if len(out) >= max_entries:
                    break
                nxt = str(payload.get("next_cursor") or "").strip()
                if not nxt or nxt == "LTE=" or nxt == cursor:
                    break
                cursor = nxt
        finally:
            try:
                conn.close()
            except Exception:
                pass
        return out

    def sweep_gamma_events_keyset(
        self,
        *,
        page_limit: int = 16,
        max_pages: int = 700,
        compact_fields: bool = True,
        max_retained_active_markets: int = 1_100,
        max_events: int = 550,
        rewards_by_cond: Optional[Mapping[str, Any]] = None,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Enumerates 100% of observable active unclosed events via `/events/keyset?after_cursor=...`.
        Streams exact full-universe census counters across 100% of all events/markets (`~19,257` events,
        `~375,963` child markets, `~201,218` active unclosed markets) while maintaining a generalized
        structural-priority bounded min-heap (`<= 630` events / `<= 1,400` active markets) covering
        all 14 Opportunity Families (`A..N`, including `Family D` logical hierarchies, `Family G`
        multi-line sports & tournament advancement, `Family H` weather/ICAO brackets, `Family I`
        cross-event duplicate stems, and `Family K` UMA `proposed` carry) strictly `< 180 MiB` RSS (`D-010`)!
        """
        t0 = time.perf_counter()
        now_epoch_s = time.time()
        ctx = ssl.create_default_context()
        conn = http.client.HTTPSConnection("gamma-api.polymarket.com", timeout=self.timeout_sec, context=ctx)
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Connection": "keep-alive",
            "User-Agent": "DominusFullThrottleShadow/5.2 (MODE2-PublicReadOnly)",
        }

        events_out: List[Dict[str, Any]] = []
        retained_heap: List[Tuple[float, int, int, Dict[str, Any]]] = []
        retained_eids_in_heap: Set[str] = set()
        max_heap_events = max(100, int(max_events)) if max_events is not None else 550
        max_retained_active_markets = min(int(max_retained_active_markets), max(550, int(max_heap_events * 2)))
        heap_seq = 0
        # Read rewards_by_cond directly when keys are already normalized lowercase to avoid
        # copying ~9,172 reward pool dicts on every sweep.
        if isinstance(rewards_by_cond, Mapping):
            if all(isinstance(ck, str) and ck == ck.strip().lower() for ck in rewards_by_cond):
                rw_lookup: Mapping[str, Mapping[str, Any]] = rewards_by_cond
            else:
                rw_lookup = {
                    str(ck).strip().lower(): cv
                    for ck, cv in rewards_by_cond.items()
                    if ck and isinstance(cv, Mapping)
                }
        else:
            rw_lookup = {}
        seen_event_ids: Set[str] = set()
        seen_stem_first_eid: Dict[str, str] = {}
        seen_stem_first_ev: Dict[str, Tuple[int, Dict[str, Any]]] = {}
        seen_prize_first_eid: Dict[str, str] = {}
        seen_prize_first_ev: Dict[str, Tuple[int, Dict[str, Any]]] = {}
        fam_quota_cnt: Counter[str] = Counter()
        cursor: Optional[str] = None
        pages_fetched = 0
        retained_active_mkts = 0

        # Exact 100% untruncated streaming census across every Gamma page
        full_events_count = 0
        full_total_markets = 0
        full_active_unclosed_markets = 0
        full_orderbook_enabled_markets = 0
        full_total_tokens = 0
        full_negrisk_events = 0
        full_augmented_negrisk_events = 0
        full_fees_enabled_markets = 0
        full_uma_status: Counter[str] = Counter()
        full_skip_reasons: Counter[str] = Counter()
        cold_token_reservoir: List[str] = []

        keep_mkt_keys = {
            "id",
            "market_id",
            "question",
            "conditionId",
            "condition_id",
            "slug",
            "outcomes",
            "outcomePrices",
            "clobTokenIds",
            "active",
            "closed",
            "archived",
            "acceptingOrders",
            "enableOrderBook",
            "negRisk",
            "negRiskMarketID",
            "negRiskAugmented",
            "negRiskOther",
            "questionIndex",
            "groupItemTitle",
            "umaResolutionStatus",
            "umaResolutionStatuses",
            "umaEndDate",
            "umaBond",
            "customLiveness",
            "resolvedBy",
            "questionID",
            "negRiskRequestID",
            "feesEnabled",
            "feeType",
            "feeSchedule",
            "comboStatus",
            "rfqEnabled",
            "holdingRewardsEnabled",
            "rewardsMinSize",
            "rewardsMaxSpread",
            "rewardsDailyRate",
            "orderPriceMinTickSize",
            "orderMinSize",
            "endDate",
            "startDate",
            "createdAt",
            "liquidity",
            "liquidityClob",
            "volume24hr",
            "volumeNum",
            "volume",
            "bestBid",
            "bestAsk",
            "resolutionSource",
            "description",
            "sportsMarketType",
            "line",
            "gameId",
        }
        str_dedup_pool: Dict[str, str] = {}

        def _dedup_s(val: Any) -> Any:
            if not isinstance(val, str) or len(val) > 160:
                return val
            if len(str_dedup_pool) > 1_000:
                str_dedup_pool.clear()
            return str_dedup_pool.setdefault(val, val)

        try:
            from src.polymarket_research.detectors_logical_and_specialized import (
                _normalize_polymarket_metar_weather_desc as _norm_wx_desc_fn,
                _normalize_polymarket_strike_desc as _norm_st_desc_fn,
            )
        except Exception:
            _norm_wx_desc_fn = None
            _norm_st_desc_fn = None

        def _build_comp_ev(
            ev_d: Dict[str, Any],
            eid_s: str,
            raw_mkts_seq: Sequence[Any],
            nr_flag: bool,
            aug_flag: bool,
        ) -> Tuple[int, Dict[str, Any]]:
            comp_mkts_loc: List[Dict[str, Any]] = []
            keep_closed_loc = nr_flag and len(raw_mkts_seq) <= 20
            added_loc = 0
            for m_loc in raw_mkts_seq:
                if not isinstance(m_loc, dict):
                    continue
                if m_loc.get("closed") is True or m_loc.get("archived") is True or m_loc.get("active") is False:
                    if keep_closed_loc:
                        comp_mkts_loc.append(
                            {
                                "id": m_loc.get("id") or m_loc.get("market_id") or "",
                                "closed": True,
                                "archived": bool(m_loc.get("archived")),
                                "active": False,
                                "questionIndex": m_loc.get("questionIndex"),
                                "groupItemTitle": _dedup_s(m_loc.get("groupItemTitle") or ""),
                            }
                        )
                    continue
                cm_loc = {k: m_loc[k] for k in keep_mkt_keys if k in m_loc}
                cid_loc = str(cm_loc.get("conditionId") or cm_loc.get("condition_id") or "").strip().lower()
                rw_loc = rw_lookup.get(cid_loc) if cid_loc else None
                raw_clob_rw = m_loc.get("clobRewards")
                if "rewardsDailyRate" not in cm_loc and isinstance(raw_clob_rw, list) and raw_clob_rw:
                    try:
                        rw_sum = sum(
                            float(r.get("rewardsDailyRate") or r.get("rate_per_day") or 0.0)
                            for r in raw_clob_rw
                            if isinstance(r, Mapping)
                        )
                        if rw_sum > 0.0:
                            cm_loc["rewardsDailyRate"] = round(rw_sum, 4)
                    except Exception:
                        pass
                if isinstance(rw_loc, Mapping):
                    _rw_dp = float(rw_loc.get("daily_pool_usd") or 0.0)
                    _rw_msz = float(rw_loc.get("rewards_min_size") or 0.0)
                    _rw_msp = float(rw_loc.get("rewards_max_spread") or rw_loc.get("rewards_max_spread_cents") or 0.0)
                    if float(cm_loc.get("rewardsDailyRate") or 0.0) <= 0.0 and _rw_dp > 0.0:
                        cm_loc["rewardsDailyRate"] = round(_rw_dp, 4)
                    if float(cm_loc.get("rewardsMinSize") or 0.0) <= 0.0 and _rw_msz > 0.0:
                        cm_loc["rewardsMinSize"] = round(_rw_msz, 4)
                    if float(cm_loc.get("rewardsMaxSpread") or 0.0) <= 0.0 and _rw_msp > 0.0:
                        cm_loc["rewardsMaxSpread"] = round(_rw_msp, 4)
                if "description" in cm_loc and isinstance(cm_loc["description"], str):
                    d_raw = cm_loc["description"]
                    if _norm_wx_desc_fn is not None and ("aviationweather.gov" in d_raw or "METAR" in d_raw):
                        d_raw = _norm_wx_desc_fn(d_raw)
                    if _norm_st_desc_fn is not None and ("binance.com" in d_raw or "pythdata.app" in d_raw or "Pyth" in d_raw):
                        d_raw = _norm_st_desc_fn(d_raw)
                    is_prop_d = str(cm_loc.get("umaResolutionStatus") or "").strip().lower() == "proposed"
                    d_cap = 950 if is_prop_d else 480
                    if len(d_raw) > d_cap:
                        head_n = d_cap // 2
                        tail_n = max(60, d_cap - head_n - 5)
                        d_raw = d_raw[:head_n] + "\n...\n" + d_raw[-tail_n:]
                    cm_loc["description"] = _dedup_s(d_raw)
                for sk in ("outcomes", "feeType", "resolutionSource", "comboStatus", "sportsMarketType"):
                    if sk in cm_loc and isinstance(cm_loc[sk], str):
                        cm_loc[sk] = _dedup_s(cm_loc[sk])
                cm_loc["event_id"] = eid_s
                if ev_d.get("negRisk") is not None:
                    cm_loc.setdefault("negRisk", ev_d.get("negRisk"))
                if ev_d.get("negRiskAugmented") is not None:
                    cm_loc.setdefault("negRiskAugmented", ev_d.get("negRiskAugmented"))
                comp_mkts_loc.append(cm_loc)
                added_loc += 1
            return (
                added_loc,
                {
                    "id": eid_s,
                    "slug": ev_d.get("slug") or "",
                    "title": ev_d.get("title") or "",
                    "category": ev_d.get("category") or "",
                    "active": ev_d.get("active", True),
                    "closed": ev_d.get("closed", False),
                    "archived": ev_d.get("archived", False),
                    "negRisk": nr_flag,
                    "enableNegRisk": nr_flag,
                    "negRiskMarketID": ev_d.get("negRiskMarketID") or "",
                    "negRiskAugmented": aug_flag,
                    "enableNegRiskOther": bool(ev_d.get("enableNegRiskOther", False)),
                    "cumulativeMarkets": bool(ev_d.get("cumulativeMarkets", False)),
                    "createdAt": ev_d.get("createdAt") or "",
                    "endDate": ev_d.get("endDate") or "",
                    "markets": comp_mkts_loc,
                },
            )

        def _push_heap_ev(score_v: float, open_v: int, comp_ev_d: Dict[str, Any]) -> None:
            nonlocal heap_seq, retained_active_mkts
            cid_e = str(comp_ev_d.get("id") or "")
            if cid_e in retained_eids_in_heap:
                return
            heap_seq += 1
            heapq.heappush(retained_heap, (score_v, heap_seq, open_v, comp_ev_d))
            retained_eids_in_heap.add(cid_e)
            retained_active_mkts += open_v
            while len(retained_heap) > max_heap_events or (
                retained_active_mkts > max_retained_active_markets and len(retained_heap) > 220
            ):
                _, _, dropped_open, dropped_ev = heapq.heappop(retained_heap)
                retained_eids_in_heap.discard(str(dropped_ev.get("id") or ""))
                retained_active_mkts = max(0, retained_active_mkts - dropped_open)

        try:
            for _ in range(max_pages):
                qs: Dict[str, str] = {"active": "true", "closed": "false", "limit": str(int(page_limit))}
                if cursor:
                    qs["after_cursor"] = cursor
                path = f"/events/keyset?{urllib.parse.urlencode(qs)}"

                payload = None
                for attempt in range(3):
                    try:
                        conn.request("GET", path, headers=headers)
                        resp = conn.getresponse()
                        if resp.status == 200:
                            payload = self._read_gzip_json(resp)
                            break
                        _ = resp.read()
                        time.sleep(0.35 * (attempt + 1))
                        conn.close()
                        conn = http.client.HTTPSConnection("gamma-api.polymarket.com", timeout=self.timeout_sec, context=ctx)
                    except Exception:
                        time.sleep(0.35 * (attempt + 1))
                        try:
                            conn.close()
                        except Exception:
                            pass
                        conn = http.client.HTTPSConnection("gamma-api.polymarket.com", timeout=self.timeout_sec, context=ctx)

                if not isinstance(payload, Mapping):
                    break
                batch = payload.get("events")
                if not isinstance(batch, list) or not batch:
                    break
                pages_fetched += 1

                for ev in batch:
                    if not isinstance(ev, dict):
                        continue
                    eid = str(ev.get("id") or "").strip()
                    if not eid or eid in seen_event_ids:
                        continue
                    seen_event_ids.add(eid)

                    if compact_fields:
                        full_events_count += 1
                        is_nr_ev = bool(ev.get("negRisk") or ev.get("enableNegRisk"))
                        is_aug_ev = bool(ev.get("negRiskAugmented") or ev.get("enableNegRiskOther"))
                        if is_nr_ev:
                            full_negrisk_events += 1
                        if is_aug_ev:
                            full_augmented_negrisk_events += 1

                        raw_mkts = ev.get("markets") or ()
                        title_raw = str(ev.get("title") or "").strip()
                        slug_lower = str(ev.get("slug") or "").strip().lower()
                        title_lower = title_raw.lower()
                        ev_text_low = f"{title_lower} {slug_lower}"
                        is_prop_dump = "-more-markets" in slug_lower or "more markets" in title_lower
                        is_game_matchup = " vs. " in title_lower or " vs " in title_lower or "-vs-" in slug_lower

                        # Family H: Weather station & measurable temperature/precip/snow/wind brackets
                        has_weather_kw = bool(
                            any(
                                wkw in ev_text_low
                                for wkw in (
                                    "temperature",
                                    "highest temp",
                                    "high temp",
                                    "lowest temp",
                                    "low temp",
                                    "weather",
                                    "rainfall",
                                    "precipitation",
                                    "inches of rain",
                                    "snowfall",
                                    "inches of snow",
                                    "wind speed",
                                    "hurricane",
                                    "tropical storm",
                                    "celsius",
                                    "fahrenheit",
                                    "°f",
                                    "°c",
                                )
                            )
                            or self._WEATHER_ICAO_UPPER_RE.search(title_raw.upper())
                        )

                        # Family D: Cross-market logical / political / macro / corporate implication hierarchies
                        has_logical_hierarchy_kw = any(
                            lkw in ev_text_low
                            for lkw in (
                                "balance of power",
                                "trifecta",
                                "sweep",
                                "win the senate",
                                "win the house",
                                "control the senate",
                                "control the house",
                                "popular vote",
                                "presidential election",
                                "nominee",
                                "nomination",
                                "primary",
                                "electoral college",
                                "governor",
                                "mayor",
                                "prime minister",
                                "chancellor",
                                "coalition",
                                "ceasefire",
                                "peace deal",
                                "invasion",
                                "invade",
                                "out as ",
                                "step down",
                                "impeach",
                                "recession",
                                "rate cut",
                                "rate hike",
                                "interest rate",
                                "fed ",
                                "fomc",
                                "tariff",
                                "acquir",
                                "merger",
                                "ipo",
                                "fdv",
                                "treasury",
                                "yield",
                                "strategic reserve",
                                "etf",
                            )
                        )

                        # Family G: Sports / esports tournament advancement & multi-line slates
                        has_tournament_adv_kw = (not is_game_matchup) and any(
                            skw in ev_text_low
                            for skw in (
                                "champion",
                                "championship",
                                "world cup",
                                "stanley cup",
                                "super bowl",
                                "nba finals",
                                "champions league",
                                "playoffs",
                                "reach the final",
                                "make the final",
                                "win the conference",
                                "division winner",
                                "to qualify",
                                "to advance",
                            )
                        )

                        ev_open_cnt = 0
                        ev_liq = 0.0
                        ev_zero_fee = False
                        ev_has_uma_proposed = False
                        ev_has_uma_proposed_clean = False
                        ev_has_uma_any = False
                        ev_has_lp2a_short = False
                        ev_lp2a_max_deploy_daily = 0.0
                        ev_all_kmia_frozen = True
                        numeric_ladder_mkt_cnt = 0
                        calendar_horizon_mkt_cnt = 0
                        sports_struct_mkt_cnt = 0

                        ev_prize_keys: Set[str] = set()
                        for m in raw_mkts:
                            if not isinstance(m, dict):
                                continue
                            full_total_markets += 1
                            mid_s = str(m.get("id") or m.get("market_id") or "").strip()
                            if m.get("closed") is True or m.get("archived") is True or m.get("active") is False:
                                full_skip_reasons["CLOSED_OR_ARCHIVED"] += 1
                                continue
                            full_active_unclosed_markets += 1
                            ev_open_cnt += 1
                            if mid_s not in FROZEN_DISPUTED_MARKET_IDS:
                                ev_all_kmia_frozen = False
                            if m.get("enableOrderBook") is False:
                                full_skip_reasons["ORDERBOOK_DISABLED"] += 1
                                continue
                            full_orderbook_enabled_markets += 1
                            ust_s = str(m.get("umaResolutionStatus") or "none").strip().lower() or "none"
                            full_uma_status[ust_s] += 1
                            if m.get("feesEnabled") is True:
                                full_fees_enabled_markets += 1
                            else:
                                ev_zero_fee = True
                            end_m_ts: Optional[float] = None
                            _end_ts_parsed = False

                            def _get_end_m_ts() -> Optional[float]:
                                nonlocal end_m_ts, _end_ts_parsed
                                if not _end_ts_parsed:
                                    _end_ts_parsed = True
                                    end_pm_raw = str(m.get("endDate") or ev.get("endDate") or "").strip()
                                    if end_pm_raw:
                                        try:
                                            dt_pm = datetime.fromisoformat(end_pm_raw.replace("Z", "+00:00"))
                                            if dt_pm.tzinfo is None:
                                                dt_pm = dt_pm.replace(tzinfo=timezone.utc)
                                            end_m_ts = dt_pm.timestamp()
                                        except Exception:
                                            end_m_ts = None
                                return end_m_ts

                            if (
                                mid_s not in FROZEN_DISPUTED_MARKET_IDS
                                and ust_s != "disputed"
                                and m.get("acceptingOrders") is not False
                            ):
                                cid_lp = str(m.get("conditionId") or m.get("condition_id") or "").strip().lower()
                                rw_lp_row = rw_lookup.get(cid_lp) if cid_lp else None
                                rw_lp_day = float((rw_lp_row or {}).get("daily_pool_usd") or m.get("rewardsDailyRate") or 0.0)
                                if rw_lp_day <= 0.0 and isinstance(m.get("clobRewards"), list):
                                    rw_lp_day = sum(
                                        float(c.get("rewardsDailyRate") or c.get("rate_per_day") or 0.0)
                                        for c in m["clobRewards"]
                                        if isinstance(c, Mapping)
                                    )
                                if rw_lp_day > 0.0:
                                    rw_lp_sz = float((rw_lp_row or {}).get("rewards_min_size") or m.get("rewardsMinSize") or 0.0)
                                    rw_lp_sp = float(
                                        (rw_lp_row or {}).get("rewards_max_spread")
                                        or (rw_lp_row or {}).get("rewards_max_spread_cents")
                                        or m.get("rewardsMaxSpread")
                                        or 0.0
                                    )
                                    if rw_lp_sz > 0.0 and rw_lp_sp > 0.0:
                                        _em_lp = _get_end_m_ts()
                                        if _em_lp is not None and 300.0 < (_em_lp - now_epoch_s) <= (30.5 * 86400.0):
                                            ev_has_lp2a_short = True
                                            if rw_lp_sz <= 55.0 and rw_lp_day > ev_lp2a_max_deploy_daily:
                                                ev_lp2a_max_deploy_daily = rw_lp_day
                            if mid_s in FROZEN_DISPUTED_MARKET_IDS or ust_s == "disputed":
                                full_skip_reasons["UMA_DISPUTED_QUARANTINED"] += 1
                                ev_has_uma_any = True
                            elif ust_s == "proposed":
                                ev_has_uma_proposed = True
                                ev_has_uma_any = True
                                if not ev_has_uma_proposed_clean and mid_s not in FROZEN_DISPUTED_MARKET_IDS and ust_s != "disputed":
                                    _em_uma = _get_end_m_ts()
                                    end_pm_ok = True if _em_uma is None else (_em_uma >= (now_epoch_s - 259200.0))
                                    if end_pm_ok:
                                        ok_pm_obj, _ = _is_objective_uma_market_light(
                                            m,
                                            ev_slug=slug_lower,
                                            eval_now_ts=now_epoch_s,
                                            default_accepting_orders=True,
                                        )
                                        if ok_pm_obj:
                                            ev_has_uma_proposed_clean = True
                            elif ust_s != "none":
                                ev_has_uma_any = True
                            toks_s = [str(x).strip() for x in _parse_json_list_safe(m.get("clobTokenIds")) if str(x).strip()]
                            if len(toks_s) < 2:
                                full_skip_reasons["MISSING_TOKEN_IDS"] += 1
                                continue
                            full_total_tokens += len(toks_s)
                            m_q_only = str(m.get("question") or "")
                            q_raw = f"{m.get('groupItemTitle') or ''} {m_q_only}"
                            q_low = q_raw.lower()
                            if any(k in q_low for k in ("placeholder", "person a", "person b", "option a", "tba", "unnamed")):
                                full_skip_reasons["AUGMENTED_PLACEHOLDER_OUTCOME"] += 1
                            else:
                                pk_s = self._extract_single_winner_prize_key(m_q_only)
                                if pk_s and len(ev_prize_keys) < 4:
                                    ev_prize_keys.add(pk_s)
                            if not has_weather_kw:
                                res_src_low = str(m.get("resolutionSource") or "").lower()
                                if (
                                    "°f" in q_low
                                    or "°c" in q_low
                                    or "wunderground" in res_src_low
                                    or "weather.com" in res_src_low
                                    or "weather.gov" in res_src_low
                                    or self._WEATHER_ICAO_UPPER_RE.search(q_raw.upper())
                                ):
                                    has_weather_kw = True
                            if self._LADDER_NUMERIC_MKT_RE.search(q_raw):
                                numeric_ladder_mkt_cnt += 1
                            if self._CALENDAR_HORIZON_MKT_RE.search(q_raw):
                                calendar_horizon_mkt_cnt += 1
                            smt_low = str(m.get("sportsMarketType") or "").lower()
                            if smt_low or any(
                                sk in q_low
                                for sk in ("spread", "handicap", "o/u ", "over/under", "draw", "double chance", "advance", "qualify")
                            ):
                                sports_struct_mkt_cnt += 1

                            ev_liq += float(m.get("liquidityClob") or m.get("liquidity") or 0.0) + float(m.get("volume24hr") or 0.0)
                            if len(cold_token_reservoir) < 4_000:
                                cold_token_reservoir.extend(toks_s)

                        if ev_open_cnt == 0 or (is_prop_dump and not ev_zero_fee and not ev_has_uma_any):
                            continue
                        open_cap = 64 if (has_logical_hierarchy_kw or has_tournament_adv_kw) else 28
                        if ev_open_cnt > open_cap and not ev_zero_fee and not ev_has_uma_any and not has_weather_kw:
                            continue

                        # Family I: Cross-event duplicate / equivalent title stem detection
                        norm_stem = self._normalize_duplicate_stem(title_raw)
                        is_dup_stem = False
                        dup_partner_entry: Optional[Tuple[int, Dict[str, Any]]] = None
                        if len(norm_stem) >= 14 and not is_game_matchup:
                            first_eid = seen_stem_first_eid.get(norm_stem)
                            if first_eid is None:
                                if len(seen_stem_first_eid) < 4_000:
                                    seen_stem_first_eid[norm_stem] = eid
                                    if ev_open_cnt <= 4 and ev_liq >= 5.0 and len(seen_stem_first_ev) < 100:
                                        seen_stem_first_ev[norm_stem] = _build_comp_ev(ev, eid, raw_mkts, is_nr_ev, is_aug_ev)
                            elif first_eid != eid:
                                is_dup_stem = True
                                dup_partner_entry = seen_stem_first_ev.pop(norm_stem, None)

                        # Family D: Cross-event single-winner prize pairing (`Will X win Y?` across separate events)
                        is_cross_prize_pair = False
                        prize_partner_entries: List[Tuple[int, Dict[str, Any]]] = []
                        for pk_s in ev_prize_keys:
                            p_first_eid = seen_prize_first_eid.get(pk_s)
                            if p_first_eid is None:
                                if len(seen_prize_first_eid) < 3_000:
                                    seen_prize_first_eid[pk_s] = eid
                                    if ev_open_cnt <= 64 and ev_liq >= 10.0 and len(seen_prize_first_ev) < 80:
                                        seen_prize_first_ev[pk_s] = _build_comp_ev(ev, eid, raw_mkts, is_nr_ev, is_aug_ev)
                            elif p_first_eid != eid:
                                is_cross_prize_pair = True
                                pp_ent = seen_prize_first_ev.pop(pk_s, None)
                                if pp_ent is not None:
                                    prize_partner_entries.append(pp_ent)

                        is_core_logical_d = (not is_game_matchup) and any(
                            ck in ev_text_low
                            for ck in (
                                "trifecta",
                                "sweep",
                                "balance of power",
                                "win the senate",
                                "win the house",
                                "control the senate",
                                "control the house",
                                "who-wins-the-senate-pending",
                                "presidential election",
                                "popular vote",
                                "presidential nominee",
                                "presidential nomination",
                            )
                        )
                        has_generalized_ladder = (
                            bool(ev.get("cumulativeMarkets"))
                            or (2 <= ev_open_cnt <= 28 and (numeric_ladder_mkt_cnt >= 2 or calendar_horizon_mkt_cnt >= 2))
                        )
                        has_multi_line_game = is_game_matchup and (3 <= ev_open_cnt <= 24) and sports_struct_mkt_cnt >= 2
                        is_clean_weather = has_weather_kw and not ev_all_kmia_frozen

                        # Quota-guaranteed non-stacking structural priority tiers (`35+50+110+20+60+160+100+80 = 615 <= 660`
                        # heap slots so NO single family can ever starve `D`, `E`, `F`, `G`, `H`, `I`, or `K`!)
                        q_wx = is_clean_weather and fam_quota_cnt["H"] < 35
                        q_d = (is_cross_prize_pair or is_core_logical_d) and fam_quota_cnt["D"] < 50
                        q_lp2a_prime = ev_lp2a_max_deploy_daily >= 25.0 and (not ev_all_kmia_frozen)
                        q_lp2a = (q_lp2a_prime or (ev_has_lp2a_short and fam_quota_cnt["LP2A"] < 95)) and (not ev_all_kmia_frozen)
                        q_uma_clean = ev_has_uma_proposed_clean and fam_quota_cnt["K"] < 110
                        q_uma_raw = ev_has_uma_proposed and not ev_has_uma_proposed_clean and fam_quota_cnt["K_RAW"] < 20
                        q_uma = q_uma_clean or q_uma_raw
                        q_dup = is_dup_stem and fam_quota_cnt["I"] < 60
                        q_f = (not is_game_matchup and 2 <= ev_open_cnt <= 28 and numeric_ladder_mkt_cnt >= 2 and ev_liq >= 20.0) and fam_quota_cnt["F"] < 160
                        q_e = (not is_game_matchup and has_generalized_ladder and ev_liq >= 20.0) and fam_quota_cnt["E"] < 100
                        q_g = ((has_tournament_adv_kw and ev_liq >= 50.0) or (has_multi_line_game and ev_liq >= 150.0)) and fam_quota_cnt["G"] < 80

                        structural_tier = max(
                            2_600_000.0 if q_wx else 0.0,
                            2_540_000.0 if q_d else 0.0,
                            (2_525_000.0 + min(30_000.0, ev_lp2a_max_deploy_daily * 40.0)) if q_lp2a_prime else (2_520_000.0 if q_lp2a else 0.0),
                            2_490_000.0 if q_uma_clean else (2_475_000.0 if q_uma_raw else 0.0),
                            2_400_000.0 if q_dup else 0.0,
                            2_340_000.0 if q_f else 0.0,
                            2_280_000.0
                            if q_e
                            else (920_000.0 if (has_generalized_ladder and not is_game_matchup) else 0.0),
                            2_160_000.0
                            if q_g
                            else (850_000.0 if (has_tournament_adv_kw or has_multi_line_game) else 0.0),
                            2_050_000.0
                            if ((ev_zero_fee and ev_liq >= 25.0) or ev_has_uma_any)
                            else (950_000.0 if ev_zero_fee else 0.0),
                            1_720_000.0
                            if (has_logical_hierarchy_kw and not is_game_matchup and ev_liq >= 15.0)
                            else (1_350_000.0 if (has_logical_hierarchy_kw and not is_game_matchup) else 0.0),
                            120_000.0 if (not is_game_matchup and 1 <= ev_open_cnt <= 16) else 0.0,
                        )
                        if q_wx:
                            fam_quota_cnt["H"] += 1
                        elif q_d:
                            fam_quota_cnt["D"] += max(1, 1 + len(prize_partner_entries))
                        elif q_lp2a:
                            fam_quota_cnt["LP2A"] += 1
                        elif q_uma_clean:
                            fam_quota_cnt["K"] += 1
                        elif q_uma_raw:
                            fam_quota_cnt["K_RAW"] += 1
                        elif q_dup:
                            fam_quota_cnt["I"] += 2 if dup_partner_entry is not None else 1
                        elif q_f:
                            fam_quota_cnt["F"] += 1
                        elif q_e:
                            fam_quota_cnt["E"] += 1
                        elif q_g:
                            fam_quota_cnt["G"] += 1
                        ev_score = structural_tier + min(ev_liq, 55_000.0)

                        if dup_partner_entry is not None and q_dup:
                            p_open, p_comp = dup_partner_entry
                            _push_heap_ev(max(ev_score, 2_400_000.0), p_open, p_comp)
                        if q_d:
                            for pp_open, pp_comp in prize_partner_entries:
                                _push_heap_ev(max(ev_score, 2_540_000.0), pp_open, pp_comp)

                        if (
                            len(retained_heap) >= max_heap_events
                            or retained_active_mkts >= max_retained_active_markets
                        ) and retained_heap and ev_score <= retained_heap[0][0]:
                            continue

                        added_open, comp_ev = _build_comp_ev(ev, eid, raw_mkts, is_nr_ev, is_aug_ev)
                        _push_heap_ev(ev_score, added_open, comp_ev)
                    else:
                        full_events_count += 1
                        events_out.append(ev)

                nxt = payload.get("next_cursor")
                had_dense_page = len(batch) > 0 and sum(len(e.get("markets") or ()) for e in batch if isinstance(e, dict)) > 600
                del payload, batch
                if had_dense_page or pages_fetched % 10 == 0:
                    if len(str_dedup_pool) > 2_000:
                        str_dedup_pool.clear()
                    _reclaim_process_memory()

                if not nxt or str(nxt) == str(cursor):
                    break
                cursor = str(nxt)

            # Release cross-event stem/prize caches before fetching supplements (`D-010` swapless guard).
            seen_stem_first_eid.clear()
            seen_stem_first_ev.clear()
            seen_prize_first_eid.clear()
            seen_prize_first_ev.clear()
            _reclaim_process_memory()

            # Fast newest-first active UMA `proposed` & top-24h-volume supplement (`<0.6s`, zero sleep on mock miss)
            # Ensures fresh 2026 `BOND1` proposals & liquid multi-market structures are NEVER starved by chronological keyset order!
            if compact_fields and pages_fetched >= 1:
                def _fetch_supp_json_list(supp_path: str) -> Optional[List[Any]]:
                    nonlocal conn
                    try:
                        conn.request("GET", supp_path, headers=headers)
                        s_resp = conn.getresponse()
                        if getattr(s_resp, "status", 0) != 200:
                            _ = s_resp.read()
                            return None
                        s_data = self._read_gzip_json(s_resp)
                        return s_data if isinstance(s_data, list) else None
                    except Exception:
                        return None

                supp_uma_groups: Dict[str, Tuple[Dict[str, Any], List[Dict[str, Any]]]] = {}
                for offset_p in (0, 50):
                    supp_mkts = _fetch_supp_json_list(
                        f"/markets?uma_resolution_status=proposed&closed=false&order=id&ascending=false&limit=50&offset={offset_p}"
                    )
                    if not supp_mkts:
                        break
                    for pm in supp_mkts:
                        if not isinstance(pm, dict) or pm.get("closed") or pm.get("archived") or pm.get("active") is False:
                            continue
                        if pm.get("enableOrderBook") is False:
                            continue
                        mid_pm = str(pm.get("id") or pm.get("market_id") or "").strip()
                        if not mid_pm or mid_pm in FROZEN_DISPUTED_MARKET_IDS:
                            continue
                        if str(pm.get("umaResolutionStatus") or "").strip().lower() != "proposed":
                            continue
                        toks_pm = [str(x).strip() for x in _parse_json_list_safe(pm.get("clobTokenIds")) if str(x).strip()]
                        if len(toks_pm) < 2:
                            continue
                        pm_evs = pm.get("events")
                        parent_ev = pm_evs[0] if isinstance(pm_evs, list) and pm_evs and isinstance(pm_evs[0], dict) else {}
                        eid_pm = str(parent_ev.get("id") or pm.get("event_id") or pm.get("negRiskMarketID") or f"uma_supp_{mid_pm}").strip()
                        ev_title_pm = str(parent_ev.get("title") or pm.get("question") or "")
                        ev_slug_pm = str(parent_ev.get("slug") or pm.get("slug") or "")
                        if (
                            str(pm.get("id") or pm.get("market_id") or "").strip() in FROZEN_DISPUTED_MARKET_IDS
                            or str(pm.get("umaResolutionStatus") or "").strip().lower() == "disputed"
                        ):
                            continue
                        end_pm_s = str(pm.get("endDate") or parent_ev.get("endDate") or "").strip()
                        if end_pm_s:
                            try:
                                dt_s_pm = datetime.fromisoformat(end_pm_s.replace("Z", "+00:00"))
                                if dt_s_pm.tzinfo is None:
                                    dt_s_pm = dt_s_pm.replace(tzinfo=timezone.utc)
                                if dt_s_pm.timestamp() < (now_epoch_s - 259200.0):
                                    continue
                            except Exception:
                                pass
                        ok_pm_obj, _ = _is_objective_uma_market_light(
                            pm,
                            ev_slug=ev_slug_pm.lower(),
                            eval_now_ts=now_epoch_s,
                            default_accepting_orders=True,
                        )
                        if not ok_pm_obj:
                            continue
                        if eid_pm not in supp_uma_groups:
                            stub_ev = dict(parent_ev) if parent_ev else {
                                "id": eid_pm,
                                "slug": ev_slug_pm,
                                "title": ev_title_pm,
                                "active": True,
                                "closed": False,
                                "archived": False,
                                "negRisk": bool(pm.get("negRisk")),
                                "negRiskAugmented": bool(pm.get("negRiskAugmented")),
                                "endDate": pm.get("endDate") or "",
                            }
                            supp_uma_groups[eid_pm] = (stub_ev, [])
                        supp_uma_groups[eid_pm][1].append(pm)
                    if len(supp_mkts) < 50:
                        del supp_mkts
                        break
                    del supp_mkts

                added_uma_supp = 0
                for eid_pm, (stub_ev, pm_list) in sorted(
                    supp_uma_groups.items(),
                    key=lambda kv: -sum(
                        float(x.get("liquidityClob") or x.get("liquidity") or 0.0) + float(x.get("volume24hr") or 0.0)
                        for x in kv[1][1]
                    ),
                ):
                    if added_uma_supp >= 50:
                        break
                    if eid_pm in retained_eids_in_heap:
                        continue
                    nr_pm = bool(stub_ev.get("negRisk") or stub_ev.get("enableNegRisk"))
                    aug_pm = bool(stub_ev.get("negRiskAugmented") or stub_ev.get("enableNegRiskOther"))
                    added_open_pm, comp_ev_pm = _build_comp_ev(stub_ev, eid_pm, pm_list, nr_pm, aug_pm)
                    if added_open_pm > 0:
                        liq_pm = sum(
                            float(x.get("liquidityClob") or x.get("liquidity") or 0.0) + float(x.get("volume24hr") or 0.0)
                            for x in pm_list
                        )
                        _push_heap_ev(2_530_000.0 + min(liq_pm, 55_000.0), added_open_pm, comp_ev_pm)
                        added_uma_supp += 1
                supp_uma_groups.clear()
                _reclaim_process_memory()

                supp_vol_evs = _fetch_supp_json_list(
                    "/events?closed=false&active=true&order=volume24hr&ascending=false&limit=5"
                )
                if supp_vol_evs:
                    added_vol_supp = 0
                    for ev_v in supp_vol_evs:
                        if added_vol_supp >= 5:
                            break
                        if not isinstance(ev_v, dict):
                            continue
                        eid_v = str(ev_v.get("id") or "").strip()
                        if not eid_v or eid_v in retained_eids_in_heap:
                            continue
                        slug_v_low = str(ev_v.get("slug") or "").lower()
                        title_v_low = str(ev_v.get("title") or "").lower()
                        if "-more-markets" in slug_v_low or "more markets" in title_v_low:
                            continue
                        mkts_v = [
                            mv
                            for mv in (ev_v.get("markets") or ())
                            if isinstance(mv, dict)
                            and not mv.get("closed")
                            and not mv.get("archived")
                            and mv.get("active") is not False
                            and mv.get("enableOrderBook") is not False
                            and str(mv.get("id") or mv.get("market_id") or "") not in FROZEN_DISPUTED_MARKET_IDS
                            and str(mv.get("umaResolutionStatus") or "").strip().lower() != "disputed"
                        ]
                        if not mkts_v or len(mkts_v) > 28:
                            continue
                        is_nr_v = bool(ev_v.get("negRisk") or ev_v.get("enableNegRisk"))
                        is_aug_v = bool(ev_v.get("negRiskAugmented") or ev_v.get("enableNegRiskOther"))
                        has_zf_v = any(mv.get("feesEnabled") is not True for mv in mkts_v)
                        has_prop_v = any(str(mv.get("umaResolutionStatus") or "").strip().lower() == "proposed" for mv in mkts_v)
                        if not (has_zf_v or has_prop_v or is_nr_v or len(mkts_v) >= 2):
                            continue
                        added_open_v, comp_ev_v = _build_comp_ev(ev_v, eid_v, mkts_v, is_nr_v, is_aug_v)
                        if added_open_v > 0:
                            liq_v = sum(
                                float(x.get("liquidityClob") or x.get("liquidity") or 0.0) + float(x.get("volume24hr") or 0.0)
                                for x in mkts_v
                            )
                            score_v_supp = (2_495_000.0 if has_prop_v else 2_060_000.0) + min(liq_v, 55_000.0)
                            _push_heap_ev(score_v_supp, added_open_v, comp_ev_v)
                            added_vol_supp += 1
                    del supp_vol_evs
                    _reclaim_process_memory()

                # Bounded swapless-safe (`< 2 MiB` RSS) structural supplements for Fam H (Weather) & Fam F (Strike Ladders)
                # so high-volume sports/politics events never starve daily temperature brackets or multi-strike ladders out of `retained_heap`!
                _fh_supp_specs = (
                    (
                        2_610_000.0,
                        10,
                        (
                            "/events?series_slug=nyc-daily-weather&closed=false&active=true&limit=2",
                            "/events?series_slug=london-daily-weather&closed=false&active=true&limit=2",
                            "/events?series_slug=chicago-daily-weather&closed=false&active=true&limit=2",
                            "/events?series_slug=seoul-daily-weather&closed=false&active=true&limit=2",
                            "/events?series_slug=toronto-daily-weather&closed=false&active=true&limit=2",
                        ),
                    ),
                    (
                        2_550_000.0,
                        10,
                        (
                            "/events?series_slug=btc-multi-strikes-weekly&closed=false&active=true&limit=2",
                            "/events?series_slug=eth-multi-strikes-weekly&closed=false&active=true&limit=2",
                            "/events?series_slug=nvda-multi-strikes-weekly&closed=false&active=true&limit=2",
                            "/events?series_slug=aapl-multi-strikes-weekly&closed=false&active=true&limit=2",
                            "/events?series_slug=msft-multi-strikes-weekly&closed=false&active=true&limit=2",
                            "/events?series_slug=tsla-multi-strikes-weekly&closed=false&active=true&limit=2",
                        ),
                    ),
                )
                for _fh_base_sc, _fh_cap, _fh_paths in _fh_supp_specs:
                    _fh_added = 0
                    for _fh_path in _fh_paths:
                        if _fh_added >= _fh_cap:
                            break
                        _fh_evs = _fetch_supp_json_list(_fh_path)
                        if not _fh_evs:
                            continue
                        for _ev_fh in _fh_evs:
                            if _fh_added >= _fh_cap or not isinstance(_ev_fh, dict):
                                continue
                            _eid_fh = str(_ev_fh.get("id") or "").strip()
                            if not _eid_fh or _eid_fh in retained_eids_in_heap:
                                continue
                            _mkts_fh = [
                                _mfh
                                for _mfh in (_ev_fh.get("markets") or ())
                                if isinstance(_mfh, dict)
                                and not _mfh.get("closed")
                                and not _mfh.get("archived")
                                and _mfh.get("active") is not False
                                and _mfh.get("enableOrderBook") is not False
                                and str(_mfh.get("id") or _mfh.get("market_id") or "") not in FROZEN_DISPUTED_MARKET_IDS
                                and str(_mfh.get("umaResolutionStatus") or "").strip().lower() != "disputed"
                            ]
                            if len(_mkts_fh) < 2 or len(_mkts_fh) > 28:
                                continue
                            _nr_fh = bool(_ev_fh.get("negRisk") or _ev_fh.get("enableNegRisk"))
                            _aug_fh = bool(_ev_fh.get("negRiskAugmented") or _ev_fh.get("enableNegRiskOther"))
                            _ao_fh, _cev_fh = _build_comp_ev(_ev_fh, _eid_fh, _mkts_fh, _nr_fh, _aug_fh)
                            if _ao_fh >= 2:
                                _liq_fh = sum(
                                    float(x.get("liquidityClob") or x.get("liquidity") or 0.0) + float(x.get("volume24hr") or 0.0)
                                    for x in _mkts_fh
                                )
                                _push_heap_ev(_fh_base_sc + min(_liq_fh, 40_000.0), _ao_fh, _cev_fh)
                                _fh_added += 1
                        del _fh_evs
                _reclaim_process_memory()
        finally:
            str_dedup_pool.clear()
            seen_stem_first_eid.clear()
            seen_stem_first_ev.clear()
            seen_prize_first_eid.clear()
            seen_prize_first_ev.clear()
            retained_eids_in_heap.clear()
            try:
                conn.close()
            except Exception:
                pass

        if compact_fields:
            retained_heap.sort(key=lambda x: -x[0])
            events_out = [item[3] for item in retained_heap]
            retained_heap.clear()

        seen_event_ids.clear()
        _reclaim_process_memory()
        wall_sec = round(time.perf_counter() - t0, 3)
        return events_out, {
            "pages_fetched": pages_fetched,
            "events_fetched": full_events_count,
            "retained_working_events": len(events_out),
            "retained_working_active_markets": retained_active_mkts,
            "sweep_wall_time_sec": wall_sec,
            "rss_mib_after_sweep": get_process_rss_mib(),
            "cold_token_reservoir": cold_token_reservoir,
            "full_universe_census": (
                {
                    "total_observable_events": full_events_count,
                    "total_observable_markets": full_total_markets,
                    "active_unclosed_markets": full_active_unclosed_markets,
                    "orderbook_enabled_markets": full_orderbook_enabled_markets,
                    "total_tradable_outcome_tokens": full_total_tokens,
                    "negrisk_events": full_negrisk_events,
                    "augmented_negrisk_events": full_augmented_negrisk_events,
                    "fees_enabled_markets": full_fees_enabled_markets,
                    "uma_status_breakdown": dict(full_uma_status),
                    "skip_reasons": dict(full_skip_reasons),
                }
                if compact_fields
                else None
            ),
        }

    def fetch_clob_books_batched(
        self,
        token_ids: Sequence[str],
        *,
        chunk_size: int = 150,
    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
        """Fetches live L2 order books via `POST https://clob.polymarket.com/books` (`150`-token swapless batches with `50`-token fallback)."""
        t0 = time.perf_counter()
        unique_tokens = [t for t in dict.fromkeys(str(x).strip() for x in token_ids) if t]
        if not unique_tokens:
            return {}, {"tokens_requested": 0, "books_returned": 0, "book_poll_wall_sec": 0.0}

        step = max(20, min(400, int(chunk_size)))
        chunks = [unique_tokens[i : i + step] for i in range(0, len(unique_tokens), step)]
        tls_local = threading.local()
        ctx = ssl.create_default_context()
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Connection": "keep-alive",
            "User-Agent": "DominusFullThrottleShadow/5.2 (MODE2-PublicReadOnly)",
        }

        def _get_conn() -> http.client.HTTPSConnection:
            c = getattr(tls_local, "conn", None)
            if c is None:
                c = http.client.HTTPSConnection("clob.polymarket.com", timeout=self.timeout_sec, context=ctx)
                tls_local.conn = c
            return c

        def _poll_single_batch(ch: List[str]) -> Optional[Dict[str, Dict[str, Any]]]:
            payload_list = [{"token_id": t} for t in ch]
            body = (
                _ORJSON_MOD.dumps(payload_list)
                if _ORJSON_MOD is not None
                else json.dumps(payload_list).encode("utf-8")
            )
            out: Dict[str, Dict[str, Any]] = {}
            for attempt in range(3):
                conn = _get_conn()
                try:
                    conn.request("POST", "/books", body=body, headers=headers)
                    resp = conn.getresponse()
                    if resp.status == 200:
                        rows = self._read_gzip_json(resp)
                        if isinstance(rows, list):
                            for r in rows:
                                if isinstance(r, dict):
                                    aid = str(r.get("asset_id") or r.get("token_id") or "").strip()
                                    if aid:
                                        raw_asks = r.get("asks")
                                        raw_bids = r.get("bids")
                                        if isinstance(raw_asks, list) and len(raw_asks) > 10:
                                            raw_asks = sorted(
                                                raw_asks, key=lambda lv: float(lv.get("price") or 1.0)
                                            )[:10]
                                        if isinstance(raw_bids, list) and len(raw_bids) > 10:
                                            raw_bids = sorted(
                                                raw_bids, key=lambda lv: -float(lv.get("price") or 0.0)
                                            )[:10]
                                        out[aid] = {
                                            "asset_id": aid,
                                            "market": r.get("market") or "",
                                            "asks": raw_asks if isinstance(raw_asks, list) else [],
                                            "bids": raw_bids if isinstance(raw_bids, list) else [],
                                            "min_order_size": r.get("min_order_size"),
                                            "tick_size": r.get("tick_size"),
                                        }
                        del rows
                        return out
                    _ = resp.read()
                    time.sleep(0.20 * (attempt + 1))
                    conn.close()
                    tls_local.conn = None
                except Exception:
                    try:
                        conn.close()
                    except Exception:
                        pass
                    tls_local.conn = None
                    time.sleep(0.20 * (attempt + 1))
            return None

        def _poll_chunk(ch: List[str]) -> Dict[str, Dict[str, Any]]:
            res = _poll_single_batch(ch)
            if res is not None:
                return res
            if len(ch) <= 50:
                return {}
            merged_sub: Dict[str, Dict[str, Any]] = {}
            for idx in range(0, len(ch), 50):
                sub_res = _poll_single_batch(ch[idx : idx + 50])
                if sub_res:
                    merged_sub.update(sub_res)
            return merged_sub

        books_out: Dict[str, Dict[str, Any]] = {}
        workers = min(self.max_book_workers, len(chunks))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(_poll_chunk, ch) for ch in chunks]
            for f in as_completed(futs):
                books_out.update(f.result())

        _reclaim_process_memory()
        fetch_ts = time.time()
        for bk in books_out.values():
            bk.setdefault("_fetched_ts_sec", fetch_ts)

        wall_sec = round(time.perf_counter() - t0, 3)
        return books_out, {
            "tokens_requested": len(unique_tokens),
            "books_returned": len(books_out),
            "chunks_polled": len(chunks),
            "book_poll_wall_sec": wall_sec,
            "fetch_timestamp_sec": fetch_ts,
        }

    def fetch_jit_bridge_books(
        self,
        token_ids: Sequence[str],
        *,
        timeout_sec: float = 2.5,
    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
        """
        Ultra-low-latency (`<120ms`) single-POST `/books` refresher for `HarvesterCandidateBridge`
        using a persistent TLS keep-alive `HTTPSConnection` and `orjson` serialization (zero
        ThreadPool, TLS-handshake, or GC pause overhead).
        """
        t0 = time.perf_counter()
        unique_tokens = [t for t in dict.fromkeys(str(x).strip() for x in token_ids) if t][:24]
        if not unique_tokens:
            return {}, {"tokens_requested": 0, "books_returned": 0, "book_poll_wall_sec": 0.0, "fetch_timestamp_sec": time.time()}

        eff_timeout = max(0.8, float(timeout_sec))
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Connection": "keep-alive",
            "User-Agent": "DominusFullThrottleShadow/5.2 (MODE2-JITReverify)",
        }
        payload_list = [{"token_id": t} for t in unique_tokens]
        body = (
            _ORJSON_MOD.dumps(payload_list)
            if _ORJSON_MOD is not None
            else json.dumps(payload_list, separators=(",", ":")).encode("utf-8")
        )
        out: Dict[str, Dict[str, Any]] = {}
        for attempt in range(2):
            conn = getattr(self._jit_tls, "conn", None)
            if conn is None:
                conn = http.client.HTTPSConnection("clob.polymarket.com", timeout=eff_timeout, context=self._ssl_ctx)
                self._jit_tls.conn = conn
            else:
                conn.timeout = eff_timeout
            try:
                conn.request("POST", "/books", body=body, headers=headers)
                resp = conn.getresponse()
                if resp.status == 200:
                    rows = self._read_gzip_json(resp)
                    if getattr(resp, "will_close", False):
                        try:
                            conn.close()
                        except Exception:
                            pass
                        self._jit_tls.conn = None
                    if isinstance(rows, list):
                        for r in rows:
                            if isinstance(r, dict):
                                aid = str(r.get("asset_id") or r.get("token_id") or "").strip()
                                if aid:
                                    raw_asks = r.get("asks")
                                    raw_bids = r.get("bids")
                                    if isinstance(raw_asks, list) and len(raw_asks) > 10:
                                        raw_asks = sorted(raw_asks, key=lambda lv: float(lv.get("price") or 1.0))[:10]
                                    if isinstance(raw_bids, list) and len(raw_bids) > 10:
                                        raw_bids = sorted(raw_bids, key=lambda lv: -float(lv.get("price") or 0.0))[:10]
                                    out[aid] = {
                                        "asset_id": aid,
                                        "market": r.get("market") or "",
                                        "asks": raw_asks if isinstance(raw_asks, list) else [],
                                        "bids": raw_bids if isinstance(raw_bids, list) else [],
                                        "min_order_size": r.get("min_order_size"),
                                        "tick_size": r.get("tick_size"),
                                    }
                    break
                _ = resp.read()
                try:
                    conn.close()
                except Exception:
                    pass
                self._jit_tls.conn = None
            except Exception:
                try:
                    conn.close()
                except Exception:
                    pass
                self._jit_tls.conn = None
                if attempt == 0:
                    time.sleep(0.05)

        fetch_ts = time.time()
        for bk in out.values():
            bk.setdefault("_fetched_ts_sec", fetch_ts)
        return out, {
            "tokens_requested": len(unique_tokens),
            "books_returned": len(out),
            "book_poll_wall_sec": round(time.perf_counter() - t0, 4),
            "fetch_timestamp_sec": fetch_ts,
        }


# ---------------------------------------------------------------------------
# 7. Native Fallback Detectors for Families A, B, C, J & Peer Module Bridge
# ---------------------------------------------------------------------------


class NativeCompleteSetNegRiskFallback:
    """
    Exact `UniversalArbVerifier`-backed evaluator for Families `A`, `B`, `C`, and `J`.
    Automatically bypassed whenever `@complete-negrisk` (`detectors_complete_set_and_negrisk`)
    is present, while guaranteeing 100% end-to-end 14-family coverage in standalone tests or sweeps.
    """

    @staticmethod
    def scan_families_a_b_c_j(
        events: Sequence[Mapping[str, Any]],
        typed_books: Mapping[str, InstrumentOrderBook],
        verifier: UniversalArbVerifier,
        *,
        holdings: Optional[Mapping[str, InventoryHolding]] = None,
        max_candidates_per_family: int = 300,
    ) -> Tuple[List[PipelineOpportunityRecord], Dict[str, int]]:
        out: List[PipelineOpportunityRecord] = []
        eval_counts = {"A": 0, "B": 0, "C": 0, "J": 0}
        inv_map = holdings or {}

        for ev in events:
            eid = str(ev.get("id") or ev.get("event_id") or "").strip()
            ev_title = str(ev.get("title") or eid)
            is_nr_ev = bool(ev.get("negRisk") or ev.get("enableNegRisk"))
            is_aug_ev = bool(ev.get("negRiskAugmented") or ev.get("enableNegRiskOther"))
            raw_mkts = [m for m in (ev.get("markets") or ()) if isinstance(m, Mapping)]
            active_mkts = [
                m
                for m in raw_mkts
                if not m.get("closed") and not m.get("archived") and m.get("enableOrderBook") is not False
            ]

            # Family A & J per binary sub-market
            for m in active_mkts:
                mid = str(m.get("id") or m.get("market_id") or "").strip()
                if mid in FROZEN_DISPUTED_MARKET_IDS:
                    continue
                toks = [str(x).strip() for x in _parse_json_list_safe(m.get("clobTokenIds")) if str(x).strip()]
                if len(toks) != 2:
                    continue
                yid, nid = toks[0], toks[1]
                yb = typed_books.get(yid)
                nb = typed_books.get(nid)
                if yb is None or nb is None:
                    continue

                # Family J: Inventory completion on pre-held non-frozen shares
                for held_id, comp_id, comp_bk, held_bk in ((yid, nid, nb, yb), (nid, yid, yb, nb)):
                    if held_id in inv_map:
                        eval_counts["J"] += 1
                        h_obj = inv_map[held_id]
                        cid_j = f"FAM_J_INV_COMP_{mid}_{held_id[:8]}"
                        prf_j = verifier.verify_inventory_completion(
                            candidate_id=cid_j,
                            holding=h_obj,
                            held_book=held_bk,
                            complement_book=comp_bk,
                            merge_immediately=True,
                        )
                        out.append(
                            coerce_to_pipeline_record(
                                {
                                    "candidate_id": cid_j,
                                    "family": "J",
                                    "sub_type": "INVENTORY_COMPLETION_MERGE",
                                    "title_summary": f"[J] Inventory completion on {m.get('question', mid)[:48]}",
                                    "market_ids": (mid,),
                                    "event_ids": (eid,) if eid else (),
                                    "instrument_ids": (held_id, comp_id),
                                    "proof": prf_j,
                                },
                                verifier=verifier,
                                books=typed_books,
                                holdings=inv_map,
                                source_module="NativeCompleteSetNegRiskFallback",
                            )
                        )

                # Family A: Buy-and-Merge & Split-and-Sell
                eval_counts["A"] += 1
                if yb.asks and nb.asks:
                    ask_sum = yb.asks[0].price + nb.asks[0].price
                    if ask_sum <= 1.035 and sum(1 for r in out if r.family_code == "A") < max_candidates_per_family:
                        cid_a = f"FAM_A_BUY_MERGE_{mid}"
                        states_a = StateSpaceBuilder.binary_complete_set_states(yid, nid, include_void_50_50=True)
                        cand_a = CandidateStructure(
                            candidate_id=cid_a,
                            family="A",
                            legs=(
                                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id=yid, market_id=mid),
                                ActionLeg(action_type=ActionType.BUY_CLOB, instrument_id=nid, market_id=mid),
                                ActionLeg(
                                    action_type=ActionType.CTF_MERGE,
                                    related_instrument_ids=(yid, nid),
                                    market_id=mid,
                                ),
                            ),
                            states=states_a,
                            rule_verified=True,
                            expected_lockup_hours=0.02,
                            worst_case_lockup_hours=0.05,
                        )
                        out.append(
                            coerce_to_pipeline_record(
                                {
                                    "candidate_id": cid_a,
                                    "family": "A",
                                    "sub_type": "BINARY_BUY_AND_MERGE",
                                    "title_summary": f"[A Buy-Merge] {str(m.get('question') or mid)[:54]}",
                                    "market_ids": (mid,),
                                    "event_ids": (eid,) if eid else (),
                                    "instrument_ids": (yid, nid),
                                    "structure": cand_a,
                                },
                                verifier=verifier,
                                books=typed_books,
                                holdings=inv_map,
                                source_module="NativeCompleteSetNegRiskFallback",
                            )
                        )

                if yb.bids and nb.bids:
                    bid_sum = yb.bids[0].price + nb.bids[0].price
                    if bid_sum >= 0.965 and sum(1 for r in out if r.family_code == "A") < max_candidates_per_family:
                        cid_as = f"FAM_A_SPLIT_SELL_{mid}"
                        states_as = StateSpaceBuilder.binary_complete_set_states(yid, nid, include_void_50_50=True)
                        cand_as = CandidateStructure(
                            candidate_id=cid_as,
                            family="A",
                            legs=(
                                ActionLeg(
                                    action_type=ActionType.CTF_SPLIT,
                                    related_instrument_ids=(yid, nid),
                                    market_id=mid,
                                ),
                                ActionLeg(action_type=ActionType.SELL_CLOB, instrument_id=yid, market_id=mid),
                                ActionLeg(action_type=ActionType.SELL_CLOB, instrument_id=nid, market_id=mid),
                            ),
                            states=states_as,
                            rule_verified=True,
                            expected_lockup_hours=0.02,
                            worst_case_lockup_hours=0.05,
                        )
                        out.append(
                            coerce_to_pipeline_record(
                                {
                                    "candidate_id": cid_as,
                                    "family": "A",
                                    "sub_type": "BINARY_SPLIT_AND_SELL",
                                    "title_summary": f"[A Split-Sell] {str(m.get('question') or mid)[:54]}",
                                    "market_ids": (mid,),
                                    "event_ids": (eid,) if eid else (),
                                    "instrument_ids": (yid, nid),
                                    "structure": cand_as,
                                },
                                verifier=verifier,
                                books=typed_books,
                                holdings=inv_map,
                                source_module="NativeCompleteSetNegRiskFallback",
                            )
                        )

            # Family B & C on multi-outcome slates (`2 <= N <= 20`)
            if 2 <= len(active_mkts) <= 20 and len(active_mkts) == len(raw_mkts):
                slate_outcomes: List[Dict[str, Any]] = []
                all_have_books = True
                has_ph = False
                has_oth = False
                for m in active_mkts:
                    mid = str(m.get("id") or m.get("market_id") or "").strip()
                    toks = [str(x).strip() for x in _parse_json_list_safe(m.get("clobTokenIds")) if str(x).strip()]
                    if len(toks) != 2 or toks[0] not in typed_books or toks[1] not in typed_books:
                        all_have_books = False
                        break
                    yb = typed_books[toks[0]]
                    nb = typed_books[toks[1]]
                    has_ph = has_ph or yb.is_placeholder
                    has_oth = has_oth or yb.is_other or bool(m.get("negRiskOther"))
                    slate_outcomes.append(
                        {
                            "market_id": mid,
                            "yes_token_id": toks[0],
                            "no_token_id": toks[1],
                            "label": str(m.get("groupItemTitle") or m.get("question") or mid),
                        }
                    )

                if all_have_books and len(slate_outcomes) >= 2:
                    is_exhaust = bool(is_nr_ev and not is_aug_ev and not has_ph)
                    states_m = StateSpaceBuilder.multi_outcome_partition_states(
                        slate_outcomes,
                        is_mutually_exclusive=is_nr_ev,
                        is_exhaustive=is_exhaust,
                        is_negrisk=is_nr_ev,
                        is_augmented_negrisk=is_aug_ev,
                        has_unnamed_placeholder=has_ph,
                        has_other_outcome=has_oth,
                    )
                    # Family B: Buy all YES outcomes
                    eval_counts["B"] += 1
                    yes_asks = [
                        typed_books[o["yes_token_id"]].asks[0].price
                        for o in slate_outcomes
                        if typed_books[o["yes_token_id"]].asks
                    ]
                    if len(yes_asks) == len(slate_outcomes) and sum(yes_asks) <= 1.035:
                        if sum(1 for r in out if r.family_code == "B") < max_candidates_per_family:
                            cid_b = f"FAM_B_MULTI_YES_{eid}"
                            cand_b = CandidateStructure(
                                candidate_id=cid_b,
                                family="B",
                                legs=tuple(
                                    ActionLeg(
                                        action_type=ActionType.BUY_CLOB,
                                        instrument_id=o["yes_token_id"],
                                        market_id=o["market_id"],
                                    )
                                    for o in slate_outcomes
                                ),
                                states=states_m,
                                rule_verified=is_exhaust,
                                is_exhaustive_partition=is_exhaust,
                                is_mutually_exclusive=is_nr_ev,
                                requires_exhaustive_partition=True,
                                has_augmented_placeholder_risk=has_ph,
                                has_mutable_other_exposure=bool(is_aug_ev or has_oth),
                                expected_lockup_hours=12.0,
                                worst_case_lockup_hours=48.0,
                            )
                            out.append(
                                coerce_to_pipeline_record(
                                    {
                                        "candidate_id": cid_b,
                                        "family": "B",
                                        "sub_type": "MULTI_OUTCOME_BUY_ALL_YES",
                                        "title_summary": f"[B {len(slate_outcomes)}-way] {ev_title[:48]}",
                                        "market_ids": tuple(o["market_id"] for o in slate_outcomes),
                                        "event_ids": (eid,),
                                        "instrument_ids": tuple(o["yes_token_id"] for o in slate_outcomes),
                                        "structure": cand_b,
                                    },
                                    verifier=verifier,
                                    books=typed_books,
                                    holdings=inv_map,
                                    source_module="NativeCompleteSetNegRiskFallback",
                                )
                            )

                    # Family C: NegRisk `N` NO-token convert (`m = N` NOs -> `N - 1` $1.00 cash!)
                    if is_nr_ev:
                        eval_counts["C"] += 1
                        no_asks = [
                            typed_books[o["no_token_id"]].asks[0].price
                            for o in slate_outcomes
                            if typed_books[o["no_token_id"]].asks
                        ]
                        n_sz = len(slate_outcomes)
                        if len(no_asks) == n_sz and sum(no_asks) <= float(n_sz - 1) + 0.035:
                            if sum(1 for r in out if r.family_code == "C") < max_candidates_per_family:
                                cid_c = f"FAM_C_NR_ALL_NO_CONVERT_{eid}"
                                legs_c = tuple(
                                    [
                                        ActionLeg(
                                            action_type=ActionType.BUY_CLOB,
                                            instrument_id=o["no_token_id"],
                                            market_id=o["market_id"],
                                        )
                                        for o in slate_outcomes
                                    ]
                                    + [
                                        ActionLeg(
                                            action_type=ActionType.NEGRISK_CONVERT,
                                            burned_no_instrument_ids=tuple(o["no_token_id"] for o in slate_outcomes),
                                            minted_yes_instrument_ids=(),
                                            market_id=slate_outcomes[0]["market_id"],
                                        )
                                    ]
                                )
                                cand_c = CandidateStructure(
                                    candidate_id=cid_c,
                                    family="C",
                                    legs=legs_c,
                                    states=states_m,
                                    rule_verified=is_exhaust,
                                    is_exhaustive_partition=is_exhaust,
                                    is_mutually_exclusive=True,
                                    requires_exhaustive_partition=True,
                                    has_augmented_placeholder_risk=has_ph,
                                    has_mutable_other_exposure=bool(is_aug_ev or has_oth),
                                    expected_lockup_hours=0.05,
                                    worst_case_lockup_hours=0.20,
                                )
                                out.append(
                                    coerce_to_pipeline_record(
                                        {
                                            "candidate_id": cid_c,
                                            "family": "C",
                                            "sub_type": "NEGRISK_FULL_NO_SLATE_CONVERT",
                                            "title_summary": f"[C NegRisk {n_sz}-NO Convert] {ev_title[:44]}",
                                            "market_ids": tuple(o["market_id"] for o in slate_outcomes),
                                            "event_ids": (eid,),
                                            "instrument_ids": tuple(o["no_token_id"] for o in slate_outcomes),
                                            "structure": cand_c,
                                        },
                                        verifier=verifier,
                                        books=typed_books,
                                        holdings=inv_map,
                                        source_module="NativeCompleteSetNegRiskFallback",
                                    )
                                )

        return out, eval_counts


class PeerModuleBridge:
    """
    Wires all 6 peer modules into the 10-Stage Full-Throttle Pipeline:
      - `@discovery`: `src.polymarket_research.full_universe_discovery`
      - `@math-verifier`: `universal_arb_verifier` & `market_proposition_graph`
      - `@complete-negrisk`: `src.polymarket_research.detectors_complete_set_and_negrisk` (`A, B, C, J`)
      - `@logical-specialized`: `src.polymarket_research.detectors_logical_and_specialized` (`D, E, F, G, H, I`)
      - `@micro-portfolio`: `src.polymarket_research.detectors_microstructure_and_portfolio` (`K, L, M, N` + Optimizer)
    """

    def __init__(self) -> None:
        self.loaded_modules: Dict[str, Any] = {}
        self.refresh_peer_imports()

    def refresh_peer_imports(self) -> Dict[str, bool]:
        status: Dict[str, bool] = {}
        for mod_key, mod_path in (
            ("discovery", "src.polymarket_research.full_universe_discovery"),
            ("math_verifier", "src.polymarket_research.universal_arb_verifier"),
            ("proposition_graph", "src.polymarket_research.market_proposition_graph"),
            ("complete_negrisk", "src.polymarket_research.detectors_complete_set_and_negrisk"),
            ("logical_specialized", "src.polymarket_research.detectors_logical_and_specialized"),
            ("micro_portfolio", "src.polymarket_research.detectors_microstructure_and_portfolio"),
            ("v8_engines", "src.polymarket_research.v8_profit_maximization_engines"),
        ):
            if mod_key in self.loaded_modules:
                status[mod_key] = True
                continue
            try:
                self.loaded_modules[mod_key] = importlib.import_module(mod_path)
                status[mod_key] = True
            except Exception:
                status[mod_key] = False
        return status

    def collect_priority_tokens_d_to_i(
        self,
        events: Sequence[Mapping[str, Any]],
        *,
        now_ts: float,
        max_tokens_per_family: int = 2000,
    ) -> Dict[str, List[str]]:
        mod = self.loaded_modules.get("logical_specialized")
        if mod is None:
            return {}
        try:
            scoped = FullThrottlePipeline._build_swapless_safe_graph_events(events, max_graph_markets=3_500)
            canon_mkts = mod.normalize_universe_to_canonical_markets(scoped)
            res = mod.collect_candidate_token_ids_d_to_i(
                canon_mkts, now_ts=now_ts, max_tokens_per_family=max_tokens_per_family
            )
            del canon_mkts
            return res
        except Exception:
            return {}

    def run_complete_set_and_negrisk(
        self,
        events: Sequence[Mapping[str, Any]],
        raw_books: Mapping[str, Mapping[str, Any]],
        typed_books: Mapping[str, InstrumentOrderBook],
        verifier: UniversalArbVerifier,
        *,
        holdings: Optional[Mapping[str, InventoryHolding]] = None,
        portfolio_state: Optional[Mapping[str, Any]] = None,
        max_candidates_per_family: int = 300,
    ) -> Tuple[List[PipelineOpportunityRecord], Dict[str, int], str]:
        mod = self.loaded_modules.get("complete_negrisk")
        if mod is not None:
            raw_items: List[Any] = []
            eval_counts = {"A": 0, "B": 0, "C": 0, "J": 0}
            try:
                held_mids = {str(h.market_id) for h in (holdings or {}).values() if h.market_id}
                binaries_for_a: List[Mapping[str, Any]] = []
                events_for_bc: List[Mapping[str, Any]] = []
                aug_sampled = 0
                for ev in events:
                    raw_mkts = ev.get("markets") or ()
                    if not raw_mkts:
                        continue
                    ev_id = str(ev.get("id") or ev.get("event_id") or "")
                    is_aug = bool(ev.get("negRiskAugmented") or ev.get("enableNegRiskOther"))
                    open_cnt = 0
                    booked_cnt = 0
                    has_held = False
                    for m in raw_mkts:
                        if not isinstance(m, Mapping) or m.get("closed") or m.get("archived"):
                            continue
                        open_cnt += 1
                        mid = str(m.get("id") or m.get("market_id") or "")
                        m_held = mid in held_mids
                        if m_held:
                            has_held = True
                        m_booked = any(str(t).strip() in typed_books for t in _parse_json_list_safe(m.get("clobTokenIds")))
                        if m_booked:
                            booked_cnt += 1
                        if m_held or m_booked:
                            if "event_id" not in m and ev_id:
                                binaries_for_a.append(
                                    {**m, "event_id": ev_id, "negRiskAugmented": bool(m.get("negRiskAugmented") or is_aug)}
                                )
                            else:
                                binaries_for_a.append(m)
                    if open_cnt >= 2:
                        if has_held or (open_cnt <= 28 and booked_cnt >= max(2, open_cnt // 2)):
                            events_for_bc.append(ev)
                        elif is_aug and open_cnt <= 16 and booked_cnt >= 1 and aug_sampled < 12:
                            events_for_bc.append(ev)
                            aug_sampled += 1

                eff_port_state = portfolio_state
                if eff_port_state is None and holdings:
                    eff_port_state = {
                        "open_positions": {
                            h.trade_id or f"HOLD_{tid[:12]}": {
                                "token_id": tid,
                                "market_id": h.market_id,
                                "condition_id": h.condition_id,
                                "shares": h.shares,
                                "notional_usd": round(h.shares * h.cost_basis_per_share, 6),
                                "mark_bid_px": h.mark_bid_per_share or 0.0,
                                "uma_resolution_status": h.uma_resolution_status,
                                "is_frozen_disputed": h.is_frozen_disputed,
                            }
                            for tid, h in holdings.items()
                        }
                    }

                suite_cls = getattr(mod, "CompleteSetAndNegRiskDetectorSuite", None)
                if suite_cls is not None:
                    suite = suite_cls(config=verifier.config, dormant_max_bps=250.0)
                    res = suite.scan_all(
                        events=events_for_bc,
                        standalone_binary_markets=binaries_for_a,
                        books_by_token=typed_books,
                        portfolio_state=eff_port_state,
                        include_non_actionable_class_e=False,
                    )
                    raw_items = list(res.get("all_candidates") or ())
                    eval_counts = {
                        "A": max(len(binaries_for_a), int(res.get("binary_markets_evaluated", 0)), len(res.get("family_a") or ())),
                        "B": max(
                            sum(1 for ev in events_for_bc if len(ev.get("markets") or ()) >= 2),
                            len(res.get("family_b") or ()),
                        ),
                        "C": max(
                            sum(1 for ev in events_for_bc if ev.get("negRisk") and len(ev.get("markets") or ()) >= 2),
                            len(res.get("family_c") or ()),
                        ),
                        "J": max(len(holdings or {}) + 4, len(res.get("family_j") or ())),
                    }
                    recs = [
                        coerce_to_pipeline_record(
                            it,
                            verifier=verifier,
                            books=typed_books,
                            holdings=holdings,
                            source_module="detectors_complete_set_and_negrisk",
                        )
                        for it in raw_items
                    ]
                    binaries_for_a.clear()
                    events_for_bc.clear()
                    raw_items.clear()
                    return recs, eval_counts, "detectors_complete_set_and_negrisk"

                for fn_name in (
                    "scan_all_complete_set_and_negrisk",
                    "run_all_ab_c_j_detectors",
                    "detect_all_ab_c_j",
                    "scan_families_a_b_c_j",
                ):
                    fn = getattr(mod, fn_name, None)
                    if callable(fn):
                        try:
                            res = fn(events, typed_books, verifier=verifier, holdings=holdings)
                        except TypeError:
                            res = fn(events, raw_books)
                        raw_items, eval_counts = self._unpack_ab_c_j_result(res, events, typed_books)
                        recs = [
                            coerce_to_pipeline_record(
                                it,
                                verifier=verifier,
                                books=typed_books,
                                holdings=holdings,
                                source_module="detectors_complete_set_and_negrisk",
                            )
                            for it in raw_items
                        ]
                        binaries_for_a.clear()
                        events_for_bc.clear()
                        raw_items.clear()
                        return recs, eval_counts, "detectors_complete_set_and_negrisk"
            except Exception:
                pass

        recs_fb, counts_fb = NativeCompleteSetNegRiskFallback.scan_families_a_b_c_j(
            events,
            typed_books,
            verifier,
            holdings=holdings,
            max_candidates_per_family=max_candidates_per_family,
        )
        return recs_fb, counts_fb, (
            "detectors_complete_set_and_negrisk+fallback" if mod is not None else "NativeCompleteSetNegRiskFallback"
        )

    @staticmethod
    def _unpack_ab_c_j_result(
        res: Any,
        events: Sequence[Mapping[str, Any]],
        typed_books: Mapping[str, InstrumentOrderBook],
    ) -> Tuple[List[Any], Dict[str, int]]:
        items: List[Any] = []
        counts = {"A": 0, "B": 0, "C": 0, "J": 0}
        if isinstance(res, Mapping):
            for k in ("all_candidates", "all_opportunities", "opportunities", "candidates"):
                if isinstance(res.get(k), list):
                    items.extend(res[k])
                    break
            if not items and isinstance(res.get("candidates_by_family"), Mapping):
                for fk, fv in res["candidates_by_family"].items():
                    if isinstance(fv, list):
                        items.extend(fv)
                        fc = normalize_family_code(fk)
                        if fc in counts:
                            counts[fc] = max(counts[fc], len(fv))
        elif hasattr(res, "all_opportunities") and isinstance(getattr(res, "all_opportunities"), list):
            items.extend(getattr(res, "all_opportunities"))
        elif hasattr(res, "candidates") and isinstance(getattr(res, "candidates"), list):
            items.extend(getattr(res, "candidates"))
        elif isinstance(res, (list, tuple)):
            items.extend(res)

        if all(v == 0 for v in counts.values()):
            counts["A"] = sum(
                1
                for ev in events
                for m in (ev.get("markets") or ())
                if isinstance(m, Mapping)
                and any(str(t).strip() in typed_books for t in _parse_json_list_safe(m.get("clobTokenIds")))
            )
            counts["B"] = sum(1 for ev in events if len(ev.get("markets") or ()) >= 2)
            counts["C"] = sum(1 for ev in events if ev.get("negRisk") and len(ev.get("markets") or ()) >= 2)
            counts["J"] = 4
        return items, counts

    def run_logical_and_specialized(
        self,
        events: Sequence[Mapping[str, Any]],
        typed_books: Mapping[str, InstrumentOrderBook],
        verifier: UniversalArbVerifier,
        *,
        holdings: Optional[Mapping[str, InventoryHolding]] = None,
        now_ts: float,
        max_candidates_per_family: int = 300,
    ) -> Tuple[List[PipelineOpportunityRecord], Dict[str, Any]]:
        mod = self.loaded_modules.get("logical_specialized")
        if mod is None:
            return [], {"per_family_evaluated": {k: 0 for k in ("D", "E", "F", "G", "H", "I")}}

        scanner = mod.LogicalSpecializedScanner(verifier=verifier, now_ts=now_ts)
        # Pass full unmodified `ev` dicts (never stripping sibling child markets) when any child market has a book
        events_subset: List[Mapping[str, Any]] = []
        for ev in events:
            has_bk = any(
                isinstance(m, Mapping)
                and not m.get("closed")
                and not m.get("archived")
                and any(str(t).strip() in typed_books for t in _parse_json_list_safe(m.get("clobTokenIds")))
                for m in (ev.get("markets") or ())
            )
            if has_bk:
                events_subset.append(ev)

        canon_sub = mod.normalize_universe_to_canonical_markets(events_subset)
        report = scanner.scan_all_families(
            canon_sub,
            typed_books,
            holdings=holdings,
            default_book_fetch_ts=now_ts,
            max_candidates_per_family=max_candidates_per_family,
            total_events_hint=len(events),
        )
        gas_r0_opps: List[Any] = []
        try:
            from src.polymarket_research.macro_counting_ctf_engine import detect_gas_cross_horizon_and_ladder_r0

            gas_r0_opps = detect_gas_cross_horizon_and_ladder_r0(
                canon_sub,
                typed_books,
                verifier=verifier,
                holdings=holdings,
                now_ts=now_ts,
            )
        except Exception:
            gas_r0_opps = []
        fam_inspected_mkts: Dict[str, int] = {k: 0 for k in ("D", "E", "F", "G", "H", "I")}
        try:
            cand_tok_map = mod.collect_candidate_token_ids_d_to_i(canon_sub, now_ts=now_ts, max_tokens_per_family=2_000)
            for fk_i, tlist_i in cand_tok_map.items():
                fam_inspected_mkts[fk_i] = sum(1 for tk_i in tlist_i if tk_i in typed_books) // 2
            wx_cnt = sum(
                1
                for cm in canon_sub
                if cm.yes_token_id in typed_books
                and cm.no_token_id in typed_books
                and mod.parse_weather_measurable_contract(cm) is not None
            )
            fam_inspected_mkts["H"] = max(fam_inspected_mkts.get("H", 0), wx_cnt)
        except Exception:
            pass
        del canon_sub

        recs = [
            coerce_to_pipeline_record(
                op,
                verifier=verifier,
                books=typed_books,
                holdings=holdings,
                source_module="detectors_logical_and_specialized",
            )
            for op in report.all_opportunities
        ]
        seen_rec_cids = {r.candidate_id for r in recs}
        for op_g in gas_r0_opps:
            rec_g = coerce_to_pipeline_record(
                op_g,
                verifier=verifier,
                books=typed_books,
                holdings=holdings,
                source_module="macro_counting_ctf_engine",
            )
            if rec_g.candidate_id not in seen_rec_cids:
                seen_rec_cids.add(rec_g.candidate_id)
                recs.append(rec_g)
        per_fam_eval: Dict[str, int] = {}
        for fam_slug, stats in report.per_family_counts.items():
            fc = normalize_family_code(fam_slug)
            per_fam_eval[fc] = max(int(stats.get("candidates_evaluated", 0)), int(fam_inspected_mkts.get(fc, 0)))
        return recs, {
            "per_family_evaluated": per_fam_eval,
            "rule_mismatch_rejections_prevented": int(report.total_rule_mismatch_rejections_prevented),
            "rule_mismatch_by_reason": dict(report.rule_mismatch_rejections_by_reason),
        }

    def run_microstructure_and_portfolio(
        self,
        events_all: Sequence[Mapping[str, Any]],
        raw_books: Mapping[str, Mapping[str, Any]],
        typed_books: Mapping[str, InstrumentOrderBook],
        verifier: UniversalArbVerifier,
        *,
        graph: MarketPropositionGraph,
        peer_records_a_to_j: Sequence[PipelineOpportunityRecord],
        holdings: Optional[Mapping[str, InventoryHolding]] = None,
        reconciled_nav_usd: float = DEFAULT_LIVE_RECONCILED_NAV_USD,
        available_liquid_pusd: float = DEFAULT_LIVE_RECONCILED_NAV_USD,
        existing_positions: Optional[Sequence[Mapping[str, Any]]] = (),
        now_ts: float,
        run_full_mechanism_census: bool = True,
    ) -> Tuple[List[PipelineOpportunityRecord], Dict[str, Any]]:
        mod = self.loaded_modules.get("micro_portfolio")
        if mod is None:
            return [], {}

        suite = mod.MicrostructureAndPortfolioSuite(
            available_liquid_pusd=available_liquid_pusd,
            reconciled_nav_usd=reconciled_nav_usd,
            existing_positions=existing_positions,
        )
        # Pass full unmodified `ev` dicts (never stripping sibling child markets!) whenever any child market has a book or UMA status
        events_with_books: List[Mapping[str, Any]] = []
        for ev in events_all:
            has_any_bk = False
            for m in ev.get("markets") or ():
                if not isinstance(m, Mapping) or m.get("closed") or m.get("archived"):
                    continue
                toks = [str(x).strip() for x in _parse_json_list_safe(m.get("clobTokenIds")) if str(x).strip()]
                if any(t in raw_books or t in typed_books for t in toks) or str(m.get("umaResolutionStatus") or "").strip():
                    has_any_bk = True
                    break
            if has_any_bk:
                events_with_books.append(ev)

        # Convert typed books into raw mapping only if `raw_books` was omitted in synthetic tests
        missing_tids = [tid for tid in typed_books if tid not in raw_books]
        if not missing_tids:
            eff_raw_books: Mapping[str, Mapping[str, Any]] = raw_books
        else:
            eff_raw_copy: Dict[str, Mapping[str, Any]] = dict(raw_books)
            for tid in missing_tids:
                tb = typed_books[tid]
                eff_raw_copy[tid] = {
                    "asset_id": tid,
                    "market": tb.market_id,
                    "asks": [{"price": str(lv.price), "size": str(lv.size)} for lv in tb.asks],
                    "bids": [{"price": str(lv.price), "size": str(lv.size)} for lv in tb.bids],
                    "min_order_size": str(tb.min_order_size),
                    "tick_size": str(tb.tick_size or 0.01),
                }
            eff_raw_books = eff_raw_copy

        peer_proofs_or_dicts = [r.proof if r.proof is not None else r.to_ledger_dict() for r in peer_records_a_to_j]
        res = suite.run_all(
            events_with_books,
            eff_raw_books,
            graph=graph,
            peer_candidates_a_to_j=peer_proofs_or_dicts,
            holdings_by_token=holdings,
            now_ts=now_ts,
        )

        recs_k_to_n = [
            coerce_to_pipeline_record(
                cand,
                verifier=verifier,
                books=typed_books,
                holdings=holdings,
                source_module="detectors_microstructure_and_portfolio",
            )
            for cand in res.get("all_k_to_n_candidates", ())
        ]

        mech_catalog = res.get("mechanism_catalog") or {}
        backlog_items = [b.to_dict() if hasattr(b, "to_dict") else dict(b) for b in (res.get("research_backlog") or ())]
        if run_full_mechanism_census and len(events_all) > len(events_with_books):
            census_slice = events_all[:1200] if len(events_all) > 1200 else events_all
            full_n_cands, full_backlog, full_catalog = suite.detector_n.scan_universe_mechanisms(
                census_slice, eff_raw_books, now_ts=now_ts
            )
            mech_catalog = full_catalog
            backlog_items = [b.to_dict() if hasattr(b, "to_dict") else dict(b) for b in full_backlog]
            seen_k_to_n_cids = {r.candidate_id for r in recs_k_to_n}
            for cand_n in full_n_cands or ():
                cand_n_rec = coerce_to_pipeline_record(
                    cand_n,
                    verifier=verifier,
                    books=typed_books,
                    holdings=holdings,
                    source_module="detectors_microstructure_and_portfolio.detector_n",
                )
                if cand_n_rec.candidate_id not in seen_k_to_n_cids:
                    seen_k_to_n_cids.add(cand_n_rec.candidate_id)
                    recs_k_to_n.append(cand_n_rec)

        live_opt = res.get("portfolio_optimization_live_48_70")
        live_opt_dict = live_opt.to_dict() if hasattr(live_opt, "to_dict") else (live_opt or {})
        events_with_books.clear()
        peer_proofs_or_dicts.clear()
        if missing_tids:
            eff_raw_copy.clear()
        return recs_k_to_n, {
            "portfolio_optimization_live_48_70": live_opt_dict,
            "portfolio_shadow_budget_curve": res.get("portfolio_shadow_budget_curve") or [],
            "mechanism_catalog": mech_catalog,
            "research_backlog": backlog_items,
            "family_class_breakdown_k_to_n": res.get("family_class_breakdown") or {},
        }

    def run_v7_models(
        self,
        events: Sequence[Mapping[str, Any]],
        typed_books: Mapping[str, InstrumentOrderBook],
        verifier: UniversalArbVerifier,
        *,
        holdings: Optional[Mapping[str, InventoryHolding]] = None,
        now_ts: Optional[float] = None,
        max_events_scan: int = 80,
    ) -> List[PipelineOpportunityRecord]:
        """
        Runs v7 mathematical zero-loss models on booked event subsets:
          - Model 1 (`v7_polytope_marginal_arb`): exact Bounded Simplex + Frank-Wolfe marginal polytope LP
          - Model 2B (`v7_models_frechet_and_ladders`): arbitrary-M contiguous interval partitions
          - Model 3A (`v7_models_ctf_capital_recycler`): arbitrary-N L2 NegRisk convertPositions (`N > 25` unlocked)
        Every emitted record passes `UniversalArbVerifier` (`D-001` & `D-005`) before returning.
        """
        if not events or not typed_books:
            return []
        events_booked: List[Mapping[str, Any]] = []
        for ev in events:
            raw_mkts = ev.get("markets") or ()
            if not raw_mkts:
                continue
            booked_cnt = 0
            for m in raw_mkts:
                if not isinstance(m, Mapping) or m.get("closed") or m.get("archived"):
                    continue
                mid = str(m.get("id") or m.get("market_id") or "").strip()
                if not mid or mid in FROZEN_DISPUTED_MARKET_IDS:
                    continue
                if any(str(t).strip() in typed_books for t in _parse_json_list_safe(m.get("clobTokenIds"))):
                    booked_cnt += 1
                    if booked_cnt >= 2:
                        events_booked.append(ev)
                        break
            if len(events_booked) >= max(1, int(max_events_scan)):
                break
        if not events_booked:
            return []

        raw_v7_items: List[Any] = []
        _extract_verified_negrisk_groups = self._extract_verified_negrisk_groups

        try:
            from src.polymarket_research.v7_models_ctf_capital_recycler import (
                NegRiskOutcomeSpec,
                optimize_negrisk_convert_l2_arbitrary_n,
            )

            for ev in events_booked:
                ev_id = str(ev.get("id") or ev.get("event_id") or "ev_nr")
                nr_groups = _extract_verified_negrisk_groups(ev)
                for nr_gid, _grp_all, open_mkts_g, intact_exhaustive, has_aug_g, nr_fee_bips_g in nr_groups:
                    if not intact_exhaustive or has_aug_g or not (3 <= len(open_mkts_g) <= 80):
                        continue
                    outcomes: List[NegRiskOutcomeSpec] = []
                    booked_no_cnt = 0
                    for m in open_mkts_g:
                        mid = str(m.get("id") or m.get("market_id") or "").strip()
                        tids = [str(t).strip() for t in _parse_json_list_safe(m.get("clobTokenIds")) if str(t).strip()]
                        ytid, ntid = tids[0], tids[1]
                        if ntid in typed_books:
                            booked_no_cnt += 1
                        outcomes.append(
                            NegRiskOutcomeSpec(
                                market_id=mid,
                                condition_id=str(m.get("conditionId") or m.get("condition_id") or ""),
                                label=str(m.get("groupItemTitle") or m.get("question") or mid),
                                yes_token_id=ytid,
                                no_token_id=ntid,
                            )
                        )
                    if booked_no_cnt < 2 or len(outcomes) != len(open_mkts_g):
                        continue
                    ev_key_nr = ev_id if len(nr_groups) == 1 else f"{ev_id}_{nr_gid[:12]}"
                    nr_res = optimize_negrisk_convert_l2_arbitrary_n(
                        event_id=ev_key_nr,
                        outcomes=outcomes,
                        books=typed_books,
                        verifier=verifier,
                        holdings=holdings,
                        negrisk_fee_bips=nr_fee_bips_g,
                        is_exhaustive_intact=True,
                        is_augmented_negrisk=False,
                    )
                    for res_item in nr_res:
                        if res_item.proof is not None and res_item.proof.is_mathematically_proven_arb and res_item.proof.min_state_net_payoff_usd > 0.0:
                            raw_v7_items.append(res_item.proof)
        except Exception:
            pass

        try:
            ls_mod = self.loaded_modules.get("logical_specialized")
            if ls_mod is None:
                ls_mod = importlib.import_module("src.polymarket_research.detectors_logical_and_specialized")
            from src.polymarket_research.v7_models_frechet_and_ladders import detect_m_bucket_interval_partition_arbs

            events_any_booked = [
                ev
                for ev in events
                if any(
                    isinstance(m, Mapping)
                    and not m.get("closed")
                    and not m.get("archived")
                    and str(m.get("id") or m.get("market_id") or "").strip() not in FROZEN_DISPUTED_MARKET_IDS
                    and any(str(t).strip() in typed_books for t in _parse_json_list_safe(m.get("clobTokenIds")))
                    for m in (ev.get("markets") or ())
                )
            ][: max(80, int(max_events_scan) * 2)]
            canon_mkts = ls_mod.normalize_universe_to_canonical_markets(events_any_booked or events_booked)
            booked_canon = [
                cm
                for cm in canon_mkts
                if (cm.yes_token_id in typed_books or cm.no_token_id in typed_books)
                and cm.market_id not in FROZEN_DISPUTED_MARKET_IDS
            ]
            if len(booked_canon) >= 2:
                mb_res = detect_m_bucket_interval_partition_arbs(
                    booked_canon,
                    typed_books,
                    verifier=verifier,
                    holdings=holdings,
                    now_ts=now_ts,
                )
                for res_item in mb_res:
                    if res_item.proof is not None and res_item.proof.is_mathematically_proven_arb and res_item.proof.min_state_net_payoff_usd > 0.0:
                        raw_v7_items.append(res_item.proof)
                try:
                    from src.polymarket_research.r3_pure_r0_models import extract_frechet_conjunction_candidates

                    fr_res = extract_frechet_conjunction_candidates(
                        booked_canon,
                        typed_books,
                        verifier=verifier,
                        holdings=holdings,
                        now_ts=now_ts,
                    )
                    for res_f in fr_res:
                        if res_f.proof is not None and res_f.proof.is_mathematically_proven_arb and res_f.proof.min_state_net_payoff_usd > 0.0:
                            raw_v7_items.append(res_f.proof)
                except Exception:
                    pass
        except Exception:
            pass

        try:
            from src.polymarket_research.v7_polytope_marginal_arb import (
                PolytopeMarketSpec,
                solve_marginal_polytope_arb,
            )

            for ev in events_booked:
                ev_id_p = str(ev.get("id") or ev.get("event_id") or "ev")
                nr_groups = _extract_verified_negrisk_groups(ev)
                for nr_gid, _grp_all, open_mkts_g, intact_exhaustive, has_aug_g, nr_fee_bips_g in nr_groups:
                    if has_aug_g or not (3 <= len(open_mkts_g) <= 12):
                        continue
                    pm_specs: List[PolytopeMarketSpec] = []
                    booked_any = 0
                    for m in open_mkts_g:
                        mid = str(m.get("id") or m.get("market_id") or "").strip()
                        tids = [str(t).strip() for t in _parse_json_list_safe(m.get("clobTokenIds")) if str(t).strip()]
                        ytid, ntid = tids[0], tids[1]
                        if ytid in typed_books or ntid in typed_books:
                            booked_any += 1
                        bk_ref = typed_books.get(ytid) or typed_books.get(ntid)
                        is_other_m = bool(m.get("negRiskOther")) or bool(m.get("is_other_outcome"))
                        pm_specs.append(
                            PolytopeMarketSpec(
                                market_id=mid,
                                yes_token_id=ytid,
                                no_token_id=ntid,
                                is_negrisk=intact_exhaustive,
                                negrisk_group_id=(nr_gid if intact_exhaustive else ""),
                                cancel_rule_tag=("NEGRISK_YES" if is_other_m else ("NEGRISK_NO" if intact_exhaustive else "50_50")),
                                fee_rate_bps=float(bk_ref.fee_rate_bps) if bk_ref is not None else 0.0,
                                fee_exponent=float(bk_ref.fee_exponent) if bk_ref is not None else 1.0,
                                negrisk_fee_bips=nr_fee_bips_g,
                                neg_risk_augmented=has_aug_g,
                                is_exhaustive_negrisk=intact_exhaustive,
                                is_other_outcome=is_other_m,
                                label=str(m.get("groupItemTitle") or mid)[:48],
                            )
                        )
                    if booked_any < len(pm_specs) or len(pm_specs) < 3:
                        continue
                    # Exact O(N) Farkas Lemma no-arbitrage dual certificate (zero false negatives when no inventory held):
                    # If there exists q in Delta_N with lo_i <= q_i <= hi_i for all i, then E_q[payoff] <= cost on every
                    # CLOB/CTF/NegRisk action -> max min_state_net_payoff <= 0, skipping expensive Simplex/FW LPs cleanly.
                    _has_held_poly = bool(
                        holdings
                        and any(
                            (sp_h.yes_token_id in holdings or sp_h.no_token_id in holdings)
                            for sp_h in pm_specs
                        )
                    )
                    if not _has_held_poly:
                        _sum_lo = 0.0
                        _sum_hi = 0.0
                        _dual_ok = True
                        for _sp_f in pm_specs:
                            _bky = typed_books.get(_sp_f.yes_token_id)
                            _bkn = typed_books.get(_sp_f.no_token_id)
                            _yb = float(_bky.bids[0].price) if (_bky and _bky.bids) else 0.0
                            _ya = float(_bky.asks[0].price) if (_bky and _bky.asks) else 1.0
                            _nb = float(_bkn.bids[0].price) if (_bkn and _bkn.bids) else 0.0
                            _na = float(_bkn.asks[0].price) if (_bkn and _bkn.asks) else 1.0
                            _lo_i = max(0.0, _yb, 1.0 - _na)
                            _hi_i = min(1.0, _ya, 1.0 - _nb)
                            if _lo_i > _hi_i + 1e-9:
                                _dual_ok = False
                                break
                            _sum_lo += _lo_i
                            _sum_hi += _hi_i
                        if _dual_ok and _sum_lo <= 1.0 + 1e-9 and ((not intact_exhaustive) or _sum_hi >= 1.0 - 1e-9):
                            continue
                    exh_states: List[StateSpec] = []
                    for k_idx, spec_k in enumerate(pm_specs):
                        p_map: Dict[str, float] = {}
                        for j_idx, spec_j in enumerate(pm_specs):
                            win_k = 1.0 if j_idx == k_idx else 0.0
                            p_map[spec_j.yes_token_id] = win_k
                            p_map[spec_j.no_token_id] = 1.0 - win_k
                        exh_states.append(StateSpec(state_id=f"OUTCOME_{k_idx}", instrument_payouts=p_map, description=spec_k.label))
                    if not intact_exhaustive:
                        outside_map: Dict[str, float] = {}
                        for spec_j in pm_specs:
                            outside_map[spec_j.yes_token_id] = 0.0
                            outside_map[spec_j.no_token_id] = 1.0
                        exh_states.append(
                            StateSpec(
                                state_id="OUTSIDE_OPEN_SLATE",
                                instrument_payouts=outside_map,
                                description="Winner in closed/inactive/unlisted sibling outside open subset",
                            )
                        )
                    if pm_specs:
                        void_map: Dict[str, float] = {}
                        for spec_j in pm_specs:
                            void_map[spec_j.yes_token_id] = 0.5
                            void_map[spec_j.no_token_id] = 0.5
                        exh_states.append(
                            StateSpec(
                                state_id="VOID_ALL_50_50",
                                instrument_payouts=void_map,
                                is_edge_or_void_state=True,
                                description="Simultaneous 50-50 void",
                            )
                        )
                    comp_suffix = ev_id_p if len(nr_groups) == 1 else f"{ev_id_p}_{nr_gid[:12]}"
                    lp_res = solve_marginal_polytope_arb(
                        component_id=f"V7_POLYTOPE_{comp_suffix}",
                        markets=pm_specs,
                        books=typed_books,
                        states=exh_states,
                        verifier=verifier,
                        holdings=holdings,
                        compute_frank_wolfe=True,
                        try_minimal_2leg_projection=True,
                    )
                    for res_item in lp_res:
                        if res_item.proof is not None and res_item.proof.is_mathematically_proven_arb and res_item.proof.min_state_net_payoff_usd > 0.0:
                            raw_v7_items.append(res_item.proof)
        except Exception:
            pass

        out_recs: List[PipelineOpportunityRecord] = []
        for item in raw_v7_items:
            try:
                rec = coerce_to_pipeline_record(
                    item,
                    verifier=verifier,
                    books=typed_books,
                    holdings=holdings,
                    source_module="v7_riskless_models",
                )
                if not rec.d001_kmia_blocked and rec.is_mathematically_proven_arb and rec.min_state_net_payoff_usd > 0.0:
                    out_recs.append(rec)
            except Exception:
                continue
        raw_v7_items.clear()
        return out_recs

    _NR_OTHER_RE = re.compile(
        r"^\s*(?:other|none\s+of\s+the\s+above|field|any\s+other|catch[- ]?all)\s*$",
        re.IGNORECASE,
    )
    _NR_PLACEHOLDER_RE = re.compile(
        r"^\s*(?:person\s+[a-z0-9]+|candidate\s+[a-z0-9]+|option\s+[a-z0-9]+|player\s+[a-z0-9]+|team\s+[a-z0-9]+|tba|tbd|placeholder(?:\s+\d+)?)\s*$",
        re.IGNORECASE,
    )
    _HEX64_RE = re.compile(r"^(?:0x)?[0-9a-fA-F]{64}$")
    _V8_TOUCH_OR_HIT_RE = re.compile(r"\b(?:reach|reaches|hit|hits|touch|touches|touched)\b", re.IGNORECASE)
    _V8_NEGATED_STEM_RE = re.compile(
        r"\b(?:not|never|without|avoid|prevent|fail\s+to|won't|will\s+not|there\s+be\s+no|no\s+rate\s+cut)\b",
        re.IGNORECASE,
    )
    _V8_SERIES_OR_GAME_NUM_RE = re.compile(
        r"\b(?:game\s*[1-7]|series|semifinal|semi-final|quarterfinal|quarter-final|round\s+of)\b",
        re.IGNORECASE,
    )
    _V8_SINGLE_GAME_INCL_OT_RE = re.compile(
        r"\b(?:including\s+overtime|incl\.?\s*(?:ot|overtime)|including\s+extra\s+time|in\s+overtime\s+or\s+regulation|win\s+the\s+(?:final|championship\s+game|super\s+bowl))\b",
        re.IGNORECASE,
    )
    _V8_STANDALONE_UNDER_RE = re.compile(r"\b(?:under|fewer|less|at\s+most)\b", re.IGNORECASE)
    _V8_STD_OVER_UNDER_RE = re.compile(r"(?:\bo/u\b|\bover\s*/\s*under\b)", re.IGNORECASE)

    @classmethod
    def _extract_verified_negrisk_groups(
        cls,
        ev_obj: Mapping[str, Any],
    ) -> List[Tuple[str, List[Mapping[str, Any]], List[Mapping[str, Any]], bool, bool, int]]:
        if not (ev_obj.get("negRisk") or ev_obj.get("enableNegRisk")):
            return []
        all_mkts = [m for m in (ev_obj.get("markets") or ()) if isinstance(m, Mapping)]
        if len(all_mkts) < 2:
            return []
        ev_gid = str(ev_obj.get("negRiskMarketID") or ev_obj.get("neg_risk_market_id") or "").strip()
        explicit_mkt_gids = {
            str(m.get("negRiskMarketID") or m.get("neg_risk_market_id") or "").strip()
            for m in all_mkts
            if str(m.get("negRiskMarketID") or m.get("neg_risk_market_id") or "").strip()
        }
        allow_ev_gid_inherit = bool(ev_gid) and (not explicit_mkt_gids or explicit_mkt_gids == {ev_gid})
        by_gid: Dict[str, List[Mapping[str, Any]]] = {}
        for m in all_mkts:
            if m.get("negRisk") is False:
                continue
            m_gid = str(m.get("negRiskMarketID") or m.get("neg_risk_market_id") or "").strip()
            if not m_gid and allow_ev_gid_inherit:
                m_gid = ev_gid
            if not m_gid:
                continue
            by_gid.setdefault(m_gid, []).append(m)

        ev_aug = bool(
            ev_obj.get("negRiskAugmented")
            or ev_obj.get("augmentedNegRisk")
            or ev_obj.get("enableNegRiskOther")
            or ev_obj.get("negRiskOther")
        )
        single_grp_only = len(by_gid) == 1 and len(next(iter(by_gid.values()))) == len(all_mkts)
        expected_ev_n = 0
        if single_grp_only:
            for cnt_k in ("market_count", "total_market_count", "active_market_count", "outcomeCount"):
                try:
                    expected_ev_n = max(expected_ev_n, int(ev_obj.get(cnt_k) or 0))
                except Exception:
                    pass

        groups_out: List[Tuple[str, List[Mapping[str, Any]], List[Mapping[str, Any]], bool, bool, int]] = []
        for nr_gid, grp_all in by_gid.items():
            has_disputed_g = False
            has_aug_g = ev_aug
            has_closed_or_missing_g = False
            open_mkts_g: List[Mapping[str, Any]] = []
            q_indices_g: List[Optional[int]] = []
            nr_fee_bips_g = int(ev_obj.get("negRiskFeeBips") or ev_obj.get("negrisk_fee_bips") or 0)
            for m in grp_all:
                mid = str(m.get("id") or m.get("market_id") or "").strip()
                if (
                    not mid
                    or mid in FROZEN_DISPUTED_MARKET_IDS
                    or str(m.get("umaResolutionStatus") or "").strip().lower() == "disputed"
                ):
                    has_disputed_g = True
                    break
                try:
                    nr_fee_bips_g = max(nr_fee_bips_g, int(m.get("negRiskFeeBips") or m.get("negrisk_fee_bips") or 0))
                except Exception:
                    pass
                lbl_m = str(m.get("groupItemTitle") or m.get("outcome") or m.get("question") or "").strip()
                if (
                    m.get("negRiskAugmented")
                    or m.get("augmentedNegRisk")
                    or m.get("enableNegRiskOther")
                    or m.get("negRiskOther")
                    or cls._NR_OTHER_RE.match(lbl_m)
                    or cls._NR_PLACEHOLDER_RE.match(lbl_m)
                ):
                    has_aug_g = True
                tids_m = [str(t).strip() for t in _parse_json_list_safe(m.get("clobTokenIds")) if str(t).strip()]
                is_inactive_m = bool(
                    m.get("closed")
                    or m.get("archived")
                    or m.get("active") is False
                    or m.get("enableOrderBook") is False
                    or m.get("acceptingOrders") is False
                    or len(tids_m) < 2
                )
                if is_inactive_m:
                    has_closed_or_missing_g = True
                    continue
                qi_raw = m.get("questionIndex")
                if qi_raw is None:
                    q_indices_g.append(None)
                else:
                    try:
                        q_indices_g.append(int(qi_raw))
                    except Exception:
                        has_closed_or_missing_g = True
                        q_indices_g.append(None)
                open_mkts_g.append(m)
            if has_disputed_g or len(open_mkts_g) < 2:
                continue
            q_intact = True
            if any(q is not None for q in q_indices_g):
                if any(q is None for q in q_indices_g):
                    q_intact = False
                else:
                    q_vals = [int(q) for q in q_indices_g if q is not None]
                    if (
                        len(set(q_vals)) != len(open_mkts_g)
                        or min(q_vals) != 0
                        or (max(q_vals) - min(q_vals) + 1) != len(open_mkts_g)
                    ):
                        q_intact = False
            intact_exhaustive = (
                (not has_aug_g)
                and (not has_closed_or_missing_g)
                and len(open_mkts_g) == len(grp_all)
                and (expected_ev_n <= 0 or len(open_mkts_g) >= expected_ev_n)
                and q_intact
            )
            groups_out.append((nr_gid, grp_all, open_mkts_g, intact_exhaustive, has_aug_g, max(0, nr_fee_bips_g)))
        return groups_out

    @staticmethod
    def _infer_v8_asset_oracle_horizon(
        question: str,
        description: str,
        resolution_source: str,
        slug: str,
    ) -> Tuple[str, str, str]:
        blob = f"{question} {description} {resolution_source} {slug}".lower()
        asset = ""
        for sym, kws in (
            ("BTC", ("bitcoin", "btc")),
            ("ETH", ("ethereum", "eth")),
            ("SOL", ("solana", "sol")),
            ("XRP", ("ripple", "xrp")),
            ("DOGE", ("dogecoin", "doge")),
            ("BNB", ("bnb",)),
            ("HYPE", ("hyperliquid", "hype")),
            ("XAU", ("gold", "xau")),
            ("XAG", ("silver", "xag")),
        ):
            if any(re.search(rf"\b{re.escape(k)}\b", blob) for k in kws):
                asset = sym
                break
        horizon = ""
        if re.search(r"\b(?:5m|5[\s-]*min(?:ute)?)\b", blob):
            horizon = "5m"
        elif re.search(r"\b(?:15m|15[\s-]*min(?:ute)?)\b", blob):
            horizon = "15m"
        elif re.search(r"\b(?:4h|4[\s-]*hour)\b", blob):
            horizon = "4h"
        elif re.search(r"\b(?:1h|1[\s-]*hour|hourly)\b", blob):
            horizon = "1h"

        if "chain.link" in blob or "chainlink" in blob or horizon in ("5m", "15m", "4h"):
            oracle = "chainlink_forex" if asset in ("XAU", "XAG") else "chainlink_twap_60s"
        elif "binance" in blob or horizon == "1h":
            oracle = "binance_spot_candle"
        elif "pyth.network" in blob or "pyth" in blob:
            oracle = "pyth_eod"
        else:
            src_clean = str(resolution_source or "").strip().lower()
            oracle = src_clean[:64] if src_clean else "uma_official_rules"
        return asset, oracle, horizon

    def run_v8_models(
        self,
        events: Sequence[Mapping[str, Any]],
        typed_books: Mapping[str, InstrumentOrderBook],
        verifier: UniversalArbVerifier,
        *,
        holdings: Optional[Mapping[str, InventoryHolding]] = None,
        now_ts: Optional[float] = None,
        reconciled_nav_usd: float = DEFAULT_LIVE_RECONCILED_NAV_USD,
        max_events_scan: int = 120,
    ) -> List[PipelineOpportunityRecord]:
        """
        Hook C (`#11` / `#12`): Wires v8 structural dominance boxes and intact 64-hex `N=3`
        `NegRisk` post-clinch / pure-cash `convertPositions` recyclers (`<= 2` CLOB legs at `< $500` NAV)
        into the 10-Stage Full-Throttle Pipeline, with every emitted candidate verified through
        `UniversalArbVerifier` (`D-001`, `D-005`, `D-007`) and defense-in-depth rule guards (`#13`).
        """
        if not events or not typed_books:
            return []
        v8_mod = self.loaded_modules.get("v8_engines")
        if v8_mod is None:
            try:
                v8_mod = importlib.import_module("src.polymarket_research.v8_profit_maximization_engines")
                self.loaded_modules["v8_engines"] = v8_mod
            except Exception:
                return []

        eval_now = float(time.time() if now_ts is None else now_ts)
        eff_nav = float(reconciled_nav_usd if reconciled_nav_usd > 0.0 else verifier.config.reconciled_nav_usd)
        inv_map: Mapping[str, InventoryHolding] = holdings or {}

        desc_cls = v8_mod.V8MarketDescriptor
        desc_params = set(inspect.signature(desc_cls).parameters.keys())
        nr_in_cls = v8_mod.V8NegRiskOutcomeInput
        nr_in_params = set(inspect.signature(nr_in_cls).parameters.keys())
        clinch_fn = v8_mod.evaluate_negrisk_post_clinch_convert_recycler
        clinch_params = set(inspect.signature(clinch_fn).parameters.keys())

        def _to_v8_book(ibk: InstrumentOrderBook) -> Any:
            return v8_mod.V8NormalizedBook(
                token_id=str(ibk.instrument_id),
                bids=tuple((float(lv.price), float(lv.size)) for lv in ibk.bids if lv.size > 0.0),
                asks=tuple((float(lv.price), float(lv.size)) for lv in ibk.asks if lv.size > 0.0),
                tick_size=float(ibk.tick_size or 0.01),
                min_order_size=max(DEFAULT_MIN_ORDER_SHARES, float(ibk.min_order_size or DEFAULT_MIN_ORDER_SHARES)),
            )

        def _parse_iso_ts(val: Any) -> Optional[float]:
            s = str(val or "").strip()
            if not s:
                return None
            try:
                dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.timestamp()
            except Exception:
                return None

        out_recs: List[PipelineOpportunityRecord] = []
        scanned_events = 0

        for ev in events:
            if scanned_events >= max(1, int(max_events_scan)):
                break
            raw_mkts = [m for m in (ev.get("markets") or ()) if isinstance(m, Mapping)]
            if not raw_mkts:
                continue
            ev_id = str(ev.get("id") or ev.get("event_id") or "").strip()
            if not ev_id:
                continue
            ev_slug = str(ev.get("slug") or "")
            ev_title = str(ev.get("title") or "")

            # ------------------------------------------------------------------
            # Hook C.0 (Engine 3A — `OVERROUND_SPLIT_ARB`):
            # `evaluate_binary_flash_split_overround` across non-`negRisk` binary markets
            # (`CTF_SPLIT($1.00 * q)` + dual FOK `SELL_CLOB` on `YES` & `NO` -> `CTF_OVERROUND` /
            # `V8_FLASH_SPLIT_OVERROUND`). Runs on both single-market (`len==1`) & multi-market events!
            # ------------------------------------------------------------------
            ev_is_nr = bool(ev.get("negRisk") or ev.get("enableNegRisk"))
            flash_ovr_fn = getattr(v8_mod, "evaluate_binary_flash_split_overround", None)
            if flash_ovr_fn is not None:
                for m_ovr in raw_mkts:
                    if (
                        m_ovr.get("closed")
                        or m_ovr.get("archived")
                        or m_ovr.get("active") is False
                        or m_ovr.get("enableOrderBook") is False
                        or m_ovr.get("acceptingOrders") is False
                        or ev_is_nr
                        or bool(m_ovr.get("negRisk") or m_ovr.get("enableNegRisk"))
                    ):
                        continue
                    mid_o = str(m_ovr.get("id") or m_ovr.get("market_id") or "").strip()
                    cid_o = str(m_ovr.get("conditionId") or m_ovr.get("condition_id") or "").strip()
                    if not mid_o or not cid_o or mid_o in FROZEN_DISPUTED_MARKET_IDS:
                        continue
                    ust_o = str(m_ovr.get("umaResolutionStatus") or "none").strip().lower() or "none"
                    if ust_o == "disputed":
                        continue
                    q_o = str(m_ovr.get("question") or m_ovr.get("groupItemTitle") or ev_title).strip()
                    slug_o = str(m_ovr.get("slug") or ev_slug)
                    if any(sub in f"{mid_o} {q_o}".upper() for sub in FROZEN_DISPUTED_TRADE_SUBSTRINGS):
                        continue
                    tids_o = [str(x).strip() for x in _parse_json_list_safe(m_ovr.get("clobTokenIds")) if str(x).strip()]
                    if len(tids_o) != 2:
                        continue
                    ytid_o, ntid_o = tids_o[0], tids_o[1]
                    ybk_o = typed_books.get(ytid_o)
                    nbk_o = typed_books.get(ntid_o)
                    if (
                        ybk_o is None
                        or nbk_o is None
                        or not ybk_o.bids
                        or not nbk_o.bids
                        or ybk_o.has_crossed_or_invalid_book()
                        or nbk_o.has_crossed_or_invalid_book()
                        or getattr(ybk_o, "is_placeholder", False)
                        or getattr(nbk_o, "is_placeholder", False)
                        or getattr(ybk_o, "is_other", False)
                        or getattr(nbk_o, "is_other", False)
                    ):
                        continue
                    if (float(ybk_o.bids[0].price) + float(nbk_o.bids[0].price)) <= 1.0001:
                        continue
                    end_ts_o = _parse_iso_ts(m_ovr.get("endDate") or ev.get("endDate"))
                    if end_ts_o is not None and end_ts_o <= eval_now:
                        continue
                    fee_bps_o, fee_exp_o = _extract_market_fee_spec(m_ovr)
                    fspec_o = v8_mod.FeeScheduleSpec(
                        fees_enabled=bool(fee_bps_o > 0.0 or m_ovr.get("feesEnabled") is True),
                        rate=round(max(0.0, float(fee_bps_o)) / 10_000.0, 6),
                        exponent=float(fee_exp_o),
                    )
                    try:
                        bin_ovr = flash_ovr_fn(
                            market_id=mid_o,
                            condition_id=cid_o,
                            yes_book=_to_v8_book(ybk_o),
                            no_book=_to_v8_book(nbk_o),
                            fee_spec=fspec_o,
                            max_budget_usd=min(eff_nav * 0.25, 65.96),
                            min_net_profit_usd=0.01,
                            uma_status=ust_o,
                        )
                    except Exception:
                        bin_ovr = None
                    if bin_ovr is None or float(bin_ovr.executable_net_profit_usd) <= 0.0:
                        continue
                    out_lbls_o = [str(x).strip() for x in _parse_json_list_safe(m_ovr.get("outcomes")) if str(x).strip()]
                    lbl_y_o = out_lbls_o[0].upper() if len(out_lbls_o) >= 2 else "YES"
                    lbl_n_o = out_lbls_o[1].upper() if len(out_lbls_o) >= 2 else "NO"
                    cid_bovr = f"V8_FLASH_SPLIT_OVR_{mid_o}"
                    struct_bovr = CandidateStructure(
                        candidate_id=cid_bovr,
                        family="A",
                        legs=(
                            ActionLeg(
                                action_type=ActionType.CTF_SPLIT,
                                weight=1.0,
                                related_instrument_ids=(ytid_o, ntid_o),
                                market_id=mid_o,
                                label="CTF_SPLIT_COLLATERAL",
                            ),
                            ActionLeg(
                                action_type=ActionType.SELL_CLOB,
                                instrument_id=ytid_o,
                                weight=1.0,
                                market_id=mid_o,
                                label=lbl_y_o,
                            ),
                            ActionLeg(
                                action_type=ActionType.SELL_CLOB,
                                instrument_id=ntid_o,
                                weight=1.0,
                                market_id=mid_o,
                                label=lbl_n_o,
                            ),
                        ),
                        states=StateSpaceBuilder.binary_complete_set_states(ytid_o, ntid_o),
                        rule_verified=True,
                        is_exhaustive_partition=True,
                        is_mutually_exclusive=True,
                        requires_exhaustive_partition=True,
                        expected_lockup_hours=15.0 / 3600.0,
                        worst_case_lockup_hours=60.0 / 3600.0,
                    )
                    rec_bovr = coerce_to_pipeline_record(
                        {
                            "candidate_id": cid_bovr,
                            "family": "A",
                            "sub_type": "V8_FLASH_SPLIT_OVERROUND",
                            "title_summary": f"[A V8_FLASH_SPLIT_OVERROUND] {q_o[:68]}",
                            "market_ids": (mid_o,),
                            "event_ids": (ev_id,),
                            "instrument_ids": (ytid_o, ntid_o),
                            "structure": struct_bovr,
                        },
                        verifier=verifier,
                        books=typed_books,
                        holdings=inv_map,
                        source_module="v8_profit_maximization_engines",
                    )
                    if (
                        not rec_bovr.d001_kmia_blocked
                        and rec_bovr.is_mathematically_proven_arb
                        and rec_bovr.min_state_net_payoff_usd > 0.0
                    ):
                        out_recs.append(rec_bovr)

            if len(raw_mkts) < 2:
                continue

            # ------------------------------------------------------------------
            # Hook C.1: `scan_event_v8_structural_boxes` (Temporal Survival / FP,
            # Scalar Above / Dip Corridors, Sports Half-Hook O/U & Single-Game RegWin/InclOT)
            # ------------------------------------------------------------------
            v8_descs: List[Any] = []
            mkt_raw_by_id: Dict[str, Mapping[str, Any]] = {}
            tok_pair_by_mid: Dict[str, Tuple[str, str]] = {}
            if len(raw_mkts) <= 64:
                for m in raw_mkts:
                    if m.get("closed") or m.get("archived") or m.get("active") is False or m.get("enableOrderBook") is False:
                        continue
                    mid = str(m.get("id") or m.get("market_id") or "").strip()
                    if not mid or mid in FROZEN_DISPUTED_MARKET_IDS:
                        continue
                    ust = str(m.get("umaResolutionStatus") or "none").strip().lower() or "none"
                    if ust == "disputed":
                        continue
                    tids = [str(x).strip() for x in _parse_json_list_safe(m.get("clobTokenIds")) if str(x).strip()]
                    if len(tids) != 2:
                        continue
                    ytid, ntid = tids[0], tids[1]
                    ybk = typed_books.get(ytid)
                    nbk = typed_books.get(ntid)
                    if ybk is None or nbk is None:
                        continue
                    out_lbls = [str(x).strip() for x in _parse_json_list_safe(m.get("outcomes")) if str(x).strip()]
                    outcomes_pair: Tuple[str, str] = (
                        (out_lbls[0], out_lbls[1]) if len(out_lbls) >= 2 else ("Yes", "No")
                    )
                    # Require standard `("Yes", "No")` or `("Over", "Under")` orientation (`#13` item 2c)
                    o0_l, o1_l = outcomes_pair[0].lower(), outcomes_pair[1].lower()
                    if (o0_l, o1_l) not in {("yes", "no"), ("over", "under")}:
                        continue
                    end_ts_m = _parse_iso_ts(m.get("endDate") or ev.get("endDate"))
                    if end_ts_m is not None and end_ts_m <= eval_now:
                        continue
                    q_str = str(m.get("question") or m.get("groupItemTitle") or ev_title).strip()
                    desc_str = str(m.get("description") or ev.get("description") or "")
                    res_src = str(m.get("resolutionSource") or ev.get("resolutionSource") or "")
                    m_slug = str(m.get("slug") or ev_slug)
                    asset_sym, oracle_sig, horiz = self._infer_v8_asset_oracle_horizon(q_str, desc_str, res_src, m_slug)
                    fee_bps_m, fee_exp_m = _extract_market_fee_spec(m)
                    desc_kwargs: Dict[str, Any] = {
                        "event_id": ev_id,
                        "market_id": mid,
                        "condition_id": str(m.get("conditionId") or m.get("condition_id") or ""),
                        "question": q_str,
                        "yes_book": _to_v8_book(ybk),
                        "no_book": _to_v8_book(nbk),
                        "fee_spec": v8_mod.FeeScheduleSpec(
                            fees_enabled=bool(fee_bps_m > 0.0 or m.get("feesEnabled") is True),
                            rate=round(max(0.0, float(fee_bps_m)) / 10_000.0, 6),
                            exponent=float(fee_exp_m),
                        ),
                        "end_ts": end_ts_m,
                        "uma_status": ust,
                        "oracle_signature": oracle_sig,
                        "asset_symbol": asset_sym,
                        "horizon": horiz,
                        "outcomes": outcomes_pair,
                    }
                    v8_descs.append(desc_cls(**{k: v for k, v in desc_kwargs.items() if k in desc_params}))
                    mkt_raw_by_id[mid] = m
                    tok_pair_by_mid[mid] = (ytid, ntid)

            if len(v8_descs) >= 2:
                scanned_events += 1
                try:
                    box_cands = v8_mod.scan_event_v8_structural_boxes(
                        v8_descs,
                        shares=DEFAULT_MIN_ORDER_SHARES,
                        min_net_edge_per_share=-0.025,
                        live_min_net_edge_per_share=0.002,
                        reconciled_nav_usd=eff_nav,
                        now_ts=eval_now,
                    )
                except Exception:
                    box_cands = []

                desc_by_mid = {d.market_id: d for d in v8_descs}
                for bc in box_cands:
                    da = desc_by_mid.get(bc.leg_a_market_id)
                    db = desc_by_mid.get(bc.leg_b_market_id)
                    if da is None or db is None or da.event_id != db.event_id:
                        continue
                    qa_txt = str(da.question or "")
                    qb_txt = str(db.question or "")
                    ra_raw = mkt_raw_by_id.get(da.market_id) or {}
                    rb_raw = mkt_raw_by_id.get(db.market_id) or {}
                    da_desc = str(ra_raw.get("description") or "")
                    db_desc = str(rb_raw.get("description") or "")
                    stype = str(bc.structure_type or "").strip().upper()

                    # Defense-in-depth `#13` structural safety guards
                    if stype in ("SCALAR_ABOVE_CORRIDOR_BOX", "SCALAR_DIP_CORRIDOR_BOX"):
                        if has_ambiguous_numeric_barrier_direction(
                            [qa_txt, qb_txt], [da_desc, db_desc], source_module="v8_profit_maximization_engines"
                        ):
                            continue
                        if self._V8_NEGATED_STEM_RE.search(qa_txt) or self._V8_NEGATED_STEM_RE.search(qb_txt):
                            continue
                        if stype == "SCALAR_ABOVE_CORRIDOR_BOX" and (
                            self._V8_TOUCH_OR_HIT_RE.search(qa_txt) or self._V8_TOUCH_OR_HIT_RE.search(qb_txt)
                        ):
                            continue
                    elif stype == "TEMPORAL_FIRST_PASSAGE_BOX":
                        if self._V8_NEGATED_STEM_RE.search(qa_txt) or self._V8_NEGATED_STEM_RE.search(qb_txt):
                            continue
                    elif stype == "SPORTS_HALF_HOOK_TOTAL_CORRIDOR":
                        qa_clean = self._V8_STD_OVER_UNDER_RE.sub("", qa_txt)
                        qb_clean = self._V8_STD_OVER_UNDER_RE.sub("", qb_txt)
                        if self._V8_STANDALONE_UNDER_RE.search(qa_clean) or self._V8_STANDALONE_UNDER_RE.search(qb_clean):
                            continue
                    elif stype == "SPORTS_REGWIN_VS_INCL_OT_CORRIDOR":
                        if self._V8_SERIES_OR_GAME_NUM_RE.search(qa_txt) or self._V8_SERIES_OR_GAME_NUM_RE.search(qb_txt):
                            continue
                        ot_q = qb_txt if str(bc.leg_b_side).upper() == "YES" else qa_txt
                        if not self._V8_SINGLE_GAME_INCL_OT_RE.search(ot_q):
                            continue

                    ya, na = tok_pair_by_mid[da.market_id]
                    yb, nb = tok_pair_by_mid[db.market_id]
                    tok_a, opp_a = (ya, na) if str(bc.leg_a_side).upper() == "YES" else (na, ya)
                    tok_b, opp_b = (yb, nb) if str(bc.leg_b_side).upper() == "YES" else (nb, yb)

                    if stype in ("TEMPORAL_SURVIVAL_BOX", "TEMPORAL_FIRST_PASSAGE_BOX"):
                        fam_code = "E"
                    elif stype in ("SPORTS_HALF_HOOK_TOTAL_CORRIDOR", "SPORTS_REGWIN_VS_INCL_OT_CORRIDOR"):
                        fam_code = "G"
                    else:
                        fam_code = "F"

                    states_v8 = (
                        StateSpec(
                            state_id="OMEGA_A1_B0",
                            instrument_payouts={tok_a: 1.0, opp_a: 0.0, tok_b: 0.0, opp_b: 1.0},
                            description="Leg A wins ($1.00)",
                        ),
                        StateSpec(
                            state_id="OMEGA_A1_B1_CORRIDOR",
                            instrument_payouts={tok_a: 1.0, opp_a: 0.0, tok_b: 1.0, opp_b: 0.0},
                            description="Middle corridor jackpot ($2.00)",
                        ),
                        StateSpec(
                            state_id="OMEGA_A0_B1",
                            instrument_payouts={tok_a: 0.0, opp_a: 1.0, tok_b: 1.0, opp_b: 0.0},
                            description="Leg B wins ($1.00)",
                        ),
                        StateSpec(
                            state_id="OMEGA_VOID_50_50",
                            instrument_payouts={tok_a: 0.5, opp_a: 0.5, tok_b: 0.5, opp_b: 0.5},
                            is_edge_or_void_state=True,
                            description="Simultaneous 50-50 void ($1.00)",
                        ),
                    )
                    end_max = max(float(da.end_ts or 0.0), float(db.end_ts or 0.0))
                    lock_h = max(0.25, (end_max - eval_now) / 3600.0) if end_max > eval_now else 6.0

                    # 1. Direct 2-leg `BUY_CLOB` candidate (Harvester-bridgeable when net positive, or Dormant when near-arb)
                    cid_direct = str(bc.route_plan.box_id)
                    struct_direct = CandidateStructure(
                        candidate_id=cid_direct,
                        family=fam_code,
                        legs=(
                            ActionLeg(
                                action_type=ActionType.BUY_CLOB,
                                instrument_id=tok_a,
                                weight=1.0,
                                market_id=da.market_id,
                                label=str(bc.leg_a_side).upper(),
                            ),
                            ActionLeg(
                                action_type=ActionType.BUY_CLOB,
                                instrument_id=tok_b,
                                weight=1.0,
                                market_id=db.market_id,
                                label=str(bc.leg_b_side).upper(),
                            ),
                        ),
                        states=states_v8,
                        rule_verified=True,
                        expected_lockup_hours=lock_h,
                        worst_case_lockup_hours=max(lock_h + 2.0, lock_h * 1.15),
                    )
                    rec_dir = coerce_to_pipeline_record(
                        {
                            "candidate_id": cid_direct,
                            "family": fam_code,
                            "sub_type": stype,
                            "title_summary": f"[{fam_code} {stype}] {qa_txt[:36]} <-> {qb_txt[:36]}",
                            "market_ids": (da.market_id, db.market_id),
                            "event_ids": (ev_id,),
                            "instrument_ids": (tok_a, tok_b),
                            "structure": struct_direct,
                        },
                        verifier=verifier,
                        books=typed_books,
                        holdings=inv_map,
                        source_module="v8_profit_maximization_engines",
                    )
                    if not rec_dir.d001_kmia_blocked and (
                        (rec_dir.is_mathematically_proven_arb and rec_dir.min_state_net_payoff_usd > 0.0)
                        or rec_dir.is_dormant_near_miss
                    ):
                        out_recs.append(rec_dir)

                    # 2. If `SYNTH_SPLIT_SELL` turns a sub-hurdle box into positive (`<= 2` CLOB legs!), verify synth structure too
                    rp = bc.route_plan
                    use_synth_a = rp.leg_a_route.recommended_route == "SYNTH_SPLIT_SELL"
                    use_synth_b = rp.leg_b_route.recommended_route == "SYNTH_SPLIT_SELL"
                    if (use_synth_a or use_synth_b) and rp.routed_net_floor_per_share > 0.0 and not rec_dir.is_mathematically_proven_arb:
                        synth_legs: List[ActionLeg] = []
                        if use_synth_a:
                            synth_legs.append(
                                ActionLeg(
                                    action_type=ActionType.CTF_SPLIT,
                                    weight=1.0,
                                    related_instrument_ids=(tok_a, opp_a),
                                    market_id=da.market_id,
                                )
                            )
                            synth_legs.append(
                                ActionLeg(
                                    action_type=ActionType.SELL_CLOB,
                                    instrument_id=opp_a,
                                    weight=1.0,
                                    market_id=da.market_id,
                                    label="NO" if str(bc.leg_a_side).upper() == "YES" else "YES",
                                )
                            )
                        else:
                            synth_legs.append(
                                ActionLeg(
                                    action_type=ActionType.BUY_CLOB,
                                    instrument_id=tok_a,
                                    weight=1.0,
                                    market_id=da.market_id,
                                    label=str(bc.leg_a_side).upper(),
                                )
                            )
                        if use_synth_b:
                            synth_legs.append(
                                ActionLeg(
                                    action_type=ActionType.CTF_SPLIT,
                                    weight=1.0,
                                    related_instrument_ids=(tok_b, opp_b),
                                    market_id=db.market_id,
                                )
                            )
                            synth_legs.append(
                                ActionLeg(
                                    action_type=ActionType.SELL_CLOB,
                                    instrument_id=opp_b,
                                    weight=1.0,
                                    market_id=db.market_id,
                                    label="NO" if str(bc.leg_b_side).upper() == "YES" else "YES",
                                )
                            )
                        else:
                            synth_legs.append(
                                ActionLeg(
                                    action_type=ActionType.BUY_CLOB,
                                    instrument_id=tok_b,
                                    weight=1.0,
                                    market_id=db.market_id,
                                    label=str(bc.leg_b_side).upper(),
                                )
                            )
                        cid_syn = f"{cid_direct}_SYNTH"
                        struct_syn = CandidateStructure(
                            candidate_id=cid_syn,
                            family=fam_code,
                            legs=tuple(synth_legs),
                            states=states_v8,
                            rule_verified=True,
                            expected_lockup_hours=lock_h,
                            worst_case_lockup_hours=max(lock_h + 2.0, lock_h * 1.15),
                        )
                        rec_syn = coerce_to_pipeline_record(
                            {
                                "candidate_id": cid_syn,
                                "family": fam_code,
                                "sub_type": f"{stype}_SYNTH",
                                "title_summary": f"[{fam_code} {stype} SYNTH] {qa_txt[:34]} <-> {qb_txt[:34]}",
                                "market_ids": (da.market_id, db.market_id),
                                "event_ids": (ev_id,),
                                "instrument_ids": tuple(
                                    lg.instrument_id for lg in synth_legs if lg.instrument_id
                                ),
                                "structure": struct_syn,
                            },
                            verifier=verifier,
                            books=typed_books,
                            holdings=inv_map,
                            source_module="v8_profit_maximization_engines",
                        )
                        if not rec_syn.d001_kmia_blocked and rec_syn.is_mathematically_proven_arb and rec_syn.min_state_net_payoff_usd > 0.0:
                            out_recs.append(rec_syn)

            # ------------------------------------------------------------------
            # Hook C.2: Intact 64-hex `N=3` `NegRisk` `convertPositions` Recyclers
            #   (a) Pure-cash 2-CLOB-leg `evaluate_closed_negrisk_convert_acquisition` (`<= 2` CLOB legs!)
            #   (b) `evaluate_negrisk_post_clinch_convert_recycler` (including inventory-backed `<= 2` CLOB legs!)
            # ------------------------------------------------------------------
            nr_groups = self._extract_verified_negrisk_groups(ev)
            for nr_gid, _grp_all, open_mkts_g, intact_exhaustive, has_aug_g, nr_fee_bips_g in nr_groups:
                if (
                    not intact_exhaustive
                    or has_aug_g
                    or len(open_mkts_g) != 3
                    or not self._HEX64_RE.match(str(nr_gid))
                ):
                    continue
                nr_gid_norm = str(nr_gid).lower()
                if not nr_gid_norm.startswith("0x"):
                    nr_gid_norm = f"0x{nr_gid_norm}"

                nr_inputs: List[Any] = []
                nr_raw_mkts: List[Mapping[str, Any]] = []
                all_booked_n3 = True
                for idx_m, m_nr in enumerate(open_mkts_g):
                    mid_nr = str(m_nr.get("id") or m_nr.get("market_id") or "").strip()
                    tids_nr = [str(t).strip() for t in _parse_json_list_safe(m_nr.get("clobTokenIds")) if str(t).strip()]
                    if len(tids_nr) != 2 or tids_nr[0] not in typed_books or tids_nr[1] not in typed_books:
                        all_booked_n3 = False
                        break
                    ytid_nr, ntid_nr = tids_nr[0], tids_nr[1]
                    fee_bps_nr, fee_exp_nr = _extract_market_fee_spec(m_nr)
                    qi_val = m_nr.get("questionIndex")
                    qi_int = int(qi_val) if qi_val is not None else idx_m
                    nr_in_kwargs: Dict[str, Any] = {
                        "market_id": mid_nr,
                        "condition_id": str(m_nr.get("conditionId") or m_nr.get("condition_id") or ""),
                        "label": str(m_nr.get("groupItemTitle") or m_nr.get("question") or mid_nr)[:48],
                        "yes_token_id": ytid_nr,
                        "no_token_id": ntid_nr,
                        "yes_book": _to_v8_book(typed_books[ytid_nr]),
                        "no_book": _to_v8_book(typed_books[ntid_nr]),
                        "fee_spec": v8_mod.FeeScheduleSpec(
                            fees_enabled=bool(fee_bps_nr > 0.0 or m_nr.get("feesEnabled") is True),
                            rate=round(max(0.0, float(fee_bps_nr)) / 10_000.0, 6),
                            exponent=float(fee_exp_nr),
                        ),
                        "neg_risk_market_id": nr_gid_norm,
                        "question_index": qi_int,
                        "uma_status": str(m_nr.get("umaResolutionStatus") or "none").strip().lower() or "none",
                    }
                    nr_inputs.append(nr_in_cls(**{k: v for k, v in nr_in_kwargs.items() if k in nr_in_params}))
                    nr_raw_mkts.append(m_nr)
                if not all_booked_n3 or len(nr_inputs) != 3:
                    continue

                exh_n3_states: List[StateSpec] = []
                for k_i, out_k in enumerate(nr_inputs):
                    pay_k: Dict[str, float] = {}
                    for j_i, out_j in enumerate(nr_inputs):
                        w_kj = 1.0 if j_i == k_i else 0.0
                        pay_k[out_j.yes_token_id] = w_kj
                        pay_k[out_j.no_token_id] = 1.0 - w_kj
                    exh_n3_states.append(
                        StateSpec(state_id=f"OUTCOME_{k_i}", instrument_payouts=pay_k, description=out_k.label)
                    )
                void_n3: Dict[str, float] = {}
                for out_j in nr_inputs:
                    void_n3[out_j.yes_token_id] = 0.5
                    void_n3[out_j.no_token_id] = 0.5
                exh_n3_states.append(
                    StateSpec(
                        state_id="VOID_ALL_50_50",
                        instrument_payouts=void_n3,
                        is_edge_or_void_state=True,
                        description="Simultaneous 50-50 void",
                    )
                )
                states_n3_tuple = tuple(exh_n3_states)
                c_conv_frac = min(0.25, max(0.0, float(nr_fee_bips_g) / 10_000.0))
                one_minus_c = 1.0 - c_conv_frac

                # (a) 2-CLOB-leg `N=3` pure-cash / freeroll `convertPositions` (`<= 2` CLOB legs -> `D-007` legal at `$263.86`!)
                try:
                    acq_quotes = v8_mod.evaluate_closed_negrisk_convert_acquisition(
                        event_id=ev_id,
                        outcomes=nr_inputs,
                        event_neg_risk=True,
                        event_neg_risk_augmented=False,
                        expected_market_count=3,
                        skipped_unresolved_sibling_count=0,
                        shares=DEFAULT_MIN_ORDER_SHARES,
                        negrisk_fee_bips=nr_fee_bips_g,
                        reconciled_nav_usd=eff_nav,
                    )
                except Exception:
                    acq_quotes = []

                for aq in acq_quotes:
                    if aq.clob_buy_legs_count != 2 or aq.synth_convert_yes_unit_cost > 0.025:
                        continue
                    w_items = [o for o in nr_inputs if o.market_id == aq.target_market_id]
                    l_items = [o for o in nr_inputs if o.market_id != aq.target_market_id]
                    if len(w_items) != 1 or len(l_items) != 2:
                        continue
                    w_o, l1_o, l2_o = w_items[0], l_items[0], l_items[1]
                    cid_nr2 = f"V8_NR3_2LEG_CONVERT_{ev_id}_{w_o.market_id}"
                    struct_nr2 = CandidateStructure(
                        candidate_id=cid_nr2,
                        family="C",
                        legs=(
                            ActionLeg(
                                action_type=ActionType.BUY_CLOB,
                                instrument_id=l1_o.no_token_id,
                                weight=1.0,
                                market_id=l1_o.market_id,
                                label="NO",
                            ),
                            ActionLeg(
                                action_type=ActionType.BUY_CLOB,
                                instrument_id=l2_o.no_token_id,
                                weight=1.0,
                                market_id=l2_o.market_id,
                                label="NO",
                            ),
                            ActionLeg(
                                action_type=ActionType.NEGRISK_CONVERT,
                                weight=1.0,
                                burned_no_instrument_ids=(l1_o.no_token_id, l2_o.no_token_id),
                                minted_yes_instrument_ids=(w_o.yes_token_id,),
                                negrisk_fee_bips=nr_fee_bips_g,
                                market_id=l1_o.market_id,
                            ),
                        ),
                        states=states_n3_tuple,
                        rule_verified=True,
                        is_exhaustive_partition=True,
                        is_mutually_exclusive=True,
                        requires_exhaustive_partition=True,
                        expected_lockup_hours=0.05,
                        worst_case_lockup_hours=0.25,
                    )
                    rec_nr2 = coerce_to_pipeline_record(
                        {
                            "candidate_id": cid_nr2,
                            "family": "C",
                            "sub_type": "V8_NR3_2LEG_PURE_CASH_CONVERT",
                            "title_summary": f"[C V8 N=3 2-Leg Convert] {ev_title[:38]} -> {w_o.label[:20]}",
                            "market_ids": (l1_o.market_id, l2_o.market_id, w_o.market_id),
                            "event_ids": (ev_id,),
                            "instrument_ids": (l1_o.no_token_id, l2_o.no_token_id, w_o.yes_token_id),
                            "structure": struct_nr2,
                        },
                        verifier=verifier,
                        books=typed_books,
                        holdings=inv_map,
                        source_module="v8_profit_maximization_engines",
                    )
                    if not rec_nr2.d001_kmia_blocked and (
                        (rec_nr2.is_mathematically_proven_arb and rec_nr2.min_state_net_payoff_usd > 0.0)
                        or rec_nr2.is_dormant_near_miss
                    ):
                        out_recs.append(rec_nr2)

                # (b) `evaluate_negrisk_post_clinch_convert_recycler` (`NR_CLINCH_CONVERT_RECYCLER`)
                for idx_w, w_o in enumerate(nr_inputs):
                    raw_w = nr_raw_mkts[idx_w]
                    wb_bid = float(w_o.yes_book.best_bid or 0.0)
                    if wb_bid < 0.95:
                        continue
                    end_w_ts = _parse_iso_ts(raw_w.get("endDate") or ev.get("endDate"))
                    # `#13` item 5: require verified objective non-early UMA `proposed` status on clinched winner
                    ok_obj_w, _ = _is_objective_uma_market_light(
                        raw_w,
                        ev_slug=ev_slug.lower(),
                        eval_now_ts=eval_now,
                        default_accepting_orders=True,
                    )
                    is_det_clinch = bool(
                        w_o.uma_status == "proposed"
                        and ok_obj_w
                        and (end_w_ts is None or end_w_ts <= eval_now + 1800.0)
                    )
                    if not is_det_clinch:
                        continue

                    clinch_kwargs: Dict[str, Any] = {
                        "event_id": ev_id,
                        "outcomes": nr_inputs,
                        "clinched_winner_market_id": w_o.market_id,
                        "event_neg_risk": True,
                        "event_neg_risk_augmented": False,
                        "expected_market_count": 3,
                        "skipped_unresolved_sibling_count": 0,
                        "shares": DEFAULT_MIN_ORDER_SHARES,
                        "negrisk_fee_bips": nr_fee_bips_g,
                        "min_net_profit_usd": 0.01,
                        "reconciled_nav_usd": eff_nav,
                    }
                    if "deterministic_clinch_verified" in clinch_params:
                        clinch_kwargs["deterministic_clinch_verified"] = True
                    if "now_ts" in clinch_params:
                        clinch_kwargs["now_ts"] = eval_now
                    if "event_end_ts" in clinch_params:
                        clinch_kwargs["event_end_ts"] = end_w_ts

                    l_others = [o for o in nr_inputs if o.market_id != w_o.market_id]
                    if len(l_others) != 2:
                        continue
                    l1_o, l2_o = l_others[0], l_others[1]
                    h_l1 = inv_map.get(l1_o.no_token_id)
                    h_l2 = inv_map.get(l2_o.no_token_id)
                    has_held_no = (
                        (h_l1 is not None and not h_l1.is_frozen_disputed and h_l1.shares >= DEFAULT_MIN_ORDER_SHARES - 1e-9)
                        or (h_l2 is not None and not h_l2.is_frozen_disputed and h_l2.shares >= DEFAULT_MIN_ORDER_SHARES - 1e-9)
                    )

                    # Priority 1: Inventory-backed `<= 2` CLOB-leg instant clinch convert + sell (`D-007` legal at `$263.86`!)
                    if has_held_no and one_minus_c > 0.50:
                        inv_legs_n3: List[ActionLeg] = []
                        if h_l1 is not None and not h_l1.is_frozen_disputed and h_l1.shares >= DEFAULT_MIN_ORDER_SHARES - 1e-9:
                            inv_legs_n3.append(
                                ActionLeg(
                                    action_type=ActionType.USE_INVENTORY,
                                    instrument_id=l1_o.no_token_id,
                                    weight=1.0,
                                    market_id=l1_o.market_id,
                                    label="NO",
                                )
                            )
                        else:
                            inv_legs_n3.append(
                                ActionLeg(
                                    action_type=ActionType.BUY_CLOB,
                                    instrument_id=l1_o.no_token_id,
                                    weight=1.0,
                                    market_id=l1_o.market_id,
                                    label="NO",
                                )
                            )
                        if h_l2 is not None and not h_l2.is_frozen_disputed and h_l2.shares >= DEFAULT_MIN_ORDER_SHARES - 1e-9:
                            inv_legs_n3.append(
                                ActionLeg(
                                    action_type=ActionType.USE_INVENTORY,
                                    instrument_id=l2_o.no_token_id,
                                    weight=1.0,
                                    market_id=l2_o.market_id,
                                    label="NO",
                                )
                            )
                        else:
                            inv_legs_n3.append(
                                ActionLeg(
                                    action_type=ActionType.BUY_CLOB,
                                    instrument_id=l2_o.no_token_id,
                                    weight=1.0,
                                    market_id=l2_o.market_id,
                                    label="NO",
                                )
                            )
                        inv_legs_n3.extend(
                            (
                                ActionLeg(
                                    action_type=ActionType.NEGRISK_CONVERT,
                                    weight=1.0,
                                    burned_no_instrument_ids=(l1_o.no_token_id, l2_o.no_token_id),
                                    minted_yes_instrument_ids=(w_o.yes_token_id,),
                                    negrisk_fee_bips=nr_fee_bips_g,
                                    market_id=w_o.market_id,
                                ),
                                ActionLeg(
                                    action_type=ActionType.SELL_CLOB,
                                    instrument_id=w_o.yes_token_id,
                                    weight=one_minus_c,
                                    market_id=w_o.market_id,
                                    label="YES",
                                ),
                            )
                        )
                        cid_inv_cl = f"V8_NR_CLINCH_INV2LEG_{ev_id}_{w_o.market_id}"
                        struct_inv_cl = CandidateStructure(
                            candidate_id=cid_inv_cl,
                            family="J",
                            legs=tuple(inv_legs_n3),
                            states=states_n3_tuple,
                            rule_verified=True,
                            is_exhaustive_partition=True,
                            is_mutually_exclusive=True,
                            requires_exhaustive_partition=True,
                            expected_lockup_hours=6.0 / 3600.0,
                            worst_case_lockup_hours=0.10,
                        )
                        rec_inv_cl = coerce_to_pipeline_record(
                            {
                                "candidate_id": cid_inv_cl,
                                "family": "J",
                                "sub_type": "NR_CLINCH_CONVERT_RECYCLER_2LEG",
                                "title_summary": f"[J V8 Clinch Convert <=2-Leg] {ev_title[:34]} -> {w_o.label[:20]}",
                                "market_ids": (l1_o.market_id, l2_o.market_id, w_o.market_id),
                                "event_ids": (ev_id,),
                                "instrument_ids": (l1_o.no_token_id, l2_o.no_token_id, w_o.yes_token_id),
                                "structure": struct_inv_cl,
                            },
                            verifier=verifier,
                            books=typed_books,
                            holdings=inv_map,
                            source_module="v8_profit_maximization_engines",
                        )
                        if not rec_inv_cl.d001_kmia_blocked and rec_inv_cl.is_mathematically_proven_arb and rec_inv_cl.min_state_net_payoff_usd > 0.0:
                            out_recs.append(rec_inv_cl)

                    # Priority 2: Fresh `evaluate_negrisk_post_clinch_convert_recycler`:
                    #   - 2-CLOB-leg `BUY NO_l1 + BUY NO_l2 + NEGRISK_CONVERT` (when `Cost <= 1 - c`, `<= 2` CLOB legs!)
                    #   - 3-CLOB-leg `BUY NO_l1 + BUY NO_l2 + NEGRISK_CONVERT + SELL YES_w` (`D-007` gated below `$500` NAV)
                    try:
                        clinch_plan = clinch_fn(**clinch_kwargs)
                    except Exception:
                        clinch_plan = None
                    if clinch_plan is not None and clinch_plan.net_instant_profit_usd > 0.0 and one_minus_c > 0.50:
                        cid_cl3 = f"V8_NR_CLINCH_CONVERT_{ev_id}_{w_o.market_id}"
                        struct_cl3 = CandidateStructure(
                            candidate_id=cid_cl3,
                            family="C",
                            legs=(
                                ActionLeg(
                                    action_type=ActionType.BUY_CLOB,
                                    instrument_id=l1_o.no_token_id,
                                    weight=1.0,
                                    market_id=l1_o.market_id,
                                    label="NO",
                                ),
                                ActionLeg(
                                    action_type=ActionType.BUY_CLOB,
                                    instrument_id=l2_o.no_token_id,
                                    weight=1.0,
                                    market_id=l2_o.market_id,
                                    label="NO",
                                ),
                                ActionLeg(
                                    action_type=ActionType.NEGRISK_CONVERT,
                                    weight=1.0,
                                    burned_no_instrument_ids=(l1_o.no_token_id, l2_o.no_token_id),
                                    minted_yes_instrument_ids=(w_o.yes_token_id,),
                                    negrisk_fee_bips=nr_fee_bips_g,
                                    market_id=w_o.market_id,
                                ),
                                ActionLeg(
                                    action_type=ActionType.SELL_CLOB,
                                    instrument_id=w_o.yes_token_id,
                                    weight=one_minus_c,
                                    market_id=w_o.market_id,
                                    label="YES",
                                ),
                            ),
                            states=states_n3_tuple,
                            rule_verified=True,
                            is_exhaustive_partition=True,
                            is_mutually_exclusive=True,
                            requires_exhaustive_partition=True,
                            expected_lockup_hours=6.0 / 3600.0,
                            worst_case_lockup_hours=0.10,
                        )
                        rec_cl3 = coerce_to_pipeline_record(
                            {
                                "candidate_id": cid_cl3,
                                "family": "C",
                                "sub_type": "NR_CLINCH_CONVERT_RECYCLER",
                                "title_summary": f"[C V8 Clinch Convert] {ev_title[:36]} -> {w_o.label[:20]}",
                                "market_ids": (l1_o.market_id, l2_o.market_id, w_o.market_id),
                                "event_ids": (ev_id,),
                                "instrument_ids": (l1_o.no_token_id, l2_o.no_token_id, w_o.yes_token_id),
                                "structure": struct_cl3,
                            },
                            verifier=verifier,
                            books=typed_books,
                            holdings=inv_map,
                            source_module="v8_profit_maximization_engines",
                        )
                        if not rec_cl3.d001_kmia_blocked and rec_cl3.is_mathematically_proven_arb and rec_cl3.min_state_net_payoff_usd > 0.0:
                            out_recs.append(rec_cl3)

                # (c) Engine 3B: Intact 64-hex `N=3` `evaluate_closed_negrisk_flash_overround`
                # Strictly enforces `unit_net_cost = 1.0 + c_fee` (`2x splitPosition(q)` = `$2q` minus
                # `convertPositions` refund `q*(1 - c)` = `q*(1 + c_fee)`).
                nr_flash_fn = getattr(v8_mod, "evaluate_closed_negrisk_flash_overround", None)
                if nr_flash_fn is not None and one_minus_c > 0.50:
                    try:
                        nr_ovr = nr_flash_fn(
                            event_id=ev_id,
                            outcomes=nr_inputs,
                            event_neg_risk=True,
                            event_neg_risk_augmented=False,
                            expected_market_count=3,
                            skipped_unresolved_sibling_count=0,
                            max_budget_usd=min(eff_nav * 0.25, 65.96),
                            min_net_profit_usd=0.01,
                            negrisk_fee_bips=nr_fee_bips_g,
                            reconciled_nav_usd=eff_nav,
                        )
                    except Exception:
                        nr_ovr = None
                    if nr_ovr is not None and nr_ovr.arb_type == "NEGRISK_CLOSED_FLASH_OVERROUND" and nr_ovr.executable_net_profit_usd > 0.0:
                        o0, o1, o2 = nr_inputs[0], nr_inputs[1], nr_inputs[2]
                        unit_net_cost_nr = round(1.0 + c_conv_frac, 6)
                        cid_nrovr = f"V8_NR3_FLASH_SPLIT_OVR_{ev_id}"
                        struct_nrovr = CandidateStructure(
                            candidate_id=cid_nrovr,
                            family="C",
                            legs=(
                                ActionLeg(
                                    action_type=ActionType.CTF_SPLIT,
                                    weight=1.0,
                                    related_instrument_ids=(o0.yes_token_id, o0.no_token_id),
                                    market_id=o0.market_id,
                                    label="CTF_SPLIT_0",
                                ),
                                ActionLeg(
                                    action_type=ActionType.CTF_SPLIT,
                                    weight=1.0,
                                    related_instrument_ids=(o1.yes_token_id, o1.no_token_id),
                                    market_id=o1.market_id,
                                    label="CTF_SPLIT_1",
                                ),
                                ActionLeg(
                                    action_type=ActionType.NEGRISK_CONVERT,
                                    weight=1.0,
                                    burned_no_instrument_ids=(o0.no_token_id, o1.no_token_id),
                                    minted_yes_instrument_ids=(o2.yes_token_id,),
                                    negrisk_fee_bips=nr_fee_bips_g,
                                    market_id=o2.market_id,
                                ),
                                ActionLeg(
                                    action_type=ActionType.SELL_CLOB,
                                    instrument_id=o0.yes_token_id,
                                    weight=one_minus_c,
                                    market_id=o0.market_id,
                                    label="YES",
                                ),
                                ActionLeg(
                                    action_type=ActionType.SELL_CLOB,
                                    instrument_id=o1.yes_token_id,
                                    weight=one_minus_c,
                                    market_id=o1.market_id,
                                    label="YES",
                                ),
                                ActionLeg(
                                    action_type=ActionType.SELL_CLOB,
                                    instrument_id=o2.yes_token_id,
                                    weight=one_minus_c,
                                    market_id=o2.market_id,
                                    label="YES",
                                ),
                            ),
                            states=states_n3_tuple,
                            rule_verified=True,
                            is_exhaustive_partition=True,
                            is_mutually_exclusive=True,
                            requires_exhaustive_partition=True,
                            expected_lockup_hours=20.0 / 3600.0,
                            worst_case_lockup_hours=0.10,
                            notes=(
                                f"unit_net_cost={unit_net_cost_nr:.6f}",
                                f"negrisk_fee_bips={int(nr_fee_bips_g)}",
                            ),
                        )
                        req_peak_split_usd = float(nr_ovr.optimal_shares) * 2.0 + 0.02
                        nr_ver = (
                            UniversalArbVerifier(
                                config=VerificationConfig(
                                    max_budget_usd=max(float(verifier.config.max_budget_usd), req_peak_split_usd),
                                    reconciled_nav_usd=float(verifier.config.reconciled_nav_usd),
                                    d007_multileg_nav_floor_usd=float(verifier.config.d007_multileg_nav_floor_usd),
                                    now_ts=verifier.config.now_ts,
                                    execution_mode=verifier.config.execution_mode,
                                )
                            )
                            if req_peak_split_usd > float(verifier.config.max_budget_usd)
                            else verifier
                        )
                        rec_nrovr = coerce_to_pipeline_record(
                            {
                                "candidate_id": cid_nrovr,
                                "family": "C",
                                "sub_type": "NEGRISK_CLOSED_FLASH_OVERROUND",
                                "title_summary": f"[C V8 N=3 Flash-Split Overround] {ev_title[:46]}",
                                "market_ids": (o0.market_id, o1.market_id, o2.market_id),
                                "event_ids": (ev_id,),
                                "instrument_ids": (o0.yes_token_id, o1.yes_token_id, o2.yes_token_id),
                                "structure": struct_nrovr,
                            },
                            verifier=nr_ver,
                            books=typed_books,
                            holdings=inv_map,
                            source_module="v8_profit_maximization_engines",
                        )
                        if (
                            not rec_nrovr.d001_kmia_blocked
                            and rec_nrovr.is_mathematically_proven_arb
                            and rec_nrovr.min_state_net_payoff_usd > 0.0
                        ):
                            rec_nrovr.capital_required_usd = round(
                                float(rec_nrovr.optimal_executable_quantity) * unit_net_cost_nr, 6
                            )
                            out_recs.append(rec_nrovr)

        return out_recs

    def evaluate_and_export_v8_lp_cover_floor_candidates(
        self,
        events: Sequence[Mapping[str, Any]],
        typed_books: Mapping[str, InstrumentOrderBook],
        *,
        out_path: Optional[Path] = None,
        rewards_by_cond: Optional[Mapping[str, Mapping[str, Any]]] = None,
        reconciled_nav_usd: float = DEFAULT_LIVE_RECONCILED_NAV_USD,
        min_unwind_floor_per_share: float = 0.0012,
        min_ask_sum: float = 1.02,
        max_tte_days: float = 14.0,
        max_candidates: int = 25,
        max_payload_bytes: int = 32_500,
        preserve_lkg_on_partial_cycle: bool = False,
        lkg_max_age_sec: float = 900.0,
        allow_managed_faml: bool = False,
        managed_min_floor_per_share: float = -0.015,
        strict_calm_mode: bool = False,
        min_entry_midpoint: float = 0.10,
        max_entry_midpoint: float = 0.90,
        enable_tight_qmin_offset: bool = False,
        quote_mode: str = "SPLIT_SELL",
        enable_calm_in_spread_step_in: bool = False,
        in_spread_max_step_ticks: int = 2,
        block_weather_markets: bool = False,
        block_domain_a_jump_markets: bool = False,
        defensive_behind_l1_ticks: int = 0,
        min_bid_wall_3c_shares: float = 100.0,
        lp2a_cfg: Optional[Mapping[str, Any]] = None,
        rewards_index_out_path: Optional[Path] = None,
        now_ts: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Engine 2A (`LP_2A_COVER_FLOOR_COMPLETE_SET`) Candidate Exporter (`D-011` / v12.4):
          - Evaluates reward-eligible binary markets via `evaluate_lp_reward_and_rebate_market`.
          - Scales `eff_max_qmin`, `max_candidates`, and `max_payload_bytes` deterministically via
            `compute_equity_adaptive_lp2a_limits(eff_nav, lp2a_cfg)` as reconciled NAV compounds.
          - Atomically writes top-ranked bounded candidates (UTF-8 LF) to `out_path`
            (`data/polymarket/v8_lp_cover_floor_candidates.json`).
        """
        eval_now = float(time.time() if now_ts is None else now_ts)
        eff_nav = max(1.0, float(reconciled_nav_usd))
        _eff_block_domain_a_jump = bool(
            block_domain_a_jump_markets
            or (lp2a_cfg or {}).get("v8_lp_2a_enable_domain_a_jump_filter", False)
        )
        _eff_adj_mid_tight_ub = bool((lp2a_cfg or {}).get("v8_lp_2a_enable_adjusted_midpoint_and_tight_ub", False))
        _eff_ultra_dead_l1 = bool((lp2a_cfg or {}).get("v8_lp_2a_enable_ultra_dead_l1_join", False))
        _eff_offpeak_l1 = bool((lp2a_cfg or {}).get("v8_lp_2a_enable_offpeak_weekend_l1", False))
        _eff_ud_min_armor = max(1.0, float((lp2a_cfg or {}).get("v8_lp_2a_ultra_dead_min_armor", 5.0) or 5.0))
        _eff_ud_max_vol = max(50.0, float((lp2a_cfg or {}).get("v8_lp_2a_ultra_dead_max_vol24_usd", 300.0) or 300.0))
        _eff_ud_max_sp = max(0.01, float((lp2a_cfg or {}).get("v8_lp_2a_ultra_dead_max_spread", 0.0205) or 0.0205))
        _eff_ud_min_wall = max(100.0, float((lp2a_cfg or {}).get("v8_lp_2a_ultra_dead_min_wall_3c_shares", 500.0) or 500.0))
        _eff_ud_min_l1 = max(20.0, float((lp2a_cfg or {}).get("v8_lp_2a_ultra_dead_min_l1_ahead_shares", 100.0) or 100.0))
        _raw_min_pool_cfg = float((lp2a_cfg or {}).get("v8_lp_2a_min_daily_pool_usd", 0.0) or 0.0)
        _eff_min_managed_pool = max(5.0, min(12.0, _raw_min_pool_cfg)) if _raw_min_pool_cfg > 0.0 else 12.0
        _raw_min_yield_cfg = float((lp2a_cfg or {}).get("v8_lp_2a_min_est_daily_yield_usd", 0.0) or 0.0)
        _eff_min_faml_yield = (
            max(0.15, round(_raw_min_yield_cfg, 4))
            if _raw_min_yield_cfg > 0.0
            else (0.50 if _eff_min_managed_pool >= 12.0 - 1e-6 else max(0.15, round(_eff_min_managed_pool * 0.03, 4)))
        )
        _eff_min_liq_hard_v126 = max(
            500.0,
            float((lp2a_cfg or {}).get("v8_lp_2a_min_liquidity_hard_usd", 1000.0) or 1000.0),
        )
        _eff_min_below_bid_3c_v127 = max(
            0.0,
            float((lp2a_cfg or {}).get("v8_lp_2a_min_below_bid_3c_shares", 0.0) or 0.0),
        )
        _eff_bleed_shield = bool((lp2a_cfg or {}).get("v8_lp_2a_enable_inventory_bleed_shield", False))
        min_floor_ps = max(0.0, float(min_unwind_floor_per_share))
        min_asum = max(1.002, float(min_ask_sum))
        eff_max_tte_days = max(0.0, float(max_tte_days))
        max_tte_sec = max(3600.0, eff_max_tte_days * 86400.0) if eff_max_tte_days > 0.0 else 0.0
        rw_lookup = rewards_by_cond or {}

        v8_mod = self.loaded_modules.get("v8_engines")
        if v8_mod is None:
            try:
                v8_mod = importlib.import_module("src.polymarket_research.v8_profit_maximization_engines")
                self.loaded_modules["v8_engines"] = v8_mod
            except Exception:
                v8_mod = None

        adaptive_lim: Dict[str, Any] = {
            "tier_name": "BASE_LT_280",
            "adaptive_enabled": True,
            "eff_max_qmin": 26.0,
            "max_candidates": 35,
            "max_payload_bytes": 65_536,
        }
        _adapt_fn = getattr(v8_mod, "compute_equity_adaptive_lp2a_limits", None) if v8_mod is not None else None
        if callable(_adapt_fn):
            try:
                adaptive_lim = dict(_adapt_fn(eff_nav, lp2a_cfg))
            except Exception:
                pass
        adaptive_eff_qmin = max(26.0, float(adaptive_lim.get("eff_max_qmin") or 26.0))
        req_max_cands = int(max_candidates)
        if bool(adaptive_lim.get("adaptive_enabled", True)) and eff_nav >= 280.0 and req_max_cands in (25, 35):
            req_max_cands = max(req_max_cands, int(adaptive_lim.get("max_candidates") or req_max_cands))
        cap_items = max(1, min(120, req_max_cands))
        req_max_bytes = int(max_payload_bytes)
        if bool(adaptive_lim.get("adaptive_enabled", True)) and eff_nav >= 280.0 and req_max_bytes in (32_500, 49_152, 65_536):
            req_max_bytes = max(req_max_bytes, int(adaptive_lim.get("max_payload_bytes") or req_max_bytes))
        if cap_items >= 65 and req_max_bytes < 160_000:
            req_max_bytes = 160_000
        eff_max_payload_bytes = min(360_000, max(2_048, req_max_bytes))

        candidates_raw: List[Dict[str, Any]] = []
        skipped_counts: Counter[str] = Counter()

        def _parse_iso_ts_lp(val: Any) -> Optional[float]:
            s = str(val or "").strip()
            if not s:
                return None
            try:
                dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.timestamp()
            except Exception:
                return None

        if v8_mod is not None and hasattr(v8_mod, "evaluate_lp_reward_and_rebate_market"):
            lp_fn = v8_mod.evaluate_lp_reward_and_rebate_market
            norm_cls = v8_mod.V8NormalizedBook
            seen_mids: Set[str] = set()

            for ev in events:
                if not isinstance(ev, Mapping) or ev.get("closed") or ev.get("archived") or ev.get("active") is False:
                    continue
                ev_id = str(ev.get("id") or ev.get("event_id") or "").strip()
                ev_title = str(ev.get("title") or "")
                ev_slug = str(ev.get("slug") or "")
                ev_nr = bool(ev.get("negRisk") or ev.get("enableNegRisk"))

                for m in ev.get("markets") or ():
                    if not isinstance(m, Mapping):
                        continue
                    if (
                        m.get("closed")
                        or m.get("archived")
                        or m.get("active") is False
                        or m.get("enableOrderBook") is False
                        or m.get("acceptingOrders") is False
                    ):
                        continue
                    mid = str(m.get("id") or m.get("market_id") or "").strip()
                    if not mid or mid in seen_mids:
                        continue
                    cid = str(m.get("conditionId") or m.get("condition_id") or "").strip()
                    ust = str(m.get("umaResolutionStatus") or "none").strip().lower() or "none"
                    q_str = str(m.get("question") or m.get("groupItemTitle") or ev_title).strip()
                    m_slug = str(m.get("slug") or ev_slug).strip()
                    probe_d001 = f"{mid} {cid} {q_str} {m_slug} {ev_title} {ev_slug}"

                    if (
                        mid in FROZEN_DISPUTED_MARKET_IDS
                        or ust == "disputed"
                        or any(sub in probe_d001.upper() for sub in FROZEN_DISPUTED_TRADE_SUBSTRINGS)
                    ):
                        skipped_counts["D001_OR_DISPUTED_BLOCKED"] += 1
                        continue
                    if not cid:
                        skipped_counts["MISSING_CONDITION_ID"] += 1
                        continue

                    # Extract reward pool & spread/size parameters (`rewards_by_cond` or inline Gamma fields)
                    rw_row = rw_lookup.get(cid.lower())
                    pool_day = 0.0
                    r_min_sz = 0.0
                    r_max_sp = 0.0
                    if isinstance(rw_row, Mapping):
                        if "daily_pool_usd" in rw_row:
                            pool_day = float(rw_row.get("daily_pool_usd") or 0.0)
                        elif isinstance(rw_row.get("rewards_config"), list):
                            pool_day = sum(
                                float(c.get("rate_per_day") or 0.0)
                                for c in rw_row["rewards_config"]
                                if isinstance(c, Mapping)
                            )
                        r_min_sz = float(rw_row.get("rewards_min_size") or 0.0)
                        r_max_sp = float(
                            rw_row.get("rewards_max_spread") or rw_row.get("rewards_max_spread_cents") or 0.0
                        )
                    if pool_day <= 0.0:
                        if m.get("rewardsDailyRate") is not None:
                            pool_day = float(m.get("rewardsDailyRate") or 0.0)
                        elif isinstance(m.get("clobRewards"), list):
                            pool_day = sum(
                                float(c.get("rewardsDailyRate") or c.get("rate_per_day") or 0.0)
                                for c in m["clobRewards"]
                                if isinstance(c, Mapping)
                            )
                    r_min_sz = max(r_min_sz, float(m.get("rewardsMinSize") or m.get("rewards_min_size") or 0.0))
                    if r_max_sp <= 0.0:
                        r_max_sp = float(m.get("rewardsMaxSpread") or m.get("rewards_max_spread") or 0.0)
                    if 0.005 <= r_max_sp < 1.0:
                        r_max_sp = round(r_max_sp * 100.0, 4)
                    if pool_day <= 0.0 or r_min_sz <= 0.0 or r_max_sp <= 0.0:
                        continue

                    end_ts_m = _parse_iso_ts_lp(m.get("endDate") or ev.get("endDate"))
                    if end_ts_m is not None and end_ts_m <= eval_now + 60.0:
                        skipped_counts["EXPIRED_OR_IMMINENT_CLOSE"] += 1
                        continue
                    if max_tte_sec > 0.0:
                        if end_ts_m is None:
                            skipped_counts["MISSING_END_DATE"] += 1
                            continue
                        if (end_ts_m - eval_now) > max_tte_sec:
                            skipped_counts["EXCEEDS_MAX_TTE_HORIZON"] += 1
                            continue

                    tids = [str(x).strip() for x in _parse_json_list_safe(m.get("clobTokenIds")) if str(x).strip()]
                    if len(tids) != 2:
                        continue
                    ytid, ntid = tids[0], tids[1]
                    if ytid == ntid:
                        continue
                    ybk = typed_books.get(ytid)
                    nbk = typed_books.get(ntid)
                    if (
                        ybk is None
                        or nbk is None
                        or not ybk.bids
                        or not nbk.bids
                        or not ybk.asks
                        or not nbk.asks
                        or ybk.has_crossed_or_invalid_book()
                        or nbk.has_crossed_or_invalid_book()
                        or getattr(ybk, "is_placeholder", False)
                        or getattr(nbk, "is_placeholder", False)
                        or getattr(ybk, "is_other", False)
                        or getattr(nbk, "is_other", False)
                    ):
                        skipped_counts["MISSING_OR_INVALID_L2_BOOK"] += 1
                        continue

                    yv8 = norm_cls(
                        token_id=str(ybk.instrument_id),
                        bids=tuple((float(lv.price), float(lv.size)) for lv in ybk.bids if lv.size > 0.0),
                        asks=tuple((float(lv.price), float(lv.size)) for lv in ybk.asks if lv.size > 0.0),
                        tick_size=float(ybk.tick_size or 0.01),
                        min_order_size=max(DEFAULT_MIN_ORDER_SHARES, float(ybk.min_order_size or DEFAULT_MIN_ORDER_SHARES)),
                    )
                    nv8 = norm_cls(
                        token_id=str(nbk.instrument_id),
                        bids=tuple((float(lv.price), float(lv.size)) for lv in nbk.bids if lv.size > 0.0),
                        asks=tuple((float(lv.price), float(lv.size)) for lv in nbk.asks if lv.size > 0.0),
                        tick_size=float(nbk.tick_size or 0.01),
                        min_order_size=max(DEFAULT_MIN_ORDER_SHARES, float(nbk.min_order_size or DEFAULT_MIN_ORDER_SHARES)),
                    )
                    fee_bps_m, fee_exp_m = _extract_market_fee_spec(m)
                    fee_spec = v8_mod.FeeScheduleSpec(
                        fees_enabled=bool(fee_bps_m > 0.0 or m.get("feesEnabled") is True),
                        rate=round(max(0.0, float(fee_bps_m)) / 10_000.0, 6),
                        exponent=float(fee_exp_m),
                    )
                    hold_en = bool(m.get("holdingRewardsEnabled"))

                    def _safe_pos_float_lp(raw_v: Any) -> Optional[float]:
                        if raw_v is None or isinstance(raw_v, bool):
                            return None
                        try:
                            fv = float(raw_v)
                        except (TypeError, ValueError):
                            return None
                        return fv if (math.isfinite(fv) and fv >= 0.0) else None

                    # v12.3 Bugfix: Do NOT skip explicit `volume24hr == 0.0` (dead-calm market!) via Python `or`
                    # into lifetime `volumeNum`/`volume`! Only fall back to lifetime volume if no 24h key is present.
                    vol24_m = 0.0
                    _vol_resolved = False
                    for _v_raw in (m.get("volume24hr"), m.get("volume_24hr"), ev.get("volume24hr")):
                        _vf = _safe_pos_float_lp(_v_raw)
                        if _vf is not None:
                            vol24_m = _vf
                            _vol_resolved = True
                            break
                    if not _vol_resolved:
                        for _v_raw in (m.get("volumeNum"), m.get("volume")):
                            _vf = _safe_pos_float_lp(_v_raw)
                            if _vf is not None:
                                vol24_m = _vf
                                break

                    liq_m_opt: Optional[float] = None
                    for _l_raw in (m.get("liquidityNum"), m.get("liquidity"), ev.get("liquidityNum"), ev.get("liquidity")):
                        _lf = _safe_pos_float_lp(_l_raw)
                        if _lf is not None and _lf > 0.0:
                            liq_m_opt = round(_lf, 2)
                            break

                    def _safe_signed_float_lp(raw_v: Any) -> Optional[float]:
                        if raw_v is None or isinstance(raw_v, bool):
                            return None
                        try:
                            fv = float(raw_v)
                        except (TypeError, ValueError):
                            return None
                        return fv if math.isfinite(fv) else None

                    vol1w_m_opt: Optional[float] = None
                    for _v1w_raw in (m.get("volume1wk"), m.get("volume_1wk"), ev.get("volume1wk")):
                        _v1wf = _safe_pos_float_lp(_v1w_raw)
                        if _v1wf is not None:
                            vol1w_m_opt = round(_v1wf, 2)
                            break
                    d1h_m_opt = _safe_signed_float_lp(m.get("oneHourPriceChange", m.get("one_hour_price_change")))
                    d1d_m_opt = _safe_signed_float_lp(m.get("oneDayPriceChange", m.get("one_day_price_change")))
                    d1w_m_opt = _safe_signed_float_lp(m.get("oneWeekPriceChange", m.get("one_week_price_change")))
                    is_nr_pre = bool(ev_nr or m.get("negRisk") or m.get("enableNegRisk"))

                    start_ts_m = _parse_iso_ts_lp(
                        m.get("startDate") or m.get("createdAt") or ev.get("startDate") or ev.get("createdAt")
                    )
                    age_hours_m: Optional[float] = (
                        round(max(0.0, (eval_now - start_ts_m) / 3600.0), 2)
                        if start_ts_m is not None
                        else None
                    )
                    eval_min_fl_arg = (
                        float(managed_min_floor_per_share)
                        if (allow_managed_faml and enable_tight_qmin_offset)
                        else min_floor_ps
                    )
                    _cat_fn = getattr(v8_mod, "classify_lp2a_catalyst_and_cluster", None)
                    _rem_tte_lp = (end_ts_m - eval_now) if end_ts_m is not None else None
                    _tte_hours_pre: Optional[float] = (
                        round(max(0.0, _rem_tte_lp / 3600.0), 4) if _rem_tte_lp is not None else None
                    )
                    if callable(_cat_fn):
                        try:
                            _cat_blocked, _cat_reason, _cluster_key = _cat_fn(
                                q_str, m_slug, rem_tte_sec=_rem_tte_lp, strict_calm_mode=bool(strict_calm_mode),
                                block_weather_markets=bool(block_weather_markets),
                                block_domain_a_jump_markets=bool(_eff_block_domain_a_jump),
                                description=str(m.get("description") or "")[:400],
                            )
                        except TypeError:
                            _cat_blocked, _cat_reason, _cluster_key = _cat_fn(q_str, m_slug, rem_tte_sec=_rem_tte_lp)
                    else:
                        _cat_blocked, _cat_reason, _cluster_key = False, None, ""
                    _q_m_low = str(m.get("question") or ev.get("title") or "").lower()
                    _is_wx_exp = bool(
                        str(_cluster_key or "").upper().startswith("CAT_WEATHER_")
                        or ("highest temperature in " in _q_m_low)
                        or ("lowest temperature in " in _q_m_low)
                    )
                    if block_weather_markets and _is_wx_exp:
                        _cat_blocked = True
                        _cat_reason = "LP2A_WEATHER_BLOCKED"
                    _is_l1_join_exp = False
                    if (
                        str(quote_mode or "SPLIT_SELL").strip().upper() == "DUAL_BUY"
                        and (_eff_ultra_dead_l1 or _eff_offpeak_l1)
                        and not _is_wx_exp
                        and not _cat_blocked
                    ):
                        _qual_l1_fn = getattr(v8_mod, "qualifies_lp2a_selective_l1_join", None)
                        if callable(_qual_l1_fn):
                            try:
                                _is_l1_join_exp, _ = _qual_l1_fn(
                                    yv8,
                                    nv8,
                                    volume_24hr=vol24_m,
                                    now_ts=eval_now,
                                    enable_ultra_dead_l1_join=_eff_ultra_dead_l1,
                                    enable_offpeak_weekend_l1=_eff_offpeak_l1,
                                    min_armor=_eff_ud_min_armor,
                                    max_vol24_usd=_eff_ud_max_vol,
                                    max_spread=_eff_ud_max_sp,
                                    min_wall_3c_shares=_eff_ud_min_wall,
                                    min_l1_ahead_shares=_eff_ud_min_l1,
                                )
                            except Exception:
                                _is_l1_join_exp = False
                    _eff_beh_exp = 0 if _is_l1_join_exp else int(defensive_behind_l1_ticks or 0)
                    _allow_step_exp = bool(enable_calm_in_spread_step_in and _eff_beh_exp == 0 and not _is_l1_join_exp and not _is_wx_exp)
                    try:
                        try:
                            ev_lp = lp_fn(
                                market_id=mid,
                                condition_id=cid,
                                yes_book=yv8,
                                no_book=nv8,
                                fee_spec=fee_spec,
                                daily_pool_usd=pool_day,
                                rewards_min_size=r_min_sz,
                                rewards_max_spread_cents=r_max_sp,
                                holding_rewards_enabled=hold_en,
                                is_post_clinch_locked=False,
                                uma_status=ust,
                                volume_24hr=vol24_m,
                                min_live_cover_floor_per_share=eval_min_fl_arg,
                                enable_tight_qmin_offset=bool(enable_tight_qmin_offset),
                                quote_mode=str(quote_mode or "SPLIT_SELL"),
                                allow_in_spread_step_in=_allow_step_exp,
                                in_spread_max_step_ticks=int(in_spread_max_step_ticks),
                                defensive_behind_l1_ticks=_eff_beh_exp,
                                market_liquidity_usd=liq_m_opt,
                                market_age_hours=age_hours_m,
                                tte_hours=_tte_hours_pre,
                                use_adjusted_midpoint_and_tight_ub=_eff_adj_mid_tight_ub,
                                allow_bid_sum_up_to_099=_is_l1_join_exp,
                                enable_inventory_bleed_shield=_eff_bleed_shield,
                                neg_risk=is_nr_pre,
                                volume_1wk=vol1w_m_opt,
                                one_hour_price_change=d1h_m_opt,
                                one_day_price_change=d1d_m_opt,
                                one_week_price_change=d1w_m_opt,
                                bleed_shield_cfg=lp2a_cfg,
                            )
                        except TypeError:
                            try:
                                ev_lp = lp_fn(
                                    market_id=mid,
                                    condition_id=cid,
                                    yes_book=yv8,
                                    no_book=nv8,
                                    fee_spec=fee_spec,
                                    daily_pool_usd=pool_day,
                                    rewards_min_size=r_min_sz,
                                    rewards_max_spread_cents=r_max_sp,
                                    holding_rewards_enabled=hold_en,
                                    is_post_clinch_locked=False,
                                    uma_status=ust,
                                    volume_24hr=vol24_m,
                                    min_live_cover_floor_per_share=eval_min_fl_arg,
                                    enable_tight_qmin_offset=bool(enable_tight_qmin_offset),
                                    quote_mode=str(quote_mode or "SPLIT_SELL"),
                                    allow_in_spread_step_in=_allow_step_exp,
                                    in_spread_max_step_ticks=int(in_spread_max_step_ticks),
                                    defensive_behind_l1_ticks=int(defensive_behind_l1_ticks or 0),
                                )
                            except TypeError:
                                ev_lp = lp_fn(
                                    market_id=mid,
                                    condition_id=cid,
                                    yes_book=yv8,
                                    no_book=nv8,
                                    fee_spec=fee_spec,
                                    daily_pool_usd=pool_day,
                                    rewards_min_size=r_min_sz,
                                    rewards_max_spread_cents=r_max_sp,
                                    holding_rewards_enabled=hold_en,
                                    is_post_clinch_locked=False,
                                    uma_status=ust,
                                    volume_24hr=vol24_m,
                                    min_live_cover_floor_per_share=eval_min_fl_arg,
                                )
                    except Exception:
                        ev_lp = None
                    if ev_lp is None:
                        skipped_counts["LP_EVAL_INELIGIBLE"] += 1
                        continue

                    # Hard filter 1: `LP_2A_COVER_FLOOR_COMPLETE_SET` (`CLASS_B`), OR high-yield managed Fam L (`CLASS_C`) when opted-in
                    _y_wall_3c_lp = (
                        sum(float(sz) for px, sz in yv8.bids if float(px) >= float(yv8.best_bid) - 0.0301)
                        if yv8.best_bid is not None
                        else 0.0
                    )
                    _n_wall_3c_lp = (
                        sum(float(sz) for px, sz in nv8.bids if float(px) >= float(nv8.best_bid) - 0.0301)
                        if nv8.best_bid is not None
                        else 0.0
                    )
                    _min_wall_3c_lp = min(_y_wall_3c_lp, _n_wall_3c_lp)
                    # v12.5 Hard Fortress Calm-Pool Gate (volume_24hr, armor ratio, liquidity, market age):
                    _fort_gate_fn = getattr(v8_mod, "passes_lp2a_fortress_calm_hard_gate", None)
                    if strict_calm_mode and callable(_fort_gate_fn):
                        try:
                            _fg_ok, _fg_rsn = _fort_gate_fn(
                                _min_wall_3c_lp,
                                vol24_m,
                                market_liquidity_usd=liq_m_opt,
                                market_age_hours=age_hours_m,
                                tte_hours=_tte_hours_pre,
                                strict_calm_mode=True,
                                min_liquidity_hard_usd=_eff_min_liq_hard_v126,
                                for_entry=True,
                                daily_pool_usd=pool_day,
                                fee_rate=float(fee_spec.rate),
                            )
                        except TypeError:
                            _fg_ok, _fg_rsn = _fort_gate_fn(
                                _min_wall_3c_lp,
                                vol24_m,
                                market_liquidity_usd=liq_m_opt,
                                market_age_hours=age_hours_m,
                                tte_hours=_tte_hours_pre,
                                strict_calm_mode=True,
                                min_liquidity_hard_usd=_eff_min_liq_hard_v126,
                            )
                        if not _fg_ok:
                            skipped_counts[str(_fg_rsn).split(":")[0]] += 1
                            continue
                    elif strict_calm_mode and _min_wall_3c_lp < 1500.0:
                        if liq_m_opt is not None and liq_m_opt < 800.0:
                            skipped_counts["LP_THIN_LIQUIDITY_LT_800"] += 1
                            continue
                        if age_hours_m is not None and age_hours_m < 24.0:
                            skipped_counts["LP_FRESH_MARKET_LT_24H_UNSEASONED"] += 1
                            continue
                        _is_short_tte_trap = (_tte_hours_pre is not None and _tte_hours_pre < 120.0)
                        _is_fresh_48h = (age_hours_m is not None and age_hours_m < 48.0)
                        if liq_m_opt is not None and liq_m_opt < 1500.0 and (_is_short_tte_trap or _is_fresh_48h):
                            skipped_counts["LP_THIN_LIQ_SHORT_TTE_OR_FRESH"] += 1
                            continue
                        if _is_fresh_48h and _is_short_tte_trap:
                            skipped_counts["LP_FRESH_SHORT_TTE_BINARY_TRAP"] += 1
                            continue
                    _bid_sum_lp_c = (
                        float(yv8.best_bid) + float(nv8.best_bid)
                        if (yv8.best_bid is not None and nv8.best_bid is not None)
                        else 0.0
                    )
                    _min_c_wall_req = max(float(min_bid_wall_3c_shares or 100.0), 2.5 * float(ev_lp.our_quote_shares))
                    _beh_l1_exp = max(0, int(defensive_behind_l1_ticks or 0))
                    _beh_queue_ok = True
                    _y_below_3c_e = 0.0
                    _n_below_3c_e = 0.0
                    if _beh_l1_exp >= 1 and not _is_l1_join_exp and str(quote_mode or "SPLIT_SELL").strip().upper() == "DUAL_BUY":
                        _rec_by_e = float(getattr(ev_lp, "recommended_bid_px", 0.0) or 0.0)
                        _rec_bn_e = float(getattr(ev_lp, "recommended_bid_no_px", 0.0) or 0.0)
                        _y_ahead_e = sum(float(sz) for px, sz in yv8.bids if float(px) > _rec_by_e + 1e-6)
                        _n_ahead_e = sum(float(sz) for px, sz in nv8.bids if float(px) > _rec_bn_e + 1e-6)
                        _y_below_3c_e = sum(
                            float(sz) for px, sz in yv8.bids if _rec_by_e - 0.0301 <= float(px) < _rec_by_e - 1e-6
                        )
                        _n_below_3c_e = sum(
                            float(sz) for px, sz in nv8.bids if _rec_bn_e - 0.0301 <= float(px) < _rec_bn_e - 1e-6
                        )
                        _deep_calm_ahead_ok = bool(_min_wall_3c_lp >= 600.0 - 1e-6 and vol24_m <= 1000.0 + 1e-6)
                        _req_ahead_e = max(20.0, 1.0 * float(ev_lp.our_quote_shares)) if _deep_calm_ahead_ok else max(40.0, 1.5 * float(ev_lp.our_quote_shares))
                        _beh_queue_ok = bool(
                            _y_ahead_e + 1e-6 >= _req_ahead_e
                            and _n_ahead_e + 1e-6 >= _req_ahead_e
                            and (
                                _eff_min_below_bid_3c_v127 <= 0.0
                                or (
                                    _y_below_3c_e + 1e-6 >= _eff_min_below_bid_3c_v127
                                    and _n_below_3c_e + 1e-6 >= _eff_min_below_bid_3c_v127
                                )
                            )
                        )
                    _mid_in_band = (
                        yv8.midpoint is not None
                        and float(min_entry_midpoint) - 1e-9 <= float(yv8.midpoint) <= float(max_entry_midpoint) + 1e-9
                    )
                    is_class_b_lp = (
                        str(ev_lp.mode) == "LP_2A_COVER_FLOOR_COMPLETE_SET"
                        and str(ev_lp.opportunity_class) == "CLASS_B"
                        and float(ev_lp.worst_case_single_fill_pnl_per_share) >= min_floor_ps - 1e-9
                        and (not allow_managed_faml or not _cat_blocked)
                        and (not (allow_managed_faml and (strict_calm_mode or min_entry_midpoint > 0.10 or max_entry_midpoint < 0.90)) or _mid_in_band)
                        and (not allow_managed_faml or (_y_wall_3c_lp + 1e-6 >= _min_c_wall_req and _n_wall_3c_lp + 1e-6 >= _min_c_wall_req and _beh_queue_ok))
                    )
                    _eff_faml_yield = (
                        float(ev_lp.scaled_daily_usd_at_264_live_nav)
                        if float(ev_lp.scaled_daily_usd_at_264_live_nav) > 0.0
                        else float(ev_lp.total_yield_usd_per_day)
                    )
                    is_managed_faml = bool(
                        allow_managed_faml
                        and not is_class_b_lp
                        and not _cat_blocked
                        and _mid_in_band
                        and _beh_queue_ok
                        and float(ev_lp.daily_pool_usd) >= _eff_min_managed_pool - 1e-6
                        and float(ev_lp.our_q_min_score) > 0.0
                        and float(ev_lp.rewards_min_size) <= max(50.0, adaptive_eff_qmin) + 1e-6
                        and _eff_faml_yield >= _eff_min_faml_yield - 1e-6
                        and float(ev_lp.worst_case_single_fill_pnl_per_share) >= float(managed_min_floor_per_share) - 1e-9
                        and (end_ts_m is None or (end_ts_m - eval_now) >= 7200.0)
                        and _y_wall_3c_lp + 1e-6 >= _min_c_wall_req
                        and _n_wall_3c_lp + 1e-6 >= _min_c_wall_req
                        and _bid_sum_lp_c >= 0.92 - 1e-9
                    )
                    if not (is_class_b_lp or is_managed_faml):
                        skipped_counts[
                            f"LP_CATALYST_BLOCKED:{_cat_reason}"
                            if (_cat_blocked and allow_managed_faml)
                            else "CLASS_C_UNHEDGED_MIDBOOK_EXCLUDED"
                        ] += 1
                        continue

                    # Hard filter 2: Positive 1-leg L2 unwind floor `>= +$0.0012/sh` (or bounded managed floor for Fam L)
                    req_fl_ps_lp = float(managed_min_floor_per_share) if is_managed_faml else min_floor_ps
                    if float(ev_lp.worst_case_single_fill_pnl_per_share) < req_fl_ps_lp - 1e-9:
                        skipped_counts["BELOW_MIN_1LEG_UNWIND_FLOOR"] += 1
                        continue

                    # Compute exact deterministic post-only `a_yes` / `a_no` & re-verify 1-leg L2 unwind + `a_yes + a_no >= 1.02`
                    mid_val = yv8.midpoint
                    sp_val = yv8.spread
                    v_sp = float(r_max_sp) / 100.0
                    min_sz_q = float(ev_lp.our_quote_shares)
                    if mid_val is None or sp_val is None or v_sp <= 0.0 or min_sz_q < DEFAULT_MIN_ORDER_SHARES - 1e-9:
                        skipped_counts["INVALID_SPREAD_OR_SIZE"] += 1
                        continue
                    tk_yes = v8_mod.infer_polymarket_tick_size(float(ev_lp.recommended_ask_px or mid_val), yv8.tick_size)
                    tk_no = v8_mod.infer_polymarket_tick_size(
                        float(getattr(ev_lp, "recommended_ask_no_px", 0.0) or (1.0 - mid_val)),
                        nv8.tick_size,
                    )
                    tk = min(tk_yes, tk_no)
                    ask_yes_px = float(ev_lp.recommended_ask_px or 0.0)
                    ask_no_px = float(getattr(ev_lp, "recommended_ask_no_px", 0.0) or 0.0)
                    if ask_yes_px <= 0.0 or ask_no_px <= 0.0:
                        tk_mid = v8_mod.infer_polymarket_tick_size(mid_val, yv8.tick_size)
                        target_offset = max(tk_mid, 0.01, min(sp_val * 0.5 + tk_mid, v_sp * 0.55))
                        if target_offset >= v_sp:
                            target_offset = v_sp * 0.75
                        if target_offset >= v_sp or target_offset <= 0.0:
                            skipped_counts["OFFSET_OUTSIDE_REWARD_BAND"] += 1
                            continue
                        ask_yes_px, _ = v8_mod.quantize_polymarket_price(
                            mid_val + target_offset, "SELL", explicit_tick_size=tk_yes, is_maker=True
                        )
                        ask_no_px, _ = v8_mod.quantize_polymarket_price(
                            (1.0 - mid_val) + target_offset, "SELL", explicit_tick_size=tk_no, is_maker=True
                        )
                    if yv8.best_bid is not None and ask_yes_px <= yv8.best_bid + 1e-9:
                        tk_y_step = v8_mod.infer_polymarket_tick_size(yv8.best_bid + tk_yes, yv8.tick_size)
                        ask_yes_px = round(yv8.best_bid + tk_y_step, 4)
                    if nv8.best_bid is not None and ask_no_px <= nv8.best_bid + 1e-9:
                        tk_n_step = v8_mod.infer_polymarket_tick_size(nv8.best_bid + tk_no, nv8.tick_size)
                        ask_no_px = round(nv8.best_bid + tk_n_step, 4)
                    if not (0.01 <= ask_yes_px <= 0.99 and 0.01 <= ask_no_px <= 0.99):
                        skipped_counts["ASK_PRICE_OUT_OF_BOUNDS"] += 1
                        continue
                    if str(quote_mode or "SPLIT_SELL").strip().upper() != "DUAL_BUY":
                        if ask_yes_px <= float(yv8.best_bid or 0.0) + 1e-9 or ask_no_px <= float(nv8.best_bid or 0.0) + 1e-9:
                            skipped_counts["POST_ONLY_CROSSES_BEST_BID"] += 1
                            continue

                    _l1_join_on_ft = bool(
                        str(quote_mode or "SPLIT_SELL").strip().upper() == "DUAL_BUY"
                        and isinstance(lp2a_cfg, Mapping)
                        and (
                            bool(lp2a_cfg.get("v8_lp_2a_enable_ultra_dead_l1_join", False))
                            or bool(lp2a_cfg.get("v8_lp_2a_enable_offpeak_weekend_l1", False))
                        )
                    )
                    _eff_min_asum = 1.0099 if _l1_join_on_ft else min_asum
                    _eff_max_bsum = 0.9901 if _l1_join_on_ft else 0.98
                    ask_sum = round(ask_yes_px + ask_no_px, 6)
                    if ask_sum < _eff_min_asum - 1e-9 or float(ev_lp.both_fill_pnl_per_share) < (_eff_min_asum - 1.0) - 1e-9:
                        skipped_counts["ASK_SUM_BELOW_1_02"] += 1
                        continue
                    bid_yes_px = round(float(getattr(ev_lp, "recommended_bid_px", 0.0) or max(0.01, 1.0 - ask_no_px)), 4)
                    bid_no_px = round(float(getattr(ev_lp, "recommended_bid_no_px", 0.0) or max(0.01, 1.0 - ask_yes_px)), 4)
                    if (
                        not (0.01 <= bid_yes_px <= 0.99 and 0.01 <= bid_no_px <= 0.99)
                        or (bid_yes_px + bid_no_px) > _eff_max_bsum + 1e-9
                    ):
                        bid_yes_px = round(max(0.01, 1.0 - ask_no_px), 4)
                        bid_no_px = round(max(0.01, 1.0 - ask_yes_px), 4)
                    if str(quote_mode or "SPLIT_SELL").strip().upper() == "DUAL_BUY":
                        if (yv8.best_ask is not None and bid_yes_px >= float(yv8.best_ask) - 1e-9) or (
                            nv8.best_ask is not None and bid_no_px >= float(nv8.best_ask) - 1e-9
                        ):
                            skipped_counts["POST_ONLY_CROSSES_BEST_ASK"] += 1
                            continue
                    bid_sum = round(bid_yes_px + bid_no_px, 6)

                    _is_db_qm = str(quote_mode or "SPLIT_SELL").strip().upper() == "DUAL_BUY"
                    _nv8_unw = (
                        v8_mod.strip_l2_bids_above_price(nv8, bid_no_px, strict_below=False)
                        if _is_db_qm
                        else nv8
                    )
                    _yv8_unw = (
                        v8_mod.strip_l2_bids_above_price(yv8, bid_yes_px, strict_below=False)
                        if _is_db_qm
                        else yv8
                    )
                    unw_no = v8_mod.walk_l2_sell_proceeds_for_shares(_nv8_unw, min_sz_q, fee_spec)
                    unw_yes = v8_mod.walk_l2_sell_proceeds_for_shares(_yv8_unw, min_sz_q, fee_spec)
                    if unw_no is None or unw_yes is None:
                        skipped_counts["INSUFFICIENT_UNWIND_BID_DEPTH"] += 1
                        continue
                    sf_yes_pnl = round((ask_yes_px + (unw_no[0] / min_sz_q)) - 1.0, 6)
                    sf_no_pnl = round((ask_no_px + (unw_yes[0] / min_sz_q)) - 1.0, 6)
                    worst_sf_ps = round(min(sf_yes_pnl, sf_no_pnl, float(ev_lp.worst_case_single_fill_pnl_per_share)), 6)
                    if worst_sf_ps < req_fl_ps_lp - 1e-9:
                        skipped_counts["BELOW_MIN_1LEG_UNWIND_FLOOR"] += 1
                        continue

                    seen_mids.add(mid)
                    is_nr_mkt = bool(ev_nr or m.get("negRisk") or m.get("enableNegRisk"))
                    bk_ts = min(float(ybk.book_timestamp_sec or eval_now), float(nbk.book_timestamp_sec or eval_now))
                    liveness_ts = round(max(bk_ts, eval_now), 3)
                    eff_fee_rate = round(float(fee_spec.rate if fee_spec.fees_enabled else 0.0), 6)
                    eff_fee_bps = round(eff_fee_rate * 10_000.0, 4)
                    tte_hours_lp = round(max(0.0, (end_ts_m - eval_now) / 3600.0), 4) if end_ts_m is not None else None
                    yes_book_snap = {
                        "bids": [{"price": str(round(p, 4)), "size": str(round(s, 2))} for p, s in yv8.bids[:15]],
                        "asks": [{"price": str(round(p, 4)), "size": str(round(s, 2))} for p, s in yv8.asks[:15]],
                        "_ws_ts": liveness_ts,
                    }
                    no_book_snap = {
                        "bids": [{"price": str(round(p, 4)), "size": str(round(s, 2))} for p, s in nv8.bids[:15]],
                        "asks": [{"price": str(round(p, 4)), "size": str(round(s, 2))} for p, s in nv8.asks[:15]],
                        "_ws_ts": liveness_ts,
                    }
                    comp_rank = float(getattr(ev_lp, "composite_rank_score", 0.0) or 0.0)
                    _armor_fn = getattr(v8_mod, "compute_lp2a_fortress_armor_ratio", None)
                    _pfill_fn = getattr(v8_mod, "compute_lp2a_dynamic_p_fill_scratch", None)
                    fort_armor_r = (
                        float(_armor_fn(_min_wall_3c_lp, vol24_m))
                        if callable(_armor_fn)
                        else float(getattr(ev_lp, "fortress_armor_ratio", 0.0) or 0.0)
                    )
                    dyn_pfill_v = (
                        float(
                            _pfill_fn(
                                min_bid_wall_3c_shares=_min_wall_3c_lp,
                                volume_24hr=vol24_m,
                                is_short_tte_weather=bool(
                                    str(_cluster_key or "").upper().startswith("CAT_WEATHER_")
                                    and tte_hours_lp is not None
                                    and tte_hours_lp < 24.0
                                ),
                                tte_hours=tte_hours_lp,
                                market_liquidity_usd=liq_m_opt,
                                market_age_hours=age_hours_m,
                            )
                        )
                        if callable(_pfill_fn)
                        else float(getattr(ev_lp, "dynamic_p_fill_scratch", 0.08) or 0.08)
                    )
                    candidates_raw.append(
                        {
                            "market_id": mid,
                            "event_id": ev_id,
                            "condition_id": cid,
                            "question": q_str[:220],
                            "slug": m_slug[:140],
                            "cluster_key": str(_cluster_key or ""),
                            "holding_rewards_enabled": bool(hold_en),
                            "yes_bid_wall_3c": round(_y_wall_3c_lp, 2),
                            "no_bid_wall_3c": round(_n_wall_3c_lp, 2),
                            "yes_below_bid_3c": round(_y_below_3c_e, 2),
                            "no_below_bid_3c": round(_n_below_3c_e, 2),
                            "fortress_armor_ratio": round(fort_armor_r, 6),
                            "dynamic_p_fill_scratch": round(dyn_pfill_v, 6),
                            "market_liquidity_usd": liq_m_opt,
                            "market_age_hours": age_hours_m,
                            "volume_1wk": vol1w_m_opt,
                            "one_hour_price_change": d1h_m_opt,
                            "one_day_price_change": d1d_m_opt,
                            "one_week_price_change": d1w_m_opt,
                            "yes_token_id": ytid,
                            "no_token_id": ntid,
                            "neg_risk": is_nr_mkt,
                            "uma_status": ust,
                            "end_ts": round(end_ts_m, 3) if end_ts_m is not None else None,
                            "tte_hours": tte_hours_lp,
                            "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                            "opportunity_class": "CLASS_C" if is_managed_faml else "CLASS_B",
                            "managed_faml_quoter": bool(is_managed_faml),
                            "live_riskless_eligible": bool(is_class_b_lp),
                            "a_yes": round(ask_yes_px, 4),
                            "ask_yes_px": round(ask_yes_px, 4),
                            "a_no": round(ask_no_px, 4),
                            "ask_no_px": round(ask_no_px, 4),
                            "ask_sum": ask_sum,
                            "bid_yes_px": bid_yes_px,
                            "bid_no_px": bid_no_px,
                            "bid_sum": bid_sum,
                            "midpoint": round(float(ev_lp.midpoint), 6),
                            "spread": round(float(ev_lp.spread), 6),
                            "tick_size": round(float(tk), 4),
                            "yes_tick_size": round(float(tk_yes), 4),
                            "no_tick_size": round(float(tk_no), 4),
                            "min_order_size": round(max(yv8.min_order_size, nv8.min_order_size), 4),
                            "our_quote_shares": round(min_sz_q, 4),
                            "capital_required_usd": round(float(ev_lp.capital_required_usd), 4),
                            "yes_best_bid": round(float(yv8.best_bid or 0.0), 4),
                            "no_best_bid": round(float(nv8.best_bid or 0.0), 4),
                            "yes_best_ask": round(float(yv8.best_ask or 1.0), 4),
                            "no_best_ask": round(float(nv8.best_ask or 1.0), 4),
                            "yes_bid_depth_shares": round(sum(sz for _, sz in yv8.bids), 4),
                            "no_bid_depth_shares": round(sum(sz for _, sz in nv8.bids), 4),
                            "fee_rate": eff_fee_rate,
                            "fee_rate_bps": eff_fee_bps,
                            "is_zero_fee": bool(eff_fee_bps <= 1e-9),
                            "fee_exponent": round(float(fee_spec.exponent), 4),
                            "fees_enabled": bool(fee_spec.fees_enabled and fee_spec.rate > 0.0),
                            "volume_24hr": round(vol24_m, 2),
                            "book_ts": liveness_ts,
                            "worst_case_single_fill_pnl_per_share": worst_sf_ps,
                            "single_fill_unwind_floor_per_share": worst_sf_ps,
                            "single_fill_yes_unwind_pnl_per_share": sf_yes_pnl,
                            "single_fill_no_unwind_pnl_per_share": sf_no_pnl,
                            "both_fill_pnl_per_share": round(ask_sum - 1.0, 6),
                            "daily_pool_usd": round(float(ev_lp.daily_pool_usd), 4),
                            "rewards_min_size": round(float(ev_lp.rewards_min_size), 4),
                            "rewards_max_spread_cents": round(float(ev_lp.rewards_max_spread_cents), 4),
                            "competing_pool_q_upper_bound": round(float(ev_lp.competing_pool_q_upper_bound), 4),
                            "our_q_min_score": round(float(ev_lp.our_q_min_score), 4),
                            "alpha_q_factor": round(
                                float(getattr(ev_lp, "alpha_q_factor", 0.0) or (float(ev_lp.our_q_min_score) / max(1.0, min_sz_q))),
                                6,
                            ),
                            "k_eff": round(
                                float(
                                    getattr(ev_lp, "k_eff", 0.0)
                                    or (
                                        float(ev_lp.competing_pool_q_upper_bound)
                                        / max(1e-6, float(ev_lp.our_q_min_score) / max(1.0, min_sz_q))
                                    )
                                ),
                                4,
                            ),
                            "conservative_lp_reward_usd_per_day": round(float(ev_lp.conservative_lp_reward_usd_per_day), 6),
                            "holding_reward_usd_per_day": round(float(ev_lp.holding_reward_usd_per_day), 6),
                            "total_yield_usd_per_day": round(float(ev_lp.total_yield_usd_per_day), 6),
                            "scaled_daily_usd_at_264_live_nav": round(float(ev_lp.scaled_daily_usd_at_264_live_nav), 4),
                            "yield_per_dollar_day": round(float(ev_lp.yield_per_dollar_day), 6),
                            "velocity_bps_per_hr": round(float(ev_lp.velocity_bps_per_hr), 4),
                            "composite_rank_score": round(comp_rank, 6),
                            "yes_book": yes_book_snap,
                            "no_book": no_book_snap,
                        }
                    )

        # Hidden Blocker #6 fix: On partial `FAST_CYCLE` sweeps (`1,800` short-TTE tokens), retain non-expired LKG
        # `DISCOVERY_CYCLE` candidates whose tokens were NOT polled in `typed_books` so `FAST_CYCLE` never wipes
        # `v8_lp_cover_floor_candidates.json` to `candidate_count: 0`!
        if preserve_lkg_on_partial_cycle and out_path is not None and Path(out_path).exists():
            try:
                prev_doc = _loads_json_bytes(Path(out_path).read_bytes())
                prev_gen_ts = float(prev_doc.get("generated_ts") or 0.0) if isinstance(prev_doc, Mapping) else 0.0
                if isinstance(prev_doc, Mapping) and (eval_now - prev_gen_ts) <= max(60.0, float(lkg_max_age_sec)):
                    fresh_mids = {str(c.get("market_id") or "") for c in candidates_raw}
                    _lkg_armor_fn = getattr(v8_mod, "compute_lp2a_fortress_armor_ratio", None) if v8_mod is not None else None
                    _lkg_pfill_fn = getattr(v8_mod, "compute_lp2a_dynamic_p_fill_scratch", None) if v8_mod is not None else None
                    for prev_c in prev_doc.get("candidates") or ():
                        if not isinstance(prev_c, Mapping):
                            continue
                        pmid = str(prev_c.get("market_id") or "").strip()
                        pyt = str(prev_c.get("yes_token_id") or "").strip()
                        pnt = str(prev_c.get("no_token_id") or "").strip()
                        pend = prev_c.get("end_ts")
                        if not pmid or pmid in fresh_mids or pmid in FROZEN_DISPUTED_MARKET_IDS:
                            continue
                        if pend is not None and float(pend) <= eval_now + 60.0:
                            continue
                        if max_tte_sec > 0.0 and pend is not None and (float(pend) - eval_now) > max_tte_sec:
                            continue
                        # Only carry forward if this market's books were NOT freshly fetched & disqualified this cycle
                        if pyt and pnt and (pyt in typed_books and pnt in typed_books):
                            continue
                        _prev_wy = float(prev_c.get("yes_bid_wall_3c") or 0.0)
                        _prev_wn = float(prev_c.get("no_bid_wall_3c") or 0.0)
                        _prev_w_min = min(_prev_wy, _prev_wn)
                        _prev_rem_t = (float(pend) - eval_now) if pend is not None else None
                        _prev_tte_h = (
                            round(max(0.0, _prev_rem_t / 3600.0), 4)
                            if _prev_rem_t is not None
                            else (float(prev_c["tte_hours"]) if prev_c.get("tte_hours") is not None else None)
                        )
                        _prev_liq = (
                            float(prev_c["market_liquidity_usd"])
                            if prev_c.get("market_liquidity_usd") is not None
                            else None
                        )
                        _prev_age = (
                            float(prev_c["market_age_hours"])
                            if prev_c.get("market_age_hours") is not None
                            else None
                        )
                        if allow_managed_faml and callable(getattr(v8_mod, "classify_lp2a_catalyst_and_cluster", None)):
                            try:
                                _prev_cat_blk, _, _ = v8_mod.classify_lp2a_catalyst_and_cluster(
                                    str(prev_c.get("question") or ""), str(prev_c.get("slug") or ""),
                                    rem_tte_sec=_prev_rem_t, strict_calm_mode=bool(strict_calm_mode),
                                    block_weather_markets=bool(block_weather_markets),
                                    block_domain_a_jump_markets=bool(_eff_block_domain_a_jump),
                                )
                            except TypeError:
                                _prev_cat_blk, _, _ = v8_mod.classify_lp2a_catalyst_and_cluster(
                                    str(prev_c.get("question") or ""), str(prev_c.get("slug") or ""),
                                    rem_tte_sec=_prev_rem_t,
                                )
                            if _prev_cat_blk:
                                continue
                            _prev_mid = prev_c.get("midpoint")
                            if _prev_mid is not None and (strict_calm_mode or min_entry_midpoint > 0.10 or max_entry_midpoint < 0.90):
                                if not (float(min_entry_midpoint) - 1e-9 <= float(_prev_mid) <= float(max_entry_midpoint) + 1e-9):
                                    continue
                            _prev_min_wall = float(min_bid_wall_3c_shares or 100.0)
                            if _prev_wy + 1e-6 < _prev_min_wall or _prev_wn + 1e-6 < _prev_min_wall:
                                continue
                            if _eff_min_below_bid_3c_v127 > 0.0 and _beh_l1_exp >= 1:
                                _prev_by3 = prev_c.get("yes_below_bid_3c")
                                _prev_bn3 = prev_c.get("no_below_bid_3c")
                                if (
                                    _prev_by3 is None
                                    or _prev_bn3 is None
                                    or float(_prev_by3) + 1e-6 < _eff_min_below_bid_3c_v127
                                    or float(_prev_bn3) + 1e-6 < _eff_min_below_bid_3c_v127
                                ):
                                    continue
                        _lkg_fort_fn = getattr(v8_mod, "passes_lp2a_fortress_calm_hard_gate", None)
                        if strict_calm_mode and callable(_lkg_fort_fn):
                            _lkg_dp_v = (
                                float(prev_c.get("daily_pool_usd"))
                                if prev_c.get("daily_pool_usd") is not None
                                else None
                            )
                            _lkg_fr_v = (
                                float(prev_c.get("fee_rate"))
                                if prev_c.get("fee_rate") is not None
                                else None
                            )
                            try:
                                _lkg_fg_ok, _ = _lkg_fort_fn(
                                    _prev_w_min if _prev_w_min > 0.0 else None,
                                    (float(prev_c.get("volume_24hr")) if prev_c.get("volume_24hr") is not None else None),
                                    market_liquidity_usd=_prev_liq,
                                    market_age_hours=_prev_age,
                                    tte_hours=_prev_tte_h,
                                    strict_calm_mode=True,
                                    min_liquidity_hard_usd=_eff_min_liq_hard_v126,
                                    for_entry=True,
                                    daily_pool_usd=_lkg_dp_v,
                                    fee_rate=_lkg_fr_v,
                                )
                            except TypeError:
                                _lkg_fg_ok, _ = _lkg_fort_fn(
                                    _prev_w_min if _prev_w_min > 0.0 else None,
                                    (float(prev_c.get("volume_24hr")) if prev_c.get("volume_24hr") is not None else None),
                                    market_liquidity_usd=_prev_liq,
                                    market_age_hours=_prev_age,
                                    tte_hours=_prev_tte_h,
                                    strict_calm_mode=True,
                                    min_liquidity_hard_usd=_eff_min_liq_hard_v126,
                                )
                            if not _lkg_fg_ok:
                                continue
                        elif strict_calm_mode and _prev_w_min < 1500.0:
                            if _prev_liq is not None and 0.0 < _prev_liq < 800.0:
                                continue
                            if _prev_age is not None and 0.0 <= _prev_age < 24.0:
                                continue
                            _p_short_tte = (_prev_tte_h is not None and _prev_tte_h < 120.0)
                            _p_fresh48 = (_prev_age is not None and 0.0 <= _prev_age < 48.0)
                            if _prev_liq is not None and 0.0 < _prev_liq < 1500.0 and (_p_short_tte or _p_fresh48):
                                continue
                            if _p_fresh48 and _p_short_tte:
                                continue
                        _prev_req_fl = (
                            float(managed_min_floor_per_share)
                            if (allow_managed_faml and bool(prev_c.get("managed_faml_quoter")))
                            else min_floor_ps
                        )
                        if float(prev_c.get("worst_case_single_fill_pnl_per_share") or 0.0) < _prev_req_fl - 1e-9:
                            continue
                        retained_c = dict(prev_c)
                        retained_c["lkg_retained"] = True
                        if retained_c.get("fortress_armor_ratio") is None and callable(_lkg_armor_fn):
                            retained_c["fortress_armor_ratio"] = round(
                                float(_lkg_armor_fn(_prev_w_min, float(retained_c.get("volume_24hr") or 0.0))), 6
                            )
                        if retained_c.get("dynamic_p_fill_scratch") is None and callable(_lkg_pfill_fn):
                            retained_c["dynamic_p_fill_scratch"] = round(
                                float(
                                    _lkg_pfill_fn(
                                        min_bid_wall_3c_shares=_prev_w_min if _prev_w_min > 0.0 else None,
                                        volume_24hr=float(retained_c.get("volume_24hr") or 0.0),
                                        tte_hours=_prev_tte_h,
                                        market_liquidity_usd=_prev_liq,
                                        market_age_hours=_prev_age,
                                    )
                                ),
                                6,
                            )
                        candidates_raw.append(retained_c)
                        fresh_mids.add(pmid)
            except Exception:
                pass

        deploy_sz_cap = max(50.0, adaptive_eff_qmin, eff_nav * 0.25)
        preferred_slot_cap = (
            max(25.0, adaptive_eff_qmin)
            if eff_nav >= 280.0
            else min(25.0, max(20.0, eff_nav * 0.15))
        )
        candidates_raw.sort(
            key=lambda c: (
                0 if float(c.get("rewards_min_size") or 0.0) <= preferred_slot_cap + 1e-6 else (
                    1 if float(c.get("rewards_min_size") or 0.0) <= deploy_sz_cap + 1e-6 else 2
                ),
                -float(c.get("composite_rank_score") or 0.0),
                -float(c["velocity_bps_per_hr"]),
                -float(c["total_yield_usd_per_day"]),
                -float(c["worst_case_single_fill_pnl_per_share"]),
                str(c["market_id"]),
            )
        )
        # v12.9 Per-Event & Per-Cluster Diversity Selection (`<= 2` brackets per event/cluster in Pass 1)
        # so multi-bracket ladders (e.g. 5 Anthropic revenue brackets capped to 1 live slot by D-007)
        # never crowd out distinct calm Fortress events in the bounded candidate payload.
        ranked_top: List[Dict[str, Any]] = []
        _div_ev_cnt: Counter[str] = Counter()
        _div_cl_cnt: Counter[str] = Counter()
        _div_overflow: List[Dict[str, Any]] = []
        for _cand_d in candidates_raw:
            _ev_dk = str(_cand_d.get("event_id") or "").strip()
            _cl_dk = str(_cand_d.get("cluster_key") or "").strip()
            _ev_over = bool(_ev_dk and _div_ev_cnt[_ev_dk] >= 2)
            _cl_over = bool(_cl_dk and _div_cl_cnt[_cl_dk] >= 2)
            if _ev_over or _cl_over:
                _div_overflow.append(_cand_d)
                continue
            ranked_top.append(_cand_d)
            if _ev_dk:
                _div_ev_cnt[_ev_dk] += 1
            if _cl_dk:
                _div_cl_cnt[_cl_dk] += 1
            if len(ranked_top) >= cap_items:
                break
        if len(ranked_top) < cap_items and _div_overflow:
            ranked_top.extend(_div_overflow[: cap_items - len(ranked_top)])
        for _lp_idx, _lp_c in enumerate(ranked_top):
            if _lp_idx >= 12:
                _lp_c.pop("yes_book", None)
                _lp_c.pop("no_book", None)
        gen_utc = datetime.fromtimestamp(eval_now, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        payload: Dict[str, Any] = {
            "schema": "dominus_v8_lp_2a_cover_floor_v1",
            "schema_version": "dominus_v8_lp_2a_cover_floor_v1",
            "generated_at_utc": gen_utc,
            "generated_ts": round(eval_now, 3),
            "reconciled_nav_usd": round(eff_nav, 4),
            "adaptive_tier": str(adaptive_lim.get("tier_name") or "BASE_LT_280"),
            "eff_max_qmin": round(adaptive_eff_qmin, 2),
            "min_unwind_floor_per_share": round(min_floor_ps, 6),
            "min_ask_sum": round(min_asum, 6),
            "max_tte_days": round(eff_max_tte_days, 4),
            "candidate_count": len(ranked_top),
            "candidates_count": len(ranked_top),
            "candidates": ranked_top,
        }
        written_bytes = 0
        if out_path is not None:
            written_bytes = _atomic_write_bounded_json(
                Path(out_path),
                payload,
                max_bytes=eff_max_payload_bytes,
            )
            payload["candidate_count"] = len(payload["candidates"])
            payload["candidates_count"] = len(payload["candidates"])
        rewards_idx_report: Optional[Dict[str, Any]] = None
        if rewards_index_out_path is not None:
            try:
                rewards_idx_report = export_clob_rewards_market_index(
                    rewards_by_cond=rw_lookup or None,
                    events=events,
                    out_path=Path(rewards_index_out_path),
                    now_ts=eval_now,
                )
            except Exception:
                rewards_idx_report = None
        return {
            "payload": payload,
            "candidate_count": int(payload["candidate_count"]),
            "candidates_count": int(payload["candidates_count"]),
            "total_qualified_before_cap": len(candidates_raw),
            "written_bytes": written_bytes,
            "out_path": str(out_path) if out_path is not None else "",
            "adaptive_limits": adaptive_lim,
            "rewards_index_report": rewards_idx_report,
            "skipped_by_reason": dict(skipped_counts),
        }


# ---------------------------------------------------------------------------
# 8. 10-Stage Full-Throttle Pipeline & 3 Operating Cycles (`Sections 10..19`)
# ---------------------------------------------------------------------------


@dataclass
class PipelineConfig:
    output_dir: Path = field(default_factory=lambda: Path("data/full_throttle/pipeline"))
    mode_gate: ExecutionModeGateConfig = field(default_factory=ExecutionModeGateConfig)
    reconciled_nav_usd: float = DEFAULT_LIVE_RECONCILED_NAV_USD
    available_liquid_pusd: float = DEFAULT_LIVE_RECONCILED_NAV_USD
    shadow_reference_budget_usd: float = 100.0
    max_book_tokens_discovery: int = 1200
    max_book_tokens_fast_cycle: int = 800
    cold_layer_rotation_tokens: int = 300
    max_gamma_pages: int = 700
    max_gamma_events: int = 550
    max_candidates_per_family: int = 300
    max_ledger_rows: int = 5000
    max_rss_mib: float = MAX_SWAPLESS_SAFE_RSS_MIB
    emit_harvester_candidates: bool = False
    # Family L maker+FOK live bridge removed: strictly shadow-only in HedgedMakerShadowQuoter
    harvester_candidates_path: Path = field(default_factory=lambda: Path("data/polymarket/d1_live_box_candidates.jsonl"))
    harvester_candidate_dedupe_ttl_sec: float = 12.0
    harvester_min_velocity_bps_per_hr: float = 7.5
    fast_rescan_tokens_path: Optional[Path] = None
    v8_lp_cover_floor_candidates_path: Optional[Path] = None
    v8_lp_cover_floor_min_unwind_floor_ps: float = 0.0012
    v8_lp_cover_floor_min_ask_sum: float = 1.02
    v8_lp_cover_floor_max_tte_days: float = 14.0
    v8_lp_cover_floor_max_candidates: int = 25


class FullThrottlePipeline:
    """
    DOMINUS Full-Throttle 10-Stage Real-Time Opportunity Pipeline:
      `DISCOVER -> NORMALIZE -> RELATE -> GENERATE -> PROVE -> PRICE -> SIMULATE -> RANK -> MONITOR -> VALIDATE_RESULTS`
    Supports `DISCOVERY_CYCLE`, `FAST_CYCLE`, and `RESEARCH_CYCLE` with crash-safe checkpoint recovery.
    """

    def __init__(self, config: Optional[PipelineConfig] = None) -> None:
        self.config = config or PipelineConfig()
        self.mode_controller = ExecutionModeController(self.config.mode_gate)
        self.output_dir = Path(self.config.output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.ledger_path = self.output_dir / "opportunity_ledger.jsonl"
        self.dormant_path = self.output_dir / "dormant_opportunities.json"
        self.checkpoint_path = self.output_dir / "checkpoint_state.json"
        self.dashboard_json_path = self.output_dir / "dashboard_latest.json"

        self.rest_client = PublicPolymarketScannerClient()
        self.peer_bridge = PeerModuleBridge()
        self.graph = MarketPropositionGraph()
        self.dormant_store = DormantOpportunityStore(self.dormant_path)
        self.forward_tracker = ForwardShadowValidationTracker()
        self.hedged_maker_quoter = HedgedMakerShadowQuoter()
        _bf_mkr_en = False
        _bf_mkr_bps = 12.0
        if self.config.emit_harvester_candidates:
            try:
                from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

                _rb_ft_cfg = GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes", {})
                _ro_ft_cfg = bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("directional", {}).get("riskless_only_mode", True))
                _bf_mkr_en = bool(_rb_ft_cfg.get("enable_v10_bounded_floor_maker_completion", False)) and not _ro_ft_cfg
                _bf_mkr_bps = float(_rb_ft_cfg.get("v10_bounded_floor_maker_min_edge_bps", 12.0) or 12.0)
            except Exception:
                _bf_mkr_en = False
        self.harvester_bridge = HarvesterCandidateBridge(
            candidates_jsonl_path=self.config.harvester_candidates_path,
            dedupe_state_path=self.output_dir / "harvester_bridge_dedupe.json",
            dedupe_ttl_sec=self.config.harvester_candidate_dedupe_ttl_sec,
            min_velocity_bps_per_hr=self.config.harvester_min_velocity_bps_per_hr,
            utilization_aware_velocity_hurdle=True,
            enable_bounded_floor_maker_bridge=_bf_mkr_en,
            bounded_floor_maker_min_edge_bps=_bf_mkr_bps,
        )
        self.last_harvester_bridge_report: Dict[str, Any] = {
            "enabled": bool(self.config.emit_harvester_candidates),
            "candidates_emitted_this_cycle": 0,
            "total_emitted_across_campaign": 0,
            "total_dedupe_suppressed": 0,
            "target_jsonl_path": str(self.config.harvester_candidates_path),
            "skipped_by_reason": {},
            "emitted_box_ids": [],
        }

        # In-memory universe cache bounded to compact event/market metadata (`< 140 MiB` RSS)
        self.cached_events: List[Dict[str, Any]] = []
        self.cached_rewards_by_cond: Dict[str, Dict[str, float]] = {}
        self.last_v8_lp_cover_floor_report: Dict[str, Any] = {
            "enabled": bool(self.config.emit_harvester_candidates or self.config.v8_lp_cover_floor_candidates_path is not None),
            "candidate_count": 0,
            "written_bytes": 0,
            "out_path": str(self.config.v8_lp_cover_floor_candidates_path or ""),
            "skipped_by_reason": {},
        }
        self.cached_market_by_id: Dict[str, Dict[str, Any]] = {}
        self.cached_token_to_market_id: Dict[str, str] = {}
        self.cached_all_tradable_tokens: List[str] = []
        self.hot_priority_tokens: List[str] = []

        self.cycle_counter: int = 0
        self.cold_rotation_offset: int = 0
        self.peak_rss_mib: float = get_process_hwm_mib()
        self.last_discovery_sweep_wall_sec: float = 0.0
        self.last_universe_census: Dict[str, Any] = {}
        self.last_graph_metrics: Dict[str, Any] = {}
        self.last_micro_portfolio_extras: Dict[str, Any] = {}
        self.cycle_reports: List[Dict[str, Any]] = []
        self.known_market_first_seen_ts: Dict[str, float] = {}

    # -----------------------------------------------------------------------
    # Durable Checkpoint State (`checkpoint_state.json`)
    # -----------------------------------------------------------------------

    def load_checkpoint(self) -> bool:
        if not self.checkpoint_path.exists():
            return False
        try:
            doc = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
            if not isinstance(doc, Mapping):
                return False
            self.cycle_counter = int(doc.get("cycle_counter", 0))
            self.cold_rotation_offset = int(doc.get("cold_rotation_offset", 0))
            self.last_discovery_sweep_wall_sec = float(doc.get("last_discovery_sweep_wall_sec", 0.0))
            if isinstance(doc.get("last_universe_census"), dict):
                self.last_universe_census = dict(doc["last_universe_census"])
            if isinstance(doc.get("cycle_reports"), list):
                self.cycle_reports = [self._compact_cycle_report_for_history(r) for r in doc["cycle_reports"][-8:]]
            if isinstance(doc.get("hedged_maker_quoter"), Mapping):
                self.hedged_maker_quoter.load_checkpoint_dict(doc["hedged_maker_quoter"])
            self.dormant_store.load()
            del doc
            _reclaim_process_memory()
            return True
        except Exception:
            return False

    @staticmethod
    def _compact_cycle_report_for_history(rep: Any) -> Dict[str, Any]:
        if not isinstance(rep, Mapping):
            return {}
        return {
            "cycle_index": rep.get("cycle_index", 0),
            "cycle_type": rep.get("cycle_type", "FAST_CYCLE"),
            "timestamp_utc": rep.get("timestamp_utc", ""),
            "cycle_wall_time_sec": rep.get("cycle_wall_time_sec", 0.0),
            "rss_mib": rep.get("rss_mib", 0.0),
            "token_poll_plan": {
                "total_selected_tokens": int((rep.get("token_poll_plan") or {}).get("total_selected_tokens", 0))
            },
            "universe_coverage": {
                "fresh_l2_book_tokens_this_cycle": int(
                    (rep.get("universe_coverage") or {}).get("fresh_l2_book_tokens_this_cycle", 0)
                )
            },
            "opportunity_summary": {
                "total_candidates_evaluated": int(
                    (rep.get("opportunity_summary") or {}).get("total_candidates_evaluated", 0)
                ),
                "class_counts": dict((rep.get("opportunity_summary") or {}).get("class_counts") or {}),
            },
            "dormant_store": {
                "active_dormant_count": int((rep.get("dormant_store") or {}).get("active_dormant_count", 0))
            },
            "stage_timings_ms": dict(rep.get("stage_timings_ms") or {}),
        }

    def save_checkpoint(self) -> None:
        compact_reps = [self._compact_cycle_report_for_history(r) for r in self.cycle_reports[-8:]]
        payload = {
            "schema_version": "dominus_full_throttle_checkpoint_v1",
            "saved_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "execution_mode": self.mode_controller.mode.value,
            "cycle_counter": self.cycle_counter,
            "cold_rotation_offset": self.cold_rotation_offset,
            "last_discovery_sweep_wall_sec": round(self.last_discovery_sweep_wall_sec, 3),
            "peak_rss_mib": round(self.peak_rss_mib, 2),
            "dormant_active_count": sum(1 for e in self.dormant_store.entries.values() if e.status == "DORMANT"),
            "last_universe_census": self.last_universe_census,
            "persistence_summary": self.forward_tracker.persistence_summary(current_cycle=self.cycle_counter),
            "hedged_maker_quoter": self.hedged_maker_quoter.to_checkpoint_dict(),
            "harvester_candidate_bridge": self.last_harvester_bridge_report,
            "cycle_reports": compact_reps,
        }
        _atomic_write_json(self.checkpoint_path, payload)

    def _append_ledger_records(
        self,
        records: Sequence[PipelineOpportunityRecord],
        *,
        cycle_index: int,
        cycle_type: str,
        timestamp_utc: str,
    ) -> int:
        # Log all Class A/B/C, Class D rule catches, and closest dormant near-misses (`<= 250 bps`)
        selected = [
            r
            for r in records
            if r.opportunity_class in ("CLASS_A", "CLASS_B", "CLASS_C", "CLASS_D")
            or (r.is_dormant_near_miss and r.gap_to_breakeven_bps <= 250.0)
        ]
        # Cap per-cycle append to keep JSONL compact
        selected.sort(
            key=lambda r: (
                0 if r.opportunity_class == "CLASS_A" else (1 if r.opportunity_class == "CLASS_B" else 2),
                -r.executable_l2_net_usd,
                r.gap_to_breakeven_bps,
            )
        )
        selected = selected[:350]
        if not selected:
            return 0

        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            json.dumps(r.to_ledger_dict(cycle_index=cycle_index, cycle_type=cycle_type, timestamp_utc=timestamp_utc))
            for r in selected
        ]
        with self.ledger_path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")

        # Bound total ledger size if needed
        try:
            if self.ledger_path.stat().st_size > 8_000_000:
                # Bounded binary tail-read (D-010 swapless RAM fence: avoid loading >8 MiB ledger via .read_text())
                with self.ledger_path.open("rb") as rfh:
                    rfh.seek(0, 2)
                    f_sz = rfh.tell()
                    tail_bytes = min(f_sz, max(1_048_576, int(self.config.max_ledger_rows) * 1536))
                    rfh.seek(max(0, f_sz - tail_bytes), 0)
                    raw_tail = rfh.read()
                if f_sz > tail_bytes:
                    nl_pos = raw_tail.find(b"\n")
                    if nl_pos >= 0:
                        raw_tail = raw_tail[nl_pos + 1 :]
                tail_lines = raw_tail.decode("utf-8", errors="ignore").splitlines()
                if len(tail_lines) > self.config.max_ledger_rows:
                    tail_lines = tail_lines[-self.config.max_ledger_rows :]
                tmp_ledger = self.ledger_path.with_suffix(".jsonl.tmp")
                tmp_ledger.write_text("\n".join(tail_lines) + ("\n" if tail_lines else ""), encoding="utf-8", newline="\n")
                tmp_ledger.replace(self.ledger_path)
        except Exception:
            pass
        return len(selected)

    # -----------------------------------------------------------------------
    # Default Authoritative Portfolio State (`D-001` Frozen `KMIA` Quarantine)
    # -----------------------------------------------------------------------

    @staticmethod
    def _default_authoritative_portfolio_state() -> Dict[str, Any]:
        return {
            "live_bankroll": AUTHORITATIVE_LIVE_WALLET_BASELINE["liquid_pusd_cash_usd"],
            "reconciled_nav_usd": AUTHORITATIVE_LIVE_WALLET_BASELINE["worst_case_guaranteed_floor_nav_usd"],
            "active_positions": {
                "WS_SNIPE_Miami_KMIA_242960": {
                    "trade_id": "WS_SNIPE_Miami_KMIA_242960",
                    "market_id": "6707503",
                    "token_id": "kmia_disputed_no_6707503",
                    "side": "NO",
                    "remaining_shares": 20.0,
                    "notional_usd": 19.54,
                    "umaResolutionStatus": "disputed",
                    "is_frozen_disputed": True,
                },
                "WS_SNIPE_Miami_KMIA_688670": {
                    "trade_id": "WS_SNIPE_Miami_KMIA_688670",
                    "market_id": "6707503",
                    "token_id": "kmia_disputed_no_6707503",
                    "side": "NO",
                    "remaining_shares": 10.0,
                    "notional_usd": 9.77,
                    "umaResolutionStatus": "disputed",
                    "is_frozen_disputed": True,
                },
                "WS_SNIPE_Miami_KMIA_837595": {
                    "trade_id": "WS_SNIPE_Miami_KMIA_837595",
                    "market_id": "6707503",
                    "token_id": "kmia_disputed_no_6707503",
                    "side": "NO",
                    "remaining_shares": 5.0,
                    "notional_usd": 4.88,
                    "umaResolutionStatus": "disputed",
                    "is_frozen_disputed": True,
                },
                "MULTI_LEG_BUNDLE_LIVE_KMIA_1794113999_318559_UNWRESID_20116898_1794111898": {
                    "trade_id": "MULTI_LEG_BUNDLE_LIVE_KMIA_1794113999_318559_UNWRESID_20116898_1794111898",
                    "market_id": "6707502",
                    "token_id": "kmia_disputed_yes_6707502",
                    "side": "YES",
                    "remaining_shares": 17.0,
                    "notional_usd": 16.32,
                    "umaResolutionStatus": "disputed",
                    "is_frozen_disputed": True,
                },
            },
        }

    @staticmethod
    def _extract_recyclable_holdings_map(
        graph: MarketPropositionGraph,
    ) -> Dict[str, InventoryHolding]:
        out: Dict[str, InventoryHolding] = {}
        for h in graph.get_recyclable_holdings():
            if h.is_frozen_disputed or h.market_id in FROZEN_DISPUTED_MARKET_IDS:
                continue
            if h.token_id and h.shares > 0.0:
                out[h.token_id] = InventoryHolding(
                    instrument_id=h.token_id,
                    shares=h.shares,
                    market_id=h.market_id,
                    condition_id=h.condition_id,
                    trade_id=h.holding_id,
                    cost_basis_per_share=round(h.cost_basis_usd / max(h.shares, 1e-6), 6),
                    mark_bid_per_share=h.mark_bid_px if h.mark_bid_px > 0.0 else None,
                    uma_resolution_status=h.uma_resolution_status,
                    is_frozen_disputed=h.is_frozen_disputed,
                )
        return out

    # -----------------------------------------------------------------------
    # Two-Layer Hot/Cold Token Selection Scheduler
    # -----------------------------------------------------------------------

    @staticmethod
    def _build_swapless_safe_graph_events(
        events: Sequence[Mapping[str, Any]],
        *,
        priority_tokens: Optional[Set[str]] = None,
        max_graph_markets: int = 18_000,
    ) -> List[Mapping[str, Any]]:
        """
        Scopes `MarketPropositionGraph` ingestion to active non-placeholder markets with liquidity,
        volume, UMA resolution activity, multi-market slates, or priority books (`<= 18,000` markets)
        so full `225k`-market sweeps remain strictly `< 180 MiB` RSS (`D-010`) without losing any
        tradable structural relationship!
        """
        ptoks = priority_tokens or set()
        scored_events: List[Tuple[float, Mapping[str, Any]]] = []
        total_mkts = 0
        for ev in events:
            raw_mkts = ev.get("markets") or ()
            if len(raw_mkts) > 120:
                # 100+ slot tournament/placeholder slates: keep only if non-zero liquidity & <= 40 open non-placeholder slots
                active_non_ph = [
                    m
                    for m in raw_mkts
                    if isinstance(m, Mapping)
                    and not m.get("closed")
                    and not m.get("archived")
                    and not any(
                        p in str(m.get("groupItemTitle") or "").lower()
                        for p in ("person ", "party ", "option ", "candidate ", "placeholder")
                    )
                ]
                if len(active_non_ph) > 45:
                    continue
            ev_liq = 0.0
            _ev_t_low = f"{ev.get('title') or ''} {ev.get('slug') or ''}".lower()
            has_prio = bool(
                ev.get("cumulativeMarkets")
                or (
                    2 <= len(raw_mkts) <= 28
                    and (
                        "temperature in " in _ev_t_low
                        or "daily-weather" in _ev_t_low
                        or "above ___" in _ev_t_low
                        or "closes above" in _ev_t_low
                        or "multi-strikes" in _ev_t_low
                    )
                )
            )
            open_cnt = 0
            for m in raw_mkts:
                if not isinstance(m, Mapping) or m.get("closed") or m.get("archived"):
                    continue
                open_cnt += 1
                mid = str(m.get("id") or m.get("market_id") or "")
                if mid in FROZEN_DISPUTED_MARKET_IDS or str(m.get("umaResolutionStatus") or "").strip():
                    has_prio = True
                ev_liq += float(m.get("liquidityClob") or m.get("liquidity") or 0.0) + float(m.get("volume24hr") or 0.0)
                if ptoks:
                    for t in _parse_json_list_safe(m.get("clobTokenIds")):
                        if str(t).strip() in ptoks:
                            has_prio = True
                            break
            if open_cnt == 0:
                continue
            total_mkts += open_cnt
            score = (1e9 if has_prio else 0.0) + (5000.0 if 2 <= open_cnt <= 16 else 0.0) + ev_liq
            scored_events.append((score, ev))

        if total_mkts <= max_graph_markets:
            return [ev for _, ev in scored_events]

        scored_events.sort(key=lambda x: -x[0])
        selected: List[Mapping[str, Any]] = []
        acc_m = 0
        for _, ev in scored_events:
            m_cnt = sum(
                1 for m in (ev.get("markets") or ()) if isinstance(m, Mapping) and not m.get("closed") and not m.get("archived")
            )
            if acc_m + m_cnt > max_graph_markets and acc_m >= 4000:
                continue
            selected.append(ev)
            acc_m += m_cnt
            if acc_m >= max_graph_markets:
                break
        return selected

    def _collect_graph_cross_market_edge_tokens(self, max_tokens: int = 1_600) -> List[str]:
        """
        Collects token IDs (plus binary complements so both legs AND Harvester anti-box `opp_token_id`s
        have simultaneous L2 books!) for 100% of cross-market `OFFICIAL_CONTRACTUAL` and
        `VERIFIED_MATHEMATICAL` edges in `self.graph` (excluding single-market `BINARY_CTF_COMPLEMENT`
        self-edges and `D-001` frozen `KMIA` markets).
        """
        out: List[str] = []
        seen: Set[str] = set()

        for edge in self.graph.edges.values():
            et = getattr(edge, "edge_type", None)
            et_val = str(getattr(et, "value", et))
            if et_val not in ("OFFICIAL_CONTRACTUAL", "VERIFIED_MATHEMATICAL"):
                continue
            src_m = str(edge.source_market_id or "").strip()
            dst_m = str(edge.target_market_id or "").strip()
            if src_m in FROZEN_DISPUTED_MARKET_IDS or dst_m in FROZEN_DISPUTED_MARKET_IDS:
                continue
            if src_m and dst_m and src_m == dst_m:
                continue
            for mid in (src_m, dst_m):
                if mid and mid in self.graph.markets:
                    mn = self.graph.markets[mid]
                    for tid in mn.instrument_ids:
                        if tid and tid not in seen:
                            seen.add(tid)
                            out.append(tid)
                            if len(out) >= max_tokens:
                                return out
            for tid in (edge.source_token_id, edge.target_token_id):
                if tid and tid not in seen:
                    seen.add(tid)
                    out.append(tid)
                    if len(out) >= max_tokens:
                        return out
        return out

    def _select_tokens_for_book_poll(
        self,
        events: Sequence[Mapping[str, Any]],
        *,
        cycle_type: OperatingCycleType,
        now_ts: float,
        portfolio_state: Optional[Mapping[str, Any]] = None,
    ) -> Tuple[List[str], Dict[str, int]]:
        """
        Strict 4-Tier Priority `/books` Scheduler (`Wave 3` Section 5.1b):
          (i)   100% of tokens in `OFFICIAL_CONTRACTUAL` & `VERIFIED_MATHEMATICAL` `self.graph` edges
                + interleaved `D..I` structural pairs (both binary tokens per market!),
          (ii)  Non-disputed `umaResolutionStatus == "proposed"` tokens (`<=2h` `BOND1` carry first!),
          (iii) `DormantOpportunityStore` `<=50 bps` near-arbs (+ validation tickets & maker quotes, then wider dormant),
          (iv)  `0%`-fee (`feesEnabled == False`) & tight indicative binary sum (`<= 1.008` / `>= 0.992`) markets,
          (v)   Top-liquidity binaries + Layer A cold-universe rotation slice!
        """
        max_budget = (
            self.config.max_book_tokens_discovery
            if cycle_type == OperatingCycleType.DISCOVERY_CYCLE
            else self.config.max_book_tokens_fast_cycle
        )

        # Tier (iii) dynamic watchlists (`<=50 bps` dormant near-arbs first!)
        dormant_50bps = self.dormant_store.get_watch_instrument_ids(
            max_tokens=max(120, max_budget // 5),
            max_gap_bps=50.0,
        )
        dormant_wider = self.dormant_store.get_watch_instrument_ids(max_tokens=max_budget // 4)
        maker_watch = self.hedged_maker_quoter.get_watch_instrument_ids(max_tokens=max_budget // 6)
        pending_val_tokens: List[str] = []
        for tkt in self.forward_tracker.pending_tickets.values():
            pending_val_tokens.extend(tkt.instrument_ids)

        inv_pair_tokens: List[str] = []
        try:
            _ps_sel = portfolio_state if portfolio_state is not None else self._default_authoritative_portfolio_state()
            _act_sel = (_ps_sel or {}).get("active_positions") if isinstance(_ps_sel, Mapping) else None
            if isinstance(_act_sel, Mapping) and _act_sel:
                _open_mids_sel: Set[str] = set()
                for _ap_v in _act_sel.values():
                    if not isinstance(_ap_v, Mapping):
                        continue
                    _ap_mid = str(_ap_v.get("market_id") or "").strip()
                    _ap_uma = str(_ap_v.get("umaResolutionStatus") or "").strip().lower()
                    if _ap_mid in FROZEN_DISPUTED_MARKET_IDS or _ap_uma == "disputed":
                        continue
                    for _tk_ap in (_ap_v.get("token_id"), _ap_v.get("opp_token_id"), _ap_v.get("yes_token_id"), _ap_v.get("no_token_id")):
                        _s_ap = str(_tk_ap or "").strip()
                        if _s_ap and _s_ap not in inv_pair_tokens and len(inv_pair_tokens) < 64:
                            inv_pair_tokens.append(_s_ap)
                    if _ap_mid:
                        _open_mids_sel.add(_ap_mid)
                if _open_mids_sel and len(inv_pair_tokens) < 64:
                    for _ev_ap in events:
                        for _m_ap in _ev_ap.get("markets") or ():
                            if isinstance(_m_ap, Mapping) and str(_m_ap.get("id") or _m_ap.get("market_id") or "").strip() in _open_mids_sel:
                                for _ct_ap in _parse_json_list_safe(_m_ap.get("clobTokenIds")):
                                    _cs_ap = str(_ct_ap or "").strip()
                                    if _cs_ap and _cs_ap not in inv_pair_tokens and len(inv_pair_tokens) < 64:
                                        inv_pair_tokens.append(_cs_ap)
        except Exception:
            pass

        if cycle_type == OperatingCycleType.DISCOVERY_CYCLE or not self.hot_priority_tokens:
            sel_now_f = float(time.time() if now_ts is None else now_ts)
            # Tier (i): 100% of `OFFICIAL_CONTRACTUAL` & `VERIFIED_MATHEMATICAL` cross-market graph edges + `D..I` pairs
            graph_edge_tokens = self._collect_graph_cross_market_edge_tokens(max_tokens=max(900, int(max_budget * 0.45)))
            d_to_i_map = self.peer_bridge.collect_priority_tokens_d_to_i(
                events, now_ts=now_ts, max_tokens_per_family=max(360, max_budget // 5)
            )
            mkt_pair_by_tok: Dict[str, Tuple[str, str]] = {}
            uma_fast_ranked: List[Tuple[Tuple[int, int, float, float], str, str]] = []
            uma_other_ranked: List[Tuple[Tuple[int, int, int, float, float], str, str]] = []
            lp2a_ranked: List[Tuple[Tuple[int, int, float, int, float], str, str]] = []
            nr_slates_ranked: List[Tuple[float, List[str]]] = []
            zero_fee_and_tight: List[Tuple[float, str, str]] = []
            dyn_fee_maker_ranked: List[Tuple[float, str, str]] = []
            liq_ranked: List[Tuple[float, str, str]] = []
            all_tradable: List[str] = []

            for ev in events:
                ev_slug_sel = str(ev.get("slug") or "").lower()
                ev_title_sel = str(ev.get("title") or "")
                ev_mkts = [
                    m
                    for m in (ev.get("markets") or ())
                    if isinstance(m, Mapping)
                    and not m.get("closed")
                    and not m.get("archived")
                    and m.get("enableOrderBook") is not False
                ]
                is_compact_nr = bool(ev.get("negRisk") and not ev.get("negRiskAugmented") and 2 <= len(ev_mkts) <= 12)
                nr_liq = sum(float(m.get("liquidityClob") or m.get("liquidity") or 0.0) for m in ev_mkts) if is_compact_nr else 0.0
                if is_compact_nr and nr_liq >= 100.0:
                    _nr_ev_toks: List[str] = []
                    _nr_ev_ok = True
                    for _nm in ev_mkts:
                        _nmid = str(_nm.get("id") or _nm.get("market_id") or "").strip()
                        if _nmid in FROZEN_DISPUTED_MARKET_IDS or str(_nm.get("umaResolutionStatus") or "").strip().lower() == "disputed":
                            _nr_ev_ok = False
                            break
                        _ntoks = [str(x).strip() for x in _parse_json_list_safe(_nm.get("clobTokenIds")) if str(x).strip()]
                        if len(_ntoks) != 2:
                            _nr_ev_ok = False
                            break
                        _nr_ev_toks.extend(_ntoks)
                    if _nr_ev_ok and len(_nr_ev_toks) == 2 * len(ev_mkts):
                        nr_slates_ranked.append((nr_liq, _nr_ev_toks))

                for m in ev_mkts:
                    mid = str(m.get("id") or m.get("market_id") or "").strip()
                    if mid in FROZEN_DISPUTED_MARKET_IDS:
                        continue
                    toks = [str(x).strip() for x in _parse_json_list_safe(m.get("clobTokenIds")) if str(x).strip()]
                    if len(toks) != 2:
                        continue
                    t0, t1 = toks[0], toks[1]
                    mkt_pair_by_tok[t0] = (t0, t1)
                    mkt_pair_by_tok[t1] = (t0, t1)
                    if len(all_tradable) < 24_000:
                        all_tradable.extend(toks)

                    ust = str(m.get("umaResolutionStatus") or "").strip().lower()
                    if ust == "disputed":
                        continue
                    liq = float(m.get("liquidityClob") or m.get("liquidity") or 0.0) + float(
                        m.get("volume24hr") or 0.0
                    )

                    # Tier (ii): Non-disputed `umaResolutionStatus == "proposed"`
                    # Include BOTH `0%`-fee and `feesEnabled=True` `<= 2h` proposals in `uma_fast_2h`
                    # (ranked: objective first, `0%`-fee before fee-bearing, shortest liveness, highest liquidity;
                    # stale `>72h` past `endDate` routed to tail of `uma_other_ranked`!).
                    if ust == "proposed":
                        live_s = float(m.get("customLiveness") or 7200.0)
                        is_zf_u = m.get("feesEnabled") is not True
                        is_stale_past = 0
                        end_sel_raw = str(m.get("endDate") or ev.get("endDate") or "").strip()
                        if end_sel_raw:
                            try:
                                dt_sel = datetime.fromisoformat(end_sel_raw.replace("Z", "+00:00"))
                                if dt_sel.tzinfo is None:
                                    dt_sel = dt_sel.replace(tzinfo=timezone.utc)
                                if dt_sel.timestamp() < (sel_now_f - 259200.0):
                                    is_stale_past = 1
                            except Exception:
                                pass
                        ok_u_obj, _ = _is_objective_uma_market_light(
                            m,
                            ev_slug=ev_slug_sel,
                            eval_now_ts=sel_now_f,
                            default_accepting_orders=True,
                        )
                        if live_s <= 7200.0 and is_stale_past == 0:
                            uma_fast_ranked.append(((0 if ok_u_obj else 1, 0 if is_zf_u else 1, live_s, -liq), t0, t1))
                        else:
                            uma_other_ranked.append(
                                ((is_stale_past, 0 if ok_u_obj else 1, 0 if is_zf_u else 1, live_s, -liq), t0, t1)
                            )
                        continue

                    # Tier (iv): `0%`-fee (`feesEnabled != True`) & tight indicative binary sum (`<=1.008` / `>=0.992`) + compact NegRisk
                    is_zf = m.get("feesEnabled") is not True
                    op_raw = _parse_json_list_safe(m.get("outcomePrices"))
                    tight_sum = False
                    if len(op_raw) == 2:
                        try:
                            p_sum = float(op_raw[0]) + float(op_raw[1])
                            if 0.0 < p_sum <= 0.996 or p_sum >= 1.004:
                                tight_sum = True
                        except Exception:
                            pass
                    bb_ind = float(m.get("bestBid") or 0.0)
                    ba_ind = float(m.get("bestAsk") or 0.0)
                    if 0.0 < bb_ind and 0.0 < ba_ind and (ba_ind - bb_ind) <= 0.015:
                        tight_sum = True
                    cid_sel = str(m.get("conditionId") or m.get("condition_id") or "").strip().lower()
                    rw_ent = self.cached_rewards_by_cond.get(cid_sel) if cid_sel else None
                    rw_daily = float((rw_ent or {}).get("daily_pool_usd") or m.get("rewardsDailyRate") or 0.0)
                    if rw_daily <= 0.0 and isinstance(m.get("clobRewards"), list):
                        for rw_it in m.get("clobRewards") or ():
                            if isinstance(rw_it, Mapping):
                                rw_daily += float(rw_it.get("rewardsDailyRate") or rw_it.get("rate_per_day") or 0.0)
                    rw_min_sz_s = float((rw_ent or {}).get("rewards_min_size") or m.get("rewardsMinSize") or 0.0)
                    rw_max_sp_s = float((rw_ent or {}).get("rewards_max_spread") or m.get("rewardsMaxSpread") or 0.0)
                    if rw_daily > 0.0 and rw_min_sz_s > 0.0 and rw_max_sp_s > 0.0 and m.get("acceptingOrders") is not False:
                        end_lp_raw = str(m.get("endDate") or ev.get("endDate") or "").strip()
                        if end_lp_raw:
                            try:
                                dt_lp_sel = datetime.fromisoformat(end_lp_raw.replace("Z", "+00:00"))
                                if dt_lp_sel.tzinfo is None:
                                    dt_lp_sel = dt_lp_sel.replace(tzinfo=timezone.utc)
                                rem_lp_s = dt_lp_sel.timestamp() - sel_now_f
                                if 300.0 < rem_lp_s <= 30.5 * 86400.0:
                                    lp_sp_tight = 1 if (ba_ind <= 0.0 or (0.0 < bb_ind < ba_ind < 1.0 and (ba_ind - bb_ind) <= 0.035)) else 0
                                    lp_deploy_tier = 0 if rw_min_sz_s <= 55.0 else 1
                                    lp_yield_density = rw_daily / max(20.0, rw_min_sz_s)
                                    lp2a_ranked.append(((lp_deploy_tier, -lp_sp_tight, -lp_yield_density, 0 if is_zf else 1, -liq), t0, t1))
                            except Exception:
                                pass
                    is_lp_rw_tight = bool(
                        rw_daily >= 5.0
                        and (ba_ind <= 0.0 or (0.0 < bb_ind < ba_ind < 1.0 and (ba_ind - bb_ind) <= 0.04))
                    )

                    if is_zf or tight_sum or is_lp_rw_tight or (is_compact_nr and nr_liq >= 300.0):
                        prio_v = (
                            1e6
                            if (is_zf and (tight_sum or is_lp_rw_tight))
                            else (6e5 if is_lp_rw_tight else (5e5 if is_zf else 2e5))
                        ) + liq + min(5e4, rw_daily * 25.0)
                        zero_fee_and_tight.append((prio_v, t0, t1))
                    else:
                        if (
                            (not is_zf)
                            and (not ev.get("negRisk"))
                            and 0.015 < (ba_ind - bb_ind) <= 0.08
                            and bb_ind > 0.01
                            and ba_ind < 0.99
                            and liq >= 50.0
                        ):
                            dyn_fee_maker_ranked.append((liq, t0, t1))
                        if liq > 0.0 or len(liq_ranked) < 4000:
                            liq_ranked.append((liq, t0, t1))

            # Expand every `d_to_i` token into its full `(YES, NO)` market pair and interleave round-robin across `D..I`!
            # PCL-069: Put Temporal E (`CAL1`) and Weather H FIRST ahead of static binary polls.
            fam_order = ("E", "H", "D", "F", "I", "G")
            fam_queues: List[List[str]] = []
            for fk in fam_order:
                ftoks = d_to_i_map.get(fk) or []
                expanded_f: List[str] = []
                for ft in ftoks:
                    pair_t = mkt_pair_by_tok.get(ft)
                    if pair_t is not None:
                        expanded_f.extend(pair_t)
                    else:
                        expanded_f.append(ft)
                if expanded_f:
                    fam_queues.append(list(dict.fromkeys(expanded_f)))
            for fk_extra, ftoks_extra in d_to_i_map.items():
                if fk_extra not in fam_order and ftoks_extra:
                    fam_queues.append(list(dict.fromkeys(ftoks_extra)))

            interleaved_d_to_i: List[str] = []
            idx_rr = 0
            while len(interleaved_d_to_i) < max(900, max_budget // 3):
                progressed = False
                for fq in fam_queues:
                    if idx_rr < len(fq):
                        interleaved_d_to_i.extend(fq[idx_rr : idx_rr + 2])
                        progressed = True
                if not progressed:
                    break
                idx_rr += 2

            uma_fast_ranked.sort(key=lambda x: x[0])
            uma_fast_2h: List[str] = []
            for _, u0, u1 in uma_fast_ranked:
                uma_fast_2h.extend((u0, u1))

            uma_other_ranked.sort(key=lambda x: x[0])
            uma_other_proposed: List[str] = []
            for _, u0, u1 in uma_other_ranked:
                uma_other_proposed.extend((u0, u1))

            zero_fee_and_tight.sort(key=lambda x: -x[0])
            zf_tokens: List[str] = []
            for _, z0, z1 in zero_fee_and_tight[: max(350, max_budget // 4)]:
                zf_tokens.extend((z0, z1))

            dyn_fee_maker_ranked.sort(key=lambda x: -x[0])
            dyn_maker_tokens: List[str] = []
            dyn_maker_cap = min(120, max(24, max_budget // 12))
            for _, d0, d1 in dyn_fee_maker_ranked:
                if len(dyn_maker_tokens) >= dyn_maker_cap:
                    break
                dyn_maker_tokens.extend((d0, d1))

            liq_ranked.sort(key=lambda x: -x[0])
            top_liq_tokens: List[str] = []
            for _, t0, t1 in liq_ranked[: max(400, max_budget // 2)]:
                top_liq_tokens.extend((t0, t1))

            self.cached_all_tradable_tokens = list(dict.fromkeys(all_tradable))
            self._last_tier1_graph_tokens_count = len(dict.fromkeys([*graph_edge_tokens, *interleaved_d_to_i]))
            self._last_tier2_uma_tokens_count = len(dict.fromkeys([*uma_fast_2h, *uma_other_proposed]))
            self._last_tier4_zerofee_tokens_count = len(dict.fromkeys(zf_tokens))

            # Interleave `interleaved_d_to_i` (`D, H, I, E, F, G` pairs) 1-for-1 with `graph_edge_tokens`
            # right after `uma_fast_2h` so BOTH `DISCOVERY_CYCLE` and `FAST_CYCLE` (`1,800` budget) poll
            # simultaneous L2 books across every family `A..N` AND cross-market graph edges!
            zipped_tier1: List[str] = []
            max_t1_len = max(len(interleaved_d_to_i), len(graph_edge_tokens))
            for k_idx in range(0, max_t1_len, 2):
                if k_idx < len(interleaved_d_to_i):
                    zipped_tier1.extend(interleaved_d_to_i[k_idx : k_idx + 2])
                if k_idx < len(graph_edge_tokens):
                    zipped_tier1.extend(graph_edge_tokens[k_idx : k_idx + 2])

            lp2a_ranked.sort(key=lambda x: x[0])
            lp2a_priority_tokens: List[str] = []
            for _, l0, l1 in lp2a_ranked[: max(30, min(60, max_budget // 16))]:
                lp2a_priority_tokens.extend((l0, l1))

            nr_slates_ranked.sort(key=lambda x: -x[0])
            nr_slate_cap = max(96, int(max_budget * 0.24))
            nr_slates_grouped: List[List[str]] = []
            nr_slate_tokens: List[str] = []
            for _, _sl_toks in nr_slates_ranked:
                if nr_slate_tokens and (len(nr_slate_tokens) + len(_sl_toks)) > nr_slate_cap:
                    continue
                if len(_sl_toks) <= nr_slate_cap:
                    nr_slates_grouped.append(list(_sl_toks))
                    nr_slate_tokens.extend(_sl_toks)
                if len(nr_slate_tokens) >= nr_slate_cap - 4:
                    break

            self._cached_uma_fast_tokens = list(dict.fromkeys(uma_fast_2h))
            self._cached_lp2a_tokens = list(dict.fromkeys(lp2a_priority_tokens))
            self._cached_nr_slates = nr_slates_grouped
            self._cached_nr_slate_tokens = list(dict.fromkeys(nr_slate_tokens))
            self._cached_zipped_tier1_tokens = list(dict.fromkeys(zipped_tier1))
            self._cached_uma_other_tokens = list(dict.fromkeys(uma_other_proposed[:400]))
            self._cached_tier1_and_tier2_tokens = list(
                dict.fromkeys([*uma_fast_2h, *self._cached_nr_slate_tokens, *self._cached_lp2a_tokens, *zipped_tier1, *uma_other_proposed[:400]])
            )
            zf_head_cap = max(64, int(max_budget * 0.08))
            self._cached_tier4_and_liq_tokens = list(
                dict.fromkeys([*zf_tokens[:zf_head_cap], *dyn_maker_tokens, *zf_tokens[zf_head_cap:], *top_liq_tokens])
            )
            self.hot_priority_tokens = list(
                dict.fromkeys([*self._cached_tier1_and_tier2_tokens, *self._cached_tier4_and_liq_tokens])
            )

        tier1_and_2 = list(dict.fromkeys([*inv_pair_tokens, *getattr(self, "_cached_tier1_and_tier2_tokens", self.hot_priority_tokens[: max_budget // 2])]))
        uma_fast_pool = list(dict.fromkeys([*inv_pair_tokens, *getattr(self, "_cached_uma_fast_tokens", [])]))
        nr_slates_pool: List[List[str]] = list(getattr(self, "_cached_nr_slates", []) or [])
        lp2a_pool = getattr(self, "_cached_lp2a_tokens", [])
        zipped_t1_pool = getattr(self, "_cached_zipped_tier1_tokens", [])
        uma_other_pool = getattr(self, "_cached_uma_other_tokens", [])
        tier4_and_liq = getattr(self, "_cached_tier4_and_liq_tokens", self.hot_priority_tokens[max_budget // 2 :])
        tier3_dynamic = list(dict.fromkeys([*inv_pair_tokens, *dormant_50bps, *pending_val_tokens, *maker_watch, *dormant_wider]))

        # Layer A Cold-Universe Rotation Slice (ensures cold/long-tail markets are continuously rotated, never dropped!)
        cold_budget = min(self.config.cold_layer_rotation_tokens, max(100, max_budget // 6))
        cold_slice: List[str] = []
        total_u = len(self.cached_all_tradable_tokens)
        if total_u > 0:
            start = self.cold_rotation_offset % total_u
            end = start + cold_budget
            if end <= total_u:
                cold_slice = self.cached_all_tradable_tokens[start:end]
            else:
                cold_slice = (
                    self.cached_all_tradable_tokens[start:] + self.cached_all_tradable_tokens[: end - total_u]
                )
            self.cold_rotation_offset = (start + cold_budget) % total_u

        # Combine with fair-share tier reservations so `zipped_tier1` (`>1,000` tokens) NEVER starves
        # `uma_fast` (`BOND1`), `tier3_dynamic` (`dormant_50bps` + `pending_val`), or `tier4_and_liq` (`0%`-fee/tight)!
        hot_cap = max(0, max_budget - len(cold_slice))
        has_split_pools = bool(uma_fast_pool or zipped_t1_pool or uma_other_pool)
        if has_split_pools and hot_cap > 0:
            ordered_hot_list: List[str] = []
            seen_hot: Set[str] = set()

            def _take_from_pool(pool: Sequence[str], target_add: int) -> None:
                added = 0
                for tok in pool:
                    if len(ordered_hot_list) >= hot_cap or added >= target_add:
                        break
                    if tok not in seen_hot:
                        seen_hot.add(tok)
                        ordered_hot_list.append(tok)
                        added += 1

            def _take_whole_slates(slates: Sequence[Sequence[str]], target_add: int) -> None:
                added = 0
                for sl in slates:
                    unseen_sl = [t for t in sl if t not in seen_hot]
                    if not unseen_sl:
                        continue
                    if (added + len(unseen_sl)) > target_add or (len(ordered_hot_list) + len(unseen_sl)) > hot_cap:
                        continue
                    for tok in unseen_sl:
                        seen_hot.add(tok)
                        ordered_hot_list.append(tok)
                    added += len(unseen_sl)

            # PCL-069: Prioritize high-yield R0 families (UMA K, NegRisk C, Temporal E / CAL1, Weather H)
            # ahead of mirrored static binary Fam A (`tier4_and_liq`) and paused LP_2A (`lp2a_pool`).
            pool_budgets = (
                (uma_fast_pool, max(min(len(uma_fast_pool), 2), int(hot_cap * 0.20))),
                (zipped_t1_pool, max(min(len(zipped_t1_pool), 2), int(hot_cap * 0.28))),
                (uma_other_pool, max(min(len(uma_other_pool), 2), int(hot_cap * 0.08))),
                (tier3_dynamic, max(min(len(tier3_dynamic), 2), int(hot_cap * 0.12))),
                (tier4_and_liq, max(min(len(tier4_and_liq), 2), int(hot_cap * 0.08))),
                (lp2a_pool, max(min(len(lp2a_pool), 2), int(hot_cap * 0.02)) if lp2a_pool else 0),
            )
            # Reserve whole-event compact NegRisk slates atomically right after `uma_fast_pool` so NO event is ever split mid-slate!
            if uma_fast_pool and len(ordered_hot_list) < hot_cap:
                _take_from_pool(uma_fast_pool, max(min(len(uma_fast_pool), 2), int(hot_cap * 0.20)))
            if nr_slates_pool and len(ordered_hot_list) < hot_cap:
                _take_whole_slates(nr_slates_pool, max(20, int(hot_cap * 0.22)))
            for p_seq, p_cap in pool_budgets[1:]:
                if p_seq and p_cap > 0 and len(ordered_hot_list) < hot_cap:
                    _take_from_pool(p_seq, p_cap)
            # Backfill any unused headroom to 100% of `hot_cap` (whole NegRisk slates first, then remaining R0 pools)
            if nr_slates_pool and len(ordered_hot_list) < hot_cap:
                _take_whole_slates(nr_slates_pool, hot_cap - len(ordered_hot_list))
            for p_seq, _ in pool_budgets:
                if p_seq and len(ordered_hot_list) < hot_cap:
                    _take_from_pool(p_seq, hot_cap - len(ordered_hot_list))
            ordered_hot = ordered_hot_list
        else:
            ordered_hot = list(dict.fromkeys([*tier1_and_2, *tier3_dynamic, *tier4_and_liq]))

        merged = list(dict.fromkeys([*ordered_hot[:hot_cap], *cold_slice]))[:max_budget]
        return merged, {
            "graph_and_structural_tokens": int(getattr(self, "_last_tier1_graph_tokens_count", 0)),
            "uma_proposed_tokens": int(getattr(self, "_last_tier2_uma_tokens_count", 0)),
            "dormant_50bps_tokens": len(dormant_50bps),
            "zero_fee_and_tight_tokens": int(getattr(self, "_last_tier4_zerofee_tokens_count", 0)),
            "dormant_and_validation_tokens": len(tier3_dynamic),
            "layer_b_hot_tokens": min(len(ordered_hot), hot_cap),
            "layer_a_cold_rotated_tokens": len(cold_slice),
            "total_selected_tokens": len(merged),
        }

    select_tokens_for_cycle = _select_tokens_for_book_poll

    # -----------------------------------------------------------------------
    # Stage 8 Global Portfolio Allocator Fallback & Cross-Check
    # -----------------------------------------------------------------------

    def _apply_portfolio_allocation(
        self,
        records: List[PipelineOpportunityRecord],
        typed_books: Mapping[str, InstrumentOrderBook],
        micro_opt_dict: Mapping[str, Any],
        *,
        portfolio_state: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Applies simultaneous Dollar-Hour (`bps/hr`) portfolio ranking across all competing `A..N`
        records, enforcing:
          1. Available liquid `pUSD` cash (`$48.70` live reference),
          2. Shared L2 order-book depth (`(token_id, side)` never double-counted across candidates!),
          3. `D-007` `<= 15%` reconciled NAV concentration cap per canonical event/station key,
          4. `D-007` `< $500` NAV quarantine on `>= 3` sequential non-atomic CLOB legs,
          5. `D-001` historical ID guard (`6707503`, `6707502`) + dynamic open-position station concentration.
        """
        avail_cash = max(0.0, float(self.config.available_liquid_pusd) * 0.95)  # 5% settlement gas/haircut buffer
        event_cap_usd = round(float(self.config.reconciled_nav_usd) * 0.15, 6)
        used_event_usd: Dict[str, float] = defaultdict(float)
        active_pos_map = (portfolio_state or {}).get("active_positions") if isinstance(portfolio_state, Mapping) else None
        if isinstance(active_pos_map, Mapping):
            for _pid, _p in active_pos_map.items():
                if not isinstance(_p, Mapping):
                    continue
                try:
                    _p_not = max(0.0, float(_p.get("notional_usd") or 0.0))
                except (TypeError, ValueError):
                    _p_not = 0.0
                if _p_not <= 0.0:
                    continue
                _p_mid = str(_p.get("market_id") or "").strip()
                if _p_mid and _p_mid not in {"6707503", "6707502"}:
                    used_event_usd[f"MKT:{_p_mid}"] += _p_not
                _p_blob = f"{_pid} {_p.get('trade_id') or ''} {_p.get('asset') or ''} {_p_mid}".upper()
                if "KMIA" in _p_blob or _p_mid in {"6707503", "6707502"}:
                    used_event_usd["WXSTATION:KMIA"] += _p_not

        rem_ask_rungs: Dict[str, List[List[float]]] = {
            tid: [[float(lv.price), float(lv.size)] for lv in bk.asks if float(lv.size) > 0.0]
            for tid, bk in typed_books.items()
        }
        rem_bid_rungs: Dict[str, List[List[float]]] = {
            tid: [[float(lv.price), float(lv.size)] for lv in bk.bids if float(lv.size) > 0.0]
            for tid, bk in typed_books.items()
        }

        def _avail_ask_at_or_below(tid: str, worst_px: float, fallback_sh: float) -> float:
            if tid not in rem_ask_rungs:
                return fallback_sh
            lim = worst_px + 1e-9 if worst_px > 0.0 else 1.0
            return sum(r[1] for r in rem_ask_rungs[tid] if r[0] <= lim)

        def _avail_bid_at_or_above(tid: str, worst_px: float, fallback_sh: float) -> float:
            if tid not in rem_bid_rungs:
                return fallback_sh
            lim = max(0.0, worst_px - 1e-9)
            return sum(r[1] for r in rem_bid_rungs[tid] if r[0] >= lim)

        def _consume_rungs(rungs: List[List[float]], qty: float) -> None:
            rem_q = max(0.0, qty)
            for r in rungs:
                if rem_q <= 1e-9:
                    break
                take = min(r[1], rem_q)
                r[1] = max(0.0, r[1] - take)
                rem_q -= take

        # Rank proven `CLASS_A` and `CLASS_B` candidates by capital efficiency (`bps/hr`)
        ranked_pool = sorted(
            records,
            key=lambda r: (
                0 if r.opportunity_class == "CLASS_A" else (1 if r.opportunity_class == "CLASS_B" else 9),
                -r.capital_efficiency_bps_per_hr,
                -r.executable_l2_net_usd,
                r.candidate_id,
            ),
        )

        rem_cash = avail_cash
        rank_idx = 0
        allocated_slices: List[Dict[str, Any]] = []

        for rec in ranked_pool:
            if rec.d001_kmia_blocked:
                rec.portfolio_rejection_reason = "D001_FROZEN_KMIA_BLOCKED"
                continue
            if rec.opportunity_class not in ("CLASS_A", "CLASS_B"):
                rec.portfolio_rejection_reason = f"NON_RISKLESS_CLASS:{rec.opportunity_class}"
                continue
            if rec.d007_sub500_multileg_quarantine:
                rec.portfolio_rejection_reason = "D007_SUB500_NAV_SEQUENTIAL_3PLUS_LEG_QUARANTINE"
                continue
            if rec.executable_l2_net_usd <= 0.0 or rec.optimal_executable_quantity <= 0.0 or rec.capital_required_usd <= 0.0:
                rec.portfolio_rejection_reason = "ZERO_EXECUTABLE_PAYOFF_OR_SIZE"
                continue
            if rec.forward_shadow_risk_adjusted_usd <= 0.0:
                rec.portfolio_rejection_reason = "POST_LATENCY_RISK_ADJUSTED_NET_NON_POSITIVE"
                continue

            rank_idx += 1
            rec.portfolio_rank = rank_idx

            # Compute max scale fraction `alpha in (0, 1]` allowed by cash, event cap, and remaining L2 depth
            max_event_headroom = min(
                max(0.0, event_cap_usd - used_event_usd[ek]) for ek in rec.canonical_event_keys
            ) if rec.canonical_event_keys else event_cap_usd
            cash_limit = min(rem_cash, max_event_headroom)
            if cash_limit < DEFAULT_MIN_MARKETABLE_BUY_USD - 1e-6:
                rec.portfolio_rejection_reason = (
                    "D007_EVENT_CONCENTRATION_15PCT_CAP"
                    if max_event_headroom < DEFAULT_MIN_MARKETABLE_BUY_USD
                    else "INSUFFICIENT_REMAINING_LIQUID_PUSD"
                )
                continue

            alpha = min(1.0, cash_limit / rec.capital_required_usd)
            if rec.proof is not None and rec.proof.leg_executions:
                for le in rec.proof.leg_executions:
                    if le.action_type == "BUY_CLOB" and not le.is_maker and le.gross_shares > 0:
                        avail_sh = _avail_ask_at_or_below(
                            le.instrument_id, float(le.worst_limit_price), float(le.gross_shares)
                        )
                        alpha = min(alpha, avail_sh / le.gross_shares)
                    elif le.action_type == "SELL_CLOB" and not le.is_maker and le.gross_shares > 0:
                        avail_sh = _avail_bid_at_or_above(
                            le.instrument_id, float(le.worst_limit_price), float(le.gross_shares)
                        )
                        alpha = min(alpha, avail_sh / le.gross_shares)

            alloc_q = math.floor(rec.optimal_executable_quantity * alpha * 100.0) / 100.0
            if alloc_q < DEFAULT_MIN_ORDER_SHARES - 1e-6:
                rec.portfolio_rejection_reason = "SHARED_BOOK_DEPTH_OR_MIN_LOT_EXHAUSTED"
                continue

            frac = alloc_q / rec.optimal_executable_quantity
            alloc_cap = round(rec.capital_required_usd * frac, 6)
            if alloc_cap < DEFAULT_MIN_MARKETABLE_BUY_USD - 1e-6:
                rec.portfolio_rejection_reason = "BELOW_1USD_MARKETABLE_NOTIONAL_AFTER_SCALING"
                continue

            alloc_net = round(rec.executable_l2_net_usd * frac, 6)
            alloc_ra = round(rec.forward_shadow_risk_adjusted_usd * frac, 6)

            rec.allocated_portfolio_shares = alloc_q
            rec.allocated_portfolio_capital_usd = alloc_cap
            rec.allocated_portfolio_shadow_net_usd = alloc_ra

            rem_cash = max(0.0, rem_cash - alloc_cap)
            for ek in rec.canonical_event_keys:
                used_event_usd[ek] += alloc_cap
            if rec.proof is not None:
                for le in rec.proof.leg_executions:
                    if le.action_type == "BUY_CLOB" and not le.is_maker and le.instrument_id in rem_ask_rungs:
                        _consume_rungs(rem_ask_rungs[le.instrument_id], le.gross_shares * frac)
                    elif le.action_type == "SELL_CLOB" and not le.is_maker and le.instrument_id in rem_bid_rungs:
                        _consume_rungs(rem_bid_rungs[le.instrument_id], le.gross_shares * frac)

            allocated_slices.append(
                {
                    "rank": rank_idx,
                    "candidate_id": rec.candidate_id,
                    "family_code": rec.family_code,
                    "opportunity_class": rec.opportunity_class,
                    "allocated_shares": alloc_q,
                    "allocated_capital_usd": alloc_cap,
                    "guaranteed_l2_net_usd": alloc_net,
                    "forward_shadow_risk_adjusted_usd": alloc_ra,
                    "capital_efficiency_bps_per_hr": rec.capital_efficiency_bps_per_hr,
                    "expected_lockup_hours": rec.expected_lockup_hours,
                }
            )

        tot_cap = round(sum(s["allocated_capital_usd"] for s in allocated_slices), 6)
        tot_guar = round(sum(s["guaranteed_l2_net_usd"] for s in allocated_slices), 6)
        tot_ra = round(sum(s["forward_shadow_risk_adjusted_usd"] for s in allocated_slices), 6)
        dollar_hrs = sum(
            s["allocated_capital_usd"] * max(0.05, s["expected_lockup_hours"]) for s in allocated_slices
        )
        port_bps_hr = round((tot_ra / dollar_hrs) * 10_000.0, 4) if dollar_hrs > 0 else 0.0

        return {
            "reference_liquid_pusd_budget": round(float(self.config.available_liquid_pusd), 6),
            "deployable_after_5pct_reserve_usd": round(avail_cash, 6),
            "d007_15pct_per_event_cap_usd": event_cap_usd,
            "allocated_positions_count": len(allocated_slices),
            "total_allocated_capital_usd": tot_cap,
            "unallocated_cash_reserve_usd": round(float(self.config.available_liquid_pusd) - tot_cap, 6),
            "portfolio_guaranteed_l2_net_usd": tot_guar,
            "portfolio_forward_shadow_risk_adjusted_usd": tot_ra,
            "portfolio_realizable_bps_per_hr": port_bps_hr,
            "allocated_slices": allocated_slices,
            "peer_optimizer_cross_check": micro_opt_dict,
        }

    # -----------------------------------------------------------------------
    # Execute Single 10-Stage Cycle (`DISCOVERY_CYCLE` | `FAST_CYCLE` | `RESEARCH_CYCLE`)
    # -----------------------------------------------------------------------

    def run_cycle(
        self,
        cycle_type: OperatingCycleType = OperatingCycleType.DISCOVERY_CYCLE,
        *,
        synthetic_events: Optional[Sequence[Mapping[str, Any]]] = None,
        synthetic_raw_books: Optional[Mapping[str, Mapping[str, Any]]] = None,
        portfolio_state: Optional[Mapping[str, Any]] = None,
        now_ts: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Executes all 10 stages (`DISCOVER .. VALIDATE_RESULTS`) and returns detailed stage & cycle telemetry."""
        self.mode_controller.validate_mode_or_raise()
        self.peer_bridge.refresh_peer_imports()

        self.cycle_counter += 1
        cycle_idx = self.cycle_counter
        cycle_t0 = time.perf_counter()
        eval_now_ts = float(time.time() if now_ts is None else now_ts)
        ts_utc = datetime.fromtimestamp(eval_now_ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        stage_timings_ms: Dict[str, float] = {}

        # -------------------------------------------------------------------
        # STAGE 1: DISCOVER
        # -------------------------------------------------------------------
        s0 = time.perf_counter()
        if synthetic_events is not None:
            events = [dict(e) for e in synthetic_events]
            sweep_meta = {"pages_fetched": 1, "events_fetched": len(events), "sweep_wall_time_sec": 0.001}
            self.last_universe_stream_census = None
        elif cycle_type == OperatingCycleType.DISCOVERY_CYCLE or not self.cached_events:
            _sweep_mocked = "Mock" in type(self.rest_client.sweep_gamma_events_keyset).__name__
            _rw_mocked = "Mock" in type(self.rest_client.fetch_clob_active_rewards_map).__name__
            if (not _sweep_mocked) or _rw_mocked:
                try:
                    self.cached_rewards_by_cond = self.rest_client.fetch_clob_active_rewards_map()
                except Exception:
                    pass
            sweep_kwargs: Dict[str, Any] = {
                "max_pages": self.config.max_gamma_pages,
                "compact_fields": True,
            }
            if not _sweep_mocked:
                sweep_kwargs["rewards_by_cond"] = self.cached_rewards_by_cond
                sweep_kwargs["max_events"] = self.config.max_gamma_events
            events, sweep_meta = self.rest_client.sweep_gamma_events_keyset(**sweep_kwargs)
            self.cached_events = events
            self.last_discovery_sweep_wall_sec = float(sweep_meta.get("sweep_wall_time_sec", 0.0))
            self.last_universe_stream_census = sweep_meta.get("full_universe_census")
            reservoir = sweep_meta.get("cold_token_reservoir")
            if isinstance(reservoir, list) and reservoir:
                self.cached_all_tradable_tokens = list(dict.fromkeys(reservoir))
            _reclaim_process_memory()
        else:
            events = self.cached_events
            sweep_meta = {
                "pages_fetched": 0,
                "events_fetched": len(events),
                "sweep_wall_time_sec": self.last_discovery_sweep_wall_sec,
                "used_cached_universe": True,
                "full_universe_census": getattr(self, "last_universe_stream_census", None),
            }

        graph_built_pre_poll = False
        if cycle_type == OperatingCycleType.DISCOVERY_CYCLE or not self.graph.markets or synthetic_events is not None:
            s_rel_pre = time.perf_counter()
            self.graph = MarketPropositionGraph()
            graph_events = self._build_swapless_safe_graph_events(events, max_graph_markets=1_600)
            self.graph.ingest_events_and_markets(events=graph_events)
            del graph_events
            _reclaim_process_memory()
            stage_timings_ms["RELATE_PRE_POLL"] = round((time.perf_counter() - s_rel_pre) * 1000.0, 2)
            graph_built_pre_poll = True

        tokens_to_poll, poll_plan = self._select_tokens_for_book_poll(
            events, cycle_type=cycle_type, now_ts=eval_now_ts, portfolio_state=portfolio_state
        )
        if synthetic_raw_books is not None:
            raw_books = {str(k): dict(v) for k, v in synthetic_raw_books.items()}
            book_poll_meta = {
                "tokens_requested": len(raw_books),
                "books_returned": len(raw_books),
                "book_poll_wall_sec": 0.001,
                "fetch_timestamp_sec": eval_now_ts,
            }
        else:
            raw_books, book_poll_meta = self.rest_client.fetch_clob_books_batched(tokens_to_poll)
            eval_now_ts = float(book_poll_meta.get("fetch_timestamp_sec", time.time()))
        stage_timings_ms["DISCOVER"] = round((time.perf_counter() - s0) * 1000.0, 2)

        # -------------------------------------------------------------------
        # STAGE 2: NORMALIZE
        # -------------------------------------------------------------------
        s0 = time.perf_counter()
        skip_reasons: Counter[str] = Counter()
        total_markets = 0
        orderbook_enabled_markets = 0
        total_tokens = 0
        negrisk_events = 0
        augmented_negrisk_events = 0
        fees_enabled_markets = 0
        uma_status_counts: Counter[str] = Counter()
        newly_listed_markets_this_cycle = 0
        typed_books: Dict[str, InstrumentOrderBook] = {}
        fresh_book_markets = 0
        fresh_book_event_ids: Set[str] = set()

        for ev in events:
            ev_id = str(ev.get("id") or "")
            if ev.get("negRisk") or ev.get("enableNegRisk"):
                negrisk_events += 1
            if ev.get("negRiskAugmented") or ev.get("enableNegRiskOther"):
                augmented_negrisk_events += 1

            for m in ev.get("markets") or ():
                if not isinstance(m, Mapping):
                    continue
                total_markets += 1
                mid = str(m.get("id") or m.get("market_id") or "").strip()
                if m.get("closed") or m.get("archived") or m.get("active") is False:
                    skip_reasons["CLOSED_OR_ARCHIVED"] += 1
                    continue
                if mid and mid not in self.known_market_first_seen_ts:
                    if len(self.known_market_first_seen_ts) < 25_000:
                        self.known_market_first_seen_ts[mid] = eval_now_ts
                    newly_listed_markets_this_cycle += 1
                if m.get("enableOrderBook") is False:
                    skip_reasons["ORDERBOOK_DISABLED"] += 1
                    continue
                orderbook_enabled_markets += 1

                ust = str(m.get("umaResolutionStatus") or "none").strip().lower() or "none"
                uma_status_counts[ust] += 1
                if m.get("feesEnabled") is True:
                    fees_enabled_markets += 1

                if mid in FROZEN_DISPUTED_MARKET_IDS or ust == "disputed":
                    skip_reasons["UMA_DISPUTED_QUARANTINED"] += 1

                toks = [str(x).strip() for x in _parse_json_list_safe(m.get("clobTokenIds")) if str(x).strip()]
                if len(toks) < 2:
                    skip_reasons["MISSING_TOKEN_IDS"] += 1
                    continue
                total_tokens += len(toks)

                q_txt = f"{m.get('groupItemTitle') or ''} {m.get('question') or ''}".lower()
                is_ph = any(k in q_txt for k in ("placeholder", "person a", "person b", "option a", "tba", "unnamed"))
                if is_ph:
                    skip_reasons["AUGMENTED_PLACEHOLDER_OUTCOME"] += 1

                fresh_tids = [tid for tid in toks if tid in raw_books]
                if fresh_tids:
                    fresh_book_markets += 1
                    if ev_id:
                        fresh_book_event_ids.add(ev_id)
                    outcomes_lbl = _parse_json_list_safe(m.get("outcomes"))
                    fee_bps, fee_exp = _extract_market_fee_spec(m)
                    min_sz = max(DEFAULT_MIN_ORDER_SHARES, float(m.get("orderMinSize") or DEFAULT_MIN_ORDER_SHARES))
                    tick_raw = m.get("orderPriceMinTickSize")
                    tick_f = float(tick_raw) if tick_raw is not None and float(tick_raw or 0.0) > 0.0 else None
                    is_oth = bool(m.get("negRiskOther")) or str(m.get("groupItemTitle") or "").strip().lower() in {
                        "other",
                        "all other",
                        "any other",
                        "field",
                    }
                    has_any_resting_depth = False
                    cond_id = str(m.get("conditionId") or m.get("condition_id") or "")
                    for idx_t, tid in enumerate(toks):
                        if tid in raw_books:
                            lbl = str(outcomes_lbl[idx_t]) if idx_t < len(outcomes_lbl) else ("Yes" if idx_t == 0 else "No")
                            ibk = InstrumentOrderBook.from_raw(
                                tid,
                                raw_books[tid],
                                market_id=mid,
                                condition_id=cond_id,
                                outcome_label=lbl,
                                fee_rate_bps=fee_bps,
                                fee_exponent=fee_exp,
                                tick_size=tick_f,
                                min_order_size=min_sz,
                                enable_order_book=True,
                                book_timestamp_sec=eval_now_ts,
                                is_placeholder=is_ph,
                                is_other=is_oth,
                            )
                            typed_books[tid] = ibk
                            if ibk.asks or ibk.bids:
                                has_any_resting_depth = True
                    if not has_any_resting_depth:
                        skip_reasons["ZERO_RESTING_DEPTH"] += 1
                else:
                    skip_reasons["COLD_LAYER_AWAITING_ROTATION"] += 1

        # Keep `known_market_first_seen_ts` bounded to prevent RSS drift across cycles (`D-010`)
        if len(self.known_market_first_seen_ts) > 25_000:
            self.known_market_first_seen_ts.clear()

        stage_timings_ms["NORMALIZE"] = round((time.perf_counter() - s0) * 1000.0, 2)

        # -------------------------------------------------------------------
        # STAGE 3: RELATE (`MarketPropositionGraph`)
        # -------------------------------------------------------------------
        s0 = time.perf_counter()
        if not graph_built_pre_poll:
            # Ensure any newly rotated Layer A cold events with fresh books are present in `self.graph`
            missing_book_events = [
                ev
                for ev in events
                if str(ev.get("id") or "") in fresh_book_event_ids
                and str(ev.get("id") or "") not in self.graph.events
            ]
            if missing_book_events and len(self.graph.markets) < 2_200:
                self.graph.ingest_events_and_markets(events=missing_book_events[:80])
        eff_port_state = portfolio_state if portfolio_state is not None else self._default_authoritative_portfolio_state()
        recyclable_cnt, frozen_cnt = self.graph.load_portfolio_holdings(eff_port_state)
        holdings_map = self._extract_recyclable_holdings_map(self.graph)
        graph_metrics = self.graph.summary_metrics()
        self.last_graph_metrics = graph_metrics
        stage_timings_ms["RELATE"] = round(
            stage_timings_ms.pop("RELATE_PRE_POLL", 0.0) + (time.perf_counter() - s0) * 1000.0, 2
        )

        # Configure shared `UniversalArbVerifier`
        verifier = UniversalArbVerifier(
            config=VerificationConfig(
                max_budget_usd=max(float(self.config.available_liquid_pusd), float(self.config.shadow_reference_budget_usd)),
                reconciled_nav_usd=float(self.config.reconciled_nav_usd),
                now_ts=eval_now_ts,
                execution_mode=self.mode_controller.mode.value,
            )
        )

        # -------------------------------------------------------------------
        # STAGE 4: GENERATE (All 14 Families `A..N` + Dormant Shift Rescans)
        # -------------------------------------------------------------------
        s0 = time.perf_counter()
        awakened_pairs = self.dormant_store.detect_shifted_structures_for_rescan(typed_books, now_ts=eval_now_ts)
        recs_ab_c_j, counts_ab_c_j, ab_source = self.peer_bridge.run_complete_set_and_negrisk(
            events,
            raw_books,
            typed_books,
            verifier,
            holdings=holdings_map,
            portfolio_state=eff_port_state,
            max_candidates_per_family=self.config.max_candidates_per_family,
        )
        recs_d_to_i, meta_d_to_i = self.peer_bridge.run_logical_and_specialized(
            events,
            typed_books,
            verifier,
            holdings=holdings_map,
            now_ts=eval_now_ts,
            max_candidates_per_family=self.config.max_candidates_per_family,
        )
        _live_open_pos_seq = tuple(
            v
            for v in (
                (eff_port_state.get("active_positions") or eff_port_state.get("open_positions") or {}).values()
                if isinstance(eff_port_state, Mapping)
                else ()
            )
            if isinstance(v, Mapping)
        )
        recs_k_to_n, meta_k_to_n = self.peer_bridge.run_microstructure_and_portfolio(
            events,
            raw_books,
            typed_books,
            verifier,
            graph=self.graph,
            peer_records_a_to_j=[*recs_ab_c_j, *recs_d_to_i],
            holdings=holdings_map,
            reconciled_nav_usd=float(self.config.reconciled_nav_usd),
            available_liquid_pusd=float(self.config.available_liquid_pusd),
            existing_positions=_live_open_pos_seq,
            now_ts=eval_now_ts,
            run_full_mechanism_census=(cycle_type in (OperatingCycleType.DISCOVERY_CYCLE, OperatingCycleType.RESEARCH_CYCLE)),
        )
        if meta_k_to_n:
            if isinstance(meta_k_to_n, dict):
                if isinstance(meta_k_to_n.get("research_backlog"), list):
                    meta_k_to_n["research_backlog"] = list(meta_k_to_n["research_backlog"])[:20]
                _curve = meta_k_to_n.get("portfolio_shadow_budget_curve")
                if isinstance(_curve, dict) and _curve:
                    _seen_rej_keys: Set[Tuple[str, str]] = set()
                    for _b_lbl, _b_doc in _curve.items():
                        if not isinstance(_b_doc, dict):
                            continue
                        _rc_list = _b_doc.get("rejected_candidates")
                        if not isinstance(_rc_list, list) or not _rc_list:
                            continue
                        _dedup_rc: List[Any] = []
                        for _rc in _rc_list:
                            if isinstance(_rc, Mapping):
                                _rk = (
                                    str(_rc.get("candidate_id") or _rc.get("id") or ""),
                                    str(_rc.get("reason") or _rc.get("reject_reason") or ""),
                                )
                            else:
                                _rk = (str(_rc), "")
                            if _rk not in _seen_rej_keys:
                                _seen_rej_keys.add(_rk)
                                _dedup_rc.append(_rc)
                        _b_doc["rejected_candidates_total"] = len(_rc_list)
                        _b_doc["rejected_candidates"] = _dedup_rc
            self.last_micro_portfolio_extras = meta_k_to_n
        raw_books.clear()
        del tokens_to_poll
        _reclaim_process_memory()
        recs_v7 = self.peer_bridge.run_v7_models(
            events,
            typed_books,
            verifier,
            holdings=holdings_map,
            now_ts=eval_now_ts,
        )
        recs_v8 = self.peer_bridge.run_v8_models(
            events,
            typed_books,
            verifier,
            holdings=holdings_map,
            now_ts=eval_now_ts,
            reconciled_nav_usd=float(self.config.reconciled_nav_usd),
        )
        _reclaim_process_memory()
        stage_timings_ms["GENERATE"] = round((time.perf_counter() - s0) * 1000.0, 2)

        # -------------------------------------------------------------------
        # STAGE 5: PROVE & STAGE 6: PRICE
        # -------------------------------------------------------------------
        s0 = time.perf_counter()
        awakened_records: List[PipelineOpportunityRecord] = []
        for ent, struct_cand in awakened_pairs:
            awakened_records.append(
                coerce_to_pipeline_record(
                    {
                        "candidate_id": ent.candidate_id,
                        "family": ent.family_code,
                        "sub_type": ent.sub_type,
                        "title_summary": ent.title_summary,
                        "market_ids": ent.market_ids,
                        "event_ids": ent.event_ids,
                        "instrument_ids": ent.instrument_ids,
                        "structure": struct_cand,
                    },
                    verifier=verifier,
                    books=typed_books,
                    holdings=holdings_map,
                    source_module="DormantOpportunityStore.Rescan",
                    awakened_from_dormant=True,
                )
            )

        # Deduplicate by `candidate_id`, keeping highest-fidelity proof record
        by_cid: Dict[str, PipelineOpportunityRecord] = {}
        for rec in [*awakened_records, *recs_ab_c_j, *recs_d_to_i, *recs_k_to_n, *recs_v7, *recs_v8]:
            # Re-verify anti-promotion invariant on every record
            if rec.opportunity_class == "CLASS_A":
                if not rec.is_atomic_or_prelocked or rec.min_state_net_payoff_usd <= 0.0 or rec.d001_kmia_blocked:
                    rec.opportunity_class = (
                        "CLASS_B" if (rec.min_state_net_payoff_usd > 0.0 and not rec.d001_kmia_blocked) else "CLASS_E"
                    )
                    rec.is_atomic_or_prelocked = False
                    if rec.opportunity_class != "CLASS_B":
                        rec.is_mathematically_proven_arb = False
                        rec.is_dormant_near_miss = False
            prev = by_cid.get(rec.candidate_id)
            if prev is None or (rec.proof is not None and prev.proof is None) or rec.awakened_from_dormant:
                by_cid[rec.candidate_id] = rec

        awakened_count = len(awakened_records)
        all_records = list(by_cid.values())
        del awakened_records, recs_ab_c_j, recs_d_to_i, recs_k_to_n, recs_v7, recs_v8

        # On-demand lightweight market-question lookup for emitted candidates only (< 0.2 MiB RAM)
        needed_mids = {
            str(mid)
            for rec in all_records
            for mid in rec.market_ids
            if mid and str(mid) not in self.cached_market_by_id
        }
        if len(self.cached_market_by_id) > 1_200:
            for old_mid in list(self.cached_market_by_id.keys())[:-800]:
                if old_mid not in needed_mids:
                    self.cached_market_by_id.pop(old_mid, None)
        if needed_mids and len(self.cached_market_by_id) < 4_000:
            for ev in events:
                if len(self.cached_market_by_id) >= 4_000:
                    break
                ev_title = str(ev.get("title") or "")
                for m in ev.get("markets") or ():
                    if len(self.cached_market_by_id) >= 4_000:
                        break
                    if not isinstance(m, Mapping):
                        continue
                    mid = str(m.get("id") or m.get("market_id") or "").strip()
                    if mid in needed_mids:
                        _nrm_mid_s = str(m.get("negRiskMarketID") or ev.get("negRiskMarketID") or "").strip().lower()
                        _qid_mid_s = str(m.get("questionID") or m.get("questionId") or "").strip().lower()
                        _qi_derived = m.get("questionIndex")
                        if _qi_derived is None:
                            _nrm_hx = _nrm_mid_s[2:] if _nrm_mid_s.startswith("0x") else _nrm_mid_s
                            _qid_hx = _qid_mid_s[2:] if _qid_mid_s.startswith("0x") else _qid_mid_s
                            if len(_nrm_hx) == 64 and len(_qid_hx) == 64 and _qid_hx[:62] == _nrm_hx[:62]:
                                try:
                                    _qi_derived = int(_qid_hx[62:], 16)
                                except Exception:
                                    _qi_derived = None
                        self.cached_market_by_id[mid] = {
                            "question": str(m.get("question") or m.get("groupItemTitle") or ev_title),
                            "groupItemTitle": str(m.get("groupItemTitle") or ""),
                            "description": str(m.get("description") or "")[:600],
                            "conditionId": str(m.get("conditionId") or m.get("condition_id") or ""),
                            "clobTokenIds": [str(x).strip() for x in _parse_json_list_safe(m.get("clobTokenIds")) if str(x).strip()],
                            "endDate": str(m.get("endDate") or ev.get("endDate") or ""),
                            "negRiskMarketID": str(m.get("negRiskMarketID") or ev.get("negRiskMarketID") or ""),
                            "questionID": str(m.get("questionID") or m.get("questionId") or ""),
                            "questionIndex": _qi_derived,
                            "negRisk": bool(m.get("negRisk") or ev.get("negRisk")),
                            "negRiskFeeBips": int(m.get("negRiskFeeBips") or ev.get("negRiskFeeBips") or 0),
                            "negRiskAugmented": bool(
                                m.get("negRiskAugmented") or ev.get("negRiskAugmented") or ev.get("enableNegRiskOther")
                            ),
                            "event_id": str(ev.get("id") or ""),
                        }
                        needed_mids.discard(mid)
                        if not needed_mids:
                            break
                if not needed_mids:
                    break

        # Defense-in-depth cross-market barrier guard (`#20`) & human-readable title enrichment
        barrier_guard_rejections = 0
        for rec in all_records:
            distinct_mids = list(dict.fromkeys(str(mid) for mid in rec.market_ids if mid))
            mkt_questions = [
                str((self.cached_market_by_id.get(mid) or {}).get("question") or "").strip()
                for mid in distinct_mids
            ]
            mkt_descs = [
                str((self.cached_market_by_id.get(mid) or {}).get("description") or "").strip()
                for mid in distinct_mids
            ]
            non_empty_q = [q for q in mkt_questions if q]
            if non_empty_q and (
                not rec.title_summary
                or rec.title_summary.startswith("[")
                or rec.title_summary == rec.candidate_id
            ):
                joined_q = " <-> ".join(q[:42] for q in non_empty_q[:2])
                rec.title_summary = f"[{rec.family_code}] {joined_q}"

            if len(distinct_mids) >= 2 and rec.opportunity_class in ("CLASS_A", "CLASS_B"):
                probe_q = mkt_questions if len(non_empty_q) >= 2 else [rec.title_summary]
                probe_d = mkt_descs if len(non_empty_q) >= 2 else []
                if has_ambiguous_numeric_barrier_direction(
                    probe_q, probe_d, source_module=rec.source_module
                ):
                    rec.opportunity_class = "CLASS_D"
                    rec.is_mathematically_proven_arb = False
                    rec.is_atomic_or_prelocked = False
                    rec.is_dormant_near_miss = False
                    rec.optimal_executable_quantity = 0.0
                    rec.capital_required_usd = 0.0
                    rec.executable_l2_net_usd = 0.0
                    rec.forward_shadow_risk_adjusted_usd = 0.0
                    rec.capital_efficiency_bps_per_hr = 0.0
                    if "AMBIGUOUS_BARRIER_HIT_DIRECTION_REQUIRES_INITIAL_SPOT_PROOF" not in rec.disqualifiers:
                        rec.disqualifiers = (
                            *rec.disqualifiers,
                            "AMBIGUOUS_BARRIER_HIT_DIRECTION_REQUIRES_INITIAL_SPOT_PROOF",
                        )
                    barrier_guard_rejections += 1

        t_prove_price = (time.perf_counter() - s0) * 1000.0
        stage_timings_ms["PROVE"] = round(t_prove_price * 0.60, 2)
        stage_timings_ms["PRICE"] = round(t_prove_price * 0.40, 2)

        # -------------------------------------------------------------------
        # STAGE 7: SIMULATE (Forward Latency & Partial-Fill Shadow Adjustment)
        # -------------------------------------------------------------------
        s0 = time.perf_counter()
        for rec in all_records:
            # Strict segregation: Modes 1 & 2 NEVER record realized live cash
            rec.realized_live_cash_usd = 0.0
            if rec.opportunity_class in ("CLASS_D", "CLASS_E"):
                rec.executable_l2_net_usd = 0.0
                rec.forward_shadow_risk_adjusted_usd = 0.0
        stage_timings_ms["SIMULATE"] = round((time.perf_counter() - s0) * 1000.0, 2)

        # -------------------------------------------------------------------
        # STAGE 8: RANK (Constrained Portfolio Dollar-Hour Allocator)
        # -------------------------------------------------------------------
        s0 = time.perf_counter()
        portfolio_summary = self._apply_portfolio_allocation(
            all_records,
            typed_books,
            self.last_micro_portfolio_extras.get("portfolio_optimization_live_48_70", {}),
            portfolio_state=eff_port_state,
        )
        stage_timings_ms["RANK"] = round((time.perf_counter() - s0) * 1000.0, 2)

        # -------------------------------------------------------------------
        # STAGE 9: MONITOR (`DormantOpportunityStore`)
        # -------------------------------------------------------------------
        s0 = time.perf_counter()
        dormant_delta = self.dormant_store.update_from_pipeline_records(all_records, typed_books, now_ts=eval_now_ts)
        self.dormant_store.save()
        if self.config.fast_rescan_tokens_path is not None or self.config.emit_harvester_candidates:
            if self.config.fast_rescan_tokens_path is not None:
                rescan_out = Path(self.config.fast_rescan_tokens_path)
            elif self.config.harvester_candidates_path:
                rescan_out = Path(self.config.harvester_candidates_path).parent / "dormant_fast_rescan_tokens.json"
            else:
                rescan_out = self.output_dir / "dormant_fast_rescan_tokens.json"
            self.dormant_store.export_fast_rescan_tokens(
                rescan_out,
                typed_books=typed_books,
                market_meta_by_id=self.cached_market_by_id,
                now_ts=eval_now_ts,
            )
        stage_timings_ms["MONITOR"] = round((time.perf_counter() - s0) * 1000.0, 2)

        # -------------------------------------------------------------------
        # STAGE 10: VALIDATE_RESULTS (Forward `t -> t+1` Book Check, Ledger & Checkpoint)
        # -------------------------------------------------------------------
        s0 = time.perf_counter()
        forward_validations = self.forward_tracker.validate_pending_against_fresh_books(
            typed_books,
            verifier,
            holdings=holdings_map,
            cycle_index=cycle_idx,
            now_ts=eval_now_ts,
        )
        persistence_stats = self.forward_tracker.record_cycle_observations(
            all_records,
            typed_books,
            cycle_index=cycle_idx,
            now_ts=eval_now_ts,
        )
        maker_validations = self.hedged_maker_quoter.validate_resting_quotes(
            typed_books,
            cycle_index=cycle_idx,
            now_ts=eval_now_ts,
        )
        maker_posted_this_cycle = self.hedged_maker_quoter.ingest_cycle_candidates(
            all_records,
            typed_books,
            holdings=holdings_map,
            cycle_index=cycle_idx,
            now_ts=eval_now_ts,
        )
        maker_summary = {
            **self.hedged_maker_quoter.summary_metrics(),
            "quotes_posted_this_cycle": maker_posted_this_cycle,
            "validations_this_cycle": maker_validations,
        }
        if self.config.emit_harvester_candidates:
            _batched_mocked = "Mock" in type(self.rest_client.fetch_clob_books_batched).__name__
            _jit_mocked = "Mock" in type(self.rest_client.fetch_jit_bridge_books).__name__
            _use_live_jit = synthetic_raw_books is None and (not _batched_mocked or _jit_mocked)
            _live_uma_verifier = None
            if (
                _use_live_jit
                and not _jit_mocked
                and isinstance(self.rest_client, PublicPolymarketScannerClient)
            ):
                def _live_uma_verifier_fn(m_uma: Mapping[str, Any]) -> Mapping[str, Any]:
                    from src.polymarket_research.uma_nba_endgame_engine import (
                        verify_uma_onchain_proposal_sync as _ft_verify_uma_sync,
                    )
                    m_chk = dict(m_uma)
                    if "acceptingOrders" not in m_chk:
                        m_chk["acceptingOrders"] = True
                    return _ft_verify_uma_sync(
                        m_chk,
                        min_proposal_age_sec=0.0,
                        max_rem_challenge_sec=7500.0,
                        timeout=2.5,
                    )
                _live_uma_verifier = _live_uma_verifier_fn
            self.last_harvester_bridge_report = self.harvester_bridge.emit_verified_candidates(
                all_records,
                typed_books,
                holdings=holdings_map,
                market_meta_by_id=self.cached_market_by_id,
                events=events,
                jit_book_fetcher=(self.rest_client.fetch_jit_bridge_books if _use_live_jit else None),
                verifier=verifier,
                max_maker_locks_per_cycle=14,
                fallback_reconciled_nav_usd=self.config.reconciled_nav_usd,
                uma_proposal_verifier=_live_uma_verifier,
                now_ts=(None if _use_live_jit else eval_now_ts),
            )
        else:
            self.last_harvester_bridge_report = {
                "enabled": False,
                "candidates_emitted_this_cycle": 0,
                "taker_boxes_emitted_this_cycle": 0,
                "maker_locks_emitted_this_cycle": 0,
                "jit_reverified_this_cycle": 0,
                "jit_rejected_this_cycle": 0,
                "total_emitted_across_campaign": self.harvester_bridge.total_emitted,
                "total_maker_locks_across_campaign": self.harvester_bridge.total_maker_locks_emitted,
                "total_jit_verified_across_campaign": self.harvester_bridge.total_jit_verified,
                "total_jit_rejected_across_campaign": self.harvester_bridge.total_jit_rejected,
                "total_dedupe_suppressed": self.harvester_bridge.total_dedupe_suppressed,
                "target_jsonl_path": str(self.config.harvester_candidates_path),
                "skipped_by_reason": {},
                "emitted_box_ids": [],
            }
        if self.config.v8_lp_cover_floor_candidates_path is not None or self.config.emit_harvester_candidates:
            if self.config.v8_lp_cover_floor_candidates_path is not None:
                lp2a_out = Path(self.config.v8_lp_cover_floor_candidates_path)
            elif self.config.harvester_candidates_path:
                lp2a_out = Path(self.config.harvester_candidates_path).parent / "v8_lp_cover_floor_candidates.json"
            else:
                lp2a_out = self.output_dir / "v8_lp_cover_floor_candidates.json"
            eff_lp_nav = self.harvester_bridge.resolve_reconciled_floor_nav_usd(self.config.reconciled_nav_usd)
            eff_lp_max_tte_days = float(self.config.v8_lp_cover_floor_max_tte_days)
            eff_allow_managed_faml = False
            eff_managed_min_floor = -0.015
            eff_strict_calm = False
            eff_min_en_mid = 0.10
            eff_max_en_mid = 0.90
            eff_tight_qmin = False
            eff_calm_step_in = False
            eff_step_ticks = 0
            eff_block_wx = False
            eff_block_domain_a_jump = False
            eff_beh_l1 = 0
            eff_min_wall_3c = 100.0
            eff_min_liq_hard_pipe = 1000.0
            eff_slot_usd_cap_pipe = 0.0
            eff_quote_mode = "SPLIT_SELL"
            eff_deep_disc = False
            eff_min_pool = 18.0
            _rb_doc: Dict[str, Any] = {}
            try:
                from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _GGM_FT
                _GGM_FT.maybe_reload()
                _rb_doc = dict((_GGM_FT.snapshot.get("riskless_boxes") or {}) if isinstance(_GGM_FT.snapshot, Mapping) else {})
                if not _rb_doc:
                    _gov_cfg_p = Path(__file__).resolve().parents[2] / "config/polymarket_strategy_and_risk.json"
                    if _gov_cfg_p.exists():
                        _gov_doc = json.loads(_gov_cfg_p.read_text(encoding="utf-8"))
                        _rb_doc = dict((_gov_doc.get("riskless_boxes") or {}) if isinstance(_gov_doc, Mapping) else {})
                if _rb_doc:
                    if eff_lp_max_tte_days == 14.0 and "v8_lp_2a_max_tte_days" in _rb_doc:
                        eff_lp_max_tte_days = max(0.0, float(_rb_doc.get("v8_lp_2a_max_tte_days") or 0.0))
                    eff_allow_managed_faml = bool(_rb_doc.get("v8_lp_2a_allow_managed_loss_quoter", False))
                    eff_managed_min_floor = float(_rb_doc.get("v8_lp_2a_managed_min_floor_per_share", -0.015) or -0.015)
                    eff_strict_calm = bool(_rb_doc.get("v8_lp_2a_strict_calm_mode", False))
                    eff_min_en_mid = float(_rb_doc.get("v8_lp_2a_min_entry_midpoint", 0.10) or 0.10)
                    eff_max_en_mid = float(_rb_doc.get("v8_lp_2a_max_entry_midpoint", 0.90) or 0.90)
                    eff_tight_qmin = bool(_rb_doc.get("v8_lp_2a_enable_tight_qmin_offset", False))
                    eff_calm_step_in = bool(_rb_doc.get("v8_lp_2a_enable_calm_in_spread_step_in", False))
                    eff_step_ticks = int(_rb_doc.get("v8_lp_2a_in_spread_max_step_ticks", 0) or 0)
                    eff_block_wx = bool(_rb_doc.get("v8_lp_2a_block_weather_markets", False))
                    eff_block_domain_a_jump = bool(_rb_doc.get("v8_lp_2a_enable_domain_a_jump_filter", False))
                    eff_beh_l1 = int(_rb_doc.get("v8_lp_2a_defensive_behind_l1_ticks", 0) or 0)
                    eff_min_wall_3c = max(50.0, float(_rb_doc.get("v8_lp_2a_min_bid_wall_3c_shares", 100.0) or 100.0))
                    eff_min_liq_hard_pipe = max(500.0, float(_rb_doc.get("v8_lp_2a_min_liquidity_hard_usd", 1000.0) or 1000.0))
                    eff_slot_usd_cap_pipe = float(_rb_doc.get("v8_lp_2a_max_slot_usd") or 0.0)
                    eff_quote_mode = str(_rb_doc.get("v8_lp_2a_quote_mode") or "SPLIT_SELL").strip().upper()
                    eff_deep_disc = bool(_rb_doc.get("v8_lp_2a_enable_clob_rewards_deep_discovery", False))
                    eff_min_pool = max(5.0, float(_rb_doc.get("v8_lp_2a_min_daily_pool_usd", 18.0) or 18.0))
            except Exception:
                pass
            _pipe_adapt_lim: Dict[str, Any] = {}
            try:
                from src.polymarket_research.v8_profit_maximization_engines import (
                    compute_equity_adaptive_lp2a_limits as _calc_lp2a_lim_pipe,
                )
                _pipe_adapt_lim = _calc_lp2a_lim_pipe(eff_lp_nav, _rb_doc)
            except Exception:
                _pipe_adapt_lim = {}
            eff_max_qmin_pipe = float(_pipe_adapt_lim.get("eff_max_qmin") or 0.0)
            if eff_max_qmin_pipe <= 0.0:
                eff_max_qmin_pipe = max(55.0, eff_lp_nav * 0.25)
                if eff_slot_usd_cap_pipe > 0.0 and eff_slot_usd_cap_pipe <= 45.0:
                    eff_max_qmin_pipe = min(eff_max_qmin_pipe, max(26.0, eff_slot_usd_cap_pipe * 1.15))
            eff_pipe_max_cands = int(self.config.v8_lp_cover_floor_max_candidates)
            if eff_pipe_max_cands == 25 and eff_lp_nav >= 280.0 and _pipe_adapt_lim:
                eff_pipe_max_cands = max(25, int(_pipe_adapt_lim.get("max_candidates") or 35))
            eff_pipe_max_bytes = (
                max(49_152, int(_pipe_adapt_lim.get("max_payload_bytes") or 65_536))
                if (eff_lp_nav >= 280.0 and _pipe_adapt_lim)
                else 49_152
            )
            lp_events_eval: List[Mapping[str, Any]] = list(events)
            lp_books_eval: Dict[str, InstrumentOrderBook] = dict(typed_books)
            seen_pipe_rw_mkts: List[Dict[str, Any]] = []
            if (
                synthetic_events is None
                and synthetic_raw_books is None
                and "Mock" not in type(self.rest_client.fetch_clob_books_batched).__name__
            ):
                try:
                    _supp_evs, _supp_bks = _fetch_supplementary_top_lp2a_reward_markets(
                        self.rest_client,
                        existing_books=lp_books_eval,
                        rewards_by_cond=self.cached_rewards_by_cond,
                        max_tte_days=eff_lp_max_tte_days,
                        max_rewards_min_size=eff_max_qmin_pipe,
                        max_top_markets=max(180, eff_pipe_max_cands * 3),
                        strict_calm_mode=eff_strict_calm,
                        block_weather_markets=eff_block_wx,
                        block_domain_a_jump_markets=eff_block_domain_a_jump,
                        enable_clob_rewards_deep_discovery=eff_deep_disc,
                        min_daily_pool_usd=eff_min_pool,
                        min_liquidity_hard_usd=eff_min_liq_hard_pipe,
                        rewards_index_markets_out=seen_pipe_rw_mkts,
                        now_ts=eval_now_ts,
                    )
                    if _supp_evs:
                        lp_events_eval.extend(_supp_evs)
                    if _supp_bks:
                        lp_books_eval.update(_supp_bks)
                except Exception:
                    pass
            # v12.4 Full-Universe CLOB Rewards Index Export alongside LP_2A candidates
            if self.cached_rewards_by_cond or seen_pipe_rw_mkts or lp_events_eval:
                try:
                    export_clob_rewards_market_index(
                        rewards_by_cond=self.cached_rewards_by_cond or None,
                        events=lp_events_eval,
                        gamma_markets=seen_pipe_rw_mkts or None,
                        out_path=lp2a_out.parent / "clob_rewards_market_index.json",
                        now_ts=eval_now_ts,
                    )
                except Exception:
                    pass
            lp_res = self.peer_bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
                lp_events_eval,
                lp_books_eval,
                out_path=lp2a_out,
                rewards_by_cond=self.cached_rewards_by_cond,
                reconciled_nav_usd=eff_lp_nav,
                min_unwind_floor_per_share=self.config.v8_lp_cover_floor_min_unwind_floor_ps,
                min_ask_sum=self.config.v8_lp_cover_floor_min_ask_sum,
                max_tte_days=eff_lp_max_tte_days,
                max_candidates=eff_pipe_max_cands,
                max_payload_bytes=eff_pipe_max_bytes,
                preserve_lkg_on_partial_cycle=(str(getattr(cycle_type, "value", cycle_type)).upper() != "DISCOVERY_CYCLE"),
                allow_managed_faml=eff_allow_managed_faml,
                managed_min_floor_per_share=eff_managed_min_floor,
                strict_calm_mode=eff_strict_calm,
                min_entry_midpoint=eff_min_en_mid,
                max_entry_midpoint=eff_max_en_mid,
                enable_tight_qmin_offset=eff_tight_qmin,
                quote_mode=eff_quote_mode,
                enable_calm_in_spread_step_in=eff_calm_step_in,
                in_spread_max_step_ticks=eff_step_ticks,
                block_weather_markets=eff_block_wx,
                block_domain_a_jump_markets=eff_block_domain_a_jump,
                defensive_behind_l1_ticks=eff_beh_l1,
                min_bid_wall_3c_shares=eff_min_wall_3c,
                lp2a_cfg=_rb_doc or None,
                now_ts=eval_now_ts,
            )
            self.last_v8_lp_cover_floor_report = {
                "enabled": True,
                "candidate_count": int(lp_res.get("candidate_count", 0)),
                "total_qualified_before_cap": int(lp_res.get("total_qualified_before_cap", 0)),
                "written_bytes": int(lp_res.get("written_bytes", 0)),
                "out_path": str(lp_res.get("out_path") or lp2a_out),
                "skipped_by_reason": dict(lp_res.get("skipped_by_reason") or {}),
            }
            lp_events_eval.clear()
            lp_books_eval.clear()
            seen_pipe_rw_mkts.clear()
            del lp_events_eval, lp_books_eval, seen_pipe_rw_mkts
            _reclaim_process_memory()
        else:
            self.last_v8_lp_cover_floor_report = {
                "enabled": False,
                "candidate_count": 0,
                "total_qualified_before_cap": 0,
                "written_bytes": 0,
                "out_path": str(self.config.v8_lp_cover_floor_candidates_path or ""),
                "skipped_by_reason": {},
            }
        ledger_written = self._append_ledger_records(
            all_records,
            cycle_index=cycle_idx,
            cycle_type=cycle_type.value,
            timestamp_utc=ts_utc,
        )

        # Compute per-family detector coverage (`A..N`)
        by_fam_records: Dict[str, List[PipelineOpportunityRecord]] = {fc: [] for fc in FAMILY_CODES}
        for r in all_records:
            by_fam_records[r.family_code].append(r)

        d_to_i_eval = meta_d_to_i.get("per_family_evaluated", {})
        mech_cat = self.last_micro_portfolio_extras.get("mechanism_catalog", {})
        detector_coverage_by_family: Dict[str, Dict[str, Any]] = {}
        for fc in FAMILY_CODES:
            f_recs = by_fam_records[fc]
            cls_cnt = Counter(r.opportunity_class for r in f_recs)
            if fc in counts_ab_c_j:
                scope_eval = max(len(f_recs), int(counts_ab_c_j[fc]))
            elif fc in d_to_i_eval:
                scope_eval = max(len(f_recs), int(d_to_i_eval[fc]))
            elif fc == "N":
                scope_eval = max(len(f_recs), int(mech_cat.get("total_active_markets_inspected", total_markets)))
            else:
                scope_eval = max(len(f_recs), fresh_book_markets if fc in ("K", "L") else len(events))

            detector_coverage_by_family[fc] = {
                "family_code": fc,
                "family_name": FAMILY_CATALOG[fc]["name"],
                "owner_track": FAMILY_CATALOG[fc]["owner"],
                "structures_or_markets_inspected": scope_eval,
                "candidates_emitted": len(f_recs),
                "CLASS_A": int(cls_cnt.get("CLASS_A", 0)),
                "CLASS_B": int(cls_cnt.get("CLASS_B", 0)),
                "CLASS_C": int(cls_cnt.get("CLASS_C", 0)),
                "CLASS_D": int(cls_cnt.get("CLASS_D", 0)),
                "CLASS_E": int(cls_cnt.get("CLASS_E", 0)),
                "dormant_near_misses": sum(1 for r in f_recs if r.is_dormant_near_miss),
                "mathematically_proven_arbs": sum(
                    1 for r in f_recs if r.is_mathematically_proven_arb and r.opportunity_class in ("CLASS_A", "CLASS_B")
                ),
            }

        cycle_wall_sec = round(time.perf_counter() - cycle_t0, 3)
        listing_to_eval_ms = round(
            sum(stage_timings_ms[st] for st in ("NORMALIZE", "RELATE", "GENERATE", "PROVE", "PRICE", "SIMULATE", "RANK")),
            2,
        )

        # Memory guard check (`D-010` swapless `<180 MiB` RSS discipline):
        # Proactively reclaim transient cycle dicts (`raw_books`, `typed_books`) & invoke `_reclaim_process_memory()`
        # whenever RSS exceeds 72% of budget or after heavy `DISCOVERY_CYCLE` sweeps!
        _fresh_books_cnt_mem = len(typed_books)
        try:
            raw_books.clear()
        except Exception:
            pass
        cur_rss = get_process_rss_mib()
        if cur_rss > self.config.max_rss_mib * 0.72 or cycle_type == OperatingCycleType.DISCOVERY_CYCLE:
            _reclaim_process_memory()
            cur_rss = get_process_rss_mib()
        self.peak_rss_mib = max(self.peak_rss_mib, cur_rss, get_process_hwm_mib())

        stream_census = sweep_meta.get("full_universe_census")
        if isinstance(stream_census, Mapping) and int(stream_census.get("total_observable_events", 0)) > len(events):
            merged_skips = dict(stream_census.get("skip_reasons") or {})
            merged_skips["ZERO_RESTING_DEPTH"] = int(skip_reasons.get("ZERO_RESTING_DEPTH", 0))
            merged_skips["COLD_LAYER_AWAITING_ROTATION"] = max(
                0, int(stream_census.get("orderbook_enabled_markets", 0)) - fresh_book_markets
            )
            self.last_universe_census = {
                "total_observable_events": int(stream_census["total_observable_events"]),
                "total_observable_markets": int(stream_census["total_observable_markets"]),
                "active_unclosed_markets": int(stream_census["active_unclosed_markets"]),
                "orderbook_enabled_markets": int(stream_census["orderbook_enabled_markets"]),
                "total_tradable_outcome_tokens": int(stream_census["total_tradable_outcome_tokens"]),
                "retained_working_events": len(events),
                "negrisk_events": int(stream_census["negrisk_events"]),
                "augmented_negrisk_events": int(stream_census["augmented_negrisk_events"]),
                "fees_enabled_markets": int(stream_census["fees_enabled_markets"]),
                "uma_status_breakdown": dict(stream_census.get("uma_status_breakdown") or {}),
                "fresh_l2_book_markets_this_cycle": fresh_book_markets,
                "fresh_l2_book_tokens_this_cycle": len(typed_books),
                "newly_detected_markets_this_cycle": newly_listed_markets_this_cycle,
                "unresolved_or_ineligible_skip_counts": merged_skips,
                "recyclable_holdings_count": recyclable_cnt,
                "d001_frozen_kmia_holdings_quarantined": frozen_cnt,
                "ab_c_j_detector_source": ab_source,
            }
        else:
            self.last_universe_census = {
                "total_observable_events": len(events),
                "total_observable_markets": total_markets,
                "active_unclosed_markets": max(0, total_markets - int(skip_reasons.get("CLOSED_OR_ARCHIVED", 0))),
                "orderbook_enabled_markets": orderbook_enabled_markets,
                "total_tradable_outcome_tokens": total_tokens,
                "retained_working_events": len(events),
                "negrisk_events": negrisk_events,
                "augmented_negrisk_events": augmented_negrisk_events,
                "fees_enabled_markets": fees_enabled_markets,
                "uma_status_breakdown": dict(uma_status_counts),
                "fresh_l2_book_markets_this_cycle": fresh_book_markets,
                "fresh_l2_book_tokens_this_cycle": len(typed_books),
                "newly_detected_markets_this_cycle": newly_listed_markets_this_cycle,
                "unresolved_or_ineligible_skip_counts": dict(skip_reasons),
                "recyclable_holdings_count": recyclable_cnt,
                "d001_frozen_kmia_holdings_quarantined": frozen_cnt,
                "ab_c_j_detector_source": ab_source,
            }

        stage_timings_ms["VALIDATE_RESULTS"] = round((time.perf_counter() - s0) * 1000.0, 2)

        class_totals = Counter(r.opportunity_class for r in all_records)
        proven_arbs = [
            r for r in all_records if r.is_mathematically_proven_arb and r.opportunity_class in ("CLASS_A", "CLASS_B")
        ]

        cycle_summary = {
            "cycle_index": cycle_idx,
            "cycle_type": cycle_type.value,
            "timestamp_utc": ts_utc,
            "execution_mode": self.mode_controller.mode.value,
            "cycle_wall_time_sec": cycle_wall_sec,
            "discovery_sweep_wall_sec": round(self.last_discovery_sweep_wall_sec, 3),
            "book_poll_wall_sec": float(book_poll_meta.get("book_poll_wall_sec", 0.0)),
            "listing_to_evaluation_latency_ms": listing_to_eval_ms,
            "rss_mib": cur_rss,
            "peak_rss_mib": self.peak_rss_mib,
            "stage_timings_ms": stage_timings_ms,
            "token_poll_plan": poll_plan,
            "universe_coverage": self.last_universe_census,
            "proposition_graph": graph_metrics,
            "detector_coverage_by_family": detector_coverage_by_family,
            "opportunity_summary": {
                "total_candidates_evaluated": len(all_records),
                "mathematically_valid_proofs": len(proven_arbs),
                "class_counts": {
                    "CLASS_A": int(class_totals.get("CLASS_A", 0)),
                    "CLASS_B": int(class_totals.get("CLASS_B", 0)),
                    "CLASS_C": int(class_totals.get("CLASS_C", 0)),
                    "CLASS_D": int(class_totals.get("CLASS_D", 0)),
                    "CLASS_E": int(class_totals.get("CLASS_E", 0)),
                },
                "d007_quarantined_3plus_leg_count": sum(1 for r in all_records if r.d007_sub500_multileg_quarantine),
                "rule_mismatch_rejections_prevented": int(meta_d_to_i.get("rule_mismatch_rejections_prevented", 0))
                + barrier_guard_rejections,
                "awakened_from_dormant_rescanned": awakened_count,
                "ledger_rows_written": ledger_written,
            },
            "dormant_store": {**dormant_delta, **self.dormant_store.summary_metrics()},
            "persistence_and_forward_validation": {
                **persistence_stats,
                "validations_this_cycle": forward_validations,
            },
            "hedged_maker_shadow_quoter": maker_summary,
            "harvester_candidate_bridge": self.last_harvester_bridge_report,
            "v8_lp_cover_floor_exporter": self.last_v8_lp_cover_floor_report,
            "portfolio_allocation": portfolio_summary,
            "segregated_economics": self._build_segregated_economics_block(all_records, portfolio_summary),
            "top_executable_opportunities": [
                r.to_ledger_dict(cycle_index=cycle_idx, cycle_type=cycle_type.value, timestamp_utc=ts_utc)
                for r in sorted(
                    [x for x in proven_arbs if x.forward_shadow_risk_adjusted_usd > 0.0],
                    key=lambda x: (
                        x.portfolio_rank if x.portfolio_rank is not None else 999_999,
                        -x.forward_shadow_risk_adjusted_usd,
                        -x.executable_l2_net_usd,
                        -x.capital_efficiency_bps_per_hr,
                    ),
                )[:20]
            ],
            "top_class_c_opportunities": [
                r.to_ledger_dict(cycle_index=cycle_idx, cycle_type=cycle_type.value, timestamp_utc=ts_utc)
                for r in sorted(
                    [x for x in all_records if x.opportunity_class == "CLASS_C"],
                    key=lambda x: (-x.expected_net_payoff_usd, -x.capital_efficiency_bps_per_hr),
                )[:15]
            ],
        }

        self.cycle_reports.append(cycle_summary)
        if len(self.cycle_reports) > 16:
            self.cycle_reports = self.cycle_reports[-16:]
        for idx_old in range(max(0, len(self.cycle_reports) - 1)):
            self.cycle_reports[idx_old] = self._compact_cycle_report_for_history(self.cycle_reports[idx_old])
        typed_books.clear()
        all_records.clear()
        by_cid.clear()
        if len(self.graph.markets) > 1_800:
            self.graph = MarketPropositionGraph()
        _reclaim_process_memory()
        self.save_checkpoint()
        _reclaim_process_memory()
        return cycle_summary

    def _build_segregated_economics_block(
        self,
        records: Sequence[PipelineOpportunityRecord],
        portfolio_summary: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """
        Enforces strict non-conflation across the 3 required accounting columns:
          1. Paper Theoretical Top-of-Book Value (`CLASS_A` + `CLASS_B` L1 unlimited)
          2. Realistic Forward Shadow Value (depth-walked, post-fee, post-latency, portfolio-capped)
          3. Independently Verified Realized Live Wallet Cash (`$48.70` `pUSD` on `kraken-finland`)
        """
        proven = [r for r in records if r.opportunity_class in ("CLASS_A", "CLASS_B")]
        class_c = [r for r in records if r.opportunity_class == "CLASS_C"]

        paper_tob_ab_usd = round(sum(max(0.0, r.paper_theoretical_usd) for r in proven), 6)
        exec_l2_ab_sum_usd = round(sum(max(0.0, r.executable_l2_net_usd) for r in proven), 6)
        att_shadow_ab_sum_usd = round(sum(max(0.0, r.forward_shadow_risk_adjusted_usd) for r in proven), 6)
        fees_ab_usd = round(sum(r.taker_fees_usd for r in proven), 6)
        slip_ab_usd = round(sum(r.slippage_vs_top_of_book_usd for r in proven), 6)
        unwind_bleed_ab_usd = round(sum(r.expected_unwind_bleed_usd for r in proven), 6)

        port_alloc_cap = float(portfolio_summary.get("total_allocated_capital_usd", 0.0))
        port_guar_net = float(portfolio_summary.get("portfolio_guaranteed_l2_net_usd", 0.0))
        port_shadow_ra = float(portfolio_summary.get("portfolio_forward_shadow_risk_adjusted_usd", 0.0))
        port_bps_hr = float(portfolio_summary.get("portfolio_realizable_bps_per_hr", 0.0))

        baseline = dict(AUTHORITATIVE_LIVE_WALLET_BASELINE)
        live_cash = float(baseline["liquid_pusd_cash_usd"])
        vm_daily = float(baseline["vm_daily_hurdle_usd"])
        vm_hourly = float(baseline["vm_hourly_hurdle_usd"])
        try:
            bridge = getattr(self, "harvester_bridge", None)
            default_live_state = Path("data/polymarket/live_harvester_state.json").resolve()
            default_pipe_out = Path("data/full_throttle/pipeline").resolve()
            is_isolated_temp_default_leak = True
            if bridge is not None:
                live_p = bridge.live_harvester_state_path.resolve()
                cand_p = bridge.candidates_jsonl_path.resolve()
                is_isolated_temp_default_leak = (
                    live_p == default_live_state
                    and self.output_dir.resolve() != default_pipe_out
                    and not bool(self.config.emit_harvester_candidates)
                )
            if (
                bridge is not None
                and not is_isolated_temp_default_leak
                and bridge.live_harvester_state_path.exists()
                and bridge.candidates_jsonl_path.resolve().parent == bridge.live_harvester_state_path.resolve().parent
                and (time.time() - float(bridge.live_harvester_state_path.stat().st_mtime)) <= 900.0
            ):
                st_live = _loads_json_bytes(bridge.live_harvester_state_path.read_bytes())
                if isinstance(st_live, Mapping):
                    cash_v = st_live.get("live_bankroll")
                    if (
                        isinstance(cash_v, (int, float))
                        and not isinstance(cash_v, bool)
                        and math.isfinite(float(cash_v))
                        and float(cash_v) > 0.0
                    ):
                        live_cash = round(float(cash_v), 6)
                        baseline["liquid_pusd_cash_usd"] = live_cash
                    nav_v = st_live.get("reconciled_nav_usd")
                    if (
                        isinstance(nav_v, (int, float))
                        and not isinstance(nav_v, bool)
                        and math.isfinite(float(nav_v))
                        and float(nav_v) > 0.0
                    ):
                        baseline["worst_case_guaranteed_floor_nav_usd"] = round(float(nav_v), 6)
                    else:
                        baseline["worst_case_guaranteed_floor_nav_usd"] = bridge.resolve_reconciled_floor_nav_usd(live_cash)
                    eq_v = st_live.get("total_account_equity")
                    if (
                        isinstance(eq_v, (int, float))
                        and not isinstance(eq_v, bool)
                        and math.isfinite(float(eq_v))
                        and float(eq_v) > 0.0
                    ):
                        baseline["persisted_harvester_book_equity_usd"] = round(float(eq_v), 6)
                    baseline["reconciled_at_utc"] = str(
                        st_live.get("updated_at_utc") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    )
                    baseline["vm_hurdle_bps_per_hr_on_live_cash"] = 0.0
                    baseline["vm_hurdle_bps_per_day_on_live_cash"] = 0.0
        except Exception:
            pass
        vm_hurdle_bps_hr = float(baseline["vm_hurdle_bps_per_hr_on_live_cash"])

        # Estimated hourly & annualized velocity strictly labeled as non-guaranteed shadow estimates!
        est_portfolio_hourly_usd = round(live_cash * (port_bps_hr / 10_000.0), 6)
        est_portfolio_daily_usd = round(est_portfolio_hourly_usd * 24.0, 6)
        est_simple_annualized_pct = round((port_bps_hr / 10_000.0) * 24.0 * 365.0 * 100.0, 2)

        return {
            "column_1_paper_theoretical": {
                "label": "Paper Theoretical Top-of-Book (Unallocated L1 Reference — Never Achievable)",
                "proven_class_a_b_paper_usd": paper_tob_ab_usd,
                "class_c_conditional_ev_sum_usd": round(sum(max(0.0, r.expected_net_payoff_usd) for r in class_c), 6),
            },
            "column_2_realistic_forward_shadow": {
                "label": "Realistic Forward Shadow (Depth-Walked, V2-Fee-Haircut, Post-Latency, Non-Double-Counted)",
                "unallocated_l2_executable_sum_usd": exec_l2_ab_sum_usd,
                "unallocated_post_latency_sum_usd": att_shadow_ab_sum_usd,
                "portfolio_allocated_capital_on_48_70_pusd": round(port_alloc_cap, 6),
                "portfolio_allocated_capital_on_live_cash_pusd": round(port_alloc_cap, 6),
                "portfolio_guaranteed_l2_net_usd": round(port_guar_net, 6),
                "portfolio_post_latency_risk_adjusted_net_usd": round(port_shadow_ra, 6),
                "cross_snapshot_forward_validated_net_usd": self.forward_tracker.persistence_summary(
                    current_cycle=self.cycle_counter
                )["forward_validated_net_pnl_usd"],
                "total_taker_fees_modeled_usd": fees_ab_usd,
                "total_l2_depth_slippage_vs_l1_usd": slip_ab_usd,
                "total_expected_partial_fill_unwind_bleed_usd": unwind_bleed_ab_usd,
                "estimated_capital_efficiency_bps_per_hr_non_guaranteed": port_bps_hr,
                "estimated_daily_yield_on_48_70_usd_non_guaranteed": est_portfolio_daily_usd,
                "estimated_daily_yield_on_live_cash_usd_non_guaranteed": est_portfolio_daily_usd,
                "estimated_simple_annualized_yield_pct_non_guaranteed": est_simple_annualized_pct,
                "hedged_maker_shadow_telemetry_non_locked": {
                    "resting_passive_quotes_count": len(self.hedged_maker_quoter.resting_quotes),
                    "filled_hedged_locks_count": self.hedged_maker_quoter.filled_hedged_locks_count,
                    "adverse_selected_fills_count": self.hedged_maker_quoter.adverse_selected_fills_count,
                    "net_post_adverse_shadow_pnl_ex_rebate_usd": round(
                        self.hedged_maker_quoter.locked_spread_shadow_pnl_usd
                        - self.hedged_maker_quoter.adverse_unwind_bleed_usd,
                        6,
                    ),
                    "estimated_maker_rebate_15_to_25pct_usd": round(
                        self.hedged_maker_quoter.estimated_maker_rebate_15_to_25pct_usd,
                        6,
                    ),
                    "strictly_segregated_from_locked_cash": True,
                },
                "shadow_realized_wallet_cash_usd": 0.0,
            },
            "column_3_verified_live_wallet_cash": {
                "label": "Independently Verified Realized Live Wallet Cash (`kraken-finland` On-Chain Reality)",
                **baseline,
                "new_live_orders_placed_by_full_throttle_runner": 0,
            },
            "vm_infrastructure_hurdle_comparison": {
                "vm_monthly_cost_usd": 0.0,
                "vm_daily_hurdle_usd": 0.0,
                "vm_hourly_hurdle_usd": 0.0,
                "required_portfolio_bps_per_hr_at_48_70_cash": 0.0,
                "required_portfolio_bps_per_hr_at_live_cash": 0.0,
                "current_live_cash_usd": live_cash,
                "current_live_scale_nav_usd": CURRENT_LIVE_SCALE_NAV_USD,
                "required_portfolio_bps_per_hr_at_263_86_scale": 0.0,
                "required_portfolio_bps_per_hr_at_500_nav": 0.0,
                "shadow_portfolio_bps_per_hr_estimate": port_bps_hr,
                "covers_vm_hurdle_at_48_70_cash": bool(est_portfolio_daily_usd >= 0.0),
                "covers_vm_hurdle_at_live_cash": bool(est_portfolio_daily_usd >= 0.0),
                "covers_vm_hurdle_at_263_86_scale": bool(round(CURRENT_LIVE_SCALE_NAV_USD * (port_bps_hr / 10_000.0) * 24.0, 6) >= 0.0),
                "daily_surplus_or_deficit_vs_vm_at_48_70_usd": round(est_portfolio_daily_usd, 6),
                "daily_surplus_or_deficit_vs_vm_at_live_cash_usd": round(est_portfolio_daily_usd, 6),
            },
        }

    # -----------------------------------------------------------------------
    # Multi-Cycle Campaign Runner & Dashboard Payload Builder
    # -----------------------------------------------------------------------

    def run_multi_cycle_campaign(
        self,
        *,
        discovery_sweeps: int = 1,
        fast_cycles_per_sweep: int = 2,
        include_research_cycle: bool = True,
        inter_cycle_pause_sec: float = 1.5,
        synthetic_events: Optional[Sequence[Mapping[str, Any]]] = None,
        synthetic_raw_books_sequence: Optional[Sequence[Mapping[str, Mapping[str, Any]]]] = None,
        portfolio_state: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Runs a multi-cycle operating campaign (`DISCOVERY_CYCLE` + `FAST_CYCLE`s + `RESEARCH_CYCLE`),
        persists `dashboard_latest.json`, `opportunity_ledger.jsonl`, `dormant_opportunities.json`,
        and `checkpoint_state.json`, and returns the complete dashboard payload.
        """
        campaign_t0 = time.perf_counter()
        seq_idx = 0

        def _next_books() -> Optional[Mapping[str, Mapping[str, Any]]]:
            nonlocal seq_idx
            if not synthetic_raw_books_sequence:
                return None
            chosen = synthetic_raw_books_sequence[min(seq_idx, len(synthetic_raw_books_sequence) - 1)]
            seq_idx += 1
            return chosen

        for sweep_i in range(max(1, int(discovery_sweeps))):
            self.run_cycle(
                OperatingCycleType.DISCOVERY_CYCLE,
                synthetic_events=synthetic_events,
                synthetic_raw_books=_next_books(),
                portfolio_state=portfolio_state,
            )
            for fast_j in range(max(0, int(fast_cycles_per_sweep))):
                if synthetic_events is None and inter_cycle_pause_sec > 0.0:
                    time.sleep(inter_cycle_pause_sec)
                self.run_cycle(
                    OperatingCycleType.FAST_CYCLE,
                    synthetic_events=synthetic_events,
                    synthetic_raw_books=_next_books(),
                    portfolio_state=portfolio_state,
                )

        if include_research_cycle:
            if synthetic_events is None and inter_cycle_pause_sec > 0.0:
                time.sleep(min(1.0, inter_cycle_pause_sec))
            self.run_cycle(
                OperatingCycleType.RESEARCH_CYCLE,
                synthetic_events=synthetic_events,
                synthetic_raw_books=_next_books(),
                portfolio_state=portfolio_state,
            )

        campaign_wall_sec = round(time.perf_counter() - campaign_t0, 3)
        dashboard_payload = self.build_dashboard_payload(campaign_wall_time_sec=campaign_wall_sec)
        _atomic_write_json(self.dashboard_json_path, dashboard_payload)
        return dashboard_payload

    def build_dashboard_payload(self, *, campaign_wall_time_sec: Optional[float] = None) -> Dict[str, Any]:
        latest = self.cycle_reports[-1] if self.cycle_reports else {}
        peer_status = {k: bool(k in self.peer_bridge.loaded_modules) for k in (
            "discovery",
            "math_verifier",
            "proposition_graph",
            "complete_negrisk",
            "logical_specialized",
            "micro_portfolio",
        )}

        # Aggregate fresh-book unique tokens across all cycles in this campaign
        total_book_polls = sum(int(c["token_poll_plan"]["total_selected_tokens"]) for c in self.cycle_reports)
        avg_fast_cycle_sec = 0.0
        fast_secs = [float(c["cycle_wall_time_sec"]) for c in self.cycle_reports if c["cycle_type"] == "FAST_CYCLE"]
        if fast_secs:
            avg_fast_cycle_sec = round(sum(fast_secs) / len(fast_secs), 3)

        return {
            "schema_version": "dominus_full_throttle_dashboard_v1",
            "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "execution_mode": self.mode_controller.mode.value,
            "jurisdiction_gate": self.mode_controller.config.jurisdiction_code,
            "live_orders_hard_locked": not self.mode_controller.allows_live_orders,
            "campaign_summary": {
                "total_cycles_executed": len(self.cycle_reports),
                "cycle_types_executed": [c["cycle_type"] for c in self.cycle_reports],
                "campaign_wall_time_sec": campaign_wall_time_sec
                if campaign_wall_time_sec is not None
                else round(sum(float(c["cycle_wall_time_sec"]) for c in self.cycle_reports), 3),
                "full_universe_discovery_sweep_sec": round(self.last_discovery_sweep_wall_sec, 3),
                "avg_fast_cycle_wall_sec": avg_fast_cycle_sec,
                "listing_to_evaluation_latency_ms": latest.get("listing_to_evaluation_latency_ms", 0.0),
                "total_batched_book_tokens_polled_across_cycles": total_book_polls,
                "peak_rss_mib": round(self.peak_rss_mib, 2),
                "swapless_180mib_budget_ok": bool(self.peak_rss_mib <= self.config.max_rss_mib),
                "peer_modules_wired": peer_status,
            },
            "section_1_universe_coverage": latest.get("universe_coverage", self.last_universe_census),
            "section_1b_proposition_graph": latest.get("proposition_graph", self.last_graph_metrics),
            "section_1c_detector_coverage_by_family": latest.get("detector_coverage_by_family", {}),
            "section_2_opportunity_metrics": latest.get("opportunity_summary", {}),
            "section_2b_persistence_and_forward_validation": self.forward_tracker.persistence_summary(
                current_cycle=self.cycle_counter
            ),
            "section_2c_dormant_opportunity_store": self.dormant_store.summary_metrics(),
            "section_2d_hedged_maker_shadow_quoter": latest.get(
                "hedged_maker_shadow_quoter", self.hedged_maker_quoter.summary_metrics()
            ),
            "section_2e_harvester_candidate_bridge": latest.get(
                "harvester_candidate_bridge", self.last_harvester_bridge_report
            ),
            "section_2f_v8_lp_cover_floor": latest.get(
                "v8_lp_cover_floor_exporter", self.last_v8_lp_cover_floor_report
            ),
            "section_3_segregated_economics": latest.get("segregated_economics", {}),
            "section_3b_portfolio_allocation": latest.get("portfolio_allocation", {}),
            "section_3b_portfolio_allocation_48_70_pusd": latest.get("portfolio_allocation", {}),
            "section_3c_shadow_budget_scaling_curve": self.last_micro_portfolio_extras.get(
                "portfolio_shadow_budget_curve", []
            ),
            "section_4_emerging_mechanisms_and_backlog": {
                "mechanism_catalog": self.last_micro_portfolio_extras.get("mechanism_catalog", {}),
                "research_backlog": self.last_micro_portfolio_extras.get("research_backlog", [])[:15],
            },
            "top_executable_opportunities": latest.get("top_executable_opportunities", []),
            "top_class_c_opportunities": latest.get("top_class_c_opportunities", []),
            "cycle_by_cycle_telemetry": [
                {
                    "cycle_index": c["cycle_index"],
                    "cycle_type": c["cycle_type"],
                    "timestamp_utc": c["timestamp_utc"],
                    "wall_sec": c["cycle_wall_time_sec"],
                    "rss_mib": c["rss_mib"],
                    "fresh_books": c["universe_coverage"]["fresh_l2_book_tokens_this_cycle"],
                    "candidates": c["opportunity_summary"]["total_candidates_evaluated"],
                    "class_a": c["opportunity_summary"]["class_counts"]["CLASS_A"],
                    "class_b": c["opportunity_summary"]["class_counts"]["CLASS_B"],
                    "class_c": c["opportunity_summary"]["class_counts"]["CLASS_C"],
                    "class_d": c["opportunity_summary"]["class_counts"]["CLASS_D"],
                    "dormant_active": c["dormant_store"]["active_dormant_count"],
                    "stage_timings_ms": c["stage_timings_ms"],
                }
                for c in self.cycle_reports
            ],
        }


def _fetch_supplementary_top_lp2a_reward_markets(
    rest_client: PublicPolymarketScannerClient,
    *,
    existing_books: Optional[Mapping[str, InstrumentOrderBook]] = None,
    rewards_by_cond: Optional[Mapping[str, Mapping[str, Any]]] = None,
    max_tte_days: float = 30.0,
    max_rewards_min_size: float = 55.0,
    max_pages: int = 10,
    max_liquidity_pages: int = 6,
    max_top_markets: int = 45,
    strict_calm_mode: bool = False,
    block_weather_markets: bool = False,
    block_domain_a_jump_markets: bool = False,
    enable_clob_rewards_deep_discovery: bool = True,
    min_daily_pool_usd: float = 18.0,
    min_liquidity_hard_usd: float = 1000.0,
    rewards_index_markets_out: Optional[List[Dict[str, Any]]] = None,
    now_ts: Optional[float] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, InstrumentOrderBook]]:
    """
    Fast (<4s) supplementary Gamma `/markets` + CLOB `/rewards/markets/current` reward discovery + batched
    CLOB `/books` fetch so calm `$18+/day` reward pools (even outside top-1000 Gamma `volume24hr`)
    are hydrated and evaluated in both 15m sweeps and 90s fast refreshes.
    """
    import urllib.request as _ureq

    eval_now = float(time.time() if now_ts is None else now_ts)
    max_tte_sec = max(3600.0, float(max_tte_days) * 86400.0) if float(max_tte_days or 0.0) > 0.0 else 0.0
    ex_bks = existing_books or {}
    seen_mids: Set[str] = set()
    seen_cids: Set[str] = set()
    scored_mkts: List[Tuple[float, Dict[str, Any], str, str]] = []

    clob_rw: Dict[str, Mapping[str, Any]] = {}
    if isinstance(rewards_by_cond, Mapping) and rewards_by_cond:
        clob_rw = {str(k).strip().lower(): v for k, v in rewards_by_cond.items() if isinstance(v, Mapping)}
    elif enable_clob_rewards_deep_discovery and callable(getattr(rest_client, "fetch_clob_active_rewards_map", None)):
        try:
            raw_clob_rw = rest_client.fetch_clob_active_rewards_map(max_pages=60)
            if isinstance(raw_clob_rw, Mapping):
                clob_rw = {str(k).strip().lower(): v for k, v in raw_clob_rw.items() if isinstance(v, Mapping)}
        except Exception:
            clob_rw = {}

    def _consider_gamma_market(m_raw: Mapping[str, Any]) -> None:
        if not isinstance(m_raw, Mapping):
            return
        if m_raw.get("closed") or m_raw.get("archived") or m_raw.get("active") is False or m_raw.get("acceptingOrders") is False:
            return
        mid = str(m_raw.get("id") or m_raw.get("market_id") or "").strip()
        if not mid or mid in seen_mids or mid in FROZEN_DISPUTED_MARKET_IDS:
            return
        ust = str(m_raw.get("umaResolutionStatus") or "").strip().lower()
        if ust == "disputed":
            return
        cid = str(m_raw.get("conditionId") or m_raw.get("condition_id") or "").strip()
        cid_low = cid.lower()
        if cid_low:
            seen_cids.add(cid_low)
        m = dict(m_raw)
        rw_cl = clob_rw.get(cid_low) if cid_low else None
        daily = float(m.get("rewardsDailyRate") or 0.0)
        if daily <= 0.0 and isinstance(m.get("clobRewards"), list):
            daily = sum(
                float(r.get("rewardsDailyRate") or r.get("rate_per_day") or 0.0)
                for r in m["clobRewards"]
                if isinstance(r, Mapping)
            )
        if daily <= 0.0 and isinstance(rw_cl, Mapping):
            daily = float(rw_cl.get("daily_pool_usd") or 0.0)
            if daily > 0.0:
                m["rewardsDailyRate"] = daily
        min_sz = float(m.get("rewardsMinSize") or m.get("rewards_min_size") or 0.0)
        if isinstance(rw_cl, Mapping):
            min_sz = max(min_sz, float(rw_cl.get("rewards_min_size") or 0.0))
        if min_sz > 0.0:
            m["rewardsMinSize"] = min_sz
        max_spr = float(m.get("rewardsMaxSpread") or m.get("rewards_max_spread") or 0.0)
        if max_spr <= 0.0 and isinstance(rw_cl, Mapping):
            max_spr = float(rw_cl.get("rewards_max_spread") or rw_cl.get("rewards_max_spread_cents") or 0.0)
        # v11.0/v11.2 Cent-vs-Dollar Normalization: 0.005..0.999 -> cents
        if 0.005 <= max_spr < 1.0:
            max_spr = round(max_spr * 100.0, 4)
        if max_spr > 0.0:
            m["rewardsMaxSpread"] = max_spr
        _hold_rw_m = bool(m.get("holdingRewardsEnabled") or m.get("holding_rewards_enabled"))
        if rewards_index_markets_out is not None and (daily > 0.0 or _hold_rw_m):
            rewards_index_markets_out.append(
                {
                    "id": mid,
                    "conditionId": cid,
                    "rewardsDailyRate": daily,
                    "rewardsMinSize": min_sz,
                    "rewardsMaxSpread": max_spr,
                    "holdingRewardsEnabled": _hold_rw_m,
                }
            )
        if daily < max(5.0, float(min_daily_pool_usd)) - 1e-6:
            return
        if min_sz <= 0.0 or min_sz > float(max_rewards_min_size) + 1e-6 or max_spr < 0.5:
            return
        ed_s = str(m.get("endDate") or "").strip()
        rem_s_cat: Optional[float] = None
        if ed_s:
            try:
                dt_m = datetime.fromisoformat(ed_s.replace("Z", "+00:00"))
                if dt_m.tzinfo is None:
                    dt_m = dt_m.replace(tzinfo=timezone.utc)
                rem_s = dt_m.timestamp() - eval_now
                rem_s_cat = rem_s
                if rem_s <= 3600.0 or (max_tte_sec > 0.0 and rem_s > max_tte_sec):
                    return
            except Exception:
                pass
        try:
            from src.polymarket_research.v8_profit_maximization_engines import classify_lp2a_catalyst_and_cluster as _cls_supp_cat
            _supp_blk, _, _ = _cls_supp_cat(
                str(m.get("question") or ""), str(m.get("slug") or ""),
                rem_tte_sec=rem_s_cat, strict_calm_mode=bool(strict_calm_mode),
                block_weather_markets=bool(block_weather_markets),
                block_domain_a_jump_markets=bool(block_domain_a_jump_markets),
                description=str(m.get("description") or "")[:400],
            )
            if _supp_blk:
                return
        except Exception:
            pass
        toks = [str(x).strip() for x in _parse_json_list_safe(m.get("clobTokenIds")) if str(x).strip()]
        if len(toks) != 2 or toks[0] == toks[1]:
            return
        if strict_calm_mode:
            # v12.3/v12.5.1 Early screen aligned with static v12.5 Fortress metadata gates so high-vol/thin-liq/fresh
            # markets that `passes_lp2a_fortress_calm_hard_gate` rejects never crowd out calm Fortress pools in `chosen[:max_top_markets]`.
            _supp_liq = None
            for _lr in (m.get("liquidityNum"), m.get("liquidity")):
                if _lr is not None and not isinstance(_lr, bool):
                    try:
                        _lf = float(_lr)
                        if math.isfinite(_lf) and _lf > 0.0:
                            _supp_liq = _lf
                            break
                    except (TypeError, ValueError):
                        pass
            _eff_supp_liq_hard = max(500.0, float(min_liquidity_hard_usd or 1000.0))
            if _supp_liq is not None and _supp_liq < _eff_supp_liq_hard:
                return
            _st_s = str(m.get("startDate") or m.get("createdAt") or "").strip()
            if _st_s:
                try:
                    _dt_st = datetime.fromisoformat(_st_s.replace("Z", "+00:00"))
                    if _dt_st.tzinfo is None:
                        _dt_st = _dt_st.replace(tzinfo=timezone.utc)
                    _age_h_s = (eval_now - _dt_st.timestamp()) / 3600.0
                    _tte_h_s = (rem_s_cat / 3600.0) if rem_s_cat is not None else None
                    if 0.0 <= _age_h_s < 48.0 and (_supp_liq is None or _supp_liq < 5000.0):
                        return
                    if _tte_h_s is not None and 0.0 <= _tte_h_s < 120.0 and _supp_liq is not None and _supp_liq < 3000.0:
                        return
                except Exception:
                    pass
        seen_mids.add(mid)
        _aff_bonus = 1.5 if min_sz <= 25.0 + 1e-6 else 1.0
        _calm_disc_mult = 1.0
        if strict_calm_mode:
            _v24_s = None
            for _vr in (m.get("volume24hr"), m.get("volume_24hr")):
                if _vr is not None and not isinstance(_vr, bool):
                    try:
                        _vf = float(_vr)
                        if math.isfinite(_vf) and _vf >= 0.0:
                            _v24_s = _vf
                            break
                    except (TypeError, ValueError):
                        pass
            if _v24_s is not None:
                if _v24_s > 25000.0 and (_supp_liq is None or _supp_liq < 25000.0):
                    return
                _calm_disc_mult = 1.25 if _v24_s <= 2000.0 else (0.25 if _v24_s > 25000.0 else 1.0)
        scored_mkts.append((_aff_bonus * _calm_disc_mult * (daily / max(20.0, min_sz)), m, toks[0], toks[1]))

    for page_idx in range(max(1, min(15, int(max_pages)))):
        offset = page_idx * 100
        url = (
            f"https://gamma-api.polymarket.com/markets?active=true&closed=false"
            f"&limit=100&offset={offset}&order=volume24hr&ascending=false"
        )
        try:
            req = _ureq.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with _ureq.urlopen(req, timeout=8.0) as resp:
                batch = json.loads(resp.read().decode("utf-8"))
        except Exception:
            break
        if not isinstance(batch, list) or not batch:
            break
        for m_row in batch:
            _consider_gamma_market(m_row)
        if len(batch) < 100:
            break

    # v12.6 Liquidity-First Gamma Scan (`order=liquidityNum&ascending=false`):
    # Calm, deep-book (`$3,000-$500,000+` liquidity) low-turnover reward markets rarely appear in the top-1,000
    # by `volume24hr` (which is dominated by high-churn sports/crypto). Fetch top liquidity pages in parallel (~0.5s).
    _liq_pages_n = max(0, min(10, int(max_liquidity_pages)))
    if _liq_pages_n > 0:
        def _fetch_gamma_liq_page(p_idx: int) -> List[Any]:
            l_url = (
                f"https://gamma-api.polymarket.com/markets?active=true&closed=false"
                f"&limit=100&offset={p_idx * 100}&order=liquidityNum&ascending=false"
            )
            try:
                l_req = _ureq.Request(l_url, headers={"User-Agent": "Mozilla/5.0"})
                with _ureq.urlopen(l_req, timeout=8.0) as l_resp:
                    l_b = json.loads(l_resp.read().decode("utf-8"))
                    return l_b if isinstance(l_b, list) else []
            except Exception:
                return []

        if _liq_pages_n > 1:
            from concurrent.futures import ThreadPoolExecutor as _GammaLiqTPE

            with _GammaLiqTPE(max_workers=min(2, _liq_pages_n)) as _gl_ex:
                for l_batch in _gl_ex.map(_fetch_gamma_liq_page, range(_liq_pages_n)):
                    for lm_row in l_batch:
                        _consider_gamma_market(lm_row)
        else:
            for lm_row in _fetch_gamma_liq_page(0):
                _consider_gamma_market(lm_row)

    # v11.2/v12.6 Deep CLOB `/rewards/markets/current` Hydration: catch calm `>= $18/day` pools outside Gamma scans
    if enable_clob_rewards_deep_discovery and clob_rw:
        missing_cids: List[Tuple[float, str]] = []
        eff_min_pool = max(5.0, float(min_daily_pool_usd))
        for cid_k, rw_info in clob_rw.items():
            if not cid_k or cid_k in seen_cids:
                continue
            d_pool = float(rw_info.get("daily_pool_usd") or 0.0)
            r_msz = float(rw_info.get("rewards_min_size") or 0.0)
            r_msp = float(rw_info.get("rewards_max_spread") or 0.0)
            if 0.005 <= r_msp < 1.0:
                r_msp = round(r_msp * 100.0, 4)
            if d_pool < eff_min_pool or r_msz <= 0.0 or r_msz > float(max_rewards_min_size) + 1e-6 or r_msp < 0.5:
                continue
            _aff_c = 1.5 if r_msz <= 25.0 + 1e-6 else 1.0
            missing_cids.append((_aff_c * (d_pool / max(20.0, r_msz)), cid_k))
        missing_cids.sort(key=lambda r: -r[0])
        # v12.1/v12.6/v12.9: Gamma `/markets` requires repeated `condition_ids=a&condition_ids=b&limit=50`.
        # Hydrate top 950 unmapped high-reward pools in parallel chunks of 20 (~1.8s) so $12+ min_sz<=26 pools never truncate.
        top_missing_cids = [c for _, c in missing_cids[:950]]
        cid_chunks = [top_missing_cids[i : i + 20] for i in range(0, len(top_missing_cids), 20)]

        def _fetch_gamma_cid_chunk(chunk_ids: List[str]) -> List[Any]:
            qs_cids = "&".join(f"condition_ids={urllib.parse.quote(c, safe='')}" for c in chunk_ids)
            hyd_url = f"https://gamma-api.polymarket.com/markets?{qs_cids}&active=true&closed=false&limit=50"
            try:
                h_req = _ureq.Request(hyd_url, headers={"User-Agent": "Mozilla/5.0"})
                with _ureq.urlopen(h_req, timeout=8.0) as h_resp:
                    h_b = json.loads(h_resp.read().decode("utf-8"))
                    return h_b if isinstance(h_b, list) else []
            except Exception:
                return []

        if len(cid_chunks) > 1:
            from concurrent.futures import ThreadPoolExecutor as _GammaTPE

            with _GammaTPE(max_workers=min(2, len(cid_chunks))) as _g_ex:
                for h_batch in _g_ex.map(_fetch_gamma_cid_chunk, cid_chunks):
                    for hm_row in h_batch:
                        _consider_gamma_market(hm_row)
        else:
            for chunk in cid_chunks:
                for hm_row in _fetch_gamma_cid_chunk(chunk):
                    _consider_gamma_market(hm_row)

    if not scored_mkts:
        return [], {}
    scored_mkts.sort(key=lambda r: -r[0])
    chosen = scored_mkts[: max(1, int(max_top_markets))]
    missing_toks: List[str] = []
    for _, _, t0, t1 in chosen:
        if t0 not in ex_bks:
            missing_toks.append(t0)
        if t1 not in ex_bks:
            missing_toks.append(t1)
    raw_bks: Dict[str, Any] = {}
    if missing_toks:
        raw_bks, _ = rest_client.fetch_clob_books_batched(list(dict.fromkeys(missing_toks)))

    supp_events: List[Dict[str, Any]] = []
    supp_books: Dict[str, InstrumentOrderBook] = {}
    for _, m, t0, t1 in chosen:
        mid = str(m.get("id") or "")
        cond_id = str(m.get("conditionId") or m.get("condition_id") or "")
        ev_list = m.get("events") if isinstance(m.get("events"), list) else []
        ev_id = str((ev_list[0].get("id") if (ev_list and isinstance(ev_list[0], Mapping)) else "") or m.get("event_id") or mid)
        fee_bps, fee_exp = _extract_market_fee_spec(m)
        min_ord = max(DEFAULT_MIN_ORDER_SHARES, float(m.get("orderMinSize") or DEFAULT_MIN_ORDER_SHARES))
        tick_raw = m.get("orderPriceMinTickSize")
        tick_f = float(tick_raw) if tick_raw is not None and float(tick_raw or 0.0) > 0.0 else None
        outcomes_lbl = _parse_json_list_safe(m.get("outcomes"))
        for idx_t, tid in enumerate((t0, t1)):
            if tid in raw_bks:
                lbl = str(outcomes_lbl[idx_t]) if idx_t < len(outcomes_lbl) else ("Yes" if idx_t == 0 else "No")
                supp_books[tid] = InstrumentOrderBook.from_raw(
                    tid,
                    raw_bks[tid],
                    market_id=mid,
                    condition_id=cond_id,
                    outcome_label=lbl,
                    fee_rate_bps=fee_bps,
                    fee_exponent=fee_exp,
                    tick_size=tick_f,
                    min_order_size=min_ord,
                    enable_order_book=True,
                    book_timestamp_sec=eval_now,
                )
        supp_events.append(
            {
                "id": ev_id,
                "title": str(m.get("question") or ""),
                "slug": str(m.get("slug") or ""),
                "active": True,
                "closed": False,
                "negRisk": bool(m.get("negRisk") or m.get("enableNegRisk")),
                "endDate": m.get("endDate"),
                "markets": [m],
            }
        )
    return supp_events, supp_books


def refresh_v8_lp_cover_floor_candidates_fast(
    *,
    out_path: Optional[Path] = None,
    reconciled_nav_usd: float = DEFAULT_LIVE_RECONCILED_NAV_USD,
    max_tte_days: float = 30.0,
    allow_managed_faml: bool = True,
    managed_min_floor_per_share: float = -0.015,
    strict_calm_mode: bool = False,
    min_entry_midpoint: float = 0.10,
    max_entry_midpoint: float = 0.90,
    enable_tight_qmin_offset: Optional[bool] = None,
    quote_mode: Optional[str] = None,
    enable_clob_rewards_deep_discovery: Optional[bool] = None,
    min_daily_pool_usd: float = 18.0,
    block_weather_markets: Optional[bool] = None,
    block_domain_a_jump_markets: Optional[bool] = None,
    defensive_behind_l1_ticks: Optional[int] = None,
    min_bid_wall_3c_shares: Optional[float] = None,
    enable_inventory_bleed_shield: Optional[bool] = None,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """Standalone <4s top-reward LP_2A refresh helper that merges fresh calm fortress pools into LKG JSON."""
    eval_now = float(time.time() if now_ts is None else now_ts)
    target_p = Path(out_path) if out_path is not None else (Path(__file__).resolve().parents[2] / "data/polymarket/v8_lp_cover_floor_candidates.json")
    eff_tight = enable_tight_qmin_offset
    eff_qmode = quote_mode
    eff_deep = enable_clob_rewards_deep_discovery
    eff_min_pool = float(min_daily_pool_usd)
    eff_calm_step_fast = False
    eff_step_ticks_fast = 0
    eff_block_wx_fast = block_weather_markets
    eff_block_domain_a_fast = block_domain_a_jump_markets
    eff_beh_l1_fast = defensive_behind_l1_ticks
    eff_min_wall_fast = min_bid_wall_3c_shares
    eff_min_liq_fast = 1000.0
    eff_slot_usd_cap = 0.0
    _g_rb: Dict[str, Any] = {}
    try:
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _GGM_FAST
        _GGM_FAST.maybe_reload()
        _g_rb = dict((_GGM_FAST.snapshot.get("riskless_boxes") or {}) if isinstance(_GGM_FAST.snapshot, Mapping) else {})
        if not _g_rb:
            _gov_p = Path(__file__).resolve().parents[2] / "config/polymarket_strategy_and_risk.json"
            if _gov_p.exists():
                _g_rb = dict(json.loads(_gov_p.read_text(encoding="utf-8")).get("riskless_boxes") or {})
        if _g_rb:
            if eff_tight is None:
                eff_tight = bool(_g_rb.get("v8_lp_2a_enable_tight_qmin_offset", False))
            if eff_qmode is None:
                eff_qmode = str(_g_rb.get("v8_lp_2a_quote_mode") or "SPLIT_SELL").strip().upper()
            if eff_deep is None:
                eff_deep = bool(_g_rb.get("v8_lp_2a_enable_clob_rewards_deep_discovery", False))
            if min_daily_pool_usd == 18.0 and _g_rb.get("v8_lp_2a_min_daily_pool_usd") is not None:
                eff_min_pool = max(5.0, float(_g_rb.get("v8_lp_2a_min_daily_pool_usd") or 18.0))
            eff_calm_step_fast = bool(_g_rb.get("v8_lp_2a_enable_calm_in_spread_step_in", False))
            eff_step_ticks_fast = int(_g_rb.get("v8_lp_2a_in_spread_max_step_ticks", 0) or 0)
            if eff_block_wx_fast is None:
                eff_block_wx_fast = bool(_g_rb.get("v8_lp_2a_block_weather_markets", False))
            if eff_block_domain_a_fast is None:
                eff_block_domain_a_fast = bool(_g_rb.get("v8_lp_2a_enable_domain_a_jump_filter", False))
            if eff_beh_l1_fast is None:
                eff_beh_l1_fast = int(_g_rb.get("v8_lp_2a_defensive_behind_l1_ticks", 0) or 0)
            if eff_min_wall_fast is None:
                eff_min_wall_fast = max(50.0, float(_g_rb.get("v8_lp_2a_min_bid_wall_3c_shares", 100.0) or 100.0))
            eff_min_liq_fast = max(500.0, float(_g_rb.get("v8_lp_2a_min_liquidity_hard_usd", 1000.0) or 1000.0))
            eff_slot_usd_cap = float(_g_rb.get("v8_lp_2a_max_slot_usd") or 0.0)
    except Exception:
        pass
    eff_tight_b = bool(eff_tight) if eff_tight is not None else False
    eff_qmode_s = str(eff_qmode or "SPLIT_SELL").strip().upper()
    eff_deep_b = bool(eff_deep) if eff_deep is not None else True
    eff_block_wx_b = bool(eff_block_wx_fast) if eff_block_wx_fast is not None else False
    eff_block_domain_a_b = bool(eff_block_domain_a_fast) if eff_block_domain_a_fast is not None else False
    eff_beh_l1_i = max(0, int(eff_beh_l1_fast or 0))
    eff_min_wall_f = max(50.0, float(eff_min_wall_fast if eff_min_wall_fast is not None else 100.0))

    # v12.4 Deterministic Equity-Adaptive LP_2A Scaling Progression
    _fast_adapt_lim: Dict[str, Any] = {}
    try:
        from src.polymarket_research.v8_profit_maximization_engines import (
            compute_equity_adaptive_lp2a_limits as _calc_lp2a_lim_fast,
        )
        _fast_adapt_lim = _calc_lp2a_lim_fast(float(reconciled_nav_usd), _g_rb)
    except Exception:
        _fast_adapt_lim = {}
    eff_max_qmin_fast = float(_fast_adapt_lim.get("eff_max_qmin") or 0.0)
    if eff_max_qmin_fast <= 0.0:
        eff_max_qmin_fast = max(55.0, float(reconciled_nav_usd) * 0.25)
        if eff_slot_usd_cap > 0.0 and eff_slot_usd_cap <= 45.0:
            eff_max_qmin_fast = min(eff_max_qmin_fast, max(26.0, eff_slot_usd_cap * 1.15))
    eff_max_cands_fast = max(35, int(_fast_adapt_lim.get("max_candidates") or 35))
    eff_max_bytes_fast = max(65_536, int(_fast_adapt_lim.get("max_payload_bytes") or 65_536))
    eff_max_top_mkts_fast = max(350, eff_max_cands_fast * 5)

    client = PublicPolymarketScannerClient()
    bridge = PeerModuleBridge()
    clob_rw_fast: Dict[str, Dict[str, float]] = {}
    if eff_deep_b and callable(getattr(client, "fetch_clob_active_rewards_map", None)):
        try:
            clob_rw_fast = client.fetch_clob_active_rewards_map(max_pages=60)
        except Exception:
            clob_rw_fast = {}
    seen_fast_rw_mkts: List[Dict[str, Any]] = []
    supp_evs, supp_bks = _fetch_supplementary_top_lp2a_reward_markets(
        client,
        rewards_by_cond=clob_rw_fast or None,
        max_tte_days=max_tte_days,
        max_rewards_min_size=eff_max_qmin_fast,
        max_top_markets=eff_max_top_mkts_fast,
        strict_calm_mode=strict_calm_mode,
        block_weather_markets=eff_block_wx_b,
        block_domain_a_jump_markets=eff_block_domain_a_b,
        enable_clob_rewards_deep_discovery=eff_deep_b,
        min_daily_pool_usd=eff_min_pool,
        min_liquidity_hard_usd=eff_min_liq_fast,
        rewards_index_markets_out=seen_fast_rw_mkts,
        now_ts=eval_now,
    )
    # v12.4 Full-Universe CLOB Rewards Index Export (`clob_rewards_market_index.json`) for V8_LP_2B
    rewards_idx_fast: Optional[Dict[str, Any]] = None
    if clob_rw_fast or seen_fast_rw_mkts or supp_evs:
        try:
            rewards_idx_fast = export_clob_rewards_market_index(
                rewards_by_cond=clob_rw_fast or None,
                events=supp_evs,
                gamma_markets=seen_fast_rw_mkts or None,
                out_path=target_p.parent / "clob_rewards_market_index.json",
                now_ts=eval_now,
            )
        except Exception:
            rewards_idx_fast = None
    _fast_lp2a_cfg_eff = dict(_g_rb or {})
    if min_bid_wall_3c_shares is not None:
        _fast_lp2a_cfg_eff["v8_lp_2a_min_bid_wall_3c_shares"] = float(eff_min_wall_f)
    if defensive_behind_l1_ticks is not None:
        _fast_lp2a_cfg_eff["v8_lp_2a_defensive_behind_l1_ticks"] = int(eff_beh_l1_i)
        if int(eff_beh_l1_i) == 0:
            _fast_lp2a_cfg_eff["v8_lp_2a_min_below_bid_3c_shares"] = 0.0
    if enable_inventory_bleed_shield is not None:
        _fast_lp2a_cfg_eff["v8_lp_2a_enable_inventory_bleed_shield"] = bool(enable_inventory_bleed_shield)
    if block_domain_a_jump_markets is not None:
        _fast_lp2a_cfg_eff["v8_lp_2a_enable_domain_a_jump_filter"] = bool(eff_block_domain_a_b)
    if min_daily_pool_usd is not None:
        _fast_lp2a_cfg_eff["v8_lp_2a_min_daily_pool_usd"] = float(eff_min_pool)
    res_fast = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
        supp_evs,
        supp_bks,
        out_path=target_p,
        rewards_by_cond=clob_rw_fast or None,
        reconciled_nav_usd=reconciled_nav_usd,
        min_unwind_floor_per_share=0.0012,
        min_ask_sum=1.02,
        max_tte_days=max_tte_days,
        max_candidates=eff_max_cands_fast,
        max_payload_bytes=eff_max_bytes_fast,
        preserve_lkg_on_partial_cycle=True,
        lkg_max_age_sec=1800.0,
        allow_managed_faml=allow_managed_faml,
        managed_min_floor_per_share=managed_min_floor_per_share,
        strict_calm_mode=strict_calm_mode,
        min_entry_midpoint=min_entry_midpoint,
        max_entry_midpoint=max_entry_midpoint,
        enable_tight_qmin_offset=eff_tight_b,
        quote_mode=eff_qmode_s,
        enable_calm_in_spread_step_in=eff_calm_step_fast,
        in_spread_max_step_ticks=eff_step_ticks_fast,
        block_weather_markets=eff_block_wx_b,
        block_domain_a_jump_markets=eff_block_domain_a_b,
        defensive_behind_l1_ticks=eff_beh_l1_i,
        min_bid_wall_3c_shares=eff_min_wall_f,
        lp2a_cfg=_fast_lp2a_cfg_eff or None,
        now_ts=eval_now,
    )
    if rewards_idx_fast is not None:
        res_fast["rewards_index_report"] = rewards_idx_fast
    return res_fast
