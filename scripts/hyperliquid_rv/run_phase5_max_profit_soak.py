"""Phase 5 Leveraged Multi-Sleeve Forward Shadow + Live Authenticated Testnet Soak Daemon.

Runs:
  1. Validated ``1h`` ``p3_cascade_liquid_basket`` (3 slots, Maker-first ``Alo`` entry +
     ``Alo`` exit with anti-legging ``Ioc`` hedge completion) at configurable half-Kelly
     growth leverage (default ``target_leverage=6.0`` -> ``~180%`` equity/slot on ``90%``
     deployable capital, ``0.0%–0.2%`` MC 90d ruin sweet spot).
  2. Optional uncorrelated Idle-Cash Positive-Funding Carry Overlay (``p3_beta_neutral_funding_carry``,
     strict post-only ``Alo``, 1 dedicated slot at ``50%`` equity, guarded by ``>= 5x`` maxLeverage
     and ``<= 15 bps/hr`` sanity bounds) so idle margin earns positive hourly funding while
     waiting for cascade shocks.

Reads ``HL_TESTNET_ACCOUNT_ADDRESS`` and ``HL_TESTNET_SECRET_KEY`` strictly from process
environment (never writes secrets to disk, never prints secrets). Mainnet ``/exchange``
execution is unconditionally disabled (``live_trading_enabled: false``).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
from typing import Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.config import load_config, resolve_testnet_signing_state, validate_config
from src.hyperliquid_rv.exchange.client import LiveTradingDisabledError
from src.hyperliquid_rv.runtime.phase3_forward_soak import (
    ForwardSoakConfig,
    Phase3ForwardSoakController,
)


def _seconds_until_next_hour(buffer_sec: float = 25.0) -> float:
    now = time.time()
    next_hr = (int(now // 3600) + 1) * 3600
    return max(5.0, (next_hr + float(buffer_sec)) - now)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Phase 5 Leveraged Cascade + Idle-Cash Carry Testnet Soak Daemon")
    p.add_argument("--sleeve-id", default="p3_cascade_liquid_basket")
    p.add_argument("--top-coins", type=int, default=30)
    p.add_argument("--max-slots", type=int, default=3)
    p.add_argument("--target-leverage", type=float, default=6.0)
    p.add_argument("--max-leverage-cap", type=float, default=6.0)
    p.add_argument("--enable-idle-carry", action="store_true", help="Enable 1 dedicated 50%-equity negative-funding carry slot on idle margin.")
    p.add_argument("--carry-slot-frac", type=float, default=0.50)
    p.add_argument("--shadow-equity", type=float, default=600.0, help="Starting virtual compounding equity ($) in pure Mainnet shadow mode.")
    p.add_argument("--account-address", default=None)
    p.add_argument("--execute-testnet", action="store_true", help="Submit live Testnet Alo orders via env credentials.")
    p.add_argument("--shadow-only", action="store_true", help="Run strictly in Mainnet read-only shadow mode.")
    p.add_argument("--once", action="store_true", help="Run a single hourly check cycle and exit.")
    p.add_argument("--loop", action="store_true", help="Run continuously aligned to hourly bar closes.")
    p.add_argument("--max-cycles", type=int, default=0, help="Optional cap on loop cycles (0 = unlimited).")
    p.add_argument("--flatten-all", action="store_true", help="Emergency flatten all open Testnet slots and exit.")
    p.add_argument("--state-dir", default="data/hyperliquid_rv/phase5_max_profit_soak/state")
    p.add_argument("--scorecard-json", default="data/hyperliquid_rv/phase5_max_profit_soak/soak_scorecard.json")
    p.add_argument("--status-markdown", default="docs/hyperliquid_rv/PHASE5_MAX_PROFIT_SOAK_STATUS.md")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    rv_cfg = load_config(REPO_ROOT / "config" / "hyperliquid_rv_config.json", repo_root=REPO_ROOT)
    validate_config(rv_cfg)
    if rv_cfg.live_trading_enabled or not rv_cfg.networks["mainnet"].read_only:
        raise LiveTradingDisabledError("Mainnet execution is strictly disabled")

    exec_tn = bool((args.execute_testnet or args.flatten_all) and not args.shadow_only)
    creds, signer, diag = resolve_testnet_signing_state(
        rv_cfg,
        dotenv_path=REPO_ROOT / ".env",
        account_address_override=args.account_address,
        construct_signer=exec_tn,
    )
    if exec_tn and not diag.get("signer_ready"):
        print(
            "[phase5_soak] WARNING: --execute-testnet requested but Testnet credentials not in env; falling back to shadow_only.",
            flush=True,
        )
        exec_tn = False

    soak_cfg = ForwardSoakConfig(
        sleeve_id=str(args.sleeve_id),
        top_coins=int(args.top_coins),
        max_slots=int(args.max_slots),
        target_leverage=float(args.target_leverage),
        max_leverage_cap=float(args.max_leverage_cap),
        enable_idle_carry_overlay=bool(args.enable_idle_carry),
        carry_slot_equity_frac=float(args.carry_slot_frac),
        shadow_equity_usd=float(args.shadow_equity),
        state_dir=str(args.state_dir),
        scorecard_json=str(args.scorecard_json),
        status_markdown=str(args.status_markdown),
    )

    ctrl = Phase3ForwardSoakController(
        soak_cfg,
        account_address=creds.account_address,
        signer=signer if exec_tn else None,
        execute_testnet=exec_tn,
        repo_root=REPO_ROOT,
    )

    if args.flatten_all:
        res = ctrl.flatten_all_open_slots()
        print(json.dumps(res, indent=2), flush=True)
        return 0

    run_loop = bool(args.loop and not args.once)
    cycles = 0
    while True:
        try:
            sc = ctrl.run_cycle()
        except Exception as exc:
            print(
                f"[phase5_soak] {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')} | "
                f"TRANSIENT ERROR ({type(exc).__name__}): {exc}",
                flush=True,
            )
            if not run_loop:
                return 1
            print("[phase5_soak] Backing off 60s before retrying cycle ...", flush=True)
            time.sleep(60.0)
            continue
        cycles += 1
        st = sc["state"]
        print(
            f"[phase5_soak] {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')} | "
            f"mode={sc['mode']} lev={soak_cfg.target_leverage:.1f}x carry={soak_cfg.enable_idle_carry_overlay} | "
            f"bar={sc['latest_bar_utc']} new={sc['is_new_bar']} sigs={sc['signals_at_latest']} "
            f"open={len(st['open_slots'])} opened={sc['opened_this_cycle']} closed={sc['closed_this_cycle']} | "
            f"eq=${float(st.get('current_unified_equity_usd') or 0.0):.2f} "
            f"sh_pnl=${float(st['realized_shadow_pnl_usd']):+.4f} tn_pnl=${float(st['realized_testnet_pnl_usd']):+.4f}",
            flush=True,
        )
        if not run_loop:
            break
        if args.max_cycles > 0 and cycles >= int(args.max_cycles):
            break
        wait_s = _seconds_until_next_hour(buffer_sec=25.0)
        print(f"[phase5_soak] Sleeping {wait_s:.0f}s until next 1h bar close ...", flush=True)
        time.sleep(wait_s)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
