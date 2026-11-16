#!/usr/bin/env python3
"""
CLI Runner for Universal Polymarket Directional Market Discovery & Scoring
(`scripts/directional_alpha/run_universe_inventory.py`).

Populates:
  - `data/directional_alpha/universe_inventory.json`
  - `data/directional_alpha/universe_summary.json`

Strictly public read-only (`gamma-api.polymarket.com` & `clob.polymarket.com`).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from directional_alpha.universe_discovery import (  # noqa: E402
    discover_full_directional_universe,
    write_atomic_json_file,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Paginate, classify, and score the full Polymarket directional universe."
    )
    parser.add_argument(
        "--inventory-out",
        type=Path,
        default=REPO_ROOT / "data" / "directional_alpha" / "universe_inventory.json",
        help="Output path for full market-level directional universe inventory JSON.",
    )
    parser.add_argument(
        "--summary-out",
        type=Path,
        default=REPO_ROOT / "data" / "directional_alpha" / "universe_summary.json",
        help="Output path for empirical category, fee, spread & segment summary JSON.",
    )
    parser.add_argument(
        "--max-active-pages",
        type=int,
        default=None,
        help="Optional page cap for fast smoke tests (omit for 100%% full-universe pagination).",
    )
    parser.add_argument(
        "--l2-sample-markets",
        type=int,
        default=1800,
        help="Number of stratified multi-category active markets to enrich via live CLOB POST /books.",
    )
    parser.add_argument(
        "--closed-events-pages",
        type=int,
        default=18,
        help="Number of recent closedTime-ordered Gamma /events?closed=true pages (100/page) to ingest.",
    )
    parser.add_argument(
        "--closed-tag-pages",
        type=int,
        default=3,
        help="Number of closedTime-ordered Gamma /events?closed=true pages per category tag to ingest.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    t0 = time.time()
    print(
        f"[universe-map] Starting full Polymarket directional universe discovery "
        f"(max_active_pages={args.max_active_pages}, l2_sample_markets={args.l2_sample_markets})...",
        flush=True,
    )

    inventory_doc, summary_doc = discover_full_directional_universe(
        max_active_keyset_pages=args.max_active_pages,
        include_clob_sampling_overlay=True,
        include_live_l2_enrichment=args.l2_sample_markets > 0,
        max_l2_sample_markets=args.l2_sample_markets,
        closed_events_pages=args.closed_events_pages,
        closed_category_tag_pages=args.closed_tag_pages,
        progress_fn=lambda msg: print(msg, flush=True),
    )

    inv_bytes = write_atomic_json_file(args.inventory_out, inventory_doc, indent=False)
    sum_bytes = write_atomic_json_file(args.summary_out, summary_doc, indent=True)

    ov = summary_doc["universe_overview"]
    print(
        f"[universe-map] COMPLETE in {time.time() - t0:.2f}s | "
        f"total_records={ov['total_records_in_inventory']} | "
        f"active={ov['total_active_unclosed_markets']} | "
        f"resolved_retained={ov['total_resolved_research_markets_retained']} | "
        f"inventory_mb={inv_bytes / (1024 * 1024):.2f} | "
        f"summary_kb={sum_bytes / 1024:.1f}",
        flush=True,
    )
    print(f"[universe-map] Tiers: {ov['counts_by_exclusion_tier']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
