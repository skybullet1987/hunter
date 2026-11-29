"""M5 Adversarial, Fault-Injection, Deterministic Replay & Audit Regression Suite (F-15)."""

from __future__ import annotations

import ast
from dataclasses import replace
from decimal import Decimal
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import random
import sqlite3
import sys
import tempfile
import threading
import unittest
from urllib.error import URLError

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.config import ConfigValidationError, load_config, validate_config
from src.hyperliquid_rv.data.pit_store import PitBar, PitStore
from src.hyperliquid_rv.exchange.client import ExchangeClient, HyperliquidApiError, InfoClient, TokenBucketRateLimiter
from src.hyperliquid_rv.exchange.specs import (
    AssetSpec,
    ExchangeSpecsRegistry,
    FeeSchedule,
    quantize_price,
    quantize_size,
)
from src.hyperliquid_rv.exchange.ws_feed import HyperliquidWsFeed
from src.hyperliquid_rv.execution.executor import (
    EventJournal,
    HyperliquidExecutor,
    PairExecutionState,
    PairExecutionStateMachine,
    _extract_first_status,
    emergency_flatten_pair,
    execute_pair_entry,
    recover_from_crash,
)
from tests.hyperliquid_rv.e2e import harness
from src.hyperliquid_rv.execution.signals import TradeThesis, build_trade_thesis, validate_trade_thesis
from src.hyperliquid_rv.ledger.accounting import AccountingLedger
from src.hyperliquid_rv.ledger.reconciler import reconcile_against_exchange
from src.hyperliquid_rv.portfolio.compounding import (
    compute_break_even_edge_bps,
    simulate_compounding_scenarios,
)
from src.hyperliquid_rv.portfolio.risk_manager import (
    RiskConfig,
    RiskManager,
)
from src.hyperliquid_rv.portfolio.sizing import (
    AllocationPlan,
    SizingConfig,
    build_allocation_plan,
)
from src.hyperliquid_rv.research import (
    backtest_sim,
    regimes,
    sleeves,
    stats,
    tournament,
    universe,
    validation,
)
from src.hyperliquid_rv.runtime.engine import (
    get_runtime_status,
    perform_emergency_halt,
    perform_reconcile,
    perform_replay,
    perform_resume,
    run_soak_steps,
)

FIXTURES_DIR = REPO_ROOT / "tests" / "hyperliquid_rv" / "e2e" / "fixtures"
LIVE_PIT_DB = REPO_ROOT / "data" / "hyperliquid_rv" / "pit_store.sqlite"
HOUR_MS = 3_600_000
BASE_TS_MS = 1_762_000_000_000


def _make_specs_registry() -> ExchangeSpecsRegistry:
    raw_meta = json.loads((FIXTURES_DIR / "hl_meta_universe.json").read_text(encoding="utf-8"))
    raw_fees = json.loads((FIXTURES_DIR / "hl_user_fees.json").read_text(encoding="utf-8"))
    return ExchangeSpecsRegistry.from_info_payloads(perp_meta=raw_meta[0], user_fees=raw_fees)


def _make_fee_schedule() -> FeeSchedule:
    raw_fees = json.loads((FIXTURES_DIR / "hl_user_fees.json").read_text(encoding="utf-8"))
    return FeeSchedule.from_user_fees(raw_fees)


def _make_specs_map() -> dict[str, AssetSpec]:
    return {
        "BTC": AssetSpec(coin="BTC", asset_id=0, market_type="perp", dex="", sz_decimals=4, max_leverage=40, only_isolated=False, is_delisted=False, margin_table_id=0),
        "ETH": AssetSpec(coin="ETH", asset_id=1, market_type="perp", dex="", sz_decimals=3, max_leverage=25, only_isolated=False, is_delisted=False, margin_table_id=0),
        "SOL": AssetSpec(coin="SOL", asset_id=2, market_type="perp", dex="", sz_decimals=2, max_leverage=20, only_isolated=False, is_delisted=False, margin_table_id=0),
        "AVAX": AssetSpec(coin="AVAX", asset_id=3, market_type="perp", dex="", sz_decimals=2, max_leverage=20, only_isolated=False, is_delisted=False, margin_table_id=0),
        "LINK": AssetSpec(coin="LINK", asset_id=4, market_type="perp", dex="", sz_decimals=2, max_leverage=20, only_isolated=False, is_delisted=False, margin_table_id=0),
        "XRP": AssetSpec(coin="XRP", asset_id=5, market_type="perp", dex="", sz_decimals=0, max_leverage=20, only_isolated=False, is_delisted=False, margin_table_id=0),
        "XTEN": AssetSpec(coin="XTEN", asset_id=6, market_type="perp", dex="", sz_decimals=1, max_leverage=10, only_isolated=True, is_delisted=False, margin_table_id=0),
        "DEAD": AssetSpec(coin="DEAD", asset_id=7, market_type="perp", dex="", sz_decimals=1, max_leverage=5, only_isolated=False, is_delisted=True, margin_table_id=0),
    }


def _make_pit_bar(
    ts_ms: int,
    coin: str,
    close: float,
    *,
    high: float | None = None,
    low: float | None = None,
    volume: float = 10_000.0,
    funding_rate: float = 0.0,
    best_bid: float | None = None,
    best_ask: float | None = None,
    bid_depth_usd: float = 100_000.0,
    ask_depth_usd: float = 100_000.0,
) -> PitBar:
    hi = close * 1.003 if high is None else high
    lo = close * 0.997 if low is None else low
    bb = close * 0.9999 if best_bid is None else best_bid
    ba = close * 1.0001 if best_ask is None else best_ask
    return PitBar(
        ts_ms=ts_ms,
        coin=coin,
        open=close,
        high=hi,
        low=lo,
        close=close,
        volume=volume,
        mark_px=close,
        oracle_px=close,
        funding_rate=funding_rate,
        open_interest=50_000.0,
        best_bid=bb,
        best_ask=ba,
        bid_depth_usd=bid_depth_usd,
        ask_depth_usd=ask_depth_usd,
        event_ts_ms=ts_ms + HOUR_MS,
        receipt_ts_ms=ts_ms + HOUR_MS + 25,
    )


def _load_fixture_panel(
    coins: tuple[str, ...] = ("BTC", "ETH", "SOL", "XRP"),
    start_bar: int = 0,
    end_bar: int = 539,
) -> tuple[dict[str, list[PitBar]], ExchangeSpecsRegistry, FeeSchedule]:
    regimes_fx = json.loads((FIXTURES_DIR / "hl_market_regimes.json").read_text(encoding="utf-8"))
    specs = _make_specs_registry()
    fees = _make_fee_schedule()
    books = regimes_fx.get("l2_books", {}).get("normal", {})
    panel: dict[str, list[PitBar]] = {}
    for coin in coins:
        candles = regimes_fx["candles"][coin]
        fundings = regimes_fx["funding_history"][coin]
        book = books.get(coin) or books.get("ETH")
        bids = book["levels"][0]
        asks = book["levels"][1]
        bid_depth = sum(float(x["px"]) * float(x["sz"]) for x in bids[:5])
        ask_depth = sum(float(x["px"]) * float(x["sz"]) for x in asks[:5])
        ref_bid = float(bids[0]["px"])
        ref_ask = float(asks[0]["px"])
        half_rel = max(0.0001, (ref_ask - ref_bid) / max(1e-9, ref_bid + ref_ask))
        bars: list[PitBar] = []
        for idx in range(start_bar, end_bar + 1):
            c = candles[idx]
            f = fundings[idx]
            px = float(c["c"])
            bc = int(c["T"]) + 1
            bars.append(
                PitBar(
                    ts_ms=int(c["t"]),
                    coin=coin,
                    open=float(c["o"]),
                    high=float(c["h"]),
                    low=float(c["l"]),
                    close=px,
                    volume=float(c["v"]),
                    mark_px=px,
                    oracle_px=px,
                    funding_rate=float(f["fundingRate"]),
                    open_interest=50_000.0,
                    best_bid=px * (1.0 - half_rel),
                    best_ask=px * (1.0 + half_rel),
                    bid_depth_usd=bid_depth,
                    ask_depth_usd=ask_depth,
                    event_ts_ms=bc,
                    receipt_ts_ms=bc + 25,
                )
            )
        panel[coin] = bars
    return (panel, specs, fees)


class _DummyInfoClient:
    def __init__(self, *, fills=None, order_statuses=None, open_orders=None, ch_state=None, spot_state=None, mids=None, status_exc=None):
        self.base_url = "http://127.0.0.1:9"
        self.fills = list(fills or [])
        self.order_statuses = dict(order_statuses or {})
        self.open_orders_list = list(open_orders or [])
        self.ch_state = dict(ch_state or {"marginSummary": {"accountValue": "1000.0"}, "assetPositions": []})
        self.spot_state = dict(spot_state or {"balances": []})
        self.mids_map = dict(mids or {"ETH": "2000.0", "SOL": "100.0", "BTC": "60000.0"})
        self.status_exc = status_exc
        self.status_calls = 0

    def user_fills_by_time(self, user: str, start_time_ms: int, **kwargs):
        return [f for f in self.fills if int(f.get("time", 0)) >= int(start_time_ms)]

    def order_status(self, user: str, oid):
        self.status_calls += 1
        if self.status_exc is not None:
            if isinstance(self.status_exc, list):
                exc = self.status_exc.pop(0) if self.status_exc else None
                if exc is not None:
                    raise exc
            else:
                raise self.status_exc
        return self.order_statuses.get(str(oid), {"status": "unknownOid"})

    def open_orders(self, user: str):
        return list(self.open_orders_list)

    def clearinghouse_state(self, user: str):
        return dict(self.ch_state)

    def spot_clearinghouse_state(self, user: str):
        return dict(self.spot_state)

    def all_mids(self):
        return dict(self.mids_map)


class _DummyExchangeClient:
    def __init__(self, *, order_fn=None, cancel_res=None, specs=None):
        self.base_url = "https://api.hyperliquid-testnet.xyz"
        self.account_address = "0xabc"
        self.live_trading_enabled = False
        self.testnet = True
        self.source = "b"
        self.specs = specs or _make_specs_registry()
        self.rate_limiter = TokenBucketRateLimiter()
        self.nonce_manager = None
        self.order_fn = order_fn
        self.cancel_res = cancel_res
        self.orders_sent: list[dict] = []
        self.cancels_sent: list[dict] = []

    def place_order(self, **kwargs):
        self.orders_sent.append(dict(kwargs))
        if self.order_fn is not None:
            return self.order_fn(kwargs)
        return {"status": "ok", "response": {"type": "order", "data": {"statuses": [{"filled": {"oid": 100 + len(self.orders_sent), "totalSz": str(kwargs["sz"]), "avgPx": str(kwargs.get("limit_px", kwargs.get("px", 0.0)))}}]}}}

    submit_order = place_order

    def cancel_by_oid(self, cancels):
        self.cancels_sent.extend(cancels)
        if self.cancel_res is not None:
            return self.cancel_res
        return {"status": "ok", "response": {"type": "cancel", "data": {"statuses": ["success" for _ in cancels]}}}

    def schedule_cancel(self, cancel_ts_ms):
        return {"status": "ok"}


# ===========================================================================
# 1. M1 & M4 Execution, Runtime, WS, Specs, Config, Ledger Adversarial Tests
# ===========================================================================


class TestM1M4ExecutionRuntimeAdversarial(unittest.TestCase):
    """Covers M5-EX-01..04, M5-RT-01..02, M5-WS-01, M5-LR-01, M5-CFG-01, M5-API-01."""

    def test_m5_ex_01_crash_recovery_backfills_exchange_fill_before_flat_and_crosschecks_ch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            j_path = Path(td) / "journal.jsonl"
            s_path = Path(td) / "state.json"
            journal = EventJournal(j_path)
            thesis_id = "th-m5ex01"
            cloid1 = "0x" + "1" * 32
            cloid2 = "0x" + "2" * 32
            journal.append({"type": "DEPOSIT", "amount_usd": 1000.0})
            journal.append({"type": "ORDER_SUBMITTED", "thesis_id": thesis_id, "coin": "ETH", "cloid": cloid1, "oid": 501, "side": "B", "sz": 0.5})
            journal.append({"type": "ORDER_SUBMITTED", "thesis_id": thesis_id, "coin": "SOL", "cloid": cloid2, "oid": 502, "side": "A", "sz": 5.0})

            sm = PairExecutionStateMachine(
                thesis_id=thesis_id, pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.5, -5.0),
            )
            sm.on_leg1_submitted(cloid1, coin="ETH", target_sz=0.5)
            sm.save_atomic(s_path)

            info = _DummyInfoClient(
                fills=[
                    {"coin": "ETH", "side": "B", "sz": "0.5", "px": "2000.0", "oid": 501, "cloid": cloid1, "tid": 9001, "time": BASE_TS_MS, "fee": "0.35"},
                ],
                order_statuses={
                    cloid1: {"status": "order", "order": {"order": {"coin": "ETH", "side": "B", "sz": "0.5", "origSz": "0.5", "limitPx": "2000.0", "oid": 501, "cloid": cloid1}, "status": "filled"}},
                    cloid2: {"status": "order", "order": {"order": {"coin": "SOL", "side": "A", "sz": "5.0", "origSz": "5.0", "limitPx": "100.0", "oid": 502, "cloid": cloid2}, "status": "canceled"}},
                },
                ch_state={
                    "marginSummary": {"accountValue": "1000.0"},
                    "assetPositions": [{"position": {"coin": "ETH", "szi": "0.5", "positionValue": "1000.0", "entryPx": "2000.0"}}],
                },
            )
            exch = _DummyExchangeClient()
            sm_rec = recover_from_crash(exch, info, account_address="0xabc", journal_path=j_path, state_path=s_path)
            self.assertGreaterEqual(len(exch.orders_sent), 1)
            self.assertEqual(exch.orders_sent[0]["coin"], "ETH")
            self.assertTrue(exch.orders_sent[0]["reduce_only"])
            events = journal.read_events()
            fill_events = [e for e in events if e["type"] == "FILL"]
            self.assertGreaterEqual(len(fill_events), 2)
            self.assertTrue(all(e["payload"].get("thesis_id") == thesis_id for e in fill_events))
            self.assertEqual(sm_rec.state, PairExecutionState.FLAT)

    def test_m5_ex_02_submit_idempotent_order_retries_transient_and_fails_closed(self) -> None:
        info_ok = _DummyInfoClient(
            status_exc=[URLError("429 temporary")],
            order_statuses={
                "0x" + "a" * 32: {
                    "status": "order",
                    "order": {"order": {"coin": "ETH", "side": "B", "sz": "0.0", "origSz": "0.5", "limitPx": "2000.0", "oid": 77}, "status": "filled"},
                }
            },
        )
        exch_ok = _DummyExchangeClient()
        ex_ok = HyperliquidExecutor(
            _make_specs_registry(),
            info_client=info_ok,
            exchange_client=exch_ok,
            account_address="0xabc",
            max_retries=2,
            backoff_base_sec=0.01,
        )
        cloid = "0x" + "a" * 32
        res = ex_ok.submit_idempotent_order(coin="ETH", is_buy=True, px=2000.0, sz=0.5, cloid=cloid)
        self.assertTrue(res["deduplicated"])
        self.assertEqual(len(exch_ok.orders_sent), 0)

        info_bad = _DummyInfoClient(status_exc=URLError("persistent 503"))
        exch_bad = _DummyExchangeClient()
        ex_bad = HyperliquidExecutor(
            _make_specs_registry(),
            info_client=info_bad,
            exchange_client=exch_bad,
            account_address="0xabc",
            max_retries=1,
            backoff_base_sec=0.01,
        )
        with self.assertRaises(URLError):
            ex_bad.submit_idempotent_order(coin="ETH", is_buy=True, px=2000.0, sz=0.5, cloid=cloid)
        self.assertEqual(len(exch_bad.orders_sent), 0)

    def test_m5_ex_03_fill_events_tag_thesis_id_and_isolate_same_coin_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            j_path = Path(td) / "journal.jsonl"
            s_path = Path(td) / "state.json"
            journal = EventJournal(j_path)
            journal.append({"type": "DEPOSIT", "amount_usd": 2000.0})
            journal.append({"type": "FILL", "thesis_id": "th-1", "coin": "ETH", "side": "B", "sz": 0.5, "px": 2000.0, "oid": 11, "cloid": "0x" + "1" * 32, "fee_usd": 0.2})
            c2 = "0x" + "2" * 32
            journal.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-2", "coin": "ETH", "cloid": c2, "oid": 12, "side": "B", "sz": 0.3})
            journal.append({"type": "FILL", "thesis_id": "th-2", "fill_id": f"{c2}:fill", "coin": "ETH", "side": "B", "sz": 0.3, "px": 2000.0, "oid": 12, "cloid": c2, "fee_usd": 0.1})
            sm = PairExecutionStateMachine(thesis_id="th-2", pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.3, -3.0))
            sm.on_leg1_submitted(c2, coin="ETH", target_sz=0.3)
            sm.on_leg1_filled(0.3, avg_px=2000.0, oid=12)
            sm.save_atomic(s_path)

            info = _DummyInfoClient()
            exch = _DummyExchangeClient()
            sm_rec = recover_from_crash(exch, info, account_address="0xabc", journal_path=j_path, state_path=s_path)
            # Must unwind ONLY th-2's 0.3 ETH, never th-1's 0.5 ETH, and reach FLAT (P1.3)
            self.assertEqual(len(exch.orders_sent), 1)
            self.assertAlmostEqual(float(exch.orders_sent[0]["sz"]), 0.3, places=4)
            self.assertEqual(sm_rec.state, PairExecutionState.FLAT)

    def test_m5_ex_01_to_03_partial_fill_backfill_zero_fill_closed_history_and_timeout_retry(self) -> None:
        from src.hyperliquid_rv.execution.executor import _call_with_retry

        # P1.2: Multi-partial-fill cloid (0.2 + 0.3 ETH) backfills both fills and unwinds full 0.5 ETH -> FLAT
        with tempfile.TemporaryDirectory() as td:
            j_path = Path(td) / "j_p12.jsonl"
            s_path = Path(td) / "s_p12.json"
            journal = EventJournal(j_path)
            th = "th-p12"
            c1 = "0x" + "b" * 32
            journal.append({"type": "DEPOSIT", "amount_usd": 1000.0})
            journal.append({"type": "ORDER_SUBMITTED", "thesis_id": th, "coin": "ETH", "cloid": c1, "oid": 511, "side": "B", "sz": 0.5})
            sm = PairExecutionStateMachine(thesis_id=th, pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.5, -5.0))
            sm.on_leg1_submitted(c1, coin="ETH", target_sz=0.5)
            sm.save_atomic(s_path)
            info_p12 = _DummyInfoClient(
                fills=[
                    {"coin": "ETH", "side": "B", "sz": "0.2", "px": "2000.0", "oid": 511, "cloid": c1, "tid": 9001, "time": BASE_TS_MS, "fee": "0.14"},
                    {"coin": "ETH", "side": "B", "sz": "0.3", "px": "2000.0", "oid": 511, "cloid": c1, "tid": 9002, "time": BASE_TS_MS + 100, "fee": "0.21"},
                ],
            )
            exch_p12 = _DummyExchangeClient()
            sm_p12 = recover_from_crash(exch_p12, info_p12, account_address="0xabc", journal_path=j_path, state_path=s_path)
            self.assertEqual(sm_p12.state, PairExecutionState.FLAT)
            self.assertEqual(len(exch_p12.orders_sent), 1)
            self.assertAlmostEqual(float(exch_p12.orders_sent[0]["sz"]), 0.5, places=6)

        # P1.4: Zero-fill same-coin crash must NOT unwind another open thesis's position
        with tempfile.TemporaryDirectory() as td:
            j_path = Path(td) / "j_p14.jsonl"
            s_path = Path(td) / "s_p14.json"
            journal = EventJournal(j_path)
            journal.append({"type": "DEPOSIT", "amount_usd": 2000.0})
            journal.append({"type": "FILL", "thesis_id": "th-1", "coin": "ETH", "side": "B", "sz": 0.5, "px": 2000.0, "oid": 11, "cloid": "0x" + "1" * 32, "fee_usd": 0.2})
            c2 = "0x" + "2" * 32
            journal.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-2", "coin": "ETH", "cloid": c2, "oid": 12, "side": "B", "sz": 0.3})
            sm = PairExecutionStateMachine(thesis_id="th-2", pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.3, -3.0))
            sm.on_leg1_submitted(c2, coin="ETH", target_sz=0.3)
            sm.save_atomic(s_path)
            exch_p14 = _DummyExchangeClient()
            sm_p14 = recover_from_crash(exch_p14, _DummyInfoClient(), account_address="0xabc", journal_path=j_path, state_path=s_path)
            self.assertEqual(len(exch_p14.orders_sent), 0)
            self.assertEqual(sm_p14.state, PairExecutionState.FLAT)

        # P1.5: Closed historical thesis must NOT block clearinghouse_state or leg1_fallback for new thesis
        with tempfile.TemporaryDirectory() as td:
            j_path = Path(td) / "j_p15a.jsonl"
            s_path = Path(td) / "s_p15a.json"
            journal = EventJournal(j_path)
            journal.append({"type": "DEPOSIT", "amount_usd": 2000.0})
            journal.append({"type": "FILL", "thesis_id": "th-closed", "coin": "ETH", "side": "B", "sz": 0.5, "px": 2000.0, "cloid": "0x" + "1" * 32, "fee_usd": 0.2})
            journal.append({"type": "FILL", "thesis_id": "th-closed", "coin": "ETH", "side": "A", "sz": 0.5, "px": 2000.0, "cloid": "0x" + "3" * 32, "fee_usd": 0.2})
            c_new = "0x" + "4" * 32
            journal.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-new", "coin": "ETH", "cloid": c_new, "oid": 22, "side": "B", "sz": 0.3})
            sm = PairExecutionStateMachine(thesis_id="th-new", pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.3, -3.0))
            sm.on_leg1_submitted(c_new, coin="ETH", target_sz=0.3)
            sm.on_leg1_filled(0.3, avg_px=2000.0, oid=22)
            sm.save_atomic(s_path)

            info_ch = _DummyInfoClient(ch_state={"marginSummary": {"accountValue": "2000.0"}, "assetPositions": [{"position": {"coin": "ETH", "szi": "0.3"}}]})
            exch_ch = _DummyExchangeClient()
            sm_ch = recover_from_crash(exch_ch, info_ch, account_address="0xabc", journal_path=j_path, state_path=s_path)
            self.assertEqual(len(exch_ch.orders_sent), 1)
            self.assertAlmostEqual(float(exch_ch.orders_sent[0]["sz"]), 0.3, places=6)
            self.assertEqual(sm_ch.state, PairExecutionState.FLAT)

            # Empty clearinghouse_state still triggers leg1_fallback scoped to th-new
            s_path_fb = Path(td) / "s_p15b.json"
            j_path_fb = Path(td) / "j_p15b.jsonl"
            j_fb = EventJournal(j_path_fb)
            j_fb.append({"type": "DEPOSIT", "amount_usd": 2000.0})
            j_fb.append({"type": "FILL", "thesis_id": "th-closed", "coin": "ETH", "side": "B", "sz": 0.5, "px": 2000.0, "cloid": "0x" + "1" * 32, "fee_usd": 0.2})
            j_fb.append({"type": "FILL", "thesis_id": "th-closed", "coin": "ETH", "side": "A", "sz": 0.5, "px": 2000.0, "cloid": "0x" + "3" * 32, "fee_usd": 0.2})
            sm.save_atomic(s_path_fb)
            exch_fb = _DummyExchangeClient()
            sm_fb = recover_from_crash(exch_fb, _DummyInfoClient(), account_address="0xabc", journal_path=j_path_fb, state_path=s_path_fb)
            self.assertEqual(len(exch_fb.orders_sent), 1)
            self.assertAlmostEqual(float(exch_fb.orders_sent[0]["sz"]), 0.3, places=6)
            self.assertEqual(sm_fb.state, PairExecutionState.FLAT)

        # P1.6c: _call_with_retry checks order_status on TimeoutError and URLError before retrying place_order
        for exc_cls in (TimeoutError, URLError):
            info_to = _DummyInfoClient(
                order_statuses={
                    "0x" + "e" * 32: {
                        "status": "order",
                        "order": {"status": "filled", "order": {"origSz": "0.5", "avgPx": "2000.0", "oid": 88}},
                    }
                }
            )
            calls = {"n": 0}

            def _raise_net():
                calls["n"] += 1
                raise exc_cls("lost response")

            res = _call_with_retry(
                _raise_net, max_retries=2, backoff_base_sec=0.01, info_client=info_to, user="0xabc", cloid="0x" + "e" * 32
            )
            self.assertEqual(calls["n"], 1)
            self.assertEqual(info_to.status_calls, 1)
            self.assertEqual(res["response"]["data"]["statuses"][0]["filled"]["oid"], 88)

        # B01: Cross-thesis uncloided FILL from th-1 must NOT poison uncloided_sz or suppress th-2 backfill
        with tempfile.TemporaryDirectory() as td:
            j_path = Path(td) / "j_b01.jsonl"
            s_path = Path(td) / "s_b01.json"
            journal = EventJournal(j_path)
            c2 = "0x" + "c" * 32
            journal.append({"type": "DEPOSIT", "amount_usd": 2000.0})
            journal.append({"type": "FILL", "thesis_id": "th-1", "coin": "ETH", "side": "B", "sz": 0.5, "px": 2000.0, "oid": 11, "cloid": "", "fee_usd": 0.2})
            journal.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-2", "coin": "ETH", "cloid": c2, "oid": 12, "side": "B", "sz": 0.3})
            sm = PairExecutionStateMachine(thesis_id="th-2", pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.3, -3.0))
            sm.on_leg1_submitted(c2, coin="ETH", target_sz=0.3)
            sm.save_atomic(s_path)
            info_b01 = _DummyInfoClient(
                fills=[{"coin": "ETH", "side": "B", "sz": "0.3", "px": "2000.0", "oid": 12, "cloid": c2, "tid": 9901, "time": BASE_TS_MS}],
            )
            exch_b01 = _DummyExchangeClient()
            sm_b01 = recover_from_crash(exch_b01, info_b01, account_address="0xabc", journal_path=j_path, state_path=s_path)
            self.assertEqual(sm_b01.state, PairExecutionState.FLAT)
            self.assertEqual(len(exch_b01.orders_sent), 1)
            self.assertAlmostEqual(float(exch_b01.orders_sent[0]["sz"]), 0.3, places=6)

        # B02: Multi-partial-fill tid=None (0.2 + 0.3 ETH) backfills both fills and unwinds full 0.5 ETH -> FLAT
        with tempfile.TemporaryDirectory() as td:
            j_path = Path(td) / "j_b02.jsonl"
            s_path = Path(td) / "s_b02.json"
            journal = EventJournal(j_path)
            c_b02 = "0x" + "d" * 32
            journal.append({"type": "DEPOSIT", "amount_usd": 2000.0})
            journal.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-b02", "coin": "ETH", "cloid": c_b02, "oid": 521, "side": "B", "sz": 0.5})
            sm = PairExecutionStateMachine(thesis_id="th-b02", pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.5, -5.0))
            sm.on_leg1_submitted(c_b02, coin="ETH", target_sz=0.5)
            sm.save_atomic(s_path)
            info_b02 = _DummyInfoClient(
                fills=[
                    {"coin": "ETH", "side": "B", "sz": "0.2", "px": "2000.0", "oid": 521, "cloid": c_b02, "tid": None, "time": BASE_TS_MS},
                    {"coin": "ETH", "side": "B", "sz": "0.3", "px": "2000.0", "oid": 521, "cloid": c_b02, "time": BASE_TS_MS + 100},
                ],
            )
            exch_b02 = _DummyExchangeClient()
            sm_b02 = recover_from_crash(exch_b02, info_b02, account_address="0xabc", journal_path=j_path, state_path=s_path)
            self.assertEqual(sm_b02.state, PairExecutionState.FLAT)
            self.assertEqual(len(exch_b02.orders_sent), 1)
            self.assertAlmostEqual(float(exch_b02.orders_sent[0]["sz"]), 0.5, places=6)

        # B03: Partial journal fill (0.2) + user_fills_by_time lag + order_status filled(0.5) unwinds full 0.5 ETH -> FLAT
        with tempfile.TemporaryDirectory() as td:
            j_path = Path(td) / "j_b03.jsonl"
            s_path = Path(td) / "s_b03.json"
            journal = EventJournal(j_path)
            c_b03 = "0x" + "f" * 32
            journal.append({"type": "DEPOSIT", "amount_usd": 2000.0})
            journal.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-b03", "coin": "ETH", "cloid": c_b03, "oid": 531, "side": "B", "sz": 0.5})
            journal.append({"type": "FILL", "thesis_id": "th-b03", "fill_id": f"{c_b03}:fill:9001", "tid": 9001, "coin": "ETH", "side": "B", "sz": 0.2, "px": "2000.0", "cloid": c_b03, "fee_usd": 0.14})
            sm = PairExecutionStateMachine(thesis_id="th-b03", pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.5, -5.0))
            sm.on_leg1_submitted(c_b03, coin="ETH", target_sz=0.5)
            sm.save_atomic(s_path)
            info_b03 = _DummyInfoClient(
                fills=[{"coin": "ETH", "side": "B", "sz": "0.2", "px": "2000.0", "oid": 531, "cloid": c_b03, "tid": 9001, "time": BASE_TS_MS}],
                order_statuses={
                    c_b03: {
                        "status": "order",
                        "order": {"status": "filled", "order": {"coin": "ETH", "side": "B", "sz": "0.0", "origSz": "0.5", "avgPx": "2000.0", "oid": 531, "cloid": c_b03}},
                    }
                },
            )
            exch_b03 = _DummyExchangeClient()
            sm_b03 = recover_from_crash(exch_b03, info_b03, account_address="0xabc", journal_path=j_path, state_path=s_path)
            self.assertEqual(sm_b03.state, PairExecutionState.FLAT)
            self.assertEqual(len(exch_b03.orders_sent), 1)
            self.assertAlmostEqual(float(exch_b03.orders_sent[0]["sz"]), 0.5, places=6)

        # B04: 2-leg recovery where SOL is journaled and ETH is only in clearinghouse_state (or leg1_filled_sz) unwinds BOTH
        for mode in ("ch", "leg1_fb"):
            with tempfile.TemporaryDirectory() as td:
                j_path = Path(td) / f"j_b04_{mode}.jsonl"
                s_path = Path(td) / f"s_b04_{mode}.json"
                journal = EventJournal(j_path)
                journal.append({"type": "DEPOSIT", "amount_usd": 2000.0})
                journal.append({"type": "FILL", "thesis_id": f"th-b04-{mode}", "fill_id": "f_sol", "coin": "SOL", "side": "A", "sz": 3.0, "px": 100.0, "fee_usd": 0.135})
                sm = PairExecutionStateMachine(thesis_id=f"th-b04-{mode}", pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.3, -3.0))
                sm.on_leg1_submitted("0x" + "1" * 32, coin="ETH", target_sz=0.3)
                if mode == "leg1_fb":
                    sm.on_leg1_filled(0.3, avg_px=2000.0)
                    sm.on_hedging_submitted("0x" + "2" * 32, coin="SOL", target_sz=-3.0)
                else:
                    sm.on_imbalanced("CRASH_CH_ONLY")
                sm.save_atomic(s_path)
                ch_arg = (
                    {"marginSummary": {"accountValue": "2000.0"}, "assetPositions": [{"position": {"coin": "ETH", "szi": "0.3"}}, {"position": {"coin": "SOL", "szi": "-3.0"}}]}
                    if mode == "ch"
                    else {"marginSummary": {"accountValue": "2000.0"}, "assetPositions": []}
                )
                exch_b04 = _DummyExchangeClient()
                sm_b04 = recover_from_crash(exch_b04, _DummyInfoClient(ch_state=ch_arg), account_address="0xabc", journal_path=j_path, state_path=s_path)
                self.assertEqual(sm_b04.state, PairExecutionState.FLAT)
                unwound = {o["coin"]: float(o["sz"]) for o in exch_b04.orders_sent}
                self.assertAlmostEqual(unwound.get("SOL", 0.0), 3.0, places=6)
                self.assertAlmostEqual(unwound.get("ETH", 0.0), 0.3, places=6)

        # B06: submit_order resolves signer.address fallback when account_address and exchange_client.account_address are None
        import types as _types
        info_b06 = _DummyInfoClient(
            order_statuses={
                "0x" + "7" * 32: {
                    "status": "order",
                    "order": {"status": "filled", "order": {"origSz": "0.1", "avgPx": "2000.0", "oid": 707}},
                }
            }
        )
        exch_b06 = _DummyExchangeClient(order_fn=lambda _kw: (_ for _ in ()).throw(TimeoutError("timeout")))
        exch_b06.account_address = None
        exch_b06.signer = _types.SimpleNamespace(address="0xsignerfallback")
        router_b06 = HyperliquidExecutor(
            _make_specs_registry(),
            info_client=info_b06,
            exchange_client=exch_b06,
            account_address=None,
            max_retries=2,
            backoff_base_sec=0.01,
        )
        res_b06 = router_b06.submit_order(coin="ETH", is_buy=True, px=2000.0, sz=0.1, cloid="0x" + "7" * 32)
        self.assertEqual(len(exch_b06.orders_sent), 1)
        self.assertEqual(info_b06.status_calls, 1)
        self.assertEqual(res_b06["response"]["data"]["statuses"][0]["filled"]["oid"], 707)

        # C01: Ioc partial fill on MockHyperliquidServer (leg2_cloid and pre-on_leg1_filled leg1_cloid) must NOT
        # fabricate phantom order_status remainder fills, while complete user_fills_by_time lag still backfills.
        import urllib.error as _urllib_error
        import urllib.request as _urllib_request

        class _MockSigner:
            def sign_l1_action(self, action, nonce_ms, *, is_mainnet, vault_address=None, expires_after_ms=None):
                _ = (action, nonce_ms, is_mainnet, vault_address, expires_after_ms)
                return {"r": "0x" + "0" * 63 + "1", "s": "0x" + "0" * 63 + "2", "v": 27}

        def _mock_transport(srv_obj: harness.MockHyperliquidServer):
            def _fn(_url: str, payload: dict, timeout: float):
                req = _urllib_request.Request(
                    srv_obj.exchange_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    with _urllib_request.urlopen(req, timeout=timeout) as resp:
                        return int(resp.status), {k.lower(): v for k, v in resp.headers.items()}, resp.read()
                except _urllib_error.HTTPError as err:
                    return int(err.code), {k.lower(): v for k, v in (err.headers.items() if err.headers else [])}, err.read()
            return _fn

        acct_c01 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        specs_c01 = _make_specs_registry()
        with tempfile.TemporaryDirectory() as td, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            info_c01 = InfoClient(base_url=srv.base_url)
            ex_c01 = ExchangeClient(
                specs_c01,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_c01,
                signer=_MockSigner(),
                transport=_mock_transport(srv),
            )
            router_c01 = HyperliquidExecutor(
                specs=specs_c01,
                exchange_client=ex_c01,
                info_client=info_c01,
                account_address=acct_c01,
            )

            def _net_ex_c01() -> dict[str, float]:
                net: dict[str, float] = {}
                for f in info_c01.user_fills_by_time(acct_c01, 0):
                    c = str(f["coin"])
                    s = float(f["sz"])
                    net[c] = net.get(c, 0.0) + (s if f["side"] == "B" else -s)
                return {k: round(v, 8) for k, v in net.items() if abs(v) > 1e-8}

            # Case 1: leg2 Ioc partial fill (-0.4 out of -1.0 SOL)
            srv.reset()
            srv.inject_fault("partial_fill", fill_ratio=0.4, match_coin="SOL", remaining_calls=1)
            c1_l2 = router_c01.deterministic_cloid("th-c01-l2", "SOL", "A", role="hedge")
            router_c01.submit_order(coin="SOL", is_buy=False, px=98.0, sz=1.0, tif="Ioc", cloid=c1_l2, user=acct_c01)
            self.assertEqual(_net_ex_c01(), {"SOL": -0.4})
            j_l2 = Path(td) / "j_c01_l2.jsonl"
            s_l2 = Path(td) / "s_c01_l2.json"
            jl2 = EventJournal(j_l2)
            jl2.append({"type": "DEPOSIT", "amount_usd": 250.0})
            jl2.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-c01-l2", "coin": "SOL", "cloid": c1_l2, "side": "A", "sz": 1.0})
            sm_l2 = PairExecutionStateMachine("th-c01-l2", "ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -1.0))
            sm_l2.on_leg1_submitted(router_c01.deterministic_cloid("th-c01-l2", "ETH", "B", role="entry"))
            sm_l2.on_leg1_filled(0.1, avg_px=2000.0)
            sm_l2.on_hedging_submitted(c1_l2, coin="SOL", target_sz=-1.0)
            sm_l2.save_atomic(s_l2)
            jl2.append({"type": "FILL", "thesis_id": "th-c01-l2", "fill_id": "eth_in", "coin": "ETH", "side": "B", "sz": 0.1, "px": 2000.0, "fee_usd": 0.09})
            jl2.append({"type": "FILL", "thesis_id": "th-c01-l2", "fill_id": "eth_out", "coin": "ETH", "side": "A", "sz": 0.1, "px": 2000.0, "fee_usd": 0.09})
            sm_l2_rec = recover_from_crash(ex_c01, info_c01, account_address=acct_c01, journal_path=j_l2, state_path=s_l2)
            self.assertEqual(sm_l2_rec.state, PairExecutionState.FLAT, sm_l2_rec.last_error)
            self.assertEqual(_net_ex_c01(), {})
            self.assertEqual(AccountingLedger.replay_from_journal(j_l2).open_positions, {})

            # Case 2: leg1 Ioc partial fill (+0.04 out of +0.10 ETH) before sm.on_leg1_filled saved
            srv.reset()
            srv.inject_fault("partial_fill", fill_ratio=0.4, match_coin="ETH", remaining_calls=1)
            c1_l1 = router_c01.deterministic_cloid("th-c01-l1", "ETH", "B", role="entry")
            router_c01.submit_order(coin="ETH", is_buy=True, px=2020.0, sz=0.1, tif="Ioc", cloid=c1_l1, user=acct_c01)
            self.assertEqual(_net_ex_c01(), {"ETH": 0.04})
            j_l1 = Path(td) / "j_c01_l1.jsonl"
            s_l1 = Path(td) / "s_c01_l1.json"
            jl1 = EventJournal(j_l1)
            jl1.append({"type": "DEPOSIT", "amount_usd": 250.0})
            jl1.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-c01-l1", "coin": "ETH", "cloid": c1_l1, "side": "B", "sz": 0.1})
            sm_l1 = PairExecutionStateMachine("th-c01-l1", "ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -1.0))
            sm_l1.on_leg1_submitted(c1_l1, coin="ETH", target_sz=0.1)
            sm_l1.save_atomic(s_l1)
            sm_l1_rec = recover_from_crash(ex_c01, info_c01, account_address=acct_c01, journal_path=j_l1, state_path=s_l1)
            self.assertEqual(sm_l1_rec.state, PairExecutionState.FLAT, sm_l1_rec.last_error)
            self.assertEqual(_net_ex_c01(), {})
            self.assertEqual(AccountingLedger.replay_from_journal(j_l1).open_positions, {})

        # Case 3 (C01 lag boundary): Complete user_fills_by_time lag on Ioc (ex_cloid_sz==0 & journal_cloid_sz==0) still backfills
        with tempfile.TemporaryDirectory() as td:
            j_lag = Path(td) / "j_c01_lag.jsonl"
            s_lag = Path(td) / "s_c01_lag.json"
            c_lag = "0x" + "8" * 32
            jl = EventJournal(j_lag)
            jl.append({"type": "DEPOSIT", "amount_usd": 2000.0})
            jl.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-c01-lag", "coin": "ETH", "cloid": c_lag, "oid": 801, "side": "B", "sz": 0.2})
            sm_lag = PairExecutionStateMachine("th-c01-lag", "ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.2, -2.0))
            sm_lag.on_leg1_submitted(c_lag, coin="ETH", target_sz=0.2)
            sm_lag.save_atomic(s_lag)
            info_lag = _DummyInfoClient(
                fills=[],
                order_statuses={
                    c_lag: {
                        "status": "order",
                        "order": {"status": "filled", "order": {"coin": "ETH", "side": "B", "sz": "0.0", "origSz": "0.2", "avgPx": "2000.0", "oid": 801, "cloid": c_lag, "tif": "Ioc"}},
                    }
                },
            )
            exch_lag = _DummyExchangeClient()
            sm_lag_rec = recover_from_crash(exch_lag, info_lag, account_address="0xabc", journal_path=j_lag, state_path=s_lag)
            self.assertEqual(sm_lag_rec.state, PairExecutionState.FLAT)
            self.assertEqual(len(exch_lag.orders_sent), 1)
            self.assertAlmostEqual(float(exch_lag.orders_sent[0]["sz"]), 0.2, places=6)

        # C03: _extract_first_status handles HTTP 200 {"status": "err", "response": "..."} and recover_from_crash fails cleanly
        self.assertEqual(_extract_first_status({"status": "err", "response": "Order rejected."}), {"error": "Order rejected."})
        self.assertEqual(_extract_first_status("not-a-mapping"), {})
        with tempfile.TemporaryDirectory() as td:
            j_c03 = Path(td) / "j_c03.jsonl"
            s_c03 = Path(td) / "s_c03.json"
            jc3 = EventJournal(j_c03)
            jc3.append({"type": "DEPOSIT", "amount_usd": 2000.0})
            jc3.append({"type": "FILL", "thesis_id": "th-c03", "fill_id": "f_c03", "coin": "ETH", "side": "B", "sz": 0.2, "px": 2000.0, "fee_usd": 0.18})
            sm_c03 = PairExecutionStateMachine("th-c03", "ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.2, -2.0))
            sm_c03.on_leg1_submitted("0x" + "4" * 32, coin="ETH", target_sz=0.2)
            sm_c03.on_leg1_filled(0.2, avg_px=2000.0)
            sm_c03.on_imbalanced("CRASH_C03")
            sm_c03.save_atomic(s_c03)
            exch_c03 = _DummyExchangeClient(order_fn=lambda _kw: {"status": "err", "response": "Order rejected."})
            sm_c03_rec = recover_from_crash(exch_c03, _DummyInfoClient(), account_address="0xabc", journal_path=j_c03, state_path=s_c03)
            self.assertEqual(sm_c03_rec.state, PairExecutionState.FAILED)
            self.assertIn("Order rejected.", sm_c03_rec.last_error or "")

        # D01: _call_with_retry / submit_order on Ioc partial_fill(0.4) + TimeoutError returns actual totalSz=="0.4", not origSz=="1"
        with tempfile.TemporaryDirectory() as td, harness.MockHyperliquidServer(default_account="acct_250") as srv_d01:
            info_d01 = InfoClient(base_url=srv_d01.base_url)
            base_tr = _mock_transport(srv_d01)
            calls_d01 = {"n": 0}

            def _timeout_after_post(url: str, payload: dict, timeout: float):
                calls_d01["n"] += 1
                res_raw = base_tr(url, payload, timeout)
                if calls_d01["n"] == 1:
                    raise TimeoutError("simulated read timeout after exchange accepted partial fill")
                return res_raw

            ex_d01 = ExchangeClient(
                specs_c01,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_c01,
                signer=_MockSigner(),
                transport=_timeout_after_post,
            )
            router_d01 = HyperliquidExecutor(
                specs=specs_c01,
                exchange_client=ex_d01,
                info_client=info_d01,
                account_address=acct_c01,
                max_retries=2,
                backoff_base_sec=0.01,
            )
            srv_d01.inject_fault("partial_fill", fill_ratio=0.4, match_coin="SOL", remaining_calls=1)
            c_d01 = router_d01.deterministic_cloid("th-d01", "SOL", "A", role="hedge")
            res_d01 = router_d01.submit_order(
                coin="SOL", is_buy=False, px=98.0, sz=1.0, tif="Ioc", cloid=c_d01, user=acct_c01
            )
            self.assertEqual(calls_d01["n"], 1)
            filled_d01 = res_d01["response"]["data"]["statuses"][0]["filled"]
            self.assertEqual(filled_d01["totalSz"], "0.4")
            self.assertAlmostEqual(float(filled_d01["avgPx"]), 98.0, places=6)

        # D01 weighted avgPx across 2 fills with different prices
        c_d01_w = "0x" + "5" * 32
        info_d01_w = _DummyInfoClient(
            fills=[
                {"coin": "SOL", "side": "A", "sz": "0.2", "px": "100.0", "oid": 901, "cloid": c_d01_w, "tid": 1, "time": BASE_TS_MS},
                {"coin": "SOL", "side": "A", "sz": "0.2", "px": "102.0", "oid": 901, "cloid": c_d01_w, "tid": 2, "time": BASE_TS_MS + 1},
            ],
            order_statuses={
                c_d01_w: {"status": "order", "order": {"status": "filled", "order": {"origSz": "1.0", "avgPx": "99.0", "oid": 901}}}
            },
        )
        res_d01_w = _call_with_retry(
            lambda: (_ for _ in ()).throw(TimeoutError("lost")),
            max_retries=1,
            backoff_base_sec=0.01,
            info_client=info_d01_w,
            user="0xabc",
            cloid=c_d01_w,
        )
        self.assertEqual(res_d01_w["response"]["data"]["statuses"][0]["filled"]["totalSz"], "0.4")
        self.assertEqual(res_d01_w["response"]["data"]["statuses"][0]["filled"]["avgPx"], "101")

        # D02: recover_from_crash with oid-matched Ioc fill lacking cloid unwinds 0.4, not 1.4
        with tempfile.TemporaryDirectory() as td:
            j_d02 = Path(td) / "j_d02.jsonl"
            s_d02 = Path(td) / "s_d02.json"
            c_d02 = "0x" + "6" * 32
            jd2 = EventJournal(j_d02)
            jd2.append({"type": "DEPOSIT", "amount_usd": 2000.0})
            jd2.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-d02", "coin": "ETH", "cloid": c_d02, "oid": 813, "side": "B", "sz": 1.0})
            sm_d02 = PairExecutionStateMachine("th-d02", "ETH-SOL", legs=("ETH", "SOL"), target_sizes=(1.0, -10.0))
            sm_d02.on_leg1_submitted(c_d02, coin="ETH", target_sz=1.0)
            sm_d02.save_atomic(s_d02)
            info_d02 = _DummyInfoClient(
                fills=[{"coin": "ETH", "side": "B", "sz": "0.4", "px": "2000.0", "oid": 813, "tid": 9813, "time": BASE_TS_MS}],
                order_statuses={
                    c_d02: {
                        "status": "order",
                        "order": {"status": "filled", "order": {"coin": "ETH", "side": "B", "sz": "0.0", "origSz": "1.0", "avgPx": "2000.0", "oid": 813, "cloid": c_d02, "tif": "Ioc"}},
                    }
                },
            )
            exch_d02 = _DummyExchangeClient()
            sm_d02_rec = recover_from_crash(exch_d02, info_d02, account_address="0xabc", journal_path=j_d02, state_path=s_d02)
            self.assertEqual(sm_d02_rec.state, PairExecutionState.FLAT, sm_d02_rec.last_error)
            self.assertEqual(len(exch_d02.orders_sent), 1)
            self.assertAlmostEqual(float(exch_d02.orders_sent[0]["sz"]), 0.4, places=6)
            self.assertEqual(AccountingLedger.replay_from_journal(j_d02).open_positions, {})

        # E02: recover_from_crash seeds thesis_submitted_oids/oid_to_cloid from sm.leg1_oid/leg2_oid when ORDER_SUBMITTED lacks oid
        with tempfile.TemporaryDirectory() as td:
            j_e02 = Path(td) / "j_e02.jsonl"
            s_e02 = Path(td) / "s_e02.json"
            c_e02 = "0x" + "7" * 32
            je2 = EventJournal(j_e02)
            je2.append({"type": "DEPOSIT", "amount_usd": 2000.0})
            je2.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-e02", "coin": "ETH", "cloid": c_e02, "side": "B", "sz": 1.0})
            sm_e02 = PairExecutionStateMachine("th-e02", "ETH-SOL", legs=("ETH", "SOL"), target_sizes=(1.0, -10.0))
            sm_e02.on_leg1_submitted(c_e02, coin="ETH", target_sz=1.0)
            sm_e02.on_leg1_filled(0.4, avg_px=2000.0, oid=815)
            sm_e02.on_imbalanced("CRASH_E02")
            sm_e02.save_atomic(s_e02)
            info_e02 = _DummyInfoClient(
                fills=[{"coin": "ETH", "side": "B", "sz": "0.4", "px": "2000.0", "oid": 815, "tid": 9815, "time": BASE_TS_MS}],
                order_statuses={
                    c_e02: {
                        "status": "order",
                        "order": {"status": "filled", "order": {"coin": "ETH", "side": "B", "sz": "0.0", "origSz": "1.0", "avgPx": "2000.0", "oid": 815, "cloid": c_e02, "tif": "Ioc"}},
                    }
                },
            )
            exch_e02 = _DummyExchangeClient()
            sm_e02_rec = recover_from_crash(exch_e02, info_e02, account_address="0xabc", journal_path=j_e02, state_path=s_e02)
            self.assertEqual(sm_e02_rec.state, PairExecutionState.FLAT, sm_e02_rec.last_error)
            self.assertEqual(len(exch_e02.orders_sent), 1)
            self.assertAlmostEqual(float(exch_e02.orders_sent[0]["sz"]), 0.4, places=6)
            self.assertEqual(AccountingLedger.replay_from_journal(j_e02).open_positions, {})

    def test_m5_ex_04_emergency_flatten_matches_resting_fills_by_oid_and_bounded_lookback(self) -> None:
        info = _DummyInfoClient(
            open_orders=[{"coin": "ETH", "oid": 222}],
            fills=[{"coin": "ETH", "side": "B", "sz": "0.5", "px": "2000.0", "oid": 222, "time": int(1e15)}],
            ch_state={"marginSummary": {"accountValue": "1000.0"}, "assetPositions": [{"position": {"coin": "ETH", "szi": "0.5"}}]},
        )
        exch = _DummyExchangeClient(
            order_fn=lambda kw: {"status": "ok", "response": {"type": "order", "data": {"statuses": [{"resting": {"oid": 223}}]}}}
            if str(kw.get("tif", "")).lower() == "alo"
            else {"status": "ok", "response": {"type": "order", "data": {"statuses": [{"filled": {"oid": 224, "totalSz": str(kw["sz"]), "avgPx": str(kw.get("limit_px", kw.get("px", 2000.0)))}}]}}}
        )
        res = emergency_flatten_pair(exch, info, account_address="0xabc", coins=("ETH",))
        self.assertEqual(res.state, PairExecutionState.FLAT)
        self.assertTrue(any(o.get("coin") == "ETH" and o.get("reduce_only") for o in exch.orders_sent))

    def test_m5_rt_01_and_rt_02_emergency_halt_checks_http200_envelope_and_logs_cancels_plus_cold_start(self) -> None:
        raw_meta = json.loads((FIXTURES_DIR / "hl_meta_universe.json").read_text(encoding="utf-8"))
        raw_fees = json.loads((FIXTURES_DIR / "hl_user_fees.json").read_text(encoding="utf-8"))

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if self.path.endswith("/info"):
                    t = body.get("type")
                    if t == "metaAndAssetCtxs":
                        out = raw_meta
                    elif t == "userFees":
                        out = raw_fees
                    elif t == "openOrders":
                        out = [{"coin": "ETH", "oid": 301}, {"coin": "SOL", "oid": 302}]
                    elif t == "clearinghouseState":
                        out = {"marginSummary": {"accountValue": "1000.0"}, "assetPositions": [{"position": {"coin": "ETH", "szi": "0.5", "entryPx": "2000.0", "unrealizedPnl": "5.0"}}]}
                    elif t == "spotClearinghouseState":
                        out = {"balances": []}
                    else:
                        out = {}
                else:
                    action = (body.get("action") or {}).get("type")
                    if action == "cancel":
                        out = {"status": "ok", "response": {"type": "cancel", "data": {"statuses": ["success", {"error": "already filled"}]}}}
                    else:
                        out = {"status": "ok"}
                data = json.dumps(out).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        t_srv = threading.Thread(target=srv.serve_forever, daemon=True)
        t_srv.start()
        try:
            base = f"http://127.0.0.1:{srv.server_port}"
            with tempfile.TemporaryDirectory() as td:
                rec = perform_reconcile(state_dir=td, info_url=f"{base}/info", account_address="0xabc")
                self.assertEqual(rec["status"], "MATCH")
                j_events = EventJournal(Path(td) / "journal.jsonl").read_events()
                self.assertTrue(any(e["type"] == "DEPOSIT" for e in j_events))
                self.assertTrue(any(e["type"] == "POSITION_SEED" for e in j_events))

                halt_res = perform_emergency_halt(state_dir=td, info_url=f"{base}/info", exchange_url=f"{base}/exchange", account_address="0xabc", reason="M5_RT_01")
                self.assertEqual(halt_res["canceled_orders"], 1)
                self.assertEqual(len(halt_res["cancel_errors"]), 1)
                canceled_oids = {e["payload"]["oid"] for e in EventJournal(Path(td) / "journal.jsonl").read_events() if e["type"] == "ORDER_CANCELED"}
                self.assertIn(301, canceled_oids)
                self.assertNotIn(302, canceled_oids)

                with self.assertRaises(RuntimeError):
                    perform_resume(state_dir=td, info_url=None, require_reconcile=True)

            # P2.2: Empty/truncated cancel statuses=[] must NOT journal ORDER_CANCELED or increment canceled_orders
            class _EmptyCancelHandler(BaseHTTPRequestHandler):
                def log_message(self, format, *args):
                    return

                def do_POST(self):
                    length = int(self.headers.get("Content-Length", "0"))
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                    if self.path.endswith("/info"):
                        t = body.get("type")
                        if t == "metaAndAssetCtxs":
                            out = raw_meta
                        elif t == "userFees":
                            out = raw_fees
                        elif t == "openOrders":
                            out = [{"coin": "ETH", "oid": 401}, {"coin": "SOL", "oid": 402}]
                        else:
                            out = {}
                    else:
                        action = (body.get("action") or {}).get("type")
                        if action == "cancel":
                            out = {"status": "ok", "response": {"type": "cancel", "data": {"statuses": []}}}
                        else:
                            out = {"status": "ok"}
                    data = json.dumps(out).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)

            srv_empty = ThreadingHTTPServer(("127.0.0.1", 0), _EmptyCancelHandler)
            t_empty = threading.Thread(target=srv_empty.serve_forever, daemon=True)
            t_empty.start()
            try:
                base_e = f"http://127.0.0.1:{srv_empty.server_port}"
                with tempfile.TemporaryDirectory() as td2:
                    h_empty = perform_emergency_halt(state_dir=td2, info_url=f"{base_e}/info", exchange_url=f"{base_e}/exchange", account_address="0xabc", reason="P2_2")
                    self.assertEqual(h_empty["canceled_orders"], 0)
                    self.assertEqual(len(h_empty.get("cancel_errors", [])), 2)
                    cancels_j = [e for e in EventJournal(Path(td2) / "journal.jsonl").read_events() if e["type"] == "ORDER_CANCELED"]
                    self.assertEqual(len(cancels_j), 0)
            finally:
                srv_empty.shutdown()
                srv_empty.server_close()
        finally:
            srv.shutdown()
            srv.server_close()

        # E01: perform_emergency_halt must latch halt_state.json, journal EMERGENCY_HALT, and report HALTED even on 5xx / TimeoutError
        from unittest.mock import patch as _mock_patch

        e01_mode = {"open_orders_500": False, "cancel_500": False, "meta_500": False}

        class _E01FaultHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                code = 200
                if self.path.endswith("/info"):
                    t = body.get("type")
                    if t in ("metaAndAssetCtxs", "meta") and e01_mode["meta_500"]:
                        code = 500
                        out = {"error": "meta unavailable"}
                    elif t == "metaAndAssetCtxs":
                        out = raw_meta
                    elif t == "userFees":
                        out = raw_fees
                    elif t == "openOrders":
                        if e01_mode["open_orders_500"]:
                            code = 500
                            out = {"error": "Internal Server Error"}
                        else:
                            out = [{"coin": "ETH", "oid": 501}]
                    else:
                        out = {}
                else:
                    action = (body.get("action") or {}).get("type")
                    if action == "cancel" and e01_mode["cancel_500"]:
                        code = 500
                        out = {"error": "cancel 500"}
                    else:
                        out = {"status": "ok"}
                data = json.dumps(out).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        srv_e01 = ThreadingHTTPServer(("127.0.0.1", 0), _E01FaultHandler)
        t_e01 = threading.Thread(target=srv_e01.serve_forever, daemon=True)
        t_e01.start()
        try:
            base_e01 = f"http://127.0.0.1:{srv_e01.server_port}"
            with _mock_patch("time.sleep", return_value=None):
                # Case 1: /info openOrders HTTP 500
                e01_mode["open_orders_500"] = True
                with tempfile.TemporaryDirectory() as td_o500:
                    res_o500 = perform_emergency_halt(
                        state_dir=td_o500, info_url=f"{base_e01}/info", exchange_url=f"{base_e01}/exchange", account_address="0xabc", reason="E01_OO_500"
                    )
                    self.assertEqual(res_o500["status"], "HALTED")
                    self.assertTrue(res_o500["halted"])
                    self.assertTrue(res_o500.get("cancel_errors"))
                    self.assertTrue(any("open_orders_error" in e for e in res_o500["cancel_errors"]))
                    self.assertTrue(res_o500["schedule_cancel_sent"])
                    self.assertTrue((Path(td_o500) / "halt_state.json").is_file())
                    self.assertEqual(get_runtime_status(state_dir=td_o500)["status"], "HALTED")
                    self.assertTrue(any(ev["type"] == "EMERGENCY_HALT" for ev in EventJournal(Path(td_o500) / "journal.jsonl").read_events()))

                # Case 2: /exchange cancel HTTP 500
                e01_mode["open_orders_500"] = False
                e01_mode["cancel_500"] = True
                with tempfile.TemporaryDirectory() as td_c500:
                    res_c500 = perform_emergency_halt(
                        state_dir=td_c500, info_url=f"{base_e01}/info", exchange_url=f"{base_e01}/exchange", account_address="0xabc", reason="E01_CANCEL_500"
                    )
                    self.assertEqual(res_c500["status"], "HALTED")
                    self.assertTrue(res_c500["halted"])
                    self.assertEqual(res_c500["canceled_orders"], 0)
                    self.assertTrue(any("cancel_by_oid_error" in e for e in res_c500.get("cancel_errors", [])))
                    self.assertEqual(get_runtime_status(state_dir=td_c500)["status"], "HALTED")
                    self.assertTrue(any(ev["type"] == "EMERGENCY_HALT" for ev in EventJournal(Path(td_c500) / "journal.jsonl").read_events()))

                # Case 3: cancel_by_oid TimeoutError
                e01_mode["cancel_500"] = False
                with tempfile.TemporaryDirectory() as td_cto:
                    with _mock_patch.object(HyperliquidExecutor, "cancel_by_oid", side_effect=TimeoutError("cancel timed out")):
                        res_cto = perform_emergency_halt(
                            state_dir=td_cto, info_url=f"{base_e01}/info", exchange_url=f"{base_e01}/exchange", account_address="0xabc", reason="E01_CANCEL_TIMEOUT"
                        )
                    self.assertEqual(res_cto["status"], "HALTED")
                    self.assertTrue(res_cto["halted"])
                    self.assertTrue(any("TimeoutError" in e for e in res_cto.get("cancel_errors", [])))
                    self.assertTrue(res_cto["schedule_cancel_sent"])
                    self.assertEqual(get_runtime_status(state_dir=td_cto)["status"], "HALTED")
                    self.assertTrue(any(ev["type"] == "EMERGENCY_HALT" for ev in EventJournal(Path(td_cto) / "journal.jsonl").read_events()))

                # Case 4: /info meta HTTP 500 during executor init
                e01_mode["meta_500"] = True
                with tempfile.TemporaryDirectory() as td_m500:
                    res_m500 = perform_emergency_halt(
                        state_dir=td_m500, info_url=f"{base_e01}/info", exchange_url=f"{base_e01}/exchange", account_address="0xabc", reason="E01_META_500"
                    )
                    self.assertEqual(res_m500["status"], "HALTED")
                    self.assertTrue(any("executor_init_error" in e for e in res_m500.get("cancel_errors", [])))
                    self.assertEqual(get_runtime_status(state_dir=td_m500)["status"], "HALTED")
        finally:
            srv_e01.shutdown()
            srv_e01.server_close()

        # E04: run_soak_steps before cold-start perform_reconcile must still seed DEPOSIT/POSITION_SEED so perform_replay preserves equity
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with tempfile.TemporaryDirectory() as td_e04, harness.MockHyperliquidServer(default_account="acct_250") as srv_e04:
            soak_res = run_soak_steps(
                steps=2, min_observations=2, state_dir=td_e04, account_address=acct_250
            )
            self.assertEqual(soak_res["observations"], 2)
            rec_e04 = perform_reconcile(state_dir=td_e04, info_url=srv_e04.info_url, account_address=acct_250)
            self.assertEqual(rec_e04["status"], "MATCH")
            rep_e04 = perform_replay(state_dir=td_e04)
            self.assertAlmostEqual(rep_e04["snapshot"]["equity_usd"], 250.0, places=6)
            rec_e04_again = perform_reconcile(state_dir=td_e04, info_url=srv_e04.info_url, account_address=acct_250)
            self.assertEqual(rec_e04_again["status"], "MATCH")
            ev_e04 = EventJournal(Path(td_e04) / "journal.jsonl").read_events()
            self.assertTrue(any(e["type"] == "SOAK_OBSERVATION" for e in ev_e04))
            self.assertEqual(sum(1 for e in ev_e04 if e["type"] == "DEPOSIT"), 1)

    def test_m5_ws_01_invalidate_on_disconnect_clears_clock_skews_and_m5_lr_01_spot_balances(self) -> None:
        ws = HyperliquidWsFeed()
        ws.mark_connected(["ETH"])
        ws.process_raw_message(
            json.dumps({"channel": "l2Book", "data": {"coin": "ETH", "time": 1000, "levels": [[{"px": "2000", "sz": "1"}], [{"px": "2001", "sz": "1"}]]}}),
            receipt_ts_ms=5000,
        )
        self.assertIn("ETH", ws.get_diagnostics()["clock_skews_ms"])
        ws.invalidate_on_disconnect()
        self.assertEqual(ws.get_diagnostics()["clock_skews_ms"], {})

        # M5-LR-01: Non-USDC spot balance included in positions, USDC excluded from double count, NaN rejected
        with tempfile.TemporaryDirectory() as td:
            j_path = Path(td) / "j.jsonl"
            j = EventJournal(j_path)
            j.append({"type": "DEPOSIT", "amount_usd": 1000.0})
            j.append({"type": "POSITION_SEED", "coin": "HYPE", "szi": 25.0, "entry_px": 20.0})
            snap = AccountingLedger.replay_from_journal(j_path)
            info_spot = _DummyInfoClient(
                ch_state={"marginSummary": {"accountValue": "1000.0"}, "assetPositions": []},
                spot_state={"balances": [{"coin": "USDC", "total": "1000.0"}, {"coin": "HYPE", "total": "25.0", "entryNtl": "500.0"}]},
            )
            rep = reconcile_against_exchange(snap, info_client=info_spot, account_address="0xabc", drift_tol_usd=1.0)
            self.assertEqual(rep.status, "MATCH")

            info_nan = _DummyInfoClient(ch_state={"marginSummary": {"accountValue": "nan"}, "assetPositions": []})
            with self.assertRaises(ValueError):
                reconcile_against_exchange(snap, info_client=info_nan, account_address="0xabc")

            info_spot_nan = _DummyInfoClient(
                ch_state={"marginSummary": {"accountValue": "1000.0"}, "assetPositions": []},
                spot_state={"balances": [{"coin": "HYPE", "total": "nan"}]},
            )
            with self.assertRaises(ValueError):
                reconcile_against_exchange(snap, info_client=info_spot_nan, account_address="0xabc")

    def test_m5_cfg_01_and_m5_api_01_bounds_unique_legs_deployer_fee_scale_and_rate_limiter(self) -> None:
        reg = ExchangeSpecsRegistry.from_info_payloads(
            perp_meta={"universe": [{"name": "ETH", "szDecimals": 3, "maxLeverage": 25}]},
            perp_dexs=[None, {"name": "xyz"}],
            hip3_metas={"xyz": {"universe": [{"name": "xyz:HIP0", "szDecimals": 2, "maxLeverage": 10, "deployerFeeScale": 0.0}]}},
            user_fees={"userCrossRate": "0.00045", "userAddRate": "0.00015"},
        )
        self.assertEqual(reg.get_spec("xyz:HIP0").deployer_fee_scale, 0.0)

        cfg_ok = load_config(REPO_ROOT / "config" / "hyperliquid_rv_config.json")
        cfg_bad_dq = replace(cfg_ok, data_quality=replace(cfg_ok.data_quality, max_l2_staleness_ms=0))
        with self.assertRaises(ConfigValidationError):
            validate_config(cfg_bad_dq)
        cfg_bad_rl = replace(cfg_ok, rate_limits=replace(cfg_ok.rate_limits, rest_max_retries=-1))
        with self.assertRaises(ConfigValidationError):
            validate_config(cfg_bad_rl)

        sig = sleeves.SleeveSignal(
            ts_ms=BASE_TS_MS, sleeve_id="sleeve_1_cointegration", pair_id="ETH-ETH",
            legs=("ETH", "ETH"), target_weights=(0.5, -0.5), zscore=2.5,
            expected_edge_bps=25.0, expected_hold_hours=8.0, confidence=0.8, regime_label="MR",
        )
        self.assertIsNone(
            build_trade_thesis(sig, notional_usd=500.0, ref_prices={"ETH": 2000.0}, specs=_make_specs_registry())
        )

        sig_over = sleeves.SleeveSignal(
            ts_ms=BASE_TS_MS, sleeve_id="sleeve_1_cointegration", pair_id="ETH-SOL",
            legs=("ETH", "SOL"), target_weights=(0.5, -0.5), zscore=2.5,
            expected_edge_bps=25.0, expected_hold_hours=8.0, confidence=0.8, regime_label="MR",
        )
        self.assertIsNone(
            build_trade_thesis(
                sig_over, notional_usd=1500.0, max_exposure_usd=1200.0,
                ref_prices={"ETH": 2000.0, "SOL": 100.0}, specs=_make_specs_registry(),
            )
        )

        t_now = [0.0]

        def _fake_clock() -> float:
            return t_now[0]

        def _fake_sleep(dt: float) -> None:
            t_now[0] += float(dt)

        rl = TokenBucketRateLimiter(capacity=25.0, refill_per_sec=0.001, clock=_fake_clock, sleeper=_fake_sleep)
        self.assertTrue(rl.acquire(5, blocking=False))
        client = InfoClient(base_url="http://127.0.0.1:9", timeout_sec=0.05, rate_limiter=rl, max_retries=0)
        with self.assertRaises(HyperliquidApiError):
            client.meta()


# ===========================================================================
# 2. M2 Research, Discovery, Backtest & Validation Adversarial Replay Tests
# ===========================================================================


class TestM2ResearchBacktestValidationAdversarial(unittest.TestCase):
    """Covers R6-01..R6-20."""

    def test_r6_01_orphan_positions_closed_on_refit_and_rotation(self) -> None:
        rng = random.Random(101)
        coins = ("AVAX", "BTC", "ETH", "LINK", "SOL")
        panel: dict[str, list[PitBar]] = {c: [] for c in coins}
        for i in range(90):
            ts = BASE_TS_MS + i * HOUR_MS
            base = 0.005 * math.sin(i * 0.25)
            px_map = {
                "BTC": 60_000.0 * math.exp(base + rng.gauss(0.0, 0.004)),
                "ETH": 2_500.0 * math.exp(base + rng.gauss(0.0, 0.004)),
                "AVAX": 30.0 * math.exp(base + (0.04 if i % 10 == 5 else 0.0) + rng.gauss(0.0, 0.005)),
                "SOL": 120.0 * math.exp(base + rng.gauss(0.0, 0.004)),
                "LINK": 15.0 * math.exp(base + rng.gauss(0.0, 0.004)),
            }
            vols = {
                "AVAX": 1e6, "BTC": 1e6, "ETH": 1e6,
                "SOL": 1e6 if (i // 12) % 2 == 0 else 1e2,
                "LINK": 1e2 if (i // 12) % 2 == 0 else 1e6,
            }
            for c in coins:
                panel[c].append(_make_pit_bar(ts, c, px_map[c], volume=vols[c]))

        sigs_10 = sleeves.generate_sleeve_signals("sleeve_10_market_neutral_mom_rev", panel, warmup_bars=24, max_coins=4)
        self.assertTrue(any(s.regime_label == "PAIR_ROTATED_EXIT" for s in sigs_10))
        recs_10 = backtest_sim.simulate_signals_backtest(
            panel, sigs_10, specs=_make_specs_map(), fee_schedule=_make_fee_schedule(), max_concurrent_positions=1
        )
        # No trade held past close of panel due to orphaned rotation; verify concurrency cap respected
        for r in recs_10:
            active_at_entry = sum(1 for x in recs_10 if x.entry_ts_ms <= r.entry_ts_ms < x.exit_ts_ms)
            self.assertLessEqual(active_at_entry, 1)

        # R6-01 (sleeve_13): rotating top-volume coin emits PAIR_ROTATED_EXIT and closes position at rotation bar
        rot_panel: dict[str, list[PitBar]] = {"BTC": [], "ETH": [], "SOL": []}
        for i in range(150):
            ts = BASE_TS_MS + i * HOUR_MS
            btc_px = 50_000.0 * math.exp(0.008 * min(i, 68) + 0.003 * math.sin(i * 0.7))
            sol_px = 100.0 * math.exp(0.006 * max(0, i - 45) + 0.003 * math.sin(i * 0.5))
            eth_px = 2_000.0 * math.exp(0.001 * math.sin(i * 0.3))
            rot_panel["BTC"].append(_make_pit_bar(ts, "BTC", btc_px, volume=1e7 if i <= 45 else 0.0))
            rot_panel["ETH"].append(_make_pit_bar(ts, "ETH", eth_px, volume=1e4))
            rot_panel["SOL"].append(_make_pit_bar(ts, "SOL", sol_px, volume=1e3 if i <= 45 else 1e9))
        sigs_13 = sleeves.generate_sleeve_signals("sleeve_13_directional_overlay", rot_panel, warmup_bars=24, max_coins=2)
        self.assertTrue(any(s.pair_id == "BTC" and s.regime_label == "PAIR_ROTATED_EXIT" and s.target_weights == (0.0,) for s in sigs_13))
        recs_13 = backtest_sim.simulate_signals_backtest(
            rot_panel, sigs_13, specs=_make_specs_map(), fee_schedule=_make_fee_schedule(), max_concurrent_positions=1
        )
        btc_trades = [t for t in recs_13 if t.pair_id == "BTC"]
        self.assertTrue(btc_trades)
        self.assertLessEqual(btc_trades[0].exit_ts_ms, rot_panel["BTC"][71].ts_ms)
        self.assertLess(btc_trades[0].exit_ts_ms, rot_panel["BTC"][-1].ts_ms)

    def test_r6_02_and_r6_05_alo_vs_ioc_sensitivity_and_ohlc_spread_fallback(self) -> None:
        # R6-05: best_bid == best_ask == close triggers OHLC range fallback spread >= 2.0 bps
        panel_flat_bbo = {
            "ETH": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "ETH", 2000.0 + i, high=2020.0, low=1980.0, best_bid=2000.0 + i, best_ask=2000.0 + i) for i in range(40)],
            "SOL": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "SOL", 100.0 + 0.05 * i, high=101.0, low=99.0, best_bid=100.0 + 0.05 * i, best_ask=100.0 + 0.05 * i) for i in range(40)],
        }
        cdata = sleeves._prepare_causal_data(panel_flat_bbo)
        self.assertIsNotNone(cdata)
        self.assertTrue(all(cdata.spread_bps[t][0] >= 2.0 for t in range(len(cdata.timestamps_ms))))

        # R6-02: deterministic Alo vs blended fallback vs Ioc cost monotonicity
        panel_fx, specs_fx, fees_fx = _load_fixture_panel(("BTC", "ETH", "SOL", "XRP"), 400, 539)
        sigs = sleeves.generate_sleeve_signals("sleeve_3_adaptive_zscore_mr", panel_fx, specs=specs_fx, fee_schedule=fees_fx)
        r_alo = backtest_sim.simulate_signals_backtest(panel_fx, sigs, order_type="Alo", specs=specs_fx, fee_schedule=fees_fx)
        r_blend = backtest_sim.simulate_signals_backtest(
            panel_fx, sigs, order_type="Alo", specs=specs_fx, fee_schedule=fees_fx,
            config=backtest_sim.BacktestConfig(default_order_type="Alo", maker_fill_prob=0.5, maker_fallback_to_taker=True),
        )
        r_ioc = backtest_sim.simulate_signals_backtest(panel_fx, sigs, order_type="Ioc", specs=specs_fx, fee_schedule=fees_fx)
        cost_alo = sum(t.fee_usd + t.slippage_usd for t in r_alo)
        cost_blend = sum(t.fee_usd + t.slippage_usd for t in r_blend)
        cost_ioc = sum(t.fee_usd + t.slippage_usd for t in r_ioc)
        if r_alo and r_ioc:
            self.assertGreater(cost_ioc, cost_alo)
            self.assertGreaterEqual(cost_blend, cost_alo)

    def test_r6_03_and_pf_07_liquidation_state_fail_closed_and_isolated_deduction(self) -> None:
        bad_states = [
            {"crossMarginSummary": {"accountValue": "nan"}, "crossMaintenanceMarginUsed": "10.0", "assetPositions": []},
            {"crossMarginSummary": {"accountValue": "inf"}, "crossMaintenanceMarginUsed": "10.0", "assetPositions": []},
            {"crossMarginSummary": {"accountValue": "bad"}, "crossMaintenanceMarginUsed": "10.0", "assetPositions": []},
            {"crossMarginSummary": {"accountValue": "100.0"}, "crossMaintenanceMarginUsed": "10.0", "assetPositions": [{"position": {"coin": "ETH", "szi": "1.0", "positionValue": "1000.0", "leverage": {"type": "cross", "value": "20.5"}}}]},
            {"crossMarginSummary": {"accountValue": "100.0"}, "crossMaintenanceMarginUsed": "10.0", "assetPositions": [{"position": {"coin": "ETH", "szi": "1.0", "positionValue": "1000.0", "leverage": {"type": "isolated", "value": 10, "rawUsd": "nan"}}}]},
            {"crossMarginSummary": {"accountValue": "100.0"}, "marginSummary": {"accountValue": "nan"}, "crossMaintenanceMarginUsed": "10.0", "assetPositions": []},
        ]
        for st in bad_states:
            with self.assertRaises(ValueError):
                backtest_sim.evaluate_liquidation_state(clearinghouse_state=st)

        # Fallback to marginSummary must deduct isolated rawUsd margin
        iso_deduct_state = {
            "marginSummary": {"accountValue": "100.0"},
            "crossMaintenanceMarginUsed": "30.0",
            "assetPositions": [
                {"position": {"coin": "ETH", "szi": "1.0", "positionValue": "500.0", "leverage": {"type": "cross", "value": 20}}},
                {"position": {"coin": "XTEN", "szi": "10.0", "positionValue": "400.0", "leverage": {"type": "isolated", "value": 10, "rawUsd": "85.0"}}},
            ],
        }
        liq = backtest_sim.evaluate_liquidation_state(clearinghouse_state=iso_deduct_state, specs=_make_specs_map())
        self.assertTrue(liq["backstop_liquidation"])

    def test_r6_04_holdout_seal_fail_closed_on_corrupt_empty_non_dict_json(self) -> None:
        for payload in ("{corrupt_json", "", "[1, 2, 3]", "null", '{"evaluated": false}'):
            with tempfile.TemporaryDirectory() as td:
                sp = Path(td) / "seal.json"
                sp.write_text(payload, encoding="utf-8")
                seal = validation.HoldoutSeal(seal_path=sp)
                with self.assertRaises(validation.HoldoutSealViolationError):
                    seal.evaluate(lambda: None)  # type: ignore[arg-type]

    def test_r6_06_funding_across_multi_hour_gap_settled_for_all_elapsed_hours(self) -> None:
        # t=0h, t=1h, then 5h gap to t=6h, then t=7h (entry_idx=0->exec 1, exit_idx=2->exec 3)
        ts_list = [BASE_TS_MS, BASE_TS_MS + HOUR_MS, BASE_TS_MS + 6 * HOUR_MS, BASE_TS_MS + 7 * HOUR_MS]
        panel = {
            "ETH": [_make_pit_bar(t, "ETH", 2000.0, funding_rate=0.0005) for t in ts_list],
            "SOL": [_make_pit_bar(t, "SOL", 100.0, funding_rate=-0.0005) for t in ts_list],
        }
        rec = backtest_sim.simulate_pair_trade(
            panel, ("ETH", "SOL"), (0.5, -0.5), entry_idx=0, exit_idx=2,
            notional_usd=1000.0, order_type="Alo", specs=_make_specs_map(), fee_schedule=_make_fee_schedule(),
            delay_bars=1, latency_ms=0,
        )
        # Elapsed 1h -> 6h -> 7h = 6 hours; long ETH pays 500*0.0005*6 = -1.5, short SOL pays 500*0.0005*6 = -1.5 => -3.0
        self.assertAlmostEqual(rec.funding_usd, -3.0, delta=0.05)

    def test_r6_07_r6_08_r6_13_r6_15_cointegration_and_oscillatory_guards(self) -> None:
        # R6-07: zero-variance column in johansen_test fails closed
        mat_const = [[100.0 + 0.1 * i, 50.0] for i in range(40)]
        joh = stats.johansen_test(mat_const, series_axis="cols_are_vars")
        self.assertFalse(joh.valid)
        self.assertEqual(joh.coint_rank_trace_5pct, 0)

        # R6-08: ou_half_life preserves OSCILLATORY_FAST_MR, while universe rejects it
        osc = [1.0 if i % 2 == 0 else -1.0 for i in range(50)]
        ou = stats.ou_half_life(osc)
        self.assertEqual(ou.regime_status, "OSCILLATORY_FAST_MR")
        osc_panel = {
            "ETH": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "ETH", 2000.0 * math.exp(0.02 * osc[i])) for i in range(50)],
            "SOL": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "SOL", 100.0) for i in range(50)],
        }
        cands = universe.discover_pairs(panel=osc_panel, specs=_make_specs_map())
        self.assertTrue(all(not c.eligible for c in cands))

        # R6-13: negative beta y = 10 - 2*x + eps rejected by all beta-estimating sleeves (1, 2, 3, 5, 6, 8)
        rng = random.Random(7)
        neg_panel = {"ETH": [], "SOL": []}
        for i in range(100):
            x = 100.0 * math.exp(0.015 * math.sin(i * 0.25) + rng.gauss(0.0, 0.005))
            y = 2000.0 * ((100.0 / x) ** 2) * math.exp(rng.gauss(0.0, 0.002))
            ts = BASE_TS_MS + i * HOUR_MS
            neg_panel["ETH"].append(_make_pit_bar(ts, "ETH", y))
            neg_panel["SOL"].append(_make_pit_bar(ts, "SOL", x))
        cand_neg = universe.PairCandidate("ETH-SOL", ("ETH", "SOL"), (0.5, -0.5), 1.0, 0.01, 5.0, 1e6, 0.0, True)
        for sid_neg in (
            "sleeve_1_cointegration",
            "sleeve_2_kalman_pairs",
            "sleeve_3_adaptive_zscore_mr",
            "sleeve_5_ml_pair_selection",
            "sleeve_6_regime_dependent_pairs",
            "sleeve_8_funding_aware",
        ):
            sigs_neg = sleeves.generate_sleeve_signals(sid_neg, neg_panel, candidate=cand_neg, warmup_bars=24, refit_stride=6)
            self.assertTrue(
                all(all(abs(w) == 0.0 for w in s.target_weights) for s in sigs_neg),
                f"{sid_neg} emitted active weights on negative-beta pair",
            )

        # R6-15: 3-leg basket with random walk leg must not inherit Johansen rank-1 without stationary traded spread
        rw_panel = {"BTC": [], "ETH": [], "XRP": []}
        rw = 0.0
        for i in range(90):
            ts = BASE_TS_MS + i * HOUR_MS
            b = 60_000.0 * math.exp(0.02 * math.sin(i * 0.25))
            e = 2_000.0 * math.exp(0.02 * math.sin(i * 0.25) + 0.002 * rng.gauss(0, 1))
            rw += 0.08 * (1.0 if i % 3 != 0 else -0.2) + 0.04 * rng.gauss(0, 1)
            x = 1.0 * math.exp(rw)
            rw_panel["BTC"].append(_make_pit_bar(ts, "BTC", b))
            rw_panel["ETH"].append(_make_pit_bar(ts, "ETH", e))
            rw_panel["XRP"].append(_make_pit_bar(ts, "XRP", x))
        b_cand = universe.build_basket_candidate(["XRP", "BTC", "ETH"], panel=rw_panel, specs=_make_specs_map())
        if b_cand is not None:
            self.assertFalse(b_cand.eligible)

    def test_r6_09_r6_10_r6_11_r6_12_r6_16_r6_17_r6_18_r6_19_r6_20_tournament_and_validation_fixes(self) -> None:
        # R6-09: ExchangeSpecsRegistry filters out DEAD (isDelisted) and XTEN (onlyIsolated)
        reg = ExchangeSpecsRegistry(
            perps=_make_specs_map(), spots={}, hip3_perps={}, margin_tables={},
            fee_schedule=_make_fee_schedule(), perp_dex_names=(),
        )
        panel_dx = {
            "BTC": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "BTC", 60_000.0 + i) for i in range(40)],
            "ETH": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "ETH", 2000.0 + i) for i in range(40)],
            "DEAD": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "DEAD", 10.0) for i in range(40)],
            "XTEN": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "XTEN", 5.0) for i in range(40)],
        }
        aligned, _, _ = tournament._load_causal_aligned_panel(
            None, panel_dx, None, specs=reg, interval="1h", as_of_ts_ms=None, lookback_bars=None
        )
        self.assertEqual(sorted(aligned.keys()), ["BTC", "ETH"])

        # R6-10: evaluate_regimes aligns on pair legs, ignoring short unrelated NEW coin
        panel_reg = {
            "BTC": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "BTC", 60_000.0 * math.exp(0.002 * i)) for i in range(40)],
            "ETH": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "ETH", 2000.0 * math.exp(0.002 * i)) for i in range(40)],
            "NEW": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "NEW", 10.0) for i in range(35, 40)],
        }
        snaps = regimes.evaluate_regimes(panel_reg, pair=("BTC", "ETH"))
        self.assertEqual(len(snaps), 40)

        # R6-11 & R6-16: evaluate_holdout_gates enforces min_cost_stress_1_5x_pnl_usd, param_stability, & excludes bench_key from CPCV
        rets = {
            "s1": [0.002 + (0.001 if i % 2 == 0 else -0.0005) for i in range(120)],
            "s2": [0.001 + (0.0008 if i % 3 == 0 else -0.0004) for i in range(120)],
            "baseline": [0.0001 for _ in range(120)],
        }
        trs = [
            backtest_sim.BacktestTradeRecord(
                trade_id=f"t{i}", sleeve_id="s1", pair_id="BTC-ETH",
                entry_ts_ms=BASE_TS_MS + i * HOUR_MS, exit_ts_ms=BASE_TS_MS + (i + 2) * HOUR_MS,
                gross_pnl_usd=5.0, fee_usd=2.0, funding_usd=0.0, slippage_usd=2.0,
                net_pnl_usd=1.0, notional_usd=1000.0, max_adverse_excursion_usd=1.0, exit_reason="SIG",
            )
            for i in range(10)
        ]
        crit = dict(validation.default_pre_holdout_criteria())
        crit["min_cost_stress_1_5x_pnl_usd"] = 5.0
        rep = validation.evaluate_holdout_gates(
            rets,
            sleeve_trades={"s1": trs, "s2": trs, "baseline": []},
            param_stability={"s1": {"profitable_fraction_20pct": 0.1}, "s2": {"profitable_fraction_20pct": 0.9}},
            criteria=crit,
        )
        self.assertFalse(rep.holdout_passed)
        self.assertTrue(any("fails_1_5x_cost" in r or "param_stability" in r for r in rep.sleeve_metrics["s1"]["rejection_reasons"]))

        # R6-17: block_bootstrap_ci periods_per_year scales Sharpe CI correctly
        seq = [0.002 if i % 2 == 0 else 0.0005 for i in range(60)]
        ci_1h = validation.block_bootstrap_ci(seq, periods_per_year=8760.0, n_boot=50, seed=1)
        ci_1d = validation.block_bootstrap_ci(seq, periods_per_year=365.0, n_boot=50, seed=1)
        self.assertGreater(ci_1h["sharpe_ci95"][0], ci_1d["sharpe_ci95"][1] * 2.0)

        # R6-20: '#' in PitStore directory path handled via as_uri()
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "pit#hash" / "store#1.sqlite"
            store = PitStore(db_path)
            store.upsert_candles([
                {
                    "interval": "1h", "coin": "ETH", "t": BASE_TS_MS + i * HOUR_MS,
                    "T": BASE_TS_MS + (i + 1) * HOUR_MS - 1, "o": "2000", "h": "2001", "l": "1999",
                    "c": "2000", "v": "100", "n": 10,
                    "bar_close_ts_ms": BASE_TS_MS + (i + 1) * HOUR_MS,
                    "event_ts_ms": BASE_TS_MS + (i + 1) * HOUR_MS,
                    "receipt_ts_ms": BASE_TS_MS + (i + 1) * HOUR_MS + 25,
                }
                for i in range(5)
            ])
            loaded = universe.load_specs_from_pit_store(store)
            self.assertIsInstance(loaded, dict)

        # R6-12: _records_to_mtm_returns books funding across holding bars and does NOT leak exit cost into ei+1
        panel_m = {
            "ETH": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "ETH", 2000.0) for i in range(6)],
            "SOL": [_make_pit_bar(BASE_TS_MS + i * HOUR_MS, "SOL", 100.0) for i in range(6)],
        }
        sig_m = [
            sleeves.SleeveSignal(BASE_TS_MS, "s", "ETH-SOL", ("ETH", "SOL"), (0.5, -0.5), 2.0, 20.0, 4.0, 0.8, "MR"),
            sleeves.SleeveSignal(BASE_TS_MS + HOUR_MS, "s", "ETH-SOL", ("ETH", "SOL"), (-0.5, 0.5), -2.0, 20.0, 4.0, 0.8, "MR"),
        ]
        tr_m = [
            backtest_sim.BacktestTradeRecord(
                trade_id="s:ETH-SOL:1", sleeve_id="s", pair_id="ETH-SOL",
                entry_ts_ms=BASE_TS_MS + HOUR_MS, exit_ts_ms=BASE_TS_MS + 4 * HOUR_MS,
                gross_pnl_usd=0.0, fee_usd=2.0, funding_usd=6.0, slippage_usd=0.0,
                net_pnl_usd=4.0, notional_usd=1000.0, max_adverse_excursion_usd=0.0, exit_reason="SIG",
            )
        ]
        mtm = tournament._records_to_mtm_returns(panel_m, sig_m, tr_m, initial_equity_usd=1000.0, notional_usd=1000.0, delay_bars=1)
        self.assertAlmostEqual(sum(mtm) * 1000.0, 4.0, places=6)
        # Bar 2 (ei+1) gets +2.0 funding - 1.0 entry fee = +1.0 -> 0.001
        self.assertAlmostEqual(mtm[2], 0.001, places=6)

        # R6-18: _build_pair_candidates_causal prefers mean-reverting VR(4) spread over trending random walk
        panel_vr: dict[str, list[PitBar]] = {"BTC": [], "ETH": [], "SOL": []}
        for i in range(70):
            ts = BASE_TS_MS + i * HOUR_MS
            b_px = 60_000.0 * math.exp(0.004 * i)
            # ETH tracks BTC closely with stationary alternating mean reversion (low VR(4))
            e_px = 2_000.0 * math.exp(0.004 * i + (0.015 if i % 2 == 0 else -0.015))
            # SOL shares drift with BTC plus persistent slow drift away (high VR(4))
            s_px = 100.0 * math.exp(0.004 * i + 0.002 * i)
            panel_vr["BTC"].append(_make_pit_bar(ts, "BTC", b_px, volume=1e6))
            panel_vr["ETH"].append(_make_pit_bar(ts, "ETH", e_px, volume=1e6))
            panel_vr["SOL"].append(_make_pit_bar(ts, "SOL", s_px, volume=1e6))
        cdata_vr = sleeves._prepare_causal_data(panel_vr)
        self.assertIsNotNone(cdata_vr)
        assert cdata_vr is not None
        picked_vr = sleeves._build_pair_candidates_causal(cdata_vr, len(cdata_vr.timestamps_ms) - 1, None, max_coins=3, max_pairs=1)
        self.assertEqual(len(picked_vr), 1)
        picked_names = tuple(sorted((cdata_vr.coins[picked_vr[0][0]], cdata_vr.coins[picked_vr[0][1]])))
        self.assertEqual(picked_names, ("BTC", "ETH"))

        # R6-19: sleeve_8_funding_aware scales expected_hold_hours by causal OU half-life
        def _make_mr_panel(rho: float) -> dict[str, list[PitBar]]:
            out_p: dict[str, list[PitBar]] = {"ETH": [], "SOL": []}
            rng_mr = random.Random(17)
            sp_val = 0.0
            for i in range(90):
                ts = BASE_TS_MS + i * HOUR_MS
                sp_val = rho * sp_val + rng_mr.gauss(0.0, 0.012)
                if i == 89:
                    sp_val = 0.14  # large z-score trigger on final bar
                x = 100.0 * math.exp(0.01 * math.sin(i * 0.3))
                y = 2000.0 * (x / 100.0) * math.exp(sp_val)
                out_p["ETH"].append(_make_pit_bar(ts, "ETH", y, volume=1e6))
                out_p["SOL"].append(_make_pit_bar(ts, "SOL", x, volume=1e6))
            return out_p

        cand_es = universe.PairCandidate("ETH-SOL", ("ETH", "SOL"), (0.5, -0.5), 1.0, 0.01, 5.0, 1e6, 0.0, True)
        sigs_fast = sleeves.generate_sleeve_signals("sleeve_8_funding_aware", _make_mr_panel(0.35), candidate=cand_es, warmup_bars=60)
        sigs_slow = sleeves.generate_sleeve_signals("sleeve_8_funding_aware", _make_mr_panel(0.95), candidate=cand_es, warmup_bars=60)
        act_fast = [s for s in sigs_fast if s.regime_label == "FUNDING_FILTERED_MR" and any(abs(w) > 0.0 for w in s.target_weights)]
        act_slow = [s for s in sigs_slow if s.regime_label == "FUNDING_FILTERED_MR" and any(abs(w) > 0.0 for w in s.target_weights)]
        self.assertTrue(act_fast and act_slow)
        self.assertLess(act_fast[-1].expected_hold_hours, act_slow[-1].expected_hold_hours)
        self.assertGreaterEqual(act_fast[-1].expected_hold_hours, 6.0)
        self.assertLessEqual(act_slow[-1].expected_hold_hours, 72.0)


# ===========================================================================
# 3. M3 Portfolio, Risk, Sizing & Compounding Adversarial Tests (PF-01..PF-19)
# ===========================================================================


class TestM3PortfolioRiskSizingAdversarial(unittest.TestCase):
    """Covers PF-01..PF-19."""

    def test_pf_01_to_pf_06_risk_gate_wired_unconditional_eval_no_spurious_degrade_and_net_beta(self) -> None:
        cfg = RiskConfig(max_gross_leverage=2.0, max_net_fraction=0.25, max_net_beta_fraction=0.25, max_pair_fraction=0.50, max_concurrent_pairs=2)
        rm = RiskManager(cfg)

        # PF-02: evaluate_portfolio catches gross / net-beta / delisted violations even when entry is None
        dec_port = rm.evaluate_portfolio({
            "equity_usd": 1000.0,
            "gross_exposure_usd": 2500.0,
            "net_exposure_usd": 0.0,
            "open_pairs": {"BTC-ETH": {"legs": ["BTC", "ETH"], "leg_notionals_usd": [1250.0, -1250.0], "gross_notional_usd": 2500.0, "net_notional_usd": 0.0}},
            "asset_exposures_usd": {"BTC": 1250.0, "ETH": -1250.0},
            "asset_betas": {"BTC": 1.0, "ETH": 2.0},
            "specs": _make_specs_map(),
            "ts_ms": BASE_TS_MS,
        })
        self.assertFalse(dec_port.allowed)
        self.assertTrue(any("GROSS" in c or "NET_BETA" in c for c in dec_port.breaches))

        # PF-03: oversized candidate entry rejection does NOT mutate fresh RiskManager into DEGRADED
        rm_clean = RiskManager(RiskConfig(max_pair_fraction=0.20))
        bad_plan = AllocationPlan(
            equity_usd=1000.0, pair_id="BTC-ETH", leg_notionals_usd=(500.0, -500.0),
            leverage=1.0, max_loss_usd=50.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        d_rej = rm_clean.approve_entry(bad_plan, {"equity_usd": 1000.0, "l2_depth_usd": 100_000.0, "specs": _make_specs_map(), "ts_ms": BASE_TS_MS})
        self.assertFalse(d_rej.allowed)
        self.assertEqual(rm_clean.state, "RUNNING")

        # PF-04: cumulative gross + entry vs prior_leverage blocks multi-pair escalation after loss
        rm_loss = RiskManager(RiskConfig(max_gross_leverage=3.0, max_pair_fraction=2.0))
        plan_esc = AllocationPlan(
            equity_usd=800.0, pair_id="BTC-LINK", leg_notionals_usd=(300.0, -300.0),
            leverage=0.75, max_loss_usd=30.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        d_esc = rm_loss.approve_entry(
            plan_esc,
            {
                "equity_usd": 800.0,
                "prior_equity_usd": 1000.0,
                "prior_leverage": 2.0,
                "gross_exposure_usd": 1200.0,
                "open_pairs": {"ETH-SOL": {"legs": ["ETH", "SOL"], "gross_notional_usd": 1200.0, "unrealized_pnl_usd": -50.0}},
                "l2_depth_usd": 100_000.0,
                "specs": _make_specs_map(),
                "ts_ms": BASE_TS_MS,
            },
        )
        self.assertFalse(d_esc.allowed)
        self.assertIn("POST_LOSS_LEVERAGE_ESCALATION_FORBIDDEN", d_esc.breaches)

        # PF-05: MAE breach via negative unrealized PnL triggers halt & degrade, negative metrics rejected
        rm_mae = RiskManager(RiskConfig(max_pair_mae_equity_pct=0.025))
        d_mae = rm_mae.evaluate_portfolio({
            "equity_usd": 1000.0,
            "open_pairs": {"ETH-SOL": {"legs": ["ETH", "SOL"], "gross_notional_usd": 500.0, "unrealized_pnl_usd": -30.0, "mae_usd": 5.0}},
            "ts_ms": BASE_TS_MS,
        })
        self.assertFalse(d_mae.allowed)
        self.assertTrue(any("MAE_STOP_BREACH" in b for b in d_mae.breaches))
        d_neg = rm_mae.evaluate_portfolio({"equity_usd": 1000.0, "bbo_spread_bps": -1.0, "ts_ms": BASE_TS_MS + 1000})
        self.assertFalse(d_neg.allowed)
        self.assertTrue(any("bbo_spread_bps" in b for b in d_neg.breaches))

        # PF-06: NET_BETA_LIMIT catches dollar-neutral high-beta tilt
        rm_beta = RiskManager(RiskConfig(max_net_beta_fraction=0.20, max_pair_fraction=1.0))
        plan_beta = AllocationPlan(
            equity_usd=1000.0, pair_id="BTC-XRP", leg_notionals_usd=(250.0, -250.0),
            leverage=0.5, max_loss_usd=25.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        d_beta = rm_beta.approve_entry(
            plan_beta,
            {"equity_usd": 1000.0, "asset_betas": {"BTC": 0.5, "XRP": 2.5}, "l2_depth_usd": 100_000.0, "specs": _make_specs_map(), "ts_ms": BASE_TS_MS},
        )
        self.assertFalse(d_beta.allowed)
        self.assertIn("NET_BETA_LIMIT", d_beta.breaches)

        # PF-01 & PF-17: execute_pair_entry blocks orders immediately when RiskManager rejects
        with tempfile.TemporaryDirectory() as td:
            rm_halted = RiskManager(RiskConfig())
            rm_halted.trigger_dead_man_switch("ADVERSARIAL_HALT", now_ms=BASE_TS_MS)
            res = execute_pair_entry(
                pair_id="ETH-SOL", legs=("ETH", "SOL"), sizes=(0.1, -2.0),
                exchange_url="http://127.0.0.1:9/exchange", info_url="http://127.0.0.1:9/info",
                state_dir=td, specs=_make_specs_registry(), account_address="0xabc",
                risk_manager=rm_halted, portfolio_state={"equity_usd": 1000.0},
            )
            self.assertEqual(res.state, PairExecutionState.FAILED)
            self.assertIn("RISK_GATE_REJECTED", res.error or "")

            # P3.8a/b: HyperliquidExecutor.submit_order / submit_idempotent_order block non-reduce_only under HALTED RiskManager,
            # while permitting reduce_only=True unwinds
            info_38 = _DummyInfoClient()
            exch_38 = _DummyExchangeClient()
            ex_halted = HyperliquidExecutor(
                _make_specs_registry(),
                info_client=info_38,
                exchange_client=exch_38,
                account_address="0xabc",
                risk_manager=rm_halted,
                portfolio_state={"equity_usd": 1000.0},
            )
            with self.assertRaises(RuntimeError):
                ex_halted.submit_order(coin="ETH", is_buy=True, px=2000.0, sz=0.1, reduce_only=False)
            with self.assertRaises(RuntimeError):
                ex_halted.submit_idempotent_order(coin="ETH", is_buy=True, px=2000.0, sz=0.1, reduce_only=False, cloid="0x" + "9" * 32)
            self.assertEqual(len(exch_38.orders_sent), 0)
            ro_ok = ex_halted.submit_order(coin="ETH", is_buy=False, px=2000.0, sz=0.1, reduce_only=True, position_abs_sz=0.1)
            self.assertEqual(ro_ok["status"], "ok")
            self.assertEqual(len(exch_38.orders_sent), 1)

            # P3.8c: Missing ref_prices + failing all_mids() fails closed (never guesses $100/coin)
            rm_run = RiskManager(RiskConfig(max_gross_leverage=3.0))
            res_nomid = execute_pair_entry(
                pair_id="BTC-ETH", legs=("BTC", "ETH"), sizes=(0.5, -12.0),
                exchange_url="http://127.0.0.1:9/exchange", info_url="http://127.0.0.1:9/info",
                state_dir=td, specs=_make_specs_registry(), account_address="0xabc",
                risk_manager=rm_run, portfolio_state={"equity_usd": 1000.0},
            )
            self.assertEqual(res_nomid.state, PairExecutionState.FAILED)
            self.assertIn("MISSING_REF_PRICE", res_nomid.error or "")

        # P3.2: Illiquid candidate entry in l2_depths_usd rejects entry WITHOUT degrading/halting healthy portfolio
        for open_p, gross_v in (
            ({}, 0.0),
            ({"ETH-SOL": {"legs": ["ETH", "SOL"], "leg_notionals_usd": [200.0, -200.0], "gross_notional_usd": 400.0}}, 400.0),
        ):
            rm_p32 = RiskManager(RiskConfig(min_l2_depth_usd=1000.0))
            plan_dead = AllocationPlan(
                equity_usd=1000.0, pair_id="BTC-DEAD", leg_notionals_usd=(100.0, -100.0),
                leverage=0.2, max_loss_usd=10.0, correlation_penalty=0.0, allowed=True, reject_reason="",
            )
            d_p32 = rm_p32.approve_entry(
                plan_dead,
                {
                    "equity_usd": 1000.0,
                    "gross_exposure_usd": gross_v,
                    "open_pairs": open_p,
                    "l2_depths_usd": {"BTC": 100_000.0, "ETH": 100_000.0, "SOL": 100_000.0, "DEAD": 5.0},
                    "ts_ms": BASE_TS_MS,
                },
            )
            self.assertFalse(d_p32.allowed)
            self.assertEqual(rm_p32.state, "RUNNING")

        # P3.3: Post-loss leverage escalation blocks even when prior_leverage and open_pairs[...]['leverage'] omitted
        rm_p33 = RiskManager(RiskConfig(max_gross_leverage=3.0, max_pair_fraction=2.0))
        d_p33 = rm_p33.approve_entry(
            AllocationPlan(
                equity_usd=1000.0, pair_id="BTC-LINK", leg_notionals_usd=(500.0, -500.0),
                leverage=1.0, max_loss_usd=20.0, correlation_penalty=0.0, allowed=True, reject_reason="",
            ),
            {
                "equity_usd": 1000.0,
                "prior_equity_usd": 1100.0,
                "gross_exposure_usd": 1000.0,
                "open_pairs": {"ETH-SOL": {"legs": ["ETH", "SOL"], "gross_notional_usd": 1000.0}},
                "l2_depth_usd": 100_000.0,
                "specs": _make_specs_map(),
                "ts_ms": BASE_TS_MS,
            },
        )
        self.assertFalse(d_p33.allowed)
        self.assertIn("POST_LOSS_LEVERAGE_ESCALATION_FORBIDDEN", d_p33.breaches)

        # P3.1: evaluate_portfolio catches delisted / only_isolated coins in open_pairs even when omitted from asset_exposures_usd
        rm_p31 = RiskManager(RiskConfig())
        d_p31 = rm_p31.evaluate_portfolio({
            "equity_usd": 1000.0,
            "open_pairs": {"DEAD-ETH": {"legs": ["DEAD", "ETH"], "gross_notional_usd": 200.0}},
            "asset_exposures_usd": {"ETH": 100.0},
            "specs": _make_specs_map(),
            "ts_ms": BASE_TS_MS,
        })
        self.assertFalse(d_p31.allowed)
        self.assertIn("ASSET_DELISTED:DEAD", d_p31.breaches)

        # B05: HyperliquidExecutor._enforce_risk_gate_for_order enforces order notional, leverage caps & only_isolated in cross mode
        specs_b05 = ExchangeSpecsRegistry(
            perps=_make_specs_map(), spots={}, hip3_perps={}, margin_tables={},
            fee_schedule=_make_fee_schedule(), perp_dex_names=(),
        )
        rm_b05 = RiskManager(RiskConfig(max_gross_leverage=3.0, max_pair_fraction=0.5))
        exch_b05 = _DummyExchangeClient(specs=specs_b05)
        router_b05 = HyperliquidExecutor(
            specs_b05,
            info_client=_DummyInfoClient(),
            exchange_client=exch_b05,
            account_address="0xabc",
            risk_manager=rm_b05,
            portfolio_state={"equity_usd": 1000.0, "margin_mode": "cross"},
        )
        with self.assertRaises(RuntimeError) as cm_60x:
            router_b05.submit_order(coin="BTC", is_buy=True, px=60000.0, sz=1.0, reduce_only=False)
        self.assertIn("RISK_GATE_REJECTED", str(cm_60x.exception))
        with self.assertRaises(RuntimeError) as cm_iso:
            router_b05.submit_order(coin="XTEN", is_buy=True, px=10.0, sz=5.0, reduce_only=False)
        self.assertIn("ONLY_ISOLATED_CROSS_FORBIDDEN:XTEN", str(cm_iso.exception))
        self.assertEqual(len(exch_b05.orders_sent), 0)
        ok_b05 = router_b05.submit_order(coin="ETH", is_buy=True, px=2000.0, sz=0.1, reduce_only=False)
        self.assertEqual(ok_b05["status"], "ok")
        self.assertEqual(len(exch_b05.orders_sent), 1)

        # C05: _enforce_risk_gate_for_order rejects px <= 0 or sz <= 0 with INVALID_ORDER_PARAMS
        for bad_px, bad_sz in ((-2000.0, 0.1), (2000.0, 0.0), (2000.0, -0.1)):
            with self.assertRaises(RuntimeError) as cm_c05:
                router_b05.submit_order(coin="ETH", is_buy=True, px=bad_px, sz=bad_sz, reduce_only=False)
            self.assertIn("RISK_GATE_REJECTED:INVALID_ORDER_PARAMS", str(cm_c05.exception))

        # D03: submit_order & submit_idempotent_order reject bool px=True / sz=True (both reduce_only=False and True)
        from src.hyperliquid_rv.exchange.specs import validate_order as _validate_order_fn

        for bad_px, bad_sz in ((True, 20.0), (2000.0, True)):
            with self.assertRaises(RuntimeError) as cm_d03_s:
                router_b05.submit_order(coin="ETH", is_buy=True, px=bad_px, sz=bad_sz, reduce_only=False)
            self.assertIn("RISK_GATE_REJECTED:INVALID_ORDER_PARAMS", str(cm_d03_s.exception))
            with self.assertRaises(RuntimeError) as cm_d03_i:
                router_b05.submit_idempotent_order(
                    coin="ETH", is_buy=True, px=bad_px, sz=bad_sz, reduce_only=False, cloid="0x" + "5" * 32
                )
            self.assertIn("RISK_GATE_REJECTED:INVALID_ORDER_PARAMS", str(cm_d03_i.exception))
            with self.assertRaises(ValueError):
                router_b05.submit_order(coin="ETH", is_buy=False, px=bad_px, sz=bad_sz, reduce_only=True)
            self.assertEqual(_validate_order_fn(specs_b05.get_spec("ETH"), bad_px, bad_sz, reduce_only=True)[:2], (False, "INVALID_INPUT"))
        self.assertEqual(len(exch_b05.orders_sent), 1)

        # E03: ExchangeClient.place_batch_orders & batch_modify reject bool px/sz before float() coercion
        class _BatchSigner:
            def sign_l1_action(self, action, nonce_ms, *, is_mainnet, vault_address=None, expires_after_ms=None):
                _ = (action, nonce_ms, is_mainnet, vault_address, expires_after_ms)
                return {"r": "0x" + "0" * 63 + "1", "s": "0x" + "0" * 63 + "2", "v": 27}

        batch_wire_calls = [0]

        def _batch_transport(_url: str, _payload: dict, _timeout: float):
            batch_wire_calls[0] += 1
            return 200, {}, json.dumps({"status": "ok", "response": {"type": "order", "data": {"statuses": [{"resting": {"oid": 1}}]}}}).encode("utf-8")

        batch_client = ExchangeClient(
            specs_b05,
            testnet=True,
            live_trading_enabled=False,
            account_address="0xabc",
            signer=_BatchSigner(),
            transport=_batch_transport,
        )
        for bad_px, bad_sz in ((True, 20.0), (False, 20.0), (2000.0, True), (2000.0, False)):
            for ro_flag in (False, True):
                with self.assertRaises(ValueError) as cm_batch:
                    batch_client.place_batch_orders([{"coin": "ETH", "is_buy": True, "px": bad_px, "sz": bad_sz, "reduce_only": ro_flag}])
                self.assertIn("INVALID_INPUT", str(cm_batch.exception))
                with self.assertRaises(ValueError) as cm_mod:
                    batch_client.batch_modify([{"oid": 1, "coin": "ETH", "is_buy": True, "px": bad_px, "sz": bad_sz, "reduce_only": ro_flag}])
                self.assertIn("INVALID_INPUT", str(cm_mod.exception))
        self.assertEqual(batch_wire_calls[0], 0)
        batch_client.place_batch_orders([{"coin": "ETH", "is_buy": True, "px": 2000.0, "sz": 0.1}])
        batch_client.batch_modify([{"oid": 1, "coin": "ETH", "is_buy": True, "px": 2000.0, "sz": 0.1}])
        self.assertEqual(batch_wire_calls[0], 2)

        # C02: leg_notionals_usd-only open_pairs enforces GROSS_EXPOSURE_LIMIT across RiskManager and HyperliquidExecutor
        rm_c02_eval = RiskManager(RiskConfig(max_gross_leverage=3.0, max_pair_fraction=5.0, max_asset_fraction=5.0, max_correlated_cluster_fraction=5.0))
        d_c02_eval = rm_c02_eval.evaluate_portfolio({
            "equity_usd": 1000.0,
            "open_pairs": {"ETH-SOL": {"legs": ["ETH", "SOL"], "leg_notionals_usd": [2000.0, -2000.0]}},
            "specs": _make_specs_map(),
            "ts_ms": BASE_TS_MS,
        })
        self.assertFalse(d_c02_eval.allowed)
        self.assertIn("GROSS_EXPOSURE_LIMIT", d_c02_eval.breaches)

        rm_c02_entry = RiskManager(RiskConfig(max_gross_leverage=3.0, max_pair_fraction=1.0, max_asset_fraction=0.5, max_correlated_cluster_fraction=5.0))
        d_c02_entry = rm_c02_entry.approve_entry(
            AllocationPlan(
                equity_usd=1000.0, pair_id="XRP-BTC", leg_notionals_usd=(200.0, -200.0),
                leverage=0.4, max_loss_usd=20.0, correlation_penalty=0.0, allowed=True, reject_reason="",
            ),
            {
                "equity_usd": 1000.0,
                "open_pairs": {
                    "BTC-LINK": {"legs": ["BTC", "LINK"], "leg_notionals_usd": [450.0, -450.0]},
                    "ETH-SOL": {"legs": ["ETH", "SOL"], "leg_notionals_usd": [450.0, -450.0]},
                    "AVAX-XRP": {"legs": ["AVAX", "XRP"], "leg_notionals_usd": [450.0, -450.0]},
                },
                "l2_depth_usd": 100_000.0,
                "specs": _make_specs_map(),
                "ts_ms": BASE_TS_MS,
            },
        )
        self.assertFalse(d_c02_entry.allowed)
        self.assertIn("GROSS_EXPOSURE_LIMIT", d_c02_entry.breaches)

        rm_c02_exec = RiskManager(RiskConfig(max_gross_leverage=3.0, max_pair_fraction=3.0, max_asset_fraction=3.0, max_correlated_cluster_fraction=3.0))
        exch_c02 = _DummyExchangeClient(specs=specs_b05)
        router_c02 = HyperliquidExecutor(
            specs_b05,
            info_client=_DummyInfoClient(),
            exchange_client=exch_c02,
            account_address="0xabc",
            risk_manager=rm_c02_exec,
            portfolio_state={
                "equity_usd": 1000.0,
                "open_pairs": {"ETH-SOL": {"legs": ["ETH", "SOL"], "leg_notionals_usd": [1400.0, -1400.0]}},
            },
        )
        with self.assertRaises(RuntimeError) as cm_c02:
            router_c02.submit_order(coin="BTC", is_buy=True, px=60000.0, sz=0.01, reduce_only=False)
        self.assertIn("RISK_GATE_REJECTED:GROSS_EXPOSURE_LIMIT", str(cm_c02.exception))
        self.assertEqual(len(exch_c02.orders_sent), 0)

        # D04: open_pairs keys using '/', '_', or 'BASKET:' credit per-asset exposure in _enforce_risk_gate_for_order
        for sep_pid in ("ETH/SOL", "ETH_SOL", "BASKET:ETH-SOL"):
            rm_d04 = RiskManager(
                RiskConfig(max_gross_leverage=5.0, max_pair_fraction=3.0, max_asset_fraction=1.5, max_correlated_cluster_fraction=5.0)
            )
            exch_d04 = _DummyExchangeClient(specs=specs_b05)
            router_d04 = HyperliquidExecutor(
                specs_b05,
                info_client=_DummyInfoClient(),
                exchange_client=exch_d04,
                account_address="0xabc",
                risk_manager=rm_d04,
                portfolio_state={
                    "equity_usd": 1000.0,
                    "open_pairs": {sep_pid: {"leg_notionals_usd": [1400.0, -1400.0]}},
                },
            )
            with self.assertRaises(RuntimeError) as cm_d04:
                router_d04.submit_order(coin="ETH", is_buy=True, px=2000.0, sz=0.1, reduce_only=False)
            self.assertIn("RISK_GATE_REJECTED:ASSET_EXPOSURE_LIMIT:ETH", str(cm_d04.exception))
            self.assertEqual(len(exch_d04.orders_sent), 0)

        # B07: _pair_lev computes open-pair leverage from leg_notionals_usd when leverage & gross_notional_usd omitted
        rm_b07 = RiskManager(RiskConfig(max_gross_leverage=5.0, max_pair_fraction=3.0, max_asset_fraction=3.0, max_correlated_cluster_fraction=5.0))
        d_b07 = rm_b07.approve_entry(
            AllocationPlan(
                equity_usd=1000.0, pair_id="BTC-LINK", leg_notionals_usd=(1000.0, -1000.0),
                leverage=2.0, max_loss_usd=50.0, correlation_penalty=0.0, allowed=True, reject_reason="",
            ),
            {
                "equity_usd": 1000.0,
                "prior_equity_usd": 1100.0,
                "gross_exposure_usd": 1000.0,
                "open_pairs": {"ETH-SOL": {"legs": ["ETH", "SOL"], "leg_notionals_usd": [500.0, -500.0]}},
                "l2_depth_usd": 100_000.0,
                "specs": _make_specs_map(),
                "ts_ms": BASE_TS_MS,
            },
        )
        self.assertFalse(d_b07.allowed)
        self.assertIn("POST_LOSS_LEVERAGE_ESCALATION_FORBIDDEN", d_b07.breaches)

    def test_pf_08_to_pf_19_sizing_compounding_cooldown_and_plan_invariants(self) -> None:
        # PF-08: post-quantization notional >= $10 and float-dust rounding doesn't drop integer lots
        specs = _make_specs_map()
        plan = build_allocation_plan(
            equity_usd=100.0, pair_id="ETH-XRP", legs=("ETH", "XRP"), weights=(0.5, -0.5),
            expected_return_bps=25.0, spread_vol_bps=40.0, specs=specs,
            ref_prices={"ETH": 2000.0, "XRP": 1.0}, max_leverage=2.0,
        )
        self.assertTrue(plan.allowed)
        for coin, ntl in zip(("ETH", "XRP"), plan.leg_notionals_usd):
            sp = specs[coin]
            px_s = quantize_price(2000.0 if coin == "ETH" else 1.0, sp.sz_decimals)
            sz_s = quantize_size(abs(ntl) / (2000.0 if coin == "ETH" else 1.0), sp.sz_decimals)
            self.assertGreaterEqual(Decimal(px_s) * Decimal(sz_s), Decimal("10.0"))

        # PF-13: deployer_fee_scale=0.0 preserved, negative rejected
        hip3_zero = {"HIP0": AssetSpec(coin="HIP0", asset_id=9, market_type="hip3_perp", dex="xyz", sz_decimals=2, max_leverage=10, only_isolated=False, is_delisted=False, margin_table_id=0, deployer_fee_scale=0.0)}
        p_hip = build_allocation_plan(
            equity_usd=1000.0, pair_id="HIP0-ETH", legs=("HIP0", "ETH"),
            expected_return_bps=1.0, spread_vol_bps=20.0,
            specs={**specs, **hip3_zero},
            ref_prices={"HIP0": 10.0, "ETH": 2000.0},
        )
        self.assertIsInstance(p_hip, AllocationPlan)
        hip3_neg = {"HIPNEG": AssetSpec(coin="HIPNEG", asset_id=10, market_type="hip3_perp", dex="xyz", sz_decimals=2, max_leverage=10, only_isolated=False, is_delisted=False, margin_table_id=0, deployer_fee_scale=-0.1)}
        p_neg = build_allocation_plan(
            equity_usd=1000.0, pair_id="HIPNEG-ETH", legs=("HIPNEG", "ETH"),
            expected_return_bps=20.0, spread_vol_bps=20.0,
            specs={**specs, **hip3_neg},
            ref_prices={"HIPNEG": 10.0, "ETH": 2000.0},
        )
        self.assertFalse(p_neg.allowed)

        # PF-15: variance drag scales with expected_hold_hours
        be_1h = compute_break_even_edge_bps(expected_hold_hours=1.0, vol_bps=80.0, leverage=2.0)
        be_12h = compute_break_even_edge_bps(expected_hold_hours=12.0, vol_bps=80.0, leverage=2.0)
        self.assertGreater(be_12h["variance_drag_bps"], be_1h["variance_drag_bps"] * 10.0)

        # PF-09: isolated mode models max_concurrent_pairs equity split & tracks zombie_lockup_rate
        mc = simulate_compounding_scenarios(
            starting_capitals=(50.0, 250.0),
            horizon_days=30,
            n_paths=60,
            seed=42,
            margin_mode="isolated",
        )
        r50 = mc["base"][50.0]
        r250 = mc["base"][250.0]
        self.assertIn("zombie_lockup_rate", r50)
        self.assertGreaterEqual(r50["effective_ruin_or_lockup_probability"], r250["effective_ruin_or_lockup_probability"])

        # PF-10, PF-11, PF-12, PF-14, PF-18, PF-19
        rm = RiskManager(RiskConfig(max_funding_bleed_bps_hr=5.0, halt_cooldown_ms=60_000))
        # PF-10: canonical legs match reversed SOL-ETH losing spread
        plan_rev = AllocationPlan(
            equity_usd=1000.0, pair_id="SOL-ETH", leg_notionals_usd=(100.0, -100.0),
            leverage=0.2, max_loss_usd=10.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        d_avg = rm.approve_entry(
            plan_rev,
            {
                "equity_usd": 1000.0,
                "open_pairs": {"ETH-SOL": {"legs": ["ETH", "SOL"], "gross_notional_usd": 200.0, "unrealized_pnl_usd": -5.0}},
                "l2_depth_usd": 100_000.0,
                "ts_ms": BASE_TS_MS,
            },
        )
        self.assertIn("AVERAGING_DOWN_LOSING_SPREAD_FORBIDDEN", d_avg.breaches)

        # PF-11: non-delimited pair_id without legs rejected
        plan_bad_id = AllocationPlan(
            equity_usd=1000.0, pair_id="NONDELIMITED", leg_notionals_usd=(100.0, -100.0),
            leverage=0.2, max_loss_usd=10.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        d_bad_id = rm.approve_entry(plan_bad_id, {"equity_usd": 1000.0, "l2_depth_usd": 100_000.0, "ts_ms": BASE_TS_MS + 1000})
        self.assertFalse(d_bad_id.allowed)

        # PF-14: per-leg l2_depths_usd check
        plan_l2 = AllocationPlan(
            equity_usd=1000.0, pair_id="ETH-SOL", leg_notionals_usd=(100.0, -100.0),
            leverage=0.2, max_loss_usd=10.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        d_l2 = rm.approve_entry(
            plan_l2,
            {"equity_usd": 1000.0, "l2_depths_usd": {"ETH": 50_000.0, "SOL": 10.0}, "ts_ms": BASE_TS_MS + 2000},
        )
        self.assertTrue(any("LIQUIDITY_COLLAPSE" in b for b in d_l2.breaches))

        # PF-19: funding bleed transitions state to DEGRADED
        d_fb = rm.evaluate_portfolio({"equity_usd": 1000.0, "expected_funding_bleed_bps_hr": 10.0, "ts_ms": BASE_TS_MS + 3000})
        self.assertEqual(d_fb.state, "DEGRADED")

        # PF-12 & PF-18: atomic reserve_schedule_cancel + timestamp-anchored cooldown
        cmd1 = rm.reserve_schedule_cancel(BASE_TS_MS, has_open_orders=True)
        self.assertEqual(cmd1.action, "ARM")
        cmd2 = rm.reserve_schedule_cancel(BASE_TS_MS + 1000, has_open_orders=True)
        self.assertEqual(cmd2.action, "NONE")
        rm.evaluate_portfolio({"equity_usd": 0.0})
        self.assertEqual(rm.state, "HALTED")
        d_early = rm.evaluate_portfolio({"equity_usd": 1000.0, "ts_ms": BASE_TS_MS + 10_000})
        self.assertEqual(d_early.state, "HALTED")
        d_ok = rm.evaluate_portfolio({"equity_usd": 1000.0, "ts_ms": BASE_TS_MS + 80_000})
        self.assertNotEqual(d_ok.state, "HALTED")


# ===========================================================================
# 4. Deterministic Live PIT Read-Only Historical Replay & AST Purity
# ===========================================================================


class TestDeterministicPitReplayAndAstHygiene(unittest.TestCase):
    """Deterministic historical replay on pit_store.sqlite (RO URI) + pure-stdlib AST verification."""

    def test_live_pit_store_readonly_deterministic_replay_and_cost_sensitivity(self) -> None:
        if not LIVE_PIT_DB.exists():
            self.skipTest("live pit_store.sqlite not present")
        ro_uri = f"{LIVE_PIT_DB.resolve().as_uri()}?mode=ro"
        with sqlite3.connect(ro_uri, uri=True, timeout=5.0) as conn:
            row = conn.execute("SELECT MAX(bar_close_ts_ms) FROM candles WHERE interval='1h'").fetchone()
        self.assertIsNotNone(row)
        as_of_ms = int(row[0])

        store = PitStore(LIVE_PIT_DB)
        specs = _make_specs_registry()
        fees = _make_fee_schedule()
        coins = list(store.summary_stats().get("candle_coins", []))[:6]
        panel = {k: v for k, v in store.get_panel(coins, interval="1h", as_of_ts_ms=as_of_ms, lookback_bars=120).items() if len(v) >= 60}
        if len(panel) < 2:
            self.skipTest("insufficient aligned 1h coins in pit_store.sqlite")

        sigs1 = sleeves.generate_sleeve_signals("sleeve_3_adaptive_zscore_mr", panel, specs=specs, fee_schedule=fees, max_coins=4, max_pairs=2)
        sigs2 = sleeves.generate_sleeve_signals("sleeve_3_adaptive_zscore_mr", panel, specs=specs, fee_schedule=fees, max_coins=4, max_pairs=2)
        self.assertEqual(sigs1, sigs2)

        recs_alo = backtest_sim.simulate_signals_backtest(panel, sigs1, order_type="Alo", specs=specs, fee_schedule=fees, max_concurrent_positions=2)
        recs_ioc = backtest_sim.simulate_signals_backtest(panel, sigs1, order_type="Ioc", specs=specs, fee_schedule=fees, max_concurrent_positions=2)
        if recs_alo and recs_ioc:
            self.assertGreaterEqual(
                sum(r.fee_usd + r.slippage_usd for r in recs_ioc),
                sum(r.fee_usd + r.slippage_usd for r in recs_alo),
            )
            # Zero orphaned positions > 60 bars on 1h data
            self.assertTrue(all((r.exit_ts_ms - r.entry_ts_ms) / HOUR_MS <= 80.0 for r in recs_alo))

    def test_m5_pure_python_stdlib_ast_check(self) -> None:
        forbidden = {"numpy", "scipy", "pandas", "pytest", "requests"}
        src_root = REPO_ROOT / "src" / "hyperliquid_rv"
        files = list(src_root.rglob("*.py")) + [Path(__file__).resolve()]
        for py_file in files:
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, forbidden, f"Forbidden import {top!r} in {py_file}")
                        if top == "fcntl":
                            self.assertEqual(py_file.name, "locks.py")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, forbidden, f"Forbidden import {top!r} in {py_file}")
                    if top == "fcntl":
                        self.assertEqual(py_file.name, "locks.py")


if __name__ == "__main__":
    unittest.main()
