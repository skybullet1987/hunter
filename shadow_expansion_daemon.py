#!/usr/bin/env python3
"""
POLYMARKET 4-SLEEVE EXPANSION LIVE SHADOW-TRADING & TELEMETRY DAEMON
====================================================================
Continuously streams live Binance Spot + Polymarket Gamma/CLOB L2 orderbooks across:
  - Sleeve S1 (Rank #1): Q4 (:45-:00) Cross-Horizon 15m vs 1h Dominance Box & Corridor Lag
  - Sleeve S2 (Rank #2): Chainlink 60s-TWAP Final-Minute Locking (5m & 15m sub-hourly candles)
  - Sleeve S3 (Rank #3): High-Beta Altcoin Up/Down (SOL 5m/15m/1h Lead-Lag + HYPE spread monitor)
  - Sleeve S4 (Rank #4): Daily Multi-Strike Ladders (BTC/ETH/SOL Above $K digital fair-value vs CLOB)

Writes real-time JSONL telemetry and virtual shadow-trade fills/settlements to:
  C:/Users/Anton/source/repos/Dominus/data/polymarket/
"""
import collections
import json
import math
import os
import re
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DATA_DIR = Path(r"C:\Users\Anton\source\repos\Dominus\data\polymarket")
DATA_DIR.mkdir(parents=True, exist_ok=True)

STATE_FILE = DATA_DIR / "shadow_expansion_state.json"
TRADES_LEDGER = DATA_DIR / "shadow_expansion_trades.jsonl"
Q4_LEDGER = DATA_DIR / "shadow_q4_cross_horizon_dominance.jsonl"
TWAP_LEDGER = DATA_DIR / "shadow_chainlink_twap_locks.jsonl"
ALT_LEDGER = DATA_DIR / "shadow_altcoin_leadlag.jsonl"
STRIKE_LEDGER = DATA_DIR / "shadow_daily_strike_svi.jsonl"

GAMMA_URL = "https://gamma-api.polymarket.com"
CLOB_URL = "https://clob.polymarket.com"
BINANCE_URL = "https://data-api.binance.vision"

FEE_RATE = 0.07  # crypto_fees_v2
REFERENCE_TICKET_USD = 50.0

ASSETS = {
    "BTC": {
        "symbol": "BTCUSDT",
        "sigma_1h": 0.0050,
        "slugs": {
            "5m": "btc-up-or-down-5m",
            "15m": "btc-up-or-down-15m",
            "1h": "btc-up-or-down-hourly",
            "strikes": "btc-multi-strikes-weekly",
        },
    },
    "ETH": {
        "symbol": "ETHUSDT",
        "sigma_1h": 0.0068,
        "slugs": {
            "5m": "eth-up-or-down-5m",
            "15m": "eth-up-or-down-15m",
            "1h": "eth-up-or-down-hourly",
            "strikes": "ethereum-multi-strikes-weekly",
        },
    },
    "SOL": {
        "symbol": "SOLUSDT",
        "sigma_1h": 0.0095,
        "slugs": {
            "5m": "sol-up-or-down-5m",
            "15m": "sol-up-or-down-15m",
            "1h": "solana-up-or-down-hourly",
            "strikes": "solana-multi-strikes-weekly",
        },
    },
    "HYPE": {
        "symbol": "HYPEUSDT",
        "sigma_1h": 0.0120,
        "slugs": {
            "5m": "hype-up-or-down-5m",
            "15m": "hype-up-or-down-15m",
            "1h": "hype-up-or-down-hourly",
        },
    },
}


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def fetch_json(url: str, timeout: float = 4.0) -> Any:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "PolymarketShadowExpansionDaemon/3.5", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def append_jsonl(path: Path, rec: Dict[str, Any]) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")


def walk_l2_asks(asks_raw: List[Dict[str, Any]], notional_usd: float, fee_rate: float = FEE_RATE) -> Dict[str, Any]:
    asks = sorted([(float(a["price"]), float(a["size"])) for a in asks_raw if float(a.get("size", 0)) > 0], key=lambda x: x[0])
    if not asks:
        return {"filled": False, "best_ask": 1.0, "vwap": None, "eff_px": None, "slip_cents": None, "fee_usd": 0.0, "shares": 0.0, "l1_usd": 0.0}
    best_ask = asks[0][0]
    l1_usd = round(best_ask * asks[0][1], 2)
    spent = 0.0
    shares = 0.0
    fees = 0.0
    for px, sz in asks:
        take = min(notional_usd - spent, px * sz)
        sh = take / px
        fee = sh * fee_rate * px * (1.0 - px)
        spent += take
        shares += sh
        fees += fee
        if spent >= notional_usd - 1e-6:
            break
    if spent < notional_usd * 0.95 or shares <= 0:
        return {"filled": False, "best_ask": best_ask, "vwap": None, "eff_px": None, "slip_cents": None, "fee_usd": 0.0, "shares": 0.0, "l1_usd": l1_usd}
    vwap = spent / shares
    eff_px = (spent + fees) / shares
    return {
        "filled": True,
        "best_ask": round(best_ask, 4),
        "vwap": round(vwap, 4),
        "eff_px": round(eff_px, 4),
        "slip_cents": round((vwap - best_ask) * 100.0, 2),
        "fee_usd": round(fees, 4),
        "shares": round(shares, 4),
        "l1_usd": l1_usd,
    }


class ShadowExpansionDaemon:
    def __init__(self):
        self.spot_prices: Dict[str, float] = {}
        self.spot_history: Dict[str, collections.deque] = {
            a: collections.deque(maxlen=300) for a in ASSETS
        }  # (ts, px)
        self.active_markets: Dict[str, Dict[str, Any]] = {}  # key: f"{asset}_{horizon}"
        self.strike_ladders: Dict[str, Dict[str, Any]] = {}  # key: asset
        self.candle_opens: Dict[str, float] = {}  # key: f"{asset}_{horizon}_{open_ts}"
        self.last_discovery_ts: float = 0.0

        self.open_positions: Dict[str, Dict[str, Any]] = {}
        self.closed_positions: List[Dict[str, Any]] = []
        self.traded_market_ids: set = set()
        self.loss_locked_market_ids: set = set()
        self.Rejections_and_vetoes: Dict[str, int] = collections.defaultdict(int)
        self.telemetry_counts: Dict[str, int] = collections.defaultdict(int)
        self.sleeve_stats: Dict[str, Dict[str, Any]] = {
            "S1_Q4_DOMINANCE": {"signals": 0, "entries": 0, "wins": 0, "losses": 0, "realized_pnl_usd": 0.0},
            "S2_TWAP_60S_LOCK": {"signals": 0, "entries": 0, "wins": 0, "losses": 0, "realized_pnl_usd": 0.0},
            "S3_ALTCOIN_LEAD_LAG": {"signals": 0, "entries": 0, "wins": 0, "losses": 0, "realized_pnl_usd": 0.0, "hype_vetoes": 0},
            "S4_DAILY_STRIKE_SVI": {"signals": 0, "entries": 0, "wins": 0, "losses": 0, "realized_pnl_usd": 0.0},
        }
        self.started_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        self.load_existing_state()

    def load_existing_state(self) -> None:
        if not STATE_FILE.exists():
            return
        try:
            st = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            self.started_at = st.get("started_at", self.started_at)
            for k, v in st.get("telemetry_snapshots_logged", {}).items():
                self.telemetry_counts[k] = int(v)
            for k, v in st.get("sleeve_summary", {}).items():
                if k in self.sleeve_stats and isinstance(v, dict):
                    self.sleeve_stats[k].update(v)
            for p in st.get("open_positions", []):
                if isinstance(p, dict) and "trade_id" in p:
                    self.open_positions[p["trade_id"]] = p
            for p in st.get("recent_closed_positions", []):
                if isinstance(p, dict):
                    self.closed_positions.append(p)
                    if p.get("market_id"):
                        self.traded_market_ids.add(str(p["market_id"]))
                        if p.get("won") is False:
                            self.loss_locked_market_ids.add(str(p["market_id"]))
            for mid in st.get("traded_market_ids", []):
                self.traded_market_ids.add(str(mid))
            for mid in st.get("loss_locked_market_ids", []):
                self.loss_locked_market_ids.add(str(mid))
            if TRADES_LEDGER.exists():
                with open(TRADES_LEDGER, "r", encoding="utf-8", errors="replace") as lf:
                    for line in lf:
                        if not line.strip():
                            continue
                        try:
                            rec = json.loads(line)
                            mid = str(rec.get("market_id") or "")
                            if mid:
                                self.traded_market_ids.add(mid)
                                if rec.get("won") is False:
                                    self.loss_locked_market_ids.add(mid)
                        except Exception:
                            pass
        except Exception:
            pass

    def update_spots(self) -> None:
        now = time.time()
        for asset, cfg in ASSETS.items():
            sym = cfg["symbol"]
            px = 0.0
            try:
                if asset != "HYPE":
                    d = fetch_json(f"{BINANCE_URL}/api/v3/ticker/price?symbol={sym}", timeout=2.5)
                    px = float(d["price"])
            except Exception:
                pass
            if px <= 0:
                try:
                    # Fallback to Coinbase public ticker (works for BTC, ETH, SOL, HYPE)
                    d = fetch_json(f"https://api.exchange.coinbase.com/products/{asset}-USD/ticker", timeout=2.5)
                    px = float(d.get("price") or 0.0)
                except Exception:
                    pass
            if px > 0:
                self.spot_prices[asset] = px
                self.spot_history[asset].append((now, px))
                while self.spot_history[asset] and (now - self.spot_history[asset][0][0]) > 120.0:
                    self.spot_history[asset].popleft()

    def get_rolling_60s_twap(self, asset: str, now: float, min_ts: Optional[float] = None) -> float:
        lo = (now - 60.0) if min_ts is None else max(now - 60.0, min_ts)
        hist = [px for ts, px in self.spot_history.get(asset, []) if lo <= ts <= now]
        if not hist:
            past = [px for ts, px in self.spot_history.get(asset, []) if ts <= now]
            return past[-1] if past else self.spot_prices.get(asset, 0.0)
        return sum(hist) / len(hist)

    def get_recent_return_bps(self, asset: str, window_sec: float, now: float) -> float:
        hist = self.spot_history.get(asset, [])
        if len(hist) < 2:
            return 0.0
        cur_px = hist[-1][1]
        ref_px = None
        for ts, px in hist:
            if (now - ts) <= window_sec:
                ref_px = px
                break
        if not ref_px or ref_px <= 0:
            return 0.0
        return ((cur_px - ref_px) / ref_px) * 10000.0

    def get_candle_open(self, asset: str, horizon: str, open_ts: int) -> float:
        key = f"{asset}_{horizon}_{open_ts}"
        if key in self.candle_opens and self.candle_opens[key] > 0:
            return self.candle_opens[key]
        if asset != "HYPE":
            interval = {"5m": "5m", "15m": "15m", "1h": "1h"}.get(horizon, "15m")
            try:
                url = f"{BINANCE_URL}/api/v3/klines?symbol={ASSETS[asset]['symbol']}&interval={interval}&startTime={open_ts * 1000}&limit=1"
                data = fetch_json(url, timeout=2.5)
                if data:
                    op = float(data[0][1])
                    self.candle_opens[key] = op
                    return op
            except Exception:
                pass
        try:
            gran = {"5m": 300, "15m": 900, "1h": 3600}.get(horizon, 300)
            cb_url = f"https://api.exchange.coinbase.com/products/{asset}-USD/candles?granularity={gran}"
            cb_data = fetch_json(cb_url, timeout=2.5)
            if isinstance(cb_data, list):
                for row in cb_data:
                    # Coinbase format: [time, low, high, open, close, volume]
                    if isinstance(row, list) and len(row) >= 5 and abs(int(row[0]) - open_ts) <= 60:
                        op = float(row[3])
                        self.candle_opens[key] = op
                        return op
        except Exception:
            pass
        # Fallback to earliest recorded spot in window or current spot
        sp = self.spot_prices.get(asset, 0.0)
        if sp > 0 and time.time() >= open_ts:
            self.candle_opens[key] = sp
        return self.candle_opens.get(key, 0.0)

    def discover_markets(self) -> None:
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        dur_map = {"5m": 300, "15m": 900, "1h": 3600}

        for asset, cfg in ASSETS.items():
            for horizon, s_slug in cfg["slugs"].items():
                if horizon == "strikes":
                    try:
                        url = f"{GAMMA_URL}/events?series_slug={s_slug}&closed=false&end_date_min={now_iso}&order=endDate&ascending=true&limit=3"
                        evts = fetch_json(url, timeout=3.5)
                        if evts:
                            ev = evts[0]
                            end_str = ev.get("endDate") or ""
                            end_dt = datetime.fromisoformat(end_str.replace("Z", "+00:00"))
                            secs_left = (end_dt - now_dt).total_seconds()
                            sub_mkts = []
                            for m in ev.get("markets", []):
                                q = m.get("question") or m.get("groupItemTitle") or ""
                                nums = re.findall(r"\$([0-9,]+(?:\.[0-9]+)?)", q)
                                if not nums:
                                    continue
                                k_val = float(nums[0].replace(",", ""))
                                toks = m.get("clobTokenIds")
                                toks = json.loads(toks) if isinstance(toks, str) else toks
                                if toks and len(toks) >= 2:
                                    sub_mkts.append({
                                        "market_id": str(m.get("id")),
                                        "question": q,
                                        "strike": k_val,
                                        "yes_token": toks[0],
                                        "no_token": toks[1],
                                    })
                            if sub_mkts:
                                self.strike_ladders[asset] = {
                                    "title": ev.get("title"),
                                    "end_dt": end_dt,
                                    "secs_left": secs_left,
                                    "strikes": sub_mkts,
                                }
                    except Exception:
                        pass
                    continue

                key = f"{asset}_{horizon}"
                existing = self.active_markets.get(key)
                if existing and (existing["end_dt"] - now_dt).total_seconds() > 2.0:
                    continue
                try:
                    url = f"{GAMMA_URL}/events?series_slug={s_slug}&closed=false&end_date_min={now_iso}&order=endDate&ascending=true&limit=6"
                    evts = fetch_json(url, timeout=3.5)
                    cands = []
                    for ev in evts:
                        mkts = ev.get("markets", [])
                        if not mkts:
                            continue
                        m = mkts[0]
                        m_end = m.get("endDate") or ev.get("endDate")
                        if not m_end:
                            continue
                        end_dt = datetime.fromisoformat(m_end.replace("Z", "+00:00"))
                        secs = (end_dt - now_dt).total_seconds()
                        if 2.0 < secs <= dur_map[horizon] * 2:
                            cands.append((secs, ev, m, end_dt))
                    if cands:
                        cands.sort(key=lambda x: x[0])
                        secs, ev, m, end_dt = cands[0]
                        toks = m.get("clobTokenIds")
                        toks = json.loads(toks) if isinstance(toks, str) else toks
                        open_ts = int(end_dt.timestamp()) - dur_map[horizon]
                        open_px = self.get_candle_open(asset, horizon, open_ts)
                        self.active_markets[key] = {
                            "asset": asset,
                            "horizon": horizon,
                            "market_id": str(m.get("id")),
                            "title": ev.get("title"),
                            "end_dt": end_dt,
                            "close_ts": int(end_dt.timestamp()),
                            "open_ts": open_ts,
                            "open_px": open_px,
                            "up_token": toks[0],
                            "down_token": toks[1],
                        }
                except Exception:
                    pass

    def fetch_pair_books(self, up_token: str, down_token: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        b_up = fetch_json(f"{CLOB_URL}/book?token_id={up_token}", timeout=2.5)
        b_dn = fetch_json(f"{CLOB_URL}/book?token_id={down_token}", timeout=2.5)
        return b_up, b_dn

    def extract_top(self, book: Dict[str, Any]) -> Dict[str, Any]:
        bids = sorted([(float(b["price"]), float(b["size"])) for b in book.get("bids", []) if float(b.get("size", 0)) > 0], key=lambda x: -x[0])
        asks = sorted([(float(a["price"]), float(a["size"])) for a in book.get("asks", []) if float(a.get("size", 0)) > 0], key=lambda x: x[0])
        best_bid = bids[0][0] if bids else 0.0
        best_ask = asks[0][0] if asks else 1.0
        ask_sz = asks[0][1] if asks else 0.0
        bid_sz = bids[0][1] if bids else 0.0
        w50 = walk_l2_asks(book.get("asks", []), 50.0)
        w100 = walk_l2_asks(book.get("asks", []), 100.0)
        w250 = walk_l2_asks(book.get("asks", []), 250.0)
        return {
            "best_bid": best_bid,
            "best_ask": best_ask,
            "spread": round(best_ask - best_bid, 4) if (best_bid > 0 and best_ask < 1.0) else 1.0,
            "bid_size_l1": bid_sz,
            "ask_size_l1": ask_sz,
            "l1_ask_usd": round(best_ask * ask_sz, 2),
            "walk_50": w50,
            "walk_100": w100,
            "walk_250": w250,
            "raw_asks": book.get("asks", []),
            "raw_bids": book.get("bids", []),
        }

    def settle_expired_positions(self) -> None:
        now = time.time()
        to_close = []
        for pid, pos in list(self.open_positions.items()):
            # Check early Maker TP / scalp exit for S4 Daily Strikes or sub-hourly positions
            if pos["sleeve"] == "S4_DAILY_STRIKE_SVI" and (now - pos["entry_ts"]) >= 15.0:
                try:
                    bk = fetch_json(f"{CLOB_URL}/book?token_id={pos['token_id']}", timeout=2.5)
                    top = self.extract_top(bk)
                    pos["last_bid"] = top["best_bid"]
                    # Taker scalp exit if best_bid - taker_exit_fee >= entry_eff_px + 0.025
                    exit_bid = top["best_bid"]
                    exit_fee_ps = FEE_RATE * exit_bid * (1.0 - exit_bid) if 0.0 < exit_bid < 1.0 else 0.0
                    if (exit_bid - exit_fee_ps) >= pos["entry_eff_px"] + 0.025:
                        exit_fee_usd = round(pos["shares"] * exit_fee_ps, 4)
                        payout = round(pos["shares"] * exit_bid - exit_fee_usd, 4)
                        pnl = round(payout - pos["notional_usd"] - pos["fee_usd"], 4)
                        pos.update({
                            "status": "CLOSED_SCALP_TP",
                            "closed_ts": now,
                            "exit_price": exit_bid,
                            "exit_fee_usd": exit_fee_usd,
                            "payout_usd": payout,
                            "net_pnl_usd": pnl,
                            "won": pnl > 0,
                        })
                        to_close.append(pid)
                        continue
                except Exception:
                    pass

            if now < pos["close_ts"] + 3.0:
                continue

            # Resolve expired 5m / 15m / 1h position
            asset = pos["asset"]
            horizon = pos["horizon"]
            open_px = pos["open_px"]
            twap_close = self.get_rolling_60s_twap(asset, pos["close_ts"])
            spot_close = self.spot_prices.get(asset, 0.0)
            close_px = twap_close if horizon in ("5m", "15m", "15m_vs_5m") else spot_close
            close_px_1h = close_px
            if asset != "HYPE" and horizon in ("1h", "1h_vs_15m"):
                try:
                    open_1h_ts = pos["close_ts"] - 3600
                    d = fetch_json(f"{BINANCE_URL}/api/v3/klines?symbol={ASSETS[asset]['symbol']}&interval=1h&startTime={open_1h_ts*1000}&limit=1", timeout=2.5)
                    if d:
                        if horizon == "1h":
                            open_px = float(d[0][1])
                        close_px_1h = float(d[0][4])
                        if horizon == "1h":
                            close_px = close_px_1h
                except Exception:
                    pass

            if close_px <= 0 or open_px <= 0:
                continue

            if pos.get("is_q4_box"):
                # Q4 Dominance Box holds long-horizon dominant leg + short-horizon opposite leg
                k_1h = pos["strike_1h"]
                k_15m = pos["strike_15m"]
                px_long = close_px_1h if horizon == "1h_vs_15m" else twap_close
                px_short = twap_close if twap_close > 0 else close_px
                win_1h = (px_long >= k_1h) if pos["dom_leg_side"] == "UP" else (px_long < k_1h)
                win_15m = (px_short >= k_15m) if pos["opp_15m_side"] == "UP" else (px_short < k_15m)
                unit_payout = (1.0 if win_1h else 0.0) + (1.0 if win_15m else 0.0)
                payout = round(pos["shares"] * unit_payout, 4)
                pnl = round(payout - pos["notional_usd"] - pos["fee_usd"], 4)
                pos.update({
                    "status": "SETTLED_Q4_BOX",
                    "closed_ts": now,
                    "close_spot": round(px_short, 4),
                    "close_px_long": round(px_long, 4),
                    "unit_payout": unit_payout,
                    "double_payout_hit": (unit_payout == 2.0),
                    "payout_usd": payout,
                    "net_pnl_usd": pnl,
                    "won": pnl >= 0,
                })
                to_close.append(pid)
            else:
                if horizon == "daily_strike":
                    won_dir = "YES" if close_px >= open_px else "NO"
                else:
                    won_dir = "UP" if close_px >= open_px else "DOWN"
                won = (won_dir == pos["side"])
                payout = round(pos["shares"] * (1.0 if won else 0.0), 4)
                pnl = round(payout - pos["notional_usd"] - pos["fee_usd"], 4)
                pos.update({
                    "status": "SETTLED",
                    "closed_ts": now,
                    "close_spot": round(close_px, 4),
                    "winning_outcome": won_dir,
                    "payout_usd": payout,
                    "net_pnl_usd": pnl,
                    "won": won,
                })
                to_close.append(pid)

        for pid in to_close:
            pos = self.open_positions.pop(pid)
            self.closed_positions.append(pos)
            if pos.get("market_id"):
                self.traded_market_ids.add(str(pos["market_id"]))
                if not pos["won"]:
                    self.loss_locked_market_ids.add(str(pos["market_id"]))
            st = self.sleeve_stats[pos["sleeve"]]
            if pos["won"]:
                st["wins"] += 1
            else:
                st["losses"] += 1
            st["realized_pnl_usd"] = round(st["realized_pnl_usd"] + pos["net_pnl_usd"], 4)
            append_jsonl(TRADES_LEDGER, pos)

    def run_cycle(self) -> None:
        now = time.time()
        now_dt = datetime.now(timezone.utc)
        self.update_spots()
        if now - self.last_discovery_ts >= 12.0 or not self.active_markets:
            self.last_discovery_ts = now
            self.discover_markets()

        btc_ret_10s_bps = self.get_recent_return_bps("BTC", 10.0, now)

        # Poll active 5m, 15m, 1h markets
        books_cache: Dict[str, Dict[str, Any]] = {}
        for key, mkt in list(self.active_markets.items()):
            secs_left = (mkt["end_dt"] - now_dt).total_seconds()
            if secs_left <= 0:
                continue
            asset = mkt["asset"]
            horizon = mkt["horizon"]
            spot = self.spot_prices.get(asset, 0.0)
            if spot <= 0:
                continue
            if mkt["open_px"] <= 0 and now >= mkt["open_ts"]:
                mkt["open_px"] = self.get_candle_open(asset, horizon, mkt["open_ts"])
            open_px = mkt["open_px"]
            if open_px <= 0:
                continue

            # Poll orderbook when in active window:
            # - 5m: always poll when secs_left <= 300
            # - 15m: always poll when secs_left <= 900
            # - 1h: poll when secs_left <= 1200 or for SOL/HYPE
            if secs_left > 1200 and horizon == "1h" and asset in ("BTC", "ETH"):
                continue

            try:
                b_up, b_dn = self.fetch_pair_books(mkt["up_token"], mkt["down_token"])
                top_up = self.extract_top(b_up)
                top_dn = self.extract_top(b_dn)
                books_cache[key] = {"UP": top_up, "DOWN": top_dn, "secs_left": secs_left, "mkt": mkt}
            except Exception:
                continue

            # ------------------------------------------------------------------
            # SLEEVE S2 (Rank #2): Chainlink 60s-TWAP Final-Minute Locking (5m & 15m)
            # ------------------------------------------------------------------
            if horizon in ("5m", "15m") and 3.0 <= secs_left <= 60.0:
                twap_partial = self.get_rolling_60s_twap(asset, now, min_ts=float(mkt["close_ts"]) - 60.0)
                locked_frac = max(0.0, min(1.0, (60.0 - secs_left) / 60.0))
                rem_frac = 1.0 - locked_frac
                proj_twap = locked_frac * twap_partial + rem_frac * spot

                sigma_1s = ASSETS[asset]["sigma_1h"] / 60.0
                sigma_twap_rem = max(1e-7, sigma_1s * rem_frac * math.sqrt(max(secs_left, 1.0) / 3.0))
                sigma_pit_rem = max(1e-7, sigma_1s * math.sqrt(max(secs_left, 1.0)))
                vol_mult = round(sigma_pit_rem / sigma_twap_rem, 2)

                z_twap = ((proj_twap - open_px) / open_px) / sigma_twap_rem
                z_pit = ((spot - open_px) / open_px) / sigma_pit_rem
                p_win_twap = norm_cdf(abs(z_twap))
                p_win_pit = norm_cdf(abs(z_pit))
                win_side = "UP" if proj_twap >= open_px else "DOWN"
                target_top = top_up if win_side == "UP" else top_dn
                best_ask = target_top["best_ask"]
                w50 = target_top["walk_50"]
                vwap_px = w50["vwap"] if (w50["filled"] and w50["vwap"]) else best_ask
                fee_ps = FEE_RATE * vwap_px * (1.0 - vwap_px)
                net_ev = round(p_win_twap - vwap_px - fee_ps, 5)
                dist_twap_bps = abs(proj_twap - open_px) / open_px * 10000.0

                twap_rec = {
                    "timestamp": now_dt.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "asset": asset,
                    "horizon": horizon,
                    "market_id": mkt["market_id"],
                    "secs_left": round(secs_left, 1),
                    "locked_twap_fraction": round(locked_frac, 3),
                    "spot": round(spot, 4),
                    "open_px": round(open_px, 4),
                    "projected_twap": round(proj_twap, 4),
                    "win_side": win_side,
                    "best_ask": best_ask,
                    "spread": target_top["spread"],
                    "l1_ask_usd": target_top["l1_ask_usd"],
                    "slip_50_cents": w50["slip_cents"],
                    "slip_100_cents": target_top["walk_100"]["slip_cents"],
                    "z_twap": round(z_twap, 2),
                    "z_pit": round(z_pit, 2),
                    "vol_reduction_mult": vol_mult,
                    "p_win_twap": round(p_win_twap, 5),
                    "p_win_pit": round(p_win_pit, 5),
                    "net_ev_per_share": net_ev,
                }
                append_jsonl(TWAP_LEDGER, twap_rec)
                self.telemetry_counts["S2_TWAP_60S_LOCK"] += 1

                # Shadow Entry Gate for S2 TWAP Lock:
                # Require asset != HYPE, |z_twap| >= 1.15 (p_win >= 87.5%), vol_mult >= 1.8, dist >= 4 bps,
                # 0.55 <= vwap_px <= 0.94, net_ev >= 0.030, slip_$50 <= 1.5c
                pid = f"S2_{asset}_{horizon}_{mkt['market_id']}"
                if (
                    asset != "HYPE"
                    and pid not in self.open_positions
                    and str(mkt["market_id"]) not in self.traded_market_ids
                    and not any(p.get("market_id") == mkt["market_id"] for p in self.closed_positions)
                    and abs(z_twap) >= 1.15
                    and vol_mult >= 1.80
                    and dist_twap_bps >= 4.0
                    and 0.55 <= vwap_px <= 0.94
                    and net_ev >= 0.030
                    and w50["filled"]
                    and (w50["slip_cents"] or 0.0) <= 1.50
                ):
                    self.sleeve_stats["S2_TWAP_60S_LOCK"]["signals"] += 1
                    self.sleeve_stats["S2_TWAP_60S_LOCK"]["entries"] += 1
                    pos = {
                        "trade_id": pid,
                        "sleeve": "S2_TWAP_60S_LOCK",
                        "asset": asset,
                        "horizon": horizon,
                        "market_id": mkt["market_id"],
                        "title": mkt["title"],
                        "side": win_side,
                        "token_id": mkt["up_token"] if win_side == "UP" else mkt["down_token"],
                        "entry_ts": now,
                        "entry_tte": round(secs_left, 1),
                        "open_ts": mkt["open_ts"],
                        "close_ts": mkt["close_ts"],
                        "open_px": open_px,
                        "entry_spot": spot,
                        "projected_twap_at_entry": round(proj_twap, 4),
                        "z_twap": round(z_twap, 2),
                        "z_pit": round(z_pit, 2),
                        "vol_reduction_mult": vol_mult,
                        "best_ask": best_ask,
                        "entry_vwap": w50["vwap"],
                        "entry_eff_px": w50["eff_px"],
                        "slip_50_cents": w50["slip_cents"],
                        "slip_100_cents": target_top["walk_100"]["slip_cents"],
                        "slip_250_cents": target_top["walk_250"]["slip_cents"],
                        "shares": w50["shares"],
                        "notional_usd": REFERENCE_TICKET_USD,
                        "fee_usd": w50["fee_usd"],
                        "expected_net_ev_per_share": net_ev,
                        "status": "OPEN",
                    }
                    self.open_positions[pid] = pos
                    append_jsonl(TRADES_LEDGER, {**pos, "event": "SHADOW_ENTRY"})

            # ------------------------------------------------------------------
            # SLEEVE S3 (Rank #3): High-Beta Altcoin Up/Down (SOL & HYPE)
            # ------------------------------------------------------------------
            if asset in ("SOL", "HYPE"):
                dist_bps = ((spot - open_px) / open_px) * 10000.0
                win_side = "UP" if dist_bps >= 0 else "DOWN"
                target_top = top_up if win_side == "UP" else top_dn
                sigma_rem = ASSETS[asset]["sigma_1h"] * math.sqrt(max(secs_left, 1.0) / 3600.0)
                z_alt = ((spot - open_px) / open_px) / max(sigma_rem, 1e-6)
                alt_ret_10s_bps = self.get_recent_return_bps(asset, 10.0, now)
                dir_sign = 1.0 if win_side == "UP" else -1.0
                lead_lag_boost = min(0.45, max(0.0, 0.04 * (dir_sign * btc_ret_10s_bps) + 0.025 * (dir_sign * alt_ret_10s_bps)))
                p_fair = norm_cdf(abs(z_alt) + lead_lag_boost)
                best_ask = target_top["best_ask"]
                w50_alt = target_top["walk_50"]
                vwap_alt = w50_alt["vwap"] if (w50_alt["filled"] and w50_alt["vwap"]) else best_ask
                fee_ps = FEE_RATE * vwap_alt * (1.0 - vwap_alt)
                net_ev = round(p_fair - vwap_alt - fee_ps, 4)

                alt_rec = {
                    "timestamp": now_dt.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "asset": asset,
                    "horizon": horizon,
                    "market_id": mkt["market_id"],
                    "secs_left": round(secs_left, 1),
                    "spot": round(spot, 4),
                    "open_px": round(open_px, 4),
                    "dist_bps": round(dist_bps, 2),
                    "z_alt": round(z_alt, 2),
                    "btc_ret_10s_bps": round(btc_ret_10s_bps, 2),
                    "win_side": win_side,
                    "best_bid": target_top["best_bid"],
                    "best_ask": best_ask,
                    "spread": target_top["spread"],
                    "l1_ask_usd": target_top["l1_ask_usd"],
                    "slip_50_cents": target_top["walk_50"]["slip_cents"],
                    "slip_100_cents": target_top["walk_100"]["slip_cents"],
                    "p_fair": round(p_fair, 4),
                    "net_ev_per_share": net_ev,
                }
                append_jsonl(ALT_LEDGER, alt_rec)
                self.telemetry_counts["S3_ALTCOIN_LEAD_LAG"] += 1

                if asset == "HYPE" and target_top["spread"] > 0.04:
                    self.sleeve_stats["S3_ALTCOIN_LEAD_LAG"]["hype_vetoes"] += 1
                elif (
                    asset == "SOL"
                    and 20.0 <= secs_left <= 600.0
                    and abs(dist_bps) >= 8.0
                    and 0.54 <= best_ask <= 0.88
                    and net_ev >= 0.025
                    and target_top["walk_50"]["filled"]
                    and (target_top["walk_50"]["slip_cents"] or 0.0) <= 1.50
                ):
                    # Verify BTC lead-lag does not oppose SOL direction
                    btc_opposes = (win_side == "UP" and btc_ret_10s_bps < -4.0) or (win_side == "DOWN" and btc_ret_10s_bps > 4.0)
                    pid = f"S3_SOL_{horizon}_{mkt['market_id']}"
                    if not btc_opposes and pid not in self.open_positions and str(mkt["market_id"]) not in self.traded_market_ids and not any(p.get("market_id") == mkt["market_id"] for p in self.closed_positions):
                        w50 = target_top["walk_50"]
                        self.sleeve_stats["S3_ALTCOIN_LEAD_LAG"]["signals"] += 1
                        self.sleeve_stats["S3_ALTCOIN_LEAD_LAG"]["entries"] += 1
                        pos = {
                            "trade_id": pid,
                            "sleeve": "S3_ALTCOIN_LEAD_LAG",
                            "asset": "SOL",
                            "horizon": horizon,
                            "market_id": mkt["market_id"],
                            "title": mkt["title"],
                            "side": win_side,
                            "token_id": mkt["up_token"] if win_side == "UP" else mkt["down_token"],
                            "entry_ts": now,
                            "entry_tte": round(secs_left, 1),
                            "open_ts": mkt["open_ts"],
                            "close_ts": mkt["close_ts"],
                            "open_px": open_px,
                            "entry_spot": spot,
                            "dist_bps": round(dist_bps, 2),
                            "z_alt": round(z_alt, 2),
                            "btc_ret_10s_bps": round(btc_ret_10s_bps, 2),
                            "best_ask": best_ask,
                            "entry_vwap": w50["vwap"],
                            "entry_eff_px": w50["eff_px"],
                            "slip_50_cents": w50["slip_cents"],
                            "slip_100_cents": target_top["walk_100"]["slip_cents"],
                            "shares": w50["shares"],
                            "notional_usd": REFERENCE_TICKET_USD,
                            "fee_usd": w50["fee_usd"],
                            "expected_net_ev_per_share": net_ev,
                            "status": "OPEN",
                        }
                        self.open_positions[pid] = pos
                        append_jsonl(TRADES_LEDGER, {**pos, "event": "SHADOW_ENTRY"})

        # ------------------------------------------------------------------
        # SLEEVE S1 (Rank #1): Q4 (:45-:00) Cross-Horizon 15m vs 1h Dominance
        # Also evaluates 5m vs 15m at :10-:15, :25-:30, :40-:45, :55-:00!
        # ------------------------------------------------------------------
        for asset in ("BTC", "ETH", "SOL"):
            spot = self.spot_prices.get(asset, 0.0)
            if spot <= 0:
                continue
            # Check both (1h vs 15m in Q4) AND (15m vs 5m in final 5m of every 15m!)
            pairs_to_check = [
                ("1h", "15m", f"{asset}_1h", f"{asset}_15m"),
                ("15m", "5m", f"{asset}_15m", f"{asset}_5m"),
            ]
            for h_long, h_short, k_long, k_short in pairs_to_check:
                if k_long not in books_cache or k_short not in books_cache:
                    continue
                c_long = books_cache[k_long]
                c_short = books_cache[k_short]
                # Must share the exact same terminal timestamp (within 30s)
                if abs(c_long["secs_left"] - c_short["secs_left"]) > 30.0:
                    continue
                secs_left = c_short["secs_left"]
                strike_long = c_long["mkt"]["open_px"]
                strike_short = c_short["mkt"]["open_px"]
                if strike_long <= 0 or strike_short <= 0:
                    continue
                corridor_bps = abs(strike_short - strike_long) / strike_long * 10000.0
                if corridor_bps < 1.5:
                    continue

                sigma_rem = max(1e-6, ASSETS[asset]["sigma_1h"] * math.sqrt(max(secs_left, 1.0) / 3600.0))
                p_up_long = norm_cdf(((spot - strike_long) / strike_long) / sigma_rem)
                p_up_short = norm_cdf(((spot - strike_short) / strike_short) / sigma_rem)

                if strike_long < strike_short:
                    dom_label = f"{h_long.upper()}_UP_DOMINATES_{h_short.upper()}_UP"
                    dom_side, opp_side = "UP", "DOWN"
                    dom_top = c_long["UP"]
                    opp_top = c_short["DOWN"]
                    sub_bid = c_short["UP"]["best_bid"]
                    p_corridor = max(0.0, p_up_long - p_up_short)
                    in_corridor = (strike_long <= spot < strike_short)
                else:
                    dom_label = f"{h_long.upper()}_DOWN_DOMINATES_{h_short.upper()}_DOWN"
                    dom_side, opp_side = "DOWN", "UP"
                    dom_top = c_long["DOWN"]
                    opp_top = c_short["UP"]
                    sub_bid = c_short["DOWN"]["best_bid"]
                    p_corridor = max(0.0, (1.0 - p_up_long) - (1.0 - p_up_short))
                    in_corridor = (strike_short <= spot < strike_long)

                dom_ask = dom_top["best_ask"]
                opp_ask = opp_top["best_ask"]
                if not (0.0 < dom_ask < 1.0 and 0.0 < opp_ask < 1.0):
                    continue
                dom_w25 = walk_l2_asks(dom_top.get("raw_asks", []), 25.0)
                opp_w25 = walk_l2_asks(opp_top.get("raw_asks", []), 25.0)
                dom_vwap = dom_w25["vwap"] if dom_w25["filled"] and dom_w25["vwap"] else dom_ask
                opp_vwap = opp_w25["vwap"] if opp_w25["filled"] and opp_w25["vwap"] else opp_ask
                fee_dom = FEE_RATE * dom_vwap * (1.0 - dom_vwap)
                fee_opp = FEE_RATE * opp_vwap * (1.0 - opp_vwap)
                box_cost_net = round(dom_vwap + opp_vwap + fee_dom + fee_opp, 5)
                riskless_floor = round(1.0 - box_cost_net, 5)
                expected_box_payout = round(1.0 + p_corridor, 5)
                expected_box_ev = round(expected_box_payout - box_cost_net, 5)
                mono_arb = round(sub_bid - dom_vwap - fee_dom - (FEE_RATE * sub_bid * (1.0 - sub_bid)), 5) if sub_bid > 0 else -1.0

                q4_rec = {
                    "timestamp": now_dt.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "asset": asset,
                    "pair_horizons": f"{h_long}_vs_{h_short}",
                    "market_long_id": c_long["mkt"]["market_id"],
                    "market_short_id": c_short["mkt"]["market_id"],
                    "secs_left": round(secs_left, 1),
                    "spot": round(spot, 4),
                    "strike_long": round(strike_long, 4),
                    "strike_short": round(strike_short, 4),
                    "corridor_width_bps": round(corridor_bps, 2),
                    "spot_in_corridor": in_corridor,
                    "dominance_regime": dom_label,
                    "dom_ask": dom_ask,
                    "opp_short_ask": opp_ask,
                    "dom_vwap": dom_vwap,
                    "opp_short_vwap": opp_vwap,
                    "sub_short_bid": sub_bid,
                    "box_cost_net_per_pair": box_cost_net,
                    "riskless_floor_net": riskless_floor,
                    "p_corridor_double_payout": round(p_corridor, 4),
                    "expected_box_ev_per_pair": expected_box_ev,
                    "monotonicity_arb_net": mono_arb,
                }
                append_jsonl(Q4_LEDGER, q4_rec)
                self.telemetry_counts["S1_Q4_DOMINANCE"] += 1

                pid = f"S1_{asset}_{h_long}_{h_short}_{c_short['mkt']['market_id']}"
                # Hardened S1 Gate (Post-Loss Forensic Fix):
                # 1. Riskless Dominance Arb (box_cost_net <= 0.998 -> riskless_floor >= 0.002): always valid.
                # 2. Directional Corridor Box (box_cost_net > 1.00): require wide corridor (>= 18 bps),
                #    tight max downside risk (box_cost_net <= 1.020), p_corridor >= 0.25, and EV >= 0.060.
                is_riskless_box = (riskless_floor >= 0.002)
                is_valid_corridor_box = (
                    in_corridor
                    and corridor_bps >= 18.0
                    and box_cost_net <= 1.020
                    and p_corridor >= 0.25
                    and expected_box_ev >= 0.060
                )
                if (
                    pid not in self.open_positions
                    and not any(p.get("trade_id") == pid for p in self.closed_positions)
                    and (is_riskless_box or is_valid_corridor_box)
                    and dom_w25["filled"]
                    and opp_w25["filled"]
                ):
                    pairs_qty = round(REFERENCE_TICKET_USD / box_cost_net, 4)
                    fee_total = round(pairs_qty * (fee_dom + fee_opp), 4)
                    self.sleeve_stats["S1_Q4_DOMINANCE"]["signals"] += 1
                    self.sleeve_stats["S1_Q4_DOMINANCE"]["entries"] += 1
                    pos = {
                        "trade_id": pid,
                        "sleeve": "S1_Q4_DOMINANCE",
                        "is_q4_box": True,
                        "asset": asset,
                        "horizon": f"{h_long}_vs_{h_short}",
                        "market_id": f"{c_long['mkt']['market_id']}_{c_short['mkt']['market_id']}",
                        "title": f"{asset} {dom_label}",
                        "dom_leg_side": dom_side,
                        "opp_15m_side": opp_side,
                        "strike_1h": strike_long,
                        "strike_15m": strike_short,
                        "corridor_width_bps": round(corridor_bps, 2),
                        "spot_in_corridor_at_entry": in_corridor,
                        "entry_ts": now,
                        "entry_tte": round(secs_left, 1),
                        "open_ts": c_short["mkt"]["open_ts"],
                        "close_ts": c_short["mkt"]["close_ts"],
                        "open_px": strike_long,
                        "entry_spot": spot,
                        "dom_ask": dom_vwap,
                        "opp_ask": opp_vwap,
                        "box_cost_net_per_pair": box_cost_net,
                        "p_corridor_double_payout": round(p_corridor, 4),
                        "expected_box_ev_per_pair": expected_box_ev,
                        "shares": pairs_qty,
                        "notional_usd": round(pairs_qty * (dom_vwap + opp_vwap), 4),
                        "fee_usd": fee_total,
                        "status": "OPEN",
                    }
                    self.open_positions[pid] = pos
                    append_jsonl(TRADES_LEDGER, {**pos, "event": "SHADOW_ENTRY"})

        # ------------------------------------------------------------------
        # SLEEVE S4 (Rank #4): Daily Multi-Strike Ladders (BTC/ETH/SOL Above $K)
        # ------------------------------------------------------------------
        for asset, ladder in self.strike_ladders.items():
            spot = self.spot_prices.get(asset, 0.0)
            if spot <= 0:
                continue
            secs_left = (ladder["end_dt"] - now_dt).total_seconds()
            if secs_left <= 600:
                continue
            sigma_rem = ASSETS[asset]["sigma_1h"] * math.sqrt(secs_left / 3600.0)
            # Pick the 2 strikes closest to current spot
            near_strikes = sorted(ladder["strikes"], key=lambda s: abs(s["strike"] - spot))[:2]
            for sm in near_strikes:
                k_val = sm["strike"]
                z_k = (math.log(spot / k_val) - 0.5 * (sigma_rem ** 2)) / max(sigma_rem, 1e-6)
                p_svi_yes = norm_cdf(z_k)
                p_svi_no = 1.0 - p_svi_yes
                try:
                    bk_yes = fetch_json(f"{CLOB_URL}/book?token_id={sm['yes_token']}", timeout=2.5)
                    top_yes = self.extract_top(bk_yes)
                    bk_no = fetch_json(f"{CLOB_URL}/book?token_id={sm['no_token']}", timeout=2.5)
                    top_no = self.extract_top(bk_no)
                except Exception:
                    continue

                ask_yes = top_yes["best_ask"]
                bid_yes = top_yes["best_bid"]
                vwap_yes = top_yes["walk_50"]["vwap"] if (top_yes["walk_50"]["filled"] and top_yes["walk_50"]["vwap"]) else ask_yes
                fee_yes = FEE_RATE * vwap_yes * (1.0 - vwap_yes)
                net_edge_yes = round(p_svi_yes - vwap_yes - fee_yes, 4)

                ask_no = top_no["best_ask"]
                bid_no = top_no["best_bid"]
                vwap_no = top_no["walk_50"]["vwap"] if (top_no["walk_50"]["filled"] and top_no["walk_50"]["vwap"]) else ask_no
                fee_no = FEE_RATE * vwap_no * (1.0 - vwap_no)
                net_edge_no = round(p_svi_no - vwap_no - fee_no, 4)

                st_rec = {
                    "timestamp": now_dt.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "asset": asset,
                    "market_id": sm["market_id"],
                    "question": sm["question"],
                    "strike": k_val,
                    "spot": round(spot, 2),
                    "secs_left_hr": round(secs_left / 3600.0, 2),
                    "p_svi_yes": round(p_svi_yes, 4),
                    "best_bid": bid_yes,
                    "best_ask": ask_yes,
                    "spread": top_yes["spread"],
                    "l1_ask_usd": top_yes["l1_ask_usd"],
                    "slip_50_cents": top_yes["walk_50"]["slip_cents"],
                    "slip_250_cents": top_yes["walk_250"]["slip_cents"],
                    "slip_500_cents": walk_l2_asks(bk_yes.get("asks", []), 500.0)["slip_cents"],
                    "net_edge_yes": net_edge_yes,
                    "best_ask_no": ask_no,
                    "net_edge_no": net_edge_no,
                }
                append_jsonl(STRIKE_LEDGER, st_rec)
                self.telemetry_counts["S4_DAILY_STRIKE_SVI"] += 1

                # Pick the higher-edge side (YES or NO)
                if net_edge_yes >= net_edge_no:
                    cand_side, cand_tok, cand_top, cand_p, cand_ask, cand_bid, cand_edge = (
                        "YES", sm["yes_token"], top_yes, p_svi_yes, ask_yes, bid_yes, net_edge_yes
                    )
                else:
                    cand_side, cand_tok, cand_top, cand_p, cand_ask, cand_bid, cand_edge = (
                        "NO", sm["no_token"], top_no, p_svi_no, ask_no, bid_no, net_edge_no
                    )

                active_on_strike = any(p.get("market_id") == sm["market_id"] for p in self.open_positions.values())
                prior_on_strike = [p for p in self.closed_positions if p.get("market_id") == sm["market_id"]]
                loss_locked = (str(sm["market_id"]) in self.loss_locked_market_ids) or any(p.get("won") is False for p in prior_on_strike)
                in_cooldown = any((now - float(p.get("closed_ts", 0))) < 900.0 for p in prior_on_strike)

                pid_base = f"S4_{asset}_{sm['market_id']}"
                pid = pid_base if not prior_on_strike else f"{pid_base}_{cand_side}_{int(now)}"
                if (
                    not active_on_strike
                    and not loss_locked
                    and not in_cooldown
                    and 0.12 <= cand_ask <= 0.88
                    and cand_edge >= 0.025
                    and cand_top["walk_50"]["filled"]
                    and (cand_top["walk_50"]["slip_cents"] or 0.0) <= 0.50
                ):
                    w50 = cand_top["walk_50"]
                    self.sleeve_stats["S4_DAILY_STRIKE_SVI"]["signals"] += 1
                    self.sleeve_stats["S4_DAILY_STRIKE_SVI"]["entries"] += 1
                    pos = {
                        "trade_id": pid,
                        "sleeve": "S4_DAILY_STRIKE_SVI",
                        "asset": asset,
                        "horizon": "daily_strike",
                        "market_id": sm["market_id"],
                        "title": sm["question"],
                        "side": cand_side,
                        "token_id": cand_tok,
                        "strike": k_val,
                        "entry_ts": now,
                        "entry_tte": round(secs_left, 1),
                        "open_ts": int(now),
                        "close_ts": int(ladder["end_dt"].timestamp()),
                        "open_px": k_val,
                        "entry_spot": spot,
                        "p_svi_yes": round(p_svi_yes, 4),
                        "p_svi_side": round(cand_p, 4),
                        "best_ask": cand_ask,
                        "last_bid": cand_bid,
                        "entry_vwap": w50["vwap"],
                        "entry_eff_px": w50["eff_px"],
                        "slip_50_cents": w50["slip_cents"],
                        "slip_250_cents": cand_top["walk_250"]["slip_cents"],
                        "shares": w50["shares"],
                        "notional_usd": REFERENCE_TICKET_USD,
                        "fee_usd": w50["fee_usd"],
                        "expected_net_ev_per_share": cand_edge,
                        "status": "OPEN",
                    }
                    self.open_positions[pid] = pos
                    append_jsonl(TRADES_LEDGER, {**pos, "event": "SHADOW_ENTRY"})

        self.settle_expired_positions()
        self.save_state()

    def save_state(self) -> None:
        total_realized = round(sum(s["realized_pnl_usd"] for s in self.sleeve_stats.values()), 4)
        total_wins = sum(s["wins"] for s in self.sleeve_stats.values())
        total_losses = sum(s["losses"] for s in self.sleeve_stats.values())
        state = {
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "started_at": self.started_at,
            "code_mtime": round(Path(__file__).stat().st_mtime, 2),
            "spot_prices": self.spot_prices,
            "rolling_60s_twap": {a: round(self.get_rolling_60s_twap(a, time.time()), 4) for a in ASSETS},
            "active_markets_tracked": len(self.active_markets),
            "strike_ladders_tracked": {a: len(v.get("strikes", [])) for a, v in self.strike_ladders.items()},
            "telemetry_snapshots_logged": dict(self.telemetry_counts),
            "sleeve_summary": self.sleeve_stats,
            "portfolio_summary": {
                "open_positions_count": len(self.open_positions),
                "closed_positions_count": len(self.closed_positions),
                "total_wins": total_wins,
                "total_losses": total_losses,
                "win_rate": round(total_wins / max(1, total_wins + total_losses), 4),
                "total_realized_pnl_usd": total_realized,
            },
            "open_positions": list(self.open_positions.values()),
            "recent_closed_positions": self.closed_positions[-20:],
            "traded_market_ids": sorted(list(self.traded_market_ids))[-500:],
            "loss_locked_market_ids": sorted(list(self.loss_locked_market_ids))[-500:],
        }
        tmp = STATE_FILE.with_suffix(f".tmp.{os.getpid()}")
        tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
        os.replace(tmp, STATE_FILE)


if __name__ == "__main__":
    daemon = ShadowExpansionDaemon()
    last_mtime = round(Path(__file__).stat().st_mtime, 2)
    print(f"[*] Starting Polymarket 4-Sleeve Expansion Shadow Daemon -> {DATA_DIR} (mtime={last_mtime})", flush=True)
    cycle_idx = 0
    while True:
        try:
            cur_mtime = round(Path(__file__).stat().st_mtime, 2)
            if cur_mtime != last_mtime:
                print(f"[*] Detected code update ({last_mtime} -> {cur_mtime}), hot-reloading ShadowExpansionDaemon...", flush=True)
                ns: Dict[str, Any] = {"__name__": "__hot_reload__", "__file__": __file__}
                code_src = Path(__file__).read_text(encoding="utf-8")
                exec(compile(code_src, __file__, "exec"), ns)
                daemon = ns["ShadowExpansionDaemon"]()
                last_mtime = cur_mtime
                print("[*] Hot-reload complete! State preserved.", flush=True)

            cycle_idx += 1
            daemon.run_cycle()
            if cycle_idx % 4 == 1:
                ps = {k: v["entries"] for k, v in daemon.sleeve_stats.items()}
                print(
                    f"[Cycle {cycle_idx}] BTC=${daemon.spot_prices.get('BTC',0):,.1f} ETH=${daemon.spot_prices.get('ETH',0):,.2f} "
                    f"SOL=${daemon.spot_prices.get('SOL',0):,.2f} | Open={len(daemon.open_positions)} "
                    f"Closed={len(daemon.closed_positions)} | Entries={ps} | Telemetry={dict(daemon.telemetry_counts)}",
                    flush=True,
                )
        except Exception as e:
            print(f"[!] Cycle error: {e}", flush=True)
        time.sleep(3.0)
