#!/usr/bin/env python3
"""
CLI Dry-Run & Verification Harness for the Directional Alpha Shadow Research Engine
===================================================================================
Executes a multi-cycle read-only forward shadow run against live Polymarket L2 books
(or offline deterministic mode with `--offline`), journaling all observations, orders,
queue states, fills, and mark-to-executable-bid valuations to `data/directional_alpha/shadow_research.sqlite3`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from directional_alpha.execution_microstructure import resolve_fee_schedule
from directional_alpha.shadow_runner import (
    DEFAULT_SHADOW_DB_PATH,
    ForwardShadowRunner,
    ShadowConfig,
)


def build_offline_synthetic_watchlist_and_books() -> tuple[List[Dict[str, Any]], List[Dict[str, Dict[str, Any]]]]:
    """Deterministic 3-cycle offline scenario exercising Taker sweep, Maker queue fill, MTB, and pre-exit."""
    watchlist = [
        {
            "market_id": "990001",
            "condition_id": "0x" + "11" * 32,
            "event_id": "EV_POL_1",
            "slug": "offline-election-test",
            "question": "Will Candidate X win?",
            "category": "politics",
            "yes_token_id": "1" * 76,
            "no_token_id": "2" * 76,
            "fee_schedule": resolve_fee_schedule({"feesEnabled": True, "feeType": "politics_fees", "feeSchedule": {"rate": 0.04, "exponent": 1, "takerOnly": True, "rebateRate": 0.25}}),
            "tick_size": 0.01,
            "liquidity_usd": 45000.0,
            "uma_resolution_status": "open",
            "closed": False,
        },
        {
            "market_id": "990002",
            "condition_id": "0x" + "22" * 32,
            "event_id": "EV_GEO_2",
            "slug": "offline-geopolitics-longshot",
            "question": "Will Treaty Y be signed this week?",
            "category": "geopolitics",
            "yes_token_id": "3" * 76,
            "no_token_id": "4" * 76,
            "fee_schedule": resolve_fee_schedule({"feesEnabled": False}),
            "tick_size": 0.001,
            "liquidity_usd": 60000.0,
            "uma_resolution_status": "open",
            "closed": False,
        },
    ]
    cycle_books = [
        {
            "990001": {
                "bids": [{"price": 0.48, "size": 300.0}, {"price": 0.47, "size": 500.0}],
                "asks": [{"price": 0.50, "size": 60.0}, {"price": 0.51, "size": 80.0}],
                "tick_size": 0.01,
            },
            "990002": {
                "bids": [{"price": 0.075, "size": 400.0}, {"price": 0.070, "size": 600.0}],
                "asks": [{"price": 0.085, "size": 400.0}, {"price": 0.090, "size": 600.0}],
                "tick_size": 0.001,
            },
        },
        {
            # Cycle 1: 990001 asks cross down onto resting 0.49 Maker bid -> fills Maker!
            "990001": {
                "bids": [{"price": 0.47, "size": 250.0}],
                "asks": [{"price": 0.49, "size": 120.0}, {"price": 0.50, "size": 200.0}],
                "tick_size": 0.01,
            },
            "990002": {
                "bids": [{"price": 0.070, "size": 450.0}],
                "asks": [{"price": 0.080, "size": 400.0}],
                "tick_size": 0.001,
            },
        },
        {
            # Cycle 2: 990001 rebounds to 0.54/0.55 -> triggers pre-resolution target exit!
            "990001": {
                "bids": [{"price": 0.54, "size": 400.0}, {"price": 0.53, "size": 400.0}],
                "asks": [{"price": 0.55, "size": 300.0}],
                "tick_size": 0.01,
            },
            "990002": {
                "bids": [{"price": 0.065, "size": 500.0}],
                "asks": [{"price": 0.075, "size": 500.0}],
                "tick_size": 0.001,
            },
        },
    ]
    return watchlist, cycle_books


async def run_check(args: argparse.Namespace) -> Dict[str, Any]:
    db_path = Path(args.db_path)
    cfg = ShadowConfig(
        db_path=db_path,
        starting_virtual_bankroll_usd=float(args.bankroll),
        max_tracked_markets=int(args.max_markets),
    )
    runner = ForwardShadowRunner(config=cfg)
    try:
        if args.offline:
            wl, c_books = build_offline_synthetic_watchlist_and_books()
            cycles = []
            for idx, bmap in enumerate(c_books):
                cycles.append(runner.step_cycle(idx, wl, bmap, http_rtt_ms=50.0, now_epoch=1794500000.0 + idx * 60.0))
            report = runner.generate_run_report(cycles)
        else:
            report = await runner.run_live_cycles(
                num_cycles=int(args.cycles),
                cycle_interval_sec=float(args.interval_sec),
                max_markets=int(args.max_markets),
            )
    finally:
        runner.close()

    # Verify SQLite integrity & table counts independently
    conn = sqlite3.connect(str(db_path))
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        table_counts = {}
        for tbl in (
            "shadow_runs",
            "shadow_book_observations",
            "shadow_orders",
            "shadow_fills",
            "shadow_positions",
            "shadow_cycle_metrics",
        ):
            table_counts[tbl] = int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
    finally:
        conn.close()

    report["sqlite_integrity_check"] = integrity
    report["sqlite_total_table_counts"] = table_counts
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run read-only forward shadow research verification")
    parser.add_argument("--cycles", type=int, default=4, help="Number of live L2 polling cycles")
    parser.add_argument("--interval-sec", type=float, default=1.5, help="Seconds between live cycles")
    parser.add_argument("--max-markets", type=int, default=48, help="Max markets in watchlist (<= 120)")
    parser.add_argument("--bankroll", type=float, default=500.0, help="Virtual shadow bankroll in USD")
    parser.add_argument("--db-path", type=str, default=str(DEFAULT_SHADOW_DB_PATH), help="SQLite shadow journal path")
    parser.add_argument("--offline", action="store_true", help="Run deterministic offline verification")
    args = parser.parse_args()

    report = asyncio.run(run_check(args))
    print(json.dumps(report, indent=2))
    if report.get("sqlite_integrity_check") != "ok":
        return 1
    if not report.get("swapless_ram_budget_ok", False):
        print(f"WARNING: RSS {report.get('peak_rss_mib')} MiB exceeded budget", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
