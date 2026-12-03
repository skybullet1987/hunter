"""Phase 5 Real-Time WebSocket Intra-Bar Cascade Engine & L2 Microstructure Daemon.

Connects strictly to read-only Mainnet WebSocket (``wss://api.hyperliquid.xyz/ws``),
streams ``allMids``, ``trades``, ``l2Book``, and ``activeAssetCtx`` for the causal 14-day
blue-chip Top-25 crypto perps, records live tick-level L2/ctx/1m-trade data into SQLite,
and evaluates intra-bar 15m liquidation cascades every 15 seconds with wick-exhaustion
stabilization and live funding-bleed veto.

Run under ``.venv\\Scripts\\python.exe`` (which provides ``websockets``).
Mainnet ``/exchange`` execution is strictly disabled (``live_trading_enabled: false``).
"""

from __future__ import annotations

import argparse
import asyncio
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
from src.hyperliquid_rv.exchange.ws_feed import AsyncHyperliquidWsClient, HyperliquidWsFeed, ParsedWsEnvelope, WsTradeEvent
from src.hyperliquid_rv.runtime.ws_cascade_engine import (
    Phase5WsCascadeController,
    WsCascadeConfig,
    build_ws_subscriptions,
    create_seeded_detector,
)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Phase 5 Real-Time WS Intra-Bar Liquidation-Cascade Daemon")
    p.add_argument("--top-coins", type=int, default=25)
    p.add_argument("--window-minutes", type=int, default=15)
    p.add_argument("--hold-minutes", type=int, default=240)
    p.add_argument("--z-enter", type=float, default=2.50)
    p.add_argument("--vol-burst-mult", type=float, default=2.0)
    p.add_argument("--wick-bounce-bps", type=float, default=5.0)
    p.add_argument("--max-slots", type=int, default=2)
    p.add_argument("--target-leverage", type=float, default=3.0)
    p.add_argument("--eval-interval-sec", type=float, default=15.0)
    p.add_argument("--record-interval-sec", type=float, default=30.0)
    p.add_argument("--duration-sec", type=float, default=0.0, help="0 = run continuously until stopped.")
    p.add_argument("--chunk-sec", type=float, default=300.0, help="WS session chunk duration for clean baseline/health checks.")
    p.add_argument("--account-address", default=None)
    p.add_argument("--execute-testnet", action="store_true", help="Route validated signals to Testnet Alo execution.")
    p.add_argument("--shadow-only", action="store_true", help="Run strictly in Mainnet L2 shadow + recorder mode.")
    p.add_argument("--shadow-equity", type=float, default=600.0, help="Starting virtual compounding shadow equity ($).")
    p.add_argument("--tape-verify-alo", action="store_true", help="Require real Mainnet trade prints to fill shadow Alo entries.")
    p.add_argument("--state-dir", default="data/hyperliquid_rv/phase5_ws_live/state")
    p.add_argument("--sqlite-path", default="data/hyperliquid_rv/phase5_ws_live/ws_microstructure.sqlite")
    p.add_argument("--scorecard-json", default="data/hyperliquid_rv/phase5_ws_live/ws_scorecard.json")
    p.add_argument("--status-markdown", default="docs/hyperliquid_rv/PHASE5_WS_CASCADE_STATUS.md")
    return p


async def _run_daemon(args: argparse.Namespace) -> int:
    rv_cfg = load_config(REPO_ROOT / "config" / "hyperliquid_rv_config.json", repo_root=REPO_ROOT)
    validate_config(rv_cfg)
    if rv_cfg.live_trading_enabled or not rv_cfg.networks["mainnet"].read_only:
        raise LiveTradingDisabledError("Mainnet execution is strictly disabled")

    exec_tn = bool(args.execute_testnet and not args.shadow_only)
    creds, signer, diag = resolve_testnet_signing_state(
        rv_cfg,
        dotenv_path=REPO_ROOT / ".env",
        account_address_override=args.account_address,
        construct_signer=exec_tn,
    )
    if exec_tn and not diag.get("signer_ready"):
        print(
            "[phase5_ws] WARNING: --execute-testnet requested but Testnet credentials not in env; falling back to shadow_l2_only.",
            flush=True,
        )
        exec_tn = False

    ws_cfg = WsCascadeConfig(
        top_coins=int(args.top_coins),
        window_minutes=int(args.window_minutes),
        hold_minutes=int(args.hold_minutes),
        z_enter=float(args.z_enter),
        vol_burst_mult=float(args.vol_burst_mult),
        wick_bounce_bps=float(args.wick_bounce_bps),
        max_slots=int(args.max_slots),
        target_leverage=float(args.target_leverage),
        eval_interval_sec=float(args.eval_interval_sec),
        record_interval_sec=float(args.record_interval_sec),
        shadow_equity_usd=float(args.shadow_equity),
        tape_verify_alo_shadow=bool(args.tape_verify_alo and not exec_tn),
        state_dir=str(args.state_dir),
        sqlite_path=str(args.sqlite_path),
        scorecard_json=str(args.scorecard_json),
        status_markdown=str(args.status_markdown),
    )

    ctrl = Phase5WsCascadeController(
        ws_cfg,
        account_address=creds.account_address,
        signer=signer if exec_tn else None,
        execute_testnet=exec_tn,
        repo_root=REPO_ROOT,
    )
    print(
        f"[phase5_ws] Seeding 14-day blue-chip Top-{ws_cfg.top_coins} baselines + 1m trailing mids from Mainnet /info ...",
        flush=True,
    )
    detector, _ = create_seeded_detector(ws_cfg, ctrl.mainnet_info)
    coins = sorted(detector.baselines.keys())
    subs = build_ws_subscriptions(coins)
    mode_lbl = "live_testnet" if exec_tn else ("mainnet_tape_verified_shadow" if ws_cfg.tape_verify_alo_shadow else "shadow_l2_only")
    print(
        f"[phase5_ws] Ready ({len(coins)} blue-chip coins, {len(subs)} WS subs, mode={mode_lbl}): {', '.join(coins)}",
        flush=True,
    )

    feed = HyperliquidWsFeed()
    ws_client = AsyncHyperliquidWsClient(ws_url=ws_cfg.mainnet_ws_url, feed=feed)
    start_mono = time.monotonic()
    last_eval_mono = 0.0
    last_rec_mono = 0.0
    last_pending_mono = 0.0
    last_reseed_mono = start_mono
    stop_deadline = (start_mono + float(args.duration_sec)) if float(args.duration_sec) > 0.0 else float("inf")

    def _on_msg(_raw: str, env: ParsedWsEnvelope) -> None:
        nonlocal last_eval_mono, last_rec_mono, last_pending_mono
        detector.ingest_envelope(env)
        if ws_cfg.tape_verify_alo_shadow and ctrl.state.get("pending_shadow_alo"):
            for ev in env.events:
                if isinstance(ev, WsTradeEvent):
                    ctrl.observe_trade_event(ev)
        ctrl.state["ws_messages_processed"] = int(ctrl.state.get("ws_messages_processed") or 0) + 1
        now_m = time.monotonic()
        now_ms = int(time.time() * 1000)

        # Fast 2s check when any tape-verified Alo entry is pending fill/expiry
        if ws_cfg.tape_verify_alo_shadow and ctrl.state.get("pending_shadow_alo") and (now_m - last_pending_mono) >= 2.0:
            opened_p = ctrl.resolve_pending_shadow_alo(detector, now_ms)
            last_pending_mono = now_m
            if opened_p:
                ctrl._save_state()
                ctrl.render_status_markdown()

        if (now_m - last_rec_mono) >= ws_cfg.record_interval_sec:
            l2_r, ctx_r, tr_r = detector.pop_recorder_batches(now_ms)
            written = ctrl.recorder.record_snapshot_batch(now_ms, l2_r, ctx_r, tr_r)
            ctrl.state["recorder_rows_written"] = int(ctrl.state.get("recorder_rows_written") or 0) + written
            last_rec_mono = now_m

        if (now_m - last_eval_mono) >= ws_cfg.eval_interval_sec:
            sc = ctrl.process_eval_tick(detector, now_ms)
            last_eval_mono = now_m
            if sc.get("opened_now") or sc.get("closed_now") or (ctrl.state["eval_ticks"] % 20 == 1):
                print(
                    f"[phase5_ws] {datetime.now(timezone.utc).strftime('%H:%M:%S UTC')} | "
                    f"frames={ctrl.state['ws_messages_processed']} rows={ctrl.state['recorder_rows_written']} "
                    f"sigs={ctrl.state['signals_detected']} open={len(ctrl.state['open_slots'])}/{ws_cfg.max_slots} "
                    f"pend={len(ctrl.state.get('pending_shadow_alo') or [])} "
                    f"sh_pnl=${float(ctrl.state['realized_shadow_pnl_usd']):+.4f} "
                    f"veq=${float(ctrl.state.get('shadow_virtual_equity_usd') or ws_cfg.shadow_equity_usd):.2f}",
                    flush=True,
                )

    while time.monotonic() < stop_deadline:
        rem = stop_deadline - time.monotonic()
        chunk = min(float(args.chunk_sec), rem) if rem < float("inf") else float(args.chunk_sec)
        if chunk <= 0.1:
            break
        try:
            await ws_client.run_for_duration(subs, duration_sec=chunk, on_raw_message=_on_msg)
        except Exception as exc:
            print(f"[phase5_ws] Transient WS/network error ({type(exc).__name__}): {exc}; retrying in 15s ...", flush=True)
            await asyncio.sleep(min(15.0, max(1.0, chunk)))
            continue

        # Force flush + final eval at end of each chunk
        now_ms = int(time.time() * 1000)
        l2_r, ctx_r, tr_r = detector.pop_recorder_batches(now_ms)
        ctrl.state["recorder_rows_written"] = int(ctrl.state.get("recorder_rows_written") or 0) + ctrl.recorder.record_snapshot_batch(
            now_ms, l2_r, ctx_r, tr_r
        )
        ctrl.process_eval_tick(detector, now_ms)

        # Refresh 14-day blue-chip vol baselines every 6 hours
        if (time.monotonic() - last_reseed_mono) >= 21_600.0 and time.monotonic() < stop_deadline:
            try:
                new_det, _ = create_seeded_detector(ws_cfg, ctrl.mainnet_info)
                if len(new_det.baselines) >= 4:
                    detector = new_det
                    coins = sorted(detector.baselines.keys())
                    subs = build_ws_subscriptions(coins)
                    last_reseed_mono = time.monotonic()
            except Exception as exc:
                print(f"[phase5_ws] Baseline refresh error (keeping existing): {exc}", flush=True)

    print(
        json.dumps(
            {
                "status": "DONE",
                "frames": ctrl.state["ws_messages_processed"],
                "rows_recorded": ctrl.state["recorder_rows_written"],
                "eval_ticks": ctrl.state["eval_ticks"],
                "signals": ctrl.state["signals_detected"],
                "open_slots": len(ctrl.state["open_slots"]),
            }
        ),
        flush=True,
    )
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return asyncio.run(_run_daemon(args))


if __name__ == "__main__":
    raise SystemExit(main())
