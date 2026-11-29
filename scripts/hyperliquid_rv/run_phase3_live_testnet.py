"""Phase 3 Signal-Driven Live Hyperliquid Testnet & Read-Only Mainnet Shadow Runner.

Reads live market data strictly from read-only Mainnet /info (top-30 liquid crypto perps),
computes causal Phase 3 orthogonal signals (Cascade Pair + Structural Coint + Beta-Neutral Carry),
resolves real Testnet unifiedAccount equity (spot USDC + perp margin), and either:
  - ``--dry-run`` / ``--shadow-only``: logs live signals, target weights, & sizing with 0 orders
  - ``--execute-testnet``: submits strictly Testnet-gated post-only ``Alo`` orders via
    ``HyperliquidEnvSigner`` (API/Agent wallet) + ``HyperliquidExecutor`` + ``RiskManager``
    using Testnet ``specs`` (never Mainnet asset IDs) and SHA-256 ``EventJournal``.

Mainnet ``/exchange`` execution is strictly forbidden while ``live_trading_enabled: false``.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import time
from typing import Any, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.config import load_config, resolve_testnet_signing_state, validate_config
from src.hyperliquid_rv.data.pit_store import PitBar
from src.hyperliquid_rv.exchange.client import (
    InfoClient,
    LiveTradingDisabledError,
    MAINNET_API_URL,
    TESTNET_API_URL,
)
from src.hyperliquid_rv.exchange.specs import ExchangeSpecsRegistry, FeeSchedule, validate_order
from src.hyperliquid_rv.execution.executor import HyperliquidExecutor
from src.hyperliquid_rv.ledger.journal import EventJournal
from src.hyperliquid_rv.portfolio.risk_manager import RiskManager
from src.hyperliquid_rv.research import phase2_sleeves, phase3_sleeves
from src.hyperliquid_rv.runtime.unified_account import (
    compute_slot_pair_notional_usd,
    fetch_unified_account_equity,
)


_INTERVAL_MS = {"15m": 900_000, "1h": 3_600_000, "4h": 14_400_000}


def _fetch_live_signal_panel(
    info: InfoClient,
    *,
    interval: str = "4h",
    top_n_coins: int = 28,
    lookback_bars: int = 260,
) -> tuple[dict[str, list[PitBar]], ExchangeSpecsRegistry, int]:
    """Fetch closed historical candles + recent funding from read-only Mainnet /info."""
    perp_meta, asset_ctxs = info.meta_and_asset_ctxs()
    specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
    universe = perp_meta.get("universe") or []

    # Rank active cross-margin crypto coins by trailing 24h notional volume
    ranked: list[tuple[float, str]] = []
    for meta_item, ctx in zip(universe, asset_ctxs):
        coin = str(meta_item.get("name", "")).strip()
        if not coin or meta_item.get("isDelisted") or meta_item.get("onlyIsolated"):
            continue
        if not phase2_sleeves._is_crypto_coin(coin):
            continue
        vol_24h = float(ctx.get("dayNtlVlm") or 0.0)
        if vol_24h < 2_400_000.0:  # >= $100k/hr liquid tier
            continue
        ranked.append((-vol_24h, coin))
    ranked.sort()
    coins = [c for _, c in ranked[: max(4, int(top_n_coins))]]
    # Ensure BTC and ETH are always included for beta-neutral carry hedging
    for core in ("BTC", "ETH"):
        if core not in coins:
            coins.append(core)

    iv_ms = _INTERVAL_MS[interval]
    now_ms = int(time.time() * 1000)
    start_ms = now_ms - int((lookback_bars + 4) * iv_ms)
    fund_start_ms = now_ms - int(max(14 * 86_400_000, (lookback_bars + 4) * iv_ms))

    raw_panel: dict[str, list[PitBar]] = {}
    for coin in coins:
        try:
            cs = info.candle_snapshot(coin, interval, start_ms, now_ms)
            f_rows = info.funding_history(coin, fund_start_ms, end_time_ms=now_ms, paginate=True, max_pages=4)
        except Exception:
            continue
        # Map hour_bucket -> fundingRate
        fr_by_hr: dict[int, float] = {}
        for r in f_rows or []:
            t = int(r["time"])
            fr_by_hr[(t // 3_600_000) * 3_600_000] = float(r["fundingRate"])

        bars: list[PitBar] = []
        for b in cs or []:
            t_open = int(b["t"])
            t_close = int(b["T"]) + 1
            if t_close > now_ms:
                continue  # strictly closed bars only (zero look-ahead)
            px = float(b["c"])
            hr_bucket = (t_open // 3_600_000) * 3_600_000
            fr = fr_by_hr.get(hr_bucket, 0.0)
            bars.append(
                PitBar(
                    ts_ms=t_open,
                    coin=coin,
                    open=float(b["o"]),
                    high=float(b["h"]),
                    low=float(b["l"]),
                    close=px,
                    volume=float(b["v"]),
                    mark_px=px,
                    oracle_px=px,
                    funding_rate=fr,
                    open_interest=50_000.0,
                    best_bid=px * 0.9999,
                    best_ask=px * 1.0001,
                    bid_depth_usd=50_000.0,
                    ask_depth_usd=50_000.0,
                    event_ts_ms=t_close,
                    receipt_ts_ms=t_close,
                )
            )
        if len(bars) >= 60:
            raw_panel[coin] = bars

    if len(raw_panel) < 3:
        return {}, specs, now_ms

    max_len = max(len(v) for v in raw_panel.values())
    full_coins = [c for c, v in sorted(raw_panel.items()) if len(v) >= int(0.85 * max_len)]
    common_ts: Optional[set[int]] = None
    for c in full_coins:
        s = {b.ts_ms for b in raw_panel[c]}
        common_ts = s if common_ts is None else (common_ts & s)
    ordered_ts = sorted(common_ts or ())
    aligned = {c: [by_t[t] for t in ordered_ts] for c in full_coins for by_t in [{b.ts_ms: b for b in raw_panel[c]}]}
    as_of = ordered_ts[-1] + iv_ms if ordered_ts else now_ms
    return aligned, specs, as_of


def extract_active_positions_from_signals(
    signals: Sequence[Any],
) -> dict[str, dict[str, Any]]:
    """Replay causal sleeve signal history to compute currently active target positions."""
    active: dict[str, dict[str, Any]] = {}
    ordered = sorted(signals, key=lambda s: (int(s.ts_ms), str(s.sleeve_id), str(s.pair_id)))
    for s in ordered:
        key = f"{s.sleeve_id}::{s.pair_id}"
        w_active = any(abs(float(w)) > 1e-9 for w in s.target_weights)
        if w_active:
            active[key] = {
                "sleeve_id": str(s.sleeve_id),
                "pair_id": str(s.pair_id),
                "ts_ms": int(s.ts_ms),
                "legs": list(s.legs),
                "target_weights": [round(float(w), 6) for w in s.target_weights],
                "zscore": round(float(s.zscore), 3),
                "expected_edge_bps": round(float(s.expected_edge_bps), 2),
                "expected_hold_hours": round(float(s.expected_hold_hours), 1),
                "regime_label": str(s.regime_label),
            }
        else:
            active.pop(key, None)
    return active


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Phase 3 Live Signal-Driven Testnet / Shadow Runner")
    p.add_argument("--interval", default="4h", choices=("1h", "4h"))
    p.add_argument("--sleeves", default="p3_cascade_liquid_pair,p3_structural_coint_pairs,p3_beta_neutral_funding_carry")
    p.add_argument("--top-coins", type=int, default=26)
    p.add_argument("--leverage", type=float, default=1.0)
    p.add_argument("--state-dir", default="data/hyperliquid_rv/phase3_testnet/state")
    p.add_argument("--output-json", default="data/hyperliquid_rv/phase3_testnet/live_cycle.json")
    p.add_argument("--account-address", default=None)
    p.add_argument("--dry-run", action="store_true", help="Compute signals & unified equity with 0 orders.")
    p.add_argument("--execute-testnet", action="store_true", help="Submit live Testnet post-only Alo orders.")
    p.add_argument("--max-orders", type=int, default=6, help="Safety cap on orders placed in one cycle.")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_config(REPO_ROOT / "config" / "hyperliquid_rv_config.json", repo_root=REPO_ROOT)
    validate_config(cfg)
    if cfg.live_trading_enabled or not cfg.networks["mainnet"].read_only:
        raise LiveTradingDisabledError("Mainnet execution is strictly disabled")

    creds, signer, diag = resolve_testnet_signing_state(
        cfg,
        dotenv_path=REPO_ROOT / ".env",
        account_address_override=args.account_address,
        construct_signer=bool(args.execute_testnet and not args.dry_run),
    )
    account = creds.account_address
    sleeve_ids = [s.strip() for s in args.sleeves.split(",") if s.strip()]

    mainnet_info = InfoClient(base_url=MAINNET_API_URL, max_retries=2)
    testnet_info = InfoClient(base_url=TESTNET_API_URL, max_retries=2)

    aligned, mainnet_specs, as_of_ms = _fetch_live_signal_panel(
        mainnet_info, interval=args.interval, top_n_coins=args.top_coins, lookback_bars=260
    )
    if not aligned:
        print(json.dumps({"status": "ERROR", "error": "Failed to build live aligned panel"}), file=sys.stderr)
        return 1

    all_sigs = phase3_sleeves.generate_all_sleeve_signals(
        aligned,
        as_of_ts_ms=as_of_ms,
        specs=mainnet_specs,
        fee_schedule=FeeSchedule(),
        sleeve_ids=sleeve_ids,
        interval=args.interval,
        max_coins=args.top_coins,
        warmup_bars=24,
        refit_stride=12,
    )
    active_targets = extract_active_positions_from_signals(all_sigs)

    eq_snap = fetch_unified_account_equity(testnet_info, account) if account else None
    equity_usd = eq_snap.unified_equity_usd if eq_snap is not None else 0.0
    n_slots = max(1, len(sleeve_ids))
    slot_ntl, sizing_ok, sizing_reason = compute_slot_pair_notional_usd(
        equity_usd, target_leverage=float(args.leverage), n_slots=n_slots, reserve_cash_frac=0.10
    )

    state_dir = Path(args.state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    journal = EventJournal(state_dir / "journal.jsonl")
    ts_now = int(time.time() * 1000)

    journal.append({
        "type": "PHASE3_SIGNAL_SCAN",
        "ts_ms": ts_now,
        "interval": args.interval,
        "aligned_coins": len(aligned),
        "n_bars": len(next(iter(aligned.values()))),
        "active_targets_count": len(active_targets),
        "unified_equity_usd": equity_usd,
        "slot_notional_usd": slot_ntl,
        "execute_testnet": bool(args.execute_testnet and not args.dry_run),
    })

    orders_submitted: list[dict[str, Any]] = []
    if args.execute_testnet and not args.dry_run:
        if not diag.get("testnet_credentials_provisioned") or signer is None:
            print(json.dumps({"status": "ERROR", "error": "Testnet signer not provisioned"}), file=sys.stderr)
            return 2
        if not sizing_ok:
            print(json.dumps({"status": "SKIPPED", "reason": sizing_reason, "equity_usd": equity_usd}))
            return 0

        # CRITICAL: Always load Testnet specs strictly from Testnet /info (never Mainnet asset IDs!)
        t_meta, _ = testnet_info.meta_and_asset_ctxs()
        testnet_specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=t_meta)
        risk_mgr = RiskManager()
        executor = HyperliquidExecutor(
            specs=testnet_specs,
            exchange_url=f"{TESTNET_API_URL}/exchange",
            info_url=f"{TESTNET_API_URL}/info",
            info_client=testnet_info,
            testnet=True,
            live_trading_enabled=False,
            account_address=account,
            signer=signer,
            risk_manager=risk_mgr,
            portfolio_state={"equity_usd": equity_usd, "specs": testnet_specs, "margin_mode": "cross"},
            max_retries=1,
        )

        # Aggregate net target USD per coin across active Phase 3 sleeves
        net_coin_usd: dict[str, float] = {}
        for tgt in active_targets.values():
            for coin, w in zip(tgt["legs"], tgt["target_weights"]):
                net_coin_usd[coin] = net_coin_usd.get(coin, 0.0) + float(w) * slot_ntl

        for coin, target_usd in sorted(net_coin_usd.items()):
            if len(orders_submitted) >= int(args.max_orders):
                break
            try:
                spec = testnet_specs.get_spec(coin)
            except KeyError:
                continue
            cur_pos = (eq_snap.open_positions.get(coin) or {}).get("szi", 0.0) if eq_snap else 0.0
            book = testnet_info.l2_book(coin)
            levels = book.get("levels") or [[], []]
            if not levels[0] or not levels[1]:
                continue
            best_bid = float(levels[0][0]["px"])
            best_ask = float(levels[1][0]["px"])
            mid = 0.5 * (best_bid + best_ask)
            delta_usd = target_usd - (cur_pos * mid)
            if abs(delta_usd) < 12.0:
                continue
            is_buy = delta_usd > 0.0
            # Strict post-only Alo at BBO (never cross spread!)
            px_ref = best_bid if is_buy else best_ask
            raw_sz = abs(delta_usd) / max(1e-9, px_ref)
            ok, reason, q_px, q_sz = validate_order(spec, px_ref, raw_sz, reduce_only=False)
            if not ok:
                continue
            cloid = HyperliquidExecutor.deterministic_cloid(f"p3-{ts_now}", coin, "B" if is_buy else "A", role="alo")
            resp = executor.submit_order(
                coin=coin,
                is_buy=is_buy,
                px=float(q_px),
                sz=float(q_sz),
                tif="Alo",
                reduce_only=False,
                cloid=cloid,
                user=account,
            )
            orders_submitted.append({
                "coin": coin,
                "is_buy": is_buy,
                "px": float(q_px),
                "sz": float(q_sz),
                "tif": "Alo",
                "cloid": cloid,
                "response": resp,
            })
            journal.append({
                "type": "PHASE3_TESTNET_ORDER",
                "ts_ms": int(time.time() * 1000),
                "coin": coin,
                "side": "B" if is_buy else "A",
                "px": float(q_px),
                "sz": float(q_sz),
                "tif": "Alo",
                "cloid": cloid,
                "status": str(resp.get("status", "")),
            })

    out_payload = {
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "execute_testnet" if (args.execute_testnet and not args.dry_run) else "dry_run_shadow",
        "live_trading_enabled": False,
        "mainnet_read_only": True,
        "mainnet_exchange_calls": 0,
        "interval": args.interval,
        "sleeves": sleeve_ids,
        "aligned_coins": len(aligned),
        "bars_per_coin": len(next(iter(aligned.values()))),
        "latest_closed_bar_utc": datetime.fromtimestamp(
            next(iter(aligned.values()))[-1].ts_ms / 1000.0, tz=timezone.utc
        ).strftime("%Y-%m-%d %H:%M UTC"),
        "unified_account": asdict(eq_snap) if eq_snap is not None else None,
        "sizing": {
            "target_leverage": float(args.leverage),
            "n_slots": n_slots,
            "slot_notional_usd": slot_ntl,
            "allowed": sizing_ok,
            "reason": sizing_reason,
        },
        "active_targets": active_targets,
        "orders_submitted_count": len(orders_submitted),
        "orders_submitted": orders_submitted,
        "journal_head_hash": journal.head_hash(),
    }
    out_path = Path(args.output_json)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out_payload, indent=2), encoding="utf-8")
    print(json.dumps(out_payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
