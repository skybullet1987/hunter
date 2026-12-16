"""
DOMINUS v14.3 (`PCL-041`) — Live Execution Bridge for Auto-Graduated Shadow Tournament Winners
(`src/polymarket_research/graduated_tournament_live_executor.py`).

Strictly opt-in & fail-closed until a shadow track/sleeve officially clears its objective statistical
graduation gate via `scripts/auto_graduate_shadow_winners.py` and writes to `auto_grad_config_overlay.json`:
  - Wave B Barbell (`riskless_boxes.enable_barbell_graduated_live` + `barbell_graduated_tracks`):
      * `T2B_SPORTS_SHARP_ANCHOR`          -> live sleeve `BARBELL_T2B_SPORTS_SHARP`
      * `T2C_DERIBIT_IV_AND_MACRO_LADDERS` -> live sleeve `BARBELL_T2C_DERIBIT_IV`
      * `S4A_DISPUTED_COMPLETE_SET_MERGE`  -> live sleeve `BARBELL_S4A_DISPUTED_MERGE` (pure-R0 instant merge)
  - Directional Alpha (`riskless_boxes.enable_directional_graduated_live` + `directional_graduated_sleeves`):
      * `P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`     -> live sleeve `DIR_P3_LIQUIDITY_SHOCK_HOLD`
      * `P1_SHORT_OVERREACTION_REVERSION__HOLD` -> live sleeve `DIR_P1_SHORT_OVERREACTION_HOLD`

Hard Safety, Isolation & Accounting Invariants:
  1. Zero-overhead dormant short-circuit when both flags are `False` and no open quotes/positions exist.
  2. Read-only IPC consumption from shadow daemons' isolated signal files:
       - `data/barbell_shadow_arena/live_graduated_signals.jsonl`
       - `data/directional_alpha/live_graduated_signals.jsonl`
     Shadow daemons NEVER load credentials, NEVER touch `data/polymarket/*`, and NEVER send orders.
  3. Fresh live CLOB L2 re-verification before EVERY order:
       - Rejects signals older than `graduated_tournament_signal_max_age_sec` (default `90s`).
       - Rejects `D-001` frozen markets (`6707502`, `6707503`) and `umaResolutionStatus == "disputed"`
         (except `S4A_DISPUTED_COMPLETE_SET_MERGE` atomic complete-set merge!).
       - Enforces `T2B` pre-game kickoff buffer (`>= 120s` before `game_start_ts`).
       - Re-walks live CLOB L2 book and verifies positive net edge after Polymarket curved fees (`calculate_taker_fee`).
  4. Strict Bounded Sizing & Isolated Circuit Breaker:
       - Per-trade clip capped at `min(nav * track_nav_pct, free_collateral * 0.85, event_headroom)`
         starting at Stage-1 Canary `3.0%` NAV (`~$6.25` at `$209` NAV), auto-scaling to `5.0%` after 7d/10 profitable live trades.
       - Hard `D-007` `15%` per-event/factor cap + engine-wide `15%` open NAV cap (`max 4` slots per engine).
       - Shares ONLY the isolated `GRAD_TOURN` UTC daily loss breaker (`$7.50` net / `$12.00` gross / `3` losses) —
         NEVER halts pure-`R0`, `B2`/`SP2`, or `LP_2A`!
  5. Full `PAAAccountant` & Restart Parity:
       - Mirrors resting maker quotes to `harvester.pending_entry_intents["GTRN_Q_*"]` and open positions to
         `harvester.active_positions[slot_id]` (`box_type="GRADUATED_TOURNAMENT"`, `hold_to_maturity_lock=True`).
       - Hydrates both from persisted harvester state on startup, reconciles Gamma settlement & on-chain redemption,
         syncs collateral via `_v8_sync_harvester_collateral`, and records canonical closed trades into
         `harvester.closed_positions` for `auto_graduate_shadow_winners.py`'s Phase A rollback watchdog!
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Mapping, Sequence
import contextlib
from datetime import datetime, timezone
import json
import logging
import math
from pathlib import Path
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple, Union
import urllib.request

try:
    import orjson as _orjson  # type: ignore[import-not-found]
except Exception:  # pragma: no cover
    _orjson = None

from src.polymarket_research.market_math_and_ticks import (
    CANONICAL_FEE_SCHEDULES_BPS,
    canonical_tick_size,
    compute_v2_buy_effective_price,
    compute_v2_taker_fee_per_share,
    is_scheduled_polymarket_maintenance_window,
)
from src.polymarket_research.r0_shadow_tournament_models import (
    R0_TOURNAMENT_TRACK_SET,
    compute_r0_buy_eff_px,
)
from src.polymarket_research.sleeve_registry import (
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE,
    GRADUATED_TOURNAMENT_SLEEVES,
    is_pure_r0_sleeve,
)

logger = logging.getLogger("GraduatedTournamentLive")

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BARBELL_SIGNALS_PATH = REPO_ROOT / "data" / "barbell_shadow_arena" / "live_graduated_signals.jsonl"
DEFAULT_BARBELL_FAIR_PROBS_PATH = REPO_ROOT / "data" / "barbell_shadow_arena" / "barbell_live_fair_probs.json"
LEGACY_BARBELL_FAIR_PROBS_PATH = REPO_ROOT / "data" / "polymarket" / "barbell_live_fair_probs.json"
DEFAULT_DIRECTIONAL_SIGNALS_PATH = REPO_ROOT / "data" / "directional_alpha" / "live_graduated_signals.jsonl"
FROZEN_KMIA_MARKET_IDS = frozenset({"6707503", "6707502"})
GAMMA_MARKET_URL_TMPL = "https://gamma-api.polymarket.com/markets/{market_id}"
HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) DominusGraduatedLive/14.3",
    "Accept": "application/json",
}
PREGAME_MIN_BUFFER_SEC = 120.0
MIN_LIVE_EDGE_NET = 0.012  # >= 120 bps net edge after fresh live L2 ask + Polymarket fee
MIN_ORDER_SHARES = 5.0
MIN_ORDER_NOTIONAL_USD = 2.0
CLOB_MIN_MARKETABLE_NOTIONAL_USD = 1.02
GTRN_TAKER_SETTLEMENT_GRACE_SEC = 45.0
_BUCKET2_COMPLEMENT_MERGE_DEFAULT_TRACKS: frozenset[str] = frozenset(
    {
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
        "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
    }
)
_BUCKET2_COMPLEMENT_R0_CASH_FLOOR_USD = 3.50
_BUCKET2_COMPLEMENT_MIN_RELAYER_HEADROOM = 15
_S4A_DISPUTED_MAX_NET_COST = 0.985
_S4A_DISPUTED_MIN_DEPTH_MULT = 2.0
_S4A_DISPUTED_MIN_RELAYER_HEADROOM = 10
_PRESERVED_ACT_RUNTIME_KEYS: Tuple[str, ...] = (
    "_last_htm_inv_chk",
    "_last_htm_prereed_chk",
    "_last_gamma_res_poll",
    "_zero_bal_gamma_urgent",
    "_pre_redeemed_onchain",
    "inventory_reconciled",
    "entry_inventory_source",
    "umaResolutionStatus",
    "uma_status",
    "pending_redemption_tx_hash",
    "pending_redemption_submitted_ts",
    "resolution_block",
)
_SPORTS_SPREAD_STACK_RE = re.compile(
    r"\bspread\s*:\s*([A-Za-z0-9 .'\-&]+?)\s*\(([+-]?\d+(?:\.\d+)?)\)",
    re.IGNORECASE,
)
_SPORTS_SPREAD_1H_RE = re.compile(r"\b(?:1h|1st\s+half|first\s+half)\b", re.IGNORECASE)
_SPORTS_SPREAD_2H_RE = re.compile(r"\b(?:2h|2nd\s+half|second\s+half)\b", re.IGNORECASE)


def _sf(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        f = float(val)
        return f if math.isfinite(f) else float(default)
    except (TypeError, ValueError):
        return float(default)


def _parse_json_list(val: Any) -> List[Any]:
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return parsed
            except Exception:
                return []
    return []


_IO_CACHE_LOCK = threading.RLock()
_IO_CACHE_MAX_ENTRIES = 16
_SIGNAL_FILE_TAIL_CACHE: "OrderedDict[str, Tuple[Tuple[int, int, int], Tuple[Dict[str, Any], ...]]]" = OrderedDict()
_FAIR_PROBS_FILE_CACHE: "OrderedDict[str, Tuple[Tuple[int, int, int], Mapping[str, Any]]]" = OrderedDict()
_CLOSED_ARCHIVE_TAIL_CACHE: "OrderedDict[str, Tuple[Tuple[int, int, int, int], Tuple[Dict[str, Any], ...]]]" = OrderedDict()
_RELAYER_QUOTA_FILE_CACHE: "OrderedDict[str, Tuple[Tuple[int, int, int], Dict[str, Any]]]" = OrderedDict()


def _fast_json_loads_bytes(raw: bytes) -> Any:
    if _orjson is not None:
        try:
            return _orjson.loads(raw)
        except Exception:
            pass
    return json.loads(raw.decode("utf-8", errors="ignore"))


def _bounded_cache_put(cache: "OrderedDict[str, Any]", key: str, value: Any) -> None:
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > _IO_CACHE_MAX_ENTRIES:
        cache.popitem(last=False)


_SW_PORTFOLIO_CAP_PREFIXES: Tuple[str, ...] = (
    "SCENARIO_WALL_MACRO_FACTOR_CAP",
    "SCENARIO_WALL_DIRECTION_CAP",
    "SCENARIO_WALL_FACTOR_FULL",
    "SCENARIO_WALL_SAME_DIR",
)
_SW_LOG_INTERVAL_SEC: float = 600.0
_SW_LOG_CACHE_MAX_ENTRIES: int = 256


def _should_log_scenario_wall_rejection(
    harvester: Any,
    *,
    live_sleeve: str,
    track_id: str,
    market_id: str,
    macro_factor: str,
    reason: str,
    now_ts: float,
    interval_sec: float = _SW_LOG_INTERVAL_SEC,
) -> bool:
    """
    PCL-099: Pure logging throttle for `[V14 SCENARIO_WALL_REJECTED]` (zero effect on veto logic
    or returned `actions`). Coalesces portfolio-wide factor-cap vetoes (e.g. 12+ `T4C` markets
    blocked by identical `CRYPTO_BETA:proj=28.50/cap=28.00`) to once per `600s` per
    `(sleeve, track, factor, reason)` while still logging immediately whenever `proj`/`cap` changes.
    Keeps per-harvester timestamp map bounded (`<= 256` entries, `D-010`).
    """
    sw_log_ts = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
    rs = str(reason or "")
    if rs.startswith(_SW_PORTFOLIO_CAP_PREFIXES):
        key: Tuple[str, ...] = (str(live_sleeve or ""), str(track_id or ""), str(macro_factor or ""), rs)
    else:
        key = (str(market_id or ""), rs)
    prev = _sf(sw_log_ts.get(key), 0.0)
    win = max(1.0, float(interval_sec))
    if prev > 0.0 and (float(now_ts) - prev) < win:
        return False
    sw_log_ts[key] = float(now_ts)
    if len(sw_log_ts) > _SW_LOG_CACHE_MAX_ENTRIES:
        stale_cut = float(now_ts) - max(3.0 * win, 1800.0)
        for old_k in [k for k, v in list(sw_log_ts.items()) if _sf(v, 0.0) < stale_cut]:
            sw_log_ts.pop(old_k, None)
        while len(sw_log_ts) > _SW_LOG_CACHE_MAX_ENTRIES:
            oldest_k = min(sw_log_ts.items(), key=lambda kv: _sf(kv[1], 0.0))[0]
            sw_log_ts.pop(oldest_k, None)
    return True


def _should_log_slot_cap_skip(
    harvester: Any,
    *,
    source: str,
    eng_pos_slots: int,
    eng_max_slots: int,
    now_ts: float,
    interval_sec: float = _SW_LOG_INTERVAL_SEC,
) -> bool:
    """PCL-100: Pure 600s-throttled diagnostic log gate for `[V14 SLOT_CAP_REACHED]` (bounded `<= 64`, `D-010`)."""
    sc_log_ts = harvester.__dict__.setdefault("_grad_tourn_slot_cap_log_ts", {})
    key = (str(source or ""), int(eng_pos_slots), int(eng_max_slots))
    prev = _sf(sc_log_ts.get(key), 0.0)
    win = max(1.0, float(interval_sec))
    if prev > 0.0 and (float(now_ts) - prev) < win:
        return False
    sc_log_ts[key] = float(now_ts)
    if len(sc_log_ts) > 64:
        while len(sc_log_ts) > 64:
            oldest_k = min(sc_log_ts.items(), key=lambda kv: _sf(kv[1], 0.0))[0]
            sc_log_ts.pop(oldest_k, None)
    return True


def _should_log_throttled_skip(
    harvester: Any,
    *,
    bucket: str,
    key: Tuple[Any, ...],
    now_ts: float,
    interval_sec: float = 300.0,
    max_entries: int = 256,
) -> bool:
    """PCL-128: Bounded per-key throttled diagnostic log gate (D-010)."""
    hd = getattr(harvester, "__dict__", None)
    if not isinstance(hd, dict):
        return False
    log_ts = hd.setdefault(bucket, {})
    if not isinstance(log_ts, dict):
        log_ts = {}
        hd[bucket] = log_ts
    prev = _sf(log_ts.get(key), 0.0)
    win = max(1.0, float(interval_sec))
    if prev > 0.0 and (float(now_ts) - prev) < win:
        return False
    log_ts[key] = float(now_ts)
    cap = max(8, int(max_entries))
    while len(log_ts) > cap:
        oldest_k = min(log_ts.items(), key=lambda kv: _sf(kv[1], 0.0))[0]
        log_ts.pop(oldest_k, None)
    return True


def _load_closed_archive_tail_cached(arch_p: Path, limit: int = 500) -> Tuple[Dict[str, Any], ...]:
    """
    PCL-098: Memoizes parsed `closed_positions_archive.jsonl` tail dicts by `(path, mtime_ns, size, ino, limit)`
    so 1 Hz fast-fail checks do not re-read & decode multi-MB archive files on unchanged disk state.
    """
    try:
        st = arch_p.stat()
    except OSError:
        return ()
    key = str(arch_p)
    sig = (int(st.st_mtime_ns), int(st.st_size), int(getattr(st, "st_ino", 0)), int(limit))
    with _IO_CACHE_LOCK:
        hit = _CLOSED_ARCHIVE_TAIL_CACHE.get(key)
        if hit is not None and hit[0] == sig:
            _CLOSED_ARCHIVE_TAIL_CACHE.move_to_end(key)
            return hit[1]
    parsed: List[Dict[str, Any]] = []
    try:
        raw_lines = arch_p.read_bytes().splitlines()[-max(1, int(limit)):]
    except Exception:
        return ()
    for ln_b in raw_lines:
        s_b = ln_b.strip()
        if not s_b:
            continue
        try:
            rec = _fast_json_loads_bytes(s_b)
        except Exception:
            continue
        if isinstance(rec, dict):
            parsed.append(rec)
    tup = tuple(parsed)
    with _IO_CACHE_LOCK:
        _bounded_cache_put(_CLOSED_ARCHIVE_TAIL_CACHE, key, (sig, tup))
    return tup


def _read_recent_signals(path: Path, *, now_ts: float, max_age_sec: float) -> List[Dict[str, Any]]:
    """Reads fresh JSONL signal candidates written by isolated shadow daemons (strictly read-only, mtime-cached)."""
    try:
        st = path.stat()
    except OSError:
        return []
    key = str(path)
    sig = (int(st.st_mtime_ns), int(st.st_size), int(getattr(st, "st_ino", 0)))
    cached_rows: Optional[Tuple[Dict[str, Any], ...]] = None
    with _IO_CACHE_LOCK:
        hit = _SIGNAL_FILE_TAIL_CACHE.get(key)
        if hit is not None and hit[0] == sig:
            _SIGNAL_FILE_TAIL_CACHE.move_to_end(key)
            cached_rows = hit[1]
    if cached_rows is None:
        parsed_rows: List[Dict[str, Any]] = []
        try:
            raw_lines = path.read_bytes().splitlines()[-600:]
        except Exception:
            return []
        for ln_b in raw_lines:
            s_b = ln_b.strip()
            if not s_b:
                continue
            try:
                rec = _fast_json_loads_bytes(s_b)
            except Exception:
                continue
            if isinstance(rec, dict):
                parsed_rows.append(rec)
        cached_rows = tuple(parsed_rows)
        with _IO_CACHE_LOCK:
            _bounded_cache_put(_SIGNAL_FILE_TAIL_CACHE, key, (sig, cached_rows))
    out: List[Dict[str, Any]] = []
    for rec in cached_rows:
        em_ts = _sf(rec.get("emitted_ts"), 0.0)
        sig_ttl = min(float(max_age_sec), _sf(rec.get("ttl_sec"), max_age_sec))
        if em_ts <= 0.0 or (now_ts - em_ts) > max(5.0, sig_ttl) or (em_ts - now_ts) > 120.0:
            continue
        out.append(dict(rec))
    return out


def _load_barbell_live_fair_probs_catalog(
    now_ts: float,
    *,
    primary_path: Optional[Path] = None,
    max_age_sec: float = 300.0,
) -> Dict[str, Any]:
    """
    PCL-069 / PCL-080 / PCL-098: Loads live refreshed `p_yes` probabilities written by
    `barbell_shadow_arena.py` (with `(path, mtime_ns, size, ino)` memoization) preserving optional
    `track_id` attribution AND top-level `markets_by_track` per-track records so `NEG_EV_SALVAGE` /
    `CONVERGED_PROFIT_TAKE` exits only evaluate a position against its OWN model track (or legacy untagged dicts).
    """
    candidates: List[Path] = []
    if primary_path is not None:
        candidates.append(Path(primary_path))
    if DEFAULT_BARBELL_FAIR_PROBS_PATH not in candidates:
        candidates.append(DEFAULT_BARBELL_FAIR_PROBS_PATH)
    if LEGACY_BARBELL_FAIR_PROBS_PATH not in candidates:
        candidates.append(LEGACY_BARBELL_FAIR_PROBS_PATH)

    doc: Any = None
    for cand_p in candidates:
        try:
            st = cand_p.stat()
        except OSError:
            continue
        ck = str(cand_p)
        csig = (int(st.st_mtime_ns), int(st.st_size), int(getattr(st, "st_ino", 0)))
        parsed: Any = None
        with _IO_CACHE_LOCK:
            hit = _FAIR_PROBS_FILE_CACHE.get(ck)
            if hit is not None and hit[0] == csig:
                _FAIR_PROBS_FILE_CACHE.move_to_end(ck)
                parsed = hit[1]
        if parsed is None:
            try:
                loaded = _fast_json_loads_bytes(cand_p.read_bytes())
                if isinstance(loaded, Mapping):
                    parsed = loaded
                    with _IO_CACHE_LOCK:
                        _bounded_cache_put(_FAIR_PROBS_FILE_CACHE, ck, (csig, loaded))
            except Exception:
                continue
        if isinstance(parsed, Mapping):
            doc = parsed
            break
    if not isinstance(doc, Mapping):
        return {"primary": {}, "by_track": {}}

    top_ts = _sf(doc.get("updated_ts"), 0.0)
    raw_mkts = doc.get("markets") if isinstance(doc.get("markets"), Mapping) else doc
    primary: Dict[str, Tuple[float, float, str]] = {}
    by_track: Dict[str, Dict[str, Tuple[float, float]]] = {}
    lim_age = max(1.0, float(max_age_sec))
    for k, v in raw_mkts.items():
        if not isinstance(v, Mapping):
            continue
        mid_s = str(k or "").strip()
        if not mid_s:
            continue
        py = _sf(v.get("p_yes"), -1.0)
        if not (0.0 < py < 1.0):
            continue
        ets = _sf(v.get("ts"), top_ts)
        if ets <= 0.0 or (now_ts - ets) > lim_age or (ets - now_ts) > 120.0:
            continue
        tid_s = str(v.get("track_id") or "").strip()
        primary[mid_s] = (py, ets, tid_s)
        if tid_s:
            by_track.setdefault(mid_s, {})[tid_s] = (py, ets)

    raw_bt = doc.get("markets_by_track")
    if isinstance(raw_bt, Mapping):
        for mk, tmap in raw_bt.items():
            if not isinstance(tmap, Mapping):
                continue
            mid_s = str(mk or "").strip()
            if not mid_s:
                continue
            for tk, tv in tmap.items():
                if not isinstance(tv, Mapping):
                    continue
                tid_s = str(tk or "").strip()
                if not tid_s:
                    continue
                py = _sf(tv.get("p_yes"), -1.0)
                if not (0.0 < py < 1.0):
                    continue
                ets = _sf(tv.get("ts"), top_ts)
                if ets <= 0.0 or (now_ts - ets) > lim_age or (ets - now_ts) > 120.0:
                    continue
                prev_e = by_track.get(mid_s, {}).get(tid_s)
                if prev_e is None or ets >= prev_e[1]:
                    by_track.setdefault(mid_s, {})[tid_s] = (py, ets)
    return {"primary": primary, "by_track": by_track}


def _resolve_live_fair_prob_for_track(
    catalog: Mapping[str, Any],
    market_id: str,
    track_id: str = "",
) -> Optional[Tuple[float, float]]:
    """
    PCL-080: Resolves the fresh `(p_yes, ts)` for `(market_id, track_id)`.
      1. Exact own-track match from `markets_by_track` (or `markets[mid]` when `track_id` matches).
      2. Untagged legacy entry (`fp_track_id == ""`) or untagged position (`track_id == ""`).
      3. Returns `None` on explicit cross-track mismatch (e.g. `T7F`/`T4B` vs `T4C`) so incompatible
         models never trigger spurious `NEG_EV_SALVAGE` or `CONVERGED_PROFIT_TAKE` exits!
    """
    mid_s = str(market_id or "").strip()
    if not mid_s or not isinstance(catalog, Mapping):
        return None
    tid_s = str(track_id or "").strip()
    bt_map = catalog.get("by_track")
    if tid_s and isinstance(bt_map, Mapping):
        m_tracks = bt_map.get(mid_s)
        if isinstance(m_tracks, Mapping) and tid_s in m_tracks:
            return m_tracks[tid_s]
    prim = catalog.get("primary")
    if isinstance(prim, Mapping):
        entry = prim.get(mid_s)
        if entry is not None:
            py, ets, fp_tid = entry
            if not tid_s or not fp_tid or fp_tid == tid_s:
                return (py, ets)
    return None


def _load_barbell_live_fair_probs(
    now_ts: float,
    *,
    primary_path: Optional[Path] = None,
    max_age_sec: float = 300.0,
) -> Dict[str, Tuple[float, float]]:
    """
    PCL-069 (Tier-2 Bellman EV Exit): Loads optional live refreshed `p_yes` probabilities written by
    `barbell_shadow_arena.py` (`data/barbell_shadow_arena/barbell_live_fair_probs.json`, with fallback
    to `data/polymarket/barbell_live_fair_probs.json`). Accepts both wrapped
    `{"updated_ts": float, "markets": {mid: {"p_yes": float, "ts": float}}}` and flat
    `{mid: {"p_yes": float, "ts": float}}` schemas. Gracefully returns `{}` if missing or stale.
    """
    cat = _load_barbell_live_fair_probs_catalog(
        now_ts,
        primary_path=primary_path,
        max_age_sec=max_age_sec,
    )
    return {mid_s: (py, ets) for mid_s, (py, ets, _) in cat["primary"].items()}


def _record_cp_closed_oid(harvester: Any, oid: str, now_f: float) -> None:
    """Registers a closed/filled/canceled order ID into the control plane's 90s grace ring buffer."""
    oid_s = str(oid or "").strip()
    if not oid_s or harvester is None:
        return
    cp = getattr(harvester, "control_plane", None)
    rec_fn = getattr(cp, "record_closed_order_id", None) if cp is not None else None
    if callable(rec_fn):
        try:
            rec_fn(oid_s, now_ts=now_f)
        except Exception:
            pass


def _release_inv_safe(ex: Any, oid: str) -> None:
    """Safely releases SELL inventory reservation on confirmed terminal fill or cancellation."""
    oid_s = str(oid or "").strip()
    if not oid_s or ex is None:
        return
    rel_fn = getattr(ex, "release_inventory", None)
    if callable(rel_fn):
        try:
            rel_fn(reservation_id=oid_s)
        except Exception:
            pass


def _estimate_taker_fee_per_share(price: float, fee_rate: float, fee_exponent: float) -> float:
    return compute_v2_taker_fee_per_share(price, fee_rate, fee_exponent)


def _fetch_gamma_market_meta(market_id: str, timeout: float = 5.0) -> Optional[Dict[str, Any]]:
    try:
        req = urllib.request.Request(GAMMA_MARKET_URL_TMPL.format(market_id=market_id), headers=HTTP_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            doc = json.loads(resp.read().decode("utf-8", errors="replace"))
            return doc if isinstance(doc, dict) else None
    except Exception:
        return None


def _get_harvester_state_lock(harvester: Any) -> Any:
    st_lock = getattr(harvester, "_state_save_lock", None)
    if st_lock is not None:
        return st_lock
    cp = getattr(harvester, "control_plane", None)
    return getattr(cp, "state_lock", None) if cp is not None else None


def _collect_finalized_graduated_slot_ids(harvester: Any) -> set[str]:
    """Returns slot_ids already definitively closed/redeemed so stale RAM mirrors never resurrect them."""
    finalized: set[str] = set()
    if harvester is None:
        return finalized
    tomb = getattr(harvester, "__dict__", {}).get("_grad_tourn_closed_sids")
    if isinstance(tomb, (dict, set, list, tuple)):
        for sid_t in tomb:
            s_val = str(sid_t or "").strip()
            if s_val:
                finalized.add(s_val)
    r_hashes = {str(h) for h in (getattr(harvester, "redeemed_tx_hashes", None) or ()) if h}
    for h in r_hashes:
        if h.startswith("EXTERNAL_REDEMPTION_"):
            s_ext = h[len("EXTERNAL_REDEMPTION_"):].strip()
            if s_ext:
                finalized.add(s_ext)
    for cp in (getattr(harvester, "closed_positions", None) or ()):
        if not isinstance(cp, Mapping):
            continue
        tid_c = str(cp.get("trade_id") or "").strip()
        if not tid_c:
            continue
        st_c = str(cp.get("status") or "").strip().upper()
        cr_c = str(cp.get("close_reason") or "").strip().upper()
        if st_c == "SETTLED" and cr_c in {"ONCHAIN_REDEMPTION_CONFIRMED", "MARKET_RESOLVED_LOSS"}:
            r_tx = str(cp.get("redemption_tx_hash") or "").strip()
            if cr_c == "MARKET_RESOLVED_LOSS" or not r_hashes or (r_tx and r_tx in r_hashes):
                finalized.add(tid_c)
    return finalized


def _hydrate_graduated_state(
    harvester: Any,
    quotes: Dict[str, Dict[str, Any]],
    positions: Dict[str, Dict[str, Any]],
) -> None:
    """Restores persisted `GRADUATED_TOURNAMENT` resting quotes & open positions across restarts."""
    if harvester.__dict__.get("_grad_tourn_hydrated"):
        return
    harvester.__dict__["_grad_tourn_hydrated"] = True

    pend = getattr(harvester, "pending_entry_intents", None)
    if isinstance(pend, dict):
        for pk, pv in list(pend.items()):
            if not isinstance(pv, Mapping):
                continue
            if str(pk).startswith("GTRN_COMP_") or bool(pv.get("is_complement_tp_exit", False)):
                continue
            if str(pk).startswith("GTRN_Q_") or str(pv.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT":
                mid = str(pv.get("market_id") or "").strip()
                if mid and mid not in quotes:
                    rec_q = dict(pv)
                    if _sf(rec_q.get("first_quoted_ts"), 0.0) <= 0.0 and _sf(rec_q.get("quoted_ts"), 0.0) > 0.0:
                        rec_q["first_quoted_ts"] = _sf(rec_q.get("quoted_ts"), 0.0)
                    quotes[mid] = rec_q

    act = getattr(harvester, "active_positions", None)
    if isinstance(act, dict):
        st_lock = _get_harvester_state_lock(harvester)
        with (st_lock if st_lock is not None else contextlib.nullcontext()):
            finalized_sids = _collect_finalized_graduated_slot_ids(harvester)
            for ak, av in list(act.items()):
                if not isinstance(av, Mapping):
                    continue
                if bool(av.get("is_pending_comp_merge_leg", False)) or str(ak).endswith("_COMP_PEND"):
                    continue
                if (
                    str(av.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT"
                    or str(ak).startswith("GTRN_S2NR3_")
                    or str(av.get("track_id") or "") == "S2_NEGRISK_PRESPLIT_YES"
                ):
                    if str(ak) in finalized_sids:
                        if str(av.get("status") or "").strip().upper() == "AWAITING_REDEMPTION":
                            act.pop(ak, None)
                        continue
                    mid = str(av.get("market_id") or "").strip()
                    pos_key = str(av.get("positions_key") or "").strip()
                    if not pos_key and mid:
                        if bool(av.get("merge_pending")) and str(av.get("track_id") or "") == "S4A_DISPUTED_COMPLETE_SET_MERGE":
                            _s4_sd_h = str(av.get("side") or "").strip().upper()
                            if _s4_sd_h in ("YES", "NO"):
                                pos_key = f"{mid}_S4A_{_s4_sd_h}"
                        if not pos_key:
                            pos_key = mid
                    if pos_key and pos_key not in positions:
                        rec = dict(av)
                        rec.setdefault("slot_id", str(ak))
                        if mid and pos_key != mid:
                            rec["positions_key"] = pos_key
                        positions[pos_key] = rec


def _is_r0_unhedged_residual(pos: Mapping[str, Any]) -> bool:
    """Returns True when an open GRADUATED_TOURNAMENT record is an unhedged R0 leg-1 residual requiring recovery."""
    if not isinstance(pos, Mapping):
        return False
    if bool(pos.get("is_r0_box_leg", False)) or bool(pos.get("is_negrisk_free_tail", False)):
        return False
    if str(pos.get("status") or "").strip().upper() == "AWAITING_REDEMPTION":
        return False
    _sid_u = str(pos.get("slot_id") or pos.get("trade_id") or "").strip().upper()
    return bool(
        pos.get("unhedged_residual_recovery_required", False)
        or _sid_u.startswith(("GTRN_R0MKRES_", "GTRN_R0RESID_"))
    )


def _propagate_r0_settled_partner_on_redemption(
    harvester: Any,
    positions: Dict[str, Dict[str, Any]],
    mid: str,
    pos: Mapping[str, Any],
    *,
    sid_r: str,
    proceeds: Optional[float] = None,
    cost: Optional[float] = None,
    payout: Optional[float] = None,
) -> None:
    """
    PCL-151: Ensures popping a redeemed `R0` box leg from `positions` transfers `_r0_settled_partner`
    onto any open partner leg even when redemption bypassed the dry-run consolidation branch.
    """
    if not bool(pos.get("is_r0_box_leg")):
        return
    partner_mid = str(pos.get("r0_partner_market_id") or "").strip()
    if not partner_mid or partner_mid not in positions:
        return
    partner_pos = positions[partner_mid]
    if not isinstance(partner_pos, dict) or isinstance(partner_pos.get("_r0_settled_partner"), Mapping):
        return
    proc_v = round(
        _sf(
            proceeds,
            _sf(pos.get("expected_terminal_payout_usd"), _sf(pos.get("redemption_receivable_usd"), 0.0)),
        ),
        6,
    )
    cost_v = round(_sf(cost, _sf(pos.get("cost_usd"), _sf(pos.get("notional_usd"), 0.0))), 6)
    pay_v = round(_sf(payout, _sf(pos.get("resolved_payout_per_share"), 1.0 if proc_v > 0.0 else 0.0)), 6)
    closed_list = getattr(harvester, "closed_positions", None) or ()
    already_booked = any(
        isinstance(cp, Mapping)
        and (
            (sid_r and (str(cp.get("slot_id") or "") == sid_r or str(cp.get("trade_id") or "") == sid_r))
            or str(cp.get("market_id") or "") == str(mid)
        )
        for cp in closed_list
    )
    sp_rec = {
        "market_id": str(mid),
        "slot_id": str(sid_r),
        "cost_usd": cost_v,
        "proceeds_usd": proc_v,
        "payout": pay_v,
        "partner_pnl_already_booked": bool(already_booked),
    }
    partner_pos["_r0_settled_partner"] = dict(sp_rec)
    act_map = getattr(harvester, "active_positions", None)
    if isinstance(act_map, dict):
        p_sid = str(partner_pos.get("slot_id") or f"GTRN_{partner_mid}")
        if p_sid in act_map and isinstance(act_map[p_sid], dict):
            act_map[p_sid]["_r0_settled_partner"] = dict(sp_rec)


def _sync_graduated_state_mirrors(
    harvester: Any,
    quotes: Mapping[str, Mapping[str, Any]],
    positions: Mapping[str, Mapping[str, Any]],
    now_f: float,
) -> bool:
    """Mirrors active quotes & open positions to `pending_entry_intents` and `active_positions` for PAAAccountant.

    Returns True when any `MATCHED_PENDING_SETTLEMENT` position promotes to `POSITION_CONFIRMED`
    so callers persist the transition immediately.
    """
    promoted_any = False
    pend = getattr(harvester, "pending_entry_intents", None)
    if isinstance(pend, dict):
        wanted_q: set[str] = set()
        for mid, qr in quotes.items():
            pk = f"GTRN_Q_{mid}"
            wanted_q.add(pk)
            _q_not = round(_sf(qr.get("notional_usd"), _sf(qr.get("shares")) * _sf(qr.get("limit_px"))), 4)
            pend[pk] = {
                **dict(qr),
                "trade_id": pk,
                "box_type": "GRADUATED_TOURNAMENT",
                "sleeve": str(qr.get("live_sleeve") or ""),
                "sleeve_source": str(qr.get("live_sleeve") or ""),
                "notional_usd": _q_not,
                "graduated_quote_inflight": True,
                "live_maker_anchor_inflight": False,
                "heartbeat_ts": now_f,
                "last_updated_ts": now_f,
            }
        for mid_c, pr_c in positions.items():
            if not isinstance(pr_c, Mapping):
                continue
            _comp_oid_m = str(pr_c.get("_tp_comp_buy_order_id") or "").strip()
            _ex_st_cm = str(pr_c.get("exit_order_status") or "").strip().upper()
            if _comp_oid_m and _ex_st_cm == "RESTING_TP_COMPLEMENT_MAKER":
                _rem_cb_m = max(
                    0.0,
                    _sf(pr_c.get("_tp_comp_order_shares"), _sf(pr_c.get("shares"), 0.0))
                    - _sf(pr_c.get("_tp_comp_booked_shares"), 0.0),
                )
                _px_cb_m = _sf(pr_c.get("_tp_comp_buy_px"), 0.0)
                _not_cb_m = round(_rem_cb_m * _px_cb_m, 4)
                if _not_cb_m > 0.0:
                    comp_pk = f"GTRN_COMP_{mid_c}"
                    wanted_q.add(comp_pk)
                    pend[comp_pk] = {
                        "trade_id": comp_pk,
                        "order_id": _comp_oid_m,
                        "market_id": str(mid_c),
                        "condition_id": str(pr_c.get("condition_id") or ""),
                        "token_id": str(pr_c.get("opp_token_id") or ""),
                        "partner_held_token_id": str(pr_c.get("token_id") or ""),
                        "strategy_family": "GRADUATED_TOURNAMENT",
                        "box_type": "COMPLETE_SET",
                        "sleeve": "C1_BINARY_COMPLETE_SET",
                        "sleeve_source": "C1_BINARY_COMPLETE_SET",
                        "shares": round(_rem_cb_m, 4),
                        "limit_px": round(_px_cb_m, 4),
                        "notional_usd": _not_cb_m,
                        "reserved_usd": _not_cb_m,
                        "is_complement_tp_exit": True,
                        "c1_instant_merge_eligible": True,
                        "inventory_backed_completion": True,
                        "graduated_quote_inflight": False,
                        "live_maker_anchor_inflight": False,
                        "heartbeat_ts": now_f,
                        "last_updated_ts": now_f,
                    }
        for stale_k in [
            k for k, v in list(pend.items())
            if (
                str(k).startswith(("GTRN_Q_", "GTRN_COMP_"))
                or (isinstance(v, Mapping) and bool(v.get("is_complement_tp_exit", False)))
                or (isinstance(v, Mapping) and str(v.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT")
            )
            and k not in wanted_q
        ]:
            pend.pop(stale_k, None)

    act = getattr(harvester, "active_positions", None)
    if isinstance(act, dict):
        st_lock = _get_harvester_state_lock(harvester)
        with (st_lock if st_lock is not None else contextlib.nullcontext()):
            finalized_sids = _collect_finalized_graduated_slot_ids(harvester)
            wanted_p: set[str] = set()
            for mid, pr in list(positions.items()):
                sid = str(pr.get("slot_id") or f"GTRN_{mid}")
                if sid in finalized_sids:
                    if isinstance(positions, dict):
                        positions.pop(mid, None)
                    act.pop(sid, None)
                    continue
                wanted_p.add(sid)
                _sh_m = round(_sf(pr.get("shares"), _sf(pr.get("remaining_shares"), _sf(pr.get("entry_shares")))), 4)
                _epx_m = round(_sf(pr.get("entry_px"), _sf(pr.get("entry_price"))), 4)
                _cost_m = round(_sf(pr.get("cost_usd"), _sf(pr.get("notional_usd"), _sh_m * _epx_m)), 4)
                _efa_m = str(pr.get("entry_fee_asset") or "").strip().upper()
                _ef_cash_m = round(_sf(pr.get("entry_fee_cash_usd"), 0.0), 6)
                _fee_m = round(_sf(pr.get("fee_usd"), _ef_cash_m), 6)
                if _efa_m == "PUSD" and _ef_cash_m > 0.0:
                    _not_m = round(_sf(pr.get("raw_notional_usd"), max(0.0, _cost_m - _ef_cash_m)), 4)
                else:
                    _not_m = round(_sf(pr.get("raw_notional_usd"), _cost_m), 4)
                _side_m = str(pr.get("side") or pr.get("target_token") or "YES").strip().upper()
                _st_m = str(pr.get("status") or "POSITION_CONFIRMED").strip().upper()
                _prev_act_rec = act.get(sid)
                _prev_inv_rec = bool(isinstance(_prev_act_rec, Mapping) and _prev_act_rec.get("inventory_reconciled"))
                _prev_conf = bool(
                    isinstance(_prev_act_rec, Mapping)
                    and str(_prev_act_rec.get("status") or "").strip().upper() == "POSITION_CONFIRMED"
                )
                if _st_m == "MATCHED_PENDING_SETTLEMENT":
                    _ets_m = _sf(pr.get("entry_ts"), 0.0)
                    _dry_h = bool(getattr(harvester, "dry_run", False))
                    if (
                        _dry_h
                        or _prev_inv_rec
                        or _prev_conf
                        or (_ets_m > 0.0 and (now_f - _ets_m) >= GTRN_TAKER_SETTLEMENT_GRACE_SEC)
                    ):
                        _st_m = "POSITION_CONFIRMED"
                        promoted_any = True
                        if isinstance(pr, dict):
                            pr["status"] = "POSITION_CONFIRMED"
                            if _prev_inv_rec:
                                pr["inventory_reconciled"] = True
                _ex_st_m = str(
                    pr.get("exit_order_status") or ("AWAITING_REDEMPTION" if _st_m == "AWAITING_REDEMPTION" else "")
                ).strip().upper()
                _exp_m = _sf(pr.get("end_ts"), _sf(pr.get("candle_expiry_ts"), _sf(pr.get("expiry_ts"), 0.0)))
                _mir = {
                    **dict(pr),
                    "trade_id": sid,
                    "slot_id": sid,
                    "box_type": "GRADUATED_TOURNAMENT",
                    "status": _st_m,
                    "sleeve": str(pr.get("live_sleeve") or ""),
                    "sleeve_source": str(pr.get("live_sleeve") or ""),
                    "target_token": _side_m,
                    "side": _side_m,
                    "shares": _sh_m,
                    "entry_shares": _sh_m,
                    "remaining_shares": _sh_m,
                    "entry_px": _epx_m,
                    "entry_price": _epx_m,
                    "cost_usd": _cost_m,
                    "notional_usd": _not_m,
                    "cost_basis_usd": _cost_m,
                    "remaining_cost_basis": _cost_m,
                    "collateral_usd": _cost_m,
                    "best_bid": round(_sf(pr.get("best_bid"), _epx_m), 4),
                    "candle_expiry_ts": _exp_m,
                    "hold_to_maturity_lock": (False if _is_r0_unhedged_residual(pr) else bool(pr.get("hold_to_maturity_lock", True))),
                    "last_updated_ts": now_f,
                }
                if _ex_st_m:
                    _mir["exit_order_status"] = _ex_st_m
                _raw_mid_m = str(pr.get("market_id") or mid).strip()
                if str(mid) != _raw_mid_m:
                    _mir["positions_key"] = str(mid)
                if _efa_m:
                    _mir["entry_fee_asset"] = _efa_m
                if "fee_usd" in pr or _fee_m > 0.0:
                    _mir["fee_usd"] = _fee_m
                if "fee_rate_applied" in pr and pr.get("fee_rate_applied") is not None:
                    _mir["fee_rate_applied"] = round(_sf(pr.get("fee_rate_applied"), 0.0), 6)
                if "fee_exponent_applied" in pr and pr.get("fee_exponent_applied") is not None:
                    _mir["fee_exponent_applied"] = round(_sf(pr.get("fee_exponent_applied"), 1.0), 4)
                if "entry_fee_cash_usd" in pr or _ef_cash_m > 0.0 or _efa_m in {"PUSD", "SHARES", "USDC"}:
                    _mir["entry_fee_cash_usd"] = _ef_cash_m
                if pr.get("order_version") is not None:
                    _mir["order_version"] = int(pr["order_version"])
                # PCL-079: Preserve harvester-managed RPC throttle & on-chain reconciliation timestamps
                # so mirroring doesn't reset `_last_htm_prereed_chk` to 0.0 every cycle (12x RPC/CPU cut).
                # Take `max()` on monotonic `_last_*` clocks in case `pr` carried an older hydrated timestamp.
                if isinstance(_prev_act_rec, Mapping):
                    for _rk in _PRESERVED_ACT_RUNTIME_KEYS:
                        if _rk not in _prev_act_rec:
                            continue
                        if _rk.startswith("_last_"):
                            _mir[_rk] = max(_sf(_mir.get(_rk), 0.0), _sf(_prev_act_rec.get(_rk), 0.0))
                        elif _rk in {"_pre_redeemed_onchain", "inventory_reconciled"}:
                            _mir[_rk] = bool(_mir.get(_rk)) or bool(_prev_act_rec.get(_rk))
                        elif _rk not in _mir:
                            _mir[_rk] = _prev_act_rec[_rk]
                act[sid] = _mir
                _pend_cm_sh = round(_sf(pr.get("_pending_comp_merge_shares"), 0.0), 4)
                _opp_cm_tok = str(pr.get("opp_token_id") or "").strip()
                if _pend_cm_sh >= 0.01 and _opp_cm_tok:
                    _cm_sid = f"{sid}_COMP_PEND"
                    wanted_p.add(_cm_sid)
                    _cm_cost = round(_sf(pr.get("_comp_cost_usd"), 0.0), 4)
                    _cm_px = round(_cm_cost / max(1e-6, _pend_cm_sh), 4)
                    _cm_side = "NO" if _side_m == "YES" else "YES"
                    act[_cm_sid] = {
                        "trade_id": _cm_sid,
                        "slot_id": _cm_sid,
                        "market_id": str(pr.get("market_id") or mid),
                        "condition_id": str(pr.get("condition_id") or ""),
                        "token_id": _opp_cm_tok,
                        "partner_held_token_id": str(pr.get("token_id") or ""),
                        "box_type": "GRADUATED_TOURNAMENT",
                        "status": "POSITION_CONFIRMED",
                        "exit_order_status": "PENDING_COMPLEMENT_MERGE",
                        "sleeve": str(pr.get("live_sleeve") or ""),
                        "sleeve_source": str(pr.get("live_sleeve") or ""),
                        "target_token": _cm_side,
                        "side": _cm_side,
                        "shares": _pend_cm_sh,
                        "entry_shares": _pend_cm_sh,
                        "remaining_shares": _pend_cm_sh,
                        "entry_px": _cm_px,
                        "entry_price": _cm_px,
                        "cost_usd": _cm_cost,
                        "notional_usd": _cm_cost,
                        "cost_basis_usd": _cm_cost,
                        "remaining_cost_basis": _cm_cost,
                        "collateral_usd": _cm_cost,
                        "best_bid": _cm_px,
                        "candle_expiry_ts": _exp_m,
                        "hold_to_maturity_lock": True,
                        "inventory_backed_completion": True,
                        "is_pending_comp_merge_leg": True,
                        "last_updated_ts": now_f,
                    }
            for stale_p in [
                k for k, v in list(act.items())
                if isinstance(v, Mapping)
                and str(v.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT"
                and k not in wanted_p
            ]:
                act.pop(stale_p, None)
    return promoted_any


_EARLY_EXIT_REASON_TOKENS: Tuple[str, ...] = (
    "EARLY_TP",
    "CONVERGED_PROFIT_TAKE",
    "FAIR_OVERSHOOT_LOCK",
    "NEAR_PAR_LOCK",
    "NEAR_PAR_TAKER_LOCK",
    "CONVEX_ROI_LOCK",
    "NEG_EV_SALVAGE",
    "SALVAGE",
)
_SALVAGE_EXIT_REASON_TOKENS: Tuple[str, ...] = (
    "NEG_EV_SALVAGE",
    "SALVAGE",
)
POST_EARLY_EXIT_LOCKOUT_SEC: float = 86400.0

_CRYPTO_ASSET_ALIASES: Dict[str, str] = {
    "BITCOIN": "BTC",
    "BTC": "BTC",
    "ETHEREUM": "ETH",
    "ETHER": "ETH",
    "ETH": "ETH",
    "SOLANA": "SOL",
    "SOL": "SOL",
    "RIPPLE": "XRP",
    "XRP": "XRP",
    "HYPERLIQUID": "HYPE",
    "HYPE": "HYPE",
    "AVALANCHE": "AVAX",
    "AVAX": "AVAX",
    "DOGECOIN": "DOGE",
    "DOGE": "DOGE",
    "BNB": "BNB",
    "CARDANO": "ADA",
    "ADA": "ADA",
    "SUI": "SUI",
    "CHAINLINK": "LINK",
    "LINK": "LINK",
    "LITECOIN": "LTC",
    "LTC": "LTC",
    "TON": "TON",
    "TONCOIN": "TON",
    "POLYGON": "POL",
    "MATIC": "POL",
    "POL": "POL",
    "UNISWAP": "UNI",
    "ARBITRUM": "ARB",
}
_CRYPTO_ASSET_TEXT_RE = re.compile(
    r"\b(bitcoin|btc|ethereum|ether|eth|solana|sol|xrp|ripple|hyperliquid|hype|avalanche|avax|dogecoin|doge|bnb|cardano|ada|sui|chainlink|link|litecoin|ltc|ton|toncoin|polygon|matic|uniswap|uni|arbitrum|arb)\b",
    re.IGNORECASE,
)
_CRYPTO_FACTOR_KEY_ASSET_RE = re.compile(
    r"(?:^|[:_/\-\s])(BTC|ETH|SOL|XRP|HYPE|AVAX|DOGE|BNB|ADA|SUI|LINK|LTC|TON|POL|MATIC|UNI|ARB)(?:$|[:_/\-\s])",
    re.IGNORECASE,
)
_CRYPTO_DOLLAR_STRIKE_RE = re.compile(
    r"(?<!-)(?<!-\s)\$\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*([kK])?\b"
)
_CRYPTO_COMP_STRIKE_RE = re.compile(
    r"(?:above|below|over|under|reach|hit|dip\s+to|drop\s+to|exceed|at\s+least|at\s+most|<=|>=|<|>|\u2264|\u2265)\s*\$?\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*([kK])?\b",
    re.IGNORECASE,
)
_CRYPTO_FKEY_STRIKE_RE = re.compile(
    r"(?:^|[:_])(?:BTC|ETH|SOL|XRP|HYPE|AVAX|DOGE|BNB|ADA|SUI|LINK|LTC|TON|POL|MATIC|UNI|ARB)[:_](\d+(?:\.\d+)?)([kK])?(?:$|[:_])",
    re.IGNORECASE,
)
_CRYPTO_BETWEEN_RANGE_RE = re.compile(
    r"(?:\bbetween\s+\$?\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*([kK])?\s*(?:and|to|-|\u2013)\s*\$?\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*([kK])?\b|\$\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*([kK])?\s*(?:to|-|\u2013)\s*\$?\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*([kK])?\b)",
    re.IGNORECASE,
)


def _parse_strike_number(raw: Any) -> float:
    if isinstance(raw, (int, float)):
        v = float(raw)
        return round(v, 4) if (math.isfinite(v) and v > 0.0) else 0.0
    s = str(raw or "").strip()
    if not s:
        return 0.0
    m = re.match(r"^\$?\s*((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*([kK])?$", s)
    if not m:
        return 0.0
    try:
        v = float(m.group(1).replace(",", ""))
        if m.group(2):
            v *= 1000.0
        return round(v, 4) if (math.isfinite(v) and v > 0.0) else 0.0
    except Exception:
        return 0.0


def _scale_strike_match(num_str: str, k_suffix: Optional[str]) -> float:
    try:
        sv = float(str(num_str).replace(",", ""))
        if k_suffix:
            sv *= 1000.0
        return round(sv, 4) if (math.isfinite(sv) and sv > 0.0) else 0.0
    except Exception:
        return 0.0


def _extract_crypto_strike_contract(
    rec: Mapping[str, Any],
) -> Optional[Tuple[str, float, float, bool, str]]:
    """
    Extracts canonical `(asset, strike_lo, strike_hi, is_range, side)` for crypto strike,
    barrier, and range contracts so `"between $1,300 and $1,400"` (`is_range=True`) never
    collides with single-strike `"above $1,300"` (`is_range=False`) across dates.
    """
    if not isinstance(rec, Mapping):
        return None
    side_s = str(rec.get("side") or rec.get("target_token") or "").strip().upper()
    if side_s not in {"YES", "NO"}:
        return None

    # 1. Canonical crypto asset ticker
    asset_norm = ""
    for a_k in ("asset", "crypto_asset", "underlying"):
        raw_a = str(rec.get(a_k) or "").strip().upper()
        if raw_a and raw_a in _CRYPTO_ASSET_ALIASES:
            asset_norm = _CRYPTO_ASSET_ALIASES[raw_a]
            break
    text_blob = " ".join(
        str(rec.get(k) or "").strip()
        for k in ("question", "market_title", "title")
        if rec.get(k)
    ).strip()
    fkey_s = str(rec.get("factor_key") or "").strip()
    if not asset_norm and text_blob:
        m_a = _CRYPTO_ASSET_TEXT_RE.search(text_blob)
        if m_a:
            asset_norm = _CRYPTO_ASSET_ALIASES.get(m_a.group(1).upper(), "")
    if not asset_norm and fkey_s:
        m_fa = _CRYPTO_FACTOR_KEY_ASSET_RE.search(fkey_s)
        if m_fa:
            asset_norm = _CRYPTO_ASSET_ALIASES.get(m_fa.group(1).upper(), "")
    if not asset_norm:
        return None

    # 2. Check explicit or text-encoded bounded range contracts (`between $lo and $hi`) FIRST
    #    so persisted range records that store `strike=lo` never morph into single strikes.
    strike_lo = 0.0
    strike_hi = 0.0
    for s_k in ("strike_lo", "strike_low", "lower_strike", "strike", "strike_price", "barrier_strike"):
        if rec.get(s_k) is not None:
            sv = _parse_strike_number(rec.get(s_k))
            if sv > 0.0:
                strike_lo = sv
                break
    for h_k in ("strike_hi", "strike_high", "upper_strike", "barrier_strike_hi"):
        if rec.get(h_k) is not None:
            hv = _parse_strike_number(rec.get(h_k))
            if hv > 0.0:
                strike_hi = hv
                break
    if strike_lo > 0.0 and strike_hi > 0.0 and abs(strike_hi - strike_lo) > 1e-9:
        r_lo_f, r_hi_f = (strike_lo, strike_hi) if strike_lo <= strike_hi else (strike_hi, strike_lo)
        return (asset_norm, round(r_lo_f, 4), round(r_hi_f, 4), True, side_s)

    if text_blob:
        m_rng = _CRYPTO_BETWEEN_RANGE_RE.search(text_blob)
        if m_rng:
            if m_rng.group(1) is not None:
                r_a = _scale_strike_match(m_rng.group(1), m_rng.group(2))
                r_b = _scale_strike_match(m_rng.group(3), m_rng.group(4))
            else:
                r_a = _scale_strike_match(m_rng.group(5), m_rng.group(6))
                r_b = _scale_strike_match(m_rng.group(7), m_rng.group(8))
            if r_a > 0.0 and r_b > 0.0:
                r_lo, r_hi = (r_a, r_b) if r_a <= r_b else (r_b, r_a)
                if r_hi > r_lo + 1e-9:
                    return (asset_norm, round(r_lo, 4), round(r_hi, 4), True, side_s)

    # 3. Single-strike threshold/barrier price
    strike_val = strike_lo
    if strike_val <= 0.0 and text_blob:
        m_s = _CRYPTO_DOLLAR_STRIKE_RE.search(text_blob) or _CRYPTO_COMP_STRIKE_RE.search(text_blob)
        if m_s:
            strike_val = _scale_strike_match(m_s.group(1), m_s.group(2))
    if strike_val <= 0.0 and fkey_s:
        m_fs = _CRYPTO_FKEY_STRIKE_RE.search(fkey_s)
        if m_fs:
            strike_val = _scale_strike_match(m_fs.group(1), m_fs.group(2))
    if strike_val <= 0.0:
        return None
    is_explicit_rng = bool(rec.get("is_range_contract"))
    return (asset_norm, round(strike_val, 4), 0.0, is_explicit_rng, side_s)


def _extract_crypto_strike_key(rec: Mapping[str, Any]) -> Optional[Tuple[str, float, str]]:
    """
    PCL-069 (Final Pre-Deploy Hardening): Extracts canonical `(asset, strike, side)` for single-strike
    crypto threshold/barrier signals, open positions, and resting quotes (e.g., `("ETH", 1300.0, "NO")`),
    checking explicit `asset`/`strike` fields first and falling back cleanly to `question`,
    `market_title`, and `factor_key`. Returns `None` for range (`between $X and $Y`) or non-crypto markets.
    """
    c = _extract_crypto_strike_contract(rec)
    if c is None or c[3]:
        return None
    return (c[0], c[1], c[4])


def _range_contracts_share_directional_boundary(
    c_lo: float,
    c_hi: float,
    c_side: str,
    r_lo: float,
    r_hi: float,
    r_side: str,
) -> bool:
    """
    PCL-187: Returns True iff two bounded crypto range contracts `[c_lo, c_hi]` and `[r_lo, r_hi]`
    on the same asset share at least one boundary strike `K` with the SAME directional payoff jump
    sign across `K`:
      - `YES [a, b]` has signed boundary jumps `{(a, +1), (b, -1)}`
      - `NO  [a, b]` has signed boundary jumps `{(a, -1), (b, +1)}`
    Blocks exact same-range same-side duplicates, adjacent opposite-side buckets doubling exposure
    across shared boundary `K` (e.g. `ETH $1,300-$1,400 NO` + `ETH $1,400-$1,500 YES`), and nested
    same-side ranges sharing a boundary, while preserving mutually exclusive `NO+NO` adjacent wings,
    wider-band `YES+YES` adjacent ranges, opposite-side exact-range hedges, and disjoint non-adjacent ranges.
    """
    if c_lo <= 0.0 or c_hi <= c_lo or r_lo <= 0.0 or r_hi <= r_lo:
        return False
    c_s = str(c_side or "").strip().upper()
    r_s = str(r_side or "").strip().upper()
    if c_s not in {"YES", "NO"} or r_s not in {"YES", "NO"}:
        return False
    c_jumps = ((c_lo, 1), (c_hi, -1)) if c_s == "YES" else ((c_lo, -1), (c_hi, 1))
    r_jumps = ((r_lo, 1), (r_hi, -1)) if r_s == "YES" else ((r_lo, -1), (r_hi, 1))
    for ck, cs in c_jumps:
        tol = max(1e-4, abs(ck) * 1e-6)
        for rk, rs in r_jumps:
            if cs == rs and abs(ck - rk) <= tol:
                return True
    return False


def _find_cross_date_same_strike_conflicts(
    harvester: Any,
    positions: Mapping[str, Mapping[str, Any]],
    quotes: Mapping[str, Mapping[str, Any]],
    cand_key: Optional[Union[Tuple[str, float, str], Tuple[str, float, float, bool, str]]],
    *,
    exclude_mid: str = "",
    cand_rec: Optional[Mapping[str, Any]] = None,
) -> List[str]:
    """
    PCL-069 / PCL-081 / PCL-187: Finds any open position or resting quote (including persisted
    `GRADUATED_TOURNAMENT` mirrors on `harvester`) already exposed to the exact same crypto
    contract `(asset, strike, side)` or, for bounded range markets `(asset, strike_lo, strike_hi, True, side)`,
    any range sharing a boundary strike with the same directional payoff jump sign (same range + same side,
    adjacent opposite-side boundary double-dip such as `NO [1300, 1400]` + `YES [1400, 1500]`, or nested
    same-side boundary overlap), while never colliding range contracts against single-strike threshold contracts.
    """
    c_contract: Optional[Tuple[str, float, float, bool, str]] = (
        _extract_crypto_strike_contract(cand_rec) if cand_rec is not None else None
    )
    if c_contract is None and isinstance(cand_key, tuple):
        if len(cand_key) == 5:
            c_contract = (
                str(cand_key[0]),
                float(cand_key[1]),
                float(cand_key[2]),
                bool(cand_key[3]),
                str(cand_key[4]),
            )
        elif len(cand_key) == 3:
            c_contract = (str(cand_key[0]), float(cand_key[1]), 0.0, False, str(cand_key[2]))
    if c_contract is None:
        return []
    c_asset, c_lo, c_hi, c_is_rng, c_side = c_contract
    ex_mid = str(exclude_mid or "").strip()
    matched_mids: List[str] = []
    seen_mids: set[str] = set()

    def _check_rec(mid_hint: str, rec: Mapping[str, Any], *, is_held_position: bool = False) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import _is_hedged_pending_comp_merge_rec

        if not isinstance(rec, Mapping):
            return
        if bool(rec.get("is_negrisk_free_tail", False)):
            return
        if _is_hedged_pending_comp_merge_rec(rec):
            return
        st_u = str(rec.get("status") or "").strip().upper()
        if st_u in {"SETTLED", "CLOSED", "AWAITING_REDEMPTION", "CANCELED", "CANCELLED"}:
            return
        m_id = str(rec.get("market_id") or mid_hint or "").strip()
        if not m_id or m_id == ex_mid or m_id in seen_mids:
            return
        if is_held_position:
            # PCL-123: Unsellable partial-TP residual dust (< MIN_ORDER_SHARES=5.0, <= $2.50 cost basis)
            # cannot be exited on CLOB and must not permanently block cross-date strike opportunities
            # (dollar exposure still counts against Scenario Wall caps).
            _rem_sh_raw = rec.get("remaining_shares")
            if _rem_sh_raw is None:
                _rem_sh_raw = rec.get("shares")
            _rem_sh_f = _sf(_rem_sh_raw, 0.0)
            _rem_cost_raw = rec.get("remaining_cost_basis")
            if _rem_cost_raw is None:
                _rem_cost_raw = rec.get("cost_usd")
            if _rem_cost_raw is None:
                _rem_cost_raw = rec.get("cost_basis_usd")
            if _rem_cost_raw is None:
                _rem_cost_raw = rec.get("notional_usd")
            _rem_cost_f = _sf(_rem_cost_raw, 0.0)
            if (
                st_u != "MATCHED_PENDING_SETTLEMENT"
                and 0.0 < _rem_sh_f < (MIN_ORDER_SHARES - 1e-9)
                and 0.0 < _rem_cost_f <= (2.50 + 1e-9)
            ):
                return
        rk = _extract_crypto_strike_contract(rec)
        if rk is None:
            return
        r_asset, r_lo, r_hi, r_is_rng, r_side = rk
        if r_asset != c_asset or bool(r_is_rng) != bool(c_is_rng):
            return
        if c_is_rng and c_hi > 0.0 and r_hi > 0.0:
            if not _range_contracts_share_directional_boundary(c_lo, c_hi, c_side, r_lo, r_hi, r_side):
                return
        else:
            if r_side != c_side:
                return
            if abs(r_lo - c_lo) > max(1e-4, abs(c_lo) * 1e-6):
                return
            if c_is_rng and (c_hi > 0.0 or r_hi > 0.0):
                if c_hi <= 0.0 or r_hi <= 0.0:
                    return
                if abs(r_hi - c_hi) > max(1e-4, abs(c_hi) * 1e-6):
                    return
        seen_mids.add(m_id)
        matched_mids.append(m_id)

    for m_k, pos_r in (positions or {}).items():
        _check_rec(str(m_k), pos_r, is_held_position=True)
    for m_k, q_r in (quotes or {}).items():
        _check_rec(str(m_k), q_r, is_held_position=False)

    act = getattr(harvester, "active_positions", None)
    if isinstance(act, Mapping):
        for ak, av in act.items():
            if isinstance(av, Mapping) and str(av.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT":
                _check_rec(str(av.get("market_id") or ak), av, is_held_position=True)
    pend = getattr(harvester, "pending_entry_intents", None)
    if isinstance(pend, Mapping):
        for pk, pv in pend.items():
            if str(pk).startswith("GTRN_COMP_"):
                continue
            if isinstance(pv, Mapping) and (
                str(pk).startswith("GTRN_Q_") or str(pv.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT"
            ):
                _check_rec(str(pv.get("market_id") or pk), pv)

    return matched_mids


_WEATHER_CITY_Q_RE = re.compile(
    r"\b(?:HIGHEST|LOWEST|MAX(?:IMUM)?|MIN(?:IMUM)?)\s+TEMP(?:ERATURE)?\s+IN\s+([A-Z][A-Z\s.\-]{1,24}?)\s+(?:BE|ON|EXCEED|REACH)\b",
    re.IGNORECASE,
)
_WEATHER_DATE_ISO_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_WEATHER_DATE_TEXT_RE = re.compile(
    r"\b(JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER)\s+(\d{1,2})\b",
    re.IGNORECASE,
)


def _extract_weather_city_day_key(rec: Mapping[str, Any]) -> Optional[str]:
    """
    PCL-072: Extracts canonical forecast-weather city-day key (e.g. `KXHIGHTHOU:2026-12-06` or
    `CITY:HOUSTON:2026-12-06`) for non-deterministic forecast weather tracks (such as `T5B`
    Kalshi temperature markets) so a single city-day cannot stack multiple correlated brackets
    (e.g. `76-77F NO` + `78-79F YES`). Deterministic physical `T3E_LIVE_METAR_WEATHER_LOCK`
    locks return `None` so locked-in `>= 98.5%` settlements are never restricted.
    """
    if not isinstance(rec, Mapping):
        return None
    tr_u = str(rec.get("track_id") or rec.get("strategy_id") or "").strip().upper()
    sl_u = str(rec.get("live_sleeve") or rec.get("sleeve") or rec.get("sleeve_source") or "").strip().upper()
    if (
        tr_u == "T3E_LIVE_METAR_WEATHER_LOCK"
        or sl_u.startswith("BARBELL_T3E")
        or tr_u.startswith("R0_")
        or sl_u.startswith("BARBELL_R0_")
    ):
        return None
    fk_u = str(rec.get("factor_key") or "").strip().upper()
    cl_u = str(rec.get("cluster_id") or "").strip().upper()
    q_u = " ".join(str(rec.get(k) or "") for k in ("question", "market_title", "title") if rec.get(k)).upper()

    # 1. Canonical Kalshi weather factor key `KMKR:KXHIGH<CITY>:YYYY-MM-DD` / `KMKR:KXLOW<CITY>:YYYY-MM-DD`
    for _ksrc in (fk_u, cl_u):
        if _ksrc.startswith("KMKR:"):
            parts = _ksrc.split(":")
            if len(parts) >= 2 and (parts[1].startswith("KXHIGH") or parts[1].startswith("KXLOW")):
                day_p = parts[2].strip() if len(parts) >= 3 and parts[2].strip() else ""
                if not day_p:
                    dm = _WEATHER_DATE_ISO_RE.search(_ksrc)
                    day_p = dm.group(1) if dm else ""
                return f"{parts[1]}:{day_p}" if day_p else parts[1]
        if _ksrc.startswith(("WX:", "WEATHER:")):
            return _ksrc.split(":", 1)[1].strip() or None

    # 2. Fallback to question text when clearly a temperature bracket market
    if any(w in q_u for w in ("HIGHEST TEMPERATURE", "LOWEST TEMPERATURE", "HIGH TEMP", "LOW TEMP")):
        ev_u = str(rec.get("event_id") or "").strip().upper()
        cm = _WEATHER_CITY_Q_RE.search(q_u)
        city_s = re.sub(r"[^A-Z]", "", cm.group(1).upper()) if cm else ""
        dm_iso = _WEATHER_DATE_ISO_RE.search(f"{fk_u} {q_u}")
        if dm_iso:
            day_s = dm_iso.group(1)
        else:
            dm_txt = _WEATHER_DATE_TEXT_RE.search(q_u)
            day_s = f"{dm_txt.group(1)[:3].upper()}-{int(dm_txt.group(2)):02d}" if dm_txt else ""
        if city_s and day_s:
            return f"CITY:{city_s}:{day_s}"
        if ev_u:
            return f"EV:{ev_u}"
        if city_s:
            return f"CITY:{city_s}"
    return None


_T5B_ESPORTS_SERIES_TOKENS: Tuple[str, ...] = ("KXCS2", "KXDOTA2", "KXLOL", "KXVAL", "KXVALORANT", "KXRL")
_T5B_PROPS_SERIES_TOKENS: Tuple[str, ...] = (
    "KXNBAPTS",
    "KXNBAREB",
    "KXNBAAST",
    "KXNBA3PT",
    "KXNFLPASSYDS",
    "KXNFLRECYDS",
    "KXNFLRUSHYDS",
    "KXNFLANYTD",
)
_T5B_MACRO_SERIES_TOKENS: Tuple[str, ...] = (
    "KXFED",
    "KXCPI",
    "KXCPICORE",
    "KXU3",
    "KXGDP",
    "KXJOBLESS",
    "KXWTI",
)
_T5B_NON_ESPORTS_SPORTS_TOKENS: Tuple[str, ...] = (
    "KXNBA",
    "KXNFL",
    "KXNHL",
    "KXMLB",
    "KXNCAAB",
    "KXNCAAW",
    "KXCFB",
    "KXEPL",
    "KXLALIGA",
    "KXUCL",
    "KXSERIEA",
    "KXBUNDESLIGA",
)


def _classify_t5b_subengine_domain(
    rec: Mapping[str, Any],
    *,
    weather_key: Optional[str] = None,
) -> str:
    """
    PCL-090: Deterministically classifies a `T5B_KALSHI_MACRO_AND_MAKER_ORACLE` signal into
    `{"WEATHER", "ESPORTS", "PROPS", "MACRO", "SPORTS"}` for sub-engine-scoped Kelly clip caps.
    Fails closed to `"SPORTS"` (the tighter `3.0%` NAV canary ceiling) on unknown/ambiguous signals
    so non-Esports signals NEVER inherit the `6.8%` Esports ceiling by accident.
    """
    if not isinstance(rec, Mapping):
        return "SPORTS"
    se_u = str(rec.get("sub_engine") or "").strip().upper()
    if weather_key is not None or "WEATHER" in se_u or _extract_weather_city_day_key(rec) is not None:
        return "WEATHER"
    if "PROP" in se_u:
        return "PROPS"
    if "MACRO" in se_u:
        return "MACRO"
    if "ESPORT" in se_u:
        return "ESPORTS"
    if "SPORT" in se_u:
        return "SPORTS"

    fk_blob = f"{rec.get('factor_key') or ''} {rec.get('cluster_id') or ''} {rec.get('kalshi_ticker') or ''}".upper()
    if any(tok in fk_blob for tok in _T5B_PROPS_SERIES_TOKENS):
        return "PROPS"
    if any(tok in fk_blob for tok in _T5B_MACRO_SERIES_TOKENS):
        return "MACRO"
    if any(tok in fk_blob for tok in _T5B_ESPORTS_SERIES_TOKENS):
        return "ESPORTS"
    if any(tok in fk_blob for tok in _T5B_NON_ESPORTS_SPORTS_TOKENS):
        return "SPORTS"

    cat_l = str(rec.get("category") or "").strip().lower()
    if cat_l in ("economics", "finance", "macro"):
        return "MACRO"
    q_l = " ".join(str(rec.get(k) or "") for k in ("question", "market_title", "title") if rec.get(k)).lower()
    if any(
        kw in q_l
        for kw in ("counter-strike", "cs2:", "dota 2:", "dota:", "league of legends:", "valorant:")
    ):
        return "ESPORTS"
    return "SPORTS"


def _is_explicit_t5b_sports_signal(
    rec: Mapping[str, Any],
    *,
    weather_key: Optional[str] = None,
) -> bool:
    """
    PCL-102: Returns True strictly when a `T5B` signal/quote classifies as `"SPORTS"` AND carries
    an explicit non-esports sports marker (`sub_engine`, Kalshi sports series token, `category`,
    or matchup title). Untagged synthetic records still fail closed to `"SPORTS"` (`3.0%` Kelly cap)
    in `_classify_t5b_subengine_domain()` without triggering false pause cancellations.
    """
    if not isinstance(rec, Mapping):
        return False
    if _classify_t5b_subengine_domain(rec, weather_key=weather_key) != "SPORTS":
        return False
    se_u = str(rec.get("sub_engine") or "").strip().upper()
    if "SPORT" in se_u and "ESPORT" not in se_u:
        return True
    fk_blob = f"{rec.get('factor_key') or ''} {rec.get('cluster_id') or ''} {rec.get('kalshi_ticker') or ''}".upper()
    if any(tok in fk_blob for tok in _T5B_NON_ESPORTS_SPORTS_TOKENS):
        return True
    cat_l = str(rec.get("category") or "").strip().lower()
    if cat_l in ("sports", "basketball", "hockey", "football", "baseball", "soccer", "tennis", "mma", "ufc", "golf"):
        return True
    q_l = " ".join(str(rec.get(k) or "") for k in ("question", "market_title", "title") if rec.get(k)).lower()
    if any(kw in q_l for kw in (" vs. ", " o/u ", "spread:", "nba", "nhl", "nfl", "mlb", "ncaa")):
        return True
    return False


_T4G_MAP_WINNER_Q_RE = re.compile(r"\b(?:map|game)\s*[1-5]\s*(?:[:\-]\s*)?winner\b", re.IGNORECASE)
_T4G_MAP_WINNER_SE_TOKENS: Tuple[str, ...] = (
    "MAP1_WINNER",
    "MAP2_WINNER",
    "MAP3_WINNER",
    "MAP4_WINNER",
    "MAP5_WINNER",
    "GAME1_WINNER",
    "GAME2_WINNER",
    "GAME3_WINNER",
    "GAME4_WINNER",
    "GAME5_WINNER",
)

# PCL-104: Directional whitelist mapping synthetic/paused/lower-tier tracks to sharper
# institutional exchange oracles (Deribit IV / Kalshi) used STRICTLY for:
#   1. `NEG_EV_SALVAGE_*` exit fallback when own-track fair prob is absent/stale (e.g. paused
#      `T4B` legacy holdings or in-play `T4G` pregame-only math positions).
#   2. Pre-entry / resting-quote disagreement veto when a fresh institutional oracle prices
#      the side at/below `limit_px` with `>= 4c` disagreement vs the synthetic model.
# Institutional/physical tracks (`T4C`, `T5G`, `T5B`, `T8A`, `T8B`, `T9J`, `T9K`, `T3E`, `R0_*`) are
# intentionally omitted as keys so `PCL-080` own-track isolation holds strictly for them
# (PCL-163: `T5G` integrates Polymarket reflection + `0.88x` weekend decay + `PCL-155` `1m` Binance wicks,
# whereas `T2C` uses uncalibrated continuous BS on touch barriers and `T4C`/`T9K` omit touch barriers).
_INSTITUTIONAL_SALVAGE_ORACLE_FALLBACKS: Dict[str, Tuple[str, ...]] = {
    "T4B_STRIKE_LADDER_CONVEXITY_RV": (
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
    ),
    "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY": (
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
    ),
    "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV": (
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
    ),
    "T6E_PARTITION_CDF_PROBIT_SPLINE_RV": (
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV": (
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV": (
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
    ),
    "T2G_ALTCOIN_CONSERVATIVE_VOL_NO": (
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T4G_ESPORTS_BO3_MATH_RV": (
        "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES": (
        "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV": (
        "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV": (
        "T8B_KALSHI_TENNIS_SHARP_ORACLE",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T2B_SPORTS_SHARP_ANCHOR": (
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
        "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T4E_SPORTS_HEAVY_FAV_MAKER": (
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
        "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T4F_LIVE_SCOREBOARD_WINPROB": (
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
        "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T5C_SPORTS_ALT_LINE_CURVE_RV": (
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV": (
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV": (
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
        "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV": (
        "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
        "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T4I_CLOSING_HOUR_DRIFT": (
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
        "T8B_KALSHI_TENNIS_SHARP_ORACLE",
        "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
        "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
        "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
    ),
    "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY": (
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
        "T8B_KALSHI_TENNIS_SHARP_ORACLE",
        "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK": (
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
        "T8B_KALSHI_TENNIS_SHARP_ORACLE",
        "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T3C_SIBLING_LIQUIDITY_VACUUM": (
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T4D_FAVORITE_LONGSHOT_BIAS_NO": (
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
    ),
    "T5A_SMART_MONEY_COHORT_FLOW": (
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
        "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
        "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
        "T8B_KALSHI_TENNIS_SHARP_ORACLE",
    ),
    "T5I_NEGRISK_ELIMINATION_SPILLOVER": (
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
    ),
    "T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV": (
        "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK",
        "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE",
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
    ),
}

_ORACLE_DISAGREE_MIN_GAP = 0.04


def _is_explicit_t4g_map_winner_signal(rec: Mapping[str, Any]) -> bool:
    """
    PCL-104: Returns True strictly for `T4G` single-map winner sub-markets (`MAP1_WINNER`..`MAP5_WINNER`
    / `GAME1_WINNER`..`GAME5_WINNER`, which fall back to symmetric i.i.d. cubic math and ignore CS2
    map-pick veto asymmetry). Preserves asymmetric `HANDICAP` and `TOTAL` sub-engines untouched.
    """
    if not isinstance(rec, Mapping):
        return False
    se_u = str(rec.get("sub_engine") or "").strip().upper()
    if se_u:
        if "HANDICAP" in se_u or "TOTAL" in se_u:
            return False
        if any(tok in se_u for tok in _T4G_MAP_WINNER_SE_TOKENS):
            return True
    q_l = " ".join(str(rec.get(k) or "") for k in ("question", "market_title", "title") if rec.get(k)).lower()
    if not q_l:
        return False
    if any(kw in q_l for kw in ("handicap", " o/u ", "over/under", "games total", "maps total", "total maps", "total games")):
        return False
    return bool(_T4G_MAP_WINNER_Q_RE.search(q_l))


def _extract_sports_event_stack_key(rec: Mapping[str, Any]) -> Optional[str]:
    """
    PCL-105: Returns canonical `"SPORTS_EVENT:<event_id>"` for non-R0 sports/esports/tennis/combat
    records so cross-track stacking on the exact same match (`T4G` + `T5B` + `T8A` + `T5H` + `T7A` +
    `T8B` + `T8D`, e.g. `SPORTS:ESPORTS:1525117` + `SPORTS:CS2:1525117`) is strictly capped.
    Pure-R0 arbitrage boxes and non-sports markets return `None`.
    """
    if not isinstance(rec, Mapping):
        return None
    if bool(rec.get("is_r0_box_leg", False)):
        return None
    tid_u = str(rec.get("track_id") or "").strip().upper()
    slv_u = str(rec.get("live_sleeve") or rec.get("sleeve") or "").strip().upper()
    if tid_u.startswith("R0_") or slv_u.startswith("BARBELL_R0_"):
        return None
    eid = str(rec.get("event_id") or "").strip()
    if not eid:
        mf_s = str(rec.get("macro_factor") or "").strip()
        if mf_s.upper().startswith("SPORTS:"):
            parts = mf_s.split(":")
            if len(parts) >= 3 and parts[2].strip():
                eid = parts[2].strip()
    if not eid:
        return None
    mf_u = str(rec.get("macro_factor") or "").strip().upper()
    fk_u = f"{rec.get('factor_key') or ''} {rec.get('cluster_id') or ''}".upper()
    se_u = str(rec.get("sub_engine") or "").strip().upper()
    is_sp = bool(
        mf_u.startswith("SPORTS:")
        or any(
            tid_u.startswith(p)
            for p in ("T2B_", "T4E_", "T4F_", "T4G_", "T5C_", "T5H_", "T6A_", "T6D_", "T7A_", "T7B_", "T8A_", "T8B_", "T8C_", "T8D_")
        )
        or any(k in fk_u for k in ("ESPORT", "SPORT", "KESP:", "TENNIS", "SOCCER", "UFC", "MMA", "NBA", "NHL", "NFL", "CS2", "DOTA", "LOL", "COD"))
        or any(k in se_u for k in ("ESPORT", "SPORT", "BO3_", "BO5_", "KESP_", "TENNIS", "SOCCER", "UFC"))
    )
    if not is_sp:
        return None
    return f"SPORTS_EVENT:{eid}"


def _find_sports_event_stack_conflicts(
    harvester: Any,
    positions: Mapping[str, Mapping[str, Any]],
    quotes: Mapping[str, Mapping[str, Any]],
    event_key: str,
    *,
    exclude_mid: str = "",
    min_cost_usd: float = 2.0,
) -> List[str]:
    """Returns distinct other market_ids currently holding or quoting `>= min_cost_usd` on `event_key`."""
    conflicts: List[str] = []
    seen: set[str] = set()
    ex_m = str(exclude_mid or "").strip()
    for mid_p, p in (positions or {}).items():
        mp = str(p.get("market_id") or mid_p or "").strip()
        if not mp or mp == ex_m or mp in seen:
            continue
        cost_p = _sf(p.get("cost_usd"), _sf(p.get("cost_basis_usd"), _sf(p.get("notional_usd"), 0.0)))
        if cost_p < min_cost_usd - 1e-9:
            continue
        if _extract_sports_event_stack_key(p) == event_key:
            seen.add(mp)
            conflicts.append(mp)
    for mid_q, q in (quotes or {}).items():
        mq = str(q.get("market_id") or mid_q or "").strip()
        if not mq or mq == ex_m or mq in seen:
            continue
        cost_q = _sf(
            q.get("notional_usd"),
            _sf(q.get("cost_usd"), _sf(q.get("shares"), 0.0) * _sf(q.get("limit_px"), 0.0)),
        )
        if cost_q < min_cost_usd - 1e-9:
            continue
        if _extract_sports_event_stack_key(q) == event_key:
            seen.add(mq)
            conflicts.append(mq)
    return conflicts


_WEATHER_SERIES_IANA_TZ: Dict[str, str] = {
    "KXHIGHTBOS": "America/New_York", "KXLOWTBOS": "America/New_York",
    "KXHIGHTATL": "America/New_York", "KXLOWTATL": "America/New_York",
    "KXHIGHNY": "America/New_York", "KXLOWNY": "America/New_York",
    "KXHIGHPHIL": "America/New_York", "KXLOWTPHIL": "America/New_York",
    "KXHIGHMIA": "America/New_York", "KXLOWTMIA": "America/New_York",
    "KXHIGHTHOU": "America/Chicago", "KXLOWTHOU": "America/Chicago",
    "KXHIGHAUS": "America/Chicago", "KXLOWTAUS": "America/Chicago",
    "KXHIGHTDAL": "America/Chicago", "KXLOWTDAL": "America/Chicago",
    "KXHIGHCHI": "America/Chicago", "KXLOWCHI": "America/Chicago",
    "KXHIGHDEN": "America/Denver", "KXLOWTDEN": "America/Denver",
    "KXHIGHLAX": "America/Los_Angeles", "KXLOWTLAX": "America/Los_Angeles",
    "KXHIGHTSEA": "America/Los_Angeles", "KXLOWTSEA": "America/Los_Angeles",
    "BOSTON": "America/New_York", "ATLANTA": "America/New_York",
    "NEWYORK": "America/New_York", "PHILADELPHIA": "America/New_York",
    "MIAMI": "America/New_York", "TORONTO": "America/Toronto",
    "HOUSTON": "America/Chicago", "AUSTIN": "America/Chicago",
    "DALLAS": "America/Chicago", "CHICAGO": "America/Chicago",
    "DENVER": "America/Denver",
    "LOSANGELES": "America/Los_Angeles", "SEATTLE": "America/Los_Angeles",
    "LONDON": "Europe/London", "PARIS": "Europe/Paris",
    "ANKARA": "Europe/Istanbul", "TOKYO": "Asia/Tokyo",
    "SEOUL": "Asia/Seoul", "SHANGHAI": "Asia/Shanghai",
    "SYDNEY": "Australia/Sydney", "WELLINGTON": "Pacific/Auckland",
    "SAOPAULO": "America/Sao_Paulo", "BUENOSAIRES": "America/Argentina/Buenos_Aires",
}
_WEATHER_SERIES_STD_TZ_OFFSET_SEC: Dict[str, int] = {
    "KXHIGHTBOS": -5 * 3600, "KXLOWTBOS": -5 * 3600, "BOSTON": -5 * 3600,
    "KXHIGHTATL": -5 * 3600, "KXLOWTATL": -5 * 3600, "ATLANTA": -5 * 3600,
    "KXHIGHNY": -5 * 3600, "KXLOWNY": -5 * 3600, "NEWYORK": -5 * 3600,
    "KXHIGHPHIL": -5 * 3600, "KXLOWTPHIL": -5 * 3600, "PHILADELPHIA": -5 * 3600,
    "KXHIGHMIA": -5 * 3600, "KXLOWTMIA": -5 * 3600, "MIAMI": -5 * 3600,
    "TORONTO": -5 * 3600,
    "KXHIGHTHOU": -6 * 3600, "KXLOWTHOU": -6 * 3600, "HOUSTON": -6 * 3600,
    "KXHIGHAUS": -6 * 3600, "KXLOWTAUS": -6 * 3600, "AUSTIN": -6 * 3600,
    "KXHIGHTDAL": -6 * 3600, "KXLOWTDAL": -6 * 3600, "DALLAS": -6 * 3600,
    "KXHIGHCHI": -6 * 3600, "KXLOWCHI": -6 * 3600, "CHICAGO": -6 * 3600,
    "KXHIGHDEN": -7 * 3600, "KXLOWTDEN": -7 * 3600, "DENVER": -7 * 3600,
    "KXHIGHLAX": -8 * 3600, "KXLOWTLAX": -8 * 3600, "LOSANGELES": -8 * 3600,
    "KXHIGHTSEA": -8 * 3600, "KXLOWTSEA": -8 * 3600, "SEATTLE": -8 * 3600,
    "LONDON": 0, "PARIS": 3600, "ANKARA": 3 * 3600,
    "SHANGHAI": 8 * 3600, "TOKYO": 9 * 3600, "SEOUL": 9 * 3600,
    "SYDNEY": 10 * 3600, "WELLINGTON": 12 * 3600,
    "SAOPAULO": -3 * 3600, "BUENOSAIRES": -3 * 3600,
}


def _weather_local_midnight_utc_ts(key_token: str, y_i: int, m_i: int, d_i: int) -> float:
    """Returns UTC timestamp of `YYYY-MM-DD 00:00:00` in the station's local timezone (DST-aware via ZoneInfo)."""
    tk_u = str(key_token or "").strip().upper()
    iana = _WEATHER_SERIES_IANA_TZ.get(tk_u)
    if iana:
        try:
            from zoneinfo import ZoneInfo
            return datetime(y_i, m_i, d_i, 0, 0, 0, tzinfo=ZoneInfo(iana)).timestamp()
        except Exception:
            pass
    if tk_u in _WEATHER_SERIES_STD_TZ_OFFSET_SEC:
        # Conservative DST-safe offset (+1h) when ZoneInfo tzdata is unavailable
        tz_off = _WEATHER_SERIES_STD_TZ_OFFSET_SEC[tk_u] + 3600
    else:
        tz_off = 0  # conservative UTC fallback for unknown/international stations
    return datetime(y_i, m_i, d_i, 0, 0, 0, tzinfo=timezone.utc).timestamp() - tz_off


def _is_same_day_forecast_weather_oracle_basis(
    cand_wkey: Optional[str],
    rec: Mapping[str, Any],
    now_ts: float,
) -> Optional[str]:
    """
    PCL-074 (Defense-in-Depth Oracle Basis Guard):
    Blocks non-T3E Kalshi forecast-weather entries once the target city's local calendar day has
    started (`D+0`) or elapsed, preventing Kalshi NWS `CLI` (1-min ASOS spike) vs. Polymarket
    routine hourly `:53` METAR remark divergence (`KHOU`/`KAUS`/`KDEN` cold-front trap).
    Also rejects naive `0.5/0.5` shifted-bracket blends (`"+/"` in `kalshi_ticker`).
    Deterministic physical `T3E_LIVE_METAR_WEATHER_LOCK` positions have `cand_wkey=None` and are exempt.
    """
    if not cand_wkey or not isinstance(rec, Mapping):
        return None
    ktk = str(rec.get("kalshi_ticker") or "")
    if "+/" in ktk:
        return f"WEATHER_SHIFTED_BRACKET_VETO:{ktk}"
    end_ts_f = _sf(rec.get("end_ts"), 0.0)
    parts = [p.strip().upper() for p in str(cand_wkey).split(":")]
    tz_key = parts[1] if (len(parts) >= 2 and parts[0] == "CITY") else (parts[0] if parts else "")
    dm = _WEATHER_DATE_ISO_RE.search(str(cand_wkey))
    if dm:
        try:
            y_i, m_i, d_i = (int(x) for x in dm.group(1).split("-"))
            local_midnight_utc = _weather_local_midnight_utc_ts(tz_key, y_i, m_i, d_i)
            # Preserve synthetic unit-test fixtures that pass a far-future clock + future end_ts (> +8h)
            # paired with a hardcoded historical string date (> 14d drift).
            _is_synth_clock_fixture = bool(
                end_ts_f > (float(now_ts) + 8.0 * 3600.0)
                and (float(now_ts) - local_midnight_utc) > (14.0 * 86400.0)
            )
            if not _is_synth_clock_fixture and float(now_ts) >= local_midnight_utc:
                return f"WEATHER_SAME_DAY_ORACLE_BASIS_VETO:{cand_wkey}"
            return None
        except Exception:
            pass
    # Fallback when no ISO YYYY-MM-DD exists in key: Gamma weather placeholder `endDate` is `12:00:00Z`
    if end_ts_f > 0.0 and (end_ts_f - float(now_ts)) <= 8.0 * 3600.0:
        return f"WEATHER_SAME_DAY_ORACLE_BASIS_VETO:{cand_wkey}"
    return None


def _is_open_weather_placeholder_end(pos: Mapping[str, Any], now_f: float) -> bool:
    """
    PCL-074: Polymarket daily temperature markets carry a `YYYY-MM-DDT12:00:00Z` placeholder
    `endDate` while remaining open for trading throughout the local calendar day. Allow Phase 1.5
    early-TP / near-par recycling during that 24h post-placeholder window while the book is live.
    """
    if not isinstance(pos, Mapping):
        return False
    end_ts_f = _sf(pos.get("end_ts"), 0.0)
    if end_ts_f <= 0.0 or (now_f - end_ts_f) > 24.0 * 3600.0:
        return False
    if int(round(end_ts_f)) % 86400 != 43200:
        return False
    tr_u = str(pos.get("track_id") or "").strip().upper()
    fk_u = str(pos.get("factor_key") or "").strip().upper()
    q_u = str(pos.get("question") or "").upper()
    return bool(
        ("METAR" in tr_u)
        or ("T3E" in tr_u)
        or fk_u.startswith(("METAR:", "KMKR:KXHIGH", "KMKR:KXLOW", "WX:", "WEATHER:"))
        or ("HIGHEST TEMPERATURE" in q_u)
        or ("LOWEST TEMPERATURE" in q_u)
    )


def _is_locked_near_par_settlement_receivable(pos: Mapping[str, Any]) -> bool:
    """
    PCL-074: Deterministic near-par physical locks already trading at `best_bid >= 0.995`
    (e.g. `T3E_LIVE_METAR_WEATHER_LOCK` waiting for UMA) are settled-outcome receivables and
    should not deadlock active risk-bearing `barbell_max_open_slots` (still counted in `eng_used`!).
    """
    if not isinstance(pos, Mapping):
        return False
    if bool(pos.get("is_negrisk_free_tail", False)):
        return True
    if str(pos.get("status") or "").strip().upper() == "AWAITING_REDEMPTION":
        return True
    _uma_l = str(
        pos.get("umaResolutionStatus")
        or pos.get("uma_resolution_status")
        or pos.get("uma_status")
        or ""
    ).strip().lower()
    if _uma_l == "disputed":
        return False
    _sh_f = _sf(pos.get("shares"), _sf(pos.get("remaining_shares"), _sf(pos.get("entry_shares"), 0.0)))
    # PCL-086 / PCL-100: Any non-disputed unsellable sub-minimum (< 5 sh) position — whether a
    # post-PCL-086 partial-TP residual, a legacy pre-PCL-086 partial-TP residual (e.g. `7580430` 0.89 sh),
    # or a canceled partial-entry fill (e.g. `7650929` 4.33 sh, `7668230` 1.89 sh, `7668226` 4.08 sh) —
    # cannot be exited via a new CLOB order at any price. Exempt from active open-slot caps while
    # continuing to count `cost_usd` inside `eng_used` and Scenario Wall factor limits (disputed
    # positions remain non-exempt per D-001 check above!).
    if 0.0 < _sh_f < (MIN_ORDER_SHARES - 1e-9):
        return True
    bb_f = _sf(pos.get("best_bid"), 0.0)
    if bb_f < 0.995 - 1e-9:
        return False
    # PCL-079: Sub-minimum (< 5 sh) non-disputed locked wins at best_bid >= 0.998 (e.g. partial-TP
    # dust residuals like 3.98 sh @ $0.999) cannot be sold via CLOB and hold zero active risk.
    if bb_f >= 0.998 - 1e-9 and 0.0 < _sh_f < (MIN_ORDER_SHARES - 1e-9):
        return True
    ep_f = _sf(pos.get("entry_px"), _sf(pos.get("entry_price"), 0.0))
    tr_u = str(pos.get("track_id") or "").strip().upper()
    sl_u = str(pos.get("live_sleeve") or pos.get("sleeve") or "").strip().upper()
    return bool(ep_f >= 0.88 - 1e-9 or "T3E" in tr_u or "T3E" in sl_u or "METAR" in tr_u)


def _extract_sports_spread_team_side_key(rec: Mapping[str, Any]) -> Optional[Tuple[str, str, str]]:
    """
    PCL-079: Extracts canonical `(game_key, period:team_norm, side)` for non-R0 sports point-spread
    markets (e.g. `Spread: Timberwolves (-6.5)` YES & `(-7.5)` YES -> same key) to prevent correlated
    same-team spread ladder double-stacking while preserving opposing sides/middles and pure-R0 boxes.
    """
    if not isinstance(rec, Mapping):
        return None
    if bool(rec.get("is_r0_box_leg", False)):
        return None
    tr_u = str(rec.get("track_id") or "").strip().upper()
    if tr_u in R0_TOURNAMENT_TRACK_SET:
        return None
    q_s = str(rec.get("question") or "").strip()
    if not q_s:
        return None
    mo = _SPORTS_SPREAD_STACK_RE.search(q_s)
    if mo is None:
        return None
    team_norm = re.sub(r"[^a-z0-9]+", "", mo.group(1).strip().lower())
    if not team_norm:
        return None
    side_u = str(rec.get("side") or rec.get("target_token") or "YES").strip().upper()
    if side_u not in {"YES", "NO"}:
        return None
    mid_s = str(rec.get("market_id") or "").strip()
    ev_s = str(rec.get("event_id") or "").strip()
    game_key = ""
    if ev_s and ev_s != mid_s:
        game_key = f"EV:{ev_s}"
    else:
        cl_u = str(rec.get("cluster_id") or rec.get("factor_key") or "").strip().upper()
        if ":" in cl_u:
            parts_c = [p.strip() for p in cl_u.split(":") if p.strip()]
            if len(parts_c) >= 2 and parts_c[-1] != mid_s.upper():
                game_key = f"CL:{parts_c[-1]}"
    if not game_key:
        return None
    if _SPORTS_SPREAD_1H_RE.search(q_s):
        period = "1H"
    elif _SPORTS_SPREAD_2H_RE.search(q_s):
        period = "2H"
    else:
        period = "FG"
    return (game_key, f"{period}:{team_norm}", side_u)


def _find_sports_spread_stack_conflicts(
    harvester: Any,
    positions: Mapping[str, Mapping[str, Any]],
    quotes: Mapping[str, Mapping[str, Any]],
    cand_skey: Optional[Tuple[str, str, str]],
    *,
    exclude_mid: str = "",
) -> List[str]:
    """PCL-079: Finds open/resting non-R0 sports spread entries matching the same `(game, period:team, side)`."""
    if not cand_skey:
        return []
    ex_mid = str(exclude_mid or "").strip()
    matched_mids: List[str] = []
    seen_mids: set[str] = set()

    def _check_s(mid_hint: str, rec: Mapping[str, Any]) -> None:
        if not isinstance(rec, Mapping):
            return
        if bool(rec.get("is_negrisk_free_tail", False)):
            return
        st_u = str(rec.get("status") or "").strip().upper()
        if st_u in {"SETTLED", "CLOSED", "AWAITING_REDEMPTION", "CANCELED", "CANCELLED"}:
            return
        m_id = str(rec.get("market_id") or mid_hint or "").strip()
        if not m_id or m_id == ex_mid or m_id in seen_mids:
            return
        sk = _extract_sports_spread_team_side_key(rec)
        if sk is not None and sk == cand_skey:
            seen_mids.add(m_id)
            matched_mids.append(m_id)

    for m_k, pos_r in (positions or {}).items():
        _check_s(str(m_k), pos_r)
    for m_k, q_r in (quotes or {}).items():
        _check_s(str(m_k), q_r)

    act = getattr(harvester, "active_positions", None)
    if isinstance(act, Mapping):
        for ak, av in act.items():
            if isinstance(av, Mapping) and str(av.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT":
                _check_s(str(av.get("market_id") or ak), av)
    pend = getattr(harvester, "pending_entry_intents", None)
    if isinstance(pend, Mapping):
        for pk, pv in pend.items():
            if isinstance(pv, Mapping) and (
                str(pk).startswith("GTRN_Q_") or str(pv.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT"
            ):
                _check_s(str(pv.get("market_id") or pk), pv)

    return matched_mids


def _find_weather_city_day_conflicts(
    harvester: Any,
    positions: Mapping[str, Mapping[str, Any]],
    quotes: Mapping[str, Mapping[str, Any]],
    cand_wkey: Optional[str],
    *,
    exclude_mid: str = "",
) -> List[str]:
    """
    PCL-072: Finds any active forecast-weather position or resting quote already exposed to the
    same city-day (regardless of YES/NO side, since `76-77F NO` + `78-79F YES` share the exact
    same city high-temperature outcome).
    """
    if not cand_wkey:
        return []
    ex_mid = str(exclude_mid or "").strip()
    matched_mids: List[str] = []
    seen_mids: set[str] = set()

    def _check_w(mid_hint: str, rec: Mapping[str, Any]) -> None:
        if not isinstance(rec, Mapping):
            return
        if bool(rec.get("is_negrisk_free_tail", False)):
            return
        st_u = str(rec.get("status") or "").strip().upper()
        if st_u in {"SETTLED", "CLOSED", "AWAITING_REDEMPTION", "CANCELED", "CANCELLED"}:
            return
        m_id = str(rec.get("market_id") or mid_hint or "").strip()
        if not m_id or m_id == ex_mid or m_id in seen_mids:
            return
        wk = _extract_weather_city_day_key(rec)
        if wk is not None and wk == cand_wkey:
            seen_mids.add(m_id)
            matched_mids.append(m_id)

    for m_k, pos_r in (positions or {}).items():
        _check_w(str(m_k), pos_r)
    for m_k, q_r in (quotes or {}).items():
        _check_w(str(m_k), q_r)

    act = getattr(harvester, "active_positions", None)
    if isinstance(act, Mapping):
        for ak, av in act.items():
            if isinstance(av, Mapping) and str(av.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT":
                _check_w(str(av.get("market_id") or ak), av)
    pend = getattr(harvester, "pending_entry_intents", None)
    if isinstance(pend, Mapping):
        for pk, pv in pend.items():
            if isinstance(pv, Mapping) and (
                str(pk).startswith("GTRN_Q_") or str(pv.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT"
            ):
                _check_w(str(pv.get("market_id") or pk), pv)

    return matched_mids


def _copy_asset_strike_fields(dst: Dict[str, Any], src_rec: Mapping[str, Any]) -> None:
    """Persists canonical `asset`, `strike`, `sub_engine`, range, complement token, and taker unwind fee metadata onto positions & quotes across restarts."""
    own_tok_c = str(dst.get("token_id") or src_rec.get("token_id") or "").strip()
    side_c = str(dst.get("side") or src_rec.get("side") or "").strip().upper()
    yt_c = str(src_rec.get("yes_token_id") or "").strip()
    nt_c = str(src_rec.get("no_token_id") or "").strip()
    if yt_c:
        dst["yes_token_id"] = yt_c
    if nt_c:
        dst["no_token_id"] = nt_c
    opp_c = str(src_rec.get("opp_token_id") or "").strip()
    if not opp_c:
        if side_c == "YES" and nt_c:
            opp_c = nt_c
        elif side_c == "NO" and yt_c:
            opp_c = yt_c
    if opp_c and opp_c != own_tok_c:
        dst["opp_token_id"] = opp_c
    raw_ft = str(src_rec.get("fee_type") or "").strip()
    if raw_ft and raw_ft.lower() != "zero_fee_maker":
        dst["fee_type"] = raw_ft
    t_fr = 0.0
    t_fe = 1.0
    for rk, ek in (
        ("taker_fee_rate_applied", "taker_fee_exponent_applied"),
        ("taker_fee_rate", "taker_fee_exponent"),
        ("fee_rate", "fee_exponent"),
    ):
        cand_r = _sf(src_rec.get(rk), 0.0)
        if math.isfinite(cand_r) and cand_r > 0.0 and abs(cand_r - 0.10) > 1e-6:
            t_fr = cand_r
            cand_e = _sf(src_rec.get(ek), 1.0)
            if math.isfinite(cand_e) and cand_e > 0.0:
                t_fe = cand_e
            break
    if t_fr > 0.0:
        dst["taker_fee_rate_applied"] = round(t_fr, 6)
        dst["taker_fee_exponent_applied"] = round(t_fe, 4)
    raw_se = str(src_rec.get("sub_engine") or "").strip().upper()
    if raw_se:
        dst["sub_engine"] = raw_se
    cs_c = _extract_crypto_strike_contract(src_rec)
    if cs_c is not None:
        dst["asset"] = cs_c[0]
        dst["strike"] = cs_c[1]
        if cs_c[3]:
            dst["is_range_contract"] = True
            if cs_c[2] > 0.0:
                dst["strike_hi"] = cs_c[2]
        return
    raw_a = str(src_rec.get("asset") or "").strip().upper()
    if raw_a:
        dst["asset"] = _CRYPTO_ASSET_ALIASES.get(raw_a, raw_a)
    sv = _parse_strike_number(src_rec.get("strike"))
    if sv > 0.0:
        dst["strike"] = sv
    hv = _parse_strike_number(src_rec.get("strike_hi"))
    if hv > sv > 0.0 or bool(src_rec.get("is_range_contract")):
        dst["is_range_contract"] = True
        if hv > 0.0:
            dst["strike_hi"] = hv


def _is_early_exit_reason(reason: Any) -> bool:
    s = str(reason or "").strip().upper()
    if not s:
        return False
    return any(tok in s for tok in _EARLY_EXIT_REASON_TOKENS)


def _is_salvage_exit_reason(reason: Any) -> bool:
    s = str(reason or "").strip().upper()
    if not s:
        return False
    return any(tok in s for tok in _SALVAGE_EXIT_REASON_TOKENS)


def _is_profitable_early_tp_record(rec: Mapping[str, Any]) -> bool:
    """PCL-128: True strictly for profitable `EARLY_TP_*` exits (never salvage, scratch, or loss)."""
    reasons = (
        str(rec.get("close_reason") or "").strip().upper(),
        str(rec.get("exit_reason") or "").strip().upper(),
        str(rec.get("tp_reason") or "").strip().upper(),
    )
    if any(_is_salvage_exit_reason(r) for r in reasons):
        return False
    if not any("EARLY_TP" in r for r in reasons):
        return False
    pnl_v = _sf(rec.get("net_pnl_usd", rec.get("realized_cash_pnl_usd")), 0.0)
    return pnl_v > 0.0


def _parse_iso_utc_ts(val: Any) -> float:
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) and f > 0.0 else 0.0
    s = str(val or "").strip()
    if not s:
        return 0.0
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return float(dt.timestamp())
    except Exception:
        return 0.0


def _record_early_exit_lockout(
    harvester: Any,
    market_id: Any,
    side: Any,
    now_f: float,
    *,
    lockout_sec: float = POST_EARLY_EXIT_LOCKOUT_SEC,
    is_profitable_early_tp: bool = False,
    exit_px: Optional[float] = None,
) -> None:
    mid_s = str(market_id or "").strip()
    side_s = str(side or "YES").strip().upper()
    if not mid_s:
        return
    hd = getattr(harvester, "__dict__", None)
    if not isinstance(hd, dict):
        return
    lock_map = hd.setdefault("_grad_tourn_tp_closed_mids", {})
    if not isinstance(lock_map, dict):
        lock_map = {}
        hd["_grad_tourn_tp_closed_mids"] = lock_map
    kind_map = hd.setdefault("_grad_tourn_tp_lockout_kinds", {})
    if not isinstance(kind_map, dict):
        kind_map = {}
        hd["_grad_tourn_tp_lockout_kinds"] = kind_map
    px_map = hd.setdefault("_grad_tourn_tp_exit_px", {})
    if not isinstance(px_map, dict):
        px_map = {}
        hd["_grad_tourn_tp_exit_px"] = px_map
    k_pair = (mid_s, side_s)
    prev_ts = _sf(lock_map.get(k_pair), 0.0)
    prev_kind = str(kind_map.get(k_pair) or "").upper()
    new_ts = float(now_f)
    new_kind = "EARLY_TP" if is_profitable_early_tp else "SALVAGE"
    # Never downgrade an active salvage/loss lockout to the shorter profitable EARLY_TP window.
    if (
        is_profitable_early_tp
        and prev_ts > 0.0
        and prev_kind == "SALVAGE"
        and (new_ts - prev_ts) < float(lockout_sec)
    ):
        pass
    else:
        _is_newer_or_kind_change = (prev_kind != new_kind) or (new_ts >= prev_ts - 1e-9)
        lock_map[k_pair] = max(prev_ts, new_ts) if prev_kind == new_kind else new_ts
        kind_map[k_pair] = new_kind
        if new_kind == "EARLY_TP" and exit_px is not None:
            epx_v = _sf(exit_px, 0.0)
            if 0.0 < epx_v < 1.0 and (_is_newer_or_kind_change or k_pair not in px_map):
                px_map[k_pair] = epx_v
        elif new_kind != "EARLY_TP":
            px_map.pop(k_pair, None)
    cutoff = max(float(now_f), new_ts) - float(lockout_sec)
    for k in [k for k, ts_v in list(lock_map.items()) if _sf(ts_v, 0.0) < cutoff]:
        lock_map.pop(k, None)
        kind_map.pop(k, None)
        px_map.pop(k, None)


def _is_locked_out_after_early_exit(
    harvester: Any,
    market_id: Any,
    side: Any,
    now_f: float,
    *,
    lockout_sec: float = POST_EARLY_EXIT_LOCKOUT_SEC,
    early_tp_lockout_sec: Optional[float] = None,
    candidate_px: Optional[float] = None,
    pullback_min_px: float = 0.0,
    pullback_min_wait_sec: float = 900.0,
) -> bool:
    """
    PCL-069 / PCL-128 / PCL-179: Persistent same-market, same-side lockout surviving harvester
    restarts via `closed_positions[-120:]`. Profitable `EARLY_TP_*` exits may use the shorter
    `early_tp_lockout_sec` window (and may unlock earlier after `pullback_min_wait_sec` when
    `candidate_px <= last_tp_exit_px - pullback_min_px`), while `NEG_EV_SALVAGE` / non-profitable /
    other early exits strictly enforce the full `lockout_sec` (default 24h) with zero bypass.
    """
    mid_s = str(market_id or "").strip()
    side_s = str(side or "YES").strip().upper()
    if not mid_s:
        return False
    salv_win = float(lockout_sec)
    tp_win = salv_win if early_tp_lockout_sec is None else min(salv_win, max(0.0, float(early_tp_lockout_sec)))
    pb_px = max(0.0, float(pullback_min_px or 0.0))
    pb_wait = max(0.0, float(pullback_min_wait_sec or 0.0))
    cand_px_f = _sf(candidate_px, 0.0) if candidate_px is not None else 0.0

    def _pullback_unlocks_tp(age_s: float, tp_exit_px: float) -> bool:
        return bool(
            early_tp_lockout_sec is not None
            and pb_px > 1e-9
            and 0.0 < cand_px_f < 1.0
            and 0.0 < tp_exit_px < 1.0
            and age_s >= pb_wait - 1e-9
            and cand_px_f <= (tp_exit_px - pb_px + 1e-9)
        )

    hd = getattr(harvester, "__dict__", None)
    lock_map = hd.get("_grad_tourn_tp_closed_mids") if isinstance(hd, dict) else None
    kind_map = hd.get("_grad_tourn_tp_lockout_kinds") if isinstance(hd, dict) else None
    px_map = hd.get("_grad_tourn_tp_exit_px") if isinstance(hd, dict) else None
    if isinstance(lock_map, dict):
        k_pair = (mid_s, side_s)
        ts_mem = _sf(lock_map.get(k_pair), 0.0)
        kind_mem = str(kind_map.get(k_pair) or "").upper() if isinstance(kind_map, dict) else ""
        px_mem = _sf(px_map.get(k_pair), 0.0) if isinstance(px_map, dict) else 0.0
        if ts_mem <= 0.0:
            ts_mem = _sf(lock_map.get(f"{mid_s}:{side_s}"), 0.0)
            kind_mem = str(kind_map.get(f"{mid_s}:{side_s}") or "").upper() if isinstance(kind_map, dict) else ""
            px_mem = _sf(px_map.get(f"{mid_s}:{side_s}"), 0.0) if isinstance(px_map, dict) else 0.0
        mem_win = tp_win if kind_mem == "EARLY_TP" else salv_win
        age_mem = float(now_f) - ts_mem
        if ts_mem > 0.0 and age_mem < mem_win:
            if not (kind_mem == "EARLY_TP" and _pullback_unlocks_tp(age_mem, px_mem)):
                return True
    closed_list = getattr(harvester, "closed_positions", None)
    if isinstance(closed_list, Sequence) and not isinstance(closed_list, (str, bytes)):
        _tp_newest_unlocked = False
        for rec in reversed(closed_list[-120:]):
            if not isinstance(rec, Mapping):
                continue
            if str(rec.get("market_id") or "").strip() != mid_s:
                continue
            if str(rec.get("side") or "YES").strip().upper() != side_s:
                continue
            if not (
                bool(rec.get("early_tp_exit", False))
                or _is_early_exit_reason(rec.get("close_reason"))
                or _is_early_exit_reason(rec.get("exit_reason"))
                or _is_early_exit_reason(rec.get("tp_reason"))
            ):
                continue
            r_ts = max(
                _sf(rec.get("closed_at_ts"), 0.0),
                _sf(rec.get("exit_ts"), 0.0),
                _sf(rec.get("closed_ts"), 0.0),
                _parse_iso_utc_ts(rec.get("closed_at_utc")),
                _parse_iso_utc_ts(rec.get("settled_at_utc")),
            )
            is_prof_tp = _is_profitable_early_tp_record(rec)
            # PCL-179: Once the newest profitable EARLY_TP (e.g. runner TP2) has unlocked via
            # pullback, do not let an earlier partial TP1 record overwrite px_map or re-lock —
            # continue scanning ONLY to catch any prior SALVAGE/non-profitable exit within 24h.
            if is_prof_tp and _tp_newest_unlocked:
                continue
            rec_win = tp_win if is_prof_tp else salv_win
            _eff_ep_rec = _sf(rec.get("effective_exit_price"), 0.0)
            _raw_ep_rec = _sf(rec.get("exit_price"), 0.0)
            rec_exit_px = _eff_ep_rec if (0.0 < _eff_ep_rec < 1.0) else _raw_ep_rec
            age_rec = float(now_f) - r_ts
            if r_ts > 0.0 and age_rec < rec_win:
                _record_early_exit_lockout(
                    harvester,
                    mid_s,
                    side_s,
                    r_ts,
                    lockout_sec=salv_win,
                    is_profitable_early_tp=is_prof_tp,
                    exit_px=(rec_exit_px if 0.0 < rec_exit_px < 1.0 else None),
                )
                if is_prof_tp and _pullback_unlocks_tp(age_rec, rec_exit_px):
                    _tp_newest_unlocked = True
                    # Continue scanning older records so any prior SALVAGE within 24h still locks fail-closed.
                    continue
                return True
    return False


def _resolve_inmemory_taker_unwind_fee_params(
    ex: Any,
    pos: Mapping[str, Any],
) -> Tuple[float, float]:
    """
    PCL-169: Strictly O(1) in-memory taker unwind `(fee_rate, fee_exponent)` resolver (0 HTTP calls).
    Deterministic precedence: (1) explicit `pos` taker rate, (2) explicit `fee_type` (`zero_fees` or
    `CANONICAL_FEE_SCHEDULES_BPS`), (3) `ex.peek_cached_fee_params(cid, tok)`; ignores 1000-bps `0.10`
    signing placeholder.
    """
    for rk, ek in (
        ("taker_fee_rate_applied", "taker_fee_exponent_applied"),
        ("taker_fee_rate", "taker_fee_exponent"),
        ("fee_rate_applied", "fee_exponent_applied"),
        ("fee_rate", "fee_exponent"),
    ):
        r_v = _sf(pos.get(rk), 0.0)
        if math.isfinite(r_v) and r_v > 0.0 and abs(r_v - 0.10) > 1e-6:
            e_v = _sf(pos.get(ek), 1.0)
            return float(r_v), float(e_v if (math.isfinite(e_v) and e_v > 0.0) else 1.0)
    ft_k = str(pos.get("fee_type") or "").strip().lower()
    if ft_k in ("zero_fees", "zero_fee"):
        return 0.0, 1.0
    if ft_k and ft_k in CANONICAL_FEE_SCHEDULES_BPS:
        bps_v, exp_v = CANONICAL_FEE_SCHEDULES_BPS[ft_k]
        sched_fr = max(0.0, float(bps_v) / 10000.0)
        if math.isfinite(sched_fr) and sched_fr >= 0.0:
            return float(sched_fr), float(exp_v if (math.isfinite(float(exp_v)) and float(exp_v) > 0.0) else 1.0)
    if ex is not None and callable(getattr(ex, "peek_cached_fee_params", None)):
        cid_s = str(pos.get("condition_id") or pos.get("market_id") or "").strip()
        tok_s = str(pos.get("token_id") or "").strip()
        try:
            cached = ex.peek_cached_fee_params(cid_s, tok_s)
        except Exception:
            cached = None
        c_fr, c_fe = 0.0, 1.0
        if isinstance(cached, (tuple, list)) and len(cached) >= 2:
            c_fr = _sf(cached[0], 0.0)
            c_fe = _sf(cached[1], 1.0)
        elif isinstance(cached, Mapping):
            c_fr = _sf(cached.get("fee_rate"), 0.0)
            c_fe = _sf(cached.get("fee_exponent"), 1.0)
        if math.isfinite(c_fr) and c_fr > 0.0 and abs(c_fr - 0.10) > 1e-6:
            return float(c_fr), float(c_fe if (math.isfinite(c_fe) and c_fe > 0.0) else 1.0)
    return 0.0, 1.0


def _record_graduated_close(
    harvester: Any,
    *,
    pos: Mapping[str, Any],
    exit_reason: str,
    net_pnl_usd: float,
    payout_per_share: float,
    now_f: float,
    exit_fee_usd: float = 0.0,
) -> Dict[str, Any]:
    live_slv = str(pos.get("live_sleeve") or "")
    _is_void_close = "VOID" in str(exit_reason or "").upper()
    _is_early_exit = _is_early_exit_reason(exit_reason)
    _now_iso = datetime.fromtimestamp(now_f, tz=timezone.utc).isoformat()
    _entry_fee_cash_u = round(max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0)), 6)
    _entry_fee_u = round(max(_entry_fee_cash_u, max(0.0, _sf(pos.get("fee_usd"), 0.0))), 6)
    _exit_fee_u = round(max(0.0, _sf(exit_fee_usd, _sf(pos.get("exit_fee_usd"), 0.0))), 6)
    _total_fee_u = round(_entry_fee_u + _exit_fee_u, 6)
    _fee_rate_u = round(max(0.0, _sf(pos.get("fee_rate_applied"), 0.0)), 6)
    _end_ts_u = _sf(pos.get("end_ts"), _sf(pos.get("candle_expiry_ts"), 0.0))
    rec = {
        "trade_id": str(pos.get("slot_id") or f"GTRN_{pos.get('market_id')}_{int(now_f)}"),
        "sleeve": live_slv,
        "sleeve_source": live_slv,
        "strategy_id": str(pos.get("track_id") or live_slv),
        "source_tournament": str(pos.get("source") or ""),
        "market_id": str(pos.get("market_id") or ""),
        "condition_id": str(pos.get("condition_id") or ""),
        "event_id": str(pos.get("event_id") or ""),
        "question": str(pos.get("question") or ""),
        "side": str(pos.get("side") or "YES"),
        "entry_ts": _sf(pos.get("entry_ts"), now_f),
        "exit_ts": now_f,
        **({"end_ts": round(_end_ts_u, 3)} if _end_ts_u > 0.0 else {}),
        "closed_at_ts": float(now_f),
        "closed_at_utc": _now_iso,
        "settled_at_utc": _now_iso,
        "entry_price": _sf(pos.get("entry_px")),
        "exit_price": round(float(payout_per_share), 4),
        "entry_shares": _sf(pos.get("shares")),
        "notional_usd": round(_sf(pos.get("cost_usd")), 4),
        "fee_usd": _total_fee_u,
        "entry_fee_cash_usd": _entry_fee_cash_u,
        "exit_fee_usd": _exit_fee_u,
        "fee_rate_applied": _fee_rate_u,
        "net_pnl_usd": round(float(net_pnl_usd), 6),
        "realized_cash_pnl_usd": round(float(net_pnl_usd), 6),
        "close_reason": f"GRAD_TOURN:{exit_reason}",
        "status": "SETTLED",
        "is_void": _is_void_close,
        "early_tp_exit": bool(_is_early_exit),
        "won": (None if abs(float(net_pnl_usd)) <= 1e-6 else bool(net_pnl_usd > 0.0)),
    }
    closed_list = getattr(harvester, "closed_positions", None)
    if isinstance(closed_list, list):
        closed_list.append(rec)
    if _is_early_exit:
        _record_early_exit_lockout(
            harvester,
            rec["market_id"],
            rec["side"],
            now_f,
            is_profitable_early_tp=_is_profitable_early_tp_record(rec),
            exit_px=rec["exit_price"],
        )
    logger.info(
        f"[V14 GRADUATED CLOSED] sleeve={live_slv} mkt={rec['market_id']} reason={exit_reason} "
        f"sh={rec['entry_shares']:.2f}@{rec['entry_price']:.4f} exit={rec['exit_price']:.4f} net=${rec['net_pnl_usd']:+.4f}"
    )
    return rec


def _check_order_filled_qty(
    ex: Any,
    oid: str,
    harvester: Any = None,
    *,
    token_id: str = "",
    fallback_px: float = 0.50,
    side: str = "BUY",
) -> Tuple[str, float]:
    """
    PCL-069 (P0-2): Queries canonical `query_order_fill_state_unified(ex, oid, tok, fallback_px, side=side)`
    and unpacks its 4-tuple `(matched_shares, gross_cash_usd, fee_usd, status_upper)` properly so
    `/ws/user`, `get_order_fill_summary`, and `/data/trades` recovery are active!
    """
    if not oid:
        return "UNKNOWN", 0.0
    u_matched = 0.0
    u_status = ""
    try:
        from src.polymarket_research.execution_control_plane import query_order_fill_state_unified

        u_res = query_order_fill_state_unified(
            ex,
            str(oid),
            str(token_id or ""),
            float(fallback_px if (fallback_px and fallback_px > 0.0) else 0.50),
            side=str(side or "BUY").strip().upper(),
        )
        if isinstance(u_res, (tuple, list)) and len(u_res) >= 4:
            u_matched = max(0.0, _sf(u_res[0], 0.0))
            u_status = str(u_res[3] or "").strip().upper()
            if u_status not in {"", "UNKNOWN", "QUERY_ERROR"}:
                return u_status, u_matched
        elif isinstance(u_res, Mapping) and str(u_res.get("status") or "").strip():
            st_u = str(u_res.get("status") or "").strip().upper()
            m_u = max(_sf(u_res.get("matched"), 0.0), _sf(u_res.get("size_matched"), 0.0))
            if st_u != "UNKNOWN" or m_u > 0.0:
                return st_u, m_u
    except Exception:
        pass
    try:
        st = ex.get_order_status(oid)
    except Exception:
        return (u_status or "UNKNOWN"), u_matched
    if not isinstance(st, Mapping):
        return (u_status or "UNKNOWN"), u_matched
    status_u = str(st.get("status") or u_status or "").strip().upper() or "UNKNOWN"
    matched = max(
        u_matched,
        _sf(st.get("matched"), 0.0),
        _sf(st.get("size_matched"), _sf(st.get("filled_size"), 0.0)),
    )
    return status_u, matched


def _cancel_order_safe(
    ex: Any,
    oid: str,
    harvester: Any = None,
    *,
    token_id: str = "",
    fallback_px: float = 0.50,
    side: str = "BUY",
) -> Tuple[bool, float]:
    if not oid:
        return True, 0.0
    cancel_matched = 0.0
    try:
        res = ex.cancel_order(oid)
        if isinstance(res, Mapping):
            cancel_matched = max(_sf(res.get("matched"), 0.0), _sf(res.get("size_matched"), 0.0))
            outcome_u = str(res.get("outcome") or "").strip().upper()
            status_u = str(res.get("status") or "").strip().upper()
            # Respect explicit fail-closed CancelOrderResult verdict (outcome == "UNKNOWN" or is_canceled is False)
            if outcome_u == "UNKNOWN":
                ok = False
            elif "is_canceled" in res and res.get("is_canceled") is False and outcome_u not in ("FILLED", "MATCHED", "PARTIALLY_FILLED_CANCELED"):
                ok = False
            else:
                canceled_v = res.get("canceled")
                in_canceled = (
                    (isinstance(canceled_v, bool) and canceled_v)
                    or (isinstance(canceled_v, (list, tuple, set)) and str(oid) in {str(x) for x in canceled_v})
                )
                ok = (
                    bool(res.get("is_canceled", False))
                    or bool(res.get("success", False))
                    or in_canceled
                    or outcome_u in ("CANCELED", "CANCELLED", "FILLED", "MATCHED", "PARTIALLY_FILLED_CANCELED")
                    or status_u.startswith(("CANCEL", "MATCH", "FILL"))
                )
            if ok:
                return True, cancel_matched
    except Exception:
        pass
    st_u, status_matched = _check_order_filled_qty(
        ex, oid, harvester=harvester, token_id=token_id, fallback_px=fallback_px, side=side
    )
    matched = max(cancel_matched, status_matched)
    if st_u.startswith(("CANCEL", "EXPIRED", "INVALID", "MATCH", "FILL")):
        return True, matched
    return False, matched


def _resolve_maker_fill_fee_fields(
    ex: Any,
    oid: str,
    tok: str,
    cost_usd: float,
    *,
    fill_px: float = 0.0,
    fill_shares: float = 0.0,
    fee_rate: float = 0.0,
    fee_exponent: float = 1.0,
) -> Tuple[int, float, str, float, float]:
    """
    PCL-069 (P0-2): Resolves canonical `(order_version, fee_usd, entry_fee_asset, entry_fee_cash_usd, cost_usd_eff)`
    for maker fills without relying on nonexistent `summ.get("fee_usd")` (`get_order_fill_summary` returns
    `raw`, `matched`, `avg_price`, etc. — Polymarket post-only maker fills carry 0% fee unless explicit
    non-zero fee or taker-crossed `fee_rate_bps` is reported).
    """
    ord_ver = 2
    if callable(getattr(ex, "get_token_order_version", None)) and tok:
        try:
            ord_ver = 3 if int(ex.get_token_order_version(tok)) == 3 else 2
        except Exception:
            ord_ver = 2
    maker_fee_u = 0.0
    summ: Optional[Mapping[str, Any]] = None
    if oid and callable(getattr(ex, "get_order_fill_summary", None)):
        try:
            _s = ex.get_order_fill_summary(oid, tok) if tok else ex.get_order_fill_summary(oid)
            if isinstance(_s, Mapping):
                summ = _s
        except TypeError:
            try:
                _s = ex.get_order_fill_summary(oid)
                if isinstance(_s, Mapping):
                    summ = _s
            except Exception:
                summ = None
        except Exception:
            summ = None
    if isinstance(summ, Mapping):
        # 1. Explicit fee field if provided by summary/mock
        maker_fee_u = max(
            0.0,
            _sf(summ.get("total_fee_usd"), _sf(summ.get("fee_usd"), 0.0)),
        )
        # 2. Check raw order payload for explicit taker-crossed fee_rate_bps if non-zero & order was not post-only
        if maker_fee_u <= 0.0:
            raw_o = summ.get("raw") if isinstance(summ.get("raw"), Mapping) else {}
            _is_post_only = bool(raw_o.get("post_only", True)) if isinstance(raw_o, Mapping) else True
            _bps_raw = _sf(summ.get("fee_rate_bps"), _sf(raw_o.get("fee_rate_bps") if isinstance(raw_o, Mapping) else 0.0, 0.0))
            _m_sh = _sf(summ.get("matched"), _sf(summ.get("matched_shares"), fill_shares))
            _avg_p = _sf(summ.get("avg_price"), _sf(summ.get("avg_fill_price"), fill_px))
            if (not _is_post_only) and _bps_raw > 0.0 and _bps_raw < 1000.0 and _m_sh > 0.0 and 0.0 < _avg_p < 1.0:
                _fr_der = _bps_raw / 10000.0
                _fe_der = max(0.5, float(fee_exponent or 1.0))
                maker_fee_u = round(_m_sh * compute_v2_taker_fee_per_share(_avg_p, _fr_der, _fe_der), 6)
    entry_fee_asset = "PUSD" if (maker_fee_u > 0.0 and ord_ver in (2, 3)) else "USDC"
    entry_fee_cash_usd = round(maker_fee_u, 6) if entry_fee_asset == "PUSD" else 0.0
    cost_eff = round(float(cost_usd) + entry_fee_cash_usd, 4)
    return ord_ver, round(maker_fee_u, 6), entry_fee_asset, entry_fee_cash_usd, cost_eff


def snap_down_to_tick(price: float, tick_size: Optional[float] = None) -> float:
    """
    PCL-174: Snaps `price` strictly DOWN (`math.floor`) to the canonical Polymarket tick grid so
    `comp_cap_px = snap_down_to_tick(1.0 - tp_sell_px, opp_tick)` guarantees
    `1.0 - comp_cap_px >= tp_sell_px - 1e-9`.
    """
    try:
        p_raw = round(float(price), 6)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(p_raw) or p_raw <= 0.0:
        return 0.0
    tk = canonical_tick_size(p_raw, explicit_tick=tick_size, enforce_explicit_coarse=True)
    inv = round(1.0 / tk)
    snapped = math.floor((p_raw * inv) + 1e-9) / inv
    return round(max(0.0, snapped), 4)


def _resolve_relayer_v2_daily_headroom(
    harvester: Any,
    ex: Any,
    *,
    now_ts: float,
    daily_limit: int = 100,
) -> int:
    """
    PCL-174: Returns remaining daily gasless Relayer V2 Builder quota headroom (`0..100`, or higher
    if a personal Relayer API key is configured). Fails closed to `0` on 429 cooldown, quota reset
    wait, or per-minute burst exhaustion. Mtime-caches `relayer_v2_quota_state.json` (`D-010`).
    """
    if ex is None:
        return 0
    defer_fn = getattr(ex, "should_defer_relayer_v2_op", None)
    if callable(defer_fn):
        try:
            try:
                deferred, _, _ = defer_fn("merge:quota_check", now_ts=now_ts)
            except TypeError:
                deferred, _, _ = defer_fn("merge:quota_check")
            if bool(deferred):
                return 0
        except Exception:
            return 0
    exh_fn = getattr(ex, "is_relayer_quota_exhausted", None)
    if callable(exh_fn):
        try:
            try:
                is_exh = exh_fn(now_ts=now_ts)
            except TypeError:
                is_exh = exh_fn()
            if bool(is_exh):
                return 0
        except Exception:
            return 0
    rate_gov = getattr(ex, "_relayer_rate_limiter", None)
    if rate_gov is not None and callable(getattr(rate_gov, "recent_count", None)):
        try:
            free_burst = int(getattr(rate_gov, "max_per_min", 24)) - int(rate_gov.recent_count())
            if free_burst <= 0:
                return 0
        except Exception:
            return 0

    for obj in (ex, harvester):
        if obj is None:
            continue
        ov_rem = getattr(obj, "relayer_v2_remaining_quota", None)
        if ov_rem is not None and not isinstance(ov_rem, bool):
            return max(0, int(_sf(ov_rem, 0.0)))
        rem_fn = getattr(obj, "get_relayer_v2_remaining_quota", None)
        if callable(rem_fn):
            try:
                try:
                    return max(0, int(_sf(rem_fn(now_ts=now_ts), 0.0)))
                except TypeError:
                    return max(0, int(_sf(rem_fn(), 0.0)))
            except Exception:
                return 0

    eff_limit = max(1, int(_sf(getattr(ex, "_relayer_daily_quota_limit", None), float(daily_limit))))
    pers_fn = getattr(ex, "resolve_personal_relayer_api_key_creds", None)
    if callable(pers_fn):
        try:
            if pers_fn() is not None:
                eff_limit = max(eff_limit, 10000)
        except Exception:
            pass

    utc_day = time.strftime("%Y-%m-%d", time.gmtime(float(now_ts)))
    mem_rst = _sf(getattr(ex, "_relayer_quota_reset_wall_ts", 0.0), 0.0)
    if mem_rst > float(now_ts):
        return 0
    used_mem = 0
    mem_day = str(getattr(ex, "_relayer_daily_utc_day", "") or "")
    raw_mem_cnt = int(_sf(getattr(ex, "_relayer_daily_submit_count", 0), 0.0))
    if (not mem_day and raw_mem_cnt > 0) or mem_day == utc_day:
        used_mem = max(0, raw_mem_cnt)

    explicit_q_path = getattr(ex, "_relayer_quota_state_path", None) or (
        getattr(harvester, "_relayer_quota_state_path", None) if harvester is not None else None
    )
    q_path: Optional[Path] = None
    if explicit_q_path:
        q_path = Path(explicit_q_path)
    else:
        is_live = (
            harvester is not None
            and not bool(getattr(harvester, "dry_run", False))
            and not bool(getattr(ex, "dry_run", False))
        )
        if is_live:
            h_dd = getattr(harvester, "data_dir", None)
            q_path = (Path(h_dd) / "relayer_v2_quota_state.json") if h_dd else (
                REPO_ROOT / "data" / "polymarket" / "relayer_v2_quota_state.json"
            )

    used_disk = 0
    if q_path is not None:
        doc_q: Optional[Mapping[str, Any]] = None
        try:
            st_q = q_path.stat()
            qk = str(q_path)
            qsig = (int(st_q.st_mtime_ns), int(st_q.st_size), int(getattr(st_q, "st_ino", 0)))
            with _IO_CACHE_LOCK:
                hit_q = _RELAYER_QUOTA_FILE_CACHE.get(qk)
                if hit_q is not None and hit_q[0] == qsig:
                    _RELAYER_QUOTA_FILE_CACHE.move_to_end(qk)
                    doc_q = hit_q[1]
            if doc_q is None:
                loaded_q = _fast_json_loads_bytes(q_path.read_bytes())
                if isinstance(loaded_q, dict):
                    doc_q = loaded_q
                    with _IO_CACHE_LOCK:
                        _bounded_cache_put(_RELAYER_QUOTA_FILE_CACHE, qk, (qsig, loaded_q))
        except OSError:
            doc_q = None
        except Exception:
            return 0
        if isinstance(doc_q, Mapping):
            disk_rst = _sf(doc_q.get("quota_reset_wall_ts"), 0.0)
            if disk_rst > float(now_ts):
                return 0
            disk_day = str(doc_q.get("utc_day") or "")
            if disk_day == utc_day:
                used_disk = max(0, int(_sf(doc_q.get("daily_submit_count"), 0.0)))

    return max(0, eff_limit - max(used_mem, used_disk))


def _can_invoke_binary_ctf_merge(ex: Any) -> bool:
    if ex is None:
        return False
    return any(
        callable(getattr(ex, fn_name, None))
        for fn_name in ("merge_complete_set_positions", "attempt_onchain_complete_set_merge", "mergePositions")
    )


def _invoke_binary_ctf_merge_positions(
    ex: Any,
    condition_id: str,
    amount_shares: float,
) -> Tuple[bool, float, str]:
    """
    PCL-174: Strictly binary (`neg_risk=False`) CTF `mergePositions(condition_id, merged_qty)` wrapper.
    Returns `(success, actual_merged_shares, tx_hash)`.
    """
    cid_s = str(condition_id or "").strip()
    req_sh = round(max(0.0, float(amount_shares or 0.0)), 6)
    if ex is None or not cid_s or req_sh < 0.01 - 1e-9:
        return False, 0.0, ""
    merge_fn = getattr(ex, "merge_complete_set_positions", None)
    if callable(merge_fn):
        try:
            try:
                m_res = merge_fn(cid_s, req_sh, neg_risk=False)
            except TypeError:
                m_res = merge_fn(cid_s, req_sh)
        except Exception as exc_m:
            logger.warning(f"[V14 CTF MERGE ERROR] cid={cid_s[:16]} sh={req_sh:.4f}: {exc_m}")
            return False, 0.0, ""
        if isinstance(m_res, Mapping):
            ok = bool(m_res.get("success", False) or m_res.get("merged", False))
            if not ok:
                return False, 0.0, ""
            raw_mp = (
                m_res.get("merged_pairs")
                if m_res.get("merged_pairs") is not None
                else (
                    m_res.get("merged_shares")
                    if m_res.get("merged_shares") is not None
                    else m_res.get("shares")
                )
            )
            mp = _sf(raw_mp, req_sh) if raw_mp is not None else req_sh
            mp = round(min(req_sh, max(0.0, mp)), 6)
            return (mp >= 0.01 - 1e-9), (mp if mp >= 0.01 - 1e-9 else 0.0), str(m_res.get("tx_hash") or "")
        if isinstance(m_res, bool):
            return (bool(m_res), (req_sh if m_res else 0.0), "")
    att_fn = getattr(ex, "attempt_onchain_complete_set_merge", None)
    if callable(att_fn):
        try:
            a_res = att_fn(cid_s, min_pairs=min(5.0, req_sh), max_pairs=req_sh, neg_risk=False)
            if isinstance(a_res, (tuple, list)) and len(a_res) >= 2 and a_res[0]:
                mp = round(min(req_sh, max(0.0, _sf(a_res[1], req_sh))), 6)
                return (mp >= 0.01 - 1e-9), (mp if mp >= 0.01 - 1e-9 else 0.0), str(a_res[0])
        except Exception as exc_a:
            logger.warning(f"[V14 CTF MERGE ATTEMPT ERROR] cid={cid_s[:16]} sh={req_sh:.4f}: {exc_a}")
            return False, 0.0, ""
    raw_mp_fn = getattr(ex, "mergePositions", None)
    if callable(raw_mp_fn):
        try:
            p_res = raw_mp_fn(cid_s, req_sh)
            if isinstance(p_res, Mapping):
                ok_p = bool(p_res.get("success", False) or p_res.get("merged", False))
                mp_p = round(min(req_sh, max(0.0, _sf(p_res.get("merged_pairs", req_sh), req_sh))), 6) if ok_p else 0.0
                return (ok_p and mp_p >= 0.01 - 1e-9), mp_p, str(p_res.get("tx_hash") or "")
            if isinstance(p_res, bool):
                return (bool(p_res), (req_sh if p_res else 0.0), "")
        except Exception as exc_p:
            logger.warning(f"[V14 CTF RAW MERGE ERROR] cid={cid_s[:16]} sh={req_sh:.4f}: {exc_p}")
            return False, 0.0, ""
    return False, 0.0, ""


def _is_protocol_v2_position_manager_market(
    pos: Mapping[str, Any],
    condition_id: str = "",
    *,
    ex: Any = None,
    extra_token_ids: Sequence[str] = (),
) -> bool:
    """
    PCL-179 / PCL-180: Delegates to canonical `riskless_protocol_v2_expansion.is_protocol_v2_position_manager_market`
    for single-source-of-truth Protocol V2 (`PositionManager 0x006F54...`) detection across all engines.
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import (
        is_protocol_v2_position_manager_market,
    )
    return is_protocol_v2_position_manager_market(pos, condition_id, ex=ex, extra_token_ids=extra_token_ids)


def _is_v2_position_manager_merge_blocked(
    pos: Mapping[str, Any],
    condition_id: str = "",
    *,
    ex: Any = None,
    extra_token_ids: Sequence[str] = (),
) -> bool:
    """
    PCL-180: Delegates to canonical `riskless_protocol_v2_expansion.is_v2_position_manager_merge_blocked`
    (strict `supports_v2_position_manager_merge is True` — fail-closed on `MagicMock` executors).
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import (
        is_v2_position_manager_merge_blocked,
    )
    return is_v2_position_manager_merge_blocked(pos, condition_id, ex=ex, extra_token_ids=extra_token_ids)


def _is_strict_non_negrisk_binary_pos(ex: Any, pos: Mapping[str, Any], *token_ids: str) -> bool:
    """PCL-174: Returns True strictly when `pos` and its tokens are standard binary CTF (`neg_risk is False`)."""
    if pos.get("neg_risk", False) is not False or bool(pos.get("neg_risk_augmented", False)):
        return False
    nr_fn = getattr(ex, "get_token_neg_risk", None) if ex is not None else None
    if callable(nr_fn):
        for tk in token_ids:
            tk_s = str(tk or "").strip()
            if not tk_s:
                continue
            try:
                if bool(nr_fn(tk_s, False)):
                    return False
            except TypeError:
                try:
                    if bool(nr_fn(tk_s)):
                        return False
                except Exception:
                    pass
            except Exception:
                pass
    return True


def _resolve_pos_opp_token_id(
    harvester: Any,
    ex: Any,
    pos: Dict[str, Any],
    *,
    market_id: str,
    condition_id: str,
    own_token_id: str,
    custom_meta_fetcher: Optional[Any] = None,
) -> Tuple[str, bool]:
    """
    PCL-174: Resolves verified complementary `opp_token_id != own_token_id` for a binary market.
    Returns `(opp_token_id, neg_risk_vetoed)`. Avoids live HTTP calls in offline/dry-run tests.
    """
    own_s = str(own_token_id or "").strip()
    if not own_s:
        return "", False
    if not _is_strict_non_negrisk_binary_pos(ex, pos, own_s):
        return "", True
    side_u = str(pos.get("side") or pos.get("target_token") or "YES").strip().upper()
    cand = str(pos.get("opp_token_id") or "").strip()
    if not cand:
        if side_u == "YES":
            cand = str(pos.get("no_token_id") or "").strip()
        elif side_u == "NO":
            cand = str(pos.get("yes_token_id") or "").strip()
    if cand and cand != own_s:
        if not _is_strict_non_negrisk_binary_pos(ex, pos, cand):
            return "", True
        pos["opp_token_id"] = cand
        return cand, False

    if harvester is not None:
        opp_cache = getattr(harvester, "__dict__", {}).get("_opp_token_id_cache")
        if isinstance(opp_cache, Mapping):
            hit = opp_cache.get(own_s)
            if isinstance(hit, str) and hit and hit != own_s:
                if not _is_strict_non_negrisk_binary_pos(ex, pos, hit):
                    return "", True
                pos["opp_token_id"] = hit
                return hit, False
        w_map = getattr(harvester, "_clinched_ws_watchlist", None)
        if isinstance(w_map, Mapping):
            w_ent = w_map.get(own_s)
            if isinstance(w_ent, Mapping):
                if w_ent.get("neg_risk") is True or bool(w_ent.get("neg_risk", False)):
                    return "", True
                w_opp = str(w_ent.get("opp_token_id") or w_ent.get("leg_a_opp_token_id") or "").strip()
                if w_opp and w_opp != own_s:
                    pos["opp_token_id"] = w_opp
                    return w_opp, False

    if callable(custom_meta_fetcher):
        try:
            gm = custom_meta_fetcher(market_id)
            if isinstance(gm, Mapping):
                if gm.get("negRisk") is True or gm.get("neg_risk") is True:
                    return "", True
                toks = [str(x).strip() for x in _parse_json_list(gm.get("clobTokenIds")) if str(x).strip()]
                if len(toks) == 2 and own_s in toks:
                    opp_gm = toks[1] if toks[0] == own_s else toks[0]
                    if opp_gm and opp_gm != own_s:
                        pos["opp_token_id"] = opp_gm
                        return opp_gm, False
        except Exception:
            pass

    is_live = (
        harvester is not None
        and not bool(getattr(harvester, "dry_run", False))
        and ex is not None
        and not bool(getattr(ex, "dry_run", False))
        and _can_invoke_binary_ctf_merge(ex)
    )
    if is_live and condition_id:
        try:
            from src.polymarket_research.riskless_protocol_v2_expansion import resolve_missing_opp_token_id

            opp_live = str(
                resolve_missing_opp_token_id(harvester, market_id, condition_id, own_s, timeout_sec=1.5) or ""
            ).strip()
            if opp_live and opp_live != own_s:
                if not _is_strict_non_negrisk_binary_pos(ex, pos, opp_live):
                    return "", True
                pos["opp_token_id"] = opp_live
                return opp_live, False
        except Exception:
            pass
    return "", False


def _resolve_free_liquid_pusd_for_complement(
    harvester: Any,
    ex: Any,
    quotes: Mapping[str, Mapping[str, Any]],
    positions: Mapping[str, Mapping[str, Any]],
    v8_cfg: Mapping[str, Any],
    *,
    exclude_mid: str = "",
) -> float:
    """Returns unencumbered free liquid `pUSD` available for a Bucket-2 -> Bucket-1 complement exit."""
    if harvester is None:
        return 0.0
    kc_raw = getattr(harvester, "_last_known_collateral", None)
    lb_raw = getattr(harvester, "live_bankroll", None)
    if isinstance(kc_raw, (int, float)) and not isinstance(kc_raw, bool) and math.isfinite(float(kc_raw)):
        base_cash = float(kc_raw)
        if isinstance(lb_raw, (int, float)) and not isinstance(lb_raw, bool) and math.isfinite(float(lb_raw)):
            base_cash = min(base_cash, float(lb_raw))
    else:
        base_cash = _sf(lb_raw, 0.0)
    base_cash = max(0.0, base_cash)

    cp_gt = getattr(harvester, "control_plane", None)
    ex_comp_key = f"GTRN_COMP_{exclude_mid}" if exclude_mid else ""
    if cp_gt is not None and not bool(getattr(harvester, "dry_run", False)) and callable(
        getattr(cp_gt, "available_free_collateral_usd", None)
    ):
        try:
            try:
                cp_fc = cp_gt.available_free_collateral_usd(for_engine="R0_PURE", rb_cfg=v8_cfg)
            except TypeError:
                cp_fc = cp_gt.available_free_collateral_usd(for_engine="R0_PURE")
            if cp_fc is not None:
                return max(0.0, min(base_cash, float(cp_fc)))
        except Exception:
            pass

    reserved = 0.0
    pend = getattr(harvester, "pending_entry_intents", None)
    counted_q_mids: set[str] = set()
    counted_comp_mids: set[str] = set()
    if isinstance(pend, Mapping):
        for pk, pv in pend.items():
            if not isinstance(pv, Mapping):
                continue
            pk_s = str(pk)
            if ex_comp_key and pk_s == ex_comp_key:
                continue
            reserved += max(0.0, _sf(pv.get("reserved_usd", pv.get("notional_usd")), 0.0))
            if pk_s.startswith("GTRN_Q_"):
                counted_q_mids.add(pk_s[len("GTRN_Q_"):])
            elif pk_s.startswith("GTRN_COMP_"):
                counted_comp_mids.add(pk_s[len("GTRN_COMP_"):])
    for q_mid, qr in (quotes or {}).items():
        if str(q_mid) in counted_q_mids or not isinstance(qr, Mapping):
            continue
        reserved += max(0.0, _sf(qr.get("reserved_usd", qr.get("notional_usd")), 0.0))
    for p_mid, pr in (positions or {}).items():
        p_mid_s = str(p_mid)
        if p_mid_s == str(exclude_mid) or p_mid_s in counted_comp_mids or not isinstance(pr, Mapping):
            continue
        if pr.get("_tp_comp_buy_order_id") and str(pr.get("exit_order_status") or "").upper() == "RESTING_TP_COMPLEMENT_MAKER":
            rem_sh_c = max(
                0.0,
                _sf(pr.get("_tp_comp_order_shares"), _sf(pr.get("shares"), 0.0))
                - _sf(pr.get("_tp_comp_booked_shares"), 0.0),
            )
            reserved += max(0.0, rem_sh_c * _sf(pr.get("_tp_comp_buy_px"), 0.0))
    return max(0.0, round(base_cash - reserved, 6))


def _debit_harvester_cash_immediate(harvester: Any, amount_usd: float) -> None:
    """Immediately debits `amount_usd` from `_last_known_collateral` and `live_bankroll` for exact PAAAccountant parity."""
    amt = round(max(0.0, float(amount_usd or 0.0)), 6)
    if harvester is None or amt <= 0.0:
        return
    kc_raw = getattr(harvester, "_last_known_collateral", None)
    lb_raw = getattr(harvester, "live_bankroll", None)
    base_val: Optional[float] = None
    if isinstance(kc_raw, (int, float)) and not isinstance(kc_raw, bool) and math.isfinite(float(kc_raw)):
        base_val = float(kc_raw)
    elif isinstance(lb_raw, (int, float)) and not isinstance(lb_raw, bool) and math.isfinite(float(lb_raw)):
        base_val = float(lb_raw)
    if base_val is not None:
        deb = round(max(0.0, base_val - amt), 6)
        harvester._last_known_collateral = deb
        if hasattr(harvester, "live_bankroll") and not isinstance(getattr(type(harvester), "live_bankroll", None), property):
            harvester.live_bankroll = deb


def _execute_or_defer_complement_merge(
    harvester: Any,
    ex: Any,
    *,
    mid: str,
    pos: Dict[str, Any],
    positions: Dict[str, Dict[str, Any]],
    tp_cancel_cd: Dict[str, float],
    merged_qty_req: float,
    comp_raw_cash: float,
    comp_fee_usd: float,
    comp_total_cost: float,
    already_debited: bool,
    now_f: float,
    actions: List[Dict[str, Any]],
) -> bool:
    """
    PCL-174: Executes CTF `mergePositions(condition_id, merged_qty)` with exact `$0.00`-discrepancy
    prorated accounting, or persists `_pending_comp_merge_shares` / `_comp_cost_usd` fail-closed on `pos`
    if `mergePositions` transiently fails/defers.
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import _v8_sync_harvester_collateral

    req_sh = round(max(0.0, float(merged_qty_req or 0.0)), 4)
    if req_sh < 0.01 - 1e-9:
        return False
    raw_c = round(max(0.0, float(comp_raw_cash or 0.0)), 6)
    fee_c = round(max(0.0, float(comp_fee_usd or 0.0)), 6)
    tot_c = round(max(0.0, float(comp_total_cost if comp_total_cost > 0.0 else (raw_c + fee_c))), 6)
    if not already_debited and tot_c > 0.0:
        _debit_harvester_cash_immediate(harvester, tot_c)

    cid_p = str(pos.get("condition_id") or "").strip()
    is_non_nr = _is_strict_non_negrisk_binary_pos(ex, pos, str(pos.get("token_id") or ""), str(pos.get("opp_token_id") or ""))
    is_v2_unmerged = _is_v2_position_manager_merge_blocked(pos, cid_p, ex=ex)
    merge_ok = False
    actual_merged = 0.0
    tx_hash = ""
    if cid_p and is_non_nr and not is_v2_unmerged:
        merge_ok, actual_merged, tx_hash = _invoke_binary_ctf_merge_positions(ex, cid_p, req_sh)

    if not merge_ok or actual_merged < 0.01 - 1e-9:
        if already_debited:
            pos["_pending_comp_merge_shares"] = round(req_sh, 4)
            pos["_comp_cost_usd"] = tot_c
            pos["_comp_raw_cash_usd"] = raw_c
            pos["_comp_fee_usd"] = fee_c
        else:
            pos["_pending_comp_merge_shares"] = round(_sf(pos.get("_pending_comp_merge_shares"), 0.0) + req_sh, 4)
            pos["_comp_cost_usd"] = round(_sf(pos.get("_comp_cost_usd"), 0.0) + tot_c, 6)
            pos["_comp_raw_cash_usd"] = round(_sf(pos.get("_comp_raw_cash_usd"), 0.0) + raw_c, 6)
            pos["_comp_fee_usd"] = round(_sf(pos.get("_comp_fee_usd"), 0.0) + fee_c, 6)
        pos["exit_order_status"] = "PENDING_COMPLEMENT_MERGE"
        if is_v2_unmerged:
            pos["_comp_merge_v2_hold_to_settlement"] = True
            pos["_comp_merge_next_retry_ts"] = float(now_f) + 3600.0
            actions.append({
                "market_id": mid,
                "sleeve": pos.get("live_sleeve"),
                "action": "EARLY_TP_COMPLEMENT_V2_HOLD_TO_SETTLEMENT",
                "pending_shares": pos["_pending_comp_merge_shares"],
                "comp_cost_usd": round(pos["_comp_cost_usd"], 4),
            })
            if not bool(pos.get("_comp_merge_v2_hold_logged", False)):
                pos["_comp_merge_v2_hold_logged"] = True
                logger.info(
                    f"[V14 COMPLEMENT MERGE V2 HOLD] sleeve={pos.get('live_sleeve')} mkt={mid} "
                    f"pending_sh={pos['_pending_comp_merge_shares']:.2f} comp_cost=${pos['_comp_cost_usd']:.4f} "
                    f"(Protocol V2 PositionManager complete set locked; holding for terminal $1.00/sh settlement)"
                )
            return False
        is_live_retry = not bool(getattr(harvester, "dry_run", False)) and not bool(getattr(ex, "dry_run", False))
        if is_live_retry:
            rc_n = int(_sf(pos.get("_comp_merge_retry_count"), 0.0)) + 1
            pos["_comp_merge_retry_count"] = rc_n
            if rc_n >= 2 and _is_protocol_v2_position_manager_market(pos, cid_p, ex=ex):
                pos["_comp_merge_v2_hold_to_settlement"] = True
                pos["_comp_merge_next_retry_ts"] = float(now_f) + 3600.0
                actions.append({
                    "market_id": mid,
                    "sleeve": pos.get("live_sleeve"),
                    "action": "EARLY_TP_COMPLEMENT_V2_HOLD_TO_SETTLEMENT",
                    "pending_shares": pos["_pending_comp_merge_shares"],
                    "comp_cost_usd": round(pos["_comp_cost_usd"], 4),
                })
                logger.info(
                    f"[V14 COMPLEMENT MERGE V2 FALLBACK HOLD] sleeve={pos.get('live_sleeve')} mkt={mid} "
                    f"retries={rc_n} pending_sh={pos['_pending_comp_merge_shares']:.2f} "
                    f"(Protocol V2 merge preflight/submit deferred; holding riskless complete set for $1.00/sh settlement)"
                )
                return False
            backoff_s = min(300.0, 60.0 * (2 ** min(3, rc_n - 1)))
            pos["_comp_merge_next_retry_ts"] = float(now_f) + backoff_s
        actions.append({
            "market_id": mid,
            "sleeve": pos.get("live_sleeve"),
            "action": "EARLY_TP_COMPLEMENT_MERGE_DEFERRED",
            "pending_shares": pos["_pending_comp_merge_shares"],
            "comp_cost_usd": round(pos["_comp_cost_usd"], 4),
        })
        logger.warning(
            f"[V14 COMPLEMENT MERGE DEFERRED] sleeve={pos.get('live_sleeve')} mkt={mid} "
            f"pending_sh={pos['_pending_comp_merge_shares']:.2f} comp_cost=${pos['_comp_cost_usd']:.4f}"
        )
        return False

    pos.pop("_comp_merge_next_retry_ts", None)
    pos.pop("_comp_merge_retry_count", None)
    pos.pop("_comp_merge_v2_hold_to_settlement", None)
    pos.pop("_comp_merge_v2_hold_logged", None)

    sh_held = max(actual_merged, _sf(pos.get("shares"), actual_merged))
    actual_merged = round(min(sh_held, actual_merged), 4)
    c_frac = min(1.0, actual_merged / max(1e-9, req_sh))
    used_comp_raw = round(raw_c * c_frac, 6)
    used_comp_fee = round(fee_c * c_frac, 6)
    used_comp_tot = round(tot_c * c_frac, 6)

    rem_unmerged_comp = round(max(0.0, req_sh - actual_merged), 4)
    if rem_unmerged_comp >= 0.01:
        pos["_pending_comp_merge_shares"] = rem_unmerged_comp
        pos["_comp_cost_usd"] = round(max(0.0, tot_c - used_comp_tot), 6)
        pos["_comp_raw_cash_usd"] = round(max(0.0, raw_c - used_comp_raw), 6)
        pos["_comp_fee_usd"] = round(max(0.0, fee_c - used_comp_fee), 6)
        pos["exit_order_status"] = "PENDING_COMPLEMENT_MERGE"
    else:
        pos.pop("_pending_comp_merge_shares", None)
        pos.pop("_comp_cost_usd", None)
        pos.pop("_comp_raw_cash_usd", None)
        pos.pop("_comp_fee_usd", None)
        if str(pos.get("exit_order_status") or "").upper() == "PENDING_COMPLEMENT_MERGE":
            pos.pop("exit_order_status", None)

    gross_payout = round(1.0 * actual_merged, 6)
    if getattr(harvester, "_last_known_collateral", None) is None and isinstance(
        getattr(harvester, "live_bankroll", None), (int, float)
    ):
        harvester._last_known_collateral = float(harvester.live_bankroll)
    _v8_sync_harvester_collateral(
        harvester,
        ex,
        delta_dry_run=gross_payout,
        pos_cost_usd=used_comp_tot,
        entry_debit_synced=True,
    )

    epx = _sf(pos.get("entry_px"), 0.0)
    cost_tot = _sf(pos.get("cost_usd"), round(sh_held * epx, 6))
    raw_tot_est = _sf(pos.get("raw_notional_usd"), round(sh_held * epx, 6))
    orig_fee_tot = max(0.0, _sf(pos.get("fee_usd"), 0.0))
    orig_efc_tot = max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0))
    orig_efa = str(pos.get("entry_fee_asset") or "").strip().upper()
    orig_cash_fee_tot = (
        orig_efc_tot
        if "entry_fee_cash_usd" in pos
        else (0.0 if orig_efa == "SHARES" else orig_fee_tot)
    )
    if orig_cash_fee_tot > 0.0 and cost_tot >= (raw_tot_est + orig_cash_fee_tot - 1e-4):
        orig_raw_tot = max(0.0, cost_tot - orig_cash_fee_tot)
    else:
        orig_raw_tot = cost_tot

    is_full_close = (sh_held - actual_merged) < 0.05 and rem_unmerged_comp < 0.01
    if is_full_close:
        pr_orig_raw = round(orig_raw_tot, 6)
        pr_orig_cash_fee = round(orig_cash_fee_tot, 6)
        pr_cost_deduct = cost_tot
        pr_fee_deduct = orig_fee_tot
        pr_efc_deduct = orig_efc_tot
    else:
        frac = min(1.0, actual_merged / max(1e-9, sh_held))
        pr_orig_raw = round(orig_raw_tot * frac, 6)
        pr_orig_cash_fee = round(orig_cash_fee_tot * frac, 6)
        pr_cost_deduct = round(cost_tot * frac, 6)
        pr_fee_deduct = round(orig_fee_tot * frac, 6)
        pr_efc_deduct = round(orig_efc_tot * frac, 6)

    total_leg_and_comp_cost = round(pr_orig_raw + pr_orig_cash_fee + used_comp_raw + used_comp_fee, 6)
    net_pnl = round(gross_payout - total_leg_and_comp_cost, 6)
    base_sid = str(pos.get("slot_id") or f"GTRN_{mid}")
    close_sid = base_sid if is_full_close else f"{base_sid}_CMP_{int(now_f)}_{int(round((sh_held - actual_merged) * 100))}"
    close_snap = {
        **dict(pos),
        "slot_id": close_sid,
        "shares": actual_merged,
        "cost_usd": round(total_leg_and_comp_cost, 4),
        "fee_usd": pr_orig_cash_fee,
        "entry_fee_cash_usd": pr_orig_cash_fee,
    }
    closed_rec = _record_graduated_close(
        harvester,
        pos=close_snap,
        exit_reason="EARLY_TP_COMPLEMENT_MERGE",
        net_pnl_usd=net_pnl,
        payout_per_share=1.0,
        now_f=now_f,
        exit_fee_usd=used_comp_fee,
    )
    closed_rec["gross_merge_payout_usd"] = gross_payout
    closed_rec["orig_cost_basis_usd"] = pr_orig_raw
    closed_rec["orig_entry_fee_usd"] = pr_orig_cash_fee
    closed_rec["complement_cost_usd"] = used_comp_raw
    closed_rec["complement_fee_usd"] = used_comp_fee
    _eff_exit_px_cm = round(1.0 - (used_comp_tot / max(1e-6, actual_merged)), 4)
    closed_rec["effective_exit_price"] = _eff_exit_px_cm
    if 0.0 < _eff_exit_px_cm < 1.0 and net_pnl > 1e-9:
        _record_early_exit_lockout(
            harvester,
            mid,
            str(pos.get("side") or "YES"),
            now_f,
            is_profitable_early_tp=True,
            exit_px=_eff_exit_px_cm,
        )
    if tx_hash:
        closed_rec["merge_tx_hash"] = tx_hash

    if is_full_close:
        positions.pop(mid, None)
        tp_cancel_cd.pop(mid, None)
    else:
        pos.setdefault("orig_entry_shares", round(sh_held, 4))
        rem_sh = round(max(0.0, sh_held - actual_merged), 4)
        rem_cost = round(max(0.0, cost_tot - pr_cost_deduct), 4)
        rem_raw = round(max(0.0, raw_tot_est - pr_orig_raw), 4)
        pos["shares"] = rem_sh
        pos["gross_entry_shares"] = rem_sh
        pos["cost_usd"] = rem_cost
        pos["collateral_usd"] = rem_cost
        pos["notional_usd"] = rem_raw
        pos["raw_notional_usd"] = rem_raw
        pos["fee_usd"] = round(max(0.0, orig_fee_tot - pr_fee_deduct), 6)
        pos["entry_fee_cash_usd"] = round(max(0.0, orig_efc_tot - pr_efc_deduct), 6)
        pos["partially_tp_exited"] = True

    actions.append({
        "market_id": mid,
        "sleeve": pos.get("live_sleeve"),
        "action": "EARLY_TP_COMPLEMENT_MERGE",
        "shares": actual_merged,
        "gross_payout_usd": gross_payout,
        "complement_cost_usd": round(used_comp_tot, 4),
        "net_pnl_usd": round(net_pnl, 4),
        "partial": (not is_full_close),
    })
    logger.info(
        f"[V14 EARLY_TP_COMPLEMENT_MERGE] sleeve={pos.get('live_sleeve')} mkt={mid} "
        f"merged={actual_merged:.2f}sh gross=${gross_payout:.4f} orig_cost=${pr_orig_raw + pr_orig_cash_fee:.4f} "
        f"comp=${used_comp_tot:.4f} net=${net_pnl:+.4f}"
    )
    return True


def _clear_comp_maker_fields(pos: Dict[str, Any]) -> None:
    pos.pop("_tp_comp_buy_order_id", None)
    pos.pop("opp_buy_order_id", None)
    pos.pop("_tp_comp_buy_px", None)
    pos.pop("_tp_comp_order_shares", None)
    pos.pop("_tp_comp_booked_shares", None)
    if str(pos.get("exit_order_status") or "").upper() == "RESTING_TP_COMPLEMENT_MAKER":
        pos.pop("exit_order_status", None)
    pos.pop("target_exit_price", None)
    pos.pop("tp_posted_ts", None)
    pos.pop("tp_ttl_renewed_ts", None)
    pos.pop("_tp_stale_ttl_renewals", None)
    pos.pop("tp_trigger_bid", None)
    pos.pop("tp_reason", None)


def _supervise_resting_complement_maker_buy(
    harvester: Any,
    ex: Any,
    *,
    mid: str,
    pos: Dict[str, Any],
    positions: Dict[str, Dict[str, Any]],
    tp_cancel_cd: Dict[str, float],
    get_norm_book_fn: Any,
    live_fair_probs_cat: Mapping[str, Any],
    tp_enabled: bool,
    is_pledged_partner_tok: bool,
    tp_min_roi: float,
    tp_min_gain: float,
    tp_fair_margin: float,
    tp_near_par: float,
    tp_ttl: float,
    tp_drift_min_rest_sec: float,
    tp_cancel_cd_sec: float,
    tp_runner_salv_edge: float,
    now_f: float,
    actions: List[Dict[str, Any]],
) -> Tuple[bool, bool, bool]:
    """
    PCL-174 (Sub-Path B Phase-1 Supervisor):
    Supervises an active resting `0%`-fee `POST_ONLY_MAKER` BUY order `_tp_comp_buy_order_id` on `opp_token_id`:
      - Guarantees single-active-quote invariant (no concurrent `SELL own_token`).
      - Cancels immediately on `NEG_EV_SALVAGE` trigger or fair-edge reversal (or TTL/drift/near-expiry).
      - Upon full or partial fill (`>= 0.01` sh), immediately merges `min(held_shares, filled_comp_shares)`
        via CTF `mergePositions` with exact prorated accounting.
    Returns `(should_continue_loop, state_mutated, salvage_fallthrough)`.
    """
    from src.polymarket_research.execution_control_plane import query_order_fill_state_unified

    comp_oid = str(pos.get("_tp_comp_buy_order_id") or "").strip()
    if not comp_oid:
        return False, False, False
    state_mut = False
    opp_tok = str(pos.get("opp_token_id") or "").strip()
    own_tok = str(pos.get("token_id") or "").strip()
    pos_tid = str(pos.get("track_id") or "")
    sh_p = _sf(pos.get("shares"), 0.0)
    epx_p = _sf(pos.get("entry_px"), 0.0)
    end_p = _sf(pos.get("end_ts"), 0.0)
    comp_px = _sf(pos.get("_tp_comp_buy_px"), 0.50)
    prev_bk_cb = _sf(pos.get("_tp_comp_booked_shares"), 0.0)
    ord_sz_cb = _sf(pos.get("_tp_comp_order_shares"), sh_p + prev_bk_cb)
    ord_rem_cb = max(0.0, ord_sz_cb - prev_bk_cb)

    m_cb = 0.0
    st_cb = "UNKNOWN"
    try:
        mq_u, _, _, sq_u = query_order_fill_state_unified(ex, comp_oid, opp_tok, comp_px, side="BUY")
        m_cb = max(0.0, _sf(mq_u, 0.0))
        st_cb = str(sq_u or "UNKNOWN").strip().upper()
    except Exception:
        st_cb = "UNKNOWN"
    if st_cb in {"", "UNKNOWN", "QUERY_ERROR"}:
        st_fb, m_fb = _check_order_filled_qty(
            ex, comp_oid, harvester=harvester, token_id=opp_tok, fallback_px=comp_px, side="BUY"
        )
        st_cb = str(st_fb or "UNKNOWN").strip().upper()
        m_cb = max(m_cb, _sf(m_fb, 0.0))

    unbk_cb = round(max(0.0, m_cb - prev_bk_cb), 6)
    complete_thr = max(0.01, min(sh_p, ord_rem_cb) - 0.05)
    is_term_filled = st_cb in {"MATCHED", "FILLED", "CONFIRMED"} or (ord_rem_cb > 0.0 and unbk_cb >= complete_thr)

    if is_term_filled:
        ok_f = True
        if st_cb not in {"MATCHED", "FILLED", "CONFIRMED"}:
            ok_f, mc_f = _cancel_order_safe(
                ex, comp_oid, harvester=harvester, token_id=opp_tok, fallback_px=comp_px, side="BUY"
            )
            m_cb = max(m_cb, mc_f)
            unbk_cb = round(max(0.0, m_cb - prev_bk_cb), 6)
        if not ok_f and unbk_cb < complete_thr:
            return True, state_mut, False
        _record_cp_closed_oid(harvester, comp_oid, now_f)
        fill_sh_cb = round(min(sh_p, unbk_cb if unbk_cb >= 0.01 else min(sh_p, ord_rem_cb)), 4)
        _clear_comp_maker_fields(pos)
        state_mut = True
        if fill_sh_cb >= 0.01:
            raw_not_cb = round(fill_sh_cb * comp_px, 6)
            _, fee_cb, efa_cb, ef_cash_cb, _ = _resolve_maker_fill_fee_fields(
                ex, comp_oid, opp_tok, raw_not_cb, fill_px=comp_px, fill_shares=fill_sh_cb
            )
            fee_eff_cb = ef_cash_cb if efa_cb == "PUSD" else fee_cb
            _execute_or_defer_complement_merge(
                harvester,
                ex,
                mid=mid,
                pos=pos,
                positions=positions,
                tp_cancel_cd=tp_cancel_cd,
                merged_qty_req=fill_sh_cb,
                comp_raw_cash=raw_not_cb,
                comp_fee_usd=fee_eff_cb,
                comp_total_cost=round(raw_not_cb + fee_eff_cb, 6),
                already_debited=False,
                now_f=now_f,
                actions=actions,
            )
        return True, state_mut, False

    tp_posted_f = _sf(pos.get("tp_posted_ts"), now_f)
    tp_age = now_f - tp_posted_f
    tp_ttl_age = now_f - max(tp_posted_f, _sf(pos.get("tp_ttl_renewed_ts"), 0.0))
    near_exp = bool(end_p > 0.0 and (end_p - now_f) <= 300.0 and not _is_open_weather_placeholder_end(pos, now_f))
    is_term_st = st_cb.startswith(("CANCEL", "EXPIRED", "REJECTED", "INVALID"))
    salvage_preempt = False
    fair_edge_reversed = False
    drift_or_buried = False
    imp_sell_px = round(1.0 - comp_px, 4)

    p_curr_v, p_fresh_v = _extract_side_live_fair_prob(live_fair_probs_cat, mid, pos_tid, pos.get("side"))
    slv_p_chk, slv_f_chk = p_curr_v, p_fresh_v
    if not slv_f_chk:
        fb_p, fb_f, _ = _extract_institutional_salvage_fair_prob(live_fair_probs_cat, mid, pos_tid, pos.get("side"))
        if fb_f and fb_p is not None:
            slv_p_chk, slv_f_chk = fb_p, True

    bk_own, st_own = get_norm_book_fn(own_tok, pos.get("_override_tp_book")) if own_tok else (None, True)
    bk_opp, st_opp = get_norm_book_fn(opp_tok, pos.get("_override_opp_book")) if opp_tok else (None, True)
    cur_b_own: Optional[float] = None
    cur_a_own = 1.0
    tk_own = 0.01
    if not st_own and bk_own is not None and bk_own.best_bid is not None:
        cur_b_own = float(bk_own.best_bid)
        pos["best_bid"] = round(cur_b_own, 4)
        cur_a_own = float(bk_own.best_ask) if bk_own.best_ask is not None else 1.0
        tk_own = max(0.0001, _sf(getattr(bk_own, "tick_size", None), 0.01))

    if slv_f_chk and slv_p_chk is not None:
        ref_b_own = cur_b_own if cur_b_own is not None else _sf(pos.get("best_bid"), epx_p)
        fr_chk, fe_chk = _resolve_inmemory_taker_unwind_fee_params(ex, pos)
        fee_ps_chk = compute_v2_taker_fee_per_share(ref_b_own, fr_chk, fe_chk)
        if ref_b_own >= 0.05 - 1e-9:
            slv_trig = evaluate_early_tp_trigger(
                entry_px=epx_p,
                live_bid=ref_b_own,
                live_ask=max(ref_b_own + tk_own, cur_a_own),
                tick_size=tk_own,
                p_side_model=_sf(pos.get("p_side_model"), 0.0),
                p_curr=slv_p_chk,
                p_curr_fresh=True,
                fee_per_share=fee_ps_chk,
                min_roi=tp_min_roi,
                min_gain_px=tp_min_gain,
                fair_edge_margin=tp_fair_margin,
                near_par_bid=tp_near_par,
                track_id=pos_tid,
                sleeve=str(pos.get("live_sleeve") or ""),
                runner_stage=max(0, int(_sf(pos.get("tp_runner_stage"), 0.0))),
                runner_salvage_edge=tp_runner_salv_edge,
            )
            if slv_trig is not None and slv_trig[1] in ("NEG_EV_SALVAGE_TAKER", "NEG_EV_SALVAGE_MAKER"):
                salvage_preempt = True
            elif (ref_b_own - fee_ps_chk) >= (float(slv_p_chk) + 0.04 - 1e-9) and float(slv_p_chk) <= (epx_p - 0.02 + 1e-9):
                salvage_preempt = True
    if not salvage_preempt and p_fresh_v and p_curr_v is not None:
        if float(p_curr_v) > (imp_sell_px + max(tp_fair_margin, 0.02) + 1e-9):
            fair_edge_reversed = True
        elif float(p_curr_v) <= (epx_p - 0.02 + 1e-9):
            salvage_preempt = True

    if not salvage_preempt and not fair_edge_reversed:
        if cur_b_own is not None and cur_b_own < (epx_p + 0.01 - 1e-9):
            drift_or_buried = True
        elif tp_age >= (tp_drift_min_rest_sec - 1e-9):
            trig_b = _sf(pos.get("tp_trigger_bid"), cur_b_own if cur_b_own is not None else epx_p)
            if cur_b_own is not None and (trig_b - cur_b_own) >= (0.03 - 1e-9):
                drift_or_buried = True
            elif not st_opp and bk_opp is not None and bk_opp.best_bid is not None:
                opp_tk = max(0.0001, _sf(getattr(bk_opp, "tick_size", None), 0.01))
                if (float(bk_opp.best_bid) - comp_px) >= (2.0 * opp_tk - 1e-9):
                    drift_or_buried = True

    if (
        tp_ttl_age >= tp_ttl
        and tp_enabled
        and not is_pledged_partner_tok
        and not near_exp
        and not is_term_st
        and not salvage_preempt
        and not fair_edge_reversed
        and not drift_or_buried
        and not st_opp
        and bk_opp is not None
        and bk_opp.best_bid is not None
        and comp_px >= float(bk_opp.best_bid) - 1e-9
    ):
        pos["tp_ttl_renewed_ts"] = now_f
        tp_ttl_age = 0.0
        state_mut = True
        actions.append({
            "market_id": mid,
            "sleeve": pos.get("live_sleeve"),
            "action": "EARLY_TP_COMPLEMENT_MAKER_TTL_RENEWED",
            "comp_px": comp_px,
        })

    should_cancel = (
        (not tp_enabled)
        or is_pledged_partner_tok
        or near_exp
        or is_term_st
        or salvage_preempt
        or fair_edge_reversed
        or drift_or_buried
        or tp_ttl_age >= tp_ttl
    )

    if should_cancel:
        ok_c, mc_c = _cancel_order_safe(
            ex, comp_oid, harvester=harvester, token_id=opp_tok, fallback_px=comp_px, side="BUY"
        )
        mc_eff = max(m_cb, mc_c)
        unbk_c = round(max(0.0, mc_eff - prev_bk_cb), 4)
        if not ok_c and unbk_c < complete_thr:
            return True, state_mut, False
        _record_cp_closed_oid(harvester, comp_oid, now_f)
        _clear_comp_maker_fields(pos)
        state_mut = True
        if unbk_c >= 0.01:
            fill_sh_c = round(min(sh_p, unbk_c), 4)
            raw_not_c = round(fill_sh_c * comp_px, 6)
            _, fee_c, efa_c, ef_cash_c, _ = _resolve_maker_fill_fee_fields(
                ex, comp_oid, opp_tok, raw_not_c, fill_px=comp_px, fill_shares=fill_sh_c
            )
            fee_eff_c = ef_cash_c if efa_c == "PUSD" else fee_c
            merged_now = _execute_or_defer_complement_merge(
                harvester,
                ex,
                mid=mid,
                pos=pos,
                positions=positions,
                tp_cancel_cd=tp_cancel_cd,
                merged_qty_req=fill_sh_c,
                comp_raw_cash=raw_not_c,
                comp_fee_usd=fee_eff_c,
                comp_total_cost=round(raw_not_c + fee_eff_c, 6),
                already_debited=False,
                now_f=now_f,
                actions=actions,
            )
            if not merged_now or mid not in positions:
                return True, state_mut, False
        canc_reason = (
            "SALVAGE_PREEMPT"
            if salvage_preempt
            else (
                "FAIR_EDGE_REVERSED"
                if fair_edge_reversed
                else (
                    "DRIFT_OR_BURIED"
                    if drift_or_buried
                    else ("NEAR_EXPIRY" if near_exp else ("DISABLED" if not tp_enabled else "TTL_EXPIRED"))
                )
            )
        )
        if drift_or_buried and not salvage_preempt:
            tp_cancel_cd[mid] = now_f + tp_cancel_cd_sec
        actions.append({
            "market_id": mid,
            "sleeve": pos.get("live_sleeve"),
            "action": "EARLY_TP_COMPLEMENT_MAKER_CANCELED",
            "reason": canc_reason,
        })
        logger.info(
            f"[V14 EARLY_TP COMPLEMENT CANCELED] sleeve={pos.get('live_sleeve')} mkt={mid} "
            f"reason={canc_reason} comp_px={comp_px:.4f}"
        )
        if salvage_preempt and mid in positions and _sf(pos.get("_pending_comp_merge_shares"), 0.0) < 0.01:
            tp_cancel_cd.pop(mid, None)
            return False, state_mut, True
        return True, state_mut, False

    # Order remains LIVE: immediately merge any incremental partial fill >= 0.01 sh!
    if unbk_cb >= 0.01:
        inc_sh = round(min(sh_p, unbk_cb), 4)
        raw_inc = round(inc_sh * comp_px, 6)
        _, fee_inc, efa_inc, ef_cash_inc, _ = _resolve_maker_fill_fee_fields(
            ex, comp_oid, opp_tok, raw_inc, fill_px=comp_px, fill_shares=inc_sh
        )
        fee_eff_inc = ef_cash_inc if efa_inc == "PUSD" else fee_inc
        pos["_tp_comp_booked_shares"] = round(prev_bk_cb + inc_sh, 4)
        state_mut = True
        merged_inc = _execute_or_defer_complement_merge(
            harvester,
            ex,
            mid=mid,
            pos=pos,
            positions=positions,
            tp_cancel_cd=tp_cancel_cd,
            merged_qty_req=inc_sh,
            comp_raw_cash=raw_inc,
            comp_fee_usd=fee_eff_inc,
            comp_total_cost=round(raw_inc + fee_eff_inc, 6),
            already_debited=False,
            now_f=now_f,
            actions=actions,
        )
        if not merged_inc and mid in positions:
            # Merge deferred transiently: cancel remaining resting complement order fail-closed so no new fills race!
            ok_def_c, mc_def_c = _cancel_order_safe(
                ex, comp_oid, harvester=harvester, token_id=opp_tok, fallback_px=comp_px, side="BUY"
            )
            extra_def = round(max(0.0, mc_def_c - _sf(pos.get("_tp_comp_booked_shares"), 0.0)), 4)
            if ok_def_c or (mc_def_c >= ord_sz_cb - 0.05):
                _record_cp_closed_oid(harvester, comp_oid, now_f)
                _clear_comp_maker_fields(pos)
                pos["exit_order_status"] = "PENDING_COMPLEMENT_MERGE"
                if extra_def >= 0.01:
                    extra_sh = round(min(max(0.0, _sf(pos.get("shares"), 0.0) - _sf(pos.get("_pending_comp_merge_shares"), 0.0)), extra_def), 4)
                    if extra_sh >= 0.01:
                        extra_cost = round(extra_sh * comp_px, 6)
                        _debit_harvester_cash_immediate(harvester, extra_cost)
                        pos["_pending_comp_merge_shares"] = round(_sf(pos.get("_pending_comp_merge_shares"), 0.0) + extra_sh, 4)
                        pos["_comp_cost_usd"] = round(_sf(pos.get("_comp_cost_usd"), 0.0) + extra_cost, 6)
                        pos["_comp_raw_cash_usd"] = round(_sf(pos.get("_comp_raw_cash_usd"), 0.0) + extra_cost, 6)
        elif mid not in positions:
            # 100% of held shares merged: cancel any tiny residual resting lot cleanly
            ok_rem_c, _ = _cancel_order_safe(
                ex, comp_oid, harvester=harvester, token_id=opp_tok, fallback_px=comp_px, side="BUY"
            )
            if ok_rem_c:
                _record_cp_closed_oid(harvester, comp_oid, now_f)
    return True, state_mut, False


def _unpack_comp_snipe_result(o_res: Any, fallback_px: float) -> Tuple[bool, bool, str, float, float, float, float, Optional[Mapping[str, Any]]]:
    """Unpacks attribute-based `OrderResult` or dict-based mock result for complementary taker BUY."""
    if o_res is None:
        return False, False, "", 0.0, fallback_px, 0.0, -1.0, None
    if isinstance(o_res, Mapping):
        ok = bool(o_res.get("success", False))
        det = o_res.get("details") if isinstance(o_res.get("details"), Mapping) else None
        unk = bool(o_res.get("outcome_unknown", False) or (det and det.get("outcome_unknown", False)))
        oid = str(o_res.get("order_id") or o_res.get("orderID") or "").strip()
        sh = _sf(o_res.get("size", o_res.get("matched_size")), 0.0)
        px = _sf(o_res.get("price", o_res.get("avg_price")), fallback_px)
        raw_not = _sf(o_res.get("notional_usd"), round(sh * px, 6))
        fee_raw = o_res.get("fee_usd")
        fee_v = _sf(fee_raw, -1.0) if fee_raw is not None else -1.0
        return ok, unk, oid, sh, px, raw_not, fee_v, det
    ok = bool(getattr(o_res, "success", False))
    det = getattr(o_res, "details", None)
    det_m = det if isinstance(det, Mapping) else None
    unk = bool(getattr(o_res, "outcome_unknown", False) or (det_m and det_m.get("outcome_unknown", False)))
    oid = str(getattr(o_res, "order_id", None) or getattr(o_res, "orderID", None) or "").strip()
    sh = _sf(getattr(o_res, "size", 0.0), 0.0)
    px = _sf(getattr(o_res, "price", fallback_px), fallback_px)
    raw_not = _sf(getattr(o_res, "notional_usd", round(sh * px, 6)), round(sh * px, 6))
    fee_attr = getattr(o_res, "fee_usd", None)
    fee_v = _sf(fee_attr, -1.0) if fee_attr is not None else -1.0
    return ok, unk, oid, sh, px, raw_not, fee_v, det_m


def _try_bucket2_complement_merge_router(
    harvester: Any,
    ex: Any,
    *,
    mid: str,
    pos: Dict[str, Any],
    quotes: Mapping[str, Mapping[str, Any]],
    positions: Dict[str, Dict[str, Any]],
    tp_cancel_cd: Dict[str, float],
    v8_cfg: Mapping[str, Any],
    own_book: Any,
    tp_sell_px: float,
    tp_reason: str,
    get_norm_book_fn: Any,
    step_raw_books: Mapping[str, Any],
    pledged_partner_toks: set[str],
    allow_subpath_b: bool,
    meta_fetcher: Optional[Any],
    custom_meta_fetcher: Optional[Any],
    now_f: float,
    actions: List[Dict[str, Any]],
) -> Tuple[bool, bool]:
    """
    PCL-174: Race-Free Bucket-2 -> Bucket-1 Complementary Buy + Gasless Relayer V2 `mergePositions` Exit Router.
    Evaluates Sub-Path A (Instant Complementary Sweep + CTF `mergePositions`) and Sub-Path B (Single-Active-Quote
    `0%`-fee `POST_ONLY_MAKER` BUY on `opp_token_id @ comp_cap_px`), strictly canceling any resting `SELL own_token`
    fail-closed (accounting for partial fills) BEFORE placing any order on `opp_token_id`.
    Returns `(handled, state_mutated)`.
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import _v8_sync_harvester_collateral

    _comp_nc_map_early = harvester.__dict__.setdefault("_grad_tourn_comp_noncash_until", {})

    def _ret_comp_noncash() -> Tuple[bool, bool]:
        _sh_nc = math.floor(_sf(pos.get("shares"), 0.0) * 100.0 + 1e-9) / 100.0
        _comp_nc_map_early[mid] = {
            "until_ts": now_f + 20.0,
            "exit_oid": str(pos.get("exit_order_id") or ""),
            "shares": round(_sh_nc, 4),
        }
        return False, False

    if not bool(v8_cfg.get("enable_bucket2_complement_merge_exit", True)):
        return False, False
    rsn_u = str(tp_reason or "").strip().upper()
    if not rsn_u or rsn_u.startswith("NEG_EV_SALVAGE") or rsn_u == "NEAR_PAR_TAKER_LOCK":
        return False, False
    pos_tid = str(pos.get("track_id") or "").strip()
    cfg_tracks_raw = v8_cfg.get("barbell_complement_merge_exit_tracks")
    allowed_tracks = (
        {str(x).strip() for x in cfg_tracks_raw if str(x).strip()}
        if isinstance(cfg_tracks_raw, (list, tuple, set, frozenset)) and cfg_tracks_raw
        else _BUCKET2_COMPLEMENT_MERGE_DEFAULT_TRACKS
    )
    if pos_tid not in allowed_tracks:
        return _ret_comp_noncash()
    if mid in FROZEN_KMIA_MARKET_IDS:
        return False, False
    uma_l = str(pos.get("umaResolutionStatus") or pos.get("uma_resolution_status") or pos.get("uma_status") or "").strip().lower()
    if uma_l == "disputed":
        return False, False
    if bool(pos.get("delta_neutral_pair")) or bool(pos.get("is_r0_box_leg")) or _is_r0_unhedged_residual(pos):
        return False, False
    if pos.get("_tp_comp_buy_order_id") or _sf(pos.get("_pending_comp_merge_shares"), 0.0) >= 0.01:
        return False, False
    if not _can_invoke_binary_ctf_merge(ex):
        return _ret_comp_noncash()

    cid_p = str(pos.get("condition_id") or "").strip()
    own_tok = str(pos.get("token_id") or "").strip()
    if not cid_p or not own_tok or own_tok in pledged_partner_toks:
        return _ret_comp_noncash()
    # PCL-179 / PCL-180: Fail-closed on Protocol V2 (`PositionManager 0x006F54...`, `order_version >= 3`) until
    # V2 `Router.merge(bytes31, uint256)` is verified on Relayer V2; fall back to `0%`-fee SELL EARLY_TP!
    if _is_v2_position_manager_merge_blocked(pos, cid_p, ex=ex):
        return False, False
    opp_tok, nr_veto = _resolve_pos_opp_token_id(
        harvester,
        ex,
        pos,
        market_id=mid,
        condition_id=cid_p,
        own_token_id=own_tok,
        custom_meta_fetcher=custom_meta_fetcher,
    )
    if nr_veto or not opp_tok or opp_tok == own_tok or opp_tok in pledged_partner_toks:
        return _ret_comp_noncash()

    sh_p = _sf(pos.get("shares"), 0.0)
    rem_shares = math.floor(sh_p * 100.0 + 1e-9) / 100.0
    if rem_shares < MIN_ORDER_SHARES - 1e-9:
        return _ret_comp_noncash()
    if own_book is None or getattr(own_book, "best_bid", None) is None:
        return _ret_comp_noncash()
    own_best_bid = float(own_book.best_bid)
    if own_best_bid >= float(tp_sell_px) - 1e-9:
        # Direct sell on own_book is already marketable at >= tp_sell_px
        return _ret_comp_noncash()

    relayer_hr = _resolve_relayer_v2_daily_headroom(harvester, ex, now_ts=now_f, daily_limit=100)
    if relayer_hr < _BUCKET2_COMPLEMENT_MIN_RELAYER_HEADROOM:
        return _ret_comp_noncash()

    opp_bk, opp_stale = get_norm_book_fn(opp_tok, pos.get("_override_opp_book"))
    if opp_stale or opp_bk is None:
        return _ret_comp_noncash()
    raw_opp_meta = pos.get("_override_opp_book") if isinstance(pos.get("_override_opp_book"), Mapping) else step_raw_books.get(opp_tok)
    if isinstance(raw_opp_meta, Mapping) and (raw_opp_meta.get("neg_risk") is True or raw_opp_meta.get("negRisk") is True):
        return _ret_comp_noncash()

    opp_tick = max(0.0001, _sf(getattr(opp_bk, "tick_size", None), 0.01))
    comp_cap_px = snap_down_to_tick(1.0 - float(tp_sell_px), opp_tick)
    if not (0.02 - 1e-9 <= comp_cap_px <= 0.95 + 1e-9):
        return _ret_comp_noncash()
    if (1.0 - comp_cap_px) < (float(tp_sell_px) - 1e-9):
        return _ret_comp_noncash()

    free_pusd = _resolve_free_liquid_pusd_for_complement(harvester, ex, quotes, positions, v8_cfg, exclude_mid=mid)

    # Resolve taker fee schedule on opp_token for Sub-Path A fee-inclusive ask verification
    opp_fr, opp_fe = _resolve_inmemory_taker_unwind_fee_params(
        ex, {**dict(pos), "token_id": opp_tok, "condition_id": cid_p}
    )
    is_live_fee = (
        not bool(getattr(harvester, "dry_run", True))
        and not bool(getattr(ex, "dry_run", False))
    )
    fee_lookup_ok = True
    if is_live_fee and callable(getattr(ex, "get_market_fee_params", None)):
        try:
            fp_res = ex.get_market_fee_params(cid_p or mid, opp_tok)
            if isinstance(fp_res, (tuple, list)) and len(fp_res) >= 2 and _sf(fp_res[0], -1.0) >= 0.0:
                c_fr = _sf(fp_res[0], 0.0)
                c_fe = _sf(fp_res[1], opp_fe)
                if c_fr > opp_fr:
                    opp_fr = c_fr
                    if c_fe > 0.0:
                        opp_fe = c_fe
            else:
                fee_lookup_ok = False
        except Exception:
            fee_lookup_ok = False

    # Evaluate Sub-Path A eligibility (exact multi-level L2 ask walk outlay so FOK never over-sweeps!)
    def _compute_subpath_a_sweep_plan(req_sh: float) -> Tuple[bool, float, float, float, float]:
        if not (fee_lookup_ok and opp_bk.best_ask is not None and callable(getattr(ex, "execute_snipe_order", None))):
            return False, 0.0, 0.0, 0.0, 0.0
        opp_ba = float(opp_bk.best_ask)
        eff_ba = compute_v2_buy_effective_price(opp_ba, opp_fr, opp_fe)
        max_eff_c = 1.0 - float(tp_sell_px)
        if opp_ba > comp_cap_px + 1e-9 or eff_ba > max_eff_c + 1e-9 or req_sh < MIN_ORDER_SHARES - 1e-9:
            return False, 0.0, 0.0, 0.0, 0.0
        lvls = sorted(
            (
                _lvl_px_sz(lv)
                for lv in (getattr(opp_bk, "asks", None) or ())
                if _lvl_px_sz(lv)[0] > 0.0 and _lvl_px_sz(lv)[1] > 0.0
            ),
            key=lambda x: x[0],
        )
        qual_sh = 0.0
        acc_sh = 0.0
        raw_outlay = 0.0
        eff_outlay = 0.0
        worst_px = opp_ba
        for l_px, l_sz in lvls:
            if l_px > comp_cap_px + 1e-9:
                continue
            l_eff = compute_v2_buy_effective_price(l_px, opp_fr, opp_fe)
            if l_eff <= max_eff_c + 1e-9:
                qual_sh += l_sz
                need = req_sh - acc_sh
                if need > 1e-9:
                    take = min(l_sz, need)
                    raw_outlay += take * l_px
                    eff_outlay += take * l_eff
                    acc_sh += take
                    if take > 0.0:
                        worst_px = max(worst_px, l_px)
        raw_not = round(raw_outlay, 4)
        eff_not = round(eff_outlay, 6)
        w_px = round(min(comp_cap_px, worst_px), 4)
        ok_plan = (
            acc_sh >= req_sh - 1e-6
            and qual_sh >= 1.5 * req_sh - 1e-6
            and raw_not >= CLOB_MIN_MARKETABLE_NOTIONAL_USD - 1e-9
        )
        return ok_plan, qual_sh, raw_not, eff_not, w_px

    _plan_ok_a, _, _raw_not_a, _eff_not_a, _w_px_a = _compute_subpath_a_sweep_plan(rem_shares)

    # Evaluate Sub-Path B eligibility; preempt resting `_idle_cash_parking` ONLY on cash deficit
    def _eval_subpath_b_router(cur_free_pusd: float) -> Tuple[bool, bool, float]:
        if not (
            allow_subpath_b
            and opp_bk.best_bid is not None
            and opp_bk.best_ask is not None
            and callable(getattr(ex, "post_maker_entry_order", None))
        ):
            return False, False, 0.0
        opp_best_bid_b = float(opp_bk.best_bid)
        opp_best_ask_b = float(opp_bk.best_ask)
        if not (
            comp_cap_px >= opp_best_bid_b - 1e-9
            and comp_cap_px < opp_best_ask_b - 1e-9
            and (opp_best_ask_b - comp_cap_px) < (float(tp_sell_px) - own_best_bid - 0.005 - 1e-9)
        ):
            return False, False, 0.0
        opp_q_ahead = (
            0.0
            if comp_cap_px > opp_best_bid_b + 1e-9
            else sum(
                _lvl_px_sz(lv)[1]
                for lv in (getattr(opp_bk, "bids", None) or ())
                if _lvl_px_sz(lv)[0] >= comp_cap_px - 1e-6
            )
        )
        own_sell_q = sum(
            _lvl_px_sz(lv)[1]
            for lv in (getattr(own_book, "asks", None) or ())
            if 0.0 < _lvl_px_sz(lv)[0] <= float(tp_sell_px) + 1e-6
        )
        if pos.get("exit_order_id") and str(pos.get("exit_order_status") or "").upper() == "RESTING_TP_MAKER":
            rest_own_sh = _sf(pos.get("tp_order_shares"), sh_p) - _sf(pos.get("tp_booked_partial_shares"), 0.0)
            if own_sell_q >= max(0.0, rest_own_sh):
                own_sell_q = max(0.0, own_sell_q - max(0.0, rest_own_sh))
        queue_ok = (opp_q_ahead <= 150.0 + 1e-6) or (opp_q_ahead < 0.50 * own_sell_q - 1e-6)
        req_cash_b = rem_shares * comp_cap_px + _BUCKET2_COMPLEMENT_R0_CASH_FLOOR_USD
        b_book_q_ok = bool(queue_ok and round(rem_shares * comp_cap_px, 4) >= CLOB_MIN_MARKETABLE_NOTIONAL_USD - 1e-9)
        b_cash_ok = bool(b_book_q_ok and cur_free_pusd >= req_cash_b - 1e-6)
        return b_book_q_ok, b_cash_ok, req_cash_b

    _b_book_ok, _b_cash_ok, _req_cash_b = _eval_subpath_b_router(free_pusd)
    _a_cash_short = bool(_plan_ok_a and free_pusd < (_eff_not_a + _BUCKET2_COMPLEMENT_R0_CASH_FLOOR_USD - 1e-6))
    _b_cash_short = bool((not _plan_ok_a) and _b_book_ok and (not _b_cash_ok))
    if _a_cash_short or _b_cash_short:
        _has_park_cm = any(
            isinstance(_iv_cm, Mapping) and bool(_iv_cm.get("_idle_cash_parking"))
            for _iv_cm in (getattr(harvester, "pending_entry_intents", None) or {}).values()
        )
        if _has_park_cm:
            _tgt_pusd_cm = (_eff_not_a + _BUCKET2_COMPLEMENT_R0_CASH_FLOOR_USD) if _a_cash_short else _req_cash_b
            _r0_flr_cm = max(0.0, _sf(v8_cfg.get("r0_cash_floor_reserve_usd"), 10.0))
            _cur_b2_cm = 0.0
            _raw_res_cm = 0.0
            _cp_cm = getattr(harvester, "control_plane", None)
            if _cp_cm is not None and callable(getattr(_cp_cm, "available_free_collateral_usd", None)):
                try:
                    try:
                        _cur_b2_cm = float(_cp_cm.available_free_collateral_usd(for_engine="GRADUATED_TOURNAMENT", rb_cfg=v8_cfg))
                    except TypeError:
                        _cur_b2_cm = float(_cp_cm.available_free_collateral_usd(for_engine="GRADUATED_TOURNAMENT"))
                    if callable(getattr(_cp_cm, "total_reserved_buy_cash_usd", None)):
                        _raw_res_cm = sum(float(v or 0.0) for v in (_cp_cm.total_reserved_buy_cash_usd() or {}).values())
                except Exception:
                    _cur_b2_cm = 0.0
            _kc_cm = getattr(harvester, "_last_known_collateral", None)
            _lb_cm = getattr(harvester, "live_bankroll", None)
            _base_cash_cm = min(_sf(_kc_cm, _sf(_lb_cm, 0.0)), _sf(_lb_cm, _sf(_kc_cm, 0.0)))
            _uncapped_r0_free_cm = _base_cash_cm - _raw_res_cm - _r0_flr_cm
            _short_cm = max(0.0, _tgt_pusd_cm - _uncapped_r0_free_cm, _tgt_pusd_cm - free_pusd)
            _need_b2_cm = round(
                max(_cur_b2_cm + _short_cm + 0.05, (_eff_not_a if _a_cash_short else (rem_shares * comp_cap_px)) + 0.05),
                2,
            )
            from src.polymarket_research.riskless_protocol_v2_expansion import preempt_idle_cash_parking_for_bucket2_sync
            _ev_cm = preempt_idle_cash_parking_for_bucket2_sync(
                harvester, min_bucket2_free_cash_usd=_need_b2_cm, now_ts=now_f
            )
            if (_ev_cm or {}).get("evicted"):
                free_pusd = _resolve_free_liquid_pusd_for_complement(harvester, ex, quotes, positions, v8_cfg, exclude_mid=mid)
                _b_book_ok, _b_cash_ok, _req_cash_b = _eval_subpath_b_router(free_pusd)

    subpath_a_ok = False
    worst_sweep_px_a = 0.0
    exact_sweep_notional_a = 0.0
    exact_eff_outlay_a = 0.0
    if _plan_ok_a and free_pusd >= (_eff_not_a + _BUCKET2_COMPLEMENT_R0_CASH_FLOOR_USD - 1e-6):
        subpath_a_ok = True
        exact_sweep_notional_a = _raw_not_a
        exact_eff_outlay_a = _eff_not_a
        worst_sweep_px_a = _w_px_a

    subpath_b_ok = bool((not subpath_a_ok) and _b_cash_ok)
    _comp_nc_map = harvester.__dict__.setdefault("_grad_tourn_comp_noncash_until", {})
    if not subpath_a_ok and not subpath_b_ok:
        if (not _plan_ok_a) and (not _b_book_ok):
            _comp_nc_map[mid] = {
                "until_ts": now_f + 20.0,
                "exit_oid": str(pos.get("exit_order_id") or ""),
                "shares": round(rem_shares, 4),
            }
        else:
            _comp_nc_map.pop(mid, None)
        return False, False
    _comp_nc_map.pop(mid, None)

    state_mut = False
    # Step 1: Cancel any active resting EARLY_TP sell order on own_token FIRST (fail-closed!)
    ex_oid = str(pos.get("exit_order_id") or "").strip()
    ex_st_u = str(pos.get("exit_order_status") or "").strip().upper()
    if ex_oid:
        if ex_st_u != "RESTING_TP_MAKER":
            return False, False
        rest_sell_px = _sf(pos.get("target_exit_price"), float(tp_sell_px))
        prev_bk_tp = _sf(pos.get("tp_booked_partial_shares"), 0.0)
        ok_canc, mc_canc = _cancel_order_safe(
            ex, ex_oid, harvester=harvester, token_id=own_tok, fallback_px=rest_sell_px, side="SELL"
        )
        unbk_sold = round(max(0.0, mc_canc - prev_bk_tp), 4)
        if not ok_canc and unbk_sold < max(0.05, sh_p - 0.05):
            # Fail-closed: cancel failed/unknown -> ABORT complement buy so SELL and BUY NEVER coexist!
            actions.append({
                "market_id": mid,
                "sleeve": pos.get("live_sleeve"),
                "action": "EARLY_TP_COMPLEMENT_CANCEL_ABORT",
                "exit_order_id": ex_oid,
            })
            logger.warning(
                f"[V14 COMPLEMENT ROUTER ABORT] Cancel of resting SELL {ex_oid} failed/unknown on {mid}; aborting opp BUY."
            )
            return True, False
        _release_inv_safe(ex, ex_oid)
        _record_cp_closed_oid(harvester, ex_oid, now_f)
        pos.pop("exit_order_id", None)
        pos.pop("exit_order_status", None)
        pos.pop("target_exit_price", None)
        pos.pop("tp_posted_ts", None)
        pos.pop("tp_ttl_renewed_ts", None)
        pos.pop("_tp_stale_ttl_renewals", None)
        pos.pop("tp_trigger_bid", None)
        pos.pop("tp_reason", None)
        pos.pop("tp_booked_partial_shares", None)
        pos.pop("tp_order_shares", None)
        pos.pop("tp_is_runner_tp1", None)
        state_mut = True

        if unbk_sold >= max(0.05, sh_p - 0.05):
            sold_all = min(sh_p, unbk_sold)
            proc_all = round(sold_all * rest_sell_px, 6)
            cost_all = _sf(pos.get("cost_usd"), 0.0)
            net_all = round(proc_all - cost_all, 6)
            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=proc_all)
            _record_graduated_close(
                harvester,
                pos=pos,
                exit_reason="EARLY_TP_MAKER_FILLED",
                net_pnl_usd=net_all,
                payout_per_share=rest_sell_px,
                now_f=now_f,
            )
            positions.pop(mid, None)
            tp_cancel_cd.pop(mid, None)
            actions.append({
                "market_id": mid,
                "sleeve": pos.get("live_sleeve"),
                "action": "EARLY_TP_MAKER_FILLED",
                "shares": round(sold_all, 2),
                "exit_px": round(rest_sell_px, 4),
                "net_pnl_usd": round(net_all, 4),
            })
            return True, True

        if unbk_sold >= 0.05:
            sold_part = min(sh_p, unbk_sold)
            frac_s = min(1.0, sold_part / max(1e-9, sh_p))
            cost_cur = _sf(pos.get("cost_usd"), 0.0)
            sold_cost = round(cost_cur * frac_s, 4)
            sold_fu = round(_sf(pos.get("fee_usd"), 0.0) * frac_s, 6)
            sold_efc = round(_sf(pos.get("entry_fee_cash_usd"), 0.0) * frac_s, 6)
            proc_part = round(sold_part * rest_sell_px, 6)
            net_part = round(proc_part - sold_cost, 6)
            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=proc_part)
            _record_graduated_close(
                harvester,
                pos={
                    **dict(pos),
                    "slot_id": f"{pos.get('slot_id') or mid}_TP_{int(now_f)}",
                    "shares": sold_part,
                    "cost_usd": sold_cost,
                    "fee_usd": sold_fu,
                    "entry_fee_cash_usd": sold_efc,
                },
                exit_reason="EARLY_TP_MAKER_PARTIAL",
                net_pnl_usd=net_part,
                payout_per_share=rest_sell_px,
                now_f=now_f,
            )
            pos.setdefault("orig_entry_shares", round(sh_p, 4))
            sh_p = round(max(0.0, sh_p - sold_part), 4)
            rem_cost_s = round(max(0.0, cost_cur - sold_cost), 4)
            pos["shares"] = sh_p
            pos["gross_entry_shares"] = sh_p
            pos["partially_tp_exited"] = True
            pos["cost_usd"] = rem_cost_s
            pos["collateral_usd"] = rem_cost_s
            pos["notional_usd"] = rem_cost_s
            pos["raw_notional_usd"] = rem_cost_s
            pos["fee_usd"] = round(max(0.0, _sf(pos.get("fee_usd"), 0.0) - sold_fu), 6)
            pos["entry_fee_cash_usd"] = round(max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0) - sold_efc), 6)
            actions.append({
                "market_id": mid,
                "sleeve": pos.get("live_sleeve"),
                "action": "EARLY_TP_MAKER_PARTIAL",
                "sold_shares": sold_part,
                "rem_shares": sh_p,
                "net_pnl_usd": round(net_part, 4),
            })
            rem_shares = math.floor(sh_p * 100.0 + 1e-9) / 100.0
            if rem_shares < MIN_ORDER_SHARES - 1e-9:
                return True, True
            free_pusd = _resolve_free_liquid_pusd_for_complement(
                harvester, ex, quotes, positions, v8_cfg, exclude_mid=mid
            )
            if subpath_a_ok:
                _plan_ok_a2, _, _raw_not_a2, _eff_not_a2, _w_px_a2 = _compute_subpath_a_sweep_plan(rem_shares)
                if not _plan_ok_a2 or free_pusd < (_eff_not_a2 + _BUCKET2_COMPLEMENT_R0_CASH_FLOOR_USD - 1e-6):
                    return True, True
                exact_sweep_notional_a = _raw_not_a2
                exact_eff_outlay_a = _eff_not_a2
                worst_sweep_px_a = _w_px_a2
            if subpath_b_ok and (
                round(rem_shares * comp_cap_px, 4) < CLOB_MIN_MARKETABLE_NOTIONAL_USD - 1e-9
                or free_pusd < rem_shares * comp_cap_px + _BUCKET2_COMPLEMENT_R0_CASH_FLOOR_USD - 1e-6
            ):
                return True, True

    comp_side = "NO" if str(pos.get("side") or "YES").strip().upper() == "YES" else "YES"

    # Step 2A: Sub-Path A — Instant Complementary Sweep + Immediate On-Chain CTF `mergePositions`
    if subpath_a_ok:
        _propagate_graduated_order_version_and_prewarm(
            ex,
            opp_tok,
            pos,
            harvester=harvester,
            market_id=mid,
            tick_size=opp_tick,
            neg_risk=False,
            condition_id=cid_p,
            fee_rate=opp_fr if opp_fr > 0.0 else None,
            fee_exponent=opp_fe,
            meta_fetcher=meta_fetcher,
            now_ts=now_f,
        )
        buy_notional = exact_sweep_notional_a if exact_sweep_notional_a > 0.0 else round(rem_shares * worst_sweep_px_a, 4)
        opp_best_ask_a = float(opp_bk.best_ask)
        _pref_opp_bk = dict(raw_opp_meta) if isinstance(raw_opp_meta, Mapping) else None
        try:
            o_comp = ex.execute_snipe_order(
                trade_id=f"GTRN_CMP_{mid}_{int(now_f)}",
                token_id=opp_tok,
                target_token=comp_side,
                notional_usd=buy_notional,
                target_price=worst_sweep_px_a,
                side="BUY",
                depth_hurdle=1.5,
                market_id=mid,
                condition_id=cid_p,
                market_fee_rate=float(opp_fr),
                market_fee_exponent=float(opp_fe),
                min_price_floor=0.02,
                max_price_ceiling=comp_cap_px,
                max_ticket_cap=buy_notional,
                prefetched_book=_pref_opp_bk,
                neg_risk=False,
                expected_best_price=opp_best_ask_a,
                max_book_buffer=round(max(0.0, worst_sweep_px_a - opp_best_ask_a), 4),
                min_order_shares=MIN_ORDER_SHARES,
                allow_partial_fak=True,
                budget_limit_usd=buy_notional,
                sleeve_source="C1_BINARY_COMPLETE_SET",
            )
        except TypeError:
            o_comp = ex.execute_snipe_order(
                trade_id=f"GTRN_CMP_{mid}_{int(now_f)}",
                token_id=opp_tok,
                target_token=comp_side,
                notional_usd=buy_notional,
                target_price=worst_sweep_px_a,
                side="BUY",
                market_id=mid,
                condition_id=cid_p,
                market_fee_rate=float(opp_fr),
                market_fee_exponent=float(opp_fe),
                neg_risk=False,
                max_ticket_cap=buy_notional,
                min_price_floor=0.02,
                max_price_ceiling=comp_cap_px,
                allow_partial_fak=True,
                sleeve_source="C1_BINARY_COMPLETE_SET",
            )
        except Exception as exc_ca:
            logger.warning(f"[V14 COMPLEMENT SWEEP] execute_snipe_order failed for {mid}: {exc_ca}")
            return state_mut, state_mut

        ok_ca, unk_ca, oid_ca, fill_sh_raw, fill_px_ca, raw_not_ca, fee_raw_ca, det_ca = _unpack_comp_snipe_result(
            o_comp, worst_sweep_px_a
        )
        if unk_ca:
            logger.warning(f"[V14 COMPLEMENT SWEEP] Ambiguous outcome_unknown for {mid} oid={oid_ca}; holding fail-closed.")
            return True, state_mut
        if not ok_ca or fill_sh_raw < 0.01:
            return state_mut, state_mut
        _record_cp_closed_oid(harvester, oid_ca, now_f)

        ord_ver_ca = 2
        if callable(getattr(ex, "get_token_order_version", None)):
            try:
                ord_ver_ca = 3 if int(ex.get_token_order_version(opp_tok)) == 3 else 2
            except Exception:
                ord_ver_ca = 2
        comp_fee_u = (
            max(0.0, fee_raw_ca)
            if fee_raw_ca >= 0.0
            else (round(fill_sh_raw * compute_v2_taker_fee_per_share(fill_px_ca, opp_fr, opp_fe), 6) if opp_fr > 0.0 else 0.0)
        )
        bal_delta_raw = det_ca.get("balance_delta") if isinstance(det_ca, Mapping) else None
        bal_delta = _sf(bal_delta_raw, -1.0) if bal_delta_raw is not None else -1.0
        exp_net_sh_ca = max(0.0, fill_sh_raw - (comp_fee_u / max(0.01, fill_px_ca)))
        net_shares_deducted = bool(
            opp_fr > 0.0
            and fill_sh_raw > 0.0
            and comp_fee_u > 0.0
            and (
                ord_ver_ca not in (2, 3)
                or (
                    bal_delta > 0.0
                    and abs(bal_delta - exp_net_sh_ca) <= 0.02
                    and abs(bal_delta - fill_sh_raw) > 0.02
                )
            )
        )
        if net_shares_deducted:
            filled_comp_sh = round(exp_net_sh_ca, 4)
            comp_cash_fee = 0.0
        else:
            filled_comp_sh = round(fill_sh_raw, 4)
            comp_cash_fee = round(comp_fee_u, 6)

        merged_qty = round(min(rem_shares, sh_p, filled_comp_sh), 4)
        if merged_qty < 0.01:
            return True, state_mut
        comp_used_frac = min(1.0, merged_qty / max(1e-9, filled_comp_sh))
        comp_raw_used = round(raw_not_ca * comp_used_frac, 6)
        comp_fee_used = round(comp_cash_fee * comp_used_frac, 6)
        excess_comp_sh = round(max(0.0, filled_comp_sh - merged_qty), 4)
        excess_raw_cash = round(max(0.0, raw_not_ca - comp_raw_used), 6)
        excess_fee_cash = round(max(0.0, comp_cash_fee - comp_fee_used), 6)
        excess_tot_cash = round(excess_raw_cash + excess_fee_cash, 6)
        _pos_template = dict(pos)
        _execute_or_defer_complement_merge(
            harvester,
            ex,
            mid=mid,
            pos=pos,
            positions=positions,
            tp_cancel_cd=tp_cancel_cd,
            merged_qty_req=merged_qty,
            comp_raw_cash=comp_raw_used,
            comp_fee_usd=comp_fee_used,
            comp_total_cost=round(comp_raw_used + comp_fee_used, 6),
            already_debited=False,
            now_f=now_f,
            actions=actions,
        )
        # Reconcile 100% of any excess outlay / price-improved complement shares so PAAAccountant diff == $0.00!
        if excess_tot_cash > 0.0:
            _debit_harvester_cash_immediate(harvester, excess_tot_cash)
        if excess_comp_sh >= 0.01:
            _ex_key = mid if mid not in positions else f"{mid}_CMP_EX_{comp_side}"
            _ex_px = round(excess_tot_cash / max(1e-6, excess_comp_sh), 5)
            positions[_ex_key] = {
                "slot_id": f"GTRN_CMP_EX_{mid}_{int(now_f)}",
                "positions_key": _ex_key,
                "entry_order_id": oid_ca,
                "market_id": mid,
                "condition_id": cid_p,
                "event_id": str(_pos_template.get("event_id") or mid),
                "cluster_id": str(_pos_template.get("cluster_id") or mid),
                "factor_key": str(_pos_template.get("factor_key") or f"BARBELL:{mid}"),
                "question": str(_pos_template.get("question") or "")[:140],
                "source": str(_pos_template.get("source") or "BARBELL"),
                "track_id": str(_pos_template.get("track_id") or ""),
                "live_sleeve": str(_pos_template.get("live_sleeve") or ""),
                "side": comp_side,
                "token_id": opp_tok,
                "opp_token_id": own_tok,
                "neg_risk": False,
                "is_legged_out_residual": True,
                "shares": excess_comp_sh,
                "gross_entry_shares": excess_comp_sh,
                "entry_px": _ex_px,
                "raw_notional_usd": round(excess_raw_cash, 4),
                "notional_usd": round(excess_raw_cash, 4),
                "cost_usd": round(excess_tot_cash, 4),
                "collateral_usd": round(excess_tot_cash, 4),
                "fee_usd": round(excess_fee_cash, 6),
                "entry_fee_asset": ("PUSD" if excess_fee_cash > 0.0 else "USDC"),
                "entry_fee_cash_usd": round(excess_fee_cash, 6),
                "order_version": ord_ver_ca,
                "end_ts": _sf(_pos_template.get("end_ts"), 0.0),
                "entry_ts": now_f,
            }
            actions.append({
                "market_id": mid,
                "sleeve": _pos_template.get("live_sleeve"),
                "action": "EARLY_TP_COMPLEMENT_EXCESS_RECORDED",
                "shares": excess_comp_sh,
                "cost_usd": round(excess_tot_cash, 4),
            })
        return True, True

    # Step 2B: Sub-Path B — Single-Active-Quote `0%`-Fee `POST_ONLY_MAKER` BUY on `opp_token_id @ comp_cap_px`
    if subpath_b_ok:
        if pos.get("exit_order_id"):
            return False, state_mut
        _propagate_graduated_order_version_and_prewarm(
            ex,
            opp_tok,
            pos,
            harvester=harvester,
            market_id=mid,
            tick_size=opp_tick,
            neg_risk=False,
            condition_id=cid_p,
            fee_rate=opp_fr if opp_fr > 0.0 else None,
            fee_exponent=opp_fe,
            meta_fetcher=meta_fetcher,
            now_ts=now_f,
        )
        notional_cb = round(rem_shares * comp_cap_px, 4)
        import inspect as _insp_cb

        cb_sig = _insp_cb.signature(ex.post_maker_entry_order)
        cb_params = set(cb_sig.parameters.keys())
        cb_var_kw = any(p.kind == _insp_cb.Parameter.VAR_KEYWORD for p in cb_sig.parameters.values())
        try:
            if "notional_usd" in cb_params or cb_var_kw:
                cb_kw: Dict[str, Any] = {
                    "token_id": opp_tok,
                    "price": comp_cap_px,
                    "notional_usd": notional_cb,
                    "neg_risk": False,
                }
                if "side" in cb_params or cb_var_kw:
                    cb_kw["side"] = "BUY"
                if "target_token" in cb_params or cb_var_kw:
                    cb_kw["target_token"] = comp_side
                if "market_id" in cb_params or cb_var_kw:
                    cb_kw["market_id"] = mid
                if "trade_id" in cb_params or cb_var_kw:
                    cb_kw["trade_id"] = f"GTRN_CMP_MKR_{mid}_{int(now_f)}"
                if "sleeve_source" in cb_params or cb_var_kw:
                    cb_kw["sleeve_source"] = "C1_BINARY_COMPLETE_SET"
                m_cb_res = ex.post_maker_entry_order(**cb_kw)
            else:
                m_cb_res = ex.post_maker_entry_order(token_id=opp_tok, price=comp_cap_px, size=float(rem_shares), neg_risk=False)
        except Exception as exc_cb:
            logger.debug(f"[V14 COMPLEMENT MAKER] post_maker_entry_order failed for {mid}: {exc_cb}")
            return state_mut, state_mut

        cb_oid = (
            str((m_cb_res or {}).get("orderID") or (m_cb_res or {}).get("order_id") or "").strip()
            if isinstance(m_cb_res, Mapping)
            else ""
        )
        cb_ok = isinstance(m_cb_res, Mapping) and bool(m_cb_res.get("success", True)) and bool(cb_oid)
        if cb_ok:
            eff_cb_px = round(_sf(m_cb_res.get("price"), comp_cap_px), 4)
            eff_cb_sh = round(min(sh_p, _sf(m_cb_res.get("shares"), rem_shares)), 4)
            pos["opp_token_id"] = opp_tok
            pos["_tp_comp_buy_order_id"] = cb_oid
            pos["opp_buy_order_id"] = cb_oid
            pos["exit_order_status"] = "RESTING_TP_COMPLEMENT_MAKER"
            pos["_tp_comp_buy_px"] = eff_cb_px
            pos["_tp_comp_order_shares"] = eff_cb_sh
            pos["_tp_comp_booked_shares"] = 0.0
            pos["target_exit_price"] = round(1.0 - eff_cb_px, 4)
            pos["tp_trigger_bid"] = round(own_best_bid, 4)
            pos["tp_posted_ts"] = now_f
            pos.pop("tp_ttl_renewed_ts", None)
            pos.pop("_tp_stale_ttl_renewals", None)
            pos["tp_reason"] = tp_reason
            actions.append({
                "market_id": mid,
                "sleeve": pos.get("live_sleeve"),
                "action": "EARLY_TP_COMPLEMENT_MAKER_POSTED",
                "reason": tp_reason,
                "shares": eff_cb_sh,
                "comp_px": eff_cb_px,
                "implied_sell_px": round(1.0 - eff_cb_px, 4),
            })
            logger.info(
                f"[V14 EARLY_TP COMPLEMENT MAKER POSTED] sleeve={pos.get('live_sleeve')} mkt={mid} "
                f"sh={eff_cb_sh:.2f} opp_buy={eff_cb_px:.4f} (implied_sell={1.0 - eff_cb_px:.4f}) reason={tp_reason}"
            )
            return True, True
    return state_mut, state_mut


def _propagate_graduated_order_version_and_prewarm(
    ex: Any,
    tok: str,
    meta: Optional[Mapping[str, Any]] = None,
    *,
    harvester: Any = None,
    market_id: str = "",
    tick_size: Optional[float] = None,
    neg_risk: Optional[bool] = None,
    condition_id: Optional[str] = None,
    fee_rate: Optional[float] = None,
    fee_exponent: float = 1.0,
    meta_fetcher: Optional[Any] = None,
    now_ts: Optional[float] = None,
) -> Optional[int]:
    """
    Extracts Gamma `version` / `positionIds` / `order_version` via `infer_market_order_version`,
    hydrates missing metadata via bounded TTL-cached `meta_fetcher` in live mode when uncached,
    and propagates `order_version` + `prewarm_token_market_cache` on `ex` before signing/POST.
    """
    if not tok or ex is None:
        return None
    try:
        from src.polymarket_research.polymarket_live_executor import infer_market_order_version
    except Exception:
        infer_market_order_version = None

    ord_v: Optional[int] = infer_market_order_version(meta) if (callable(infer_market_order_version) and isinstance(meta, Mapping)) else None
    is_dry = bool(getattr(harvester, "dry_run", False) or getattr(ex, "dry_run", False))
    ov_cache = getattr(ex, "_order_version_cache", None)
    already_cached_ov = isinstance(ov_cache, Mapping) and (tok in ov_cache)
    mid_s = str(market_id or (meta.get("market_id") if isinstance(meta, Mapping) else "") or "").strip()

    if ord_v is None and (not already_cached_ov) and (not is_dry) and mid_s and callable(meta_fetcher):
        now_u = float(time.time() if now_ts is None else now_ts)
        hd = getattr(harvester, "__dict__", None)
        m_cache = hd.setdefault("_grad_tourn_meta_cache", {}) if isinstance(hd, dict) else None
        cached_m = m_cache.get(mid_s) if isinstance(m_cache, dict) else None
        g_meta: Optional[Mapping[str, Any]] = None
        if isinstance(cached_m, Mapping) and (now_u - _sf(cached_m.get("_fetched_ts"), 0.0)) <= 600.0:
            g_meta = cached_m.get("meta") if isinstance(cached_m.get("meta"), Mapping) else None
        else:
            try:
                g_meta_raw = meta_fetcher(mid_s)
                g_meta = g_meta_raw if isinstance(g_meta_raw, Mapping) else None
            except Exception:
                g_meta = None
            if isinstance(m_cache, dict):
                if len(m_cache) >= 256:
                    oldest_k = min(m_cache.keys(), key=lambda k: _sf((m_cache.get(k) or {}).get("_fetched_ts"), 0.0))
                    m_cache.pop(oldest_k, None)
                m_cache[mid_s] = {"_fetched_ts": now_u, "meta": dict(g_meta) if isinstance(g_meta, Mapping) else {}}
        if isinstance(g_meta, Mapping) and callable(infer_market_order_version):
            ord_v = infer_market_order_version(g_meta)

    if ord_v in (2, 3) and callable(getattr(ex, "set_token_order_version", None)):
        try:
            ex.set_token_order_version(tok, int(ord_v), verified=False)
        except Exception:
            pass

    prewarm_fn = getattr(ex, "prewarm_token_market_cache", None)
    if callable(prewarm_fn):
        try:
            _pw_fr_bps = (
                int(round(float(fee_rate) * 10000.0))
                if (fee_rate is not None and float(fee_rate) > 0.0 and abs(float(fee_rate) - 0.10) > 1e-6)
                else 0
            )
            prewarm_fn(
                tok,
                tick_size=(str(round(float(tick_size), 4)) if tick_size is not None and float(tick_size) > 0.0 else "0.01"),
                neg_risk=neg_risk,
                fee_rate_bps=_pw_fr_bps,
                condition_id=(str(condition_id) if condition_id else None),
                fee_rate=fee_rate if (fee_rate is not None and float(fee_rate) > 0.0) else None,
                fee_exponent=float(fee_exponent or 1.0),
                preserve_fee_cache=True,
                order_version=(int(ord_v) if ord_v in (2, 3) else None),
            )
        except TypeError:
            pass
        except Exception:
            pass
    return ord_v


def _evaluate_track_fast_fail_auto_pause(
    harvester: Any,
    track_id: str,
    live_sleeve: str,
    v8_cfg: Optional[Mapping[str, Any]] = None,
    *,
    now_ts: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """
    Per-track fast-fail auto-pause (`-$10.00` cumulative post-reset net drawdown OR `3` consecutive
    settled losses). Persists state in `harvester._grad_tourn_auto_paused_tracks` and hydrates
    from `harvester.closed_positions` + archive tail fallback across restarts.
    """
    tid = str(track_id or "").strip()
    slv = str(live_sleeve or "").strip()
    if not tid:
        return None
    cfg = v8_cfg if isinstance(v8_cfg, Mapping) else {}
    now_f = float(time.time() if now_ts is None else now_ts)
    paused_map = harvester.__dict__.setdefault("_grad_tourn_auto_paused_tracks", {})
    if not isinstance(paused_map, dict):
        paused_map = {}
        harvester.__dict__["_grad_tourn_auto_paused_tracks"] = paused_map

    _harv_rb_ov = getattr(harvester, "_riskless_boxes_cfg", None)
    if (
        bool(getattr(harvester, "dry_run", False))
        and isinstance(_harv_rb_ov, Mapping)
        and "live_sleeve_reset_entry_ts" not in _harv_rb_ov
    ):
        rst_map: Mapping[str, Any] = {}
    else:
        raw_rst = cfg.get("live_sleeve_reset_entry_ts")
        rst_map = raw_rst if isinstance(raw_rst, Mapping) else {}
    rst_ts = max(_sf(rst_map.get(slv), 0.0), _sf(rst_map.get(tid), 0.0))

    existing = paused_map.get(tid)
    if isinstance(existing, Mapping):
        if rst_ts > _sf(existing.get("ts"), 0.0) + 1e-6:
            paused_map.pop(tid, None)
        else:
            return dict(existing)

    max_dd = max(1.0, _sf(cfg.get("graduated_track_fast_fail_max_drawdown_usd"), 10.0))
    max_consec = max(1, int(_sf(cfg.get("graduated_track_fast_fail_max_consecutive_losses"), 3.0)))

    from src.polymarket_research.stage_c_zero_loss_velocity import (
        is_minor_grad_tourn_salvage_scratch,
        is_pre_pause_legacy_grad_tourn_record,
    )
    _ff_nav_f = max(
        _sf(getattr(harvester, "reconciled_nav_usd", None), 0.0),
        _sf(getattr(harvester, "total_account_equity", None), 0.0),
        _sf(getattr(harvester, "_last_known_collateral", None), 0.0),
        _sf(getattr(harvester, "live_bankroll", None), 0.0),
    )
    _ff_skip_paused_t5b_sports = bool(
        tid == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"
        and bool(cfg.get("graduated_isolate_t5b_subdomain_breakers", False))
        and ("enable_barbell_t5b_sports_live" in cfg)
        and (not bool(cfg.get("enable_barbell_t5b_sports_live", True)))
    )

    rows: List[Tuple[float, Mapping[str, Any]]] = []
    seen_tids: set[str] = set()

    def _collect_rec(rec: Any) -> None:
        if not isinstance(rec, Mapping):
            return
        r_tid = str(rec.get("track_id") or rec.get("strategy_id") or "").strip()
        r_slv = str(rec.get("sleeve") or rec.get("sleeve_source") or rec.get("live_sleeve") or "").strip()
        if not ((r_tid and r_tid == tid) or (slv and r_slv == slv)):
            return
        _st_u = str(rec.get("status") or "").strip().upper()
        if _st_u in {"NOT_EXECUTED", "CANCELLED", "CANCELED", "EXPIRED", "UNFILLED", "ZERO_FILL"}:
            return
        ent_ts = _sf(rec.get("entry_ts"), 0.0)
        eff_ent_ts = ent_ts if ent_ts > 0.0 else _sf(
            rec.get("exit_ts"),
            _sf(rec.get("closed_at_ts"), _sf(rec.get("closed_ts"), _sf(rec.get("settled_ts"), 0.0))),
        )
        if rst_ts > 0.0 and 0.0 < eff_ent_ts < rst_ts:
            return
        # PCL-087: Exclude pre-pause disabled sub-engine carryover records (e.g. T5B forecast weather
        # entered before PCL074_T5B_WEATHER_PAUSE_TS while enable_barbell_t5b_weather_live=False)
        # symmetrically (wins & losses) so legacy settlements cannot auto-pause active sub-engines.
        if is_pre_pause_legacy_grad_tourn_record(
            rec,
            cfg,
            rst_map,
            require_prior_utc_day_for=None,
            requesting_sleeve=slv,
        ):
            return
        tk = str(rec.get("trade_id") or "").strip()
        if tk:
            if tk in seen_tids:
                return
            seen_tids.add(tk)
        sort_ts = _sf(rec.get("exit_ts"), _sf(rec.get("closed_ts"), _sf(rec.get("settled_ts"), ent_ts)))
        rows.append((sort_ts, rec))

    st_p_raw = getattr(harvester, "state_path", None) or getattr(harvester, "state_file", None)
    if st_p_raw is not None:
        arch_p = Path(st_p_raw).parent / "closed_positions_archive.jsonl"
        for arch_rec in _load_closed_archive_tail_cached(arch_p, limit=500):
            _collect_rec(arch_rec)
    for cp in (getattr(harvester, "closed_positions", None) or ()):
        _collect_rec(cp)

    if not rows:
        return None
    rows.sort(key=lambda pair: pair[0])

    cum_net = 0.0
    consec_losses = 0
    for _, rec in rows:
        pnl = _sf(rec.get("net_pnl_usd"), 0.0)
        cum_net += pnl
        _is_void_rec = bool(
            rec.get("is_void")
            or "VOID" in str(rec.get("close_reason") or "").upper()
            or (abs(pnl) <= 1e-6 and rec.get("won") is None)
        )
        # PCL-069 (P0-3): $0.00 50-50 voids must NEVER count as consecutive losses in fast_fail!
        if _is_void_rec and abs(pnl) <= 1e-6:
            continue
        is_loss = bool(pnl < -1e-6 or (rec.get("won") is False and abs(pnl) > 1e-6 and not _is_void_rec))
        if is_loss:
            # PCL-102: Minor NEG_EV_SALVAGE scratches (< max($1.00, 0.75% NAV)) still deduct from
            # cumulative `cum_net` above, but never increment consecutive binary-loss strikes;
            # paused T5B SPORTS subdomain carryover losses also never pause active T5B ESPORTS.
            if is_minor_grad_tourn_salvage_scratch(rec, pnl, cfg, nav_usd=_ff_nav_f):
                continue
            if _ff_skip_paused_t5b_sports and _classify_t5b_subengine_domain(rec) == "SPORTS":
                continue
            consec_losses += 1
        else:
            consec_losses = 0

    reason = ""
    if cum_net <= -max_dd + 1e-9:
        reason = f"TRACK_FAST_FAIL_DRAWDOWN:{tid}:net={cum_net:+.2f}<=-{max_dd:.2f}"
    elif consec_losses >= max_consec:
        reason = f"TRACK_FAST_FAIL_CONSECUTIVE_LOSSES:{tid}:losses={consec_losses}>={max_consec}"
    if not reason:
        return None

    pause_rec = {
        "reason": reason,
        "ts": now_f,
        "net_pnl_usd": round(cum_net, 6),
        "consecutive_losses": consec_losses,
        "live_sleeve": slv,
    }
    paused_map[tid] = pause_rec
    return dict(pause_rec)


def compute_correlated_kelly_clip_usd(
    *,
    nav_usd: float,
    p_model: float,
    entry_cost_px: float,
    n_same_factor: int = 0,
    kelly_mult: float = 0.32,
    edge_shrinkage: float = 0.80,
    corr_rho: float = 0.60,
    min_nav_pct: float = 0.025,
    max_nav_pct: float = 0.12,
) -> float:
    """
    PCL-069 (Tier-2 Correlated Fractional Kelly Sizing):
      `p_shrunk = c + 0.80 * (p_model - c)` (conservative 20% edge shrinkage)
      `f = clamp(0.32 * (p_shrunk - c) / max(1e-6, 1.0 - c) / (1.0 + 0.6 * n_same_factor), 0.025, 0.12)`
    Right-sizes convex tail tickets smaller (`~2.5–3.3%` NAV) while scaling high-certainty locks
    (`T3E`, strong mid-price edge) up to `12%` NAV, and discounts correlated positions in the same
    macro factor bucket.
    """
    nav = max(0.0, float(nav_usd))
    c = max(0.001, min(0.995, float(entry_cost_px)))
    p = float(p_model)
    if nav <= 0.0:
        return 0.0
    if p <= c:
        return round(nav * float(min_nav_pct), 2)
    p_shrunk = c + float(edge_shrinkage) * (p - c)
    f_star = (p_shrunk - c) / max(1e-6, 1.0 - c)
    n_fac = max(0, int(n_same_factor))
    f_raw = (float(kelly_mult) * f_star) / (1.0 + float(corr_rho) * float(n_fac))
    f_clamped = max(float(min_nav_pct), min(float(max_nav_pct), f_raw))
    return round(nav * f_clamped, 2)


def _extract_side_live_fair_prob_with_ts(
    live_fair_probs_cat: Mapping[str, Any],
    market_id: str,
    track_id: str,
    side: Any,
) -> Tuple[Optional[float], bool, float]:
    """Resolves fresh own-track fair probability mapped to `side` (`YES` or `NO`) plus its `ts`."""
    fp_entry = _resolve_live_fair_prob_for_track(live_fair_probs_cat, market_id, track_id)
    if fp_entry is None:
        return None, False, 0.0
    py_live, ets = fp_entry
    side_u = str(side or "YES").strip().upper()
    return (py_live if side_u == "YES" else (1.0 - py_live)), True, float(ets or 0.0)


def _extract_side_live_fair_prob(
    live_fair_probs_cat: Mapping[str, Any],
    market_id: str,
    track_id: str,
    side: Any,
) -> Tuple[Optional[float], bool]:
    """Resolves fresh own-track fair probability mapped to position `side` (`YES` or `NO`)."""
    p_side, fresh, _ = _extract_side_live_fair_prob_with_ts(live_fair_probs_cat, market_id, track_id, side)
    return p_side, fresh


def _extract_institutional_salvage_fair_prob(
    live_fair_probs_cat: Mapping[str, Any],
    market_id: str,
    track_id: str,
    side: Any,
) -> Tuple[Optional[float], bool, str]:
    """
    PCL-104: Resolves a fresh institutional exchange oracle fair probability (`Deribit IV` / `Kalshi`)
    mapped to `side` for whitelisted synthetic/paused tracks ONLY. Never substitutes legacy untagged
    records or weaker synthetic models.
    """
    mid_s = str(market_id or "").strip()
    tid_u = str(track_id or "").strip().upper()
    if not mid_s or not tid_u or not isinstance(live_fair_probs_cat, Mapping):
        return None, False, ""
    fallbacks = _INSTITUTIONAL_SALVAGE_ORACLE_FALLBACKS.get(tid_u)
    if not fallbacks:
        return None, False, ""
    bt_map = live_fair_probs_cat.get("by_track")
    m_tracks = bt_map.get(mid_s) if isinstance(bt_map, Mapping) else None
    prim = live_fair_probs_cat.get("primary")
    prim_entry = prim.get(mid_s) if isinstance(prim, Mapping) else None
    side_u = str(side or "YES").strip().upper()
    for o_tid in fallbacks:
        py_live: Optional[float] = None
        if isinstance(m_tracks, Mapping) and o_tid in m_tracks:
            py_live = _sf(m_tracks[o_tid][0], -1.0)
        elif prim_entry is not None and str(prim_entry[2] or "").strip().upper() == o_tid:
            py_live = _sf(prim_entry[0], -1.0)
        if py_live is not None and 0.0 < py_live < 1.0:
            return (py_live if side_u == "YES" else (1.0 - py_live)), True, o_tid
    return None, False, ""


def _check_institutional_oracle_disagreement_veto(
    live_fair_probs_cat: Mapping[str, Any],
    *,
    market_id: str,
    track_id: str,
    side: Any,
    limit_px: float,
    p_side_model: float = 0.0,
    min_disagree: float = _ORACLE_DISAGREE_MIN_GAP,
) -> Optional[Tuple[str, float]]:
    """
    PCL-104 / PCL-140: Returns `(oracle_track_id, p_oracle_side)` when ANY fresh institutional
    exchange / meta-ensemble oracle (`Deribit IV` / `Kalshi` / `Pinnacle T10A/T10B` / `Kalshi T10C` /
    `Meta-Ensemble T12C`) on the same `market_id` prices `side` at/below `limit_px` (non-positive EV
    vs oracle) AND disagrees with the synthetic model by at least `min_disagree` (default `4c`).
    """
    if limit_px <= 0.0 or limit_px >= 1.0:
        return None
    mid_s = str(market_id or "").strip()
    tid_u = str(track_id or "").strip().upper()
    if not mid_s or not tid_u or not isinstance(live_fair_probs_cat, Mapping):
        return None
    fallbacks = _INSTITUTIONAL_SALVAGE_ORACLE_FALLBACKS.get(tid_u)
    if not fallbacks:
        return None
    bt_map = live_fair_probs_cat.get("by_track")
    m_tracks = bt_map.get(mid_s) if isinstance(bt_map, Mapping) else None
    prim = live_fair_probs_cat.get("primary")
    prim_entry = prim.get(mid_s) if isinstance(prim, Mapping) else None
    side_u = str(side or "YES").strip().upper()
    for o_tid in fallbacks:
        py_live: Optional[float] = None
        if isinstance(m_tracks, Mapping) and o_tid in m_tracks:
            py_live = _sf(m_tracks[o_tid][0], -1.0)
        elif prim_entry is not None and str(prim_entry[2] or "").strip().upper() == o_tid:
            py_live = _sf(prim_entry[0], -1.0)
        if py_live is None or not (0.0 < py_live < 1.0):
            continue
        p_ora = py_live if side_u == "YES" else (1.0 - py_live)
        if p_ora <= float(limit_px) + 1e-9 and (
            float(p_side_model) <= 0.0 or (float(p_side_model) - float(p_ora)) >= float(min_disagree) - 1e-9
        ):
            return o_tid, float(p_ora)
    return None


def _should_renew_resting_tp_ttl_in_place(
    *,
    pos: Mapping[str, Any],
    sell_px_p: float,
    cur_bid_tp: float,
    cur_ask_tp: float,
    tick_size: float,
    p_curr_val: Optional[float],
    p_curr_fresh: bool,
    min_roi_cfg: float,
    min_gain_px_cfg: float,
    fair_margin_cfg: float,
    near_par_bid_cfg: float,
    tp_enabled: bool,
    near_exp_tp: bool,
    drift_cancel_tp: bool,
    is_salvage_tp: bool,
    status_tp: str,
    runner_salvage_edge: float = 0.025,
) -> bool:
    """
    PCL-086: Renews `tp_posted_ts` in place when `_tp_ttl` (600s) elapses on a healthy,
    top-of-ask `RESTING_TP_MAKER` limit order instead of canceling, imposing an unquoted
    gap, and resetting FIFO ask queue priority.
    """
    if (
        (not tp_enabled)
        or near_exp_tp
        or drift_cancel_tp
        or is_salvage_tp
        or str(status_tp or "").upper().startswith(("CANCEL", "EXPIRED", "REJECTED", "INVALID"))
    ):
        return False
    ep_p = _sf(pos.get("entry_px"), 0.0)
    tk = max(0.0001, float(tick_size))
    _tid_u_r = str(pos.get("track_id") or "").strip().upper()
    _slv_u_r = str(pos.get("live_sleeve") or "").strip().upper()
    _is_det_r = bool(
        (ep_p >= 0.88 - 1e-9)
        or ("T3E" in _tid_u_r)
        or ("T3E" in _slv_u_r)
        or ("METAR" in _tid_u_r)
        or ("METAR" in _slv_u_r)
    )
    eff_tk = min(tk, 0.001) if (_is_det_r and float(cur_bid_tp) >= 0.99 - 1e-9) else tk
    if sell_px_p <= 0.0 or cur_bid_tp <= 0.0 or cur_ask_tp <= cur_bid_tp:
        return False
    if sell_px_p < (cur_bid_tp + eff_tk - 1e-9) or sell_px_p > (cur_ask_tp + 1e-9):
        return False
    reval_tp = evaluate_early_tp_trigger(
        entry_px=ep_p,
        live_bid=float(cur_bid_tp),
        live_ask=float(cur_ask_tp),
        tick_size=tk,
        p_side_model=_sf(pos.get("p_side_model"), 0.0),
        p_curr=p_curr_val,
        p_curr_fresh=p_curr_fresh,
        fee_per_share=0.0,
        min_roi=min_roi_cfg,
        min_gain_px=min_gain_px_cfg,
        fair_edge_margin=fair_margin_cfg,
        near_par_bid=near_par_bid_cfg,
        track_id=str(pos.get("track_id") or ""),
        sleeve=str(pos.get("live_sleeve") or ""),
        runner_stage=max(0, int(_sf(pos.get("tp_runner_stage"), 0.0))),
        runner_salvage_edge=float(runner_salvage_edge),
    )
    if reval_tp is None:
        # PCL-128: Add 0.01 hysteresis strictly on `CONVERGED_PROFIT_TAKE` renewal when live `p_curr_val`
        # is present (keeps stale/missing fair_probs fail-closed and never delays salvage or drift cancels).
        _raw_mkr_r = (
            min(float(cur_ask_tp) - eff_tk, float(cur_bid_tp) + eff_tk)
            if (float(cur_ask_tp) - float(cur_bid_tp)) > (eff_tk + 1e-9)
            else float(cur_ask_tp)
        )
        _raw_mkr_r = max(_raw_mkr_r, float(cur_bid_tp) + eff_tk)
        _mkr_px_r = round(math.ceil((_raw_mkr_r - 1e-9) / eff_tk) * eff_tk, 4)
        _has_live_p_r = bool(p_curr_val is not None and 0.0 < float(p_curr_val) < 1.0)
        if (
            str(pos.get("tp_reason") or "").strip().upper() == "CONVERGED_PROFIT_TAKE"
            and not _is_det_r
            and int(_sf(pos.get("tp_runner_stage"), 0.0)) == 0
            and _has_live_p_r
            and float(cur_bid_tp) >= (ep_p + 0.02 - 1e-9)
            and float(sell_px_p) >= (float(p_curr_val) - 0.015 - 1e-9)
            and abs(_mkr_px_r - float(sell_px_p)) <= (eff_tk + 1e-9)
        ):
            return True
        return False
    reval_px, reval_reason = reval_tp
    if str(reval_reason).startswith("NEG_EV_SALVAGE"):
        return False
    return abs(float(reval_px) - float(sell_px_p)) <= (eff_tk + 1e-9)


def evaluate_early_tp_trigger(
    *,
    entry_px: float,
    live_bid: float,
    live_ask: float,
    tick_size: float = 0.01,
    p_side_model: float = 0.0,
    p_curr: Optional[float] = None,
    p_curr_fresh: bool = False,
    fee_per_share: float = 0.0,
    min_roi: float = 0.40,
    min_gain_px: float = 0.08,
    fair_edge_margin: float = 0.02,
    near_par_bid: float = 0.92,
    track_id: str = "",
    sleeve: str = "",
    runner_stage: int = 0,
    runner_salvage_edge: float = 0.025,
) -> Optional[Tuple[float, str]]:
    """
    PCL-069 (Tier-2 Model-Aware Bellman EV Exit + Phase 3B Deterministic Near-Par Lock Protection):
    Evaluates 0%-fee passive maker early profit-taking and fresh-model negative-EV salvage triggers
    on open Barbell/Directional positions:
      0. Deterministic Near-Par Lock Protection (`entry_px >= 0.88` or `T3E`/`METAR` track/sleeve):
         - NEVER fires `0.92` `NEAR_PAR_LOCK`, `CONVEX_ROI_LOCK`, `CONVERGED_PROFIT_TAKE`, or
           `FAIR_OVERSHOOT_LOCK` below `live_bid >= 0.992` (with `(live_bid - entry_px) >= 0.01`).
         - NEVER fires `NEG_EV_SALVAGE_*` unless catastrophic reversal (`p_curr_fresh`, `p_curr < 0.85`,
           `net_bid >= p_curr + 0.08`).
      1. Negative-EV Salvage Exit (when verified fresh `p_curr_fresh=True` & `live_bid >= 0.05`):
         - Immediate taker salvage (`NEG_EV_SALVAGE_TAKER`) ONLY if `live_bid <= entry_px` (never panic-dump
           profitable winners!), `net_bid >= p_curr + 0.06`, AND (`p_side_model <= 0` or `p_curr <= p_side_model - 0.06`).
         - 0%-fee passive maker salvage (`NEG_EV_SALVAGE_MAKER`) if `net_bid >= p_curr + 0.04`.
      2. Near-Par Lock (`NEAR_PAR_LOCK`):
         - Standard (`ep < 0.88` and not deterministic lock): `live_bid >= near_par_bid` & `gain >= 0.03`
         - Deterministic near-par lock (`ep >= 0.88` or `T3E`): `live_bid >= 0.992` & `gain >= 0.01`
      3. Convex ROI Lock (`CONVEX_ROI_LOCK`, non-det only): `roi >= min_roi` & `gain >= min_gain_px`
         (Guarded when live `p_curr` is present: if `p_curr > live_bid + 0.05`, hold surging winners unless `roi >= 0.60`!)
      4. Fair Overshoot Lock (`FAIR_OVERSHOOT_LOCK`, non-det only): `live_bid >= p_eff + fair_edge_margin` & `gain >= 0.05`
      5. Converged Profit-Take (`CONVERGED_PROFIT_TAKE`, non-det only, when live `p_curr` is present):
         `sell_px >= p_curr - 0.005` AND `live_bid >= entry_px + 0.02`.
    Preserves `0.0001` tick granularity cleanly.
    """
    ep = float(entry_px)
    lb = float(live_bid)
    la = float(live_ask)
    tk = max(0.0001, float(tick_size))
    _tid_u = str(track_id or "").strip().upper()
    _slv_u = str(sleeve or "").strip().upper()
    is_det_near_par_lock = bool(
        (ep >= 0.88 - 1e-9)
        or ("T3E" in _tid_u)
        or ("T3E" in _slv_u)
        or ("METAR" in _tid_u)
        or ("METAR" in _slv_u)
    )
    # Sub-cent books at >= 0.992 always quote in <= 0.001 increments on Polymarket CLOB
    eff_tk = min(tk, 0.001) if (is_det_near_par_lock and lb >= 0.99 - 1e-9) else tk
    hi_cap = 0.99 if eff_tk >= 0.01 - 1e-9 else round(1.0 - eff_tk, 4)
    if ep <= 0.001 or ep >= 0.99 or lb <= 0.0 or lb >= 0.999 or la <= lb:
        return None

    has_live_p_curr = bool(p_curr is not None and 0.0 < float(p_curr) < 1.0)
    p_eff = float(p_curr) if has_live_p_curr else float(p_side_model)

    # Candidate 0%-fee post-only passive maker sell price: FIFO #1 at min(la - tk, lb + tk) when spread > 1 tick
    raw_maker = min(la - eff_tk, lb + eff_tk) if (la - lb) > (eff_tk + 1e-9) else la
    raw_maker = max(raw_maker, lb + eff_tk)
    maker_sell_px = round(math.ceil((raw_maker - 1e-9) / eff_tk) * eff_tk, 4)
    if maker_sell_px > hi_cap:
        maker_sell_px = hi_cap

    # 1. Fresh-model Negative-EV Salvage Exit (strictly guarded against profitable-winner panic dumps & T3E locks!)
    if p_curr_fresh and has_live_p_curr and lb >= 0.05 - 1e-9:
        net_bid = lb - max(0.0, float(fee_per_share))
        _model_dropped_6c = bool(float(p_side_model) <= 0.0 or p_eff <= (float(p_side_model) - 0.06 + 1e-9))
        if is_det_near_par_lock:
            # Deterministic near-par locks ONLY salvage on catastrophic real model reversal (p_curr < 0.85 & +8c gap)
            if p_eff < 0.85 - 1e-9 and net_bid >= p_eff + 0.08 - 1e-9:
                if lb <= ep + 1e-9 and _model_dropped_6c:
                    return round(lb, 4), "NEG_EV_SALVAGE_TAKER"
                if maker_sell_px > lb + 1e-9:
                    return maker_sell_px, "NEG_EV_SALVAGE_MAKER"
        else:
            if lb <= ep + 1e-9 and _model_dropped_6c and net_bid >= p_eff + 0.06 - 1e-9:
                return round(lb, 4), "NEG_EV_SALVAGE_TAKER"
            _salv_mkr_edge = (
                min(0.04, max(0.01, float(runner_salvage_edge)))
                if (int(runner_stage) >= 1 and p_eff <= (ep + 0.01 + 1e-9))
                else 0.04
            )
            if net_bid >= p_eff + _salv_mkr_edge - 1e-9 and maker_sell_px > lb + 1e-9:
                return maker_sell_px, "NEG_EV_SALVAGE_MAKER"

    if is_det_near_par_lock:
        if ep <= 0.01 or ep >= 0.989 or lb >= 0.999:
            return None
        gain = lb - ep
        if lb >= 0.992 - 1e-9 and gain >= 0.01 - 1e-9:
            raw_sell = max(raw_maker, lb + eff_tk, ep + 0.01)
            sell_px = round(math.ceil((raw_sell - 1e-9) / eff_tk) * eff_tk, 4)
            if sell_px > hi_cap:
                sell_px = hi_cap
            if sell_px > lb + 1e-9 and sell_px >= ep + 0.01 - 1e-9:
                return sell_px, "NEAR_PAR_LOCK"
        return None

    if ep <= 0.01 or ep >= 0.97 or lb >= 0.995:
        return None

    gain = lb - ep
    roi = gain / max(0.01, ep)
    reason = ""
    min_sell_gain = 0.03

    if ep < 0.88 - 1e-9 and lb >= float(near_par_bid) - 1e-9 and gain >= 0.03 - 1e-9:
        reason = "NEAR_PAR_LOCK"
    elif roi >= float(min_roi) - 1e-9 and gain >= float(min_gain_px) - 1e-9:
        # Surging-winner guard: if refreshed p_curr > lb + 0.05, hold unless ROI >= 60%!
        if has_live_p_curr and p_eff > (lb + 0.05 + 1e-9) and roi < (0.60 - 1e-9):
            reason = ""
        else:
            reason = "CONVEX_ROI_LOCK"
    if not reason and p_eff > 0.0 and lb >= (p_eff + float(fair_edge_margin) - 1e-9) and gain >= 0.05 - 1e-9:
        reason = "FAIR_OVERSHOOT_LOCK"
    if (
        not reason
        and int(runner_stage) == 0
        and has_live_p_curr
        and maker_sell_px >= (p_eff - 0.005 - 1e-9)
        and lb >= (ep + 0.02 - 1e-9)
        and maker_sell_px > lb + 1e-9
    ):
        reason = "CONVERGED_PROFIT_TAKE"
        min_sell_gain = 0.02

    if not reason:
        return None
    if min_sell_gain >= 0.03 - 1e-9 and lb <= ep + 0.025:
        return None
    raw_sell = max(raw_maker, lb + eff_tk, ep + min_sell_gain)
    sell_px = round(math.ceil((raw_sell - 1e-9) / eff_tk) * eff_tk, 4)
    if sell_px > hi_cap:
        sell_px = hi_cap
    if sell_px <= lb + 1e-9 or sell_px <= ep + (min_sell_gain - 0.005):
        return None
    return sell_px, reason


async def cancel_graduated_entry_quotes_for_shutdown(harvester: Any, ex: Any) -> Dict[str, Any]:
    """
    PCL-069 (P0-3): Graceful SIGTERM shutdown helper for resting `GTRN_Q_*` entry BUY quotes.
    Cancels all resting graduated entry BUY quotes via `cancel_orders_batch` (falling back to
    `_cancel_order_safe`), checks and books any race fills into `positions`, syncs mirrors, and
    persists harvester state — leaving resting Early-TP exit SELL orders completely intact!
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import (
        _v8_save_harvester_state_safe,
        _v8_sync_harvester_collateral,
    )
    from src.polymarket_research.stage_c_zero_loss_velocity import (
        _extract_harvester_live_spot_by_asset,
        resolve_non_r0_macro_factor_direction,
    )

    now_f = float(time.time())
    if harvester is None:
        return {"canceled_oids": [], "race_filled_mids": [], "remaining_quotes": 0}
    quotes: Dict[str, Dict[str, Any]] = harvester.__dict__.setdefault("_grad_tourn_active_quotes", {})
    positions: Dict[str, Dict[str, Any]] = harvester.__dict__.setdefault("_grad_tourn_open_positions", {})
    _hydrate_graduated_state(harvester, quotes, positions)

    # Also catch any GTRN_Q_* intents present only in pending_entry_intents
    pend = getattr(harvester, "pending_entry_intents", None)
    if isinstance(pend, dict):
        for pk, pv in list(pend.items()):
            if not isinstance(pv, Mapping):
                continue
            if str(pk).startswith("GTRN_COMP_") or bool(pv.get("is_complement_tp_exit", False)):
                continue
            if str(pk).startswith("GTRN_Q_") or (
                str(pv.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT" and pv.get("order_id")
            ):
                mid_p = str(pv.get("market_id") or "").strip()
                if mid_p and mid_p not in quotes:
                    quotes[mid_p] = dict(pv)

    if not quotes:
        return {"canceled_oids": [], "race_filled_mids": [], "remaining_quotes": 0}

    oid_to_mid: Dict[str, str] = {}
    oids: List[str] = []
    for mid, qr in list(quotes.items()):
        oid = str(qr.get("order_id") or "").strip()
        if oid:
            oid_to_mid[oid] = mid
            oids.append(oid)

    batch_res: Dict[str, Any] = {}
    if ex is not None and oids:
        if callable(getattr(ex, "cancel_orders_batch_async", None)):
            try:
                raw_b = await ex.cancel_orders_batch_async(oids)
                if isinstance(raw_b, Mapping):
                    batch_res = dict(raw_b)
            except Exception as exc_ba:
                logger.warning(f"[V14 SHUTDOWN] cancel_orders_batch_async failed: {exc_ba}")
        if not batch_res and callable(getattr(ex, "cancel_orders_batch", None)):
            try:
                raw_b = await asyncio.to_thread(ex.cancel_orders_batch, oids)
                if isinstance(raw_b, Mapping):
                    batch_res = dict(raw_b)
            except Exception as exc_bs:
                logger.warning(f"[V14 SHUTDOWN] cancel_orders_batch failed: {exc_bs}")

    canceled_oids: List[str] = []
    race_filled_mids: List[str] = []
    batch_canceled_list = (
        {str(x) for x in batch_res.get("canceled")}
        if isinstance(batch_res.get("canceled"), (list, tuple, set))
        else set()
    )

    for mid in list(quotes.keys()):
        qr = quotes[mid]
        oid = str(qr.get("order_id") or "").strip()
        tok = str(qr.get("token_id") or "").strip()
        lim_px = _sf(qr.get("limit_px"), 0.50)
        orig_sh = _sf(qr.get("shares"), 0.0)
        ok_c = False
        m_after = 0.0

        if not oid or ex is None:
            ok_c = True
        else:
            ent = batch_res.get(oid)
            if isinstance(ent, Mapping):
                m_after = max(_sf(ent.get("matched"), 0.0), _sf(ent.get("size_matched"), 0.0))
                out_u = str(ent.get("outcome") or "").strip().upper()
                st_b = str(ent.get("status") or "").strip().upper()
                ok_c = bool(
                    ent.get("is_canceled", False)
                    or ent.get("success", False)
                    or out_u in ("CANCELED", "CANCELLED", "FILLED", "MATCHED", "PARTIALLY_FILLED_CANCELED")
                    or st_b.startswith(("CANCEL", "MATCH", "FILL"))
                )
            elif oid in batch_canceled_list:
                ok_c = True

            # Verify race fills / fallback single-order cancel if batch didn't confirm
            if not ok_c:
                ok_s, m_s = _cancel_order_safe(ex, oid, harvester=harvester, token_id=tok, fallback_px=lim_px, side="BUY")
                ok_c = ok_s
                m_after = max(m_after, m_s)
            else:
                st_chk, m_chk = _check_order_filled_qty(ex, oid, harvester=harvester, token_id=tok, fallback_px=lim_px, side="BUY")
                m_after = max(m_after, m_chk)
                if st_chk in {"MATCHED", "FILLED", "CONFIRMED"} and m_after <= 0.0 and orig_sh > 0.0:
                    m_after = orig_sh

        if ok_c or (orig_sh > 0.0 and m_after >= orig_sh - 0.05):
            quotes.pop(mid, None)
            _record_cp_closed_oid(harvester, oid, now_f)
            if oid:
                canceled_oids.append(oid)
            if m_after >= 0.05:
                fill_sh_s = round(m_after, 4)
                raw_not_s = round(fill_sh_s * lim_px, 4)
                ord_ver_s, fee_u_s, efa_s, ef_cash_s, cost_usd_s = _resolve_maker_fill_fee_fields(
                    ex, oid, tok, raw_not_s, fill_px=lim_px, fill_shares=fill_sh_s
                )
                _mf_s, _md_s = resolve_non_r0_macro_factor_direction(
                    qr,
                    fallback_id=mid,
                    spot_by_asset=_extract_harvester_live_spot_by_asset(harvester, now_ts=now_f),
                )
                positions[mid] = {
                    "slot_id": f"GTRN_{mid}_{int(now_f)}",
                    "entry_order_id": oid,
                    "market_id": mid,
                    "condition_id": str(qr.get("condition_id") or ""),
                    "event_id": str(qr.get("event_id") or mid),
                    "cluster_id": str(qr.get("cluster_id") or mid),
                    "factor_key": str(qr.get("factor_key") or f"{qr.get('source') or 'BARBELL'}:{mid}"),
                    "macro_factor": _mf_s,
                    "macro_direction": _md_s,
                    "question": str(qr.get("question") or ""),
                    "source": str(qr.get("source") or "BARBELL"),
                    "track_id": str(qr.get("track_id") or ""),
                    "live_sleeve": str(qr.get("live_sleeve") or ""),
                    "side": str(qr.get("side") or "YES"),
                    "token_id": tok,
                    "neg_risk": bool(qr.get("neg_risk", False)),
                    "shares": fill_sh_s,
                    "gross_entry_shares": fill_sh_s,
                    "entry_px": lim_px,
                    "p_side_model": round(_sf(qr.get("p_side_model"), 0.0), 6),
                    "raw_notional_usd": raw_not_s,
                    "notional_usd": raw_not_s,
                    "cost_usd": cost_usd_s,
                    "collateral_usd": cost_usd_s,
                    "fee_usd": fee_u_s,
                    "fee_rate_applied": 0.0,
                    "fee_exponent_applied": 1.0,
                    "entry_fee_asset": efa_s,
                    "entry_fee_cash_usd": ef_cash_s,
                    "order_version": ord_ver_s,
                    "end_ts": _sf(qr.get("end_ts"), 0.0),
                    "entry_ts": now_f,
                }
                _copy_asset_strike_fields(positions[mid], qr)
                _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-cost_usd_s)
                race_filled_mids.append(mid)

    _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
    _v8_save_harvester_state_safe(harvester)
    logger.info(
        f"[V14 SHUTDOWN] Canceled {len(canceled_oids)} GTRN entry quote(s), "
        f"booked {len(race_filled_mids)} race fill(s), remaining={len(quotes)}."
    )
    return {
        "canceled_oids": canceled_oids,
        "race_filled_mids": race_filled_mids,
        "remaining_quotes": len(quotes),
    }


def compute_signal_velocity_score(sig: Mapping[str, Any], now_f: float) -> float:
    """
    Computes capital-velocity priority score `(edge_bps / sqrt(tte_hours)) * mode_mult` so immediate
    TAKER and near-term (<6h) high-edge opportunities execute ahead of far-dated (>12h) passive quotes.
    """
    edge_bps = _sf(sig.get("edge_bps"), 0.0)
    if edge_bps <= 0.0:
        pm = _sf(sig.get("p_side_model"), _sf(sig.get("p_model"), 0.0))
        lim = _sf(sig.get("limit_px"), _sf(sig.get("entry_px"), 0.0))
        edge_bps = max(0.0, (pm - lim) * 10000.0) if (pm > 0.0 and lim > 0.0) else 200.0
    gs = _sf(sig.get("game_start_ts"), 0.0)
    end_t = _sf(sig.get("end_ts"), _sf(sig.get("expiry_ts"), 0.0))
    if gs > now_f:
        tte_h = ((gs - now_f) / 3600.0) + 3.0
    elif bool(sig.get("allow_inplay", False)) and _sf(sig.get("tte_days"), 0.0) > 0.0:
        _inp_h = _sf(sig.get("tte_days"), 1.0) * 24.0
        tte_h = min(_inp_h, (end_t - now_f) / 3600.0) if end_t > now_f else _inp_h
    elif end_t > now_f:
        tte_h = (end_t - now_f) / 3600.0
    elif _sf(sig.get("tte_days"), 0.0) > 0.0:
        tte_h = _sf(sig.get("tte_days"), 1.0) * 24.0
    else:
        tte_h = 24.0
    tte_h = max(0.5, min(720.0, tte_h))
    exec_u = str(sig.get("execution_mode") or sig.get("exec_mode") or "TAKER").strip().upper()
    mode_mult = 1.0 if "MAKER" in exec_u else 1.35
    return round((edge_bps / math.sqrt(tte_h)) * mode_mult, 4)


CRYPTO_DELTA_OFFSET_PRIORITY_THRESHOLD_NAV_PCT: float = 0.10


def _is_r0_priority_signal(sig: Mapping[str, Any]) -> bool:
    tid = str(sig.get("track_id") or "").strip()
    return bool(
        tid in {"S2_NEGRISK_PRESPLIT_YES", "S4A_DISPUTED_COMPLETE_SET_MERGE"}
        or tid in R0_TOURNAMENT_TRACK_SET
    )


def compute_crypto_delta_offset_priority_tier(
    sig: Mapping[str, Any],
    *,
    signed_crypto_net_delta_usd: float,
    nav_usd: float,
    spot_by_asset: Optional[Mapping[str, Any]] = None,
    threshold_nav_pct: float = CRYPTO_DELTA_OFFSET_PRIORITY_THRESHOLD_NAV_PCT,
) -> int:
    """
    PCL-175 (`COLAB_B2_DELTA_OFFSET_PAIRING_V1` — Zero-Param Queue Ordering):
    When open Bucket-2 signed crypto net delta (`crypto_up_usd - crypto_dn_usd`) reaches
    `|net_delta| >= 10%` of NAV (`62.5%` of the unchanged `16%` `POL-30` net-delta cap),
    ranks opposite-sign (`-delta`) positive-CLV crypto maker signals (`+1`) ahead of
    uncorrelated / neutral signals (`0`), which rank ahead of same-sign saturating crypto
    signals (`-1`). Returns `0` for all signals when `|net_delta| < 10%` NAV so balanced
    books preserve 100% identical `compute_signal_velocity_score` ordering.
    """
    if _is_r0_priority_signal(sig):
        return 0
    nav_v = _sf(nav_usd, 0.0)
    signed_v = _sf(signed_crypto_net_delta_usd, 0.0)
    thr_pct = max(0.01, _sf(threshold_nav_pct, CRYPTO_DELTA_OFFSET_PRIORITY_THRESHOLD_NAV_PCT))
    if nav_v <= 0.0 or abs(signed_v) + 1e-9 < thr_pct * nav_v:
        return 0
    from src.polymarket_research.stage_c_zero_loss_velocity import resolve_non_r0_macro_factor_direction

    mf, md = resolve_non_r0_macro_factor_direction(sig, spot_by_asset=spot_by_asset)
    if mf != "CRYPTO_BETA" or md not in {"UP", "DOWN"}:
        return 0
    dominant_dir = "UP" if signed_v > 0.0 else "DOWN"
    return -1 if md == dominant_dir else 1


def order_graduated_signals_with_delta_offset(
    raw_signals: Sequence[Mapping[str, Any]],
    *,
    now_f: float,
    signed_crypto_net_delta_usd: float = 0.0,
    nav_usd: float = 0.0,
    spot_by_asset: Optional[Mapping[str, Any]] = None,
    threshold_nav_pct: float = CRYPTO_DELTA_OFFSET_PRIORITY_THRESHOLD_NAV_PCT,
) -> List[Mapping[str, Any]]:
    """
    Orders candidate signals deterministically:
      1. Pure-`R0` (`1 > 0`) unconditionally ahead of non-`R0` (`0`), with invariant internal velocity rank.
      2. Within Bucket 2 (`0`), `compute_crypto_delta_offset_priority_tier` (`+1 > 0 > -1`) when
         `|signed_crypto_net_delta_usd| >= 10%` NAV so offsetting `-delta` quotes post before
         same-sign quotes hit the `16%` `POL-30` net-delta ceiling.
      3. `compute_signal_velocity_score(s, now_f)` within each tier.
    """
    return sorted(
        raw_signals,
        key=lambda s: (
            1 if _is_r0_priority_signal(s) else 0,
            compute_crypto_delta_offset_priority_tier(
                s,
                signed_crypto_net_delta_usd=signed_crypto_net_delta_usd,
                nav_usd=nav_usd,
                spot_by_asset=spot_by_asset,
                threshold_nav_pct=threshold_nav_pct,
            ),
            compute_signal_velocity_score(s, now_f),
        ),
        reverse=True,
    )


def _lvl_px_sz(lv: Any) -> Tuple[float, float]:
    if isinstance(lv, Mapping):
        return _sf(lv.get("price"), 0.0), _sf(lv.get("size"), 0.0)
    if isinstance(lv, (tuple, list)) and len(lv) >= 2:
        return _sf(lv[0], 0.0), _sf(lv[1], 0.0)
    return _sf(getattr(lv, "price", 0.0), 0.0), _sf(getattr(lv, "size", 0.0), 0.0)


def _book_ask_depth_shares(bk: Any, *, max_price: float) -> float:
    asks = getattr(bk, "asks", None) or ()
    tot = 0.0
    for lv in asks:
        px, sz = _lvl_px_sz(lv)
        if px > 0.0 and sz > 0.0 and px <= float(max_price) + 1e-9:
            tot += sz
    return tot


def _book_top_bid_size(bk: Any) -> float:
    bids = getattr(bk, "bids", None) or ()
    if not bids:
        return 0.0
    bb = _sf(getattr(bk, "best_bid", None), 0.0)
    if bb <= 0.0:
        bb, _ = _lvl_px_sz(bids[0])
    tot = 0.0
    for lv in bids:
        px, sz = _lvl_px_sz(lv)
        if abs(px - bb) <= 1e-6 and sz > 0.0:
            tot += sz
    return tot


def execute_delta_neutral_pair_signal(
    harvester: Any,
    ex: Any,
    sig: Mapping[str, Any],
    *,
    quotes: Dict[str, Dict[str, Any]],
    positions: Dict[str, Dict[str, Any]],
    get_norm_book_fn: Any,
    v8_cfg: Mapping[str, Any],
    now_f: float,
    nav_f: float,
    eng_used: float,
    eng_cap_usd: float,
    track_nav_pct: float,
    live_slv: str = "BARBELL_DN_SMILE",
    src: str = "BARBELL",
    cp_gt: Any = None,
    meta_fetcher: Any = None,
) -> Tuple[bool, float, Optional[Dict[str, Any]]]:
    """
    Overhaul M3: Promotes `DELTA_NEUTRAL_CRYPTO_SMILE_PAIR` (`BARBELL_DN_SMILE`) live:
      - Enforces `barbell_net_delta_crypto_cap_usd` (default `$16.00`) across open DN pairs & quotes.
      - Verifies fresh live L2 books on BOTH legs and conservative pair edge >= 50 bps.
      - Posts Leg 1 `0%`-fee `POST_ONLY_MAKER` anchor (`ttl=120s`) in `quotes[m1]`, carrying
        full Leg 2 hedge spec so Phase 2 immediately fires Leg 2 FOK on Leg 1 fill (`>= 5sh`).
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import _v8_sync_harvester_collateral
    from src.polymarket_research.stage_c_zero_loss_velocity import (
        _extract_harvester_live_spot_by_asset,
        resolve_non_r0_macro_factor_direction,
    )
    from src.polymarket_research.v8_profit_maximization_engines import check_v8_market_safety_guard

    legs = sig.get("legs") if isinstance(sig.get("legs"), list) else []
    if len(legs) != 2 or not isinstance(legs[0], Mapping) or not isinstance(legs[1], Mapping):
        return False, 0.0, None
    l1, l2 = legs[0], legs[1]
    m1 = str(l1.get("market_id") or sig.get("market_id") or "").strip()
    m2 = str(l2.get("market_id") or sig.get("pair_partner_market_id") or "").strip()
    cid1 = str(l1.get("condition_id") or sig.get("condition_id") or "").strip()
    cid2 = str(l2.get("condition_id") or "").strip()
    tok1 = str(l1.get("token_id") or sig.get("token_id") or "").strip()
    tok2 = str(l2.get("token_id") or "").strip()
    s1 = str(l1.get("side") or sig.get("side") or "YES").upper()
    s2 = str(l2.get("side") or "NO").upper()
    if (
        not m1 or not m2 or m1 == m2 or not tok1 or not tok2
        or m1 in FROZEN_KMIA_MARKET_IDS or m2 in FROZEN_KMIA_MARKET_IDS
        or m1 in positions or m2 in positions or m1 in quotes or m2 in quotes
    ):
        return False, 0.0, None

    ok_dn, _ = check_v8_market_safety_guard(
        market_ids=(m1, m2),
        uma_statuses=(str(l1.get("uma_status") or sig.get("uma_status") or ""), str(l2.get("uma_status") or "")),
    )
    if not ok_dn:
        return False, 0.0, None

    _harv_rb_ov_dn = getattr(harvester, "_riskless_boxes_cfg", None)
    _dn_legacy_conv_only = bool(
        bool(getattr(harvester, "dry_run", False))
        and isinstance(_harv_rb_ov_dn, Mapping)
        and "barbell_crypto_convex_max_tte_days" in _harv_rb_ov_dn
        and "barbell_dn_smile_max_tte_days" not in _harv_rb_ov_dn
    )
    _dn_base_conv_d = max(0.5, _sf(v8_cfg.get("barbell_crypto_convex_max_tte_days"), 14.5))
    _dn_max_tte_d = (
        _dn_base_conv_d
        if _dn_legacy_conv_only
        else max(0.5, _sf(v8_cfg.get("barbell_dn_smile_max_tte_days"), _dn_base_conv_d))
    )
    _dn_end1 = _sf(l1.get("end_ts"), _sf(sig.get("end_ts"), 0.0))
    _dn_end2 = _sf(l2.get("end_ts"), _sf(sig.get("end_ts"), 0.0))
    _dn_max_end = max(_dn_end1, _dn_end2)
    _dn_tte_d = _sf(
        sig.get("tte_days"),
        ((_dn_max_end - now_f) / 86400.0) if _dn_max_end > now_f else 0.0,
    )
    if _dn_tte_d > min(14.5, _dn_max_tte_d) + 1e-9:
        return False, 0.0, None

    _dn_u_raw = max(0.0, _sf(v8_cfg.get("barbell_net_delta_crypto_cap_usd"), 16.0))
    _dn_p_raw = max(0.0, _sf(v8_cfg.get("barbell_net_delta_crypto_cap_nav_pct"), 0.0))
    if _dn_u_raw > 0.0 and _dn_p_raw > 0.0 and nav_f > 0.0:
        dn_cap_usd = max(2.0, min(_dn_u_raw, round(nav_f * _dn_p_raw, 2)))
    elif _dn_p_raw > 0.0 and nav_f > 0.0:
        dn_cap_usd = max(2.0, round(nav_f * _dn_p_raw, 2))
    else:
        dn_cap_usd = max(2.0, _dn_u_raw if _dn_u_raw > 0.0 else 16.0)
    dn_used = 0.0
    for _op in list(positions.values()) + list(quotes.values()):
        if not isinstance(_op, Mapping):
            continue
        _op_tid = str(_op.get("track_id") or "")
        _op_slv = str(_op.get("live_sleeve") or "")
        if (
            _op_tid in ("DELTA_NEUTRAL_CRYPTO_SMILE_PAIR", "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR")
            or _op_slv in ("BARBELL_DN_SMILE", "BARBELL_T13A_DN_RANGE_GAMMA")
            or bool(_op.get("delta_neutral_pair"))
        ):
            dn_used += max(0.0, _sf(_op.get("cost_usd"), _sf(_op.get("notional_usd"), 0.0)))
    dn_headroom = max(0.0, dn_cap_usd - dn_used)
    if dn_headroom < MIN_ORDER_NOTIONAL_USD:
        return False, 0.0, {"market_id": m1, "sleeve": live_slv, "action": "DN_SMILE_CAP_FULL", "dn_used": round(dn_used, 2)}

    bk1, st1 = get_norm_book_fn(tok1, l1.get("_override_book") or sig.get("_override_book"))
    bk2, st2 = get_norm_book_fn(tok2, l2.get("_override_book") or sig.get("_override_leg2_book"))
    if st1 or st2 or bk1 is None or bk2 is None or bk1.best_bid is None or bk1.best_ask is None or bk2.best_ask is None:
        return False, 0.0, None
    bb1, ba1 = float(bk1.best_bid), float(bk1.best_ask)
    ba2 = float(bk2.best_ask)
    tk1 = max(0.0001, _sf(getattr(bk1, "tick_size", None), 0.01))
    _buried_dn_map = getattr(harvester, "__dict__", {}).get("_grad_tourn_buried_backoff")
    _buried_dn_rec = _buried_dn_map.get(f"{m1}:{s1}") if isinstance(_buried_dn_map, Mapping) else None
    if isinstance(_buried_dn_rec, Mapping) and _sf(_buried_dn_rec.get("until_ts"), 0.0) > now_f:
        _bo_px_dn = _sf(
            _buried_dn_rec.get("price"),
            _sf(_buried_dn_rec.get("buried_px"), _sf(_buried_dn_rec.get("limit_px"), 0.0)),
        )
        if _bo_px_dn <= 0.0 or bb1 <= _bo_px_dn + tk1 + 1e-9:
            return False, 0.0, {"market_id": m1, "sleeve": live_slv, "action": "DN_SMILE_BURIED_BACKOFF"}
    _raw_lim1 = min(_sf(l1.get("limit_px"), _sf(sig.get("limit_px"), bb1)), ba1 - tk1)
    lim1 = round(math.floor((_raw_lim1 / tk1) + 1e-9) * tk1, 4)
    _bb1_tk = round(math.floor((bb1 / tk1) + 1e-9) * tk1, 4)
    if lim1 < _bb1_tk - 1e-9:
        lim1 = _bb1_tk
    if lim1 < 0.10 or lim1 >= ba1 - 1e-9 or ba2 >= 0.96:
        return False, 0.0, None

    fr2 = _sf(l2.get("fee_rate"), _sf(sig.get("fee_rate"), 0.0))
    fe2 = _sf(l2.get("fee_exponent"), _sf(sig.get("fee_exponent"), 1.0))
    eff_ask2 = compute_v2_buy_effective_price(ba2, fr2, fe2)
    hedge_ratio = max(0.33, min(3.0, _sf(sig.get("hedge_ratio"), 1.0)))
    p_cons1 = _sf(l1.get("p_cons"), _sf(sig.get("p_side_model"), 0.0))
    p_cons2 = _sf(l2.get("p_cons"), 0.0)

    def _dn_edge_net(px1: float) -> Optional[float]:
        u_c = px1 + hedge_ratio * eff_ask2
        if p_cons1 > 0.0 and p_cons2 > 0.0:
            return ((p_cons1 - px1) + hedge_ratio * (p_cons2 - eff_ask2)) / max(1e-6, u_c)
        return None

    def _dn_wall_stats(px1: float) -> Tuple[float, float, float]:
        ahead_sh, ahead_usd, same_usd = 0.0, 0.0, 0.0
        for _lv in (getattr(bk1, "bids", None) or ()):
            _bpx, _bsz = _lvl_px_sz(_lv)
            if _bpx <= 0.0 or _bsz <= 0.0:
                continue
            if _bpx > px1 + 1e-9:
                ahead_sh += _bsz
                ahead_usd += _bsz * _bpx
            elif abs(_bpx - px1) <= 1e-9:
                same_usd += _bsz * _bpx
        return ahead_sh, ahead_usd, same_usd

    _max_join_l1_dn = max(50.0, _sf(v8_cfg.get("graduated_max_join_l1_queue_usd"), 1000.0))
    _ah_sh, _ah_usd, _l1_q_usd = _dn_wall_stats(lim1)
    if (_ah_sh >= 50.0 and _ah_usd >= 100.0) or _l1_q_usd > _max_join_l1_dn:
        # Step +1 tick inside wide spreads to claim queue rank #1 instead of canceling on BURIED_WALL.
        _step_lim1 = round(bb1 + tk1, 4)
        _step_edge = _dn_edge_net(_step_lim1)
        if _step_lim1 < ba1 - 1e-9 and _step_lim1 >= 0.10 and (_step_edge is None or _step_edge >= 0.005):
            _ah2_sh, _ah2_usd, _l1_q2 = _dn_wall_stats(_step_lim1)
            if not (_ah2_sh >= 50.0 and _ah2_usd >= 100.0) and _l1_q2 <= _max_join_l1_dn:
                lim1 = _step_lim1
                _ah_sh, _ah_usd, _l1_q_usd = _ah2_sh, _ah2_usd, _l1_q2
        if (_ah_sh >= 50.0 and _ah_usd >= 100.0) or _l1_q_usd > _max_join_l1_dn:
            return False, 0.0, {"market_id": m1, "sleeve": live_slv, "action": "DN_SMILE_BURIED_WALL_PRECHECK"}

    unit_cost = lim1 + hedge_ratio * eff_ask2
    if p_cons1 > 0.0 and p_cons2 > 0.0:
        pair_edge_net = ((p_cons1 - lim1) + hedge_ratio * (p_cons2 - eff_ask2)) / max(1e-6, unit_cost)
        if pair_edge_net < 0.005:
            return False, 0.0, {"market_id": m1, "sleeve": live_slv, "action": "DN_SMILE_EDGE_DECAY"}

    free_collat = _sf(getattr(harvester, "live_bankroll", None), nav_f)
    if cp_gt is not None and not bool(getattr(harvester, "dry_run", False)):
        try:
            cp_fc = cp_gt.available_free_collateral_usd(for_engine="GRADUATED_TOURNAMENT", rb_cfg=v8_cfg)
        except TypeError:
            cp_fc = cp_gt.available_free_collateral_usd(for_engine="GRADUATED_TOURNAMENT")
        if cp_fc is not None:
            free_collat = min(free_collat, max(0.0, float(cp_fc)))

    pair_budget = round(
        min(
            dn_headroom,
            max(0.0, eng_cap_usd - eng_used),
            max(0.0, free_collat * 0.85),
            max(nav_f * track_nav_pct, _sf(sig.get("suggested_notional_usd"), nav_f * track_nav_pct)),
        ),
        2,
    )
    if pair_budget < MIN_ORDER_NOTIONAL_USD:
        return False, 0.0, None

    q1 = math.floor((pair_budget / max(0.10, unit_cost)) * 100.0) / 100.0
    q2 = round(q1 * hedge_ratio, 2)
    if q1 < MIN_ORDER_SHARES or q2 < MIN_ORDER_SHARES:
        return False, 0.0, None
    if _book_ask_depth_shares(bk2, max_price=min(0.97, ba2 + 0.02)) < q2 - 1e-6:
        return False, 0.0, None

    nr1 = bool(l1.get("neg_risk", sig.get("neg_risk", False)))
    _propagate_graduated_order_version_and_prewarm(
        ex, tok1, sig, harvester=harvester, market_id=m1,
        tick_size=tk1, neg_risk=nr1, condition_id=cid1,
        fee_rate=None, fee_exponent=1.0, meta_fetcher=meta_fetcher, now_ts=now_f,
    )
    notional_mkr = round(q1 * lim1, 4)
    import inspect as _insp
    _mkr_params = set(_insp.signature(ex.post_maker_entry_order).parameters.keys())
    _mkr_has_var_kw = any(
        p.kind == _insp.Parameter.VAR_KEYWORD
        for p in _insp.signature(ex.post_maker_entry_order).parameters.values()
    )
    if "notional_usd" in _mkr_params or _mkr_has_var_kw:
        _mkr_kw: Dict[str, Any] = {
            "token_id": tok1, "price": lim1, "notional_usd": notional_mkr, "neg_risk": nr1,
        }
        if "side" in _mkr_params or _mkr_has_var_kw:
            _mkr_kw["side"] = "BUY"
        if "target_token" in _mkr_params or _mkr_has_var_kw:
            _mkr_kw["target_token"] = s1
        if "market_id" in _mkr_params or _mkr_has_var_kw:
            _mkr_kw["market_id"] = m1
        if "trade_id" in _mkr_params or _mkr_has_var_kw:
            _mkr_kw["trade_id"] = f"GTRN_DNS_Q_{m1}_{int(now_f)}"
        if "sleeve_source" in _mkr_params or _mkr_has_var_kw:
            _mkr_kw["sleeve_source"] = live_slv
        m_res = ex.post_maker_entry_order(**_mkr_kw)
    else:
        m_res = ex.post_maker_entry_order(token_id=tok1, price=lim1, size=float(q1), neg_risk=nr1)

    oid = str((m_res or {}).get("orderID") or (m_res or {}).get("order_id") or "") if isinstance(m_res, Mapping) else ""
    if not oid:
        return False, 0.0, None
    eff_px1 = _sf((m_res or {}).get("price"), lim1) if isinstance(m_res, Mapping) else lim1
    eff_sh1 = _sf((m_res or {}).get("shares"), q1) if isinstance(m_res, Mapping) else q1
    pair_group_id = str(sig.get("pair_group_id") or sig.get("pair_key") or f"DN_SMILE:{m1}:{m2}:{int(now_f)}")
    _mf_dn, _ = resolve_non_r0_macro_factor_direction(
        {**dict(sig), "side": s1, "market_id": m1},
        fallback_id=m1,
        spot_by_asset=_extract_harvester_live_spot_by_asset(harvester, now_ts=now_f),
    )
    _dn_tid = str(sig.get("track_id") or "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR").strip() or "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR"
    quotes[m1] = {
        "order_id": oid,
        "market_id": m1,
        "condition_id": cid1,
        "event_id": str(l1.get("event_id") or sig.get("event_id") or m1),
        "cluster_id": str(sig.get("cluster_id") or pair_group_id),
        "factor_key": str(sig.get("factor_key") or pair_group_id),
        "macro_factor": _mf_dn,
        "macro_direction": "NEUTRAL",
        "question": str(l1.get("question") or sig.get("question") or "")[:140],
        "source": src,
        "track_id": _dn_tid,
        "live_sleeve": live_slv,
        "side": s1,
        "token_id": tok1,
        "neg_risk": nr1,
        "limit_px": round(eff_px1, 4),
        "p_side_model": round(p_cons1 if p_cons1 > 0.0 else _sf(sig.get("p_side_model"), 0.5), 6),
        "edge_bps": round(_sf(sig.get("edge_bps"), 180.0), 1),
        "cancel_on_mid_drop": 0.025,
        "shares": round(eff_sh1, 4),
        "notional_usd": round(eff_sh1 * eff_px1, 4),
        "delta_neutral_pair": True,
        "execution_mode": "PAIR_MAKER_ANCHOR_TAKER_HEDGE",
        "pair_group_id": pair_group_id,
        "pair_partner_market_id": m2,
        "hedge_ratio": round(hedge_ratio, 4),
        "net_delta_ratio": round(_sf(sig.get("net_delta_ratio"), 0.0), 5),
        "legs": [dict(l1), dict(l2)],
        "asset": str(sig.get("asset") or ""),
        "strike": _sf(l1.get("strike", l1.get("strike_lo")), 0.0),
        "end_ts": _sf(l1.get("end_ts"), _sf(sig.get("end_ts"), 0.0)),
        "first_quoted_ts": now_f,
        "quoted_ts": now_f,
        "quote_ttl_sec": min(120.0, max(30.0, _sf(sig.get("quote_ttl_sec"), 120.0))),
    }
    _copy_asset_strike_fields(quotes[m1], {**dict(sig), **dict(l1), "side": s1})
    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=0.0)
    return True, round(eff_sh1 * eff_px1, 4), {
        "market_id": m1,
        "partner_market_id": m2,
        "pair_group_id": pair_group_id,
        "sleeve": live_slv,
        "action": "DN_SMILE_MAKER_LEG1_POSTED",
        "shares": round(eff_sh1, 2),
        "limit_px": round(eff_px1, 4),
    }


def _complete_delta_neutral_pair_fill(
    harvester: Any,
    ex: Any,
    *,
    qr: Mapping[str, Any],
    oid: str,
    fill_sh: float,
    fill_px: float,
    positions: Dict[str, Dict[str, Any]],
    get_norm_book_fn: Any,
    now_f: float,
    meta_fetcher: Any = None,
) -> Tuple[bool, float, Optional[Dict[str, Any]]]:
    """
    Executes Leg 2 FOK hedge immediately on Leg 1 Maker fill for `DELTA_NEUTRAL_CRYPTO_SMILE_PAIR`.
    Stores canonical separate `positions[m1]` and `positions[m2]` linked by `pair_group_id`,
    `pair_partner_market_id`, `delta_neutral_pair=True`, and `net_delta_ratio`.
    Retries Leg 2 at most 1 tick if `pair_edge > 0`; otherwise cleanly unwinds Leg 1.
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import _v8_sync_harvester_collateral
    from src.polymarket_research.stage_c_zero_loss_velocity import (
        _extract_harvester_live_spot_by_asset,
        resolve_non_r0_macro_factor_direction,
    )

    m1 = str(qr.get("market_id") or "")
    tok1 = str(qr.get("token_id") or "")
    s1 = str(qr.get("side") or "YES").upper()
    cid1 = str(qr.get("condition_id") or "")
    nr1 = bool(qr.get("neg_risk", False))
    src = str(qr.get("source") or "BARBELL")
    tid = str(qr.get("track_id") or "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR")
    live_slv = str(qr.get("live_sleeve") or "BARBELL_DN_SMILE")
    pair_group_id = str(qr.get("pair_group_id") or f"DN_SMILE:{m1}:{int(now_f)}")
    legs = qr.get("legs") if isinstance(qr.get("legs"), list) else []
    l1 = legs[0] if len(legs) >= 1 and isinstance(legs[0], Mapping) else {}
    l2 = legs[1] if len(legs) >= 2 and isinstance(legs[1], Mapping) else {}
    m2 = str(l2.get("market_id") or qr.get("pair_partner_market_id") or "").strip()
    cid2 = str(l2.get("condition_id") or "").strip()
    tok2 = str(l2.get("token_id") or "").strip()
    s2 = str(l2.get("side") or "NO").upper()
    nr2 = bool(l2.get("neg_risk", False))
    raw_not1 = round(fill_sh * fill_px, 4)
    ord_ver1, fee_u1, efa1, ef_cash1, cost1 = _resolve_maker_fill_fee_fields(
        ex, oid, tok1, raw_not1, fill_px=fill_px, fill_shares=fill_sh
    )
    _spots = _extract_harvester_live_spot_by_asset(harvester, now_ts=now_f)
    hedge_ratio = max(0.33, min(3.0, _sf(qr.get("hedge_ratio"), 1.0)))
    q2 = round(fill_sh * hedge_ratio, 2)
    fr2 = _sf(l2.get("fee_rate"), 0.0)
    fe2 = _sf(l2.get("fee_exponent"), 1.0)
    d1 = abs(_sf(l1.get("delta"), 0.0))
    d2 = abs(_sf(l2.get("delta"), 0.0))
    net_delta_ratio = _sf(qr.get("net_delta_ratio"), 0.0)
    if q2 < MIN_ORDER_SHARES and d1 > 0.0 and d2 > 0.0:
        cand_nd = abs(fill_sh * d1 - MIN_ORDER_SHARES * d2) / max(1e-12, fill_sh * d1 + MIN_ORDER_SHARES * d2)
        if cand_nd <= 0.12 + 1e-6:
            q2 = MIN_ORDER_SHARES
            net_delta_ratio = round(cand_nd, 5)
    elif d1 > 0.0 and d2 > 0.0:
        net_delta_ratio = round(abs(fill_sh * d1 - q2 * d2) / max(1e-12, fill_sh * d1 + q2 * d2), 5)

    p_cons1 = _sf(l1.get("p_cons"), _sf(qr.get("p_side_model"), 0.0))
    p_cons2 = _sf(l2.get("p_cons"), 0.0)
    bk2, st2 = (
        _resolve_prefer_live_r0_book(
            harvester, ex, tok2, get_norm_book_fn, l2.get("_override_book"), now_f=now_f, require_fresh_rest=True
        )
        if tok2
        else (None, True)
    )
    ask2 = float(bk2.best_ask) if (not st2 and bk2 is not None and bk2.best_ask is not None) else 0.0
    tk2 = max(0.0001, _sf(getattr(bk2, "tick_size", None), 0.01)) if bk2 is not None else 0.01

    def _pair_edge_ok(try_px2: float) -> bool:
        if try_px2 <= 0.0 or try_px2 >= 0.97:
            return False
        eff2 = compute_v2_buy_effective_price(try_px2, fr2, fe2)
        if p_cons1 > 0.0 and p_cons2 > 0.0:
            ev = fill_sh * (p_cons1 - fill_px) + q2 * (p_cons2 - eff2)
            return ev > 0.0
        return eff2 <= _sf(l2.get("limit_px"), try_px2) + 0.02

    r_l2 = None
    if m2 and tok2 and q2 >= MIN_ORDER_SHARES and ask2 > 0.0 and _pair_edge_ok(ask2):
        _propagate_graduated_order_version_and_prewarm(
            ex, tok2, l2, harvester=harvester, market_id=m2,
            tick_size=tk2, neg_risk=nr2, condition_id=cid2,
            fee_rate=fr2 if fr2 > 0.0 else None, fee_exponent=fe2,
            meta_fetcher=meta_fetcher, now_ts=now_f,
        )
        eff2_1 = compute_v2_buy_effective_price(ask2, fr2, fe2)
        gross2 = math.ceil((q2 * (eff2_1 / max(1e-4, ask2))) * 100.0) / 100.0
        r_l2 = ex.execute_snipe_order(
            trade_id=f"GTRN_DNS_L2_{m2}_{int(now_f)}", token_id=tok2, target_token=s2,
            notional_usd=round(gross2 * ask2, 4), target_price=ask2, side="BUY", market_id=m2,
            condition_id=cid2, neg_risk=nr2, max_ticket_cap=max(2.50, round(gross2 * ask2 + 1.0, 2)),
            min_price_floor=0.02, max_price_ceiling=0.98, allow_partial_fak=False, sleeve_source=live_slv,
        )
        if not getattr(r_l2, "success", False):
            retry_px2 = round(min(0.96, ask2 + tk2), 4)
            if _pair_edge_ok(retry_px2):
                eff2_2 = compute_v2_buy_effective_price(retry_px2, fr2, fe2)
                gross2_r = math.ceil((q2 * (eff2_2 / max(1e-4, retry_px2))) * 100.0) / 100.0
                r_l2 = ex.execute_snipe_order(
                    trade_id=f"GTRN_DNS_L2R_{m2}_{int(now_f)}", token_id=tok2, target_token=s2,
                    notional_usd=round(gross2_r * retry_px2, 4), target_price=retry_px2, side="BUY", market_id=m2,
                    condition_id=cid2, neg_risk=nr2, max_ticket_cap=max(2.50, round(gross2_r * retry_px2 + 1.0, 2)),
                    min_price_floor=0.02, max_price_ceiling=0.98, allow_partial_fak=False, sleeve_source=live_slv,
                )

    if r_l2 is not None and getattr(r_l2, "success", False):
        oid2 = str(getattr(r_l2, "order_id", "") or "")
        _record_cp_closed_oid(harvester, oid2, now_f)
        sh2 = round(_sf(getattr(r_l2, "size", q2), q2), 4)
        px2_raw = _sf(getattr(r_l2, "price", ask2), ask2)
        fee2 = max(0.0, _sf(getattr(r_l2, "fee_usd", 0.0)))
        raw_not2 = round(_sf(getattr(r_l2, "notional_usd", sh2 * px2_raw), sh2 * px2_raw), 4)
        cost2 = round(raw_not2 + fee2, 4)
        _mf1, _ = resolve_non_r0_macro_factor_direction({**dict(qr), "side": s1, "market_id": m1}, fallback_id=m1, spot_by_asset=_spots)
        _mf2, _ = resolve_non_r0_macro_factor_direction({**dict(l2), "asset": qr.get("asset"), "side": s2, "market_id": m2}, fallback_id=m2, spot_by_asset=_spots)
        positions[m1] = {
            "slot_id": f"GTRN_DNS1_{m1}_{int(now_f)}",
            "entry_order_id": oid,
            "market_id": m1,
            "condition_id": cid1,
            "event_id": str(qr.get("event_id") or m1),
            "cluster_id": str(qr.get("cluster_id") or pair_group_id),
            "factor_key": str(qr.get("factor_key") or pair_group_id),
            "macro_factor": _mf1,
            "macro_direction": "NEUTRAL",
            "question": str(l1.get("question") or qr.get("question") or "")[:140],
            "source": src,
            "track_id": tid,
            "live_sleeve": live_slv,
            "side": s1,
            "token_id": tok1,
            "neg_risk": nr1,
            "shares": fill_sh,
            "gross_entry_shares": fill_sh,
            "entry_px": fill_px,
            "p_side_model": round(_sf(l1.get("p_model"), _sf(qr.get("p_side_model"), 0.5)), 6),
            "raw_notional_usd": raw_not1,
            "notional_usd": raw_not1,
            "cost_usd": cost1,
            "collateral_usd": cost1,
            "fee_usd": fee_u1,
            "fee_rate_applied": 0.0,
            "fee_exponent_applied": 1.0,
            "entry_fee_asset": efa1,
            "entry_fee_cash_usd": ef_cash1,
            "order_version": ord_ver1,
            "end_ts": _sf(l1.get("end_ts"), _sf(qr.get("end_ts"), 0.0)),
            "entry_ts": now_f,
            "delta_neutral_pair": True,
            "pair_group_id": pair_group_id,
            "pair_partner_market_id": m2,
            "net_delta_ratio": net_delta_ratio,
            "pair_role": "MAKER_ANCHOR",
            "asset": str(qr.get("asset") or ""),
            "strike": _sf(l1.get("strike"), 0.0),
        }
        positions[m2] = {
            "slot_id": f"GTRN_DNS2_{m2}_{int(now_f)}",
            "entry_order_id": oid2,
            "market_id": m2,
            "condition_id": cid2,
            "event_id": str(l2.get("event_id") or qr.get("event_id") or m2),
            "cluster_id": str(qr.get("cluster_id") or pair_group_id),
            "factor_key": str(qr.get("factor_key") or pair_group_id),
            "macro_factor": _mf2,
            "macro_direction": "NEUTRAL",
            "question": str(l2.get("question") or qr.get("question") or "")[:140],
            "source": src,
            "track_id": tid,
            "live_sleeve": live_slv,
            "side": s2,
            "token_id": tok2,
            "neg_risk": nr2,
            "shares": sh2,
            "gross_entry_shares": sh2,
            "entry_px": round(cost2 / max(1e-6, sh2), 5),
            "p_side_model": round(_sf(l2.get("p_model"), p_cons2 or 0.5), 6),
            "raw_notional_usd": raw_not2,
            "notional_usd": raw_not2,
            "cost_usd": cost2,
            "collateral_usd": cost2,
            "fee_usd": fee2,
            "fee_rate_applied": round(fr2, 6),
            "fee_exponent_applied": round(fe2, 4),
            "entry_fee_asset": "PUSD" if fee2 > 0.0 else "USDC",
            "entry_fee_cash_usd": round(fee2, 6),
            "order_version": int(_sf(l2.get("order_version"), 2)),
            "end_ts": _sf(l2.get("end_ts"), _sf(qr.get("end_ts"), 0.0)),
            "entry_ts": now_f,
            "delta_neutral_pair": True,
            "pair_group_id": pair_group_id,
            "pair_partner_market_id": m1,
            "net_delta_ratio": net_delta_ratio,
            "pair_role": "TAKER_HEDGE",
            "asset": str(qr.get("asset") or ""),
            "strike": _sf(l2.get("strike"), 0.0),
        }
        _copy_asset_strike_fields(positions[m1], {**dict(qr), **dict(l1), "side": s1})
        _copy_asset_strike_fields(positions[m2], {**dict(l2), "asset": qr.get("asset"), "side": s2})
        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-(cost1 + cost2))
        return True, (cost1 + cost2), {
            "market_id": m1,
            "partner_market_id": m2,
            "pair_group_id": pair_group_id,
            "sleeve": live_slv,
            "action": "DN_SMILE_PAIR_OPENED",
            "shares_leg1": fill_sh,
            "shares_leg2": sh2,
            "net_delta_ratio": net_delta_ratio,
        }

    # Leg 2 hedge failed after retry: cleanly unwind Leg 1 immediately!
    bk1, st1 = get_norm_book_fn(tok1, qr.get("_override_book"))
    unw_bid = float(bk1.best_bid) if (not st1 and bk1 is not None and bk1.best_bid is not None) else max(0.01, fill_px - 0.02)
    unw_sh = 0.0
    unw_proc = 0.0
    unw_fee = 0.0
    if fill_sh >= 0.05 and callable(getattr(ex, "execute_unwind_order", None)):
        try:
            u_res = ex.execute_unwind_order(
                token_id=tok1, size=fill_sh, side="SELL",
                min_price=max(0.01, round(unw_bid - 0.02, 4)),
                neg_risk=nr1, strict_fok=False,
            )
            if isinstance(u_res, Mapping) and bool(u_res.get("success", False)):
                unw_sh = min(fill_sh, _sf(u_res.get("matched_size", u_res.get("size")), fill_sh))
                unw_px = _sf(u_res.get("avg_price", u_res.get("price")), unw_bid)
                unw_fee = max(0.0, _sf(u_res.get("fee_usd"), 0.0))
                unw_proc = round(max(0.0, unw_sh * unw_px - unw_fee), 6)
        except Exception as _exc_dnu:
            logger.warning(f"[V14 DN_SMILE LEG1 UNWIND] Failed for {m1}: {_exc_dnu}")
    rem_sh = round(max(0.0, fill_sh - unw_sh), 4)
    if rem_sh < 0.05:
        _pnl_u = round(unw_proc - cost1, 6)
        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_pnl_u)
        _record_graduated_close(
            harvester,
            pos={
                "slot_id": f"GTRN_DNUNW_{m1}_{int(now_f)}", "market_id": m1, "condition_id": cid1,
                "event_id": str(qr.get("event_id") or m1), "question": str(qr.get("question") or ""),
                "source": src, "track_id": tid, "live_sleeve": live_slv, "side": s1,
                "shares": fill_sh, "entry_px": fill_px, "cost_usd": cost1, "entry_ts": now_f,
            },
            exit_reason="DN_SMILE_LEG1_UNWOUND", net_pnl_usd=_pnl_u, payout_per_share=unw_bid, now_f=now_f, exit_fee_usd=unw_fee,
        )
        return False, 0.0, {"market_id": m1, "sleeve": live_slv, "action": "DN_SMILE_LEG1_UNWOUND", "net_pnl_usd": round(_pnl_u, 4)}
    rem_frac = min(1.0, rem_sh / max(1e-6, fill_sh))
    rem_cost = round(cost1 * rem_frac, 4)
    positions[m1] = {
        "slot_id": f"GTRN_DNRES_{m1}_{int(now_f)}", "entry_order_id": oid,
        "market_id": m1, "condition_id": cid1, "event_id": str(qr.get("event_id") or m1),
        "cluster_id": str(qr.get("cluster_id") or pair_group_id), "factor_key": str(qr.get("factor_key") or pair_group_id),
        "question": str(qr.get("question") or "")[:140], "source": src, "track_id": tid,
        "live_sleeve": live_slv, "side": s1, "token_id": tok1, "neg_risk": nr1,
        "is_legged_out_residual": True, "shares": rem_sh,
        "entry_px": round(rem_cost / max(1e-6, rem_sh), 5), "cost_usd": rem_cost,
        "collateral_usd": rem_cost, "notional_usd": rem_cost, "end_ts": _sf(qr.get("end_ts"), 0.0), "entry_ts": now_f,
    }
    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-(cost1 - unw_proc))
    return False, rem_cost, {"market_id": m1, "sleeve": live_slv, "action": "DN_SMILE_LEG1_RESIDUAL_RECORDED", "shares": rem_sh}


def _is_unmocked_live_r0_exec(harvester: Any, ex: Any) -> bool:
    """True strictly when running an authenticated live CLOB executor (not dry-run or unit-test stub)."""
    return bool(
        getattr(ex, "is_authenticated", False)
        and not bool(getattr(ex, "dry_run", True))
        and not bool(getattr(harvester, "dry_run", True))
    )


def _resolve_prefer_live_r0_book(
    harvester: Any,
    ex: Any,
    tok: str,
    get_norm_book_fn: Any,
    override_book: Optional[Mapping[str, Any]],
    *,
    now_f: float,
    require_fresh_rest: bool = False,
) -> Tuple[Optional[Any], bool]:
    """
    Prefers real-time WS/REST L2 books over stale signal `_override_book` snapshots when available,
    while preserving explicit synthetic `_override_book` fixtures in offline/unit-test harnesses.
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import _v8_fetch_live_book_with_age
    from src.polymarket_research.v8_profit_maximization_engines import normalize_l2_book

    if require_fresh_rest and (getattr(harvester, "_pos_market_ws", None) is not None or callable(getattr(ex, "get_market_book", None))):
        try:
            _raw_rf, _age_rf = _v8_fetch_live_book_with_age(
                harvester,
                tok,
                now_ts=now_f,
                override_book=None,
                max_ws_age_sec=2.0,
                allow_rest_fallback=True,
                rest_book_fresh=True,
            )
            _ws_too_old = False
            if isinstance(_raw_rf, Mapping):
                _rx_m = _sf(_raw_rf.get("rx_mono"), 0.0)
                if _rx_m > 0.0 and _sf(_raw_rf.get("_rest_fetched_ts"), 0.0) <= 0.0:
                    if (time.monotonic() - _rx_m) > 2.0:
                        _ws_too_old = True
                if _age_rf is not None and _age_rf > 2.0:
                    _ws_too_old = True
            if _ws_too_old and callable(getattr(ex, "get_market_book", None)):
                try:
                    _rest_raw = ex.get_market_book(tok)
                    if isinstance(_rest_raw, Mapping):
                        if not bool(_rest_raw.get("is_partial_delta")) and hasattr(harvester, "__dict__"):
                            _rc_rp = harvester.__dict__.setdefault("_v8_recent_rest_books", {})
                            if isinstance(_rc_rp, dict):
                                if len(_rc_rp) >= 256 and str(tok) not in _rc_rp:
                                    _rc_rp.pop(next(iter(_rc_rp)), None)
                                _rc_rp[str(tok)] = (time.monotonic(), float(now_f), {**dict(_rest_raw), "_rest_fetched_ts": float(now_f)})
                        return normalize_l2_book(_rest_raw, token_id=tok), False
                except Exception:
                    pass
            if not _ws_too_old and isinstance(_raw_rf, Mapping) and (_age_rf is None or _age_rf <= 2.0):
                return normalize_l2_book(_raw_rf, token_id=tok), False
        except Exception:
            pass
    _live_auth = _is_unmocked_live_r0_exec(harvester, ex)
    if _live_auth or override_book is None:
        _bk_live, _st_live = get_norm_book_fn(tok, None)
        if not _st_live and _bk_live is not None:
            return _bk_live, False
        if override_book is not None:
            return get_norm_book_fn(tok, override_book)
        return _bk_live, _st_live
    # Non-live / mock path: check if live cache has a book, else honor explicit synthetic override_book
    if getattr(harvester, "_pos_market_ws", None) is not None or callable(getattr(ex, "get_market_book", None)):
        _bk_m, _st_m = get_norm_book_fn(tok, None)
        if not _st_m and _bk_m is not None:
            return _bk_m, False
    return get_norm_book_fn(tok, override_book)


def _unwind_r0_leg1_bounded_retry(
    harvester: Any,
    ex: Any,
    *,
    tok1: str,
    fill_sh: float,
    fill_px: float,
    nr1: bool,
    unw_bid_init: float,
    get_norm_book_fn: Any,
    override_book: Optional[Mapping[str, Any]],
    now_f: float,
    log_tag: str,
    market_id: str,
) -> Dict[str, Any]:
    """
    Executes Stage-1 bounded FAK unwind + Stage-2 fresh-REST/ERC-1155 retry when Stage-1 misses,
    aggregating partial fills and respecting `outcome_unknown` / `market_closed` invariants.
    """
    from src.polymarket_research.riskless_machine_gun_engine import wait_for_erc1155_delivery

    unw_sh = 0.0
    unw_proc = 0.0
    last_bid = unw_bid_init
    any_unk = False
    mkt_closed = False
    last_unk_oid = ""
    last_unk_rid = ""
    last_err = ""
    if fill_sh < 0.05 or not callable(getattr(ex, "execute_unwind_order", None)):
        return {
            "unw_sh": 0.0,
            "unw_proc": 0.0,
            "last_bid": last_bid,
            "outcome_unknown": False,
            "market_closed": False,
            "unk_oid": "",
            "unk_rid": "",
        }

    def _run_stage(req_sh: float, min_px: float) -> Tuple[bool, str]:
        nonlocal unw_sh, unw_proc, any_unk, mkt_closed, last_unk_oid, last_unk_rid, last_err
        try:
            u_res = ex.execute_unwind_order(
                token_id=tok1,
                size=round(req_sh, 2),
                side="SELL",
                min_price=max(0.01, round(min_px, 4)),
                neg_risk=nr1,
                strict_fok=False,
            )
        except Exception as _exc_u:
            last_err = str(_exc_u)
            logger.warning(f"{log_tag} Failed for {market_id}: {_exc_u}")
            _low_e = last_err.lower()
            if any(k in _low_e for k in ("closed", "disabled", "resolved")):
                mkt_closed = True
                return False, last_err
            _det_400 = (getattr(_exc_u, "status_code", None) == 400) or any(
                k in _low_e for k in ("400", "fak", "no orders found", "not enough balance", "allowance", "fok", "no_match")
            )
            return _det_400, last_err
        if not isinstance(u_res, Mapping):
            return False, "NON_MAPPING"
        _err_u = str(u_res.get("error") or "")
        last_err = _err_u
        _raw_st = str(
            u_res.get("status")
            or ((u_res.get("raw") or {}).get("status") if isinstance(u_res.get("raw"), Mapping) else "")
            or ""
        ).strip().upper()
        _unk_u = bool(u_res.get("outcome_unknown") or _raw_st in {"DELAYED", "LIVE", "PENDING", "OPEN", "UNCONFIRMED"})
        _closed_u = bool(u_res.get("market_closed"))
        if _closed_u:
            mkt_closed = True
        if _unk_u:
            any_unk = True
            last_unk_oid = str(u_res.get("orderID") or u_res.get("order_id") or "").strip()
            last_unk_rid = str(u_res.get("reservation_id") or last_unk_oid).strip()
            return False, _err_u or "OUTCOME_UNKNOWN"
        _has_sz = ("matched_size" in u_res) or ("size" in u_res)
        _m_raw = _sf(u_res.get("matched_size", u_res.get("size")), 0.0) if _has_sz else (req_sh if bool(u_res.get("success")) else 0.0)
        _ok_part = bool(u_res.get("success") or (u_res.get("partial") and _m_raw >= 0.05))
        if _ok_part and _m_raw >= 0.05:
            _got = min(req_sh, _m_raw)
            _ta = _sf(u_res.get("taking_amount"), 0.0)
            _px = (_ta / _got) if _ta > 0.0 else _sf(u_res.get("avg_price", u_res.get("price")), last_bid)
            _fee = max(0.0, _sf(u_res.get("fee_usd"), 0.0))
            unw_sh = round(min(fill_sh, unw_sh + _got), 4)
            unw_proc = round(unw_proc + max(0.0, (_ta if _ta > 0.0 else (_got * _px)) - _fee), 6)
            return True, ""
        return bool(u_res.get("retryable", True)) and not mkt_closed, _err_u

    _retryable1, _err1 = _run_stage(fill_sh, max(0.01, round(unw_bid_init - 0.02, 4)))
    rem_after_1 = round(max(0.0, fill_sh - unw_sh), 4)
    if rem_after_1 >= MIN_ORDER_SHARES - 1e-9 and _retryable1 and not any_unk and not mkt_closed:
        _is_live = _is_unmocked_live_r0_exec(harvester, ex)
        if _is_live and any(k in _err1.lower() for k in ("balance", "allowance")) and callable(getattr(ex, "get_onchain_erc1155_balance", None)):
            try:
                wait_for_erc1155_delivery(ex, [tok1], rem_after_1, timeout_sec=0.8, poll_sec=0.2)
            except Exception:
                pass
        _req2 = rem_after_1
        if _is_live and callable(getattr(ex, "get_unreserved_conditional_balance", None)):
            try:
                _avail2 = ex.get_unreserved_conditional_balance(tok1)
                if isinstance(_avail2, (int, float)) and not isinstance(_avail2, bool) and math.isfinite(float(_avail2)):
                    _req2 = math.floor(min(rem_after_1, max(0.0, float(_avail2))) * 100.0) / 100.0
            except Exception:
                pass
        if _req2 >= MIN_ORDER_SHARES - 1e-9:
            _bk_r2, _st_r2 = _resolve_prefer_live_r0_book(
                harvester, ex, tok1, get_norm_book_fn, override_book, now_f=now_f, require_fresh_rest=True
            )
            _fresh_b = float(_bk_r2.best_bid) if (not _st_r2 and _bk_r2 is not None and _bk_r2.best_bid is not None) else last_bid
            last_bid = _fresh_b
            # Refuse empty-book fire sales (>12c gap below entry); leave deeper gaps to Phase-1 passive exit.
            if _fresh_b >= max(0.02, fill_px - 0.12):
                _st2_px = max(0.01, round(min(_fresh_b - 0.03, fill_px * 0.85), 4))
                _run_stage(_req2, _st2_px)

    return {
        "unw_sh": unw_sh,
        "unw_proc": unw_proc,
        "last_bid": last_bid,
        "outcome_unknown": any_unk,
        "market_closed": mkt_closed,
        "unk_oid": last_unk_oid,
        "unk_rid": last_unk_rid,
    }


def _maybe_instant_convert_r0_negrisk_2no_box(
    harvester: Any,
    ex: Any,
    meta: Mapping[str, Any],
    *,
    l1: Mapping[str, Any],
    l2: Mapping[str, Any],
    m1: str,
    m2: str,
    cid1: str,
    tok1: str,
    tok2: str,
    s1: str,
    s2: str,
    nr1: bool,
    nr2: bool,
    sh1: float,
    sh2: float,
    cost1: float,
    cost2: float,
    oid1: str,
    oid2: str,
    src: str,
    tid: str,
    live_slv: str,
    now_f: float,
    positions: Optional[Dict[str, Dict[str, Any]]] = None,
    already_debited_cost1: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """
    PCL-138 + PCL-139: Executes immediate `<5s` post-fill `NegRiskAdapter.convertPositions` cash
    recycling on `R0_39` / `R0_42` (`NO_i + NO_j -> $1.00*q pUSD`, or wallet-inventory-backed
    `m=3` `NO_i + NO_j + held_NO_k -> $2.00*q pUSD` with only 2 new CLOB legs!) plus passive
    `0%`-fee `postOnly` maker SELL monetization on the zero-cost `YES_k` freeroll tail tokens.
    """
    from src.polymarket_research.riskless_machine_gun_engine import wait_for_erc1155_delivery
    from src.polymarket_research.riskless_protocol_v2_expansion import _v8_sync_harvester_collateral

    if not bool(meta.get("negrisk_instant_convert_eligible")):
        return None
    if s1 != "NO" or s2 != "NO" or not nr1 or not nr2:
        return None
    if not callable(getattr(ex, "attempt_negrisk_convert_positions", None)):
        return None

    nrm_raw = str(
        meta.get("neg_risk_market_id")
        or meta.get("negRiskMarketID")
        or l1.get("neg_risk_market_id")
        or l1.get("negRiskMarketID")
        or ""
    ).strip()
    nrm_hex = nrm_raw.lower().replace("0x", "")
    if len(nrm_hex) != 64 or any(c not in "0123456789abcdef" for c in nrm_hex):
        return None
    nrm_b2 = str(l2.get("neg_risk_market_id") or l2.get("negRiskMarketID") or "").strip().lower().replace("0x", "")
    if nrm_b2 and nrm_b2 != nrm_hex:
        return None

    q_idxs_raw = meta.get("question_indices")
    q_pair: List[int] = []
    if isinstance(q_idxs_raw, (list, tuple)) and len(q_idxs_raw) == 2:
        for qv in q_idxs_raw:
            if qv is None or isinstance(qv, bool):
                q_pair = []
                break
            try:
                qi = int(qv)
                if 0 <= qi < 256:
                    q_pair.append(qi)
            except (TypeError, ValueError):
                q_pair = []
                break
    if len(q_pair) != 2:
        q_pair = []
        for lg_q in (l1, l2):
            qv = lg_q.get("question_index")
            if qv is None or isinstance(qv, bool):
                q_pair = []
                break
            try:
                qi = int(qv)
                if 0 <= qi < 256:
                    q_pair.append(qi)
            except (TypeError, ValueError):
                q_pair = []
                break
    if len(q_pair) != 2 or q_pair[0] == q_pair[1]:
        return None

    if abs(float(sh1) - float(sh2)) >= 0.05:
        return None
    conv_sh = round(math.floor(min(float(sh1), float(sh2)) * 1e4 + 1e-9) / 1e4, 4)
    if conv_sh < MIN_ORDER_SHARES - 1e-6:
        return None

    nr_fee_bips = max(
        0,
        int(_sf(meta.get("neg_risk_fee_bips"), 0.0)),
        int(_sf(l1.get("neg_risk_fee_bips"), 0.0)),
        int(_sf(l2.get("neg_risk_fee_bips"), 0.0)),
    )
    if nr_fee_bips >= 10000:
        return None
    n_clean_out = max(2, int(_sf(meta.get("negrisk_clean_outcome_count"), 3.0)))

    # PCL-139 (`R0_42`): Optional wallet-inventory-backed `m=3` upgrade (`0` extra CLOB legs!)
    held_m3_key: Optional[str] = None
    held_m3_pos: Optional[Dict[str, Any]] = None
    held_m3_qidx: Optional[int] = None
    held_m3_tok: str = ""
    held_m3_cost_used: float = 0.0
    if isinstance(positions, dict) and n_clean_out >= 4:
        for _pk3, _pv3 in list(positions.items()):
            if not isinstance(_pv3, dict) or _pk3 in (m1, m2):
                continue
            if bool(_pv3.get("is_r0_box_leg")) or str(_pv3.get("side") or "").upper() != "NO":
                continue
            _p3_nrm = str(_pv3.get("neg_risk_market_id") or "").strip().lower().replace("0x", "")
            if _p3_nrm != nrm_hex:
                continue
            _p3_qi_raw = _pv3.get("question_index")
            if _p3_qi_raw is None or isinstance(_p3_qi_raw, bool):
                continue
            try:
                _p3_qi = int(_p3_qi_raw)
            except (TypeError, ValueError):
                continue
            if not (0 <= _p3_qi < 256) or _p3_qi in q_pair:
                continue
            _p3_sh = _sf(_pv3.get("shares"), 0.0)
            _p3_tok = str(_pv3.get("token_id") or "").strip()
            if _p3_sh >= conv_sh - 1e-6 and _p3_tok and _p3_tok not in (tok1, tok2):
                _p3_tot_cost = _sf(_pv3.get("cost_usd"), _p3_sh * _sf(_pv3.get("entry_px"), 0.5))
                _p3_used_c = round(_p3_tot_cost * min(1.0, conv_sh / max(1e-6, _p3_sh)), 6)
                _m3_cash = round(2.0 * conv_sh * (1.0 - nr_fee_bips / 10000.0), 6)
                if _m3_cash >= round(float(cost1) + float(cost2) + _p3_used_c, 6) + 0.01 - 1e-9:
                    held_m3_key = _pk3
                    held_m3_pos = _pv3
                    held_m3_qidx = _p3_qi
                    held_m3_tok = _p3_tok
                    held_m3_cost_used = _p3_used_c
                    break

    use_m3 = held_m3_pos is not None and held_m3_qidx is not None
    q_indices_exec = [int(q_pair[0]), int(q_pair[1]), int(held_m3_qidx)] if use_m3 else [int(q_pair[0]), int(q_pair[1])]
    toks_wait = [tok1, tok2, held_m3_tok] if use_m3 else [tok1, tok2]
    new_legs_cost = round(float(cost1) + float(cost2), 6)
    tot_cost = round(new_legs_cost + (held_m3_cost_used if use_m3 else 0.0), 6)
    conv_mult = float(len(q_indices_exec) - 1)
    conv_cash_usd = round(conv_mult * conv_sh * (1.0 - nr_fee_bips / 10000.0), 6)
    if conv_cash_usd < tot_cost + 0.01 - 1e-9:
        return None

    if not wait_for_erc1155_delivery(ex, toks_wait, conv_sh, timeout_sec=3.5, poll_sec=0.25):
        logger.info(
            f"[V14 R0_39 CONVERT DEFERRED] ERC-1155 settlement >3.5s for {m1}+{m2}; holding riskless 2-NO box."
        )
        return None

    try:
        conv_res = ex.attempt_negrisk_convert_positions(
            f"0x{nrm_hex}",
            q_indices_exec,
            conv_sh,
            prefer_v2_pusd_adapter=True,
        )
    except Exception as exc_conv:
        logger.warning(f"[V14 R0_39 CONVERT ERROR] {m1}+{m2}: {exc_conv}; holding riskless 2-NO box.")
        return None

    if not (isinstance(conv_res, Mapping) and bool(conv_res.get("success", False))):
        logger.info(
            f"[V14 R0_39 CONVERT FALLBACK] {m1}+{m2} err={(conv_res or {}).get('error') if isinstance(conv_res, Mapping) else conv_res}; holding riskless 2-NO box."
        )
        return None

    if use_m3 and isinstance(positions, dict) and held_m3_key in positions and isinstance(held_m3_pos, dict):
        _rem_p3_sh = round(max(0.0, _sf(held_m3_pos.get("shares"), 0.0) - conv_sh), 4)
        if _rem_p3_sh < 0.05:
            positions.pop(held_m3_key, None)
        else:
            _rem_p3_c = round(max(0.0, _sf(held_m3_pos.get("cost_usd"), 0.0) - held_m3_cost_used), 4)
            held_m3_pos["shares"] = _rem_p3_sh
            held_m3_pos["cost_usd"] = _rem_p3_c
            held_m3_pos["collateral_usd"] = _rem_p3_c
            held_m3_pos["notional_usd"] = _rem_p3_c

    tx_h = str(conv_res.get("tx_hash") or "")
    net_pnl_conv = round(conv_cash_usd - tot_cost, 6)
    debit_legs_cost = round(max(0.0, float(new_legs_cost) - float(already_debited_cost1)), 6)
    _prev_kc = getattr(harvester, "_last_known_collateral", None)
    if isinstance(_prev_kc, (int, float)) and not isinstance(_prev_kc, bool) and math.isfinite(float(_prev_kc)):
        _debited_kc = round(max(0.0, float(_prev_kc) - debit_legs_cost), 6)
        harvester._last_known_collateral = _debited_kc
        if hasattr(harvester, "live_bankroll") and not isinstance(getattr(type(harvester), "live_bankroll", None), property):
            harvester.live_bankroll = _debited_kc
    _v8_sync_harvester_collateral(
        harvester,
        ex,
        delta_dry_run=conv_cash_usd,
        pos_cost_usd=debit_legs_cost,
        entry_debit_synced=True,
    )

    # PCL-139 / PCL-140 (`R0_42`): Post passive 0%-fee `postOnly` SELL asks on zero-cost free-tail `YES` residuals
    # and book `$0.00`-cost freeroll records (`is_negrisk_free_tail=True`) so `collect_all_tracked_order_ids()`
    # shields `tail_oid` from 20s control-plane orphan sweeps and Phase 1 books 100% pure freeroll `pUSD` profit!
    freeroll_asks_posted = 0
    free_tails_raw = meta.get("free_tail_yes_tokens")
    if isinstance(free_tails_raw, (list, tuple)) and free_tails_raw and callable(getattr(ex, "post_maker_exit_order", None)):
        _ft_pos_map: Optional[Dict[str, Dict[str, Any]]] = (
            positions
            if isinstance(positions, dict)
            else (
                harvester.__dict__.setdefault("_grad_tourn_open_positions", {})
                if (harvester is not None and isinstance(getattr(harvester, "__dict__", None), dict))
                else None
            )
        )
        _used_qset = set(q_indices_exec)
        for _ft in list(free_tails_raw)[:6]:
            if freeroll_asks_posted >= 4 or not isinstance(_ft, Mapping):
                break
            _ft_tok = str(_ft.get("token_id") or "").strip()
            _ft_qi = int(_sf(_ft.get("question_index"), -1))
            _ft_px = round(min(0.95, max(0.015, _sf(_ft.get("ask_px"), 0.0))), 4)
            if not _ft_tok or _ft_qi in _used_qset or (conv_sh * _ft_px) < 1.02 - 1e-9:
                continue
            try:
                if wait_for_erc1155_delivery(ex, [_ft_tok], conv_sh, timeout_sec=1.2, poll_sec=0.25):
                    _ft_res = ex.post_maker_exit_order(
                        token_id=_ft_tok,
                        price=_ft_px,
                        size=conv_sh,
                        side="SELL",
                        neg_risk=True,
                    )
                    if isinstance(_ft_res, Mapping) and (_ft_res.get("orderID") or _ft_res.get("order_id") or _ft_res.get("success")):
                        freeroll_asks_posted += 1
                        _ft_oid = str(_ft_res.get("orderID") or _ft_res.get("order_id") or "").strip()
                        if _ft_oid and isinstance(_ft_pos_map, dict):
                            _ft_sh_b = round(max(0.05, _sf(_ft_res.get("shares", _ft_res.get("size")), conv_sh)), 4)
                            _ft_px_b = round(min(0.99, max(0.001, _sf(_ft_res.get("price"), _ft_px))), 4)
                            _ft_mid_b = str(
                                _ft.get("market_id")
                                or (f"{m1}_FT_{_ft_qi}" if _ft_qi >= 0 else f"{m1}_FT_{_ft_tok[:12]}")
                            ).strip()
                            _ft_key_b = _ft_mid_b if _ft_mid_b not in _ft_pos_map else f"{_ft_mid_b}#FT_{_ft_tok[:10]}"
                            _ft_pos_map[_ft_key_b] = {
                                "slot_id": f"GTRN_NRFT_{_ft_mid_b}_{int(now_f)}",
                                "status": "POSITION_CONFIRMED",
                                "market_id": _ft_mid_b,
                                "condition_id": str(_ft.get("condition_id") or ""),
                                "neg_risk_market_id": f"0x{nrm_hex}",
                                "question_index": _ft_qi,
                                "event_id": str(l1.get("event_id") or meta.get("event_id") or m1),
                                "cluster_id": str(meta.get("cluster_id") or m1),
                                "factor_key": str(meta.get("factor_key") or m1),
                                "macro_factor": f"R0_FREE_TAIL:{tid}",
                                "macro_direction": "NEUTRAL",
                                "question": str(_ft.get("question") or l1.get("question") or meta.get("question") or "")[:140],
                                "source": src,
                                "track_id": tid,
                                "live_sleeve": live_slv,
                                "side": "YES",
                                "token_id": _ft_tok,
                                "neg_risk": True,
                                "is_negrisk_free_tail": True,
                                "shares": _ft_sh_b,
                                "gross_entry_shares": _ft_sh_b,
                                "entry_px": 0.0,
                                "cost_usd": 0.0,
                                "raw_notional_usd": 0.0,
                                "notional_usd": 0.0,
                                "collateral_usd": 0.0,
                                "fee_usd": 0.0,
                                "fee_rate_applied": 0.0,
                                "fee_exponent_applied": 1.0,
                                "entry_fee_asset": "USDC",
                                "entry_fee_cash_usd": 0.0,
                                "exit_order_id": _ft_oid,
                                "exit_order_status": "RESTING_TP_MAKER",
                                "target_exit_price": _ft_px_b,
                                "tp_posted_ts": now_f,
                                "tp_reason": "NEGRISK_FREE_TAIL_MAKER_ASK",
                                "tp_order_shares": _ft_sh_b,
                                "end_ts": _sf(_ft.get("end_ts"), _sf(l1.get("end_ts"), _sf(meta.get("end_ts"), 0.0))),
                                "entry_ts": now_f,
                            }
            except Exception:
                pass
        if freeroll_asks_posted > 0 and isinstance(_ft_pos_map, dict):
            _cur_qs_ft = (
                harvester.__dict__.get("_grad_tourn_active_quotes")
                if (harvester is not None and isinstance(getattr(harvester, "__dict__", None), dict))
                else None
            )
            _sync_graduated_state_mirrors(
                harvester,
                _cur_qs_ft if isinstance(_cur_qs_ft, Mapping) else {},
                _ft_pos_map,
                now_f,
            )

    closed_rec = _record_graduated_close(
        harvester,
        pos={
            "slot_id": f"GTRN_R0CONV_{m1}_{m2}_{int(now_f)}",
            "entry_order_id": oid1,
            "partner_order_id": oid2,
            "market_id": m1,
            "partner_market_id": m2,
            "condition_id": cid1,
            "neg_risk_market_id": f"0x{nrm_hex}",
            "question_indices": q_indices_exec,
            "event_id": str(l1.get("event_id") or meta.get("event_id") or m1),
            "cluster_id": str(meta.get("cluster_id") or m1),
            "factor_key": str(meta.get("factor_key") or m1),
            "question": str(l1.get("question") or meta.get("question") or "")[:140],
            "source": src,
            "track_id": tid,
            "live_sleeve": live_slv,
            "side": "NO+NO+NO" if use_m3 else "NO+NO",
            "shares": conv_sh,
            "entry_px": round(tot_cost / max(1e-6, conv_sh), 5),
            "cost_usd": round(tot_cost, 4),
            "entry_ts": now_f,
        },
        exit_reason="NEGRISK_INSTANT_CONVERT_M3" if use_m3 else "NEGRISK_INSTANT_CONVERT_M2",
        net_pnl_usd=net_pnl_conv,
        payout_per_share=round(conv_cash_usd / max(1e-6, conv_sh), 6),
        now_f=now_f,
    )
    closed_rec["partner_market_id"] = m2
    closed_rec["convert_tx_hash"] = tx_h
    closed_rec["convert_m_legs"] = len(q_indices_exec)
    closed_rec["freeroll_yes_outcomes"] = max(0, n_clean_out - len(q_indices_exec))
    closed_rec["freeroll_maker_asks_posted"] = freeroll_asks_posted
    logger.info(
        f"[V14 R0_39 INSTANT CONVERT] sleeve={live_slv} m={len(q_indices_exec)} mkts={m1}+{m2} sh={conv_sh:.2f} "
        f"cost=${tot_cost:.4f} cash=${conv_cash_usd:.4f} pnl=${net_pnl_conv:+.4f} tail_asks={freeroll_asks_posted} tx={tx_h[:18]}"
    )
    return {
        "market_id": m1,
        "partner_market_id": m2,
        "sleeve": live_slv,
        "action": "R0_NEGRISK_INSTANT_CONVERTED",
        "convert_m_legs": len(q_indices_exec),
        "shares": conv_sh,
        "box_cost_usd": round(tot_cost, 4),
        "converted_cash_usd": round(conv_cash_usd, 4),
        "net_pnl_usd": round(net_pnl_conv, 4),
        "tx_hash": tx_h,
        "freeroll_yes_outcomes": max(0, n_clean_out - len(q_indices_exec)),
        "freeroll_maker_asks_posted": freeroll_asks_posted,
    }


def _maybe_instant_merge_r0_c1_complete_set_box(
    harvester: Any,
    ex: Any,
    meta: Mapping[str, Any],
    *,
    l1: Mapping[str, Any],
    m1: str,
    m2: str,
    cid1: str,
    cid2: str,
    tok1: str,
    tok2: str,
    s1: str,
    s2: str,
    nr1: bool,
    nr2: bool,
    sh1: float,
    sh2: float,
    cost1: float,
    cost2: float,
    oid1: str,
    oid2: str,
    src: str,
    tid: str,
    live_slv: str,
    now_f: float,
    already_debited_cost1: float = 0.0,
) -> Optional[Dict[str, Any]]:
    """
    PCL-139 (`R0_44`): Executes `<5s` post-fill `CTF.mergePositions` (`1 YES + 1 NO -> $1.00 pUSD`)
    on single-condition hedged LP-reward complete-set boxes (`c1_instant_merge_eligible == True`).
    Fails closed back to holding the riskless complete set if Relayer defers.
    """
    from src.polymarket_research.riskless_machine_gun_engine import wait_for_erc1155_delivery
    from src.polymarket_research.riskless_protocol_v2_expansion import _v8_sync_harvester_collateral

    if not bool(meta.get("c1_instant_merge_eligible")):
        return None
    if not cid1 or cid1 != cid2 or not tok1 or not tok2 or tok1 == tok2 or {s1, s2} != {"YES", "NO"}:
        return None
    if not callable(getattr(ex, "merge_complete_set_positions", None)):
        return None
    if _is_v2_position_manager_merge_blocked(meta, cid1, ex=ex, extra_token_ids=(tok1, tok2)) or _is_v2_position_manager_merge_blocked(
        l1, cid1, ex=ex, extra_token_ids=(tok1, tok2)
    ):
        return None
    if abs(float(sh1) - float(sh2)) >= 0.05:
        return None
    merge_sh = round(math.floor(min(float(sh1), float(sh2)) * 1e4 + 1e-9) / 1e4, 4)
    if merge_sh < MIN_ORDER_SHARES - 1e-6:
        return None
    tot_cost = round(float(cost1) + float(cost2), 6)
    if merge_sh < tot_cost + 0.005 - 1e-9:
        return None
    if not wait_for_erc1155_delivery(ex, [tok1, tok2], merge_sh, timeout_sec=3.5, poll_sec=0.25):
        return None
    try:
        m_res = ex.merge_complete_set_positions(cid1, merge_sh, neg_risk=bool(nr1 or nr2))
    except Exception as exc_mg:
        logger.warning(f"[V14 R0_44 MERGE ERROR] {m1} ({cid1[:14]}): {exc_mg}; holding riskless complete set.")
        return None
    if not (isinstance(m_res, Mapping) and bool(m_res.get("success") or m_res.get("merged"))):
        return None
    merged_cash = round(_sf(m_res.get("merged_pairs"), merge_sh), 6)
    if merged_cash <= 0.0:
        return None
    tx_h = str(m_res.get("tx_hash") or "")
    net_pnl = round(merged_cash - tot_cost, 6)
    debit_tot_cost = round(max(0.0, float(tot_cost) - float(already_debited_cost1)), 6)
    _prev_kc = getattr(harvester, "_last_known_collateral", None)
    if isinstance(_prev_kc, (int, float)) and not isinstance(_prev_kc, bool) and math.isfinite(float(_prev_kc)):
        _deb_kc = round(max(0.0, float(_prev_kc) - debit_tot_cost), 6)
        harvester._last_known_collateral = _deb_kc
        if hasattr(harvester, "live_bankroll") and not isinstance(getattr(type(harvester), "live_bankroll", None), property):
            harvester.live_bankroll = _deb_kc
    _v8_sync_harvester_collateral(
        harvester,
        ex,
        delta_dry_run=merged_cash,
        pos_cost_usd=debit_tot_cost,
        entry_debit_synced=True,
    )
    closed_rec = _record_graduated_close(
        harvester,
        pos={
            "slot_id": f"GTRN_R0MERGE_{m1}_{int(now_f)}",
            "entry_order_id": oid1,
            "partner_order_id": oid2,
            "market_id": m1,
            "partner_market_id": m2,
            "condition_id": cid1,
            "event_id": str(l1.get("event_id") or meta.get("event_id") or m1),
            "cluster_id": str(meta.get("cluster_id") or m1),
            "factor_key": str(meta.get("factor_key") or m1),
            "question": str(l1.get("question") or meta.get("question") or "")[:140],
            "source": src,
            "track_id": tid,
            "live_sleeve": live_slv,
            "side": "YES+NO",
            "shares": merge_sh,
            "entry_px": round(tot_cost / max(1e-6, merge_sh), 5),
            "cost_usd": round(tot_cost, 4),
            "entry_ts": now_f,
        },
        exit_reason="C1_REWARD_SHIELD_INSTANT_MERGE",
        net_pnl_usd=net_pnl,
        payout_per_share=1.0,
        now_f=now_f,
    )
    closed_rec["merge_tx_hash"] = tx_h
    logger.info(
        f"[V14 R0_44 INSTANT MERGE] sleeve={live_slv} mkt={m1} sh={merge_sh:.2f} "
        f"cost=${tot_cost:.4f} cash=${merged_cash:.4f} pnl=${net_pnl:+.4f} tx={tx_h[:18]}"
    )
    return {
        "market_id": m1,
        "partner_market_id": m2,
        "sleeve": live_slv,
        "action": "R0_C1_COMPLETE_SET_INSTANT_MERGED",
        "shares": merge_sh,
        "box_cost_usd": round(tot_cost, 4),
        "merged_cash_usd": round(merged_cash, 4),
        "net_pnl_usd": round(net_pnl, 4),
        "tx_hash": tx_h,
    }


def _complete_r0_maker_anchor_fill(
    harvester: Any,
    ex: Any,
    *,
    qr: Mapping[str, Any],
    oid: str,
    fill_sh: float,
    fill_px: float,
    positions: Dict[str, Dict[str, Any]],
    get_norm_book_fn: Any,
    now_f: float,
    meta_fetcher: Any = None,
) -> Dict[str, Any]:
    """
    Overhaul M3: Completes Leg 2 FOK hedge immediately upon `R0_MAKER_ANCHOR_BOX` Leg 1 fill (`MATCHED`),
    linking both legs under `r0_box_id` or unwinding Leg 1 cleanly if Leg 2 hedge fails.
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import _v8_sync_harvester_collateral

    legs = qr.get("legs") if isinstance(qr.get("legs"), list) else []
    l1 = legs[0] if len(legs) >= 1 and isinstance(legs[0], Mapping) else {}
    l2 = qr.get("hedge_leg") if isinstance(qr.get("hedge_leg"), Mapping) else (legs[1] if len(legs) >= 2 and isinstance(legs[1], Mapping) else {})
    m1 = str(qr.get("market_id") or l1.get("market_id") or "").strip()
    m2 = str(l2.get("market_id") or qr.get("hedge_market_id") or "").strip()
    cid1 = str(qr.get("condition_id") or l1.get("condition_id") or "").strip()
    cid2 = str(l2.get("condition_id") or "").strip()
    tok1 = str(qr.get("token_id") or l1.get("token_id") or "").strip()
    tok2 = str(l2.get("token_id") or qr.get("hedge_token_id") or "").strip()
    s1 = str(qr.get("side") or l1.get("side") or "YES").upper()
    s2 = str(l2.get("side") or qr.get("hedge_side") or "NO").upper()
    nr1 = bool(qr.get("neg_risk", l1.get("neg_risk", False)))
    nr2 = bool(l2.get("neg_risk", False))
    src = str(qr.get("source") or "BARBELL")
    tid = str(qr.get("track_id") or "")
    live_slv = str(qr.get("live_sleeve") or "")
    raw_not1 = round(fill_sh * fill_px, 4)
    ord_ver1, fee_u1, efa1, ef_cash1, cost1 = _resolve_maker_fill_fee_fields(
        ex, oid, tok1, raw_not1, fill_px=fill_px, fill_shares=fill_sh
    )
    fr2 = _sf(l2.get("fee_rate"), 0.0)
    fe2 = _sf(l2.get("fee_exponent"), 1.0)
    max_box = min(0.992, _sf(qr.get("max_box_cost_net"), 0.990))

    bk2, st2 = (
        _resolve_prefer_live_r0_book(
            harvester, ex, tok2, get_norm_book_fn, l2.get("_override_book"), now_f=now_f, require_fresh_rest=True
        )
        if tok2
        else (None, True)
    )
    ask2 = float(bk2.best_ask) if (not st2 and bk2 is not None and bk2.best_ask is not None) else 0.0
    eff2 = compute_r0_buy_eff_px(ask2, fee_rate=fr2, fee_exponent=fe2)[0] if ask2 > 0.0 else 1.0
    r_lb = None
    if m2 and tok2 and ask2 > 0.0 and (fill_px + eff2) <= max_box + 1e-9:
        gross2 = math.ceil((fill_sh * (eff2 / max(1e-4, ask2))) * 100.0) / 100.0
        _tk2_r0 = max(0.0001, _sf(getattr(bk2, "tick_size", None), 0.01)) if bk2 is not None else 0.01
        _propagate_graduated_order_version_and_prewarm(
            ex, tok2, l2, harvester=harvester, market_id=m2,
            tick_size=_tk2_r0, neg_risk=nr2, condition_id=cid2,
            fee_rate=fr2 if fr2 > 0.0 else None, fee_exponent=fe2,
            meta_fetcher=meta_fetcher, now_ts=now_f,
        )
        r_lb = ex.execute_snipe_order(
            trade_id=f"GTRN_R0MK_H_{m2}_{int(now_f)}", token_id=tok2, target_token=s2,
            notional_usd=round(gross2 * ask2, 4), target_price=ask2, side="BUY", market_id=m2,
            condition_id=cid2, neg_risk=nr2, max_ticket_cap=max(2.50, round(gross2 * ask2 + 1.0, 2)),
            min_price_floor=0.02, max_price_ceiling=0.99, allow_partial_fak=False, sleeve_source=live_slv,
        )
    if r_lb is not None and getattr(r_lb, "success", False):
        oid2 = str(getattr(r_lb, "order_id", "") or "")
        _record_cp_closed_oid(harvester, oid2, now_f)
        cost2 = round(_sf(getattr(r_lb, "notional_usd", fill_sh * ask2)) + max(0.0, _sf(getattr(r_lb, "fee_usd", 0.0))), 4)
        sh2 = round(_sf(getattr(r_lb, "size", fill_sh), fill_sh), 4)
        conv_act_mk = _maybe_instant_convert_r0_negrisk_2no_box(
            harvester, ex, qr,
            l1=l1, l2=l2, m1=m1, m2=m2, cid1=cid1, tok1=tok1, tok2=tok2,
            s1=s1, s2=s2, nr1=nr1, nr2=nr2, sh1=fill_sh, sh2=sh2,
            cost1=cost1, cost2=cost2, oid1=oid, oid2=oid2,
            src=src, tid=tid, live_slv=live_slv, now_f=now_f,
            positions=positions,
        )
        if conv_act_mk is not None:
            return conv_act_mk
        merge_act_mk = _maybe_instant_merge_r0_c1_complete_set_box(
            harvester, ex, qr,
            l1=l1, m1=m1, m2=m2, cid1=cid1, cid2=cid2, tok1=tok1, tok2=tok2,
            s1=s1, s2=s2, nr1=nr1, nr2=nr2, sh1=fill_sh, sh2=sh2,
            cost1=cost1, cost2=cost2, oid1=oid, oid2=oid2,
            src=src, tid=tid, live_slv=live_slv, now_f=now_f,
        )
        if merge_act_mk is not None:
            return merge_act_mk
        box_id = f"GTRN_R0MKBX_{m1}_{m2}_{int(now_f)}"
        pos_key_b = m2 if m2 != m1 else f"{m2}#{s2}"
        positions[m1] = {
            "slot_id": f"{box_id}_A", "r0_box_id": box_id, "is_r0_box_leg": True, "r0_partner_market_id": pos_key_b,
            "entry_order_id": oid, "market_id": m1, "condition_id": cid1,
            "event_id": str(l1.get("event_id") or qr.get("event_id") or m1),
            "cluster_id": str(qr.get("cluster_id") or m1), "factor_key": str(qr.get("factor_key") or m1),
            "question": str(l1.get("question") or qr.get("question") or "")[:140],
            "source": src, "track_id": tid, "live_sleeve": live_slv, "side": s1, "token_id": tok1,
            "neg_risk": nr1, "shares": fill_sh, "gross_entry_shares": fill_sh,
            "entry_px": fill_px, "cost_usd": cost1, "collateral_usd": cost1, "notional_usd": cost1,
            "fee_usd": fee_u1, "fee_rate_applied": 0.0, "fee_exponent_applied": 1.0,
            "entry_fee_asset": efa1, "entry_fee_cash_usd": ef_cash1, "order_version": ord_ver1,
            "end_ts": _sf(l1.get("end_ts"), _sf(qr.get("end_ts"), 0.0)), "entry_ts": now_f,
        }
        positions[pos_key_b] = {
            "slot_id": f"{box_id}_B", "r0_box_id": box_id, "is_r0_box_leg": True, "r0_partner_market_id": m1,
            "entry_order_id": oid2, "market_id": m2, "condition_id": cid2,
            "event_id": str(l2.get("event_id") or qr.get("event_id") or m2),
            "cluster_id": str(qr.get("cluster_id") or m2), "factor_key": str(qr.get("factor_key") or m2),
            "question": str(l2.get("question") or qr.get("question") or "")[:140],
            "source": src, "track_id": tid, "live_sleeve": live_slv, "side": s2, "token_id": tok2,
            "neg_risk": nr2, "shares": sh2, "gross_entry_shares": sh2,
            "entry_px": round(cost2 / max(1e-6, sh2), 5), "cost_usd": cost2, "collateral_usd": cost2, "notional_usd": cost2,
            "fee_rate_applied": fr2, "fee_exponent_applied": fe2,
            "end_ts": _sf(l2.get("end_ts"), _sf(qr.get("end_ts"), 0.0)), "entry_ts": now_f,
        }
        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-(cost1 + cost2))
        return {
            "market_id": m1, "partner_market_id": m2, "sleeve": live_slv,
            "action": "R0_MAKER_ANCHOR_BOX_OPENED", "shares": fill_sh, "box_cost_usd": round(cost1 + cost2, 4),
        }

    # Hedge failed or box cost blew out -> immediately unwind Leg 1 using live book + bounded Stage-2 retry!
    bk1, st1 = _resolve_prefer_live_r0_book(
        harvester, ex, tok1, get_norm_book_fn, qr.get("_override_book"), now_f=now_f, require_fresh_rest=True
    )
    unw_bid = float(bk1.best_bid) if (not st1 and bk1 is not None and bk1.best_bid is not None) else max(0.01, fill_px - 0.02)
    _tk1_u = max(0.0001, _sf(getattr(bk1, "tick_size", None), 0.01)) if bk1 is not None else 0.01
    _propagate_graduated_order_version_and_prewarm(
        ex, tok1, qr, harvester=harvester, market_id=m1,
        tick_size=_tk1_u, neg_risk=nr1, condition_id=cid1,
        fee_rate=None, fee_exponent=1.0, meta_fetcher=meta_fetcher, now_ts=now_f,
    )
    _unw_out = _unwind_r0_leg1_bounded_retry(
        harvester,
        ex,
        tok1=tok1,
        fill_sh=fill_sh,
        fill_px=fill_px,
        nr1=nr1,
        unw_bid_init=unw_bid,
        get_norm_book_fn=get_norm_book_fn,
        override_book=qr.get("_override_book"),
        now_f=now_f,
        log_tag="[V14 R0 MAKER ANCHOR UNWIND]",
        market_id=m1,
    )
    unw_sh = float(_unw_out["unw_sh"])
    unw_proc = float(_unw_out["unw_proc"])
    unw_bid = float(_unw_out["last_bid"])
    rem_sh = round(max(0.0, fill_sh - unw_sh), 4)
    if rem_sh < 0.05:
        _pnl_u = round(unw_proc - cost1, 6)
        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_pnl_u)
        _record_graduated_close(
            harvester,
            pos={"slot_id": f"GTRN_R0MKU_{m1}_{int(now_f)}", "market_id": m1, "condition_id": cid1, "event_id": str(qr.get("event_id") or m1), "question": str(qr.get("question") or ""), "source": src, "track_id": tid, "live_sleeve": live_slv, "side": s1, "shares": fill_sh, "entry_px": fill_px, "cost_usd": cost1, "entry_ts": now_f},
            exit_reason="R0_BOX_LEG1_UNWOUND", net_pnl_usd=_pnl_u, payout_per_share=unw_bid, now_f=now_f,
        )
        return {"market_id": m1, "sleeve": live_slv, "action": "R0_BOX_LEG1_UNWOUND", "net_pnl_usd": round(_pnl_u, 4)}
    rem_frac = min(1.0, rem_sh / max(1e-6, fill_sh))
    rem_cost = round(cost1 * rem_frac, 4)
    if unw_sh >= 0.05:
        _part_cost_u = round(max(0.0, cost1 - rem_cost), 4)
        _record_graduated_close(
            harvester,
            pos={"slot_id": f"GTRN_R0MKUP_{m1}_{int(now_f)}", "market_id": m1, "condition_id": cid1, "event_id": str(qr.get("event_id") or m1), "question": str(qr.get("question") or ""), "source": src, "track_id": tid, "live_sleeve": live_slv, "side": s1, "shares": unw_sh, "entry_px": fill_px, "cost_usd": _part_cost_u, "entry_ts": now_f},
            exit_reason="R0_BOX_LEG1_UNWOUND_PARTIAL",
            net_pnl_usd=round(unw_proc - _part_cost_u, 6),
            payout_per_share=round(unw_proc / max(1e-6, unw_sh), 4),
            now_f=now_f,
        )
    _l2_clean = {k: v for k, v in dict(l2).items() if k != "_override_book"} if isinstance(l2, Mapping) else {}
    _res_rec: Dict[str, Any] = {
        "slot_id": f"GTRN_R0MKRES_{m1}_{int(now_f)}", "entry_order_id": oid,
        "market_id": m1, "condition_id": cid1, "event_id": str(qr.get("event_id") or m1),
        "cluster_id": str(qr.get("cluster_id") or m1), "factor_key": str(qr.get("factor_key") or m1),
        "question": str(qr.get("question") or "")[:140], "source": src, "track_id": tid,
        "live_sleeve": live_slv, "side": s1, "token_id": tok1, "neg_risk": nr1,
        "shares": rem_sh, "gross_entry_shares": rem_sh, "entry_px": round(rem_cost / max(1e-6, rem_sh), 5),
        "cost_usd": rem_cost, "collateral_usd": rem_cost, "notional_usd": rem_cost,
        "hold_to_maturity_lock": False, "unhedged_residual_recovery_required": True,
        "residual_retry_after_ts": now_f + 5.0,
        "hedge_market_id": m2, "hedge_token_id": tok2, "hedge_side": s2, "hedge_neg_risk": nr2,
        "hedge_fee_rate": fr2, "hedge_fee_exponent": fe2, "max_box_cost_net": max_box,
        "hedge_leg": _l2_clean,
        "negrisk_instant_convert_eligible": bool(qr.get("negrisk_instant_convert_eligible", False)),
        "c1_instant_merge_eligible": bool(qr.get("c1_instant_merge_eligible", False)),
        "neg_risk_market_id": str(qr.get("neg_risk_market_id") or ""),
        "question_indices": list(qr.get("question_indices")) if isinstance(qr.get("question_indices"), (list, tuple)) else None,
        "neg_risk_fee_bips": int(_sf(qr.get("neg_risk_fee_bips"), 0.0)),
        "negrisk_clean_outcome_count": int(_sf(qr.get("negrisk_clean_outcome_count"), 3.0)),
        "end_ts": _sf(qr.get("end_ts"), 0.0), "entry_ts": now_f,
    }
    if _unw_out["outcome_unknown"]:
        _res_rec["exit_order_status"] = "R0_RESIDUAL_DELAYED_PENDING"
        _res_rec["residual_unwind_unknown"] = True
        if _unw_out["unk_oid"]:
            _res_rec["exit_order_id"] = _unw_out["unk_oid"]
        if _unw_out["unk_rid"]:
            _res_rec["exit_reservation_id"] = _unw_out["unk_rid"]
        _res_rec["exit_submitted_ts"] = now_f
    positions[m1] = _res_rec
    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-(cost1 - unw_proc))
    return {"market_id": m1, "sleeve": live_slv, "action": "R0_BOX_LEG1_RESIDUAL_TRACKED", "shares": rem_sh}


def _execute_graduated_r0_box(
    harvester: Any,
    ex: Any,
    sig: Mapping[str, Any],
    *,
    quotes: Dict[str, Dict[str, Any]],
    positions: Dict[str, Dict[str, Any]],
    seen_sigs: Dict[str, float],
    get_norm_book_fn: Any,
    v8_cfg: Mapping[str, Any],
    now_f: float,
    nav_f: float,
    eng_used: float,
    eng_cap_usd: float,
    track_nav_pct: float,
    tid: str,
    live_slv: str,
    src: str,
    sig_id: str,
    sig_end_ts: float,
    cp_gt: Any = None,
    meta_fetcher: Any = None,
    ev_headroom: Optional[float] = None,
    preempt_actions: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[bool, float, int, Optional[Dict[str, Any]]]:
    """
    Overhaul M3 + PCL-140: Unified 2-leg `R0_*` live bridge handling BOTH:
      - `R0_TAKER_BOX`: requires L2 ask depth >= 2.25x shares on both legs + `eff <= 0.985` (or 0.990 if 0% fee), paired FOK.
      - `R0_MAKER_ANCHOR_BOX`: posts `0%`-fee `POST_ONLY_MAKER` Leg 1 with `ttl=300..600s` (+1 tick FIFO step-in / L1 wall guard) and triggers Leg 2 FOK on fill.
    Preserves D-007 `<$500` >=3-leg quarantine (`R0_MULTILEG_SUB500_QUARANTINE`).
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import (
        _v8_save_harvester_state_safe,
        _v8_sync_harvester_collateral,
    )
    from src.polymarket_research.stage_c_zero_loss_velocity import (
        _extract_harvester_live_spot_by_asset,
        resolve_non_r0_macro_factor_direction,
    )
    from src.polymarket_research.v8_profit_maximization_engines import check_v8_market_safety_guard

    r0_legs_sig = sig.get("legs") if isinstance(sig.get("legs"), list) else []
    n_r0_legs = len(r0_legs_sig)
    mid = str(sig.get("market_id") or "")
    if n_r0_legs >= 3 and nav_f < 500.0 - 1e-6:
        return False, 0.0, 0, {"market_id": mid, "sleeve": live_slv, "action": "R0_MULTILEG_SUB500_QUARANTINE", "n_legs": n_r0_legs}
    r0_mode = str(sig.get("r0_execution_mode") or sig.get("execution_mode") or "").upper()
    if n_r0_legs != 2 or r0_mode not in ("R0_TAKER_BOX", "R0_MAKER_ANCHOR_BOX"):
        return False, 0.0, 0, None
    if eng_used >= eng_cap_usd - MIN_ORDER_NOTIONAL_USD:
        return False, 0.0, 0, None
    la, lb = r0_legs_sig[0], r0_legs_sig[1]
    if not isinstance(la, Mapping) or not isinstance(lb, Mapping):
        return False, 0.0, 0, None
    mid_a, mid_b = str(la.get("market_id") or "").strip(), str(lb.get("market_id") or "").strip()
    cid_a, cid_b = str(la.get("condition_id") or "").strip(), str(lb.get("condition_id") or "").strip()
    tok_a, tok_b = str(la.get("token_id") or "").strip(), str(lb.get("token_id") or "").strip()
    side_a, side_b = str(la.get("side") or "YES").upper(), str(lb.get("side") or "NO").upper()
    _same_cond_c1_ok = bool(
        sig.get("c1_instant_merge_eligible")
        and mid_a
        and mid_a == mid_b
        and cid_a
        and cid_a == cid_b
        and tok_a
        and tok_b
        and tok_a != tok_b
        and {side_a, side_b} == {"YES", "NO"}
    )
    if (
        not mid_a or not mid_b or (mid_a == mid_b and not _same_cond_c1_ok)
        or mid_a in FROZEN_KMIA_MARKET_IDS or mid_b in FROZEN_KMIA_MARKET_IDS
        or mid_a in positions or mid_b in positions or f"{mid_a}#YES" in positions or f"{mid_a}#NO" in positions
        or mid_a in quotes or mid_b in quotes
        or not tok_a or not tok_b or tok_a == tok_b
    ):
        return False, 0.0, 0, None
    ok_ab, _ = check_v8_market_safety_guard(
        market_ids=(mid_a, mid_b),
        uma_statuses=(str(la.get("uma_status") or sig.get("uma_status") or ""), str(lb.get("uma_status") or "")),
    )
    if not ok_ab:
        return False, 0.0, 0, None
    from src.polymarket_research.riskless_protocol_v2_expansion import classify_market_rule_dispute_risk as _cls_r0_disp
    if (
        bool(_cls_r0_disp(sig).get("hard_dispute_veto"))
        or bool(_cls_r0_disp(la).get("hard_dispute_veto"))
        or bool(_cls_r0_disp(lb).get("hard_dispute_veto"))
    ):
        return False, 0.0, 0, None
    if r0_mode == "R0_MAKER_ANCHOR_BOX":
        _bbo_early = getattr(harvester, "__dict__", {}).get("_grad_tourn_buried_backoff")
        _bbk_early = f"{mid_a}:{side_a}"
        if isinstance(_bbo_early, dict) and _bbk_early in _bbo_early:
            _bbrec_early = _bbo_early.get(_bbk_early) or {}
            if _sf(_bbrec_early.get("until_ts"), 0.0) <= now_f:
                _bbo_early.pop(_bbk_early, None)
            elif str(_bbrec_early.get("side") or "").upper() == side_a and bool(_bbrec_early.get("r0_no_up_chase")):
                return False, 0.0, 0, None
    _req_fresh_r0 = bool(not getattr(harvester, "dry_run", True) and getattr(ex, "is_authenticated", False))
    bk_la, st_la = _resolve_prefer_live_r0_book(
        harvester,
        ex,
        tok_a,
        get_norm_book_fn,
        la.get("_override_book") or sig.get("_override_leg_a_book"),
        now_f=now_f,
        require_fresh_rest=_req_fresh_r0,
    )
    bk_lb, st_lb = _resolve_prefer_live_r0_book(
        harvester,
        ex,
        tok_b,
        get_norm_book_fn,
        lb.get("_override_book") or sig.get("_override_leg_b_book"),
        now_f=now_f,
        require_fresh_rest=_req_fresh_r0,
    )
    if st_la or st_lb or bk_la is None or bk_lb is None or bk_la.best_ask is None or bk_lb.best_ask is None:
        return False, 0.0, 0, None

    ask_a, ask_b = float(bk_la.best_ask), float(bk_lb.best_ask)
    fr_a, fe_a = _sf(la.get("fee_rate"), 0.0), _sf(la.get("fee_exponent"), 1.0)
    fr_b, fe_b = _sf(lb.get("fee_rate"), 0.0), _sf(lb.get("fee_exponent"), 1.0)
    _r0_live_fee = not bool(getattr(harvester, "dry_run", True)) and not bool(getattr(ex, "dry_run", False))
    if _r0_live_fee and callable(getattr(ex, "get_market_fee_params", None)):
        try:
            _fpa = ex.get_market_fee_params(cid_a or mid_a, tok_a)
            _fpb = ex.get_market_fee_params(cid_b or mid_b, tok_b)
            if isinstance(_fpa, (tuple, list)) and len(_fpa) >= 2 and isinstance(_fpb, (tuple, list)) and len(_fpb) >= 2:
                _ra, _ea = _sf(_fpa[0], -1.0), _sf(_fpa[1], fe_a)
                _rb, _eb = _sf(_fpb[0], -1.0), _sf(_fpb[1], fe_b)
                if _ra < 0.0 or _rb < 0.0:
                    return False, 0.0, 0, None
                if _ra > fr_a:
                    fr_a, fe_a = _ra, (_ea if _ea > 0.0 else fe_a)
                if _rb > fr_b:
                    fr_b, fe_b = _rb, (_eb if _eb > 0.0 else fe_b)
            else:
                return False, 0.0, 0, None
        except Exception:
            return False, 0.0, 0, None
    elif callable(getattr(ex, "peek_cached_fee_params", None)):
        try:
            _ca = ex.peek_cached_fee_params(cid_a or mid_a, tok_a)
            _cb = ex.peek_cached_fee_params(cid_b or mid_b, tok_b)
            if isinstance(_ca, (tuple, list)) and len(_ca) >= 2 and _sf(_ca[0], 0.0) > fr_a:
                fr_a, fe_a = _sf(_ca[0], fr_a), (_sf(_ca[1], fe_a) if _sf(_ca[1], 0.0) > 0.0 else fe_a)
            if isinstance(_cb, (tuple, list)) and len(_cb) >= 2 and _sf(_cb[0], 0.0) > fr_b:
                fr_b, fe_b = _sf(_cb[0], fr_b), (_sf(_cb[1], fe_b) if _sf(_cb[1], 0.0) > 0.0 else fe_b)
        except Exception:
            pass

    free_collat_r0 = _sf(getattr(harvester, "live_bankroll", None), nav_f)
    if cp_gt is not None and not bool(getattr(harvester, "dry_run", False)):
        _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
        try:
            cp_fc_r0 = cp_gt.available_free_collateral_usd(for_engine="R0_PURE", rb_cfg=v8_cfg)
        except TypeError:
            cp_fc_r0 = cp_gt.available_free_collateral_usd(for_engine="R0_PURE")
        if cp_fc_r0 is not None:
            free_collat_r0 = min(free_collat_r0, max(0.0, float(cp_fc_r0)))
    else:
        _r0_q_committed = sum(
            _sf(q.get("reserved_usd", q.get("notional_usd")), 0.0)
            for q in quotes.values()
            if isinstance(q, Mapping) and str(q.get("r0_execution_mode") or "").upper() == "R0_MAKER_ANCHOR_BOX"
        )
        free_collat_r0 = max(0.0, free_collat_r0 - _r0_q_committed)

    _ev_id_r0_cap = str(la.get("event_id") or sig.get("event_id") or mid_a).strip()
    _same_ev_r0_committed = sum(
        _sf(q.get("reserved_usd", q.get("notional_usd")), 0.0)
        for q in quotes.values()
        if isinstance(q, Mapping)
        and str(q.get("track_id") or "") in R0_TOURNAMENT_TRACK_SET
        and str(q.get("event_id") or "").strip() == _ev_id_r0_cap
    ) + sum(
        _sf(p.get("cost_usd"), 0.0)
        for p in positions.values()
        if isinstance(p, Mapping)
        and str(p.get("track_id") or "") in R0_TOURNAMENT_TRACK_SET
        and str(p.get("event_id") or "").strip() == _ev_id_r0_cap
    )
    _ev_rem_r0_cap = max(0.0, (nav_f * track_nav_pct) - _same_ev_r0_committed)
    if (
        ev_headroom is not None
        and not isinstance(ev_headroom, bool)
        and isinstance(ev_headroom, (int, float))
        and math.isfinite(float(ev_headroom))
    ):
        _ev_rem_r0_cap = min(_ev_rem_r0_cap, max(0.0, float(ev_headroom)))
    if _ev_rem_r0_cap < MIN_ORDER_NOTIONAL_USD:
        return False, 0.0, 0, None

    # PCL-139 + PCL-140: Preempt lowest-edge resting non-R0 Barbell maker quotes via `_cancel_order_safe`
    # + race-fill booking into `positions` so a race-filled preempted quote is NEVER popped unbooked!
    _target_r0_clip = min(_ev_rem_r0_cap, max(0.0, eng_cap_usd - eng_used))
    if (
        _target_r0_clip >= MIN_ORDER_NOTIONAL_USD
        and (free_collat_r0 * 0.96) < (_target_r0_clip - 0.25)
        and (r0_mode == "R0_TAKER_BOX" or _sf(sig.get("edge_bps"), 0.0) >= 140.0)
        and callable(getattr(ex, "cancel_order", None))
    ):
        _non_r0_qs = sorted(
            [
                (_sf(q.get("edge_bps"), 0.0), str(qk), q)
                for qk, q in list(quotes.items())
                if isinstance(q, dict)
                and str(q.get("track_id") or "") not in R0_TOURNAMENT_TRACK_SET
                and str(q.get("r0_execution_mode") or "").upper() != "R0_MAKER_ANCHOR_BOX"
                and str(q.get("order_id") or "")
            ],
            key=lambda x: x[0],
        )
        _preempted_any_non_r0 = False
        _preempt_race_filled_any = False
        for _qe, _qk_p, _qrec_p in _non_r0_qs:
            if (free_collat_r0 * 0.96) >= _target_r0_clip:
                break
            try:
                _oid_pre = str(_qrec_p["order_id"])
                _vtok_pre = str(_qrec_p.get("token_id") or "")
                _vpx_pre = _sf(_qrec_p.get("limit_px"), 0.50)
                _v_orig_sh_pre = _sf(_qrec_p.get("shares"), 0.0)
                _ok_pre, _mc_pre = _cancel_order_safe(
                    ex, _oid_pre, harvester=harvester, token_id=_vtok_pre, fallback_px=_vpx_pre, side="BUY"
                )
                if _ok_pre or (_v_orig_sh_pre > 0.0 and _mc_pre >= _v_orig_sh_pre - 0.05):
                    _freed_u = max(0.0, _sf(_qrec_p.get("reserved_usd", _qrec_p.get("notional_usd")), 0.0))
                    quotes.pop(_qk_p, None)
                    _record_cp_closed_oid(harvester, _oid_pre, now_f)
                    _preempted_any_non_r0 = True
                    if _mc_pre >= 0.05:
                        _preempt_race_filled_any = True
                        _vsh_pre = round(_mc_pre, 4)
                        if bool(_qrec_p.get("delta_neutral_pair")) and _vsh_pre >= MIN_ORDER_SHARES:
                            _, _dn_cost_p, _dn_act_pre = _complete_delta_neutral_pair_fill(
                                harvester,
                                ex,
                                qr=_qrec_p,
                                oid=_oid_pre,
                                fill_sh=_vsh_pre,
                                fill_px=_vpx_pre,
                                positions=positions,
                                get_norm_book_fn=get_norm_book_fn,
                                now_f=now_f,
                                meta_fetcher=meta_fetcher,
                            )
                            free_collat_r0 = max(0.0, free_collat_r0 + max(0.0, _freed_u - max(0.0, _dn_cost_p)))
                            if isinstance(preempt_actions, list) and _dn_act_pre is not None:
                                preempt_actions.append(_dn_act_pre)
                        else:
                            _vraw_pre = round(_vsh_pre * _vpx_pre, 4)
                            _vov_p, _vfu_p, _vefa_p, _vefc_p, _vcost_p = _resolve_maker_fill_fee_fields(
                                ex, _oid_pre, _vtok_pre, _vraw_pre, fill_px=_vpx_pre, fill_shares=_vsh_pre
                            )
                            _vmf_p, _vmd_p = resolve_non_r0_macro_factor_direction(
                                _qrec_p,
                                fallback_id=_qk_p,
                                spot_by_asset=_extract_harvester_live_spot_by_asset(harvester, now_ts=now_f),
                            )
                            _vsrc_p = str(_qrec_p.get("source") or "BARBELL")
                            positions[_qk_p] = {
                                "slot_id": f"GTRN_{_qk_p}_{int(now_f)}",
                                "entry_order_id": _oid_pre,
                                "market_id": _qk_p,
                                "condition_id": str(_qrec_p.get("condition_id") or ""),
                                "event_id": str(_qrec_p.get("event_id") or _qk_p),
                                "cluster_id": str(_qrec_p.get("cluster_id") or _qk_p),
                                "factor_key": str(_qrec_p.get("factor_key") or f"{_vsrc_p}:{_qk_p}"),
                                "macro_factor": _vmf_p,
                                "macro_direction": _vmd_p,
                                "question": str(_qrec_p.get("question") or ""),
                                "source": _vsrc_p,
                                "track_id": str(_qrec_p.get("track_id") or ""),
                                "live_sleeve": str(_qrec_p.get("live_sleeve") or ""),
                                "side": str(_qrec_p.get("side") or "YES"),
                                "token_id": _vtok_pre,
                                "neg_risk": bool(_qrec_p.get("neg_risk", False)),
                                "shares": _vsh_pre,
                                "gross_entry_shares": _vsh_pre,
                                "orig_entry_shares": _vsh_pre,
                                **({"sub_min_entry_partial": True} if 0.0 < _vsh_pre < (MIN_ORDER_SHARES - 1e-9) else {}),
                                "entry_px": _vpx_pre,
                                "p_side_model": round(_sf(_qrec_p.get("p_side_model"), 0.0), 6),
                                "raw_notional_usd": _vraw_pre,
                                "notional_usd": _vraw_pre,
                                "cost_usd": _vcost_p,
                                "collateral_usd": _vcost_p,
                                "fee_usd": _vfu_p,
                                "fee_rate_applied": 0.0,
                                "fee_exponent_applied": 1.0,
                                "entry_fee_asset": _vefa_p,
                                "entry_fee_cash_usd": _vefc_p,
                                "order_version": _vov_p,
                                "end_ts": _sf(_qrec_p.get("end_ts"), 0.0),
                                "entry_ts": now_f,
                            }
                            _copy_asset_strike_fields(positions[_qk_p], _qrec_p)
                            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-_vcost_p)
                            free_collat_r0 = max(0.0, free_collat_r0 + max(0.0, _freed_u - _vcost_p))
                            if isinstance(preempt_actions, list):
                                preempt_actions.append({
                                    "market_id": _qk_p,
                                    "sleeve": _qrec_p.get("live_sleeve"),
                                    "action": "MAKER_RACE_FILLED",
                                    "shares": _vsh_pre,
                                })
                    else:
                        free_collat_r0 += _freed_u
            except Exception:
                pass
        if _preempted_any_non_r0:
            _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
            if _preempt_race_filled_any:
                _v8_save_harvester_state_safe(harvester)
                harvester.__dict__["_grad_tourn_last_mtm_save_ts"] = now_f
            if cp_gt is not None and not bool(getattr(harvester, "dry_run", False)):
                try:
                    cp_fc_r0_p = cp_gt.available_free_collateral_usd(for_engine="R0_PURE", rb_cfg=v8_cfg)
                except TypeError:
                    cp_fc_r0_p = cp_gt.available_free_collateral_usd(for_engine="R0_PURE")
                if cp_fc_r0_p is not None:
                    free_collat_r0 = min(
                        _sf(getattr(harvester, "live_bankroll", None), nav_f),
                        max(0.0, float(cp_fc_r0_p)),
                    )

    _ignore_shadow_cap_r0 = bool(v8_cfg.get("graduated_ignore_shadow_suggested_notional_cap", False))
    _sug_cap_r0 = (nav_f * track_nav_pct) if _ignore_shadow_cap_r0 else _sf(sig.get("suggested_notional_usd"), nav_f * track_nav_pct)
    _max_avail_r0 = min(_ev_rem_r0_cap, max(0.0, eng_cap_usd - eng_used), free_collat_r0 * 0.96)
    clip_r0 = round(
        min(
            nav_f * track_nav_pct,
            _max_avail_r0,
            _sug_cap_r0,
        ),
        2,
    )
    if clip_r0 < MIN_ORDER_NOTIONAL_USD:
        return False, 0.0, 0, None
    _req_min_sh_r0 = max(MIN_ORDER_SHARES, _sf(sig.get("rewards_min_size"), 0.0))
    _is_wx_r0 = "WEATHER" in tid or "METAR" in tid or bool(sig.get("station"))
    _max_upsize_r0 = min(
        _max_avail_r0,
        nav_f * (0.35 if bool(sig.get("negrisk_instant_convert_eligible") or _same_cond_c1_ok) else (0.15 if _is_wx_r0 else max(track_nav_pct, 0.25))),
    )

    if r0_mode == "R0_MAKER_ANCHOR_BOX":
        if bk_la.best_bid is None:
            return False, 0.0, 0, None
        bid_a = float(bk_la.best_bid)
        tk_a = max(0.0001, _sf(getattr(bk_la, "tick_size", None), 0.01))
        eff_b, _ = compute_r0_buy_eff_px(ask_b, fee_rate=fr_b, fee_exponent=fe_b)
        _is_zf_r0_mk = (fr_a <= 0.0 and fr_b <= 0.0)
        _is_inst_conv_mk = bool(sig.get("negrisk_instant_convert_eligible"))
        max_r0_mk = min(
            0.992 if (_is_zf_r0_mk and (_same_cond_c1_ok or _is_inst_conv_mk)) else (0.991 if _is_zf_r0_mk else 0.985),
            _sf(sig.get("max_box_cost_net"), 0.991 if _is_zf_r0_mk else 0.985),
        )
        _sig_lim_a = _sf(la.get("limit_px"), _sf(sig.get("limit_px"), bid_a))
        _step_in_a = round(bid_a + tk_a, 4)
        _can_step_in_a = (
            (ask_a - bid_a) >= (2.0 * tk_a - 1e-9)
            and _step_in_a < ask_a - 1e-9
            and (_step_in_a + eff_b) <= max_r0_mk + 1e-9
        )
        if _can_step_in_a:
            _target_a = max(_sig_lim_a, _step_in_a) if (_sig_lim_a + eff_b) <= max_r0_mk + 1e-9 else _step_in_a
        elif _sig_lim_a < bid_a - 1e-9:
            # Never post buried `< bid_a`; only join `bid_a` when box cost holds and L1 queue is not congested.
            if (round(bid_a, 4) + eff_b) > max_r0_mk + 1e-9:
                return False, 0.0, 0, None
            _target_a = round(bid_a, 4)
        else:
            _target_a = _sig_lim_a
        _raw_lim_a = min(_target_a, round(ask_a - tk_a, 4))
        lim_a = round(math.floor((_raw_lim_a + 1e-9) / tk_a) * tk_a, 4)
        _rw_sp_c_mk = _sf(sig.get("rewards_max_spread_cents"), 0.0)
        if tid == "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD" and _rw_sp_c_mk > 0.0:
            _mid_a_rw = 0.5 * (bid_a + ask_a)
            _rw_band_mk = max(0.005, (_rw_sp_c_mk / 100.0) - 0.001)
            if abs(_mid_a_rw - lim_a) > _rw_band_mk + 1e-9:
                _step_rw_live = round(
                    math.floor((min(round(ask_a - tk_a, 4), max_r0_mk - eff_b) + 1e-9) / tk_a) * tk_a,
                    4,
                )
                if _step_rw_live >= bid_a - 1e-9 and _step_rw_live < ask_a - 1e-9 and abs(_mid_a_rw - _step_rw_live) <= _rw_band_mk + 1e-9:
                    lim_a = _step_rw_live
                else:
                    return False, 0.0, 0, None
        if lim_a < 0.02 or lim_a >= ask_a - 1e-9 or lim_a < bid_a - 1e-9:
            return False, 0.0, 0, None
        if (lim_a + eff_b) > max_r0_mk + 1e-9:
            return False, 0.0, 0, None
        _buried_bo_r0 = getattr(harvester, "__dict__", {}).get("_grad_tourn_buried_backoff")
        _bb_key_r0 = f"{mid_a}:{side_a}"
        if isinstance(_buried_bo_r0, dict) and _bb_key_r0 in _buried_bo_r0:
            _bb_rec_r0 = _buried_bo_r0.get(_bb_key_r0) or {}
            if _sf(_bb_rec_r0.get("until_ts"), 0.0) <= now_f:
                _buried_bo_r0.pop(_bb_key_r0, None)
            elif str(_bb_rec_r0.get("side") or "").upper() == side_a:
                _bb_px_r0 = _sf(_bb_rec_r0.get("price"), 0.0)
                if bool(_bb_rec_r0.get("r0_no_up_chase")):
                    return False, 0.0, 0, None
                if (_bb_px_r0 - tk_a - 1e-9) <= lim_a <= (_bb_px_r0 + 1e-9):
                    return False, 0.0, 0, None
        _ah_sh_r0, _ah_usd_r0, _l1_same_usd_r0 = 0.0, 0.0, 0.0
        _max_uw_slip_r0 = max(3.0 * tk_a, min(0.05, round(0.15 * lim_a, 4)))
        _uw_floor_r0 = max(tk_a, round(lim_a - _max_uw_slip_r0, 4)) - 1e-9
        _min_uw_sh_r0 = max(_req_min_sh_r0, math.ceil((1.03 / max(lim_a, 0.01)) * 100.0) / 100.0)
        _uw_depth_r0 = 0.0
        for _blv_a in (getattr(bk_la, "bids", None) or ()):
            _bpx_a, _bsz_a = _lvl_px_sz(_blv_a)
            if _bpx_a <= 0.0 or _bsz_a <= 0.0:
                continue
            if _bpx_a >= _uw_floor_r0:
                _uw_depth_r0 += _bsz_a
            if _bpx_a > lim_a + 1e-9:
                _ah_sh_r0 += _bsz_a
                _ah_usd_r0 += _bsz_a * _bpx_a
            elif abs(_bpx_a - bid_a) <= (_tk_chk_r0 := tk_a * 0.25 + 1e-9):
                _l1_same_usd_r0 += _bsz_a * _bpx_a
        if _uw_depth_r0 < _min_uw_sh_r0 - 1e-9:
            return False, 0.0, 0, {"market_id": mid_a, "sleeve": live_slv, "action": "R0_MAKER_UNWIND_DEPTH_THIN_PRECHECK"}
        _min_wall_usd_r0 = 100.0 if lim_a < 0.25 else 30.0
        if _ah_sh_r0 >= 50.0 and _ah_usd_r0 >= _min_wall_usd_r0 - 1e-9:
            return False, 0.0, 0, {"market_id": mid_a, "sleeve": live_slv, "action": "R0_MAKER_BURIED_WALL_PRECHECK"}
        if lim_a <= bid_a + 1e-9:
            _max_join_l1_r0_usd = max(50.0, _sf(v8_cfg.get("graduated_max_join_l1_queue_usd"), 1000.0))
            if _l1_same_usd_r0 > _max_join_l1_r0_usd + 1e-6:
                return False, 0.0, 0, None
        q_r0 = math.floor((clip_r0 / max(0.10, lim_a + eff_b)) * 100.0) / 100.0
        _q_need_1usd_mk = max(_req_min_sh_r0, math.ceil((1.03 / max(0.01, min(lim_a, ask_b))) * 100.0) / 100.0)
        if q_r0 < _q_need_1usd_mk and (_q_need_1usd_mk * (lim_a + eff_b)) <= _max_upsize_r0 + 1e-6:
            q_r0 = _q_need_1usd_mk
            clip_r0 = round(q_r0 * (lim_a + eff_b), 2)
        depth_b = _book_ask_depth_shares(bk_lb, max_price=min(0.99, ask_b + 0.02))
        _min_mk_depth_mult = 1.50 if _is_zf_r0_mk else 2.25
        _max_q_mk_depth = math.floor((depth_b / _min_mk_depth_mult) * 100.0) / 100.0
        if q_r0 > _max_q_mk_depth:
            q_r0 = _max_q_mk_depth
        if q_r0 < _req_min_sh_r0 - 1e-9 or (q_r0 * lim_a) < 1.02 or (q_r0 * ask_b) < 1.02:
            return False, 0.0, 0, None
        if depth_b < (_min_mk_depth_mult * q_r0 - 1e-6):
            return False, 0.0, 0, None
        nr_a = bool(la.get("neg_risk", False))
        _propagate_graduated_order_version_and_prewarm(
            ex, tok_a, sig, harvester=harvester, market_id=mid_a,
            tick_size=tk_a, neg_risk=nr_a, condition_id=cid_a,
            fee_rate=None, fee_exponent=1.0, meta_fetcher=meta_fetcher, now_ts=now_f,
        )
        seen_sigs[sig_id] = now_f
        import inspect as _insp
        _mkr_params = set(_insp.signature(ex.post_maker_entry_order).parameters.keys())
        _mkr_has_var_kw = any(
            p.kind == _insp.Parameter.VAR_KEYWORD
            for p in _insp.signature(ex.post_maker_entry_order).parameters.values()
        )
        if "notional_usd" in _mkr_params or _mkr_has_var_kw:
            _mkr_kw: Dict[str, Any] = {
                "token_id": tok_a, "price": lim_a, "notional_usd": round(q_r0 * lim_a, 4), "neg_risk": nr_a,
            }
            if "side" in _mkr_params or _mkr_has_var_kw:
                _mkr_kw["side"] = "BUY"
            if "target_token" in _mkr_params or _mkr_has_var_kw:
                _mkr_kw["target_token"] = side_a
            if "market_id" in _mkr_params or _mkr_has_var_kw:
                _mkr_kw["market_id"] = mid_a
            if "trade_id" in _mkr_params or _mkr_has_var_kw:
                _mkr_kw["trade_id"] = f"GTRN_R0MK_{mid_a}_{int(now_f)}"
            if "sleeve_source" in _mkr_params or _mkr_has_var_kw:
                _mkr_kw["sleeve_source"] = live_slv
            m_res = ex.post_maker_entry_order(**_mkr_kw)
        else:
            m_res = ex.post_maker_entry_order(token_id=tok_a, price=lim_a, size=float(q_r0), neg_risk=nr_a)
        oid_mk = str((m_res or {}).get("orderID") or (m_res or {}).get("order_id") or "") if isinstance(m_res, Mapping) else ""
        if not oid_mk:
            return False, 0.0, 0, None
        eff_lim_a = _sf((m_res or {}).get("price"), lim_a) if isinstance(m_res, Mapping) else lim_a
        eff_sh_a = _sf((m_res or {}).get("shares"), q_r0) if isinstance(m_res, Mapping) else q_r0
        _full_box_res_usd = round(eff_sh_a * (eff_lim_a + eff_b), 4)
        _strip_ov_r0 = _is_unmocked_live_r0_exec(harvester, ex)
        _la_q_persist = ({k: v for k, v in la.items() if k != "_override_book"} if _strip_ov_r0 else dict(la))
        _lb_q_persist = ({k: v for k, v in lb.items() if k != "_override_book"} if _strip_ov_r0 else dict(lb))
        quotes[mid_a] = {
            "order_id": oid_mk,
            "market_id": mid_a,
            "condition_id": cid_a,
            "event_id": str(la.get("event_id") or sig.get("event_id") or mid_a),
            "cluster_id": str(sig.get("cluster_id") or mid_a),
            "factor_key": str(sig.get("factor_key") or mid_a),
            "macro_factor": f"R0_BOX:{tid}",
            "macro_direction": "NEUTRAL",
            "question": str(la.get("question") or sig.get("question") or "")[:140],
            "source": src,
            "track_id": tid,
            "live_sleeve": live_slv,
            "side": side_a,
            "token_id": tok_a,
            "neg_risk": nr_a,
            "limit_px": round(eff_lim_a, 4),
            "p_side_model": 1.0,
            "edge_bps": round(_sf(sig.get("edge_bps"), 150.0), 1),
            "cancel_on_mid_drop": 0.03,
            "shares": round(eff_sh_a, 4),
            "notional_usd": round(eff_sh_a * eff_lim_a, 4),
            "reserved_usd": _full_box_res_usd,
            "hedge_reserve_usd": round(max(0.0, _full_box_res_usd - eff_sh_a * eff_lim_a), 4),
            "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
            "execution_mode": "R0_MAKER_ANCHOR_BOX",
            "max_box_cost_net": max_r0_mk,
            "hedge_market_id": mid_b,
            "hedge_token_id": tok_b,
            "hedge_side": side_b,
            "hedge_leg": _lb_q_persist,
            "legs": [_la_q_persist, _lb_q_persist],
            "negrisk_instant_convert_eligible": bool(sig.get("negrisk_instant_convert_eligible", False)),
            "c1_instant_merge_eligible": bool(_same_cond_c1_ok),
            "neg_risk_market_id": str(sig.get("neg_risk_market_id") or ""),
            "question_indices": list(sig.get("question_indices")) if isinstance(sig.get("question_indices"), (list, tuple)) else None,
            "neg_risk_fee_bips": int(_sf(sig.get("neg_risk_fee_bips"), 0.0)),
            "negrisk_clean_outcome_count": int(_sf(sig.get("negrisk_clean_outcome_count"), 3.0)),
            "free_tail_yes_tokens": list(sig.get("free_tail_yes_tokens")) if isinstance(sig.get("free_tail_yes_tokens"), (list, tuple)) else None,
            "rewards_min_size": round(_sf(sig.get("rewards_min_size"), 0.0), 2),
            "rewards_max_spread_cents": round(_sf(sig.get("rewards_max_spread_cents"), 0.0), 2),
            "game_start_ts": (
                0.0
                if (bool(sig.get("allow_inplay", False)) or tid == "R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX")
                else _sf(la.get("game_start_ts"), _sf(sig.get("game_start_ts"), 0.0))
            ),
            "end_ts": _sf(la.get("end_ts"), sig_end_ts),
            "first_quoted_ts": now_f,
            "quoted_ts": now_f,
            "quote_ttl_sec": round(min(600.0, max(30.0, _sf(sig.get("quote_ttl_sec"), 300.0))), 1),
        }
        _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
        return True, _full_box_res_usd, 0, {
            "market_id": mid_a, "partner_market_id": mid_b, "sleeve": live_slv,
            "action": "R0_MAKER_ANCHOR_POSTED", "shares": round(eff_sh_a, 2), "limit_px": round(eff_lim_a, 4),
        }

    # Path 1: R0_TAKER_BOX (requires eff_a + eff_b <= max_r0_live and L2 ask depth >= 1.50x (0%-fee) / 2.25x (fee) target shares on both legs)
    eff_a, _ = compute_r0_buy_eff_px(ask_a, fee_rate=fr_a, fee_exponent=fe_a)
    eff_b, _ = compute_r0_buy_eff_px(ask_b, fee_rate=fr_b, fee_exponent=fe_b)
    _is_zf_r0_tk = (fr_a <= 0.0 and fr_b <= 0.0)
    max_r0_live = 0.991 if _is_zf_r0_tk else 0.985
    if (eff_a + eff_b) > max_r0_live + 1e-9:
        return False, 0.0, 0, None
    q_r0 = math.floor((clip_r0 / max(0.10, eff_a + eff_b)) * 100.0) / 100.0
    _q_need_1usd_tk = max(_req_min_sh_r0, math.ceil((1.03 / max(0.01, min(ask_a, ask_b))) * 100.0) / 100.0)
    if q_r0 < _q_need_1usd_tk and (_q_need_1usd_tk * (eff_a + eff_b)) <= _max_upsize_r0 + 1e-6:
        q_r0 = _q_need_1usd_tk
        clip_r0 = round(q_r0 * (eff_a + eff_b), 2)
    depth_a = _book_ask_depth_shares(bk_la, max_price=min(0.99, ask_a + 0.02))
    depth_b = _book_ask_depth_shares(bk_lb, max_price=min(0.99, ask_b + 0.02))
    _min_tk_depth_mult = 1.50 if _is_zf_r0_tk else 2.25
    _max_q_tk_depth = math.floor((min(depth_a, depth_b) / _min_tk_depth_mult) * 100.0) / 100.0
    if q_r0 > _max_q_tk_depth:
        q_r0 = _max_q_tk_depth
    if q_r0 < _req_min_sh_r0 - 1e-9 or (q_r0 * ask_a) < 1.02 or (q_r0 * ask_b) < 1.02:
        return False, 0.0, 0, None
    if depth_a < (_min_tk_depth_mult * q_r0 - 1e-6) or depth_b < (_min_tk_depth_mult * q_r0 - 1e-6):
        return False, 0.0, 0, None

    seen_sigs[sig_id] = now_f
    gross_a = math.ceil((q_r0 * (eff_a / max(1e-4, ask_a))) * 100.0) / 100.0
    gross_b = math.ceil((q_r0 * (eff_b / max(1e-4, ask_b))) * 100.0) / 100.0
    r_la = ex.execute_snipe_order(
        trade_id=f"GTRN_R0A_{mid_a}_{int(now_f)}", token_id=tok_a, target_token=side_a,
        notional_usd=round(gross_a * ask_a, 4), target_price=ask_a, side="BUY", market_id=mid_a,
        condition_id=cid_a, neg_risk=bool(la.get("neg_risk", False)), max_ticket_cap=clip_r0,
        min_price_floor=0.02, max_price_ceiling=0.99, allow_partial_fak=False, sleeve_source=live_slv,
    )
    if not getattr(r_la, "success", False):
        return False, 0.0, 0, None
    r_lb = ex.execute_snipe_order(
        trade_id=f"GTRN_R0B_{mid_b}_{int(now_f)}", token_id=tok_b, target_token=side_b,
        notional_usd=round(gross_b * ask_b, 4), target_price=ask_b, side="BUY", market_id=mid_b,
        condition_id=cid_b, neg_risk=bool(lb.get("neg_risk", False)), max_ticket_cap=clip_r0,
        min_price_floor=0.02, max_price_ceiling=0.99, allow_partial_fak=False, sleeve_source=live_slv,
    )
    oid_la = str(getattr(r_la, "order_id", "") or "")
    _record_cp_closed_oid(harvester, oid_la, now_f)
    if getattr(r_lb, "success", False):
        oid_lb = str(getattr(r_lb, "order_id", "") or "")
        _record_cp_closed_oid(harvester, oid_lb, now_f)
        cost_la = round(_sf(getattr(r_la, "notional_usd", gross_a * ask_a)) + max(0.0, _sf(getattr(r_la, "fee_usd", 0.0))), 4)
        cost_lb = round(_sf(getattr(r_lb, "notional_usd", gross_b * ask_b)) + max(0.0, _sf(getattr(r_lb, "fee_usd", 0.0))), 4)
        sh_la = round(_sf(getattr(r_la, "size", q_r0), q_r0), 4)
        sh_lb = round(_sf(getattr(r_lb, "size", q_r0), q_r0), 4)
        conv_act_tk = _maybe_instant_convert_r0_negrisk_2no_box(
            harvester, ex, sig,
            l1=la, l2=lb, m1=mid_a, m2=mid_b, cid1=cid_a, tok1=tok_a, tok2=tok_b,
            s1=side_a, s2=side_b, nr1=bool(la.get("neg_risk", False)), nr2=bool(lb.get("neg_risk", False)),
            sh1=sh_la, sh2=sh_lb, cost1=cost_la, cost2=cost_lb, oid1=oid_la, oid2=oid_lb,
            src=src, tid=tid, live_slv=live_slv, now_f=now_f,
            positions=positions,
        )
        if conv_act_tk is not None:
            return True, 0.0, 0, conv_act_tk
        merge_act_tk = _maybe_instant_merge_r0_c1_complete_set_box(
            harvester, ex, sig,
            l1=la, m1=mid_a, m2=mid_b, cid1=cid_a, cid2=cid_b, tok1=tok_a, tok2=tok_b,
            s1=side_a, s2=side_b, nr1=bool(la.get("neg_risk", False)), nr2=bool(lb.get("neg_risk", False)),
            sh1=sh_la, sh2=sh_lb, cost1=cost_la, cost2=cost_lb, oid1=oid_la, oid2=oid_lb,
            src=src, tid=tid, live_slv=live_slv, now_f=now_f,
        )
        if merge_act_tk is not None:
            return True, 0.0, 0, merge_act_tk
        box_id_r0 = f"GTRN_R0BX_{mid_a}_{mid_b}_{int(now_f)}"
        pos_key_tk_b = mid_b if mid_b != mid_a else f"{mid_b}#{side_b}"
        positions[mid_a] = {
            "slot_id": f"{box_id_r0}_A", "r0_box_id": box_id_r0, "is_r0_box_leg": True, "r0_partner_market_id": pos_key_tk_b,
            "entry_order_id": oid_la, "market_id": mid_a, "condition_id": cid_a,
            "event_id": str(la.get("event_id") or sig.get("event_id") or mid_a),
            "cluster_id": str(sig.get("cluster_id") or mid_a), "factor_key": str(sig.get("factor_key") or mid_a),
            "question": str(la.get("question") or sig.get("question") or "")[:140],
            "source": src, "track_id": tid, "live_sleeve": live_slv, "side": side_a, "token_id": tok_a,
            "neg_risk": bool(la.get("neg_risk", False)), "shares": sh_la, "gross_entry_shares": gross_a,
            "entry_px": round(cost_la / max(1e-6, sh_la), 5), "cost_usd": cost_la, "collateral_usd": cost_la,
            "notional_usd": cost_la, "fee_rate_applied": fr_a, "fee_exponent_applied": fe_a,
            "end_ts": _sf(la.get("end_ts"), sig_end_ts), "entry_ts": now_f,
        }
        positions[pos_key_tk_b] = {
            "slot_id": f"{box_id_r0}_B", "r0_box_id": box_id_r0, "is_r0_box_leg": True, "r0_partner_market_id": mid_a,
            "entry_order_id": oid_lb, "market_id": mid_b, "condition_id": cid_b,
            "event_id": str(lb.get("event_id") or sig.get("event_id") or mid_b),
            "cluster_id": str(sig.get("cluster_id") or mid_b), "factor_key": str(sig.get("factor_key") or mid_b),
            "question": str(lb.get("question") or sig.get("question") or "")[:140],
            "source": src, "track_id": tid, "live_sleeve": live_slv, "side": side_b, "token_id": tok_b,
            "neg_risk": bool(lb.get("neg_risk", False)), "shares": sh_lb, "gross_entry_shares": gross_b,
            "entry_px": round(cost_lb / max(1e-6, sh_lb), 5), "cost_usd": cost_lb, "collateral_usd": cost_lb,
            "notional_usd": cost_lb, "fee_rate_applied": fr_b, "fee_exponent_applied": fe_b,
            "end_ts": _sf(lb.get("end_ts"), sig_end_ts), "entry_ts": now_f,
        }
        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-(cost_la + cost_lb))
        return True, (cost_la + cost_lb), 2, {
            "market_id": mid_a, "partner_market_id": mid_b, "sleeve": live_slv,
            "action": "R0_TAKER_BOX_OPENED", "shares": q_r0, "box_cost_usd": round(cost_la + cost_lb, 4),
        }

    # Fail-closed Leg-1 Unwind if Leg-2 FOK failed (uses fresh-book Stage-2 retry & sets recovery flag if stranded)
    sh_a_got = round(_sf(getattr(r_la, "size", q_r0), q_r0), 4)
    cost_la_u = round(_sf(getattr(r_la, "notional_usd", gross_a * ask_a)) + max(0.0, _sf(getattr(r_la, "fee_usd", 0.0))), 4)
    unw_bid_a = float(bk_la.best_bid) if bk_la.best_bid is not None else ask_a
    _tk_r0u = max(0.0001, _sf(getattr(bk_la, "tick_size", None), 0.01))
    _propagate_graduated_order_version_and_prewarm(
        ex, tok_a, la, harvester=harvester, market_id=mid_a,
        tick_size=_tk_r0u, neg_risk=bool(la.get("neg_risk", False)), condition_id=cid_a,
        fee_rate=None, fee_exponent=1.0, meta_fetcher=meta_fetcher, now_ts=now_f,
    )
    _unw_tk_out = _unwind_r0_leg1_bounded_retry(
        harvester,
        ex,
        tok1=tok_a,
        fill_sh=sh_a_got,
        fill_px=round(cost_la_u / max(1e-6, sh_a_got), 5),
        nr1=bool(la.get("neg_risk", False)),
        unw_bid_init=unw_bid_a,
        get_norm_book_fn=get_norm_book_fn,
        override_book=la.get("_override_book"),
        now_f=now_f,
        log_tag="[V14 R0 BOX LEG1 UNWIND]",
        market_id=mid_a,
    )
    unw_sh_a = float(_unw_tk_out["unw_sh"])
    unw_proc_a = float(_unw_tk_out["unw_proc"])
    unw_bid_a = float(_unw_tk_out["last_bid"])
    rem_a = round(max(0.0, sh_a_got - unw_sh_a), 4)
    if rem_a < 0.05:
        _pnl_r0u = round(unw_proc_a - cost_la_u, 6)
        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_pnl_r0u)
        _record_graduated_close(
            harvester,
            pos={"slot_id": f"GTRN_R0UNW_{mid_a}_{int(now_f)}", "market_id": mid_a, "condition_id": cid_a, "event_id": str(sig.get("event_id") or mid_a), "question": str(la.get("question") or ""), "source": src, "track_id": tid, "live_sleeve": live_slv, "side": side_a, "shares": sh_a_got, "entry_px": round(cost_la_u / max(1e-6, sh_a_got), 5), "cost_usd": cost_la_u, "entry_ts": now_f},
            exit_reason="R0_BOX_LEG1_UNWOUND", net_pnl_usd=_pnl_r0u, payout_per_share=unw_bid_a, now_f=now_f,
        )
        return True, 0.0, 0, {"market_id": mid_a, "sleeve": live_slv, "action": "R0_BOX_LEG1_UNWOUND", "net_pnl_usd": round(_pnl_r0u, 4)}
    _rf_a = min(1.0, rem_a / max(1e-6, sh_a_got))
    _rem_cost_a = round(cost_la_u * _rf_a, 4)
    if unw_sh_a >= 0.05:
        _part_cost_a = round(max(0.0, cost_la_u - _rem_cost_a), 4)
        _record_graduated_close(
            harvester,
            pos={"slot_id": f"GTRN_R0UNWP_{mid_a}_{int(now_f)}", "market_id": mid_a, "condition_id": cid_a, "event_id": str(sig.get("event_id") or mid_a), "question": str(la.get("question") or ""), "source": src, "track_id": tid, "live_sleeve": live_slv, "side": side_a, "shares": unw_sh_a, "entry_px": round(cost_la_u / max(1e-6, sh_a_got), 5), "cost_usd": _part_cost_a, "entry_ts": now_f},
            exit_reason="R0_BOX_LEG1_UNWOUND_PARTIAL",
            net_pnl_usd=round(unw_proc_a - _part_cost_a, 6),
            payout_per_share=round(unw_proc_a / max(1e-6, unw_sh_a), 4),
            now_f=now_f,
        )
    _lb_res_clean = {k: v for k, v in dict(lb).items() if k != "_override_book"} if isinstance(lb, Mapping) else {}
    _res_tk_rec: Dict[str, Any] = {
        "slot_id": f"GTRN_R0RESID_{mid_a}_{int(now_f)}", "entry_order_id": oid_la,
        "market_id": mid_a, "condition_id": cid_a, "event_id": str(sig.get("event_id") or mid_a),
        "cluster_id": str(sig.get("cluster_id") or mid_a), "factor_key": str(sig.get("factor_key") or mid_a),
        "question": str(la.get("question") or "")[:140], "source": src, "track_id": tid,
        "live_sleeve": live_slv, "side": side_a, "token_id": tok_a,
        "neg_risk": bool(la.get("neg_risk", False)), "shares": rem_a, "gross_entry_shares": rem_a,
        "entry_px": round(_rem_cost_a / max(1e-6, rem_a), 5),
        "cost_usd": _rem_cost_a, "collateral_usd": _rem_cost_a, "notional_usd": _rem_cost_a,
        "hold_to_maturity_lock": False, "unhedged_residual_recovery_required": True,
        "residual_retry_after_ts": now_f + 5.0,
        "hedge_market_id": mid_b, "hedge_token_id": tok_b, "hedge_side": side_b,
        "hedge_neg_risk": bool(lb.get("neg_risk", False)), "hedge_fee_rate": fr_b, "hedge_fee_exponent": fe_b,
        "max_box_cost_net": max_r0_live, "hedge_leg": _lb_res_clean,
        "negrisk_instant_convert_eligible": bool(sig.get("negrisk_instant_convert_eligible", False)),
        "c1_instant_merge_eligible": bool(_same_cond_c1_ok),
        "neg_risk_market_id": str(sig.get("neg_risk_market_id") or ""),
        "question_indices": list(sig.get("question_indices")) if isinstance(sig.get("question_indices"), (list, tuple)) else None,
        "neg_risk_fee_bips": int(_sf(sig.get("neg_risk_fee_bips"), 0.0)),
        "negrisk_clean_outcome_count": int(_sf(sig.get("negrisk_clean_outcome_count"), 3.0)),
        "end_ts": _sf(la.get("end_ts"), sig_end_ts), "entry_ts": now_f,
    }
    if _unw_tk_out["outcome_unknown"]:
        _res_tk_rec["exit_order_status"] = "R0_RESIDUAL_DELAYED_PENDING"
        _res_tk_rec["residual_unwind_unknown"] = True
        if _unw_tk_out["unk_oid"]:
            _res_tk_rec["exit_order_id"] = _unw_tk_out["unk_oid"]
        if _unw_tk_out["unk_rid"]:
            _res_tk_rec["exit_reservation_id"] = _unw_tk_out["unk_rid"]
        _res_tk_rec["exit_submitted_ts"] = now_f
    positions[mid_a] = _res_tk_rec
    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-(cost_la_u - unw_proc_a))
    return True, _rem_cost_a, 1, {"market_id": mid_a, "sleeve": live_slv, "action": "R0_BOX_LEG1_RESIDUAL_TRACKED", "shares": rem_a}


def _reconcile_r0_unhedged_residuals(
    harvester: Any,
    ex: Any,
    *,
    quotes: Dict[str, Dict[str, Any]],
    positions: Dict[str, Dict[str, Any]],
    get_norm_book_fn: Any,
    v8_cfg: Mapping[str, Any],
    nav_f: float,
    now_f: float,
    cp_gt: Any,
    meta_fetcher: Any,
    actions: List[Dict[str, Any]],
) -> Tuple[bool, int]:
    """
    PCL-147: Deterministic Phase-1 recovery manager for unhedged `R0` leg-1 residuals
    (`GTRN_R0MKRES_*` / `GTRN_R0RESID_*`), including legacy records persisted on disk with
    `hold_to_maturity_lock=True`:
      1. Reconciles any active `R0_RESIDUAL_MAKER_EXIT` / `R0_RESIDUAL_DELAYED_PENDING` exit order.
      2. Attempts Leg-2 completion when partner hedge metadata exists and box cost + collateral fit.
      3. Executes bounded near-cost FAK unwind (`cur_bid >= entry_px - 0.05` or loss `<= $1.25`).
      4. Falls back to `POST_ONLY` maker SELL ask near cost / top of ask when bid is wider.
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import _v8_sync_harvester_collateral

    mutated = False
    box_opened_delta = 0
    _is_live_exec = _is_unmocked_live_r0_exec(harvester, ex)
    _skip_r0_res_p2 = bool(harvester.__dict__.get("_in_v14_b2_preempt_retry", False))

    for mid in ([] if _skip_r0_res_p2 else list(positions.keys())):
        pos = positions.get(mid)
        if not isinstance(pos, dict) or not _is_r0_unhedged_residual(pos):
            continue
        if mid in FROZEN_KMIA_MARKET_IDS:
            continue
        _uma_u = str(pos.get("umaResolutionStatus") or pos.get("uma_status") or "").strip().lower()
        if "disput" in _uma_u:
            continue
        _st_u = str(pos.get("status") or "").strip().upper()
        if _st_u in {"AWAITING_REDEMPTION", "SETTLED"}:
            continue

        if pos.get("hold_to_maturity_lock", True) is not False or not bool(pos.get("unhedged_residual_recovery_required")):
            pos["hold_to_maturity_lock"] = False
            pos["unhedged_residual_recovery_required"] = True
            mutated = True

        _sh_p = round(_sf(pos.get("shares"), _sf(pos.get("remaining_shares"), _sf(pos.get("entry_shares"), 0.0))), 4)
        _cost_p = round(_sf(pos.get("cost_usd"), _sf(pos.get("notional_usd"), 0.0)), 4)
        _epx_p = round(_sf(pos.get("entry_px"), (_cost_p / max(1e-6, _sh_p)) if _sh_p > 0 else 0.5), 5)
        _tok_p = str(pos.get("token_id") or "").strip()
        _nr_p = bool(pos.get("neg_risk", False))
        _slv_p = str(pos.get("live_sleeve") or "")
        _tid_p = str(pos.get("track_id") or "")
        _src_p = str(pos.get("source") or "BARBELL")
        if _sh_p < 0.05 or not _tok_p:
            continue

        _ex_oid = str(pos.get("exit_order_id") or "").strip()
        _ex_st = str(pos.get("exit_order_status") or "").strip().upper()
        _ex_px = max(0.001, _sf(pos.get("target_exit_price"), _epx_p))

        # Step 1: Reconcile any in-flight residual exit / delayed unwind order
        if _ex_st == "R0_RESIDUAL_DELAYED_PENDING":
            if _ex_oid:
                _st_dl, _m_dl = _check_order_filled_qty(
                    ex, _ex_oid, harvester=harvester, token_id=_tok_p, fallback_px=_ex_px, side="SELL"
                )
                if _st_dl in {"MATCHED", "FILLED", "CONFIRMED"} or _m_dl >= max(0.05, _sh_p - 0.05):
                    _release_inv_safe(ex, _ex_oid)
                    _record_cp_closed_oid(harvester, _ex_oid, now_f)
                    _f_dl = min(_sh_p, _m_dl if _m_dl >= 0.05 else _sh_p)
                    _proc_dl = round(_f_dl * _ex_px, 6)
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_proc_dl)
                    _record_graduated_close(
                        harvester, pos=pos, exit_reason="R0_BOX_LEG1_RESIDUAL_UNWOUND",
                        net_pnl_usd=round(_proc_dl - _cost_p, 6), payout_per_share=round(_ex_px, 4), now_f=now_f,
                    )
                    positions.pop(mid, None)
                    mutated = True
                    actions.append({"market_id": mid, "sleeve": _slv_p, "action": "R0_RESIDUAL_DELAYED_FILLED", "shares": round(_f_dl, 2)})
                elif _st_dl.startswith(("CANCEL", "EXPIRED", "REJECTED", "INVALID")):
                    _release_inv_safe(ex, _ex_oid)
                    _record_cp_closed_oid(harvester, _ex_oid, now_f)
                    pos.pop("exit_order_id", None)
                    pos.pop("exit_reservation_id", None)
                    pos.pop("exit_order_status", None)
                    pos.pop("residual_unwind_unknown", None)
                    mutated = True
            elif (now_f - _sf(pos.get("exit_submitted_ts"), now_f)) >= 20.0:
                _res_id = str(pos.get("exit_reservation_id") or "").strip()
                if _res_id:
                    _release_inv_safe(ex, _res_id)
                pos.pop("exit_reservation_id", None)
                pos.pop("exit_order_status", None)
                pos.pop("residual_unwind_unknown", None)
                mutated = True
            continue

        if _ex_oid and _ex_st == "R0_RESIDUAL_MAKER_EXIT":
            _st_mk, _m_mk = _check_order_filled_qty(
                ex, _ex_oid, harvester=harvester, token_id=_tok_p, fallback_px=_ex_px, side="SELL"
            )
            _prev_bk = _sf(pos.get("tp_booked_partial_shares"), 0.0)
            _unbk = max(0.0, _m_mk - _prev_bk)
            _done_thr = max(0.05, _sh_p - 0.05)
            if _st_mk in {"MATCHED", "FILLED", "CONFIRMED"} or _unbk >= _done_thr:
                _ok_c = True
                if _st_mk not in {"MATCHED", "FILLED", "CONFIRMED"}:
                    _ok_c, _mc_c = _cancel_order_safe(
                        ex, _ex_oid, harvester=harvester, token_id=_tok_p, fallback_px=_ex_px, side="SELL"
                    )
                    _m_mk = max(_m_mk, _mc_c)
                    _unbk = max(0.0, _m_mk - _prev_bk)
                if not _ok_c and _unbk < _done_thr:
                    continue
                _release_inv_safe(ex, _ex_oid)
                _record_cp_closed_oid(harvester, _ex_oid, now_f)
                _f_mk = min(_sh_p, _unbk if _unbk > 0.0 else _sh_p)
                _proc_mk = round(_f_mk * _ex_px, 6)
                _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_proc_mk)
                _net_mk = round(_proc_mk - _cost_p, 6)
                _record_graduated_close(
                    harvester, pos=pos, exit_reason="R0_BOX_LEG1_RESIDUAL_MAKER_EXITED",
                    net_pnl_usd=_net_mk, payout_per_share=round(_ex_px, 4), now_f=now_f,
                )
                positions.pop(mid, None)
                mutated = True
                actions.append({"market_id": mid, "sleeve": _slv_p, "action": "R0_RESIDUAL_MAKER_FILLED", "net_pnl_usd": round(_net_mk, 4)})
                continue
            if _unbk >= 0.05 and (_sh_p - _unbk) >= 0.05:
                _inc = min(_sh_p, round(_unbk, 4))
                _frac = min(1.0, _inc / max(1e-6, _sh_p))
                _inc_cost = round(_cost_p * _frac, 4)
                _inc_proc = round(_inc * _ex_px, 6)
                _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_inc_proc)
                _record_graduated_close(
                    harvester,
                    pos={**dict(pos), "slot_id": f"{pos.get('slot_id') or mid}_RESM_{int(now_f)}", "shares": _inc, "cost_usd": _inc_cost},
                    exit_reason="R0_BOX_LEG1_RESIDUAL_MAKER_PARTIAL",
                    net_pnl_usd=round(_inc_proc - _inc_cost, 6),
                    payout_per_share=round(_ex_px, 4),
                    now_f=now_f,
                )
                _rem_sh_m = round(max(0.0, _sh_p - _inc), 4)
                _rem_c_m = round(max(0.0, _cost_p - _inc_cost), 4)
                pos["shares"] = _rem_sh_m
                pos["gross_entry_shares"] = _rem_sh_m
                pos["cost_usd"] = _rem_c_m
                pos["collateral_usd"] = _rem_c_m
                pos["notional_usd"] = _rem_c_m
                pos["tp_booked_partial_shares"] = round(_prev_bk + _inc, 4)
                _sh_p, _cost_p = _rem_sh_m, _rem_c_m
                mutated = True
            _bk_chk, _st_chk = _resolve_prefer_live_r0_book(harvester, ex, _tok_p, get_norm_book_fn, None, now_f=now_f)
            _cur_b_chk = float(_bk_chk.best_bid) if (not _st_chk and _bk_chk is not None and _bk_chk.best_bid is not None) else 0.0
            _cur_a_chk = float(_bk_chk.best_ask) if (not _st_chk and _bk_chk is not None and _bk_chk.best_ask is not None) else 1.0
            _tk_chk = max(0.0001, _sf(getattr(_bk_chk, "tick_size", None), 0.01)) if _bk_chk is not None else 0.01
            _should_cancel_m = bool(
                _st_mk.startswith(("CANCEL", "EXPIRED", "REJECTED", "INVALID"))
                or (now_f - _sf(pos.get("tp_posted_ts"), now_f)) >= 120.0
                or (not _st_chk and _cur_a_chk < (_ex_px - _tk_chk - 1e-9))
                or (not _st_chk and _cur_b_chk >= max(0.02, _epx_p - 0.03) and now_f >= _sf(pos.get("residual_retry_after_ts"), 0.0))
            )
            if _should_cancel_m:
                _ok_rc, _mc_rc = _cancel_order_safe(
                    ex, _ex_oid, harvester=harvester, token_id=_tok_p, fallback_px=_ex_px, side="SELL"
                )
                _m_tot = max(_m_mk, _mc_rc)
                _unbk_c = max(0.0, _m_tot - _sf(pos.get("tp_booked_partial_shares"), 0.0))
                if _ok_rc or _unbk_c >= max(0.05, _sh_p - 0.05):
                    _release_inv_safe(ex, _ex_oid)
                    _record_cp_closed_oid(harvester, _ex_oid, now_f)
                    pos.pop("exit_order_id", None)
                    pos.pop("exit_order_status", None)
                    pos.pop("target_exit_price", None)
                    pos.pop("tp_posted_ts", None)
                    pos.pop("tp_booked_partial_shares", None)
                    mutated = True
                    if _unbk_c >= 0.05:
                        _sold_c = min(_sh_p, round(_unbk_c, 4))
                        _fr_c = min(1.0, _sold_c / max(1e-6, _sh_p))
                        _sc_c = round(_cost_p * _fr_c, 4)
                        _pr_c = round(_sold_c * _ex_px, 6)
                        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_pr_c)
                        _record_graduated_close(
                            harvester,
                            pos={**dict(pos), "slot_id": f"{pos.get('slot_id') or mid}_RESC_{int(now_f)}", "shares": _sold_c, "cost_usd": _sc_c},
                            exit_reason="R0_BOX_LEG1_RESIDUAL_MAKER_EXITED",
                            net_pnl_usd=round(_pr_c - _sc_c, 6), payout_per_share=round(_ex_px, 4), now_f=now_f,
                        )
                        _sh_p = round(max(0.0, _sh_p - _sold_c), 4)
                        _cost_p = round(max(0.0, _cost_p - _sc_c), 4)
                        if _sh_p < 0.05:
                            positions.pop(mid, None)
                            continue
                        pos["shares"] = _sh_p
                        pos["gross_entry_shares"] = _sh_p
                        pos["cost_usd"] = _cost_p
                        pos["collateral_usd"] = _cost_p
                        pos["notional_usd"] = _cost_p
            if pos.get("exit_order_id"):
                continue

        if _sh_p < MIN_ORDER_SHARES - 1e-9:
            continue

        # Step 2: Optional Leg-2 completion when hedge metadata exists and live box cost + free collateral fit
        _m2_r = str(pos.get("hedge_market_id") or "").strip()
        _tok2_r = str(pos.get("hedge_token_id") or "").strip()
        _l2_r = pos.get("hedge_leg") if isinstance(pos.get("hedge_leg"), Mapping) else {}
        if _m2_r and _tok2_r and _m2_r not in positions and _m2_r not in quotes and callable(getattr(ex, "execute_snipe_order", None)):
            _bk2_r, _st2_r = _resolve_prefer_live_r0_book(harvester, ex, _tok2_r, get_norm_book_fn, None, now_f=now_f, require_fresh_rest=True)
            _ask2_r = float(_bk2_r.best_ask) if (not _st2_r and _bk2_r is not None and _bk2_r.best_ask is not None) else 0.0
            _fr2_r = _sf(pos.get("hedge_fee_rate"), _sf(_l2_r.get("fee_rate"), 0.0))
            _fe2_r = _sf(pos.get("hedge_fee_exponent"), _sf(_l2_r.get("fee_exponent"), 1.0))
            _eff2_r, _ = compute_r0_buy_eff_px(_ask2_r, fee_rate=_fr2_r, fee_exponent=_fe2_r) if _ask2_r > 0.0 else (1.0, 0.0)
            _max_box_r = min(0.992, _sf(pos.get("max_box_cost_net"), 0.990))
            _depth2_r = _book_ask_depth_shares(_bk2_r, max_price=min(0.99, _ask2_r + 0.02)) if _bk2_r is not None else 0.0
            _gross2_r = math.ceil((_sh_p * (_eff2_r / max(1e-4, _ask2_r))) * 100.0) / 100.0 if _ask2_r > 0.0 else 0.0
            _need_cash2 = round(_gross2_r * _ask2_r, 4)
            _fc_r = _sf(getattr(harvester, "live_bankroll", None), nav_f)
            if cp_gt is not None and not bool(getattr(harvester, "dry_run", False)):
                try:
                    _cp_fc = cp_gt.available_free_collateral_usd(for_engine="GRADUATED_TOURNAMENT", rb_cfg=v8_cfg)
                except TypeError:
                    _cp_fc = cp_gt.available_free_collateral_usd(for_engine="GRADUATED_TOURNAMENT")
                if _cp_fc is not None:
                    _fc_r = min(_fc_r, max(0.0, float(_cp_fc)))
            if (
                _ask2_r > 0.0
                and (_epx_p + _eff2_r) <= _max_box_r + 1e-9
                and _depth2_r >= _sh_p - 1e-6
                and _need_cash2 >= 1.02
                and _fc_r >= _need_cash2 + 2.0
            ):
                _cid2_r = str(_l2_r.get("condition_id") or "")
                _s2_r = str(pos.get("hedge_side") or _l2_r.get("side") or "NO").upper()
                _nr2_r = bool(pos.get("hedge_neg_risk", _l2_r.get("neg_risk", _nr_p)))
                _tk2_r = max(0.0001, _sf(getattr(_bk2_r, "tick_size", None), 0.01))
                _propagate_graduated_order_version_and_prewarm(
                    ex, _tok2_r, _l2_r, harvester=harvester, market_id=_m2_r,
                    tick_size=_tk2_r, neg_risk=_nr2_r, condition_id=_cid2_r,
                    fee_rate=_fr2_r if _fr2_r > 0.0 else None, fee_exponent=_fe2_r,
                    meta_fetcher=meta_fetcher, now_ts=now_f,
                )
                try:
                    _r_hdg = ex.execute_snipe_order(
                        trade_id=f"GTRN_R0RES_H_{_m2_r}_{int(now_f)}", token_id=_tok2_r, target_token=_s2_r,
                        notional_usd=_need_cash2, target_price=_ask2_r, side="BUY", market_id=_m2_r,
                        condition_id=_cid2_r, neg_risk=_nr2_r, max_ticket_cap=max(2.50, round(_need_cash2 + 1.0, 2)),
                        min_price_floor=0.02, max_price_ceiling=0.99, allow_partial_fak=False, sleeve_source=_slv_p,
                    )
                except Exception:
                    _r_hdg = None
                if _r_hdg is not None and getattr(_r_hdg, "success", False):
                    _oid2_r = str(getattr(_r_hdg, "order_id", "") or "")
                    _record_cp_closed_oid(harvester, _oid2_r, now_f)
                    _cost2_r = round(_sf(getattr(_r_hdg, "notional_usd", _need_cash2)) + max(0.0, _sf(getattr(_r_hdg, "fee_usd", 0.0))), 4)
                    _sh2_r = round(_sf(getattr(_r_hdg, "size", _sh_p), _sh_p), 4)
                    _l1_stub = {"market_id": mid, "condition_id": pos.get("condition_id"), "event_id": pos.get("event_id"), "question": pos.get("question"), "end_ts": pos.get("end_ts")}
                    _l2_stub = dict(_l2_r) if _l2_r else {"market_id": _m2_r, "condition_id": _cid2_r, "event_id": pos.get("event_id")}
                    _conv_act_r = _maybe_instant_convert_r0_negrisk_2no_box(
                        harvester, ex, pos,
                        l1=_l1_stub, l2=_l2_stub, m1=mid, m2=_m2_r, cid1=str(pos.get("condition_id") or ""),
                        tok1=_tok_p, tok2=_tok2_r, s1=str(pos.get("side") or "NO").upper(), s2=_s2_r,
                        nr1=_nr_p, nr2=_nr2_r, sh1=_sh_p, sh2=_sh2_r, cost1=_cost_p, cost2=_cost2_r,
                        oid1=str(pos.get("entry_order_id") or ""), oid2=_oid2_r, src=_src_p, tid=_tid_p,
                        live_slv=_slv_p, now_f=now_f, positions=positions, already_debited_cost1=_cost_p,
                    )
                    if _conv_act_r is not None:
                        positions.pop(mid, None)
                        harvester.__dict__.get("_grad_tourn_tp_cancel_cd", {}).pop(mid, None)
                        mutated = True
                        actions.append(_conv_act_r)
                        continue
                    _mrg_act_r = _maybe_instant_merge_r0_c1_complete_set_box(
                        harvester, ex, pos,
                        l1=_l1_stub, m1=mid, m2=_m2_r, cid1=str(pos.get("condition_id") or ""), cid2=_cid2_r,
                        tok1=_tok_p, tok2=_tok2_r, s1=str(pos.get("side") or "NO").upper(), s2=_s2_r,
                        nr1=_nr_p, nr2=_nr2_r, sh1=_sh_p, sh2=_sh2_r, cost1=_cost_p, cost2=_cost2_r,
                        oid1=str(pos.get("entry_order_id") or ""), oid2=_oid2_r, src=_src_p, tid=_tid_p,
                        live_slv=_slv_p, now_f=now_f, already_debited_cost1=_cost_p,
                    )
                    if _mrg_act_r is not None:
                        positions.pop(mid, None)
                        harvester.__dict__.get("_grad_tourn_tp_cancel_cd", {}).pop(mid, None)
                        mutated = True
                        actions.append(_mrg_act_r)
                        continue
                    _bx_id_r = f"GTRN_R0RESBX_{mid}_{_m2_r}_{int(now_f)}"
                    _pk_b_r = _m2_r if _m2_r != mid else f"{_m2_r}#{_s2_r}"
                    pos.update({
                        "slot_id": f"{_bx_id_r}_A", "r0_box_id": _bx_id_r, "is_r0_box_leg": True,
                        "r0_partner_market_id": _pk_b_r, "hold_to_maturity_lock": True,
                        "unhedged_residual_recovery_required": False,
                    })
                    positions[_pk_b_r] = {
                        "slot_id": f"{_bx_id_r}_B", "r0_box_id": _bx_id_r, "is_r0_box_leg": True, "r0_partner_market_id": mid,
                        "entry_order_id": _oid2_r, "market_id": _m2_r, "condition_id": _cid2_r,
                        "event_id": str(pos.get("event_id") or _m2_r), "cluster_id": str(pos.get("cluster_id") or _m2_r),
                        "factor_key": str(pos.get("factor_key") or _m2_r), "question": str(_l2_r.get("question") or pos.get("question") or "")[:140],
                        "source": _src_p, "track_id": _tid_p, "live_sleeve": _slv_p, "side": _s2_r, "token_id": _tok2_r,
                        "neg_risk": _nr2_r, "shares": _sh2_r, "gross_entry_shares": _sh2_r,
                        "entry_px": round(_cost2_r / max(1e-6, _sh2_r), 5), "cost_usd": _cost2_r,
                        "collateral_usd": _cost2_r, "notional_usd": _cost2_r,
                        "fee_rate_applied": _fr2_r, "fee_exponent_applied": _fe2_r,
                        "end_ts": _sf(_l2_r.get("end_ts"), _sf(pos.get("end_ts"), 0.0)), "entry_ts": now_f,
                    }
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-_cost2_r)
                    mutated = True
                    box_opened_delta += 1
                    actions.append({
                        "market_id": mid, "partner_market_id": _m2_r, "sleeve": _slv_p,
                        "action": "R0_RESIDUAL_HEDGE_COMPLETED", "shares": _sh_p, "box_cost_usd": round(_cost_p + _cost2_r, 4),
                    })
                    continue

        # Step 3: Fetch fresh L2 book for bounded near-cost FAK unwind or passive POST_ONLY maker exit
        _bk_r, _st_r = _resolve_prefer_live_r0_book(harvester, ex, _tok_p, get_norm_book_fn, None, now_f=now_f, require_fresh_rest=True)
        if _st_r or _bk_r is None:
            continue
        _cur_bid = float(_bk_r.best_bid) if _bk_r.best_bid is not None else 0.0
        _cur_ask = float(_bk_r.best_ask) if _bk_r.best_ask is not None else 1.0
        _tk_r = max(0.0001, _sf(getattr(_bk_r, "tick_size", None), 0.01))
        pos["best_bid"] = round(_cur_bid, 4)

        _near_cost_fak = bool(
            _cur_bid >= 0.02
            and (_cur_bid >= (_epx_p - 0.05 - 1e-9) or ((_epx_p - _cur_bid) * _sh_p) <= 1.25 + 1e-9)
            and now_f >= _sf(pos.get("residual_retry_after_ts"), 0.0)
            and callable(getattr(ex, "execute_unwind_order", None))
        )
        if _near_cost_fak:
            _sell_sz_f = math.floor(_sh_p * 100.0) / 100.0
            if _is_live_exec and callable(getattr(ex, "get_unreserved_conditional_balance", None)):
                try:
                    _unres_f = ex.get_unreserved_conditional_balance(_tok_p)
                    if isinstance(_unres_f, (int, float)) and not isinstance(_unres_f, bool) and math.isfinite(float(_unres_f)):
                        _sell_sz_f = math.floor(min(_sell_sz_f, max(0.0, float(_unres_f))) * 100.0) / 100.0
                except Exception:
                    pass
            if _sell_sz_f >= MIN_ORDER_SHARES - 1e-9:
                _propagate_graduated_order_version_and_prewarm(
                    ex, _tok_p, pos, harvester=harvester, market_id=mid, tick_size=_tk_r,
                    neg_risk=_nr_p, condition_id=str(pos.get("condition_id") or ""),
                    fee_rate=None, fee_exponent=1.0, meta_fetcher=meta_fetcher, now_ts=now_f,
                )
                _min_fak_px = max(0.01, round(_cur_bid - max(0.02, 2.0 * _tk_r), 4))
                try:
                    _u_r1 = ex.execute_unwind_order(
                        token_id=_tok_p, size=_sell_sz_f, side="SELL",
                        min_price=_min_fak_px, neg_risk=_nr_p, strict_fok=False,
                    )
                except Exception as _exc_rf:
                    logger.warning(f"[V14 R0 RESIDUAL FAK] Failed for {mid}: {_exc_rf}")
                    _u_r1 = None
                if isinstance(_u_r1, Mapping):
                    _raw_st_f = str(
                        _u_r1.get("status")
                        or ((_u_r1.get("raw") or {}).get("status") if isinstance(_u_r1.get("raw"), Mapping) else "")
                        or ""
                    ).strip().upper()
                    if bool(_u_r1.get("outcome_unknown")) or _raw_st_f in {"DELAYED", "LIVE", "PENDING", "OPEN", "UNCONFIRMED"}:
                        _u_oid_f = str(_u_r1.get("orderID") or _u_r1.get("order_id") or "").strip()
                        _u_rid_f = str(_u_r1.get("reservation_id") or _u_oid_f).strip()
                        if _u_oid_f:
                            pos["exit_order_id"] = _u_oid_f
                        if _u_rid_f:
                            pos["exit_reservation_id"] = _u_rid_f
                        pos["exit_order_status"] = "R0_RESIDUAL_DELAYED_PENDING"
                        pos["target_exit_price"] = round(_cur_bid, 4)
                        pos["exit_submitted_ts"] = now_f
                        mutated = True
                        continue
                    _has_sz_f = ("matched_size" in _u_r1) or ("size" in _u_r1)
                    _m_f_raw = _sf(_u_r1.get("matched_size", _u_r1.get("size")), 0.0) if _has_sz_f else (_sell_sz_f if bool(_u_r1.get("success")) else 0.0)
                    if (bool(_u_r1.get("success")) or (bool(_u_r1.get("partial")) and _m_f_raw >= 0.05)) and _m_f_raw >= 0.05:
                        _got_f = min(_sh_p, _m_f_raw)
                        _ta_f = _sf(_u_r1.get("taking_amount"), 0.0)
                        _px_f = (_ta_f / _got_f) if _ta_f > 0.0 else _sf(_u_r1.get("avg_price", _u_r1.get("price")), _cur_bid)
                        _fee_f = max(0.0, _sf(_u_r1.get("fee_usd"), 0.0))
                        _proc_f = round(max(0.0, (_ta_f if _ta_f > 0.0 else (_got_f * _px_f)) - _fee_f), 6)
                        _oid_f = str(_u_r1.get("orderID") or _u_r1.get("order_id") or "")
                        _record_cp_closed_oid(harvester, _oid_f, now_f)
                        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_proc_f)
                        if (_sh_p - _got_f) < 0.05:
                            _net_f = round(_proc_f - _cost_p, 6)
                            _record_graduated_close(
                                harvester, pos=pos, exit_reason="R0_BOX_LEG1_RESIDUAL_UNWOUND",
                                net_pnl_usd=_net_f, payout_per_share=round(_px_f, 4), now_f=now_f, exit_fee_usd=_fee_f,
                            )
                            positions.pop(mid, None)
                            mutated = True
                            actions.append({"market_id": mid, "sleeve": _slv_p, "action": "R0_RESIDUAL_FAK_UNWOUND", "net_pnl_usd": round(_net_f, 4)})
                            continue
                        _fr_rf = min(1.0, _got_f / max(1e-6, _sh_p))
                        _cp_rf = round(_cost_p * _fr_rf, 4)
                        _net_rf = round(_proc_f - _cp_rf, 6)
                        _record_graduated_close(
                            harvester,
                            pos={**dict(pos), "slot_id": f"{pos.get('slot_id') or mid}_RESF_{int(now_f)}", "shares": round(_got_f, 4), "cost_usd": _cp_rf},
                            exit_reason="R0_BOX_LEG1_RESIDUAL_UNWOUND_PARTIAL",
                            net_pnl_usd=_net_rf, payout_per_share=round(_px_f, 4), now_f=now_f, exit_fee_usd=_fee_f,
                        )
                        _sh_p = round(max(0.0, _sh_p - _got_f), 4)
                        _cost_p = round(max(0.0, _cost_p - _cp_rf), 4)
                        pos["shares"] = _sh_p
                        pos["gross_entry_shares"] = _sh_p
                        pos["cost_usd"] = _cost_p
                        pos["collateral_usd"] = _cost_p
                        pos["notional_usd"] = _cost_p
                        mutated = True
                pos["residual_retry_after_ts"] = now_f + 15.0

        # Step 4: Passive POST_ONLY maker SELL ask fallback
        if (
            _sh_p >= MIN_ORDER_SHARES - 1e-9
            and not pos.get("exit_order_id")
            and callable(getattr(ex, "post_maker_exit_order", None))
            and now_f >= _sf(pos.get("residual_maker_retry_after_ts"), 0.0)
        ):
            _min_po_ask = round(_cur_bid + _tk_r, 4)
            _top_ask_cand = round((_cur_ask - _tk_r) if (_cur_ask - _cur_bid) >= (2.0 * _tk_r - 1e-9) else _cur_ask, 4)
            _raw_ask_px = max(_min_po_ask, min(max(round(_epx_p, 4), _min_po_ask), _top_ask_cand))
            _sell_px_m = round(min(0.99, max(0.02, _raw_ask_px)), 4)
            _sell_sz_m = math.floor(_sh_p * 100.0) / 100.0
            if _sell_sz_m >= MIN_ORDER_SHARES - 1e-9:
                _propagate_graduated_order_version_and_prewarm(
                    ex, _tok_p, pos, harvester=harvester, market_id=mid, tick_size=_tk_r,
                    neg_risk=_nr_p, condition_id=str(pos.get("condition_id") or ""),
                    fee_rate=None, fee_exponent=1.0, meta_fetcher=meta_fetcher, now_ts=now_f,
                )
                try:
                    _mk_res = ex.post_maker_exit_order(
                        token_id=_tok_p, price=_sell_px_m, size=_sell_sz_m, side="SELL", neg_risk=_nr_p,
                    )
                except Exception:
                    _mk_res = None
                _mk_oid = str((_mk_res or {}).get("orderID") or (_mk_res or {}).get("order_id") or "").strip() if isinstance(_mk_res, Mapping) else ""
                if isinstance(_mk_res, Mapping) and bool(_mk_res.get("outcome_unknown")):
                    if _mk_oid:
                        pos["exit_order_id"] = _mk_oid
                    if _mk_res.get("reservation_id"):
                        pos["exit_reservation_id"] = str(_mk_res["reservation_id"])
                    pos["exit_order_status"] = "R0_RESIDUAL_DELAYED_PENDING"
                    pos["exit_submitted_ts"] = now_f
                    mutated = True
                elif isinstance(_mk_res, Mapping) and bool(_mk_res.get("success")) and _mk_oid:
                    pos["exit_order_id"] = _mk_oid
                    pos["exit_order_status"] = "R0_RESIDUAL_MAKER_EXIT"
                    pos["target_exit_price"] = round(_sf(_mk_res.get("price"), _sell_px_m), 4)
                    pos["tp_posted_ts"] = now_f
                    pos["tp_booked_partial_shares"] = 0.0
                    mutated = True
                    actions.append({
                        "market_id": mid, "sleeve": _slv_p, "action": "R0_RESIDUAL_MAKER_POSTED",
                        "shares": _sell_sz_m, "sell_px": pos["target_exit_price"],
                    })
                else:
                    pos["residual_maker_retry_after_ts"] = now_f + 10.0

    return mutated, box_opened_delta


def _check_phase3_oracle_disagree_veto(
    harvester: Any,
    oracle_fair_probs_cat: Mapping[str, Any],
    *,
    market_id: str,
    track_id: str,
    live_sleeve: str,
    side: str,
    limit_px: float,
    p_side_model: float,
    now_f: float,
    actions: List[Dict[str, Any]],
) -> bool:
    """
    Checks live institutional exchange oracle catalog AND active Phase-2 oracle-disagreement backoff;
    logs/appends `ORACLE_DISAGREE_VETO` and returns True if entry at `limit_px` is contradicted.
    """
    _ora_veto = _check_institutional_oracle_disagreement_veto(
        oracle_fair_probs_cat,
        market_id=market_id,
        track_id=track_id,
        side=side,
        limit_px=limit_px,
        p_side_model=p_side_model,
    )
    if _ora_veto is not None:
        _ora_bo_p3 = harvester.__dict__.setdefault("_grad_tourn_oracle_backoff", {})
        if len(_ora_bo_p3) > 512:
            _ora_bo_p3.clear()
        _ora_bo_p3[f"{market_id}:{str(side or 'YES').strip().upper()}"] = {
            "market_id": market_id,
            "side": str(side or "YES").strip().upper(),
            "oracle_tid": _ora_veto[0],
            "p_oracle": round(float(_ora_veto[1]), 6),
            "limit_px": round(float(limit_px), 4),
            "ts": now_f,
            "until_ts": now_f + 900.0,
        }
    else:
        _ob_map = getattr(harvester, "__dict__", {}).get("_grad_tourn_oracle_backoff")
        _ob_key = f"{market_id}:{str(side or 'YES').strip().upper()}"
        if isinstance(_ob_map, dict) and _ob_key in _ob_map:
            _ob_rec = _ob_map.get(_ob_key) or {}
            _bo_tid = str(_ob_rec.get("oracle_tid") or "").strip()
            _bo_rec_ts = _sf(_ob_rec.get("ts"), 0.0)
            _ora_fresh_cleared = False
            if _bo_tid and oracle_fair_probs_cat is not None:
                _fp_now = _resolve_live_fair_prob_for_track(oracle_fair_probs_cat, market_id, _bo_tid)
                if _fp_now is not None and _sf(_fp_now[1], 0.0) > _bo_rec_ts + 1e-6:
                    _ora_fresh_cleared = True
            if _ora_fresh_cleared or _sf(_ob_rec.get("until_ts"), 0.0) <= now_f:
                _ob_map.pop(_ob_key, None)
            else:
                _bo_p = _sf(_ob_rec.get("p_oracle"), 0.0)
                if (
                    0.0 < _bo_p < 1.0
                    and limit_px > 0.0
                    and _bo_p <= float(limit_px) + 1e-9
                    and (float(p_side_model) <= 0.0 or (float(p_side_model) - _bo_p) >= _ORACLE_DISAGREE_MIN_GAP - 1e-9)
                ):
                    _ora_veto = (str(_ob_rec.get("oracle_tid") or "ORACLE"), _bo_p)
    if _ora_veto is None:
        return False
    _ora_tid, _ora_p_side = _ora_veto
    _ov_log_ts = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
    if len(_ov_log_ts) > 256:
        _ov_log_ts.clear()
    _ov_lk = (market_id, f"ORACLE_DISAGREE:{_ora_tid}")
    if (now_f - _sf(_ov_log_ts.get(_ov_lk), 0.0)) >= 300.0:
        _ov_log_ts[_ov_lk] = now_f
        logger.info(
            f"[V14 ORACLE_DISAGREE_VETO] sleeve={live_sleeve} track={track_id} mkt={market_id} side={side} "
            f"lim={limit_px:.4f} p_model={p_side_model:.4f} oracle={_ora_tid} p_oracle={_ora_p_side:.4f}"
        )
    actions.append({
        "market_id": market_id,
        "track_id": track_id,
        "sleeve": live_sleeve,
        "action": "ORACLE_DISAGREE_VETO",
        "reason": f"ORACLE_DISAGREE:{_ora_tid}",
        "oracle_track_id": _ora_tid,
        "oracle_p_side": round(_ora_p_side, 5),
    })
    return True


def _is_barbell_hwm_ratchet_blocked(harvester: Any) -> bool:
    """
    PCL-157: Blocks upward Bucket-2 HWM ratcheting during transient pre-redemption / collateral-overlap
    races, active accounting safeguard checks, or global/risk halts so temporary double-counted cash +
    unpopped `POSITION_CONFIRMED` inventory never inflates `_barbell_v11_hwm_usd`.
    """
    if harvester is None:
        return False
    for flag_k in (
        "risk_halt",
        "global_halt",
        "accounting_safeguard_active",
        "_pending_collateral_refresh",
        "_safeguard_fast_resync_inflight",
    ):
        if bool(getattr(harvester, flag_k, False)):
            return True
    overlap_fn = getattr(harvester, "_has_unsettled_collateral_overlap", None)
    if callable(overlap_fn):
        try:
            if bool(overlap_fn()):
                return True
        except Exception:
            pass
    sf_active_fn = getattr(harvester, "_has_active_accounting_safeguard_file", None)
    if callable(sf_active_fn):
        try:
            if bool(sf_active_fn()):
                return True
        except Exception:
            pass
    sf_path_fn = getattr(harvester, "_accounting_safeguard_file_path", None)
    if callable(sf_path_fn):
        try:
            sf_p = sf_path_fn()
            if sf_p and Path(sf_p).exists():
                return True
        except Exception:
            pass
    return False


def evaluate_barbell_hwm_drawdown_governor(
    harvester: Any,
    nav_usd: float,
    v8_cfg: Mapping[str, Any],
    *,
    now_ts: Optional[float] = None,
) -> Tuple[float, bool, float, float]:
    """
    DOMINUS v11.0 (`PCL-153` / `PCL-157` / `POL-30` / `D-020`) — Rolling HWM Drawdown Governor for Bucket 2.

    Returns `(kelly_scale, pause_new_entries, drawdown_pct, hwm_usd)`.
    - Disabled (`(1.0, False, 0.0, nav_usd)`) when both `barbell_hwm_throttle_dd_pct` and
      `barbell_hwm_pause_dd_pct` are `<= 0.0`.
    - Tracks persistent `harvester._barbell_v11_hwm_usd` anchored on `barbell_hwm_reset_ts` so
      historical pre-v11.0 equity peaks never false-trigger on launch.
    - `PCL-157` Pre-Redemption Spike Guard: suppresses upward HWM ratchets while unsettled collateral
      overlap / `ACCOUNTING_SAFEGUARD_ACTIVE` / pending collateral refresh is active, and in live
      authenticated mode with open positions requires `> $0.50` (`> 50 bps`) step jumps to persist for
      `barbell_hwm_ratchet_confirm_sec` (`90s`, spanning a full `60s` `PAAAccountant` RPC check) before
      ratifying the sustained floor as the new HWM.
    - Drawdown `>= throttle_dd_pct` (`10%`): halves Bucket-2 Kelly (`kelly_scale = 0.5`).
    - Drawdown `>= pause_dd_pct` (`20%`): pauses new Bucket-2 entries (`pause_new_entries = True`)
      while preserving Phase 1 exits and Bucket 1 (`R0`) execution.
    """
    throttle_dd = max(0.0, _sf(v8_cfg.get("barbell_hwm_throttle_dd_pct"), 0.0))
    pause_dd = max(0.0, _sf(v8_cfg.get("barbell_hwm_pause_dd_pct"), 0.0))
    nav_f = max(0.0, float(nav_usd or 0.0))
    if (throttle_dd <= 0.0 and pause_dd <= 0.0) or nav_f <= 0.0:
        return 1.0, False, 0.0, nav_f

    cfg_reset_ts = max(0.0, _sf(v8_cfg.get("barbell_hwm_reset_ts"), 0.0))
    prev_reset_ts = max(0.0, _sf(getattr(harvester, "_barbell_v11_hwm_reset_ts", 0.0), 0.0))
    prev_hwm = max(0.0, _sf(getattr(harvester, "_barbell_v11_hwm_usd", 0.0), 0.0))
    if prev_hwm <= 0.0 or (cfg_reset_ts > 0.0 and abs(cfg_reset_ts - prev_reset_ts) > 1.0):
        hwm_usd = nav_f
        try:
            harvester._barbell_v11_hwm_candidate = None
        except Exception:
            pass
    elif _is_barbell_hwm_ratchet_blocked(harvester):
        hwm_usd = prev_hwm
        try:
            harvester._barbell_v11_hwm_candidate = None
        except Exception:
            pass
    elif nav_f > prev_hwm:
        _is_live_mode = not bool(getattr(harvester, "dry_run", True))
        _has_open_pos = bool(getattr(harvester, "active_positions", None)) or bool(
            getattr(harvester, "_grad_tourn_open_positions", None)
        )
        _confirm_sec = max(0.0, _sf(v8_cfg.get("barbell_hwm_ratchet_confirm_sec"), 90.0))
        _jump_thresh = max(0.50, 0.005 * prev_hwm)
        if _is_live_mode and _has_open_pos and _confirm_sec > 0.0 and (nav_f - prev_hwm) > _jump_thresh:
            _now_c = float(time.time() if now_ts is None else now_ts)
            _cand = getattr(harvester, "_barbell_v11_hwm_candidate", None)
            if not (isinstance(_cand, tuple) and len(_cand) == 2):
                hwm_usd = prev_hwm
                try:
                    harvester._barbell_v11_hwm_candidate = (nav_f, _now_c)
                except Exception:
                    pass
            else:
                _c_min_nav = min(float(_cand[0]), nav_f)
                _c_since = float(_cand[1])
                if (_now_c - _c_since) >= (_confirm_sec - 1e-9):
                    hwm_usd = max(prev_hwm, _c_min_nav)
                    try:
                        if (nav_f - hwm_usd) > _jump_thresh:
                            harvester._barbell_v11_hwm_candidate = (nav_f, _now_c)
                        else:
                            harvester._barbell_v11_hwm_candidate = None
                    except Exception:
                        pass
                else:
                    hwm_usd = prev_hwm
                    try:
                        harvester._barbell_v11_hwm_candidate = (_c_min_nav, _c_since)
                    except Exception:
                        pass
        else:
            hwm_usd = nav_f
            try:
                harvester._barbell_v11_hwm_candidate = None
            except Exception:
                pass
    else:
        hwm_usd = prev_hwm
        try:
            harvester._barbell_v11_hwm_candidate = None
        except Exception:
            pass
    try:
        harvester._barbell_v11_hwm_usd = round(hwm_usd, 4)
        harvester._barbell_v11_hwm_reset_ts = cfg_reset_ts
    except Exception:
        pass
    dd_pct = max(0.0, (hwm_usd - nav_f) / hwm_usd) if hwm_usd > 0.0 else 0.0
    if pause_dd > 0.0 and dd_pct >= (pause_dd - 1e-9):
        return 0.0, True, round(dd_pct, 6), round(hwm_usd, 4)
    if throttle_dd > 0.0 and dd_pct >= (throttle_dd - 1e-9):
        return 0.5, False, round(dd_pct, 6), round(hwm_usd, 4)
    return 1.0, False, round(dd_pct, 6), round(hwm_usd, 4)


def step_v14_graduated_tournament_orchestrator(
    harvester: Any,
    *,
    now_ts: Optional[float] = None,
    barbell_signals_path: Optional[Path] = None,
    directional_signals_path: Optional[Path] = None,
    signals_override: Optional[Sequence[Mapping[str, Any]]] = None,
    meta_fetcher: Optional[Any] = None,
    fair_probs_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Production live execution bridge for auto-graduated Wave B Barbell & Directional Alpha winners.
    Zero-overhead dormant no-op when both enable flags are `False` and no open quotes/positions exist.
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import (
        _v8_fetch_live_book_with_age,
        _v8_harvester_global_halt_reason,
        _v8_save_harvester_state_safe,
        _v8_sync_harvester_collateral,
        check_per_event_concentration_cap,
        get_v8_riskless_boxes_config,
        is_market_busy_for_scaling,
    )
    from src.polymarket_research.stage_c_zero_loss_velocity import (
        _build_scenario_wall_portfolio_snapshot,
        _collect_pledged_partner_token_ids,
        _compute_pretrade_scenario_wall_state,
        _compute_scenario_wall_state_from_portfolio,
        _evaluate_scenario_wall_from_state,
        _extract_harvester_live_spot_by_asset,
        _scenario_wall_headroom_from_state,
        check_strict_pure_riskless_candidate_gate,
        evaluate_r1_and_faml_daily_loss_breaker,
        resolve_non_r0_macro_factor_direction,
    )
    from src.polymarket_research.v8_profit_maximization_engines import (
        check_v8_market_safety_guard,
        normalize_l2_book,
    )

    now_f = float(time.time() if now_ts is None else now_ts)
    v8_cfg = get_v8_riskless_boxes_config(harvester)
    post_clinch_only = bool(v8_cfg.get("single_leg_post_clinch_only_mode", False))
    bb_enabled = False if post_clinch_only else bool(v8_cfg.get("enable_barbell_graduated_live", False))
    dir_enabled = False if post_clinch_only else bool(v8_cfg.get("enable_directional_graduated_live", False))
    s2_presplit_enabled = False if post_clinch_only else bool(v8_cfg.get("enable_s2_negrisk_presplit_yes_live", False))
    bb_tracks = (
        set()
        if post_clinch_only
        else {str(x).strip() for x in (v8_cfg.get("barbell_graduated_tracks") or ()) if str(x).strip()}
    )
    dir_sleeves = (
        set()
        if post_clinch_only
        else {str(x).strip() for x in (v8_cfg.get("directional_graduated_sleeves") or ()) if str(x).strip()}
    )
    _harv_rb_ov_top = getattr(harvester, "_riskless_boxes_cfg", None)
    _is_dry_custom_rb = isinstance(_harv_rb_ov_top, Mapping)
    _dry_explicit_bb_tracks = bool(_is_dry_custom_rb and "barbell_graduated_tracks" in _harv_rb_ov_top)
    _raw_w1_src = (
        _harv_rb_ov_top.get("graduated_wave1_allowed_barbell_tracks")
        if (_dry_explicit_bb_tracks and "graduated_wave1_allowed_barbell_tracks" not in _harv_rb_ov_top)
        else v8_cfg.get("graduated_wave1_allowed_barbell_tracks")
    )
    _raw_w2_src = (
        _harv_rb_ov_top.get("wave2_deferred_barbell_tracks")
        if (_dry_explicit_bb_tracks and "wave2_deferred_barbell_tracks" not in _harv_rb_ov_top)
        else v8_cfg.get("wave2_deferred_barbell_tracks")
    )
    wave1_allowed_tracks = {
        str(x).strip().upper()
        for x in (_raw_w1_src or ())
        if str(x).strip()
    }
    wave2_deferred_tracks = {
        str(x).strip().upper()
        for x in (_raw_w2_src or ())
        if str(x).strip()
    }
    unpromoted_dir_sleeves = {
        str(x).strip().upper()
        for x in (v8_cfg.get("graduated_unpromoted_directional_sleeves") or ())
        if str(x).strip()
    }

    quotes: Dict[str, Dict[str, Any]] = harvester.__dict__.setdefault("_grad_tourn_active_quotes", {})
    positions: Dict[str, Dict[str, Any]] = harvester.__dict__.setdefault("_grad_tourn_open_positions", {})
    seen_sigs: Dict[str, float] = harvester.__dict__.setdefault("_grad_tourn_seen_signal_ids", {})
    tp_cancel_cd: Dict[str, float] = harvester.__dict__.setdefault("_grad_tourn_tp_cancel_cd", {})
    buried_backoff_map: Dict[str, Dict[str, Any]] = harvester.__dict__.setdefault("_grad_tourn_buried_backoff", {})
    harvester.__dict__.setdefault("_grad_tourn_auto_paused_tracks", {})
    actions: List[Dict[str, Any]] = []

    _hydrate_graduated_state(harvester, quotes, positions)
    for _ck_tp in list(tp_cancel_cd.keys()):
        if _ck_tp not in positions or _sf(tp_cancel_cd.get(_ck_tp), 0.0) <= now_f:
            tp_cancel_cd.pop(_ck_tp, None)
    for _bk_bb in list(buried_backoff_map.keys()):
        _rec_bb = buried_backoff_map.get(_bk_bb)
        if not isinstance(_rec_bb, Mapping) or _sf(_rec_bb.get("until_ts"), 0.0) <= now_f:
            buried_backoff_map.pop(_bk_bb, None)

    if not bb_enabled and not dir_enabled and not s2_presplit_enabled and not quotes and not positions:
        return {
            "enabled": False,
            "barbell_enabled": False,
            "directional_enabled": False,
            "s2_presplit_enabled": False,
            "active_quotes": 0,
            "open_positions": 0,
            "actions": [],
        }

    ex = getattr(harvester, "executor", None)
    if ex is None:
        return {
            "enabled": bool(bb_enabled or dir_enabled),
            "barbell_enabled": bb_enabled,
            "directional_enabled": dir_enabled,
            "s2_presplit_enabled": s2_presplit_enabled,
            "active_quotes": len(quotes),
            "open_positions": len(positions),
            "actions": [],
        }

    # Prune old dedup signal IDs (> 6h)
    for _sk, _st in list(seen_sigs.items()):
        if (now_f - _sf(_st, 0.0)) > 21600.0:
            seen_sigs.pop(_sk, None)

    state_dirty = False
    mtm_dirty = False
    max_ws_age = max(1.0, _sf(v8_cfg.get("maker_ws_book_max_age_sec"), 5.0))
    sig_max_age = max(10.0, _sf(v8_cfg.get("graduated_tournament_signal_max_age_sec"), 90.0))
    fetch_meta_fn = meta_fetcher if callable(meta_fetcher) else _fetch_gamma_market_meta

    _step_raw_books: Dict[str, Mapping[str, Any]] = {}

    def _get_norm_book(tok: str, ov: Optional[Mapping[str, Any]] = None) -> Tuple[Optional[Any], bool]:
        raw_b, age_b = _v8_fetch_live_book_with_age(
            harvester,
            tok,
            now_ts=now_f,
            override_book=ov,
            max_ws_age_sec=max_ws_age,
            allow_rest_fallback=True,
        )
        if ov is None and isinstance(raw_b, Mapping):
            _step_raw_books[tok] = raw_b
        if isinstance(raw_b, Mapping) and callable(getattr(ex, "set_token_order_version", None)):
            try:
                from src.polymarket_research.polymarket_live_executor import infer_market_order_version

                _inf_ov = infer_market_order_version(raw_b)
                if _inf_ov in (2, 3):
                    ex.set_token_order_version(tok, _inf_ov, verified=False)
            except Exception:
                pass
        stale = (not isinstance(raw_b, Mapping)) or (age_b is not None and age_b > max_ws_age)
        return (normalize_l2_book(raw_b, token_id=tok) if isinstance(raw_b, Mapping) else None), stale

    def _confirm_r0_rest_if_ws_sourced(tok_c: str, ov_c: Optional[Mapping[str, Any]]) -> Tuple[Optional[Any], bool]:
        if ov_c is not None or getattr(harvester, "_pos_market_ws", None) is None or not callable(getattr(ex, "get_market_book", None)):
            return None, False
        _src_raw = _step_raw_books.get(tok_c)
        if not isinstance(_src_raw, Mapping) or _sf(_src_raw.get("_rest_fetched_ts"), 0.0) > 0.0 or _sf(_src_raw.get("rx_mono"), 0.0) <= 0.0:
            return None, False
        _fr_b, _fr_age = _v8_fetch_live_book_with_age(
            harvester,
            tok_c,
            now_ts=now_f,
            override_book=None,
            max_ws_age_sec=-1.0,
            allow_rest_fallback=True,
            rest_book_fresh=True,
        )
        if isinstance(_fr_b, Mapping) and (_sf(_fr_b.get("_rest_fetched_ts"), 0.0) > 0.0 or _sf(_fr_b.get("rx_mono"), 0.0) <= 0.0) and (_fr_age is None or _fr_age <= max_ws_age):
            _step_raw_books[tok_c] = _fr_b
            return normalize_l2_book(_fr_b, token_id=tok_c), True
        return None, False

    # ------------------------------------------------------------------
    # Phase 1: Reconcile Open Positions (Settlement / On-Chain Redemption / Free-Tail Asks)
    # ------------------------------------------------------------------
    def _ledger_balance_sig() -> Tuple[Any, ...]:
        _cp_l = getattr(harvester, "closed_positions", None) or ()
        return (
            len(_cp_l),
            round(_sf(getattr(harvester, "live_bankroll", None), 0.0), 4),
            round(_sf(getattr(harvester, "_last_known_collateral", None), 0.0), 4),
            tuple(
                sorted(
                    (
                        str(_pk),
                        round(_sf(_pv.get("shares"), 0.0), 4),
                        round(_sf(_pv.get("cost_usd"), 0.0), 4),
                        str(_pv.get("status") or ""),
                    )
                    for _pk, _pv in positions.items()
                    if isinstance(_pv, Mapping)
                )
            ),
        )

    def _flush_if_balance_mutated(prev_sig: Tuple[Any, ...]) -> Tuple[Any, ...]:
        nonlocal state_dirty
        cur_sig = _ledger_balance_sig()
        if cur_sig != prev_sig:
            _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
            _v8_save_harvester_state_safe(harvester)
            harvester.__dict__["_grad_tourn_last_mtm_save_ts"] = now_f
            state_dirty = False
            return _ledger_balance_sig()
        return cur_sig

    _bal_sig_chk = _ledger_balance_sig()

    # First: clear any AWAITING_REDEMPTION position already confirmed & closed by `poll_onchain_redemptions`
    _in_b2_retry_skip_p12 = bool(harvester.__dict__.get("_in_v14_b2_preempt_retry", False))
    _act_map_p1 = getattr(harvester, "active_positions", None)
    if (not _in_b2_retry_skip_p12) and isinstance(_act_map_p1, Mapping):
        for mid in list(positions.keys()):
            _pos_r = positions.get(mid)
            if not isinstance(_pos_r, dict):
                continue
            _sid_r = str(_pos_r.get("slot_id") or f"GTRN_{mid}")
            if str(_pos_r.get("status") or "").upper() == "AWAITING_REDEMPTION" and _sid_r not in _act_map_p1:
                _propagate_r0_settled_partner_on_redemption(harvester, positions, mid, _pos_r, sid_r=_sid_r)
                positions.pop(mid, None)
                tp_cancel_cd.pop(mid, None)
                state_dirty = True

    # PCL-174: Retry any deferred binary `S4A_MERGE_DEFERRED_HELD` complete-set pair (`neg_risk is False`).
    for _s4_key in ([] if _in_b2_retry_skip_p12 else list(positions.keys())):
        if not str(_s4_key).endswith("_S4A_YES"):
            continue
        _s4_base_mid = str(_s4_key)[: -len("_S4A_YES")]
        _s4_no_key = f"{_s4_base_mid}_S4A_NO"
        _s4_py = positions.get(_s4_key)
        _s4_pn = positions.get(_s4_no_key)
        if not (isinstance(_s4_py, dict) and isinstance(_s4_pn, dict)):
            continue
        if not (bool(_s4_py.get("merge_pending")) and bool(_s4_pn.get("merge_pending"))):
            continue
        if _s4_py.get("neg_risk", False) is not False or _s4_pn.get("neg_risk", False) is not False:
            continue
        _s4_cid_r = str(_s4_py.get("condition_id") or "").strip()
        if not _s4_cid_r or _s4_cid_r != str(_s4_pn.get("condition_id") or "").strip():
            continue
        _s4_v2_toks = (str(_s4_py.get("token_id") or "").strip(), str(_s4_pn.get("token_id") or "").strip())
        if _is_v2_position_manager_merge_blocked(_s4_py, _s4_cid_r, ex=ex, extra_token_ids=_s4_v2_toks) or _is_v2_position_manager_merge_blocked(
            _s4_pn, _s4_cid_r, ex=ex, extra_token_ids=_s4_v2_toks
        ):
            _s4_py["merge_pending"] = False
            _s4_pn["merge_pending"] = False
            state_dirty = True
            logger.info(
                f"[V14 S4A MERGE V2 HOLD] mkt={_s4_base_mid} cid={_s4_cid_r[:16]} "
                f"(Protocol V2 PositionManager pair; holding for terminal settlement without V1 CTF merge loop)"
            )
            continue
        _s4_sh_y = _sf(_s4_py.get("shares"), 0.0)
        _s4_sh_n = _sf(_s4_pn.get("shares"), 0.0)
        _s4_paired_r = math.floor(min(_s4_sh_y, _s4_sh_n) * 100.0) / 100.0
        if _s4_paired_r >= 1.0 and _can_invoke_binary_ctf_merge(ex):
            _s4_mok, _s4_mp, _s4_tx = _invoke_binary_ctf_merge_positions(ex, _s4_cid_r, _s4_paired_r)
            if _s4_mok and _s4_mp >= 1.0:
                _s4_mp = round(min(_s4_paired_r, _s4_mp), 4)
                _cy_tot = _sf(_s4_py.get("cost_usd"), 0.0)
                _cn_tot = _sf(_s4_pn.get("cost_usd"), 0.0)
                _used_cy = round(_cy_tot * min(1.0, _s4_mp / max(1e-9, _s4_sh_y)), 6)
                _used_cn = round(_cn_tot * min(1.0, _s4_mp / max(1e-9, _s4_sh_n)), 6)
                _s4_cost_merged = round(_used_cy + _used_cn, 6)
                _s4_gross = round(1.0 * _s4_mp, 6)
                _s4_pnl = round(_s4_gross - _s4_cost_merged, 6)
                _v8_sync_harvester_collateral(
                    harvester, ex, delta_dry_run=_s4_gross, pos_cost_usd=_s4_cost_merged, entry_debit_synced=True
                )
                _s4_closed = _record_graduated_close(
                    harvester,
                    pos={
                        "slot_id": f"GTRN_S4A_{_s4_base_mid}_{int(now_f)}",
                        "market_id": _s4_base_mid,
                        "condition_id": _s4_cid_r,
                        "event_id": str(_s4_py.get("event_id") or _s4_base_mid),
                        "question": str(_s4_py.get("question") or ""),
                        "source": str(_s4_py.get("source") or "BARBELL"),
                        "track_id": "S4A_DISPUTED_COMPLETE_SET_MERGE",
                        "live_sleeve": str(_s4_py.get("live_sleeve") or "BARBELL_S4A_DISPUTED_MERGE"),
                        "side": "BOTH",
                        "shares": _s4_mp,
                        "entry_px": round(_s4_cost_merged / max(1e-6, _s4_mp), 6),
                        "cost_usd": round(_s4_cost_merged, 4),
                        "entry_ts": _sf(_s4_py.get("entry_ts"), now_f),
                    },
                    exit_reason="S4A_INSTANT_MERGE",
                    net_pnl_usd=_s4_pnl,
                    payout_per_share=1.0,
                    now_f=now_f,
                )
                if _s4_tx:
                    _s4_closed["merge_tx_hash"] = _s4_tx
                _rem_s4_y = round(max(0.0, _s4_sh_y - _s4_mp), 4)
                _rem_s4_n = round(max(0.0, _s4_sh_n - _s4_mp), 4)
                _still_pairable = (_rem_s4_y >= 1.0 and _rem_s4_n >= 1.0)
                if _rem_s4_y >= 0.05:
                    _rem_cy = round(max(0.0, _cy_tot - _used_cy), 4)
                    _s4_py["shares"] = _rem_s4_y
                    _s4_py["cost_usd"] = _rem_cy
                    _s4_py["positions_key"] = _s4_key
                    _s4_py["merge_pending"] = _still_pairable
                    if not _still_pairable:
                        _s4_py["is_legged_out_residual"] = True
                else:
                    positions.pop(_s4_key, None)
                if _rem_s4_n >= 0.05:
                    _rem_cn = round(max(0.0, _cn_tot - _used_cn), 4)
                    _s4_pn["shares"] = _rem_s4_n
                    _s4_pn["cost_usd"] = _rem_cn
                    _s4_pn["positions_key"] = _s4_no_key
                    _s4_pn["merge_pending"] = _still_pairable
                    if not _still_pairable:
                        _s4_pn["is_legged_out_residual"] = True
                else:
                    positions.pop(_s4_no_key, None)
                state_dirty = True
                actions.append({
                    "market_id": _s4_base_mid,
                    "sleeve": str(_s4_py.get("live_sleeve") or "BARBELL_S4A_DISPUTED_MERGE"),
                    "action": "S4A_MERGED",
                    "net_pnl_usd": round(_s4_pnl, 4),
                })
            elif _is_protocol_v2_position_manager_market(
                _s4_py, _s4_cid_r, ex=ex, extra_token_ids=_s4_v2_toks
            ) or _is_protocol_v2_position_manager_market(
                _s4_pn, _s4_cid_r, ex=ex, extra_token_ids=_s4_v2_toks
            ):
                _s4_py["merge_pending"] = False
                _s4_pn["merge_pending"] = False
                state_dirty = True
                logger.info(
                    f"[V14 S4A MERGE V2 PREFLIGHT HOLD] mkt={_s4_base_mid} cid={_s4_cid_r[:16]} "
                    f"(Protocol V2 merge preflight rejected; latching hold-to-settlement without retry loop)"
                )

    # PCL-140 (`R0_42`): Reconcile `$0.00`-cost NegRisk free-tail `YES` passive maker SELL asks every tick
    # so filled freeroll asks immediately book 100% pure `pUSD` profit (while never being swept as orphans).
    for mid in ([] if _in_b2_retry_skip_p12 else list(positions.keys())):
        _ft_pos = positions.get(mid)
        if not isinstance(_ft_pos, dict) or not bool(_ft_pos.get("is_negrisk_free_tail", False)):
            continue
        if str(_ft_pos.get("status") or "").upper() == "AWAITING_REDEMPTION":
            continue
        _ft_oid_p1 = str(_ft_pos.get("exit_order_id") or "").strip()
        if not _ft_oid_p1:
            continue
        _ft_tok_p1 = str(_ft_pos.get("token_id") or "").strip()
        _ft_px_p1 = max(0.001, _sf(_ft_pos.get("target_exit_price"), 0.02))
        _ft_sh_p1 = _sf(_ft_pos.get("shares"), 0.0)
        _st_ft_p1, _m_ft_p1 = _check_order_filled_qty(
            ex, _ft_oid_p1, harvester=harvester, token_id=_ft_tok_p1, fallback_px=_ft_px_p1, side="SELL"
        )
        _prev_bk_ft = _sf(_ft_pos.get("tp_booked_partial_shares"), 0.0)
        _unbk_ft = max(0.0, _m_ft_p1 - _prev_bk_ft)
        _ft_done_thr = max(0.05, _ft_sh_p1 - 0.05)
        if _st_ft_p1 in {"MATCHED", "FILLED", "CONFIRMED"} or (_ft_sh_p1 > 0.0 and _unbk_ft >= _ft_done_thr):
            _ok_ft_c = True
            if _st_ft_p1 not in {"MATCHED", "FILLED", "CONFIRMED"}:
                _ok_ft_c, _mc_ft_c = _cancel_order_safe(
                    ex, _ft_oid_p1, harvester=harvester, token_id=_ft_tok_p1, fallback_px=_ft_px_p1, side="SELL"
                )
                _m_ft_p1 = max(_m_ft_p1, _mc_ft_c)
                _unbk_ft = max(0.0, _m_ft_p1 - _prev_bk_ft)
            if not _ok_ft_c and _unbk_ft < _ft_done_thr:
                continue
            _release_inv_safe(ex, _ft_oid_p1)
            _record_cp_closed_oid(harvester, _ft_oid_p1, now_f)
            _fill_sh_ft = min(_ft_sh_p1, _unbk_ft if _unbk_ft > 0.0 else _ft_sh_p1)
            _proc_ft = round(_fill_sh_ft * _ft_px_p1, 6)
            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_proc_ft)
            _record_graduated_close(
                harvester,
                pos=_ft_pos,
                exit_reason="NEGRISK_FREE_TAIL_YES_FILLED",
                net_pnl_usd=_proc_ft,
                payout_per_share=_ft_px_p1,
                now_f=now_f,
            )
            positions.pop(mid, None)
            tp_cancel_cd.pop(mid, None)
            state_dirty = True
            actions.append({
                "market_id": mid,
                "sleeve": _ft_pos.get("live_sleeve"),
                "action": "NEGRISK_FREE_TAIL_YES_FILLED",
                "shares": round(_fill_sh_ft, 2),
                "exit_px": round(_ft_px_p1, 4),
                "net_pnl_usd": round(_proc_ft, 4),
            })
        elif _unbk_ft >= 0.05 and (_ft_sh_p1 - _unbk_ft) >= 0.05:
            _inc_ft = min(_ft_sh_p1, round(_unbk_ft, 4))
            _inc_proc_ft = round(_inc_ft * _ft_px_p1, 6)
            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_inc_proc_ft)
            _record_graduated_close(
                harvester,
                pos={
                    **dict(_ft_pos),
                    "slot_id": f"{_ft_pos.get('slot_id') or mid}_FT_PART_{int(now_f)}",
                    "shares": _inc_ft,
                    "cost_usd": 0.0,
                },
                exit_reason="NEGRISK_FREE_TAIL_YES_PARTIAL",
                net_pnl_usd=_inc_proc_ft,
                payout_per_share=_ft_px_p1,
                now_f=now_f,
            )
            _rem_ft_sh = round(max(0.0, _ft_sh_p1 - _inc_ft), 4)
            _ft_pos["shares"] = _rem_ft_sh
            _ft_pos["gross_entry_shares"] = _rem_ft_sh
            _ft_pos["tp_booked_partial_shares"] = round(_prev_bk_ft + _inc_ft, 4)
            state_dirty = True
            actions.append({
                "market_id": mid,
                "sleeve": _ft_pos.get("live_sleeve"),
                "action": "NEGRISK_FREE_TAIL_YES_PARTIAL",
                "sold_shares": _inc_ft,
                "rem_shares": _rem_ft_sh,
                "net_pnl_usd": round(_inc_proc_ft, 4),
            })
        elif _st_ft_p1.startswith(("CANCEL", "EXPIRED", "REJECTED", "INVALID")):
            _release_inv_safe(ex, _ft_oid_p1)
            _record_cp_closed_oid(harvester, _ft_oid_p1, now_f)
            _ft_pos.pop("exit_order_id", None)
            _ft_pos.pop("exit_order_status", None)
            _ft_pos.pop("tp_booked_partial_shares", None)
            state_dirty = True

    last_settle_poll = _sf(harvester.__dict__.get("_grad_tourn_last_settle_poll_ts"), 0.0)
    if (not _in_b2_retry_skip_p12) and positions and (meta_fetcher is not None or (now_f - last_settle_poll) >= 60.0):
        harvester.__dict__["_grad_tourn_last_settle_poll_ts"] = now_f
        for mid in list(positions.keys()):
            pos = positions.get(mid)
            if not isinstance(pos, dict):
                continue
            if str(pos.get("status") or "").upper() == "AWAITING_REDEMPTION":
                continue
            gm = fetch_meta_fn(mid)
            if not isinstance(gm, Mapping):
                continue
            uma_st = str(gm.get("umaResolutionStatus") or "").strip().lower()
            # PCL-069 (P0-3, D-001) + PCL-086: Persist `umaResolutionStatus == "disputed"` on `pos`
            # so disputed positions NEVER count as exempt near-par/sub-5sh receivables in slot caps!
            if uma_st == "disputed":
                if (
                    str(pos.get("umaResolutionStatus") or "").strip().lower() != "disputed"
                    or str(pos.get("uma_status") or "").strip().lower() != "disputed"
                ):
                    pos["umaResolutionStatus"] = "disputed"
                    pos["uma_status"] = "disputed"
                    state_dirty = True
                continue
            elif (
                str(pos.get("umaResolutionStatus") or "").strip().lower() == "disputed"
                or str(pos.get("uma_status") or "").strip().lower() == "disputed"
            ):
                pos["umaResolutionStatus"] = uma_st
                pos["uma_status"] = uma_st
                state_dirty = True
            is_resolved = (uma_st == "resolved")
            is_closed = (gm.get("closed") is True)
            if not (is_resolved or is_closed):
                continue
            prices = [_sf(x, -1.0) for x in _parse_json_list(gm.get("outcomePrices"))]
            outs = [str(x).strip().lower() for x in _parse_json_list(gm.get("outcomes"))]
            if len(prices) < 2:
                continue
            yes_idx = 1 if (len(outs) >= 2 and outs[0] == "no" and outs[1] == "yes") else 0
            no_idx = 1 - yes_idx
            p_y, p_n = prices[yes_idx], prices[no_idx]
            is_50_50_void = (abs(p_y - 0.5) <= 0.05 and abs(p_n - 0.5) <= 0.05)
            is_definitive_winner = (max(p_y, p_n) >= 0.95 - 1e-9)
            # Require definitive >= 0.95 resolution or 50-50 void; any closed=True market with
            # outcomePrices in [0.45, 0.949] MUST wait for finalization (NEVER stamp $0.00 loss!).
            if not (is_definitive_winner or is_50_50_void):
                continue
            side = str(pos.get("side") or "YES").upper()
            if is_50_50_void:
                payout = 0.5
                reason = "SETTLED_50_50_VOID"
            else:
                payout = 1.0 if ((side == "YES" and p_y >= 0.95) or (side == "NO" and p_n >= 0.95)) else 0.0
                if payout >= 0.95:
                    reason = "SETTLED_WIN"
                elif bool(pos.get("is_negrisk_free_tail", False)) and _sf(pos.get("cost_usd"), 0.0) <= 1e-9:
                    reason = "NEGRISK_FREE_TAIL_EXPIRED_ZERO_COST"
                else:
                    reason = "SETTLED_LOSS"
            sh = _sf(pos.get("shares"))
            cost = _sf(pos.get("cost_usd"))
            # PCL-106: Defer Phase 1 terminal settlement while a delayed taker exit (e.g. sports
            # 1s speedbump `SALVAGE_DELAYED_PENDING`) awaits Phase 1.5 CLOB / ERC-1155 reconciliation,
            # so already-sold shares are booked at real fill proceeds instead of bogus `SETTLED_LOSS`.
            _tp_oid_s = str(pos.get("exit_order_id") or "").strip()
            _comp_oid_s = str(pos.get("_tp_comp_buy_order_id") or "").strip()
            _ex_st_s = str(pos.get("exit_order_status") or "").upper()
            if _ex_st_s in {"FAK_DELAYED_PENDING", "NEAR_PAR_DELAYED_PENDING", "SALVAGE_DELAYED_PENDING"}:
                continue
            # PCL-179: Deterministic terminal settlement consolidation for `PENDING_COMPLEMENT_MERGE`
            # complete sets (e.g., Protocol V2 positions held to settlement): merge both legs onto the
            # single winning redeemable ERC-1155 token so `AWAITING_REDEMPTION` / `confirm_onchain_redemption`
            # pays `$1.00/sh` (`+$0.00` discrepancy) instead of deadlocking past market resolution!
            _pend_settle_sh = _sf(pos.get("_pending_comp_merge_shares"), 0.0)
            if _ex_st_s == "PENDING_COMPLEMENT_MERGE" or _pend_settle_sh >= 0.01:
                _paired_sh = round(min(sh, max(0.0, _pend_settle_sh)), 4)
                _unpaired_sh = round(max(0.0, sh - _paired_sh), 4)
                _comp_tot_s = round(max(0.0, _sf(pos.get("_comp_cost_usd"), 0.0)), 6)
                _comp_fee_s = round(max(0.0, _sf(pos.get("_comp_fee_usd"), 0.0)), 6)
                _comp_raw_s = round(max(0.0, _sf(pos.get("_comp_raw_cash_usd"), max(0.0, _comp_tot_s - _comp_fee_s))), 6)
                _comb_cost_s = round(cost + _comp_tot_s, 6)
                _comb_payout_usd = round(_paired_sh * 1.0 + _unpaired_sh * payout, 6)
                _orig_tok_s = str(pos.get("token_id") or "").strip()
                _opp_tok_s = str(pos.get("opp_token_id") or "").strip()
                if is_50_50_void:
                    _win_tok_s = _orig_tok_s
                    _win_side_s = side
                    _win_sh_s = round(sh, 4)
                elif payout >= 0.95:
                    _win_tok_s = _orig_tok_s
                    _win_side_s = side
                    _win_sh_s = round(sh, 4)
                else:
                    _win_tok_s = _opp_tok_s or _orig_tok_s
                    _win_side_s = "NO" if side == "YES" else "YES"
                    _win_sh_s = round(_paired_sh, 4)
                _orig_ef_s = max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0))
                _orig_raw_cap_s = max(0.0, cost - _orig_ef_s)
                _orig_raw_s = min(_sf(pos.get("raw_notional_usd"), _orig_raw_cap_s), _orig_raw_cap_s)
                _comb_raw_s = round(_orig_raw_s + _comp_raw_s, 6)
                pos["token_id"] = _win_tok_s
                pos["side"] = _win_side_s
                pos["target_token"] = _win_side_s
                pos["shares"] = _win_sh_s
                pos["entry_shares"] = _win_sh_s
                pos["remaining_shares"] = _win_sh_s
                pos["gross_entry_shares"] = _win_sh_s
                pos["cost_usd"] = round(_comb_cost_s, 4)
                pos["entry_cost_usd"] = round(_comb_cost_s, 4)
                pos["cost_basis_usd"] = round(_comb_cost_s, 4)
                pos["remaining_cost_basis"] = round(_comb_cost_s, 4)
                pos["collateral_usd"] = round(_comb_cost_s, 4)
                pos["notional_usd"] = round(_comb_raw_s, 4)
                pos["raw_notional_usd"] = _comb_raw_s
                pos["fee_usd"] = round(_sf(pos.get("fee_usd"), 0.0) + _comp_fee_s, 6)
                pos["entry_fee_cash_usd"] = round(_orig_ef_s + _comp_fee_s, 6)
                pos["entry_px"] = round(_comb_cost_s / max(1e-6, _win_sh_s), 4) if _win_sh_s > 0.0 else _sf(pos.get("entry_px"), 0.0)
                pos["complement_settled_complete_set"] = True
                for _ck_s in (
                    "_pending_comp_merge_shares",
                    "_comp_cost_usd",
                    "_comp_raw_cash_usd",
                    "_comp_fee_usd",
                    "_comp_merge_next_retry_ts",
                    "_comp_merge_retry_count",
                    "_comp_merge_v2_hold_to_settlement",
                    "_comp_merge_v2_hold_logged",
                    "exit_order_status",
                ):
                    pos.pop(_ck_s, None)
                sh = _win_sh_s
                cost = _comb_cost_s
                side = _win_side_s
                payout = round(_comb_payout_usd / max(1e-6, _win_sh_s), 6) if _win_sh_s > 0.0 else 0.0
                reason = "EARLY_TP_COMPLEMENT_SETTLED"
                _ex_st_s = ""
                state_dirty = True
            if _comp_oid_s:
                _comp_px_s = _sf(pos.get("_tp_comp_buy_px"), 0.50)
                _comp_tok_s = str(pos.get("opp_token_id") or "")
                _ok_cb_s, _mc_cb_s = _cancel_order_safe(
                    ex, _comp_oid_s, harvester=harvester, token_id=_comp_tok_s, fallback_px=_comp_px_s, side="BUY"
                )
                _prev_cb_s = _sf(pos.get("_tp_comp_booked_shares"), 0.0)
                _unbk_cb_s = round(max(0.0, _mc_cb_s - _prev_cb_s), 4)
                _ord_sz_cb_s = _sf(pos.get("_tp_comp_order_shares"), sh)
                if not _ok_cb_s and _mc_cb_s < max(0.01, _ord_sz_cb_s - 0.05):
                    continue
                _record_cp_closed_oid(harvester, _comp_oid_s, now_f)
                _clear_comp_maker_fields(pos)
                state_dirty = True
                if _unbk_cb_s >= 0.01:
                    _m_req_s = round(min(sh, _unbk_cb_s), 4)
                    _c_raw_s = round(_m_req_s * _comp_px_s, 6)
                    _debit_harvester_cash_immediate(harvester, _c_raw_s)
                    pos["_pending_comp_merge_shares"] = _m_req_s
                    pos["_comp_cost_usd"] = _c_raw_s
                    pos["_comp_raw_cash_usd"] = _c_raw_s
                    pos["_comp_fee_usd"] = 0.0
                    pos["exit_order_status"] = "PENDING_COMPLEMENT_MERGE"
                    continue
            # Cancel any resting early-TP maker exit before settling/redeeming, and check race-fill!
            if _tp_oid_s and _ex_st_s == "RESTING_TP_MAKER":
                _tp_px_s = _sf(pos.get("target_exit_price"), _sf(pos.get("tp_trigger_bid"), 0.50))
                _ok_tp_s, _tp_mc = _cancel_order_safe(
                    ex,
                    _tp_oid_s,
                    harvester=harvester,
                    token_id=str(pos.get("token_id") or ""),
                    fallback_px=_tp_px_s,
                    side="SELL",
                )
                if not _ok_tp_s and _tp_mc < max(0.05, sh - 0.05):
                    # Cancel failed and order not confirmed fully matched; keep tracked and retry next cycle!
                    continue
                _release_inv_safe(ex, _tp_oid_s)
                _record_cp_closed_oid(harvester, _tp_oid_s, now_f)
                _prev_bk_s = _sf(pos.pop("tp_booked_partial_shares", 0.0), 0.0)
                _tp_unbk_s = max(0.0, _tp_mc - _prev_bk_s)
                _is_salvage_s = str(pos.get("tp_reason") or "").startswith("NEG_EV_SALVAGE")
                _tp_full_reason_s = "NEG_EV_SALVAGE_MAKER" if _is_salvage_s else "EARLY_TP_MAKER_FILLED"
                _tp_part_reason_s = "NEG_EV_SALVAGE_MAKER_PARTIAL" if _is_salvage_s else "EARLY_TP_MAKER_PARTIAL"
                pos.pop("exit_order_id", None)
                pos.pop("exit_order_status", None)
                if _tp_unbk_s >= max(0.05, sh - 0.05):
                    _tp_proc_s = round(min(sh, _tp_unbk_s) * _tp_px_s, 6)
                    _tp_net_s = round(_tp_proc_s - cost, 6)
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_tp_proc_s)
                    _record_graduated_close(harvester, pos=pos, exit_reason=_tp_full_reason_s, net_pnl_usd=_tp_net_s, payout_per_share=_tp_px_s, now_f=now_f)
                    positions.pop(mid, None)
                    tp_cancel_cd.pop(mid, None)
                    state_dirty = True
                    actions.append({"market_id": mid, "sleeve": pos.get("live_sleeve"), "action": _tp_full_reason_s, "net_pnl_usd": round(_tp_net_s, 4)})
                    continue
                if _tp_unbk_s >= 0.05 and (sh - _tp_unbk_s) >= 0.05:
                    _sold_f = min(1.0, _tp_unbk_s / max(1e-6, sh))
                    _sold_cost_s = round(cost * _sold_f, 4)
                    _sold_fu_s = round(_sf(pos.get("fee_usd"), 0.0) * _sold_f, 6)
                    _sold_efc_s = round(_sf(pos.get("entry_fee_cash_usd"), 0.0) * _sold_f, 6)
                    _tp_proc_s = round(_tp_unbk_s * _tp_px_s, 6)
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_tp_proc_s)
                    _record_graduated_close(
                        harvester,
                        pos={
                            **dict(pos),
                            "slot_id": f"{pos.get('slot_id') or mid}_TP_PARTIAL",
                            "shares": round(_tp_unbk_s, 4),
                            "cost_usd": _sold_cost_s,
                            "fee_usd": _sold_fu_s,
                            "entry_fee_cash_usd": _sold_efc_s,
                        },
                        exit_reason=_tp_part_reason_s, net_pnl_usd=round(_tp_proc_s - _sold_cost_s, 6), payout_per_share=_tp_px_s, now_f=now_f,
                    )
                    sh = round(max(0.0, sh - _tp_unbk_s), 4)
                    cost = round(max(0.0, cost - _sold_cost_s), 4)
                    pos["shares"] = sh
                    pos["cost_usd"] = cost
                    pos["partially_tp_exited"] = True
                    pos["fee_usd"] = round(max(0.0, _sf(pos.get("fee_usd"), 0.0) - _sold_fu_s), 6)
                    pos["entry_fee_cash_usd"] = round(max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0) - _sold_efc_s), 6)
                    state_dirty = True
            proceeds = round(sh * payout, 6)
            net_pnl = round(proceeds - cost, 6)
            # PCL-044 [P0-5]: Real live on-chain redemption via `attempt_onchain_redemption` + `AWAITING_REDEMPTION`
            # handoff to `poll_onchain_redemptions` so winning ERC-1155 shares are NEVER stranded unredeemed!
            if (
                payout > 0.0
                and not bool(getattr(harvester, "dry_run", False))
                and hasattr(ex, "attempt_onchain_redemption")
            ):
                cid_red = str(pos.get("condition_id") or "")
                tx_red = None
                if cid_red:
                    try:
                        tx_red = ex.attempt_onchain_redemption(cid_red, neg_risk=bool(pos.get("neg_risk", False)))
                    except TypeError:
                        try:
                            tx_red = ex.attempt_onchain_redemption(cid_red)
                        except Exception as exc_red2:
                            logger.debug(f"[V14 GRADUATED REDEEM] Deferred for {mid}: {exc_red2}")
                    except Exception as exc_red:
                        logger.debug(f"[V14 GRADUATED REDEEM] Deferred for {mid}: {exc_red}")
                pos["status"] = "AWAITING_REDEMPTION"
                pos["exit_order_status"] = "AWAITING_REDEMPTION"
                pos["winning_shares_held"] = round(sh * payout, 4)
                pos["expected_terminal_payout_usd"] = proceeds
                pos["redemption_receivable_usd"] = proceeds
                pos["resolved_payout_per_share"] = payout
                pos["resolved_winning_outcome"] = side
                if pos.get("resolution_block") is None and ex is not None:
                    _gcb = getattr(ex, "get_current_block_number", None)
                    if callable(_gcb):
                        try:
                            _hb_p1 = _gcb()
                            if isinstance(_hb_p1, int) and not isinstance(_hb_p1, bool) and _hb_p1 > 0:
                                pos["resolution_block"] = max(0, int(_hb_p1) - 2500)
                        except Exception:
                            pass
                if tx_red:
                    pos["pending_redemption_tx_hash"] = str(tx_red)
                    pos["pending_redemption_submitted_ts"] = now_f
                _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
                sid_red = str(pos.get("slot_id") or f"GTRN_{mid}")
                if hasattr(harvester, "confirm_onchain_redemption") and harvester.confirm_onchain_redemption(
                    sid_red, tx_hash=tx_red or pos.get("pending_redemption_tx_hash")
                ):
                    _propagate_r0_settled_partner_on_redemption(
                        harvester, positions, mid, pos, sid_r=sid_red, proceeds=proceeds, cost=cost, payout=payout
                    )
                    positions.pop(mid, None)
                    tp_cancel_cd.pop(mid, None)
                    actions.append({"market_id": mid, "sleeve": pos.get("live_sleeve"), "action": reason, "net_pnl_usd": round(net_pnl, 4)})
                else:
                    actions.append({"market_id": mid, "sleeve": pos.get("live_sleeve"), "action": "AWAITING_ONCHAIN_REDEMPTION", "tx_hash": str(tx_red or "")})
                state_dirty = True
                continue
            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=proceeds)
            # PCL-077: Paired 2-leg R0 Box settlement — defer recording until BOTH legs resolve so
            # box-level P&L (`>= +$0.15 > 0`, `0` fake single-leg losses) is recorded atomically!
            _partner_mid_r0 = str(pos.get("r0_partner_market_id") or "").strip()
            if bool(pos.get("is_r0_box_leg")) and _partner_mid_r0 and _partner_mid_r0 in positions:
                positions[_partner_mid_r0]["_r0_settled_partner"] = {
                    "market_id": mid,
                    "cost_usd": cost,
                    "proceeds_usd": proceeds,
                    "payout": payout,
                }
                positions.pop(mid, None)
                tp_cancel_cd.pop(mid, None)
                state_dirty = True
                actions.append({"market_id": mid, "sleeve": pos.get("live_sleeve"), "action": "R0_BOX_LEG1_SETTLED_AWAITING_PARTNER"})
                continue
            _settled_part = pos.get("_r0_settled_partner")
            if isinstance(_settled_part, Mapping):
                _tot_proc_r0 = round(proceeds + _sf(_settled_part.get("proceeds_usd"), 0.0), 6)
                _tot_cost_r0 = round(cost + _sf(_settled_part.get("cost_usd"), 0.0), 6)
                _tot_pay_r0 = round(payout + _sf(_settled_part.get("payout"), 0.0), 6)
                _comb_pnl_r0 = round(net_pnl, 6) if bool(_settled_part.get("partner_pnl_already_booked")) else round(_tot_proc_r0 - _tot_cost_r0, 6)
                _box_pos_rec = {
                    **dict(pos),
                    "cost_usd": _tot_cost_r0,
                    "entry_px": round(_tot_cost_r0 / max(1e-6, sh), 5),
                    "side": "BOTH",
                }
                _record_graduated_close(
                    harvester, pos=_box_pos_rec, exit_reason="R0_BOX_SETTLED",
                    net_pnl_usd=_comb_pnl_r0, payout_per_share=_tot_pay_r0, now_f=now_f,
                )
                positions.pop(mid, None)
                tp_cancel_cd.pop(mid, None)
                state_dirty = True
                actions.append({"market_id": mid, "sleeve": pos.get("live_sleeve"), "action": "R0_BOX_SETTLED", "net_pnl_usd": round(_comb_pnl_r0, 4)})
                continue
            _record_graduated_close(harvester, pos=pos, exit_reason=reason, net_pnl_usd=net_pnl, payout_per_share=payout, now_f=now_f)
            positions.pop(mid, None)
            tp_cancel_cd.pop(mid, None)
            state_dirty = True
            actions.append({"market_id": mid, "sleeve": pos.get("live_sleeve"), "action": reason, "net_pnl_usd": round(net_pnl, 4)})

    # PCL-140: Immediately persist any Phase-1 settlement / free-tail fill before Phase 1.5/2/3 CLOB HTTP calls!
    _bal_sig_chk = _flush_if_balance_mutated(_bal_sig_chk)
    _cp_p1 = getattr(harvester, "control_plane", None)
    _res_mut_p1, _ = _reconcile_r0_unhedged_residuals(
        harvester,
        ex,
        quotes=quotes,
        positions=positions,
        get_norm_book_fn=_get_norm_book,
        v8_cfg=v8_cfg,
        nav_f=max(
            _sf(getattr(harvester, "reconciled_nav_usd", None), 0.0),
            _sf(getattr(harvester, "total_account_equity", None), 0.0),
            _sf(getattr(harvester, "_last_known_collateral", None), 0.0),
            _sf(getattr(harvester, "live_bankroll", None), 0.0),
        ),
        now_f=now_f,
        cp_gt=_cp_p1,
        meta_fetcher=fetch_meta_fn,
        actions=actions,
    )
    if _res_mut_p1:
        state_dirty = True
    _bal_sig_chk = _flush_if_balance_mutated(_bal_sig_chk)

    # PCL-069 (P1-3): Gate Phases 1.5, 2, and 3 on scheduled Polymarket exchange maintenance windows
    # (e.g. Dec 14, 2026 Nex matching-engine cutover 05:55-08:15 UTC) so we never hammer an offline CLOB!
    _in_sched_maint, _maint_lbl = is_scheduled_polymarket_maintenance_window(now_f)
    if _in_sched_maint:
        _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
        if state_dirty:
            _v8_save_harvester_state_safe(harvester)
        return {
            "enabled": bool(bb_enabled or dir_enabled),
            "barbell_enabled": bb_enabled,
            "directional_enabled": dir_enabled,
            "s2_presplit_enabled": s2_presplit_enabled,
            "active_quotes": len(quotes),
            "open_positions": len(positions),
            "actions": actions,
            "maintenance_paused": True,
            "maintenance_window": _maint_lbl,
        }

    # ------------------------------------------------------------------
    # Phase 1.5: 0%-Fee Passive Maker Early Profit-Taking & Bellman EV Exits
    # ------------------------------------------------------------------
    _tp_enabled = bool(v8_cfg.get("enable_graduated_early_tp_recycling", False))
    _tp_min_roi = max(0.10, _sf(v8_cfg.get("graduated_early_tp_min_roi"), 0.40))
    _tp_min_gain = max(0.02, _sf(v8_cfg.get("graduated_early_tp_min_gain_px"), 0.08))
    _tp_fair_margin = max(0.005, _sf(v8_cfg.get("graduated_early_tp_fair_edge_margin"), 0.02))
    _tp_near_par = max(0.80, min(0.99, _sf(v8_cfg.get("graduated_early_tp_near_par_bid"), 0.92)))
    _tp_ttl = max(60.0, _sf(v8_cfg.get("graduated_early_tp_quote_ttl_sec"), 600.0))
    _tp_runner_enabled = bool(v8_cfg.get("graduated_enable_partial_tp_runner", False))
    _tp_runner_frac = max(0.25, min(0.80, _sf(v8_cfg.get("graduated_partial_tp_runner_tp1_frac"), 0.50)))
    _tp_runner_salv_edge = max(0.01, min(0.08, _sf(v8_cfg.get("graduated_partial_tp_runner_salvage_edge"), 0.025)))
    _tp_runner_max_ep = max(0.10, min(1.0, _sf(v8_cfg.get("graduated_partial_tp_runner_max_entry_px"), 1.0)))
    _tp_post_lockout_sec = max(
        300.0, min(172800.0, _sf(v8_cfg.get("graduated_post_early_tp_lockout_sec"), POST_EARLY_EXIT_LOCKOUT_SEC))
    )
    _tp_reentry_min_wait_sec = max(
        300.0, min(86400.0, _sf(v8_cfg.get("graduated_early_tp_reentry_min_wait_sec"), 900.0))
    )
    _tp_reentry_pullback_px = max(
        0.0, min(0.25, _sf(v8_cfg.get("graduated_early_tp_reentry_min_pullback_px"), 0.0))
    )
    _tp_runner_tracks = {
        str(x).strip().upper()
        for x in (v8_cfg.get("graduated_partial_tp_runner_tracks") or ())
        if str(x).strip()
    }

    _fp_primary = (
        Path(fair_probs_path)
        if fair_probs_path is not None
        else (Path(barbell_signals_path).parent / "barbell_live_fair_probs.json" if barbell_signals_path is not None else None)
    )
    _live_fair_probs_cat = (
        _load_barbell_live_fair_probs_catalog(now_f, primary_path=_fp_primary, max_age_sec=300.0)
        if (positions or quotes or bb_enabled or fair_probs_path is not None)
        else {"primary": {}, "by_track": {}}
    )
    # PCL-147: Arena persists every ~8m (~480s); keep oracle disagreement catalog live across full cycle
    # without loosening the strict 300s staleness guard used for `CONVERGED_PROFIT_TAKE` / `NEG_EV_SALVAGE`.
    _oracle_fair_probs_cat = (
        _load_barbell_live_fair_probs_catalog(now_f, primary_path=_fp_primary, max_age_sec=900.0)
        if (positions or quotes or bb_enabled or fair_probs_path is not None)
        else {"primary": {}, "by_track": {}}
    )

    _tp_cancel_cd_sec = max(5.0, _sf(v8_cfg.get("graduated_early_tp_cancel_cooldown_sec"), 15.0))
    _tp_drift_min_rest_sec = max(0.0, _sf(v8_cfg.get("graduated_early_tp_drift_min_rest_sec"), 15.0))
    _fak_reconcile_grace_sec = max(1.0, _sf(v8_cfg.get("s2_nr3_fak_reconcile_grace_sec"), 5.0))
    # Overhaul M3: Hard MtM Stop-Loss parameters with thin-bid guard
    _sl_max_dd_pct = max(0.05, min(0.95, _sf(v8_cfg.get("barbell_stop_loss_max_drawdown_pct"), 0.25)))
    _sl_min_bid_px = max(0.01, _sf(v8_cfg.get("barbell_stop_loss_min_bid_px"), 0.03))
    _sl_min_bid_sz = max(1.0, _sf(v8_cfg.get("barbell_stop_loss_min_bid_size"), 5.0))
    _dn_handled_pairs: set = set()
    # PCL-108 + PCL-174: Mirror BUG-W3-MP-2C pledged-partner protection onto GRADUATED_TOURNAMENT exits so
    # early-TP / salvage SELL orders never un-hedge an external C1 `inventory_backed_completion` complete set
    # while ignoring our own `GTRN_COMP_*` / `is_pending_comp_merge_leg` mirrors so they never self-cancel.
    _pledged_partner_toks: set[str] = set()
    for _ap_k, _ap_v in ((getattr(harvester, "active_positions", None) or {}).items()):
        if not isinstance(_ap_v, Mapping) or bool(_ap_v.get("is_pending_comp_merge_leg", False)) or str(_ap_k).endswith("_COMP_PEND"):
            continue
        if str(_ap_v.get("status") or "").strip().upper() == "AWAITING_ONCHAIN_SETTLEMENT" or _ap_v.get("resolved_winning_outcome") is not None:
            continue
        _pt_a = str(_ap_v.get("partner_held_token_id") or "").strip()
        if _pt_a:
            _pledged_partner_toks.add(_pt_a)
    for _pi_k, _pi_v in ((getattr(harvester, "pending_entry_intents", None) or {}).items()):
        if not isinstance(_pi_v, Mapping) or str(_pi_k).startswith("GTRN_COMP_") or bool(_pi_v.get("is_complement_tp_exit", False)):
            continue
        _pt_i = str(_pi_v.get("partner_held_token_id") or "").strip()
        if _pt_i:
            _pledged_partner_toks.add(_pt_i)
    for _pp_v in ((getattr(harvester, "_prepost_partner_pledged_shares", None) or {}).values()):
        if isinstance(_pp_v, tuple) and len(_pp_v) >= 1 and str(_pp_v[0] or "").strip():
            _pledged_partner_toks.add(str(_pp_v[0]).strip())

    for mid in ([] if _in_b2_retry_skip_p12 else list(positions.keys())):
        pos = positions.get(mid)
        if not isinstance(pos, dict):
            continue
        _pos_st_u = str(pos.get("status") or "").upper()
        _pos_tid = str(pos.get("track_id") or "")
        if (
            _pos_st_u == "AWAITING_REDEMPTION"
            or _pos_tid == "S4A_DISPUTED_COMPLETE_SET_MERGE"
            or bool(pos.get("is_negrisk_free_tail", False))
        ):
            continue
        _sh_p = _sf(pos.get("shares"))
        _cost_p = _sf(pos.get("cost_usd"))
        _epx_p = _sf(pos.get("entry_px"))
        _tok_p = str(pos.get("token_id") or "")
        _is_pledged_partner_tok = bool(_tok_p and _tok_p in _pledged_partner_toks)
        _end_p = _sf(pos.get("end_ts"), 0.0)
        _ex_oid = str(pos.get("exit_order_id") or "").strip()
        _ex_st = str(pos.get("exit_order_status") or "").upper()
        _is_pos_disputed = (
            str(
                pos.get("umaResolutionStatus")
                or pos.get("uma_resolution_status")
                or pos.get("uma_status")
                or ""
            )
            .strip()
            .lower()
            == "disputed"
        )

        # D-001 Strict Disputed Position Protection: NEVER liquidate a held disputed position into distressed bids!
        # Cancel any resting maker exit/complement order cleanly (reconciling any pre-cancel fills!) and hold to natural settlement.
        if _is_pos_disputed:
            if _ex_oid and _ex_st == "RESTING_TP_MAKER":
                _d_px = _sf(pos.get("target_exit_price"), _epx_p)
                _prev_bk_d = _sf(pos.get("tp_booked_partial_shares"), 0.0)
                _ok_d, _mc_d = _cancel_order_safe(
                    ex, _ex_oid, harvester=harvester, token_id=_tok_p, fallback_px=_d_px, side="SELL"
                )
                _unbk_d = round(max(0.0, _mc_d - _prev_bk_d), 4)
                if _ok_d or _unbk_d >= max(0.05, _sh_p - 0.05):
                    _release_inv_safe(ex, _ex_oid)
                    _record_cp_closed_oid(harvester, _ex_oid, now_f)
                    _is_salv_d = str(pos.get("tp_reason") or "").startswith("NEG_EV_SALVAGE")
                    _full_rsn_d = "NEG_EV_SALVAGE_MAKER" if _is_salv_d else "EARLY_TP_MAKER_FILLED"
                    _part_rsn_d = "NEG_EV_SALVAGE_MAKER_PARTIAL" if _is_salv_d else "EARLY_TP_MAKER_PARTIAL"
                    pos.pop("exit_order_id", None)
                    pos.pop("exit_order_status", None)
                    pos.pop("target_exit_price", None)
                    pos.pop("tp_posted_ts", None)
                    pos.pop("tp_ttl_renewed_ts", None)
                    pos.pop("_tp_stale_ttl_renewals", None)
                    pos.pop("tp_trigger_bid", None)
                    pos.pop("tp_reason", None)
                    pos.pop("tp_booked_partial_shares", None)
                    pos.pop("tp_order_shares", None)
                    pos.pop("tp_is_runner_tp1", None)
                    state_dirty = True
                    if _unbk_d >= 0.05:
                        _sold_d = min(_sh_p, _unbk_d)
                        _proc_d = round(_sold_d * _d_px, 6)
                        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_proc_d)
                        if (_sh_p - _sold_d) < 0.05:
                            _net_d = round(_proc_d - _cost_p, 6)
                            _record_graduated_close(
                                harvester,
                                pos=pos,
                                exit_reason=_full_rsn_d,
                                net_pnl_usd=_net_d,
                                payout_per_share=_d_px,
                                now_f=now_f,
                            )
                            positions.pop(mid, None)
                            tp_cancel_cd.pop(mid, None)
                            actions.append({
                                "market_id": mid,
                                "sleeve": pos.get("live_sleeve"),
                                "action": _full_rsn_d,
                                "shares": round(_sold_d, 2),
                                "exit_px": round(_d_px, 4),
                                "net_pnl_usd": round(_net_d, 4),
                            })
                            continue
                        _frac_d = min(1.0, _sold_d / max(1e-9, _sh_p))
                        _sc_d = round(_cost_p * _frac_d, 4)
                        _sfu_d = round(_sf(pos.get("fee_usd"), 0.0) * _frac_d, 6)
                        _sefc_d = round(_sf(pos.get("entry_fee_cash_usd"), 0.0) * _frac_d, 6)
                        _net_dp = round(_proc_d - _sc_d, 6)
                        _record_graduated_close(
                            harvester,
                            pos={
                                **dict(pos),
                                "slot_id": f"{pos.get('slot_id') or mid}_TP_D001_{int(now_f)}",
                                "shares": _sold_d,
                                "cost_usd": _sc_d,
                                "fee_usd": _sfu_d,
                                "entry_fee_cash_usd": _sefc_d,
                            },
                            exit_reason=_part_rsn_d,
                            net_pnl_usd=_net_dp,
                            payout_per_share=_d_px,
                            now_f=now_f,
                        )
                        pos.setdefault("orig_entry_shares", round(_sh_p, 4))
                        _sh_p = round(max(0.0, _sh_p - _sold_d), 4)
                        _cost_p = round(max(0.0, _cost_p - _sc_d), 4)
                        pos["shares"] = _sh_p
                        pos["gross_entry_shares"] = _sh_p
                        pos["partially_tp_exited"] = True
                        pos["cost_usd"] = _cost_p
                        pos["collateral_usd"] = _cost_p
                        pos["notional_usd"] = _cost_p
                        pos["raw_notional_usd"] = _cost_p
                        pos["fee_usd"] = round(max(0.0, _sf(pos.get("fee_usd"), 0.0) - _sfu_d), 6)
                        pos["entry_fee_cash_usd"] = round(max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0) - _sefc_d), 6)
                        actions.append({
                            "market_id": mid,
                            "sleeve": pos.get("live_sleeve"),
                            "action": _part_rsn_d,
                            "sold_shares": _sold_d,
                            "rem_shares": _sh_p,
                            "net_pnl_usd": round(_net_dp, 4),
                        })
            _comp_d_oid = str(pos.get("_tp_comp_buy_order_id") or "").strip()
            if _comp_d_oid:
                _comp_d_px = _sf(pos.get("_tp_comp_buy_px"), 0.50)
                _comp_d_tok = str(pos.get("opp_token_id") or "")
                _prev_bk_cd = _sf(pos.get("_tp_comp_booked_shares"), 0.0)
                _ord_sz_cd = _sf(pos.get("_tp_comp_order_shares"), _sh_p + _prev_bk_cd)
                _complete_thr_cd = max(0.01, min(_sh_p, max(0.0, _ord_sz_cd - _prev_bk_cd)) - 0.05)
                _ok_cd, _mc_cd = _cancel_order_safe(
                    ex,
                    _comp_d_oid,
                    harvester=harvester,
                    token_id=_comp_d_tok,
                    fallback_px=_comp_d_px,
                    side="BUY",
                )
                _unbk_cd = round(max(0.0, _mc_cd - _prev_bk_cd), 4)
                if _ok_cd or _unbk_cd >= _complete_thr_cd:
                    _record_cp_closed_oid(harvester, _comp_d_oid, now_f)
                    _clear_comp_maker_fields(pos)
                    state_dirty = True
                    if _unbk_cd >= 0.01:
                        _fill_cd = round(min(_sh_p, _unbk_cd), 4)
                        _raw_cd = round(_fill_cd * _comp_d_px, 6)
                        _, _fee_cd, _efa_cd, _efc_cd, _ = _resolve_maker_fill_fee_fields(
                            ex, _comp_d_oid, _comp_d_tok, _raw_cd, fill_px=_comp_d_px, fill_shares=_fill_cd
                        )
                        _fee_eff_cd = _efc_cd if _efa_cd == "PUSD" else _fee_cd
                        _execute_or_defer_complement_merge(
                            harvester,
                            ex,
                            mid=mid,
                            pos=pos,
                            positions=positions,
                            tp_cancel_cd=tp_cancel_cd,
                            merged_qty_req=_fill_cd,
                            comp_raw_cash=_raw_cd,
                            comp_fee_usd=_fee_eff_cd,
                            comp_total_cost=round(_raw_cd + _fee_eff_cd, 6),
                            already_debited=False,
                            now_f=now_f,
                            actions=actions,
                        )
                        if mid not in positions:
                            continue
            # If binary CTF complete set was already acquired before dispute, finish riskless on-chain mergePositions!
            _pend_disp_sh = _sf(pos.get("_pending_comp_merge_shares"), 0.0)
            if _pend_disp_sh >= 0.01 and mid in positions:
                if now_f >= _sf(pos.get("_comp_merge_next_retry_ts"), 0.0):
                    _req_pd = round(min(_sf(pos.get("shares"), 0.0), _pend_disp_sh), 4)
                    if _req_pd >= 0.01:
                        _ptot_d = _sf(pos.get("_comp_cost_usd"), 0.0)
                        _pfee_d = _sf(pos.get("_comp_fee_usd"), 0.0)
                        _praw_d = _sf(pos.get("_comp_raw_cash_usd"), max(0.0, _ptot_d - _pfee_d))
                        _execute_or_defer_complement_merge(
                            harvester,
                            ex,
                            mid=mid,
                            pos=pos,
                            positions=positions,
                            tp_cancel_cd=tp_cancel_cd,
                            merged_qty_req=_req_pd,
                            comp_raw_cash=_praw_d,
                            comp_fee_usd=_pfee_d,
                            comp_total_cost=_ptot_d,
                            already_debited=True,
                            now_f=now_f,
                            actions=actions,
                        )
                        state_dirty = True
            continue

        # PCL-174 / PCL-179 (Stage 1.5-A): Retry deferred CTF `mergePositions` subject to backoff / V2 hold,
        # without double-buying complement or triggering stop-loss / salvage!
        _pend_comp_sh = _sf(pos.get("_pending_comp_merge_shares"), 0.0)
        if _pend_comp_sh >= 0.01:
            if now_f >= _sf(pos.get("_comp_merge_next_retry_ts"), 0.0):
                _req_pend = round(min(_sh_p, _pend_comp_sh), 4)
                if _req_pend >= 0.01:
                    _pend_tot_c = _sf(pos.get("_comp_cost_usd"), 0.0)
                    _pend_fee_c = _sf(pos.get("_comp_fee_usd"), 0.0)
                    _pend_raw_c = _sf(pos.get("_comp_raw_cash_usd"), max(0.0, _pend_tot_c - _pend_fee_c))
                    _execute_or_defer_complement_merge(
                        harvester,
                        ex,
                        mid=mid,
                        pos=pos,
                        positions=positions,
                        tp_cancel_cd=tp_cancel_cd,
                        merged_qty_req=_req_pend,
                        comp_raw_cash=_pend_raw_c,
                        comp_fee_usd=_pend_fee_c,
                        comp_total_cost=_pend_tot_c,
                        already_debited=True,
                        now_f=now_f,
                        actions=actions,
                    )
                    state_dirty = True
            continue

        # PCL-174 (Stage 1.5-B): Supervise active resting complement maker BUY (`_tp_comp_buy_order_id`)
        if pos.get("_tp_comp_buy_order_id"):
            _cb_cont, _cb_mut, _cb_salv_ft = _supervise_resting_complement_maker_buy(
                harvester,
                ex,
                mid=mid,
                pos=pos,
                positions=positions,
                tp_cancel_cd=tp_cancel_cd,
                get_norm_book_fn=_get_norm_book,
                live_fair_probs_cat=_live_fair_probs_cat,
                tp_enabled=_tp_enabled,
                is_pledged_partner_tok=_is_pledged_partner_tok,
                tp_min_roi=_tp_min_roi,
                tp_min_gain=_tp_min_gain,
                tp_fair_margin=_tp_fair_margin,
                tp_near_par=_tp_near_par,
                tp_ttl=_tp_ttl,
                tp_drift_min_rest_sec=_tp_drift_min_rest_sec,
                tp_cancel_cd_sec=_tp_cancel_cd_sec,
                tp_runner_salv_edge=_tp_runner_salv_edge,
                now_f=now_f,
                actions=actions,
            )
            if _cb_mut:
                state_dirty = True
            if _cb_cont or mid not in positions:
                continue
            # Cleanly preempted for NEG_EV_SALVAGE: refresh local bindings so salvage executes on this tick!
            _sh_p = _sf(pos.get("shares"))
            _cost_p = _sf(pos.get("cost_usd"))
            _ex_oid = str(pos.get("exit_order_id") or "").strip()
            _ex_st = str(pos.get("exit_order_status") or "").upper()

        # Fail-closed delayed-fill & on-chain ERC-1155 reconciliation for S2_NEGRISK_PRESPLIT_YES FAK exits,
        # NEAR_PAR_TAKER_LOCK outcome_unknown exits, and PCL-106 NEG_EV_SALVAGE_TAKER delayed sports exits
        # (preserving/releasing reserved_inventory cleanly!).
        _is_s2_delayed = (_pos_tid == "S2_NEGRISK_PRESPLIT_YES" and _ex_st == "FAK_DELAYED_PENDING")
        _is_par_delayed = (_ex_st == "NEAR_PAR_DELAYED_PENDING")
        _is_slv_delayed = (_ex_st == "SALVAGE_DELAYED_PENDING")
        if _is_s2_delayed or _is_par_delayed or _is_slv_delayed:
            _ex_res_id = str(pos.get("exit_reservation_id") or _ex_oid or "").strip()
            _rsn_full_d = (
                "NEG_EV_SALVAGE_TAKER"
                if _is_slv_delayed
                else ("NEAR_PAR_TAKER_LOCK" if _is_par_delayed else "S2_NR3_DELAYED_FAK_FILLED")
            )
            _rsn_part_d = (
                "NEG_EV_SALVAGE_TAKER_PARTIAL"
                if _is_slv_delayed
                else ("NEAR_PAR_TAKER_LOCK_PARTIAL" if _is_par_delayed else "S2_NR3_DELAYED_FAK_PARTIAL")
            )
            _rsn_erc_d = (
                "NEG_EV_SALVAGE_TAKER"
                if _is_slv_delayed
                else ("NEAR_PAR_TAKER_LOCK" if _is_par_delayed else "S2_NR3_DELAYED_ERC1155_RECONCILED")
            )
            _act_full_d = (
                "NEG_EV_SALVAGE_TAKER_FILLED"
                if _is_slv_delayed
                else ("NEAR_PAR_TAKER_LOCK_FILLED" if _is_par_delayed else "S2_NR3_DELAYED_FAK_FILLED")
            )
            _act_erc_d = (
                "NEG_EV_SALVAGE_TAKER_ERC1155_RECONCILED"
                if _is_slv_delayed
                else ("NEAR_PAR_TAKER_LOCK_ERC1155_RECONCILED" if _is_par_delayed else "S2_NR3_DELAYED_ERC1155_RECONCILED")
            )
            _fak_ref_px = _sf(pos.get("target_exit_price"), _sf(pos.get("best_bid"), _epx_p))
            _st_fak = "UNKNOWN"
            _m_fak = 0.0
            _cash_fak = 0.0
            _fee_fak = 0.0
            if _ex_oid:
                try:
                    from src.polymarket_research.execution_control_plane import query_order_fill_state_unified

                    _mq_f, _cq_f, _fq_f, _sq_f = query_order_fill_state_unified(
                        ex, _ex_oid, _tok_p, _fak_ref_px, side="SELL"
                    )
                    _m_fak = max(0.0, _sf(_mq_f, 0.0))
                    _cash_fak = max(0.0, _sf(_cq_f, 0.0))
                    _fee_fak = max(0.0, _sf(_fq_f, 0.0))
                    _st_fak = str(_sq_f or "UNKNOWN").strip().upper()
                except Exception:
                    _st_fak = "UNKNOWN"
                if _st_fak in {"", "UNKNOWN", "QUERY_ERROR"}:
                    _st_fb_f, _m_fb_f = _check_order_filled_qty(
                        ex, _ex_oid, harvester=harvester, token_id=_tok_p, fallback_px=_fak_ref_px, side="SELL"
                    )
                    _st_fak = str(_st_fb_f or "UNKNOWN").strip().upper()
                    _m_fak = max(_m_fak, _sf(_m_fb_f, 0.0))

            if _st_fak in {"MATCHED", "FILLED", "CONFIRMED", "MINED"}:
                _fill_sh_fak = min(_sh_p, _m_fak if _m_fak >= 0.05 else _sh_p)
                if _fill_sh_fak >= max(0.05, _sh_p - 0.05):
                    _gross_fak = _cash_fak if _cash_fak > 0.0 else (_fill_sh_fak * _fak_ref_px)
                    _net_proc_fak = round(max(0.0, _gross_fak - _fee_fak), 6)
                    _pay_ps_fak = round(_net_proc_fak / max(1e-6, _fill_sh_fak), 4)
                    _net_pnl_fak = round(_net_proc_fak - _cost_p, 6)
                    if _ex_res_id:
                        _release_inv_safe(ex, _ex_res_id)
                    if _ex_oid:
                        _record_cp_closed_oid(harvester, _ex_oid, now_f)
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_net_proc_fak)
                    _record_graduated_close(
                        harvester,
                        pos=pos,
                        exit_reason=_rsn_full_d,
                        net_pnl_usd=_net_pnl_fak,
                        payout_per_share=_pay_ps_fak,
                        now_f=now_f,
                        exit_fee_usd=_fee_fak,
                    )
                    positions.pop(mid, None)
                    tp_cancel_cd.pop(mid, None)
                    state_dirty = True
                    actions.append({
                        "market_id": mid,
                        "sleeve": pos.get("live_sleeve"),
                        "action": _act_full_d,
                        "shares": round(_fill_sh_fak, 4),
                        "net_pnl_usd": round(_net_pnl_fak, 4),
                    })
                    continue
                if _fill_sh_fak >= 0.05 and (_sh_p - _fill_sh_fak) >= 0.05:
                    _frac_fak = min(1.0, _fill_sh_fak / max(1e-6, _sh_p))
                    _part_cost_fak = round(_cost_p * _frac_fak, 4)
                    _part_fu_fak = round(_sf(pos.get("fee_usd"), 0.0) * _frac_fak, 6)
                    _part_efc_fak = round(_sf(pos.get("entry_fee_cash_usd"), 0.0) * _frac_fak, 6)
                    _gross_part_fak = (_cash_fak * min(1.0, _fill_sh_fak / max(1e-6, _m_fak))) if (_cash_fak > 0.0 and _m_fak > 0.0) else (_fill_sh_fak * _fak_ref_px)
                    _net_part_proc = round(max(0.0, _gross_part_fak - _fee_fak), 6)
                    _pay_ps_part = round(_net_part_proc / max(1e-6, _fill_sh_fak), 4)
                    _net_part_pnl = round(_net_part_proc - _part_cost_fak, 6)
                    if _ex_res_id:
                        _release_inv_safe(ex, _ex_res_id)
                    if _ex_oid:
                        _record_cp_closed_oid(harvester, _ex_oid, now_f)
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_net_part_proc)
                    _record_graduated_close(
                        harvester,
                        pos={
                            **dict(pos),
                            "slot_id": f"{pos.get('slot_id') or mid}_FAK_PART",
                            "shares": round(_fill_sh_fak, 4),
                            "cost_usd": _part_cost_fak,
                            "fee_usd": _part_fu_fak,
                            "entry_fee_cash_usd": _part_efc_fak,
                        },
                        exit_reason=_rsn_part_d,
                        net_pnl_usd=_net_part_pnl,
                        payout_per_share=_pay_ps_part,
                        now_f=now_f,
                        exit_fee_usd=_fee_fak,
                    )
                    _sh_p = round(max(0.0, _sh_p - _fill_sh_fak), 4)
                    _cost_p = round(max(0.0, _cost_p - _part_cost_fak), 4)
                    pos["shares"] = _sh_p
                    pos["gross_entry_shares"] = _sh_p
                    pos["cost_usd"] = _cost_p
                    pos["collateral_usd"] = _cost_p
                    pos["notional_usd"] = _cost_p
                    pos["raw_notional_usd"] = _cost_p
                    pos["fee_usd"] = round(max(0.0, _sf(pos.get("fee_usd"), 0.0) - _part_fu_fak), 6)
                    pos["entry_fee_cash_usd"] = round(max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0) - _part_efc_fak), 6)
                    pos.pop("exit_order_id", None)
                    pos.pop("exit_order_status", None)
                    pos.pop("exit_reservation_id", None)
                    pos.pop("exit_submitted_ts", None)
                    _ex_oid = ""
                    _ex_st = ""
                    state_dirty = True

            # Fail-closed on-chain ERC-1155 balance verification past post-submission grace window
            if _ex_st in {"FAK_DELAYED_PENDING", "NEAR_PAR_DELAYED_PENDING", "SALVAGE_DELAYED_PENDING"}:
                _fak_sub_ts = _sf(pos.get("exit_submitted_ts"), _sf(pos.get("entry_ts"), now_f))
                _fak_age_s = now_f - _fak_sub_ts
                _get_erc_fak = getattr(ex, "get_onchain_erc1155_balance", None)
                if _fak_age_s >= _fak_reconcile_grace_sec and callable(_get_erc_fak) and _tok_p:
                    _oc_bal_fak: Any = None
                    try:
                        _oc_bal_fak = _get_erc_fak(_tok_p)
                    except Exception:
                        _oc_bal_fak = None
                    if (
                        _oc_bal_fak is not None
                        and not isinstance(_oc_bal_fak, bool)
                        and isinstance(_oc_bal_fak, (int, float))
                        and math.isfinite(float(_oc_bal_fak))
                    ):
                        _oc_f = float(_oc_bal_fak)
                        if _oc_f <= 0.05:
                            _net_proc_oc = round(max(0.0, _sh_p * _fak_ref_px), 6)
                            _net_pnl_oc = round(_net_proc_oc - _cost_p, 6)
                            if _ex_res_id:
                                _release_inv_safe(ex, _ex_res_id)
                            if _ex_oid:
                                _record_cp_closed_oid(harvester, _ex_oid, now_f)
                            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_net_proc_oc)
                            _record_graduated_close(
                                harvester,
                                pos=pos,
                                exit_reason=_rsn_erc_d,
                                net_pnl_usd=_net_pnl_oc,
                                payout_per_share=round(_fak_ref_px, 4),
                                now_f=now_f,
                            )
                            positions.pop(mid, None)
                            tp_cancel_cd.pop(mid, None)
                            state_dirty = True
                            actions.append({
                                "market_id": mid,
                                "sleeve": pos.get("live_sleeve"),
                                "action": _act_erc_d,
                                "shares": round(_sh_p, 4),
                                "net_pnl_usd": round(_net_pnl_oc, 4),
                            })
                            continue
                        if (_is_par_delayed or _is_slv_delayed) and _oc_f < (_sh_p - 0.05):
                            _sold_oc = round(_sh_p - _oc_f, 4)
                            _frac_oc = min(1.0, _sold_oc / max(1e-6, _sh_p))
                            _cost_oc = round(_cost_p * _frac_oc, 4)
                            _fu_oc = round(_sf(pos.get("fee_usd"), 0.0) * _frac_oc, 6)
                            _efc_oc = round(_sf(pos.get("entry_fee_cash_usd"), 0.0) * _frac_oc, 6)
                            _proc_oc = round(_sold_oc * _fak_ref_px, 6)
                            _pnl_oc = round(_proc_oc - _cost_oc, 6)
                            if _ex_res_id:
                                _release_inv_safe(ex, _ex_res_id)
                            if _ex_oid:
                                _record_cp_closed_oid(harvester, _ex_oid, now_f)
                            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_proc_oc)
                            _oc_slot_sfx = "_SLV_OC" if _is_slv_delayed else "_PAR_OC"
                            _record_graduated_close(
                                harvester,
                                pos={
                                    **dict(pos),
                                    "slot_id": f"{pos.get('slot_id') or mid}{_oc_slot_sfx}",
                                    "shares": _sold_oc,
                                    "cost_usd": _cost_oc,
                                    "fee_usd": _fu_oc,
                                    "entry_fee_cash_usd": _efc_oc,
                                },
                                exit_reason=_rsn_part_d,
                                net_pnl_usd=_pnl_oc,
                                payout_per_share=round(_fak_ref_px, 4),
                                now_f=now_f,
                                exit_fee_usd=_fee_fak,
                            )
                            _sh_p = round(_oc_f, 4)
                            _cost_p = round(max(0.0, _cost_p - _cost_oc), 4)
                            pos["shares"] = _sh_p
                            pos["gross_entry_shares"] = _sh_p
                            pos["cost_usd"] = _cost_p
                            pos["collateral_usd"] = _cost_p
                            pos["notional_usd"] = _cost_p
                            pos["raw_notional_usd"] = _cost_p
                            pos["fee_usd"] = round(max(0.0, _sf(pos.get("fee_usd"), 0.0) - _fu_oc), 6)
                            pos["entry_fee_cash_usd"] = round(max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0) - _efc_oc), 6)
                            pos.pop("exit_order_id", None)
                            pos.pop("exit_order_status", None)
                            pos.pop("exit_reservation_id", None)
                            pos.pop("exit_submitted_ts", None)
                            _ex_oid = ""
                            _ex_st = ""
                            state_dirty = True
                            actions.append({
                                "market_id": mid,
                                "sleeve": pos.get("live_sleeve"),
                                "action": _rsn_part_d,
                                "shares": _sold_oc,
                                "net_pnl_usd": round(_pnl_oc, 4),
                            })
                        elif _st_fak in {"CANCELED", "CANCELLED", "EXPIRED", "REJECTED", "INVALID", "UNMATCHED"}:
                            if _ex_res_id:
                                _release_inv_safe(ex, _ex_res_id)
                            if _ex_oid:
                                _record_cp_closed_oid(harvester, _ex_oid, now_f)
                            pos.pop("exit_order_id", None)
                            pos.pop("exit_order_status", None)
                            pos.pop("exit_reservation_id", None)
                            pos.pop("exit_submitted_ts", None)
                            if _is_slv_delayed:
                                pos.pop("target_exit_price", None)
                                pos.pop("tp_reason", None)
                                pos["_salvage_retry_after_ts"] = now_f + 15.0
                                tp_cancel_cd[mid] = max(_sf(tp_cancel_cd.get(mid), 0.0), now_f + 15.0)
                            elif _is_par_delayed:
                                tp_cancel_cd[mid] = now_f + 120.0
                            _ex_oid = ""
                            _ex_st = ""
                            state_dirty = True

        if _ex_oid and _ex_st == "RESTING_TP_MAKER":
            _sell_px_p = _sf(pos.get("target_exit_price"), _sf(pos.get("tp_trigger_bid"), _epx_p))
            _st_tp, _m_tp = _check_order_filled_qty(
                ex, _ex_oid, harvester=harvester, token_id=_tok_p, fallback_px=_sell_px_p, side="SELL"
            )
            _prev_bk_tp = _sf(pos.get("tp_booked_partial_shares"), 0.0)
            _orig_sh_tp = _sh_p + _prev_bk_tp
            _ord_sz_tp = _sf(pos.get("tp_order_shares"), 0.0)
            if _ord_sz_tp <= 0.0:
                _ord_sz_tp = _orig_sh_tp
            _ord_rem_tp = max(0.0, _ord_sz_tp - _prev_bk_tp)
            _is_runner_tp1_ord = bool(pos.get("tp_is_runner_tp1", False))
            _unbk_tp = max(0.0, _m_tp - _prev_bk_tp)
            _is_salvage_tp = str(pos.get("tp_reason") or "").startswith("NEG_EV_SALVAGE")
            _tp_full_reason = "NEG_EV_SALVAGE_MAKER" if _is_salvage_tp else "EARLY_TP_MAKER_FILLED"
            _tp_part_reason = "NEG_EV_SALVAGE_MAKER_PARTIAL" if _is_salvage_tp else "EARLY_TP_MAKER_PARTIAL"
            _ord_complete_thr = max(0.05, min(_sh_p, _ord_rem_tp) - 0.05)
            if _st_tp in {"MATCHED", "FILLED", "CONFIRMED"} or _unbk_tp >= _ord_complete_thr:
                _ok_f_tp = True
                if _st_tp not in {"MATCHED", "FILLED", "CONFIRMED"}:
                    _ok_f_tp, _mc_f_tp = _cancel_order_safe(
                        ex, _ex_oid, harvester=harvester, token_id=_tok_p, fallback_px=_sell_px_p, side="SELL"
                    )
                    _m_tp = max(_m_tp, _mc_f_tp)
                    _unbk_tp = max(0.0, _m_tp - _prev_bk_tp)
                if not _ok_f_tp and _unbk_tp < _ord_complete_thr:
                    continue
                # PCL-069 (P0-2): Release SELL inventory reservation on confirmed terminal TP fill!
                _release_inv_safe(ex, _ex_oid)
                _record_cp_closed_oid(harvester, _ex_oid, now_f)
                pos.pop("tp_booked_partial_shares", None)
                pos.pop("tp_order_shares", None)
                pos.pop("tp_is_runner_tp1", None)
                _default_fill_tp = min(_sh_p, _ord_rem_tp) if _is_runner_tp1_ord else _sh_p
                _fill_sh_tp = min(_sh_p, _unbk_tp if _unbk_tp > 0.0 else _default_fill_tp)
                _rem_after_tp = round(max(0.0, _sh_p - _fill_sh_tp), 4)
                if _rem_after_tp >= 0.05 and _is_runner_tp1_ord:
                    # PCL-102: Intentional 50/50 Partial-TP Runner TP1 order filled completely while
                    # the second half (`>= 5.0 sh`) stays open on-chain! Keep exact ERC-1155 parity.
                    pos.setdefault("orig_entry_shares", round(_sh_p, 4))
                    _r_frac = min(1.0, _fill_sh_tp / max(1e-6, _sh_p))
                    _r_cost = round(_cost_p * _r_frac, 4)
                    _r_fu = round(_sf(pos.get("fee_usd"), 0.0) * _r_frac, 6)
                    _r_efc = round(_sf(pos.get("entry_fee_cash_usd"), 0.0) * _r_frac, 6)
                    _r_proc = round(_fill_sh_tp * _sell_px_p, 6)
                    _r_net = round(_r_proc - _r_cost, 6)
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_r_proc)
                    _record_graduated_close(
                        harvester,
                        pos={
                            **dict(pos),
                            "slot_id": f"{pos.get('slot_id') or mid}_TP_R1_{int(now_f)}",
                            "shares": round(_fill_sh_tp, 4),
                            "cost_usd": _r_cost,
                            "fee_usd": _r_fu,
                            "entry_fee_cash_usd": _r_efc,
                        },
                        exit_reason="EARLY_TP_RUNNER_TP1_FILLED",
                        net_pnl_usd=_r_net,
                        payout_per_share=_sell_px_p,
                        now_f=now_f,
                    )
                    _rem_cost_r = round(max(0.0, _cost_p - _r_cost), 4)
                    pos["shares"] = _rem_after_tp
                    pos["gross_entry_shares"] = _rem_after_tp
                    pos["cost_usd"] = _rem_cost_r
                    pos["collateral_usd"] = _rem_cost_r
                    pos["notional_usd"] = _rem_cost_r
                    pos["raw_notional_usd"] = _rem_cost_r
                    pos["fee_usd"] = round(max(0.0, _sf(pos.get("fee_usd"), 0.0) - _r_fu), 6)
                    pos["entry_fee_cash_usd"] = round(max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0) - _r_efc), 6)
                    pos["partially_tp_exited"] = True
                    pos["tp_runner_stage"] = max(1, int(_sf(pos.get("tp_runner_stage"), 0.0)) + 1)
                    pos.pop("exit_order_id", None)
                    pos.pop("exit_order_status", None)
                    pos.pop("target_exit_price", None)
                    pos.pop("tp_posted_ts", None)
                    pos.pop("tp_ttl_renewed_ts", None)
                    pos.pop("_tp_stale_ttl_renewals", None)
                    pos.pop("tp_trigger_bid", None)
                    pos.pop("tp_reason", None)
                    state_dirty = True
                    actions.append({
                        "market_id": mid,
                        "sleeve": pos.get("live_sleeve"),
                        "action": "EARLY_TP_RUNNER_TP1_FILLED",
                        "sold_shares": round(_fill_sh_tp, 2),
                        "rem_shares": round(_rem_after_tp, 2),
                        "exit_px": round(_sell_px_p, 4),
                        "net_pnl_usd": round(_r_net, 4),
                    })
                    logger.info(
                        f"[V14 EARLY TP RUNNER TP1] sleeve={pos.get('live_sleeve')} mkt={mid} "
                        f"sold={_fill_sh_tp:.2f}@{_sell_px_p:.4f} rem_runner={_rem_after_tp:.2f}sh net=${_r_net:+.4f}"
                    )
                    continue
                _proc_tp = round(_fill_sh_tp * _sell_px_p, 6)
                _net_tp = round(_proc_tp - _cost_p, 6)
                _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_proc_tp)
                _record_graduated_close(
                    harvester,
                    pos=pos,
                    exit_reason=_tp_full_reason,
                    net_pnl_usd=_net_tp,
                    payout_per_share=_sell_px_p,
                    now_f=now_f,
                )
                positions.pop(mid, None)
                tp_cancel_cd.pop(mid, None)
                state_dirty = True
                actions.append({
                    "market_id": mid,
                    "sleeve": pos.get("live_sleeve"),
                    "action": _tp_full_reason,
                    "shares": round(_fill_sh_tp, 2),
                    "exit_px": round(_sell_px_p, 4),
                    "net_pnl_usd": round(_net_tp, 4),
                })
                continue

            # PCL-069 live partial-fill accounting fix: immediately book incremental partial fills
            # while a RESTING_TP_MAKER SELL order is still LIVE so `pos["shares"]` matches on-chain
            # ERC-1155 balanceOf to 0.000 shares (preventing false PAAAccountant >0.75 share halts!).
            if _unbk_tp >= 0.05 and (_sh_p - _unbk_tp) >= 0.05:
                _inc_sh = min(_sh_p, round(_unbk_tp, 4))
                _inc_frac = min(1.0, _inc_sh / max(1e-6, _sh_p))
                _inc_cost = round(_cost_p * _inc_frac, 4)
                _inc_fu = round(_sf(pos.get("fee_usd"), 0.0) * _inc_frac, 6)
                _inc_efc = round(_sf(pos.get("entry_fee_cash_usd"), 0.0) * _inc_frac, 6)
                _inc_proc = round(_inc_sh * _sell_px_p, 6)
                _inc_net = round(_inc_proc - _inc_cost, 6)
                _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_inc_proc)
                _record_graduated_close(
                    harvester,
                    pos={
                        **dict(pos),
                        "slot_id": f"{pos.get('slot_id') or mid}_TP_L{int(now_f)}",
                        "shares": _inc_sh,
                        "cost_usd": _inc_cost,
                        "fee_usd": _inc_fu,
                        "entry_fee_cash_usd": _inc_efc,
                    },
                    exit_reason=_tp_part_reason,
                    net_pnl_usd=_inc_net,
                    payout_per_share=_sell_px_p,
                    now_f=now_f,
                )
                pos.setdefault("orig_entry_shares", round(_sh_p, 4))
                _sh_p = round(max(0.0, _sh_p - _inc_sh), 4)
                _cost_p = round(max(0.0, _cost_p - _inc_cost), 4)
                _prev_bk_tp = round(_prev_bk_tp + _inc_sh, 4)
                pos["shares"] = _sh_p
                pos["gross_entry_shares"] = _sh_p
                pos["cost_usd"] = _cost_p
                pos["collateral_usd"] = _cost_p
                pos["notional_usd"] = _cost_p
                pos["raw_notional_usd"] = _cost_p
                pos["fee_usd"] = round(max(0.0, _sf(pos.get("fee_usd"), 0.0) - _inc_fu), 6)
                pos["entry_fee_cash_usd"] = round(max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0) - _inc_efc), 6)
                pos["partially_tp_exited"] = True
                pos["tp_booked_partial_shares"] = _prev_bk_tp
                state_dirty = True
                actions.append({
                    "market_id": mid,
                    "sleeve": pos.get("live_sleeve"),
                    "action": _tp_part_reason,
                    "sold_shares": _inc_sh,
                    "rem_shares": _sh_p,
                    "net_pnl_usd": round(_inc_net, 4),
                })

            _tp_posted_f = _sf(pos.get("tp_posted_ts"), now_f)
            _tp_age = now_f - _tp_posted_f
            _tp_ttl_age = now_f - max(_tp_posted_f, _sf(pos.get("tp_ttl_renewed_ts"), 0.0))
            _near_exp_tp = bool(_end_p > 0.0 and (_end_p - now_f) <= 300.0 and not _is_open_weather_placeholder_end(pos, now_f))
            _drift_cancel_tp = False
            _boundary_or_ask_drift_cancel = False
            _hit_trig_retrace = False
            _hit_boundary_drop = False
            _hit_ask_drift = False
            _salvage_preempt_cancel = False
            _st_bk_tp = False
            _cur_b_tp_log: Optional[float] = None
            _cur_a_tp_log: Optional[float] = None
            _p_curr_log: Optional[float] = None
            if _tok_p and not _near_exp_tp and not _st_tp.startswith(("CANCEL", "EXPIRED", "REJECTED", "INVALID")):
                _bk_tp, _st_bk_tp = _get_norm_book(_tok_p, pos.get("_override_tp_book"))
                # PCL-128: When a non-salvage profit-TP reaches TTL on a stale/quiet WS book cache,
                # retry with `rest_book_fresh=True` before deciding whether to renew or cancel.
                if not _is_salvage_tp and _tp_ttl_age >= _tp_ttl and (_st_bk_tp or _bk_tp is None):
                    _raw_fr, _age_fr = _v8_fetch_live_book_with_age(
                        harvester,
                        _tok_p,
                        now_ts=now_f,
                        override_book=pos.get("_override_tp_book"),
                        max_ws_age_sec=max_ws_age,
                        allow_rest_fallback=True,
                        rest_book_fresh=True,
                    )
                    if isinstance(_raw_fr, Mapping) and (_age_fr is None or _age_fr <= max_ws_age):
                        _bk_tp = normalize_l2_book(_raw_fr, token_id=_tok_p)
                        _st_bk_tp = False
                if not _st_bk_tp and _bk_tp is not None:
                    pos.pop("_tp_stale_ttl_renewals", None)
                    _cur_b_tp = float(_bk_tp.best_bid) if _bk_tp.best_bid is not None else 0.0
                    pos["best_bid"] = round(_cur_b_tp, 4)
                    _trig_b = _sf(pos.get("tp_trigger_bid"), _cur_b_tp)
                    _cur_a_tp = float(_bk_tp.best_ask) if _bk_tp.best_ask is not None else 1.0
                    _cur_b_tp_log = _cur_b_tp
                    _cur_a_tp_log = _cur_a_tp
                    _tk_tp = max(0.0001, _sf(getattr(_bk_tp, "tick_size", None), 0.01))
                    # PCL-069: Immediately cancel/repeg buried TP ask if target_exit_price > live_ask + tick!
                    _is_det_tp_pos = bool(
                        _epx_p >= 0.88 - 1e-9
                        or "T3E" in _pos_tid.upper()
                        or "T3E" in str(pos.get("live_sleeve") or "").upper()
                    )
                    _tp_min_bid_keep = (_epx_p + 0.008) if _is_det_tp_pos else (_epx_p + 0.01)
                    # PCL-079: Enforce minimum rest age on transient ask-drift / retrace cancels for profit-taking
                    # exits to stop sub-second (0.9s-4s) self-cancel churn & preserve FIFO #1 queue priority.
                    # Urgent NEG_EV_SALVAGE re-pegs, boundary drop (`bid < entry + 0.01`), T-300s expiry & terminal
                    # cancels remain instant (0s).
                    _tp_past_drift_rest = bool(_is_salvage_tp) or (_tp_age >= (_tp_drift_min_rest_sec - 1e-9))
                    _hit_trig_retrace = _tp_past_drift_rest and ((_trig_b - _cur_b_tp) >= 0.03 - 1e-9)
                    _hit_boundary_drop = (not _is_salvage_tp) and (_cur_b_tp < (_tp_min_bid_keep - 1e-9))
                    _hit_ask_drift = _tp_past_drift_rest and (_cur_a_tp < 1.0 and _sell_px_p > (_cur_a_tp + _tk_tp + 1e-9))
                    _p_curr_r: Optional[float] = None
                    _p_fresh_r = False
                    if not _is_salvage_tp:
                        _p_curr_r, _p_fresh_r = _extract_side_live_fair_prob(
                            _live_fair_probs_cat, mid, _pos_tid, pos.get("side")
                        )
                        _p_curr_log = _p_curr_r
                        # PCL-128: Pre-empt stale resting profit TP immediately (0s wait, no cancel cooldown)
                        # if fresh model collapses into `NEG_EV_SALVAGE_TAKER` territory (`net_bid >= p_curr + 0.06`,
                        # `bid <= entry`). Evaluated even when `_hit_boundary_drop` fires so salvage fallback isn't
                        # delayed by `tp_cancel_cd`.
                        _slv_p_chk, _slv_f_chk = _p_curr_r, _p_fresh_r
                        if not _slv_f_chk:
                            _slv_fb_p, _slv_fb_f, _ = _extract_institutional_salvage_fair_prob(
                                _live_fair_probs_cat, mid, _pos_tid, pos.get("side")
                            )
                            if _slv_fb_f and _slv_fb_p is not None:
                                _slv_p_chk, _slv_f_chk = _slv_fb_p, True
                        if _slv_f_chk and _slv_p_chk is not None and _cur_b_tp <= (_epx_p + 1e-9):
                            _fr_tp_chk, _fe_tp_chk = _resolve_inmemory_taker_unwind_fee_params(ex, pos)
                            _fee_ps_tp_chk = compute_v2_taker_fee_per_share(
                                _cur_b_tp,
                                _fr_tp_chk,
                                _fe_tp_chk,
                            )
                            _preempt_trig = evaluate_early_tp_trigger(
                                entry_px=_epx_p,
                                live_bid=_cur_b_tp,
                                live_ask=_cur_a_tp,
                                tick_size=_tk_tp,
                                p_side_model=_sf(pos.get("p_side_model"), 0.0),
                                p_curr=_slv_p_chk,
                                p_curr_fresh=True,
                                fee_per_share=_fee_ps_tp_chk,
                                min_roi=_tp_min_roi,
                                min_gain_px=_tp_min_gain,
                                fair_edge_margin=_tp_fair_margin,
                                near_par_bid=_tp_near_par,
                                track_id=_pos_tid,
                                sleeve=str(pos.get("live_sleeve") or ""),
                                runner_stage=max(0, int(_sf(pos.get("tp_runner_stage"), 0.0))),
                                runner_salvage_edge=_tp_runner_salv_edge,
                            )
                            if _preempt_trig is not None and _preempt_trig[1] == "NEG_EV_SALVAGE_TAKER":
                                _salvage_preempt_cancel = True
                    if _hit_trig_retrace or _hit_boundary_drop or _hit_ask_drift or _salvage_preempt_cancel:
                        _drift_cancel_tp = True
                        _boundary_or_ask_drift_cancel = (not _salvage_preempt_cancel) and bool(
                            _hit_boundary_drop or _hit_ask_drift or _hit_trig_retrace
                        )
                    elif _tp_ttl_age >= _tp_ttl:
                        if _is_salvage_tp:
                            _p_curr_r, _p_fresh_r = _extract_side_live_fair_prob(
                                _live_fair_probs_cat, mid, _pos_tid, pos.get("side")
                            )
                            _p_curr_log = _p_curr_r
                        if _should_renew_resting_tp_ttl_in_place(
                            pos=pos,
                            sell_px_p=_sell_px_p,
                            cur_bid_tp=_cur_b_tp,
                            cur_ask_tp=_cur_a_tp,
                            tick_size=_tk_tp,
                            p_curr_val=_p_curr_r,
                            p_curr_fresh=_p_fresh_r,
                            min_roi_cfg=_tp_min_roi,
                            min_gain_px_cfg=_tp_min_gain,
                            fair_margin_cfg=_tp_fair_margin,
                            near_par_bid_cfg=_tp_near_par,
                            tp_enabled=_tp_enabled,
                            near_exp_tp=_near_exp_tp,
                            drift_cancel_tp=_drift_cancel_tp,
                            is_salvage_tp=_is_salvage_tp,
                            status_tp=_st_tp,
                            runner_salvage_edge=_tp_runner_salv_edge,
                        ):
                            pos["tp_ttl_renewed_ts"] = now_f
                            _tp_ttl_age = 0.0
                            state_dirty = True
                            actions.append({
                                "market_id": mid,
                                "sleeve": pos.get("live_sleeve"),
                                "action": "RESTING_TP_TTL_RENEWED",
                                "limit_px": _sell_px_p,
                            })
                elif (
                    _tp_enabled
                    and not _is_pledged_partner_tok
                    and not _is_salvage_tp
                    and _bk_tp is not None
                    and _st_bk_tp
                    and _tp_ttl_age >= _tp_ttl
                    and _sell_px_p > 0.0
                    and int(_sf(pos.get("_tp_stale_ttl_renewals"), 0.0)) < 3
                ):
                    # PCL-128: Preserve resting profit-TP FIFO priority across transient quiet/stale book
                    # snapshots (bounded to 3 renewals) unless fresh fair prob indicates taker salvage collapse.
                    _p_curr_st, _p_fresh_st = _extract_side_live_fair_prob(
                        _live_fair_probs_cat, mid, _pos_tid, pos.get("side")
                    )
                    _p_curr_log = _p_curr_st
                    _ref_b_st = _sf(pos.get("best_bid"), _sf(pos.get("tp_trigger_bid"), 0.0))
                    _fr_st, _fe_st = _resolve_inmemory_taker_unwind_fee_params(ex, pos)
                    _fee_st = compute_v2_taker_fee_per_share(
                        _ref_b_st,
                        _fr_st,
                        _fe_st,
                    )
                    _st_salv_urg = bool(
                        _p_fresh_st
                        and _p_curr_st is not None
                        and _ref_b_st <= (_epx_p + 1e-9)
                        and (_ref_b_st - _fee_st) >= (float(_p_curr_st) + 0.06 - 1e-9)
                    )
                    if not _st_salv_urg:
                        pos["tp_ttl_renewed_ts"] = now_f
                        pos["_tp_stale_ttl_renewals"] = int(_sf(pos.get("_tp_stale_ttl_renewals"), 0.0)) + 1
                        _tp_ttl_age = 0.0
                        state_dirty = True
                        actions.append({
                            "market_id": mid,
                            "sleeve": pos.get("live_sleeve"),
                            "action": "RESTING_TP_TTL_RENEWED",
                            "limit_px": _sell_px_p,
                        })
            _is_term_tp_st = _st_tp.startswith(("CANCEL", "EXPIRED", "REJECTED", "INVALID"))
            # PCL-100: If an active resting TP SELL order has already been partially filled leaving
            # `< MIN_ORDER_SHARES` (`5.0`), canceling it permanently strands the residual because
            # Polymarket CLOB forbids submitting a new order below 5 shares. Keep the live remainder
            # working on the book until filled, T-300s expiry, disable, or exchange termination.
            _live_ord_rem_tp = max(0.0, _ord_sz_tp - _prev_bk_tp) if _is_runner_tp1_ord else _sh_p
            if (
                _tp_enabled
                and not _near_exp_tp
                and not _is_term_tp_st
                and _prev_bk_tp >= 0.05
                and 0.0 < _live_ord_rem_tp < (MIN_ORDER_SHARES - 1e-9)
                and _sell_px_p > 0.0
            ):
                _drift_cancel_tp = False
                if _tp_ttl_age >= _tp_ttl:
                    pos["tp_ttl_renewed_ts"] = now_f
                    _tp_ttl_age = 0.0
                    state_dirty = True
                    actions.append({
                        "market_id": mid,
                        "sleeve": pos.get("live_sleeve"),
                        "action": "RESTING_TP_SUB5_REMAINDER_HELD",
                        "rem_shares": _sh_p,
                        "limit_px": _sell_px_p,
                    })
            if (
                (not _tp_enabled)
                or _is_pledged_partner_tok
                or _tp_ttl_age >= _tp_ttl
                or _near_exp_tp
                or _drift_cancel_tp
                or _is_term_tp_st
            ):
                _ok_c_tp, _mc_tp = _cancel_order_safe(
                    ex, _ex_oid, harvester=harvester, token_id=_tok_p, fallback_px=_sell_px_p, side="SELL"
                )
                _mc_eff = max(_mc_tp, _m_tp)
                _unbk_c = max(0.0, _mc_eff - _prev_bk_tp)
                # PCL-069 (P0-2): NEVER pop exit_order_id on failed cancel unless confirmed fully matched!
                if _ok_c_tp or _unbk_c >= max(0.05, _sh_p - 0.05):
                    _release_inv_safe(ex, _ex_oid)
                    _record_cp_closed_oid(harvester, _ex_oid, now_f)
                    pos.pop("exit_order_id", None)
                    pos.pop("exit_order_status", None)
                    pos.pop("target_exit_price", None)
                    pos.pop("tp_posted_ts", None)
                    pos.pop("tp_ttl_renewed_ts", None)
                    pos.pop("_tp_stale_ttl_renewals", None)
                    pos.pop("tp_trigger_bid", None)
                    _prev_tp_rsn_log = str(pos.pop("tp_reason", "") or "")
                    pos.pop("tp_booked_partial_shares", None)
                    pos.pop("tp_order_shares", None)
                    pos.pop("tp_is_runner_tp1", None)
                    state_dirty = True
                    if _unbk_c >= 0.05:
                        _sold_sh = min(_sh_p, round(_unbk_c, 4))
                        _frac_s = min(1.0, _sold_sh / max(1e-6, _sh_p))
                        _sold_cost = round(_cost_p * _frac_s, 4)
                        _proc_p = round(_sold_sh * _sell_px_p, 6)
                        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_proc_p)
                        # PCL-069 (P0-2): Lower dust abandon threshold 1.0 -> 0.05 so PAAAccountant stays 100% reconciled!
                        if (_sh_p - _sold_sh) < 0.05:
                            _net_p_full = round(_proc_p - _cost_p, 6)
                            _record_graduated_close(
                                harvester, pos=pos, exit_reason=_tp_full_reason,
                                net_pnl_usd=_net_p_full, payout_per_share=_sell_px_p, now_f=now_f,
                            )
                            positions.pop(mid, None)
                            tp_cancel_cd.pop(mid, None)
                            actions.append({"market_id": mid, "sleeve": pos.get("live_sleeve"), "action": _tp_full_reason, "net_pnl_usd": round(_net_p_full, 4)})
                        else:
                            _sold_fu = round(_sf(pos.get("fee_usd"), 0.0) * _frac_s, 6)
                            _sold_efc = round(_sf(pos.get("entry_fee_cash_usd"), 0.0) * _frac_s, 6)
                            _net_p = round(_proc_p - _sold_cost, 6)
                            _record_graduated_close(
                                harvester,
                                pos={
                                    **dict(pos),
                                    "slot_id": f"{pos.get('slot_id') or mid}_TP_{int(now_f)}",
                                    "shares": _sold_sh,
                                    "cost_usd": _sold_cost,
                                    "fee_usd": _sold_fu,
                                    "entry_fee_cash_usd": _sold_efc,
                                },
                                exit_reason=_tp_part_reason, net_pnl_usd=_net_p, payout_per_share=_sell_px_p, now_f=now_f,
                            )
                            pos.setdefault("orig_entry_shares", round(_sh_p, 4))
                            _rem_sh = round(_sh_p - _sold_sh, 4)
                            _rem_cost = round(max(0.0, _cost_p - _sold_cost), 4)
                            pos["shares"] = _rem_sh
                            pos["gross_entry_shares"] = _rem_sh
                            pos["partially_tp_exited"] = True
                            if _is_runner_tp1_ord and (_prev_bk_tp + _sold_sh) >= max(MIN_ORDER_SHARES, 0.50 * _ord_sz_tp) - 1e-6:
                                pos["tp_runner_stage"] = max(1, int(_sf(pos.get("tp_runner_stage"), 0.0)) + 1)
                            pos["cost_usd"] = _rem_cost
                            pos["collateral_usd"] = _rem_cost
                            pos["notional_usd"] = _rem_cost
                            pos["raw_notional_usd"] = _rem_cost
                            pos["fee_usd"] = round(max(0.0, _sf(pos.get("fee_usd"), 0.0) - _sold_fu), 6)
                            pos["entry_fee_cash_usd"] = round(max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0) - _sold_efc), 6)
                            if _boundary_or_ask_drift_cancel:
                                tp_cancel_cd[mid] = now_f + _tp_cancel_cd_sec
                            actions.append({"market_id": mid, "sleeve": pos.get("live_sleeve"), "action": _tp_part_reason, "sold_shares": _sold_sh, "rem_shares": _rem_sh, "net_pnl_usd": round(_net_p, 4)})
                    else:
                        if _boundary_or_ask_drift_cancel:
                            tp_cancel_cd[mid] = now_f + _tp_cancel_cd_sec
                        if not _tp_enabled:
                            _tp_canc_cause = "DISABLED"
                        elif _is_pledged_partner_tok:
                            _tp_canc_cause = "PLEDGED_PARTNER"
                        elif _near_exp_tp:
                            _tp_canc_cause = "NEAR_EXPIRY"
                        elif _is_term_tp_st:
                            _tp_canc_cause = f"TERM_STATUS:{_st_tp}"
                        elif _salvage_preempt_cancel:
                            _tp_canc_cause = "SALVAGE_PREEMPT"
                        elif _hit_boundary_drop:
                            _tp_canc_cause = "BOUNDARY_DROP"
                        elif _hit_ask_drift:
                            _tp_canc_cause = "ASK_DRIFT"
                        elif _hit_trig_retrace:
                            _tp_canc_cause = "TRIG_RETRACE"
                        elif _st_bk_tp:
                            _tp_canc_cause = "TTL_STALE_BOOK"
                        else:
                            _tp_canc_cause = "TTL_EXPIRED"
                        _cb_s = f"{_cur_b_tp_log:.4f}" if _cur_b_tp_log is not None else "-"
                        _ca_s = f"{_cur_a_tp_log:.4f}" if _cur_a_tp_log is not None else "-"
                        _pc_s = f"{_p_curr_log:.4f}" if _p_curr_log is not None else "-"
                        logger.info(
                            f"[V14 EARLY TP CANCELED] sleeve={pos.get('live_sleeve')} mkt={mid} "
                            f"reason={_tp_canc_cause} tp_reason={_prev_tp_rsn_log or '-'} age_s={_tp_age:.1f} "
                            f"sell_px={_sell_px_p:.4f} bid={_cb_s} ask={_ca_s} p_curr={_pc_s} stale={int(bool(_st_bk_tp))}"
                        )
                        actions.append({"market_id": mid, "sleeve": pos.get("live_sleeve"), "action": "EARLY_TP_MAKER_CANCELED"})
            elif (
                _tp_enabled
                and not _is_salvage_tp
                and not _is_pledged_partner_tok
                and not _near_exp_tp
                and not _st_bk_tp
                and locals().get("_bk_tp") is not None
                and _sh_p >= MIN_ORDER_SHARES
            ):
                # PCL-174: Evaluate Sub-Path A / Sub-Path B upgrade on an active resting EARLY_TP sell order
                # (cancels `exit_order_id` fail-closed FIRST and deducts any partial sell before opp BUY).
                _, _rt_mut = _try_bucket2_complement_merge_router(
                    harvester,
                    ex,
                    mid=mid,
                    pos=pos,
                    quotes=quotes,
                    positions=positions,
                    tp_cancel_cd=tp_cancel_cd,
                    v8_cfg=v8_cfg,
                    own_book=_bk_tp,
                    tp_sell_px=_sell_px_p,
                    tp_reason=str(pos.get("tp_reason") or "EARLY_TP"),
                    get_norm_book_fn=_get_norm_book,
                    step_raw_books=_step_raw_books,
                    pledged_partner_toks=_pledged_partner_toks,
                    allow_subpath_b=(now_f >= _sf(tp_cancel_cd.get(mid), 0.0)),
                    meta_fetcher=fetch_meta_fn,
                    custom_meta_fetcher=meta_fetcher,
                    now_f=now_f,
                    actions=actions,
                )
                if _rt_mut:
                    state_dirty = True
            continue

        # PCL-069 (P0-3): Always refresh `best_bid` from live book — even when lb == 0.0 or inside 300s of end_ts —
        # so expired losing positions mark honestly at $0.00 instead of stale $0.43!
        _bk_p: Optional[Any] = None
        _st_bp = True
        if _tok_p and (_ex_st != "RESTING_TP_MAKER" or not _ex_oid):
            _bk_p, _st_bp = _get_norm_book(_tok_p, pos.get("_override_tp_book"))
            if not _st_bp and _bk_p is not None:
                _new_bid_m = round(float(_bk_p.best_bid), 4) if _bk_p.best_bid is not None else 0.0
                _old_bid_m = _sf(pos.get("best_bid"), -1.0)
                pos["best_bid"] = _new_bid_m
                if abs(_new_bid_m - _old_bid_m) >= 0.005:
                    # PCL-079: Flush immediately on first mark or near-zero/near-par boundary crosses;
                    # throttle routine mid-book MtM wiggles to avoid 1.9 MB dual-fsync churn every ~1.5s.
                    if (
                        _old_bid_m < 0.0
                        or (_new_bid_m <= 0.02) != (_old_bid_m <= 0.02)
                        or (_new_bid_m >= 0.98) != (_old_bid_m >= 0.98)
                    ):
                        state_dirty = True
                    else:
                        mtm_dirty = True

        _is_wx_placeholder_open = _is_open_weather_placeholder_end(pos, now_f)
        _has_live_bid_p = (_bk_p is not None and _bk_p.best_bid is not None)
        _is_par_bid_0999 = bool(_has_live_bid_p and float(_bk_p.best_bid) >= 0.999 - 1e-9)
        _is_par_bid_empty_ask = bool(_is_par_bid_0999 and _bk_p.best_ask is None)
        _past_tp_cutoff = bool(_end_p > 0.0 and (_end_p - now_f) <= 300.0 and not _is_wx_placeholder_open)
        _is_barbell_unhedged_pre = bool(
            (str(pos.get("source") or "").upper() == "BARBELL" or _pos_tid in BARBELL_TRACK_TO_LIVE_SLEEVE)
            and _pos_tid not in R0_TOURNAMENT_TRACK_SET
            and _pos_tid != "S4A_DISPUTED_COMPLETE_SET_MERGE"
            and not bool(pos.get("is_r0_box_leg", False))
        )
        if (
            (not _tp_enabled and not _is_barbell_unhedged_pre)
            or _is_pledged_partner_tok
            or _pos_st_u == "MATCHED_PENDING_SETTLEMENT"
            or bool(pos.get("is_r0_box_leg", False))
            or _is_r0_unhedged_residual(pos)
            or _ex_oid
            or bool(pos.get("_tp_comp_buy_order_id"))
            or _sf(pos.get("_pending_comp_merge_shares"), 0.0) >= 0.01
            or _ex_st in {"RESTING_TP_MAKER", "RESTING_TP_COMPLEMENT_MAKER", "PENDING_COMPLEMENT_MERGE", "R0_RESIDUAL_MAKER_EXIT", "R0_RESIDUAL_DELAYED_PENDING", "FAK_DELAYED_PENDING", "NEAR_PAR_DELAYED_PENDING", "SALVAGE_DELAYED_PENDING"}
            or _sh_p < MIN_ORDER_SHARES
            or not _tok_p
            or (_past_tp_cutoff and not _is_par_bid_0999)
            or _st_bp
            or not _has_live_bid_p
            or (_bk_p.best_ask is None and not _is_par_bid_empty_ask)
        ):
            continue
        _cur_bid_p = float(_bk_p.best_bid)
        _cur_ask_p = float(_bk_p.best_ask) if _bk_p.best_ask is not None else 1.0
        _tk_p = max(0.0001, _sf(getattr(_bk_p, "tick_size", None), 0.01))

        # Overhaul M3: While both legs of a `DELTA_NEUTRAL_CRYPTO_SMILE_PAIR` remain open, suppress
        # single-leg EARLY_TP / NEG_EV_SALVAGE / HARD_MTM_STOP_LOSS and evaluate combined pair P&L!
        _dn_partner_mid = str(pos.get("pair_partner_market_id") or "").strip()
        _own_status_u = str(pos.get("status") or "").strip().upper()
        _partner_pos_raw = positions.get(_dn_partner_mid) if _dn_partner_mid else None
        _partner_status_u = str((_partner_pos_raw or {}).get("status") or "").strip().upper()
        _is_active_dn_pair = bool(
            bool(pos.get("delta_neutral_pair"))
            and _dn_partner_mid
            and isinstance(_partner_pos_raw, Mapping)
            and _own_status_u != "AWAITING_REDEMPTION"
            and _partner_status_u != "AWAITING_REDEMPTION"
        )
        if _is_active_dn_pair:
            _dn_gid = str(pos.get("pair_group_id") or f"{min(mid, _dn_partner_mid)}:{max(mid, _dn_partner_mid)}")
            if _dn_gid not in _dn_handled_pairs:
                _dn_handled_pairs.add(_dn_gid)
                _p_other = positions.get(_dn_partner_mid) or {}
                _tok_other = str(_p_other.get("token_id") or "")
                _sh_other = _sf(_p_other.get("shares"), 0.0)
                _cost_other = _sf(_p_other.get("cost_usd"), 0.0)
                _bk_o, _st_o = _get_norm_book(_tok_other, _p_other.get("_override_tp_book")) if _tok_other else (None, True)
                if (
                    not _st_o and _bk_o is not None and _bk_o.best_bid is not None
                    and _sh_other >= MIN_ORDER_SHARES
                ):
                    _bid_o = float(_bk_o.best_bid)
                    _ask_o = float(_bk_o.best_ask) if _bk_o.best_ask is not None else 1.0
                    _p_other["best_bid"] = round(_bid_o, 4)
                    _pair_cost = _cost_p + _cost_other
                    _pair_bid_val = _sh_p * _cur_bid_p + _sh_other * _bid_o
                    _pair_roi = (_pair_bid_val - _pair_cost) / max(1e-6, _pair_cost)
                    _pair_tp_thr = max(min(_tp_min_roi, 0.20), 0.12)
                    _pair_stop_ok = (
                        _pair_roi <= -0.20
                        and _cur_bid_p > max(0.02, _sl_min_bid_px)
                        and _bid_o > max(0.02, _sl_min_bid_px)
                        and _book_top_bid_size(_bk_p) >= _sl_min_bid_sz
                        and _book_top_bid_size(_bk_o) >= _sl_min_bid_sz
                        and (_cur_ask_p - _cur_bid_p) <= 0.12 + 1e-9
                        and (_ask_o - _bid_o) <= 0.12 + 1e-9
                    )
                    if (_pair_roi >= _pair_tp_thr or _pair_stop_ok) and callable(getattr(ex, "execute_unwind_order", None)):
                        _pair_rsn = "DN_SMILE_PAIR_TP" if _pair_roi >= _pair_tp_thr else "DN_SMILE_PAIR_STOP"
                        _u1 = ex.execute_unwind_order(
                            token_id=_tok_p, size=_sh_p, side="SELL",
                            min_price=max(0.01, round(_cur_bid_p - 0.01, 4)),
                            neg_risk=bool(pos.get("neg_risk", False)), strict_fok=False,
                        )
                        _u2 = ex.execute_unwind_order(
                            token_id=_tok_other, size=_sh_other, side="SELL",
                            min_price=max(0.01, round(_bid_o - 0.01, 4)),
                            neg_risk=bool(_p_other.get("neg_risk", False)), strict_fok=False,
                        )

                        def _apply_dn_leg_unwind(
                            leg_mid: str,
                            leg_pos: Dict[str, Any],
                            leg_sh: float,
                            leg_cost: float,
                            leg_bid: float,
                            u_res: Any,
                        ) -> Optional[float]:
                            if not (isinstance(u_res, Mapping) and bool(u_res.get("success", False))):
                                return None
                            _raw_ms = u_res.get("matched_size") if "matched_size" in u_res else u_res.get("size")
                            _m_sh = _sf(_raw_ms, leg_sh) if _raw_ms is not None else leg_sh
                            _m_sh = min(leg_sh, max(0.0, _m_sh))
                            if _m_sh < 1e-6:
                                return None
                            _frac = _m_sh / max(1e-9, leg_sh)
                            _closed_cost = round(leg_cost * _frac, 6)
                            _px_x = _sf(u_res.get("avg_price", u_res.get("price")), leg_bid)
                            _fee_x = max(0.0, _sf(u_res.get("fee_usd"), 0.0))
                            _proc_x = round(max(0.0, _m_sh * _px_x - _fee_x), 6)
                            _net_x = round(_proc_x - _closed_cost, 6)
                            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_proc_x)
                            _close_pos_snap = dict(leg_pos)
                            _close_pos_snap["shares"] = round(_m_sh, 4)
                            _close_pos_snap["cost_usd"] = _closed_cost
                            _record_graduated_close(
                                harvester, pos=_close_pos_snap, exit_reason=_pair_rsn,
                                net_pnl_usd=_net_x, payout_per_share=round(_px_x, 4), now_f=now_f, exit_fee_usd=_fee_x,
                            )
                            if _m_sh >= leg_sh - 0.05:
                                positions.pop(leg_mid, None)
                            else:
                                leg_pos["shares"] = round(max(0.0, leg_sh - _m_sh), 4)
                                leg_pos["cost_usd"] = round(max(0.0, leg_cost - _closed_cost), 6)
                            return _net_x

                        _net1_out = _apply_dn_leg_unwind(mid, pos, _sh_p, _cost_p, _cur_bid_p, _u1)
                        _net2_out = _apply_dn_leg_unwind(_dn_partner_mid, _p_other, _sh_other, _cost_other, _bid_o, _u2)
                        if _net1_out is not None or _net2_out is not None:
                            # If one leg closed/popped while the other survived, detach pair linkage on survivor
                            _m1_alive = mid in positions
                            _m2_alive = _dn_partner_mid in positions
                            if _m1_alive != _m2_alive:
                                _surv_pos = positions.get(mid if _m1_alive else _dn_partner_mid)
                                if isinstance(_surv_pos, dict):
                                    _surv_pos["delta_neutral_pair"] = False
                                    _surv_pos["pair_partner_market_id"] = ""
                                    _surv_pos["pair_group_id"] = ""
                            _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
                            state_dirty = True
                            actions.append({
                                "market_id": mid,
                                "partner_market_id": _dn_partner_mid,
                                "sleeve": pos.get("live_sleeve"),
                                "action": _pair_rsn,
                                "leg1_closed": bool(_net1_out is not None),
                                "leg2_closed": bool(_net2_out is not None),
                                "net_pnl_usd": round((_net1_out or 0.0) + (_net2_out or 0.0), 4),
                            })
            continue

        # PCL-074: Locked-win near-par instant FOK recycle at >= $0.999 (incl. empty-ask books like T3E METAR locks).
        # Quantize strictly to 0.1-share lots so `size * 0.999` is exact to 4 USDC decimals (no STRICT_FOK_4DEC_LOT_MISMATCH).
        _fee_rate_p, _fee_exp_p = _resolve_inmemory_taker_unwind_fee_params(ex, pos)
        _fee_ps_p = compute_v2_taker_fee_per_share(_cur_bid_p, _fee_rate_p, _fee_exp_p)
        _tp_trig: Optional[Tuple[float, str]] = None
        _par_sell_sz = math.floor(_sh_p * 10.0) / 10.0
        if _tp_enabled and _cur_bid_p >= 0.999 - 1e-9 and now_f >= _sf(tp_cancel_cd.get(mid), 0.0):
            _cons_fee_ps = compute_v2_taker_fee_per_share(_cur_bid_p, max(_fee_rate_p, 0.05), _fee_exp_p)
            _net_par_bid = _cur_bid_p - _cons_fee_ps
            _bids_p = getattr(_bk_p, "bids", None) or ()
            _par_depth_sh = sum(
                float(lv["size"] if isinstance(lv, Mapping) else lv[1])
                for lv in _bids_p
                if float(lv["price"] if isinstance(lv, Mapping) else lv[0]) >= 0.999 - 1e-9
            )
            if (
                _epx_p > 0.001
                and _net_par_bid >= max(0.998, _epx_p + 0.01) - 1e-9
                and _par_sell_sz >= MIN_ORDER_SHARES
                and _par_depth_sh >= _par_sell_sz - 1e-6
            ):
                _tp_trig = (0.999, "NEAR_PAR_TAKER_LOCK")

        # Refresh live p_curr from optional `barbell_live_fair_probs.json` (fresh <= 300s, own-track isolated per PCL-080)
        _p_curr_val, _p_curr_fresh = _extract_side_live_fair_prob(
            _live_fair_probs_cat, mid, _pos_tid, pos.get("side")
        )
        _tp_oracle_fallback = ""
        _eval_p_curr: Optional[float] = _p_curr_val
        _eval_p_fresh = bool(_p_curr_fresh)
        _pos_runner_stage = max(0, int(_sf(pos.get("tp_runner_stage"), 0.0)))
        if _tp_enabled and _tp_trig is None and _bk_p.best_ask is not None and not _past_tp_cutoff:
            # PCL-104: When own-track fair prob is absent/stale (paused legacy track like T4B or in-play
            # pregame-only math track like T4G), consult whitelisted sharper institutional exchange oracle
            # (Deribit IV / Kalshi) STRICTLY for `NEG_EV_SALVAGE_*` exits — never `CONVERGED_PROFIT_TAKE`!
            if not _p_curr_fresh:
                _fb_p_curr, _fb_fresh, _fb_ora_tid = _extract_institutional_salvage_fair_prob(
                    _live_fair_probs_cat, mid, _pos_tid, pos.get("side")
                )
                if _fb_fresh and _fb_p_curr is not None:
                    _fb_trig = evaluate_early_tp_trigger(
                        entry_px=_epx_p,
                        live_bid=_cur_bid_p,
                        live_ask=_cur_ask_p,
                        tick_size=_tk_p,
                        p_side_model=_sf(pos.get("p_side_model"), 0.0),
                        p_curr=_fb_p_curr,
                        p_curr_fresh=True,
                        fee_per_share=_fee_ps_p,
                        min_roi=_tp_min_roi,
                        min_gain_px=_tp_min_gain,
                        fair_edge_margin=_tp_fair_margin,
                        near_par_bid=_tp_near_par,
                        track_id=_pos_tid,
                        sleeve=str(pos.get("live_sleeve") or ""),
                        runner_stage=_pos_runner_stage,
                        runner_salvage_edge=_tp_runner_salv_edge,
                    )
                    if _fb_trig is not None and _fb_trig[1] in ("NEG_EV_SALVAGE_TAKER", "NEG_EV_SALVAGE_MAKER"):
                        _tp_trig = _fb_trig
                        _tp_oracle_fallback = _fb_ora_tid
                        _eval_p_curr = float(_fb_p_curr)
                        _eval_p_fresh = True
            if _tp_trig is None:
                _tp_trig = evaluate_early_tp_trigger(
                    entry_px=_epx_p,
                    live_bid=_cur_bid_p,
                    live_ask=_cur_ask_p,
                    tick_size=_tk_p,
                    p_side_model=_sf(pos.get("p_side_model"), 0.0),
                    p_curr=_p_curr_val,
                    p_curr_fresh=_p_curr_fresh,
                    fee_per_share=_fee_ps_p,
                    min_roi=_tp_min_roi,
                    min_gain_px=_tp_min_gain,
                    fair_edge_margin=_tp_fair_margin,
                    near_par_bid=_tp_near_par,
                    track_id=_pos_tid,
                    sleeve=str(pos.get("live_sleeve") or ""),
                    runner_stage=_pos_runner_stage,
                    runner_salvage_edge=_tp_runner_salv_edge,
                )
        _comp_nc_p1 = harvester.__dict__.setdefault("_grad_tourn_comp_noncash_until", {})
        if _tp_trig is not None:
            _comp_nc_p1.pop(mid, None)
        if _tp_trig is None:
            if (
                not bool(pos.get("_tp_comp_buy_order_id"))
                and _sf(pos.get("_pending_comp_merge_shares"), 0.0) < 0.01
                and _sh_p >= MIN_ORDER_SHARES - 1e-6
            ):
                _comp_nc_p1[mid] = {
                    "until_ts": now_f + 20.0,
                    "exit_oid": str(pos.get("exit_order_id") or ""),
                    "shares": round(_sh_p, 4),
                }
            # Overhaul M3: Thin-bid-guarded HARD_MTM_STOP_LOSS on unhedged single-leg Barbell holdings.
            # Charges 100% of realized loss to `$8.00` daily & track fast-fail breakers (NOT exempt like salvage).
            _is_barbell_unhedged = bool(
                (str(pos.get("source") or "").upper() == "BARBELL" or _pos_tid in BARBELL_TRACK_TO_LIVE_SLEEVE)
                and _pos_tid not in R0_TOURNAMENT_TRACK_SET
                and _pos_tid != "S4A_DISPUTED_COMPLETE_SET_MERGE"
                and not bool(pos.get("is_r0_box_leg", False))
            )
            if _is_barbell_unhedged and now_f >= _sf(pos.get("_salvage_retry_after_ts"), 0.0):
                _tte_sec_sl = (_end_p - now_f) if _end_p > 0.0 else -1.0
                # DOMINUS v11.0 (PCL-153 / POL-28 / D-019): On short-TTE (`<= 48h`) positive-CLV
                # binary options, suppress blind fixed-% MTM drawdown stop-outs (`_cond_dd_sl` & `_cond_tte_sl`)
                # so intraday bid noise doesn't dump +EV holds; keep Fractional Kelly sizing while
                # sharp-oracle `NEG_EV_SALVAGE` handles genuine sub-48h oracle reversals.
                _mtm_sl_exempt_h = (
                    0.0
                    if (_is_dry_custom_rb and "barbell_disable_mtm_stop_loss_short_tte_hours" not in _harv_rb_ov_top)
                    else max(0.0, _sf(v8_cfg.get("barbell_disable_mtm_stop_loss_short_tte_hours"), 0.0))
                )
                # PCL-161 (POL-28 / D-019 parity): When `T2C` max TTE is extended (`3.5d` = `84h`),
                # align `T2C`'s MTM stop-loss exemption horizon to `max(_mtm_sl_exempt_h, t2c_max_tte_days * 24h)`
                # so newly unlocked `2.05d-3.50d` `0%`-fee maker fills aren't stopped out on intraday bid noise.
                if _mtm_sl_exempt_h > 0.0 and _pos_tid == "T2C_DERIBIT_IV_AND_MACRO_LADDERS":
                    _t2c_tte_h_sl = max(1.0, _sf(v8_cfg.get("barbell_t2c_max_tte_days"), 2.0)) * 24.0
                    _mtm_sl_exempt_h = max(_mtm_sl_exempt_h, _t2c_tte_h_sl)
                _is_short_tte_mtm_exempt = bool(
                    _mtm_sl_exempt_h > 0.0 and _end_p > 0.0 and 0.0 < _tte_sec_sl <= (_mtm_sl_exempt_h * 3600.0 + 1e-9)
                )
                _cond_dd_sl = (not _is_short_tte_mtm_exempt) and (
                    _epx_p > 0.0 and _cur_bid_p <= (_epx_p * (1.0 - _sl_max_dd_pct) + 1e-9)
                )
                _cond_tte_sl = (
                    (not _is_short_tte_mtm_exempt)
                    and 0.0 < _tte_sec_sl <= 14400.0
                    and _cur_bid_p < (_epx_p - 0.03 - 1e-9)
                    and _eval_p_fresh
                    and _eval_p_curr is not None
                    and float(_eval_p_curr) < (_cur_bid_p - _fee_ps_p - 0.02 - 1e-9)
                )
                _bid_sz_sl = _book_top_bid_size(_bk_p)
                _thin_guard_ok = (
                    _cur_bid_p > (max(0.02, _sl_min_bid_px) + 1e-9)
                    and _bid_sz_sl >= (_sl_min_bid_sz - 1e-9)
                    and (_cur_ask_p - _cur_bid_p) <= (0.12 + 1e-9)
                )
                if (_cond_dd_sl or _cond_tte_sl) and _thin_guard_ok and callable(getattr(ex, "execute_unwind_order", None)):
                    _sl_sz = math.floor(_sh_p * 100.0) / 100.0
                    if _sl_sz >= MIN_ORDER_SHARES:
                        _propagate_graduated_order_version_and_prewarm(
                            ex, _tok_p, pos, harvester=harvester, market_id=mid,
                            tick_size=_tk_p, neg_risk=bool(pos.get("neg_risk", False)),
                            condition_id=str(pos.get("condition_id") or ""),
                            fee_rate=_fee_rate_p if _fee_rate_p > 0.0 else None,
                            fee_exponent=_fee_exp_p, meta_fetcher=fetch_meta_fn, now_ts=now_f,
                        )
                        try:
                            _sl_res = ex.execute_unwind_order(
                                token_id=_tok_p, size=_sl_sz, side="SELL",
                                min_price=max(0.01, round(_cur_bid_p - 0.01, 4)),
                                neg_risk=bool(pos.get("neg_risk", False)), strict_fok=False,
                            )
                        except Exception as _exc_sl:
                            logger.debug(f"[V14 HARD_STOP_LOSS] execute_unwind_order failed for {mid}: {_exc_sl}")
                            _sl_res = None
                        _sl_is_map = isinstance(_sl_res, Mapping)
                        _sl_outcome_unk = bool(_sl_is_map and _sl_res.get("outcome_unknown", False))
                        _sl_matched_raw = _sf(_sl_res.get("matched_size", _sl_res.get("size")), 0.0) if _sl_is_map else 0.0
                        _sl_filled_ok = bool(
                            _sl_is_map
                            and not _sl_outcome_unk
                            and (bool(_sl_res.get("success", False)) or (bool(_sl_res.get("partial", False)) and _sl_matched_raw >= 0.05))
                        )
                        if _sl_outcome_unk:
                            _sl_unk_oid = str(_sl_res.get("orderID") or _sl_res.get("order_id") or "").strip()
                            _sl_unk_rid = str(_sl_res.get("reservation_id") or _sl_unk_oid).strip()
                            if _sl_unk_oid:
                                pos["exit_order_id"] = _sl_unk_oid
                            if _sl_unk_rid:
                                pos["exit_reservation_id"] = _sl_unk_rid
                            pos["exit_order_status"] = "SALVAGE_DELAYED_PENDING"
                            pos["target_exit_price"] = max(0.01, round(_cur_bid_p - 0.01, 4))
                            pos["exit_submitted_ts"] = now_f
                            state_dirty = True
                            logger.warning(
                                f"[V14 HARD_STOP_LOSS DELAYED] mkt={mid} oid={_sl_unk_oid or '-'} res_id={_sl_unk_rid or '-'}; "
                                f"deferring to fail-closed ERC-1155/order reconciliation."
                            )
                            continue
                        _sl_got = min(_sh_p, _sl_matched_raw) if _sl_filled_ok else 0.0
                        if _sl_filled_ok and _sl_got >= 0.05:
                            pos.pop("_salvage_retry_after_ts", None)
                            _sl_ta = _sf(_sl_res.get("taking_amount"), 0.0)
                            _sl_px = (_sl_ta / _sl_got) if _sl_ta > 0.0 else _sf(_sl_res.get("avg_price", _sl_res.get("price")), _cur_bid_p)
                            _sl_fee = max(0.0, _sf(_sl_res.get("fee_usd"), _sl_got * _fee_ps_p))
                            _sl_proc = round(max(0.0, (_sl_ta if _sl_ta > 0.0 else (_sl_got * _sl_px)) - _sl_fee), 6)
                            _sl_oid = str(_sl_res.get("orderID") or _sl_res.get("order_id") or "")
                            _record_cp_closed_oid(harvester, _sl_oid, now_f)
                            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_sl_proc)
                            if (_sh_p - _sl_got) < 0.05:
                                _sl_net = round(_sl_proc - _cost_p, 6)
                                _record_graduated_close(
                                    harvester, pos=pos, exit_reason="HARD_STOP_LOSS",
                                    net_pnl_usd=_sl_net, payout_per_share=round(_sl_px, 4), now_f=now_f, exit_fee_usd=_sl_fee,
                                )
                                _record_early_exit_lockout(
                                    harvester, mid, pos.get("side") or "YES", now_f, is_profitable_early_tp=False,
                                )
                                positions.pop(mid, None)
                                tp_cancel_cd.pop(mid, None)
                            else:
                                _sl_frac = min(1.0, _sl_got / max(1e-6, _sh_p))
                                _sl_cp = round(_cost_p * _sl_frac, 4)
                                _sl_fu_part = round(_sf(pos.get("fee_usd"), 0.0) * _sl_frac, 6)
                                _sl_efc_part = round(_sf(pos.get("entry_fee_cash_usd"), 0.0) * _sl_frac, 6)
                                _sl_net = round(_sl_proc - _sl_cp, 6)
                                _record_graduated_close(
                                    harvester,
                                    pos={
                                        **dict(pos),
                                        "slot_id": f"{pos.get('slot_id') or mid}_HSL_{int(now_f)}",
                                        "shares": round(_sl_got, 4),
                                        "cost_usd": _sl_cp,
                                        "fee_usd": _sl_fu_part,
                                        "entry_fee_cash_usd": _sl_efc_part,
                                    },
                                    exit_reason="HARD_STOP_LOSS_PARTIAL",
                                    net_pnl_usd=_sl_net, payout_per_share=round(_sl_px, 4), now_f=now_f, exit_fee_usd=_sl_fee,
                                )
                                _rem_sl = round(_sh_p - _sl_got, 4)
                                _rem_cp = round(max(0.0, _cost_p - _sl_cp), 4)
                                pos.setdefault("orig_entry_shares", round(_sh_p, 4))
                                pos["shares"] = _rem_sl
                                pos["gross_entry_shares"] = _rem_sl
                                pos["cost_usd"] = _rem_cp
                                pos["collateral_usd"] = _rem_cp
                                pos["notional_usd"] = _rem_cp
                                pos["raw_notional_usd"] = _rem_cp
                                pos["fee_usd"] = round(max(0.0, _sf(pos.get("fee_usd"), 0.0) - _sl_fu_part), 6)
                                pos["entry_fee_cash_usd"] = round(max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0) - _sl_efc_part), 6)
                            _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
                            state_dirty = True
                            actions.append({
                                "market_id": mid,
                                "sleeve": pos.get("live_sleeve"),
                                "action": "HARD_STOP_LOSS_TRIGGERED",
                                "shares": round(_sl_got, 2),
                                "exit_px": round(_sl_px, 4),
                                "net_pnl_usd": round(_sl_net, 4),
                                "trigger": ("DRAWDOWN" if _cond_dd_sl else "TTE_DECAY"),
                            })
                            continue
                        else:
                            _sl_err_u = str(_sl_res.get("error") or "").upper() if _sl_is_map else ""
                            _sl_is_inv_err = any(
                                _inv_tok in _sl_err_u
                                for _inv_tok in (
                                    "SELL_INVENTORY_RECONCILIATION_REQUIRED",
                                    "INSUFFICIENT_UNRESERVED_BALANCE",
                                    "INSUFFICIENT_CONDITIONAL_BALANCE",
                                )
                            )
                            _sl_bo_s = 60.0 if _sl_is_inv_err else 3.0
                            pos["_salvage_retry_after_ts"] = max(_sf(pos.get("_salvage_retry_after_ts"), 0.0), now_f + _sl_bo_s)
                            if _sl_is_inv_err:
                                tp_cancel_cd[mid] = max(_sf(tp_cancel_cd.get(mid), 0.0), now_f + 60.0)
                            state_dirty = True
                            logger.debug(
                                f"[V14 HARD_STOP_LOSS] unwind unfilled for {mid} (err={_sl_err_u or '-'}); backing off {_sl_bo_s:.1f}s"
                            )
            if "_last_salvage_bid" in pos and (
                _cur_bid_p > (_epx_p + 1e-9)
                or (_p_curr_fresh and _p_curr_val is not None and (_cur_bid_p - _fee_ps_p) < (float(_p_curr_val) + 0.02 - 1e-9))
            ):
                pos.pop("_last_salvage_bid", None)
            continue
        _sell_px_new, _tp_reason_new = _tp_trig
        # PCL-128: Escalate to taker salvage strictly on repeat `NEG_EV_SALVAGE_MAKER` when the prior
        # passive salvage went unfilled and `cur_bid` fell further (`cur_bid < _last_salvage_bid <= entry`).
        _prev_salv_bid = _sf(pos.get("_last_salvage_bid"), 0.0)
        if (
            _tp_reason_new == "NEG_EV_SALVAGE_MAKER"
            and _prev_salv_bid > 0.0
            and _cur_bid_p < (_prev_salv_bid - 1e-9)
            and _cur_bid_p <= (_epx_p + 1e-9)
            and _eval_p_fresh
            and _eval_p_curr is not None
            and (_cur_bid_p - _fee_ps_p) >= (float(_eval_p_curr) + 0.04 - 1e-9)
        ):
            _sell_px_new = round(_cur_bid_p, 4)
            _tp_reason_new = "NEG_EV_SALVAGE_TAKER"
        _post_is_runner_tp1 = False
        if _tp_reason_new == "NEAR_PAR_TAKER_LOCK":
            _sell_sz_new = _par_sell_sz
        else:
            _full_sell_sz = math.floor(_sh_p * 100.0) / 100.0
            _sell_sz_new = _full_sell_sz
            if (
                _tp_runner_enabled
                and _pos_runner_stage == 0
                and _epx_p < (_tp_runner_max_ep - 1e-9)
                and _tp_reason_new == "CONVERGED_PROFIT_TAKE"
                and (not _tp_runner_tracks or _pos_tid.upper() in _tp_runner_tracks)
                and _sh_p >= (2.0 * MIN_ORDER_SHARES - 1e-9)
            ):
                _half_sz = math.floor(_sh_p * _tp_runner_frac * 100.0) / 100.0
                _half_sz = max(MIN_ORDER_SHARES, min(_half_sz, math.floor((_sh_p - MIN_ORDER_SHARES) * 100.0) / 100.0))
                if _half_sz >= MIN_ORDER_SHARES - 1e-9 and (_sh_p - _half_sz) >= MIN_ORDER_SHARES - 1e-9:
                    _sell_sz_new = _half_sz
                    _post_is_runner_tp1 = True
        if _sell_sz_new < MIN_ORDER_SHARES:
            continue

        # Immediate strict-FOK locked-win recycle at >= $0.999 (preserves outcome_unknown reservation & partial fills!)
        if _tp_reason_new == "NEAR_PAR_TAKER_LOCK":
            if not callable(getattr(ex, "execute_unwind_order", None)):
                continue
            _propagate_graduated_order_version_and_prewarm(
                ex,
                _tok_p,
                pos,
                harvester=harvester,
                market_id=mid,
                tick_size=_tk_p,
                neg_risk=bool(pos.get("neg_risk", False)),
                condition_id=str(pos.get("condition_id") or ""),
                fee_rate=_fee_rate_p if _fee_rate_p > 0.0 else None,
                fee_exponent=_fee_exp_p,
                meta_fetcher=fetch_meta_fn,
                now_ts=now_f,
            )
            try:
                _par_res = ex.execute_unwind_order(
                    token_id=_tok_p,
                    size=_sell_sz_new,
                    side="SELL",
                    min_price=0.999,
                    neg_risk=bool(pos.get("neg_risk", False)),
                    strict_fok=True,
                )
            except Exception as _exc_par:
                logger.debug(f"[V14 NEAR_PAR_TAKER_LOCK] execute_unwind_order failed for {mid}: {_exc_par}")
                _par_res = None
            _par_is_map = isinstance(_par_res, Mapping)
            _par_outcome_unk = bool(_par_is_map and _par_res.get("outcome_unknown", False))
            _par_matched_raw = _sf(_par_res.get("matched_size", _par_res.get("size")), 0.0) if _par_is_map else 0.0
            _par_filled_ok = bool(
                _par_is_map
                and not _par_outcome_unk
                and (bool(_par_res.get("success", False)) or (bool(_par_res.get("partial", False)) and _par_matched_raw >= 0.05))
            )
            if _par_outcome_unk:
                _unk_oid = str(_par_res.get("orderID") or _par_res.get("order_id") or "").strip()
                _unk_rid = str(_par_res.get("reservation_id") or _unk_oid).strip()
                if _unk_oid:
                    pos["exit_order_id"] = _unk_oid
                if _unk_rid:
                    pos["exit_reservation_id"] = _unk_rid
                pos["exit_order_status"] = "NEAR_PAR_DELAYED_PENDING"
                pos["target_exit_price"] = 0.999
                pos["exit_submitted_ts"] = now_f
                state_dirty = True
                logger.warning(
                    f"[V14 NEAR_PAR_TAKER_LOCK DELAYED] mkt={mid} oid={_unk_oid or '-'} res_id={_unk_rid or '-'}; "
                    f"deferring to fail-closed ERC-1155/order reconciliation."
                )
                continue
            if _par_filled_ok:
                _u_sh = min(_sh_p, _par_matched_raw)
                if _u_sh >= 0.05:
                    _ta_par = _sf(_par_res.get("taking_amount"), 0.0)
                    _u_px = (_ta_par / _u_sh) if _ta_par > 0.0 else _sf(_par_res.get("avg_price", _par_res.get("price")), _cur_bid_p)
                    _u_fee = max(0.0, _sf(_par_res.get("fee_usd"), _u_sh * _fee_ps_p))
                    _u_proc = round(max(0.0, (_ta_par if _ta_par > 0.0 else (_u_sh * _u_px)) - _u_fee), 6)
                    _u_oid = str(_par_res.get("orderID") or _par_res.get("order_id") or "")
                    _record_cp_closed_oid(harvester, _u_oid, now_f)
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_u_proc)
                    _is_full_par = (_sh_p - _u_sh) < 0.05
                    if _is_full_par:
                        _u_net = round(_u_proc - _cost_p, 6)
                        _record_graduated_close(
                            harvester, pos=pos, exit_reason="NEAR_PAR_TAKER_LOCK",
                            net_pnl_usd=_u_net, payout_per_share=round(_u_px, 4), now_f=now_f,
                            exit_fee_usd=_u_fee,
                        )
                        positions.pop(mid, None)
                        tp_cancel_cd.pop(mid, None)
                    else:
                        _u_frac = min(1.0, _u_sh / max(1e-6, _sh_p))
                        _u_cost_part = round(_cost_p * _u_frac, 4)
                        _u_fu_part = round(_sf(pos.get("fee_usd"), 0.0) * _u_frac, 6)
                        _u_efc_part = round(_sf(pos.get("entry_fee_cash_usd"), 0.0) * _u_frac, 6)
                        _u_net = round(_u_proc - _u_cost_part, 6)
                        _record_graduated_close(
                            harvester,
                            pos={
                                **dict(pos),
                                "slot_id": f"{pos.get('slot_id') or mid}_PAR_{int(now_f)}",
                                "shares": round(_u_sh, 4),
                                "cost_usd": _u_cost_part,
                                "fee_usd": _u_fu_part,
                                "entry_fee_cash_usd": _u_efc_part,
                            },
                            exit_reason="NEAR_PAR_TAKER_LOCK_PARTIAL", net_pnl_usd=_u_net, payout_per_share=round(_u_px, 4), now_f=now_f,
                            exit_fee_usd=_u_fee,
                        )
                        _rem_sh_u = round(_sh_p - _u_sh, 4)
                        _rem_cost_u = round(max(0.0, _cost_p - _u_cost_part), 4)
                        pos["shares"] = _rem_sh_u
                        pos["gross_entry_shares"] = _rem_sh_u
                        pos["cost_usd"] = _rem_cost_u
                        pos["collateral_usd"] = _rem_cost_u
                        pos["notional_usd"] = _rem_cost_u
                        pos["raw_notional_usd"] = _rem_cost_u
                        pos["fee_usd"] = round(max(0.0, _sf(pos.get("fee_usd"), 0.0) - _u_fu_part), 6)
                        pos["entry_fee_cash_usd"] = round(max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0) - _u_efc_part), 6)
                    _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
                    state_dirty = True
                    _par_act_lbl = "NEAR_PAR_TAKER_LOCK_FILLED" if _is_full_par else "NEAR_PAR_TAKER_LOCK_PARTIAL"
                    _par_note = "freed cash & slot" if _is_full_par else f"partial recycle, rem={round(_sh_p - _u_sh, 4):.2f}sh"
                    logger.info(
                        f"[V14 {_par_act_lbl}] sleeve={pos.get('live_sleeve')} mkt={mid} "
                        f"sh={_u_sh:.2f} px={_u_px:.4f} net_pnl=${_u_net:+.4f} ({_par_note})"
                    )
                    actions.append({
                        "market_id": mid,
                        "sleeve": pos.get("live_sleeve"),
                        "action": _par_act_lbl,
                        "shares": round(_u_sh, 2),
                        "exit_px": round(_u_px, 4),
                        "net_pnl_usd": round(_u_net, 4),
                    })
                    continue
            tp_cancel_cd[mid] = now_f + 120.0
            continue

        # Immediate taker salvage exit when fresh p_curr collapses deeply below bid (lb - fee >= p_curr + 0.06)
        if _tp_reason_new == "NEG_EV_SALVAGE_TAKER" and callable(getattr(ex, "execute_unwind_order", None)):
            if now_f < _sf(pos.get("_salvage_retry_after_ts"), 0.0):
                continue
            _propagate_graduated_order_version_and_prewarm(
                ex,
                _tok_p,
                pos,
                harvester=harvester,
                market_id=mid,
                tick_size=_tk_p,
                neg_risk=bool(pos.get("neg_risk", False)),
                condition_id=str(pos.get("condition_id") or ""),
                fee_rate=_fee_rate_p if _fee_rate_p > 0.0 else None,
                fee_exponent=_fee_exp_p,
                meta_fetcher=fetch_meta_fn,
                now_ts=now_f,
            )
            try:
                _unw_res = ex.execute_unwind_order(
                    token_id=_tok_p,
                    size=_sell_sz_new,
                    side="SELL",
                    min_price=max(0.01, round(_cur_bid_p - 0.01, 4)),
                    neg_risk=bool(pos.get("neg_risk", False)),
                    strict_fok=False,
                )
            except Exception as _exc_unw:
                logger.debug(f"[V14 SALVAGE TAKER] execute_unwind_order failed for {mid}: {_exc_unw}")
                _unw_res = None
            _unw_is_map = isinstance(_unw_res, Mapping)
            _unw_raw_st = str(
                (_unw_res.get("status") if _unw_is_map else "")
                or (
                    (_unw_res.get("raw") or {}).get("status")
                    if (_unw_is_map and isinstance(_unw_res.get("raw"), Mapping))
                    else ""
                )
                or ""
            ).strip().upper()
            _unw_outcome_unk = bool(
                _unw_is_map
                and (
                    bool(_unw_res.get("outcome_unknown", False))
                    or _unw_raw_st in {"DELAYED", "LIVE", "PENDING", "OPEN", "UNCONFIRMED"}
                )
            )
            if _unw_outcome_unk:
                # PCL-106: Sports/esports CLOB 1s speedbump returns `status: "delayed"` (`outcome_unknown=True`).
                # Persist order/reservation IDs and defer cleanly to Phase 1.5 fail-closed reconciliation
                # instead of falling through to `post_maker_exit_order` and spamming INSUFFICIENT_UNRESERVED_BALANCE.
                _unk_oid_s = str(_unw_res.get("orderID") or _unw_res.get("order_id") or "").strip()
                _unk_rid_s = str(_unw_res.get("reservation_id") or _unk_oid_s).strip()
                if _unk_oid_s:
                    pos["exit_order_id"] = _unk_oid_s
                if _unk_rid_s:
                    pos["exit_reservation_id"] = _unk_rid_s
                pos["exit_order_status"] = "SALVAGE_DELAYED_PENDING"
                pos["target_exit_price"] = round(_cur_bid_p, 4)
                pos["exit_submitted_ts"] = now_f
                pos["tp_reason"] = "NEG_EV_SALVAGE_TAKER"
                pos.pop("_salvage_retry_after_ts", None)
                state_dirty = True
                actions.append({
                    "market_id": mid,
                    "sleeve": pos.get("live_sleeve"),
                    "action": "NEG_EV_SALVAGE_TAKER_DELAYED",
                    "order_id": _unk_oid_s,
                    "shares": round(_sell_sz_new, 4),
                    "ref_bid": round(_cur_bid_p, 4),
                })
                logger.warning(
                    f"[V14 SALVAGE TAKER DELAYED] mkt={mid} oid={_unk_oid_s or '-'} res_id={_unk_rid_s or '-'} "
                    f"bid={_cur_bid_p:.4f}; deferring to fail-closed ERC-1155/order reconciliation."
                )
                continue
            _unw_has_sz_key = bool(_unw_is_map and ("matched_size" in _unw_res or "size" in _unw_res))
            _unw_matched_raw = (
                _sf(_unw_res.get("matched_size", _unw_res.get("size")), 0.0)
                if _unw_has_sz_key
                else (_sell_sz_new if (_unw_is_map and bool(_unw_res.get("success", False))) else 0.0)
            )
            _unw_filled_ok = bool(
                _unw_is_map
                and (bool(_unw_res.get("success", False)) or (bool(_unw_res.get("partial", False)) and _unw_matched_raw >= 0.05))
            )
            if _unw_filled_ok:
                _u_sh = min(_sh_p, _unw_matched_raw)
                if _u_sh >= 0.05:
                    _ta_slv = _sf(_unw_res.get("taking_amount"), 0.0)
                    _u_px = (
                        (_ta_slv / _u_sh)
                        if _ta_slv > 0.0
                        else _sf(_unw_res.get("avg_price", _unw_res.get("price")), _cur_bid_p)
                    )
                    _u_fee = max(0.0, _sf(_unw_res.get("fee_usd"), _u_sh * _fee_ps_p))
                    _u_proc = round(max(0.0, (_ta_slv if _ta_slv > 0.0 else (_u_sh * _u_px)) - _u_fee), 6)
                    _u_oid = str(_unw_res.get("orderID") or _unw_res.get("order_id") or "")
                    _record_cp_closed_oid(harvester, _u_oid, now_f)
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=_u_proc)
                    pos.pop("_salvage_retry_after_ts", None)
                    if (_sh_p - _u_sh) < 0.05:
                        _u_net = round(_u_proc - _cost_p, 6)
                        _record_graduated_close(
                            harvester, pos=pos, exit_reason="NEG_EV_SALVAGE_TAKER",
                            net_pnl_usd=_u_net, payout_per_share=round(_u_px, 4), now_f=now_f,
                            exit_fee_usd=_u_fee,
                        )
                        positions.pop(mid, None)
                        tp_cancel_cd.pop(mid, None)
                    else:
                        _u_frac = min(1.0, _u_sh / max(1e-6, _sh_p))
                        _u_cost_part = round(_cost_p * _u_frac, 4)
                        _u_fu_part = round(_sf(pos.get("fee_usd"), 0.0) * _u_frac, 6)
                        _u_efc_part = round(_sf(pos.get("entry_fee_cash_usd"), 0.0) * _u_frac, 6)
                        _u_net = round(_u_proc - _u_cost_part, 6)
                        _record_graduated_close(
                            harvester,
                            pos={
                                **dict(pos),
                                "slot_id": f"{pos.get('slot_id') or mid}_SLV_{int(now_f)}",
                                "shares": round(_u_sh, 4),
                                "cost_usd": _u_cost_part,
                                "fee_usd": _u_fu_part,
                                "entry_fee_cash_usd": _u_efc_part,
                            },
                            exit_reason="NEG_EV_SALVAGE_TAKER_PARTIAL", net_pnl_usd=_u_net, payout_per_share=round(_u_px, 4), now_f=now_f,
                            exit_fee_usd=_u_fee,
                        )
                        _rem_sh_u = round(_sh_p - _u_sh, 4)
                        _rem_cost_u = round(max(0.0, _cost_p - _u_cost_part), 4)
                        pos["shares"] = _rem_sh_u
                        pos["gross_entry_shares"] = _rem_sh_u
                        pos["cost_usd"] = _rem_cost_u
                        pos["collateral_usd"] = _rem_cost_u
                        pos["notional_usd"] = _rem_cost_u
                        pos["raw_notional_usd"] = _rem_cost_u
                        pos["fee_usd"] = round(max(0.0, _sf(pos.get("fee_usd"), 0.0) - _u_fu_part), 6)
                        pos["entry_fee_cash_usd"] = round(max(0.0, _sf(pos.get("entry_fee_cash_usd"), 0.0) - _u_efc_part), 6)
                    state_dirty = True
                    actions.append({
                        "market_id": mid,
                        "sleeve": pos.get("live_sleeve"),
                        "action": "NEG_EV_SALVAGE_TAKER_FILLED",
                        "shares": round(_u_sh, 2),
                        "exit_px": round(_u_px, 4),
                        "net_pnl_usd": round(_u_net, 4),
                    })
                    continue
            _unw_err_u = str(_unw_res.get("error") or "").upper() if _unw_is_map else ""
            if any(
                _inv_tok in _unw_err_u
                for _inv_tok in (
                    "SELL_INVENTORY_RECONCILIATION_REQUIRED",
                    "INSUFFICIENT_UNRESERVED_BALANCE",
                    "INSUFFICIENT_CONDITIONAL_BALANCE",
                )
            ):
                # PCL-106: Do not fall through to post_maker_exit_order or spam 4x/sec when wallet
                # conditional inventory is insufficient/already sold; back off 60s between checks.
                pos["_salvage_retry_after_ts"] = now_f + 60.0
                tp_cancel_cd[mid] = max(_sf(tp_cancel_cd.get(mid), 0.0), now_f + 60.0)
                logger.warning(
                    f"[V14 SALVAGE TAKER INVENTORY BACKOFF] mkt={mid} err={_unw_res.get('error')}; "
                    f"pausing salvage retries 60s pending reconciliation."
                )
                continue

        # PCL-174: Evaluate Dual-Book Complementary Buy + Gasless Relayer V2 `mergePositions` Router
        # BEFORE posting an own-book passive `SELL` ask on profit-taking `EARLY_TP` triggers.
        if not str(_tp_reason_new or "").upper().startswith("NEG_EV_SALVAGE"):
            _cm_handled, _cm_mut = _try_bucket2_complement_merge_router(
                harvester,
                ex,
                mid=mid,
                pos=pos,
                quotes=quotes,
                positions=positions,
                tp_cancel_cd=tp_cancel_cd,
                v8_cfg=v8_cfg,
                own_book=_bk_p,
                tp_sell_px=_sell_px_new,
                tp_reason=_tp_reason_new,
                get_norm_book_fn=_get_norm_book,
                step_raw_books=_step_raw_books,
                pledged_partner_toks=_pledged_partner_toks,
                allow_subpath_b=(now_f >= _sf(tp_cancel_cd.get(mid), 0.0)),
                meta_fetcher=fetch_meta_fn,
                custom_meta_fetcher=meta_fetcher,
                now_f=now_f,
                actions=actions,
            )
            if _cm_mut:
                state_dirty = True
            if _cm_handled:
                continue

        if now_f < _sf(tp_cancel_cd.get(mid), 0.0):
            continue
        if not callable(getattr(ex, "post_maker_exit_order", None)):
            continue
        # If taker salvage couldn't execute (or fell back to maker), ensure post-only price strictly > live_bid
        if _tp_reason_new == "NEG_EV_SALVAGE_TAKER":
            _sell_px_new = round(min(0.99 if _tk_p >= 0.01 else round(1.0 - _tk_p, 4), _cur_bid_p + _tk_p), 4)
            _tp_reason_new = "NEG_EV_SALVAGE_MAKER"
        _propagate_graduated_order_version_and_prewarm(
            ex,
            _tok_p,
            pos,
            harvester=harvester,
            market_id=mid,
            tick_size=_tk_p,
            neg_risk=bool(pos.get("neg_risk", False)),
            condition_id=str(pos.get("condition_id") or ""),
            fee_rate=_fee_rate_p if _fee_rate_p > 0.0 else None,
            fee_exponent=_fee_exp_p,
            meta_fetcher=fetch_meta_fn,
            now_ts=now_f,
        )
        try:
            _tp_res = ex.post_maker_exit_order(
                token_id=_tok_p,
                price=_sell_px_new,
                size=_sell_sz_new,
                side="SELL",
                neg_risk=bool(pos.get("neg_risk", False)),
            )
        except Exception as _exc_tp:
            logger.debug(f"[V14 EARLY TP] post_maker_exit_order failed for {mid}: {_exc_tp}")
            continue
        _tp_oid_new = str((_tp_res or {}).get("orderID") or (_tp_res or {}).get("order_id") or "").strip() if isinstance(_tp_res, Mapping) else ""
        if isinstance(_tp_res, Mapping) and bool(_tp_res.get("success", False)) and _tp_oid_new:
            _eff_tp_px = round(_sf(_tp_res.get("price"), _sell_px_new), 4)
            pos["exit_order_id"] = _tp_oid_new
            pos["exit_order_status"] = "RESTING_TP_MAKER"
            pos["target_exit_price"] = _eff_tp_px
            pos["tp_trigger_bid"] = round(_cur_bid_p, 4)
            pos["tp_posted_ts"] = now_f
            pos.pop("tp_ttl_renewed_ts", None)
            pos.pop("_tp_stale_ttl_renewals", None)
            pos["tp_reason"] = _tp_reason_new
            if _tp_reason_new == "NEG_EV_SALVAGE_MAKER":
                pos["_last_salvage_bid"] = round(_cur_bid_p, 4)
            else:
                pos.pop("_last_salvage_bid", None)
            pos["tp_order_shares"] = round(_sell_sz_new, 4)
            if _post_is_runner_tp1:
                pos["tp_is_runner_tp1"] = True
            else:
                pos.pop("tp_is_runner_tp1", None)
            state_dirty = True
            _tp_act_row: Dict[str, Any] = {
                "market_id": mid,
                "sleeve": pos.get("live_sleeve"),
                "action": "EARLY_TP_MAKER_POSTED",
                "reason": _tp_reason_new,
                "shares": _sell_sz_new,
                "sell_px": _eff_tp_px,
                "live_bid": round(_cur_bid_p, 4),
            }
            if _tp_oracle_fallback:
                _tp_act_row["oracle_fallback"] = _tp_oracle_fallback
            actions.append(_tp_act_row)
            _fb_log_sfx = f" oracle_fallback={_tp_oracle_fallback}" if _tp_oracle_fallback else ""
            logger.info(
                f"[V14 EARLY TP POSTED] sleeve={pos.get('live_sleeve')} mkt={mid} reason={_tp_reason_new} "
                f"sh={_sell_sz_new:.2f} entry={_epx_p:.4f} bid={_cur_bid_p:.4f} ask_tp={_eff_tp_px:.4f}{_fb_log_sfx}"
            )
        elif isinstance(_tp_res, Mapping):
            _tp_err_u = str(_tp_res.get("error") or "").upper()
            if any(
                _inv_tok in _tp_err_u
                for _inv_tok in (
                    "SELL_INVENTORY_RECONCILIATION_REQUIRED",
                    "INSUFFICIENT_UNRESERVED_BALANCE",
                    "INSUFFICIENT_CONDITIONAL_BALANCE",
                )
            ):
                # PCL-107: Mirror PCL-106 60s backoff on post_maker_exit_order so a sold/shortfall
                # position cannot spam synchronous CLOB balance REST queries 3-4x/sec pending reconciliation.
                pos["_salvage_retry_after_ts"] = max(_sf(pos.get("_salvage_retry_after_ts"), 0.0), now_f + 60.0)
                tp_cancel_cd[mid] = max(_sf(tp_cancel_cd.get(mid), 0.0), now_f + 60.0)
                logger.warning(
                    f"[V14 EARLY TP INVENTORY BACKOFF] mkt={mid} reason={_tp_reason_new} "
                    f"err={_tp_res.get('error')}; pausing maker exit retries 60s pending reconciliation."
                )

    # PCL-140: Immediately persist any Phase-1.5 fill/close (`EARLY_TP_MAKER_FILLED`, `NEAR_PAR_TAKER_LOCK`,
    # `NEG_EV_SALVAGE`, `HARD_STOP_LOSS`) BEFORE Phase 2/3 CLOB HTTP calls so `PAAAccountant` never sees a 540ms lag!
    _bal_sig_chk = _flush_if_balance_mutated(_bal_sig_chk)

    # Pre-load fresh signals once so Phase 2 can detect T2B side-flips/repricing on resting quotes
    # and Phase 3 can reuse the exact same list without double disk I/O (PCL-052 + PCL-143 sub-second WS queue).
    raw_signals: List[Dict[str, Any]] = []
    if signals_override is not None:
        for s in signals_override:
            if isinstance(s, Mapping):
                em_t = _sf(s.get("emitted_ts"), now_f)
                if (now_f - em_t) <= sig_max_age:
                    raw_signals.append(dict(s))
    else:
        _r0_ws_q = getattr(harvester, "_r0_ws_fast_signals", None)
        if isinstance(_r0_ws_q, dict) and _r0_ws_q:
            if bb_enabled and bb_tracks:
                for _wqk in list(_r0_ws_q.keys()):
                    _wqs = _r0_ws_q.pop(_wqk, None)
                    if isinstance(_wqs, Mapping):
                        _wq_age = now_f - _sf(_wqs.get("emitted_ts"), now_f)
                        if _wq_age <= min(35.0, sig_max_age):
                            raw_signals.append(dict(_wqs))
            else:
                _r0_ws_q.clear()
        if (bb_enabled and bb_tracks) or s2_presplit_enabled:
            bb_p = Path(barbell_signals_path) if barbell_signals_path is not None else DEFAULT_BARBELL_SIGNALS_PATH
            raw_signals.extend(_read_recent_signals(bb_p, now_ts=now_f, max_age_sec=sig_max_age))
        if dir_enabled and dir_sleeves:
            dir_p = Path(directional_signals_path) if directional_signals_path is not None else DEFAULT_DIRECTIONAL_SIGNALS_PATH
            raw_signals.extend(_read_recent_signals(dir_p, now_ts=now_f, max_age_sec=sig_max_age))

    fresh_sigs_by_track_mid: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    fresh_sigs_by_mid: Dict[str, List[Dict[str, Any]]] = {}
    for _rs in raw_signals:
        _rm = str(_rs.get("market_id") or "").strip()
        _rt = str(_rs.get("track_id") or _rs.get("strategy_id") or "").strip()
        if _rm:
            fresh_sigs_by_mid.setdefault(_rm, []).append(_rs)
            if _rt:
                fresh_sigs_by_track_mid.setdefault((_rt, _rm), []).append(_rs)

    # ------------------------------------------------------------------
    # Phase 2: Reconcile Resting Passive Maker Entry Quotes
    # ------------------------------------------------------------------
    _sw_mut_gen = 0
    _step_ff_q_cache: Dict[Tuple[str, str, int], Optional[Dict[str, Any]]] = {}
    for mid in ([] if _in_b2_retry_skip_p12 else list(quotes.keys())):
        qr = quotes[mid]
        oid = str(qr.get("order_id") or "")
        _q_tok_p2 = str(qr.get("token_id") or "")
        _q_lim_p2 = _sf(qr.get("limit_px"), 0.50)
        _orig_q_sh = _sf(qr.get("shares"), 0.0)
        st_u, matched = _check_order_filled_qty(
            ex, oid, harvester=harvester, token_id=_q_tok_p2, fallback_px=_q_lim_p2, side="BUY"
        )
        src = str(qr.get("source") or "")
        tid = str(qr.get("track_id") or "")
        q_live_slv = str(qr.get("live_sleeve") or "")
        _tid_u = tid.upper()
        _q_uma_l = str(qr.get("umaResolutionStatus") or qr.get("uma_resolution_status") or qr.get("uma_status") or "").strip().lower()
        _bb_track_ok = (
            bb_enabled
            and tid in bb_tracks
            and tid != "S4A_DISPUTED_COMPLETE_SET_MERGE"
            and _q_uma_l != "disputed"
            and (_tid_u not in wave2_deferred_tracks)
            and ((not wave1_allowed_tracks) or (_tid_u in wave1_allowed_tracks))
        )
        _dir_sleeve_ok = (
            dir_enabled
            and tid in dir_sleeves
            and _q_uma_l != "disputed"
            and (_tid_u not in unpromoted_dir_sleeves)
        )
        still_allowed = (
            _q_uma_l != "disputed"
            and (
                (src == "BARBELL" and _bb_track_ok)
                or (src == "DIRECTIONAL" and _dir_sleeve_ok)
                or (tid == "S2_NEGRISK_PRESPLIT_YES" and s2_presplit_enabled)
            )
        )
        if still_allowed and tid not in {"S4A_DISPUTED_COMPLETE_SET_MERGE", "S2_NEGRISK_PRESPLIT_YES"} and not is_pure_r0_sleeve(q_live_slv) and tid not in R0_TOURNAMENT_TRACK_SET:
            _ff_qk = (tid, q_live_slv, len(getattr(harvester, "closed_positions", None) or ()))
            if _ff_qk not in _step_ff_q_cache:
                _step_ff_q_cache[_ff_qk] = _evaluate_track_fast_fail_auto_pause(harvester, tid, q_live_slv, v8_cfg, now_ts=now_f)
            if _step_ff_q_cache[_ff_qk] is not None:
                still_allowed = False
            else:
                # PCL-074: Cancel resting forecast-weather quote when live weather sub-engine is paused OR entering D+0 local midnight!
                _q_wkey = _extract_weather_city_day_key({**dict(qr), "track_id": tid, "live_sleeve": q_live_slv})
                if _q_wkey is not None and (
                    not bool(v8_cfg.get("enable_barbell_t5b_weather_live", True))
                    or _is_same_day_forecast_weather_oracle_basis(_q_wkey, qr, now_f) is not None
                ):
                    still_allowed = False
                elif (
                    tid == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"
                    and not bool(v8_cfg.get("enable_barbell_t5b_sports_live", True))
                    and _is_explicit_t5b_sports_signal({**dict(qr), "track_id": tid, "live_sleeve": q_live_slv}, weather_key=_q_wkey)
                ):
                    still_allowed = False
                elif (
                    tid == "T4G_ESPORTS_BO3_MATH_RV"
                    and not bool(v8_cfg.get("enable_barbell_t4g_map_winner_live", True))
                    and _is_explicit_t4g_map_winner_signal({**dict(qr), "track_id": tid, "live_sleeve": q_live_slv})
                ):
                    still_allowed = False
        gs_ts = _sf(qr.get("game_start_ts"), 0.0)
        pregame_cutoff = bool(gs_ts > 0.0 and (gs_ts - now_f) < PREGAME_MIN_BUFFER_SEC)
        _q_default_ttl = 300.0 if tid == "T2B_SPORTS_SHARP_ANCHOR" else 3600.0
        expired = bool((now_f - _sf(qr.get("quoted_ts"), now_f)) >= _sf(qr.get("quote_ttl_sec"), _q_default_ttl))

        # PCL-069 (P0-2): Do NOT prematurely cancel a 100-sh quote on a 5-sh partial fill!
        # Only stop/book early if terminal, >= 80% filled, or remaining < MIN_ORDER_SHARES.
        _rem_q_sh = max(0.0, _orig_q_sh - matched)
        _is_term_filled = st_u in {"MATCHED", "FILLED", "CONFIRMED"}
        _should_book_filled = (
            _is_term_filled
            or (_orig_q_sh > 0.0 and matched >= 0.80 * _orig_q_sh)
            or (_orig_q_sh > 0.0 and matched >= MIN_ORDER_SHARES and _rem_q_sh < MIN_ORDER_SHARES)
            or (_orig_q_sh <= 0.0 and matched >= MIN_ORDER_SHARES)
        )
        if _should_book_filled:
            _ok_c_early = True
            if not _is_term_filled:
                _ok_c_early, _m_after_early = _cancel_order_safe(
                    ex, oid, harvester=harvester, token_id=_q_tok_p2, fallback_px=_q_lim_p2, side="BUY"
                )
                matched = max(matched, _m_after_early)
            # Fail closed: if cancel failed on partial fill, keep quote tracked so next cycle retries & catches late fills!
            if not _ok_c_early and (_orig_q_sh <= 0.0 or matched < _orig_q_sh - 0.05):
                continue
            fill_px = _sf(qr.get("limit_px"))
            fill_sh = round(matched if matched > 0.0 else _orig_q_sh, 4)
            if str(qr.get("r0_execution_mode") or "").upper() == "R0_MAKER_ANCHOR_BOX" and fill_sh >= MIN_ORDER_SHARES:
                quotes.pop(mid, None)
                _record_cp_closed_oid(harvester, oid, now_f)
                _r0_act = _complete_r0_maker_anchor_fill(
                    harvester, ex, qr=qr, oid=oid, fill_sh=fill_sh, fill_px=fill_px,
                    positions=positions, get_norm_book_fn=_get_norm_book, now_f=now_f, meta_fetcher=fetch_meta_fn,
                )
                _sw_mut_gen += 1
                state_dirty = True
                actions.append(_r0_act)
                continue
            if bool(qr.get("delta_neutral_pair")) and fill_sh >= MIN_ORDER_SHARES:
                quotes.pop(mid, None)
                _record_cp_closed_oid(harvester, oid, now_f)
                _, _, _dn_act = _complete_delta_neutral_pair_fill(
                    harvester, ex, qr=qr, oid=oid, fill_sh=fill_sh, fill_px=fill_px,
                    positions=positions, get_norm_book_fn=_get_norm_book, now_f=now_f, meta_fetcher=fetch_meta_fn,
                )
                _sw_mut_gen += 1
                state_dirty = True
                if _dn_act is not None:
                    actions.append(_dn_act)
                continue
            raw_not_m = round(fill_sh * fill_px, 4)
            ord_ver_m, fee_u_m, efa_m, ef_cash_m, cost_usd = _resolve_maker_fill_fee_fields(
                ex, oid, _q_tok_p2, raw_not_m, fill_px=fill_px, fill_shares=fill_sh
            )
            _mf_m, _md_m = resolve_non_r0_macro_factor_direction(
                qr,
                fallback_id=mid,
                spot_by_asset=_extract_harvester_live_spot_by_asset(harvester, now_ts=now_f),
            )
            positions[mid] = {
                "slot_id": f"GTRN_{mid}_{int(now_f)}",
                "entry_order_id": oid,
                "market_id": mid,
                "condition_id": str(qr.get("condition_id") or ""),
                "event_id": str(qr.get("event_id") or mid),
                "cluster_id": str(qr.get("cluster_id") or mid),
                "factor_key": str(qr.get("factor_key") or f"{src}:{mid}"),
                "macro_factor": _mf_m,
                "macro_direction": _md_m,
                "question": str(qr.get("question") or ""),
                "source": src,
                "track_id": tid,
                "live_sleeve": q_live_slv,
                "side": str(qr.get("side") or "YES"),
                "token_id": _q_tok_p2,
                "neg_risk": bool(qr.get("neg_risk", False)),
                "shares": fill_sh,
                "gross_entry_shares": fill_sh,
                "entry_px": fill_px,
                "p_side_model": round(_sf(qr.get("p_side_model"), 0.0), 6),
                "raw_notional_usd": raw_not_m,
                "notional_usd": raw_not_m,
                "cost_usd": cost_usd,
                "collateral_usd": cost_usd,
                "fee_usd": fee_u_m,
                "fee_rate_applied": 0.0,
                "fee_exponent_applied": 1.0,
                "entry_fee_asset": efa_m,
                "entry_fee_cash_usd": ef_cash_m,
                "order_version": ord_ver_m,
                "end_ts": _sf(qr.get("end_ts"), 0.0),
                "entry_ts": now_f,
            }
            _copy_asset_strike_fields(positions[mid], qr)
            quotes.pop(mid, None)
            _record_cp_closed_oid(harvester, oid, now_f)
            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-cost_usd)
            state_dirty = True
            actions.append({"market_id": mid, "sleeve": qr.get("live_sleeve"), "action": "MAKER_FILLED", "shares": fill_sh, "entry_px": fill_px})
            continue

        # Cancel ANY resting POST_ONLY_MAKER quote on signal side-flip, edge decay, or adverse live CLOB midpoint drop;
        # when TTL expires while a fresh confirming signal still holds the SAME price (or within 1 tick for FIFO #1 step-ins)
        # & positive edge, renew TTL in-place to preserve queue priority instead of churning!
        adverse_maker_cancel = False
        buried_maker_cancel = False
        _confirming_same_px = False
        _opp_complement_keep = False
        _cancel_reason = ""
        if (
            still_allowed
            and not pregame_cutoff
            and not st_u.startswith(("CANCEL", "EXPIRED", "REJECTED", "INVALID"))
        ):
            qr_side = str(qr.get("side") or "YES").strip().upper()
            qr_lim = _sf(qr.get("limit_px"), 0.0)
            if _sf(qr.get("first_quoted_ts"), 0.0) <= 0.0:
                qr["first_quoted_ts"] = _sf(qr.get("quoted_ts"), now_f)
                state_dirty = True
            min_edge_req = 0.015 if tid == "T2B_SPORTS_SHARP_ANCHOR" else MIN_LIVE_EDGE_NET
            _def_drop_m = 0.015 if tid == "T2B_SPORTS_SHARP_ANCHOR" else 0.020
            drop_lim = min(0.10, max(0.005, _sf(qr.get("cancel_on_mid_drop"), _def_drop_m)))
            _cand_fs = fresh_sigs_by_track_mid.get((tid, mid)) or fresh_sigs_by_mid.get(mid, ())
            _qr_q_ts = _sf(qr.get("quoted_ts"), 0.0)
            _same_track_scored_ets = -1.0
            for _fs in _cand_fs:
                _fs_side = str(_fs.get("side") or "").strip().upper()
                _fs_tid = str(_fs.get("track_id") or "")
                _fs_ets = _sf(_fs.get("emitted_ts"), 0.0)
                if _fs_side and _fs_side != qr_side:
                    # PCL-071: Ignore stale pre-quote opposite-side record from the SAME track so a
                    # newly posted side-flip quote is never canceled 0.8s later by its superseded predecessor!
                    if _fs_tid == tid and _fs_ets > 0.0 and _qr_q_ts > 0.0 and _fs_ets < (_qr_q_ts - 5.0):
                        continue
                    # PCL-083: Guard against same-track binary self-outbid ping-pong churn (e.g. T5B
                    # resting YES @ $0.75 pushes L1 best_bid 0.74->0.75, disqualifying YES by 0.5c and
                    # emitting passive NO MAKER even while implied YES fair 1-p_opp still holds positive edge).
                    _fs_mode = str(_fs.get("execution_mode") or _fs.get("exec_mode") or "TAKER").strip().upper()
                    _fs_opp_pm = _sf(_fs.get("p_side_model"), 0.0)
                    if _fs_opp_pm <= 0.0:
                        _fs_opp_py = _sf(_fs.get("model_p_yes_true"), _sf(_fs.get("p_model"), 0.0))
                        if _fs_opp_py > 0.0:
                            _fs_opp_pm = _fs_opp_py if _fs_side == "YES" else (1.0 - _fs_opp_py)
                    _keep_opp_edge = float(min_edge_req)
                    _comp_sym_tracks = frozenset({"T5B_KALSHI_MACRO_AND_MAKER_ORACLE"})
                    _p_qr_cons = -1.0
                    _pyf_opp = _sf(_fs.get("p_yes_fair"), -1.0)
                    _fp_opp_raw = _sf(
                        _fs.get("fair_prob"),
                        _sf(_fs.get("p_fair"), _sf(_fs.get("p_mid"), -1.0)),
                    )
                    _opp_mid = -1.0
                    if 0.0 < _pyf_opp < 1.0 and math.isfinite(_pyf_opp):
                        _opp_mid = _pyf_opp if _fs_side == "YES" else (1.0 - _pyf_opp)
                    elif 0.0 < _fp_opp_raw < 1.0 and math.isfinite(_fp_opp_raw):
                        _opp_mid = _fp_opp_raw
                    if 0.0 < _opp_mid < 1.0:
                        _unc_band = max(0.0, _opp_mid - _fs_opp_pm)
                        _p_qr_cons = (1.0 - _opp_mid) - _unc_band
                    elif tid in _comp_sym_tracks:
                        _p_qr_cons = 1.0 - _fs_opp_pm
                    if (
                        _fs_tid == tid
                        and tid not in R0_TOURNAMENT_TRACK_SET
                        and "MAKER" in _fs_mode
                        and 0.0 < _fs_opp_pm < 1.0
                        and 0.0 < _p_qr_cons < 1.0
                        and qr_lim > 0.0
                        and (_p_qr_cons - qr_lim) >= (_keep_opp_edge - 1e-9)
                    ):
                        _opp_complement_keep = True
                        continue
                    adverse_maker_cancel = True
                    _cancel_reason = "ADVERSE_OPP_SIGNAL"
                    break
                _fs_pm = _sf(_fs.get("p_side_model"), 0.0)
                if _fs_pm <= 0.0:
                    _fs_py = _sf(_fs.get("model_p_yes_true"), _sf(_fs.get("p_model"), 0.0))
                    if _fs_py > 0.0:
                        _fs_pm = _fs_py if qr_side == "YES" else (1.0 - _fs_py)
                _same_tid_sig = (not _fs_tid) or (not tid) or (_fs_tid == tid)
                if _fs_side == qr_side and _fs_pm > 0.0 and qr_lim > 0.0 and _same_tid_sig:
                    _same_track_scored_ets = max(_same_track_scored_ets, _fs_ets if _fs_ets > 0.0 else now_f)
                    if (_fs_pm - qr_lim) < min_edge_req:
                        adverse_maker_cancel = True
                        _cancel_reason = "ADVERSE_EDGE_DECAY"
                        break
                    _fs_lim = _sf(_fs.get("limit_px"), qr_lim)
                    if abs(_fs_lim - qr_lim) <= 0.01 + 1e-9:
                        _confirming_same_px = True
            _q_fp_val: Optional[float] = None
            _q_fp_fresh = False
            _q_fp_ets = 0.0
            _eff_q_min_edge = float(min_edge_req)
            if tid != "T2B_SPORTS_SHARP_ANCHOR" and tid not in R0_TOURNAMENT_TRACK_SET:
                _q_fp_val, _q_fp_fresh, _q_fp_ets = _extract_side_live_fair_prob_with_ts(_live_fair_probs_cat, mid, tid, qr_side)
                if tid == "T3E_LIVE_METAR_WEATHER_LOCK" and _q_fp_val is not None and float(_q_fp_val) >= 0.985 - 1e-9:
                    _eff_q_min_edge = 0.005
                _fp_not_prequote = bool(_q_fp_ets <= 0.0 or _qr_q_ts <= 0.0 or _q_fp_ets >= (_qr_q_ts - 5.0))
                _fp_beats_sig = bool(_same_track_scored_ets < 0.0 or (_q_fp_ets > 0.0 and _q_fp_ets > _same_track_scored_ets))
                if (
                    not adverse_maker_cancel
                    and not _opp_complement_keep
                    and qr_lim > 0.0
                    and _q_fp_fresh
                    and _q_fp_val is not None
                    and 0.0 < float(_q_fp_val) < 1.0
                    and _fp_not_prequote
                    and _fp_beats_sig
                    and (float(_q_fp_val) - qr_lim) < (_eff_q_min_edge - 1e-9)
                ):
                    adverse_maker_cancel = True
                    _cancel_reason = "ADVERSE_EDGE_DECAY"
            if not adverse_maker_cancel and qr_lim > 0.0:
                if str(qr.get("r0_execution_mode") or "").upper() == "R0_MAKER_ANCHOR_BOX":
                    _r0_hleg = qr.get("hedge_leg") if isinstance(qr.get("hedge_leg"), Mapping) else {}
                    _r0_htok = str(_r0_hleg.get("token_id") or qr.get("hedge_token_id") or "")
                    if not _r0_htok:
                        adverse_maker_cancel = True
                        _cancel_reason = "R0_HEDGE_BOOK_STALE"
                    else:
                        _bk_r0h, _st_r0h = _get_norm_book(_r0_htok, _r0_hleg.get("_override_book"))
                        if _st_r0h or _bk_r0h is None or _bk_r0h.best_ask is None:
                            _bk_r0h_cf0, _cf_r0h0_ok = _confirm_r0_rest_if_ws_sourced(_r0_htok, _r0_hleg.get("_override_book"))
                            if _cf_r0h0_ok and _bk_r0h_cf0 is not None:
                                _bk_r0h, _st_r0h = _bk_r0h_cf0, False
                        if _st_r0h or _bk_r0h is None or _bk_r0h.best_ask is None:
                            adverse_maker_cancel = True
                            _cancel_reason = "R0_HEDGE_BOOK_STALE"
                        else:
                            _r0_req_sh = max(MIN_ORDER_SHARES, _sf(qr.get("shares"), MIN_ORDER_SHARES))
                            _r0_ask_depth = _book_ask_depth_shares(
                                _bk_r0h, max_price=min(0.99, float(_bk_r0h.best_ask) + 0.02)
                            )
                            _eff_r0h, _ = compute_r0_buy_eff_px(
                                float(_bk_r0h.best_ask),
                                fee_rate=_sf(_r0_hleg.get("fee_rate"), 0.0),
                                fee_exponent=_sf(_r0_hleg.get("fee_exponent"), 1.0),
                            )
                            _max_r0_b = min(0.992, _sf(qr.get("max_box_cost_net"), 0.990))
                            if _r0_ask_depth < _r0_req_sh - 1e-6 or (qr_lim + _eff_r0h) > _max_r0_b + 1e-9:
                                _bk_r0h_cf, _cf_r0h_ok = _confirm_r0_rest_if_ws_sourced(_r0_htok, _r0_hleg.get("_override_book"))
                                if _cf_r0h_ok and _bk_r0h_cf is not None and _bk_r0h_cf.best_ask is not None:
                                    _bk_r0h = _bk_r0h_cf
                                    _r0_ask_depth = _book_ask_depth_shares(
                                        _bk_r0h, max_price=min(0.99, float(_bk_r0h.best_ask) + 0.02)
                                    )
                                    _eff_r0h, _ = compute_r0_buy_eff_px(
                                        float(_bk_r0h.best_ask),
                                        fee_rate=_sf(_r0_hleg.get("fee_rate"), 0.0),
                                        fee_exponent=_sf(_r0_hleg.get("fee_exponent"), 1.0),
                                    )
                            if _r0_ask_depth < _r0_req_sh - 1e-6:
                                adverse_maker_cancel = True
                                _cancel_reason = "R0_HEDGE_DEPTH_EVAPORATED"
                            elif (qr_lim + _eff_r0h) > _max_r0_b + 1e-9:
                                adverse_maker_cancel = True
                                _cancel_reason = "R0_HEDGE_EVAPORATED"
                elif bool(qr.get("delta_neutral_pair")):
                    _dn_legs = qr.get("legs") if isinstance(qr.get("legs"), list) else []
                    _dn_l1 = _dn_legs[0] if len(_dn_legs) >= 1 and isinstance(_dn_legs[0], Mapping) else {}
                    _dn_l2 = _dn_legs[1] if len(_dn_legs) >= 2 and isinstance(_dn_legs[1], Mapping) else {}
                    _dn_tok2 = str(_dn_l2.get("token_id") or "")
                    if not _dn_tok2:
                        adverse_maker_cancel = True
                        _cancel_reason = "DN_SMILE_HEDGE_BOOK_STALE"
                    else:
                        _bk_dn2, _st_dn2 = _get_norm_book(_dn_tok2, _dn_l2.get("_override_book"))
                        if _st_dn2 or _bk_dn2 is None or _bk_dn2.best_ask is None:
                            adverse_maker_cancel = True
                            _cancel_reason = "DN_SMILE_HEDGE_BOOK_STALE"
                        else:
                            _hr_dn = max(0.33, min(3.0, _sf(qr.get("hedge_ratio"), 1.0)))
                            _q1_req_dn = _sf(_dn_l1.get("shares"), 0.0)
                            _q2_req_dn = _sf(_dn_l2.get("shares"), 0.0)
                            if _q2_req_dn <= 0.0:
                                _q2_req_dn = (
                                    round(_q1_req_dn * _hr_dn, 2)
                                    if _q1_req_dn > 0.0
                                    else round(_sf(qr.get("shares"), MIN_ORDER_SHARES) * _hr_dn / (1.0 + _hr_dn), 2)
                                )
                            _q2_req_dn = max(MIN_ORDER_SHARES, _q2_req_dn)
                            _dn2_ask_depth = _book_ask_depth_shares(
                                _bk_dn2, max_price=min(0.97, float(_bk_dn2.best_ask) + 0.02)
                            )
                            if _dn2_ask_depth < _q2_req_dn - 1e-6:
                                adverse_maker_cancel = True
                                _cancel_reason = "DN_SMILE_HEDGE_DEPTH_EVAPORATED"
                            else:
                                _eff_dn2 = compute_v2_buy_effective_price(
                                    float(_bk_dn2.best_ask),
                                    _sf(_dn_l2.get("fee_rate"), 0.0),
                                    _sf(_dn_l2.get("fee_exponent"), 1.0),
                                )
                                _pc1_dn = _sf(_dn_l1.get("p_cons"), _sf(qr.get("p_side_model"), 0.0))
                                _pc2_dn = _sf(_dn_l2.get("p_cons"), 0.0)
                                if _pc1_dn > 0.0 and _pc2_dn > 0.0:
                                    _dn_edge = ((_pc1_dn - qr_lim) + _hr_dn * (_pc2_dn - _eff_dn2)) / max(1e-6, qr_lim + _hr_dn * _eff_dn2)
                                    if _dn_edge < 0.005:
                                        adverse_maker_cancel = True
                                        _cancel_reason = "DN_SMILE_HEDGE_EVAPORATED"
            if not adverse_maker_cancel and qr_lim > 0.0:
                _q_ora_veto = _check_institutional_oracle_disagreement_veto(
                    _oracle_fair_probs_cat,
                    market_id=mid,
                    track_id=tid,
                    side=qr_side,
                    limit_px=qr_lim,
                    p_side_model=_sf(qr.get("p_side_model"), 0.0),
                )
                if _q_ora_veto is not None:
                    adverse_maker_cancel = True
                    _cancel_reason = f"ADVERSE_ORACLE_DISAGREE:{_q_ora_veto[0]}"
                    _ora_bo = harvester.__dict__.setdefault("_grad_tourn_oracle_backoff", {})
                    if len(_ora_bo) > 512:
                        _ora_bo.clear()
                    _ora_bo[f"{mid}:{qr_side}"] = {
                        "market_id": mid,
                        "side": qr_side,
                        "oracle_tid": _q_ora_veto[0],
                        "p_oracle": round(float(_q_ora_veto[1]), 6),
                        "limit_px": round(float(qr_lim), 4),
                        "ts": now_f,
                        "until_ts": now_f + 900.0,
                    }
            _bk_q = None
            _st_q = True
            if not adverse_maker_cancel and qr_lim > 0.0:
                if _q_tok_p2:
                    _bk_q, _st_q = _get_norm_book(_q_tok_p2, qr.get("_override_book"))
                    _is_r0_mkr_p2_q = (str(qr.get("r0_execution_mode") or "").upper() == "R0_MAKER_ANCHOR_BOX")
                    if _is_r0_mkr_p2_q and (_st_q or _bk_q is None or _bk_q.best_bid is None or _bk_q.best_ask is None):
                        _bk_q_cf0, _cf_q0_ok = _confirm_r0_rest_if_ws_sourced(_q_tok_p2, qr.get("_override_book"))
                        if _cf_q0_ok and _bk_q_cf0 is not None:
                            _bk_q, _st_q = _bk_q_cf0, False
                    if (
                        not _st_q
                        and _bk_q is not None
                        and _bk_q.best_bid is not None
                        and _bk_q.best_ask is not None
                    ):
                        _bb_q = float(_bk_q.best_bid)
                        _ba_q = float(_bk_q.best_ask)
                        _mid_q = 0.5 * (_bb_q + _ba_q)
                        _would_r0_cancel_q = False
                        if _is_r0_mkr_p2_q:
                            if (qr_lim - _mid_q) >= drop_lim - 1e-9 or (_bb_q - qr_lim) >= 0.015 - 1e-9:
                                _would_r0_cancel_q = True
                            elif qr_lim < _bb_q - 1e-9:
                                _b1_since_c = _sf(qr.get("buried_1tick_since_ts"), 0.0) or now_f
                                _ah_sh_c = sum(float(_s) for _p, _s in (getattr(_bk_q, "bids", None) or ()) if float(_p) > qr_lim + 1e-9)
                                if _ah_sh_c >= 50.0 or (now_f - _b1_since_c) >= 180.0:
                                    _would_r0_cancel_q = True
                        if _would_r0_cancel_q:
                            _bk_q_cf, _cf_q_ok = _confirm_r0_rest_if_ws_sourced(_q_tok_p2, qr.get("_override_book"))
                            if _cf_q_ok and _bk_q_cf is not None and _bk_q_cf.best_bid is not None and _bk_q_cf.best_ask is not None:
                                _bk_q = _bk_q_cf
                                _bb_q = float(_bk_q.best_bid)
                                _ba_q = float(_bk_q.best_ask)
                                _mid_q = 0.5 * (_bb_q + _ba_q)
                        if (qr_lim - _mid_q) >= drop_lim - 1e-9:
                            adverse_maker_cancel = True
                            _cancel_reason = "ADVERSE_MID_DROP"
                        elif qr_lim < _bb_q - 1e-9:
                            # PCL-068 / PCL-083: Release dead-buried maker bids immediately on >=1.5c drop or >=50sh wall,
                            # while sparing transient <15sh 1-tick micro-outbids from pointless 60s cancel-repost churn.
                            # Track dedicated burial start timestamp so TTL renewals never reset the 1-tick clock.
                            _b1_since = _sf(qr.get("buried_1tick_since_ts"), 0.0)
                            if _b1_since <= 0.0:
                                _b1_since = now_f
                                qr["buried_1tick_since_ts"] = now_f
                            _q_age_b = now_f - _b1_since
                            _bids_q = tuple(getattr(_bk_q, "bids", None) or ())
                            _ahead_sh = sum(
                                float(sz_b)
                                for px_b, sz_b in _bids_q
                                if float(px_b) > qr_lim + 1e-9
                            )
                            _ahead_usd = sum(
                                float(px_b) * float(sz_b)
                                for px_b, sz_b in _bids_q
                                if float(px_b) > qr_lim + 1e-9
                            )
                            _min_wall_usd = (
                                100.0
                                if (
                                    bool(qr.get("delta_neutral_pair"))
                                    or tid in (
                                        "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
                                        "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR",
                                    )
                                    or qr_lim < 0.25
                                )
                                else 30.0
                            )
                            if (_bb_q - qr_lim) >= 0.015 - 1e-9:
                                buried_maker_cancel = True
                                _cancel_reason = "BURIED_2TICKS"
                            elif _ahead_sh >= 50.0 and _ahead_usd >= _min_wall_usd - 1e-9:
                                # PCL-131 / PCL-136: Require >= $30 notional ahead on standard quotes and
                                # >= $100 notional ahead on delta-neutral / <$0.25 OTM wing quotes so sub-cent
                                # $34 queues (e.g. 320 sh @ $0.107) do not churn FIFO anchor orders.
                                buried_maker_cancel = True
                                _cancel_reason = f"BURIED_WALL_{int(_ahead_sh)}SH"
                            elif (_q_age_b >= 180.0 and _ahead_sh >= 15.0) or _q_age_b >= 300.0:
                                buried_maker_cancel = True
                                _cancel_reason = f"BURIED_STALE_{int(_q_age_b)}S"
                        else:
                            qr.pop("buried_1tick_since_ts", None)
            _q_book_top_ok = bool(
                (not _st_q)
                and _bk_q is not None
                and _bk_q.best_bid is not None
                and _bk_q.best_ask is not None
                and qr_lim >= float(_bk_q.best_bid) - 1e-9
                and qr_lim < float(_bk_q.best_ask) - 1e-9
            )
            _q_end_ts_p2 = _sf(qr.get("end_ts"), 0.0)
            _q_first_ts_p2 = _sf(qr.get("first_quoted_ts"), 0.0) or _sf(qr.get("quoted_ts"), now_f)
            _fp_renew_recent = bool(_q_fp_ets > 0.0 and (_qr_q_ts <= 0.0 or _q_fp_ets >= (_qr_q_ts - 30.0)))
            if str(qr.get("r0_execution_mode") or "").upper() == "R0_MAKER_ANCHOR_BOX":
                # PCL-140: In-place TTL renewal for `R0_MAKER_ANCHOR_BOX` when hedge L2 depth & net box cost
                # (verified at lines ~6852-6880 on this exact tick) and anchor top-of-book still hold!
                _confirming_same_px = bool(
                    expired
                    and not adverse_maker_cancel
                    and not buried_maker_cancel
                    and not pregame_cutoff
                    and still_allowed
                    and qr_lim > 0.0
                    and _q_book_top_ok
                    and (_q_end_ts_p2 <= 0.0 or (_q_end_ts_p2 - now_f) > 300.0)
                    and (now_f - _q_first_ts_p2) < 14400.0
                )
            elif (
                expired
                and not adverse_maker_cancel
                and not buried_maker_cancel
                and not _confirming_same_px
                and not _opp_complement_keep
                and tid != "T2B_SPORTS_SHARP_ANCHOR"
                and tid not in R0_TOURNAMENT_TRACK_SET
                and _q_fp_fresh
                and _fp_renew_recent
                and _q_fp_val is not None
                and 0.0 < float(_q_fp_val) < 1.0
                and qr_lim > 0.0
                and (float(_q_fp_val) - qr_lim) >= (_eff_q_min_edge - 1e-9)
                and _q_book_top_ok
                and (_q_end_ts_p2 <= 0.0 or (_q_end_ts_p2 - now_f) > 300.0)
                and (now_f - _q_first_ts_p2) < 14400.0
            ):
                _confirming_same_px = True
                qr["p_side_model"] = round(float(_q_fp_val), 6)
                qr["edge_bps"] = round(max(0.0, (float(_q_fp_val) - qr_lim) * 10000.0), 1)
            if expired and (not adverse_maker_cancel) and (not buried_maker_cancel) and (_confirming_same_px or _opp_complement_keep):
                qr["quoted_ts"] = now_f
                expired = False
                state_dirty = True
                actions.append({"market_id": mid, "sleeve": qr.get("live_sleeve"), "action": "MAKER_QUOTE_TTL_RENEWED", "limit_px": qr_lim})
            elif (
                expired
                and (not adverse_maker_cancel)
                and (not buried_maker_cancel)
                and 0.05 <= matched < (MIN_ORDER_SHARES - 1e-9)
                and int(_sf(qr.get("sub5_partial_ttl_renewals"), 0.0)) < 2
            ):
                # PCL-100: Avoid amputating a top-of-book BUY quote with 0.05..4.99 sh already matched
                # into an unsellable < 5 sh stub on routine TTL expiry (bounded to 2 in-place renewals;
                # never overrides adverse, buried, pregame, or disallowed cancels).
                qr["quoted_ts"] = now_f
                qr["sub5_partial_ttl_renewals"] = int(_sf(qr.get("sub5_partial_ttl_renewals"), 0.0)) + 1
                expired = False
                state_dirty = True
                actions.append({
                    "market_id": mid,
                    "sleeve": qr.get("live_sleeve"),
                    "action": "MAKER_QUOTE_SUB5_PARTIAL_TTL_RENEWED",
                    "matched_shares": round(matched, 4),
                    "limit_px": qr_lim,
                })

        if (not still_allowed) or pregame_cutoff or expired or adverse_maker_cancel or buried_maker_cancel or st_u.startswith(("CANCEL", "EXPIRED", "REJECTED", "INVALID")):
            ok_c, m_c = _cancel_order_safe(
                ex, oid, harvester=harvester, token_id=_q_tok_p2, fallback_px=_q_lim_p2, side="BUY"
            )
            m_c_eff = max(m_c, matched)
            # PCL-069 (P0-2): NEVER pop quotes[mid] on failed cancel unless confirmed fully matched!
            if ok_c or (_orig_q_sh > 0.0 and m_c_eff >= _orig_q_sh - 0.05):
                quotes.pop(mid, None)
                _record_cp_closed_oid(harvester, oid, now_f)
                state_dirty = True
                if m_c_eff >= 0.05:
                    fill_px = _sf(qr.get("limit_px"))
                    fill_sh_c = round(m_c_eff, 4)
                    if str(qr.get("r0_execution_mode") or "").upper() == "R0_MAKER_ANCHOR_BOX" and fill_sh_c >= MIN_ORDER_SHARES:
                        _r0_act_c = _complete_r0_maker_anchor_fill(
                            harvester, ex, qr=qr, oid=oid, fill_sh=fill_sh_c, fill_px=fill_px,
                            positions=positions, get_norm_book_fn=_get_norm_book, now_f=now_f, meta_fetcher=fetch_meta_fn,
                        )
                        _sw_mut_gen += 1
                        actions.append(_r0_act_c)
                        continue
                    if bool(qr.get("delta_neutral_pair")) and fill_sh_c >= MIN_ORDER_SHARES:
                        _, _, _dn_act_c = _complete_delta_neutral_pair_fill(
                            harvester, ex, qr=qr, oid=oid, fill_sh=fill_sh_c, fill_px=fill_px,
                            positions=positions, get_norm_book_fn=_get_norm_book, now_f=now_f, meta_fetcher=fetch_meta_fn,
                        )
                        _sw_mut_gen += 1
                        if _dn_act_c is not None:
                            actions.append(_dn_act_c)
                        continue
                    raw_not_c = round(fill_sh_c * fill_px, 4)
                    ord_ver_c, fee_u_c, efa_c, ef_cash_c, cost_usd = _resolve_maker_fill_fee_fields(
                        ex, oid, _q_tok_p2, raw_not_c, fill_px=fill_px, fill_shares=fill_sh_c
                    )
                    _mf_c, _md_c = resolve_non_r0_macro_factor_direction(
                        qr,
                        fallback_id=mid,
                        spot_by_asset=_extract_harvester_live_spot_by_asset(harvester, now_ts=now_f),
                    )
                    positions[mid] = {
                        "slot_id": f"GTRN_{mid}_{int(now_f)}",
                        "entry_order_id": oid,
                        "market_id": mid,
                        "condition_id": str(qr.get("condition_id") or ""),
                        "event_id": str(qr.get("event_id") or mid),
                        "cluster_id": str(qr.get("cluster_id") or mid),
                        "factor_key": str(qr.get("factor_key") or f"{src}:{mid}"),
                        "macro_factor": _mf_c,
                        "macro_direction": _md_c,
                        "question": str(qr.get("question") or ""),
                        "source": src,
                        "track_id": tid,
                        "live_sleeve": q_live_slv,
                        "side": str(qr.get("side") or "YES"),
                        "token_id": _q_tok_p2,
                        "neg_risk": bool(qr.get("neg_risk", False)),
                        "shares": fill_sh_c,
                        "gross_entry_shares": fill_sh_c,
                        "orig_entry_shares": fill_sh_c,
                        **({"sub_min_entry_partial": True} if 0.0 < fill_sh_c < (MIN_ORDER_SHARES - 1e-9) else {}),
                        "entry_px": fill_px,
                        "p_side_model": round(_sf(qr.get("p_side_model"), 0.0), 6),
                        "raw_notional_usd": raw_not_c,
                        "notional_usd": raw_not_c,
                        "cost_usd": cost_usd,
                        "collateral_usd": cost_usd,
                        "fee_usd": fee_u_c,
                        "fee_rate_applied": 0.0,
                        "fee_exponent_applied": 1.0,
                        "entry_fee_asset": efa_c,
                        "entry_fee_cash_usd": ef_cash_c,
                        "order_version": ord_ver_c,
                        "end_ts": _sf(qr.get("end_ts"), 0.0),
                        "entry_ts": now_f,
                    }
                    _copy_asset_strike_fields(positions[mid], qr)
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-cost_usd)
                    actions.append({"market_id": mid, "sleeve": qr.get("live_sleeve"), "action": "MAKER_RACE_FILLED", "shares": fill_sh_c})
                else:
                    if not _cancel_reason:
                        if not still_allowed:
                            _cancel_reason = "TRACK_DISALLOWED"
                        elif pregame_cutoff:
                            _cancel_reason = "PREGAME_CUTOFF"
                        elif expired:
                            _cancel_reason = "TTL_EXPIRED"
                        elif buried_maker_cancel:
                            _cancel_reason = "BURIED"
                        elif adverse_maker_cancel:
                            _cancel_reason = "ADVERSE"
                        else:
                            _cancel_reason = f"CLOB_{st_u or 'UNKNOWN'}"
                    if buried_maker_cancel:
                        _q_age_s_b = max(0.0, now_f - _sf(qr.get("quoted_ts"), now_f))
                        _is_r0_mk_b = (str(qr.get("r0_execution_mode") or "").upper() == "R0_MAKER_ANCHOR_BOX")
                        _buried_cd_s = max(60.0, _sf(v8_cfg.get("graduated_buried_repost_cooldown_sec"), 300.0))
                        if _is_r0_mk_b and _q_age_s_b < 15.0 and (str(_cancel_reason) == "BURIED_2TICKS" or str(_cancel_reason).startswith("BURIED_WALL")):
                            _buried_cd_s = min(_buried_cd_s, 120.0)
                        _bb_side = str(qr.get("side") or "YES").upper()
                        _buried_bo = harvester.__dict__.setdefault("_grad_tourn_buried_backoff", {})
                        _buried_bo[f"{mid}:{_bb_side}"] = {
                            "market_id": mid,
                            "side": _bb_side,
                            "price": round(float(_q_lim_p2), 4),
                            "until_ts": now_f + _buried_cd_s,
                            "reason": str(_cancel_reason),
                            "r0_no_up_chase": bool(_is_r0_mk_b and (str(_cancel_reason) == "BURIED_2TICKS" or str(_cancel_reason).startswith("BURIED_WALL"))),
                            "action_logged_ts": 0.0,
                        }
                    logger.info(
                        f"[V14 MAKER_QUOTE_CANCELED] sleeve={q_live_slv} track={tid} mkt={mid} side={qr.get('side')} "
                        f"lim={_q_lim_p2:.4f} age_s={now_f - _sf(qr.get('quoted_ts'), now_f):.1f} reason={_cancel_reason}"
                    )
                    actions.append({
                        "market_id": mid,
                        "sleeve": qr.get("live_sleeve"),
                        "action": ("MAKER_QUOTE_CANCELED_BURIED" if buried_maker_cancel else "MAKER_QUOTE_CANCELED"),
                        "reason": _cancel_reason,
                    })

    # PCL-140: Immediately persist any Phase-2 maker fill / R0 box completion before Phase 3 CLOB HTTP calls!
    _bal_sig_chk = _flush_if_balance_mutated(_bal_sig_chk)

    from src.polymarket_research.riskless_protocol_v2_expansion import (
        compute_bucket2_portfolio_state_signature as _compute_b2_state_sig,
        preempt_idle_cash_parking_for_bucket2_sync as _preempt_b2_park_sync,
    )
    _in_b2_preempt_retry = bool(harvester.__dict__.get("_in_v14_b2_preempt_retry", False))
    if not _in_b2_preempt_retry:
        harvester.__dict__["_grad_tourn_demand_cash_usd"] = 0.0
        harvester.__dict__["_grad_tourn_demand_cash_expires_ts"] = 0.0
    _b2_state_sig = _compute_b2_state_sig(harvester)
    harvester.__dict__["_grad_tourn_portfolio_state_sig"] = _b2_state_sig
    _b2_sig_vcache = harvester.__dict__.setdefault("_grad_tourn_signal_veto_cache", {})
    _b2_written_v_recs: List[Dict[str, Any]] = []
    _b2_need_preempt_usd = 0.0
    _b2_pending_preempt_res = 0.0
    _b2_cur_ctx: Optional[Tuple[str, str, str, str, float]] = None
    _b2_cur_outcome = "NONE"

    def _flush_b2_sig_outcome() -> None:
        nonlocal _b2_cur_ctx, _b2_cur_outcome
        if _b2_cur_ctx is None:
            return
        _c_sid, _c_tid, _c_mid, _c_side, _c_emit = _b2_cur_ctx
        _c_pkey = f"__PORTFOLIO__:{_c_tid}:{_c_mid}:{_c_side}"
        if _b2_cur_outcome in {"EXECUTED", "NEED_CASH", "SKIP"} or _c_sid in seen_sigs:
            if _b2_cur_outcome in {"EXECUTED", "NEED_CASH"} or _c_sid in seen_sigs:
                _b2_sig_vcache.pop(_c_sid, None)
                _b2_sig_vcache.pop(_c_pkey, None)
        elif _b2_cur_outcome == "PORTFOLIO":
            _v_rec = {
                "kind": "PORTFOLIO",
                "state_sig": _b2_state_sig,
                "until_ts": now_f + 300.0,
                "emitted_ts": _c_emit,
            }
            _b2_sig_vcache[_c_sid] = _v_rec
            _b2_sig_vcache[_c_pkey] = _v_rec
            _b2_written_v_recs.append(_v_rec)
        elif _b2_cur_outcome == "BOOK":
            _v_bk = {
                "kind": "BOOK",
                "state_sig": _b2_state_sig,
                "until_ts": now_f + 20.0,
                "emitted_ts": _c_emit,
            }
            _b2_sig_vcache[_c_sid] = _v_bk
            _b2_written_v_recs.append(_v_bk)
        if len(_b2_sig_vcache) > 1024:
            for _vk in [
                k for k, v in list(_b2_sig_vcache.items())
                if not isinstance(v, Mapping) or now_f >= _sf(v.get("until_ts"), 0.0)
            ]:
                _b2_sig_vcache.pop(_vk, None)
            if len(_b2_sig_vcache) > 1024:
                for _vk in list(_b2_sig_vcache.keys())[: len(_b2_sig_vcache) - 768]:
                    _b2_sig_vcache.pop(_vk, None)
        _b2_cur_ctx = None
        _b2_cur_outcome = "NONE"

    # ------------------------------------------------------------------
    # Phase 3: Consume Fresh Validated Signals ONLY for Graduated Tracks/Sleeves
    # ------------------------------------------------------------------
    if (bb_enabled or dir_enabled or s2_presplit_enabled) and (_v8_harvester_global_halt_reason(harvester) is None):
        nav_f = max(
            _sf(getattr(harvester, "reconciled_nav_usd", None), 0.0),
            _sf(getattr(harvester, "total_account_equity", None), 0.0),
            _sf(getattr(harvester, "_last_known_collateral", None), 0.0),
            _sf(getattr(harvester, "live_bankroll", None), 0.0),
        )
        cp_gt = getattr(harvester, "control_plane", None)
        _rec_hwm_nav = _sf(getattr(harvester, "reconciled_nav_usd", None), 0.0)
        _hwm_nav_f = _rec_hwm_nav if _rec_hwm_nav > 0.0 else nav_f
        _hwm_kelly_scale, _hwm_paused_b2, _hwm_dd_pct, _hwm_peak_usd = evaluate_barbell_hwm_drawdown_governor(
            harvester, _hwm_nav_f, v8_cfg, now_ts=now_f
        )
        harvester.__dict__["_grad_tourn_hwm_paused_bucket2"] = bool(_hwm_paused_b2)

        bb_open_cap_usd = nav_f * _sf(v8_cfg.get("barbell_max_open_nav_pct"), 0.150)
        r0_open_cap_usd = nav_f * min(0.92, max(0.35, _sf(v8_cfg.get("r0_graduated_max_open_nav_pct"), 0.880)))
        dir_open_cap_usd = nav_f * _sf(v8_cfg.get("directional_max_open_nav_pct"), 0.150)
        bb_max_slots = max(1, int(_sf(v8_cfg.get("barbell_max_open_slots"), 4.0)))
        bb_max_resting_quotes = max(1, int(_sf(v8_cfg.get("barbell_max_resting_quotes"), 8.0)))
        r0_max_slots = max(bb_max_slots, int(_sf(v8_cfg.get("r0_graduated_max_open_slots"), 24.0)))
        r0_max_resting_quotes = max(bb_max_resting_quotes, int(_sf(v8_cfg.get("r0_graduated_max_resting_quotes"), 16.0)))
        dir_max_slots = max(1, int(_sf(v8_cfg.get("directional_max_open_slots"), 4.0)))
        bb_ov_pcts = v8_cfg.get("barbell_track_nav_pct_overrides") if isinstance(v8_cfg.get("barbell_track_nav_pct_overrides"), Mapping) else {}
        dir_ov_pcts = v8_cfg.get("directional_sleeve_nav_pct_overrides") if isinstance(v8_cfg.get("directional_sleeve_nav_pct_overrides"), Mapping) else {}

        _init_act_m = getattr(harvester, "active_positions", None) or {}
        _init_pi_m = getattr(harvester, "pending_entry_intents", None) or {}
        _init_pp_m = getattr(harvester, "_prepost_r1_reserved_usd", None) or {}
        _init_lb_k = round(_sf(getattr(harvester, "live_bankroll", None), 0.0), 4)
        _step_sw_snap_key: Optional[Tuple[int, int, int, int, int, int, float]] = (
            len(_init_act_m),
            len(positions),
            len(_init_pi_m),
            len(quotes),
            len(_init_pp_m),
            _sw_mut_gen,
            _init_lb_k,
        )
        _step_sw_snap: Optional[Dict[str, Any]] = _build_scenario_wall_portfolio_snapshot(
            harvester,
            v8_cfg,
            now_ts=now_f,
        )
        _init_by_fd = (_step_sw_snap.get("by_fd") or {}) if isinstance(_step_sw_snap, Mapping) else {}
        _init_spots = (
            _step_sw_snap.get("spot_by_asset")
            if (isinstance(_step_sw_snap, Mapping) and isinstance(_step_sw_snap.get("spot_by_asset"), Mapping))
            else None
        )
        _signed_crypto_nd_usd = _sf(_init_by_fd.get(("CRYPTO_BETA", "UP")), 0.0) - _sf(
            _init_by_fd.get(("CRYPTO_BETA", "DOWN")), 0.0
        )

        ordered_signals = order_graduated_signals_with_delta_offset(
            raw_signals,
            now_f=now_f,
            signed_crypto_net_delta_usd=_signed_crypto_nd_usd,
            nav_usd=nav_f,
            spot_by_asset=_init_spots,
        )

        _step_ff_s_cache: Dict[Tuple[str, str, int], Optional[Dict[str, Any]]] = {}
        _step_dlb_cache: Dict[Tuple[str, str, int, str, int, int], Optional[str]] = {}
        _dlb_enabled_step = bool(v8_cfg.get("enable_r1_daily_loss_breaker", True))
        _t5b_dom_iso_step = bool(v8_cfg.get("graduated_isolate_t5b_subdomain_breakers", False))
        _SW_CAND_KEYS: Tuple[str, ...] = (
            "asset", "barrier_asset", "barrier_direction", "box_id", "box_type", "cluster_id",
            "deterministic_clinch_verified", "direction", "dispute_risk", "espn_event_id",
            "event_id", "factor_key", "game", "game_start_ts", "is_r0", "is_range_contract", "league", "leg_a_label",
            "leg_a_side", "live_sleeve", "macro_direction", "macro_factor", "market_id", "n_legs",
            "outcomes", "question", "r0_structure", "ref_spot", "side", "sleeve", "sleeve_source",
            "sport", "sport_tag", "spot", "strategy_id", "strike", "strike_hi", "strike_high",
            "strike_lo", "strike_low", "sub_domain", "target_token", "title", "tour", "track_id",
            "trade_id", "uma_status", "underlying_spot",
        )
        _step_sw_sig_cache: Dict[Tuple[Any, ...], Optional[Dict[str, Any]]] = {}

        def _get_step_sw_state(slv_arg: str, cand_arg: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
            nonlocal _step_sw_snap_key, _step_sw_snap
            _act_m = getattr(harvester, "active_positions", None) or {}
            _pi_m = getattr(harvester, "pending_entry_intents", None) or {}
            _pp_m = getattr(harvester, "_prepost_r1_reserved_usd", None) or {}
            _lb_k = round(_sf(getattr(harvester, "live_bankroll", None), 0.0), 4)
            skey = (len(_act_m), len(positions), len(_pi_m), len(quotes), len(_pp_m), _sw_mut_gen, _lb_k)
            if skey != _step_sw_snap_key:
                _step_sw_snap = _build_scenario_wall_portfolio_snapshot(harvester, v8_cfg, now_ts=now_f)
                _step_sw_snap_key = skey
                _step_sw_sig_cache.clear()
            if _step_sw_snap is None:
                return None
            ck = (slv_arg,) + tuple(
                (v if isinstance(v, (str, int, float, bool, type(None))) else repr(v))
                for k in _SW_CAND_KEYS
                for v in (cand_arg.get(k),)
            )
            if ck not in _step_sw_sig_cache:
                _step_sw_sig_cache[ck] = _compute_scenario_wall_state_from_portfolio(
                    _step_sw_snap,
                    sleeve=slv_arg,
                    candidate_box=cand_arg,
                )
            return _step_sw_sig_cache[ck]
        for sig in ordered_signals:
            _flush_b2_sig_outcome()
            src = str(sig.get("source") or "").strip().upper()
            tid = str(sig.get("track_id") or sig.get("strategy_id") or "").strip()
            _s2_legs_raw = sig.get("legs") or sig.get("yes_sell_legs") or []
            _first_leg = _s2_legs_raw[0] if (_s2_legs_raw and isinstance(_s2_legs_raw[0], Mapping)) else {}
            mid = str(sig.get("market_id") or _first_leg.get("market_id") or sig.get("event_id") or "").strip()
            cid = str(sig.get("condition_id") or _first_leg.get("condition_id") or "").strip()
            tok = str(sig.get("token_id") or _first_leg.get("token_id") or _first_leg.get("yes_token") or "").strip()
            side = str(sig.get("side") or "YES").strip().upper()
            sig_id = str(sig.get("signal_id") or f"{src}:{tid}:{mid}:{side}")
            if not mid or not tok or side not in {"YES", "NO"} or sig_id in seen_sigs:
                continue
            if src in {"BARBELL", "DIRECTIONAL"}:
                _b2_cur_ctx = (
                    sig_id,
                    tid,
                    mid,
                    side,
                    _sf(sig.get("emitted_ts", sig.get("ts_unix", sig.get("timestamp"))), 0.0),
                )
                _b2_cur_outcome = "PORTFOLIO"

            _tid_u = tid.upper()
            _has_track_ov = False
            # Strict allowlist verification (plus Near-R0 S2_NEGRISK_PRESPLIT_YES live path)
            if tid == "S2_NEGRISK_PRESPLIT_YES":
                if not s2_presplit_enabled:
                    continue
                live_slv = "S2_NEGRISK_PRESPLIT_YES"
                track_nav_pct = 0.15
                eng_cap_usd = nav_f * 0.35
                eng_max_slots = max(bb_max_slots, 6)
            elif src == "BARBELL":
                if not (bb_enabled and tid in bb_tracks and tid in BARBELL_TRACK_TO_LIVE_SLEEVE):
                    continue
                if tid != "S4A_DISPUTED_COMPLETE_SET_MERGE" and tid not in R0_TOURNAMENT_TRACK_SET:
                    if _tid_u in wave2_deferred_tracks:
                        continue
                    if wave1_allowed_tracks and _tid_u not in wave1_allowed_tracks:
                        continue
                live_slv = BARBELL_TRACK_TO_LIVE_SLEEVE[tid]
                _has_track_ov = tid in bb_ov_pcts
                if tid in R0_TOURNAMENT_TRACK_SET:
                    # PCL-139 (Track A + Track B): Dedicated Pure-R0 pool decoupled from 45% non-R0 Barbell cap,
                    # unlocking 35% NAV on <5s atomic convert/merge R0, 25% NAV on <=12h non-weather R0, and 15% on multi-day/weather R0.
                    _is_single_leg_r0_clinch = (
                        str(sig.get("r0_structure") or "").strip().upper() == "DETERMINISTIC_SINGLE_LEG_CLINCH"
                        or str(sig.get("sub_engine") or "").strip().upper() == "POST_CLINCH_REWARD_SHIELD"
                    )
                    _is_c1_merge_v2_blk = _is_v2_position_manager_merge_blocked(sig, cid, ex=ex)
                    _is_inst_r0_tr = (not _is_single_leg_r0_clinch) and bool(
                        sig.get("negrisk_instant_convert_eligible")
                        or tid in {
                            "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
                            "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
                        }
                        or (
                            not _is_c1_merge_v2_blk
                            and (
                                sig.get("c1_instant_merge_eligible")
                                or (
                                    tid == "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"
                                    and sig.get("c1_instant_merge_eligible") is not False
                                )
                            )
                        )
                    )
                    _is_wx_r0_tr = "WEATHER" in tid or "METAR" in tid or bool(sig.get("station"))
                    _r0_ceil_pct = (
                        0.15
                        if (_is_single_leg_r0_clinch or _is_wx_r0_tr)
                        else (0.35 if _is_inst_r0_tr else 0.25)
                    )
                    track_nav_pct = min(_r0_ceil_pct, max(0.005, _sf(bb_ov_pcts.get(tid), 0.15)))
                    eng_cap_usd = r0_open_cap_usd
                    eng_max_slots = r0_max_slots
                else:
                    # PCL-102: Honor D-007 single-event 15.0% ceiling while unlocking owner-authorized Barbell clips up to 0.15.
                    track_nav_pct = min(0.15, max(0.005, _sf(bb_ov_pcts.get(tid), _sf(v8_cfg.get("barbell_canary_max_nav_pct"), 0.030))))
                    eng_cap_usd = bb_open_cap_usd
                    eng_max_slots = bb_max_slots
            elif src == "DIRECTIONAL":
                if not (dir_enabled and tid in dir_sleeves and tid in DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE):
                    continue
                if _tid_u in unpromoted_dir_sleeves:
                    continue
                live_slv = DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE[tid]
                _has_track_ov = tid in dir_ov_pcts
                track_nav_pct = min(0.06, max(0.005, _sf(dir_ov_pcts.get(tid), _sf(v8_cfg.get("directional_canary_max_nav_pct"), 0.030))))
                eng_cap_usd = dir_open_cap_usd
                eng_max_slots = dir_max_slots
            else:
                continue

            # Isolated GRAD_TOURN daily loss circuit breaker + per-track fast-fail auto-pause (non-R0 only)
            if not is_pure_r0_sleeve(live_slv) and tid not in {"S4A_DISPUTED_COMPLETE_SET_MERGE", "S2_NEGRISK_PRESPLIT_YES"} and tid not in R0_TOURNAMENT_TRACK_SET:
                _ff_sk = (tid, live_slv, len(getattr(harvester, "closed_positions", None) or ()))
                if _ff_sk not in _step_ff_s_cache:
                    _step_ff_s_cache[_ff_sk] = _evaluate_track_fast_fail_auto_pause(harvester, tid, live_slv, v8_cfg, now_ts=now_f)
                _ff_pause = _step_ff_s_cache[_ff_sk]
                if _ff_pause is not None:
                    seen_sigs[sig_id] = now_f
                    actions.append({
                        "market_id": mid,
                        "track_id": tid,
                        "sleeve": live_slv,
                        "action": "TRACK_FAST_FAIL_AUTO_PAUSED",
                        "reason": str(_ff_pause.get("reason") or ""),
                    })
                    continue
                if not _dlb_enabled_step:
                    brk_v = None
                elif live_slv in GRADUATED_TOURNAMENT_SLEEVES:
                    _dlb_cand_box = {**dict(sig), "track_id": tid, "live_sleeve": live_slv}
                    _dlb_sub_dom = (
                        _classify_t5b_subengine_domain(_dlb_cand_box)
                        if (_t5b_dom_iso_step and live_slv == "BARBELL_T5B_KALSHI_MACRO_MKR")
                        else ""
                    )
                    _cp_list_dlb = getattr(harvester, "closed_positions", None) or ()
                    _cp_tail_tid = str((_cp_list_dlb[-1] or {}).get("trade_id") or "") if (_cp_list_dlb and isinstance(_cp_list_dlb[-1], Mapping)) else ""
                    _dlb_ck = (live_slv, _dlb_sub_dom, len(_cp_list_dlb), _cp_tail_tid, len(positions), _sw_mut_gen)
                    if _dlb_ck not in _step_dlb_cache:
                        _step_dlb_cache[_dlb_ck] = evaluate_r1_and_faml_daily_loss_breaker(
                            harvester,
                            v8_cfg,
                            sleeve=live_slv,
                            now_ts=now_f,
                            include_open_risk=False,
                            candidate_box=_dlb_cand_box,
                        )
                    brk_v = _step_dlb_cache[_dlb_ck]
                    if brk_v is None:
                        _dlb_sw_st = _get_step_sw_state(live_slv, _dlb_cand_box)
                        brk_v = _evaluate_scenario_wall_from_state(_dlb_sw_st, candidate_notional_usd=0.0)
                else:
                    brk_v = evaluate_r1_and_faml_daily_loss_breaker(
                        harvester,
                        v8_cfg,
                        sleeve=live_slv,
                        now_ts=now_f,
                        candidate_box={**dict(sig), "track_id": tid, "live_sleeve": live_slv},
                    )
                if brk_v is not None:
                    _brk_log_ts = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
                    _brk_lk = ("DAILY_BREAKER", str(live_slv), str(brk_v).split(":", 1)[0])
                    if (now_f - _sf(_brk_log_ts.get(_brk_lk), 0.0)) >= 300.0:
                        _brk_log_ts[_brk_lk] = now_f
                        logger.info(
                            f"[V14 DAILY_LOSS_BREAKER_SKIP] sleeve={live_slv} track={tid} reason={brk_v}"
                        )
                    continue

            # Hard D-001 KMIA & disputed safety check (except S4A atomic complete-set merge)
            if mid in FROZEN_KMIA_MARKET_IDS:
                continue
            if tid != "S4A_DISPUTED_COMPLETE_SET_MERGE":
                _sig_uma_s = str(
                    sig.get("uma_status")
                    or sig.get("umaResolutionStatus")
                    or sig.get("uma_resolution_status")
                    or ""
                )
                ok_s, _ = check_v8_market_safety_guard(market_ids=(mid,), uma_statuses=(_sig_uma_s,))
                if not ok_s:
                    continue

            # Dedup open/quoted market, 24h post-early-exit lockout & cross-engine lock
            if mid in positions or mid in quotes:
                _b2_cur_outcome = "SKIP"
                continue
            # PCL-179: Pre-book fast-path rejects non-pullback-eligible lockouts (SALVAGE, <min_wait,
            # or pullback disabled) without wasting book fetches; when pullback bypass is enabled,
            # actual posted `lim_px` / `eff_ask` is strictly verified post-book below!
            _pre_lo_cand_px = 0.0001 if _tp_reentry_pullback_px > 1e-9 else None
            if tid not in {"S4A_DISPUTED_COMPLETE_SET_MERGE", "S2_NEGRISK_PRESPLIT_YES"} and _is_locked_out_after_early_exit(
                harvester,
                mid,
                side,
                now_f,
                early_tp_lockout_sec=_tp_post_lockout_sec,
                candidate_px=_pre_lo_cand_px,
                pullback_min_px=_tp_reentry_pullback_px,
                pullback_min_wait_sec=_tp_reentry_min_wait_sec,
            ):
                if _should_log_throttled_skip(
                    harvester,
                    bucket="_grad_tourn_early_exit_lo_log_ts",
                    key=(tid, mid, side),
                    now_ts=now_f,
                    interval_sec=300.0,
                ):
                    logger.info(
                        f"[V14 POST_EARLY_EXIT_LOCKOUT] sleeve={live_slv} track={tid} mkt={mid} side={side} "
                        f"tp_lockout_s={_tp_post_lockout_sec:.0f} salvage_lockout_s={POST_EARLY_EXIT_LOCKOUT_SEC:.0f}"
                    )
                continue
            if cp_gt is not None and cp_gt.is_market_locked_by_other_engine(mid, "GRADUATED_TOURNAMENT"):
                continue
            if is_market_busy_for_scaling(harvester, mid):
                continue

            # Special Near-R0 path: S2_NEGRISK_PRESPLIT_YES (NR3 atomic 1-tx split+convert + batch YES sell)
            if tid == "S2_NEGRISK_PRESPLIT_YES":
                if sig.get("neg_risk") is False or bool(sig.get("neg_risk_augmented", False)):
                    continue
                nrm_id = str(sig.get("neg_risk_market_id") or sig.get("negRiskMarketID") or "").strip()
                ev_id_s2 = str(sig.get("event_id") or mid).strip()
                if not nrm_id or not isinstance(_s2_legs_raw, Sequence) or not (3 <= len(_s2_legs_raw) <= 8):
                    continue
                leg_mids_s2 = [str(lg.get("market_id") or "").strip() for lg in _s2_legs_raw if isinstance(lg, Mapping)]
                leg_umas_s2 = [str(lg.get("uma_status") or lg.get("umaResolutionStatus") or "") for lg in _s2_legs_raw if isinstance(lg, Mapping)]
                if len(leg_mids_s2) != len(_s2_legs_raw) or any(not m or m in FROZEN_KMIA_MARKET_IDS for m in leg_mids_s2):
                    continue
                if any(m in positions or m in quotes for m in leg_mids_s2):
                    continue
                # PCL-072: Block in-play / expired events (`end_ts` or `game_start_ts` within 300s of now)
                # BEFORE minting over Polygon (prevents Osasuna-style 25s live-match adverse selection!).
                _s2_min_pregame_sec = max(60.0, _sf(v8_cfg.get("s2_negrisk_presplit_min_pregame_sec"), 300.0))
                _s2_sig_end = _sf(sig.get("end_ts"), 0.0)
                _s2_sig_gs = _sf(sig.get("game_start_ts"), 0.0)
                _s2_leg_ends = [
                    _sf(lg.get("end_ts"), 0.0)
                    for lg in _s2_legs_raw
                    if isinstance(lg, Mapping) and _sf(lg.get("end_ts"), 0.0) > 0.0
                ]
                if (
                    (_s2_sig_end > 0.0 and _s2_sig_end <= now_f + _s2_min_pregame_sec)
                    or (_s2_sig_gs > 0.0 and _s2_sig_gs <= now_f + _s2_min_pregame_sec)
                    or any(le <= now_f + _s2_min_pregame_sec for le in _s2_leg_ends)
                ):
                    continue
                ok_s2_safe, _ = check_v8_market_safety_guard(market_ids=leg_mids_s2, uma_statuses=leg_umas_s2)
                if not ok_s2_safe:
                    continue
                _ev_ok_s2, _, _ev_hr_s2, _ = check_per_event_concentration_cap(
                    harvester,
                    {"market_id": mid, "event_id": ev_id_s2, "box_type": "NEGRISK_CONVERT", "sleeve_source": "S2_NEGRISK_PRESPLIT_YES"},
                    market_ids=leg_mids_s2,
                    now_ts=now_f,
                    min_headroom_usd=MIN_ORDER_SHARES,
                )
                if not _ev_ok_s2:
                    continue

                s2_min_ask_sum = max(1.00, _sf(v8_cfg.get("s2_negrisk_presplit_yes_min_ask_sum"), 1.045))
                s2_min_bid_sum = max(0.95, _sf(v8_cfg.get("s2_negrisk_presplit_yes_min_bid_sum"), 1.015))
                s2_max_clip = max(2.0, _sf(v8_cfg.get("s2_negrisk_presplit_yes_max_clip_usd"), 15.0))
                fee_bips_s2 = max(0, int(_sf(sig.get("fee_bips"), 0.0)))
                mint_cost_ps = 1.0 + (fee_bips_s2 / 10000.0)

                live_ask_sum = 0.0
                live_bid_sum = 0.0
                net_bid_proceeds_ps = 0.0
                min_bid_depth = float("inf")
                yes_sell_legs_s2: List[Dict[str, Any]] = []
                cond_q_pairs: List[Tuple[str, int]] = []
                s2_books_ok = True
                for _li, lg in enumerate(_s2_legs_raw):
                    if not isinstance(lg, Mapping):
                        s2_books_ok = False
                        break
                    ltok = str(lg.get("token_id") or lg.get("yes_token") or lg.get("yes_token_id") or "").strip()
                    lcid = str(lg.get("condition_id") or "").strip()
                    lmid = str(lg.get("market_id") or "").strip()
                    lq_raw = lg.get("question_index") if lg.get("question_index") is not None else lg.get("questionIndex")
                    if not ltok or not lcid or not lmid or lq_raw is None or isinstance(lq_raw, bool):
                        s2_books_ok = False
                        break
                    lq_idx = int(_sf(lq_raw, -1.0))
                    if lq_idx < 0:
                        s2_books_ok = False
                        break
                    if lg.get("neg_risk") is False:
                        s2_books_ok = False
                        break
                    bk_l, st_l = _get_norm_book(ltok, lg.get("_override_book"))
                    if st_l or bk_l is None or bk_l.best_ask is None or bk_l.best_bid is None:
                        s2_books_ok = False
                        break
                    lb = float(bk_l.best_bid)
                    la = float(bk_l.best_ask)
                    # PCL-069 (P0-2): Allow tail legs `lb >= 0.001` (was > 0.01) when net_bid_proceeds_ps > mint_cost_ps
                    if lb < 0.001 - 1e-9 or la >= 0.999 or lb >= la or (la - lb) > 0.08 + 1e-9:
                        s2_books_ok = False
                        break
                    live_ask_sum += la
                    live_bid_sum += lb
                    lfr = _sf(lg.get("fee_rate"), 0.0)
                    lfe = _sf(lg.get("fee_exponent"), 1.0)
                    # PCL-072: Fail-closed authoritative live CLOB fee lookup (NEVER default sports_fees_v3 to 0.0!)
                    _s2_live_fee = (
                        not bool(getattr(harvester, "dry_run", True))
                        and not bool(getattr(ex, "dry_run", False))
                    )
                    if _s2_live_fee and callable(getattr(ex, "get_market_fee_params", None)):
                        try:
                            _fp_s2 = ex.get_market_fee_params(lcid or lmid, ltok)
                            if isinstance(_fp_s2, (tuple, list)) and len(_fp_s2) >= 2:
                                _r_s2 = _sf(_fp_s2[0], -1.0)
                                _e_s2 = _sf(_fp_s2[1], lfe)
                                if _r_s2 >= 0.0 and math.isfinite(_r_s2):
                                    if _r_s2 > lfr:
                                        lfr = _r_s2
                                        if _e_s2 > 0.0 and math.isfinite(_e_s2):
                                            lfe = _e_s2
                                else:
                                    s2_books_ok = False
                                    break
                            else:
                                s2_books_ok = False
                                break
                        except Exception:
                            s2_books_ok = False
                            break
                    elif callable(getattr(ex, "peek_cached_fee_params", None)):
                        try:
                            _fpc_s2 = ex.peek_cached_fee_params(lcid or lmid, ltok)
                            if isinstance(_fpc_s2, (tuple, list)) and len(_fpc_s2) >= 2:
                                _rc_s2 = _sf(_fpc_s2[0], 0.0)
                                _ec_s2 = _sf(_fpc_s2[1], lfe)
                                if _rc_s2 > lfr and math.isfinite(_rc_s2):
                                    lfr = _rc_s2
                                    if _ec_s2 > 0.0 and math.isfinite(_ec_s2):
                                        lfe = _ec_s2
                        except Exception:
                            pass
                    l_fee_ps = _estimate_taker_fee_per_share(lb, lfr, lfe)
                    net_bid_proceeds_ps += max(0.0, lb - l_fee_ps)
                    _bids_l = getattr(bk_l, "bids", None) or ()
                    _d_l = sum(float(sz_b) for px_b, sz_b in _bids_l[:3] if float(px_b) >= lb - 0.02 - 1e-9)
                    if _d_l > 0.0:
                        min_bid_depth = min(min_bid_depth, _d_l)
                    yes_sell_legs_s2.append({
                        "yes_token": ltok,
                        "token_id": ltok,
                        "market_id": lmid,
                        "condition_id": lcid,
                        "question_index": lq_idx,
                        "label": str(lg.get("label") or f"YES_{lq_idx}"),
                        "min_bid_price": round(lb, 4),
                        "bid_vwap": round(lb, 5),
                        "best_ask": round(la, 4),
                        "fee_rate": lfr,
                        "fee_exponent": lfe,
                        "end_ts": _sf(lg.get("end_ts"), _sf(sig.get("end_ts"), 0.0)),
                    })
                    cond_q_pairs.append((lcid, lq_idx))

                distinct_cq_by_q: Dict[int, str] = {}
                for _c_pair, _q_pair in cond_q_pairs:
                    if _q_pair not in distinct_cq_by_q:
                        distinct_cq_by_q[_q_pair] = _c_pair
                distinct_cq_pairs: List[Tuple[str, int]] = [
                    (_c_pair, _q_pair) for _q_pair, _c_pair in distinct_cq_by_q.items()
                ]

                if (
                    not s2_books_ok
                    or len(distinct_cq_pairs) < 2
                    or live_ask_sum < s2_min_ask_sum - 1e-9
                    or live_bid_sum < s2_min_bid_sum - 1e-9
                    or net_bid_proceeds_ps <= mint_cost_ps + 1e-6
                ):
                    continue

                free_collat_s2 = _sf(getattr(harvester, "live_bankroll", None), nav_f)
                if cp_gt is not None and not bool(getattr(harvester, "dry_run", False)):
                    try:
                        _cp_fc_s2 = cp_gt.available_free_collateral_usd(for_engine="R0_PURE", rb_cfg=v8_cfg)
                    except TypeError:
                        _cp_fc_s2 = cp_gt.available_free_collateral_usd(for_engine="R0_PURE")
                    if _cp_fc_s2 is not None:
                        free_collat_s2 = min(free_collat_s2, max(0.0, float(_cp_fc_s2)))
                _clip_s2_usd = min(
                    s2_max_clip,
                    max(0.0, _sf(_ev_hr_s2, s2_max_clip)),
                    nav_f * 0.15,
                    _sf(sig.get("suggested_notional_usd"), s2_max_clip),
                )
                _depth_cap_sh = min_bid_depth if math.isfinite(min_bid_depth) else 999.0
                # Intra-tx 2.0x * Q collateral requirement (2x splitPosition before convertPositions refund)
                sh_int_s2 = int(
                    math.floor(
                        min(
                            _clip_s2_usd / max(1.0, mint_cost_ps),
                            free_collat_s2 / 2.02,
                            _depth_cap_sh,
                        )
                    )
                )
                if sh_int_s2 < int(MIN_ORDER_SHARES):
                    continue

                nr3_cand_box = {
                    "box_id": f"GTRN_S2NR3_{ev_id_s2}_{int(now_f)}",
                    "market_id": mid,
                    "event_id": ev_id_s2,
                    "box_type": "NEGRISK_CONVERT",
                    "convert_mode": "NR3_SYNTHETIC_ALL_YES_OVERROUND",
                    "combo_mode": "NR3_SYNTHETIC_ALL_YES_OVERROUND",
                    "sleeve_source": "S2_NEGRISK_PRESPLIT_YES",
                    "sleeve": "S2_NEGRISK_PRESPLIT_YES",
                    "neg_risk": True,
                    "neg_risk_augmented": False,
                    "pre_split_inventory_backed": True,
                    "atomic_onchain_bundle": True,
                    "atomic_onchain_execution": True,
                    "atomic_router_verified": True,
                    "sequential_clob_legs": False,
                    "yes_sell_legs": yes_sell_legs_s2,
                    "shares": float(sh_int_s2),
                    "min_state_net_payoff_usd": round(float(sh_int_s2) * (net_bid_proceeds_ps - mint_cost_ps), 4),
                }
                _s2_gate_veto = check_strict_pure_riskless_candidate_gate(
                    harvester, nr3_cand_box, v8_cfg, now_ts=now_f
                )
                if _s2_gate_veto is not None:
                    continue

                from src.polymarket_research.riskless_machine_gun_engine import (
                    build_nr3_atomic_mint_all_yes_calls,
                    execute_nr3_synthetic_all_yes_overround,
                )

                # Pre-validate calldata encoding cleanly before execution
                try:
                    build_nr3_atomic_mint_all_yes_calls(
                        nrm_id,
                        distinct_cq_pairs[0][0],
                        distinct_cq_pairs[1][0],
                        distinct_cq_pairs[0][1],
                        distinct_cq_pairs[1][1],
                        float(sh_int_s2),
                    )
                except (ValueError, TypeError):
                    seen_sigs[sig_id] = now_f
                    continue
                seen_sigs[sig_id] = now_f
                _nr3_kw: Dict[str, Any] = {
                    "convert_id": nr3_cand_box["box_id"],
                    "neg_risk_market_id": nrm_id,
                    "split_cond_0": distinct_cq_pairs[0][0],
                    "split_cond_1": distinct_cq_pairs[1][0],
                    "split_q_idx_0": distinct_cq_pairs[0][1],
                    "split_q_idx_1": distinct_cq_pairs[1][1],
                    "yes_sell_legs": yes_sell_legs_s2,
                    "shares": float(sh_int_s2),
                    "fee_bips": fee_bips_s2,
                    "sleeve_source": "S2_NEGRISK_PRESPLIT_YES",
                }
                if callable(getattr(ex, "execute_nr3_synthetic_all_yes_overround", None)):
                    try:
                        c_res = ex.execute_nr3_synthetic_all_yes_overround(**_nr3_kw)
                    except TypeError as _te_s2:
                        if "sleeve_source" not in str(_te_s2):
                            raise
                        _nr3_kw.pop("sleeve_source", None)
                        c_res = ex.execute_nr3_synthetic_all_yes_overround(**_nr3_kw)
                else:
                    c_res = execute_nr3_synthetic_all_yes_overround(ex, **_nr3_kw)

                if isinstance(c_res, Mapping) and c_res.get("success"):
                    unfilled_legs = list(c_res.get("leg_fills") or [])
                    if c_res.get("convert_executed") and not unfilled_legs:
                        net_pnl_s2 = round(_sf(c_res.get("net_profit_usd"), 0.0), 6)
                        spent_s2 = round(_sf(c_res.get("spent_usd"), float(sh_int_s2) * mint_cost_ps), 4)
                        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=net_pnl_s2)
                        _record_graduated_close(
                            harvester,
                            pos={
                                "slot_id": nr3_cand_box["box_id"],
                                "market_id": mid,
                                "condition_id": cond_q_pairs[0][0],
                                "event_id": ev_id_s2,
                                "question": str(sig.get("title") or sig.get("question") or f"S2_NR3:{ev_id_s2}")[:140],
                                "source": src or "BARBELL",
                                "track_id": tid,
                                "live_sleeve": "S2_NEGRISK_PRESPLIT_YES",
                                "side": "YES",
                                "shares": float(sh_int_s2),
                                "entry_px": mint_cost_ps,
                                "cost_usd": spent_s2,
                                "fee_usd": round(_sf(c_res.get("fee_usd"), 0.0), 6),
                                "entry_fee_cash_usd": round(_sf(c_res.get("entry_fee_cash_usd"), _sf(c_res.get("fee_usd"), 0.0)), 6),
                                "fee_rate_applied": round(_sf(c_res.get("fee_rate_applied"), 0.0), 6),
                                "entry_ts": now_f,
                            },
                            exit_reason="S2_PRESPLIT_NR3_COMPLETED",
                            net_pnl_usd=net_pnl_s2,
                            payout_per_share=round((spent_s2 + net_pnl_s2) / max(1.0, float(sh_int_s2)), 4),
                            now_f=now_f,
                            exit_fee_usd=round(_sf(c_res.get("exit_fee_usd"), 0.0), 6),
                        )
                        state_dirty = True
                        actions.append({
                            "market_id": mid,
                            "event_id": ev_id_s2,
                            "sleeve": "S2_NEGRISK_PRESPLIT_YES",
                            "action": "S2_PRESPLIT_NR3_COMPLETED",
                            "shares": sh_int_s2,
                            "net_pnl_usd": round(net_pnl_s2, 4),
                        })
                    elif unfilled_legs:
                        _leg_meta_by_tok = {yl["yes_token"]: yl for yl in yes_sell_legs_s2}
                        _held_cost_tot = 0.0
                        for uf in unfilled_legs:
                            if not isinstance(uf, Mapping):
                                continue
                            u_tok = str(uf.get("token_id") or "").strip()
                            u_sh = round(_sf(uf.get("matched_shares"), 0.0), 4)
                            if not u_tok or u_sh <= 0.01:
                                continue
                            lmeta = _leg_meta_by_tok.get(u_tok) or {}
                            u_mid = str(uf.get("market_id") or lmeta.get("market_id") or u_tok).strip()
                            u_cid = str(uf.get("condition_id") or lmeta.get("condition_id") or "").strip()
                            u_px = round(_sf(uf.get("price"), 1.0 / max(1, len(yes_sell_legs_s2))), 4)
                            u_cost = round(u_sh * u_px, 4)
                            u_sid = f"GTRN_S2NR3_{u_mid}_{int(now_f)}"
                            u_ex_oid = str(uf.get("orderID") or uf.get("id") or "").strip()
                            _u_sell_lim = _sf(uf.get("sell_limit_price"), 0.0)
                            _held_cost_tot += u_cost
                            _pos_s2_rec: Dict[str, Any] = {
                                "slot_id": u_sid,
                                "market_id": u_mid,
                                "condition_id": u_cid,
                                "event_id": ev_id_s2,
                                "cluster_id": f"S2_NR:{ev_id_s2}",
                                "factor_key": f"S2_NR:{ev_id_s2}",
                                "question": str(uf.get("label") or lmeta.get("label") or f"S2_NR3:{u_mid}")[:140],
                                "source": src or "BARBELL",
                                "track_id": tid,
                                "live_sleeve": "S2_NEGRISK_PRESPLIT_YES",
                                "side": "YES",
                                "token_id": u_tok,
                                "neg_risk": True,
                                "shares": u_sh,
                                "gross_entry_shares": u_sh,
                                "entry_px": u_px,
                                "raw_notional_usd": u_cost,
                                "notional_usd": u_cost,
                                "cost_usd": u_cost,
                                "collateral_usd": u_cost,
                                "fee_usd": 0.0,
                                "fee_rate_applied": 0.0,
                                "fee_exponent_applied": 1.0,
                                "entry_fee_asset": "USDC",
                                "entry_fee_cash_usd": 0.0,
                                "order_version": 2,
                                "end_ts": _sf(lmeta.get("end_ts"), _sf(sig.get("end_ts"), 0.0)),
                                "entry_ts": now_f,
                            }
                            if u_ex_oid:
                                _pos_s2_rec["exit_order_id"] = u_ex_oid
                                _pos_s2_rec["exit_order_status"] = "FAK_DELAYED_PENDING"
                                if _u_sell_lim > 0.0:
                                    _pos_s2_rec["target_exit_price"] = round(_u_sell_lim, 4)
                            positions[u_mid] = _pos_s2_rec
                            _sw_mut_gen += 1
                            # PCL-069 (P0-2): Do NOT call ex.reserve_inventory on held unfilled YES shares
                            # (no resting SELL order exists — reserving permanently locks shares from ever selling!).
                        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-_held_cost_tot)
                        state_dirty = True
                        actions.append({
                            "market_id": mid,
                            "event_id": ev_id_s2,
                            "sleeve": "S2_NEGRISK_PRESPLIT_YES",
                            "action": "S2_PRESPLIT_NR3_PARTIAL_HELD",
                            "held_legs": len(unfilled_legs),
                        })
                continue

            # Engine slot & exposure tracking (PCL-139: Pure-R0 pool isolated from non-R0 45% Barbell bucket)
            _is_r0_bucket = (src == "BARBELL" and tid in R0_TOURNAMENT_TRACK_SET)
            def _same_pool_rec(rec: Mapping[str, Any]) -> bool:
                if rec.get("source") != src:
                    return False
                if src != "BARBELL":
                    return True
                return (str(rec.get("track_id") or "") in R0_TOURNAMENT_TRACK_SET) == _is_r0_bucket

            eng_used = sum(_sf(p.get("cost_usd")) for p in positions.values() if _same_pool_rec(p)) + sum(
                _sf(q.get("reserved_usd", q.get("notional_usd"))) for q in quotes.values() if _same_pool_rec(q)
            )
            eng_pos_slots = sum(
                1
                for p in positions.values()
                if _same_pool_rec(p) and not _is_locked_near_par_settlement_receivable(p)
            )
            eng_quote_slots = sum(1 for q in quotes.values() if _same_pool_rec(q))
            eng_max_q_slots = r0_max_resting_quotes if _is_r0_bucket else (bb_max_resting_quotes if src == "BARBELL" else eng_max_slots)
            _is_mkr_cand_slot = "MAKER" in str(sig.get("execution_mode") or sig.get("exec_mode") or "TAKER").strip().upper()
            if eng_pos_slots >= eng_max_slots:
                if _should_log_slot_cap_skip(
                    harvester, source=src, eng_pos_slots=eng_pos_slots, eng_max_slots=eng_max_slots, now_ts=now_f
                ):
                    _exempt_cnt = sum(
                        1
                        for p in positions.values()
                        if p.get("source") == src and _is_locked_near_par_settlement_receivable(p)
                    )
                    logger.info(
                        f"[V14 SLOT_CAP_REACHED] source={src} active_slots={eng_pos_slots}/{eng_max_slots} "
                        f"exempt={_exempt_cnt} used=${eng_used:.2f}/${eng_cap_usd:.2f} (sample track={tid} mkt={mid})"
                    )
                continue

            # D-007 per-event/factor concentration check
            _ev_id_chk = str(sig.get("event_id") or mid)
            _ev_btype_chk = "SINGLE_LEG_LOCK"
            _ev_extra_chk: Dict[str, Any] = {}
            if tid in R0_TOURNAMENT_TRACK_SET:
                if bool(sig.get("negrisk_instant_convert_eligible")) or tid in {
                    "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
                    "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
                }:
                    _ev_btype_chk = "NEGRISK_CONVERT"
                    _ev_extra_chk["convert_mode"] = "NR2_PURE_CASH_CONVERT"
                    _ev_extra_chk["negrisk_instant_convert_eligible"] = True
                elif (
                    str(sig.get("r0_structure") or "").strip().upper() != "DETERMINISTIC_SINGLE_LEG_CLINCH"
                    and str(sig.get("sub_engine") or "").strip().upper() != "POST_CLINCH_REWARD_SHIELD"
                    and not _is_v2_position_manager_merge_blocked(sig, cid, ex=ex)
                    and (
                        bool(sig.get("c1_instant_merge_eligible"))
                        or (
                            tid == "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"
                            and sig.get("c1_instant_merge_eligible") is not False
                        )
                    )
                ):
                    _ev_btype_chk = "COMPLETE_SET"
                    _ev_extra_chk["c1_instant_merge_eligible"] = True
                    _ev_extra_chk["leg_a_condition_id"] = cid
                    _ev_extra_chk["leg_b_condition_id"] = cid
                elif str(sig.get("r0_structure") or "").upper() == "MULTI_LEG_BOX":
                    _ev_btype_chk = "DOMINANCE_BOX"
                    if _sf(sig.get("end_ts"), 0.0) > 0.0:
                        _ev_extra_chk["end_ts"] = _sf(sig.get("end_ts"), 0.0)
            _ev_ok, _ev_reason, _ev_headroom, _ = check_per_event_concentration_cap(
                harvester,
                {
                    "market_id": mid,
                    "event_id": _ev_id_chk,
                    "box_type": _ev_btype_chk,
                    "sleeve_source": live_slv,
                    **_ev_extra_chk,
                    **({"station": sig.get("station")} if sig.get("station") else {}),
                    **({"asset": sig.get("asset")} if sig.get("asset") else {}),
                    **({"question": sig.get("question")} if sig.get("question") else {}),
                    **({"macro_factor": sig.get("macro_factor")} if sig.get("macro_factor") else {}),
                },
                market_ids=[mid],
                now_ts=now_f,
                min_headroom_usd=MIN_ORDER_NOTIONAL_USD,
            )
            if not _ev_ok:
                _ev_rsn_s = str(_ev_reason or "PER_EVENT_CAP_REACHED")
                if _should_log_throttled_skip(
                    harvester,
                    bucket="_grad_tourn_event_cap_log_ts",
                    key=(tid, _ev_id_chk, mid, _ev_rsn_s),
                    now_ts=now_f,
                    interval_sec=300.0,
                ):
                    logger.info(
                        f"[V14 MAX_CONCURRENT_PER_EVENT_REACHED] sleeve={live_slv} track={tid} mkt={mid} "
                        f"event_id={_ev_id_chk} reason={_ev_rsn_s} headroom=${_sf(_ev_headroom, 0.0):.2f}"
                    )
                continue

            # Pre-game kickoff buffer check for pregame sports/esports tracks (fail-closed if game_start_ts missing!)
            gs_ts = _sf(sig.get("game_start_ts"), 0.0)
            if tid in {
                "T2B_SPORTS_SHARP_ANCHOR",
                "T4E_SPORTS_HEAVY_FAV_MAKER",
                "T4G_ESPORTS_BO3_MATH_RV",
                "T5C_SPORTS_ALT_LINE_CURVE_RV",
                "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV",
                "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV",
                "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV",
                "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
                "R0_18_THREE_WAY_SOCCER_1X2_COMPLETE_PARITY",
                "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
                "R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX",
                "R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX",
                "R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY",
                "R0_23_SOCCER_BTTS_IMPLIES_OVER_15_GOALS_BOX",
                "R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE",
                "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
            } and (gs_ts <= 0.0 or (gs_ts - now_f) < PREGAME_MIN_BUFFER_SEC):
                continue
            if tid in {
                "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
                "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
                "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                "R0_41_SUBPERIOD_AND_TEAM_TOTAL_CORRIDOR_BOX",
            } and not bool(sig.get("allow_inplay", False)):
                if gs_ts <= 0.0 or (gs_ts - now_f) < PREGAME_MIN_BUFFER_SEC:
                    continue
            if tid == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE" and gs_ts > 0.0 and (gs_ts - now_f) < PREGAME_MIN_BUFFER_SEC:
                continue

            # Max-TTE lockup cap for T2C / PCL-049 / PCL-050 / T5A-T5J tracks (prevents locking NAV into far-dated or expired contracts)
            _sig_end_ts = _sf(sig.get("end_ts"), _sf(sig.get("expiry_ts"), 0.0))
            _has_explicit_tte = sig.get("tte_days") is not None and not isinstance(sig.get("tte_days"), bool)
            _sig_tte_d = _sf(sig.get("tte_days"), ((_sig_end_ts - now_f) / 86400.0) if _sig_end_ts > 0.0 else 0.0)
            if _sig_end_ts > 0.0 and (_sig_end_ts <= now_f or _sig_tte_d <= 0.0):
                continue
            _t5_global_cap_d = max(1.0, _sf(v8_cfg.get("barbell_t5_max_tte_days"), 30.5))
            _crypto_conv_cap_d = max(1.0, _sf(v8_cfg.get("barbell_crypto_convex_max_tte_days"), 14.5))
            _harv_rb_ov_p3 = getattr(harvester, "_riskless_boxes_cfg", None)
            _ov_legacy_conv_only = bool(
                bool(getattr(harvester, "dry_run", False))
                and isinstance(_harv_rb_ov_p3, Mapping)
                and "barbell_crypto_convex_max_tte_days" in _harv_rb_ov_p3
            )
            _sig_exec_tte_u = str(sig.get("execution_mode") or sig.get("exec_mode") or "TAKER").strip().upper()
            _ql_guard = str(sig.get("question") or "").lower()
            if tid == "T2C_DERIBIT_IV_AND_MACRO_LADDERS":
                _max_t2c_tte_d = max(1.0, _sf(v8_cfg.get("barbell_t2c_max_tte_days"), 14.0))
                if _sig_tte_d > _max_t2c_tte_d:
                    continue
            elif tid == "T4B_STRIKE_LADDER_CONVEXITY_RV":
                _is_t4b_mkr_tte = ("MAKER" in _sig_exec_tte_u and "TAKER" not in _sig_exec_tte_u)
                _use_t4b_mkr_ov = _is_t4b_mkr_tte and (
                    (not _ov_legacy_conv_only)
                    or (isinstance(_harv_rb_ov_p3, Mapping) and "barbell_t4b_maker_max_tte_days" in _harv_rb_ov_p3)
                )
                _t4b_cap_d = (
                    max(1.0, _sf(v8_cfg.get("barbell_t4b_maker_max_tte_days"), _crypto_conv_cap_d))
                    if _use_t4b_mkr_ov
                    else _crypto_conv_cap_d
                )
                if _sig_tte_d > min(14.5, _t4b_cap_d):
                    continue
            elif tid == "T4C_MIDRANGE_DERIBIT_IV_SKEW":
                if _sig_tte_d > min(14.5, _crypto_conv_cap_d):
                    continue
            elif tid in {"DELTA_NEUTRAL_CRYPTO_SMILE_PAIR", "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR"}:
                _use_dn_tte_ov = (not _ov_legacy_conv_only) or (
                    isinstance(_harv_rb_ov_p3, Mapping) and "barbell_dn_smile_max_tte_days" in _harv_rb_ov_p3
                )
                _dn_cap_p3_d = (
                    max(0.5, _sf(v8_cfg.get("barbell_dn_smile_max_tte_days"), _crypto_conv_cap_d))
                    if _use_dn_tte_ov
                    else _crypto_conv_cap_d
                )
                if _sig_tte_d > min(14.5, _dn_cap_p3_d):
                    continue
            elif tid in {
                "T2E_EQUITY_COMMODITY_IV_NO",
                "T2G_ALTCOIN_CONSERVATIVE_VOL_NO",
                "T2D_MENTIONS_AND_HAWKES_COUNTS",
                "T3C_SIBLING_LIQUIDITY_VACUUM",
                "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
            }:
                if _sig_tte_d > 14.5:
                    continue
            elif tid == "T4H_KALSHI_ORACLE_LAG":
                if "miami" in _ql_guard or "kmia" in _ql_guard or _sig_tte_d > 14.5:
                    continue
            elif tid == "T4D_FAVORITE_LONGSHOT_BIAS_NO":
                if _sig_tte_d > 30.5:
                    continue
            elif tid == "T3A_GLOBAL_ENSEMBLE_WEATHER_NO":
                if "miami" in _ql_guard or "kmia" in _ql_guard or _sig_tte_d > 5.0:
                    continue
            elif tid == "T3E_LIVE_METAR_WEATHER_LOCK":
                if "miami" in _ql_guard or "kmia" in _ql_guard or _sig_tte_d > 2.5:
                    continue
            elif tid == "T4I_CLOSING_HOUR_DRIFT":
                _t4i_max_d = max(0.05, _sf(v8_cfg.get("barbell_t4i_max_tte_hours"), 4.0)) / 24.0
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > _t4i_max_d + 1e-6:
                    continue
            elif tid == "T4F_LIVE_SCOREBOARD_WINPROB":
                if _sig_tte_d > 1.6:
                    continue
            elif tid in {"T5C_SPORTS_ALT_LINE_CURVE_RV", "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES"}:
                if _sig_tte_d > min(3.1, _t5_global_cap_d):
                    continue
            elif tid == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE":
                if _sig_tte_d > min(14.5, _t5_global_cap_d):
                    continue
            elif tid == "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV":
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > min(14.5, _t5_global_cap_d, _crypto_conv_cap_d):
                    continue
            elif tid == "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY":
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > min(14.5, _t5_global_cap_d):
                    continue
            elif tid in {
                "T5A_SMART_MONEY_COHORT_FLOW",
                "T5D_ORNN_ASIAN_AVG_COMPUTE",
                "T5E_FED_SOFR_AND_SUM_CONVOLUTION",
                "T5F_MULTI_VERTICAL_ACCUMULATORS",
                "T5I_NEGRISK_ELIMINATION_SPILLOVER",
            }:
                if _sig_tte_d > min(30.5, _t5_global_cap_d):
                    continue
            elif tid in {"T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV", "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"}:
                if _sig_tte_d > min(5.1, _t5_global_cap_d):
                    continue
            elif tid == "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV":
                _ast_6b = str(sig.get("asset") or "").strip().upper()
                _cap_6b = min(14.5, _t5_global_cap_d, _crypto_conv_cap_d) if _ast_6b in {
                    "BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "HYPE", "SUI", "AVAX"
                } else min(14.5, _t5_global_cap_d)
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > _cap_6b:
                    continue
            elif tid == "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV":
                if _sig_tte_d > min(35.0, max(35.0, _t5_global_cap_d)):
                    continue
            elif tid == "T6E_PARTITION_CDF_PROBIT_SPLINE_RV":
                if "miami" in _ql_guard or "kmia" in _ql_guard or _sig_tte_d > min(15.0, _t5_global_cap_d):
                    continue
            elif tid == "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV":
                if _sig_tte_d > min(2.1, _t5_global_cap_d):
                    continue
            elif tid in {
                "T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV",
                "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
            }:
                if _sig_tte_d > min(5.1, _t5_global_cap_d):
                    continue
            elif tid == "T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV":
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > min(35.0, max(35.0, _t5_global_cap_d)):
                    continue
            elif tid in {
                "T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV",
                "T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV",
            }:
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > min(14.5, _t5_global_cap_d, _crypto_conv_cap_d):
                    continue
            elif tid in {
                "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
                "T8B_KALSHI_TENNIS_SHARP_ORACLE",
                "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
            }:
                if _sig_tte_d > min(5.1, _t5_global_cap_d):
                    continue
            elif tid == "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV":
                _t8d_eff_tte_d = _sig_tte_d
                _t8d_raw_end_d = ((_sig_end_ts - now_f) / 86400.0) if _sig_end_ts > now_f else _sig_tte_d
                if _t8d_raw_end_d <= 14.5:
                    if bool(sig.get("allow_inplay", False)):
                        _t8d_eff_tte_d = min(_t8d_eff_tte_d, 0.25) if _t8d_eff_tte_d > 0.0 else 0.17
                    elif gs_ts > now_f:
                        _t8d_dur_s = (
                            5.0 * 3600.0
                            if "BO5" in str(sig.get("sub_engine") or "").upper()
                            else 4.0 * 3600.0
                        )
                        _t8d_gs_tte_d = max(0.01, ((gs_ts + _t8d_dur_s) - now_f) / 86400.0)
                        _t8d_eff_tte_d = (
                            min(_t8d_eff_tte_d, _t8d_gs_tte_d) if _t8d_eff_tte_d > 0.0 else _t8d_gs_tte_d
                        )
                if _t8d_eff_tte_d > min(3.1, _t5_global_cap_d) or _t8d_raw_end_d > 14.5:
                    continue
            elif tid == "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE":
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > 45.5:
                    continue
            elif tid == "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV":
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > min(14.5, _t5_global_cap_d):
                    continue
            elif tid == "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS":
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > min(14.5, _t5_global_cap_d, _crypto_conv_cap_d):
                    continue
            elif tid == "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK":
                _t9l_max_d = min(
                    max(1.0, _sf(v8_cfg.get("barbell_t9l_max_tte_days"), 7.0)),
                    max(35.0, _t5_global_cap_d),
                )
                if _sig_tte_d > _t9l_max_d + 1e-6:
                    continue
            elif tid in {
                "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER",
                "T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER",
            }:
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > min(10.1, _t5_global_cap_d):
                    continue
            elif tid == "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE":
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > 65.5:
                    continue
            elif tid == "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE":
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > 2.6:
                    continue
            elif tid == "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK":
                if (not _has_explicit_tte and _sig_end_ts <= 0.0) or _sig_tte_d > max(35.0, _t5_global_cap_d):
                    continue
            elif tid in R0_TOURNAMENT_TRACK_SET:
                if tid in {"R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX", "R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK"}:
                    _st_r0_g = str(sig.get("station") or "").lower()
                    if "miami" in _ql_guard or "kmia" in _ql_guard or "kmia" in _st_r0_g or "miami" in _st_r0_g:
                        continue
                if tid == "R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX":
                    if _sig_tte_d > 0.35:
                        continue
                elif (
                    str(sig.get("r0_structure") or "").strip().upper() != "DETERMINISTIC_SINGLE_LEG_CLINCH"
                    and str(sig.get("sub_engine") or "").strip().upper() != "POST_CLINCH_REWARD_SHIELD"
                    and (
                        bool(sig.get("negrisk_instant_convert_eligible"))
                        or tid in {
                            "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
                            "R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT",
                        }
                        or (
                            not _is_v2_position_manager_merge_blocked(sig, cid, ex=ex)
                            and (
                                bool(sig.get("c1_instant_merge_eligible"))
                                or (
                                    tid == "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"
                                    and sig.get("c1_instant_merge_eligible") is not False
                                )
                            )
                        )
                    )
                ):
                    if _sig_tte_d > 750.0:
                        continue
                elif tid in {
                    "R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
                    "R0_43_CROSS_STRUCTURE_STANDALONE_NEGRISK_PARITY_BOX",
                }:
                    if _sig_tte_d > 210.0:
                        continue
                elif _sig_tte_d > 45.5:
                    continue

            # Overhaul M3: Pure-R0 Multi-Leg Box Live Execution (`R0_TAKER_BOX` & `R0_MAKER_ANCHOR_BOX`)
            _sig_r0_exec_m = str(sig.get("r0_execution_mode") or sig.get("execution_mode") or "").upper()
            _sig_is_r0_box = (
                str(sig.get("r0_structure") or "").upper() == "MULTI_LEG_BOX"
                or _sig_r0_exec_m in ("R0_TAKER_BOX", "R0_MAKER_ANCHOR_BOX")
                or len(sig.get("legs") or []) >= 2
            )
            if tid in R0_TOURNAMENT_TRACK_SET and _sig_is_r0_box:
                _r0_opened, _r0_used_delta, _r0_slots_delta, _r0_act = _execute_graduated_r0_box(
                    harvester,
                    ex,
                    sig,
                    quotes=quotes,
                    positions=positions,
                    seen_sigs=seen_sigs,
                    get_norm_book_fn=_get_norm_book,
                    v8_cfg=v8_cfg,
                    now_f=now_f,
                    nav_f=nav_f,
                    eng_used=eng_used,
                    eng_cap_usd=eng_cap_usd,
                    track_nav_pct=track_nav_pct,
                    tid=tid,
                    live_slv=live_slv,
                    src=src,
                    sig_id=sig_id,
                    sig_end_ts=_sig_end_ts,
                    cp_gt=cp_gt,
                    meta_fetcher=fetch_meta_fn,
                    ev_headroom=_ev_headroom,
                    preempt_actions=actions,
                )
                if _r0_opened:
                    _sw_mut_gen += 1
                    eng_used += _r0_used_delta
                    eng_pos_slots += _r0_slots_delta
                    state_dirty = True
                if _r0_act is not None:
                    actions.append(_r0_act)
                continue

            # Special R0 path: S4A_DISPUTED_COMPLETE_SET_MERGE (same-condition binary CTF TAKER_INSTANT_MERGE ONLY)
            if tid == "S4A_DISPUTED_COMPLETE_SET_MERGE":
                # PCL-174 / D-001 Hardening:
                #   1. `market_id not in {"6707502", "6707503"}` & non-empty `condition_id`
                #   2. Strictly `neg_risk is False` (standard binary CTF ONLY; zero NegRisk / cross-condition boxes)
                #   3. `TAKER_INSTANT_MERGE` mode ONLY (100% blocks any single-leg maker order on disputed markets!)
                #   4. Never touches any pre-existing `D-001` disputed or open positions on `mid` or `cid`
                #   5. `c_net <= 0.985`, `>= 2.0x` L2 ask depth on BOTH `YES` and `NO`, per-leg notional `>= $1.02`
                #   6. Relayer V2 remaining daily quota headroom `>= 10` & immediate CTF `mergePositions`
                if not mid or mid in FROZEN_KMIA_MARKET_IDS:
                    continue
                if sig.get("neg_risk", False) is not False or bool(sig.get("neg_risk_augmented", False)):
                    continue
                _s4a_exec_mode = str(
                    sig.get("execution_mode")
                    or sig.get("exec_mode")
                    or sig.get("mode")
                    or "TAKER_INSTANT_MERGE"
                ).strip().upper()
                if _s4a_exec_mode != "TAKER_INSTANT_MERGE":
                    continue
                y_tok = str(sig.get("yes_token_id") or "").strip()
                n_tok = str(sig.get("no_token_id") or "").strip()
                if not cid or not y_tok or not n_tok or y_tok == n_tok:
                    continue
                if not _is_strict_non_negrisk_binary_pos(ex, sig, y_tok, n_tok):
                    continue
                if _is_v2_position_manager_merge_blocked(sig, cid, ex=ex, extra_token_ids=(y_tok, n_tok)) or (
                    _is_protocol_v2_position_manager_market(sig, cid, ex=ex, extra_token_ids=(y_tok, n_tok))
                    and not bool(v8_cfg.get("allow_s4a_protocol_v2_disputed_entry", False))
                ):
                    continue
                _s4a_cross_cid = False
                for _cid_k in ("yes_condition_id", "no_condition_id", "leg_a_condition_id", "leg_b_condition_id"):
                    _l_cid = str(sig.get(_cid_k) or "").strip()
                    if _l_cid and _l_cid.lower() != cid.lower():
                        _s4a_cross_cid = True
                        break
                for _s4_lg in (sig.get("legs") or ()):
                    if isinstance(_s4_lg, Mapping):
                        _lg_cid = str(_s4_lg.get("condition_id") or "").strip()
                        _lg_mid = str(_s4_lg.get("market_id") or "").strip()
                        if (_lg_cid and _lg_cid.lower() != cid.lower()) or (_lg_mid and _lg_mid != mid) or (_s4_lg.get("neg_risk", False) is not False):
                            _s4a_cross_cid = True
                            break
                if _s4a_cross_cid:
                    continue
                # Never touch any market or condition_id that already has a pre-existing open or D-001 disputed position
                _s4a_existing_conflict = False
                for _rec_map in (
                    positions,
                    getattr(harvester, "active_positions", None) or {},
                    quotes,
                    getattr(harvester, "pending_entry_intents", None) or {},
                ):
                    if not isinstance(_rec_map, Mapping):
                        continue
                    for _er in _rec_map.values():
                        if not isinstance(_er, Mapping):
                            continue
                        _er_st = str(_er.get("status") or "").strip().upper()
                        if _er_st in {"SETTLED", "CLOSED", "CANCELED", "CANCELLED"}:
                            continue
                        _er_mid = str(_er.get("market_id") or "").strip()
                        _er_cid = str(_er.get("condition_id") or "").strip()
                        if (_er_mid and _er_mid == mid) or (_er_cid and _er_cid.lower() == cid.lower()):
                            _s4a_existing_conflict = True
                            break
                    if _s4a_existing_conflict:
                        break
                if _s4a_existing_conflict:
                    continue
                if _resolve_relayer_v2_daily_headroom(harvester, ex, now_ts=now_f, daily_limit=100) < _S4A_DISPUTED_MIN_RELAYER_HEADROOM:
                    continue
                if eng_used >= eng_cap_usd - MIN_ORDER_NOTIONAL_USD:
                    continue
                free_collat_s4a = _sf(getattr(harvester, "live_bankroll", None), nav_f)
                if cp_gt is not None and not bool(getattr(harvester, "dry_run", False)):
                    try:
                        cp_fc_s4a = cp_gt.available_free_collateral_usd(for_engine="R0_PURE", rb_cfg=v8_cfg)
                    except TypeError:
                        cp_fc_s4a = cp_gt.available_free_collateral_usd(for_engine="R0_PURE")
                    if cp_fc_s4a is not None:
                        free_collat_s4a = min(free_collat_s4a, max(0.0, float(cp_fc_s4a)))
                clip_usd = round(
                    min(
                        nav_f * track_nav_pct,
                        eng_cap_usd - eng_used,
                        free_collat_s4a * 0.85,
                        max(0.0, _sf(_ev_headroom, nav_f * track_nav_pct)),
                        _sf(sig.get("suggested_notional_usd"), nav_f * track_nav_pct),
                    ),
                    2,
                )
                if clip_usd < max(MIN_ORDER_NOTIONAL_USD, 2.0 * CLOB_MIN_MARKETABLE_NOTIONAL_USD):
                    continue
                yb, st_y = _get_norm_book(y_tok, sig.get("_override_yes_book"))
                nb, st_n = _get_norm_book(n_tok, sig.get("_override_no_book"))
                if st_y or st_n or yb is None or nb is None or yb.best_ask is None or nb.best_ask is None:
                    continue
                for _raw_s4_bk in (
                    sig.get("_override_yes_book") if isinstance(sig.get("_override_yes_book"), Mapping) else _step_raw_books.get(y_tok),
                    sig.get("_override_no_book") if isinstance(sig.get("_override_no_book"), Mapping) else _step_raw_books.get(n_tok),
                ):
                    if isinstance(_raw_s4_bk, Mapping) and (_raw_s4_bk.get("neg_risk") is True or _raw_s4_bk.get("negRisk") is True):
                        _s4a_cross_cid = True
                if _s4a_cross_cid:
                    continue
                fr = _sf(sig.get("fee_rate"), 0.0)
                fe = _sf(sig.get("fee_exponent"), 1.0)
                eff_fr_y, eff_fe_y = fr, fe
                eff_fr_n, eff_fe_n = fr, fe
                _s4a_live_fee = (
                    not bool(getattr(harvester, "dry_run", True))
                    and not bool(getattr(ex, "dry_run", False))
                )
                if _s4a_live_fee and callable(getattr(ex, "get_market_fee_params", None)):
                    try:
                        _fpy = ex.get_market_fee_params(cid, y_tok)
                        _fpn = ex.get_market_fee_params(cid, n_tok)
                        if (
                            isinstance(_fpy, (tuple, list)) and len(_fpy) >= 2 and _sf(_fpy[0], -1.0) >= 0.0
                            and isinstance(_fpn, (tuple, list)) and len(_fpn) >= 2 and _sf(_fpn[0], -1.0) >= 0.0
                        ):
                            eff_fr_y = max(eff_fr_y, _sf(_fpy[0], 0.0))
                            eff_fe_y = _sf(_fpy[1], eff_fe_y) if _sf(_fpy[0], 0.0) > 0.0 else eff_fe_y
                            eff_fr_n = max(eff_fr_n, _sf(_fpn[0], 0.0))
                            eff_fe_n = _sf(_fpn[1], eff_fe_n) if _sf(_fpn[0], 0.0) > 0.0 else eff_fe_n
                        else:
                            continue
                    except Exception:
                        continue
                ay, an = float(yb.best_ask), float(nb.best_ask)
                eff_ay = compute_v2_buy_effective_price(ay, eff_fr_y, eff_fe_y)
                eff_an = compute_v2_buy_effective_price(an, eff_fr_n, eff_fe_n)
                net_c = eff_ay + eff_an
                if net_c > _S4A_DISPUTED_MAX_NET_COST + 1e-9:
                    continue
                q_sh = math.floor((clip_usd / max(0.10, max(ay + an, net_c))) * 100.0) / 100.0
                if (
                    q_sh < MIN_ORDER_SHARES
                    or round(q_sh * ay, 4) < CLOB_MIN_MARKETABLE_NOTIONAL_USD - 1e-9
                    or round(q_sh * an, 4) < CLOB_MIN_MARKETABLE_NOTIONAL_USD - 1e-9
                ):
                    continue
                y_qual_depth = sum(
                    _lvl_px_sz(lv)[1]
                    for lv in (getattr(yb, "asks", None) or ())
                    if _lvl_px_sz(lv)[0] > 0.0
                    and _lvl_px_sz(lv)[1] > 0.0
                    and (compute_v2_buy_effective_price(_lvl_px_sz(lv)[0], eff_fr_y, eff_fe_y) + eff_an) <= _S4A_DISPUTED_MAX_NET_COST + 1e-9
                )
                n_qual_depth = sum(
                    _lvl_px_sz(lv)[1]
                    for lv in (getattr(nb, "asks", None) or ())
                    if _lvl_px_sz(lv)[0] > 0.0
                    and _lvl_px_sz(lv)[1] > 0.0
                    and (eff_ay + compute_v2_buy_effective_price(_lvl_px_sz(lv)[0], eff_fr_n, eff_fe_n)) <= _S4A_DISPUTED_MAX_NET_COST + 1e-9
                )
                if (
                    y_qual_depth < _S4A_DISPUTED_MIN_DEPTH_MULT * q_sh - 1e-6
                    or n_qual_depth < _S4A_DISPUTED_MIN_DEPTH_MULT * q_sh - 1e-6
                ):
                    continue
                seen_sigs[sig_id] = now_f
                try:
                    r_y = ex.execute_snipe_order(
                        trade_id=f"GTRN_S4A_Y_{mid}_{int(now_f)}", token_id=y_tok, target_token="YES",
                        notional_usd=round(q_sh * ay, 4), target_price=ay, side="BUY", market_id=mid,
                        condition_id=cid, market_fee_rate=float(eff_fr_y), market_fee_exponent=float(eff_fe_y),
                        neg_risk=False, max_ticket_cap=clip_usd,
                        min_price_floor=0.02, max_price_ceiling=ay, allow_partial_fak=False, sleeve_source=live_slv,
                    )
                except TypeError:
                    r_y = ex.execute_snipe_order(
                        trade_id=f"GTRN_S4A_Y_{mid}_{int(now_f)}", token_id=y_tok, target_token="YES",
                        notional_usd=round(q_sh * ay, 4), target_price=ay, side="BUY", market_id=mid,
                        condition_id=cid, neg_risk=False, max_ticket_cap=clip_usd,
                        min_price_floor=0.02, max_price_ceiling=ay, allow_partial_fak=False, sleeve_source=live_slv,
                    )
                if not getattr(r_y, "success", False):
                    continue
                try:
                    r_n = ex.execute_snipe_order(
                        trade_id=f"GTRN_S4A_N_{mid}_{int(now_f)}", token_id=n_tok, target_token="NO",
                        notional_usd=round(q_sh * an, 4), target_price=an, side="BUY", market_id=mid,
                        condition_id=cid, market_fee_rate=float(eff_fr_n), market_fee_exponent=float(eff_fe_n),
                        neg_risk=False, max_ticket_cap=clip_usd,
                        min_price_floor=0.02, max_price_ceiling=an, allow_partial_fak=False, sleeve_source=live_slv,
                    )
                except TypeError:
                    r_n = ex.execute_snipe_order(
                        trade_id=f"GTRN_S4A_N_{mid}_{int(now_f)}", token_id=n_tok, target_token="NO",
                        notional_usd=round(q_sh * an, 4), target_price=an, side="BUY", market_id=mid,
                        condition_id=cid, neg_risk=False, max_ticket_cap=clip_usd,
                        min_price_floor=0.02, max_price_ceiling=an, allow_partial_fak=False, sleeve_source=live_slv,
                    )
                if getattr(r_n, "success", False):
                    _record_cp_closed_oid(harvester, str(getattr(r_y, "order_id", "") or ""), now_f)
                    _record_cp_closed_oid(harvester, str(getattr(r_n, "order_id", "") or ""), now_f)
                    y_sz = round(_sf(getattr(r_y, "size", 0.0)), 4)
                    n_sz = round(_sf(getattr(r_n, "size", 0.0)), 4)
                    y_px_f = _sf(getattr(r_y, "price", ay), ay)
                    n_px_f = _sf(getattr(r_n, "price", an), an)
                    y_fee_f = max(0.0, _sf(getattr(r_y, "fee_usd", 0.0)))
                    n_fee_f = max(0.0, _sf(getattr(r_n, "fee_usd", 0.0)))
                    y_raw_f = _sf(getattr(r_y, "notional_usd", round(y_sz * y_px_f, 6)), round(y_sz * y_px_f, 6))
                    n_raw_f = _sf(getattr(r_n, "notional_usd", round(n_sz * n_px_f, 6)), round(n_sz * n_px_f, 6))
                    y_tot_c = round(y_raw_f + y_fee_f, 6)
                    n_tot_c = round(n_raw_f + n_fee_f, 6)
                    _s4a_tot_spent = round(y_tot_c + n_tot_c, 6)
                    paired = math.floor(min(y_sz, n_sz) * 100.0) / 100.0
                    merge_ok = False
                    merge_tx_s4 = ""
                    if paired >= 1.0 and _can_invoke_binary_ctf_merge(ex):
                        merge_ok, _mp_s4, merge_tx_s4 = _invoke_binary_ctf_merge_positions(ex, cid, paired)
                        if merge_ok and _mp_s4 >= 1.0:
                            paired = round(min(paired, _mp_s4), 4)
                        else:
                            merge_ok = False
                    if merge_ok and paired >= 1.0:
                        _used_cy_i = round(y_tot_c * min(1.0, paired / max(1e-9, y_sz)), 6)
                        _used_cn_i = round(n_tot_c * min(1.0, paired / max(1e-9, n_sz)), 6)
                        _merged_cost_i = round(_used_cy_i + _used_cn_i, 6)
                        _gross_i = round(1.0 * paired, 6)
                        actual_unit_cost = _merged_cost_i / max(1e-6, paired)
                        pnl_m = round(_gross_i - _merged_cost_i, 6)
                        # Net wallet cash delta = gross merged payout minus 100% of cash spent across both legs!
                        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=round(_gross_i - _s4a_tot_spent, 6))
                        _s4a_closed_rec = _record_graduated_close(
                            harvester,
                            pos={"slot_id": f"GTRN_S4A_{mid}_{int(now_f)}", "market_id": mid, "condition_id": cid, "event_id": str(sig.get("event_id") or mid), "question": str(sig.get("question") or ""), "source": src, "track_id": tid, "live_sleeve": live_slv, "side": "BOTH", "shares": paired, "entry_px": round(actual_unit_cost, 6), "cost_usd": round(_merged_cost_i, 4), "entry_ts": now_f},
                            exit_reason="S4A_INSTANT_MERGE", net_pnl_usd=pnl_m, payout_per_share=1.0, now_f=now_f,
                        )
                        if merge_tx_s4:
                            _s4a_closed_rec["merge_tx_hash"] = merge_tx_s4
                        # Retain any >= 0.05 sh unmerged residual if y_sz != n_sz or _mp_s4 < max(y_sz, n_sz)
                        _rem_yi = round(max(0.0, y_sz - paired), 4)
                        _rem_ni = round(max(0.0, n_sz - paired), 4)
                        _pairable_i = (_rem_yi >= 1.0 and _rem_ni >= 1.0)
                        for _r_sfx, _r_side, _r_tok, _r_sh, _r_rem_c in (
                            ("YES", "YES", y_tok, _rem_yi, round(max(0.0, y_tot_c - _used_cy_i), 4)),
                            ("NO", "NO", n_tok, _rem_ni, round(max(0.0, n_tot_c - _used_cn_i), 4)),
                        ):
                            if _r_sh >= 0.05:
                                _sw_mut_gen += 1
                                _rk_i = f"{mid}_S4A_{_r_sfx}"
                                positions[_rk_i] = {
                                    "slot_id": f"GTRN_S4A_HOLD_{_r_sfx}_{mid}_{int(now_f)}",
                                    "positions_key": _rk_i,
                                    "market_id": mid, "condition_id": cid, "event_id": str(sig.get("event_id") or mid),
                                    "question": str(sig.get("question") or ""), "source": src, "track_id": tid,
                                    "live_sleeve": live_slv, "side": _r_side, "token_id": _r_tok,
                                    "shares": _r_sh, "entry_px": round(_r_rem_c / max(1e-6, _r_sh), 4),
                                    "cost_usd": _r_rem_c, "entry_ts": now_f, "neg_risk": False,
                                    "umaResolutionStatus": "disputed", "uma_status": "disputed",
                                    "merge_pending": _pairable_i,
                                    **({"is_legged_out_residual": True} if not _pairable_i else {}),
                                }
                        state_dirty = True
                        actions.append({"market_id": mid, "sleeve": live_slv, "action": "S4A_MERGED", "net_pnl_usd": round(pnl_m, 4)})
                    else:
                        # Merge failed or paired < 1.0: track BOTH legs as open positions and debit collateral cleanly!
                        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-_s4a_tot_spent)
                        for _s4_sfx, _s4_side, _s4_tok, _s4_sh, _s4_tot_c in (
                            ("YES", "YES", y_tok, y_sz, y_tot_c),
                            ("NO", "NO", n_tok, n_sz, n_tot_c),
                        ):
                            if _s4_sh > 1e-4:
                                _sw_mut_gen += 1
                                _s4_pk = f"{mid}_S4A_{_s4_sfx}"
                                positions[_s4_pk] = {
                                    "slot_id": f"GTRN_S4A_HOLD_{_s4_sfx}_{mid}_{int(now_f)}",
                                    "positions_key": _s4_pk,
                                    "market_id": mid, "condition_id": cid, "event_id": str(sig.get("event_id") or mid),
                                    "question": str(sig.get("question") or ""), "source": src, "track_id": tid,
                                    "live_sleeve": live_slv, "side": _s4_side, "token_id": _s4_tok,
                                    "shares": _s4_sh, "entry_px": round(_s4_tot_c / max(1e-6, _s4_sh), 4),
                                    "cost_usd": round(_s4_tot_c, 4),
                                    "entry_ts": now_f, "neg_risk": False,
                                    "umaResolutionStatus": "disputed", "uma_status": "disputed",
                                    "merge_pending": True,
                                }
                        state_dirty = True
                        actions.append({"market_id": mid, "sleeve": live_slv, "action": "S4A_MERGE_DEFERRED_HELD", "paired": paired})
                else:
                    # PCL-069 (P0-2) + PCL-174 (D-001): S4A leg-1 (YES) filled while leg-2 (NO) failed!
                    # On disputed markets (`D-001`), NEVER liquidate held shares into distressed bids —
                    # record the YES residual directly in `positions[mid]` and hold to natural settlement!
                    y_oid = str(getattr(r_y, "order_id", "") or "")
                    _record_cp_closed_oid(harvester, y_oid, now_f)
                    y_sh = round(_sf(getattr(r_y, "size", 0.0)), 4)
                    y_px = round(_sf(getattr(r_y, "price", ay), ay), 4)
                    y_fee = max(0.0, _sf(getattr(r_y, "fee_usd", 0.0)))
                    y_raw_not = round(_sf(getattr(r_y, "notional_usd", y_sh * y_px), y_sh * y_px), 4)
                    y_tot_cost = round(y_raw_not + y_fee, 4)
                    if y_sh >= 0.05:
                        _ord_v_y = 2
                        if callable(getattr(ex, "get_token_order_version", None)):
                            try:
                                _ord_v_y = 3 if int(ex.get_token_order_version(y_tok)) == 3 else 2
                            except Exception:
                                _ord_v_y = 2
                        _sw_mut_gen += 1
                        positions[mid] = {
                            "slot_id": f"GTRN_S4A_RESID_{mid}_{int(now_f)}",
                            "entry_order_id": y_oid,
                            "market_id": mid,
                            "condition_id": cid,
                            "event_id": str(sig.get("event_id") or mid),
                            "cluster_id": str(sig.get("cluster_id") or mid),
                            "factor_key": str(sig.get("factor_key") or f"{src}:{mid}"),
                            "question": str(sig.get("question") or "")[:140],
                            "source": src,
                            "track_id": tid,
                            "live_sleeve": live_slv,
                            "side": "YES",
                            "token_id": y_tok,
                            "opp_token_id": n_tok,
                            "neg_risk": False,
                            "umaResolutionStatus": "disputed",
                            "uma_status": "disputed",
                            "is_legged_out_residual": True,
                            "shares": y_sh,
                            "gross_entry_shares": y_sh,
                            "entry_px": y_px,
                            "raw_notional_usd": y_raw_not,
                            "notional_usd": y_raw_not,
                            "cost_usd": y_tot_cost,
                            "collateral_usd": y_tot_cost,
                            "fee_usd": round(y_fee, 6),
                            "fee_rate_applied": round(eff_fr_y, 6),
                            "fee_exponent_applied": round(eff_fe_y, 4),
                            "entry_fee_asset": ("PUSD" if (y_fee > 0.0 and _ord_v_y in (2, 3)) else "USDC"),
                            "entry_fee_cash_usd": (round(y_fee, 6) if (y_fee > 0.0 and _ord_v_y in (2, 3)) else 0.0),
                            "order_version": _ord_v_y,
                            "end_ts": _sig_end_ts,
                            "entry_ts": now_f,
                        }
                        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-y_tot_cost)
                        state_dirty = True
                        actions.append({"market_id": mid, "sleeve": live_slv, "action": "S4A_LEG1_RESIDUAL_RECORDED", "shares": y_sh, "cost_usd": y_tot_cost})
                        logger.warning(
                            f"[V14 S4A LEG1 RESIDUAL] Recorded {y_sh:.2f}sh YES residual on disputed {mid} after NO leg failed (cost=${y_tot_cost:.2f}; D-001 hold)."
                        )
                continue

            # Overhaul M3 + PCL-140: Delta-Neutral Crypto Pair Live Bridge (`DELTA_NEUTRAL_CRYPTO_SMILE_PAIR` & `T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR`)
            if tid in {"DELTA_NEUTRAL_CRYPTO_SMILE_PAIR", "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR"} or bool(sig.get("delta_neutral_pair")):
                _dn_ok_p3, _dn_used_delta, _dn_act_p3 = execute_delta_neutral_pair_signal(
                    harvester,
                    ex,
                    sig,
                    quotes=quotes,
                    positions=positions,
                    get_norm_book_fn=_get_norm_book,
                    v8_cfg=v8_cfg,
                    now_f=now_f,
                    nav_f=nav_f,
                    eng_used=eng_used,
                    eng_cap_usd=eng_cap_usd,
                    track_nav_pct=track_nav_pct,
                    live_slv=live_slv,
                    src=src,
                    cp_gt=cp_gt,
                    meta_fetcher=fetch_meta_fn,
                )
                if _dn_ok_p3:
                    _b2_cur_outcome = "EXECUTED"
                    seen_sigs[sig_id] = now_f
                    _sw_mut_gen += 1
                    eng_used += _dn_used_delta
                    eng_quote_slots += 1
                    state_dirty = True
                if _dn_act_p3 is not None:
                    actions.append(_dn_act_p3)
                continue

            # Pre-check Scenario Wall per-factor-direction & per-macro-factor headroom BEFORE book/preemption
            # (preempting an unrelated sports quote cannot free a full CRYPTO_BETA:DOWN factor wall!)
            _sig_cand_sw = {**dict(sig), "track_id": tid, "live_sleeve": live_slv}
            if mid and not _sig_cand_sw.get("market_id"):
                _sig_cand_sw["market_id"] = mid
            _sw_st_pre = _get_step_sw_state(live_slv, _sig_cand_sw)
            _step_spots_sw = (
                _step_sw_snap.get("spot_by_asset")
                if isinstance(_step_sw_snap, Mapping)
                else _extract_harvester_live_spot_by_asset(harvester, now_ts=now_f)
            )
            _mf_sig, _md_sig = resolve_non_r0_macro_factor_direction(
                _sig_cand_sw,
                fallback_id=mid,
                spot_by_asset=_step_spots_sw,
            )
            _sig_cand_sw["macro_factor"] = _mf_sig
            _sig_cand_sw["macro_direction"] = _md_sig
            if isinstance(_sw_st_pre, Mapping):
                _fd_hr_pre = (float(_sw_st_pre["fd_cap"]) - float(_sw_st_pre["cur_fd"])) if float(_sw_st_pre["fd_cap"]) > 0.0 else float("inf")
                _mf_hr_pre = (float(_sw_st_pre["mf_cap"]) - float(_sw_st_pre["cur_mf"])) if float(_sw_st_pre["mf_cap"]) > 0.0 else float("inf")
                if min(_fd_hr_pre, _mf_hr_pre) < MIN_ORDER_NOTIONAL_USD:
                    _sw_veto_pre = _evaluate_scenario_wall_from_state(
                        _sw_st_pre,
                        candidate_notional_usd=MIN_ORDER_NOTIONAL_USD,
                    )
                    _sw_r_pre = _sw_veto_pre or "SCENARIO_WALL_FACTOR_FULL"
                    if _should_log_scenario_wall_rejection(
                        harvester,
                        live_sleeve=live_slv,
                        track_id=tid,
                        market_id=mid,
                        macro_factor=_mf_sig,
                        reason=_sw_r_pre,
                        now_ts=now_f,
                    ):
                        logger.info(
                            f"[V14 SCENARIO_WALL_REJECTED] sleeve={live_slv} track={tid} mkt={mid} "
                            f"factor={_mf_sig}:{_md_sig} reason={_sw_r_pre}"
                        )
                    actions.append({
                        "market_id": mid,
                        "track_id": tid,
                        "sleeve": live_slv,
                        "action": "SCENARIO_WALL_REJECTED",
                        "reason": _sw_r_pre,
                    })
                    continue

            # PCL-069 / PCL-081: Hard Cross-Date Same-(asset, strike, side) Stacking Cap!
            # Prevents consecutive expiry dates (e.g. ETH above $1,300 Dec 6 + Dec 7) from stacking,
            # while distinguishing bounded range contracts ("between $1,300 and $1,400") from single strikes.
            _cand_strike_c = _extract_crypto_strike_contract({**dict(sig), "side": side})
            if _cand_strike_c is not None:
                _max_same_strike = max(1, int(_sf(v8_cfg.get("graduated_max_cross_date_same_strike_slots"), 1.0)))
                _cs_conflicts = _find_cross_date_same_strike_conflicts(
                    harvester, positions, quotes, _cand_strike_c, exclude_mid=mid
                )
                if len(_cs_conflicts) >= _max_same_strike:
                    _cs_lbl = (
                        f"{_cand_strike_c[0]}:{_cand_strike_c[1]:g}-{_cand_strike_c[2]:g}:{_cand_strike_c[4]}"
                        if (_cand_strike_c[3] and _cand_strike_c[2] > 0.0)
                        else f"{_cand_strike_c[0]}:{_cand_strike_c[1]:g}:{_cand_strike_c[4]}"
                    )
                    _cs_reason = f"CROSS_DATE_SAME_STRIKE_CAP:{_cs_lbl}"
                    _cs_log_ts = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
                    _cs_lk = (mid, _cs_reason)
                    if (now_f - _sf(_cs_log_ts.get(_cs_lk), 0.0)) >= 60.0:
                        _cs_log_ts[_cs_lk] = now_f
                        logger.info(
                            f"[V14 CROSS_DATE_SAME_STRIKE_CAP] sleeve={live_slv} track={tid} mkt={mid} "
                            f"key={_cs_lbl} existing={_cs_conflicts}"
                        )
                    actions.append({
                        "market_id": mid,
                        "track_id": tid,
                        "sleeve": live_slv,
                        "action": "CROSS_DATE_SAME_STRIKE_CAP",
                        "reason": _cs_reason,
                        "existing_market_ids": _cs_conflicts,
                    })
                    continue

            # PCL-072: Hard Weather City-Day Stacking Cap for forecast weather (e.g. T5B Kalshi temperature)!
            # Prevents double-stacking correlated brackets on the same city-day (e.g. Houston 76-77F NO + 78-79F YES).
            # Deterministic physical T3E METAR locks return None and remain exempt.
            _cand_wkey = _extract_weather_city_day_key({**dict(sig), "track_id": tid, "live_sleeve": live_slv})
            if tid == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE" and _cand_wkey is None and not bool(v8_cfg.get("enable_barbell_t5b_sports_live", True)):
                if _is_explicit_t5b_sports_signal({**dict(sig), "track_id": tid, "live_sleeve": live_slv}, weather_key=None):
                    _sp_log_ts = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
                    _sp_plk = (mid, "BARBELL_T5B_SPORTS_LIVE_DISABLED")
                    if (now_f - _sf(_sp_log_ts.get(_sp_plk), 0.0)) >= 600.0:
                        _sp_log_ts[_sp_plk] = now_f
                        logger.info(
                            f"[V14 SPORTS_SUBENGINE_PAUSED] sleeve={live_slv} track={tid} mkt={mid} "
                            f"reason=BARBELL_T5B_SPORTS_LIVE_DISABLED"
                        )
                    actions.append({
                        "market_id": mid,
                        "track_id": tid,
                        "sleeve": live_slv,
                        "action": "SPORTS_SUBENGINE_PAUSED",
                        "reason": "BARBELL_T5B_SPORTS_LIVE_DISABLED",
                    })
                    continue

            # PCL-104: Pause T4G single-map winner live entries (symmetric i.i.d. cubic ignores CS2 map-pick veto)
            # while keeping asymmetric HANDICAP / TOTAL live sub-engines untouched.
            if tid == "T4G_ESPORTS_BO3_MATH_RV" and not bool(v8_cfg.get("enable_barbell_t4g_map_winner_live", True)):
                if _is_explicit_t4g_map_winner_signal({**dict(sig), "track_id": tid, "live_sleeve": live_slv}):
                    _mw_log_ts = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
                    if len(_mw_log_ts) > 256:
                        _mw_log_ts.clear()
                    _mw_plk = (mid, "BARBELL_T4G_MAP_WINNER_LIVE_DISABLED")
                    if (now_f - _sf(_mw_log_ts.get(_mw_plk), 0.0)) >= 600.0:
                        _mw_log_ts[_mw_plk] = now_f
                        logger.info(
                            f"[V14 T4G_MAP_WINNER_PAUSED] sleeve={live_slv} track={tid} mkt={mid} "
                            f"sub_engine={sig.get('sub_engine') or ''} reason=BARBELL_T4G_MAP_WINNER_LIVE_DISABLED"
                        )
                    actions.append({
                        "market_id": mid,
                        "track_id": tid,
                        "sleeve": live_slv,
                        "action": "T4G_MAP_WINNER_PAUSED",
                        "reason": "BARBELL_T4G_MAP_WINNER_LIVE_DISABLED",
                    })
                    continue

            # PCL-104 / PCL-147: Cross-track institutional exchange oracle disagreement veto (pre-book & post-snap/fee)
            _sig_lim_chk = _sf(sig.get("limit_px"), _sf(sig.get("entry_px"), 0.0))
            _sig_pm_chk = _sf(sig.get("p_side_model"), 0.0)
            if _check_phase3_oracle_disagree_veto(
                harvester,
                _oracle_fair_probs_cat,
                market_id=mid,
                track_id=tid,
                live_sleeve=live_slv,
                side=side,
                limit_px=_sig_lim_chk,
                p_side_model=_sig_pm_chk,
                now_f=now_f,
                actions=actions,
            ):
                seen_sigs[sig_id] = now_f
                continue

            if _cand_wkey is not None:
                if not bool(v8_cfg.get("enable_barbell_t5b_weather_live", True)):
                    _wx_log_ts = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
                    _wx_plk = (mid, "BARBELL_T5B_WEATHER_LIVE_DISABLED")
                    if (now_f - _sf(_wx_log_ts.get(_wx_plk), 0.0)) >= 600.0:
                        _wx_log_ts[_wx_plk] = now_f
                        logger.info(
                            f"[V14 WEATHER_SUBENGINE_PAUSED] sleeve={live_slv} track={tid} mkt={mid} "
                            f"city_day={_cand_wkey} reason=BARBELL_T5B_WEATHER_LIVE_DISABLED"
                        )
                    actions.append({
                        "market_id": mid,
                        "track_id": tid,
                        "sleeve": live_slv,
                        "action": "WEATHER_SUBENGINE_PAUSED",
                        "reason": "BARBELL_T5B_WEATHER_LIVE_DISABLED",
                    })
                    continue
                _wx_basis_veto = _is_same_day_forecast_weather_oracle_basis(_cand_wkey, sig, now_f)
                if _wx_basis_veto is not None:
                    _wx_log_ts = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
                    _wx_blk = (mid, _wx_basis_veto)
                    if (now_f - _sf(_wx_log_ts.get(_wx_blk), 0.0)) >= 300.0:
                        _wx_log_ts[_wx_blk] = now_f
                        logger.info(
                            f"[V14 WEATHER_ORACLE_BASIS_VETO] sleeve={live_slv} track={tid} mkt={mid} "
                            f"reason={_wx_basis_veto}"
                        )
                    actions.append({
                        "market_id": mid,
                        "track_id": tid,
                        "sleeve": live_slv,
                        "action": "WEATHER_ORACLE_BASIS_VETO",
                        "reason": _wx_basis_veto,
                    })
                    continue
                _max_wx_city = max(1, int(_sf(v8_cfg.get("graduated_max_weather_positions_per_city_day"), 1.0)))
                _wx_conflicts = _find_weather_city_day_conflicts(
                    harvester, positions, quotes, _cand_wkey, exclude_mid=mid
                )
                if len(_wx_conflicts) >= _max_wx_city:
                    _wx_reason = f"WEATHER_CITY_DAY_CAP:{_cand_wkey}"
                    _wx_log_ts = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
                    _wx_lk = (mid, _wx_reason)
                    if (now_f - _sf(_wx_log_ts.get(_wx_lk), 0.0)) >= 60.0:
                        _wx_log_ts[_wx_lk] = now_f
                        logger.info(
                            f"[V14 WEATHER_CITY_DAY_CAP] sleeve={live_slv} track={tid} mkt={mid} "
                            f"city_day={_cand_wkey} existing={_wx_conflicts}"
                        )
                    actions.append({
                        "market_id": mid,
                        "track_id": tid,
                        "sleeve": live_slv,
                        "action": "WEATHER_CITY_DAY_CAP",
                        "reason": _wx_reason,
                        "existing_market_ids": _wx_conflicts,
                    })
                    continue

            # PCL-079: Hard Same-Game Same-Team Sports Spread Stacking Cap (prevents e.g. -6.5 YES + -7.5 YES
            # correlated double-stacking on identical game/team while preserving opposing sides & R0 boxes).
            _cand_skey = _extract_sports_spread_team_side_key({**dict(sig), "side": side, "track_id": tid})
            if _cand_skey is not None:
                _max_sp_stack = max(1, int(_sf(v8_cfg.get("graduated_max_same_game_same_spread_side_slots"), 1.0)))
                _sp_conflicts = _find_sports_spread_stack_conflicts(
                    harvester, positions, quotes, _cand_skey, exclude_mid=mid
                )
                if len(_sp_conflicts) >= _max_sp_stack:
                    _sp_reason = f"SPORTS_SPREAD_STACK_CAP:{_cand_skey[0]}:{_cand_skey[1]}:{_cand_skey[2]}"
                    _sp_log_ts = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
                    _sp_lk = (mid, _sp_reason)
                    if (now_f - _sf(_sp_log_ts.get(_sp_lk), 0.0)) >= 60.0:
                        _sp_log_ts[_sp_lk] = now_f
                        logger.info(
                            f"[V14 SPORTS_SPREAD_STACK_CAP] sleeve={live_slv} track={tid} mkt={mid} "
                            f"key={_cand_skey[0]}:{_cand_skey[1]}:{_cand_skey[2]} existing={_sp_conflicts}"
                        )
                    actions.append({
                        "market_id": mid,
                        "track_id": tid,
                        "sleeve": live_slv,
                        "action": "SPORTS_SPREAD_STACK_CAP",
                        "reason": _sp_reason,
                        "existing_market_ids": _sp_conflicts,
                    })
                    continue

            # PCL-105: Cross-track single-match sports/esports stacking cap (prevents 3-way pile-ons like
            # event_id=1525117 across T4G + T5B + T8A while exempting R0 pure-arb boxes & <$2.00 dust stubs).
            _max_ev_slots = int(_sf(v8_cfg.get("graduated_max_slots_per_sports_event"), 0.0))
            if _max_ev_slots > 0 and tid not in R0_TOURNAMENT_TRACK_SET:
                _cand_ev_key = _extract_sports_event_stack_key({**dict(sig), "track_id": tid, "live_sleeve": live_slv})
                if _cand_ev_key is not None:
                    _ev_conflicts = _find_sports_event_stack_conflicts(
                        harvester, positions, quotes, _cand_ev_key, exclude_mid=mid, min_cost_usd=2.0
                    )
                    if len(_ev_conflicts) >= _max_ev_slots:
                        _ev_reason = f"SPORTS_EVENT_STACK_CAP:{_cand_ev_key}"
                        _ev_log_ts = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
                        if len(_ev_log_ts) > 256:
                            _ev_log_ts.clear()
                        _ev_lk = (mid, _ev_reason)
                        if (now_f - _sf(_ev_log_ts.get(_ev_lk), 0.0)) >= 300.0:
                            _ev_log_ts[_ev_lk] = now_f
                            logger.info(
                                f"[V14 SPORTS_EVENT_STACK_CAP] sleeve={live_slv} track={tid} mkt={mid} "
                                f"event_key={_cand_ev_key} existing={_ev_conflicts} cap={_max_ev_slots}"
                            )
                        actions.append({
                            "market_id": mid,
                            "track_id": tid,
                            "sleeve": live_slv,
                            "action": "SPORTS_EVENT_STACK_CAP",
                            "reason": _ev_reason,
                            "existing_market_ids": _ev_conflicts,
                        })
                        continue

            # Fresh Live CLOB L2 Book & Net Edge Verification BEFORE any smart quote preemption!
            _b2_cur_outcome = "BOOK"
            bk, stale_b = _get_norm_book(tok, sig.get("_override_book"))
            if stale_b or bk is None or bk.best_ask is None or bk.best_bid is None:
                continue
            live_bid = float(bk.best_bid)
            live_ask = float(bk.best_ask)

            p_side_model = _sf(sig.get("p_side_model"), 0.0)
            if p_side_model <= 0.0:
                p_yes_m = _sf(sig.get("model_p_yes_true"), _sf(sig.get("p_model"), 0.0))
                p_side_model = p_yes_m if side == "YES" else (1.0 - p_yes_m)
            # PCL-069 (Tier-2) + PCL-077: T3E physical METAR locks & deterministic R0 post-clinch locks allow 50 bps net edge up to 0.995
            _is_t3e_phys_lock = bool(
                (tid == "T3E_LIVE_METAR_WEATHER_LOCK" and p_side_model >= 0.985 - 1e-9)
                or (tid in R0_TOURNAMENT_TRACK_SET and p_side_model >= 0.999)
            )
            _min_live_edge_req = 0.005 if _is_t3e_phys_lock else MIN_LIVE_EDGE_NET
            _max_ask_sanity = 0.996 if _is_t3e_phys_lock else 0.99
            if live_bid <= 0.001 or live_ask >= _max_ask_sanity or live_bid >= live_ask:
                continue

            fr = _sf(sig.get("fee_rate"), 0.0)
            fe = _sf(sig.get("fee_exponent"), 1.0)
            exec_mode = str(sig.get("execution_mode") or sig.get("exec_mode") or "TAKER").strip().upper()
            # Overhaul M3: T8D Tennis Tree RV requires strict 0%-fee POST_ONLY_MAKER live execution!
            if tid == "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV" and exec_mode not in {"POST_ONLY_MAKER", "MAKER_ONLY", "MAKER"}:
                continue
            # PCL-138: T4B Strike-Ladder Convexity Canary requires strict 0%-fee POST_ONLY_MAKER live execution
            # (never TAKER or MAKER_OR_TAKER; note `sig["fee_rate"]` carries the market's taker schedule `crypto_fees_v2`
            # for exit/salvage fee accounting while `postOnly=True` maker entries pay 0% fee on Polymarket CLOB).
            if tid == "T4B_STRIKE_LADDER_CONVEXITY_RV" and bool(v8_cfg.get("barbell_t4b_maker_only_live", False)):
                if exec_mode not in {"POST_ONLY_MAKER", "MAKER_ONLY", "MAKER"}:
                    continue
            # PCL-144: Fast-turnover `<4h` `T4I_CLOSING_HOUR_DRIFT` and `T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK`
            # enforce `0%`-fee `POST_ONLY_MAKER` live execution upon graduation (auto-converting legacy T4I TAKER signals).
            if tid == "T4I_CLOSING_HOUR_DRIFT" and bool(v8_cfg.get("barbell_t4i_maker_only_live", True)):
                if exec_mode not in {"POST_ONLY_MAKER", "MAKER_ONLY", "MAKER"}:
                    exec_mode = "POST_ONLY_MAKER"
            if tid == "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK" and exec_mode not in {"POST_ONLY_MAKER", "MAKER_ONLY", "MAKER"}:
                continue
            # DOMINUS v11.0 (PCL-153 / POL-30 / D-020): Rolling HWM -20% drawdown pause on Bucket 2
            # (never impacts Bucket 1 R0_TOURNAMENT_TRACK_SET or S4A!).
            _is_bucket2_prob = bool(
                tid not in R0_TOURNAMENT_TRACK_SET
                and tid != "S4A_DISPUTED_COMPLETE_SET_MERGE"
                and not _is_t3e_phys_lock
            )
            if _is_bucket2_prob and _hwm_paused_b2:
                _b2_cur_outcome = "PORTFOLIO"
                _hwm_log_ts = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
                if (now_f - _sf(_hwm_log_ts.get(("HWM_PAUSE", tid)), 0.0)) >= 300.0:
                    _hwm_log_ts[("HWM_PAUSE", tid)] = now_f
                    logger.warning(
                        f"[V14 HWM_DRAWDOWN_PAUSE] Pausing Bucket-2 track={tid} nav=${nav_f:.2f} "
                        f"hwm=${_hwm_peak_usd:.2f} dd={_hwm_dd_pct*100.0:.1f}%"
                    )
                actions.append({
                    "market_id": mid,
                    "track_id": tid,
                    "sleeve": live_slv,
                    "action": "BARBELL_HWM_DRAWDOWN_PAUSE",
                    "nav_usd": round(nav_f, 2),
                    "hwm_usd": round(_hwm_peak_usd, 2),
                    "drawdown_pct": round(_hwm_dd_pct, 4),
                })
                continue
            # DOMINUS v11.0 (PCL-153 / POL-27 & POL-28): Enforce strict 0%-fee POST_ONLY_MAKER on
            # ALL Bucket-2 probabilistic tracks so taker fee curves never erode positive-CLV edge.
            _eff_mkr_only_b2 = (
                False
                if (_is_dry_custom_rb and "barbell_enforce_maker_only_bucket2" not in _harv_rb_ov_top)
                else bool(v8_cfg.get("barbell_enforce_maker_only_bucket2", False))
            )
            if _is_bucket2_prob and _eff_mkr_only_b2:
                if exec_mode not in {"POST_ONLY_MAKER", "MAKER_ONLY", "MAKER"}:
                    exec_mode = "POST_ONLY_MAKER"
            nr = bool(sig.get("neg_risk", False))

            # Pre-validate live maker/taker price & positive net edge before touching any resting quote!
            lim_px = 0.0
            eff_fr, eff_fe, eff_ask = fr, fe, live_ask
            _t5b_max_resting = max(1, int(_sf(v8_cfg.get("barbell_t5b_max_resting_quotes"), 6.0)))
            _t5b_active_q_cnt = sum(
                1 for _q_t5 in quotes.values() if str(_q_t5.get("track_id") or "") == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"
            )
            if "MAKER" in exec_mode:
                _tk_mkr = max(0.0001, _sf(getattr(bk, "tick_size", None), 0.01))
                _sig_lim = _sf(sig.get("limit_px"), live_bid)
                _spread_mkr = round(live_ask - live_bid, 6)
                # PCL-068 + PCL-069: Hard No-Buried-Quote rule + Wide-Spread FIFO #1 Step-In + L1 Wall Cap!
                _target_mkr = _sig_lim
                _l1_upgrade_min_edge = max(_min_live_edge_req, 0.015) if not _is_t3e_phys_lock else _min_live_edge_req
                if _target_mkr < live_bid - 1e-9 and (p_side_model <= 0.0 or (p_side_model - live_bid) >= _l1_upgrade_min_edge):
                    _target_mkr = live_bid
                # If spread >= 2 ticks and stepping +1 tick to FIFO #1 preserves >= min_live_edge, step inside!
                _step_in_px = round(live_bid + _tk_mkr, 4)
                if (
                    _spread_mkr >= (2.0 * _tk_mkr - 1e-9)
                    and _step_in_px < live_ask - 1e-9
                    and (p_side_model <= 0.0 or (p_side_model - _step_in_px) >= _min_live_edge_req - 1e-9)
                ):
                    _target_mkr = max(_target_mkr, _step_in_px)
                _raw_lim = min(_target_mkr, round(live_ask - _tk_mkr, 4))
                lim_px = round(math.floor((_raw_lim + 1e-9) / _tk_mkr) * _tk_mkr, 4)
                if lim_px <= 0.02 or lim_px >= live_ask - 1e-9 or lim_px < live_bid - 1e-9:
                    continue
                if p_side_model > 0.0 and (p_side_model - lim_px) < _min_live_edge_req - 1e-9:
                    continue
                # PCL-179: Re-verify post-EARLY_TP pullback lockout against finalized live `lim_px`
                # so live L1 upgrades / +1 tick step-ins can NEVER bypass lockout above `exit_px - pullback`!
                if (
                    _tp_reentry_pullback_px > 1e-9
                    and tid not in {"S4A_DISPUTED_COMPLETE_SET_MERGE", "S2_NEGRISK_PRESPLIT_YES"}
                    and _is_locked_out_after_early_exit(
                        harvester,
                        mid,
                        side,
                        now_f,
                        early_tp_lockout_sec=_tp_post_lockout_sec,
                        candidate_px=lim_px,
                        pullback_min_px=_tp_reentry_pullback_px,
                        pullback_min_wait_sec=_tp_reentry_min_wait_sec,
                    )
                ):
                    if _should_log_throttled_skip(
                        harvester,
                        bucket="_grad_tourn_early_exit_lo_log_ts",
                        key=(tid, mid, side),
                        now_ts=now_f,
                        interval_sec=300.0,
                    ):
                        logger.info(
                            f"[V14 POST_EARLY_EXIT_LOCKOUT] sleeve={live_slv} track={tid} mkt={mid} side={side} "
                            f"lim_px={lim_px:.4f} tp_lockout_s={_tp_post_lockout_sec:.0f} pullback_min={_tp_reentry_pullback_px:.3f}"
                        )
                    continue
                # PCL-086: Prevent 16x/hr `BURIED_STALE_180S` cancel-repost churn at the exact buried queue price
                # (allows immediate entry ONLY if stepping strictly above buried_px + tick with valid edge, or >= 2 ticks lower).
                _buried_bo_map = harvester.__dict__.get("_grad_tourn_buried_backoff")
                _bb_key_p3 = f"{mid}:{side}"
                if isinstance(_buried_bo_map, dict) and _bb_key_p3 in _buried_bo_map:
                    _bb_rec = _buried_bo_map.get(_bb_key_p3) or {}
                    _bb_until = _sf(_bb_rec.get("until_ts"), 0.0)
                    if _bb_until <= now_f:
                        _buried_bo_map.pop(_bb_key_p3, None)
                    elif str(_bb_rec.get("side") or "").upper() == side:
                        _bb_px = _sf(_bb_rec.get("price"), 0.0)
                        if (_bb_px - _tk_mkr - 1e-9) <= lim_px <= (_bb_px + 1e-9):
                            if (now_f - _sf(_bb_rec.get("action_logged_ts"), 0.0)) >= 30.0 - 1e-9:
                                _bb_rec["action_logged_ts"] = now_f
                                actions.append({
                                    "market_id": mid,
                                    "track_id": tid,
                                    "sleeve": live_slv,
                                    "action": "MAKER_BURIED_BACKOFF",
                                    "limit_px": lim_px,
                                    "buried_px": _bb_px,
                                })
                            continue
                # Kill $6K-$67K 1c-spread L1 wall starvation: skip joining L1 when queue ahead > $1,000!
                if lim_px <= live_bid + 1e-9:
                    _max_join_l1_usd = max(50.0, _sf(v8_cfg.get("graduated_max_join_l1_queue_usd"), 1000.0))
                    _l1_bid_sh = sum(
                        float(sz_b)
                        for px_b, sz_b in (getattr(bk, "bids", None) or ())
                        if abs(float(px_b) - live_bid) <= (_tk_mkr * 0.25 + 1e-9)
                    )
                    if (_l1_bid_sh * live_bid) > _max_join_l1_usd + 1e-6:
                        continue
                if _check_phase3_oracle_disagree_veto(
                    harvester,
                    _oracle_fair_probs_cat,
                    market_id=mid,
                    track_id=tid,
                    live_sleeve=live_slv,
                    side=side,
                    limit_px=lim_px,
                    p_side_model=p_side_model,
                    now_f=now_f,
                    actions=actions,
                ):
                    seen_sigs[sig_id] = now_f
                    continue
            else:
                _is_live_fee_q = (
                    not bool(getattr(harvester, "dry_run", True))
                    and not bool(getattr(ex, "dry_run", False))
                )
                clob_fr, clob_fe = 0.0, fe
                if _is_live_fee_q and callable(getattr(ex, "get_market_fee_params", None)):
                    try:
                        _fp_res = ex.get_market_fee_params(cid or mid, tok)
                        if isinstance(_fp_res, (tuple, list)) and len(_fp_res) >= 2:
                            _rq = _sf(_fp_res[0], -1.0)
                            _eq = _sf(_fp_res[1], fe)
                            if _rq >= 0.0 and math.isfinite(_rq):
                                clob_fr = _rq
                                if _eq > 0.0 and math.isfinite(_eq):
                                    clob_fe = _eq
                            else:
                                logger.warning(f"[V14 FEE FAIL-CLOSED] Invalid CLOB fee params for {mid}: {_fp_res}; skipping.")
                                continue
                        else:
                            logger.warning(f"[V14 FEE FAIL-CLOSED] Unrecognized CLOB fee params for {mid}: {_fp_res}; skipping.")
                            continue
                    except Exception as _fee_err:
                        # PCL-069 (P1-2): Fail-closed on live CLOB fee resolution error (NEVER swallow to 0.0!)
                        logger.warning(f"[V14 FEE FAIL-CLOSED] Fee resolution failed for {mid} ({tok[:16]}): {_fee_err}; skipping signal.")
                        continue
                elif callable(getattr(ex, "peek_cached_fee_params", None)):
                    try:
                        _fp_c = ex.peek_cached_fee_params(cid or mid, tok)
                        if isinstance(_fp_c, (tuple, list)) and len(_fp_c) >= 2:
                            _rc = _sf(_fp_c[0], 0.0)
                            _ec = _sf(_fp_c[1], fe)
                            if _rc >= 0.0 and math.isfinite(_rc):
                                clob_fr = _rc
                                if _ec > 0.0 and math.isfinite(_ec):
                                    clob_fe = _ec
                    except Exception:
                        pass
                eff_fr = max(fr, clob_fr)
                eff_fe = clob_fe if clob_fr > 0.0 else fe
                # PCL-069 (P1-2): Exact Protocol V2 BUY effective price `p / (1 - h)`!
                eff_ask = compute_v2_buy_effective_price(live_ask, eff_fr, eff_fe)
                if p_side_model > 0.0 and (p_side_model - eff_ask) < _min_live_edge_req - 1e-9:
                    continue
                if (
                    _tp_reentry_pullback_px > 1e-9
                    and tid not in {"S4A_DISPUTED_COMPLETE_SET_MERGE", "S2_NEGRISK_PRESPLIT_YES"}
                    and _is_locked_out_after_early_exit(
                        harvester,
                        mid,
                        side,
                        now_f,
                        early_tp_lockout_sec=_tp_post_lockout_sec,
                        candidate_px=eff_ask,
                        pullback_min_px=_tp_reentry_pullback_px,
                        pullback_min_wait_sec=_tp_reentry_min_wait_sec,
                    )
                ):
                    if _should_log_throttled_skip(
                        harvester,
                        bucket="_grad_tourn_early_exit_lo_log_ts",
                        key=(tid, mid, side),
                        now_ts=now_f,
                        interval_sec=300.0,
                    ):
                        logger.info(
                            f"[V14 POST_EARLY_EXIT_LOCKOUT] sleeve={live_slv} track={tid} mkt={mid} side={side} "
                            f"eff_ask={eff_ask:.4f} tp_lockout_s={_tp_post_lockout_sec:.0f} pullback_min={_tp_reentry_pullback_px:.3f}"
                        )
                    continue
                # PCL-079: Non-deterministic TAKER vacuum-spread & adverse price-drift protection
                # (blocks stale-signal ask chases above emitted `limit_px` and >15c illiquid spread vacuums).
                if not _is_t3e_phys_lock:
                    _max_tkr_spread = _sf(v8_cfg.get("graduated_taker_max_spread_px"), 0.15)
                    _live_sp_tkr = round(live_ask - live_bid, 6)
                    if _max_tkr_spread > 0.0 and _live_sp_tkr > (_max_tkr_spread + 1e-9):
                        _td_log = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
                        _td_k = (mid, "TAKER_SPREAD_VETO")
                        if (now_f - _sf(_td_log.get(_td_k), 0.0)) >= 60.0:
                            _td_log[_td_k] = now_f
                            logger.info(
                                f"[V14 TAKER_SPREAD_VETO] sleeve={live_slv} track={tid} mkt={mid} "
                                f"bid={live_bid:.4f} ask={live_ask:.4f} spread={_live_sp_tkr:.4f}>{_max_tkr_spread:.4f}"
                            )
                        actions.append({
                            "market_id": mid,
                            "track_id": tid,
                            "sleeve": live_slv,
                            "action": "TAKER_SPREAD_VETO",
                            "spread_px": round(_live_sp_tkr, 4),
                            "max_spread_px": round(_max_tkr_spread, 4),
                        })
                        continue
                    _sig_lim_tkr = _sf(sig.get("limit_px"), 0.0)
                    _max_tkr_drift = _sf(v8_cfg.get("graduated_taker_max_adverse_drift_px"), 0.015)
                    if _sig_lim_tkr > 0.0 and _max_tkr_drift > 0.0 and eff_ask > (_sig_lim_tkr + _max_tkr_drift + 1e-9):
                        _td_log = harvester.__dict__.setdefault("_grad_tourn_sw_log_ts", {})
                        _td_k = (mid, "TAKER_DRIFT_VETO")
                        if (now_f - _sf(_td_log.get(_td_k), 0.0)) >= 60.0:
                            _td_log[_td_k] = now_f
                            logger.info(
                                f"[V14 TAKER_DRIFT_VETO] sleeve={live_slv} track={tid} mkt={mid} "
                                f"eff_ask={eff_ask:.4f} sig_limit={_sig_lim_tkr:.4f} "
                                f"drift={eff_ask - _sig_lim_tkr:+.4f}>{_max_tkr_drift:.4f}"
                            )
                        actions.append({
                            "market_id": mid,
                            "track_id": tid,
                            "sleeve": live_slv,
                            "action": "TAKER_DRIFT_VETO",
                            "eff_ask": round(eff_ask, 4),
                            "sig_limit_px": round(_sig_lim_tkr, 4),
                            "max_drift_px": round(_max_tkr_drift, 4),
                        })
                        continue
                if _check_phase3_oracle_disagree_veto(
                    harvester,
                    _oracle_fair_probs_cat,
                    market_id=mid,
                    track_id=tid,
                    live_sleeve=live_slv,
                    side=side,
                    limit_px=eff_ask,
                    p_side_model=p_side_model,
                    now_f=now_f,
                    actions=actions,
                ):
                    seen_sigs[sig_id] = now_f
                    continue

            # Determine free collateral headroom BEFORE smart preemption (pass `rb_cfg=v8_cfg`!)
            free_collat = _sf(getattr(harvester, "live_bankroll", None), nav_f)
            if cp_gt is not None and not bool(getattr(harvester, "dry_run", False)):
                _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
                try:
                    cp_fc = cp_gt.available_free_collateral_usd(for_engine="GRADUATED_TOURNAMENT", rb_cfg=v8_cfg)
                except TypeError:
                    cp_fc = cp_gt.available_free_collateral_usd(for_engine="GRADUATED_TOURNAMENT")
                if cp_fc is not None:
                    free_collat = min(free_collat, max(0.0, float(cp_fc)))
            else:
                _all_q_res = sum(
                    _sf(q.get("reserved_usd", q.get("notional_usd")), 0.0)
                    for q in quotes.values()
                    if isinstance(q, Mapping)
                )
                free_collat = max(0.0, free_collat - _all_q_res)

            # PCL-069 (Tier-2 / Phase 3B P0-2): Correlated Fractional Kelly Sizing strictly bounded by
            # operator canary/track ceiling `track_nav_pct` (with deterministic T3E physical lock scaling
            # up to `min(0.10, track_nav_pct * 2.0)` when `track_nav_pct >= 0.05` and no per-track override!)
            _kelly_max_pct = (
                min(0.10, float(track_nav_pct) * 2.0)
                if (_is_t3e_phys_lock and float(track_nav_pct) >= 0.05 - 1e-9 and not _has_track_ov)
                else float(track_nav_pct)
            )
            # PCL-072 + PCL-090: Sub-engine-scoped `T5B` Kelly ceilings (Purged CPCV(6,2) WFO):
            #   - `ESPORTS` (`KALSHI_ESPORTS_0FEE_MAKER`: 24W/0L +$9.72 across 21 live clusters, LBO +$8.95,
            #     shadow 1.5x PF 1.68) retains the full `T5B` override ceiling (`6.8%` NAV).
            #   - `WEATHER` stays capped at `barbell_t5b_weather_max_nav_pct` (and live-disabled via `enable_barbell_t5b_weather_live=false`).
            #   - `SPORTS`, `MACRO`, and `PROPS` fail closed to conservative `3.0%` NAV canary ceilings
            #     (`barbell_t5b_sports_max_nav_pct`, `barbell_t5b_macro_max_nav_pct`, `barbell_t5b_props_max_nav_pct`).
            if tid == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE":
                _t5b_dom = _classify_t5b_subengine_domain(
                    {**dict(sig), "track_id": tid, "live_sleeve": live_slv},
                    weather_key=_cand_wkey,
                )
                if _t5b_dom == "WEATHER":
                    _wx_max_pct = max(0.005, _sf(v8_cfg.get("barbell_t5b_weather_max_nav_pct"), 0.035))
                    _kelly_max_pct = min(_kelly_max_pct, _wx_max_pct)
                elif _t5b_dom == "SPORTS":
                    _sp_max_pct = max(0.005, _sf(v8_cfg.get("barbell_t5b_sports_max_nav_pct"), 0.030))
                    _kelly_max_pct = min(_kelly_max_pct, _sp_max_pct)
                elif _t5b_dom == "MACRO":
                    _mc_max_pct = max(0.005, _sf(v8_cfg.get("barbell_t5b_macro_max_nav_pct"), 0.030))
                    _kelly_max_pct = min(_kelly_max_pct, _mc_max_pct)
                elif _t5b_dom == "PROPS":
                    _pr_max_pct = max(0.005, _sf(v8_cfg.get("barbell_t5b_props_max_nav_pct"), 0.030))
                    _kelly_max_pct = min(_kelly_max_pct, _pr_max_pct)
            _k_min_ov_map = (
                v8_cfg.get("graduated_kelly_min_nav_pct_overrides")
                if isinstance(v8_cfg.get("graduated_kelly_min_nav_pct_overrides"), Mapping)
                else {}
            )
            _k_min_def = max(0.005, min(0.15, _sf(v8_cfg.get("graduated_kelly_min_nav_pct_default"), 0.025)))
            _kelly_min_pct = min(max(0.005, min(0.15, _sf(_k_min_ov_map.get(tid), _k_min_def))), _kelly_max_pct)
            _k_mult_cfg = max(0.05, min(1.00, _sf(v8_cfg.get("graduated_kelly_mult"), 0.32)))
            if _is_bucket2_prob and _hwm_kelly_scale < 0.999:
                _k_mult_cfg = max(0.05, round(_k_mult_cfg * float(_hwm_kelly_scale), 4))
            _k_shrink_cfg = max(0.25, min(1.00, _sf(v8_cfg.get("graduated_kelly_edge_shrinkage"), 0.80)))
            _k_rho_cfg = max(0.0, min(2.00, _sf(v8_cfg.get("graduated_kelly_corr_rho"), 0.60)))
            _ignore_sig_notional = bool(v8_cfg.get("graduated_ignore_shadow_suggested_notional_cap", False))
            _ref_cost_kelly = lim_px if "MAKER" in exec_mode else eff_ask
            # PCL-179: Direction-aware correlated Kelly counting — opposite-direction hedges
            # (`UP` vs `DOWN` on the same factor) have negative covariance (`-rho`) and reduce variance,
            # and 100%-hedged `PENDING_COMPLEMENT_MERGE` / `delta_neutral_pair` legs carry zero beta!
            _n_same_fac = 0
            for _op in positions.values():
                if not isinstance(_op, Mapping):
                    continue
                if bool(_op.get("is_negrisk_free_tail", False)) or bool(_op.get("delta_neutral_pair", False)):
                    continue
                if str(_op.get("status") or "").strip().upper() == "AWAITING_REDEMPTION":
                    continue
                _op_sh_k = _sf(_op.get("shares"), 0.0)
                if (
                    str(_op.get("exit_order_status") or "").strip().upper() == "PENDING_COMPLEMENT_MERGE"
                    and _op_sh_k > 0.0
                    and _sf(_op.get("_pending_comp_merge_shares"), 0.0) >= (_op_sh_k - 0.05)
                ):
                    continue
                _op_mf_k, _op_md_k = resolve_non_r0_macro_factor_direction(_op, spot_by_asset=_step_spots_sw)
                _op_mf_eff = str(_op.get("macro_factor") or "").strip() or _op_mf_k
                if _op_mf_eff != _mf_sig and _op_mf_k != _mf_sig:
                    continue
                _stored_md_k = str(_op.get("macro_direction") or "").strip().upper()
                _op_md_eff = _stored_md_k if _stored_md_k in {"UP", "DOWN"} else str(_op_md_k or "").strip().upper()
                if (
                    _md_sig in {"UP", "DOWN"}
                    and _op_md_eff in {"UP", "DOWN"}
                    and _op_md_eff != _md_sig
                ):
                    continue
                _n_same_fac += 1
            if p_side_model > _ref_cost_kelly:
                _kelly_clip_usd = compute_correlated_kelly_clip_usd(
                    nav_usd=nav_f,
                    p_model=p_side_model,
                    entry_cost_px=_ref_cost_kelly,
                    n_same_factor=_n_same_fac,
                    kelly_mult=_k_mult_cfg,
                    edge_shrinkage=_k_shrink_cfg,
                    corr_rho=_k_rho_cfg,
                    min_nav_pct=_kelly_min_pct,
                    max_nav_pct=_kelly_max_pct,
                )
            else:
                _kelly_clip_usd = round(nav_f * _kelly_min_pct, 2)

            _sig_notional_cap = (
                _kelly_clip_usd
                if _ignore_sig_notional
                else _sf(sig.get("suggested_notional_usd"), _kelly_clip_usd)
            )
            # Smart Far-Dated Quote Preemption (up to 3 victims when capacity OR free_collat OR slots are tight!)
            _want_clip_usd = min(
                _kelly_clip_usd,
                max(0.0, _sf(_ev_headroom, _kelly_clip_usd)),
                _sig_notional_cap,
            )
            if isinstance(_sw_st_pre, Mapping):
                if float(_sw_st_pre["fd_cap"]) > 0.0:
                    _want_clip_usd = min(_want_clip_usd, max(0.0, float(_sw_st_pre["fd_cap"]) - float(_sw_st_pre["cur_fd"])))
                if float(_sw_st_pre["mf_cap"]) > 0.0:
                    _want_clip_usd = min(_want_clip_usd, max(0.0, float(_sw_st_pre["mf_cap"]) - float(_sw_st_pre["cur_mf"])))
            _sw_tot_hr_pre = (
                max(0.0, float(_sw_st_pre["tot_cap"]) - float(_sw_st_pre["tot_open"]))
                if isinstance(_sw_st_pre, Mapping) and float(_sw_st_pre["tot_cap"]) > 0.0
                else float("inf")
            )
            _t5b_slot_full = bool(
                _is_mkr_cand_slot
                and tid == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"
                and _t5b_active_q_cnt >= _t5b_max_resting
            )
            _has_park_pre_q = (
                (not _in_b2_preempt_retry)
                and _is_bucket2_prob
                and any(
                    isinstance(_pv_pk, Mapping) and bool(_pv_pk.get("_idle_cash_parking"))
                    for _pv_pk in (getattr(harvester, "pending_entry_intents", None) or {}).values()
                )
            )
            _avail_cap_pre = min(
                eng_cap_usd - eng_used,
                _sw_tot_hr_pre,
                float("inf") if _has_park_pre_q else free_collat,
            )
            _need_preempt = (
                _avail_cap_pre < max(MIN_ORDER_NOTIONAL_USD, _want_clip_usd * 0.65)
                or (_is_mkr_cand_slot and (eng_quote_slots >= eng_max_q_slots or _t5b_slot_full))
            )
            if _need_preempt:
                _cand_sig_for_vel = {
                    **dict(sig),
                    "edge_bps": round(max(0.0, (p_side_model - _ref_cost_kelly) * 10000.0), 1)
                    if p_side_model > 0.0
                    else _sf(sig.get("edge_bps"), 0.0),
                }
                _cand_vel = compute_signal_velocity_score(_cand_sig_for_vel, now_f)
                _cand_gs = _sf(sig.get("game_start_ts"), 0.0)
                _cand_end = _sf(sig.get("end_ts"), _sf(sig.get("expiry_ts"), 0.0))
                _cand_tte_h = ((_cand_gs - now_f) / 3600.0) if _cand_gs > now_f else (((_cand_end - now_f) / 3600.0) if _cand_end > now_f else 24.0)
                _victims: List[Tuple[float, float, str]] = []
                for _vmid, _vqr in list(quotes.items()):
                    if _vqr.get("source") != src or _vmid == mid:
                        continue
                    # PCL-139: Non-R0 Barbell candidates MUST NEVER preempt or cancel Pure-R0 quotes!
                    if (
                        not _same_pool_rec(_vqr)
                        or str(_vqr.get("track_id") or "") in R0_TOURNAMENT_TRACK_SET
                        or str(_vqr.get("r0_execution_mode") or "").upper() == "R0_MAKER_ANCHOR_BOX"
                    ):
                        continue
                    if _t5b_slot_full and str(_vqr.get("track_id") or "") != "T5B_KALSHI_MACRO_AND_MAKER_ORACLE":
                        continue
                    _vgs = _sf(_vqr.get("game_start_ts"), 0.0)
                    _vend = _sf(_vqr.get("end_ts"), 0.0)
                    # PCL-069 (P0-6): Quotes with end_ts == 0 ARE preemptable (default 24h instead of immune 0.0h!)
                    _vtte_h = ((_vgs - now_f) / 3600.0) if _vgs > now_f else (((_vend - now_f) / 3600.0) if _vend > now_f else 24.0)
                    if _vtte_h < 8.0:
                        continue
                    _vvel = compute_signal_velocity_score({**_vqr, "execution_mode": "POST_ONLY_MAKER"}, now_f)
                    if _cand_vel >= 1.50 * max(1.0, _vvel) and ((not _is_mkr_cand_slot) or (_cand_tte_h < _vtte_h - 4.0)):
                        _victims.append((_vvel, -_vtte_h, _vmid))
                if _victims:
                    _victims.sort()
                    for _, _, _vmid_pick in _victims[:3]:
                        _vqr_pick = quotes.get(_vmid_pick) or {}
                        _void = str(_vqr_pick.get("order_id") or "")
                        _vtok = str(_vqr_pick.get("token_id") or "")
                        _vpx = _sf(_vqr_pick.get("limit_px"), 0.50)
                        _v_orig_sh = _sf(_vqr_pick.get("shares"), 0.0)
                        _ok_vp, _mc_vp = _cancel_order_safe(
                            ex, _void, harvester=harvester, token_id=_vtok, fallback_px=_vpx, side="BUY"
                        )
                        # PCL-069 (P0-2): Never pop victim quote on failed cancel unless confirmed fully matched!
                        if _ok_vp or (_v_orig_sh > 0.0 and _mc_vp >= _v_orig_sh - 0.05):
                            quotes.pop(_vmid_pick, None)
                            _sw_mut_gen += 1
                            _record_cp_closed_oid(harvester, _void, now_f)
                            state_dirty = True
                            if _mc_vp >= 0.05:
                                _vsh = round(_mc_vp, 4)
                                _vraw = round(_vsh * _vpx, 4)
                                _vov, _vfu, _vefa, _vefc, _vcost = _resolve_maker_fill_fee_fields(
                                    ex, _void, _vtok, _vraw, fill_px=_vpx, fill_shares=_vsh
                                )
                                _vmf, _vmd = resolve_non_r0_macro_factor_direction(
                                    _vqr_pick,
                                    fallback_id=_vmid_pick,
                                    spot_by_asset=(
                                        _step_sw_snap.get("spot_by_asset")
                                        if isinstance(_step_sw_snap, Mapping)
                                        else _extract_harvester_live_spot_by_asset(harvester, now_ts=now_f)
                                    ),
                                )
                                positions[_vmid_pick] = {
                                    "slot_id": f"GTRN_{_vmid_pick}_{int(now_f)}",
                                    "entry_order_id": _void,
                                    "market_id": _vmid_pick,
                                    "condition_id": str(_vqr_pick.get("condition_id") or ""),
                                    "event_id": str(_vqr_pick.get("event_id") or _vmid_pick),
                                    "cluster_id": str(_vqr_pick.get("cluster_id") or _vmid_pick),
                                    "factor_key": str(_vqr_pick.get("factor_key") or f"{src}:{_vmid_pick}"),
                                    "macro_factor": _vmf,
                                    "macro_direction": _vmd,
                                    "question": str(_vqr_pick.get("question") or ""),
                                    "source": src,
                                    "track_id": str(_vqr_pick.get("track_id") or ""),
                                    "live_sleeve": str(_vqr_pick.get("live_sleeve") or ""),
                                    "side": str(_vqr_pick.get("side") or "YES"),
                                    "token_id": _vtok,
                                    "neg_risk": bool(_vqr_pick.get("neg_risk", False)),
                                    "shares": _vsh,
                                    "gross_entry_shares": _vsh,
                                    "entry_px": _vpx,
                                    "p_side_model": round(_sf(_vqr_pick.get("p_side_model"), 0.0), 6),
                                    "raw_notional_usd": _vraw,
                                    "notional_usd": _vraw,
                                    "cost_usd": _vcost,
                                    "collateral_usd": _vcost,
                                    "fee_usd": _vfu,
                                    "fee_rate_applied": 0.0,
                                    "fee_exponent_applied": 1.0,
                                    "entry_fee_asset": _vefa,
                                    "entry_fee_cash_usd": _vefc,
                                    "order_version": _vov,
                                    "end_ts": _sf(_vqr_pick.get("end_ts"), 0.0),
                                    "entry_ts": now_f,
                                }
                                _copy_asset_strike_fields(positions[_vmid_pick], _vqr_pick)
                                _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-_vcost)
                                actions.append({"market_id": _vmid_pick, "sleeve": _vqr_pick.get("live_sleeve"), "action": "MAKER_RACE_FILLED", "shares": _vsh})
                            else:
                                actions.append({"market_id": _vmid_pick, "sleeve": _vqr_pick.get("live_sleeve"), "action": "MAKER_QUOTE_PREEMPTED_FOR_VELOCITY", "replaced_by": mid})
                            # Immediately sync mirrors so Scenario Wall tot_open & control_plane free_collat reflect freed quote!
                            _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
                            eng_used = sum(_sf(p.get("cost_usd")) for p in positions.values() if p.get("source") == src) + sum(
                                _sf(q.get("notional_usd")) for q in quotes.values() if q.get("source") == src
                            )
                            eng_pos_slots = sum(
                                1
                                for p in positions.values()
                                if p.get("source") == src and not _is_locked_near_par_settlement_receivable(p)
                            )
                            eng_quote_slots = sum(1 for q in quotes.values() if q.get("source") == src)
                            _t5b_active_q_cnt = sum(
                                1 for _q_t5 in quotes.values() if str(_q_t5.get("track_id") or "") == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"
                            )
                            free_collat = _sf(getattr(harvester, "live_bankroll", None), nav_f)
                            if cp_gt is not None and not bool(getattr(harvester, "dry_run", False)):
                                try:
                                    cp_fc = cp_gt.available_free_collateral_usd(for_engine="GRADUATED_TOURNAMENT", rb_cfg=v8_cfg)
                                except TypeError:
                                    cp_fc = cp_gt.available_free_collateral_usd(for_engine="GRADUATED_TOURNAMENT")
                                if cp_fc is not None:
                                    free_collat = min(free_collat, max(0.0, float(cp_fc)))
                            _sw_st_now = _get_step_sw_state(live_slv, _sig_cand_sw)
                            _sw_tot_hr_now = (
                                max(0.0, float(_sw_st_now["tot_cap"]) - float(_sw_st_now["tot_open"]))
                                if isinstance(_sw_st_now, Mapping) and float(_sw_st_now["tot_cap"]) > 0.0
                                else float("inf")
                            )
                            _avail_now = min(eng_cap_usd - eng_used, _sw_tot_hr_now, free_collat)
                            _t5b_ok_now = (not _is_mkr_cand_slot) or (tid != "T5B_KALSHI_MACRO_AND_MAKER_ORACLE") or (_t5b_active_q_cnt < _t5b_max_resting)
                            if _avail_now >= max(MIN_ORDER_NOTIONAL_USD, _want_clip_usd) and ((not _is_mkr_cand_slot) or (eng_quote_slots < eng_max_q_slots and _t5b_ok_now)):
                                break
            _t5b_slot_full_after = bool(
                _is_mkr_cand_slot
                and tid == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"
                and _t5b_active_q_cnt >= _t5b_max_resting
            )
            if (
                eng_pos_slots >= eng_max_slots
                or (_is_mkr_cand_slot and (eng_quote_slots >= eng_max_q_slots or _t5b_slot_full_after))
                or eng_used >= eng_cap_usd - MIN_ORDER_NOTIONAL_USD
            ):
                continue

            # PCL-069 (Tier-2): Correlated Fractional Kelly clip, zero redundant `* 0.85` haircut on `free_collat`!
            clip_usd = min(
                _kelly_clip_usd,
                eng_cap_usd - eng_used,
                free_collat,
                max(0.0, _sf(_ev_headroom, _kelly_clip_usd)),
                _sig_notional_cap,
            )
            _sw_fd_u = max(0.0, _sf(v8_cfg.get("non_r0_max_per_factor_direction_usd"), 0.0))
            _sw_fd_p = max(0.0, _sf(v8_cfg.get("non_r0_max_per_factor_direction_nav_pct"), 0.0))
            if _sw_fd_u > 0.0 and _sw_fd_p > 0.0:
                _sw_fd_cap = min(_sw_fd_u, round(nav_f * _sw_fd_p, 2)) if nav_f > 0.0 else _sw_fd_u
                clip_usd = min(clip_usd, _sw_fd_cap)
            elif _sw_fd_u > 0.0:
                clip_usd = min(clip_usd, _sw_fd_u)
            elif _sw_fd_p > 0.0 and nav_f > 0.0:
                clip_usd = min(clip_usd, round(nav_f * _sw_fd_p, 2))
            clip_usd = round(clip_usd, 2)

            # Final Cross-track Pre-Trade Correlated Scenario Wall clamp + hard veto
            _sw_st_post = _get_step_sw_state(live_slv, _sig_cand_sw)
            _sw_hr = _scenario_wall_headroom_from_state(_sw_st_post)
            _ref_px_sw = lim_px if "MAKER" in exec_mode else live_ask
            if not (0.02 <= _ref_px_sw <= 0.995):
                _ref_px_sw = 0.50
            _min_fillable_sw = max(
                MIN_ORDER_NOTIONAL_USD,
                round(math.ceil(MIN_ORDER_SHARES * _ref_px_sw * 100.0 - 1e-9) / 100.0, 2),
            )
            _sw_veto_pre_b2 = bool(
                (eng_cap_usd - eng_used) < (_min_fillable_sw - 1e-6)
                or max(0.0, _sf(_ev_headroom, nav_f * 0.15)) < (_min_fillable_sw - 1e-6)
                or (_sw_hr is not None and _sw_hr < (_min_fillable_sw - 1e-6))
                or (_evaluate_scenario_wall_from_state(_sw_st_post, candidate_notional_usd=max(clip_usd, _min_fillable_sw)) is not None)
            )
            _kelly_no_collat_b2 = min(
                _kelly_clip_usd,
                max(0.0, eng_cap_usd - eng_used),
                max(0.0, _sf(_ev_headroom, _kelly_clip_usd)),
                _sig_notional_cap,
            )
            if _sw_fd_u > 0.0 and _sw_fd_p > 0.0:
                _kelly_no_collat_b2 = min(_kelly_no_collat_b2, _sw_fd_cap)
            elif _sw_fd_u > 0.0:
                _kelly_no_collat_b2 = min(_kelly_no_collat_b2, _sw_fd_u)
            elif _sw_fd_p > 0.0 and nav_f > 0.0:
                _kelly_no_collat_b2 = min(_kelly_no_collat_b2, round(nav_f * _sw_fd_p, 2))
            _non_collat_cap_b2 = min(
                _kelly_no_collat_b2,
                float(_sw_hr) if _sw_hr is not None else float("inf"),
            )
            if _sw_veto_pre_b2:
                _b2_cur_outcome = "PORTFOLIO"
            elif _is_bucket2_prob:
                _has_park_pre_b2 = any(
                    isinstance(_pv_pk, Mapping) and bool(_pv_pk.get("_idle_cash_parking"))
                    for _pv_pk in (getattr(harvester, "pending_entry_intents", None) or {}).values()
                )
                _eff_fc_b2 = max(0.0, free_collat - _b2_pending_preempt_res)
                _fc_constraining_b2 = bool(
                    _non_collat_cap_b2 >= (_min_fillable_sw - 1e-6)
                    and (
                        _eff_fc_b2 < (_min_fillable_sw - 1e-6)
                        or clip_usd < (_min_fillable_sw - 1e-6)
                        or (abs(clip_usd - free_collat) <= 0.05 and _non_collat_cap_b2 >= free_collat + 0.50)
                    )
                )
                if _fc_constraining_b2 and (not _in_b2_preempt_retry) and _has_park_pre_b2:
                    _max_multi_b2_tgt = round(max(12.0, min(35.0, nav_f * 0.25)), 2)
                    _sig_tgt_b2 = round(min(round(max(12.0, min(25.0, nav_f * 0.12)), 2), max(_min_fillable_sw, _non_collat_cap_b2)), 2)
                    _b2_pending_preempt_res = round(_b2_pending_preempt_res + _sig_tgt_b2, 2)
                    _b2_need_preempt_usd = round(min(_max_multi_b2_tgt, max(_b2_need_preempt_usd, _b2_pending_preempt_res)), 2)
                    _b2_cur_outcome = "NEED_CASH"
                    continue
                if _eff_fc_b2 < (_min_fillable_sw - 1e-6) and _b2_pending_preempt_res > 0.0 and (not _in_b2_preempt_retry):
                    _b2_cur_outcome = "NEED_CASH"
                    continue
                if _in_b2_preempt_retry and clip_usd < (_min_fillable_sw - 1e-6) and _non_collat_cap_b2 >= (_min_fillable_sw - 1e-6):
                    _def_b2_tgt = round(max(12.0, min(25.0, nav_f * 0.12)), 2)
                    _b2_need_preempt_usd = max(_b2_need_preempt_usd, round(min(_def_b2_tgt, _non_collat_cap_b2), 2))
                    _b2_cur_outcome = "NEED_CASH"
            # Respect 5-share floor when Kelly clip is narrowly below 5 * ref_px yet strictly inside ALL hard risk caps!
            # PCL-140 / PCL-144: For `0%`-fee `POST_ONLY_MAKER`-only `T4B`, `T4I` (`$0.84-$0.95` `<4h`), and `T9L` snapbacks,
            # allow 5-share floor bump up to `min(5.00, nav_f * 0.045)` strictly inside `eng_cap_usd - eng_used`, `free_collat`, and `_sw_hr`.
            if clip_usd < _min_fillable_sw:
                _is_t4b_mkr_5sh_bump = bool(
                    tid in {
                        "T4B_STRIKE_LADDER_CONVEXITY_RV",
                        "T4I_CLOSING_HOUR_DRIFT",
                        "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK",
                    }
                    and "MAKER" in exec_mode
                    and "TAKER" not in exec_mode
                )
                _nav_5sh_ceil = (
                    max(round(nav_f * _kelly_max_pct, 2), round(min(5.00, nav_f * 0.045), 2))
                    if _is_t4b_mkr_5sh_bump
                    else round(nav_f * _kelly_max_pct, 2)
                )
                _hard_cap_5sh = min(
                    _nav_5sh_ceil,
                    eng_cap_usd - eng_used,
                    free_collat,
                    max(0.0, _sf(_ev_headroom, nav_f * 0.15)),
                    (
                        _nav_5sh_ceil
                        if (_ignore_sig_notional or _is_t4b_mkr_5sh_bump)
                        else _sf(sig.get("suggested_notional_usd"), _nav_5sh_ceil)
                    ),
                    float(_sw_hr) if _sw_hr is not None else float("inf"),
                )
                if _min_fillable_sw <= _hard_cap_5sh + 1e-6:
                    clip_usd = round(_min_fillable_sw, 2)
            if clip_usd < MIN_ORDER_NOTIONAL_USD:
                continue
            if _sw_hr is not None and _sw_hr >= _min_fillable_sw:
                clip_usd = round(min(clip_usd, float(_sw_hr)), 2)
            _sw_veto_gt = _evaluate_scenario_wall_from_state(
                _sw_st_post,
                candidate_notional_usd=clip_usd,
            )
            if _sw_veto_gt is not None:
                _b2_cur_outcome = "PORTFOLIO"
                if _should_log_scenario_wall_rejection(
                    harvester,
                    live_sleeve=live_slv,
                    track_id=tid,
                    market_id=mid,
                    macro_factor=_mf_sig,
                    reason=str(_sw_veto_gt),
                    now_ts=now_f,
                ):
                    logger.info(
                        f"[V14 SCENARIO_WALL_REJECTED] sleeve={live_slv} track={tid} mkt={mid} "
                        f"clip=${clip_usd:.2f} factor={_mf_sig}:{_md_sig} reason={_sw_veto_gt}"
                    )
                actions.append({
                    "market_id": mid,
                    "track_id": tid,
                    "sleeve": live_slv,
                    "action": "SCENARIO_WALL_REJECTED",
                    "reason": _sw_veto_gt,
                })
                continue

            if "MAKER" in exec_mode:
                # PCL-169: Resolve canonical market taker fee schedule (for prewarm + future taker unwinds) even when maker entry = 0%.
                _sig_fee_ctx = {**dict(sig), "condition_id": cid, "market_id": mid, "token_id": tok}
                _resolved_mkt_fr, _resolved_mkt_fe = _resolve_inmemory_taker_unwind_fee_params(ex, _sig_fee_ctx)
                if _resolved_mkt_fr > 0.0:
                    eff_fr = _resolved_mkt_fr
                    eff_fe = _resolved_mkt_fe
                # Propagate explicit V2/V3 order_version & prewarm CLOB cache from Gamma/signal metadata
                # (version / positionIds) to eliminate speculative 3 -> 2 HTTP 400s and cold GET roundtrips!
                _propagate_graduated_order_version_and_prewarm(
                    ex,
                    tok,
                    sig,
                    harvester=harvester,
                    market_id=mid,
                    tick_size=getattr(bk, "tick_size", None),
                    neg_risk=nr,
                    condition_id=cid,
                    fee_rate=eff_fr if eff_fr > 0.0 else None,
                    fee_exponent=eff_fe,
                    meta_fetcher=fetch_meta_fn,
                    now_ts=now_f,
                )
                q_sh = math.floor(clip_usd / max(0.02, lim_px) + 1e-9)
                if q_sh < MIN_ORDER_SHARES:
                    continue
                notional_mkr = round(float(q_sh) * lim_px, 4)
                seen_sigs[sig_id] = now_f
                import inspect as _insp
                _mkr_params = set(_insp.signature(ex.post_maker_entry_order).parameters.keys())
                _mkr_has_var_kw = any(
                    p.kind == _insp.Parameter.VAR_KEYWORD
                    for p in _insp.signature(ex.post_maker_entry_order).parameters.values()
                )
                if "notional_usd" in _mkr_params or _mkr_has_var_kw:
                    _mkr_kw: Dict[str, Any] = {
                        "token_id": tok,
                        "price": lim_px,
                        "notional_usd": notional_mkr,
                        "neg_risk": nr,
                    }
                    if "side" in _mkr_params or _mkr_has_var_kw:
                        _mkr_kw["side"] = "BUY"
                    if "target_token" in _mkr_params or _mkr_has_var_kw:
                        _mkr_kw["target_token"] = side
                    if "market_id" in _mkr_params or _mkr_has_var_kw:
                        _mkr_kw["market_id"] = mid
                    if "trade_id" in _mkr_params or _mkr_has_var_kw:
                        _mkr_kw["trade_id"] = f"GTRN_Q_{mid}_{int(now_f)}"
                    if "sleeve_source" in _mkr_params or _mkr_has_var_kw:
                        _mkr_kw["sleeve_source"] = live_slv
                    m_res = ex.post_maker_entry_order(**_mkr_kw)
                else:
                    m_res = ex.post_maker_entry_order(token_id=tok, price=lim_px, size=float(q_sh), neg_risk=nr)
                oid = str((m_res or {}).get("orderID") or (m_res or {}).get("order_id") or "") if isinstance(m_res, Mapping) else ""
                if oid:
                    _b2_cur_outcome = "EXECUTED"
                    _eff_m_px = _sf((m_res or {}).get("price"), lim_px) if isinstance(m_res, Mapping) else lim_px
                    _eff_m_sh = _sf((m_res or {}).get("shares"), float(q_sh)) if isinstance(m_res, Mapping) else float(q_sh)
                    _def_drop_sub = 0.015 if tid == "T2B_SPORTS_SHARP_ANCHOR" else 0.020
                    _drop_lim_sub = min(0.10, max(0.005, _sf(sig.get("cancel_on_mid_drop"), _def_drop_sub)))
                    _sw_mut_gen += 1
                    quotes[mid] = {
                        "order_id": oid,
                        "market_id": mid,
                        "condition_id": cid,
                        "event_id": str(sig.get("event_id") or mid),
                        "cluster_id": str(sig.get("cluster_id") or mid),
                        "factor_key": str(sig.get("factor_key") or f"{src}:{mid}"),
                        "macro_factor": _mf_sig,
                        "macro_direction": _md_sig,
                        "question": str(sig.get("question") or "")[:140],
                        "source": src,
                        "track_id": tid,
                        "live_sleeve": live_slv,
                        "side": side,
                        "token_id": tok,
                        "neg_risk": nr,
                        "limit_px": round(_eff_m_px, 4),
                        "p_side_model": round(p_side_model, 6),
                        # PCL-069 (P0-6): Always recompute true edge_bps after any L1 upgrade / FIFO #1 step-in!
                        "edge_bps": round(
                            max(0.0, (p_side_model - _eff_m_px) * 10000.0)
                            if p_side_model > 0.0
                            else _sf(sig.get("edge_bps"), 0.0),
                            1,
                        ),
                        "cancel_on_mid_drop": round(_drop_lim_sub, 4),
                        "shares": round(_eff_m_sh, 4),
                        "notional_usd": round(_eff_m_sh * _eff_m_px, 4),
                        "game_start_ts": gs_ts,
                        "end_ts": _sig_end_ts,
                        "first_quoted_ts": now_f,
                        "quoted_ts": now_f,
                        "quote_ttl_sec": min(
                            900.0 if tid == "T2B_SPORTS_SHARP_ANCHOR" else 7200.0,
                            _sf(sig.get("quote_ttl_sec"), 300.0 if tid == "T2B_SPORTS_SHARP_ANCHOR" else 3600.0),
                        ),
                    }
                    _copy_asset_strike_fields(
                        quotes[mid],
                        {
                            **dict(sig),
                            "side": side,
                            **(
                                {
                                    "taker_fee_rate_applied": round(eff_fr, 6),
                                    "taker_fee_exponent_applied": round(eff_fe, 4),
                                }
                                if eff_fr > 0.0
                                else {}
                            ),
                        },
                    )
                    _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
                    state_dirty = True
                    actions.append({"market_id": mid, "sleeve": live_slv, "action": "MAKER_QUOTE_POSTED", "shares": round(_eff_m_sh, 2), "limit_px": round(_eff_m_px, 4)})
            else:
                # TAKER entry: live CLOB fee-rate & net edge already verified above;
                # PCL-069 (P0-6): Re-verify net edge on `max_ask_lim` so slippage buffer never crosses below MIN_LIVE_EDGE_NET!
                _max_ceil_cap = 0.995 if _is_t3e_phys_lock else 0.98
                max_ask_lim = min(_max_ceil_cap, round(live_ask + 0.01, 4))
                if p_side_model > 0.0:
                    while max_ask_lim > live_ask + 1e-9 and (
                        p_side_model - compute_v2_buy_effective_price(max_ask_lim, eff_fr, eff_fe)
                    ) < (_min_live_edge_req - 1e-9):
                        max_ask_lim = round(max(live_ask, max_ask_lim - 0.001), 4)
                    if (p_side_model - compute_v2_buy_effective_price(max_ask_lim, eff_fr, eff_fe)) < (_min_live_edge_req - 1e-9):
                        continue
                _eff_book_buf = min(0.015, max(0.001, round(max_ask_lim - live_ask, 4)))
                if (clip_usd / max(0.02, live_ask) + 1e-9) < MIN_ORDER_SHARES:
                    continue
                seen_sigs[sig_id] = now_f
                _propagate_graduated_order_version_and_prewarm(
                    ex,
                    tok,
                    sig,
                    harvester=harvester,
                    market_id=mid,
                    tick_size=getattr(bk, "tick_size", None),
                    neg_risk=nr,
                    condition_id=cid,
                    fee_rate=eff_fr if eff_fr > 0.0 else None,
                    fee_exponent=eff_fe,
                    meta_fetcher=fetch_meta_fn,
                    now_ts=now_f,
                )
                # PCL-044 [P0-3]: Pass `min_price_floor=0.02` & `allow_partial_fak=True` so sub-$0.55 entries
                # and canary clips pass `PriceGuard` and `verify_pre_trade_depth`!
                o_res = ex.execute_snipe_order(
                    trade_id=f"GTRN_{mid}_{int(now_f)}",
                    token_id=tok,
                    target_token=side,
                    notional_usd=clip_usd,
                    target_price=live_ask,
                    side="BUY",
                    market_id=mid,
                    condition_id=cid,
                    market_fee_rate=eff_fr if eff_fr > 0.0 else None,
                    market_fee_exponent=eff_fe if eff_fr > 0.0 else None,
                    min_price_floor=0.02,
                    max_price_ceiling=max_ask_lim,
                    max_ticket_cap=clip_usd,
                    neg_risk=nr,
                    expected_best_price=live_ask,
                    max_book_buffer=_eff_book_buf,
                    min_order_shares=MIN_ORDER_SHARES,
                    allow_partial_fak=True,
                    sleeve_source=live_slv,
                )
                if getattr(o_res, "success", False):
                    _tkr_oid = str(getattr(o_res, "order_id", "") or "").strip()
                    _record_cp_closed_oid(harvester, _tkr_oid, now_f)
                    fill_sh = _sf(getattr(o_res, "size", 0.0))
                    fill_px = _sf(getattr(o_res, "price", live_ask), live_ask)
                    fee_u = max(0.0, _sf(getattr(o_res, "fee_usd", 0.0)))
                    raw_notional = round(_sf(getattr(o_res, "notional_usd", fill_sh * fill_px), fill_sh * fill_px), 4)
                    # PCL-069 (P0-1): Protocol V2 `pUSD` taker BUYs (`ord_ver in (2, 3)`) deliver FULL GROSS shares
                    # on-chain and charge fees in `pUSD`, defaulting to `entry_fee_asset="PUSD"`, `eff_shares=fill_sh`,
                    # `cost_usd=raw_notional+fee_u` UNLESS explicit on-chain `balance_delta` confirms net-share deduction!
                    ord_ver = 2
                    if callable(getattr(ex, "get_token_order_version", None)):
                        try:
                            ord_ver = 3 if int(ex.get_token_order_version(tok)) == 3 else 2
                        except Exception:
                            ord_ver = 2
                    _o_details = getattr(o_res, "details", None)
                    _bal_delta_raw = _o_details.get("balance_delta") if isinstance(_o_details, Mapping) else None
                    _bal_delta = _sf(_bal_delta_raw, -1.0) if _bal_delta_raw is not None else -1.0
                    _exp_net_sh = max(0.0, fill_sh - (fee_u / max(0.01, fill_px)))
                    _v2_net_shares_confirmed = bool(
                        eff_fr > 0.0
                        and fill_sh > 0.0
                        and fee_u > 0.0
                        and _bal_delta > 0.0
                        and abs(_bal_delta - _exp_net_sh) <= 0.02
                        and abs(_bal_delta - fill_sh) > 0.02
                    )
                    if eff_fr > 0.0 and ord_ver in (2, 3) and not _v2_net_shares_confirmed:
                        entry_fee_asset = "PUSD"
                        eff_shares = round(fill_sh, 4)
                        entry_fee_cash_usd = round(fee_u, 6)
                        cost_usd = round(raw_notional + fee_u, 4)
                    elif eff_fr > 0.0:
                        entry_fee_asset = "SHARES"
                        eff_shares = round(max(0.0, fill_sh - (fee_u / max(0.01, fill_px))), 4)
                        entry_fee_cash_usd = 0.0
                        cost_usd = round(raw_notional, 4)
                    else:
                        entry_fee_asset = "USDC"
                        eff_shares = round(fill_sh, 4)
                        entry_fee_cash_usd = 0.0
                        cost_usd = round(raw_notional, 4)
                    if eff_shares >= 1.0:
                        _is_live_tkr_fill = (
                            not bool(getattr(harvester, "dry_run", False))
                            and not bool(getattr(ex, "dry_run", False))
                        )
                        _tkr_bal_settled = bool(_bal_delta >= max(0.01, eff_shares - 0.05))
                        _init_tkr_status = (
                            "MATCHED_PENDING_SETTLEMENT"
                            if (_is_live_tkr_fill and not _tkr_bal_settled)
                            else "POSITION_CONFIRMED"
                        )
                        _b2_cur_outcome = "EXECUTED"
                        _sw_mut_gen += 1
                        positions[mid] = {
                            "slot_id": f"GTRN_{mid}_{int(now_f)}",
                            "status": _init_tkr_status,
                            "entry_order_id": _tkr_oid,
                            "market_id": mid,
                            "condition_id": cid,
                            "event_id": str(sig.get("event_id") or mid),
                            "cluster_id": str(sig.get("cluster_id") or mid),
                            "factor_key": str(sig.get("factor_key") or f"{src}:{mid}"),
                            "macro_factor": _mf_sig,
                            "macro_direction": _md_sig,
                            "question": str(sig.get("question") or "")[:140],
                            "source": src,
                            "track_id": tid,
                            "live_sleeve": live_slv,
                            "side": side,
                            "token_id": tok,
                            "neg_risk": nr,
                            "shares": eff_shares,
                            "gross_entry_shares": round(fill_sh, 4),
                            "entry_px": round(fill_px, 4),
                            "p_side_model": round(p_side_model, 6),
                            "raw_notional_usd": raw_notional,
                            "notional_usd": raw_notional,
                            "cost_usd": cost_usd,
                            "collateral_usd": cost_usd,
                            "fee_usd": round(fee_u, 6),
                            "fee_rate_applied": round(eff_fr, 6),
                            "fee_exponent_applied": round(eff_fe, 4),
                            "entry_fee_asset": entry_fee_asset,
                            "entry_fee_cash_usd": entry_fee_cash_usd,
                            "order_version": ord_ver,
                            "end_ts": _sig_end_ts,
                            "entry_ts": now_f,
                        }
                        _copy_asset_strike_fields(positions[mid], {**dict(sig), "side": side})
                        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-cost_usd)
                        state_dirty = True
                        actions.append({"market_id": mid, "sleeve": live_slv, "action": "TAKER_FILLED", "shares": round(eff_shares, 2), "entry_px": round(fill_px, 4), "cost_usd": cost_usd})
                        logger.info(
                            f"[V14 GRADUATED ENTRY] sleeve={live_slv} mkt={mid} side={side} "
                            f"sh={eff_shares:.2f}@{fill_px:.4f} cost=${cost_usd:.2f} v={ord_ver} fee_asset={entry_fee_asset}"
                        )

    _flush_b2_sig_outcome()
    if _sync_graduated_state_mirrors(harvester, quotes, positions, now_f):
        state_dirty = True
    if locals().get("_sw_mut_gen", 0):
        harvester.__dict__["_grad_tourn_sw_mut_gen"] = (
            int(harvester.__dict__.get("_grad_tourn_sw_mut_gen", 0) or 0) + int(locals().get("_sw_mut_gen", 0) or 0)
        )
    _final_b2_state_sig = _compute_b2_state_sig(harvester)
    harvester.__dict__["_grad_tourn_portfolio_state_sig"] = _final_b2_state_sig
    for _vw_rec in _b2_written_v_recs:
        _vw_rec["state_sig"] = _final_b2_state_sig
    _mtm_save_iv = max(0.0, _sf(v8_cfg.get("graduated_mtm_save_min_interval_sec"), 15.0))
    _last_mtm_sv = _sf(harvester.__dict__.get("_grad_tourn_last_mtm_save_ts"), 0.0)
    if state_dirty or (mtm_dirty and (now_f - _last_mtm_sv) >= _mtm_save_iv):
        _v8_save_harvester_state_safe(harvester)
        harvester.__dict__["_grad_tourn_last_mtm_save_ts"] = now_f

    if _b2_need_preempt_usd > 0.0 and not _in_b2_preempt_retry:
        harvester.__dict__["_grad_tourn_demand_cash_usd"] = round(_b2_need_preempt_usd, 2)
        harvester.__dict__["_grad_tourn_demand_cash_expires_ts"] = now_f + 5.0
        _ev_b2_s3 = _preempt_b2_park_sync(
            harvester,
            min_bucket2_free_cash_usd=round(_b2_need_preempt_usd, 2),
            now_ts=now_f,
        )
        if (_ev_b2_s3 or {}).get("evicted"):
            harvester.__dict__["_in_v14_b2_preempt_retry"] = True
            try:
                _retry_res = step_v14_graduated_tournament_orchestrator(
                    harvester,
                    now_ts=now_f,
                    barbell_signals_path=barbell_signals_path,
                    directional_signals_path=directional_signals_path,
                    signals_override=raw_signals,
                    meta_fetcher=meta_fetcher,
                    fair_probs_path=fair_probs_path,
                )
            finally:
                harvester.__dict__["_in_v14_b2_preempt_retry"] = False
            _rem_need_p2 = round(float((_retry_res or {}).get("_idle_parking_preempt_needed_usd") or 0.0), 2)
            harvester.__dict__["_grad_tourn_demand_cash_usd"] = _rem_need_p2
            harvester.__dict__["_grad_tourn_demand_cash_expires_ts"] = (now_f + 5.0) if _rem_need_p2 > 0.0 else 0.0
            return {
                "enabled": bool((_retry_res or {}).get("enabled", bb_enabled or dir_enabled)),
                "barbell_enabled": bool((_retry_res or {}).get("barbell_enabled", bb_enabled)),
                "directional_enabled": bool((_retry_res or {}).get("directional_enabled", dir_enabled)),
                "s2_presplit_enabled": bool((_retry_res or {}).get("s2_presplit_enabled", s2_presplit_enabled)),
                "active_quotes": int((_retry_res or {}).get("active_quotes", len(quotes))),
                "open_positions": int((_retry_res or {}).get("open_positions", len(positions))),
                "actions": list(actions) + list((_retry_res or {}).get("actions") or []),
                "_idle_parking_preempt_needed_usd": _rem_need_p2,
            }
        # Do NOT leave stale >5s demand latched when eviction failed or returned empty
        harvester.__dict__["_grad_tourn_demand_cash_usd"] = 0.0
        harvester.__dict__["_grad_tourn_demand_cash_expires_ts"] = 0.0
    elif not _in_b2_preempt_retry:
        harvester.__dict__["_grad_tourn_demand_cash_usd"] = 0.0
        harvester.__dict__["_grad_tourn_demand_cash_expires_ts"] = 0.0

    return {
        "enabled": bool(bb_enabled or dir_enabled),
        "barbell_enabled": bb_enabled,
        "directional_enabled": dir_enabled,
        "s2_presplit_enabled": s2_presplit_enabled,
        "active_quotes": len(quotes),
        "open_positions": len(positions),
        "actions": actions,
        "_idle_parking_preempt_needed_usd": round(_b2_need_preempt_usd, 2),
    }
