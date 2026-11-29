"""Hyperliquid Unified Account & Classic Margin Equity Resolver (Pure Python 3.12 Stdlib).

Handles Hyperliquid's ``unifiedAccount`` abstraction (where free USDC collateral resides in
``spotClearinghouseState.balances`` while ``clearinghouseState.marginSummary.accountValue``
reports ``0.0`` when flat) alongside classic separate-perp accounts, without altering existing
M1-M7 reconciler contracts.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Optional

from src.hyperliquid_rv.exchange.client import InfoClient
from src.hyperliquid_rv.exchange.specs import MIN_NOTIONAL_USD


@dataclass(frozen=True, slots=True)
class UnifiedEquitySnapshot:
    account_address: str
    account_mode: str
    perp_account_value_usd: float
    perp_unrealized_pnl_usd: float
    perp_margin_used_usd: float
    perp_withdrawable_usd: float
    spot_usdc_total_usd: float
    spot_usdc_hold_usd: float
    spot_usdc_available_usd: float
    unified_equity_usd: float
    free_collateral_usd: float
    open_positions: dict[str, dict[str, float]]
    open_orders_count: int


def _safe_float(val: Any, default: float = 0.0) -> float:
    if isinstance(val, bool) or val is None or val == "":
        return float(default)
    try:
        out = float(val)
    except (TypeError, ValueError):
        return float(default)
    return out if math.isfinite(out) else float(default)


def parse_unified_equity_payloads(
    *,
    account_address: str,
    clearinghouse_state: Mapping[str, Any],
    spot_clearinghouse_state: Optional[Mapping[str, Any]] = None,
    open_orders: Optional[list[Mapping[str, Any]]] = None,
    user_abstraction: Optional[Any] = None,
) -> UnifiedEquitySnapshot:
    """Deterministically compute effective equity from Hyperliquid /info payloads.

    Under ``unifiedAccount``, Hyperliquid backs perp margin directly with spot USDC:
      - When flat: ``perp.accountValue == 0`` and ``spot.USDC.total`` holds the full balance.
      - When in positions: ``perp.accountValue`` reflects perp unrealized/settled margin while
        ``spot.USDC.total`` holds spot USDC (with ``tokenToAvailableAfterMaintenance`` reporting
        post-maintenance available USDC).
    To prevent double-counting if perp ``accountValue`` already embeds positive collateral in
    classic mode vs unified mode, we resolve mode explicitly from ``userAbstraction`` (or infer
    ``unifiedAccount`` when perp ``accountValue == 0`` and ``spot_usdc_total > 0``).
    """
    ms = clearinghouse_state.get("marginSummary") or {}
    perp_val = _safe_float(ms.get("accountValue"), 0.0)
    perp_margin = _safe_float(ms.get("totalMarginUsed"), 0.0)
    perp_withdrawable = _safe_float(clearinghouse_state.get("withdrawable"), 0.0)

    perp_upnl = 0.0
    positions: dict[str, dict[str, float]] = {}
    for wrapper in clearinghouse_state.get("assetPositions") or []:
        pos = wrapper.get("position", wrapper) if isinstance(wrapper, Mapping) else {}
        if not isinstance(pos, Mapping):
            continue
        coin = str(pos.get("coin", "")).strip()
        szi = _safe_float(pos.get("szi"), 0.0)
        upnl = _safe_float(pos.get("unrealizedPnl"), 0.0)
        epx = _safe_float(pos.get("entryPx"), 0.0)
        perp_upnl += upnl
        if coin and abs(szi) > 1e-12:
            positions[coin] = {
                "szi": szi,
                "entry_px": epx,
                "unrealized_pnl": upnl,
                "position_value": _safe_float(pos.get("positionValue"), abs(szi * epx)),
            }

    spot_usdc_total = 0.0
    spot_usdc_hold = 0.0
    spot_usdc_avail_after_mm: Optional[float] = None
    if isinstance(spot_clearinghouse_state, Mapping):
        for bal in spot_clearinghouse_state.get("balances") or []:
            if not isinstance(bal, Mapping):
                continue
            if str(bal.get("coin", "")).strip().upper() == "USDC":
                spot_usdc_total = _safe_float(bal.get("total"), 0.0)
                spot_usdc_hold = _safe_float(bal.get("hold"), 0.0)
                break
        for pair in spot_clearinghouse_state.get("tokenToAvailableAfterMaintenance") or []:
            if isinstance(pair, (list, tuple)) and len(pair) == 2 and int(pair[0]) == 0:
                spot_usdc_avail_after_mm = _safe_float(pair[1], 0.0)
                break

    raw_mode = ""
    if isinstance(user_abstraction, str):
        raw_mode = user_abstraction.strip()
    elif isinstance(user_abstraction, Mapping):
        raw_mode = str(user_abstraction.get("abstraction", user_abstraction.get("mode", ""))).strip()

    if raw_mode:
        account_mode = raw_mode
    elif abs(perp_val) <= 1e-9 and spot_usdc_total > 0.0:
        account_mode = "unifiedAccount"
    else:
        account_mode = "classicPerp"

    is_unified = account_mode.lower() in {"unifiedaccount", "unified", "portfolio_margin"}
    spot_usdc_avail = (
        max(0.0, spot_usdc_avail_after_mm)
        if spot_usdc_avail_after_mm is not None
        else max(0.0, spot_usdc_total - spot_usdc_hold)
    )

    if is_unified:
        # In unifiedAccount, perp_val reflects perp PnL/isolated margin offset while spot_usdc_total holds USDC collateral
        unified_equity = max(0.0, spot_usdc_total + perp_val)
        free_collateral = max(0.0, min(unified_equity, spot_usdc_avail) if spot_usdc_avail > 0.0 else (unified_equity - perp_margin))
    else:
        unified_equity = max(0.0, perp_val)
        free_collateral = max(0.0, perp_withdrawable if perp_withdrawable > 0.0 else (perp_val - perp_margin))

    return UnifiedEquitySnapshot(
        account_address=str(account_address).strip(),
        account_mode=account_mode,
        perp_account_value_usd=round(perp_val, 6),
        perp_unrealized_pnl_usd=round(perp_upnl, 6),
        perp_margin_used_usd=round(perp_margin, 6),
        perp_withdrawable_usd=round(perp_withdrawable, 6),
        spot_usdc_total_usd=round(spot_usdc_total, 6),
        spot_usdc_hold_usd=round(spot_usdc_hold, 6),
        spot_usdc_available_usd=round(spot_usdc_avail, 6),
        unified_equity_usd=round(unified_equity, 6),
        free_collateral_usd=round(free_collateral, 6),
        open_positions=positions,
        open_orders_count=len(open_orders or ()),
    )


def fetch_unified_account_equity(
    info_client: InfoClient,
    account_address: str,
) -> UnifiedEquitySnapshot:
    """Query Hyperliquid /info (clearinghouseState, spotClearinghouseState, userAbstraction, openOrders)."""
    user = str(account_address or "").strip()
    if not user:
        raise ValueError("account_address is required to query unified equity")
    ch = info_client.clearinghouse_state(user)
    spot_ch = info_client.spot_clearinghouse_state(user)
    oo = info_client.open_orders(user)
    abstraction: Optional[Any] = None
    try:
        abstraction = info_client._post_info({"type": "userAbstraction", "user": user})
    except Exception:
        abstraction = None
    return parse_unified_equity_payloads(
        account_address=user,
        clearinghouse_state=ch,
        spot_clearinghouse_state=spot_ch,
        open_orders=oo,
        user_abstraction=abstraction,
    )


def compute_slot_pair_notional_usd(
    equity_usd: float,
    *,
    target_leverage: float = 1.0,
    n_slots: int = 1,
    n_legs_per_slot: int = 2,
    reserve_cash_frac: float = 0.10,
    max_leverage_cap: float = 2.0,
    min_leg_notional_usd: float = MIN_NOTIONAL_USD,
) -> tuple[float, bool, str]:
    """Compute safe gross notional per active slot respecting reserve buffer & $10/leg floor.

    Returns ``(slot_gross_notional_usd, allowed, reason)``.
    """
    eq = _safe_float(equity_usd, 0.0)
    if eq <= 0.0:
        return 0.0, False, "non_positive_equity"
    lev = max(0.0, min(float(max_leverage_cap), _safe_float(target_leverage, 1.0)))
    if lev <= 0.0:
        return 0.0, False, "non_positive_leverage"
    slots = max(1, int(n_slots))
    legs = max(2, int(n_legs_per_slot))
    reserve = max(0.0, min(0.50, _safe_float(reserve_cash_frac, 0.10)))
    deployable_gross = eq * (1.0 - reserve) * lev
    slot_notional = deployable_gross / float(slots)
    min_slot_gross = float(min_leg_notional_usd) * float(legs) * 1.15
    if slot_notional < min_slot_gross:
        return (
            round(slot_notional, 2),
            False,
            f"slot_notional_{slot_notional:.2f}_below_min_{min_slot_gross:.2f}",
        )
    return round(slot_notional, 2), True, "OK"
