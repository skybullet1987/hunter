"""Pure-stdlib unit and integration tests for M4 F-12, F-13, and carry-forward hardenings."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import threading
import time
import types
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.config import ConfigValidationError, load_config, validate_config  # noqa: E402
from src.hyperliquid_rv.data.pit_store import PitBar  # noqa: E402
from src.hyperliquid_rv.exchange.client import (  # noqa: E402
    ExchangeClient,
    HyperliquidApiError,
    InfoClient,
    LiveTradingDisabledError,
    SigningUnavailableError,
)
from src.hyperliquid_rv.exchange.specs import ExchangeSpecsRegistry, FeeSchedule  # noqa: E402
from src.hyperliquid_rv.exchange.ws_feed import HyperliquidWsFeed  # noqa: E402
from src.hyperliquid_rv.execution import (  # noqa: E402
    HyperliquidExecutor,
    InvalidStateTransitionError,
    PairExecutionState,
    PairExecutionStateMachine,
    TradeThesis,
    build_trade_thesis,
    check_open_order_wall,
    compute_expected_net_edge_bps,
    emergency_flatten_pair,
    execute_pair_entry,
    execute_thesis_roundtrip,
    execute_with_simulated_crash,
    recover_from_crash,
    sequence_legs_by_funding,
    submit_reduce_only_exit,
    validate_trade_thesis,
)
from src.hyperliquid_rv.execution.signals import _estimate_spread_vol_bps  # noqa: E402
from src.hyperliquid_rv.ledger import (  # noqa: E402
    AccountingLedger,
    EventJournal,
    reconcile_cash_and_positions,
    reconcile_with_exchange,
    verify_equity_conservation,
)
from src.hyperliquid_rv.research import regimes as regimes_mod  # noqa: E402
from src.hyperliquid_rv.research import stats as stats_mod  # noqa: E402
from src.hyperliquid_rv.portfolio.risk_manager import RiskCheckResult, RiskManager  # noqa: E402
from src.hyperliquid_rv.portfolio.sizing import AllocationPlan  # noqa: E402
from tests.hyperliquid_rv.e2e import harness  # noqa: E402


def _make_bars(
    coins: tuple[str, ...],
    n: int = 60,
    funding_map: dict[str, float] | None = None,
) -> dict[str, list[PitBar]]:
    base_ts = 1700002800000
    base_px = {"BTC": 40000.0, "ETH": 2000.0, "SOL": 100.0, "XRP": 0.60}
    out: dict[str, list[PitBar]] = {}
    for coin in coins:
        px0 = base_px.get(coin, 100.0)
        fr = (funding_map or {}).get(coin, 0.0000125)
        rows: list[PitBar] = []
        for i in range(n):
            ts = base_ts + i * 3_600_000
            px = px0 * (1.0 + 0.002 * ((i % 7) - 3))
            rows.append(
                PitBar(
                    ts_ms=ts,
                    coin=coin,
                    open=px,
                    high=px * 1.005,
                    low=px * 0.995,
                    close=px,
                    volume=5000.0,
                    mark_px=px,
                    oracle_px=px,
                    funding_rate=fr,
                    open_interest=25000.0,
                    best_bid=px * 0.9995,
                    best_ask=px * 1.0005,
                    bid_depth_usd=50000.0,
                    ask_depth_usd=50000.0,
                    event_ts_ms=ts,
                    receipt_ts_ms=ts + 15,
                )
            )
        out[coin] = rows
    return out


class _TestSigner:
    def sign_l1_action(self, action, nonce_ms, *, is_mainnet, vault_address=None, expires_after_ms=None):
        _ = (action, vault_address, expires_after_ms)
        assert not is_mainnet
        return {"r": "0x" + "0" * 63 + "1", "s": "0x" + "0" * 63 + "2", "v": 27}


def _mock_transport(srv: harness.MockHyperliquidServer):
    import urllib.error
    import urllib.request

    def _fn(_url: str, payload: dict, timeout: float):
        req = urllib.request.Request(
            srv.exchange_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return int(resp.status), {k.lower(): v for k, v in resp.headers.items()}, resp.read()
        except urllib.error.HTTPError as err:
            return int(err.code), {k.lower(): v for k, v in (err.headers.items() if err.headers else [])}, err.read()

    return _fn


class TestF12SignalsAndThesis(unittest.TestCase):
    def setUp(self) -> None:
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        self.specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

    def test_net_edge_and_thesis_validation_geometry(self) -> None:
        fees = FeeSchedule()
        net = compute_expected_net_edge_bps(
            gross_edge_bps=30.0,
            fee_schedule=fees,
            maker_legs=2,
            taker_legs=2,
            expected_funding_bps=-2.0,
            expected_slippage_bps=3.0,
        )
        self.assertAlmostEqual(net, 13.0, places=6)

        with self.assertRaises(ValueError):
            compute_expected_net_edge_bps(float("nan"))

        good = TradeThesis(
            thesis_id="th-1",
            sleeve_id="sleeve_1_cointegration",
            pair_id="ETH-SOL",
            legs=("ETH", "SOL"),
            target_sizes=(0.1, -2.0),
            hedge_ratio=20.0,
            entry_z=-2.5,
            target_z=0.0,
            stop_z=-4.0,
            time_stop_sec=3600,
            max_exposure_usd=400.0,
            expected_net_edge_bps=12.0,
            created_ts_ms=1700002800000,
        )
        self.assertTrue(validate_trade_thesis(good))

        for bad_kw in (
            {"stop_z": -1.5},
            {"target_z": -3.0},
            {"entry_z": 0.0},
            {"hedge_ratio": 0.0},
            {"time_stop_sec": 0},
            {"max_exposure_usd": -1.0},
            {"expected_net_edge_bps": 0.0},
        ):
            with self.assertRaises(ValueError):
                validate_trade_thesis(replace(good, **bad_kw))

    def test_build_trade_thesis_funding_flip_and_precision_filters(self) -> None:
        bars = _make_bars(("ETH", "SOL"), funding_map={"ETH": 0.0008, "SOL": -0.0008})
        suppressed = build_trade_thesis(
            pair_id="ETH-SOL",
            panel=bars,
            specs=self.specs,
            notional_usd=400.0,
            forced_direction={"ETH": 1.0, "SOL": -1.0},
            expected_gross_edge_bps=12.0,
        )
        self.assertIsNone(suppressed)

        allowed = build_trade_thesis(
            pair_id="ETH-SOL",
            panel=bars,
            specs=self.specs,
            notional_usd=400.0,
            forced_direction={"ETH": -1.0, "SOL": 1.0},
            expected_gross_edge_bps=18.0,
            zscore_override=2.2,
        )
        self.assertIsNotNone(allowed)
        assert allowed is not None
        self.assertGreater(allowed.expected_net_edge_bps, 0.0)

        # $19 across 2 legs -> < $10/leg -> suppressed
        self.assertIsNone(
            build_trade_thesis(
                pair_id="ETH-XRP",
                panel=_make_bars(("ETH", "XRP")),
                specs=self.specs,
                notional_usd=19.0,
                zscore=-2.4,
                hedge_ratio=1.0,
                expected_gross_edge_bps=40.0,
            )
        )

        # Halted RiskCheckResult suppresses thesis
        halted = RiskCheckResult(allowed=False, state="HALTED", breaches=("KILL",), required_actions=("HALT",))
        self.assertIsNone(
            build_trade_thesis(
                pair_id="ETH-SOL",
                panel=bars,
                specs=self.specs,
                notional_usd=400.0,
                zscore=-2.4,
                hedge_ratio=20.0,
                expected_gross_edge_bps=40.0,
                risk_check=halted,
            )
        )

    def test_build_trade_thesis_as_of_causality_nan_fail_closed_and_regime_error(self) -> None:
        regimes_fx = harness.load_fixture("hl_market_regimes.json")
        panel: dict[str, list[PitBar]] = {}
        for coin in ("ETH", "SOL"):
            rows: list[PitBar] = []
            for idx, c in enumerate(regimes_fx["candles"][coin]):
                ts = int(c["T"]) + 1
                px = float(c["c"])
                fr = float(regimes_fx["funding_history"][coin][idx]["fundingRate"])
                rows.append(
                    PitBar(
                        ts_ms=ts,
                        coin=coin,
                        open=float(c["o"]),
                        high=float(c["h"]),
                        low=float(c["l"]),
                        close=px,
                        volume=float(c["v"]),
                        mark_px=px,
                        oracle_px=px,
                        funding_rate=fr,
                        open_interest=50000.0,
                        best_bid=px * 0.9995,
                        best_ask=px * 1.0005,
                        bid_depth_usd=50000.0,
                        ask_depth_usd=50000.0,
                        event_ts_ms=ts,
                        receipt_ts_ms=ts + 15,
                    )
                )
            panel[coin] = rows

        cutoff_ts = panel["ETH"][299].ts_ms

        # Mutate bars strictly after cutoff_ts (price & funding shock)
        mutated = {
            coin: [
                replace(
                    b,
                    close=b.close * (3.0 if coin == "ETH" else 0.3),
                    funding_rate=(-0.05 if coin == "ETH" else 0.05),
                )
                if b.ts_ms > cutoff_ts
                else b
                for b in seq
            ]
            for coin, seq in panel.items()
        }

        th_clean = build_trade_thesis(
            pair_id="ETH-SOL",
            panel=panel,
            specs=self.specs,
            notional_usd=400.0,
            stats_module=stats_mod,
            regimes_module=regimes_mod,
            zscore_override=-2.4,
            as_of_ts_ms=cutoff_ts,
        )
        th_mut = build_trade_thesis(
            pair_id="ETH-SOL",
            panel=mutated,
            specs=self.specs,
            notional_usd=400.0,
            stats_module=stats_mod,
            regimes_module=regimes_mod,
            zscore_override=-2.4,
            as_of_ts_ms=cutoff_ts,
        )
        self.assertIsNotNone(th_clean)
        self.assertEqual(th_clean, th_mut)

        bars = _make_bars(("ETH", "SOL"), n=80)
        # NaN / inf edge or funding must fail closed (return None) consistently
        for kw in (
            {"expected_gross_edge_bps": float("nan")},
            {"expected_gross_edge_bps": float("inf")},
            {"expected_funding_bps": float("nan")},
            {"expected_funding_bps": float("-inf")},
        ):
            self.assertIsNone(
                build_trade_thesis(
                    pair_id="ETH-SOL",
                    panel=bars,
                    specs=self.specs,
                    notional_usd=400.0,
                    zscore=-2.4,
                    hedge_ratio=20.0,
                    **kw,
                )
            )

        # hedge_ratio meaningfully affects _estimate_spread_vol_bps
        vol_matched = _estimate_spread_vol_bps(("ETH", "SOL"), panel, hedge_ratio=20.0)
        vol_unmatched = _estimate_spread_vol_bps(("ETH", "SOL"), panel, hedge_ratio=1.0)
        self.assertNotAlmostEqual(vol_matched, vol_unmatched, places=3)

        # Unexpected exception in regimes_module.evaluate_regime must fail closed (None)
        bad_regime_mod = types.SimpleNamespace(evaluate_regime=lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom")))
        self.assertIsNone(
            build_trade_thesis(
                pair_id="ETH-SOL",
                panel=bars,
                specs=self.specs,
                notional_usd=400.0,
                zscore=-2.4,
                hedge_ratio=20.0,
                expected_gross_edge_bps=40.0,
                regimes_module=bad_regime_mod,
            )
        )


class TestF13ExecutionStateMachineAndRecovery(unittest.TestCase):
    def setUp(self) -> None:
        perp_meta, _ = harness.load_fixture("hl_meta_universe.json")
        self.specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=perp_meta)

    def test_state_machine_transitions_and_atomic_persistence(self) -> None:
        sm = PairExecutionStateMachine(thesis_id="th-sm", pair_id="ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0))
        with self.assertRaises(InvalidStateTransitionError):
            sm.on_hedged(1.0)

        sm.on_leg1_submitted("0x" + "a" * 32)
        sm.on_leg1_filled(0.1, avg_px=2000.0)
        sm.on_hedging_submitted("0x" + "b" * 32)
        sm.on_imbalanced("LEG2_REJECTED")
        sm.on_unwinding(cloid="0x" + "c" * 32)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sm.json"
            sm.save_atomic(p)
            loaded = PairExecutionStateMachine.load_from_file(p)
            self.assertEqual(loaded.state, PairExecutionState.UNWINDING)
            self.assertEqual(loaded.unwind_cloid, "0x" + "c" * 32)
            loaded.on_flat()
            self.assertEqual(loaded.state, PairExecutionState.FLAT)

    def test_fail_closed_safety_gates_and_loopback_isolation(self) -> None:
        with self.assertRaises(LiveTradingDisabledError):
            HyperliquidExecutor(specs=self.specs, testnet=True, live_trading_enabled=True)
        with self.assertRaises(LiveTradingDisabledError):
            HyperliquidExecutor(specs=self.specs, testnet=False, live_trading_enabled=False)
        with self.assertRaises(LiveTradingDisabledError):
            HyperliquidExecutor(specs=self.specs, exchange_url="https://api.hyperliquid.xyz/exchange", testnet=True)

        # Real testnet URL without signer must fail closed with SigningUnavailableError on submit
        ex_real = HyperliquidExecutor(
            specs=self.specs,
            exchange_url="https://api.hyperliquid-testnet.xyz/exchange",
            testnet=True,
        )
        with self.assertRaises(SigningUnavailableError):
            ex_real.submit_order(coin="ETH", is_buy=True, px=2000.0, sz=0.05, tif="Gtc")

    def test_funding_sequencing_cloid_retry_and_crash_recovery(self) -> None:
        seq1 = sequence_legs_by_funding(("ETH", "SOL"), (-0.1, 2.0), {"ETH": 0.0008, "SOL": 0.0008})
        seq2 = sequence_legs_by_funding(("ETH", "SOL"), (-0.1, 2.0), {"ETH": -0.0008, "SOL": -0.0008})
        self.assertEqual(list(seq2), list(reversed(seq1)))

        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            ws = Path(tmp)
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            srv.inject_fault("http_429", retry_after="0.02", match_coin="ETH", remaining_calls=1)
            srv.inject_fault("http_500", match_coin="ETH", remaining_calls=1)
            srv.inject_fault("partial_fill", fill_ratio=0.5, match_coin="ETH", remaining_calls=2)
            srv.inject_fault("reject_order", match_coin="SOL", remaining_calls=3)

            thesis = TradeThesis(
                thesis_id="th-unit-crash",
                sleeve_id="sleeve_1_cointegration",
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                target_sizes=(0.10, -2.0),
                hedge_ratio=20.0,
                entry_z=-2.5,
                target_z=0.0,
                stop_z=-4.0,
                time_stop_sec=3600,
                max_exposure_usd=400.0,
                expected_net_edge_bps=25.0,
                created_ts_ms=1700002800000,
            )
            j_path = ws / "journal.jsonl"
            s_path = ws / "state.json"
            sm_crash = execute_with_simulated_crash(
                ex, info, thesis, journal_path=j_path, state_path=s_path, account_address=acct_250
            )
            self.assertEqual(sm_crash.state, PairExecutionState.UNWINDING)

            srv.clear_faults()
            sm_rec = recover_from_crash(
                ex, info, account_address=acct_250, journal_path=j_path, state_path=s_path
            )
            self.assertEqual(sm_rec.state, PairExecutionState.FLAT)

            # Retry requests must share identical cloid with accepted ETH entry order
            eth_id = self.specs.get_spec("ETH").asset_id
            eth_posts = [
                (r["status_code"], r["body"]["action"]["orders"][0]["c"])
                for r in srv.requests
                if r["path"] == "/exchange"
                and r["body"]["action"].get("type") == "order"
                and r["body"]["action"]["orders"][0]["a"] == eth_id
                and not r["body"]["action"]["orders"][0]["r"]
            ]
            self.assertEqual(len({c for _, c in eth_posts}), 1)
            self.assertEqual(sum(1 for sc, _ in eth_posts if sc == 200), 1)

    def test_emergency_flatten_pair_open_order_wall_and_reduce_only_exit(self) -> None:
        acct_1000 = harness.load_fixture("hl_accounts.json")["acct_1000"]["user"]
        with harness.MockHyperliquidServer(default_account="acct_1000") as srv:
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_1000,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            srv.inject_fault("alo_reject", remaining_calls=2)
            res = emergency_flatten_pair(ex, info, account_address=acct_1000, coins=("ETH", "SOL"))
            self.assertEqual(res.state, PairExecutionState.FLAT)
            self.assertEqual(info.open_orders(acct_1000), [])

            self.assertTrue(check_open_order_wall(999, limit=1000))
            self.assertFalse(check_open_order_wall(1000, limit=1000, exchange_url=srv.exchange_url))

            srv.inject_fault("http_429", retry_after="0.02", remaining_calls=1)
            ro = submit_reduce_only_exit(
                "ETH", False, 2000.0, 0.0025,
                position_abs_sz=0.0025,
                exchange_url=srv.exchange_url,
                info_url=srv.info_url,
            )
            self.assertIn("filled", ro)

    def test_submit_idempotent_order_resubmits_after_canceled_or_rejected(self) -> None:
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with harness.MockHyperliquidServer(default_account="acct_250") as srv:
            router = HyperliquidExecutor(
                specs=self.specs,
                exchange_url=srv.exchange_url,
                info_url=srv.info_url,
                testnet=True,
                account_address=acct_250,
            )
            cloid = router.deterministic_cloid("th-idem-cancel", "ETH", "B")
            r1 = router.submit_order(
                coin="ETH", is_buy=True, px=1990.0, sz=0.05, tif="Alo", cloid=cloid, user=acct_250
            )
            oid1 = r1["response"]["data"]["statuses"][0]["resting"]["oid"]
            router.cancel_by_oid([("ETH", int(oid1))])
            st = router.info_client.order_status(acct_250, cloid)
            self.assertEqual(st.get("status"), "order")
            self.assertEqual((st.get("order") or {}).get("status"), "canceled")

            r2 = router.submit_idempotent_order(
                user=acct_250, coin="ETH", is_buy=True, px=1990.0, sz=0.05, tif="Alo", cloid=cloid
            )
            self.assertFalse(r2.get("deduplicated"))
            self.assertIn("resting", r2["response"]["data"]["statuses"][0])

            # Rejected / marginCanceled orderStatus must also not deduplicate
            with patch.object(
                router.info_client,
                "order_status",
                return_value={"status": "order", "order": {"status": "rejected", "order": {"cloid": cloid}}},
            ):
                r3 = router.submit_idempotent_order(
                    user=acct_250, coin="ETH", is_buy=True, px=1990.0, sz=0.05, tif="Alo", cloid="0x" + "f" * 32
                )
                self.assertFalse(r3.get("deduplicated"))

    def test_call_with_retry_500_recovery_prefers_avg_px_and_wall_propagates_signing_err(self) -> None:
        from src.hyperliquid_rv.execution.executor import _call_with_retry

        fake_info = types.SimpleNamespace(
            order_status=lambda _u, _c: {
                "status": "order",
                "order": {
                    "status": "filled",
                    "order": {"origSz": "0.1", "limitPx": "2050.0", "avgPx": "2012.5", "oid": 77},
                },
            }
        )
        attempts = {"n": 0}

        def _flaky():
            attempts["n"] += 1
            raise HyperliquidApiError(500, "Server error")

        res = _call_with_retry(
            _flaky, max_retries=1, backoff_base_sec=0.01, info_client=fake_info, user="0x1", cloid="0x2"
        )
        self.assertEqual(res["response"]["data"]["statuses"][0]["filled"]["avgPx"], "2012.5")

        # check_open_order_wall must propagate SigningUnavailableError on real testnet URL without signer
        with self.assertRaises(SigningUnavailableError):
            check_open_order_wall(
                1000,
                limit=1000,
                exchange_url="https://api.hyperliquid-testnet.xyz/exchange",
                user="0x1111000000000000000000000000000000001000",
            )

    def test_recover_from_crash_reject_fails_no_synthetic_fill_and_zero_net_pos_no_dup(self) -> None:
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            ws = Path(tmp)
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            srv.inject_fault("reject_order", match_coin="SOL", remaining_calls=3)
            thesis = TradeThesis(
                thesis_id="th-rec-reject",
                sleeve_id="s1",
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                target_sizes=(0.10, -2.0),
                hedge_ratio=20.0,
                entry_z=-2.5,
                target_z=0.0,
                stop_z=-4.0,
                time_stop_sec=3600,
                max_exposure_usd=400.0,
                expected_net_edge_bps=25.0,
                created_ts_ms=1700002800000,
            )
            j_path = ws / "j1.jsonl"
            s_path = ws / "s1.json"
            execute_with_simulated_crash(ex, info, thesis, journal_path=j_path, state_path=s_path, account_address=acct_250)

            # Reject recovery unwind -> MUST transition to FAILED and NEVER write synthetic FILL
            srv.clear_faults()
            srv.inject_fault("reject_order", match_coin="ETH", remaining_calls=2)
            sm_fail = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_path, state_path=s_path)
            self.assertEqual(sm_fail.state, PairExecutionState.FAILED)
            fills_in_j = [e for e in EventJournal(j_path).read_events() if e["type"] == "FILL"]
            self.assertEqual(len(fills_in_j), 1)

            # Journal with fills netting to 0.0 -> 0 extra /exchange orders submitted
            j_zero = ws / "j_zero.jsonl"
            s_zero = ws / "s_zero.json"
            jz = EventJournal(j_zero)
            jz.append({"type": "DEPOSIT", "amount_usd": 250.0})
            jz.append({"type": "FILL", "fill_id": "e1", "coin": "ETH", "side": "B", "sz": 0.1, "px": 2000.0, "fee_usd": 0.09})
            jz.append({"type": "FILL", "fill_id": "u1", "coin": "ETH", "side": "A", "sz": 0.1, "px": 2000.0, "fee_usd": 0.09})
            sm_z = PairExecutionStateMachine("th-z", "ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0))
            sm_z.on_leg1_submitted("0x" + "1" * 32)
            sm_z.on_leg1_filled(0.1, avg_px=2000.0)
            sm_z.on_imbalanced("LEG2_FAIL")
            sm_z.on_unwinding(cloid="0x" + "2" * 32)
            sm_z.save_atomic(s_zero)

            ex_reqs_before = len([r for r in srv.requests if r["path"] == "/exchange"])
            sm_z_rec = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_zero, state_path=s_zero)
            ex_reqs_after = len([r for r in srv.requests if r["path"] == "/exchange"])
            self.assertEqual(ex_reqs_after, ex_reqs_before)
            self.assertEqual(sm_z_rec.state, PairExecutionState.FLAT)

            # Deduplicated already-filled unwind missing from journal -> appends missing FILL before FLAT
            srv.clear_faults()
            j_dedup = ws / "j_dedup.jsonl"
            s_dedup = ws / "s_dedup.json"
            jd = EventJournal(j_dedup)
            jd.append({"type": "DEPOSIT", "amount_usd": 250.0})
            jd.append({"type": "FILL", "fill_id": "e_dedup", "coin": "ETH", "side": "B", "sz": 0.1, "px": 2000.0, "fee_usd": 0.09})
            unwind_cloid = HyperliquidExecutor.deterministic_cloid("th-dedup", "ETH", "A", role="unwind")
            router_d = HyperliquidExecutor(specs=self.specs, exchange_client=ex, info_client=info, account_address=acct_250)
            router_d.submit_order(
                coin="ETH", is_buy=False, px=1990.0, sz=0.1, tif="Ioc", reduce_only=True, cloid=unwind_cloid, position_abs_sz=0.1, user=acct_250
            )
            sm_d = PairExecutionStateMachine("th-dedup", "ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0))
            sm_d.on_leg1_submitted("0x" + "3" * 32)
            sm_d.on_leg1_filled(0.1, avg_px=2000.0)
            sm_d.on_imbalanced("LEG2_FAIL")
            sm_d.on_unwinding(cloid=unwind_cloid)
            sm_d.save_atomic(s_dedup)
            sm_d_rec = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_dedup, state_path=s_dedup)
            self.assertEqual(sm_d_rec.state, PairExecutionState.FLAT)
            snap_d = AccountingLedger.replay_from_journal(j_dedup)
            self.assertEqual(snap_d.open_positions, {})

    def test_pair_execution_unwind_and_exit_rejects_and_partial_emergency_flatten_and_3leg_basket(self) -> None:
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with harness.MockHyperliquidServer(default_account="acct_250") as srv:
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            thesis2 = TradeThesis(
                thesis_id="th-unw-rej",
                sleeve_id="s1",
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                target_sizes=(0.05, -1.0),
                hedge_ratio=20.0,
                entry_z=-2.5,
                target_z=0.0,
                stop_z=-4.0,
                time_stop_sec=3600,
                max_exposure_usd=200.0,
                expected_net_edge_bps=25.0,
                created_ts_ms=1700002800000,
            )

            # Unwind reject -> FAILED (not FLAT)
            srv.inject_fault("reject_order", match_coin="SOL", remaining_calls=1)
            srv.inject_fault("reject_order", match_coin="ETH", remaining_calls=2)
            # Let Leg 1 ETH succeed first by clearing and re-injecting only after Leg 1: use top_level? No, order_idx=0 with remaining_calls!
            srv.clear_faults()
            # Use custom transport wrapper to reject ETH only on reduceOnly=True
            orig_transport = _mock_transport(srv)

            def _reject_ro_eth(url: str, payload: dict, timeout: float):
                action = payload.get("action") or {}
                if action.get("type") == "order":
                    for o in action.get("orders") or []:
                        if o.get("a") == self.specs.get_spec("ETH").asset_id and o.get("r") is True:
                            body = json.dumps({"status": "ok", "response": {"type": "order", "data": {"statuses": [{"error": "Unwind rejected"}]}}}).encode("utf-8")
                            return 200, {}, body
                return orig_transport(url, payload, timeout)

            ex_ro_rej = ExchangeClient(
                self.specs, testnet=True, live_trading_enabled=False, account_address=acct_250, signer=_TestSigner(), transport=_reject_ro_eth
            )
            srv.inject_fault("reject_order", match_coin="SOL", remaining_calls=1)
            res_unw_fail = execute_thesis_roundtrip(ex_ro_rej, info, thesis2, account_address=acct_250)
            self.assertEqual(res_unw_fail.state, PairExecutionState.FAILED)
            self.assertIn("UNWIND_FAILED", res_unw_fail.error)

            # Exit reject when exit_after_hedge=True -> FAILED (not FLAT)
            srv.clear_faults()
            res_exit_fail = execute_thesis_roundtrip(ex_ro_rej, info, thesis2, exit_after_hedge=True, account_address=acct_250)
            self.assertEqual(res_exit_fail.state, PairExecutionState.FAILED)
            self.assertIn("EXIT_FAILED", res_exit_fail.error)

            # 3-leg basket roundtrip: executes, hedges, and exits ALL 3 legs (BTC, ETH, SOL)
            srv.reset()
            thesis3 = TradeThesis(
                thesis_id="th-3leg",
                sleeve_id="s9",
                pair_id="BTC-ETH-SOL",
                legs=("BTC", "ETH", "SOL"),
                target_sizes=(0.01, -0.1, -1.0),
                hedge_ratio=1.0,
                entry_z=-2.5,
                target_z=0.0,
                stop_z=-4.0,
                time_stop_sec=3600,
                max_exposure_usd=800.0,
                expected_net_edge_bps=30.0,
                created_ts_ms=1700002800000,
            )
            res3 = execute_thesis_roundtrip(ex, info, thesis3, exit_after_hedge=True, account_address=acct_250)
            self.assertEqual(res3.state, PairExecutionState.FLAT)
            order_assets = [
                o["a"]
                for r in srv.requests
                if r["path"] == "/exchange" and r["body"]["action"].get("type") == "order"
                for o in r["body"]["action"].get("orders", [])
            ]
            for coin in ("BTC", "ETH", "SOL"):
                aid = self.specs.get_spec(coin).asset_id
                self.assertEqual(order_assets.count(aid), 2, f"Expected entry + exit for {coin}")

            # 3-leg basket unwinds BOTH Leg 2 and Leg 1 when Leg 3 rejects
            srv.reset()
            srv.inject_fault("reject_order", match_coin="SOL", remaining_calls=2)
            res3_unw = execute_thesis_roundtrip(ex, info, thesis3, account_address=acct_250)
            self.assertEqual(res3_unw.state, PairExecutionState.FLAT)
            ro_assets = {
                o["a"]
                for r in srv.requests
                if r["path"] == "/exchange" and r["body"]["action"].get("type") == "order"
                for o in r["body"]["action"].get("orders", [])
                if o.get("r") is True
            }
            self.assertEqual(
                ro_assets,
                {self.specs.get_spec("BTC").asset_id, self.specs.get_spec("ETH").asset_id},
            )

            # <2 legs raises ValueError
            with self.assertRaises(ValueError):
                execute_thesis_roundtrip(
                    ex, info, replace(thesis2, legs=("ETH",), target_sizes=(0.05,)), account_address=acct_250
                )

            # emergency_flatten_pair partial Ioc fill remainder loops until full flatten (and fails if max_attempts exhausted)
            acct_1000 = harness.load_fixture("hl_accounts.json")["acct_1000"]["user"]
            srv.reset()
            srv.set_account_profile("acct_1000")
            before_fills = len(info.user_fills_by_time(acct_1000, 0))
            srv.inject_fault("alo_reject", match_type="order", match_coin="ETH", remaining_calls=1)
            srv.inject_fault("partial_fill", fill_ratio=0.4, match_type="order", match_coin="ETH", remaining_calls=3)
            res_flat_loop = emergency_flatten_pair(ex, info, account_address=acct_1000, coins=("ETH",), max_attempts=6)
            self.assertEqual(res_flat_loop.state, PairExecutionState.FLAT)
            eth_fills = [
                f for f in info.user_fills_by_time(acct_1000, 0)[before_fills:]
                if f["coin"] == "ETH" and f["side"] == "A"
            ]
            self.assertAlmostEqual(sum(float(f["sz"]) for f in eth_fills), 0.25, places=6)

            srv.reset()
            srv.set_account_profile("acct_1000")
            srv.inject_fault("alo_reject", match_type="order", match_coin="ETH", remaining_calls=1)
            srv.inject_fault("partial_fill", fill_ratio=0.4, match_type="order", match_coin="ETH", remaining_calls=5)
            res_flat_fail = emergency_flatten_pair(ex, info, account_address=acct_1000, coins=("ETH",), max_attempts=2)
            self.assertEqual(res_flat_fail.state, PairExecutionState.FAILED)

    def test_partial_hedge_fill_triggers_imbalanced_unwind_to_flat(self) -> None:
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with harness.MockHyperliquidServer(default_account="acct_250") as srv:
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            srv.inject_fault("partial_fill", fill_ratio=0.4, match_coin="SOL", remaining_calls=1)
            thesis = TradeThesis(
                thesis_id="th-partial-hedge",
                sleeve_id="s1",
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                target_sizes=(0.1, -2.0),
                hedge_ratio=20.0,
                entry_z=-2.5,
                target_z=0.0,
                stop_z=-4.0,
                time_stop_sec=3600,
                max_exposure_usd=400.0,
                expected_net_edge_bps=25.0,
                created_ts_ms=1700002800000,
            )
            res = execute_thesis_roundtrip(ex, info, thesis, account_address=acct_250)
            self.assertNotEqual(res.state, PairExecutionState.HEDGED)
            self.assertEqual(res.state, PairExecutionState.FLAT)
            self.assertNotIn(PairExecutionState.HEDGED, res.transitions)
            self.assertIn(PairExecutionState.IMBALANCED, res.transitions)
            self.assertIn(PairExecutionState.UNWINDING, res.transitions)
            self.assertIn("LEG2_PARTIAL_HEDGE", res.error)
            self.assertAlmostEqual(res.leg1_filled_sz, 0.1, places=6)
            self.assertAlmostEqual(res.leg2_filled_sz, 0.8, places=6)
            self.assertEqual(info.clearinghouse_state(acct_250).get("assetPositions", []), [])

    def test_recover_from_crash_leg1_submitted_and_init_with_journal_fill(self) -> None:
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            ws = Path(tmp)
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            router = HyperliquidExecutor(
                specs=self.specs,
                exchange_client=ex,
                info_client=info,
                account_address=acct_250,
            )
            for tag, use_leg1_submitted in (("l1sub", True), ("init", False)):
                srv.reset()
                # Open real 0.1 ETH position on server to match the journaled FILL
                router.submit_order(
                    coin="ETH",
                    is_buy=True,
                    px=2020.0,
                    sz=0.1,
                    tif="Ioc",
                    cloid=router.deterministic_cloid(f"th-{tag}", "ETH", "B", role="entry"),
                    user=acct_250,
                )
                j_path = ws / f"j_{tag}.jsonl"
                s_path = ws / f"s_{tag}.json"
                j = EventJournal(j_path)
                j.append({"type": "DEPOSIT", "amount_usd": 250.0})
                j.append(
                    {
                        "type": "FILL",
                        "fill_id": f"e_{tag}",
                        "coin": "ETH",
                        "side": "B",
                        "sz": 0.1,
                        "px": 2000.0,
                        "fee_usd": 0.09,
                    }
                )
                sm = PairExecutionStateMachine(
                    f"th-{tag}", "ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0)
                )
                if use_leg1_submitted:
                    sm.on_leg1_submitted(
                        router.deterministic_cloid(f"th-{tag}", "ETH", "B", role="entry"),
                        coin="ETH",
                        target_sz=0.1,
                    )
                sm.save_atomic(s_path)

                sm_rec = recover_from_crash(
                    ex, info, account_address=acct_250, journal_path=j_path, state_path=s_path
                )
                self.assertEqual(sm_rec.state, PairExecutionState.FLAT)
                self.assertEqual(AccountingLedger.replay_from_journal(j_path).open_positions, {})
                self.assertEqual(info.clearinghouse_state(acct_250).get("assetPositions", []), [])

    def test_recover_from_crash_second_pass_remainder_cloid_after_partial_unwind(self) -> None:
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            ws = Path(tmp)
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            srv.inject_fault("reject_order", match_coin="SOL", remaining_calls=3)
            thesis = TradeThesis(
                thesis_id="th-rem-cloid",
                sleeve_id="s1",
                pair_id="ETH-SOL",
                legs=("ETH", "SOL"),
                target_sizes=(0.10, -2.0),
                hedge_ratio=20.0,
                entry_z=-2.5,
                target_z=0.0,
                stop_z=-4.0,
                time_stop_sec=3600,
                max_exposure_usd=400.0,
                expected_net_edge_bps=25.0,
                created_ts_ms=1700002800000,
            )
            j_path = ws / "j_rem.jsonl"
            s_path = ws / "s_rem.json"
            execute_with_simulated_crash(
                ex, info, thesis, journal_path=j_path, state_path=s_path, account_address=acct_250
            )

            # Pass 1: partial Ioc unwind fills 0.04 of 0.10 -> FAILED with 0.06 remaining
            srv.clear_faults()
            srv.inject_fault("partial_fill", fill_ratio=0.4, match_coin="ETH", remaining_calls=1)
            sm_p1 = recover_from_crash(
                ex, info, account_address=acct_250, journal_path=j_path, state_path=s_path
            )
            self.assertEqual(sm_p1.state, PairExecutionState.FAILED)
            self.assertIn("RECOVERY_UNWIND_PARTIAL", sm_p1.last_error)
            snap_p1 = AccountingLedger.replay_from_journal(j_path)
            self.assertAlmostEqual(snap_p1.open_positions.get("ETH", 0.0), 0.06, places=6)
            first_unwind_cloid = sm_p1.unwind_cloid

            # Pass 2: derives fresh remainder cloid and unwinds remaining 0.06 to FLAT
            srv.clear_faults()
            sm_p2 = recover_from_crash(
                ex, info, account_address=acct_250, journal_path=j_path, state_path=s_path
            )
            self.assertEqual(sm_p2.state, PairExecutionState.FLAT)
            self.assertIsNotNone(sm_p2.unwind_cloid)
            self.assertNotEqual(sm_p2.unwind_cloid, first_unwind_cloid)
            self.assertEqual(AccountingLedger.replay_from_journal(j_path).open_positions, {})
            self.assertEqual(info.clearinghouse_state(acct_250).get("assetPositions", []), [])

    def test_recover_from_crash_unwinds_all_open_legs_to_flat(self) -> None:
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            ws = Path(tmp)
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            router = HyperliquidExecutor(
                specs=self.specs,
                exchange_client=ex,
                info_client=info,
                account_address=acct_250,
            )

            def _net_exchange_fills() -> dict[str, float]:
                net: dict[str, float] = {}
                for f in info.user_fills_by_time(acct_250, 0):
                    coin = str(f["coin"])
                    sz = float(f["sz"])
                    net[coin] = net.get(coin, 0.0) + (sz if f["side"] == "B" else -sz)
                return {k: round(v, 8) for k, v in net.items() if abs(v) > 1e-8}

            for tag in ("hedging", "imbalanced", "hedged"):
                srv.reset()
                router.submit_order(
                    coin="ETH",
                    is_buy=True,
                    px=2020.0,
                    sz=0.1,
                    tif="Ioc",
                    cloid=router.deterministic_cloid(f"th-ml-{tag}", "ETH", "B", role="entry"),
                    user=acct_250,
                )
                router.submit_order(
                    coin="SOL",
                    is_buy=False,
                    px=98.0,
                    sz=0.8,
                    tif="Ioc",
                    cloid=router.deterministic_cloid(f"th-ml-{tag}", "SOL", "A", role="hedge"),
                    user=acct_250,
                )
                j_path = ws / f"j_{tag}.jsonl"
                s_path = ws / f"s_{tag}.json"
                j = EventJournal(j_path)
                j.append({"type": "DEPOSIT", "amount_usd": 250.0})
                j.append({"type": "FILL", "fill_id": f"e1_{tag}", "coin": "ETH", "side": "B", "sz": 0.1, "px": 2000.0, "fee_usd": 0.09})
                j.append({"type": "FILL", "fill_id": f"e2_{tag}", "coin": "SOL", "side": "A", "sz": 0.8, "px": 100.0, "fee_usd": 0.036})
                sm = PairExecutionStateMachine(f"th-ml-{tag}", "ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0))
                sm.on_leg1_submitted(router.deterministic_cloid(f"th-ml-{tag}", "ETH", "B", role="entry"))
                sm.on_leg1_filled(0.1, avg_px=2000.0)
                sm.on_hedging_submitted(router.deterministic_cloid(f"th-ml-{tag}", "SOL", "A", role="hedge"))
                if tag == "imbalanced":
                    sm.on_imbalanced("LEG2_PARTIAL_HEDGE")
                elif tag == "hedged":
                    sm.on_hedged(0.8, avg_px=100.0)
                sm.save_atomic(s_path)

                sm_rec = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_path, state_path=s_path)
                self.assertEqual(sm_rec.state, PairExecutionState.FLAT)
                self.assertEqual(AccountingLedger.replay_from_journal(j_path).open_positions, {})
                self.assertEqual(_net_exchange_fills(), {})
                self.assertTrue(any(ev.get("type") == "UNWIND_COMPLETED" for ev in EventJournal(j_path).read_events()))

    def test_recover_from_crash_leg2_only_open_and_fail_closed_on_reject_or_partial(self) -> None:
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            ws = Path(tmp)
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            router = HyperliquidExecutor(
                specs=self.specs,
                exchange_client=ex,
                info_client=info,
                account_address=acct_250,
            )

            def _net_exchange_fills() -> dict[str, float]:
                net: dict[str, float] = {}
                for f in info.user_fills_by_time(acct_250, 0):
                    coin = str(f["coin"])
                    sz = float(f["sz"])
                    net[coin] = net.get(coin, 0.0) + (sz if f["side"] == "B" else -sz)
                return {k: round(v, 8) for k, v in net.items() if abs(v) > 1e-8}

            def _seed_eth_flat_sol_open(tag: str, state_kind: str) -> tuple[Path, Path]:
                srv.reset()
                router.submit_order(coin="ETH", is_buy=True, px=2020.0, sz=0.1, tif="Ioc", cloid=router.deterministic_cloid(f"th-{tag}", "ETH", "B", role="entry"), user=acct_250)
                router.submit_order(coin="ETH", is_buy=False, px=1980.0, sz=0.1, tif="Ioc", reduce_only=True, cloid=router.deterministic_cloid(f"th-{tag}", "ETH", "A", role="unwind"), user=acct_250)
                router.submit_order(coin="SOL", is_buy=False, px=98.0, sz=0.8, tif="Ioc", cloid=router.deterministic_cloid(f"th-{tag}", "SOL", "A", role="hedge"), user=acct_250)
                j_path = ws / f"j_{tag}.jsonl"
                s_path = ws / f"s_{tag}.json"
                j = EventJournal(j_path)
                j.append({"type": "DEPOSIT", "amount_usd": 250.0})
                j.append({"type": "FILL", "fill_id": f"e1_{tag}", "coin": "ETH", "side": "B", "sz": 0.1, "px": 2000.0, "fee_usd": 0.09})
                j.append({"type": "FILL", "fill_id": f"u1_{tag}", "coin": "ETH", "side": "A", "sz": 0.1, "px": 2000.0, "fee_usd": 0.09})
                j.append({"type": "FILL", "fill_id": f"e2_{tag}", "coin": "SOL", "side": "A", "sz": 0.8, "px": 100.0, "fee_usd": 0.036})
                sm = PairExecutionStateMachine(f"th-{tag}", "ETH-SOL", legs=("ETH", "SOL"), target_sizes=(0.1, -2.0))
                sm.on_leg1_submitted(router.deterministic_cloid(f"th-{tag}", "ETH", "B", role="entry"))
                sm.on_leg1_filled(0.1, avg_px=2000.0)
                sm.on_hedging_submitted(router.deterministic_cloid(f"th-{tag}", "SOL", "A", role="hedge"))
                if state_kind == "hedged":
                    sm.on_hedged(0.8, avg_px=100.0)
                else:
                    sm.on_imbalanced("CRASH_SOL_OPEN")
                    sm.on_unwinding(cloid=router.deterministic_cloid(f"th-{tag}", "ETH", "A", role="unwind"))
                    if state_kind == "failed":
                        sm.on_failed("PREV_UNWIND_FAILED")
                sm.save_atomic(s_path)
                return j_path, s_path

            # 1) Clean SOL unwind from UNWINDING, FAILED, and HEDGED
            for st_kind in ("unwinding", "failed", "hedged"):
                j_p, s_p = _seed_eth_flat_sol_open(f"clean_{st_kind}", st_kind)
                sm_rec = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_p, state_path=s_p)
                self.assertEqual(sm_rec.state, PairExecutionState.FLAT)
                self.assertEqual(AccountingLedger.replay_from_journal(j_p).open_positions, {})
                self.assertEqual(_net_exchange_fills(), {})
                self.assertTrue(any(ev.get("type") == "UNWIND_COMPLETED" for ev in EventJournal(j_p).read_events()))

            # 2) SOL unwind rejected -> fails closed to FAILED without UNWIND_COMPLETED
            j_rej, s_rej = _seed_eth_flat_sol_open("rej_sol", "unwinding")
            srv.inject_fault("reject_order", match_coin="SOL", remaining_calls=2)
            sm_rej = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_rej, state_path=s_rej)
            self.assertEqual(sm_rej.state, PairExecutionState.FAILED)
            self.assertFalse(any(ev.get("type") == "UNWIND_COMPLETED" for ev in EventJournal(j_rej).read_events()))
            self.assertAlmostEqual(AccountingLedger.replay_from_journal(j_rej).open_positions.get("SOL", 0.0), -0.8, places=6)

            # 3) SOL partial unwind -> records actual partial fill, fails closed to FAILED, Pass 2 rotates cloid & reaches FLAT
            j_part, s_part = _seed_eth_flat_sol_open("part_sol", "hedged")
            srv.inject_fault("partial_fill", fill_ratio=0.4, match_coin="SOL", remaining_calls=1)
            sm_p1 = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_part, state_path=s_part)
            self.assertEqual(sm_p1.state, PairExecutionState.FAILED)
            self.assertIn("RECOVERY_UNWIND_PARTIAL", sm_p1.last_error)
            self.assertFalse(any(ev.get("type") == "UNWIND_COMPLETED" for ev in EventJournal(j_part).read_events()))
            self.assertAlmostEqual(AccountingLedger.replay_from_journal(j_part).open_positions.get("SOL", 0.0), -0.48, places=6)

            srv.clear_faults()
            sm_p2 = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_part, state_path=s_part)
            self.assertEqual(sm_p2.state, PairExecutionState.FLAT)
            self.assertEqual(AccountingLedger.replay_from_journal(j_part).open_positions, {})
            self.assertEqual(_net_exchange_fills(), {})
            self.assertTrue(any(ev.get("type") == "UNWIND_COMPLETED" for ev in EventJournal(j_part).read_events()))

    def test_recover_from_crash_and_flatten_normalize_ieee754_float_dust(self) -> None:
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            ws = Path(tmp)
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            router = HyperliquidExecutor(
                specs=self.specs,
                exchange_client=ex,
                info_client=info,
                account_address=acct_250,
            )

            def _net_exchange_fills() -> dict[str, float]:
                net: dict[str, float] = {}
                for f in info.user_fills_by_time(acct_250, 0):
                    coin = str(f["coin"])
                    sz = float(f["sz"])
                    net[coin] = net.get(coin, 0.0) + (sz if f["side"] == "B" else -sz)
                return {k: round(v, 8) for k, v in net.items() if abs(v) > 1e-8}

            # 1) SOL (sz_decimals=2) -0.30 -> Pass 1 partial 1/3 (0.10) leaves -0.19999999999999998 -> Pass 2 unwinds 0.20 cleanly to FLAT
            # 2) SOL +0.70 -> Pass 1 partial 2/7 (0.20) leaves +0.49999999999999994 -> Pass 2 unwinds 0.50 cleanly to FLAT
            for tag, entry_is_buy, init_sz, fill_ratio, expected_rem in (
                ("neg030", False, 0.30, 1.0 / 3.0, -0.20),
                ("pos070", True, 0.70, 2.0 / 7.0, 0.50),
            ):
                srv.reset()
                router.submit_order(
                    coin="SOL",
                    is_buy=entry_is_buy,
                    px=102.0 if entry_is_buy else 98.0,
                    sz=init_sz,
                    tif="Ioc",
                    cloid=router.deterministic_cloid(f"th-dust-{tag}", "SOL", "B" if entry_is_buy else "A", role="entry"),
                    user=acct_250,
                )
                j_path = ws / f"j_{tag}.jsonl"
                s_path = ws / f"s_{tag}.json"
                j = EventJournal(j_path)
                j.append({"type": "DEPOSIT", "amount_usd": 250.0})
                j.append(
                    {
                        "type": "FILL",
                        "fill_id": f"e_{tag}",
                        "coin": "SOL",
                        "side": "B" if entry_is_buy else "A",
                        "sz": init_sz,
                        "px": 100.0,
                        "fee_usd": 0.0135,
                    }
                )
                sm = PairExecutionStateMachine(
                    f"th-dust-{tag}",
                    "ETH-SOL",
                    legs=("ETH", "SOL"),
                    target_sizes=(0.1, init_sz if entry_is_buy else -init_sz),
                )
                sm.on_leg1_submitted(router.deterministic_cloid(f"th-dust-{tag}", "ETH", "B", role="entry"))
                sm.on_leg1_filled(0.1, avg_px=2000.0)
                sm.on_hedging_submitted(router.deterministic_cloid(f"th-dust-{tag}", "SOL", "B" if entry_is_buy else "A", role="hedge"))
                sm.on_hedged(init_sz, avg_px=100.0)
                sm.save_atomic(s_path)

                srv.inject_fault("partial_fill", fill_ratio=fill_ratio, match_coin="SOL", remaining_calls=1)
                sm_p1 = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_path, state_path=s_path)
                self.assertEqual(sm_p1.state, PairExecutionState.FAILED)
                self.assertIn("RECOVERY_UNWIND_PARTIAL", sm_p1.last_error)
                rem_pos = AccountingLedger.replay_from_journal(j_path).open_positions.get("SOL", 0.0)
                self.assertAlmostEqual(rem_pos, expected_rem, places=8)

                srv.clear_faults()
                sm_p2 = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_path, state_path=s_path)
                self.assertEqual(sm_p2.state, PairExecutionState.FLAT, sm_p2.last_error)
                self.assertEqual(AccountingLedger.replay_from_journal(j_path).open_positions, {})
                self.assertEqual(_net_exchange_fills(), {})
                self.assertTrue(any(ev.get("type") == "UNWIND_COMPLETED" for ev in EventJournal(j_path).read_events()))

            # 3) emergency_flatten_pair also normalizes IEEE-754 float dust both on initial szi and after partial fill
            srv.reset()
            router.submit_order(
                coin="SOL",
                is_buy=False,
                px=98.0,
                sz=0.30,
                tif="Ioc",
                cloid=router.deterministic_cloid("th-dust-flat", "SOL", "A", role="entry"),
                user=acct_250,
            )
            srv.inject_fault("alo_reject", match_type="order", match_coin="SOL", remaining_calls=1)
            srv.inject_fault("partial_fill", fill_ratio=1.0 / 3.0, match_type="order", match_coin="SOL", remaining_calls=1)
            with patch.object(
                info,
                "clearinghouse_state",
                return_value={
                    "marginSummary": {"accountValue": "250.0"},
                    "assetPositions": [{"position": {"coin": "SOL", "szi": "-0.3", "entryPx": "100.0"}}],
                },
            ):
                res_flat = emergency_flatten_pair(ex, info, account_address=acct_250, coins=("SOL",), max_attempts=4)
            self.assertEqual(res_flat.state, PairExecutionState.FLAT, res_flat.error)
            self.assertEqual(_net_exchange_fills(), {})

            # Direct ULP-dust initial szi (-0.19999999999999998) in clearinghouseState -> submits 0.20 (not 0.19)
            srv.reset()
            router.submit_order(
                coin="SOL",
                is_buy=False,
                px=98.0,
                sz=0.20,
                tif="Ioc",
                cloid=router.deterministic_cloid("th-dust-flat2", "SOL", "A", role="entry"),
                user=acct_250,
            )
            srv.inject_fault("alo_reject", match_type="order", match_coin="SOL", remaining_calls=1)
            with patch.object(
                info,
                "clearinghouse_state",
                return_value={
                    "marginSummary": {"accountValue": "250.0"},
                    "assetPositions": [
                        {"position": {"coin": "SOL", "szi": "-0.19999999999999998", "entryPx": "100.0"}}
                    ],
                },
            ):
                res_flat_ulp = emergency_flatten_pair(ex, info, account_address=acct_250, coins=("SOL",), max_attempts=3)
            self.assertEqual(res_flat_ulp.state, PairExecutionState.FLAT, res_flat_ulp.error)
            self.assertEqual(_net_exchange_fills(), {})

    def test_recover_from_crash_empty_legs_discovers_journal_and_pair_coins_and_logs_cancel(self) -> None:
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            ws = Path(tmp)
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            router = HyperliquidExecutor(
                specs=self.specs,
                exchange_client=ex,
                info_client=info,
                account_address=acct_250,
            )

            # A) Empty sm.legs on "ETH-SOL" with SOL -0.8 open + unrelated thesis BTC +0.01 in shared journal
            srv.reset()
            sol_entry_cloid = router.deterministic_cloid("p3c", "SOL", "A", role="hedge")
            btc_other_cloid = router.deterministic_cloid("other-th", "BTC", "B", role="entry")
            router.submit_order(coin="SOL", is_buy=False, px=98.0, sz=0.8, tif="Ioc", cloid=sol_entry_cloid, user=acct_250)
            router.submit_order(coin="BTC", is_buy=True, px=61000.0, sz=0.01, tif="Ioc", cloid=btc_other_cloid, user=acct_250)

            j_shared = ws / "j_shared.jsonl"
            s_shared = ws / "s_shared.json"
            js = EventJournal(j_shared)
            js.append({"type": "DEPOSIT", "amount_usd": 250.0})
            js.append({"type": "ORDER_SUBMITTED", "thesis_id": "p3c", "coin": "SOL", "cloid": sol_entry_cloid, "sz": 0.8})
            js.append({"type": "FILL", "fill_id": "f_sol_p3c", "coin": "SOL", "side": "A", "sz": 0.8, "px": 100.0, "fee_usd": 0.036})
            js.append({"type": "ORDER_SUBMITTED", "thesis_id": "other-th", "coin": "BTC", "cloid": btc_other_cloid, "sz": 0.01})
            js.append({"type": "FILL", "fill_id": "f_btc_other", "coin": "BTC", "side": "B", "sz": 0.01, "px": 60000.0, "fee_usd": 0.27})

            sm_empty = PairExecutionStateMachine("p3c", "ETH-SOL", legs=(), target_sizes=())
            sm_empty.on_leg1_submitted(router.deterministic_cloid("p3c", "ETH", "B", role="entry"))
            sm_empty.on_imbalanced("CRASH_EMPTY_LEGS")
            sm_empty.save_atomic(s_shared)

            sm_rec = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_shared, state_path=s_shared)
            self.assertEqual(sm_rec.state, PairExecutionState.FLAT, sm_rec.last_error)
            snap_after = AccountingLedger.replay_from_journal(j_shared)
            # SOL recovered to 0.0, unrelated BTC thesis left untouched
            self.assertNotIn("SOL", snap_after.open_positions)
            self.assertAlmostEqual(snap_after.open_positions.get("BTC", 0.0), 0.01, places=8)
            self.assertTrue(any(ev.get("type") == "UNWIND_COMPLETED" for ev in js.read_events()))

            # B) Non-coin pair_id + empty sm.legs + resting open order -> discovers SOL via journal_events,
            # cancels open order, appends ORDER_CANCELED, and reconcile stays MATCH on open_orders & positions.
            srv.reset()
            sol_entry_2 = router.deterministic_cloid("p3d", "SOL", "A", role="entry")
            router.submit_order(coin="SOL", is_buy=False, px=98.0, sz=0.8, tif="Ioc", cloid=sol_entry_2, user=acct_250)
            alo_cloid = router.deterministic_cloid("p3d", "SOL", "B", role="alo")
            r_alo = router.submit_order(coin="SOL", is_buy=True, px=80.0, sz=0.2, tif="Alo", cloid=alo_cloid, user=acct_250)
            alo_oid = int(r_alo["response"]["data"]["statuses"][0]["resting"]["oid"])

            j_cancel = ws / "j_cancel.jsonl"
            s_cancel = ws / "s_cancel.json"
            jc = EventJournal(j_cancel)
            jc.append({"type": "DEPOSIT", "amount_usd": 250.0})
            jc.append({"type": "ORDER_SUBMITTED", "thesis_id": "p3d", "coin": "SOL", "cloid": sol_entry_2, "sz": 0.8})
            jc.append({"type": "FILL", "fill_id": "f_sol_p3d", "coin": "SOL", "side": "A", "sz": 0.8, "px": 100.0, "fee_usd": 0.036})
            jc.append({"type": "ORDER_SUBMITTED", "thesis_id": "p3d", "coin": "SOL", "cloid": alo_cloid, "oid": alo_oid, "sz": 0.2})

            sm_cancel = PairExecutionStateMachine("p3d", "CUSTOM_PAIR_1", legs=(), target_sizes=())
            sm_cancel.on_leg1_submitted(sol_entry_2)
            sm_cancel.on_imbalanced("CRASH_OPEN_ALO")
            sm_cancel.save_atomic(s_cancel)

            sm_c_rec = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_cancel, state_path=s_cancel)
            self.assertEqual(sm_c_rec.state, PairExecutionState.FLAT, sm_c_rec.last_error)
            self.assertEqual(info.open_orders(acct_250), [])
            cancel_evs = [ev for ev in jc.read_events() if ev.get("type") == "ORDER_CANCELED"]
            self.assertTrue(
                any(
                    (ev.get("payload") or {}).get("oid") == alo_oid
                    and (ev.get("payload") or {}).get("coin") == "SOL"
                    and (ev.get("payload") or {}).get("reason") == "CRASH_RECOVERY_CANCEL"
                    for ev in cancel_evs
                ),
                f"Expected ORDER_CANCELED for oid={alo_oid}, got {cancel_evs}",
            )
            ledger_c = AccountingLedger.replay_ledger_from_journal(j_cancel)
            self.assertEqual(ledger_c.positions, {})
            self.assertEqual(ledger_c.open_order_oids, set())
            rep_c = reconcile_with_exchange(ledger_c, info_url=srv.info_url, user=acct_250, drift_tol_usd=50.0)
            self.assertEqual(rep_c.status, "MATCH")
            self.assertEqual(rep_c.open_order_diffs, ())
            self.assertEqual(rep_c.position_diffs, {})

    def test_recover_from_crash_shared_journal_no_eth_fallback_bleed(self) -> None:
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            ws = Path(tmp)
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            router = HyperliquidExecutor(
                specs=self.specs,
                exchange_client=ex,
                info_client=info,
                account_address=acct_250,
            )

            sol_a_cloid = router.deterministic_cloid("th-A", "SOL", "A", role="entry")
            sol_a_alo_cloid = router.deterministic_cloid("th-A", "SOL", "B", role="alo")
            eth_b_cloid = router.deterministic_cloid("th-B", "ETH", "A", role="entry")
            btc_b_cloid = router.deterministic_cloid("th-B", "BTC", "B", role="entry")
            eth_b_alo_cloid = router.deterministic_cloid("th-B", "ETH", "B", role="alo")
            sol_b_alo_cloid = router.deterministic_cloid("th-B", "SOL", "B", role="alo")

            router.submit_order(coin="SOL", is_buy=False, px=98.0, sz=0.80, tif="Ioc", cloid=sol_a_cloid, user=acct_250)
            r_sol_a = router.submit_order(coin="SOL", is_buy=True, px=80.0, sz=0.20, tif="Alo", cloid=sol_a_alo_cloid, user=acct_250)
            oid_sol_a = int(r_sol_a["response"]["data"]["statuses"][0]["resting"]["oid"])

            router.submit_order(coin="ETH", is_buy=False, px=1980.0, sz=0.10, tif="Ioc", cloid=eth_b_cloid, user=acct_250)
            router.submit_order(coin="BTC", is_buy=True, px=61000.0, sz=0.01, tif="Ioc", cloid=btc_b_cloid, user=acct_250)
            r_eth_b = router.submit_order(coin="ETH", is_buy=True, px=1800.0, sz=0.05, tif="Alo", cloid=eth_b_alo_cloid, user=acct_250)
            oid_eth_b = int(r_eth_b["response"]["data"]["statuses"][0]["resting"]["oid"])
            r_sol_b = router.submit_order(coin="SOL", is_buy=True, px=80.0, sz=0.30, tif="Alo", cloid=sol_b_alo_cloid, user=acct_250)
            oid_sol_b = int(r_sol_b["response"]["data"]["statuses"][0]["resting"]["oid"])

            j_path = ws / "shared_pos.jsonl"
            s_path = ws / "state_a.json"
            j = EventJournal(j_path)
            j.append({"type": "DEPOSIT", "amount_usd": 250.0})
            j.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-A", "coin": "SOL", "cloid": sol_a_cloid, "sz": 0.80})
            j.append({"type": "FILL", "fill_id": "f_sol_a", "coin": "SOL", "side": "A", "sz": 0.80, "px": 100.0, "fee_usd": 0.036})
            j.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-A", "coin": "SOL", "cloid": sol_a_alo_cloid, "oid": oid_sol_a, "sz": 0.20})
            j.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-B", "coin": "ETH", "cloid": eth_b_cloid, "sz": 0.10})
            j.append({"type": "FILL", "fill_id": "f_eth_b", "coin": "ETH", "side": "A", "sz": 0.10, "px": 2000.0, "fee_usd": 0.09})
            j.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-B", "coin": "BTC", "cloid": btc_b_cloid, "sz": 0.01})
            j.append({"type": "FILL", "fill_id": "f_btc_b", "coin": "BTC", "side": "B", "sz": 0.01, "px": 60000.0, "fee_usd": 0.27})
            j.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-B", "coin": "ETH", "cloid": eth_b_alo_cloid, "oid": oid_eth_b, "sz": 0.05})
            j.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-B", "coin": "SOL", "cloid": sol_b_alo_cloid, "oid": oid_sol_b, "sz": 0.30})

            sm_a = PairExecutionStateMachine("th-A", "CUSTOM_BASKET_9", legs=(), target_sizes=())
            sm_a.on_leg1_submitted(sol_a_cloid)
            sm_a.on_imbalanced("CRASH_CUSTOM_BASKET")
            sm_a.save_atomic(s_path)

            sm_rec = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_path, state_path=s_path)
            self.assertEqual(sm_rec.state, PairExecutionState.FLAT, sm_rec.last_error)

            self.assertTrue(j.verify_chain(raise_on_error=True))
            snap_after = AccountingLedger.replay_from_journal(j_path)
            self.assertTrue(verify_equity_conservation(snap_after))
            self.assertNotIn("SOL", snap_after.open_positions)
            self.assertAlmostEqual(snap_after.open_positions.get("ETH", 0.0), -0.10, places=8)
            self.assertAlmostEqual(snap_after.open_positions.get("BTC", 0.0), 0.01, places=8)

            remaining_oids = {int(o["oid"]) for o in info.open_orders(acct_250)}
            self.assertEqual(remaining_oids, {oid_eth_b, oid_sol_b})

            cancel_evs = [ev for ev in j.read_events() if ev.get("type") == "ORDER_CANCELED"]
            self.assertEqual(len(cancel_evs), 1)
            self.assertEqual((cancel_evs[0].get("payload") or {}).get("oid"), oid_sol_a)
            self.assertEqual((cancel_evs[0].get("payload") or {}).get("thesis_id"), "th-A")

            net_ex_fills: dict[str, float] = {}
            for f in info.user_fills_by_time(acct_250, 0):
                c = str(f["coin"])
                sz = float(f["sz"])
                net_ex_fills[c] = net_ex_fills.get(c, 0.0) + (sz if f["side"] == "B" else -sz)
            net_ex_fills = {k: round(v, 8) for k, v in net_ex_fills.items() if abs(v) > 1e-8}
            self.assertEqual(net_ex_fills, {"ETH": -0.1, "BTC": 0.01})

            ledger_after = AccountingLedger.replay_ledger_from_journal(j_path)
            self.assertEqual(ledger_after.open_order_oids, {oid_eth_b, oid_sol_b})
            rep_match = reconcile_cash_and_positions(
                local_cash_usd=snap_after.cash_usd,
                exchange_cash_usd=snap_after.cash_usd,
                local_positions=ledger_after.positions,
                exchange_positions=net_ex_fills,
                local_open_oids=sorted(ledger_after.open_order_oids),
                exchange_open_oids=sorted(remaining_oids),
                drift_tol_usd=50.0,
            )
            self.assertEqual(rep_match.status, "MATCH")
            self.assertEqual(rep_match.open_order_diffs, ())
            self.assertEqual(rep_match.position_diffs, {})

            rep_ex = reconcile_with_exchange(ledger_after, info_url=srv.info_url, user=acct_250, drift_tol_usd=50.0)
            self.assertEqual(rep_ex.open_order_diffs, ())
            self.assertEqual(set(rep_ex.position_diffs.keys()), {"ETH", "BTC"})

    def test_recover_from_crash_shared_journal_zero_fill_resting_order_isolation(self) -> None:
        acct_250 = harness.load_fixture("hl_accounts.json")["acct_250"]["user"]
        with tempfile.TemporaryDirectory() as tmp, harness.MockHyperliquidServer(default_account="acct_250") as srv:
            ws = Path(tmp)
            info = InfoClient(base_url=srv.base_url)
            ex = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=acct_250,
                signer=_TestSigner(),
                transport=_mock_transport(srv),
            )
            router = HyperliquidExecutor(
                specs=self.specs,
                exchange_client=ex,
                info_client=info,
                account_address=acct_250,
            )

            sol_a_alo = router.deterministic_cloid("th-A", "SOL", "B", role="alo")
            eth_b_alo = router.deterministic_cloid("th-B", "ETH", "B", role="alo")
            sol_b_alo = router.deterministic_cloid("th-B", "SOL", "B", role="alo")
            eth_b_entry = router.deterministic_cloid("th-B", "ETH", "A", role="entry")

            r_sol_a = router.submit_order(coin="SOL", is_buy=True, px=80.0, sz=0.20, tif="Alo", cloid=sol_a_alo, user=acct_250)
            oid_sol_a = int(r_sol_a["response"]["data"]["statuses"][0]["resting"]["oid"])
            r_eth_b = router.submit_order(coin="ETH", is_buy=True, px=1800.0, sz=0.05, tif="Alo", cloid=eth_b_alo, user=acct_250)
            oid_eth_b = int(r_eth_b["response"]["data"]["statuses"][0]["resting"]["oid"])
            r_sol_b = router.submit_order(coin="SOL", is_buy=True, px=80.0, sz=0.30, tif="Alo", cloid=sol_b_alo, user=acct_250)
            oid_sol_b = int(r_sol_b["response"]["data"]["statuses"][0]["resting"]["oid"])
            router.submit_order(coin="ETH", is_buy=False, px=1980.0, sz=0.10, tif="Ioc", cloid=eth_b_entry, user=acct_250)

            j_path = ws / "shared_rest.jsonl"
            s_path = ws / "state_rest_a.json"
            j = EventJournal(j_path)
            j.append({"type": "DEPOSIT", "amount_usd": 250.0})
            j.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-A", "coin": "SOL", "cloid": sol_a_alo, "oid": oid_sol_a, "sz": 0.20})
            j.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-B", "coin": "ETH", "cloid": eth_b_alo, "oid": oid_eth_b, "sz": 0.05})
            j.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-B", "coin": "SOL", "cloid": sol_b_alo, "oid": oid_sol_b, "sz": 0.30})
            j.append({"type": "ORDER_SUBMITTED", "thesis_id": "th-B", "coin": "ETH", "cloid": eth_b_entry, "sz": 0.10})
            j.append({"type": "FILL", "fill_id": "f_eth_b_rest", "coin": "ETH", "side": "A", "sz": 0.10, "px": 2000.0, "fee_usd": 0.09})

            sm_a = PairExecutionStateMachine("th-A", "CUSTOM_BASKET_9", legs=(), target_sizes=())
            sm_a.on_leg1_submitted(sol_a_alo)
            sm_a.save_atomic(s_path)

            ex_reqs_before = len(srv.requests)
            sm_rec = recover_from_crash(ex, info, account_address=acct_250, journal_path=j_path, state_path=s_path)
            self.assertEqual(sm_rec.state, PairExecutionState.FLAT, sm_rec.last_error)

            # No order placement should happen (only 1 cancel action on /exchange)
            post_ex_actions = [
                r["body"]["action"]["type"]
                for r in srv.requests[ex_reqs_before:]
                if r["path"] == "/exchange"
            ]
            self.assertEqual(post_ex_actions, ["cancel"])

            remaining_oids = {int(o["oid"]) for o in info.open_orders(acct_250)}
            self.assertEqual(remaining_oids, {oid_eth_b, oid_sol_b})

            self.assertTrue(j.verify_chain(raise_on_error=True))
            snap_after = AccountingLedger.replay_from_journal(j_path)
            self.assertTrue(verify_equity_conservation(snap_after))
            self.assertAlmostEqual(snap_after.open_positions.get("ETH", 0.0), -0.10, places=8)
            self.assertNotIn("SOL", snap_after.open_positions)

            cancel_evs = [ev for ev in j.read_events() if ev.get("type") == "ORDER_CANCELED"]
            self.assertEqual(len(cancel_evs), 1)
            self.assertEqual((cancel_evs[0].get("payload") or {}).get("oid"), oid_sol_a)
            self.assertEqual((cancel_evs[0].get("payload") or {}).get("coin"), "SOL")
            self.assertEqual((cancel_evs[0].get("payload") or {}).get("thesis_id"), "th-A")
            self.assertEqual((cancel_evs[0].get("payload") or {}).get("reason"), "CRASH_RECOVERY_CANCEL")

            net_ex_fills: dict[str, float] = {}
            for f in info.user_fills_by_time(acct_250, 0):
                c = str(f["coin"])
                sz = float(f["sz"])
                net_ex_fills[c] = net_ex_fills.get(c, 0.0) + (sz if f["side"] == "B" else -sz)
            net_ex_fills = {k: round(v, 8) for k, v in net_ex_fills.items() if abs(v) > 1e-8}
            self.assertEqual(net_ex_fills, {"ETH": -0.1})

            ledger_after = AccountingLedger.replay_ledger_from_journal(j_path)
            self.assertEqual(ledger_after.open_order_oids, {oid_eth_b, oid_sol_b})
            rep_match = reconcile_cash_and_positions(
                local_cash_usd=snap_after.cash_usd,
                exchange_cash_usd=snap_after.cash_usd,
                local_positions=ledger_after.positions,
                exchange_positions=net_ex_fills,
                local_open_oids=sorted(ledger_after.open_order_oids),
                exchange_open_oids=sorted(remaining_oids),
                drift_tol_usd=50.0,
            )
            self.assertEqual(rep_match.status, "MATCH")
            self.assertEqual(rep_match.open_order_diffs, ())
            self.assertEqual(rep_match.position_diffs, {})

            rep_ex = reconcile_with_exchange(ledger_after, info_url=srv.info_url, user=acct_250, drift_tol_usd=50.0)
            self.assertEqual(rep_ex.open_order_diffs, ())
            self.assertEqual(set(rep_ex.position_diffs.keys()), {"ETH"})


class TestCarryForwardHardeningRegressions(unittest.TestCase):
    def test_config_rejects_nonpositive_ws_staleness_and_min_notional(self) -> None:
        base_cfg = load_config(REPO_ROOT / "config" / "hyperliquid_rv_config.json")
        for ws_field in ("l2_staleness_sec", "ctx_staleness_sec", "mid_staleness_sec"):
            bad_cfg = replace(base_cfg, websocket=replace(base_cfg.websocket, **{ws_field: 0.0}))
            with self.assertRaises(ConfigValidationError):
                validate_config(bad_cfg)
        bad_min_ntl = replace(base_cfg, exchange_rules=replace(base_cfg.exchange_rules, min_notional_usd=0.0))
        with self.assertRaises(ConfigValidationError):
            validate_config(bad_min_ntl)

    def test_ws_feed_invalidate_resets_pong_and_async_client_enforces_pong_timeout(self) -> None:
        feed = HyperliquidWsFeed()
        feed.mark_connected(["ETH"])
        feed.process_raw_message('{"channel":"pong"}', receipt_ts_ms=1000, receipt_mono_ns=123456)
        self.assertEqual(feed.get_diagnostics()["last_pong_mono_ns"], 123456)
        feed.invalidate_on_disconnect()
        self.assertIsNone(feed.get_diagnostics()["last_pong_mono_ns"])

        # Test AsyncHyperliquidWsClient active pong timeout disconnect using a mock websockets module
        from src.hyperliquid_rv.exchange import ws_feed as wf

        connect_calls = {"count": 0}
        sent_frames: list[str] = []

        class _FakeWs:
            async def __aenter__(self):
                connect_calls["count"] += 1
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def send(self, data: str):
                sent_frames.append(data)

            async def recv(self):
                await asyncio.sleep(0.05)
                raise asyncio.TimeoutError()

        fake_ws_mod = types.SimpleNamespace(__version__="12.0", connect=lambda *a, **kw: _FakeWs())
        with patch.object(wf, "WEBSOCKETS_AVAILABLE", True), patch.object(wf, "_websockets_mod", fake_ws_mod):
            client = wf.AsyncHyperliquidWsClient(
                "wss://example.invalid/ws",
                feed=HyperliquidWsFeed(),
                ping_interval_sec=0.05,
                ping_timeout_sec=0.10,
                recv_timeout_sec=0.05,
                reconnect_min_sec=0.05,
                reconnect_max_sec=0.05,
            )
            asyncio.run(client.run_for_duration([{"method": "subscribe", "subscription": {"type": "allMids"}}], 1.2))

        self.assertGreaterEqual(connect_calls["count"], 2, "Dead WS without pong must disconnect & reconnect")
        self.assertTrue(any('"ping"' in f for f in sent_frames))

    def test_risk_manager_empty_legs_eff_ts_ms_fallback_and_rlock_concurrency(self) -> None:
        rm = RiskManager()
        # Reject allowed=True plan with empty legs
        empty_legs_plan = AllocationPlan(1000.0, "", (-100.0, 100.0), 0.2, 20.0, 0.0, True, "")
        res_empty = rm.approve_entry(empty_legs_plan, {"equity_usd": 1000.0, "ts_ms": 1_000_000})
        self.assertFalse(res_empty.allowed)
        self.assertIn("INVALID_ALLOCATION_PLAN:EMPTY_legs", res_empty.breaches)

        # General halt without ts_ms after prior timestamped call uses _last_ts_ms fallback for _halt_ts_ms
        res_halt = rm.evaluate_portfolio({"equity_usd": 700.0, "peak_equity_usd": 1000.0})
        self.assertEqual(res_halt.state, "HALTED")
        self.assertEqual(rm._halt_ts_ms, 1_000_000)

        # Concurrent RLock safety across threads
        rm_mt = RiskManager()
        plan = AllocationPlan(1000.0, "ETH-SOL", (-100.0, 100.0), 0.2, 20.0, 0.0, True, "")
        errors: list[Exception] = []

        def _worker(tid: int) -> None:
            try:
                for i in range(40):
                    rm_mt.approve_entry(plan, {"equity_usd": 1000.0, "ts_ms": 2_000_000 + tid * 100 + i})
                    _ = rm_mt.state
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=_worker, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
