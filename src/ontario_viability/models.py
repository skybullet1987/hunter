"""Shared data models for the Ontario Read-Only Full-Universe Viability Collector."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ArbSignalRecord:
    """Simulated post-fee riskless arbitrage or near-miss diagnostic record."""

    ts_ms: int
    engine: str
    strategy_code: str
    symbol_or_event: str
    leg_summary: str
    currency: str
    clip_notional: float
    gross_edge_bps: float
    fee_bps: float
    net_edge_bps_0ms: float
    net_edge_bps_50ms: float
    net_edge_bps_150ms: float
    net_profit_0ms: float
    net_profit_50ms: float
    net_profit_150ms: float
    executable_depth_notional: float
    venue_latencies_ms: dict[str, float] = field(default_factory=dict)
    l2_snapshot_json: str = "{}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BookRollup5m:
    """Five-minute orderbook spread, top-of-book depth, and fee rollup per instrument."""

    bucket_start_ms: int
    venue: str
    instrument_id: str
    currency: str
    sample_count: int
    avg_spread_bps: float
    min_spread_bps: float
    avg_top_bid_notional: float
    avg_top_ask_notional: float
    maker_fee_bps: float
    taker_fee_bps: float
    last_update_ms: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VenueHealthSnapshot:
    """Point-in-time read-only connectivity, hydration, and telemetry health per venue."""

    ts_ms: int
    venue: str
    mode: str
    discovered_instruments: int
    hydrated_orderbooks: int
    ws_connected: bool
    authenticated: bool
    frames_received: int
    signals_emitted: int
    last_error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


__all__ = [
    "ArbSignalRecord",
    "BookRollup5m",
    "VenueHealthSnapshot",
]
