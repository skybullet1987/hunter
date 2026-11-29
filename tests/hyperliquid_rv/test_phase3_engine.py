"""Unit, causality & governance tests for Phase 3 Unified Account, Sleeves, and Live Runner."""

from __future__ import annotations

import ast
import math
import random
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.hyperliquid_rv.run_phase3_live_testnet import extract_active_positions_from_signals
from src.hyperliquid_rv.data.pit_store import PitBar
from src.hyperliquid_rv.exchange.specs import FeeSchedule
from src.hyperliquid_rv.research import backtest_sim, phase3_sleeves
from src.hyperliquid_rv.runtime.unified_account import (
    compute_slot_pair_notional_usd,
    parse_unified_equity_payloads,
)


def _make_synthetic_panel(
    n_bars: int = 320,
    bar_hours: float = 4.0,
    seed: int = 123,
) -> dict[str, list[PitBar]]:
    rng = random.Random(seed)
    step_ms = int(round(bar_hours * 3_600_000))
    t0 = 1_760_000_000_000
    coins = ("BTC", "ETH", "SOL", "AVAX", "LINK", "DOGE", "SUI", "PAXG")
    betas = {"BTC": 1.0, "ETH": 1.1, "SOL": 1.6, "AVAX": 1.8, "LINK": 1.5, "DOGE": 1.9, "SUI": 1.7, "PAXG": 0.05}
    prices = {c: 100.0 * (i + 1) for i, c in enumerate(coins)}
    panel: dict[str, list[PitBar]] = {c: [] for c in coins}
    coint_spread = 0.0

    for k in range(n_bars):
        ts = t0 + k * step_ms
        mkt = rng.gauss(0.0, 0.012)
        coint_spread = 0.80 * coint_spread + rng.gauss(0.0, 0.015)
        for c in coins:
            if c == "SOL":
                # Keep SOL cointegrated with ETH
                target_px = prices["ETH"] * 0.5 * math.exp(coint_spread)
                r = math.log(max(1.0, target_px) / max(1.0, prices[c]))
            else:
                shock = 0.0
                if k in (110, 175, 240) and c == "AVAX":
                    shock = -0.10
                elif k in (110, 175, 240) and c == "DOGE":
                    shock = +0.10
                r = betas[c] * mkt + rng.gauss(0.0, 0.008) + shock
            prev_px = prices[c]
            px = max(0.5, prev_px * math.exp(r))
            prices[c] = px
            hi = max(prev_px, px) * 1.004
            lo = min(prev_px, px) * 0.996
            vol_mult = 3.0 if (k in (110, 175, 240) and c in ("AVAX", "DOGE")) else 1.0
            vol = (250_000.0 * bar_hours * vol_mult) / px
            fr = -0.00009 if (c == "SUI" and k >= 100) else 0.000012
            panel[c].append(
                PitBar(
                    ts_ms=ts,
                    coin=c,
                    open=prev_px,
                    high=hi,
                    low=lo,
                    close=px,
                    volume=vol,
                    mark_px=px,
                    oracle_px=px,
                    funding_rate=fr,
                    open_interest=500_000.0,
                    best_bid=px * 0.9998,
                    best_ask=px * 1.0002,
                    bid_depth_usd=100_000.0,
                    ask_depth_usd=100_000.0,
                    event_ts_ms=ts + step_ms,
                    receipt_ts_ms=ts + step_ms,
                )
            )
    return panel


class TestUnifiedAccountEquity(unittest.TestCase):
    def test_unified_account_flat_reads_spot_usdc(self) -> None:
        ch = {
            "marginSummary": {"accountValue": "0.0", "totalMarginUsed": "0.0"},
            "withdrawable": "0.0",
            "assetPositions": [],
        }
        spot = {
            "balances": [{"coin": "USDC", "token": 0, "total": "605.625549", "hold": "0.0"}],
            "tokenToAvailableAfterMaintenance": [[0, "605.625549"]],
        }
        snap = parse_unified_equity_payloads(
            account_address="0x9703B71686219D34869e8FB89a93263f9e0d50A5",
            clearinghouse_state=ch,
            spot_clearinghouse_state=spot,
            open_orders=[],
            user_abstraction="unifiedAccount",
        )
        self.assertEqual(snap.account_mode, "unifiedAccount")
        self.assertAlmostEqual(snap.unified_equity_usd, 605.625549, places=6)
        self.assertAlmostEqual(snap.free_collateral_usd, 605.625549, places=6)
        self.assertEqual(snap.open_orders_count, 0)
        self.assertEqual(snap.open_positions, {})

    def test_unified_account_with_open_perp_position_and_upnl(self) -> None:
        ch = {
            "marginSummary": {"accountValue": "-4.50", "totalMarginUsed": "12.0"},
            "withdrawable": "0.0",
            "assetPositions": [
                {"position": {"coin": "ETH", "szi": "0.05", "entryPx": "2000.0", "unrealizedPnl": "-4.50"}}
            ],
        }
        spot = {
            "balances": [{"coin": "USDC", "token": 0, "total": "500.00", "hold": "0.0"}],
            "tokenToAvailableAfterMaintenance": [[0, "483.50"]],
        }
        snap = parse_unified_equity_payloads(
            account_address="0x9703B71686219D34869e8FB89a93263f9e0d50A5",
            clearinghouse_state=ch,
            spot_clearinghouse_state=spot,
            open_orders=[{"oid": 1}],
            user_abstraction="unifiedAccount",
        )
        self.assertAlmostEqual(snap.unified_equity_usd, 495.50, places=4)
        self.assertAlmostEqual(snap.free_collateral_usd, 483.50, places=4)
        self.assertIn("ETH", snap.open_positions)
        self.assertEqual(snap.open_orders_count, 1)

    def test_classic_perp_account_uses_margin_summary(self) -> None:
        ch = {
            "marginSummary": {"accountValue": "1000.0", "totalMarginUsed": "150.0"},
            "withdrawable": "850.0",
            "assetPositions": [],
        }
        spot = {"balances": [{"coin": "USDC", "token": 0, "total": "250.0", "hold": "0.0"}]}
        snap = parse_unified_equity_payloads(
            account_address="0x1111111111111111111111111111111111111111",
            clearinghouse_state=ch,
            spot_clearinghouse_state=spot,
            open_orders=[],
            user_abstraction="disabled",
        )
        self.assertEqual(snap.account_mode, "disabled")
        self.assertAlmostEqual(snap.unified_equity_usd, 1000.0, places=4)
        self.assertAlmostEqual(snap.free_collateral_usd, 850.0, places=4)

    def test_slot_notional_sizing_and_min_floor(self) -> None:
        ntl, ok, reason = compute_slot_pair_notional_usd(605.62, target_leverage=1.0, n_slots=3)
        self.assertTrue(ok)
        self.assertEqual(reason, "OK")
        self.assertAlmostEqual(ntl, 181.69, places=2)

        ntl_low, ok_low, reason_low = compute_slot_pair_notional_usd(40.0, target_leverage=1.0, n_slots=3)
        self.assertFalse(ok_low)
        self.assertIn("below_min", reason_low)
        self.assertGreater(ntl_low, 0.0)


class TestPhase3SleevesAndCausality(unittest.TestCase):
    def test_registry_and_aliases(self) -> None:
        self.assertEqual(len(phase3_sleeves.list_rv_sleeve_ids()), 5)
        self.assertEqual(len(phase3_sleeves.list_all_sleeve_ids()), 9)
        self.assertEqual(phase3_sleeves.resolve_sleeve_id("p3_s1"), "p3_cascade_liquid_pair")
        self.assertEqual(phase3_sleeves.resolve_sleeve_id("p3_beta_carry"), "p3_beta_neutral_funding_carry")
        self.assertEqual(phase3_sleeves.resolve_sleeve_id("p3_portfolio"), "p3_orthogonal_portfolio")

    def test_strict_zero_lookahead_future_mutation_and_truncation(self) -> None:
        panel = _make_synthetic_panel(n_bars=320, bar_hours=4.0, seed=7)
        t_cut_idx = 230
        t_cut_ms = panel["BTC"][t_cut_idx].ts_ms

        mutated = {c: list(bars) for c, bars in panel.items()}
        for c, bars in mutated.items():
            for idx in range(t_cut_idx + 1, len(bars)):
                b = bars[idx]
                bars[idx] = PitBar(
                    ts_ms=b.ts_ms, coin=b.coin, open=b.open * 3.0, high=b.high * 3.5,
                    low=b.low * 2.5, close=b.close * 3.2, volume=b.volume * 9.0,
                    mark_px=b.mark_px * 3.2, oracle_px=b.oracle_px * 3.2,
                    funding_rate=-0.005, open_interest=b.open_interest,
                    best_bid=b.best_bid * 3.2, best_ask=b.best_ask * 3.2,
                    bid_depth_usd=b.bid_depth_usd, ask_depth_usd=b.ask_depth_usd,
                    event_ts_ms=b.event_ts_ms, receipt_ts_ms=b.receipt_ts_ms,
                )
        truncated = {c: bars[: t_cut_idx + 1] for c, bars in panel.items()}

        for sid in phase3_sleeves.list_rv_sleeve_ids():
            s_orig = [s for s in phase3_sleeves.generate_sleeve_signals(sid, panel, interval="4h") if s.ts_ms <= t_cut_ms]
            s_mut = [s for s in phase3_sleeves.generate_sleeve_signals(sid, mutated, interval="4h") if s.ts_ms <= t_cut_ms]
            s_tr = [s for s in phase3_sleeves.generate_sleeve_signals(sid, truncated, interval="4h") if s.ts_ms <= t_cut_ms]
            self.assertEqual(s_orig, s_mut, f"Future mutation leaked in {sid}")
            self.assertEqual(s_orig, s_tr, f"Length truncation leaked in {sid}")

    def test_paxg_excluded_and_beta_neutral_carry_hedges_high_beta_alt(self) -> None:
        panel = _make_synthetic_panel(n_bars=320, bar_hours=4.0, seed=7)
        all_sigs = phase3_sleeves.generate_all_sleeve_signals(
            panel, sleeve_ids=phase3_sleeves.list_rv_sleeve_ids(), interval="4h"
        )
        self.assertGreater(len(all_sigs), 0)
        for s in all_sigs:
            self.assertNotIn("PAXG", s.legs)

        carry_sigs = [
            s for s in all_sigs
            if s.sleeve_id == "p3_beta_neutral_funding_carry" and any(abs(w) > 1e-9 for w in s.target_weights)
        ]
        self.assertGreater(len(carry_sigs), 0)
        # SUI has beta ~1.7 vs BTC/ETH -> total short hedge weight magnitude MUST exceed long alt weight magnitude!
        s0 = carry_sigs[0]
        w_map = dict(zip(s0.legs, s0.target_weights))
        self.assertIn("SUI", w_map)
        self.assertGreater(w_map["SUI"], 0.0)
        hedge_abs = abs(w_map.get("BTC", 0.0)) + abs(w_map.get("ETH", 0.0))
        self.assertGreater(hedge_abs, w_map["SUI"])

    def test_orthogonal_portfolio_backtest_conservation_and_active_replay(self) -> None:
        panel = _make_synthetic_panel(n_bars=320, bar_hours=4.0, seed=7)
        sigs = phase3_sleeves.generate_sleeve_signals("p3_orthogonal_portfolio", panel, interval="4h")
        self.assertGreater(len(sigs), 0)
        trades = backtest_sim.simulate_signals_backtest(
            panel, sigs, fee_schedule=FeeSchedule(), notional_usd=500.0, initial_equity_usd=5000.0,
            config=backtest_sim.BacktestConfig(delay_bars=1, default_order_type="Alo"),
        )
        for t in trades:
            expected = t.gross_pnl_usd - t.fee_usd + t.funding_usd - t.slippage_usd
            self.assertAlmostEqual(t.net_pnl_usd, expected, places=9)
        active = extract_active_positions_from_signals(sigs)
        self.assertIsInstance(active, dict)

    def test_pure_stdlib_ast_all_phase3_modules(self) -> None:
        stdlib = set(sys.stdlib_module_names) | {"src", "scripts"}
        paths = [
            REPO_ROOT / "src" / "hyperliquid_rv" / "runtime" / "unified_account.py",
            REPO_ROOT / "src" / "hyperliquid_rv" / "research" / "phase3_sleeves.py",
            REPO_ROOT / "scripts" / "hyperliquid_rv" / "run_phase3_tournament.py",
            REPO_ROOT / "scripts" / "hyperliquid_rv" / "run_phase3_live_testnet.py",
        ]
        for path in paths:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertIn(alias.name.split(".")[0], stdlib, f"Non-stdlib import {alias.name} in {path}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertIn(node.module.split(".")[0], stdlib, f"Non-stdlib from-import {node.module} in {path}")


if __name__ == "__main__":
    unittest.main()
