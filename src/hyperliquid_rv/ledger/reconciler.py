"""Exchange state reconciliation and fault classification (F-14)."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Any, Literal, Mapping, Optional, Sequence

from src.hyperliquid_rv.exchange.client import InfoClient
from src.hyperliquid_rv.ledger.accounting import AccountingLedger, LedgerSnapshot


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    """Exact 5-field exchange reconciliation report (PROJECT.md § Interface Contracts #4)."""

    ts_ms: int
    cash_diff_usd: float
    position_diffs: dict[str, dict[str, float]]
    open_order_diffs: tuple[dict[str, Any], ...]
    status: Literal["MATCH", "DRIFT", "CRITICAL_MISMATCH"]


def _normalize_info_base_url(info_url: str) -> str:
    cleaned = str(info_url).strip().rstrip("/")
    if cleaned.endswith("/info"):
        cleaned = cleaned[:-5]
    return cleaned


def reconcile_cash_and_positions(
    *,
    local_cash_usd: float,
    exchange_cash_usd: float,
    local_positions: Optional[Mapping[str, float]] = None,
    exchange_positions: Optional[Mapping[str, float]] = None,
    local_open_oids: Optional[Sequence[int]] = None,
    exchange_open_oids: Optional[Sequence[int]] = None,
    drift_tol_usd: float = 1.0,
    critical_tol_usd: float = 5.0,
    pos_tol: float = 1e-8,
    ts_ms: Optional[int] = None,
) -> ReconciliationReport:
    """Compare local cash, positions, and open order OIDs against exchange balances."""
    l_cash = float(local_cash_usd)
    e_cash = float(exchange_cash_usd)
    if not (math.isfinite(l_cash) and math.isfinite(e_cash)):
        raise ValueError("local_cash_usd and exchange_cash_usd must be finite")

    cash_diff = e_cash - l_cash

    l_pos = {str(k): float(v) for k, v in (local_positions or {}).items() if abs(float(v)) > pos_tol}
    e_pos = {str(k): float(v) for k, v in (exchange_positions or {}).items() if abs(float(v)) > pos_tol}
    position_diffs: dict[str, dict[str, float]] = {}
    for coin in sorted(set(l_pos.keys()) | set(e_pos.keys())):
        lv = l_pos.get(coin, 0.0)
        ev = e_pos.get(coin, 0.0)
        if abs(ev - lv) > pos_tol:
            position_diffs[coin] = {
                "local": lv,
                "exchange": ev,
                "diff": ev - lv,
            }

    open_order_diffs_list: list[dict[str, Any]] = []
    if local_open_oids is not None and exchange_open_oids is not None:
        l_oids = {int(x) for x in local_open_oids}
        e_oids = {int(x) for x in exchange_open_oids}
        for oid in sorted(l_oids - e_oids):
            open_order_diffs_list.append({"oid": oid, "kind": "MISSING_ON_EXCHANGE"})
        for oid in sorted(e_oids - l_oids):
            open_order_diffs_list.append({"oid": oid, "kind": "PHANTOM_ON_EXCHANGE"})

    open_order_diffs = tuple(open_order_diffs_list)

    if len(position_diffs) > 0 or abs(cash_diff) > float(critical_tol_usd):
        status: Literal["MATCH", "DRIFT", "CRITICAL_MISMATCH"] = "CRITICAL_MISMATCH"
    elif abs(cash_diff) > float(drift_tol_usd) or len(open_order_diffs) > 0:
        status = "DRIFT"
    else:
        status = "MATCH"

    return ReconciliationReport(
        ts_ms=int(ts_ms) if ts_ms is not None else int(time.time() * 1000),
        cash_diff_usd=float(cash_diff),
        position_diffs=position_diffs,
        open_order_diffs=open_order_diffs,
        status=status,
    )


reconcile_balances = reconcile_cash_and_positions


def _fetch_exchange_balances(
    info: InfoClient,
    user: str,
) -> tuple[float, dict[str, float], list[int]]:
    user_str = str(user or "").strip()
    ch = info.clearinghouse_state(user_str)
    spot_ch = info.spot_clearinghouse_state(user_str)
    oo = info.open_orders(user_str)

    ms = ch.get("marginSummary") or {}
    ex_equity = float(ms.get("accountValue", 0.0))
    if not math.isfinite(ex_equity):
        raise ValueError("Exchange marginSummary.accountValue must be finite")
    ex_upnl = 0.0
    ex_pos: dict[str, float] = {}
    for wrapper in ch.get("assetPositions") or []:
        pos = wrapper.get("position", wrapper) if isinstance(wrapper, Mapping) else {}
        if not isinstance(pos, Mapping):
            continue
        coin = str(pos.get("coin", "")).strip()
        szi = float(pos.get("szi", 0.0))
        upnl = float(pos.get("unrealizedPnl", 0.0))
        if not (math.isfinite(szi) and math.isfinite(upnl)):
            raise ValueError(f"Non-finite position numeric for {coin}")
        ex_upnl += upnl
        if coin and abs(szi) > 1e-12:
            ex_pos[coin] = szi

    if isinstance(spot_ch, Mapping):
        for bal in spot_ch.get("balances") or []:
            if not isinstance(bal, Mapping):
                continue
            s_coin = str(bal.get("coin", "")).strip()
            if not s_coin:
                continue
            raw_tot = bal.get("total", 0.0)
            if raw_tot is None or raw_tot == "":
                s_tot = 0.0
            elif isinstance(raw_tot, bool):
                raise ValueError(f"Non-numeric spot balance total for {s_coin}: {raw_tot!r}")
            else:
                s_tot = float(raw_tot)
            if not math.isfinite(s_tot):
                raise ValueError(f"Non-finite spot balance total for {s_coin}: {raw_tot!r}")
            if s_coin.upper() == "USDC":
                continue
            if abs(s_tot) > 1e-12:
                pos_key = s_coin if s_coin.startswith("spot:") else f"spot:{s_coin}"
                ex_pos[pos_key] = s_tot

    ex_cash = ex_equity - ex_upnl
    ex_open_oids = [int(o["oid"]) for o in (oo or []) if isinstance(o, Mapping) and o.get("oid") is not None]
    return ex_cash, ex_pos, ex_open_oids


def reconcile_against_exchange(
    snap_or_ledger: Optional[LedgerSnapshot | AccountingLedger] = None,
    info_client: Optional[InfoClient] = None,
    *,
    ledger: Optional[AccountingLedger] = None,
    local_positions: Optional[Mapping[str, float]] = None,
    local_cash_usd: Optional[float] = None,
    local_open_oids: Optional[Sequence[int]] = None,
    info_url: Optional[str] = None,
    user: Optional[str] = None,
    account_address: Optional[str] = None,
    drift_tol_usd: float = 1.0,
    critical_tol_usd: float = 5.0,
) -> ReconciliationReport:
    """Reconcile local ledger/snapshot/balances against Hyperliquid /info state."""
    eff_info = info_client
    if eff_info is None:
        if not info_url:
            raise ValueError("Either info_client or info_url must be provided")
        eff_info = InfoClient(base_url=_normalize_info_base_url(info_url))

    eff_user = str(account_address if account_address is not None else (user or "")).strip()

    target = ledger if ledger is not None else snap_or_ledger
    eff_local_open_oids: Optional[Sequence[int]] = local_open_oids
    if isinstance(target, AccountingLedger):
        snap = target.snapshot()
        eff_cash = snap.cash_usd if local_cash_usd is None else float(local_cash_usd)
        eff_pos = dict(snap.open_positions) if local_positions is None else dict(local_positions)
        if eff_local_open_oids is None:
            eff_local_open_oids = sorted(target.open_order_oids)
    elif isinstance(target, LedgerSnapshot):
        eff_cash = target.cash_usd if local_cash_usd is None else float(local_cash_usd)
        eff_pos = dict(target.open_positions) if local_positions is None else dict(local_positions)
    else:
        if local_cash_usd is None:
            raise ValueError("local_cash_usd required when no LedgerSnapshot/AccountingLedger provided")
        eff_cash = float(local_cash_usd)
        eff_pos = dict(local_positions or {})

    ex_cash, ex_pos, ex_oids = _fetch_exchange_balances(eff_info, eff_user)
    perp_coins = {k for k in ex_pos.keys() if not k.startswith("spot:")}
    mapped_ex_pos: dict[str, float] = {}
    for k, v in ex_pos.items():
        if k.startswith("spot:"):
            s_coin = k[5:]
            if (
                k not in eff_pos
                and s_coin in eff_pos
                and abs(float(eff_pos[s_coin])) > 1e-12
                and s_coin not in perp_coins
            ):
                mapped_ex_pos[s_coin] = v
            else:
                mapped_ex_pos[k] = v
        else:
            mapped_ex_pos[k] = v
    return reconcile_cash_and_positions(
        local_cash_usd=eff_cash,
        exchange_cash_usd=ex_cash,
        local_positions=eff_pos,
        exchange_positions=mapped_ex_pos,
        local_open_oids=eff_local_open_oids,
        exchange_open_oids=ex_oids if eff_local_open_oids is not None else None,
        drift_tol_usd=drift_tol_usd,
        critical_tol_usd=critical_tol_usd,
    )


reconcile = reconcile_against_exchange


def reconcile_with_exchange(
    ledger: AccountingLedger | LedgerSnapshot,
    *,
    info_url: Optional[str] = None,
    info_client: Optional[InfoClient] = None,
    user: Optional[str] = None,
    account_address: Optional[str] = None,
    drift_tol_usd: float = 1.0,
    critical_tol_usd: float = 5.0,
) -> ReconciliationReport:
    """Reconcile an AccountingLedger or LedgerSnapshot against Hyperliquid /info."""
    return reconcile_against_exchange(
        ledger,
        info_client=info_client,
        info_url=info_url,
        user=user,
        account_address=account_address,
        drift_tol_usd=drift_tol_usd,
        critical_tol_usd=critical_tol_usd,
    )


__all__ = [
    "ReconciliationReport",
    "reconcile",
    "reconcile_against_exchange",
    "reconcile_balances",
    "reconcile_cash_and_positions",
    "reconcile_with_exchange",
]
