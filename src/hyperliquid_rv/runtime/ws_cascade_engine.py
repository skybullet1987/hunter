"""Phase 5 Real-Time WebSocket Intra-Bar Liquidation-Cascade Engine & L2 Recorder.

Connects strictly to read-only Mainnet WebSocket (``wss://api.hyperliquid.xyz/ws``) across
a causally ranked 14-day blue-chip crypto perp universe (eliminating 1-day meme pump spikes),
computes sub-minute ``15m`` liquidation-cascade z-scores + live trade-tape volume bursts +
L2 BBO wick-exhaustion stabilization + live funding-bleed veto, records tick-level L2/ctx
telemetry into an isolated SQLite store, and executes Maker-first ``Alo`` shadow + optional
Testnet pairs with strict Mainnet write locks (``live_trading_enabled: false``).

Pure-Python 3.12 stdlib core: deterministic unit tests run cleanly on both LibreOffice
Python 3.12.14 (without ``websockets``) and ``.venv`` Python 3.12.10 (with ``websockets``).
"""

from __future__ import annotations

from collections import deque
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import sqlite3
import time
from typing import Any, Callable, Mapping, Optional, Sequence

from src.hyperliquid_rv.config import load_config, validate_config
from src.hyperliquid_rv.exchange.client import (
    InfoClient,
    LiveTradingDisabledError,
    MAINNET_API_URL,
    SignerProtocol,
    TESTNET_API_URL,
)
from src.hyperliquid_rv.exchange.specs import (
    ExchangeSpecsRegistry,
    FeeSchedule,
    quantize_size,
    validate_order,
)
from src.hyperliquid_rv.exchange.ws_feed import (
    HyperliquidWsFeed,
    MAINNET_WS_URL,
    ParsedWsEnvelope,
    WsAssetCtxEvent,
    WsL2BookEvent,
    WsTradeEvent,
    sub_active_asset_ctx,
    sub_all_mids,
    sub_l2_book,
    sub_trades,
)
from src.hyperliquid_rv.execution.executor import (
    HyperliquidExecutor,
    _is_loopback_http,
    _strip_url_suffix,
    _validate_exchange_url_safe,
)
from src.hyperliquid_rv.ledger.journal import EventJournal
from src.hyperliquid_rv.portfolio.risk_manager import RiskConfig, RiskManager
from src.hyperliquid_rv.research import phase2_sleeves
from src.hyperliquid_rv.runtime.unified_account import (
    UnifiedEquitySnapshot,
    compute_slot_pair_notional_usd,
    fetch_unified_account_equity,
)


_HOUR_MS: int = 3_600_000
_MIN_MS: int = 60_000


@dataclass(frozen=True)
class WsCascadeConfig:
    top_coins: int = 25
    min_24h_vol_usd: float = 2_400_000.0
    min_max_leverage: int = 5
    window_minutes: int = 15
    hold_minutes: int = 240  # 4h intra-bar cascade mean-reversion hold
    z_enter: float = 2.50
    vol_burst_mult: float = 2.0
    wick_bounce_bps: float = 5.0
    max_mainnet_spread_bps: float = 15.0
    max_testnet_spread_bps: float = 120.0
    max_funding_bleed_bps_hr: float = 0.50
    max_l2_age_sec: float = 20.0
    max_slots: int = 2
    target_leverage: float = 3.0  # 150% equity/slot across 2 dedicated intra-bar slots
    max_leverage_cap: float = 6.0
    reserve_cash_frac: float = 0.10
    cooldown_minutes_per_coin: int = 60
    eval_interval_sec: float = 15.0
    record_interval_sec: float = 30.0
    alo_entry_wait_sec: float = 45.0
    alo_exit_wait_sec: float = 15.0
    max_drawdown_halt_pct: float = 15.0
    shadow_equity_usd: float = 600.0
    tape_verify_alo_shadow: bool = False
    mainnet_ws_url: str = MAINNET_WS_URL
    mainnet_info_url: str = f"{MAINNET_API_URL}/info"
    testnet_info_url: str = f"{TESTNET_API_URL}/info"
    testnet_exchange_url: str = f"{TESTNET_API_URL}/exchange"
    state_dir: str = "data/hyperliquid_rv/phase5_ws_live/state"
    sqlite_path: str = "data/hyperliquid_rv/phase5_ws_live/ws_microstructure.sqlite"
    scorecard_json: str = "data/hyperliquid_rv/phase5_ws_live/ws_scorecard.json"
    status_markdown: str = "docs/hyperliquid_rv/PHASE5_WS_CASCADE_STATUS.md"


@dataclass(frozen=True)
class CoinBaseline:
    coin: str
    hourly_return_vol: float  # 1h log-return stdev
    baseline_window_vol_usd: float  # baseline USD trade volume per window_minutes
    avg_14d_daily_vol_usd: float
    max_leverage: int
    seed_mid_px: float
    seed_funding_rate: float


@dataclass(frozen=True)
class IntraBarCascadeSignal:
    ts_ms: int
    pair_id: str
    long_coin: str
    short_coin: str
    long_z: float
    short_z: float
    long_vol_mult: float
    short_vol_mult: float
    long_bounce_bps: float
    short_pullback_bps: float
    long_spread_bps: float
    short_spread_bps: float
    net_funding_bps_hr: float
    long_mid: float
    short_mid: float
    long_bid: float
    long_ask: float
    short_bid: float
    short_ask: float
    expected_hold_minutes: int


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def _fmt_utc(ts_ms: int) -> str:
    if not ts_ms:
        return "N/A"
    return datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _extract_bbo(book: Mapping[str, Any]) -> Optional[dict[str, float]]:
    levels = book.get("levels") or [[], []]
    if not isinstance(levels, (list, tuple)) or len(levels) < 2:
        return None
    bids, asks = levels[0], levels[1]
    if not bids or not asks:
        return None
    bb = float(bids[0]["px"])
    ba = float(asks[0]["px"])
    if not (math.isfinite(bb) and math.isfinite(ba) and bb > 0.0 and ba > bb):
        return None
    mid = 0.5 * (bb + ba)
    spread_bps = ((ba - bb) / mid) * 10_000.0
    return {"best_bid": bb, "best_ask": ba, "mid": mid, "spread_bps": spread_bps}


def fetch_bluechip_baselines(
    info_client: InfoClient,
    *,
    top_coins: int = 25,
    min_24h_vol_usd: float = 2_400_000.0,
    min_max_leverage: int = 5,
    window_minutes: int = 15,
) -> tuple[dict[str, CoinBaseline], ExchangeSpecsRegistry]:
    """Causally select Top-N blue-chip crypto perps by 14-day avg volume and seed vol baselines."""
    perp_meta, asset_ctxs = info_client.meta_and_asset_ctxs()
    specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
    universe = perp_meta.get("universe") or []

    pre_cands: list[tuple[float, str, int, float, float]] = []
    for meta_item, ctx in zip(universe, asset_ctxs):
        coin = str(meta_item.get("name", "")).strip()
        if not coin or meta_item.get("isDelisted") or meta_item.get("onlyIsolated"):
            continue
        if not phase2_sleeves._is_crypto_coin(coin):
            continue
        mlev = int(meta_item.get("maxLeverage") or 1)
        if mlev < int(min_max_leverage):
            continue
        vol_24h = float(ctx.get("dayNtlVlm") or 0.0)
        if vol_24h < float(min_24h_vol_usd):
            continue
        mid = float(ctx.get("midPx") or ctx.get("markPx") or 0.0)
        if mid <= 0.0:
            continue
        fr = float(ctx.get("funding") or 0.0)
        pre_cands.append((-vol_24h, coin, mlev, mid, fr))

    pre_cands.sort()
    # Fetch 14d daily + 72h hourly candles for the top 40 pre-candidates, then rank by 14d avg vol
    # to eliminate 1-day pump-and-dump meme spikes!
    now_ms = int(time.time() * 1000)
    start_14d = now_ms - 15 * 86_400_000
    start_72h = now_ms - 76 * _HOUR_MS
    scored: list[tuple[float, CoinBaseline]] = []

    for neg_v24, coin, mlev, mid, fr in pre_cands[: max(int(top_coins) + 15, 35)]:
        v24 = -neg_v24
        try:
            d_bars = info_client.candle_snapshot(coin, "1d", start_14d, now_ms)
            h_bars = info_client.candle_snapshot(coin, "1h", start_72h, now_ms)
        except Exception:
            continue
        closed_d = [b for b in (d_bars or []) if int(b["T"]) + 1 <= now_ms]
        closed_h = [b for b in (h_bars or []) if int(b["T"]) + 1 <= now_ms]
        if len(closed_d) < 7 or len(closed_h) < 36:
            continue
        d_vols = [float(b["v"]) * float(b["c"]) for b in closed_d[-14:]]
        avg_14d = math.fsum(d_vols) / float(len(d_vols))
        eff_daily = min(avg_14d, v24)
        if eff_daily < float(min_24h_vol_usd):
            continue

        # 72h hourly log-return stdev
        closes = [float(b["c"]) for b in closed_h[-72:] if float(b["c"]) > 0.0]
        if len(closes) < 24:
            continue
        rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
        mu = math.fsum(rets) / float(len(rets))
        var = math.fsum((r - mu) ** 2 for r in rets) / float(max(1, len(rets) - 1))
        sd_1h = max(0.0015, math.sqrt(max(0.0, var)))

        # 48h baseline USD volume scaled to window_minutes
        h_vols = [float(b["v"]) * float(b["c"]) for b in closed_h[-48:]]
        avg_1h_usd = math.fsum(h_vols) / float(len(h_vols))
        base_win_usd = max(25_000.0, avg_1h_usd * (float(window_minutes) / 60.0))

        scored.append(
            (
                -avg_14d,
                CoinBaseline(
                    coin=coin,
                    hourly_return_vol=sd_1h,
                    baseline_window_vol_usd=base_win_usd,
                    avg_14d_daily_vol_usd=avg_14d,
                    max_leverage=mlev,
                    seed_mid_px=closes[-1],
                    seed_funding_rate=fr,
                ),
            )
        )

    scored.sort(key=lambda x: (x[0], x[1].coin))
    out = {b.coin: b for _, b in scored[: max(4, int(top_coins))]}
    return out, specs


class WsMicrostructureRecorder:
    """Isolated append-only SQLite recorder for live WS L2 books, asset ctx, and 1m trade buckets."""

    def __init__(self, sqlite_path: str | Path) -> None:
        self.path = Path(sqlite_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS ws_l2_ticks (
                    ts_ms INTEGER NOT NULL,
                    coin TEXT NOT NULL,
                    best_bid REAL NOT NULL,
                    best_ask REAL NOT NULL,
                    mid_px REAL NOT NULL,
                    spread_bps REAL NOT NULL,
                    bid_depth_usd REAL NOT NULL,
                    ask_depth_usd REAL NOT NULL,
                    PRIMARY KEY (coin, ts_ms)
                );
                CREATE TABLE IF NOT EXISTS ws_ctx_ticks (
                    ts_ms INTEGER NOT NULL,
                    coin TEXT NOT NULL,
                    mark_px REAL NOT NULL,
                    oracle_px REAL NOT NULL,
                    funding_rate REAL NOT NULL,
                    premium REAL NOT NULL,
                    open_interest REAL NOT NULL,
                    day_ntl_vlm REAL NOT NULL,
                    PRIMARY KEY (coin, ts_ms)
                );
                CREATE TABLE IF NOT EXISTS ws_trade_1m_bars (
                    minute_ts_ms INTEGER NOT NULL,
                    coin TEXT NOT NULL,
                    buy_vol_usd REAL NOT NULL,
                    sell_vol_usd REAL NOT NULL,
                    total_vol_usd REAL NOT NULL,
                    trade_count INTEGER NOT NULL,
                    last_px REAL NOT NULL,
                    PRIMARY KEY (coin, minute_ts_ms)
                );
                """
            )

    def record_snapshot_batch(
        self,
        ts_ms: int,
        l2_rows: Sequence[tuple[int, str, float, float, float, float, float, float]],
        ctx_rows: Sequence[tuple[int, str, float, float, float, float, float, float]],
        trade_rows: Sequence[tuple[int, str, float, float, float, int, float]],
    ) -> int:
        _ = ts_ms
        total = 0
        with closing(self._connect()) as conn, conn:
            if l2_rows:
                conn.executemany(
                    "INSERT OR REPLACE INTO ws_l2_ticks VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    l2_rows,
                )
                total += len(l2_rows)
            if ctx_rows:
                conn.executemany(
                    "INSERT OR REPLACE INTO ws_ctx_ticks VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    ctx_rows,
                )
                total += len(ctx_rows)
            if trade_rows:
                conn.executemany(
                    "INSERT OR REPLACE INTO ws_trade_1m_bars VALUES (?, ?, ?, ?, ?, ?, ?)",
                    trade_rows,
                )
                total += len(trade_rows)
        return total


class IntraBarCascadeDetector:
    """Pure-stdlib causal real-time detector for 15m forced-liquidation cascades with wick exhaustion."""

    def __init__(
        self,
        cfg: WsCascadeConfig,
        baselines: Mapping[str, CoinBaseline],
    ) -> None:
        self.cfg = cfg
        self.baselines: dict[str, CoinBaseline] = dict(baselines)
        self._window_ms: int = max(1, int(cfg.window_minutes)) * _MIN_MS
        self._extreme_ms: int = 5 * _MIN_MS  # 5m local trough/peak for wick exhaustion check

        # Per-coin ring buffers: (ts_ms, mid_px) and (ts_ms, notional_usd, is_buy)
        self._mid_hist: dict[str, deque[tuple[int, float]]] = {c: deque() for c in self.baselines}
        self._trade_hist: dict[str, deque[tuple[int, float, bool]]] = {c: deque() for c in self.baselines}
        self._latest_l2: dict[str, WsL2BookEvent] = {}
        self._latest_ctx: dict[str, WsAssetCtxEvent] = {}
        self._latest_mid: dict[str, tuple[int, float]] = {}
        self._cooldown_until_ms: dict[str, int] = {}

        # Per-minute live trade aggregation for SQLite recorder
        self._min_buckets: dict[tuple[str, int], list[Any]] = {}

    def seed_price_point(self, coin: str, ts_ms: int, mid_px: float) -> None:
        """Seed historical mid price point (strictly <= now_ms) so detection is hot from second 0."""
        if coin not in self.baselines or mid_px <= 0.0:
            return
        self._mid_hist[coin].append((int(ts_ms), float(mid_px)))
        self._latest_mid[coin] = (int(ts_ms), float(mid_px))

    def seed_trade_volume(self, coin: str, ts_ms: int, volume_usd: float) -> None:
        """Seed historical 1m candle USD volume (strictly <= now_ms) so long windows (e.g. 120m) start hot."""
        if coin not in self.baselines or volume_usd <= 0.0:
            return
        self._trade_hist[coin].append((int(ts_ms), float(volume_usd), True))

    def ingest_envelope(self, env: ParsedWsEnvelope) -> None:
        """Ingest a parsed HyperliquidWsFeed envelope into real-time rolling state."""
        for ev in env.events:
            if isinstance(ev, WsL2BookEvent):
                if ev.coin in self.baselines and ev.best_bid > 0.0 and ev.best_ask > ev.best_bid:
                    self._latest_l2[ev.coin] = ev
                    mid = 0.5 * (ev.best_bid + ev.best_ask)
                    self._record_mid(ev.coin, ev.receipt_ts_ms, mid)
            elif isinstance(ev, WsAssetCtxEvent):
                if ev.coin in self.baselines:
                    self._latest_ctx[ev.coin] = ev
                    if ev.mid_px > 0.0:
                        self._record_mid(ev.coin, ev.receipt_ts_ms, ev.mid_px)
            elif isinstance(ev, WsTradeEvent):
                if ev.coin in self.baselines and ev.px > 0.0 and ev.sz > 0.0:
                    ntl = float(ev.px) * float(ev.sz)
                    is_buy = str(ev.side).upper().startswith("B")
                    ts = int(ev.event_ts_ms or ev.receipt_ts_ms)
                    dq = self._trade_hist[ev.coin]
                    dq.append((ts, ntl, is_buy))
                    self._record_mid(ev.coin, ts, float(ev.px))
                    m_bucket = (ts // _MIN_MS) * _MIN_MS
                    key = (ev.coin, m_bucket)
                    b = self._min_buckets.get(key)
                    if b is None:
                        b = [0.0, 0.0, 0, float(ev.px)]
                        self._min_buckets[key] = b
                    if is_buy:
                        b[0] += ntl
                    else:
                        b[1] += ntl
                    b[2] += 1
                    b[3] = float(ev.px)
            elif hasattr(ev, "mids") and isinstance(getattr(ev, "mids"), Mapping):
                ts = int(getattr(ev, "receipt_ts_ms", env.receipt_ts_ms))
                for coin, px in ev.mids.items():
                    if coin in self.baselines and float(px) > 0.0:
                        self._record_mid(coin, ts, float(px))

    def _record_mid(self, coin: str, ts_ms: int, mid_px: float) -> None:
        dq = self._mid_hist[coin]
        if dq and ts_ms < dq[-1][0]:
            return
        # Throttle identical-second mid points to keep deque compact
        if dq and (ts_ms - dq[-1][0]) < 1000:
            dq[-1] = (ts_ms, mid_px)
        else:
            dq.append((ts_ms, mid_px))
        self._latest_mid[coin] = (ts_ms, mid_px)
        cutoff = ts_ms - int(self._window_ms * 1.5)
        while len(dq) > 2 and dq[0][0] < cutoff:
            dq.popleft()

    def pop_recorder_batches(
        self, now_ms: int
    ) -> tuple[
        list[tuple[int, str, float, float, float, float, float, float]],
        list[tuple[int, str, float, float, float, float, float, float]],
        list[tuple[int, str, float, float, float, int, float]],
    ]:
        l2_rows = []
        for coin, ev in sorted(self._latest_l2.items()):
            mid = 0.5 * (ev.best_bid + ev.best_ask)
            sp_bps = ((ev.best_ask - ev.best_bid) / max(1e-12, mid)) * 10_000.0
            l2_rows.append(
                (now_ms, coin, ev.best_bid, ev.best_ask, mid, round(sp_bps, 4), ev.bid_depth_usd, ev.ask_depth_usd)
            )
        ctx_rows = []
        for coin, ev in sorted(self._latest_ctx.items()):
            ctx_rows.append(
                (now_ms, coin, ev.mark_px, ev.oracle_px, ev.funding_rate, ev.premium, ev.open_interest, ev.day_ntl_vlm)
            )
        cur_min = (now_ms // _MIN_MS) * _MIN_MS
        trade_rows = []
        flushed_keys = []
        for (coin, m_ts), vals in sorted(self._min_buckets.items()):
            if m_ts < cur_min:
                buy_v, sell_v, cnt, last_px = vals
                trade_rows.append((m_ts, coin, round(buy_v, 4), round(sell_v, 4), round(buy_v + sell_v, 4), int(cnt), float(last_px)))
                flushed_keys.append((coin, m_ts))
        for k in flushed_keys:
            self._min_buckets.pop(k, None)
        return l2_rows, ctx_rows, trade_rows

    def _window_return_and_extremes(
        self, coin: str, now_ms: int
    ) -> Optional[tuple[float, float, float, float]]:
        """Return (mid_now, log_ret_over_window, bounce_from_5m_low_bps, pullback_from_5m_high_bps)."""
        dq = self._mid_hist.get(coin)
        if not dq or len(dq) < 2:
            return None
        ts_now, mid_now = dq[-1]
        if (now_ms - ts_now) > int(self.cfg.max_l2_age_sec * 1000.0):
            return None
        target_ts = now_ms - self._window_ms
        # Require history spanning at least 70% of the configured window
        if (ts_now - dq[0][0]) < int(0.70 * self._window_ms):
            return None
        ref_px = dq[0][1]
        for ts_p, px_p in dq:
            if ts_p <= target_ts:
                ref_px = px_p
            else:
                break
        if ref_px <= 0.0 or mid_now <= 0.0:
            return None
        log_ret = math.log(mid_now / ref_px)

        ext_cut = now_ms - self._extreme_ms
        low_5m = mid_now
        high_5m = mid_now
        for ts_p, px_p in reversed(dq):
            if ts_p < ext_cut:
                break
            if px_p < low_5m:
                low_5m = px_p
            if px_p > high_5m:
                high_5m = px_p
        bounce_bps = ((mid_now - low_5m) / max(1e-12, low_5m)) * 10_000.0
        pullback_bps = ((high_5m - mid_now) / max(1e-12, high_5m)) * 10_000.0
        return mid_now, log_ret, bounce_bps, pullback_bps

    def _window_trade_volume_usd(self, coin: str, now_ms: int) -> float:
        dq = self._trade_hist.get(coin)
        if not dq:
            return 0.0
        cut = now_ms - self._window_ms
        while dq and dq[0][0] < cut:
            dq.popleft()
        return math.fsum(x[1] for x in dq)

    def evaluate_tick(
        self,
        now_ms: int,
        *,
        used_coins: set[str],
        slots_available: int,
    ) -> list[IntraBarCascadeSignal]:
        """Evaluate live WS state for intra-bar liquidation cascades with wick exhaustion."""
        if slots_available <= 0:
            return []

        # 1) Compute equal-weight cross-sectional market return across all fresh blue-chip coins
        ret_map: dict[str, tuple[float, float, float, float]] = {}
        for coin in sorted(self.baselines.keys()):
            res = self._window_return_and_extremes(coin, now_ms)
            if res is not None:
                ret_map[coin] = res
        if len(ret_map) < 4:
            return []
        mkt_ret = math.fsum(v[1] for v in ret_map.values()) / float(len(ret_map))
        win_hours = float(self.cfg.window_minutes) / 60.0
        sqrt_win_h = math.sqrt(max(1.0 / 60.0, win_hours))

        # 2) Score each fresh eligible coin
        scored: list[dict[str, Any]] = []
        for coin, (mid_now, log_ret, bounce_bps, pullback_bps) in ret_map.items():
            if coin in used_coins:
                continue
            if now_ms < int(self._cooldown_until_ms.get(coin, 0)):
                continue
            l2 = self._latest_l2.get(coin)
            if l2 is None or (now_ms - l2.receipt_ts_ms) > int(self.cfg.max_l2_age_sec * 1000.0):
                continue
            sp_bps = ((l2.best_ask - l2.best_bid) / max(1e-12, mid_now)) * 10_000.0
            if sp_bps > float(self.cfg.max_mainnet_spread_bps):
                continue

            base = self.baselines[coin]
            vol_usd = self._window_trade_volume_usd(coin, now_ms)
            vol_mult = vol_usd / max(1.0, base.baseline_window_vol_usd)
            if vol_mult < float(self.cfg.vol_burst_mult):
                continue

            rel_r = log_ret - mkt_ret
            z_j = rel_r / max(1e-6, base.hourly_return_vol * sqrt_win_h)
            ctx = self._latest_ctx.get(coin)
            fr_bps_hr = (float(ctx.funding_rate) if ctx is not None else float(base.seed_funding_rate)) * 10_000.0

            scored.append(
                {
                    "coin": coin,
                    "z": z_j,
                    "vol_mult": vol_mult,
                    "bounce_bps": bounce_bps,
                    "pullback_bps": pullback_bps,
                    "spread_bps": sp_bps,
                    "fr_bps_hr": fr_bps_hr,
                    "mid": mid_now,
                    "bid": l2.best_bid,
                    "ask": l2.best_ask,
                }
            )

        if len(scored) < 2:
            return []

        # Validated physics: individual-leg + pair funding veto AND wick-exhaustion stabilization
        long_cands = sorted(
            [
                c
                for c in scored
                if c["z"] <= -float(self.cfg.z_enter)
                and c["bounce_bps"] >= float(self.cfg.wick_bounce_bps)
                and c["fr_bps_hr"] <= float(self.cfg.max_funding_bleed_bps_hr)
            ],
            key=lambda x: (x["z"], x["coin"]),
        )
        short_cands = sorted(
            [
                c
                for c in scored
                if c["z"] >= float(self.cfg.z_enter)
                and c["pullback_bps"] >= float(self.cfg.wick_bounce_bps)
                and c["fr_bps_hr"] >= -float(self.cfg.max_funding_bleed_bps_hr)
            ],
            key=lambda x: (-x["z"], x["coin"]),
        )
        if not long_cands or not short_cands:
            return []

        out: list[IntraBarCascadeSignal] = []
        picked: set[str] = set()
        for lc, sc in zip(long_cands, short_cands):
            if len(out) >= slots_available:
                break
            l_coin, s_coin = lc["coin"], sc["coin"]
            if l_coin == s_coin or l_coin in picked or s_coin in picked:
                continue
            net_fr = 0.5 * (sc["fr_bps_hr"] - lc["fr_bps_hr"])
            if net_fr < -float(self.cfg.max_funding_bleed_bps_hr):
                continue
            pair_id = "-".join(sorted((l_coin, s_coin)))
            out.append(
                IntraBarCascadeSignal(
                    ts_ms=now_ms,
                    pair_id=pair_id,
                    long_coin=l_coin,
                    short_coin=s_coin,
                    long_z=round(float(lc["z"]), 3),
                    short_z=round(float(sc["z"]), 3),
                    long_vol_mult=round(float(lc["vol_mult"]), 2),
                    short_vol_mult=round(float(sc["vol_mult"]), 2),
                    long_bounce_bps=round(float(lc["bounce_bps"]), 2),
                    short_pullback_bps=round(float(sc["pullback_bps"]), 2),
                    long_spread_bps=round(float(lc["spread_bps"]), 2),
                    short_spread_bps=round(float(sc["spread_bps"]), 2),
                    net_funding_bps_hr=round(float(net_fr), 4),
                    long_mid=float(lc["mid"]),
                    short_mid=float(sc["mid"]),
                    long_bid=float(lc["bid"]),
                    long_ask=float(lc["ask"]),
                    short_bid=float(sc["bid"]),
                    short_ask=float(sc["ask"]),
                    expected_hold_minutes=int(self.cfg.hold_minutes),
                )
            )
            picked.add(l_coin)
            picked.add(s_coin)
            cd_until = now_ms + int(self.cfg.cooldown_minutes_per_coin) * _MIN_MS
            self._cooldown_until_ms[l_coin] = cd_until
            self._cooldown_until_ms[s_coin] = cd_until
        return out


class Phase5WsCascadeController:
    """Crash-safe stateful controller managing live WS intra-bar shadow + Testnet execution."""

    def __init__(
        self,
        cfg: WsCascadeConfig,
        *,
        account_address: str = "",
        signer: Optional[SignerProtocol] = None,
        execute_testnet: bool = False,
        mainnet_info_client: Optional[InfoClient] = None,
        testnet_info_client: Optional[InfoClient] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        repo_root: Optional[Path] = None,
        coordinator: Optional[Any] = None,
    ) -> None:
        self.cfg = cfg
        self.repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parents[3]
        self.coordinator = coordinator
        self.account_address = str(account_address or "").strip()
        self.signer = signer
        self.execute_testnet = bool(execute_testnet)
        self._sleep = sleep_fn
        self.fee_schedule = FeeSchedule()

        # Hard Mainnet execution lock check on init
        rv_cfg = load_config(self.repo_root / "config" / "hyperliquid_rv_config.json", repo_root=self.repo_root)
        validate_config(rv_cfg)
        if rv_cfg.live_trading_enabled or not rv_cfg.networks["mainnet"].read_only:
            raise LiveTradingDisabledError("Mainnet execution is strictly disabled")

        _validate_exchange_url_safe(self.cfg.testnet_exchange_url)
        self._is_loopback = _is_loopback_http(self.cfg.testnet_exchange_url)

        self.mainnet_info = mainnet_info_client or InfoClient(
            base_url=_strip_url_suffix(self.cfg.mainnet_info_url, "/info"), max_retries=2
        )
        self.testnet_info = testnet_info_client or InfoClient(
            base_url=_strip_url_suffix(self.cfg.testnet_info_url, "/info"), max_retries=2
        )

        self.state_dir = Path(self.cfg.state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.state_dir / "ws_soak_state.json"
        self.halt_path = self.state_dir / "halt_state.json"
        self.journal = EventJournal(self.state_dir / "journal.jsonl")
        self.recorder = WsMicrostructureRecorder(self.cfg.sqlite_path)
        self.state = self._load_state()
        self._testnet_specs: Optional[ExchangeSpecsRegistry] = None
        self._executor: Optional[HyperliquidExecutor] = None

    def _default_compounding_tracks(self) -> dict[str, dict[str, float]]:
        return {
            str(tier): {"start": float(tier), "equity": float(tier), "peak": float(tier), "max_dd_pct": 0.0, "roi_pct": 0.0}
            for tier in (100, 250, 600)
        }

    def _update_compounding_tracks(self, ret_on_eq: float) -> None:
        tracks = self.state.get("compounding_tracks") or self._default_compounding_tracks()
        for rec in tracks.values():
            eq = max(0.0, float(rec["equity"]) * (1.0 + float(ret_on_eq)))
            pk = max(float(rec["peak"]), eq)
            dd = ((pk - eq) / max(1e-12, pk)) * 100.0
            rec["equity"] = round(eq, 4)
            rec["peak"] = round(pk, 4)
            rec["max_dd_pct"] = round(max(float(rec["max_dd_pct"]), dd), 3)
            rec["roi_pct"] = round(((eq / max(1e-12, float(rec["start"]))) - 1.0) * 100.0, 3)
        self.state["compounding_tracks"] = tracks

    def _default_state(self) -> dict[str, Any]:
        sh0 = float(self.cfg.shadow_equity_usd)
        return {
            "schema_version": "phase5_ws_cascade_v2",
            "started_at_utc": datetime.now(timezone.utc).isoformat(),
            "last_eval_utc": "",
            "tracked_coins": [],
            "ws_messages_processed": 0,
            "recorder_rows_written": 0,
            "eval_ticks": 0,
            "signals_detected": 0,
            "shadow_slots_opened": 0,
            "shadow_slots_closed": 0,
            "shadow_alo_legs_filled": 0,
            "shadow_ioc_hedge_legs": 0,
            "shadow_missed_alo_pairs": 0,
            "testnet_slots_opened": 0,
            "testnet_slots_closed": 0,
            "partial_orphan_unwinds": 0,
            "realized_shadow_pnl_usd": 0.0,
            "realized_shadow_fees_usd": 0.0,
            "realized_shadow_funding_usd": 0.0,
            "realized_testnet_pnl_usd": 0.0,
            "shadow_starting_equity_usd": sh0,
            "shadow_virtual_equity_usd": sh0,
            "shadow_peak_equity_usd": sh0,
            "shadow_max_drawdown_pct": 0.0,
            "compounding_tracks": self._default_compounding_tracks(),
            "current_unified_equity_usd": None,
            "pending_shadow_alo": [],
            "open_slots": [],
            "closed_trades": [],
            "recent_errors": [],
        }

    def _load_state(self) -> dict[str, Any]:
        if self.state_path.is_file():
            try:
                raw = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    base = self._default_state()
                    base.update(raw)
                    return base
            except Exception:
                pass
        return self._default_state()

    def _save_state(self) -> None:
        _atomic_write_json(self.state_path, self.state)

    def is_halted(self) -> tuple[bool, str]:
        if self.coordinator is not None:
            c_halt, c_reason = self.coordinator.is_halted()
            if c_halt:
                return True, f"coordinator:{c_reason}"
        if self.halt_path.is_file():
            try:
                h = json.loads(self.halt_path.read_text(encoding="utf-8"))
                if bool(h.get("halted")):
                    return True, str(h.get("reason") or "halt_state_latched")
            except Exception:
                return True, "halt_state_unreadable"
        return False, ""

    def _ensure_testnet_executor(self, equity_usd: float) -> Optional[HyperliquidExecutor]:
        if not self.execute_testnet:
            return None
        if not self._is_loopback and (not self.account_address or self.signer is None):
            return None
        if self._testnet_specs is None:
            t_meta, _ = self.testnet_info.meta_and_asset_ctxs()
            self._testnet_specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=t_meta)
        if self._executor is None:
            slot_frac = min(float(self.cfg.max_leverage_cap), float(self.cfg.target_leverage)) / max(1, int(self.cfg.max_slots))
            r_cfg = RiskConfig(
                max_gross_leverage=max(3.0, float(self.cfg.target_leverage) + 1.0),
                max_pair_fraction=max(0.60, slot_frac + 0.25),
                max_asset_fraction=max(0.50, 0.5 * slot_frac + 0.25),
                max_concurrent_pairs=max(5, int(self.cfg.max_slots) + 2),
                max_bbo_spread_bps=float(self.cfg.max_testnet_spread_bps),
            )
            self._executor = HyperliquidExecutor(
                specs=self._testnet_specs,
                exchange_url=self.cfg.testnet_exchange_url,
                info_url=self.cfg.testnet_info_url,
                info_client=self.testnet_info,
                testnet=True,
                live_trading_enabled=False,
                account_address=self.account_address,
                signer=self.signer,
                risk_manager=RiskManager(r_cfg),
                portfolio_state={"equity_usd": max(1.0, equity_usd), "specs": self._testnet_specs, "margin_mode": "cross"},
                max_retries=1,
            )
        elif self._executor.portfolio_state is not None:
            self._executor.portfolio_state["equity_usd"] = max(1.0, equity_usd)
        return self._executor

    def _submit_leg(
        self,
        executor: HyperliquidExecutor,
        *,
        coin: str,
        is_buy: bool,
        px: float,
        sz: float,
        tif: str,
        reduce_only: bool,
        cloid: str,
        position_abs_sz: Optional[float] = None,
    ) -> dict[str, Any]:
        assert self._testnet_specs is not None
        spec = self._testnet_specs.get_spec(coin)
        ok, reason, q_px, q_sz = validate_order(
            spec, px, sz, reduce_only=reduce_only, position_abs_sz=position_abs_sz
        )
        if not ok:
            return {"ok": False, "error": f"validate:{reason}"}
        try:
            resp = executor.submit_order(
                coin=coin, is_buy=is_buy, px=float(q_px), sz=float(q_sz), tif=tif,
                reduce_only=reduce_only, cloid=cloid, position_abs_sz=position_abs_sz,
                user=self.account_address or None,
            )
        except Exception as exc:
            return {"ok": False, "error": f"submit:{type(exc).__name__}:{exc}"}
        st_list = (((resp.get("response") or {}).get("data") or {}).get("statuses") or []) if isinstance(resp, Mapping) else []
        if not st_list:
            return {"ok": False, "error": "empty_status"}
        st0 = st_list[0]
        if isinstance(st0, Mapping) and "filled" in st0:
            fi = st0["filled"]
            return {"ok": True, "state": "filled", "filled_sz": float(fi["totalSz"]), "avg_px": float(fi["avgPx"]), "oid": int(fi.get("oid", 0) or 0), "is_maker": tif == "Alo"}
        if isinstance(st0, Mapping) and "resting" in st0:
            return {"ok": True, "state": "resting", "filled_sz": 0.0, "avg_px": float(q_px), "oid": int(st0["resting"]["oid"]), "is_maker": True}
        return {"ok": False, "error": str(st0)}

    def _snapshot_testnet_positions(self) -> dict[str, float]:
        if not self.account_address:
            return {}
        try:
            ch = self.testnet_info.clearinghouse_state(self.account_address)
        except Exception:
            return {}
        out: dict[str, float] = {}
        for wrapper in (ch.get("assetPositions") or []) if isinstance(ch, Mapping) else []:
            pos = wrapper.get("position", wrapper) if isinstance(wrapper, Mapping) else {}
            if not isinstance(pos, Mapping):
                continue
            c = str(pos.get("coin", "")).strip()
            try:
                szi = float(pos.get("szi") or 0.0)
            except (TypeError, ValueError):
                szi = 0.0
            if c and abs(szi) > 1e-12:
                out[c] = szi
        return out

    def _unwind_partial_orphans(
        self,
        executor: HyperliquidExecutor,
        *,
        slot_id: str,
        coins: Sequence[str],
        pre_pos: Mapping[str, float],
        bbo_map: Mapping[str, Mapping[str, float]],
    ) -> int:
        post_pos = self._snapshot_testnet_positions()
        unwound = 0
        for c in coins:
            delta = float(post_pos.get(c, 0.0)) - float(pre_pos.get(c, 0.0))
            if abs(delta) <= 1e-12:
                continue
            is_buy = delta < 0.0
            bbo = _extract_bbo(self.testnet_info.l2_book(c)) or bbo_map.get(c)
            if not bbo:
                continue
            px = bbo["best_ask"] * 1.015 if is_buy else bbo["best_bid"] * 0.985
            r = self._submit_leg(
                executor, coin=c, is_buy=is_buy, px=px, sz=abs(delta), tif="Ioc", reduce_only=True,
                cloid=HyperliquidExecutor.deterministic_cloid(slot_id, c, "P", role="ws_pu"),
                position_abs_sz=abs(delta),
            )
            if r.get("ok"):
                unwound += 1
                self.state["partial_orphan_unwinds"] = int(self.state.get("partial_orphan_unwinds") or 0) + 1
        return unwound

    def _execute_testnet_entry(
        self, executor: HyperliquidExecutor, *, slot_id: str, sig: IntraBarCascadeSignal, slot_ntl: float
    ) -> dict[str, Any]:
        assert self._testnet_specs is not None
        for c in (sig.long_coin, sig.short_coin):
            try:
                sp = self._testnet_specs.get_spec(c)
                if sp.is_delisted or sp.only_isolated:
                    return {"executed": False, "reason": f"unlisted_or_isolated:{c}"}
            except KeyError:
                return {"executed": False, "reason": f"unlisted:{c}"}
        bbo_map = {}
        for c in (sig.long_coin, sig.short_coin):
            bbo = _extract_bbo(self.testnet_info.l2_book(c))
            if bbo is None or bbo["spread_bps"] > float(self.cfg.max_testnet_spread_bps):
                return {"executed": False, "reason": f"bad_testnet_book:{c}"}
            bbo_map[c] = bbo
        pre_pos = self._snapshot_testnet_positions()
        leg_ntl = 0.5 * slot_ntl
        plan = [(sig.long_coin, True, bbo_map[sig.long_coin]["best_bid"]), (sig.short_coin, False, bbo_map[sig.short_coin]["best_ask"])]
        res: dict[str, dict[str, Any]] = {}
        for c, is_b, px in plan:
            sz = leg_ntl / max(1e-9, px)
            cl = HyperliquidExecutor.deterministic_cloid(slot_id, c, "B" if is_b else "A", role="ws_en")
            r = self._submit_leg(executor, coin=c, is_buy=is_b, px=px, sz=sz, tif="Alo", reduce_only=False, cloid=cl)
            res[c] = {**r, "is_buy": is_b, "target_sz": sz}
        resting = [c for c, r in res.items() if r.get("ok") and r.get("state") == "resting"]
        if resting and self.cfg.alo_entry_wait_sec > 0.0:
            self._sleep(float(self.cfg.alo_entry_wait_sec))
            try:
                oo = self.testnet_info.open_orders(self.account_address)
                open_oids = {int(o["oid"]) for o in (oo or []) if isinstance(o, Mapping) and o.get("oid") is not None}
            except Exception:
                open_oids = set()
            for c in resting:
                if int(res[c].get("oid") or 0) not in open_oids:
                    res[c]["state"] = "filled"
                    res[c]["filled_sz"] = float(quantize_size(res[c]["target_sz"], self._testnet_specs.get_spec(c).sz_decimals))
        filled = [c for c, r in res.items() if r.get("ok") and r.get("state") == "filled"]
        unfilled = [c for c in (sig.long_coin, sig.short_coin) if c not in filled]
        cancels = [(c, int(res[c]["oid"])) for c in unfilled if res[c].get("state") == "resting" and res[c].get("oid")]
        if cancels:
            try:
                executor.exchange_client.cancel_by_oid(cancels)
            except Exception:
                pass
        if len(filled) == 0:
            unw = self._unwind_partial_orphans(
                executor, slot_id=slot_id, coins=(sig.long_coin, sig.short_coin), pre_pos=pre_pos, bbo_map=bbo_map
            )
            return {"executed": False, "reason": "both_alo_unfilled_partial_unwound" if unw > 0 else "both_alo_unfilled"}
        if len(filled) == 1:
            mc = unfilled[0]
            ib = bool(res[mc]["is_buy"])
            bn = _extract_bbo(self.testnet_info.l2_book(mc)) or bbo_map[mc]
            spx = bn["best_ask"] * 1.003 if ib else bn["best_bid"] * 0.997
            ri = self._submit_leg(
                executor, coin=mc, is_buy=ib, px=spx, sz=res[mc]["target_sz"], tif="Ioc", reduce_only=False,
                cloid=HyperliquidExecutor.deterministic_cloid(slot_id, mc, "B" if ib else "A", role="ws_hg"),
            )
            if ri.get("ok") and ri.get("state") == "filled":
                res[mc].update(ri)
                res[mc]["is_maker"] = False
            else:
                oc = filled[0]
                ob = not bool(res[oc]["is_buy"])
                obbo = _extract_bbo(self.testnet_info.l2_book(oc)) or bbo_map[oc]
                opx = obbo["best_ask"] * 1.004 if ob else obbo["best_bid"] * 0.996
                osz = float(res[oc].get("filled_sz") or 0.0)
                if osz > 0.0:
                    self._submit_leg(
                        executor, coin=oc, is_buy=ob, px=opx, sz=osz, tif="Ioc", reduce_only=True,
                        cloid=HyperliquidExecutor.deterministic_cloid(slot_id, oc, "X", role="ws_un"),
                        position_abs_sz=osz,
                    )
                return {"executed": False, "reason": f"hedge_failed_unwound:{mc}"}
        legs_out = {}
        fees = 0.0
        for c in (sig.long_coin, sig.short_coin):
            r = res[c]
            ssz = float(r["filled_sz"]) if r["is_buy"] else -float(r["filled_sz"])
            apx = float(r["avg_px"])
            im = bool(r.get("is_maker", True))
            fee = abs(ssz * apx) * self.fee_schedule.effective_rate(is_spot=False, is_maker=im)
            fees += fee
            legs_out[c] = {"signed_sz": ssz, "entry_px": apx, "is_maker": im, "entry_fee_usd": round(fee, 6)}
        self.state["testnet_slots_opened"] += 1
        return {"executed": True, "legs": legs_out, "entry_fees_usd": round(fees, 6)}

    def _execute_testnet_exit(self, executor: HyperliquidExecutor, slot: Mapping[str, Any]) -> dict[str, Any]:
        live_legs = slot.get("testnet_legs") or {}
        if not live_legs:
            return {"realized_pnl_usd": 0.0}
        slot_id = str(slot["slot_id"])
        pnl_tot = 0.0
        for coin, info in live_legs.items():
            ssz = float(info["signed_sz"])
            if abs(ssz) <= 1e-12:
                continue
            ib = ssz < 0.0
            bbo = _extract_bbo(self.testnet_info.l2_book(coin))
            px = (bbo["best_bid"] if ib else bbo["best_ask"]) if bbo else float(info["entry_px"])
            r = self._submit_leg(
                executor, coin=coin, is_buy=ib, px=px, sz=abs(ssz), tif="Alo", reduce_only=True,
                cloid=HyperliquidExecutor.deterministic_cloid(slot_id, coin, "X", role="ws_ex"),
                position_abs_sz=abs(ssz),
            )
            if r.get("ok") and r.get("state") == "resting":
                if self.cfg.alo_exit_wait_sec > 0.0:
                    self._sleep(float(self.cfg.alo_exit_wait_sec))
                try:
                    oo = self.testnet_info.open_orders(self.account_address)
                    open_oids = {int(o["oid"]) for o in (oo or []) if isinstance(o, Mapping) and o.get("oid") is not None}
                except Exception:
                    open_oids = set()
                if int(r["oid"]) in open_oids:
                    try:
                        executor.exchange_client.cancel_by_oid([(coin, int(r["oid"]))])
                    except Exception:
                        pass
                    b2 = _extract_bbo(self.testnet_info.l2_book(coin)) or bbo
                    spx = (b2["best_ask"] * 1.003 if ib else b2["best_bid"] * 0.997) if b2 else px
                    r = self._submit_leg(
                        executor, coin=coin, is_buy=ib, px=spx, sz=abs(ssz), tif="Ioc", reduce_only=True,
                        cloid=HyperliquidExecutor.deterministic_cloid(slot_id, coin, "X", role="ws_ei"),
                        position_abs_sz=abs(ssz),
                    )
                else:
                    r["state"] = "filled"
            if r.get("ok") and r.get("state") == "filled":
                epx = float(r.get("avg_px") or px)
                fee = abs(ssz * epx) * self.fee_schedule.effective_rate(is_spot=False, is_maker=bool(r.get("is_maker", True)))
                pnl_tot += ssz * (epx - float(info["entry_px"])) - fee - float(info.get("entry_fee_usd", 0.0))
        self.state["testnet_slots_closed"] += 1
        return {"realized_pnl_usd": round(pnl_tot, 6)}

    def observe_trade_event(self, ev: WsTradeEvent) -> None:
        """Zero-lookahead real Mainnet trade-tape Alo fill detector for pending shadow entries."""
        pending_list = self.state.get("pending_shadow_alo") or []
        if not pending_list or ev.px <= 0.0:
            return
        t_ts = int(ev.event_ts_ms or ev.receipt_ts_ms)
        for p in pending_list:
            # Strict zero-lookahead: ONLY prints strictly AFTER virtual Alo order creation count!
            if t_ts <= int(p["created_ts_ms"]):
                continue
            if ev.coin == p["long_coin"] and not p["long_filled"]:
                if float(ev.px) <= float(p["long_limit_px"]):
                    p["long_filled"] = True
                    p["long_fill_px"] = float(p["long_limit_px"])
                    p["long_is_maker"] = True
            elif ev.coin == p["short_coin"] and not p["short_filled"]:
                if float(ev.px) >= float(p["short_limit_px"]):
                    p["short_filled"] = True
                    p["short_fill_px"] = float(p["short_limit_px"])
                    p["short_is_maker"] = True

    def resolve_pending_shadow_alo(
        self,
        detector: IntraBarCascadeDetector,
        now_ms: int,
    ) -> list[dict[str, Any]]:
        """Promote tape-filled Alo entries to open_slots; handle anti-legging Ioc & strict no-chase skips."""
        pending_list = list(self.state.get("pending_shadow_alo") or [])
        if not pending_list:
            return []
        still_pending: list[dict[str, Any]] = []
        opened_now: list[dict[str, Any]] = []
        for p in pending_list:
            both_filled = bool(p["long_filled"] and p["short_filled"])
            expired = now_ms >= int(p["deadline_ts_ms"])
            if not both_filled and not expired:
                still_pending.append(p)
                continue

            lc, sc = str(p["long_coin"]), str(p["short_coin"])
            if not p["long_filled"] and not p["short_filled"]:
                # Case C: Neither leg hit by real Mainnet tape -> strict no-chase skip (0 exposure, 0 fees)
                self.state["shadow_missed_alo_pairs"] = int(self.state.get("shadow_missed_alo_pairs") or 0) + 1
                if self.coordinator is not None:
                    self.coordinator.release_slot(str(p["slot_id"]), realized_pnl_usd=0.0, now_ms=now_ms)
                self.journal.append({
                    "type": "PHASE5_WS_ALO_MISSED_SKIP",
                    "ts_ms": now_ms,
                    "slot_id": p["slot_id"],
                    "pair_id": p["pair_id"],
                })
                continue

            # Case A (both Alo maker) or Case B (1 Alo maker + 1 anti-legging Ioc taker at live L2!)
            l_maker = bool(p["long_filled"])
            s_maker = bool(p["short_filled"])
            if not l_maker:
                l_l2 = detector._latest_l2.get(lc)
                p["long_fill_px"] = float(l_l2.best_ask) if l_l2 is not None else float(p["long_limit_px"]) * 1.0005
                p["long_is_maker"] = False
                self.state["shadow_ioc_hedge_legs"] = int(self.state.get("shadow_ioc_hedge_legs") or 0) + 1
            else:
                self.state["shadow_alo_legs_filled"] = int(self.state.get("shadow_alo_legs_filled") or 0) + 1

            if not s_maker:
                s_l2 = detector._latest_l2.get(sc)
                p["short_fill_px"] = float(s_l2.best_bid) if s_l2 is not None else float(p["short_limit_px"]) * 0.9995
                p["short_is_maker"] = False
                self.state["shadow_ioc_hedge_legs"] = int(self.state.get("shadow_ioc_hedge_legs") or 0) + 1
            else:
                self.state["shadow_alo_legs_filled"] = int(self.state.get("shadow_alo_legs_filled") or 0) + 1

            leg_ntl = 0.5 * float(p["slot_notional_usd"])
            entry_fee = (
                leg_ntl * self.fee_schedule.effective_rate(is_spot=False, is_maker=l_maker)
                + leg_ntl * self.fee_schedule.effective_rate(is_spot=False, is_maker=s_maker)
            )
            sl_obj = {
                "slot_id": p["slot_id"],
                "pair_id": p["pair_id"],
                "long_coin": lc,
                "short_coin": sc,
                "entry_ts_ms": now_ms,
                "expire_ts_ms": now_ms + int(p["expected_hold_minutes"]) * _MIN_MS,
                "last_funding_hour_bucket": now_ms // _HOUR_MS,
                "accrued_funding_usd": 0.0,
                "slot_notional_usd": float(p["slot_notional_usd"]),
                "sizing_equity_usd": float(p["sizing_equity_usd"]),
                "long_z": p["long_z"],
                "short_z": p["short_z"],
                "long_vol_mult": p["long_vol_mult"],
                "short_vol_mult": p["short_vol_mult"],
                "shadow_entry_px": {lc: float(p["long_fill_px"]), sc: float(p["short_fill_px"])},
                "shadow_entry_maker": {lc: l_maker, sc: s_maker},
                "shadow_entry_fee_usd": round(entry_fee, 6),
                "fill_mode": "tape_alo_100" if (l_maker and s_maker) else "tape_alo_ioc_hedge",
                "testnet_live": False,
                "testnet_status": "shadow_tape_verified",
                "testnet_legs": {},
                "testnet_entry_fees_usd": 0.0,
            }
            self.state["open_slots"].append(sl_obj)
            self.state["shadow_slots_opened"] += 1
            opened_now.append(sl_obj)
            self.journal.append({
                "type": "PHASE5_WS_SLOT_OPENED",
                "ts_ms": now_ms,
                "slot_id": p["slot_id"],
                "pair_id": p["pair_id"],
                "long_coin": lc,
                "short_coin": sc,
                "fill_mode": sl_obj["fill_mode"],
                "shadow_entry_fee_usd": sl_obj["shadow_entry_fee_usd"],
                "testnet_live": False,
            })

        self.state["pending_shadow_alo"] = still_pending
        return opened_now

    def _accrue_hourly_shadow_funding(self, detector: IntraBarCascadeDetector, now_ms: int) -> None:
        cur_hb = now_ms // _HOUR_MS
        for sl in self.state.get("open_slots") or []:
            last_hb = int(sl.get("last_funding_hour_bucket") or (int(sl["entry_ts_ms"]) // _HOUR_MS))
            if cur_hb > last_hb:
                hours_elapsed = min(6, cur_hb - last_hb)
                lc, sc = str(sl["long_coin"]), str(sl["short_coin"])
                leg_ntl = 0.5 * float(sl["slot_notional_usd"])
                l_ctx = detector._latest_ctx.get(lc)
                s_ctx = detector._latest_ctx.get(sc)
                l_fr = float(l_ctx.funding_rate) if l_ctx is not None else float(detector.baselines.get(lc).seed_funding_rate if lc in detector.baselines else 0.0)
                s_fr = float(s_ctx.funding_rate) if s_ctx is not None else float(detector.baselines.get(sc).seed_funding_rate if sc in detector.baselines else 0.0)
                # Long pays +l_fr (earns if l_fr < 0), Short receives +s_fr
                delta_fund = float(hours_elapsed) * leg_ntl * (s_fr - l_fr)
                sl["accrued_funding_usd"] = round(float(sl.get("accrued_funding_usd") or 0.0) + delta_fund, 6)
                sl["last_funding_hour_bucket"] = cur_hb

    def process_eval_tick(
        self,
        detector: IntraBarCascadeDetector,
        now_ms: int,
        *,
        unified_equity_usd: Optional[float] = None,
    ) -> dict[str, Any]:
        """Run one deterministic intra-bar evaluation tick (tape fills + funding + exits + entries)."""
        halted, halt_reason = self.is_halted()
        eq = unified_equity_usd
        if eq is None and self.execute_testnet and self.account_address:
            try:
                snap: UnifiedEquitySnapshot = fetch_unified_account_equity(self.testnet_info, self.account_address)
                eq = float(snap.unified_equity_usd)
                self.state["current_unified_equity_usd"] = round(eq, 6)
            except Exception:
                eq = float(self.state.get("current_unified_equity_usd") or self.cfg.shadow_equity_usd)
        eff_eq = (
            float(eq)
            if (eq is not None and eq > 0.0)
            else float(self.state.get("shadow_virtual_equity_usd") or self.cfg.shadow_equity_usd)
        )
        executor = self._ensure_testnet_executor(eff_eq)

        # 0) Resolve any pending tape-verified Alo shadow entries & accrue live hourly funding
        opened_now: list[dict[str, Any]] = []
        if self.cfg.tape_verify_alo_shadow and not self.execute_testnet:
            opened_now.extend(self.resolve_pending_shadow_alo(detector, now_ms))
        self._accrue_hourly_shadow_funding(detector, now_ms)

        # 1) Expire open slots whose hold_minutes elapsed (scored at real live L2 BBO + real funding!)
        remaining = []
        used_coins: set[str] = set()
        for p in self.state.get("pending_shadow_alo") or []:
            used_coins.add(str(p["long_coin"]))
            used_coins.add(str(p["short_coin"]))
        closed_now = []
        for sl in list(self.state.get("open_slots") or []):
            if now_ms >= int(sl["expire_ts_ms"]):
                lc, sc = str(sl["long_coin"]), str(sl["short_coin"])
                ntl = float(sl["slot_notional_usd"])
                leg_ntl = 0.5 * ntl
                l_en, s_en = float(sl["shadow_entry_px"][lc]), float(sl["shadow_entry_px"][sc])
                l_l2 = detector._latest_l2.get(lc)
                s_l2 = detector._latest_l2.get(sc)
                # Passive Alo exit fills at best_ask for long close, best_bid for short close
                l_ex = float(l_l2.best_ask) if l_l2 is not None else float(detector._latest_mid.get(lc, (0, l_en))[1])
                s_ex = float(s_l2.best_bid) if s_l2 is not None else float(detector._latest_mid.get(sc, (0, s_en))[1])
                sh_gross = leg_ntl * ((l_ex - l_en) / max(1e-9, l_en)) - leg_ntl * ((s_ex - s_en) / max(1e-9, s_en))
                entry_fee = float(
                    sl.get("shadow_entry_fee_usd")
                    if sl.get("shadow_entry_fee_usd") is not None
                    else ntl * self.fee_schedule.effective_rate(is_spot=False, is_maker=True)
                )
                exit_fee = ntl * self.fee_schedule.effective_rate(is_spot=False, is_maker=True)
                sh_fee = entry_fee + exit_fee
                sh_fund = float(sl.get("accrued_funding_usd") or 0.0)
                sh_net = sh_gross - sh_fee + sh_fund
                t_net = 0.0
                if sl.get("testnet_live") and executor is not None:
                    ex_r = self._execute_testnet_exit(executor, sl)
                    t_net = float(ex_r.get("realized_pnl_usd", 0.0))
                self.state["shadow_slots_closed"] += 1
                self.state["realized_shadow_pnl_usd"] = round(float(self.state["realized_shadow_pnl_usd"]) + sh_net, 6)
                self.state["realized_shadow_fees_usd"] = round(float(self.state["realized_shadow_fees_usd"]) + sh_fee, 6)
                self.state["realized_shadow_funding_usd"] = round(float(self.state.get("realized_shadow_funding_usd") or 0.0) + sh_fund, 6)
                self.state["realized_testnet_pnl_usd"] = round(float(self.state["realized_testnet_pnl_usd"]) + t_net, 6)

                # Update live compounding equity & $100 / $250 / $600 pilot tracks
                eq_at_en = float(sl.get("sizing_equity_usd") or eff_eq)
                ret_eq = sh_net / max(1.0, eq_at_en)
                cur_veq = max(0.0, float(self.state.get("shadow_virtual_equity_usd") or self.cfg.shadow_equity_usd) + sh_net)
                pk_veq = max(float(self.state.get("shadow_peak_equity_usd") or self.cfg.shadow_equity_usd), cur_veq)
                dd_v = ((pk_veq - cur_veq) / max(1e-12, pk_veq)) * 100.0
                self.state["shadow_virtual_equity_usd"] = round(cur_veq, 6)
                self.state["shadow_peak_equity_usd"] = round(pk_veq, 6)
                self.state["shadow_max_drawdown_pct"] = round(max(float(self.state.get("shadow_max_drawdown_pct") or 0.0), dd_v), 4)
                self._update_compounding_tracks(ret_eq)

                rec = {
                    "slot_id": sl["slot_id"], "pair_id": sl["pair_id"], "long_coin": lc, "short_coin": sc,
                    "entry_ts_ms": int(sl["entry_ts_ms"]), "exit_ts_ms": now_ms,
                    "shadow_gross_pnl_usd": round(sh_gross, 6), "shadow_fee_usd": round(sh_fee, 6),
                    "shadow_funding_usd": round(sh_fund, 6), "shadow_net_pnl_usd": round(sh_net, 6),
                    "testnet_net_pnl_usd": round(t_net, 6),
                    "mode": "live_testnet" if sl.get("testnet_live") else str(sl.get("fill_mode") or "shadow_l2"),
                }
                self.state["closed_trades"].append(rec)
                closed_now.append(rec)
                if self.coordinator is not None:
                    self.coordinator.release_slot(str(sl["slot_id"]), realized_pnl_usd=sh_net, now_ms=now_ms)
                self.journal.append({"type": "PHASE5_WS_SLOT_CLOSED", "ts_ms": now_ms, **rec})
            else:
                remaining.append(sl)
                used_coins.add(str(sl["long_coin"]))
                used_coins.add(str(sl["short_coin"]))
        self.state["open_slots"] = remaining

        # 2) Detect new intra-bar liquidation cascades
        total_committed = len(remaining) + len(self.state.get("pending_shadow_alo") or [])
        slots_avail = max(0, int(self.cfg.max_slots) - total_committed)
        sigs = detector.evaluate_tick(now_ms, used_coins=used_coins, slots_available=slots_avail)
        self.state["signals_detected"] += len(sigs)

        slot_ntl, sizing_ok, _ = compute_slot_pair_notional_usd(
            eff_eq,
            target_leverage=float(self.cfg.target_leverage),
            n_slots=int(self.cfg.max_slots),
            reserve_cash_frac=float(self.cfg.reserve_cash_frac),
            max_leverage_cap=float(self.cfg.max_leverage_cap),
        )
        if not halted and sizing_ok:
            for sig in sigs:
                slot_id = f"ws5-{now_ms}-{sig.long_coin}-{sig.short_coin}"
                if self.coordinator is not None:
                    alloc = self.coordinator.request_slot_allocation(
                        engine_id="engine2_ws",
                        slot_id=slot_id,
                        slot_type="ws_cascade",
                        target_weights={sig.long_coin: 0.5, sig.short_coin: -0.5},
                        requested_notional_usd=slot_ntl,
                        equity_usd=eff_eq,
                        now_ms=now_ms,
                    )
                    if not alloc.approved:
                        continue
                if self.cfg.tape_verify_alo_shadow and not self.execute_testnet:
                    # Enqueue zero-lookahead trade-tape Alo verification over alo_entry_wait_sec!
                    self.state["pending_shadow_alo"].append({
                        "slot_id": slot_id,
                        "pair_id": sig.pair_id,
                        "long_coin": sig.long_coin,
                        "short_coin": sig.short_coin,
                        "long_limit_px": sig.long_bid,
                        "short_limit_px": sig.short_ask,
                        "created_ts_ms": now_ms,
                        "deadline_ts_ms": now_ms + int(max(1.0, float(self.cfg.alo_entry_wait_sec)) * 1000.0),
                        "slot_notional_usd": slot_ntl,
                        "sizing_equity_usd": round(eff_eq, 6),
                        "long_z": sig.long_z,
                        "short_z": sig.short_z,
                        "long_vol_mult": sig.long_vol_mult,
                        "short_vol_mult": sig.short_vol_mult,
                        "expected_hold_minutes": sig.expected_hold_minutes,
                        "long_filled": False,
                        "short_filled": False,
                        "long_fill_px": 0.0,
                        "short_fill_px": 0.0,
                        "long_is_maker": True,
                        "short_is_maker": True,
                    })
                    self.journal.append({
                        "type": "PHASE5_WS_ALO_POSTED_SHADOW",
                        "ts_ms": now_ms,
                        "slot_id": slot_id,
                        "pair_id": sig.pair_id,
                        "long_bid": sig.long_bid,
                        "short_ask": sig.short_ask,
                    })
                    continue

                t_res: dict[str, Any] = {"executed": False, "reason": "shadow_only"}
                if executor is not None:
                    t_res = self._execute_testnet_entry(executor, slot_id=slot_id, sig=sig, slot_ntl=slot_ntl)
                sl_obj = {
                    "slot_id": slot_id,
                    "pair_id": sig.pair_id,
                    "long_coin": sig.long_coin,
                    "short_coin": sig.short_coin,
                    "entry_ts_ms": now_ms,
                    "expire_ts_ms": now_ms + int(sig.expected_hold_minutes) * _MIN_MS,
                    "last_funding_hour_bucket": now_ms // _HOUR_MS,
                    "accrued_funding_usd": 0.0,
                    "slot_notional_usd": slot_ntl,
                    "sizing_equity_usd": round(eff_eq, 6),
                    "long_z": sig.long_z,
                    "short_z": sig.short_z,
                    "long_vol_mult": sig.long_vol_mult,
                    "short_vol_mult": sig.short_vol_mult,
                    "shadow_entry_px": {sig.long_coin: sig.long_bid, sig.short_coin: sig.short_ask},
                    "shadow_entry_maker": {sig.long_coin: True, sig.short_coin: True},
                    "shadow_entry_fee_usd": round(slot_ntl * self.fee_schedule.effective_rate(is_spot=False, is_maker=True), 6),
                    "fill_mode": "shadow_l2",
                    "testnet_live": bool(t_res.get("executed")),
                    "testnet_status": str(t_res.get("reason", "filled")),
                    "testnet_legs": t_res.get("legs") or {},
                    "testnet_entry_fees_usd": float(t_res.get("entry_fees_usd", 0.0)),
                }
                self.state["open_slots"].append(sl_obj)
                self.state["shadow_slots_opened"] += 1
                opened_now.append(sl_obj)
                self.journal.append({
                    "type": "PHASE5_WS_SLOT_OPENED", "ts_ms": now_ms, "slot_id": slot_id,
                    "pair_id": sig.pair_id, "long_coin": sig.long_coin, "short_coin": sig.short_coin,
                    "long_z": sig.long_z, "short_z": sig.short_z, "testnet_live": bool(t_res.get("executed")),
                })

        self.state["eval_ticks"] += 1
        self.state["last_eval_utc"] = datetime.now(timezone.utc).isoformat()
        self.state["tracked_coins"] = sorted(detector.baselines.keys())
        self._save_state()

        scorecard = {
            "status": "HALTED" if halted else "OK",
            "halt_reason": halt_reason,
            "mode": "live_testnet" if self.execute_testnet else ("mainnet_tape_verified_shadow" if self.cfg.tape_verify_alo_shadow else "shadow_l2_only"),
            "live_trading_enabled": False,
            "mainnet_read_only": True,
            "mainnet_exchange_calls": 0,
            "opened_now": len(opened_now),
            "closed_now": len(closed_now),
            "pending_alo_now": len(self.state.get("pending_shadow_alo") or []),
            "state": self.state,
            "journal_head_hash": self.journal.head_hash(),
        }
        _atomic_write_json(Path(self.cfg.scorecard_json), scorecard)
        self.render_status_markdown()
        return scorecard

    def render_status_markdown(self) -> None:
        st = self.state
        alo_f = int(st.get("shadow_alo_legs_filled") or 0)
        ioc_f = int(st.get("shadow_ioc_hedge_legs") or 0)
        tot_f = alo_f + ioc_f
        maker_pct = (alo_f / float(tot_f) * 100.0) if tot_f > 0 else 0.0
        mode_lbl = (
            "live_testnet"
            if self.execute_testnet
            else ("mainnet_tape_verified_shadow" if self.cfg.tape_verify_alo_shadow else "shadow_l2_only")
        )
        lines = [
            "# Phase 5 Real-Time WebSocket Intra-Bar Cascade Engine Status",
            "",
            f"- **Started (UTC):** `{st.get('started_at_utc')}` | **Last Eval (UTC):** `{st.get('last_eval_utc')}`",
            f"- **Mode:** `{mode_lbl}` | **Target Lev:** `{self.cfg.target_leverage:.1f}x` (`{self.cfg.max_slots}` slots) | **Mainnet Lock:** `live_trading_enabled: false` (`0` Mainnet orders)",
            f"- **Blue-Chip Tracked Coins ({len(st.get('tracked_coins') or [])}):** `{', '.join(st.get('tracked_coins') or [])}`",
            "",
            "| Metric | Value |",
            "|---|---:|",
            f"| WS Frames Processed / Eval Ticks | `{st['ws_messages_processed']}` / `{st['eval_ticks']}` |",
            f"| Live L2/Ctx/1m-Trade Rows Recorded | `{st['recorder_rows_written']}` |",
            f"| Intra-Bar Cascade Signals Detected | `{st['signals_detected']}` |",
            f"| Shadow Slots Opened / Closed / Pending `Alo` | `{st['shadow_slots_opened']}` / `{st['shadow_slots_closed']}` / `{len(st.get('pending_shadow_alo') or [])}` |",
            f"| Tape-Verified `Alo` Legs / Anti-Leg `Ioc` Legs / Missed No-Chase Pairs | `{alo_f}` / `{ioc_f}` / `{int(st.get('shadow_missed_alo_pairs') or 0)}` (`{maker_pct:.1f}%` Maker) |",
            f"| Realized Shadow Net PnL (Fees / Live Funding) | `${float(st['realized_shadow_pnl_usd']):+.4f}` (`${float(st['realized_shadow_fees_usd']):.4f}` / `${float(st.get('realized_shadow_funding_usd') or 0.0):+.4f}`) |",
            f"| Virtual Compounding Shadow Equity (Start -> Now, Max DD) | `${float(st.get('shadow_starting_equity_usd') or self.cfg.shadow_equity_usd):.2f}` -> `${float(st.get('shadow_virtual_equity_usd') or self.cfg.shadow_equity_usd):.2f}` (`{float(st.get('shadow_max_drawdown_pct') or 0.0):.2f}%` DD) |",
            f"| Currently Open Intra-Bar Slots | `{len(st.get('open_slots') or [])}` / `{self.cfg.max_slots}` |",
            "",
        ]
        tracks = st.get("compounding_tracks") or {}
        if tracks:
            lines.extend([
                "## Live Mainnet Shadow Compounding Tracks ($100 / $250 / $600 Pilot Sizes)",
                "",
                "| Pilot Start ($) | Live Compounded Equity ($) | Net ROI (%) | Max DD (%) |",
                "|---:|---:|---:|---:|",
            ])
            for tk in ("100", "250", "600"):
                tv = tracks.get(tk)
                if tv:
                    lines.append(
                        f"| `${float(tv['start']):.0f}` | `${float(tv['equity']):.2f}` | `{float(tv['roi_pct']):+.2f}%` | `{float(tv['max_dd_pct']):.2f}%` |"
                    )
            lines.append("")
        closed = (st.get("closed_trades") or [])[-10:]
        if closed:
            lines.extend([
                "## Recent Closed Intra-Bar Trades (Last 10)",
                "",
                "| Slot ID | Pair | Long / Short | Net PnL ($) | Fees ($) | Funding ($) | Fill Mode |",
                "|---|---|---|---:|---:|---:|---|",
            ])
            for c in closed:
                lines.append(
                    f"| `{c['slot_id']}` | `{c['pair_id']}` | `+{c['long_coin']} / -{c['short_coin']}` | "
                    f"{float(c['shadow_net_pnl_usd']):+.4f} | {float(c.get('shadow_fee_usd', 0.0)):.4f} | "
                    f"{float(c.get('shadow_funding_usd', 0.0)):+.4f} | `{c['mode']}` |"
                )
            lines.append("")
        out = Path(self.cfg.status_markdown)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(lines), encoding="utf-8")


def build_ws_subscriptions(coins: Sequence[str]) -> list[dict[str, Any]]:
    """Build Hyperliquid WS subscription list (allMids + trades + l2Book + activeAssetCtx)."""
    subs: list[dict[str, Any]] = [sub_all_mids()]
    for c in coins:
        subs.append(sub_trades(c))
        subs.append(sub_l2_book(c))
        subs.append(sub_active_asset_ctx(c))
    return subs


def create_seeded_detector(
    cfg: WsCascadeConfig,
    info_client: InfoClient,
) -> tuple[IntraBarCascadeDetector, ExchangeSpecsRegistry]:
    """Fetch 14-day blue-chip baselines and seed 15m/1m trailing mids so detector starts hot."""
    baselines, specs = fetch_bluechip_baselines(
        info_client,
        top_coins=cfg.top_coins,
        min_24h_vol_usd=cfg.min_24h_vol_usd,
        min_max_leverage=cfg.min_max_leverage,
        window_minutes=cfg.window_minutes,
    )
    detector = IntraBarCascadeDetector(cfg, baselines)
    now_ms = int(time.time() * 1000)
    seed_start = now_ms - max(30, int(cfg.window_minutes) + 15) * _MIN_MS
    for coin in sorted(baselines.keys()):
        try:
            bars_1m = info_client.candle_snapshot(coin, "1m", seed_start, now_ms)
            for b in bars_1m or []:
                t_close = int(b["T"]) + 1
                if t_close <= now_ms:
                    px_c = float(b["c"])
                    detector.seed_price_point(coin, t_close, px_c)
                    vol_u = float(b.get("v") or 0.0) * px_c
                    if vol_u > 0.0:
                        detector.seed_trade_volume(coin, t_close, vol_u)
        except Exception:
            detector.seed_price_point(coin, now_ms - int(cfg.window_minutes) * _MIN_MS, baselines[coin].seed_mid_px)
    return detector, specs
