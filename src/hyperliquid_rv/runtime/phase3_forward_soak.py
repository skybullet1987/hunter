"""Stateful Hourly Forward Shadow + Authenticated Testnet Soak Controller for Phase 3.

Executes the statistically validated ``1h`` ``p3_cascade_liquid_basket`` sleeve on fresh
live-market data while keeping Mainnet ``/exchange`` strictly locked off:

  - Signal & Shadow feed: read-only Mainnet ``/info`` (top-30 liquid crypto perps,
    closed ``1h`` bars, real hourly funding rates, Mainnet L2 BBO).
  - Execution feed: strictly Testnet ``https://api.hyperliquid-testnet.xyz`` (or local
    ``MockHyperliquidServer`` in tests), loading Testnet ``specs`` separately so Testnet
    perp asset indices (e.g., ETH=4, SOL=0) never collide with Mainnet indices.
  - Equity sizing: ``fetch_unified_account_equity`` (handles Hyperliquid ``unifiedAccount``
    spot-USDC collateral transparently).
  - Maker-first entry with anti-legging: submits both legs as post-only ``Alo`` at Testnet
    BBO, waits ``alo_entry_wait_sec``:
      * Both filled -> 100% maker entry
      * Neither filled -> cancel both (zero taker drag, zero legging risk)
      * One filled, one resting -> cancel resting leg and complete hedge via marketable ``Ioc``
        (zero unhedged directional carryover)
  - Scheduled 8h exit: closes expired slots cleanly via ``reduce_only`` ``Alo`` with bounded
    ``Ioc`` sweep fallback, reconciling both Mainnet Shadow PnL and real Testnet PnL.
  - Persistence: atomic ``soak_state.json`` + SHA-256 hash-chained ``journal.jsonl`` +
    human-readable ``PHASE3_FORWARD_SOAK_STATUS.md`` scorecard.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import time
from typing import Any, Callable, Mapping, Optional, Sequence

from src.hyperliquid_rv.config import load_config, validate_config
from src.hyperliquid_rv.data.pit_store import PitBar
from src.hyperliquid_rv.exchange.client import (
    InfoClient,
    LiveTradingDisabledError,
    MAINNET_API_URL,
    SignerProtocol,
    TESTNET_API_URL,
)
from src.hyperliquid_rv.exchange.specs import (
    ExchangeSpecsRegistry,
    FeeSchedule,
    quantize_price,
    quantize_size,
    validate_order,
)
from src.hyperliquid_rv.execution.executor import (
    HyperliquidExecutor,
    _is_loopback_http,
    _strip_url_suffix,
    _validate_exchange_url_safe,
)
from src.hyperliquid_rv.ledger.journal import EventJournal
from src.hyperliquid_rv.portfolio.risk_manager import RiskConfig, RiskManager
from src.hyperliquid_rv.research import phase2_sleeves, phase3_sleeves
from src.hyperliquid_rv.runtime.unified_account import (
    UnifiedEquitySnapshot,
    compute_slot_pair_notional_usd,
    fetch_unified_account_equity,
)


_HOUR_MS: int = 3_600_000


@dataclass(frozen=True)
class ForwardSoakConfig:
    sleeve_id: str = "p3_cascade_liquid_basket"
    interval: str = "1h"
    top_coins: int = 30
    lookback_bars: int = 168
    hold_hours: int = 8
    max_slots: int = 3
    target_leverage: float = 1.0
    max_leverage_cap: float = 6.0
    reserve_cash_frac: float = 0.10
    enable_idle_carry_overlay: bool = False
    carry_slot_equity_frac: float = 0.50
    carry_min_max_leverage: int = 5
    carry_max_abs_funding_bps_hr: float = 15.0
    carry_min_entry_live_bps_hr: float = 0.25
    carry_exit_live_bps_hr: float = 0.05
    carry_min_hold_hours: int = 24
    carry_hold_hours: int = 48
    min_24h_vol_usd: float = 2_400_000.0
    max_testnet_spread_bps: float = 120.0
    alo_entry_wait_sec: float = 45.0
    alo_exit_wait_sec: float = 15.0
    max_drawdown_halt_pct: float = 15.0
    shadow_equity_usd: float = 600.0
    mainnet_info_url: str = f"{MAINNET_API_URL}/info"
    testnet_info_url: str = f"{TESTNET_API_URL}/info"
    testnet_exchange_url: str = f"{TESTNET_API_URL}/exchange"
    state_dir: str = "data/hyperliquid_rv/phase3_forward_soak/state"
    scorecard_json: str = "data/hyperliquid_rv/phase3_forward_soak/soak_scorecard.json"
    status_markdown: str = "docs/hyperliquid_rv/PHASE3_FORWARD_SOAK_STATUS.md"


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def _fmt_utc(ts_ms: int) -> str:
    if not ts_ms:
        return "N/A"
    return datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _basket_live_carry_spread_bps_hr(
    norm_weights: Mapping[str, float],
    live_funding: Mapping[str, float],
) -> float:
    """Compute per-side equivalent live funding carry earned (bps/hr) for a normalized basket (sum|w|=1)."""
    gross_bps_hr = math.fsum(
        -float(w) * float(live_funding.get(c, 0.0)) * 10_000.0 for c, w in norm_weights.items()
    )
    return 2.0 * gross_bps_hr


def _extract_bbo(book: Mapping[str, Any]) -> Optional[dict[str, float]]:
    levels = book.get("levels") or [[], []]
    if not isinstance(levels, (list, tuple)) or len(levels) < 2:
        return None
    bids, asks = levels[0], levels[1]
    if not bids or not asks:
        return None
    bb = float(bids[0]["px"])
    ba = float(asks[0]["px"])
    if not (math.isfinite(bb) and math.isfinite(ba) and bb > 0.0 and ba > bb):
        return None
    mid = 0.5 * (bb + ba)
    spread_bps = ((ba - bb) / mid) * 10_000.0
    return {"best_bid": bb, "best_ask": ba, "mid": mid, "spread_bps": spread_bps}


def _default_compounding_tracks() -> dict[str, dict[str, float]]:
    return {
        str(tier): {"start": float(tier), "equity": float(tier), "peak": float(tier), "max_dd_pct": 0.0, "roi_pct": 0.0}
        for tier in (100, 250, 600)
    }


def _update_compounding_tracks(tracks: dict[str, dict[str, float]], ret_on_eq: float) -> None:
    for rec in tracks.values():
        eq = max(0.0, float(rec["equity"]) * (1.0 + float(ret_on_eq)))
        pk = max(float(rec["peak"]), eq)
        dd = ((pk - eq) / max(1e-12, pk)) * 100.0
        rec["equity"] = round(eq, 4)
        rec["peak"] = round(pk, 4)
        rec["max_dd_pct"] = round(max(float(rec["max_dd_pct"]), dd), 3)
        rec["roi_pct"] = round(((eq / max(1e-12, float(rec["start"]))) - 1.0) * 100.0, 3)


def _default_state(cfg: ForwardSoakConfig) -> dict[str, Any]:
    sh0 = float(cfg.shadow_equity_usd)
    return {
        "schema_version": "phase3_forward_soak_v1",
        "sleeve_id": cfg.sleeve_id,
        "interval": cfg.interval,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "last_cycle_utc": "",
        "last_processed_bar_ts_ms": 0,
        "cycles_completed": 0,
        "bars_processed": 0,
        "signals_detected": 0,
        "shadow_slots_opened": 0,
        "shadow_slots_closed": 0,
        "testnet_slots_opened": 0,
        "testnet_slots_closed": 0,
        "testnet_skipped_unlisted": 0,
        "testnet_skipped_wide_spread": 0,
        "testnet_missed_alo_pairs": 0,
        "alo_orders_placed": 0,
        "alo_orders_filled": 0,
        "alo_orders_canceled": 0,
        "ioc_hedge_completions": 0,
        "ioc_exit_sweeps": 0,
        "partial_orphan_unwinds": 0,
        "starting_unified_equity_usd": None,
        "current_unified_equity_usd": None,
        "peak_unified_equity_usd": None,
        "max_drawdown_pct": 0.0,
        "shadow_starting_equity_usd": sh0,
        "shadow_virtual_equity_usd": sh0,
        "shadow_peak_equity_usd": sh0,
        "shadow_max_drawdown_pct": 0.0,
        "compounding_tracks": _default_compounding_tracks(),
        "realized_shadow_pnl_usd": 0.0,
        "realized_shadow_fees_usd": 0.0,
        "realized_shadow_funding_usd": 0.0,
        "realized_testnet_pnl_usd": 0.0,
        "realized_testnet_fees_usd": 0.0,
        "open_slots": [],
        "closed_trades": [],
        "recent_errors": [],
    }


def fetch_hourly_signal_panel(
    info_client: InfoClient,
    *,
    top_coins: int = 30,
    lookback_bars: int = 120,
    min_24h_vol_usd: float = 2_400_000.0,
) -> tuple[dict[str, list[PitBar]], ExchangeSpecsRegistry, int, dict[str, float]]:
    """Fetch closed 1h candles + trailing funding from read-only Mainnet /info."""
    perp_meta, asset_ctxs = info_client.meta_and_asset_ctxs()
    specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
    universe = perp_meta.get("universe") or []

    ranked: list[tuple[float, str]] = []
    live_funding_map: dict[str, float] = {}
    for meta_item, ctx in zip(universe, asset_ctxs):
        coin = str(meta_item.get("name", "")).strip()
        if not coin or meta_item.get("isDelisted") or meta_item.get("onlyIsolated"):
            continue
        if not phase2_sleeves._is_crypto_coin(coin):
            continue
        vol_24h = float(ctx.get("dayNtlVlm") or 0.0)
        live_funding_map[coin] = float(ctx.get("funding") or 0.0)
        if vol_24h < float(min_24h_vol_usd):
            continue
        ranked.append((-vol_24h, coin))
    ranked.sort()
    coins = [c for _, c in ranked[: max(4, int(top_coins))]]
    for core in ("BTC", "ETH"):
        if core not in coins:
            coins.append(core)

    now_ms = int(time.time() * 1000)
    start_ms = now_ms - int((lookback_bars + 4) * _HOUR_MS)
    # 72h of funding covers 8h cascade funding-bleed veto, 24h carry hysteresis, and shadow funding accrual
    fund_start_ms = now_ms - int(72 * _HOUR_MS)

    raw_panel: dict[str, list[PitBar]] = {}
    for coin in coins:
        try:
            cs = info_client.candle_snapshot(coin, "1h", start_ms, now_ms)
            f_rows = info_client.funding_history(coin, fund_start_ms, end_time_ms=now_ms, paginate=False)
        except Exception:
            continue
        fr_by_hr: dict[int, float] = {}
        prem_by_hr: dict[int, float] = {}
        for r in f_rows or []:
            t = int(r["time"])
            hb = (t // _HOUR_MS) * _HOUR_MS
            fr_by_hr[hb] = float(r["fundingRate"])
            if r.get("premium") is not None:
                try:
                    prem_by_hr[hb] = float(r["premium"])
                except (TypeError, ValueError):
                    pass

        bars: list[PitBar] = []
        for b in cs or []:
            t_open = int(b["t"])
            t_close = int(b["T"]) + 1
            if t_close > now_ms:
                continue  # strictly closed bars only
            px = float(b["c"])
            hr_bucket = (t_open // _HOUR_MS) * _HOUR_MS
            fr = fr_by_hr.get(hr_bucket, live_funding_map.get(coin, 0.0))
            prem = prem_by_hr.get(hr_bucket, 0.0)
            ora_px = px / (1.0 + prem) if (1.0 + prem) > 1e-6 else px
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
                    oracle_px=ora_px,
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
        if len(bars) >= 80:
            raw_panel[coin] = bars

    if len(raw_panel) < 4:
        return {}, specs, now_ms, live_funding_map

    max_len = max(len(v) for v in raw_panel.values())
    full_coins = [c for c, v in sorted(raw_panel.items()) if len(v) >= int(0.85 * max_len)]
    common_ts: Optional[set[int]] = None
    for c in full_coins:
        s = {b.ts_ms for b in raw_panel[c]}
        common_ts = s if common_ts is None else (common_ts & s)
    ordered_ts = sorted(common_ts or ())
    aligned = {
        c: [by_t[t] for t in ordered_ts]
        for c in full_coins
        for by_t in [{b.ts_ms: b for b in raw_panel[c]}]
    }
    as_of = (ordered_ts[-1] + _HOUR_MS) if ordered_ts else now_ms
    return aligned, specs, as_of, live_funding_map


class Phase3ForwardSoakController:
    """Stateful hourly forward shadow + authenticated Testnet soak engine."""

    def __init__(
        self,
        cfg: ForwardSoakConfig,
        *,
        account_address: str = "",
        signer: Optional[SignerProtocol] = None,
        execute_testnet: bool = False,
        mainnet_info_client: Optional[InfoClient] = None,
        testnet_info_client: Optional[InfoClient] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        repo_root: Optional[Path] = None,
        coordinator: Optional[Any] = None,
    ) -> None:
        self.cfg = cfg
        self.repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parents[3]
        self.coordinator = coordinator
        self.account_address = str(account_address or "").strip()
        self.signer = signer
        self.execute_testnet = bool(execute_testnet)
        self._sleep = sleep_fn
        self.fee_schedule = FeeSchedule()

        # Always verify global Mainnet safety lock on init
        rv_cfg = load_config(self.repo_root / "config" / "hyperliquid_rv_config.json", repo_root=self.repo_root)
        validate_config(rv_cfg)
        if rv_cfg.live_trading_enabled or not rv_cfg.networks["mainnet"].read_only:
            raise LiveTradingDisabledError("Mainnet execution is strictly disabled")

        _validate_exchange_url_safe(self.cfg.testnet_exchange_url)
        self._is_loopback = _is_loopback_http(self.cfg.testnet_exchange_url)

        self.mainnet_info = mainnet_info_client or InfoClient(
            base_url=_strip_url_suffix(self.cfg.mainnet_info_url, "/info"), max_retries=2
        )
        self.testnet_info = testnet_info_client or InfoClient(
            base_url=_strip_url_suffix(self.cfg.testnet_info_url, "/info"), max_retries=2
        )

        self.state_dir = Path(self.cfg.state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.state_dir / "soak_state.json"
        self.halt_path = self.state_dir / "halt_state.json"
        self.journal = EventJournal(self.state_dir / "journal.jsonl")
        self.state = self._load_state()
        self._testnet_specs: Optional[ExchangeSpecsRegistry] = None
        self._executor: Optional[HyperliquidExecutor] = None

    def _load_state(self) -> dict[str, Any]:
        if self.state_path.is_file():
            try:
                loaded = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    base = _default_state(self.cfg)
                    base.update(loaded)
                    return base
            except Exception:
                pass
        return _default_state(self.cfg)

    def _save_state(self) -> None:
        _atomic_write_json(self.state_path, self.state)

    def is_halted(self) -> tuple[bool, str]:
        if self.coordinator is not None:
            c_halt, c_reason = self.coordinator.is_halted()
            if c_halt:
                return True, f"coordinator:{c_reason}"
        if self.halt_path.is_file():
            try:
                h = json.loads(self.halt_path.read_text(encoding="utf-8"))
                if bool(h.get("halted")):
                    return True, str(h.get("reason") or "halt_state_latched")
            except Exception:
                return True, "halt_state_unreadable"
        if float(self.state.get("max_drawdown_pct") or 0.0) >= float(self.cfg.max_drawdown_halt_pct):
            return True, f"max_drawdown_breach_{self.state['max_drawdown_pct']:.2f}pct"
        return False, ""

    def _ensure_testnet_specs_and_executor(self, unified_equity_usd: float) -> Optional[HyperliquidExecutor]:
        if not self.execute_testnet:
            return None
        if not self._is_loopback and (not self.account_address or self.signer is None):
            return None
        if self._testnet_specs is None:
            t_meta, _ = self.testnet_info.meta_and_asset_ctxs()
            self._testnet_specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=t_meta)
        if self._executor is None:
            eff_lev = min(float(self.cfg.max_leverage_cap), float(self.cfg.target_leverage))
            slot_frac = eff_lev / max(1, int(self.cfg.max_slots))
            carry_extra = float(self.cfg.carry_slot_equity_frac) if self.cfg.enable_idle_carry_overlay else 0.0
            r_cfg = RiskConfig(
                max_gross_leverage=max(3.0, eff_lev + carry_extra + 0.5),
                max_pair_fraction=max(0.60, slot_frac + 0.20),
                max_asset_fraction=max(0.50, 0.5 * slot_frac + 0.20),
                max_concurrent_pairs=max(5, int(self.cfg.max_slots) + 2),
                max_bbo_spread_bps=float(self.cfg.max_testnet_spread_bps),
            )
            self._executor = HyperliquidExecutor(
                specs=self._testnet_specs,
                exchange_url=self.cfg.testnet_exchange_url,
                info_url=self.cfg.testnet_info_url,
                info_client=self.testnet_info,
                testnet=True,
                live_trading_enabled=False,
                account_address=self.account_address,
                signer=self.signer,
                risk_manager=RiskManager(r_cfg),
                portfolio_state={
                    "equity_usd": max(1.0, unified_equity_usd),
                    "specs": self._testnet_specs,
                    "margin_mode": "cross",
                },
                max_retries=1,
            )
        else:
            if self._executor.portfolio_state is not None:
                self._executor.portfolio_state["equity_usd"] = max(1.0, unified_equity_usd)
        return self._executor

    def _record_error(self, tag: str, err: str) -> None:
        errs = list(self.state.get("recent_errors") or [])
        errs.append({"ts_utc": datetime.now(timezone.utc).isoformat(), "tag": tag, "error": str(err)[:240]})
        self.state["recent_errors"] = errs[-30:]
        self.journal.append({
            "type": "PHASE3_SOAK_ERROR",
            "ts_ms": int(time.time() * 1000),
            "tag": tag,
            "error": str(err)[:240],
        })

    def _submit_leg_order(
        self,
        executor: HyperliquidExecutor,
        *,
        coin: str,
        is_buy: bool,
        px: float,
        sz: float,
        tif: str,
        reduce_only: bool,
        cloid: str,
        position_abs_sz: Optional[float] = None,
    ) -> dict[str, Any]:
        assert self._testnet_specs is not None
        spec = self._testnet_specs.get_spec(coin)
        ok, reason, q_px, q_sz = validate_order(
            spec, px, sz, reduce_only=reduce_only, position_abs_sz=position_abs_sz
        )
        if not ok:
            return {"ok": False, "error": f"validate_order:{reason}"}
        try:
            resp = executor.submit_order(
                coin=coin,
                is_buy=is_buy,
                px=float(q_px),
                sz=float(q_sz),
                tif=tif,
                reduce_only=reduce_only,
                cloid=cloid,
                position_abs_sz=position_abs_sz,
                user=self.account_address or None,
            )
        except Exception as exc:
            return {"ok": False, "error": f"submit_exc:{type(exc).__name__}:{exc}"}

        if tif == "Alo":
            self.state["alo_orders_placed"] = int(self.state["alo_orders_placed"]) + 1

        st_list = (((resp.get("response") or {}).get("data") or {}).get("statuses") or []) if isinstance(resp, Mapping) else []
        if not st_list:
            return {"ok": False, "error": f"empty_status:{resp!r}", "raw": resp}
        st0 = st_list[0]
        if isinstance(st0, Mapping) and "filled" in st0:
            fi = st0["filled"]
            if tif == "Alo":
                self.state["alo_orders_filled"] = int(self.state["alo_orders_filled"]) + 1
            return {
                "ok": True,
                "state": "filled",
                "filled_sz": float(fi["totalSz"]),
                "avg_px": float(fi["avgPx"]),
                "oid": int(fi.get("oid", 0) or 0),
                "is_maker": tif == "Alo",
            }
        if isinstance(st0, Mapping) and "resting" in st0:
            ri = st0["resting"]
            return {
                "ok": True,
                "state": "resting",
                "filled_sz": 0.0,
                "avg_px": float(q_px),
                "oid": int(ri["oid"]),
                "is_maker": True,
            }
        err_msg = str(st0.get("error", st0)) if isinstance(st0, Mapping) else str(st0)
        return {"ok": False, "error": err_msg, "raw": resp}

    def _snapshot_testnet_positions(self) -> dict[str, float]:
        """Read current signed exchange positions (coin -> szi) for post-cancel partial-fill reconciliation."""
        if not self.account_address:
            return {}
        try:
            ch = self.testnet_info.clearinghouse_state(self.account_address)
        except Exception:
            return {}
        out: dict[str, float] = {}
        for wrapper in (ch.get("assetPositions") or []) if isinstance(ch, Mapping) else []:
            pos = wrapper.get("position", wrapper) if isinstance(wrapper, Mapping) else {}
            if not isinstance(pos, Mapping):
                continue
            c = str(pos.get("coin", "")).strip()
            try:
                szi = float(pos.get("szi") or 0.0)
            except (TypeError, ValueError):
                szi = 0.0
            if c and abs(szi) > 1e-12:
                out[c] = szi
        return out

    def _unwind_partial_orphans(
        self,
        executor: HyperliquidExecutor,
        *,
        slot_id: str,
        coins: Sequence[str],
        pre_pos: Mapping[str, float],
        bbo_map: Mapping[str, Mapping[str, float]],
    ) -> int:
        """Flatten any untracked partial Alo fills detected via clearinghouseState post-cancel diff."""
        post_pos = self._snapshot_testnet_positions()
        unwound = 0
        for c in coins:
            delta = float(post_pos.get(c, 0.0)) - float(pre_pos.get(c, 0.0))
            if abs(delta) <= 1e-12:
                continue
            is_buy = delta < 0.0
            bbo = _extract_bbo(self.testnet_info.l2_book(c)) or bbo_map.get(c)
            if not bbo:
                continue
            px = bbo["best_ask"] * 1.015 if is_buy else bbo["best_bid"] * 0.985
            r = self._submit_leg_order(
                executor,
                coin=c,
                is_buy=is_buy,
                px=px,
                sz=abs(delta),
                tif="Ioc",
                reduce_only=True,
                cloid=HyperliquidExecutor.deterministic_cloid(slot_id, c, "P", role="part_unw"),
                position_abs_sz=abs(delta),
            )
            if r.get("ok"):
                unwound += 1
                self.state["partial_orphan_unwinds"] = int(self.state.get("partial_orphan_unwinds") or 0) + 1
        return unwound

    def _execute_testnet_entry_pair(
        self,
        executor: HyperliquidExecutor,
        *,
        slot_id: str,
        long_coin: str,
        short_coin: str,
        slot_notional_usd: float,
    ) -> dict[str, Any]:
        """Maker-first Alo 2-leg entry with bounded wait, partial-fill orphan guard, and anti-legging Ioc."""
        assert self._testnet_specs is not None
        for c in (long_coin, short_coin):
            try:
                sp = self._testnet_specs.get_spec(c)
                if sp.is_delisted or sp.only_isolated:
                    self.state["testnet_skipped_unlisted"] += 1
                    return {"executed": False, "reason": f"unlisted_or_isolated_on_testnet:{c}"}
            except KeyError:
                self.state["testnet_skipped_unlisted"] += 1
                return {"executed": False, "reason": f"unlisted_on_testnet:{c}"}

        # Fetch live Testnet L2 books & verify reasonable spread
        bbo_map: dict[str, dict[str, float]] = {}
        for c in (long_coin, short_coin):
            bbo = _extract_bbo(self.testnet_info.l2_book(c))
            if bbo is None:
                return {"executed": False, "reason": f"missing_testnet_book:{c}"}
            if bbo["spread_bps"] > float(self.cfg.max_testnet_spread_bps):
                self.state["testnet_skipped_wide_spread"] += 1
                return {"executed": False, "reason": f"wide_testnet_spread:{c}:{bbo['spread_bps']:.1f}bps"}
            bbo_map[c] = bbo

        leg_ntl = 0.5 * float(slot_notional_usd)
        legs_plan = [
            (long_coin, True, bbo_map[long_coin]["best_bid"]),
            (short_coin, False, bbo_map[short_coin]["best_ask"]),
        ]

        pre_pos = self._snapshot_testnet_positions()
        leg_res: dict[str, dict[str, Any]] = {}
        for coin, is_buy, px in legs_plan:
            sz = leg_ntl / max(1e-9, px)
            cloid = HyperliquidExecutor.deterministic_cloid(slot_id, coin, "B" if is_buy else "A", role="entry_alo")
            r = self._submit_leg_order(
                executor, coin=coin, is_buy=is_buy, px=px, sz=sz, tif="Alo", reduce_only=False, cloid=cloid
            )
            leg_res[coin] = {**r, "is_buy": is_buy, "target_sz": sz, "cloid": cloid}

        # Wait bounded TTL for any resting Alo legs to fill passively
        resting_coins = [c for c, r in leg_res.items() if r.get("ok") and r.get("state") == "resting"]
        if resting_coins and self.cfg.alo_entry_wait_sec > 0.0:
            self._sleep(float(self.cfg.alo_entry_wait_sec))
            try:
                oo = self.testnet_info.open_orders(self.account_address)
                open_oids = {int(o["oid"]) for o in (oo or []) if isinstance(o, Mapping) and o.get("oid") is not None}
            except Exception:
                open_oids = set()
            for c in resting_coins:
                oid = int(leg_res[c].get("oid") or 0)
                if oid and oid not in open_oids:
                    leg_res[c]["state"] = "filled"
                    leg_res[c]["filled_sz"] = float(
                        quantize_size(leg_res[c]["target_sz"], self._testnet_specs.get_spec(c).sz_decimals)
                    )
                    self.state["alo_orders_filled"] += 1

        filled_legs = [c for c, r in leg_res.items() if r.get("ok") and r.get("state") == "filled"]
        unfilled_legs = [c for c in (long_coin, short_coin) if c not in filled_legs]

        # Cancel any remaining resting Alo orders first
        cancels: list[tuple[str, int]] = []
        for c in unfilled_legs:
            if leg_res[c].get("state") == "resting" and leg_res[c].get("oid"):
                cancels.append((c, int(leg_res[c]["oid"])))
        if cancels:
            try:
                executor.exchange_client.cancel_by_oid(cancels)
                self.state["alo_orders_canceled"] += len(cancels)
            except Exception as exc:
                self._record_error("cancel_resting_alo", str(exc))

        # Case 1: Neither leg filled completely -> unwind any partial Alo fills via clearinghouseState diff!
        if len(filled_legs) == 0:
            unw = self._unwind_partial_orphans(
                executor, slot_id=slot_id, coins=(long_coin, short_coin), pre_pos=pre_pos, bbo_map=bbo_map
            )
            self.state["testnet_missed_alo_pairs"] += 1
            rsn = "both_alo_unfilled_partial_unwound" if unw > 0 else "both_alo_unfilled_canceled"
            return {"executed": False, "reason": rsn}

        # Case 2: One leg filled via Alo, other leg unfilled -> Anti-legging marketable Ioc hedge completion!
        if len(filled_legs) == 1:
            missing_coin = unfilled_legs[0]
            is_buy = bool(leg_res[missing_coin]["is_buy"])
            bbo_now = _extract_bbo(self.testnet_info.l2_book(missing_coin)) or bbo_map[missing_coin]
            sweep_px = bbo_now["best_ask"] * 1.003 if is_buy else bbo_now["best_bid"] * 0.997
            cloid_ioc = HyperliquidExecutor.deterministic_cloid(slot_id, missing_coin, "B" if is_buy else "A", role="hedge_ioc")
            r_ioc = self._submit_leg_order(
                executor,
                coin=missing_coin,
                is_buy=is_buy,
                px=sweep_px,
                sz=leg_res[missing_coin]["target_sz"],
                tif="Ioc",
                reduce_only=False,
                cloid=cloid_ioc,
            )
            if r_ioc.get("ok") and r_ioc.get("state") == "filled":
                leg_res[missing_coin].update(r_ioc)
                leg_res[missing_coin]["is_maker"] = False
                self.state["ioc_hedge_completions"] += 1
            else:
                # Hedge leg failed -> immediately flatten the orphan filled leg so account stays flat!
                orphan_coin = filled_legs[0]
                orphan_buy = not bool(leg_res[orphan_coin]["is_buy"])
                o_bbo = _extract_bbo(self.testnet_info.l2_book(orphan_coin)) or bbo_map[orphan_coin]
                o_px = o_bbo["best_ask"] * 1.004 if orphan_buy else o_bbo["best_bid"] * 0.996
                o_sz = float(leg_res[orphan_coin].get("filled_sz") or 0.0)
                if o_sz > 0.0:
                    self._submit_leg_order(
                        executor,
                        coin=orphan_coin,
                        is_buy=orphan_buy,
                        px=o_px,
                        sz=o_sz,
                        tif="Ioc",
                        reduce_only=True,
                        cloid=HyperliquidExecutor.deterministic_cloid(slot_id, orphan_coin, "X", role="orphan_unwind"),
                        position_abs_sz=o_sz,
                    )
                self._record_error("anti_legging_unwind", f"{slot_id} hedge failed on {missing_coin}: {r_ioc.get('error')}")
                return {"executed": False, "reason": f"hedge_failed_orphan_unwound:{missing_coin}"}

        # Both legs filled cleanly!
        legs_out: dict[str, dict[str, Any]] = {}
        entry_fees = 0.0
        for c in (long_coin, short_coin):
            r = leg_res[c]
            signed_sz = float(r["filled_sz"]) if r["is_buy"] else -float(r["filled_sz"])
            avg_px = float(r["avg_px"])
            is_maker = bool(r.get("is_maker", True))
            fee = abs(signed_sz * avg_px) * self.fee_schedule.effective_rate(is_spot=False, is_maker=is_maker)
            entry_fees += fee
            legs_out[c] = {
                "signed_sz": signed_sz,
                "entry_px": avg_px,
                "is_maker": is_maker,
                "entry_fee_usd": round(fee, 6),
            }
        self.state["testnet_slots_opened"] += 1
        return {"executed": True, "legs": legs_out, "entry_fees_usd": round(entry_fees, 6)}

    def _execute_testnet_entry_basket(
        self,
        executor: HyperliquidExecutor,
        *,
        slot_id: str,
        target_weights: Mapping[str, float],
        slot_notional_usd: float,
        strict_alo_only: bool = True,
    ) -> dict[str, Any]:
        """Maker-first Alo multi-leg basket entry (used by idle-cash positive-funding carry overlay)."""
        assert self._testnet_specs is not None
        norm_sum = math.fsum(abs(float(w)) for w in target_weights.values())
        if norm_sum <= 1e-12:
            return {"executed": False, "reason": "zero_basket_weights"}
        norm_w = {str(c): float(w) / norm_sum for c, w in target_weights.items() if abs(float(w)) > 1e-9}
        coins = sorted(norm_w.keys())
        if len(coins) < 2:
            return {"executed": False, "reason": "fewer_than_2_legs"}

        for c in coins:
            try:
                sp = self._testnet_specs.get_spec(c)
                if sp.is_delisted or sp.only_isolated:
                    self.state["testnet_skipped_unlisted"] += 1
                    return {"executed": False, "reason": f"unlisted_or_isolated_on_testnet:{c}"}
            except KeyError:
                self.state["testnet_skipped_unlisted"] += 1
                return {"executed": False, "reason": f"unlisted_on_testnet:{c}"}

        bbo_map: dict[str, dict[str, float]] = {}
        for c in coins:
            bbo = _extract_bbo(self.testnet_info.l2_book(c))
            if bbo is None:
                return {"executed": False, "reason": f"missing_testnet_book:{c}"}
            if bbo["spread_bps"] > float(self.cfg.max_testnet_spread_bps):
                self.state["testnet_skipped_wide_spread"] += 1
                return {"executed": False, "reason": f"wide_testnet_spread:{c}:{bbo['spread_bps']:.1f}bps"}
            bbo_map[c] = bbo

        pre_pos = self._snapshot_testnet_positions()
        leg_res: dict[str, dict[str, Any]] = {}
        for c in coins:
            w = norm_w[c]
            is_buy = w > 0.0
            px = bbo_map[c]["best_bid"] if is_buy else bbo_map[c]["best_ask"]
            leg_ntl = abs(w) * float(slot_notional_usd)
            sz = leg_ntl / max(1e-9, px)
            cloid = HyperliquidExecutor.deterministic_cloid(slot_id, c, "B" if is_buy else "A", role="carry_alo")
            r = self._submit_leg_order(
                executor, coin=c, is_buy=is_buy, px=px, sz=sz, tif="Alo", reduce_only=False, cloid=cloid
            )
            leg_res[c] = {**r, "is_buy": is_buy, "target_sz": sz, "cloid": cloid}

        resting = [c for c, r in leg_res.items() if r.get("ok") and r.get("state") == "resting"]
        if resting and self.cfg.alo_entry_wait_sec > 0.0:
            self._sleep(float(self.cfg.alo_entry_wait_sec))
            try:
                oo = self.testnet_info.open_orders(self.account_address)
                open_oids = {int(o["oid"]) for o in (oo or []) if isinstance(o, Mapping) and o.get("oid") is not None}
            except Exception:
                open_oids = set()
            for c in resting:
                oid = int(leg_res[c].get("oid") or 0)
                if oid and oid not in open_oids:
                    leg_res[c]["state"] = "filled"
                    leg_res[c]["filled_sz"] = float(
                        quantize_size(leg_res[c]["target_sz"], self._testnet_specs.get_spec(c).sz_decimals)
                    )
                    self.state["alo_orders_filled"] += 1

        filled = [c for c, r in leg_res.items() if r.get("ok") and r.get("state") == "filled"]
        unfilled = [c for c in coins if c not in filled]
        cancels = [(c, int(leg_res[c]["oid"])) for c in unfilled if leg_res[c].get("state") == "resting" and leg_res[c].get("oid")]
        if cancels:
            try:
                executor.exchange_client.cancel_by_oid(cancels)
                self.state["alo_orders_canceled"] += len(cancels)
            except Exception as exc:
                self._record_error("cancel_carry_alo", str(exc))

        if len(filled) == 0:
            unw = self._unwind_partial_orphans(
                executor, slot_id=slot_id, coins=coins, pre_pos=pre_pos, bbo_map=bbo_map
            )
            self.state["testnet_missed_alo_pairs"] += 1
            rsn = "carry_alo_unfilled_partial_unwound" if unw > 0 else "carry_alo_unfilled_canceled"
            return {"executed": False, "reason": rsn}

        # If partially filled: complete missing legs via bounded Ioc unless strict_alo_only unwinds orphans
        if len(unfilled) > 0:
            all_hedged = True
            if strict_alo_only:
                # For carry overlay, complete hedge via Ioc ONLY if >= 50% legs filled; otherwise cleanly unwind
                if len(filled) * 2 < len(coins):
                    all_hedged = False
            if all_hedged:
                for mc in unfilled:
                    ib = bool(leg_res[mc]["is_buy"])
                    bn = _extract_bbo(self.testnet_info.l2_book(mc)) or bbo_map[mc]
                    spx = bn["best_ask"] * 1.003 if ib else bn["best_bid"] * 0.997
                    ri = self._submit_leg_order(
                        executor, coin=mc, is_buy=ib, px=spx, sz=leg_res[mc]["target_sz"],
                        tif="Ioc", reduce_only=False,
                        cloid=HyperliquidExecutor.deterministic_cloid(slot_id, mc, "B" if ib else "A", role="carry_ioc"),
                    )
                    if ri.get("ok") and ri.get("state") == "filled":
                        leg_res[mc].update(ri)
                        leg_res[mc]["is_maker"] = False
                        self.state["ioc_hedge_completions"] += 1
                    else:
                        all_hedged = False
                        break
            if not all_hedged:
                for oc in filled:
                    ob = not bool(leg_res[oc]["is_buy"])
                    obbo = _extract_bbo(self.testnet_info.l2_book(oc)) or bbo_map[oc]
                    opx = obbo["best_ask"] * 1.004 if ob else obbo["best_bid"] * 0.996
                    osz = float(leg_res[oc].get("filled_sz") or 0.0)
                    if osz > 0.0:
                        self._submit_leg_order(
                            executor, coin=oc, is_buy=ob, px=opx, sz=osz, tif="Ioc", reduce_only=True,
                            cloid=HyperliquidExecutor.deterministic_cloid(slot_id, oc, "X", role="carry_unw"),
                            position_abs_sz=osz,
                        )
                return {"executed": False, "reason": "carry_partial_alo_unwound"}

        legs_out: dict[str, dict[str, Any]] = {}
        entry_fees = 0.0
        for c in coins:
            r = leg_res[c]
            ssz = float(r["filled_sz"]) if r["is_buy"] else -float(r["filled_sz"])
            apx = float(r["avg_px"])
            im = bool(r.get("is_maker", True))
            fee = abs(ssz * apx) * self.fee_schedule.effective_rate(is_spot=False, is_maker=im)
            entry_fees += fee
            legs_out[c] = {"signed_sz": ssz, "entry_px": apx, "is_maker": im, "entry_fee_usd": round(fee, 6)}
        self.state["testnet_slots_opened"] += 1
        return {"executed": True, "legs": legs_out, "entry_fees_usd": round(entry_fees, 6)}

    def _execute_testnet_exit_slot(
        self,
        executor: HyperliquidExecutor,
        slot: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Close an open Testnet slot cleanly via reduce_only Alo with bounded Ioc sweep fallback."""
        assert self._testnet_specs is not None
        live_legs = slot.get("testnet_legs") or {}
        if not live_legs:
            return {"closed": False, "realized_pnl_usd": 0.0, "exit_fees_usd": 0.0}

        slot_id = str(slot["slot_id"])
        realized_pnl = 0.0
        exit_fees = 0.0
        leg_details: dict[str, dict[str, Any]] = {}
        resting: list[tuple[str, int, bool, float, float]] = []

        # Step 1: Attempt passive post-only Alo reduce_only exit at BBO
        for coin, info in live_legs.items():
            signed_sz = float(info["signed_sz"])
            if abs(signed_sz) <= 1e-12:
                continue
            is_buy = signed_sz < 0.0
            bbo = _extract_bbo(self.testnet_info.l2_book(coin))
            if bbo is None:
                continue
            px = bbo["best_bid"] if is_buy else bbo["best_ask"]
            cloid = HyperliquidExecutor.deterministic_cloid(slot_id, coin, "B" if is_buy else "A", role="exit_alo")
            r = self._submit_leg_order(
                executor,
                coin=coin,
                is_buy=is_buy,
                px=px,
                sz=abs(signed_sz),
                tif="Alo",
                reduce_only=True,
                cloid=cloid,
                position_abs_sz=abs(signed_sz),
            )
            if r.get("ok") and r.get("state") == "filled":
                avg_px = float(r["avg_px"])
                fee = abs(signed_sz * avg_px) * self.fee_schedule.effective_rate(is_spot=False, is_maker=True)
                pnl = signed_sz * (avg_px - float(info["entry_px"])) - fee - float(info.get("entry_fee_usd", 0.0))
                realized_pnl += pnl
                exit_fees += fee
                leg_details[coin] = {"exit_px": avg_px, "is_maker": True, "pnl_usd": round(pnl, 6)}
            elif r.get("ok") and r.get("state") == "resting":
                resting.append((coin, int(r["oid"]), is_buy, signed_sz, float(info["entry_px"])))
            else:
                resting.append((coin, 0, is_buy, signed_sz, float(info["entry_px"])))

        # Wait brief TTL then sweep any remaining open exit legs via reduce_only Ioc
        if resting and self.cfg.alo_exit_wait_sec > 0.0:
            self._sleep(float(self.cfg.alo_exit_wait_sec))
        if resting:
            try:
                oo = self.testnet_info.open_orders(self.account_address)
                open_oids = {int(o["oid"]) for o in (oo or []) if isinstance(o, Mapping) and o.get("oid") is not None}
            except Exception:
                open_oids = set()
            to_cancel = [(c, oid) for c, oid, _, _, _ in resting if oid and oid in open_oids]
            if to_cancel:
                try:
                    executor.exchange_client.cancel_by_oid(to_cancel)
                    self.state["alo_orders_canceled"] += len(to_cancel)
                except Exception as exc:
                    self._record_error("cancel_exit_alo", str(exc))

            for coin, oid, is_buy, signed_sz, entry_px in resting:
                if oid and oid not in open_oids:
                    # Filled passively while waiting
                    bbo = _extract_bbo(self.testnet_info.l2_book(coin))
                    est_px = (bbo["best_bid"] if is_buy else bbo["best_ask"]) if bbo else entry_px
                    fee = abs(signed_sz * est_px) * self.fee_schedule.effective_rate(is_spot=False, is_maker=True)
                    pnl = signed_sz * (est_px - entry_px) - fee - float(live_legs[coin].get("entry_fee_usd", 0.0))
                    realized_pnl += pnl
                    exit_fees += fee
                    self.state["alo_orders_filled"] += 1
                    leg_details[coin] = {"exit_px": est_px, "is_maker": True, "pnl_usd": round(pnl, 6)}
                else:
                    # Marketable Ioc reduce_only sweep to guarantee flat closure
                    bbo = _extract_bbo(self.testnet_info.l2_book(coin))
                    ref = (bbo["best_ask"] * 1.003 if is_buy else bbo["best_bid"] * 0.997) if bbo else entry_px
                    cloid_i = HyperliquidExecutor.deterministic_cloid(slot_id, coin, "B" if is_buy else "A", role="exit_ioc")
                    r_i = self._submit_leg_order(
                        executor,
                        coin=coin,
                        is_buy=is_buy,
                        px=ref,
                        sz=abs(signed_sz),
                        tif="Ioc",
                        reduce_only=True,
                        cloid=cloid_i,
                        position_abs_sz=abs(signed_sz),
                    )
                    if r_i.get("ok") and r_i.get("state") == "filled":
                        avg_px = float(r_i["avg_px"])
                        fee = abs(signed_sz * avg_px) * self.fee_schedule.effective_rate(is_spot=False, is_maker=False)
                        pnl = signed_sz * (avg_px - entry_px) - fee - float(live_legs[coin].get("entry_fee_usd", 0.0))
                        realized_pnl += pnl
                        exit_fees += fee
                        self.state["ioc_exit_sweeps"] += 1
                        leg_details[coin] = {"exit_px": avg_px, "is_maker": False, "pnl_usd": round(pnl, 6)}
                    else:
                        self._record_error("exit_ioc_failed", f"{slot_id} {coin}: {r_i.get('error')}")

        self.state["testnet_slots_closed"] += 1
        return {
            "closed": True,
            "realized_pnl_usd": round(realized_pnl, 6),
            "exit_fees_usd": round(exit_fees, 6),
            "legs": leg_details,
        }

    def render_status_markdown(self) -> None:
        st = self.state
        alo_placed = int(st.get("alo_orders_placed") or 0)
        alo_filled = int(st.get("alo_orders_filled") or 0)
        ioc_comps = int(st.get("ioc_hedge_completions") or 0)
        tot_fills = alo_filled + ioc_comps + int(st.get("ioc_exit_sweeps") or 0)
        maker_ratio = (alo_filled / float(tot_fills) * 100.0) if tot_fills > 0 else 0.0

        eq0 = st.get("starting_unified_equity_usd")
        eq_now = st.get("current_unified_equity_usd")
        eq_delta = (float(eq_now) - float(eq0)) if (eq0 is not None and eq_now is not None) else 0.0

        lines = [
            f"# Phase 5 Leveraged Forward Shadow + Testnet Soak Status (`1h` `{self.cfg.sleeve_id}`)",
            "",
            f"- **Started (UTC):** `{st.get('started_at_utc')}` | **Last Cycle (UTC):** `{st.get('last_cycle_utc')}`",
            f"- **Latest Closed `1h` Bar Processed:** `{_fmt_utc(int(st.get('last_processed_bar_ts_ms') or 0))}`",
            f"- **Execution Mode:** `{'live_testnet' if self.execute_testnet else 'shadow_only'}` | **Target Max Gross Leverage:** `{self.cfg.target_leverage:.1f}x` (`{self.cfg.max_slots}` cascade slots) | **Idle-Cash Carry Overlay:** `{self.cfg.enable_idle_carry_overlay}` (`{self.cfg.carry_slot_equity_frac*100:.0f}%` eq) | **Mainnet Lock:** `live_trading_enabled: false` (`0` Mainnet orders)",
            "",
            "## Live Forward Scorecard",
            "",
            "| Metric | Value |",
            "|---|---:|",
            f"| Cycles Completed / `1h` Bars Processed | `{st['cycles_completed']}` / `{st['bars_processed']}` |",
            f"| Cascade Signals Detected | `{st['signals_detected']}` |",
            f"| Shadow Slots Opened / Closed | `{st['shadow_slots_opened']}` / `{st['shadow_slots_closed']}` |",
            f"| Testnet Slots Opened / Closed | `{st['testnet_slots_opened']}` / `{st['testnet_slots_closed']}` |",
            f"| Testnet Skipped (Unlisted / Wide Spread / Missed Alo) | `{st['testnet_skipped_unlisted']}` / `{st['testnet_skipped_wide_spread']}` / `{st['testnet_missed_alo_pairs']}` |",
            f"| `Alo` Placed / Filled / Canceled | `{alo_placed}` / `{alo_filled}` / `{st['alo_orders_canceled']}` |",
            f"| Anti-Legging `Ioc` Hedge Completions / Exit Sweeps | `{ioc_comps}` / `{st['ioc_exit_sweeps']}` |",
            f"| Realized Maker Fill Share | `{maker_ratio:.1f}%` |",
            f"| Unified Testnet Equity (Start -> Now, Delta) | `${eq0 if eq0 is not None else 0.0:.2f}` -> `${eq_now if eq_now is not None else 0.0:.2f}` (`${eq_delta:+.4f}`) |",
            f"| Max Unified Equity Drawdown | `{float(st['max_drawdown_pct']):.2f}%` |",
            f"| Realized Shadow Net PnL (Fees / Funding) | `${float(st['realized_shadow_pnl_usd']):+.4f}` (`${float(st['realized_shadow_fees_usd']):.4f}` / `${float(st['realized_shadow_funding_usd']):+.4f}`) |",
            f"| Virtual Compounding Shadow Equity (Start -> Now, Max DD) | `${float(st.get('shadow_starting_equity_usd') or self.cfg.shadow_equity_usd):.2f}` -> `${float(st.get('shadow_virtual_equity_usd') or self.cfg.shadow_equity_usd):.2f}` (`{float(st.get('shadow_max_drawdown_pct') or 0.0):.2f}%` DD) |",
            f"| Realized Testnet Net PnL (Fees) | `${float(st['realized_testnet_pnl_usd']):+.4f}` (`${float(st['realized_testnet_fees_usd']):.4f}`) |",
            f"| Currently Open Slots | `{len(st.get('open_slots') or [])}` / `{self.cfg.max_slots}` |",
            "",
        ]
        tracks = st.get("compounding_tracks") or {}
        if tracks:
            lines.extend([
                "## Live Mainnet Shadow Compounding Tracks ($100 / $250 / $600 Pilot Sizes)",
                "",
                "| Pilot Start ($) | Live Compounded Equity ($) | Net ROI (%) | Max DD (%) |",
                "|---:|---:|---:|---:|",
            ])
            for tier_k in ("100", "250", "600"):
                tr_v = tracks.get(tier_k)
                if tr_v:
                    lines.append(
                        f"| `${float(tr_v['start']):.0f}` | `${float(tr_v['equity']):.2f}` | `{float(tr_v['roi_pct']):+.2f}%` | `{float(tr_v['max_dd_pct']):.2f}%` |"
                    )
            lines.append("")
        open_slots = st.get("open_slots") or []
        if open_slots:
            lines.extend([
                "## Currently Open Slots",
                "",
                "| Slot ID | Pair | Long / Short | Entry Bar (UTC) | Expire Bar (UTC) | Shadow Ntl ($) | Testnet Live |",
                "|---|---|---|---|---|---:|---|",
            ])
            for s in open_slots:
                lines.append(
                    f"| `{s['slot_id']}` | `{s['pair_id']}` | `+{s['long_coin']} / -{s['short_coin']}` | "
                    f"`{_fmt_utc(s['entry_bar_ts_ms'])}` | `{_fmt_utc(s['expire_bar_ts_ms'])}` | "
                    f"{float(s['slot_notional_usd']):.2f} | `{bool(s.get('testnet_live'))}` |"
                )
            lines.append("")

        closed = (st.get("closed_trades") or [])[-15:]
        if closed:
            lines.extend([
                "## Recent Closed Forward Trades (Last 15)",
                "",
                "| Slot ID | Pair | Entry -> Exit (UTC) | Shadow Net ($) | Testnet Net ($) | Mode |",
                "|---|---|---|---:|---:|---|",
            ])
            for c in closed:
                lines.append(
                    f"| `{c['slot_id']}` | `{c['pair_id']}` | `{_fmt_utc(c['entry_bar_ts_ms'])}` -> `{_fmt_utc(c['exit_bar_ts_ms'])}` | "
                    f"{float(c['shadow_net_pnl_usd']):+.4f} | {float(c['testnet_net_pnl_usd']):+.4f} | `{c['mode']}` |"
                )
            lines.append("")

        out_md = Path(self.cfg.status_markdown)
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text("\n".join(lines), encoding="utf-8")

    def run_cycle(self) -> dict[str, Any]:
        """Run one deterministic hourly check/execution cycle (crash-safe & idempotent)."""
        now_ms = int(time.time() * 1000)
        halted, halt_reason = self.is_halted()

        # 1) Query live Testnet unified equity (read-only)
        eq_snap: Optional[UnifiedEquitySnapshot] = None
        unified_eq = 0.0
        if self.account_address:
            try:
                eq_snap = fetch_unified_account_equity(self.testnet_info, self.account_address)
                unified_eq = float(eq_snap.unified_equity_usd)
                if self.state["starting_unified_equity_usd"] is None and unified_eq > 0.0:
                    self.state["starting_unified_equity_usd"] = round(unified_eq, 6)
                self.state["current_unified_equity_usd"] = round(unified_eq, 6)
                pk = max(float(self.state.get("peak_unified_equity_usd") or 0.0), unified_eq)
                self.state["peak_unified_equity_usd"] = round(pk, 6)
                if pk > 0.0:
                    dd = ((pk - unified_eq) / pk) * 100.0
                    self.state["max_drawdown_pct"] = round(max(float(self.state.get("max_drawdown_pct") or 0.0), dd), 4)
            except Exception as exc:
                self._record_error("unified_equity_fetch", str(exc))

        # 2) Fetch closed 1h Mainnet panel & compute exact causal signals
        aligned, mainnet_specs, as_of_ms, live_funding = fetch_hourly_signal_panel(
            self.mainnet_info,
            top_coins=self.cfg.top_coins,
            lookback_bars=self.cfg.lookback_bars,
            min_24h_vol_usd=self.cfg.min_24h_vol_usd,
        )
        if not aligned:
            self._record_error("mainnet_panel_empty", "Could not build aligned 1h Mainnet panel")
            self._save_state()
            return {"status": "ERROR", "reason": "mainnet_panel_empty"}

        sample_coin = sorted(aligned.keys())[0]
        latest_bar_ts = int(aligned[sample_coin][-1].ts_ms)
        latest_close_map = {c: float(bars[-1].close) for c, bars in aligned.items()}
        is_new_bar = latest_bar_ts > int(self.state.get("last_processed_bar_ts_ms") or 0)

        executor = self._ensure_testnet_specs_and_executor(unified_eq)

        # 3) Close any open slots whose hold window has expired (ALWAYS runs even if halted!)
        # Also evaluate active carry target when idle-cash carry overlay is enabled
        active_carry_target: Optional[Any] = None
        if self.cfg.enable_idle_carry_overlay:
            try:
                carry_sigs = phase3_sleeves.generate_sleeve_signals(
                    "p3_beta_neutral_funding_carry",
                    aligned,
                    as_of_ts_ms=as_of_ms,
                    specs=mainnet_specs,
                    fee_schedule=self.fee_schedule,
                    interval="1h",
                    max_coins=self.cfg.top_coins,
                    warmup_bars=24,
                    refit_stride=12,
                )
                for csig in sorted(carry_sigs, key=lambda s: int(s.ts_ms)):
                    if any(abs(float(w)) > 1e-9 for w in csig.target_weights):
                        active_carry_target = csig
                    else:
                        active_carry_target = None
            except Exception as exc:
                self._record_error("carry_overlay_scan", str(exc))

        remaining_slots: list[dict[str, Any]] = []
        closed_this_cycle: list[dict[str, Any]] = []
        used_coins: set[str] = set()
        for slot in list(self.state.get("open_slots") or []):
            is_carry = str(slot.get("slot_type", "cascade")) == "carry_overlay"
            carry_exit_early = False
            if is_carry and self.cfg.enable_idle_carry_overlay:
                raw_cw = slot.get("target_weights") or {}
                cw_tot = math.fsum(abs(float(v)) for v in raw_cw.values()) or 1.0
                norm_cw = {str(k): float(v) / cw_tot for k, v in raw_cw.items() if abs(float(v)) > 1e-9}
                cur_carry_bps = _basket_live_carry_spread_bps_hr(norm_cw, live_funding)
                slot["last_live_carry_bps_hr"] = round(cur_carry_bps, 4)
                if cur_carry_bps < float(self.cfg.carry_exit_live_bps_hr):
                    slot["low_carry_streak"] = int(slot.get("low_carry_streak") or 0) + (1 if is_new_bar else 0)
                else:
                    slot["low_carry_streak"] = 0
                held_ms = max(0, latest_bar_ts - int(slot.get("entry_bar_ts_ms") or latest_bar_ts))
                min_hold_ms = int(self.cfg.carry_min_hold_hours) * _HOUR_MS
                # Never churn on rolling 168h-window pair_id flicker!
                # Exit early ONLY if live funding carry stays below hysteresis floor for >= 2 bars
                # OR after carry_min_hold_hours if the carry regime turned completely flat.
                if int(slot.get("low_carry_streak") or 0) >= 2:
                    carry_exit_early = True
                elif held_ms >= min_hold_ms and active_carry_target is None and cur_carry_bps < float(self.cfg.carry_min_entry_live_bps_hr):
                    carry_exit_early = True
            if latest_bar_ts >= int(slot["expire_bar_ts_ms"]) or carry_exit_early:
                ntl = float(slot["slot_notional_usd"])
                w_dict: dict[str, float]
                if isinstance(slot.get("target_weights"), Mapping) and slot["target_weights"]:
                    raw_w = {str(k): float(v) for k, v in slot["target_weights"].items() if abs(float(v)) > 1e-9}
                    w_tot = math.fsum(abs(v) for v in raw_w.values()) or 1.0
                    w_dict = {k: v / w_tot for k, v in raw_w.items()}
                else:
                    lc, sc = str(slot["long_coin"]), str(slot["short_coin"])
                    w_dict = {lc: 0.5, sc: -0.5}

                sh_gross = 0.0
                sh_fund = 0.0
                for c_leg, w_val in w_dict.items():
                    leg_ntl = abs(w_val) * ntl
                    w_sign = 1.0 if w_val > 0.0 else -1.0
                    en_px = float((slot.get("shadow_entry_px") or {}).get(c_leg, latest_close_map.get(c_leg, 1.0)))
                    ex_px = latest_close_map.get(c_leg, en_px)
                    sh_gross += w_sign * leg_ntl * ((ex_px - en_px) / max(1e-9, en_px))
                    if c_leg in aligned:
                        for b in aligned[c_leg]:
                            if int(slot["entry_bar_ts_ms"]) < int(b.ts_ms) <= latest_bar_ts:
                                sh_fund += -w_sign * leg_ntl * float(b.funding_rate)
                sh_fee = ntl * 2.0 * self.fee_schedule.effective_rate(is_spot=False, is_maker=True)
                sh_net = sh_gross - sh_fee + sh_fund

                t_net = 0.0
                t_fees = 0.0
                if slot.get("testnet_live") and executor is not None:
                    ex_res = self._execute_testnet_exit_slot(executor, slot)
                    t_net = float(ex_res.get("realized_pnl_usd", 0.0))
                    t_fees = float(ex_res.get("exit_fees_usd", 0.0)) + float(slot.get("testnet_entry_fees_usd", 0.0))

                self.state["shadow_slots_closed"] += 1
                self.state["realized_shadow_pnl_usd"] = round(float(self.state["realized_shadow_pnl_usd"]) + sh_net, 6)
                self.state["realized_shadow_fees_usd"] = round(float(self.state["realized_shadow_fees_usd"]) + sh_fee, 6)
                self.state["realized_shadow_funding_usd"] = round(float(self.state["realized_shadow_funding_usd"]) + sh_fund, 6)
                self.state["realized_testnet_pnl_usd"] = round(float(self.state["realized_testnet_pnl_usd"]) + t_net, 6)
                self.state["realized_testnet_fees_usd"] = round(float(self.state["realized_testnet_fees_usd"]) + t_fees, 6)

                # Update live compounding Mainnet shadow equity & $100 / $250 / $600 pilot tracks
                eq_at_entry = float(slot.get("sizing_equity_usd") or self.state.get("shadow_virtual_equity_usd") or self.cfg.shadow_equity_usd)
                ret_on_eq = sh_net / max(1.0, eq_at_entry)
                cur_v_eq = max(0.0, float(self.state.get("shadow_virtual_equity_usd") or self.cfg.shadow_equity_usd) + sh_net)
                pk_v_eq = max(float(self.state.get("shadow_peak_equity_usd") or self.cfg.shadow_equity_usd), cur_v_eq)
                dd_v = ((pk_v_eq - cur_v_eq) / max(1e-12, pk_v_eq)) * 100.0
                self.state["shadow_virtual_equity_usd"] = round(cur_v_eq, 6)
                self.state["shadow_peak_equity_usd"] = round(pk_v_eq, 6)
                self.state["shadow_max_drawdown_pct"] = round(max(float(self.state.get("shadow_max_drawdown_pct") or 0.0), dd_v), 4)
                tracks = self.state.get("compounding_tracks") or _default_compounding_tracks()
                _update_compounding_tracks(tracks, ret_on_eq)
                self.state["compounding_tracks"] = tracks

                rec = {
                    "slot_id": slot["slot_id"],
                    "pair_id": slot["pair_id"],
                    "slot_type": str(slot.get("slot_type", "cascade")),
                    "long_coin": str(slot.get("long_coin", "")),
                    "short_coin": str(slot.get("short_coin", "")),
                    "entry_bar_ts_ms": int(slot["entry_bar_ts_ms"]),
                    "exit_bar_ts_ms": latest_bar_ts,
                    "shadow_gross_pnl_usd": round(sh_gross, 6),
                    "shadow_fee_usd": round(sh_fee, 6),
                    "shadow_funding_usd": round(sh_fund, 6),
                    "shadow_net_pnl_usd": round(sh_net, 6),
                    "testnet_net_pnl_usd": round(t_net, 6),
                    "mode": "live_testnet" if slot.get("testnet_live") else "shadow_only",
                }
                self.state["closed_trades"].append(rec)
                closed_this_cycle.append(rec)
                if self.coordinator is not None:
                    self.coordinator.release_slot(str(slot["slot_id"]), realized_pnl_usd=sh_net, now_ms=now_ms)
                self.journal.append({"type": "PHASE3_SLOT_CLOSED", "ts_ms": now_ms, **rec})
            else:
                remaining_slots.append(slot)
                if isinstance(slot.get("target_weights"), Mapping) and slot["target_weights"]:
                    for c_leg in slot["target_weights"].keys():
                        used_coins.add(str(c_leg))
                else:
                    used_coins.add(str(slot["long_coin"]))
                    used_coins.add(str(slot["short_coin"]))
        self.state["open_slots"] = remaining_slots

        # 4) Scan for NEW causal signals ONLY when a new 1h bar has closed and not halted
        opened_this_cycle: list[dict[str, Any]] = []
        new_signals_at_latest: list[Any] = []
        sizing_eq = (
            unified_eq
            if (self.execute_testnet and unified_eq > 0.0)
            else float(self.state.get("shadow_virtual_equity_usd") or self.cfg.shadow_equity_usd)
        )
        if is_new_bar:
            self.state["bars_processed"] += 1
            all_sigs = phase3_sleeves.generate_sleeve_signals(
                self.cfg.sleeve_id,
                aligned,
                as_of_ts_ms=as_of_ms,
                specs=mainnet_specs,
                fee_schedule=self.fee_schedule,
                interval="1h",
                max_coins=self.cfg.top_coins,
                warmup_bars=24,
                refit_stride=12,
            )
            # Only act on fresh entry signals emitted on the exact latest closed bar!
            new_signals_at_latest = [
                s for s in all_sigs
                if int(s.ts_ms) == latest_bar_ts and any(abs(float(w)) > 1e-9 for w in s.target_weights)
            ]
            self.state["signals_detected"] += len(new_signals_at_latest)

            slot_ntl, sizing_ok, sizing_reason = compute_slot_pair_notional_usd(
                sizing_eq,
                target_leverage=self.cfg.target_leverage,
                n_slots=self.cfg.max_slots,
                reserve_cash_frac=self.cfg.reserve_cash_frac,
                max_leverage_cap=self.cfg.max_leverage_cap,
            )

            cascade_open_count = sum(
                1 for s in self.state["open_slots"] if str(s.get("slot_type", "cascade")) == "cascade"
            )
            if not halted and sizing_ok:
                for sig in new_signals_at_latest:
                    if cascade_open_count >= int(self.cfg.max_slots):
                        break
                    if len(sig.legs) != 2:
                        continue
                    w_map = dict(zip(sig.legs, sig.target_weights))
                    longs = [c for c, w in w_map.items() if float(w) > 0.0]
                    shorts = [c for c, w in w_map.items() if float(w) < 0.0]
                    if len(longs) != 1 or len(shorts) != 1:
                        continue
                    lc, sc = longs[0], shorts[0]
                    if lc in used_coins or sc in used_coins:
                        continue
                    slot_id = f"p3s-{latest_bar_ts}-{lc}-{sc}"
                    if self.coordinator is not None:
                        alloc = self.coordinator.request_slot_allocation(
                            engine_id="engine1_hourly",
                            slot_id=slot_id,
                            slot_type="cascade",
                            target_weights={lc: 0.5, sc: -0.5},
                            requested_notional_usd=slot_ntl,
                            equity_usd=sizing_eq,
                            now_ms=now_ms,
                        )
                        if not alloc.approved:
                            continue
                    t_res: dict[str, Any] = {"executed": False, "reason": "shadow_only"}
                    if executor is not None:
                        t_res = self._execute_testnet_entry_pair(
                            executor,
                            slot_id=slot_id,
                            long_coin=lc,
                            short_coin=sc,
                            slot_notional_usd=slot_ntl,
                        )
                    slot_obj = {
                        "slot_id": slot_id,
                        "slot_type": "cascade",
                        "pair_id": str(sig.pair_id),
                        "long_coin": lc,
                        "short_coin": sc,
                        "target_weights": {lc: 0.5, sc: -0.5},
                        "entry_bar_ts_ms": latest_bar_ts,
                        "expire_bar_ts_ms": latest_bar_ts + int(self.cfg.hold_hours) * _HOUR_MS,
                        "slot_notional_usd": slot_ntl,
                        "sizing_equity_usd": round(sizing_eq, 6),
                        "zscore": round(float(sig.zscore), 3),
                        "expected_edge_bps": round(float(sig.expected_edge_bps), 2),
                        "shadow_entry_px": {
                            lc: latest_close_map[lc],
                            sc: latest_close_map[sc],
                        },
                        "testnet_live": bool(t_res.get("executed")),
                        "testnet_status": str(t_res.get("reason", "filled")),
                        "testnet_legs": t_res.get("legs") or {},
                        "testnet_entry_fees_usd": float(t_res.get("entry_fees_usd", 0.0)),
                    }
                    self.state["open_slots"].append(slot_obj)
                    self.state["shadow_slots_opened"] += 1
                    cascade_open_count += 1
                    used_coins.add(lc)
                    used_coins.add(sc)
                    opened_this_cycle.append(slot_obj)
                    self.journal.append({
                        "type": "PHASE3_SLOT_OPENED",
                        "ts_ms": now_ms,
                        "slot_id": slot_id,
                        "slot_type": "cascade",
                        "pair_id": str(sig.pair_id),
                        "long_coin": lc,
                        "short_coin": sc,
                        "slot_notional_usd": slot_ntl,
                        "testnet_live": bool(t_res.get("executed")),
                        "testnet_status": str(t_res.get("reason", "filled")),
                    })

            self.state["last_processed_bar_ts_ms"] = latest_bar_ts

        # 5) Optional Idle-Cash Positive-Funding Carry Overlay (1 dedicated slot when cascade slots have spare capacity)
        if self.cfg.enable_idle_carry_overlay and not halted and active_carry_target is not None:
            has_carry = any(str(s.get("slot_type", "cascade")) == "carry_overlay" for s in self.state["open_slots"])
            cascade_open_now = sum(1 for s in self.state["open_slots"] if str(s.get("slot_type", "cascade")) == "cascade")
            if not has_carry and cascade_open_now < int(self.cfg.max_slots):
                raw_w = {
                    str(c): float(w)
                    for c, w in zip(active_carry_target.legs, active_carry_target.target_weights)
                    if abs(float(w)) > 1e-9
                }
                # Sanity guard: filter out low-leverage (< 5x) or extreme manipulated funding (> 15 bps/hr) coins
                safe_basket = True
                for c_leg in raw_w.keys():
                    if c_leg in used_coins or c_leg not in latest_close_map:
                        safe_basket = False
                        break
                    try:
                        sp_m = mainnet_specs.get_spec(c_leg)
                        if int(sp_m.max_leverage) < int(self.cfg.carry_min_max_leverage):
                            safe_basket = False
                            break
                    except KeyError:
                        safe_basket = False
                        break
                    if abs(float(live_funding.get(c_leg, 0.0)) * 10_000.0) > float(self.cfg.carry_max_abs_funding_bps_hr):
                        safe_basket = False
                        break
                    # Require every long carry leg to STILL have negative live funding (prevents stale trailing entry)
                    if float(raw_w[c_leg]) > 0.0 and float(live_funding.get(c_leg, 0.0)) >= 0.0:
                        safe_basket = False
                        break

                w_tot = math.fsum(abs(v) for v in raw_w.values())
                carry_ntl = round(sizing_eq * float(self.cfg.carry_slot_equity_frac), 2)
                norm_preview = {k: v / w_tot for k, v in raw_w.items()} if w_tot > 1e-9 else {}
                live_carry_bps = _basket_live_carry_spread_bps_hr(norm_preview, live_funding) if norm_preview else 0.0
                if live_carry_bps < float(self.cfg.carry_min_entry_live_bps_hr):
                    safe_basket = False
                min_leg_ok = bool(
                    w_tot > 1e-9
                    and all((abs(v) / w_tot) * carry_ntl >= 11.5 for v in raw_w.values())
                )
                if safe_basket and min_leg_ok:
                    norm_w = {k: round(v / w_tot, 6) for k, v in raw_w.items()}
                    longs_c = [k for k, v in norm_w.items() if v > 0.0]
                    shorts_c = [k for k, v in norm_w.items() if v < 0.0]
                    slot_id = f"p5c-{latest_bar_ts}-{active_carry_target.pair_id}"
                    if self.coordinator is not None:
                        alloc_c = self.coordinator.request_slot_allocation(
                            engine_id="engine1_hourly",
                            slot_id=slot_id,
                            slot_type="carry_overlay",
                            target_weights=norm_w,
                            requested_notional_usd=carry_ntl,
                            equity_usd=sizing_eq,
                            now_ms=now_ms,
                        )
                        if not alloc_c.approved:
                            safe_basket = False
                if safe_basket and min_leg_ok:
                    t_res = {"executed": False, "reason": "shadow_only"}
                    if executor is not None:
                        t_res = self._execute_testnet_entry_basket(
                            executor,
                            slot_id=slot_id,
                            target_weights=norm_w,
                            slot_notional_usd=carry_ntl,
                            strict_alo_only=True,
                        )
                    slot_obj = {
                        "slot_id": slot_id,
                        "slot_type": "carry_overlay",
                        "pair_id": str(active_carry_target.pair_id),
                        "long_coin": ",".join(longs_c),
                        "short_coin": ",".join(shorts_c),
                        "target_weights": norm_w,
                        "entry_bar_ts_ms": latest_bar_ts,
                        "expire_bar_ts_ms": latest_bar_ts + int(self.cfg.carry_hold_hours) * _HOUR_MS,
                        "slot_notional_usd": carry_ntl,
                        "sizing_equity_usd": round(sizing_eq, 6),
                        "zscore": round(float(active_carry_target.zscore), 3),
                        "expected_edge_bps": round(float(active_carry_target.expected_edge_bps), 2),
                        "shadow_entry_px": {c_leg: latest_close_map[c_leg] for c_leg in norm_w.keys()},
                        "testnet_live": bool(t_res.get("executed")),
                        "testnet_status": str(t_res.get("reason", "filled")),
                        "testnet_legs": t_res.get("legs") or {},
                        "testnet_entry_fees_usd": float(t_res.get("entry_fees_usd", 0.0)),
                    }
                    self.state["open_slots"].append(slot_obj)
                    self.state["shadow_slots_opened"] += 1
                    for c_leg in norm_w.keys():
                        used_coins.add(c_leg)
                    opened_this_cycle.append(slot_obj)
                    self.journal.append({
                        "type": "PHASE5_CARRY_SLOT_OPENED",
                        "ts_ms": now_ms,
                        "slot_id": slot_id,
                        "pair_id": str(active_carry_target.pair_id),
                        "target_weights": norm_w,
                        "slot_notional_usd": carry_ntl,
                        "testnet_live": bool(t_res.get("executed")),
                        "testnet_status": str(t_res.get("reason", "filled")),
                    })

        self.state["cycles_completed"] += 1
        self.state["last_cycle_utc"] = datetime.now(timezone.utc).isoformat()
        self.journal.append({
            "type": "PHASE3_CYCLE_HEARTBEAT",
            "ts_ms": now_ms,
            "latest_bar_ts_ms": latest_bar_ts,
            "is_new_bar": is_new_bar,
            "aligned_coins": len(aligned),
            "signals_at_latest": len(new_signals_at_latest),
            "opened": len(opened_this_cycle),
            "closed": len(closed_this_cycle),
            "open_slots": len(self.state["open_slots"]),
            "unified_equity_usd": unified_eq,
            "halted": halted,
        })
        self._save_state()

        scorecard = {
            "status": "HALTED" if halted else "OK",
            "halt_reason": halt_reason,
            "mode": "live_testnet" if self.execute_testnet else "shadow_only",
            "live_trading_enabled": False,
            "mainnet_read_only": True,
            "mainnet_exchange_calls": 0,
            "latest_bar_utc": _fmt_utc(latest_bar_ts),
            "aligned_coins": len(aligned),
            "is_new_bar": is_new_bar,
            "signals_at_latest": len(new_signals_at_latest),
            "opened_this_cycle": len(opened_this_cycle),
            "closed_this_cycle": len(closed_this_cycle),
            "unified_account": asdict(eq_snap) if eq_snap is not None else None,
            "state": self.state,
            "journal_head_hash": self.journal.head_hash(),
        }
        _atomic_write_json(Path(self.cfg.scorecard_json), scorecard)
        self.render_status_markdown()
        return scorecard

    def flatten_all_open_slots(self) -> dict[str, Any]:
        """Emergency flatten all tracked open Testnet slots and cancel any open Testnet orders."""
        eq_snap = fetch_unified_account_equity(self.testnet_info, self.account_address) if self.account_address else None
        unified_eq = eq_snap.unified_equity_usd if eq_snap is not None else 600.0
        executor = self._ensure_testnet_specs_and_executor(unified_eq)
        canceled = 0
        flattened = 0
        if executor is not None and self.account_address:
            try:
                oo = self.testnet_info.open_orders(self.account_address)
                pairs = [(str(o["coin"]), int(o["oid"])) for o in (oo or []) if isinstance(o, Mapping) and o.get("oid")]
                if pairs:
                    executor.exchange_client.cancel_by_oid(pairs)
                    canceled = len(pairs)
            except Exception as exc:
                self._record_error("flatten_cancel_oo", str(exc))
            for slot in list(self.state.get("open_slots") or []):
                if slot.get("testnet_live"):
                    self._execute_testnet_exit_slot(executor, slot)
                    flattened += 1
        self.state["open_slots"] = []
        self._save_state()
        self.render_status_markdown()
        return {"status": "FLATTENED", "canceled_orders": canceled, "flattened_slots": flattened}
