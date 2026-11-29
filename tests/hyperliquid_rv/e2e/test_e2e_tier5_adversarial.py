"""Phase 2 Tier 5 white-box adversarial, bug-regression & coverage-hardening E2E suite.

Integrates all 50 deterministic pure Python 3.12 stdlib ``unittest`` cases across:
- Track 1 (31 tests): runtime/engine, execution/signals/state_machine/executor,
  ledger/journal/accounting/reconciler, exchange/specs/client/ws_feed, data/pit_store/collector,
  config, and operator CLIs (``BUG-1``..``BUG-9`` + Challenger 3 & hardened boundary regressions).
- Track 2 (19 tests): research/stats/regimes/universe/sleeves/backtest_sim/validation/tournament,
  portfolio/sizing/compounding/risk_manager, config/runbook/FINAL_17_POINT_REPORT parity,
  and PermissionGate compliance (``T5-2-01``..``T5-2-10`` + Challenger 3 & hardened boundary regressions).

Conventions:
- Pure Python 3.12 stdlib ``unittest`` only (zero external test deps, zero network calls).
- Dynamic symbol/CLI resolution via ``tests.hyperliquid_rv.e2e.harness`` or ``importlib``
  (zero static ``src.hyperliquid_rv`` imports, zero facade definitions).
- Zero forbidden diff patterns.
"""

from __future__ import annotations

import dataclasses
import importlib
import importlib.util
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock


def _find_repo_root() -> Path:
    env_root = os.environ.get("HL_RV_REPO_ROOT")
    if env_root and (Path(env_root) / "src" / "hyperliquid_rv").is_dir():
        return Path(env_root).resolve()
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / "src" / "hyperliquid_rv").is_dir() and (p / "tests" / "hyperliquid_rv" / "e2e").is_dir():
            return p
    cwd = Path.cwd().resolve()
    if (cwd / "src" / "hyperliquid_rv").is_dir():
        return cwd
    raise RuntimeError("Cannot locate repository root containing src/hyperliquid_rv")


REPO_ROOT = _find_repo_root()
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.hyperliquid_rv.e2e import harness  # noqa: E402

_HOUR_MS = 3_600_000
_BASE_TS_MS = 1_780_000_000_000


def _load_script_module(script_name: str, module_name: str):
    script_path = harness.require_cli(script_name, milestone="M6")
    spec = importlib.util.spec_from_file_location(module_name, str(script_path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load script spec: {script_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_l2(coin: str, mid: float, ts_ms: int, *, spread_bps: float = 4.0) -> dict[str, Any]:
    half = mid * (spread_bps / 20_000.0)
    bid = round(mid - half, 4)
    ask = round(mid + half, 4)
    return {
        "coin": coin,
        "time": int(ts_ms),
        "levels": [
            [{"px": f"{bid}", "sz": "10.0", "n": 2}],
            [{"px": f"{ask}", "sz": "10.0", "n": 2}],
        ],
    }


def _default_perp_meta() -> dict[str, Any]:
    return {
        "universe": [
            {"name": "BTC", "szDecimals": 4, "maxLeverage": 50, "onlyIsolated": False},
            {"name": "ETH", "szDecimals": 4, "maxLeverage": 50, "onlyIsolated": False},
        ]
    }


class _FakeInfoClient:
    def __init__(
        self,
        *,
        l2_fn,
        meta_fn=None,
        user_state_fn=None,
        spot_state_fn=None,
        open_orders_fn=None,
        order_status_fn=None,
        user_fills_by_time_fn=None,
    ) -> None:
        self._l2_fn = l2_fn
        self._meta_fn = meta_fn or (lambda: (_default_perp_meta(), [{"markPx": "50000"}, {"markPx": "2500"}]))
        self._user_state_fn = user_state_fn or (
            lambda addr: {
                "marginSummary": {"accountValue": "1000.0"},
                "withdrawable": "1000.0",
                "assetPositions": [],
            }
        )
        self._spot_state_fn = spot_state_fn or (lambda addr: {"balances": [{"coin": "USDC", "total": "1000.0"}]})
        self._open_orders_fn = open_orders_fn or (lambda addr: [])
        self._order_status_fn = order_status_fn or (lambda addr, oid: {"status": "unknownOid"})
        self._user_fills_by_time_fn = user_fills_by_time_fn or (lambda addr, start_time_ms=0, **_: [])
        self.l2_calls: list[str] = []

    def meta_and_asset_ctxs(self):
        return self._meta_fn()

    def l2_book(self, coin: str):
        self.l2_calls.append(coin)
        return self._l2_fn(coin)

    def clearinghouse_state(self, address: str):
        return self._user_state_fn(address)

    def spot_clearinghouse_state(self, address: str):
        return self._spot_state_fn(address)

    def open_orders(self, address: str):
        return self._open_orders_fn(address)

    def order_status(self, address: str, oid: int | str):
        return self._order_status_fn(address, oid)

    def user_fills_by_time(self, address: str, start_time_ms: int = 0, **kwargs: Any):
        return self._user_fills_by_time_fn(address, start_time_ms, **kwargs)


class _StatefulFakeExecutor:
    """Drop-in replacement for HyperliquidExecutor tracking live net positions."""

    def __init__(self, real_cls: type) -> None:
        self._real_cls = real_cls
        self.orders: list[dict[str, Any]] = []
        self.positions: dict[str, float] = {}
        self.next_oid = 100

    def deterministic_cloid(self, *args: Any, **kwargs: Any) -> str:
        return self._real_cls.deterministic_cloid(*args, **kwargs)

    def __call__(self, *args: Any, **kwargs: Any) -> "_StatefulFakeExecutor":
        return self

    def submit_order(
        self,
        *,
        coin: str,
        is_buy: bool,
        px: float,
        sz: float,
        tif: str = "Gtc",
        reduce_only: bool = False,
        cloid: str | None = None,
        position_abs_sz: float | None = None,
        grouping: str = "na",
        user: str | None = None,
    ) -> dict[str, Any]:
        self.next_oid += 1
        signed = float(sz) if is_buy else -float(sz)
        self.positions[coin] = round(self.positions.get(coin, 0.0) + signed, 10)
        if abs(self.positions[coin]) <= 1e-12:
            self.positions.pop(coin, None)
        self.orders.append(
            {
                "coin": coin,
                "is_buy": is_buy,
                "sz": float(sz),
                "px": float(px),
                "tif": tif,
                "reduce_only": bool(reduce_only),
                "cloid": cloid,
                "oid": self.next_oid,
            }
        )
        return {
            "status": "ok",
            "response": {
                "type": "order",
                "data": {
                    "statuses": [
                        {
                            "filled": {
                                "totalSz": str(sz),
                                "avgPx": str(px),
                                "oid": self.next_oid,
                            }
                        }
                    ]
                },
            },
        }


def _make_specs(
    universe_overrides: list[dict[str, Any]] | None = None,
    spot_meta: dict[str, Any] | None = None,
    perp_dexs: list[dict[str, Any] | None] | None = None,
    hip3_metas: dict[str, dict[str, Any]] | None = None,
):
    exchange_specs_reg = harness.require_contract("exchange.specs", "ExchangeSpecsRegistry", milestone="M1")
    perp_meta = {
        "universe": universe_overrides
        if universe_overrides is not None
        else [
            {"name": "BTC", "szDecimals": 4, "maxLeverage": 50, "onlyIsolated": False},
            {"name": "ETH", "szDecimals": 4, "maxLeverage": 50, "onlyIsolated": False},
            {"name": "ISO", "szDecimals": 2, "maxLeverage": 10, "onlyIsolated": True},
            {"name": "DEAD", "szDecimals": 2, "maxLeverage": 10, "isDelisted": True},
        ]
    }
    return exchange_specs_reg.from_info_payloads(
        perp_meta=perp_meta,
        spot_meta=spot_meta,
        perp_dexs=perp_dexs,
        hip3_metas=hip3_metas,
    )


def _make_bar(
    ts_ms: int,
    coin: str,
    close: float,
    *,
    volume: float = 1_000_000.0,
    funding_rate: float = 0.0,
    open_interest: float = 10_000_000.0,
    best_bid: float | None = None,
    best_ask: float | None = None,
    bid_depth_usd: float = 500_000.0,
    ask_depth_usd: float = 500_000.0,
    mark_px: float | None = None,
    oracle_px: float | None = None,
    event_ts_ms: int | None = None,
    receipt_ts_ms: int | None = None,
) -> Any:
    pit_bar_cls = harness.require_contract("src.hyperliquid_rv.data.pit_store", "PitBar", milestone="M1")
    c = float(close)
    b = float(best_bid) if best_bid is not None else c * 0.9999
    a = float(best_ask) if best_ask is not None else c * 1.0001
    ev = ts_ms if event_ts_ms is None else event_ts_ms
    rc = ev if receipt_ts_ms is None else receipt_ts_ms
    return pit_bar_cls(
        ts_ms=ts_ms,
        coin=coin,
        open=c,
        high=c * 1.001,
        low=c * 0.999,
        close=c,
        volume=volume,
        mark_px=c if mark_px is None else float(mark_px),
        oracle_px=c if oracle_px is None else float(oracle_px),
        funding_rate=funding_rate,
        open_interest=open_interest,
        best_bid=b,
        best_ask=a,
        bid_depth_usd=bid_depth_usd,
        ask_depth_usd=ask_depth_usd,
        event_ts_ms=ev,
        receipt_ts_ms=rc,
    )


def _make_t2_specs() -> dict[str, Any]:
    asset_spec_cls = harness.require_contract("src.hyperliquid_rv.exchange.specs", "AssetSpec", milestone="M1")
    return {
        "BTC": asset_spec_cls("BTC", 0, "perp", "", 5, 50, False, False, 0),
        "ETH": asset_spec_cls("ETH", 1, "perp", "", 4, 25, False, False, 0),
        "SOL": asset_spec_cls("SOL", 2, "perp", "", 2, 20, False, False, 0),
        "AVAX": asset_spec_cls("AVAX", 3, "perp", "", 2, 20, False, False, 0),
        "XTEN": asset_spec_cls("XTEN", 4, "perp", "", 0, 10, True, False, 0, margin_mode="isolated"),
        "OLD": asset_spec_cls("OLD", 5, "perp", "", 2, 10, False, True, 0),
    }


class _DummySigner:
    def sign_l1_action(
        self,
        action: dict[str, Any],
        nonce_ms: int,
        *,
        is_mainnet: bool,
        vault_address: str | None,
        expires_after_ms: int | None,
    ) -> dict[str, Any]:
        return {"r": "0x" + "11" * 32, "s": "0x" + "22" * 32, "v": 27}


_DUMMY_SIGNER = _DummySigner()


# ===========================================================================
# TRACK 1: RUNTIME, EXECUTION, LEDGER, EXCHANGE, DATA & CLI (31 TESTS)
# ===========================================================================


class TestTier5ConfirmedBugExposures(unittest.TestCase):
    """Regression verification for Track 1 confirmed bugs (BUG-1 through BUG-9)."""

    def test_bug1_stale_testnet_book_does_not_leak_into_execution_or_prev_ts(self) -> None:
        """BUG-1 (engine.py:333-391, 474): failed testnet validation must not leak partial books or pollute prev_t_book_ts."""
        run_soak_steps = harness.require_contract("runtime.engine", "run_soak_steps", milestone="M6")
        executor_cls = harness.require_contract("execution.executor", "HyperliquidExecutor", milestone="M4")
        engine_mod = sys.modules["src.hyperliquid_rv.runtime.engine"]
        base_ms = int(time.time() * 1000)

        def m_l2(coin: str) -> dict[str, Any]:
            mid = 50000.0 if coin == "BTC" else 2500.0
            return _make_l2(coin, mid, base_ms)

        step_counter = {"n": 0}

        def t_l2(coin: str) -> dict[str, Any]:
            mid = 50000.0 if coin == "BTC" else 2500.0
            if step_counter["n"] == 0:
                ts = base_ms + 1_000 if coin == "BTC" else base_ms - 150_000
            else:
                ts = base_ms + 500
            if coin == "ETH":
                step_counter["n"] += 1
            return _make_l2(coin, mid, ts)

        m_info = _FakeInfoClient(l2_fn=m_l2)
        t_info = _FakeInfoClient(l2_fn=t_l2)
        t_ex = _StatefulFakeExecutor(executor_cls)

        def info_factory(base_url: str = "", **_: Any):
            return m_info if "hyperliquid.xyz" in base_url else t_info

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(engine_mod, "InfoClient", side_effect=info_factory),
                mock.patch.object(engine_mod, "HyperliquidExecutor", t_ex),
                mock.patch.object(engine_mod.time, "sleep", return_value=None),
                mock.patch.object(engine_mod.time, "time", return_value=(base_ms + 2_000) / 1000.0),
            ):
                summary = run_soak_steps(
                    steps=2,
                    min_observations=1,
                    mainnet_info_url="https://api.hyperliquid.xyz",
                    testnet_info_url="https://api.hyperliquid-testnet.xyz",
                    exchange_url="https://api.hyperliquid-testnet.xyz",
                    state_dir=tmp,
                    journal_path=Path(tmp) / "journal.jsonl",
                    account_address="0x1111111111111111111111111111111111111111",
                    coins=["BTC", "ETH"],
                    notional_usd=50.0,
                    step_interval_sec=0.0,
                    signer=_DUMMY_SIGNER,
                    credentials_provisioned=True,
                )

        # Only step 0 failed testnet skew check; step 1 has monotonic base_ms+500 and must NOT fail regression.
        self.assertEqual(summary["health_alerts"], 1, f"Expected only 1 alert (step 0), got {summary}")

    def test_bug2a_single_step_soak_must_not_leave_orphan_testnet_position(self) -> None:
        """BUG-2a (engine.py:475-476, 555): steps=1 must not leave orphan open testnet positions."""
        run_soak_steps = harness.require_contract("runtime.engine", "run_soak_steps", milestone="M6")
        executor_cls = harness.require_contract("execution.executor", "HyperliquidExecutor", milestone="M4")
        engine_mod = sys.modules["src.hyperliquid_rv.runtime.engine"]
        base_ms = int(time.time() * 1000)

        m_info = _FakeInfoClient(l2_fn=lambda c: _make_l2(c, 50000.0 if c == "BTC" else 2500.0, base_ms))
        t_info = _FakeInfoClient(l2_fn=lambda c: _make_l2(c, 50000.0 if c == "BTC" else 2500.0, base_ms))
        t_ex = _StatefulFakeExecutor(executor_cls)

        def info_factory(base_url: str = "", **_: Any):
            return m_info if "hyperliquid.xyz" in base_url else t_info

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(engine_mod, "InfoClient", side_effect=info_factory),
                mock.patch.object(engine_mod, "HyperliquidExecutor", t_ex),
                mock.patch.object(engine_mod.time, "sleep", return_value=None),
                mock.patch.object(engine_mod.time, "time", return_value=(base_ms + 100) / 1000.0),
            ):
                run_soak_steps(
                    steps=1,
                    min_observations=1,
                    mainnet_info_url="https://api.hyperliquid.xyz",
                    testnet_info_url="https://api.hyperliquid-testnet.xyz",
                    exchange_url="https://api.hyperliquid-testnet.xyz",
                    state_dir=tmp,
                    journal_path=Path(tmp) / "journal.jsonl",
                    account_address="0x1111111111111111111111111111111111111111",
                    coins=["BTC", "ETH"],
                    notional_usd=50.0,
                    step_interval_sec=0.0,
                    signer=_DUMMY_SIGNER,
                    credentials_provisioned=True,
                )

        self.assertEqual(
            t_ex.positions,
            {},
            f"Single-step soak left orphan open positions on exchange: {t_ex.positions}",
        )

    def test_bug2b_sustained_outage_after_entry_must_flatten_orphan_positions(self) -> None:
        """BUG-2b (engine.py:393, 476, 555): sustained outage after step-0 entry must still flatten positions."""
        run_soak_steps = harness.require_contract("runtime.engine", "run_soak_steps", milestone="M6")
        executor_cls = harness.require_contract("execution.executor", "HyperliquidExecutor", milestone="M4")
        engine_mod = sys.modules["src.hyperliquid_rv.runtime.engine"]
        base_ms = int(time.time() * 1000)
        calls = {"m": 0}

        def m_l2(coin: str) -> dict[str, Any]:
            if coin == "BTC":
                calls["m"] += 1
            if calls["m"] >= 2:
                raise ConnectionError("Simulated sustained mainnet outage")
            return _make_l2(coin, 50000.0 if coin == "BTC" else 2500.0, base_ms)

        m_info = _FakeInfoClient(l2_fn=m_l2)
        t_info = _FakeInfoClient(l2_fn=lambda c: _make_l2(c, 50000.0 if c == "BTC" else 2500.0, base_ms))
        t_ex = _StatefulFakeExecutor(executor_cls)

        def info_factory(base_url: str = "", **_: Any):
            return m_info if "hyperliquid.xyz" in base_url else t_info

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(engine_mod, "InfoClient", side_effect=info_factory),
                mock.patch.object(engine_mod, "HyperliquidExecutor", t_ex),
                mock.patch.object(engine_mod.time, "sleep", return_value=None),
                mock.patch.object(engine_mod.time, "time", return_value=(base_ms + 100) / 1000.0),
            ):
                run_soak_steps(
                    steps=3,
                    min_observations=1,
                    mainnet_info_url="https://api.hyperliquid.xyz",
                    testnet_info_url="https://api.hyperliquid-testnet.xyz",
                    exchange_url="https://api.hyperliquid-testnet.xyz",
                    state_dir=tmp,
                    journal_path=Path(tmp) / "journal.jsonl",
                    account_address="0x1111111111111111111111111111111111111111",
                    coins=["BTC", "ETH"],
                    notional_usd=50.0,
                    step_interval_sec=0.0,
                    signer=_DUMMY_SIGNER,
                    credentials_provisioned=True,
                )

        self.assertEqual(
            t_ex.positions,
            {},
            f"Sustained mainnet outage after entry left orphan positions: {t_ex.positions}",
        )

    def test_bug3_resume_soak_from_journal_does_not_double_open_positions(self) -> None:
        """BUG-3 (engine.py:753): resume_soak_from_journal must replay SOAK_TRADE and exit without double-opening."""
        run_soak_steps = harness.require_contract("runtime.engine", "run_soak_steps", milestone="M6")
        resume_soak_from_journal = harness.require_contract("runtime.engine", "resume_soak_from_journal", milestone="M6")
        executor_cls = harness.require_contract("execution.executor", "HyperliquidExecutor", milestone="M4")
        engine_mod = sys.modules["src.hyperliquid_rv.runtime.engine"]
        base_ms = int(time.time() * 1000)

        m_info = _FakeInfoClient(l2_fn=lambda c: _make_l2(c, 50000.0 if c == "BTC" else 2500.0, base_ms))
        t_info = _FakeInfoClient(l2_fn=lambda c: _make_l2(c, 50000.0 if c == "BTC" else 2500.0, base_ms))
        t_ex = _StatefulFakeExecutor(executor_cls)

        def info_factory(base_url: str = "", **_: Any):
            return m_info if "hyperliquid.xyz" in base_url else t_info

        with tempfile.TemporaryDirectory() as tmp:
            jpath = Path(tmp) / "journal.jsonl"
            # Simulate an interrupted mid-soak crash right after step 0 opens positions
            with (
                mock.patch.object(engine_mod, "InfoClient", side_effect=info_factory),
                mock.patch.object(engine_mod, "HyperliquidExecutor", t_ex),
                mock.patch.object(engine_mod.time, "sleep", side_effect=RuntimeError("simulated mid-soak crash")),
                mock.patch.object(engine_mod.time, "time", return_value=(base_ms + 100) / 1000.0),
            ):
                with self.assertRaises(RuntimeError):
                    run_soak_steps(
                        steps=2,
                        min_observations=1,
                        mainnet_info_url="https://api.hyperliquid.xyz",
                        testnet_info_url="https://api.hyperliquid-testnet.xyz",
                        exchange_url="https://api.hyperliquid-testnet.xyz",
                        state_dir=tmp,
                        journal_path=jpath,
                        account_address="0x1111111111111111111111111111111111111111",
                        coins=["BTC", "ETH"],
                        notional_usd=50.0,
                        step_interval_sec=1.0,
                        signer=_DUMMY_SIGNER,
                        credentials_provisioned=True,
                    )

            pos_after_run1 = dict(t_ex.positions)
            self.assertTrue(pos_after_run1, "Precondition failed: interrupted run 1 did not open positions")

            with (
                mock.patch.object(engine_mod, "InfoClient", side_effect=info_factory),
                mock.patch.object(engine_mod, "HyperliquidExecutor", t_ex),
                mock.patch.object(engine_mod.time, "sleep", return_value=None),
                mock.patch.object(engine_mod.time, "time", return_value=(base_ms + 200) / 1000.0),
            ):
                resume_soak_from_journal(
                    steps=1,
                    min_observations=1,
                    mainnet_info_url="https://api.hyperliquid.xyz",
                    testnet_info_url="https://api.hyperliquid-testnet.xyz",
                    exchange_url="https://api.hyperliquid-testnet.xyz",
                    state_dir=tmp,
                    journal_path=jpath,
                    account_address="0x1111111111111111111111111111111111111111",
                    coins=["BTC", "ETH"],
                    notional_usd=50.0,
                    step_interval_sec=0.0,
                    signer=_DUMMY_SIGNER,
                    credentials_provisioned=True,
                )

        self.assertEqual(
            t_ex.positions,
            {},
            f"resume_soak_from_journal doubled/left positions instead of exiting: before={pos_after_run1}, after={t_ex.positions}",
        )

    def test_bug4_run_shadow_testnet_forwards_dotenv_account_address(self) -> None:
        """BUG-4 (run_shadow_testnet.py:160-169): .env account address must be forwarded into eff_account."""
        mod = _load_script_module("run_shadow_testnet.py", "hl_rv_run_shadow_testnet_bug4")
        load_config = harness.require_contract("config", "load_config", milestone="M1")
        real_cfg = load_config()
        captured: dict[str, Any] = {}

        def fake_soak(**kwargs):
            captured.update(kwargs)
            return {
                "status": "COMPLETE",
                "steps_completed": 1,
                "trades_executed": 1,
                "observations": 1,
                "health_alerts": 0,
                "discrepancy_telemetry": {},
                "three_way_summary": {},
            }

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            env_file = tmp_path / ".env"
            expected_addr = "0x1111111111111111111111111111111111111111"
            env_file.write_text(
                f"HL_TESTNET_ACCOUNT_ADDRESS={expected_addr}\n"
                "HL_TESTNET_SECRET_KEY=0x" + ("ab" * 32) + "\n",
                encoding="utf-8",
            )
            clean_env = {
                k: v
                for k, v in os.environ.items()
                if k not in {"HL_TESTNET_ACCOUNT_ADDRESS", "HL_TESTNET_SECRET_KEY"}
            }
            with (
                mock.patch.dict(os.environ, clean_env, clear=True),
                mock.patch.object(mod, "REPO_ROOT", tmp_path),
                mock.patch.object(mod, "load_config", return_value=real_cfg),
                mock.patch.object(mod, "run_soak_steps", side_effect=fake_soak),
            ):
                rc = mod.main(
                    [
                        "--max-steps",
                        "1",
                        "--state-dir",
                        str(tmp_path),
                        "--journal",
                        str(tmp_path / "j.jsonl"),
                        "--output-json",
                        str(tmp_path / "out.json"),
                    ]
                )

        self.assertEqual(rc, 0)
        self.assertEqual(
            captured.get("account_address"),
            expected_addr,
            f"Expected .env account_address {expected_addr!r} forwarded to run_soak_steps, got {captured.get('account_address')!r}",
        )

    def test_bug5_build_trade_thesis_enforces_deployer_fee_scale_and_spot_fees(self) -> None:
        """BUG-5 (signals.py:644-652): build_trade_thesis must enforce deployer_fee_scale and spot fees."""
        build_trade_thesis = harness.require_contract("execution.signals", "build_trade_thesis", milestone="M4")
        fee_sched_cls = harness.require_contract("exchange.specs", "FeeSchedule", milestone="M1")

        specs_1x = _make_specs(
            universe_overrides=[
                {"name": "ETH", "szDecimals": 4, "maxLeverage": 50, "onlyIsolated": False},
            ],
            perp_dexs=[None, {"name": "xyz"}],
            hip3_metas={
                "xyz": {
                    "universe": [
                        {"name": "xyz:HIP3", "szDecimals": 2, "maxLeverage": 20, "deployerFeeScale": 1.0},
                    ]
                }
            },
        )
        ctrl = build_trade_thesis(
            pair_id="xyz:HIP3-ETH",
            legs=("xyz:HIP3", "ETH"),
            specs=specs_1x,
            ref_prices={"xyz:HIP3": 100.0, "ETH": 2500.0},
            weights=(0.5, -0.5),
            zscore=-2.5,
            hedge_ratio=1.0,
            expected_gross_edge_bps=15.0,
            fee_schedule=fee_sched_cls(),
            maker_legs=0,
            taker_legs=2,
            expected_funding_bps=0.0,
            expected_slippage_bps=0.0,
            order_type="Ioc",
        )
        self.assertIsNotNone(ctrl, "Control with deployerFeeScale=1.0 must produce a TradeThesis")

        specs_10x = _make_specs(
            universe_overrides=[
                {"name": "ETH", "szDecimals": 4, "maxLeverage": 50, "onlyIsolated": False},
            ],
            perp_dexs=[None, {"name": "xyz"}],
            hip3_metas={
                "xyz": {
                    "universe": [
                        {"name": "xyz:HIP3", "szDecimals": 2, "maxLeverage": 20, "deployerFeeScale": 10.0},
                    ]
                }
            },
        )
        thesis = build_trade_thesis(
            pair_id="xyz:HIP3-ETH",
            legs=("xyz:HIP3", "ETH"),
            specs=specs_10x,
            ref_prices={"xyz:HIP3": 100.0, "ETH": 2500.0},
            weights=(0.5, -0.5),
            zscore=-2.5,
            hedge_ratio=1.0,
            expected_gross_edge_bps=15.0,
            fee_schedule=fee_sched_cls(),
            maker_legs=0,
            taker_legs=2,
            expected_funding_bps=0.0,
            expected_slippage_bps=0.0,
            order_type="Ioc",
        )
        self.assertIsNone(
            thesis,
            f"build_trade_thesis approved negative-edge HIP-3 trade because deployer_fee_scale=10.0 was ignored: {thesis}",
        )

        specs_spot = _make_specs(
            spot_meta={
                "tokens": [
                    {"index": 0, "name": "USDC", "szDecimals": 6},
                    {"index": 1, "name": "PURR", "szDecimals": 2},
                    {"index": 2, "name": "HFUN", "szDecimals": 2},
                ],
                "universe": [
                    {"index": 0, "name": "PURR/USDC", "tokens": [1, 0]},
                    {"index": 1, "name": "HFUN/USDC", "tokens": [2, 0]},
                ],
            }
        )
        spot_thesis = build_trade_thesis(
            pair_id="PURR-HFUN",
            legs=("PURR/USDC", "HFUN/USDC"),
            specs=specs_spot,
            ref_prices={"PURR/USDC": 1.0, "HFUN/USDC": 10.0},
            weights=(0.5, -0.5),
            zscore=-2.5,
            hedge_ratio=1.0,
            expected_gross_edge_bps=12.0,
            fee_schedule=fee_sched_cls(),
            maker_legs=0,
            taker_legs=2,
            expected_funding_bps=0.0,
            expected_slippage_bps=0.0,
            order_type="Ioc",
        )
        self.assertIsNone(
            spot_thesis,
            f"build_trade_thesis approved negative-edge spot trade (12.0 gross vs 14.0 spot fees): {spot_thesis}",
        )

    def test_bug6_reconciler_does_not_drop_spot_balance_on_same_coin_as_perp(self) -> None:
        """BUG-6 (reconciler.py:140-143): same-coin spot balance must not be silently dropped when perp exists."""
        reconcile_against_exchange = harness.require_contract(
            "ledger.reconciler", "reconcile_against_exchange", milestone="M5"
        )
        ledger_cls = harness.require_contract("ledger.accounting", "AccountingLedger", milestone="M5")

        info = _FakeInfoClient(
            l2_fn=lambda c: {},
            user_state_fn=lambda addr: {
                "marginSummary": {"accountValue": "1000.0"},
                "withdrawable": "1000.0",
                "assetPositions": [{"position": {"coin": "BTC", "szi": "0.5"}}],
            },
            spot_state_fn=lambda addr: {
                "balances": [
                    {"coin": "USDC", "total": "1000.0"},
                    {"coin": "BTC", "total": "0.25"},
                ]
            },
        )

        ledger = ledger_cls(initial_cash_usd=1000.0)
        ledger._positions["BTC"] = 0.5
        report = reconcile_against_exchange(
            ledger,
            info_client=info,
            account_address="0x1111111111111111111111111111111111111111",
        )
        self.assertNotEqual(
            report.status,
            "MATCH",
            f"Reconciler silently dropped 0.25 spot BTC and falsely reported status='MATCH': {report}",
        )

    def test_bug7_accounting_tid_zero_empty_closed_pnl_and_withdrawal_idempotency(self) -> None:
        """BUG-7 (accounting.py:184-202, 296-303): tid=0 collision, closedPnl='', DEPOSIT/WITHDRAWAL id collision."""
        ledger_cls = harness.require_contract("ledger.accounting", "AccountingLedger", milestone="M5")
        journal_cls = harness.require_contract("ledger.journal", "EventJournal", milestone="M5")

        ledger = ledger_cls(initial_cash_usd=1000.0)
        self.assertTrue(
            ledger.apply_fill({"tid": 0, "coin": "BTC", "side": "B", "sz": "0.1", "px": "50000.0", "fee": "0.0"})
        )
        self.assertFalse(
            ledger.apply_fill({"tid": 0, "coin": "BTC", "side": "B", "sz": "0.1", "px": "50000.0", "fee": "0.0"})
        )
        self.assertTrue(
            ledger.apply_fill({"coin": "BTC", "side": "B", "sz": "0.1", "px": "50000.0", "fee": "0.0"})
        )

        try:
            applied = ledger.apply_fill(
                {
                    "tid": 1,
                    "oid": 2,
                    "coin": "BTC",
                    "side": "B",
                    "sz": "0.1",
                    "px": "50000.0",
                    "closedPnl": "",
                    "fee": "1.0",
                    "time": 1_700_000_000_000,
                }
            )
        except ValueError as exc:
            self.fail(f"apply_fill crashed on closedPnl='': {exc}")
        self.assertTrue(applied)

        with tempfile.TemporaryDirectory() as tmp:
            j = journal_cls(Path(tmp) / "j.jsonl")
            j.append({"type": "DEPOSIT", "deposit_id": "tx-1", "amount_usd": 500.0}, ts_ms=1000)
            j.append({"type": "WITHDRAWAL", "withdrawal_id": "tx-1", "amount_usd": 200.0}, ts_ms=2000)
            snap = ledger_cls.replay_from_journal(Path(tmp) / "j.jsonl")
            self.assertAlmostEqual(snap.cash_usd, 300.0, places=6)

    def test_bug8_engine_mainnet_observation_survives_testnet_meta_outage(self) -> None:
        """BUG-8 (engine.py:280-318): testnet_info outage on meta_and_asset_ctxs must not break mainnet observation."""
        run_soak_steps = harness.require_contract("runtime.engine", "run_soak_steps", milestone="M6")
        engine_mod = sys.modules["src.hyperliquid_rv.runtime.engine"]
        base_ms = int(time.time() * 1000)

        m_info = _FakeInfoClient(l2_fn=lambda c: _make_l2(c, 50000.0 if c == "BTC" else 2500.0, base_ms))
        t_info = _FakeInfoClient(
            l2_fn=lambda c: _make_l2(c, 50000.0 if c == "BTC" else 2500.0, base_ms),
            meta_fn=lambda: (_ for _ in ()).throw(ConnectionError("testnet meta down")),
        )

        def info_factory(base_url: str = "", **_: Any):
            return m_info if "hyperliquid.xyz" in base_url else t_info

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(engine_mod, "InfoClient", side_effect=info_factory),
                mock.patch.object(engine_mod.time, "sleep", return_value=None),
                mock.patch.object(engine_mod.time, "time", return_value=(base_ms + 100) / 1000.0),
            ):
                summary = run_soak_steps(
                    steps=1,
                    min_observations=1,
                    mainnet_info_url="https://api.hyperliquid.xyz",
                    testnet_info_url="https://api.hyperliquid-testnet.xyz",
                    state_dir=tmp,
                    journal_path=Path(tmp) / "journal.jsonl",
                    coins=["BTC", "ETH"],
                    notional_usd=50.0,
                    step_interval_sec=0.0,
                )

        self.assertEqual(
            summary["observations"],
            1,
            f"Mainnet observation was killed by testnet meta_and_asset_ctxs outage: {summary}",
        )

    def test_bug9_perform_reconcile_cold_start_includes_spot_balances(self) -> None:
        """BUG-9 (engine.py:835-910): cold-start perform_reconcile must include spotClearinghouseState balances."""
        perform_reconcile = harness.require_contract("runtime.engine", "perform_reconcile", milestone="M6")
        engine_mod = sys.modules["src.hyperliquid_rv.runtime.engine"]

        info = _FakeInfoClient(
            l2_fn=lambda c: {},
            user_state_fn=lambda addr: {
                "marginSummary": {"accountValue": "1000.0"},
                "withdrawable": "1000.0",
                "assetPositions": [],
            },
            spot_state_fn=lambda addr: {
                "balances": [
                    {"coin": "USDC", "total": "1000.0"},
                    {"coin": "PURR", "total": "250.0"},
                ]
            },
        )

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(engine_mod, "InfoClient", return_value=info):
                rep = perform_reconcile(
                    state_dir=tmp,
                    info_url="https://api.hyperliquid-testnet.xyz",
                    account_address="0x1111111111111111111111111111111111111111",
                )

        self.assertEqual(
            rep["status"],
            "MATCH",
            f"Cold-start perform_reconcile seeded without spot balances and failed its own reconciliation: {rep}",
        )

    def test_bug6_bug9_canonical_spot_keying_perp_open_and_close_transitions(self) -> None:
        """Challenger 3 Finding 1 (reconciler.py:143, engine.py:1111): spot balances must stay canonically keyed under spot:{coin}."""
        perform_reconcile = harness.require_contract("runtime.engine", "perform_reconcile", milestone="M6")
        reconcile_against_exchange = harness.require_contract(
            "ledger.reconciler", "reconcile_against_exchange", milestone="M5"
        )
        journal_cls = harness.require_contract("ledger.journal", "EventJournal", milestone="M5")
        ledger_cls = harness.require_contract("ledger.accounting", "AccountingLedger", milestone="M5")
        engine_mod = sys.modules["src.hyperliquid_rv.runtime.engine"]

        # Case A: Perp+Spot cold-start -> close perp BTC while spot BTC=0.25 remains
        ch_positions = [{"position": {"coin": "BTC", "szi": "0.5", "entryPx": "50000.0", "unrealizedPnl": "0.0"}}]
        spot_balances = [{"coin": "USDC", "total": "1000.0"}, {"coin": "BTC", "total": "0.25"}]
        info_a = _FakeInfoClient(
            l2_fn=lambda c: {},
            user_state_fn=lambda addr: {"marginSummary": {"accountValue": "1000.0"}, "assetPositions": list(ch_positions)},
            spot_state_fn=lambda addr: {"balances": list(spot_balances)},
        )
        with tempfile.TemporaryDirectory() as tmp:
            jpath = Path(tmp) / "journal.jsonl"
            with mock.patch.object(engine_mod, "InfoClient", return_value=info_a):
                rep1 = perform_reconcile(
                    state_dir=tmp,
                    info_url="https://api.hyperliquid-testnet.xyz",
                    account_address="0x1111111111111111111111111111111111111111",
                )
            self.assertEqual(rep1["status"], "MATCH", rep1)
            snap1 = ledger_cls.replay_from_journal(jpath)
            self.assertEqual(snap1.open_positions, {"BTC": 0.5, "spot:BTC": 0.25})

            journal_cls(jpath).append(
                {"type": "FILL", "fill_id": "close-btc", "coin": "BTC", "side": "A", "sz": 0.5, "px": 50000.0, "fee_usd": 0.0, "realized_pnl_usd": 0.0}
            )
            ch_positions.clear()
            with mock.patch.object(engine_mod, "InfoClient", return_value=info_a):
                rep2 = perform_reconcile(
                    state_dir=tmp,
                    info_url="https://api.hyperliquid-testnet.xyz",
                    account_address="0x1111111111111111111111111111111111111111",
                )
            self.assertEqual(rep2["status"], "MATCH", rep2)
            self.assertEqual(rep2["position_diffs"], {})

        # Case B: Spot-only cold-start -> open perp BTC=0.5 via FILL without commingling
        ch_positions_b: list[dict[str, Any]] = []
        info_b = _FakeInfoClient(
            l2_fn=lambda c: {},
            user_state_fn=lambda addr: {"marginSummary": {"accountValue": "1000.0"}, "assetPositions": list(ch_positions_b)},
            spot_state_fn=lambda addr: {"balances": list(spot_balances)},
        )
        with tempfile.TemporaryDirectory() as tmp_b:
            jpath_b = Path(tmp_b) / "journal.jsonl"
            with mock.patch.object(engine_mod, "InfoClient", return_value=info_b):
                rep3 = perform_reconcile(
                    state_dir=tmp_b,
                    info_url="https://api.hyperliquid-testnet.xyz",
                    account_address="0x1111111111111111111111111111111111111111",
                )
            self.assertEqual(rep3["status"], "MATCH", rep3)
            snap3 = ledger_cls.replay_from_journal(jpath_b)
            self.assertEqual(snap3.open_positions, {"spot:BTC": 0.25})

            journal_cls(jpath_b).append(
                {"type": "FILL", "fill_id": "open-btc", "coin": "BTC", "side": "B", "sz": 0.5, "px": 50000.0, "fee_usd": 0.0, "realized_pnl_usd": 0.0}
            )
            ch_positions_b.append({"position": {"coin": "BTC", "szi": "0.5", "entryPx": "50000.0", "unrealizedPnl": "0.0"}})
            with mock.patch.object(engine_mod, "InfoClient", return_value=info_b):
                rep4 = perform_reconcile(
                    state_dir=tmp_b,
                    info_url="https://api.hyperliquid-testnet.xyz",
                    account_address="0x1111111111111111111111111111111111111111",
                )
            self.assertEqual(rep4["status"], "MATCH", rep4)
            self.assertEqual(rep4["position_diffs"], {})
            snap4 = ledger_cls.replay_from_journal(jpath_b)
            self.assertEqual(snap4.open_positions, {"spot:BTC": 0.25, "BTC": 0.5})

        # Case C: Legacy unprefixed POSITION_SEED matches when no perp exists, fails closed when perp also exists
        legacy_ledger = ledger_cls(initial_cash_usd=1000.0)
        legacy_ledger.record_position_seed("HYPE", 25.0, entry_px=20.0)
        info_legacy_ok = _FakeInfoClient(
            l2_fn=lambda c: {},
            user_state_fn=lambda addr: {"marginSummary": {"accountValue": "1000.0"}, "assetPositions": []},
            spot_state_fn=lambda addr: {"balances": [{"coin": "USDC", "total": "1000.0"}, {"coin": "HYPE", "total": "25.0"}]},
        )
        rep_legacy_ok = reconcile_against_exchange(legacy_ledger, info_client=info_legacy_ok, account_address="0xabc")
        self.assertEqual(rep_legacy_ok.status, "MATCH")

        info_legacy_perp = _FakeInfoClient(
            l2_fn=lambda c: {},
            user_state_fn=lambda addr: {
                "marginSummary": {"accountValue": "1000.0"},
                "assetPositions": [{"position": {"coin": "HYPE", "szi": "1.0"}}],
            },
            spot_state_fn=lambda addr: {"balances": [{"coin": "USDC", "total": "1000.0"}, {"coin": "HYPE", "total": "25.0"}]},
        )
        rep_legacy_perp = reconcile_against_exchange(legacy_ledger, info_client=info_legacy_perp, account_address="0xabc")
        self.assertEqual(rep_legacy_perp.status, "CRITICAL_MISMATCH")

    def test_bug2a_final_step_entry_guard_prevents_entry_after_earlier_outage(self) -> None:
        """Challenger 3 Finding 3 (engine.py:685): step_idx == total_steps - 1 must not open fresh entries after earlier outages."""
        run_soak_steps = harness.require_contract("runtime.engine", "run_soak_steps", milestone="M6")
        executor_cls = harness.require_contract("execution.executor", "HyperliquidExecutor", milestone="M4")
        engine_mod = sys.modules["src.hyperliquid_rv.runtime.engine"]
        base_ms = int(time.time() * 1000)
        calls = {"m": 0}

        def m_l2(coin: str) -> dict[str, Any]:
            if coin == "BTC":
                calls["m"] += 1
            if calls["m"] == 1:
                raise ConnectionError("Simulated step-0 mainnet outage")
            return _make_l2(coin, 50000.0 if coin == "BTC" else 2500.0, base_ms)

        m_info = _FakeInfoClient(l2_fn=m_l2)
        t_info = _FakeInfoClient(l2_fn=lambda c: _make_l2(c, 50000.0 if c == "BTC" else 2500.0, base_ms))
        t_ex = _StatefulFakeExecutor(executor_cls)

        def info_factory(base_url: str = "", **_: Any):
            return m_info if "hyperliquid.xyz" in base_url else t_info

        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(engine_mod, "InfoClient", side_effect=info_factory),
                mock.patch.object(engine_mod, "HyperliquidExecutor", t_ex),
                mock.patch.object(engine_mod.time, "sleep", return_value=None),
                mock.patch.object(engine_mod.time, "time", return_value=(base_ms + 100) / 1000.0),
            ):
                summary = run_soak_steps(
                    steps=2,
                    min_observations=1,
                    mainnet_info_url="https://api.hyperliquid.xyz",
                    testnet_info_url="https://api.hyperliquid-testnet.xyz",
                    exchange_url="https://api.hyperliquid-testnet.xyz",
                    state_dir=tmp,
                    journal_path=Path(tmp) / "journal.jsonl",
                    account_address="0x1111111111111111111111111111111111111111",
                    coins=["BTC", "ETH"],
                    notional_usd=50.0,
                    step_interval_sec=0.0,
                    signer=_DUMMY_SIGNER,
                    credentials_provisioned=True,
                )

        self.assertEqual(summary["observations"], 1)
        self.assertEqual(summary["health_alerts"], 1)
        self.assertEqual(summary["trades_executed"], 0)
        self.assertEqual(len(t_ex.orders), 0)
        self.assertEqual(t_ex.positions, {})


class TestTier5RuntimeAndCliHardened(unittest.TestCase):
    """Uncovered boundary/error paths in runtime/{engine,monitor} and scripts/hyperliquid_rv."""

    def test_run_shadow_testnet_strict_cli_rejections_and_dry_run_zero_http(self) -> None:
        script = harness.require_cli("run_shadow_testnet.py", milestone="M6")
        bad_invocations = [
            ["--exchange-url", "https://api.hyperliquid.xyz", "--dry-run"],
            ["--network", "mainnet", "--dry-run"],
            ["--notional-usd", "0", "--dry-run"],
            ["--notional-usd", "nan", "--dry-run"],
            ["--step-interval-sec", "-0.1", "--dry-run"],
            ["--step-interval-sec", "inf", "--dry-run"],
            ["--coins", " , ", "--dry-run"],
            ["--max-observations", "0", "--dry-run"],
            ["--max-steps", "0", "--dry-run"],
            ["--min-observations", "-1", "--dry-run"],
            ["--min-trades", "-1", "--dry-run"],
        ]
        for argv in bad_invocations:
            with self.subTest(argv=argv):
                proc = subprocess.run(
                    [sys.executable, str(script), *argv],
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(proc.returncode, 2, f"Expected exit 2 for {argv}, got {proc.returncode}: {proc.stderr}")

        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--dry-run",
                    "--mock-url",
                    "http://127.0.0.1:1",
                    "--state-dir",
                    tmp,
                    "--journal",
                    str(Path(tmp) / "j.jsonl"),
                    "--output-json",
                    str(Path(tmp) / "out.json"),
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "DRY_RUN")
            self.assertEqual(payload["mainnet_exchange_calls"], 0)

    def test_run_shadow_testnet_tampered_journal_fails_closed(self) -> None:
        script = harness.require_cli("run_shadow_testnet.py", milestone="M6")
        with tempfile.TemporaryDirectory() as tmp:
            jpath = Path(tmp) / "j.jsonl"
            jpath.write_text('{"seq":0,"prev_hash":"0","hash":"bad","ts_ms":1,"type":"X"}\n', encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--max-steps",
                    "1",
                    "--state-dir",
                    tmp,
                    "--journal",
                    str(jpath),
                    "--output-json",
                    str(Path(tmp) / "out.json"),
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 1, proc.stderr)

    def test_collect_data_cli_dry_run_with_coins_zero_network(self) -> None:
        script = harness.require_cli("collect_data.py", milestone="M1")
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--dry-run",
                    "--coins",
                    "BTC,ETH",
                    "--data-dir",
                    tmp,
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["dry_run"])
            self.assertEqual(payload["coins"], ["BTC", "ETH"])

    def test_monitor_rejects_non_finite_and_negative_and_checks_min_trades(self) -> None:
        compute_discrepancy_telemetry = harness.require_contract(
            "runtime.monitor", "compute_discrepancy_telemetry", milestone="M6"
        )
        evaluate_soak_completeness = harness.require_contract(
            "runtime.monitor", "evaluate_soak_completeness", milestone="M6"
        )
        build_three_way_soak_summary = harness.require_contract(
            "runtime.monitor", "build_three_way_soak_summary", milestone="M6"
        )

        with self.assertRaises(ValueError):
            compute_discrepancy_telemetry(float("nan"), 0.0, 0.0, 1)
        with self.assertRaises(ValueError):
            compute_discrepancy_telemetry(0.0, 0.0, 0.0, -1)
        with self.assertRaises(ValueError):
            build_three_way_soak_summary(
                theoretical_pnl_usd=0.0,
                simulated_pnl_usd=0.0,
                testnet_pnl_usd=float("inf"),
                observations_count=1,
                min_observations=1,
            )

        res = evaluate_soak_completeness(
            observations=5,
            min_observations=3,
            trades_executed=0,
            min_trades=1,
        )
        self.assertEqual(res["status"], "INCOMPLETE")
        self.assertFalse(res["complete"])

    def test_ops_cli_reconcile_missing_url_dry_run_and_tampered_journal(self) -> None:
        script = harness.require_cli("ops_cli.py", milestone="M6")
        perform_emergency_halt = harness.require_contract("runtime.engine", "perform_emergency_halt", milestone="M6")
        perform_resume = harness.require_contract("runtime.engine", "perform_resume", milestone="M6")

        with tempfile.TemporaryDirectory() as tmp:
            jpath = Path(tmp) / "j.jsonl"
            sdir = Path(tmp)

            p_rec = subprocess.run(
                [sys.executable, str(script), "reconcile", "--state-dir", str(sdir), "--journal", str(jpath)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(p_rec.returncode, 2)

            p_halt_dry = subprocess.run(
                [sys.executable, str(script), "emergency-halt", "--dry-run", "--state-dir", str(sdir), "--journal", str(jpath)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(p_halt_dry.returncode, 0, p_halt_dry.stderr)
            self.assertFalse(jpath.exists())

            p_halt = subprocess.run(
                [sys.executable, str(script), "emergency-halt", "--state-dir", str(sdir), "--journal", str(jpath)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(p_halt.returncode, 0, p_halt.stderr)
            raw = jpath.read_text(encoding="utf-8")
            jpath.write_text(raw.replace("EMERGENCY_HALT", "TAMPERED_EVT"), encoding="utf-8")

            p_res = subprocess.run(
                [sys.executable, str(script), "resume", "--state-dir", str(sdir), "--journal", str(jpath)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(p_res.returncode, 1, p_res.stderr)
            halt_flag = Path(sdir) / "halt_state.json"
            self.assertTrue(halt_flag.exists())
            self.assertTrue(json.loads(halt_flag.read_text(encoding="utf-8"))["halted"])

            p_stat = subprocess.run(
                [sys.executable, str(script), "status", "--state-dir", str(sdir), "--journal", str(jpath)],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(p_stat.returncode, 0, p_stat.stderr)
            self.assertFalse(json.loads(p_stat.stdout)["journal_valid"])

            res_halt = perform_emergency_halt(
                state_dir=Path(tmp) / "s2",
                journal_path=Path(tmp) / "j2.jsonl",
                info_url="https://api.hyperliquid-testnet.xyz",
                exchange_url=None,
            )
            self.assertEqual(res_halt.get("warning"), "NON_LOOPBACK_INFO_WITHOUT_EXCHANGE_URL")

            with self.assertRaises(RuntimeError):
                perform_resume(state_dir=Path(tmp) / "s2", journal_path=Path(tmp) / "j2.jsonl", require_reconcile=True)


class TestTier5ExecutionHardened(unittest.TestCase):
    """Uncovered branches in execution/{state_machine,signals,executor}."""

    def test_state_machine_terminal_flat_exiting_unwinding_and_nan_rejection(self) -> None:
        exec_state_enum = harness.require_contract("execution.state_machine", "PairExecutionState", milestone="M4")
        sm_cls = harness.require_contract(
            "execution.state_machine", "PairExecutionStateMachine", milestone="M4"
        )
        inv_trans_err = harness.require_contract(
            "execution.state_machine", "InvalidStateTransitionError", milestone="M4"
        )

        sm = sm_cls(thesis_id="t1", pair_id="p1")
        sm.on_leg1_submitted("0x" + "11" * 16)
        sm.on_leg1_filled(0.1)
        sm.on_hedging_submitted("0x" + "22" * 16)
        sm.on_hedged(0.1)
        sm.on_exiting(cloid="0x" + "33" * 16)
        sm.on_flat()
        self.assertEqual(sm.state, exec_state_enum.FLAT)
        for target in exec_state_enum:
            with self.assertRaises(inv_trans_err):
                sm._transition(target)

        sm2 = sm_cls(thesis_id="t2", pair_id="p2")
        sm2.on_failed(reason="test_fail")
        sm2.on_unwinding(cloid="0x" + "44" * 16)
        sm2.on_flat()
        self.assertEqual(sm2.state, exec_state_enum.FLAT)

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sm.json"
            sm2.save_atomic(p)
            loaded = sm_cls.load_from_file(p)
            self.assertEqual(loaded.state, exec_state_enum.FLAT)
            self.assertEqual(loaded.unwind_cloid, "0x" + "44" * 16)

            sm2.leg1_avg_px = float("nan")
            with self.assertRaises(ValueError):
                sm2.save_atomic(p)

    def test_signals_only_isolated_delisted_unknown_zscore_and_stop_z(self) -> None:
        build_trade_thesis = harness.require_contract("execution.signals", "build_trade_thesis", milestone="M4")
        fee_sched_cls = harness.require_contract("exchange.specs", "FeeSchedule", milestone="M1")
        specs = _make_specs()
        fees = fee_sched_cls()
        ref = {"ISO": 10.0, "ETH": 2500.0, "DEAD": 10.0, "BTC": 50000.0}

        self.assertIsNone(
            build_trade_thesis(
                pair_id="ISO-ETH",
                legs=("ISO", "ETH"),
                ref_prices=ref,
                weights=(0.5, -0.5),
                hedge_ratio=1.0,
                zscore=-2.5,
                expected_gross_edge_bps=30.0,
                fee_schedule=fees,
                specs=specs,
                margin_mode="cross",
                expected_funding_bps=0.0,
                expected_slippage_bps=0.0,
            )
        )
        ok_iso = build_trade_thesis(
            pair_id="ISO-ETH",
            legs=("ISO", "ETH"),
            ref_prices=ref,
            weights=(0.5, -0.5),
            hedge_ratio=1.0,
            zscore=-2.5,
            expected_gross_edge_bps=30.0,
            fee_schedule=fees,
            specs=specs,
            margin_mode="isolated",
            expected_funding_bps=0.0,
            expected_slippage_bps=0.0,
        )
        self.assertIsNotNone(ok_iso)

        self.assertIsNone(
            build_trade_thesis(
                pair_id="DEAD-ETH",
                legs=("DEAD", "ETH"),
                ref_prices=ref,
                weights=(0.5, -0.5),
                hedge_ratio=1.0,
                zscore=-2.5,
                expected_gross_edge_bps=30.0,
                fee_schedule=fees,
                specs=specs,
                expected_funding_bps=0.0,
                expected_slippage_bps=0.0,
            )
        )
        self.assertIsNone(
            build_trade_thesis(
                pair_id="UNKNOWN-ETH",
                legs=("UNKNOWN_COIN", "ETH"),
                ref_prices={"UNKNOWN_COIN": 1.0, "ETH": 2500.0},
                weights=(0.5, -0.5),
                hedge_ratio=1.0,
                zscore=-2.5,
                expected_gross_edge_bps=30.0,
                fee_schedule=fees,
                specs=specs,
                expected_funding_bps=0.0,
                expected_slippage_bps=0.0,
            )
        )

        self.assertIsNone(
            build_trade_thesis(
                pair_id="BTC-ETH",
                legs=("BTC", "ETH"),
                ref_prices=ref,
                weights=(0.5, -0.5),
                hedge_ratio=1.0,
                zscore=-1.0,
                expected_gross_edge_bps=None,
                fee_schedule=fees,
                specs=specs,
                expected_funding_bps=0.0,
                expected_slippage_bps=0.0,
            )
        )
        self.assertIsNone(
            build_trade_thesis(
                pair_id="BTC-ETH",
                legs=("BTC", "ETH"),
                ref_prices=ref,
                weights=(0.5, -0.5),
                hedge_ratio=1.0,
                zscore=-2.5,
                expected_gross_edge_bps=30.0,
                fee_schedule=fees,
                specs=specs,
                expected_funding_bps=0.0,
                expected_slippage_bps=0.0,
                stop_z=-1.0,
            )
        )

    def test_executor_risk_gate_retry_recovery_and_order_guards(self) -> None:
        executor_cls = harness.require_contract("execution.executor", "HyperliquidExecutor", milestone="M4")
        call_with_retry = harness.require_contract("execution.executor", "_call_with_retry", milestone="M4")
        ex_client_cls = harness.require_contract("exchange.client", "ExchangeClient", milestone="M1")
        hl_api_err = harness.require_contract("exchange.client", "HyperliquidApiError", milestone="M1")
        live_disabled_err = harness.require_contract("execution.executor", "LiveTradingDisabledError", milestone="M4")
        exec_state_enum = harness.require_contract("execution.state_machine", "PairExecutionState", milestone="M4")
        execute_pair_entry = harness.require_contract("execution.executor", "execute_pair_entry", milestone="M4")
        check_open_order_wall = harness.require_contract("execution.executor", "check_open_order_wall", milestone="M4")
        rm_cls = harness.require_contract("portfolio.risk_manager", "RiskManager", milestone="M3")

        specs = _make_specs()
        fake_info = _FakeInfoClient(l2_fn=lambda c: _make_l2(c, 50000.0 if c == "BTC" else 2500.0, int(time.time() * 1000)))

        with self.assertRaises(live_disabled_err):
            ex_client_cls(specs, testnet=False, live_trading_enabled=True, signer=_DUMMY_SIGNER)

        ex_client = ex_client_cls(specs, testnet=True, signer=_DUMMY_SIGNER)
        rm = rm_cls()
        executor = executor_cls(
            specs,
            testnet=True,
            exchange_client=ex_client,
            info_client=fake_info,
            account_address="0x1111111111111111111111111111111111111111",
            risk_manager=rm,
            portfolio_state={"equity_usd": 1000.0, "margin_mode": "cross"},
        )
        executor._enforce_risk_gate_for_order(coin="BTC", is_buy=True, px=50000.0, sz=0.002, reduce_only=False)
        with self.assertRaisesRegex(RuntimeError, "ASSET_DELISTED"):
            executor._enforce_risk_gate_for_order(coin="DEAD", is_buy=True, px=10.0, sz=2.0, reduce_only=False)
        with self.assertRaisesRegex(RuntimeError, "ONLY_ISOLATED_CROSS_FORBIDDEN"):
            executor._enforce_risk_gate_for_order(coin="ISO", is_buy=True, px=10.0, sz=2.0, reduce_only=False)

        with self.assertRaises(ValueError):
            executor.submit_order(coin="BTC", is_buy=True, px=50000.0, sz=0.002, tif="BAD_TIF")
        with self.assertRaises(ValueError):
            executor.schedule_cancel(int(time.time() * 1000) + 100)
        with mock.patch.object(ex_client, "cancel_by_cloid", return_value={"status": "ok"}):
            self.assertEqual(executor.cancel_by_cloid([("BTC", "0x" + ("11" * 16))])["status"], "ok")

        cl_rest = "0x" + ("aa" * 16)
        rec_info_open = _FakeInfoClient(
            l2_fn=lambda c: {},
            order_status_fn=lambda addr, oid: {
                "status": "order",
                "order": {"status": "open", "order": {"oid": 777, "cloid": cl_rest}},
            },
        )
        res_rec = call_with_retry(
            lambda: (_ for _ in ()).throw(TimeoutError("read timeout")),
            max_retries=1,
            backoff_base_sec=0.0,
            info_client=rec_info_open,
            user="0x1111111111111111111111111111111111111111",
            cloid=cl_rest,
        )
        self.assertEqual(res_rec["status"], "ok")
        self.assertIn("resting", res_rec["response"]["data"]["statuses"][0])

        cl_fill = "0x" + ("bb" * 16)
        rec_info_filled = _FakeInfoClient(
            l2_fn=lambda c: {},
            order_status_fn=lambda addr, oid: {
                "status": "order",
                "order": {"status": "filled", "order": {"oid": 888, "origSz": "0.1", "limitPx": "50000"}},
            },
            user_fills_by_time_fn=lambda addr, start_time_ms=0, **_: [
                {"cloid": cl_fill, "oid": 888, "sz": "0.1", "px": "49950.0"}
            ],
        )
        res_fill = call_with_retry(
            lambda: (_ for _ in ()).throw(TimeoutError("read timeout")),
            max_retries=1,
            backoff_base_sec=0.0,
            info_client=rec_info_filled,
            user="0x1111111111111111111111111111111111111111",
            cloid=cl_fill,
        )
        self.assertEqual(res_fill["response"]["data"]["statuses"][0]["filled"]["avgPx"], "49950")

        with self.assertRaises(hl_api_err):
            call_with_retry(
                lambda: (_ for _ in ()).throw(hl_api_err(429, "rate limited")),
                max_retries=1,
                backoff_base_sec=0.0,
            )

        self.assertTrue(check_open_order_wall(999, limit=1000))
        with tempfile.TemporaryDirectory() as tmp:
            with harness.MockHyperliquidServer() as srv:
                self.assertFalse(
                    check_open_order_wall(
                        1000,
                        limit=1000,
                        exchange_url=srv.exchange_url,
                        info_url=srv.info_url,
                        user="0x1111111111111111111111111111111111111111",
                    )
                )
                res = execute_pair_entry(
                    pair_id="BTC-ETH",
                    legs=("BTC", "ETH"),
                    sizes=(0.01, -0.2),
                    exchange_url=srv.exchange_url,
                    info_url=srv.info_url,
                    tif="Ioc",
                    state_dir=tmp,
                    specs=specs,
                    account_address="0x1111111111111111111111111111111111111111",
                )
                self.assertIn(
                    res.state,
                    {
                        exec_state_enum.HEDGED,
                        exec_state_enum.LEG1_SUBMITTED,
                        exec_state_enum.FLAT,
                        exec_state_enum.FAILED,
                    },
                )

    def test_signals_and_executor_enforce_strict_margin_mode_allowlist(self) -> None:
        """Challenger 3 Finding 2 (signals.py:349-361, executor.py:494-499): reject non-canonical margin_mode strings."""
        build_trade_thesis = harness.require_contract("execution.signals", "build_trade_thesis", milestone="M4")
        fee_sched_cls = harness.require_contract("exchange.specs", "FeeSchedule", milestone="M1")
        executor_cls = harness.require_contract("execution.executor", "HyperliquidExecutor", milestone="M4")
        ex_client_cls = harness.require_contract("exchange.client", "ExchangeClient", milestone="M1")

        specs = _make_specs()
        fees = fee_sched_cls()
        ref = {"ISO": 10.0, "ETH": 2500.0, "BTC": 50000.0}

        for bad_mode in ("cross_margin", "unified", "   "):
            self.assertIsNone(
                build_trade_thesis(
                    pair_id="ISO-ETH",
                    legs=("ISO", "ETH"),
                    ref_prices=ref,
                    weights=(0.5, -0.5),
                    hedge_ratio=1.0,
                    zscore=-2.5,
                    expected_gross_edge_bps=30.0,
                    fee_schedule=fees,
                    specs=specs,
                    margin_mode=bad_mode,
                    expected_funding_bps=0.0,
                    expected_slippage_bps=0.0,
                ),
                f"build_trade_thesis bypassed only_isolated with margin_mode={bad_mode!r}",
            )
            self.assertIsNone(
                build_trade_thesis(
                    pair_id="BTC-ETH",
                    legs=("BTC", "ETH"),
                    ref_prices=ref,
                    weights=(0.5, -0.5),
                    hedge_ratio=1.0,
                    zscore=-2.5,
                    expected_gross_edge_bps=30.0,
                    fee_schedule=fees,
                    specs=specs,
                    margin_mode=bad_mode,
                    expected_funding_bps=0.0,
                    expected_slippage_bps=0.0,
                ),
                f"build_trade_thesis accepted invalid margin_mode={bad_mode!r}",
            )

        class _MinRiskManager:
            state = "RUNNING"

        ex_client = ex_client_cls(specs, testnet=True, signer=_DUMMY_SIGNER)
        fake_info = _FakeInfoClient(l2_fn=lambda c: {})
        for bad_mode in ("cross_margin", "unified", "   "):
            executor = executor_cls(
                specs,
                testnet=True,
                exchange_client=ex_client,
                info_client=fake_info,
                account_address="0x1111111111111111111111111111111111111111",
                risk_manager=_MinRiskManager(),
                portfolio_state={"equity_usd": 1000.0, "margin_mode": bad_mode},
            )
            with self.assertRaisesRegex(RuntimeError, "INVALID_MARGIN_MODE"):
                executor._enforce_risk_gate_for_order(coin="ISO", is_buy=True, px=10.0, sz=2.0, reduce_only=False)
            with self.assertRaisesRegex(RuntimeError, "INVALID_MARGIN_MODE"):
                executor._enforce_risk_gate_for_order(coin="BTC", is_buy=True, px=50000.0, sz=0.002, reduce_only=False)

        executor_iso = executor_cls(
            specs,
            testnet=True,
            exchange_client=ex_client,
            info_client=fake_info,
            account_address="0x1111111111111111111111111111111111111111",
            risk_manager=_MinRiskManager(),
            portfolio_state={"equity_usd": 1000.0, "margin_mode": "isolated"},
        )
        executor_iso._enforce_risk_gate_for_order(coin="ISO", is_buy=True, px=10.0, sz=2.0, reduce_only=False)


class TestTier5LedgerHardened(unittest.TestCase):
    """Uncovered paths in ledger/{journal,accounting,reconciler}."""

    def test_journal_corruption_blank_line_truncated_tail_prev_hash_and_seq_gap(self) -> None:
        journal_cls = harness.require_contract("ledger.journal", "EventJournal", milestone="M5")
        verify_journal_chain = harness.require_contract("ledger.journal", "verify_journal_chain", milestone="M5")

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "j.jsonl"
            j = journal_cls(p)
            j.append({"type": "A"}, ts_ms=1)
            j.append({"type": "B"}, ts_ms=2)
            lines = p.read_text(encoding="utf-8").splitlines()

            p_blank = Path(tmp) / "blank.jsonl"
            p_blank.write_text(lines[0] + "\n\n" + lines[1] + "\n", encoding="utf-8")
            self.assertFalse(verify_journal_chain(p_blank))

            p_trunc = Path(tmp) / "trunc.jsonl"
            p_trunc.write_text(lines[0] + "\n" + lines[1], encoding="utf-8")
            self.assertFalse(verify_journal_chain(p_trunc))

            rec0 = json.loads(lines[0])
            rec0["prev_hash"] = "tampered"
            p_prev = Path(tmp) / "prev.jsonl"
            p_prev.write_text(json.dumps(rec0) + "\n" + lines[1] + "\n", encoding="utf-8")
            self.assertFalse(verify_journal_chain(p_prev))

            rec1 = json.loads(lines[1])
            rec1["seq"] = 99
            p_gap = Path(tmp) / "gap.jsonl"
            p_gap.write_text(lines[0] + "\n" + json.dumps(rec1) + "\n", encoding="utf-8")
            self.assertFalse(verify_journal_chain(p_gap))

    def test_accounting_average_in_position_flips_and_full_close(self) -> None:
        ledger_cls = harness.require_contract("ledger.accounting", "AccountingLedger", milestone="M5")
        ledger = ledger_cls(initial_cash_usd=10_000.0)

        ledger.apply_fill({"tid": 1, "coin": "ETH", "side": "B", "sz": "1.0", "px": "100.0", "fee": "0.0"})
        ledger.apply_fill({"tid": 2, "coin": "ETH", "side": "B", "sz": "1.0", "px": "200.0", "fee": "0.0"})
        self.assertAlmostEqual(ledger.positions["ETH"], 2.0)
        self.assertAlmostEqual(ledger._avg_entry_px["ETH"], 150.0)

        ledger.apply_fill({"tid": 3, "coin": "ETH", "side": "A", "sz": "3.0", "px": "250.0", "fee": "0.0"})
        self.assertAlmostEqual(ledger.positions["ETH"], -1.0)
        self.assertAlmostEqual(ledger._avg_entry_px["ETH"], 250.0)
        self.assertAlmostEqual(ledger._realized_pnl_usd, 200.0)

        ledger.apply_fill({"tid": 4, "coin": "ETH", "side": "B", "sz": "2.0", "px": "200.0", "fee": "0.0"})
        self.assertAlmostEqual(ledger.positions["ETH"], 1.0)
        self.assertAlmostEqual(ledger._avg_entry_px["ETH"], 200.0)
        self.assertAlmostEqual(ledger._realized_pnl_usd, 250.0)

        ledger.apply_fill({"tid": 5, "coin": "ETH", "side": "A", "sz": "1.0", "px": "200.0", "fee": "0.0"})
        self.assertEqual(ledger.positions.get("ETH", 0.0), 0.0)

    def test_reconciler_simultaneous_missing_and_phantom_positions(self) -> None:
        reconcile_cash_and_positions = harness.require_contract(
            "ledger.reconciler", "reconcile_cash_and_positions", milestone="M5"
        )
        rep = reconcile_cash_and_positions(
            local_cash_usd=1000.0,
            exchange_cash_usd=1000.0,
            local_positions={"BTC": 0.5},
            exchange_positions={"ETH": 2.0},
        )
        self.assertEqual(rep.status, "CRITICAL_MISMATCH")
        self.assertIn("BTC", rep.position_diffs)
        self.assertIn("ETH", rep.position_diffs)

    def test_accounting_closed_pnl_none_falls_back_to_realized_pnl_usd(self) -> None:
        """Challenger 3 Finding 4 (accounting.py:191, 333): closedPnl=None must fall back to realized_pnl_usd."""
        ledger_cls = harness.require_contract("ledger.accounting", "AccountingLedger", milestone="M5")
        journal_cls = harness.require_contract("ledger.journal", "EventJournal", milestone="M5")

        ledger = ledger_cls(initial_cash_usd=1000.0)
        self.assertTrue(
            ledger.apply_fill(
                {
                    "tid": 10,
                    "coin": "ETH",
                    "side": "B",
                    "sz": "1.0",
                    "px": "2000.0",
                    "closedPnl": None,
                    "realized_pnl_usd": 5.0,
                    "fee": "0.0",
                }
            )
        )
        self.assertAlmostEqual(ledger.snapshot().cash_usd, 1005.0, places=6)

        with tempfile.TemporaryDirectory() as tmp:
            jpath = Path(tmp) / "j_fallback.jsonl"
            j = journal_cls(jpath)
            j.append({"type": "DEPOSIT", "amount_usd": 1000.0}, ts_ms=1000)
            j.append(
                {
                    "type": "FILL",
                    "fill_id": "f-none-rpnl",
                    "coin": "ETH",
                    "side": "B",
                    "sz": 1.0,
                    "px": 2000.0,
                    "fee_usd": 0.0,
                    "realized_pnl_usd": None,
                    "closedPnl": 7.0,
                },
                ts_ms=2000,
            )
            snap = ledger_cls.replay_from_journal(jpath)
            self.assertAlmostEqual(snap.cash_usd, 1007.0, places=6)


class TestTier5ExchangeDataConfigHardened(unittest.TestCase):
    """Uncovered paths in exchange/{specs,client,ws_feed}, data/{collector,quality,pit_store}, config.py."""

    def test_specs_invalid_quantized_price_margin_tables_and_pair_spot_ctxs_fallback(self) -> None:
        validate_order = harness.require_contract("exchange.specs", "validate_order", milestone="M1")
        pair_spot_ctxs = harness.require_contract("exchange.specs", "pair_spot_ctxs", milestone="M1")
        asset_spec_cls = harness.require_contract("exchange.specs", "AssetSpec", milestone="M1")
        margin_tier_cls = harness.require_contract("exchange.specs", "MarginTier", milestone="M1")
        margin_table_cls = harness.require_contract("exchange.specs", "MarginTable", milestone="M1")

        spec = asset_spec_cls(
            coin="BTC", asset_id=0, market_type="perp", dex="", sz_decimals=4,
            max_leverage=50, only_isolated=False, is_delisted=False, margin_table_id=0,
        )
        ok, reason, _px_s, _sz_s = validate_order(spec, 1e-12, 0.01)
        self.assertFalse(ok)
        self.assertEqual(reason, "INVALID_QUANTIZED_PRICE")

        mt = margin_table_cls(
            table_id=1,
            description="2-tier",
            tiers=(margin_tier_cls(lower_bound_usd=0.0, max_leverage=50), margin_tier_cls(lower_bound_usd=100_000.0, max_leverage=20)),
        )
        self.assertAlmostEqual(mt.backstop_liquidation_margin(50_000.0), (2.0 / 3.0) * mt.maintenance_margin(50_000.0))

        spot_meta = {
            "tokens": [{"index": 0, "name": "USDC"}, {"index": 1, "name": "PURR"}],
            "universe": [{"index": 0, "name": "PURR/USDC", "tokens": [1, 0]}],
        }
        spot_ctxs = [{"coin": "OTHER", "midPx": "99"}, {"coin": "PURR/USDC", "midPx": "0.42"}]
        paired = pair_spot_ctxs(spot_meta, spot_ctxs)
        self.assertEqual(paired["PURR/USDC"]["midPx"], "0.42")

    def test_client_msgpack_boundaries_digest_rate_limit_and_info_guards(self) -> None:
        encode_msgpack = harness.require_contract("exchange.client", "encode_msgpack", milestone="M1")
        build_phantom_agent_digest = harness.require_contract("exchange.client", "build_phantom_agent_digest", milestone="M1")
        ex_client_cls = harness.require_contract("exchange.client", "ExchangeClient", milestone="M1")
        info_client_cls = harness.require_contract("exchange.client", "InfoClient", milestone="M1")
        rl_cls = harness.require_contract("exchange.client", "TokenBucketRateLimiter", milestone="M1")
        rl_err = harness.require_contract("exchange.client", "RateLimitExceededError", milestone="M1")

        self.assertGreater(
            len(encode_msgpack({"a": -128, "b": -32768, "c": -(2**31), "d": -(2**63), "s": "x" * 40, "raw": b"\x01\x02"})),
            0,
        )
        with self.assertRaises(TypeError):
            encode_msgpack({1, 2})
        with self.assertRaises(ValueError):
            encode_msgpack(2**70)

        cid_no_exp, typed_no_exp = build_phantom_agent_digest({"type": "noop"}, 1000, is_mainnet=False)
        cid_exp, _ = build_phantom_agent_digest(
            {"type": "noop"},
            1000,
            is_mainnet=False,
            vault_address="0x" + ("11" * 20),
            expires_after_ms=9999,
        )
        self.assertEqual(len(cid_no_exp), 32)
        self.assertNotEqual(cid_no_exp, cid_exp)
        self.assertEqual(typed_no_exp["message"]["source"], "b")

        rl = rl_cls(capacity=1.0, refill_per_sec=1e-9, safety_factor=1.0)
        self.assertTrue(rl.acquire(1, blocking=False))
        self.assertFalse(rl.acquire(1, blocking=False))
        specs = _make_specs()
        ex_rl = ex_client_cls(specs, testnet=True, signer=_DUMMY_SIGNER, rate_limiter=rl, timeout_sec=0.0)
        with self.assertRaises(rl_err):
            ex_rl.place_order("BTC", True, 50000.0, 0.01)

        captured_bodies: list[dict[str, Any]] = []

        def fake_transport(url: str, body: dict[str, Any], timeout: float) -> tuple[int, dict[str, str], bytes]:
            captured_bodies.append(body)
            return (200, {}, json.dumps({"status": "ok"}).encode("utf-8"))

        ex = ex_client_cls(specs, testnet=True, signer=_DUMMY_SIGNER, transport=fake_transport)
        ex.place_order("BTC", True, 50000.0, 0.01)
        self.assertIn("nonce", captured_bodies[0])

        calls = {"n": 0}

        def retry_transport(url: str, body: dict[str, Any], timeout: float) -> tuple[int, dict[str, str], bytes]:
            calls["n"] += 1
            if calls["n"] == 1:
                return (429, {"Retry-After": "not-a-number"}, b"rate limited")
            return (200, {}, json.dumps([{"coin": "BTC", "time": 1000}]).encode("utf-8"))

        info = info_client_cls("https://api.hyperliquid-testnet.xyz", base_retry_delay_sec=0.0, transport=retry_transport)
        res = info.funding_history("BTC", start_time_ms=0, end_time_ms=2000)
        self.assertEqual(len(res), 1)

    def test_ws_feed_user_events_spot_ctx_dedup_eviction_and_quality(self) -> None:
        ws_feed_cls = harness.require_contract("exchange.ws_feed", "HyperliquidWsFeed", milestone="M1")
        dq_mon_cls = harness.require_contract("data.quality", "DataQualityMonitor", milestone="M1")

        feed = ws_feed_cls(trade_dedup_maxlen=64)
        feed.mark_connected()
        env_u = feed.process_raw_message(
            json.dumps(
                {
                    "channel": "user",
                    "data": {
                        "fills": [
                            {"coin": "BTC", "side": "B", "px": "50000", "sz": "0.1", "oid": 1, "tid": 1, "time": 1000}
                        ],
                        "liquidation": {"lid": 9, "liquidator": "0xa", "liquidated_user": "0xb"},
                    },
                }
            )
        )
        self.assertEqual(env_u.channel, "user")
        self.assertEqual(len(env_u.events), 2)

        env_spot = feed.process_raw_message(
            json.dumps({"channel": "activeSpotAssetCtx", "data": {"coin": "PURR/USDC", "ctx": {"midPx": "0.5"}}})
        )
        self.assertEqual(env_spot.channel, "activeSpotAssetCtx")

        for tid in range(65):
            feed.process_raw_message(
                json.dumps({"channel": "trades", "data": [{"coin": "BTC", "side": "B", "tid": tid, "time": 1000 + tid, "px": "50000", "sz": "0.1"}]})
            )
        env_dup = feed.process_raw_message(
            json.dumps({"channel": "trades", "data": [{"coin": "BTC", "side": "B", "tid": 64, "time": 1064, "px": "50000", "sz": "0.1"}]})
        )
        self.assertEqual(len(env_dup.events), 0)
        env_evicted = feed.process_raw_message(
            json.dumps({"channel": "trades", "data": [{"coin": "BTC", "side": "B", "tid": 0, "time": 1100, "px": "50000", "sz": "0.1"}]})
        )
        self.assertEqual(len(env_evicted.events), 1)

        feed.process_raw_message(json.dumps({"channel": "l2Book", "data": {"coin": "EMPTY", "time": 2000, "levels": [[], []]}}))
        feed.process_raw_message(
            json.dumps({"channel": "l2Book", "data": {"coin": "REG", "time": 3000, "levels": [[{"px": "10", "sz": "1"}], [{"px": "11", "sz": "1"}]]}})
        )
        feed.process_raw_message(
            json.dumps({"channel": "l2Book", "data": {"coin": "REG", "time": 2500, "levels": [[{"px": "10", "sz": "1"}], [{"px": "11", "sz": "1"}]]}})
        )
        diag = feed.get_diagnostics()
        self.assertTrue(diag["connected"])
        self.assertGreaterEqual(diag["timestamp_regressions"].get("l2Book:REG", 0), 1)

        dq = dq_mon_cls().check_ws_feed(feed, expected_coins=["EMPTY", "REG"])
        self.assertFalse(dq.is_healthy)
        self.assertIn("EMPTY", dq.crossed_books)
        self.assertTrue(any("REG" in str(g) for g in dq.seq_gaps))

    def test_pit_store_identical_ohlcv_dedup_oracle_fallback_and_lookback_zero(self) -> None:
        pit_store_cls = harness.require_contract("data.pit_store", "PitStore", milestone="M1")
        with tempfile.TemporaryDirectory() as tmp:
            store = pit_store_cls(Path(tmp) / "pit.sqlite")
            store.upsert_candles(
                [
                    {"coin": "BTC", "interval": "1h", "t": 1000, "bar_close_ts_ms": 2000, "receipt_ts_ms": 2500, "o": 10, "h": 11, "l": 9, "c": 10.5, "v": 1},
                    {"coin": "BTC", "interval": "1h", "t": 1000, "bar_close_ts_ms": 2000, "receipt_ts_ms": 2200, "o": 10, "h": 11, "l": 9, "c": 10.5, "v": 1},
                ]
            )
            bars = store.query_bars(["BTC"], "1h", as_of_ts_ms=2300)["BTC"]
            self.assertEqual(len(bars), 1)
            self.assertEqual(bars[0].receipt_ts_ms, 2200)

            store.upsert_funding_history(
                [
                    {"coin": "BTC", "time": 3000, "receipt_ts_ms": 3050, "fundingRate": "0.0001", "premium": "0.01"},
                ]
            )
            store.upsert_candles(
                [
                    {"coin": "BTC", "interval": "1h", "t": 3000, "bar_close_ts_ms": 4000, "receipt_ts_ms": 4000, "o": 100, "h": 101, "l": 99, "c": 101.0, "v": 5},
                ]
            )
            bars_after = store.query_bars(["BTC"], "1h", as_of_ts_ms=4500)["BTC"]
            self.assertAlmostEqual(bars_after[-1].oracle_px, 100.0, places=6)
            self.assertEqual(store.get_panel(["BTC"], "1h", as_of_ts_ms=5000, lookback_bars=0)["BTC"], [])

    def test_collector_universe_must_include_and_future_bar_exclusion(self) -> None:
        collector_cls = harness.require_contract("data.collector", "HyperliquidDataCollector", milestone="M1")
        fake_meta = (
            {
                "universe": [
                    {"name": "AAA", "szDecimals": 2, "maxLeverage": 20, "onlyIsolated": False},
                    {"name": "BBB", "szDecimals": 2, "maxLeverage": 20, "onlyIsolated": False},
                    {"name": "ISO", "szDecimals": 2, "maxLeverage": 10, "onlyIsolated": True},
                    {"name": "BTC", "szDecimals": 4, "maxLeverage": 50, "onlyIsolated": False},
                ]
            },
            [
                {"dayNtlVlm": "50000000"},
                {"dayNtlVlm": "40000000"},
                {"dayNtlVlm": "99000000"},
                {"dayNtlVlm": "1000000"},
            ],
        )

        class _ColInfo:
            def meta_and_asset_ctxs(self):
                return fake_meta

            def candle_snapshot(self, coin, iv, start_ms, end_ms):
                now_ms = int(time.time_ns() // 1_000_000)
                return [
                    {"t": now_ms - 7_200_000, "T": now_ms - 3_600_001, "o": "10", "h": "11", "l": "9", "c": "10", "v": "1"},
                    {"t": now_ms, "T": now_ms + 3_600_000, "o": "10", "h": "11", "l": "9", "c": "10", "v": "1"},
                ]

        with tempfile.TemporaryDirectory() as tmp:
            col = collector_cls(data_dir=tmp, info_client=_ColInfo())
            coins, _ = col.select_universe(top_n=2, min_day_ntl_vlm=2_500_000.0, must_include=("BTC", "ISO"))
            self.assertIn("BTC", coins)
            self.assertNotIn("ISO", coins)
            self.assertEqual(len(coins), 2)
            counts = col.backfill_candles(["BTC"], intervals=("1h",))
            self.assertEqual(counts["1h"], 1)

    def test_config_env_overrides_and_bool_int_rejection(self) -> None:
        load_config = harness.require_contract("config", "load_config", milestone="M1")
        validate_config = harness.require_contract("config", "validate_config", milestone="M1")
        cfg_val_err = harness.require_contract("config", "ConfigValidationError", milestone="M1")

        with mock.patch.dict(os.environ, {"HL_RV_CONFIG_PATH": "/nonexistent/path/cfg.json"}, clear=False):
            with self.assertRaises(FileNotFoundError):
                load_config()

        with mock.patch.dict(os.environ, {"HL_RV_MODE": "testnet_active"}, clear=False):
            cfg = load_config()
            self.assertEqual(cfg.mode, "testnet_active")

        bad_cfg = dataclasses.replace(
            cfg,
            rate_limits=dataclasses.replace(cfg.rate_limits, rest_max_concurrent=True),  # type: ignore[arg-type]
        )
        with self.assertRaises(cfg_val_err):
            validate_config(bad_cfg)


# ===========================================================================
# TRACK 2: RESEARCH, PORTFOLIO, RISK, CONFIG/DOCS/PERMISSION PARITY (19 TESTS)
# ===========================================================================


class TestTier5StatsAndRegimesAdversarial(unittest.TestCase):
    """Adversarial probes on linear algebra, cointegration, PCA, HMM, and universe screening."""

    def test_bug_kalman_filter_accepts_nonfinite_init_theta_and_q_diag(self) -> None:
        """T5-2-08 (stats.py:2412-2445): KalmanHedgeRatioFilter must reject non-finite hyperparameters."""
        kalman_cls = harness.require_contract("src.hyperliquid_rv.research.stats", "KalmanHedgeRatioFilter", milestone="M2")
        stats_err = harness.require_contract("src.hyperliquid_rv.research.stats", "StatsError", milestone="M2")

        rejected = False
        try:
            kf = kalman_cls(n_predictors=1, init_theta=[float("nan"), 1.0])
            step_res = kf.step(100.0, 100.0)
            self.assertFalse(
                step_res.valid and (not math.isfinite(step_res.alpha) or not math.isfinite(step_res.zscore)),
                msg="KalmanHedgeRatioFilter emitted non-finite alpha/zscore while claiming valid=True",
            )
        except (ValueError, stats_err):
            rejected = True

        self.assertTrue(rejected)

    def test_kalman_restore_state_rejects_nonfinite_and_invalid_bounds(self) -> None:
        """Challenger 3 Finding 4 (stats.py:2575-2590): KalmanHedgeRatioFilter.restore_state must validate finiteness & bounds."""
        kalman_cls = harness.require_contract("src.hyperliquid_rv.research.stats", "KalmanHedgeRatioFilter", milestone="M2")
        stats_err = harness.require_contract("src.hyperliquid_rv.research.stats", "StatsError", milestone="M2")

        kf = kalman_cls(n_predictors=1)
        kf.step(10.0, 10.0)
        good_snap = kf.snapshot_state()

        bad_states = [
            {**good_snap, "theta": [float("nan"), 1.0]},
            {**good_snap, "theta": [0.0, float("inf")]},
            {**good_snap, "P": [[float("nan"), 0.0], [0.0, 1.0]]},
            {**good_snap, "P": [[0.0, 0.0], [0.0, 1.0]]},
            {**good_snap, "q_diag": [-0.1, 0.0]},
            {**good_snap, "R": float("inf")},
            {**good_snap, "R": 0.0},
        ]
        for bad in bad_states:
            with self.assertRaises(stats_err):
                kf.restore_state(bad)
        self.assertEqual(kf.snapshot_state(), good_snap)

    def test_bug_extract_pca_residuals_omits_factor_alphas(self) -> None:
        """T5-2-05 (stats.py:2913): extract_pca_residuals(residual_mode='regression') must subtract model.factor_alphas."""
        fit_pca = harness.require_contract("src.hyperliquid_rv.research.stats", "fit_causal_pca_model", milestone="M2")
        ext_pca = harness.require_contract("src.hyperliquid_rv.research.stats", "extract_pca_residuals", milestone="M2")

        rng = random.Random(101)
        rows: list[list[float]] = []
        for _ in range(80):
            f1 = rng.gauss(0.0, 0.01)
            rows.append([
                0.05 + 1.0 * f1 + rng.gauss(0.0, 0.0005),
                1.0 * f1 + rng.gauss(0.0, 0.0005),
                -0.8 * f1 + rng.gauss(0.0, 0.0005),
                0.6 * f1 + rng.gauss(0.0, 0.0005),
            ])
        model = fit_pca(rows, ["A", "B", "C", "D"], n_factors=1)
        self.assertGreater(abs(model.factor_alphas[0]), 1e-3)

        reg_resids = ext_pca(model, rows, residual_mode="regression")
        mean_eps0 = math.fsum(r[0] for r in reg_resids) / float(len(reg_resids))
        self.assertLess(
            abs(mean_eps0),
            1e-4,
            msg=f"Regression residual mean bias {mean_eps0:.6f} due to omitted model.factor_alphas[0]={model.factor_alphas[0]:.6f}",
        )

    def test_bug_hmm_filter_accepts_nan_hyperparameters_and_collapses_sigmas(self) -> None:
        """T5-2-09 (regimes.py:137-143): OnlineGaussianHmmFilter must reject NaN/invalid hyperparameters."""
        hmm_cls = harness.require_contract("src.hyperliquid_rv.research.regimes", "OnlineGaussianHmmFilter", milestone="M2")
        hmm_cfg_cls = harness.require_contract("src.hyperliquid_rv.research.regimes", "HmmConfig", milestone="M2")

        for bad_kw in ({"ewma_decay": float("nan")}, {"prior_anchor_weight": float("nan")}, {"min_state_sep_ratio": float("nan")}):
            cfg = hmm_cfg_cls(n_states=3, warmup_bars=6, min_sigma=1e-4, **bad_kw)
            rejected = False
            try:
                filt = hmm_cls(cfg)
            except ValueError:
                rejected = True
                continue
            states = [filt.step(0.02 * ((i % 3) - 1) + 0.01) for i in range(15)]
            self.assertTrue(
                rejected or states[-1].emission_sigmas[0] > 5e-4,
                msg=f"HMM accepted {bad_kw!r} without ValueError and collapsed emission_sigmas={states[-1].emission_sigmas}",
            )

    def test_bug_regimes_future_corrupted_bar_breaks_causal_cutoff(self) -> None:
        """T5-2-07 (regimes.py:577-580): _extract_prices_and_timestamps must apply as_of_ts_ms cutoff before validating px."""
        eval_regimes = harness.require_contract("src.hyperliquid_rv.research.regimes", "evaluate_regimes", milestone="M2")

        cutoff = _BASE_TS_MS + 49 * _HOUR_MS
        panel: dict[str, list[Any]] = {"BTC": [], "ETH": []}
        rng = random.Random(22)
        b_px, e_px = 50_000.0, 2_500.0
        for i in range(50):
            ts = _BASE_TS_MS + i * _HOUR_MS
            sh = rng.gauss(0.0, 0.005)
            b_px *= math.exp(sh)
            e_px *= math.exp(sh + rng.gauss(0.0, 0.002))
            panel["BTC"].append(_make_bar(ts, "BTC", b_px))
            panel["ETH"].append(_make_bar(ts, "ETH", e_px))
        panel["BTC"].append(_make_bar(cutoff + _HOUR_MS, "BTC", float("nan")))
        panel["ETH"].append(_make_bar(cutoff + _HOUR_MS, "ETH", 0.0))

        snaps = eval_regimes(panel, pair=("BTC", "ETH"), as_of_ts_ms=cutoff)
        self.assertEqual(len(snaps), 50)

    def test_hardened_linalg_coint_collinear_hurst_vr_kalman_restore_and_universe(self) -> None:
        """Hardened paths: ldlt, qr, svd, johansen collinearity, kpss legacy, dfa/vr returns, kalman snapshot/restore, universe gaps/hip3."""
        ldlt = harness.require_contract("src.hyperliquid_rv.research.stats", "ldlt_symmetric", milestone="M2")
        qr_hh = harness.require_contract("src.hyperliquid_rv.research.stats", "qr_householder", milestone="M2")
        s_vec = harness.require_contract("src.hyperliquid_rv.research.stats", "smallest_right_singular_vector", milestone="M2")
        johansen = harness.require_contract("src.hyperliquid_rv.research.stats", "johansen_test", milestone="M2")
        kpss = harness.require_contract("src.hyperliquid_rv.research.stats", "kpss_test", milestone="M2")
        hurst = harness.require_contract("src.hyperliquid_rv.research.stats", "estimate_hurst_exponent", milestone="M2")
        vr_test = harness.require_contract("src.hyperliquid_rv.research.stats", "variance_ratio_test", milestone="M2")
        rolling_ols = harness.require_contract("src.hyperliquid_rv.research.stats", "rolling_ols_hedge_ratios", milestone="M2")
        tls = harness.require_contract("src.hyperliquid_rv.research.stats", "estimate_tls_hedge_ratio", milestone="M2")
        kalman_cls = harness.require_contract("src.hyperliquid_rv.research.stats", "KalmanHedgeRatioFilter", milestone="M2")
        eval_univ = harness.require_contract("src.hyperliquid_rv.research.universe", "evaluate_universe", milestone="M2")

        a_sym = [[4.0, 2.0, -1.0], [2.0, 5.0, 1.0], [-1.0, 1.0, 3.0]]
        l_mat, d_vec = ldlt(a_sym)
        self.assertEqual((len(l_mat), len(d_vec)), (3, 3))
        self.assertTrue(all(d > 0.0 for d in d_vec))
        q_mat, r_mat = qr_hh(a_sym)
        self.assertEqual((len(q_mat), len(r_mat)), (3, 3))
        v_small, s_small = s_vec([[1.0, 2.0], [2.0, 4.0]])
        self.assertAlmostEqual(s_small, 0.0, places=9)
        self.assertAlmostEqual(v_small[0] + 2.0 * v_small[1], 0.0, places=6)

        rng = random.Random(7)
        y1 = [100.0]
        for _ in range(99):
            y1.append(y1[-1] + rng.gauss(0.0, 1.0))
        y2 = [2.0 * v + 5.0 for v in y1]
        y3 = [100.0 + i * 0.1 + rng.gauss(0.0, 0.5) for i in range(100)]
        j_col = johansen([y1, y2, y3], det_order=0, k_ar_diff=1)
        self.assertIsNotNone(j_col)

        mr = [0.01 * math.sin(i * 0.5) + rng.gauss(0.0, 0.002) for i in range(120)]
        k_res = kpss(mr, regression="ct", nlags="legacy")
        self.assertTrue(k_res.valid and k_res.nlags >= 1)
        h_dfa = hurst(mr, method="dfa", input_kind="returns")
        self.assertTrue(math.isfinite(h_dfa.hurst))
        vr_r = vr_test(mr, q=8, input_kind="returns")
        self.assertTrue(vr_r.valid and vr_r.q == 8)

        r_ols = rolling_ols([2.0 * v + 1.0 for v in range(40)], [float(v) for v in range(40)], window=15, min_periods=10, use_lagged_beta_for_signal=True)
        self.assertTrue(any(r_ols.valid_mask))
        tls_v = tls([float(i) for i in range(30)], [10.0] * 30)
        self.assertTrue(math.isfinite(tls_v.hedge_ratio))

        kf1 = kalman_cls(n_predictors=1)
        for i in range(15):
            kf1.step(10.0 + 1.5 * i, float(i))
        snap = kf1.snapshot_state()
        kf2 = kalman_cls(n_predictors=1)
        kf2.restore_state(snap)
        s1 = kf1.step(40.0, 20.0)
        s2 = kf2.step(40.0, 20.0)
        self.assertAlmostEqual(s1.zscore, s2.zscore, places=12)

        asset_spec_cls = harness.require_contract("src.hyperliquid_rv.exchange.specs", "AssetSpec", milestone="M1")
        specs = _make_t2_specs()
        specs["HIP3"] = asset_spec_cls("HIP3", 10001, "hip3_perp", "xyz", 2, 10, False, False, 0)
        panel_u: dict[str, list[Any]] = {
            "ETH": [_make_bar(_BASE_TS_MS + i * _HOUR_MS, "ETH", 2000.0 + i) for i in range(80)],
            "GAP": (
                [_make_bar(_BASE_TS_MS + i * _HOUR_MS, "GAP", 100.0 + i) for i in range(20)]
                + [_make_bar(_BASE_TS_MS + (20 + i * 4) * _HOUR_MS, "GAP", 120.0 + i) for i in range(1, 7)]
            ),
            "HIP3": [_make_bar(_BASE_TS_MS + i * _HOUR_MS, "HIP3", 50.0 + i * 0.1) for i in range(80)],
        }
        scr_no_hip3 = {s.coin: s for s in eval_univ(panel=panel_u, specs=specs, min_history_bars=20, include_hip3=False)}
        scr_yes_hip3 = {s.coin: s for s in eval_univ(panel=panel_u, specs=specs, min_history_bars=20, include_hip3=True)}
        self.assertFalse(scr_no_hip3["HIP3"].eligible)
        self.assertTrue(any("hip3" in r.lower() for r in scr_no_hip3["HIP3"].exclusion_reasons))
        self.assertTrue(scr_yes_hip3["HIP3"].eligible)
        self.assertFalse(scr_no_hip3["GAP"].eligible)


class TestTier5SleevesBacktestValidationAdversarial(unittest.TestCase):
    """Adversarial probes on order fills, CPCV/SPA/BH-FDR boundaries, ML sleeves, and tournament holdout leakage."""

    def test_bug_simulate_order_fill_exact_close_maker_prob_breaks_min_notional(self) -> None:
        """T5-2-06 (backtest_sim.py:563-566): exact-close Alo reduce_only >= $10 must not shrink below min_notional."""
        sim_fill = harness.require_contract("src.hyperliquid_rv.research.backtest_sim", "simulate_order_fill", milestone="M2")
        bt_cfg_cls = harness.require_contract("src.hyperliquid_rv.research.backtest_sim", "BacktestConfig", milestone="M2")
        specs = _make_t2_specs()
        cfg = bt_cfg_cls(default_order_type="Alo", maker_fill_prob=0.5, maker_fallback_to_taker=False)
        bar = _make_bar(_BASE_TS_MS, "SOL", 100.0, best_bid=99.98, best_ask=100.02)

        res = sim_fill(
            spec=specs["SOL"],
            is_buy=False,
            sz=0.15,
            px=100.0,
            bar=bar,
            config=cfg,
            reduce_only=True,
            position_abs_sz=0.15,
        )
        self.assertTrue(
            res.accepted,
            msg=f"Exact-close reduce_only order ($15 >= $10) rejected with reason={res.reason!r} due to maker_fill_prob=0.5 shrink",
        )

    def test_simulate_order_fill_exact_close_checks_quantized_price_min_notional(self) -> None:
        """Challenger 3 Finding 4 (backtest_sim.py:567): exact-close fallback must check quantized q_px * shrunk_q_sz."""
        sim_fill = harness.require_contract("src.hyperliquid_rv.research.backtest_sim", "simulate_order_fill", milestone="M2")
        bt_cfg_cls = harness.require_contract("src.hyperliquid_rv.research.backtest_sim", "BacktestConfig", milestone="M2")
        asset_spec_cls = harness.require_contract("src.hyperliquid_rv.exchange.specs", "AssetSpec", milestone="M1")

        spec = asset_spec_cls("TEST6", 99, "perp", "", 6, 20, False, False, 0)
        cfg = bt_cfg_cls(default_order_type="Alo", maker_fill_prob=0.5, maker_fallback_to_taker=False)
        bar = _make_bar(_BASE_TS_MS, "TEST6", 123.454, best_bid=123.45, best_ask=123.46)
        res = sim_fill(
            spec=spec,
            is_buy=False,
            sz=0.162008,
            px=123.454,
            bar=bar,
            config=cfg,
            reduce_only=True,
            position_abs_sz=0.162008,
        )
        self.assertTrue(res.accepted, msg=f"Expected taker fallback accept, got {res}")
        self.assertFalse(res.is_maker)
        self.assertAlmostEqual(res.filled_sz, 0.162008, places=6)

    def test_bug_tournament_discovered_candidates_leaks_holdout_bars(self) -> None:
        """T5-2-04 (tournament.py:562-566): discovered_candidates must use pre_holdout_panel and val_end."""
        run_tourn = harness.require_contract("src.hyperliquid_rv.research.tournament", "run_tournament", milestone="M2")
        specs = _make_t2_specs()

        def _build_panel(*, perturb_holdout: bool) -> tuple[dict[str, list[Any]], int]:
            rng = random.Random(314)
            n_bars = 120
            b_px, e_px, s_px = 50_000.0, 2_500.0, 100.0
            panel: dict[str, list[Any]] = {"BTC": [], "ETH": [], "SOL": []}
            for i in range(n_bars):
                ts = _BASE_TS_MS + i * _HOUR_MS
                sh = rng.gauss(0.0, 0.004)
                b_px *= math.exp(sh)
                if i >= 108 and perturb_holdout:
                    e_px *= math.exp(-0.025)
                    s_px *= math.exp(0.02)
                    vol_s = 100_000_000.0
                else:
                    e_px *= math.exp(sh + rng.gauss(0.0, 0.001))
                    s_px *= math.exp(0.5 * sh + rng.gauss(0.0, 0.003))
                    vol_s = 1_000_000.0
                panel["BTC"].append(_make_bar(ts, "BTC", b_px, volume=5_000_000.0))
                panel["ETH"].append(_make_bar(ts, "ETH", e_px, volume=4_000_000.0))
                panel["SOL"].append(_make_bar(ts, "SOL", s_px, volume=vol_s))
            return panel, _BASE_TS_MS + (n_bars - 1) * _HOUR_MS

        with tempfile.TemporaryDirectory(prefix="hl_rv_t5_tourn_") as td:
            td_p = Path(td)
            p_clean, as_of = _build_panel(perturb_holdout=False)
            p_mut, _ = _build_panel(perturb_holdout=True)
            out1 = td_p / "out1.json"
            out2 = td_p / "out2.json"
            run_tourn(
                panel=p_clean,
                specs=specs,
                as_of_ts_ms=as_of,
                max_coins=3,
                max_pairs=2,
                warmup_bars=20,
                refit_stride=10,
                seed=7,
                output_json=out1,
            )
            run_tourn(
                panel=p_mut,
                specs=specs,
                as_of_ts_ms=as_of,
                max_coins=3,
                max_pairs=2,
                warmup_bars=20,
                refit_stride=10,
                seed=7,
                output_json=out2,
            )
            d1 = json.loads(out1.read_text(encoding="utf-8"))
            d2 = json.loads(out2.read_text(encoding="utf-8"))
            self.assertEqual(
                d1["discovered_candidates"],
                d2["discovered_candidates"],
                msg="discovered_candidates mutated when ONLY holdout-window bars changed (holdout leak)",
            )

    def test_hardened_cpcv_spa_fdr_holm_dsr_and_sleeves_boundary_cases(self) -> None:
        """Hardened boundaries: CPCV m=1/tied-rank/zero-combos, SPA constant contender, BY-FDR, Holm step-down, DSR unannualized, ML single-class, isolated liq."""
        cpcv = harness.require_contract("src.hyperliquid_rv.research.validation", "compute_cpcv_details", milestone="M2")
        spa = harness.require_contract("src.hyperliquid_rv.research.validation", "compute_spa_pvalue", milestone="M2")
        bh_fdr = harness.require_contract("src.hyperliquid_rv.research.validation", "benjamini_hochberg_fdr", milestone="M2")
        holm = harness.require_contract("src.hyperliquid_rv.research.validation", "holm_bonferroni_correction", milestone="M2")
        dsr = harness.require_contract("src.hyperliquid_rv.research.validation", "compute_deflated_sharpe", milestone="M2")
        eval_liq = harness.require_contract("src.hyperliquid_rv.research.backtest_sim", "evaluate_liquidation_state", milestone="M2")
        gen_sig = harness.require_contract("src.hyperliquid_rv.research.sleeves", "generate_sleeve_signals", milestone="M2")

        d_zero = cpcv({"s1": [0.001] * 24, "s2": [-0.001] * 24}, n_groups=6, k_test_groups=2, purge_bars=20, embargo_bars=20)
        self.assertEqual(d_zero["n_combinations"], 0)
        self.assertEqual(d_zero["pbo"], 1.0)
        d_tied = cpcv({"s1": [0.0] * 60, "s2": [0.0] * 60}, n_groups=6, k_test_groups=2, purge_bars=1, embargo_bars=1)
        self.assertEqual(d_tied["pbo"], 1.0)
        d_one_neg = cpcv({"s1": [-0.001] * 60}, n_groups=6, k_test_groups=2, purge_bars=1, embargo_bars=1)
        self.assertEqual(d_one_neg["pbo"], 1.0)
        d_one_pos = cpcv({"s1": [0.001 + 0.0005 * ((i % 3) - 1) for i in range(60)]}, n_groups=6, k_test_groups=2, purge_bars=1, embargo_bars=1)
        self.assertLess(d_one_pos["pbo"], 1.0)

        p_hansen = spa({"baseline": [0.0] * 60, "alpha": [0.002] * 60}, benchmark_id="baseline", n_boot=100, seed=5, use_hansen_recenter=True)
        p_white = spa({"baseline": [0.0] * 60, "alpha": [0.002] * 60}, benchmark_id="baseline", n_boot=100, seed=5, use_hansen_recenter=False)
        self.assertTrue(0.0 <= p_hansen <= 1.0 and 0.0 <= p_white <= 1.0)

        pvals = {"a": 0.005, "b": 0.03, "c": 0.04, "d": 0.50}
        bh = bh_fdr(pvals, alpha=0.05, total_trials_m=10, arbitrary_dependence_by=False)
        by = bh_fdr(pvals, alpha=0.05, total_trials_m=10, arbitrary_dependence_by=True)
        self.assertGreaterEqual(by["a"]["q_value"], bh["a"]["q_value"])
        hm = holm({"h1": 0.01, "h2": 0.02, "h3": 0.015}, alpha=0.05)
        self.assertTrue(hm["h1"]["passes_holm"] and hm["h3"]["passes_holm"] and hm["h2"]["passes_holm"])
        hm_fail = holm({"h1": 0.04, "h2": 0.03}, alpha=0.05)
        self.assertFalse(hm_fail["h2"]["passes_holm"])
        self.assertFalse(hm_fail["h1"]["passes_holm"])

        sr_ann = 0.2 * math.sqrt(365.0)
        self.assertAlmostEqual(
            dsr(sr_ann, 200, 10, periods_per_year=365.0, is_annualized=True),
            dsr(0.2, 200, 10, periods_per_year=365.0, is_annualized=False),
            places=12,
        )

        liq_iso = eval_liq(
            clearinghouse_state={
                "crossMarginSummary": {"accountValue": "1000.0"},
                "crossMaintenanceMarginUsed": "10.0",
                "assetPositions": [
                    {"position": {"coin": "XTEN", "szi": "100.0", "positionValue": "500.0", "leverage": {"type": "isolated", "rawUsd": "-496.0"}}},
                ],
            },
            specs=_make_t2_specs(),
        )
        self.assertIn("XTEN", liq_iso["liquidated_isolated_coins"])
        self.assertFalse(liq_iso["cross_liquidated"])

        panel_flat: dict[str, list[Any]] = {"BTC": [], "ETH": []}
        for i in range(90):
            ts = _BASE_TS_MS + i * _HOUR_MS
            px_b = 50_000.0 * (1.0 + 0.001 * i)
            px_e = 2_500.0 * (1.0 + 0.001 * i)
            panel_flat["BTC"].append(_make_bar(ts, "BTC", px_b, funding_rate=0.0002, mark_px=px_b * 1.004, oracle_px=px_b))
            panel_flat["ETH"].append(_make_bar(ts, "ETH", px_e, funding_rate=-0.0002, mark_px=px_e * 0.996, oracle_px=px_e))
        for sid in ("sleeve_5_ml_pair_selection", "sleeve_11_funding_carry_arb", "sleeve_12_basis_carry", "sleeve_13_directional_overlay"):
            sigs = gen_sig(sid, panel_flat, specs=_make_t2_specs(), warmup_bars=30, max_coins=2, max_pairs=1)
            self.assertGreater(len(sigs), 0, msg=f"{sid} returned no signals")


class TestTier5PortfolioRiskCompoundingAdversarial(unittest.TestCase):
    """Adversarial probes on margin-mode bypasses, TradeThesis zero-size normalization, isolated liquidation math, and risk controls."""

    def test_bug_only_isolated_margin_mode_bypass_on_non_canonical_string(self) -> None:
        """T5-2-01 (sizing.py:509-517 & risk_manager.py:1557,1571): non-canonical margin_mode string must not bypass only_isolated."""
        build_plan = harness.require_contract("src.hyperliquid_rv.portfolio.sizing", "build_allocation_plan", milestone="M3")
        rm_cls = harness.require_contract("src.hyperliquid_rv.portfolio.risk_manager", "RiskManager", milestone="M3")
        alloc_cls = harness.require_contract("src.hyperliquid_rv.portfolio.sizing", "AllocationPlan", milestone="M3")
        specs = _make_t2_specs()

        plan = build_plan(
            equity_usd=1000.0,
            pair_id="ETH-XTEN",
            legs=("ETH", "XTEN"),
            weights=(0.5, -0.5),
            specs=specs,
            margin_mode="cross_margin",
        )
        self.assertFalse(
            plan.allowed,
            msg=f"only_isolated=True spec XTEN bypassed build_allocation_plan with margin_mode='cross_margin': {plan}",
        )

        rm = rm_cls()
        fake_plan = alloc_cls(
            equity_usd=1000.0, pair_id="ETH-XTEN", leg_notionals_usd=(100.0, -100.0),
            leverage=0.2, max_loss_usd=10.0, correlation_penalty=0.0, allowed=True, reject_reason="",
        )
        dec = rm.approve_entry(fake_plan, {"equity_usd": 1000.0, "l2_depth_usd": 100_000.0, "specs": specs, "margin_mode": "cross_margin", "ts_ms": _BASE_TS_MS})
        self.assertFalse(
            dec.allowed,
            msg=f"only_isolated=True spec XTEN bypassed RiskManager with margin_mode='cross_margin': {dec}",
        )

    def test_bug_normalize_entry_zero_target_sizes_fabricates_long_notional(self) -> None:
        """T5-2-02 (risk_manager.py:418-420): zero target_sizes=(0.0, 0.0) must be rejected cleanly."""
        thesis_cls = harness.require_contract("src.hyperliquid_rv.execution.signals", "TradeThesis", milestone="M4")
        rm_cls = harness.require_contract("src.hyperliquid_rv.portfolio.risk_manager", "RiskManager", milestone="M3")
        norm_fn = harness.require_contract("src.hyperliquid_rv.portfolio.risk_manager", "_normalize_entry", milestone="M3")

        zero_thesis = thesis_cls(
            thesis_id="th_zero",
            sleeve_id="sleeve_1_cointegration",
            pair_id="BTC-ETH",
            legs=("BTC", "ETH"),
            target_sizes=(0.0, 0.0),
            hedge_ratio=1.0,
            entry_z=2.5,
            target_z=0.5,
            stop_z=4.0,
            time_stop_sec=3600,
            max_exposure_usd=500.0,
            expected_net_edge_bps=12.0,
            created_ts_ms=_BASE_TS_MS,
        )
        norm = norm_fn(zero_thesis, equity_usd=1000.0, ref_prices={"BTC": 50_000.0, "ETH": 2_500.0})
        self.assertEqual(
            norm.gross_notional_usd,
            0.0,
            msg=f"Zero target_sizes=(0.0, 0.0) fabricated phantom gross_notional_usd={norm.gross_notional_usd} leg_notionals={norm.leg_notionals_usd}",
        )
        rm = rm_cls()
        dec = rm.approve_entry(zero_thesis, {"equity_usd": 1000.0, "ref_prices": {"BTC": 50_000.0, "ETH": 2_500.0}, "l2_depth_usd": 100_000.0, "specs": _make_t2_specs(), "ts_ms": _BASE_TS_MS})
        self.assertFalse(dec.allowed, msg=f"Zero-size TradeThesis was approved by RiskManager: {dec}")

    def test_bug_compounding_isolated_liquidation_underdeducts_collateral(self) -> None:
        """T5-2-03 (compounding.py:216,289): isolated liquidation must deduct full isolated collateral without double division."""
        sim_paths = harness.require_contract("src.hyperliquid_rv.portfolio.compounding", "_simulate_paths_for_spec", milestone="M3")
        spec_cls = harness.require_contract("src.hyperliquid_rv.portfolio.compounding", "ScenarioSpec", milestone="M3")

        spec = spec_cls(
            name="iso_shock",
            target_leverage=10.0,
            kelly_fraction=1.0,
            max_concurrent_pairs=4,
            conditional_net_edge_bps=0.0,
            trade_vol_bps=200.0,
            trades_per_day=1.0,
            jump_prob_per_trade=1.0,
            jump_sigma_mult=10.0,
            funding_bleed_bps_trade=0.0,
        )
        res = sim_paths(
            cap=1000.0,
            spec=spec,
            horizon_days=1,
            seed=42,
            n_paths=50,
            spread_divergence_mult=1.0,
            simultaneous_leg_shock=True,
            margin_mode="isolated",
            mmf=0.025,
        )
        self.assertGreater(res["liquidation_rate"], 0.0)
        self.assertLessEqual(
            res["terminal_p05_usd"],
            750.0,
            msg=f"Isolated liquidation under-deducted collateral: terminal_p05_usd={res['terminal_p05_usd']:.2f} > 750.0 (double-divided by max_concurrent_pairs)",
        )
        self.assertGreaterEqual(res["p95_max_drawdown"], 0.25)
        self.assertLess(res["terminal_mean_usd"], 920.0)

    def test_hardened_schedule_cancel_reserve_halt_latch_heartbeat_and_small_account_sizing(self) -> None:
        """Hardened controls: scheduleCancel 8/10 reserve + UTC day rollover, hard halt persistence, heartbeat timeout, $250 sizing, compounding CLI."""
        rm_cls = harness.require_contract("src.hyperliquid_rv.portfolio.risk_manager", "RiskManager", milestone="M3")
        rm_cfg_cls = harness.require_contract("src.hyperliquid_rv.portfolio.risk_manager", "RiskConfig", milestone="M3")
        build_plan = harness.require_contract("src.hyperliquid_rv.portfolio.sizing", "build_allocation_plan", milestone="M3")
        rp_weights = harness.require_contract("src.hyperliquid_rv.portfolio.sizing", "risk_parity_weights", milestone="M3")

        rm = rm_cls(rm_cfg_cls())
        day0_ts = (1_780_012_800_000 // 86_400_000) * 86_400_000 + 1_000
        for idx in range(8):
            cmd = rm.reserve_schedule_cancel(day0_ts + idx * 60_000, has_open_orders=True)
            self.assertIn(cmd.action, ("ARM", "REFRESH"))
        cmd_blocked = rm.reserve_schedule_cancel(day0_ts + 8 * 60_000, has_open_orders=True)
        self.assertEqual(cmd_blocked.action, "NONE")
        self.assertEqual(cmd_blocked.reason, "DAILY_SCHEDULE_CANCEL_QUOTA_RESERVED")
        cmd_emg = rm.reserve_schedule_cancel(day0_ts + 9 * 60_000, has_open_orders=True, is_halted=True)
        self.assertEqual(cmd_emg.action, "CANCEL_NOW")
        cmd_next_day = rm.reserve_schedule_cancel(day0_ts + 86_400_000, has_open_orders=True)
        self.assertIn(cmd_next_day.action, ("ARM", "REFRESH"))

        rm_h = rm_cls(rm_cfg_cls(heartbeat_timeout_ms=5_000))
        plan_ok = build_plan(equity_usd=1000.0, pair_id="BTC-ETH", legs=("BTC", "ETH"), weights=(0.5, -0.5), specs=_make_t2_specs(), margin_mode="cross")
        dec_hb = rm_h.approve_entry(
            plan_ok,
            {"equity_usd": 1000.0, "l2_depth_usd": 100_000.0, "specs": _make_t2_specs(), "last_heartbeat_ms": _BASE_TS_MS, "ts_ms": _BASE_TS_MS + 10_000},
        )
        self.assertFalse(dec_hb.allowed)
        self.assertIn("DEAD_MAN_SWITCH:HEARTBEAT_TIMEOUT", dec_hb.breaches)

        rm_latch = rm_cls()
        dec_dd = rm_latch.evaluate_portfolio({
            "equity_usd": 5.0,
            "clearinghouse_state": {"crossMarginSummary": {"accountValue": "5.0"}, "crossMaintenanceMarginUsed": "10.0", "assetPositions": []},
            "ts_ms": _BASE_TS_MS,
        })
        self.assertEqual(dec_dd.state, "HALTED")
        dec_clr = rm_latch.clear_dead_man_switch(operator_ack=True, reason="test")
        self.assertEqual(dec_clr.state, "HALTED")
        self.assertTrue(any(b.startswith("HARD_HALT_LATCHED") for b in dec_clr.breaches))

        self.assertEqual(rp_weights({"ETH": 0.02, "SOL": float("nan"), "BTC": 0.0}), {"ETH": 1.0})
        self.assertEqual(rp_weights({"SOL": float("nan"), "BTC": 0.0}), {})
        plan_250 = build_plan(
            equity_usd=250.0,
            pair_id="ETH-XTEN",
            legs=("ETH", "XTEN"),
            weights=(0.5, -0.5),
            specs=_make_t2_specs(),
            margin_mode="isolated",
            ref_prices={"ETH": 2_500.0, "XTEN": 19.0},
        )
        self.assertTrue(plan_250.allowed or "MIN_NOTIONAL" in plan_250.reject_reason or "BELOW" in plan_250.reject_reason)

        cli_comp = harness.require_cli("run_compounding_study.py", milestone="M3")
        with harness.isolated_workspace() as ws:
            missing_t = ws / "missing_tourn.json"
            out_j = ws / "out" / "study.json"
            res_dry = harness.run_cli(
                cli_comp,
                ["--tournament-json", str(missing_t), "--output-json", str(out_j), "--dry-run"],
                cwd=ws,
            )
            self.assertEqual(res_dry.returncode, 0, msg=res_dry.stderr)
            self.assertFalse(out_j.exists())

    def test_bug_compounding_corrupt_tournament_json_unhandled(self) -> None:
        """T5-2-10 (compounding.py:554): corrupt --tournament-json must return available=False gracefully."""
        sim_m2 = harness.require_contract("src.hyperliquid_rv.portfolio.compounding", "simulate_empirical_m2_track", milestone="M3")
        with harness.isolated_workspace() as ws:
            bad_t = ws / "bad_tourn.json"
            bad_t.write_text("{corrupt json", encoding="utf-8")
            res = sim_m2(tournament_json_path=bad_t)
            self.assertFalse(res.get("available", True))

    def test_compounding_non_numeric_tournament_fields_return_unavailable(self) -> None:
        """Challenger 3 Finding 4 (compounding.py:554-664): malformed field values in valid JSON must return available=False."""
        sim_m2 = harness.require_contract("src.hyperliquid_rv.portfolio.compounding", "simulate_empirical_m2_track", milestone="M3")
        with harness.isolated_workspace() as ws:
            for idx, payload in enumerate(('{"spa_pvalue": "not-a-float"}', '{"metadata": [1]}', '{"pbo": "bad"}')):
                bad_t = ws / f"bad_fields_{idx}.json"
                bad_t.write_text(payload, encoding="utf-8")
                res = sim_m2(tournament_json_path=bad_t)
                self.assertFalse(res.get("available", True), msg=f"Expected available=False for {payload}")


class TestTier5ConfigDocsPackageParity(unittest.TestCase):
    """Parity verification across config, RUNBOOK CLI flags, FINAL_17_POINT_REPORT.md vs JSON artifacts, and PermissionGate."""

    def test_hardened_config_env_overrides_and_mainnet_secret_strip(self) -> None:
        cfg_mod = importlib.import_module("src.hyperliquid_rv.config")
        cfg_path = harness.require_artifact("config/hyperliquid_rv_config.json", milestone="M1")
        raw_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertFalse(raw_cfg["live_trading_enabled"])
        self.assertTrue(raw_cfg["networks"]["mainnet"]["read_only"])

        cfg = cfg_mod.load_config(cfg_path)
        self.assertFalse(cfg.live_trading_enabled)
        self.assertTrue(cfg.networks["mainnet"].read_only)

        mn_sec_env = cfg.credentials_env.mainnet_secret_key
        tn_sec_env = cfg.credentials_env.testnet_secret_key
        fake_env = {
            mn_sec_env: "0x" + "1" * 64,
            tn_sec_env: "0x" + "2" * 64,
            "HL_RV_DATA_DIR": str(REPO_ROOT / "data" / "hyperliquid_rv"),
        }
        mn_creds = cfg_mod.resolve_credentials(cfg, network="mainnet", env=fake_env)
        self.assertFalse(mn_creds.has_secret)
        self.assertEqual(mn_creds.secret_key, "")

        tn_creds = cfg_mod.resolve_credentials(cfg, network="testnet", env=fake_env)
        self.assertTrue(tn_creds.has_secret)
        self.assertNotIn("2" * 16, str(tn_creds))
        self.assertNotIn("2" * 16, repr(tn_creds))

        bad_cfg = dataclasses.replace(cfg, rate_limits=dataclasses.replace(cfg.rate_limits, rest_max_retries=True))  # type: ignore[arg-type]
        with self.assertRaises(cfg_mod.ConfigValidationError):
            cfg_mod.validate_config(bad_cfg)

    def test_hardened_runbook_cli_flags_and_final_report_json_parity(self) -> None:
        runbook = harness.require_artifact("docs/hyperliquid_rv/RUNBOOK.md", milestone="M6").read_text(encoding="utf-8")
        report = harness.require_artifact("docs/hyperliquid_rv/FINAL_17_POINT_REPORT.md", milestone="M6").read_text(encoding="utf-8")
        tourn = json.loads(harness.require_artifact("data/hyperliquid_rv/tournament_results.json", milestone="M2").read_text(encoding="utf-8"))
        comp = json.loads(harness.require_artifact("data/hyperliquid_rv/compounding_study.json", milestone="M3").read_text(encoding="utf-8"))
        soak = json.loads(harness.require_artifact("data/hyperliquid_rv/soak_results.json", milestone="M6").read_text(encoding="utf-8"))

        self.assertIn("Promising but insufficiently validated", report)
        self.assertEqual(tourn["holdout_passed"], False)
        self.assertEqual(tourn["retained_sleeves"], [])
        self.assertAlmostEqual(float(tourn["pbo"]), 0.8667, places=4)
        self.assertAlmostEqual(float(tourn["spa_pvalue"]), 0.9526, places=4)
        self.assertIn("0.8667", report)
        self.assertIn("0.9526", report)
        self.assertEqual(int(tourn["metadata"]["n_bars"]), 4321)
        self.assertEqual(int(tourn["metadata"]["n_coins"]), 35)
        self.assertEqual(int(tourn["wfo_summary"]["n_folds"]), 54)
        self.assertIn("4,321", report)
        self.assertIn("35", report)
        self.assertIn("54", report)
        self.assertEqual(float(comp["min_viable_capital_usd"]), 250.0)
        self.assertEqual(float(comp["min_viable_capital_breakdown"]["empirical_survival_recommended_usd"]), 500.0)
        self.assertFalse(soak["live_trading_enabled"])
        self.assertTrue(soak["mainnet_read_only"])
        self.assertEqual(int(soak["mainnet_exchange_calls"]), 0)

        for script_name, expected_flags in (
            ("collect_data.py", ("--mode", "--dry-run")),
            ("run_tournament.py", ("--pit-db", "--dry-run")),
            ("run_compounding_study.py", ("--tournament-json", "--dry-run")),
            ("run_shadow_testnet.py", ("--max-steps", "--dry-run")),
            ("ops_cli.py", ("status", "emergency-halt")),
        ):
            self.assertIn(script_name, runbook)
            cli_path = harness.require_cli(script_name)
            res = harness.run_cli(cli_path, ["--help"], cwd=REPO_ROOT)
            self.assertEqual(res.returncode, 0, msg=f"{script_name} --help failed: {res.stderr}")
            for fl in expected_flags:
                self.assertIn(fl, res.stdout, msg=f"{script_name} --help missing documented flag {fl}")

    def test_hardened_permission_gate_and_protected_files_parity(self) -> None:
        perm_mod = importlib.import_module("src.paa_os.permissions")
        gate = perm_mod.PermissionGate()
        self_text = "\n".join("+" + ln for ln in Path(__file__).read_text(encoding="utf-8").splitlines())
        ok, violations = gate.inspect_candidate_diff(["tests/hyperliquid_rv/e2e/test_e2e_tier5_adversarial.py"], self_text)
        self.assertTrue(ok, msg=f"PermissionGate violations on Tier 5 suite: {violations}")
        self.assertEqual(violations, [])

        paa_cfg_path = REPO_ROOT / "config" / "paa_autonomy_config.json"
        paa_cfg = json.loads(paa_cfg_path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(paa_cfg.get("permissions", {}).get("protected_files", [])), 16)


if __name__ == "__main__":
    unittest.main()
