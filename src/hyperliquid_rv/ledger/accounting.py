"""Double-entry accounting ledger and deterministic SHA-256 journal replay (F-14)."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from src.hyperliquid_rv.ledger.journal import GENESIS_HASH, EventJournal


def _assert_finite(val: float, label: str) -> float:
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{label} must be finite, got {val!r}")
    return f


@dataclass(frozen=True, slots=True)
class LedgerSnapshot:
    """Exact 9-field double-entry ledger snapshot (PROJECT.md § Interface Contracts #4)."""

    ts_ms: int
    cash_usd: float
    unrealized_pnl_usd: float
    realized_pnl_usd: float
    fees_paid_usd: float
    funding_net_usd: float
    equity_usd: float
    open_positions: dict[str, float]
    journal_head_hash: str


class AccountingLedger:
    """Double-entry perpetual/spot ledger with idempotent fill and funding tracking."""

    def __init__(
        self,
        initial_cash_usd: float = 0.0,
        *,
        ts_ms: Optional[int] = None,
    ) -> None:
        self._cash_usd: float = _assert_finite(initial_cash_usd, "initial_cash_usd")
        self._realized_pnl_usd: float = 0.0
        self._fees_paid_usd: float = 0.0
        self._funding_net_usd: float = 0.0
        self._positions: dict[str, float] = {}
        self._avg_entry_px: dict[str, float] = {}
        self._open_order_oids: set[int] = set()
        self._seen_fill_ids: set[str] = set()
        self._seen_funding_ids: set[str] = set()
        self._seen_deposit_ids: set[str] = set()
        self._last_ts_ms: int = int(ts_ms) if ts_ms is not None else int(time.time() * 1000)
        self._journal_head_hash: str = GENESIS_HASH

    @property
    def open_order_oids(self) -> set[int]:
        return set(self._open_order_oids)

    @property
    def cash_usd(self) -> float:
        return self._cash_usd

    @property
    def positions(self) -> dict[str, float]:
        return dict(self._positions)

    def add_open_order(self, oid: int) -> None:
        self._open_order_oids.add(int(oid))

    def remove_open_order(self, oid: int) -> None:
        self._open_order_oids.discard(int(oid))

    def record_deposit(
        self,
        amount_usd: float,
        *,
        deposit_id: Optional[str] = None,
        ts_ms: Optional[int] = None,
    ) -> bool:
        amt = _assert_finite(amount_usd, "amount_usd")
        if deposit_id is not None:
            dep_key = str(deposit_id)
            if dep_key in self._seen_deposit_ids:
                return False
            self._seen_deposit_ids.add(dep_key)
        self._cash_usd += amt
        if ts_ms is not None:
            self._last_ts_ms = int(ts_ms)
        return True

    def record_position_seed(
        self,
        coin: str,
        szi: float,
        entry_px: float = 0.0,
    ) -> None:
        c = str(coin).strip()
        sz_f = _assert_finite(szi, "szi")
        epx = _assert_finite(entry_px, "entry_px")
        if abs(sz_f) <= 1e-12:
            self._positions.pop(c, None)
            self._avg_entry_px.pop(c, None)
        else:
            self._positions[c] = sz_f
            self._avg_entry_px[c] = epx

    def record_fill(
        self,
        fill_id: str,
        coin: str,
        side: str,
        sz: float,
        px: float,
        fee_usd: float = 0.0,
        realized_pnl_usd: Optional[float] = None,
        *,
        ts_ms: Optional[int] = None,
    ) -> bool:
        fid = str(fill_id).strip()
        if not fid:
            raise ValueError("fill_id must be non-empty")
        if fid in self._seen_fill_ids:
            return False

        c = str(coin).strip()
        s_norm = str(side).strip().upper()
        if s_norm in ("B", "BUY", "LONG"):
            sign = 1.0
        elif s_norm in ("A", "S", "SELL", "SHORT"):
            sign = -1.0
        else:
            raise ValueError(f"Unsupported fill side: {side!r}")

        sz_abs = abs(_assert_finite(sz, "sz"))
        px_f = _assert_finite(px, "px")
        if px_f <= 0.0:
            raise ValueError(f"Fill px must be > 0, got {px!r}")
        fee_f = _assert_finite(fee_usd, "fee_usd")

        signed_delta = sign * sz_abs
        prev_sz = self._positions.get(c, 0.0)
        prev_avg = self._avg_entry_px.get(c, 0.0)
        new_sz = prev_sz + signed_delta

        if realized_pnl_usd is None:
            if prev_sz != 0.0 and (prev_sz * signed_delta) < 0.0:
                closed_qty = min(abs(prev_sz), abs(signed_delta))
                eff_realized = closed_qty * (px_f - prev_avg) * (1.0 if prev_sz > 0.0 else -1.0)
            else:
                eff_realized = 0.0
        else:
            eff_realized = _assert_finite(realized_pnl_usd, "realized_pnl_usd")

        if abs(new_sz) <= 1e-12:
            self._positions.pop(c, None)
            self._avg_entry_px.pop(c, None)
        elif abs(prev_sz) <= 1e-12:
            self._positions[c] = new_sz
            self._avg_entry_px[c] = px_f
        elif (prev_sz * signed_delta) > 0.0:
            self._positions[c] = new_sz
            self._avg_entry_px[c] = (
                (abs(prev_sz) * prev_avg) + (abs(signed_delta) * px_f)
            ) / abs(new_sz)
        elif abs(signed_delta) > abs(prev_sz):
            self._positions[c] = new_sz
            self._avg_entry_px[c] = px_f
        else:
            self._positions[c] = new_sz
            self._avg_entry_px[c] = prev_avg

        self._seen_fill_ids.add(fid)
        self._cash_usd += eff_realized - fee_f
        self._fees_paid_usd += fee_f
        self._realized_pnl_usd += eff_realized
        if ts_ms is not None:
            self._last_ts_ms = int(ts_ms)
        return True

    def apply_fill(self, fill: Mapping[str, Any]) -> bool:
        raw_fid = fill.get("fill_id")
        if raw_fid is None or str(raw_fid).strip() == "":
            raw_fid = fill.get("tid")
        if raw_fid is not None and str(raw_fid).strip() != "":
            fill_id = str(raw_fid).strip()
        else:
            fill_id = f"{fill.get('oid', '')}:{fill.get('hash', '')}:{fill.get('time', '')}"
        raw_closed = fill.get("closedPnl")
        if raw_closed is None or str(raw_closed).strip() == "":
            raw_closed = fill.get("realized_pnl_usd")
        realized = float(raw_closed) if (raw_closed is not None and str(raw_closed).strip() != "") else None
        raw_fee = fill.get("fee", fill.get("fee_usd", 0.0))
        fee_val = float(raw_fee) if (raw_fee is not None and str(raw_fee).strip() != "") else 0.0
        raw_ts = fill.get("time", fill.get("ts_ms"))
        ts_val = int(raw_ts) if (raw_ts is not None and str(raw_ts).strip() != "") else None
        return self.record_fill(
            fill_id=fill_id,
            coin=str(fill["coin"]),
            side=str(fill["side"]),
            sz=float(fill["sz"]),
            px=float(fill["px"]),
            fee_usd=fee_val,
            realized_pnl_usd=realized,
            ts_ms=ts_val,
        )

    def record_funding(
        self,
        funding_id: str,
        coin: str,
        usdc_delta: float,
        *,
        ts_ms: Optional[int] = None,
    ) -> bool:
        _ = coin
        fid = str(funding_id).strip()
        if not fid:
            raise ValueError("funding_id must be non-empty")
        if fid in self._seen_funding_ids:
            return False
        delta = _assert_finite(usdc_delta, "usdc_delta")
        self._seen_funding_ids.add(fid)
        self._cash_usd += delta
        self._funding_net_usd += delta
        if ts_ms is not None:
            self._last_ts_ms = int(ts_ms)
        return True

    def snapshot(
        self,
        mark_prices: Optional[Mapping[str, float]] = None,
        ts_ms: Optional[int] = None,
        journal_head_hash: Optional[str] = None,
    ) -> LedgerSnapshot:
        upnl = 0.0
        for coin, sz in self._positions.items():
            if abs(sz) <= 1e-12:
                continue
            avg_px = self._avg_entry_px.get(coin, 0.0)
            if mark_prices is not None and coin in mark_prices:
                m_px = _assert_finite(mark_prices[coin], f"mark_prices[{coin}]")
                upnl += sz * (m_px - avg_px)
        equity = self._cash_usd + upnl
        eff_ts = int(ts_ms) if ts_ms is not None else self._last_ts_ms
        eff_head = str(journal_head_hash) if journal_head_hash is not None else self._journal_head_hash
        return LedgerSnapshot(
            ts_ms=eff_ts,
            cash_usd=self._cash_usd,
            unrealized_pnl_usd=upnl,
            realized_pnl_usd=self._realized_pnl_usd,
            fees_paid_usd=self._fees_paid_usd,
            funding_net_usd=self._funding_net_usd,
            equity_usd=equity,
            open_positions={k: v for k, v in self._positions.items() if abs(v) > 1e-12},
            journal_head_hash=eff_head,
        )

    @classmethod
    def from_exchange_profile_seed(
        cls,
        *,
        cash_usd: float,
        positions: Mapping[str, float] = (),  # type: ignore[assignment]
        open_order_oids: Sequence[int] = (),
        entry_prices: Optional[Mapping[str, float]] = None,
        ts_ms: Optional[int] = None,
    ) -> AccountingLedger:
        ledger = cls(initial_cash_usd=float(cash_usd), ts_ms=ts_ms)
        if isinstance(positions, Mapping):
            for coin, szi in positions.items():
                epx = float(entry_prices.get(coin, 0.0)) if entry_prices else 0.0
                ledger.record_position_seed(str(coin), float(szi), entry_px=epx)
        for oid in open_order_oids:
            ledger.add_open_order(int(oid))
        return ledger

    @classmethod
    def replay_ledger_from_journal(
        cls,
        journal_path: Path | str,
    ) -> AccountingLedger:
        """Verify SHA-256 journal and replay all events into an AccountingLedger instance."""
        journal = EventJournal(journal_path)
        journal.verify_chain(raise_on_error=True)
        events = journal.read_events()

        ledger = cls(initial_cash_usd=0.0, ts_ms=0)
        last_ts = 0
        head_hash = GENESIS_HASH

        for ev in events:
            seq = int(ev["seq"])
            ev_ts = int(ev["ts_ms"])
            ev_type = str(ev["type"]).strip().upper()
            payload = dict(ev.get("payload") or {})
            last_ts = ev_ts
            head_hash = str(ev["entry_hash"])

            if ev_type == "DEPOSIT":
                amt = float(payload.get("amount_usd", payload.get("cash_usd", 0.0)))
                raw_dep = payload.get("deposit_id")
                dep_id = str(raw_dep).strip() if (raw_dep is not None and str(raw_dep).strip() != "") else f"seq-{seq}"
                ledger.record_deposit(amt, deposit_id=f"dep:{dep_id}", ts_ms=ev_ts)
            elif ev_type == "WITHDRAWAL":
                amt = -abs(float(payload.get("amount_usd", 0.0)))
                raw_wd = payload.get("withdrawal_id")
                wd_id = str(raw_wd).strip() if (raw_wd is not None and str(raw_wd).strip() != "") else f"seq-{seq}"
                ledger.record_deposit(amt, deposit_id=f"wd:{wd_id}", ts_ms=ev_ts)
            elif ev_type == "POSITION_SEED":
                ledger.record_position_seed(
                    str(payload["coin"]),
                    float(payload["szi"]),
                    entry_px=float(payload.get("entry_px", 0.0)),
                )
            elif ev_type == "ORDER_SUBMITTED":
                if payload.get("oid") is not None:
                    ledger.add_open_order(int(payload["oid"]))
            elif ev_type in ("ORDER_CANCELED", "ORDER_FILLED"):
                if payload.get("oid") is not None:
                    ledger.remove_open_order(int(payload["oid"]))
            elif ev_type == "FILL":
                raw_fid = payload.get("fill_id")
                if raw_fid is None or str(raw_fid).strip() == "":
                    raw_fid = payload.get("tid")
                fid = str(raw_fid).strip() if (raw_fid is not None and str(raw_fid).strip() != "") else f"seq-{seq}"
                side = str(payload.get("side", "B"))
                sz = float(payload.get("sz", 0.0))
                px = float(payload.get("px", 0.0))
                fee_usd = float(payload.get("fee_usd", payload.get("fee", 0.0)))
                rpnl_raw = payload.get("realized_pnl_usd")
                if rpnl_raw is None or str(rpnl_raw).strip() == "":
                    rpnl_raw = payload.get("closedPnl")
                rpnl = float(rpnl_raw) if (rpnl_raw is not None and str(rpnl_raw).strip() != "") else None
                ledger.record_fill(
                    fill_id=fid,
                    coin=str(payload["coin"]),
                    side=side,
                    sz=sz,
                    px=px,
                    fee_usd=fee_usd,
                    realized_pnl_usd=rpnl,
                    ts_ms=ev_ts,
                )
                if payload.get("oid") is not None:
                    ledger.remove_open_order(int(payload["oid"]))
            elif ev_type == "FUNDING":
                fid = str(payload.get("funding_id") or f"seq-{seq}")
                coin = str(payload.get("coin", ""))
                usdc_delta = float(payload.get("usdc_delta", payload.get("usdc", 0.0)))
                ledger.record_funding(fid, coin, usdc_delta, ts_ms=ev_ts)

        ledger._last_ts_ms = last_ts
        ledger._journal_head_hash = head_hash
        return ledger

    @classmethod
    def replay_from_journal(
        cls,
        journal_path: Path | str,
        *,
        mark_prices: Optional[Mapping[str, float]] = None,
    ) -> LedgerSnapshot:
        ledger = cls.replay_ledger_from_journal(journal_path)
        return ledger.snapshot(
            mark_prices=mark_prices,
            ts_ms=ledger._last_ts_ms,
            journal_head_hash=ledger._journal_head_hash,
        )


DoubleEntryLedger = AccountingLedger


def verify_equity_conservation(snap: LedgerSnapshot, tol: float = 1e-6) -> bool:
    """Verify cash_usd + unrealized_pnl_usd == equity_usd within tolerance."""
    diff = abs((float(snap.cash_usd) + float(snap.unrealized_pnl_usd)) - float(snap.equity_usd))
    if not math.isfinite(diff) or diff > float(tol):
        raise ValueError(
            f"Equity conservation violated: cash ({snap.cash_usd}) + uPnL ({snap.unrealized_pnl_usd}) != equity ({snap.equity_usd})"
        )
    return True


assert_balanced_snapshot = verify_equity_conservation


def replay_journal(
    journal_path: Path | str,
    mark_prices: Optional[Mapping[str, float]] = None,
) -> LedgerSnapshot:
    """Verify and deterministically replay a hash-chained journal into a LedgerSnapshot."""
    return AccountingLedger.replay_from_journal(journal_path, mark_prices=mark_prices)


snapshot_from_journal = replay_journal


def seed_and_replay_sample_journal(
    journal_path: Path | str,
    *,
    journal_module: Optional[Any] = None,
) -> LedgerSnapshot:
    """Create a sample valid hash-chained journal (>= 2 entries), verify it, and replay."""
    j_cls = (
        getattr(journal_module, "EventJournal", EventJournal)
        if journal_module is not None
        else EventJournal
    )
    j = j_cls(journal_path)
    j.append({"type": "DEPOSIT", "amount_usd": 1000.0, "ts_ms": 1700002800000})
    j.append(
        {
            "type": "FUNDING",
            "funding_id": "sample-fund-1",
            "coin": "ETH",
            "usdc_delta": 0.0,
            "ts_ms": 1700006400000,
        }
    )
    return AccountingLedger.replay_from_journal(journal_path)


create_and_replay_journal = seed_and_replay_sample_journal


def snapshot_from_backtest_records(
    records: Sequence[Any],
    *,
    initial_cash_usd: float = 1000.0,
) -> LedgerSnapshot:
    """Aggregate BacktestTradeRecord objects into a balanced LedgerSnapshot."""
    cash = _assert_finite(initial_cash_usd, "initial_cash_usd")
    realized = 0.0
    fees = 0.0
    funding = 0.0
    last_ts = 0
    for rec in records:
        gross = float(getattr(rec, "gross_pnl_usd", 0.0))
        fee = float(getattr(rec, "fee_usd", 0.0))
        fund = float(getattr(rec, "funding_usd", 0.0))
        slip = float(getattr(rec, "slippage_usd", 0.0))
        net = float(getattr(rec, "net_pnl_usd", gross - fee + fund - slip))
        realized += gross - slip
        fees += fee
        funding += fund
        cash += net
        exit_ts = int(getattr(rec, "exit_ts_ms", 0))
        if exit_ts > last_ts:
            last_ts = exit_ts
    return LedgerSnapshot(
        ts_ms=last_ts,
        cash_usd=cash,
        unrealized_pnl_usd=0.0,
        realized_pnl_usd=realized,
        fees_paid_usd=fees,
        funding_net_usd=funding,
        equity_usd=cash,
        open_positions={},
        journal_head_hash=GENESIS_HASH,
    )


ledger_from_trades = snapshot_from_backtest_records

__all__ = [
    "AccountingLedger",
    "DoubleEntryLedger",
    "LedgerSnapshot",
    "assert_balanced_snapshot",
    "create_and_replay_journal",
    "ledger_from_trades",
    "replay_journal",
    "seed_and_replay_sample_journal",
    "snapshot_from_backtest_records",
    "snapshot_from_journal",
    "verify_equity_conservation",
]
