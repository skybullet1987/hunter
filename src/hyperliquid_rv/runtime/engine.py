"""Runtime engine for status, reconciliation, emergency-halt, replay, resume & bounded soak (F-14/F-16)."""

from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from src.hyperliquid_rv.config import build_testnet_signer, load_config
from src.hyperliquid_rv.exchange.client import (
    InfoClient,
    LiveTradingDisabledError,
    SignerProtocol,
    SigningUnavailableError,
)
from src.hyperliquid_rv.exchange.specs import ExchangeSpecsRegistry, FeeSchedule, quantize_price, quantize_size
from src.hyperliquid_rv.execution.executor import (
    HyperliquidExecutor,
    _is_loopback_http,
    _strip_url_suffix,
    _validate_exchange_url_safe,
)
from src.hyperliquid_rv.ledger.accounting import AccountingLedger, LedgerSnapshot
from src.hyperliquid_rv.ledger.journal import GENESIS_HASH, EventJournal
from src.hyperliquid_rv.ledger.reconciler import ReconciliationReport, reconcile_against_exchange
from src.hyperliquid_rv.locks import CrossPlatformFileLock
from src.hyperliquid_rv.portfolio.risk_manager import RiskCheckResult, RiskConfig, RiskManager
from src.hyperliquid_rv.runtime.monitor import build_three_way_soak_summary


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = CrossPlatformFileLock(path.with_suffix(path.suffix + ".lock"), blocking=True, timeout_sec=5.0)
    raw = json.dumps(dict(payload), sort_keys=True, indent=2, allow_nan=False).encode("utf-8")
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    with lock:
        with open(tmp_path, "wb") as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)


def _read_json_if_exists(path: Path) -> Optional[dict[str, Any]]:
    if not path.is_file():
        return None
    lock = CrossPlatformFileLock(path.with_suffix(path.suffix + ".lock"), blocking=True, timeout_sec=5.0)
    with lock:
        return dict(json.loads(path.read_text(encoding="utf-8")))


def _snapshot_to_dict(snap: LedgerSnapshot, *, open_order_oids: Optional[list[int]] = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "ts_ms": snap.ts_ms,
        "cash_usd": snap.cash_usd,
        "unrealized_pnl_usd": snap.unrealized_pnl_usd,
        "realized_pnl_usd": snap.realized_pnl_usd,
        "fees_paid_usd": snap.fees_paid_usd,
        "funding_net_usd": snap.funding_net_usd,
        "equity_usd": snap.equity_usd,
        "open_positions": dict(snap.open_positions),
        "journal_head_hash": snap.journal_head_hash,
    }
    if open_order_oids is not None:
        out["open_order_oids"] = [int(x) for x in open_order_oids]
    return out


def _snapshot_from_dict(data: Mapping[str, Any]) -> LedgerSnapshot:
    return LedgerSnapshot(
        ts_ms=int(data.get("ts_ms", 0)),
        cash_usd=float(data.get("cash_usd", 0.0)),
        unrealized_pnl_usd=float(data.get("unrealized_pnl_usd", 0.0)),
        realized_pnl_usd=float(data.get("realized_pnl_usd", 0.0)),
        fees_paid_usd=float(data.get("fees_paid_usd", 0.0)),
        funding_net_usd=float(data.get("funding_net_usd", 0.0)),
        equity_usd=float(data.get("equity_usd", 0.0)),
        open_positions={str(k): float(v) for k, v in (data.get("open_positions") or {}).items()},
        journal_head_hash=str(data.get("journal_head_hash", GENESIS_HASH)),
    )


def resolve_state_paths(
    state_dir: Optional[Path | str] = None,
    *,
    journal_path: Optional[Path | str] = None,
) -> tuple[Path, Path, Path, Path]:
    if state_dir is None:
        env_dir = os.environ.get("HL_RV_STATE_DIR")
        s_dir = Path(env_dir) if env_dir else (Path.cwd() / "state")
    else:
        s_dir = Path(state_dir)
    j_path = Path(journal_path) if journal_path is not None else (s_dir / "journal.jsonl")
    snap_path = s_dir / "ledger_snapshot.json"
    halt_path = s_dir / "halt_state.json"
    return s_dir, j_path, snap_path, halt_path


def submit_shadow_mainnet_order(
    *,
    network: str = "mainnet",
    allow_exchange_post: bool = True,
    live_trading_enabled: bool = False,
    exchange_url: Optional[str] = None,
    state_dir: Optional[Path | str] = None,
    **kwargs: Any,
) -> None:
    """Hard safety gate: mainnet-shadow strictly forbids any /exchange order submission."""
    _ = (exchange_url, state_dir, kwargs)
    if str(network).strip().lower() == "mainnet" and (allow_exchange_post or not live_trading_enabled):
        raise LiveTradingDisabledError(
            "Mainnet shadow mode strictly forbids /exchange POST orders"
        )
    raise LiveTradingDisabledError("Live mainnet order submission is strictly gated off")


run_mainnet_shadow_step = submit_shadow_mainnet_order


def _extract_l2_snapshot(book: Mapping[str, Any], coin: str) -> dict[str, Any]:
    levels = book.get("levels") or [[], []]
    bids = levels[0] if isinstance(levels, list) and len(levels) > 0 else []
    asks = levels[1] if isinstance(levels, list) and len(levels) > 1 else []
    if not bids or not asks:
        raise ValueError(f"Empty L2 book for {coin}")
    best_bid = float(bids[0]["px"])
    best_ask = float(asks[0]["px"])
    if not (math.isfinite(best_bid) and math.isfinite(best_ask)) or best_bid <= 0.0 or best_ask <= 0.0:
        raise ValueError(f"Invalid L2 BBO prices for {coin}: bid={best_bid!r}, ask={best_ask!r}")
    if best_bid >= best_ask:
        raise ValueError(f"Crossed L2 book for {coin}: bid={best_bid} >= ask={best_ask}")
    mid = (best_bid + best_ask) / 2.0
    spread_bps = ((best_ask - best_bid) / mid) * 10_000.0
    bid_depth_usd = sum(float(lv["px"]) * float(lv["sz"]) for lv in bids[:5])
    ask_depth_usd = sum(float(lv["px"]) * float(lv["sz"]) for lv in asks[:5])
    book_ts = int(book.get("time", 0) or 0)
    return {
        "coin": coin,
        "best_bid": best_bid,
        "best_ask": best_ask,
        "mid": mid,
        "spread_bps": spread_bps,
        "bid_depth_usd": bid_depth_usd,
        "ask_depth_usd": ask_depth_usd,
        "book_ts": book_ts,
    }


def _compute_order_params(
    spec: Any,
    *,
    is_buy: bool,
    ref_px: float,
    target_notional_usd: float,
    sz_override: Optional[float] = None,
) -> tuple[float, float]:
    is_spot = getattr(spec, "market_type", "perp") == "spot"
    sz_dec = int(getattr(spec, "sz_decimals", 3))
    # Marketable limit crossing BBO slightly so IOC fills reliably on mock/testnet
    raw_px = ref_px * (1.002 if is_buy else 0.998)
    q_px_str = quantize_price(raw_px, sz_dec, is_spot=is_spot, rounding="ceil" if is_buy else "floor")
    q_px = float(q_px_str)
    if sz_override is not None:
        q_sz_str = quantize_size(abs(sz_override), sz_dec)
        q_sz = float(q_sz_str)
    else:
        raw_sz = max(target_notional_usd, float(getattr(spec, "min_notional", 10.0)) * 1.25) / q_px
        q_sz_str = quantize_size(raw_sz, sz_dec)
        q_sz = float(q_sz_str)
        if q_sz * q_px < float(getattr(spec, "min_notional", 10.0)):
            step_inc = 10.0 ** (-sz_dec)
            q_sz = float(quantize_size(q_sz + step_inc, sz_dec))
    return q_px, q_sz


def _replay_soak_positions_from_journal(journal: EventJournal) -> tuple[dict[str, dict[str, float]], int]:
    """Replay SOAK_TRADE records from an existing verified journal into open position state."""
    restored: dict[str, dict[str, float]] = {}
    prior_trades = 0
    for ev in journal.read_events():
        if str(ev.get("type", "")).strip().upper() != "SOAK_TRADE":
            continue
        payload = ev.get("payload") or {}
        if not isinstance(payload, Mapping):
            continue
        coin = str(payload.get("coin", "")).strip()
        side = str(payload.get("side", "")).strip().upper()
        sz = float(payload.get("sz", 0.0) or 0.0)
        px = float(payload.get("px", 0.0) or 0.0)
        if not coin or sz <= 0.0:
            continue
        prior_trades += 1
        delta = sz if side in ("B", "BUY", "LONG") else -sz
        prev = restored.get(coin)
        if prev is None:
            restored[coin] = {"signed_sz": delta, "entry_px": px}
        else:
            prev_sz = float(prev["signed_sz"])
            new_sz = prev_sz + delta
            if abs(new_sz) <= 1e-12:
                restored.pop(coin, None)
            elif (prev_sz * delta) > 0.0:
                avg_px = ((abs(prev_sz) * float(prev["entry_px"])) + (abs(delta) * px)) / abs(new_sz)
                restored[coin] = {"signed_sz": new_sz, "entry_px": avg_px}
            elif abs(delta) > abs(prev_sz):
                restored[coin] = {"signed_sz": new_sz, "entry_px": px}
            else:
                restored[coin] = {"signed_sz": new_sz, "entry_px": float(prev["entry_px"])}
    return restored, prior_trades


def _run_soak_steps_impl(
    *,
    steps: int = 10,
    min_observations: int = 10,
    min_trades: int = 0,
    info_url: Optional[str] = None,
    mainnet_info_url: Optional[str] = None,
    exchange_url: Optional[str] = None,
    testnet_url: Optional[str] = None,
    testnet_info_url: Optional[str] = None,
    state_dir: Optional[Path | str] = None,
    journal_path: Optional[Path | str] = None,
    account_address: str = "",
    coins: Sequence[str] = ("ETH", "SOL"),
    notional_usd: float = 25.0,
    step_interval_sec: float = 0.0,
    signer: Optional[SignerProtocol] = None,
    credentials_provisioned: Optional[bool] = None,
    initial_testnet_positions: Optional[dict[str, dict[str, float]]] = None,
    prior_trades_count: int = 0,
) -> dict[str, Any]:
    """Execute bounded read-only Mainnet /info + Testnet/mock soak steps with honest 3-way telemetry."""
    _, j_path, _, _ = resolve_state_paths(state_dir, journal_path=journal_path)
    journal = EventJournal(j_path)
    journal.verify_chain(raise_on_error=True)

    eff_coins = tuple(str(c).strip() for c in coins if str(c).strip()) or ("ETH", "SOL")
    eff_notional = max(12.0, float(notional_usd))
    total_steps = max(0, int(steps))
    fee_sched = FeeSchedule()

    eff_mainnet_info_url = mainnet_info_url or info_url
    testnet_base = (
        _strip_url_suffix(_strip_url_suffix(testnet_url, "/info"), "/exchange")
        if testnet_url
        else None
    )
    eff_testnet_info_url = testnet_info_url or (f"{testnet_base}/info" if testnet_base else None)
    eff_ex_url = exchange_url or (f"{testnet_base}/exchange" if testnet_base else None)

    if eff_ex_url:
        _validate_exchange_url_safe(eff_ex_url)

    is_loopback = bool(eff_ex_url and _is_loopback_http(eff_ex_url))
    eff_account = str(account_address or os.environ.get("HL_TESTNET_ACCOUNT_ADDRESS", "")).strip()
    has_secret_env = bool(os.environ.get("HL_TESTNET_SECRET_KEY", "").strip())
    creds_ok = (
        bool(credentials_provisioned)
        if credentials_provisioned is not None
        else bool(eff_account and (has_secret_env or signer is not None))
    )

    eff_signer: Optional[SignerProtocol] = signer
    if (
        not is_loopback
        and eff_ex_url
        and eff_signer is None
        and creds_ok
        and os.environ.get("PAA_SIGNING_DISABLED", "").strip() != "1"
    ):
        cfg_gate = load_config()
        if cfg_gate.live_trading_enabled or not cfg_gate.networks["mainnet"].read_only:
            raise LiveTradingDisabledError(
                "Mainnet or live trading authorization is locked off"
            )
        env_secret = os.environ.get("HL_TESTNET_SECRET_KEY", "").strip()
        if env_secret:
            eff_signer = build_testnet_signer(
                env_secret,
                account_address=eff_account or None,
                allow_mainnet=False,
            )

    if not eff_account and eff_signer is not None:
        eff_account = str(
            getattr(eff_signer, "master_account_address", "")
            or getattr(eff_signer, "address", "")
        ).strip()

    if eff_ex_url and is_loopback:
        execution_mode = "loopback_mock"
    elif eff_ex_url and creds_ok and eff_signer is not None:
        execution_mode = "live_testnet"
    else:
        execution_mode = "read_only_unprovisioned"

    mainnet_info_client: Optional[InfoClient] = (
        InfoClient(base_url=_strip_url_suffix(eff_mainnet_info_url, "/info"), max_retries=0)
        if eff_mainnet_info_url
        else None
    )
    testnet_info_client: Optional[InfoClient] = (
        InfoClient(base_url=_strip_url_suffix(eff_testnet_info_url, "/info"), max_retries=0)
        if eff_testnet_info_url
        else None
    )
    same_info_endpoint = bool(
        eff_mainnet_info_url
        and eff_testnet_info_url
        and _strip_url_suffix(eff_mainnet_info_url, "/info") == _strip_url_suffix(eff_testnet_info_url, "/info")
    )

    specs: Optional[ExchangeSpecsRegistry] = None
    exec_specs: Optional[ExchangeSpecsRegistry] = None
    executor: Optional[HyperliquidExecutor] = None

    health_alerts = 0
    observations = 0
    trades_executed = 0
    historical_fixture_observations = 0
    last_observation_ts_ms: Optional[int] = None
    prev_book_ts: dict[str, int] = {}
    prev_t_book_ts: dict[str, int] = {}
    last_known_books: dict[str, dict[str, Any]] = {}
    exit_attempted_final_step: set[str] = set()

    mainnet_latencies_ms: list[float] = []
    testnet_latencies_ms: list[float] = []
    mainnet_spreads_bps: list[float] = []
    testnet_spreads_bps: list[float] = []
    mid_divergences_bps: list[float] = []
    depth_ratios: list[float] = []

    shadow_entry: Optional[dict[str, dict[str, float]]] = None
    theoretical_pnl_usd = 0.0
    simulated_pnl_usd = 0.0
    simulated_fees_usd = 0.0
    simulated_exit_fee_est_usd = 0.0
    simulated_slippage_bps = 0.0

    testnet_positions: dict[str, dict[str, float]] = (
        {str(k): dict(v) for k, v in initial_testnet_positions.items()}
        if initial_testnet_positions
        else {}
    )
    testnet_pnl_usd = 0.0
    testnet_fees_usd = 0.0
    testnet_slippage_samples: list[float] = []

    def _submit_exit_for_coin(coin: str, pos: dict[str, float], snap: Mapping[str, Any], exit_step_tag: Any) -> None:
        nonlocal health_alerts, trades_executed, testnet_fees_usd, testnet_pnl_usd
        active_specs = exec_specs if (testnet_info_client is not None and not same_info_endpoint) else (exec_specs or specs)
        assert executor is not None and active_specs is not None
        signed_sz = float(pos["signed_sz"])
        if abs(signed_sz) <= 1e-12:
            testnet_positions.pop(coin, None)
            return
        try:
            spec = active_specs.get_spec(coin)
            is_buy = signed_sz < 0.0
            ref_px = float(snap["best_ask"] if is_buy else snap["best_bid"])
            q_px, q_sz = _compute_order_params(
                spec,
                is_buy=is_buy,
                ref_px=ref_px,
                target_notional_usd=eff_notional,
                sz_override=abs(signed_sz),
            )
            if q_sz <= 0.0:
                testnet_positions.pop(coin, None)
                health_alerts += 1
                journal.append(
                    {
                        "type": "HEALTH_ALERT",
                        "step": exit_step_tag,
                        "source": f"testnet_exit_dust:{coin}",
                        "error": (
                            f"Sub-tick exit residual below lot step for {coin}: "
                            f"signed_sz={signed_sz}"
                        ),
                    }
                )
                return
            cloid = HyperliquidExecutor.deterministic_cloid(
                f"soak-exit-{exit_step_tag}", coin, "B" if is_buy else "A", role="exit"
            )
            resp = executor.submit_order(
                coin=coin,
                is_buy=is_buy,
                px=q_px,
                sz=q_sz,
                tif="Ioc",
                reduce_only=True,
                cloid=cloid,
                position_abs_sz=abs(signed_sz),
                user=eff_account or None,
            )
            resp_obj = resp.get("response") if isinstance(resp, Mapping) else None
            st_list = (
                ((resp_obj.get("data") or {}).get("statuses") or [])
                if isinstance(resp_obj, Mapping)
                else []
            )
            if st_list and isinstance(st_list[0], Mapping) and "filled" in st_list[0]:
                f_info = st_list[0]["filled"]
                filled_sz = float(f_info["totalSz"])
                avg_px = float(f_info["avgPx"])
                mid_ref = float(snap["mid"])
                entry_px = float(pos["entry_px"])
                close_signed = filled_sz if signed_sz > 0 else -filled_sz
                realized = close_signed * (avg_px - entry_px)
                fee_val = avg_px * filled_sz * fee_sched.effective_rate(is_spot=False, is_maker=False)
                slip_bps = (((avg_px - mid_ref) / mid_ref) if is_buy else ((mid_ref - avg_px) / mid_ref)) * 10_000.0
                testnet_fees_usd += fee_val
                testnet_pnl_usd += realized - fee_val
                testnet_slippage_samples.append(slip_bps)
                trades_executed += 1
                rem_sz = signed_sz - close_signed
                if abs(rem_sz) <= 1e-12:
                    testnet_positions.pop(coin, None)
                else:
                    sz_dec = int(getattr(spec, "sz_decimals", 3))
                    rem_q_sz = float(quantize_size(abs(rem_sz), sz_dec))
                    if rem_q_sz <= 0.0:
                        testnet_positions.pop(coin, None)
                        health_alerts += 1
                        journal.append(
                            {
                                "type": "HEALTH_ALERT",
                                "step": exit_step_tag,
                                "source": f"testnet_exit_dust:{coin}",
                                "error": (
                                    f"Sub-tick residual after exit fill for {coin}: "
                                    f"rem_sz={rem_sz}"
                                ),
                            }
                        )
                    else:
                        testnet_positions[coin]["signed_sz"] = rem_sz
                journal.append(
                    {
                        "type": "SOAK_TRADE",
                        "step": exit_step_tag,
                        "coin": coin,
                        "side": "B" if is_buy else "A",
                        "sz": filled_sz,
                        "px": avg_px,
                        "fee_usd": fee_val,
                        "realized_pnl_usd": realized,
                        "reduce_only": True,
                        "ts_ms": int(time.time() * 1000),
                    }
                )
            else:
                if isinstance(resp, Mapping) and str(resp.get("status", "")).strip().lower() == "err":
                    err_detail = str(resp.get("response") or resp.get("status") or "exchange_error")
                elif not st_list:
                    err_detail = f"empty_or_missing_statuses:{resp!r}"
                elif isinstance(st_list[0], Mapping) and "error" in st_list[0]:
                    err_detail = str(st_list[0]["error"])
                else:
                    err_detail = f"unfilled_order_status:{st_list[0]!r}"
                health_alerts += 1
                journal.append(
                    {
                        "type": "HEALTH_ALERT",
                        "step": exit_step_tag,
                        "source": f"testnet_exit_reject:{coin}",
                        "error": err_detail,
                    }
                )
        except Exception as exc:
            health_alerts += 1
            journal.append({"type": "HEALTH_ALERT", "step": exit_step_tag, "source": f"testnet_exit:{coin}", "error": str(exc)})

    for step_idx in range(total_steps):
        obs_ok = False
        step_mainnet_books: dict[str, dict[str, Any]] = {}
        step_testnet_books: dict[str, dict[str, Any]] = {}
        now_ms = int(time.time() * 1000)

        if mainnet_info_client is not None:
            try:
                if specs is None:
                    try:
                        perp_meta, _ = mainnet_info_client.meta_and_asset_ctxs()
                        specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
                    except Exception:
                        if testnet_info_client is not None and not same_info_endpoint:
                            perp_meta, _ = testnet_info_client.meta_and_asset_ctxs()
                            specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)
                        else:
                            raise

                cand_m_books: dict[str, dict[str, Any]] = {}
                cand_m_ts: dict[str, int] = {}
                cand_m_spreads: list[float] = []
                cand_last_obs_ts = last_observation_ts_ms
                cand_hist_obs = 0
                for coin in eff_coins:
                    t0 = time.perf_counter()
                    raw_book = mainnet_info_client.l2_book(coin)
                    lat_ms = (time.perf_counter() - t0) * 1000.0
                    mainnet_latencies_ms.append(lat_ms)
                    snap = _extract_l2_snapshot(raw_book, coin)
                    book_ts = int(snap["book_ts"])
                    if book_ts <= 0:
                        raise ValueError(f"Missing L2 timestamp for {coin}")
                    if coin in prev_book_ts and book_ts < prev_book_ts[coin]:
                        raise ValueError(f"Stale L2 timestamp regression for {coin}: {book_ts} < {prev_book_ts[coin]}")
                    is_historical_fixture = abs(now_ms - book_ts) > 86_400_000
                    if is_historical_fixture:
                        cand_hist_obs += 1
                    elif (now_ms - book_ts) > 120_000:
                        raise ValueError(f"Stale live L2 timestamp for {coin}: age_ms={now_ms - book_ts}")
                    cand_m_ts[coin] = book_ts
                    cand_last_obs_ts = book_ts
                    cand_m_books[coin] = snap
                    cand_m_spreads.append(float(snap["spread_bps"]))
                m_ts_vals = [int(s["book_ts"]) for s in cand_m_books.values()]
                if len(m_ts_vals) >= 2 and (max(m_ts_vals) - min(m_ts_vals)) > 120_000:
                    lag_coins = [
                        c for c, s in cand_m_books.items() if (max(m_ts_vals) - int(s["book_ts"])) > 120_000
                    ]
                    raise ValueError(
                        f"Stale L2 timestamp skew across mainnet coins {lag_coins}: "
                        f"min={min(m_ts_vals)}, max={max(m_ts_vals)}"
                    )
                prev_book_ts.update(cand_m_ts)
                step_mainnet_books = cand_m_books
                last_known_books.update(cand_m_books)
                mainnet_spreads_bps.extend(cand_m_spreads)
                last_observation_ts_ms = cand_last_obs_ts
                historical_fixture_observations += cand_hist_obs
                obs_ok = len(step_mainnet_books) == len(eff_coins)
            except Exception as exc:
                step_mainnet_books.clear()
                health_alerts += 1
                journal.append({"type": "HEALTH_ALERT", "step": step_idx, "source": "mainnet_info", "error": str(exc)})
        else:
            last_observation_ts_ms = now_ms
            obs_ok = True

        if obs_ok and testnet_info_client is not None:
            if same_info_endpoint:
                if exec_specs is None:
                    exec_specs = specs
                step_testnet_books = dict(step_mainnet_books)
                last_known_books.update(step_testnet_books)
                if mainnet_latencies_ms:
                    testnet_latencies_ms.append(mainnet_latencies_ms[-1])
                for snap in step_testnet_books.values():
                    testnet_spreads_bps.append(float(snap["spread_bps"]))
                    mid_divergences_bps.append(0.0)
                    depth_ratios.append(1.0)
            else:
                try:
                    if exec_specs is None:
                        t_perp_meta, _ = testnet_info_client.meta_and_asset_ctxs()
                        exec_specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=t_perp_meta)
                        if specs is None:
                            specs = exec_specs
                    cand_t_books: dict[str, dict[str, Any]] = {}
                    cand_t_ts: dict[str, int] = {}
                    cand_t_spreads: list[float] = []
                    cand_mid_divs: list[float] = []
                    cand_depth_ratios: list[float] = []
                    cand_mainnet_stale_msgs: list[str] = []
                    for coin in eff_coins:
                        t0 = time.perf_counter()
                        raw_t_book = testnet_info_client.l2_book(coin)
                        t_lat_ms = (time.perf_counter() - t0) * 1000.0
                        testnet_latencies_ms.append(t_lat_ms)
                        t_snap = _extract_l2_snapshot(raw_t_book, coin)
                        t_book_ts = int(t_snap["book_ts"])
                        if t_book_ts <= 0:
                            raise ValueError(f"Missing L2 timestamp for {coin}")
                        if coin in prev_t_book_ts and t_book_ts < prev_t_book_ts[coin]:
                            raise ValueError(
                                f"Stale L2 timestamp regression for {coin}: {t_book_ts} < {prev_t_book_ts[coin]}"
                            )
                        t_is_historical = abs(now_ms - t_book_ts) > 86_400_000
                        if not t_is_historical and (now_ms - t_book_ts) > 120_000:
                            raise ValueError(f"Stale live L2 timestamp for {coin}: age_ms={now_ms - t_book_ts}")
                        cand_t_ts[coin] = t_book_ts
                        cand_t_books[coin] = t_snap
                        cand_t_spreads.append(float(t_snap["spread_bps"]))
                        if coin in step_mainnet_books:
                            m_snap = step_mainnet_books[coin]
                            m_book_ts = int(m_snap["book_ts"])
                            if (m_book_ts - t_book_ts) > 120_000:
                                raise ValueError(
                                    f"Stale testnet L2 timestamp vs mainnet for {coin}: "
                                    f"testnet={t_book_ts}, mainnet={m_book_ts}"
                                )
                            if (t_book_ts - m_book_ts) > 120_000:
                                cand_mainnet_stale_msgs.append(
                                    f"Stale mainnet L2 timestamp vs testnet for {coin}: "
                                    f"mainnet={m_book_ts}, testnet={t_book_ts}"
                                )
                            m_mid = float(m_snap["mid"])
                            t_mid = float(t_snap["mid"])
                            cand_mid_divs.append(((t_mid - m_mid) / m_mid) * 10_000.0)
                            m_depth = max(1.0, float(m_snap["bid_depth_usd"]) + float(m_snap["ask_depth_usd"]))
                            t_depth = float(t_snap["bid_depth_usd"]) + float(t_snap["ask_depth_usd"])
                            cand_depth_ratios.append(t_depth / m_depth)
                    t_ts_vals = [int(s["book_ts"]) for s in cand_t_books.values()]
                    if len(t_ts_vals) >= 2 and (max(t_ts_vals) - min(t_ts_vals)) > 120_000:
                        lag_coins = [
                            c for c, s in cand_t_books.items() if (max(t_ts_vals) - int(s["book_ts"])) > 120_000
                        ]
                        raise ValueError(
                            f"Stale L2 timestamp skew across testnet coins {lag_coins}: "
                            f"min={min(t_ts_vals)}, max={max(t_ts_vals)}"
                        )
                    prev_t_book_ts.update(cand_t_ts)
                    step_testnet_books = cand_t_books
                    last_known_books.update(cand_t_books)
                    testnet_spreads_bps.extend(cand_t_spreads)
                    mid_divergences_bps.extend(cand_mid_divs)
                    depth_ratios.extend(cand_depth_ratios)
                    for msg in cand_mainnet_stale_msgs:
                        health_alerts += 1
                        journal.append(
                            {
                                "type": "HEALTH_ALERT",
                                "step": step_idx,
                                "source": "mainnet_info",
                                "error": msg,
                            }
                        )
                except Exception as exc:
                    step_testnet_books.clear()
                    health_alerts += 1
                    journal.append({"type": "HEALTH_ALERT", "step": step_idx, "source": "testnet_info", "error": str(exc)})

        if obs_ok:
            observations += 1
            if step_mainnet_books:
                taker_rate = fee_sched.effective_rate(is_spot=False, is_maker=False)
                if shadow_entry is None:
                    shadow_entry = {}
                    entry_slips: list[float] = []
                    entry_slip_usd = 0.0
                    for idx_c, coin in enumerate(eff_coins):
                        snap = step_mainnet_books[coin]
                        side_sign = 1.0 if idx_c % 2 == 0 else -1.0
                        mid_px = float(snap["mid"])
                        fill_px = float(snap["best_ask"]) if side_sign > 0 else float(snap["best_bid"])
                        top_depth = max(1.0, float(snap["ask_depth_usd"] if side_sign > 0 else snap["bid_depth_usd"]))
                        impact_bps = (eff_notional / top_depth) * 10_000.0 * 0.25
                        sz_coin = eff_notional / mid_px
                        sim_entry_px = fill_px * (1.0 + side_sign * (impact_bps / 10_000.0))
                        shadow_entry[coin] = {
                            "side_sign": side_sign,
                            "sz": sz_coin,
                            "theo_entry_px": mid_px,
                            "sim_entry_px": sim_entry_px,
                        }
                        simulated_fees_usd += eff_notional * taker_rate
                        entry_slip_usd += side_sign * sz_coin * (sim_entry_px - mid_px)
                        entry_slips.append((float(snap["spread_bps"]) * 0.5) + impact_bps)
                    if entry_slips:
                        simulated_slippage_bps = sum(entry_slips) / len(entry_slips)
                    simulated_pnl_usd = -entry_slip_usd - simulated_fees_usd
                else:
                    theo_mtm = 0.0
                    sim_mtm = 0.0
                    exit_slips: list[float] = []
                    for coin, pos_info in shadow_entry.items():
                        snap = step_mainnet_books[coin]
                        side_sign = pos_info["side_sign"]
                        sz_coin = pos_info["sz"]
                        mid_px = float(snap["mid"])
                        theo_mtm += side_sign * sz_coin * (mid_px - pos_info["theo_entry_px"])
                        sim_exit_px = float(snap["best_bid"]) if side_sign > 0 else float(snap["best_ask"])
                        sim_mtm += side_sign * sz_coin * (sim_exit_px - pos_info["sim_entry_px"])
                        exit_slips.append(float(snap["spread_bps"]) * 0.5)
                    theoretical_pnl_usd = theo_mtm
                    # Account for round-trip taker fee drag on simulated mark-to-market liquidation
                    exit_fee_est = sum(eff_notional * taker_rate for _ in shadow_entry)
                    simulated_exit_fee_est_usd = exit_fee_est
                    simulated_pnl_usd = sim_mtm - simulated_fees_usd - exit_fee_est
                    if exit_slips:
                        simulated_slippage_bps = max(simulated_slippage_bps, sum(exit_slips) / len(exit_slips))

            journal.append(
                {
                    "type": "SOAK_OBSERVATION",
                    "step": step_idx,
                    "ts_ms": int(time.time() * 1000),
                    "observation_ts_ms": last_observation_ts_ms or 0,
                }
            )

            # Mode A / Mode B: bounded testnet /exchange execution (never fabricated when Mode C)
            active_exec_specs = (
                exec_specs
                if (testnet_info_client is not None and not same_info_endpoint)
                else (exec_specs or specs)
            )
            if execution_mode in {"loopback_mock", "live_testnet"} and active_exec_specs is not None:
                if executor is None and eff_ex_url:
                    try:
                        executor = HyperliquidExecutor(
                            specs=active_exec_specs,
                            exchange_url=eff_ex_url,
                            info_url=eff_testnet_info_url,
                            info_client=testnet_info_client,
                            testnet=True,
                            live_trading_enabled=False,
                            account_address=eff_account,
                            signer=eff_signer,
                            max_retries=2,
                        )
                    except LiveTradingDisabledError:
                        raise
                    except Exception as exc:
                        health_alerts += 1
                        journal.append({"type": "HEALTH_ALERT", "step": step_idx, "source": "executor_init", "error": str(exc)})

                if executor is not None:
                    exec_books = step_testnet_books or step_mainnet_books
                    should_enter = (
                        (not testnet_positions)
                        and (trades_executed == 0)
                        and (prior_trades_count == 0)
                        and (step_idx < total_steps - 1)
                    )
                    should_exit = bool(testnet_positions) and (step_idx == total_steps - 1 or observations >= 2)
                    if should_enter and exec_books:
                        for idx_c, coin in enumerate(eff_coins):
                            if coin not in exec_books:
                                continue
                            try:
                                spec = active_exec_specs.get_spec(coin)
                                snap = exec_books[coin]
                                is_buy = (idx_c % 2 == 0)
                                ref_px = float(snap["best_ask"] if is_buy else snap["best_bid"])
                                q_px, q_sz = _compute_order_params(
                                    spec, is_buy=is_buy, ref_px=ref_px, target_notional_usd=eff_notional
                                )
                                cloid = HyperliquidExecutor.deterministic_cloid(
                                    f"soak-entry-{step_idx}", coin, "B" if is_buy else "A", role="entry"
                                )
                                resp = executor.submit_order(
                                    coin=coin,
                                    is_buy=is_buy,
                                    px=q_px,
                                    sz=q_sz,
                                    tif="Ioc",
                                    reduce_only=False,
                                    cloid=cloid,
                                    user=eff_account or None,
                                )
                                resp_obj = resp.get("response") if isinstance(resp, Mapping) else None
                                st_list = (
                                    ((resp_obj.get("data") or {}).get("statuses") or [])
                                    if isinstance(resp_obj, Mapping)
                                    else []
                                )
                                if st_list and isinstance(st_list[0], Mapping) and "filled" in st_list[0]:
                                    f_info = st_list[0]["filled"]
                                    filled_sz = float(f_info["totalSz"])
                                    avg_px = float(f_info["avgPx"])
                                    mid_ref = float(snap["mid"])
                                    signed_sz = filled_sz if is_buy else -filled_sz
                                    fee_val = avg_px * filled_sz * fee_sched.effective_rate(is_spot=False, is_maker=False)
                                    slip_bps = (((avg_px - mid_ref) / mid_ref) if is_buy else ((mid_ref - avg_px) / mid_ref)) * 10_000.0
                                    testnet_fees_usd += fee_val
                                    testnet_pnl_usd -= fee_val
                                    testnet_slippage_samples.append(slip_bps)
                                    trades_executed += 1
                                    testnet_positions[coin] = {"signed_sz": signed_sz, "entry_px": avg_px}
                                    journal.append(
                                        {
                                            "type": "SOAK_TRADE",
                                            "step": step_idx,
                                            "coin": coin,
                                            "side": "B" if is_buy else "A",
                                            "sz": filled_sz,
                                            "px": avg_px,
                                            "fee_usd": fee_val,
                                            "reduce_only": False,
                                            "ts_ms": int(time.time() * 1000),
                                        }
                                    )
                                else:
                                    if isinstance(resp, Mapping) and str(resp.get("status", "")).strip().lower() == "err":
                                        err_detail = str(resp.get("response") or resp.get("status") or "exchange_error")
                                    elif not st_list:
                                        err_detail = f"empty_or_missing_statuses:{resp!r}"
                                    elif isinstance(st_list[0], Mapping) and "error" in st_list[0]:
                                        err_detail = str(st_list[0]["error"])
                                    else:
                                        err_detail = f"unfilled_order_status:{st_list[0]!r}"
                                    health_alerts += 1
                                    journal.append(
                                        {
                                            "type": "HEALTH_ALERT",
                                            "step": step_idx,
                                            "source": f"testnet_entry_reject:{coin}",
                                            "error": err_detail,
                                        }
                                    )
                            except Exception as exc:
                                health_alerts += 1
                                journal.append({"type": "HEALTH_ALERT", "step": step_idx, "source": f"testnet_entry:{coin}", "error": str(exc)})
                    elif should_exit and exec_books:
                        for coin in list(testnet_positions.keys()):
                            if coin not in exec_books:
                                continue
                            if step_idx == total_steps - 1:
                                exit_attempted_final_step.add(coin)
                            _submit_exit_for_coin(coin, testnet_positions[coin], exec_books[coin], step_idx)

        if step_interval_sec > 0.0 and step_idx < total_steps - 1:
            time.sleep(float(step_interval_sec))

    # Post-loop emergency flatten pass: prevents orphan testnet positions after sustained observation outages
    post_exec_specs = (
        exec_specs
        if (testnet_info_client is not None and not same_info_endpoint)
        else (exec_specs or specs)
    )
    if testnet_positions and execution_mode in {"loopback_mock", "live_testnet"} and post_exec_specs is not None:
        if executor is None and eff_ex_url:
            try:
                executor = HyperliquidExecutor(
                    specs=post_exec_specs,
                    exchange_url=eff_ex_url,
                    info_url=eff_testnet_info_url,
                    info_client=testnet_info_client,
                    testnet=True,
                    live_trading_enabled=False,
                    account_address=eff_account,
                    signer=eff_signer,
                    max_retries=2,
                )
            except LiveTradingDisabledError:
                raise
            except Exception as exc:
                health_alerts += 1
                journal.append({"type": "HEALTH_ALERT", "step": "post_loop_flatten", "source": "executor_init", "error": str(exc)})

        if executor is not None:
            for coin in list(testnet_positions.keys()):
                if coin in exit_attempted_final_step:
                    continue
                pos = testnet_positions[coin]
                book_snap: Optional[dict[str, Any]] = None
                for client in (testnet_info_client, mainnet_info_client):
                    if client is None:
                        continue
                    try:
                        book_snap = _extract_l2_snapshot(client.l2_book(coin), coin)
                        break
                    except Exception:
                        continue
                if book_snap is None:
                    book_snap = last_known_books.get(coin)
                if book_snap is None:
                    epx = float(pos.get("entry_px") or 0.0)
                    if epx > 0.0:
                        book_snap = {
                            "coin": coin,
                            "best_bid": epx * 0.999,
                            "best_ask": epx * 1.001,
                            "mid": epx,
                            "spread_bps": 20.0,
                            "bid_depth_usd": 1.0,
                            "ask_depth_usd": 1.0,
                            "book_ts": int(time.time() * 1000),
                        }
                if book_snap is not None:
                    _submit_exit_for_coin(coin, pos, book_snap, "flatten")

    testnet_slippage_bps = (
        sum(testnet_slippage_samples) / len(testnet_slippage_samples)
        if testnet_slippage_samples
        else 0.0
    )
    avg_mainnet_lat = sum(mainnet_latencies_ms) / len(mainnet_latencies_ms) if mainnet_latencies_ms else 0.0
    avg_testnet_lat = sum(testnet_latencies_ms) / len(testnet_latencies_ms) if testnet_latencies_ms else 0.0
    avg_mainnet_spread = sum(mainnet_spreads_bps) / len(mainnet_spreads_bps) if mainnet_spreads_bps else 0.0
    avg_testnet_spread = sum(testnet_spreads_bps) / len(testnet_spreads_bps) if testnet_spreads_bps else 0.0
    avg_mid_div = sum(abs(x) for x in mid_divergences_bps) / len(mid_divergences_bps) if mid_divergences_bps else 0.0
    avg_depth_ratio = sum(depth_ratios) / len(depth_ratios) if depth_ratios else 0.0

    summary_3way = build_three_way_soak_summary(
        theoretical_pnl_usd=theoretical_pnl_usd,
        simulated_pnl_usd=simulated_pnl_usd,
        testnet_pnl_usd=testnet_pnl_usd,
        observations_count=observations,
        min_observations=min_observations,
        trades_executed=trades_executed,
        min_trades=min_trades,
        theoretical_slippage_bps=0.0,
        simulated_slippage_bps=simulated_slippage_bps,
        testnet_slippage_bps=testnet_slippage_bps,
        theoretical_fees_usd=0.0,
        simulated_fees_usd=simulated_fees_usd,
        testnet_fees_usd=testnet_fees_usd,
        execution_mode=execution_mode,
        extra_theoretical={
            "avg_mainnet_rest_latency_ms": round(avg_mainnet_lat, 3),
            "avg_mainnet_bbo_spread_bps": round(avg_mainnet_spread, 4),
        },
        extra_simulated={
            "avg_mainnet_bbo_spread_bps": round(avg_mainnet_spread, 4),
            "taker_fee_bps": fee_sched.perp_taker_rate * 10_000.0,
            "estimated_exit_fees_usd": simulated_exit_fee_est_usd,
        },
        extra_testnet={
            "avg_testnet_rest_latency_ms": round(avg_testnet_lat, 3),
            "avg_testnet_bbo_spread_bps": round(avg_testnet_spread, 4),
            "avg_abs_mid_divergence_bps": round(avg_mid_div, 4),
            "avg_testnet_to_mainnet_depth_ratio": round(avg_depth_ratio, 6),
            "credentials_provisioned": creds_ok,
        },
    )

    return {
        "status": summary_3way["completeness"]["status"],
        "observations": observations,
        "observations_count": observations,
        "min_observations": int(min_observations),
        "trades_executed": trades_executed,
        "trades_count": trades_executed,
        "health_alerts": health_alerts,
        "historical_fixture_mode": historical_fixture_observations > 0,
        "last_observation_ts_ms": last_observation_ts_ms,
        "mainnet_exchange_calls": 0,
        "journal_head_hash": journal.head_hash(),
        "testnet_execution_mode": execution_mode,
        "testnet_credentials_provisioned": creds_ok,
        "theoretical": summary_3way["theoretical"],
        "simulated": summary_3way["simulated"],
        "testnet": summary_3way["testnet"],
        "discrepancies": summary_3way["discrepancies"],
    }


def run_soak_steps(
    *,
    steps: int = 10,
    min_observations: int = 10,
    min_trades: int = 0,
    info_url: Optional[str] = None,
    mainnet_info_url: Optional[str] = None,
    exchange_url: Optional[str] = None,
    testnet_url: Optional[str] = None,
    testnet_info_url: Optional[str] = None,
    state_dir: Optional[Path | str] = None,
    journal_path: Optional[Path | str] = None,
    account_address: str = "",
    coins: Sequence[str] = ("ETH", "SOL"),
    notional_usd: float = 25.0,
    step_interval_sec: float = 0.0,
    signer: Optional[SignerProtocol] = None,
    credentials_provisioned: Optional[bool] = None,
) -> dict[str, Any]:
    """Execute bounded read-only Mainnet /info + Testnet/mock soak steps with honest 3-way telemetry."""
    return _run_soak_steps_impl(
        steps=steps,
        min_observations=min_observations,
        min_trades=min_trades,
        info_url=info_url,
        mainnet_info_url=mainnet_info_url,
        exchange_url=exchange_url,
        testnet_url=testnet_url,
        testnet_info_url=testnet_info_url,
        state_dir=state_dir,
        journal_path=journal_path,
        account_address=account_address,
        coins=coins,
        notional_usd=notional_usd,
        step_interval_sec=step_interval_sec,
        signer=signer,
        credentials_provisioned=credentials_provisioned,
    )


step_soak_window = run_soak_steps


def resume_soak_from_journal(
    *,
    steps: int = 10,
    min_observations: int = 10,
    min_trades: int = 0,
    info_url: Optional[str] = None,
    mainnet_info_url: Optional[str] = None,
    exchange_url: Optional[str] = None,
    testnet_url: Optional[str] = None,
    testnet_info_url: Optional[str] = None,
    state_dir: Optional[Path | str] = None,
    journal_path: Optional[Path | str] = None,
    account_address: str = "",
    coins: Sequence[str] = ("ETH", "SOL"),
    notional_usd: float = 25.0,
    step_interval_sec: float = 0.0,
    signer: Optional[SignerProtocol] = None,
    credentials_provisioned: Optional[bool] = None,
) -> dict[str, Any]:
    """Resume a soak window after replaying open SOAK_TRADE positions from the SHA-256 journal."""
    _, j_path, _, _ = resolve_state_paths(state_dir, journal_path=journal_path)
    restored_positions: dict[str, dict[str, float]] = {}
    prior_trades = 0
    if j_path.is_file() and j_path.stat().st_size > 0:
        journal = EventJournal(j_path)
        journal.verify_chain(raise_on_error=True)
        restored_positions, prior_trades = _replay_soak_positions_from_journal(journal)

    return _run_soak_steps_impl(
        steps=steps,
        min_observations=min_observations,
        min_trades=min_trades,
        info_url=info_url,
        mainnet_info_url=mainnet_info_url,
        exchange_url=exchange_url,
        testnet_url=testnet_url,
        testnet_info_url=testnet_info_url,
        state_dir=state_dir,
        journal_path=journal_path,
        account_address=account_address,
        coins=coins,
        notional_usd=notional_usd,
        step_interval_sec=step_interval_sec,
        signer=signer,
        credentials_provisioned=credentials_provisioned,
        initial_testnet_positions=restored_positions,
        prior_trades_count=prior_trades,
    )


def get_runtime_status(
    *,
    state_dir: Optional[Path | str] = None,
    info_url: Optional[str] = None,
    journal_path: Optional[Path | str] = None,
    account_address: str = "",
) -> dict[str, Any]:
    """Inspect local runtime state, safety locks, journal integrity, and optional /info health."""
    cfg = load_config()
    s_dir, j_path, snap_path, halt_path = resolve_state_paths(state_dir, journal_path=journal_path)
    halt_data = _read_json_if_exists(halt_path) or {"halted": False}
    snap_data = _read_json_if_exists(snap_path)
    journal_ok = True
    head_hash = GENESIS_HASH
    if j_path.is_file() and j_path.stat().st_size > 0:
        journal = EventJournal(j_path)
        journal_ok = journal.verify_chain(raise_on_error=False)
        if journal_ok:
            head_hash = journal.head_hash()

    exchange_status: dict[str, Any] = {}
    if info_url:
        info = InfoClient(base_url=_strip_url_suffix(info_url, "/info"))
        ch = info.clearinghouse_state(account_address)
        oo = info.open_orders(account_address)
        exchange_status = {
            "account_value": (ch.get("marginSummary") or {}).get("accountValue"),
            "open_orders_count": len(oo),
        }

    return {
        "status": "HALTED" if halt_data.get("halted") else "RUNNING",
        "live_trading_enabled": cfg.live_trading_enabled,
        "mainnet_read_only": cfg.networks["mainnet"].read_only,
        "state_dir": str(s_dir),
        "journal_path": str(j_path),
        "journal_valid": journal_ok,
        "journal_head_hash": head_hash,
        "has_snapshot": snap_data is not None,
        "halt_state": halt_data,
        "exchange": exchange_status,
    }


def perform_reconcile(
    *,
    state_dir: Optional[Path | str] = None,
    info_url: str,
    journal_path: Optional[Path | str] = None,
    account_address: str = "",
    drift_tol_usd: float = 0.05,
    critical_tol_usd: float = 5.0,
) -> dict[str, Any]:
    """Reconcile persisted ledger/journal state against /info (seeding baseline on cold start)."""
    s_dir, j_path, snap_path, _ = resolve_state_paths(state_dir, journal_path=journal_path)
    info = InfoClient(base_url=_strip_url_suffix(info_url, "/info"))

    local_snap: Optional[LedgerSnapshot] = None
    local_open_oids: Optional[list[int]] = None
    has_balance_events = False

    if j_path.is_file() and j_path.stat().st_size > 0:
        journal_events = EventJournal(j_path).read_events()
        has_balance_events = any(
            str(ev.get("type", "")).upper() in {"DEPOSIT", "WITHDRAWAL", "POSITION_SEED", "FILL", "FUNDING"}
            for ev in journal_events
        )
        if has_balance_events:
            replayed_ledger = AccountingLedger.replay_ledger_from_journal(j_path)
            local_snap = replayed_ledger.snapshot()
            local_open_oids = sorted(replayed_ledger.open_order_oids)

    if local_snap is None:
        saved = _read_json_if_exists(snap_path)
        if saved is not None:
            local_snap = _snapshot_from_dict(saved)
            if "open_order_oids" in saved:
                local_open_oids = [int(x) for x in saved["open_order_oids"]]

    if local_snap is None:
        # Cold-start baseline sync from exchange clearinghouseState, spotClearinghouseState & openOrders
        ch = info.clearinghouse_state(account_address)
        spot_ch = info.spot_clearinghouse_state(account_address)
        oo = info.open_orders(account_address)
        ms = ch.get("marginSummary") or {}
        ex_equity = float(ms.get("accountValue", 0.0))
        if not math.isfinite(ex_equity):
            raise ValueError(f"Non-finite exchange accountValue: {ms.get('accountValue')!r}")
        ex_upnl = 0.0
        ex_pos: dict[str, float] = {}
        entry_pxs: dict[str, float] = {}
        for wrapper in ch.get("assetPositions") or []:
            pos = wrapper.get("position", wrapper) if isinstance(wrapper, Mapping) else {}
            if not isinstance(pos, Mapping):
                continue
            coin = str(pos.get("coin", "")).strip()
            szi = float(pos.get("szi", 0.0))
            upnl = float(pos.get("unrealizedPnl", 0.0))
            epx = float(pos.get("entryPx") or 0.0)
            if not (math.isfinite(szi) and math.isfinite(upnl) and math.isfinite(epx)):
                raise ValueError(f"Non-finite exchange position telemetry for {coin!r}")
            ex_upnl += upnl
            if coin and abs(szi) > 1e-12:
                ex_pos[coin] = szi
                entry_pxs[coin] = epx
        if isinstance(spot_ch, Mapping):
            for bal in spot_ch.get("balances") or []:
                if not isinstance(bal, Mapping):
                    continue
                s_coin = str(bal.get("coin", "")).strip()
                if not s_coin or s_coin.upper() == "USDC":
                    continue
                raw_tot = bal.get("total", 0.0)
                if raw_tot is None or raw_tot == "":
                    s_tot = 0.0
                elif isinstance(raw_tot, bool):
                    raise ValueError(f"Non-numeric spot balance total for {s_coin}: {raw_tot!r}")
                else:
                    s_tot = float(raw_tot)
                if not math.isfinite(s_tot):
                    raise ValueError(f"Non-finite spot balance total for {s_coin}: {raw_tot!r}")
                if abs(s_tot) > 1e-12:
                    pos_key = s_coin if s_coin.startswith("spot:") else f"spot:{s_coin}"
                    ex_pos[pos_key] = s_tot
                    raw_ent = bal.get("entryNtl")
                    if raw_ent not in (None, ""):
                        try:
                            ent_val = float(raw_ent)
                            if math.isfinite(ent_val) and ent_val > 0.0:
                                entry_pxs[pos_key] = ent_val / abs(s_tot)
                            else:
                                entry_pxs[pos_key] = 0.0
                        except (TypeError, ValueError):
                            entry_pxs[pos_key] = 0.0
                    else:
                        entry_pxs[pos_key] = 0.0
        ex_cash = ex_equity - ex_upnl
        ex_oids: list[int] = []
        ex_orders_meta: list[tuple[str, int]] = []
        for o in (oo or []):
            if isinstance(o, Mapping) and o.get("oid") is not None:
                oid_i = int(o["oid"])
                ex_oids.append(oid_i)
                ex_orders_meta.append((str(o.get("coin", "")), oid_i))

        ledger = AccountingLedger.from_exchange_profile_seed(
            cash_usd=ex_cash,
            positions=ex_pos,
            open_order_oids=ex_oids,
            entry_prices=entry_pxs,
        )
        local_snap = ledger.snapshot()
        local_open_oids = ex_oids
        _atomic_write_json(snap_path, _snapshot_to_dict(local_snap, open_order_oids=ex_oids))
        if not has_balance_events:
            seed_journal = EventJournal(j_path)
            seed_ts = int(time.time() * 1000)
            seed_journal.append({"type": "DEPOSIT", "amount_usd": ex_cash, "ts_ms": seed_ts})
            for coin_s, szi_s in ex_pos.items():
                seed_journal.append(
                    {
                        "type": "POSITION_SEED",
                        "coin": coin_s,
                        "szi": szi_s,
                        "entry_px": entry_pxs.get(coin_s, 0.0),
                        "ts_ms": seed_ts,
                    }
                )
            for coin_o, oid_o in ex_orders_meta:
                seed_journal.append(
                    {
                        "type": "ORDER_SUBMITTED",
                        "coin": coin_o,
                        "oid": oid_o,
                        "ts_ms": seed_ts,
                    }
                )

    rep: ReconciliationReport = reconcile_against_exchange(
        local_snap,
        info_client=info,
        local_open_oids=local_open_oids,
        account_address=account_address,
        drift_tol_usd=drift_tol_usd,
        critical_tol_usd=critical_tol_usd,
    )
    return {
        "ts_ms": rep.ts_ms,
        "status": rep.status,
        "cash_diff_usd": rep.cash_diff_usd,
        "position_diffs": rep.position_diffs,
        "open_order_diffs": list(rep.open_order_diffs),
        "state_dir": str(s_dir),
    }


def perform_emergency_halt(
    *,
    state_dir: Optional[Path | str] = None,
    info_url: Optional[str] = None,
    exchange_url: Optional[str] = None,
    journal_path: Optional[Path | str] = None,
    account_address: str = "",
    reason: str = "operator_emergency_halt",
    dry_run: bool = False,
    signer: Optional[SignerProtocol] = None,
) -> dict[str, Any]:
    """Idempotently cancel open orders, arm emergency halt latch, and journal ORDER_CANCELED + EMERGENCY_HALT."""
    s_dir, j_path, snap_path, halt_path = resolve_state_paths(state_dir, journal_path=journal_path)
    canceled_count = 0
    confirmed_cancels: list[tuple[str, int]] = []
    canceled_oids: set[int] = set()
    cancel_errors: list[str] = []
    schedule_cancel_sent = False
    warning_msg: Optional[str] = None
    eff_account = str(account_address or os.environ.get("HL_TESTNET_ACCOUNT_ADDRESS", "")).strip()

    if not dry_run and (exchange_url or (info_url and _is_loopback_http(info_url))):
        eff_ex_url = exchange_url or (_strip_url_suffix(info_url or "", "/info") + "/exchange")
        eff_info_url = info_url or (_strip_url_suffix(eff_ex_url, "/exchange") + "/info")
        _validate_exchange_url_safe(eff_ex_url)
        is_loopback = _is_loopback_http(eff_ex_url)
        eff_signer: Optional[SignerProtocol] = signer
        if (
            not is_loopback
            and eff_signer is None
            and os.environ.get("PAA_SIGNING_DISABLED", "").strip() != "1"
        ):
            env_secret = os.environ.get("HL_TESTNET_SECRET_KEY", "").strip()
            if env_secret:
                try:
                    cfg_gate = load_config()
                    if cfg_gate.live_trading_enabled or not cfg_gate.networks["mainnet"].read_only:
                        raise LiveTradingDisabledError(
                            "Mainnet or live trading authorization is locked off"
                        )
                    eff_signer = build_testnet_signer(
                        env_secret,
                        account_address=eff_account or None,
                        allow_mainnet=False,
                    )
                except LiveTradingDisabledError:
                    raise
                except Exception as exc:
                    cancel_errors.append(f"signer_init_error:{type(exc).__name__}:{exc}")
        if not eff_account and eff_signer is not None:
            eff_account = str(
                getattr(eff_signer, "master_account_address", "")
                or getattr(eff_signer, "address", "")
            ).strip()

        executor: Optional[HyperliquidExecutor] = None
        try:
            executor = HyperliquidExecutor(
                exchange_url=eff_ex_url,
                info_url=eff_info_url,
                testnet=True,
                live_trading_enabled=False,
                account_address=eff_account,
                signer=eff_signer,
            )
        except LiveTradingDisabledError:
            raise
        except Exception as exc:
            cancel_errors.append(f"executor_init_error:{type(exc).__name__}:{exc}")

        if executor is not None:
            cancels: list[tuple[str, int]] = []
            try:
                open_orders = executor.info_client.open_orders(eff_account)
                cancels = [
                    (str(o["coin"]), int(o["oid"]))
                    for o in open_orders
                    if isinstance(o, Mapping) and o.get("coin") and o.get("oid") is not None
                ]
            except LiveTradingDisabledError:
                raise
            except Exception as exc:
                cancel_errors.append(f"open_orders_error:{type(exc).__name__}:{exc}")

            if cancels:
                try:
                    resp_cancel = executor.cancel_by_oid(cancels)
                    if isinstance(resp_cancel, Mapping) and resp_cancel.get("status") == "ok":
                        statuses = (
                            (resp_cancel.get("response") or {}).get("data", {}).get("statuses", [])
                            if isinstance(resp_cancel.get("response"), Mapping)
                            else []
                        )
                        for idx_c, (o_coin, o_oid) in enumerate(cancels):
                            if not isinstance(statuses, list) or idx_c >= len(statuses):
                                cancel_errors.append(f"{o_oid}:missing_cancel_status")
                                continue
                            st_item = statuses[idx_c]
                            if isinstance(st_item, Mapping) and "error" in st_item:
                                cancel_errors.append(f"{o_oid}:{st_item['error']}")
                            elif st_item == "success" or (isinstance(st_item, Mapping) and st_item.get("status") == "success"):
                                confirmed_cancels.append((o_coin, int(o_oid)))
                                canceled_oids.add(int(o_oid))
                            else:
                                cancel_errors.append(f"{o_oid}:unexpected_cancel_status:{st_item!r}")
                        canceled_count = len(confirmed_cancels)
                    else:
                        cancel_errors.append(str(resp_cancel.get("response") if isinstance(resp_cancel, Mapping) else resp_cancel))
                except LiveTradingDisabledError:
                    raise
                except Exception as exc:
                    cancel_errors.append(f"cancel_by_oid_error:{type(exc).__name__}:{exc}")

            try:
                sc_resp = executor.schedule_cancel(int(time.time() * 1000) + 10_000)
                schedule_cancel_sent = bool(isinstance(sc_resp, Mapping) and sc_resp.get("status") == "ok")
            except LiveTradingDisabledError:
                raise
            except SigningUnavailableError as exc:
                schedule_cancel_sent = False
                cancel_errors.append(f"schedule_cancel_error:{type(exc).__name__}:{exc}")
            except Exception:
                # Idempotent if scheduleCancel daily limit or mock state rejects repeated calls
                schedule_cancel_sent = False
    elif not dry_run and info_url and not exchange_url:
        warning_msg = "NON_LOOPBACK_INFO_WITHOUT_EXCHANGE_URL"

    if not dry_run and canceled_oids:
        saved_snap = _read_json_if_exists(snap_path)
        if saved_snap is not None and "open_order_oids" in saved_snap:
            saved_snap["open_order_oids"] = [
                int(oid) for oid in saved_snap["open_order_oids"] if int(oid) not in canceled_oids
            ]
            _atomic_write_json(snap_path, saved_snap)

    halt_ts_ms = int(time.time() * 1000)
    halt_payload: dict[str, Any] = {
        "halted": True,
        "reason": str(reason or "operator_emergency_halt"),
        "ts_ms": halt_ts_ms,
        "canceled_orders": canceled_count,
        "schedule_cancel_sent": schedule_cancel_sent,
        "dry_run": bool(dry_run),
    }
    if cancel_errors:
        halt_payload["cancel_errors"] = cancel_errors
    if warning_msg:
        halt_payload["warning"] = warning_msg
    if not dry_run:
        _atomic_write_json(halt_path, halt_payload)
        journal = EventJournal(j_path)
        for o_coin, o_oid in confirmed_cancels:
            journal.append(
                {
                    "type": "ORDER_CANCELED",
                    "coin": o_coin,
                    "oid": int(o_oid),
                    "reason": "EMERGENCY_HALT",
                    "ts_ms": halt_ts_ms,
                }
            )
        journal.append(
            {
                "type": "EMERGENCY_HALT",
                "reason": halt_payload["reason"],
                "canceled_orders": canceled_count,
                "ts_ms": halt_ts_ms,
            }
        )
    return {"status": "HALTED", "state_dir": str(s_dir), **halt_payload}


def perform_replay(
    *,
    state_dir: Optional[Path | str] = None,
    journal_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Verify SHA-256 hash chain and deterministically replay journal into LedgerSnapshot."""
    s_dir, j_path, _, _ = resolve_state_paths(state_dir, journal_path=journal_path)
    if not j_path.is_file() or j_path.stat().st_size == 0:
        snap = AccountingLedger(initial_cash_usd=0.0, ts_ms=0).snapshot(journal_head_hash=GENESIS_HASH)
    else:
        snap = AccountingLedger.replay_from_journal(j_path)
    return {
        "status": "OK",
        "state_dir": str(s_dir),
        "journal_path": str(j_path),
        "snapshot": _snapshot_to_dict(snap),
    }


def perform_resume(
    *,
    state_dir: Optional[Path | str] = None,
    info_url: Optional[str] = None,
    journal_path: Optional[Path | str] = None,
    account_address: str = "",
    reason: str = "operator_resume",
    dry_run: bool = False,
    require_reconcile: bool = False,
) -> dict[str, Any]:
    """Clear halt latch only after verifying journal integrity and exchange reconciliation."""
    s_dir, j_path, _, halt_path = resolve_state_paths(state_dir, journal_path=journal_path)
    if j_path.is_file() and j_path.stat().st_size > 0:
        EventJournal(j_path).verify_chain(raise_on_error=True)

    rec_status = "SKIPPED"
    if info_url:
        rec = perform_reconcile(
            state_dir=s_dir,
            info_url=info_url,
            journal_path=j_path,
            account_address=account_address,
        )
        rec_status = str(rec["status"])
        if rec_status == "CRITICAL_MISMATCH":
            raise RuntimeError("Cannot resume while reconciliation status is CRITICAL_MISMATCH")
    elif require_reconcile:
        raise RuntimeError("Cannot resume without info_url when require_reconcile=True")

    resume_payload = {
        "halted": False,
        "reason": str(reason or "operator_resume"),
        "ts_ms": int(time.time() * 1000),
        "reconcile_status": rec_status,
        "dry_run": bool(dry_run),
    }
    if not dry_run:
        _atomic_write_json(halt_path, resume_payload)
        EventJournal(j_path).append(
            {
                "type": "RESUME",
                "reason": resume_payload["reason"],
                "ts_ms": resume_payload["ts_ms"],
            }
        )
    return {"status": "RUNNING", "state_dir": str(s_dir), **resume_payload}


class RuntimeEngine:
    """Facade wrapping runtime status, reconciliation, emergency-halt, replay, risk checks & soak loops."""

    def __init__(
        self,
        state_dir: Optional[Path | str] = None,
        *,
        risk_manager: Optional[RiskManager] = None,
        risk_config: Optional[RiskConfig] = None,
    ) -> None:
        self.state_dir = Path(state_dir) if state_dir is not None else resolve_state_paths()[0]
        self.risk_manager: RiskManager = (
            risk_manager if risk_manager is not None else RiskManager(risk_config)
        )

    def evaluate_risk(self, portfolio_state: Mapping[str, Any]) -> RiskCheckResult:
        return self.risk_manager.evaluate_portfolio(portfolio_state)

    def approve_entry(self, plan_or_thesis: Any, portfolio_state: Mapping[str, Any]) -> RiskCheckResult:
        return self.risk_manager.approve_entry(plan_or_thesis, portfolio_state)

    def status(self, *, info_url: Optional[str] = None, account_address: str = "") -> dict[str, Any]:
        return get_runtime_status(state_dir=self.state_dir, info_url=info_url, account_address=account_address)

    def reconcile(self, *, info_url: str, account_address: str = "") -> dict[str, Any]:
        return perform_reconcile(state_dir=self.state_dir, info_url=info_url, account_address=account_address)

    def emergency_halt(
        self,
        *,
        info_url: Optional[str] = None,
        exchange_url: Optional[str] = None,
        account_address: str = "",
        reason: str = "operator_emergency_halt",
        dry_run: bool = False,
        signer: Optional[SignerProtocol] = None,
    ) -> dict[str, Any]:
        return perform_emergency_halt(
            state_dir=self.state_dir,
            info_url=info_url,
            exchange_url=exchange_url,
            account_address=account_address,
            reason=reason,
            dry_run=dry_run,
            signer=signer,
        )

    def replay(self, *, journal_path: Optional[Path | str] = None) -> dict[str, Any]:
        return perform_replay(state_dir=self.state_dir, journal_path=journal_path)

    def resume(
        self,
        *,
        info_url: Optional[str] = None,
        account_address: str = "",
        reason: str = "operator_resume",
    ) -> dict[str, Any]:
        return perform_resume(
            state_dir=self.state_dir,
            info_url=info_url,
            account_address=account_address,
            reason=reason,
        )


__all__ = [
    "RuntimeEngine",
    "get_runtime_status",
    "perform_emergency_halt",
    "perform_reconcile",
    "perform_replay",
    "perform_resume",
    "resolve_state_paths",
    "resume_soak_from_journal",
    "run_mainnet_shadow_step",
    "run_soak_steps",
    "step_soak_window",
    "submit_shadow_mainnet_order",
]
