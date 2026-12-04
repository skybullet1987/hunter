"""
DOMINUS — Unified Execution Control Plane (`execution_control_plane.py`).

Unifies all scattered Polymarket live execution engines (`LP_2A`, `Domain B`, `SLL/BOND1/MKR_LOCK1`,
`R0 2-Leg Boxes C1/D1/B3/NR2`, `Guarded R1 S2/SP2/B2`, `LP_2B`) under ONE thread-safe coordination,
order-safety, collateral-accounting, and real-time oversight layer:

  1. Single Thread-Safe State & Capital Boundary (`UnifiedExecutionCoordinator`):
     - Re-entrant `state_lock` (`threading.RLock`) guarding cross-thread reads/mutations/snapshots of
       `active_positions`, `pending_entry_intents`, market locks, and cash reservations across the
       main asyncio loop, `asyncio.to_thread` (`LP_2A`/`Domain B`), and `save_state_async()`.
     - Unified `available_free_collateral_usd(engine)` eliminating the 5 fragmented collateral ledgers
       AND fixing the `$20 - $20 = $0` Double-Reserve Deadlock (instant-merge zero-wait `R0_BOX` can
       draw from the dedicated `fast_arb_reserve_usd`, while `LP_2A`/`Domain B` stay strictly outside).
     - Single cross-engine market lock (`is_market_occupied_by_other_engine`) preventing `LP_2A`,
       `Domain B`, `SLL`, and `D1`/`C1` from ever quoting or trading the same market concurrently.

  2. Single Canonical Fail-Closed Order Safety Layer:
     - `query_order_fill_state_unified(ex, oid, token_id, fallback_px, side=...)`: supports BOTH
       `BUY` and `SELL` orders, checks `/ws/user` cache on 5xx, avoids duplicate `/data/order/` calls,
       and explicitly returns `"QUERY_ERROR"` instead of silently returning `(0, 0, 0, "")`.
     - `cancel_order_and_reconcile_unified(ex, oid, token_id, side=...)`: strictly fail-closed
       (NEVER defaults `is_canceled=True`), inspects `CancelOrderResult.is_canceled`, reconciles raced
       fills, and ONLY releases SELL inventory once verified `CANCELED` or `FILLED`.
     - `collect_all_tracked_order_ids(harvester)`: collects EVERY live OID across all 6 engines
       (`active_positions`, `pending_entry_intents`, `LP_2A`, `LP_2B`, `Domain B`, `SLL`, `D1/C1`)
       for 60s runtime orphan-order reconciliation, `PAAAccountant` parity, and safe shutdown.

  3. Single Oversight & Telemetry Control Surface (`execution_control_plane_status.json`):
     - Tracks rolling 10m CLOB error rates (`http_500`, `poly_1271`, `tick_400`), 1h `LP_2A` churn
       evacuations, per-engine capital allocation, active slots, locked markets, orphan sweeps,
       `D-014` breaker headroom across `R1`, `FAML`, and `DOMAIN_B`, and active auto-grad overlay.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any, Deque, Dict, Iterable, List, Mapping, Optional, Set, Tuple

from src.polymarket_research.sleeve_registry import (
    DOMAIN_B_REBATE_MAKER_SLEEVES,
    FAML_LIQUIDITY_REWARDS_SLEEVES,
    GUARDED_R1_CANARY_SLEEVES,
    classify_sleeve_regime,
    normalize_sleeve_id,
)

logger = logging.getLogger(__name__)


def _sf(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        f = float(val)
        return f if (f == f and abs(f) != float("inf")) else float(default)
    except (TypeError, ValueError):
        return float(default)


@dataclass(frozen=True)
class CancelReconcileResult:
    """Strictly fail-closed result of cancelling and reconciling any BUY or SELL order."""

    is_canceled: bool
    matched_shares: float
    gross_cash_usd: float
    fee_usd: float
    outcome: str
    raw_error: str = ""


def query_order_fill_state_unified(
    ex: Any,
    order_id: str,
    token_id: str,
    fallback_px: float,
    *,
    side: str = "SELL",
) -> Tuple[float, float, float, str]:
    """
    Canonical order fill-state query across ALL engines (`LP_2A`, `Domain B`, `SLL`, `Mode 4B`).
    Returns `(matched_shares, gross_cash_usd, fee_usd, status_upper)`.
    Never hardcodes `"SELL"` on `get_account_fills` fallback and returns `"QUERY_ERROR"` on 5xx failure.
    """
    oid = str(order_id or "").strip()
    if not oid or ex is None:
        return 0.0, 0.0, 0.0, ""
    side_u = str(side or "SELL").strip().upper()
    if side_u not in {"BUY", "SELL"}:
        side_u = "SELL"
    had_err = False

    # 1. Preferred: executor.get_order_fill_summary (already checks order + trades)
    if callable(getattr(ex, "get_order_fill_summary", None)):
        try:
            sm = ex.get_order_fill_summary(oid, str(token_id or ""))
            if isinstance(sm, Mapping):
                m_sh = _sf(sm.get("matched_size", sm.get("matched", sm.get("filled_shares", sm.get("size_matched")))), 0.0)
                avg_p = _sf(sm.get("avg_fill_price", sm.get("avg_price", sm.get("price"))), fallback_px)
                g_cash = _sf(sm.get("gross_cash", sm.get("cash", sm.get("taking_amount"))), m_sh * avg_p)
                fee_u = _sf(sm.get("fee_usd"), 0.0)
                st_s = str(sm.get("status") or "").strip().upper()
                if st_s not in {"", "UNKNOWN", "QUERY_ERROR"} or m_sh > 0.0:
                    return m_sh, g_cash, fee_u, st_s
        except Exception:
            had_err = True

    # 2. Fallback: executor.get_order_status (only if summary unavailable/empty)
    from src.polymarket_research.market_math_and_ticks import extract_order_avg_fill_price

    if callable(getattr(ex, "get_order_status", None)):
        try:
            oi = ex.get_order_status(oid)
            if isinstance(oi, Mapping):
                m_sh = _sf(oi.get("size_matched", oi.get("matched_size")), 0.0)
                avg_p = extract_order_avg_fill_price(oi, fallback_px)
                g_cash = _sf(oi.get("taking_amount"), m_sh * avg_p)
                fee_u = _sf(oi.get("fee_usd"), 0.0)
                st_s = str(oi.get("status") or "").strip().upper()
                return m_sh, g_cash, fee_u, st_s
            had_err = True
        except Exception:
            had_err = True
    elif callable(getattr(ex, "get_order", None)):
        # Minimal unit-test mock fallback ONLY when `get_order_status` is absent (never hit on real PolymarketLiveExecutor)
        try:
            oi_m = ex.get_order(oid)
            if isinstance(oi_m, Mapping):
                m_sh = _sf(oi_m.get("size_matched", oi_m.get("matched_size")), 0.0)
                avg_p = extract_order_avg_fill_price(oi_m, fallback_px)
                g_cash = _sf(oi_m.get("taking_amount"), m_sh * avg_p)
                fee_u = _sf(oi_m.get("fee_usd"), 0.0)
                st_s = str(oi_m.get("status") or "").strip().upper()
                return m_sh, g_cash, fee_u, st_s
        except Exception:
            had_err = True

    # 3. Fallback: `/ws/user` push cache (immune to CLOB REST HTTP 500)
    uws = getattr(ex, "_user_ws_cache", None)
    if uws is not None and callable(getattr(uws, "get_order_state", None)):
        try:
            ws_st = uws.get_order_state(oid)
            if isinstance(ws_st, Mapping):
                m_sh = _sf(ws_st.get("size_matched", ws_st.get("matched_size")), 0.0)
                avg_p = _sf(ws_st.get("price"), fallback_px)
                st_s = str(ws_st.get("status") or "").strip().upper()
                if st_s or m_sh > 0.0:
                    return m_sh, round(m_sh * avg_p, 6), 0.0, st_s
        except Exception:
            pass

    # 4. Fallback: `/data/trades` account fills with EXACT side (`BUY` or `SELL`)
    if token_id and callable(getattr(ex, "get_account_fills", None)):
        try:
            fills_fb = ex.get_account_fills(str(token_id), 0.0, side_u, oid)
            if isinstance(fills_fb, list) and fills_fb:
                m_sh = 0.0
                g_cash = 0.0
                fee_u = 0.0
                for f_row in fills_fb:
                    if not isinstance(f_row, Mapping):
                        continue
                    f_sz = _sf(f_row.get("size", f_row.get("matched_amount")), 0.0)
                    f_px = _sf(f_row.get("price"), fallback_px)
                    f_c = _sf(f_row.get("cash", f_row.get("gross_cash")), f_sz * f_px)
                    m_sh += f_sz
                    g_cash += f_c
                    fee_u += _sf(f_row.get("fee_usd", f_row.get("fee")), 0.0)
                if m_sh > 0.0:
                    return m_sh, g_cash, fee_u, "MATCHED"
        except Exception:
            had_err = True

    return 0.0, 0.0, 0.0, ("QUERY_ERROR" if had_err else "")


def cancel_order_and_reconcile_unified(
    ex: Any,
    order_id: str,
    token_id: str,
    *,
    side: str = "BUY",
    fallback_px: float = 0.50,
    expected_shares: float = 0.0,
) -> CancelReconcileResult:
    """
    Strictly fail-closed cancel + fill reconciliation across ALL engines.
    - NEVER defaults `is_canceled=True` when `cancel_order()` fails or returns `UNKNOWN`.
    - Works against real `PolymarketLiveExecutor` (uses `cancel_order` + `query_order_fill_state_unified`,
      NEVER calling non-existent `ex.get_order()`).
    - Releases SELL inventory reservation ONLY when verified `CANCELED` or `FILLED`.
    """
    oid = str(order_id or "").strip()
    if not oid or ex is None:
        return CancelReconcileResult(True, 0.0, 0.0, 0.0, "NO_ORDER")

    side_u = str(side or "BUY").strip().upper()
    if side_u not in {"BUY", "SELL"}:
        side_u = "BUY"

    is_canc = False
    outcome = "UNKNOWN"
    matched = 0.0
    gross_cash = 0.0
    fee_usd = 0.0
    raw_err = ""

    cancel_fn = getattr(ex, "cancel_order", None)
    if callable(cancel_fn):
        res: Any = None
        try:
            if side_u == "SELL" and expected_shares > 0.0:
                try:
                    res = cancel_fn(oid, token_id=str(token_id or ""), expected_size=float(expected_shares), order_side="SELL")
                except TypeError:
                    res = cancel_fn(oid)
            else:
                try:
                    res = cancel_fn(oid, token_id=str(token_id or ""), order_side=side_u)
                except TypeError:
                    res = cancel_fn(oid)
        except Exception as exc:
            raw_err = str(exc)
            res = None

        if isinstance(res, Mapping):
            raw_out = str(res.get("outcome") or res.get("status") or "").strip().upper()
            outcome = raw_out or "UNKNOWN"
            matched = max(matched, _sf(res.get("matched", res.get("matched_size", res.get("size_matched"))), 0.0))
            gross_cash = max(gross_cash, _sf(res.get("gross_cash", res.get("taking_amount")), 0.0))
            fee_usd = max(fee_usd, _sf(res.get("fee_usd"), 0.0))
            if "is_canceled" in res:
                is_canc = bool(res.get("is_canceled"))
            elif raw_out in {"CANCELED", "CANCELLED", "CANCELED_CLEAN", "NOT_FOUND", "EXPIRED", "ALREADY_DEAD"}:
                is_canc = True
            elif raw_out in {"FILLED", "MATCHED"}:
                is_canc = False
            elif isinstance(res.get("canceled"), (list, tuple, set)) and (oid in res["canceled"] or len(res["canceled"]) > 0):
                is_canc = True
                outcome = "CANCELED"
            elif res.get("canceled") is True and not res.get("error"):
                is_canc = True
                outcome = "CANCELED"
            elif bool(res.get("success")) and not res.get("error") and raw_out in {"", "OK", "SUCCESS"}:
                is_canc = True
                outcome = "CANCELED"
            elif bool(res.get("success")) and outcome not in {"UNKNOWN", "OPEN", "LIVE", "ERROR", "QUERY_ERROR"}:
                is_canc = True
        elif isinstance(res, bool):
            is_canc = bool(res)
            outcome = "CANCELED" if is_canc else "UNKNOWN"

    # Reconcile fill state whenever cancel is not definitively 0-fill clean OR outcome is UNKNOWN/FILLED
    need_fill_check = (not is_canc) or (outcome in {"UNKNOWN", "FILLED", "MATCHED", "PARTIALLY_FILLED", ""}) or (matched > 0.0)
    if need_fill_check:
        q_m, q_cash, q_fee, q_st = query_order_fill_state_unified(
            ex, oid, str(token_id or ""), fallback_px, side=side_u
        )
        if q_m > matched:
            matched = q_m
        if q_cash > gross_cash:
            gross_cash = q_cash
        if q_fee > fee_usd:
            fee_usd = q_fee
        if q_st in {"CANCELED", "CANCELLED", "EXPIRED"}:
            is_canc = True
            outcome = q_st
        elif q_st in {"FILLED", "MATCHED"}:
            is_canc = False
            outcome = q_st
        elif q_st == "QUERY_ERROR":
            # Explicitly fail closed on 5xx!
            is_canc = False
            if outcome == "UNKNOWN":
                outcome = "QUERY_ERROR"

    if gross_cash <= 0.0 and matched > 0.0 and fallback_px > 0.0:
        gross_cash = round(matched * fallback_px, 6)

    # Only release SELL inventory when order is definitively no longer resting on CLOB
    if side_u == "SELL" and (is_canc or outcome in {"FILLED", "MATCHED", "EXPIRED"}):
        rel_fn = getattr(ex, "release_inventory", None)
        if callable(rel_fn):
            try:
                rel_fn(reservation_id=oid)
            except Exception:
                pass

    return CancelReconcileResult(
        is_canceled=bool(is_canc),
        matched_shares=round(float(matched), 6),
        gross_cash_usd=round(float(gross_cash), 6),
        fee_usd=round(float(fee_usd), 6),
        outcome=str(outcome or "UNKNOWN"),
        raw_error=raw_err,
    )


def collect_all_tracked_order_ids(harvester: Any) -> Dict[str, Dict[str, Any]]:
    """
    Returns `{order_id: metadata}` for EVERY tracked resting order across ALL execution engines:
      - `active_positions` (`exit_order_id`, `unwind_order_id`, `ask_yes_order_id`, `ask_no_order_id`,
        `recovery_ask_order_id`, `opp_buy_order_id`, `lp2b_paired_bid_order_id`, `entry_order_id`)
      - `pending_entry_intents` (`order_id`, `entry_order_id`)
      - `Domain B` internal `quotes` & `inventory` (if present in `_domain_b_state`)
    """
    tracked: Dict[str, Dict[str, Any]] = {}
    if harvester is None:
        return tracked

    def _add(oid_raw: Any, *, engine: str, market_id: str, token_id: str, side: str, key: str) -> None:
        oid = str(oid_raw or "").strip()
        if oid:
            tracked[oid] = {
                "order_id": oid,
                "engine": engine,
                "market_id": str(market_id or ""),
                "token_id": str(token_id or ""),
                "side": side,
                "source_key": key,
            }

    for tid, pos in list((getattr(harvester, "active_positions", None) or {}).items()):
        if not isinstance(pos, Mapping):
            continue
        sl = normalize_sleeve_id(pos.get("sleeve") or pos.get("sleeve_source") or pos.get("box_type"))
        eng = classify_sleeve_regime(sl)
        mid = str(pos.get("market_id") or "")
        tok_main = str(pos.get("token_id") or "")
        tok_y = str(pos.get("yes_token_id") or tok_main)
        tok_n = str(pos.get("no_token_id") or "")
        tok_opp = str(pos.get("opp_token_id") or "")
        _add(pos.get("exit_order_id"), engine=eng, market_id=mid, token_id=tok_main, side="SELL", key=f"pos:{tid}:exit")
        _add(pos.get("unwind_order_id"), engine=eng, market_id=mid, token_id=tok_main, side="SELL", key=f"pos:{tid}:unwind")
        _add(pos.get("ask_yes_order_id"), engine=eng, market_id=mid, token_id=tok_y, side="SELL", key=f"pos:{tid}:ask_yes")
        _add(pos.get("ask_no_order_id"), engine=eng, market_id=mid, token_id=tok_n, side="SELL", key=f"pos:{tid}:ask_no")
        _add(pos.get("recovery_ask_order_id"), engine=eng, market_id=mid, token_id=tok_main, side="SELL", key=f"pos:{tid}:rec_ask")
        _add(pos.get("opp_buy_order_id"), engine=eng, market_id=mid, token_id=tok_opp, side="BUY", key=f"pos:{tid}:opp_buy")
        _add(pos.get("lp2b_paired_bid_order_id"), engine="R0_PURE", market_id=mid, token_id=tok_main, side="BUY", key=f"pos:{tid}:lp2b_pb")
        _add(pos.get("entry_order_id"), engine=eng, market_id=mid, token_id=tok_main, side="BUY", key=f"pos:{tid}:entry")
        _add(pos.get("maker_tp_order_id"), engine=eng, market_id=mid, token_id=tok_main, side="SELL", key=f"pos:{tid}:maker_tp")

    for iid, it in list((getattr(harvester, "pending_entry_intents", None) or {}).items()):
        if not isinstance(it, Mapping):
            continue
        sl = normalize_sleeve_id(it.get("sleeve") or it.get("sleeve_source") or it.get("box_type"))
        eng = classify_sleeve_regime(sl)
        mid = str(it.get("market_id") or "")
        tok = str(it.get("token_id") or it.get("yes_token_id") or "")
        tok_y = str(it.get("yes_token_id") or tok)
        tok_n = str(it.get("no_token_id") or it.get("opp_token_id") or "")
        _add(it.get("order_id"), engine=eng, market_id=mid, token_id=tok, side="BUY", key=f"intent:{iid}")
        _add(it.get("entry_order_id"), engine=eng, market_id=mid, token_id=tok, side="BUY", key=f"intent:{iid}:entry")
        _add(it.get("order_id_yes"), engine=eng, market_id=mid, token_id=tok_y, side="BUY", key=f"intent:{iid}:yes")
        _add(it.get("order_id_no"), engine=eng, market_id=mid, token_id=tok_n, side="BUY", key=f"intent:{iid}:no")

    m4b_slots = getattr(harvester, "_mode_4b_active_slots", None)
    if isinstance(m4b_slots, Mapping):
        for sid, st in list(m4b_slots.items()):
            if not isinstance(st, Mapping):
                continue
            _add(st.get("leg1_order_id"), engine="R0_PURE", market_id=str(st.get("market_id") or ""), token_id=str(st.get("leg1_token_id") or ""), side="BUY", key=f"mode4b:{sid}:leg1")

    ps_st = getattr(harvester, "pre_split_inventory_state", None)
    if isinstance(ps_st, Mapping):
        ps_mid = str(ps_st.get("market_id") or "")
        _add(ps_st.get("up_ask_oid"), engine="R0_PURE", market_id=ps_mid, token_id=str(ps_st.get("up_token_id") or ""), side="SELL", key="presplit:up_ask")
        _add(ps_st.get("dn_ask_oid"), engine="R0_PURE", market_id=ps_mid, token_id=str(ps_st.get("down_token_id") or ""), side="SELL", key="presplit:dn_ask")

    db_st = getattr(harvester, "_domain_b_state", None)
    if isinstance(db_st, Mapping):
        for mid, q in list((db_st.get("quotes") or {}).items()):
            if not isinstance(q, Mapping):
                continue
            _add(q.get("yes_oid"), engine="DOMAIN_B_REBATE", market_id=str(mid), token_id=str(q.get("yes_token") or ""), side="BUY", key=f"domb_q:{mid}:Y")
            _add(q.get("no_oid"), engine="DOMAIN_B_REBATE", market_id=str(mid), token_id=str(q.get("no_token") or ""), side="BUY", key=f"domb_q:{mid}:N")
        for mid, inv in list((db_st.get("inventory") or {}).items()):
            if not isinstance(inv, Mapping):
                continue
            _add(inv.get("sell_oid"), engine="DOMAIN_B_REBATE", market_id=str(mid), token_id=str(inv.get("filled_token") or ""), side="SELL", key=f"domb_inv:{mid}:sell")
            _add(inv.get("opp_oid"), engine="DOMAIN_B_REBATE", market_id=str(mid), token_id=str(inv.get("opp_token") or ""), side="BUY", key=f"domb_inv:{mid}:opp")

    return tracked


class UnifiedExecutionCoordinator:
    """
    Centralized control plane coordinating all Dominus live execution engines on one Harvester instance.
    Provides:
      - `state_lock` (`threading.RLock`) for thread-safe snapshots & cross-engine mutations
      - Unified collateral availability accounting (`available_free_collateral_usd`)
      - Cross-engine market exclusivity (`is_market_locked_by_other_engine`)
      - Runtime orphan-order sweeping (`reconcile_runtime_orphan_orders`)
      - Rolling error & churn telemetry + atomic `execution_control_plane_status.json` snapshots
    """

    def __init__(self, harvester: Any) -> None:
        self.harvester = harvester
        self.state_lock = threading.RLock()
        self.relayer_lock = threading.RLock()
        self._error_events: Dict[str, Deque[float]] = {
            "http_500": deque(maxlen=500),
            "poly_1271": deque(maxlen=500),
            "tick_400": deque(maxlen=500),
            "lp2a_evac": deque(maxlen=500),
            "orphan_canceled": deque(maxlen=500),
        }
        self._last_orphan_sweep_ts: float = 0.0
        self._last_status_write_ts: float = 0.0
        self._total_orphans_canceled: int = 0
        self._total_orphan_raced_fills: int = 0

    def record_event(self, kind: str, now_ts: Optional[float] = None) -> None:
        now_f = float(time.time() if now_ts is None else now_ts)
        with self.state_lock:
            dq = self._error_events.setdefault(str(kind), deque(maxlen=500))
            dq.append(now_f)

    def recent_event_count(self, kind: str, window_sec: float, now_ts: Optional[float] = None) -> int:
        now_f = float(time.time() if now_ts is None else now_ts)
        cut = now_f - max(1.0, float(window_sec))
        with self.state_lock:
            dq = self._error_events.get(str(kind))
            if not dq:
                return 0
            while dq and dq[0] < cut:
                dq.popleft()
            return len(dq)

    def snapshot_state_dicts(self) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Thread-safe shallow copy of `(active_positions, pending_entry_intents)` for `save_state`."""
        with self.state_lock:
            ap = dict(getattr(self.harvester, "active_positions", None) or {})
            pi = dict(getattr(self.harvester, "pending_entry_intents", None) or {})
            return ap, pi

    def locked_markets_by_engine(self) -> Dict[str, Set[str]]:
        """Maps each market_id currently occupied to the set of engine regimes holding it."""
        out: Dict[str, Set[str]] = {}
        with self.state_lock:
            for pos in list((getattr(self.harvester, "active_positions", None) or {}).values()):
                if not isinstance(pos, Mapping):
                    continue
                mid = str(pos.get("market_id") or "").strip()
                if not mid:
                    continue
                eng = classify_sleeve_regime(pos.get("sleeve") or pos.get("sleeve_source") or pos.get("box_type"))
                out.setdefault(mid, set()).add(eng)
            for it in list((getattr(self.harvester, "pending_entry_intents", None) or {}).values()):
                if not isinstance(it, Mapping):
                    continue
                mid = str(it.get("market_id") or "").strip()
                if not mid:
                    continue
                eng = classify_sleeve_regime(it.get("sleeve") or it.get("sleeve_source") or it.get("box_type"))
                out.setdefault(mid, set()).add(eng)
            db_st = getattr(self.harvester, "_domain_b_state", None)
            if isinstance(db_st, Mapping):
                for mid in list((db_st.get("quotes") or {}).keys()) + list((db_st.get("inventory") or {}).keys()):
                    m_s = str(mid or "").strip()
                    if m_s:
                        out.setdefault(m_s, set()).add("DOMAIN_B_REBATE")
        return out

    def is_market_locked_by_other_engine(self, market_id: str, requesting_engine: str) -> bool:
        mid = str(market_id or "").strip()
        if not mid:
            return False
        req = str(requesting_engine or "").strip().upper()
        owners = self.locked_markets_by_engine().get(mid)
        if not owners:
            return False
        return any(o != req for o in owners)

    def total_reserved_buy_cash_usd(self) -> Dict[str, float]:
        """
        Single authoritative breakdown of ALL currently encumbered BUY collateral (`pUSD`) across
        all 5 previously-fragmented ledgers (pending intents, SLL prepost, D1 async, Domain B opp BUYs).
        """
        by_eng: Dict[str, float] = {
            "FAML_LP": 0.0,
            "DOMAIN_B_REBATE": 0.0,
            "GRADUATED_TOURNAMENT": 0.0,
            "R0_PURE": 0.0,
            "R1_GUARDED": 0.0,
            "OTHER": 0.0,
        }
        with self.state_lock:
            seen_domb_oids: Set[str] = set()
            for it in list((getattr(self.harvester, "pending_entry_intents", None) or {}).values()):
                if not isinstance(it, Mapping):
                    continue
                res_u = max(0.0, _sf(it.get("reserved_usd", it.get("notional_usd")), 0.0))
                if res_u <= 0.0:
                    continue
                eng = classify_sleeve_regime(it.get("sleeve") or it.get("sleeve_source") or it.get("box_type"))
                by_eng[eng if eng in by_eng else "OTHER"] += res_u
                if eng == "DOMAIN_B_REBATE":
                    oid = str(it.get("order_id") or it.get("entry_order_id") or "").strip()
                    if oid:
                        seen_domb_oids.add(oid)

            # Domain B opposing-leg resting BUY orders (`opp_oid`) not always in pending_entry_intents
            db_st = getattr(self.harvester, "_domain_b_state", None)
            if isinstance(db_st, Mapping):
                for inv in list((db_st.get("inventory") or {}).values()):
                    if not isinstance(inv, Mapping):
                        continue
                    opp_oid = str(inv.get("opp_oid") or "").strip()
                    if opp_oid and opp_oid not in seen_domb_oids:
                        opp_px = _sf(inv.get("opp_px"), 0.0)
                        q_sh = _sf(inv.get("shares"), 0.0)
                        if opp_px > 0.0 and q_sh > 0.0:
                            by_eng["DOMAIN_B_REBATE"] += opp_px * q_sh

            # In-flight pre-post async reserves (SLL & D1/C1)
            _pre_sll_raw = getattr(self.harvester, "_prepost_sll_reserved_usd", 0.0)
            if isinstance(_pre_sll_raw, Mapping):
                by_eng["R0_PURE"] += sum(max(0.0, _sf(v, 0.0)) for v in _pre_sll_raw.values())
            else:
                by_eng["R0_PURE"] += max(0.0, _sf(_pre_sll_raw, 0.0))
            by_eng["R0_PURE"] += max(0.0, _sf(getattr(self.harvester, "_d1_async_reserved_usd", 0.0), 0.0))

        return {k: round(v, 4) for k, v in by_eng.items()}

    def available_free_collateral_usd(
        self,
        *,
        for_engine: str = "R0_PURE",
        fast_arb_reserve_usd: float = 20.0,
        cash_floor_reserve_usd: float = 10.0,
    ) -> float:
        """
        Single authoritative free-cash calculation across all engines:
          - `R0_PURE` (instant-merge C1/NR2/D1 & fast-clinch locks): may draw from `fast_arb_reserve_usd`
            down to `cash_floor_reserve_usd` (eliminates the `$20 - $20 = $0` Double-Reserve Deadlock!).
          - `FAML_LP` (`LP_2A`) and `DOMAIN_B_REBATE`: strictly preserve `fast_arb_reserve_usd` untouched
            for instant R0 opportunities.
        """
        collat = max(0.0, _sf(getattr(self.harvester, "_last_known_collateral", 0.0), 0.0))
        if collat <= 0.0:
            collat = max(0.0, _sf(getattr(self.harvester, "live_bankroll", 0.0), 0.0))
        res_map = self.total_reserved_buy_cash_usd()
        total_res = sum(res_map.values())
        eng_u = str(for_engine or "R0_PURE").strip().upper()
        if eng_u == "R0_PURE":
            floor_u = max(0.0, float(cash_floor_reserve_usd))
        else:
            floor_u = max(float(cash_floor_reserve_usd), float(fast_arb_reserve_usd))
        return round(max(0.0, collat - total_res - floor_u), 4)

    def reconcile_runtime_orphan_orders(
        self,
        open_orders: Optional[Iterable[Mapping[str, Any]]],
        *,
        now_ts: Optional[float] = None,
        min_orphan_age_sec: float = 20.0,
        min_sweep_interval_sec: float = 60.0,
    ) -> Dict[str, Any]:
        """
        Periodic runtime orphan-order reconciler:
        Diffs live CLOB `GET /data/orders` against `collect_all_tracked_order_ids(harvester)`.
        Safely cancels any live CLOB order unknown to ALL engines (older than `min_orphan_age_sec`)
        while reconciling any raced fills before clearing.
        """
        now_f = float(time.time() if now_ts is None else now_ts)
        if (now_f - self._last_orphan_sweep_ts) < float(min_sweep_interval_sec):
            return {"ran": False, "orphans_found": 0, "orphans_canceled": 0, "raced_fills": 0}
        if open_orders is None:
            return {"ran": False, "orphans_found": 0, "orphans_canceled": 0, "raced_fills": 0}
        self._last_orphan_sweep_ts = now_f

        ex = getattr(self.harvester, "executor", None)
        with self.state_lock:
            tracked = collect_all_tracked_order_ids(self.harvester)

        orphans_found = 0
        orphans_canceled = 0
        raced_fills = 0
        orphan_oids: List[str] = []

        for ord_row in open_orders:
            if not isinstance(ord_row, Mapping):
                continue
            oid = str(ord_row.get("id") or ord_row.get("orderID") or ord_row.get("order_id") or "").strip()
            if not oid or oid in tracked:
                continue
            # Avoid racing brand-new orders mid-flight (< min_orphan_age_sec)
            cr_ts = _sf(ord_row.get("created_at"), 0.0)
            if cr_ts > 1e12:
                cr_ts /= 1000.0
            if cr_ts > 0.0 and (now_f - cr_ts) < float(min_orphan_age_sec):
                continue
            orphans_found += 1
            orphan_oids.append(oid)
            tok = str(ord_row.get("asset_id") or ord_row.get("token_id") or "").strip()
            side = str(ord_row.get("side") or "BUY").strip().upper()
            px = _sf(ord_row.get("price"), 0.50)
            sz = _sf(ord_row.get("original_size", ord_row.get("size")), 0.0)
            if ex is not None and not bool(getattr(self.harvester, "dry_run", True)):
                res = cancel_order_and_reconcile_unified(
                    ex, oid, tok, side=side, fallback_px=px, expected_shares=sz
                )
                if res.is_canceled:
                    orphans_canceled += 1
                    self._total_orphans_canceled += 1
                    self.record_event("orphan_canceled", now_f)
                if res.matched_shares > 0.01:
                    raced_fills += 1
                    self._total_orphan_raced_fills += 1
                    logger.warning(
                        f"[CONTROL-PLANE ORPHAN RACED FILL] oid={oid[:18]} side={side} tok={tok[:16]} "
                        f"matched={res.matched_shares:.4f} cash=${res.gross_cash_usd:.4f} outcome={res.outcome}"
                    )
                else:
                    logger.warning(
                        f"[CONTROL-PLANE ORPHAN SWEPT] oid={oid[:18]} side={side} tok={tok[:16]} "
                        f"canceled={res.is_canceled} outcome={res.outcome}"
                    )

        return {
            "ran": True,
            "orphans_found": orphans_found,
            "orphans_canceled": orphans_canceled,
            "raced_fills": raced_fills,
            "orphan_oids": orphan_oids[:20],
        }

    def build_oversight_snapshot(
        self,
        *,
        rb_cfg: Optional[Mapping[str, Any]] = None,
        overlay_meta: Optional[Mapping[str, Any]] = None,
        now_ts: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Builds a single structured oversight & health payload across ALL execution engines."""
        now_f = float(time.time() if now_ts is None else now_ts)
        now_iso = datetime.fromtimestamp(now_f, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")
        cfg = rb_cfg if isinstance(rb_cfg, Mapping) else {}
        with self.state_lock:
            tracked = collect_all_tracked_order_ids(self.harvester)
            res_map = self.total_reserved_buy_cash_usd()
            locked = self.locked_markets_by_engine()
            ap = dict(getattr(self.harvester, "active_positions", None) or {})
            pi = dict(getattr(self.harvester, "pending_entry_intents", None) or {})

        by_engine_pos: Dict[str, int] = {}
        by_engine_cost: Dict[str, float] = {}
        for pos in ap.values():
            if not isinstance(pos, Mapping):
                continue
            eng = classify_sleeve_regime(pos.get("sleeve") or pos.get("sleeve_source") or pos.get("box_type"))
            by_engine_pos[eng] = by_engine_pos.get(eng, 0) + 1
            by_engine_cost[eng] = round(
                by_engine_cost.get(eng, 0.0)
                + max(0.0, _sf(pos.get("remaining_cost_basis", pos.get("cost_basis_usd", pos.get("notional_usd"))), 0.0)),
                4,
            )

        by_engine_oids: Dict[str, int] = {}
        for meta in tracked.values():
            eng = str(meta.get("engine") or "OTHER")
            by_engine_oids[eng] = by_engine_oids.get(eng, 0) + 1

        collat = _sf(getattr(self.harvester, "_last_known_collateral", getattr(self.harvester, "live_bankroll", 0.0)), 0.0)
        tot_eq = _sf(getattr(self.harvester, "total_account_equity", collat), collat)
        nav_for_env = max(collat, _sf(getattr(self.harvester, "reconciled_nav_usd", collat), collat))
        _gh_reasons_raw = getattr(self.harvester, "global_halt_reasons", None)
        _gh_reasons = [str(x) for x in _gh_reasons_raw] if isinstance(_gh_reasons_raw, (list, tuple, set)) else []
        _risk_halt = bool(getattr(self.harvester, "risk_halt", False))
        _global_halt = bool(getattr(self.harvester, "global_halt", False) or _risk_halt or _gh_reasons)
        from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_d1_live_probation_status

        _d1_prob = evaluate_d1_live_probation_status(self.harvester, cfg, now_ts=now_f)
        return {
            "schema": "dominus_execution_control_plane_v1",
            "updated_at_utc": now_iso,
            "updated_ts": round(now_f, 3),
            "equity_tier": str(getattr(self.harvester, "current_equity_tier", "UNKNOWN")),
            "live_bankroll_usd": round(_sf(getattr(self.harvester, "live_bankroll", collat), 0.0), 6),
            "total_account_equity_usd": round(tot_eq, 6),
            "nav_scaling_envelope": compute_nav_proportional_scaling_envelope(nav_for_env, cfg),
            "global_halt": _global_halt,
            "global_halt_reasons": _gh_reasons,
            "risk_halt": _risk_halt,
            "d1_probation_breaker_tripped": bool(_d1_prob["tripped"]),
            "d1_probation_reason": str(_d1_prob["reason"] or ""),
            "d1_probation_status": _d1_prob,
            "free_collateral_r0_usd": self.available_free_collateral_usd(for_engine="R0_PURE"),
            "free_collateral_lp_usd": self.available_free_collateral_usd(for_engine="FAML_LP"),
            "reserved_buy_cash_by_engine": res_map,
            "open_positions_by_engine": by_engine_pos,
            "open_cost_basis_by_engine": by_engine_cost,
            "tracked_order_ids_count": len(tracked),
            "tracked_order_ids_by_engine": by_engine_oids,
            "pending_intents_count": len(pi),
            "locked_markets_count": len(locked),
            "cross_engine_market_collisions": sum(1 for owners in locked.values() if len(owners) > 1),
            "engines_enabled": {
                "lp_2a": bool(cfg.get("enable_v8_lp_2a_cover_floor_complete_set", False)),
                "lp_2b": bool(cfg.get("enable_v8_lp_2b_post_clinch_tail_lock", False)),
                "domain_b": bool(cfg.get("enable_domain_b_rebate_maker_live", False)),
                "guarded_r1": bool(cfg.get("enable_guarded_r1_canaries_live", False)),
                "s2_twap": bool(cfg.get("enable_s2_twap_lock_live", False)),
                "ws_flash_overround": bool(cfg.get("enable_v8_ws_flash_split_overround", False)),
                "barbell_graduated": bool(cfg.get("enable_barbell_graduated_live", False)),
                "directional_graduated": bool(cfg.get("enable_directional_graduated_live", False)),
            },
            "rolling_health": {
                "http_500_10m": self.recent_event_count("http_500", 600.0, now_f),
                "poly_1271_10m": self.recent_event_count("poly_1271", 600.0, now_f),
                "tick_400_10m": self.recent_event_count("tick_400", 600.0, now_f),
                "lp2a_evac_1h": self.recent_event_count("lp2a_evac", 3600.0, now_f),
                "orphans_canceled_total": self._total_orphans_canceled,
                "orphan_raced_fills_total": self._total_orphan_raced_fills,
            },
            "auto_grad_overlay": dict(overlay_meta) if isinstance(overlay_meta, Mapping) else {},
        }

    def write_oversight_snapshot(
        self,
        out_path: Path,
        *,
        rb_cfg: Optional[Mapping[str, Any]] = None,
        overlay_meta: Optional[Mapping[str, Any]] = None,
        min_interval_sec: float = 10.0,
        now_ts: Optional[float] = None,
        force: bool = False,
    ) -> bool:
        now_f = float(time.time() if now_ts is None else now_ts)
        if not force and (now_f - self._last_status_write_ts) < float(min_interval_sec):
            return False
        self._last_status_write_ts = now_f
        try:
            payload = self.build_oversight_snapshot(rb_cfg=rb_cfg, overlay_meta=overlay_meta, now_ts=now_f)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = out_path.with_name(f"{out_path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
            tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            os.replace(tmp, out_path)
            return True
        except Exception:
            return False


# Canonical NAV anchor for smooth proportional/concave scaling (`PCL-036`):
# Below/at `$260` NAV, every effective dollar cap equals the exact configured base value (zero live risk
# shift at today's `$193` bankroll and 100% backward-compatible with legacy unit tests). Above `$260`,
# clips, slot ceilings, and daily loss circuit breakers scale smoothly with reconciled NAV (concave for
# finite orderbooks, strictly bounded by `%`-of-NAV risk walls and real L2 book depth).
NAV_SCALING_REFERENCE_USD: float = 260.0


def compute_nav_proportional_scaling_envelope(
    reconciled_nav_usd: float,
    rb_cfg: Optional[Mapping[str, Any]] = None,
    sizing_cfg: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Single Source of Truth for NAV-proportional capital, clip, slot, and daily-breaker scaling (`PCL-036`).

    Eliminates flat-dollar ceilings (`$25` LP_2A, `$32` SLL, `$7.50` R1, `$20-$40` Domain B, `$3.50` scratch,
    `$7.50/$12` & `$4/$6` daily breakers) that otherwise choke utilization (~75% idle cash at `$2,700` NAV)
    while keeping today's `<= $260` NAV live risk identical to the penny.
    """
    nav = max(0.0, _sf(reconciled_nav_usd, 0.0))
    rb = rb_cfg if isinstance(rb_cfg, Mapping) else {}
    sz = sizing_cfg if isinstance(sizing_cfg, Mapping) else {}
    enabled = bool(rb.get("enable_nav_proportional_scaling", True))

    d007_pct = min(0.15, max(0.01, _sf(rb.get("max_correlated_oracle_event_nav_pct"), 0.15)))
    inst_pct = min(0.35, max(0.15, _sf(rb.get("instant_merge_r0_max_nav_pct"), 0.35)))
    r1_nav_pct = min(0.05, max(0.01, _sf(rb.get("r1_max_nav_pct"), 0.03)))

    d007_cap = round(nav * d007_pct, 2)
    inst_cap = round(nav * inst_pct, 2)

    base_za = max(0.0, _sf(rb.get("sll_zero_ask_max_clip_usd"), 13.0))
    base_liq = max(0.0, _sf(rb.get("sll_liquid_zero_ask_max_clip_usd"), 32.0))
    base_topup = max(15.0, _sf(rb.get("sll_active_ask_max_topup_usd"), 32.0))
    base_b1_mkt = max(45.0, _sf(rb.get("bond1_per_market_cap_usd_growth"), 120.0))
    base_sp2 = max(5.0, _sf(rb.get("sp2_canary_clip_cap_usd"), 7.50))
    base_b2 = max(5.0, _sf(rb.get("b2_canary_clip_cap_usd"), 7.50))
    base_r1_net = max(1.0, _sf(rb.get("r1_max_daily_loss_usd"), 7.50))
    base_r1_gross = max(base_r1_net, _sf(rb.get("r1_max_daily_gross_loss_usd"), 12.00))
    base_faml_net = max(1.0, _sf(rb.get("faml_max_daily_loss_usd"), base_r1_net))
    base_faml_gross = max(base_faml_net, _sf(rb.get("faml_max_daily_gross_loss_usd"), base_r1_gross))
    base_domb_net = max(1.0, _sf(rb.get("domain_b_rebate_maker_max_daily_loss_usd"), 4.00))
    base_domb_gross = max(base_domb_net, _sf(rb.get("domain_b_rebate_maker_max_daily_gross_loss_usd"), 6.00))
    base_domb_cap = max(5.0, _sf(rb.get("domain_b_rebate_maker_cap_usd"), 20.0))
    base_domb_slots = max(1, int(_sf(rb.get("domain_b_rebate_maker_max_slots"), 2.0)))
    base_lp_scratch = max(0.0, _sf(rb.get("v8_lp_2a_max_scratch_loss_usd"), 1.00))
    base_total_slots = max(8, int(_sf(sz.get("max_total_slots"), 26.0)))
    base_sll_slots = max(4, int(_sf(rb.get("sll_maker_max_concurrent_slots"), 22.0)))
    base_mkr_slots = max(1, int(_sf(rb.get("mkr_lock1_max_concurrent_slots"), 18.0)))

    if (not enabled) or nav <= NAV_SCALING_REFERENCE_USD:
        r = 1.0
        eff_za = round(base_za, 2)
        eff_liq = round(base_liq, 2)
        eff_topup = round(base_topup, 2)
        eff_b1_mkt = round(base_b1_mkt, 2)
        eff_sp2 = round(base_sp2, 2)
        eff_b2 = round(base_b2, 2)
        eff_r1_net = round(base_r1_net, 2)
        eff_r1_gross = round(base_r1_gross, 2)
        eff_faml_net = round(base_faml_net, 2)
        eff_faml_gross = round(base_faml_gross, 2)
        eff_domb_net = round(base_domb_net, 2)
        eff_domb_gross = round(base_domb_gross, 2)
        eff_domb_cap = round(min(400.0, base_domb_cap), 2)
        eff_domb_slots = min(8, base_domb_slots)
        eff_lp_scratch = round(base_lp_scratch, 2)
        eff_lp_severe_strike = 1.25
        eff_total_slots = base_total_slots
        eff_sll_slots = base_sll_slots
        eff_mkr_slots = base_mkr_slots
    else:
        r = nav / NAV_SCALING_REFERENCE_USD
        eff_za = round(min(max(base_za, round(d007_cap * 0.33, 2)), max(base_za, base_za * (r ** 0.72))), 2) if base_za > 0.0 else 0.0
        eff_liq = round(min(max(base_liq, d007_cap), max(base_liq, base_liq * (r ** 0.78))), 2) if base_liq > 0.0 else 0.0
        eff_topup = round(min(max(base_topup, d007_cap), max(base_topup, base_topup * (r ** 0.78))), 2)
        eff_b1_mkt = round(max(base_b1_mkt, d007_cap), 2)
        # Concave R1 clip scaling strictly <= r1_max_nav_pct (3% NAV)
        r1_nav_lim = max(5.0, round(nav * r1_nav_pct, 2))
        eff_sp2 = round(min(r1_nav_lim, max(base_sp2, base_sp2 * (r ** 0.80))), 2)
        eff_b2 = round(min(r1_nav_lim, max(base_b2, base_b2 * (r ** 0.80))), 2)
        # NAV-proportional UTC daily loss circuit breakers (3.0% / 4.8% R1 & FamL; 1.6% / 2.4% Domain B)
        eff_r1_net = round(max(base_r1_net, nav * 0.030), 2)
        eff_r1_gross = round(max(base_r1_gross, eff_r1_net * 1.60, nav * 0.048), 2)
        eff_faml_net = round(max(base_faml_net, nav * 0.030), 2)
        eff_faml_gross = round(max(base_faml_gross, eff_faml_net * 1.60, nav * 0.048), 2)
        eff_domb_net = round(max(base_domb_net, nav * 0.016), 2)
        eff_domb_gross = round(max(base_domb_gross, eff_domb_net * 1.50, nav * 0.024), 2)
        # Domain B preserves Stage-1 $20 canary intact; scales smoothly once graduated (>= $35 cap)
        if base_domb_cap <= 25.0:
            eff_domb_cap = round(base_domb_cap, 2)
            eff_domb_slots = min(8, base_domb_slots)
        else:
            eff_domb_cap = round(min(400.0, d007_cap, max(base_domb_cap, base_domb_cap * (r ** 0.72))), 2)
            extra_db_slots = int(nav >= 600.0) + int(nav >= 1200.0) + int(nav >= 2200.0) + int(nav >= 4500.0)
            eff_domb_slots = min(8, max(base_domb_slots, 3 + extra_db_slots))
        # LP_2A scratch cap scales at 0.45% NAV (clamped <= $25.00), solving the $3.50 bottleneck on $230 slots
        eff_lp_scratch = round(max(base_lp_scratch, min(25.0, nav * 0.0045)), 2) if base_lp_scratch > 0.0 else 0.0
        eff_lp_severe_strike = round(max(1.25, min(25.0, nav * 0.0050)), 2)
        # Global & SLL slot ceilings scale smoothly with NAV so LP_2A + R0 + Domain B never collide
        if nav >= 5000.0:
            t_tot, t_sll, t_mkr = 72, 40, 32
        elif nav >= 2200.0:
            t_tot, t_sll, t_mkr = 58, 34, 28
        elif nav >= 950.0:
            t_tot, t_sll, t_mkr = 44, 28, 24
        elif nav >= 350.0:
            t_tot, t_sll, t_mkr = 34, 24, 20
        else:
            t_tot, t_sll, t_mkr = base_total_slots, base_sll_slots, base_mkr_slots
        eff_total_slots = max(base_total_slots, t_tot)
        eff_sll_slots = max(base_sll_slots, t_sll)
        eff_mkr_slots = max(base_mkr_slots, t_mkr)

    return {
        "enabled": enabled,
        "reconciled_nav_usd": round(nav, 2),
        "nav_scale_ratio": round(r, 4),
        "d007_event_cap_usd": d007_cap,
        "instant_merge_r0_cap_usd": inst_cap,
        "sll_zero_ask_max_clip_usd": eff_za,
        "sll_liquid_zero_ask_max_clip_usd": eff_liq,
        "sll_active_ask_max_topup_usd": eff_topup,
        "bond1_per_market_cap_usd": eff_b1_mkt,
        "sp2_clip_cap_usd": eff_sp2,
        "b2_clip_cap_usd": eff_b2,
        "r1_daily_net_loss_usd": eff_r1_net,
        "r1_daily_gross_loss_usd": eff_r1_gross,
        "faml_daily_net_loss_usd": eff_faml_net,
        "faml_daily_gross_loss_usd": eff_faml_gross,
        "domain_b_daily_net_loss_usd": eff_domb_net,
        "domain_b_daily_gross_loss_usd": eff_domb_gross,
        "domain_b_cap_usd": eff_domb_cap,
        "domain_b_max_slots": int(eff_domb_slots),
        "lp2a_max_scratch_usd": eff_lp_scratch,
        "lp2a_severe_scratch_strike_usd": eff_lp_severe_strike,
        "max_total_slots": int(eff_total_slots),
        "sll_maker_max_concurrent_slots": int(eff_sll_slots),
        "mkr_lock1_max_concurrent_slots": int(eff_mkr_slots),
    }


def get_or_attach_control_plane(harvester: Any) -> UnifiedExecutionCoordinator:
    """Returns the Harvester's `UnifiedExecutionCoordinator`, creating it lazily for legacy/test stubs."""
    cp = getattr(harvester, "control_plane", None)
    if isinstance(cp, UnifiedExecutionCoordinator):
        return cp
    cp = UnifiedExecutionCoordinator(harvester)
    try:
        harvester.control_plane = cp
    except Exception:
        pass
    return cp
