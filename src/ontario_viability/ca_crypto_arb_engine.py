"""Read-only Canadian Crypto Arbitrage & Latency-Decay Viability Engine.

Covers the full active spot universe across CIRO-regulated Canadian venues:
  1. NDAX (`https://api.ndax.io/AP/...` + `wss://api.ndax.io/WSGateway`) — all ~77 `/CAD` pairs.
  2. Kraken Canada (`https://api.kraken.com/0/...` + `wss://ws.kraken.com/v2`) — all `/CAD` pairs
     plus all `/USD` and `/USDC` pairs overlapping active NDAX `/CAD` base assets.

Strictly 100% read-only market data & paper-fill simulation (zero order placement, zero withdrawals).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import inspect
import json
import math
import os
import random
import ssl
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, Sequence

from src.ontario_viability.models import ArbSignalRecord, BookRollup5m, VenueHealthSnapshot
from src.ontario_viability.telemetry_store import OntarioTelemetryStore

try:
    import orjson as _orjson  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - clean stdlib fallback
    _orjson = None

try:
    import aiohttp as _aiohttp  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - clean stdlib fallback
    _aiohttp = None

try:
    import websockets as _websockets  # type: ignore[import-not-found]
except Exception:  # pragma: no cover - clean stdlib fallback
    _websockets = None


USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DominusOntarioViability/1.0"

ENGINE_NAME = "CA_CRYPTO"
VENUE_KRAKEN = "KRAKEN_CA"
VENUE_NDAX = "NDAX"

STRATEGY_DIRECT_CAD = "CRYPTO_DIRECT_CAD"
STRATEGY_SYNTH_FX_CAD = "CRYPTO_SYNTH_FX_CAD"
STRATEGY_TRIANGULAR_CAD = "CRYPTO_TRIANGULAR_CAD"

CLIP_SIZES_CAD: tuple[float, ...] = (100.0, 500.0, 2000.0)
MAX_BOOK_LEVELS: int = 10
INTERNAL_MAP_CAP: int = 24
SIGNAL_PERSIST_FLOOR_BPS: float = -5.0
ROLLUP_BUCKET_MS: int = 300_000  # 5 minutes

NDAX_REST_BASE = "https://api.ndax.io/AP"
NDAX_WS_URL = "wss://api.ndax.io/WSGateway"
KRAKEN_REST_BASE = "https://api.kraken.com"
KRAKEN_WS_V2_URL = "wss://ws.kraken.com/v2"

NDAX_DEFAULT_MAKER_BPS: float = 20.0
NDAX_DEFAULT_TAKER_BPS: float = 20.0
KRAKEN_DEFAULT_MAKER_BPS: float = 25.0
KRAKEN_DEFAULT_TAKER_BPS: float = 40.0
KRAKEN_FX_STABLE_MAKER_BPS: float = 20.0
KRAKEN_FX_STABLE_TAKER_BPS: float = 20.0

FX_AND_STABLE_ASSETS: frozenset[str] = frozenset(
    {"CAD", "USD", "EUR", "GBP", "JPY", "AUD", "CHF", "USDC", "USDT", "DAI", "PYUSD", "USDG", "USDS"}
)

SYMBOL_ALIAS_MAP: dict[str, str] = {
    "XBT": "BTC",
    "XXBT": "BTC",
    "XDG": "DOGE",
    "XXDG": "DOGE",
    "XETH": "ETH",
    "XXRP": "XRP",
    "XLTC": "LTC",
    "XXLM": "XLM",
    "XZEC": "ZEC",
    "XXMR": "XMR",
    "XETC": "ETC",
    "XREP": "REP",
    "ZCAD": "CAD",
    "ZUSD": "USD",
    "ZEUR": "EUR",
    "ZGBP": "GBP",
    "ZJPY": "JPY",
    "ZAUD": "AUD",
}


def _json_loads(payload: str | bytes) -> Any:
    if _orjson is not None:
        return _orjson.loads(payload)
    if isinstance(payload, bytes):
        return json.loads(payload.decode("utf-8", errors="replace"))
    return json.loads(payload)


def _json_dumps(obj: Any) -> str:
    if _orjson is not None:
        return _orjson.dumps(obj).decode("utf-8")
    return json.dumps(obj, separators=(",", ":"), sort_keys=False)


def _now_ms() -> int:
    return int(time.time() * 1000)


def _norm_price_key(price: float) -> float:
    return round(float(price), 12)


def normalize_asset_symbol(raw_symbol: str) -> str:
    """Normalizes Kraken/NDAX asset symbols (e.g., XBT -> BTC, XDG -> DOGE, ZCAD -> CAD)."""
    cleaned = str(raw_symbol or "").strip().upper()
    return SYMBOL_ALIAS_MAP.get(cleaned, cleaned)


def parse_pair_symbols(instrument_id: str) -> tuple[str, str]:
    """Splits a pair identifier (`BTC/CAD`, `XBT/CAD`, `BTCCAD`, `SOLUSDC`) into `(base, quote)`."""
    raw = str(instrument_id or "").strip().upper()
    if "/" in raw:
        b_raw, q_raw = raw.split("/", 1)
        return normalize_asset_symbol(b_raw), normalize_asset_symbol(q_raw)
    if "-" in raw:
        b_raw, q_raw = raw.split("-", 1)
        return normalize_asset_symbol(b_raw), normalize_asset_symbol(q_raw)
    for quote_suffix in ("USDC", "USDT", "CAD", "USD", "EUR"):
        if raw.endswith(quote_suffix) and len(raw) > len(quote_suffix):
            b_raw = raw[: -len(quote_suffix)]
            return normalize_asset_symbol(b_raw), quote_suffix
    return normalize_asset_symbol(raw), "CAD"


def default_kraken_fees_bps(base: str, quote: str) -> tuple[float, float]:
    """Returns default Kraken `(maker_bps, taker_bps)` for `(base, quote)`."""
    if normalize_asset_symbol(base) in FX_AND_STABLE_ASSETS and normalize_asset_symbol(quote) in FX_AND_STABLE_ASSETS:
        return KRAKEN_FX_STABLE_MAKER_BPS, KRAKEN_FX_STABLE_TAKER_BPS
    return KRAKEN_DEFAULT_MAKER_BPS, KRAKEN_DEFAULT_TAKER_BPS


def walk_asks_for_quote(
    asks: Sequence[tuple[float, float]],
    quote_notional: float,
) -> tuple[float, float] | None:
    """Walks ascending ask levels `(price, qty)` to spend `quote_notional` in quote currency.

    Returns `(base_qty_acquired, ask_vwap)` or `None` if total ask liquidity is insufficient.
    """
    target = float(quote_notional)
    if target <= 0.0:
        return None
    rem_quote = target
    base_acc = 0.0
    for price, qty in asks:
        if price <= 0.0 or qty <= 0.0:
            continue
        lvl_quote = price * qty
        if lvl_quote >= rem_quote - 1e-12:
            take_base = rem_quote / price
            base_acc += take_base
            rem_quote = 0.0
            break
        base_acc += qty
        rem_quote -= lvl_quote
    if rem_quote > 1e-6 or base_acc <= 0.0:
        return None
    return base_acc, target / base_acc


def walk_asks_for_base(
    asks: Sequence[tuple[float, float]],
    base_qty: float,
) -> tuple[float, float] | None:
    """Walks ascending ask levels `(price, qty)` to buy `base_qty` base units.

    Returns `(quote_cost, ask_vwap)` or `None` if total ask base liquidity is insufficient.
    """
    target = float(base_qty)
    if target <= 0.0:
        return None
    rem_base = target
    quote_acc = 0.0
    for price, qty in asks:
        if price <= 0.0 or qty <= 0.0:
            continue
        if qty >= rem_base - 1e-12:
            quote_acc += rem_base * price
            rem_base = 0.0
            break
        quote_acc += qty * price
        rem_base -= qty
    if rem_base > 1e-9:
        return None
    return quote_acc, quote_acc / target


def walk_bids_for_base(
    bids: Sequence[tuple[float, float]],
    base_qty: float,
) -> tuple[float, float] | None:
    """Walks descending bid levels `(price, qty)` to sell `base_qty` base units.

    Returns `(quote_proceeds, bid_vwap)` or `None` if total bid base liquidity is insufficient.
    """
    target = float(base_qty)
    if target <= 0.0:
        return None
    rem_base = target
    quote_acc = 0.0
    for price, qty in bids:
        if price <= 0.0 or qty <= 0.0:
            continue
        if qty >= rem_base - 1e-12:
            quote_acc += rem_base * price
            rem_base = 0.0
            break
        quote_acc += qty * price
        rem_base -= qty
    if rem_base > 1e-9:
        return None
    return quote_acc, quote_acc / target


def total_ask_quote_depth(asks: Sequence[tuple[float, float]]) -> float:
    return sum(p * q for p, q in asks if p > 0.0 and q > 0.0)


def total_bid_quote_depth(bids: Sequence[tuple[float, float]]) -> float:
    return sum(p * q for p, q in bids if p > 0.0 and q > 0.0)


@dataclass
class InstrumentSpec:
    """Normalized spot instrument metadata for NDAX or Kraken Canada."""

    venue: str
    instrument_id: str  # Canonical normalized ID, e.g. "BTC/CAD", "SOL/USD"
    base: str
    quote: str
    raw_symbol: str
    ws_symbol: str
    maker_fee_bps: float
    taker_fee_bps: float
    ndax_instrument_id: int = 0
    price_increment: float = 0.0


@dataclass
class OrderBookL2:
    """Bounded in-memory top-10 L2 orderbook with 2.0s top-of-book ring buffer."""

    venue: str
    instrument_id: str
    base: str
    quote: str
    maker_fee_bps: float
    taker_fee_bps: float
    bids: list[tuple[float, float]] = field(default_factory=list)
    asks: list[tuple[float, float]] = field(default_factory=list)
    exchange_ts_ms: int = 0
    local_rx_ts_ms: int = 0
    update_count: int = 0
    _bids_map: dict[float, float] = field(default_factory=dict, repr=False)
    _asks_map: dict[float, float] = field(default_factory=dict, repr=False)
    # Ring buffer of `(rx_ts_ms, best_bid, best_ask)` over ~2.5s for quote-decay estimation
    top_history: deque[tuple[int, float, float]] = field(
        default_factory=lambda: deque(maxlen=32), repr=False
    )

    @property
    def is_hydrated(self) -> bool:
        return bool(self.bids and self.asks and self.bids[0][0] > 0.0 and self.asks[0][0] > 0.0)

    @property
    def mid_price(self) -> float:
        if not self.is_hydrated:
            return 0.0
        return 0.5 * (self.bids[0][0] + self.asks[0][0])

    @property
    def spread_bps(self) -> float:
        mid = self.mid_price
        if mid <= 0.0:
            return 0.0
        return max(0.0, ((self.asks[0][0] - self.bids[0][0]) / mid) * 10_000.0)

    def rebuild_sorted_levels(self, rx_ts_ms: int, exchange_ts_ms: int = 0, truncate_maps_to_depth: bool = False) -> None:
        sorted_bids = sorted(
            ((p, q) for p, q in self._bids_map.items() if p > 0.0 and q > 0.0),
            key=lambda x: x[0],
            reverse=True,
        )
        sorted_asks = sorted(
            ((p, q) for p, q in self._asks_map.items() if p > 0.0 and q > 0.0),
            key=lambda x: x[0],
        )
        self.bids = sorted_bids[:MAX_BOOK_LEVELS]
        self.asks = sorted_asks[:MAX_BOOK_LEVELS]

        map_limit = MAX_BOOK_LEVELS if truncate_maps_to_depth else INTERNAL_MAP_CAP
        if len(sorted_bids) > map_limit:
            self._bids_map = dict(sorted_bids[:map_limit])
        if len(sorted_asks) > map_limit:
            self._asks_map = dict(sorted_asks[:map_limit])

        self.local_rx_ts_ms = rx_ts_ms
        self.exchange_ts_ms = exchange_ts_ms if exchange_ts_ms > 0 else rx_ts_ms
        self.update_count += 1

        if self.bids and self.asks:
            bb = self.bids[0][0]
            ba = self.asks[0][0]
            if bb > 0.0 and ba > 0.0:
                while self.top_history and (rx_ts_ms - self.top_history[0][0]) > 2500:
                    self.top_history.popleft()
                self.top_history.append((rx_ts_ms, bb, ba))

    def observed_adverse_drift_bps_per_sec(self) -> float:
        """Estimates short-horizon quote velocity (bps/sec) from the 2.0s top-of-book ring buffer."""
        if len(self.top_history) < 2:
            return 0.0
        t0, b0, a0 = self.top_history[0]
        t1, b1, a1 = self.top_history[-1]
        dt_ms = max(25, t1 - t0)
        mid0 = 0.5 * (b0 + a0)
        if mid0 <= 0.0:
            return 0.0
        path_move = 0.0
        prev_m = mid0
        for _, bi, ai in list(self.top_history)[1:]:
            mi = 0.5 * (bi + ai)
            path_move += abs(mi - prev_m)
            prev_m = mi
        vel_bps_per_s = ((path_move / mid0) * 10_000.0) / (dt_ms / 1000.0)
        return min(250.0, max(0.0, vel_bps_per_s))

    def top5_snapshot_dict(self) -> dict[str, Any]:
        return {
            "venue": self.venue,
            "pair": self.instrument_id,
            "bids": [[round(p, 10), round(q, 8)] for p, q in self.bids[:5]],
            "asks": [[round(p, 10), round(q, 8)] for p, q in self.asks[:5]],
            "rx_ms": self.local_rx_ts_ms,
            "ex_ms": self.exchange_ts_ms,
        }


@dataclass
class _RollupAccumulator:
    """In-memory 5-minute rollup accumulator per `(bucket_start_ms, venue, instrument_id)`."""

    bucket_start_ms: int
    venue: str
    instrument_id: str
    currency: str
    sample_count: int = 0
    sum_spread_bps: float = 0.0
    min_spread_bps: float = float("inf")
    sum_top_bid_notional: float = 0.0
    sum_top_ask_notional: float = 0.0
    maker_fee_bps: float = 0.0
    taker_fee_bps: float = 0.0
    last_update_ms: int = 0

    def add_sample(self, book: OrderBookL2, ts_ms: int) -> None:
        if not book.is_hydrated:
            return
        sp = book.spread_bps
        top_bid_notional = book.bids[0][0] * book.bids[0][1]
        top_ask_notional = book.asks[0][0] * book.asks[0][1]
        self.sample_count += 1
        self.sum_spread_bps += sp
        if sp < self.min_spread_bps:
            self.min_spread_bps = sp
        self.sum_top_bid_notional += top_bid_notional
        self.sum_top_ask_notional += top_ask_notional
        self.maker_fee_bps = book.maker_fee_bps
        self.taker_fee_bps = book.taker_fee_bps
        self.last_update_ms = ts_ms

    def to_model(self) -> BookRollup5m:
        n = max(1, self.sample_count)
        min_sp = 0.0 if math.isinf(self.min_spread_bps) else self.min_spread_bps
        return BookRollup5m(
            bucket_start_ms=self.bucket_start_ms,
            venue=self.venue,
            instrument_id=self.instrument_id,
            currency=self.currency,
            sample_count=self.sample_count,
            avg_spread_bps=round(self.sum_spread_bps / n, 4),
            min_spread_bps=round(min_sp, 4),
            avg_top_bid_notional=round(self.sum_top_bid_notional / n, 2),
            avg_top_ask_notional=round(self.sum_top_ask_notional / n, 2),
            maker_fee_bps=self.maker_fee_bps,
            taker_fee_bps=self.taker_fee_bps,
            last_update_ms=self.last_update_ms,
        )


class _StdlibAsyncWSClient:
    """Compact RFC-6455 asyncio+ssl WebSocket client fallback when `websockets` is unavailable."""

    def __init__(self, url: str, headers: dict[str, str]) -> None:
        self._url = url
        self._headers = headers
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None

    async def __aenter__(self) -> _StdlibAsyncWSClient:
        parsed = urllib.parse.urlparse(self._url)
        host = parsed.hostname or ""
        use_tls = parsed.scheme.lower() == "wss"
        port = parsed.port or (443 if use_tls else 80)
        path = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
        ssl_ctx = ssl.create_default_context() if use_tls else None
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=ssl_ctx, server_hostname=host if use_tls else None),
            timeout=10.0,
        )
        ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
        hdr_lines = [
            f"GET {path} HTTP/1.1",
            f"Host: {host}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {ws_key}",
            "Sec-WebSocket-Version: 13",
        ]
        for hk, hv in self._headers.items():
            hdr_lines.append(f"{hk}: {hv}")
        handshake = "\r\n".join(hdr_lines) + "\r\n\r\n"
        self._writer.write(handshake.encode("ascii"))
        await self._writer.drain()
        resp = await asyncio.wait_for(self._reader.readuntil(b"\r\n\r\n"), timeout=10.0)
        status_line = resp.splitlines()[0].decode("latin1", errors="replace")
        if "101" not in status_line:
            await self.close()
            raise RuntimeError(f"WebSocket handshake failed ({self._url}): {status_line}")
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()

    async def send(self, text: str) -> None:
        if self._writer is None:
            raise ConnectionError("WebSocket closed")
        data = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        length = len(data)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
        self._writer.write(bytes(header) + masked)
        await self._writer.drain()

    async def recv(self) -> str:
        if self._reader is None or self._writer is None:
            raise ConnectionError("WebSocket closed")
        fragments: list[bytes] = []
        while True:
            b1, b2 = await self._reader.readexactly(2)
            fin = bool(b1 & 0x80)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F
            if length == 126:
                (length,) = struct.unpack("!H", await self._reader.readexactly(2))
            elif length == 127:
                (length,) = struct.unpack("!Q", await self._reader.readexactly(8))
            mask_key = await self._reader.readexactly(4) if masked else b""
            payload = await self._reader.readexactly(length)
            if masked:
                payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
            if opcode == 0x9:  # Ping -> Pong
                pong_mask = os.urandom(4)
                pong_hdr = bytearray([0x8A, 0x80 | min(125, len(payload))])
                pong_pl = payload[:125]
                pong_hdr.extend(pong_mask)
                self._writer.write(bytes(pong_hdr) + bytes(b ^ pong_mask[i & 3] for i, b in enumerate(pong_pl)))
                await self._writer.drain()
                continue
            if opcode == 0xA:  # Pong
                continue
            if opcode == 0x8:  # Close
                raise ConnectionError("WebSocket closed by remote peer")
            if opcode in (0x0, 0x1, 0x2):
                fragments.append(payload)
                if fin:
                    return b"".join(fragments).decode("utf-8", errors="replace")

    async def close(self) -> None:
        if self._writer is not None:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:
                pass
            self._writer = None
            self._reader = None


def _open_websocket(url: str) -> Any:
    headers = {"User-Agent": USER_AGENT}
    if _websockets is not None:
        sig = inspect.signature(_websockets.connect)
        kwargs: dict[str, Any] = {
            "ping_interval": 20,
            "ping_timeout": 20,
            "max_size": 4_194_304,
            "open_timeout": 10,
            "close_timeout": 3,
        }
        if "additional_headers" in sig.parameters:
            kwargs["additional_headers"] = headers
        elif "extra_headers" in sig.parameters:
            kwargs["extra_headers"] = headers
        return _websockets.connect(url, **kwargs)
    return _StdlibAsyncWSClient(url, headers=headers)


class CanadianCryptoArbEngine:
    """Full-universe read-only Canadian spot crypto arbitrage & latency-decay simulator."""

    def __init__(
        self,
        store: OntarioTelemetryStore,
        env_cfg: dict[str, str] | None = None,
    ) -> None:
        self.store = store
        self.env_cfg: dict[str, str] = dict(env_cfg or {})

        # Discovered instrument registries
        self._ndax_specs: dict[str, InstrumentSpec] = {}  # instrument_id ("BTC/CAD") -> spec
        self._ndax_id_to_pair: dict[int, str] = {}  # NDAX InstrumentId -> "BTC/CAD"
        self._ndax_by_base: dict[str, InstrumentSpec] = {}  # base ("BTC") -> NDAX spec

        self._kraken_specs: dict[str, InstrumentSpec] = {}  # instrument_id ("BTC/CAD" | "SOL/USD") -> spec
        self._kraken_ws_to_pair: dict[str, str] = {}  # WS v2 symbol -> canonical instrument_id
        self._kraken_rest_to_pair: dict[str, str] = {}  # Kraken REST key/altname -> canonical instrument_id
        self._kraken_cad_by_base: dict[str, InstrumentSpec] = {}  # base -> Kraken BASE/CAD spec
        self._kraken_fx_by_base_quote: dict[tuple[str, str], InstrumentSpec] = {}  # (base, "USD"|"USDC") -> spec

        # Bounded L2 books keyed by `(venue, instrument_id)`
        self._books: dict[tuple[str, str], OrderBookL2] = {}

        # Rollup accumulators keyed by `(venue, instrument_id)` for active 5m bucket + pending completed buckets
        self._active_rollups: dict[tuple[str, str], _RollupAccumulator] = {}
        self._completed_rollups: list[BookRollup5m] = []

        # Throttling & live telemetry counters
        self._last_base_eval_ms: dict[str, int] = {}
        self._last_fx_global_eval_ms: int = 0
        self._eval_throttle_ms: int = 250
        self._fx_global_throttle_ms: int = 500

        self._kraken_ws_connected: bool = False
        self._ndax_ws_connected: bool = False
        self._kraken_authenticated: bool = False
        self._ndax_authenticated: bool = bool(
            self.env_cfg.get("NDAX_READONLY_API_KEY") and self.env_cfg.get("NDAX_READONLY_HMAC")
        )
        self._kraken_fee_mode: str = "PUBLIC_DEFAULT"
        self._ndax_fee_mode: str = "PUBLIC_DEFAULT_20BPS"

        self._kraken_frames_rx: int = 0
        self._ndax_frames_rx: int = 0
        self._kraken_signals_emitted: int = 0
        self._ndax_signals_emitted: int = 0
        self._kraken_last_error: str = ""
        self._ndax_last_error: str = ""
        self._kraken_http_latency_ms: float = 0.0
        self._ndax_http_latency_ms: float = 0.0
        self._mode: str = "IDLE"

        # Recent best spreads/edges snapshot for dashboard RAM inspection
        self._latest_best_edges: dict[tuple[str, str, float], ArbSignalRecord] = {}
        self._deferred_tasks: set[asyncio.Task[None]] = set()
        self._max_deferred_inflight: int = 64

        self._http_session: Any = None

    # ------------------------------------------------------------------
    # HTTP Client Helpers (aiohttp primary, stdlib urllib fallback)
    # ------------------------------------------------------------------
    async def _ensure_http_session(self) -> Any:
        if _aiohttp is None:
            return None
        if self._http_session is None or self._http_session.closed:
            timeout = _aiohttp.ClientTimeout(total=12.0, connect=6.0)
            connector = _aiohttp.TCPConnector(limit=24, ttl_dns_cache=300)
            self._http_session = _aiohttp.ClientSession(
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                timeout=timeout,
                connector=connector,
            )
        return self._http_session

    async def _close_http_session(self) -> None:
        if self._http_session is not None:
            try:
                await self._http_session.close()
            except Exception:
                pass
            self._http_session = None

    async def _http_get_json(self, url: str, extra_headers: dict[str, str] | None = None) -> tuple[Any, float]:
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if extra_headers:
            headers.update(extra_headers)
        t0 = time.perf_counter()
        session = await self._ensure_http_session()
        if session is not None:
            async with session.get(url, headers=headers) as resp:
                if resp.status >= 400:
                    body_preview = (await resp.text())[:200]
                    raise RuntimeError(f"HTTP {resp.status} for {url}: {body_preview}")
                raw = await resp.read()
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                return _json_loads(raw), elapsed_ms

        def _sync_get() -> bytes:
            req = urllib.request.Request(url, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=12.0) as resp:
                return resp.read()

        raw_bytes = await asyncio.to_thread(_sync_get)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return _json_loads(raw_bytes), elapsed_ms

    async def _http_post_form_json(
        self,
        url: str,
        form_body: str,
        headers: dict[str, str],
    ) -> tuple[Any, float]:
        merged_headers = {"User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"}
        merged_headers.update(headers)
        t0 = time.perf_counter()
        session = await self._ensure_http_session()
        if session is not None:
            async with session.post(url, data=form_body.encode("utf-8"), headers=merged_headers) as resp:
                if resp.status >= 400:
                    body_preview = (await resp.text())[:200]
                    raise RuntimeError(f"HTTP {resp.status} for {url}: {body_preview}")
                raw = await resp.read()
                return _json_loads(raw), (time.perf_counter() - t0) * 1000.0

        def _sync_post() -> bytes:
            req = urllib.request.Request(
                url,
                data=form_body.encode("utf-8"),
                headers=merged_headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=12.0) as resp:
                return resp.read()

        raw_bytes = await asyncio.to_thread(_sync_post)
        return _json_loads(raw_bytes), (time.perf_counter() - t0) * 1000.0

    # ------------------------------------------------------------------
    # Full-Universe Discovery & Optional Read-Only Account Fee Lookup
    # ------------------------------------------------------------------
    async def discover_universe(self) -> dict[str, int]:
        """Discovers all active NDAX `/CAD` spot pairs and Kraken `/CAD` + overlapping `/USD`/`/USDC` pairs."""
        ndax_task = asyncio.create_task(self._discover_ndax_instruments())
        kraken_raw_task = asyncio.create_task(self._fetch_kraken_asset_pairs_raw())
        ndax_count, kraken_raw = await asyncio.gather(ndax_task, kraken_raw_task)
        kraken_cad_count, kraken_synth_count = self._register_kraken_asset_pairs(kraken_raw)

        # Optional read-only Kraken TradeVolume lookup if readonly credentials are configured
        await self._maybe_apply_kraken_readonly_fee_tier()

        return {
            "ndax_cad_pairs": ndax_count,
            "kraken_cad_pairs": kraken_cad_count,
            "kraken_synth_pairs": kraken_synth_count,
            "direct_overlaps": len(self.direct_overlap_bases()),
            "synthetic_overlaps": len(self.synthetic_overlap_bases()),
        }

    async def _discover_ndax_instruments(self) -> int:
        url = f"{NDAX_REST_BASE}/GetInstruments?OMSId=1"
        payload, latency_ms = await self._http_get_json(url)
        self._ndax_http_latency_ms = latency_ms
        if not isinstance(payload, list):
            raise RuntimeError(f"Unexpected NDAX GetInstruments payload type: {type(payload).__name__}")

        best_by_base: dict[str, tuple[tuple[int, int], InstrumentSpec]] = {}
        for item in payload:
            if not isinstance(item, dict):
                continue
            if bool(item.get("IsDisable", False)):
                continue
            if bool(item.get("AllowOnlyMarketMakerCounterParty", False)):
                continue
            status = str(item.get("SessionStatus") or "Running").strip()
            if status in ("Stopped", "Disabled", "Halted"):
                continue
            p2 = normalize_asset_symbol(str(item.get("Product2Symbol") or ""))
            if p2 != "CAD":
                continue
            raw_p1 = str(item.get("Product1Symbol") or "").strip().upper()
            if not raw_p1:
                continue
            base = normalize_asset_symbol(raw_p1)
            inst_id = int(item.get("InstrumentId") or 0)
            if inst_id <= 0:
                continue
            raw_sym = str(item.get("Symbol") or f"{raw_p1}CAD").strip().upper()
            sym_clean = raw_sym.replace("/", "").replace("-", "")
            # Prefer canonical current symbol matching Product1Symbol+CAD (filters legacy ERRCAD/MATICCAD/RNDRCAD)
            is_canonical_sym = int(sym_clean in (f"{raw_p1}CAD", f"{base}CAD"))
            rank = (is_canonical_sym, inst_id)

            pair_id = f"{base}/CAD"
            spec = InstrumentSpec(
                venue=VENUE_NDAX,
                instrument_id=pair_id,
                base=base,
                quote="CAD",
                raw_symbol=raw_sym,
                ws_symbol=str(inst_id),
                maker_fee_bps=NDAX_DEFAULT_MAKER_BPS,
                taker_fee_bps=NDAX_DEFAULT_TAKER_BPS,
                ndax_instrument_id=inst_id,
                price_increment=float(item.get("PriceIncrement") or 0.0),
            )
            prev = best_by_base.get(base)
            if prev is None or rank > prev[0]:
                best_by_base[base] = (rank, spec)

        self._ndax_specs.clear()
        self._ndax_id_to_pair.clear()
        self._ndax_by_base.clear()
        for base, (_, spec) in sorted(best_by_base.items()):
            self._ndax_specs[spec.instrument_id] = spec
            self._ndax_id_to_pair[spec.ndax_instrument_id] = spec.instrument_id
            self._ndax_by_base[base] = spec
            self._ensure_book(spec)

        return len(self._ndax_specs)

    async def _fetch_kraken_asset_pairs_raw(self) -> dict[str, Any]:
        url = f"{KRAKEN_REST_BASE}/0/public/AssetPairs"
        payload, latency_ms = await self._http_get_json(url)
        self._kraken_http_latency_ms = latency_ms
        errs = payload.get("error") if isinstance(payload, dict) else None
        if errs:
            raise RuntimeError(f"Kraken AssetPairs error: {errs}")
        res = payload.get("result") if isinstance(payload, dict) else None
        if not isinstance(res, dict):
            raise RuntimeError("Kraken AssetPairs missing result dict")
        return res

    def _register_kraken_asset_pairs(self, raw_pairs: dict[str, Any]) -> tuple[int, int]:
        ndax_bases = set(self._ndax_by_base.keys())
        # First pass: collect all online Kraken CAD bases so intra-Kraken triangular pairs also match
        kraken_cad_bases: set[str] = set()
        parsed_rows: list[tuple[str, dict[str, Any], str, str]] = []
        for pair_key, info in raw_pairs.items():
            if not isinstance(info, dict):
                continue
            if str(pair_key).endswith(".d"):
                continue
            status = str(info.get("status") or "online").lower()
            if status != "online":
                continue
            wsname = str(info.get("wsname") or "").strip()
            if "/" not in wsname:
                continue
            raw_b, raw_q = wsname.split("/", 1)
            base = normalize_asset_symbol(raw_b)
            quote = normalize_asset_symbol(raw_q)
            parsed_rows.append((str(pair_key), info, base, quote))
            if quote == "CAD":
                kraken_cad_bases.add(base)

        eligible_synth_bases = ndax_bases | kraken_cad_bases | {"USD", "USDC", "USDT"}

        self._kraken_specs.clear()
        self._kraken_ws_to_pair.clear()
        self._kraken_rest_to_pair.clear()
        self._kraken_cad_by_base.clear()
        self._kraken_fx_by_base_quote.clear()

        cad_count = 0
        synth_count = 0
        for pair_key, info, base, quote in parsed_rows:
            include = False
            if quote == "CAD":
                include = True
            elif quote in ("USD", "USDC") and base in eligible_synth_bases:
                include = True
            if not include:
                continue

            def_maker_bps, def_taker_bps = default_kraken_fees_bps(base, quote)
            taker_bps = self._extract_kraken_fee_bps(info.get("fees"), def_taker_bps)
            maker_bps = self._extract_kraken_fee_bps(info.get("fees_maker"), def_maker_bps)

            pair_id = f"{base}/{quote}"
            ws_v2_symbol = f"{base}/{quote}"
            spec = InstrumentSpec(
                venue=VENUE_KRAKEN,
                instrument_id=pair_id,
                base=base,
                quote=quote,
                raw_symbol=pair_key,
                ws_symbol=ws_v2_symbol,
                maker_fee_bps=maker_bps,
                taker_fee_bps=taker_bps,
                price_increment=float(info.get("tick_size") or 0.0),
            )
            self._kraken_specs[pair_id] = spec
            self._kraken_ws_to_pair[ws_v2_symbol] = pair_id
            # Also map legacy XBT/XDG wsname just in case
            legacy_ws = str(info.get("wsname") or "").strip().upper()
            if legacy_ws:
                self._kraken_ws_to_pair[legacy_ws] = pair_id
            self._kraken_rest_to_pair[pair_key.upper()] = pair_id
            altname = str(info.get("altname") or "").strip().upper()
            if altname:
                self._kraken_rest_to_pair[altname] = pair_id

            if quote == "CAD":
                self._kraken_cad_by_base[base] = spec
                cad_count += 1
            else:
                self._kraken_fx_by_base_quote[(base, quote)] = spec
                if base in ndax_bases:
                    synth_count += 1
            self._ensure_book(spec)

        return cad_count, synth_count

    @staticmethod
    def _extract_kraken_fee_bps(fee_tiers: Any, fallback_bps: float) -> float:
        if isinstance(fee_tiers, list) and fee_tiers:
            first = fee_tiers[0]
            if isinstance(first, (list, tuple)) and len(first) >= 2:
                try:
                    pct = float(first[1])
                    if pct >= 0.0:
                        return pct * 100.0
                except (TypeError, ValueError):
                    pass
        return fallback_bps

    async def _maybe_apply_kraken_readonly_fee_tier(self) -> None:
        api_key = (self.env_cfg.get("KRAKEN_CA_READONLY_KEY") or "").strip()
        api_hmac = (self.env_cfg.get("KRAKEN_CA_READONLY_HMAC") or "").strip()
        if not api_key or not api_hmac:
            self._kraken_authenticated = False
            self._kraken_fee_mode = "PUBLIC_DEFAULT"
            return

        uri_path = "/0/private/TradeVolume"
        url = f"{KRAKEN_REST_BASE}{uri_path}"
        sample_pairs = ",".join(spec.raw_symbol for spec in list(self._kraken_specs.values())[:25])
        nonce = str(_now_ms())
        params: dict[str, str] = {"nonce": nonce}
        if sample_pairs:
            params["pair"] = sample_pairs
        post_data = urllib.parse.urlencode(params)
        try:
            secret_bytes = base64.b64decode(api_hmac)
            sha256_digest = hashlib.sha256((nonce + post_data).encode("utf-8")).digest()
            mac = hmac.new(secret_bytes, uri_path.encode("ascii") + sha256_digest, hashlib.sha512)
            api_sign = base64.b64encode(mac.digest()).decode("ascii")
            resp, _ = await self._http_post_form_json(
                url,
                post_data,
                headers={"API-Key": api_key, "API-Sign": api_sign},
            )
            errs = resp.get("error") if isinstance(resp, dict) else None
            if errs:
                self._kraken_authenticated = False
                self._kraken_last_error = f"TradeVolume readonly error: {errs}"
                return
            result = resp.get("result") if isinstance(resp, dict) else {}
            fees_dict = result.get("fees") if isinstance(result, dict) else {}
            maker_dict = result.get("fees_maker") if isinstance(result, dict) else {}
            updated = 0
            if isinstance(fees_dict, dict):
                for raw_k, f_info in fees_dict.items():
                    pair_id = self._kraken_rest_to_pair.get(str(raw_k).upper())
                    if pair_id and isinstance(f_info, dict) and "fee" in f_info:
                        taker_bps = float(f_info["fee"]) * 100.0
                        spec = self._kraken_specs[pair_id]
                        spec.taker_fee_bps = taker_bps
                        bk = self._books.get((VENUE_KRAKEN, pair_id))
                        if bk is not None:
                            bk.taker_fee_bps = taker_bps
                        updated += 1
            if isinstance(maker_dict, dict):
                for raw_k, m_info in maker_dict.items():
                    pair_id = self._kraken_rest_to_pair.get(str(raw_k).upper())
                    if pair_id and isinstance(m_info, dict) and "fee" in m_info:
                        maker_bps = float(m_info["fee"]) * 100.0
                        spec = self._kraken_specs[pair_id]
                        spec.maker_fee_bps = maker_bps
                        bk = self._books.get((VENUE_KRAKEN, pair_id))
                        if bk is not None:
                            bk.maker_fee_bps = maker_bps
            self._kraken_authenticated = True
            self._kraken_fee_mode = f"AUTH_TRADE_VOLUME({updated})"
        except Exception as exc:
            self._kraken_authenticated = False
            self._kraken_last_error = f"Kraken readonly fee lookup failed: {exc}"

    # ------------------------------------------------------------------
    # Orderbook Management & Synthetic Injection Helpers
    # ------------------------------------------------------------------
    def _ensure_book(self, spec: InstrumentSpec) -> OrderBookL2:
        key = (spec.venue, spec.instrument_id)
        existing = self._books.get(key)
        if existing is not None:
            existing.maker_fee_bps = spec.maker_fee_bps
            existing.taker_fee_bps = spec.taker_fee_bps
            return existing
        bk = OrderBookL2(
            venue=spec.venue,
            instrument_id=spec.instrument_id,
            base=spec.base,
            quote=spec.quote,
            maker_fee_bps=spec.maker_fee_bps,
            taker_fee_bps=spec.taker_fee_bps,
        )
        self._books[key] = bk
        return bk

    def set_orderbook(
        self,
        venue: str,
        instrument_id: str,
        bids: Sequence[tuple[float, float]],
        asks: Sequence[tuple[float, float]],
        ts_ms: int | None = None,
        *,
        maker_fee_bps: float | None = None,
        taker_fee_bps: float | None = None,
        exchange_ts_ms: int | None = None,
        local_rx_ts_ms: int | None = None,
    ) -> OrderBookL2:
        """Sets or replaces a bounded top-10 L2 orderbook (used by REST hydration and unit tests)."""
        v_norm = VENUE_NDAX if str(venue).strip().upper() == "NDAX" else VENUE_KRAKEN
        base, quote = parse_pair_symbols(instrument_id)
        canonical_id = f"{base}/{quote}"

        if v_norm == VENUE_NDAX:
            m_bps = NDAX_DEFAULT_MAKER_BPS if maker_fee_bps is None else float(maker_fee_bps)
            t_bps = NDAX_DEFAULT_TAKER_BPS if taker_fee_bps is None else float(taker_fee_bps)
            spec = self._ndax_specs.get(canonical_id)
            if spec is None:
                next_id = max(self._ndax_id_to_pair.keys(), default=1000) + 1
                spec = InstrumentSpec(
                    venue=VENUE_NDAX,
                    instrument_id=canonical_id,
                    base=base,
                    quote=quote,
                    raw_symbol=f"{base}{quote}",
                    ws_symbol=str(next_id),
                    maker_fee_bps=m_bps,
                    taker_fee_bps=t_bps,
                    ndax_instrument_id=next_id,
                )
                self._ndax_specs[canonical_id] = spec
                self._ndax_id_to_pair[next_id] = canonical_id
                if quote == "CAD":
                    self._ndax_by_base[base] = spec
            else:
                if maker_fee_bps is not None:
                    spec.maker_fee_bps = m_bps
                if taker_fee_bps is not None:
                    spec.taker_fee_bps = t_bps
        else:
            def_m, def_t = default_kraken_fees_bps(base, quote)
            m_bps = def_m if maker_fee_bps is None else float(maker_fee_bps)
            t_bps = def_t if taker_fee_bps is None else float(taker_fee_bps)
            spec = self._kraken_specs.get(canonical_id)
            if spec is None:
                spec = InstrumentSpec(
                    venue=VENUE_KRAKEN,
                    instrument_id=canonical_id,
                    base=base,
                    quote=quote,
                    raw_symbol=f"{base}{quote}",
                    ws_symbol=canonical_id,
                    maker_fee_bps=m_bps,
                    taker_fee_bps=t_bps,
                )
                self._kraken_specs[canonical_id] = spec
                self._kraken_ws_to_pair[canonical_id] = canonical_id
                if quote == "CAD":
                    self._kraken_cad_by_base[base] = spec
                elif quote in ("USD", "USDC"):
                    self._kraken_fx_by_base_quote[(base, quote)] = spec
            else:
                if maker_fee_bps is not None:
                    spec.maker_fee_bps = m_bps
                if taker_fee_bps is not None:
                    spec.taker_fee_bps = t_bps

        book = self._ensure_book(spec)
        eff_rx = local_rx_ts_ms if local_rx_ts_ms is not None else ts_ms
        rx_ms = _now_ms() if eff_rx is None else int(eff_rx)
        ex_ms = rx_ms if exchange_ts_ms is None else int(exchange_ts_ms)
        book._bids_map = {_norm_price_key(float(p)): float(q) for p, q in bids if float(p) > 0.0 and float(q) > 0.0}
        book._asks_map = {_norm_price_key(float(p)): float(q) for p, q in asks if float(p) > 0.0 and float(q) > 0.0}
        book.rebuild_sorted_levels(rx_ts_ms=rx_ms, exchange_ts_ms=ex_ms, truncate_maps_to_depth=True)
        self._record_rollup_sample(book, rx_ms)
        return book

    upsert_orderbook = set_orderbook
    update_orderbook = set_orderbook
    inject_orderbook = set_orderbook

    def get_orderbook(self, venue: str, instrument_id: str) -> OrderBookL2 | None:
        v_norm = VENUE_NDAX if str(venue).strip().upper() == "NDAX" else VENUE_KRAKEN
        base, quote = parse_pair_symbols(instrument_id)
        return self._books.get((v_norm, f"{base}/{quote}"))

    # ------------------------------------------------------------------
    # NDAX & Kraken L2 Frame Parsers (REST + WebSocket)
    # ------------------------------------------------------------------
    def apply_ndax_l2_rows(
        self,
        rows: Sequence[Sequence[Any]],
        *,
        is_snapshot: bool,
        fallback_instrument_id: int = 0,
        rx_ts_ms: int | None = None,
    ) -> set[str]:
        """Applies NDAX 10-column Level2 rows; returns set of updated base symbols.

        NDAX 10-column schema:
          `[MDUpdateId, Accounts, ActionDateTime, ActionType, LastTradePrice,
            Orders, Price, ProductPairCode, Quantity, Side]`
        where `ActionType`: 0=New, 1=Update, 2=Delete; `Side`: 0=Buy/Bid, 1=Sell/Ask.
        """
        now_ms = _now_ms() if rx_ts_ms is None else int(rx_ts_ms)
        touched_pairs: set[str] = set()
        touched_bases: set[str] = set()

        if is_snapshot and fallback_instrument_id > 0:
            pair_id = self._ndax_id_to_pair.get(fallback_instrument_id)
            if pair_id:
                bk = self._books.get((VENUE_NDAX, pair_id))
                if bk is not None:
                    bk._bids_map.clear()
                    bk._asks_map.clear()

        cleared_for_snapshot: set[str] = set()
        latest_ex_ts: dict[str, int] = {}

        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) < 10:
                continue
            inst_code = int(row[7] or fallback_instrument_id or 0)
            pair_id = self._ndax_id_to_pair.get(inst_code)
            if not pair_id:
                continue
            book = self._books.get((VENUE_NDAX, pair_id))
            if book is None:
                continue

            if is_snapshot and pair_id not in cleared_for_snapshot:
                book._bids_map.clear()
                book._asks_map.clear()
                cleared_for_snapshot.add(pair_id)

            raw_ts = int(float(row[2] or 0))
            if raw_ts > 1_000_000_000_000:
                ex_ts = raw_ts
            elif raw_ts > 1_000_000_000:
                ex_ts = raw_ts * 1000
            else:
                ex_ts = now_ms
            if ex_ts > latest_ex_ts.get(pair_id, 0):
                latest_ex_ts[pair_id] = ex_ts

            action_type = int(row[3])
            price = _norm_price_key(float(row[6] or 0.0))
            qty = float(row[8] or 0.0)
            side = int(row[9])
            if price <= 0.0:
                continue

            target_map = book._bids_map if side == 0 else book._asks_map
            if action_type == 2 or qty <= 0.0:
                target_map.pop(price, None)
            else:
                target_map[price] = qty
                if not is_snapshot:
                    if side == 0 and book._asks_map:
                        crossed = [ap for ap in book._asks_map if ap <= price]
                        for ap in crossed:
                            book._asks_map.pop(ap, None)
                    elif side == 1 and book._bids_map:
                        crossed = [bp for bp in book._bids_map if bp >= price]
                        for bp in crossed:
                            book._bids_map.pop(bp, None)

            touched_pairs.add(pair_id)

        for pair_id in touched_pairs:
            book = self._books[(VENUE_NDAX, pair_id)]
            book.rebuild_sorted_levels(
                rx_ts_ms=now_ms,
                exchange_ts_ms=latest_ex_ts.get(pair_id, now_ms),
                truncate_maps_to_depth=False,
            )
            self._record_rollup_sample(book, now_ms)
            touched_bases.add(book.base)

        return touched_bases

    def apply_kraken_ws_book(
        self,
        msg_type: str,
        data_items: Sequence[dict[str, Any]],
        *,
        rx_ts_ms: int | None = None,
    ) -> set[str]:
        """Applies Kraken WS v2 `book` channel `snapshot` or `update` messages."""
        now_ms = _now_ms() if rx_ts_ms is None else int(rx_ts_ms)
        is_snapshot = msg_type == "snapshot"
        touched_bases: set[str] = set()

        for entry in data_items:
            if not isinstance(entry, dict):
                continue
            ws_sym = str(entry.get("symbol") or "").strip().upper()
            pair_id = self._kraken_ws_to_pair.get(ws_sym)
            if not pair_id:
                b, q = parse_pair_symbols(ws_sym)
                pair_id = self._kraken_ws_to_pair.get(f"{b}/{q}")
            if not pair_id:
                continue
            book = self._books.get((VENUE_KRAKEN, pair_id))
            if book is None:
                continue

            ex_ts = now_ms
            ts_str = entry.get("timestamp")
            if isinstance(ts_str, str) and ts_str:
                try:
                    ex_ts = int(datetime.fromisoformat(ts_str.replace("Z", "+00:00")).timestamp() * 1000)
                except Exception:
                    ex_ts = now_ms

            if is_snapshot:
                book._bids_map.clear()
                book._asks_map.clear()

            for b_lvl in entry.get("bids") or ():
                if isinstance(b_lvl, dict):
                    px = _norm_price_key(float(b_lvl.get("price") or 0.0))
                    qt = float(b_lvl.get("qty") or 0.0)
                elif isinstance(b_lvl, (list, tuple)) and len(b_lvl) >= 2:
                    px = _norm_price_key(float(b_lvl[0]))
                    qt = float(b_lvl[1])
                else:
                    continue
                if px <= 0.0:
                    continue
                if qt <= 0.0:
                    book._bids_map.pop(px, None)
                else:
                    book._bids_map[px] = qt
                    if not is_snapshot and book._asks_map:
                        for ap in [ap for ap in book._asks_map if ap <= px]:
                            book._asks_map.pop(ap, None)

            for a_lvl in entry.get("asks") or ():
                if isinstance(a_lvl, dict):
                    px = _norm_price_key(float(a_lvl.get("price") or 0.0))
                    qt = float(a_lvl.get("qty") or 0.0)
                elif isinstance(a_lvl, (list, tuple)) and len(a_lvl) >= 2:
                    px = _norm_price_key(float(a_lvl[0]))
                    qt = float(a_lvl[1])
                else:
                    continue
                if px <= 0.0:
                    continue
                if qt <= 0.0:
                    book._asks_map.pop(px, None)
                else:
                    book._asks_map[px] = qt
                    if not is_snapshot and book._bids_map:
                        for bp in [bp for bp in book._bids_map if bp >= px]:
                            book._bids_map.pop(bp, None)

            # Kraken WS v2 depth=10 maintains a sliding top-10 window: truncate maps to 10
            book.rebuild_sorted_levels(rx_ts_ms=now_ms, exchange_ts_ms=ex_ts, truncate_maps_to_depth=True)
            self._record_rollup_sample(book, now_ms)
            touched_bases.add(book.base)

        return touched_bases

    async def fetch_ndax_l2_snapshot(self, ndax_instrument_id: int, depth: int = MAX_BOOK_LEVELS) -> bool:
        """Fetches a single NDAX L2 snapshot via `/AP/GetL2Snapshot`."""
        url = f"{NDAX_REST_BASE}/GetL2Snapshot?OMSId=1&InstrumentId={ndax_instrument_id}&Depth={depth}"
        rows, latency_ms = await self._http_get_json(url)
        self._ndax_http_latency_ms = latency_ms
        if isinstance(rows, list):
            self.apply_ndax_l2_rows(rows, is_snapshot=True, fallback_instrument_id=ndax_instrument_id)
            return bool(rows)
        return False

    async def fetch_kraken_depth_snapshot(self, pair_id: str, count: int = MAX_BOOK_LEVELS) -> bool:
        """Fetches a single Kraken L2 snapshot via `/0/public/Depth`."""
        spec = self._kraken_specs.get(pair_id)
        if spec is None:
            return False
        url = f"{KRAKEN_REST_BASE}/0/public/Depth?pair={urllib.parse.quote(spec.raw_symbol)}&count={count}"
        payload, latency_ms = await self._http_get_json(url)
        self._kraken_http_latency_ms = latency_ms
        result = payload.get("result") if isinstance(payload, dict) else None
        if not isinstance(result, dict) or not result:
            return False
        raw_book = next(iter(result.values()))
        if not isinstance(raw_book, dict):
            return False
        bids = [(float(r[0]), float(r[1])) for r in (raw_book.get("bids") or ()) if len(r) >= 2]
        asks = [(float(r[0]), float(r[1])) for r in (raw_book.get("asks") or ()) if len(r) >= 2]
        self.set_orderbook(VENUE_KRAKEN, pair_id, bids=bids, asks=asks)
        return bool(bids and asks)

    # ------------------------------------------------------------------
    # Overlap Sets & Latency-Decay Model
    # ------------------------------------------------------------------
    def direct_overlap_bases(self) -> list[str]:
        return sorted(set(self._ndax_by_base.keys()) & set(self._kraken_cad_by_base.keys()))

    def synthetic_overlap_bases(self) -> list[str]:
        synth: set[str] = set()
        for base in self._ndax_by_base:
            if base in ("CAD", "USD", "USDC"):
                continue
            if (base, "USD") in self._kraken_fx_by_base_quote or (base, "USDC") in self._kraken_fx_by_base_quote:
                synth.add(base)
        return sorted(synth)

    def triangular_overlap_bases(self) -> list[str]:
        tri: set[str] = set()
        for base in self._kraken_cad_by_base:
            if base in ("CAD", "USD"):
                continue
            if (base, "USD") in self._kraken_fx_by_base_quote or (base, "USDC") in self._kraken_fx_by_base_quote:
                tri.add(base)
        return sorted(tri)

    @staticmethod
    def estimate_leg_latency_penalty_bps(
        book: OrderBookL2,
        delay_ms: int,
        leg_cad_notional: float,
        fx_to_cad_rate: float = 1.0,
    ) -> float:
        """Estimates adverse quote drift + top-of-book queue depletion penalty (in bps) at `delay_ms`."""
        if delay_ms <= 0 or not book.is_hydrated:
            return 0.0
        spread_bps = book.spread_bps
        top_quote_depth = 0.5 * (
            book.bids[0][0] * book.bids[0][1] + book.asks[0][0] * book.asks[0][1]
        )
        top_cad_depth = max(1.0, top_quote_depth * max(0.5, fx_to_cad_rate))
        thinness_ratio = min(2.5, max(0.05, leg_cad_notional / top_cad_depth))
        obs_vel_bps_s = book.observed_adverse_drift_bps_per_sec()
        observed_drift_bps = obs_vel_bps_s * (delay_ms / 1000.0)
        time_scale = (delay_ms / 50.0) ** 0.78
        structural_bps = (0.055 * min(spread_bps, 120.0) + 0.30 * thinness_ratio) * time_scale
        floor_bps = 0.15 * (delay_ms / 50.0)
        return max(floor_bps, observed_drift_bps + structural_bps)

    def _compute_delayed_edges(
        self,
        net_edge_0ms: float,
        clip_cad: float,
        legs: Sequence[tuple[OrderBookL2, float]],
        recheck_50ms_edge: float | None = None,
        recheck_150ms_edge: float | None = None,
    ) -> tuple[float, float, float, float]:
        pen_50 = sum(
            self.estimate_leg_latency_penalty_bps(bk, 50, clip_cad, fx_rate) for bk, fx_rate in legs
        )
        pen_150 = sum(
            self.estimate_leg_latency_penalty_bps(bk, 150, clip_cad, fx_rate) for bk, fx_rate in legs
        )
        emp_50 = net_edge_0ms - pen_50
        emp_150 = net_edge_0ms - max(pen_150, pen_50 + 0.10)

        edge_50 = emp_50 if recheck_50ms_edge is None else min(recheck_50ms_edge, emp_50)
        edge_150 = emp_150 if recheck_150ms_edge is None else min(recheck_150ms_edge, emp_150)
        if recheck_50ms_edge is not None and any(bk.update_count > 1 for bk, _ in legs):
            # If live WS updated the book adversely, reflect actual re-walked book bounded by 0ms
            edge_50 = min(recheck_50ms_edge, net_edge_0ms - 0.05) if recheck_50ms_edge < net_edge_0ms else emp_50
        if recheck_150ms_edge is not None and any(bk.update_count > 1 for bk, _ in legs):
            edge_150 = min(recheck_150ms_edge, edge_50 - 0.05) if recheck_150ms_edge < edge_50 else min(emp_150, edge_50 - 0.05)

        prof_50 = clip_cad * (edge_50 / 10_000.0)
        prof_150 = clip_cad * (edge_150 / 10_000.0)
        return edge_50, edge_150, prof_50, prof_150

    def _venue_latencies_dict(self, books: Sequence[OrderBookL2], now_ms: int) -> dict[str, float]:
        out: dict[str, float] = {}
        for bk in books:
            age_ms = float(max(0, now_ms - bk.local_rx_ts_ms)) if bk.local_rx_ts_ms > 0 else 0.0
            if bk.venue == VENUE_KRAKEN:
                out[VENUE_KRAKEN] = round(self._kraken_http_latency_ms or age_ms, 2)
                out[f"{VENUE_KRAKEN}_book_age_ms"] = round(age_ms, 2)
            elif bk.venue == VENUE_NDAX:
                out[VENUE_NDAX] = round(self._ndax_http_latency_ms or age_ms, 2)
                out[f"{VENUE_NDAX}_book_age_ms"] = round(age_ms, 2)
        return out

    # ------------------------------------------------------------------
    # Multi-Clip L2 VWAP Arbitrage Evaluators (3 Strategy Families)
    # ------------------------------------------------------------------
    def evaluate_direct_cad(
        self,
        base: str,
        clip_cad: float,
        *,
        ts_ms: int | None = None,
    ) -> list[ArbSignalRecord]:
        """Evaluates `CRYPTO_DIRECT_CAD` across NDAX `BASE/CAD` <-> Kraken `BASE/CAD` (both directions)."""
        b_norm = normalize_asset_symbol(base)
        ndax_bk = self._books.get((VENUE_NDAX, f"{b_norm}/CAD"))
        krak_bk = self._books.get((VENUE_KRAKEN, f"{b_norm}/CAD"))
        if ndax_bk is None or krak_bk is None or not ndax_bk.is_hydrated or not krak_bk.is_hydrated:
            return []

        now_ms = _now_ms() if ts_ms is None else int(ts_ms)
        clip = float(clip_cad)
        results: list[ArbSignalRecord] = []

        directions = (
            (ndax_bk, krak_bk, f"BUY NDAX {b_norm}/CAD ask -> SELL KRAKEN_CA {b_norm}/CAD bid"),
            (krak_bk, ndax_bk, f"BUY KRAKEN_CA {b_norm}/CAD ask -> SELL NDAX {b_norm}/CAD bid"),
        )
        for buy_bk, sell_bk, summary in directions:
            ask_walk = walk_asks_for_quote(buy_bk.asks, clip)
            if ask_walk is None:
                continue
            qty_base, ask_vwap = ask_walk
            bid_walk = walk_bids_for_base(sell_bk.bids, qty_base)
            if bid_walk is None:
                continue
            gross_proceeds_cad, bid_vwap = bid_walk

            f_buy = buy_bk.taker_fee_bps / 10_000.0
            f_sell = sell_bk.taker_fee_bps / 10_000.0
            total_cad_out = clip * (1.0 + f_buy)
            net_cad_in = gross_proceeds_cad * (1.0 - f_sell)

            gross_profit = gross_proceeds_cad - clip
            gross_edge_bps = (gross_profit / clip) * 10_000.0
            net_profit_0ms = net_cad_in - total_cad_out
            net_edge_0ms = (net_profit_0ms / clip) * 10_000.0
            fee_bps = gross_edge_bps - net_edge_0ms

            # Reference maker-anchor + taker hedge diagnostic
            f_buy_mkr = buy_bk.maker_fee_bps / 10_000.0
            f_sell_mkr = sell_bk.maker_fee_bps / 10_000.0
            maker_anchor_profit = max(
                gross_proceeds_cad * (1.0 - f_sell) - clip * (1.0 + f_buy_mkr),
                gross_proceeds_cad * (1.0 - f_sell_mkr) - clip * (1.0 + f_buy),
            )
            maker_anchor_edge_bps = (maker_anchor_profit / clip) * 10_000.0

            exec_depth_cad = min(total_ask_quote_depth(buy_bk.asks), total_bid_quote_depth(sell_bk.bids))
            edge_50, edge_150, prof_50, prof_150 = self._compute_delayed_edges(
                net_edge_0ms, clip, [(buy_bk, 1.0), (sell_bk, 1.0)]
            )

            snap_json = _json_dumps(
                {
                    "direction": summary,
                    "ask_vwap": round(ask_vwap, 10),
                    "bid_vwap": round(bid_vwap, 10),
                    "base_qty": round(qty_base, 8),
                    "nominal_fee_bps": round(buy_bk.taker_fee_bps + sell_bk.taker_fee_bps, 2),
                    "maker_anchor_net_edge_bps": round(maker_anchor_edge_bps, 4),
                    "legs": [buy_bk.top5_snapshot_dict(), sell_bk.top5_snapshot_dict()],
                }
            )
            results.append(
                ArbSignalRecord(
                    ts_ms=now_ms,
                    engine=ENGINE_NAME,
                    strategy_code=STRATEGY_DIRECT_CAD,
                    symbol_or_event=f"{b_norm}/CAD",
                    leg_summary=summary,
                    currency="CAD",
                    clip_notional=clip,
                    gross_edge_bps=round(gross_edge_bps, 4),
                    fee_bps=round(fee_bps, 4),
                    net_edge_bps_0ms=round(net_edge_0ms, 4),
                    net_edge_bps_50ms=round(edge_50, 4),
                    net_edge_bps_150ms=round(edge_150, 4),
                    net_profit_0ms=round(net_profit_0ms, 6),
                    net_profit_50ms=round(prof_50, 6),
                    net_profit_150ms=round(prof_150, 6),
                    executable_depth_notional=round(exec_depth_cad, 2),
                    venue_latencies_ms=self._venue_latencies_dict([buy_bk, sell_bk], now_ms),
                    l2_snapshot_json=snap_json,
                )
            )
        return results

    def evaluate_synthetic_fx_cad(
        self,
        base: str,
        clip_cad: float,
        *,
        fx_quotes: Sequence[str] = ("USD", "USDC"),
        ts_ms: int | None = None,
    ) -> list[ArbSignalRecord]:
        """Evaluates 3-book `CRYPTO_SYNTH_FX_CAD` across NDAX `ALT/CAD` <-> Kraken `ALT/USD(C)` x `USD(C)/CAD`."""
        b_norm = normalize_asset_symbol(base)
        if b_norm in ("CAD", "USD", "USDC"):
            return []
        ndax_bk = self._books.get((VENUE_NDAX, f"{b_norm}/CAD"))
        if ndax_bk is None or not ndax_bk.is_hydrated:
            return []

        now_ms = _now_ms() if ts_ms is None else int(ts_ms)
        clip = float(clip_cad)
        results: list[ArbSignalRecord] = []

        for fx in fx_quotes:
            alt_fx_bk = self._books.get((VENUE_KRAKEN, f"{b_norm}/{fx}"))
            fx_cad_bk = self._books.get((VENUE_KRAKEN, f"{fx}/CAD"))
            if (
                alt_fx_bk is None
                or fx_cad_bk is None
                or not alt_fx_bk.is_hydrated
                or not fx_cad_bk.is_hydrated
            ):
                continue

            fx_mid = fx_cad_bk.mid_price
            f_ndax = ndax_bk.taker_fee_bps / 10_000.0
            f_alt = alt_fx_bk.taker_fee_bps / 10_000.0
            f_fx = fx_cad_bk.taker_fee_bps / 10_000.0
            nom_fee_bps = ndax_bk.taker_fee_bps + alt_fx_bk.taker_fee_bps + fx_cad_bk.taker_fee_bps

            # Direction A: Buy NDAX ALT/CAD ask -> Sell Kraken ALT/FX bid -> Sell Kraken FX/CAD bid
            leg1_a = walk_asks_for_quote(ndax_bk.asks, clip)
            if leg1_a is not None:
                q_alt_a, ndax_ask_vwap = leg1_a
                leg2_a = walk_bids_for_base(alt_fx_bk.bids, q_alt_a)
                if leg2_a is not None:
                    fx_gross_a, alt_bid_vwap = leg2_a
                    fx_net_a = fx_gross_a * (1.0 - f_alt)
                    leg3_gross_a = walk_bids_for_base(fx_cad_bk.bids, fx_gross_a)
                    leg3_net_a = walk_bids_for_base(fx_cad_bk.bids, fx_net_a)
                    if leg3_gross_a is not None and leg3_net_a is not None:
                        cad_gross_a, fx_bid_vwap = leg3_gross_a
                        cad_before_fx_fee_a, _ = leg3_net_a
                        cad_net_in_a = cad_before_fx_fee_a * (1.0 - f_fx)
                        total_cad_out_a = clip * (1.0 + f_ndax)

                        gross_edge_a = ((cad_gross_a - clip) / clip) * 10_000.0
                        net_profit_0ms_a = cad_net_in_a - total_cad_out_a
                        net_edge_0ms_a = (net_profit_0ms_a / clip) * 10_000.0
                        fee_bps_a = gross_edge_a - net_edge_0ms_a

                        exec_depth_a = min(
                            total_ask_quote_depth(ndax_bk.asks),
                            total_bid_quote_depth(alt_fx_bk.bids) * fx_mid,
                            total_bid_quote_depth(fx_cad_bk.bids),
                        )
                        edge_50_a, edge_150_a, prof_50_a, prof_150_a = self._compute_delayed_edges(
                            net_edge_0ms_a,
                            clip,
                            [(ndax_bk, 1.0), (alt_fx_bk, fx_mid), (fx_cad_bk, 1.0)],
                        )
                        summary_a = (
                            f"BUY NDAX {b_norm}/CAD -> SELL KRAKEN_CA {b_norm}/{fx} -> SELL KRAKEN_CA {fx}/CAD"
                        )
                        snap_a = _json_dumps(
                            {
                                "direction": summary_a,
                                "ndax_ask_vwap": round(ndax_ask_vwap, 10),
                                "kraken_alt_bid_vwap": round(alt_bid_vwap, 10),
                                "kraken_fx_bid_vwap": round(fx_bid_vwap, 6),
                                "nominal_fee_bps": round(nom_fee_bps, 2),
                                "legs": [
                                    ndax_bk.top5_snapshot_dict(),
                                    alt_fx_bk.top5_snapshot_dict(),
                                    fx_cad_bk.top5_snapshot_dict(),
                                ],
                            }
                        )
                        results.append(
                            ArbSignalRecord(
                                ts_ms=now_ms,
                                engine=ENGINE_NAME,
                                strategy_code=STRATEGY_SYNTH_FX_CAD,
                                symbol_or_event=f"{b_norm}/CAD [{fx}]",
                                leg_summary=summary_a,
                                currency="CAD",
                                clip_notional=clip,
                                gross_edge_bps=round(gross_edge_a, 4),
                                fee_bps=round(fee_bps_a, 4),
                                net_edge_bps_0ms=round(net_edge_0ms_a, 4),
                                net_edge_bps_50ms=round(edge_50_a, 4),
                                net_edge_bps_150ms=round(edge_150_a, 4),
                                net_profit_0ms=round(net_profit_0ms_a, 6),
                                net_profit_50ms=round(prof_50_a, 6),
                                net_profit_150ms=round(prof_150_a, 6),
                                executable_depth_notional=round(exec_depth_a, 2),
                                venue_latencies_ms=self._venue_latencies_dict(
                                    [ndax_bk, alt_fx_bk, fx_cad_bk], now_ms
                                ),
                                l2_snapshot_json=snap_a,
                            )
                        )

            # Direction B: Buy Kraken FX/CAD ask -> Buy Kraken ALT/FX ask -> Sell NDAX ALT/CAD bid
            leg1_b = walk_asks_for_quote(fx_cad_bk.asks, clip)
            if leg1_b is not None:
                fx_acquired_b, fx_ask_vwap = leg1_b
                fx_for_alt_net = fx_acquired_b / (1.0 + f_alt)
                leg2_gross_b = walk_asks_for_quote(alt_fx_bk.asks, fx_acquired_b)
                leg2_net_b = walk_asks_for_quote(alt_fx_bk.asks, fx_for_alt_net)
                if leg2_gross_b is not None and leg2_net_b is not None:
                    q_alt_gross_b, alt_ask_vwap = leg2_gross_b
                    q_alt_net_b, _ = leg2_net_b
                    leg3_gross_b = walk_bids_for_base(ndax_bk.bids, q_alt_gross_b)
                    leg3_net_b = walk_bids_for_base(ndax_bk.bids, q_alt_net_b)
                    if leg3_gross_b is not None and leg3_net_b is not None:
                        cad_gross_b, ndax_bid_vwap = leg3_gross_b
                        cad_ndax_raw_b, _ = leg3_net_b
                        cad_net_in_b = cad_ndax_raw_b * (1.0 - f_ndax)
                        total_cad_out_b = clip * (1.0 + f_fx)

                        gross_edge_b = ((cad_gross_b - clip) / clip) * 10_000.0
                        net_profit_0ms_b = cad_net_in_b - total_cad_out_b
                        net_edge_0ms_b = (net_profit_0ms_b / clip) * 10_000.0
                        fee_bps_b = gross_edge_b - net_edge_0ms_b

                        exec_depth_b = min(
                            total_ask_quote_depth(fx_cad_bk.asks),
                            total_ask_quote_depth(alt_fx_bk.asks) * fx_mid,
                            total_bid_quote_depth(ndax_bk.bids),
                        )
                        edge_50_b, edge_150_b, prof_50_b, prof_150_b = self._compute_delayed_edges(
                            net_edge_0ms_b,
                            clip,
                            [(fx_cad_bk, 1.0), (alt_fx_bk, fx_mid), (ndax_bk, 1.0)],
                        )
                        summary_b = (
                            f"BUY KRAKEN_CA {fx}/CAD -> BUY KRAKEN_CA {b_norm}/{fx} -> SELL NDAX {b_norm}/CAD"
                        )
                        snap_b = _json_dumps(
                            {
                                "direction": summary_b,
                                "kraken_fx_ask_vwap": round(fx_ask_vwap, 6),
                                "kraken_alt_ask_vwap": round(alt_ask_vwap, 10),
                                "ndax_bid_vwap": round(ndax_bid_vwap, 10),
                                "nominal_fee_bps": round(nom_fee_bps, 2),
                                "legs": [
                                    fx_cad_bk.top5_snapshot_dict(),
                                    alt_fx_bk.top5_snapshot_dict(),
                                    ndax_bk.top5_snapshot_dict(),
                                ],
                            }
                        )
                        results.append(
                            ArbSignalRecord(
                                ts_ms=now_ms,
                                engine=ENGINE_NAME,
                                strategy_code=STRATEGY_SYNTH_FX_CAD,
                                symbol_or_event=f"{b_norm}/CAD [{fx}]",
                                leg_summary=summary_b,
                                currency="CAD",
                                clip_notional=clip,
                                gross_edge_bps=round(gross_edge_b, 4),
                                fee_bps=round(fee_bps_b, 4),
                                net_edge_bps_0ms=round(net_edge_0ms_b, 4),
                                net_edge_bps_50ms=round(edge_50_b, 4),
                                net_edge_bps_150ms=round(edge_150_b, 4),
                                net_profit_0ms=round(net_profit_0ms_b, 6),
                                net_profit_50ms=round(prof_50_b, 6),
                                net_profit_150ms=round(prof_150_b, 6),
                                executable_depth_notional=round(exec_depth_b, 2),
                                venue_latencies_ms=self._venue_latencies_dict(
                                    [fx_cad_bk, alt_fx_bk, ndax_bk], now_ms
                                ),
                                l2_snapshot_json=snap_b,
                            )
                        )
        return results

    def evaluate_triangular_cad(
        self,
        base: str,
        clip_cad: float,
        *,
        fx_quotes: Sequence[str] = ("USD", "USDC"),
        ts_ms: int | None = None,
    ) -> list[ArbSignalRecord]:
        """Evaluates intra-Kraken 3-leg `CRYPTO_TRIANGULAR_CAD` loops (`CAD -> ALT -> FX -> CAD` & reverse)."""
        b_norm = normalize_asset_symbol(base)
        if b_norm == "CAD":
            return []
        alt_cad_bk = self._books.get((VENUE_KRAKEN, f"{b_norm}/CAD"))
        if alt_cad_bk is None or not alt_cad_bk.is_hydrated:
            return []

        now_ms = _now_ms() if ts_ms is None else int(ts_ms)
        clip = float(clip_cad)
        results: list[ArbSignalRecord] = []

        for fx in fx_quotes:
            if b_norm == fx:
                continue
            alt_fx_bk = self._books.get((VENUE_KRAKEN, f"{b_norm}/{fx}"))
            fx_cad_bk = self._books.get((VENUE_KRAKEN, f"{fx}/CAD"))
            if (
                alt_fx_bk is None
                or fx_cad_bk is None
                or not alt_fx_bk.is_hydrated
                or not fx_cad_bk.is_hydrated
            ):
                continue

            fx_mid = fx_cad_bk.mid_price
            f_cad = alt_cad_bk.taker_fee_bps / 10_000.0
            f_alt = alt_fx_bk.taker_fee_bps / 10_000.0
            f_fx = fx_cad_bk.taker_fee_bps / 10_000.0
            nom_fee_bps = alt_cad_bk.taker_fee_bps + alt_fx_bk.taker_fee_bps + fx_cad_bk.taker_fee_bps

            # Loop 1: CAD -> ALT (buy ALT/CAD ask) -> FX (sell ALT/FX bid) -> CAD (sell FX/CAD bid)
            l1 = walk_asks_for_quote(alt_cad_bk.asks, clip)
            if l1 is not None:
                q_alt, alt_cad_ask = l1
                l2 = walk_bids_for_base(alt_fx_bk.bids, q_alt)
                if l2 is not None:
                    fx_gross, alt_fx_bid = l2
                    fx_net = fx_gross * (1.0 - f_alt)
                    l3_gross = walk_bids_for_base(fx_cad_bk.bids, fx_gross)
                    l3_net = walk_bids_for_base(fx_cad_bk.bids, fx_net)
                    if l3_gross is not None and l3_net is not None:
                        cad_gross, fx_cad_bid = l3_gross
                        cad_pre_f3, _ = l3_net
                        cad_net_in = cad_pre_f3 * (1.0 - f_fx)
                        cad_out = clip * (1.0 + f_cad)

                        gross_edge = ((cad_gross - clip) / clip) * 10_000.0
                        net_prof_0 = cad_net_in - cad_out
                        net_edge_0 = (net_prof_0 / clip) * 10_000.0
                        fee_bps = gross_edge - net_edge_0
                        exec_depth = min(
                            total_ask_quote_depth(alt_cad_bk.asks),
                            total_bid_quote_depth(alt_fx_bk.bids) * fx_mid,
                            total_bid_quote_depth(fx_cad_bk.bids),
                        )
                        e50, e150, p50, p150 = self._compute_delayed_edges(
                            net_edge_0,
                            clip,
                            [(alt_cad_bk, 1.0), (alt_fx_bk, fx_mid), (fx_cad_bk, 1.0)],
                        )
                        sum_1 = f"KRAKEN_CA CAD -> {b_norm} -> {fx} -> CAD"
                        snap_1 = _json_dumps(
                            {
                                "loop": sum_1,
                                "alt_cad_ask_vwap": round(alt_cad_ask, 10),
                                "alt_fx_bid_vwap": round(alt_fx_bid, 10),
                                "fx_cad_bid_vwap": round(fx_cad_bid, 6),
                                "nominal_fee_bps": round(nom_fee_bps, 2),
                                "legs": [
                                    alt_cad_bk.top5_snapshot_dict(),
                                    alt_fx_bk.top5_snapshot_dict(),
                                    fx_cad_bk.top5_snapshot_dict(),
                                ],
                            }
                        )
                        results.append(
                            ArbSignalRecord(
                                ts_ms=now_ms,
                                engine=ENGINE_NAME,
                                strategy_code=STRATEGY_TRIANGULAR_CAD,
                                symbol_or_event=f"{b_norm}/CAD [TRI-{fx}]",
                                leg_summary=sum_1,
                                currency="CAD",
                                clip_notional=clip,
                                gross_edge_bps=round(gross_edge, 4),
                                fee_bps=round(fee_bps, 4),
                                net_edge_bps_0ms=round(net_edge_0, 4),
                                net_edge_bps_50ms=round(e50, 4),
                                net_edge_bps_150ms=round(e150, 4),
                                net_profit_0ms=round(net_prof_0, 6),
                                net_profit_50ms=round(p50, 6),
                                net_profit_150ms=round(p150, 6),
                                executable_depth_notional=round(exec_depth, 2),
                                venue_latencies_ms=self._venue_latencies_dict(
                                    [alt_cad_bk, alt_fx_bk, fx_cad_bk], now_ms
                                ),
                                l2_snapshot_json=snap_1,
                            )
                        )

            # Loop 2: CAD -> FX (buy FX/CAD ask) -> ALT (buy ALT/FX ask) -> CAD (sell ALT/CAD bid)
            r1 = walk_asks_for_quote(fx_cad_bk.asks, clip)
            if r1 is not None:
                fx_acq, fx_cad_ask = r1
                fx_for_alt = fx_acq / (1.0 + f_alt)
                r2_gross = walk_asks_for_quote(alt_fx_bk.asks, fx_acq)
                r2_net = walk_asks_for_quote(alt_fx_bk.asks, fx_for_alt)
                if r2_gross is not None and r2_net is not None:
                    q_alt_g, alt_fx_ask = r2_gross
                    q_alt_n, _ = r2_net
                    r3_gross = walk_bids_for_base(alt_cad_bk.bids, q_alt_g)
                    r3_net = walk_bids_for_base(alt_cad_bk.bids, q_alt_n)
                    if r3_gross is not None and r3_net is not None:
                        cad_gross_2, alt_cad_bid = r3_gross
                        cad_pre_f_cad, _ = r3_net
                        cad_net_in_2 = cad_pre_f_cad * (1.0 - f_cad)
                        cad_out_2 = clip * (1.0 + f_fx)

                        gross_edge_2 = ((cad_gross_2 - clip) / clip) * 10_000.0
                        net_prof_0_2 = cad_net_in_2 - cad_out_2
                        net_edge_0_2 = (net_prof_0_2 / clip) * 10_000.0
                        fee_bps_2 = gross_edge_2 - net_edge_0_2
                        exec_depth_2 = min(
                            total_ask_quote_depth(fx_cad_bk.asks),
                            total_ask_quote_depth(alt_fx_bk.asks) * fx_mid,
                            total_bid_quote_depth(alt_cad_bk.bids),
                        )
                        e50_2, e150_2, p50_2, p150_2 = self._compute_delayed_edges(
                            net_edge_0_2,
                            clip,
                            [(fx_cad_bk, 1.0), (alt_fx_bk, fx_mid), (alt_cad_bk, 1.0)],
                        )
                        sum_2 = f"KRAKEN_CA CAD -> {fx} -> {b_norm} -> CAD"
                        snap_2 = _json_dumps(
                            {
                                "loop": sum_2,
                                "fx_cad_ask_vwap": round(fx_cad_ask, 6),
                                "alt_fx_ask_vwap": round(alt_fx_ask, 10),
                                "alt_cad_bid_vwap": round(alt_cad_bid, 10),
                                "nominal_fee_bps": round(nom_fee_bps, 2),
                                "legs": [
                                    fx_cad_bk.top5_snapshot_dict(),
                                    alt_fx_bk.top5_snapshot_dict(),
                                    alt_cad_bk.top5_snapshot_dict(),
                                ],
                            }
                        )
                        results.append(
                            ArbSignalRecord(
                                ts_ms=now_ms,
                                engine=ENGINE_NAME,
                                strategy_code=STRATEGY_TRIANGULAR_CAD,
                                symbol_or_event=f"{b_norm}/CAD [TRI-{fx}]",
                                leg_summary=sum_2,
                                currency="CAD",
                                clip_notional=clip,
                                gross_edge_bps=round(gross_edge_2, 4),
                                fee_bps=round(fee_bps_2, 4),
                                net_edge_bps_0ms=round(net_edge_0_2, 4),
                                net_edge_bps_50ms=round(e50_2, 4),
                                net_edge_bps_150ms=round(e150_2, 4),
                                net_profit_0ms=round(net_prof_0_2, 6),
                                net_profit_50ms=round(p50_2, 6),
                                net_profit_150ms=round(p150_2, 6),
                                executable_depth_notional=round(exec_depth_2, 2),
                                venue_latencies_ms=self._venue_latencies_dict(
                                    [fx_cad_bk, alt_fx_bk, alt_cad_bk], now_ms
                                ),
                                l2_snapshot_json=snap_2,
                            )
                        )
        return results

    def evaluate_base_candidates(
        self,
        base: str,
        clip_sizes_cad: Sequence[float] = CLIP_SIZES_CAD,
        *,
        ts_ms: int | None = None,
    ) -> list[ArbSignalRecord]:
        """Evaluates all direct, synthetic FX, and intra-Kraken triangular candidates for `base`."""
        now_ms = _now_ms() if ts_ms is None else int(ts_ms)
        candidates: list[ArbSignalRecord] = []
        for clip in clip_sizes_cad:
            candidates.extend(self.evaluate_direct_cad(base, clip, ts_ms=now_ms))
            candidates.extend(self.evaluate_synthetic_fx_cad(base, clip, ts_ms=now_ms))
            candidates.extend(self.evaluate_triangular_cad(base, clip, ts_ms=now_ms))
        for sig in candidates:
            key = (sig.strategy_code, sig.symbol_or_event, sig.clip_notional)
            prev = self._latest_best_edges.get(key)
            if prev is None or sig.net_edge_bps_0ms >= prev.net_edge_bps_0ms - 25.0 or (now_ms - prev.ts_ms) > 15_000:
                self._latest_best_edges[key] = sig
        if len(self._latest_best_edges) > 600:
            # Keep RAM strictly bounded to top 400 recent keys
            top_items = sorted(
                self._latest_best_edges.items(),
                key=lambda kv: kv[1].net_edge_bps_0ms,
                reverse=True,
            )[:400]
            self._latest_best_edges = dict(top_items)
        return candidates

    def scan_all_books(
        self,
        *,
        persist: bool = True,
        min_net_edge_bps: float = SIGNAL_PERSIST_FLOOR_BPS,
        clip_sizes_cad: Sequence[float] = CLIP_SIZES_CAD,
    ) -> list[ArbSignalRecord]:
        """Runs a full synchronous scan across all hydrated books, optionally persisting qualifying signals."""
        now_ms = _now_ms()
        all_bases = sorted(
            set(self.direct_overlap_bases())
            | set(self.synthetic_overlap_bases())
            | set(self.triangular_overlap_bases())
        )
        evaluated: list[ArbSignalRecord] = []
        for base in all_bases:
            evaluated.extend(self.evaluate_base_candidates(base, clip_sizes_cad=clip_sizes_cad, ts_ms=now_ms))

        if persist:
            for sig in evaluated:
                if sig.net_edge_bps_0ms >= min_net_edge_bps:
                    self._persist_signal(sig)
        return evaluated

    evaluate_all = scan_all_books
    scan_all_opportunities = scan_all_books

    def _persist_signal(self, sig: ArbSignalRecord) -> bool:
        recorded = bool(self.store.record_signal(sig))
        if recorded:
            if "KRAKEN_CA" in sig.leg_summary:
                self._kraken_signals_emitted += 1
            if "NDAX" in sig.leg_summary:
                self._ndax_signals_emitted += 1
        return recorded

    # ------------------------------------------------------------------
    # Live Deferred +50ms / +150ms Survival Re-Check (used in run_forever)
    # ------------------------------------------------------------------
    def _on_live_bases_touched(self, touched_bases: Iterable[str], live_deferred: bool) -> None:
        now_ms = _now_ms()
        bases_to_scan: set[str] = set()
        for b in touched_bases:
            if b in ("USD", "USDC"):
                if (now_ms - self._last_fx_global_eval_ms) >= self._fx_global_throttle_ms:
                    self._last_fx_global_eval_ms = now_ms
                    bases_to_scan.update(self.synthetic_overlap_bases())
                    bases_to_scan.update(self.triangular_overlap_bases())
                    if b in self._ndax_by_base and b in self._kraken_cad_by_base:
                        bases_to_scan.add(b)
            else:
                last_t = self._last_base_eval_ms.get(b, 0)
                if (now_ms - last_t) >= self._eval_throttle_ms:
                    self._last_base_eval_ms[b] = now_ms
                    bases_to_scan.add(b)

        for base in bases_to_scan:
            cands = self.evaluate_base_candidates(base, ts_ms=now_ms)
            for sig in cands:
                if sig.net_edge_bps_0ms < SIGNAL_PERSIST_FLOOR_BPS and sig.gross_edge_bps <= 0.0:
                    continue
                if live_deferred and sig.gross_edge_bps > 0.0 and len(self._deferred_tasks) < self._max_deferred_inflight:
                    task = asyncio.create_task(self._deferred_recheck_and_record(base, sig))
                    self._deferred_tasks.add(task)
                    task.add_done_callback(self._deferred_tasks.discard)
                elif sig.net_edge_bps_0ms >= SIGNAL_PERSIST_FLOOR_BPS:
                    self._persist_signal(sig)

    async def _deferred_recheck_and_record(self, base: str, initial_sig: ArbSignalRecord) -> None:
        """Re-walks live L2 books at +50ms and +150ms to measure true real-time quote survival."""
        try:
            await asyncio.sleep(0.050)
            re_50 = self._match_recheck_edge(base, initial_sig)
            await asyncio.sleep(0.100)
            re_150 = self._match_recheck_edge(base, initial_sig)

            edge_50 = initial_sig.net_edge_bps_50ms if re_50 is None else min(re_50, initial_sig.net_edge_bps_0ms)
            edge_150 = initial_sig.net_edge_bps_150ms if re_150 is None else min(re_150, edge_50)
            # Preserve empirical adverse-selection floor when book had zero intervening ticks
            edge_50 = min(edge_50, initial_sig.net_edge_bps_50ms) if re_50 == initial_sig.net_edge_bps_0ms else edge_50
            edge_150 = (
                min(edge_150, initial_sig.net_edge_bps_150ms) if re_150 == initial_sig.net_edge_bps_0ms else edge_150
            )

            clip = initial_sig.clip_notional
            updated_sig = ArbSignalRecord(
                ts_ms=initial_sig.ts_ms,
                engine=initial_sig.engine,
                strategy_code=initial_sig.strategy_code,
                symbol_or_event=initial_sig.symbol_or_event,
                leg_summary=initial_sig.leg_summary,
                currency=initial_sig.currency,
                clip_notional=clip,
                gross_edge_bps=initial_sig.gross_edge_bps,
                fee_bps=initial_sig.fee_bps,
                net_edge_bps_0ms=initial_sig.net_edge_bps_0ms,
                net_edge_bps_50ms=round(edge_50, 4),
                net_edge_bps_150ms=round(edge_150, 4),
                net_profit_0ms=initial_sig.net_profit_0ms,
                net_profit_50ms=round(clip * (edge_50 / 10_000.0), 6),
                net_profit_150ms=round(clip * (edge_150 / 10_000.0), 6),
                executable_depth_notional=initial_sig.executable_depth_notional,
                venue_latencies_ms=initial_sig.venue_latencies_ms,
                l2_snapshot_json=initial_sig.l2_snapshot_json,
            )
            if updated_sig.net_edge_bps_0ms >= SIGNAL_PERSIST_FLOOR_BPS:
                self._persist_signal(updated_sig)
        except asyncio.CancelledError:
            if initial_sig.net_edge_bps_0ms >= SIGNAL_PERSIST_FLOOR_BPS:
                self._persist_signal(initial_sig)
            raise
        except Exception:
            if initial_sig.net_edge_bps_0ms >= SIGNAL_PERSIST_FLOOR_BPS:
                self._persist_signal(initial_sig)

    def _match_recheck_edge(self, base: str, target: ArbSignalRecord) -> float | None:
        clip = target.clip_notional
        if target.strategy_code == STRATEGY_DIRECT_CAD:
            cands = self.evaluate_direct_cad(base, clip)
        elif target.strategy_code == STRATEGY_SYNTH_FX_CAD:
            cands = self.evaluate_synthetic_fx_cad(base, clip)
        else:
            cands = self.evaluate_triangular_cad(base, clip)
        for c in cands:
            if c.leg_summary == target.leg_summary and c.symbol_or_event == target.symbol_or_event:
                return c.net_edge_bps_0ms
        return -100.0  # Liquidity vanished below clip threshold

    # ------------------------------------------------------------------
    # 5-Minute Rollups & Venue Health Persistence
    # ------------------------------------------------------------------
    def _record_rollup_sample(self, book: OrderBookL2, ts_ms: int) -> None:
        if not book.is_hydrated:
            return
        bucket = (ts_ms // ROLLUP_BUCKET_MS) * ROLLUP_BUCKET_MS
        key = (book.venue, book.instrument_id)
        acc = self._active_rollups.get(key)
        if acc is not None and acc.bucket_start_ms != bucket:
            if acc.sample_count > 0:
                self._completed_rollups.append(acc.to_model())
                if len(self._completed_rollups) > 1000:
                    self._completed_rollups = self._completed_rollups[-500:]
            acc = None
        if acc is None:
            acc = _RollupAccumulator(
                bucket_start_ms=bucket,
                venue=book.venue,
                instrument_id=book.instrument_id,
                currency=book.quote,
            )
            self._active_rollups[key] = acc
        acc.add_sample(book, ts_ms)

    def flush_rollups(self) -> int:
        to_write: list[BookRollup5m] = list(self._completed_rollups)
        self._completed_rollups.clear()
        for acc in self._active_rollups.values():
            if acc.sample_count > 0:
                to_write.append(acc.to_model())
        if not to_write:
            return 0
        return int(self.store.upsert_rollups(to_write))

    def flush_venue_health(self, mode_override: str | None = None) -> None:
        now_ms = _now_ms()
        mode_str = mode_override or self._mode
        k_hydrated = sum(1 for (v, _), bk in self._books.items() if v == VENUE_KRAKEN and bk.is_hydrated)
        n_hydrated = sum(1 for (v, _), bk in self._books.items() if v == VENUE_NDAX and bk.is_hydrated)

        self.store.upsert_venue_health(
            VenueHealthSnapshot(
                ts_ms=now_ms,
                venue=VENUE_KRAKEN,
                mode=f"{mode_str}_{'AUTH' if self._kraken_authenticated else 'PUBLIC'}",
                discovered_instruments=len(self._kraken_specs),
                hydrated_orderbooks=k_hydrated,
                ws_connected=self._kraken_ws_connected,
                authenticated=self._kraken_authenticated,
                frames_received=self._kraken_frames_rx,
                signals_emitted=self._kraken_signals_emitted,
                last_error=self._kraken_last_error,
            )
        )
        self.store.upsert_venue_health(
            VenueHealthSnapshot(
                ts_ms=now_ms,
                venue=VENUE_NDAX,
                mode=f"{mode_str}_{'AUTH' if self._ndax_authenticated else 'PUBLIC'}",
                discovered_instruments=len(self._ndax_specs),
                hydrated_orderbooks=n_hydrated,
                ws_connected=self._ndax_ws_connected,
                authenticated=self._ndax_authenticated,
                frames_received=self._ndax_frames_rx,
                signals_emitted=self._ndax_signals_emitted,
                last_error=self._ndax_last_error,
            )
        )

    # ------------------------------------------------------------------
    # Single-Shot Full-Universe Probe (`--probe-once`, <= 8s)
    # ------------------------------------------------------------------
    async def run_once_probe(self) -> dict[str, Any]:
        """Discovers full Kraken + NDAX catalogs, hydrates books, runs scan, and flushes telemetry."""
        t0 = time.perf_counter()
        self._mode = "PROBE"
        try:
            counts = await self.discover_universe()
            await asyncio.gather(
                self._probe_kraken_ws_burst(max_wait_sec=4.0),
                self._probe_ndax_ws_and_rest_burst(max_wait_sec=4.0),
            )
            evaluated = self.scan_all_books(persist=False)
            signals_recorded = 0
            best_edge_0ms: float | None = None
            for sig in evaluated:
                if best_edge_0ms is None or sig.net_edge_bps_0ms > best_edge_0ms:
                    best_edge_0ms = sig.net_edge_bps_0ms
                if sig.net_edge_bps_0ms >= SIGNAL_PERSIST_FLOOR_BPS:
                    if self._persist_signal(sig):
                        signals_recorded += 1

            self.flush_rollups()
            self.flush_venue_health(mode_override="PROBE_OK")

            k_hyd = sum(1 for (v, _), bk in self._books.items() if v == VENUE_KRAKEN and bk.is_hydrated)
            n_hyd = sum(1 for (v, _), bk in self._books.items() if v == VENUE_NDAX and bk.is_hydrated)
            return {
                "kraken_cad_pairs": counts["kraken_cad_pairs"],
                "kraken_synth_pairs": counts["kraken_synth_pairs"],
                "ndax_cad_pairs": counts["ndax_cad_pairs"],
                "direct_overlaps": counts["direct_overlaps"],
                "synthetic_overlaps": counts["synthetic_overlaps"],
                "triangular_overlaps": len(self.triangular_overlap_bases()),
                "hydrated_books": k_hyd + n_hyd,
                "kraken_hydrated_books": k_hyd,
                "ndax_hydrated_books": n_hyd,
                "candidates_evaluated": len(evaluated),
                "signals_recorded": signals_recorded,
                "best_net_edge_bps_0ms": round(best_edge_0ms, 4) if best_edge_0ms is not None else -999.0,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            }
        finally:
            await self._close_http_session()

    async def _probe_kraken_ws_burst(self, max_wait_sec: float = 4.0) -> None:
        ws_symbols = sorted({spec.ws_symbol for spec in self._kraken_specs.values()})
        if not ws_symbols:
            return
        try:
            async with _open_websocket(KRAKEN_WS_V2_URL) as ws:
                self._kraken_ws_connected = True
                for idx in range(0, len(ws_symbols), 30):
                    batch = ws_symbols[idx : idx + 30]
                    sub_msg = _json_dumps(
                        {
                            "method": "subscribe",
                            "params": {"channel": "book", "symbol": batch, "depth": MAX_BOOK_LEVELS},
                        }
                    )
                    await ws.send(sub_msg)
                deadline = time.perf_counter() + max_wait_sec
                snapshots_rx = 0
                grace_deadline: float | None = None
                while time.perf_counter() < deadline:
                    effective_end = deadline if grace_deadline is None else min(deadline, grace_deadline)
                    rem = effective_end - time.perf_counter()
                    if rem <= 0.0:
                        break
                    try:
                        raw_frame = await asyncio.wait_for(ws.recv(), timeout=min(rem, 0.8))
                    except asyncio.TimeoutError:
                        if snapshots_rx >= max(1, len(ws_symbols) - 3):
                            break
                        continue
                    self._kraken_frames_rx += 1
                    obj = _json_loads(raw_frame)
                    if isinstance(obj, dict) and obj.get("channel") == "book":
                        mtype = str(obj.get("type") or "update")
                        data_rows = obj.get("data") or ()
                        if mtype == "snapshot":
                            snapshots_rx += len(data_rows)
                            if grace_deadline is None and snapshots_rx >= max(1, len(ws_symbols) - 2):
                                grace_deadline = time.perf_counter() + 0.30
                        self.apply_kraken_ws_book(mtype, data_rows)
        except Exception as exc:
            self._kraken_last_error = f"Kraken WS probe warning: {exc}"
            # Fallback to REST /0/public/Depth for core CAD pairs if WS was unreachable
            sem = asyncio.Semaphore(4)

            async def _rest_one(pid: str) -> None:
                async with sem:
                    try:
                        await self.fetch_kraken_depth_snapshot(pid)
                    except Exception:
                        pass

            await asyncio.gather(*(_rest_one(spec.instrument_id) for spec in self._kraken_cad_by_base.values()))
        finally:
            self._kraken_ws_connected = False

    async def _probe_ndax_ws_and_rest_burst(self, max_wait_sec: float = 4.0) -> None:
        specs = list(self._ndax_specs.values())
        if not specs:
            return
        seq_to_inst: dict[int, int] = {}
        replied_insts: set[int] = set()
        try:
            async with _open_websocket(NDAX_WS_URL) as ws:
                self._ndax_ws_connected = True
                for idx, spec in enumerate(specs):
                    seq = (idx + 1) * 2
                    seq_to_inst[seq] = spec.ndax_instrument_id
                    frame = _json_dumps(
                        {
                            "m": 0,
                            "i": seq,
                            "n": "SubscribeLevel2",
                            "o": _json_dumps(
                                {"OMSId": 1, "InstrumentId": spec.ndax_instrument_id, "Depth": MAX_BOOK_LEVELS}
                            ),
                        }
                    )
                    await ws.send(frame)

                deadline = time.perf_counter() + max_wait_sec
                grace_deadline: float | None = None
                while time.perf_counter() < deadline:
                    effective_end = deadline if grace_deadline is None else min(deadline, grace_deadline)
                    rem = effective_end - time.perf_counter()
                    if rem <= 0.0:
                        break
                    try:
                        raw_frame = await asyncio.wait_for(ws.recv(), timeout=min(rem, 0.8))
                    except asyncio.TimeoutError:
                        if len(replied_insts) >= len(specs):
                            break
                        continue
                    self._ndax_frames_rx += 1
                    obj = _json_loads(raw_frame)
                    if not isinstance(obj, dict):
                        continue
                    name = str(obj.get("n") or "")
                    seq_i = int(obj.get("i") or 0)
                    inner_raw = obj.get("o")
                    rows = _json_loads(inner_raw) if isinstance(inner_raw, str) and inner_raw else inner_raw
                    if name == "SubscribeLevel2":
                        fb_id = seq_to_inst.get(seq_i, 0)
                        if fb_id > 0:
                            replied_insts.add(fb_id)
                        if grace_deadline is None and len(replied_insts) >= len(specs):
                            grace_deadline = time.perf_counter() + 0.30
                        if isinstance(rows, list) and rows:
                            self.apply_ndax_l2_rows(rows, is_snapshot=True, fallback_instrument_id=fb_id)
                    elif name == "Level2UpdateEvent" and isinstance(rows, list) and rows:
                        self.apply_ndax_l2_rows(rows, is_snapshot=False)
        except Exception as exc:
            self._ndax_last_error = f"NDAX WS probe warning: {exc}"
        finally:
            self._ndax_ws_connected = False

        # Hydrate any missed NDAX instruments via REST /AP/GetL2Snapshot
        missing = [sp.ndax_instrument_id for sp in specs if sp.ndax_instrument_id not in replied_insts]
        if missing:
            sem = asyncio.Semaphore(8)

            async def _fetch_missing(iid: int) -> None:
                async with sem:
                    try:
                        await self.fetch_ndax_l2_snapshot(iid)
                    except Exception:
                        pass

            await asyncio.gather(*(_fetch_missing(iid) for iid in missing))

    # ------------------------------------------------------------------
    # Continuous Streaming Daemon (`run_forever`)
    # ------------------------------------------------------------------
    async def run_forever(self, stop_event: asyncio.Event) -> None:
        """Streams Kraken v2 + NDAX WSGateway continuously with deferred survival re-checks."""
        self._mode = "LIVE_WS"
        try:
            await self.discover_universe()
        except Exception as exc:
            self._kraken_last_error = f"Startup discovery warning: {exc}"
            self._ndax_last_error = f"Startup discovery warning: {exc}"

        self.flush_venue_health()
        tasks = [
            asyncio.create_task(self._kraken_ws_forever(stop_event), name="ca-crypto-kraken-ws"),
            asyncio.create_task(self._ndax_ws_forever(stop_event), name="ca-crypto-ndax-ws"),
            asyncio.create_task(self._maintenance_forever(stop_event), name="ca-crypto-maint"),
        ]
        try:
            await stop_event.wait()
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if self._deferred_tasks:
                await asyncio.wait(self._deferred_tasks, timeout=0.35)
            self._kraken_ws_connected = False
            self._ndax_ws_connected = False
            self._mode = "STOPPED"
            try:
                self.flush_rollups()
                self.flush_venue_health(mode_override="STOPPED")
            except Exception:
                pass
            await self._close_http_session()

    async def _kraken_ws_forever(self, stop_event: asyncio.Event) -> None:
        backoff = 1.0
        while not stop_event.is_set():
            if not self._kraken_specs:
                try:
                    await self.discover_universe()
                except Exception as exc:
                    self._kraken_last_error = str(exc)
            ws_symbols = sorted({spec.ws_symbol for spec in self._kraken_specs.values()})
            if not ws_symbols:
                await self._sleep_or_stop(stop_event, 5.0)
                continue

            try:
                async with _open_websocket(KRAKEN_WS_V2_URL) as ws:
                    self._kraken_ws_connected = True
                    self._kraken_last_error = ""
                    backoff = 1.0
                    for idx in range(0, len(ws_symbols), 30):
                        batch = ws_symbols[idx : idx + 30]
                        await ws.send(
                            _json_dumps(
                                {
                                    "method": "subscribe",
                                    "params": {"channel": "book", "symbol": batch, "depth": MAX_BOOK_LEVELS},
                                }
                            )
                        )
                    self.flush_venue_health()
                    last_ping = time.monotonic()

                    while not stop_event.is_set():
                        try:
                            raw_frame = await asyncio.wait_for(ws.recv(), timeout=10.0)
                        except asyncio.TimeoutError:
                            if (time.monotonic() - last_ping) >= 18.0:
                                await ws.send(_json_dumps({"method": "ping"}))
                                last_ping = time.monotonic()
                            continue

                        self._kraken_frames_rx += 1
                        obj = _json_loads(raw_frame)
                        if isinstance(obj, dict) and obj.get("channel") == "book":
                            mtype = str(obj.get("type") or "update")
                            touched = self.apply_kraken_ws_book(mtype, obj.get("data") or ())
                            if touched:
                                self._on_live_bases_touched(touched, live_deferred=(mtype == "update"))

                        if (time.monotonic() - last_ping) >= 20.0:
                            await ws.send(_json_dumps({"method": "ping"}))
                            last_ping = time.monotonic()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._kraken_ws_connected = False
                self._kraken_last_error = f"{type(exc).__name__}: {exc}"
                await self._sleep_or_stop(stop_event, backoff + random.uniform(0.1, 0.8))
                backoff = min(15.0, backoff * 1.8)
            finally:
                self._kraken_ws_connected = False

    async def _ndax_ws_forever(self, stop_event: asyncio.Event) -> None:
        backoff = 1.0
        while not stop_event.is_set():
            specs = list(self._ndax_specs.values())
            if not specs:
                try:
                    await self.discover_universe()
                    specs = list(self._ndax_specs.values())
                except Exception as exc:
                    self._ndax_last_error = str(exc)
            if not specs:
                await self._sleep_or_stop(stop_event, 5.0)
                continue

            seq_counter = 2
            seq_to_inst: dict[int, int] = {}
            try:
                async with _open_websocket(NDAX_WS_URL) as ws:
                    self._ndax_ws_connected = True
                    self._ndax_last_error = ""
                    backoff = 1.0
                    for spec in specs:
                        seq = seq_counter
                        seq_counter += 2
                        seq_to_inst[seq] = spec.ndax_instrument_id
                        await ws.send(
                            _json_dumps(
                                {
                                    "m": 0,
                                    "i": seq,
                                    "n": "SubscribeLevel2",
                                    "o": _json_dumps(
                                        {
                                            "OMSId": 1,
                                            "InstrumentId": spec.ndax_instrument_id,
                                            "Depth": MAX_BOOK_LEVELS,
                                        }
                                    ),
                                }
                            )
                        )
                    self.flush_venue_health()
                    last_ping = time.monotonic()

                    while not stop_event.is_set():
                        try:
                            raw_frame = await asyncio.wait_for(ws.recv(), timeout=10.0)
                        except asyncio.TimeoutError:
                            if (time.monotonic() - last_ping) >= 18.0:
                                seq_counter += 2
                                await ws.send(_json_dumps({"m": 0, "i": seq_counter, "n": "Ping", "o": "{}"}))
                                last_ping = time.monotonic()
                            continue

                        self._ndax_frames_rx += 1
                        obj = _json_loads(raw_frame)
                        if not isinstance(obj, dict):
                            continue
                        name = str(obj.get("n") or "")
                        seq_i = int(obj.get("i") or 0)
                        inner_raw = obj.get("o")
                        rows = _json_loads(inner_raw) if isinstance(inner_raw, str) and inner_raw else inner_raw
                        if name == "SubscribeLevel2" and isinstance(rows, list) and rows:
                            fb_id = seq_to_inst.get(seq_i, 0)
                            touched = self.apply_ndax_l2_rows(rows, is_snapshot=True, fallback_instrument_id=fb_id)
                            if touched:
                                self._on_live_bases_touched(touched, live_deferred=False)
                        elif name == "Level2UpdateEvent" and isinstance(rows, list) and rows:
                            touched = self.apply_ndax_l2_rows(rows, is_snapshot=False)
                            if touched:
                                self._on_live_bases_touched(touched, live_deferred=True)

                        if (time.monotonic() - last_ping) >= 20.0:
                            seq_counter += 2
                            await ws.send(_json_dumps({"m": 0, "i": seq_counter, "n": "Ping", "o": "{}"}))
                            last_ping = time.monotonic()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._ndax_ws_connected = False
                self._ndax_last_error = f"{type(exc).__name__}: {exc}"
                await self._sleep_or_stop(stop_event, backoff + random.uniform(0.1, 0.8))
                backoff = min(15.0, backoff * 1.8)
            finally:
                self._ndax_ws_connected = False

    async def _maintenance_forever(self, stop_event: asyncio.Event) -> None:
        last_health = time.monotonic()
        last_rollup = time.monotonic()
        last_catalog = time.monotonic()
        while not stop_event.is_set():
            await self._sleep_or_stop(stop_event, 5.0)
            if stop_event.is_set():
                break
            now_m = time.monotonic()
            if (now_m - last_health) >= 15.0:
                try:
                    self._ndax_authenticated = bool(
                        self.env_cfg.get("NDAX_READONLY_API_KEY") and self.env_cfg.get("NDAX_READONLY_HMAC")
                    )
                    if not self._kraken_authenticated and (
                        self.env_cfg.get("KRAKEN_CA_READONLY_KEY") and self.env_cfg.get("KRAKEN_CA_READONLY_HMAC")
                    ):
                        await self._maybe_apply_kraken_readonly_fee_tier()
                    self.flush_venue_health()
                except Exception as exc:
                    self._kraken_last_error = f"Health flush error: {exc}"
                last_health = now_m
            if (now_m - last_rollup) >= 60.0:
                try:
                    self.flush_rollups()
                except Exception as exc:
                    self._ndax_last_error = f"Rollup flush error: {exc}"
                last_rollup = now_m
            if (now_m - last_catalog) >= 900.0:
                try:
                    await self.discover_universe()
                except Exception:
                    pass
                last_catalog = now_m

    @staticmethod
    async def _sleep_or_stop(stop_event: asyncio.Event, delay_sec: float) -> None:
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=max(0.05, delay_sec))
        except asyncio.TimeoutError:
            pass

    # ------------------------------------------------------------------
    # Live RAM Summary (`get_live_state_summary`)
    # ------------------------------------------------------------------
    def get_live_state_summary(self) -> dict[str, Any]:
        """Returns live orderbook counts, WS states, fee modes, and top current spreads/edges in RAM."""
        k_books = [bk for (v, _), bk in self._books.items() if v == VENUE_KRAKEN and bk.is_hydrated]
        n_books = [bk for (v, _), bk in self._books.items() if v == VENUE_NDAX and bk.is_hydrated]

        tightest_spreads = sorted(
            (
                {
                    "venue": bk.venue,
                    "instrument_id": bk.instrument_id,
                    "best_bid": bk.bids[0][0],
                    "best_ask": bk.asks[0][0],
                    "spread_bps": round(bk.spread_bps, 3),
                    "top_bid_quote": round(bk.bids[0][0] * bk.bids[0][1], 2),
                    "top_ask_quote": round(bk.asks[0][0] * bk.asks[0][1], 2),
                }
                for bk in (*k_books, *n_books)
            ),
            key=lambda x: x["spread_bps"],
        )[:15]

        top_edges = sorted(
            (
                {
                    "ts_ms": sig.ts_ms,
                    "strategy_code": sig.strategy_code,
                    "symbol_or_event": sig.symbol_or_event,
                    "leg_summary": sig.leg_summary,
                    "clip_notional": sig.clip_notional,
                    "gross_edge_bps": sig.gross_edge_bps,
                    "fee_bps": sig.fee_bps,
                    "net_edge_bps_0ms": sig.net_edge_bps_0ms,
                    "net_edge_bps_50ms": sig.net_edge_bps_50ms,
                    "net_edge_bps_150ms": sig.net_edge_bps_150ms,
                    "net_profit_0ms": sig.net_profit_0ms,
                    "net_profit_50ms": sig.net_profit_50ms,
                }
                for sig in self._latest_best_edges.values()
            ),
            key=lambda x: x["net_edge_bps_0ms"],
            reverse=True,
        )[:20]

        now_ms = _now_ms()
        return {
            "engine": ENGINE_NAME,
            "mode": self._mode,
            "venues": {
                VENUE_KRAKEN: {
                    "ts_ms": now_ms,
                    "mode": f"{self._mode}_{'AUTH' if self._kraken_authenticated else 'PUBLIC'}",
                    "discovered_instruments": len(self._kraken_specs),
                    "cad_pairs": len(self._kraken_cad_by_base),
                    "fx_synth_pairs": len(self._kraken_fx_by_base_quote),
                    "hydrated_orderbooks": len(k_books),
                    "ws_connected": self._kraken_ws_connected,
                    "authenticated": self._kraken_authenticated,
                    "fee_mode": self._kraken_fee_mode,
                    "frames_received": self._kraken_frames_rx,
                    "signals_emitted": self._kraken_signals_emitted,
                    "last_error": self._kraken_last_error,
                },
                VENUE_NDAX: {
                    "ts_ms": now_ms,
                    "mode": f"{self._mode}_{'AUTH' if self._ndax_authenticated else 'PUBLIC'}",
                    "discovered_instruments": len(self._ndax_specs),
                    "cad_pairs": len(self._ndax_by_base),
                    "hydrated_orderbooks": len(n_books),
                    "ws_connected": self._ndax_ws_connected,
                    "authenticated": self._ndax_authenticated,
                    "fee_mode": self._ndax_fee_mode,
                    "frames_received": self._ndax_frames_rx,
                    "signals_emitted": self._ndax_signals_emitted,
                    "last_error": self._ndax_last_error,
                },
            },
            "overlaps": {
                "direct_cad_overlaps": len(self.direct_overlap_bases()),
                "synthetic_fx_overlaps": len(self.synthetic_overlap_bases()),
                "intra_kraken_triangular_overlaps": len(self.triangular_overlap_bases()),
            },
            "top_current_edges": top_edges,
            "tightest_spreads": tightest_spreads,
        }


__all__ = [
    "CLIP_SIZES_CAD",
    "CanadianCryptoArbEngine",
    "InstrumentSpec",
    "MAX_BOOK_LEVELS",
    "OrderBookL2",
    "SIGNAL_PERSIST_FLOOR_BPS",
    "STRATEGY_DIRECT_CAD",
    "STRATEGY_SYNTH_FX_CAD",
    "STRATEGY_TRIANGULAR_CAD",
    "USER_AGENT",
    "VENUE_KRAKEN",
    "VENUE_NDAX",
    "default_kraken_fees_bps",
    "normalize_asset_symbol",
    "parse_pair_symbols",
    "walk_asks_for_base",
    "walk_asks_for_quote",
    "walk_bids_for_base",
]
