"""Hyperliquid WebSocket frame parser, state cache, and optional async transport."""

from __future__ import annotations

import asyncio
import json
import math
import random
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Sequence


MAINNET_WS_URL: str = "wss://api.hyperliquid.xyz/ws"
TESTNET_WS_URL: str = "wss://api.hyperliquid-testnet.xyz/ws"
PING_FRAME: dict[str, str] = {"method": "ping"}
MAX_SUBSCRIPTIONS: int = 900

try:
    import websockets as _websockets_mod  # type: ignore[import-not-found]

    WEBSOCKETS_AVAILABLE: bool = bool(
        hasattr(_websockets_mod, "__version__")
        and callable(getattr(_websockets_mod, "connect", None))
    )
except ImportError:
    _websockets_mod = None  # type: ignore[assignment]
    WEBSOCKETS_AVAILABLE = False


# ---------------------------------------------------------------------------
# Subscription Builders
# ---------------------------------------------------------------------------


def sub_l2_book(
    coin: str,
    *,
    n_sig_figs: Optional[int] = None,
    mantissa: Optional[int] = None,
) -> dict[str, Any]:
    sub: dict[str, Any] = {"type": "l2Book", "coin": coin}
    if n_sig_figs is not None:
        sub["nSigFigs"] = int(n_sig_figs)
    if mantissa is not None:
        sub["mantissa"] = int(mantissa)
    return {"method": "subscribe", "subscription": sub}


def sub_trades(coin: str) -> dict[str, Any]:
    return {"method": "subscribe", "subscription": {"type": "trades", "coin": coin}}


def sub_candle(coin: str, interval: str) -> dict[str, Any]:
    return {
        "method": "subscribe",
        "subscription": {"type": "candle", "coin": coin, "interval": interval},
    }


def sub_active_asset_ctx(coin: str) -> dict[str, Any]:
    return {"method": "subscribe", "subscription": {"type": "activeAssetCtx", "coin": coin}}


def sub_all_mids(dex: Optional[str] = None) -> dict[str, Any]:
    sub: dict[str, Any] = {"type": "allMids"}
    if dex:
        sub["dex"] = dex
    return {"method": "subscribe", "subscription": sub}


def sub_bbo(coin: str) -> dict[str, Any]:
    return {"method": "subscribe", "subscription": {"type": "bbo", "coin": coin}}


def sub_user_events(user: str) -> dict[str, Any]:
    return {"method": "subscribe", "subscription": {"type": "userEvents", "user": user}}


def sub_order_updates(user: str) -> dict[str, Any]:
    return {"method": "subscribe", "subscription": {"type": "orderUpdates", "user": user}}


def sub_user_fills(user: str, *, aggregate_by_time: bool = False) -> dict[str, Any]:
    return {
        "method": "subscribe",
        "subscription": {
            "type": "userFills",
            "user": user,
            "aggregateByTime": bool(aggregate_by_time),
        },
    }


# ---------------------------------------------------------------------------
# Normalized Typed WS Events
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WsL2Level:
    px: float
    sz: float
    n: int


@dataclass(frozen=True, slots=True)
class WsL2BookEvent:
    coin: str
    bids: tuple[WsL2Level, ...]
    asks: tuple[WsL2Level, ...]
    best_bid: float
    best_ask: float
    bid_depth_usd: float
    ask_depth_usd: float
    event_ts_ms: int
    receipt_ts_ms: int
    receipt_mono_ns: int


@dataclass(frozen=True, slots=True)
class WsTradeEvent:
    coin: str
    side: str
    px: float
    sz: float
    tid: int
    event_ts_ms: int
    receipt_ts_ms: int
    receipt_mono_ns: int


@dataclass(frozen=True, slots=True)
class WsCandleEvent:
    coin: str
    interval: str
    open_ts_ms: int
    close_ts_ms: int
    bar_close_ts_ms: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    num_trades: int
    is_closed: bool
    event_ts_ms: int
    receipt_ts_ms: int
    receipt_mono_ns: int


@dataclass(frozen=True, slots=True)
class WsAssetCtxEvent:
    coin: str
    funding_rate: float
    open_interest: float
    oracle_px: float
    mark_px: float
    mid_px: float
    premium: float
    day_ntl_vlm: float
    event_ts_ms: int
    receipt_ts_ms: int
    receipt_mono_ns: int
    has_exchange_ts: bool = False


@dataclass(frozen=True, slots=True)
class WsBboEvent:
    coin: str
    best_bid: Optional[float]
    best_bid_sz: float
    best_ask: Optional[float]
    best_ask_sz: float
    event_ts_ms: int
    receipt_ts_ms: int
    receipt_mono_ns: int


@dataclass(frozen=True, slots=True)
class WsAllMidsEvent:
    mids: dict[str, float]
    receipt_ts_ms: int
    receipt_mono_ns: int


@dataclass(frozen=True, slots=True)
class WsUserFillEvent:
    coin: str
    side: str
    px: float
    sz: float
    oid: int
    tid: int
    fee: float
    closed_pnl: float
    crossed: bool
    is_snapshot: bool
    event_ts_ms: int
    receipt_ts_ms: int
    receipt_mono_ns: int


@dataclass(frozen=True, slots=True)
class WsOrderUpdateEvent:
    coin: str
    side: str
    limit_px: float
    sz: float
    orig_sz: float
    oid: int
    cloid: Optional[str]
    status: str
    event_ts_ms: int
    receipt_ts_ms: int
    receipt_mono_ns: int


@dataclass(frozen=True, slots=True)
class WsUserFundingEvent:
    coin: str
    usdc: float
    szi: float
    funding_rate: float
    event_ts_ms: int
    receipt_ts_ms: int
    receipt_mono_ns: int


@dataclass(frozen=True, slots=True)
class WsLiquidationEvent:
    lid: int
    liquidator: str
    liquidated_user: str
    liquidated_ntl_pos: float
    liquidated_account_value: float
    receipt_ts_ms: int
    receipt_mono_ns: int


@dataclass(frozen=True, slots=True)
class ParsedWsEnvelope:
    channel: str
    events: tuple[Any, ...]
    receipt_ts_ms: int
    receipt_mono_ns: int
    raw_error: Optional[str] = None


@dataclass(frozen=True, slots=True)
class WsCoinSnapshot:
    coin: str
    l2_book: Optional[WsL2BookEvent]
    bbo: Optional[WsBboEvent]
    asset_ctx: Optional[WsAssetCtxEvent]
    mid_px: Optional[float]
    mid_receipt_mono_ns: Optional[int]
    latest_candle: Optional[WsCandleEvent]
    last_trade: Optional[WsTradeEvent]
    stale_invalidated: bool


def _to_float(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num):
        return default
    return num


def _parse_l2_levels(levels_raw: Sequence[Mapping[str, Any]]) -> tuple[WsL2Level, ...]:
    if not isinstance(levels_raw, (list, tuple)):
        raise TypeError(f"Expected sequence of L2 levels, got {type(levels_raw).__name__}")
    out: list[WsL2Level] = []
    for lvl in levels_raw:
        if not isinstance(lvl, Mapping):
            raise TypeError(f"Expected mapping for L2 level, got {type(lvl).__name__}")
        out.append(
            WsL2Level(
                px=_to_float(lvl.get("px")),
                sz=_to_float(lvl.get("sz")),
                n=int(lvl.get("n", 0) or 0),
            )
        )
    return tuple(out)


class HyperliquidWsFeed:
    """Thread-safe pure-stdlib WS frame parser, dedup engine, and live state cache."""

    def __init__(self, trade_dedup_maxlen: int = 2048) -> None:
        self._lock = threading.RLock()
        self._trade_dedup_maxlen = max(64, int(trade_dedup_maxlen))
        self._seen_tids_q: dict[str, deque[int]] = {}
        self._seen_tids_set: dict[str, set[int]] = {}
        self._last_trade_ts_ms: dict[str, int] = {}
        self._last_event_ts_ms: dict[str, int] = {}

        self._l2_books: dict[str, WsL2BookEvent] = {}
        self._bbos: dict[str, WsBboEvent] = {}
        self._asset_ctxs: dict[str, WsAssetCtxEvent] = {}
        self._candles: dict[tuple[str, str], WsCandleEvent] = {}
        self._last_trades: dict[str, WsTradeEvent] = {}
        self._mids: dict[str, float] = {}
        self._mid_mono_ns: dict[str, int] = {}

        self._tracked_coins: set[str] = set()
        self._invalidated_coins: set[str] = set()
        self._timestamp_regressions: dict[str, int] = {}
        self._clock_skews_ms: dict[str, int] = {}
        self._last_pong_mono_ns: Optional[int] = None
        self._connected: bool = False

    def mark_connected(self, coins: Sequence[str] = ()) -> None:
        with self._lock:
            self._connected = True
            for c in coins:
                self._tracked_coins.add(c)

    def invalidate_on_disconnect(self) -> None:
        """Invalidate live cache freshness timestamps when the WebSocket disconnects."""
        with self._lock:
            self._connected = False
            all_coins = (
                set(self._tracked_coins)
                | set(self._l2_books.keys())
                | set(self._bbos.keys())
                | set(self._asset_ctxs.keys())
                | set(self._mids.keys())
            )
            self._invalidated_coins.update(all_coins)
            self._l2_books.clear()
            self._bbos.clear()
            self._asset_ctxs.clear()
            self._mids.clear()
            self._mid_mono_ns.clear()
            self._clock_skews_ms.clear()
            self._last_pong_mono_ns = None

    def _record_skew(self, coin: str, event_ts_ms: int, receipt_ts_ms: int) -> None:
        skew = abs(int(receipt_ts_ms) - int(event_ts_ms))
        prev = self._clock_skews_ms.get(coin, 0)
        if skew > prev:
            self._clock_skews_ms[coin] = skew

    def _record_event_ts(self, key: str, event_ts_ms: int) -> None:
        prev = self._last_event_ts_ms.get(key)
        if prev is not None and event_ts_ms < prev:
            self._timestamp_regressions[key] = self._timestamp_regressions.get(key, 0) + 1
            return
        self._last_event_ts_ms[key] = event_ts_ms

    def _is_duplicate_trade(self, coin: str, tid: int) -> bool:
        tset = self._seen_tids_set.setdefault(coin, set())
        if tid in tset:
            return True
        tq = self._seen_tids_q.setdefault(coin, deque(maxlen=self._trade_dedup_maxlen))
        if len(tq) == self._trade_dedup_maxlen:
            evicted = tq.popleft()
            tset.discard(evicted)
        tq.append(tid)
        tset.add(tid)
        return False

    def process_raw_message(
        self,
        raw_msg: str | bytes,
        receipt_ts_ms: Optional[int] = None,
        receipt_mono_ns: Optional[int] = None,
    ) -> ParsedWsEnvelope:
        rx_ms = int(receipt_ts_ms) if receipt_ts_ms is not None else int(time.time_ns() // 1_000_000)
        rx_mono = int(receipt_mono_ns) if receipt_mono_ns is not None else int(time.monotonic_ns())

        try:
            text = (
                raw_msg.decode("utf-8", errors="replace")
                if isinstance(raw_msg, (bytes, bytearray))
                else str(raw_msg)
            )
            msg = json.loads(text)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            return ParsedWsEnvelope(
                channel="error",
                events=(),
                receipt_ts_ms=rx_ms,
                receipt_mono_ns=rx_mono,
                raw_error=f"MALFORMED_JSON: {type(exc).__name__}: {exc}",
            )

        if not isinstance(msg, Mapping):
            return ParsedWsEnvelope(
                channel="error",
                events=(),
                receipt_ts_ms=rx_ms,
                receipt_mono_ns=rx_mono,
                raw_error=f"INVALID_FRAME_TYPE: expected object, got {type(msg).__name__}",
            )

        channel = str(msg.get("channel", "unknown"))
        data = msg.get("data")

        if channel == "pong":
            with self._lock:
                self._last_pong_mono_ns = rx_mono
            return ParsedWsEnvelope(
                channel="pong", events=(), receipt_ts_ms=rx_ms, receipt_mono_ns=rx_mono
            )

        if channel == "subscriptionResponse":
            return ParsedWsEnvelope(
                channel="subscriptionResponse",
                events=(data,) if data is not None else (),
                receipt_ts_ms=rx_ms,
                receipt_mono_ns=rx_mono,
            )

        if channel == "error":
            return ParsedWsEnvelope(
                channel="error",
                events=(),
                receipt_ts_ms=rx_ms,
                receipt_mono_ns=rx_mono,
                raw_error=str(data),
            )

        try:
            return self._parse_channel_payload(channel, data, rx_ms, rx_mono)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
            return ParsedWsEnvelope(
                channel="error",
                events=(),
                receipt_ts_ms=rx_ms,
                receipt_mono_ns=rx_mono,
                raw_error=f"MALFORMED_{channel.upper()}: {type(exc).__name__}: {exc}",
            )

    def _parse_channel_payload(
        self,
        channel: str,
        data: Any,
        rx_ms: int,
        rx_mono: int,
    ) -> ParsedWsEnvelope:
        if channel == "l2Book" and isinstance(data, Mapping):
            coin = str(data["coin"])
            event_ts_ms = int(data["time"])
            levels = data.get("levels") or [[], []]
            if not isinstance(levels, (list, tuple)):
                raise TypeError("l2Book.levels must be a sequence")
            bids = _parse_l2_levels(levels[0] if len(levels) > 0 else [])
            asks = _parse_l2_levels(levels[1] if len(levels) > 1 else [])
            best_bid = bids[0].px if bids else 0.0
            best_ask = asks[0].px if asks else 0.0
            bid_depth = sum(l.px * l.sz for l in bids[:5])
            ask_depth = sum(l.px * l.sz for l in asks[:5])
            ev = WsL2BookEvent(
                coin=coin,
                bids=bids,
                asks=asks,
                best_bid=best_bid,
                best_ask=best_ask,
                bid_depth_usd=bid_depth,
                ask_depth_usd=ask_depth,
                event_ts_ms=event_ts_ms,
                receipt_ts_ms=rx_ms,
                receipt_mono_ns=rx_mono,
            )
            with self._lock:
                self._tracked_coins.add(coin)
                self._invalidated_coins.discard(coin)
                self._l2_books[coin] = ev
                self._record_skew(coin, event_ts_ms, rx_ms)
                self._record_event_ts(f"l2Book:{coin}", event_ts_ms)
            return ParsedWsEnvelope(
                channel=channel, events=(ev,), receipt_ts_ms=rx_ms, receipt_mono_ns=rx_mono
            )

        if channel == "trades" and isinstance(data, list):
            parsed_rows: list[WsTradeEvent] = []
            for row in data:
                if not isinstance(row, Mapping):
                    raise TypeError("trade item must be a mapping")
                parsed_rows.append(
                    WsTradeEvent(
                        coin=str(row["coin"]),
                        side=str(row["side"]),
                        px=_to_float(row["px"]),
                        sz=_to_float(row["sz"]),
                        tid=int(row["tid"]),
                        event_ts_ms=int(row["time"]),
                        receipt_ts_ms=rx_ms,
                        receipt_mono_ns=rx_mono,
                    )
                )
            events_out: list[WsTradeEvent] = []
            with self._lock:
                for ev in parsed_rows:
                    if self._is_duplicate_trade(ev.coin, ev.tid):
                        continue
                    self._tracked_coins.add(ev.coin)
                    self._invalidated_coins.discard(ev.coin)
                    self._last_trades[ev.coin] = ev
                    prev_trade_ts = self._last_trade_ts_ms.get(ev.coin)
                    if prev_trade_ts is not None and ev.event_ts_ms < prev_trade_ts:
                        self._timestamp_regressions[ev.coin] = (
                            self._timestamp_regressions.get(ev.coin, 0) + 1
                        )
                    else:
                        self._last_trade_ts_ms[ev.coin] = ev.event_ts_ms
                    events_out.append(ev)
            return ParsedWsEnvelope(
                channel=channel,
                events=tuple(events_out),
                receipt_ts_ms=rx_ms,
                receipt_mono_ns=rx_mono,
            )

        if channel == "candle" and isinstance(data, Mapping):
            coin = str(data["s"])
            interval = str(data["i"])
            open_ts = int(data["t"])
            close_ts = int(data["T"])
            bar_close_ts = close_ts + 1
            ev = WsCandleEvent(
                coin=coin,
                interval=interval,
                open_ts_ms=open_ts,
                close_ts_ms=close_ts,
                bar_close_ts_ms=bar_close_ts,
                open=_to_float(data["o"]),
                high=_to_float(data["h"]),
                low=_to_float(data["l"]),
                close=_to_float(data["c"]),
                volume=_to_float(data["v"]),
                num_trades=int(data.get("n", 0) or 0),
                is_closed=rx_ms >= bar_close_ts,
                event_ts_ms=bar_close_ts,
                receipt_ts_ms=rx_ms,
                receipt_mono_ns=rx_mono,
            )
            with self._lock:
                self._tracked_coins.add(coin)
                self._invalidated_coins.discard(coin)
                self._candles[(coin, interval)] = ev
            return ParsedWsEnvelope(
                channel=channel, events=(ev,), receipt_ts_ms=rx_ms, receipt_mono_ns=rx_mono
            )

        if channel in {"activeAssetCtx", "activeSpotAssetCtx"} and isinstance(data, Mapping):
            coin = str(data["coin"])
            ctx = data.get("ctx") or {}
            if not isinstance(ctx, Mapping):
                raise TypeError("activeAssetCtx.ctx must be a mapping")
            ev = WsAssetCtxEvent(
                coin=coin,
                funding_rate=_to_float(ctx.get("funding")),
                open_interest=_to_float(ctx.get("openInterest")),
                oracle_px=_to_float(ctx.get("oraclePx")),
                mark_px=_to_float(ctx.get("markPx")),
                mid_px=_to_float(ctx.get("midPx")),
                premium=_to_float(ctx.get("premium")),
                day_ntl_vlm=_to_float(ctx.get("dayNtlVlm")),
                event_ts_ms=rx_ms,
                receipt_ts_ms=rx_ms,
                receipt_mono_ns=rx_mono,
                has_exchange_ts=False,
            )
            with self._lock:
                self._tracked_coins.add(coin)
                self._invalidated_coins.discard(coin)
                self._asset_ctxs[coin] = ev
            return ParsedWsEnvelope(
                channel=channel, events=(ev,), receipt_ts_ms=rx_ms, receipt_mono_ns=rx_mono
            )

        if channel == "allMids" and isinstance(data, Mapping):
            raw_mids = data.get("mids") or {}
            if not isinstance(raw_mids, Mapping):
                raise TypeError("allMids.mids must be a mapping")
            filtered_mids: dict[str, float] = {}
            for k, v in raw_mids.items():
                ks = str(k)
                if ks.startswith("#") or ks.startswith("@"):
                    continue
                filtered_mids[ks] = _to_float(v)
            ev = WsAllMidsEvent(
                mids=filtered_mids, receipt_ts_ms=rx_ms, receipt_mono_ns=rx_mono
            )
            with self._lock:
                self._mids.update(filtered_mids)
                for coin in filtered_mids:
                    self._mid_mono_ns[coin] = rx_mono
            return ParsedWsEnvelope(
                channel=channel, events=(ev,), receipt_ts_ms=rx_ms, receipt_mono_ns=rx_mono
            )

        if channel == "bbo" and isinstance(data, Mapping):
            coin = str(data["coin"])
            event_ts_ms = int(data["time"])
            pair = data.get("bbo") or [None, None]
            if not isinstance(pair, (list, tuple)):
                raise TypeError("bbo.bbo must be a sequence")
            bid_obj = pair[0] if len(pair) > 0 else None
            ask_obj = pair[1] if len(pair) > 1 else None
            ev = WsBboEvent(
                coin=coin,
                best_bid=_to_float(bid_obj.get("px")) if isinstance(bid_obj, Mapping) else None,
                best_bid_sz=_to_float(bid_obj.get("sz")) if isinstance(bid_obj, Mapping) else 0.0,
                best_ask=_to_float(ask_obj.get("px")) if isinstance(ask_obj, Mapping) else None,
                best_ask_sz=_to_float(ask_obj.get("sz")) if isinstance(ask_obj, Mapping) else 0.0,
                event_ts_ms=event_ts_ms,
                receipt_ts_ms=rx_ms,
                receipt_mono_ns=rx_mono,
            )
            with self._lock:
                self._tracked_coins.add(coin)
                self._invalidated_coins.discard(coin)
                self._bbos[coin] = ev
                self._record_skew(coin, event_ts_ms, rx_ms)
                self._record_event_ts(f"bbo:{coin}", event_ts_ms)
            return ParsedWsEnvelope(
                channel=channel, events=(ev,), receipt_ts_ms=rx_ms, receipt_mono_ns=rx_mono
            )

        if channel == "userFills" and isinstance(data, Mapping):
            is_snap = bool(data.get("isSnapshot", False))
            fills = data.get("fills") or []
            if not isinstance(fills, list):
                raise TypeError("userFills.fills must be a list")
            ev_list = tuple(
                WsUserFillEvent(
                    coin=str(f["coin"]),
                    side=str(f["side"]),
                    px=_to_float(f["px"]),
                    sz=_to_float(f["sz"]),
                    oid=int(f["oid"]),
                    tid=int(f["tid"]),
                    fee=_to_float(f.get("fee")),
                    closed_pnl=_to_float(f.get("closedPnl")),
                    crossed=bool(f.get("crossed", False)),
                    is_snapshot=is_snap,
                    event_ts_ms=int(f["time"]),
                    receipt_ts_ms=rx_ms,
                    receipt_mono_ns=rx_mono,
                )
                for f in fills
            )
            return ParsedWsEnvelope(
                channel=channel, events=ev_list, receipt_ts_ms=rx_ms, receipt_mono_ns=rx_mono
            )

        if channel == "orderUpdates" and isinstance(data, list):
            ev_list = []
            for item in data:
                if not isinstance(item, Mapping):
                    raise TypeError("orderUpdates item must be a mapping")
                order = item.get("order") or {}
                if not isinstance(order, Mapping):
                    raise TypeError("orderUpdates.order must be a mapping")
                ev_list.append(
                    WsOrderUpdateEvent(
                        coin=str(order["coin"]),
                        side=str(order["side"]),
                        limit_px=_to_float(order.get("limitPx")),
                        sz=_to_float(order.get("sz")),
                        orig_sz=_to_float(order.get("origSz")),
                        oid=int(order["oid"]),
                        cloid=str(order["cloid"]) if order.get("cloid") else None,
                        status=str(item.get("status", "")),
                        event_ts_ms=int(item.get("statusTimestamp", order.get("timestamp", rx_ms))),
                        receipt_ts_ms=rx_ms,
                        receipt_mono_ns=rx_mono,
                    )
                )
            return ParsedWsEnvelope(
                channel=channel,
                events=tuple(ev_list),
                receipt_ts_ms=rx_ms,
                receipt_mono_ns=rx_mono,
            )

        if channel == "user" and isinstance(data, Mapping):
            events_out_u: list[Any] = []
            if "fills" in data and isinstance(data["fills"], list):
                for f in data["fills"]:
                    events_out_u.append(
                        WsUserFillEvent(
                            coin=str(f["coin"]),
                            side=str(f["side"]),
                            px=_to_float(f["px"]),
                            sz=_to_float(f["sz"]),
                            oid=int(f["oid"]),
                            tid=int(f["tid"]),
                            fee=_to_float(f.get("fee")),
                            closed_pnl=_to_float(f.get("closedPnl")),
                            crossed=bool(f.get("crossed", False)),
                            is_snapshot=False,
                            event_ts_ms=int(f["time"]),
                            receipt_ts_ms=rx_ms,
                            receipt_mono_ns=rx_mono,
                        )
                    )
            if "funding" in data and isinstance(data["funding"], Mapping):
                fn = data["funding"]
                events_out_u.append(
                    WsUserFundingEvent(
                        coin=str(fn["coin"]),
                        usdc=_to_float(fn.get("usdc")),
                        szi=_to_float(fn.get("szi")),
                        funding_rate=_to_float(fn.get("fundingRate")),
                        event_ts_ms=int(fn.get("time", rx_ms)),
                        receipt_ts_ms=rx_ms,
                        receipt_mono_ns=rx_mono,
                    )
                )
            if "liquidation" in data and isinstance(data["liquidation"], Mapping):
                lq = data["liquidation"]
                events_out_u.append(
                    WsLiquidationEvent(
                        lid=int(lq.get("lid", 0)),
                        liquidator=str(lq.get("liquidator", "")),
                        liquidated_user=str(lq.get("liquidated_user", "")),
                        liquidated_ntl_pos=_to_float(lq.get("liquidated_ntl_pos")),
                        liquidated_account_value=_to_float(lq.get("liquidated_account_value")),
                        receipt_ts_ms=rx_ms,
                        receipt_mono_ns=rx_mono,
                    )
                )
            return ParsedWsEnvelope(
                channel=channel,
                events=tuple(events_out_u),
                receipt_ts_ms=rx_ms,
                receipt_mono_ns=rx_mono,
            )

        return ParsedWsEnvelope(
            channel=channel,
            events=(),
            receipt_ts_ms=rx_ms,
            receipt_mono_ns=rx_mono,
        )

    def get_snapshot(self, coin: str) -> WsCoinSnapshot:
        with self._lock:
            latest_candle = None
            for (c_coin, _), c_ev in self._candles.items():
                if c_coin == coin:
                    if latest_candle is None or c_ev.receipt_mono_ns > latest_candle.receipt_mono_ns:
                        latest_candle = c_ev
            return WsCoinSnapshot(
                coin=coin,
                l2_book=self._l2_books.get(coin),
                bbo=self._bbos.get(coin),
                asset_ctx=self._asset_ctxs.get(coin),
                mid_px=self._mids.get(coin),
                mid_receipt_mono_ns=self._mid_mono_ns.get(coin),
                latest_candle=latest_candle,
                last_trade=self._last_trades.get(coin),
                stale_invalidated=(coin in self._invalidated_coins),
            )

    def get_all_snapshots(self) -> dict[str, WsCoinSnapshot]:
        with self._lock:
            coins = sorted(self._tracked_coins | self._invalidated_coins)
            return {c: self.get_snapshot(c) for c in coins}

    def get_diagnostics(self) -> dict[str, Any]:
        with self._lock:
            return {
                "connected": self._connected,
                "tracked_coins": sorted(self._tracked_coins),
                "invalidated_coins": sorted(self._invalidated_coins),
                "timestamp_regressions": dict(self._timestamp_regressions),
                "clock_skews_ms": dict(self._clock_skews_ms),
                "max_clock_skew_ms": max(self._clock_skews_ms.values(), default=0),
                "last_pong_mono_ns": self._last_pong_mono_ns,
            }


class AsyncHyperliquidWsClient:
    """Optional .venv websockets transport for HyperliquidWsFeed."""

    def __init__(
        self,
        ws_url: str = MAINNET_WS_URL,
        feed: Optional[HyperliquidWsFeed] = None,
        *,
        open_timeout_sec: float = 25.0,
        ping_interval_sec: float = 25.0,
        ping_timeout_sec: float = 10.0,
        recv_timeout_sec: float = 35.0,
        reconnect_min_sec: float = 1.0,
        reconnect_max_sec: float = 30.0,
    ) -> None:
        if not WEBSOCKETS_AVAILABLE or _websockets_mod is None:
            raise RuntimeError(
                "AsyncHyperliquidWsClient requires real 'websockets' package installed"
            )
        self.ws_url = ws_url
        self.feed = feed or HyperliquidWsFeed()
        self.open_timeout_sec = max(20.0, float(open_timeout_sec))
        self.ping_interval_sec = float(ping_interval_sec)
        self.ping_timeout_sec = max(0.05, float(ping_timeout_sec))
        self.recv_timeout_sec = float(recv_timeout_sec)
        self.reconnect_min_sec = float(reconnect_min_sec)
        self.reconnect_max_sec = float(reconnect_max_sec)
        self.last_run_end_mono_ns: Optional[int] = None

    async def run_for_duration(
        self,
        subscriptions: Sequence[dict[str, Any]],
        duration_sec: float,
        *,
        on_raw_message: Optional[Callable[[str, ParsedWsEnvelope], None]] = None,
    ) -> list[ParsedWsEnvelope]:
        if len(subscriptions) > MAX_SUBSCRIPTIONS:
            raise ValueError(f"Exceeded max WS subscriptions ({len(subscriptions)} > {MAX_SUBSCRIPTIONS})")

        sub_coins = [
            str(s.get("subscription", {}).get("coin", ""))
            for s in subscriptions
            if isinstance(s.get("subscription"), Mapping) and s.get("subscription", {}).get("coin")
        ]
        envelopes: list[ParsedWsEnvelope] = []
        deadline = time.monotonic() + max(0.5, float(duration_sec))
        attempt = 0
        self.last_run_end_mono_ns = None

        while time.monotonic() < deadline:
            session_start = time.monotonic()
            capture_done = False
            try:
                async with _websockets_mod.connect(
                    self.ws_url,
                    open_timeout=self.open_timeout_sec,
                    close_timeout=2.0,
                    compression=None,
                    ping_interval=None,
                    max_size=4 * 1024 * 1024,
                ) as ws:
                    self.feed.mark_connected(sub_coins)
                    for sub in subscriptions:
                        await ws.send(json.dumps(sub, separators=(",", ":")))

                    last_ping = time.monotonic()
                    last_ping_sent_ns: Optional[int] = None
                    ping_timeout_ns = int(self.ping_timeout_sec * 1_000_000_000)
                    while time.monotonic() < deadline:
                        now = time.monotonic()
                        now_ns = time.monotonic_ns()
                        if last_ping_sent_ns is not None:
                            last_pong = self.feed.get_diagnostics().get("last_pong_mono_ns")
                            if last_pong is not None and int(last_pong) >= last_ping_sent_ns:
                                last_ping_sent_ns = None
                            elif (now_ns - last_ping_sent_ns) > ping_timeout_ns:
                                raise TimeoutError("WS_PONG_TIMEOUT")

                        if now - last_ping >= self.ping_interval_sec:
                            await ws.send(json.dumps(PING_FRAME, separators=(",", ":")))
                            last_ping = now
                            if last_ping_sent_ns is None:
                                last_ping_sent_ns = time.monotonic_ns()

                        rem = max(
                            0.05,
                            min(
                                self.recv_timeout_sec,
                                self.ping_interval_sec,
                                self.ping_timeout_sec,
                                deadline - now,
                            ),
                        )
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=rem)
                        except asyncio.TimeoutError:
                            if time.monotonic() >= deadline:
                                break
                            now_to_ns = time.monotonic_ns()
                            if last_ping_sent_ns is not None:
                                last_pong = self.feed.get_diagnostics().get("last_pong_mono_ns")
                                if last_pong is not None and int(last_pong) >= last_ping_sent_ns:
                                    last_ping_sent_ns = None
                                elif (now_to_ns - last_ping_sent_ns) > ping_timeout_ns:
                                    raise TimeoutError("WS_PONG_TIMEOUT")
                            if time.monotonic() - last_ping >= self.ping_interval_sec:
                                await ws.send(json.dumps(PING_FRAME, separators=(",", ":")))
                                last_ping = time.monotonic()
                                if last_ping_sent_ns is None:
                                    last_ping_sent_ns = time.monotonic_ns()
                            continue

                        raw_str = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
                        env = self.feed.process_raw_message(raw_str)
                        envelopes.append(env)
                        if on_raw_message is not None:
                            on_raw_message(raw_str, env)

                    self.last_run_end_mono_ns = time.monotonic_ns()
                    capture_done = True
                    if time.monotonic() - session_start > 20.0:
                        attempt = 0
                    break
            except Exception:
                if capture_done:
                    break
                self.feed.invalidate_on_disconnect()
                if time.monotonic() >= deadline:
                    self.last_run_end_mono_ns = time.monotonic_ns()
                    break
                if time.monotonic() - session_start > 20.0:
                    attempt = 0
                delay = min(
                    self.reconnect_max_sec,
                    self.reconnect_min_sec * (1.8**attempt),
                ) + random.uniform(0.05, 0.45)
                attempt += 1
                await asyncio.sleep(min(delay, max(0.05, deadline - time.monotonic())))

        return envelopes
