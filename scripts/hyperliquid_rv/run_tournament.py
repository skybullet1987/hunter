"""CLI entrypoint for zero-leakage Hyperliquid RV strategy tournament (F-08)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.config import load_config  # noqa: E402
from src.hyperliquid_rv.data.pit_store import PitBar, PitStore  # noqa: E402
from src.hyperliquid_rv.exchange.specs import ExchangeSpecsRegistry, FeeSchedule  # noqa: E402
from src.hyperliquid_rv.research.tournament import run_tournament  # noqa: E402
from src.hyperliquid_rv.research.validation import (  # noqa: E402
    default_pre_holdout_criteria,
    lock_pre_holdout_criteria,
)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run zero-leakage point-in-time Hyperliquid RV strategy tournament."
    )
    parser.add_argument("--pit-db", type=str, default="", help="Explicit path to pit_store.sqlite")
    parser.add_argument("--data-dir", type=str, default="", help="Directory containing pit_store.sqlite")
    parser.add_argument("--output-dir", type=str, default="", help="Directory to write tournament_results.json")
    parser.add_argument("--output-json", type=str, default="", help="Exact path for JSON results")
    parser.add_argument("--output-report", type=str, default="", help="Exact path for Markdown report")
    parser.add_argument(
        "--interval",
        choices=("15m", "1h", "4h", "1d"),
        default="1h",
        help="Candle interval for tournament evaluation",
    )
    parser.add_argument(
        "--lookback-bars",
        type=int,
        default=0,
        help="Optional trailing bar limit (0 = full aligned history)",
    )
    parser.add_argument("--as-of-ts-ms", type=int, default=None, help="Causal cutoff timestamp (ms)")
    parser.add_argument("--max-coins", type=int, default=8, help="Max liquid coins evaluated per sleeve")
    parser.add_argument("--max-pairs", type=int, default=3, help="Max top pairs evaluated per sleeve")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic RNG seed")
    parser.add_argument("--dry-run", action="store_true", help="Inspect resolved source and criteria hash without simulating")
    return parser.parse_args(argv)


def _load_e2e_fixture_inputs() -> tuple[dict[str, list[PitBar]], ExchangeSpecsRegistry, FeeSchedule]:
    fixtures_dir = REPO_ROOT / "tests" / "hyperliquid_rv" / "e2e" / "fixtures"
    regimes = json.loads((fixtures_dir / "hl_market_regimes.json").read_text(encoding="utf-8"))
    meta_fx = json.loads((fixtures_dir / "hl_meta_universe.json").read_text(encoding="utf-8"))
    fees_fx = json.loads((fixtures_dir / "hl_user_fees.json").read_text(encoding="utf-8"))

    specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=meta_fx[0], user_fees=fees_fx)
    fees = FeeSchedule.from_user_fees(fees_fx)
    books = regimes.get("l2_books", {}).get("normal", {})
    panel: dict[str, list[PitBar]] = {}
    for coin in ("BTC", "ETH", "SOL", "XRP"):
        candles = regimes["candles"][coin]
        fundings = regimes["funding_history"][coin]
        book = books.get(coin) or books.get("ETH")
        bids = book["levels"][0]
        asks = book["levels"][1]
        bid_depth = sum(float(x["px"]) * float(x["sz"]) for x in bids[:5])
        ask_depth = sum(float(x["px"]) * float(x["sz"]) for x in asks[:5])
        ref_bid = float(bids[0]["px"])
        ref_ask = float(asks[0]["px"])
        half_rel = max(0.0001, (ref_ask - ref_bid) / max(1e-9, ref_bid + ref_ask))

        bars: list[PitBar] = []
        for c, f in zip(candles, fundings):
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


def _resolve_db_path(args: argparse.Namespace) -> tuple[Optional[Path], bool]:
    if args.pit_db:
        return (Path(args.pit_db), True)
    if args.data_dir:
        return (Path(args.data_dir) / "pit_store.sqlite", True)
    cfg = load_config()
    return (cfg.data_dir_path / "pit_store.sqlite", False)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    db_path, explicit_db = _resolve_db_path(args)
    crit = default_pre_holdout_criteria()
    crit_hash = lock_pre_holdout_criteria(crit)

    use_db = db_path is not None and db_path.is_file()
    if explicit_db and not use_db:
        raise FileNotFoundError(f"Requested PitStore database not found: {db_path}")

    if args.dry_run:
        summary: dict[str, Any] = {
            "dry_run": True,
            "source_mode": "pit_store" if use_db else "e2e_fixture_fallback",
            "pit_db": str(db_path) if db_path is not None else "",
            "interval": args.interval,
            "lookback_bars": args.lookback_bars,
            "as_of_ts_ms": args.as_of_ts_ms,
            "max_coins": args.max_coins,
            "max_pairs": args.max_pairs,
            "seed": args.seed,
            "pre_holdout_criteria_hash": crit_hash,
            "output_json": args.output_json,
            "output_dir": args.output_dir,
            "output_report": args.output_report,
        }
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0

    lb = int(args.lookback_bars) if int(args.lookback_bars) > 0 else None
    out_dir = Path(args.output_dir) if args.output_dir else None
    out_json = Path(args.output_json) if args.output_json else None
    out_report = Path(args.output_report) if args.output_report else None

    if use_db and db_path is not None:
        store = PitStore(db_path)
        report = run_tournament(
            store,
            interval=args.interval,
            as_of_ts_ms=args.as_of_ts_ms,
            lookback_bars=lb,
            max_coins=args.max_coins,
            max_pairs=args.max_pairs,
            seed=args.seed,
            output_dir=out_dir,
            output_json=out_json,
            output_report=out_report,
        )
    else:
        panel, specs, fees = _load_e2e_fixture_inputs()
        report = run_tournament(
            panel=panel,
            specs=specs,
            fee_schedule=fees,
            interval=args.interval,
            as_of_ts_ms=args.as_of_ts_ms,
            lookback_bars=lb,
            max_coins=args.max_coins,
            max_pairs=args.max_pairs,
            seed=args.seed,
            output_dir=out_dir,
            output_json=out_json,
            output_report=out_report,
        )

    print(
        json.dumps(
            {
                "pre_holdout_criteria_hash": report.pre_holdout_criteria_hash,
                "holdout_passed": report.holdout_passed,
                "retained_sleeves": list(report.retained_sleeves),
                "spa_pvalue": report.spa_pvalue,
                "pbo": report.pbo,
                "n_sleeves_evaluated": len(report.sleeve_metrics),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
