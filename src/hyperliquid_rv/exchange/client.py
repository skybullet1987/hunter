"""Hyperliquid REST InfoClient, rate limiter, and testnet-gated ExchangeClient."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import random
import struct
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Protocol, Sequence

from src.hyperliquid_rv.exchange.specs import (
    AssetSpec,
    ExchangeSpecsRegistry,
    quantize_price,
    quantize_size,
    validate_order,
)


MAINNET_API_URL: str = "https://api.hyperliquid.xyz"
TESTNET_API_URL: str = "https://api.hyperliquid-testnet.xyz"

_TRANSIENT_HTTP_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
_TRANSIENT_MARKERS: tuple[str, ...] = (
    "cloudflare",
    "cloudfront",
    "eof occurred",
    "timed out",
    "temporarily unavailable",
    "connection reset",
)

_WEIGHT_2_ENDPOINTS: frozenset[str] = frozenset(
    {
        "l2Book",
        "allMids",
        "clearinghouseState",
        "orderStatus",
        "spotClearinghouseState",
        "exchangeStatus",
    }
)
_WEIGHT_60_ENDPOINTS: frozenset[str] = frozenset({"userRole"})
_PAGINATED_20_ENDPOINTS: frozenset[str] = frozenset(
    {
        "userFills",
        "userFillsByTime",
        "recentTrades",
        "historicalOrders",
        "fundingHistory",
        "userFunding",
        "nonUserFundingUpdates",
        "twapHistory",
        "userTwapSliceFills",
        "userTwapSliceFillsByTime",
        "delegatorHistory",
        "delegatorRewards",
        "validatorStats",
    }
)


try:
    import aiohttp as _aiohttp_mod  # type: ignore[import-not-found]
    import asyncio as _asyncio_mod

    AIOHTTP_AVAILABLE: bool = bool(
        hasattr(_aiohttp_mod, "__version__")
        and _asyncio_mod.iscoroutinefunction(
            getattr(getattr(_aiohttp_mod, "ClientSession", None), "post", None)
        )
    )
except ImportError:
    _aiohttp_mod = None  # type: ignore[assignment]
    AIOHTTP_AVAILABLE = False

try:
    import orjson as _orjson_mod  # type: ignore[import-not-found]

    ORJSON_AVAILABLE: bool = bool(
        hasattr(_orjson_mod, "__version__") and callable(getattr(_orjson_mod, "loads", None))
    )
except ImportError:
    _orjson_mod = None  # type: ignore[assignment]
    ORJSON_AVAILABLE = False


class HyperliquidApiError(RuntimeError):
    """Raised on Hyperliquid REST or Exchange API errors."""

    def __init__(self, status_code: int, message: str, payload: Any = None) -> None:
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = int(status_code)
        self.message = str(message)
        self.payload = payload


class RateLimitExceededError(HyperliquidApiError):
    """Raised when rate-limit retries are exhausted or local budget times out."""


class LiveTradingDisabledError(PermissionError):
    """Raised when mainnet /exchange routing or live trading is attempted while disabled."""


class SigningUnavailableError(RuntimeError):
    """Raised when an Exchange action requires signing but no signer/key is available."""


def _json_loads(raw: bytes) -> Any:
    if ORJSON_AVAILABLE and _orjson_mod is not None:
        return _orjson_mod.loads(raw)
    return json.loads(raw.decode("utf-8"))


def _json_dumps_bytes(obj: Any) -> bytes:
    if ORJSON_AVAILABLE and _orjson_mod is not None:
        return _orjson_mod.dumps(obj)
    return json.dumps(obj, separators=(",", ":")).encode("utf-8")


def estimate_info_weight(info_type: str) -> int:
    if info_type in _WEIGHT_2_ENDPOINTS:
        return 2
    if info_type in _WEIGHT_60_ENDPOINTS:
        return 60
    return 20


def compute_extra_pagination_weight(info_type: str, resp: Any) -> int:
    if not isinstance(resp, list):
        return 0
    if info_type == "candleSnapshot":
        return len(resp) // 60
    if info_type in _PAGINATED_20_ENDPOINTS:
        return len(resp) // 20
    return 0


def estimate_exchange_weight(batch_len: int = 1) -> int:
    return 1 + (max(0, int(batch_len)) // 40)


class TokenBucketRateLimiter:
    """Thread-safe token bucket enforcing Hyperliquid's 1,200 wt/min IP budget."""

    def __init__(
        self,
        capacity: float = 1200.0,
        refill_per_sec: float = 20.0,
        safety_factor: float = 0.90,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if capacity <= 0 or refill_per_sec <= 0 or not (0.0 < safety_factor <= 1.0):
            raise ValueError("Invalid TokenBucketRateLimiter parameters")
        self.raw_capacity = float(capacity)
        self.safety_factor = float(safety_factor)
        self.capacity = float(capacity) * self.safety_factor
        self.refill_per_sec = float(refill_per_sec) * self.safety_factor
        self._clock = clock
        self._sleeper = sleeper
        self._tokens = self.capacity
        self._last_ts = self._clock()
        self._lock = threading.Lock()

    def _refill_locked(self, now: float) -> None:
        elapsed = max(0.0, now - self._last_ts)
        if elapsed > 0.0:
            self._tokens = min(self.capacity, self._tokens + elapsed * self.refill_per_sec)
            self._last_ts = now

    def available_tokens(self) -> float:
        with self._lock:
            self._refill_locked(self._clock())
            return self._tokens

    def acquire(self, weight: int, blocking: bool = True, timeout: float = 30.0) -> bool:
        cost = float(max(0, weight))
        if cost <= 0.0:
            return True
        deadline = self._clock() + max(0.0, float(timeout))
        while True:
            with self._lock:
                now = self._clock()
                self._refill_locked(now)
                if self._tokens >= cost:
                    self._tokens -= cost
                    return True
                if not blocking or now >= deadline:
                    return False
                wait_sec = min((cost - self._tokens) / self.refill_per_sec, max(0.001, deadline - now))
            self._sleeper(max(0.001, wait_sec))

    def debit_extra(self, extra_weight: int) -> None:
        if extra_weight <= 0:
            return
        with self._lock:
            self._refill_locked(self._clock())
            self._tokens = max(-self.capacity, self._tokens - float(extra_weight))


def _clean_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for k, v in payload.items():
        if v is None:
            continue
        if k == "dex" and v == "":
            continue
        cleaned[k] = v
    return cleaned


class InfoClient:
    """Pure-Python stdlib Hyperliquid read-only /info client with pagination & rate limiting."""

    def __init__(
        self,
        base_url: str = MAINNET_API_URL,
        timeout_sec: float = 15.0,
        rate_limiter: Optional[TokenBucketRateLimiter] = None,
        max_retries: int = 4,
        base_retry_delay_sec: float = 1.0,
        transport: Optional[Callable[[str, dict[str, Any], float], tuple[int, dict[str, str], bytes]]] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_sec = float(timeout_sec)
        self.rate_limiter = rate_limiter or TokenBucketRateLimiter()
        self.max_retries = max(0, int(max_retries))
        self.base_retry_delay_sec = max(0.05, float(base_retry_delay_sec))
        self._transport = transport

    def _default_transport(
        self, url: str, payload: dict[str, Any], timeout_sec: float
    ) -> tuple[int, dict[str, str], bytes]:
        req = urllib.request.Request(
            url,
            data=_json_dumps_bytes(payload),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return int(resp.status), hdrs, resp.read()
        except urllib.error.HTTPError as err:
            hdrs = {k.lower(): v for k, v in (err.headers.items() if err.headers else [])}
            body = err.read() if err.fp is not None else str(err).encode("utf-8")
            return int(err.code), hdrs, body

    def _post_info(self, payload: Mapping[str, Any]) -> Any:
        cleaned = _clean_payload(payload)
        info_type = str(cleaned.get("type", ""))
        base_weight = estimate_info_weight(info_type)
        url = f"{self.base_url}/info"
        transport = self._transport or self._default_transport

        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            if not self.rate_limiter.acquire(base_weight, blocking=True, timeout=30.0):
                raise RateLimitExceededError(429, f"Local rate-limit timeout for {info_type}")

            try:
                status, headers, raw_body = transport(url, cleaned, self.timeout_sec)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_exc = exc
                if attempt >= self.max_retries:
                    raise HyperliquidApiError(0, f"Transport error for {info_type}: {exc}") from exc
                delay = self.base_retry_delay_sec * (2**attempt) + random.uniform(0.05, 0.25)
                time.sleep(delay)
                continue

            if status == 200:
                parsed = _json_loads(raw_body)
                extra = compute_extra_pagination_weight(info_type, parsed)
                if extra > 0:
                    self.rate_limiter.debit_extra(extra)
                return parsed

            text_body = raw_body.decode("utf-8", errors="replace")
            lower_body = text_body.lower()
            is_transient = status in _TRANSIENT_HTTP_CODES or any(
                m in lower_body for m in _TRANSIENT_MARKERS
            )
            if is_transient and attempt < self.max_retries:
                retry_after_raw = headers.get("retry-after")
                if retry_after_raw:
                    try:
                        delay = max(0.1, float(retry_after_raw))
                    except ValueError:
                        delay = self.base_retry_delay_sec * (2**attempt)
                else:
                    delay = self.base_retry_delay_sec * (2**attempt) + random.uniform(0.05, 0.35)
                time.sleep(delay)
                last_exc = HyperliquidApiError(status, text_body)
                continue

            if status == 429:
                raise RateLimitExceededError(status, text_body, payload=cleaned)
            raise HyperliquidApiError(status, text_body, payload=cleaned)

        raise HyperliquidApiError(0, f"Failed {info_type}: {last_exc}")

    def meta(self, dex: Optional[str] = None) -> dict[str, Any]:
        return dict(self._post_info({"type": "meta", "dex": dex}))

    def meta_and_asset_ctxs(
        self, dex: Optional[str] = None
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        resp = self._post_info({"type": "metaAndAssetCtxs", "dex": dex})
        return dict(resp[0]), [dict(x) for x in resp[1]]

    def spot_meta_and_asset_ctxs(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        resp = self._post_info({"type": "spotMetaAndAssetCtxs"})
        return dict(resp[0]), [dict(x) for x in resp[1]]

    def perp_dexs(self) -> list[Optional[dict[str, Any]]]:
        resp = self._post_info({"type": "perpDexs"})
        return [dict(x) if x is not None else None for x in resp]

    def load_specs(
        self,
        *,
        include_spot: bool = True,
        include_hip3: bool = False,
        user: Optional[str] = None,
    ) -> ExchangeSpecsRegistry:
        perp_meta = self.meta()
        spot_meta = self.spot_meta_and_asset_ctxs()[0] if include_spot else None
        perp_dexs_list: Optional[list[Optional[dict[str, Any]]]] = None
        hip3_metas: dict[str, dict[str, Any]] = {}
        if include_hip3:
            perp_dexs_list = self.perp_dexs()
            for dex_info in perp_dexs_list:
                if dex_info and dex_info.get("name"):
                    dex_name = str(dex_info["name"])
                    hip3_metas[dex_name] = self.meta(dex=dex_name)
        fees_payload = self.user_fees(user) if user else None
        return ExchangeSpecsRegistry.from_info_payloads(
            perp_meta=perp_meta,
            spot_meta=spot_meta,
            perp_dexs=perp_dexs_list,
            hip3_metas=hip3_metas if hip3_metas else None,
            user_fees=fees_payload,
        )

    def all_mids(self, dex: Optional[str] = None) -> dict[str, str]:
        resp = self._post_info({"type": "allMids", "dex": dex})
        return {str(k): str(v) for k, v in resp.items()}

    def l2_book(
        self,
        coin: str,
        n_sig_figs: Optional[int] = None,
        mantissa: Optional[int] = None,
    ) -> dict[str, Any]:
        return dict(
            self._post_info(
                {
                    "type": "l2Book",
                    "coin": coin,
                    "nSigFigs": n_sig_figs,
                    "mantissa": mantissa,
                }
            )
        )

    def candle_snapshot(
        self,
        coin: str,
        interval: str,
        start_time_ms: int,
        end_time_ms: int,
    ) -> list[dict[str, Any]]:
        resp = self._post_info(
            {
                "type": "candleSnapshot",
                "req": {
                    "coin": coin,
                    "interval": interval,
                    "startTime": int(start_time_ms),
                    "endTime": int(end_time_ms),
                },
            }
        )
        return [dict(x) for x in resp]

    def funding_history(
        self,
        coin: str,
        start_time_ms: int,
        end_time_ms: Optional[int] = None,
        *,
        paginate: bool = True,
        max_pages: int = 100,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        cursor = int(start_time_ms)
        for _ in range(max(1, int(max_pages))):
            page = self._post_info(
                {
                    "type": "fundingHistory",
                    "coin": coin,
                    "startTime": cursor,
                    "endTime": int(end_time_ms) if end_time_ms is not None else None,
                }
            )
            if not page:
                break
            results.extend(dict(row) for row in page)
            if not paginate or len(page) < 500:
                break
            last_t = int(page[-1]["time"])
            next_cursor = last_t + 1
            if next_cursor <= cursor:
                break
            if end_time_ms is not None and next_cursor > int(end_time_ms):
                break
            cursor = next_cursor
        return results

    def user_fees(self, user: str) -> dict[str, Any]:
        return dict(self._post_info({"type": "userFees", "user": user}))

    def user_rate_limit(self, user: str) -> dict[str, Any]:
        return dict(self._post_info({"type": "userRateLimit", "user": user}))

    def clearinghouse_state(self, user: str, dex: Optional[str] = None) -> dict[str, Any]:
        return dict(self._post_info({"type": "clearinghouseState", "user": user, "dex": dex}))

    def spot_clearinghouse_state(self, user: str) -> dict[str, Any]:
        return dict(self._post_info({"type": "spotClearinghouseState", "user": user}))

    def open_orders(self, user: str, dex: Optional[str] = None) -> list[dict[str, Any]]:
        resp = self._post_info({"type": "openOrders", "user": user, "dex": dex})
        return [dict(x) for x in resp]

    def frontend_open_orders(self, user: str, dex: Optional[str] = None) -> list[dict[str, Any]]:
        resp = self._post_info({"type": "frontendOpenOrders", "user": user, "dex": dex})
        return [dict(x) for x in resp]

    def order_status(self, user: str, oid: int | str) -> dict[str, Any]:
        return dict(self._post_info({"type": "orderStatus", "user": user, "oid": oid}))

    def user_fills_by_time(
        self,
        user: str,
        start_time_ms: int,
        end_time_ms: Optional[int] = None,
        *,
        aggregate_by_time: bool = False,
        paginate: bool = True,
        max_pages: int = 20,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        seen_keys: set[tuple[Any, Any, Any]] = set()
        cursor = int(start_time_ms)
        for _ in range(max(1, int(max_pages))):
            page = self._post_info(
                {
                    "type": "userFillsByTime",
                    "user": user,
                    "startTime": cursor,
                    "endTime": int(end_time_ms) if end_time_ms is not None else None,
                    "aggregateByTime": bool(aggregate_by_time),
                }
            )
            if not page:
                break
            added = 0
            for row in page:
                dedup_key = (row.get("tid"), row.get("oid"), row.get("hash"))
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
                results.append(dict(row))
                added += 1
            if not paginate or len(page) < 2000:
                break
            last_t = int(page[-1]["time"])
            if last_t > cursor:
                next_cursor = last_t
            elif last_t == cursor and added > 0:
                next_cursor = last_t + 1
            else:
                break
            if end_time_ms is not None and next_cursor > int(end_time_ms):
                break
            cursor = next_cursor
        return results

    def user_funding(
        self,
        user: str,
        start_time_ms: int,
        end_time_ms: Optional[int] = None,
        *,
        paginate: bool = True,
        max_pages: int = 50,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        cursor = int(start_time_ms)
        for _ in range(max(1, int(max_pages))):
            page = self._post_info(
                {
                    "type": "userFunding",
                    "user": user,
                    "startTime": cursor,
                    "endTime": int(end_time_ms) if end_time_ms is not None else None,
                }
            )
            if not page:
                break
            results.extend(dict(row) for row in page)
            if not paginate or len(page) < 500:
                break
            last_t = int(page[-1]["time"])
            next_cursor = last_t + 1
            if next_cursor <= cursor:
                break
            if end_time_ms is not None and next_cursor > int(end_time_ms):
                break
            cursor = next_cursor
        return results


class AsyncInfoClient:
    """Optional aiohttp + orjson async InfoClient adapter for .venv collectors."""

    def __init__(
        self,
        base_url: str = MAINNET_API_URL,
        timeout_sec: float = 15.0,
        rate_limiter: Optional[TokenBucketRateLimiter] = None,
    ) -> None:
        if not AIOHTTP_AVAILABLE or _aiohttp_mod is None:
            raise RuntimeError("AsyncInfoClient requires real aiohttp installed in the active environment")
        self.base_url = base_url.rstrip("/")
        self.timeout_sec = float(timeout_sec)
        self.rate_limiter = rate_limiter or TokenBucketRateLimiter()
        self._session: Any = None

    async def __aenter__(self) -> AsyncInfoClient:
        timeout = _aiohttp_mod.ClientTimeout(total=self.timeout_sec)
        self._session = _aiohttp_mod.ClientSession(timeout=timeout)
        return self

    async def __aexit__(self, *args: Any) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None

    async def post_info(self, payload: Mapping[str, Any], *, max_retries: int = 2) -> Any:
        if self._session is None:
            raise RuntimeError("AsyncInfoClient must be used inside 'async with'")
        cleaned = _clean_payload(payload)
        info_type = str(cleaned.get("type", ""))
        weight = estimate_info_weight(info_type)
        deadline = time.monotonic() + max(1.0, self.timeout_sec)
        for attempt in range(max(0, int(max_retries)) + 1):
            while not self.rate_limiter.acquire(weight, blocking=False):
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"AsyncInfoClient rate-limiter acquire timeout for {info_type}")
                await _asyncio_mod.sleep(0.05)
            try:
                async with self._session.post(
                    f"{self.base_url}/info",
                    data=_json_dumps_bytes(cleaned),
                    headers={"Content-Type": "application/json"},
                ) as resp:
                    raw = await resp.read()
                    if resp.status != 200:
                        err = HyperliquidApiError(resp.status, raw.decode("utf-8", errors="replace"), payload=cleaned)
                        if resp.status in _TRANSIENT_HTTP_CODES and attempt < max_retries:
                            retry_after = float(resp.headers.get("Retry-After", 0) or 0) if getattr(resp, "headers", None) else 0.0
                            delay = max(retry_after, min(1.0, 0.05 * (2 ** attempt)))
                            await _asyncio_mod.sleep(delay)
                            continue
                        raise err
                    parsed = _json_loads(raw)
                    extra = compute_extra_pagination_weight(info_type, parsed)
                    if extra > 0:
                        self.rate_limiter.debit_extra(extra)
                    return parsed
            except _asyncio_mod.TimeoutError:
                if attempt < max_retries:
                    await _asyncio_mod.sleep(min(1.0, 0.05 * (2 ** attempt)))
                    continue
                raise


# ---------------------------------------------------------------------------
# Pure-Python Keccak-256 & Deterministic MessagePack for Hyperliquid L1 Action
# ---------------------------------------------------------------------------

_KECCAK_RC: tuple[int, ...] = (
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
)
_KECCAK_ROT: tuple[tuple[int, ...], ...] = (
    (0, 36, 3, 41, 18),
    (1, 44, 10, 45, 2),
    (62, 6, 43, 15, 61),
    (28, 55, 25, 21, 56),
    (27, 20, 39, 8, 14),
)
_MASK64 = 0xFFFFFFFFFFFFFFFF


def _rot64(x: int, n: int) -> int:
    n %= 64
    return ((x << n) | (x >> (64 - n))) & _MASK64


def keccak_256(data: bytes) -> bytes:
    """Pure-Python Keccak-256 (Ethereum/EIP-712 padding 0x01, rate=136 bytes)."""
    rate = 136
    padded = bytearray(data)
    padded.append(0x01)
    while len(padded) % rate != 0:
        padded.append(0x00)
    padded[-1] |= 0x80

    state = [[0] * 5 for _ in range(5)]
    for offset in range(0, len(padded), rate):
        block = padded[offset : offset + rate]
        for i in range(rate // 8):
            lane = int.from_bytes(block[i * 8 : (i + 1) * 8], "little")
            state[i % 5][i // 5] ^= lane

        for rc in _KECCAK_RC:
            c = [state[x][0] ^ state[x][1] ^ state[x][2] ^ state[x][3] ^ state[x][4] for x in range(5)]
            d = [c[(x - 1) % 5] ^ _rot64(c[(x + 1) % 5], 1) for x in range(5)]
            for x in range(5):
                for y in range(5):
                    state[x][y] ^= d[x]
            b = [[0] * 5 for _ in range(5)]
            for x in range(5):
                for y in range(5):
                    b[y][(2 * x + 3 * y) % 5] = _rot64(state[x][y], _KECCAK_ROT[x][y])
            for x in range(5):
                for y in range(5):
                    state[x][y] = b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y])
            state[0][0] ^= rc

    out = bytearray()
    for i in range(4):
        out.extend(state[i % 5][i // 5].to_bytes(8, "little"))
    return bytes(out)


def encode_msgpack(obj: Any) -> bytes:
    """Minimal deterministic pure-Python MessagePack encoder preserving dict insertion order."""
    out = bytearray()

    def _pack(val: Any) -> None:
        if val is None:
            out.append(0xC0)
        elif isinstance(val, bool):
            out.append(0xC3 if val else 0xC2)
        elif isinstance(val, int):
            if 0 <= val <= 0x7F:
                out.append(val)
            elif -32 <= val < 0:
                out.append(val & 0xFF)
            elif 0 <= val <= 0xFF:
                out.extend((0xCC, val))
            elif 0 <= val <= 0xFFFF:
                out.append(0xCD)
                out.extend(struct.pack(">H", val))
            elif 0 <= val <= 0xFFFFFFFF:
                out.append(0xCE)
                out.extend(struct.pack(">I", val))
            elif 0 <= val <= 0xFFFFFFFFFFFFFFFF:
                out.append(0xCF)
                out.extend(struct.pack(">Q", val))
            elif -128 <= val < 0:
                out.append(0xD0)
                out.extend(struct.pack(">b", val))
            elif -32768 <= val < 0:
                out.append(0xD1)
                out.extend(struct.pack(">h", val))
            elif -2147483648 <= val < 0:
                out.append(0xD2)
                out.extend(struct.pack(">i", val))
            elif -9223372036854775808 <= val < 0:
                out.append(0xD3)
                out.extend(struct.pack(">q", val))
            else:
                raise ValueError(f"Integer out of MessagePack 64-bit range: {val}")
        elif isinstance(val, float):
            out.append(0xCB)
            out.extend(struct.pack(">d", val))
        elif isinstance(val, str):
            raw = val.encode("utf-8")
            n = len(raw)
            if n <= 31:
                out.append(0xA0 | n)
            elif n <= 0xFF:
                out.extend((0xD9, n))
            elif n <= 0xFFFF:
                out.append(0xDA)
                out.extend(struct.pack(">H", n))
            else:
                out.append(0xDB)
                out.extend(struct.pack(">I", n))
            out.extend(raw)
        elif isinstance(val, (bytes, bytearray)):
            raw = bytes(val)
            n = len(raw)
            if n <= 0xFF:
                out.extend((0xC4, n))
            elif n <= 0xFFFF:
                out.append(0xC5)
                out.extend(struct.pack(">H", n))
            else:
                out.append(0xC6)
                out.extend(struct.pack(">I", n))
            out.extend(raw)
        elif isinstance(val, (list, tuple)):
            n = len(val)
            if n <= 15:
                out.append(0x90 | n)
            elif n <= 0xFFFF:
                out.append(0xDC)
                out.extend(struct.pack(">H", n))
            else:
                out.append(0xDD)
                out.extend(struct.pack(">I", n))
            for item in val:
                _pack(item)
        elif isinstance(val, Mapping):
            n = len(val)
            if n <= 15:
                out.append(0x80 | n)
            elif n <= 0xFFFF:
                out.append(0xDE)
                out.extend(struct.pack(">H", n))
            else:
                out.append(0xDF)
                out.extend(struct.pack(">I", n))
            for k, v in val.items():
                _pack(k)
                _pack(v)
        else:
            raise TypeError(f"Unsupported type for MessagePack encoding: {type(val)!r}")

    _pack(obj)
    return bytes(out)


def make_cloid(seed: str) -> str:
    """Create a deterministic 128-bit hex client order ID ('0x' + 32 hex chars)."""
    return "0x" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:32]


class NonceManager:
    """Thread-safe strictly monotonic millisecond nonce generator."""

    def __init__(self, clock_ms: Optional[Callable[[], int]] = None) -> None:
        self._clock_ms = clock_ms or (lambda: int(time.time() * 1000))
        self._last_nonce: int = 0
        self._lock = threading.Lock()

    def next_nonce(self) -> int:
        with self._lock:
            now_ms = int(self._clock_ms())
            nonce = max(now_ms, self._last_nonce + 1)
            self._last_nonce = nonce
            return nonce


@dataclass(frozen=True)
class OrderWireRequest:
    asset: int
    is_buy: bool
    limit_px: str
    sz: str
    reduce_only: bool
    order_type: dict[str, Any]
    cloid: Optional[str] = None

    def to_wire_dict(self) -> dict[str, Any]:
        wire: dict[str, Any] = {
            "a": int(self.asset),
            "b": bool(self.is_buy),
            "p": str(self.limit_px),
            "s": str(self.sz),
            "r": bool(self.reduce_only),
            "t": self.order_type,
        }
        if self.cloid is not None:
            wire["c"] = str(self.cloid)
        return wire


def build_order_action(
    orders: Sequence[OrderWireRequest],
    grouping: str = "na",
    builder: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Build canonical key-ordered Hyperliquid order action."""
    action: dict[str, Any] = {
        "type": "order",
        "orders": [o.to_wire_dict() for o in orders],
        "grouping": str(grouping),
    }
    if builder is not None:
        action["builder"] = builder
    return action


def _validate_eth_address_bytes(addr: str, label: str = "vault_address") -> bytes:
    if not isinstance(addr, str) or not addr.startswith(("0x", "0X")) or len(addr) != 42:
        raise ValueError(
            f"{label} must be '0x' followed by 40 hex characters (20 bytes), got {addr!r}"
        )
    try:
        raw = bytes.fromhex(addr[2:])
    except ValueError as exc:
        raise ValueError(f"{label} contains invalid hex characters: {addr!r}") from exc
    if len(raw) != 20:
        raise ValueError(f"{label} must decode to 20 bytes, got {len(raw)}")
    return raw


def build_phantom_agent_digest(
    action: Mapping[str, Any],
    nonce_ms: int,
    *,
    is_mainnet: bool = False,
    vault_address: Optional[str] = None,
    expires_after_ms: Optional[int] = None,
    keccak_fn: Optional[Callable[[bytes], bytes]] = None,
) -> tuple[bytes, dict[str, Any]]:
    """Compute Hyperliquid L1 connectionId hash and EIP-712 PhantomAgent typed payload."""
    packed = bytearray(encode_msgpack(action))
    packed.extend(struct.pack(">Q", int(nonce_ms)))
    if vault_address is not None and vault_address != "":
        addr_bytes = _validate_eth_address_bytes(vault_address, label="vault_address")
        packed.append(0x01)
        packed.extend(addr_bytes)
    else:
        packed.append(0x00)
    if expires_after_ms is not None:
        packed.append(0x00)
        packed.extend(struct.pack(">Q", int(expires_after_ms)))

    hasher = keccak_fn or keccak_256
    connection_id = hasher(bytes(packed))
    if len(connection_id) != 32:
        raise ValueError(f"keccak_fn must return 32 bytes, got {len(connection_id)}")

    agent = {
        "source": "a" if is_mainnet else "b",
        "connectionId": "0x" + connection_id.hex(),
    }
    typed_data = {
        "types": {
            "EIP712Domain": [
                {"name": "name", "type": "string"},
                {"name": "version", "type": "string"},
                {"name": "chainId", "type": "uint256"},
                {"name": "verifyingContract", "type": "address"},
            ],
            "Agent": [
                {"name": "source", "type": "string"},
                {"name": "connectionId", "type": "bytes32"},
            ],
        },
        "domain": {
            "name": "Exchange",
            "version": "1",
            "chainId": 1337,
            "verifyingContract": "0x0000000000000000000000000000000000000000",
        },
        "primaryType": "Agent",
        "message": agent,
    }
    return connection_id, typed_data


class SignerProtocol(Protocol):
    def sign_l1_action(
        self,
        action: Mapping[str, Any],
        nonce_ms: int,
        *,
        is_mainnet: bool,
        vault_address: Optional[str],
        expires_after_ms: Optional[int],
    ) -> dict[str, Any]:
        """Return {'r': '0x...', 's': '0x...', 'v': int} EIP-712 signature."""


def resolve_testnet_env(env: Optional[Mapping[str, str]] = None) -> tuple[str, str]:
    """Read testnet account address and secret key using safe env names."""
    active_env = os.environ if env is None else env
    return (
        str(active_env.get("HL_TESTNET_ACCOUNT_ADDRESS", "")).strip(),
        str(active_env.get("HL_TESTNET_SECRET_KEY", "")).strip(),
    )


class ExchangeClient:
    """Strictly testnet-gated Hyperliquid /exchange client (never routes to mainnet while disabled)."""

    def __init__(
        self,
        specs: ExchangeSpecsRegistry,
        *,
        testnet: bool = True,
        live_trading_enabled: bool = False,
        account_address: Optional[str] = None,
        vault_address: Optional[str] = None,
        signer: Optional[SignerProtocol] = None,
        rate_limiter: Optional[TokenBucketRateLimiter] = None,
        info_client: Optional[InfoClient] = None,
        nonce_manager: Optional[NonceManager] = None,
        transport: Optional[Callable[[str, dict[str, Any], float], tuple[int, dict[str, str], bytes]]] = None,
        timeout_sec: float = 15.0,
    ) -> None:
        self.live_trading_enabled = bool(live_trading_enabled)
        self.testnet = bool(testnet)
        self._assert_testnet_gate()

        self.specs = specs
        self.base_url = TESTNET_API_URL
        self.source = "b"
        self.account_address = account_address if account_address is not None else getattr(signer, "address", None)
        if vault_address is not None:
            _validate_eth_address_bytes(vault_address, label="vault_address")
        self.vault_address = vault_address
        self.signer = signer
        self.rate_limiter = rate_limiter or TokenBucketRateLimiter()
        self.info_client = info_client or InfoClient(
            base_url=TESTNET_API_URL, rate_limiter=self.rate_limiter
        )
        self.nonce_manager = nonce_manager or NonceManager()
        self._transport = transport
        self.timeout_sec = float(timeout_sec)

    def _assert_testnet_gate(self) -> None:
        if self.live_trading_enabled:
            raise LiveTradingDisabledError(
                "live_trading_enabled=True is strictly forbidden in development mode"
            )
        if not self.testnet:
            raise LiveTradingDisabledError(
                "Mainnet /exchange routing is strictly disabled; testnet=True required"
            )

    def _default_transport(
        self, url: str, payload: dict[str, Any], timeout_sec: float
    ) -> tuple[int, dict[str, str], bytes]:
        req = urllib.request.Request(
            url,
            data=_json_dumps_bytes(payload),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return int(resp.status), hdrs, resp.read()
        except urllib.error.HTTPError as err:
            hdrs = {k.lower(): v for k, v in (err.headers.items() if err.headers else [])}
            body = err.read() if err.fp is not None else str(err).encode("utf-8")
            return int(err.code), hdrs, body

    def _post_exchange(
        self,
        action: dict[str, Any],
        *,
        batch_len: int = 1,
        expires_after_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        self._assert_testnet_gate()
        if self.base_url != TESTNET_API_URL or self.source != "b":
            raise LiveTradingDisabledError("ExchangeClient must remain bound to Hyperliquid Testnet")
        if self.signer is None:
            raise SigningUnavailableError(
                "No SignerProtocol configured; cannot sign /exchange action"
            )

        weight = estimate_exchange_weight(batch_len)
        if not self.rate_limiter.acquire(weight, blocking=True, timeout=30.0):
            raise RateLimitExceededError(429, "Local rate-limit timeout on /exchange")

        nonce_ms = self.nonce_manager.next_nonce()
        sig = self.signer.sign_l1_action(
            action,
            nonce_ms,
            is_mainnet=False,
            vault_address=self.vault_address,
            expires_after_ms=expires_after_ms,
        )
        body: dict[str, Any] = {
            "action": action,
            "nonce": nonce_ms,
            "signature": sig,
        }
        if self.vault_address is not None:
            body["vaultAddress"] = self.vault_address.lower()
        if expires_after_ms is not None:
            body["expiresAfter"] = int(expires_after_ms)

        transport = self._transport or self._default_transport
        status, _, raw_body = transport(f"{self.base_url}/exchange", body, self.timeout_sec)
        text_body = raw_body.decode("utf-8", errors="replace")
        if status != 200:
            raise HyperliquidApiError(status, text_body, payload=body)
        return dict(_json_loads(raw_body))

    def _build_validated_wire(
        self,
        coin: str,
        is_buy: bool,
        px: float,
        sz: float,
        *,
        reduce_only: bool = False,
        tif: str = "Gtc",
        cloid: Optional[str] = None,
        position_abs_sz: Optional[float] = None,
    ) -> OrderWireRequest:
        spec: AssetSpec = self.specs.get_spec(coin)
        ok, reason, q_px, q_sz = validate_order(
            spec,
            px,
            sz,
            reduce_only=reduce_only,
            position_abs_sz=position_abs_sz,
        )
        if not ok:
            raise ValueError(f"Order validation failed for {coin}: {reason}")
        if tif not in {"Alo", "Ioc", "Gtc", "FrontendMarket"}:
            raise ValueError(f"Unsupported tif: {tif!r}")
        order_type = {"limit": {"tif": tif}}
        return OrderWireRequest(
            asset=spec.asset_id,
            is_buy=is_buy,
            limit_px=q_px,
            sz=q_sz,
            reduce_only=reduce_only,
            order_type=order_type,
            cloid=cloid,
        )

    def place_order(
        self,
        coin: str,
        is_buy: bool,
        px: float,
        sz: float,
        *,
        reduce_only: bool = False,
        tif: str = "Gtc",
        cloid: Optional[str] = None,
        position_abs_sz: Optional[float] = None,
        grouping: str = "na",
        expires_after_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        wire = self._build_validated_wire(
            coin,
            is_buy,
            px,
            sz,
            reduce_only=reduce_only,
            tif=tif,
            cloid=cloid,
            position_abs_sz=position_abs_sz,
        )
        action = build_order_action([wire], grouping=grouping)
        return self._post_exchange(action, batch_len=1, expires_after_ms=expires_after_ms)

    def place_batch_orders(
        self,
        orders: Sequence[Mapping[str, Any]],
        *,
        grouping: str = "na",
        expires_after_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        if not orders:
            raise ValueError("place_batch_orders requires at least one order")
        wires = [
            self._build_validated_wire(
                str(o["coin"]),
                bool(o["is_buy"]),
                o["px"] if isinstance(o["px"], bool) else float(o["px"]),
                o["sz"] if isinstance(o["sz"], bool) else float(o["sz"]),
                reduce_only=bool(o.get("reduce_only", False)),
                tif=str(o.get("tif", "Gtc")),
                cloid=o.get("cloid"),
                position_abs_sz=o.get("position_abs_sz"),
            )
            for o in orders
        ]
        action = build_order_action(wires, grouping=grouping)
        return self._post_exchange(action, batch_len=len(wires), expires_after_ms=expires_after_ms)

    def batch_modify(
        self,
        modifies: Sequence[Mapping[str, Any]],
        *,
        expires_after_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        if not modifies:
            raise ValueError("batch_modify requires at least one modify item")
        wire_modifies = []
        for m in modifies:
            wire = self._build_validated_wire(
                str(m["coin"]),
                bool(m["is_buy"]),
                m["px"] if isinstance(m["px"], bool) else float(m["px"]),
                m["sz"] if isinstance(m["sz"], bool) else float(m["sz"]),
                reduce_only=bool(m.get("reduce_only", False)),
                tif=str(m.get("tif", "Gtc")),
                cloid=m.get("cloid"),
                position_abs_sz=m.get("position_abs_sz"),
            )
            wire_modifies.append({"oid": m["oid"], "order": wire.to_wire_dict()})
        action = {"type": "batchModify", "modifies": wire_modifies}
        return self._post_exchange(action, batch_len=len(wire_modifies), expires_after_ms=expires_after_ms)

    def cancel_by_oid(
        self,
        cancels: Sequence[tuple[str, int]],
        *,
        expires_after_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        if not cancels:
            raise ValueError("cancel_by_oid requires at least one cancel tuple")
        wire_cancels = [
            {"a": self.specs.get_spec(coin).asset_id, "o": int(oid)}
            for coin, oid in cancels
        ]
        action = {"type": "cancel", "cancels": wire_cancels}
        return self._post_exchange(action, batch_len=len(wire_cancels), expires_after_ms=expires_after_ms)

    def cancel_by_cloid(
        self,
        cancels: Sequence[tuple[str, str]],
        *,
        expires_after_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        if not cancels:
            raise ValueError("cancel_by_cloid requires at least one cancel tuple")
        wire_cancels = [
            {"asset": self.specs.get_spec(coin).asset_id, "cloid": str(cloid)}
            for coin, cloid in cancels
        ]
        action = {"type": "cancelByCloid", "cancels": wire_cancels}
        return self._post_exchange(action, batch_len=len(wire_cancels), expires_after_ms=expires_after_ms)

    def schedule_cancel(
        self,
        cancel_time_ms: Optional[int],
        *,
        expires_after_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        if cancel_time_ms is not None:
            now_ms = int(time.time() * 1000)
            if int(cancel_time_ms) < now_ms + 5000:
                raise ValueError("schedule_cancel time must be >= now_ms + 5000ms")
        action: dict[str, Any] = {"type": "scheduleCancel"}
        if cancel_time_ms is not None:
            action["time"] = int(cancel_time_ms)
        return self._post_exchange(action, batch_len=1, expires_after_ms=expires_after_ms)

    def update_leverage(
        self,
        coin: str,
        leverage: int,
        *,
        is_cross: bool = True,
        expires_after_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        spec = self.specs.get_spec(coin)
        if spec.is_delisted:
            raise ValueError(f"Cannot update leverage for delisted asset: {coin}")
        if is_cross and spec.only_isolated:
            raise ValueError(f"Asset {coin} is onlyIsolated; cross margin is forbidden")
        if leverage < 1 or leverage > spec.max_leverage:
            raise ValueError(f"Leverage {leverage} out of [1, {spec.max_leverage}] for {coin}")
        action = {
            "type": "updateLeverage",
            "asset": spec.asset_id,
            "isCross": bool(is_cross),
            "leverage": int(leverage),
        }
        return self._post_exchange(action, batch_len=1, expires_after_ms=expires_after_ms)


from src.hyperliquid_rv.exchange.signer import (  # noqa: E402
    ETH_ACCOUNT_AVAILABLE,
    HyperliquidEnvSigner,
    Secp256k1Signer,
    ecrecover_eth_address,
    hash_phantom_agent_eip712,
    pubkey_to_eth_address_bytes,
    sign_digest_rfc6979,
    to_checksum_address,
    validate_eth_address,
    validate_private_key_format,
)
