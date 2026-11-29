"""CLI entrypoint for Hyperliquid read-only market data collection and quality verification."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.config import load_config  # noqa: E402
from src.hyperliquid_rv.data.collector import HyperliquidDataCollector  # noqa: E402


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect read-only Hyperliquid market data into causal PitStore."
    )
    parser.add_argument(
        "--mode",
        choices=("backfill", "snapshot", "ws-capture", "all"),
        default="all",
    )
    parser.add_argument("--top-n", type=int, default=35)
    parser.add_argument("--coins", type=str, default="")
    parser.add_argument("--min-vlm-usd", type=float, default=2_500_000.0)
    parser.add_argument("--intervals", type=str, default="15m,1h,4h,1d")
    parser.add_argument("--funding-days", type=int, default=210)
    parser.add_argument("--ws-seconds", type=float, default=20.0)
    parser.add_argument("--data-dir", type=str, default="")
    parser.add_argument("--network", choices=("mainnet", "testnet"), default="mainnet")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    cfg = load_config()
    data_dir = Path(args.data_dir) if args.data_dir else cfg.data_dir_path
    intervals = [x.strip() for x in args.intervals.split(",") if x.strip()]
    coins_override = [x.strip() for x in args.coins.split(",") if x.strip()] or None

    if args.dry_run:
        if coins_override:
            coins = coins_override
        else:
            collector = HyperliquidDataCollector(
                cfg=cfg,
                network=args.network,
                data_dir=data_dir,
                init_store=False,
            )
            coins, _ = collector.select_universe(
                top_n=args.top_n,
                min_day_ntl_vlm=args.min_vlm_usd,
                exclude_only_isolated=True,
                persist_specs=False,
            )
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "network": args.network,
                    "mode": args.mode,
                    "data_dir": str(data_dir),
                    "intervals": intervals,
                    "funding_days": args.funding_days,
                    "ws_seconds": args.ws_seconds,
                    "universe_count": len(coins),
                    "coins": coins,
                },
                indent=2,
            )
        )
        return 0

    collector = HyperliquidDataCollector(
        cfg=cfg,
        network=args.network,
        data_dir=data_dir,
    )

    manifest = collector.collect(
        mode=args.mode,
        top_n=args.top_n,
        coins_override=coins_override,
        min_vlm_usd=args.min_vlm_usd,
        intervals=intervals,
        funding_days=args.funding_days,
        ws_seconds=args.ws_seconds,
        progress_cb=lambda msg: print(f"[collect_data] {msg}", file=sys.stderr, flush=True),
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
