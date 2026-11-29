"""Unit & stateful lifecycle tests for Phase 3 Hourly Forward Shadow + Testnet Soak."""

from __future__ import annotations

import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.data.pit_store import PitBar
from src.hyperliquid_rv.exchange.specs import ExchangeSpecsRegistry
from src.hyperliquid_rv.ledger.journal import EventJournal
from src.hyperliquid_rv.research.sleeves import SleeveSignal
from src.hyperliquid_rv.runtime.phase3_forward_soak import (
    ForwardSoakConfig,
    Phase3ForwardSoakController,
)


class _FakeInfoClient:
    def __init__(self, universe_names: list[str], *, open_orders: list[dict] | None = None, spot_usdc: float = 605.62):
        self._meta = {
            "universe": [
                {"name": name, "szDecimals": 3, "maxLeverage": 20}
                for name in universe_names
            ]
        }
        self._ctxs = [{"markPx": "100.0", "dayNtlVlm": "50000000.0", "funding": "0.00001"} for _ in universe_names]
        self._open_orders = list(open_orders or [])
        self._spot_usdc = float(spot_usdc)
        self.px_by_coin: dict[str, float] = {n: 100.0 + i * 10.0 for i, n in enumerate(universe_names)}

    def meta_and_asset_ctxs(self):
        return self._meta, self._ctxs

    def clearinghouse_state(self, user: str):
        _ = user
        return {
            "marginSummary": {"accountValue": "0.0", "totalMarginUsed": "0.0"},
            "withdrawable": "0.0",
            "assetPositions": [],
        }

    def spot_clearinghouse_state(self, user: str):
        _ = user
        return {
            "balances": [{"coin": "USDC", "token": 0, "total": f"{self._spot_usdc:.6f}", "hold": "0.0"}],
            "tokenToAvailableAfterMaintenance": [[0, f"{self._spot_usdc:.6f}"]],
        }

    def open_orders(self, user: str):
        _ = user
        return list(self._open_orders)

    def _post_info(self, payload):
        if payload.get("type") == "userAbstraction":
            return "unifiedAccount"
        return {}

    def l2_book(self, coin: str):
        mid = self.px_by_coin.get(coin, 100.0)
        return {
            "coin": coin,
            "time": 1_795_330_000_000,
            "levels": [
                [{"px": f"{mid * 0.9999:.4f}", "sz": "500.0"}],
                [{"px": f"{mid * 1.0001:.4f}", "sz": "500.0"}],
            ],
        }


class _FakeExchangeClient:
    def __init__(self):
        self.canceled: list[tuple[str, int]] = []

    def cancel_by_oid(self, pairs):
        self.canceled.extend(pairs)
        return {"status": "ok", "response": {"type": "cancel", "data": {"statuses": ["success"] * len(pairs)}}}


class _FakeExecutor:
    def __init__(self, fill_behavior: dict[str, str]):
        self.fill_behavior = dict(fill_behavior)  # coin -> "filled" | "resting"
        self.orders: list[dict] = []
        self.exchange_client = _FakeExchangeClient()
        self.portfolio_state = {"equity_usd": 605.62}
        self._oid = 1000

    def submit_order(self, *, coin, is_buy, px, sz, tif, reduce_only, cloid, position_abs_sz=None, user=None):
        self.orders.append({
            "coin": coin, "is_buy": is_buy, "px": px, "sz": sz, "tif": tif,
            "reduce_only": reduce_only, "cloid": cloid,
        })
        self._oid += 1
        mode = self.fill_behavior.get(coin, "filled")
        if tif == "Ioc" or mode == "filled":
            return {
                "status": "ok",
                "response": {"type": "order", "data": {"statuses": [{"filled": {"totalSz": str(sz), "avgPx": str(px), "oid": self._oid}}]}},
            }
        return {
            "status": "ok",
            "response": {"type": "order", "data": {"statuses": [{"resting": {"oid": self._oid, "cloid": cloid}}]}},
        }


def _make_panel(coins: list[str], end_ts_ms: int, close_overrides: dict[str, float] | None = None) -> dict[str, list[PitBar]]:
    out: dict[str, list[PitBar]] = {}
    for idx, c in enumerate(coins):
        bars = []
        base_px = 100.0 + idx * 10.0
        for k in range(90):
            ts = end_ts_ms - (89 - k) * 3_600_000
            px = close_overrides[c] if (k == 89 and close_overrides and c in close_overrides) else base_px
            bars.append(
                PitBar(
                    ts_ms=ts, coin=c, open=px, high=px * 1.002, low=px * 0.998, close=px,
                    volume=5000.0, mark_px=px, oracle_px=px, funding_rate=0.00001,
                    open_interest=100_000.0, best_bid=px * 0.9999, best_ask=px * 1.0001,
                    bid_depth_usd=50_000.0, ask_depth_usd=50_000.0,
                    event_ts_ms=ts + 3_600_000, receipt_ts_ms=ts + 3_600_000,
                )
            )
        out[c] = bars
    return out


class TestPhase3ForwardSoak(unittest.TestCase):
    def _build_controller(self, tmp: str, testnet_info: _FakeInfoClient, fake_exec: _FakeExecutor) -> Phase3ForwardSoakController:
        cfg = ForwardSoakConfig(
            alo_entry_wait_sec=0.0,
            alo_exit_wait_sec=0.0,
            state_dir=str(Path(tmp) / "state"),
            scorecard_json=str(Path(tmp) / "scorecard.json"),
            status_markdown=str(Path(tmp) / "status.md"),
            testnet_exchange_url="http://127.0.0.1:18999/exchange",
        )
        ctrl = Phase3ForwardSoakController(
            cfg,
            account_address="0x9703B71686219D34869e8FB89a93263f9e0d50A5",
            execute_testnet=True,
            mainnet_info_client=_FakeInfoClient(["BTC", "ETH", "SOL", "XRP"]),
            testnet_info_client=testnet_info,
            sleep_fn=lambda _: None,
            repo_root=REPO_ROOT,
        )
        ctrl._testnet_specs = ExchangeSpecsRegistry.from_info_payloads(perp_meta=testnet_info._meta)
        ctrl._executor = fake_exec  # type: ignore[assignment]
        return ctrl

    def test_entry_idempotency_and_8h_exit_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t_info = _FakeInfoClient(["SOL", "BTC", "ETH"])
            f_exec = _FakeExecutor({"ETH": "filled", "SOL": "filled"})
            ctrl = self._build_controller(tmp, t_info, f_exec)
            t0 = 1_795_320_000_000
            panel_entry = _make_panel(["BTC", "ETH", "SOL"], t0)
            specs_m = ExchangeSpecsRegistry.from_info_payloads(perp_meta=t_info._meta)

            sig = SleeveSignal(
                ts_ms=t0, sleeve_id="p3_cascade_liquid_basket", pair_id="ETH-SOL",
                legs=("ETH", "SOL"), target_weights=(0.5, -0.5), zscore=2.8,
                expected_edge_bps=85.0, expected_hold_hours=8.0, confidence=0.75,
                regime_label="P3_CASCADE_LIQUID_FADE",
            )
            with (
                mock.patch("src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel", return_value=(panel_entry, specs_m, t0 + 3_600_000, {})),
                mock.patch("src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals", return_value=[sig]),
            ):
                r1 = ctrl.run_cycle()
                self.assertEqual(r1["opened_this_cycle"], 1)
                self.assertEqual(r1["state"]["testnet_slots_opened"], 1)
                self.assertEqual(len(r1["state"]["open_slots"]), 1)

                # Re-running on same closed bar MUST be strictly idempotent (0 duplicate entries)
                r2 = ctrl.run_cycle()
                self.assertFalse(r2["is_new_bar"])
                self.assertEqual(r2["opened_this_cycle"], 0)
                self.assertEqual(len(r2["state"]["open_slots"]), 1)

            # Advance 8 hours with ETH +2% and SOL -1% -> slot MUST close cleanly and realize positive PnL!
            t_exit = t0 + 8 * 3_600_000
            t_info.px_by_coin["ETH"] *= 1.02
            t_info.px_by_coin["SOL"] *= 0.99
            panel_exit = _make_panel(["BTC", "ETH", "SOL"], t_exit, close_overrides={"ETH": 110.0 * 1.02, "SOL": 120.0 * 0.99})
            with (
                mock.patch("src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel", return_value=(panel_exit, specs_m, t_exit + 3_600_000, {})),
                mock.patch("src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals", return_value=[]),
            ):
                r3 = ctrl.run_cycle()
                self.assertEqual(r3["closed_this_cycle"], 1)
                self.assertEqual(len(r3["state"]["open_slots"]), 0)
                self.assertEqual(r3["state"]["testnet_slots_closed"], 1)
                self.assertGreater(r3["state"]["realized_shadow_pnl_usd"], 0.0)
                self.assertGreater(r3["state"]["realized_testnet_pnl_usd"], 0.0)

            # Verify SHA-256 journal chain intact
            self.assertTrue(EventJournal(Path(tmp) / "state" / "journal.jsonl").verify_chain())

    def test_anti_legging_ioc_completion_when_one_alo_fills(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t_info = _FakeInfoClient(["ETH", "SOL"], open_orders=[{"coin": "SOL", "oid": 1002}])
            f_exec = _FakeExecutor({"ETH": "filled", "SOL": "resting"})
            ctrl = self._build_controller(tmp, t_info, f_exec)
            t0 = 1_795_320_000_000
            panel = _make_panel(["ETH", "SOL"], t0)
            specs_m = ExchangeSpecsRegistry.from_info_payloads(perp_meta=t_info._meta)
            sig = SleeveSignal(
                ts_ms=t0, sleeve_id="p3_cascade_liquid_basket", pair_id="ETH-SOL",
                legs=("ETH", "SOL"), target_weights=(0.5, -0.5), zscore=2.5,
                expected_edge_bps=70.0, expected_hold_hours=8.0, confidence=0.7,
                regime_label="P3_CASCADE_LIQUID_FADE",
            )
            with (
                mock.patch("src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel", return_value=(panel, specs_m, t0 + 3_600_000, {})),
                mock.patch("src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals", return_value=[sig]),
            ):
                res = ctrl.run_cycle()
                self.assertEqual(res["state"]["testnet_slots_opened"], 1)
                self.assertEqual(res["state"]["ioc_hedge_completions"], 1)
                self.assertEqual(len(f_exec.exchange_client.canceled), 1)
                self.assertTrue(any(o["coin"] == "SOL" and o["tif"] == "Ioc" for o in f_exec.orders))

    def test_strict_no_chase_when_both_alo_unfilled_and_unlisted_coin_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1) Both Alo resting -> cancel both, 0 Ioc chase
            t_info = _FakeInfoClient(["ETH", "SOL"], open_orders=[{"coin": "ETH", "oid": 1001}, {"coin": "SOL", "oid": 1002}])
            f_exec = _FakeExecutor({"ETH": "resting", "SOL": "resting"})
            ctrl = self._build_controller(tmp, t_info, f_exec)
            t0 = 1_795_320_000_000
            panel = _make_panel(["ETH", "SOL", "XRP"], t0)
            specs_m = ExchangeSpecsRegistry.from_info_payloads(perp_meta={"universe": [{"name": c, "szDecimals": 2, "maxLeverage": 20} for c in ("ETH", "SOL", "XRP")]})
            sig1 = SleeveSignal(
                ts_ms=t0, sleeve_id="p3_cascade_liquid_basket", pair_id="ETH-SOL",
                legs=("ETH", "SOL"), target_weights=(0.5, -0.5), zscore=2.5,
                expected_edge_bps=70.0, expected_hold_hours=8.0, confidence=0.7,
                regime_label="P3_CASCADE_LIQUID_FADE",
            )
            # 2) XRP unlisted on Testnet -> graceful shadow fallback
            sig2 = SleeveSignal(
                ts_ms=t0 + 3_600_000, sleeve_id="p3_cascade_liquid_basket", pair_id="BTC-XRP",
                legs=("BTC", "XRP"), target_weights=(0.5, -0.5), zscore=2.6,
                expected_edge_bps=72.0, expected_hold_hours=8.0, confidence=0.7,
                regime_label="P3_CASCADE_LIQUID_FADE",
            )
            with (
                mock.patch("src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel", return_value=(panel, specs_m, t0 + 3_600_000, {})),
                mock.patch("src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals", return_value=[sig1]),
            ):
                r1 = ctrl.run_cycle()
                self.assertEqual(r1["state"]["testnet_missed_alo_pairs"], 1)
                self.assertEqual(r1["state"]["testnet_slots_opened"], 0)
                self.assertEqual(len(f_exec.exchange_client.canceled), 2)
                self.assertEqual(r1["state"]["shadow_slots_opened"], 1)

            panel2 = _make_panel(["BTC", "ETH", "SOL", "XRP"], t0 + 3_600_000)
            with (
                mock.patch("src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel", return_value=(panel2, specs_m, t0 + 7_200_000, {})),
                mock.patch("src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals", return_value=[sig2]),
            ):
                r2 = ctrl.run_cycle()
                self.assertEqual(r2["state"]["testnet_skipped_unlisted"], 1)
                self.assertEqual(r2["state"]["shadow_slots_opened"], 2)

    def test_halt_latch_blocks_new_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t_info = _FakeInfoClient(["ETH", "SOL"])
            f_exec = _FakeExecutor({"ETH": "filled", "SOL": "filled"})
            ctrl = self._build_controller(tmp, t_info, f_exec)
            ctrl.halt_path.write_text(json.dumps({"halted": True, "reason": "operator_test"}), encoding="utf-8")
            t0 = 1_795_320_000_000
            panel = _make_panel(["ETH", "SOL"], t0)
            specs_m = ExchangeSpecsRegistry.from_info_payloads(perp_meta=t_info._meta)
            sig = SleeveSignal(
                ts_ms=t0, sleeve_id="p3_cascade_liquid_basket", pair_id="ETH-SOL",
                legs=("ETH", "SOL"), target_weights=(0.5, -0.5), zscore=2.5,
                expected_edge_bps=70.0, expected_hold_hours=8.0, confidence=0.7,
                regime_label="P3_CASCADE_LIQUID_FADE",
            )
            with (
                mock.patch("src.hyperliquid_rv.runtime.phase3_forward_soak.fetch_hourly_signal_panel", return_value=(panel, specs_m, t0 + 3_600_000, {})),
                mock.patch("src.hyperliquid_rv.research.phase3_sleeves.generate_sleeve_signals", return_value=[sig]),
            ):
                res = ctrl.run_cycle()
                self.assertEqual(res["status"], "HALTED")
                self.assertEqual(res["opened_this_cycle"], 0)
                self.assertEqual(len(f_exec.orders), 0)

    def test_pure_stdlib_ast_compliance(self) -> None:
        stdlib = set(sys.stdlib_module_names) | {"src", "scripts"}
        for path in (
            REPO_ROOT / "src" / "hyperliquid_rv" / "runtime" / "phase3_forward_soak.py",
            REPO_ROOT / "scripts" / "hyperliquid_rv" / "run_phase3_forward_soak.py",
        ):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertIn(alias.name.split(".")[0], stdlib)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertIn(node.module.split(".")[0], stdlib)


if __name__ == "__main__":
    unittest.main()
